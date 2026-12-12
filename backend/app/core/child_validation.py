"""Validation dùng chung cho ngày sinh / độ tuổi học sinh (2 đến 6 tuổi)."""

from __future__ import annotations

from datetime import date

from fastapi import HTTPException

from app.config import get_today

MIN_CHILD_AGE_YEARS = 2
MAX_CHILD_AGE_YEARS = 6


def subtract_years(ref: date, years: int) -> date:
    """Trừ đúng `years` năm lịch, xử lý an toàn ngày 29/02 -> 28/02 ở năm không nhuận."""
    target_year = ref.year - years
    try:
        return ref.replace(year=target_year)
    except ValueError:
        return date(target_year, 2, 28)


def validate_child_dob(
    dob: date | None,
    *,
    required: bool = True,
    today: date | None = None,
) -> date | None:
    """Kiểm tra ngày sinh bắt buộc và độ tuổi học sinh trong khoảng 2–6 tuổi."""
    if dob is None:
        if required:
            raise HTTPException(
                status_code=400,
                detail="Vui lòng nhập ngày sinh của học sinh (độ tuổi bắt buộc từ 2 đến 6 tuổi).",
            )
        return None

    ref_today = today or get_today()
    if dob > ref_today:
        raise HTTPException(
            status_code=400,
            detail="Ngày sinh của học sinh không thể là ngày trong tương lai.",
        )

    max_dob = subtract_years(ref_today, MIN_CHILD_AGE_YEARS)
    min_dob = subtract_years(ref_today, MAX_CHILD_AGE_YEARS)
    if dob > max_dob or dob < min_dob:
        raise HTTPException(
            status_code=400,
            detail="Độ tuổi của học sinh bắt buộc từ 2 đến 6 tuổi.",
        )

    return dob

