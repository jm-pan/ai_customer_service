from __future__ import annotations

import hashlib
import math
import re
from functools import lru_cache
from pathlib import Path
from typing import Sequence

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.core.config import settings

try:
    import hnswlib
except ImportError as exc:  # pragma: no cover - 依赖缺失会在启动阶段直接暴露
    hnswlib = None
    _hnswlib_import_error = exc
else:
    _hnswlib_import_error = None


class HashEmbeddingFunction:
    """基于哈希词袋的本地向量化函数。"""

    def __init__(self, dimension: int = 256) -> None:
        """初始化哈希向量维度。

        参数:
            dimension: 向量维度，默认 256。
        """
        self.dimension = dimension

    @staticmethod
    def name() -> str:
        """返回向量函数的稳定名称。

        返回:
            Chroma 用于识别自定义向量函数的唯一名称。
        """
        return "hash_embedding_function"

    def __call__(self, input: Sequence[str]) -> list[list[float]]:
        """将文本列表转换为向量列表。

        参数:
            input: 待向量化的文本列表。

        返回:
            对应的浮点向量列表。
        """
        return [self._embed_text(text) for text in input]

    def _embed_text(self, text: str) -> list[float]:
        """将单条文本编码为固定维度向量。

        参数:
            text: 待编码文本。

        返回:
            归一化后的向量表示。
        """
        vector = [0.0] * self.dimension
        tokens = self._tokenize(text)

        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimension
            weight = 1.0 + min(len(token), 8) / 8.0
            vector[index] += weight

        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0:
            return vector
        return [value / norm for value in vector]

    def _tokenize(self, text: str) -> list[str]:
        """拆分用于哈希编码的中文和英文词元。

        参数:
            text: 待处理的原始文本。

        返回:
            兼顾单字和二字短语的词元列表。
        """
        raw_terms = re.findall(r"[a-zA-Z0-9]+|[\u4e00-\u9fff]+", text.lower())
        tokens: list[str] = []
        for term in raw_terms:
            if re.fullmatch(r"[a-zA-Z0-9]+", term):
                tokens.append(term)
                continue
            if len(term) == 1:
                tokens.append(term)
                continue
            tokens.extend(term)
            tokens.extend(term[index : index + 2] for index in range(len(term) - 1))

        return tokens or list(text)


def _patch_hnswlib_compatibility() -> None:
    """修补本地向量索引依赖在 Windows 轮子上的兼容差异。"""
    if hnswlib is None:
        raise RuntimeError("缺少 hnswlib 依赖，请先安装后端依赖后再启动应用") from _hnswlib_import_error

    if not hasattr(hnswlib.Index, "file_handle_count"):
        hnswlib.Index.file_handle_count = 0


class ChromaClient:
    """Chroma 本地向量客户端。"""

    def __init__(self) -> None:
        """初始化 Chroma 客户端和本地缓存目录。

        说明:
            当前项目在 Windows 环境下使用 Chroma 的 Rust 持久化后端会触发底层崩溃，
            因此这里改为嵌入式 SegmentAPI，并由业务层在启动时重建需要的向量索引。
        """
        self.persist_directory = Path(settings.chroma_persist_directory)
        self.persist_directory.mkdir(parents=True, exist_ok=True)
        self.embedding_function = HashEmbeddingFunction()
        _patch_hnswlib_compatibility()
        chroma_settings = ChromaSettings(
            chroma_api_impl="chromadb.api.segment.SegmentAPI",
            is_persistent=False,
            persist_directory=str(self.persist_directory),
            anonymized_telemetry=False,
            allow_reset=True,
        )
        self._client = chromadb.Client(chroma_settings)
        self._collection = None

    def get_collection(self):
        """获取知识库集合。

        返回:
            已创建或已打开的 Chroma 集合实例。
        """
        if self._collection is None:
            self._collection = self._client.get_or_create_collection(
                name=settings.chroma_collection_name,
                metadata={"hnsw:space": "cosine"},
            )
        return self._collection


@lru_cache(maxsize=1)
def get_chroma_client() -> ChromaClient:
    """返回单例 Chroma 客户端。"""
    return ChromaClient()
