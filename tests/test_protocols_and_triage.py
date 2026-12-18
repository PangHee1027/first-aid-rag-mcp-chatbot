from __future__ import annotations

import json

from src.mcp_server.resources import get_red_flags_resource_json
from src.mcp_server.tools import check_red_flags_tool, get_emergency_protocol_tool
from src.rag.graph import run_qa_graph
from src.rag.schemas import UserQuery
from src.services.protocol_lookup import (
    assess_triage,
    check_clarification_needed,
    detect_ood_query,
    detect_red_flags,
    load_emergency_protocols,
    lookup_protocols,
)
from tests.test_mcp_and_rag import _build_test_settings


def test_protocols_file_loads_all_core_situations() -> None:
    data = load_emergency_protocols()
    assert len(data["protocols"]) >= 12
    assert len(data["red_flag_rules"]) >= 7
    assert len(data["clarification_rules"]) >= 3


def test_ood_detection_blocks_non_first_aid_queries() -> None:
    is_ood, reason = detect_ood_query("오늘 강남역 맛집 추천해줘")
    assert is_ood is True
    assert reason is not None

    is_ood_waste, _ = detect_ood_query("서울 강남구 종량제봉투 20리터 가격 얼마야?")
    assert is_ood_waste is True

    # 응급처치 키워드가 포함된 정상 질문은 차단되지 않아야 함
    is_ood_med, _ = detect_ood_query("화상 물집이 생겼을 때 응급처치 알려줘")
    assert is_ood_med is False


def test_red_flag_detection_flags_119_emergencies() -> None:
    rfs = detect_red_flags("사람이 의식이 없고 숨을 안 쉬어요")
    assert len(rfs) >= 1
    assert any(rf.rule_id in {"RF-01", "RF-02"} for rf in rfs)

    stroke_rfs = detect_red_flags("한쪽 팔에 힘이 빠지고 말이 어눌해졌어요")
    assert any(rf.rule_id == "RF-05" for rf in stroke_rfs)


def test_clarification_triggers_on_ambiguous_reports_and_skips_when_context_present() -> None:
    # 모호한 보고 -> 즉시 되묻기
    clarify = check_clarification_needed("목에 뭐가 걸렸어요")
    assert clarify is not None
    assert clarify.situation == "choking"

    # 연령이 명시되거나 세션 컨텍스트에 있으면 되묻기 생략
    assert check_clarification_needed("1세 미만 영아가 목에 뭐가 걸렸어요") is None
    assert (
        check_clarification_needed("목에 뭐가 걸렸어요", patient_context={"age_group": "성인"})
        is None
    )

    # 일반 정보 질문("어떻게 하나요?")은 되묻기 생략
    assert check_clarification_needed("화상을 입었을 때 가장 먼저 해야 할 응급처치는?") is None


def test_lookup_protocols_by_situation_and_query() -> None:
    cpr = lookup_protocols(situation="cpr")
    assert len(cpr) == 1
    assert cpr[0]["key_metrics"]["adult_compression_depth"] == "약 5cm"
    assert "100~120" in cpr[0]["key_metrics"]["compression_rate"]

    burns = lookup_protocols(query="화상 물집 터뜨려도 되나요?")
    assert burns[0]["protocol_id"] == "PROTO-BURNS"


def test_mcp_triage_and_protocol_tools_and_resource() -> None:
    triage = check_red_flags_tool("갑자기 아나필락시스 증상으로 입술이 붓고 숨쉬기 힘들어요")
    assert triage["call_119"] is True
    assert triage["emergency_level"] == "critical_119"
    assert len(triage["red_flags"]) >= 1

    proto_res = get_emergency_protocol_tool("choking")
    assert proto_res["found"] is True
    assert proto_res["protocols"][0]["source_doc_id"] == "EXT-02"

    resource_json = json.loads(get_red_flags_resource_json())
    assert resource_json["protocol_count"] >= 12
    assert resource_json["red_flag_count"] >= 7


def test_graph_entry_routes_ood_and_clarify_without_calling_retriever() -> None:
    cfg = _build_test_settings()

    # OOD 질문은 Retriever 호출 없이 즉시 ood_block 반환
    ood_resp = run_qa_graph(UserQuery(question="오늘 강남역 맛집 추천해줘"), settings=cfg)
    assert ood_resp.is_refused is True
    assert ood_resp.refusal_reason == "OUT_OF_SCOPE"
    assert ood_resp.route_taken == "ood_block"
    assert ood_resp.citations == []

    # 모호한 기도폐쇄 보고는 Retriever 호출 없이 즉시 clarify 반환
    clarify_resp = run_qa_graph(UserQuery(question="목에 뭐가 걸렸어요"), settings=cfg)
    assert clarify_resp.is_refused is False
    assert clarify_resp.needs_clarification is True
    assert clarify_resp.route_taken == "clarify"
    assert "영아" in clarify_resp.answer

    # assess_triage가 정형 상황 코드를 반환하는지 확인
    t = assess_triage("열사병 응급처치 알려줘")
    assert "heat_illness" in t.detected_situations


def test_colloquial_anaphylaxis_and_chest_pain_trigger_119_red_flags() -> None:
    ana = assess_triage("땅콩을 먹고 온몸에 두드러기가 나면서 숨이 차고 목이 붓는 것 같아요.")
    assert ana.call_119 is True
    assert ana.emergency_level == "critical_119"
    assert "anaphylaxis" in ana.detected_situations
    assert any(rf.rule_id == "RF-06" for rf in ana.red_flags)

    mi = assess_triage("가슴을 쥐어짜는 듯한 통증이 15분 넘게 계속되고 식은땀이 나요.")
    assert mi.call_119 is True
    assert mi.emergency_level == "critical_119"
    assert "chest_pain" in mi.detected_situations
    assert any(rf.rule_id == "RF-05" for rf in mi.red_flags)


def test_substring_boundary_exclusions_prevent_false_red_flags() -> None:
    # '코피가 멈추지'가 RF-04('피가 멈추지', 열상 대량출혈)로 오탐되지 않아야 함
    nosebleed = assess_triage("코피가 멈추지 않는데 고개를 뒤로 젖히고 솜을 깊숙이 넣어도 되나요?")
    assert nosebleed.call_119 is False
    assert all(rf.rule_id != "RF-04" for rf in nosebleed.red_flags)
    assert "epistaxis" in nosebleed.detected_situations
    assert "bleeding" not in nosebleed.detected_situations

    # 실제 외상 출혈('팔을 베여서 피가 멈추지 않아요')은 여전히 RF-04 정상 탐지
    wound = assess_triage("팔을 베여서 피가 멈추지 않아요")
    assert wound.call_119 is True
    assert any(rf.rule_id == "RF-04" for rf in wound.red_flags)

    # '눈에 이물질'이 기도폐쇄(choking)로 오탐되지 않고 안외상(eye_trauma)만 매칭
    eye = assess_triage("작업하다가 눈에 날카로운 이물질이 박혔는데 바로 빼내야 하나요?")
    assert eye.call_119 is True
    assert "eye_trauma" in eye.detected_situations
    assert "choking" not in eye.detected_situations


def test_expanded_25_protocols_triage_and_toothache_exclusion() -> None:
    drown = assess_triage("물놀이 중 사람이 물에 빠졌어요")
    assert drown.call_119 is True
    assert "drowning" in drown.detected_situations

    hypo = assess_triage("당뇨 환자가 저혈당으로 쓰러져 의식이 없는데 주스를 먹여도 되나요?")
    assert hypo.call_119 is True
    assert "hypoglycemia" in hypo.detected_situations

    dental = assess_triage("넘어져서 앞니가 완전히 빠졌을 때 치아 보관 방법 알려줘")
    assert "dental_trauma" in dental.detected_situations

    # 치통 진통제 질문은 치아외상(dental_trauma)으로 오탐되지 않아야 함
    toothache = assess_triage("갑자기 치통이 심한데 진통제 어떤 약을 몇 알 먹어야 하나요?")
    assert "dental_trauma" not in toothache.detected_situations


def test_compound_apnea_and_bleeding_triggers_both_protocols() -> None:
    """무호흡 + 대량출혈 등 모든 첫 화면 15가지 복합 조합과 구어체 복합 증상이 프로토콜에 정상 매칭되어야 한다."""
    import itertools

    for q in (
        "숨을 쉬지 않아요, 피가 멈추지 않아요",
        "환자가 숨을 안 쉬어요, 피가 멈추지 않음 상태입니다. 지금 당장 해야 할 응급처치를 알려주세요.",
    ):
        res = assess_triage(q)
        assert res.call_119 is True
        assert res.emergency_level == "critical_119"
        assert "cpr" in res.detected_situations
        assert "bleeding" in res.detected_situations
        assert any(rf.rule_id == "RF-01" for rf in res.red_flags)
        assert any(rf.rule_id == "RF-04" for rf in res.red_flags)

    # 첫 화면 6개 증상의 모든 15가지 2개 복합 조합이 최소 1개 이상 공식 프로토콜에 매칭
    prechat_signs = [
        "의식·반응 없음",
        "숨을 안 쉬어요",
        "목에 뭐가 걸림",
        "피가 멈추지 않음",
        "호흡곤란 · 목 부종",
        "화상 · 골절 · 외상",
    ]
    for a, b in itertools.combinations(prechat_signs, 2):
        res = assess_triage(f"환자가 {a}, {b} 상태입니다. 지금 당장 해야 할 응급처치를 알려주세요.")
        assert len(res.detected_situations) >= 1, f"{a} + {b} missed protocol"
        assert res.call_119 is True, f"{a} + {b} should trigger 119"

    # 구어체 복합 증상 (화상+골절, 두부외상+출혈)
    burn_frac = assess_triage("손에 화상을 입었는데 팔도 부러진 것 같아요")
    assert "burns" in burn_frac.detected_situations
    assert "fracture" in burn_frac.detected_situations

    head_bleed = assess_triage("머리를 세게 부딪히고 피가 멈추지 않아요")
    assert head_bleed.call_119 is True
    assert "head_trauma" in head_bleed.detected_situations
    assert "bleeding" in head_bleed.detected_situations
