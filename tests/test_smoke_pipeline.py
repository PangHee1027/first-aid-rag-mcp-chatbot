from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.ui_app import execute_qa_with_guard
from config.settings import MCPConfig, get_settings
from src.evaluation.run_eval import evaluate_question, get_source_id, load_golden_qa
from src.finetuning.eval_ft_checkpoint import evaluate_checkpoint
from src.ingestion.validate import validate_chunks
from src.rag.mcp_client import MCPClientWrapper
from src.rag.schemas import Citation, QAResponse, UserQuery
from src.utils.exceptions import InputValidationError, MCPToolExecutionError, resolve_fallback_message
from src.utils.logger import SensitiveMaskingFilter, get_logger, mask_sensitive_text


def test_settings_loads_in_test_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    get_settings.cache_clear()

    settings = get_settings()
    assert settings.runtime.app_env == "test"
    assert settings.llm.openai_api_key == "test-dummy-key"
    assert settings.retrieval.rerank_top_k <= settings.retrieval.retrieval_top_k

    get_settings.cache_clear()


def test_logger_masks_sensitive_data(tmp_path: Path) -> None:
    secret_key = "sk-proj-1234567890abcdefghijklmnop"
    masked = mask_sensitive_text(f"token={secret_key} phone=010-1234-5678")
    assert secret_key not in masked
    assert "***REDACTED***" in masked
    assert "010-****-****" in masked
    assert "sk-***REDACTED***" in mask_sensitive_text(f"key {secret_key}")

    log_file = tmp_path / "test_app.log"
    logger = get_logger("smoke_test_logger")
    from logging.handlers import RotatingFileHandler

    file_handler = RotatingFileHandler(log_file, encoding="utf-8")
    file_handler.addFilter(SensitiveMaskingFilter())
    logger.addHandler(file_handler)
    try:
        logger.info("사용 키: %s", secret_key)
    finally:
        logger.removeHandler(file_handler)
        file_handler.close()

    written = log_file.read_text(encoding="utf-8")
    assert secret_key not in written
    assert "sk-***REDACTED***" in written


def test_exceptions_fallback_message() -> None:
    exc = InputValidationError("빈 질문")
    msg = resolve_fallback_message(exc)
    assert isinstance(msg, str) and len(msg) > 0

    mcp_exc = MCPToolExecutionError("타임아웃")
    assert "대체 검색" in resolve_fallback_message(mcp_exc)


def test_validate_chunks_detects_issues() -> None:
    chunks = [
        {
            "chunk_id": "c1",
            "text": "내부 규정 문서의 첫 번째 정상 청크입니다. 충분히 긴 내용을 담고 있습니다.",
            "metadata": {"source_type": "internal", "doc_name": "policy_v1.pdf"},
        },
        {
            "chunk_id": "c2",
            "text": "내부 규정 문서의 첫 번째 정상 청크입니다. 충분히 긴 내용을 담고 있습니다.",
            "metadata": {"source_type": "internal", "doc_name": "policy_v1.pdf"},
        },
        {
            "chunk_id": "c3",
            "text": "메타데이터 누락 청크입니다. 길이는 충분하지만 source_type이 없습니다.",
            "metadata": {"doc_name": "broken.pdf"},
        },
    ]

    report = validate_chunks(chunks)
    assert report.total_chunks == 3
    assert report.error_count == 1
    assert report.warning_count == 1
    assert any(i.code == "DUPLICATE_CHUNK" for i in report.issues)
    assert any(i.code == "MISSING_METADATA" for i in report.issues)


def test_mcp_client_fallback_when_tool_fails() -> None:
    def _failing_invoker(tool_name: str, args: dict[str, object]) -> object:
        raise RuntimeError(f"{tool_name} 일시 장애")

    def _fallback_handler(tool_name: str, args: dict[str, object]) -> dict[str, object]:
        return {"fallback_tool": tool_name, "query": args.get("query")}

    cfg = MCPConfig(enabled=True, transport="stdio", max_retries=1, timeout_sec=1.0)
    client = MCPClientWrapper(
        config=cfg,
        tool_invoker=_failing_invoker,
        fallback_fn=_fallback_handler,
    )
    res = client.call_tool("search_docs", {"query": "테스트 질의"})
    assert res.success is True
    assert res.source == "fallback"
    assert res.attempts == 2
    assert isinstance(res.data, dict)
    assert res.data["query"] == "테스트 질의"


def test_checkpoint_and_retrieval_eval_smoke(tmp_path: Path) -> None:
    val_file = tmp_path / "val.jsonl"
    val_rows = [
        {
            "id": "v1",
            "prompt": "화상 응급처치 요약",
            "output": "제공된 문서 근거에 따르면 흐르는 찬물로 20분 이상 식힙니다.",
            "is_refusal": False,
        },
        {
            "id": "v2",
            "prompt": "문서에 없는 질문",
            "output": "제공된 문서에서 해당 내용의 근거를 찾을 수 없어 답변하기 어렵습니다.",
            "is_refusal": True,
        },
    ]
    val_file.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in val_rows) + "\n",
        encoding="utf-8",
    )

    ckpt_summary = evaluate_checkpoint(val_file, checkpoint_label="smoke_ckpt")
    assert ckpt_summary.total_samples == 2
    assert ckpt_summary.format_compliance_rate == 1.0
    assert ckpt_summary.refusal_accuracy == 1.0

    golden_csv = tmp_path / "golden.csv"
    golden_csv.write_text(
        'question,expected_source_docs\n"화상 응급처치는?","EXT-03"\n',
        encoding="utf-8",
    )
    rows = load_golden_qa(golden_csv)
    assert len(rows) == 1
    assert rows[0]["expected_source_docs"] == {"EXT-03"}
    assert get_source_id({"id": "EXT-03_0001_abc", "metadata": {}}) == "EXT-03"

    class _DummyRetriever:
        def search(self, query: str, top_k: int = 5):
            _ = (query, top_k)
            return [{"id": "EXT-03_0011_x", "metadata": {"doc_id": "EXT-03"}}]

    eval_row = evaluate_question(_DummyRetriever(), "화상 응급처치는?", {"EXT-03"}, top_k=3)  # type: ignore[arg-type]
    assert eval_row["hit"] == 1.0
    assert eval_row["recall"] == 1.0
    assert eval_row["reciprocal_rank"] == 1.0


def test_ui_guard_handles_empty_and_valid_query() -> None:
    empty_res = execute_qa_with_guard("   ", model_mode="base")
    assert empty_res.is_refused is True
    assert empty_res.fallback_used is True

    def _ok_runner(query: UserQuery) -> QAResponse:
        return QAResponse(
            question=query.question,
            answer="테스트 정상 답변입니다.",
            citations=[Citation(doc_name="guide.pdf", source_type="external", score=0.85)],
            is_refused=False,
            model_mode=query.model_mode or "base",
            model_name="gpt-4o-mini",
            latency_ms=5.0,
        )

    ok_res = execute_qa_with_guard("테스트 질문입니다.", model_mode="base", runner=_ok_runner)
    assert ok_res.is_refused is False
    assert ok_res.model_mode == "base"
    assert len(ok_res.citations) == 1
