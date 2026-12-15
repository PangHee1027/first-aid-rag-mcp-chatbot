from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator

from src.rag.schemas import ModelMode


class ChatRequest(BaseModel):
    """`POST /api/v1/chat` 및 `POST /api/v1/chat/stream` 요청 스키마."""

    query: str = Field(..., description="사용자 응급처치 질문")
    session_id: str = Field(default="default", min_length=1, max_length=100)
    top_k: int | None = Field(default=None, ge=1, le=20)
    model_mode: ModelMode = Field(default="base")
    use_stdio_mcp: bool = Field(
        default=False,
        description="True이면 별도 stdio MCP 서버 프로세스 호출, False이면 인프로세스 빠른 MCP 호출",
    )
    enable_llm_grading: bool = Field(default=False)
    patient_context: dict[str, Any] = Field(
        default_factory=dict,
        description="선택적 환자·상황 컨텍스트(예: age_group, conditions, allergies)",
    )

    @field_validator("query")
    @classmethod
    def _validate_non_blank_query(cls, value: str) -> str:
        cleaned = (value or "").strip()
        if not cleaned:
            raise ValueError("질문(query)은 비어 있을 수 없습니다.")
        if len(cleaned) > 1000:
            raise ValueError("질문(query)은 최대 1,000자 이내로 입력해 주세요.")
        return cleaned


class TriageRequest(BaseModel):
    """`POST /api/v1/triage` 즉시 트리아지 요청 스키마."""

    query: str = Field(..., min_length=1, max_length=1000)
    patient_context: dict[str, Any] = Field(default_factory=dict)

    @field_validator("query")
    @classmethod
    def _validate_query(cls, value: str) -> str:
        cleaned = (value or "").strip()
        if not cleaned:
            raise ValueError("질문(query)은 비어 있을 수 없습니다.")
        return cleaned


class PatientContextUpdateRequest(BaseModel):
    """`PUT /api/v1/sessions/{session_id}/context` 요청 스키마."""

    age_group: str | None = Field(default=None, description="예: 성인, 소아(1세 이상), 영아(1세 미만), 고령")
    conditions: str | None = Field(default=None, description="기저질환(예: 천식, 당뇨, 뇌전증)")
    allergies: str | None = Field(default=None, description="알레르기 정보(예: 땅콩, 아스피린)")
    notes: str | None = Field(default=None, description="추가 현장 상황 메모")
