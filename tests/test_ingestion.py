from __future__ import annotations

from src.ingestion.validate import validate_chunks


def test_validate_chunks_passes_clean_emergency_chunks() -> None:
    chunks = [
        {
            "chunk_id": "EXT-03_0001",
            "text": "화상 부위는 흐르는 찬물로 20분 이상 충분히 식히고 물집은 터뜨리지 않습니다.",
            "metadata": {"source_type": "external", "doc_name": "화상"},
        },
        {
            "chunk_id": "INT-01_0001",
            "text": "의식이 없고 정상 호흡이 없으면 즉시 119에 신고하고 가슴압박을 시작합니다.",
            "metadata": {"source_type": "internal", "doc_name": "내부 응급 안전 정책"},
        },
    ]

    report = validate_chunks(chunks)
    assert report.passed is True
    assert report.error_count == 0
    assert report.warning_count == 0


def test_validate_chunks_flags_empty_and_invalid_source_type() -> None:
    chunks = [
        {
            "chunk_id": "bad_1",
            "text": "   ",
            "metadata": {"source_type": "external", "doc_name": "화상"},
        },
        {
            "chunk_id": "bad_2",
            "text": "유효한 길이의 응급처치 텍스트이지만 출처 타입이 잘못되었습니다.",
            "metadata": {"source_type": "invalid_type", "doc_name": "unknown"},
        },
    ]

    report = validate_chunks(chunks)
    assert report.passed is False
    codes = {issue.code for issue in report.issues}
    assert "EMPTY_TEXT" in codes
    assert "INVALID_SOURCE_TYPE" in codes
