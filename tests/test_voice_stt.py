from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from src.api.main import create_app
import src.services.voice_transcriber as vt_mod


class _FakeTranscriptionsAPI:
    def __init__(self, text: str = "벌에 쏘였는데 목이 막히고 숨이 안 쉬어져요") -> None:
        self.text = text
        self.calls: list[dict] = []

    def create(self, *, model: str, file, language: str, prompt: str):
        self.calls.append({"model": model, "filename": getattr(file, "name", ""), "language": language})
        return type("Resp", (), {"text": self.text})()


class _FakeOpenAIClient:
    def __init__(self, text: str = "벌에 쏘였는데 목이 막히고 숨이 안 쉬어져요") -> None:
        self.transcriptions = _FakeTranscriptionsAPI(text=text)
        self.audio = type("Audio", (), {"transcriptions": self.transcriptions})()


def test_transcribe_audio_bytes_validates_empty_oversize_and_format() -> None:
    fake = _FakeOpenAIClient()

    with pytest.raises(vt_mod.VoiceTranscriptionError) as empty_err:
        vt_mod.transcribe_audio_bytes(b"", filename="clip.m4a", openai_client=fake)
    assert empty_err.value.status_code == 400

    with pytest.raises(vt_mod.VoiceTranscriptionError) as big_err:
        vt_mod.transcribe_audio_bytes(b"0" * (vt_mod.MAX_AUDIO_BYTES + 1), filename="clip.m4a", openai_client=fake)
    assert big_err.value.status_code == 413

    with pytest.raises(vt_mod.VoiceTranscriptionError) as ext_err:
        vt_mod.transcribe_audio_bytes(b"fake-bytes", filename="evil.exe", openai_client=fake)
    assert ext_err.value.status_code == 400


def test_transcribe_audio_bytes_in_memory_success() -> None:
    fake = _FakeOpenAIClient("애기가 사탕 먹다 숨을 안 쉬어요")
    res = vt_mod.transcribe_audio_bytes(
        b"RIFF....WAVEfmt ",
        filename="ptt.wav",
        content_type="audio/wav",
        language="ko",
        openai_client=fake,
    )
    assert res["status"] == "ok"
    assert res["text"] == "애기가 사탕 먹다 숨을 안 쉬어요"
    assert res["stored_on_disk"] is False
    assert res["model"] == "gpt-4o-mini-transcribe"
    assert fake.transcriptions.calls[0]["filename"] == "voice_input.wav"


def test_fastapi_voice_transcribe_endpoint(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.delenv("SESSION_DB_PATH", raising=False)

    def _stub_transcribe(audio_bytes: bytes, **kwargs):
        assert len(audio_bytes) > 0
        return {
            "status": "ok",
            "text": "화상 물집 터뜨려도 되나요?",
            "model": "gpt-4o-mini-transcribe",
            "language": "ko",
            "audio_bytes": len(audio_bytes),
            "latency_ms": 120.5,
            "stored_on_disk": False,
        }

    monkeypatch.setattr(vt_mod, "transcribe_audio_bytes", _stub_transcribe)

    app = create_app()
    client = TestClient(app)

    resp = client.post(
        "/api/v1/voice/transcribe",
        files={"file": ("ptt.m4a", b"fake-m4a-audio-bytes", "audio/mp4")},
        data={"language": "ko"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["text"] == "화상 물집 터뜨려도 되나요?"
    assert body["stored_on_disk"] is False
