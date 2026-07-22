from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Sequence

import httpx

from app.core.config import settings


class LlmRequestError(RuntimeError):
    """LLM 请求失败异常。"""

    def __init__(self, status_code: int, message: str) -> None:
        """初始化 LLM 请求错误。

        参数:
            status_code: HTTP 状态码。
            message: 错误消息。
        """
        super().__init__(message)
        self.status_code = status_code

    @property
    def retryable(self) -> bool:
        """判断当前错误是否适合重试。

        返回:
            当错误码属于临时故障或限流时返回 True。
        """
        return self.status_code in {408, 409, 425, 429} or 500 <= self.status_code < 600


class LlmService:
    """LLM 调用服务。"""

    def __init__(self) -> None:
        """初始化 LLM 服务配置。"""
        self.provider = settings.llm_provider.strip().lower()
        self.api_key = settings.dashscope_api_key.strip()
        self.base_url = settings.dashscope_base_url.rstrip("/")

    async def stream_answer(self, messages: Sequence[dict[str, str]]) -> AsyncIterator[str]:
        """调用 DashScope 流式接口并逐段输出模型回答。

        参数:
            messages: 发送给模型的对话消息列表，需包含 role 和 content。

        返回:
            按模型返回顺序产出的文本增量流。

        异常:
            ValueError: 当未配置 DashScope 或模型消息为空时抛出。
            RuntimeError: 当多次重试后仍然无法获取有效响应时抛出。
        """
        self._validate_config(messages)
        payload = {
            "model": settings.llm_model,
            "messages": list(messages),
            "stream": True,
            "temperature": 0.2,
            "top_p": 0.8,
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        request_url = f"{self.base_url}/chat/completions"
        last_error: Exception | None = None

        for attempt in range(settings.llm_max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=settings.llm_timeout_seconds) as client:
                    async with client.stream("POST", request_url, headers=headers, json=payload) as response:
                        if response.status_code >= 400:
                            raise LlmRequestError(response.status_code, await self._read_error_text(response))

                        async for chunk in self._iter_stream_text(response):
                            yield chunk
                        return
            except LlmRequestError as exc:
                last_error = exc
                if not exc.retryable or attempt >= settings.llm_max_retries:
                    break
            except (httpx.RequestError, httpx.TimeoutException) as exc:
                last_error = exc
                if attempt >= settings.llm_max_retries:
                    break

            await asyncio.sleep(self._backoff_seconds(attempt))

        if last_error is not None:
            raise RuntimeError(f"DashScope 流式调用失败: {last_error}") from last_error
        raise RuntimeError("DashScope 流式调用未返回任何内容")

    async def complete_text(
        self,
        messages: Sequence[dict[str, str]],
        *,
        temperature: float = 0.0,
        top_p: float = 0.2,
        max_tokens: int | None = None,
    ) -> str:
        """调用 DashScope 非流式接口并返回完整文本。

        参数:
            messages: 发送给模型的对话消息列表，需包含 role 和 content。
            temperature: 采样温度，意图识别等结构化任务应保持较低数值。
            top_p: 核采样范围，较低数值可以提升分类输出稳定性。
            max_tokens: 可选的最大输出 token 数，用于限制分类任务的输出长度。

        返回:
            模型返回的完整文本内容。

        异常:
            ValueError: 当未配置 DashScope 或模型消息为空时抛出。
            RuntimeError: 当多次重试后仍然无法获取有效响应时抛出。
        """
        self._validate_config(messages)
        payload = {
            "model": settings.llm_model,
            "messages": list(messages),
            "stream": False,
            "temperature": temperature,
            "top_p": top_p,
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        request_url = f"{self.base_url}/chat/completions"
        last_error: Exception | None = None

        for attempt in range(settings.llm_max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=settings.llm_timeout_seconds) as client:
                    response = await client.post(request_url, headers=headers, json=payload)
                    if response.status_code >= 400:
                        raise LlmRequestError(response.status_code, await self._read_error_text(response))
                    text = self._extract_completion_text(response.json()).strip()
                    if text:
                        return text
                    raise RuntimeError("DashScope 非流式调用未返回有效文本")
            except LlmRequestError as exc:
                last_error = exc
                if not exc.retryable or attempt >= settings.llm_max_retries:
                    break
            except (httpx.RequestError, httpx.TimeoutException, json.JSONDecodeError, RuntimeError) as exc:
                last_error = exc
                if attempt >= settings.llm_max_retries:
                    break

            await asyncio.sleep(self._backoff_seconds(attempt))

        if last_error is not None:
            raise RuntimeError(f"DashScope 非流式调用失败: {last_error}") from last_error
        raise RuntimeError("DashScope 非流式调用未返回任何内容")

    async def stream_text(self, text: str, chunk_size: int = 1) -> AsyncIterator[str]:
        """将本地文本按固定粒度异步流式输出。

        参数:
            text: 待输出的完整文本。
            chunk_size: 每次产出的字符数量，默认逐字输出。

        返回:
            与模型流式输出兼容的文本增量流。
        """
        if chunk_size <= 0:
            chunk_size = 1

        for index in range(0, len(text), chunk_size):
            yield text[index : index + chunk_size]
            await asyncio.sleep(0)

    def _validate_config(self, messages: Sequence[dict[str, str]]) -> None:
        """校验 LLM 调用所需的基础配置。

        参数:
            messages: 待发送给模型的消息列表。

        异常:
            ValueError: 当 provider、密钥或消息列表不合法时抛出。
        """
        if self.provider != "dashscope":
            raise ValueError(f"当前仅支持 dashscope provider，实际配置为: {settings.llm_provider}")
        if not self.api_key or self.api_key.startswith("replace_with_"):
            raise ValueError("DASHSCOPE_API_KEY 未配置，请先在 .env 中填写有效密钥")
        if not messages:
            raise ValueError("LLM 消息列表不能为空")

    async def _iter_stream_text(self, response: httpx.Response) -> AsyncIterator[str]:
        """解析 DashScope OpenAI 兼容流式响应中的文本增量。

        参数:
            response: 已建立的流式 HTTP 响应对象。

        返回:
            逐段产出的文本增量。
        """
        async for line in response.aiter_lines():
            if not line:
                continue
            if line.startswith("event:"):
                continue
            if not line.startswith("data:"):
                continue

            payload_text = line.removeprefix("data:").strip()
            if not payload_text or payload_text == "[DONE]":
                if payload_text == "[DONE]":
                    break
                continue

            try:
                payload = json.loads(payload_text)
            except json.JSONDecodeError:
                continue

            chunk = self._extract_delta_text(payload)
            if chunk:
                yield chunk

    def _extract_delta_text(self, payload: dict[str, object]) -> str:
        """从流式响应中提取单次文本增量。

        参数:
            payload: 单个 SSE 数据块解析后的 JSON 对象。

        返回:
            本次增量文本；若当前事件不包含文本则返回空字符串。
        """
        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices:
            return ""

        first_choice = choices[0]
        if not isinstance(first_choice, dict):
            return ""

        delta = first_choice.get("delta")
        if isinstance(delta, dict):
            content = delta.get("content")
            if isinstance(content, str) and content:
                return content

        message = first_choice.get("message")
        if isinstance(message, dict):
            content = message.get("content")
            if isinstance(content, str) and content:
                return content

        text = first_choice.get("text")
        if isinstance(text, str) and text:
            return text

        return ""

    def _extract_completion_text(self, payload: dict[str, object]) -> str:
        """从非流式响应中提取模型完整文本。

        参数:
            payload: DashScope OpenAI 兼容接口返回的 JSON 对象。

        返回:
            模型生成的完整文本；当响应结构不包含文本时返回空字符串。
        """
        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices:
            return ""

        first_choice = choices[0]
        if not isinstance(first_choice, dict):
            return ""

        message = first_choice.get("message")
        if isinstance(message, dict):
            content = message.get("content")
            if isinstance(content, str):
                return content

        text = first_choice.get("text")
        if isinstance(text, str):
            return text

        return ""

    async def _read_error_text(self, response: httpx.Response) -> str:
        """读取失败响应中的错误详情。

        参数:
            response: 失败的 HTTP 响应对象。

        返回:
            便于日志和前端提示的错误文本。
        """
        try:
            body = await response.aread()
            text = body.decode("utf-8", errors="ignore").strip()
        except Exception:  # noqa: BLE001
            text = ""

        if not text:
            return f"请求失败，HTTP {response.status_code}"

        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return f"请求失败，HTTP {response.status_code}: {text[:200]}"

        if isinstance(data, dict):
            error_message = data.get("message") or data.get("msg") or data.get("error")
            if isinstance(error_message, str) and error_message:
                return f"请求失败，HTTP {response.status_code}: {error_message}"
        return f"请求失败，HTTP {response.status_code}: {text[:200]}"

    def _backoff_seconds(self, attempt: int) -> float:
        """计算重试退避时间。

        参数:
            attempt: 当前重试次数，从 0 开始。

        返回:
            下一次重试前等待的秒数。
        """
        return min(2.0**attempt, 5.0)
