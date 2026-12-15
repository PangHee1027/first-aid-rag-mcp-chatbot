from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(eq=False)
class ProjectError(Exception):
    """애플리케이션 공통 최상위 예외 클래스."""

    message: str
    code: str = "INTERNAL_ERROR"
    user_message: str = "요청을 처리하는 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요."
    fallback_answer: str = (
        "현재 요청을 정상적으로 처리하지 못했습니다. 잠시 후 다시 질문해 주시거나 "
        "입력 내용을 확인해 주세요."
    )
    retryable: bool = False
    details: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        super().__init__(self.message)

    def to_dict(self) -> dict[str, Any]:
        return {
            "error_type": self.__class__.__name__,
            "code": self.code,
            "message": self.message,
            "user_message": self.user_message,
            "retryable": self.retryable,
            "details": self.details,
        }


class InputValidationError(ProjectError):
    """사용자 입력 길이 초과, 공백 입력 등 유효성 검증 실패 예외."""

    def __init__(
        self,
        message: str = "입력값이 유효하지 않습니다.",
        user_message: str = "질문을 1자 이상 1,000자 이내로 입력해 주세요.",
        fallback_answer: str = (
            "입력하신 질문이 비어 있거나 허용 길이를 초과했습니다. "
            "질문 내용을 간결하게 다시 입력해 주세요."
        ),
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            code="INVALID_INPUT",
            user_message=user_message,
            fallback_answer=fallback_answer,
            retryable=False,
            details=details or {},
        )


class ConfigurationError(ProjectError):
    """환경변수 누락 또는 설정값 오류 예외."""

    def __init__(
        self,
        message: str = "애플리케이션 설정이 올바르지 않습니다.",
        user_message: str = "시스템 환경 설정에 문제가 있습니다. 관리자에게 문의해 주세요.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            code="CONFIGURATION_ERROR",
            user_message=user_message,
            retryable=False,
            details=details or {},
        )


class IngestionError(ProjectError):
    """문서 파싱, 전처리, 검증, 인덱스 적재 중 발생하는 예외."""

    def __init__(
        self,
        message: str = "문서 처리 또는 인덱싱에 실패했습니다.",
        user_message: str = "문서 데이터를 불러오는 중 문제가 발생했습니다.",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            code="INGESTION_ERROR",
            user_message=user_message,
            retryable=False,
            details=details or {},
        )


class MCPConnectionError(ProjectError):
    """MCP 서버 연결 또는 세션 초기화 실패 예외."""

    def __init__(
        self,
        message: str = "MCP 서버에 연결할 수 없습니다.",
        user_message: str = "외부/내부 검색 도구(MCP) 연결이 불안정하여 대체 경로로 조회합니다.",
        fallback_answer: str | None = None,
        retryable: bool = True,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            code="MCP_CONNECTION_ERROR",
            user_message=user_message,
            fallback_answer=fallback_answer or user_message,
            retryable=retryable,
            details=details or {},
        )


class MCPToolExecutionError(ProjectError):
    """MCP Tool 또는 Resource 호출 실패·타임아웃 예외."""

    def __init__(
        self,
        message: str = "MCP 도구 실행 중 오류가 발생했습니다.",
        user_message: str = "문서 검색 도구를 실행하는 중 문제가 발생해 대체 검색 또는 제한된 응답을 제공합니다.",
        fallback_answer: str | None = None,
        retryable: bool = True,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            code="MCP_TOOL_ERROR",
            user_message=user_message,
            fallback_answer=fallback_answer or user_message,
            retryable=retryable,
            details=details or {},
        )


class ModelInferenceError(ProjectError):
    """Base/Fine-Tuned LLM 호출, 어댑터 로딩, 임베딩 추론 실패 예외."""

    def __init__(
        self,
        message: str = "모델 추론 또는 로딩 중 오류가 발생했습니다.",
        user_message: str = "답변 생성 모델 처리 중 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.",
        fallback_answer: str = (
            "현재 답변 생성 모델에 일시적인 문제가 발생했습니다. "
            "잠시 후 다시 시도해 주시거나 검색된 원문 출처를 직접 확인해 주세요."
        ),
        retryable: bool = True,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            code="MODEL_INFERENCE_ERROR",
            user_message=user_message,
            fallback_answer=fallback_answer,
            retryable=retryable,
            details=details or {},
        )


class InsufficientEvidenceError(ProjectError):
    """검색 근거 부족 또는 도메인 범위 밖 질문으로 답변을 거절해야 하는 경우."""

    def __init__(
        self,
        message: str = "제공된 문서에서 질문에 답할 충분한 근거를 찾지 못했습니다.",
        user_message: str = "제공된 내외부 문서 기준으로 명확한 근거를 확인하기 어렵습니다.",
        fallback_answer: str = (
            "제공된 내외부 문서에서 해당 질문에 대한 명확한 근거를 찾지 못해 "
            "추측성 답변을 드리지 않습니다. 관련 문서명이나 핵심 키워드를 포함해 다시 질문해 주세요."
        ),
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            code="INSUFFICIENT_EVIDENCE",
            user_message=user_message,
            fallback_answer=fallback_answer,
            retryable=False,
            details=details or {},
        )


def resolve_fallback_message(exc: Exception) -> str:
    """예외 종류에 따라 안전하게 반환할 폴백 안내 문구를 반환합니다."""
    if isinstance(exc, ProjectError):
        return exc.fallback_answer
    return (
        "예상치 못한 오류가 발생하여 안전한 대체 안내를 제공합니다. "
        "잠시 후 다시 시도해 주세요."
    )