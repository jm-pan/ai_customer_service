from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.daily_usage_limit import DailyUsageLimit


class DailyUsageLimitRepository:
    """每日提问次数统计数据访问层。"""

    def __init__(self, db: Session) -> None:
        """初始化每日提问次数仓储。

        参数:
            db: 当前请求生命周期内的数据库会话。
        """
        self.db = db

    def get_by_user_and_date(self, user_id: int, usage_date: date) -> DailyUsageLimit | None:
        """按用户与日期查询计数记录。"""
        statement = select(DailyUsageLimit).where(DailyUsageLimit.user_id == user_id, DailyUsageLimit.usage_date == usage_date)
        return self.db.scalar(statement)

    def create(self, record: DailyUsageLimit) -> DailyUsageLimit:
        """创建计数记录。"""
        self.db.add(record)
        self.db.commit()
        self.db.refresh(record)
        return record

    def save(self, record: DailyUsageLimit) -> DailyUsageLimit:
        """保存计数记录。"""
        self.db.commit()
        self.db.refresh(record)
        return record
