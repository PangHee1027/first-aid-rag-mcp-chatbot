
import json
from pathlib import Path

INPUT_PATH = Path("data/finetuning/ext01_qa_candidates.jsonl")

with INPUT_PATH.open("r", encoding="utf-8") as f:
    candidates = [
        json.loads(line)
        for line in f
        if line.strip()
    ]

print("=" * 90)
print(f"전체 QA 후보: {len(candidates)}개")
print("=" * 90)

for item in candidates:
    topics = item["topics"]

    # 복수 주제 또는 질문이 생성되지 않은 후보만 확인
    if len(topics) > 1 or not item["candidate_question"]:
        print(f"\n후보 ID: {item['candidate_id']}")
        print(f"원본 청크: {item['source_chunk_id']}")
        print(f"페이지: {item['source_pages']}")
        print(f"감지 주제: {topics}")
        print(f"검토 플래그: {item['review_flags']}")
        print(f"질문 후보: {item['candidate_question'] or '(질문 생성 안 됨)'}")
        print("-" * 70)
        print(item["source_context"][:500])
        print()
