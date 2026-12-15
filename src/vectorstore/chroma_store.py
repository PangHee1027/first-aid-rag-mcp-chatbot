"""Persistent Chroma store for metadata-rich emergency first-aid chunks."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np

LIST_METADATA_KEYS = {
    "situation",
    "target_group",
    "page_numbers",
    "source_block_indexes",
}


def _slug(value: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9_-]+", "_", value.strip().lower())
    return value.strip("_") or "unknown"


def make_chroma_metadata(metadata: dict[str, Any]) -> dict[str, str | int | float | bool]:
    """Convert JSON metadata to Chroma's scalar metadata value types.

    Chroma metadata is scalar-oriented. List/dict values are preserved as JSON
    strings, while searchable situation and target-group tags are also exposed
    as boolean keys such as ``situation__choking=True``.
    """
    clean: dict[str, str | int | float | bool] = {}
    for key, value in metadata.items():
        if value is None:
            continue
        if isinstance(value, bool):
            clean[key] = value
        elif isinstance(value, (str, int, float)):
            clean[key] = value
        elif isinstance(value, (list, dict)):
            clean[key] = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        else:
            clean[key] = str(value)

    for field in ("situation", "target_group"):
        tags = metadata.get(field) or []
        if isinstance(tags, str):
            try:
                tags = json.loads(tags)
            except json.JSONDecodeError:
                tags = [tags]
        if isinstance(tags, list):
            for tag in tags:
                if isinstance(tag, str) and tag.strip():
                    clean[f"{field}__{_slug(tag)}"] = True
    return clean


def restore_metadata(metadata: dict[str, Any] | None) -> dict[str, Any]:
    """Decode list metadata values stored as JSON strings in Chroma."""
    restored = dict(metadata or {})
    for key in LIST_METADATA_KEYS:
        value = restored.get(key)
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, list):
                restored[key] = parsed
    # Remove internal boolean tag fields from the user-facing metadata.
    for key in list(restored):
        if key.startswith("situation__") or key.startswith("target_group__"):
            del restored[key]
    return restored


def build_where_filter(
    doc_id: str | None = None,
    situation: str | None = None,
    clinical_reviewed_only: bool = False,
) -> dict[str, Any] | None:
    """Build a Chroma where filter with optional metadata constraints."""
    clauses: list[dict[str, Any]] = []
    if doc_id:
        clauses.append({"doc_id": doc_id})
    if situation:
        clauses.append({f"situation__{_slug(situation)}": True})
    if clinical_reviewed_only:
        clauses.append({"clinical_review_status": "approved"})
    if not clauses:
        return None
    if len(clauses) == 1:
        return clauses[0]
    return {"$and": clauses}


@dataclass(frozen=True)
class SearchHit:
    chunk_id: str
    page_content: str
    metadata: dict[str, Any]
    distance: float
    cosine_similarity: float


class ChromaVectorStore:
    """Small wrapper over ``chromadb.PersistentClient``.

    Explicit embeddings are supplied by ``EmbeddingModel``. Chroma therefore
    stores and searches vectors without downloading or selecting its own
    embedding model.
    """

    def __init__(
        self,
        persist_dir: str | Path,
        collection_name: str,
        *,
        embedding_model: str,
        dataset_sha256: str,
        environment: str = "development",
        recreate: bool = False,
    ) -> None:
        try:
            import chromadb
        except ImportError as exc:  # pragma: no cover - dependency environment
            raise RuntimeError(
                "chromadb is not installed. Run: pip install -r requirements-vectorstore.txt"
            ) from exc

        self.persist_dir = Path(persist_dir).expanduser().resolve()
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.collection_name = collection_name
        self.expected_collection_metadata = {
            "hnsw:space": "cosine",
            # Windows 비-ASCII(한글) 경로에서 Chroma 1.5 hnswlib C++ 디스크 직렬화 로드 오류
            # (기본 sync_threshold=1000 초과 시 발생)를 방지하기 위해 임계값을 상향한다.
            "hnsw:sync_threshold": 50000,
            "embedding_model": embedding_model,
            "dataset_sha256": dataset_sha256,
            "index_environment": environment,
            "schema_version": "1",
        }
        self.client = chromadb.PersistentClient(path=str(self.persist_dir))

        if recreate:
            listed = self.client.list_collections()
            existing_names = {
                item if isinstance(item, str) else getattr(item, "name", str(item))
                for item in listed
            }
            if collection_name in existing_names:
                self.client.delete_collection(name=collection_name)

        self.collection = self.client.get_or_create_collection(
            name=collection_name,
            metadata=self.expected_collection_metadata,
            embedding_function=None,
        )
        actual = self.collection.metadata or {}
        required_keys = (
            "hnsw:space",
            "embedding_model",
            "dataset_sha256",
            "index_environment",
            "schema_version",
        )
        mismatches = {
            key: (actual.get(key), self.expected_collection_metadata[key])
            for key in required_keys
            if actual.get(key) != self.expected_collection_metadata[key]
        }
        if mismatches:
            raise ValueError(
                "The existing Chroma collection was created with different settings "
                f"or a different dataset: {mismatches}. Use --recreate with the build "
                "script or choose a new collection name."
            )

    @property
    def count(self) -> int:
        return int(self.collection.count())

    def upsert(
        self,
        chunks: Sequence[dict[str, Any]],
        embeddings: np.ndarray | Sequence[Sequence[float]],
    ) -> None:
        if not chunks:
            return
        vectors = np.asarray(embeddings, dtype=np.float32)
        if vectors.ndim != 2 or vectors.shape[0] != len(chunks):
            raise ValueError(
                f"Embedding count {vectors.shape[0] if vectors.ndim else 0} "
                f"does not match chunk count {len(chunks)}."
            )
        if not np.isfinite(vectors).all():
            raise ValueError("Embeddings contain NaN or infinite values.")

        ids: list[str] = []
        documents: list[str] = []
        metadatas: list[dict[str, Any]] = []
        for chunk in chunks:
            chunk_id = str(chunk.get("id") or "").strip()
            page_content = str(chunk.get("page_content") or "").strip()
            metadata = chunk.get("metadata") or {}
            if not chunk_id:
                raise ValueError("A chunk is missing its id.")
            if not page_content:
                raise ValueError(f"Chunk {chunk_id} has empty page_content.")
            ids.append(chunk_id)
            documents.append(page_content)
            metadatas.append(make_chroma_metadata(metadata))

        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate chunk IDs found in the upsert batch.")

        self.collection.upsert(
            ids=ids,
            embeddings=vectors.tolist(),
            documents=documents,
            metadatas=metadatas,
        )

    def search(
        self,
        query_embedding: np.ndarray | Sequence[float],
        *,
        top_k: int = 5,
        doc_id: str | None = None,
        situation: str | None = None,
        clinical_reviewed_only: bool = False,
    ) -> list[SearchHit]:
        if top_k < 1:
            raise ValueError("top_k must be at least 1.")
        if self.count == 0:
            return []
        vector = np.asarray(query_embedding, dtype=np.float32).reshape(-1)
        if not np.isfinite(vector).all():
            raise ValueError("Query embedding contains NaN or infinite values.")
        where = build_where_filter(doc_id, situation, clinical_reviewed_only)
        result = self.collection.query(
            query_embeddings=[vector.tolist()],
            n_results=min(top_k, self.count),
            where=where,
            include=["documents", "metadatas", "distances"],
        )

        ids = (result.get("ids") or [[]])[0]
        docs = (result.get("documents") or [[]])[0]
        metas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]
        hits: list[SearchHit] = []
        for index, chunk_id in enumerate(ids):
            distance = float(distances[index]) if index < len(distances) else float("nan")
            hits.append(SearchHit(
                chunk_id=str(chunk_id),
                page_content=str(docs[index] if index < len(docs) else ""),
                metadata=restore_metadata(metas[index] if index < len(metas) else {}),
                distance=distance,
                cosine_similarity=1.0 - distance,
            ))
        return hits
