from __future__ import annotations

import unittest
import sys
import types
from unittest.mock import patch

import numpy as np

from src.embedding.embedding_model import EmbeddingConfig, EmbeddingModel, build_document_embedding_text
from src.vectorstore.chroma_store import (
    build_where_filter,
    ChromaVectorStore,
    make_chroma_metadata,
    restore_metadata,
)


class FakeModel:
    max_seq_length = 2048

    def get_sentence_embedding_dimension(self):
        return 3

    def encode_query(self, texts, **kwargs):
        return np.tile(np.array([[1.0, 0.0, 0.0]], dtype=np.float32), (len(texts), 1))

    def encode_document(self, texts, **kwargs):
        return np.tile(np.array([[0.0, 1.0, 0.0]], dtype=np.float32), (len(texts), 1))

    def encode(self, texts, **kwargs):
        # Return a third basis vector for E5-style plain encode calls.
        return np.tile(np.array([[0.0, 0.0, 1.0]], dtype=np.float32), (len(texts), 1))


class FakeCollection:
    def __init__(self, name, metadata):
        self.name = name
        self.metadata = metadata
        self.rows = {}

    def count(self):
        return len(self.rows)

    def upsert(self, ids, embeddings, documents, metadatas):
        for chunk_id, vector, document, metadata in zip(ids, embeddings, documents, metadatas):
            self.rows[chunk_id] = {
                "vector": np.asarray(vector, dtype=np.float32),
                "document": document,
                "metadata": metadata,
            }

    def query(self, query_embeddings, n_results, where=None, include=None):
        q = np.asarray(query_embeddings[0], dtype=np.float32)
        selected = []
        for chunk_id, row in self.rows.items():
            if where and not self._matches(row["metadata"], where):
                continue
            distance = 1.0 - float(np.dot(q, row["vector"]))
            selected.append((distance, chunk_id, row))
        selected.sort(key=lambda item: item[0])
        selected = selected[:n_results]
        return {
            "ids": [[item[1] for item in selected]],
            "documents": [[item[2]["document"] for item in selected]],
            "metadatas": [[item[2]["metadata"] for item in selected]],
            "distances": [[item[0] for item in selected]],
        }

    @classmethod
    def _matches(cls, metadata, where):
        if "$and" in where:
            return all(cls._matches(metadata, clause) for clause in where["$and"])
        return all(metadata.get(key) == value for key, value in where.items())


class FakeChromaClient:
    def __init__(self):
        self.collections = {}

    def list_collections(self):
        return list(self.collections.keys())

    def get_or_create_collection(self, name, metadata, embedding_function=None):
        if name not in self.collections:
            self.collections[name] = FakeCollection(name, metadata)
        return self.collections[name]

    def get_collection(self, name):
        if name not in self.collections:
            raise KeyError(name)
        return self.collections[name]

    def delete_collection(self, name):
        self.collections.pop(name, None)


class VectorStoreUnitTests(unittest.TestCase):
    def test_build_document_embedding_text_matches_benchmark_format(self):
        chunk = {
            "id": "EXT-02_0001",
            "page_content": "음식물에 의한 기도폐쇄 처치 방법",
            "metadata": {"source_doc": "기도폐쇄", "section": "치료 방법"},
        }
        self.assertEqual(
            build_document_embedding_text(chunk),
            "기도폐쇄\n치료 방법\n음식물에 의한 기도폐쇄 처치 방법",
        )

    def test_empty_page_content_is_rejected(self):
        with self.assertRaises(ValueError):
            build_document_embedding_text({"id": "x", "page_content": "  ", "metadata": {}})

    def test_list_metadata_is_json_serialized_and_restored(self):
        source = {
            "doc_id": "EXT-02",
            "situation": ["choking"],
            "target_group": ["adult", "child"],
            "page_numbers": [2, 3],
            "source_block_indexes": [1, 2],
            "is_emergency_119": None,
            "has_contraindication": True,
        }
        encoded = make_chroma_metadata(source)
        self.assertTrue(encoded["situation__choking"])
        self.assertNotIn("is_emergency_119", encoded)
        restored = restore_metadata(encoded)
        self.assertEqual(restored["situation"], ["choking"])
        self.assertEqual(restored["target_group"], ["adult", "child"])
        self.assertEqual(restored["page_numbers"], [2, 3])
        self.assertEqual(restored["source_block_indexes"], [1, 2])
        self.assertNotIn("situation__choking", restored)

    def test_where_filter_combines_document_and_situation(self):
        where = build_where_filter(doc_id="EXT-02", situation="Choking")
        self.assertEqual(where, {"$and": [{"doc_id": "EXT-02"}, {"situation__choking": True}]})

    def test_chroma_upsert_and_search_round_trip(self):
        fake_client = FakeChromaClient()
        fake_module = types.SimpleNamespace(PersistentClient=lambda path: fake_client)
        with patch.dict(sys.modules, {"chromadb": fake_module}):
            store = ChromaVectorStore(
                ".test_chroma",
                "test_collection",
                embedding_model="fake-model",
                dataset_sha256="abc123",
                environment="development",
            )
            chunks = [{
                "id": "EXT-02_0001",
                "page_content": "기도폐쇄 응급처치 방법",
                "metadata": {
                    "doc_id": "EXT-02",
                    "section": "치료 방법",
                    "situation": ["choking"],
                    "page_numbers": [4],
                    "clinical_review_status": "not_reviewed",
                },
            }]
            store.upsert(chunks, np.asarray([[1.0, 0.0, 0.0]], dtype=np.float32))
            hits = store.search(
                np.asarray([1.0, 0.0, 0.0], dtype=np.float32),
                top_k=3,
                situation="choking",
            )
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].metadata["section"], "치료 방법")
        self.assertEqual(hits[0].metadata["page_numbers"], [4])
        self.assertAlmostEqual(hits[0].cosine_similarity, 1.0)

    def test_embedding_model_uses_retrieval_specific_methods(self):
        fake = FakeModel()
        embedder = EmbeddingModel(
            EmbeddingConfig(model_name="fake", device="cpu", max_seq_length=1024, show_progress_bar=False),
            model=fake,
        )
        self.assertEqual(embedder.effective_max_seq_length, 1024)
        self.assertEqual(embedder.embedding_dimension, 3)
        self.assertTrue(np.allclose(embedder.embed_query("질문"), [1.0, 0.0, 0.0]))
        docs = embedder.embed_documents(["문서 A", "문서 B"])
        self.assertEqual(docs.shape, (2, 3))
        self.assertTrue(np.allclose(docs[0], [0.0, 1.0, 0.0]))

    def test_e5_strategy_applies_instruction_to_query_and_plain_encode_to_docs(self):
        fake = FakeModel()
        embedder = EmbeddingModel(
            EmbeddingConfig(
                model_name="intfloat/multilingual-e5-large-instruct",
                device="cpu",
                max_seq_length=512,
                show_progress_bar=False,
            ),
            model=fake,
        )
        query = embedder.embed_query("기도폐쇄 응급처치")
        docs = embedder.embed_documents(["기도폐쇄 처치 방법"])
        self.assertTrue(np.allclose(query, [0.0, 0.0, 1.0]))
        self.assertTrue(np.allclose(docs[0], [0.0, 0.0, 1.0]))
        self.assertEqual(embedder.effective_max_seq_length, 512)

    def test_empty_query_is_rejected(self):
        embedder = EmbeddingModel(
            EmbeddingConfig(model_name="fake", device="cpu"), model=FakeModel()
        )
        with self.assertRaises(ValueError):
            embedder.embed_query("  ")

    def test_chroma_sets_high_hnsw_sync_threshold_and_accepts_legacy_collection(self):
        fake_client = FakeChromaClient()
        fake_module = types.SimpleNamespace(PersistentClient=lambda path: fake_client)
        with patch.dict(sys.modules, {"chromadb": fake_module}):
            store = ChromaVectorStore(
                ".test_chroma",
                "new_collection",
                embedding_model="text-embedding-3-large",
                dataset_sha256="sha-1",
                environment="development",
            )
            self.assertEqual(store.expected_collection_metadata["hnsw:sync_threshold"], 50000)

            # Simulate legacy collection without hnsw:sync_threshold in metadata
            fake_client.collections["legacy_col"] = FakeCollection(
                "legacy_col",
                {
                    "hnsw:space": "cosine",
                    "embedding_model": "text-embedding-3-large",
                    "dataset_sha256": "sha-1",
                    "index_environment": "development",
                    "schema_version": "1",
                },
            )
            legacy_store = ChromaVectorStore(
                ".test_chroma",
                "legacy_col",
                embedding_model="text-embedding-3-large",
                dataset_sha256="sha-1",
                environment="development",
            )
            self.assertEqual(legacy_store.collection_name, "legacy_col")

    def test_openai_embedding_model_detection_and_normalization(self):
        class FakeEmbeddingItem:
            def __init__(self, idx, values):
                self.index = idx
                self.embedding = values

        class FakeEmbeddingsAPI:
            def create(self, model, input):
                return types.SimpleNamespace(
                    data=[FakeEmbeddingItem(i, [3.0, 4.0]) for i, _ in enumerate(input)]
                )

        fake_openai_client = types.SimpleNamespace(embeddings=FakeEmbeddingsAPI())
        with patch.object(EmbeddingModel, "_load_model", return_value=fake_openai_client):
            embedder = EmbeddingModel(
                EmbeddingConfig(
                    model_name="text-embedding-3-large",
                    device="api",
                    normalize_embeddings=True,
                    show_progress_bar=False,
                ),
            )
        self.assertTrue(embedder.is_openai)
        q = embedder.embed_query("코피가 멈추지 않을 때 응급처치")
        self.assertEqual(q.shape, (2,))
        self.assertAlmostEqual(float(np.linalg.norm(q)), 1.0, places=5)
        docs = embedder.embed_documents(["문서 1", "문서 2"])
        self.assertEqual(docs.shape, (2, 2))


if __name__ == "__main__":
    unittest.main()
