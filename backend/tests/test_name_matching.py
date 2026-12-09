"""Unit tests cho name_matching_service (phân biệt tên chính vs họ/tên đệm & subsumption)."""

from types import SimpleNamespace

from app.services.name_matching_service import match_single_text


def _child(child_id: str, full_name: str, nickname: str | None = None):
    return SimpleNamespace(
        child_id=child_id,
        full_name=full_name,
        nickname=nickname,
    )


class TestGivenNameAndSubsumption:
    def setup_method(self):
        self.gia_bao = _child("c-gia-bao", "Nguyễn Gia Bảo")
        self.bao_tram = _child("c-bao-tram", "Nguyễn Bảo Trâm")
        self.minh_anh = _child("c-minh-anh", "Nguyễn Minh Anh")
        self.thi_lan = _child("c-lan", "Lê Thị Lan", nickname="Bống")

    def test_given_name_bao_does_not_match_middle_name_bao_tram(self):
        children = [self.gia_bao, self.bao_tram]
        matches = match_single_text("Bảo ăn ngon hết suất", children)

        assert [m.child_id for m in matches] == ["c-gia-bao"]
        assert matches[0].is_ambiguous is False

    def test_gia_bao_only_matches_gia_bao(self):
        children = [self.gia_bao, self.bao_tram, self.minh_anh]
        matches = match_single_text("Gia Bảo ngủ trưa ngoan", children)

        assert [m.child_id for m in matches] == ["c-gia-bao"]
        assert matches[0].is_ambiguous is False

    def test_full_name_does_not_match_same_surname_children(self):
        children = [self.gia_bao, self.bao_tram, self.minh_anh]
        matches = match_single_text("Nguyễn Gia Bảo ăn ít", children)

        assert [m.child_id for m in matches] == ["c-gia-bao"]
        assert matches[0].confidence == 1.0

    def test_bao_tram_subsumes_gia_bao(self):
        children = [self.gia_bao, self.bao_tram]
        matches = match_single_text("Bảo Trâm vẽ tranh đẹp", children)

        assert [m.child_id for m in matches] == ["c-bao-tram"]
        assert matches[0].is_ambiguous is False

    def test_given_name_tram_only_matches_bao_tram(self):
        children = [self.gia_bao, self.bao_tram]
        matches = match_single_text("Trâm hôm nay vui vẻ", children)

        assert [m.child_id for m in matches] == ["c-bao-tram"]

    def test_two_children_same_given_name_ambiguous_on_single_word(self):
        minh_bao = _child("c-minh-bao", "Trần Minh Bảo")
        children = [self.gia_bao, minh_bao, self.bao_tram]

        matches = match_single_text("Bảo ăn ngon", children)

        assert {m.child_id for m in matches} == {"c-gia-bao", "c-minh-bao"}
        assert all(m.is_ambiguous for m in matches)

    def test_two_children_same_given_name_disambiguated_by_middle_name(self):
        minh_bao = _child("c-minh-bao", "Trần Minh Bảo")
        children = [self.gia_bao, minh_bao, self.bao_tram]

        matches = match_single_text("Gia Bảo ăn ngon", children)

        assert [m.child_id for m in matches] == ["c-gia-bao"]
        assert matches[0].is_ambiguous is False

    def test_two_distinct_children_in_same_segment_both_kept(self):
        children = [self.gia_bao, self.bao_tram, self.thi_lan]
        matches = match_single_text("Gia Bảo và Lan đều ăn ngon", children)

        assert {m.child_id for m in matches} == {"c-gia-bao", "c-lan"}

    def test_nickname_only_matches_child(self):
        children = [self.gia_bao, self.thi_lan]
        matches = match_single_text("Bé Bống ăn hết suất", children)

        assert [m.child_id for m in matches] == ["c-lan"]

    def test_four_word_name_matches_by_given_name(self):
        four_word = _child("c-4w", "Nguyễn Thị Gia Bảo")
        matches = match_single_text("Bảo ngủ ngoan", [four_word])

        assert [m.child_id for m in matches] == ["c-4w"]

    def test_repeated_word_does_not_inflate_score(self):
        matches = match_single_text("Bảo ơi Bảo ăn ngon", [self.gia_bao])

        assert len(matches) == 1
        assert matches[0].matched_words == ["bảo"]
        assert round(matches[0].confidence, 2) == 0.33


class TestSmartSplitNoPunctuation:
    def setup_method(self):
        self.gia_bao = _child("c-gia-bao", "Nguyễn Gia Bảo")
        self.bao_tram = _child("c-bao-tram", "Nguyễn Bảo Trâm")
        self.thi_lan = _child("c-lan", "Lê Thị Lan", nickname="Bống")
        self.van_minh = _child("c-minh", "Trần Văn Minh")

    def test_bao_va_lan_an_ngon_stays_single_segment(self):
        from app.services.extraction_service import _smart_split_transcript

        children = [self.gia_bao, self.bao_tram, self.thi_lan]
        segments = _smart_split_transcript("Bảo và Lan ăn ngon", children)

        assert segments == ["Bảo và Lan ăn ngon"]
        matches = match_single_text(segments[0], children)
        assert {m.child_id for m in matches} == {"c-gia-bao", "c-lan"}

    def test_bao_lan_an_ngon_stays_single_segment(self):
        from app.services.extraction_service import _smart_split_transcript

        children = [self.gia_bao, self.bao_tram, self.thi_lan]
        segments = _smart_split_transcript("Bảo Lan ăn ngon", children)

        assert segments == ["Bảo Lan ăn ngon"]
        matches = match_single_text(segments[0], children)
        assert {m.child_id for m in matches} == {"c-gia-bao", "c-lan"}

    def test_bao_va_lan_an_ngon_then_minh_ho_nhe_splits_correctly(self):
        from app.services.extraction_service import _smart_split_transcript

        children = [self.gia_bao, self.bao_tram, self.thi_lan, self.van_minh]
        segments = _smart_split_transcript(
            "Bảo và Lan ăn ngon Minh ho nhẹ", children
        )

        assert segments == ["Bảo và Lan ăn ngon", "Minh ho nhẹ"]
        assert {m.child_id for m in match_single_text(segments[0], children)} == {
            "c-gia-bao",
            "c-lan",
        }
        assert [m.child_id for m in match_single_text(segments[1], children)] == [
            "c-minh"
        ]

    def test_full_names_not_shattered_in_no_punctuation_transcript(self):
        from app.services.extraction_service import _smart_split_transcript

        children = [self.gia_bao, self.bao_tram]
        segments = _smart_split_transcript(
            "Nguyễn Gia Bảo ăn ngon Bảo Trâm ngủ ngoan", children
        )

        assert segments == ["Nguyễn Gia Bảo ăn ngon", "Bảo Trâm ngủ ngoan"]
        assert [m.child_id for m in match_single_text(segments[0], children)] == [
            "c-gia-bao"
        ]
        assert [m.child_id for m in match_single_text(segments[1], children)] == [
            "c-bao-tram"
        ]

    def test_time_starter_kept_with_subject(self):
        from app.services.extraction_service import _smart_split_transcript

        children = [self.gia_bao, self.thi_lan, self.van_minh]
        segments = _smart_split_transcript(
            "Hôm nay bé Bảo và bé Lan ăn ngon Minh ngủ ngoan", children
        )

        assert segments == ["Hôm nay bé Bảo và bé Lan ăn ngon", "Minh ngủ ngoan"]

    def test_rewind_over_subject_prefixes_keeps_previous_sentence_clean(self):
        from app.services.extraction_service import _smart_split_transcript

        ken = _child("c-ken", "Huỳnh Gia Hưng", nickname="Ken")
        bong = _child("c-bong", "Lê Ngọc Ánh", nickname="Bống")
        may = _child("c-may", "Phan Tuệ Nhi", nickname="Mây")
        children = [ken, bong, may]

        segments = _smart_split_transcript(
            "Bé Ken tự xúc ăn hết cơm Bé Bống ngủ một mạch hai tiếng Bé Mây vẽ tranh vui vẻ",
            children,
        )

        assert segments == [
            "Bé Ken tự xúc ăn hết cơm",
            "Bé Bống ngủ một mạch hai tiếng",
            "Bé Mây vẽ tranh vui vẻ",
        ]

    def test_does_not_rewind_over_time_words_like_an_sang(self):
        from app.services.extraction_service import _smart_split_transcript

        children = [self.van_minh, self.gia_bao]
        segments = _smart_split_transcript(
            "Minh ăn sáng Bảo ngủ ngoan", children
        )

        assert segments == ["Minh ăn sáng", "Bảo ngủ ngoan"]
