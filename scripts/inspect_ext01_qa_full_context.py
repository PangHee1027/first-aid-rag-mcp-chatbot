
import json
from pathlib import Path

INPUT_PATH = Path(
    "data/finetuning/ext01_qa_candidates_v2.jsonl"
)

OUTPUT_PATH = Path(
    "data/finetuning/ext01_qa_full_review.txt"
)

CONTEXT_KEYS = [
    "source_context",
    "context",
    "source_text",
    "content",
    "document",
]


def main():
    candidates = []

    with INPUT_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                candidates.append(json.loads(line))

    with OUTPUT_PATH.open("w", encoding="utf-8") as out:
        for item in candidates:
            context_key = next(
                (
                    key for key in CONTEXT_KEYS
                    if isinstance(item.get(key), str)
                    and item.get(key).strip()
                ),
                None,
            )

            out.write("=" * 80 + "\n")
            out.write(f"후보 ID: {item.get('candidate_id')}\n")
            out.write(f"주제: {item.get('topic')}\n")
            out.write(
                f"질문: {item.get('candidate_question')}\n"
            )
            out.write(
                f"대상 독자: {item.get('audience_scope')}\n"
            )
            out.write(f"원문 필드: {context_key}\n")
            out.write("-" * 80 + "\n")

            if context_key:
                out.write(item[context_key])
            else:
                out.write(
                    "원문 필드를 찾지 못했습니다.\n"
                    f"사용 가능한 필드: {list(item.keys())}\n"
                )

            out.write("\n\n")

    print(f"전체 후보: {len(candidates)}개")
    print(f"저장 위치: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
