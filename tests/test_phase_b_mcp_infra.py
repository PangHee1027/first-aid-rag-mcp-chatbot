from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from src.api.main import create_app
from src.mcp_server.tools import (
    find_emergency_rooms_tool,
    find_nearby_aed_tool,
    find_nearby_emergency_resources_tool,
)
import src.services.emergency_facility_lookup as fac_mod
from src.services.session_store import SessionStore


def test_find_emergency_rooms_tool_directory_fallback(monkeypatch) -> None:
    monkeypatch.delenv("DATA_GO_KR_API_KEY", raising=False)
    fac_mod.clear_facility_cache()
    res = find_emergency_rooms_tool("서울", sigungu="강남구", limit=3)
    assert res["status"] == "ok"
    assert res["mode"] == "directory_fallback"
    assert res["query_type"] == "region"
    assert res["sido"] == "서울특별시"
    assert res["count"] >= 1
    assert any("삼성서울병원" in f["name"] for f in res["facilities"])
    assert res["facilities"][0]["tel_uri"].startswith("tel:")
    assert "kakao.com" in res["facilities"][0]["kakao_map_url"]


def test_find_nearby_aed_tool_directory_fallback(monkeypatch) -> None:
    monkeypatch.delenv("DATA_GO_KR_API_KEY", raising=False)
    fac_mod.clear_facility_cache()
    res = find_nearby_aed_tool("부산", limit=5)
    assert res["status"] == "ok"
    assert res["mode"] == "directory_fallback"
    assert res["sido"] == "부산광역시"
    assert len(res["aeds"]) >= 1
    assert "부산역" in res["aeds"][0]["org"]
    assert len(res["common_aed_locations"]) >= 3


def test_gps_haversine_distance_sorting_for_er_and_aed(monkeypatch) -> None:
    monkeypatch.delenv("DATA_GO_KR_API_KEY", raising=False)
    fac_mod.clear_facility_cache()

    # 강남역(37.4979, 127.0276) 기준 조회
    combined = find_nearby_emergency_resources_tool(lat=37.4979, lon=127.0276, limit=3)
    assert combined["status"] == "ok"
    assert combined["query_type"] == "gps"

    ers = combined["emergency_rooms"]["facilities"]
    assert len(ers) == 3
    assert "삼성서울병원" in ers[0]["name"]
    assert ers[0]["distance_km"] <= ers[1]["distance_km"] <= ers[2]["distance_km"]
    assert ers[0]["distance_m"] == int(round(ers[0]["distance_km"] * 1000)) or abs(
        ers[0]["distance_m"] - int(round(ers[0]["distance_km"] * 1000))
    ) <= 10

    aeds = combined["aeds"]["aeds"]
    assert len(aeds) == 3
    assert "강남역" in aeds[0]["org"]
    assert aeds[0]["distance_km"] == 0.0
    assert aeds[0]["distance_km"] <= aeds[1]["distance_km"] <= aeds[2]["distance_km"]


def test_live_openapi_gps_er_cross_joins_realtime_beds_and_aed(monkeypatch) -> None:
    monkeypatch.setenv("DATA_GO_KR_API_KEY", "test-live-portal-key-12345")
    fac_mod.clear_facility_cache()

    er_gps_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <response>
      <header><resultCode>00</resultCode><resultMsg>NORMAL SERVICE.</resultMsg></header>
      <body><items>
        <item>
          <hpid>A1100001</hpid>
          <dutyName>강남세브란스병원</dutyName>
          <dutyAddr>서울특별시 강남구 언주로 211</dutyAddr>
          <dutyTel3>02-2019-3333</dutyTel3>
          <distance>1.42</distance>
          <latitude>37.4928</latitude>
          <longitude>127.0462</longitude>
        </item>
      </items></body>
    </response>"""

    er_beds_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <response>
      <header><resultCode>00</resultCode><resultMsg>NORMAL SERVICE.</resultMsg></header>
      <body><items>
        <item>
          <hpid>A1100001</hpid>
          <dutyName>강남세브란스병원</dutyName>
          <hvec>7</hvec>
          <hvctayn>Y</hvctayn>
          <hvmriayn>Y</hvmriayn>
          <hvidate>20261217112000</hvidate>
        </item>
      </items></body>
    </response>"""

    aed_gps_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <response>
      <header><resultCode>00</resultCode><resultMsg>NORMAL SERVICE.</resultMsg></header>
      <body><items>
        <item>
          <org>강남역 2호선</org>
          <buildPlace>지하1층 고객안전실</buildPlace>
          <buildAddress>서울특별시 강남구 강남대로 지하 396</buildAddress>
          <clerkTel>02-6110-2221</clerkTel>
          <wgs84Lat>37.4979</wgs84Lat>
          <wgs84Lon>127.0276</wgs84Lon>
          <distance>0.08</distance>
        </item>
      </items></body>
    </response>"""

    class _FakeResponse:
        def __init__(self, text: str) -> None:
            self.text = text

        def raise_for_status(self) -> None:
            return None

    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

        def get(self, url: str) -> _FakeResponse:
            if "getEgytLcinfoInqire" in url:
                return _FakeResponse(er_gps_xml)
            if "getEmrrmRltmUsefulSckbdInfoInqire" in url:
                return _FakeResponse(er_beds_xml)
            if "getAedLcinfoInqire" in url:
                return _FakeResponse(aed_gps_xml)
            raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(fac_mod.httpx, "Client", _FakeClient)

    er_res = find_emergency_rooms_tool(lat=37.4979, lon=127.0276, limit=3)
    assert er_res["mode"] == "live_openapi"
    assert er_res["query_type"] == "gps"
    assert er_res["facilities"][0]["name"] == "강남세브란스병원"
    assert er_res["facilities"][0]["available_er_beds"] == 7
    assert er_res["facilities"][0]["ct_available"] == "Y"
    assert er_res["facilities"][0]["distance_km"] == 1.42

    aed_res = find_nearby_aed_tool(lat=37.4979, lon=127.0276, limit=3)
    assert aed_res["mode"] == "live_openapi"
    assert aed_res["query_type"] == "gps"
    assert aed_res["aeds"][0]["org"] == "강남역 2호선"
    assert aed_res["aeds"][0]["distance_m"] == 80


def test_openapi_error_code_falls_back_gracefully_to_directory(monkeypatch) -> None:
    monkeypatch.setenv("DATA_GO_KR_API_KEY", "invalid-expired-portal-key")
    fac_mod.clear_facility_cache()

    err_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <response>
      <header><resultCode>30</resultCode><resultMsg>SERVICE KEY IS NOT REGISTERED ERROR.</resultMsg></header>
    </response>"""

    class _ErrClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

        def get(self, url: str):
            return type("R", (), {"text": err_xml, "raise_for_status": lambda self: None})()

    monkeypatch.setattr(fac_mod.httpx, "Client", _ErrClient)

    res = find_emergency_rooms_tool(lat=37.4979, lon=127.0276, limit=2)
    assert res["mode"] == "directory_fallback"
    assert res["count"] == 2
    assert "삼성서울병원" in res["facilities"][0]["name"]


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

    store2 = SessionStore(db_path=db_file)
    restored = store2.get("sess-persist")
    assert restored is not None
    assert restored.patient_context["age_group"] == "영아(1세 미만)"
    assert restored.patient_context["allergies"] == "땅콩"
    history = store2.get_chat_history("sess-persist")
    assert len(history) == 2
    assert history[1]["route_taken"] == "clarify"

    assert store2.delete("sess-persist") is True
    store3 = SessionStore(db_path=db_file)
    assert store3.get("sess-persist") is None


def test_fastapi_facilities_endpoints_gps_nearby_and_validation(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.delenv("DATA_GO_KR_API_KEY", raising=False)
    monkeypatch.delenv("SESSION_DB_PATH", raising=False)
    fac_mod.clear_facility_cache()
    app = create_app()
    client = TestClient(app)

    er_resp = client.get("/api/v1/facilities/er", params={"sido": "경기", "sigungu": "수원시"})
    assert er_resp.status_code == 200
    assert er_resp.headers.get("X-Request-ID", "").startswith("req-")
    assert any("아주대학교병원" in f["name"] for f in er_resp.json()["facilities"])

    nearby_resp = client.get("/api/v1/facilities/nearby", params={"lat": 37.4979, "lon": 127.0276, "limit": 3})
    assert nearby_resp.status_code == 200
    body = nearby_resp.json()
    assert body["query_type"] == "gps"
    assert "삼성서울병원" in body["emergency_rooms"]["facilities"][0]["name"]
    assert "강남역" in body["aeds"]["aeds"][0]["org"]

    # lat만 전달하고 lon을 누락하면 422 검증 오류 반환
    bad_resp = client.get("/api/v1/facilities/nearby", params={"lat": 37.4979})
    assert bad_resp.status_code == 422

    metrics_resp = client.get("/api/v1/metrics")
    assert metrics_resp.status_code == 200
    assert metrics_resp.json()["persistence_mode"] == "memory"
