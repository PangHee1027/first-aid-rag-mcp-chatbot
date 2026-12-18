from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
import json
from pathlib import Path
import re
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


# 패닉 상황의 한국어 오타·받침 누락·구어/사투리 0ms 결정론적 정규화 사전 (ADR-37)
_TYPO_AND_DIALECT_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    # 호흡·심정지 오타
    ("숨안숴", "숨안쉬"),
    ("숨 안 숴", "숨 안 쉬"),
    ("숨이안숴", "숨이안쉬"),
    ("숨이 안 숴", "숨이 안 쉬"),
    ("숨을안숴", "숨을안쉬"),
    ("숨을 안 숴", "숨을 안 쉬"),
    ("안숴", "안쉬"),
    ("안 숴", "안 쉬"),
    ("못숴", "못쉬"),
    ("못 숴", "못 쉬"),
    ("슴이안", "숨이안"),
    ("슴이 안", "숨이 안"),
    ("슴을안", "숨을안"),
    ("슴을 안", "숨을 안"),
    ("슴안", "숨안"),
    ("슴 안", "숨 안"),
    ("심페", "심폐"),
    ("심폐소생슬", "심폐소생술"),
    ("가슴아박", "가슴압박"),
    # 출혈·지혈 오타 및 사투리
    ("안멈쳐", "안멈춰"),
    ("안 멈쳐", "안 멈춰"),
    ("안멈처", "안멈춰"),
    ("안 멈처", "안 멈춰"),
    ("멈쳐지", "멈추지"),
    ("멈처지", "멈추지"),
    ("안 그쳐", "안 멈춰"),
    ("안그쳐", "안멈춰"),
    ("지열이안", "지혈이안"),
    ("지열이 안", "지혈이 안"),
    ("지열 방법", "지혈 방법"),
    ("출열", "출혈"),
    ("피가 마이", "피가 많이"),
    ("피가 겁나", "피가 많이"),
    ("피가 엄청", "피가 많이"),
    # 기도폐쇄·화상·실신·외상·알레르기·신경계 오타 및 사투리
    ("걸렷", "걸렸"),
    ("막혓", "막혔"),
    ("빠졋", "빠졌"),
    ("쓰러졋", "쓰러졌"),
    ("부러졋", "부러졌"),
    ("찢어졋", "찢어졌"),
    ("찢어젓", "찢어졌"),
    ("찟어", "찢어"),
    ("베엿", "베였"),
    ("데엿", "데였"),
    ("데엇", "데었"),
    ("부엇", "부었"),
    ("입엇", "입었"),
    ("다쳣", "다쳤"),
    ("마셧", "마셨"),
    ("삼켯", "삼켰"),
    ("화산입", "화상입"),
    ("화산 입", "화상 입"),
    ("물짇", "물집"),
    ("아나필락시수", "아나필락시스"),
    ("아나필라시스", "아나필락시스"),
    ("하임리법", "하임리히"),
    ("에피네프림", "에피네프린"),
    ("경년", "경련"),
    ("뇌줄중", "뇌졸중"),
    ("뇌졸증", "뇌졸중"),
    ("심근경삭", "심근경색"),
    ("저열당", "저혈당"),
    # 사투리 구어 표준화
    ("까무라", "까무러"),
    ("쓰러지뿌", "쓰러졌"),
    ("막히뿌", "막혔"),
    ("걸리뿌", "걸렸"),
    ("째뿌", "터뜨려"),
)

_HEIMLICH_TYPO_RE = re.compile(r"하임리(?!히)")
_JAMO_CHAR_RE = re.compile(r"[ㄱ-ㅎㅏ-ㅣ]")

# 0ms 규칙에 걸리지 않은 희귀 사투리·자모 깨짐·패닉 발화에서만 조건부 경량 LLM 정규화를 발동하기 위한 힌트
_DIALECT_OR_SLUR_CUES: tuple[str, ...] = (
    "부렀",
    "뿌따",
    "뿌네",
    "하이소",
    "하소",
    "하입시더",
    "허요",
    "랑께",
    "아부지",
    "어무니",
    "할매",
    "할배",
    "얼라",
    "아그",
    "억수로",
    "디게",
    "겁나",
    "마이 ",
    "콱 ",
    "시커멓",
    "퍼렇",
    "퍼래",
    "축늘어",
)

# 증상 단어 없이 패닉·도움 요청만 외치는 발화 감지용 (비유 OOD 단서가 없을 때만 발동)
_PANIC_ONLY_CUES: tuple[str, ...] = (
    "어떡해",
    "어떻게 해",
    "어떻게해",
    "어쩌지",
    "도와주세요",
    "도와줘",
    "살려주세요",
    "큰일났",
    "큰일 났",
    "빨리요",
    "급해요",
    "위급해요",
    "구해주세요",
    "119 불러",
)


def _repair_common_typos(text: str) -> str:
    """패닉 상황에서 흔한 오타·받침 누락·대표 사투리를 0ms 규칙으로 표준 응급 표현으로 정규화합니다."""
    repaired = " ".join((text or "").strip().split())
    if not repaired:
        return ""
    for wrong, right in _TYPO_AND_DIALECT_REPLACEMENTS:
        if wrong in repaired:
            repaired = repaired.replace(wrong, right)
    if "하임리" in repaired:
        repaired = _HEIMLICH_TYPO_RE.sub("하임리히", repaired)
    return repaired


def normalize_field_query(text: str) -> str:
    """현장 오타·사투리 정규화 결과를 반환합니다(원문이 이미 표준이면 그대로 유지)."""
    return _repair_common_typos(text)


def needs_llm_dialect_normalization(query: str) -> bool:
    """0ms 규칙 매칭에 실패한 질의 중 사투리·자모 깨짐·패닉 오타로 의심되는 경우만 선별합니다."""
    raw = (query or "").strip()
    if len(raw) < 4:
        return False
    if _JAMO_CHAR_RE.search(raw):
        # 단순 웃음('ㅋㅋ', 'ㅎㅎ')만 있는 경우는 제외
        stripped_laugh = re.sub(r"[ㅋㅎ]+", "", raw)
        if _JAMO_CHAR_RE.search(stripped_laugh):
            return True
    lowered = raw.lower()
    if any(cue in lowered for cue in _DIALECT_OR_SLUR_CUES):
        return True
    if "!!" in raw or "ㅠㅠ" in raw or "ㅜㅜ" in raw:
        return True
    return False


def _normalize_text(text: str) -> str:
    repaired = _repair_common_typos(text)
    return " ".join(repaired.lower().split())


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
    compact = norm.replace(" ", "")
    combined_compact = combined.replace(" ", "")

    for rule in data.get("clarification_rules", []):
        triggers = [str(t).lower() for t in rule.get("trigger_keywords", [])]
        if not any(t and _matches_phrase(norm, compact, t) for t in triggers):
            continue

        skip_words = [str(s).lower() for s in rule.get("skip_if_contains", [])]
        if any(s and _matches_phrase(combined, combined_compact, s) for s in skip_words):
            continue

        return ClarificationPrompt(
            rule_id=str(rule.get("rule_id") or ""),
            situation=str(rule.get("situation") or ""),
            question=str(rule.get("clarify_question") or ""),
            immediate_safety_note=str(rule.get("immediate_safety_note") or ""),
        )
    return None


def detect_panic_without_symptom(query: str) -> ClarificationPrompt | None:
    """증상 키워드 없이 패닉·도움 요청만 외친 경우 119 안내 + 증상 버튼 구제 프롬프트를 반환합니다."""
    if not query or has_figurative_ood_signal(query):
        return None
    norm = _normalize_text(query)
    if not norm:
        return None
    compact = norm.replace(" ", "")
    if any(_matches_phrase(norm, compact, cue) for cue in _PANIC_ONLY_CUES):
        return ClarificationPrompt(
            rule_id="PANIC-RESCUE",
            situation="panic_rescue",
            question="위급하면 먼저 119에 전화하고, 아래 증상을 눌러주세요.",
            immediate_safety_note="",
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
        if clarification is not None and clarification.situation and clarification.situation not in situations:
            situations.append(clarification.situation)
        if clarification is None and not matched:
            clarification = detect_panic_without_symptom(query)
            if clarification is not None and "panic_rescue" not in situations:
                situations.append("panic_rescue")

    is_panic_rescue = clarification is not None and clarification.rule_id == "PANIC-RESCUE"
    call_119 = is_panic_rescue or bool(red_flags) or any(bool(p.get("call_119")) for p in matched[:1])
    if is_panic_rescue or red_flags or any(p.get("emergency_level") == "critical_119" for p in matched[:1]):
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


# 상황별 다음 예상 증상·구체 처치 확인 버튼 사전 — 전체 25종 공식 프로토콜 100% 커버 (0ms / ₩0, ADR-37/39)
# category: "worsen"(위급 악화·전환) | "action"(구체 처치 단계) | "caution"(금기·판단 확인)
_SITUATION_FOLLOWUPS: dict[str, list[dict[str, Any]]] = {
    "panic_rescue": [
        {"label": "의식·반응 없음", "query": "환자가 의식이 없고 반응이 없어요", "urgent": True, "category": "worsen"},
        {"label": "숨을 안 쉬어요", "query": "숨을 안 쉬어요. 심폐소생술 방법 알려주세요", "urgent": True, "category": "worsen"},
        {"label": "목에 뭐가 걸림", "query": "목에 음식이 걸려서 숨을 못 쉬어요", "urgent": True, "category": "worsen"},
        {"label": "피가 안 멈춰요", "query": "피가 멈추지 않고 계속 나요", "urgent": True, "category": "worsen"},
        {"label": "숨쉬기 힘듦·부종", "query": "갑자기 숨쉬기 힘들고 얼굴과 목이 부어요", "urgent": True, "category": "worsen"},
        {"label": "화상·외상", "query": "화상을 입거나 크게 다쳤어요", "urgent": False, "category": "action"},
    ],
    "cpr": [
        {"label": "AED 도착했어요", "query": "자동심장충격기(AED)가 도착했는데 어떻게 사용하나요?", "urgent": True, "category": "action"},
        {"label": "가슴압박 위치·깊이", "query": "성인 가슴압박 정확한 손 위치와 깊이, 분당 속도를 알려주세요", "urgent": False, "category": "action"},
        {"label": "인공호흡 꼭 해야 하나요?", "query": "인공호흡을 못 하겠는데 가슴압박만 계속해도 되나요?", "urgent": False, "category": "caution"},
        {"label": "호흡이 돌아왔어요", "query": "심폐소생술 도중 환자가 정상 호흡을 회복했는데 다음엔 어떻게 하나요?", "urgent": False, "category": "action"},
        {"label": "소아·영아 환자예요", "query": "환자가 어린 아이나 1세 미만 영아일 때 심폐소생술 방법 알려주세요", "urgent": True, "category": "action"},
    ],
    "choking": [
        {"label": "의식을 잃고 쓰러짐", "query": "목에 걸린 환자가 갑자기 의식을 잃고 쓰러졌어요", "urgent": True, "category": "worsen"},
        {"label": "1세 미만 아기예요", "query": "환자가 1세 미만 영아인데 목에 뭐가 걸렸어요", "urgent": True, "category": "action"},
        {"label": "기침·말을 못 해요", "query": "의식은 있는데 기침을 못 하고 숨을 못 쉬어요", "urgent": True, "category": "worsen"},
        {"label": "스스로 기침해요", "query": "의식이 있고 스스로 기침은 할 수 있어요", "urgent": False, "category": "caution"},
        {"label": "손가락으로 빼도 되나", "query": "입안에 안 보이는데 손가락을 넣어 이물질을 빼내도 되나요?", "urgent": False, "category": "caution"},
    ],
    "bleeding": [
        {"label": "거즈에 피가 계속 배어나옴", "query": "거즈로 눌러도 피가 계속 배어 나오는데 어떻게 하나요?", "urgent": True, "category": "worsen"},
        {"label": "창백하고 어지러움(쇼크)", "query": "출혈 환자가 창백하고 어지러우며 식은땀을 흘려요", "urgent": True, "category": "worsen"},
        {"label": "유리·못이 박혀있음", "query": "상처에 유리나 날카로운 이물질이 박혀 있는데 빼도 되나요?", "urgent": True, "category": "caution"},
        {"label": "지혈 후 세척·소독법", "query": "지혈이 된 뒤 물로 씻거나 소독약(빨간약)을 발라도 되나요?", "urgent": False, "category": "action"},
        {"label": "팔다리 끈으로 묶어도 되나", "query": "피가 안 멈출 때 지혈대처럼 팔다리를 끈으로 묶어야 하나요?", "urgent": False, "category": "caution"},
    ],
    "anaphylaxis": [
        {"label": "숨쉬기 더 힘들고 목 조임", "query": "점점 숨쉬기 힘들고 목이 조이는 것 같아요", "urgent": True, "category": "worsen"},
        {"label": "입술·목 부종이 더 심해짐", "query": "입술과 얼굴, 목 부종이 점점 심해지고 있어요", "urgent": True, "category": "worsen"},
        {"label": "에피네프린 자가주사기 사용법", "query": "에피네프린 자가주사기가 있는데 어느 부위에 어떻게 주사하나요?", "urgent": True, "category": "action"},
        {"label": "어지럽고 쓰러지려 함", "query": "어지럽고 창백하며 의식이 흐려지려고 해요", "urgent": True, "category": "worsen"},
        {"label": "앉힐까요 눕힐까요?", "query": "아나필락시스 환자는 앉아 있는 게 좋나요 누워 있는 게 좋나요?", "urgent": False, "category": "action"},
    ],
    "burns": [
        {"label": "물집이 생겼는데 터뜨려도 되나", "query": "화상 부위에 물집이 생겼는데 터뜨려도 되나요?", "urgent": False, "category": "caution"},
        {"label": "옷·반지가 피부에 붙음", "query": "화상 부위에 옷이 달라붙어 있고 반지도 끼어 있는데 어떻게 하나요?", "urgent": False, "category": "action"},
        {"label": "얼굴·손·넓은 부위 화상", "query": "얼굴이나 손에 화상을 입었고 범위가 넓어요", "urgent": True, "category": "worsen"},
        {"label": "전기·화학 약품 화상", "query": "전기나 화학 약품에 의한 화상이에요", "urgent": True, "category": "worsen"},
        {"label": "얼음·연고 발라도 되나요?", "query": "화상 부위에 얼음을 대거나 치약·연고를 발라도 되나요?", "urgent": False, "category": "caution"},
    ],
    "syncope": [
        {"label": "의식·호흡 없음 (CPR 시작)", "query": "반응이 없고 숨을 안 쉬어요", "urgent": True, "category": "worsen"},
        {"label": "숨은 쉬는데 의식 없음 (회복자세)", "query": "호흡은 정상인데 의식이 없어요. 회복 자세 방법 알려주세요", "urgent": True, "category": "action"},
        {"label": "의식이 돌아왔어요", "query": "의식이 돌아왔는데 물 마시거나 바로 일어나도 되나요?", "urgent": False, "category": "caution"},
        {"label": "경련·몸 떨림 동반", "query": "쓰러진 뒤 몸을 떨며 경련을 해요", "urgent": True, "category": "worsen"},
    ],
    "seizure": [
        {"label": "5분 넘게 경련이 안 멈춤", "query": "경련이 5분 넘게 멈추지 않고 계속돼요", "urgent": True, "category": "worsen"},
        {"label": "경련 후 숨 안 쉬고 무반응", "query": "경련이 멈췄는데 의식이 없고 숨을 안 쉬어요", "urgent": True, "category": "worsen"},
        {"label": "입에 수건·손가락 넣어도 되나", "query": "혀를 깨물까 봐 입에 수건이나 물체를 넣어도 되나요?", "urgent": False, "category": "caution"},
        {"label": "처음 발생한 발작이에요", "query": "평소 지병 없이 처음으로 경련 발작을 일으켰어요", "urgent": True, "category": "worsen"},
    ],
    "stroke": [
        {"label": "의식이 점점 흐려져요", "query": "환자 의식이 점점 흐려지고 반응이 없어요", "urgent": True, "category": "worsen"},
        {"label": "물·청심환·약 먹여도 되나요?", "query": "뇌졸중 의심 환자에게 물이나 청심환, 약을 먹여도 되나요?", "urgent": False, "category": "caution"},
        {"label": "구급대 오기 전 자세", "query": "119 구급대 도착 전 어떤 자세로 기다려야 하나요?", "urgent": False, "category": "action"},
        {"label": "직접 운전해서 가도 되나요?", "query": "가까운 병원에 직접 차로 데려가도 되나요?", "urgent": False, "category": "caution"},
    ],
    "chest_pain": [
        {"label": "갑자기 쓰러지고 숨 안 쉼", "query": "가슴통증 환자가 갑자기 쓰러져서 숨을 안 쉬어요", "urgent": True, "category": "worsen"},
        {"label": "식은땀·어깨·턱 통증 확산", "query": "가슴이 조이면서 식은땀이 나고 왼쪽 팔이나 턱까지 아파요", "urgent": True, "category": "worsen"},
        {"label": "니트로글리세린·아스피린 복용", "query": "평소 처방받은 니트로글리세린이나 아스피린을 먹어도 되나요?", "urgent": False, "category": "caution"},
        {"label": "구급대 대기 중 자세", "query": "가슴통증 환자는 눕혀야 하나요 앉혀야 하나요?", "urgent": False, "category": "action"},
    ],
    "heart_attack": [
        {"label": "갑자기 쓰러지고 숨 안 쉼", "query": "가슴통증 환자가 갑자기 쓰러져서 숨을 안 쉬어요", "urgent": True, "category": "worsen"},
        {"label": "식은땀·호흡곤란 동반", "query": "가슴이 조이면서 식은땀이 나고 숨이 차요", "urgent": True, "category": "worsen"},
        {"label": "처방약 복용 문의", "query": "평소 처방받은 니트로글리세린이나 아스피린을 먹어도 되나요?", "urgent": False, "category": "caution"},
    ],
    "fracture": [
        {"label": "뼈가 피부 밖으로 노출·출혈", "query": "뼈가 피부 밖으로 튀어나오고 피가 나요", "urgent": True, "category": "worsen"},
        {"label": "손발 저림·감각 없음·창백", "query": "다친 부위 아래가 저리고 감각이 없으며 차가워요", "urgent": True, "category": "worsen"},
        {"label": "주변 물건으로 부목 고정법", "query": "신문지나 판자 등 주변 물건으로 부목 고정하는 방법을 알려주세요", "urgent": False, "category": "action"},
        {"label": "휘어진 뼈 맞춰도 되나요?", "query": "변형된 뼈를 억지로 잡아당겨 맞춰야 하나요?", "urgent": False, "category": "caution"},
    ],
    "dislocation": [
        {"label": "손가락 저림·감각 저하", "query": "탈구된 팔 아래 손가락이 저리고 감각이 없어요", "urgent": True, "category": "worsen"},
        {"label": "삼각건·수건 고정 방법", "query": "탈구된 어깨를 병원 가기 전 수건으로 어떻게 고정하나요?", "urgent": False, "category": "action"},
        {"label": "빠진 어깨 끼워 맞춰도 되나", "query": "빠진 어깨를 직접 잡아당겨서 끼워 맞춰도 되나요?", "urgent": False, "category": "caution"},
    ],
    "head_trauma": [
        {"label": "반복 구토·점점 심한 두통", "query": "머리를 부딪힌 뒤 구토하고 두통이 심해져요", "urgent": True, "category": "worsen"},
        {"label": "자꾸 졸려하고 의식 흐림", "query": "자꾸 졸려하고 불러도 반응이 느려져요", "urgent": True, "category": "worsen"},
        {"label": "두피 출혈 압박 방법", "query": "머리에서 피가 나는데 강하게 눌러도 되나요?", "urgent": False, "category": "action"},
        {"label": "24~48시간 관찰 기준·진통제", "query": "머리 부딪힌 뒤 진통제를 먹어도 되나요? 며칠 관찰해야 하나요?", "urgent": False, "category": "caution"},
    ],
    "drowning": [
        {"label": "호흡 없음 (인공호흡+CPR)", "query": "물에서 꺼냈는데 호흡이 없어요. 인공호흡과 CPR 순서를 알려주세요", "urgent": True, "category": "worsen"},
        {"label": "배 눌러 물 빼도 되나요?", "query": "폐에 들어간 물을 빼려고 배를 누르거나 흔들어야 하나요?", "urgent": False, "category": "caution"},
        {"label": "의식 있고 추워서 떨어요", "query": "의식과 호흡은 돌아왔는데 몸이 차갑고 떨어요", "urgent": False, "category": "action"},
        {"label": "다이빙·추락(목 부상 의심)", "query": "다이빙하다 다쳐서 목이나 척추 부상이 의심돼요", "urgent": True, "category": "worsen"},
    ],
    "asthma": [
        {"label": "흡입기 써도 호전 없음", "query": "천식 흡입기를 썼는데도 숨쉬기가 계속 힘들어요", "urgent": True, "category": "worsen"},
        {"label": "말 못 하고 입술이 파래짐", "query": "말을 이어가기 어렵고 입술이 파래지고 있어요", "urgent": True, "category": "worsen"},
        {"label": "숨쉬기 편한 자세(앉기 vs 눕기)", "query": "천식 발작 때 눕혀야 하나요 앉혀야 하나요?", "urgent": False, "category": "action"},
        {"label": "스페이서·흡입기 사용법", "query": "응급 흡입기와 스페이서는 어떻게 사용하나요?", "urgent": False, "category": "action"},
    ],
    "hypoglycemia": [
        {"label": "의식이 흐리고 삼키지 못함", "query": "저혈당 환자가 의식이 없고 삼키질 못해요", "urgent": True, "category": "worsen"},
        {"label": "의식 있음 (뭘 얼마나 먹이나요?)", "query": "의식은 있는데 식은땀이 나고 손이 떨려요. 주스나 사탕 얼마나 먹여야 하나요?", "urgent": False, "category": "action"},
        {"label": "초콜릿·아이스크림 줘도 되나", "query": "저혈당에 초콜릿이나 아이스크림을 먹여도 되나요?", "urgent": False, "category": "caution"},
        {"label": "15분 뒤에도 회복 안 됨", "query": "당분을 먹이고 15분 쉬었는데도 증상이 안 나아져요", "urgent": True, "category": "worsen"},
    ],
    "poisoning": [
        {"label": "억지로 토하게 해도 되나요?", "query": "독극물을 마셨는데 억지로 토하게 해도 되나요?", "urgent": True, "category": "caution"},
        {"label": "물이나 우유를 먹여도 되나요?", "query": "세제나 락스를 마셨는데 물이나 우유를 먹여도 되나요?", "urgent": True, "category": "caution"},
        {"label": "의식 저하·호흡곤란 발생", "query": "의식이 흐려지고 숨쉬기 힘들어해요", "urgent": True, "category": "worsen"},
        {"label": "119에 전달할 용기 정보", "query": "119 구급대 도착 전 무엇을 챙겨 두어야 하나요?", "urgent": False, "category": "action"},
    ],
    "heat_illness": [
        {"label": "의식 흐림·헛소리·경련(열사병)", "query": "더위 먹은 환자가 의식이 흐리고 헛소리를 하거나 쓰러졌어요", "urgent": True, "category": "worsen"},
        {"label": "체온 빠르게 낮추는 방법", "query": "그늘로 옮긴 뒤 체온을 가장 빠르게 낮추는 방법을 알려주세요", "urgent": False, "category": "action"},
        {"label": "물·이온음료 먹여도 되나요?", "query": "온열질환 환자에게 물이나 이온음료를 먹여도 되나요?", "urgent": False, "category": "caution"},
    ],
    "cold_injury": [
        {"label": "의식 혼미·말 어눌·심한 오한", "query": "저체온증 환자가 의식이 혼미하고 말이 어눌해요", "urgent": True, "category": "worsen"},
        {"label": "동상 부위 문지르거나 불 쬐기", "query": "동상 걸린 손발을 세게 문지르거나 난로에 쬐어도 되나요?", "urgent": False, "category": "caution"},
        {"label": "젖은 옷 제거·보온 순서", "query": "저체온증 환자를 안전하게 따뜻하게 하는 순서를 알려주세요", "urgent": False, "category": "action"},
    ],
    "shock": [
        {"label": "의식·호흡이 없어졌어요", "query": "쇼크 환자가 반응이 없고 숨을 안 쉬어요", "urgent": True, "category": "worsen"},
        {"label": "다리 높이기·체온 유지 자세", "query": "쇼크 환자의 다리를 얼마나 올리고 보온은 어떻게 하나요?", "urgent": False, "category": "action"},
        {"label": "목말라하는데 물 줘도 되나요?", "query": "쇼크 환자가 목마르다고 하는데 물을 마시게 해도 되나요?", "urgent": False, "category": "caution"},
    ],
    "sprain": [
        {"label": "걷지 못하고 심하게 붓고 변형", "query": "발목을 삐었는데 전혀 딛지 못하고 심하게 붓고 모양이 이상해요", "urgent": True, "category": "worsen"},
        {"label": "냉찜질(RICE) 시간·방법", "query": "삔 부위 얼음찜질은 몇 분 동안 어떻게 해야 하나요?", "urgent": False, "category": "action"},
        {"label": "온찜질·파스 바로 써도 되나", "query": "접질린 직후에 온찜질이나 마사지를 해도 되나요?", "urgent": False, "category": "caution"},
    ],
    "epistaxis": [
        {"label": "고개를 숙이나요 젖히나요?", "query": "코피 날 때 고개를 앞으로 숙여야 하나요 뒤로 젖혀야 하나요?", "urgent": False, "category": "action"},
        {"label": "20분 넘게 코피가 안 멈춰요", "query": "코를 20분 이상 눌렀는데도 피가 계속 나고 목으로 넘어가요", "urgent": True, "category": "worsen"},
        {"label": "코 어느 부위를 눌러야 하나요?", "query": "코피를 멈추려면 콧대 위쪽과 콧망울 중 어디를 잡아야 하나요?", "urgent": False, "category": "action"},
        {"label": "휴지 솜으로 코 막아도 되나", "query": "코피 날 때 휴지를 뭉쳐서 콧구멍 깊숙이 막아도 되나요?", "urgent": False, "category": "caution"},
    ],
    "bites_stings": [
        {"label": "얼굴 붓고 숨쉬기 힘들어요", "query": "벌에 쏘인 뒤 얼굴과 목이 붓고 숨쉬기가 힘들어요", "urgent": True, "category": "worsen"},
        {"label": "독사(뱀)에 물렸어요", "query": "뱀에 물렸는데 물린 부위를 어떻게 해야 하나요?", "urgent": True, "category": "worsen"},
        {"label": "벌침 안전하게 빼는 방법", "query": "피부에 박힌 벌침을 손이나 핀셋으로 뽑아도 되나요?", "urgent": False, "category": "action"},
        {"label": "입으로 독 빨아내도 되나요?", "query": "뱀에 물린 부위를 입으로 빨아내거나 칼로 째도 되나요?", "urgent": False, "category": "caution"},
    ],
    "eye_trauma": [
        {"label": "화학 약품·세제가 눈에 튐", "query": "세제나 화학 약품이 눈에 들어갔는데 물로 얼마나 씻어야 하나요?", "urgent": True, "category": "action"},
        {"label": "유리·못·쇳가루가 눈에 박힘", "query": "날카로운 이물질이 눈에 박혀 있는데 빼도 되나요?", "urgent": True, "category": "caution"},
        {"label": "눈 비비거나 눌러도 되나요?", "query": "눈을 다쳤을 때 안대로 눌러 고정하거나 비벼도 되나요?", "urgent": False, "category": "caution"},
    ],
    "pediatric_fever": [
        {"label": "아이가 눈 돌아가며 경련해요", "query": "열이 나던 아이가 갑자기 몸을 떨며 열성경련을 해요", "urgent": True, "category": "worsen"},
        {"label": "생후 3개월 미만·축 처짐", "query": "생후 3개월 미만 아기가 열이 나고 축 처지며 숨이 가빠요", "urgent": True, "category": "worsen"},
        {"label": "찬물·알코올로 닦아도 되나요?", "query": "열 내리려고 아이 몸을 알코올이나 찬물로 닦아도 되나요?", "urgent": False, "category": "caution"},
        {"label": "수분 보충·옷 입히는 법", "query": "열나는 아이의 옷차림과 수분 보충 방법을 알려주세요", "urgent": False, "category": "action"},
    ],
    "dental_trauma": [
        {"label": "빠진 치아 보관액 (우유·식염수)", "query": "완전히 빠진 앞니를 치과 갈 때까지 어디에 보관해야 하나요?", "urgent": False, "category": "action"},
        {"label": "치아 뿌리 씻거나 문질러도 되나", "query": "빠진 치아에 흙이 묻었는데 비누나 휴지로 닦아도 되나요?", "urgent": False, "category": "caution"},
        {"label": "잇몸 대량 출혈·턱 부상 동반", "query": "입안에서 피가 멈추지 않고 턱뼈가 부러진 것 같아요", "urgent": True, "category": "worsen"},
    ],
}

# 현재 턴 세부 단계(Sub-Stage)에 따른 맞춤형 후속 버튼 분기 (멀티턴 구체화, ADR-39)
_SUBSTAGE_RULES: tuple[tuple[str, tuple[str, ...], list[dict[str, Any]]], ...] = (
    (
        "aed_stage",
        ("aed", "자동심장충격기", "심장충격기", "제세동기"),
        [
            {"label": "AED 패드 붙이는 위치", "query": "AED 패드 두 개는 가슴 어느 위치에 붙여야 하나요?", "urgent": False, "category": "action"},
            {"label": "몸에 물기·땀이 있어요", "query": "환자 가슴이 물이나 땀에 젖어 있는데 AED를 붙여도 되나요?", "urgent": False, "category": "caution"},
            {"label": "전기충격 직후 바로 할 일", "query": "AED 전기충격이 끝난 직후에 가슴압박을 바로 다시 시작하나요?", "urgent": True, "category": "action"},
            {"label": "호흡이 돌아왔어요", "query": "심폐소생술과 AED 후 환자가 정상 호흡을 회복했어요", "urgent": False, "category": "action"},
        ],
    ),
    (
        "recovery_stage",
        ("호흡을 회복", "호흡이 돌아", "의식이 돌아", "숨이 돌아"),
        [
            {"label": "회복 자세 취하는 방법", "query": "정상 호흡은 있는데 의식이 덜 깼을 때 회복 자세 방법을 알려주세요", "urgent": False, "category": "action"},
            {"label": "구토를 하려고 해요", "query": "회복 중에 환자가 구토를 하려고 하는데 어떻게 해야 하나요?", "urgent": True, "category": "worsen"},
            {"label": "다시 숨을 안 쉬어요!", "query": "회복됐다가 다시 숨을 안 쉬고 반응이 없어요!", "urgent": True, "category": "worsen"},
            {"label": "물·음료 마셔도 되나요?", "query": "의식이 돌아온 환자에게 물이나 음료를 바로 줘도 되나요?", "urgent": False, "category": "caution"},
        ],
    ),
    (
        "infant_choking_stage",
        ("1세 미만", "영아", "아기"),
        [
            {"label": "영아 등 두드리기 자세", "query": "1세 미만 영아 기도폐쇄 때 팔에 엎드려 등 두드리는 자세 알려주세요", "urgent": False, "category": "action"},
            {"label": "두 손가락 가슴 압박 위치", "query": "영아 가슴 밀어내기는 두 손가락을 가슴 어디에 대고 5회 누르나요?", "urgent": False, "category": "action"},
            {"label": "아기가 의식을 잃었어요!", "query": "목에 걸린 1세 미만 아기가 축 늘어지고 의식을 잃었어요!", "urgent": True, "category": "worsen"},
            {"label": "복부 밀어내기(하임리히) 금지?", "query": "1세 미만 아기에게 복부 밀어내기(하임리히법)를 절대 하면 안 되나요?", "urgent": False, "category": "caution"},
        ],
    ),
    (
        "epinephrine_stage",
        ("에피네프린", "자가주사기", "에피펜"),
        [
            {"label": "바지 옷 위로 찔러도 되나요?", "query": "에피네프린 자가주사기를 허벅지 바지 옷 위로 바로 주사해도 되나요?", "urgent": False, "category": "action"},
            {"label": "주사 후에도 숨이 계속 참", "query": "에피네프린 주사를 맞았는데도 숨이 계속 차고 호전이 없어요", "urgent": True, "category": "worsen"},
            {"label": "어지럽고 의식이 흐려짐", "query": "환자가 창백하고 어지러우며 의식이 흐려지려고 해요", "urgent": True, "category": "worsen"},
            {"label": "주사 후 어떤 자세 유지?", "query": "에피네프린 주사 후 환자를 눕혀야 하나요 앉혀야 하나요?", "urgent": False, "category": "action"},
        ],
    ),
    (
        "burn_blister_stage",
        ("물집", "수포"),
        [
            {"label": "물집이 이미 터져 벗겨짐", "query": "화상 물집이 이미 터져서 피부가 벗겨졌는데 어떻게 덮어두나요?", "urgent": False, "category": "action"},
            {"label": "찬물 몇 분 이상 식히나요?", "query": "화상 부위를 흐르는 찬물로 정확히 몇 분 이상 식혀야 하나요?", "urgent": False, "category": "action"},
            {"label": "연고·얼음·바셀린 발라도 되나", "query": "화상 부위에 얼음이나 연고를 발라도 되나요?", "urgent": False, "category": "caution"},
            {"label": "병원 꼭 가야 하는 화상 기준", "query": "2도 물집 화상이나 손·얼굴 화상은 꼭 병원에 가야 하나요?", "urgent": True, "category": "worsen"},
        ],
    ),
    (
        "bleeding_soaked_stage",
        ("배어", "배어나", "거즈로 눌러", "지혈이 안"),
        [
            {"label": "피 젖은 거즈 떼고 바꾸나요?", "query": "거즈가 피에 다 젖었는데 떼고 새 거즈로 바꿔야 하나요?", "urgent": False, "category": "caution"},
            {"label": "팔다리 끈으로 묶어도 되나요?", "query": "피가 안 멈출 때 지혈대처럼 팔다리를 끈으로 묶어야 하나요?", "urgent": False, "category": "caution"},
            {"label": "창백·식은땀·어지럼증(쇼크)", "query": "피를 많이 흘린 환자가 창백하고 식은땀을 흘리며 어지러워해요", "urgent": True, "category": "worsen"},
            {"label": "지혈 후 상처 세척·소독법", "query": "출혈이 멈춘 뒤 물로 씻거나 소독약을 발라도 되나요?", "urgent": False, "category": "action"},
        ],
    ),
)

_DEFAULT_FOLLOWUPS: list[dict[str, Any]] = [
    {"label": "의식·호흡이 없어짐", "query": "방금 환자가 의식을 잃고 숨을 안 쉬어요!", "urgent": True, "category": "worsen"},
    {"label": "증상이 점점 심해짐", "query": "증상이 점점 더 심해지고 있어요. 즉시 119를 불러야 하나요?", "urgent": True, "category": "worsen"},
    {"label": "절대 하면 안 되는 금기", "query": "이 상황에서 절대 하면 안 되는 금기사항과 주의점을 알려주세요", "urgent": False, "category": "caution"},
]


def _already_asked_followup(item: dict[str, Any], recent_user_texts: list[str]) -> bool:
    """사용자가 직전 턴들에서 이미 탭하거나 질문한 항목은 중복 노출하지 않도록 필터링합니다."""
    if not recent_user_texts:
        return False
    item_query_norm = _normalize_text(str(item.get("query") or ""))
    item_label_norm = _normalize_text(str(item.get("label") or ""))
    item_label_compact = item_label_norm.replace(" ", "").replace("·", "").replace("?", "")

    for raw in recent_user_texts:
        u_norm = _normalize_text(raw)
        if not u_norm:
            continue
        if item_query_norm and (item_query_norm == u_norm or item_query_norm in u_norm):
            return True
        u_compact = u_norm.replace(" ", "")
        if len(item_label_compact) >= 4 and item_label_compact in u_compact:
            return True
    return False


def build_suggested_followups(
    detected_situations: list[str] | None,
    *,
    is_ood: bool = False,
    question: str = "",
    chat_history: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """탐지된 상황과 현재 턴 세부 단계(Sub-Stage)·대화 이력에 맞춰 구체적인 1탭 후속 버튼을 반환합니다."""
    if is_ood:
        return []

    situations = [str(s).strip().lower() for s in (detected_situations or []) if str(s).strip()]
    if "panic_rescue" in situations:
        return [dict(item) for item in _SITUATION_FOLLOWUPS["panic_rescue"]]

    # 직전 사용자 질문 이력(현재 질문 + 최근 3개 user 턴) 수집
    recent_user_texts: list[str] = []
    if question and question.strip():
        recent_user_texts.append(question.strip())
    for turn in reversed(chat_history or []):
        if str(turn.get("role") or "").lower() == "user":
            content = str(turn.get("content") or "").strip()
            if content:
                recent_user_texts.append(content)
            if len(recent_user_texts) >= 4:
                break

    merged: list[dict[str, Any]] = []
    seen_labels: set[str] = set()

    def _add_candidate(item: dict[str, Any]) -> None:
        label = str(item.get("label") or "")
        if not label or label in seen_labels:
            return
        if _already_asked_followup(item, recent_user_texts):
            return
        seen_labels.add(label)
        merged.append(dict(item))

    # 1) 현재 질문의 세부 단계(예: AED 도착, 호흡 회복, 영아 기도폐쇄, 에피네프린 주사, 물집, 거즈 배어나옴) 우선 분기
    cur_norm = _normalize_text(question)
    cur_compact = cur_norm.replace(" ", "")
    if cur_norm:
        for stage_name, cues, stage_items in _SUBSTAGE_RULES:
            # 영아 기도폐쇄 분기는 choking 맥락일 때만 적용
            if stage_name == "infant_choking_stage" and "choking" not in situations:
                continue
            if any(_matches_phrase(cur_norm, cur_compact, cue) for cue in cues):
                for item in stage_items:
                    _add_candidate(item)
                break

    # 2) 탐지된 상황별 구체 후속 버튼 채우기 (복합 증상은 상위 2개 상황에서 균형 조합)
    if len(merged) < 4:
        if len(situations) >= 2:
            for sit in situations[:2]:
                added_for_sit = 0
                for item in _SITUATION_FOLLOWUPS.get(sit, []):
                    before = len(merged)
                    _add_candidate(item)
                    if len(merged) > before:
                        added_for_sit += 1
                    if added_for_sit >= 2 or len(merged) >= 4:
                        break
        elif len(situations) == 1:
            for item in _SITUATION_FOLLOWUPS.get(situations[0], []):
                _add_candidate(item)
                if len(merged) >= 4:
                    break

    if not merged:
        for item in _DEFAULT_FOLLOWUPS:
            _add_candidate(item)
    if not merged:
        return [dict(item) for item in _DEFAULT_FOLLOWUPS]
    return merged[:4]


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
