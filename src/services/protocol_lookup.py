from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
import json
from pathlib import Path
from typing import Any

from config.settings import PROJECT_ROOT
from src.utils.logger import get_logger

logger = get_logger(__name__)

DEFAULT_PROTOCOLS_PATH = PROJECT_ROOT / "data" / "raw" / "internal" / "emergency_protocols.json"


@dataclass(frozen=True)
class RedFlagMatch:
    """즉시 119 신고가 필요한 레드플래그 매칭 결과."""

    rule_id: str
    name: str
    matched_trigger: str
    priority_action: str
    source_doc_id: str
    source_doc: str


@dataclass(frozen=True)
class ClarificationPrompt:
    """처치가 갈리는 모호한 상황 보고에 대한 즉시 되묻기 결과."""

    rule_id: str
    situation: str
    question: str
    immediate_safety_note: str


@dataclass(frozen=True)
class TriageAssessment:
    """질의의 응급도·119 필요성·OOD·되묻기·매칭 프로토콜 종합 판정."""

    is_ood: bool = False
    ood_reason: str | None = None
    emergency_level: str = "standard"  # critical_119 | urgent | standard
    call_119: bool = False
    red_flags: list[RedFlagMatch] = field(default_factory=list)
    clarification: ClarificationPrompt | None = None
    matched_protocols: list[dict[str, Any]] = field(default_factory=list)
    detected_situations: list[str] = field(default_factory=list)


@lru_cache(maxsize=4)
def load_emergency_protocols(
    path: str | Path = DEFAULT_PROTOCOLS_PATH,
) -> dict[str, Any]:
    """정형 응급 프로토콜(`data/raw/internal/emergency_protocols.json`)을 로드합니다."""
    target = Path(path)
    if not target.is_absolute():
        target = PROJECT_ROOT / target
    if not target.exists():
        logger.warning("정형 응급 프로토콜 파일을 찾을 수 없습니다: %s", target)
        return {
            "red_flag_rules": [],
            "protocols": [],
            "clarification_rules": [],
            "ood_keywords": [],
            "domain_keywords": [],
        }
    return json.loads(target.read_text(encoding="utf-8"))


def _normalize_text(text: str) -> str:
    return " ".join((text or "").strip().lower().split())


def _compact_text(text: str) -> str:
    return _normalize_text(text).replace(" ", "")


def _matches_phrase(norm: str, compact: str, phrase: str) -> bool:
    p_norm = _normalize_text(phrase)
    if not p_norm:
        return False
    if p_norm in norm:
        return True
    p_compact = p_norm.replace(" ", "")
    return len(p_compact) >= 3 and p_compact in compact


def _matches_co_triggers(norm: str, compact: str, co_triggers: list[list[str]] | None) -> str | None:
    for group in co_triggers or []:
        if group and all(_matches_phrase(norm, compact, token) for token in group):
            return "+".join(str(t) for t in group)
    return None


_STRONG_OOD_KEYWORDS: tuple[str, ...] = (
    # IT·개발·엔터·생활 비의료 구문
    "파이썬",
    "python",
    "자바스크립트",
    "javascript",
    "코딩",
    "알고리즘",
    "메모리 누수",
    "메모리 출혈",
    "프로그래밍",
    "영화 추천",
    "드라마 추천",
    "맛집 추천",
    "카페 추천",
    "여행 코스",
    "호텔 추천",
    "주식 추천",
    "비트코인",
    "종량제봉투",
    "분리배출",
    "로또",
    # 연애·감정·유머·팬덤·소비·비신체 비유적 과장 구문
    "짝사랑",
    "선 그어",
    "선긋",
    "고백 거절",
    "고백 실패",
    "전여친",
    "전남친",
    "썸남",
    "썸녀",
    "실연",
    "심쿵",
    "심장 폭행",
    "심폭",
    "멘붕",
    "현타",
    "멘탈이 골절",
    "멘탈 골절",
    "멘탈이 부서",
    "멘탈이 찢",
    "웃겨 죽",
    "웃겨서 숨",
    "배꼽 빠",
    "지갑이 심정지",
    "통장이 심정지",
    "지갑 출혈",
    "계좌에서 피",
    "카드값",
    "직캠",
    "덕질",
    "최애",
    "너무 맛있어서",
    "맛있어서 기절",
    "게임 캐릭터",
    "캐릭터가 독",
    "노트북이 발작",
    "컴퓨터가 발작",
    "서버가 심정지",
)

# 1단계 규칙 차단 대신 2단계 LLM 검증(llm_guard)을 강제해 문맥상 비유 OOD 여부를 판별할 의심 단서
_FIGURATIVE_SUSPECT_CUES: tuple[str, ...] = (
    "영혼",
    "멘탈",
    "지갑",
    "통장",
    "계좌",
    "월급",
    "월요일",
    "출근",
    "야근",
    "면접",
    "시험",
    "주식",
    "코인",
    "아이돌",
    "가수",
    "컴백",
    "드라마",
    "영화",
    "게임",
    "노트북",
    "서버",
    "컴퓨터",
    "눈물",
    "마음이",
    "사랑",
    "이별",
    "고백",
    "차였",
    "차여",
    "웃겨",
    "맛있",
    "예뻐서",
    "멋있어서",
    "노을",
    "가슴이 찢어",
    "마음이 찢어",
    "가슴이 터질",
    "살려줘",
)

# 실제 신체적 응급·의료 맥락이 분명한 단서 (존재 시 1단계 규칙 OOD 선차단 예외)
_EXPLICIT_MEDICAL_CONTEXT_CUES: tuple[str, ...] = (
    "환자",
    "응급처치",
    "응급실",
    "119",
    "구급",
    "병원",
    "심폐소생술",
    "기도폐쇄",
    "자동심장충격기",
    "aed",
    "하임리히",
    "과호흡",
    "의식이 없",
    "의식 없",
    "반응이 없",
    "맥박",
    "청색증",
    "입술이 파래",
    "식은땀",
    "말이 어눌",
    "한쪽 마비",
    "팔에 힘이 빠",
    "에피네프린",
    "아나필락시스",
    "물집",
    "수포",
    "화상",
    "열상",
    "두드러기",
    "코피",
    "손발이 저",
    "구토",
)


def has_explicit_medical_context(query: str) -> bool:
    """실제 신체적 응급·의료 맥락 단서가 명시적으로 포함되어 있는지 검사합니다."""
    norm = _normalize_text(query)
    if not norm:
        return False
    compact = norm.replace(" ", "")
    return any(_matches_phrase(norm, compact, cue) for cue in _EXPLICIT_MEDICAL_CONTEXT_CUES)


def has_figurative_ood_signal(query: str) -> bool:
    """연애·감정·유머·금융·IT 등 비유적 OOD 가능성이 있는 문맥 단서 포함 여부를 검사합니다."""
    norm = _normalize_text(query)
    if not norm:
        return False
    compact = norm.replace(" ", "")
    return any(_matches_phrase(norm, compact, cue) for cue in _FIGURATIVE_SUSPECT_CUES)


def detect_ood_query(
    query: str,
    *,
    protocols_data: dict[str, Any] | None = None,
) -> tuple[bool, str | None]:
    """응급처치 도메인 밖(OOD) 질문 여부를 규칙 기반으로 선차단합니다."""
    data = protocols_data or load_emergency_protocols()
    norm = _normalize_text(query)
    if not norm:
        return False, None
    compact = norm.replace(" ", "")

    # 실제 신체적 응급·의료 단서가 명확히 존재하면 1단계 규칙 OOD에서 절대 오차단하지 않는다.
    if has_explicit_medical_context(query):
        return False, None

    # 비유적 응급 단어('심장 뛰는 영화', '메모리 출혈 누수', '짝사랑에 쓰러져 감')가 섞인
    # 명백한 비의료 질의 선차단
    for kw in _STRONG_OOD_KEYWORDS:
        if _matches_phrase(norm, compact, kw):
            return True, f"응급처치 안내 범위 밖 주제 감지('{kw}')"

    domain_keywords = [str(k).lower() for k in data.get("domain_keywords", [])]
    if any(_matches_phrase(norm, compact, kw) for kw in domain_keywords):
        return False, None

    ood_keywords = [str(k).lower() for k in data.get("ood_keywords", [])]
    for kw in ood_keywords:
        if _matches_phrase(norm, compact, kw):
            return True, f"응급처치 안내 범위 밖 주제 감지('{kw}')"

    return False, None


def detect_red_flags(
    query: str,
    *,
    protocols_data: dict[str, Any] | None = None,
) -> list[RedFlagMatch]:
    """질문에서 즉시 119 신고가 필요한 위험 징후(레드플래그)를 탐지합니다."""
    data = protocols_data or load_emergency_protocols()
    norm = _normalize_text(query)
    compact = norm.replace(" ", "")
    matches: list[RedFlagMatch] = []

    for rule in data.get("red_flag_rules", []):
        exclude_words = [str(e).lower() for e in rule.get("exclude_if_contains", [])]
        if any(_matches_phrase(norm, compact, e) for e in exclude_words if e):
            continue
        matched_trigger: str | None = None
        for trigger in rule.get("triggers") or []:
            if _matches_phrase(norm, compact, str(trigger)):
                matched_trigger = str(trigger)
                break
        if matched_trigger is None:
            matched_trigger = _matches_co_triggers(norm, compact, rule.get("co_triggers"))
        if matched_trigger is not None:
            matches.append(
                RedFlagMatch(
                    rule_id=str(rule.get("rule_id") or ""),
                    name=str(rule.get("name") or ""),
                    matched_trigger=matched_trigger,
                    priority_action=str(rule.get("priority_action") or ""),
                    source_doc_id=str(rule.get("source_doc_id") or ""),
                    source_doc=str(rule.get("source_doc") or ""),
                )
            )
    return matches


def lookup_protocols(
    query: str = "",
    *,
    situation: str | None = None,
    protocols_data: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """질의 또는 상황 코드(`cpr`, `choking`, `burns` 등)로 정형 응급 프로토콜을 조회합니다."""
    data = protocols_data or load_emergency_protocols()
    protocols = list(data.get("protocols") or [])

    if situation:
        sit_norm = situation.strip().lower()
        exact = [
            p
            for p in protocols
            if str(p.get("situation") or "").lower() == sit_norm
            or str(p.get("protocol_id") or "").lower() == sit_norm
        ]
        if exact:
            return exact

    norm_q = _normalize_text(query)
    if not norm_q:
        return protocols
    compact_q = norm_q.replace(" ", "")

    scored: list[tuple[int, dict[str, Any]]] = []
    for proto in protocols:
        exclude_words = [str(e).lower() for e in proto.get("exclude_if_contains", [])]
        if any(_matches_phrase(norm_q, compact_q, e) for e in exclude_words if e):
            continue
        keywords = [str(k).lower() for k in proto.get("keywords", [])]
        hits = sum(1 for kw in keywords if kw and _matches_phrase(norm_q, compact_q, kw))
        if _matches_co_triggers(norm_q, compact_q, proto.get("co_triggers")):
            hits += 2
        if hits > 0:
            scored.append((hits, proto))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [item[1] for item in scored]


def check_clarification_needed(
    query: str,
    *,
    patient_context: dict[str, Any] | None = None,
    protocols_data: dict[str, Any] | None = None,
) -> ClarificationPrompt | None:
    """연령·의식·원인 등 핵심 조건이 빠져 처치가 갈리는 모호한 상황 보고인지 검사합니다."""
    data = protocols_data or load_emergency_protocols()
    norm = _normalize_text(query)
    if not norm:
        return None

    # 세션 환자 컨텍스트에 연령대/상태가 이미 등록되어 있다면 텍스트에 결합해 평가
    context_text = ""
    if patient_context:
        context_text = " ".join(str(v) for v in patient_context.values() if v).lower()
    combined = f"{norm} {context_text}".strip()

    for rule in data.get("clarification_rules", []):
        triggers = [str(t).lower() for t in rule.get("trigger_keywords", [])]
        if not any(t and t in norm for t in triggers):
            continue

        skip_words = [str(s).lower() for s in rule.get("skip_if_contains", [])]
        if any(s and s in combined for s in skip_words):
            continue

        return ClarificationPrompt(
            rule_id=str(rule.get("rule_id") or ""),
            situation=str(rule.get("situation") or ""),
            question=str(rule.get("clarify_question") or ""),
            immediate_safety_note=str(rule.get("immediate_safety_note") or ""),
        )
    return None


def assess_triage(
    query: str,
    *,
    patient_context: dict[str, Any] | None = None,
    protocols_data: dict[str, Any] | None = None,
) -> TriageAssessment:
    """질의에 대한 OOD·레드플래그·모호 조건 되묻기·정형 프로토콜을 한 번에 판정합니다."""
    data = protocols_data or load_emergency_protocols()

    is_ood, ood_reason = detect_ood_query(query, protocols_data=data)
    if is_ood:
        return TriageAssessment(
            is_ood=True,
            ood_reason=ood_reason,
            emergency_level="standard",
            call_119=False,
        )

    red_flags = detect_red_flags(query, protocols_data=data)
    matched = lookup_protocols(query, protocols_data=data)
    situations = [str(p.get("situation")) for p in matched if p.get("situation")]

    # 레드플래그가 명확히 탐지되지 않았을 때만 모호 조건 되묻기 적용
    # (단, 비유적 OOD 의심 문맥이면서 명시적 의료 단서가 없으면 성급한 되묻기 대신 llm_guard로 넘긴다)
    clarification = None
    if not red_flags and not (has_figurative_ood_signal(query) and not has_explicit_medical_context(query)):
        clarification = check_clarification_needed(
            query,
            patient_context=patient_context,
            protocols_data=data,
        )

    call_119 = bool(red_flags) or any(bool(p.get("call_119")) for p in matched[:1])
    if red_flags or any(p.get("emergency_level") == "critical_119" for p in matched[:1]):
        level = "critical_119"
    elif matched and any(p.get("emergency_level") == "urgent" for p in matched[:1]):
        level = "urgent"
    else:
        level = "standard"

    return TriageAssessment(
        is_ood=False,
        emergency_level=level,
        call_119=call_119,
        red_flags=red_flags,
        clarification=clarification,
        matched_protocols=matched,
        detected_situations=situations,
    )


def format_protocol_summary_for_prompt(protocols: list[dict[str, Any]], red_flags: list[RedFlagMatch]) -> str:
    """정형 프로토콜과 레드플래그를 LLM 프롬프트에 주입할 구조화 텍스트로 포맷합니다."""
    parts: list[str] = []

    if red_flags:
        rf_lines = ["[탐지된 119 레드플래그]"]
        for rf in red_flags:
            rf_lines.append(f"- {rf.name} ({rf.source_doc_id}): {rf.priority_action}")
        parts.append("\n".join(rf_lines))

    for proto in protocols[:2]:
        lines = [
            f"[정형 프로토콜: {proto.get('title')} | 출처: {proto.get('source_doc_id')} {proto.get('source_doc')}]"
        ]
        metrics = proto.get("key_metrics") or {}
        if metrics:
            lines.append("핵심 기준 수치:")
            for k, v in metrics.items():
                lines.append(f"  - {k}: {v}")
        criteria = proto.get("call_119_criteria") or []
        if criteria:
            lines.append("119 신고 기준: " + " / ".join(criteria))
        contras = proto.get("contraindications") or []
        if contras:
            lines.append("절대 금기·주의사항:")
            for c in contras:
                lines.append(f"  - {c}")
        parts.append("\n".join(lines))

    return "\n\n".join(parts)
