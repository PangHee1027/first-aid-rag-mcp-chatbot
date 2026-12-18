# 03. 소프트웨어 설치·실행 및 운영 가이드

최종 갱신일: 2026-12-18

## 1. 환경 준비 (Windows / Conda · Flutter 기준)

검증 환경: **Python 3.12.14 (`miniconda3/envs/agent`)** · **Flutter `3.50.3` / Dart `3.14.3` (`C:\src\flutter`)**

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
DATA_GO_KR_API_KEY=... # 공공데이터포털 응급실·AED 실시간 조회 키 (선택, 미설정 시 샘플 폴백)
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
SESSION_DB_PATH=./data/sessions.db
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

## 3. 실행 방법 (FastAPI 백엔드 + Flutter 사용자 앱/관리자 콘솔)

### A. FastAPI 백엔드 서버 실행 (터미널 1, 필수)
```powershell
conda activate agent
uvicorn src.api.main:app --host 0.0.0.0 --port 8000
```
- Swagger API 문서: `http://127.0.0.1:8000/docs`
- 헬스 체크: `http://127.0.0.1:8000/api/v1/health` (`catalog_documents: 25`, `indexed_chunks: 1176`, `protocol_count: 25`, `red_flag_count: 14`)

### B. Flutter 사용자 앱(`mobile/`) 및 관리자 콘솔(`admin_app/`) 실행
```powershell
# 1) Flutter 사용자 앱 웹 프로덕션 빌드 및 서빙 (http://127.0.0.1:8080)
cd mobile
flutter build web --release --dart-define=API_BASE_URL=http://192.168.0.28:8000
python -m http.server 8080 --directory build\web

# 2) Android Release APK 빌드 (Windows 한글 경로 우회 subst X: 자동 적용)
powershell -ExecutionPolicy Bypass -File scripts\run_android_wireless.ps1 -Mode apk -AppDir mobile -ApiBaseUrl "http://192.168.0.28:8000"

# 3) 무선 디버깅 기기 설치 및 실행 (주의: 자동 회전 설정 보호를 위해 monkey 대신 반드시 am start 사용)
adb -s <device-serial> install -r mobile\build\app\outputs\flutter-apk\app-release.apk
adb -s <device-serial> shell am start -n com.firstaid.first_aid_mobile/.MainActivity

# 4) Flutter 관리자 콘솔 웹 서빙 (http://127.0.0.1:8081)
python -m http.server 8081 --directory admin_app\build\web
```

### C. Streamlit 프로토타입 UI · 대화형 CLI · MCP `stdio` 점검 (선택)
```powershell
# Streamlit 프로토타입 UI (선택)
streamlit run app/ui_app.py --server.port 8501

# 대화형 CLI 실행 (/help, /age, /protocol, /mcp, /status 지원)
python scripts/chat_cli.py

# 독립 stdio MCP 서버 연결·리소스·도구 점검 (Tool 6종 · 25종/1,176청크)
python scripts/run_rag_mcp_demo.py --mode mcp-check
```

### D. 테스트 및 임상 정확성 시뮬레이션 실행
```powershell
# 1) 백엔드 전체 단위·통합·API·SSE·멀티모달·현장 강건성 테스트 (175/175 PASS)
pytest tests -q

# 2) Flutter 사용자 앱 정적 분석 & 위젯 테스트 (0 issues · 10/10 PASS)
cd mobile; flutter analyze --no-pub; flutter test --no-pub

# 3) 40개 라이브 응급의학 임상 정확성 시뮬레이션 (40/40 PASS)
python scripts/run_clinical_simulation.py

# 4) 27문항(25종 전 문서) Golden QA 검색 평가 & 36문항 통합 E2E 평가
python -m src.evaluation.run_eval
python scripts/run_e2e_eval.py
```

---

## 4. 보안 및 운영 안전장치

- **민감정보 자동 마스킹 (`src/utils/logger.py`):** API 키(`sk-...`), Bearer 토큰, 비밀번호, 전화번호, 주민등록번호, 이메일 패턴을 로그 출력 전 자동 마스킹합니다.
- **안전 가드 상시 잠금 (`app/ui_app.py`):** LLM 근거 검증(`enable_llm_grading=True`), 최적 검색 파라미터(`Top-6 → 핵심 3건`), FastAPI SSE 연결을 UI에서 고정해 오조작으로 안전장치가 해제되는 것을 방지합니다.
- **MCP `stdio` 스트림 보호:** 모든 로그와 임베딩 로딩 출력은 `stderr`로 분리해 MCP JSON-RPC(`stdout`) 프레임 오염을 차단합니다.
- **예외·폴백 계층 (`src/utils/exceptions.py`):** 공백·길이 초과 입력(`422`), MCP 타임아웃(로컬 Retriever 자동 전환), OpenAI API 오류(정형 프로토콜 + 원문 발췌 요약) 모두 스택 트레이스를 노출하지 않고 안전하게 안내합니다.
