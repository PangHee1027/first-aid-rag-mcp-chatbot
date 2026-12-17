from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from src.api.main import create_app
from src.services.session_store import SessionStore


class _FakeDebugRetriever:
    def search(self, query: str, **kwargs):
        _ = (query, kwargs)
        return [
            {
                "chunk_id": "EXT-22_0001",
                "doc_name": "아나필락시스",
                "source_type": "external",
                "page": "응급처치",
                "score": 0.71,
                "text": "아나필락시스로 호흡곤란이 발생하면 즉시 119에 신고하고 에피네프린 자가주사기를 사용합니다.",
                "metadata": {
                    "doc_name": "아나필락시스",
                    "source_type": "external",
                    "section": "응급처치",
                    "lexical_overlap": 0.42,
                    "rrf_score": 0.031,
                },
            }
        ]


def _make_admin_client() -> TestClient:
    app = create_app()
    store = SessionStore(db_path=None)
    store.append_interaction(
        "sess_ok",
        question="화상 물집 터뜨려도 되나요?",
        answer="흐르는 찬물로 20분 식히고 물집은 터뜨리지 마세요.",
        route_taken="rag",
        emergency_level="urgent",
        call_119=False,
        latency_ms=1800.0,
        detected_situations=["burns"],
        trace_steps=["triage(level=urgent)", "grade(mode=fast_pass)"],
        citations_count=3,
        is_refused=False,
    )
    store.append_interaction(
        "sess_refuse_119",
        question="점점 숨 쉬기 힘들어하는거 같아",
        answer="명확한 근거를 찾지 못했습니다.",
        route_taken="refuse",
        emergency_level="critical_119",
        call_119=True,
        latency_ms=4800.0,
        red_flags=["급성 호흡곤란·기도 부종·흡입 손상"],
        trace_steps=["triage(level=critical_119)", "refuse(INSUFFICIENT_EVIDENCE)"],
        citations_count=0,
        is_refused=True,
    )
    app.state.session_store = store
    app.state.retriever = _FakeDebugRetriever()
    return TestClient(app)


def test_admin_overview_and_session_filters() -> None:
    client = _make_admin_client()

    ov = client.get("/api/v1/admin/overview")
    assert ov.status_code == 200
    body = ov.json()
    assert body["status"] == "ok"
    assert body["privacy_policy"] == "zero_retention_media"
    assert body["knowledge_summary"]["red_flag_count"] >= 12
    assert body["stats"]["total_sessions"] == 2
    assert body["stats"]["refuse_turns"] == 1
    assert body["stats"]["call_119_turns"] == 1
    assert "estimated_cost" in body
    assert body["estimated_cost"]["total_krw"] > 0
    assert body["estimated_cost"]["unit_rates"]["tts_and_public_api_krw"] == 0.0

    # 전체 / refuse / 119 / slow 필터 검증
    assert client.get("/api/v1/admin/sessions?filter=all").json()["count"] == 2
    refuse_res = client.get("/api/v1/admin/sessions?filter=refuse").json()
    assert refuse_res["count"] == 1
    assert refuse_res["sessions"][0]["session_id"] == "sess_refuse_119"
    assert refuse_res["sessions"][0]["has_refuse"] is True
    assert client.get("/api/v1/admin/sessions?filter=119").json()["count"] == 1
    assert client.get("/api/v1/admin/sessions?filter=slow").json()["count"] == 1

    # 세션 개별 삭제 검증
    del_res = client.delete("/api/v1/admin/sessions/sess_ok")
    assert del_res.status_code == 200
    assert client.get("/api/v1/admin/sessions?filter=all").json()["count"] == 1


def test_admin_debug_inspect_triage_and_retrieval() -> None:
    client = _make_admin_client()

    # 1) 호흡곤란 + 아나필락시스 질의 해부
    res = client.post(
        "/api/v1/admin/debug/inspect",
        json={"query": "땅콩 알레르기인데 점점 숨 쉬기 힘들어요", "top_k": 5},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["triage"]["is_ood"] is False
    assert data["triage"]["call_119"] is True
    rf_ids = [rf["rule_id"] for rf in data["triage"]["red_flags"]]
    assert "RF-12" in rf_ids
    assert "RF-01" not in rf_ids
    assert len(data["chunks"]) == 1
    assert data["chunks"][0]["doc_name"] == "아나필락시스"

    # 2) 비유적 OOD 질의는 검색 없이 즉시 차단 확인
    ood = client.post(
        "/api/v1/admin/debug/inspect",
        json={"query": "최애 아이돌 직캠 보고 심장마비 올 것 같아"},
    )
    assert ood.status_code == 200
    assert ood.json()["triage"]["is_ood"] is True
    assert ood.json()["chunks"] == []


def test_admin_evaluations_knowledge_and_optional_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _make_admin_client()

    evals = client.get("/api/v1/admin/evaluations")
    assert evals.status_code == 200
    assert "e2e" in evals.json()
    assert "figurative_ood" in evals.json()

    kn = client.get("/api/v1/admin/knowledge")
    assert kn.status_code == 200
    assert len(kn.json()["red_flag_rules"]) >= 12
    assert len(kn.json()["protocols"]) >= 25
    assert len(kn.json()["documents"]) >= 25

    # ADMIN_API_KEY 설정 시 X-Admin-Key 헤더 검증
    monkeypatch.setenv("ADMIN_API_KEY", "secret-ops-key")
    assert client.get("/api/v1/admin/overview").status_code == 401
    assert client.get("/api/v1/admin/overview", headers={"X-Admin-Key": "wrong"}).status_code == 401
    ok = client.get("/api/v1/admin/overview", headers={"X-Admin-Key": "secret-ops-key"})
    assert ok.status_code == 200
    assert ok.json()["auth_mode"] == "api_key"
