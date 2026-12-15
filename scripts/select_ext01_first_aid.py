"""Select Chapter 10 first-aid chunks from EXT-01."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

INPUT_PATH = ROOT / "data/processed/chunks.jsonl"
OUTPUT_PATH = ROOT / "data/processed/ext01_ch10_selected.jsonl"

DOC_ID = "EXT-01"
START_PAGE = 509
END_PAGE = 521


def parse_page(value):
    """Extract a page number from numeric or string metadata."""
    if value is None:
        return None

    match = re.search(r"\d+", str(value))
    return int(match.group()) if match else None


def get_pages(metadata):
    raw_pages = metadata.get("page_numbers", [])

    if isinstance(raw_pages, list):
        pages = [
            page for value in raw_pages
            if (page := parse_page(value)) is not None
        ]
        if pages:
            return pages

    page_start = parse_page(metadata.get("page_start"))
    return [page_start] if page_start is not None else []


def main():
    selected = []

    with INPUT_PATH.open("r", encoding="utf-8") as file:
        for line in file:
            chunk = json.loads(line)
            metadata = chunk.get("metadata", {})

            if metadata.get("doc_id") != DOC_ID:
                continue

            pages = get_pages(metadata)

            if not pages:
                continue

            # 청크에 포함된 모든 페이지가 제10장 본문 범위에 있어야 함
            if all(START_PAGE <= page <= END_PAGE for page in pages):
                selected.append(chunk)

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    with OUTPUT_PATH.open("w", encoding="utf-8") as file:
        for chunk in selected:
            file.write(json.dumps(chunk, ensure_ascii=False) + "\n")

    print("=" * 60)
    print("EXT-01 제10장 청크 추출 완료")
    print(f"선택된 청크 수: {len(selected)}")
    print(f"대상 페이지: PDF {START_PAGE}~{END_PAGE}")
    print(f"저장 위치: {OUTPUT_PATH}")

    print("\n페이지별 청크 수:")
    page_counts = {}

    for chunk in selected:
        pages = get_pages(chunk.get("metadata", {}))
        for page in pages:
            page_counts[page] = page_counts.get(page, 0) + 1

    for page in sorted(page_counts):
        print(f"PDF {page}: {page_counts[page]}개")


if __name__ == "__main__":
    main()