from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.api.main import create_app
from src.mcp_server.tools import find_emergency_rooms_tool, find_nearby_aed_tool
from src.services.session_store import SessionStore


def test_find_emergency_rooms_tool_directory_fallback(monkeypatch) -> None:
    monkeypatch.delenv("DATA_GO_KR_API_KEY", raising=False)
    res = find_emergency_rooms_tool("서울", sigungu="강남구", limit=3)
    assert res["status"] == "ok"
    assert res["mode"] == "directory_fallback"
    assert res["sido"] == "서울특별시"
    assert res["count"] >= 1
    assert any("삼성서울병원" in f["name"] for f in res["facilities"])


def test_find_nearby_aed_tool_directory_fallback(monkeypatch) -> None:
    monkeypatch.delenv("DATA_GO_KR_API_KEY", raising=False)
    res = find_nearby_aed_tool("부산", limit=5)
    assert res["status"] == "ok"
    assert res["mode"] == "directory_fallback"
    assert res["sido"] == "부산광역시"
    assert len(res["common_aed_locations"]) >= 3


def test_session_store_sqlite_persists_across_restarts(tmp_path: Path) -> None:
    db_file = tmp_path / "test_sessions.sqlite3"
    store1 = SessionStore(db_path=db_file)
    assert store1.persistence_mode == "sqlite"

    store1.update_patient_context("sess-persist", {"age_group": "영아(1세 미만)", "allergies": "땅콩"})
    store1.append_interaction(
        "sess-persist",
        question="목에 뭐가 걸렸어요",
        answer="연령과 기침 가능 여부를 알려주세요.",
        route_taken="clarify",
        emergency_level="critical_119",
        call_119=True,
        latency_ms=10.5,
    )

    # 서버 재시작 시뮬레이션: 새 SessionStore 인스턴스가 동일 SQLite 파일에서 복원
    store2 = SessionStore(db_path=db_file)
    restored = store2.get("sess-persist")
    assert restored is not None
    assert restored.patient_context["age_group"] == "영아(1세 미만)"
    assert restored.patient_context["allergies"] == "땅콩"
    history = store2.get_chat_history("sess-persist")
    assert len(history) == 2
    assert history[1]["route_taken"] == "clarify"

    # 삭제 시 SQLite에서도 제거되어야 함
    assert store2.delete("sess-persist") is True
    store3 = SessionStore(db_path=db_file)
    assert store3.get("sess-persist") is None


def test_fastapi_facilities_endpoints_and_request_id_header(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.delenv("DATA_GO_KR_API_KEY", raising=False)
    app = create_app()
    client = TestClient(app)

    er_resp = client.get("/api/v1/facilities/er", params={"sido": "경기", "sigungu": "수원시"})
    assert er_resp.status_code == 200
    assert er_resp.headers.get("X-Request-ID", "").startswith("req-")
    er_json = er_resp.json()
    assert er_json["sido"] == "경기도"
    assert any("아주대학교병원" in f["name"] for f in er_json["facilities"])

    aed_resp = client.get("/api/v1/facilities/aed", params={"sido": "서울"})
    assert aed_resp.status_code == 200
    assert aed_resp.headers.get("X-Request-ID", "").startswith("req-")
    assert aed_resp.json()["mode"] == "directory_fallback"

    metrics_resp = client.get("/api/v1/metrics")
    assert metrics_resp.status_code == 200
    assert metrics_resp.json()["persistence_mode"] == "memory"
