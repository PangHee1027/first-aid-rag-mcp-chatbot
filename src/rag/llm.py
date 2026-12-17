from __future__ import annotations

from typing import Any, Callable, Protocol

from config.settings import Settings, get_settings
from src.utils.exceptions import ConfigurationError, ModelInferenceError
from src.utils.logger import get_logger

logger = get_logger(__name__)


class LLMClientProtocol(Protocol):
    """RAG 파이프라인에서 사용하는 최소 LLM 호출 인터페이스."""

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        """시스템/사용자 프롬프트를 전달해 생성 텍스트를 반환합니다."""
        ...


class OpenAIChatClient:
    """OpenAI Chat API(`langchain-openai` 우선, 미설치 시 `openai` SDK) 기반 클라이언트.

    `gpt-6-luna` 등 추론 지원 모델에서는 `reasoning_effort="none"`을 전달해
    추론 지연을 끄고 빠르고 일관된 근거 기반 답변을 생성합니다.
    """

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str = "gpt-6-luna",
        reasoning_effort: str | None = "none",
        temperature: float = 0.0,
        timeout_sec: float = 30.0,
    ) -> None:
        self.api_key = api_key
        self.model_name = model_name
        self.reasoning_effort = reasoning_effort
        self.temperature = temperature
        self.timeout_sec = timeout_sec
        self._backend: str | None = None
        self._client: Any = None

    def _ensure_client(self) -> None:
        if self._client is not None:
            return

        if not self.api_key or "your_openai_api_key" in self.api_key.lower():
            raise ConfigurationError(
                message="유효한 OPENAI_API_KEY가 설정되지 않았습니다.",
                user_message=".env 파일에 실제 OPENAI_API_KEY를 입력한 뒤 다시 시도해 주세요.",
            )

        import httpx

        http_client = httpx.Client(
            timeout=httpx.Timeout(self.timeout_sec, connect=5.0),
            limits=httpx.Limits(keepalive_expiry=15.0, max_keepalive_connections=10),
        )

        try:
            from langchain_openai import ChatOpenAI

            kwargs: dict[str, Any] = {
                "api_key": self.api_key,
                "model": self.model_name,
                "temperature": self.temperature,
                "timeout": self.timeout_sec,
                "max_retries": 2,
                "http_client": http_client,
            }
            if self.reasoning_effort is not None:
                kwargs["reasoning_effort"] = self.reasoning_effort

            self._client = ChatOpenAI(**kwargs)
            self._backend = "langchain_openai"
            return
        except ImportError:
            pass

        try:
            from openai import OpenAI

            self._client = OpenAI(
                api_key=self.api_key,
                timeout=self.timeout_sec,
                max_retries=2,
                http_client=http_client,
            )
            self._backend = "openai_sdk"
            return
        except ImportError as exc:
            raise ConfigurationError(
                message="langchain-openai 또는 openai 패키지가 설치되어 있지 않습니다.",
                user_message="OpenAI 연동을 위해 `pip install langchain-openai openai`를 실행해 주세요.",
            ) from exc

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        self._ensure_client()
        try:
            if self._backend == "langchain_openai":
                from langchain_core.messages import HumanMessage, SystemMessage

                response = self._client.invoke(
                    [
                        SystemMessage(content=system_prompt),
                        HumanMessage(content=user_prompt),
                    ]
                )
                content = getattr(response, "content", "")
                if isinstance(content, list):
                    text = "\n".join(
                        str(part.get("text", part)) if isinstance(part, dict) else str(part)
                        for part in content
                    ).strip()
                else:
                    text = str(content).strip()
                if not text:
                    raise ModelInferenceError("OpenAI 모델이 빈 응답을 반환했습니다.")
                return text

            create_kwargs: dict[str, Any] = {
                "model": self.model_name,
                "temperature": self.temperature,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
            if self.reasoning_effort is not None:
                create_kwargs["reasoning_effort"] = self.reasoning_effort

            response = self._client.chat.completions.create(**create_kwargs)
            text = (response.choices[0].message.content or "").strip()
            if not text:
                raise ModelInferenceError("OpenAI 모델이 빈 응답을 반환했습니다.")
            return text

        except (ConfigurationError, ModelInferenceError):
            raise
        except Exception as exc:  # noqa: BLE001
            logger.error("OpenAI API 호출 실패(model=%s): %s", self.model_name, exc)
            raise ModelInferenceError(
                message=f"OpenAI 모델({self.model_name}) 호출 실패: {exc}",
                details={"model_name": self.model_name},
            ) from exc

    @staticmethod
    def _extract_chunk_text(content: Any) -> str:
        if content is None:
            return ""
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts: list[str] = []
            for part in content:
                if isinstance(part, dict):
                    parts.append(str(part.get("text", "")))
                else:
                    parts.append(str(part))
            return "".join(parts)
        return str(content)

    def stream_complete(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        on_token: Callable[[str], None] | None = None,
    ) -> str:
        """토큰 단위로 응답을 스트리밍하며 `on_token` 콜백으로 델타를 전달하고 전체 텍스트를 반환합니다."""
        self._ensure_client()
        collected: list[str] = []
        try:
            if self._backend == "langchain_openai":
                from langchain_core.messages import HumanMessage, SystemMessage

                stream_iter = self._client.stream(
                    [
                        SystemMessage(content=system_prompt),
                        HumanMessage(content=user_prompt),
                    ]
                )
                for chunk in stream_iter:
                    delta = self._extract_chunk_text(getattr(chunk, "content", ""))
                    if delta:
                        collected.append(delta)
                        if on_token is not None:
                            on_token(delta)
                text = "".join(collected).strip()
                if not text:
                    raise ModelInferenceError("OpenAI 모델이 빈 스트리밍 응답을 반환했습니다.")
                return text

            create_kwargs: dict[str, Any] = {
                "model": self.model_name,
                "temperature": self.temperature,
                "stream": True,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }
            if self.reasoning_effort is not None:
                create_kwargs["reasoning_effort"] = self.reasoning_effort

            stream_resp = self._client.chat.completions.create(**create_kwargs)
            for chunk in stream_resp:
                choices = getattr(chunk, "choices", None) or []
                if not choices:
                    continue
                delta_obj = getattr(choices[0], "delta", None)
                delta = getattr(delta_obj, "content", None) or ""
                if delta:
                    collected.append(delta)
                    if on_token is not None:
                        on_token(delta)
            text = "".join(collected).strip()
            if not text:
                raise ModelInferenceError("OpenAI 모델이 빈 스트리밍 응답을 반환했습니다.")
            return text

        except (ConfigurationError, ModelInferenceError):
            raise
        except Exception as exc:  # noqa: BLE001
            logger.error("OpenAI 스트리밍 API 호출 실패(model=%s): %s", self.model_name, exc)
            raise ModelInferenceError(
                message=f"OpenAI 모델({self.model_name}) 스트리밍 호출 실패: {exc}",
                details={"model_name": self.model_name},
            ) from exc


def build_llm_client(
    settings: Settings | None = None,
    *,
    model_name: str | None = None,
) -> OpenAIChatClient | None:
    """설정에 유효한 OpenAI API 키가 있으면 `OpenAIChatClient`를 반환하고, 없으면 `None`을 반환합니다."""
    cfg = settings or get_settings()
    if not cfg.llm.has_valid_openai_api_key:
        return None
    return OpenAIChatClient(
        api_key=cfg.llm.openai_api_key,
        model_name=model_name or cfg.llm.base_llm_model,
        reasoning_effort=cfg.llm.llm_reasoning_effort,
        temperature=cfg.llm.llm_temperature,
        timeout_sec=cfg.llm.llm_timeout_sec,
    )
