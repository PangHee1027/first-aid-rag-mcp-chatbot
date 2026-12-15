
"""Evaluate RAG retrieval quality using a Golden QA dataset."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

import re


def get_source_id(result: dict[str, Any]) -> str | None:
    """Extract source document ID from a retrieved chunk."""

    chunk_id = str(result.get("id", ""))

    match = re.match(r"^(EXT-\d{2})_", chunk_id)

    if match:
        return match.group(1)

    metadata = result.get("metadata") or {}
    doc_id = str(metadata.get("doc_id", ""))

    if re.fullmatch(r"EXT-\d{2}", doc_id):
        return doc_id

    return None

PROJECT_ROOT = Path(__file__).resolve().parents[2]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.retrieval.retriever import Retriever


def load_golden_qa(path: Path) -> list[dict[str, Any]]:
    """Load evaluation questions and expected source document IDs."""
    if not path.exists():
        raise FileNotFoundError(f"Golden QA file not found: {path}")

    rows = []

    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)

        required_columns = {"question", "expected_source_docs"}
        if not required_columns.issubset(reader.fieldnames or []):
            raise ValueError(
                "CSV must contain: question, expected_source_docs"
            )

        for row in reader:
            question = row["question"].strip()
            expected_docs = {
                doc.strip()
                for doc in row["expected_source_docs"].split(";")
                if doc.strip()
            }

            if not question or not expected_docs:
                continue

            rows.append({
                "question": question,
                "expected_source_docs": expected_docs,
            })

    if not rows:
        raise ValueError("No valid evaluation questions found.")

    return rows


def evaluate_question(
    retriever: Retriever,
    question: str,
    expected_docs: set[str],
    top_k: int,
) -> dict[str, Any]:
    """Evaluate one question against retrieved source documents."""

    results = retriever.search(question, top_k=top_k)

    retrieved_docs = []

    for result in results:
        source_id = get_source_id(result)
        retrieved_docs.append(source_id)

    relevant_ranks = [
        rank
        for rank, source_doc in enumerate(retrieved_docs, start=1)
        if source_doc in expected_docs
    ]

    found_docs = set(retrieved_docs) & expected_docs

    hit = 1.0 if relevant_ranks else 0.0
    recall = len(found_docs) / len(expected_docs)
    reciprocal_rank = (
        1.0 / relevant_ranks[0]
        if relevant_ranks
        else 0.0
    )

    return {
        "question": question,
        "expected_source_docs": ";".join(sorted(expected_docs)),
        "retrieved_source_docs": ";".join(
            str(doc) for doc in retrieved_docs if doc
        ),
        "hit": hit,
        "recall": recall,
        "reciprocal_rank": reciprocal_rank,
    }


def run_evaluation(
    golden_qa_path: Path,
    top_k_values: list[int],
) -> None:
    """Run retrieval evaluation and save the results."""

    golden_qa = load_golden_qa(golden_qa_path)

    print(f"Evaluation questions: {len(golden_qa)}")
    print("Loading retriever...")

    retriever = Retriever()

    all_results = []

    for item in golden_qa:
        question = item["question"]
        expected_docs = item["expected_source_docs"]

        print(f"\nQuestion: {question}")

        result = evaluate_question(
            retriever=retriever,
            question=question,
            expected_docs=expected_docs,
            top_k=max(top_k_values),
        )

        all_results.append(result)

        print(f"Expected: {result['expected_source_docs']}")
        print(f"Retrieved: {result['retrieved_source_docs']}")
        print(f"Hit: {result['hit']:.2f}")
        print(f"Recall: {result['recall']:.2f}")
        print(f"Reciprocal Rank: {result['reciprocal_rank']:.2f}")

    print("\n========== Evaluation Summary ==========")

    summary = {}

    for k in top_k_values:
        hit_at_k_values = []
        recall_at_k_values = []
        reciprocal_ranks = []

        for item in golden_qa:
            result = retriever.search(
                item["question"],
                top_k=k,
            )

            expected_docs = item["expected_source_docs"]

            retrieved_docs = [
                get_source_id(entry)
                for entry in result
            ]

            found_docs = set(retrieved_docs) & expected_docs

            hit_at_k_values.append(
                1.0 if found_docs else 0.0
            )

            recall_at_k_values.append(
                len(found_docs) / len(expected_docs)
            )

            relevant_ranks = [
                rank
                for rank, doc in enumerate(retrieved_docs, start=1)
                if doc in expected_docs
            ]

            reciprocal_ranks.append(
                1.0 / relevant_ranks[0]
                if relevant_ranks
                else 0.0
            )

        metrics = {
            f"hit@{k}": sum(hit_at_k_values) / len(hit_at_k_values),
            f"recall@{k}": sum(recall_at_k_values) / len(recall_at_k_values),
            "mrr": sum(reciprocal_ranks) / len(reciprocal_ranks),
        }

        summary[str(k)] = metrics

        print(
            f"Top-{k} | "
            f"Hit@{k}: {metrics[f'hit@{k}']:.4f} | "
            f"Recall@{k}: {metrics[f'recall@{k}']:.4f} | "
            f"MRR: {metrics['mrr']:.4f}"
        )

    output_dir = PROJECT_ROOT / "data" / "processed"
    output_dir.mkdir(parents=True, exist_ok=True)

    detail_path = output_dir / "rag_eval_details.csv"
    summary_path = output_dir / "rag_eval_summary.json"

    with detail_path.open("w", encoding="utf-8-sig", newline="") as file:
        fieldnames = [
            "question",
            "expected_source_docs",
            "retrieved_source_docs",
            "hit",
            "recall",
            "reciprocal_rank",
        ]

        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_results)

    with summary_path.open("w", encoding="utf-8") as file:
        json.dump(summary, file, ensure_ascii=False, indent=2)

    print("\nEvaluation completed.")
    print(f"Details: {detail_path}")
    print(f"Summary: {summary_path}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate RAG retrieval quality."
    )

    parser.add_argument(
        "--golden-qa",
        default="data/golden_qa.csv",
        help="Path to Golden QA CSV.",
    )

    parser.add_argument(
        "--top-k",
        nargs="+",
        type=int,
        default=[1, 3, 5],
        help="K values for retrieval evaluation.",
    )

    args = parser.parse_args()

    if any(k <= 0 for k in args.top_k):
        parser.error("All top-k values must be positive integers.")

    golden_qa_path = Path(args.golden_qa)

    if not golden_qa_path.is_absolute():
        golden_qa_path = PROJECT_ROOT / golden_qa_path

    run_evaluation(
        golden_qa_path=golden_qa_path,
        top_k_values=sorted(set(args.top_k)),
    )


if __name__ == "__main__":
    main()
