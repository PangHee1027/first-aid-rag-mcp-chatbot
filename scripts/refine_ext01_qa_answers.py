
"""Refine selected EXT-01 QA answer drafts.

Input:
    data/finetuning/ext01_qa_candidates_v4.jsonl

Output:
    data/finetuning/ext01_qa_candidates_v5.jsonl
"""

from __future__ import annotations

import json
from pathlib import Path


INPUT_PATH = Path("data/finetuning/ext01_qa_candidates_v4.jsonl")
OUTPUT_PATH = Path("data/finetuning/ext01_qa_candidates_v5.jsonl")

REVISIONS = {
    "EXT01_QA_0011": {
        "answer_draft": (
            "에피네프린 자가주사기는 아나필락시스 병력이 있는 환자에게 "
            "처방될 수 있습니다. 환자는 평소 자가주사기의 사용 방법을 "
            "교육받아야 하며, 응급처치 제공자 역시 아나필락시스와 "
            "자가주사기 사용 방법에 관한 교육을 받아야 합니다. "
            "아나필락시스가 의심되면 즉시 119에 신고하고, 추가 투여가 "
            "필요한지는 환자의 상태와 처방 및 교육받은 지침에 따라 "
            "판단해야 합니다."
        ),
        "answer_limitation": (
            "이 후보의 원문 문맥에는 추가 투여의 구체적인 시간 기준이 "
            "포함되어 있지 않으므로, 재투여 시간이나 횟수를 단정하지 않는다. "
            "약물 투여는 처방 및 교육받은 절차와 응급의료체계의 지침을 따른다."
        ),
    },

    "EXT01_QA_0014": {
        "answer_draft": (
            "경련 중인 환자를 억지로 붙잡거나 움직임을 억제해서는 안 됩니다. "
            "입에 물체를 넣거나 손가락을 깊숙이 넣어서는 안 되며, "
            "발작 중 항경련제나 해열제를 바로 투여하지 않습니다. "
            "가능하면 발작 시작 시각과 지속 시간을 관찰하고 주변 위험물을 "
            "치워 부상을 예방합니다. 처음 발생한 발작, 5분 이상 지속되는 "
            "발작, 의식 회복 없이 반복되는 발작, 호흡 장애나 질식, "
            "물속에서 발생한 발작, 외상이 동반된 경우에는 119에 신고해야 "
            "합니다. 임신 중 발작이나 생후 6개월 미만 영아의 발작도 "
            "119 신고가 필요한 상황입니다. 발작이 멈춘 후에도 5~10분 내에 "
            "의식이 회복되지 않으면 119에 신고합니다. 의식이 없고 정상적인 "
            "호흡이 없다면 심정지 가능성을 고려해 119에 신고하고 "
            "심폐소생술을 시작하며 구급상황요원의 지시를 따릅니다."
        ),
        "answer_limitation": (
            "발작 중 환자를 억제하거나 입에 물체를 넣지 않는다. "
            "정상 호흡 여부를 확인하고, 의식이 없고 정상 호흡이 없으면 "
            "즉시 119 신고와 심폐소생술을 시행한다."
        ),
    },

    "EXT01_QA_0018": {
        "answer_draft": (
            "실신 전 어지럼증, 무력감, 눈앞이 캄캄해짐, 구역감, 발한, "
            "창백함 등이 나타날 수 있습니다. 이런 전조증상이 있으면 "
            "넘어져 다치지 않도록 즉시 앉거나 눕는 것이 좋습니다. "
            "미주신경성 또는 기립성 실신과 같은 일부 상황에서는 쪼그려 "
            "앉기, 다리 교차 후 근육에 힘주기, 양손을 맞잡아 당기기 등의 "
            "신체 맞압력 조작법을 고려할 수 있습니다. 다만 전조증상이 "
            "매우 짧거나 고령인 경우에는 적용이 어려울 수 있으며, "
            "심근경색이나 뇌졸중 등 응급질환의 신고와 치료를 지연해서는 "
            "안 됩니다. 실신한 사람을 발견하면 의식과 호흡을 확인합니다. "
            "의식이 없고 정상적인 호흡이 없다면 119에 신고하고 "
            "심폐소생술을 시작합니다. 심폐소생술이 필요한 상황은 아니지만 "
            "의식이 회복되지 않거나 구토하는 경우에는 기도 보호를 위해 "
            "회복 자세를 고려합니다. 의식이 회복된 뒤에도 갑자기 일어나지 "
            "말고 몇 분간 안정을 취하도록 합니다."
        ),
        "answer_limitation": (
            "신체 맞압력 조작법은 모든 실신에 적용되는 방법이 아니다. "
            "주로 미주신경성 또는 기립성 실신의 전조증상에서 고려하며, "
            "심근경색이나 뇌졸중 등 응급질환의 신고와 치료를 지연해서는 안 된다. "
            "의식과 정상 호흡 여부를 먼저 확인한다."
        ),
    },
}


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        raise FileNotFoundError(f"입력 파일을 찾을 수 없습니다: {path}")

    rows = []
    with path.open("r", encoding="utf-8") as f:
        for line_number, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"{line_number}번째 줄 JSON 파싱 실패: {exc}"
                ) from exc

    return rows


def save_jsonl(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def main() -> None:
    rows = load_jsonl(INPUT_PATH)

    if not rows:
        raise ValueError("입력 파일에 후보 데이터가 없습니다.")

    candidate_map = {
        row.get("candidate_id"): row
        for row in rows
    }

    missing_ids = set(REVISIONS) - set(candidate_map)
    if missing_ids:
        raise ValueError(
            f"수정 대상 후보를 찾을 수 없습니다: {sorted(missing_ids)}"
        )

    # 원본 데이터의 학습 승인 상태를 확인하고 보수적으로 유지한다.
    modified_ids = []

    for candidate_id, revision in REVISIONS.items():
        row = candidate_map[candidate_id]

        row["answer_draft"] = revision["answer_draft"]
        row["answer_limitation"] = revision["answer_limitation"]

        # 수정된 답변도 아직 검토 전 초안이다.
        row["answer_review_status"] = "draft_needs_manual_review"
        row["clinical_review_status"] = "not_reviewed"
        row["training_eligible"] = False

        modified_ids.append(candidate_id)

    save_jsonl(rows, OUTPUT_PATH)

    # 저장 결과 재검증
    saved_rows = load_jsonl(OUTPUT_PATH)
    saved_map = {
        row.get("candidate_id"): row
        for row in saved_rows
    }

    assert len(saved_rows) == len(rows)
    assert all(
        saved_map[candidate_id]["training_eligible"] is False
        for candidate_id in REVISIONS
    )

    print("=" * 65)
    print("EXT-01 QA 답변 초안 수정 완료")
    print("=" * 65)
    print(f"전체 후보: {len(saved_rows)}개")
    print(f"수정 후보: {len(modified_ids)}개")
    print(f"수정 ID: {', '.join(modified_ids)}")
    print(f"미수정 후보: {len(saved_rows) - len(modified_ids)}개")
    print("학습 승인: 0개")
    print("\n[출력 파일]")
    print(OUTPUT_PATH)


if __name__ == "__main__":
    main()
