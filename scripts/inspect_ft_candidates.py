
import json
from collections import Counter
from pathlib import Path

path = Path("data/finetuning/qa_candidates.jsonl")

candidates = []

with path.open("r", encoding="utf-8") as f:
    for line in f:
        candidates.append(json.loads(line))

print(f"전체 후보: {len(candidates)}")

print("\n========== 문서별 후보 수 ==========")
print(Counter(x.get("source_doc_id") for x in candidates))

print("\n========== 임상 검토 상태 ==========")
print(Counter(x.get("clinical_review_status") for x in candidates))

print("\n========== 이용 권리 검토 상태 ==========")
print(Counter(x.get("usage_rights_review") for x in candidates))

print("\n========== 후보 데이터 샘플 ==========")
for item in candidates[:5]:
    print(json.dumps(item, ensure_ascii=False, indent=2))
