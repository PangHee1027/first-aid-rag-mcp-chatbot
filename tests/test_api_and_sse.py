from __future__ import annotations

import json
from typing import Any

from fastapi.testclient import TestClient

from src.api.main import create_app
from src.rag.mcp_client import MCPClientWrapper, MCPToolResult


class _FakeMCPClient(MCPClientWrapper):
    def __init__(self) -> None:
        super().__init__()

    def call_tool(self, tool_name: str, arguments: dict[str, Any] | None = None) -> MCPToolResult:
        _ = (tool_name, arguments)
        return MCPToolResult(
            success=True,
            source="mcp",
            data={
                "chunks": [
                    {
                        "chunk_id": "EXT-03_0011_test",
                        "text": "화상 부위는 흐르는 찬물로 20분 이상 식히고 물집은 터뜨리지 않습니다.",
                        "doc_name": "화상",
                        "source_type": "external",
                        "page": "치료",
                        "score": 0.86,
                    }
                ]
            },
            message="ok",
        )


class _FakeLLM:
    def complete(self, system_prompt: str, user_prompt: str) -> str:
        _ = (system_prompt, user_prompt)
        return "흐르는 찬물로 20분 이상 식히고 물집은 터뜨리지 마세요. [출처 1] 화상"

    def stream_complete(self, system_prompt: str, user_prompt: str, *, on_token=None) -> str:
        _ = (system_prompt, user_prompt)
        parts = ["흐르는 찬물로 ", "20분 이상 식히고 ", "물집은 터뜨리지 마세요. [출처 1] 화상"]
        for part in parts:
            if on_token is not None:
                on_token(part)
        return "".join(parts)


def _make_client() -> TestClient:
    app = create_app()
    app.state.mcp_client = _FakeMCPClient()
    app.state.llm_client = _FakeLLM()
    return TestClient(app)


def test_health_catalog_policy_and_protocols_endpoints() -> None:
    client = _make_client()

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["catalog_documents"] >= 10
    assert body["protocol_count"] >= 12

    catalog = client.get("/api/v1/catalog")
    assert catalog.status_code == 200
    assert catalog.json()["total_indexed_chunks"] >= 900

    protos = client.get("/api/v1/protocols?situation=cpr")
    assert protos.status_code == 200
    assert protos.json()["found"] is True

    triage = client.post("/api/v1/triage", json={"query": "의식이 없고 숨을 안 쉬어요"})
    assert triage.status_code == 200
    assert triage.json()["call_119"] is True


def test_chat_validation_ood_clarify_and_rag_response() -> None:
    client = _make_client()

    # 공백 질문 -> 422 차단
    bad = client.post("/api/v1/chat", json={"query": "   "})
    assert bad.status_code == 422

    # OOD 질문 -> 즉시 차단
    ood = client.post("/api/v1/chat", json={"query": "오늘 강남역 맛집 추천해줘", "session_id": "s1"})
    assert ood.status_code == 200
    assert ood.json()["route_taken"] == "ood_block"
    assert ood.json()["is_refused"] is True

    # 모호 질문 -> 되묻기
    clarify = client.post("/api/v1/chat", json={"query": "목에 뭐가 걸렸어요", "session_id": "s1"})
    assert clarify.status_code == 200
    assert clarify.json()["needs_clarification"] is True
    assert clarify.json()["route_taken"] == "clarify"

    # 정상 RAG 질문 -> 출처 포함 응답
    ok = client.post(
        "/api/v1/chat",
        json={"query": "화상 물집이 생겼을 때 어떻게 해야 하나요?", "session_id": "s1"},
    )
    assert ok.status_code == 200
    data = ok.json()
    assert data["is_refused"] is False
    assert data["route_taken"] == "rag"
    assert len(data["citations"]) == 1
    assert "터뜨리지" in data["answer"]


def test_chat_sse_stream_and_session_lifecycle() -> None:
    client = _make_client()
    client.delete("/api/v1/sessions/demo_sess")

    # 환자 컨텍스트 등록 (연령대=성인)
    ctx_res = client.put(
        "/api/v1/sessions/demo_sess/context",
        json={"age_group": "성인", "conditions": "천식"},
    )
    assert ctx_res.status_code == 200
    assert ctx_res.json()["patient_context"]["age_group"] == "성인"

    # SSE 스트리밍 호출
    events: list[tuple[str, dict[str, Any]]] = []
    with client.stream(
        "POST",
        "/api/v1/chat/stream",
        json={"query": "화상 물집 처치 방법 알려줘", "session_id": "demo_sess"},
    ) as resp:
        assert resp.status_code == 200
        current_event = ""
        for raw_line in resp.iter_lines():
            line = raw_line.strip()
            if line.startswith("event:"):
                current_event = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                events.append((current_event, json.loads(line.split(":", 1)[1].strip())))

    event_names = [e[0] for e in events]
    assert "status" in event_names
    assert "triage" in event_names
    assert "token" in event_names
    assert "answer" in event_names
    assert event_names.index("triage") < event_names.index("token")
    assert event_names[-1] == "done"
    streamed_text = "".join(data.get("delta", "") for name, data in events if name == "token")
    assert "터뜨리지 마세요" in streamed_text

    # 세션 이력 확인
    sess = client.get("/api/v1/sessions/demo_sess")
    assert sess.status_code == 200
    assert len(sess.json()["turns"]) == 2

    # 메트릭 확인
    metrics = client.get("/api/v1/metrics")
    assert metrics.status_code == 200
    assert metrics.json()["total_requests"] >= 1

    # 세션 삭제
    deleted = client.delete("/api/v1/sessions/demo_sess")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True


def test_api_multiturn_clarify_followup_persists_route_and_merges() -> None:
    client = _make_client()

    t1 = client.post("/api/v1/chat", json={"query": "목에 뭐가 걸렸어요", "session_id": "mt_s1"})
    assert t1.status_code == 200
    assert t1.json()["route_taken"] == "clarify"

    t2 = client.post(
        "/api/v1/chat",
        json={"query": "1살 미만 아기이고 기침을 못 하고 숨을 못 쉬어요", "session_id": "mt_s1"},
    )
    assert t2.status_code == 200
    body = t2.json()
    assert body["route_taken"] == "rag"
    assert body["needs_clarification"] is False
    assert body["call_119"] is True
    assert "choking" in body["detected_situations"]
