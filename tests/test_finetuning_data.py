from __future__ import annotations

import json
from pathlib import Path

from src.finetuning.prepare_ft_data import (
    has_relevant_content,
    is_excluded_content,
    prepare_candidate,
    read_jsonl,
)


def test_prepare_ft_data_filters_metadata_and_keeps_first_aid_chunks() -> None:
    assert is_excluded_content("2025년 한국 심폐소생술 가이드라인 개정 위원회 명단") is True
    assert is_excluded_content("참고문헌 1. 질병관리청 가이드라인") is True
    assert is_excluded_content("화상 부위는 흐르는 찬물로 식히고 물집을 터뜨리지 않습니다.") is False

    assert has_relevant_content("화상 응급처치 시 물집은 터뜨리지 않습니다.") is True
    assert has_relevant_content("일반적인 행정 공지 문구입니다.") is False


def test_prepare_candidate_and_read_jsonl(tmp_path: Path) -> None:
    sample_chunk = {
        "id": "EXT-03_0011",
        "page_content": "화상 응급처치에서는 환부를 흐르는 찬물로 20분 이상 식히고 물집을 터뜨리지 않습니다.",
        "metadata": {
            "doc_id": "EXT-03",
            "source_doc": "화상",
            "section": "치료",
        },
    }
    candidate = prepare_candidate(sample_chunk)
    assert candidate is not None
    assert candidate["chunk_id"] == "EXT-03_0011"

    jsonl_file = tmp_path / "chunks.jsonl"
    jsonl_file.write_text(json.dumps(sample_chunk, ensure_ascii=False) + "\n", encoding="utf-8")
    loaded = list(read_jsonl(jsonl_file))
    assert len(loaded) == 1
    assert loaded[0]["id"] == "EXT-03_0011"
