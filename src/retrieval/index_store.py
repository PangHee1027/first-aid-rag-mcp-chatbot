
"""Build and manage the emergency first-aid Chroma vector index."""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

from src.embedding.embedding_model import (
    EmbeddingConfig,
    EmbeddingModel,
    build_document_embedding_text,
)
from src.vectorstore.chroma_store import ChromaVectorStore


def read_chunks(path: Path) -> list[dict[str, Any]]:
    """Read and validate chunks from a JSONL file."""
    if not path.exists():
        raise FileNotFoundError(f"Chunk JSONL not found: {path}")

    chunks: list[dict[str, Any]] = []

    with path.open("r", encoding="utf-8-sig") as handle:
        for line_no, line in enumerate(handle, start=1):
            if not line.strip():
                continue

            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Invalid JSON at {path}:{line_no}: {exc}"
                ) from exc

            if not isinstance(row, dict):
                raise ValueError(
                    f"Expected a JSON object at {path}:{line_no}."
                )

            chunks.append(row)

    if not chunks:
        raise ValueError(f"No chunks found in {path}.")

    return chunks


def sha256_chunks(chunks: list[dict[str, Any]]) -> str:
    """Calculate a deterministic SHA256 hash for selected chunks."""
    digest = hashlib.sha256()

    for chunk in chunks:
        canonical = json.dumps(
            chunk,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        digest.update(canonical.encode("utf-8"))
        digest.update(b"\n")

    return digest.hexdigest()


def approved_for_production(chunk: dict[str, Any]) -> bool:
    """Check whether a chunk satisfies the production approval gate."""
    metadata = chunk.get("metadata") or {}

    clinical = str(
        metadata.get("clinical_review_status", "")
    ).lower()

    rights = str(
        metadata.get("usage_rights_review", "")
    ).lower()

    indexing = str(
        metadata.get("indexing_recommendation", "")
    ).lower()

    return (
        clinical in {"approved", "reviewed_and_approved"}
        and rights in {"approved", "allowed", "public_use_approved"}
        and indexing in {"approved", "approved_for_production"}
    )


def default_collection_name(
    model_name: str,
    environment: str,
) -> str:
    """Generate a collection name based on the embedding model."""
    suffix = (
        model_name.split("/")[-1]
        .lower()
        .replace(".", "_")
        .replace("-", "_")
    )

    safe = "".join(
        ch if ch.isalnum() or ch == "_" else "_"
        for ch in suffix
    )

    env_suffix = "dev" if environment == "development" else "prod"

    return f"first_aid_{safe}_{env_suffix}"[:63]


class IndexStore:
    """Orchestrate embedding generation and ChromaDB indexing."""

    def __init__(
        self,
        input_path: Path | str = "data/processed/chunks.jsonl",
        persist_dir: Path | str = "data/vectorstore/chroma",
        collection_name: str | None = None,
        model_name: str = "Qwen/Qwen3-Embedding-0.6B",
        device: str = "auto",
        max_seq_length: int = 1024,
        batch_size: int = 16,
        upsert_batch_size: int = 64,
        environment: str = "development",
        recreate: bool = False,
        limit: int = 0,
    ) -> None:

        self.project_root = Path(__file__).resolve().parents[2]

        self.input_path = self._resolve_path(input_path)
        self.persist_dir = self._resolve_path(persist_dir)

        self.model_name = model_name
        self.device = device
        self.max_seq_length = max_seq_length
        self.batch_size = batch_size
        self.upsert_batch_size = max(1, upsert_batch_size)

        self.environment = environment
        self.recreate = recreate
        self.limit = limit

        if environment not in {"development", "production"}:
            raise ValueError(
                "environment must be 'development' or 'production'."
            )

        self.collection_name = (
            collection_name
            or default_collection_name(model_name, environment)
        )

    def _resolve_path(self, path: Path | str) -> Path:
        """Resolve relative paths from the project root."""
        path = Path(path)

        if path.is_absolute():
            return path

        return self.project_root / path

    def _select_chunks(
        self,
        chunks: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Apply production approval and optional smoke-test limits."""
        if self.environment == "production":
            chunks = [
                chunk
                for chunk in chunks
                if approved_for_production(chunk)
            ]

            if not chunks:
                raise RuntimeError(
                    "No chunks passed the production approval gate. "
                    "Current project chunks are marked not_reviewed / "
                    "rights review required. Use --environment development "
                    "for local prototyping, or complete clinical and "
                    "usage-rights review first."
                )

        if self.limit > 0:
            chunks = chunks[:self.limit]

        if not chunks:
            raise RuntimeError("No chunks selected for indexing.")

        return chunks

    def build(self) -> dict[str, Any]:
        """Build the vector index and write a build report."""
        chunks = read_chunks(self.input_path)
        source_count = len(chunks)

        chunks = self._select_chunks(chunks)

        dataset_sha256 = sha256_chunks(chunks)

        embedding_config = EmbeddingConfig(
            model_name=self.model_name,
            device=self.device,
            max_seq_length=self.max_seq_length,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            show_progress_bar=True,
        )

        print(f"Input chunks: {source_count}")
        print(f"Selected chunks: {len(chunks)} ({self.environment})")
        print(f"Model: {self.model_name}")
        print(f"Collection: {self.collection_name}")
        print(f"Dataset SHA256: {dataset_sha256}")

        started = time.perf_counter()

        embedder = EmbeddingModel(embedding_config)

        store = ChromaVectorStore(
            self.persist_dir,
            self.collection_name,
            embedding_model=self.model_name,
            dataset_sha256=dataset_sha256,
            environment=self.environment,
            recreate=self.recreate,
        )

        total = len(chunks)

        for start in range(
            0,
            total,
            self.upsert_batch_size,
        ):
            batch = chunks[
                start:start + self.upsert_batch_size
            ]

            passages = [
                build_document_embedding_text(chunk)
                for chunk in batch
            ]

            embeddings = embedder.embed_documents(passages)

            store.upsert(batch, embeddings)

            completed = min(start + len(batch), total)
            print(f"Indexed {completed}/{total} chunks")

        elapsed = time.perf_counter() - started

        report = {
            "status": "completed",
            "environment": self.environment,
            "input_path": str(self.input_path),
            "source_chunks": source_count,
            "indexed_chunks": len(chunks),
            "collection_name": self.collection_name,
            "persist_dir": str(self.persist_dir),
            "embedding_model": self.model_name,
            "device": embedder.device,
            "effective_max_seq_length": (
                embedder.effective_max_seq_length
            ),
            "embedding_dimension": embedder.embedding_dimension,
            "dataset_sha256": dataset_sha256,
            "elapsed_seconds": round(elapsed, 3),
            "clinical_review_note": (
                "Development-only index. Chunks are not clinically "
                "approved and source usage rights are not cleared "
                "for public/commercial use."
                if self.environment == "development"
                else
                "Production gate passed for selected chunks; "
                "retain evidence of human approvals."
            ),
        }

        report_path = (
            self.persist_dir
            / f"{self.collection_name}_build_report.json"
        )

        report_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        report_path.write_text(
            json.dumps(
                report,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        print("\nVector store build completed.")
        print(f"Collection count: {store.count}")
        print(f"Persist directory: {self.persist_dir}")
        print(f"Build report: {report_path}")
        print(f"Elapsed: {elapsed:.1f} sec")

        if self.environment == "development":
            print(
                "WARNING: This is a development index, "
                "not an approved medical knowledge base."
            )

        return report
