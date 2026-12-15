#!/usr/bin/env python3
"""Validate section-preserving chunks after preprocessing.

Run from the project root:
    python scripts/validate_chunks.py
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate generated RAG chunks.")
    parser.add_argument("--input", type=Path, default=Path("data/processed/chunks.jsonl"))
    parser.add_argument("--max-chars", type=int, default=1200)
    args = parser.parse_args()

    if not args.input.exists():
        raise FileNotFoundError(f"Chunk file not found: {args.input}")

    per_doc: dict[str, list[dict]] = defaultdict(list)
    errors: list[str] = []
    count = 0

    with args.input.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                chunk = json.loads(line)
            except json.JSONDecodeError as exc:
                errors.append(f"line {line_no}: invalid JSON: {exc}")
                continue

            count += 1
            text = chunk.get("page_content", "")
            metadata = chunk.get("metadata", {})
            doc_id = str(metadata.get("doc_id", "UNKNOWN"))
            section = str(metadata.get("section", "")).strip()

            if not isinstance(text, str) or not text.strip():
                errors.append(f"line {line_no}: empty page_content")
                continue
            if len(text) > args.max_chars:
                errors.append(
                    f"line {line_no}: {len(text)} chars exceeds {args.max_chars}"
                )
            if not section:
                errors.append(f"line {line_no}: missing metadata.section")
            if " / " in section:
                errors.append(
                    f"line {line_no}: section looks like merged labels: {section}"
                )
            if "source_block_indexes" not in metadata:
                errors.append(f"line {line_no}: missing source_block_indexes")

            per_doc[doc_id].append(chunk)

    print(f"Input: {args.input}")
    print(f"Total chunks: {count}")
    print("\nPer-document summary:")
    for doc_id, chunks in sorted(per_doc.items()):
        sections = {c.get("metadata", {}).get("section", "") for c in chunks}
        lengths = [len(c.get("page_content", "")) for c in chunks]
        print(
            f"  {doc_id}: chunks={len(chunks)}, sections={len(sections)}, "
            f"min_chars={min(lengths)}, max_chars={max(lengths)}"
        )

    if errors:
        print(f"\nVALIDATION FAILED: {len(errors)} issue(s)")
        for error in errors[:50]:
            print(f"  - {error}")
        if len(errors) > 50:
            print(f"  ... and {len(errors) - 50} more")
        return 1

    print("\nVALIDATION PASSED: all chunks are within limits and have section provenance.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
