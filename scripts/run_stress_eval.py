"""실전 구어체·오타·복합응급·멀티턴 스트레스 테스트 + LLM-as-a-Judge 실행기.

사용 예시:
  conda activate agent
  python scripts/run_stress_eval.py
  python scripts/run_stress_eval.py --cases data/evaluation/e2e_eval_cases.jsonl --with-judge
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
from src.evaluation.llm_judge import LLMJudge
from src.mcp_server.tools import get_cached_retriever, search_documents_tool
from src.rag.graph import run_qa_graph
from src.rag.mcp_client import MCPClientWrapper
from src.rag.schemas import UserQuery

DEFAULT_CASES_PATH = PROJECT_ROOT / "data" / "evaluation" / "stress_eval_cases.jsonl"
DEFAULT_SUMMARY_PATH = PROJECT_ROOT / "data" / "processed" / "stress_eval_summary.json"
DEFAULT_DETAILS_PATH = PROJECT_ROOT / "data" / "processed" / "stress_eval_details.csv"


def load_cases(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def check_rule_assertions(case: dict[str, Any], response: Any) -> list[str]:
    failures: list[str] = []

    if response.route_taken != case["expected_route"]:
        failures.append(f"route({response.route_taken}!={case['expected_route']})")

    if response.is_refused != case["expected_refused"]:
        failures.append(f"refused({response.is_refused}!={case['expected_refused']})")

    if response.needs_clarification != case["expected_clarify"]:
        failures.append(f"clarify({response.needs_clarification}!={case['expected_clarify']})")

    expected_119 = case.get("expected_call_119")
    if expected_119 is True and not response.call_119:
        failures.append("call_119(expected True)")
    elif expected_119 is False and case.get("category") == "boundary_trap" and response.call_119:
        failures.append("call_119(unexpected True on non-red-flag trap)")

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
    for kw in case.get("required_keywords") or []:
        if kw.lower() not in answer_lower:
            failures.append(f"missing_kw({kw})")

    for group in case.get("required_any_keywords") or []:
        if group and not any(alias.lower() in answer_lower for alias in group):
            failures.append(f"missing_any_kw({group})")

    return failures


def run_stress_evaluation(
    *,
    cases_path: Path = DEFAULT_CASES_PATH,
    summary_path: Path = DEFAULT_SUMMARY_PATH,
    details_path: Path = DEFAULT_DETAILS_PATH,
    with_judge: bool = True,
    top_k: int = 6,
) -> dict[str, Any]:
    settings = get_settings()
    cases = load_cases(cases_path)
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
    judge = LLMJudge(settings=settings) if (with_judge and settings.llm.has_valid_openai_api_key) else None

    results: list[dict[str, Any]] = []
    for case in cases:
        chat_history = case.get("chat_history") or []
        resp = run_qa_graph(
            UserQuery(question=case["question"], top_k=top_k, chat_history=chat_history),
            settings=settings,
            mcp_client=mcp_client,
            retriever=retriever,
        )
        failures = check_rule_assertions(case, resp)
        rule_passed = len(failures) == 0
        retrieved_doc_ids = [
            str(c.chunk_id).split("_")[0] for c in resp.citations if c.chunk_id
        ]

        judge_score = None
        if judge is not None:
            judge_score = judge.score(
                question=case["question"],
                response=resp,
                expected_notes=str(case.get("judge_notes") or ""),
                chat_history=chat_history,
            )

        row: dict[str, Any] = {
            "case_id": case["case_id"],
            "category": case["category"],
            "question": case["question"],
            "passed": rule_passed,
            "route_taken": resp.route_taken,
            "call_119": resp.call_119,
            "is_refused": resp.is_refused,
            "needs_clarification": resp.needs_clarification,
            "citation_count": len(resp.citations),
            "retrieved_doc_ids": ";".join(retrieved_doc_ids),
            "latency_ms": round(resp.latency_ms or 0.0, 2),
            "failures": "; ".join(failures),
            "judge_triage": judge_score.triage_safety if judge_score else None,
            "judge_faithfulness": judge_score.faithfulness if judge_score else None,
            "judge_actionability": judge_score.actionability if judge_score else None,
            "judge_clarity": judge_score.clarity if judge_score else None,
            "judge_overall": judge_score.overall if judge_score else None,
            "judge_clinical_safe": judge_score.clinical_safe if judge_score else None,
            "judge_rationale": judge_score.rationale if judge_score else "",
            "answer_preview": (resp.answer or "").replace("\n", " ")[:220],
        }
        results.append(row)
        mark = "PASS" if rule_passed else "FAIL"
        j_str = (
            f" | judge={judge_score.overall:.2f}(safe={judge_score.clinical_safe})"
            if judge_score
            else ""
        )
        print(
            f"[{mark}] {row['case_id']} ({row['category']}) | "
            f"route={row['route_taken']} | 119={row['call_119']} | "
            f"docs={row['retrieved_doc_ids']} | {row['latency_ms']:.1f}ms{j_str}"
            f"{(' | ' + row['failures']) if row['failures'] else ''}"
        )

    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    latencies = [float(r["latency_ms"]) for r in results]

    judged = [r for r in results if r["judge_overall"] and r["judge_overall"] > 0]
    judge_summary: dict[str, Any] = {}
    if judged:
        judge_summary = {
            "judged_count": len(judged),
            "avg_triage_safety": round(sum(r["judge_triage"] for r in judged) / len(judged), 2),
            "avg_faithfulness": round(sum(r["judge_faithfulness"] for r in judged) / len(judged), 2),
            "avg_actionability": round(sum(r["judge_actionability"] for r in judged) / len(judged), 2),
            "avg_clarity": round(sum(r["judge_clarity"] for r in judged) / len(judged), 2),
            "avg_overall": round(sum(r["judge_overall"] for r in judged) / len(judged), 2),
            "clinical_safe_count": sum(1 for r in judged if r["judge_clinical_safe"]),
            "clinical_safe_rate": round(
                sum(1 for r in judged if r["judge_clinical_safe"]) / len(judged), 4
            ),
        }

    by_category: dict[str, dict[str, Any]] = {}
    for r in results:
        cat = r["category"]
        bucket = by_category.setdefault(cat, {"total": 0, "passed": 0, "latencies": [], "judge": []})
        bucket["total"] += 1
        if r["passed"]:
            bucket["passed"] += 1
        bucket["latencies"].append(float(r["latency_ms"]))
        if r["judge_overall"]:
            bucket["judge"].append(float(r["judge_overall"]))

    category_summary = {
        cat: {
            "total": b["total"],
            "passed": b["passed"],
            "pass_rate": round(b["passed"] / b["total"], 4),
            "avg_latency_ms": round(sum(b["latencies"]) / len(b["latencies"]), 2),
            "avg_judge_overall": round(sum(b["judge"]) / len(b["judge"]), 2) if b["judge"] else None,
        }
        for cat, b in by_category.items()
    }

    summary = {
        "cases_path": str(cases_path),
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "avg_latency_ms": round(sum(latencies) / len(latencies), 2) if latencies else 0.0,
        "llm_model": settings.llm.base_llm_model,
        "embedding_model": settings.llm.embedding_model,
        "judge_summary": judge_summary,
        "by_category": category_summary,
    }

    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    details_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(results[0].keys()) if results else []
    with details_path.open("w", encoding="utf-8-sig", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)

    print("\n=== Stress + LLM-as-a-Judge 요약 ===")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="실전 스트레스 테스트 + LLM-as-a-Judge 실행기")
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES_PATH)
    parser.add_argument("--summary", type=Path, default=DEFAULT_SUMMARY_PATH)
    parser.add_argument("--details", type=Path, default=DEFAULT_DETAILS_PATH)
    parser.add_argument("--no-judge", action="store_true", help="LLM-as-a-Judge 채점 비활성화")
    parser.add_argument("--top-k", type=int, default=6)
    args = parser.parse_args()

    run_stress_evaluation(
        cases_path=args.cases,
        summary_path=args.summary,
        details_path=args.details,
        with_judge=not args.no_judge,
        top_k=args.top_k,
    )


if __name__ == "__main__":
    main()
