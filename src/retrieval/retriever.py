"""Retriever integrating Dense embeddings (ChromaDB) + Korean BM25 + RRF hybrid ranking."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import chromadb

from src.embedding.embedding_model import EmbeddingConfig, EmbeddingModel
from src.retrieval.hybrid import (
    KoreanBM25Index,
    expand_first_aid_query,
    fuse_hybrid_results,
)
from src.services.protocol_lookup import assess_triage
from src.vectorstore.chroma_store import ChromaVectorStore, restore_metadata


class Retriever:
    """Search emergency first-aid chunks using Hybrid (Dense + BM25 + RRF) and ChromaDB."""

    def __init__(
        self,
        persist_dir=None,
        model_name="text-embedding-3-large",
        collection_name="first_aid_text_embedding_3_large_dev",
        device="api",
        max_seq_length=1024,
        environment="development",
        enable_hybrid: bool = True,
    ):
        self.project_root = Path(__file__).resolve().parents[2]

        if persist_dir is None:
            self.persist_dir = (
                self.project_root
                / "data"
                / "vectorstore"
                / "chroma_openai_large_dev"
            )
        else:
            self.persist_dir = Path(persist_dir).expanduser()
            if not self.persist_dir.is_absolute():
                self.persist_dir = self.project_root / self.persist_dir

        if not self.persist_dir.exists():
            raise FileNotFoundError(
                f"ChromaDB 경로를 찾을 수 없습니다: {self.persist_dir}"
            )

        self.model_name = model_name
        self.collection_name = collection_name
        self.device = device
        self.enable_hybrid = enable_hybrid

        # 1. 기존 컬렉션 메타데이터 확인
        client = chromadb.PersistentClient(
            path=str(self.persist_dir)
        )

        try:
            collection = client.get_collection(
                name=self.collection_name
            )
        except Exception as exc:
            raise RuntimeError(
                f"ChromaDB 컬렉션을 찾을 수 없습니다: "
                f"{self.collection_name}"
            ) from exc

        collection_metadata = collection.metadata or {}
        dataset_sha256 = collection_metadata.get("dataset_sha256")

        if not dataset_sha256:
            raise ValueError(
                "컬렉션에 dataset_sha256 메타데이터가 없습니다."
            )

        # 2. 임베딩 모델 초기화 (로컬 캐시 우선 + 질의 임베딩 LRU 캐싱)
        embedding_config = EmbeddingConfig(
            model_name=self.model_name,
            device=self.device,
            max_seq_length=max_seq_length,
            batch_size=1,
            normalize_embeddings=True,
            show_progress_bar=False,
        )

        self.embedder = EmbeddingModel(embedding_config)

        # 3. 기존 ChromaDB 저장소 연결
        self.vector_store = ChromaVectorStore(
            persist_dir=self.persist_dir,
            collection_name=self.collection_name,
            embedding_model=self.model_name,
            dataset_sha256=dataset_sha256,
            environment=environment,
            recreate=False,
        )

        self.collection = self.vector_store.collection
        self.document_count = self.vector_store.count

        if self.document_count == 0:
            raise RuntimeError(
                "ChromaDB에 저장된 문서가 없습니다."
            )

        # 4. BM25 한국어 어휘 검색 인덱스 구축 (Chroma 저장 청크에서 직접 로드)
        self.bm25_index: KoreanBM25Index | None = None
        if self.enable_hybrid:
            self.bm25_index = self._build_bm25_index()

    def _build_bm25_index(self) -> KoreanBM25Index:
        payload = self.collection.get(include=["documents", "metadatas"])
        ids = list(payload.get("ids") or [])
        docs = [str(d or "") for d in (payload.get("documents") or [])]
        metas = [restore_metadata(m) for m in (payload.get("metadatas") or [])]
        return KoreanBM25Index(chunk_ids=ids, documents=docs, metadatas=metas)

    def _dense_search(
        self,
        query: str,
        *,
        top_k: int,
        doc_id: str | None = None,
        situation: str | None = None,
        clinical_reviewed_only: bool = False,
    ) -> list[dict[str, Any]]:
        query_embedding = self.embedder.embed_query(query)
        hits = self.vector_store.search(
            query_embedding=query_embedding,
            top_k=top_k,
            doc_id=doc_id,
            situation=situation,
            clinical_reviewed_only=clinical_reviewed_only,
        )
        return [
            {
                "id": hit.chunk_id,
                "document": hit.page_content,
                "metadata": hit.metadata,
                "distance": hit.distance,
                "cosine_similarity": hit.cosine_similarity,
            }
            for hit in hits
        ]

    def search(
        self,
        query: str,
        top_k: int = 5,
        doc_id: str | None = None,
        situation: str | None = None,
        clinical_reviewed_only: bool = False,
        *,
        use_hybrid: bool | None = None,
        filter_noise: bool = True,
        expand_query: bool = True,
    ) -> list[dict[str, Any]]:
        """Return ranked document results using Hybrid (Dense + BM25 + RRF) or Dense-only search."""

        if not isinstance(query, str) or not query.strip():
            raise ValueError("검색 질문이 비어 있습니다.")

        if not isinstance(top_k, int) or top_k < 1:
            raise ValueError("top_k는 1 이상의 정수여야 합니다.")

        hybrid_active = self.enable_hybrid if use_hybrid is None else use_hybrid
        if not hybrid_active or self.bm25_index is None:
            return self._dense_search(
                query,
                top_k=top_k,
                doc_id=doc_id,
                situation=situation,
                clinical_reviewed_only=clinical_reviewed_only,
            )

        candidate_k = min(max(top_k * 4, 20), self.document_count)

        # 1. 원질의 Dense + BM25 조회
        dense_hits = self._dense_search(
            query,
            top_k=candidate_k,
            doc_id=doc_id,
            situation=situation,
            clinical_reviewed_only=clinical_reviewed_only,
        )
        bm25_hits = self.bm25_index.search(
            query,
            top_k=candidate_k,
            doc_id=doc_id,
            situation=situation,
            clinical_reviewed_only=clinical_reviewed_only,
        )

        # 2. 공식 응급처치 용어 확장 질의는 기본 BM25(<1ms)에 적용하고,
        #    원질의 Dense 최상위 유사도가 낮을 때(<0.42, 구어체 증상 묘사 등)만 확장 Dense 조회를 보강
        expanded_bm25_hits: list[dict[str, Any]] = []
        expanded_dense_hits: list[dict[str, Any]] = []
        if expand_query:
            expanded_q = expand_first_aid_query(query)
            if expanded_q:
                expanded_bm25_hits = self.bm25_index.search(
                    expanded_q,
                    top_k=max(top_k * 2, 10),
                    doc_id=doc_id,
                    situation=situation,
                    clinical_reviewed_only=clinical_reviewed_only,
                )
                top_dense_cos = max(
                    (float(h.get("cosine_similarity") or 0.0) for h in dense_hits),
                    default=0.0,
                )
                if top_dense_cos < 0.42:
                    expanded_dense_hits = self._dense_search(
                        expanded_q,
                        top_k=max(top_k * 2, 10),
                        doc_id=doc_id,
                        situation=situation,
                        clinical_reviewed_only=clinical_reviewed_only,
                    )

        # 3. 상황 메타데이터 탐지 (명시적 situation 없을 때 트리아지 결과 활용)
        detected_sits = [situation] if situation else assess_triage(query).detected_situations

        # 4. RRF 융합 + 노이즈 청크 제거 + 전문소생술 하향 + 상황 정렬
        return fuse_hybrid_results(
            query=query,
            dense_hits=dense_hits,
            bm25_hits=bm25_hits,
            expanded_dense_hits=expanded_dense_hits or None,
            expanded_bm25_hits=expanded_bm25_hits,
            detected_situations=detected_sits,
            top_k=top_k,
            filter_noise=filter_noise,
        )
