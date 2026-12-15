from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config.settings import Settings, get_settings
from src.utils.exceptions import DataValidationError, FineTuningError
from src.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class TrainingJobManifest:
    """파인튜닝 학습 실행 설정 및 산출물 경로 기록."""

    run_id: str
    created_at: str
    backend: str
    base_model: str
    train_path: str
    val_path: str
    output_dir: str
    dry_run: bool
    status: str
    extra: dict[str, Any]


def _count_jsonl_rows(path: Path) -> int:
    if not path.exists() or not path.is_file():
        raise DataValidationError(
            message=f"파인튜닝 데이터 파일을 찾을 수 없습니다: {path}",
            user_message="학습 또는 검증 JSONL 데이터 파일을 찾을 수 없습니다.",
            details={"path": str(path)},
        )
    count = sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
    if count == 0:
        raise DataValidationError(
            message=f"데이터 파일이 비어 있습니다: {path}",
            user_message="파인튜닝 데이터 파일에 학습/검증 샘플이 없습니다.",
            details={"path": str(path)},
        )
    return count


def prepare_training_manifest(
    *,
    train_path: str | Path,
    val_path: str | Path,
    output_dir: str | Path,
    backend: str = "lora_sft",
    dry_run: bool = True,
    settings: Settings | None = None,
) -> TrainingJobManifest:
    """데이터 건수와 설정을 점검하고 학습 매니페스트를 생성합니다."""
    cfg = settings or get_settings()
    train_p = Path(train_path)
    val_p = Path(val_path)
    out_p = Path(output_dir)

    train_count = _count_jsonl_rows(train_p)
    val_count = _count_jsonl_rows(val_p)
    out_p.mkdir(parents=True, exist_ok=True)

    run_id = datetime.now(timezone.utc).strftime("ft_%Y%m%d_%H%M%S")
    manifest = TrainingJobManifest(
        run_id=run_id,
        created_at=datetime.now(timezone.utc).isoformat(),
        backend=backend,
        base_model=cfg.llm.base_llm_model,
        train_path=str(train_p),
        val_path=str(val_p),
        output_dir=str(out_p),
        dry_run=dry_run,
        status="dry_run_validated" if dry_run else "pending_execution",
        extra={
            "train_samples": train_count,
            "val_samples": val_count,
            "configured_ft_model": cfg.llm.ft_model_id,
            "configured_ft_adapter": cfg.llm.ft_adapter_path,
        },
    )
    manifest_file = out_p / f"{run_id}_manifest.json"
    manifest_file.write_text(
        json.dumps(asdict(manifest), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return manifest


def run_finetuning(
    *,
    train_path: str | Path = "data/finetuning/train.jsonl",
    val_path: str | Path = "data/finetuning/val.jsonl",
    output_dir: str | Path = "models/ft_checkpoint",
    backend: str = "lora_sft",
    dry_run: bool = False,
    settings: Settings | None = None,
) -> TrainingJobManifest:
    """파인튜닝 학습을 실행하고 결과 매니페스트를 저장합니다."""
    cfg = settings or get_settings()
    manifest = prepare_training_manifest(
        train_path=train_path,
        val_path=val_path,
        output_dir=output_dir,
        backend=backend,
        dry_run=dry_run,
        settings=cfg,
    )

    if dry_run:
        logger.info("파인튜닝 드라이런 완료: run_id=%s", manifest.run_id)
        return manifest

    try:
        # TODO: 12월 7일 주제 확정 및 가용 컴퓨팅 자원 확인 후 실제 학습 파이프라인을 연결하세요.
        # - 로컬 LoRA/SFT(PEFT / TRL / Unsloth 등): base_model 로드, 학습률/에폭/배치 설정, 어댑터 저장
        # - API 파인튜닝: 학습 파일 업로드 및 fine-tuning job 생성 후 job_id 기록
        raise FineTuningError(
            message="실제 파인튜닝 학습 백엔드가 아직 연결되지 않았습니다.",
            user_message="파인튜닝 학습 실행기가 아직 연결되지 않아 드라이런(--dry-run)으로 먼저 점검해 주세요.",
            details={"run_id": manifest.run_id, "backend": backend},
        )
    except FineTuningError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise FineTuningError(
            message=f"파인튜닝 실행 중 오류 발생: {exc}",
            user_message="파인튜닝 학습 실행 중 오류가 발생했습니다.",
            details={"run_id": manifest.run_id, "backend": backend},
        ) from exc


def main() -> None:
    parser = argparse.ArgumentParser(description="파인튜닝 학습 실행 및 매니페스트 생성 스크립트")
    parser.add_argument("--train-path", default="data/finetuning/train.jsonl", help="학습 JSONL 경로")
    parser.add_argument("--val-path", default="data/finetuning/val.jsonl", help="검증 JSONL 경로")
    parser.add_argument("--output-dir", default="models/ft_checkpoint", help="체크포인트/산출물 저장 경로")
    parser.add_argument(
        "--backend",
        choices=["lora_sft", "openai_api", "custom"],
        default="lora_sft",
        help="파인튜닝 실행 백엔드",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="실제 학습 대신 데이터/설정 검증 및 매니페스트 생성만 수행",
    )
    args = parser.parse_args()

    manifest = run_finetuning(
        train_path=args.train_path,
        val_path=args.val_path,
        output_dir=args.output_dir,
        backend=args.backend,
        dry_run=args.dry_run,
    )
    print(json.dumps(asdict(manifest), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()