from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from app.core.config import settings
from app.services.knowledge_router_service import KnowledgeRouterService
from app.services.llm_service import LlmService


@dataclass(slots=True)
class IntentAnalysis:
    """用户问题意图分析结果。

    属性:
        primary_intent: 一级意图，用于前端展示、会话标注和检索路由。
        secondary_intents: 可能同时涉及的其它一级意图，用于复合问题审计。
        leaf_routes: LLM 或规则识别出的叶子知识库路由 ID，用于缩小检索范围。
        confidence: 意图识别置信度，取值范围为 0 到 1。
        matched_keywords: 命中的业务关键词或 LLM 抽取的关键线索。
        risk_flags: 风险标记，例如敏感信息、投诉或需要人工确认。
        requires_human: 是否建议转人工或提示人工确认。
        strategy: 本次识别采用的策略，例如 rule、llm_hybrid 或 rule_fallback。
        reason: 简短识别依据，便于后台审计和问题排查。
    """

    primary_intent: str
    secondary_intents: list[str] = field(default_factory=list)
    leaf_routes: list[str] = field(default_factory=list)
    confidence: float = 0.0
    matched_keywords: list[str] = field(default_factory=list)
    risk_flags: list[str] = field(default_factory=list)
    requires_human: bool = False
    strategy: str = "rule"
    reason: str = ""

    def to_public_dict(self) -> dict[str, object]:
        """转换为可序列化的公开字典。

        返回:
            可写入消息详情、SSE 事件或日志的意图分析字段。
        """
        return {
            "primary_intent": self.primary_intent,
            "secondary_intents": self.secondary_intents,
            "leaf_routes": self.leaf_routes,
            "confidence": self.confidence,
            "matched_keywords": self.matched_keywords,
            "risk_flags": self.risk_flags,
            "requires_human": self.requires_human,
            "strategy": self.strategy,
            "reason": self.reason,
        }


class IntentService:
    """用户问题意图识别服务。

    说明:
        当前采用“规则初判 + LLM 结构化分类 + 规则兜底”的混合策略。规则层负责高精度召回和服务可用性兜底，
        LLM 层负责理解自然语言、多意图问题和叶子知识库路由，避免仅靠关键词造成误判。
    """

    _PRIMARY_INTENTS = ("售前咨询", "订单管理", "物流配送", "闲聊", "其他咨询")
    _FALLBACK_INTENT = "其他咨询"
    _MAX_LEAF_ROUTES = 4

    _INTENT_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
        (
            "订单管理",
            (
                "订单",
                "订单号",
                "订单编号",
                "查订单",
                "订单查询",
                "订单状态",
                "修改订单",
                "改订单",
                "改地址",
                "改收货人",
                "改电话",
                "取消订单",
                "撤单",
                "退款",
                "拒收",
            ),
        ),
        (
            "物流配送",
            (
                "物流",
                "快递",
                "配送",
                "发货",
                "运单",
                "运单号",
                "单号",
                "派送",
                "签收",
                "送达",
                "到货",
                "丢件",
                "少件",
                "破损",
                "错发",
                "延误",
                "滞留",
                "补发",
            ),
        ),
        (
            "售前咨询",
            (
                "产品",
                "功能",
                "价格",
                "多少钱",
                "套餐",
                "费用",
                "报价",
                "购买",
                "下单",
                "支付",
                "付款",
                "优惠",
                "优惠券",
                "续费",
                "升级",
                "版本",
                "专业版",
                "试用",
                "合同",
                "发票",
            ),
        ),
        (
            "闲聊",
            (
                "你好",
                "您好",
                "在吗",
                "谢谢",
                "感谢",
                "早上好",
                "下午好",
                "晚上好",
                "你是谁",
            ),
        ),
    )

    _RISK_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
        ("敏感信息", ("验证码", "密码", "身份证", "银行卡", "token", "api key", "密钥", "手机号", "电话")),
        ("投诉升级", ("投诉", "举报", "差评", "赔偿", "维权", "监管", "起诉")),
        ("人工处理", ("人工", "客服经理", "主管", "专员", "人工客服")),
    )

    _HUMAN_KEYWORDS = ("人工", "客服经理", "主管", "投诉", "举报", "起诉", "监管")

    def __init__(
        self,
        llm_service: LlmService | None = None,
        router_service: KnowledgeRouterService | None = None,
    ) -> None:
        """初始化意图识别服务。

        参数:
            llm_service: 可选的 LLM 服务实例，便于测试时注入模拟实现。
            router_service: 可选的知识库路由服务实例，用于读取叶子路由定义。
        """
        self.llm_service = llm_service or LlmService()
        self.router_service = router_service or KnowledgeRouterService()

    def classify(self, question: str) -> str:
        """兼容旧调用的同步规则分类方法。

        参数:
            question: 用户输入的原始问题。

        返回:
            规则初判得到的一级意图名称。
        """
        return self._analyze_by_rules(question).primary_intent

    async def analyze(self, question: str, use_llm: bool | None = None) -> IntentAnalysis:
        """识别用户问题的结构化意图。

        参数:
            question: 用户输入的原始问题。
            use_llm: 是否启用 LLM 分类；为空时读取环境变量 `INTENT_LLM_ENABLED`。

        返回:
            包含一级意图、叶子路由、置信度和风险标记的结构化分析结果。
        """
        rule_analysis = self._analyze_by_rules(question)
        if not self._should_use_llm(use_llm):
            rule_analysis.strategy = "rule_disabled"
            rule_analysis.reason = rule_analysis.reason or "LLM 意图识别未启用，使用规则初判结果。"
            return rule_analysis

        try:
            llm_analysis = await self._analyze_by_llm(question, rule_analysis)
        except Exception as exc:  # noqa: BLE001
            rule_analysis.strategy = "rule_fallback"
            rule_analysis.reason = f"LLM 意图识别不可用，已使用规则兜底：{str(exc)[:80]}"
            return rule_analysis

        return self._merge_analysis(rule_analysis, llm_analysis)

    def _should_use_llm(self, use_llm: bool | None) -> bool:
        """判断本次识别是否需要调用 LLM。

        参数:
            use_llm: 调用方显式传入的开关，优先级高于环境配置。

        返回:
            需要调用 LLM 时返回 True。
        """
        return settings.intent_llm_enabled if use_llm is None else use_llm

    def _analyze_by_rules(self, question: str) -> IntentAnalysis:
        """使用规则对用户问题进行初判。

        参数:
            question: 用户输入的原始问题。

        返回:
            规则层生成的意图分析结果，主要用于 LLM 提示和异常兜底。
        """
        normalized_question = question.strip().lower()
        if not normalized_question:
            return IntentAnalysis(primary_intent=self._FALLBACK_INTENT, strategy="rule", reason="问题为空，使用默认意图。")

        intent_scores: dict[str, int] = {}
        matched_keywords: list[str] = []
        for intent, keywords in self._INTENT_KEYWORDS:
            score, matched = self._score_keywords(normalized_question, keywords)
            if score <= 0:
                continue
            intent_scores[intent] = score
            matched_keywords.extend(matched)

        primary_intent = self._select_primary_intent(intent_scores)
        secondary_intents = self._select_secondary_intents(intent_scores, primary_intent)
        leaf_routes = self._select_rule_leaf_routes(normalized_question, primary_intent)
        risk_flags = self._match_risk_flags(normalized_question)
        confidence = self._estimate_rule_confidence(intent_scores, leaf_routes)

        return IntentAnalysis(
            primary_intent=primary_intent,
            secondary_intents=secondary_intents,
            leaf_routes=leaf_routes,
            confidence=confidence,
            matched_keywords=self._unique_texts(matched_keywords),
            risk_flags=risk_flags,
            requires_human=any(keyword in normalized_question for keyword in self._HUMAN_KEYWORDS),
            strategy="rule",
            reason="规则初判命中关键词。" if matched_keywords or leaf_routes else "未命中明确关键词，使用其他咨询兜底。",
        )

    async def _analyze_by_llm(self, question: str, rule_analysis: IntentAnalysis) -> IntentAnalysis:
        """调用 LLM 生成结构化意图识别结果。

        参数:
            question: 用户输入的原始问题。
            rule_analysis: 规则层初判结果，用作模型分类参考而不是硬约束。

        返回:
            LLM 输出并完成字段校验后的意图分析结果。
        """
        messages = self._build_llm_messages(question, rule_analysis)
        raw_text = await self.llm_service.complete_text(messages, temperature=0.0, top_p=0.2, max_tokens=600)
        return self._parse_llm_analysis(raw_text, rule_analysis)

    def _build_llm_messages(self, question: str, rule_analysis: IntentAnalysis) -> list[dict[str, str]]:
        """构造 LLM 意图识别提示词。

        参数:
            question: 用户输入的原始问题。
            rule_analysis: 规则层初判结果，用于提示模型关注候选业务域。

        返回:
            可直接发送给 LLM 的消息列表。
        """
        route_lines = [
            f"- {route.route_id}: {route.label}；关键词：{'、'.join(route.keywords[:12])}"
            for route in self.router_service.available_routes()
        ]
        system_prompt = (
            "你是企业智能客服系统的意图识别器，只负责分类，不回答用户问题。"
            "你必须输出严格 JSON，不要输出 Markdown、解释或多余文本。"
            "一级意图只能从“售前咨询、订单管理、物流配送、闲聊、其他咨询”中选择。"
            "leaf_routes 只能填写给定的 route_id，最多 4 个；复合问题可以返回多个叶子路由。"
            "如果用户问题包含验证码、密码、身份证、银行卡、密钥等敏感内容，必须在 risk_flags 中标记“敏感信息”。"
            "如果需要人工处理、投诉升级或证据不足以直接处理，requires_human 应为 true。"
        )
        user_prompt = (
            f"用户问题：{question}\n\n"
            f"规则初判：{json.dumps(rule_analysis.to_public_dict(), ensure_ascii=False)}\n\n"
            "可选叶子知识库路由：\n"
            f"{chr(10).join(route_lines)}\n\n"
            "请输出如下 JSON：\n"
            "{\n"
            '  "primary_intent": "售前咨询",\n'
            '  "secondary_intents": [],\n'
            '  "leaf_routes": ["presales_pricing_policy"],\n'
            '  "confidence": 0.86,\n'
            '  "matched_keywords": ["价格"],\n'
            '  "risk_flags": [],\n'
            '  "requires_human": false,\n'
            '  "reason": "不超过50字的中文依据"\n'
            "}"
        )
        return [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}]

    def _parse_llm_analysis(self, raw_text: str, rule_analysis: IntentAnalysis) -> IntentAnalysis:
        """解析并校验 LLM 输出的意图 JSON。

        参数:
            raw_text: LLM 原始输出文本。
            rule_analysis: 规则层初判结果，用于解析失败或字段缺失时兜底。

        返回:
            字段被规范化后的 LLM 意图分析结果。

        异常:
            ValueError: 当 LLM 输出无法解析为 JSON 时抛出。
        """
        payload = self._extract_json_payload(raw_text)
        primary_intent = self._normalize_primary_intent(payload.get("primary_intent"), rule_analysis.primary_intent)
        secondary_intents = self._normalize_intent_list(payload.get("secondary_intents"), primary_intent)
        leaf_routes = self._normalize_leaf_routes(payload.get("leaf_routes"))
        confidence = self._normalize_confidence(payload.get("confidence"), fallback=rule_analysis.confidence)
        matched_keywords = self._normalize_text_list(payload.get("matched_keywords"), limit=12)
        risk_flags = self._normalize_text_list(payload.get("risk_flags"), limit=8)
        reason = self._normalize_reason(payload.get("reason"))

        return IntentAnalysis(
            primary_intent=primary_intent,
            secondary_intents=secondary_intents,
            leaf_routes=leaf_routes,
            confidence=confidence,
            matched_keywords=matched_keywords,
            risk_flags=risk_flags,
            requires_human=bool(payload.get("requires_human", False)),
            strategy="llm",
            reason=reason or "LLM 已完成结构化意图识别。",
        )

    def _merge_analysis(self, rule_analysis: IntentAnalysis, llm_analysis: IntentAnalysis) -> IntentAnalysis:
        """合并规则和 LLM 的意图识别结果。

        参数:
            rule_analysis: 规则层初判结果。
            llm_analysis: LLM 结构化分类结果。

        返回:
            最终用于检索路由、消息持久化和前端展示的意图结果。
        """
        if llm_analysis.confidence < settings.intent_llm_confidence_threshold and rule_analysis.confidence >= llm_analysis.confidence:
            rule_analysis.strategy = "rule_low_llm_confidence"
            rule_analysis.risk_flags = self._unique_texts([*rule_analysis.risk_flags, *llm_analysis.risk_flags])
            rule_analysis.reason = f"LLM 置信度 {llm_analysis.confidence:.2f} 低于阈值，使用规则初判。"
            return rule_analysis

        return IntentAnalysis(
            primary_intent=llm_analysis.primary_intent,
            secondary_intents=self._unique_texts([*llm_analysis.secondary_intents, *rule_analysis.secondary_intents]),
            leaf_routes=self._unique_texts([*llm_analysis.leaf_routes, *rule_analysis.leaf_routes])[: self._MAX_LEAF_ROUTES],
            confidence=llm_analysis.confidence,
            matched_keywords=self._unique_texts([*rule_analysis.matched_keywords, *llm_analysis.matched_keywords]),
            risk_flags=self._unique_texts([*rule_analysis.risk_flags, *llm_analysis.risk_flags]),
            requires_human=rule_analysis.requires_human or llm_analysis.requires_human,
            strategy="llm_hybrid",
            reason=llm_analysis.reason,
        )

    def _score_keywords(self, normalized_question: str, keywords: tuple[str, ...]) -> tuple[int, list[str]]:
        """计算问题对一组关键词的命中分。

        参数:
            normalized_question: 已小写化的问题文本。
            keywords: 待匹配的关键词集合。

        返回:
            关键词总分和实际命中的关键词列表。
        """
        score = 0
        matched: list[str] = []
        for keyword in keywords:
            if keyword.lower() not in normalized_question:
                continue
            score += 3 if len(keyword) >= 3 else 2
            matched.append(keyword)
        return score, matched

    def _select_primary_intent(self, intent_scores: dict[str, int]) -> str:
        """选择最高分一级意图。

        参数:
            intent_scores: 一级意图到规则命中分的映射。

        返回:
            得分最高的一级意图；无命中时返回其他咨询。
        """
        if not intent_scores:
            return self._FALLBACK_INTENT
        return max(intent_scores.items(), key=lambda item: item[1])[0]

    def _select_secondary_intents(self, intent_scores: dict[str, int], primary_intent: str) -> list[str]:
        """选择复合问题中的次级意图。

        参数:
            intent_scores: 一级意图到规则命中分的映射。
            primary_intent: 已选出的主意图。

        返回:
            除主意图外仍有命中的一级意图列表。
        """
        sorted_items = sorted(intent_scores.items(), key=lambda item: item[1], reverse=True)
        return [intent for intent, score in sorted_items if intent != primary_intent and score > 0]

    def _select_rule_leaf_routes(self, normalized_question: str, primary_intent: str) -> list[str]:
        """根据关键词和主意图选择规则层叶子路由。

        参数:
            normalized_question: 已小写化的问题文本。
            primary_intent: 规则层识别出的一级意图。

        返回:
            按命中分和业务优先级排序后的叶子路由 ID 列表。
        """
        route_scores: list[tuple[str, int, int]] = []
        for route in self.router_service.available_routes():
            score, _ = self._score_keywords(normalized_question, route.keywords)
            if primary_intent in route.intent_hints:
                score += 1
            if score <= 1:
                continue
            route_scores.append((route.route_id, score, route.priority))
        route_scores.sort(key=lambda item: (item[1], item[2]), reverse=True)
        return [route_id for route_id, _, _ in route_scores[: self._MAX_LEAF_ROUTES]]

    def _match_risk_flags(self, normalized_question: str) -> list[str]:
        """识别问题中的风险标签。

        参数:
            normalized_question: 已小写化的问题文本。

        返回:
            去重后的风险标签列表。
        """
        flags: list[str] = []
        for flag, keywords in self._RISK_KEYWORDS:
            if any(keyword.lower() in normalized_question for keyword in keywords):
                flags.append(flag)
        return self._unique_texts(flags)

    def _estimate_rule_confidence(self, intent_scores: dict[str, int], leaf_routes: list[str]) -> float:
        """估算规则初判置信度。

        参数:
            intent_scores: 一级意图到规则命中分的映射。
            leaf_routes: 规则层命中的叶子路由列表。

        返回:
            归一化到 0 到 1 的规则置信度。
        """
        if not intent_scores:
            return 0.25
        top_score = max(intent_scores.values())
        route_bonus = min(len(leaf_routes) * 0.08, 0.24)
        return min(0.92, 0.35 + top_score * 0.06 + route_bonus)

    def _extract_json_payload(self, raw_text: str) -> dict[str, Any]:
        """从 LLM 文本中提取 JSON 对象。

        参数:
            raw_text: LLM 原始输出。

        返回:
            解析后的 JSON 字典。

        异常:
            ValueError: 当输出中不存在合法 JSON 对象时抛出。
        """
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?", "", cleaned, flags=re.IGNORECASE).strip()
            cleaned = re.sub(r"```$", "", cleaned).strip()

        candidates = [cleaned]
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if match:
            candidates.append(match.group(0))

        for candidate in candidates:
            try:
                payload = json.loads(candidate)
            except json.JSONDecodeError:
                continue
            if isinstance(payload, dict):
                return payload
        raise ValueError("LLM 未返回合法 JSON")

    def _normalize_primary_intent(self, value: object, fallback: str) -> str:
        """规范化一级意图字段。

        参数:
            value: LLM 返回的一级意图字段。
            fallback: 字段不合法时使用的兜底意图。

        返回:
            合法的一级意图名称。
        """
        if isinstance(value, str) and value in self._PRIMARY_INTENTS:
            return value
        return fallback if fallback in self._PRIMARY_INTENTS else self._FALLBACK_INTENT

    def _normalize_intent_list(self, value: object, primary_intent: str) -> list[str]:
        """规范化次级意图列表。

        参数:
            value: LLM 返回的次级意图字段。
            primary_intent: 已确认的主意图。

        返回:
            过滤主意图和非法值后的次级意图列表。
        """
        items = self._normalize_text_list(value, limit=4)
        return [item for item in items if item in self._PRIMARY_INTENTS and item != primary_intent]

    def _normalize_leaf_routes(self, value: object) -> list[str]:
        """规范化叶子知识库路由 ID 列表。

        参数:
            value: LLM 返回的叶子路由字段。

        返回:
            只包含系统已定义 route_id 的列表。
        """
        route_ids = {route.route_id for route in self.router_service.available_routes()}
        label_to_route_id = {route.label: route.route_id for route in self.router_service.available_routes()}
        normalized_routes: list[str] = []
        for item in self._normalize_text_list(value, limit=8):
            route_id = item if item in route_ids else label_to_route_id.get(item)
            if route_id and route_id not in normalized_routes:
                normalized_routes.append(route_id)
        return normalized_routes[: self._MAX_LEAF_ROUTES]

    def _normalize_confidence(self, value: object, fallback: float) -> float:
        """规范化置信度字段。

        参数:
            value: LLM 返回的置信度字段。
            fallback: 字段不合法时使用的规则置信度。

        返回:
            0 到 1 之间的浮点数。
        """
        try:
            confidence = float(value)
        except (TypeError, ValueError):
            confidence = fallback
        return max(0.0, min(1.0, confidence))

    def _normalize_text_list(self, value: object, limit: int) -> list[str]:
        """规范化文本数组字段。

        参数:
            value: 可能为列表、字符串或其它类型的字段值。
            limit: 最多保留的条目数量。

        返回:
            去掉空白、重复和非文本项后的字符串列表。
        """
        if isinstance(value, str):
            raw_items: list[object] = [value]
        elif isinstance(value, list):
            raw_items = value
        else:
            raw_items = []

        items = [str(item).strip() for item in raw_items if isinstance(item, (str, int, float)) and str(item).strip()]
        return self._unique_texts(items)[:limit]

    def _normalize_reason(self, value: object) -> str:
        """规范化 LLM 返回的识别依据。

        参数:
            value: LLM 返回的 reason 字段。

        返回:
            长度受控的中文说明。
        """
        if not isinstance(value, str):
            return ""
        return value.strip()[:80]

    def _unique_texts(self, items: list[str]) -> list[str]:
        """对字符串列表做稳定去重。

        参数:
            items: 待去重的字符串列表。

        返回:
            保留原顺序的去重结果。
        """
        unique_items: list[str] = []
        seen: set[str] = set()
        for item in items:
            normalized_item = item.strip()
            if not normalized_item or normalized_item in seen:
                continue
            seen.add(normalized_item)
            unique_items.append(normalized_item)
        return unique_items
