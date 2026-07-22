# API 文档

## 1. 文档说明

本文档仅覆盖第一版核心链路接口，范围包括：

- 用户注册 / 登录
- 会话创建与查询
- 知识库文档上传与管理
- 问答流式输出
- 用户反馈提交
- 独立管理后台查询

后端统一负责鉴权、RAG 编排、向量检索、LLM 调用和数据持久化，前端不直接调用模型或向量库。
用户端和管理后台是两个独立前端应用：用户端默认运行在 `http://127.0.0.1:5173/`，管理后台默认运行在 `http://127.0.0.1:5174/`。管理后台不得作为 `/admin.html` 挂在用户端站点中。

---

## 2. 通用约定

### 2.1 Base URL

```text
/api/v1
```

### 2.2 响应约定

第一版接口以 FastAPI 直接序列化的 JSON 为准，错误时返回标准 HTTP 状态码和 `detail` 字段。前端按实际字段解析，不再依赖统一 `code/message/data` 包装。

### 2.3 鉴权方式

除登录与注册外，其余接口都需要携带登录态。第一版推荐使用 Bearer Token：

```http
Authorization: Bearer <token>
```

### 2.4 主要枚举

#### 会话消息角色

- `user`
- `assistant`
- `system`

#### 文档状态

- `processing`
- `ready`
- `failed`
- `deleted`

#### 反馈类型

- `like`
- `dislike`

#### 检索状态

- `hit`
- `empty`
- `low_confidence`
- `error`

#### 用户意图

- `售前咨询`
- `订单管理`
- `物流配送`
- `闲聊`
- `其他咨询`

---

## 3. 认证接口

### 3.1 用户注册

`POST /auth/register`

#### 请求体

```json
{
  "email": "user@example.com",
  "phone": "",
  "password": "12345678",
  "nickname": "测试用户"
}
```

#### 响应体

```json
{
  "token": "jwt-token",
  "expires_in": 1440
}
```

### 3.2 用户登录

`POST /auth/login`

#### 请求体

```json
{
  "email": "user@example.com",
  "phone": "",
  "password": "12345678"
}
```

#### 响应体

```json
{
  "token": "jwt-token",
  "expires_in": 1440
}
```

### 3.3 当前用户信息

`GET /auth/me`

#### 响应体

```json
{
  "id": 1,
  "email": "user@example.com",
  "phone": null,
  "nickname": "测试用户",
  "role": "user",
  "status": "active"
}
```

### 3.4 找回密码

`POST /auth/forgot-password`

#### 请求体

```json
{
  "email": "user@example.com",
  "phone": null
}
```

#### 响应体

```json
{
  "message": "本地开发环境已生成重置令牌，生产环境应通过短信或邮件发送。",
  "reset_token": "local-dev-reset-token",
  "expires_in": 30
}
```

说明：生产环境不应直接返回 `reset_token`，应接入短信或邮件服务发送。

### 3.5 重置密码

`POST /auth/reset-password`

#### 请求体

```json
{
  "reset_token": "local-dev-reset-token",
  "new_password": "new-password"
}
```

#### 响应体

```json
{
  "message": "密码已重置，请使用新密码登录"
}
```

### 3.6 修改当前登录用户密码

`POST /auth/change-password`

#### 请求体

```json
{
  "current_password": "old-password",
  "new_password": "new-password"
}
```

#### 响应体

```json
{
  "message": "密码已修改，请重新登录"
}
```

---

## 4. 会话接口

### 4.1 创建会话

`POST /sessions`

#### 请求体

```json
{
  "title": "物流异常咨询"
}
```

#### 响应体

```json
{
  "session_id": 1001,
  "title": "物流异常咨询"
}
```

### 4.2 会话列表

`GET /sessions?page=1&page_size=20`

#### 响应体

```json
{
  "items": [
    {
      "id": 1001,
      "title": "物流异常咨询",
      "message_count": 4,
      "last_user_message": "物流显示已签收但我没收到，可以直接补发吗？",
      "last_assistant_message": "不能直接补发，需要先核对签收凭证...",
      "last_message_at": "2026-07-18T10:03:00Z"
    }
  ],
  "page": 1,
  "page_size": 20
}
```

### 4.3 会话详情

`GET /sessions/{session_id}`

#### 响应体

```json
{
  "id": 1001,
  "title": "物流异常咨询",
  "last_message_at": "2026-07-18T10:03:00Z",
  "messages": [
    {
      "id": 2001,
      "role": "user",
      "content": "已发货订单还能取消吗？",
      "intent": "订单管理",
      "intent_confidence": 0.86,
      "intent_detail": "{\"primary_intent\":\"订单管理\",\"leaf_routes\":[\"order_cancel\"],\"strategy\":\"llm_hybrid\"}",
      "retrieval_status": null,
      "created_at": "2026-07-18T10:01:00Z",
      "references": [],
      "suggestions": [],
      "feedback_rating": null
    },
    {
      "id": 2002,
      "role": "assistant",
      "content": "您好...",
      "intent": null,
      "retrieval_status": "hit",
      "created_at": "2026-07-18T10:01:10Z",
      "references": [
        {
          "document_id": 3001,
          "document_name": "order_cancel_policy.pdf",
          "chunk_id": "3001:2",
          "chunk_index": 2,
          "snippet": "已发货订单通常不能直接取消，只能尝试物流拦截或拒收...",
          "score": 0.92
        }
      ],
      "suggestions": [
        "如果已发货订单不能直接取消，还可以怎么处理？",
        "这些材料里，订单编号应该如何准备或截图？"
      ],
      "feedback_rating": "like"
    }
  ]
}
```

---

## 5. 知识库接口

### 5.1 预览文档中文名和路由

`POST /knowledge/metadata-preview`

#### 请求体

使用 `multipart/form-data`，字段：

- `file`：`.txt` / `.md` / `.pdf`
- `route_id`：可选，传入具体叶子知识库 ID 时按手动路由生成中文名；为空或 `auto` 时由后端根据文件名和正文关键词自动识别。

说明：该接口只解析文件并生成表单预览，不写入 MySQL、Chroma 或本地上传目录。

#### 响应体

```json
{
  "display_name": "物流异常故障排查",
  "route_id": "logistics_exception",
  "route_label": "物流配送 / 物流异常（故障排查）",
  "assignment_strategy": "content"
}
```

### 5.2 上传文档

`POST /knowledge/upload`

#### 请求体

使用 `multipart/form-data`，字段：

- `file`：`.txt` / `.md` / `.pdf`
- `route_id`：可选，传入具体叶子知识库 ID 时手动归类；为空或 `auto` 时由后端自动识别。
- `display_name`：可选，中文展示名；为空时由后端自动生成。

说明：PDF 使用 PyMuPDF 提取可选中文本，并会清理重复页眉、页脚和页码；纯扫描图片 PDF 当前不支持 OCR，会返回解析失败。
上传接口采用“先落库、后向量化”的异步入库方式：接口返回时文档通常为 `processing`，后台任务完成后列表状态变为 `ready` 或 `failed`。新增文件会按新的 `document_id` 写入 Chroma，不会覆盖已有文档向量；同名不同内容按版本替换处理，新版本 `ready` 后才下线旧版本。

#### 响应体

```json
{
  "id": 3001,
  "file_name": "订单取消政策.pdf",
  "display_name": "订单取消政策说明",
  "route_id": "order_cancel",
  "route_label": "订单管理 / 订单取消（政策说明）",
  "file_type": "pdf",
  "status": "processing",
  "chunk_count": 0,
  "created_at": "2026-07-18T09:30:00Z",
  "error_summary": null
}
```

### 5.3 文档列表

`GET /knowledge`

#### 响应体

```json
{
  "items": [
    {
      "id": 3001,
      "file_name": "订单取消政策.pdf",
      "display_name": "订单取消政策说明",
      "route_id": "order_cancel",
      "route_label": "订单管理 / 订单取消（政策说明）",
      "file_type": "pdf",
      "status": "ready",
      "chunk_count": 8,
      "created_at": "2026-07-18T09:30:00Z",
      "error_summary": null
    }
  ],
  "route_options": [
    {
      "route_id": "order_cancel",
      "route_label": "订单管理 / 订单取消（政策说明）",
      "domain": "订单管理"
    }
  ]
}
```

### 5.4 删除文档

`DELETE /knowledge/{document_id}`

#### 响应体

```json
{
  "document_id": 3001,
  "status": "deleted"
}
```

---

## 6. 问答流式接口

### 6.1 发送问题并建立 SSE 流

`POST /chat/stream`

#### 请求体

```json
{
  "session_id": 1001,
  "question": "物流显示已签收但没收到，可以直接补发吗？"
}
```

#### 处理流程

1. 登录态校验。
2. 问题长度校验，默认不超过 500 字。
3. 每日次数校验。
4. 后端执行意图识别，并把意图写入用户消息。
5. 获取最近会话上下文。
6. 根据意图、关键词和文档名执行多知识库路由。
7. 在路由知识库内优先召回候选片段，证据不足时全局补充召回。
8. 阈值过滤、路由覆盖优先、关键规则优先排序、置信度分层和去重裁剪。
9. 构造强规则、支持事实和低置信候选摘要证据包。
10. 拼接 Prompt 与生成前校验清单。
11. 调用 LLM 流式输出。
12. 推送 SSE 事件。
13. 保存消息、扩展引用来源、耗时与检索状态；引用来源来自同一候选池内通过校验的相关片段，不再受 Prompt 上下文窗口数量限制。
14. 基于用户问题、实际回答和引用来源动态生成追问建议，并通过 SSE 返回。

### 6.2 SSE 事件格式

#### `answer.delta`

```text
event: answer.delta
data: {"session_id":1001,"message_id":2002,"delta":"您好，"}
```

#### `question.intent`

```text
event: question.intent
data: {"session_id":1001,"message_id":2001,"intent":"订单管理","intent_detail":{"primary_intent":"订单管理","leaf_routes":["order_cancel"],"confidence":0.86,"strategy":"llm_hybrid"}}
```

说明：`intent` 保持为前端展示使用的一级意图；`intent_detail` 是结构化意图识别结果，包含 LLM/规则识别出的叶子知识库路由、置信度、命中关键词、风险标记和识别策略。旧前端只读取 `intent` 也可以继续兼容。

#### `answer.references`

```text
event: answer.references
data: {"message_id":2002,"references":[{"document_id":3001,"document_name":"order_cancel_policy.pdf","chunk_id":"3001:2","chunk_index":2,"snippet":"已发货订单通常不能直接取消，只能尝试物流拦截或拒收...","score":0.92}]}
```

说明：`score` 会在前端显示为“匹配度”。该分数是综合匹配度，由原始相似度、知识库路由命中和规则命中加权得到；当前默认只返回匹配度不低于 `RAG_REFERENCE_SCORE_THRESHOLD=0.4` 的引用来源。`chunk_id` 和 `chunk_index` 保留在接口中用于审计和原文定位，普通用户端界面不直接展示片段序号。

#### `answer.suggestions`

说明：追问建议不是固定预设模板，而是在回答完成后基于本轮问题、完整答案和引用文档动态生成。

```text
event: answer.suggestions
data: {"message_id":2002,"suggestions":["如果不能直接补发，物流显示已签收但没收到还可以怎么处理？","这些材料里，订单编号和运单号应该如何准备或截图？","《logistics_exception_troubleshooting.pdf》里还有哪些和“物流显示已签收但没收到”相关的限制？"]}
```

#### `answer.done`

```text
event: answer.done
data: {"message_id":2002,"status":"success"}
```

#### `answer.error`

```text
event: answer.error
data: {"session_id":1001,"message_id":2002,"message":"问答服务暂时不可用，请稍后重试。"}
```

---

## 7. 反馈接口

### 7.1 切换反馈

`POST /feedback`

说明：同一用户对同一条 AI 回复只保留一个当前反馈状态。重复点击同一类型会取消反馈；从赞切到踩或从踩切到赞会覆盖原状态，后台统计只计算当前有效反馈。

#### 请求体

```json
{
  "message_id": 2002,
  "rating": "dislike",
  "comment": "回答没有提到包装要求"
}
```

#### 响应体

```json
{
  "feedback_id": 4001,
  "message_id": 2002,
  "rating": "dislike",
  "status": "updated"
}
```

取消反馈时：

```json
{
  "feedback_id": 4001,
  "message_id": 2002,
  "rating": null,
  "status": "deleted"
}
```

---

## 8. 管理后台接口

管理后台接口用于独立后台站点、本地演示和内部审计，当前通过 `users.role = admin` 控制访问权限。正式生产环境建议继续补充角色权限表、操作审计日志和更细粒度的菜单权限。

### 8.1 管理后台概览

`GET /admin/dashboard`

#### 响应体

```json
{
  "metrics": {
    "user_count": 1,
    "session_count": 20,
    "message_count": 80,
    "feedback_count": 6
  },
  "feedback_summary": {
    "total_count": 6,
    "like_count": 4,
    "dislike_count": 2,
    "dislike_rate": 0.3333
  },
  "usage_trend": [
    {
      "usage_date": "2026-07-21",
      "question_count": 12
    }
  ],
  "recent_sessions": [],
  "recent_feedbacks": []
}
```

### 8.2 全量会话记录

`GET /admin/sessions?page=1&page_size=50`

#### 响应体

```json
{
  "items": [
    {
      "id": 1001,
      "title": "物流异常咨询",
      "user_id": 1,
      "user_nickname": "演示用户",
      "user_identifier": "demo@example.com",
      "message_count": 4,
      "last_user_message": "物流显示已签收但我没收到，可以直接补发吗？",
      "last_assistant_message": "不能直接补发...",
      "created_at": "2026-07-21T10:00:00",
      "last_message_at": "2026-07-21T10:02:00"
    }
  ],
  "page": 1,
  "page_size": 50,
  "total": 20
}
```

### 8.3 管理后台会话详情

`GET /admin/sessions/{session_id}`

#### 响应体

```json
{
  "id": 1001,
  "title": "物流异常咨询",
  "user_id": 1,
  "user_nickname": "演示用户",
  "user_identifier": "demo@example.com",
  "created_at": "2026-07-21T10:00:00",
  "last_message_at": "2026-07-21T10:02:00",
  "messages": [
    {
      "id": 2001,
      "role": "user",
      "content": "物流显示已签收但我没收到，可以直接补发吗？",
      "intent": "物流配送",
      "intent_confidence": 0.9,
      "intent_detail": "{\"primary_intent\":\"物流配送\",\"leaf_routes\":[\"logistics_exception\"],\"strategy\":\"llm_hybrid\"}",
      "retrieval_status": null,
      "latency_ms": null,
      "created_at": "2026-07-21T10:01:00"
    }
  ]
}
```

---

## 9. 错误码建议

- `UNAUTHORIZED`：未登录或登录态失效
- `FORBIDDEN`：没有访问权限
- `INVALID_PARAMS`：参数校验失败
- `FILE_TYPE_NOT_SUPPORTED`：文件类型不支持
- `UPLOAD_FAILED`：上传或解析失败
- `VECTOR_STORE_ERROR`：向量库异常
- `LLM_TIMEOUT`：模型调用超时
- `LLM_RATE_LIMITED`：模型限流
- `RAG_EMPTY_RESULT`：未检索到可信知识片段
- `DAILY_LIMIT_EXCEEDED`：当日提问次数超限

---

## 10. 备注

追问建议、意图识别、多知识库路由和管理后台已经接入系统；当前路由结果主要写入 Prompt 的【路由决策】和服务日志，不额外暴露前端事件。后续如果扩展可配置知识库，应在不破坏以上核心约定的前提下新增接口与事件类型。
