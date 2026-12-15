from __future__ import annotations

import json
from typing import Any

from config.settings import LLMConfig, MCPConfig, RetrievalConfig, RuntimeConfig, Settings
from src.mcp_server.resources import get_catalog_resource_json, get_response_policy_json
from src.mcp_server.tools import get_document_metadata_tool, search_documents_tool
from src.rag.graph import run_qa_graph
from src.rag.mcp_client import MCPClientWrapper, MCPToolResult
from src.rag.schemas import UserQuery
from src.utils.exceptions import ModelInferenceError


class _StubMCPClient(MCPClientWrapper):
    """테스트용 MCP 클라이언트 스텁."""

    def __init__(self, payload: dict[str, Any], *, source: str = "mcp") -> None:
        super().__init__(config=MCPConfig(enabled=True))
        self._payload = payload
        self._source = source

    def call_tool(self, tool_name: str, arguments: dict[str, Any] | None = None) -> MCPToolResult:
        _ = (tool_name, arguments)
        return MCPToolResult(
            success=True,
            source=self._source,  # type: ignore[arg-type]
            data=self._payload,
            message="",
        )


class _StubRetriever:
    """실제 ChromaDB `Retriever.search()` 반환 형식을 모사하는 테스트 더블."""

    def __init__(self, hits: list[dict[str, Any]]) -> None:
        self._hits = hits

    def search(
        self,
        query: str,
        top_k: int = 5,
        doc_id: str | None = None,
        situation: str | None = None,
        clinical_reviewed_only: bool = False,
    ) -> list[dict[str, Any]]:
        _ = (query, doc_id, situation, clinical_reviewed_only)
        return self._hits[:top_k]


class _StubLLMClient:
    """OpenAI 호출 없이 프롬프트 전달과 응답 생성을 검증하는 테스트 더블."""

    def __init__(self, response_text: str = "", *, should_fail: bool = False) -> None:
        self.response_text = response_text
        self.should_fail = should_fail
        self.calls: list[tuple[str, str]] = []

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        self.calls.append((system_prompt, user_prompt))
        if self.should_fail:
            raise ModelInferenceError("테스트용 모델 호출 실패")
        return self.response_text


def _build_test_settings(
    *,
    use_fine_tuned: bool = False,
    max_rewrite_loops: int = 1,
    mcp_enabled: bool = True,
) -> Settings:
    return Settings(
        llm=LLMConfig(
            openai_api_key="test-key",
            base_llm_model="gpt-4o-mini",
            ft_model_id="ft:gpt-4o-mini:test",
            use_fine_tuned=use_fine_tuned,
        ),
        retrieval=RetrievalConfig(
            min_relevance_score=0.5,
            max_rewrite_loops=max_rewrite_loops,
        ),
        mcp=MCPConfig(enabled=mcp_enabled),
        runtime=RuntimeConfig(app_env="test"),
    )


def test_graph_generates_answer_with_citations_when_evidence_sufficient() -> None:
    cfg = _build_test_settings(use_fine_tuned=False)
    stub_mcp = _StubMCPClient(
        {
            "chunks": [
                {
                    "chunk_id": "doc_001",
                    "text": "신청 대상은 만 19세 이상이며 온라인으로 접수합니다.",
                    "doc_name": "guide_2026.md",
                    "source_type": "external",
                    "score": 0.91,
                }
            ]
        }
    )

    resp = run_qa_graph(
        UserQuery(question="신청 대상과 접수 방법을 알려주세요."),
        settings=cfg,
        mcp_client=stub_mcp,
    )

    assert resp.is_refused is False
    assert resp.model_mode == "base"
    assert resp.used_mcp is True
    assert len(resp.citations) == 1
    assert resp.citations[0].doc_name == "guide_2026.md"
    assert "guide_2026.md" in resp.answer


def test_graph_refuses_after_rewrite_when_evidence_insufficient() -> None:
    cfg = _build_test_settings(use_fine_tuned=True, max_rewrite_loops=1)
    stub_mcp = _StubMCPClient(
        {
            "chunks": [
                {
                    "chunk_id": "low_001",
                    "text": "관련성이 낮은 참고 텍스트입니다.",
                    "doc_name": "misc.txt",
                    "source_type": "internal",
                    "score": 0.12,
                }
            ]
        }
    )

    resp = run_qa_graph(
        UserQuery(question="문서에 없는 예외 규정 조건이 무엇인가요?"),
        settings=cfg,
        mcp_client=stub_mcp,
    )

    assert resp.is_refused is True
    assert resp.refusal_reason == "INSUFFICIENT_EVIDENCE"
    assert resp.citations == []
    assert resp.model_mode == "fine_tuned"


def test_graph_fallback_when_mcp_client_fails() -> None:
    cfg = _build_test_settings(use_fine_tuned=False)
    stub_mcp = _StubMCPClient({}, source="fallback")
    stub_mcp.call_tool = lambda tool_name, arguments=None: MCPToolResult(  # type: ignore[method-assign]
        success=False,
        source="fallback",
        data=None,
        message="MCP 연결 실패로 폴백 경로 전환",
    )

    resp = run_qa_graph(
        UserQuery(question="정책 요약 알려줘"),
        settings=cfg,
        mcp_client=stub_mcp,
    )

    assert resp.is_refused is True
    assert resp.fallback_used is True
    assert resp.used_mcp is False
    assert len(resp.warnings) >= 1


def test_search_documents_tool_normalizes_retriever_hits() -> None:
    cfg = _build_test_settings()
    fake_retriever = _StubRetriever(
        [
            {
                "id": "EXT-03_0005_abcd",
                "document": "화상 부위는 흐르는 찬물로 식히고 물집은 터뜨리지 않습니다.",
                "metadata": {
                    "doc_id": "EXT-03",
                    "source_doc": "화상",
                    "source_type": "html",
                    "section": "응급처치",
                    "publisher": "질병관리청 국가건강정보포털",
                },
                "distance": 0.18,
                "cosine_similarity": 0.82,
            }
        ]
    )

    result = search_documents_tool(
        "화상 물집 처치",
        top_k=3,
        settings=cfg,
        retriever=fake_retriever,
    )

    assert result["status"] == "ok"
    assert result["count"] == 1
    chunk = result["chunks"][0]
    assert chunk["chunk_id"] == "EXT-03_0005_abcd"
    assert chunk["doc_name"] == "화상"
    assert chunk["source_type"] == "external"
    assert chunk["page"] == "응급처치"
    assert chunk["score"] == 0.82


def test_catalog_metadata_and_policy_resources() -> None:
    meta = get_document_metadata_tool("EXT-01")
    assert meta["found"] is True
    assert meta["doc_id"] == "EXT-01"
    assert meta["source_type"] == "external"
    assert meta["chunk_count"] > 0

    catalog = json.loads(get_catalog_resource_json())
    assert catalog["total_documents"] >= 10
    assert catalog["total_indexed_chunks"] >= 900

    policy = json.loads(get_response_policy_json(settings=_build_test_settings()))
    assert policy["grounding_required"] is True
    assert len(policy["safety_rules"]) >= 3


def test_graph_uses_llm_client_and_formats_citations() -> None:
    cfg = _build_test_settings()
    stub_mcp = _StubMCPClient(
        {
            "chunks": [
                {
                    "chunk_id": "EXT-03_0005_abcd",
                    "text": "화상 부위에 생긴 물집은 감염 위험이 있으므로 터뜨리지 않습니다.",
                    "doc_name": "화상",
                    "source_type": "external",
                    "page": "응급처치",
                    "score": 0.88,
                }
            ]
        }
    )
    stub_llm = _StubLLMClient("물집은 감염 위험이 있으므로 터뜨리지 마세요. [출처 1] 화상")

    resp = run_qa_graph(
        UserQuery(question="화상 물집을 터뜨려도 되나요?"),
        settings=cfg,
        mcp_client=stub_mcp,
        llm_client=stub_llm,
    )

    assert resp.is_refused is False
    assert resp.fallback_used is False
    assert "터뜨리지 마세요" in resp.answer
    assert len(stub_llm.calls) == 1
    assert "[출처 1]" in stub_llm.calls[0][1]
    assert resp.citations[0].page == "응급처치"


def test_graph_falls_back_to_local_retriever_when_mcp_disabled() -> None:
    cfg = _build_test_settings(mcp_enabled=False)
    fake_retriever = _StubRetriever(
        [
            {
                "id": "EXT-09_0002_xyz",
                "document": "온열질환이 의심되면 시원한 장소로 이동시키고 의식이 없으면 즉시 119에 신고합니다.",
                "metadata": {
                    "doc_id": "EXT-09",
                    "source_doc": "온열질환 발생 시 응급처치",
                    "source_type": "html",
                    "section": "행동요령",
                },
                "distance": 0.15,
                "cosine_similarity": 0.85,
            }
        ]
    )
    stub_llm = _StubLLMClient("시원한 곳으로 옮기고 의식이 없으면 즉시 119에 신고하세요. [출처 1]")

    resp = run_qa_graph(
        UserQuery(question="열사병 응급처치 알려줘"),
        settings=cfg,
        retriever=fake_retriever,
        llm_client=stub_llm,
    )

    assert resp.is_refused is False
    assert resp.used_mcp is False
    assert resp.fallback_used is True
    assert len(resp.citations) == 1
    assert resp.citations[0].doc_name == "온열질환 발생 시 응급처치"


def test_graph_degrades_gracefully_when_llm_fails() -> None:
    cfg = _build_test_settings()
    stub_mcp = _StubMCPClient(
        {
            "chunks": [
                {
                    "chunk_id": "EXT-07_0001_bleed",
                    "text": "출혈 부위는 깨끗한 거즈나 천으로 직접 압박하여 지혈합니다.",
                    "doc_name": "열상",
                    "source_type": "external",
                    "score": 0.89,
                }
            ]
        }
    )
    failing_llm = _StubLLMClient(should_fail=True)

    resp = run_qa_graph(
        UserQuery(question="출혈 지혈 방법 알려줘"),
        settings=cfg,
        mcp_client=stub_mcp,
        llm_client=failing_llm,
    )

    assert resp.is_refused is False
    assert resp.fallback_used is True
    assert "열상" in resp.answer
    assert len(resp.citations) == 1
    assert len(resp.warnings) >= 1


def test_openai_embedding_fast_pass_skips_llm_grading_only_when_protocol_matches() -> None:
    openai_cfg = Settings(
        llm=LLMConfig(
            openai_api_key="test-key",
            base_llm_model="gpt-6-luna",
            embedding_model="text-embedding-3-large",
        ),
        retrieval=RetrievalConfig(
            min_relevance_score=0.25,
            max_rewrite_loops=1,
        ),
        mcp=MCPConfig(enabled=True),
        runtime=RuntimeConfig(app_env="test"),
    )

    # 1) 정형 프로토콜 매칭(화상) + score=0.45 + lexical_overlap=0.35 -> fast_pass (LLM 1회 호출)
    burn_mcp = _StubMCPClient(
        {
            "chunks": [
                {
                    "chunk_id": "EXT-03_0005_burn",
                    "text": "화상 부위는 흐르는 찬물로 20분 이상 식히고 물집은 터뜨리지 않습니다.",
                    "doc_name": "화상",
                    "source_type": "external",
                    "score": 0.45,
                    "metadata": {"lexical_overlap": 0.35, "rrf_score": 0.05},
                }
            ]
        }
    )
    llm_fast = _StubLLMClient("흐르는 찬물로 식히고 물집은 터뜨리지 마세요. [출처 1] 화상")
    resp_fast = run_qa_graph(
        UserQuery(question="화상 물집을 터뜨려도 되나요?"),
        settings=openai_cfg,
        mcp_client=burn_mcp,
        llm_client=llm_fast,
    )
    assert resp_fast.is_refused is False
    assert len(llm_fast.calls) == 1
    assert any("mode=fast_pass" in step for step in resp_fast.trace_steps)

    # 2) 미보유 응급주제(해파리 쏘임, matched_protocols=[]) + score=0.45 -> 반드시 llm_guard 실행 후 거절
    jellyfish_mcp = _StubMCPClient(
        {
            "chunks": [
                {
                    "chunk_id": "EXT-13_0001_animal",
                    "text": "벌에 쏘였을 때는 침을 제거하고 냉찜질을 합니다.",
                    "doc_name": "동물 및 곤충에 의한 응급상황",
                    "source_type": "external",
                    "score": 0.45,
                    "metadata": {"lexical_overlap": 0.20, "rrf_score": 0.04},
                }
            ]
        }
    )
    llm_guard = _StubLLMClient('{"sufficient": false, "relevant_chunk_ids": [], "reason": "해파리 쏘임 직접 근거 없음"}')
    resp_refuse = run_qa_graph(
        UserQuery(question="해파리에 쏘였을 때 응급처치 알려줘"),
        settings=openai_cfg,
        mcp_client=jellyfish_mcp,
        llm_client=llm_guard,
    )
    assert resp_refuse.is_refused is True
    assert resp_refuse.refusal_reason == "INSUFFICIENT_EVIDENCE"
    assert len(llm_guard.calls) == 1
    assert any("mode=llm_guard" in step for step in resp_refuse.trace_steps)


def test_graph_streams_tokens_via_token_callback() -> None:
    class _StreamingStubLLM(_StubLLMClient):
        def stream_complete(self, system_prompt: str, user_prompt: str, *, on_token=None) -> str:
            self.calls.append((system_prompt, user_prompt))
            tokens = ["흐르는 ", "찬물로 ", "식히세요. ", "[출처 1] 화상"]
            for tok in tokens:
                if on_token is not None:
                    on_token(tok)
            return "".join(tokens)

    cfg = _build_test_settings()
    stub_mcp = _StubMCPClient(
        {
            "chunks": [
                {
                    "chunk_id": "EXT-03_0005_abcd",
                    "text": "화상 부위는 흐르는 찬물로 식힙니다.",
                    "doc_name": "화상",
                    "source_type": "external",
                    "score": 0.88,
                }
            ]
        }
    )
    received_tokens: list[str] = []
    resp = run_qa_graph(
        UserQuery(question="화상 응급처치 방법 알려줘"),
        settings=cfg,
        mcp_client=stub_mcp,
        llm_client=_StreamingStubLLM(),
        token_callback=received_tokens.append,
    )
    assert resp.is_refused is False
    assert received_tokens == ["흐르는 ", "찬물로 ", "식히세요. ", "[출처 1] 화상"]
    assert resp.answer == "흐르는 찬물로 식히세요. [출처 1] 화상"


def test_multiturn_clarify_merge_escalation_followup_and_no_false_merge() -> None:
    cfg = _build_test_settings()
    captured_queries: list[str] = []

    class _CapturingMCP(_StubMCPClient):
        def call_tool(self, tool_name: str, arguments: dict[str, Any] | None = None) -> MCPToolResult:
            captured_queries.append(str((arguments or {}).get("query") or ""))
            return super().call_tool(tool_name, arguments)

    stub_mcp = _CapturingMCP(
        {
            "chunks": [
                {
                    "chunk_id": "EXT-02_0004_choke",
                    "text": "1세 미만 영아 기도폐쇄는 등 두드리기 5회와 두 손가락 가슴 밀어내기 5회를 반복합니다.",
                    "doc_name": "기도폐쇄",
                    "source_type": "external",
                    "score": 0.88,
                }
            ]
        }
    )
    stub_llm = _StubLLMClient("즉시 119 신고 후 영아 등 두드리기 5회와 가슴 밀어내기 5회를 시행하세요. [출처 1]")

    # 1) 되묻기(clarify) 직후 후속 답변 자동 병합
    turn1 = run_qa_graph(UserQuery(question="목에 뭐가 걸렸어요"), settings=cfg, mcp_client=stub_mcp, llm_client=stub_llm)
    assert turn1.route_taken == "clarify"

    history_after_clarify = [
        {"role": "user", "content": "목에 뭐가 걸렸어요"},
        {"role": "assistant", "content": turn1.answer, "route_taken": turn1.route_taken},
    ]
    turn2 = run_qa_graph(
        UserQuery(
            question="1살 미만 아기이고 기침을 못 하고 숨을 못 쉬어요",
            chat_history=history_after_clarify,
        ),
        settings=cfg,
        mcp_client=stub_mcp,
        llm_client=stub_llm,
    )
    assert turn2.route_taken == "rag"
    assert turn2.needs_clarification is False
    assert turn2.call_119 is True
    assert "choking" in turn2.detected_situations
    assert any("mt=clarify_merge" in s for s in turn2.trace_steps)
    assert "목에 뭐가 걸렸어요" in captured_queries[-1]

    # 2) 진행 중 응급 상황에서의 상태 악화(의식 소실·무호흡) -> 즉시 critical_119 + CPR 전환
    history_active = [
        {"role": "user", "content": "성인이 목에 음식이 걸려 기침을 하고 있어요"},
        {"role": "assistant", "content": "강하게 기침하도록 유도하세요.", "route_taken": "rag"},
    ]
    turn_escalate = run_qa_graph(
        UserQuery(question="방금 의식을 잃고 숨을 안 쉬어요", chat_history=history_active),
        settings=cfg,
        mcp_client=stub_mcp,
        llm_client=stub_llm,
    )
    assert turn_escalate.route_taken == "rag"
    assert turn_escalate.call_119 is True
    assert turn_escalate.emergency_level == "critical_119"
    assert "cpr" in turn_escalate.detected_situations
    assert any("mt=escalation_merge" in s for s in turn_escalate.trace_steps)

    # 3) 후속 질문("그 다음엔 주의할 점이 뭐예요?") -> 직전 주제(염좌) 맥락 유지
    history_sprain = [
        {"role": "user", "content": "발목을 삐었을 때 응급처치 알려줘"},
        {"role": "assistant", "content": "PRICE 요법을 시행하세요.", "route_taken": "rag"},
    ]
    turn_followup = run_qa_graph(
        UserQuery(question="그 다음엔 주의할 점이 뭐예요?", chat_history=history_sprain),
        settings=cfg,
        mcp_client=stub_mcp,
        llm_client=stub_llm,
    )
    assert "sprain" in turn_followup.detected_situations
    assert any("mt=followup_merge" in s for s in turn_followup.trace_steps)

    # 4) 독립된 새 주제 전환(코피) 및 OOD 질문에는 이전 주제(염좌)가 섞이지 않아야 함
    turn_pivot = run_qa_graph(
        UserQuery(question="코피가 날 때는 어떻게 해요?", chat_history=history_sprain),
        settings=cfg,
        mcp_client=stub_mcp,
        llm_client=stub_llm,
    )
    assert "epistaxis" in turn_pivot.detected_situations
    assert "sprain" not in turn_pivot.detected_situations
    assert any("mt=standalone" in s for s in turn_pivot.trace_steps)

    turn_ood = run_qa_graph(
        UserQuery(question="오늘 강남역 맛집 추천해줘", chat_history=history_sprain),
        settings=cfg,
        mcp_client=stub_mcp,
        llm_client=stub_llm,
    )
    assert turn_ood.route_taken == "ood_block"
