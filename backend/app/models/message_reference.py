from sqlalchemy import BigInteger, DateTime, DECIMAL, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class MessageReference(Base):
    """消息引用实体模型。"""

    __tablename__ = "message_references"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    message_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("messages.id"), nullable=False)
    document_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("knowledge_documents.id"), nullable=False)
    chunk_id: Mapped[str] = mapped_column(String(128), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    snippet: Mapped[str] = mapped_column(String(500), nullable=False)
    score: Mapped[float] = mapped_column(DECIMAL(8, 6), nullable=False)
    created_at: Mapped[DateTime] = mapped_column(DateTime, server_default=func.now(), nullable=False)
