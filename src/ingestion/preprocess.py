#!/usr/bin/env python3
"""Clean parsed documents and create metadata-rich RAG chunks.

Run from the project root:
    python -m src.ingestion.preprocess

The generated chunks are retrieval candidates, not clinically approved answers.
Emergency-triage and contraindication labels are conservative text-derived
candidates and must be reviewed by a qualified person before production use.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[2]
INPUT_JSONL = ROOT / "data" / "processed" / "documents.jsonl"
OUTPUT_JSONL = ROOT / "data" / "processed" / "chunks.jsonl"
REPORT_CSV = ROOT / "data" / "processed" / "preprocess_report.csv"

SITUATION_PATTERNS: dict[str, tuple[str, ...]] = {
    "cpr": ("심폐소생술", "가슴압박", "인공호흡", "심정지", "심폐 소생"),
    "aed": ("자동심장충격기", "제세동기", "aed"),
    "choking": ("기도폐쇄", "기도 폐쇄", "이물질", "질식", "기도 막힘", "하임리히"),
    "burn": ("화상", "열화상", "화학 화상", "흡입 화상"),
    "fracture": ("골절", "염좌", "탈구", "부목", "삠"),
    "syncope": ("실신", "기절"),
    "seizure": ("경련", "발작", "뇌전증", "간질"),
    "bleeding": ("출혈", "지혈", "열상", "피가", "출혈량"),
    "wound": ("상처", "드레싱", "소독", "상처관리"),
    "heat_illness": ("온열질환", "열사병", "열탈진", "열경련", "열실신"),
    "cold_injury": ("한랭질환", "저체온증", "동상", "동창", "저체온"),
    "shock": ("쇼크", "순환부전"),
}

POSITIVE_119_PATTERNS = (
    r"119\s*(?:에|로)?\s*(?:즉시\s*)?(?:신고|연락)",
    r"즉시\s*119",
    r"구급차(?:를|가)?\s*(?:요청|부르|호출)",
    r"응급(?:의료)?\s*서비스(?:를|에)?\s*(?:요청|연락)",
)
NEGATIVE_119_PATTERNS = (
    r"119\s*(?:신고|연락)(?:는|가)?\s*필요하지\s*않",
    r"119\s*(?:신고|연락)(?:는|가)?\s*불필요",
)
CONTRAINDICATION_PATTERNS = (
    r"하지\s*마(?:세요|십시오|라)",
    r"\S+지\s*마(?:세요|십시오|라)",
    r"해서는\s*안\s*되",
    r"금지(?:합니다|한다|사항)?",
    r"금물",
    r"피해야\s*하",
    r"삼가(?:세요|야\s*하)",
    r"억지로\s*(?:먹이|움직|빼|당기|펼치)",
)


def now_local() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(f"Parsed documents not found: {path}. Run python -m src.ingestion.parse first.")
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSONL at {path}:{line_no}: {exc}") from exc
    return rows


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    text = text.replace("\u00a0", " ").replace("\u200b", "")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", text)
    text = re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _find_chunk_end(text: str, start: int, max_chars: int) -> int:
    """Find a readable end position without exceeding max_chars."""
    hard_end = min(start + max_chars, len(text))
    if hard_end == len(text):
        return hard_end

    # Prefer a paragraph/sentence/word boundary in the latter part of the window.
    floor = start + int(max_chars * 0.65)
    candidates = [
        (text.rfind("\n", floor, hard_end), 1),
        (text.rfind("다. ", floor, hard_end), 3),
        (text.rfind("요. ", floor, hard_end), 3),
        (text.rfind(". ", floor, hard_end), 2),
        (text.rfind("; ", floor, hard_end), 2),
        (text.rfind(" ", floor, hard_end), 1),
    ]
    position, width = max(candidates, key=lambda item: item[0])
    return position + width if position >= floor else hard_end


def _split_with_overlap(text: str, max_chars: int, overlap: int) -> list[tuple[int, int, str]]:
    """Return (start, end, text) chunks; overlap is local to this text only."""
    text = normalize_text(text)
    if not text:
        return []
    if len(text) <= max_chars:
        return [(0, len(text), text)]

    spans: list[tuple[int, int, str]] = []
    start = 0
    while start < len(text):
        end = _find_chunk_end(text, start, max_chars)
        if end <= start:
            end = min(start + max_chars, len(text))
        piece = text[start:end].strip()
        if piece:
            # Recalculate offsets after trimming leading/trailing whitespace.
            leading = len(text[start:end]) - len(text[start:end].lstrip())
            trailing_end = len(text[start:end].rstrip())
            actual_start = start + leading
            actual_end = start + trailing_end
            spans.append((actual_start, actual_end, piece))

        if end >= len(text):
            break

        next_start = max(start + 1, end - overlap)
        # Align the next chunk to a word boundary when possible. This only
        # reduces overlap and never moves it outside the current section.
        while next_start < end and text[next_start].isspace():
            next_start += 1
        if next_start < end and next_start > 0 and not text[next_start - 1].isspace():
            next_space = text.find(" ", next_start, end)
            next_newline = text.find("\n", next_start, end)
            boundaries = [x for x in (next_space, next_newline) if x >= 0]
            if boundaries:
                next_start = min(boundaries) + 1
        if next_start >= end:
            next_start = end
        start = next_start

    return spans


def _section_runs(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group only consecutive blocks having the exact same section label."""
    runs: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None

    for block_index, block in enumerate(blocks, start=1):
        block_text = normalize_text(str(block.get("text", "")))
        if not block_text:
            continue
        section = normalize_text(str(block.get("section", "본문"))) or "본문"
        page_number = block.get("page_number")

        if current is None or current["section"] != section:
            current = {
                "section": section,
                "text_parts": [],
                "spans": [],
                "block_indexes": [],
            }
            runs.append(current)

        separator = "\n\n" if current["text_parts"] else ""
        if separator:
            current["text_parts"].append(separator)
        start_offset = sum(len(part) for part in current["text_parts"])
        current["text_parts"].append(block_text)
        end_offset = start_offset + len(block_text)
        current["spans"].append({
            "start": start_offset,
            "end": end_offset,
            "page_number": page_number,
            "block_index": block_index,
        })
        current["block_indexes"].append(block_index)

    for run in runs:
        run["text"] = "".join(run.pop("text_parts"))
    return runs


def build_chunk_groups(blocks: list[dict[str, Any]], max_chars: int, overlap: int) -> list[dict[str, Any]]:
    """Create chunks without crossing source-section boundaries.

    Consecutive blocks with the same section label may be combined. A change
    in section always flushes the current run. Overlap is applied only between
    chunks produced from the same run, so text from another section can never
    leak into the overlap window.
    """
    chunks: list[dict[str, Any]] = []

    for run in _section_runs(blocks):
        text = run["text"]
        source_spans = run["spans"]
        section = run["section"]

        for start, end, piece in _split_with_overlap(text, max_chars, overlap):
            overlapping_sources = [
                source for source in source_spans
                if source["start"] < end and source["end"] > start
            ]
            pages = sorted({
                source["page_number"] for source in overlapping_sources
                if isinstance(source.get("page_number"), int)
            })
            block_indexes = list(dict.fromkeys(
                source["block_index"] for source in overlapping_sources
            ))
            chunks.append({
                "text": piece,
                "page_numbers": pages,
                "section": section,
                "source_block_indexes": block_indexes,
            })

    return chunks

def detect_situations(text: str, category: str) -> list[str]:
    normalized = text.lower()
    found = [name for name, patterns in SITUATION_PATTERNS.items() if any(pattern.lower() in normalized for pattern in patterns)]
    if found:
        return found
    fallback = {
        "CPR_AED": ["cpr", "aed"], "Choking": ["choking"], "Burns": ["burn"],
        "Fracture": ["fracture"], "Syncope": ["syncope"], "Seizure_Epilepsy": ["seizure"],
        "Laceration_Bleeding": ["bleeding"], "Wound_Care": ["wound"],
        "Heat_Illness": ["heat_illness"], "Cold_Injuries": ["cold_injury"],
    }
    return fallback.get(category, [])


def detect_target_groups(text: str, audience: str) -> list[str]:
    found: list[str] = []
    rules = {
        "infant": ("영아", "신생아", "생후"),
        "child": ("소아", "아동", "어린이", "유아", "소아·청소년"),
        "adult": ("성인", "어른", "성인 환자"),
    }
    for label, terms in rules.items():
        if any(term in text for term in terms):
            found.append(label)
    if not found and "일반인" in audience:
        found.append("general")
    return found


def detect_119_label(text: str) -> tuple[bool | None, str]:
    # This only labels explicit wording in a chunk. It is not a clinical triage model.
    if any(re.search(pattern, text, flags=re.IGNORECASE) for pattern in NEGATIVE_119_PATTERNS):
        return False, "explicit_no_119_wording"
    if any(re.search(pattern, text, flags=re.IGNORECASE) for pattern in POSITIVE_119_PATTERNS):
        return True, "explicit_119_wording_candidate"
    return None, "not_determined_from_text"


def contains_contraindication(text: str) -> bool:
    return any(re.search(pattern, text) for pattern in CONTRAINDICATION_PATTERNS)


def indexing_recommendation(document: dict[str, Any]) -> tuple[str, str]:
    audience = document.get("audience", "")
    rag_use = document.get("rag_use", "")
    doc_id = document.get("doc_id", "")
    if "의료진" in audience:
        return "section_review_required", "Source audience includes medical professionals; separate public-facing sections before indexing."
    if doc_id == "EXT-06" or "단독 근거로 사용하지" in rag_use:
        return "background_only", "Disease/background information only; do not use as a standalone first-aid instruction source."
    return "candidate_after_human_review", "Verify source rights, accuracy, audience, and section boundaries before production indexing."


def make_chunks(documents: list[dict[str, Any]], max_chars: int, overlap: int) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    all_chunks: list[dict[str, Any]] = []
    report: list[dict[str, str]] = []

    for document in documents:
        blocks = document.get("blocks") or ([{"section": "본문", "text": document.get("text", ""), "page_number": None}])
        groups = build_chunk_groups(blocks, max_chars=max_chars, overlap=overlap)
        recommendation, recommendation_reason = indexing_recommendation(document)
        document_chunk_count = 0

        for index, group in enumerate(groups, start=1):
            text = normalize_text(group["text"])
            if not text:
                continue
            doc_id = document.get("doc_id", "UNKNOWN")
            content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()[:10]
            chunk_id = f"{doc_id}_{index:04d}_{content_hash}"
            situation = detect_situations(text, document.get("category", ""))
            target_groups = detect_target_groups(text, document.get("audience", ""))
            is_emergency_119, triage_label_reason = detect_119_label(text)
            has_contraindication = contains_contraindication(text)
            page_numbers = group.get("page_numbers", [])

            metadata = {
                "doc_id": doc_id,
                "source_doc": document.get("title", ""),
                "category": document.get("category", ""),
                "situation": situation,
                "target_group": target_groups,
                "audience": document.get("audience", ""),
                "publisher": document.get("publisher", ""),
                "updated_at": document.get("updated_at", ""),
                "source_url": document.get("source_url", ""),
                "source_file": document.get("source_file", ""),
                "source_sha256": document.get("source_sha256", ""),
                "source_type": document.get("source_type", ""),
                "section": group.get("section", "본문"),
                "source_block_indexes": group.get("source_block_indexes", []),
                "page_numbers": page_numbers,
                "page_start": min(page_numbers) if page_numbers else None,
                "page_end": max(page_numbers) if page_numbers else None,
                "is_emergency_119": is_emergency_119,
                "triage_label_reason": triage_label_reason,
                "triage_label_status": "candidate_requires_human_review",
                "has_contraindication": has_contraindication,
                "contraindication_label_status": "candidate_requires_human_review" if has_contraindication else "not_detected_by_rules",
                "rag_use": document.get("rag_use", ""),
                "license_or_usage_note": document.get("license_or_usage_note", ""),
                "usage_rights_review": "required_before_public_or_commercial_use",
                "indexing_recommendation": recommendation,
                "indexing_recommendation_reason": recommendation_reason,
                "clinical_review_status": "not_reviewed",
                "extracted_at": document.get("extracted_at", ""),
                "preprocessed_at": now_local(),
            }
            all_chunks.append({
                "id": chunk_id,
                "page_content": text,
                "metadata": metadata,
            })
            document_chunk_count += 1

        report.append({
            "doc_id": document.get("doc_id", ""),
            "title": document.get("title", ""),
            "chunk_count": str(document_chunk_count),
            "status": "CHUNKED" if document_chunk_count else "NO_CHUNKS",
            "recommendation": recommendation,
            "source_file": document.get("source_file", ""),
        })

    return all_chunks, report


def run(input_path: Path, output_path: Path, report_path: Path, max_chars: int, overlap: int) -> int:
    if max_chars < 300:
        raise ValueError("--chunk-size must be at least 300 characters.")
    if overlap < 0 or overlap >= max_chars // 2:
        raise ValueError("--overlap must be >= 0 and less than half of --chunk-size.")

    documents = read_jsonl(input_path)
    chunks, report = make_chunks(documents, max_chars=max_chars, overlap=overlap)
    write_jsonl(output_path, chunks)

    report_path.parent.mkdir(parents=True, exist_ok=True)
    with report_path.open("w", encoding="utf-8-sig", newline="") as f:
        fields = ["doc_id", "title", "chunk_count", "status", "recommendation", "source_file"]
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(report)

    status_counts = Counter(row["status"] for row in report)
    print(f"Preprocess result: {len(chunks)} chunks from {len(documents)} documents.")
    print(f"Chunk file: {output_path}")
    print(f"Report:     {report_path}")
    print(f"Status:     {dict(status_counts)}")
    print("NOTE: Triage, contraindication, and indexing labels are provisional; human review is required.")
    return 0 if chunks else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Clean parsed documents and generate RAG-ready JSONL chunks.")
    parser.add_argument("--input", type=Path, default=INPUT_JSONL)
    parser.add_argument("--output", type=Path, default=OUTPUT_JSONL)
    parser.add_argument("--report", type=Path, default=REPORT_CSV)
    parser.add_argument("--chunk-size", type=int, default=1200, help="Maximum chunk size in characters (default: 1200).")
    parser.add_argument("--overlap", type=int, default=150, help="Overlap between chunks in characters (default: 150).")
    args = parser.parse_args()
    return run(args.input, args.output, args.report, args.chunk_size, args.overlap)


if __name__ == "__main__":
    raise SystemExit(main())
