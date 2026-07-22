from __future__ import annotations

import re


class SemanticTextSplitter:
    """面向客服知识库的语义切分服务。

    说明:
        该切分器优先按段落、标题、列表项和完整句子切分，只有在单个句子仍然过长时才退化为
        较小窗口。这样可以避免引用片段从逗号、半句话或上一段残片开始，降低检索引用的阅读成本。
    """

    _SENTENCE_SPLIT_PATTERN = re.compile(r"(?<=[。！？!?；;])\s*")
    _CLAUSE_SPLIT_PATTERN = re.compile(r"(?<=[，,、：:])\s*")
    index_version = "semantic-v2"

    def split(self, text: str, chunk_size: int = 900, overlap_units: int = 1) -> list[str]:
        """将长文档切分为语义完整的知识片段。

        参数:
            text: 待切分的原始文本。
            chunk_size: 单个知识片段的目标最大字符数。
            overlap_units: 相邻片段之间复用的语义单元数量，用于保留上下文衔接。

        返回:
            语义边界尽量完整的知识片段列表。
        """
        normalized = self._normalize_text(text)
        if not normalized:
            return []

        units = self._build_semantic_units(normalized, chunk_size)
        return self._merge_units(units, chunk_size, overlap_units)

    def _normalize_text(self, text: str) -> str:
        """规范化换行和空白，保留段落边界。

        参数:
            text: 原始文本。

        返回:
            保留空行段落边界后的规范化文本。
        """
        normalized = re.sub(r"\r\n?", "\n", text)
        normalized = re.sub(r"[ \t]+", " ", normalized)
        normalized = re.sub(r"\n{3,}", "\n\n", normalized)
        lines = [line.strip() for line in normalized.splitlines()]
        cleaned_lines: list[str] = []
        previous_blank = False
        for line in lines:
            if line:
                cleaned_lines.append(line)
                previous_blank = False
                continue
            if not previous_blank:
                cleaned_lines.append("")
            previous_blank = True
        return "\n".join(cleaned_lines).strip()

    def _build_semantic_units(self, text: str, chunk_size: int) -> list[str]:
        """提取段落级和句子级语义单元。

        参数:
            text: 已规范化的文本。
            chunk_size: 单个片段的目标最大字符数。

        返回:
            可用于后续合并的语义单元列表。
        """
        paragraphs = [paragraph.strip() for paragraph in re.split(r"\n\s*\n", text) if paragraph.strip()]
        units: list[str] = []
        for paragraph in paragraphs:
            if len(paragraph) <= chunk_size:
                units.append(paragraph)
                continue
            units.extend(self._split_large_paragraph(paragraph, chunk_size))
        cleaned_units = [unit for unit in units if unit.strip()]
        return self._restore_answer_context(cleaned_units, chunk_size)

    def _split_large_paragraph(self, paragraph: str, chunk_size: int) -> list[str]:
        """把超长段落拆成完整句子或结构化行。

        参数:
            paragraph: 超过目标长度的段落。
            chunk_size: 单个片段的目标最大字符数。

        返回:
            尽量不破坏句子的语义单元列表。
        """
        structural_units = self._split_structural_lines(paragraph)
        if len(structural_units) > 1:
            units: list[str] = []
            for unit in structural_units:
                if len(unit) <= chunk_size:
                    units.append(unit)
                else:
                    units.extend(self._split_by_sentence(unit, chunk_size))
            return units
        return self._split_by_sentence(paragraph, chunk_size)

    def _split_structural_lines(self, paragraph: str) -> list[str]:
        """按 Markdown 标题、编号条款和列表项拆分结构化段落。

        参数:
            paragraph: 待拆分段落。

        返回:
            结构化语义单元列表；无法识别结构时返回原段落。
        """
        lines = [line.strip() for line in paragraph.splitlines() if line.strip()]
        if len(lines) <= 1:
            return [paragraph]

        units: list[str] = []
        current: list[str] = []
        for line in lines:
            if self._is_structural_boundary(line) and current:
                units.append("\n".join(current).strip())
                current = [line]
            else:
                current.append(line)
        if current:
            units.append("\n".join(current).strip())
        return units if len(units) > 1 else [paragraph]

    def _is_structural_boundary(self, line: str) -> bool:
        """判断文本行是否适合作为新的语义单元开头。

        参数:
            line: 待判断的文本行。

        返回:
            标题、编号条款、列表项、问答行返回 True。
        """
        return bool(
            re.match(r"^(#{1,6}\s+|[-*]\s+|\d+[.、]\s+|[一二三四五六七八九十]+[、.]\s*)", line)
            or re.match(r"^Q[:：]", line, flags=re.IGNORECASE)
        )

    def _split_by_sentence(self, text: str, chunk_size: int) -> list[str]:
        """按句号、问号、感叹号和分号拆分文本。

        参数:
            text: 待拆分文本。
            chunk_size: 单个片段的目标最大字符数。

        返回:
            句子级语义单元列表。
        """
        sentences = [sentence.strip() for sentence in self._SENTENCE_SPLIT_PATTERN.split(text) if sentence.strip()]
        units: list[str] = []
        for sentence in sentences:
            if len(sentence) <= chunk_size:
                units.append(sentence)
                continue
            units.extend(self._split_long_sentence(sentence, chunk_size))
        return units

    def _split_long_sentence(self, sentence: str, chunk_size: int) -> list[str]:
        """把极长句子按逗号、顿号或冒号拆分。

        参数:
            sentence: 超过目标长度的长句。
            chunk_size: 单个片段的目标最大字符数。

        返回:
            子句级语义单元列表；仍然过长时使用安全字符窗口兜底。
        """
        clauses = [clause.strip() for clause in self._CLAUSE_SPLIT_PATTERN.split(sentence) if clause.strip()]
        if len(clauses) <= 1:
            return self._split_by_window(sentence, chunk_size)

        units = self._merge_units(clauses, chunk_size, overlap_units=0)
        result: list[str] = []
        for unit in units:
            if len(unit) <= chunk_size:
                result.append(unit)
            else:
                result.extend(self._split_by_window(unit, chunk_size))
        return result

    def _split_by_window(self, text: str, chunk_size: int) -> list[str]:
        """在无法找到语义边界时使用字符窗口兜底。

        参数:
            text: 待兜底切分的超长文本。
            chunk_size: 单个片段的最大字符数。

        返回:
            已尽量清理首尾残留标点的片段列表。
        """
        chunks: list[str] = []
        for start in range(0, len(text), chunk_size):
            chunk = self._clean_chunk_boundary(text[start : start + chunk_size])
            if chunk:
                chunks.append(chunk)
        return chunks

    def _merge_units(self, units: list[str], chunk_size: int, overlap_units: int) -> list[str]:
        """把较小语义单元合并为最终知识片段。

        参数:
            units: 句子、段落或列表项级语义单元。
            chunk_size: 单个片段的目标最大字符数。
            overlap_units: 相邻片段之间复用的语义单元数量。

        返回:
            合并后的知识片段列表。
        """
        chunks: list[str] = []
        current_units: list[str] = []
        for unit in units:
            candidate_units = [*current_units, unit]
            candidate = "\n\n".join(candidate_units).strip()
            if len(candidate) <= chunk_size:
                current_units = candidate_units
                continue
            if current_units:
                chunks.append(self._clean_chunk_boundary("\n\n".join(current_units)))
                current_units = self._bounded_overlap_tail(current_units, unit, chunk_size, overlap_units)
            if len(unit) > chunk_size:
                chunks.extend(self._split_long_sentence(unit, chunk_size))
                current_units = []
            elif current_units and len("\n\n".join([*current_units, unit]).strip()) > chunk_size:
                current_units = [unit]
            else:
                current_units.append(unit)
        if current_units:
            chunks.append(self._clean_chunk_boundary("\n\n".join(current_units)))
        return [chunk for chunk in chunks if chunk]

    def _restore_answer_context(self, units: list[str], chunk_size: int) -> list[str]:
        """为答案型语义单元补回上一条问题，避免引用从 A 行突兀开始。

        参数:
            units: 已按段落、结构行和句子拆出的语义单元。
            chunk_size: 单个片段目标长度，用于判断补充上下文后是否仍可控。

        返回:
            已尽量保留 Q/A 关系的语义单元列表。
        """
        restored_units: list[str] = []
        previous_question = ""
        for unit in units:
            cleaned_unit = unit.strip()
            if self._starts_with_answer(cleaned_unit) and previous_question:
                candidate = f"{previous_question}\n{cleaned_unit}"
                if len(candidate) <= chunk_size:
                    cleaned_unit = candidate

            restored_units.append(cleaned_unit)
            question = self._extract_trailing_question(cleaned_unit)
            if question:
                previous_question = question
        return restored_units

    def _starts_with_answer(self, text: str) -> bool:
        """判断语义单元是否以问答结构中的答案行开头。

        参数:
            text: 待判断的语义单元文本。

        返回:
            以 A/答 开头时返回 True，否则返回 False。
        """
        return bool(re.match(r"^(A|答)[:：]", text.strip(), flags=re.IGNORECASE))

    def _extract_trailing_question(self, text: str) -> str:
        """提取语义单元末尾最近的一条问题行。

        参数:
            text: 待提取问题上下文的语义单元文本。

        返回:
            最近的 Q/问 行；不存在时返回空字符串。
        """
        for line in reversed([line.strip() for line in text.splitlines() if line.strip()]):
            if re.match(r"^(Q|问)[:：]", line, flags=re.IGNORECASE):
                return line
        return ""

    def _bounded_overlap_tail(
        self,
        units: list[str],
        next_unit: str,
        chunk_size: int,
        overlap_units: int,
    ) -> list[str]:
        """截取不会导致下一个片段超长的重叠语义单元。

        参数:
            units: 当前片段中的语义单元。
            next_unit: 即将放入下一个片段的语义单元。
            chunk_size: 单个片段目标长度。
            overlap_units: 希望复用的语义单元数量。

        返回:
            在长度约束内可复用的尾部语义单元列表。
        """
        overlap_tail = self._overlap_tail(units, overlap_units)
        while overlap_tail:
            candidate = "\n\n".join([*overlap_tail, next_unit]).strip()
            if len(candidate) <= chunk_size:
                return overlap_tail
            overlap_tail = overlap_tail[1:]
        return []

    def _overlap_tail(self, units: list[str], overlap_units: int) -> list[str]:
        """截取相邻片段复用的完整语义单元。

        参数:
            units: 当前片段中的语义单元。
            overlap_units: 需要复用的单元数量。

        返回:
            可作为下一片段开头的完整语义单元列表。
        """
        if overlap_units <= 0:
            return []
        return units[-overlap_units:]

    def _clean_chunk_boundary(self, text: str) -> str:
        """清理片段首尾无意义标点和空白。

        参数:
            text: 待清理的片段文本。

        返回:
            不以逗号、顿号等残留标点开头的片段文本。
        """
        cleaned = text.strip()
        cleaned = re.sub(r"^[，,、；;：:\s]+", "", cleaned)
        cleaned = re.sub(r"\s+$", "", cleaned)
        return cleaned
