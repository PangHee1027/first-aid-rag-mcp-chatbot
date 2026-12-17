from __future__ import annotations

import asyncio
import json
from queue import Empty, Queue
import threading
from typing import Any, AsyncIterator

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse

from config.settings import get_settings
from src.api.schemas import ChatRequest, PatientContextUpdateRequest, TriageRequest
from src.mcp_server.resources import (
    get_catalog_resource_json,
    get_red_flags_resource_json,
    get_response_policy_json,
)
from src.mcp_server.tools import (
    check_red_flags_tool,
    get_cached_retriever,
    get_emergency_protocol_tool,
    search_documents_tool,
)
from src.rag.graph import ProgressCallback, TokenCallback, TriageCallback, run_qa_graph
from src.rag.mcp_client import MCPClientWrapper
from src.rag.schemas import QAResponse, UserQuery
from src.services.session_store import SessionStore, get_session_store
from src.utils.logger import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1", tags=["first-aid-rag"])


def _get_store(request: Request) -> SessionStore:
    store = getattr(request.app.state, "session_store", None)
    return store if isinstance(store, SessionStore) else get_session_store()


def _execute_chat(
    request: Request,
    payload: ChatRequest,
    *,
    progress_callback: ProgressCallback | None = None,
    token_callback: TokenCallback | None = None,
    triage_callback: TriageCallback | None = None,
) -> QAResponse:
    settings = get_settings()
    store = _get_store(request)

    session = store.get_or_create(payload.session_id)
    merged_context = {**session.patient_context, **payload.patient_context}
    history = store.get_chat_history(payload.session_id)

    user_query = UserQuery(
        question=payload.query,
        model_mode=payload.model_mode,
        top_k=payload.top_k,
        session_id=payload.session_id,
        patient_context=merged_context,
        chat_history=history,
    )

    custom_runner = getattr(request.app.state, "qa_runner", None)
    if callable(custom_runner):
        if progress_callback is not None:
            progress_callback("triage", "질문 분석 및 응급도 확인 중...")
        response: QAResponse = custom_runner(user_query)
        if token_callback is not None and response.answer:
            token_callback(response.answer)
    else:
        injected_retriever = getattr(request.app.state, "retriever", None)
        injected_llm = getattr(request.app.state, "llm_client", None)
        injected_mcp = getattr(request.app.state, "mcp_client", None)

        if injected_mcp is not None:
            mcp_client = injected_mcp
        elif payload.use_stdio_mcp:
            mcp_client = None
        else:
            # OOD/되묻기 요청에서 불필요한 임베딩 모델 로딩을 피하기 위해 실제 검색 시점에만 지연 로드
            def _lazy_inprocess_invoker(tool: str, args: dict[str, Any]) -> Any:
                active_retriever = injected_retriever or get_cached_retriever(settings)
                return search_documents_tool(
                    query=str(args.get("query") or ""),
                    top_k=args.get("top_k"),
                    source_type=args.get("source_type"),
                    doc_id=args.get("doc_id"),
                    doc_name=args.get("doc_name"),
                    situation=args.get("situation"),
                    settings=settings,
                    retriever=active_retriever,
                )

            mcp_client = MCPClientWrapper(
                config=settings.mcp,
                tool_invoker=_lazy_inprocess_invoker,
            )

        response = run_qa_graph(
            user_query,
            settings=settings,
            mcp_client=mcp_client,
            llm_client=injected_llm,
            retriever=injected_retriever,
            enable_llm_grading=payload.enable_llm_grading,
            progress_callback=progress_callback,
            token_callback=token_callback,
            triage_callback=triage_callback,
        )

    store.append_interaction(
        payload.session_id,
        question=payload.query,
        answer=response.answer,
        route_taken=response.route_taken,
        emergency_level=response.emergency_level,
        call_119=response.call_119,
        latency_ms=response.latency_ms,
        red_flags=response.red_flags,
        detected_situations=response.detected_situations,
        trace_steps=response.trace_steps,
        citations_count=len(response.citations),
        is_refused=response.is_refused,
    )
    return response


@router.get("/health")
def health_check() -> dict[str, Any]:
    """서버 상태, 벡터DB 준비 여부, 카탈로그 및 프로토콜 건수를 반환합니다."""
    settings = get_settings()
    catalog = json.loads(get_catalog_resource_json())
    protocols = json.loads(get_red_flags_resource_json())
    return {
        "status": "ok",
        "service": "first-aid-rag-mcp-api",
        "env": settings.runtime.app_env,
        "vector_db_ready": settings.retrieval.vector_db_path.exists(),
        "collection_name": settings.retrieval.collection_name,
        "embedding_model": settings.llm.embedding_model,
        "retrieval_mode": "hybrid_dense_bm25_rrf",
        "llm_model": settings.llm.base_llm_model,
        "llm_reasoning_effort": settings.llm.llm_reasoning_effort,
        "openai_key_configured": settings.llm.has_valid_openai_api_key,
        "catalog_documents": catalog.get("total_documents", 0),
        "indexed_chunks": catalog.get("total_indexed_chunks", 0),
        "protocol_count": protocols.get("protocol_count", 0),
        "red_flag_count": protocols.get("red_flag_count", 0),
    }


@router.post("/chat", response_model=QAResponse)
def chat_endpoint(payload: ChatRequest, request: Request) -> QAResponse:
    """동기 RAG + MCP 응급처치 질의응답을 실행합니다."""
    return _execute_chat(request, payload)


@router.post("/chat/stream")
async def chat_stream_endpoint(payload: ChatRequest, request: Request) -> StreamingResponse:
    """LangGraph 노드 진행 상태, 실시간 LLM 토큰(`token`), 최종 `QAResponse`(`answer`)를 SSE로 스트리밍합니다."""
    event_queue: Queue[tuple[str, dict[str, Any]]] = Queue()

    def _on_progress(stage: str, message: str) -> None:
        event_queue.put(("status", {"stage": stage, "message": message}))

    def _on_triage(triage_payload: dict[str, Any]) -> None:
        event_queue.put(("triage", triage_payload))

    def _on_token(delta: str) -> None:
        if delta:
            event_queue.put(("token", {"delta": delta}))

    def _worker() -> None:
        try:
            response = _execute_chat(
                request,
                payload,
                progress_callback=_on_progress,
                token_callback=_on_token,
                triage_callback=_on_triage,
            )
            event_queue.put(("answer", response.model_dump()))
        except Exception as exc:  # noqa: BLE001
            logger.exception("SSE 스트리밍 처리 오류: %s", exc)
            event_queue.put(
                (
                    "error",
                    {"message": "응급처치 안내 처리 중 일시적인 오류가 발생했습니다. 위급 시 즉시 119에 신고하세요."},
                )
            )
        finally:
            event_queue.put(("done", {"status": "completed"}))

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()

    async def _event_generator() -> AsyncIterator[str]:
        while True:
            try:
                event_name, data = event_queue.get_nowait()
            except Empty:
                await asyncio.sleep(0.01)
                continue

            encoded = json.dumps(data, ensure_ascii=False)
            yield f"event: {event_name}\ndata: {encoded}\n\n"
            if event_name == "done":
                break

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/triage")
def triage_endpoint(payload: TriageRequest) -> dict[str, Any]:
    """LLM 호출 없이 119 레드플래그·응급도·되묻기·OOD 여부를 즉시 판정합니다."""
    return check_red_flags_tool(payload.query, patient_context=payload.patient_context)


@router.get("/protocols")
def protocols_endpoint(
    situation: str | None = Query(default=None, description="상황 코드(예: cpr, choking, burns)"),
    query: str | None = Query(default=None, description="검색 키워드"),
) -> dict[str, Any]:
    """정형 응급 프로토콜 및 119 레드플래그 기준표를 조회합니다."""
    if situation or query:
        return get_emergency_protocol_tool(situation or query or "")
    return json.loads(get_red_flags_resource_json())


@router.get("/catalog")
def catalog_endpoint() -> dict[str, Any]:
    """등록된 공식 응급처치 원천 문서 카탈로그와 청크 통계를 조회합니다."""
    return json.loads(get_catalog_resource_json())


@router.get("/policy")
def policy_endpoint() -> dict[str, Any]:
    """근거 기반 응답 및 안전 정책을 조회합니다."""
    return json.loads(get_response_policy_json())


@router.get("/sessions/{session_id}")
def get_session_endpoint(session_id: str, request: Request) -> dict[str, Any]:
    """세션의 대화 이력과 등록된 환자·상황 컨텍스트를 조회합니다."""
    store = _get_store(request)
    rec = store.get(session_id)
    if rec is None:
        return {
            "session_id": session_id,
            "exists": False,
            "patient_context": {},
            "turns": [],
        }
    return {
        "session_id": rec.session_id,
        "exists": True,
        "created_at": rec.created_at,
        "updated_at": rec.updated_at,
        "patient_context": rec.patient_context,
        "turns": rec.turns,
    }


@router.put("/sessions/{session_id}/context")
def update_session_context_endpoint(
    session_id: str,
    payload: PatientContextUpdateRequest,
    request: Request,
) -> dict[str, Any]:
    """세션별 환자·상황 컨텍스트(연령대, 기저질환, 알레르기 등)를 등록·갱신합니다."""
    store = _get_store(request)
    rec = store.update_patient_context(session_id, payload.model_dump(exclude_unset=True))
    return {
        "session_id": rec.session_id,
        "patient_context": rec.patient_context,
        "updated_at": rec.updated_at,
    }


@router.delete("/sessions/{session_id}")
def delete_session_endpoint(session_id: str, request: Request) -> dict[str, Any]:
    """세션의 대화 이력과 환자 컨텍스트를 초기화합니다."""
    store = _get_store(request)
    deleted = store.delete(session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="해당 세션을 찾을 수 없습니다.")
    return {"session_id": session_id, "deleted": True}


@router.get("/metrics")
def metrics_endpoint(request: Request) -> dict[str, Any]:
    """현재 서버 세션의 요청 수, 경로 분포, 평균 응답 시간 통계를 반환합니다."""
    store = _get_store(request)
    return store.get_metrics()


@router.get("/facilities/er")
def find_emergency_rooms_endpoint(
    sido: str | None = Query(default=None, description="시·도 (예: 서울특별시, 경기, 부산 — lat/lon 미지정 시 기본 서울특별시)"),
    sigungu: str | None = Query(default=None, description="시·군·구 (선택, 예: 강남구, 수원시)"),
    lat: float | None = Query(default=None, ge=-90.0, le=90.0, description="현위치 위도 (WGS84, 예: 37.4979)"),
    lon: float | None = Query(default=None, ge=-180.0, le=180.0, description="현위치 경도 (WGS84, 예: 127.0276)"),
    limit: int = Query(default=5, ge=1, le=15, description="반환 건수"),
) -> dict[str, Any]:
    """GPS 좌표(최단 거리순) 또는 행정구역 기준으로 응급의료기관 및 실시간 가용 병상을 조회합니다."""
    from src.mcp_server.tools import find_emergency_rooms_tool

    if (lat is None) != (lon is None):
        raise HTTPException(status_code=422, detail="lat과 lon은 함께 전달해야 합니다.")
    return find_emergency_rooms_tool(sido=sido, sigungu=sigungu, lat=lat, lon=lon, limit=limit)


@router.get("/facilities/aed")
def find_nearby_aed_endpoint(
    sido: str | None = Query(default=None, description="시·도 (예: 서울특별시, 경기, 부산 — lat/lon 미지정 시 기본 서울특별시)"),
    sigungu: str | None = Query(default=None, description="시·군·구 (선택, 예: 강남구, 수원시)"),
    lat: float | None = Query(default=None, ge=-90.0, le=90.0, description="현위치 위도 (WGS84, 예: 37.4979)"),
    lon: float | None = Query(default=None, ge=-180.0, le=180.0, description="현위치 경도 (WGS84, 예: 127.0276)"),
    limit: int = Query(default=5, ge=1, le=15, description="반환 건수"),
) -> dict[str, Any]:
    """GPS 좌표(최단 거리순) 또는 행정구역 기준으로 주변 자동심장충격기(AED) 설치 위치를 조회합니다."""
    from src.mcp_server.tools import find_nearby_aed_tool

    if (lat is None) != (lon is None):
        raise HTTPException(status_code=422, detail="lat과 lon은 함께 전달해야 합니다.")
    return find_nearby_aed_tool(sido=sido, sigungu=sigungu, lat=lat, lon=lon, limit=limit)


@router.get("/facilities/nearby")
def find_nearby_facilities_endpoint(
    sido: str | None = Query(default=None, description="시·도 (선택)"),
    sigungu: str | None = Query(default=None, description="시·군·구 (선택)"),
    lat: float | None = Query(default=None, ge=-90.0, le=90.0, description="현위치 위도 (WGS84)"),
    lon: float | None = Query(default=None, ge=-180.0, le=180.0, description="현위치 경도 (WGS84)"),
    limit: int = Query(default=5, ge=1, le=15, description="항목별 반환 건수"),
) -> dict[str, Any]:
    """Flutter 모바일 `03. 주변 응급실·AED` 화면용 통합 조회(단일 호출로 응급실+AED 동시 반환)."""
    from src.mcp_server.tools import find_nearby_emergency_resources_tool

    if (lat is None) != (lon is None):
        raise HTTPException(status_code=422, detail="lat과 lon은 함께 전달해야 합니다.")
    return find_nearby_emergency_resources_tool(sido=sido, sigungu=sigungu, lat=lat, lon=lon, limit=limit)


@router.post("/voice/transcribe")
async def transcribe_voice_endpoint(
    request: Request,
    file: UploadFile = File(..., description="Push-to-Talk 녹음 오디오 파일 (m4a, wav, webm, mp3 등, 최대 10MB)"),
    language: str = Form(default="ko", description="음성 언어 코드 (기본 ko)"),
) -> dict[str, Any]:
    """환자·목격자의 Push-to-Talk 음성을 디스크 저장 없이 인메모리로 텍스트 변환(STT)합니다."""
    from src.services.voice_transcriber import (
        VoiceTranscriptionError,
        transcribe_audio_bytes,
    )

    audio_bytes = await file.read()
    try:
        result = transcribe_audio_bytes(
            audio_bytes,
            filename=file.filename,
            content_type=file.content_type,
            language=language,
        )
    except VoiceTranscriptionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    # 16kHz 32kbps 압축 기준(~4KB/s) 추정 초수 및 모델 단가로 비용 집계 (원본 오디오 미저장)
    est_seconds = max(1.0, round(len(audio_bytes) / 4000.0, 1))
    model_used = str(result.get("model") or "gpt-4o-mini-transcribe")
    per_sec_usd = 0.0001 if "whisper" in model_used.lower() else 0.00005
    _get_store(request).record_media_usage(
        event_type="voice_stt",
        model=model_used,
        units=est_seconds,
        usd_cost=est_seconds * per_sec_usd,
    )
    return result


@router.post("/vision/analyze")
async def analyze_vision_endpoint(
    request: Request,
    file: UploadFile = File(..., description="스냅샷 사진 파일 (jpg, png, webp, 최대 10MB)"),
    note: str = Form(default="", description="사용자가 함께 적은 증상·상황 메모 (선택)"),
) -> dict[str, Any]:
    """환자·부위 스냅샷 사진을 디스크 저장 없이 인메모리로 시각적 트리아지(Visual Triage) 분석합니다."""
    from src.services.vision_analyzer import (
        VisionAnalysisError,
        analyze_snapshot_image,
    )

    image_bytes = await file.read()
    try:
        result = analyze_snapshot_image(
            image_bytes,
            filename=file.filename,
            content_type=file.content_type,
            user_note=note,
        )
    except VisionAnalysisError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    model_used = str(result.get("model") or "gpt-6-luna")
    # gpt-6-luna detail="low" (~650 in + ~300 out ≈ $0.00024)
    photo_usd = 0.00024
    _get_store(request).record_media_usage(
        event_type="vision",
        model=model_used,
        units=1.0,
        usd_cost=photo_usd,
    )
    return result
