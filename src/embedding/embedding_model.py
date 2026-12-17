"""Sentence-Transformers adapter for document and query embeddings.

The adapter defaults to Qwen3-Embedding-0.6B because it was the current
preferred candidate in the project's 940-chunk benchmark. The model remains
configurable so the same Chroma code can be tested with E5 or another model.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import os
import sys
from threading import Lock
from typing import Any, Iterable, Sequence

import numpy as np


def _is_openai_embedding_model(model_name: str) -> bool:
    lowered = (model_name or "").strip().lower()
    return lowered.startswith("text-embedding-") or lowered.startswith("openai/")


@dataclass(frozen=True)
class EmbeddingConfig:
    model_name: str = "Qwen/Qwen3-Embedding-0.6B"
    device: str = "auto"
    max_seq_length: int = 1024
    batch_size: int = 16
    normalize_embeddings: bool = True
    show_progress_bar: bool = True
    encoding_strategy: str = "auto"  # auto | query_document | e5_instruction


E5_TASK_INSTRUCTION = (
    "Given a Korean emergency first-aid question, retrieve relevant passages "
    "from authoritative first-aid guidance that describe the relevant first-aid "
    "procedures, warning signs, and precautions."
)


class EmbeddingModel:
    """Lazy-loaded SentenceTransformer wrapper with retrieval-aware methods."""

    def __init__(self, config: EmbeddingConfig | None = None, model: Any | None = None):
        self.config = config or EmbeddingConfig()
        if self.config.max_seq_length < 8:
            raise ValueError("max_seq_length must be at least 8.")
        if self.config.batch_size < 1:
            raise ValueError("batch_size must be at least 1.")

        self.is_openai = model is None and _is_openai_embedding_model(self.config.model_name)
        self.device = "api" if self.is_openai else self._resolve_device(self.config.device)
        self.model = model if model is not None else self._load_model()
        self.strategy = "openai_api" if self.is_openai else self._resolve_strategy()
        self.effective_max_seq_length = (
            8191 if self.is_openai else self._apply_sequence_limit()
        )
        self.embedding_dimension = self._get_embedding_dimension()
        self._query_cache: OrderedDict[str, np.ndarray] = OrderedDict()
        self._query_cache_lock = Lock()
        self._query_cache_max_size = 256

    @staticmethod
    def _resolve_device(requested: str) -> str:
        if requested != "auto":
            return requested
        try:
            import torch
        except ImportError as exc:  # pragma: no cover - dependency environment
            raise RuntimeError(
                "PyTorch is required. Install the dependencies in requirements-vectorstore.txt."
            ) from exc
        if torch.cuda.is_available():
            return "cuda"
        if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            return "mps"
        return "cpu"

    def _load_model(self) -> Any:
        if self.is_openai:
            try:
                from dotenv import load_dotenv
                from openai import OpenAI
            except ImportError as exc:
                raise RuntimeError(
                    "openai 패키지가 설치되어 있지 않습니다. `pip install openai`를 실행해 주세요."
                ) from exc

            load_dotenv(override=False)
            api_key = (os.getenv("OPENAI_API_KEY") or "").strip()
            if not api_key:
                raise RuntimeError("OPENAI_API_KEY가 설정되지 않았습니다.")
            print(f"Using OpenAI embedding API: {self.config.model_name}", file=sys.stderr)
            import httpx

            # 유휴 keep-alive 소켓이 NAT/네트워크에서 끊길 때 60초 블로킹되는 현상 방지
            http_client = httpx.Client(
                timeout=httpx.Timeout(10.0, connect=5.0),
                limits=httpx.Limits(keepalive_expiry=15.0, max_keepalive_connections=10),
            )
            return OpenAI(
                api_key=api_key,
                timeout=10.0,
                max_retries=2,
                http_client=http_client,
            )

        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:  # pragma: no cover - dependency environment
            raise RuntimeError(
                "sentence-transformers is not installed. Run: "
                "pip install -r requirements-vectorstore.txt"
            ) from exc

        print(f"Loading embedding model: {self.config.model_name}", file=sys.stderr)
        print(f"Embedding device: {self.device}", file=sys.stderr)
        try:
            # 로컬 캐시에 모델이 이미 존재하면 HuggingFace Hub 온라인 확인을 생략해 콜드 스타트를 단축
            return SentenceTransformer(
                self.config.model_name,
                device=self.device,
                local_files_only=True,
            )
        except Exception:
            return SentenceTransformer(self.config.model_name, device=self.device)

    def _resolve_strategy(self) -> str:
        requested = self.config.encoding_strategy
        if requested not in {"auto", "query_document", "e5_instruction"}:
            raise ValueError(f"Unsupported encoding_strategy: {requested}")
        if requested != "auto":
            return requested
        if "multilingual-e5-large-instruct" in self.config.model_name.lower():
            return "e5_instruction"
        return "query_document"

    def _apply_sequence_limit(self) -> int:
        native_limit = getattr(self.model, "max_seq_length", None)
        if isinstance(native_limit, int) and native_limit > 0:
            effective = min(self.config.max_seq_length, native_limit)
        else:
            effective = self.config.max_seq_length
        # SentenceTransformer exposes max_seq_length as a writable property.
        if hasattr(self.model, "max_seq_length"):
            self.model.max_seq_length = effective
        return effective

    def _get_embedding_dimension(self) -> int:
        if self.is_openai:
            lowered = self.config.model_name.lower()
            if "3-large" in lowered:
                return 3072
            if "3-small" in lowered or "ada-002" in lowered:
                return 1536
            return 0
        dimension = None
        get_dimension = getattr(
            self.model,
            "get_embedding_dimension",
            None
        )

        if not callable(get_dimension):
            get_dimension = getattr(
                self.model,
                "get_sentence_embedding_dimension",
                None
            )

        dimension = None

        if callable(get_dimension):
            dimension = get_dimension()

        if not isinstance(dimension, int) or dimension <= 0:
            # Avoid an additional model inference just to inspect dimension.
            dimension = None

        return dimension or 0

    def _encode(self, texts: Sequence[str], *, role: str) -> np.ndarray:
        if not texts:
            dimension = self.embedding_dimension
            return np.empty((0, dimension), dtype=np.float32)
        if any(not isinstance(text, str) or not text.strip() for text in texts):
            raise ValueError(f"All {role} texts must be non-empty strings.")

        if self.is_openai:
            api_model = self.config.model_name.split("/", 1)[-1] if self.config.model_name.startswith("openai/") else self.config.model_name
            batch_size = max(1, min(self.config.batch_size, 128))
            collected: list[list[float]] = []
            text_list = list(texts)
            for start in range(0, len(text_list), batch_size):
                batch = text_list[start : start + batch_size]
                resp = self.model.embeddings.create(model=api_model, input=batch)
                ordered = sorted(resp.data, key=lambda item: item.index)
                collected.extend(item.embedding for item in ordered)
            embeddings = np.asarray(collected, dtype=np.float32)
            if self.config.normalize_embeddings and embeddings.size > 0:
                norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
                norms = np.where(norms == 0.0, 1.0, norms)
                embeddings = embeddings / norms
            return embeddings

        kwargs = {
            "batch_size": self.config.batch_size,
            "show_progress_bar": self.config.show_progress_bar,
            "convert_to_numpy": True,
            "normalize_embeddings": self.config.normalize_embeddings,
        }

        if self.strategy == "e5_instruction":
            # Match the 940-chunk benchmark: E5 receives an instruction on the
            # query only, while documents are encoded as plain passages.
            if role == "query":
                prepared = [
                    f"Instruct: {E5_TASK_INSTRUCTION}\nQuery: {text}"
                    for text in texts
                ]
            else:
                prepared = list(texts)
            result = self.model.encode(prepared, **kwargs)
        elif role == "query" and callable(getattr(self.model, "encode_query", None)):
            result = self.model.encode_query(list(texts), **kwargs)
        elif role == "document" and callable(getattr(self.model, "encode_document", None)):
            result = self.model.encode_document(list(texts), **kwargs)
        else:
            # Fallback for SentenceTransformer models that do not implement
            # retrieval-specific encode_query/encode_document wrappers.
            result = self.model.encode(list(texts), **kwargs)

        embeddings = np.asarray(result, dtype=np.float32)
        if embeddings.ndim != 2 or embeddings.shape[0] != len(texts):
            raise RuntimeError(
                f"Unexpected {role} embedding shape {embeddings.shape}; "
                f"expected ({len(texts)}, embedding_dimension)."
            )
        if not np.isfinite(embeddings).all():
            raise RuntimeError(f"{role} embeddings contain NaN or infinite values.")

        if self.embedding_dimension == 0:
            self.embedding_dimension = int(embeddings.shape[1])
        elif embeddings.shape[1] != self.embedding_dimension:
            raise RuntimeError(
                f"Embedding dimension changed from {self.embedding_dimension} "
                f"to {embeddings.shape[1]}."
            )
        return embeddings

    def embed_query(self, query: str) -> np.ndarray:
        """Encode one user query and return a normalized float32 vector (with LRU cache)."""
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query must be a non-empty string.")
        key = " ".join(query.split()).strip()
        with self._query_cache_lock:
            cached = self._query_cache.get(key)
            if cached is not None:
                self._query_cache.move_to_end(key)
                return cached.copy()

        vector = self._encode([key], role="query")[0]
        with self._query_cache_lock:
            self._query_cache[key] = vector.copy()
            self._query_cache.move_to_end(key)
            if len(self._query_cache) > self._query_cache_max_size:
                self._query_cache.popitem(last=False)
        return vector

    def embed_documents(self, texts: Sequence[str]) -> np.ndarray:
        """Encode document passages using the model's document pathway."""
        return self._encode(texts, role="document")

    @property
    def model_name(self) -> str:
        return self.config.model_name


def build_document_embedding_text(chunk: dict[str, Any]) -> str:
    """Build the same title + section + content input used in the benchmark.

    The original page_content is kept separately in Chroma for display and
    citation. Only the embedding input receives the source title and section.
    """
    metadata = chunk.get("metadata") or {}
    source_title = str(metadata.get("source_doc") or "").strip()
    section = str(metadata.get("section") or "").strip()
    page_content = str(chunk.get("page_content") or "").strip()
    parts = [part for part in (source_title, section, page_content) if part]
    if not page_content:
        raise ValueError(f"Chunk {chunk.get('id', '<unknown>')} has empty page_content.")
    return "\n".join(parts)
