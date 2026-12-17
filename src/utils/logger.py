from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import re
import sys

from config.settings import get_settings

# 로그에 남을 수 있는 민감정보 패턴 정의
_SENSITIVE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # OpenAI / 일반 API Key 형태 (sk-..., sk-proj-...)
    (re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{16,}\b"), "sk-***REDACTED***"),
    # Bearer 토큰
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._-]{12,}\b"), "Bearer ***REDACTED***"),
    # URL 쿼리 내 serviceKey 파라미터 (공공데이터포털 인증키)
    (re.compile(r"(?i)(serviceKey=)([^&\s'\"]+)"), r"\1***REDACTED***"),
    # 환경변수/JSON 내 키=값 형태
    (
        re.compile(
            r"(?i)\b(api[_-]?key|secret|token|password|passwd)\b\s*[:=]\s*['\"]?([^\s,'\"]{6,})['\"]?"
        ),
        r"\1=***REDACTED***",
    ),
    # 주민등록번호 형태 (YYMMDD-1234567)
    (re.compile(r"\b\d{6}-[1-4]\d{6}\b"), "******-*******"),
    # 휴대폰 번호 (010-1234-5678 / 01012345678)
    (re.compile(r"\b01[016789]-?\d{3,4}-?\d{4}\b"), "010-****-****"),
    # 이메일 주소
    (
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "***@***.***",
    ),
)


def mask_sensitive_text(text: str) -> str:
    """문자열 내 API 키, 토큰, 개인정보 패턴을 마스킹합니다."""
    masked = text
    for pattern, replacement in _SENSITIVE_PATTERNS:
        masked = pattern.sub(replacement, masked)
    return masked


class SensitiveMaskingFilter(logging.Filter):
    """로그 레코드의 메시지와 인자에서 민감정보를 마스킹하는 필터."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            formatted = record.getMessage()
            record.msg = mask_sensitive_text(formatted)
            record.args = None
        except Exception:
            # 포맷팅 오류 시에도 로깅 자체는 중단되지 않도록 보호
            record.msg = mask_sensitive_text(str(record.msg))
            record.args = None
        return True


def _build_formatter() -> logging.Formatter:
    return logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def setup_logging(
    log_level: str | None = None,
    log_file_path: Path | None = None,
) -> None:
    """루트 로거의 콘솔·파일 핸들러와 민감정보 마스킹 필터를 초기화합니다."""
    settings = get_settings()
    level_name = (log_level or settings.runtime.log_level).upper()
    level = getattr(logging, level_name, logging.INFO)
    target_file = log_file_path or settings.runtime.log_file_path

    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # 중복 핸들러 방지
    if getattr(root_logger, "_rag_logging_configured", False):
        return

    formatter = _build_formatter()
    mask_filter = SensitiveMaskingFilter()

    # MCP stdio 전송 시 stdout JSON-RPC 스트림 오염을 막기 위해 stderr로 출력
    console_handler = logging.StreamHandler(sys.stderr)
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)
    console_handler.addFilter(mask_filter)
    root_logger.addHandler(console_handler)

    try:
        target_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            filename=target_file,
            maxBytes=5 * 1024 * 1024,  # 5MB
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setLevel(level)
        file_handler.setFormatter(formatter)
        file_handler.addFilter(mask_filter)
        root_logger.addHandler(file_handler)
    except OSError as exc:
        root_logger.warning("파일 로거 초기화 실패(콘솔 로깅만 유지): %s", exc)

    setattr(root_logger, "_rag_logging_configured", True)


def get_logger(name: str) -> logging.Logger:
    """모듈별 로거 인스턴스를 반환합니다."""
    setup_logging()
    return logging.getLogger(name)