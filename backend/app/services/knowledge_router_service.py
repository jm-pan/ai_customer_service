from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.models.knowledge_document import KnowledgeDocument


@dataclass(frozen=True, slots=True)
class KnowledgeRoute:
    """虚拟知识库路由定义。

    属性:
        route_id: 路由唯一标识。
        label: 面向 Prompt 和日志展示的中文名称。
        intent_hints: 适合直接命中的用户意图。
        keywords: 路由相关关键词。
        file_names: 该虚拟知识库覆盖的种子文档或业务文档名。
        priority: 同分时的业务优先级，数字越大优先级越高。
    """

    route_id: str
    label: str
    intent_hints: tuple[str, ...]
    keywords: tuple[str, ...]
    file_names: tuple[str, ...]
    priority: int


@dataclass(frozen=True, slots=True)
class RouteScore:
    """单个知识库路由的命中结果。

    属性:
        route: 被命中的虚拟知识库路由。
        score: 路由匹配分数。
        matched_terms: 命中的意图或关键词。
        document_ids: 当前数据库中属于该路由的文档 ID。
    """

    route: KnowledgeRoute
    score: int
    matched_terms: tuple[str, ...]
    document_ids: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class RoutingPlan:
    """知识库路由计划。

    属性:
        selected_routes: 本次查询选中的路由得分列表。
        selected_document_ids: 本次优先检索的文档 ID。
        fallback_to_global: 未命中明确路由时是否直接使用全局知识库检索。
    """

    selected_routes: tuple[RouteScore, ...]
    selected_document_ids: tuple[int, ...]
    fallback_to_global: bool

    @property
    def route_labels(self) -> list[str]:
        """返回选中路由的中文名称。

        返回:
            当前路由计划中的路由名称列表；未命中时返回“全局知识库”。
        """
        labels = [score.route.label for score in self.selected_routes]
        return labels or ["全局知识库"]

    def contains_document(self, document_id: int) -> bool:
        """判断文档是否属于本次路由范围。

        参数:
            document_id: 待判断的知识文档 ID。

        返回:
            文档在路由范围内，或当前计划未命中明确路由并使用全局检索时返回 True。
        """
        return self.fallback_to_global or not self.selected_document_ids or document_id in self.selected_document_ids

    def document_priority(self, document_id: int) -> int:
        """计算文档在当前路由中的优先级。

        参数:
            document_id: 待评分的文档 ID。

        返回:
            文档在路由定义中越靠前，返回值越高；不属于路由时返回 0。
        """
        priority = 0
        for route_score in self.selected_routes:
            if document_id not in route_score.document_ids:
                continue
            index = route_score.document_ids.index(document_id)
            priority = max(priority, len(route_score.document_ids) - index)
        return priority

    def document_route_score(self, document_id: int) -> int:
        """返回文档所属命中路由的最高匹配分。

        参数:
            document_id: 待评分的文档 ID。

        返回:
            该文档在本次路由命中的最高路由分；未命中时返回 0。
        """
        score = 0
        for route_score in self.selected_routes:
            if document_id in route_score.document_ids:
                score = max(score, route_score.score)
        return score

    def summary_text(self) -> str:
        """生成路由摘要文本。

        返回:
            可写入 Prompt 的路由决策摘要。
        """
        if not self.selected_routes:
            return "未命中明确业务知识库，已启用全局知识库检索。"

        route_text = "；".join(
            f"{score.route.label}(分数:{score.score}, 命中:{'、'.join(score.matched_terms) or '无'})"
            for score in self.selected_routes
        )
        fallback_text = "直接全局检索" if self.fallback_to_global else "优先路由，证据不足时全局补充"
        return f"已路由到：{route_text}；策略：{fallback_text}。"


class KnowledgeRouterService:
    """多知识库路由服务。

    说明:
        当前阶段不强行增加数据库表，而是按文档名称、用户意图和问题关键词构造“虚拟知识库”。
        这样能先验证路由策略与 RAG 主链路的关系，后续如需支持后台创建知识库，可把这些路由定义迁移到 MySQL。
    """

    _ROUTES: tuple[KnowledgeRoute, ...] = (
        KnowledgeRoute(
            route_id="presales_product_info",
            label="售前咨询 / 产品信息（操作指南）",
            intent_hints=("售前咨询",),
            keywords=(
                "产品",
                "功能",
                "版本",
                "规格",
                "参数",
                "怎么用",
                "如何使用",
                "操作",
                "入口",
                "支持",
                "适用场景",
            ),
            file_names=("presales_product_info_guide.md",),
            priority=90,
        ),
        KnowledgeRoute(
            route_id="presales_pricing_policy",
            label="售前咨询 / 价格政策（政策说明）",
            intent_hints=("售前咨询",),
            keywords=("价格", "多少钱", "费用", "套餐", "报价", "折扣", "优惠", "优惠券", "优惠券退", "退优惠券", "补券", "券退回", "会不会退", "续费", "升级", "差价", "发票", "税率", "赠品", "赠送"),
            file_names=("presales_pricing_policy.txt",),
            priority=95,
        ),
        KnowledgeRoute(
            route_id="presales_purchase_process",
            label="售前咨询 / 购买流程（操作指南）",
            intent_hints=("售前咨询",),
            keywords=("购买", "下单", "支付", "付款", "开通", "试用", "合同", "收货信息", "优惠券", "订单确认", "购买流程", "重买"),
            file_names=("presales_purchase_process_guide.pdf",),
            priority=88,
        ),
        KnowledgeRoute(
            route_id="order_query",
            label="订单管理 / 订单查询（操作指南）",
            intent_hints=("订单管理",),
            keywords=("订单查询", "查订单", "订单状态", "订单编号", "支付状态", "发货状态", "订单详情", "查不到订单"),
            file_names=("order_query_guide.md",),
            priority=92,
        ),
        KnowledgeRoute(
            route_id="order_modify",
            label="订单管理 / 订单修改（操作指南）",
            intent_hints=("订单管理",),
            keywords=("修改订单", "改订单", "改地址", "修改地址", "改收货地址", "收货地址", "下单", "改电话", "改收货人", "改规格", "改数量", "改发票", "备注", "合并发货"),
            file_names=("order_modify_guide.txt",),
            priority=95,
        ),
        KnowledgeRoute(
            route_id="order_cancel",
            label="订单管理 / 订单取消（政策说明）",
            intent_hints=("订单管理",),
            keywords=("取消订单", "取消", "撤单", "不想要", "退款", "重买", "取消规则", "已发货取消", "拦截", "拒收", "取消时效", "取消费用"),
            file_names=("order_cancel_policy.pdf",),
            priority=100,
        ),
        KnowledgeRoute(
            route_id="logistics_query",
            label="物流配送 / 物流查询（操作指南）",
            intent_hints=("物流配送",),
            keywords=("物流查询", "查物流", "快递单号", "运单号", "配送轨迹", "揽收", "中转", "派送", "签收", "物流状态"),
            file_names=("logistics_query_guide.md",),
            priority=90,
        ),
        KnowledgeRoute(
            route_id="logistics_delivery_time",
            label="物流配送 / 配送时效（政策说明）",
            intent_hints=("物流配送",),
            keywords=("配送时效", "多久送达", "多久能送到", "送到", "几天到", "到货时间", "同城", "跨省", "偏远地区", "节假日", "预约配送", "超时"),
            file_names=("logistics_delivery_time_policy.txt",),
            priority=96,
        ),
        KnowledgeRoute(
            route_id="logistics_exception",
            label="物流配送 / 物流异常（故障排查）",
            intent_hints=("物流配送",),
            keywords=("物流异常", "丢件", "破损", "少件", "错发", "拒收", "退回", "滞留", "签收未收到", "签收但没收到", "没收到", "补发", "直接补发", "延误", "理赔"),
            file_names=("logistics_exception_troubleshooting.pdf",),
            priority=98,
        ),
    )

    def available_routes(self) -> tuple[KnowledgeRoute, ...]:
        """返回当前系统支持的知识库路由定义。

        返回:
            可用于查询路由、上传分类和前端展示的路由定义列表。
        """
        return self._ROUTES

    def get_route(self, route_id: str | None) -> KnowledgeRoute | None:
        """按路由 ID 查询知识库路由定义。

        参数:
            route_id: 前端或服务端传入的路由标识。

        返回:
            找到时返回路由定义，否则返回 None。
        """
        if not route_id:
            return None
        return next((route for route in self._ROUTES if route.route_id == route_id), None)

    def route(
        self,
        question: str,
        intent: str | None,
        documents: list[KnowledgeDocument],
        preferred_route_ids: Sequence[str] | None = None,
    ) -> RoutingPlan:
        """根据问题和意图生成知识库路由计划。

        参数:
            question: 用户当前问题。
            intent: 当前问题已识别的用户意图。
            documents: 当前可见知识文档列表。
            preferred_route_ids: LLM 意图识别给出的叶子知识库路由 ID，用于提升对应业务库优先级。

        返回:
            包含选中路由、文档范围和全局兜底策略的路由计划。
        """
        document_ids_by_name = {document.file_name: document.id for document in documents}
        document_ids_by_route: dict[str, list[int]] = {}
        for document in documents:
            if not document.route_id:
                continue
            document_ids_by_route.setdefault(document.route_id, []).append(document.id)
        scored_routes = [
            route_score
            for route_score in (
                self._score_route(route, question, intent, document_ids_by_name, document_ids_by_route, preferred_route_ids)
                for route in self._ROUTES
            )
            if route_score.score > 0 and route_score.document_ids
        ]
        scored_routes.sort(key=lambda item: (item.score, item.route.priority), reverse=True)
        keyword_scored_routes = [route_score for route_score in scored_routes if self._has_keyword_match(route_score, intent)]
        selection_pool = keyword_scored_routes or scored_routes

        selected_routes = tuple(selection_pool[:4])
        selected_document_ids = tuple(
            dict.fromkeys(
                document_id
                for route_score in selected_routes
                for document_id in route_score.document_ids
            )
        )
        return RoutingPlan(
            selected_routes=selected_routes,
            selected_document_ids=selected_document_ids,
            fallback_to_global=not selected_routes,
        )

    def _has_keyword_match(self, route_score: RouteScore, intent: str | None) -> bool:
        """判断路由命中是否包含叶子业务关键词。

        参数:
            route_score: 单条路由评分结果。
            intent: 当前问题的大类意图。

        返回:
            只要命中项中存在非意图关键词就返回 True；仅靠大类意图命中时返回 False。
        """
        return any(matched_term != intent for matched_term in route_score.matched_terms)

    def _score_route(
        self,
        route: KnowledgeRoute,
        question: str,
        intent: str | None,
        document_ids_by_name: dict[str, int],
        document_ids_by_route: dict[str, list[int]],
        preferred_route_ids: Sequence[str] | None = None,
    ) -> RouteScore:
        """计算单个路由与当前问题的匹配分。

        参数:
            route: 待评分的路由定义。
            question: 用户当前问题。
            intent: 当前问题已识别的用户意图。
            document_ids_by_name: 文档名到文档 ID 的映射。
            document_ids_by_route: 路由 ID 到文档 ID 列表的映射。
            preferred_route_ids: LLM 意图识别给出的叶子知识库路由 ID。

        返回:
            单个路由的评分结果。
        """
        normalized_question = question.lower()
        matched_terms: list[str] = []
        score = 0
        preferred_route_id_set = set(preferred_route_ids or [])

        if route.route_id in preferred_route_id_set:
            score += 12
            matched_terms.append("LLM路由")

        if intent and intent in route.intent_hints:
            score += 8
            matched_terms.append(intent)

        for keyword in route.keywords:
            if keyword.lower() in normalized_question:
                score += 3 if len(keyword) >= 3 else 2
                matched_terms.append(keyword)

        document_ids = tuple(
            dict.fromkeys(
                [
                document_ids_by_name[file_name]
                for file_name in route.file_names
                if file_name in document_ids_by_name
                ]
                + document_ids_by_route.get(route.route_id, [])
            )
        )
        return RouteScore(
            route=route,
            score=score,
            matched_terms=tuple(dict.fromkeys(matched_terms)),
            document_ids=document_ids,
        )
