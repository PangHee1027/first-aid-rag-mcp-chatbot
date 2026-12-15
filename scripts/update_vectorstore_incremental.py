"""기존 ChromaDB 임베딩을 보존하면서 신규 청크만 증분 임베딩·업서트하는 스크립트.

사용 예시:
  conda activate agent
  python scripts/update_vectorstore_incremental.py
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

import chromadb

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.embedding.embedding_model import (
    EmbeddingConfig,
    EmbeddingModel,
    build_document_embedding_text,
)
from src.retrieval.index_store import read_chunks, sha256_chunks
from src.vectorstore.chroma_store import make_chroma_metadata


def main() -> None:
    parser = argparse.ArgumentParser(description="ChromaDB 증분 임베딩 및 업서트")
    parser.add_argument("--input", type=Path, default=PROJECT_ROOT / "data/processed/chunks.jsonl")
    parser.add_argument(
        "--persist-dir",
        type=Path,
        default=PROJECT_ROOT / "data/vectorstore/chroma_qwen_dev",
    )
    parser.add_argument(
        "--collection",
        default="first_aid_qwen3_embedding_0_6b_dev",
    )
    parser.add_argument("--model", default="Qwen/Qwen3-Embedding-0.6B")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--batch-size", type=int, default=8)
    args = parser.parse_args()

    started = time.perf_counter()
    chunks = read_chunks(args.input)
    new_sha = sha256_chunks(chunks)

    client = chromadb.PersistentClient(path=str(args.persist_dir))
    collection = client.get_collection(name=args.collection)
    existing_ids = set(collection.get(include=[])["ids"])

    pending_chunks = [c for c in chunks if str(c.get("id") or "").strip() not in existing_ids]
    print(
        f"전체 청크: {len(chunks)}개 | 기존 인덱싱: {len(existing_ids)}개 | "
        f"신규 증분 대상: {len(pending_chunks)}개"
    )

    if pending_chunks:
        embedder = EmbeddingModel(
            EmbeddingConfig(
                model_name=args.model,
                device=args.device,
                max_seq_length=1024,
                batch_size=args.batch_size,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
        )
        texts = [build_document_embedding_text(c) for c in pending_chunks]
        embeddings = embedder.embed_documents(texts)

        ids = [str(c["id"]).strip() for c in pending_chunks]
        docs = [str(c["page_content"]).strip() for c in pending_chunks]
        metas = [make_chroma_metadata(c.get("metadata") or {}) for c in pending_chunks]

        collection.upsert(
            ids=ids,
            embeddings=embeddings.tolist(),
            documents=docs,
            metadatas=metas,
        )

    # 컬렉션 메타데이터의 dataset_sha256 갱신 (Chroma는 hnsw:* 키 수정 불가하므로 제외)
    updated_meta = {
        k: v
        for k, v in dict(collection.metadata or {}).items()
        if not str(k).startswith("hnsw:")
    }
    updated_meta["dataset_sha256"] = new_sha
    collection.modify(metadata=updated_meta)

    elapsed = round(time.perf_counter() - started, 3)
    report_path = args.persist_dir / f"{args.collection}_build_report.json"
    report = {
        "status": "completed_incremental",
        "environment": "development",
        "input_path": str(args.input),
        "source_chunks": len(chunks),
        "indexed_chunks": int(collection.count()),
        "newly_added_chunks": len(pending_chunks),
        "collection_name": args.collection,
        "persist_dir": str(args.persist_dir),
        "embedding_model": args.model,
        "device": args.device,
        "effective_max_seq_length": 1024,
        "embedding_dimension": 1024,
        "dataset_sha256": new_sha,
        "elapsed_seconds": elapsed,
        "clinical_review_note": (
            "Development-only index. Chunks are not clinically approved and "
            "source usage rights are not cleared for public/commercial use."
        ),
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"증분 인덱싱 완료: 총 {collection.count()}개 청크 ({elapsed}s)")


if __name__ == "__main__":
    main()
