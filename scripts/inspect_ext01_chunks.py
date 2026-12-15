import json
from pathlib import Path

CHUNKS_PATH = Path("data/processed/chunks.jsonl")

with CHUNKS_PATH.open("r", encoding="utf-8") as f:
    for line in f:
        chunk = json.loads(line)
        metadata = chunk.get("metadata", {})

        if metadata.get("doc_id") != "EXT-01":
            continue

        page_start = metadata.get("page_start")

        if page_start is None or page_start < 509:
            continue

        print("=" * 70)
        print("ID:", chunk.get("id"))
        print("Section:", metadata.get("section"))
        print("Pages:", metadata.get("page_numbers"))
        print("Content:")
        print(chunk.get("page_content", ""))