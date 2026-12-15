# 03. 소프트웨어 설치·실행 및 운영 가이드

## 1. 환경 준비 (Windows / Conda 기준)

검증 환경: **Python 3.12.14 (`miniconda3/envs/agent`)**

```powershell
conda activate agent
pip install -r requirements.txt
pip install -r requirements-vectorstore.txt
```

### `.env` 환경변수 설정
`.env.example`을 복사해 `.env` 파일을 생성하고 `OPENAI_API_KEY`를 입력합니다.
- `OPENAI_API_KEY`가 설정되면 `gpt-4o-mini`가 공식 근거와 정형 프로토콜을 바탕으로 자연어 응급처치 답변을 생성합니다.
- `OPENAI_API_KEY`가 미설정이거나 API 장애가 발생해도, 시스템은 크래시 없이 **정형 프로토콜 + 공식 문서 발췌 요약 폴백**으로 안전하게 응답합니다.

```env
OPENAI_API_KEY=sk-...
BASE_LLM_MODEL=gpt-4o-mini
EMBEDDING_MODEL=Qwen/Qwen3-Embedding-0.6B
EMBEDDING_DEVICE=cpu
VECTOR_DB_PATH=./data/vectorstore/chroma_qwen_dev
VECTOR_DB_COLLECTION=first_aid_qwen3_embedding_0_6b_dev
MCP_ENABLED=true
MCP_TRANSPORT=stdio
MCP_TIMEOUT_SEC=45
```

---

## 2. 실행 방법

### A. Streamlit 멀티뷰 웹 UI 실행 (단일 명령, 권장)
```powershell
conda activate agent
streamlit run app/ui_app.py
```
- **홈 · 119 빠른 대응:** 119 레드플래그 7종 및 8개 상황 원클릭 정형 프로토콜 즉시 조회
- **AI 응급 상담:** 멀티턴 대화, 실시간 진행 단계, 응급도 배지, 금기 경고, 근거 출처 패널
- **공식 가이드 · 금기 사전:** 원천 문서 10종 카탈로그 및 13종 정형 프로토콜 키워드 검색
- **평가 · 성능 대시보드:** Golden QA · E2E 평가 리포트 및 현재 세션 통계

### B. FastAPI 백엔드 서버 실행 (REST + SSE)
```powershell
conda activate agent
uvicorn src.api.main:app --host 127.0.0.1 --port 8000 --reload
```
- Swagger 문서: `http://127.0.0.1:8000/docs`
- Streamlit 사이드바에서 `FastAPI 서버 SSE 연동`을 선택하면 실시간 SSE 스트리밍으로 연동됩니다.
- 시작 시 임베딩 모델까지 미리 올려두려면 `$env:PREWARM_RETRIEVER="true"`를 설정한 뒤 실행합니다.

### C. 대화형 CLI 및 MCP 점검
```powershell
# 1) 대화형 CLI 실행 (/help, /age, /protocol, /mcp, /status 지원)
python scripts/chat_cli.py

# 2) 독립 stdio MCP 서버 연결·리소스·도구 점검
python scripts/run_rag_mcp_demo.py --mode mcp-check

# 3) 단건 RAG + MCP 질의 테스트
python scripts/run_rag_mcp_demo.py --query "화상을 입었을 때 물집이 생겼다면 어떻게 해야 하나요?"
```

### D. 테스트 및 평가 실행
```powershell
# 전체 단위·통합·API·SSE 테스트
pytest tests -v

# 20문항 통합 E2E 평가 스위트 실행 (결과: data/processed/e2e_eval_summary.json)
python scripts/run_e2e_eval.py
```

---

## 3. 보안 및 운영 안전장치

- **민감정보 자동 마스킹 (`src/utils/logger.py`):** API 키(`sk-...`), Bearer 토큰, 비밀번호, 전화번호, 주민등록번호, 이메일 패턴을 로그 출력 전 자동 마스킹합니다.
- **MCP stdio 스트림 보호:** 모든 로그와 임베딩 모델 로딩 출력은 `stderr`로 분리해 MCP JSON-RPC(`stdout`) 프레임 오염을 차단합니다.
- **예외·폴백 계층 (`src/utils/exceptions.py`):** 공백·길이 초과 입력(`422`), MCP 타임아웃(로컬 Retriever 자동 전환), OpenAI API 오류(정형 프로토콜 + 원문 발췌 요약) 모두 사용자에게 스택 트레이스를 노출하지 않고 안전하게 안내합니다.
