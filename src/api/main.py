from __future__ import annotations

from contextlib import asynccontextmanager
import os
from pathlib import Path
import sys
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from config.settings import get_settings
from src.api.routes import router as v1_router
from src.mcp_server.tools import get_cached_retriever
from src.services.protocol_lookup import load_emergency_protocols
from src.services.session_store import SessionStore
from src.utils.logger import get_logger

logger = get_logger(__name__)


def _should_prewarm() -> bool:
    flag = (os.getenv("PREWARM_RETRIEVER") or "false").strip().lower()
    return flag in {"1", "true", "yes", "on"}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """서버 시작 시 정형 프로토콜 로드 및 선택적 Retriever 프리워밍을 수행합니다."""
    settings = get_settings()
    load_emergency_protocols()
    if _should_prewarm() and getattr(app.state, "retriever", None) is None:
        try:
            logger.info("FastAPI 시작 시 Retriever 프리워밍 수행 중...")
            app.state.retriever = get_cached_retriever(settings)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Retriever 프리워밍 건너뜀: %s", exc)
    yield


def create_app() -> FastAPI:
    """FastAPI 애플리케이션 인스턴스를 생성합니다."""
    app = FastAPI(
        title="응급처치 공식 문서 기반 RAG + MCP API",
        description=(
            "질병관리청 2025년 한국 심폐소생술 가이드라인 및 국가건강정보포털 자료 기반 "
            "응급처치 RAG + MCP + 정형 프로토콜 API 서비스"
        ),
        version="1.0.0",
        lifespan=lifespan,
    )

    app.state.session_store = SessionStore()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(Exception)
    async def _unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("FastAPI 처리 중 예기치 않은 오류(path=%s): %s", request.url.path, exc)
        return JSONResponse(
            status_code=500,
            content={
                "error_code": "INTERNAL_SERVER_ERROR",
                "message": "서버 내부 오류가 발생했습니다. 실제 응급상황이라면 즉시 119에 신고하세요.",
            },
        )

    app.include_router(v1_router)
    return app


app = create_app()
