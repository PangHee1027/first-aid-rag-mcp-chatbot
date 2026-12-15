
"""Create an evidence-audit workspace for EXT-01 QA candidates.

This script preserves the original v3 data and creates:
- ext01_qa_candidates_v4.jsonl
- ext01_qa_evidence_audit.csv
- ext01_qa_evidence_report.txt

Evidence and clinical approval are always manual.
"""
from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
INPUT_PATH = ROOT / "data/finetuning/ext01_qa_candidates_v3.jsonl"
OUTPUT_JSONL = ROOT / "data/finetuning/ext01_qa_candidates_v4.jsonl"
OUTPUT_CSV = ROOT / "data/finetuning/ext01_qa_evidence_audit.csv"
OUTPUT_REPORT = ROOT / "data/finetuning/ext01_qa_evidence_report.txt"


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(f"입력 파일이 없습니다: {path}")

    rows = []
    with path.open("r", encoding="utf-8") as f:
        for line_number, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"JSON 오류: {line_number}번째 줄 - {exc}"
                ) from exc
    return rows


def normalize_pages(value: Any) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    return [str(value)]


def prepare_candidate(row: dict[str, Any]) -> dict[str, Any]:
    candidate = dict(row)

    chunk_id = candidate.get("source_chunk_id")
    pages = normalize_pages(candidate.get("source_pages"))

    # Record the currently linked source without claiming it is sufficient.
    candidate["supporting_source_chunk_ids"] = (
        [chunk_id] if chunk_id else []
    )
    candidate["supporting_source_pages"] = pages

    # Evidence verification is a separate review dimension.
    candidate["evidence_status"] = "pending_manual_review"
    candidate["evidence_notes"] = ""

    # Never automatically approve clinical content or training use.
    candidate["clinical_review_status"] = candidate.get(
        "clinical_review_status", "not_reviewed"
    )
    candidate["training_eligible"] = False

    return candidate


def validate_candidates(rows: list[dict[str, Any]]) -> list[str]:
    issues = []
    seen_ids = set()

    for row in rows:
        candidate_id = row.get("candidate_id", "<missing ID>")

        if candidate_id in seen_ids:
            issues.append(f"{candidate_id}: 중복 candidate_id")
        seen_ids.add(candidate_id)

        required_fields = [
            "source_chunk_id",
            "source_pages",
            "source_context",
            "candidate_question",
            "answer_draft",
        ]

        for field in required_fields:
            if row.get(field) in (None, ""):
                issues.append(f"{candidate_id}: {field} 누락")

        if not row.get("source_context", "").strip():
            issues.append(f"{candidate_id}: 원문 내용이 비어 있음")

    return issues


def write_jsonl(rows: list[dict[str, Any]], path: Path) -> None:
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_audit_csv(rows: list[dict[str, Any]], path: Path) -> None:
    fieldnames = [
        "candidate_id",
        "topic",
        "candidate_question",
        "answer_draft",
        "source_chunk_id",
        "source_segment",
        "source_segment_count",
        "source_doc",
        "source_url",
        "source_pages",
        "source_context",
        "evidence_status",
        "evidence_notes",
        "clinical_review_status",
        "usage_rights_review",
        "training_eligible",
    ]

    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=fieldnames,
            extrasaction="ignore",
        )
        writer.writeheader()

        for row in rows:
            output = dict(row)
            output["source_pages"] = ", ".join(
                normalize_pages(row.get("source_pages"))
            )
            writer.writerow(output)


def write_report(
    rows: list[dict[str, Any]],
    issues: list[str],
    path: Path,
) -> None:
    topic_counts = Counter(row.get("topic", "unknown") for row in rows)

    lines = [
        "=" * 65,
        "EXT-01 QA 원문 근거 검토 준비 보고서",
        "=" * 65,
        f"전체 후보: {len(rows)}개",
        f"검증 준비 상태: {len(rows)}개",
        "근거 검토 승인: 0개 (수동 검토 전)",
        "임상 검토 승인: 0개 (별도 검토 필요)",
        "학습 승인: 0개",
        "",
        "[주제별 후보 수]",
    ]

    for topic, count in sorted(topic_counts.items()):
        lines.append(f"- {topic}: {count}개")

    lines.extend([
        "",
        "[데이터 구조 검사]",
        f"발견된 문제: {len(issues)}개",
    ])

    if issues:
        lines.extend(f"- {issue}" for issue in issues)
    else:
        lines.append("- 필수 필드 누락 및 candidate_id 중복 없음")

    lines.extend([
        "",
        "[검토 안내]",
        "1. CSV에서 질문, 답변, 원문을 함께 확인합니다.",
        "2. 답변의 각 핵심 주장에 원문 근거가 있는지 확인합니다.",
        "3. 다른 청크의 근거가 필요하면 supporting source를 추가 기록합니다.",
        "4. 원문만으로 확인할 수 없는 내용은 별도 표시합니다.",
        "5. 임상 검토 및 사용 권한 검토는 별도로 진행합니다.",
        "",
        "주의: 이 보고서는 임상적 정확성이나 학습 이용 권한을 승인하지 않습니다.",
    ])

    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    print("=" * 65)
    print("EXT-01 QA 원문 근거 검토 파일 생성")
    print("=" * 65)

    original_rows = load_jsonl(INPUT_PATH)

    if not original_rows:
        raise ValueError("입력 JSONL에 후보가 없습니다.")

    issues = validate_candidates(original_rows)
    audited_rows = [prepare_candidate(row) for row in original_rows]

    OUTPUT_JSONL.parent.mkdir(parents=True, exist_ok=True)

    write_jsonl(audited_rows, OUTPUT_JSONL)
    write_audit_csv(audited_rows, OUTPUT_CSV)
    write_report(audited_rows, issues, OUTPUT_REPORT)

    print(f"입력 후보: {len(original_rows)}개")
    print(f"근거 검토 준비: {len(audited_rows)}개")
    print(f"구조 검사 문제: {len(issues)}개")
    print()
    print("[생성 파일]")
    print(f"- {OUTPUT_JSONL.relative_to(ROOT)}")
    print(f"- {OUTPUT_CSV.relative_to(ROOT)}")
    print(f"- {OUTPUT_REPORT.relative_to(ROOT)}")
    print()
    print("학습 승인: 0개")
    print("임상 검토 및 사용 권한 검토는 별도 진행")


if __name__ == "__main__":
    main()
