from __future__ import annotations

import base64
import json
import re
import time
from pathlib import Path
from typing import Any

from config.settings import Settings, get_settings
from src.utils.logger import get_logger

logger = get_logger(__name__)

MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB

ALLOWED_IMAGE_EXTENSIONS: frozenset[str] = frozenset(
    {".jpg", ".jpeg", ".png", ".webp"}
)

ALLOWED_IMAGE_MIME_TYPES: frozenset[str] = frozenset(
    {"image/jpeg", "image/jpg", "image/png", "image/webp"}
)

VISION_TRIAGE_SYSTEM_PROMPT = """당신은 질병관리청 공식 응급처치 RAG 시스템을 보조하는 시각적 관찰(Visual Triage) 분석기입니다.

[엄격 안전 원칙]
1. 절대 의학적 확진을 내리거나 처방약/복용량을 지시하지 마세요.
2. 사진에서 객관적으로 보이는 외상·증상 단서(발적, 물집/수포, 출혈, 부종, 두드러기, 열상, 변형, 이물질 등)만 간결하게 기술하세요.
3. 응급처치·신체 손상·증상과 전혀 무관한 사진(풍경, 음식, 문서, 컴퓨터 화면, 장난감, 일반 사물, 평범한 인물 셀카 등)이라면 반드시 `"is_medical_relevant": false`, `"suspected_category": "non_medical"`로 판정하세요.
4. 대량 출혈, 깊은 관통/절단상, 광범위·탄화 화상, 안구 관통/심각한 안외상, 얼굴·입술·목의 급성 부종(아나필락시스 의심), 심각한 변형 골절이 보이면 `"severity_hint": "critical_119"`로 설정하세요.
5. 사진이 너무 흐리거나 어둡거나 멀어서 판단이 어려우면 `"confidence": "low"`로 설정하고 무리하게 추측하지 마세요.
6. `"rag_query"`에는 공식 질병관리청 응급처치 문서를 정확히 검색할 수 있는 자연스러운 한국어 응급처치 질문 1문장을 작성하세요(사용자 메모가 있으면 반드시 반영하고, 관찰된 증상에 대응하는 대표 공식 키워드 예: 화상·물집, 알레르기 반응·아나필락시스·부종, 열상·출혈, 벌 쏘임, 골절 등을 자연스럽게 포함).

반드시 아래 JSON 형식만 출력하세요:
{
  "is_medical_relevant": true,
  "visual_summary": "사진에서 객관적으로 관찰되는 소견 1~2문장 (진단 단정 금지)",
  "observed_signs": ["관찰 소견 1", "관찰 소견 2"],
  "suspected_category": "burns|bleeding_laceration|fracture|anaphylaxis_rash|eye_trauma|bites_stings|dental_trauma|frostbite|other_injury|non_medical",
  "severity_hint": "critical_119|urgent|standard",
  "confidence": "high|medium|low",
  "rag_query": "공식 응급처치 가이드라인 검색용 한국어 질문",
  "caution_note": "사진 관찰은 참고용이며 의학적 진단이 아닙니다. 증상이 악화되거나 위급하면 즉시 119에 신고하세요."
}
"""


class VisionAnalysisError(Exception):
    """스냅샷 사진 업로드 검증 또는 Vision API 분석 실패 예외."""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _detect_image_mime(image_bytes: bytes, filename: str | None, content_type: str | None) -> str:
    """매직 바이트·확장자·Content-Type을 조합해 안전한 이미지 MIME 타입을 판별합니다."""
    if image_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(image_bytes) >= 12 and image_bytes[:4] == b"RIFF" and image_bytes[8:12] == b"WEBP":
        return "image/webp"

    ext = Path(filename or "").suffix.lower()
    if ext in {".jpg", ".jpeg"}:
        return "image/jpeg"
    if ext == ".png":
        return "image/png"
    if ext == ".webp":
        return "image/webp"

    base_mime = (content_type or "").split(";", 1)[0].strip().lower()
    if base_mime in {"image/jpeg", "image/jpg"}:
        return "image/jpeg"
    if base_mime in {"image/png", "image/webp"}:
        return base_mime
    return ""


def _validate_image_payload(
    image_bytes: bytes,
    *,
    filename: str | None = None,
    content_type: str | None = None,
) -> str:
    if not image_bytes:
        raise VisionAnalysisError("이미지 데이터가 비어 있습니다. 사진을 다시 촬영하거나 선택해 주세요.", status_code=400)

    if len(image_bytes) > MAX_IMAGE_BYTES:
        raise VisionAnalysisError(
            "이미지 파일이 10MB를 초과합니다. 조금 더 작은 사진으로 다시 시도해 주세요.",
            status_code=413,
        )

    ext = Path(filename or "").suffix.lower()
    base_mime = (content_type or "").split(";", 1)[0].strip().lower()

    if ext and ext not in ALLOWED_IMAGE_EXTENSIONS and base_mime not in ALLOWED_IMAGE_MIME_TYPES:
        raise VisionAnalysisError(
            f"지원하지 않는 이미지 형식입니다({ext}). jpg, png, webp 사진만 업로드할 수 있습니다.",
            status_code=400,
        )

    detected_mime = _detect_image_mime(image_bytes, filename, content_type)
    if not detected_mime:
        raise VisionAnalysisError(
            "유효한 이미지(JPEG, PNG, WEBP) 형식이 아닙니다. 사진을 다시 선택해 주세요.",
            status_code=400,
        )
    return detected_mime


def _parse_vision_json(raw_text: str) -> dict[str, Any]:
    cleaned = (raw_text or "").strip()
    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if not match:
        raise VisionAnalysisError("사진 분석 결과를 해석하지 못했습니다. 다시 시도해 주세요.", status_code=502)
    try:
        parsed = json.loads(match.group(0))
        if not isinstance(parsed, dict):
            raise ValueError("JSON root is not object")
        return parsed
    except Exception as exc:  # noqa: BLE001
        raise VisionAnalysisError("사진 분석 응답 형식이 올바르지 않습니다.", status_code=502) from exc


def _normalize_vision_result(
    parsed: dict[str, Any],
    *,
    user_note: str,
    model_used: str,
    elapsed_ms: float,
    bytes_received: int,
) -> dict[str, Any]:
    is_medical = bool(parsed.get("is_medical_relevant", True))
    summary = str(parsed.get("visual_summary") or "").strip()
    raw_signs = parsed.get("observed_signs")
    signs = [str(s).strip() for s in raw_signs if str(s).strip()] if isinstance(raw_signs, list) else []

    category = str(parsed.get("suspected_category") or ("other_injury" if is_medical else "non_medical")).strip()
    severity = str(parsed.get("severity_hint") or "standard").strip().lower()
    if severity not in {"critical_119", "urgent", "standard"}:
        severity = "standard"
    if not is_medical:
        severity = "standard"
        category = "non_medical"

    confidence = str(parsed.get("confidence") or "medium").strip().lower()
    if confidence not in {"high", "medium", "low"}:
        confidence = "medium"

    rag_query = str(parsed.get("rag_query") or "").strip()
    if is_medical and not rag_query:
        rag_query = f"{summary} 응급처치 방법을 알려주세요.".strip()
    if is_medical and user_note and user_note not in rag_query:
        rag_query = f"{rag_query} (사용자 설명: {user_note})" if rag_query else user_note

    caution = str(
        parsed.get("caution_note")
        or "사진 관찰은 참고용이며 의학적 진단이 아닙니다. 출혈·호흡곤란·의식저하가 있으면 즉시 119에 신고하세요."
    ).strip()

    if not summary:
        summary = (
            "응급처치 관련 신체 손상이나 증상이 확인되지 않는 일반 사진으로 보입니다."
            if not is_medical
            else "사진에서 손상 부위가 관찰되었습니다. 정확한 처치를 위해 통증·출혈·원인을 함께 확인하세요."
        )

    return {
        "is_medical_relevant": is_medical,
        "visual_summary": summary,
        "observed_signs": signs[:5],
        "suspected_category": category,
        "severity_hint": severity,
        "confidence": confidence,
        "rag_query": rag_query if is_medical else "",
        "caution_note": caution,
        "model": model_used,
        "elapsed_ms": round(elapsed_ms, 1),
        "bytes_received": bytes_received,
        "stored_on_disk": False,
    }


def analyze_snapshot_image(
    image_bytes: bytes,
    *,
    filename: str | None = None,
    content_type: str | None = None,
    user_note: str | None = None,
    settings: Settings | None = None,
    client: Any | None = None,
) -> dict[str, Any]:
    """환자·부위 스냅샷 사진을 디스크 저장 없이 인메모리로 시각적 트리아지(Visual Triage) 분석합니다.

    ADR-15 프라이버시 원칙:
    - 업로드 바이트는 디스크에 기록하지 않고 base64 인메모리 Data URI로만 전달합니다.
    - 분석 결과는 의학적 확진이 아닌 객관적 관찰 소견 및 공식 RAG 검색용 질의로 반환합니다.
    """
    mime_type = _validate_image_payload(
        image_bytes,
        filename=filename,
        content_type=content_type,
    )

    cfg = settings or get_settings()
    if client is None and not cfg.llm.has_valid_openai_api_key:
        raise VisionAnalysisError(
            "OPENAI_API_KEY가 설정되어 있지 않아 사진 분석을 수행할 수 없습니다.",
            status_code=503,
        )

    if client is None:
        from openai import OpenAI

        client = OpenAI(api_key=cfg.llm.openai_api_key, timeout=40.0)

    note_clean = (user_note or "").strip()
    user_text = (
        f"사용자 추가 설명: {note_clean}\n"
        "위 설명과 사진을 함께 참고하여 응급처치 시각적 관찰 소견 JSON을 작성해 주세요."
        if note_clean
        else "사진에서 객관적으로 관찰되는 응급처치 관련 소견 JSON을 작성해 주세요."
    )

    b64_data = base64.b64encode(image_bytes).decode("ascii")
    data_uri = f"data:{mime_type};base64,{b64_data}"

    # 1차: 설정된 기본 멀티모달 모델(gpt-6-luna), 미지원/오류 시 gpt-4o-mini 자동 폴백
    candidate_models: list[str] = []
    primary = (cfg.llm.base_llm_model or "").strip()
    if primary:
        candidate_models.append(primary)
    if "gpt-4o-mini" not in candidate_models:
        candidate_models.append("gpt-4o-mini")

    started = time.perf_counter()
    last_exc: Exception | None = None

    for model_name in candidate_models:
        try:
            kwargs: dict[str, Any] = {
                "model": model_name,
                "messages": [
                    {"role": "system", "content": VISION_TRIAGE_SYSTEM_PROMPT},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": user_text},
                            {
                                "type": "image_url",
                                "image_url": {"url": data_uri, "detail": "low"},
                            },
                        ],
                    },
                ],
                "max_tokens": 500,
            }
            if model_name.startswith("gpt-6") or model_name.startswith("gpt-5"):
                kwargs["reasoning_effort"] = cfg.llm.llm_reasoning_effort
                kwargs.pop("max_tokens", None)
                kwargs["max_completion_tokens"] = 500

            response = client.chat.completions.create(**kwargs)
            raw_content = ""
            if response and getattr(response, "choices", None):
                msg = response.choices[0].message
                raw_content = str(getattr(msg, "content", "") or "")
            parsed = _parse_vision_json(raw_content)
            elapsed_ms = (time.perf_counter() - started) * 1000
            logger.info(
                "스냅샷 사진 Visual Triage 완료: model=%s, bytes=%d, medical=%s, severity=%s, elapsed=%.1fms",
                model_name,
                len(image_bytes),
                parsed.get("is_medical_relevant"),
                parsed.get("severity_hint"),
                elapsed_ms,
            )
            return _normalize_vision_result(
                parsed,
                user_note=note_clean,
                model_used=model_name,
                elapsed_ms=elapsed_ms,
                bytes_received=len(image_bytes),
            )
        except VisionAnalysisError:
            raise
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            logger.warning("Vision 모델 '%s' 호출 실패(다음 모델 폴백 시도): %s", model_name, exc)

    raise VisionAnalysisError(
        f"사진 분석 중 오류가 발생했습니다: {last_exc}",
        status_code=502,
    )
