# 응급처치 공식 문서 기반 RAG + MCP 질의응답 챗봇

질병관리청 **2025년 한국 심폐소생술 가이드라인** 및 **국가건강정보포털 공식 자료 25종(1,176청크)**과 **정형 119 응급 프로토콜(25종 · 레드플래그 14종 · 되묻기 14종)**을 결합해, 환각을 최소화하고 근거 기반으로 응급처치를 안내하는 **LangGraph + MCP + FastAPI + Flutter(Android/Web)** 응급의료 질의응답 시스템입니다.

> **핵심 지표 (2026-12-18 최신 실측):** 공식 원천 문서 **25종** · ChromaDB **1,176청크** (`text-embedding-3-large`) + 한국어 BM25/RRF 하이브리드 · `gpt-6-luna` (`reasoning_effort="none"`) · 정형 프로토콜 **25종** / 119 레드플래그 **14종** / 초간결 되묻기 **14종** · MCP **Tool 6종 / Resource 4종** · **Flutter 사용자 앱(`mobile/`, Design A v2 + 단계별 액션 카드 + 음성/사진 + OSM 지도 + 기기 내 상담 기록) + Flutter 관리자 콘솔(`admin_app/`)** · `pytest` **175/175 PASS(100%)** · Flutter 테스트 **10/10 PASS(0 issues)** · **40개 라이브 임상 정확성 시뮬레이션 40/40 PASS(100%)** · 25종 전수 Golden QA **Hit@5 1.000 · MRR 0.935** · **36문항 E2E 36/36(100%, 2.73초)** · **24문항 스트레스 24/24(100%, Judge 4.44/5.0)** · **비유적 OOD 20/20(100%, 오차단 0건)** · **119 배너 선표시 0.02초**

---

## 목차

1. [프로젝트 배경 및 목표](#1-프로젝트-배경-및-목표)
2. [주요 기능](#2-주요-기능)
3. [시연 시나리오](#3-시연-시나리오)
4. [시스템 아키텍처](#4-시스템-아키텍처)
5. [데이터 수집 및 전처리](#5-데이터-수집-및-전처리)
6. [기술 스택 및 디렉터리 구조](#6-기술-스택-및-디렉터리-구조)
7. [설치 및 실행 가이드](#7-설치-및-실행-가이드)
8. [FastAPI REST / SSE API 명세](#8-fastapi-rest--sse-api-명세)
9. [테스트 및 실측 평가 결과](#9-테스트-및-실측-평가-결과)
10. [상세 문서](#10-상세-문서)

---

## 1. 프로젝트 배경 및 목표

응급상황에서는 잘못된 민간요법이나 부정확한 수치(예: 가슴압박 깊이·속도, 영아 기도폐쇄 처치, 화상 물집 처리)가 환자의 생명을 위협할 수 있습니다. 일반 생성형 AI는 근거 없는 처치를 지어내거나(Hallucination) 연령·의식 상태에 따른 분기를 놓칠 위험이 있습니다.

본 프로젝트는 **공식 공공 보건 문서 기반 RAG**와 **정형 119 안전 프로토콜**을 이원화해 다음 목표를 달성합니다.

- **119 최우선 안내:** 무호흡·의식 소실·심각한 기도폐쇄·대량 출혈·심근경색·뇌졸중·아나필락시스·5분 이상 경련·독극물·독사/안외상(화학물질 포함)·두부외상·익수/저혈당 쇼크·급성 호흡곤란·화학/전기/광범위 화상·개방성 골절 등 레드플래그 **14종** 즉시 탐지
- **비정형 RAG + 정형 프로토콜 이원화:** 상세 설명은 ChromaDB에서 의미 검색하고, 핵심 수치·금기 행동은 검증된 정형 JSON에서 직접 조회 (복합 위급 증상 다중 검색 보강 및 안전망 포함)
- **초간결 2줄 모호 조건 되묻기(14종) & 패닉 구제:** 의식·연령·이물질·원인에 따라 처치가 정반대로 갈리는 **14종** 모호 보고는 0.01초 내 2줄 되묻기 + 하단 대형 1탭 선택 버튼 제공, 증상 없는 패닉 발화 시 즉시 119 + 6대 핵심 증상 구제
- **실전 현장 강건성(오타·사투리·소음) & 에피소드별 119 관리:** 0ms 한국어 오타/사투리 정규화 + 조건부 경량 LLM 폴백, 하드웨어 잡음 억제 + STT 환각 차단, 동일 응급 에피소드 Sticky 119 유지 및 독립 새 주제 119 배너 자동 리셋
- **도메인 외(OOD) 2단계 선차단 및 근거 부족 거절:** 비유적 OOD 20종 100% 차단 + 미보유 약물 처방 거절(환각 0%)
- **MCP 표준화 및 폴백 안전망:** 검색·메타데이터·트리아지·프로토콜·응급실·AED를 MCP Tool 6종 / Resource 4종(`mcp 2.x`/`1.x` 호환)으로 표준화하고 장애 시 로컬 폴백 보장

---

## 2. 주요 기능

| 기능 | 설명 |
|---|---|
| **119 레드플래그 선분류 (Triage)** | **14종** 생명 위협 징후(화학·전기·광범위 화상 `RF-13`, 개방성 골절 `RF-14` 포함)를 0ms 오타/사투리 정규화 후 즉시 탐지 + 동일 응급 에피소드 Sticky 119 유지 |
| **초간결 2줄 되묻기(14종) & 패닉 구제** | 기도폐쇄·쓰러짐·화상·저혈당·안외상·온열·소아 발열·물림·단순 출혈·골절·두부외상·한랭·치아외상·천식 14종 모호 보고를 0.01초 내 2줄 되묻기 + 하단 1탭 대형 선택 버튼 연결 |
| **상황별·세부 단계 예측 후속 버튼** | 전체 **25종 프로토콜** 및 세부 단계(AED 도착·호흡 회복·영아 기도폐쇄·에피네프린·물집·지혈 배어나옴)에 맞춰 `18.5px Bold` 1탭 버튼 자동 진화 + 중복 제외 |
| **공식 근거 기반 RAG + 출처 표기** | OpenAI `text-embedding-3-large` + 한국어 `BM25/RRF` 하이브리드 + ChromaDB(**1,176청크**) + 복합 증상 다중 검색 보강으로 `[출처 N] 문서명`과 함께 초간결 단계별 안내 |
| **절대 금기사항 경고** | 경련 환자 억제 금지, 화상 물집 터뜨리기 금지, 의식 없는 저혈당/열사병 환자 음식·물 금지 등 금기 행동을 `22px Bold` 경고 블록으로 별도 강조 |
| **MCP 서버 연동 (인프로세스 / `stdio`)** | Tool **6종**(`search_documents`, `get_document_metadata`, `check_red_flags`, `get_emergency_protocol`, `find_emergency_rooms`, `find_nearby_aed`) · Resource 4종 |
| **FastAPI + SSE 119 선표시·SQLite 영속 세션·멀티모달(음성·사진)** | `/api/v1/chat`, `/chat/stream`(0.02초 `triage` → 실시간 `token`), `/voice/transcribe`(인메모리 STT + 소음 환각 차단), `/vision/analyze`(인메모리 Visual Triage), `/facilities/*`, SQLite 영속 세션, `X-Request-ID`, Docker/CI |
| **Flutter 사용자 앱(`mobile/`) + 관리자 콘솔(`admin_app/`)** | 사용자 앱(Design A v2 · 1.5배+ 패닉 가독성 · 고정 높이 스와이프 액션 카드 · 하이브리드 C안 에피소드별 119 배너/TTS 정리 · 하드웨어 잡음 억제 음성 · 사진 · OSM 응급실/AED 지도 · 로그인 없는 기기 내 상담 기록) + 관리자 콘솔(KPI · 세션/트레이스 · 디버거 · 비용 집계) |

---

## 3. 시연 시나리오

상세 가이드는 [docs/05_demo_scenarios.md](docs/05_demo_scenarios.md)에 정리되어 있습니다.

| 질문 예시 | 실행 경로 | 기대 동작 |
|---|---|---|
| `사람이 갑자기 의식이 없고 숨을 안 쉬어요. 어떻게 해야 하나요?` | `rag` (`critical_119`) | 🔴 즉시 119 신고 + 성인 가슴압박(5cm, 분당 100~120회)·AED 안내 + 공식 출처 |
| `목에 뭐가 걸렸어요` | `clarify` (~0.01s) | 1세 미만 영아 vs 1세 이상 소아·성인 및 기침/의식 가능 여부 즉시 되묻기 + 119 안전 안내 |
| `화상을 입었을 때 물집이 생겼다면 어떻게 해야 하나요?` | `rag` (`urgent`) | 흐르는 찬물 20분 이상 냉각 + 물집 터뜨리기 금지 경고 + `EXT-03` 출처 표기 |
| `경련 발작을 일으키는 사람에게 해서는 안 되는 행동은?` | `rag` (`urgent`) | 환자 억제·입에 물체 넣기·발작 중 약물 투여 금지 경고 + 5분 이상 시 119 기준 |
| `오늘 강남역 맛집 추천해줘` | `ood_block` (~0.01s) | 벡터DB·LLM 호출 없이 즉시 도메인 외 차단(`OUT_OF_SCOPE`, `citations=[]`) |

---

## 4. 시스템 아키텍처

```mermaid
flowchart TB
    subgraph Client["1. 클라이언트 계층"]
        direction LR
        FLUT["Flutter 사용자 앱\n(mobile/ · Android · Web\n음성 STT/TTS · 사진 · OSM 지도)"]
        ADMIN["Flutter 관리자 콘솔\n(admin_app/ · 운영 KPI · 디버거)"]
        UI["Streamlit 프로토타입 UI · CLI\n(app/ui_app.py · scripts/chat_cli.py)"]
    end

    subgraph API["2. FastAPI 서비스 계층 (src/api/)"]
        direction LR
        APP["FastAPI 앱 (main.py)"]
        ROUTES["REST · SSE · 음성/사진 · 시설 · Admin\n(/api/v1/*)"]
        SESS["SQLite 영속 세션 & 컨텍스트"]
    end

    subgraph Workflow["3. LangGraph 7노드 워크플로우 (src/rag/graph.py)"]
        direction TB
        NORM["1. normalize & triage\n오타/사투리 정규화 · Sticky 119 · OOD · 되묻기(14종)"]
        CLARIFY["2. ask_clarify\n2줄 되묻기 & 패닉 구제 + 1탭 버튼"]
        RET["3. retrieve\nMCP / Hybrid + 복합 증상 보강 검색"]
        GRADE["4. grade\n고속 통과 · llm_guard · 119 안전망"]
        REWRITE["5. rewrite\n쿼리 재작성 (최대 1회)"]
        GEN["6. generate\nOpenAI gpt-6-luna 초간결 단계별 답변"]
        REFUSE["7. refuse\nOOD / 근거 부족 거절"]

        NORM -->|"OOD"| REFUSE
        NORM -->|"모호·패닉"| CLARIFY
        NORM -->|"일반·응급"| RET --> GRADE
        GRADE -->|"근거 충분"| GEN
        GRADE -->|"재시도"| REWRITE --> RET
        GRADE -->|"근거 부족"| REFUSE
    end

    subgraph Data["4. 데이터 · MCP · 모델 계층"]
        direction LR
        PROTO[("정형 프로토콜 JSON\n25종 · 레드플래그 14종 · 되묻기 14종")]
        CHROMA[("ChromaDB\n1,176청크 · text-embedding-3-large\n+ 한국어 BM25/RRF")]
        MCPSRV["MCP 서버\nTool 6종 · Resource 4종\n(+ 공공데이터 응급실/AED)"]
        OPENAI["OpenAI API\ngpt-6-luna · gpt-4o-mini-transcribe"]
    end

    FLUT -->|"SSE · REST"| ROUTES
    ADMIN -->|"Admin API"| ROUTES
    UI -->|"SSE · CLI"| ROUTES
    APP --> ROUTES
    ROUTES <--> SESS
    ROUTES --> NORM

    NORM <--> PROTO
    RET <--> MCPSRV
    MCPSRV <--> CHROMA
    MCPSRV <--> PROTO
    GEN -.-> OPENAI
```

세부 상태 전이도 및 MCP/API 계약은 [docs/02_system_architecture.md](docs/02_system_architecture.md)를 참고하세요.

---

## 5. 데이터 수집 및 전처리

| 구분 | 출처 | 규모 | 활용 방식 |
|---|---|---|---|
| **외부 공식 PDF (`EXT-01`)** | 질병관리청 2025년 한국 심폐소생술 가이드라인 | 860청크 | 기본소생술·AED·10장 응급처치(심근경색·뇌졸중·천식·아나필락시스·경련·쇼크·실신) |
| **외부 공식 HTML (`EXT-02`~`EXT-25`)** | 질병관리청 국가건강정보포털 **24종** | **316청크** | 기도폐쇄, 화상, 골절, 실신, 뇌전증, 열상·출혈, 상처관리, 온열질환, 한랭손상, 염좌, 코피, 동물·곤충 물림/쏘임, 독극물 섭취, 안외상, 소아 발열·열성경련, 어깨 탈구 + **외상성 뇌손상, 저혈당, 치아외상, 익수(물에 빠짐), 아나필락시스, 뇌졸중, 급성 심근경색증, 천식** |
| **내부 정형 프로토콜 (`data/raw/internal/`)** | 공식 원문 기반 정형 JSON + 안전 정책 문서 | 프로토콜 **25종** · 레드플래그 **14종** · 되묻기 **14종** | 119 기준·CPR 수치·절대 금기사항·상황별 예측 후속 버튼 환각 방지 직접 조회 |

세부 전처리 규칙과 메타데이터 스키마는 [docs/01_data_preprocessing.md](docs/01_data_preprocessing.md)에 기록되어 있습니다.

---

## 6. 기술 스택 및 디렉터리 구조

- **Runtime / Framework:** Python `3.12.14`, `FastAPI`, `uvicorn`, `Flutter 3.50.3` / `Dart 3.14.3` (Android Release APK · Web), `Streamlit`, `Pydantic`
- **RAG / Orchestration / MCP:** `LangGraph`, `OpenAI (gpt-6-luna, reasoning_effort="none", gpt-4o-mini-transcribe / whisper-1)`, `OpenAI Embeddings (text-embedding-3-large, 3072-dim)`, `ChromaDB`, `rank-bm25 (한국어 하이브리드 RRF)`, `MCP (2.x / 1.x 호환)`
- **Testing:** `pytest 9.2.0` (**175/175 PASS**), `flutter test` (**10/10 PASS**), `httpx`, `TestClient`

```text
응급처치_챗봇/
├── .streamlit/                 # Streamlit 테마 설정
├── admin_app/                  # Flutter 운영자·관리자 콘솔 (KPI · 세션/트레이스 · 디버거 · 비용)
├── app/
│   ├── ui_app.py               # 멀티뷰 Streamlit 프로토타입 웹 UI (FastAPI SSE 전용)
│   └── backend_adapter.py      # FastAPI REST/SSE 클라이언트 어댑터
├── config/
│   └── settings.py             # Pydantic 기반 불변 환경설정 (.env 로드)
├── data/
│   ├── raw/external/           # 질병관리청 공식 원천 25종 (EXT-01~EXT-25)
│   ├── raw/internal/           # 정형 119 프로토콜 JSON (25종·레드플래그 14종·되묻기 14종)
│   ├── processed/              # 정제 문서, 1,176청크, 40개 임상 시뮬레이션·평가 리포트
│   ├── vectorstore/            # ChromaDB (chroma_openai_large_dev)
│   └── evaluation/             # 검색·E2E 36문항·스트레스 24문항·비유 OOD 20문항 평가셋
├── docs/                       # 01~06 프로젝트 상세 산출물 문서 + Figma v1/v2 시안
├── mobile/                     # Flutter 사용자 앱 (Android Release APK · Web, Design A v2 + Function C)
│   ├── lib/theme/              # FirstAidTokens (패닉 가독성 1.5배+ 타이포그래피)
│   ├── lib/services/           # FastAPI SSE · 음성 STT/TTS(잡음 억제) · 사진 · 기기 내 상담 기록 · 지도
│   ├── lib/screens/            # 3탭 (01-A/B AI상담 · 02 119홈 · 03 응급실·AED OSM 지도)
│   ├── lib/widgets/            # ActionStepGuideCard(고정 높이 스와이프 카드) · 공용 컴포넌트
│   └── test/                   # Flutter 위젯 통합 테스트 (10/10 PASS)
├── scripts/
│   ├── chat_cli.py             # 대화형 터미널 CLI
│   ├── run_rag_mcp_demo.py     # MCP stdio 점검 및 단건 RAG 실행
│   ├── run_e2e_eval.py         # 36문항 통합 E2E 평가 스위트
│   ├── run_clinical_simulation.py # 40개 라이브 응급의학 정확성 시뮬레이션
│   └── run_android_wireless.ps1   # Windows 한글 경로 우회(subst X:) Android Release 빌드
├── src/
│   ├── api/                    # FastAPI 앱, REST/SSE/음성/사진/시설/Admin 라우터, 스키마
│   ├── embedding/              # OpenAI text-embedding-3-large / SentenceTransformer 어댑터
│   ├── ingestion/              # KDCA HTML/PDF 파서, 섹션 청킹, 검증기
│   ├── mcp_server/             # MCP 서버, Tool 6종, Resource 4종
│   ├── rag/                    # LangGraph 7노드, OpenAI LLM, 초간결 프롬프트, MCP 클라이언트
│   ├── retrieval/              # ChromaDB + 한국어 BM25/RRF 하이브리드 Retriever
│   ├── services/               # 정형 프로토콜(Triage·오타/사투리·예측 버튼), SQLite 세션, 음성/사진, 응급실/AED
│   ├── utils/                  # 민감정보 마스킹 로거, 예외·폴백 계층
│   └── vectorstore/            # ChromaVectorStore (Windows 비-ASCII HNSW 호환)
└── tests/                      # 175개 단위·통합·API·SSE·멀티턴·비유 OOD·현장 강건성 테스트
```

---

## 7. 설치 및 실행 가이드

```powershell
# 1) Conda 가상환경 활성화 및 패키지 설치
conda activate agent
pip install -r requirements.txt

# 2) 환경변수 설정 (.env의 OPENAI_API_KEY 입력)
Copy-Item .env.example .env

# 3) FastAPI REST / SSE 백엔드 서버 실행 (터미널 1, 필수)
uvicorn src.api.main:app --host 127.0.0.1 --port 8000

# 4) Flutter 모바일 앱 실행 (터미널 2 — Chrome 웹 또는 Android 에뮬레이터)
cd mobile
flutter run -d chrome
# (또는 프로덕션 웹 빌드: flutter build web --release)

# 5) Streamlit 프로토타입 UI 실행 (선택)
streamlit run app/ui_app.py --server.port 8501

# 6) 대화형 CLI 또는 MCP stdio 점검
python scripts/chat_cli.py
python scripts/run_rag_mcp_demo.py --mode mcp-check
```

---

## 8. FastAPI REST / SSE API 명세

| Method | Endpoint | 기능 |
|---|---|---|
| `GET` | `/api/v1/health` | 서버·ChromaDB·카탈로그·프로토콜·OpenAI 키 상태 확인 |
| `POST` | `/api/v1/chat` | 멀티턴 RAG + MCP 응급처치 질의응답 (`QAResponse`) |
| `POST` | `/api/v1/chat/stream` | LangGraph 진행 단계(`status`) → **0.02초 119 선표시(`triage`)** → 실시간 LLM 토큰(`token`) → 최종 응답(`answer`) → `done` SSE 스트리밍 |
| `POST` | `/api/v1/triage` | LLM 호출 없는 초고속 119 레드플래그·되묻기·OOD 판정 |
| `GET` | `/api/v1/protocols` | 정형 응급 프로토콜 25종·레드플래그 14종·되묻기 14종 조회 (`?situation=cpr`) |
| `GET` | `/api/v1/catalog` | 공식 원천 문서 카탈로그 25종 및 청크 통계 조회 |
| `GET / PUT / DELETE` | `/api/v1/sessions/{session_id}` | SQLite 영속 세션 대화 이력·환자 컨텍스트(`/context`) 관리 |
| `GET` | `/api/v1/facilities/er` · `/aed` · `/nearby` | GPS(`lat`/`lon`) 최단거리순 또는 시·도별 응급실(실시간 병상 결합)·AED 통합 조회 (MCP Tool 연계) |
| `POST` | `/api/v1/voice/transcribe` | Push-to-Talk 녹음 오디오를 디스크 저장 없이 인메모리로 한국어 텍스트 변환(`gpt-4o-mini-transcribe` / `whisper-1`) |
| `POST` | `/api/v1/vision/analyze` | 스냅샷 사진을 디스크 저장 없이 인메모리로 Visual Triage 분석(객관적 관찰 소견·비의료 사진 차단·공식 RAG 질의 생성) |
| `GET / POST / DELETE` | `/api/v1/admin/*` | 운영자 콘솔 전용 API (`overview`, `sessions` 이상치 필터, `debug/inspect` Triage·검색 해부, `evaluations`, `knowledge`, `X-Admin-Key` 선택 보호) |
| `GET` | `/api/v1/metrics` | 누적 요청 수, 영속성 모드, 119 경보 건수, 경로 분포, 평균 응답 시간 |

---

## 9. 테스트 및 실측 평가 결과

| 검증 항목 | 실행 명령 | 결과 |
|---|---|---|
| **전체 단위·통합·API·SSE·멀티모달·현장 강건성 테스트** | `pytest tests -q` | **175 / 175 PASS (100%)** |
| **40개 라이브 응급의학 임상 정확성 시뮬레이션 (25종 전수)** | `python scripts/run_clinical_simulation.py` | **40 / 40 PASS (100.0%)** |
| **비유적 OOD + 일상 배경 실제 응급 실측 (20문항)** | `python scripts/run_figurative_ood_eval.py` | **20 / 20 PASS (100.0% · 오차단 0건)** |
| **Flutter 사용자 앱 · 관리자 콘솔 분석/테스트** | `flutter analyze && flutter test` (`mobile/`, `admin_app/`) | **0 issues · 사용자 앱 10/10 PASS · 관리자 앱 PASS** |
| **Golden QA 검색 평가 (27문항 · 25종 전수)** | `python -m src.evaluation.run_eval` | **Hit@5 · Recall@5 = 1.000 · Hit@3 = 0.963 · MRR = 0.935** |
| **36문항 확장 실측 E2E 평가 (`gpt-6-luna`)** | `python scripts/run_e2e_eval.py` | **36 / 36 PASS (100.0%) · 평균 2.73s** |
| **24문항 실전 스트레스 + LLM-as-a-Judge** | `python scripts/run_stress_eval.py` | **24 / 24 PASS (100.0%) · Judge 4.44 / 5.0 (triage 4.75)** |
| **실시간 SSE (`triage` 선표시 + 토큰 스트리밍)** | `POST /api/v1/chat/stream` | **119 선표시 17–26ms · 웜 TTFT 0.77–1.43s · 전체 2.53–3.82s** |
| **MCP `stdio` 서버 연동 점검** | `python scripts/run_rag_mcp_demo.py --mode mcp-check` | **PASS (`source=mcp`, Tool 6종 · 25종/1,176청크)** |

- **경로별 실측 응답 속도:** OOD 차단 **8ms** · 모호 조건 되묻기 **10ms** · **119 레드플래그 배너 선표시 17–26ms** · 미보유 응급주제 거절 **1.42–2.19s** · 일반/레드플래그 RAG 웜 호출 **TTFT 0.77–1.43s / 전체 2.53–3.82s** (세부 내용은 [docs/04_test_report.md](docs/04_test_report.md) 참조).

---

## 10. 상세 문서

- [01. 데이터 수집 및 전처리 보고서](docs/01_data_preprocessing.md)
- [02. 시스템 아키텍처 설계서](docs/02_system_architecture.md)
- [03. 소프트웨어 설치·실행 및 운영 가이드](docs/03_software_guide.md)
- [04. 테스트 계획 및 결과 보고서](docs/04_test_report.md)
- [04-부록. 프로젝트 회고 및 설계 의사결정](docs/04_project_retrospective.md)
- [05. 시연 시나리오 및 데모 가이드](docs/05_demo_scenarios.md)
- [06. 프로젝트 고민 및 설계 의사결정 근거 기록 (ADR)](docs/06_design_decisions_log.md)
- [07. Flutter 모바일 앱 Figma 디자인 시안 & 토큰](docs/design/README.md)
