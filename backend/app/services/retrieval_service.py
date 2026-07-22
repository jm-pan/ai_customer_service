from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.knowledge_document import KnowledgeDocument
from app.repositories.knowledge_document_repository import KnowledgeDocumentRepository
from app.schemas.chat import ChatReferenceItem
from app.services.document_parser import DocumentParser
from app.services.knowledge_router_service import KnowledgeRouterService, RoutingPlan
from app.services.text_splitter import SemanticTextSplitter
from app.vectorstore.vector_service import SearchHit, VectorService


@dataclass(slots=True)
class RetrievalResult:
    """检索结果与上下文打包结构。

    属性:
        references: 可返回给前端展示的引用列表。
        context_text: 拼接进 Prompt 的知识上下文文本。
        retrieval_status: 检索状态，通常为 hit 或 empty。
        fallback_answer: 检索为空时的标准兜底话术。
    """

    references: list[ChatReferenceItem]
    context_text: str
    retrieval_status: str
    fallback_answer: str


@dataclass(slots=True)
class ContextEvidencePack:
    """进入 Prompt 前的证据包。

    属性:
        selected_hits: 最终允许进入 Prompt 的高价值证据片段。
        reference_hits: 可返回前端展示的相关引用片段，数量不与 Prompt 上下文窗口绑定。
        strong_rule_hits: 含强约束或关键业务规则的片段。
        supporting_hits: 可辅助回答的事实片段。
        low_confidence_hits: 因置信度较低未作为主要证据的片段。
        discarded_count: 去重、低置信或超出窗口后被丢弃的候选数量。
        validation_notes: 生成前校验说明。
    """

    selected_hits: list[SearchHit]
    reference_hits: list[SearchHit]
    strong_rule_hits: list[SearchHit]
    supporting_hits: list[SearchHit]
    low_confidence_hits: list[SearchHit]
    discarded_count: int
    validation_notes: list[str]


class RetrievalService:
    """知识库检索服务。"""

    _STRONG_RULE_KEYWORDS = (
        "必须",
        "不得",
        "禁止",
        "仅限",
        "不支持",
        "不能",
        "不得承诺",
        "不能承诺",
        "不得直接",
        "不能直接",
        "以页面为准",
        "以订单状态为准",
        "以承运商结果为准",
        "以系统结果为准",
        "以核查结果为准",
        "不等于",
        "必须拒答",
        "建议人工确认",
    )
    _BUSINESS_RULE_KEYWORDS = (
        "需要",
        "条件",
        "限制",
        "时效",
        "天内",
        "退款",
        "费用",
        "发票",
        "订单",
        "取消",
        "配送",
        "发货",
        "地址",
        "人工客服",
    )
    _SENSITIVE_QUESTION_KEYWORDS = (
        "退款",
        "费用",
        "价格",
        "报价",
        "发票",
        "订单",
        "取消",
        "修改",
        "改地址",
        "发货",
        "配送",
        "物流异常",
        "多久",
        "时效",
        "上限",
    )

    def __init__(self, db: Session | None = None) -> None:
        """初始化向量服务与可选的数据库检索能力。

        参数:
            db: 当前请求生命周期内的数据库会话；为空时仅使用向量库检索。
        """
        self.vector_service = VectorService()
        self.knowledge_repository = KnowledgeDocumentRepository(db) if db is not None else None
        self.document_parser = DocumentParser()
        self.knowledge_router = KnowledgeRouterService()
        self.text_splitter = SemanticTextSplitter()

    def search(
        self,
        question: str,
        intent: str | None = None,
        intent_route_ids: Sequence[str] | None = None,
    ) -> RetrievalResult:
        """根据问题检索相关知识片段并生成上下文。

        参数:
            question: 用户问题。
            intent: 已识别的用户一级意图，用于多知识库路由。
            intent_route_ids: LLM 意图识别得到的叶子知识库路由 ID，用于提升对应知识库优先级。

        返回:
            检索引用、拼接后的上下文、检索状态和兜底话术。
        """
        routing_plan = self._build_routing_plan(question, intent, intent_route_ids)
        candidate_limit = self._candidate_limit()
        hits = self._collect_candidate_hits(question, routing_plan, candidate_limit)
        if not hits:
            return RetrievalResult(
                references=[],
                context_text="",
                retrieval_status="empty",
                fallback_answer="抱歉，我没有在当前知识库中找到足够信息，建议联系人工客服确认。",
            )

        evidence_pack = self._build_evidence_pack(hits, question, routing_plan)
        if not evidence_pack.selected_hits:
            return RetrievalResult(
                references=[],
                context_text="",
                retrieval_status="empty",
                fallback_answer="抱歉，我没有在当前知识库中找到足够信息，建议联系人工客服确认。",
            )

        references = [self._to_reference(hit) for hit in evidence_pack.reference_hits]
        context_text = self._build_context_text(evidence_pack, routing_plan)
        return RetrievalResult(
            references=references,
            context_text=context_text,
            retrieval_status="low_confidence" if self._is_low_confidence_pack(evidence_pack, question) else "hit",
            fallback_answer="",
        )

    def _build_routing_plan(
        self,
        question: str,
        intent: str | None,
        intent_route_ids: Sequence[str] | None = None,
    ) -> RoutingPlan:
        """构造当前问题的知识库路由计划。

        参数:
            question: 用户问题。
            intent: 已识别的用户一级意图。
            intent_route_ids: LLM 意图识别得到的叶子知识库路由 ID。

        返回:
            本次检索使用的路由计划。
        """
        documents = self.knowledge_repository.list_active() if self.knowledge_repository is not None else []
        return self.knowledge_router.route(question, intent, documents, preferred_route_ids=intent_route_ids)

    def _collect_candidate_hits(
        self,
        question: str,
        routing_plan: RoutingPlan,
        candidate_limit: int,
    ) -> list[SearchHit]:
        """按路由计划收集候选片段。

        参数:
            question: 用户问题。
            routing_plan: 知识库路由计划。
            candidate_limit: 候选召回上限。

        返回:
            多路召回合并后的候选片段列表。
        """
        routed_document_ids = list(routing_plan.selected_document_ids) or None
        candidate_hits: list[SearchHit] = []

        candidate_hits.extend(
            self.vector_service.search(
                question,
                top_k=candidate_limit,
                score_threshold=settings.rag_score_threshold,
                document_ids=routed_document_ids,
            )
        )
        candidate_hits.extend(self._keyword_search_vector_collection(question, limit=candidate_limit, document_ids=routed_document_ids))
        candidate_hits.extend(self._keyword_search_documents(question, limit=candidate_limit, document_ids=routed_document_ids))

        # 路由命中后仍做全局校验召回：企业问题可能同时涉及价格、订单和物流，不能只信第一层路由。
        if routed_document_ids:
            candidate_hits.extend(
                self.vector_service.search(
                    question,
                    top_k=candidate_limit,
                    score_threshold=settings.rag_score_threshold,
                )
            )
            candidate_hits.extend(self._keyword_search_vector_collection(question, limit=candidate_limit, document_ids=None))
            candidate_hits.extend(self._keyword_search_documents(question, limit=candidate_limit, document_ids=None))

        return self._deduplicate_hits(candidate_hits)

    def _candidate_limit(self) -> int:
        """计算第一阶段候选召回上限。

        返回:
            比最终上下文片段更多的候选数量，用于后续规则优先排序和去重裁剪。
        """
        return max(
            settings.rag_top_k,
            settings.rag_max_context_chunks * settings.rag_candidate_multiplier,
            settings.rag_candidate_pool_size,
            settings.rag_reference_limit,
            1,
        )

    def _build_evidence_pack(
        self,
        hits: list[SearchHit],
        question: str,
        routing_plan: RoutingPlan,
    ) -> ContextEvidencePack:
        """构造分层证据包。

        参数:
            hits: 多路召回后的候选片段。
            question: 用户问题。
            routing_plan: 知识库路由计划。

        返回:
            进入 Prompt 前的分层证据包。
        """
        deduplicated_hits = self._deduplicate_hits(hits)
        ranked_hits = sorted(
            deduplicated_hits,
            key=lambda hit: self._context_rank_key(hit, routing_plan),
            reverse=True,
        )
        low_confidence_hits = [hit for hit in ranked_hits if self._confidence_bucket(hit.score) == 0]
        usable_hits = [hit for hit in ranked_hits if self._confidence_bucket(hit.score) > 0 or self._rule_priority(hit.snippet) >= 2]

        strong_rule_hits = [hit for hit in usable_hits if self._rule_priority(hit.snippet) >= 2]
        supporting_hits = [hit for hit in usable_hits if hit not in strong_rule_hits]
        selected_hits = self._merge_evidence_layers(strong_rule_hits, supporting_hits, routing_plan)
        reference_hits = self._build_reference_hits(usable_hits, selected_hits, routing_plan)
        validation_notes = self._build_validation_notes(
            question=question,
            routing_plan=routing_plan,
            strong_rule_hits=strong_rule_hits,
            supporting_hits=supporting_hits,
            low_confidence_hits=low_confidence_hits,
            candidate_count=len(deduplicated_hits),
            selected_count=len(selected_hits),
            reference_count=len(reference_hits),
        )
        return ContextEvidencePack(
            selected_hits=selected_hits,
            reference_hits=reference_hits,
            strong_rule_hits=[hit for hit in strong_rule_hits if hit in selected_hits],
            supporting_hits=[hit for hit in supporting_hits if hit in selected_hits],
            low_confidence_hits=low_confidence_hits[:3],
            discarded_count=max(len(deduplicated_hits) - len(selected_hits), 0),
            validation_notes=validation_notes,
        )

    def _merge_evidence_layers(
        self,
        strong_rule_hits: list[SearchHit],
        supporting_hits: list[SearchHit],
        routing_plan: RoutingPlan,
    ) -> list[SearchHit]:
        """按强规则优先合并证据层。

        参数:
            strong_rule_hits: 强规则片段。
            supporting_hits: 支持事实片段。
            routing_plan: 当前问题命中的知识库路由计划。

        返回:
            最终进入 Prompt 的片段列表。
        """
        max_context_chunks = max(settings.rag_max_context_chunks, 1)
        strong_limit = min(settings.rag_strong_rule_limit, max_context_chunks)
        selected_hits = self._select_route_coverage_hits(strong_rule_hits, supporting_hits, routing_plan, max_context_chunks)
        selected_keys = {self._dedupe_key(hit) for hit in selected_hits}

        for hit in strong_rule_hits:
            if len(selected_hits) >= strong_limit:
                break
            if self._dedupe_key(hit) in selected_keys:
                continue
            selected_hits.append(hit)
            selected_keys.add(self._dedupe_key(hit))

        remaining_slots = max_context_chunks - len(selected_hits)
        for hit in supporting_hits:
            if remaining_slots <= 0:
                break
            if self._dedupe_key(hit) in selected_keys:
                continue
            selected_hits.append(hit)
            selected_keys.add(self._dedupe_key(hit))
            remaining_slots -= 1
        return selected_hits

    def _build_reference_hits(
        self,
        usable_hits: list[SearchHit],
        selected_hits: list[SearchHit],
        routing_plan: RoutingPlan,
    ) -> list[SearchHit]:
        """生成前端可展示的完整相关引用列表。

        参数:
            usable_hits: 已通过置信度或强规则校验的候选片段。
            selected_hits: 已进入 Prompt 的核心证据片段。
            routing_plan: 当前问题命中的知识库路由计划。

        返回:
            去重后的引用片段列表；所有返回前端的引用片段都必须达到引用展示匹配度阈值。
        """
        reference_limit = max(settings.rag_reference_limit, len(selected_hits), 1)
        reference_hits: list[SearchHit] = []
        selected_keys: set[str] = set()

        # 先展示真正进入 Prompt 的核心证据，再展示同一候选池内的其它相关片段；展示前统一执行引用阈值过滤，避免弱相关来源干扰用户判断。
        for hit in [*selected_hits, *usable_hits]:
            if len(reference_hits) >= reference_limit:
                break
            reference_hit = self._build_reference_scored_hit(hit, routing_plan)
            if reference_hit.score < settings.rag_reference_score_threshold:
                continue
            if hit not in selected_hits and not self._is_reference_hit_relevant(reference_hit, routing_plan):
                continue
            dedupe_key = self._dedupe_key(reference_hit)
            if dedupe_key in selected_keys:
                continue
            selected_keys.add(dedupe_key)
            reference_hits.append(reference_hit)
        return reference_hits

    def _build_reference_scored_hit(self, hit: SearchHit, routing_plan: RoutingPlan) -> SearchHit:
        """构造带综合匹配度的引用片段。

        参数:
            hit: 原始检索命中片段。
            routing_plan: 当前问题命中的知识库路由计划。

        返回:
            复制后的命中片段，score 表示“相似度 + 路由命中 + 规则命中”的综合匹配度。
        """
        score = self._reference_score(hit, routing_plan)
        return SearchHit(
            document_id=hit.document_id,
            document_name=hit.document_name,
            chunk_id=hit.chunk_id,
            chunk_index=hit.chunk_index,
            snippet=hit.snippet,
            score=score,
        )

    def _reference_score(self, hit: SearchHit, routing_plan: RoutingPlan) -> float:
        """计算前端引用来源使用的综合匹配度。

        参数:
            hit: 原始检索命中片段。
            routing_plan: 当前问题命中的知识库路由计划。

        返回:
            归一化到 0-1 的综合匹配度；路由命中和强规则命中会得到小幅加权，避免长规则文档被裸相似度低估。
        """
        score = hit.score
        if routing_plan.contains_document(hit.document_id):
            score += 0.12
        rule_priority = self._rule_priority(hit.snippet)
        if rule_priority >= 2:
            score += 0.12
        elif rule_priority == 1:
            score += 0.06
        return max(0.0, min(1.0, score))

    def _is_reference_hit_relevant(self, hit: SearchHit, routing_plan: RoutingPlan) -> bool:
        """判断候选片段是否适合进入前端引用列表。

        参数:
            hit: 待判断的候选片段。
            routing_plan: 当前问题命中的知识库路由计划。

        返回:
            路由内片段直接返回 True；路由外片段必须达到高置信，避免全局补充召回把弱相关文档展示给用户。
        """
        if routing_plan.fallback_to_global or not routing_plan.selected_document_ids:
            return True
        if hit.document_id in routing_plan.selected_document_ids:
            return True
        return self._confidence_bucket(hit.score) >= 2

    def _select_route_coverage_hits(
        self,
        strong_rule_hits: list[SearchHit],
        supporting_hits: list[SearchHit],
        routing_plan: RoutingPlan,
        max_context_chunks: int,
    ) -> list[SearchHit]:
        """优先为每个命中业务知识库保留至少一条证据。

        参数:
            strong_rule_hits: 已按规则优先级和相关性排序的强规则片段。
            supporting_hits: 已按相关性排序的支持事实片段。
            routing_plan: 当前问题命中的知识库路由计划。
            max_context_chunks: 允许进入 Prompt 的最大证据片段数。

        返回:
            覆盖多个业务路由的基础证据列表。
        """
        selected_hits: list[SearchHit] = []
        selected_keys: set[str] = set()
        ordered_hits = [*strong_rule_hits, *supporting_hits]
        for document_id in routing_plan.selected_document_ids:
            if len(selected_hits) >= max_context_chunks:
                break
            route_hit = next((hit for hit in ordered_hits if hit.document_id == document_id), None)
            if route_hit is None:
                continue
            dedupe_key = self._dedupe_key(route_hit)
            if dedupe_key in selected_keys:
                continue
            selected_hits.append(route_hit)
            selected_keys.add(dedupe_key)
        return selected_hits

    def _context_rank_key(self, hit: SearchHit, routing_plan: RoutingPlan) -> tuple[int, int, int, int, int, float]:
        """生成上下文排序权重。

        参数:
            hit: 单条候选检索结果。
            routing_plan: 知识库路由计划。

        返回:
            排序用元组，依次表示规则优先级、路由匹配分、路由命中、路由内文档优先级、置信层级和相似度分数。
        """
        route_bonus = 1 if routing_plan.contains_document(hit.document_id) else 0
        return (
            self._rule_priority(hit.snippet),
            routing_plan.document_route_score(hit.document_id),
            route_bonus,
            routing_plan.document_priority(hit.document_id),
            self._confidence_bucket(hit.score),
            hit.score,
        )

    def _build_context_text(self, evidence_pack: ContextEvidencePack, routing_plan: RoutingPlan) -> str:
        """将分层证据包整理为适合拼接到 Prompt 中的上下文。

        参数:
            evidence_pack: 分层证据包。
            routing_plan: 知识库路由计划。

        返回:
            可直接拼接进 Prompt 的上下文文本。
        """
        if not evidence_pack.selected_hits:
            return ""

        lines: list[str] = [
            "【路由决策】",
            routing_plan.summary_text(),
            "",
            "【生成前校验清单】",
            "1. 先读取强规则证据，再读取支持事实，不得用支持事实覆盖强规则。",
            "2. 回答必须保留强规则中的时效、责任方、例外条件、禁止项和人工确认要求。",
            "3. 如果证据包没有直接覆盖用户问题，必须拒答并建议人工客服确认。",
            "4. 不得基于低置信或未采纳候选单独生成结论。",
        ]
        lines.extend(["", "【校验摘要】"])
        lines.extend(f"- {note}" for note in evidence_pack.validation_notes)
        lines.extend(["", "【分层摘要】"])
        lines.extend(self._build_layer_summary(evidence_pack))
        lines.extend(["", "【强规则证据】"])
        lines.extend(self._format_hit_lines(evidence_pack.strong_rule_hits, start_index=1, fallback_text="无强规则证据。"))
        support_start_index = len(evidence_pack.strong_rule_hits) + 1
        lines.extend(["", "【支持事实证据】"])
        lines.extend(self._format_hit_lines(evidence_pack.supporting_hits, start_index=support_start_index, fallback_text="无支持事实证据。"))
        if evidence_pack.low_confidence_hits:
            lines.extend(["", "【低置信未采纳候选摘要】"])
            lines.extend(
                f"- {hit.document_name}#{hit.chunk_index}，置信度{hit.score:.4f}，不得单独据此回答。"
                for hit in evidence_pack.low_confidence_hits
            )
        return "\n".join(lines)

    def _build_layer_summary(self, evidence_pack: ContextEvidencePack) -> list[str]:
        """生成进入详细证据前的分层摘要。

        参数:
            evidence_pack: 已排序并裁剪后的证据包。

        返回:
            面向 Prompt 的摘要行，帮助 LLM 先建立规则优先级再读取原文证据。
        """
        strong_sources = self._summarize_sources(evidence_pack.strong_rule_hits)
        supporting_sources = self._summarize_sources(evidence_pack.supporting_hits)
        return [
            f"- 强规则来源：{strong_sources or '无'}。",
            f"- 支持事实来源：{supporting_sources or '无'}。",
            f"- 未采纳候选：{len(evidence_pack.low_confidence_hits)} 条低置信候选仅用于风险提示，不允许作为结论依据。",
            f"- 已裁剪候选：{evidence_pack.discarded_count} 条，回答必须以最终证据包为准。",
        ]

    def _summarize_sources(self, hits: list[SearchHit]) -> str:
        """压缩展示证据来源列表。

        参数:
            hits: 待摘要的证据片段列表。

        返回:
            去重后的文档名和片段序号摘要。
        """
        source_labels: list[str] = []
        seen: set[str] = set()
        for hit in hits:
            label = f"{hit.document_name}#{hit.chunk_index}"
            if label in seen:
                continue
            seen.add(label)
            source_labels.append(label)
        return "、".join(source_labels[:5])

    def _format_hit_lines(self, hits: list[SearchHit], start_index: int, fallback_text: str) -> list[str]:
        """格式化证据片段。

        参数:
            hits: 待格式化的证据片段。
            start_index: 证据编号起始值。
            fallback_text: 证据为空时写入的说明。

        返回:
            可拼接进 Prompt 的文本行列表。
        """
        if not hits:
            return [fallback_text]

        lines: list[str] = []
        for offset, hit in enumerate(hits):
            index = start_index + offset
            snippet = self._normalize_snippet(hit.snippet, limit=320)
            rule_label = self._rule_label(hit.snippet)
            confidence_label = self._confidence_label(hit.score)
            lines.append(
                f"[{index}] 层级：{rule_label} | 置信度：{confidence_label}({hit.score:.4f}) "
                f"| 文档：{hit.document_name} | 片段序号：{hit.chunk_index}"
            )
            lines.append(f"内容：{snippet}")
        return lines

    def _deduplicate_hits(self, hits: list[SearchHit]) -> list[SearchHit]:
        """按片段 ID 去重，保留排序靠前的命中结果。

        参数:
            hits: 待去重的命中列表。

        返回:
            去重后的命中列表。
        """
        deduplicated: list[SearchHit] = []
        seen_keys: set[str] = set()
        for hit in hits:
            dedupe_key = self._dedupe_key(hit)
            if dedupe_key in seen_keys:
                continue
            seen_keys.add(dedupe_key)
            deduplicated.append(hit)
        return deduplicated

    def _dedupe_key(self, hit: SearchHit) -> str:
        """生成检索片段去重键。

        参数:
            hit: 待去重的检索结果。

        返回:
            优先使用 chunk_id，缺失时退化为规范化片段文本。
        """
        if hit.chunk_id:
            return f"chunk:{hit.chunk_id}"
        return f"text:{self._normalize_for_dedupe(hit.snippet)}"

    def _normalize_for_dedupe(self, text: str) -> str:
        """规范化片段文本用于重复判断。

        参数:
            text: 原始片段文本。

        返回:
            去掉空白差异后的短文本键。
        """
        return "".join(text.split())[:240]

    def _rule_priority(self, text: str) -> int:
        """识别片段是否包含客服关键规则。

        参数:
            text: 待判断的片段文本。

        返回:
            2 表示强规则，1 表示一般业务规则，0 表示普通事实。
        """
        if any(keyword in text for keyword in self._STRONG_RULE_KEYWORDS):
            return 2
        if any(keyword in text for keyword in self._BUSINESS_RULE_KEYWORDS):
            return 1
        return 0

    def _rule_label(self, text: str) -> str:
        """生成规则层级标签。

        参数:
            text: 待判断的片段文本。

        返回:
            强规则、业务规则或支持事实。
        """
        priority = self._rule_priority(text)
        if priority >= 2:
            return "强规则"
        if priority == 1:
            return "业务规则"
        return "支持事实"

    def _confidence_bucket(self, score: float) -> int:
        """将相似度分数映射为置信层级。

        参数:
            score: 检索相似度或关键词重合分数。

        返回:
            2 表示高置信，1 表示中置信，0 表示低置信。
        """
        if score >= settings.rag_score_threshold + 0.25:
            return 2
        if score >= settings.rag_score_threshold:
            return 1
        return 0

    def _confidence_label(self, score: float) -> str:
        """生成面向 Prompt 的置信度说明。

        参数:
            score: 检索相似度或关键词重合分数。

        返回:
            高置信、中置信或低置信文本。
        """
        bucket = self._confidence_bucket(score)
        if bucket == 2:
            return "高"
        if bucket == 1:
            return "中"
        return "低"

    def _build_validation_notes(
        self,
        question: str,
        routing_plan: RoutingPlan,
        strong_rule_hits: list[SearchHit],
        supporting_hits: list[SearchHit],
        low_confidence_hits: list[SearchHit],
        candidate_count: int,
        selected_count: int,
        reference_count: int,
    ) -> list[str]:
        """生成确定性校验摘要。

        参数:
            question: 用户问题。
            routing_plan: 知识库路由计划。
            strong_rule_hits: 强规则候选。
            supporting_hits: 支持事实候选。
            low_confidence_hits: 低置信候选。
            candidate_count: 去重后的候选数量。
            selected_count: 最终进入 Prompt 的证据数量。
            reference_count: 返回前端展示的相关引用数量。

        返回:
            写入 Prompt 的校验说明列表。
        """
        notes = [
            f"候选片段 {candidate_count} 条，最终进入 Prompt 的证据 {selected_count} 条，前端可追溯引用 {reference_count} 条，低置信未采纳 {len(low_confidence_hits)} 条。",
            f"本次优先知识库：{'、'.join(routing_plan.route_labels)}。",
        ]
        if strong_rule_hits:
            notes.append(f"已识别强规则 {len(strong_rule_hits)} 条，回答时必须优先保留这些限制。")
        elif self._is_rule_sensitive_question(question):
            notes.append("问题涉及规则敏感主题，但没有强规则证据；若支持事实不能直接证明答案，必须拒答。")
        if supporting_hits:
            notes.append(f"支持事实 {len(supporting_hits)} 条，只能用于补充说明，不得覆盖强规则。")
        return notes

    def _is_rule_sensitive_question(self, question: str) -> bool:
        """判断用户问题是否属于规则敏感问题。

        参数:
            question: 用户问题。

        返回:
            命中价格、订单取消、订单修改、配送时效、物流异常等关键词时返回 True。
        """
        normalized_question = question.lower()
        return any(keyword.lower() in normalized_question for keyword in self._SENSITIVE_QUESTION_KEYWORDS)

    def _is_low_confidence_pack(self, evidence_pack: ContextEvidencePack, question: str) -> bool:
        """判断当前证据包是否应标记为低置信。

        参数:
            evidence_pack: 当前分层证据包。
            question: 用户问题。

        返回:
            规则敏感问题缺少强规则，或全部证据都低于可采纳阈值时返回 True。
        """
        if self._is_rule_sensitive_question(question) and not evidence_pack.strong_rule_hits:
            return True
        return all(self._confidence_bucket(hit.score) == 0 for hit in evidence_pack.selected_hits)

    def _to_reference(self, hit: SearchHit) -> ChatReferenceItem:
        """将检索命中结果转换为接口返回引用。

        参数:
            hit: 单条检索命中结果。

        返回:
            可序列化返回给前端的引用对象。
        """
        return ChatReferenceItem(
            document_id=hit.document_id,
            document_name=hit.document_name,
            chunk_id=hit.chunk_id,
            chunk_index=hit.chunk_index,
            snippet=self._normalize_snippet(hit.snippet),
            score=hit.score,
        )

    def _normalize_snippet(self, snippet: str, limit: int = 120) -> str:
        """压缩引用片段长度，便于在回答中展示。

        参数:
            snippet: 原始片段文本。
            limit: 最大展示长度。

        返回:
            截断并压缩后的片段文本。
        """
        normalized = " ".join(snippet.split())
        if len(normalized) <= limit:
            return normalized
        cut_limit = max(limit - 3, 1)
        punctuation_positions = [
            normalized.rfind(mark, 0, cut_limit)
            for mark in ("。", "；", "！", "？", ";", "!", "?")
        ]
        best_position = max(punctuation_positions)
        if best_position >= max(40, cut_limit // 2):
            return normalized[: best_position + 1].rstrip()
        return normalized[:cut_limit].rstrip("，,、；;：: ") + "..."

    def _keyword_search_vector_collection(
        self,
        question: str,
        limit: int,
        document_ids: list[int] | None = None,
    ) -> list[SearchHit]:
        """基于向量库中原始文本执行关键词重叠二次检索。

        参数:
            question: 用户问题。
            limit: 最多返回的命中条数。
            document_ids: 可选文档 ID 范围。

        返回:
            按关键词重叠度排序后的命中列表。
        """
        query_terms = set(self._tokenize_terms(question))
        if not query_terms:
            return []

        collection = self.vector_service.chroma_client.get_collection()
        result = collection.get(include=["documents", "metadatas"])
        documents = result.get("documents") or []
        metadatas = result.get("metadatas") or []

        hits: list[SearchHit] = []
        seen_chunk_ids: set[str] = set()
        allowed_document_ids = set(document_ids or [])
        for document_text, metadata in zip(documents, metadatas):
            document_id = int(metadata.get("document_id") or 0)
            if allowed_document_ids and document_id not in allowed_document_ids:
                continue
            chunk_id = str(metadata.get("chunk_id") or "")
            if not chunk_id or chunk_id in seen_chunk_ids:
                continue
            seen_chunk_ids.add(chunk_id)

            chunk_terms = set(self._tokenize_terms(str(document_text or "")))
            if not chunk_terms:
                continue
            overlap_terms = query_terms & chunk_terms
            if not overlap_terms:
                continue

            score = len(overlap_terms) / max(len(query_terms), 1)
            hits.append(
                SearchHit(
                    document_id=document_id,
                    document_name=str(metadata.get("document_name") or ""),
                    chunk_id=chunk_id,
                    chunk_index=int(metadata.get("chunk_index") or 0),
                    snippet=str(document_text or "").strip(),
                    score=score,
                )
            )

        hits.sort(key=lambda item: item.score, reverse=True)
        return hits[:limit]

    def _keyword_search_documents(
        self,
        question: str,
        limit: int,
        document_ids: list[int] | None = None,
    ) -> list[SearchHit]:
        """基于数据库中的原始知识文档执行关键词检索。

        参数:
            question: 用户问题。
            limit: 最多返回的命中条数。
            document_ids: 可选文档 ID 范围。

        返回:
            按关键词重叠度排序后的命中列表。
        """
        if self.knowledge_repository is None:
            return []

        query_terms = set(self._tokenize_terms(question))
        if not query_terms:
            return []

        hits: list[SearchHit] = []
        allowed_document_ids = set(document_ids or [])
        for document in self.knowledge_repository.list_active():
            if allowed_document_ids and document.id not in allowed_document_ids:
                continue
            try:
                text = self._load_document_text(document)
            except Exception:  # noqa: BLE001
                continue
            if not text.strip():
                continue

            for chunk_index, chunk in enumerate(self._split_text(text), start=1):
                chunk_terms = set(self._tokenize_terms(chunk))
                if not chunk_terms:
                    continue
                overlap_terms = query_terms & chunk_terms
                if not overlap_terms:
                    continue

                score = len(overlap_terms) / max(len(query_terms), 1)
                if question.strip() and question.strip() in chunk:
                    score = min(1.0, score + 0.15)

                chunk_id = f"{document.id}:{chunk_index}"
                hits.append(
                    SearchHit(
                        document_id=document.id,
                        document_name=document.file_name,
                        chunk_id=chunk_id,
                        chunk_index=chunk_index,
                        snippet=chunk.strip(),
                        score=score,
                    )
                )

        hits.sort(key=lambda item: item.score, reverse=True)
        return hits[:limit]

    def _load_document_text(self, document: KnowledgeDocument) -> str:
        """从磁盘读取并解析知识文档文本。

        参数:
            document: 待读取的知识文档实体。

        返回:
            文档中的纯文本内容。
        """
        storage_path = Path(document.storage_path)
        if not storage_path.exists():
            return ""
        return self._extract_text(storage_path.name, storage_path.read_bytes())

    def _extract_text(self, file_name: str, raw_bytes: bytes) -> str:
        """从不同格式的文件中提取文本内容。

        参数:
            file_name: 文件名。
            raw_bytes: 文件原始字节。

        返回:
            提取后的纯文本。
        """
        try:
            return self.document_parser.extract_text(file_name, raw_bytes)
        except ValueError:
            return ""

    def _split_text(self, text: str, chunk_size: int = 800, overlap: int = 120) -> list[str]:
        """将长文本切分为适合检索的知识片段。

        参数:
            text: 待切分文本。
            chunk_size: 单个片段的最大字符数。
            overlap: 相邻片段重叠字符数。

        返回:
            切分后的片段列表。
        """
        overlap_units = 1 if overlap > 0 else 0
        return self.text_splitter.split(text, chunk_size=chunk_size, overlap_units=overlap_units)

    def _tokenize_terms(self, text: str) -> list[str]:
        """将中文与英文文本拆分为便于重叠比较的词元。

        参数:
            text: 待切分的文本。

        返回:
            适合做关键词重叠比较的词元列表。
        """
        raw_terms = re.findall(r"[a-zA-Z0-9]+|[\u4e00-\u9fff]+", text.lower())
        terms: list[str] = []
        for term in raw_terms:
            if re.fullmatch(r"[a-zA-Z0-9]+", term):
                terms.append(term)
                continue
            if len(term) == 1:
                terms.append(term)
                continue
            terms.extend(term)
            terms.extend(term[index : index + 2] for index in range(len(term) - 1))
        return [term for term in terms if term]
