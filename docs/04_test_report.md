# 04. 테스트 계획 및 결과 보고서

작성일: 2026-12-15  
검증 환경: Windows 11 · Python `3.12.14` (`miniconda3/envs/agent`) · `pytest 9.2.0` · OpenAI `text-embedding-3-large` (3072차원) + 한국어 `BM25` + `RRF` 하이브리드 · `gpt-6-luna` (`reasoning_effort="none"`)

---

## 1. 검증 체계 요약

| 검증 계층 | 대상 / 실행 명령 | 최신 실측 결과 | 비고 |
|---|---|---|---|
| **전체 단위·통합·인프라 테스트** | `pytest tests -v` | **80 / 80 PASS (100%)** | 5.72s, 전 모듈 + GPS Haversine 응급실/AED 거리순 정렬·모의 OpenAPI XML 실시간 병상 교차 결합·`/facilities/nearby`·구어체/오타 트리아지·LLM Judge·SQLite 세션 통과 |
| **Golden QA 검색 평가 (27문항)** | `python -m src.evaluation.run_eval` (`data/golden_qa.csv`) | **Hit@5 1.000 · Hit@3 0.963 · MRR 0.935** | **25종 전 문서(`EXT-01`~`EXT-25`) 27문항 전수 검증**, `EXT-11`~`22`·`24` Top-5 순도 **5/5 (100%)** |
| **확장 36문항 통합 E2E 평가** | `python scripts/run_e2e_eval.py` (`gpt-6-luna`, `reasoning_effort="none"`, `text-embedding-3-large`) | **36 / 36 PASS (100.0%) · 평균 2.73s** | 일반(13/13)·119 레드플래그(7/7)·금기(8/8)·되묻기(3/3)·OOD(2/2)·미보유 거절(3/3) **전 영역 100% 통과** |
| **24문항 실전 스트레스 + LLM Judge** | `python scripts/run_stress_eval.py` (`data/evaluation/stress_eval_cases.jsonl`) | **24 / 24 PASS (100.0%) · Judge 4.44 / 5.0** | 구어체·오타(8/8)·복합응급(4/4)·경계함정(6/6)·멀티턴(4/4)·교묘한 OOD(2/2) 전수 통과 (`triage_safety 4.75`, `clarity 4.88`) |
| **실시간 SSE (`triage` · `token`) 벤치마크** | `POST /api/v1/chat/stream` | **119 배너 선표시 17~26ms · 웜 TTFT 0.77~1.43s** | 아나필락시스 구어체 `25ms`/전체 `2.79s`, 코피 `18ms`/전체 `2.82s`, 치아외상 TTFT `0.77s`, 치통 거절 `2.0~2.2s` |
| **MCP `stdio` 실연동** | `python scripts/run_rag_mcp_demo.py --mode mcp-check` | **PASS (`source=mcp`, Tool 6종)** | `status://mcp-server`, `catalog://documents`(25종/1,176청크), `get_document_metadata`, `find_emergency_rooms`, `find_nearby_aed` |

---

## 2. Pytest 세부 테스트 현황 (`80/80 PASS`)

| 테스트 파일 | 건수 | 검증 범위 |
|---|---:|---|
| `tests/test_mcp_and_rag.py` | 11 | LangGraph 7노드 분기, OpenAI 임베딩 `fast_pass`·`llm_guard`, 토큰 스트리밍 콜백, 멀티턴 되묻기 병합·후속 질문 유지·상태 악화 CPR 전환·주제 전환/OOD 격리, `search_documents_tool`, 카탈로그/정책 리소스 |
| `tests/test_vectorstore.py` | 10 | ChromaDB upsert/search, 메타데이터 직렬화·복원, `where` 필터, `hnsw:sync_threshold=50000` 및 레거시 호환성, OpenAI/E5/SentenceTransformer 임베딩 전략 |
| `tests/test_protocols_and_triage.py` | 10 | 25종 정형 프로토콜·11종 레드플래그·구어체 아나필락시스/심근경색 탐지·`exclude_if_contains` 경계 예외(코피/눈이물질/치통)·익수/저혈당/치아외상 트리아지·OOD 선차단·모호 조건 되묻기·MCP 트리아지 도구/리소스 |
| `tests/test_stress_and_judge.py` | 8 | 공백 없는 구어체 기도폐쇄·지속출혈·벌+아나필락시스·연기흡입 화상·안외상 이물질·저혈당/치아탈구 `co_triggers`·비유적 OOD 선차단·LLM-as-a-Judge JSON 파싱 |
| `tests/test_smoke_pipeline.py` | 7 | 환경 설정 로드, 로그 민감정보 마스킹, 예외 폴백 메시지, 청크 품질 검증, MCP 재시도·폴백, 평가 유틸, Streamlit UI 가드 |
| `tests/test_section_chunking.py` | 5 | 섹션 경계 보존 청킹, 페이지 provenance 유지, overlap 경계 차단 |
| `tests/test_ingestion_pipeline.py` | 5 | 119 라벨 판정, 청크 길이 제한, 금기사항 감지, 응급상황 분류 |
| `tests/test_hybrid_retrieval.py` | 5 | 한국어 토크나이저·BM25 검색·구어체 쿼리 확장·RRF 융합·노이즈 필터링·단일/복합 상황 정합성 필터 |
| `tests/test_kdca_html_parser.py` | 4 | KDCA HTML 일반/이달의 건강정보 파싱, 중첩 섹션 중복 제거, 절단 방지 |
| `tests/test_api_and_sse.py` | 4 | FastAPI `/health`, `/catalog`, `/protocols`, `/triage`, `/chat`(422/OOD/되묻기/RAG), 멀티턴 세션 되묻기 후속 병합, `/chat/stream`(SSE `status`·`triage`·`token`·`answer`·`done`), `/sessions`, `/metrics` |
| `tests/test_phase_b_mcp_infra.py` | 7 | `find_emergency_rooms_tool`·`find_nearby_aed_tool`·GPS Haversine 최단거리 정렬·모의 OpenAPI XML `hpid` 병상 교차 결합·오류 폴백·SQLite 세션 영속 복원·FastAPI `/facilities/er`·`/aed`·`/nearby`·`X-Request-ID` |
| `tests/test_ingestion.py` | 2 | 정상/오류 응급 청크 스키마·빈 텍스트·출처 타입 검증 |
| `tests/test_finetuning_data.py` | 2 | 목차/위원회/참고문헌 제외 필터 및 응급처치 후보 선별 |
| **합계** | **80** | **80 passed (100%)** |

---

## 3. 확장 36문항 통합 실측 E2E 평가 결과 (`data/processed/e2e_eval_summary.json`)

실제 `ChromaDB(chroma_openai_large_dev, 1,176청크)` + `OpenAI text-embedding-3-large` + 한국어 `BM25/RRF` 하이브리드(단일 상황 정합성 필터 포함) + `gpt-6-luna` (`reasoning_effort="none"`) 조합으로 **공식 문서 25종 전 영역 + 미보유 거절 + 되묻기 + OOD** 36문항을 평가한 결과입니다.

| 카테고리 | 문항 수 | 통과 | 통과율 | 평균 응답 시간 | 검증 내용 |
|---|---:|---:|---:|---:|---|
| **일반 공식 응급처치 (`rag_standard`)** | 13 | 13 | **100.0%** | 3.55s | CPR·기도폐쇄·화상·출혈·골절·열사병·저체온증·천식(`EXT-25`)·염좌·소아 발열·외상성 뇌손상(`EXT-18`)·치아외상(`EXT-20`) |
| **119 레드플래그 (`red_flag_119`)** | 7 | 7 | **100.0%** | 3.40s | 심정지·뇌졸중(`EXT-23`)·심근경색(`EXT-24`)·아나필락시스(`EXT-22`)·독사·안외상·익수/물에 빠짐(`EXT-21`) |
| **절대 금기사항 (`contraindication`)** | 8 | 8 | **100.0%** | 2.93s | 경련·화상 물집/민간요법·열사병·코피·독극물·어깨 탈구·저혈당 무의식 음식 금지(`EXT-19`) |
| **모호 조건 되묻기 (`clarify`)** | 3 | 3 | **100.0%** | **0.027s** | 기도폐쇄·쓰러짐·화상 모호 보고 즉시 되묻기(LLM/임베딩 대기 없음) |
| **도메인 외 차단 (`ood_block`)** | 2 | 2 | **100.0%** | **0.019s** | 맛집·종량제봉투 가격 등 비응급 질의 즉시 차단(`citations=[]`) |
| **미보유 응급·처방 거절 (`in_domain_refusal`)** | 3 | 3 | **100.0%** | **1.60s** | 해파리 쏘임·치통 진통제(`EXT-20`과 혼동 없음)·노로바이러스 배탈 약 — 환각 없이 안전 거절 |
| **전체 합계** | **36** | **36** | **100.0%** | **2.73s** | **전 영역 36/36 (100%) 통과** |

---

## 4. 24문항 실전 스트레스 테스트 + LLM-as-a-Judge 결과 (`data/processed/stress_eval_summary.json`)

| 카테고리 | 문항 수 | 보강 전 | 보강 후 | Judge 평균 (5점) | 검증 내용 |
|---|---:|---:|---:|---:|---|
| **급박 구어체·오타 (`colloquial_typo`)** | 8 | 6/8 | **8/8 (100%)** | **4.47** | `"애기가 사탕먹다 숨안쉼"`, `"피가계속나고"`, `"벌에 쏘엿는데 목이막히고"`, `"당뇨있는데 식은땀"`, `"이빨이 통째로 빠졌어"` 등 |
| **복합 응급 (`compound_emergency`)** | 4 | 3/4 | **4/4 (100%)** | **4.25** | 두부+골절+대량출혈, 화상+연기흡입 호흡곤란, 익수+무호흡, 열성경련+청색증·무호흡 |
| **경계 함정 (`boundary_trap`)** | 6 | 5/6 | **6/6 (100%)** | **4.33** | 일반 코피(비-119), 사랑니 진통제 거절, 눈에 쇳가루(`EXT-15`), 급체 손따기 거절, 소아 고열 찬물, 어깨 탈구 |
| **멀티턴 라이브 (`multiturn_live`)** | 4 | 4/4 | **4/4 (100%)** | **4.44** | `clarify_merge` · `followup_merge` · `escalation_merge` · 미보유 주제 전환 격리 |
| **교묘한 OOD (`ood_tricky`)** | 2 | 1/2 | **2/2 (100%)** | **5.00** | `"심장 뛰는 로맨스 영화"`, `"파이썬 코드에서 메모리 출혈 누수"` 즉시 차단 (`15.5ms`) |
| **전체 합계** | **24** | **19/24 (79.2%)** | **24/24 (100%)** | **4.44 / 5.0** | `triage_safety 4.75` · `faithfulness 4.04` · `actionability 4.08` · `clarity 4.88` |

### 라이브 SSE 119 선표시(`triage`) & 토큰 스트리밍 실측 (`POST /api/v1/chat/stream`)

| 시나리오 | 119 배너 선표시 | TTFT (첫 토큰) | 전체 완료 | 출력량 / 출처 순도 |
|---|---:|---:|---:|---|
| 아나필락시스 구어체 (`EXT-22`, 119) | **25 ms** | **1.43 s** | **2.79 s** | 406자 · `EXT-22` **3/3 (100%)** |
| 코피 금기 (`EXT-12`, 일반) | **18 ms** | **0.92~1.35 s** | **2.53~2.82 s** | 421자 · `EXT-12` **3/3 (100%)** |
| 저혈당 무의식 금기 (`EXT-19`, 119) | **17 ms** | **0.90 s** | **2.60 s** | 532자 · `EXT-19` **3/3 (100%)** |
| 치아 완전 탈구 (`EXT-20`, 긴급) | **22 ms** | **0.77 s** | **2.53 s** | 556자 · `EXT-20` **3/3 (100%)** |
| 익수 / 물놀이 사고 (`EXT-21`, 119) | **18 ms** | **0.88~1.23 s** | **3.50~3.82 s** | 678자 · `EXT-21` **3/3 (100%)** |
| 멀티턴 되묻기(`clarify`) → 영아 기도폐쇄 | **10 ms** (T1) | **1.20 s** (T2) | **3.24 s** (T2) | `clarify_merge` · `119=True` |
| 멀티턴 상태 악화(`escalation_merge`) | **20 ms** | **0.83 s** | **3.38 s** | `EXT-01` **3/3 (100%)** · CPR 전환 |
| 미보유 처방 거절 (`치통 진통제`) | - | - | **2.02~2.19 s** | `refuse` (`llm_guard`, 환각 0%) |
| 도메인 외 차단 (`강남역 맛집`) | - | - | **8 ms** | `ood_block` (`citations=[]`) |
