
import json
from pathlib import Path

DOC_PATH = Path("data/processed/documents.jsonl")

print("=" * 70)
print("DOCUMENT QUALITY INSPECTION")
print("=" * 70)

with DOC_PATH.open(encoding="utf-8") as f:
    for line in f:
        if not line.strip():
            continue

        doc = json.loads(line)

        doc_id = doc.get("doc_id")
        title = doc.get("title")
        warnings = doc.get("warnings", [])
        blocks = doc.get("blocks", [])

        print(f"\n[{doc_id}] {title}")
        print(f"전체 글자 수: {len(doc.get('text', '')):,}")
        print(f"블록 수: {len(blocks)}")
        print(f"경고: {warnings}")

        for i, block in enumerate(blocks, 1):
            if not isinstance(block, dict):
                print(f"  Block {i}: 비정상 형식")
                continue

            text = next(
                (
                    block.get(key)
                    for key in ("text", "content", "page_content")
                    if isinstance(block.get(key), str)
                ),
                ""
            )

            print(
                f"  Block {i}: "
                f"section={block.get('section', 'N/A')}, "
                f"chars={len(text):,}"
            )

            if doc_id == "EXT-10":
                print(f"    미리보기: {text[:250]}")

print("\n검사 완료")
