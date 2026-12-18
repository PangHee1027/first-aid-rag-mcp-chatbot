# 02. 시스템 아키텍처 설계서

최종 갱신일: 2026-12-18

## 1. 아키텍처 개요

본 시스템은 일반인이 응급상황에서 **질병관리청 공식 심폐소생술 가이드라인 및 국가건강정보포털 자료 25종(1,176청크)만을 근거로 안전하고 신속하게 대응**할 수 있도록 설계된 **RAG + LangGraph + MCP + 정형 119 프로토콜 + 멀티모달(음성·사진) + Flutter 모바일/관리자 앱 결합 시스템**입니다.

### 핵심 설계 전략
1. **비정형 RAG와 정형 119 프로토콜의 이원화:** 세부 설명·배경은 ChromaDB(**1,176청크**, `text-embedding-3-large`) + 한국어 `BM25/RRF` 하이브리드 검색으로 조회하고, 생명을 좌우하는 **119 레드플래그 14종 · 정형 응급 프로토콜 25종 · 초간결 되묻기 14종(CPR/기도폐쇄 수치·금기사항·상황별 예측 후속 버튼)**은 정형 JSON(`src/services/protocol_lookup.py`)에서 직접 조회·병합해 환각을 원천 차단합니다.
2. **실전 현장 강건성 & 멀티턴 응급 맥락 엔진:** `normalize_query_node`에서 **0ms 한국어 오타·사투리 정규화** 및 조건부 경량 LLM 폴백을 수행하고, 직전 턴 이력을 반영해 **되묻기 병합(`clarify_merge`) · 상태 악화 CPR 전환(`escalation_merge`) · 지시어/후속 질문 유지(`followup_merge`) · 동일 응급 에피소드 Sticky 119 유지**를 처리하되, 독립 새 주제 전환·OOD는 깔끔히 분리(`standalone`)합니다.
3. **폐쇄형 의료 도메인 정밀 제어 & 복합 증상 안전망:** `exclude_if_contains` 경계 예외(`코피→RF-04`, `눈에 이물질/화학약품→기도폐쇄·화상·독극물`, `천식 발작→경련`, `치통→치아외상` 오탐 차단), 단일 상황 정합성 필터, 그리고 복합 위급 증상(프로토콜 2개 이상) 다중 검색 보강 및 `protocol_safety_fallback`을 적용했습니다.
4. **고신뢰 고속 통과(`fast_pass`) + 2단계 비유 OOD·근거 검증(`llm_guard`):** 정형 프로토콜 매칭 + 어휘 일치(`>= 0.15`) + 유사도 `>= 0.35` 충족 시 즉시 통과하고, 비유적 OOD 의심 문맥 및 미보유 처방 주제는 `gpt-6-luna` (`reasoning_effort="none"`) 검증기로 안전 차단·거절합니다.
5. **0.02초 119 선표시 + 에피소드별 119 UX + 멀티모달 Zero-Retention:** FastAPI `POST /api/v1/chat/stream`이 `triage`(17~26ms 119 선표시) → `token` → `answer`(`suggested_followups` 포함) SSE를 전송하며, 음성 STT(하드웨어 잡음 억제 + Whisper 환각 차단)와 사진 Visual Triage는 디스크에 저장하지 않고 인메모리 처리 후 즉시 폐기합니다(`ADR-15`).
6. **MCP 표준화(Tool 6종 / Resource 4종) 및 다중 폴백 안전망:** 검색·메타데이터·레드플래그·프로토콜·응급실·AED를 MCP 표준(`mcp 2.x`/`1.x` 호환)으로 노출하고 장애 시 로컬 폴백을 보장합니다.

---

## 2. 전체 시스템 아키텍처 다이어그램

```mermaid
flowchart TB
    subgraph Client["1. 클라이언트 계층"]
        direction LR
        FLUT["Flutter 사용자 앱 (mobile/)\nAndroid APK · Web · Design A v2\n음성 STT/TTS · 사진 · OSM 지도 · 로컬 기록"]
        ADMIN["Flutter 관리자 콘솔 (admin_app/)\n운영 KPI · 세션 모니터 · Triage 디버거"]
        UI["Streamlit 프로토타입 · CLI\n(app/ui_app.py · scripts/chat_cli.py)"]
    end

    subgraph API["2. FastAPI 서비스 계층 (src/api/)"]
        direction LR
        APP["FastAPI 앱\n(main.py · lifespan · X-Request-ID)"]
        ROUTES["라우터 · SSE · 음성 · 사진 · 시설 · Admin\n(/api/v1/*)"]
        SESS["SQLite 영속 멀티턴 세션\n(emergency_level · situations · 미디어 비용)"]
    end

    subgraph Workflow["3. LangGraph 7노드 워크플로우 (src/rag/graph.py)"]
        direction TB
        NORM["1. normalize & triage\n오타/사투리 정규화 · Sticky 119 · OOD · 되묻기(14종)"]
        CLARIFY["2. ask_clarify\n2줄 되묻기 & 패닉 구제 (~10ms)"]
        RET["3. retrieve\nMCP / Hybrid + 복합 증상 다중 보강 검색"]
        GRADE["4. grade\nOpenAI fast_pass(0.35) · llm_guard · 119 안전망"]
        REWRITE["5. rewrite\n동의어 쿼리 재작성 (최대 1회)"]
        GEN["6. generate\ngpt-6-luna 초간결 단계별 스트리밍 + 예측 후속 버튼"]
        REFUSE["7. refuse\nOOD 차단 / 근거 부족 안전 거절"]

        NORM -->|"OOD 감지"| REFUSE
        NORM -->|"모호·패닉"| CLARIFY
        NORM -->|"응급·일반 질의"| RET --> GRADE
        GRADE -->|"근거 충분"| GEN
        GRADE -->|"재시도 가능"| REWRITE --> RET
        GRADE -->|"근거 부족"| REFUSE
    end

    subgraph Data["4. 데이터 · MCP · 모델 계층"]
        direction LR
        PROTO[("정형 프로토콜 JSON\n25종 · 레드플래그 14종 · 되묻기 14종")]
        CHROMA[("ChromaDB (hnsw sync=50000)\n1,176청크 · text-embedding-3-large\n+ 한국어 BM25/RRF")]
        MCPSRV["MCP 서버 (src/mcp_server/)\nTool 6종 · Resource 4종\n(+ 공공데이터 응급실/AED)"]
        OPENAI["OpenAI API\ngpt-6-luna · gpt-4o-mini-transcribe\ntext-embedding-3-large"]
    end

    FLUT -->|"SSE · REST · Multipart"| ROUTES
    ADMIN -->|"Admin REST API"| ROUTES
    UI -->|"SSE · CLI"| ROUTES
    APP --> ROUTES
    ROUTES <--> SESS
    ROUTES --> NORM

    NORM <--> PROTO
    RET <--> MCPSRV
    MCPSRV <--> CHROMA
    MCPSRV <--> PROTO
    GEN -.-> OPENAI
    GRADE -.-> OPENAI
    REWRITE -.-> OPENAI
```

---

## 3. LangGraph 상태 전이도

```mermaid
stateDiagram-v2
    [*] --> normalize_and_triage : 사용자 질의 + 멀티턴 이력 + 환자 컨텍스트
    normalize_and_triage --> refuse : OOD 감지 (OUT_OF_SCOPE, ~8ms)
    normalize_and_triage --> ask_clarify : 연령·의식·원인 미확정 (~10ms)
    normalize_and_triage --> retrieve : triage SSE 즉시 선표시(17~26ms) 후 검색

    ask_clarify --> [*] : 조건 확인 질문 + 119 안전 안내

    retrieve --> grade : MCP Tool (장애 시 로컬 Retriever 폴백)

    state grade {
        [*] --> ScoreFilter : 유사도 임계값(0.25) 필터
        ScoreFilter --> FastPass : 프로토콜 일치 + 어휘>=0.15 + score>=0.35 (또는 >=0.60)
        ScoreFilter --> StrictLLMGuard : 미보유 주제 / 중간 신뢰 구간
        ScoreFilter --> Insufficient : 매칭 청크 없음
    }

    grade --> generate : 근거 충분
    grade --> rewrite : 근거 부족 & rewrite_count < max_loops
    grade --> refuse : 근거 부족 & 미보유 즉시 거절 또는 재시도 초과
    rewrite --> retrieve : 재작성 질의 재검색

    generate --> [*] : 실시간 토큰 스트리밍 + 119 배지 + 절차 + 금기 + 중복 제거 출처
    refuse --> [*] : 추측 없는 안전 거절 + 119 안내
```

---

## 4. MCP 서버 Tool · Resource 명세 (`src/mcp_server/`)

| 구분 | 이름 / URI | 역할 |
|---|---|---|
| **Tool** | `search_documents` | ChromaDB(1,176청크) + `text-embedding-3-large` + 한국어 `BM25/RRF` 하이브리드 검색 |
| **Tool** | `get_document_metadata` | 문서 ID(`EXT-01`~`EXT-25`) 또는 제목으로 출처 카탈로그·청크 수 조회 |
| **Tool** | `check_red_flags` | 질의의 **14종** 119 레드플래그·응급도·**14종** 모호 조건 되묻기·OOD 즉시 판정 (0ms 오타/사투리 정규화 포함) |
| **Tool** | `get_emergency_protocol` | 상황 코드(`cpr`, `choking`, `burns`, `drowning` 등 25종)로 정형 프로토콜·금기 조회 |
| **Tool** | `find_emergency_rooms` | 공공데이터포털(E-Gen) GPS 최단거리순·시도별 응급실 및 실시간 가용 병상 조회 |
| **Tool** | `find_nearby_aed` | 공공데이터포털 GPS 최단거리순·시도별 자동심장충격기(AED) 설치 위치 조회 |
| **Resource** | `status://mcp-server` | 서버 환경, 벡터DB 준비 여부, 컬렉션, 임베딩 모델, 등록 문서 수 요약 |
| **Resource** | `catalog://documents` | 원천 문서 25종 카탈로그 + 청크 수 통계(총 1,176건) |
| **Resource** | `policy://grounded-qa` | 근거 기반 응답, 119 우선, 금기 경고 및 거절 기준 정책 |
| **Resource** | `protocols://red-flags` | 119 레드플래그 **14종** + 정형 응급 프로토콜 **25종** + 되묻기 **14종** 전체 JSON |

---

## 5. FastAPI REST / SSE 엔드포인트 (`src/api/`)

| Method | Endpoint | 설명 |
|---|---|---|
| `GET` | `/api/v1/health` | 서버 가용성, ChromaDB·임베딩·LLM·카탈로그(25종/1,176청크)·프로토콜(25종/14종) 상태 확인 |
| `POST` | `/api/v1/chat` | 멀티턴 RAG + MCP 응급처치 질의응답 (`QAResponse` — `suggested_followups` 포함, 공백 입력 `422` 차단) |
| `POST` | `/api/v1/chat/stream` | `status` → **`triage`(17~26ms 119 선표시)** → **`token`(실시간 토큰)** → `answer` → `done` SSE 스트리밍 |
| `POST` | `/api/v1/triage` | LLM 호출 없는 초고속 119 레드플래그·되묻기·OOD 판정 |
| `GET` | `/api/v1/protocols` | 정형 응급 프로토콜 25종 및 119 기준표 14종 조회 (`?situation=cpr` 등 필터 지원) |
| `GET` | `/api/v1/catalog` | 공식 원천 문서 카탈로그 25종 및 청크 통계(1,176청크) 조회 |
| `GET` | `/api/v1/policy` | 안전·거절 정책 조회 |
| `GET / DELETE` | `/api/v1/sessions/{session_id}` | SQLite 영속 세션 대화 이력(`route_taken`·`emergency_level`·`detected_situations` 포함)·환자 컨텍스트 조회 및 초기화 |
| `PUT` | `/api/v1/sessions/{session_id}/context` | 세션별 환자 컨텍스트(연령대·기저질환·알레르기) 등록·갱신 |
| `GET` | `/api/v1/facilities/er` · `/aed` · `/nearby` | GPS(`lat`/`lon`) 최단거리순 또는 시·도별 응급실(실시간 병상 결합)·AED 통합 조회 |
| `POST` | `/api/v1/voice/transcribe` | Push-to-Talk 인메모리 한국어 STT (`gpt-4o-mini-transcribe` / `whisper-1` 폴백 + 소음 환각 `422` 차단) |
| `POST` | `/api/v1/vision/analyze` | 스냅샷 사진 인메모리 Visual Triage 분석 (`gpt-6-luna`, 디스크 미저장) |
| `GET / POST / DELETE` | `/api/v1/admin/*` | 운영자 콘솔 전용 API (`overview`, `sessions`, `debug/inspect`, `evaluations`, `knowledge`, `media_cost`) |
| `GET` | `/api/v1/metrics` | 서버 요청 수, 영속성 모드, 119 경보 건수, 경로 분포, 평균 응답 시간 통계 |
