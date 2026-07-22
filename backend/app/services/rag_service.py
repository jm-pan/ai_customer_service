from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.message import Message as ChatMessage
from app.schemas.chat import ChatReferenceItem
from app.services.intent_service import IntentAnalysis
from app.services.llm_service import LlmService
from app.services.retrieval_service import RetrievalService


@dataclass(slots=True)
class RagAnswerPlan:
    """RAG 问答执行计划。

    属性:
        references: 检索命中的引用列表。
        retrieval_status: 检索状态，通常为 hit 或 empty。
        stream: 可迭代输出的回答文本流。
    """

    references: list[ChatReferenceItem]
    retrieval_status: str
    stream: AsyncIterator[str]


class RagService:
    """RAG 编排服务。"""

    def __init__(self, db: Session | None = None) -> None:
        """初始化检索与 LLM 服务。

        参数:
            db: 当前请求生命周期内的数据库会话；为空时仅使用向量库和集合文本检索。
        """
        self.retrieval_service = RetrievalService(db)
        self.llm_service = LlmService()

    async def answer(
        self,
        question: str,
        history_messages: Sequence[ChatMessage] | None = None,
        intent: str | None = None,
        intent_analysis: IntentAnalysis | None = None,
    ) -> RagAnswerPlan:
        """基于知识库与上下文准备问答流。

        参数:
            question: 用户问题。
            history_messages: 当前会话的历史消息列表，需包含最近对话上下文。
            intent: 当前问题已识别的业务意图。
            intent_analysis: 当前问题的结构化意图分析结果，用于叶子路由和 Prompt 约束。

        返回:
            可供 SSE 逐段输出的问答执行计划。
        """
        retrieval_result = self.retrieval_service.search(
            question,
            intent=intent,
            intent_route_ids=intent_analysis.leaf_routes if intent_analysis else None,
        )
        if retrieval_result.retrieval_status == "empty":
            return RagAnswerPlan(
                references=[],
                retrieval_status="empty",
                stream=self.llm_service.stream_text(retrieval_result.fallback_answer),
            )

        prompt_messages = self._build_prompt_messages(
            question=question,
            context_text=retrieval_result.context_text,
            history_messages=history_messages or [],
            intent=intent,
            intent_analysis=intent_analysis,
        )
        return RagAnswerPlan(
            references=retrieval_result.references,
            retrieval_status=retrieval_result.retrieval_status,
            stream=self.llm_service.stream_answer(prompt_messages),
        )

    def _build_prompt_messages(
        self,
        question: str,
        context_text: str,
        history_messages: Sequence[ChatMessage],
        intent: str | None,
        intent_analysis: IntentAnalysis | None,
    ) -> list[dict[str, str]]:
        """构造发送给大模型的消息列表。

        参数:
            question: 用户当前问题。
            context_text: 检索到的知识片段文本。
            history_messages: 最近会话历史。
            intent: 当前问题已识别的业务意图。
            intent_analysis: 结构化意图分析结果。

        返回:
            供 LLM SDK 直接使用的消息列表。
        """
        messages: list[dict[str, str]] = [{"role": "system", "content": self._build_system_prompt()}]
        messages.extend(self._build_history_messages(history_messages))
        messages.append({"role": "user", "content": self._build_user_prompt(question, context_text, intent, intent_analysis)})
        return messages

    def _build_system_prompt(self) -> str:
        """构造系统提示词。

        返回:
            约束模型边界的系统提示词。
        """
        return (
            "你是企业智能客服助手，只能基于给定的知识片段和历史对话回答。"
            "如果知识片段不足以确认答案，必须明确说“抱歉，我没有在当前知识库中找到足够信息，建议联系人工客服确认。”"
            "禁止编造规则、条款、时间、价格、流程或任何未在材料中出现的信息。"
            "回答时要简洁、准确、可执行，优先先给结论，再给必要条件。"
            "如果知识片段之间存在冲突，优先采用更具体、更新、置信度更高的来源，并简要说明存在冲突。"
            "如果片段被标记为低置信，且无法被其他片段交叉确认，必须拒答并建议人工确认。"
            "回答前必须先执行证据校验清单：强规则优先、支持事实不得覆盖强规则、低置信候选不得单独作为结论。"
        )

    def _build_history_messages(self, history_messages: Sequence[ChatMessage]) -> list[dict[str, str]]:
        """整理最近对话历史，控制上下文长度。

        参数:
            history_messages: 会话历史消息。

        返回:
            可拼接进提示词的历史消息列表。
        """
        relevant_messages = self._select_history_messages(history_messages)
        formatted_messages: list[dict[str, str]] = []
        for message in relevant_messages:
            if message.role not in {"user", "assistant"}:
                continue
            formatted_messages.append(
                {
                    "role": message.role,
                    "content": message.content,
                }
            )
        return formatted_messages

    def _select_history_messages(self, history_messages: Sequence[ChatMessage]) -> list[ChatMessage]:
        """截取最近的若干轮历史消息。

        参数:
            history_messages: 会话历史消息。

        返回:
            截断后的历史消息列表。
        """
        messages = list(history_messages)
        if messages and messages[-1].role == "user":
            messages = messages[:-1]
        max_messages = max(settings.rag_history_turns, 0) * 2
        if max_messages <= 0:
            return []
        return messages[-max_messages:]

    def _build_user_prompt(
        self,
        question: str,
        context_text: str,
        intent: str | None,
        intent_analysis: IntentAnalysis | None,
    ) -> str:
        """构造当前问题与检索上下文的用户提示词。

        参数:
            question: 用户当前问题。
            context_text: 检索到的知识片段文本。
            intent: 当前问题已识别的业务意图。
            intent_analysis: 结构化意图分析结果。

        返回:
            供模型回答当前问题的用户提示词。
        """
        if context_text:
            context_block = f"检索到的知识片段（按相关度从高到低排序）：\n{context_text}"
        else:
            context_block = "检索到的知识片段：无"

        return (
            "请严格遵守以下要求回答问题：\n"
            "1. 只能依据知识片段和历史对话回答，不得引入外部信息。\n"
            "2. 如果信息不足或无法确认，直接返回标准兜底话术，不要猜测。\n"
            "3. 回答中如涉及条件、步骤、限制，请分条说明。\n"
            "4. 不要输出你自己的思考过程。\n\n"
            "5. 如果上下文包含【强规则证据】和【支持事实证据】，必须优先依据强规则证据回答。\n"
            "6. 如果问题涉及价格、订单修改、订单取消、配送时效、物流异常、退款或补发，但证据包没有直接规则支撑，必须拒答。\n\n"
            f"用户意图：{self._format_intent_analysis(intent, intent_analysis)}\n\n"
            f"{context_block}\n\n"
            f"当前问题：{question}"
        )

    def _format_intent_analysis(self, intent: str | None, intent_analysis: IntentAnalysis | None) -> str:
        """格式化结构化意图信息。

        参数:
            intent: 当前问题已识别的一级意图。
            intent_analysis: 结构化意图分析结果。

        返回:
            可写入 Prompt 的简短意图摘要。
        """
        if intent_analysis is None:
            return intent or "其他咨询"

        secondary_text = "、".join(intent_analysis.secondary_intents) or "无"
        route_text = "、".join(intent_analysis.leaf_routes) or "未指定"
        risk_text = "、".join(intent_analysis.risk_flags) or "无"
        return (
            f"{intent_analysis.primary_intent}；次级意图：{secondary_text}；"
            f"叶子路由：{route_text}；置信度：{intent_analysis.confidence:.2f}；风险标记：{risk_text}"
        )
