from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.knowledge_document import KnowledgeDocument
from app.repositories.knowledge_document_repository import KnowledgeDocumentRepository
from app.services.document_parser import DocumentParser
from app.services.knowledge_metadata_service import KnowledgeDocumentMetadata, KnowledgeMetadataService
from app.services.text_splitter import SemanticTextSplitter
from app.vectorstore.vector_service import VectorService


class KnowledgeService:
    """知识库管理服务。"""

    def __init__(self, db: Session) -> None:
        """初始化知识库服务。

        参数:
            db: 当前请求生命周期内的数据库会话。
        """
        self.db = db
        self.repository = KnowledgeDocumentRepository(db)
        self.vector_service = VectorService()
        self.document_parser = DocumentParser()
        self.metadata_service = KnowledgeMetadataService()
        self.text_splitter = SemanticTextSplitter()
        self.upload_root = Path(settings.knowledge_upload_directory)
        self.upload_root.mkdir(parents=True, exist_ok=True)
        self.seed_docs_root = Path(__file__).resolve().parents[2] / "seed_docs"

    def list_documents(self) -> list[KnowledgeDocument]:
        """查询当前有效的知识文档列表。

        返回:
            当前未删除的知识文档列表。
        """
        return self.repository.list_active()

    def _document_vectors_ready(self, document: KnowledgeDocument) -> bool:
        """判断知识文档的向量索引是否已经可用。

        参数:
            document: 待检查的知识文档实体。

        返回:
            当数据库记录、内容哈希和当前切分器版本都与向量库一致时返回 True，否则返回 False。
        """
        return self.vector_service.document_index_ready(
            document_id=document.id,
            chunk_count=document.chunk_count,
            content_hash=document.content_hash,
            index_version=self.text_splitter.index_version,
        )

    def _load_document_text(self, storage_path: Path) -> str:
        """从磁盘读取并解析知识文档文本。

        参数:
            storage_path: 文档文件路径。

        返回:
            解析后的纯文本内容。
        """
        if not storage_path.exists():
            raise FileNotFoundError(f"源文件不存在: {storage_path}")
        return self._extract_text(storage_path.name, storage_path.read_bytes())

    def _sync_document_vectors(self, document: KnowledgeDocument, content_text: str) -> KnowledgeDocument:
        """清理旧向量并重建指定文档的索引。

        参数:
            document: 待重建索引的知识文档实体。
            content_text: 文档原始文本内容。

        返回:
            已刷新后的知识文档实体。
        """
        chunks = self._split_text(content_text)
        if not chunks:
            raise ValueError("文档内容为空或无法切分")

        self.vector_service.delete_document(document.id, document.chunk_count)
        document.status = "ready"
        written = self.vector_service.upsert_document(document, chunks, index_version=self.text_splitter.index_version)
        document.chunk_count = written
        document.error_summary = None
        return self.repository.save(document)

    async def create_pending_upload_document(
        self,
        upload_file: UploadFile,
        created_by: int,
        preferred_route_id: str | None = None,
        preferred_display_name: str | None = None,
    ) -> tuple[KnowledgeDocument, int | None, bool]:
        """创建待处理的上传文档记录。

        参数:
            upload_file: 前端上传的文件对象。
            created_by: 上传人 ID。
            preferred_route_id: 前端手动选择的知识库路由；为空时自动识别。
            preferred_display_name: 前端手动填写的中文名；为空时自动生成。

        返回:
            三元组依次为新建或复用的知识文档、待替换的旧文档 ID、是否需要后台向量化。

        异常:
            ValueError: 当上传文件为空、解析失败或正文为空时抛出。
        """
        file_name = self._sanitize_file_name(upload_file.filename or "unknown.txt")
        file_type = self._extract_file_type(file_name)
        raw_bytes = await upload_file.read()
        if not raw_bytes:
            raise ValueError("上传文件为空")

        content_text = self._extract_text(file_name, raw_bytes)
        if not content_text.strip():
            raise ValueError("文档内容为空或无法解析")
        content_hash = hashlib.sha256(content_text.encode("utf-8")).hexdigest()
        metadata = self.metadata_service.build_metadata(
            file_name=file_name,
            content_text=content_text,
            preferred_route_id=preferred_route_id,
            preferred_display_name=preferred_display_name,
        )

        existing = self.repository.get_active_by_file_name(file_name)
        if existing and existing.content_hash == content_hash:
            return self._prepare_same_content_document(existing, metadata, raw_bytes, file_name)

        document = KnowledgeDocument(
            file_name=file_name,
            file_type=file_type,
            storage_path="",
            status="processing",
            chunk_count=0,
            content_hash=content_hash,
            error_summary=None,
            created_by=created_by,
            display_name=metadata.display_name,
            route_id=metadata.route_id,
            route_label=metadata.route_label,
        )
        document = self.repository.create(document)

        storage_path = self.upload_root / f"{document.id}_{file_name}"
        storage_path.write_bytes(raw_bytes)
        document.storage_path = str(storage_path)
        document = self.repository.save(document)
        return document, existing.id if existing and existing.status != "deleted" else None, True

    def _prepare_same_content_document(
        self,
        existing: KnowledgeDocument,
        metadata: KnowledgeDocumentMetadata,
        raw_bytes: bytes,
        file_name: str,
    ) -> tuple[KnowledgeDocument, int | None, bool]:
        """处理同名同内容文档的上传请求。

        参数:
            existing: 当前有效的同名文档。
            metadata: 根据本次上传请求推断出的展示名和路由。
            raw_bytes: 上传文件原始字节，用于补齐缺失的本地文件。
            file_name: 已清洗的文件名。

        返回:
            三元组依次为复用的文档、无待替换文档标记、是否仍需后台重建索引。
        """
        self._apply_metadata(existing, metadata)
        if self._document_vectors_ready(existing):
            existing.status = "ready"
            return self.repository.save(existing), None, False

        storage_path = Path(existing.storage_path) if existing.storage_path else self.upload_root / f"{existing.id}_{file_name}"
        if not storage_path.exists():
            storage_path.parent.mkdir(parents=True, exist_ok=True)
            storage_path.write_bytes(raw_bytes)
        existing.storage_path = str(storage_path)
        existing.status = "processing"
        existing.error_summary = None
        return self.repository.save(existing), None, True

    @classmethod
    def process_pending_document(cls, document_id: int, replace_document_id: int | None = None) -> None:
        """后台处理待入库文档的解析结果与向量索引。

        参数:
            document_id: 已创建的待处理文档 ID。
            replace_document_id: 同名旧文档 ID；新文档处理成功后才会下线旧文档。

        返回:
            无返回值，函数内部负责把文档状态推进到 ready 或 failed。
        """
        db = SessionLocal()
        try:
            service = cls(db)
            service._process_pending_document(document_id, replace_document_id)
        finally:
            db.close()

    def _process_pending_document(self, document_id: int, replace_document_id: int | None = None) -> None:
        """执行单个待处理文档的向量化任务。

        参数:
            document_id: 待处理文档 ID。
            replace_document_id: 同名旧文档 ID；新文档处理成功后才会清理其向量。

        返回:
            无返回值，函数内部提交数据库状态。
        """
        document = self.repository.get_by_id(document_id)
        if document is None or document.status == "deleted":
            return

        try:
            content_text = self._load_document_text(Path(document.storage_path))
            self._sync_document_vectors(document, content_text)
            if replace_document_id and replace_document_id != document.id:
                self._retire_replaced_document(replace_document_id)
        except Exception as exc:  # noqa: BLE001
            document.status = "failed"
            document.error_summary = str(exc)[:255]
            self.repository.save(document)

    def _retire_replaced_document(self, document_id: int) -> None:
        """下线被同名新版本替换的旧文档。

        参数:
            document_id: 待下线的旧文档 ID。

        返回:
            无返回值，函数内部清理旧文档向量并标记删除。
        """
        document = self.repository.get_by_id(document_id)
        if document is None or document.status == "deleted":
            return
        self.vector_service.delete_document(document.id, document.chunk_count)
        document.status = "deleted"
        document.chunk_count = 0
        document.error_summary = "同名知识文档已被新版本替换。"
        self.repository.save(document)

    async def upload_document(
        self,
        upload_file: UploadFile,
        created_by: int,
        preferred_route_id: str | None = None,
        preferred_display_name: str | None = None,
    ) -> KnowledgeDocument:
        """上传并入库知识文档。

        参数:
            upload_file: 前端上传的文件对象。
            created_by: 上传人 ID。
            preferred_route_id: 前端手动选择的知识库路由；为空时自动识别。
            preferred_display_name: 前端手动填写的中文名；为空时自动生成。

        返回:
            已完成向量化的知识文档。
        """
        file_name = self._sanitize_file_name(upload_file.filename or "unknown.txt")
        file_type = self._extract_file_type(file_name)
        raw_bytes = await upload_file.read()
        if not raw_bytes:
            raise ValueError("上传文件为空")

        content_text = self._extract_text(file_name, raw_bytes)
        if not content_text.strip():
            raise ValueError("文档内容为空或无法解析")
        content_hash = hashlib.sha256(content_text.encode("utf-8")).hexdigest()
        metadata = self.metadata_service.build_metadata(
            file_name=file_name,
            content_text=content_text,
            preferred_route_id=preferred_route_id,
            preferred_display_name=preferred_display_name,
        )

        existing = self.repository.get_active_by_file_name(file_name)
        if existing and existing.content_hash == content_hash:
            self._apply_metadata(existing, metadata)
            if self._document_vectors_ready(existing):
                return self.repository.save(existing)

            storage_path = Path(existing.storage_path) if existing.storage_path else self.upload_root / f"{existing.id}_{file_name}"
            if not storage_path.exists():
                storage_path.parent.mkdir(parents=True, exist_ok=True)
                storage_path.write_bytes(raw_bytes)
            if not existing.storage_path:
                existing.storage_path = str(storage_path)
                self.repository.save(existing)
            return self._sync_document_vectors(existing, content_text)

        existing_chunk_count = existing.chunk_count if existing is not None else 0
        if existing and existing.status != "deleted":
            if existing_chunk_count > 0:
                self.vector_service.delete_document(existing.id, existing_chunk_count)
            existing.status = "deleted"
            existing.chunk_count = 0
            existing.error_summary = None
            self.repository.save(existing)

        document = KnowledgeDocument(
            file_name=file_name,
            file_type=file_type,
            storage_path="",
            status="processing",
            chunk_count=0,
            content_hash=content_hash,
            error_summary=None,
            created_by=created_by,
            display_name=metadata.display_name,
            route_id=metadata.route_id,
            route_label=metadata.route_label,
        )
        document = self.repository.create(document)

        storage_path = self.upload_root / f"{document.id}_{file_name}"
        storage_path.write_bytes(raw_bytes)
        document.storage_path = str(storage_path)
        self.repository.save(document)

        try:
            return self._sync_document_vectors(document, content_text)
        except Exception as exc:  # noqa: BLE001
            document.status = "failed"
            document.error_summary = str(exc)[:255]
            self.repository.save(document)
            raise

    async def preview_document_metadata(
        self,
        upload_file: UploadFile,
        preferred_route_id: str | None = None,
    ) -> KnowledgeDocumentMetadata:
        """预览上传文档的中文名和知识库路由。

        参数:
            upload_file: 前端选择但尚未正式入库的文件对象。
            preferred_route_id: 前端手动选择的知识库路由；为空或 auto 时由后端自动识别。

        返回:
            根据文件名、正文关键词和可选手动路由生成的元数据。

        异常:
            ValueError: 当文件为空、格式不支持或无法解析出有效文本时抛出。
        """
        file_name = self._sanitize_file_name(upload_file.filename or "unknown.txt")
        raw_bytes = await upload_file.read()
        if not raw_bytes:
            raise ValueError("上传文件为空")

        content_text = self._extract_text(file_name, raw_bytes)
        if not content_text.strip():
            raise ValueError("文档内容为空或无法解析")
        return self.metadata_service.build_metadata(
            file_name=file_name,
            content_text=content_text,
            preferred_route_id=preferred_route_id,
            preferred_display_name=None,
        )

    def delete_document(self, document_id: int) -> KnowledgeDocument:
        """删除知识文档并同步清理向量数据。

        参数:
            document_id: 待删除的知识文档 ID。

        返回:
            已标记删除的知识文档。
        """
        document = self.repository.get_by_id(document_id)
        if document is None:
            raise LookupError("知识文档不存在")
        if document.status == "deleted":
            return document

        self.vector_service.delete_document(document.id, document.chunk_count)
        storage_path = Path(document.storage_path)
        if storage_path.exists() and self._is_local_upload(storage_path):
            storage_path.unlink()

        document.status = "deleted"
        document.chunk_count = 0
        document.error_summary = None
        return self.repository.save(document)

    def bootstrap_seed_documents(self, uploader_id: int = 1) -> int:
        """初始化种子知识文档。

        参数:
            uploader_id: 负责创建种子文档的用户 ID。

        返回:
            本次实际导入或更新的文档数量。
        """
        if not self.seed_docs_root.exists():
            return 0

        affected = 0
        seed_file_names = {
            file_path.name
            for file_path in self.seed_docs_root.iterdir()
            if file_path.is_file() and file_path.suffix.lower() in {".txt", ".md", ".pdf"}
        }
        affected += self._delete_removed_seed_documents(seed_file_names)
        for file_path in sorted(self.seed_docs_root.iterdir()):
            if not file_path.is_file() or file_path.suffix.lower() not in {".txt", ".md", ".pdf"}:
                continue
            content_text = self._extract_text(file_path.name, file_path.read_bytes())
            if not content_text.strip():
                continue
            content_hash = hashlib.sha256(content_text.encode("utf-8")).hexdigest()
            metadata = self.metadata_service.build_metadata(file_path.name, content_text)
            existing = self.repository.get_active_by_file_name(file_path.name)
            if existing and existing.content_hash == content_hash:
                self._apply_metadata(existing, metadata)
                if self._document_vectors_ready(existing):
                    self.repository.save(existing)
                    continue
                self.repository.save(existing)
                self._sync_document_vectors(existing, content_text)
                affected += 1
                continue

            existing_chunk_count = existing.chunk_count if existing is not None else 0
            if existing and existing.status != "deleted":
                if existing_chunk_count > 0:
                    self.vector_service.delete_document(existing.id, existing_chunk_count)
                existing.status = "deleted"
                existing.chunk_count = 0
                existing.error_summary = None
                self.repository.save(existing)
            self._create_seed_document(file_path, content_text, uploader_id, metadata)
            affected += 1
        return affected

    def _delete_removed_seed_documents(self, seed_file_names: set[str]) -> int:
        """同步删除已经从种子目录移除的历史知识文档。

        参数:
            seed_file_names: 当前种子目录中仍然存在的文件名集合。

        返回:
            本次被标记删除并清理向量的历史种子文档数量。
        """
        affected = 0
        for document in self.repository.list_active():
            if document.file_name in seed_file_names or not self._is_seed_document(document):
                continue
            self.vector_service.delete_document(document.id, document.chunk_count)
            document.status = "deleted"
            document.chunk_count = 0
            document.error_summary = "种子知识库文件已移除，启动同步时自动下线。"
            self.repository.save(document)
            affected += 1
        return affected

    def _create_seed_document(
        self,
        file_path: Path,
        content_text: str,
        created_by: int,
        metadata=None,
    ) -> KnowledgeDocument:
        """创建并向量化单个种子文档。

        参数:
            file_path: 种子文档路径。
            content_text: 已提取的文档文本。
            created_by: 创建人 ID。
            metadata: 已推断出的展示与路由元数据，缺失时现场推断。

        返回:
            已保存的知识文档实体。
        """
        content_hash = hashlib.sha256(content_text.encode("utf-8")).hexdigest()
        document_metadata = metadata or self.metadata_service.build_metadata(file_path.name, content_text)
        document = KnowledgeDocument(
            file_name=file_path.name,
            file_type=self._extract_file_type(file_path.name),
            storage_path=str(file_path),
            status="processing",
            chunk_count=0,
            content_hash=content_hash,
            error_summary=None,
            created_by=created_by,
            display_name=document_metadata.display_name,
            route_id=document_metadata.route_id,
            route_label=document_metadata.route_label,
        )
        document = self.repository.create(document)
        return self._sync_document_vectors(document, content_text)

    def _apply_metadata(self, document: KnowledgeDocument, metadata) -> None:
        """把推断出的知识库元数据同步到文档实体。

        参数:
            document: 待更新的知识文档实体。
            metadata: 展示名和路由归属元数据。

        返回:
            无返回值，调用方负责持久化实体。
        """
        document.display_name = metadata.display_name
        document.route_id = metadata.route_id
        document.route_label = metadata.route_label

    def rebuild_missing_vectors(self) -> int:
        """重建当前所有可见知识文档的缺失向量索引。

        返回:
            本次实际重建的文档数量。
        """
        affected = 0
        for document in self.repository.list_active():
            if not document.storage_path:
                continue
            storage_path = Path(document.storage_path)
            if not storage_path.exists():
                continue
            content_text = self._load_document_text(storage_path)
            if not content_text.strip():
                continue
            if self._document_vectors_ready(document):
                continue
            self._sync_document_vectors(document, content_text)
            affected += 1
        return affected

    def _extract_text(self, file_name: str, raw_bytes: bytes) -> str:
        """从不同格式的文件中提取文本内容。

        参数:
            file_name: 文件名。
            raw_bytes: 文件原始字节。

        返回:
            已清洗的纯文本内容。
        """
        return self.document_parser.extract_text(file_name, raw_bytes)

    def _split_text(self, text: str, chunk_size: int = 800, overlap: int = 120) -> list[str]:
        """将长文本切分为适合检索的语义片段。

        参数:
            text: 待切分的文档文本。
            chunk_size: 单个片段的目标最大字符数。
            overlap: 兼容旧调用签名的重叠字符数，当前转换为完整语义单元重叠。

        返回:
            按段落、标题、列表项和完整句子切分后的片段列表。
        """
        overlap_units = 1 if overlap > 0 else 0
        return self.text_splitter.split(text, chunk_size=chunk_size, overlap_units=overlap_units)

    def _sanitize_file_name(self, file_name: str) -> str:
        """清理上传文件名，避免携带路径信息。"""
        return Path(file_name).name

    def _extract_file_type(self, file_name: str) -> str:
        """提取文件类型标识。"""
        suffix = Path(file_name).suffix.lower().lstrip(".")
        return suffix or "txt"

    def _is_local_upload(self, storage_path: Path) -> bool:
        """判断文件是否属于本地上传目录。"""
        try:
            storage_path.resolve().relative_to(self.upload_root.resolve())
            return True
        except ValueError:
            return False

    def _is_seed_document(self, document: KnowledgeDocument) -> bool:
        """判断知识文档是否来自种子知识库目录。

        参数:
            document: 待判断的知识文档实体。

        返回:
            文档存储路径位于 `backend/seed_docs` 时返回 True。
        """
        if not document.storage_path:
            return False
        try:
            Path(document.storage_path).resolve().relative_to(self.seed_docs_root.resolve())
            return True
        except ValueError:
            return False
