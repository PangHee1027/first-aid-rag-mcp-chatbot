from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROJECT_ROOT = ROOT
MODELS = [
    ("Qwen/Qwen3-Embedding-0.6B", "qwen3_embedding_0_6b"),
    ("BAAI/bge-m3", "bge_m3"),
]


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        raise FileNotFoundError(f"파일을 찾을 수 없습니다: {path}")
    items: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig") as f:
        for line_no, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                items.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path.name}:{line_no} JSON 오류: {exc}") from exc
    return items


def normalize_text(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())


def load_corpus(chunks_path: Path) -> list[dict[str, Any]]:
    raw = read_jsonl(chunks_path)
    corpus: list[dict[str, Any]] = []
    for row in raw:
        text = normalize_text(row.get("page_content"))
        metadata = row.get("metadata") or {}
        if not text:
            continue
        # Include source and section context in the searchable passage.
        source = normalize_text(metadata.get("source_doc"))
        section = normalize_text(metadata.get("section"))
        passage = "\n".join(part for part in (source, section, text) if part)
        corpus.append({
            "id": str(row.get("id", f"chunk_{len(corpus)}")),
            "text": passage,
            "doc_id": str(metadata.get("doc_id", "")),
            "section": str(metadata.get("section", "")),
            "source_doc": source,
            "clinical_review_status": str(metadata.get("clinical_review_status", "not_reviewed")),
            "usage_rights_review": str(metadata.get("usage_rights_review", "unknown")),
        })
    if not corpus:
        raise ValueError("유효한 청크가 없습니다. chunks.jsonl의 page_content를 확인하세요.")
    return corpus


def load_queries(path: Path) -> list[dict[str, Any]]:
    queries = read_jsonl(path)
    for q in queries:
        if not q.get("query") or not q.get("expected_doc_ids"):
            raise ValueError(f"평가 질문에 query 또는 expected_doc_ids가 없습니다: {q}")
    return queries


def evaluate_ranking(
    model_name: str,
    queries: list[dict[str, Any]],
    corpus: list[dict[str, Any]],
    scores: np.ndarray,
    top_k: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    detail_rows: list[dict[str, Any]] = []
    reciprocal_ranks: list[float] = []
    section_reciprocal_ranks: list[float] = []
    hits = {1: 0, 3: 0, 5: 0}
    section_hits_3 = 0
    section_query_count = 0

    for qi, query in enumerate(queries):
        order = np.argsort(-scores[qi])
        expected_docs = {str(x) for x in query["expected_doc_ids"]}
        expected_sections = [str(x).strip().lower() for x in query.get("expected_sections", []) if str(x).strip()]

        doc_rank = None
        section_rank = None
        top_items = []
        for rank, idx in enumerate(order, start=1):
            item = corpus[int(idx)]
            doc_match = item["doc_id"] in expected_docs
            section_match = (
                doc_match and expected_sections
                and any(token in item["section"].lower() for token in expected_sections)
            )
            if doc_match and doc_rank is None:
                doc_rank = rank
            if section_match and section_rank is None:
                section_rank = rank
            if rank <= min(top_k, 5):
                top_items.append((rank, item, float(scores[qi, idx])))

        reciprocal_ranks.append(1.0 / doc_rank if doc_rank else 0.0)
        for k in hits:
            if doc_rank is not None and doc_rank <= k:
                hits[k] += 1
        if expected_sections:
            section_query_count += 1
            section_reciprocal_ranks.append(1.0 / section_rank if section_rank else 0.0)
            if section_rank is not None and section_rank <= 3:
                section_hits_3 += 1

        top1 = top_items[0] if top_items else (None, {}, None)
        detail_rows.append({
            "model": model_name,
            "query_id": query.get("query_id", ""),
            "query": query["query"],
            "expected_doc_ids": ";".join(sorted(expected_docs)),
            "expected_sections": ";".join(expected_sections),
            "first_expected_doc_rank": doc_rank or "",
            "first_expected_section_rank": section_rank or "",
            "top1_doc_id": top1[1].get("doc_id", ""),
            "top1_section": top1[1].get("section", ""),
            "top1_score": f"{top1[2]:.6f}" if top1[2] is not None else "",
            "top5": " | ".join(
                f"{rank}:{item['doc_id']}:{item['section']}:{score:.4f}"
                for rank, item, score in top_items
            ),
            "review_status": query.get("review_status", "unspecified"),
        })

    n = len(queries)
    summary = {
        "model": model_name,
        "queries": n,
        "chunks": len(corpus),
        "recall_at_1": round(hits[1] / n, 4) if n else 0,
        "recall_at_3": round(hits[3] / n, 4) if n else 0,
        "recall_at_5": round(hits[5] / n, 4) if n else 0,
        "mrr_doc": round(float(np.mean(reciprocal_ranks)), 4) if reciprocal_ranks else 0,
        "section_queries": section_query_count,
        "section_recall_at_3": round(section_hits_3 / section_query_count, 4) if section_query_count else "",
        "section_mrr": round(float(np.mean(section_reciprocal_ranks)), 4) if section_reciprocal_ranks else "",
    }
    return detail_rows, summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare multilingual embedding retrieval on the project's chunks.")
    parser.add_argument("--project-root", type=Path, default=DEFAULT_PROJECT_ROOT,
                        help="기존 응급처치 챗봇 프로젝트 루트 경로")
    parser.add_argument("--chunks", type=Path, default=None, help="chunks.jsonl 경로")
    parser.add_argument("--queries", type=Path, default=ROOT / "data/evaluation/retrieval_queries.jsonl")
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--max-seq-length", type=int, default=1024)
    parser.add_argument("--device", choices=["auto", "cpu", "cuda"], default="auto")
    parser.add_argument("--models", nargs="*", default=[name for name, _ in MODELS],
                        help="비교할 Hugging Face 모델 ID")
    args = parser.parse_args()

    project_root = args.project_root.resolve()
    chunks_path = args.chunks or (project_root / "data/processed/chunks.jsonl")
    output_dir = args.output_dir or (project_root / "data/evaluation/embedding_benchmark")
    output_dir.mkdir(parents=True, exist_ok=True)

    corpus = load_corpus(chunks_path.resolve())
    queries = load_queries(args.queries.resolve())
    query_texts = [q["query"] for q in queries]
    passage_texts = [item["text"] for item in corpus]

    import torch
    from sentence_transformers import SentenceTransformer

    if args.device == "auto":
        device = "cuda" if torch.cuda.is_available() else "cpu"
    else:
        device = args.device
        if device == "cuda" and not torch.cuda.is_available():
            raise RuntimeError("--device cuda로 지정했지만 CUDA를 사용할 수 없습니다.")

    print(f"프로젝트: {project_root}")
    print(f"청크: {len(corpus):,}개 / 평가 질문: {len(queries)}개 / device={device}")
    print("주의: 이 결과는 초안 검색 벤치마크이며, 임상적 안전성이나 색인 사용 권한을 승인하지 않습니다.")

    all_detail: list[dict[str, Any]] = []
    summaries: list[dict[str, Any]] = []
    for model_id in args.models:
        short_name = next((short for name, short in MODELS if name == model_id), model_id.replace("/", "_"))
        print(f"\n[{model_id}] 모델 로딩 중...")
        started = time.time()
        try:
            model = SentenceTransformer(model_id, device=device)
            model.max_seq_length = args.max_seq_length
            doc_embeddings = model.encode_document(
                passage_texts,
                batch_size=args.batch_size,
                show_progress_bar=True,
                convert_to_numpy=True,
                normalize_embeddings=True,
            )
            query_embeddings = model.encode_query(
                query_texts,
                batch_size=args.batch_size,
                show_progress_bar=True,
                convert_to_numpy=True,
                normalize_embeddings=True,
            )
            score_matrix = np.asarray(query_embeddings) @ np.asarray(doc_embeddings).T
            detail_rows, summary = evaluate_ranking(model_id, queries, corpus, score_matrix, top_k=5)
            summary["elapsed_seconds"] = round(time.time() - started, 1)
            summary["embedding_dimension"] = int(doc_embeddings.shape[1])
            all_detail.extend(detail_rows)
            summaries.append(summary)
            print(
                f"완료: R@1={summary['recall_at_1']}, R@3={summary['recall_at_3']}, "
                f"R@5={summary['recall_at_5']}, MRR={summary['mrr_doc']}"
            )
            del model, doc_embeddings, query_embeddings, score_matrix
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception as exc:
            print(f"모델 실행 실패: {type(exc).__name__}: {exc}")
            summaries.append({"model": model_id, "error": f"{type(exc).__name__}: {exc}"})

    detail_path = output_dir / "embedding_benchmark_details.csv"
    summary_path = output_dir / "embedding_benchmark_summary.csv"

    if all_detail:
        with detail_path.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=list(all_detail[0].keys()))
            writer.writeheader()
            writer.writerows(all_detail)
    if summaries:
        summary_fields = list(dict.fromkeys(k for row in summaries for k in row.keys()))
        with summary_path.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=summary_fields)
            writer.writeheader()
            writer.writerows(summaries)

    print("\n벤치마크 종료")
    print(f"요약: {summary_path}")
    print(f"상세: {detail_path}")
    if not all_detail:
        print("주의: 모든 모델 실행에 실패했습니다. 위 오류를 확인하세요.")
        return 1
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"오류: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise
