# 04. 테스트 계획 및 결과 보고서

최종 갱신일: 2026-12-18  
검증 환경: Windows 11 · Python `3.12.14` (`miniconda3/envs/agent`) · `pytest 9.2.0` · Flutter `3.50.3` / Dart `3.14.3` · OpenAI `text-embedding-3-large` (3072차원) + 한국어 `BM25` + `RRF` 하이브리드 · `gpt-6-luna` (`reasoning_effort="none"`)

---

## 1. 검증 체계 요약

| 검증 계층 | 대상 / 실행 명령 | 최신 실측 결과 | 비고 |
|---|---|---|---|
| **전체 백엔드 단위·통합·현장 강건성 테스트** | `pytest tests -q` | **175 / 175 PASS (100%)** | 9.98s — 전 모듈 + 비유 OOD 20종 + 오타·사투리·패닉·STT 소음 환각 차단 + 14종 되묻기 + Sticky 119 + `RF-13`/`RF-14` + 복합 증상 + 멀티모달 + Admin API |
| **40개 라이브 응급의학 임상 정확성 시뮬레이션** | `python scripts/run_clinical_simulation.py` | **40 / 40 PASS (100.0%)** | 25종 전체 프로토콜 핵심 수치·119 판정·절대 금기·출처(30건) + 오타·사투리·패닉·되묻기 병합·Sticky 119·독립 주제 전환·화학화상·CPR 악화·OOD·처방 거절(10건) 전수 검증 |
| **Flutter 사용자 앱 · 관리자 콘솔 테스트** | `flutter analyze && flutter test` (`mobile/`) | **0 issues · 10 / 10 PASS** | 스플래시, 3탭·OSM 마커 클릭, Push-to-Talk STT/TTS, 사진 Visual Triage, 고정 높이 스와이프 액션 카드, 기기 내 상담 기록, 동적 예측 후속 버튼, 하이브리드 C안 119 배너/TTS, 새 에피소드 119 리셋, 되묻기 일반 문장 렌더링 |
| **비유적 OOD + 일상 배경 실제 응급 실측 (20문항)** | `python scripts/run_figurative_ood_eval.py` | **20 / 20 PASS (100.0%)** | 연애·금융·유머·IT 비유 100% 차단 + 일상 배경 실제 응급 오차단 0건 |
| **Golden QA 검색 평가 (27문항)** | `python -m src.evaluation.run_eval` (`data/golden_qa.csv`) | **Hit@5 1.000 · Hit@3 0.963 · MRR 0.935** | **25종 전 문서(`EXT-01`~`EXT-25`) 27문항 전수 검증**, `EXT-11`~`22`·`24` Top-5 순도 **5/5 (100%)** |
| **확장 36문항 통합 E2E 평가** | `python scripts/run_e2e_eval.py` | **36 / 36 PASS (100.0%) · 평균 2.73s** | 일반(13/13)·119 레드플래그(7/7)·금기(8/8)·되묻기(3/3)·OOD(2/2)·미보유 거절(3/3) **전 영역 100% 통과** |
| **24문항 실전 스트레스 + LLM Judge** | `python scripts/run_stress_eval.py` | **24 / 24 PASS (100.0%) · Judge 4.44 / 5.0** | 구어체·오타(8/8)·복합응급(4/4)·경계함정(6/6)·멀티턴(4/4)·교묘한 OOD(2/2) 전수 통과 (`triage_safety 4.75`, `clarity 4.88`) |
| **실시간 SSE (`triage` · `token`) 벤치마크** | `POST /api/v1/chat/stream` | **119 배너 선표시 17~26ms · 웜 TTFT 0.77~1.43s** | 아나필락시스 구어체 `25ms`/전체 `2.79s`, 코피 `18ms`/전체 `2.82s`, 치아외상 TTFT `0.77s`, 치통 거절 `2.0~2.2s` |
| **MCP `stdio` 실연동** | `python scripts/run_rag_mcp_demo.py --mode mcp-check` | **PASS (`source=mcp`, Tool 6종)** | `status://mcp-server`, `catalog://documents`(25종/1,176청크), `get_document_metadata`, `find_emergency_rooms`, `find_nearby_aed` |

---

## 2. Pytest 세부 테스트 현황 (`175/175 PASS`)

| 테스트 파일 | 주요 검증 범위 |
|---|---|
| `tests/test_field_robustness.py` | **신규(53건):** 0ms 오타(8종)·사투리(5종)·패닉 구제(3종)·비유 OOD 비오분류(4종)·조건부 LLM 사투리 폴백·STT 소음 환각 차단(10종)·25종+세부 단계 예측 후속 버튼·Sticky 119 & 독립 주제 분리·`RF-13` 화학/전기/광범위 화상·신규 11종 되묻기 & 8종 비과잉 되묻기 |
| `tests/test_figurative_ood.py` | 1단계 규칙 비유적 OOD(14종) + 일상 배경 실제 응급 비오차단(6종) + 2단계 `llm_guard` 비유 OOD 승격 |
| `tests/test_vision_triage.py` | 인메모리 사진 Visual Triage · 비의료 사진 거절 · 벌 쏘임 국소/전신 분리 · 호흡곤란(`RF-12`) 멀티턴 맥락 보존 |
| `tests/test_voice_stt.py` | 인메모리 Push-to-Talk STT · 확장자/용량 검증 · `whisper-1` 자동 폴백 · Zero-Retention 확인 |
| `tests/test_admin_api.py` | 관리자 콘솔 API (`overview`, `sessions` 이상치 필터, `debug/inspect`, `evaluations`, `knowledge`, `X-Admin-Key`) |
| `tests/test_mcp_and_rag.py` | LangGraph 7노드 분기, OpenAI 임베딩 `fast_pass`·`llm_guard`, 토큰 스트리밍, 멀티턴 3종 병합·격리, 복합 위급 증상(`CPR+출혈`) 보강 검색 및 안전망 |
| `tests/test_protocols_and_triage.py` | 25종 정형 프로토콜·14종 레드플래그·14종 되묻기·`exclude_if_contains` 경계 예외·MCP 트리아지 도구/리소스 |
| `tests/test_vectorstore.py` / `test_hybrid_retrieval.py` / `test_stress_and_judge.py` / `test_api_and_sse.py` / `test_phase_b_mcp_infra.py` / `test_ingestion*` / `test_kdca_html_parser.py` / `test_section_chunking.py` / `test_smoke_pipeline.py` / `test_finetuning_data.py` | ChromaDB HNSW 호환, BM25/RRF 융합, FastAPI REST/SSE, GPS 응급실·AED 교차 결합, SQLite 세션 영속화, 파서·청킹·민감정보 마스킹 전 모듈 검증 |
| **합계** | **175 passed (100%)** |

---

## 2-1. 40개 라이브 응급의학 임상 정확성 시뮬레이션 (`data/processed/clinical_simulation_summary.json`)

실제 가동 중인 FastAPI(`http://192.168.0.28:8000/api/v1/chat`) + ChromaDB(1,176청크) + `gpt-6-luna` 대상으로 **25종 전체 프로토콜의 핵심 임상 수치·119 판정·절대 금기사항·출처 표기(30건)**와 **오타·사투리·패닉·복합응급·멀티턴·경계 안전(10건)**을 실행했습니다.

- **1차 실행 (37/40, 92.5%)에서 발굴·즉시 수정한 7대 임상 정밀도 항목 (`ADR-43`):**
  1. `머리를 부딪히고 구토` 조사 변형 → `RF-10` `co_triggers` 보강 (`call_119=True`)
  2. `저혈당` 되묻기 후 `의식이 흐리고 삼키질 못해요` → `RF-11` `co_triggers` 보강 (`call_119=True`)
  3. `개방성 골절(뼈 노출)`·`열사병 의식 흐림` → `RF-14` 신설 및 `RF-02` 보강 (`call_119=True`)
  4. `세제·화학 약품이 눈에 들어갔어요` → `RF-09` `co_triggers` 보강 + `PROTO-BURNS`/`PROTO-POISONING` 안외상 제외(`eye_trauma` 100% 순도)
  5. `생후 8개월 아기가 음식물이...` → `PROTO-BITES` `["개","물"]` → `["개에","물"]`/`["강아지","물"]` 정밀화로 오매칭 제거
  6. `천식 발작` → `PROTO-SEIZURE` `exclude_if_contains: ["천식 발작"]`으로 경련 오매칭 제거
  7. `벌에 쏘이고 얼굴과 입술이 부었어요` → `PROTO-ANAPHYLAXIS` `["입술","부"]`/`["얼굴","부"]` 보강(손등 국소 붓기는 `call_119=False` 유지)
- **2차 최종 실행 결과:** **40 / 40 PASS (100.0%, 총 129.8s)** — 전 25종 프로토콜의 119 판정·임상 수치·금기 경고·공식 출처·멀티턴 연속성·비유 OOD/처방 거절 **전원 통과**.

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
