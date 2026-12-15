
"""Prepare EXT-01 Chapter 10 QA candidates with explicit chunk mapping."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any


INPUT_PATH = Path("data/processed/ext01_ch10_selected.jsonl")
OUTPUT_DIR = Path("data/finetuning")

OUTPUT_JSONL = OUTPUT_DIR / "ext01_qa_candidates.jsonl"
OUTPUT_CSV = OUTPUT_DIR / "ext01_qa_review.csv"


# 선택된 원본 청크 ID별 주제 지정
CHUNK_TOPICS = {
    "EXT-01_0829_9314435465": "chest_pain",
    "EXT-01_0830_fcbf2cdc37": "chest_pain",
    "EXT-01_0831_851019786b": "chest_pain",
    "EXT-01_0832_b6eddf92f7": "stroke",
    "EXT-01_0833_200ee0e8aa": "stroke",
    "EXT-01_0834_78d7fe666e": "stroke",
    "EXT-01_0835_d91b271b67": "asthma",
    "EXT-01_0836_d0452c5c7e": "asthma",
    "EXT-01_0837_e532c4e8ed": "anaphylaxis",
    "EXT-01_0838_5a49843e5c": "anaphylaxis",
    "EXT-01_0839_b537579fd1": "anaphylaxis",
    "EXT-01_0840_50c4ce1070": "seizure",
    "EXT-01_0841_7dfe987470": "shock",
    "EXT-01_0842_cb291d876f": "shock",
    "EXT-01_0843_83501057d1": "syncope",
}


TOPIC_QUESTIONS = {
    "chest_pain": (
        "성인에게 심근경색이 의심되는 가슴통증이 발생하면 "
        "어떻게 대응해야 하나요?"
    ),
    "stroke": (
        "성인에게 뇌졸중이 의심되는 증상이 나타나면 "
        "어떻게 대응해야 하나요?"
    ),
    "asthma": (
        "천식으로 호흡곤란을 겪는 사람을 발견하면 "
        "어떻게 도와야 하나요?"
    ),
    "anaphylaxis": (
        "아나필락시스가 의심되는 사람을 발견하면 "
        "어떻게 대응해야 하나요?"
    ),
    "seizure": (
        "주변 사람이 경련 발작을 일으키면 "
        "어떻게 응급처치해야 하나요?"
    ),
    "shock": (
        "쇼크가 의심되는 사람을 발견하면 "
        "어떻게 도와야 하나요?"
    ),
    "syncope": (
        "주변 사람이 실신했을 때 어떻게 대응해야 하나요?"
    ),
}


# 실제 소제목 경계가 섞인 세 청크만 분리
SPLIT_RULES = {
    "EXT-01_0834_78d7fe666e": {
        "marker": "3. 천식으로 인한 호흡곤란시 기관지확장제의 사용",
        "first_topic": "stroke",
        "second_topic": "asthma",
    },
    "EXT-01_0839_b537579fd1": {
        "marker": "5. 경련 발작",
        "first_topic": "anaphylaxis",
        "second_topic": "seizure",
    },
    "EXT-01_0842_cb291d876f": {
        "marker": "7. 실신",
        "first_topic": "shock",
        "second_topic": "syncope",
    },
}


REVIEW_FLAGS = {
    "medication": [
        "아스피린",
        "니트로글리세린",
        "에피네프린",
        "기관지확장제",
        "항경련제",
        "약물",
    ],
    "medical_procedure": [
        "산소 투여",
        "의료지도",
        "혈당 측정",
        "정맥 수액",
        "기관내 삽관",
        "정맥로",
    ],
}


def load_chunks(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(path)

    chunks = []

    with path.open("r", encoding="utf-8") as f:
        for line_number, line in enumerate(f, start=1):
            if not line.strip():
                continue

            try:
                chunks.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"{line_number}번째 줄 JSON 파싱 실패"
                ) from exc

    return chunks


def get_chunk_id(chunk: dict[str, Any]) -> str:
    return str(
        chunk.get("id")
        or chunk.get("chunk_id")
        or chunk.get("chunk_uid")
        or ""
    )


def get_chunk_text(chunk: dict[str, Any]) -> str:
    return str(
        chunk.get("page_content")
        or chunk.get("content")
        or chunk.get("text")
        or ""
    )


def get_metadata(chunk: dict[str, Any]) -> dict[str, Any]:
    return chunk.get("metadata") or {}


def clean_text(text: str) -> str:
    # 페이지 번호 단독 행 제거
    text = re.sub(r"(?m)^\s*\d{3}\s*$", "", text)

    # 반복 머리말 제거
    text = re.sub(
        r"(?m)^\s*(?:2025년 한국 심폐소생술 가이드라인|제10장 응급처치)\s*$",
        "",
        text,
    )

    # 첫 청크의 저자 정보 제거
    first_heading = re.search(
        r"1\.\s*성인 가슴통증 환자에 대한 응급처치",
        text,
    )

    if first_heading:
        text = text[first_heading.start():]

    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)

    return text.strip()


def split_chunk(
    chunk_id: str,
    text: str,
) -> list[tuple[str, str]]:
    """Return [(topic, segment_text), ...]."""

    if chunk_id not in CHUNK_TOPICS:
        raise ValueError(
            f"주제 매핑이 없는 청크입니다: {chunk_id}"
        )

    if chunk_id not in SPLIT_RULES:
        return [(CHUNK_TOPICS[chunk_id], text)]

    rule = SPLIT_RULES[chunk_id]
    marker = rule["marker"]

    position = text.find(marker)

    if position == -1:
        raise ValueError(
            f"분리 기준 소제목을 찾을 수 없습니다.\n"
            f"청크 ID: {chunk_id}\n"
            f"찾을 소제목: {marker}\n"
            f"원문 일부:\n{text[:1000]}"
        )

    first_text = text[:position].strip()
    second_text = text[position:].strip()

    if not first_text or not second_text:
        raise ValueError(
            f"분리 결과가 비어 있습니다: {chunk_id}"
        )

    return [
        (rule["first_topic"], first_text),
        (rule["second_topic"], second_text),
    ]


def detect_review_flags(text: str) -> list[str]:
    flags = []

    for flag, keywords in REVIEW_FLAGS.items():
        if any(keyword in text for keyword in keywords):
            flags.append(flag)

    return flags


def get_pages(metadata: dict[str, Any]) -> str:
    pages = metadata.get("page_numbers", [])

    if isinstance(pages, list):
        return ",".join(map(str, pages))

    return str(pages)


def build_candidates(
    chunks: list[dict[str, Any]],
) -> list[dict[str, Any]]:

    candidates = []

    for chunk in chunks:
        chunk_id = get_chunk_id(chunk)
        metadata = get_metadata(chunk)
        text = clean_text(get_chunk_text(chunk))

        if not chunk_id:
            raise ValueError("청크 ID가 비어 있습니다.")

        if not text:
            raise ValueError(f"본문이 비어 있습니다: {chunk_id}")

        segments = split_chunk(chunk_id, text)

        for segment_number, (topic, segment_text) in enumerate(
            segments,
            start=1,
        ):
            candidates.append({
                "source_chunk_id": chunk_id,
                "source_segment": segment_number,
                "source_segment_count": len(segments),
                "source_doc": metadata.get(
                    "source_doc",
                    "2025 한국 심폐소생술 가이드라인",
                ),
                "source_url": metadata.get("source_url", ""),
                "source_pages": get_pages(metadata),
                "section": metadata.get("section", ""),
                "topic": topic,
                "candidate_question": TOPIC_QUESTIONS[topic],
                "answer_draft": "",
                "source_context": segment_text,
                "review_flags": detect_review_flags(segment_text),
                "candidate_status": "pending_manual_review",
                "audience_review_status": "pending",
                "clinical_review_status": "not_reviewed",
                "usage_rights_review": "required_before_training",
                "training_eligible": False,
            })

    return candidates


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    chunks = load_chunks(INPUT_PATH)

    # 누락되거나 예상하지 못한 청크 확인
    actual_ids = {get_chunk_id(chunk) for chunk in chunks}
    expected_ids = set(CHUNK_TOPICS)

    missing = expected_ids - actual_ids
    unexpected = actual_ids - expected_ids

    if missing or unexpected:
        raise ValueError(
            f"청크 ID 불일치\n"
            f"누락된 ID: {sorted(missing)}\n"
            f"예상하지 못한 ID: {sorted(unexpected)}"
        )

    candidates = build_candidates(chunks)

    for index, candidate in enumerate(candidates, start=1):
        candidate["candidate_id"] = f"EXT01_QA_{index:04d}"

    with OUTPUT_JSONL.open("w", encoding="utf-8") as f:
        for candidate in candidates:
            f.write(
                json.dumps(candidate, ensure_ascii=False) + "\n"
            )

    csv_fields = [
        "candidate_id",
        "source_chunk_id",
        "source_segment",
        "source_segment_count",
        "source_pages",
        "topic",
        "candidate_question",
        "review_flags",
        "candidate_status",
        "audience_review_status",
        "clinical_review_status",
        "usage_rights_review",
        "training_eligible",
    ]

    with OUTPUT_CSV.open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as f:
        writer = csv.DictWriter(f, fieldnames=csv_fields)
        writer.writeheader()

        for candidate in candidates:
            row = candidate.copy()
            row["review_flags"] = ";".join(
                candidate["review_flags"]
            )
            writer.writerow({
                field: row.get(field, "")
                for field in csv_fields
            })

    topic_counts = {}

    for candidate in candidates:
        topic = candidate["topic"]
        topic_counts[topic] = topic_counts.get(topic, 0) + 1

    print("=" * 65)
    print("EXT-01 QA 후보 데이터 생성 완료")
    print("=" * 65)
    print(f"입력 청크: {len(chunks)}개")
    print(f"생성 QA 후보: {len(candidates)}개")
    print(f"분리된 원본 청크: {len(SPLIT_RULES)}개")
    print()
    print("[주제별 후보 수]")

    for topic, count in sorted(topic_counts.items()):
        print(f"{topic}: {count}개")

    print()
    print(f"JSONL: {OUTPUT_JSONL}")
    print(f"CSV: {OUTPUT_CSV}")
    print("자동 학습 승인: 0개")
    print("=" * 65)


if __name__ == "__main__":
    main()
