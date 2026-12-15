from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import time
from typing import Any, Callable

from src.utils.logger import get_logger

logger = get_logger(__name__)

# 거절 응답을 감지하기 위한 기본 키워드/패턴
DEFAULT_REFUSAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"근거.{0,15}(없|부족|찾지 못|확인.*어렵)"),
    re.compile(r"문서.{0,15}(없|포함.*않|확인.*어렵)"),
    re.compile(r"답변.{0,10}(어렵|불가)"),
    re.compile(r"추측.{0,10}(않|하지)"),
    re.compile(r"(?i)\b(cannot answer|insufficient evidence|not found in)\b"),
)

PredictorFn = Callable[[dict[str, Any]], str]


@dataclass
class CheckpointEvalSampleResult:
    """개별 검증 샘플 평가 결과."""

    sample_id: str
    expected_refusal: bool
    predicted_refusal: bool
    non_empty: bool
    format_valid: bool
    refusal_matched: bool
    char_count: int
    latency_ms: float
    error: str | None = None


@dataclass
class CheckpointEvalSummary:
    """체크포인트/모델 검증 요약."""

    checkpoint_label: str
    val_path: str
    total_samples: int
    evaluated_samples: int
    non_empty_rate: float
    format_compliance_rate: float
    refusal_accuracy: float
    predicted_refusal_rate: float
    avg_char_count: float
    avg_latency_ms: float
    error_count: int
    results: list[CheckpointEvalSampleResult] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "checkpoint_label": self.checkpoint_label,
            "val_path": self.val_path,
            "total_samples": self.total_samples,
            "evaluated_samples": self.evaluated_samples,
            "non_empty_rate": round(self.non_empty_rate, 4),
            "format_compliance_rate": round(self.format_compliance_rate, 4),
            "refusal_accuracy": round(self.refusal_accuracy, 4),
            "predicted_refusal_rate": round(self.predicted_refusal_rate, 4),
            "avg_char_count": round(self.avg_char_count, 2),
            "avg_latency_ms": round(self.avg_latency_ms, 2),
            "error_count": self.error_count,
        }


def load_jsonl_samples(path: Path) -> list[dict[str, Any]]:
    """JSONL 파일에서 샘플 목록을 로드합니다."""
    if not path.exists():
        raise FileNotFoundError(f"검증 데이터 파일을 찾을 수 없습니다: {path}")

    samples: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fp:
        for line_no, raw_line in enumerate(fp, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                parsed = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path} {line_no}번째 줄 JSON 파싱 오류: {exc}") from exc
            if not isinstance(parsed, dict):
                raise ValueError(f"{path} {line_no}번째 줄이 JSON 객체(dict)가 아닙니다.")
            samples.append(parsed)
    return samples


def detect_refusal_text(text: str) -> bool:
    """응답 텍스트가 거절 응답인지 판별합니다."""
    cleaned = text.strip()
    if not cleaned:
        return False
    return any(pattern.search(cleaned) for pattern in DEFAULT_REFUSAL_PATTERNS)


def infer_expected_refusal(sample: dict[str, Any]) -> bool:
    """샘플 메타데이터 또는 정답 텍스트로부터 기대 거절 여부를 추론합니다."""
    if "is_refusal" in sample:
        return bool(sample["is_refusal"])
    if "expected_refusal" in sample:
        return bool(sample["expected_refusal"])

    metadata = sample.get("metadata")
    if isinstance(metadata, dict) and "is_refusal" in metadata:
        return bool(metadata["is_refusal"])

    # messages 형식인 경우 마지막 assistant 메시지 기준 판별
    messages = sample.get("messages")
    if isinstance(messages, list):
        for msg in reversed(messages):
            if isinstance(msg, dict) and msg.get("role") == "assistant":
                return detect_refusal_text(str(msg.get("content") or ""))

    for key in ("output", "response", "answer", "completion"):
        if key in sample and sample[key] is not None:
            return detect_refusal_text(str(sample[key]))
    return False


def check_format_compliance(
    output_text: str,
    *,
    expect_json: bool = False,
    required_sections: list[str] | None = None,
) -> bool:
    """출력 형식이 기본 기준(공백 아님, 선택적 JSON/섹션 포함)을 만족하는지 검사합니다."""
    stripped = output_text.strip()
    if not stripped:
        return False

    if expect_json:
        try:
            json.loads(stripped)
        except json.JSONDecodeError:
            return False

    if required_sections:
        for sec in required_sections:
            if sec not in stripped:
                return False

    return True


def _dry_run_predictor(sample: dict[str, Any]) -> str:
    """실제 추론기 미연결 시 샘플의 기대 출력 또는 프롬프트를 반환하는 기본 드라이런 함수."""
    if isinstance(sample.get("output"), str) and sample["output"].strip():
        return sample["output"]
    messages = sample.get("messages")
    if isinstance(messages, list):
        for msg in reversed(messages):
            if isinstance(msg, dict) and msg.get("role") == "assistant":
                content = str(msg.get("content") or "").strip()
                if content:
                    return content
    return str(sample.get("prompt") or sample.get("instruction") or "")


def evaluate_checkpoint(
    val_path: Path,
    *,
    checkpoint_label: str = "checkpoint_dry_run",
    predictor: PredictorFn | None = None,
    expect_json: bool = False,
    required_sections: list[str] | None = None,
    max_samples: int | None = None,
) -> CheckpointEvalSummary:
    """검증 데이터셋을 대상으로 체크포인트/모델 형식·거절·지연시간을 평가합니다."""
    samples = load_jsonl_samples(val_path)
    if max_samples is not None:
        samples = samples[:max_samples]

    active_predictor = predictor or _dry_run_predictor
    results: list[CheckpointEvalSampleResult] = []
    error_count = 0

    for idx, sample in enumerate(samples):
        sample_id = str(sample.get("id") or sample.get("sample_id") or f"val_{idx:04d}")
        expected_refusal = infer_expected_refusal(sample)

        start = time.perf_counter()
        err_msg: str | None = None
        output_text = ""
        try:
            output_text = str(active_predictor(sample) or "")
        except Exception as exc:  # noqa: BLE001
            error_count += 1
            err_msg = str(exc)
            logger.warning("샘플 평가 중 오류(sample_id=%s): %s", sample_id, exc)
        latency_ms = (time.perf_counter() - start) * 1000.0

        non_empty = bool(output_text.strip())
        format_valid = (
            err_msg is None
            and check_format_compliance(
                output_text,
                expect_json=expect_json,
                required_sections=required_sections,
            )
        )
        predicted_refusal = detect_refusal_text(output_text) if non_empty else False
        refusal_matched = predicted_refusal == expected_refusal

        results.append(
            CheckpointEvalSampleResult(
                sample_id=sample_id,
                expected_refusal=expected_refusal,
                predicted_refusal=predicted_refusal,
                non_empty=non_empty,
                format_valid=format_valid,
                refusal_matched=refusal_matched,
                char_count=len(output_text),
                latency_ms=latency_ms,
                error=err_msg,
            )
        )

    total = len(results)
    if total == 0:
        return CheckpointEvalSummary(
            checkpoint_label=checkpoint_label,
            val_path=str(val_path),
            total_samples=0,
            evaluated_samples=0,
            non_empty_rate=0.0,
            format_compliance_rate=0.0,
            refusal_accuracy=0.0,
            predicted_refusal_rate=0.0,
            avg_char_count=0.0,
            avg_latency_ms=0.0,
            error_count=error_count,
            results=[],
        )

    summary = CheckpointEvalSummary(
        checkpoint_label=checkpoint_label,
        val_path=str(val_path),
        total_samples=total,
        evaluated_samples=total - error_count,
        non_empty_rate=sum(1 for r in results if r.non_empty) / total,
        format_compliance_rate=sum(1 for r in results if r.format_valid) / total,
        refusal_accuracy=sum(1 for r in results if r.refusal_matched) / total,
        predicted_refusal_rate=sum(1 for r in results if r.predicted_refusal) / total,
        avg_char_count=sum(r.char_count for r in results) / total,
        avg_latency_ms=sum(r.latency_ms for r in results) / total,
        error_count=error_count,
        results=results,
    )
    logger.info(
        "체크포인트 평가 완료 [%s]: format=%.2f%%, refusal_acc=%.2f%%, avg_latency=%.1fms",
        checkpoint_label,
        summary.format_compliance_rate * 100,
        summary.refusal_accuracy * 100,
        summary.avg_latency_ms,
    )
    return summary


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="파인튜닝 체크포인트 형식·거절 평가 스크립트")
    parser.add_argument(
        "--val-path",
        type=Path,
        default=Path("data/finetuning/val.jsonl"),
        help="검증용 JSONL 파일 경로",
    )
    parser.add_argument(
        "--label",
        type=str,
        default="ft_checkpoint_v1",
        help="평가 결과 라벨",
    )
    parser.add_argument(
        "--expect-json",
        action="store_true",
        help="응답이 유효한 JSON 형식이어야 하는지 여부",
    )
    parser.add_argument(
        "--required-section",
        action="append",
        default=None,
        help="응답에 반드시 포함되어야 할 문자열/섹션 헤더(여러 번 지정 가능)",
    )
    parser.add_argument(
        "--max-samples",
        type=int,
        default=None,
        help="평가할 최대 샘플 수",
    )
    parser.add_argument(
        "--output-json",
        type=Path,
        default=None,
        help="요약 결과를 JSON으로 저장할 경로(선택)",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    summary = evaluate_checkpoint(
        val_path=args.val_path,
        checkpoint_label=args.label,
        expect_json=args.expect_json,
        required_sections=args.required_section,
        max_samples=args.max_samples,
    )
    payload = summary.to_dict()
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if args.output_json:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()