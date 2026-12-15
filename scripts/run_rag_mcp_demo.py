"""응급처치 RAG + MCP 로컬 동작 확인용 CLI 스크립트.

사용 예시 (Conda 가상환경 활성화 후):
  # 1) MCP 서버(stdio)로 상태/카탈로그/검색 테스트
  python scripts/run_rag_mcp_demo.py --mode mcp-check

  # 2) RAG + MCP 전체 질의응답 (로컬 캐시 빠른 모드)
  python scripts/run_rag_mcp_demo.py --query "화상 물집이 생겼을 때 어떻게 해야 하나요?"

  # 3) 실제 stdio MCP 서버 프로세스를 띄워 RAG 질의응답 테스트
  python scripts/run_rag_mcp_demo.py --query "성인 심폐소생술 방법 알려줘" --stdio-mcp
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import get_settings
from src.mcp_server.tools import get_cached_retriever, search_documents_tool
from src.rag.graph import run_qa_graph
from src.rag.mcp_client import MCPClientWrapper
from src.rag.schemas import UserQuery


def run_mcp_check() -> None:
    settings = get_settings()
    client = MCPClientWrapper(config=settings.mcp)

    print("=== 1. MCP Resource: status://mcp-server ===")
    status_res = client.read_resource("status://mcp-server")
    print(f"success={status_res.success}, source={status_res.source}, message={status_res.message}")
    print(json.dumps(status_res.data, ensure_ascii=False, indent=2))

    print("\n=== 2. MCP Resource: catalog://documents ===")
    cat_res = client.read_resource("catalog://documents")
    if cat_res.success and isinstance(cat_res.data, dict):
        print(
            f"total_documents={cat_res.data.get('total_documents')}, "
            f"total_indexed_chunks={cat_res.data.get('total_indexed_chunks')}"
        )
    else:
        print(cat_res)

    print("\n=== 3. MCP Tool: get_document_metadata('EXT-03') ===")
    meta_res = client.call_tool("get_document_metadata", {"doc_identifier": "EXT-03"})
    print(json.dumps(meta_res.data, ensure_ascii=False, indent=2))


def run_query_demo(query: str, *, use_stdio_mcp: bool, top_k: int) -> None:
    settings = get_settings()
    user_query = UserQuery(question=query, model_mode="base", top_k=top_k)

    if use_stdio_mcp:
        response = run_qa_graph(user_query, settings=settings)
    else:
        retriever = get_cached_retriever(settings)
        mcp_client = MCPClientWrapper(
            config=settings.mcp,
            tool_invoker=lambda tool, args: search_documents_tool(
                query=str(args.get("query") or ""),
                top_k=args.get("top_k"),
                settings=settings,
                retriever=retriever,
            ),
        )
        response = run_qa_graph(
            user_query,
            settings=settings,
            mcp_client=mcp_client,
            retriever=retriever,
        )

    print("=" * 70)
    print(f"질문: {response.question}")
    print(
        f"모델: {response.model_name} | 거절: {response.is_refused} | "
        f"MCP: {response.used_mcp} | 폴백: {response.fallback_used} | "
        f"소요: {response.latency_ms}ms"
    )
    print("=" * 70)
    print(response.answer)

    if response.warnings:
        print("\n[경고/안내]")
        for warn in response.warnings:
            print(f"- {warn}")

    print(f"\n[근거 출처 ({len(response.citations)}건)]")
    for idx, cite in enumerate(response.citations, start=1):
        print(
            f"  [{idx}] {cite.doc_name} ({cite.source_type}, {cite.page}, "
            f"score={cite.score}, id={cite.chunk_id})"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="응급처치 RAG + MCP 로컬 테스트")
    parser.add_argument(
        "--mode",
        choices=["qa", "mcp-check"],
        default="qa",
        help="실행 모드: qa(질의응답) 또는 mcp-check(MCP stdio 연결 점검)",
    )
    parser.add_argument("--query", default="화상을 입었을 때 가장 먼저 해야 할 응급처치는 무엇인가요?")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument(
        "--stdio-mcp",
        action="store_true",
        help="별도 stdio MCP 서버 프로세스를 띄워 검색 호출",
    )
    args = parser.parse_args()

    if args.mode == "mcp-check":
        run_mcp_check()
    else:
        run_query_demo(args.query, use_stdio_mcp=args.stdio_mcp, top_k=args.top_k)


if __name__ == "__main__":
    main()
