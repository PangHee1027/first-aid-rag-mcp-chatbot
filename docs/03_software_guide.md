# 03. 소프트웨어 설치·실행 및 운영 가이드

최종 갱신일: 2026-12-15

## 1. 환경 준비 (Windows / Conda 기준)

검증 환경: **Python 3.12.14 (`miniconda3/envs/agent`)**

```powershell
conda activate agent
pip install -r requirements.txt
pip install -r requirements-vectorstore.txt
```

### `.env` 환경변수 설정
`.env.example`을 복사해 `.env` 파일을 생성하고 `OPENAI_API_KEY`를 입력합니다.
- `OPENAI_API_KEY`가 설정되면 **`gpt-6-luna` (`reasoning_effort="none"`)**와 **`text-embedding-3-large` (3072차원)**가 공식 근거와 정형 프로토콜을 바탕으로 실시간 스트리밍 응급처치 답변을 생성합니다.
- `OPENAI_API_KEY`가 미설정이거나 API 장애가 발생해도, 시스템은 크래시 없이 **정형 프로토콜 + 공식 문서 발췌 요약 폴백**으로 안전하게 응답합니다.

```env
OPENAI_API_KEY=sk-...
BASE_LLM_MODEL=gpt-6-luna
LLM_REASONING_EFFORT=none
EMBEDDING_MODEL=text-embedding-3-large
EMBEDDING_DEVICE=api
VECTOR_DB_PATH=./data/vectorstore/chroma_openai_large_dev
VECTOR_DB_COLLECTION=first_aid_text_embedding_3_large_dev
RETRIEVAL_TOP_K=6
RERANK_TOP_K=3
MCP_ENABLED=true
MCP_TRANSPORT=stdio
MCP_TIMEOUT_SEC=45
```

---

## 2. 데이터 수집 및 벡터DB 구축 (최초 1회 또는 문서 추가 시)

```powershell
# 1) 질병관리청 공식 원천 25종 다운로드 (기존 파일 스킵 지원)
python scripts/download_external_sources.py --skip-existing

# 2) KDCA 전용 파싱 및 섹션 경계 보존 청킹 (25종 -> 1,176청크)
python -m src.ingestion.parse
python -m src.ingestion.preprocess

# 3) OpenAI text-embedding-3-large ChromaDB 벡터DB 구축 (~24초 소요)
python scripts/build_vectorstore.py --input data/processed/chunks.jsonl --persist-dir data/vectorstore/chroma_openai_large_dev --collection first_aid_text_embedding_3_large_dev --model text-embedding-3-large --device auto --batch-size 64 --recreate
```

> **Windows 한글 경로 안내:** `ChromaVectorStore`에 `"hnsw:sync_threshold": 50000`이 기본 설정되어 있어, 한글 경로(`응급처치_챗봇`)에서도 1,000청크 초과 시 HNSW 디스크 로드 오류 없이 정상 동작합니다.

---

## 3. 실행 방법 (FastAPI 백엔드 + Streamlit 프론트엔드)

Streamlit 웹 UI는 **FastAPI SSE 백엔드 전용**으로 동작하므로, 아래 순서로 두 터미널에서 실행합니다.

### A. FastAPI 백엔드 서버 실행 (터미널 1, 필수)
```powershell
conda activate agent
uvicorn src.api.main:app --host 127.0.0.1 --port 8000
```
- Swagger API 문서: `http://127.0.0.1:8000/docs`
- 헬스 체크: `http://127.0.0.1:8000/api/v1/health` (`catalog_documents: 25`, `indexed_chunks: 1176`, `protocol_count: 25`, `red_flag_count: 11`)
- 시작 시 Retriever를 미리 적재하려면 `$env:PREWARM_RETRIEVER="true"`를 설정한 뒤 실행합니다.

### B. Streamlit 멀티뷰 웹 UI 실행 (터미널 2)
```powershell
conda activate agent
streamlit run app/ui_app.py --server.port 8501
```
- 접속 주소: `http://127.0.0.1:8501` (다른 주소의 FastAPI를 쓰려면 `$env:FASTAPI_BASE_URL="http://..."` 설정)
- **💬 AI 응급 상담 (기본 화면):** 하단 고정 채팅 입력창, **0.02초 119 레드플래그 선표시**, 실시간 토큰 스트리밍, 멀티턴 되묻기/상태 악화 전환, 중복 제거 공식 출처 패널
- **🏠 홈 · 119 빠른 대응:** 119 레드플래그 11종 및 **16개 상황 원클릭 정형 프로토콜** 즉시 조회
- **📚 공식 가이드 · 금기 사전:** 원천 문서 25종 카탈로그 및 25종 정형 프로토콜 키워드 검색
- **📊 평가 · 성능 대시보드:** Golden QA(27문항) · E2E(36문항) 평가 리포트 및 현재 세션 통계

### C. 대화형 CLI 및 독립 MCP `stdio` 점검
```powershell
# 1) 대화형 CLI 실행 (/help, /age, /protocol, /mcp, /status 지원)
python scripts/chat_cli.py

# 2) 독립 stdio MCP 서버 연결·리소스·도구 점검 (25종 / 1,176청크)
python scripts/run_rag_mcp_demo.py --mode mcp-check

# 3) 단건 RAG + MCP 질의 테스트
python scripts/run_rag_mcp_demo.py --query "화상을 입었을 때 물집이 생겼다면 어떻게 해야 하나요?"
```

### D. 테스트 및 평가 실행
```powershell
# 전체 단위·통합·API·SSE·멀티턴 테스트 (65/65 PASS)
pytest tests -v

# 27문항(25종 전 문서) Golden QA 검색 단독 평가
python -m src.evaluation.run_eval

# 36문항 통합 E2E 평가 스위트 실행 (결과: data/processed/e2e_eval_summary.json)
python scripts/run_e2e_eval.py
```

---

## 4. 보안 및 운영 안전장치

- **민감정보 자동 마스킹 (`src/utils/logger.py`):** API 키(`sk-...`), Bearer 토큰, 비밀번호, 전화번호, 주민등록번호, 이메일 패턴을 로그 출력 전 자동 마스킹합니다.
- **안전 가드 상시 잠금 (`app/ui_app.py`):** LLM 근거 검증(`enable_llm_grading=True`), 최적 검색 파라미터(`Top-6 → 핵심 3건`), FastAPI SSE 연결을 UI에서 고정해 오조작으로 안전장치가 해제되는 것을 방지합니다.
- **MCP `stdio` 스트림 보호:** 모든 로그와 임베딩 로딩 출력은 `stderr`로 분리해 MCP JSON-RPC(`stdout`) 프레임 오염을 차단합니다.
- **예외·폴백 계층 (`src/utils/exceptions.py`):** 공백·길이 초과 입력(`422`), MCP 타임아웃(로컬 Retriever 자동 전환), OpenAI API 오류(정형 프로토콜 + 원문 발췌 요약) 모두 스택 트레이스를 노출하지 않고 안전하게 안내합니다.
