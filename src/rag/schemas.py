from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SourceType = Literal["internal", "external", "mcp", "unknown"]
ModelMode = Literal["base", "fine_tuned"]
EmergencyLevel = Literal["critical_119", "urgent", "standard"]


class Citation(BaseModel):
    """답변 근거로 사용된 문서 또는 MCP 리소스 출처 정보."""

    model_config = ConfigDict(extra="ignore")

    doc_name: str = Field(..., min_length=1, description="문서명 또는 리소스 식별자")
    source_type: SourceType = Field(default="unknown", description="내부/외부/MCP 출처 구분")
    chunk_id: str | None = Field(default=None, description="청크 ID")
    page: int | str | None = Field(default=None, description="페이지 번호 또는 섹션")
    score: float | None = Field(default=None, ge=0.0, le=1.0, description="유사도 또는 관련성 점수")
    snippet: str | None = Field(default=None, max_length=600, description="근거 발췌 텍스트")


class RetrievedChunk(BaseModel):
    """검색 단계에서 조회된 개별 청크 스키마."""

    model_config = ConfigDict(extra="ignore")

    chunk_id: str = Field(..., min_length=1)
    text: str = Field(..., min_length=1)
    doc_name: str = Field(default="unknown_doc")
    source_type: SourceType = Field(default="unknown")
    page: int | str | None = Field(default=None)
    score: float = Field(default=0.0)
    metadata: dict[str, Any] = Field(default_factory=dict)

    def to_citation(self, snippet_len: int = 240) -> Citation:
        cleaned = " ".join(self.text.split()).strip()
        snippet = cleaned[:snippet_len] + ("..." if len(cleaned) > snippet_len else "")
        page_val = self.page
        if page_val is None:
            page_val = (
                self.metadata.get("page")
                or self.metadata.get("section")
                or self.metadata.get("page_start")
            )
        page_norm: int | str | None = page_val if isinstance(page_val, (int, str)) else None
        return Citation(
            doc_name=self.doc_name,
            source_type=self.source_type,
            chunk_id=self.chunk_id,
            page=page_norm,
            score=max(0.0, min(1.0, float(self.score))) if self.score is not None else None,
            snippet=snippet or None,
        )


class UserQuery(BaseModel):
    """사용자 질의 입력 스키마."""

    model_config = ConfigDict(extra="ignore")

    question: str = Field(..., description="사용자 질문 원문")
    model_mode: ModelMode | None = Field(
        default=None, description="지정 시 Base 또는 Fine-Tuned 모드를 강제 선택"
    )
    top_k: int | None = Field(default=None, ge=1, le=30)
    session_id: str | None = Field(default=None, description="멀티턴 대화 세션 ID")
    patient_context: dict[str, Any] = Field(
        default_factory=dict,
        description="세션별 환자·상황 컨텍스트(예: age_group, conditions, allergies)",
    )
    chat_history: list[dict[str, Any]] = Field(
        default_factory=list,
        description="최근 대화 이력([{role, content, ...}, ...])",
    )

    @field_validator("question")
    @classmethod
    def _validate_question_not_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("질문 내용이 비어 있습니다.")
        return stripped


class QAResponse(BaseModel):
    """최종 질의응답 출력 스키마."""

    model_config = ConfigDict(extra="ignore")

    question: str = Field(..., description="입력된 질문")
    answer: str = Field(..., min_length=1, description="최종 답변 또는 폴백/거절 메시지")
    citations: list[Citation] = Field(default_factory=list, description="근거 출처 목록")
    is_refused: bool = Field(default=False, description="근거 부족 또는 범위 초과로 답변 거절 여부")
    refusal_reason: str | None = Field(default=None, description="거절 사유 코드 또는 설명")
    emergency_level: EmergencyLevel = Field(
        default="standard", description="응급도 판정(critical_119 | urgent | standard)"
    )
    call_119: bool = Field(default=False, description="즉시 119 신고 권고 여부")
    needs_clarification: bool = Field(
        default=False, description="연령·의식 등 핵심 조건 확인을 위한 되묻기 응답 여부"
    )
    detected_situations: list[str] = Field(default_factory=list, description="탐지된 응급상황 분류")
    red_flags: list[str] = Field(default_factory=list, description="탐지된 119 레드플래그 요약")
    contraindications: list[str] = Field(
        default_factory=list, description="정형 프로토콜 기반 핵심 금기사항 목록"
    )
    suggested_followups: list[dict[str, Any]] = Field(
        default_factory=list, description="상황별 1탭 예측 후속 증상·확인 버튼 목록"
    )
    route_taken: str = Field(
        default="rag", description="실행 경로(ood_block | clarify | rag | refuse)"
    )
    trace_steps: list[str] = Field(default_factory=list, description="워크플로우 실행 단계 이력")
    model_mode: ModelMode = Field(default="base", description="실제 사용된 모델 모드")
    model_name: str = Field(default="gpt-6-luna", description="실제 호출된 모델 식별자")
    used_mcp: bool = Field(default=False, description="MCP 호출 사용 여부")
    fallback_used: bool = Field(default=False, description="예외·MCP 실패 시 폴백 경로 사용 여부")
    latency_ms: float | None = Field(default=None, ge=0.0, description="처리 소요 시간(ms)")
    warnings: list[str] = Field(default_factory=list, description="실행 중 발생한 경고 메시지")


class GraphState(BaseModel):
    """LangGraph 워크플로우 상태 스키마."""

    model_config = ConfigDict(arbitrary_types_allowed=True, extra="ignore")

    question: str
    normalized_question: str = ""
    rewritten_question: str | None = None
    rewrite_count: int = 0
    model_mode: ModelMode = "base"
    model_name: str = "gpt-6-luna"
    patient_context: dict[str, Any] = Field(default_factory=dict)
    chat_history: list[dict[str, Any]] = Field(default_factory=list)

    # 트리아지·진입 분기 상태
    multiturn_mode: str = "standalone"  # standalone | clarify_merge | followup_merge | escalation_merge
    is_ood: bool = False
    ood_reason: str | None = None
    emergency_level: EmergencyLevel = "standard"
    call_119: bool = False
    needs_clarification: bool = False
    clarification_message: str = ""
    red_flags: list[str] = Field(default_factory=list)
    matched_protocols: list[dict[str, Any]] = Field(default_factory=list)
    detected_situations: list[str] = Field(default_factory=list)
    contraindications: list[str] = Field(default_factory=list)

    retrieved_chunks: list[RetrievedChunk] = Field(default_factory=list)
    relevant_chunks: list[RetrievedChunk] = Field(default_factory=list)
    has_sufficient_evidence: bool = False

    used_mcp: bool = False
    fallback_used: bool = False
    warnings: list[str] = Field(default_factory=list)
    route_taken: str = "rag"
    trace_steps: list[str] = Field(default_factory=list)

    answer: str = ""
    citations: list[Citation] = Field(default_factory=list)
    is_refused: bool = False
    refusal_reason: str | None = None
    error_code: str | None = None


class EvalRecord(BaseModel):
    """평가 실행 및 비교 기록 스키마."""

    model_config = ConfigDict(extra="ignore")

    sample_id: str
    question: str
    expected_refused: bool = False
    actual_refused: bool = False
    model_mode: ModelMode
    model_name: str
    answer: str
    citation_count: int = 0
    used_mcp: bool = False
    fallback_used: bool = False
    latency_ms: float = 0.0
    format_valid: bool = True
    notes: str = ""
