from __future__ import annotations

import re
from pathlib import Path

import fitz


class DocumentParser:
    """知识文档解析服务。

    说明:
        该服务统一处理 txt、md、pdf 三类文件，避免上传入库和检索兜底各自维护一套解析逻辑。
        PDF 使用 PyMuPDF 按文本块抽取，并在进入切分与向量化前完成基础清洗。
    """

    def extract_text(self, file_name: str, raw_bytes: bytes) -> str:
        """从不同格式的文件中提取可检索文本。

        参数:
            file_name: 文件名，用于判断扩展名。
            raw_bytes: 文件原始字节。

        返回:
            清洗后的纯文本内容。

        异常:
            ValueError: 当文件格式不受支持或 PDF 无法解析时抛出。
        """
        suffix = Path(file_name).suffix.lower()
        if suffix in {".txt", ".md"}:
            return self._normalize_plain_text(self._decode_text(raw_bytes))
        if suffix == ".pdf":
            return self._extract_pdf_text(raw_bytes)
        raise ValueError(f"暂不支持的文件格式: {suffix}")

    def _extract_pdf_text(self, raw_bytes: bytes) -> str:
        """使用 PyMuPDF 提取并清洗 PDF 文本。

        参数:
            raw_bytes: PDF 文件字节。

        返回:
            按阅读顺序拼接并清洗后的 PDF 文本。

        异常:
            ValueError: 当 PDF 损坏或没有可提取文本时抛出。
        """
        try:
            document = fitz.open(stream=raw_bytes, filetype="pdf")
        except Exception as exc:  # noqa: BLE001
            raise ValueError("PDF 文件无法解析，请确认文件未损坏且包含可提取文本") from exc

        try:
            page_lines = [self._extract_pdf_page_lines(page) for page in document]
        finally:
            document.close()

        repeated_lines = self._find_repeated_pdf_noise(page_lines)
        cleaned_pages = [
            self._clean_pdf_page_lines(lines, repeated_lines)
            for lines in page_lines
        ]
        text = "\n\n".join(page for page in cleaned_pages if page.strip())
        if not text.strip():
            raise ValueError("PDF 文件没有可提取文本，暂不支持纯扫描图片 PDF")
        return self._normalize_plain_text(text)

    def _extract_pdf_page_lines(self, page: fitz.Page) -> list[str]:
        """按文本块坐标提取单页 PDF 文本行。

        参数:
            page: PyMuPDF 单页对象。

        返回:
            按从上到下、从左到右排序后的文本行列表。
        """
        blocks = page.get_text("blocks")
        sorted_blocks = sorted(blocks, key=lambda block: (round(float(block[1]), 1), round(float(block[0]), 1)))
        lines: list[str] = []
        for block in sorted_blocks:
            raw_text = str(block[4] or "")
            for line in raw_text.splitlines():
                cleaned_line = self._clean_pdf_line(line)
                if cleaned_line:
                    lines.append(cleaned_line)
        return lines

    def _find_repeated_pdf_noise(self, page_lines: list[list[str]]) -> set[str]:
        """识别 PDF 页眉、页脚和水印类重复文本。

        参数:
            page_lines: 每页提取出的文本行。

        返回:
            多页重复出现、适合在清洗阶段移除的文本集合。
        """
        line_counts: dict[str, int] = {}
        for lines in page_lines:
            candidates = set(lines[:2] + lines[-2:])
            for line in candidates:
                if self._is_page_number_line(line):
                    continue
                line_counts[line] = line_counts.get(line, 0) + 1

        repeated_threshold = max(2, len(page_lines) // 2 + 1)
        return {line for line, count in line_counts.items() if count >= repeated_threshold}

    def _clean_pdf_page_lines(self, lines: list[str], repeated_lines: set[str]) -> str:
        """清洗单页 PDF 文本行。

        参数:
            lines: 单页文本行列表。
            repeated_lines: 已识别出的重复页眉页脚文本。

        返回:
            清洗后的单页文本。
        """
        cleaned_lines: list[str] = []
        for line in lines:
            if line in repeated_lines or self._is_page_number_line(line):
                continue
            cleaned_lines.append(line)
        return "\n".join(cleaned_lines)

    def _clean_pdf_line(self, line: str) -> str:
        """清洗 PDF 单行中的杂乱字符和空白。

        参数:
            line: PDF 抽取出的原始文本行。

        返回:
            清洗后的文本行；无有效内容时返回空字符串。
        """
        cleaned = line.replace("\u00a0", " ").replace("\u3000", " ")
        cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if not cleaned:
            return ""
        if re.fullmatch(r"[-_—=]{3,}", cleaned):
            return ""
        return cleaned

    def _is_page_number_line(self, line: str) -> bool:
        """判断文本行是否为 PDF 页码噪声。

        参数:
            line: 待判断的文本行。

        返回:
            当文本行类似页码、分页标识时返回 True。
        """
        normalized = line.strip()
        return bool(
            re.fullmatch(r"\d+", normalized)
            or re.fullmatch(r"第\s*\d+\s*页\s*/\s*共\s*\d+\s*页", normalized)
            or re.fullmatch(r"Page\s+\d+\s+of\s+\d+", normalized, flags=re.IGNORECASE)
        )

    def _normalize_plain_text(self, text: str) -> str:
        """规范化纯文本，保留段落边界并压缩无意义空白。

        参数:
            text: 原始或 PDF 清洗后的文本。

        返回:
            适合后续切分、向量化和关键词兜底检索的文本。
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
        return "\n".join(self._merge_wrapped_lines(cleaned_lines)).strip()

    def _merge_wrapped_lines(self, lines: list[str]) -> list[str]:
        """合并 PDF 抽取中因页面换行产生的半句断行。

        参数:
            lines: 已清理空白后的文本行。

        返回:
            保留段落和列表边界、合并普通换行后的文本行。
        """
        merged_lines: list[str] = []
        for line in lines:
            if not line:
                merged_lines.append(line)
                continue
            if merged_lines and self._should_merge_with_previous(merged_lines[-1], line):
                merged_lines[-1] = f"{merged_lines[-1]}{self._line_joiner(merged_lines[-1], line)}{line}"
                continue
            merged_lines.append(line)
        return merged_lines

    def _should_merge_with_previous(self, previous_line: str, current_line: str) -> bool:
        """判断当前行是否应与上一行合并。

        参数:
            previous_line: 上一条非空或空文本行。
            current_line: 当前文本行。

        返回:
            普通段落被 PDF 行宽打断时返回 True，标题、列表项、问答项边界返回 False。
        """
        if not previous_line or self._is_structural_line(current_line):
            return False
        if self._is_heading_line(previous_line):
            return False
        return not previous_line.endswith(("。", "！", "？", "；", ";"))

    def _is_structural_line(self, line: str) -> bool:
        """判断文本行是否为标题、列表项或问答项。

        参数:
            line: 待判断的文本行。

        返回:
            结构化行返回 True。
        """
        return bool(re.match(r"^(#{1,6}\s+|[-*]\s+|\d+[.、]\s*|Q[:：]|A[:：])", line, flags=re.IGNORECASE))

    def _is_heading_line(self, line: str) -> bool:
        """判断文本行是否为标题行。

        参数:
            line: 待判断的文本行。

        返回:
            Markdown 标题行返回 True。
        """
        return bool(re.match(r"^#{1,6}\s+", line))

    def _line_joiner(self, previous_line: str, current_line: str) -> str:
        """返回合并两行时使用的连接符。

        参数:
            previous_line: 上一行文本。
            current_line: 当前行文本。

        返回:
            中英文之间保留空格，中文之间直接拼接。
        """
        if re.search(r"[\u4e00-\u9fff]$", previous_line) and re.match(r"^[\u4e00-\u9fff]", current_line):
            return ""
        return " "

    def _decode_text(self, raw_bytes: bytes) -> str:
        """对文本类文件执行多编码兜底解码。

        参数:
            raw_bytes: 文本文件原始字节。

        返回:
            解码后的文本内容。
        """
        for encoding in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                return raw_bytes.decode(encoding)
            except UnicodeDecodeError:
                continue
        return raw_bytes.decode("utf-8", errors="ignore")
