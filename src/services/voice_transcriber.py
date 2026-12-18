"""Push-to-Talk 음성 입력 인메모리 STT 변환 서비스 (ADR-15 프라이버시 원칙).

설계 원칙:
  - 환자·목격자 음성은 디스크에 영구 저장하지 않고 메모리(`io.BytesIO`)에서만 처리 후 즉시 폐기합니다.
  - OpenAI Audio Transcriptions API(`gpt-4o-mini-transcribe` 우선, 실패 시 `whisper-1` 자동 폴백)에
    한국어 응급의료 핵심 어휘 힌트 프롬프트를 제공해 구어체 인식 정확도를 높입니다.
"""

from __future__ import annotations

import io
from pathlib import Path
import re
import time
from typing import Any

from config.settings import Settings, get_settings
from src.utils.logger import get_logger

logger = get_logger(__name__)

MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MB

ALLOWED_AUDIO_EXTENSIONS: frozenset[str] = frozenset(
    {".m4a", ".mp3", ".wav", ".webm", ".ogg", ".oga", ".aac", ".flac", ".mp4", ".mpeg", ".mpga"}
)

_FIRST_AID_STT_PROMPT = (
    "응급처치 119 심폐소생술 CPR AED 기도폐쇄 하임리히 화상 물집 열상 출혈 지혈 "
    "아나필락시스 에피네프린 뇌졸중 심근경색 저혈당 경련 열성경련 천식 흡입기 "
    "코피 독사 벌침 락스 독극물 안외상 치아 탈구 익수 물에 빠짐 어깨 탈구 염좌 "
    "숨을 안 쉬어요 피가 안 멈춰요 목에 걸렸어요 의식이 없어요 쓰러졌어요"
)

# 주변 소음·사이렌·침묵 구간에서 Whisper/STT가 만들어내는 대표 환각 문구 (ADR-37)
_STT_HALLUCINATION_PHRASES: tuple[str, ...] = (
    "시청해주셔서 감사합니다",
    "시청해 주셔서 감사합니다",
    "구독과 좋아요",
    "구독 좋아요",
    "알림 설정",
    "mbc 뉴스",
    "kbs 뉴스",
    "sbs 뉴스",
    "ytn 뉴스",
    "jtbc 뉴스",
    "자막 제공",
    "영상 편집",
    "한글 자막",
    "thank you for watching",
    "thanks for watching",
    "please subscribe",
    "subtitles by",
)

_NOISE_FILLERS: frozenset[str] = frozenset(
    {"아", "어", "음", "으", "네", "예", "응", "하", "후", "에", "오", "우", "저", "그", "음음", "아아", "어어"}
)
_PUNCT_SPACE_RE = re.compile(r"[\s\.,!\?~·…\-_'\"()\[\]{}<>/\\|@#$%^&*+=:;]+")


def is_noise_or_hallucination(text: str) -> bool:
    """STT 결과 문자열이 주변 소음에 의한 환각 문구이거나 무의미한 1음절 잡음인지 판별합니다."""
    cleaned = (text or "").strip()
    if not cleaned:
        return True
    lowered = cleaned.lower()
    if any(phrase in lowered for phrase in _STT_HALLUCINATION_PHRASES):
        return True
    stripped = _PUNCT_SPACE_RE.sub("", lowered)
    if len(stripped) <= 1:
        return True
    if stripped in _NOISE_FILLERS:
        return True
    # 같은 문자 1개만 반복된 잡음(예: "아아아아", "으으으")
    if len(set(stripped)) == 1 and stripped[0] in {"아", "어", "음", "으", "하", "후", "ㅋ", "ㅎ", "a", "o", "u"}:
        return True
    return False


class VoiceTranscriptionError(Exception):
    """음성 파일 검증 또는 STT 호출 실패 예외."""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _resolve_safe_filename(filename: str | None, content_type: str | None) -> str:
    raw = (filename or "").strip()
    ext = Path(raw).suffix.lower() if raw else ""
    if not ext and content_type:
        ct = content_type.lower().split(";")[0].strip()
        mime_map = {
            "audio/mp4": ".m4a",
            "audio/m4a": ".m4a",
            "audio/x-m4a": ".m4a",
            "audio/aac": ".aac",
            "audio/wav": ".wav",
            "audio/x-wav": ".wav",
            "audio/webm": ".webm",
            "audio/ogg": ".ogg",
            "audio/mpeg": ".mp3",
            "audio/flac": ".flac",
        }
        ext = mime_map.get(ct, "")
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        raise VoiceTranscriptionError(
            f"지원하지 않는 오디오 형식입니다({ext or content_type or 'unknown'}). "
            "m4a, wav, webm, mp3, ogg 형식을 사용해 주세요.",
            status_code=400,
        )
    return f"voice_input{ext}"


def transcribe_audio_bytes(
    audio_bytes: bytes,
    *,
    filename: str | None = "voice.m4a",
    content_type: str | None = None,
    language: str = "ko",
    settings: Settings | None = None,
    openai_client: Any | None = None,
) -> dict[str, Any]:
    """메모리 상의 오디오 바이트를 한국어 텍스트로 변환하고 디스크에 저장하지 않습니다."""
    if not audio_bytes:
        raise VoiceTranscriptionError("녹음된 음성 데이터가 비어 있습니다.", status_code=400)
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        raise VoiceTranscriptionError(
            "음성 파일 크기가 10MB를 초과했습니다. 1분 이내의 짧은 음성으로 다시 시도해 주세요.",
            status_code=413,
        )

    safe_name = _resolve_safe_filename(filename, content_type)
    cfg = settings or get_settings()

    if openai_client is None:
        if not cfg.llm.has_valid_openai_api_key:
            raise VoiceTranscriptionError(
                "유효한 OPENAI_API_KEY가 설정되지 않아 음성 인식을 사용할 수 없습니다.",
                status_code=503,
            )
        from openai import OpenAI

        openai_client = OpenAI(
            api_key=cfg.llm.openai_api_key,
            timeout=cfg.llm.llm_timeout_sec,
        )

    started = time.perf_counter()
    last_error: Exception | None = None

    for model_name in ("gpt-4o-mini-transcribe", "whisper-1"):
        buf = io.BytesIO(audio_bytes)
        buf.name = safe_name
        try:
            resp = openai_client.audio.transcriptions.create(
                model=model_name,
                file=buf,
                language=(language or "ko").strip() or "ko",
                prompt=_FIRST_AID_STT_PROMPT,
            )
            text = (getattr(resp, "text", None) or (resp.get("text") if isinstance(resp, dict) else "") or "").strip()
            elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
            if not text or is_noise_or_hallucination(text):
                logger.info(
                    "STT 소음/환각 텍스트 차단: model=%s, raw=%r, latency_ms=%.1f",
                    model_name,
                    text[:60],
                    elapsed_ms,
                )
                raise VoiceTranscriptionError(
                    "주변이 시끄러워 목소리가 잘 들리지 않았어요. 마이크에 가까이 다시 말하거나 아래 증상 버튼을 눌러주세요.",
                    status_code=422,
                )
            logger.info(
                "인메모리 음성 STT 완료: model=%s, bytes=%d, text_len=%d, latency_ms=%.1f",
                model_name,
                len(audio_bytes),
                len(text),
                elapsed_ms,
            )
            return {
                "status": "ok",
                "text": text,
                "model": model_name,
                "language": (language or "ko").strip() or "ko",
                "audio_bytes": len(audio_bytes),
                "latency_ms": elapsed_ms,
                "stored_on_disk": False,
            }
        except VoiceTranscriptionError:
            raise
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            logger.warning("STT 모델 %s 호출 실패 → 폴백 시도: %s", model_name, exc)
        finally:
            buf.close()

    raise VoiceTranscriptionError(
        f"음성 인식 서비스 호출에 실패했습니다: {last_error}",
        status_code=502,
    )
