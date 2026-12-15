
"""Prepare source chunks for RAG + Fine-Tuning QA generation."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Iterator


PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_INPUT = PROJECT_ROOT / "data" / "processed" / "chunks.jsonl"
DEFAULT_OUTPUT = (
    PROJECT_ROOT / "data" / "finetuning" / "qa_candidates.jsonl"
)

# QA 후보로 사용하기 어려운 문서성 콘텐츠
EXCLUDE_PATTERNS = [
    r"연\s*혁",
    r"위원회",
    r"위원\s*명단",
    r"저술위원회",
    r"참고문헌",
    r"목\s*차",
]

# 응급처치와 관련된 내용인지 판단하기 위한 기본 키워드
CONTENT_KEYWORDS = [
    "응급처치",
    "처치",
    "대처",
    "증상",
    "징후",
    "치료",
    "예방",
    "주의",
    "금기",
    "출혈",
    "지혈",
    "화상",
    "골절",
    "기도",
    "심폐소생술",
    "심장정지",
    "의식",
    "발작",
    "저체온증",
    "동상",
    "열사병",
    "온열질환",
]


def read_jsonl(path: Path) -> Iterator[dict[str, Any]]:
    """Read JSONL records."""
    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")

    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue

            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Invalid JSON at line {line_number}: {exc}"
                ) from exc

            yield record


def is_excluded_content(text: str) -> bool:
    """Exclude document metadata and non-instructional content."""
    return any(
        re.search(pattern, text, flags=re.IGNORECASE)
        for pattern in EXCLUDE_PATTERNS
    )


def has_relevant_content(text: str) -> bool:
    """Check whether the chunk contains first-aid related keywords."""
    return any(keyword in text for keyword in CONTENT_KEYWORDS)


def prepare_candidate(
    chunk: dict[str, Any],
) -> dict[str, Any] | None:
    """Convert one source chunk into a QA-generation candidate."""

    chunk_id = str(chunk.get("id", "")).strip()
    page_content = str(chunk.get("page_content", "")).strip()
    metadata = chunk.get("metadata") or {}

    if not chunk_id or not page_content:
        return None

    if is_excluded_content(page_content):
        return None

    if not has_relevant_content(page_content):
        return None

    return {
        "chunk_id": chunk_id,
        "source_doc_id": metadata.get("doc_id"),
        "source_doc": metadata.get("source_doc"),
        "page_content": page_content,
        "section": metadata.get("section"),
        "audience": metadata.get("audience"),
        "clinical_review_status": metadata.get(
            "clinical_review_status",
            "unknown",
        ),
        "usage_rights_review": metadata.get(
            "usage_rights_review",
            "unknown",
        ),
        "source_url": metadata.get("source_url"),
        "source_file": metadata.get("source_file"),
        "page_numbers": metadata.get("page_numbers", []),
        "review_status": "pending",
    }


def save_jsonl(
    records: list[dict[str, Any]],
    output_path: Path,
) -> None:
    """Save candidate records as JSONL."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", encoding="utf-8") as file:
        for record in records:
            file.write(
                json.dumps(record, ensure_ascii=False) + "\n"
            )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Prepare Fine-Tuning QA candidates."
    )

    parser.add_argument(
        "--input",
        default=str(DEFAULT_INPUT),
    )

    parser.add_argument(
        "--output",
        default=str(DEFAULT_OUTPUT),
    )

    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)

    if not input_path.is_absolute():
        input_path = PROJECT_ROOT / input_path

    if not output_path.is_absolute():
        output_path = PROJECT_ROOT / output_path

    total_count = 0
    candidates = []

    for chunk in read_jsonl(input_path):
        total_count += 1

        candidate = prepare_candidate(chunk)

        if candidate is not None:
            candidates.append(candidate)

    save_jsonl(candidates, output_path)

    print("========== QA Candidate Preparation ==========")
    print(f"Total chunks: {total_count}")
    print(f"Selected candidates: {len(candidates)}")
    print(f"Excluded chunks: {total_count - len(candidates)}")
    print(f"Output: {output_path}")


if __name__ == "__main__":
    main()
