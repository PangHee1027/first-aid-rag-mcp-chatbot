from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from src.api.main import create_app
from src.services.vision_analyzer import (
    MAX_IMAGE_BYTES,
    VisionAnalysisError,
    analyze_snapshot_image,
)

# 1x1 최소 유효 PNG 바이너리
_TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)


class _FakeVisionCompletions:
    def __init__(self, payload: dict) -> None:
        self.payload = payload
        self.last_kwargs: dict = {}

    def create(self, **kwargs):
        self.last_kwargs = kwargs
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=json.dumps(self.payload, ensure_ascii=False)
                    )
                )
            ]
        )


class _FakeOpenAIClient:
    def __init__(self, payload: dict) -> None:
        self.completions = _FakeVisionCompletions(payload)
        self.chat = SimpleNamespace(completions=self.completions)


def test_vision_validation_rejects_empty_bad_ext_and_oversize() -> None:
    with pytest.raises(VisionAnalysisError) as exc_empty:
        analyze_snapshot_image(b"", filename="burn.jpg", content_type="image/jpeg")
    assert exc_empty.value.status_code == 400

    with pytest.raises(VisionAnalysisError) as exc_ext:
        analyze_snapshot_image(b"not an image", filename="doc.pdf", content_type="application/pdf")
    assert exc_ext.value.status_code == 400

    with pytest.raises(VisionAnalysisError) as exc_big:
        analyze_snapshot_image(
            _TINY_PNG + (b"\x00" * MAX_IMAGE_BYTES),
            filename="huge.png",
            content_type="image/png",
        )
    assert exc_big.value.status_code == 413


def test_vision_analyze_medical_snapshot_in_memory() -> None:
    fake_client = _FakeOpenAIClient(
        {
            "is_medical_relevant": True,
            "visual_summary": "손등 부위에 피부 발적과 투명한 물집(수포)이 관찰됩니다.",
            "observed_signs": ["피부 발적", "수포(물집) 형성"],
            "suspected_category": "burns",
            "severity_hint": "urgent",
            "confidence": "high",
            "rag_query": "뜨거운 물에 데여 손등에 발적과 물집이 생겼을 때 응급처치 방법을 알려주세요.",
            "caution_note": "사진 관찰은 참고용이며 의학적 진단이 아닙니다.",
        }
    )

    res = analyze_snapshot_image(
        _TINY_PNG,
        filename="hand_burn.png",
        content_type="image/png",
        user_note="뜨거운 물을 쏟았어요",
        client=fake_client,
    )

    assert res["is_medical_relevant"] is True
    assert res["suspected_category"] == "burns"
    assert res["severity_hint"] == "urgent"
    assert res["stored_on_disk"] is False
    assert "물집" in res["visual_summary"]
    assert "뜨거운 물을 쏟았어요" in res["rag_query"]
    assert fake_client.completions.last_kwargs["messages"][1]["content"][1]["image_url"]["url"].startswith(
        "data:image/png;base64,"
    )


def test_vision_analyze_non_medical_photo_marked_ood() -> None:
    fake_client = _FakeOpenAIClient(
        {
            "is_medical_relevant": False,
            "visual_summary": "책상 위 커피잔이 찍힌 일반 일상 사진으로 보입니다.",
            "observed_signs": [],
            "suspected_category": "non_medical",
            "severity_hint": "standard",
            "confidence": "high",
            "rag_query": "",
            "caution_note": "응급처치 관련 신체 증상이나 외상 사진을 올려주세요.",
        }
    )

    res = analyze_snapshot_image(
        _TINY_PNG,
        filename="coffee.png",
        content_type="image/png",
        client=fake_client,
    )

    assert res["is_medical_relevant"] is False
    assert res["suspected_category"] == "non_medical"
    assert res["severity_hint"] == "standard"
    assert res["rag_query"] == ""
    assert res["stored_on_disk"] is False


def test_fastapi_vision_analyze_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    import src.services.vision_analyzer as va

    def _fake_analyze(image_bytes: bytes, **kwargs):
        assert image_bytes == _TINY_PNG
        assert kwargs.get("user_note") == "벌에 쏘여서 부었어요"
        return {
            "is_medical_relevant": True,
            "visual_summary": "피부에 국소적인 발적과 부종이 관찰됩니다.",
            "observed_signs": ["국소 발적", "피부 부종"],
            "suspected_category": "bites_stings",
            "severity_hint": "urgent",
            "confidence": "medium",
            "rag_query": "벌에 쏘여 피부가 붓고 발적이 있을 때 응급처치 방법을 알려주세요.",
            "caution_note": "호흡곤란·목 부종이 동반되면 즉시 119에 신고하세요.",
            "model": "gpt-6-luna",
            "elapsed_ms": 512.0,
            "bytes_received": len(image_bytes),
            "stored_on_disk": False,
        }

    monkeypatch.setattr(va, "analyze_snapshot_image", _fake_analyze)

    app = create_app()
    client = TestClient(app)
    resp = client.post(
        "/api/v1/vision/analyze",
        files={"file": ("sting.png", _TINY_PNG, "image/png")},
        data={"note": "벌에 쏘여서 부었어요"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_medical_relevant"] is True
    assert body["suspected_category"] == "bites_stings"
    assert body["stored_on_disk"] is False


def test_standalone_new_topic_does_not_leak_previous_turn_context() -> None:
    """직전 턴(벌 쏘임·호흡곤란 경고) 이후 완전히 다른 주제(손등 화상) 질문 시 이전 맥락이 프롬프트에 섞이지 않아야 한다."""
    from src.rag.graph import run_qa_graph
    from src.rag.mcp_client import MCPClientWrapper, MCPToolResult
    from src.rag.schemas import UserQuery

    captured_prompts: list[str] = []

    class _BurnStubMCP(MCPClientWrapper):
        def __init__(self) -> None:
            super().__init__()

        def call_tool(self, tool_name: str, arguments=None) -> MCPToolResult:
            _ = (tool_name, arguments)
            return MCPToolResult(
                success=True,
                source="mcp",
                data={
                    "chunks": [
                        {
                            "chunk_id": "EXT-03_0001",
                            "text": "화상 부위는 흐르는 찬물로 20분 이상 식히고 물집은 터뜨리지 않습니다.",
                            "doc_name": "화상",
                            "source_type": "external",
                            "page": "응급처치",
                            "score": 0.72,
                            "metadata": {"lexical_overlap": 0.35, "rrf_score": 0.04},
                        }
                    ]
                },
                message="ok",
            )

    class _CapturingLLM:
        def complete(self, system_prompt: str, user_prompt: str) -> str:
            _ = system_prompt
            captured_prompts.append(user_prompt)
            return "손등 화상은 흐르는 찬물로 20분 이상 식히고 물집은 터뜨리지 마세요. [출처 1] 화상"

    previous_history = [
        {
            "role": "user",
            "content": "벌에 쏘이고 눈꺼풀이 부었어요 어떻게 해야해?",
        },
        {
            "role": "assistant",
            "content": "### 즉시 확인 / 119 신고 기준\n호흡곤란, 목이 막히는 느낌이나 목 부종이 있으면 즉시 119에 신고하세요.",
            "route_taken": "rag",
        },
    ]

    resp = run_qa_graph(
        UserQuery(
            question="손등과 손가락에 물집이 생기고 피부가 벗겨진 화상을 입었을 때의 공식 응급처치 방법은 무엇인가요?",
            chat_history=previous_history,
            patient_context={
                "notes": "눈앞 관찰: 호흡곤란 · 목 부종",
                "visual_observation": "손등과 손가락 일부에 붉고 번들거리는 피부 손상과 물집이 보입니다.",
            },
        ),
        llm_client=_CapturingLLM(),
        mcp_client=_BurnStubMCP(),
        enable_llm_grading=True,
    )

    assert resp.route_taken == "rag"
    assert resp.call_119 is False
    assert len(captured_prompts) == 1
    assert "[최근 대화 맥락" not in captured_prompts[0]
    assert "목 부종" not in captured_prompts[0]
    assert "벌에 쏘이고" not in captured_prompts[0]
    assert "눈꺼풀" not in captured_prompts[0]
    assert "손등과 손가락 일부에" in captured_prompts[0]


def test_respiratory_worsening_after_allergy_merges_context_without_cpr_false_banner() -> None:
    """땅콩 알레르기 대화 중 '점점 숨 쉬기 힘들어하는거 같아' 보고 시 CPR 오배너 없이 맥락을 유지하고 급성 호흡곤란(RF-12)+아나필락시스로 응답해야 한다."""
    from src.rag.graph import run_qa_graph
    from src.rag.mcp_client import MCPClientWrapper, MCPToolResult
    from src.rag.schemas import UserQuery
    from src.services.protocol_lookup import assess_triage

    # 1) 단독 '점점 숨 쉬기 힘들어하는거 같아'가 심정지(RF-01 가슴압박)가 아닌 RF-12로 분류되는지 검증
    solo = assess_triage("점점 숨 쉬기 힘들어하는거 같아")
    assert solo.call_119 is True
    rf_ids = [rf.rule_id for rf in solo.red_flags]
    assert "RF-12" in rf_ids
    assert "RF-01" not in rf_ids

    # 2) 땅콩 알레르기 직전 턴 뒤 '점점 숨 쉬기 힘들어하는거 같아' -> followup_merge로 아나필락시스 맥락 유지 검증
    class _AnaphylaxisStubMCP(MCPClientWrapper):
        def __init__(self) -> None:
            super().__init__()

        def call_tool(self, tool_name: str, arguments=None) -> MCPToolResult:
            _ = (tool_name, arguments)
            return MCPToolResult(
                success=True,
                source="mcp",
                data={
                    "chunks": [
                        {
                            "chunk_id": "EXT-22_0003",
                            "text": "아나필락시스로 호흡곤란이 생기면 즉시 119에 신고하고 처방된 에피네프린 자가주사기를 사용합니다.",
                            "doc_name": "아나필락시스",
                            "source_type": "external",
                            "page": "응급처치",
                            "score": 0.78,
                            "metadata": {"lexical_overlap": 0.30, "rrf_score": 0.04},
                        }
                    ]
                },
                message="ok",
            )

    class _StubLLM:
        def complete(self, system_prompt: str, user_prompt: str) -> str:
            _ = (system_prompt, user_prompt)
            return "즉시 119에 신고하고 에피네프린 자가주사기 사용을 도우세요. [출처 1] 아나필락시스"

    history = [
        {
            "role": "user",
            "content": "샌드위치를 먹고 저상태가 되었어, 들어보니까 땅콩 알레르기가 있다는거 같아",
        },
        {
            "role": "assistant",
            "content": "땅콩 알레르기 반응이 의심됩니다. 즉시 119 신고를 준비하세요.",
            "route_taken": "rag",
        },
    ]

    resp = run_qa_graph(
        UserQuery(question="점점 숨 쉬기 힘들어하는거 같아", chat_history=history),
        llm_client=_StubLLM(),
        mcp_client=_AnaphylaxisStubMCP(),
        enable_llm_grading=True,
    )
    assert resp.route_taken == "rag"
    assert resp.is_refused is False
    assert resp.call_119 is True
    assert "anaphylaxis" in resp.detected_situations
    assert not any("가슴압박(성인 약 5cm" in rf for rf in resp.red_flags)


def test_choking_followup_permission_question_inherits_critical_119_context() -> None:
    """기도폐쇄 진행 중 '입안이 안 보이는데 손가락 넣어서 꺼내도 되나요?' 후속 질문이 followup_merge로 119 위급 맥락을 유지해야 한다."""
    from src.rag.graph import _resolve_multiturn_query
    from src.services.protocol_lookup import assess_triage

    history = [
        {"role": "user", "content": "성인이고 말을 못 하면서 목을 움켜쥐고 있어요"},
        {
            "role": "assistant",
            "content": "심각한 기도폐쇄입니다. 즉시 119 신고를 요청하고 등 두드리기 5회와 복부 밀어내기 5회를 반복하세요.",
            "route_taken": "rag",
        },
    ]
    merged, mode, escalated = _resolve_multiturn_query(
        "입안이 안 보이는데 손가락 넣어서 꺼내도 되나요?",
        chat_history=history,
        patient_context={},
    )
    assert mode == "followup_merge"
    assert escalated is False
    triage = assess_triage(merged)
    assert triage.call_119 is True
    assert triage.emergency_level == "critical_119"
    assert "choking" in triage.detected_situations or bool(triage.red_flags)


def test_bites_protocol_separates_mild_sting_from_snakebite_and_anaphylaxis() -> None:
    """경미한 국소 벌 쏘임은 과잉 119 배너 없이 urgent(call_119=False), 독사 물림·전신 알레르기 동반은 call_119=True여야 한다."""
    from src.services.protocol_lookup import assess_triage

    mild = assess_triage("벌에 가볍게 쏘여서 손등이 조금 부었는데 얼음찜질 해도 되나요?")
    assert mild.call_119 is False
    assert mild.emergency_level == "urgent"
    assert "bites_stings" in mild.detected_situations

    snake = assess_triage("등산하다가 독사에 물렸는데 어떻게 해야 하나요?")
    assert snake.call_119 is True
    assert snake.emergency_level == "critical_119"

    severe_bee = assess_triage("벌에 쏘였는데 목이 붓고 숨이 차요")
    assert severe_bee.call_119 is True
    assert severe_bee.emergency_level == "critical_119"




