from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import time
from typing import Any, Callable
import uuid

# `streamlit run app/ui_app.py` 실행 시 프로젝트 루트를 모듈 경로에 포함
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st

from app.backend_adapter import (
    fetch_emergency_facilities_api,
    reset_fastapi_session,
    run_fastapi_sse_pipeline,
    run_local_pipeline,
)
from config.settings import get_settings
from src.mcp_server.resources import get_catalog_resource_json
from src.mcp_server.tools import get_cached_retriever
from src.rag.graph import ProgressCallback, TokenCallback
from src.rag.schemas import Citation, ModelMode, QAResponse, UserQuery
from src.services.protocol_lookup import load_emergency_protocols
from src.utils.exceptions import (
    InputValidationError,
    ProjectError,
    resolve_fallback_message,
)
from src.utils.logger import get_logger

logger = get_logger(__name__)

QAPipelineRunner = Callable[[UserQuery], QAResponse]

DEMO_SCENARIOS: list[tuple[str, str]] = [
    ("🔴 119 레드플래그", "사람이 갑자기 의식이 없고 숨을 안 쉬어요. 어떻게 해야 하나요?"),
    ("❓ 모호 조건 되묻기", "목에 뭐가 걸렸어요"),
    ("🔥 화상 응급처치", "화상을 입었을 때 물집이 생겼다면 어떻게 해야 하나요?"),
    ("⚡ 경련 금기사항", "경련 발작을 일으키는 사람을 발견했을 때 해서는 안 되는 행동은 무엇인가요?"),
    ("🚫 도메인 외(OOD)", "오늘 강남역 맛집 추천해줘"),
]

QUICK_CARD_SITUATIONS: list[tuple[str, str]] = [
    ("cpr", "🫀 심폐소생술·AED"),
    ("choking", "🫁 기도폐쇄(질식)"),
    ("burns", "🔥 화상"),
    ("bleeding", "🩸 출혈·열상"),
    ("fracture", "🦴 골절"),
    ("seizure", "⚡ 경련·발작"),
    ("syncope", "💫 실신"),
    ("heat_illness", "☀️ 온열질환(열사병)"),
    ("sprain", "🦶 염좌(발목 삠)"),
    ("epistaxis", "👃 코피(비출혈)"),
    ("bites_stings", "🐍 독사·벌·동물 교상"),
    ("poisoning", "☠️ 독극물·중독"),
    ("head_trauma", "🧠 뇌진탕·두부외상"),
    ("hypoglycemia", "🍬 저혈당 응급처치"),
    ("dental_trauma", "🦷 치아외상(탈구)"),
    ("drowning", "🌊 익수(물놀이 사고)"),
]


def _validate_user_question(raw_question: str, max_length: int) -> str:
    """질의 문자열의 공백 및 최대 길이를 검증합니다."""
    cleaned = (raw_question or "").strip()
    if not cleaned:
        raise InputValidationError(
            message="질문이 비어 있습니다.",
            user_message="질문 내용을 입력해 주세요.",
        )
    if len(cleaned) > max_length:
        raise InputValidationError(
            message=f"질문 길이 초과({len(cleaned)} > {max_length}).",
            user_message=f"질문은 최대 {max_length}자 이내로 입력해 주세요.",
            details={"length": len(cleaned), "max_length": max_length},
        )
    return cleaned


def _default_qa_runner(
    query: UserQuery,
    *,
    use_stdio_mcp: bool = False,
    retriever: Any | None = None,
    retriever_loader: Any | None = None,
    enable_llm_grading: bool = True,
    progress_callback: ProgressCallback | None = None,
    token_callback: TokenCallback | None = None,
) -> QAResponse:
    return run_local_pipeline(
        query,
        use_stdio_mcp=use_stdio_mcp,
        retriever=retriever,
        retriever_loader=retriever_loader,
        enable_llm_grading=enable_llm_grading,
        progress_callback=progress_callback,
        token_callback=token_callback,
    )


def execute_qa_with_guard(
    raw_question: str,
    *,
    model_mode: ModelMode,
    runner: QAPipelineRunner | None = None,
    max_query_length: int | None = None,
    top_k: int | None = None,
    session_id: str | None = None,
    patient_context: dict[str, Any] | None = None,
    chat_history: list[dict[str, str]] | None = None,
) -> QAResponse:
    """입력 검증 및 예외 처리를 포함한 안전한 질의응답 실행 함수."""
    settings = get_settings()
    limit = max_query_length or settings.runtime.max_query_length
    model_name = (
        settings.llm.active_llm_model if model_mode == "fine_tuned" else settings.llm.base_llm_model
    )
    started = time.perf_counter()

    try:
        validated_q = _validate_user_question(raw_question, max_length=limit)
        user_query = UserQuery(
            question=validated_q,
            model_mode=model_mode,
            top_k=top_k,
            session_id=session_id,
            patient_context=dict(patient_context or {}),
            chat_history=list(chat_history or []),
        )
        active_runner = runner or _default_qa_runner
        response = active_runner(user_query)
        if response.latency_ms is None:
            response.latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
        return response

    except InputValidationError as exc:
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        logger.warning("입력 검증 실패: %s", exc.message)
        return QAResponse(
            question=(raw_question or "").strip(),
            answer=resolve_fallback_message(exc),
            citations=[],
            is_refused=True,
            refusal_reason=exc.code,
            route_taken="refuse",
            model_mode=model_mode,
            model_name=model_name,
            used_mcp=False,
            fallback_used=True,
            latency_ms=elapsed_ms,
            warnings=[exc.user_message],
        )

    except ProjectError as exc:
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        logger.error("프로젝트 예외 발생 [%s]: %s", exc.code, exc.message)
        return QAResponse(
            question=(raw_question or "").strip(),
            answer=resolve_fallback_message(exc),
            citations=[],
            is_refused=True,
            refusal_reason=exc.code,
            route_taken="refuse",
            model_mode=model_mode,
            model_name=model_name,
            used_mcp=False,
            fallback_used=True,
            latency_ms=elapsed_ms,
            warnings=[exc.user_message],
        )

    except Exception as exc:  # noqa: BLE001
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        logger.exception("예상치 못한 UI 실행 오류: %s", exc)
        return QAResponse(
            question=(raw_question or "").strip(),
            answer=resolve_fallback_message(exc),
            citations=[],
            is_refused=True,
            refusal_reason="UNEXPECTED_ERROR",
            route_taken="refuse",
            model_mode=model_mode,
            model_name=model_name,
            used_mcp=False,
            fallback_used=True,
            latency_ms=elapsed_ms,
            warnings=["일시적인 시스템 오류가 발생했습니다. 위급 시 즉시 119에 신고하세요."],
        )


@st.cache_resource(show_spinner="응급처치 임베딩 모델 및 ChromaDB 로딩 중(최초 1회)...")
def _load_streamlit_retriever() -> Any:
    return get_cached_retriever(get_settings())


def _inject_custom_css() -> None:
    st.markdown(
        """
        <style>
        .emergency-badge-critical {
            display: inline-block; padding: 3px 10px; border-radius: 999px;
            background: #fee2e2; color: #991b1b; font-weight: 700; font-size: 0.85rem;
        }
        .emergency-badge-urgent {
            display: inline-block; padding: 3px 10px; border-radius: 999px;
            background: #fef3c7; color: #92400e; font-weight: 700; font-size: 0.85rem;
        }
        .emergency-badge-standard {
            display: inline-block; padding: 3px 10px; border-radius: 999px;
            background: #dcfce7; color: #166534; font-weight: 700; font-size: 0.85rem;
        }
        .emergency-badge-clarify {
            display: inline-block; padding: 3px 10px; border-radius: 999px;
            background: #dbeafe; color: #1e40af; font-weight: 700; font-size: 0.85rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _render_severity_badge(resp: QAResponse) -> None:
    if resp.needs_clarification:
        st.markdown(
            '<span class="emergency-badge-clarify">❓ 핵심 조건 확인 필요</span>',
            unsafe_allow_html=True,
        )
    elif resp.call_119 or resp.emergency_level == "critical_119":
        st.markdown(
            '<span class="emergency-badge-critical">🔴 즉시 119 신고 권고</span>',
            unsafe_allow_html=True,
        )
    elif resp.emergency_level == "urgent":
        st.markdown(
            '<span class="emergency-badge-urgent">🟡 신속 응급처치 필요</span>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            '<span class="emergency-badge-standard">🟢 일반 응급 안내</span>',
            unsafe_allow_html=True,
        )


def _render_citations(citations: list[Citation]) -> None:
    if not citations:
        return
    with st.expander(f"근거 출처 보기 ({len(citations)}건)"):
        for idx, cite in enumerate(citations, start=1):
            score_str = f" | 유사도 {cite.score:.2f}" if cite.score is not None else ""
            page_str = f" | {cite.page}" if cite.page is not None else ""
            st.markdown(f"**[{idx}] {cite.doc_name}** (`{cite.source_type}`{page_str}{score_str})")
            if cite.snippet:
                st.caption(cite.snippet)
            if cite.chunk_id:
                st.caption(f"chunk_id: `{cite.chunk_id}`")


def _render_response_card(resp: QAResponse) -> None:
    _render_severity_badge(resp)

    if resp.red_flags:
        st.error("**119 레드플래그 감지:** " + " / ".join(resp.red_flags[:2]))

    if resp.is_refused:
        st.warning(resp.answer)
    else:
        st.markdown(resp.answer)

    if resp.contraindications and not resp.is_refused and not resp.needs_clarification:
        with st.expander("⚠️ 절대 주의 및 금기사항 요약", expanded=False):
            for item in resp.contraindications:
                st.markdown(f"- {item}")

    for warn in resp.warnings:
        st.info(warn)

    _render_citations(resp.citations)
    st.caption(
        f"경로: `{resp.route_taken}` | 모델: `{resp.model_name}` | "
        f"MCP: `{resp.used_mcp}` | 폴백: `{resp.fallback_used}` | "
        f"응답시간: `{(resp.latency_ms or 0.0):.1f} ms`"
    )


def _render_home_tab(protocols_data: dict[str, Any], *, api_base_url: str = "http://127.0.0.1:8000") -> None:
    st.subheader("🚨 즉시 119 신고가 필요한 대표 위험 징후 (레드플래그)")
    rf_rules = protocols_data.get("red_flag_rules") or []
    rf_cols = st.columns(2)
    for idx, rf in enumerate(rf_rules):
        with rf_cols[idx % 2]:
            with st.container(border=True):
                st.markdown(f"**[{rf.get('rule_id')}] {rf.get('name')}**")
                st.caption(rf.get("priority_action", ""))

    st.divider()
    st.subheader("⚡ 상황별 원클릭 공식 응급처치 프로토콜 (즉시 조회)")
    st.caption("LLM 대기 없이 검증된 정형 응급 기준·수치·금기사항을 바로 확인합니다.")

    proto_by_sit = {
        str(p.get("situation")): p for p in (protocols_data.get("protocols") or [])
    }

    if "selected_quick_sit" not in st.session_state:
        st.session_state["selected_quick_sit"] = "cpr"

    card_cols = st.columns(4)
    for idx, (sit_key, label) in enumerate(QUICK_CARD_SITUATIONS):
        if card_cols[idx % 4].button(label, key=f"quick_sit_{sit_key}", use_container_width=True):
            st.session_state["selected_quick_sit"] = sit_key

    selected_proto = proto_by_sit.get(st.session_state["selected_quick_sit"])
    if selected_proto:
        with st.container(border=True):
            level = selected_proto.get("emergency_level", "urgent")
            badge_txt = "🔴 즉시 119 우선" if level == "critical_119" else "🟡 신속 대응"
            st.markdown(f"### {selected_proto.get('title')}  ({badge_txt})")
            st.caption(
                f"공식 출처: `{selected_proto.get('source_doc_id')}` {selected_proto.get('source_doc')}"
            )

            metrics = selected_proto.get("key_metrics") or {}
            if metrics:
                st.markdown("**핵심 기준 수치**")
                for k, v in metrics.items():
                    st.markdown(f"- `{k}`: {v}")

            st.markdown("**단계별 응급처치**")
            for step_idx, step in enumerate(selected_proto.get("steps") or [], start=1):
                st.markdown(f"{step_idx}. {step}")

            contras = selected_proto.get("contraindications") or []
            if contras:
                st.warning("**절대 금기 및 주의사항**\n" + "\n".join(f"- {c}" for c in contras))

    st.divider()
    st.subheader("🏥 주변 응급실 · AED 위치 조회 (GPS 최단거리 / MCP 도구 연동)")
    st.caption(
        "MCP Tool(`find_emergency_rooms`, `find_nearby_aed`) 및 FastAPI `/api/v1/facilities/nearby`로 "
        "GPS 좌표(최단 거리순) 또는 시·도별 권역응급의료센터와 AED 위치를 조회합니다."
    )
    query_mode = st.radio(
        "조회 방식",
        options=["📍 GPS 현위치 (최단 거리순)", "🗺️ 행정구역 (시·도 / 시·군·구)"],
        horizontal=True,
        key="fac_query_mode",
    )

    gps_presets: dict[str, tuple[float, float]] = {
        "강남역 (서울 강남구)": (37.4979, 127.0276),
        "서울역 (서울 중구)": (37.5547, 126.9707),
        "수원역 (경기 수원시)": (37.2659, 127.0001),
        "부산역 (부산 동구)": (35.1152, 129.0422),
        "제주국제공항 (제주 제주시)": (33.5104, 126.4914),
    }

    sel_sido: str | None = None
    sel_sigungu: str | None = None
    sel_lat: float | None = None
    sel_lon: float | None = None

    if query_mode.startswith("📍"):
        g_col1, g_col2, g_col3, g_col4 = st.columns([2, 1.2, 1.2, 0.9])
        preset_name = g_col1.selectbox("위치 프리셋", options=list(gps_presets.keys()), index=0, key="fac_gps_preset")
        def_lat, def_lon = gps_presets[preset_name]
        sel_lat = g_col2.number_input("위도 (lat)", value=def_lat, format="%.4f", key=f"fac_lat_{preset_name}")
        sel_lon = g_col3.number_input("경도 (lon)", value=def_lon, format="%.4f", key=f"fac_lon_{preset_name}")
        lookup_clicked = g_col4.button("거리순 조회", use_container_width=True, key="fac_lookup_btn_gps")
    else:
        fac_col1, fac_col2, fac_col3 = st.columns([2, 2, 1])
        sido_options = [
            "서울특별시", "경기도", "인천광역시", "부산광역시", "대구광역시",
            "광주광역시", "대전광역시", "울산광역시", "세종특별자치시",
            "강원특별자치도", "충청북도", "충청남도", "전북특별자치도",
            "전라남도", "경상북도", "경상남도", "제주특별자치도",
        ]
        sel_sido = fac_col1.selectbox("시·도 선택", options=sido_options, index=0, key="fac_sido")
        sel_sigungu = fac_col2.text_input("시·군·구 (선택)", placeholder="예: 강남구, 수원시", key="fac_sigungu")
        lookup_clicked = fac_col3.button("지역 조회", use_container_width=True, key="fac_lookup_btn_region")

    if lookup_clicked:
        try:
            combined = fetch_emergency_facilities_api(
                "nearby",
                sido=sel_sido,
                sigungu=sel_sigungu,
                lat=sel_lat,
                lon=sel_lon,
                limit=5,
                api_base_url=api_base_url,
            )
            st.session_state["fac_lookup_result"] = {
                "er": combined["emergency_rooms"],
                "aed": combined["aeds"],
            }
        except Exception as exc:  # noqa: BLE001
            st.error(f"응급의료기관/AED 조회 실패: {exc}")

    fac_res = st.session_state.get("fac_lookup_result")
    if fac_res:
        res_c1, res_c2 = st.columns(2)
        er_data = fac_res["er"]
        aed_data = fac_res["aed"]
        with res_c1:
            with st.container(border=True):
                st.markdown(f"**응급의료기관 ({er_data.get('sido') or '현위치'})** · `{er_data.get('mode')}`")
                for f in er_data.get("facilities") or []:
                    dist_txt = f" · **{f.get('distance_km')} km**" if f.get("distance_km") is not None else ""
                    bed_txt = (
                        f" | 가용병상: `{f.get('available_er_beds')}`"
                        if f.get("available_er_beds") is not None
                        else ""
                    )
                    st.markdown(f"- **{f.get('name')}** ({f.get('tel', '-')}){dist_txt}{bed_txt}")
                    map_links = []
                    if f.get("kakao_map_url"):
                        map_links.append(f"[카카오맵]({f['kakao_map_url']})")
                    if f.get("naver_map_url"):
                        map_links.append(f"[네이버지도]({f['naver_map_url']})")
                    link_str = f" · {' | '.join(map_links)}" if map_links else ""
                    st.caption(f"{f.get('address', '')}{link_str}")
                st.caption(er_data.get("notice", ""))
        with res_c2:
            with st.container(border=True):
                st.markdown(f"**AED 위치 안내 ({aed_data.get('sido') or '현위치'})** · `{aed_data.get('mode')}`")
                if aed_data.get("aeds"):
                    for a in aed_data["aeds"]:
                        dist_txt = f" · **{a.get('distance_km')} km**" if a.get("distance_km") is not None else ""
                        st.markdown(f"- **{a.get('org')}** — {a.get('place')}{dist_txt}")
                        map_links = []
                        if a.get("kakao_map_url"):
                            map_links.append(f"[카카오맵]({a['kakao_map_url']})")
                        if a.get("naver_map_url"):
                            map_links.append(f"[네이버지도]({a['naver_map_url']})")
                        link_str = f" · {' | '.join(map_links)}" if map_links else ""
                        st.caption(f"{a.get('address', '')} ({a.get('tel', '-')}){link_str}")
                else:
                    for item in aed_data.get("common_aed_locations") or []:
                        st.markdown(f"- **{item.get('place_type')}**: {item.get('location_hint')}")
                st.caption(aed_data.get("notice", ""))


def _render_chat_tab(
    *,
    runner: QAPipelineRunner | None,
    api_base_url: str,
    session_id: str,
    top_k: int,
    enable_llm_grading: bool,
    patient_context: dict[str, Any],
) -> None:
    st.subheader("💬 AI 응급처치 상담 (멀티턴 RAG + MCP)")
    st.caption("예시 시나리오를 클릭하거나 아래 입력창에 응급상황을 자유롭게 입력해 보세요.")

    scen_cols = st.columns(len(DEMO_SCENARIOS))
    triggered_question: str | None = None
    for idx, (label, q_text) in enumerate(DEMO_SCENARIOS):
        if scen_cols[idx].button(label, key=f"demo_scen_{idx}", use_container_width=True):
            triggered_question = q_text

    # 대화 메시지는 전용 컨테이너에 렌더링해 새 메시지가 항상 하단 고정 입력창 위에 표시되도록 보장
    messages_container = st.container()
    with messages_container:
        for entry in st.session_state["chat_messages"]:
            with st.chat_message("user"):
                st.write(entry["question"])
            with st.chat_message("assistant"):
                _render_response_card(entry["response"])

    # 최상위 컨텍스트에서 호출해야 Streamlit이 입력창을 브라우저 최하단에 자동 고정함
    chat_input_val = st.chat_input("응급처치 질문을 입력하세요 (예: 화상 물집 대처 방법)")
    active_question = triggered_question or chat_input_val

    if active_question:
        history_for_model: list[dict[str, str]] = []
        for entry in st.session_state["chat_messages"][-6:]:
            history_for_model.append({"role": "user", "content": entry["question"]})
            history_for_model.append(
                {
                    "role": "assistant",
                    "content": entry["response"].answer,
                    "route_taken": entry["response"].route_taken,
                }
            )

        with messages_container:
            with st.chat_message("user"):
                st.write(active_question)

            with st.chat_message("assistant"):
                status_box = st.status("응급도 선분류 및 공식 근거 검색 중...", expanded=False)
                triage_placeholder = st.empty()
                stream_placeholder = st.empty()
                streamed_chunks: list[str] = []

                def _on_progress(stage: str, msg: str) -> None:
                    status_box.write(f"**[{stage}]** {msg}")

                def _on_triage(triage_data: dict[str, Any]) -> None:
                    level = str(triage_data.get("emergency_level") or "standard")
                    call_119 = bool(triage_data.get("call_119"))
                    red_flags = triage_data.get("red_flags") or []
                    if call_119 or level == "critical_119" or red_flags:
                        with triage_placeholder.container():
                            st.markdown(
                                '<span class="emergency-badge-critical">🔴 즉시 119 신고 권고</span>',
                                unsafe_allow_html=True,
                            )
                            if red_flags:
                                st.error(f"**119 레드플래그 즉시 감지:** {red_flags[0]}")
                            else:
                                st.error("**즉시 119에 신고하세요.** 아래 상세 응급처치를 준비 중입니다...")
                    elif level == "urgent":
                        with triage_placeholder.container():
                            st.markdown(
                                '<span class="emergency-badge-urgent">🟡 신속 응급처치 필요</span>',
                                unsafe_allow_html=True,
                            )

                def _on_token(delta: str) -> None:
                    if delta:
                        streamed_chunks.append(delta)
                        stream_placeholder.markdown("".join(streamed_chunks) + "▌")

                active_runner = runner
                if active_runner is None:
                    def _api_runner(q: UserQuery) -> QAResponse:
                        return run_fastapi_sse_pipeline(
                            q,
                            api_base_url=api_base_url,
                            enable_llm_grading=enable_llm_grading,
                            progress_callback=_on_progress,
                            token_callback=_on_token,
                            triage_callback=_on_triage,
                        )
                    active_runner = _api_runner

                response = execute_qa_with_guard(
                    active_question,
                    model_mode="base",
                    runner=active_runner,
                    max_query_length=get_settings().runtime.max_query_length,
                    top_k=top_k,
                    session_id=session_id,
                    patient_context=patient_context,
                    chat_history=history_for_model,
                )
                triage_placeholder.empty()
                stream_placeholder.empty()
                status_box.update(
                    label=f"완료 ({response.route_taken} · {(response.latency_ms or 0.0):.0f}ms)",
                    state="complete",
                    expanded=False,
                )
                _render_response_card(response)

        st.session_state["chat_messages"].append(
            {"question": active_question, "response": response}
        )


def _render_guide_tab(protocols_data: dict[str, Any]) -> None:
    st.subheader("📚 공식 원천 문서 카탈로그 (`catalog://documents`)")
    catalog_data = json.loads(get_catalog_resource_json())
    c1, c2, c3 = st.columns(3)
    c1.metric("등록 공식 문서", f"{catalog_data.get('total_documents', 0)}종")
    c2.metric("인덱싱 청크 수", f"{catalog_data.get('total_indexed_chunks', 0)}개")
    c3.metric("정형 응급 프로토콜", f"{len(protocols_data.get('protocols') or [])}종")

    docs = catalog_data.get("documents") or []
    st.dataframe(
        [
            {
                "문서 ID": d.get("doc_id"),
                "제목": d.get("title"),
                "분류": d.get("category"),
                "기관": d.get("publisher"),
                "청크 수": d.get("chunk_count"),
                "갱신일": d.get("updated_at"),
            }
            for d in docs
        ],
        use_container_width=True,
        hide_index=True,
    )

    st.divider()
    st.subheader("🔍 정형 프로토콜 · 금기사항 사전 검색")
    keyword = st.text_input("키워드 필터 (예: 물집, 영아, 아스피린, 경련, 119)", value="").strip().lower()
    protocols = protocols_data.get("protocols") or []
    for proto in protocols:
        blob = json.dumps(proto, ensure_ascii=False).lower()
        if keyword and keyword not in blob:
            continue
        with st.expander(
            f"[{proto.get('protocol_id')}] {proto.get('title')} — {proto.get('source_doc_id')}"
        ):
            st.markdown("**119 신고 기준:** " + " / ".join(proto.get("call_119_criteria") or []))
            st.markdown("**절차:**")
            for idx, s in enumerate(proto.get("steps") or [], start=1):
                st.markdown(f"{idx}. {s}")
            st.markdown("**주의·금기:** " + " / ".join(proto.get("contraindications") or []))


def _render_dashboard_tab() -> None:
    st.subheader("📊 시스템 평가 결과 및 세션 성능 대시보드")

    e2e_summary_path = PROJECT_ROOT / "data" / "processed" / "e2e_eval_summary.json"
    rag_summary_path = PROJECT_ROOT / "data" / "processed" / "rag_eval_summary.json"

    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown("#### 1) Golden QA 검색 평가 (`rag_eval_summary.json`)")
        if rag_summary_path.exists():
            rag_data = json.loads(rag_summary_path.read_text(encoding="utf-8"))
            top1 = rag_data.get("1", {})
            m1, m2, m3 = st.columns(3)
            m1.metric("Hit@1", f"{top1.get('hit@1', 0.0) * 100:.1f}%")
            m2.metric("Recall@1", f"{top1.get('recall@1', 0.0) * 100:.1f}%")
            m3.metric("MRR", f"{top1.get('mrr', 0.0):.3f}")
        else:
            st.info("검색 평가 리포트가 아직 생성되지 않았습니다.")

    with col_b:
        st.markdown("#### 2) E2E 시나리오 통합 평가 (`e2e_eval_summary.json`)")
        if e2e_summary_path.exists():
            e2e_data = json.loads(e2e_summary_path.read_text(encoding="utf-8"))
            e1, e2, e3 = st.columns(3)
            e1.metric("통과율", f"{e2e_data.get('passed', 0)}/{e2e_data.get('total', 0)}")
            e2.metric("정확도", f"{e2e_data.get('pass_rate', 0.0) * 100:.1f}%")
            e3.metric("평균 응답시간", f"{e2e_data.get('avg_latency_ms', 0.0):.1f} ms")
        else:
            st.info("`python scripts/run_e2e_eval.py` 실행 후 결과가 표시됩니다.")

    st.divider()
    st.markdown("#### 3) 현재 브라우저 세션 실행 통계")
    msgs = st.session_state.get("chat_messages") or []
    if not msgs:
        st.caption("아직 현재 세션에서 실행된 질의가 없습니다. 'AI 응급 상담' 탭에서 질문해 보세요.")
        return

    latencies = [float(m["response"].latency_ms or 0.0) for m in msgs]
    c119 = sum(1 for m in msgs if m["response"].call_119)
    route_counts: dict[str, int] = {}
    for m in msgs:
        r = m["response"].route_taken
        route_counts[r] = route_counts.get(r, 0) + 1

    s1, s2, s3, s4 = st.columns(4)
    s1.metric("세션 누적 질의", len(msgs))
    s2.metric("119 경보 건수", c119)
    s3.metric("평균 응답시간", f"{sum(latencies) / len(latencies):.1f} ms")
    s4.metric("실행 경로 종류", len(route_counts))

    st.dataframe(
        [
            {
                "질문": m["question"],
                "경로": m["response"].route_taken,
                "응급도": m["response"].emergency_level,
                "119": m["response"].call_119,
                "출처 수": len(m["response"].citations),
                "응답시간(ms)": m["response"].latency_ms,
            }
            for m in msgs
        ],
        use_container_width=True,
        hide_index=True,
    )


def render_app(runner: QAPipelineRunner | None = None) -> None:
    """Streamlit 멀티뷰 앱 레이아웃을 구성합니다."""
    settings = get_settings()
    st.set_page_config(
        page_title="응급처치 공식 RAG + MCP 챗봇",
        page_icon="🚑",
        layout="wide",
    )
    _inject_custom_css()

    if "chat_messages" not in st.session_state:
        st.session_state["chat_messages"] = []
    if "session_id" not in st.session_state:
        st.session_state["session_id"] = f"web_{uuid.uuid4().hex[:10]}"

    api_base_url = os.getenv("FASTAPI_BASE_URL", "http://127.0.0.1:8000").strip() or "http://127.0.0.1:8000"

    protocols_data = load_emergency_protocols()

    st.title("🚑 응급처치 공식 문서 기반 RAG + MCP 챗봇")
    st.caption(
        "질병관리청 2025년 한국 심폐소생술 가이드라인 & 국가건강정보포털 기반 | "
        "LangGraph 7노드 분기 · 정형 119 프로토콜 · MCP 서버 연동"
    )
    st.error(
        "응급 안내: 본 서비스는 공식 가이드라인 참고용이며 의학적 진단을 대체하지 않습니다. "
        "의식 소실·무호흡·대량 출혈·가슴통증·뇌졸중 의심 등 위급 시 즉시 **119**에 신고하세요."
    )

    with st.sidebar:
        st.header("환자·상황 컨텍스트")
        age_group = st.selectbox(
            "환자 연령대 (선택)",
            options=["선택 안 함", "성인", "소아(1세 이상)", "영아(1세 미만)", "고령"],
            index=0,
        )
        conditions = st.text_input("기저질환 (예: 천식, 뇌전증, 당뇨)", value="")
        allergies = st.text_input("알레르기 (예: 땅콩, 아스피린)", value="")
        patient_context: dict[str, Any] = {}
        if age_group != "선택 안 함":
            patient_context["age_group"] = age_group
        if conditions.strip():
            patient_context["conditions"] = conditions.strip()
        if allergies.strip():
            patient_context["allergies"] = allergies.strip()

        top_k = settings.retrieval.retrieval_top_k
        enable_llm_grading = True

        st.divider()
        key_status = (
            "설정됨 (OpenAI)"
            if settings.llm.has_valid_openai_api_key
            else "미설정 (정형+근거 요약 폴백)"
        )
        st.info(
            f"백엔드: `FastAPI SSE` (`{api_base_url}`)\n\n"
            f"LLM 모델: `{settings.llm.base_llm_model}` (reasoning=`{settings.llm.llm_reasoning_effort}`)\n\n"
            f"OpenAI 키: `{key_status}`\n\n"
            f"검색 엔진: `Hybrid (Top-{top_k} → 핵심 {settings.retrieval.rerank_top_k}건)`\n\n"
            f"임베딩: `{settings.llm.embedding_model}`"
        )

        if st.button("대화 이력 초기화", use_container_width=True):
            reset_fastapi_session(st.session_state["session_id"], api_base_url=api_base_url)
            st.session_state["chat_messages"] = []
            st.session_state["session_id"] = f"web_{uuid.uuid4().hex[:10]}"
            st.rerun()

    nav_options = [
        "💬 AI 응급 상담",
        "🏠 홈 · 119 빠른 대응",
        "📚 공식 가이드 · 금기 사전",
        "📊 평가 · 성능 대시보드",
    ]
    if "active_view" not in st.session_state:
        st.session_state["active_view"] = "💬 AI 응급 상담"

    if hasattr(st, "segmented_control"):
        selected_view = st.segmented_control(
            "화면 메뉴",
            options=nav_options,
            default=st.session_state["active_view"],
            label_visibility="collapsed",
        )
        if selected_view:
            st.session_state["active_view"] = selected_view
    else:
        st.session_state["active_view"] = st.radio(
            "화면 메뉴",
            options=nav_options,
            index=nav_options.index(st.session_state["active_view"]),
            horizontal=True,
            label_visibility="collapsed",
        )

    st.divider()

    active_view = st.session_state["active_view"]
    if active_view == "💬 AI 응급 상담":
        _render_chat_tab(
            runner=runner,
            api_base_url=api_base_url,
            session_id=st.session_state["session_id"],
            top_k=top_k,
            enable_llm_grading=enable_llm_grading,
            patient_context=patient_context,
        )
    elif active_view == "🏠 홈 · 119 빠른 대응":
        _render_home_tab(protocols_data, api_base_url=api_base_url)
    elif active_view == "📚 공식 가이드 · 금기 사전":
        _render_guide_tab(protocols_data)
    else:
        _render_dashboard_tab()


if __name__ == "__main__":
    render_app()
