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
