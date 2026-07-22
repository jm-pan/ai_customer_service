from __future__ import annotations

import re

from app.schemas.chat import ChatReferenceItem

DOCUMENT_DISPLAY_NAMES = {
    "presales_product_info_guide.md": "售前咨询·产品信息",
    "presales_pricing_policy.txt": "售前咨询·价格政策",
    "presales_purchase_process_guide.pdf": "售前咨询·购买流程",
    "order_query_guide.md": "订单管理·订单查询",
    "order_modify_guide.txt": "订单管理·订单修改",
    "order_cancel_policy.pdf": "订单管理·订单取消",
    "logistics_query_guide.md": "物流配送·物流查询",
    "logistics_delivery_time_policy.txt": "物流配送·配送时效",
    "logistics_exception_troubleshooting.pdf": "物流配送·物流异常",
}


class FollowUpSuggestionService:
    """追问建议生成服务。

    说明:
        追问建议在答案生成完成后执行，使用“用户问题 + 实际回答 + 引用来源”动态抽取后续可能关心的点。
        这里不额外调用 LLM，避免一次问答产生二次模型成本；建议只作为前端交互提示，不参与事实判断。
    """

    def build(
        self,
        question: str,
        answer: str,
        intent: str | None,
        references: list[ChatReferenceItem],
        retrieval_status: str,
    ) -> list[str]:
        """根据问题、实际回答和引用来源生成动态追问建议。

        参数:
            question: 用户本轮问题。
            answer: 模型已经返回给用户的完整回答。
            intent: 已识别的用户意图。
            references: 本轮回答使用的引用来源。
            retrieval_status: 本轮检索状态。

        返回:
            适合前端展示的追问建议列表，最多返回 3 条。
        """
        _ = intent
        topic = self._extract_topic(question)
        if retrieval_status == "empty":
            return self._unique_limited(
                [
                    f"关于“{topic}”，需要补充哪些信息才能继续判断？",
                    "当前知识库里哪些业务主题可以继续查询？",
                    f"如果知识库暂时没有“{topic}”规则，应该如何转人工确认？",
                ],
                limit=3,
            )

        suggestions: list[str] = []
        suggestions.extend(self._build_from_constraints(question, answer))
        suggestions.extend(self._build_from_required_materials(answer))
        suggestions.extend(self._build_from_basis(answer))
        suggestions.extend(self._build_from_references(question, references))
        suggestions.append(f"能否把“{topic}”的下一步处理整理成操作清单？")
        return self._unique_limited(suggestions, limit=3)

    def _build_from_constraints(self, question: str, answer: str) -> list[str]:
        """从答案中的限制条件生成追问。

        参数:
            question: 用户原始问题。
            answer: 模型完整回答。

        返回:
            围绕限制条件延展出的候选追问。
        """
        topic = self._extract_topic(question)
        constraint_sentences = self._select_sentences(
            answer,
            keywords=("不能", "不得", "不支持", "无法", "为准", "建议人工", "需要先", "必须"),
        )
        suggestions: list[str] = []
        for sentence in constraint_sentences[:1]:
            phrase = self._compress_sentence(sentence, max_length=24)
            suggestions.append(f"如果{phrase}，{topic}还可以怎么处理？")
        return suggestions

    def _build_from_required_materials(self, answer: str) -> list[str]:
        """从答案中的材料或信息要求生成追问。

        参数:
            answer: 模型完整回答。

        返回:
            围绕材料准备生成的候选追问。
        """
        material_phrase = self._extract_material_phrase(answer)
        if not material_phrase:
            return []
        return [f"这些材料里，{material_phrase}应该如何准备或截图？"]

    def _build_from_basis(self, answer: str) -> list[str]:
        """从答案中的处理依据生成追问。

        参数:
            answer: 模型完整回答。

        返回:
            围绕处理依据生成的候选追问。
        """
        basis_match = re.search(r"以([^。；;\n]{2,24}?)(?:为准|结果为准)", answer)
        if not basis_match:
            return []
        basis = basis_match.group(1).strip("，,、 ")
        if not basis:
            return []
        return [f"如果{basis}和页面展示不一致，应该按哪个结果处理？"]

    def _build_from_references(self, question: str, references: list[ChatReferenceItem]) -> list[str]:
        """基于引用文档生成可追溯的追问。

        参数:
            question: 用户原始问题。
            references: 本轮回答使用的引用来源。

        返回:
            围绕首个引用来源和当前主题生成的候选追问。
        """
        if not references:
            return []
        topic = self._extract_topic(question)
        document_name = self._format_document_name(references[0].document_name)
        if not document_name:
            return []
        return [f"《{document_name}》里还有哪些和“{topic}”相关的限制？"]

    def _format_document_name(self, document_name: str) -> str:
        """将内部知识库文件名转换为面向用户的中文业务名称。

        参数:
            document_name: 后端引用来源中的原始文件名。

        返回:
            中文业务分类名称；未知文件名返回通用知识库名称。
        """
        normalized = document_name.strip()
        if not normalized:
            return ""
        return DOCUMENT_DISPLAY_NAMES.get(normalized, "业务知识库文档")

    def _select_sentences(self, text: str, keywords: tuple[str, ...]) -> list[str]:
        """筛选包含关键约束词的句子。

        参数:
            text: 待分析文本。
            keywords: 用于判断句子价值的关键词。

        返回:
            按原文顺序返回的候选句子。
        """
        sentences = [sentence.strip() for sentence in re.split(r"[。！？!?\n]+", text) if sentence.strip()]
        return [sentence for sentence in sentences if any(keyword in sentence for keyword in keywords)]

    def _extract_material_phrase(self, answer: str) -> str:
        """从答案中抽取材料、截图或凭证相关短语。

        参数:
            answer: 模型完整回答。

        返回:
            便于拼接追问的问题短语；未识别时返回空字符串。
        """
        material_match = re.search(r"(?:提供|准备|收集|核对)([^。；;\n]{2,36})", answer)
        if not material_match:
            return ""
        phrase = material_match.group(1).strip("：:，,、 ")
        return self._compress_sentence(phrase, max_length=22)

    def _extract_topic(self, question: str) -> str:
        """从用户问题中抽取追问主题。

        参数:
            question: 用户原始问题。

        返回:
            用于追问展示的短主题。
        """
        normalized = re.sub(r"\s+", "", question.strip())
        normalized = re.sub(r"[？?。！!，,；;：:]+$", "", normalized)
        normalized = re.sub(r"(可以|能否|能不能|是否)?直接?补发吗?$", "", normalized)
        normalized = re.sub(r"(应该|需要)?怎么(处理|办理|操作).*$", "", normalized)
        normalized = normalized.strip("？?。！!，,；;：: ")
        if len(normalized) <= 18:
            return normalized or "这个问题"
        return f"{normalized[:18]}..."

    def _compress_sentence(self, sentence: str, max_length: int) -> str:
        """压缩句子为适合按钮展示的短文本。

        参数:
            sentence: 原始句子。
            max_length: 最大展示长度。

        返回:
            裁剪后的短文本。
        """
        normalized = re.sub(r"\s+", "", sentence.strip("。；;，, "))
        if len(normalized) <= max_length:
            return normalized
        return f"{normalized[:max_length]}..."

    def _unique_limited(self, suggestions: list[str], limit: int) -> list[str]:
        """对候选追问去重并裁剪数量。

        参数:
            suggestions: 候选追问列表。
            limit: 最大返回条数。

        返回:
            去重后不超过指定数量的追问列表。
        """
        unique_suggestions: list[str] = []
        seen: set[str] = set()
        for suggestion in suggestions:
            normalized = suggestion.strip()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            unique_suggestions.append(normalized)
            if len(unique_suggestions) >= limit:
                break
        return unique_suggestions
