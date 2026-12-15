
import json
from pathlib import Path


INPUT_PATH = Path("data/finetuning/ext01_qa_candidates.jsonl")


def main():
    candidates = []

    with INPUT_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                candidates.append(json.loads(line))

    print("=" * 80)
    print(f"EXT-01 QA 후보 검토: 총 {len(candidates)}개")
    print("=" * 80)

    for item in candidates:
        print()
        print("-" * 80)
        print(f"후보 ID       : {item['candidate_id']}")
        print(f"원본 청크 ID  : {item['source_chunk_id']}")
        print(
            f"분할 정보     : "
            f"{item['source_segment']}/{item['source_segment_count']}"
        )
        print(f"페이지        : {item['source_pages']}")
        print(f"주제          : {item['topic']}")
        print(f"검토 플래그   : {item['review_flags']}")
        print(f"질문          : {item['candidate_question']}")
        print()
        print("[원문 내용]")
        print(item["source_context"][:700])

        if len(item["source_context"]) > 700:
            print("... (이하 생략)")

    print()
    print("=" * 80)
    print("검토 출력 완료")
    print("=" * 80)


if __name__ == "__main__":
    main()
