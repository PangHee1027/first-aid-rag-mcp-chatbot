# Flutter 모바일 앱 Figma 디자인 시안 & 토큰

질병관리청 공식 25종 RAG + MCP 백엔드(`FastAPI SSE`)와 연동할 **Flutter 모바일 앱(390×844 · `IBM Plex Sans KR`)**의 Figma 시안과 디자인 토큰(`FirstAid Tokens`)을 정리한 문서입니다.

- **v2 리디자인 수정본 (Design A + C · 1.5배+ 타이포 · 피그마 드래그용 SVG):** [v2/README.md](v2/README.md) · [all_screens_v2_board.svg](v2/all_screens_v2_board.svg)
- **Figma 라이브 파일 (v1 원본):** https://www.figma.com/design/AnTKnfoRk1b0zJts3h9Ahj/Untitled
- **Figma 로컬 원본 파일 (`.fig`):** [first-aid-rag-mcp-chatbot.fig](first-aid-rag-mcp-chatbot.fig)
- **디자인 토큰 JSON (Flutter `ThemeData` 매핑용):** [first_aid_tokens.json](first_aid_tokens.json)
- **설계 근거:** [docs/06_design_decisions_log.md](../06_design_decisions_log.md) (`ADR-15`, `ADR-20`)

---

## 화면 구성 (핵심 3탭 + 상담 시작 '눈앞 관찰 1초 체크')

| 프레임 | Figma 바로가기 | 핵심 설계 |
|---|---|---|
| **00. Design Tokens & Components** | [node `4:30`](https://www.figma.com/design/AnTKnfoRk1b0zJts3h9Ahj/Untitled?node-id=4-30) | `FirstAid Tokens` 27종 변수, `IBM Plex Sans KR` 타입 램프, 공통 컴포넌트 4종(`StatusBar`, `Call119Pill`, `SeverityBadge/Critical119`, 3탭 `BottomNavBar`) |
| **01-A. AI 상담 시작 (눈앞 관찰 1초 체크)** | [node `11:99`](https://www.figma.com/design/AnTKnfoRk1b0zJts3h9Ahj/Untitled?node-id=11-99) | 별도 환자 설정 탭 폐기(`ADR-20`). 눈으로 즉시 확인 가능한 연령대·위급 증상만 1초 탭 후 상담 시작 (기저질환·알레르기는 접힌 선택 아코디언, 건너뛰고 즉시 입력 가능) |
| **01-B. AI 응급 상담 (SSE + 0.02초 119 선표시)** | [node `5:2`](https://www.figma.com/design/AnTKnfoRk1b0zJts3h9Ahj/Untitled?node-id=5-2) | `25ms` 119 선표시 배지, 즉시 119 전화 CTA, 단계별 처치·금기·출처 칩, 하단 고정 멀티모달 입력바(📷 사진 · 텍스트 · 🎙️ Push-to-Talk 음성 · 전송) |
| **02. 홈 · 119 빠른 대응** | [node `5:87`](https://www.figma.com/design/AnTKnfoRk1b0zJts3h9Ahj/Untitled?node-id=5-87) | 119 즉시 전화 히어로 카드, 11종 레드플래그 기준 칩, 25종 원클릭 프로토콜 카드, 선택 프로토콜 수치 요약 |
| **03. 주변 응급실 · AED 조회 (MCP)** | [node `6:53`](https://www.figma.com/design/AnTKnfoRk1b0zJts3h9Ahj/Untitled?node-id=6-53) | 시·도/시·군·구 필터, 권역응급의료센터/AED 토글, 벡터 지도 핀, MCP `find_emergency_rooms` 병원 카드(원터치 전화) |

---

## 시안 미리보기

| Design Tokens & Components | 01-A. AI 상담 시작 (1초 체크) | 01-B. AI 응급 상담 (SSE) | 02. 홈 · 119 빠른 대응 | 03. 주변 응급실 · AED |
|---|---|---|---|---|
| ![Tokens](previews/00_design_tokens.png) | ![PreChat](previews/01a_pre_chat_triage.png) | ![Chat](previews/01b_ai_chat_sse.png) | ![Home](previews/02_home_119.png) | ![ER](previews/03_er_aed_mcp.png) |
