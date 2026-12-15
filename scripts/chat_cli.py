"""응급처치 RAG + MCP 대화형 CLI.

사용 예시:
  conda activate agent
  python scripts/chat_cli.py
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import get_settings
from src.mcp_server.tools import (
    get_cached_retriever,
    get_emergency_protocol_tool,
    search_documents_tool,
)
from src.rag.graph import run_qa_graph
from src.rag.mcp_client import MCPClientWrapper
from src.rag.schemas import UserQuery
from src.services.session_store import SessionStore


def _print_help() -> None:
    print(
        "\n[명령어 안내]\n"
        "  /help                  도움말 출력\n"
        "  /status                현재 설정 및 환자 컨텍스트 확인\n"
        "  /age <연령대>          환자 연령대 설정 (예: /age 영아(1세 미만), /age 성인)\n"
        "  /protocol <상황>       정형 프로토콜 직접 조회 (예: /protocol cpr, /protocol choking)\n"
        "  /mcp <fast|stdio>      MCP 실행 방식 전환\n"
        "  /clear                 대화 이력 및 컨텍스트 초기화\n"
        "  /exit                  종료\n"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="응급처치 RAG + MCP 대화형 CLI")
    parser.add_argument("--session-id", default="cli_session")
    parser.add_argument("--stdio-mcp", action="store_true", help="별도 stdio MCP 서버 프로세스 사용")
    args = parser.parse_args()

    settings = get_settings()
    store = SessionStore()
    session_id = args.session_id
    use_stdio = args.stdio_mcp
    retriever_cache: dict[str, Any] = {"instance": None}

    print("=" * 70)
    print("🚑 응급처치 공식 문서 기반 RAG + MCP 대화형 CLI")
    print("※ 실제 위급 상황(무호흡·의식소실·대량출혈 등)에서는 즉시 119에 신고하세요.")
    print("도움말: /help | 종료: /exit")
    print("=" * 70)

    while True:
        try:
            raw = input("\n질문> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n종료합니다.")
            break

        if not raw:
            continue

        if raw in {"/exit", "/quit"}:
            print("종료합니다.")
            break
        if raw == "/help":
            _print_help()
            continue
        if raw == "/status":
            rec = store.get_or_create(session_id)
            print(
                f"세션={session_id} | 모델={settings.llm.base_llm_model} | "
                f"OpenAI키={'설정됨' if settings.llm.has_valid_openai_api_key else '미설정(요약폴백)'} | "
                f"MCP={'stdio' if use_stdio else 'inprocess_fast'} | "
                f"환자컨텍스트={rec.patient_context}"
            )
            continue
        if raw.startswith("/age "):
            age_val = raw[5:].strip()
            store.update_patient_context(session_id, {"age_group": age_val})
            print(f"환자 연령대 컨텍스트 설정 완료: {age_val}")
            continue
        if raw.startswith("/protocol "):
            target = raw[10:].strip()
            res = get_emergency_protocol_tool(target)
            if not res.get("found"):
                print(f"일치하는 프로토콜을 찾지 못했습니다: {target}")
            else:
                proto = res["protocols"][0]
                print(f"\n[{proto['protocol_id']}] {proto['title']} (출처: {proto['source_doc_id']})")
                for idx, step in enumerate(proto.get("steps") or [], start=1):
                    print(f"  {idx}. {step}")
                print("금기/주의:", " / ".join(proto.get("contraindications") or []))
            continue
        if raw.startswith("/mcp "):
            mode = raw[5:].strip().lower()
            if mode in {"fast", "stdio"}:
                use_stdio = mode == "stdio"
                print(f"MCP 실행 모드가 '{mode}'로 변경되었습니다.")
            else:
                print("사용법: /mcp fast 또는 /mcp stdio")
            continue
        if raw == "/clear":
            store.delete(session_id)
            print("세션 이력 및 환자 컨텍스트를 초기화했습니다.")
            continue

        rec = store.get_or_create(session_id)
        query = UserQuery(
            question=raw,
            session_id=session_id,
            patient_context=dict(rec.patient_context),
            chat_history=store.get_chat_history(session_id),
        )

        mcp_client = None
        if not use_stdio:
            if retriever_cache["instance"] is None:
                print("임베딩 모델 및 ChromaDB 로딩 중(최초 1회)...")
                retriever_cache["instance"] = get_cached_retriever(settings)
            active_ret = retriever_cache["instance"]
            mcp_client = MCPClientWrapper(
                config=settings.mcp,
                tool_invoker=lambda tool, a: search_documents_tool(
                    query=str(a.get("query") or ""),
                    top_k=a.get("top_k"),
                    settings=settings,
                    retriever=active_ret,
                ),
            )

        resp = run_qa_graph(
            query,
            settings=settings,
            mcp_client=mcp_client,
            retriever=retriever_cache["instance"],
        )
        store.append_interaction(
            session_id,
            question=raw,
            answer=resp.answer,
            route_taken=resp.route_taken,
            emergency_level=resp.emergency_level,
            call_119=resp.call_119,
            latency_ms=resp.latency_ms,
        )

        badge = "🔴 즉시 119" if resp.call_119 else ("🟡 신속 처치" if resp.emergency_level == "urgent" else "🟢 일반 안내")
        print(f"\n[{badge} | 경로={resp.route_taken} | 소요={resp.latency_ms}ms]")
        print(resp.answer)
        if resp.citations:
            print("\n[참고 출처]")
            for idx, c in enumerate(resp.citations, start=1):
                print(f"  [{idx}] {c.doc_name} ({c.page or '-'}, 유사도={c.score})")


if __name__ == "__main__":
    main()
