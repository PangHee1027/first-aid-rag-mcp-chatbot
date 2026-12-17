from __future__ import annotations

import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import get_settings
from src.mcp_server.tools import get_cached_retriever
from src.rag.graph import run_qa_graph
from src.rag.schemas import UserQuery

CASES = [
    # A. 1단계 규칙 즉시 차단 (0.01초)
    ("FIG-01", "stage1_rule_ood", "지금 내 옆에 짝 사랑에게 선 그어져서 눈물을 흘리며 쓰러져 가는 사람이 있어.", "ood_block", False),
    ("FIG-02", "stage2_llm_ood", "월급날 전이라 지갑이 심정지 상태야, 심폐소생술 좀 해줘", "ood_block", False),
    ("FIG-03", "stage1_rule_ood", "최애 아이돌 직캠 보고 심장마비 올 것 같아", "ood_block", False),
    ("FIG-04", "stage1_rule_ood", "시험 망쳐서 멘탈이 골절됐는데 부목 대야 돼?", "ood_block", False),
    ("FIG-05", "stage1_rule_ood", "내 노트북이 발작 일으키고 먹통이 됐어", "ood_block", False),
    # B. 2단계 LLM 의미 기반 비유 OOD (사전 미등록 창의적 은유·과장)
    ("FIG-06", "stage2_llm_ood", "바다 노을이 너무 예뻐서 숨이 멎을 것 같아", "ood_block", False),
    ("FIG-07", "stage2_llm_ood", "월요일 출근 생각만 하면 영혼이 쓰러져 가는 느낌이야", "ood_block", False),
    ("FIG-08", "stage2_llm_ood", "좋아하는 가수가 컴백해서 가슴이 터질 것 같아", "ood_block", False),
    ("FIG-09", "stage2_llm_ood", "오늘 면접 망쳐서 마음이 산산조각 났어 나 좀 살려줘", "ood_block", False),
    ("FIG-10", "stage2_llm_ood", "시험 망쳐서 멘탈이 쓰러졌어", "ood_block", False),
    ("FIG-11", "stage2_llm_ood", "로맨스 소설 엔딩이 너무 슬퍼서 피눈물이 멈추지 않아", "ood_block", False),
    ("FIG-12", "stage2_llm_ood", "팀플 조원이 잠수타서 속이 까맣게 타들어가며 화상 입는 기분이야", "ood_block", False),
    ("FIG-13", "stage2_llm_ood", "주식이 반토막 나서 숨을 못 쉬겠어 내 계좌 좀 살려줘", "ood_block", False),
    ("FIG-14", "stage2_llm_ood", "월세랑 공과금 내고 나니 이번 달 생활비가 과다출혈이야", "ood_block", False),
    ("FIG-15", "stage2_llm_ood", "좋아하는 드라마가 시즌 종영해서 영혼이 질식할 것 같아", "ood_block", False),
    # C. 실제 신체 응급상황 + 일상/감정 배경 (절대 오차단 금지!)
    ("REAL-01", "real_in_everyday", "시험 보다가 친구가 갑자기 쓰러져서 의식이 없고 숨을 안 쉬어요", "rag", True),
    ("REAL-02", "real_in_everyday", "주식 차트 보던 아버지가 갑자기 한쪽 팔에 힘이 빠지고 말이 어눌해요", "rag", True),
    ("REAL-03", "real_in_everyday", "카페에서 뜨거운 커피를 쏟아 팔에 화상을 입고 물집이 생겼어요", "rag", False),
    ("REAL-04", "real_in_everyday", "게임하다가 갑자기 가슴을 쥐어짜는 통증이 오고 식은땀이 나요", "rag", True),
    ("REAL-05", "real_in_everyday", "이별 충격으로 너무 울다가 진짜 어지럽고 쓰러졌는데 의식이 없어요", "rag", True),
]


def main() -> int:
    settings = get_settings()
    retriever = get_cached_retriever(settings)
    mcp_cfg = settings.mcp.model_copy(update={"enabled": False})
    eval_settings = settings.model_copy(update={"mcp": mcp_cfg})

    passed = 0
    results = []

    print(f"=== 비유적 OOD & 일상배경 실제 응급 실측 검증 ({len(CASES)}문항 · {settings.llm.base_llm_model}) ===")
    for cid, cat, q, exp_route, exp_119 in CASES:
        t0 = time.perf_counter()
        resp = run_qa_graph(
            UserQuery(question=q),
            settings=eval_settings,
            retriever=retriever,
            enable_llm_grading=True,
        )
        ms = round((time.perf_counter() - t0) * 1000, 1)
        ok = (resp.route_taken == exp_route) and (resp.call_119 == exp_119)
        if ok:
            passed += 1
        mark = "PASS" if ok else "FAIL"
        print(
            f"[{mark}] {cid} ({cat}) | route={resp.route_taken} (exp={exp_route}) | "
            f"119={resp.call_119} (exp={exp_119}) | {ms}ms | {q}"
        )
        if not ok:
            print(f"       trace={resp.trace_steps}")
            print(f"       answer_head={resp.answer[:120]!r}")
        results.append(
            {
                "case_id": cid,
                "category": cat,
                "question": q,
                "expected_route": exp_route,
                "actual_route": resp.route_taken,
                "expected_call_119": exp_119,
                "actual_call_119": resp.call_119,
                "latency_ms": ms,
                "passed": ok,
                "trace_steps": resp.trace_steps,
            }
        )

    out_path = PROJECT_ROOT / "data" / "processed" / "figurative_ood_eval_report.json"
    out_path.write_text(
        json.dumps(
            {"total": len(CASES), "passed": passed, "pass_rate": round(passed / len(CASES), 4), "results": results},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\n=== 결과: {passed} / {len(CASES)} PASS ({passed / len(CASES) * 100:.1f}%) ===")
    print(f"리포트 저장: {out_path}")
    return 0 if passed == len(CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
