"""하위 호환용 모듈(`src.mcp_server.resources`로 통합됨)."""

from src.mcp_server.resources import (  # noqa: F401
    DEFAULT_CATALOG_PATH,
    DEFAULT_PREPROCESS_REPORT_PATH,
    get_catalog_resource_json,
    get_response_policy_json,
    read_preprocess_stats,
    read_source_catalog,
)
