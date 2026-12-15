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

    domain_keywords = [str(k).lower() for k in data.get("domain_keywords", [])]
    if any(kw in norm for kw in domain_keywords):
        return False, None

    ood_keywords = [str(k).lower() for k in data.get("ood_keywords", [])]
    for kw in ood_keywords:
        if kw in norm:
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
    matches: list[RedFlagMatch] = []

    for rule in data.get("red_flag_rules", []):
        exclude_words = [str(e).lower() for e in rule.get("exclude_if_contains", [])]
        if any(e and e in norm for e in exclude_words):
            continue
        triggers = rule.get("triggers") or []
        for trigger in triggers:
            t_norm = str(trigger).lower()
            if t_norm and t_norm in norm:
                matches.append(
                    RedFlagMatch(
                        rule_id=str(rule.get("rule_id") or ""),
                        name=str(rule.get("name") or ""),
                        matched_trigger=str(trigger),
                        priority_action=str(rule.get("priority_action") or ""),
                        source_doc_id=str(rule.get("source_doc_id") or ""),
                        source_doc=str(rule.get("source_doc") or ""),
                    )
                )
                break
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

    scored: list[tuple[int, dict[str, Any]]] = []
    for proto in protocols:
        exclude_words = [str(e).lower() for e in proto.get("exclude_if_contains", [])]
        if any(e and e in norm_q for e in exclude_words):
            continue
        keywords = [str(k).lower() for k in proto.get("keywords", [])]
        hits = sum(1 for kw in keywords if kw and kw in norm_q)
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
    clarification = None
    if not red_flags:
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
