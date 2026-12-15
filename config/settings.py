from __future__ import annotations

from functools import lru_cache
import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE_PATH = PROJECT_ROOT / ".env"

# 프로젝트 루트의 .env를 로드하되, 이미 설정된 OS 환경변수는 덮어쓰지 않음
load_dotenv(dotenv_path=ENV_FILE_PATH, override=False)


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "no", "n", "off", ""}:
        return False
    raise ValueError(f"Invalid boolean environment value: '{value}'")


def _resolve_path(raw_path: str | None, default_rel: str) -> Path:
    target = (raw_path or "").strip() or default_rel
    path = Path(target)
    return path if path.is_absolute() else (PROJECT_ROOT / path)


class LLMConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    openai_api_key: str
    embedding_model: str = "text-embedding-3-large"
    embedding_device: str = "api"
    base_llm_model: str = "gpt-6-luna"
    llm_reasoning_effort: str | None = "none"
    llm_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    llm_timeout_sec: float = Field(default=30.0, gt=0.0, le=300.0)
    use_fine_tuned: bool = False
    ft_model_id: str | None = None
    ft_adapter_path: Path = Field(default_factory=lambda: PROJECT_ROOT / "models/ft_adapter")

    @property
    def active_llm_model(self) -> str:
        if self.use_fine_tuned and self.ft_model_id:
            return self.ft_model_id
        return self.base_llm_model

    @property
    def has_valid_openai_api_key(self) -> bool:
        key = (self.openai_api_key or "").strip()
        if not key:
            return False
        lowered = key.lower()
        placeholders = ("your_openai_api_key", "test-dummy-key", "test-key", "changeme", "dummy")
        if any(token in lowered for token in placeholders):
            return False
        return key.startswith("sk-") and len(key) >= 20

    @model_validator(mode="after")
    def validate_fine_tuning_config(self) -> "LLMConfig":
        if self.use_fine_tuned and not self.ft_model_id and not self.ft_adapter_path.exists():
            raise ValueError(
                "USE_FINE_TUNED=true이지만 FT_MODEL_ID가 비어 있고 FT_ADAPTER_PATH 경로도 존재하지 않습니다."
            )
        return self


class RetrievalConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    vector_db_type: Literal["chroma", "faiss"] = "chroma"
    vector_db_path: Path = Field(
        default_factory=lambda: PROJECT_ROOT / "data/vectorstore/chroma_openai_large_dev"
    )
    collection_name: str = "first_aid_text_embedding_3_large_dev"
    chunk_size: int = Field(default=800, ge=100, le=8000)
    chunk_overlap: int = Field(default=120, ge=0, le=2000)
    retrieval_top_k: int = Field(default=6, ge=1, le=50)
    rerank_top_k: int = Field(default=3, ge=1, le=20)
    similarity_threshold: float = Field(default=0.25, ge=0.0, le=1.0)
    min_relevance_score: float | None = Field(default=None, ge=0.0, le=1.0)
    max_rewrite_loops: int = Field(default=1, ge=0, le=5)

    @model_validator(mode="after")
    def validate_chunk_and_top_k(self) -> "RetrievalConfig":
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP은 CHUNK_SIZE보다 작아야 합니다.")
        if self.rerank_top_k > self.retrieval_top_k:
            raise ValueError("RERANK_TOP_K는 RETRIEVAL_TOP_K보다 클 수 없습니다.")
        if self.min_relevance_score is None:
            object.__setattr__(self, "min_relevance_score", self.similarity_threshold)
        elif self.similarity_threshold == 0.25 and self.min_relevance_score != 0.25:
            object.__setattr__(self, "similarity_threshold", self.min_relevance_score)
        return self


class MCPConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    enabled: bool = True
    transport: Literal["stdio", "streamable_http", "sse"] = "stdio"
    server_script: Path = Field(
        default_factory=lambda: PROJECT_ROOT / "src/mcp_server/server.py"
    )
    server_url: str = "http://127.0.0.1:8000/mcp"
    timeout_sec: float = Field(default=45.0, gt=0.0, le=300.0)
    max_retries: int = Field(default=2, ge=0, le=10)
    python_executable: str | None = None


class RuntimeConfig(BaseModel):
    model_config = ConfigDict(frozen=True)

    app_env: Literal["development", "staging", "production", "test"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_file_path: Path = Field(default_factory=lambda: PROJECT_ROOT / "logs/app.log")
    max_query_length: int = Field(default=1000, ge=10, le=20000)
    max_rewrite_loops: int = Field(default=1, ge=0, le=5)


class AppSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    project_root: Path = PROJECT_ROOT
    llm: LLMConfig
    retrieval: RetrievalConfig = Field(default_factory=RetrievalConfig)
    mcp: MCPConfig = Field(default_factory=MCPConfig)
    runtime: RuntimeConfig = Field(default_factory=RuntimeConfig)

    @field_validator("llm", mode="before")
    @classmethod
    def _build_llm(cls, value: object) -> object:
        if isinstance(value, LLMConfig):
            return value
        api_key = (os.getenv("OPENAI_API_KEY") or "").strip()
        app_env = (os.getenv("APP_ENV") or "development").strip().lower()
        if not api_key and app_env != "test":
            raise ValueError(
                "필수 환경변수 OPENAI_API_KEY가 설정되지 않았습니다. .env 파일을 확인해 주세요."
            )
        ft_model_id = (os.getenv("FT_MODEL_ID") or "").strip() or None
        raw_reasoning = os.getenv("LLM_REASONING_EFFORT")
        reasoning_effort = "none" if raw_reasoning is None else (raw_reasoning.strip() or None)
        return LLMConfig(
            openai_api_key=api_key or "test-dummy-key",
            embedding_model=(os.getenv("EMBEDDING_MODEL") or "text-embedding-3-large").strip(),
            embedding_device=(os.getenv("EMBEDDING_DEVICE") or "api").strip(),
            base_llm_model=(os.getenv("BASE_LLM_MODEL") or "gpt-6-luna").strip(),
            llm_reasoning_effort=reasoning_effort,
            llm_temperature=float(os.getenv("LLM_TEMPERATURE", "0.0")),
            llm_timeout_sec=float(os.getenv("LLM_TIMEOUT_SEC", "30")),
            use_fine_tuned=_parse_bool(os.getenv("USE_FINE_TUNED"), default=False),
            ft_model_id=ft_model_id,
            ft_adapter_path=_resolve_path(os.getenv("FT_ADAPTER_PATH"), "models/ft_adapter"),
        )

    @field_validator("retrieval", mode="before")
    @classmethod
    def _build_retrieval(cls, value: object) -> object:
        if isinstance(value, RetrievalConfig):
            return value
        db_type = (os.getenv("VECTOR_DB_TYPE") or "chroma").strip().lower()
        sim_threshold = float(os.getenv("SIMILARITY_THRESHOLD", "0.25"))
        return RetrievalConfig(
            vector_db_type=db_type,  # type: ignore[arg-type]
            vector_db_path=_resolve_path(
                os.getenv("VECTOR_DB_PATH"), "data/vectorstore/chroma_openai_large_dev"
            ),
            collection_name=(
                os.getenv("VECTOR_DB_COLLECTION") or "first_aid_text_embedding_3_large_dev"
            ).strip(),
            chunk_size=int(os.getenv("CHUNK_SIZE", "800")),
            chunk_overlap=int(os.getenv("CHUNK_OVERLAP", "120")),
            retrieval_top_k=int(os.getenv("RETRIEVAL_TOP_K", "6")),
            rerank_top_k=int(os.getenv("RERANK_TOP_K", "3")),
            similarity_threshold=sim_threshold,
            min_relevance_score=sim_threshold,
            max_rewrite_loops=int(os.getenv("MAX_REWRITE_LOOPS", "1")),
        )

    @field_validator("mcp", mode="before")
    @classmethod
    def _build_mcp(cls, value: object) -> object:
        if isinstance(value, MCPConfig):
            return value
        transport = (os.getenv("MCP_TRANSPORT") or "stdio").strip().lower()
        py_exec = (os.getenv("MCP_PYTHON_EXECUTABLE") or "").strip() or None
        return MCPConfig(
            enabled=_parse_bool(os.getenv("MCP_ENABLED"), default=True),
            transport=transport,  # type: ignore[arg-type]
            server_script=_resolve_path(
                os.getenv("MCP_SERVER_SCRIPT"), "src/mcp_server/server.py"
            ),
            server_url=(os.getenv("MCP_SERVER_URL") or "http://127.0.0.1:8000/mcp").strip(),
            timeout_sec=float(os.getenv("MCP_TIMEOUT_SEC", "45")),
            max_retries=int(os.getenv("MCP_MAX_RETRIES", "2")),
            python_executable=py_exec,
        )

    @field_validator("runtime", mode="before")
    @classmethod
    def _build_runtime(cls, value: object) -> object:
        if isinstance(value, RuntimeConfig):
            return value
        app_env = (os.getenv("APP_ENV") or "development").strip().lower()
        log_level = (os.getenv("LOG_LEVEL") or "INFO").strip().upper()
        return RuntimeConfig(
            app_env=app_env,  # type: ignore[arg-type]
            log_level=log_level,  # type: ignore[arg-type]
            log_file_path=_resolve_path(os.getenv("LOG_FILE_PATH"), "logs/app.log"),
            max_query_length=int(os.getenv("MAX_QUERY_LENGTH", "1000")),
            max_rewrite_loops=int(os.getenv("MAX_REWRITE_LOOPS", "1")),
        )


Settings = AppSettings


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    """애플리케이션 전역에서 재사용할 설정 인스턴스를 반환합니다."""
    return AppSettings(
        llm={},  # type: ignore[arg-type]
        retrieval={},  # type: ignore[arg-type]
        mcp={},  # type: ignore[arg-type]
        runtime={},  # type: ignore[arg-type]
    )