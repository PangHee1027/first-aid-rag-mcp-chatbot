
from pathlib import Path
import sys
import argparse


# 프로젝트 루트를 Python 모듈 검색 경로에 추가
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.retrieval import Retriever


def print_search_results(query, results):
    """검색 결과를 출력한다."""

    if not results:
        print("검색 결과가 없습니다.")
        return

    print(f"\n검색 질문: {query}")
    print(f"검색 결과: {len(results)}개")

    for i, result in enumerate(results, start=1):
        metadata = result["metadata"]

        print("\n" + "=" * 60)
        print(f"[검색 결과 {i}]")

        print(f"ChromaDB ID: {result['id']}")
        print(f"출처: {metadata.get('publisher')}")
        print(f"문서명: {metadata.get('source_doc')}")
        print(f"문서 ID: {metadata.get('doc_id')}")
        print(f"섹션: {metadata.get('section')}")
        print(
            f"임상 검토: "
            f"{metadata.get('clinical_review_status')}"
        )
        print(f"거리: {result['distance']:.4f}")

        print("\n[문서 내용]")
        print(result["document"])

    print("\n검색 테스트 완료")


def main():
    parser = argparse.ArgumentParser(
        description="ChromaDB 기반 응급처치 문서 검색 테스트"
    )

    parser.add_argument(
        "--query",
        required=True,
        help="검색 질문"
    )

    parser.add_argument(
        "--persist-dir",
        default="data/vectorstore/chroma_qwen_dev",
        help="ChromaDB 저장 경로"
    )

    parser.add_argument(
        "--model",
        default="Qwen/Qwen3-Embedding-0.6B",
        help="임베딩 모델 이름"
    )

    parser.add_argument(
        "--collection",
        default="first_aid_qwen3_embedding_0_6b_dev",
        help="ChromaDB 컬렉션 이름"
    )

    parser.add_argument(
        "--device",
        default="cpu",
        help="모델 실행 장치"
    )

    parser.add_argument(
        "--top-k",
        type=int,
        default=5,
        help="검색 결과 개수"
    )

    args = parser.parse_args()

    # 검색기 초기화
    retriever = Retriever(
        persist_dir=args.persist_dir,
        model_name=args.model,
        collection_name=args.collection,
        device=args.device
    )

    print("=" * 60)
    print("ChromaDB 연결 성공")
    print("컬렉션:", retriever.collection.name)
    print("저장된 문서 수:", retriever.document_count)
    print("=" * 60)

    # 문서 검색
    results = retriever.search(
        query=args.query,
        top_k=args.top_k
    )

    # 결과 출력
    print_search_results(
        query=args.query,
        results=results
    )


if __name__ == "__main__":
    main()
