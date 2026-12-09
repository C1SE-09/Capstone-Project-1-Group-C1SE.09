"""
name_matching_service.py

Service matching tên trẻ với transcript sử dụng scoring system.

Logic:
- Đếm số từ trong transcript match với full_name của mỗi bé
- Score = matched_words / total_words_in_full_name
- Nickname được bonus thêm để tăng confidence

Ví dụ:
    Full name: "Nguyễn Văn Lan"

    Transcript: "Nguyễn Văn Lan ăn ngon"  → 3/3 từ → confidence = 1.0
    Transcript: "Nguyễn Lan ăn ngon"       → 2/3 từ → confidence = 0.67
    Transcript: "Lan ăn ngon"              → 1/3 từ → confidence = 0.33
"""

from dataclasses import dataclass

from app.models.child import Child
from sqlalchemy.orm import Session

# =============== CONFIG ===============

# Ngưỡng confidence tối thiểu để coi là match
MIN_CONFIDENCE_THRESHOLD = 0.3  # 30% words phải match

# Trọng số cho nickname (bonus thêm vào score khi có khớp tên thật)
NICKNAME_BONUS = 0.15  # +15% nếu có match nickname

# Confidence khi chỉ gọi bằng nickname (không có từ nào trong full_name)
NICKNAME_ONLY_CONFIDENCE = 0.45

# Số từ tối thiểu phải match để được coi là candidate
MIN_MATCHED_WORDS = 1


# =============== DATACLASS ===============


@dataclass
class NameMatch:
    """Kết quả matching cho 1 bé."""

    child_id: str
    full_name: str
    nickname: str | None
    matched_words: list[str]  # VD: ["nguyễn", "lan"]
    confidence: float  # VD: 0.67
    is_ambiguous: bool = False  # True nếu có bé khác cùng confidence

    def __repr__(self):
        return (
            f"NameMatch(child_id={self.child_id}, "
            f"matched={self.matched_words}, "
            f"confidence={self.confidence:.2f})"
        )


@dataclass
class SegmentMatch:
    """Kết quả matching cho 1 segment trong transcript."""

    segment_text: str
    matches: list[NameMatch]  # Danh sách bé match được (có thể > 1)
    is_ambiguous: bool  # True nếu > 1 bé cùng confidence cao nhất


# =============== HELPER FUNCTIONS ===============


def _tokenize(text: str) -> list[str]:
    """Tách text thành list từ (lowercase)."""
    if not text:
        return []
    # Remove punctuation, lowercase, split
    import re

    text = re.sub(r'[.!?,;:\(\)\[\]"\'\-–—]', " ", text.lower())
    return [w.strip() for w in text.split() if w.strip()]


def _calculate_word_overlap(text_words: list[str], name_words: list[str]) -> list[str]:
    """Tìm các từ duy nhất trong text mà match với name_words (giữ thứ tự xuất hiện)."""
    name_words_lower = set(name_words)
    return list(dict.fromkeys(w for w in text_words if w in name_words_lower))


def _calculate_nickname_overlap(text_words: list[str], nickname: str | None) -> bool:
    """Kiểm tra nickname có xuất hiện trong text không."""
    if not nickname:
        return False

    nickname_words = _tokenize(nickname)
    # Check if any nickname word appears in text
    text_words_set = set(text_words)
    return any(w in text_words_set for w in nickname_words)


def _filter_subsumed_matches(matches: list[NameMatch]) -> list[NameMatch]:
    """Loại bỏ các match điểm thấp hơn mà toàn bộ matched_words đã bị bao trùm
    bởi một match điểm cao hơn.

    Ví dụ:
      - Text: "Bảo Trâm ăn ngon"
        * Nguyễn Bảo Trâm: matched={"bảo", "trâm"}, conf=0.67  → giữ
        * Nguyễn Gia Bảo:  matched={"bảo"},          conf=0.33  → bị bao trùm, loại
      - Text: "Gia Bảo và Lan ăn ngon"
        * Nguyễn Gia Bảo:  matched={"gia", "bảo"},   conf=0.67  → giữ
        * Lê Thị Lan:      matched={"lan"},          conf=0.33  → không giao nhau, giữ cả 2
      - Text: "Bảo ăn ngon" (có 2 bé Nguyễn Gia Bảo và Trần Minh Bảo)
        * Cả 2 cùng conf=0.33 → không có bé nào cao hơn → giữ cả 2 (ambiguous)
    """
    if len(matches) <= 1:
        return matches

    kept: list[NameMatch] = []
    for candidate in matches:
        cand_words = set(candidate.matched_words)
        is_subsumed = False
        if cand_words:
            for stronger in kept:
                if stronger.confidence > candidate.confidence + 1e-6:
                    if cand_words.issubset(set(stronger.matched_words)):
                        is_subsumed = True
                        break
        if not is_subsumed:
            kept.append(candidate)
    return kept


def match_single_text(
    text: str,
    children: list[Child],
    min_confidence: float = MIN_CONFIDENCE_THRESHOLD,
    include_ambiguous: bool = True,
) -> list[NameMatch]:
    """
    Match tất cả các bé với 1 đoạn text.

    Quy tắc đặt tên tiếng Việt:
    - Một bé chỉ được coi là match khi khớp **tên chính** (từ cuối cùng của
      ``full_name``) HOẶC khớp **nickname**. Không match chỉ dựa vào họ/tên đệm
      (ví dụ đọc "Bảo" hay "Gia Bảo" sẽ không match nhầm "Nguyễn Bảo Trâm").
    - Nếu một match điểm thấp có toàn bộ ``matched_words`` nằm gọn trong
      ``matched_words`` của match điểm cao hơn, match điểm thấp sẽ bị loại
      (ví dụ đọc "Bảo Trâm" chỉ chọn "Nguyễn Bảo Trâm", không dính "Nguyễn Gia Bảo").

    Args:
        text: Đoạn text cần match (VD: "Nguyễn Lan ăn ngon")
        children: Danh sách Child objects
        min_confidence: Ngưỡng confidence tối thiểu
        include_ambiguous: Nếu True, trả về tất cả bé có confidence >= min
                          Nếu False, chỉ trả về bé có confidence cao nhất

    Returns:
        List[NameMatch] - Danh sách các bé match được
    """
    if not text or not children:
        return []

    text_words = _tokenize(text)
    text_words_set = set(text_words)

    matches = []
    for child in children:
        full_name = child.full_name or ""
        name_words = _tokenize(full_name)

        if not name_words:
            continue

        # 1. Calculate name match (unique words) & check given name (từ cuối)
        matched_words = _calculate_word_overlap(text_words, name_words)
        has_given_name = name_words[-1] in text_words_set
        has_nickname = _calculate_nickname_overlap(text_words, child.nickname)

        # Bắt buộc khớp tên chính (từ cuối) hoặc nickname — tránh match nhầm
        # chỉ vì trùng họ ("Nguyễn") hoặc tên đệm ("Bảo" trong "Nguyễn Bảo Trâm").
        if not has_given_name and not has_nickname:
            continue

        # 2. Calculate confidence
        if matched_words:
            name_score = len(matched_words) / len(name_words)
            # Hỗ trợ tên >= 4 từ (vd "Nguyễn Thị Gia Bảo") khi cô chỉ gọi tên chính
            if has_given_name and name_score < min_confidence:
                name_score = min_confidence
            nickname_bonus = NICKNAME_BONUS if has_nickname else 0.0
            confidence = min(name_score + nickname_bonus, 1.0)
        else:
            # Chỉ gọi bằng nickname (không có từ nào trong full_name)
            confidence = NICKNAME_ONLY_CONFIDENCE

        # 3. Check minimum threshold
        if confidence < min_confidence:
            continue
        if not has_nickname and len(matched_words) < MIN_MATCHED_WORDS:
            continue

        matches.append(
            NameMatch(
                child_id=str(child.child_id),
                full_name=full_name,
                nickname=child.nickname,
                matched_words=matched_words,
                confidence=confidence,
            )
        )

    # Sort by confidence descending
    matches.sort(key=lambda x: -x.confidence)

    # Loại các match điểm thấp bị bao trùm bởi match điểm cao hơn
    matches = _filter_subsumed_matches(matches)

    if not include_ambiguous and len(matches) > 1:
        top_confidence = matches[0].confidence
        matches = [m for m in matches if abs(m.confidence - top_confidence) <= 1e-6]

    # Mark ambiguous (nếu có > 1 bé cùng confidence cao nhất)
    if len(matches) > 1 and include_ambiguous:
        top_confidence = matches[0].confidence
        top_count = sum(
            1 for x in matches if abs(x.confidence - top_confidence) <= 1e-6
        )
        for m in matches:
            m.is_ambiguous = (
                abs(m.confidence - top_confidence) <= 1e-6 and top_count > 1
            )

    return matches


def segment_and_match(
    transcript: str,
    children: list[Child],
    min_confidence: float = MIN_CONFIDENCE_THRESHOLD,
) -> list[SegmentMatch]:
    """
    Tách transcript thành các segment (theo dấu chấm/câu) và match từng segment.

    Args:
        transcript: Full transcript text
        children: Danh sách Child objects
        min_confidence: Ngưỡng confidence tối thiểu

    Returns:
        List[SegmentMatch] - Kết quả cho mỗi segment
    """
    import re

    if not transcript or not children:
        return []

    # Split by sentence boundaries
    segments = re.split(r"[.!?\n]+", transcript)
    segments = [s.strip() for s in segments if s.strip()]

    results = []
    for segment in segments:
        segment_matches = match_single_text(
            segment, children, min_confidence=min_confidence
        )

        is_ambiguous = (
            len(segment_matches) > 1
            and segment_matches[0].confidence == segment_matches[1].confidence
        )

        results.append(
            SegmentMatch(
                segment_text=segment,
                matches=segment_matches,
                is_ambiguous=is_ambiguous,
            )
        )

    return results


# =============== HIGH-LEVEL API ===============


def match_children_for_transcript(
    transcript: str,
    db: Session,
    class_id: str | None = None,
    min_confidence: float = MIN_CONFIDENCE_THRESHOLD,
) -> dict:
    """
    High-level API: Match tất cả bé trong lớp với transcript.

    Args:
        transcript: Full transcript text
        db: Database session
        class_id: Lọc theo class_id (optional)
        min_confidence: Ngưỡng confidence tối thiểu

    Returns:
        {
            "segments": [
                {
                    "text": "Nguyễn Lan ăn ngon",
                    "matches": [
                        {"child_id": "...", "full_name": "...", "confidence": 0.67, ...}
                    ],
                    "is_ambiguous": False
                },
                ...
            ],
            "unique_children_matched": ["child_id_1", "child_id_2", ...],
            "total_segments": 5,
            "segments_with_matches": 3,
            "ambiguous_segments": 1,
        }
    """
    # Get all children in class
    query = db.query(Child)
    if class_id:
        query = query.filter(Child.class_id == class_id)
    children = query.all()

    if not children:
        return {
            "segments": [],
            "unique_children_matched": [],
            "total_segments": 0,
            "segments_with_matches": 0,
            "ambiguous_segments": 0,
        }

    # Segment and match
    segment_results = segment_and_match(transcript, children, min_confidence)

    # Collect unique child IDs
    unique_children = set()
    for seg in segment_results:
        for m in seg.matches:
            unique_children.add(m.child_id)

    # Count stats
    segments_with_matches = sum(1 for s in segment_results if s.matches)
    ambiguous_segments = sum(1 for s in segment_results if s.is_ambiguous)

    return {
        "segments": [
            {
                "text": seg.segment_text,
                "matches": [
                    {
                        "child_id": m.child_id,
                        "full_name": m.full_name,
                        "nickname": m.nickname,
                        "matched_words": m.matched_words,
                        "confidence": round(m.confidence, 2),
                        "is_ambiguous": m.is_ambiguous,
                    }
                    for m in seg.matches
                ],
                "is_ambiguous": seg.is_ambiguous,
            }
            for seg in segment_results
        ],
        "unique_children_matched": list(unique_children),
        "total_segments": len(segment_results),
        "segments_with_matches": segments_with_matches,
        "ambiguous_segments": ambiguous_segments,
    }


def get_best_match_for_segment(
    segment_text: str,
    children: list[Child],
    min_confidence: float = 0.5,  # Higher threshold for "best" match
) -> NameMatch | None:
    """
    Lấy match tốt nhất cho 1 segment (confidence cao nhất, không ambiguous).

    Args:
        segment_text: Text cần match
        children: Danh sách Child objects
        min_confidence: Ngưỡng confidence (mặc định 50% cho best match)

    Returns:
        NameMatch hoặc None nếu không có match rõ ràng
    """
    matches = match_single_text(segment_text, children, min_confidence=min_confidence)

    # Chỉ trả về nếu có đúng 1 match cao nhất
    if not matches:
        return None

    # Nếu có nhiều match cùng confidence → ambiguous → không trả về
    if len(matches) > 1 and matches[0].confidence == matches[1].confidence:
        return None

    return matches[0]
