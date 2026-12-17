from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from src.api.main import create_app
from src.services.vision_analyzer import (
    MAX_IMAGE_BYTES,
    VisionAnalysisError,
    analyze_snapshot_image,
)

# 1x1 최소 유효 PNG 바이너리
_TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)


class _FakeVisionCompletions:
    def __init__(self, payload: dict) -> None:
        self.payload = payload
        self.last_kwargs: dict = {}

    def create(self, **kwargs):
        self.last_kwargs = kwargs
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=json.dumps(self.payload, ensure_ascii=False)
                    )
                )
            ]
        )


class _FakeOpenAIClient:
    def __init__(self, payload: dict) -> None:
        self.completions = _FakeVisionCompletions(payload)
        self.chat = SimpleNamespace(completions=self.completions)


def test_vision_validation_rejects_empty_bad_ext_and_oversize() -> None:
    with pytest.raises(VisionAnalysisError) as exc_empty:
        analyze_snapshot_image(b"", filename="burn.jpg", content_type="image/jpeg")
    assert exc_empty.value.status_code == 400

    with pytest.raises(VisionAnalysisError) as exc_ext:
        analyze_snapshot_image(b"not an image", filename="doc.pdf", content_type="application/pdf")
    assert exc_ext.value.status_code == 400

    with pytest.raises(VisionAnalysisError) as exc_big:
        analyze_snapshot_image(
            _TINY_PNG + (b"\x00" * MAX_IMAGE_BYTES),
            filename="huge.png",
            content_type="image/png",
        )
    assert exc_big.value.status_code == 413


def test_vision_analyze_medical_snapshot_in_memory() -> None:
    fake_client = _FakeOpenAIClient(
        {
            "is_medical_relevant": True,
            "visual_summary": "손등 부위에 피부 발적과 투명한 물집(수포)이 관찰됩니다.",
            "observed_signs": ["피부 발적", "수포(물집) 형성"],
            "suspected_category": "burns",
            "severity_hint": "urgent",
            "confidence": "high",
            "rag_query": "뜨거운 물에 데여 손등에 발적과 물집이 생겼을 때 응급처치 방법을 알려주세요.",
            "caution_note": "사진 관찰은 참고용이며 의학적 진단이 아닙니다.",
        }
    )

    res = analyze_snapshot_image(
        _TINY_PNG,
        filename="hand_burn.png",
        content_type="image/png",
        user_note="뜨거운 물을 쏟았어요",
        client=fake_client,
    )

    assert res["is_medical_relevant"] is True
    assert res["suspected_category"] == "burns"
    assert res["severity_hint"] == "urgent"
    assert res["stored_on_disk"] is False
    assert "물집" in res["visual_summary"]
    assert "뜨거운 물을 쏟았어요" in res["rag_query"]
    assert fake_client.completions.last_kwargs["messages"][1]["content"][1]["image_url"]["url"].startswith(
        "data:image/png;base64,"
    )


def test_vision_analyze_non_medical_photo_marked_ood() -> None:
    fake_client = _FakeOpenAIClient(
        {
            "is_medical_relevant": False,
            "visual_summary": "책상 위 커피잔이 찍힌 일반 일상 사진으로 보입니다.",
            "observed_signs": [],
            "suspected_category": "non_medical",
            "severity_hint": "standard",
            "confidence": "high",
            "rag_query": "",
            "caution_note": "응급처치 관련 신체 증상이나 외상 사진을 올려주세요.",
        }
    )

    res = analyze_snapshot_image(
        _TINY_PNG,
        filename="coffee.png",
        content_type="image/png",
        client=fake_client,
    )

    assert res["is_medical_relevant"] is False
    assert res["suspected_category"] == "non_medical"
    assert res["severity_hint"] == "standard"
    assert res["rag_query"] == ""
    assert res["stored_on_disk"] is False


def test_fastapi_vision_analyze_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    import src.services.vision_analyzer as va

    def _fake_analyze(image_bytes: bytes, **kwargs):
        assert image_bytes == _TINY_PNG
        assert kwargs.get("user_note") == "벌에 쏘여서 부었어요"
        return {
            "is_medical_relevant": True,
            "visual_summary": "피부에 국소적인 발적과 부종이 관찰됩니다.",
            "observed_signs": ["국소 발적", "피부 부종"],
            "suspected_category": "bites_stings",
            "severity_hint": "urgent",
            "confidence": "medium",
            "rag_query": "벌에 쏘여 피부가 붓고 발적이 있을 때 응급처치 방법을 알려주세요.",
            "caution_note": "호흡곤란·목 부종이 동반되면 즉시 119에 신고하세요.",
            "model": "gpt-6-luna",
            "elapsed_ms": 512.0,
            "bytes_received": len(image_bytes),
            "stored_on_disk": False,
        }

    monkeypatch.setattr(va, "analyze_snapshot_image", _fake_analyze)

    app = create_app()
    client = TestClient(app)
    resp = client.post(
        "/api/v1/vision/analyze",
        files={"file": ("sting.png", _TINY_PNG, "image/png")},
        data={"note": "벌에 쏘여서 부었어요"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_medical_relevant"] is True
    assert body["suspected_category"] == "bites_stings"
    assert body["stored_on_disk"] is False
