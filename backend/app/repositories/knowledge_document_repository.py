from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.knowledge_document import KnowledgeDocument


class KnowledgeDocumentRepository:
    """知识文档数据访问层。"""

    def __init__(self, db: Session) -> None:
        """初始化知识文档仓储。

        参数:
            db: 当前请求生命周期内的数据库会话。
        """
        self.db = db

    def create(self, document: KnowledgeDocument) -> KnowledgeDocument:
        """创建知识文档记录并持久化。

        参数:
            document: 待保存的知识文档实体。

        返回:
            已保存的知识文档实体。
        """
        self.db.add(document)
        self.db.commit()
        self.db.refresh(document)
        return document

    def save(self, document: KnowledgeDocument) -> KnowledgeDocument:
        """保存知识文档的当前修改。

        参数:
            document: 已加载的知识文档实体。

        返回:
            刷新后的知识文档实体。
        """
        self.db.commit()
        self.db.refresh(document)
        return document

    def get_by_id(self, document_id: int) -> KnowledgeDocument | None:
        """按 ID 查询知识文档。

        参数:
            document_id: 文档 ID。

        返回:
            找到时返回知识文档，否则返回 None。
        """
        return self.db.get(KnowledgeDocument, document_id)

    def get_active_by_file_name(self, file_name: str) -> KnowledgeDocument | None:
        """按文件名查询当前有效的知识文档。

        参数:
            file_name: 文件名。

        返回:
            文件名匹配且未删除的知识文档；若不存在则返回 None。
        """
        statement = (
            select(KnowledgeDocument)
            .where(KnowledgeDocument.file_name == file_name, KnowledgeDocument.status != "deleted")
            .order_by(KnowledgeDocument.updated_at.desc())
        )
        return self.db.scalars(statement).first()

    def list_active(self) -> list[KnowledgeDocument]:
        """查询当前有效的知识文档列表。

        返回:
            按创建时间倒序排列的知识文档列表。
        """
        statement = select(KnowledgeDocument).where(KnowledgeDocument.status != "deleted").order_by(KnowledgeDocument.created_at.desc())
        return list(self.db.scalars(statement).all())
