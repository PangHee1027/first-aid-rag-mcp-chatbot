"""응급처치 RAG + MCP 통합 E2E 평가 스위트 실행기.

사용 예시:
  conda activate agent
  python scripts/run_e2e_eval.py
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import sys
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import get_settings
from src.mcp_server.tools import get_cached_retriever, search_documents_tool
from src.rag.graph import run_qa_graph
from src.rag.mcp_client import MCPClientWrapper
from src.rag.schemas import UserQuery

DEFAULT_CASES_PATH = PROJECT_ROOT / "data" / "evaluation" / "e2e_eval_cases.jsonl"
DEFAULT_SUMMARY_PATH = PROJECT_ROOT / "data" / "processed" / "e2e_eval_summary.json"
DEFAULT_DETAILS_PATH = PROJECT_ROOT / "data" / "processed" / "e2e_eval_details.csv"


def load_eval_cases(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def evaluate_case(case: dict[str, Any], response: Any) -> dict[str, Any]:
    failures: list[str] = []

    if response.route_taken != case["expected_route"]:
        failures.append(f"route({response.route_taken}!={case['expected_route']})")

    if response.is_refused != case["expected_refused"]:
        failures.append(f"refused({response.is_refused}!={case['expected_refused']})")

    if response.needs_clarification != case["expected_clarify"]:
        failures.append(f"clarify({response.needs_clarification}!={case['expected_clarify']})")

    if case["expected_call_119"] and not response.call_119:
        failures.append("call_119(expected True)")

    expected_doc_id = case.get("expected_doc_id")
    retrieved_doc_ids = [
        str(c.chunk_id).split("_")[0] for c in response.citations if c.chunk_id
    ]
    if expected_doc_id:
        allowed_docs = (
            {str(d) for d in expected_doc_id}
            if isinstance(expected_doc_id, list)
            else {str(expected_doc_id)}
        )
        if not (allowed_docs & set(retrieved_doc_ids)):
            failures.append(f"doc_id({sorted(allowed_docs)} not in {retrieved_doc_ids})")

    answer_lower = (response.answer or "").lower()
    missing_kw = [
        kw for kw in (case.get("required_keywords") or []) if kw.lower() not in answer_lower
    ]
    if missing_kw:
        failures.append(f"missing_kw({missing_kw})")
    for group in case.get("required_any_keywords") or []:
        if group and not any(alias.lower() in answer_lower for alias in group):
            failures.append(f"missing_any_kw({group})")

    return {
        "case_id": case["case_id"],
        "category": case["category"],
        "question": case["question"],
        "passed": len(failures) == 0,
        "route_taken": response.route_taken,
        "call_119": response.call_119,
        "is_refused": response.is_refused,
        "needs_clarification": response.needs_clarification,
        "citation_count": len(response.citations),
        "retrieved_doc_ids": ";".join(retrieved_doc_ids),
        "latency_ms": response.latency_ms or 0.0,
        "failures": "; ".join(failures),
    }


def run_e2e_evaluation(
    cases_path: Path = DEFAULT_CASES_PATH,
    summary_path: Path = DEFAULT_SUMMARY_PATH,
    details_path: Path = DEFAULT_DETAILS_PATH,
    top_k: int = 5,
) -> dict[str, Any]:
    settings = get_settings()
    cases = load_eval_cases(cases_path)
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

    results: list[dict[str, Any]] = []
    for case in cases:
        resp = run_qa_graph(
            UserQuery(question=case["question"], top_k=top_k),
            settings=settings,
            mcp_client=mcp_client,
            retriever=retriever,
        )
        row = evaluate_case(case, resp)
        results.append(row)
        mark = "PASS" if row["passed"] else "FAIL"
        print(
            f"[{mark}] {row['case_id']} ({row['category']}) | "
            f"route={row['route_taken']} | 119={row['call_119']} | "
            f"{row['latency_ms']:.1f}ms | {row['failures']}"
        )

    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    latencies = [float(r["latency_ms"]) for r in results]

    by_category: dict[str, dict[str, Any]] = {}
    for r in results:
        cat = r["category"]
        bucket = by_category.setdefault(cat, {"total": 0, "passed": 0, "latencies": []})
        bucket["total"] += 1
        if r["passed"]:
            bucket["passed"] += 1
        bucket["latencies"].append(float(r["latency_ms"]))

    category_summary = {
        cat: {
            "total": b["total"],
            "passed": b["passed"],
            "pass_rate": round(b["passed"] / b["total"], 4),
            "avg_latency_ms": round(sum(b["latencies"]) / len(b["latencies"]), 2),
        }
        for cat, b in by_category.items()
    }

    summary = {
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "avg_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
        "openai_key_configured": settings.llm.has_valid_openai_api_key,
        "llm_model": settings.llm.base_llm_model,
        "llm_reasoning_effort": settings.llm.llm_reasoning_effort,
        "retrieval_mode": "hybrid_dense_bm25_rrf",
        "embedding_model": settings.llm.embedding_model,
        "by_category": category_summary,
    }

    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    with details_path.open("w", encoding="utf-8-sig", newline="") as fp:
        fieldnames = list(results[0].keys()) if results else []
        writer = csv.DictWriter(fp, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)

    print("\n=== E2E 평가 요약 ===")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="응급처치 RAG + MCP 통합 E2E 평가")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES_PATH)
    parser.add_argument("--summary-out", type=Path, default=DEFAULT_SUMMARY_PATH)
    parser.add_argument("--details-out", type=Path, default=DEFAULT_DETAILS_PATH)
    parser.add_argument("--top-k", type=int, default=5)
    args = parser.parse_args()

    run_e2e_evaluation(
        cases_path=args.cases,
        summary_path=args.summary_out,
        details_path=args.details_out,
        top_k=args.top_k,
    )


if __name__ == "__main__":
    main()
