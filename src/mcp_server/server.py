from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

# 스크립트로 직접 실행(`python src/mcp_server/server.py`) 시 프로젝트 루트를 sys.path에 추가
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    # mcp 2.x
    from mcp.server.mcpserver import MCPServer as _MCPServerClass
except ImportError:
    # mcp 1.x 하위 호환
    from mcp.server.fastmcp import FastMCP as _MCPServerClass

from config.settings import get_settings
from src.mcp_server.resources import (
    get_catalog_resource_json,
    get_red_flags_resource_json,
    get_response_policy_json,
    read_source_catalog,
)
from src.mcp_server.tools import (
    check_red_flags_tool,
    find_emergency_rooms_tool,
    find_nearby_aed_tool,
    get_document_metadata_tool,
    get_emergency_protocol_tool,
    search_documents_tool,
)
from src.utils.logger import get_logger

logger = get_logger(__name__)
settings = get_settings()

mcp = _MCPServerClass(name="first-aid-rag-mcp-server")


@mcp.tool()
def search_documents(
    query: str,
    top_k: int | None = None,
    source_type: str | None = None,
    doc_id: str | None = None,
    doc_name: str | None = None,
    situation: str | None = None,
) -> dict[str, Any]:
    """응급처치 공식 문서(ChromaDB)에서 관련 청크를 검색해 반환합니다."""
    return search_documents_tool(
        query=query,
        top_k=top_k,
        source_type=source_type,
        doc_id=doc_id,
        doc_name=doc_name,
        situation=situation,
        settings=settings,
    )


@mcp.tool()
def get_document_metadata(doc_identifier: str) -> dict[str, Any]:
    """문서 ID(`EXT-01` 등) 또는 문서명으로 원천 카탈로그 메타데이터와 청크 수를 조회합니다."""
    return get_document_metadata_tool(doc_identifier)


@mcp.tool()
def check_red_flags(query: str) -> dict[str, Any]:
    """질문에서 즉시 119 신고가 필요한 레드플래그·응급도·모호 조건 여부를 판정합니다."""
    return check_red_flags_tool(query)


@mcp.tool()
def get_emergency_protocol(query_or_situation: str) -> dict[str, Any]:
    """상황 코드(`cpr`, `choking`, `burns` 등) 또는 질의로 정형 응급처치 프로토콜·금기사항을 조회합니다."""
    return get_emergency_protocol_tool(query_or_situation)


@mcp.tool()
def find_emergency_rooms(
    sido: str | None = None,
    sigungu: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    limit: int = 5,
) -> dict[str, Any]:
    """GPS 좌표(lat/lon 최단 거리순) 또는 시·도/시·군·구 기준으로 응급의료기관 및 실시간 가용 병상을 조회합니다."""
    return find_emergency_rooms_tool(sido=sido, sigungu=sigungu, lat=lat, lon=lon, limit=limit)


@mcp.tool()
def find_nearby_aed(
    sido: str | None = None,
    sigungu: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    limit: int = 5,
) -> dict[str, Any]:
    """GPS 좌표(lat/lon 최단 거리순) 또는 시·도/시·군·구 기준으로 자동심장충격기(AED) 위치를 조회합니다."""
    return find_nearby_aed_tool(sido=sido, sigungu=sigungu, lat=lat, lon=lon, limit=limit)


@mcp.resource("status://mcp-server")
def get_server_status() -> str:
    """MCP 서버 상태, 벡터DB 경로, 컬렉션 및 카탈로그 요약을 JSON 문자열로 반환합니다."""
    catalog_entries = read_source_catalog()
    vector_db_exists = settings.retrieval.vector_db_path.exists()
    payload = {
        "service": "first-aid-rag-mcp-server",
        "env": settings.runtime.app_env,
        "vector_db_type": settings.retrieval.vector_db_type,
        "vector_db_path": str(settings.retrieval.vector_db_path),
        "vector_db_ready": vector_db_exists,
        "collection_name": settings.retrieval.collection_name,
        "embedding_model": settings.llm.embedding_model,
        "default_top_k": settings.retrieval.retrieval_top_k,
        "catalog_documents": len(catalog_entries),
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


@mcp.resource("catalog://documents")
def get_document_catalog() -> str:
    """등록된 응급처치 원천 문서 카탈로그와 청크 통계를 반환합니다."""
    return get_catalog_resource_json()


@mcp.resource("policy://grounded-qa")
def get_qa_policy() -> str:
    """응급처치 근거 기반 답변 및 거절·안전 정책을 반환합니다."""
    return get_response_policy_json(settings=settings)


@mcp.resource("protocols://red-flags")
def get_red_flags_protocols() -> str:
    """119 레드플래그 기준표(11종) 및 정형 응급처치 프로토콜(25종)을 반환합니다."""
    return get_red_flags_resource_json()


def main() -> None:
    logger.info(
        "MCP 서버 시작: transport=%s, vector_db=%s",
        settings.mcp.transport,
        settings.retrieval.vector_db_path,
    )
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
