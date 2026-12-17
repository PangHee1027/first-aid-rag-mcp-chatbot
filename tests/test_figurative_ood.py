from __future__ import annotations

import json
import pytest

from src.rag.graph import run_qa_graph
from src.rag.mcp_client import MCPClientWrapper, MCPToolResult
from src.rag.schemas import UserQuery
from src.services.protocol_lookup import (
    assess_triage,
    has_explicit_medical_context,
    has_figurative_ood_signal,
)


class _FigurativeOodStubLLM:
    """2단계 LLM 검증기(llm_guard)가 비유적 OOD를 is_ood=true로 승격하는지 검증하는 스텁."""

    def __init__(self, *, mark_ood: bool = True) -> None:
        self.mark_ood = mark_ood
        self.calls: list[str] = []

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        self.calls.append(user_prompt)
        if self.mark_ood:
            return json.dumps(
                {
                    "is_ood": True,
                    "sufficient": False,
                    "relevant_chunk_ids": [],
                    "reason": "실제 신체적 응급상황이 아닌 감정·비유적 표현입니다.",
                },
                ensure_ascii=False,
            )
        return json.dumps(
            {
                "is_ood": False,
                "sufficient": True,
                "relevant_chunk_ids": ["EXT-05_0001"],
                "reason": "실제 신체 응급상황 근거 확인",
            },
            ensure_ascii=False,
        )


class _SyncopeStubMCPClient(MCPClientWrapper):
    """'쓰러져', '기절', '숨이 멎' 등 단어가 있을 때 실신 청크를 반환하는 테스트용 MCP 스텁."""

    def __init__(self) -> None:
        super().__init__()

    def call_tool(self, tool_name: str, arguments=None) -> MCPToolResult:
        _ = (tool_name, arguments)
        return MCPToolResult(
            success=True,
            source="mcp",
            data={
                "chunks": [
                    {
                        "chunk_id": "EXT-05_0001",
                        "text": "실신 환자는 평평한 곳에 눕히고 다리를 심장보다 높게 올리며 의식과 호흡을 확인합니다.",
                        "doc_name": "실신",
                        "source_type": "external",
                        "page": "응급처치",
                        "score": 0.68,
                        "metadata": {"lexical_overlap": 0.30, "rrf_score": 0.03},
                    }
                ]
            },
            message="ok",
        )


@pytest.mark.parametrize(
    "query",
    [
        # 사용자 제보 실전 케이스 (띄어쓰기 변형 포함)
        "지금 내 옆에 짝 사랑에게 선 그어져서 눈물을 흘리며 쓰러져 가는 사람이 있어.",
        "짝사랑에게 차여서 눈물 흘리며 쓰러질 것 같아",
        "전여친한테 차여서 가슴이 찢어질 것 같아 어떻게 해?",
        "고백 거절당해서 숨이 막히고 심장이 멎을 것 같아요",
        "썸남이 연락이 안 돼서 멘붕 와서 기절할 것 같아",
        # 금융·소비·팬덤·유머·IT 비유
        "월급날 전이라 지갑이 심정지 상태야",
        "카드값 폭탄 맞아서 출혈이 너무 심해",
        "최애 아이돌 직캠 보고 심장마비 올 것 같아",
        "개그 프로 보다가 너무 웃겨 죽을 것 같아 숨이 안 쉬어져",
        "치킨이 너무 맛있어서 기절할 것 같아",
        "시험 망쳐서 멘탈이 골절됐어",
        "내 노트북이 발작 일으키고 먹통이 됐어",
        "게임 캐릭터가 독에 중독돼서 피가 계속 깎여",
        "파이썬 서버에서 메모리 출혈 누수가 멈추지 않아요",
    ],
)
def test_stage1_figurative_ood_blocked_immediately(query: str) -> None:
    """1단계 규칙 레이어에서 명백한 비유적 OOD는 즉시 ood_block으로 차단되어야 한다."""
    assessment = assess_triage(query)
    assert assessment.is_ood is True, f"OOD 미차단: {query}"
    assert assessment.call_119 is False
    assert assessment.red_flags == []
    assert assessment.clarification is None


@pytest.mark.parametrize(
    ("query", "expect_119"),
    [
        ("짝사랑하다가 차여서 너무 울다가 진짜 과호흡이 왔고 손발이 저려요", False),
        ("시험 보다가 친구가 갑자기 쓰러져서 의식이 없고 숨을 안 쉬어요", True),
        ("주식 차트 보던 아버지가 갑자기 한쪽 팔에 힘이 빠지고 말이 어눌해요", True),
        ("카페에서 뜨거운 커피를 쏟아 팔에 화상을 입고 물집이 생겼어요", False),
        ("게임하다가 갑자기 가슴을 쥐어짜는 통증이 오고 식은땀이 나요", True),
        ("영화관에서 옆 사람이 갑자기 쓰러져서 반응이 없고 숨을 안 쉬어요", True),
    ],
)
def test_real_emergencies_in_everyday_context_never_false_blocked(
    query: str,
    expect_119: bool,
) -> None:
    """비유/일상 단어가 섞여 있어도 실제 신체적 응급 맥락이면 절대 OOD 오차단되면 안 된다."""
    assert has_explicit_medical_context(query) is True
    assessment = assess_triage(query)
    assert assessment.is_ood is False, f"실제 응급상황 오차단 발생: {query}"
    if expect_119:
        assert assessment.call_119 is True


@pytest.mark.parametrize(
    "query",
    [
        "바다 노을이 너무 예뻐서 숨이 멎을 것 같아",
        "월요일 출근 생각만 하면 영혼이 쓰러져 가는 느낌이야",
        "시험 망쳐서 멘탈이 쓰러졌어",
        "오늘 면접 망쳐서 마음이 산산조각 났어 나 좀 살려줘",
        "좋아하는 가수가 컴백해서 가슴이 터질 것 같아",
        "월급날 전이라 지갑이 심정지 상태야, 심폐소생술 좀 해줘",
    ],
)
def test_stage2_llm_guard_catches_unseen_figurative_ood(query: str) -> None:
    """1단계 규칙 사전에 없는 창의적 비유 표현은 clarify/fast_pass를 타지 않고 llm_guard에서 ood_block으로 승격된다."""
    assert has_figurative_ood_signal(query) is True
    assessment = assess_triage(query)
    # 1단계에서는 성급한 clarify나 오차단 없이 2단계(llm_guard)로 넘겨야 함
    assert assessment.clarification is None

    stub_llm = _FigurativeOodStubLLM(mark_ood=True)
    resp = run_qa_graph(
        UserQuery(question=query),
        llm_client=stub_llm,
        mcp_client=_SyncopeStubMCPClient(),
        enable_llm_grading=True,
    )
    assert len(stub_llm.calls) >= 1, f"llm_guard가 호출되지 않음: {query}"
    assert resp.route_taken == "ood_block"
    assert resp.is_refused is True
    assert resp.refusal_reason == "OUT_OF_SCOPE"
    assert resp.call_119 is False
    assert resp.red_flags == []
    assert resp.citations == []
