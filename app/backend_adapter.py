from __future__ import annotations

import json
from typing import Any

import httpx

from config.settings import get_settings
from src.mcp_server.tools import get_cached_retriever, search_documents_tool
from src.rag.graph import ProgressCallback, TokenCallback, TriageCallback, run_qa_graph
from src.rag.mcp_client import MCPClientWrapper
from src.rag.schemas import QAResponse, UserQuery


def build_inprocess_mcp_client(
    retriever: Any | None = None,
    *,
    retriever_loader: Any | None = None,
) -> MCPClientWrapper:
    """프로세스 내 캐시된 Retriever를 실제 검색 시점에 지연 로드해 MCP Tool 인터페이스로 호출합니다."""
    settings = get_settings()

    def _invoker(tool_name: str, args: dict[str, Any]) -> Any:
        if tool_name == "search_documents":
            active_ret = retriever
            if active_ret is None:
                active_ret = retriever_loader() if callable(retriever_loader) else get_cached_retriever(settings)
            return search_documents_tool(
                query=str(args.get("query") or ""),
                top_k=args.get("top_k"),
                source_type=args.get("source_type"),
                doc_id=args.get("doc_id"),
                doc_name=args.get("doc_name"),
                situation=args.get("situation"),
                settings=settings,
                retriever=active_ret,
            )
        raise ValueError(f"지원하지 않는 MCP Tool: {tool_name}")

    return MCPClientWrapper(config=settings.mcp, tool_invoker=_invoker)


def run_local_pipeline(
    query: UserQuery,
    *,
    use_stdio_mcp: bool = False,
    retriever: Any | None = None,
    retriever_loader: Any | None = None,
    enable_llm_grading: bool = True,
    progress_callback: ProgressCallback | None = None,
    token_callback: TokenCallback | None = None,
) -> QAResponse:
    """Streamlit에서 직접 LangGraph + MCP + ChromaDB 파이프라인을 실행합니다."""
    settings = get_settings()
    if use_stdio_mcp:
        return run_qa_graph(
            query,
            settings=settings,
            mcp_client=None,
            retriever=retriever,
            enable_llm_grading=enable_llm_grading,
            progress_callback=progress_callback,
            token_callback=token_callback,
        )

    mcp_client = build_inprocess_mcp_client(
        retriever=retriever,
        retriever_loader=retriever_loader,
    )
    return run_qa_graph(
        query,
        settings=settings,
        mcp_client=mcp_client,
        retriever=retriever,
        enable_llm_grading=enable_llm_grading,
        progress_callback=progress_callback,
        token_callback=token_callback,
    )


def run_fastapi_sse_pipeline(
    query: UserQuery,
    *,
    api_base_url: str = "http://127.0.0.1:8000",
    use_stdio_mcp: bool = False,
    enable_llm_grading: bool = True,
    progress_callback: ProgressCallback | None = None,
    token_callback: TokenCallback | None = None,
    triage_callback: TriageCallback | None = None,
    timeout_sec: float = 90.0,
) -> QAResponse:
    """FastAPI `POST /api/v1/chat/stream` SSE 엔드포인트를 호출해 진행 상태, 실시간 토큰, 최종 응답을 수신합니다."""
    url = f"{api_base_url.rstrip('/')}/api/v1/chat/stream"
    body = {
        "query": query.question,
        "session_id": query.session_id or "streamlit_session",
        "top_k": query.top_k,
        "model_mode": query.model_mode or "base",
        "use_stdio_mcp": use_stdio_mcp,
        "enable_llm_grading": enable_llm_grading,
        "patient_context": query.patient_context,
    }

    current_event = "message"
    answer_payload: dict[str, Any] | None = None
    error_message: str | None = None

    with httpx.Client(timeout=timeout_sec) as client:
        with client.stream("POST", url, json=body) as resp:
            resp.raise_for_status()
            for raw_line in resp.iter_lines():
                line = raw_line.strip()
                if not line:
                    continue
                if line.startswith("event:"):
                    current_event = line.split(":", 1)[1].strip()
                elif line.startswith("data:"):
                    data_str = line.split(":", 1)[1].strip()
                    try:
                        parsed = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    if current_event == "status" and progress_callback is not None:
                        progress_callback(
                            str(parsed.get("stage") or "running"),
                            str(parsed.get("message") or ""),
                        )
                    elif current_event == "triage" and triage_callback is not None:
                        triage_callback(parsed)
                    elif current_event == "token" and token_callback is not None:
                        delta = str(parsed.get("delta") or "")
                        if delta:
                            token_callback(delta)
                    elif current_event == "answer":
                        answer_payload = parsed
                    elif current_event == "error":
                        error_message = str(parsed.get("message") or "서버 오류")

    if answer_payload is not None:
        return QAResponse.model_validate(answer_payload)
    raise RuntimeError(error_message or "FastAPI SSE 응답에서 최종 답변을 수신하지 못했습니다.")


def reset_fastapi_session(
    session_id: str,
    *,
    api_base_url: str = "http://127.0.0.1:8000",
    timeout_sec: float = 5.0,
) -> None:
    """FastAPI 백엔드 세션의 대화 이력과 환자 컨텍스트를 초기화합니다."""
    url = f"{api_base_url.rstrip('/')}/api/v1/sessions/{session_id}"
    try:
        with httpx.Client(timeout=timeout_sec) as client:
            client.delete(url)
    except Exception:  # noqa: BLE001
        pass


def fetch_emergency_facilities_api(
    kind: str,
    *,
    sido: str | None = None,
    sigungu: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    limit: int = 5,
    api_base_url: str = "http://127.0.0.1:8000",
    timeout_sec: float = 8.0,
) -> dict[str, Any]:
    """FastAPI `/api/v1/facilities/{er|aed|nearby}` 엔드포인트로 응급실 또는 AED 정보를 조회합니다."""
    endpoint = kind if kind in {"er", "aed", "nearby"} else "nearby"
    params: dict[str, Any] = {"limit": limit}
    if sido and sido.strip():
        params["sido"] = sido.strip()
    if sigungu and sigungu.strip():
        params["sigungu"] = sigungu.strip()
    if lat is not None and lon is not None:
        params["lat"] = lat
        params["lon"] = lon
    url = f"{api_base_url.rstrip('/')}/api/v1/facilities/{endpoint}"
    with httpx.Client(timeout=timeout_sec) as client:
        resp = client.get(url, params=params)
        resp.raise_for_status()
        return resp.json()
