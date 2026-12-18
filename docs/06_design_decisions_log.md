# 06. 프로젝트 고민 및 설계 의사결정 근거 기록 (ADR)

작성일: 2026-12-15  
대상 기간: 2026-12-04 ~ 2026-12-15  
목적: 응급처치 챗봇의 초기 기획부터 데이터 수집·파싱·임베딩 벤치마크·검색 모듈화·파인튜닝 QA 감사·저작권(공공누리) 검토·최종 RAG+MCP+FastAPI+Streamlit 아키텍처 설계까지, **프로젝트 전반에서 고민했던 핵심 쟁점과 대안 비교, 최종 결정 근거**를 기록합니다.

---

## 1. 단계별 의사결정 타임라인

| 단계 | 시점 | 구분 | 핵심 고민 / 문제 | 최종 의사결정 및 산출물 |
|---|---|---|---|---|
| **Stage 0** | 12/04 | 초기 도메인 기획 | 팀 프로젝트 뼈대(`rag-ft-mcp-qa-project`)를 개인 응급처치 주제로 전환할 때의 범위·문서 크기 | 119 우선·금기 경고·단계별 UX·근거 거절 4대 원칙 수립; 외부 문서 **5–12종(50–200p)** 적정 규모 및 4대 응급 영역 확정 |
| **Stage 1** | 12/04 | 데이터 수집·파싱·임베딩 | KDCA 8/10 URL 404, Windows `cp949`·파일 락 오류, HTML 1,200자 절단, **임베딩 정확도 vs 속도 딜레마** | KDCA Type A/B 전용 파서 구축(940청크); 940청크 벤치마크 기반 **`Qwen3-Embedding-0.6B`** 채택; Colab/Drive/GitHub 역할 분리 |
| **Stage 2** | 12/04 | 검색기·인덱서 모듈화 | 검색 출력 메타데이터 `None`, 4~5위 오검색, 인덱싱·검색 간 임베딩 파라미터 불일치 위험 | `src/retrieval/index_store.py` & `retriever.py` 모듈 분리, `max_seq_length=1024`·L2 정규화 정합성 확보, 5청크 격리 스모크 테스트 |
| **Stage 3** | 12/04 | 1차 평가·FT 전략 | 1차 RAG 검색 평가(12문항 100%)의 한계 자각; 내부 문서 0건 상태에서 어떤 파인튜닝 전략을 쓸 것인가 | 3개 FT 전략 비교 후 의료 지식 암기형 배제 → **`RAG + Fine-Tuning 결합형`** 선택, 소규모 고품질 검토 전략 채택 |
| **Stage 4** | 12/04–07 | `EXT-01` QA 정제·감사 | 607후보 중 `EXT-01` 88.1% 편중 + 목차/위원명단 오염; 복합 청크 혼재; 의료진 vs 일반인 경계; 인접 청크 근거 혼입 | `EXT-01` 10장(p.509–521) 15청크 → 3개 복합청크 분리 → **7주제 18후보(`v1`–`v5`)** 정제 및 전수 원문 근거 감사(`0011`, `0014`, `0018` 교정) |
| **Stage 5** | 12/07 | 저작권·라이선스 검토 | `EXT-01`의 **공공누리 제4유형(변경금지·비상업)** 발견 — *"개인 연구용이면 학습해도 되지 않나?"* | 비상업 목적이라도 **변경금지·AI 학습 권한은 별도 허락 필요** 결론 → `training_eligible=False` 보류, 외부 배포 금지 및 권리 검토 기록 |
| **Stage 6** | 12/15 | RAG·MCP·서비스 통합 | 로컬 CPU 환경의 FT 실행 제약 + 저작권 리스크 하에서 실서비스 수준 안전성·응답성 확보 방안 | **파인튜닝 보류 → 정형 119 프로토콜 + LangGraph 7노드(트리아지·되묻기·OOD) + MCP 이중 모드 + FastAPI SSE + 멀티뷰 Streamlit** 완성 (`pytest` 51/51, E2E 19/20) |
| **Stage 7** | 12/15 | 검색 고도화·LLM 전환 | Dense 단독 검색 노이즈 혼입, 미보유 응급주제 오답 위험, 추론 지연 | **Dense + 한국어 BM25 + RRF 하이브리드** 구축, `gpt-6-luna` (`reasoning_effort="none"`) 전환, 미보유 4종 100% 거절 확인 (`pytest` 55/55) |
| **Stage 8** | 12/15 | 문서 확장·**임베딩 전환** | 일상 고빈도 응급 7종 공백, **로컬 CPU 재색인·콜드 스타트 병목 + Intel XPU 실패**, ChromaDB 1,000청크 초과 HNSW 로드 오류 | 공식 문서 **10→17종(1,050청크)**·프로토콜 20종 확장, **OpenAI `text-embedding-3-large` 전환(25.3초 재색인·2.3초 로드)**, `hnsw:sync_threshold=50000` 적용 (`pytest` 57/57, E2E 30/32) |
| **Stage 9** | 12/15 | **P0 속도·스트리밍 최적화** | OpenAI 임베딩 코사인 분포(`0.43~0.57`)로 인한 불필요한 2회 LLM 호출 + 답변 전체 완료까지 화면 대기 | 임베딩별 `FAST_GUARD_PASS_SCORE_OPENAI=0.40` 보정 + **LLM→LangGraph→FastAPI SSE→Streamlit 토큰 단위 실시간 스트리밍** (`pytest` 59/59, **E2E 32/32 100%**, 평균 **2.73초**, 웜 TTFT **0.85초**) |
| **Stage 10** | 12/15 | **실전 테스트 피드백·도메인 정합성** | 구어체 아나필락시스 누락, `코피가 멈추지`→`RF-04` 오탐, `눈에 이물질`→`EXT-02` 혼입, 채팅 입력창 미고정 | 구어체 트리거·저유사도 확장 Dense 보강, `exclude_if_contains` 경계 예외, **폐쇄형 의료 도메인 단일 상황 정합성 필터**, 최상위 하단 고정 UI 적용 (`pytest` **62/62**, 안외상·열사병·출혈 출처 순도 **100%**) |
| **Stage 11** | 12/15 | **폐쇄형 도메인 2차 확장 (17→25종)** | 폐쇄형 응급 도메인 내 남은 현장 고빈도 공백(두부외상·저혈당·치아외상·익수) + 전용 질환 근거 강화 | KDCA 공식 문서 **8종 추가(총 25종/1,176청크)**·프로토콜 25종·레드플래그 11종·홈 원클릭 카드 16개 확장; 진단·처방 영역(치통 진통제 등)은 경계 유지 (`pytest` **63/63**, 36문항 E2E **34/36 · 평균 3.06초**) |
| **Stage 12** | 12/15 | **멀티턴 대화 고도화 & 25종 검색 검증** | 되묻기 후속 답변·상태 악화 전환·후속 질문 시 이전 응급 맥락 단절, Golden QA 평가셋의 10종 한정 | `normalize_query_node` 단계 **멀티턴 3종 병합(`clarify_merge`·`escalation_merge`·`followup_merge`) + 주제 전환/OOD 격리**, Golden QA **27문항(25종 전수)** 확장 (`pytest` **65/65**, **Hit@5 1.000 · MRR 0.935**) |
| **Stage 13** | 12/15 | **서비스 UX 완성·0.02초 119 선표시** | 사이드바 개발자용 토글(백엔드·LLM검증·Top-K) 노출로 인한 오조작 위험, LLM 생성 전 119 경고 대기 | **FastAPI SSE 전용 고정·LLM 검증 및 Top-6→3 상시 고정**, `event: triage` SSE로 **17~26ms 내 119 레드플래그 즉시 선표시**, 간결 출력 프롬프트 및 출처 중복 묶기 적용 (`ADR-17`) |
| **Roadmap** | 보류(설계 기록) | **멀티모달 확장 방향 (사진·음성)** | 최종 목표(영상·음성 기반 응급 상태 파악 앱)와 실시간 영상·음성 API 비용 제약 간 균형 | **스냅샷 사진(시각 단서 추출) + Push-to-Talk 버튼 음성(STT/TTS)** 2단계 전략 수립; 구현은 **텍스트 응급 대화 완성도 극대화 이후**로 보류 (`ADR-15`) |

---

## 2. 핵심 의사결정 상세 기록 (ADR)

### ADR-01. 응급처치 도메인 4대 설계 원칙 및 외부 문서 적정 규모
- **고민:** 팀 프로젝트 뼈대(`rag-ft-mcp-qa-project`)를 개인 응급처치 챗봇으로 전환할 때 어떤 범위와 문서 크기가 적절한가?
- **대안 비교:**
  - *너무 큰 문서(100p+ 교과서 통째 적재):* 목차·행정·연혁·전문소생술 노이즈 유입, 파싱 비용 증가, 검색 오염.
  - *너무 작은 문서(카드뉴스 1~2문장):* 연령별(성인/소아/영아) 차이·금기 행동·119 이송 기준이 탈락해 RAG 근거와 자기검증이 약화.
- **결정:**
  1. 외부 공식 문서는 **5–12종(50–200p 내외)**으로 4대 핵심 영역(심정지·AED / 기도폐쇄 / 출혈·화상 / 골절·실신·경련·온열·한랭)을 포괄하도록 설계 (`EXT-01`–`EXT-10` 확보).
  2. 응급처치 특화 4대 원칙 확정: **공식 근거 기반(RAG) · 119 최우선(Triage) · 단계별 행동과 금기사항의 시각적 분리 · 추측/진단 거절**.

---

### ADR-02. KDCA 원천 수집 URL 복구 및 전용 HTML 파서(Type A/B) 구현
- **문제 발생:**
  - 초기 `download_external_sources.py` 실행 시 10건 중 8건(`EXT-02~08`, `EXT-10`)이 HTTP 404 실패.
  - Windows CMD에서 `∙`(`\u2219`) 출력 시 `UnicodeEncodeError: 'cp949'` 발생.
  - 일반 HTML 파서로는 국가건강정보포털 본문이 ~1,200자에서 절단되고 메뉴 노이즈가 혼입(`PARSED_WITH_WARNINGS`).
- **결정 및 해결:**
  - `data/source_catalog.csv`의 누락된 `/gnrlzHealthInfo/` 경로와 오타를 수정해 **10/10건 전체 확보**.
  - `src/ingestion/parse.py`에 KDCA 전용 파서 2종을 구현:
    - **Type A (`EXT-02~08, 10`):** `#sub-content .data-content #contentsDiv1..N`
    - **Type B (`EXT-09` 이달의 건강정보):** `#sub-content .board-contents` / `li.content`
  - 섹션 경계 보존 청킹(`src/ingestion/preprocess.py`)으로 **940개 청크(`chunks.jsonl`)** 구축 및 회귀 테스트(`tests/test_kdca_html_parser.py`, `tests/test_section_chunking.py`) 고정.

---

### ADR-03. 임베딩 모델 선정 — 정확도 vs 속도 딜레마 (`Qwen3-Embedding-0.6B` 채택)
- **고민:** *"환자를 살리려면 정확한 근거가 중요한데, 동시에 응급 환자라서 속도도 중요해. 어떤 임베딩 모델을 선택해야 할까?"*
- **정량 벤치마크 근거 (940청크 실측):**

| 평가지표 | `Qwen/Qwen3-Embedding-0.6B` | `Multilingual-E5-Large-Instruct` | 해석 |
|---|---:|---:|---|
| Doc Recall@1 | 95.0% | **100.0%** | 단일 문서 1순위 적중은 E5 소폭 우세 |
| Doc Recall@5 | 100.0% | 100.0% | Top-5 문서 적중은 동일 |
| Section MRR | 0.8125 | **0.8594** | E5가 상위 랭킹 소폭 우세 |
| **All Expected Sections Complete@5** | **81.25%** | 75.00% | **복합 처치 절차 누락 방지는 Qwen3 우세** |
| **Section Coverage@5** | **90.32%** | 83.87% | **필수 응급 단계·경고 회수율 Qwen3 우세** |
| **512토큰 초과 절단 청크 수** | **0건 (0%)** | 283건 (30.11%) | E5는 장문 응급 절차의 30%가 절단 위험 |
| 오프라인 전체 인덱싱 시간 | 335.7s | 47.1s | 사전 구축 1회 비용(실시간 질의 속도와 별개) |

- **결정:**
  1. 오프라인 인덱싱 시간(335.7s)은 **실시간 질의 응답 시간과 별개**이므로, 장문 절단 0건과 Section Coverage@5(90.32%)·Complete@5(81.25%)가 우수한 **`Qwen/Qwen3-Embedding-0.6B`**를 초기 채택.
  2. 실시간 응급 대응 속도 문제는 임베딩 정확도를 타협하는 대신 **규칙 기반 119 트리아지 선분류(0.01초)**와 **고신뢰 고속 통과 가드**로 분리 해결.
  - *(후속 변경: Stage 8에서 문서 17종 확장·로컬 CPU 콜드 스타트 병목·인텔 내장 GPU 가속 실패를 계기로 **OpenAI `text-embedding-3-large`**로 전환 — 상세 대안 비교 및 근거는 **ADR-11** 참조.)*

---

### ADR-04. Colab · Google Drive · GitHub 분리 및 검색·인덱싱 파라미터 정합성
- **문제 및 고민:**
  - Windows `tempfile.TemporaryDirectory`에서 ChromaDB `data_level0.bin` 삭제 시 `PermissionError: [WinError 32]` 발생 → 클라이언트 명시적 종료 로직으로 해결.
  - GPU 인덱싱을 Colab에서 수행할 때 코드·원본·산출물 관리 기준 필요.
  - 인덱싱(`EmbeddingModel`: `max_seq_length=1024`, `normalize_embeddings=True`)과 검색(`SentenceTransformer` 직접 호출) 간 파라미터 불일치 위험 포착.
- **결정:**
  - **역할 분리:** GitHub(코드·설정·테스트, 대용량/비밀키 `.gitignore` 차단) / Google Drive(영구 데이터·`manifest.json`+`dataset_sha256` 보관) / Colab `/content/`(SQLite·HNSW 임시 빌드 후 압축 백업).
  - **검색 계층 모듈화:** `src/retrieval/index_store.py`와 `src/retrieval/retriever.py`로 분리하고 양쪽 모두 `EmbeddingModel`을 공유하도록 통일. 5청크 격리 테스트(`chroma_index_test`)로 기존 940청크 개발 인덱스 무손상 확인.

---

### ADR-05. 파인튜닝 전략, `EXT-01` 18후보 원문 근거 감사, 공공누리 제4유형 저작권 검토
- **고민 1 — 파인튜닝 방향 비교:**
  - *의료 지식까지 FT:* 최신 가이드라인 개정 시 재학습 필요, 출처 추적 불가, 환각 위험 극대화 → **배제**.
  - *형식·안전 중심 FT:* 단순하지만 RAG 문맥 활용 학습 불가.
  - *`RAG + Fine-Tuning 결합형`:* RAG가 의학 지식을 공급하고 FT는 `[참고 자료]` 기반 응답 형식·119 우선·거절 정렬을 담당 → **채택**.
- **고민 2 — 데이터 오염 및 근거 추적성 감사:**
  - 1차 추출 607건 중 `EXT-01`이 535건(88.1%) 편중되고 목차·위원명단·의료진 전용 전문소생술이 섞여 있음을 확인 → `EXT-01` 10장 응급처치(PDF p.509~521) 15청크만 격리 추출(`ext01_ch10_selected.jsonl`).
  - 경계 혼재 청크 3건(`0834`, `0839`, `0842`)을 분리하고 일반인/훈련자/의료진(`audience_scope`)을 구분해 **7주제 18개 QA 후보(`v1`~`v5`)** 구축.
  - 전수 원문 감사(`audit_ext01_qa_evidence.py`)로 인접 청크 내용이 단일 청크 근거로 잘못 섞인 3건(`0011` 에피네프린 5~10분 재투여 문구 제거, `0014` 임신·생후 6개월 미만 영아 119 기준 보완, `0018` 실신 후 의식·호흡·CPR·회복자세 보완)을 교정 → `v5` 검증 **오류 0건 · 경고 0건**.
- **고민 3 — 공공누리 제4유형(KOGL Type 4) 저작권 감사:**
  - `EXT-01`(`2025년 한국 심폐소생술 가이드라인`)이 **공공누리 제4유형(출처표시 + 상업적 이용금지 + 변경금지)**임을 확인.
  - *"개인 연구용(비상업)이면 괜찮지 않나?"*라는 질문에 대해 **비상업 조건을 충족하더라도 '변경금지'와 AI 학습 권한은 별도 허락이 필요**하다고 판단.
  - **결정:** 기존 산출물(940청크·ChromaDB·18개 QA `v5`)은 개인 연구용으로만 보존하되, `training_eligible=False`·`usage_rights_review=pending_permission`으로 명시하고 **무단 파인튜닝 학습 및 외부 배포를 보류**.

---

### ADR-06. 파인튜닝 보류 및 비정형 RAG + 정형 119 프로토콜 이원화 설계
- **배경 및 고민:**
  1. ADR-05의 공공누리 제4유형 AI 학습 권한 제약과 로컬 CPU 환경의 파인튜닝 학습·서빙 한계.
  2. 파인튜닝 없이도 응급처치 챗봇의 핵심 요구사항(**119 최우선 · 정확한 수치 · 금기사항 누락 방지 · 모호 조건 되묻기 · OOD 차단**)을 어떻게 보장할 것인가?
- **설계 결정 (`data/raw/internal/`, `src/services/protocol_lookup.py`, `src/rag/graph.py`):**
  1. **비정형 RAG + 정형 프로토콜 이원화:** 상세 설명은 ChromaDB(940청크) 의미 검색으로 조회하되, 생명과 직결되는 **119 레드플래그 7종 · 핵심 프로토콜 13종(성인 가슴압박 5cm·분당 100~120회, 영아 복부 밀어내기 금지 등) · 금기사항**은 검증된 정형 JSON(`emergency_protocols.json`)에서 직접 조회·주입해 수치 환각을 원천 차단.
  2. **진입 선분류(Triage) 및 모호 조건 즉시 되묻기 (`route_entry_intent` → `ask_clarify` / `refuse`):**
     - 도메인 외 질문(맛집·날씨·분리배출 등)과 연령·의식 정보가 빠진 모호 보고(`"목에 뭐가 걸렸어요"`, `"사람이 쓰러졌어요"`)는 무거운 임베딩·LLM 호출 전 규칙 기반으로 **~0.01초 내 즉시 분기**.
     - 단, 세션의 환자 컨텍스트(`age_group` 등)가 이미 등록되어 있거나 일반적인 방법 질문(`"성인 심폐소생술 방법 알려줘"`)일 때는 불필요한 되묻기를 건너뛰어 UX 마찰을 최소화.
  3. **고신뢰 고속 통과 가드 (`FAST_GUARD_PASS_SCORE = 0.60`):**
     - 최상위 검색 유사도가 `0.60` 이상이면 추가 LLM 근거 판정을 생략해 지연 시간과 API 비용을 절감하고, 중간 구간(`0.25 ~ 0.60`)만 선택적 LLM 검증을 수행.

---

### ADR-07. MCP 이중 실행 모드(인프로세스 우선 / `stdio` 전환) 및 스트림 안정성 확보
- **고민:**
  - MCP `stdio` 전송은 표준 프로토콜 준수에 유리하지만, 매 질의마다 별도 Python 서브프로세스를 띄우면 `Qwen3-Embedding-0.6B` 모델이 CPU에서 매번 재로딩되어 응답 시간이 20~40초 이상 급증하는 병목이 발생.
  - 또한 실제 Conda 환경 테스트 중 두 가지 런타임 장애를 발견:
    1. 설치된 `mcp 2.x`에서 기존 `FastMCP`가 `MCPServer`로 변경되어 `ModuleNotFoundError` 발생.
    2. `src/utils/logger.py`의 `StreamHandler(sys.stdout)`와 `src/embedding/embedding_model.py`의 `print()` 출력이 MCP `stdio` JSON-RPC 프레임(`stdout`)을 오염시킴.
- **설계 결정 (`src/mcp_server/`, `src/rag/mcp_client.py`):**
  1. **이중 실행 모드:** Tool 4종(`search_documents`, `get_document_metadata`, `check_red_flags`, `get_emergency_protocol`)과 Resource 4종을 표준 MCP 서버로 노출하되, 기본 서비스 경로는 **프로세스 내 싱글톤 캐시(`get_cached_retriever`) 기반 인프로세스 호출**로 1~2초대 검색을 보장하고, 필요 시 `stdio` 독립 프로세스 호출로 전환 및 실패 시 로컬 자동 폴백 지원.
  2. **호환성·스트림 격리:** `MCPServer`(`mcp 2.x`) / `FastMCP`(`mcp 1.x`) 자동 분기 import 적용, `sys.executable` + `PYTHONPATH` 명시 전달, 모든 로그 및 모델 로딩 출력을 `stderr`로 리다이렉션(`contextlib.redirect_stdout(sys.stderr)` 포함)해 MCP `stdio` 스트림 안정성 확보.

---

### ADR-08. 응급 사용자 UX(SSE · 원클릭 카드) 및 실측 E2E 기반 피드백 루프
- **고민:**
  - 일반 RAG + LLM 생성(4~7초) 동안 사용자가 화면이 멈춘 것으로 오인하면 실제 위급 상황에서 치명적인 UX 저하가 발생.
  - 단위 테스트(Mock)만으로는 실제 `ChromaDB` + `gpt-4o-mini` 결합 시 나타나는 구어체 누락·교차 문서 검색 문제를 잡기 어려움.
- **설계 결정 (`src/api/`, `app/ui_app.py`, `scripts/run_e2e_eval.py`):**
  1. **체감 지연 최소화 UX:** FastAPI `POST /api/v1/chat/stream` SSE 엔드포인트와 Streamlit `st.status`로 LangGraph 단계(`triage` → `retrieve` → `grade` → `generate`)를 실시간 표시하고, 홈 화면에 LLM 대기 없는 **0.01초 원클릭 정형 응급 프로토콜 카드**와 119 레드플래그 체크리스트를 전면 배치.
  2. **실측 20문항 E2E 평가 기반 개선 (1차 17/20 → 2차 19/20, 95.0%):**
     - **구어체 키워드 누락 수정 (`EVAL-16`):** `"목에 뭐가 걸렸어요"`처럼 조사/수식어가 끼어든 표현이 `"목에 걸"` 키워드에 매칭되지 않던 문제를 `emergency_protocols.json` 키워드 보강으로 해결해 `call_119=True` 복구.
     - **교차 공식 출처 반영 (`EVAL-09`):** 의식 소실·무호흡 질의에서 `EXT-05(실신)`의 심폐소생술 전환 문단이 검색되는 특성을 확인해 복수 유효 공식 출처(`EXT-01`, `EXT-05`)를 허용하도록 평가 기준 현실화.
     - **과적합 회피 (`EVAL-10`):** 뇌졸중 의심 질의에서 `call_119=True`·`EXT-01` 출처·얼굴/팔/말하기 확인 절차는 모두 정확히 안내되었으나 영문 약어 `"FAST"`만 한국어로 풀어 출력된 1건은 프롬프트를 인위적으로 과적합하지 않고 정직하게 평가 결과로 기록.

---

### ADR-09. 하이브리드 검색(Dense + 한국어 BM25 + RRF) 고도화 및 `gpt-6-luna` (`reasoning_effort="none"`) 전환
- **고민:**
  1. Dense 단독 검색 시 화상 4~5위(`EXT-07`/`EXT-08`), 열사병 2위(`EXT-07`)처럼 타 주제 청크가 Top-5에 섞이고, `EXT-01`의 목차·위원회·참고문헌·전문소생술 청크가 검색 슬롯을 점유할 위험.
  2. 보유 문서(`EXT-01~10`)에 없는 응급/의료 질문(`독사 물림`, `해파리 쏘임`, `치통 진통제`, `노로바이러스 배탈 약`)의 코사인 유사도가 `0.39~0.55` 대역에 걸쳐 있어 단순 임계값(`0.25`)만으로는 오답 위험.
  3. 로컬 CPU에서 `Qwen3-Embedding-0.6B`가 매 실행마다 HuggingFace Hub에 온라인 확인 요청을 보내 콜드 스타트가 25초 이상 지연.
- **설계 결정 (`src/retrieval/hybrid.py`, `retriever.py`, `embedding_model.py`, `llm.py`):**
  1. **`gpt-6-luna` + `reasoning_effort="none"` 전환:** 불필요한 추론 지연을 끄고 근거 문서에 충실한 빠르고 결정적인 응답 생성.
  2. **하이브리드 검색 파이프라인:** `Qwen3-Embedding-0.6B`(Dense) + 한국어 조사 제거·약어·2음절 바이그램 기반 `BM25Okapi` + 구어체→공식 용어 확장 질의 + 가중 `RRF(k=30)` + 상황 메타데이터 정렬 + 노이즈(목차·위원·참고문헌) 제거 + 일반인 질의 시 전문소생술 하향 조정.
  3. **로컬 캐시 우선 로딩 & 질의 임베딩 LRU 캐시(256건):** `local_files_only=True` 우선 로드로 콜드 스타트 **약 25초 → 약 1–3초** 단축.
  4. **중신뢰 구간 엄격 LLM 근거 검증 & 쿼리 드리프트 차단:** 고신뢰(`>=0.60` + 프로토콜/어휘 일치)는 즉시 통과하고, `0.39~0.59` 중간 구간은 `gpt-6-luna` 근거 검증기로 미보유 응급주제를 차단. 아울러 `QUERY_REWRITE_PROMPT`에서 15개 주제 나열을 제거해 미보유 질문(`치통 진통제`) 재작성 시 타 응급 주제로 표류(drift)하는 현상을 해소.
- **검증 결과:**
  - Golden QA Top-5 순도 향상: 화상(`EXT-03` **5/5**), 열사병(`EXT-09` **4/5**), 기도폐쇄(`EXT-02` **4/5**), 발작은 배경문서(`EXT-06`) 대신 1차 현장 처치 근거(`EXT-01` 10장) 최상단 승격.
  - 미보유 응급·처방 질의 **4/4**(독사 물림·해파리 쏘임·치통 진통제·노로바이러스 배탈 약) 전부 환각 없이 안전 거절(`INSUFFICIENT_EVIDENCE`) 확인.
  - `pytest` **55/55 통과 (100%)**.

---

### ADR-10. 공식 외부 문서 10종→17종 확장(전략 A) 및 Windows ChromaDB 1.5 HNSW 로드 오류 해결
- **고민:**
  1. 초기 10종(`EXT-01`~`EXT-10`, 940청크)은 심정지·기도폐쇄·화상·골절 등 중증 응급 위주여서, 일상 고빈도 응급상황(발목 염좌·코피·독사/벌/동물 교상·세제/독극물 섭취·안외상·소아 발열/열성경련·어깨 탈구) 질문이 들어오면 근거 부족으로 거절될 수밖에 없었음.
  2. 청크 수가 `940 → 1,050`개로 증가하자 **ChromaDB 1.5**에서 새 프로세스가 컬렉션을 읽을 때마다 `Error loading hnsw index` 치명 오류가 발생.
- **원인 분석 및 설계 결정 (`data/source_catalog.csv`, `src/vectorstore/chroma_store.py`):**
  1. **질병관리청 국가건강정보포털 공식 자료 7종 추가 (`EXT-11`~`EXT-17`):**
     - `EXT-11`(염좌 16청크), `EXT-12`(코피 20청크), `EXT-13`(동물·곤충 응급상황 12청크), `EXT-14`(독극물 섭취 15청크), `EXT-15`(안외상 8청크), `EXT-16`(소아 발열·열성경련 30청크), `EXT-17`(어깨 탈구·스포츠 손상 9청크) 수집·파싱·청킹 → **총 17종 공식 문서 / 1,050청크**, 정형 프로토콜 **13종 → 20종**, 119 레드플래그 **7종 → 9종**, 홈 원클릭 카드 **8개 → 12개** 확장.
     - `scripts/download_external_sources.py`에 `certifi` 기반 SSL 컨텍스트 및 `--skip-existing` 옵션을 추가해 재수집 안정성 확보.
  2. **Windows 비-ASCII(한글) 경로 ChromaDB 1.5 HNSW 로드 오류 해결:**
     - 원인: ChromaDB 1.5의 기본 `hnsw:sync_threshold = 1000`을 초과(1,050청크)하는 순간 HNSW 바이너리가 디스크(`C:\Users\...\응급처치_챗봇\...`)로 플러시되는데, Windows에서 C++ `hnswlib`가 비-ASCII 경로를 열지 못해 로드 실패(Windows 8.3 단축 경로 역시 `응급처~1` 한글 포함).
     - 해결: `ChromaVectorStore`의 컬렉션 메타데이터에 `"hnsw:sync_threshold": 50000`을 명시하고 기존 레거시 컬렉션과의 메타데이터 호환성 검사 예외 처리(`required_keys`)를 추가해 한글 경로 환경에서도 수만 청크까지 무오류로 재오픈·검색 가능하도록 근본 해결.

---

### ADR-11. 임베딩 모델 전환 — 로컬 `Qwen/Qwen3-Embedding-0.6B` → OpenAI `text-embedding-3-large`
- **배경 및 고민:**
  1. Stage 1(`ADR-03`)에서는 오프라인 1회 인덱싱과 로컬 무료 실행을 이유로 `Qwen/Qwen3-Embedding-0.6B`를 채택했으나, Stage 8에서 외부 문서를 17종(1,050청크)으로 확장하며 실운영 병목이 본격화됨:
     - **로컬 CPU 재색인 병목:** 1,050청크 전체 재색인 시 약 13~15분 소요되어 문서 추가·실험 반복 속도가 극도로 저하.
     - **무거운 서버 콜드 스타트 및 MCP `stdio` 지연:** 로컬 PyTorch + `Qwen3-Embedding-0.6B` 가중치(약 1.2GB)를 CPU 메모리에 적재하는 데만 약 15–34초가 걸려, 서버 기동 직후 첫 질의와 `stdio` 서브프로세스 실행 시 체감 지연이 컸음.
     - **하드웨어 가속(Intel Iris Xe XPU) 시도 실패:** 로컬 GPU 가속을 위해 `intel_xpu_env`로 실행했으나 `RuntimeError: level_zero backend failed with error: 45`로 내장 GPU 연산 불가 확인.
  2. **핵심 고민:** *"기존 `Qwen3` 벡터DB에 신규 110청크만 증분 추가할 것인가, 아니면 이미 OpenAI API(`gpt-6-luna`)를 사용 중인 만큼 임베딩도 `text-embedding-3-large`로 전면 전환할 것인가?"*
- **대안 비교:**

| 비교 항목 | 대안 1: 로컬 CPU `Qwen3-0.6B` 유지(증분) | 대안 2: Intel 내장 GPU(XPU) 가속 | **대안 3: OpenAI `text-embedding-3-large` (채택)** |
|---|---|---|---|
| **1,050청크 전체 재색인** | 약 13–15분 (신규 110청크 증분도 약 2분) | 불가 (`level_zero error 45`) | **25.3초** (배치 64, 17회 API 호출) |
| **Retriever 초기 로드(콜드 스타트)** | 약 15–34초 (PyTorch·모델 적재) | 불가 | **2.28초** (Chroma + BM25만 로드) |
| **단건 질의 임베딩 속도** | 약 0.8–1.5초 (CPU) | 불가 | **약 0.15초** (+ 256건 LRU 캐시 0ms) |
| **임베딩 차원 / 최대 토큰** | 1024차원 / `max_seq_length=1024` | 동일 | **3072차원 / 8,191토큰 (절단 0건)** |
| **한국어·의료 다국어 의미 품질** | 우수 (로컬 0.6B) | 동일 | **최상위 (3072차원 대형 상용 모델)** |
| **API 비용 / 네트워크 의존성** | 무료 / 오프라인 가능 | 무료 | 1,050청크 1회 구축 **수 센트 미만**, LLM이 이미 OpenAI API 의존 |
| **로컬 폴백 호환성** | 기본 지원 | 불가 | `.env` 설정 변경만으로 `SentenceTransformer` 즉시 복귀 가능 |

- **설계 결정 (`src/embedding/embedding_model.py`, `config/settings.py`, `src/retrieval/retriever.py`, `.env.example`):**
  1. **OpenAI `text-embedding-3-large` 기본 채택:** 모델명이 `text-embedding-*` 또는 `openai/*`이면 자동으로 OpenAI Embeddings API(`device="api"`, 배치 처리·L2 정규화·256건 LRU 질의 캐시)를 사용하도록 `EmbeddingModel` 어댑터를 확장하고, 기존 `SentenceTransformer` 경로도 그대로 보존해 오프라인·로컬 환경 하위 호환성을 유지.
  2. **벡터 저장소 격리:** 임베딩 모델·차원(1024 → 3072)이 달라지므로 기존 `chroma_qwen_dev`를 덮어쓰지 않고 전용 컬렉션 `data/vectorstore/chroma_openai_large_dev` (`first_aid_text_embedding_3_large_dev`)를 신규 구축.
  3. **유사도 분포 특성 검증:** `text-embedding-3-large`는 코사인 유사도 분포가 `Qwen3`보다 다소 좁아(`0.37~0.62` 대역) 유효 매칭 다수가 중신뢰 구간(`0.25~0.60`)에 위치하나, `gpt-6-luna` (`reasoning_effort="none"`) 근거 검증기와 결합되면서 오히려 미보유 응급주제 3종(`해파리·치통·노로바이러스`)을 **평균 1.34초 만에 100% 안전 거절**하는 긍정적 시너지를 확인.
- **검증 결과 (ADR-10 · ADR-11 통합):**
  - `pytest` **57/57 통과 (100%)** (`hnsw:sync_threshold`·OpenAI 임베딩 감지/정규화 단위 테스트 포함).
  - Golden QA 검색 평가: **Hit@5 1.000 · Recall@5 1.000 · MRR 0.896** (CPR·화상·골절 Top-5 순도 5/5).
  - 확장 **32문항 통합 실측 E2E 평가** (`gpt-6-luna`, `reasoning_effort="none"`, `text-embedding-3-large`): **30/32 통과 (93.75%)**, 평균 응답 시간 **3.65초** (일반 11/11 · 되묻기 3/3 · OOD 2/2 · 미보유 거절 3/3 모두 100%, 미통과 2건(`EVAL-10`, `EVAL-29`)도 임상 안전 내용·119 판정·출처 모두 정상이며 동의어 표기 차이만 존재).
  - 라이브 FastAPI 웜 호출 응답 속도: CPR/레드플래그 RAG **3.31 ~ 3.85초**, MCP `stdio` 점검 **PASS (17종/1,050청크)**.

---

### ADR-12. P0 레이턴시 최적화 — OpenAI 임베딩 고속 통과 임계값 보정 및 토큰 단위 실시간 스트리밍
- **고민:**
  1. `ADR-11`에서 `text-embedding-3-large`로 전환한 뒤 E2E 로그를 분석한 결과, 유효 매칭 청크의 코사인 유사도가 `0.43~0.57` 대역에 분포해 기존 `Qwen3` 기준 임계값(`FAST_GUARD_PASS_SCORE = 0.60`)을 넘지 못했고, **정상 응급 질문조차 매번 LLM 근거 검증 + LLM 답변 생성 2회 연속 호출**로 1.5~2초와 API 비용이 추가 소모됨.
  2. `/api/v1/chat/stream` SSE가 LangGraph 단계 진행(`status`)만 전송하고 LLM 응답 텍스트는 완료 후 한 번에 표시되어, 응급 사용자의 첫 글자 체감 대기 시간(TTFT)이 전체 생성 시간(3~5초)과 동일했음.
- **설계 결정 (`src/rag/graph.py`, `src/rag/llm.py`, `src/api/routes.py`, `app/backend_adapter.py`, `app/ui_app.py`):**
  1. **임베딩 계열별 안전 보정 (`FAST_GUARD_PASS_SCORE_OPENAI = 0.40`):**
     - `text-embedding-*` / `openai/*` 계열에서는 **정형 프로토콜 매칭(`matched_protocols`) + 어휘 일치(`lexical_overlap >= 0.15`) + 코사인 유사도 `>= 0.40`** 3가지 조건이 동시에 충족될 때만 `fast_pass`로 LLM 근거 검증을 생략.
     - 미보유 응급주제(`해파리·치통·노로바이러스` 등)는 `matched_protocols == []`이므로 보정 임계값을 적용받지 않고 기존대로 `llm_guard` 엄격 검증 → 안전 거절 경로를 유지.
  2. **End-to-End 토큰 스트리밍:**
     - `OpenAIChatClient.stream_complete()`(`ChatOpenAI.stream` / `openai` SDK `stream=True` 양쪽 지원) → LangGraph `TokenCallback` → FastAPI SSE `event: token` (`{"delta": "..."}`, `X-Accel-Buffering: no`) → Streamlit 실시간 마크다운 출력 후 완료 시 구조화 카드(`_render_response_card`)로 전환.
- **검증 결과:**
  - `pytest` **59/59 통과 (100%)** (OpenAI `fast_pass`/미보유 `llm_guard` 분기 및 SSE `token` 이벤트 테스트 추가).
  - 확장 **32문항 통합 실측 E2E 평가:** **32 / 32 통과 (100.0%)**, 전체 평균 응답 시간 **3.65초 → 2.73초 (-25.2%)**, 금기사항 카테고리 **4.16초 → 2.65초 (-36.4%)**, 미보유 거절 3/3 **100% 유지**.
  - 라이브 FastAPI SSE 실측 TTFT: 웜 CPR **0.85초** (완료 2.52초) · 코피 **0.92초** (완료 2.75초) · 독사 물림 **1.30초** (완료 2.93초) · 해파리 미보유 거절 **1.45초** (`llm_guard`).

---

### ADR-13. 실전 QA 피드백 반영 및 폐쇄형 의료 도메인에서의 “도메인 특화 vs 과적합” 설계 기준
- **실전 UI 테스트에서 포착된 4가지 이슈:**
  1. **구어체 아나필락시스 오거절:** `"땅콩을 먹고 온몸에 두드러기가 나면서 숨이 차고 목이 붓는 것 같아요."`에서 `"목이 붓"`·`"온몸에 두드러기"`가 `RF-06` 트리거에 없어 119 탐지가 누락되고 원질의 Dense 유사도(`0.31`) 저하로 `refuse` 발생.
  2. **한국어 부분 문자열 경계 오탐:** `"코피가 멈추지 않는데..."`의 `코[피가 멈추지]`가 외상 열상 레드플래그 `RF-04` (`"피가 멈추지"`)를 오탐해 엉뚱한 상처 거즈 압박 배지가 표시됨.
  3. **공통 의학어 교차 문서 혼입:** `"작업하다가 눈에 날카로운 이물질이 박혔는데..."`에서 `"이물질"` 어휘 겹침으로 안외상(`EXT-15`) 출처 3위에 영아 기도폐쇄(`EXT-02`) 청크가 섞여 노출됨.
  4. **Streamlit 입력창 레이아웃:** `st.chat_input()`이 `st.tabs()` 내부에 위치해 화면 최하단에 고정되지 않고 새 메시지 위에 떠 있는 불편.
- **핵심 고민 — “폐쇄형 의료 도메인에서 이런 보정은 과적합일까?”**
  - 일반 범용 챗봇과 달리 응급처치 RAG는 **17종 공식 가이드라인 안에서 생명을 다루는 폐쇄형 고위험(Safety-Critical) 도메인**이므로, 결정론적 규칙·메타데이터 라우팅으로 오답과 타 주제 혼입을 차단하는 것은 나쁜 과적합이 아니라 **의도된 도메인 특화 정밀 제어(Domain Precision Engineering)**로 판단.
  - 단, **피해야 할 진짜 과적합**과의 경계선을 명확히 구분:
    - *배제:* 특정 평가 문항 문자열 맞추기용 프롬프트 치팅, 복합 응급상황(예: 안외상 + 무호흡 심정지)까지 차단하는 문서 간 하드 블랙리스트.
    - *채택:* 17종 전 문서에 공통 적용되는 일반화된 구조적 가드레일(경계 예외 규칙 + 단일 상황 정합성 필터).
- **설계 결정 (`emergency_protocols.json`, `protocol_lookup.py`, `hybrid.py`, `retriever.py`, `ui_app.py`):**
  1. **구어체 트리거 & 조건부 확장 Dense 보강:** 아나필락시스(`목이 붓`, `온몸에 두드러기`)·심근경색(`가슴을 쥐어짜`)·염좌(`삐어`)·탈구(`어깨가 빠`)·독극물(`세제를 마셨`) 트리거를 보강하고, 원질의 Dense 최상위 유사도가 `< 0.42`일 때만 공식 용어 확장 질의의 Dense 검색을 자동 보강(`retriever.py`).
  2. **`exclude_if_contains` 경계 예외 도입 (`protocol_lookup.py`):** `RF-04`/`PROTO-BLEEDING`에 `["코피", "비출혈"]`, `PROTO-CHOKING`에 `["눈에", "안구", "안외상", "각막"]` 예외를 지원해 부분 문자열 충돌을 원천 차단.
  3. **단일 상황 정합성 필터 (`hybrid.py` `fuse_hybrid_results`):** 트리아지가 **명확한 단일 상황(`len(preferred_sits) == 1`)**을 판정하고 해당 공식 문서 청크가 유효 유사도(`>= 0.25`)로 2개 이상 확보된 경우 무관한 타 문서 청크를 제외. 반대로 **복합 응급상황(`>= 2개`)**에서는 모든 관련 문서를 그대로 유지해 다중 응급 누락을 방지.
  4. **최상위 하단 고정 채팅 UI (`ui_app.py`):** `st.tabs`를 최상위 내비게이션(`st.segmented_control` / `st.radio`)으로 교체하고 `st.chat_input()`을 최상위 컨텍스트로 이동해 입력창을 브라우저 하단에 영구 고정.
- **검증 결과:**
  - `pytest` **62 / 62 통과 (100%)** (구어체 아나필락시스·코피 경계 예외·단일/복합 상황 필터 회귀 테스트 3건 추가).
  - 안외상 질의 Top-5 출처 순도: `EXT-15` **5/5 (100%, `EXT-02` 완전 제거)**; Golden QA 출혈(`EXT-07` **100%**)·열사병(`EXT-09` **100%**)·CPR(`EXT-01` **5/5**) 순도 동반 향상.

---

### ADR-14. 폐쇄형 응급 도메인 2차 확장 — 17종→25종(1,176청크) “현장 응급처치 완성판” 구축
- **고민:** *"폐쇄형 도메인(보유 문서 외 거절)을 채택했다면 도메인 내 자료를 최대한 많이 넣어야 하지 않을까?"*
  - 일반 내과 질환·약물 처방(감기·치통 진통제·노로바이러스 약)까지 무분별하게 넣으면 유사 어휘 충돌로 정밀도가 떨어지고 “현장 응급처치 vs 의료 진단·처방” 경계가 무너짐.
  - 반면 순수 **현장 응급처치(First Aid)** 영역 안에 남아 있던 고빈도 공백(뇌진탕/두부외상·저혈당·치아 완전 탈구·익수)과 기존 `EXT-01`에만 요약돼 있던 핵심 급성 질환(아나필락시스·뇌졸중·급성 심근경색·천식)의 전용 공식 문서를 보강하면 커버리지와 근거 깊이를 동시에 완성할 수 있음.
- **설계 결정 (`data/source_catalog.csv`, `emergency_protocols.json`, `hybrid.py`, `ui_app.py`):**
  1. **질병관리청 국가건강정보포털 공식 문서 8종 추가 (`EXT-18`~`EXT-25`, 총 25종 / 1,176청크):**
     - 신규 4개 현장 응급 영역: `EXT-18`(외상성 뇌손상 11청크), `EXT-19`(당뇨병 급성 합병증 저혈당 10청크), `EXT-20`(치아외상 12청크), `EXT-21`(물에 빠짐/익수 13청크).
     - 핵심 급성 질환 전용 근거 보강 4종: `EXT-22`(아나필락시스 15청크), `EXT-23`(뇌졸중 20청크), `EXT-24`(급성 심근경색증 19청크), `EXT-25`(천식 26청크).
  2. **정형 프로토콜·레드플래그·UI 동기화:** 정형 프로토콜 **20종 → 25종**, 119 레드플래그 **9종 → 11종**(`RF-10` 두부외상 위험 징후, `RF-11` 익수·저혈당 쇼크), 홈 원클릭 카드 **12개 → 16개** 확장.
  3. **도메인 경계 보호:** `PROTO-DENTAL-TRAUMA`(`EXT-20`)에 `exclude_if_contains: ["진통제", "충치", "치통"]`을 설정해, 치아 탈구 응급처치는 정확히 안내하면서도 **치통 진통제 약 처방 질문(`EVAL-24`)은 계속 안전 거절**하도록 경계를 유지.
- **검증 결과:**
  - `text-embedding-3-large` 기반 **1,176청크** 전체 재색인 **24.3초** 완료.
  - `pytest` **63 / 63 PASS (100%)**, Golden QA **Hit@5 1.000 · MRR 0.896** (25종 확장 후 검색 품질 무저하).
  - 확장 **36문항 통합 실측 E2E 평가:** **34 / 36 통과 (94.44%)**, 평균 **3.06초** — 신규 8종 문서 전수 통과, `치통 진통제`·`해파리`·`노로바이러스` 미보유 거절 **3/3 (100%, 평균 1.42초)** 유지.

---

### ADR-15. 최종 목표(영상·음성 응급처치 앱) 및 비용 효율적 멀티모달 전환 전략 (구현 보류 · 텍스트 코어 우선)
- **최종 제품 비전:**
  - 궁극적으로는 **영상과 음성으로 환자의 상태를 파악해 현장 응급처치를 안내하는 앱**을 목표로 함.
- **현실적 제약 및 대안 고민:**
  1. **연속 영상 스트림의 고비용 문제:** 실시간 영상 분석은 토큰·네트워크 비용이 과도하므로, 1차 멀티모달 단계에서는 **스냅샷 사진 촬영·업로드(Vision)**로 대체(상처·화상 물집·이물질·부종·독극물/약병 라벨 OCR 등).
  2. **실시간 양방향 음성(Realtime API)의 고비용 문제:** 상시 연결 음성 스트리밍 대신 **버튼을 눌러 말하는 Push-to-Talk 방식(STT)**으로 텍스트를 추출해 기존 코어 파이프라인에 투입하고, 필요 시 핵심 1~3단계만 짧게 읽어주는 **음성 안내(TTS)**로 확장.
  3. **의료 멀티모달 안전 가드레일 설계 기준:**
     - 사진 분석은 *"2도 화상/골절입니다"* 같은 **진단(Diagnosis) 금지** → 관찰 가능한 **시각 단서(Visual Triage JSON)**만 추출해 검증된 **25종 공식 RAG + 정형 119 프로토콜**로 연결.
     - 사진이 흐리거나 가려진 경우 추측하지 않고 즉시 재촬영 요청 또는 의식·호흡 확인 되묻기로 안전 분기.
     - 민감 환자 사진·음성은 디스크에 영구 저장하지 않고 **인메모리 처리 후 즉시 폐기**하는 프라이버시 원칙 적용.
- **우선순위 결정 (현 단계 구현 보류):**
  - 멀티모달(사진·음성) 입력층을 아무리 잘 붙여도, 최종 안내를 책임지는 **텍스트 기반 응급처치 코어(트리아지·멀티턴 맥락 유지·검색 정밀도·119 안전 판정·거절 일관성)**가 완벽하지 않으면 위험이 그대로 증폭됨.
  - 따라서 멀티모달 구현은 **추후 확장 과제(Phase 1~3)**로 문서에 명확히 남겨두고, **현재는 텍스트 대화의 완성도를 최대한 끌어올리는 데 집중**하기로 결정.
  - 이미 백엔드를 **FastAPI REST/SSE**로 분리해 두었으므로, 텍스트 코어 완성 후 `/api/v1/voice/transcribe`, `/api/v1/vision/analyze`, `/api/v1/voice/speak` 엔드포인트와 모바일 UI만 무리 없이 덧붙일 수 있는 확장 구조를 확보한 상태.

---

### ADR-16. 멀티턴 응급 대화 맥락 엔진(`clarify_merge` · `escalation_merge` · `followup_merge`) 및 25종 전수 Golden QA 확장
- **고민:**
  1. 기존에는 `normalize_query_node`가 `chat_history`를 보지 않고 현재 턴만 단독 트리아지해서, 되묻기(`"목에 뭐가 걸렸어요"`) 직후 사용자가 `"1살 미만 아기이고 기침을 못 하고 숨을 못 쉬어요"`라고 답해도 `choking` 상황과 `EXT-02` 프로토콜이 연결되지 않는 단절이 있었음.
  2. 진행 중인 응급 상담 중 `"방금 의식을 잃고 숨을 안 쉬어요"`처럼 상태가 급격히 악화되거나, `"그 다음엔 주의할 점이 뭐예요?"` 같은 후속 질문이 들어올 때도 직전 주제와 연결이 끊어졌음. 반대로 무분별하게 무조건 직전 턴을 합치면 새 주제 전환(`코피`)이나 미보유 질문(`해파리`)이 이전 주제에 오염될 위험이 있음.
  3. Golden QA 검색 단독 평가셋(`data/golden_qa.csv`)이 초기 10종(12문항)에 머물러 신규 15종 문서(`EXT-11`~`EXT-25`)의 검색 회귀를 자동 측정하지 못함.
- **설계 결정 (`src/rag/graph.py`, `src/services/session_store.py`, `app/ui_app.py`, `data/golden_qa.csv`):**
  1. **턴 메타데이터 보존:** `SessionStore.get_chat_history()`와 `app/ui_app.py`가 직전 assistant 턴의 `route_taken`(`clarify`/`rag`/`ood_block`)을 이력에 함께 전달.
  2. **3가지 안전한 멀티턴 병합 + 격리 규칙 (`_resolve_multiturn_query`):**
     - `clarify_merge`: 직전 턴이 `clarify`이면 원질문 + 후속 답변을 자동 합성해 트리아지·검색에 투입하고 무한 재되묻기를 방지.
     - `escalation_merge`: 진행 중 응급 대화에서 의식 소실·무호흡·청색증 등 악화 신호가 감지되면 즉시 `critical_119`·`call_119=True`로 승격하고 `PROTO-CPR`(`EXT-01`)을 자동 결합.
     - `followup_merge`: 현재 질문에 독립된 응급 주제가 없고 명시적 후속 단서(`"그 다음"`, `"주의할"`, `"금기"`, `"병원은 언제"` 등)가 있을 때만 직전 응급 주제를 이어받음.
     - **오염 차단(`standalone`):** OOD 질문, 새로운 독립 응급 주제, 후속 단서가 없는 미보유 의료 질문(`해파리`)은 이전 주제와 절대 합치지 않음.
  3. **Golden QA 27문항(25종 전수) 확장:** `EXT-01`~`EXT-25` 모든 공식 문서를 최소 1문항 이상 커버하도록 `data/golden_qa.csv`를 12문항 → **27문항**으로 확장.
- **검증 결과:**
  - `pytest` **65 / 65 PASS (100%)** (멀티턴 4종 분기 단위 테스트 + FastAPI 멀티턴 세션 통합 테스트 추가).
  - 확장 **27문항(25종 전수) Golden QA 검색 평가:** **Hit@5 1.000 · Recall@5 1.000 · Hit@3 0.963 · MRR 0.935** (`EXT-11`~`22`·`24` Top-5 순도 **5/5**).

---

### ADR-17. 실서비스 UX 단순화(FastAPI 고정·안전설정 잠금) 및 `triage` SSE 0.02초 119 선표시
- **고민:**
  1. 개발·테스트용으로 노출해 두었던 사이드바 토글(백엔드 방식 선택, LLM 근거 검증 ON/OFF, 검색 문서 수 Top-K 슬라이더)이 일반 응급 사용자에게는 혼란과 오조작 위험(안전 가드 해제, Top-1 축소로 금기 누락)을 유발.
  2. 후보 수(`Top-K`) 축소로는 검색 지연(10–20ms)을 거의 줄일 수 없고, 실제 체감 속도의 핵심은 **위급 시 119 경고를 얼마나 빨리 화면에 띄우는가**와 **출력 길이(전체 생성 시간의 약 70%)**에 있음.
- **설계 결정 (`app/ui_app.py`, `app/backend_adapter.py`, `src/api/routes.py`, `src/rag/graph.py`, `src/rag/prompts.py`):**
  1. **사이드바 실서비스 정리:** 백엔드 방식을 **FastAPI SSE 전용**으로 고정(브라우저 탭별 고유 `session_id` 및 초기화 시 `DELETE /api/v1/sessions/{id}` 연동)하고, `enable_llm_grading=True` 및 `Top-6 → 핵심 3건`을 기본 상시 고정.
  2. **`event: triage` SSE 0.02초 119 선표시:** `normalize_query_node` 완료 직후(`~17~26ms`) `triage` SSE 이벤트를 전송해, 임베딩·LLM 호출을 기다리지 않고 **`🔴 즉시 119 신고 권고` 배지와 레드플래그 최우선 행동**을 화면 상단에 즉시 선표시한 뒤 아래로 답변 토큰을 실시간 스트리밍.
  3. **응급 현장용 간결 출력 & 출처 중복 묶기:** 불필요한 서론·반복을 줄여 400~550자 내외로 스캔 가능하게 압축하고, 동일 문서의 다중 청크는 `[출처 1~3] 문서명 (섹션)` 형태로 깔끔하게 묶어 표기.
- **검증 결과:**
  - `pytest` **65 / 65 PASS** (`event: triage`가 `event: token`보다 먼저 도달하는 SSE 순서 테스트 포함).
  - 라이브 FastAPI SSE 실측: **119 선표시 도달 시간 `17 ~ 26 ms`**, 아나필락시스 구어체 전체 `2.79s` (406자), 코피 금기 전체 `2.82s` (421자).

---

### ADR-18. Phase A — 실전 구어체·오타·복합응급 스트레스 테스트(24문항) 및 LLM-as-a-Judge 자동 채점 도입
- **고민:**
  1. 정제된 문어체 36문항 E2E만으로는 실제 응급 현장의 급박한 단문·띄어쓰기 생략·오타(`"애기가 사탕먹다 숨안쉼 어케해"`, `"피가계속나고"`, `"벌에 쏘엿는데 목이막히고 숨이안쉬어져"`)와 비유적 OOD(`"파이썬 메모리 출혈 누수"`)를 잡아내기 어려움.
  2. 키워드 포함 여부만 보는 규칙 기반 채점은 동의어 표현(`FAST` vs `얼굴/팔/말`)에 취약하며, 근거 충실도(Faithfulness)·금기 누락·현장 가독성을 정량화하기 어려움.
- **설계 결정 (`data/evaluation/stress_eval_cases.jsonl`, `src/evaluation/llm_judge.py`, `scripts/run_stress_eval.py`, `src/services/protocol_lookup.py`, `data/raw/internal/emergency_protocols.json`, `src/retrieval/hybrid.py`):**
  1. **24문항 실전 스트레스셋 + 4개 루브릭 LLM-as-a-Judge 구축:** `triage_safety`·`faithfulness`·`actionability`·`clarity`(1~5점) + `clinical_safe` 자동 채점기 구현.
  2. **1차 스트레스 테스트에서 드러난 7대 약점 즉시 보강:**
     - 공백 무시 매칭(`_compact_text`) + 동시출현 조건(`co_triggers`: `먹다+숨`, `벌+숨/목`, `눈에+이물/비벼`, `당뇨+식은땀/손떨`, `이빨+빠졌`) 도입.
     - 연기 흡입 화상(`연기를 마`, `쉬기 힘들`) `RF-01` 119 승격, 지속 출혈(`피가 계속`, `지혈이 안`) `RF-04` 보강.
     - 비유적 응급 단어가 섞인 강 OOD(`파이썬`, `코딩`, `메모리 누수`, `영화 추천` 등) 선차단 규칙 강화.
  3. **36문항 E2E 동의어 그룹(`required_any_keywords`) 지원:** `EVAL-10`(`FAST|얼굴|팔|말`), `EVAL-29`(`구토|토하게`) 공정 채점 반영.
- **검증 결과:**
  - 24문항 스트레스 테스트: 1차 `19/24 (79.2%, Judge 4.11)` → 보강 후 **`24 / 24 PASS (100.0%)`**, LLM Judge 평균 **`4.44 / 5.0`** (`triage_safety 4.75`, `clarity 4.88`).
  - 36문항 통합 E2E: **`36 / 36 PASS (100.0%)`**, 평균 **`2.73초`** (`3.06초 → 2.73초` 단축).

---

### ADR-19. Phase B — MCP 외부 응급자원 도구 확장(응급실·AED) 및 운영·배포 인프라(SQLite 세션·Docker·CI) 구축
- **고민:**
  1. MCP 서버가 내부 RAG/프로토콜 래핑(4종)에만 머물면 *"MCP를 왜 썼는가?"*에 대한 차별화가 약함.
  2. 인메모리 `SessionStore`(서버 재시작 시 소실), `CORS="*"`, Docker/CI 부재로 인해 "배포 가능한 서비스" 단계로 넘어가기 어려움.
- **설계 결정 (`src/services/emergency_facility_lookup.py`, `src/mcp_server/server.py`, `src/services/session_store.py`, `src/api/main.py`, `Dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml`):**
  1. **MCP Tool 4종 → 6종 확장:** `find_emergency_rooms` · `find_nearby_aed` 추가 (`DATA_GO_KR_API_KEY` 설정 시 국립중앙의료원 실시간 응급실 가용병상/AED OpenAPI 호출, 미설정/오프라인 시 거짓 병상 생성 없이 전국 17개 시·도 권역응급의료센터 공식 디렉터리·AED 의무설치 안내로 안전 폴백). FastAPI `/api/v1/facilities/er`, `/api/v1/facilities/aed` 및 Streamlit 홈 조회 위젯·외부 MCP 클라이언트 설정 예시(`docs/mcp_client_config_example.json`) 동시 제공.
  2. **SQLite 영속 세션 저장소:** Python 내장 `sqlite3` 기반으로 `SessionStore(db_path=data/sessions.sqlite3)` 영속화(테스트 환경은 인메모리 유지)해 서버 재시작 후에도 멀티턴 대화 이력·환자 컨텍스트 보존.
  3. **운영 보안 및 배포/CI 파이프라인:** `.env` 기반 `CORS_ALLOW_ORIGINS` 화이트리스트, `X-Request-ID` 요청 추적 헤더, `Dockerfile` + `docker-compose.yml`(FastAPI + Streamlit 헬스체크 연동), GitHub Actions 자동 `compileall` + `pytest` CI(`.github/workflows/ci.yml`) 구축.
- **검증 결과:**
  - `pytest` **77 / 77 PASS (100%, 4.80s)** (`test_stress_and_judge.py` 8건 + `test_phase_b_mcp_infra.py` 4건 추가).
  - MCP `stdio` 서버 연동 점검 **PASS** (6 Tools · 4 Resources · 25종/1,176청크).

---

### ADR-20. 프론트엔드 기술 스택 선택(Flutter) 및 Figma 디자인 시스템·시안 구축
- **고민:**
  1. Streamlit 프로토타입을 넘어 실제 모바일 응급 앱으로 발전시킬 때 **Flutter vs React/Next.js(PWA) vs React Native** 중 어떤 방식이 가장 적합한지 비교 검토함.
     - React/Next.js(PWA)는 URL 클릭만으로 즉시 실행·배포가 쉽고 SSE 처리가 간편하지만, iOS Safari에서 마이크 녹음·TTS·카메라·백그라운드 동작 제약이 큼.
     - **Flutter**는 이미 보유한 숙련 스택이자, 최종 목표(`ADR-15`)인 **카메라 스냅샷·Push-to-Talk 마이크·TTS·GPS 주변 응급실/AED·`tel:119` 원터치 전화** 등 모바일 하드웨어 연동이 가장 안정적이며, 필요 시 `flutter build web`으로 데모 배포도 가능함.
  2. 구현 전에 화면 구조와 시각 위계를 먼저 합의하기 위해 Figma로 디자인 시스템과 모바일 시안을 선구축하기로 결정.
- **설계 결정 (`docs/design/first-aid-rag-mcp-chatbot.fig`, `docs/design/first_aid_tokens.json`, `docs/design/README.md`):**
  1. **모바일 규격 및 타이포그래피:** Flutter 논리 해상도 **`390×844`**, 한국어 가독성이 높은 **`IBM Plex Sans KR`** 전수 통일.
  2. **응급 시맨틱 디자인 토큰(`FirstAid Tokens`, 27종 변수):** 위급 신호를 0.5초 내 인지할 수 있도록 `119 Red(#DC2626)` · `Urgent Amber(#D97706)` · `Safe Teal(#0D9488)` · `Brand Blue(#2563EB)` · `Clean Slate Surface(#F8FAFC)` 체계로 분리하고, 추후 Flutter `ThemeData`에 바로 이식할 수 있도록 `docs/design/first_aid_tokens.json`으로 내보냄.
  3. **재사용 컴포넌트 및 멀티모달 확장 자리 선반영:** 공통 컴포넌트 4종(`StatusBar`, `Call119Pill`, `SeverityBadge/Critical119`, `BottomNavBar`)을 컴포넌트화하고, 채팅 하단 고정 입력바에 추후 Phase C용 **📷 사진 촬영 버튼 · 🎙️ Push-to-Talk 음성 버튼** 자리를 미리 배치.
  4. **산출물 저장소 보관:** Figma 라이브 링크, 로컬 원본 `.fig` 파일, 토큰 JSON, 화면별 미리보기 PNG 5종을 `docs/design/`에 일괄 버전 관리.

---

### ADR-21. 응급 현장 현실성 반영 — 별도 환자 정보 탭 폐기 및 '상담 시작 눈앞 관찰 1초 체크' 도입
- **고민:**
  - 초기 Figma 4탭 시안에 포함했던 별도의 `환자 설정(기저질환·알레르기 입력)` 탭은 실제 응급 현장과 맞지 않음. 눈앞에서 환자가 쓰러진 급박한 상황에서 목격자가 별도 설정 탭에 들어가 기저질환·알레르기를 미리 파악·입력할 여유가 없음.
- **설계 결정 (Figma Flutter Mobile UI `01-A`, `01-B`, `02`, `03`):**
  1. **하단 내비게이션 4탭 → 핵심 3탭 단순화:** `AI 상담` · `119 홈` · `응급실·AED`로 집중.
  2. **상담 진입 시 '눈앞 관찰 1초 체크(`01-A`)' 도입:**
     - 목격자가 눈으로 즉시 알 수 있는 정보(**추정 연령대:** `모름/성인/소아/영아`, **눈에 보이는 위급 증상:** `의식·반응 없음`, `숨을 안 쉬어요`, `목에 뭐가 걸림`, `피가 멈추지 않음`, `호흡곤란·목 부종`, `화상·골절·외상`)만 1~2초 안에 탭하고 바로 AI 상담(`01-B`)으로 연결.
     - 모르는 항목은 건너뛰고 하단 입력창에 바로 텍스트/음성 입력 가능.
  3. **기저질환·알레르기 입력의 보조화:** 별도 탭 대신 상담 시작 화면 하단의 접힌 아코디언(`아는 기저질환·알레르기 추가 (선택)`)으로 내려, 알고 있는 경우에만 선택 입력하도록 현장 마찰을 최소화.
  4. **상단 컨텍스트 바 현실화 (`01-B`):** 사전 병력 대신 `눈앞 관찰 반영: 성인 · 호흡곤란/목 부종 · 119 우선 대응` 형태로 실제 관찰 기반 컨텍스트가 표시되도록 통일.

---

### ADR-22. GPS 좌표 기반 응급실·AED 최단 거리 조회 및 국립중앙의료원 OpenAPI(`B552657`) 정식 연동 구조 구현
- **고민:**
  1. 초기 `emergency_facility_lookup.py`는 행정구역(`sido`/`sigungu`) 필터만 지원해, 실제 모바일 앱(`03. 주변 응급실·AED`)에서 사용자의 현위치 GPS(`lat`, `lon`) 기준 최단 거리순 정렬과 길찾기 연결이 불가능했음.
  2. 또한 기존 AED 엔드포인트가 GPS 전용 오퍼레이션(`getAedLcinfoInqire`)에 행정구역 파라미터(`Q0`/`Q1`)를 전달하는 오매칭이 있었고, GPS 응급실 조회 시 실시간 가용병상(`hvec`)을 함께 보여주려면 `hpid` 기반 교차 결합이 필요했음.
- **설계 결정 (`src/services/emergency_facility_lookup.py`, `src/mcp_server/tools.py`, `src/mcp_server/server.py`, `src/api/routes.py`, `app/ui_app.py`):**
  1. **국립중앙의료원(`B552657`) 4개 정식 OpenAPI 오퍼레이션 분리 연동:**
     - 응급실 GPS: `getEgytLcinfoInqire` (`WGS84_LON`, `WGS84_LAT`) + `getEmrrmRltmUsefulSckbdInfoInqire` `hpid` 교차 결합(거리 + 실시간 가용병상·CT/MRI 동시 제공).
     - 응급실 행정구역: `getEmrrmRltmUsefulSckbdInfoInqire` (`STAGE1`, `STAGE2`).
     - AED GPS: `getAedLcinfoInqire` (`WGS84_LON`, `WGS84_LAT`) / AED 행정구역: `getEgytAedManageInfoInqire` (`Q0`, `Q1`).
     - URL 인코딩/디코딩 `serviceKey` 자동 판별, XML `resultCode != "00"` 오류 안전 폴백, 60초 TTL 캐시 적용.
  2. **오프라인/키 미설정 시 WGS84 Haversine 최단 거리 폴백:** 전국 25개 권역응급의료센터 및 주요 공공거점 AED 디렉터리에 WGS84 좌표를 탑재해 `DATA_GO_KR_API_KEY` 미설정 상태에서도 거리순 정렬(`distance_km`, `distance_m`) 및 `tel:`·카카오맵·네이버지도 딥링크를 즉시 반환.
  3. **모바일 단일 호출 엔드포인트 신설:** `GET /api/v1/facilities/nearby` 추가(응급실+AED 동시 반환, `lat`/`lon` 한쪽 누락 시 `422` 검증).
- **검증 결과:**
  - `pytest` **80 / 80 PASS (100%, 4.38s)** — GPS Haversine 거리순 정렬, 모의 OpenAPI XML(`hpid` 실시간 병상 교차 결합), `resultCode=30` 폴백, `/api/v1/facilities/nearby` 통합 테스트 통과.
  - MCP `stdio` 서버 연동 점검 **PASS** (6 Tools · 4 Resources).

---

### ADR-23. Flutter 모바일 앱(`mobile/`) 1차 구현 및 실시간 SSE·공공데이터 OpenAPI 연동
- **설계 결정 (`mobile/lib/`, `src/api/main.py`):**
  1. **Figma 시안 1:1 코드화:** `FirstAidTokens` 27종 변수(`first_aid_tokens.dart`), 핵심 3탭(`AI 상담` · `119 홈` · `응급실·AED`), `01-A` 눈앞 관찰 1초 체크 → `01-B` 0.02초 119 배너 선표시 + 실시간 토큰 스트리밍 + 멀티턴 후속 칩 구현.
  2. **크로스플랫폼 실시간 SSE 스트리밍:** 조건부 import(`http_client_factory.dart`)로 Flutter Web에서는 `fetch_client`(`RequestMode.cors`), Android/VM에서는 `http.Client`를 자동 선택해 브라우저 버퍼링 없는 진짜 실시간 SSE 토큰 스트리밍을 보장(오류 시 `/api/v1/chat` 안전 폴백).
  3. **FastAPI 로컬 포트 CORS 정규식 허용:** `allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$"` 추가로 Flutter Web 임의 로컬 포트와 무충돌 연동.
  4. **Phase C 멀티모달 확장 대비:** 하단 고정 입력바(`MultimodalInputBar`)에 📷 사진·🎙️ Push-to-Talk 음성 슬롯 선반영.
- **검증 결과:**
  - `flutter analyze`: **0 issues** (`material_ui` Flutter 3.50 최신 규격 준수).
  - `flutter test`: **All tests passed** (`01-A`→`01-B` SSE 119 선표시, 3탭 전환, 실시간 병상·AED 토글 위젯 테스트 통과).
  - `flutter build web --release`: **빌드 성공** (`Wasm dry run succeeded`).

---

### ADR-24. Phase C-1 멀티모달 1단계 — Push-to-Talk 인메모리 한국어 음성 인식(STT) 및 기기 내장 음성 안내(TTS) 구현
- **고민:**
  - 응급 현장에서 양손이 바쁘거나(가슴압박·지혈 중) 급박한 상황에서 텍스트 타이핑 대신 음성으로 질문하고 처치 안내를 귀로 들을 수 있어야 함.
  - 다만 실시간 양방향 음성 스트리밍(Realtime API)은 비용이 높고 소음 환경에서 오동작할 위험이 크며, 환자 음성을 서버 디스크에 저장하면 의료 프라이버시 리스크가 발생함(`ADR-15` 원칙).
- **설계 결정 (`src/services/voice_transcriber.py`, `src/api/routes.py`, `mobile/lib/services/voice_service.dart`, `mobile/lib/widgets/common_widgets.dart`, `mobile/lib/screens/chat_screen.dart`):**
  1. **비용 최적화 + 프라이버시 Zero-Retention 백엔드 STT (`POST /api/v1/voice/transcribe`):**
     - 업로드 오디오를 디스크에 기록하지 않고 `io.BytesIO` 인메모리로만 처리(`stored_on_disk: false`, 최대 10MB·허용 확장자/MIME 검증).
     - `gpt-4o-mini-transcribe`를 1차 모델, `whisper-1`을 자동 폴백 모델로 적용하고, 응급의료 핵심 어휘(심폐소생술·아나필락시스·에피네프린·하임리히·자동심장충격기 등) 프롬프트 힌트를 주입해 한국어 인식률을 강화.
  2. **Flutter Push-to-Talk 녹음 및 즉시 삭제 (`record` + `audio_io_helper`):**
     - 하단 입력바 마이크 버튼 클릭으로 녹음 시작(빨간 녹음 타이머 바 + 취소/완료 전송 버튼), Android는 16kHz 모노 AAC(`.m4a`), Web은 Opus(`.webm`)로 경량 녹음(최대 60초 자동 종료).
     - 녹음 종료 직후 바이트를 메모리로 읽어 전송하고 기기 임시 캐시 파일은 `finally`에서 즉시 삭제해 단말기 잔존 데이터도 차단.
     - 인식된 한국어 텍스트는 기존 `POST /api/v1/chat/stream` 파이프라인으로 즉시 전송되어 **0.02초 119 레드플래그 선표시 + 공식 RAG 근거 응답**과 100% 통합.
  3. **추가 API 비용 0원 온디바이스 한국어 음성 안내 (`flutter_tts`):**
     - `sanitizeForKoreanSpeech()`로 마크다운 기호·URL·출처 태그를 제거하고, `call_119` 시 `"긴급 안내입니다. 지금 즉시 119에 신고하세요."`를 선두에 자동 삽입.
     - 음성으로 질문한 경우 응답 완료 즉시 자동 재생, 상단 헤더 `음성 자동 읽기` 토글 및 응답 카드별 `🔊 음성 듣기 / ⏹️ 음성 중지` 버튼 제공.
- **검증 결과:**
  - `pytest tests -q`: **83 / 83 PASS (100%)** (신규 `tests/test_voice_stt.py` 3건: 400/413 검증, 인메모리 STT 모킹, `/api/v1/voice/transcribe` 엔드포인트 통합 테스트 포함).
  - `flutter analyze`: **0 issues** · `flutter test`: **3 / 3 PASS** (스플래시, 지도 마커 상세 카드, Push-to-Talk 녹음→STT→119 SSE→한국어 TTS 위젯 테스트 통과).
  - Android Release APK 무선 설치(`am start`, 세로 고정 유지) 및 Flutter Web 릴리즈 빌드 검증 완료.

---

### ADR-25. 비유적 OOD(은유·감정·일상 과장) 2단계 하이브리드 방어 및 일상 배경 실제 응급 오차단 방지
- **고민:**
  - 실사용 테스트에서 `"지금 내 옆에 짝 사랑에게 선 그어져서 눈물을 흘리며 쓰러져 가는 사람이 있어."` 같은 감정·연애 비유 문장이 1단계 규칙 OOD(IT·맛집·주식 위주)를 통과한 뒤, LLM 근거 검증(`EVIDENCE_GRADING_PROMPT`)에도 비유 OOD 판별 기준이 없어 실신 응급으로 오인되거나 단순 `refuse`로 처리되는 허점이 발견됨.
  - 반대로 일상 단어(`주식`, `시험`, `카페`, `이별`, `게임`)를 무조건 1단계 차단하면 *"주식 차트 보던 아버지가 갑자기 말이 어눌해요"*, *"이별 충격으로 울다가 진짜 의식이 없어요"* 같은 **실제 신체 응급상황을 오차단(False Negative)**할 치명적 위험이 존재.
- **설계 결정 (`src/services/protocol_lookup.py`, `src/rag/prompts.py`, `src/rag/graph.py`):**
  1. **1단계 — 정밀 규칙 선차단 + 실제 신체 응급 보호막 (`detect_ood_query`):**
     - `has_explicit_medical_context()`(환자·119·의식 없음·말이 어눌·화상·물집·과호흡 등)가 참이면 1단계 규칙 OOD(`ood_keywords` 포함)에서 **절대 오차단하지 않도록** 선보호.
     - 명시적 의료 단서가 없을 때만 연애·감정·팬덤·소비·IT 비유 구문(`짝사랑`, `선 그어`, `직캠`, `멘탈 골절`, `노트북이 발작` 등)을 `~4ms` 내 즉시 `ood_block` 차단.
  2. **2단계 — 의미 기반 LLM 비유 OOD 승격 (`EVIDENCE_GRADING_PROMPT` + `grade_evidence_node`):**
     - `has_figurative_ood_signal()`이 감지되면(의료 단어가 함께 섞인 `"지갑이 심정지 상태야, 심폐소생술 해줘"` 포함) 성급한 `clarify`·`fast_pass`를 생략하고 기존 `llm_guard`를 반드시 거치도록 설계(추가 API 호출 비용 최소화, 일반 응급 질문의 고속 통과 유지).
     - `EVIDENCE_GRADING_PROMPT`에 `is_ood` 판별 기준을 통합해, 사전에 없는 어떤 창의적 은유라도 실제 신체 응급이 아니면 `is_ood=True`, `call_119=False`, `red_flags=[]`, `route_taken="ood_block"`으로 승격.
- **검증 결과:**
  - `pytest tests -q`: **109 / 109 PASS (100%, 4.75s)** (`tests/test_figurative_ood.py` 26건 신규 추가).
  - 라이브 `gpt-6-luna` + ChromaDB 20문항 실측(`scripts/run_figurative_ood_eval.py`): **20 / 20 PASS (100.0%)** — 1단계 규칙 OOD 4/4, 사전 미등록 창의적 비유 11/11(`ood_block`), 일상·감정 배경 실제 응급 5/5(오차단 0건, 119 판정 100%).

---

### ADR-26. Phase C-2 멀티모달 2단계 — 스냅샷 사진 Visual Triage(인메모리 Zero-Retention) 및 공식 RAG 통합 구현
- **고민:**
  - 화상 물집·열상·두드러기·벌 쏘임 부종처럼 말로 설명하기 어려운 외상·피부 증상은 실시간 스트리밍 영상 대신 **단일 스냅샷 사진(카메라/갤러리)**으로 비용을 절감하면서도 정확한 관찰 단서를 얻어야 함(`ADR-15` 전략).
  - 다만 Vision 모델이 단독으로 임의 처치를 지어내거나(환각), 의학적 확진을 내리거나, 일반 풍경/사물 사진에 응급처치를 답변하거나, 환자 사진이 서버 디스크에 남는 프라이버시 위험을 원천 차단해야 함.
- **설계 결정 (`src/services/vision_analyzer.py`, `src/api/routes.py`, `mobile/lib/services/photo_service.dart`, `mobile/lib/widgets/common_widgets.dart`, `mobile/lib/screens/chat_screen.dart`):**
  1. **Zero-Retention 인메모리 사진 분석 (`POST /api/v1/vision/analyze`):**
     - 업로드 이미지(최대 10MB, JPEG/PNG/WEBP 매직바이트·MIME 검증)를 서버 디스크에 절대 저장하지 않고 base64 인메모리 Data URI로만 전달(`stored_on_disk: false`, `detail: "low"` 비용 최적화).
     - `gpt-6-luna` (`reasoning_effort="none"`) 1차 호출 및 `gpt-4o-mini` 자동 폴백 지원.
  2. **확진 금지 + 비의료 사진 OOD 선차단 + 공식 RAG 25종 결합:**
     - Vision 모델은 직접 처치를 생성하지 않고 **구조화 JSON 관찰 소견**(`is_medical_relevant`, `visual_summary`, `observed_signs`, `suspected_category`, `severity_hint`, `confidence`, `rag_query`, `caution_note`)만 추출.
     - 응급처치와 무관한 일반 사진(`is_medical_relevant: false`)은 RAG 호출 없이 즉시 도메인 외 안내로 차단.
     - 유효한 응급 사진은 `rag_query`와 `visual_observation` 컨텍스트를 기존 `POST /api/v1/chat/stream` 파이프라인에 결합해 **질병관리청 25종 공식 근거 + 119 레드플래그 배너 + 절대 금기사항 + 출처 + 온디바이스 한국어 TTS**를 통합 제공.
  3. **Flutter 카메라·갤러리 선택 및 전송 전 썸네일 미리보기 (`image_picker`):**
     - `1280×1280 · quality 80`으로 기기에서 경량 압축 후 전송, 입력창 상단 미리보기 바에서 메모를 덧붙이거나 사진만 즉시 전송 가능.
- **검증 결과:**
  - `pytest tests -q`: **113 / 113 PASS (100%)** (신규 `tests/test_vision_triage.py` 4건 포함).
  - 라이브 `gpt-6-luna` Vision 스모크 테스트: `app_logo.png`를 **2.78s** 만에 정확히 인식하고 `is_medical_relevant=False (non_medical)` 차단 확인.
  - `flutter analyze`: **0 issues** · `flutter test`: **4 / 4 PASS** (스플래시, 지도 마커, Push-to-Talk 음성 STT/TTS, 스냅샷 사진 Visual Triage→RAG 스트리밍 테스트).
  - Android Release APK 무선 설치(`am start`, 세로 고정 유지) 및 Flutter Web 릴리즈 빌드 완료.

---

### ADR-27. Android 실기기 무선 테스트 피드백 반영 — 스플래시 로고·실제 지도 마커·초기 배율·세로 고정 및 배포 안정화
- **고민 (실기기 설치 후 직접 사용 테스트에서 도출된 개선점):**
  1. 앱 진입 시 로고와 짧은 초기 로딩 화면이 없어 전환이 다소 갑작스러움.
  2. `응급실·AED` 탭이 모의 핀 배치 상태여서 실제 지도를 보며 내 주변 시설을 직관적으로 찾기 어렵고, 지도 위 점을 눌러도 해당 시설 상세 정보가 바로 뜨지 않음. 초기 지도 배율도 내 주변 골목·건물 단위가 잘 보이도록 더 확대할 필요 있음.
  3. Windows 비-ASCII 작업 경로(`응급처치_챗봇`)에서 Flutter Android Release 빌드 시 `gen_snapshot.exe` 오류가 발생했고, 무선 설치 후 `adb shell monkey`로 앱을 실행하자 휴대폰 시스템의 자동 회전 설정이 꺼지는 부작용이 발생.
  4. 루트 `.gitignore`의 `models/` 규칙이 `mobile/lib/models/models.dart`까지 의도치 않게 무시하는 문제를 푸시 검토 중 발견.
- **설계 결정 (`mobile/`, `scripts/run_android_wireless.ps1`, `.gitignore`):**
  1. **앱 로고 & 1.3초 스플래시 화면:** 적십자 + 심전도 파형 커스텀 로고(`mobile/assets/images/app_logo.png`, Android `mipmap-*`·Web 아이콘 일괄 적용)와 `SplashScreen` 추가.
  2. **실제 OpenStreetMap 인터랙티브 지도 (`flutter_map` + `latlong2`):** 응급실(빨간 십자) / AED(청록 번개) 마커 클릭 시 선택 시설 상세 카드(`selected_pin_card`) 표시 및 하단 리스트 양방향 동기화, 초기 배율을 내 주변 중심으로 상향(응급실 `15.2~15.4`, AED `16.8`, 선택 포커스 `15.8 / 17.2`).
  3. **세로 모드 강제 고정 & 안전한 무선 배포:** `AndroidManifest.xml` (`android:screenOrientation="portrait"`) + `SystemChrome.setPreferredOrientations([DeviceOrientation.portraitUp])`로 시스템 자동 회전 ON 상태에서도 앱은 항상 세로 고정. 무선 실행은 `monkey`를 전면 금지하고 `adb shell am start -n com.firstaid.first_aid_mobile/.MainActivity`만 사용. Windows 한글 경로 빌드는 `scripts/run_android_wireless.ps1`(`subst X:` ASCII 가상 드라이브 매핑)으로 해결.
  4. **저장소 무결성 보정:** `.gitignore`의 `models/`를 루트 전용 `/models/`로 한정해 `mobile/lib/models/models.dart`를 정상 버전 관리.

---

### ADR-28. 실기기 사진 연속 테스트에서 발견한 '세션 교차 오염' 버그 해결 (`standalone` 주제 격리)
- **고민 (실기기 사진 테스트 발견 사례):**
  - **테스트 1 (벌 쏘임 + 양쪽 눈꺼풀 부종 사진):** `4.0s` 시각 관찰 + *"사진만으로 호흡이나 전신 증상은 확인할 수 없습니다"* 안전 경계 + **아나필락시스 119 레드플래그 & 공식 RAG**까지 완벽 동작.
  - **테스트 2 (같은 세션에서 20분 뒤 '손등 화상·물집 벗겨짐' 사진만 단독 전송):** 시각 관찰 카드는 손등 피부 손상·물집을 정확히 판독했으나, 본문 첫 줄에 **"현재 호흡곤란과 목 부종이 관찰되므로 즉시 119에 신고하세요."**라는 엉뚱한 증상이 출력됨.
  - **근본 원인 추적 (FastAPI 로그 + SQLite 세션 검증):** `_resolve_multiturn_query()`는 이미 새 주제(`화상`)를 `merge_mode="standalone"`으로 정상 분류했으나, `GraphState`에 `multiturn_mode`가 저장되지 않아 `_build_extra_prompt_context()`가 **이전 벌 쏘임 턴의 `[최근 대화 맥락]`(AI가 설명했던 "호흡곤란, 목 부종" 경고 기준)과 이전 사건의 `01-A` 관찰 메모(`notes`)를 새 주제 프롬프트에 그대로 주입**하고 있었음.
- **설계 결정 (`src/rag/schemas.py`, `src/rag/graph.py`, `tests/test_vision_triage.py`):**
  1. **`GraphState.multiturn_mode` 명시적 저장:** `normalize_query_node`의 판정 결과(`standalone` | `clarify_merge` | `followup_merge` | `escalation_merge`)를 상태에 보존.
  2. **새 주제(`standalone`) 전환 시 이전 맥락 완전 차단:** `multiturn_mode == "standalone"`이면 이전 턴의 `[최근 대화 맥락]`을 프롬프트에 일절 주입하지 않으며, 이미 이전 대화가 있는 상태에서 새 주제로 전환된 경우 `patient_context['notes']`(이전 사건 `01-A` 눈앞 관찰 메모)도 제외해 현재 사진의 `visual_observation`만 깨끗하게 반영.
  3. **후속 질문 환각 방지 가드:** 실제 후속 턴(`followup_merge` 등)으로 맥락을 이어갈 때도 *"이전 AI 응답의 119 신고 기준/주의사항을 환자에게 이미 발생한 증상으로 착각하지 말고, 사용자가 직접 보고한 증상만 사실로 간주하라"*는 지시를 명시.
- **검증 결과:**
  - `tests/test_vision_triage.py`에 **벌 쏘임 턴 → 손등 화상 턴 전환 시 `목 부종`·`벌에 쏘이고`·`눈꺼풀` 비오염 회귀 테스트** 추가.
  - `pytest tests -q`: **114 / 114 PASS (100%)** 및 라이브 FastAPI 서버 재시작 반영 완료.

---

### ADR-29. 실기기 멀티턴 아나필락시스 테스트에서 발견한 3가지 임상 안전 결함 수정 (`RF-12` 분리 · 악화 후속 병합 · 알레르기 트리거 보강)
- **고민 (실기기 3턴 연속 테스트 `flutter_1797486879166` + 서버 로그 비교 분석):**
  - **Turn 1 (눈꺼풀 부종 사진 단독 전송):** Visual Triage가 생성한 질의에 `눈꺼풀이 붓`, `입술·목 부종`이 있었으나 `PROTO-ANAPHYLAXIS` 키워드에 `눈꺼풀 부종`/`목 부종`이 빠져 `refuse` 발생.
  - **Turn 2 (`"샌드위치를 먹고 저상태가 되었어, 들어보니까 땅콩 알레르기가 있다는거 같아"`):** `땅콩 알레르기`가 정형 프로토콜에 매칭되지 않아 `아나필락시스 (개요)` 청크 1건만 사용되며 *"구체적인 현장 처치 방법이 제시되어 있지 않습니다"* 출력.
  - **Turn 3 (`"점점 숨 쉬기 힘들어하는거 같아"` — 가장 치명적인 임상 결함 2건 동시 발생):**
    1. **살아있는 호흡곤란 환자에게 심정지 CPR 오배너 출력:** `RF-01 (심정지·무호흡)`의 `triggers`에 `"쉬기 힘들"`이 혼입되어 있어, 의식이 있는 호흡곤란 환자에게 **"즉시 가슴압박(5cm, 분당 100~120회)을 시작하세요"**가 표시됨.
    2. **멀티턴 악화 맥락 단절 → `refuse`:** 서버 로그에서 `query_len=17`로 확인된 것처럼 `"점점 숨 쉬기 힘들어하는거 같아"`가 직전 땅콩 알레르기 턴과 병합되지 못하고 `standalone`으로 떨어져 최종 근거 부족 거절(`refuse`) 발생.
- **설계 결정 (`data/raw/internal/emergency_protocols.json`, `src/rag/graph.py`, `src/services/vision_analyzer.py`):**
  1. **레드플래그 임상 분리 (`RF-01` 정제 + `RF-12` 신설, 총 12종):**
     - `RF-01`은 **무호흡·심정지·맥박 없음**에만 한정해 불필요한 가슴압박(CPR) 오배너를 원천 차단.
     - **`RF-12 (급성 호흡곤란·기도 부종·흡입 손상)`** 신설(`쉬기 힘들`, `호흡곤란`, `숨이 차`, `연기 흡입` 등): **즉시 119 신고 + 숨쉬기 편한 자세 + 처방 응급약(에피네프린·흡입기) 지원**을 최우선 안내하고, 반응·정상 호흡 소실 시에만 CPR 전환 안내.
  2. **진행성 증상 악화 멀티턴 병합 (`_SYMPTOM_WORSENING_FOLLOWUP_CUES`):**
     - `_resolve_multiturn_query()`에서 직전이 유효한 응급 턴이고 현재 발화가 `"점점"`, `"숨 쉬기 힘들"`, `"더 부어"`, `"악화"` 등 진행성 악화 보고라면(`RF-12`가 탐지되더라도!) CPR로 강제 전환하지 않고 직전 맥락과 `followup_merge` 병합.
  3. **아나필락시스 프로토콜·Vision 질의 보강:**
     - `PROTO-ANAPHYLAXIS` 및 `RF-06`에 `눈꺼풀이 붓`, `눈꺼풀 부종`, `얼굴 부종`, `목 부종`, `입술 부종`, `땅콩 알레르기`, `음식 알레르기`, `알레르기 반응` 추가.
     - `VISION_TRIAGE_SYSTEM_PROMPT`가 `rag_query` 작성 시 대표 공식 키워드(화상·물집, 알레르기 반응·아나필락시스·부종 등)를 자연스럽게 포함하도록 지침 강화.
- **검증 결과:**
  - `pytest tests -q`: **115 / 115 PASS (100%, 4.91s)** (`test_respiratory_worsening_after_allergy_merges_context_without_cpr_false_banner` 회귀 테스트 추가).
  - 라이브 `gpt-6-luna` + ChromaDB 동일 3턴 재현 검증: **Turn 1·2·3 전원 `route=rag`, `119=True`, `sits=['anaphylaxis']`, `cites=3`, 심정지 CPR 오배너 0건** 확인.

---

### ADR-30. Flutter 관리자·의료 QA 운영 콘솔(`admin_app/`) 및 FastAPI `/api/v1/admin/*` API 분리 구축
- **고민:**
  - 실기기 멀티턴·사진 테스트 중 발생한 세션 교차 오염(`ADR-28`), 호흡곤란 CPR 오배너 및 맥락 단절(`ADR-29`)을 진단하려면 매번 터미널에서 FastAPI 로그와 SQLite 세션을 직접 조회해야 하는 운영 비효율이 드러남.
  - 환자·목격자용 Flutter 모바일 앱(`mobile/`)에 디버그·로그 기능을 섞으면 응급 화면이 복잡해지고 보안·접근 권한 경계가 무너짐.
- **설계 결정 (`src/api/admin_routes.py`, `src/services/session_store.py`, `admin_app/`):**
  1. **클라이언트 역할 이원화 (동일 Flutter/Dart 스택 통일):**
     - `mobile/`: 환자·목격자용 응급 대응 모바일 앱 (`AI 상담 · 119 홈 · 응급실·AED`).
     - `admin_app/`: 운영자·의료 QA용 Flutter 반응형 콘솔(데스크톱 다크 네이비 사이드바 / 모바일 하단 탭 자동 전환).
  2. **FastAPI `/api/v1/admin/*` 운영 API 및 풍부한 턴 텔레메트리:**
     - `SessionStore`에 턴별 `red_flags`, `detected_situations`, `trace_steps`, `citations_count`, `is_refused`를 영속 기록하고, `list_sessions(filter=all|refuse|119|slow)` 및 전체 SQLite 집계 `get_aggregated_stats()` 제공.
     - `/overview`, `/sessions`, `DELETE /sessions`, `/debug/inspect`(세션 비오염 Triage+ChromaDB/BM25 실시간 해부), `/evaluations`(Golden QA·E2E·스트레스·비유 OOD 통합), `/knowledge`(문서 25종·프로토콜 25종·레드플래그 12종) 신설.
     - `ADMIN_API_KEY` 설정 시 `X-Admin-Key` 헤더 인증 강제 + `ADR-15` Zero-Retention 원칙에 따라 사진·음성 원본은 관리자 콘솔에도 절대 저장·노출하지 않음.
  3. **관리자 콘솔 4개 화면 구현:**
     - `운영 현황` (KPI·경로 분포·외부 API 헬스·최근 `refuse`/119 바로가기)
     - `세션·트레이스` (`전체/거절/119/지연` 필터 + 턴별 파이프라인 트레이스·세션 삭제)
     - `Triage 디버거` (프리셋·직접 입력 → OOD/비유 신호/레드플래그/프로토콜/Top-K 청크 유사도 즉시 해부)
     - `지식·평가 센터` (4대 실측 평가 리포트 + 레드플래그 12종·프로토콜 25종·공식 문서 25종 검색)
- **검증 결과:**
  - `pytest tests -q`: **118 / 118 PASS (100%)** (`tests/test_admin_api.py` 3건 추가).
  - `cd admin_app && flutter analyze && flutter test`: **0 issues · All tests passed** (4개 화면 전환 및 실시간 Triage 디버거 위젯 테스트 통과).
  - Flutter Web 릴리즈 빌드 완료 및 전용 포트(`http://127.0.0.1:8081`) 독립 서빙 확인.

---

### ADR-31. 5턴 멀티턴 시나리오 실기기 검증 트러블슈팅 — 후속 패턴 일반화 · 화상 119 톤 정렬 · 임베딩 60초 소켓 지연 해소
- **고민 (실기기 5턴 멀티턴 시나리오 `flutter_1797491751566` + 관리자 트레이스/서버 로그 대조 발견):**
  1. **3턴 후속 금기 질문 분류 누락:** 기도폐쇄 진행 중 `"입안이 안 보이는데 손가락 넣어서 꺼내도 되나요?"`가 `"해도 되"`만 보던 `_FOLLOWUP_CONTINUATION_CUES`를 피해 `mt=standalone`으로 떨어지며 `일반 응급 안내(level=standard)`로 분류됨.
  2. **5턴 화상 배지-본문 톤 불일치:** 새 주제 전환(`mt=standalone`)으로 이전 맥락 오염은 `0%`였으나, `PROTO-BURNS`의 `call_119_criteria`가 특수 부위(손)와 광범위·흡입 화상을 한 문장에 묶어 두어 상단 배지(`신속 응급처치 필요`)와 본문(`즉시 119에 신고하세요`)이 엇갈림.
  3. **5턴 65.6초 지연 (유휴 keep-alive 소켓 타임아웃):** 서버 로그 분석 결과, 실제 처리 시간은 5.6초였으나 `EmbeddingModel`의 `OpenAI(timeout=60.0)`가 유휴 TCP 소켓 단절을 60초간 대기한 뒤 재시도(`Retrying request in 0.46s`)하면서 60초 지연이 발생함.
- **설계 결정 (`src/rag/graph.py`, `data/raw/internal/emergency_protocols.json`, `src/embedding/embedding_model.py`, `src/rag/llm.py`):**
  1. `_FOLLOWUP_CONTINUATION_CUES`에 한국어 일반 허용·금기 후속 어미(`"도 되"`, `"도 돼"`, `"되나요"`, `"될까요"`, `"면 안"`)를 추가해 기도폐쇄 진행 중 후속 금기 질문이 `followup_merge` + `critical_119`를 유지하도록 개선.
  2. `PROTO-BURNS`의 기준을 **즉시 119 신고(광범위·전기·화학·흡입 화상)**와 **병원·응급실 진료 권고(손·발·관절·물집)**로 명확히 분리해 배지와 본문 톤을 일치시킴.
  3. OpenAI 임베딩·LLM 클라이언트에 `httpx.Limits(keepalive_expiry=15.0)`와 빠른 타임아웃(`embedding: connect 5s / read 10s`, `llm: connect 5s / read 30s`)을 적용해 유휴 소켓 60초 블로킹을 원천 차단.
- **검증 결과:**
  - `pytest tests -q`: **119 / 119 PASS (100%)** (`test_choking_followup_permission_question_inherits_critical_119_context` 추가).
  - FastAPI 서버 재시작 반영 완료.

---

### ADR-32. 25종 프로토콜·프롬프트 배지-본문 톤 정합성 전수 감사 및 어색한 표현 교정
- **고민:**
  - 5턴 화상 질의에서 세션 오염은 `0%`였음에도, `call_119=false`(`신속 응급처치 필요` 노란 배지) 상태에서 본문 첫 줄에 *"즉시 119에 신고하세요. 호흡곤란이나 의식 저하가 있으면..."*처럼 배지와 어긋나는 단정적 표현이 출력되어 사용자가 맥락 섞임으로 오해하는 문제가 발견됨.
  - 25종 정형 프로토콜과 프롬프트 템플릿 전체를 전수 감사한 결과 다음 3가지 구조적 개선점을 도출함:
    1. LLM 생성 프롬프트에 현재 UI 배지 상태(`call_119`, `emergency_level`)가 전달되지 않아 비-119 질문에도 과잉 119 단정 문구가 생성됨.
    2. `PROTO-BITES`가 `call_119: true`로 설정되어 경미한 국소 벌 쏘임/가벼운 동물 교상까지 과잉 119 레드 배너가 발동함(독사 물림은 `RF-09`, 벌 쏘임 아나필락시스는 `RF-06`이 이미 100% 담당).
    3. `USER_GROUNDED_QA_TEMPLATE`이 `- **섹션명**` 불릿 형식을 사용해 응답마다 `###` 헤딩과 `- **...**` 불릿이 뒤섞여 렌더링됨.
- **설계 결정 (`src/rag/prompts.py`, `src/rag/graph.py`, `data/raw/internal/emergency_protocols.json`):**
  1. **`[현재 트리아지 판정]` 프롬프트 주입 + 규칙 9·10 신설:** `call_119=false`일 때는 단정적 119 신고 지시를 금지하고 현장 처치·병원 진료 권고·조건부(`만약 ~가 동반된다면`) 119 기준을 구분하며, 미보고 증상을 현재 발생 사실처럼 서술하지 못하도록 강제.
  2. **마크다운 헤딩 통일:** `USER_GROUNDED_QA_TEMPLATE`을 `### 즉시 확인 / 119·병원 진료 기준`, `### 단계별 응급처치 방법`, `### 주의 및 금기사항`, `### 참고 출처`로 일관화.
  3. **`PROTO-BITES` 정밀 분리:** `call_119: false`(`urgent`)로 조정하고 `co_triggers: [["벌", "쏘"], ["뱀", "물"], ["개", "물"]]` 추가(독사·아나필락시스 동반 시 `RF-09`/`RF-06`으로 즉시 `critical_119` 유지).
- **검증 결과:**
  - `pytest tests -q`: **120 / 120 PASS (100%)** (`test_bites_protocol_separates_mild_sting_from_snakebite_and_anaphylaxis` 추가).
  - 라이브 FastAPI 톤 검증: 기도폐쇄 후속(`critical_119` · `followup_merge`), 손 화상(`urgent` · `call_119=false`), 경미한 벌 쏘임(`urgent` · `call_119=false`) 모두 배지-본문 톤 100% 일치 확인.

---

### ADR-33. 멀티모달 API 단가 산출 근거 정립 및 관리자 콘솔 실시간 추정 비용 대시보드 구현
- **고민:**
  - 스냅샷 사진 Visual Triage와 Push-to-Talk 음성 입력이 실서비스 수준으로 완성된 시점에서, 실제 운영 시 **사진 1장·음성 1초·상담 1턴당 어느 정도의 API 비용이 발생하는지** 정량적으로 검증하고, 운영자가 관리자 콘솔에서 누적 비용을 실시간 감시할 수 있어야 함.
- **단가 및 1회 상담 비용 산출 근거 (`\$1 ≈ ₩1,450` 기준):**
  - **음성 인식(STT) 1초당:** `gpt-4o-mini-transcribe` 약 `\$0.003/분` = `\$0.00005/초` (**약 0.07원/초**, 10초 질문 약 **0.73원**, 최대 60초 약 4.4원; `whisper-1` 폴백 시 약 0.15원/초).
  - **스냅샷 사진 1장(Visual Triage):** `gpt-6-luna` (`reasoning_effort="none"`, `detail="low"` 고정) 입력 약 650토큰(`\$0.10/1M`) + JSON 출력 약 300토큰(`\$0.50/1M`) = `\$0.00022~0.00030` (**약 0.3–0.45원/장**).
  - **텍스트 RAG 1턴:** `text-embedding-3-large`(`\$0.13/1M`) + `gpt-6-luna` = `\$0.00040~0.00060` (**약 0.6~0.9원/턴**).
  - **무료(`₩0`) 구성요소:** 기기 내장 한국어 TTS(`flutter_tts`), 국립중앙의료원 응급실·AED OpenAPI(`B552657`), OpenStreetMap 지도 타일, 로컬 규칙 OOD 차단·모호 조건 되묻기.
  - **실제 1회 상담 총비용(RAG+TTS 포함):** 음성 10초 상담 **약 1.4–1.7원**, 사진 1장 상담 **약 1.0–1.3원**. 하루 100명(월 3,000명 · 9,000턴) 규모로 운영해도 **월 약 ₩12,000–15,000 (약 \$9–10)** 수준으로, 실시간 양방향 영상/음성(Realtime API) 대비 95% 이상 비용 절감 달성(`ADR-15` 전략 입증).
- **설계 결정 (`src/services/session_store.py`, `src/api/routes.py`, `src/api/admin_routes.py`, `admin_app/`):**
  1. SQLite `media_usage_events` 테이블을 신설해 `/voice/transcribe` 및 `/vision/analyze` 호출 시 원본 미디어는 절대 저장하지 않으면서 사용량(초/장)과 추정 USD 비용만 영속 기록.
  2. `GET /api/v1/admin/overview`에 `estimated_cost`(누적 원화·달러, 턴당 평균 비용, RAG/사진/음성/무료 경로별 세부분석, 기준 단가)를 포함.
  3. Flutter 관리자 콘솔(`admin_app`) `운영 현황` 화면에 **`누적 추정 API 비용`** KPI 카드 및 **`멀티모달 API 추정 비용 분석`** 상세 카드 추가.
- **검증 결과:**
  - `pytest tests -q`: **120 / 120 PASS (100%)** (`estimated_cost` API 검증 포함).
  - `cd admin_app && flutter analyze && flutter test`: **0 issues · PASS** (`₩7.0` KPI 및 비용 분석 카드 위젯 테스트 통과).
  - Flutter Web(`http://127.0.0.1:8081`) 및 Android Release APK(`응급처치 관리자`) 무선 설치(`am start`) 완료.

---

### ADR-34. 사용자 앱 전면 UI/UX 리디자인 — Design A(한국형 클린 네이티브) + Function C(적십자 패닉 액션 카드)
- **배경 및 디자이너 피드백:**
  - 외부 디자이너 리뷰에서 기존 환자용 Flutter 앱(`mobile/`)에 대해 3가지 핵심 개선 피드백이 도출됨:
    1. 전반적으로 글씨가 너무 작음
    2. 응급상황에서 쓰기에는 화면에 글씨가 너무 많음
    3. 테두리 박스 중첩과 개발자 지표 노출 등으로 인해 *"너무 AI가 만들어준 것 같다"*는 인상
  - 피드백 3번(AI 생성 인상 탈피)을 최우선으로 해결하면서 1·2번(큰 글씨·인지 부하 축소)을 동시에 개선하기 위해 **디자인 A(토스·닥터나우 한국형 클린 네이티브)**와 **기능 C(적십자 First Aid 패닉 모드 단계별 액션 카드)** 조합을 채택함.
- **설계 결정 (`mobile/lib/theme/first_aid_tokens.dart`, `mobile/lib/widgets/common_widgets.dart`, `mobile/lib/widgets/action_step_card.dart`, `mobile/lib/screens/*`, `mobile/lib/main.dart`):**
  1. **Design A — 한국형 클린 네이티브 디자인 시스템:**
     - 90% 뉴트럴 캔버스(`#F2F4F6` 쿨그레이 배경 + `#FFFFFF` 테두리 없는 라운드 시트 + `#191F28` 딥 차콜 본문)와 2가지 절제된 포인트 컬러(`#3182F6` 브랜드 블루, `#F04452` 119 시그널 레드)로 통일.
     - 박스 안의 박스(1px 회색 테두리 중첩) 제거 및 사용자 화면의 개발자·데모 용어(`질병관리청 25종 공식 근거`, `21ms 선표시`, `4.0s`, `서버 미저장`, `공식 디렉터리 폴백` 등) 전면 정리.
     - 통합 쿨그레이 캡슐 입력창(`MultimodalInputBar`), 플랫 순백 하단 내비게이션 바(`응급 처치 · 119 홈 · 응급실·AED`), 전반적인 한글 타이포 크기 상향(헤드라인 `24px`, 액션 단계 `17.5px Bold`, 본문 `14.5~15px`).
  2. **Function C — 적십자식 패닉 모드 단계별 액션 카드 (`ActionStepGuideCard`):**
     - `ParsedFirstAidGuide.parse()`로 LLM 응답 및 정형 프로토콜을 `핵심 요약` / `단계별 번호 지침` / `절대 하지 마세요`로 자동 구조화.
     - 기본 모드에서 **한 번에 1단계씩 큰 글씨(`17.5px Bold`)**와 진행 바, 대형 엄지 터치 `이전` / `다음 단계 →` 버튼, 현재 단계만 읽어주는 `이 단계 듣기` TTS 버튼을 제공하고, 상단 토글로 `전체 보기 (N단계)` 전환 지원.
     - `응급 처치` 챗봇 응답뿐 아니라 `119 홈`의 상황별 응급처치 바텀시트에도 동일하게 `ActionStepGuideCard`를 적용해 앱 전반의 행동 유도 일관성 확보.
- **검증 결과:**
  - `cd mobile && flutter analyze --no-pub`: **0 issues**.
  - `cd mobile && flutter test --no-pub`: **5 / 5 PASS** (스플래시, 3탭·지도 마커 클릭, 음성 PTT/TTS, 사진 Visual Triage, `ActionStepGuideCard` 1단계→2단계 전환 및 전체 보기 토글 검증).
  - Flutter Web(`http://127.0.0.1:8080`) 및 Android Release APK(`mobile/build/app/outputs/flutter-apk/app-release.apk`) 빌드 완료.

---

### ADR-35. 응급 가독성 극대화 — 전 화면 글자 크기 1.5배+ 확대 및 UI·AI 답변 텍스트 대폭 다이어트
- **배경 및 2차 디자이너 실기기 피드백:**
  - `ADR-34` 실기기 확인 후 디자인 방향성(Design A + Function C)은 긍정 평가를 받았으나, 실제 응급 패닉 상황을 가정한 추가 피드백 2건이 제시됨:
    1. 글자 크기를 **최소 1.5배 이상** 키워야 긴박한 순간에 한눈에 읽힘
    2. 화면 UI와 AI 답변 본문 모두 여전히 **글이 너무 많음**
- **설계 결정 (백엔드 프롬프트 + Flutter 프론트엔드 동시 개편):**
  1. **백엔드 AI 답변 초간결 지시 모드 (`src/rag/prompts.py`):**
     - `SYSTEM_GROUNDED_QA_PROMPT` 및 `USER_GROUNDED_QA_TEMPLATE`을 강화해 서론·배경 설명·중복 문장을 금지하고, `즉시 확인` **1문장(40자 이내)**, `단계별 응급처치` **3–4단계 각 1문장(40자 이내 명령형)**, `주의·금기` **2–3개 각 30자 이내**로 압축(단, `5cm`, `분당 100~120회`, `찬물 20분` 등 핵심 수치는 필수 보존).
  2. **전 화면 타이포그래피 1.5배+ 확대 (`mobile/lib/...`):**
     - 단계별 액션 카드 핵심 지시문 `17.5px → 25px Bold`, **`절대 금지` 경고 블록 `17.5px → 제목 21px Bold / 항목 22px Bold`**, `Pre-Chat` 헤드라인 `24px → 30px Bold`, 증상 타일 `14.5px → 20px Bold`, 헤더 `20px → 25px Bold`, 배지 `12.5px → 16.5px Bold`, 사용자 말풍선 `15px → 19px`, 입력창 `14.5px → 18px`, 하단 내비게이션 `11.5px → 14px Bold`, 버튼 높이 `56~60px`로 상향.
  3. **UI 불필요 텍스트·중복 요소 제거:**
     - `Pre-Chat`: 보조 설명 문단 및 증상 타일 서브텍스트 제거, 연령·기저질환을 단일 접이식 행으로 통합.
     - `Active Chat`: 119 레드 블록 내 중복 장문 문단 제거, 비-119 응답(화상 등) 포함 단계별 카드 상단의 잔여 요약문(`immediateNote`)을 기본 화면에서 제거(`전체` 탭 하단으로 이동), 사진 관찰 내부 박스를 박스 없는 1줄 텍스트(`사진 확인 · 핵심 소견`)로 대체, 후속 칩 2~4자 단축.
     - `119 홈`: 히어로 장문 설명·중복 레드플래그 가로 칩·하단 중복 요약 카드 제거, 큰 제목 타일 탭 시 즉시 `25px` 단계별 시트 실행.
     - `응급실·AED`: 하단 장문 AED 안내 배너 제거 및 병원명(`19.5px`)·거리(`17px`)·가용병상(`15px`) 확대.
- **검증 결과:**
  - `pytest tests -q`: **120 / 120 PASS (100%)**.
  - `cd mobile && flutter analyze --no-pub`: **0 issues**, `flutter test --no-pub`: **5 / 5 PASS** (420px 폭 오버플로우 0건).
  - FastAPI 서버 재기동 및 Android Release APK(`mobile/build/app/outputs/flutter-apk/app-release.apk`)·Flutter Web 재배포 완료.

---

### ADR-36. 실사용자 피드백 3종 해결 — 지도 안정화, 복합 위급 증상 검색 안전망, 로그인 없는 기기 내 상담 기록
- **배경 (주변 실사용자 피드백 3건):**
  1. `응급실·AED` 화면에서 스크롤·이동 시 지도가 종종 빈 회색 박스로 사라지는 문제
  2. `"숨을 쉬지 않아요, 피가 멈추지 않아요"`처럼 2개 위급 증상을 동시 입력하면 `protocols=0` → `llm_guard` 근거 부족(`refuse`)으로 응급처치를 안내하지 못하는 문제
  3. 이전에 물어본 질문·처치 내역을 다시 볼 수 있는 **상담 기록(로그)** 기능 요청(로그인 필요 여부 검토 포함)
- **설계 결정:**
  1. **지도 언마운트 방지 및 타일 서버 안정화 (`mobile/lib/screens/facilities_screen.dart`):**
     - `ListView`를 `SingleChildScrollView` + `Column` + `AutomaticKeepAliveClientMixin` + `GlobalKey`로 변경해 스크롤·탭 전환 시 `FlutterMap`이 메모리에서 해제되지 않도록 고정.
     - API 키가 필요 없는 무료 `tile.openstreetmap.org` + 무료 미러 `tile.openstreetmap.de` 폴백, `keepBuffer: 6`, 에러 타일 자동 회수, 타일 새로고침 버튼으로 안정화(CartoDB는 API KEY 워터마크 발생 확인 후 제외).
  2. **복합 위급 증상 프로토콜 매칭 & 다중 검색 안전망 (`data/raw/internal/emergency_protocols.json`, `src/rag/graph.py`):**
     - `RF-01`, `PROTO-CPR`, `PROTO-BLEEDING`에 구어체 트리거(`"숨을 쉬지 않"`, `"숨을 안 쉬"`, `"피가 멈추지"`, `"피가 안 멈"` 등) 보강.
     - 단일 턴에 프로토콜 2개 이상이 동시 매칭되면(`mt=standalone`) 각 상황별로 근거 청크를 보강 검색·병합(`max_evidence >= 6`)하고, `call_119=true` + 공식 프로토콜 매칭 상황에서 `llm_guard` 오거부를 막는 `protocol_safety_fallback` 안전망을 추가.
  3. **로그인 없는 기기 내 로컬 상담 기록 (`mobile/lib/services/history_store*.dart`, `mobile/lib/screens/chat_screen.dart`):**
     - 응급 앱의 진입 장벽을 없애고 `ADR-15`(민감 건강정보 서버 미저장)를 지키기 위해, 로그인 없이 기기 문서 디렉터리(`first_aid_chat_history_v1.json`)에만 최근 30개 텍스트 상담 세션을 저장(사진 원본 미저장, 오프라인 즉시 열람 가능).
     - `응급 처치` 헤더의 시계(`Icons.history_rounded`) 버튼으로 `최근 상담 기록` 시트를 열어 1탭 복원·개별 삭제·전체 삭제 지원.
- **검증 결과:**
  - `pytest tests -q`: **121 / 121 PASS (100%)** (`test_compound_apnea_and_bleeding_triggers_both_protocols` 추가) 및 라이브 FastAPI `"숨을 쉬지 않아요, 피가 멈추지 않아요"` → `route=rag`, `call_119=True` 정상 안내 확인.
  - `cd mobile && flutter analyze --no-pub`: **0 issues**, `flutter test --no-pub`: **6 / 6 PASS** (로컬 상담 기록 저장·복원·삭제 테스트 포함).

---

### ADR-37. 실전 응급 현장 강건성(오타·사투리·패닉·주변 소음) 및 상황별 예측 후속 증상 버튼
- **상태:** 구현 및 검증 완료
- **고민 배경:**
  - 실제 응급 현장은 조용한 환경에서의 표준어 입력이 아니라, **손 떨림으로 인한 오타·띄어쓰기 붕괴**, **지역 사투리 및 비표준 구어체**, **격양·단절된 패닉 발화**(`"어떡해 빨리 도와주세요!!"`), **도로·식당·지하철·흐르는 물소리 등 시끄러운 배경 소음** 속에서 사용될 가능성이 높음.
  - 기존 구조는 앞단 **1단계 규칙 트리아지(`0.02초 119 선표시` 및 프로토콜 매칭)**가 표준어 부분 문자열 일치에 의존해 오타·사투리 시 119 선표시 누락 또는 `protocols=0` 저하 위험이 존재했고, 답변 하단 후속 칩도 3개(`의식 없음 · 주의사항 · 응급실 →`)로 고정되어 있었음.
- **구현 내용 (5대 축 — 속도·비용 부담 최소화):**
  1. **0ms 오타·사투리 정규화 및 구어 트리거 보강 (`src/services/protocol_lookup.py`, `data/raw/internal/emergency_protocols.json`, 비용 `₩0` / `0ms`):**
     - `normalize_field_query()` / `_repair_common_typos()`로 패닉 상황의 흔한 한국어 오타(`숨안숴→숨안쉬`, `슴이안→숨이안`, `안멈쳐→안멈춰`, `걸렷→걸렸`, `화산입→화상입`, `심페→심폐`, `뇌졸증→뇌졸중`, `아나필락시수→아나필락시스`)와 지역 사투리(`까무라→까무러`, `쓰러지뿌→쓰러졌`, `막히뿌→막혔`, `째뿌→터뜨려`, `피가 마이/겁나/엄청→피가 많이`, `안 그쳐→안 멈춰`)를 0ms 규칙으로 표준화하고 검색 질의에도 반영.
     - `RF-03`, `RF-04`, `PROTO-CHOKING`, `PROTO-BLEEDING`, `PROTO-BURNS`, `PROTO-SYNCOPE`, `CLARIFY-COLLAPSE`에 사투리·구어 표현(`까무러`, `축 늘어`, `피가 철철/콸콸/줄줄`, `숨이 콱 막` 등)을 추가.
  2. **하드웨어 잡음 억제 & STT 도메인 힌트·환각 차단 (`mobile/lib/services/voice_service.dart`, `src/services/voice_transcriber.py`, 비용 `₩0`):**
     - `RecordConfig`에 `echoCancel: true`, `noiseSuppress: true`, `autoGain: true` 활성화.
     - `_FIRST_AID_STT_PROMPT`에 구어체 응급 발화(`숨을 안 쉬어요`, `피가 안 멈춰요`, `목에 걸렸어요`, `의식이 없어요`, `쓰러졌어요`) 보강 및 `is_noise_or_hallucination()`으로 소음 환경 대표 Whisper 환각 문구(`시청해주셔서 감사합니다`, `MBC 뉴스`, `구독과 좋아요`, `Thank you for watching` 등)와 1음절 잡음을 `422`로 차단해 재발화·증상 버튼 터치를 안내.
  3. **조건부 경량 LLM 사투리·자모 깨짐 표준화 폴백 (`src/rag/graph.py`, 정상 입력 `0ms`):**
     - `protocols == 0`, `red_flags == 0`, 비-OOD, 비-비유 OOD이면서 `needs_llm_dialect_normalization()`이 희귀 사투리·자모 깨짐(`ㄱㅏㅅㅡㅁ` 등)을 감지한 경우에만 경량 LLM JSON 정규화를 1회 실행 후 트리아지·검색 재실행(`norm_llm(repaired=True)` 기록, 비유 OOD 20종 방어 100% 유지).
  4. **패닉 전용 구제 UX (`src/services/protocol_lookup.py`, `mobile/lib/screens/chat_screen.dart`, 비용 `₩0`):**
     - `detect_panic_without_symptom()`으로 증상 단어 없는 패닉 발화(`"어떡해 빨리 도와주세요!!"`, `"큰일났어요!!"`) 감지 시 거절 대신 `call_119=True` + 6대 핵심 증상 원터치 구제 버튼(`의식·반응 없음`, `숨을 안 쉬어요`, `목에 뭐가 걸림`, `피가 안 멈춰요`, `숨쉬기 힘듦·부종`, `화상·외상`)을 즉시 제시(단, `"시험 망쳐서 살려줘"` 등 비유적 OOD는 절대 구제로 오분류되지 않도록 보호).
  5. **상황별 예측 후속 증상 버튼 (`src/rag/schemas.py`, `src/services/protocol_lookup.py`, `mobile/lib/models/models.dart`, `mobile/lib/services/history_store.dart`, `mobile/lib/screens/chat_screen.dart`, 비용 `₩0` / `0ms`):**
     - `QAResponse.suggested_followups`를 `build_suggested_followups(detected_situations)`로 동적 생성(단일 상황 최대 4개, 복합 증상은 상위 2개 상황 각 2개씩 조합, 패닉 구제 6개, OOD 0개)하고 기기 로컬 상담 기록에도 보존.
     - 최신 답변 하단에 `"지금 추가로 보이는 증상이 있나요?"` 헤더와 함께 상황별 1탭 예측 버튼(위급 증상은 레드 소프트, 일반 확인은 화이트, `응급실 →` 블루)을 동적 렌더링.
- **검증 결과:**
  - `pytest tests -q`: **153 / 153 PASS (100%)** (`tests/test_field_robustness.py` 32건 신규 추가 — 오타 8종, 사투리 5종, 패닉 구제 3종, 비유 OOD 비오분류 4종, 조건부 LLM 사투리 폴백, STT 소음 환각 차단 10종, 단일·복합 상황별 예측 후속 버튼 검증).
  - 라이브 FastAPI 스모크 테스트(`http://192.168.0.28:8000/api/v1/chat`): `"숨안숴여 피가안멈쳐"` → `['bleeding', 'cpr']` + `call_119=True` + 복합 후속 버튼 4개, `"아부지가 까무러쳐부렀어"` → `15.1ms` `['syncope']` + 4개 상태 버튼, `"어떡해 어떡해 빨리 도와주세요!!"` → `27.0ms` `['panic_rescue']` + `call_119=True` + 6대 구제 버튼 확인.
  - `cd mobile && flutter analyze --no-pub`: **0 issues**, `flutter test --no-pub`: **7 / 7 PASS** (상황별 예측 후속 증상 버튼 렌더링 및 1탭 전송 테스트 포함).

---

### ADR-38. 멀티턴 119 배너 반복 노출 축소(하이브리드 C안) 및 후속 턴 TTS 서두 정리
- **배경:**
  - 이미 앞선 턴에서 119 신고가 발동된 세션에서 후속 질문(`AED 도착했어요`, `가슴압박 깊이` 등)을 이어갈 때마다 대형 빨간 `지금 바로 119 전화 연결` 블록과 TTS 서두(`"긴급 안내입니다. 지금 즉시 119에 신고하세요."`)가 매 턴 반복되어 정작 중요한 다음 처치 카드가 아래로 밀리고 청각 피로가 발생함.
- **설계 결정 (하이브리드 C안 — 백엔드 안전 판정은 100% 유지, UI·TTS 표현 계층에서만 제어):**
  1. **최초 119 발동 턴 (`full_119_banner_0`):** 대형 빨간 `지금 바로 119 전화 연결` 블록 + 하단 보조 버튼 **`이미 119에 신고했어요`** 제공.
  2. **119 신고 완료 상태 (`compact_119_reported_bar_*`):** 사용자가 `119 전화 연결`, 상단 헤더 `119` 버튼, 또는 `이미 119에 신고했어요`/`신고함`을 탭하면 세션 상태 `_hasReported119 = true`로 전환되어, 모든 119 턴이 차분한 1줄 상태바(**`✓ 119 신고됨 · 구급대 대기 중 · 다시 전화`**)로 축소됨.
  3. **미신고 후속 119 턴 (`compact_119_reminder_bar_*`):** 신고 버튼을 누르지 않은 채 후속 턴을 이어가도 대형 블록을 반복하지 않고 1줄 빨간 슬림 리마인더(**`아직 119 신고 전이라면 → 바로 전화`** + `신고함`)만 표시해 액션 카드를 화면 최상단에 유지.
  4. **후속 턴 TTS 서두 정리 (`mobile/lib/services/voice_service.dart`, `chat_screen.dart`):** 세션 최초 미신고 119 턴에서만 긴급 119 서두를 읽고, 이미 신고되었거나 후속 119 턴에서는 반복되는 119 안내 서두를 자동 생략(`skipRepeated119Lead: true`)해 바로 실제 처치 단계부터 읽어줌.
- **검증 결과:**
  - `cd mobile && flutter analyze --no-pub`: **0 issues**, `flutter test --no-pub`: **8 / 8 PASS** (`Hybrid Option C deduplicates repeated 119 banners and skips repeated 119 TTS lead` 신규 추가).

---

### ADR-39. 후속 예측 증상 버튼 25종 프로토콜 전면 구체화 및 멀티턴 세부 단계 분기
- **배경:**
  - `ADR-37` 초기 버전의 후속 버튼이 일부 대표 상황(17종)의 고정 3~4개 목록에 머물러 있어, 후속 턴에서 같은 버튼이 반복되거나 `코피·온열·한랭·안외상·치아외상·소아 발열` 등에서 일반 기본 버튼으로 떨어지는 한계가 있었음.
- **구현 내용:**
  1. **25종 공식 프로토콜 100% 구체 버튼 완비 (`src/services/protocol_lookup.py`):** 전 프로토콜별 구체 증상·처치·금기 확인 버튼 및 `category` (`worsen` / `action` / `caution`) 부여.
  2. **현재 턴 세부 단계(Sub-Stage) 자동 분기 + 이미 물어본 버튼 자동 제외 (`protocol_lookup.py`, `graph.py`):**
     - `AED 도착` → `AED 패드 붙이는 위치 · 몸에 물기·땀이 있어요 · 전기충격 직후 바로 할 일 · 호흡이 돌아왔어요`
     - `호흡 회복` → `회복 자세 취하는 방법 · 구토를 하려고 해요 · 다시 숨을 안 쉬어요! · 물·음료 마셔도 되나요?`
     - `영아 기도폐쇄` / `에피네프린 주사` / `화상 물집` / `거즈 피 배어나옴` 각각 다음 순간의 구체 판단 버튼으로 자동 진화하며, 최근 사용자 질문과 중복되는 버튼은 제외.
  3. **Flutter 카테고리별 아이콘·색상 구분 (`models.dart`, `chat_screen.dart`):** 위급 악화(빨강 + 경고 아이콘), 구체 처치(화이트 + 파란 의료 아이콘), 금기·판단 확인(웜 앰버 + 물음표 아이콘)으로 1초 시각 식별 강화.
- **검증 결과:**
  - `pytest tests -q`: **154 / 154 PASS (100%)** (`test_substage_followup_progression_and_already_asked_deduplication` 추가).
  - `cd mobile && flutter analyze --no-pub`: **0 issues**, `flutter test --no-pub`: **8 / 8 PASS**.

---

### ADR-40. 후속 버튼 대형화(18.5px), 동일 응급 에피소드 Sticky 119 유지, 독립 새 주제 119 배너 자동 리셋
- **배경 (실기기 테스트 피드백 3건):**
  1. 답변 하단 예측 증상 버튼 글씨(`15.5px`)가 응급 상황에서 한눈에 읽기에는 다소 작음.
  2. 이미 레드플래그(`critical_119`)가 선언된 세션에서 후속 질문(`지혈 후 소독법`, `회복 자세` 등)을 하면 해당 문장만 단독 판정되어 로그·배지가 갑자기 `신속 처치(urgent)`·`일반 안내(standard)`로 내려가는 부자연스러움 발생.
  3. 반대로 같은 세션 안에서 완전히 새로운 독립 위급 주제(예: `출혈` → `독극물 섭취`)가 들어왔을 때는 새 레드플래그에 맞춰 대형 `119 전화 연결` 버튼이 다시 떠야 함.
- **구현 내용:**
  1. **후속 버튼 대형화 (`mobile/lib/screens/chat_screen.dart`):** 버튼 글씨 `15.5px → 18.5px Bold`, 아이콘 `20px`, 패딩(`16×13`), 헤더 `17px Bold`로 확대.
  2. **동일 응급 에피소드 Sticky 119 (`src/services/session_store.py`, `src/rag/graph.py`, `src/rag/schemas.py`):**
     - `SessionStore.get_chat_history()`에 직전 턴의 `emergency_level`, `call_119`, `detected_situations`를 포함.
     - 직전 유효 턴이 `critical_119`이고 현재 턴이 같은 응급 상황의 후속 질문이면 `critical_119` 등급과 상황 컨텍스트를 유지(`sticky_119(inherited=True)`).
     - 직전 상황과 겹치지 않는 완전히 새로운 독립 주제(`is_new_disjoint_topic`)가 들어오면 이전 `critical_119`를 상속하지 않고 새 주제 기준으로 새로 트리아지.
  3. **에피소드별 119 배너·TTS 자동 리셋 (`mobile/lib/screens/chat_screen.dart`):**
     - 단일 `_hasReported119` 대신 `_episodeStartForTurn(turnIndex)` + `Set<int> _reported119Episodes`로 에피소드 경계를 추적해, 이전 119 에피소드에서 이미 신고 완료를 눌렀더라도 완전히 새로운 독립 주제에서 레드플래그가 선언되면 대형 119 전화 연결 버튼과 119 TTS 서두를 새로 표시.
- **검증 결과:**
  - `pytest tests -q`: **155 / 155 PASS (100%)** (`test_sticky_119_preserves_critical_level_on_same_topic_and_resets_on_new_topic` 추가).
  - `cd mobile && flutter analyze --no-pub`: **0 issues**, `flutter test --no-pub`: **9 / 9 PASS** (`New disjoint red-flag topic pops up fresh full 119 banner even after prior episode reported` 추가).

---

### ADR-41. 화학·전기·광범위 화상 레드플래그(`RF-13`) 신설 및 되묻기(`clarify`) 스와이프 카드 제외
- **배경 (실기기 테스트 및 서버 로그 확인):**
  1. 손 화상 사진 상담 직후 `"이거 화학약품 쏟고나서 이렇게 됐어"` 입력 시, `red_flag_rules`에 화학·전기·광범위 화상 전용 규칙이 없고 지시어(`이거`, `이렇게`) 후속 병합도 누락되어 `protocols=0` → `일반 응급 안내(standard)`로 떨어지는 문제가 확인됨(손·얼굴 소범위 화상은 KDCA 기준대로 `urgent` 유지).
  2. 되묻기(`clarify`) 응답의 번호 매긴 확인 질문(`1. 영아인가요... / 2. 의식이 있나요...`)이 `ParsedFirstAidGuide`에 의해 단계별 처치 카드(`1 / 2`)로 변환되는 부자연스러움이 확인됨.
- **구현 내용:**
  1. **`RF-13` 신설 및 지시어 후속 병합 (`data/raw/internal/emergency_protocols.json`, `src/rag/graph.py`):**
     - `RF-13`(화학 화상·전기 화상·광범위 화상) 추가 및 `PROTO-BURNS` 키워드(`화학약품`, `염산`, `황산`, `감전`) 보강(단, 안외상과 구분하기 위해 `exclude_if_contains: ["눈에", "안구"]` 적용).
     - `_FOLLOWUP_CONTINUATION_CUES`에 지시어 원인 설명 표현(`이거`, `이게`, `이렇게`, `쏟고`, `묻고`, `때문에`) 추가.
  2. **되묻기 일반 안내 문장 렌더링 및 초간결 2줄 압축 (`mobile/lib/screens/chat_screen.dart`, `data/raw/internal/emergency_protocols.json`, `src/services/protocol_lookup.py`):**
     - `canUseActionCard` 조건에 `!(resp?.needsClarification ?? false)`를 추가해 되묻기 응답은 단계별 스와이프 카드 대신 일반 안내 문장 + 하단 대형 선택 버튼으로 표시.
     - `CLARIFY-CHOKING`, `CLARIFY-COLLAPSE`, `CLARIFY-BURN`, `PANIC-RESCUE` 문구를 핵심 질문 1줄 + 안전 기준 1줄(패닉 구제는 1줄)로 압축해 가독성을 극대화.
- **검증 결과:**
  - `pytest tests -q`: **156 / 156 PASS (100%)** (`test_chemical_electrical_extensive_burns_trigger_rf13_while_small_hand_burn_stays_urgent` 추가).
  - `cd mobile && flutter analyze --no-pub`: **0 issues**, `flutter test --no-pub`: **10 / 10 PASS** (`Clarification response renders as clean text instead of swipeable ActionStepGuideCard` 추가).

---

### ADR-42. 전체 25종 프로토콜 전수 검토 기반 되묻기 11종 확대 (총 14종)
- **배경:**
  - 기존 되묻기는 3종(기도폐쇄·쓰러짐·화상)뿐이었으나, 전체 25종 프로토콜 중 1초가 급한 즉시 119 직행 항목(8종)과 단일 처치 항목(3종)을 제외한 나머지 **11종**도 핵심 조건 1가지(의식·이물질·원인·연령·흡입기 유무)에 따라 처치가 정반대로 갈림.
- **구현 내용 (`data/raw/internal/emergency_protocols.json`, `src/services/protocol_lookup.py`, `src/rag/graph.py`):**
  - 11종 초간결 2줄 되묻기 규칙 추가: `CLARIFY-HYPOGLYCEMIA`(저혈당), `CLARIFY-EYE-TRAUMA`(안외상), `CLARIFY-HEAT-ILLNESS`(온열질환), `CLARIFY-PEDIATRIC-FEVER`(소아 발열), `CLARIFY-BITES-STINGS`(동물·곤충 물림), `CLARIFY-BLEEDING`(단순 출혈·상처), `CLARIFY-FRACTURE`(골절), `CLARIFY-HEAD-TRAUMA`(두부외상), `CLARIFY-COLD-INJURY`(한랭손상), `CLARIFY-DENTAL-TRAUMA`(치아외상), `CLARIFY-ASTHMA`(천식 발작).
  - `assess_triage()`에서 되묻기 매칭 시 해당 `situation`을 `detected_situations`에 자동 포함해 하단 대형 1탭 선택 버튼과 즉시 연동되도록 보장.
  - 모든 규칙에 `skip_if_contains`를 정교화해 방법 질문이나 핵심 조건이 이미 포함된 질문에는 불필요한 되묻기가 발생하지 않도록 보호(`"벌"`→`"벌에"/"말벌"/"꿀벌"`, `"개"`→`"개에"/"강아지"` 등 1음절 오매칭 방지).
- **검증 결과:**
  - `pytest tests -q`: **175 / 175 PASS (100%)** (신규 11종 되묻기 + 8종 비과잉 되묻기 검증 19건 추가).

---

### ADR-43. 40개 라이브 응급의학 임상 정확성 시뮬레이션 및 7대 정밀도 보완
- **배경:**
  - 응급의학 앱으로서 전체 25종 공식 프로토콜의 핵심 수치·119 판정·절대 금기·출처와 오타·사투리·패닉·복합응급·멀티턴·경계 안전을 실제 가동 서버(`gpt-6-luna` + ChromaDB)에서 End-to-End로 전수 시뮬레이션(`scripts/run_clinical_simulation.py`)함.
- **1차 시뮬레이션(37/40, 92.5%)에서 발굴·즉시 수정한 7대 정밀도 결함 (`data/raw/internal/emergency_protocols.json`):**
  1. `머리를 부딪히고 구토` → `RF-10`에 `co_triggers` (`["머리","구토"]` 등) 보강으로 조사 변형 누락 해소.
  2. `저혈당` 되묻기 후 `의식이 흐리고 삼키질 못해요` → `RF-11`에 `co_triggers` (`["저혈당","의식 흐"]`, `["저혈당","삼키질"]` 등) 보강.
  3. `개방성 골절(뼈 노출)`·`열사병 의식 흐림` → `RF-14` 신설 및 `RF-02` 보강으로 즉시 119(`critical_119`) 격상.
  4. `세제·화학 약품이 눈에 들어갔어요` → `RF-09`에 화학물질 안외상 `co_triggers` 추가 + `PROTO-BURNS`/`PROTO-POISONING`에 `exclude_if_contains: ["눈에", "안구"]`로 `eye_trauma` 100% 순도 확보.
  5. `생후 8개월 아기가 음식물이...` → `PROTO-BITES` `["개","물"]` 오매칭을 `["개에","물"]`, `["강아지","물"]`로 정밀화.
  6. `천식 발작` → `PROTO-SEIZURE` `exclude_if_contains: ["천식 발작", "공황 발작"]`으로 경련 오매칭 차단.
  7. `벌에 쏘이고 얼굴과 입술이 부었어요` → `PROTO-ANAPHYLAXIS` `["입술","부"]`, `["얼굴","부"]` 보강(손등 국소 붓기 `call_119=False` 회귀 검증 유지).
- **최종 검증 결과:**
  - `pytest tests -q`: **175 / 175 PASS (100%)**
  - `python scripts/run_clinical_simulation.py`: **40 / 40 PASS (100.0%, 129.8s)** (`data/processed/clinical_simulation_summary.json` 저장)
  - `cd mobile && flutter analyze --no-pub && flutter test --no-pub`: **0 issues · 10 / 10 PASS**
