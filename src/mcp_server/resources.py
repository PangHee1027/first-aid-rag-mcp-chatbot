from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from config.settings import PROJECT_ROOT, Settings, get_settings
from src.rag.prompts import DEFAULT_REFUSAL_MESSAGE
from src.utils.logger import get_logger

logger = get_logger(__name__)

DEFAULT_CATALOG_PATH = PROJECT_ROOT / "data" / "source_catalog.csv"
DEFAULT_PREPROCESS_REPORT_PATH = PROJECT_ROOT / "data" / "processed" / "preprocess_report.csv"


def _resolve_project_path(path_value: str | Path) -> Path:
    path = Path(path_value)
    return path if path.is_absolute() else (PROJECT_ROOT / path)


def read_source_catalog(
    catalog_path: str | Path = DEFAULT_CATALOG_PATH,
) -> list[dict[str, str]]:
    """`data/source_catalog.csv`에서 등록된 내/외부 문서 카탈로그 항목을 읽습니다."""
    path = _resolve_project_path(catalog_path)
    if not path.exists() or not path.is_file():
        return []

    rows: list[dict[str, str]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as fp:
        reader = csv.DictReader(fp)
        for raw_row in reader:
            cleaned = {
                str(k).strip(): str(v).strip()
                for k, v in raw_row.items()
                if k is not None and v is not None
            }
            if any(cleaned.values()):
                rows.append(cleaned)
    return rows


def read_preprocess_stats(
    report_path: str | Path = DEFAULT_PREPROCESS_REPORT_PATH,
) -> dict[str, dict[str, str]]:
    """`data/processed/preprocess_report.csv`에서 문서별 청크 수 및 상태를 읽습니다."""
    path = _resolve_project_path(report_path)
    if not path.exists() or not path.is_file():
        return {}

    stats: dict[str, dict[str, str]] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as fp:
        reader = csv.DictReader(fp)
        for raw_row in reader:
            doc_id = str(raw_row.get("doc_id") or "").strip()
            if not doc_id:
                continue
            stats[doc_id] = {
                str(k).strip(): str(v).strip()
                for k, v in raw_row.items()
                if k is not None and v is not None
            }
    return stats


def _infer_origin_type(row: dict[str, str]) -> str:
    doc_id = (row.get("doc_id") or "").upper()
    if doc_id.startswith("EXT-"):
        return "external"
    if doc_id.startswith("INT-"):
        return "internal"
    raw_type = (row.get("source_type") or "").lower()
    if raw_type in {"external", "internal"}:
        return raw_type
    return "external"


def get_catalog_resource_json(
    catalog_path: str | Path = DEFAULT_CATALOG_PATH,
    preprocess_report_path: str | Path = DEFAULT_PREPROCESS_REPORT_PATH,
) -> str:
    """문서 카탈로그 요약, 청크 수 통계 및 목록을 JSON 문자열로 반환합니다."""
    entries = read_source_catalog(catalog_path)
    stats_by_doc = read_preprocess_stats(preprocess_report_path)

    enriched: list[dict[str, Any]] = []
    external_count = 0
    internal_count = 0
    total_chunks = 0

    for row in entries:
        origin = _infer_origin_type(row)
        if origin == "internal":
            internal_count += 1
        else:
            external_count += 1

        doc_id = row.get("doc_id", "")
        stat = stats_by_doc.get(doc_id, {})
        chunk_count = int(stat["chunk_count"]) if stat.get("chunk_count", "").isdigit() else 0
        total_chunks += chunk_count

        enriched.append(
            {
                **row,
                "origin_type": origin,
                "chunk_count": chunk_count,
                "indexing_recommendation": stat.get("recommendation", ""),
                "preprocess_status": stat.get("status", ""),
            }
        )

    payload: dict[str, Any] = {
        "resource": "catalog://documents",
        "domain": "emergency_first_aid",
        "catalog_path": str(_resolve_project_path(catalog_path)),
        "total_documents": len(enriched),
        "external_count": external_count,
        "internal_count": internal_count,
        "total_indexed_chunks": total_chunks,
        "documents": enriched,
    }
    logger.info(
        "MCP Resource catalog://documents 조회: total=%d, chunks=%d",
        len(enriched),
        total_chunks,
    )
    return json.dumps(payload, ensure_ascii=False, indent=2)


def get_response_policy_json(settings: Settings | None = None) -> str:
    """응급처치 근거 기반 응답, 119 우선 기준, 거절 및 폴백 정책을 JSON 문자열로 반환합니다."""
    cfg = settings or get_settings()
    min_score = (
        cfg.retrieval.min_relevance_score
        if cfg.retrieval.min_relevance_score is not None
        else cfg.retrieval.similarity_threshold
    )

    policy: dict[str, Any] = {
        "resource": "policy://grounded-qa",
        "domain": "emergency_first_aid",
        "grounding_required": True,
        "refuse_when_evidence_insufficient": True,
        "default_refusal_message": DEFAULT_REFUSAL_MESSAGE,
        "safety_rules": [
            "의식 저하, 무호흡/비정상 호흡, 심정지, 대량 출혈, 쇼크, 뇌졸중·심근경색·아나필락시스 의심 시 즉시 119 신고를 최우선 안내한다.",
            "의료진 전용 전문소생술·처방 약물 용량 결정·확진은 일반인 자가 처치로 안내하지 않는다.",
            "금기 행동(예: 경련 환자 억제·입에 물체 삽입, 화상 물집 터뜨리기, 의식 저하 환자 음식/물 섭취)을 명확히 경고한다.",
            "검색된 공식 문서에 근거가 없는 민간요법이나 추측성 처치는 절대 생성하지 않는다.",
        ],
        "max_rewrite_loops": cfg.retrieval.max_rewrite_loops,
        "min_relevance_score": min_score,
        "active_model_mode": "fine_tuned" if cfg.llm.use_fine_tuned else "base",
        "mcp_fallback_enabled": cfg.mcp.enabled,
    }
    return json.dumps(policy, ensure_ascii=False, indent=2)


def get_red_flags_resource_json() -> str:
    """정형 119 레드플래그 기준 및 응급처치 프로토콜 요약을 JSON 문자열로 반환합니다."""
    from src.services.protocol_lookup import load_emergency_protocols

    data = load_emergency_protocols()
    payload: dict[str, Any] = {
        "resource": "protocols://red-flags",
        "domain": data.get("domain", "emergency_first_aid"),
        "updated_at": data.get("updated_at", ""),
        "disclaimer": data.get("disclaimer", ""),
        "red_flag_count": len(data.get("red_flag_rules") or []),
        "protocol_count": len(data.get("protocols") or []),
        "red_flag_rules": data.get("red_flag_rules") or [],
        "protocols": data.get("protocols") or [],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)
