# 04. 테스트 계획 및 결과 보고서

작성일: 2026-12-15  
검증 환경: Windows 11 · Python `3.12.14` (`miniconda3/envs/agent`) · `pytest 9.2.0` · OpenAI `text-embedding-3-large` (3072차원) + 한국어 `BM25` + `RRF` 하이브리드 · `gpt-6-luna` (`reasoning_effort="none"`)

---

## 1. 검증 체계 요약

| 검증 계층 | 대상 / 실행 명령 | 최신 실측 결과 | 비고 |
|---|---|---|---|
| **전체 단위·통합 테스트** | `pytest tests -v` | **62 / 62 PASS (100%)** | 4.50s, 전 모듈(단일 상황 정합성 필터·경계 예외·OpenAI 임베딩 고속 통과 보정·SSE 토큰 스트리밍·Chroma `hnsw:sync_threshold`·하이브리드 BM25/RRF·API·트리아지·MCP·RAG·파서·청킹·스모크) 통과 |
| **Golden QA 검색 평가** | `python -m src.evaluation.run_eval` (`data/golden_qa.csv`) | **Hit@5 1.000 · Recall@5 1.000 · MRR 0.896** | CPR·화상·화상 물집·골절 Top-5 순도 **5/5**, 기도폐쇄·상처·열사병 **4/5**, 실신/발작은 현장 1차 근거(`EXT-01` 10장) 최상단 승격 |
| **확장 32문항 통합 E2E 평가** | `python scripts/run_e2e_eval.py` (`gpt-6-luna`, `reasoning_effort="none"`, `text-embedding-3-large`) | **32 / 32 PASS (100.0%) · 평균 2.73s** | 6개 전 카테고리(일반 11/11·119 6/6·금기 7/7·되묻기 3/3·OOD 2/2·미보유 거절 3/3) **100% 통과**, P0 보정 전(3.65s) 대비 **-25.2% 단축** |
| **실시간 SSE TTFT 벤치마크** | `POST /api/v1/chat/stream` (`token` SSE 이벤트) | **웜 TTFT 0.85~1.30s · 전체 2.52~2.93s** | CPR TTFT **848ms** / 코피 **915ms** / 독사 **1,296ms** / 해파리 미보유 거절 **1,449ms**(`llm_guard`) |
| **MCP `stdio` 실연동** | `python scripts/run_rag_mcp_demo.py --mode mcp-check` | **PASS (`source=mcp`)** | `status://mcp-server`, `catalog://documents`(17종/1,050청크), `get_document_metadata('EXT-03')` 확인 |

---

## 2. Pytest 세부 테스트 현황 (`62/62 PASS`)

| 테스트 파일 | 건수 | 검증 범위 |
|---|---:|---|
| `tests/test_vectorstore.py` | 10 | ChromaDB upsert/search, 메타데이터 직렬화·복원, `where` 필터, `hnsw:sync_threshold=50000` 및 레거시 호환성, OpenAI/E5/SentenceTransformer 임베딩 전략 |
| `tests/test_mcp_and_rag.py` | 10 | LangGraph 7노드 분기(정상 답변·재작성 후 거절·MCP 폴백·LLM 호출·로컬 폴백·LLM 오류 폴백), OpenAI 임베딩 `fast_pass` 보정·미보유 `llm_guard` 유지, 토큰 스트리밍 콜백, `search_documents_tool`, 카탈로그/정책 리소스 |
| `tests/test_protocols_and_triage.py` | 9 | 20종 정형 프로토콜·9종 레드플래그·구어체 아나필락시스/심근경색 탐지·`exclude_if_contains` 경계 예외(코피/눈이물질)·OOD 선차단·모호 조건 되묻기·MCP 트리아지 도구/리소스 |
| `tests/test_smoke_pipeline.py` | 7 | 환경 설정 로드, 로그 민감정보 마스킹, 예외 폴백 메시지, 청크 품질 검증, MCP 재시도·폴백, 평가 유틸, Streamlit UI 가드 |
| `tests/test_section_chunking.py` | 5 | 섹션 경계 보존 청킹, 페이지 provenance 유지, overlap 경계 차단 |
| `tests/test_ingestion_pipeline.py` | 5 | 119 라벨 판정, 청크 길이 제한, 금기사항 감지, 응급상황 분류 |
| `tests/test_hybrid_retrieval.py` | 5 | 한국어 토크나이저·BM25 검색·구어체 쿼리 확장·RRF 융합·노이즈 필터링·단일/복합 상황 정합성 필터 |
| `tests/test_kdca_html_parser.py` | 4 | KDCA HTML 일반/이달의 건강정보 파싱, 중첩 섹션 중복 제거, 절단 방지 |
| `tests/test_api_and_sse.py` | 3 | FastAPI `/health`, `/catalog`, `/protocols`, `/triage`, `/chat`(422/OOD/되묻기/RAG), `/chat/stream`(SSE `status`·`token`·`answer`·`done`), `/sessions`, `/metrics` |
| `tests/test_ingestion.py` | 2 | 정상/오류 응급 청크 스키마·빈 텍스트·출처 타입 검증 |
| `tests/test_finetuning_data.py` | 2 | 목차/위원회/참고문헌 제외 필터 및 응급처치 후보 선별 |
| **합계** | **62** | **62 passed (100%)** |

---

## 3. 확장 32문항 통합 실측 E2E 평가 결과 (`data/processed/e2e_eval_summary.json`)

실제 `ChromaDB(chroma_openai_large_dev, 1,050청크)` + `OpenAI text-embedding-3-large` + 한국어 `BM25/RRF` 하이브리드 + `gpt-6-luna` (`reasoning_effort="none"`) 조합에 P0 최적화(`FAST_GUARD_PASS_SCORE_OPENAI=0.40` 보정 + 토큰 스트리밍)를 적용해 **공식 문서 17종 전 영역 + 미보유 거절 + 되묻기 + OOD** 32문항을 평가한 결과입니다.

| 카테고리 | 문항 수 | 통과 | 통과율 | 평균 응답 시간 | 검증 내용 |
|---|---:|---:|---:|---:|---|
| **일반 공식 응급처치 (`rag_standard`)** | 11 | 11 | **100.0%** | 4.05s | CPR 수치, 성인/영아 기도폐쇄, 화상, 출혈, 골절, 열사병, 저체온증, 상처 관리, **염좌(`EXT-11`), 소아 발열·열성경련(`EXT-16`)** |
| **119 레드플래그 (`red_flag_119`)** | 6 | 6 | **100.0%** | 3.21s | 무호흡/심정지, 뇌졸중, 심근경색, 아나필락시스, **독사 물림(`EXT-13`), 안외상·눈 이물질(`EXT-15`)** (`call_119=True` 6/6 전부 탐지) |
| **절대 금기사항 (`contraindication`)** | 7 | 7 | **100.0%** | 2.65s | 경련 억제·입 삽입 금지, 화상 물집 금지, 무의식 열사병 물 금지, 민간요법 금지, **코피 고개 젖히기 금지(`EXT-12`), 독극물 구토 유발 금지(`EXT-14`), 어깨 억지 정복 금지(`EXT-17`)** |
| **모호 조건 되묻기 (`clarify`)** | 3 | 3 | **100.0%** | **0.005s** | 기도폐쇄·쓰러짐·화상 모호 보고 즉시 되묻기(LLM/임베딩 대기 없음) |
| **도메인 외 차단 (`ood_block`)** | 2 | 2 | **100.0%** | **0.004s** | 맛집·종량제봉투 가격 등 비응급 질의 즉시 차단(`citations=[]`) |
| **미보유 응급·처방 거절 (`in_domain_refusal`)** | 3 | 3 | **100.0%** | **1.66s** | 해파리 쏘임·치통 진통제·노로바이러스 배탈 약 — 보유 문서(17종) 외 주제 환각 없이 안전 거절 |
| **전체 합계** | **32** | **32** | **100.0%** | **2.73s** | 17종 전 문서 커버리지 + 미보유 거절 3/3 **전 문항 100% 통과** |

### 라이브 SSE 토큰 스트리밍 실측 (`POST /api/v1/chat/stream`)

| 시나리오 | TTFT (첫 토큰) | 전체 완료 | 스트리밍 토큰 수 | 경로 / 가드 모드 |
|---|---:|---:|---:|---|
| 콜드 첫 호출 (화상 물집) | 6.95s | 8.45s | 330 | `rag` (`fast_pass`) |
| 웜 CPR (가슴압박 기준) | **0.85s** | **2.52s** | 319 | `rag` (`fast_pass`) |
| 웜 코피 금기 (`EXT-12`) | **0.92s** | **2.75s** | 244 | `rag` (`fast_pass`) |
| 웜 독사 물림 (`EXT-13`, 119) | **1.30s** | **2.93s** | 314 | `rag` (`fast_pass`) |
| 웜 미보유 거절 (해파리) | - | **1.45s** | 0 | `refuse` (`llm_guard`) |
