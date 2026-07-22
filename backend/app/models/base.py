from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class TimestampMixin:
    """为模型提供通用时间字段的混入基类。"""

    created_at: Mapped[str]
    updated_at: Mapped[str]


__all__ = ["Base", "Mapped", "mapped_column", "TimestampMixin"]
