from __future__ import annotations

import json
import pytest

from config.settings import LLMConfig, MCPConfig, RetrievalConfig, RuntimeConfig, Settings
from src.rag.graph import run_qa_graph
from src.rag.mcp_client import MCPClientWrapper, MCPToolResult
from src.rag.schemas import UserQuery
from src.services.protocol_lookup import (
    assess_triage,
    build_suggested_followups,
    needs_llm_dialect_normalization,
    normalize_field_query,
)
from src.services.voice_transcriber import (
    VoiceTranscriptionError,
    is_noise_or_hallucination,
    transcribe_audio_bytes,
)


def _build_test_settings() -> Settings:
    return Settings(
        llm=LLMConfig(
            openai_api_key="test-key",
            base_llm_model="gpt-4o-mini",
            use_fine_tuned=False,
        ),
        retrieval=RetrievalConfig(min_relevance_score=0.5, max_rewrite_loops=1),
        mcp=MCPConfig(enabled=True),
        runtime=RuntimeConfig(app_env="test"),
    )


class _DialectNormStubLLM:
    """조건부 경량 사투리 정규화 폴백과 일반 응답 생성을 분리 처리하는 스텁 LLM."""

    def __init__(self, normalized_medical_query: str) -> None:
        self.normalized_medical_query = normalized_medical_query
        self.calls: list[tuple[str, str]] = []

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        self.calls.append((system_prompt, user_prompt))
        if "질의 정규화기" in system_prompt:
            return json.dumps(
                {
                    "is_medical": True,
                    "normalized": self.normalized_medical_query,
                },
                ensure_ascii=False,
            )
        return (
            "### 즉시 확인 / 119 신고 기준\n즉시 119에 신고하세요.\n\n"
            "### 단계별 응급처치 방법\n1. 환자를 안정시키세요.\n2. 구급대 도착까지 호흡을 관찰하세요. [출처 1]"
        )


class _SimpleMCPStub(MCPClientWrapper):
    def __init__(self) -> None:
        super().__init__(config=MCPConfig(enabled=True))

    def call_tool(self, tool_name: str, arguments=None) -> MCPToolResult:
        _ = (tool_name, arguments)
        return MCPToolResult(
            success=True,
            source="mcp",
            data={
                "chunks": [
                    {
                        "chunk_id": "EXT-01_chest",
                        "text": "가슴통증·심근경색 의심 증상이면 직접 운전하지 말고 즉시 119에 신고하세요.",
                        "doc_name": "2025년 한국 심폐소생술 가이드라인",
                        "source_type": "external",
                        "score": 0.85,
                    }
                ]
            },
            message="ok",
        )


@pytest.mark.parametrize(
    ("raw_query", "expected_situation", "expect_119"),
    [
        ("숨안숴여 어떻게해요", "cpr", True),
        ("슴이안쉬어져요 빨리요", "cpr", True),
        ("피가안멈쳐요 계속나와요", "bleeding", True),
        ("목에걸렷어 숨이막혀요", "choking", True),
        ("화산입엇어요 물집이 생겼어요", "burns", False),
        ("심페소생술 방법 알려주세요", "cpr", True),
        ("뇌졸증 증상 같아요 말이 어눌해요", "stroke", True),
        ("아나필락시수 입술이 부엇어요", "anaphylaxis", True),
    ],
)
def test_zero_ms_typo_normalization_triage(
    raw_query: str,
    expected_situation: str,
    expect_119: bool,
) -> None:
    """패닉 오타·받침 누락·띄어쓰기 생략 질의가 0ms 규칙으로 정확히 프로토콜/119 매칭되어야 한다."""
    assessment = assess_triage(raw_query)
    assert assessment.is_ood is False
    assert expected_situation in assessment.detected_situations, (
        f"raw={raw_query}, repaired={normalize_field_query(raw_query)}, got={assessment.detected_situations}"
    )
    assert assessment.call_119 is expect_119


@pytest.mark.parametrize(
    ("dialect_query", "expected_situation", "expect_119", "expect_clarify"),
    [
        ("아부지가 까무러쳐부렀어", "syncope", False, True),
        ("피가 마이 난다 안 그쳐", "bleeding", True, False),
        ("숨이 콱 막히뿌따 어떡하노", "choking", True, False),
        ("끓는 물에 데었는데 물집 째뿌도 되나", "burns", False, False),
        ("애가 축 늘어졌어", "syncope", False, True),
    ],
)
def test_zero_ms_regional_dialect_triage(
    dialect_query: str,
    expected_situation: str,
    expect_119: bool,
    expect_clarify: bool,
) -> None:
    """경상·전라 등 지역 사투리 응급 발화가 0ms 규칙으로 누락 없이 트리아지되어야 한다."""
    assessment = assess_triage(dialect_query)
    assert assessment.is_ood is False
    assert expected_situation in assessment.detected_situations
    assert assessment.call_119 is expect_119
    assert (assessment.clarification is not None) is expect_clarify


@pytest.mark.parametrize(
    "panic_query",
    [
        "어떡해 어떡해 빨리 도와주세요!!",
        "큰일났어요 빨리요!!",
        "살려주세요 어떻게 해야 해요",
    ],
)
def test_panic_only_utterance_triggers_panic_rescue_and_119(panic_query: str) -> None:
    """증상 단어 없이 패닉·도움 요청만 입력한 경우 119 신고 + 6대 증상 구제 버튼이 즉시 제공되어야 한다."""
    cfg = _build_test_settings()
    resp = run_qa_graph(UserQuery(question=panic_query), settings=cfg)

    assert resp.is_refused is False
    assert resp.route_taken == "clarify"
    assert resp.needs_clarification is True
    assert resp.call_119 is True
    assert resp.emergency_level == "critical_119"
    assert "panic_rescue" in resp.detected_situations
    assert len(resp.suggested_followups) == 6
    labels = [item["label"] for item in resp.suggested_followups]
    assert "의식·반응 없음" in labels
    assert "숨을 안 쉬어요" in labels


@pytest.mark.parametrize(
    "figurative_query",
    [
        "시험 망쳐서 살려줘",
        "월요일 출근 살려줘",
        "지갑이 심정지 상태야",
        "지금 내 옆에 짝 사랑에게 선 그어져서 눈물을 흘리며 쓰러져 가는 사람이 있어.",
    ],
)
def test_panic_rescue_never_hijacks_figurative_ood(figurative_query: str) -> None:
    """비유적 OOD 문장은 패닉 구제(panic_rescue)로 오분류되지 않고 기존 OOD 방어를 유지해야 한다."""
    assessment = assess_triage(figurative_query)
    assert "panic_rescue" not in assessment.detected_situations
    assert assessment.call_119 is False


def test_conditional_llm_dialect_fallback_triggers_only_when_unmatched() -> None:
    """0ms 사전에 없는 희귀 사투리/자모 깨짐 입력만 조건부 LLM 정규화 폴백이 작동해야 한다."""
    heavy_dialect = "아부지가 ㄱㅏㅅㅡㅁ 움켜쥐고 억수로 아파허요!!"
    assert needs_llm_dialect_normalization(heavy_dialect) is True
    assert needs_llm_dialect_normalization("화상 응급처치 알려주세요") is False

    cfg = _build_test_settings()
    stub_llm = _DialectNormStubLLM("아버지가 가슴통증이 심하고 가슴을 쥐어짜듯 아파해요")
    resp = run_qa_graph(
        UserQuery(question=heavy_dialect),
        settings=cfg,
        mcp_client=_SimpleMCPStub(),
        llm_client=stub_llm,
    )
    assert resp.call_119 is True
    assert resp.emergency_level == "critical_119"
    assert any("norm_llm(repaired=True)" in step for step in resp.trace_steps)


@pytest.mark.parametrize(
    ("noise_text", "expected_noise"),
    [
        ("시청해주셔서 감사합니다.", True),
        ("MBC 뉴스 이덕영입니다.", True),
        ("구독과 좋아요 알림 설정 부탁드립니다", True),
        ("Thank you for watching!", True),
        ("아...", True),
        ("으으으", True),
        ("숨을 안 쉬어요", False),
        ("화상 입었어요", False),
        ("도와주세요", False),
    ],
)
def test_stt_noise_hallucination_filter(noise_text: str, expected_noise: bool) -> None:
    assert is_noise_or_hallucination(noise_text) is expected_noise


def test_transcribe_audio_blocks_noise_hallucination_with_422() -> None:
    class _HallucinatingAudioAPI:
        def create(self, **kwargs):
            _ = kwargs
            return type("Resp", (), {"text": "시청해주셔서 감사합니다."})()

    class _FakeOpenAI:
        def __init__(self) -> None:
            self.audio = type("Audio", (), {"transcriptions": _HallucinatingAudioAPI()})()

    with pytest.raises(VoiceTranscriptionError) as exc_info:
        transcribe_audio_bytes(
            b"fake-m4a-bytes",
            filename="voice.m4a",
            openai_client=_FakeOpenAI(),
        )
    assert exc_info.value.status_code == 422
    assert "시끄러워" in exc_info.value.message


def test_dynamic_suggested_followups_vary_by_situation_and_compound() -> None:
    """탐지된 상황(단일/복합/OOD)에 따라 상황 맞춤형 다음 예측 증상 버튼이 달라져야 한다."""
    cpr_items = build_suggested_followups(["cpr"])
    anaph_items = build_suggested_followups(["anaphylaxis"])
    compound_items = build_suggested_followups(["cpr", "bleeding"])
    ood_items = build_suggested_followups([], is_ood=True)

    assert any("AED" in item["label"] for item in cpr_items)
    assert any("에피네프린" in item["label"] for item in anaph_items)
    assert len(compound_items) == 4
    assert any("AED" in item["label"] for item in compound_items)
    assert any("피가" in item["label"] or "어지러움" in item["label"] or "식은땀" in item["label"] for item in compound_items)
    assert ood_items == []


def test_substage_followup_progression_and_already_asked_deduplication() -> None:
    """후속 턴에서 세부 단계(AED·에피네프린·영아·물집)로 자동 분기되고 이미 물어본 버튼은 제외되어야 한다."""
    # 1) CPR -> 'AED 도착했어요' 클릭 직후: AED 세부 버튼(패드 위치·물기·전기충격 직후)으로 진화
    aed_next = build_suggested_followups(
        ["cpr"],
        question="자동심장충격기(AED)가 도착했는데 어떻게 사용하나요?",
        chat_history=[{"role": "user", "content": "숨을 안 쉬어요"}],
    )
    aed_labels = [item["label"] for item in aed_next]
    assert "AED 도착했어요" not in aed_labels
    assert any("패드" in label for label in aed_labels)
    assert any("물기" in label for label in aed_labels)

    # 2) 아나필락시스 -> 에피네프린 질문 직후: 옷 위 주사·주사 후 숨참 버튼으로 진화
    epi_next = build_suggested_followups(
        ["anaphylaxis"],
        question="에피네프린 자가주사기가 있는데 어느 부위에 어떻게 주사하나요?",
    )
    epi_labels = [item["label"] for item in epi_next]
    assert any("옷 위로" in label for label in epi_labels)
    assert any("주사 후" in label for label in epi_labels)

    # 3) 기존 미매핑이던 25종 프로토콜(코피·온열질환·안외상·치아외상·소아 발열)도 구체 버튼 제공
    for sit, expected_keyword in [
        ("epistaxis", "고개"),
        ("heat_illness", "체온"),
        ("eye_trauma", "화학"),
        ("dental_trauma", "보관"),
        ("pediatric_fever", "경련"),
    ]:
        items = build_suggested_followups([sit])
        assert any(expected_keyword in item["label"] for item in items), f"{sit}: {items}"


def test_sticky_119_preserves_critical_level_on_same_topic_and_resets_on_new_topic() -> None:
    """같은 응급 상황의 후속 질문에서는 critical_119를 유지하고, 완전히 새 주제 전환 시에는 새로 트리아지한다."""
    cfg = _build_test_settings()
    stub_mcp = _SimpleMCPStub()
    stub_llm = _DialectNormStubLLM("")

    bleeding_history = [
        {"role": "user", "content": "피가 멈추지 않고 계속 나요"},
        {
            "role": "assistant",
            "content": "즉시 119에 신고하고 직접 압박하세요.",
            "route_taken": "rag",
            "emergency_level": "critical_119",
            "call_119": True,
            "detected_situations": ["bleeding"],
        },
    ]

    # 1) 같은 출혈 상황의 후속 확인 질문 -> urgent로 떨어지지 않고 critical_119 유지!
    same_topic = run_qa_graph(
        UserQuery(
            question="지혈이 된 뒤 물로 씻거나 소독약(빨간약)을 발라도 되나요?",
            chat_history=bleeding_history,
        ),
        settings=cfg,
        mcp_client=stub_mcp,
        llm_client=stub_llm,
    )
    assert same_topic.call_119 is True
    assert same_topic.emergency_level == "critical_119"
    assert "bleeding" in same_topic.detected_situations
    assert any("sticky_119(inherited=True)" in step for step in same_topic.trace_steps)

    # 2) 완전히 다른 경증 새 주제(코피) -> 이전 bleeding의 critical_119를 강제 상속하지 않음
    mild_new = run_qa_graph(
        UserQuery(
            question="코피가 날 때는 고개를 숙여야 하나요?",
            chat_history=bleeding_history,
        ),
        settings=cfg,
        mcp_client=stub_mcp,
        llm_client=stub_llm,
    )
    assert "epistaxis" in mild_new.detected_situations
    assert "bleeding" not in mild_new.detected_situations
    assert mild_new.call_119 is False

    # 3) 완전히 다른 위급 새 주제(독극물) -> 새 레드플래그(poisoning)로 fresh critical_119 선언
    critical_new = run_qa_graph(
        UserQuery(
            question="아이가 락스를 마셨어요 어떻게 해요?",
            chat_history=bleeding_history,
        ),
        settings=cfg,
        mcp_client=stub_mcp,
        llm_client=stub_llm,
    )
    assert critical_new.call_119 is True
    assert critical_new.emergency_level == "critical_119"
    assert "poisoning" in critical_new.detected_situations
    assert "bleeding" not in critical_new.detected_situations


def test_chemical_electrical_extensive_burns_trigger_rf13_while_small_hand_burn_stays_urgent() -> None:
    """화학·전기·광범위 화상은 즉시 119(RF-13)로 격상되고, 일반 손 화상은 기존대로 urgent를 유지해야 한다."""
    # 1) 화학약품 쏟음(사용자 실전 테스트 문장) -> RF-13 + burns + critical_119
    chem_spill = assess_triage("이거 화학약품 쏟고나서 이렇게 됐어")
    assert chem_spill.call_119 is True
    assert chem_spill.emergency_level == "critical_119"
    assert "burns" in chem_spill.detected_situations
    assert any(rf.rule_id == "RF-13" for rf in chem_spill.red_flags)

    # 2) 전기·화학 화상 / 광범위 화상 버튼 -> RF-13 + critical_119
    elec_burn = assess_triage("전기나 화학 약품에 의한 화상이에요")
    assert elec_burn.call_119 is True
    assert any(rf.rule_id == "RF-13" for rf in elec_burn.red_flags)

    wide_burn = assess_triage("얼굴이나 손에 화상을 입었고 범위가 넓어요")
    assert wide_burn.call_119 is True
    assert any(rf.rule_id == "RF-13" for rf in wide_burn.red_flags)

    # 3) 일반 손·얼굴 화상(광범위/화학/전기 아님) -> 기존대로 urgent (call_119=False) 유지
    small_hand = assess_triage("손등과 손가락에 물집과 붉은 손상이 보이는 화상은 어떻게 응급처치하나요?")
    assert small_hand.emergency_level == "urgent"
    assert small_hand.call_119 is False
    assert "burns" in small_hand.detected_situations


@pytest.mark.parametrize(
    ("ambiguous_query", "expected_situation", "expected_rule_id"),
    [
        ("저혈당인 것 같아요", "hypoglycemia", "CLARIFY-HYPOGLYCEMIA"),
        ("눈을 다쳤어요", "eye_trauma", "CLARIFY-EYE-TRAUMA"),
        ("더위 먹은 것 같아요", "heat_illness", "CLARIFY-HEAT-ILLNESS"),
        ("아이가 열이 나요", "pediatric_fever", "CLARIFY-PEDIATRIC-FEVER"),
        ("벌레에 물렸어요", "bites_stings", "CLARIFY-BITES-STINGS"),
        ("손을 베여서 피가 나요", "bleeding", "CLARIFY-BLEEDING"),
        ("뼈가 부러진 것 같아요", "fracture", "CLARIFY-FRACTURE"),
        ("머리를 부딪혔어요", "head_trauma", "CLARIFY-HEAD-TRAUMA"),
        ("추위에 오래 있었어요", "cold_injury", "CLARIFY-COLD-INJURY"),
        ("앞니를 부딪혔어요", "dental_trauma", "CLARIFY-DENTAL-TRAUMA"),
        ("천식 발작이 왔어요", "asthma", "CLARIFY-ASTHMA"),
    ],
)
def test_expanded_11_clarification_rules_trigger_with_followup_buttons(
    ambiguous_query: str,
    expected_situation: str,
    expected_rule_id: str,
) -> None:
    """처치가 정반대로 갈리는 11종 모호 입력은 간결 되묻기와 상황별 1탭 선택 버튼을 즉시 제공해야 한다."""
    assessment = assess_triage(ambiguous_query)
    assert assessment.is_ood is False
    assert assessment.clarification is not None
    assert assessment.clarification.rule_id == expected_rule_id
    assert expected_situation in assessment.detected_situations
    followups = build_suggested_followups(assessment.detected_situations)
    assert len(followups) >= 2


@pytest.mark.parametrize(
    "specific_query",
    [
        "저혈당 응급처치 방법 알려주세요",
        "세제가 눈에 들어갔어요",
        "독사에 물렸어요",
        "피가 멈추지 않고 계속 나요",
        "머리 부딪히고 구토를 해요",
        "뼈가 피부 밖으로 튀어나왔어요",
        "앞니가 완전히 빠졌어요 보관법 알려줘",
        "천식 흡입기를 썼는데도 숨쉬기가 힘들어요",
    ],
)
def test_specific_or_howto_queries_never_over_clarify(specific_query: str) -> None:
    """핵심 조건이 이미 명시되었거나 방법 질문인 경우 불필요한 되묻기를 건너뛰어야 한다."""
    assessment = assess_triage(specific_query)
    assert assessment.clarification is None




