
"""Refine EXT-01 QA questions and assign audience scopes."""

import csv
import json
from pathlib import Path


INPUT_PATH = Path("data/finetuning/ext01_qa_candidates.jsonl")

OUTPUT_JSONL = Path("data/finetuning/ext01_qa_candidates_v2.jsonl")
OUTPUT_CSV = Path("data/finetuning/ext01_qa_review_v2.csv")


# 질문별 세분화 및 대상 독자 지정
# scope:
#   general_public
#   trained_first_aid_provider
#   professional_review_required

REFINEMENTS = {
    "EXT01_QA_0001": {
        "question": "심근경색이 의심될 때 나타날 수 있는 주요 증상은 무엇인가요?",
        "scope": "general_public",
        "notes": "증상 인지와 응급상황 판단에 초점을 둔다.",
    },
    "EXT01_QA_0002": {
        "question": "심근경색이 의심되는 가슴통증 환자를 발견하면 가장 먼저 해야 할 조치는 무엇인가요?",
        "scope": "general_public",
        "notes": "응급의료체계 활성화를 우선 안내한다. 아스피린은 알레르기, 출혈 위험, 의료진의 복용 금지 지시 등을 고려해야 하므로 별도 검토가 필요하다.",
    },
    "EXT01_QA_0003": {
        "question": "가슴통증 환자의 산소 투여와 니트로글리세린 사용에는 어떤 주의사항이 있나요?",
        "scope": "professional_review_required",
        "notes": "산소 투여 기준 및 응급구조사의 의료지도하 약물 투여 내용을 일반인의 행동 지침과 분리해야 한다. 환자 본인의 처방약 사용에 관한 내용도 별도 검토한다.",
    },
    "EXT01_QA_0004": {
        "question": "뇌졸중이 의심되는 사람을 발견했을 때 일반인이 해야 할 초기 대응은 무엇인가요?",
        "scope": "general_public",
        "notes": "신속한 119 신고, 안정적인 환경 유지, 의식과 호흡 관찰에 초점을 둔다.",
    },
    "EXT01_QA_0005": {
        "question": "FAST 검사법으로 뇌졸중 의심 증상을 어떻게 확인할 수 있나요?",
        "scope": "general_public",
        "notes": "얼굴, 팔, 언어, 시간의 의미와 비전형적 증상도 함께 검토한다.",
    },
    "EXT01_QA_0006": {
        "question": "급성 뇌졸중 환자의 산소 투여와 혈당 측정에는 어떤 기준과 제한이 있나요?",
        "scope": "professional_review_required",
        "notes": "산소포화도 기준과 혈당 측정 장비 및 훈련 요건을 다룬다. 일반인이 현장에서 수행할 행동으로 안내하지 않는다.",
    },
    "EXT01_QA_0007": {
        "question": "천식 발작이 발생했을 때 처방된 흡입기관지확장제의 사용을 어떻게 도울 수 있나요?",
        "scope": "general_public",
        "notes": "환자 본인에게 처방된 흡입기 사용을 돕는 범위로 제한한다.",
    },
    "EXT01_QA_0008": {
        "question": "천식 환자가 흡입기를 사용할 때 스페이서를 함께 사용하면 어떤 장점이 있나요?",
        "scope": "general_public",
        "notes": "스페이서의 역할과 사용 방법은 원문 근거를 확인한 뒤 설명한다. 임시 스페이서 제작을 무조건 권장하지 않는다.",
    },
    "EXT01_QA_0009": {
        "question": "일반인이 천식 발작 환자의 흡입기 사용을 도울 때 지켜야 할 주의사항은 무엇인가요?",
        "scope": "general_public",
        "notes": "환자 본인의 처방약만 사용하고, 호전되지 않거나 악화되면 119에 신고한다.",
    },
    "EXT01_QA_0010": {
        "question": "아나필락시스가 의심될 때 나타나는 주요 증상과 초기 대응은 무엇인가요?",
        "scope": "general_public",
        "notes": "증상 인지와 신속한 119 신고를 중심으로 한다. 에피네프린 사용은 자가주사기 처방 및 사용 교육 여부를 구분한다.",
    },
    "EXT01_QA_0011": {
        "question": "아나필락시스 환자의 에피네프린 자가주사기 사용과 추가 투여에는 어떤 주의사항이 있나요?",
        "scope": "trained_first_aid_provider",
        "notes": "자가주사기 사용 교육과 추가 투여 권고의 조건을 구분하고 임상 검토를 거친다.",
    },
    "EXT01_QA_0012": {
        "question": "아나필락시스 환자가 에피네프린 자가주사기를 사용할 수 있도록 주변 사람은 어떻게 도와야 하나요?",
        "scope": "general_public",
        "notes": "환자의 자가주사기 사용을 돕는 범위로 한정하고 즉시 119에 신고하도록 안내한다.",
    },
    "EXT01_QA_0013": {
        "question": "주변 사람이 경련 발작을 일으켰을 때 목격자가 우선적으로 해야 할 행동은 무엇인가요?",
        "scope": "general_public",
        "notes": "환자 곁에서 관찰하고 위험물을 치우며 안전하게 측면으로 돌려 눕히는 내용을 검토한다.",
    },
    "EXT01_QA_0014": {
        "question": "경련 발작 중 환자에게 해서는 안 되는 행동과 119 신고가 필요한 상황은 무엇인가요?",
        "scope": "general_public",
        "notes": "환자를 억제하거나 입에 물체를 넣는 행동을 피하는 내용과 신고 기준을 구분한다.",
    },
    "EXT01_QA_0015": {
        "question": "쇼크가 의심되는 환자에게 권고되는 기본 자세와 회복 자세는 무엇인가요?",
        "scope": "general_public",
        "notes": "환자의 상태와 호흡 여부에 따른 자세 적용 조건을 원문 전체에서 확인한다.",
    },
    "EXT01_QA_0016": {
        "question": "쇼크 환자에게 수동적 다리 올리기를 고려할 때 적용 조건과 주의사항은 무엇인가요?",
        "scope": "trained_first_aid_provider",
        "notes": "외상 및 척추 손상 위험, 호흡곤란, 상태 악화 여부를 고려해야 한다. 표준적인 필수 처치로 설명하지 않는다.",
    },
    "EXT01_QA_0017": {
        "question": "실신의 주요 원인과 실신 후 추가적인 평가가 필요한 이유는 무엇인가요?",
        "scope": "general_public",
        "notes": "심장성 실신 등 위험 원인과 실신으로 인한 2차 손상을 구분한다.",
    },
    "EXT01_QA_0018": {
        "question": "실신 전조증상이 나타났을 때 취할 수 있는 안전한 자세와 대처 방법은 무엇인가요?",
        "scope": "general_public",
        "notes": "안전한 자세와 신체 맞압력 조작법의 적용 조건 및 한계를 구분한다.",
    },
}


def load_candidates():
    if not INPUT_PATH.exists():
        raise FileNotFoundError(INPUT_PATH)

    candidates = []

    with INPUT_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                candidates.append(json.loads(line))

    return candidates


def refine_candidates(candidates):
    candidate_ids = {
        item["candidate_id"]
        for item in candidates
    }

    expected_ids = set(REFINEMENTS)

    missing = expected_ids - candidate_ids
    unexpected = candidate_ids - expected_ids

    if missing or unexpected:
        raise ValueError(
            f"후보 ID 불일치\n"
            f"누락: {sorted(missing)}\n"
            f"예상하지 못한 ID: {sorted(unexpected)}"
        )

    refined = []

    for item in candidates:
        candidate = item.copy()
        revision = REFINEMENTS[candidate["candidate_id"]]

        candidate["candidate_question"] = revision["question"]
        candidate["audience_scope"] = revision["scope"]
        candidate["audience_notes"] = revision["notes"]

        candidate["question_review_status"] = "pending_manual_review"

        # 기존 검토 상태 유지
        candidate["answer_draft"] = ""
        candidate["training_eligible"] = False

        refined.append(candidate)

    return refined


def save_jsonl(candidates):
    with OUTPUT_JSONL.open("w", encoding="utf-8") as f:
        for item in candidates:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")


def save_csv(candidates):
    fields = [
        "candidate_id",
        "source_chunk_id",
        "source_pages",
        "topic",
        "candidate_question",
        "audience_scope",
        "audience_notes",
        "question_review_status",
        "clinical_review_status",
        "usage_rights_review",
        "review_flags",
        "training_eligible",
    ]

    with OUTPUT_CSV.open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()

        for item in candidates:
            row = item.copy()
            row["review_flags"] = ";".join(
                item.get("review_flags", [])
            )

            writer.writerow({
                field: row.get(field, "")
                for field in fields
            })


def main():
    candidates = load_candidates()
    refined = refine_candidates(candidates)

    save_jsonl(refined)
    save_csv(refined)

    scope_counts = {}

    for item in refined:
        scope = item["audience_scope"]
        scope_counts[scope] = scope_counts.get(scope, 0) + 1

    print("=" * 65)
    print("EXT-01 QA 후보 질문 개선 완료")
    print("=" * 65)
    print(f"입력 후보: {len(candidates)}개")
    print(f"개선 후보: {len(refined)}개")
    print()
    print("[대상 독자별 후보 수]")

    for scope, count in sorted(scope_counts.items()):
        print(f"{scope}: {count}개")

    print()
    print(f"JSONL: {OUTPUT_JSONL}")
    print(f"CSV: {OUTPUT_CSV}")
    print("답변 초안: 아직 작성하지 않음")
    print("학습 승인: 0개")
    print("=" * 65)


if __name__ == "__main__":
    main()
