from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field

from config.settings import PROJECT_ROOT, get_settings
from src.mcp_server.resources import get_catalog_resource_json
from src.mcp_server.tools import search_documents_tool
from src.services.protocol_lookup import (
    assess_triage,
    has_explicit_medical_context,
    has_figurative_ood_signal,
    load_emergency_protocols,
)
from src.services.session_store import SessionStore, get_session_store
from src.utils.logger import get_logger

logger = get_logger(__name__)

admin_router = APIRouter(prefix="/api/v1/admin", tags=["admin-ops"])


def _verify_admin_access(x_admin_key: str | None = Header(default=None, alias="X-Admin-Key")) -> None:
    """`ADMIN_API_KEY` 환경변수가 설정된 경우 `X-Admin-Key` 헤더를 검증합니다."""
    expected = (os.getenv("ADMIN_API_KEY") or "").strip()
    if not expected:
        return
    if not x_admin_key or x_admin_key.strip() != expected:
        raise HTTPException(status_code=401, detail="유효한 관리자 키(X-Admin-Key)가 필요합니다.")


def _get_store(request: Request) -> SessionStore:
    store = getattr(request.app.state, "session_store", None)
    if isinstance(store, SessionStore):
        return store
    return get_session_store()


def _safe_read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001
        return None


class AdminDebugInspectRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000, description="분석할 테스트 질문")
    top_k: int = Field(default=6, ge=1, le=12, description="조회할 검색 청크 수")
    patient_context: dict[str, Any] = Field(default_factory=dict, description="테스트용 환자 컨텍스트")


@admin_router.get("/overview", dependencies=[Depends(_verify_admin_access)])
def admin_overview_endpoint(request: Request) -> dict[str, Any]:
    """관리자 대시보드 상단 KPI·시스템 헬스·경로 분포·최근 이상치 요약을 반환합니다."""
    settings = get_settings()
    store = _get_store(request)
    catalog = json.loads(get_catalog_resource_json())
    protocols_data = load_emergency_protocols()
    stats = store.get_aggregated_stats()
    recent_anomalies = store.list_sessions(filter_mode="refuse", limit=5)
    recent_119 = store.list_sessions(filter_mode="119", limit=5)

    data_go_kr_key = (os.getenv("DATA_GO_KR_API_KEY") or "").strip()
    admin_key_set = bool((os.getenv("ADMIN_API_KEY") or "").strip())

    return {
        "status": "ok",
        "auth_mode": "api_key" if admin_key_set else "dev_open",
        "privacy_policy": "zero_retention_media",
        "system_health": {
            "env": settings.runtime.app_env,
            "llm_model": settings.llm.base_llm_model,
            "llm_reasoning_effort": settings.llm.llm_reasoning_effort,
            "embedding_model": settings.llm.embedding_model,
            "openai_key_configured": settings.llm.has_valid_openai_api_key,
            "data_go_kr_configured": bool(data_go_kr_key and not data_go_kr_key.startswith("your_")),
            "vector_db_ready": settings.retrieval.vector_db_path.exists(),
            "collection_name": settings.retrieval.collection_name,
            "persistence_mode": stats["persistence_mode"],
        },
        "knowledge_summary": {
            "catalog_documents": catalog.get("total_documents", 0),
            "indexed_chunks": catalog.get("total_indexed_chunks", 0),
            "protocol_count": len(protocols_data.get("protocols", [])),
            "red_flag_count": len(protocols_data.get("red_flag_rules", [])),
        },
        "stats": stats,
        "estimated_cost": store.get_estimated_cost_summary(),
        "recent_refuse_sessions": [
            {
                "session_id": s["session_id"],
                "updated_at": s["updated_at"],
                "last_user_message": s["last_user_message"],
                "last_route": s["last_route"],
                "turn_pairs": s["turn_pairs"],
            }
            for s in recent_anomalies
        ],
        "recent_119_sessions": [
            {
                "session_id": s["session_id"],
                "updated_at": s["updated_at"],
                "last_user_message": s["last_user_message"],
                "last_route": s["last_route"],
                "turn_pairs": s["turn_pairs"],
            }
            for s in recent_119
        ],
    }


@admin_router.get("/sessions", dependencies=[Depends(_verify_admin_access)])
def admin_sessions_endpoint(
    request: Request,
    filter_mode: str = Query(
        default="all",
        alias="filter",
        description="필터 조건 (all | refuse | 119 | slow)",
    ),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    """영속화된 상담 세션과 턴별 트레이스(경로·119·레드플래그·응답시간)를 조회합니다."""
    store = _get_store(request)
    sessions = store.list_sessions(filter_mode=filter_mode, limit=limit)
    return {
        "filter": filter_mode,
        "count": len(sessions),
        "sessions": sessions,
    }


@admin_router.delete("/sessions/{session_id}", dependencies=[Depends(_verify_admin_access)])
def admin_delete_session_endpoint(session_id: str, request: Request) -> dict[str, Any]:
    """특정 상담 세션을 삭제합니다."""
    store = _get_store(request)
    deleted = store.delete(session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="해당 세션을 찾을 수 없습니다.")
    return {"session_id": session_id, "deleted": True}


@admin_router.delete("/sessions", dependencies=[Depends(_verify_admin_access)])
def admin_clear_sessions_endpoint(
    request: Request,
    confirm: bool = Query(default=False, description="전체 삭제 확인 플래그(true 필요)"),
) -> dict[str, Any]:
    """테스트 세션 전체를 일괄 초기화합니다 (`confirm=true` 필수)."""
    if not confirm:
        raise HTTPException(status_code=400, detail="전체 세션을 삭제하려면 confirm=true를 전달해야 합니다.")
    store = _get_store(request)
    removed = store.clear_all()
    return {"cleared": True, "deleted_count": removed}


@admin_router.post("/debug/inspect", dependencies=[Depends(_verify_admin_access)])
def admin_debug_inspect_endpoint(
    payload: AdminDebugInspectRequest,
    request: Request,
) -> dict[str, Any]:
    """세션을 오염시키지 않고 질의의 Triage 판정 + ChromaDB/BM25 Top-K 검색 결과를 투명하게 해부합니다."""
    settings = get_settings()
    q = payload.query.strip()
    t0 = time.perf_counter()

    assessment = assess_triage(q, patient_context=payload.patient_context)
    triage_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    figurative_signal = has_figurative_ood_signal(q)
    explicit_medical = has_explicit_medical_context(q)

    chunks: list[dict[str, Any]] = []
    retrieval_error: str | None = None
    retrieval_ms = 0.0

    if not assessment.is_ood:
        t1 = time.perf_counter()
        try:
            retriever = getattr(request.app.state, "retriever", None)
            search_res = search_documents_tool(
                query=q,
                top_k=payload.top_k,
                settings=settings,
                retriever=retriever,
            )
            chunks = list(search_res.get("chunks") or [])
        except Exception as exc:  # noqa: BLE001
            retrieval_error = str(exc)
            logger.warning("Admin debug search 실패: %s", exc)
        retrieval_ms = round((time.perf_counter() - t1) * 1000.0, 2)

    return {
        "query": q,
        "triage_ms": triage_ms,
        "retrieval_ms": retrieval_ms,
        "triage": {
            "is_ood": assessment.is_ood,
            "ood_reason": assessment.ood_reason,
            "has_figurative_signal": figurative_signal,
            "has_explicit_medical_context": explicit_medical,
            "emergency_level": assessment.emergency_level,
            "call_119": assessment.call_119,
            "needs_clarification": assessment.clarification is not None,
            "clarification_question": assessment.clarification.question
            if assessment.clarification
            else None,
            "detected_situations": list(assessment.detected_situations),
            "red_flags": [
                {
                    "rule_id": rf.rule_id,
                    "name": rf.name,
                    "matched_trigger": rf.matched_trigger,
                    "priority_action": rf.priority_action,
                    "source_doc": rf.source_doc,
                }
                for rf in assessment.red_flags
            ],
            "matched_protocols": [
                {
                    "protocol_id": p.get("protocol_id"),
                    "situation": p.get("situation"),
                    "title": p.get("title"),
                    "emergency_level": p.get("emergency_level"),
                    "call_119": p.get("call_119"),
                    "source_doc_id": p.get("source_doc_id"),
                }
                for p in assessment.matched_protocols
            ],
        },
        "retrieval_error": retrieval_error,
        "chunks": [
            {
                "chunk_id": c.get("chunk_id"),
                "doc_name": c.get("doc_name"),
                "source_type": c.get("source_type"),
                "page": c.get("page") or (c.get("metadata") or {}).get("section"),
                "score": round(float(c.get("score") or 0.0), 4),
                "lexical_overlap": round(
                    float((c.get("metadata") or {}).get("lexical_overlap", 0.0)), 4
                ),
                "rrf_score": round(
                    float((c.get("metadata") or {}).get("rrf_score", 0.0)), 5
                ),
                "text_preview": str(c.get("text") or "")[:300],
            }
            for c in chunks
        ],
    }


@admin_router.get("/evaluations", dependencies=[Depends(_verify_admin_access)])
def admin_evaluations_endpoint() -> dict[str, Any]:
    """저장된 Golden QA · E2E · 실전 스트레스 · 비유적 OOD 실측 평가 리포트를 통합 반환합니다."""
    processed = PROJECT_ROOT / "data" / "processed"
    return {
        "golden_qa": _safe_read_json(processed / "rag_eval_summary.json"),
        "e2e": _safe_read_json(processed / "e2e_eval_summary.json"),
        "stress": _safe_read_json(processed / "stress_eval_summary.json"),
        "figurative_ood": _safe_read_json(processed / "figurative_ood_eval_report.json"),
    }


@admin_router.get("/knowledge", dependencies=[Depends(_verify_admin_access)])
def admin_knowledge_endpoint() -> dict[str, Any]:
    """등록된 공식 문서 25종, 119 레드플래그 12종, 정형 응급 프로토콜 25종 전체를 반환합니다."""
    catalog = json.loads(get_catalog_resource_json())
    protocols_data = load_emergency_protocols()
    return {
        "catalog_summary": {
            "total_documents": catalog.get("total_documents", 0),
            "total_indexed_chunks": catalog.get("total_indexed_chunks", 0),
        },
        "documents": catalog.get("documents", []),
        "red_flag_rules": protocols_data.get("red_flag_rules", []),
        "protocols": protocols_data.get("protocols", []),
    }
