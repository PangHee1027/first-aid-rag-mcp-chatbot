"""한국어 응급처치 도메인 특화 하이브리드 검색(Dense + BM25 + RRF) 및 노이즈 필터링 모듈."""

from __future__ import annotations

import math
import re
from typing import Any

# 한국어 어말 조사 제거용(2글자 이상 어근 보존)
_KO_PARTICLE_SUFFIXES = (
    "에서는",
    "으로는",
    "에게는",
    "한테는",
    "에서도",
    "으로도",
    "까지도",
    "부터는",
    "에서",
    "으로",
    "에게",
    "한테",
    "까지",
    "부터",
    "처럼",
    "보다",
    "이다",
    "은",
    "는",
    "이",
    "가",
    "을",
    "를",
    "에",
    "의",
    "로",
    "과",
    "와",
    "도",
    "만",
)

_STOPWORDS = {
    "어떻게",
    "무엇",
    "무엇인가요",
    "어떠한",
    "어떤",
    "해야",
    "하나요",
    "알려주세요",
    "알려줘",
    "되나요",
    "인가요",
    "경우",
    "때",
    "가장",
    "먼저",
    "사람",
    "환자",
    "발견",
    "발생",
    "대처",
    "방법",
    "처치",
    "응급처치",
}

# 구어체 응급 표현 → 공식 질병관리청 용어 확장 사전
_QUERY_EXPANSION_RULES: tuple[tuple[tuple[str, ...], str], ...] = (
    (("숨을 안", "숨 안", "숨안쉼", "숨안쉬", "숨못쉼", "숨이안쉬", "무호흡", "심정지", "심장마비"), "심장정지 심폐소생술 가슴압박 5cm 분당 100 120 자동심장충격기 AED"),
    (("목에 걸", "목에 뭐가", "목이 막혔", "목이막히", "먹다 숨", "먹다숨", "먹다가 숨", "질식", "사레", "하임리히"), "이물질 기도폐쇄 등 두드리기 복부 밀어내기 가슴 밀어내기"),
    (("영아", "1세 미만", "아기", "애기"), "1세 미만 영아 등 두드리기 두 손가락 가슴 밀어내기"),
    (("물집", "수포", "데였", "데임", "화상", "화상입엇"), "화상 흐르는 찬물 20분 물집 터뜨리지 장신구 제거"),
    (("피가", "출혈", "지혈", "베였", "베여", "찢어", "열상"), "열상 출혈 깨끗한 거즈 직접 압박 지혈"),
    (("뼈가 부러", "부러졌", "금 갔", "골절"), "골절 부목 고정 불필요한 이동 방지"),
    (("기절", "쓰러졌", "실신", "눈앞이 캄캄"), "실신 반응 호흡 확인 회복자세 119 심폐소생술"),
    (("경련", "발작", "뇌전증", "간질", "몸을 떨"), "경련 발작 측면 눕히기 억제 금지 입 물체 금지 5분 119"),
    (("열사병", "열탈진", "일사병", "더위 먹", "폭염", "온열"), "온열질환 열사병 시원한 장소 체온 낮추기 의식 수분 금지 119"),
    (("저체온", "동상", "한랭", "추위에", "얼어"), "저체온증 동상 따뜻한 실내 젖은 옷 제거 보온"),
    (("뇌졸중", "한쪽 마비", "팔에 힘", "말이 어눌", "얼굴 처", "fast"), "뇌졸중 FAST 얼굴 팔 말하기 119 삼킴 장애 음식 금지"),
    (("심근경색", "가슴통증", "가슴 통증", "흉통", "가슴압박감", "가슴을 쥐어짜", "가슴이 쥐어짜", "가슴이 조이"), "심근경색 가슴통증 119 구급차 아스피린 금기"),
    (("아나필락시스", "입술이 붓", "입술이 부", "얼굴이 붓", "얼굴이 부", "목이 붓", "목이 부", "목이 막히", "목이막히", "기도가 붓", "두드러기", "알레르기 쇼크", "에피네프린"), "아나필락시스 전신 알레르기 반응 에피네프린 자가주사기 119"),
    (("천식", "흡입기", "스페이서"), "천식 발작 흡입기관지확장제 스페이서 119"),
    (("쇼크", "다리 올리기"), "쇼크 바로누운자세 회복 자세 수동적 다리 올리기 119"),
    (("염좌", "삐었", "삐어", "접질", "발목 삠"), "염좌 인대 손상 PRICE 보호 안정 냉찜질 압박 거상 온찜질 금지"),
    (("코피", "비출혈", "코에서 피"), "코피 비출혈 전방 후방 고개 앞으로 숙이기 콧방울 압박 10 15분"),
    (("독사", "뱀에 물", "뱀 물림", "벌에 쏘", "벌에 쏘엿", "벌 쏘임", "교상", "개에 물"), "동물 곤충 응급상황 뱀 독사 물림 심장 아래 입 빨아내기 금지 벌침 카드 제거 아나필락시스 119"),
    (("독극물", "중독", "농약", "제초제", "살충제", "세제", "락스", "일산화탄소"), "독극물 섭취 독성물질 중독 억지 구토 금지 물 우유 금지 119"),
    (("안외상", "눈 외상", "눈 천공", "안구", "눈에 이물", "눈에 날카로운", "이물질이 박", "눈 다쳤", "쇳가루", "눈에 쇳가루"), "안외상 천공 외상 각막 공막 눈 누르기 비비기 금지 안과 응급실"),
    (("소아 발열", "아이 열", "아기 열", "고열", "열성경련"), "소아 발열 대처법 열성경련 수분 보충 5분 119"),
    (("탈구", "어깨 빠", "어깨가 빠", "견관절", "관절 빠", "관절이 빠"), "스포츠 손상 견관절 어깨 관절 탈구 고정 임의 정복 금지"),
    (("뇌진탕", "뇌손상", "두부 외상", "두부외상", "머리 부딪", "머리를 부딪", "머리 다쳤"), "외상성 뇌손상 뇌진탕 두통 구토 의식 변화 24 48시간 관찰 119"),
    (("저혈당", "혈당이 떨어", "혈당 떨어", "당뇨", "인슐린 쇼크"), "당뇨병 급성 합병증 저혈당 70 당질 15 20g 주스 사탕 설탕 의식 음식 금지 119"),
    (("치아외상", "치아 외상", "치아손상", "치아 탈구", "이가 빠졌", "이빨", "치아가 빠졌", "앞니가", "빠진 치아", "치아 보관", "이가 부러"), "치아외상 치아손상 완전 탈구 파절 뿌리 우유 생리식염수 보관 치과"),
    (("물에 빠", "익수", "물놀이 사고"), "물에 빠짐 익수 구조 도구 119 심폐소생술 저체온증 보온 척추 손상"),
)

# 목차·위원회·참고문헌 등 비처치성 노이즈 청크 판별 패턴
_NOISE_PATTERNS = (
    re.compile(r"개정\s*위원|총괄운영위원회|전문위원회|저술위원회|위원장"),
    re.compile(r"^\s*연\s*혁\b"),
    re.compile(r"^\s*목\s*차\b"),
    re.compile(r"발행인\s*[:·]|인쇄처\s*[:·]|ISBN"),
)

# 의료진 전용 전문소생술 신호 (일반인 질의에서 우선순위 하향)
_PROFESSIONAL_ONLY_PATTERNS = (
    re.compile(r"기관내삽관|기관삽관|후두경|정맥로\s*확보|골강내|바소프레신|아미오다론|리도카인|에피네프린\s*정주|제세동\s*에너지\s*줄|신생아\s*소생술|전문심장소생술"),
)

_PROFESSIONAL_QUERY_HINTS = ("의료진", "전문소생술", "응급구조사", "병원 내", "기관내삽관", "신생아소생술")

# 상황 코드 → 공식 문서 ID 매핑 (메타데이터 정렬 가점용)
_SITUATION_DOC_MAP: dict[str, set[str]] = {
    "cpr": {"EXT-01"},
    "choking": {"EXT-02", "EXT-01"},
    "burns": {"EXT-03"},
    "fracture": {"EXT-04"},
    "syncope": {"EXT-05", "EXT-01"},
    "seizure": {"EXT-01", "EXT-06"},
    "bleeding": {"EXT-07", "EXT-08"},
    "heat_illness": {"EXT-09"},
    "cold_injury": {"EXT-10"},
    "stroke": {"EXT-01", "EXT-23"},
    "chest_pain": {"EXT-01", "EXT-24"},
    "anaphylaxis": {"EXT-01", "EXT-22"},
    "asthma": {"EXT-01", "EXT-25"},
    "shock": {"EXT-01"},
    "sprain": {"EXT-11"},
    "epistaxis": {"EXT-12"},
    "bites_stings": {"EXT-13"},
    "poisoning": {"EXT-14"},
    "eye_trauma": {"EXT-15"},
    "pediatric_fever": {"EXT-16"},
    "dislocation": {"EXT-17"},
    "head_trauma": {"EXT-18"},
    "hypoglycemia": {"EXT-19"},
    "dental_trauma": {"EXT-20"},
    "drowning": {"EXT-21", "EXT-01"},
}


def _strip_korean_particle(token: str) -> str:
    if len(token) <= 2:
        return token
    for suffix in _KO_PARTICLE_SUFFIXES:
        if token.endswith(suffix) and len(token) - len(suffix) >= 2:
            return token[: -len(suffix)]
    return token


def tokenize_korean_medical(text: str, *, include_bigrams: bool = True) -> list[str]:
    """한국어 응급처치 어휘 + 영문 의학 약어 + 핵심 2음절 바이그램을 추출합니다."""
    if not text:
        return []
    raw_tokens = re.findall(r"[가-힣]{2,}|[a-zA-Z]{2,}[0-9]*|[0-9]+(?:cm|mm|분|회|세|%)?", text.lower())
    tokens: list[str] = []
    for raw in raw_tokens:
        if re.fullmatch(r"[가-힣]+", raw):
            stem = _strip_korean_particle(raw)
            if stem not in _STOPWORDS:
                tokens.append(stem)
                if include_bigrams and len(stem) >= 4:
                    # 복합 명사(심폐소생술, 기도폐쇄, 열사병, 저체온증 등) 부분 일치 보강
                    for i in range(0, len(stem) - 1, 2):
                        sub = stem[i : i + 2]
                        if len(sub) == 2 and sub not in _STOPWORDS:
                            tokens.append(sub)
        else:
            tokens.append(raw)
    return tokens


def expand_first_aid_query(query: str) -> str | None:
    """구어체 응급 질의를 질병관리청 공식 용어로 보강한 보조 검색 질의를 반환합니다."""
    norm = " ".join((query or "").strip().lower().split())
    if not norm:
        return None
    compact = norm.replace(" ", "")
    expansions: list[str] = []
    for triggers, expanded_terms in _QUERY_EXPANSION_RULES:
        if any(
            (t in norm) or (len(t.replace(" ", "")) >= 3 and t.replace(" ", "") in compact)
            for t in triggers
        ):
            expansions.append(expanded_terms)
    if not expansions:
        return None
    merged = " ".join(dict.fromkeys(" ".join(expansions).split()))
    return f"{query.strip()} {merged}"


def is_noise_chunk(text: str, metadata: dict[str, Any] | None = None) -> bool:
    """목차·위원회 명단·참고문헌 등 응급처치 근거로 부적절한 노이즈 청크를 판별합니다."""
    meta = metadata or {}
    section = str(meta.get("section") or "").strip().lower()
    if "참고문헌" in section or "목차" in section or "연혁" in section:
        return True

    doc_id = str(meta.get("doc_id") or "").upper()
    page_start = meta.get("page_start")
    if doc_id == "EXT-01" and isinstance(page_start, int):
        # EXT-01 앞부분 연혁/위원/목차(p.1~10) 및 뒷부분 참고문헌/판권(p.522+)
        if page_start <= 8 or page_start >= 522:
            return True

    head = (text or "")[:300]
    if any(p.search(head) for p in _NOISE_PATTERNS):
        return True

    # 참고문헌 리스트 비율이 높은 청크 제외
    ref_lines = re.findall(r"(?:^|\n)\s*\d+\.\s+[A-Z][a-z]+", text or "")
    if len(ref_lines) >= 3:
        return True
    return False


def is_professional_only_chunk(text: str, query: str) -> bool:
    """일반인 질의에서 의료진 전용 전문소생술 청크인지 판별합니다."""
    q_lower = (query or "").lower()
    if any(hint in q_lower for hint in _PROFESSIONAL_QUERY_HINTS):
        return False
    return any(p.search(text or "") for p in _PROFESSIONAL_ONLY_PATTERNS)


def compute_lexical_overlap(query: str, text: str) -> float:
    """질의 핵심 키워드와 청크 본문 간의 어휘 일치 비율(0.0~1.0)을 계산합니다."""
    q_tokens = set(tokenize_korean_medical(query, include_bigrams=False))
    if not q_tokens:
        return 0.0
    doc_tokens = set(tokenize_korean_medical(text, include_bigrams=False))
    if not doc_tokens:
        return 0.0
    matched = 0
    for qt in q_tokens:
        if qt in doc_tokens or any(qt in dt or (len(dt) >= 2 and dt in qt) for dt in doc_tokens):
            matched += 1
    return round(matched / len(q_tokens), 4)


class KoreanBM25Index:
    """ChromaDB 청크 코퍼스 기반 경량 한국어 BM25 어휘 검색 인덱스."""

    def __init__(
        self,
        chunk_ids: list[str],
        documents: list[str],
        metadatas: list[dict[str, Any]],
    ) -> None:
        self.chunk_ids = list(chunk_ids)
        self.documents = list(documents)
        self.metadatas = list(metadatas)
        self._tokenized_corpus: list[list[str]] = [
            tokenize_korean_medical(
                f"{m.get('source_doc', '')} {m.get('section', '')} {doc}"
            )
            for doc, m in zip(self.documents, self.metadatas)
        ]
        self._bm25: Any = None
        self._init_bm25()

    def _init_bm25(self) -> None:
        if not self._tokenized_corpus:
            return
        try:
            from rank_bm25 import BM25Okapi

            self._bm25 = BM25Okapi(self._tokenized_corpus)
        except ImportError:
            self._bm25 = None

    def search(
        self,
        query: str,
        *,
        top_k: int = 20,
        doc_id: str | None = None,
        situation: str | None = None,
        clinical_reviewed_only: bool = False,
    ) -> list[dict[str, Any]]:
        """BM25 점수 상위 청크를 반환합니다."""
        q_tokens = tokenize_korean_medical(query)
        if not q_tokens or not self.chunk_ids:
            return []

        if self._bm25 is not None:
            raw_scores = self._bm25.get_scores(q_tokens)
        else:
            # rank_bm25 미설치 환경용 TF-IDF 간이 폴백
            q_set = set(q_tokens)
            raw_scores = [
                float(sum(1 for t in doc_toks if t in q_set)) / math.sqrt(len(doc_toks) + 1.0)
                for doc_toks in self._tokenized_corpus
            ]

        candidates: list[tuple[float, int]] = []
        for idx, score in enumerate(raw_scores):
            if score <= 0.0:
                continue
            meta = self.metadatas[idx]
            if doc_id and str(meta.get("doc_id") or "") != doc_id:
                continue
            if clinical_reviewed_only and meta.get("clinical_review_status") != "approved":
                continue
            if situation:
                sits = meta.get("situation") or []
                if isinstance(sits, str):
                    sits = [sits]
                if situation.lower() not in [str(s).lower() for s in sits]:
                    continue
            candidates.append((float(score), idx))

        candidates.sort(key=lambda item: item[0], reverse=True)
        results: list[dict[str, Any]] = []
        for score, idx in candidates[:top_k]:
            results.append(
                {
                    "id": self.chunk_ids[idx],
                    "document": self.documents[idx],
                    "metadata": self.metadatas[idx],
                    "bm25_score": round(score, 4),
                }
            )
        return results


def fuse_hybrid_results(
    *,
    query: str,
    dense_hits: list[dict[str, Any]],
    bm25_hits: list[dict[str, Any]],
    expanded_dense_hits: list[dict[str, Any]] | None = None,
    expanded_bm25_hits: list[dict[str, Any]] | None = None,
    detected_situations: list[str] | None = None,
    top_k: int = 5,
    filter_noise: bool = True,
    rrf_k: int = 30,
    w_dense: float = 0.65,
    w_bm25: float = 0.35,
) -> list[dict[str, Any]]:
    """Dense + BM25(+ 확장 질의) 결과를 RRF·노이즈 제거·상황 메타데이터 정렬로 융합합니다."""
    pool: dict[str, dict[str, Any]] = {}

    def _ensure_entry(hit: dict[str, Any]) -> dict[str, Any]:
        cid = str(hit["id"])
        entry = pool.get(cid)
        if entry is None:
            entry = {
                "id": cid,
                "document": hit["document"],
                "metadata": dict(hit.get("metadata") or {}),
                "distance": hit.get("distance"),
                "cosine_similarity": float(hit.get("cosine_similarity") or 0.0),
                "bm25_score": float(hit.get("bm25_score") or 0.0),
                "rrf_score": 0.0,
            }
            pool[cid] = entry
        else:
            if hit.get("cosine_similarity") is not None:
                cand_cos = float(hit["cosine_similarity"])
                if cand_cos > entry["cosine_similarity"]:
                    entry["cosine_similarity"] = cand_cos
                    entry["distance"] = hit.get("distance", 1.0 - cand_cos)
            if hit.get("bm25_score") is not None:
                entry["bm25_score"] = max(entry["bm25_score"], float(hit["bm25_score"]))
        return entry

    # 1. 원질의 Dense & BM25 RRF 누적
    for rank, hit in enumerate(dense_hits, start=1):
        e = _ensure_entry(hit)
        e["rrf_score"] += w_dense / (rrf_k + rank)

    for rank, hit in enumerate(bm25_hits, start=1):
        e = _ensure_entry(hit)
        e["rrf_score"] += w_bm25 / (rrf_k + rank)

    # 2. 공식 용어 확장 질의 결과(보조 가중치 0.45배)
    for rank, hit in enumerate(expanded_dense_hits or [], start=1):
        e = _ensure_entry(hit)
        e["rrf_score"] += (w_dense * 0.45) / (rrf_k + rank)

    for rank, hit in enumerate(expanded_bm25_hits or [], start=1):
        e = _ensure_entry(hit)
        e["rrf_score"] += (w_bm25 * 0.45) / (rrf_k + rank)

    # 3. 상황 메타데이터 정렬 대상 문서 집합 계산
    preferred_docs: set[str] = set()
    preferred_sits: set[str] = set()
    for sit in detected_situations or []:
        s_norm = sit.strip().lower()
        preferred_sits.add(s_norm)
        preferred_docs.update(_SITUATION_DOC_MAP.get(s_norm, set()))

    scored_items: list[dict[str, Any]] = []
    for entry in pool.values():
        doc_text = entry["document"]
        meta = entry["metadata"]

        if filter_noise and is_noise_chunk(doc_text, meta):
            continue

        rank_score = float(entry["rrf_score"])
        lex_overlap = compute_lexical_overlap(query, f"{meta.get('source_doc', '')} {meta.get('section', '')} {doc_text}")

        # 상황 메타데이터/공식 문서 일치 보너스
        doc_id = str(meta.get("doc_id") or "").upper()
        chunk_sits = meta.get("situation") or []
        if isinstance(chunk_sits, str):
            chunk_sits = [chunk_sits]
        chunk_sit_set = {str(s).lower() for s in chunk_sits}

        if preferred_docs and doc_id in preferred_docs:
            rank_score += 0.008
        if preferred_sits and (preferred_sits & chunk_sit_set):
            rank_score += 0.006

        # 어휘 직접 일치 보너스 (약어·정확한 의학 용어 강화)
        rank_score += lex_overlap * 0.010

        # 일반인 질의에서 의료진 전용 전문소생술 청크 하향 조정
        if is_professional_only_chunk(doc_text, query):
            rank_score *= 0.65

        # BM25 전용으로만 잡혀 dense distance가 없는 경우 보수적 하한 설정
        if entry["distance"] is None:
            entry["distance"] = round(1.0 - entry["cosine_similarity"], 4)

        enriched_meta = dict(meta)
        enriched_meta["bm25_score"] = round(entry["bm25_score"], 4)
        enriched_meta["rrf_score"] = round(rank_score, 5)
        enriched_meta["lexical_overlap"] = lex_overlap
        enriched_meta["retrieval_mode"] = "hybrid_dense_bm25_rrf"

        scored_items.append(
            {
                "id": entry["id"],
                "document": doc_text,
                "metadata": enriched_meta,
                "distance": round(float(entry["distance"]), 4),
                "cosine_similarity": round(float(entry["cosine_similarity"]), 4),
                "bm25_score": round(entry["bm25_score"], 4),
                "rrf_score": round(rank_score, 5),
                "lexical_overlap": lex_overlap,
            }
        )

    scored_items.sort(key=lambda item: (item["rrf_score"], item["cosine_similarity"]), reverse=True)

    # 폐쇄형 응급 도메인 단일 상황 정합성 필터:
    # 명확히 단일 응급 상황(len(preferred_sits) == 1)이 탐지되었고 해당 공식 문서 청크가
    # 유효 유사도(>= 0.25)로 2개 이상 확보된 경우, 공통 의학어("이물질", "출혈" 등)로 혼입된
    # 무관한 타 문서 청크를 제외한다. 복합 응급상황(>= 2개)은 모든 관련 문서를 그대로 유지한다.
    if len(preferred_sits) == 1 and preferred_docs:
        coherent_items = [
            item
            for item in scored_items
            if str(item["metadata"].get("doc_id") or "").upper() in preferred_docs
            and (item["cosine_similarity"] >= 0.25 or not dense_hits)
        ]
        if len(coherent_items) >= 2:
            return coherent_items[:top_k]

    return scored_items[:top_k]
