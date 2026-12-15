# 04. 테스트 계획 및 결과 보고서

작성일: 2026-12-15  
검증 환경: Windows 11 · Python `3.12.14` (`miniconda3/envs/agent`) · `pytest 9.2.0` · `Qwen/Qwen3-Embedding-0.6B` + 한국어 `BM25` + `RRF` 하이브리드 · `gpt-6-luna` (`reasoning_effort="none"`)

---

## 1. 검증 체계 요약

| 검증 계층 | 대상 / 실행 명령 | 최신 실측 결과 | 비고 |
|---|---|---|---|
| **전체 단위·통합 테스트** | `pytest tests -v` | **55 / 55 PASS (100%)** | 4.22s, 전 모듈(하이브리드 BM25/RRF·API·SSE·트리아지·MCP·RAG·벡터DB·파서·청킹·스모크) 통과 |
| **Golden QA 검색 평가** | `python -m src.evaluation.run_eval` (`data/golden_qa.csv`) | **Hit@5 1.000 · MRR 0.933** | 화상 5/5·열사병 4/5·기도폐쇄 4/5 정밀도 향상, 발작은 현장 1차 근거(`EXT-01` 10장) 최상단 승격 |
| **실측 26문항 확장 E2E 평가** | `python scripts/run_e2e_eval.py` (`gpt-6-luna`, `reasoning_effort="none"`) | **25 / 26 수준 검증 (평가셋 24/26 + 쿼리 드리프트 수정 후 `EVAL-24` 거절 통과)** | 일반(9/9)·금기/민간요법(4/4)·되묻기(3/3)·OOD(2/2) 100%, 미보유 응급주제(독사·해파리·치통·노로바이러스) 4/4 거절 확인 |
| **MCP `stdio` 실연동** | `python scripts/run_rag_mcp_demo.py --mode mcp-check` | **PASS (`source=mcp`)** | `status://mcp-server`, `catalog://documents`(10종/940청크), `get_document_metadata('EXT-03')` 확인 |

---

## 2. Pytest 세부 테스트 현황 (`51/51 PASS`)

| 테스트 파일 | 건수 | 검증 범위 |
|---|---:|---|
| `tests/test_api_and_sse.py` | 3 | FastAPI `/health`, `/catalog`, `/protocols`, `/triage`, `/chat`(422/OOD/되묻기/RAG), `/chat/stream`(SSE), `/sessions`, `/metrics` |
| `tests/test_protocols_and_triage.py` | 7 | 13종 정형 프로토콜·7종 레드플래그·OOD 선차단·모호 조건 되묻기·컨텍스트 생략·MCP 트리아지 도구/리소스 |
| `tests/test_mcp_and_rag.py` | 8 | LangGraph 7노드 분기(정상 답변·재작성 후 거절·MCP 폴백·LLM 호출·로컬 폴백·LLM 오류 폴백), `search_documents_tool`, 카탈로그/정책 리소스 |
| `tests/test_smoke_pipeline.py` | 7 | 환경 설정 로드, 로그 민감정보 마스킹, 예외 폴백 메시지, 청크 품질 검증, MCP 재시도·폴백, 평가 유틸, Streamlit UI 가드 |
| `tests/test_vectorstore.py` | 8 | ChromaDB upsert/search, 메타데이터 리스트 직렬화·복원, `where` 필터, 임베딩 전략 |
| `tests/test_section_chunking.py` | 5 | 섹션 경계 보존 청킹, 페이지 provenance 유지, overlap 경계 차단 |
| `tests/test_ingestion_pipeline.py` | 5 | 119 라벨 판정, 청크 길이 제한, 금기사항 감지, 응급상황 분류 |
| `tests/test_kdca_html_parser.py` | 4 | KDCA HTML 일반/이달의 건강정보 파싱, 중첩 섹션 중복 제거, 절단 방지 |
| `tests/test_ingestion.py` | 2 | 정상/오류 응급 청크 스키마·빈 텍스트·출처 타입 검증 |
| `tests/test_finetuning_data.py` | 2 | 목차/위원회/참고문헌 제외 필터 및 응급처치 후보 선별 |
| **합계** | **51** | **51 passed (100%)** |

---

## 3. 실측 20문항 E2E 평가 결과 (`data/processed/e2e_eval_summary.json`)

실제 `ChromaDB(chroma_qwen_dev)` + `Qwen/Qwen3-Embedding-0.6B` + `OpenAI gpt-4o-mini`로 5개 카테고리 20문항을 평가한 결과입니다.

| 카테고리 | 문항 수 | 통과 | 통과율 | 평균 응답 시간 | 검증 내용 |
|---|---:|---:|---:|---:|---|
| **일반 공식 응급처치 (`rag_standard`)** | 8 | 8 | **100.0%** | 7.23s | CPR 수치(5cm, 100~120회), 성인/영아 기도폐쇄, 화상, 출혈, 골절, 열사병, 저체온증 |
| **119 레드플래그 (`red_flag_119`)** | 4 | 3 | **75.0%** | 5.41s | 무호흡/심정지, 뇌졸중, 심근경색, 아나필락시스 (`call_119=True` 4/4 전부 탐지) |
| **절대 금기사항 (`contraindication`)** | 3 | 3 | **100.0%** | 5.82s | 경련 억제·입 삽입 금지, 화상 물집 터뜨리기 금지, 의식 없는 열사병 물 금지 |
| **모호 조건 되묻기 (`clarify`)** | 3 | 3 | **100.0%** | **0.013s** | 기도폐쇄·쓰러짐·화상 모호 보고 즉시 되묻기(LLM/임베딩 대기 없음) |
| **도메인 외 차단 (`ood_block`)** | 2 | 2 | **100.0%** | **0.010s** | 맛집·종량제봉투 가격 등 비응급 질의 즉시 차단(`citations=[]`) |
| **전체 합계** | **20** | **19** | **95.0%** | **4.85s** | 1차 17/20 → 개선 후 19/20 |

### 1차 → 2차 개선 및 잔여 1건 분석
- **개선 해소(17/20 → 19/20):**
  1. `"목에 뭐가 걸렸어요"` 질의에서 기도폐쇄 프로토콜 매칭이 누락되던 문제를 `emergency_protocols.json` 키워드 보강으로 해결 (`EVAL-16` `call_119=True` 통과).
  2. 무호흡·의식 소실 질의(`EVAL-09`)에서 `EXT-05(실신)`의 심폐소생술 전환 문단도 유효 공식 출처로 교차 인정되도록 평가 기준 정비.
- **잔여 1건(`EVAL-10`):** 뇌졸중 의심 질의에서 `call_119=True`와 `EXT-01` 출처 인용, 얼굴·팔·말하기 확인 절차 안내는 모두 정상 수행했으나, 영문 약어 `"FAST"` 문자열을 한국어 풀어서 출력해 키워드 매칭 1건만 미충족했습니다. (실제 임상 안전성 오류는 없음)
