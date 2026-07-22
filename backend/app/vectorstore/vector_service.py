from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from app.core.config import settings
from app.models.knowledge_document import KnowledgeDocument
from app.vectorstore.chroma_client import get_chroma_client


@dataclass(slots=True)
class SearchHit:
    """知识库检索结果。"""

    document_id: int
    document_name: str
    chunk_id: str
    chunk_index: int
    snippet: str
    score: float


class VectorService:
    """知识库向量服务。"""

    def __init__(self) -> None:
        """初始化向量服务。"""
        self.chroma_client = get_chroma_client()

    def upsert_document(self, document: KnowledgeDocument, chunks: Sequence[str], index_version: str) -> int:
        """将文档片段写入向量库。

        参数:
            document: 知识文档实体。
            chunks: 已切分的片段列表。
            index_version: 当前切分与索引策略版本，用于后续判断是否需要重建。

        返回:
            实际写入的片段数量。
        """
        if not chunks:
            return 0

        collection = self.chroma_client.get_collection()
        embeddings = self.chroma_client.embedding_function(list(chunks))
        ids = []
        documents = []
        metadatas = []
        for index, chunk in enumerate(chunks, start=1):
            chunk_id = f"{document.id}:{index}"
            ids.append(chunk_id)
            documents.append(chunk)
            metadatas.append(
                {
                    "document_id": document.id,
                    "document_name": document.file_name,
                    "chunk_id": chunk_id,
                    "chunk_index": index,
                    "file_type": document.file_type,
                    "content_hash": document.content_hash,
                    "status": document.status,
                    "index_version": index_version,
                }
            )

        collection.upsert(ids=ids, embeddings=embeddings, documents=documents, metadatas=metadatas)
        return len(ids)

    def document_index_ready(
        self,
        document_id: int,
        chunk_count: int,
        content_hash: str,
        index_version: str,
    ) -> bool:
        """判断指定文档的向量索引是否与当前内容和切分版本一致。

        参数:
            document_id: 知识文档 ID。
            chunk_count: 数据库记录的片段数量。
            content_hash: 当前文档内容哈希。
            index_version: 当前切分与索引策略版本。

        返回:
            数量、内容哈希和索引版本全部一致时返回 True，否则返回 False。
        """
        if chunk_count <= 0:
            return False

        collection = self.chroma_client.get_collection()
        existing = collection.get(where={"document_id": document_id}, include=["metadatas"])
        ids = existing.get("ids") or []
        metadatas = existing.get("metadatas") or []
        if len(ids) != chunk_count or len(metadatas) != chunk_count:
            return False

        return all(
            metadata.get("content_hash") == content_hash
            and metadata.get("index_version") == index_version
            for metadata in metadatas
        )

    def delete_document(self, document_id: int, chunk_count: int | None = None) -> int:
        """从向量库中删除指定文档的全部片段。

        参数:
            document_id: 文档 ID。
            chunk_count: 数据库中记录的片段数量；当前保留该参数以兼容调用方和后续扩展。

        返回:
            被删除的片段数量。
        """
        collection = self.chroma_client.get_collection()
        ids = self._get_document_chunk_ids(collection, document_id)

        if not ids:
            return 0

        collection.delete(ids=ids)
        return len(ids)

    def count_document_chunks(self, document_id: int) -> int:
        """统计指定文档在向量库中的片段数量。

        参数:
            document_id: 文档 ID。

        返回:
            该文档已写入向量库的片段数量。
        """
        collection = self.chroma_client.get_collection()
        return len(self._get_document_chunk_ids(collection, document_id))

    def search(
        self,
        question: str,
        top_k: int | None = None,
        score_threshold: float | None = None,
        document_ids: Sequence[int] | None = None,
    ) -> list[SearchHit]:
        """根据用户问题搜索最相关的知识片段。

        参数:
            question: 用户问题。
            top_k: 召回条数上限。
            score_threshold: 最低可接受相似度。
            document_ids: 可选文档 ID 范围，用于多知识库路由后的定向检索。

        返回:
            按相关性排序的检索结果列表。
        """
        query = question.strip()
        if not query:
            return []

        collection = self.chroma_client.get_collection()
        query_embeddings = self.chroma_client.embedding_function([query])
        available_count = collection.count()
        if available_count <= 0:
            return []
        requested_size = top_k or settings.rag_top_k
        result_size = min(requested_size, available_count)
        result = self._query_collection(
            collection=collection,
            query_embeddings=query_embeddings,
            result_size=result_size,
            document_ids=document_ids,
        )

        documents = (result.get("documents") or [[]])[0] or []
        metadatas = (result.get("metadatas") or [[]])[0] or []
        distances = (result.get("distances") or [[]])[0] or []

        hits: list[SearchHit] = []
        seen_chunk_ids: set[str] = set()
        for document_text, metadata, distance in zip(documents, metadatas, distances):
            chunk_id = str(metadata.get("chunk_id") or "")
            if not chunk_id or chunk_id in seen_chunk_ids:
                continue
            if document_ids and int(metadata.get("document_id") or 0) not in set(document_ids):
                continue
            seen_chunk_ids.add(chunk_id)

            score = max(0.0, min(1.0, 1.0 - float(distance or 0.0)))
            if score_threshold is not None and score < score_threshold:
                continue

            hits.append(
                SearchHit(
                    document_id=int(metadata.get("document_id") or 0),
                    document_name=str(metadata.get("document_name") or ""),
                    chunk_id=chunk_id,
                    chunk_index=int(metadata.get("chunk_index") or 0),
                    snippet=str(document_text or "").strip(),
                    score=score,
                )
            )

        return hits

    def _query_collection(
        self,
        collection,
        query_embeddings: list[list[float]],
        result_size: int,
        document_ids: Sequence[int] | None,
    ) -> dict[str, object]:
        """执行 Chroma 查询并兼容文档过滤失败的情况。

        参数:
            collection: Chroma 集合对象。
            query_embeddings: 查询向量。
            result_size: 返回结果数量。
            document_ids: 可选文档 ID 过滤范围。

        返回:
            Chroma 原始查询结果。
        """
        query_kwargs: dict[str, object] = {
            "query_embeddings": query_embeddings,
            "n_results": result_size,
            "include": ["documents", "metadatas", "distances"],
        }
        if document_ids:
            unique_document_ids = list(dict.fromkeys(int(document_id) for document_id in document_ids))
            query_kwargs["where"] = (
                {"document_id": unique_document_ids[0]}
                if len(unique_document_ids) == 1
                else {"document_id": {"$in": unique_document_ids}}
            )

        try:
            return collection.query(**query_kwargs)
        except Exception:  # noqa: BLE001
            # Chroma 版本或底层索引对 where 过滤支持不一致时，退回全局查询后在业务层过滤。
            query_kwargs.pop("where", None)
            query_kwargs["n_results"] = min(result_size * 3, collection.count())
            return collection.query(**query_kwargs)

    def _get_document_chunk_ids(self, collection, document_id: int) -> list[str]:
        """查询指定文档在向量库中的全部片段 ID。

        参数:
            collection: Chroma 集合对象。
            document_id: 文档 ID。

        返回:
            指定文档对应的全部片段 ID 列表。
        """
        existing = collection.get(where={"document_id": document_id})
        ids = existing.get("ids") or []
        return [str(chunk_id) for chunk_id in ids if chunk_id]
