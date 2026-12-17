from __future__ import annotations

from contextlib import redirect_stdout
import sys
from threading import Lock
from typing import Any

from config.settings import Settings, get_settings
from src.mcp_server.resources import read_preprocess_stats, read_source_catalog
from src.rag.schemas import RetrievedChunk, SourceType
from src.utils.logger import get_logger

logger = get_logger(__name__)

_RETRIEVER_LOCK = Lock()
_RETRIEVER_CACHE: dict[tuple[str, str, str, str], Any] = {}


def _normalize_source_type(metadata: dict[str, Any], chunk_id: str) -> SourceType:
    """청크 메타데이터에서 논리적 출처 구분(`external` | `internal` | `unknown`)을 판별합니다."""
    doc_id = str(metadata.get("doc_id") or "").upper()
    if doc_id.startswith("EXT-") or chunk_id.upper().startswith("EXT-"):
        return "external"
    if doc_id.startswith("INT-") or chunk_id.upper().startswith("INT-"):
        return "internal"

    raw_type = str(metadata.get("source_type") or "").strip().lower()
    if raw_type in {"internal", "external", "mcp"}:
        return raw_type  # type: ignore[return-value]

    source_file = str(metadata.get("source_file") or "").lower()
    if "internal" in source_file:
        return "internal"
    if "external" in source_file:
        return "external"
    return "unknown"


def _resolve_page_label(metadata: dict[str, Any]) -> int | str | None:
    """청크 메타데이터에서 페이지 또는 섹션 표기를 추출합니다."""
    section = str(metadata.get("section") or "").strip()
    page_start = metadata.get("page_start")
    page_end = metadata.get("page_end")

    if isinstance(page_start, int):
        if isinstance(page_end, int) and page_end != page_start:
            page_str = f"p.{page_start}-{page_end}"
        else:
            page_str = f"p.{page_start}"
        if section and not section.lower().startswith("pdf p."):
            return f"{section} ({page_str})"
        return page_str

    if section:
        return section

    raw_page = metadata.get("page")
    if isinstance(raw_page, (int, str)):
        return raw_page
    return None


def _hit_to_retrieved_chunk(hit: dict[str, Any]) -> RetrievedChunk | None:
    """`Retriever.search()` 결과 1건을 표준 `RetrievedChunk`로 변환합니다."""
    chunk_id = str(hit.get("id") or hit.get("chunk_id") or "").strip()
    text = str(hit.get("document") or hit.get("text") or "").strip()
    if not chunk_id or not text:
        return None

    raw_meta = hit.get("metadata")
    metadata: dict[str, Any] = dict(raw_meta) if isinstance(raw_meta, dict) else {}

    doc_name = str(
        metadata.get("source_doc")
        or metadata.get("title")
        or metadata.get("doc_name")
        or metadata.get("doc_id")
        or "unknown_doc"
    ).strip()

    source_type = _normalize_source_type(metadata, chunk_id)
    page = _resolve_page_label(metadata)

    raw_score = hit.get("cosine_similarity")
    if raw_score is None:
        raw_score = hit.get("score")
    if raw_score is None and hit.get("distance") is not None:
        raw_score = 1.0 - float(hit["distance"])
    score = max(0.0, min(1.0, float(raw_score if raw_score is not None else 0.0)))

    enriched_meta = dict(metadata)
    if hit.get("distance") is not None:
        enriched_meta["distance"] = round(float(hit["distance"]), 4)
    enriched_meta["cosine_similarity"] = round(score, 4)
    for extra_key in ("bm25_score", "rrf_score", "lexical_overlap"):
        if hit.get(extra_key) is not None and extra_key not in enriched_meta:
            enriched_meta[extra_key] = hit[extra_key]
    if page is not None and "page" not in enriched_meta:
        enriched_meta["page"] = page

    return RetrievedChunk(
        chunk_id=chunk_id,
        text=text,
        doc_name=doc_name,
        source_type=source_type,
        page=page,
        score=round(score, 4),
        metadata=enriched_meta,
    )


def _serialize_chunk(chunk: RetrievedChunk) -> dict[str, Any]:
    """`RetrievedChunk`를 MCP Tool JSON 직렬화 가능 딕셔너리로 변환합니다."""
    return {
        "chunk_id": chunk.chunk_id,
        "text": chunk.text,
        "doc_name": chunk.doc_name,
        "source_type": chunk.source_type,
        "page": chunk.page,
        "score": round(float(chunk.score), 4),
        "metadata": dict(chunk.metadata or {}),
    }


def get_cached_retriever(settings: Settings | None = None) -> Any:
    """ChromaDB + 임베딩 모델 기반 `Retriever`를 프로세스 내 싱글톤으로 로드합니다."""
    cfg = settings or get_settings()
    key = (
        str(cfg.retrieval.vector_db_path),
        cfg.retrieval.collection_name,
        cfg.llm.embedding_model,
        cfg.llm.embedding_device,
    )

    with _RETRIEVER_LOCK:
        cached = _RETRIEVER_CACHE.get(key)
        if cached is not None:
            return cached

        from src.retrieval.retriever import Retriever

        logger.info(
            "Retriever 초기화: persist_dir=%s, collection=%s, model=%s, device=%s",
            cfg.retrieval.vector_db_path,
            cfg.retrieval.collection_name,
            cfg.llm.embedding_model,
            cfg.llm.embedding_device,
        )
        with redirect_stdout(sys.stderr):
            instance = Retriever(
                persist_dir=cfg.retrieval.vector_db_path,
                model_name=cfg.llm.embedding_model,
                collection_name=cfg.retrieval.collection_name,
                device=cfg.llm.embedding_device,
            )
        _RETRIEVER_CACHE[key] = instance
        return instance


def clear_retriever_cache() -> None:
    """테스트 및 재설정 시 캐시된 Retriever 인스턴스를 비웁니다."""
    with _RETRIEVER_LOCK:
        _RETRIEVER_CACHE.clear()


def search_documents_tool(
    query: str,
    *,
    top_k: int | None = None,
    source_type: SourceType | str | None = None,
    doc_id: str | None = None,
    doc_name: str | None = None,
    situation: str | None = None,
    clinical_reviewed_only: bool = False,
    settings: Settings | None = None,
    retriever: Any | None = None,
) -> dict[str, Any]:
    """질의와 선택적 메타데이터 필터로 응급처치 관련 문서 청크를 검색합니다."""
    cleaned_query = (query or "").strip()
    if not cleaned_query:
        return {
            "query": "",
            "top_k": top_k or 0,
            "source_type": source_type,
            "doc_id": doc_id,
            "doc_name": doc_name,
            "situation": situation,
            "count": 0,
            "chunks": [],
            "status": "empty_query",
        }

    cfg = settings or get_settings()
    effective_top_k = max(1, int(top_k or cfg.retrieval.retrieval_top_k))
    active_retriever = retriever if retriever is not None else get_cached_retriever(cfg)

    # 후처리 필터(source_type, doc_name)가 지정된 경우 여유 있게 조회
    fetch_k = effective_top_k * 2 if (source_type or doc_name) else effective_top_k

    raw_hits = active_retriever.search(
        query=cleaned_query,
        top_k=fetch_k,
        doc_id=doc_id,
        situation=situation,
        clinical_reviewed_only=clinical_reviewed_only,
    )

    chunks: list[RetrievedChunk] = []
    norm_source_filter = str(source_type).strip().lower() if source_type else None
    norm_doc_filter = str(doc_name).strip().lower() if doc_name else None

    for hit in raw_hits:
        chunk = _hit_to_retrieved_chunk(hit)
        if chunk is None:
            continue
        if norm_source_filter and norm_source_filter != "all":
            if chunk.source_type.lower() != norm_source_filter:
                continue
        if norm_doc_filter:
            candidate_doc_id = str(chunk.metadata.get("doc_id") or "").lower()
            if norm_doc_filter not in chunk.doc_name.lower() and norm_doc_filter != candidate_doc_id:
                continue
        chunks.append(chunk)
        if len(chunks) >= effective_top_k:
            break

    serialized = [_serialize_chunk(c) for c in chunks]
    logger.info(
        "MCP Tool search_documents 실행: query_len=%d, returned=%d, doc_id=%s, situation=%s",
        len(cleaned_query),
        len(serialized),
        doc_id or "all",
        situation or "all",
    )
    return {
        "query": cleaned_query,
        "top_k": effective_top_k,
        "source_type": source_type,
        "doc_id": doc_id,
        "doc_name": doc_name,
        "situation": situation,
        "count": len(serialized),
        "chunks": serialized,
        "status": "ok",
    }


def get_document_metadata_tool(
    doc_name: str,
    *,
    chunks: list[RetrievedChunk] | None = None,
) -> dict[str, Any]:
    """문서 ID(`EXT-01` 등) 또는 문서명(`화상` 등)으로 카탈로그 및 청크 메타데이터를 조회합니다."""
    target = (doc_name or "").strip()
    if not target:
        return {"query": "", "found": False, "status": "empty_identifier"}

    catalog = read_source_catalog()
    preprocess_stats = read_preprocess_stats()
    target_lower = target.lower()

    matched_row: dict[str, str] | None = None
    for row in catalog:
        doc_id = row.get("doc_id", "")
        title = row.get("title", "")
        filename = row.get("filename", "")
        if (
            doc_id.lower() == target_lower
            or title.lower() == target_lower
            or filename.lower() == target_lower
            or target_lower in title.lower()
        ):
            matched_row = row
            break

    if matched_row is not None:
        doc_id = matched_row.get("doc_id", "")
        stat = preprocess_stats.get(doc_id, {})
        chunk_count = int(stat["chunk_count"]) if stat.get("chunk_count", "").isdigit() else 0
        return {
            "found": True,
            "doc_id": doc_id,
            "doc_name": matched_row.get("title", doc_id),
            "filename": matched_row.get("filename", ""),
            "category": matched_row.get("category", ""),
            "publisher": matched_row.get("publisher", ""),
            "source_type": "internal" if doc_id.upper().startswith("INT-") else "external",
            "file_format": matched_row.get("source_type", ""),
            "audience": matched_row.get("audience", ""),
            "updated_at": matched_row.get("updated_at", ""),
            "source_url": matched_row.get("source_url", ""),
            "rag_use": matched_row.get("rag_use", ""),
            "license_or_usage_note": matched_row.get("license_or_usage_note", ""),
            "chunk_count": chunk_count,
            "indexing_recommendation": stat.get("recommendation", ""),
            "status": "ok",
        }

    # 카탈로그에 없을 경우 인메모리 청크 리스트에서 보조 검색
    source_chunks = list(chunks or [])
    matched_chunks = [
        c
        for c in source_chunks
        if c.doc_name.lower() == target_lower
        or str(c.metadata.get("doc_id") or "").lower() == target_lower
    ]
    if matched_chunks:
        pages = sorted({str(c.page) for c in matched_chunks if c.page is not None})
        return {
            "found": True,
            "doc_name": matched_chunks[0].doc_name,
            "chunk_count": len(matched_chunks),
            "source_type": matched_chunks[0].source_type,
            "pages": pages,
            "sample_metadata": dict(matched_chunks[0].metadata or {}),
            "status": "ok_from_chunks",
        }

    return {
        "doc_name": target,
        "found": False,
        "chunk_count": 0,
        "source_type": None,
        "pages": [],
        "status": "not_found",
    }


def check_red_flags_tool(
    query: str,
    *,
    patient_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """질의의 119 레드플래그·응급도·모호 조건 되묻기·OOD 여부를 정형 규칙으로 판정합니다."""
    from src.services.protocol_lookup import assess_triage

    assessment = assess_triage(query, patient_context=patient_context)
    return {
        "query": query,
        "is_ood": assessment.is_ood,
        "ood_reason": assessment.ood_reason,
        "emergency_level": assessment.emergency_level,
        "call_119": assessment.call_119,
        "detected_situations": assessment.detected_situations,
        "red_flags": [
            {
                "rule_id": rf.rule_id,
                "name": rf.name,
                "matched_trigger": rf.matched_trigger,
                "priority_action": rf.priority_action,
                "source_doc_id": rf.source_doc_id,
                "source_doc": rf.source_doc,
            }
            for rf in assessment.red_flags
        ],
        "needs_clarification": assessment.clarification is not None,
        "clarification": (
            {
                "rule_id": assessment.clarification.rule_id,
                "situation": assessment.clarification.situation,
                "question": assessment.clarification.question,
                "immediate_safety_note": assessment.clarification.immediate_safety_note,
            }
            if assessment.clarification is not None
            else None
        ),
        "matched_protocol_ids": [p.get("protocol_id") for p in assessment.matched_protocols],
        "status": "ok",
    }


def get_emergency_protocol_tool(
    query_or_situation: str,
) -> dict[str, Any]:
    """상황 코드(`cpr`, `choking`, `burns` 등) 또는 자연어 질의로 정형 응급 프로토콜을 조회합니다."""
    from src.services.protocol_lookup import lookup_protocols

    target = (query_or_situation or "").strip()
    if not target:
        return {"query": "", "found": False, "protocols": [], "status": "empty_query"}

    matched = lookup_protocols(query=target, situation=target)
    if not matched:
        matched = lookup_protocols(query=target)

    return {
        "query": target,
        "found": len(matched) > 0,
        "count": len(matched),
        "protocols": matched,
        "status": "ok" if matched else "not_found",
    }


def find_emergency_rooms_tool(
    sido: str | None = None,
    *,
    sigungu: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    limit: int = 5,
) -> dict[str, Any]:
    """GPS 좌표(최단 거리순) 또는 시·도/시·군·구 기준으로 응급의료기관 및 실시간 가용 병상을 조회합니다."""
    from src.services.emergency_facility_lookup import find_emergency_rooms

    result = find_emergency_rooms(sido=sido, sigungu=sigungu, lat=lat, lon=lon, limit=limit)
    result["status"] = "ok"
    return result


def find_nearby_aed_tool(
    sido: str | None = None,
    *,
    sigungu: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    limit: int = 5,
) -> dict[str, Any]:
    """GPS 좌표(최단 거리순) 또는 시·도/시·군·구 기준으로 자동심장충격기(AED) 설치 위치를 조회합니다."""
    from src.services.emergency_facility_lookup import find_nearby_aed

    result = find_nearby_aed(sido=sido, sigungu=sigungu, lat=lat, lon=lon, limit=limit)
    result["status"] = "ok"
    return result


def find_nearby_emergency_resources_tool(
    sido: str | None = None,
    *,
    sigungu: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    limit: int = 5,
) -> dict[str, Any]:
    """단일 호출로 주변 응급실과 AED 위치를 함께 조회합니다(모바일 통합 조회용)."""
    from src.services.emergency_facility_lookup import find_nearby_emergency_resources

    return find_nearby_emergency_resources(sido=sido, sigungu=sigungu, lat=lat, lon=lon, limit=limit)
