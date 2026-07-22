from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """应用配置集合。

    该配置统一从环境变量读取，避免在代码中硬编码密钥、数据库连接串和模型名。
    """

    model_config = SettingsConfigDict(env_file=str(Path(__file__).resolve().parents[3] / ".env"), env_file_encoding="utf-8", extra="ignore")

    app_env: str = Field(default="development", alias="APP_ENV")
    app_name: str = Field(default="AI_CUSTOMER_SERVICE", alias="APP_NAME")
    debug: bool = Field(default=True, alias="DEBUG")
    backend_host: str = Field(default="0.0.0.0", alias="BACKEND_HOST")
    backend_port: int = Field(default=8000, alias="BACKEND_PORT")
    frontend_base_url: str = Field(default="http://localhost:5173", alias="FRONTEND_BASE_URL")
    admin_frontend_base_url: str = Field(default="http://localhost:5174", alias="ADMIN_FRONTEND_BASE_URL")
    mysql_host: str = Field(default="127.0.0.1", alias="MYSQL_HOST")
    mysql_port: int = Field(default=3306, alias="MYSQL_PORT")
    mysql_database: str = Field(default="ai_customer_service", alias="MYSQL_DATABASE")
    mysql_user: str = Field(default="ai_customer_service", alias="MYSQL_USER")
    mysql_password: str = Field(default="please_change_me", alias="MYSQL_PASSWORD")
    mysql_charset: str = Field(default="utf8mb4", alias="MYSQL_CHARSET")
    database_url: str = Field(default="", alias="DATABASE_URL")
    llm_provider: str = Field(default="dashscope", alias="LLM_PROVIDER")
    llm_model: str = Field(default="qwen-plus", alias="LLM_MODEL")
    embedding_model: str = Field(default="qwen3.7-text-embedding", alias="EMBEDDING_MODEL")
    dashscope_api_key: str = Field(default="", alias="DASHSCOPE_API_KEY")
    dashscope_base_url: str = Field(default="https://dashscope.aliyuncs.com/compatible-mode/v1", alias="DASHSCOPE_BASE_URL")
    llm_timeout_seconds: int = Field(default=60, alias="LLM_TIMEOUT_SECONDS")
    llm_max_retries: int = Field(default=2, alias="LLM_MAX_RETRIES")
    intent_llm_enabled: bool = Field(default=True, alias="INTENT_LLM_ENABLED")
    intent_llm_confidence_threshold: float = Field(default=0.55, alias="INTENT_LLM_CONFIDENCE_THRESHOLD")
    chroma_persist_directory: str = Field(default="./data/chroma", alias="CHROMA_PERSIST_DIRECTORY")
    chroma_collection_name: str = Field(default="customer_service_knowledge", alias="CHROMA_COLLECTION_NAME")
    knowledge_upload_directory: str = Field(default="./uploads/knowledge_documents", alias="KNOWLEDGE_UPLOAD_DIRECTORY")
    rag_top_k: int = Field(default=8, alias="RAG_TOP_K")
    rag_score_threshold: float = Field(default=0.35, alias="RAG_SCORE_THRESHOLD")
    rag_max_context_chunks: int = Field(default=5, alias="RAG_MAX_CONTEXT_CHUNKS")
    rag_candidate_multiplier: int = Field(default=6, alias="RAG_CANDIDATE_MULTIPLIER")
    rag_candidate_pool_size: int = Field(default=30, alias="RAG_CANDIDATE_POOL_SIZE")
    rag_reference_limit: int = Field(default=30, alias="RAG_REFERENCE_LIMIT")
    rag_reference_score_threshold: float = Field(default=0.4, alias="RAG_REFERENCE_SCORE_THRESHOLD")
    rag_strong_rule_limit: int = Field(default=3, alias="RAG_STRONG_RULE_LIMIT")
    rag_history_turns: int = Field(default=3, alias="RAG_HISTORY_TURNS")
    question_max_length: int = Field(default=500, alias="QUESTION_MAX_LENGTH")
    user_daily_question_limit: int = Field(default=100, alias="USER_DAILY_QUESTION_LIMIT")
    jwt_secret_key: str = Field(default="replace_with_random_secret", alias="JWT_SECRET_KEY")
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    jwt_expire_minutes: int = Field(default=1440, alias="JWT_EXPIRE_MINUTES")
    password_reset_expire_minutes: int = Field(default=30, alias="PASSWORD_RESET_EXPIRE_MINUTES")

    @model_validator(mode="after")
    def build_database_url(self) -> "Settings":
        """当未显式提供数据库连接串时，按 MySQL 配置自动拼接。"""
        if not self.database_url:
            self.database_url = (
                f"mysql+pymysql://{self.mysql_user}:{self.mysql_password}"
                f"@{self.mysql_host}:{self.mysql_port}/{self.mysql_database}?charset={self.mysql_charset}"
            )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """返回单例配置对象。

    返回:
        已缓存的应用配置实例。
    """
    return Settings()


settings = get_settings()
