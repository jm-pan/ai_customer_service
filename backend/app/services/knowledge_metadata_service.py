from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from app.models.knowledge_document import KnowledgeDocument
from app.services.knowledge_router_service import KnowledgeRoute, KnowledgeRouterService


@dataclass(frozen=True, slots=True)
class KnowledgeDocumentMetadata:
    """知识文档展示与路由元数据。

    属性:
        display_name: 面向客服和管理员展示的中文文档名。
        route_id: 文档归属的知识库路由 ID。
        route_label: 文档归属的中文知识库路由名称。
        assignment_strategy: 元数据来源，包括 manual、file_name、content、fallback。
    """

    display_name: str
    route_id: str | None
    route_label: str
    assignment_strategy: str


class KnowledgeMetadataService:
    """知识库文档中文名与路由归属服务。

    说明:
        当前实现采用“手动选择优先、文件名规则其次、内容关键词兜底”的确定性策略。
        后续如需接入 LLM 命名，可在 fallback 分支后挂异步补全任务，避免上传链路被模型延迟阻塞。
    """

    _FILE_DISPLAY_NAMES: dict[str, str] = {
        "presales_product_info_guide.md": "产品信息操作指南",
        "presales_pricing_policy.txt": "价格政策说明",
        "presales_purchase_process_guide.pdf": "购买流程操作指南",
        "order_query_guide.md": "订单查询操作指南",
        "order_modify_guide.txt": "订单修改操作指南",
        "order_cancel_policy.pdf": "订单取消政策说明",
        "logistics_query_guide.md": "物流查询操作指南",
        "logistics_delivery_time_policy.txt": "配送时效政策说明",
        "logistics_exception_troubleshooting.pdf": "物流异常故障排查",
    }

    _TOKEN_TRANSLATIONS: dict[str, str] = {
        "presales": "售前",
        "product": "产品",
        "info": "信息",
        "pricing": "价格",
        "price": "价格",
        "policy": "政策",
        "purchase": "购买",
        "process": "流程",
        "guide": "指南",
        "order": "订单",
        "query": "查询",
        "modify": "修改",
        "cancel": "取消",
        "logistics": "物流",
        "delivery": "配送",
        "time": "时效",
        "exception": "异常",
        "troubleshooting": "排查",
        "refund": "退款",
        "invoice": "发票",
        "coupon": "优惠券",
        "address": "地址",
    }

    def __init__(self) -> None:
        """初始化知识库元数据服务。"""
        self.router = KnowledgeRouterService()

    def available_route_options(self) -> list[dict[str, str]]:
        """返回前端上传表单可选择的知识库路由。

        返回:
            包含路由 ID、中文名称和业务大类的选项列表。
        """
        return [
            {
                "route_id": route.route_id,
                "route_label": route.label,
                "domain": route.label.split(" / ", maxsplit=1)[0],
            }
            for route in self.router.available_routes()
        ]

    def build_metadata(
        self,
        file_name: str,
        content_text: str = "",
        preferred_route_id: str | None = None,
        preferred_display_name: str | None = None,
    ) -> KnowledgeDocumentMetadata:
        """根据文件名、内容和用户选择生成知识库元数据。

        参数:
            file_name: 知识文档文件名。
            content_text: 已解析出的文档纯文本，用于自动路由兜底。
            preferred_route_id: 前端手动选择的路由 ID；为空或 auto 时自动识别。
            preferred_display_name: 前端手动填写的中文名；为空时自动生成。

        返回:
            文档中文名、路由归属和来源策略。
        """
        manual_route = self.router.get_route(None if preferred_route_id == "auto" else preferred_route_id)
        if manual_route:
            display_name = self._normalize_display_name(preferred_display_name) or self._build_display_name(file_name, manual_route)
            return KnowledgeDocumentMetadata(
                display_name=display_name,
                route_id=manual_route.route_id,
                route_label=manual_route.label,
                assignment_strategy="manual",
            )

        file_route = self._match_by_file_name(file_name)
        if file_route:
            display_name = self._normalize_display_name(preferred_display_name) or self._build_display_name(file_name, file_route)
            return KnowledgeDocumentMetadata(
                display_name=display_name,
                route_id=file_route.route_id,
                route_label=file_route.label,
                assignment_strategy="file_name",
            )

        content_route = self._match_by_content(file_name, content_text)
        if content_route:
            display_name = self._normalize_display_name(preferred_display_name) or self._build_display_name(file_name, content_route)
            return KnowledgeDocumentMetadata(
                display_name=display_name,
                route_id=content_route.route_id,
                route_label=content_route.label,
                assignment_strategy="content",
            )

        return KnowledgeDocumentMetadata(
            display_name=self._normalize_display_name(preferred_display_name) or self._translate_file_name(file_name),
            route_id=None,
            route_label="未分类知识库",
            assignment_strategy="fallback",
        )

    def build_document_item_metadata(self, document: KnowledgeDocument) -> KnowledgeDocumentMetadata:
        """为已有文档生成列表展示元数据。

        参数:
            document: 数据库中的知识文档实体。

        返回:
            优先使用持久化字段，缺失时按文件名规则补全的元数据。
        """
        if document.display_name and document.route_label:
            return KnowledgeDocumentMetadata(
                display_name=document.display_name,
                route_id=document.route_id,
                route_label=document.route_label,
                assignment_strategy="persisted",
            )
        return self.build_metadata(document.file_name)

    def _match_by_file_name(self, file_name: str) -> KnowledgeRoute | None:
        """按已知文件名匹配知识库路由。

        参数:
            file_name: 知识文档文件名。

        返回:
            匹配到的路由定义；未命中时返回 None。
        """
        normalized_name = file_name.strip()
        return next((route for route in self.router.available_routes() if normalized_name in route.file_names), None)

    def _match_by_content(self, file_name: str, content_text: str) -> KnowledgeRoute | None:
        """按文件名和正文关键词匹配知识库路由。

        参数:
            file_name: 知识文档文件名。
            content_text: 文档正文。

        返回:
            关键词得分最高的路由；无得分时返回 None。
        """
        haystack = f"{Path(file_name).stem} {content_text[:4000]}".lower()
        scored_routes: list[tuple[int, int, KnowledgeRoute]] = []
        for route in self.router.available_routes():
            score = sum(1 for keyword in route.keywords if keyword.lower() in haystack)
            if score <= 0:
                continue
            scored_routes.append((score, route.priority, route))
        if not scored_routes:
            return None
        scored_routes.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return scored_routes[0][2]

    def _build_display_name(self, file_name: str, route: KnowledgeRoute) -> str:
        """生成文档中文名。

        参数:
            file_name: 知识文档文件名。
            route: 文档归属路由。

        返回:
            已知种子文档使用固定中文名，自定义文档使用路由名称和文件名翻译兜底。
        """
        if file_name in self._FILE_DISPLAY_NAMES:
            return self._FILE_DISPLAY_NAMES[file_name]
        leaf_label = route.label.split(" / ", maxsplit=1)[-1]
        return f"{leaf_label} · {self._translate_file_name(file_name)}"

    def _translate_file_name(self, file_name: str) -> str:
        """将英文文件名转换为尽量可读的中文名。

        参数:
            file_name: 原始文件名。

        返回:
            根据常见业务词典翻译后的中文名；无法翻译时返回自定义知识文档。
        """
        stem = Path(file_name).stem.lower()
        tokens = [token for token in re.split(r"[_\-\s]+", stem) if token]
        translated_tokens = [self._TOKEN_TRANSLATIONS[token] for token in tokens if token in self._TOKEN_TRANSLATIONS]
        if translated_tokens:
            return "".join(translated_tokens)
        return "自定义知识文档"

    def _normalize_display_name(self, display_name: str | None) -> str:
        """清洗用户手动输入的中文名。

        参数:
            display_name: 前端传入的中文名。

        返回:
            去除多余空白且限制长度后的中文名。
        """
        normalized = re.sub(r"\s+", " ", display_name or "").strip()
        return normalized[:80]
