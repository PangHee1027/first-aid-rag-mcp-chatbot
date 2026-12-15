from __future__ import annotations

from src.retrieval.hybrid import (
    KoreanBM25Index,
    compute_lexical_overlap,
    expand_first_aid_query,
    fuse_hybrid_results,
    is_noise_chunk,
    is_professional_only_chunk,
    tokenize_korean_medical,
)


def test_korean_medical_tokenizer_strips_particles_and_preserves_acronyms() -> None:
    tokens = tokenize_korean_medical("성인에게 심폐소생술을 시행할 때 AED와 FAST 확인법은?")
    assert "성인" in tokens
    assert "심폐소생술" in tokens
    assert "aed" in tokens
    assert "fast" in tokens


def test_query_expansion_maps_colloquial_terms_to_official_terms() -> None:
    expanded = expand_first_aid_query("숨을 안 쉬어요")
    assert expanded is not None
    assert "심폐소생술" in expanded
    assert "5cm" in expanded

    assert expand_first_aid_query("전혀 무관한 문장") is None


def test_noise_and_professional_chunk_filters() -> None:
    assert is_noise_chunk("2025년 한국 심폐소생술 가이드라인 개정 위원\n총괄운영위원회", {"doc_id": "EXT-01", "page_start": 4}) is True
    assert is_noise_chunk("참고문헌\n1. Smith J.\n2. Kim H.\n3. Lee K.", {"doc_id": "EXT-01", "page_start": 525}) is True
    assert is_noise_chunk("성인 가슴압박 깊이는 약 5cm, 속도는 분당 100~120회입니다.", {"doc_id": "EXT-01", "page_start": 84}) is False

    als_text = "전문심장소생술에서는 기관내삽관 및 정맥로 확보 후 에피네프린 정주를 고려합니다."
    assert is_professional_only_chunk(als_text, "성인 심폐소생술 방법 알려줘") is True
    assert is_professional_only_chunk(als_text, "의료진 전문소생술 기관내삽관 기준") is False


def test_bm25_and_hybrid_rrf_boosts_exact_medical_match_and_removes_noise() -> None:
    ids = ["EXT-01_0002", "EXT-02_0004", "EXT-03_0011"]
    docs = [
        "개정 위원회 명단: 기본소생술 위원장, 응급처치 위원장",
        "1세 미만의 영아 기도폐쇄는 팔 위에 얼굴을 낮게 올려 등 두드리기 5회와 두 손가락 가슴 밀어내기 5회를 시행합니다.",
        "화상 부위는 흐르는 찬물로 20분 이상 식히고 물집은 터뜨리지 않습니다.",
    ]
    metas = [
        {"doc_id": "EXT-01", "source_doc": "2025년 한국 심폐소생술 가이드라인", "section": "PDF p.4", "page_start": 4},
        {"doc_id": "EXT-02", "source_doc": "심폐소생술(이물질에 의한 기도폐쇄의 처치)", "section": "치료 방법", "situation": ["choking"]},
        {"doc_id": "EXT-03", "source_doc": "화상", "section": "치료", "situation": ["burns"]},
    ]
    bm25 = KoreanBM25Index(ids, docs, metas)
    bm25_hits = bm25.search("1세 미만 영아 기도폐쇄 가슴 밀어내기", top_k=3)
    assert bm25_hits[0]["id"] == "EXT-02_0004"

    dense_hits = [
        {"id": "EXT-01_0002", "document": docs[0], "metadata": metas[0], "distance": 0.20, "cosine_similarity": 0.80},
        {"id": "EXT-03_0011", "document": docs[2], "metadata": metas[2], "distance": 0.35, "cosine_similarity": 0.65},
        {"id": "EXT-02_0004", "document": docs[1], "metadata": metas[1], "distance": 0.38, "cosine_similarity": 0.62},
    ]
    fused = fuse_hybrid_results(
        query="1세 미만 영아 기도폐쇄 가슴 밀어내기",
        dense_hits=dense_hits,
        bm25_hits=bm25_hits,
        detected_situations=["choking"],
        top_k=3,
        filter_noise=True,
    )
    # 노이즈 청크(EXT-01_0002)는 제거되고, BM25+상황 메타데이터가 일치하는 EXT-02_0004가 1위로 올라와야 함
    assert all(item["id"] != "EXT-01_0002" for item in fused)
    assert fused[0]["id"] == "EXT-02_0004"
    assert compute_lexical_overlap("독사에 물렸을 때", docs[2]) == 0.0


def test_single_situation_coherence_filter_prunes_cross_doc_noise_but_keeps_compound() -> None:
    dense_hits = [
        {
            "id": "EXT-02_0004",
            "document": "이물질에 의한 기도폐쇄 시 등 두드리기 5회를 시행합니다.",
            "metadata": {"doc_id": "EXT-02", "source_doc": "기도폐쇄", "situation": ["choking"]},
            "distance": 0.58,
            "cosine_similarity": 0.42,
        },
        {
            "id": "EXT-15_0001",
            "document": "안외상으로 눈에 이물질이 박혔을 때는 절대 빼지 말고 안과로 이송합니다.",
            "metadata": {"doc_id": "EXT-15", "source_doc": "안외상(천공 외상)", "situation": ["eye_trauma"]},
            "distance": 0.56,
            "cosine_similarity": 0.44,
        },
        {
            "id": "EXT-15_0006",
            "document": "안구 천공 외상 후에는 눈을 누르거나 비비지 말고 보호대로 덮어야 합니다.",
            "metadata": {"doc_id": "EXT-15", "source_doc": "안외상(천공 외상)", "situation": ["eye_trauma"]},
            "distance": 0.61,
            "cosine_similarity": 0.39,
        },
        {
            "id": "EXT-01_0084",
            "document": "의식이 없고 호흡이 없으면 즉시 119에 신고하고 가슴압박을 시작합니다.",
            "metadata": {"doc_id": "EXT-01", "source_doc": "2025년 한국 심폐소생술 가이드라인", "situation": ["cpr"]},
            "distance": 0.62,
            "cosine_similarity": 0.38,
        },
    ]

    # 1) 단일 명확 상황(eye_trauma) -> EXT-15 청크가 2개 이상이므로 무관한 EXT-02(기도폐쇄) 제외
    single = fuse_hybrid_results(
        query="눈에 날카로운 이물질이 박혔는데 바로 빼내야 하나요?",
        dense_hits=dense_hits,
        bm25_hits=[],
        detected_situations=["eye_trauma"],
        top_k=3,
    )
    assert [item["metadata"]["doc_id"] for item in single] == ["EXT-15", "EXT-15"]

    # 2) 복합 응급상황(eye_trauma + cpr) -> 두 상황의 공식 문서(EXT-15, EXT-01) 모두 보존
    compound = fuse_hybrid_results(
        query="눈에 유리가 박히고 의식이 없어 숨을 안 쉬어요",
        dense_hits=dense_hits,
        bm25_hits=[],
        detected_situations=["eye_trauma", "cpr"],
        top_k=4,
    )
    compound_docs = {item["metadata"]["doc_id"] for item in compound}
    assert "EXT-15" in compound_docs
    assert "EXT-01" in compound_docs
