# 后端启动说明

## 1. 环境准备

后端基于 Python 3.11、FastAPI、MySQL 8、Chroma 和 PyMuPDF。首次运行前请在项目根目录复制 `.env.example` 为 `.env`，并只在 `.env` 中填写真实数据库密码、JWT 密钥和通义千问 API Key。

```powershell
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

## 2. 数据库准备

创建数据库：

```sql
CREATE DATABASE ai_customer_service
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_unicode_ci;
```

可执行 `backend/数据库初始化脚本/init.sql` 初始化表结构和演示账号；也可以直接启动后端，由 `bootstrap_application()` 兜底创建缺失表、补齐兼容字段、初始化演示账号并加载 `backend/seed_docs/`。

默认账号：

- 用户端：`demo@example.com / 12345678`
- 管理后台：`admin@example.com / 12345678`

## 3. 启动服务

```powershell
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

健康检查：

```powershell
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/health
```

## 4. 核心环境变量

- `DATABASE_URL`：MySQL 连接串。
- `DASHSCOPE_API_KEY`：通义千问 API Key，真实值只允许写入 `.env`。
- `INTENT_LLM_ENABLED`：是否启用低温 LLM 意图识别，默认启用；不可用时自动规则兜底。
- `INTENT_LLM_CONFIDENCE_THRESHOLD`：LLM 意图识别最低采纳置信度，默认 `0.55`。
- `JWT_SECRET_KEY`：登录令牌签名密钥。
- `CHROMA_PERSIST_DIRECTORY`：本地向量库目录。
- `KNOWLEDGE_UPLOAD_DIRECTORY`：用户上传知识文档目录。
- `RAG_REFERENCE_SCORE_THRESHOLD`：引用来源展示最低综合匹配度，默认 `0.4`。

完整启动和测试方式见根目录 `运行指南.md`。
