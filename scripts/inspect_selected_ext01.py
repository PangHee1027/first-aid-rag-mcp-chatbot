import json
from pathlib import Path

INPUT_PATH = Path(
    "data/processed/ext01_ch10_selected.jsonl"
)

with INPUT_PATH.open("r", encoding="utf-8") as f:
    chunks = [json.loads(line) for line in f if line.strip()]

print("=" * 70)
print(f"전체 선택 청크: {len(chunks)}개")
print("=" * 70)

for index, chunk in enumerate(chunks, start=1):
    metadata = chunk.get("metadata", {})

    print(f"\n[{index}/{len(chunks)}]")
    print("ID:", chunk.get("id"))
    print("페이지:", metadata.get("page_numbers"))
    print("섹션:", metadata.get("section"))
    print("내용 길이:", len(chunk.get("page_content", "")))
    print("-" * 70)
    print(chunk.get("page_content", ""))