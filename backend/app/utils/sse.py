from json import dumps
from typing import Any


class SseBuilder:
    """SSE 事件构造工具。

    说明:
        统一封装 SSE 字符串格式，避免各接口重复拼接导致事件格式不一致。
    """

    @staticmethod
    def build(event: str, data: dict[str, Any]) -> str:
        """构造标准 SSE 事件。

        参数:
            event: SSE 事件名称，例如 answer.delta。
            data: 需要 JSON 序列化后发送给前端的事件数据。

        返回:
            符合 text/event-stream 协议的事件字符串。
        """
        return f"event: {event}\ndata: {dumps(data, ensure_ascii=False)}\n\n"

    @staticmethod
    def comment(message: str) -> str:
        """构造 SSE 注释事件。

        参数:
            message: 仅用于保持连接或标记阶段的注释文本。

        返回:
            不会被前端业务解析的 SSE 注释字符串。
        """
        return f": {message}\n\n"
