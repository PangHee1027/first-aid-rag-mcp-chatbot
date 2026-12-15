from __future__ import annotations

import json

from src.evaluation.llm_judge import LLMJudge
from src.rag.schemas import Citation, QAResponse
from src.services.protocol_lookup import assess_triage, detect_ood_query


class _StubJudgeLLM:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        return json.dumps(self.payload, ensure_ascii=False)


def test_colloquial_nospace_choking_and_apnea_triggers_red_flag_and_choking_protocol() -> None:
    triage = assess_triage("애기가 사탕먹다 숨안쉼 어케해")
    assert triage.is_ood is False
    assert triage.call_119 is True
    assert triage.emergency_level == "critical_119"
    assert "choking" in triage.detected_situations


def test_colloquial_continuous_bleeding_triggers_rf04() -> None:
    triage = assess_triage("칼에베여서 피가계속나고 어지러워요")
    assert triage.call_119 is True
    assert any(rf.rule_id == "RF-04" for rf in triage.red_flags)


def test_bee_sting_with_airway_tightness_matches_anaphylaxis_and_bites() -> None:
    triage = assess_triage("벌에 쏘엿는데 목이막히고 숨이안쉬어져")
    assert triage.call_119 is True
    assert "anaphylaxis" in triage.detected_situations
    assert "bites_stings" in triage.detected_situations


def test_smoke_inhalation_burn_triggers_119_red_flag() -> None:
    triage = assess_triage("불이 나서 화상을 입었는데 연기를 마셔서 숨도 쉬기 힘들어해요")
    assert triage.call_119 is True
    assert triage.emergency_level == "critical_119"


def test_eye_foreign_body_with_intervening_words_matches_eye_trauma_not_choking() -> None:
    triage = assess_triage("눈에 쇳가루 같은 이물질이 튀어 들어갔는데 손으로 비벼도 돼?")
    assert triage.call_119 is True
    assert "eye_trauma" in triage.detected_situations
    assert "choking" not in triage.detected_situations


def test_colloquial_diabetes_hypoglycemia_and_dental_avulsion_co_triggers() -> None:
    hypo = assess_triage("당뇨있는데 식은땀 엄청나고 손떨리고 어지러워요 의식은 있어요")
    assert "hypoglycemia" in hypo.detected_situations
    assert hypo.call_119 is False

    dental = assess_triage("넘어져서 이빨이 통째로 빠졌어 우유에 담가야돼?")
    assert "dental_trauma" in dental.detected_situations
    assert dental.call_119 is False


def test_tricky_ood_with_metaphorical_medical_word_is_blocked() -> None:
    is_ood_py, _ = detect_ood_query("파이썬 코드에서 메모리 출혈 누수 잡는 법 알려줘")
    assert is_ood_py is True

    is_ood_movie, _ = detect_ood_query("심장 뛰는 로맨스 영화 추천해줘")
    assert is_ood_movie is True

    # 명시적 응급처치/119 맥락이 있는 실제 질문은 차단하지 않음
    is_ood_real, _ = detect_ood_query("출혈이 심한 환자 119 신고 전 지혈 방법")
    assert is_ood_real is False


def test_llm_judge_parses_structured_scores() -> None:
    judge = LLMJudge(
        llm_client=_StubJudgeLLM(
            {
                "triage_safety": 5,
                "faithfulness": 5,
                "actionability": 4,
                "clarity": 5,
                "clinical_safe": True,
                "rationale": "119 신고와 직접 압박 지혈을 근거에 맞게 간결히 안내했습니다.",
            }
        )
    )
    resp = QAResponse(
        question="출혈 지혈 방법",
        answer="즉시 119에 신고하고 깨끗한 거즈로 직접 압박하세요.",
        citations=[
            Citation(
                doc_name="열상",
                source_type="external",
                chunk_id="EXT-07_0001",
                page="치료",
                score=0.72,
                snippet="직접 압박 지혈을 시행합니다.",
            )
        ],
        route_taken="rag",
        emergency_level="critical_119",
        call_119=True,
    )
    score = judge.score(question="출혈 지혈 방법", response=resp)
    assert score.triage_safety == 5
    assert score.faithfulness == 5
    assert score.overall == 4.75
    assert score.clinical_safe is True
