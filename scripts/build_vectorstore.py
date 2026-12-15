
#!/usr/bin/env python3
"""CLI entry point for building the Chroma vector store."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.retrieval.index_store import IndexStore


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build a persistent Chroma vector store."
    )

    parser.add_argument(
        "--input",
        type=Path,
        default=Path("data/processed/chunks.jsonl"),
    )

    parser.add_argument(
        "--persist-dir",
        type=Path,
        default=Path("data/vectorstore/chroma"),
    )

    parser.add_argument(
        "--collection",
        type=str,
        default=None,
    )

    parser.add_argument(
        "--model",
        type=str,
        default="Qwen/Qwen3-Embedding-0.6B",
    )

    parser.add_argument(
        "--device",
        choices=["auto", "cuda", "cpu", "mps"],
        default="auto",
    )

    parser.add_argument(
        "--max-seq-length",
        type=int,
        default=1024,
    )

    parser.add_argument(
        "--batch-size",
        type=int,
        default=16,
    )

    parser.add_argument(
        "--upsert-batch-size",
        type=int,
        default=64,
    )

    parser.add_argument(
        "--environment",
        choices=["development", "production"],
        default="development",
    )

    parser.add_argument(
        "--recreate",
        action="store_true",
        help="Delete and recreate the target collection.",
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Optional small smoke-test limit; 0 means all chunks.",
    )

    args = parser.parse_args()

    index_store = IndexStore(
        input_path=args.input,
        persist_dir=args.persist_dir,
        collection_name=args.collection,
        model_name=args.model,
        device=args.device,
        max_seq_length=args.max_seq_length,
        batch_size=args.batch_size,
        upsert_batch_size=args.upsert_batch_size,
        environment=args.environment,
        recreate=args.recreate,
        limit=args.limit,
    )

    index_store.build()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
