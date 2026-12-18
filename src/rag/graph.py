from __future__ import annotations

import json
import re
import time
from typing import Any, Callable, Literal

from config.settings import Settings, get_settings
from src.mcp_server.tools import search_documents_tool
from src.rag.llm import LLMClientProtocol, build_llm_client
from src.rag.mcp_client import MCPClientWrapper
from src.rag.prompts import (
    DEFAULT_REFUSAL_MESSAGE,
    EVIDENCE_GRADING_PROMPT,
    OUT_OF_DOMAIN_MESSAGE,
    QUERY_REWRITE_PROMPT,
    SYSTEM_GROUNDED_QA_PROMPT,
    USER_GROUNDED_QA_TEMPLATE,
    format_context_blocks,
)
from src.rag.schemas import (
    Citation,
    GraphState,
    ModelMode,
    QAResponse,
    RetrievedChunk,
    UserQuery,
)
from src.services.protocol_lookup import (
    assess_triage,
    build_suggested_followups,
    format_protocol_summary_for_prompt,
    has_explicit_medical_context,
    has_figurative_ood_signal,
    lookup_protocols,
    needs_llm_dialect_normalization,
    normalize_field_query,
)
from src.utils.exceptions import (
    ConfigurationError,
    InsufficientEvidenceError,
    ModelInferenceError,
    ProjectError,
    resolve_fallback_message,
)
from src.utils.logger import get_logger

logger = get_logger(__name__)

ProgressCallback = Callable[[str, str], None]
TokenCallback = Callable[[str], None]
TriageCallback = Callable[[dict[str, Any]], None]

# 고신뢰 유사도 이상이면 LLM 근거 판정을 생략하고 즉시 통과 (레이턴시 최적화)
FAST_GUARD_PASS_SCORE = 0.60
# OpenAI text-embedding-3-* 계열은 코사인 유사도 분포가 다소 좁아(구어체 유효 매칭 0.35~0.62)
# 정형 프로토콜 매칭 + 어휘 일치가 확인된 경우에 한해 보정 임계값을 적용한다.
FAST_GUARD_PASS_SCORE_OPENAI = 0.35


def _resolve_fast_guard_threshold(settings: Settings) -> float:
    model = (settings.llm.embedding_model or "").strip().lower()
    if model.startswith("text-embedding-") or model.startswith("openai/"):
        return FAST_GUARD_PASS_SCORE_OPENAI
    return FAST_GUARD_PASS_SCORE


def _emit_token(callback: TokenCallback | None, delta: str) -> None:
    if callback is not None and delta:
        try:
            callback(delta)
        except Exception:  # noqa: BLE001
            pass


def _emit_triage(callback: TriageCallback | None, payload: dict[str, Any]) -> None:
    if callback is not None:
        try:
            callback(payload)
        except Exception:  # noqa: BLE001
            pass


def _emit_progress(callback: ProgressCallback | None, stage: str, message: str) -> None:
    if callback is not None:
        try:
            callback(stage, message)
        except Exception:  # noqa: BLE001
            pass


def _resolve_model_mode(query: UserQuery, settings: Settings) -> tuple[ModelMode, str]:
    """요청 및 환경 설정에 따라 사용할 모델 모드(`base` | `fine_tuned`)와 모델명을 결정합니다."""
    mode: ModelMode = query.model_mode or ("fine_tuned" if settings.llm.use_fine_tuned else "base")
    model_name = settings.llm.active_llm_model if mode == "fine_tuned" else settings.llm.base_llm_model
    return mode, model_name


def _resolve_min_relevance_score(settings: Settings) -> float:
    if settings.retrieval.min_relevance_score is not None:
        return float(settings.retrieval.min_relevance_score)
    return float(settings.retrieval.similarity_threshold)


def _resolve_max_rewrite_loops(settings: Settings) -> int:
    return int(settings.retrieval.max_rewrite_loops)


def _build_local_mcp_fallback(
    settings: Settings,
    retriever: Any | None = None,
):
    """MCP 서버 장애 또는 비활성화 시 로컬 ChromaDB Retriever를 직접 조회하는 폴백 핸들러."""

    def _fallback(target: str, payload: dict[str, Any]) -> dict[str, Any]:
        if target != "search_documents":
            raise RuntimeError(f"지원하지 않는 로컬 폴백 대상입니다: {target}")
        return search_documents_tool(
            query=str(payload.get("query") or ""),
            top_k=payload.get("top_k"),
            source_type=payload.get("source_type"),
            doc_id=payload.get("doc_id"),
            doc_name=payload.get("doc_name"),
            situation=payload.get("situation"),
            settings=settings,
            retriever=retriever,
        )

    return _fallback


# 멀티턴 후속 질문·상태 변화 감지용 키워드
_CLARIFY_CONTENT_HINTS = (
    "알려주시겠어요?",
    "확인해 알려주시겠어요?",
    "아래 사항을 알려주시겠어요?",
    "아래 2가지를 알려주시겠어요?",
    "여부**를 알려주세요.",
    "확인해 알려주세요.",
    "있는지 알려주세요.",
    "있는지** 알려주세요.",
    "부러졌는지** 알려주세요.",
    "찔렸는지** 알려주세요.",
    "얼었는지(동상)** 알려주세요.",
    "파래지는지** 알려주세요.",
    "아래 증상을 눌러주세요.",
)

_FOLLOWUP_CONTINUATION_CUES = (
    "그 다음",
    "그다음",
    "그 후",
    "그후",
    "그럼",
    "그러면",
    "그런데",
    "주의할",
    "주의사항",
    "금기",
    "하지 말",
    "안 되는",
    "해도 되",
    "해도 돼",
    "도 되",
    "도 돼",
    "되나요",
    "될까요",
    "면 안",
    "먹여도",
    "마셔도",
    "발라도",
    "대도 되",
    "병원은 언제",
    "응급실은 언제",
    "언제 병원",
    "119를 불러",
    "119 불러",
    "자세히",
    "더 알려",
    "계속 ",
    "아직도",
    "점점",
    "저상태",
    "저 상태",
    "이 상태",
    "이상태",
    "이거",
    "이게",
    "이렇게",
    "쏟고",
    "묻고",
    "때문에",
    "더 심해",
    "더 붓",
    "더 부어",
    "악화",
)

# 의식은 유지되나 호흡곤란·부종 등 진행성 악화 보고(직전 응급 맥락 유지, CPR 강제 전환 금지)
_SYMPTOM_WORSENING_FOLLOWUP_CUES = (
    "점점",
    "숨 쉬기 힘들",
    "숨쉬기 힘들",
    "숨이 차",
    "숨이 가쁘",
    "호흡이 힘들",
    "호흡곤란",
    "더 심해",
    "더 붓",
    "더 부어",
    "악화",
    "어지러워",
    "토할 것",
    "저상태",
    "저 상태",
)

_DETERIORATION_ESCALATION_CUES = (
    "의식을 잃",
    "의식이 없",
    "의식이 흐려",
    "반응이 없",
    "숨을 안",
    "숨이 멈",
    "호흡이 없",
    "호흡이 멈",
    "숨을 못 쉬",
    "입술이 파래",
    "청색증",
    "갑자기 경련",
    "갑자기 발작",
    "갑자기 쓰러",
)


def _find_recent_user_and_assistant(
    chat_history: list[dict[str, Any]],
) -> tuple[str | None, dict[str, Any] | None]:
    """최근 대화 이력에서 직전 assistant 응답과 그 바로 앞의 유효 user 질문을 찾습니다."""
    if not chat_history:
        return None, None
    last_assistant: dict[str, Any] | None = None
    last_user: str | None = None

    for idx in range(len(chat_history) - 1, -1, -1):
        turn = chat_history[idx]
        role = str(turn.get("role") or "").lower()
        content = str(turn.get("content") or "").strip()
        if not content:
            continue
        if role == "assistant" and last_assistant is None:
            last_assistant = turn
        elif role == "user":
            # 직전 assistant가 ood_block/refuse가 아닌 유효 응급 턴의 user 질문 탐색
            last_user = content
            break
    return last_user, last_assistant


def _extract_prev_emergency_state(
    chat_history: list[dict[str, Any]],
    *,
    patient_context: dict[str, Any],
) -> tuple[bool, set[str]]:
    """직전 유효 응급 턴의 119 발동 여부와 탐지된 상황 집합을 추출합니다(OOD 턴은 무시)."""
    prev_user_q, last_assistant = _find_recent_user_and_assistant(chat_history)
    if not prev_user_q and not last_assistant:
        return False, set()
    if last_assistant and str(last_assistant.get("route_taken") or "").lower() == "ood_block":
        return False, set()

    prev_call_119 = False
    prev_sits: set[str] = set()

    if last_assistant:
        if last_assistant.get("call_119") is True or str(last_assistant.get("emergency_level") or "") == "critical_119":
            prev_call_119 = True
        raw_sits = last_assistant.get("detected_situations")
        if isinstance(raw_sits, list):
            prev_sits.update(str(s).strip().lower() for s in raw_sits if str(s).strip())

    # 테스트 등에서 메타데이터 없이 role/content만 전달된 경우 직전 user 질문 트리아지로 보완
    if prev_user_q and (not prev_sits or not prev_call_119):
        prev_triage = assess_triage(prev_user_q, patient_context=patient_context)
        if not prev_triage.is_ood:
            if not prev_sits:
                prev_sits.update(str(s).strip().lower() for s in prev_triage.detected_situations if str(s).strip())
            if prev_triage.call_119 or prev_triage.emergency_level == "critical_119":
                prev_call_119 = True

    return prev_call_119, prev_sits


def _is_clarify_assistant_turn(turn: dict[str, Any] | None) -> bool:
    if not turn:
        return False
    if str(turn.get("route_taken") or "").lower() == "clarify":
        return True
    content = str(turn.get("content") or "")
    return any(hint in content for hint in _CLARIFY_CONTENT_HINTS)


def _resolve_multiturn_query(
    raw_question: str,
    *,
    chat_history: list[dict[str, Any]],
    patient_context: dict[str, Any],
) -> tuple[str, str, bool]:
    """멀티턴 이력(되묻기 후속 답변·후속 질문·상태 악화 전환)을 반영해 트리아지/검색용 질의를 조립합니다.

    Returns:
        (effective_query, merge_mode, escalated_deterioration)
    """
    if not chat_history:
        return raw_question, "standalone", False

    current_triage = assess_triage(raw_question, patient_context=patient_context)
    if current_triage.is_ood:
        return raw_question, "standalone", False

    prev_user_q, last_assistant = _find_recent_user_and_assistant(chat_history)
    if not prev_user_q:
        return raw_question, "standalone", False

    # 직전 턴이 OOD 차단이었다면 맥락을 이어받지 않는다
    if last_assistant and str(last_assistant.get("route_taken") or "").lower() == "ood_block":
        return raw_question, "standalone", False

    prev_triage = assess_triage(prev_user_q, patient_context=patient_context)
    if prev_triage.is_ood:
        return raw_question, "standalone", False

    norm_cur = raw_question.lower()
    is_deterioration = any(cue in norm_cur for cue in _DETERIORATION_ESCALATION_CUES)

    # 1) 직전 턴이 되묻기(clarify)였을 때: 후속 답변을 원질문과 자동 병합
    if _is_clarify_assistant_turn(last_assistant):
        # 사용자가 완전히 다른 새로운 응급 주제로 전환한 경우는 병합하지 않음
        prev_sits = set(prev_triage.detected_situations)
        cur_sits = set(current_triage.detected_situations)
        if cur_sits and prev_sits and not (cur_sits & prev_sits) and not is_deterioration:
            return raw_question, "standalone", False
        merged = f"{prev_user_q} ({raw_question})"
        return merged, "clarify_merge", is_deterioration

    prev_is_active_emergency = bool(
        prev_triage.detected_situations
        or prev_triage.red_flags
        or (last_assistant and str(last_assistant.get("route_taken") or "").lower() == "rag")
    )

    # 2) 기존 응급 대화 중 상태 악화(의식 소실·무호흡·청색증 등) 보고 -> 맥락 유지 + 119/CPR 전환
    if is_deterioration and prev_is_active_emergency:
        merged = f"{prev_user_q} 도중 상태 악화: {raw_question}"
        return merged, "escalation_merge", True

    # 3) 기존 응급 대화 중 진행성 증상 악화("점점 숨 쉬기 힘들어하는거 같아", "더 부어요") 보고:
    #    독립된 새 질환(detected_situations)으로 바뀌지 않았고 심정지/무의식 전환이 아니면
    #    red_flags(예: RF-12 호흡곤란)가 잡히더라도 직전 응급 맥락(아나필락시스·천식 등)을 유지해 병합한다.
    if not current_triage.detected_situations and prev_is_active_emergency:
        if any(cue in norm_cur for cue in _SYMPTOM_WORSENING_FOLLOWUP_CUES):
            merged = f"{prev_user_q} — 증상 악화 보고: {raw_question}"
            return merged, "followup_merge", False

    # 4) 현재 질문에 독립된 응급 주제가 없고, 후속 질문 표현("그 다음엔", "주의할 점은")이 있는 경우
    if not current_triage.detected_situations and not current_triage.red_flags:
        if prev_is_active_emergency and any(cue in norm_cur for cue in _FOLLOWUP_CONTINUATION_CUES):
            merged = f"{prev_user_q} — 후속 질문: {raw_question}"
            return merged, "followup_merge", False

    return raw_question, "standalone", False


_DIALECT_NORMALIZE_SYSTEM_PROMPT = (
    "당신은 한국어 응급처치 질의 정규화기입니다. "
    "사투리·급한 오타·자모 깨짐·패닉 구어를 간결한 표준 한국어 응급 증상 문장으로만 바꾸세요. "
    "비유·농담·일상 비의료 질문이면 is_medical을 false로 반환하세요. "
    '반드시 JSON만 출력하세요: {"is_medical": true, "normalized": "표준 한국어 문장"}'
)


def _normalize_dialect_with_llm(
    query: str,
    llm_client: LLMClientProtocol,
) -> str | None:
    """0ms 규칙에 걸리지 않은 희귀 사투리·자모 깨짐 질의만 조건부로 표준 한국어로 보정합니다."""
    try:
        raw = llm_client.complete(
            _DIALECT_NORMALIZE_SYSTEM_PROMPT,
            f"원문: {query}",
        )
    except Exception:  # noqa: BLE001
        return None
    if not raw or "{" not in raw:
        return None
    try:
        start = raw.find("{")
        end = raw.rfind("}")
        if start < 0 or end <= start:
            return None
        parsed = json.loads(raw[start : end + 1])
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(parsed, dict) or parsed.get("is_medical") is not True:
        return None
    repaired = " ".join(str(parsed.get("normalized") or "").split()).strip()
    if len(repaired) < 3:
        return None
    return repaired


def normalize_query_node(
    state: GraphState,
    *,
    llm_client: LLMClientProtocol | None = None,
    enable_llm_grading: bool = True,
    progress_callback: ProgressCallback | None = None,
    triage_callback: TriageCallback | None = None,
) -> dict[str, Any]:
    """사용자 질의 정규화, 멀티턴 문맥 병합 및 119 레드플래그·OOD·모호 조건 선분류(Triage)를 수행합니다."""
    _emit_progress(progress_callback, "triage", "질문 정규화 및 응급도·안전 기준 선분류 중...")
    raw_normalized = " ".join((state.question or "").split()).strip()
    normalized, merge_mode, escalated = _resolve_multiturn_query(
        raw_normalized,
        chat_history=state.chat_history,
        patient_context=state.patient_context,
    )
    field_repaired = normalize_field_query(normalized)
    field_repaired_applied = bool(field_repaired and field_repaired != normalized)
    if field_repaired_applied:
        normalized = field_repaired

    assessment = assess_triage(normalized, patient_context=state.patient_context)

    trace = list(state.trace_steps)
    if field_repaired_applied:
        trace.append("norm_rule(repaired=True)")

    # 0ms 규칙으로 미매칭된 희귀 사투리·자모 깨짐 입력에 한해 조건부 경량 LLM 표준화 폴백
    if (
        enable_llm_grading
        and llm_client is not None
        and not assessment.is_ood
        and assessment.clarification is None
        and not assessment.matched_protocols
        and not assessment.red_flags
        and not has_figurative_ood_signal(normalized)
        and needs_llm_dialect_normalization(normalized)
    ):
        llm_repaired = _normalize_dialect_with_llm(normalized, llm_client)
        if llm_repaired and llm_repaired != normalized:
            re_assessment = assess_triage(llm_repaired, patient_context=state.patient_context)
            if not re_assessment.is_ood:
                normalized = llm_repaired
                assessment = re_assessment
                trace.append("norm_llm(repaired=True)")

    # 되묻기 후속 답변이거나 진행 중 응급 상황의 상태 악화(의식 소실·무호흡 등)에서는
    # 불필요한 재되묻기 루프를 차단하고 즉시 처치/119 안내로 진행한다.
    clarification = assessment.clarification
    call_119 = assessment.call_119
    emergency_level = assessment.emergency_level
    detected_situations = list(assessment.detected_situations)
    matched_protocols = list(assessment.matched_protocols)
    red_flags = list(assessment.red_flags)

    if escalated:
        clarification = None
        call_119 = True
        emergency_level = "critical_119"
        # 의식 소실/무호흡 전환 시 심폐소생술(EXT-01) 근거와 정형 프로토콜도 함께 주입
        if "cpr" not in detected_situations:
            detected_situations.append("cpr")
        if not any(p.get("situation") == "cpr" for p in matched_protocols):
            matched_protocols.extend(lookup_protocols(situation="cpr"))
    elif merge_mode == "clarify_merge" and clarification is not None:
        # 직전 되묻기에 사용자가 추가 정보를 답했다면 무한 되묻기 방지
        clarification = None

    # 동일 응급 에피소드 후속 턴의 Sticky 119 유지 (ADR-40):
    # 직전 유효 턴이 critical_119였을 때, 완전히 다른 독립 주제로 전환된 경우가 아니라면
    # 후속 확인 질문("지혈 후 세척법", "회복 자세", "물 먹여도 되나")에서 등급이 urgent/standard로 뚝 떨어지지 않도록 유지한다.
    if not assessment.is_ood and state.chat_history:
        prev_call_119, prev_sits = _extract_prev_emergency_state(
            state.chat_history,
            patient_context=state.patient_context,
        )
        prev_core_sits = prev_sits - {"panic_rescue"}
        cur_core_sits = {s.strip().lower() for s in detected_situations if s.strip()} - {"panic_rescue"}
        is_new_disjoint_topic = bool(
            prev_core_sits
            and cur_core_sits
            and not (cur_core_sits & prev_core_sits)
            and merge_mode == "standalone"
            and not escalated
        )
        if prev_call_119 and not is_new_disjoint_topic:
            if not call_119 or emergency_level != "critical_119":
                call_119 = True
                emergency_level = "critical_119"
                trace.append("sticky_119(inherited=True)")
            if not cur_core_sits and prev_core_sits:
                for sit in sorted(prev_core_sits):
                    if sit not in detected_situations:
                        detected_situations.append(sit)

    contras: list[str] = []
    for proto in matched_protocols[:2]:
        for item in proto.get("contraindications") or []:
            if item not in contras:
                contras.append(str(item))

    red_flag_labels = [f"{rf.name}: {rf.priority_action}" for rf in red_flags]
    if escalated and not red_flag_labels:
        red_flag_labels.append(
            "응급 상황 중 상태 악화(의식 저하·호흡 이상): 즉시 119에 신고하고 반응·정상 호흡을 확인해 호흡이 없으면 심폐소생술을 시작하세요."
        )

    clarify_msg = ""
    if clarification is not None:
        clarify_msg = (
            f"{clarification.question}\n\n"
            f"{clarification.immediate_safety_note}"
        ).strip()

    trace.append(
        f"triage(level={emergency_level}, ood={assessment.is_ood}, "
        f"clarify={clarification is not None}, protocols={len(matched_protocols)}, "
        f"mt={merge_mode})"
    )

    if not assessment.is_ood and clarification is None:
        # 비유적 OOD 의심 문맥이면서 명시적 의료 단서가 없을 때는 성급한 119 배너 선표시를 보류하고
        # llm_guard 검증 이후 최종 응답에서 확정한다 (실제 신체 위급 단서가 있으면 0.02초 선표시 유지).
        suppress_premature_triage = (
            has_figurative_ood_signal(normalized)
            and not has_explicit_medical_context(normalized)
        )
        if not suppress_premature_triage:
            _emit_triage(
                triage_callback,
                {
                    "emergency_level": emergency_level,
                    "call_119": call_119,
                    "red_flags": red_flag_labels,
                    "detected_situations": detected_situations,
                    "merge_mode": merge_mode,
                },
            )

    return {
        "normalized_question": normalized,
        "multiturn_mode": merge_mode,
        "is_ood": assessment.is_ood,
        "ood_reason": assessment.ood_reason,
        "emergency_level": emergency_level,
        "call_119": call_119,
        "needs_clarification": clarification is not None,
        "clarification_message": clarify_msg,
        "red_flags": red_flag_labels,
        "matched_protocols": matched_protocols,
        "detected_situations": detected_situations,
        "contraindications": contras,
        "warnings": list(state.warnings),
        "trace_steps": trace,
    }


def route_entry_intent(state: GraphState) -> Literal["ood", "clarify", "retrieve"]:
    """선분류 결과에 따라 OOD 즉시 차단, 모호 조건 되묻기, 공식 문서 검색으로 분기합니다."""
    if state.is_ood:
        return "ood"
    if state.needs_clarification:
        return "clarify"
    return "retrieve"


def ask_clarify_node(
    state: GraphState,
    *,
    progress_callback: ProgressCallback | None = None,
) -> dict[str, Any]:
    """연령·의식·원인 등 핵심 조건이 빠진 응급 상황 보고에 즉시 되묻기 응답을 반환합니다."""
    _emit_progress(progress_callback, "clarify", "정확한 처치 구분을 위해 핵심 조건 확인 질문 생성 중...")
    trace = list(state.trace_steps)
    trace.append("ask_clarify")
    return {
        "answer": state.clarification_message
        or "정확한 응급처치 안내를 위해 환자의 연령, 의식 및 호흡 상태를 알려주세요.",
        "is_refused": False,
        "refusal_reason": None,
        "needs_clarification": True,
        "route_taken": "clarify",
        "citations": [],
        "trace_steps": trace,
    }


def retrieve_documents_node(
    state: GraphState,
    *,
    settings: Settings | None = None,
    mcp_client: MCPClientWrapper | None = None,
    retriever: Any | None = None,
    top_k: int | None = None,
    progress_callback: ProgressCallback | None = None,
) -> dict[str, Any]:
    """MCP Tool(실패 시 로컬 ChromaDB 폴백)을 통해 응급처치 공식 문서를 조회합니다."""
    _emit_progress(progress_callback, "retrieve", "MCP/ChromaDB에서 공식 응급처치 근거 검색 중...")
    cfg = settings or get_settings()
    if mcp_client is not None:
        client = mcp_client
    else:
        client = MCPClientWrapper(
            config=cfg.mcp,
            fallback_fn=_build_local_mcp_fallback(cfg, retriever=retriever),
        )

    # normalize_query_node에서 멀티턴(되묻기 병합·후속 질문·상태 악화)이 이미 normalized_question에 반영됨
    search_query = state.rewritten_question or state.normalized_question or state.question

    effective_top_k = top_k or cfg.retrieval.retrieval_top_k

    warnings = list(state.warnings)
    used_mcp = state.used_mcp
    fallback_used = state.fallback_used
    chunks: list[RetrievedChunk] = []
    seen_chunk_ids: set[str] = set()

    def _append_raw_chunks(raw_items: list[Any], prefix: str = "mcp") -> None:
        for idx, item in enumerate(raw_items):
            if isinstance(item, dict) and item.get("text"):
                cid = str(item.get("chunk_id") or f"{prefix}_{idx}")
                if cid in seen_chunk_ids:
                    continue
                seen_chunk_ids.add(cid)
                raw_source = str(item.get("source_type") or "mcp").lower()
                source_type = (
                    raw_source if raw_source in {"internal", "external", "mcp", "unknown"} else "unknown"
                )
                chunks.append(
                    RetrievedChunk(
                        chunk_id=cid,
                        text=str(item["text"]),
                        doc_name=str(item.get("doc_name") or "mcp_source"),
                        source_type=source_type,  # type: ignore[arg-type]
                        page=item.get("page"),
                        score=float(item.get("score") or 0.0),
                        metadata=item.get("metadata") if isinstance(item.get("metadata"), dict) else {},
                    )
                )

    mcp_res = client.call_tool(
        "search_documents",
        {"query": search_query, "top_k": effective_top_k},
    )
    if mcp_res.source == "fallback":
        fallback_used = True
    if mcp_res.success and isinstance(mcp_res.data, dict):
        used_mcp = mcp_res.source == "mcp"
        if mcp_res.source != "mcp" and mcp_res.message:
            warnings.append(mcp_res.message)
        _append_raw_chunks(mcp_res.data.get("chunks") or [], prefix="mcp")
    else:
        used_mcp = False
        if mcp_res.message:
            warnings.append(mcp_res.message)

    # 동시 복합 위급 증상(예: 무호흡 + 대량출혈처럼 단일 턴에 프로토콜 2개 이상 동시 탐지)은
    # 단일 문장 임베딩이 희석되므로 각 탐지 상황별로 공식 근거 청크를 보강 검색해 병합한다.
    if len(state.matched_protocols) >= 2 and state.multiturn_mode == "standalone":
        for proto in state.matched_protocols[:3]:
            sit = str(proto.get("situation") or "").strip()
            title = str(proto.get("title") or sit).strip()
            if not sit:
                continue
            sub_res = client.call_tool(
                "search_documents",
                {"query": f"{title} 응급처치", "top_k": 3, "situation": sit},
            )
            if sub_res.success and isinstance(sub_res.data, dict):
                _append_raw_chunks(sub_res.data.get("chunks") or [], prefix=f"sub_{sit}")

    trace = list(state.trace_steps)
    trace.append(f"retrieve(hits={len(chunks)}, mcp={used_mcp}, fallback={fallback_used})")

    return {
        "retrieved_chunks": chunks,
        "used_mcp": used_mcp,
        "fallback_used": fallback_used,
        "warnings": warnings,
        "trace_steps": trace,
    }


def _parse_grading_json(raw_text: str) -> dict[str, Any] | None:
    cleaned = raw_text.strip()
    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        return None


def grade_evidence_node(
    state: GraphState,
    *,
    settings: Settings | None = None,
    llm_client: LLMClientProtocol | None = None,
    enable_llm_grading: bool = True,
    progress_callback: ProgressCallback | None = None,
) -> dict[str, Any]:
    """검색된 청크의 근거 충분성을 평가합니다(하이브리드 RRF 순위 보존 + 고신뢰 고속 통과 + 중신뢰 LLM 검증)."""
    _emit_progress(progress_callback, "grade", "검색된 공식 근거 관련성 및 안전성 검증 중...")
    cfg = settings or get_settings()
    threshold = _resolve_min_relevance_score(cfg)
    max_evidence = (
        max(cfg.retrieval.rerank_top_k, 6)
        if len(state.matched_protocols) >= 2
        else cfg.retrieval.rerank_top_k
    )

    scored = [c for c in state.retrieved_chunks if c.score >= threshold]
    # 하이브리드 RRF 점수가 있으면 RRF 순위를 보존하고, 없으면 dense cosine 점수로 정렬
    scored.sort(
        key=lambda c: (
            float(c.metadata.get("rrf_score", 0.0)),
            c.score,
        ),
        reverse=True,
    )
    relevant = scored[:max_evidence]
    sufficient = len(relevant) > 0
    top_score = max((c.score for c in relevant), default=0.0)
    top_lex = max((float(c.metadata.get("lexical_overlap", 0.0)) for c in relevant), default=0.0)
    has_hybrid_meta = any("lexical_overlap" in c.metadata for c in relevant)

    fast_threshold = _resolve_fast_guard_threshold(cfg)
    effective_question = state.normalized_question or state.question
    # 비유·일상 문맥 의심 단서가 섞여 있으면(심폐소생술·화상 같은 의료 단어가 함께 등장해도)
    # 1단계 규칙에서 오차단하지 않는 대신, 2단계 llm_guard를 반드시 거쳐 실제 신체 응급과 비유를 정밀 구분한다.
    figurative_suspect = has_figurative_ood_signal(effective_question)
    # 1) 기본 고신뢰(>= 0.60) + (정형 프로토콜 OR 어휘 일치 >= 0.25 OR 테스트 스텁)
    # 2) OpenAI 임베딩 보정 구간(>= 0.35): 정형 프로토콜 매칭 + 어휘 일치(>= 0.15)가 모두 확인된 경우만 고속 통과
    #    (미보유 응급주제 및 비유적 OOD 의심 문맥은 반드시 엄격 LLM 검증을 거친다.)
    can_fast_pass = (
        sufficient
        and not figurative_suspect
        and (
            (
                top_score >= FAST_GUARD_PASS_SCORE
                and (bool(state.matched_protocols) or top_lex >= 0.25 or not has_hybrid_meta)
            )
            or (
                fast_threshold < FAST_GUARD_PASS_SCORE
                and top_score >= fast_threshold
                and bool(state.matched_protocols)
                and (top_lex >= 0.15 or not has_hybrid_meta)
            )
        )
    )
    guard_mode = "fast_pass" if can_fast_pass else "score"

    rewrite_count_out = state.rewrite_count
    is_ood_out = state.is_ood
    ood_reason_out = state.ood_reason
    call_119_out = state.call_119
    emergency_level_out = state.emergency_level
    red_flags_out = list(state.red_flags)

    # 검색 결과가 비어 있더라도 비유적 OOD 의심 질의라면 LLM에게 OOD 여부를 한 번 확인받아
    # 근거 부족(refuse) 대신 정확한 도메인 외 안내(ood_block)로 분류한다.
    should_run_llm_guard = (
        enable_llm_grading
        and llm_client is not None
        and ((sufficient and not can_fast_pass) or (not sufficient and figurative_suspect))
    )
    if should_run_llm_guard:
        guard_mode = "llm_guard"
        try:
            prompt = EVIDENCE_GRADING_PROMPT.format(
                question=effective_question,
                chunks=format_context_blocks(relevant),
            )
            raw = llm_client.complete(
                "당신은 응급처치 질문의 실제 의료 여부(비유 OOD 판별 포함)와 검색 근거 관련성을 JSON으로 엄격히 판정하는 검증기입니다.",
                prompt,
            )
            parsed = _parse_grading_json(raw)
            if parsed is not None:
                if parsed.get("is_ood") is True:
                    is_ood_out = True
                    ood_reason_out = str(parsed.get("reason") or "비유적·비의료적 질의로 판정됨")
                    sufficient = False
                    relevant = []
                    call_119_out = False
                    emergency_level_out = "standard"
                    red_flags_out = []
                    rewrite_count_out = max(rewrite_count_out, _resolve_max_rewrite_loops(cfg))
                elif isinstance(parsed.get("sufficient"), bool):
                    if not parsed["sufficient"]:
                        # 실제 119 위급 상황 또는 2개 이상 공식 정형 프로토콜이 매칭된 복합 증상(예: 화상+골절, 무호흡+대량출혈)은
                        # 근거 부족 오거절 대신 공식 정형 프로토콜 + 검색 근거로 안전하게 안내한다.
                        if (
                            bool(state.matched_protocols)
                            and (state.call_119 or len(state.matched_protocols) >= 2)
                            and not figurative_suspect
                            and bool(scored)
                        ):
                            guard_mode = "protocol_safety_fallback"
                            relevant = scored[:max_evidence]
                            sufficient = True
                        else:
                            sufficient = False
                            relevant = []
                            # 등록된 정형 프로토콜에도 해당하지 않는 미보유 주제(독사·해파리·치통 등)는
                            # 불필요한 재작성 루프를 생략하고 즉시 안전 거절로 전환
                            if not state.matched_protocols:
                                rewrite_count_out = max(rewrite_count_out, _resolve_max_rewrite_loops(cfg))
                    else:
                        ids = parsed.get("relevant_chunk_ids")
                        if isinstance(ids, list) and ids:
                            id_set = {str(x) for x in ids}
                            filtered = [c for c in relevant if c.chunk_id in id_set]
                            if filtered:
                                relevant = filtered
                        sufficient = len(relevant) > 0
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM 기반 근거 평가 실패(유사도 기준 유지): %s", exc)

    trace = list(state.trace_steps)
    trace.append(
        f"grade(mode={guard_mode}, relevant={len(relevant)}, top={top_score:.2f}, "
        f"lex={top_lex:.2f}, ood={is_ood_out}, sufficient={sufficient})"
    )

    return {
        "is_ood": is_ood_out,
        "ood_reason": ood_reason_out,
        "call_119": call_119_out,
        "emergency_level": emergency_level_out,
        "red_flags": red_flags_out,
        "relevant_chunks": relevant,
        "has_sufficient_evidence": sufficient,
        "rewrite_count": rewrite_count_out,
        "trace_steps": trace,
    }


def rewrite_query_node(
    state: GraphState,
    *,
    settings: Settings | None = None,
    llm_client: LLMClientProtocol | None = None,
    progress_callback: ProgressCallback | None = None,
) -> dict[str, Any]:
    """근거 부족 시 `max_rewrite_loops` 한도 내에서 응급처치 검색 질의를 재작성합니다."""
    _emit_progress(progress_callback, "rewrite", "검색 재현율 향상을 위해 질의 재작성 중...")
    cfg = settings or get_settings()
    next_count = state.rewrite_count + 1
    base_q = state.normalized_question or state.question
    previous_q = state.rewritten_question or base_q
    rewritten = f"{base_q} 응급처치 증상 대처 119"

    if llm_client is not None:
        try:
            prompt = QUERY_REWRITE_PROMPT.format(
                question=base_q,
                previous_query=previous_q,
                reason="검색된 청크 중 관련성 기준을 충족하는 근거가 부족함",
            )
            candidate = llm_client.complete(
                "당신은 한국어 응급처치 검색 쿼리를 최적화하는 도우미입니다.",
                prompt,
            ).strip()
            candidate = candidate.splitlines()[0].strip().strip('"').strip("'")
            if candidate:
                rewritten = candidate
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM 쿼리 재작성 실패(규칙 기반 재작성 사용): %s", exc)

    logger.info(
        "쿼리 재작성 수행: attempt=%d/%d",
        next_count,
        _resolve_max_rewrite_loops(cfg),
    )
    trace = list(state.trace_steps)
    trace.append(f"rewrite(attempt={next_count})")
    return {
        "rewritten_question": rewritten,
        "rewrite_count": next_count,
        "trace_steps": trace,
    }


def refuse_answer_node(
    state: GraphState,
    *,
    progress_callback: ProgressCallback | None = None,
) -> dict[str, Any]:
    """도메인 외(OOD) 또는 근거 부족 시 추측 없이 안전한 거절 응답을 반환합니다."""
    _emit_progress(progress_callback, "refuse", "안전 정책에 따라 거절/폴백 응답 생성 중...")
    trace = list(state.trace_steps)

    if state.is_ood:
        trace.append("refuse(OUT_OF_SCOPE)")
        return {
            "is_refused": True,
            "refusal_reason": "OUT_OF_SCOPE",
            "route_taken": "ood_block",
            "answer": OUT_OF_DOMAIN_MESSAGE,
            "citations": [],
            "trace_steps": trace,
        }

    exc = InsufficientEvidenceError(
        message="검색된 근거 청크가 충분하지 않아 답변을 거절합니다.",
        user_message=DEFAULT_REFUSAL_MESSAGE,
    )
    trace.append("refuse(INSUFFICIENT_EVIDENCE)")
    return {
        "is_refused": True,
        "refusal_reason": exc.code,
        "route_taken": "refuse",
        "answer": exc.user_message,
        "citations": [],
        "trace_steps": trace,
    }


def _build_extra_prompt_context(state: GraphState) -> str:
    """트리아지 판정·정형 프로토콜·레드플래그·세션 환자 컨텍스트·직전 대화 요약을 프롬프트 보조 블록으로 조립합니다."""
    blocks: list[str] = []

    if state.call_119:
        blocks.append(
            f"[현재 트리아지 판정]\n"
            f"emergency_level={state.emergency_level} | call_119=true — "
            "즉시 119 신고가 필요한 위급 상황입니다. 최우선으로 119 신고를 안내한 뒤 현장 응급처치를 제시하세요."
        )
    else:
        blocks.append(
            f"[현재 트리아지 판정]\n"
            f"emergency_level={state.emergency_level} | call_119=false — "
            "현재 보고된 증상만으로 단정적인 '지금 즉시 119에 신고하세요' 지시를 피하고, "
            "현장 초기 처치와 병원 진료 권고 및 '만약 ~가 동반된다면' 형태의 조건부 119 기준만 구분해 안내하세요."
        )

    if state.patient_context:
        # 이미 이전 대화가 있는 상태에서 완전히 다른 새 응급 주제(standalone)로 전환된 경우,
        # 첫 상담 시작(01-A)에서 체크했던 이전 사건의 '눈앞 관찰(notes)'이 새 주제/새 사진에 오염되지 않도록 제외한다.
        is_switched_standalone_topic = bool(state.chat_history) and state.multiturn_mode == "standalone"
        ctx_items = [
            f"{k}: {v}"
            for k, v in state.patient_context.items()
            if v and not (is_switched_standalone_topic and k == "notes")
        ]
        if ctx_items:
            blocks.append("[환자/상황 컨텍스트]\n" + " | ".join(ctx_items))

    # 독립된 새 응급 주제(multiturn_mode == "standalone")에서는 이전 턴의 다른 질환 맥락이
    # 프롬프트에 섞여 '호흡곤란·목 부종' 등 타 주제의 경고가 환각 주입되는 것을 원천 차단한다.
    if state.chat_history and state.multiturn_mode != "standalone":
        recent = state.chat_history[-4:]
        hist_lines = [
            f"- {t.get('role', 'user')}: {str(t.get('content', ''))[:160]}"
            for t in recent
            if str(t.get("content", "")).strip()
        ]
        if hist_lines:
            blocks.append(
                "[최근 대화 맥락 (주의: 이전 AI 응답의 '119 신고 기준/주의사항'을 환자에게 이미 발생한 증상으로 착각하지 말고, 사용자가 직접 보고한 증상만 사실로 간주하세요)]\n"
                + "\n".join(hist_lines)
            )

    if state.matched_protocols or state.red_flags:
        proto_text = format_protocol_summary_for_prompt(state.matched_protocols, [])
        rf_block = ""
        if state.red_flags:
            rf_block = "[탐지된 119 레드플래그]\n" + "\n".join(f"- {rf}" for rf in state.red_flags)
        merged = "\n\n".join(part for part in (rf_block, proto_text) if part)
        if merged:
            blocks.append(merged)

    if not blocks:
        return ""
    return "\n" + "\n\n".join(blocks) + "\n"


def _build_extractive_fallback_answer(
    state: GraphState,
    citations: list[Citation],
) -> str:
    """LLM 미연결 또는 일시 오류 시 정형 프로토콜과 검색된 공식 근거를 결합해 안내합니다."""
    question = state.normalized_question or state.question
    lines: list[str] = []

    if state.call_119:
        lines.append("### 즉시 확인 / 119 신고 안내")
        if state.red_flags:
            for rf in state.red_flags[:2]:
                lines.append(f"- **즉시 119 신고 필요:** {rf}")
        else:
            lines.append("- 위급한 응급상황에 해당할 수 있으므로 **즉시 119 신고**를 우선 고려하세요.")
        lines.append("")

    if state.matched_protocols:
        proto = state.matched_protocols[0]
        lines.append(f"### 단계별 응급처치 ({proto.get('title')})")
        for idx, step in enumerate(proto.get("steps") or [], start=1):
            lines.append(f"{idx}. {step}")
        lines.append("")

    if state.contraindications:
        lines.append("### 주의 및 금기사항")
        for item in state.contraindications[:4]:
            lines.append(f"- {item}")
        lines.append("")

    lines.append(f"### [{state.model_mode}] '{question}' 공식 문서 근거 발췌")
    for idx, cite in enumerate(citations[:3], start=1):
        page_part = f" ({cite.page})" if cite.page else ""
        lines.append(f"- [출처 {idx}] {cite.doc_name}{page_part}: {cite.snippet or ''}")

    lines.append("\n※ 실제 위급 상황(의식 저하, 무호흡, 대량 출혈 등)에서는 즉시 119에 신고하세요.")
    return "\n".join(lines)


def generate_answer_node(
    state: GraphState,
    *,
    settings: Settings | None = None,
    llm_client: LLMClientProtocol | None = None,
    progress_callback: ProgressCallback | None = None,
    token_callback: TokenCallback | None = None,
) -> dict[str, Any]:
    """확보된 근거 청크·정형 프로토콜과 OpenAI LLM으로 출처 기반 응급처치 답변을 생성합니다."""
    _emit_progress(progress_callback, "generate", "공식 근거와 안전 프로토콜을 종합해 답변 생성 중...")
    cfg = settings or get_settings()
    evidence = state.relevant_chunks or state.retrieved_chunks

    if not evidence:
        return refuse_answer_node(state, progress_callback=progress_callback)

    citations: list[Citation] = [chunk.to_citation() for chunk in evidence]
    warnings = list(state.warnings)
    fallback_used = state.fallback_used
    question_text = state.normalized_question or state.question
    trace = list(state.trace_steps)

    active_llm = llm_client
    if active_llm is None:
        active_llm = build_llm_client(cfg, model_name=state.model_name)

    if active_llm is not None:
        context_text = format_context_blocks(evidence)
        user_prompt = USER_GROUNDED_QA_TEMPLATE.format(
            question=question_text,
            extra_context=_build_extra_prompt_context(state),
            context=context_text,
        )
        try:
            if token_callback is not None and hasattr(active_llm, "stream_complete"):
                answer_text = active_llm.stream_complete(  # type: ignore[attr-defined]
                    SYSTEM_GROUNDED_QA_PROMPT,
                    user_prompt,
                    on_token=lambda d: _emit_token(token_callback, d),
                )
            else:
                answer_text = active_llm.complete(SYSTEM_GROUNDED_QA_PROMPT, user_prompt)
                _emit_token(token_callback, answer_text)
            trace.append(f"generate(llm={state.model_name})")
            return {
                "is_refused": False,
                "refusal_reason": None,
                "route_taken": "rag",
                "answer": answer_text,
                "citations": citations,
                "fallback_used": fallback_used,
                "warnings": warnings,
                "trace_steps": trace,
            }
        except (ConfigurationError, ModelInferenceError) as exc:
            logger.warning("LLM 답변 생성 실패(근거 요약 폴백 전환): %s", exc.message)
            warnings.append(exc.user_message)
            fallback_used = True
    else:
        if cfg.runtime.app_env != "test":
            warnings.append(
                "유효한 OPENAI_API_KEY가 설정되지 않아 정형 프로토콜 + 공식 근거 요약으로 응답합니다. "
                "(.env에 OPENAI_API_KEY를 설정하면 GPT 모델 답변이 생성됩니다.)"
            )
            fallback_used = True

    answer_text = _build_extractive_fallback_answer(state, citations)
    trace.append("generate(extractive_fallback)")
    return {
        "is_refused": False,
        "refusal_reason": None,
        "route_taken": "rag",
        "answer": answer_text,
        "citations": citations,
        "fallback_used": fallback_used,
        "warnings": warnings,
        "trace_steps": trace,
    }


def route_after_grading(
    state: GraphState,
    *,
    max_loops: int | None = None,
) -> Literal["generate", "rewrite", "refuse"]:
    """관련성 평가 결과와 재작성 횟수에 따라 다음 노드를 결정합니다."""
    limit = max_loops if max_loops is not None else _resolve_max_rewrite_loops(get_settings())
    if state.has_sufficient_evidence:
        return "generate"
    if state.rewrite_count < limit:
        return "rewrite"
    return "refuse"


def build_qa_graph(
    *,
    settings: Settings | None = None,
    mcp_client: MCPClientWrapper | None = None,
    llm_client: LLMClientProtocol | None = None,
    retriever: Any | None = None,
    top_k: int | None = None,
    enable_llm_grading: bool = True,
    progress_callback: ProgressCallback | None = None,
    token_callback: TokenCallback | None = None,
    triage_callback: TriageCallback | None = None,
) -> Any:
    """LangGraph 7노드 `StateGraph`를 구성해 컴파일된 그래프를 반환합니다."""
    from langgraph.graph import END, START, StateGraph

    cfg = settings or get_settings()
    max_loops = _resolve_max_rewrite_loops(cfg)

    graph = StateGraph(GraphState)
    graph.add_node(
        "normalize",
        lambda s: normalize_query_node(
            s,
            llm_client=llm_client,
            enable_llm_grading=enable_llm_grading,
            progress_callback=progress_callback,
            triage_callback=triage_callback,
        ),
    )
    graph.add_node(
        "ask_clarify",
        lambda s: ask_clarify_node(s, progress_callback=progress_callback),
    )
    graph.add_node(
        "retrieve",
        lambda s: retrieve_documents_node(
            s,
            settings=cfg,
            mcp_client=mcp_client,
            retriever=retriever,
            top_k=top_k,
            progress_callback=progress_callback,
        ),
    )
    graph.add_node(
        "grade",
        lambda s: grade_evidence_node(
            s,
            settings=cfg,
            llm_client=llm_client,
            enable_llm_grading=enable_llm_grading,
            progress_callback=progress_callback,
        ),
    )
    graph.add_node(
        "rewrite",
        lambda s: rewrite_query_node(
            s,
            settings=cfg,
            llm_client=llm_client,
            progress_callback=progress_callback,
        ),
    )
    graph.add_node(
        "generate",
        lambda s: generate_answer_node(
            s,
            settings=cfg,
            llm_client=llm_client,
            progress_callback=progress_callback,
            token_callback=token_callback,
        ),
    )
    graph.add_node(
        "refuse",
        lambda s: refuse_answer_node(s, progress_callback=progress_callback),
    )

    graph.add_edge(START, "normalize")
    graph.add_conditional_edges(
        "normalize",
        route_entry_intent,
        {
            "ood": "refuse",
            "clarify": "ask_clarify",
            "retrieve": "retrieve",
        },
    )
    graph.add_edge("ask_clarify", END)
    graph.add_edge("retrieve", "grade")
    graph.add_conditional_edges(
        "grade",
        lambda s: route_after_grading(s, max_loops=max_loops),
        {
            "generate": "generate",
            "rewrite": "rewrite",
            "refuse": "refuse",
        },
    )
    graph.add_edge("rewrite", "retrieve")
    graph.add_edge("generate", END)
    graph.add_edge("refuse", END)

    return graph.compile()


def _run_without_langgraph(
    initial_state: GraphState,
    settings: Settings,
    *,
    mcp_client: MCPClientWrapper | None = None,
    llm_client: LLMClientProtocol | None = None,
    retriever: Any | None = None,
    top_k: int | None = None,
    enable_llm_grading: bool = True,
    progress_callback: ProgressCallback | None = None,
    token_callback: TokenCallback | None = None,
    triage_callback: TriageCallback | None = None,
) -> GraphState:
    """`langgraph` 패키지 미설치 환경에서도 동일 분기로 실행하는 폴백 루프입니다."""
    state = initial_state.model_copy(
        update=normalize_query_node(
            initial_state,
            llm_client=llm_client,
            enable_llm_grading=enable_llm_grading,
            progress_callback=progress_callback,
            triage_callback=triage_callback,
        )
    )
    entry = route_entry_intent(state)
    if entry == "ood":
        return state.model_copy(update=refuse_answer_node(state, progress_callback=progress_callback))
    if entry == "clarify":
        return state.model_copy(update=ask_clarify_node(state, progress_callback=progress_callback))

    max_loops = _resolve_max_rewrite_loops(settings)
    while True:
        state = state.model_copy(
            update=retrieve_documents_node(
                state,
                settings=settings,
                mcp_client=mcp_client,
                retriever=retriever,
                top_k=top_k,
                progress_callback=progress_callback,
            )
        )
        state = state.model_copy(
            update=grade_evidence_node(
                state,
                settings=settings,
                llm_client=llm_client,
                enable_llm_grading=enable_llm_grading,
                progress_callback=progress_callback,
            )
        )

        decision = route_after_grading(state, max_loops=max_loops)
        if decision == "rewrite":
            state = state.model_copy(
                update=rewrite_query_node(
                    state,
                    settings=settings,
                    llm_client=llm_client,
                    progress_callback=progress_callback,
                )
            )
            continue
        if decision == "refuse":
            state = state.model_copy(
                update=refuse_answer_node(state, progress_callback=progress_callback)
            )
            break
        state = state.model_copy(
            update=generate_answer_node(
                state,
                settings=settings,
                llm_client=llm_client,
                progress_callback=progress_callback,
                token_callback=token_callback,
            )
        )
        break

    return state


def run_qa_graph(
    query: UserQuery,
    *,
    settings: Settings | None = None,
    mcp_client: MCPClientWrapper | None = None,
    llm_client: LLMClientProtocol | None = None,
    retriever: Any | None = None,
    enable_llm_grading: bool = True,
    progress_callback: ProgressCallback | None = None,
    token_callback: TokenCallback | None = None,
    triage_callback: TriageCallback | None = None,
) -> QAResponse:
    """질의응답 그래프를 실행하고 표준 `QAResponse`를 반환합니다."""
    cfg = settings or get_settings()
    mode, model_name = _resolve_model_mode(query, cfg)
    started = time.perf_counter()

    effective_llm = llm_client
    if effective_llm is None:
        effective_llm = build_llm_client(cfg, model_name=model_name)

    initial_state = GraphState(
        question=query.question,
        model_mode=mode,
        model_name=model_name,
        patient_context=dict(query.patient_context or {}),
        chat_history=list(query.chat_history or []),
    )

    try:
        try:
            compiled = build_qa_graph(
                settings=cfg,
                mcp_client=mcp_client,
                llm_client=effective_llm,
                retriever=retriever,
                top_k=query.top_k,
                enable_llm_grading=enable_llm_grading,
                progress_callback=progress_callback,
                token_callback=token_callback,
                triage_callback=triage_callback,
            )
            raw_final = compiled.invoke(initial_state)
            final_state = (
                raw_final
                if isinstance(raw_final, GraphState)
                else GraphState.model_validate(raw_final)
            )
        except ImportError:
            logger.warning("langgraph 패키지가 없어 순차 폴백 실행기로 동작합니다.")
            final_state = _run_without_langgraph(
                initial_state,
                cfg,
                mcp_client=mcp_client,
                llm_client=effective_llm,
                retriever=retriever,
                top_k=query.top_k,
                enable_llm_grading=enable_llm_grading,
                progress_callback=progress_callback,
                token_callback=token_callback,
                triage_callback=triage_callback,
            )

        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        answer_text = final_state.answer or resolve_fallback_message(
            InsufficientEvidenceError("빈 응답 생성")
        )
        suggested_followups = build_suggested_followups(
            final_state.detected_situations,
            is_ood=(final_state.route_taken == "ood_block" or final_state.is_ood),
            question=query.question,
            chat_history=final_state.chat_history,
        )
        return QAResponse(
            question=query.question,
            answer=answer_text,
            citations=final_state.citations,
            is_refused=final_state.is_refused,
            refusal_reason=final_state.refusal_reason,
            emergency_level=final_state.emergency_level,
            call_119=final_state.call_119,
            needs_clarification=final_state.needs_clarification,
            detected_situations=final_state.detected_situations,
            red_flags=final_state.red_flags,
            contraindications=final_state.contraindications,
            suggested_followups=suggested_followups,
            route_taken=final_state.route_taken,
            trace_steps=final_state.trace_steps,
            model_mode=final_state.model_mode,
            model_name=final_state.model_name,
            used_mcp=final_state.used_mcp,
            fallback_used=final_state.fallback_used,
            latency_ms=elapsed_ms,
            warnings=final_state.warnings,
        )

    except ProjectError as exc:
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        logger.error("RAG 그래프 실행 중 프로젝트 예외 [%s]: %s", exc.code, exc.message)
        return QAResponse(
            question=query.question,
            answer=resolve_fallback_message(exc),
            citations=[],
            is_refused=True,
            refusal_reason=exc.code,
            route_taken="refuse",
            model_mode=mode,
            model_name=model_name,
            used_mcp=False,
            fallback_used=True,
            latency_ms=elapsed_ms,
            warnings=[exc.user_message],
        )

    except Exception as exc:  # noqa: BLE001
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        logger.exception("RAG 그래프 실행 중 예상치 못한 오류: %s", exc)
        return QAResponse(
            question=query.question,
            answer=resolve_fallback_message(exc),
            citations=[],
            is_refused=True,
            refusal_reason="UNEXPECTED_ERROR",
            route_taken="refuse",
            model_mode=mode,
            model_name=model_name,
            used_mcp=False,
            fallback_used=True,
            latency_ms=elapsed_ms,
            warnings=["일시적인 시스템 오류가 발생했습니다."],
        )
