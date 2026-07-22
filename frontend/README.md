# 用户端前端启动说明

## 1. 环境准备

用户端基于 React、TypeScript 和 Vite，负责登录注册、聊天工作台、知识库上传、SSE 流式回答、引用展示、追问建议和反馈交互。

```powershell
cd frontend
npm install
```

## 2. 启动开发服务

```powershell
npm run dev -- --host 127.0.0.1 --port 5173
```

默认访问地址：

```text
http://127.0.0.1:5173/login
```

## 3. 环境变量

用户端可通过 Vite 环境变量覆盖默认地址：

- `VITE_API_BASE_URL`：后端 API 地址，默认 `http://127.0.0.1:8000`。
- `VITE_ADMIN_FRONTEND_LOGIN_URL`：管理后台登录页地址，默认 `http://127.0.0.1:5174/login`。

完整启动、后台前端和验收步骤见根目录 `运行指南.md`。
