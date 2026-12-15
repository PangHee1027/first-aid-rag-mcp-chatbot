# 02. 시스템 아키텍처 설계서

## 1. 아키텍처 개요

본 시스템은 일반인이 응급상황에서 **질병관리청 공식 가이드라인과 국가건강정보포털 자료만을 근거로 안전하고 신속하게 대응**할 수 있도록 설계된 **RAG + LangGraph + MCP + 정형 119 프로토콜 결합 질의응답 시스템**입니다.

### 핵심 설계 전략
1. **비정형 RAG와 정형 119 프로토콜의 이원화:** 세부 설명·배경은 ChromaDB(940청크) 의미 검색으로 조회하고, 생명을 좌우하는 **119 레드플래그·연령별 CPR/기도폐쇄 수치·절대 금기사항**은 정형 JSON(`src/services/protocol_lookup.py`)에서 직접 조회·병합해 환각을 원천 차단합니다.
2. **진입 선분류(Triage) 및 모호 조건 즉시 되묻기:** 도메인 외(OOD) 질문과 연령·의식 정보가 빠진 모호 보고("목에 뭐가 걸렸어요", "사람이 쓰러졌어요")는 무거운 임베딩·LLM 호출 전에 규칙 기반으로 즉시 분기해 응답 속도와 안전성을 동시에 확보합니다.
3. **고신뢰 고속 통과 가드(`fast_guard_pass`):** 검색 최상위 유사도가 `0.60` 이상이면 불필요한 LLM 근거 재검증을 생략하고, 근거 부족 시 최대 1회 질의 재작성 후 안전하게 거절(`INSUFFICIENT_EVIDENCE`)합니다.
4. **MCP 표준화 및 다중 폴백 안전망:** 검색·메타데이터·레드플래그·프로토콜 조회를 MCP Tool/Resource(`mcp 2.x` / `1.x` 호환)로 노출하며, 인프로세스 고속 호출과 `stdio` 독립 프로세스 호출을 모두 지원합니다. MCP·LLM 장애 시에도 정형 프로토콜 + 공식 근거 요약으로 안전하게 폴백합니다.

---

## 2. 전체 시스템 아키텍처 다이어그램

```mermaid
flowchart TB
    subgraph Client["1. 클라이언트 계층"]
        direction LR
        UI["Streamlit 멀티뷰 웹 UI\n(app/ui_app.py)"]
        CLI["대화형 CLI\n(scripts/chat_cli.py)"]
        HTTP["REST / SSE / Swagger\n(curl · httpx · TestClient)"]
    end

    subgraph API["2. FastAPI 서비스 계층 (src/api/)"]
        direction LR
        APP["FastAPI 앱\n(main.py · lifespan)"]
        ROUTES["라우터 · SSE 스트리밍\n(/api/v1/chat · /chat/stream · /triage)"]
        SESS["멀티턴 세션 · 환자 컨텍스트\n(src/services/session_store.py)"]
    end

    subgraph Workflow["3. LangGraph 7노드 워크플로우 (src/rag/graph.py)"]
        direction TB
        NORM["1. normalize & triage\n정규화 · OOD · 119 레드플래그 · 되묻기 판정"]
        CLARIFY["2. ask_clarify\n연령·의식·원인 즉시 되묻기"]
        RET["3. retrieve\nMCP / ChromaDB 공식 근거 검색"]
        GRADE["4. grade\n유사도 필터 · 고신뢰 빠른 통과 · 선택적 LLM 검증"]
        REWRITE["5. rewrite\n응급처치 쿼리 재작성(최대 1회)"]
        GEN["6. generate\nOpenAI GPT-4o-mini 근거+프로토콜 답변 생성"]
        REFUSE["7. refuse\nOOD 차단 / 근거 부족 안전 거절"]

        NORM -->|"OOD 감지"| REFUSE
        NORM -->|"모호 조건"| CLARIFY
        NORM -->|"응급·일반 질의"| RET --> GRADE
        GRADE -->|"근거 충분"| GEN
        GRADE -->|"재시도 가능"| REWRITE --> RET
        GRADE -->|"근거 부족"| REFUSE
    end

    subgraph Data["4. 데이터 · MCP · 모델 계층"]
        direction LR
        PROTO[("정형 프로토콜 JSON\n13종 · 레드플래그 7종")]
        CHROMA[("ChromaDB\n940청크 · Qwen3-0.6B")]
        MCPSRV["MCP 서버 (src/mcp_server/)\nTool 4종 · Resource 4종"]
        OPENAI["OpenAI API\ngpt-4o-mini"]
    end

    UI --> ROUTES
    UI -.->|"인프로세스 고속 모드"| NORM
    CLI --> NORM
    HTTP --> ROUTES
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
    [*] --> normalize_and_triage : 사용자 질의 + 세션/환자 컨텍스트
    normalize_and_triage --> refuse : OOD 감지 (OUT_OF_SCOPE)
    normalize_and_triage --> ask_clarify : 연령·의식·원인 미확정
    normalize_and_triage --> retrieve : 공식 문서 검색

    ask_clarify --> [*] : 조건 확인 질문 + 119 안전 안내

    retrieve --> grade : MCP Tool (장애 시 로컬 Retriever 폴백)

    state grade {
        [*] --> ScoreFilter : 유사도 임계값(0.25) 필터
        ScoreFilter --> FastPass : top_score >= 0.60
        ScoreFilter --> OptionalLLMGuard : 0.25 <= top_score < 0.60
        ScoreFilter --> Insufficient : 매칭 청크 없음
    }

    grade --> generate : 근거 충분
    grade --> rewrite : 근거 부족 & rewrite_count < max_loops
    grade --> refuse : 근거 부족 & 재시도 한도 초과
    rewrite --> retrieve : 재작성 질의 재검색

    generate --> [*] : 응급도 배지 + 119 기준 + 절차 + 금기 + 출처
    refuse --> [*] : 추측 없는 안전 거절 + 119 안내
```

---

## 4. MCP 서버 Tool · Resource 명세 (`src/mcp_server/`)

| 구분 | 이름 / URI | 역할 |
|---|---|---|
| **Tool** | `search_documents` | ChromaDB + `Qwen/Qwen3-Embedding-0.6B` 기반 의미 검색 및 메타데이터 필터링 |
| **Tool** | `get_document_metadata` | 문서 ID(`EXT-01`~`EXT-10`) 또는 제목으로 출처 카탈로그·청크 수 조회 |
| **Tool** | `check_red_flags` | 질의의 119 레드플래그·응급도·모호 조건 되묻기·OOD 즉시 판정 |
| **Tool** | `get_emergency_protocol` | 상황 코드(`cpr`, `choking`, `burns` 등) 또는 질의로 정형 프로토콜·금기사항 조회 |
| **Resource** | `status://mcp-server` | 서버 환경, 벡터DB 준비 여부, 컬렉션, 임베딩 모델, 등록 문서 수 요약 |
| **Resource** | `catalog://documents` | 원천 문서 10종 카탈로그 + 청크 수 통계(총 940건) |
| **Resource** | `policy://grounded-qa` | 근거 기반 응답, 119 우선, 금기 경고 및 거절 기준 정책 |
| **Resource** | `protocols://red-flags` | 119 레드플래그 7종 + 정형 응급 프로토콜 13종 전체 JSON |

---

## 5. FastAPI REST / SSE 엔드포인트 (`src/api/`)

| Method | Endpoint | 설명 |
|---|---|---|
| `GET` | `/api/v1/health` | 서버 가용성, ChromaDB·카탈로그·프로토콜·OpenAI 키 설정 상태 확인 |
| `POST` | `/api/v1/chat` | 멀티턴 RAG + MCP 응급처치 질의응답 (`QAResponse` 반환, 공백 입력 `422` 차단) |
| `POST` | `/api/v1/chat/stream` | LangGraph 단계별 진행 이벤트(`status` → `answer` → `done`) SSE 스트리밍 |
| `POST` | `/api/v1/triage` | LLM 호출 없는 초고속 119 레드플래그·되묻기·OOD 판정 |
| `GET` | `/api/v1/protocols` | 정형 응급 프로토콜 및 119 기준표 조회 (`?situation=cpr` 등 필터 지원) |
| `GET` | `/api/v1/catalog` | 공식 원천 문서 카탈로그 및 청크 통계 조회 |
| `GET` | `/api/v1/policy` | 안전·거절 정책 조회 |
| `GET / DELETE` | `/api/v1/sessions/{session_id}` | 세션 대화 이력·환자 컨텍스트 조회 및 초기화 |
| `PUT` | `/api/v1/sessions/{session_id}/context` | 세션별 환자 컨텍스트(연령대·기저질환·알레르기) 등록·갱신 |
| `GET` | `/api/v1/metrics` | 서버 요청 수, 119 경보 건수, 경로 분포, 평균 응답 시간 통계 |
