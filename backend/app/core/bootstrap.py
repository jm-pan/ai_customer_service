from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.database import Base, SessionLocal, engine
from app.core.security import hash_password
from app.models.daily_usage_limit import DailyUsageLimit
from app.models.feedback import Feedback
from app.models.knowledge_document import KnowledgeDocument
from app.models.message import Message
from app.models.message_reference import MessageReference
from app.models.password_reset_token import PasswordResetToken
from app.models.session import Session as ChatSession
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.services.knowledge_service import KnowledgeService


def create_database_schema() -> None:
    """创建本地开发所需的数据库表结构。

    说明:
        该函数只会创建不存在的表，不会删除、覆盖或迁移已有表，适合作为本地联调的兜底启动逻辑。
    """
    _ = (DailyUsageLimit, Feedback, KnowledgeDocument, Message, MessageReference, PasswordResetToken, ChatSession, User)
    Base.metadata.create_all(bind=engine)
    ensure_database_schema_compatibility()


def ensure_database_schema_compatibility() -> None:
    """补齐本地开发库中的非破坏性新增字段。

    说明:
        当前项目未引入 Alembic，启动阶段只执行“新增向后兼容列”的补丁。
        该函数不会删除字段、改类型或覆盖数据，避免影响用户已有测试数据。
    """
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())

    with engine.begin() as connection:
        if "users" in table_names:
            user_columns = {column["name"] for column in inspector.get_columns("users")}
            if "role" not in user_columns:
                connection.execute(text("ALTER TABLE users ADD COLUMN role VARCHAR(20) NOT NULL DEFAULT 'user'"))
            if "created_at" not in user_columns:
                connection.execute(text("ALTER TABLE users ADD COLUMN created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP"))
            if "updated_at" not in user_columns:
                connection.execute(
                    text("ALTER TABLE users ADD COLUMN updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP")
                )

        if "knowledge_documents" in table_names:
            existing_columns = {column["name"] for column in inspector.get_columns("knowledge_documents")}
            required_columns = {
                "display_name": "VARCHAR(120) NULL",
                "route_id": "VARCHAR(80) NULL",
                "route_label": "VARCHAR(120) NULL",
            }
            for column_name, column_definition in required_columns.items():
                if column_name in existing_columns:
                    continue
                connection.execute(text(f"ALTER TABLE knowledge_documents ADD COLUMN {column_name} {column_definition}"))

        if "messages" in table_names:
            existing_columns = {column["name"] for column in inspector.get_columns("messages")}
            required_columns = {
                "intent_confidence": "FLOAT NULL",
                "intent_detail": "TEXT NULL",
            }
            for column_name, column_definition in required_columns.items():
                if column_name in existing_columns:
                    continue
                connection.execute(text(f"ALTER TABLE messages ADD COLUMN {column_name} {column_definition}"))


def ensure_demo_accounts() -> None:
    """确保本地演示账号存在。

    说明:
        用户端默认使用 demo@example.com / 12345678，后台默认使用 admin@example.com / 12345678。
        已存在账号不会重置密码，只会补齐角色，避免覆盖本地测试中用户主动修改过的密码。
    """
    db = SessionLocal()
    try:
        repository = UserRepository(db)
        _ensure_account(
            repository=repository,
            email="demo@example.com",
            password="12345678",
            nickname="演示用户",
            role="user",
        )
        _ensure_account(
            repository=repository,
            email="admin@example.com",
            password="12345678",
            nickname="后台管理员",
            role="admin",
        )
    finally:
        db.close()


def _ensure_account(repository: UserRepository, email: str, password: str, nickname: str, role: str) -> None:
    """确保指定本地账号存在并具备正确角色。

    参数:
        repository: 用户仓储实例。
        email: 演示账号邮箱。
        password: 新建账号时使用的初始密码。
        nickname: 新建账号昵称。
        role: 账号角色，普通用户为 user，后台管理员为 admin。

    返回:
        无返回值，函数内部完成创建或角色修正。
    """
    existing_user = repository.get_by_email_or_phone(email)
    if existing_user:
        if existing_user.role != role:
            existing_user.role = role
            repository.save(existing_user)
        return

    repository.create(
        User(
            email=email,
            phone=None,
            password_hash=hash_password(password),
            nickname=nickname,
            role=role,
            status="active",
        )
    )


def bootstrap_application() -> None:
    """执行本地开发启动引导。

    异常:
        SQLAlchemyError: 数据库不可用或建表失败时抛出，让启动阶段明确暴露配置问题。
    """
    try:
        create_database_schema()
        ensure_demo_accounts()
        db = SessionLocal()
        try:
            service = KnowledgeService(db)
            service.bootstrap_seed_documents(uploader_id=1)
            service.rebuild_missing_vectors()
        finally:
            db.close()
    except SQLAlchemyError:
        raise
