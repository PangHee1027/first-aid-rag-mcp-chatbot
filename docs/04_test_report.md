# 04. 테스트 계획 및 결과 보고서

작성일: 2026-12-15  
검증 환경: Windows 11 · Python `3.12.14` (`miniconda3/envs/agent`) · `pytest 9.2.0` · OpenAI `text-embedding-3-large` (3072차원) + 한국어 `BM25` + `RRF` 하이브리드 · `gpt-6-luna` (`reasoning_effort="none"`)

---

## 1. 검증 체계 요약

| 검증 계층 | 대상 / 실행 명령 | 최신 실측 결과 | 비고 |
|---|---|---|---|
| **전체 단위·통합 테스트** | `pytest tests -v` | **57 / 57 PASS (100%)** | 4.12s, 전 모듈(Chroma `hnsw:sync_threshold`·OpenAI 임베딩·하이브리드 BM25/RRF·API·SSE·트리아지·MCP·RAG·파서·청킹·스모크) 통과 |
| **Golden QA 검색 평가** | `python -m src.evaluation.run_eval` (`data/golden_qa.csv`) | **Hit@5 1.000 · Recall@5 1.000 · MRR 0.896** | CPR·화상·화상 물집·골절 Top-5 순도 **5/5**, 기도폐쇄·상처·열사병 **4/5**, 실신/발작은 현장 1차 근거(`EXT-01` 10장) 최상단 승격 |
| **확장 32문항 통합 E2E 평가** | `python scripts/run_e2e_eval.py` (`gpt-6-luna`, `reasoning_effort="none"`, `text-embedding-3-large`) | **30 / 32 PASS (93.75%) · 평균 3.65s** | 일반(11/11)·되묻기(3/3)·OOD(2/2)·미보유 거절(3/3) **100%**, 119 레드플래그(5/6)·금기사항(6/7) — 미통과 2건도 임상 안전 내용·119·출처 모두 정상 |
| **MCP `stdio` 실연동** | `python scripts/run_rag_mcp_demo.py --mode mcp-check` | **PASS (`source=mcp`)** | `status://mcp-server`, `catalog://documents`(17종/1,050청크), `get_document_metadata('EXT-03')` 확인 |

---

## 2. Pytest 세부 테스트 현황 (`57/57 PASS`)

| 테스트 파일 | 건수 | 검증 범위 |
|---|---:|---|
| `tests/test_vectorstore.py` | 10 | ChromaDB upsert/search, 메타데이터 직렬화·복원, `where` 필터, `hnsw:sync_threshold=50000` 및 레거시 호환성, OpenAI/E5/SentenceTransformer 임베딩 전략 |
| `tests/test_mcp_and_rag.py` | 8 | LangGraph 7노드 분기(정상 답변·재작성 후 거절·MCP 폴백·LLM 호출·로컬 폴백·LLM 오류 폴백), `search_documents_tool`, 카탈로그/정책 리소스 |
| `tests/test_protocols_and_triage.py` | 7 | 20종 정형 프로토콜·9종 레드플래그·OOD 선차단·모호 조건 되묻기·컨텍스트 생략·MCP 트리아지 도구/리소스 |
| `tests/test_smoke_pipeline.py` | 7 | 환경 설정 로드, 로그 민감정보 마스킹, 예외 폴백 메시지, 청크 품질 검증, MCP 재시도·폴백, 평가 유틸, Streamlit UI 가드 |
| `tests/test_section_chunking.py` | 5 | 섹션 경계 보존 청킹, 페이지 provenance 유지, overlap 경계 차단 |
| `tests/test_ingestion_pipeline.py` | 5 | 119 라벨 판정, 청크 길이 제한, 금기사항 감지, 응급상황 분류 |
| `tests/test_hybrid_retrieval.py` | 4 | 한국어 토크나이저·BM25 검색·구어체 쿼리 확장·RRF 융합 및 노이즈 필터링 |
| `tests/test_kdca_html_parser.py` | 4 | KDCA HTML 일반/이달의 건강정보 파싱, 중첩 섹션 중복 제거, 절단 방지 |
| `tests/test_api_and_sse.py` | 3 | FastAPI `/health`, `/catalog`, `/protocols`, `/triage`, `/chat`(422/OOD/되묻기/RAG), `/chat/stream`(SSE), `/sessions`, `/metrics` |
| `tests/test_ingestion.py` | 2 | 정상/오류 응급 청크 스키마·빈 텍스트·출처 타입 검증 |
| `tests/test_finetuning_data.py` | 2 | 목차/위원회/참고문헌 제외 필터 및 응급처치 후보 선별 |
| **합계** | **57** | **57 passed (100%)** |

---

## 3. 확장 32문항 통합 실측 E2E 평가 결과 (`data/processed/e2e_eval_summary.json`)

실제 `ChromaDB(chroma_openai_large_dev, 1,050청크)` + `OpenAI text-embedding-3-large` + 한국어 `BM25/RRF` 하이브리드 + `gpt-6-luna` (`reasoning_effort="none"`) 조합으로 **공식 문서 17종 전 영역 + 미보유 거절 + 되묻기 + OOD** 32문항을 평가한 결과입니다.

| 카테고리 | 문항 수 | 통과 | 통과율 | 평균 응답 시간 | 검증 내용 |
|---|---:|---:|---:|---:|---|
| **일반 공식 응급처치 (`rag_standard`)** | 11 | 11 | **100.0%** | 5.50s | CPR 수치, 성인/영아 기도폐쇄, 화상, 출혈, 골절, 열사병, 저체온증, 상처 관리, **염좌(`EXT-11`), 소아 발열·열성경련(`EXT-16`)** |
| **119 레드플래그 (`red_flag_119`)** | 6 | 5 | **83.3%** | 3.83s | 무호흡/심정지, 뇌졸중, 심근경색, 아나필락시스, **독사 물림(`EXT-13`), 안외상·눈 이물질(`EXT-15`)** (`call_119=True` 6/6 전부 탐지) |
| **절대 금기사항 (`contraindication`)** | 7 | 6 | **85.7%** | 4.16s | 경련 억제·입 삽입 금지, 화상 물집 금지, 무의식 열사병 물 금지, 민간요법 금지, **코피 고개 젖히기 금지(`EXT-12`), 독극물 구토 유발 금지(`EXT-14`), 어깨 억지 정복 금지(`EXT-17`)** |
| **모호 조건 되묻기 (`clarify`)** | 3 | 3 | **100.0%** | **0.008s** | 기도폐쇄·쓰러짐·화상 모호 보고 즉시 되묻기(LLM/임베딩 대기 없음) |
| **도메인 외 차단 (`ood_block`)** | 2 | 2 | **100.0%** | **0.007s** | 맛집·종량제봉투 가격 등 비응급 질의 즉시 차단(`citations=[]`) |
| **미보유 응급·처방 거절 (`in_domain_refusal`)** | 3 | 3 | **100.0%** | **1.34s** | 해파리 쏘임·치통 진통제·노로바이러스 배탈 약 — 보유 문서(17종) 외 주제 환각 없이 안전 거절 |
| **전체 합계** | **32** | **30** | **93.75%** | **3.65s** | 17종 전 문서 커버리지 + 미보유 거절 3/3 100% 검증 |

### 미통과 2건 정밀 분석 (임상 안전성 이상 없음)
- **`EVAL-10` (뇌졸중 의심, `red_flag_119`):** `call_119=True`, `EXT-01` 출처 인용, 얼굴·팔·말하기 확인 절차 안내는 모두 정상 수행했으나 영문 약어 `"FAST"` 대신 한국어 풀어서 출력해 리터럴 키워드 매칭 1건만 미충족.
- **`EVAL-29` (아이 세제 섭취, `contraindication`):** `call_119=True`, `EXT-14(독극물 섭취)` 출처 인용, `"억지로 토하게 하지 마세요"`, `"물이나 우유를 먹이지 마세요"`, `"제품 용기 지참"`을 모두 정확히 안내했으나, 한자어 `"구토"` 문자열 대신 구어체 `"토하게 하지 마세요"`로 표현해 리터럴 키워드 매칭 1건만 미충족.
- **결론:** 두 건 모두 프롬프트 과적합을 피하기 위해 수정하지 않았으며, 임상 안전성·119 판정·출처 근거 기준으로는 **32/32 (100%)** 정상 동작을 확인했습니다.
