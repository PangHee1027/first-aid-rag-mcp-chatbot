from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import json
import os
import sys
from typing import Any, Callable, Coroutine, TypeVar

from config.settings import MCPConfig, PROJECT_ROOT, get_settings
from src.utils.exceptions import (
    MCPConnectionError,
    MCPToolExecutionError,
    resolve_fallback_message,
)
from src.utils.logger import get_logger

logger = get_logger(__name__)

T = TypeVar("T")

FallbackFn = Callable[[str, dict[str, Any]], Any]


@dataclass
class MCPCallResult:
    """MCP Tool 또는 Resource 호출 결과."""

    success: bool
    source: str  # "mcp" | "fallback" | "disabled"
    data: Any = None
    error_code: str | None = None
    message: str = ""
    attempts: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


MCPToolResult = MCPCallResult


def _run_coro_sync(coro: Coroutine[Any, Any, T], timeout_sec: float) -> T:
    """동기 코드에서도 안전하게 비동기 코루틴을 실행합니다."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(asyncio.wait_for(coro, timeout=timeout_sec))

    # 이미 이벤트 루프가 실행 중인 환경에서는 별도 스레드에서 실행
    result_box: list[T] = []
    error_box: list[BaseException] = []

    def _runner() -> None:
        try:
            result_box.append(
                asyncio.run(asyncio.wait_for(coro, timeout=timeout_sec))
            )
        except BaseException as exc:  # noqa: BLE001
            error_box.append(exc)

    import threading

    worker = threading.Thread(target=_runner, daemon=True)
    worker.start()
    worker.join(timeout=timeout_sec + 2.0)

    if error_box:
        raise error_box[0]
    if not result_box:
        raise TimeoutError(f"MCP 작업이 {timeout_sec}초 내에 완료되지 않았습니다.")
    return result_box[0]


def _extract_mcp_payload(raw_result: Any) -> Any:
    """MCP SDK 응답 객체에서 텍스트/구조화 데이터를 추출합니다."""
    if raw_result is None:
        return None
    if isinstance(raw_result, (dict, list, str, int, float, bool)):
        return raw_result

    content = getattr(raw_result, "content", None)
    if isinstance(content, list) and content:
        texts: list[str] = []
        for item in content:
            text_val = getattr(item, "text", None)
            if isinstance(text_val, str):
                texts.append(text_val)
            elif isinstance(item, dict) and "text" in item:
                texts.append(str(item["text"]))
        joined = "\n".join(texts).strip()
        if joined:
            try:
                return json.loads(joined)
            except json.JSONDecodeError:
                return joined

    contents = getattr(raw_result, "contents", None)
    if isinstance(contents, list) and contents:
        texts = []
        for item in contents:
            text_val = getattr(item, "text", None)
            if isinstance(text_val, str):
                texts.append(text_val)
            elif isinstance(item, dict) and "text" in item:
                texts.append(str(item["text"]))
        joined = "\n".join(texts).strip()
        if joined:
            try:
                return json.loads(joined)
            except json.JSONDecodeError:
                return joined

    return str(raw_result)


class MCPClientWrapper:
    """MCP 서버 연동 및 재시도·폴백을 담당하는 클라이언트."""

    def __init__(
        self,
        config: MCPConfig | None = None,
        *,
        tool_invoker: Callable[[str, dict[str, Any]], Coroutine[Any, Any, Any] | Any] | None = None,
        resource_reader: Callable[[str], Coroutine[Any, Any, Any] | Any] | None = None,
        fallback_fn: FallbackFn | None = None,
    ) -> None:
        self.config = config or get_settings().mcp
        self._tool_invoker = tool_invoker
        self._resource_reader = resource_reader
        self._fallback_fn = fallback_fn

    def _build_stdio_server_params(self) -> Any:
        from mcp import StdioServerParameters

        env = dict(os.environ)
        existing_pp = env.get("PYTHONPATH", "")
        root_str = str(PROJECT_ROOT)
        if root_str not in existing_pp.split(os.pathsep):
            env["PYTHONPATH"] = f"{root_str}{os.pathsep}{existing_pp}" if existing_pp else root_str
        env.setdefault("PYTHONUTF8", "1")

        return StdioServerParameters(
            command=self.config.python_executable or sys.executable,
            args=[str(self.config.server_script)],
            env=env,
        )

    async def _default_stdio_call_tool(self, tool_name: str, arguments: dict[str, Any]) -> Any:
        from mcp import ClientSession
        from mcp.client.stdio import stdio_client

        server_params = self._build_stdio_server_params()
        async with stdio_client(server_params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                return await session.call_tool(tool_name, arguments=arguments)

    async def _default_stdio_read_resource(self, uri: str) -> Any:
        from mcp import ClientSession
        from mcp.client.stdio import stdio_client

        server_params = self._build_stdio_server_params()
        async with stdio_client(server_params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                return await session.read_resource(uri)

    async def _invoke_tool_once(self, tool_name: str, arguments: dict[str, Any]) -> Any:
        if self._tool_invoker is not None:
            outcome = self._tool_invoker(tool_name, arguments)
            if asyncio.iscoroutine(outcome):
                return await outcome
            return outcome

        if self.config.transport == "stdio":
            return await self._default_stdio_call_tool(tool_name, arguments)

        raise MCPConnectionError(
            message=f"지원하지 않거나 아직 구성되지 않은 MCP 전송 방식입니다: {self.config.transport}",
            details={"transport": self.config.transport, "url": self.config.server_url},
        )

    async def _read_resource_once(self, uri: str) -> Any:
        if self._resource_reader is not None:
            outcome = self._resource_reader(uri)
            if asyncio.iscoroutine(outcome):
                return await outcome
            return outcome

        if self.config.transport == "stdio":
            return await self._default_stdio_read_resource(uri)

        raise MCPConnectionError(
            message=f"지원하지 않거나 아직 구성되지 않은 MCP 전송 방식입니다: {self.config.transport}",
            details={"transport": self.config.transport, "url": self.config.server_url},
        )

    def call_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        *,
        fallback_fn: FallbackFn | None = None,
    ) -> MCPCallResult:
        """MCP Tool을 호출하고, 실패 시 재시도 후 폴백을 실행합니다."""
        args = dict(arguments or {})
        effective_fallback = fallback_fn or self._fallback_fn

        if not self.config.enabled:
            logger.info("MCP 비활성화 상태(MCP_ENABLED=false): tool=%s", tool_name)
            return self._run_fallback(
                target=tool_name,
                payload=args,
                fallback_fn=effective_fallback,
                source="disabled",
                reason="MCP 기능이 비활성화되어 있습니다.",
            )

        max_attempts = self.config.max_retries + 1
        last_exc: Exception | None = None

        for attempt in range(1, max_attempts + 1):
            try:
                raw = _run_coro_sync(
                    self._invoke_tool_once(tool_name, args),
                    timeout_sec=self.config.timeout_sec,
                )
                parsed = _extract_mcp_payload(raw)
                return MCPCallResult(
                    success=True,
                    source="mcp",
                    data=parsed,
                    message="MCP Tool 호출 성공",
                    attempts=attempt,
                    metadata={"tool_name": tool_name},
                )
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                logger.warning(
                    "MCP Tool 호출 실패(시도 %d/%d, tool=%s): %s",
                    attempt,
                    max_attempts,
                    tool_name,
                    exc,
                )

        wrapped_exc = MCPToolExecutionError(
            message=f"MCP Tool '{tool_name}' 호출이 {max_attempts}회 시도 후 실패했습니다: {last_exc}",
            details={"tool_name": tool_name, "attempts": max_attempts},
        )
        return self._run_fallback(
            target=tool_name,
            payload=args,
            fallback_fn=effective_fallback,
            source="fallback",
            reason=resolve_fallback_message(wrapped_exc),
            error_code=wrapped_exc.code,
            attempts=max_attempts,
        )

    def read_resource(
        self,
        uri: str,
        *,
        fallback_fn: FallbackFn | None = None,
    ) -> MCPCallResult:
        """MCP Resource를 읽고, 실패 시 재시도 후 폴백을 실행합니다."""
        effective_fallback = fallback_fn or self._fallback_fn

        if not self.config.enabled:
            logger.info("MCP 비활성화 상태(MCP_ENABLED=false): resource=%s", uri)
            return self._run_fallback(
                target=uri,
                payload={"uri": uri},
                fallback_fn=effective_fallback,
                source="disabled",
                reason="MCP 기능이 비활성화되어 있습니다.",
            )

        max_attempts = self.config.max_retries + 1
        last_exc: Exception | None = None

        for attempt in range(1, max_attempts + 1):
            try:
                raw = _run_coro_sync(
                    self._read_resource_once(uri),
                    timeout_sec=self.config.timeout_sec,
                )
                parsed = _extract_mcp_payload(raw)
                return MCPCallResult(
                    success=True,
                    source="mcp",
                    data=parsed,
                    message="MCP Resource 조회 성공",
                    attempts=attempt,
                    metadata={"uri": uri},
                )
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                logger.warning(
                    "MCP Resource 조회 실패(시도 %d/%d, uri=%s): %s",
                    attempt,
                    max_attempts,
                    uri,
                    exc,
                )

        wrapped_exc = MCPConnectionError(
            message=f"MCP Resource '{uri}' 조회가 {max_attempts}회 시도 후 실패했습니다: {last_exc}",
            details={"uri": uri, "attempts": max_attempts},
        )
        return self._run_fallback(
            target=uri,
            payload={"uri": uri},
            fallback_fn=effective_fallback,
            source="fallback",
            reason=resolve_fallback_message(wrapped_exc),
            error_code=wrapped_exc.code,
            attempts=max_attempts,
        )

    def _run_fallback(
        self,
        *,
        target: str,
        payload: dict[str, Any],
        fallback_fn: FallbackFn | None,
        source: str,
        reason: str,
        error_code: str | None = None,
        attempts: int = 0,
    ) -> MCPCallResult:
        if fallback_fn is not None:
            try:
                fallback_data = fallback_fn(target, payload)
                return MCPCallResult(
                    success=True,
                    source="fallback",
                    data=fallback_data,
                    error_code=error_code,
                    message=f"폴백 핸들러로 대체 응답 확보 ({reason})",
                    attempts=attempts,
                    metadata={"target": target},
                )
            except Exception as fb_exc:  # noqa: BLE001
                logger.error("폴백 핸들러 실행 중 추가 오류 발생(target=%s): %s", target, fb_exc)

        return MCPCallResult(
            success=False,
            source=source,
            data=None,
            error_code=error_code,
            message=reason,
            attempts=attempts,
            metadata={"target": target},
        )