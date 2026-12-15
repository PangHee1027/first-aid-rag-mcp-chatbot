
"""Retriever integrating the embedding model and Chroma vector store."""
from pathlib import Path

import chromadb

from src.embedding.embedding_model import EmbeddingConfig, EmbeddingModel
from src.vectorstore.chroma_store import ChromaVectorStore


class Retriever:
    """Search emergency first-aid chunks using embeddings and ChromaDB."""

    def __init__(
        self,
        persist_dir=None,
        model_name="Qwen/Qwen3-Embedding-0.6B",
        collection_name="first_aid_qwen3_embedding_0_6b_dev",
        device="cpu",
        max_seq_length=1024,
        environment="development",
    ):
        self.project_root = Path(__file__).resolve().parents[2]

        if persist_dir is None:
            self.persist_dir = (
                self.project_root
                / "data"
                / "vectorstore"
                / "chroma_qwen_dev"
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

        # 2. 임베딩 모델 초기화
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

    def search(
        self,
        query,
        top_k=5,
        doc_id=None,
        situation=None,
        clinical_reviewed_only=False,
    ):
        """Return ranked document results for a user query."""

        if not isinstance(query, str) or not query.strip():
            raise ValueError("검색 질문이 비어 있습니다.")

        if not isinstance(top_k, int) or top_k < 1:
            raise ValueError("top_k는 1 이상의 정수여야 합니다.")

        # 1. 질문 임베딩
        query_embedding = self.embedder.embed_query(query)

        # 2. ChromaDB 검색
        hits = self.vector_store.search(
            query_embedding=query_embedding,
            top_k=top_k,
            doc_id=doc_id,
            situation=situation,
            clinical_reviewed_only=clinical_reviewed_only,
        )

        # 3. 기존 검색 코드와 호환되는 형태로 반환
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
