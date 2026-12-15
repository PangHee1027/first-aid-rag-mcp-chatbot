from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
from typing import Any, Iterable

from src.utils.exceptions import IngestionError
from src.utils.logger import get_logger

logger = get_logger(__name__)

DEFAULT_REQUIRED_METADATA_KEYS: tuple[str, ...] = ("source_type", "doc_name")
VALID_SOURCE_TYPES: frozenset[str] = frozenset({"internal", "external"})


@dataclass
class ValidationIssue:
    """청크 단위 또는 배치 단위 검증 이슈."""

    severity: str  # "error" | "warning"
    code: str
    message: str
    chunk_id: str | None = None
    doc_name: str | None = None


@dataclass
class ValidationReport:
    """전체 청크 검증 결과 요약."""

    total_chunks: int
    valid_chunks: int
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def error_count(self) -> int:
        return sum(1 for item in self.issues if item.severity == "error")

    @property
    def warning_count(self) -> int:
        return sum(1 for item in self.issues if item.severity == "warning")

    @property
    def passed(self) -> bool:
        return self.error_count == 0 and self.total_chunks > 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_chunks": self.total_chunks,
            "valid_chunks": self.valid_chunks,
            "passed": self.passed,
            "error_count": self.error_count,
            "warning_count": self.warning_count,
            "issues": [
                {
                    "severity": i.severity,
                    "code": i.code,
                    "message": i.message,
                    "chunk_id": i.chunk_id,
                    "doc_name": i.doc_name,
                }
                for i in self.issues
            ],
        }


def _normalize_for_hash(text: str) -> str:
    return " ".join(text.split()).strip().lower()


def _content_hash(text: str) -> str:
    return hashlib.sha256(_normalize_for_hash(text).encode("utf-8")).hexdigest()


def _has_garbled_chars(text: str) -> bool:
    """유니코드 대체문자(U+FFFD)나 비정상 제어문자 존재 여부를 확인합니다."""
    if "\ufffd" in text:
        return True
    for ch in text:
        code_point = ord(ch)
        # 탭(\t), 줄바꿈(\n), 캐리지리턴(\r)을 제외한 C0 제어문자 차단
        if code_point < 32 and ch not in ("\t", "\n", "\r"):
            return True
    return False


def validate_chunks(
    chunks: Iterable[dict[str, Any]],
    *,
    required_metadata_keys: Iterable[str] = DEFAULT_REQUIRED_METADATA_KEYS,
    min_chars: int = 20,
    max_chars: int = 8000,
    strict: bool = False,
) -> ValidationReport:
    """청크 리스트(`{"text": ..., "metadata": {...}, "chunk_id": ...}`)를 검증합니다."""
    chunk_list = list(chunks)
    required_keys = tuple(required_metadata_keys)
    issues: list[ValidationIssue] = []
    seen_hashes: dict[str, str] = {}
    valid_count = 0

    if not chunk_list:
        issues.append(
            ValidationIssue(
                severity="error",
                code="EMPTY_CHUNKS",
                message="검증할 청크 데이터가 비어 있습니다.",
            )
        )
        report = ValidationReport(total_chunks=0, valid_chunks=0, issues=issues)
        if strict:
            raise IngestionError(
                message="검증할 청크 데이터가 비어 있습니다.",
                details=report.to_dict(),
            )
        return report

    for idx, chunk in enumerate(chunk_list):
        raw_metadata = chunk.get("metadata")
        metadata: dict[str, Any] = raw_metadata if isinstance(raw_metadata, dict) else {}
        chunk_id = str(chunk.get("chunk_id") or metadata.get("chunk_id") or f"chunk_{idx}")
        doc_name_val = metadata.get("doc_name")
        doc_name = str(doc_name_val).strip() if doc_name_val is not None else None

        raw_text = chunk.get("text")
        chunk_has_error = False

        # 1. 텍스트 타입 및 공백/길이 검사
        if not isinstance(raw_text, str) or not raw_text.strip():
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="EMPTY_TEXT",
                    message="청크 텍스트가 비어 있거나 문자열이 아닙니다.",
                    chunk_id=chunk_id,
                    doc_name=doc_name,
                )
            )
            chunk_has_error = True
            continue

        stripped_len = len(raw_text.strip())
        if stripped_len < min_chars:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    code="SHORT_CHUNK",
                    message=f"청크 길이가 짧습니다({stripped_len}자 < {min_chars}자).",
                    chunk_id=chunk_id,
                    doc_name=doc_name,
                )
            )
        elif stripped_len > max_chars:
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="OVERSIZED_CHUNK",
                    message=f"청크 길이가 허용 한도를 초과했습니다({stripped_len}자 > {max_chars}자).",
                    chunk_id=chunk_id,
                    doc_name=doc_name,
                )
            )
            chunk_has_error = True

        # 2. 인코딩/제어문자 깨짐 검사
        if _has_garbled_chars(raw_text):
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="GARBLED_TEXT",
                    message="인코딩 깨짐 문자(U+FFFD) 또는 비정상 제어문자가 포함되었습니다.",
                    chunk_id=chunk_id,
                    doc_name=doc_name,
                )
            )
            chunk_has_error = True

        # 3. 필수 메타데이터 검사
        for key in required_keys:
            val = metadata.get(key)
            if val is None or (isinstance(val, str) and not val.strip()):
                issues.append(
                    ValidationIssue(
                        severity="error",
                        code="MISSING_METADATA",
                        message=f"필수 메타데이터 '{key}'가 누락되었거나 비어 있습니다.",
                        chunk_id=chunk_id,
                        doc_name=doc_name,
                    )
                )
                chunk_has_error = True

        source_type = metadata.get("source_type")
        if source_type is not None and str(source_type).strip().lower() not in VALID_SOURCE_TYPES:
            issues.append(
                ValidationIssue(
                    severity="error",
                    code="INVALID_SOURCE_TYPE",
                    message=f"허용되지 않은 source_type 값입니다: '{source_type}'.",
                    chunk_id=chunk_id,
                    doc_name=doc_name,
                )
            )
            chunk_has_error = True

        # 4. 중복 청크 검사
        digest = _content_hash(raw_text)
        if digest in seen_hashes:
            issues.append(
                ValidationIssue(
                    severity="warning",
                    code="DUPLICATE_CHUNK",
                    message=f"중복 청크가 감지되었습니다(최초 등장: {seen_hashes[digest]}).",
                    chunk_id=chunk_id,
                    doc_name=doc_name,
                )
            )
        else:
            seen_hashes[digest] = chunk_id

        if not chunk_has_error:
            valid_count += 1

    report = ValidationReport(
        total_chunks=len(chunk_list),
        valid_chunks=valid_count,
        issues=issues,
    )
    logger.info(
        "청크 검증 완료: total=%d, valid=%d, errors=%d, warnings=%d",
        report.total_chunks,
        report.valid_chunks,
        report.error_count,
        report.warning_count,
    )

    if strict and not report.passed:
        raise IngestionError(
            message=f"청크 검증 실패(오류 {report.error_count}건).",
            details=report.to_dict(),
        )

    return report