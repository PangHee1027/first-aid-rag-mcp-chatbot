
"""Validate EXT-01 QA candidates v5 and export review CSV."""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path


INPUT_PATH = Path("data/finetuning/ext01_qa_candidates_v5.jsonl")
CSV_PATH = Path("data/finetuning/ext01_qa_final_review.csv")
REPORT_PATH = Path("data/finetuning/ext01_qa_v5_validation_report.txt")

EXPECTED_COUNT = 18

REQUIRED_FIELDS = [
    "candidate_id",
    "topic",
    "candidate_question",
    "answer_draft",
    "source_chunk_id",
    "source_doc",
    "source_pages",
    "source_context",
    "clinical_review_status",
    "usage_rights_review",
    "training_eligible",
]


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        raise FileNotFoundError(f"파일을 찾을 수 없습니다: {path}")

    rows = []

    with path.open("r", encoding="utf-8") as f:
        for line_number, line in enumerate(f, 1):
            if not line.strip():
                continue

            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"{line_number}번째 줄 JSON 오류: {exc}"
                ) from exc

    return rows


def main():
    rows = load_jsonl(INPUT_PATH)

    errors = []
    warnings = []

    # 1. 전체 후보 개수
    if len(rows) != EXPECTED_COUNT:
        errors.append(
            f"후보 개수 불일치: 예상 {EXPECTED_COUNT}, 실제 {len(rows)}"
        )

    # 2. ID 중복 검사
    ids = [row.get("candidate_id") for row in rows]
    duplicates = [
        candidate_id
        for candidate_id, count in Counter(ids).items()
        if candidate_id is None or count > 1
    ]

    if duplicates:
        errors.append(f"후보 ID 누락 또는 중복: {duplicates}")

    # 3. 필수 필드 검사
    for row in rows:
        candidate_id = row.get("candidate_id", "UNKNOWN")

        for field in REQUIRED_FIELDS:
            value = row.get(field)

            if value is None or value == "" or value == []:
                errors.append(
                    f"{candidate_id}: 필수 필드 누락 - {field}"
                )

    # 4. 임상 검토 상태
    clinical_statuses = Counter(
        row.get("clinical_review_status") for row in rows
    )

    # 5. 학습 승인 상태
    approved = [
        row.get("candidate_id")
        for row in rows
        if row.get("training_eligible") is True
    ]

    if approved:
        errors.append(
            f"임상/권한 검토 전 학습 승인 후보 발견: {approved}"
        )

    # 6. 답변 검토 상태
    missing_review_status = [
        row.get("candidate_id")
        for row in rows
        if not row.get("answer_review_status")
    ]

    if missing_review_status:
        errors.append(
            f"답변 검토 상태 누락: {missing_review_status}"
        )

    # 7. 출처 문맥의 존재 확인
    for row in rows:
        context = row.get("source_context", "")

        if len(context.strip()) < 30:
            warnings.append(
                f"{row.get('candidate_id')}: 원문 문맥이 짧습니다."
            )

    # 8. 검토용 CSV
    csv_fields = [
        "candidate_id",
        "topic",
        "candidate_question",
        "answer_draft",
        "answer_limitation",
        "source_doc",
        "source_chunk_id",
        "source_pages",
        "evidence_status",
        "evidence_notes",
        "question_review_status",
        "answer_review_status",
        "clinical_review_status",
        "usage_rights_review",
        "training_eligible",
    ]

    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)

    with CSV_PATH.open(
        "w", encoding="utf-8-sig", newline=""
    ) as f:
        writer = csv.DictWriter(
            f,
            fieldnames=csv_fields,
            extrasaction="ignore",
        )
        writer.writeheader()

        for row in rows:
            writer.writerow(row)

    # 9. 검증 보고서
    lines = [
        "=" * 65,
        "EXT-01 QA v5 검증 보고서",
        "=" * 65,
        f"전체 후보: {len(rows)}",
        f"중복 ID: {len(duplicates)}",
        f"학습 승인 후보: {len(approved)}",
        "",
        "[임상 검토 상태]",
    ]

    for status, count in clinical_statuses.items():
        lines.append(f"{status}: {count}")

    lines += [
        "",
        f"[오류] {len(errors)}건",
        *[f"- {item}" for item in errors],
        "",
        f"[경고] {len(warnings)}건",
        *[f"- {item}" for item in warnings],
        "",
        f"CSV: {CSV_PATH}",
    ]

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")

    print("\n".join(lines))

    if errors:
        raise SystemExit("\n검증 실패: 오류를 수정해야 합니다.")

    print("\n검증 통과!")


if __name__ == "__main__":
    main()
