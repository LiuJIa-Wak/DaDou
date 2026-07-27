# DaDou 智能体平台 — 后端 API 文档

> Base URL: `http://localhost:8000`
> 鉴权方式: 除注册/登录外，所有接口需在 Header 中携带 `Authorization: Bearer <token>`

---

## 目录

1. [鉴权模块 `/api/auth`](#1-鉴权模块-apiauth)
2. [对话模块 `/api/chat`](#2-对话模块-apichat)
3. [长期记忆 `/api/memory`](#3-长期记忆-apimemory)
4. [RAG 知识库 `/api/rag`](#4-rag-知识库-apirag)
5. [自定义智能体 `/api/agents`](#5-自定义智能体-apiagents)
6. [工具列表 `/api/tools`](#6-工具列表-apitools)
7. [SSE 事件格式](#7-sse-事件格式)

---

## 1. 鉴权模块 `/api/auth`

用户注册、登录、LLM 配置管理。

### `POST /api/auth/register` — 用户注册

> 无需 Token

**Request Body:**
```json
{
  "username": "zhangsan",
  "password": "123456"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| username | string | 是 | 用户名，2-64 字符，不可重复 |
| password | string | 是 | 密码，6-128 字符 |

**Response `201`:**
```json
{
  "id": "abc123def456",
  "username": "zhangsan",
  "has_custom_llm": false,
  "created_at": "2026-07-27T10:00:00"
}
```

**错误:** `409` — 用户名已存在

---

### `POST /api/auth/login` — 用户登录

> 无需 Token，登录成功返回 JWT

**Request Body:**
```json
{
  "username": "zhangsan",
  "password": "123456"
}
```

**Response `200`:**
```json
{
  "access_token": "eyJhbGciOi...",
  "token_type": "bearer",
  "user": {
    "id": "abc123def456",
    "username": "zhangsan",
    "has_custom_llm": false,
    "created_at": "2026-07-27T10:00:00"
  }
}
```

> 后续所有需要鉴权的接口，Header 中带上 `Authorization: Bearer <access_token>`

**错误:** `401` — 用户名或密码错误

---

### `GET /api/auth/me` — 获取当前用户信息

**Response `200`:**
```json
{
  "id": "abc123def456",
  "username": "zhangsan",
  "has_custom_llm": true,
  "created_at": "2026-07-27T10:00:00"
}
```

---

### `PUT /api/auth/me/llm` — 配置自定义 LLM

> 设置用户自己的 DashScope API Key 和 Base URL，不设置则使用服务端全局配置

**Request Body:**
```json
{
  "api_key": "sk-xxxxxxxx",
  "api_base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| api_key | string | 否 | DashScope API Key（加密存储） |
| api_base_url | string | 否 | 自定义 API 地址 |

**Response `200`:** 同 `GET /api/auth/me`

---

## 2. 对话模块 `/api/chat`

核心对话接口，支持 SSE 流式输出、文档限定 RAG、长期记忆注入。

### `POST /api/chat/stream` — SSE 流式对话 ⭐

> 最核心接口。接收用户消息，流式返回 AI 回复。内部自动完成：对话历史加载、文档上下文注入、长期记忆检索。

**Request Body:**
```json
{
  "message": "汪淼是谁？",
  "agent_id": "agent_xxx",
  "conversation_id": "conv_yyy",
  "history": [],
  "document_ids": ["doc_aaa", "doc_bbb"],
  "previous_conversation_id": "conv_zzz"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| message | string | **是** | 用户当前消息，至少 1 字符 |
| agent_id | string | 否 | 智能体 ID。不传使用默认配置（`"你是一个有用的AI助手"`） |
| conversation_id | string | 否 | 对话 ID。**不传则自动创建新对话**；传入则继续已有对话 |
| history | list | 否 | 历史消息列表，格式 `[{"role":"user/assistant/tool","content":"..."}]`。**传空数组时，后端自动从 DB 加载该对话的全部历史** |
| document_ids | list | 否 | 知识库文档 ID 列表。传入后，用当前消息在这些文档内做向量检索（top-5），结果注入 system prompt |
| previous_conversation_id | string | 否 | 上一个对话的 ID。**创建新对话时传入，后端自动为上一个对话生成长期记忆**（摘要 + 向量化） |

**后端自动处理流程:**

```
收到请求
  ├─ 1. 解析 agent 配置 → 获取 system_prompt
  ├─ 2. document_ids 非空？→ 文档限定 RAG 检索 → 注入 system_prompt
  ├─ 3. 长期记忆检索（始终执行）→ ChromaDB 语义搜索 top-3 → 注入 system_prompt
  ├─ 4. 对话管理
  │     ├─ conversation_id 为空？
  │     │   ├─ previous_conversation_id 非空？→ 自动生成长期记忆
  │     │   └─ 创建新对话
  │     └─ conversation_id 非空？
  │         ├─ 校验归属
  │         └─ history 为空？→ 自动从 DB 加载历史消息
  ├─ 5. 保存用户消息到 DB
  └─ 6. Agent Loop 流式输出 → 保存 assistant 回复到 DB
```

**Response:** `text/event-stream`（SSE 流），格式见 [SSE 事件格式](#7-sse-事件格式)

**错误:**
- `404` — 智能体不存在 / 对话不存在
- `401` — Token 无效或过期

---

### `POST /api/chat/conversations` — 创建空对话

> 仅创建对话记录，不发消息。前端可在用户点击"新建对话"时调用。

**Request Body:**
```json
{
  "agent_id": "agent_xxx",
  "title": "三体讨论"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| agent_id | string | 否 | 关联的智能体 ID |
| title | string | 否 | 对话标题，默认 `"新对话"` |

**Response `201`:**
```json
{
  "id": "conv_xxx",
  "agent_id": "agent_xxx",
  "title": "三体讨论",
  "created_at": "2026-07-27T10:00:00"
}
```

---

### `GET /api/chat/conversations` — 获取对话列表

> 按创建时间倒序返回当前用户的所有对话。

**Response `200`:**
```json
[
  {
    "id": "conv_xxx",
    "agent_id": "agent_xxx",
    "title": "三体讨论",
    "created_at": "2026-07-27T10:00:00"
  }
]
```

---

### `GET /api/chat/conversations/{conv_id}/messages` — 获取对话历史

> 返回某个对话的全部消息（按时间正序）。

**Response `200`:**
```json
[
  {
    "id": "msg_001",
    "conversation_id": "conv_xxx",
    "role": "user",
    "content": "汪淼是谁？",
    "tool_name": null,
    "created_at": "2026-07-27T10:00:00"
  },
  {
    "id": "msg_002",
    "conversation_id": "conv_xxx",
    "role": "assistant",
    "content": "汪淼是《三体》中的主角...",
    "tool_name": null,
    "created_at": "2026-07-27T10:00:05"
  }
]
```

| 字段 | 说明 |
|------|------|
| role | `user` / `assistant` / `tool` |
| tool_name | 仅 tool 消息有值，记录调用的工具名 |

---

### `DELETE /api/chat/conversations/{conv_id}` — 删除对话

> 级联删除对话下的所有消息和关联的长期记忆。

**Response:** `204 No Content`（无响应体）

**错误:** `404` — 对话不存在

---

## 3. 长期记忆 `/api/memory`

跨对话记忆管理。记忆由 AI 自动生成（对话摘要），向量化存储后在后续对话中语义检索。

### `GET /api/memory` — 获取记忆列表

> 按时间倒序返回当前用户的所有长期记忆。

**Response `200`:**
```json
[
  {
    "id": "mem_xxx",
    "title": "三体主角讨论",
    "summary": "用户询问了汪淼的人物背景，AI介绍了汪淼作为纳米材料科学家被卷入ETO调查的过程。用户还讨论了叶文洁的动机...",
    "conversation_id": "conv_yyy",
    "conversation_title": "三体讨论",
    "agent_name": "小说助手",
    "created_at": "2026-07-27T10:30:00"
  }
]
```

| 字段 | 说明 |
|------|------|
| title | AI 自动生成的记忆标题（≤10 字） |
| summary | 对话摘要（≤200 字） |
| conversation_title | 来源对话的标题 |
| agent_name | 使用的智能体名称 |

---

### `POST /api/memory/generate` — 手动生成记忆

> 为指定对话生成摘要并向量化。通常不需要手动调用——前端在 `POST /api/chat/stream` 中传 `previous_conversation_id` 可自动触发。

**Request Body:**
```json
{
  "conversation_id": "conv_yyy"
}
```

**Response `201`:**
```json
{
  "id": "mem_xxx",
  "title": "三体主角讨论",
  "summary": "用户询问了汪淼的人物背景..."
}
```

**错误:**
- `404` — 对话不存在
- `400` — 生成失败（消息不足 4 条 / 已存在记忆）

---

### `DELETE /api/memory/{memory_id}` — 删除单条记忆

> 同时删除 DB 记录和 ChromaDB 向量。

**Response:** `204 No Content`

**错误:** `404` — 记忆不存在

---

### `DELETE /api/memory/clear` — 清空全部记忆

> 清空当前用户的全部长期记忆（DB + 向量库）。

**Response:** `204 No Content`

---

## 4. RAG 知识库 `/api/rag`

文档上传、管理、全库向量检索。

### `POST /api/rag/upload` — 上传文档

> 上传文件并自动向量化入库。支持的格式：txt / md / pdf。

**Request:** `multipart/form-data`

| 参数 | 类型 | 必填 | 说明 |
|------|------|------|------|
| file | File | 是 | 文档文件，大小限制由服务端配置（默认 50MB） |

**Response `201`:**
```json
{
  "id": "doc_aaa",
  "filename": "三体简介.txt",
  "file_type": "txt",
  "file_size": 12345,
  "chunk_count": 8,
  "created_at": "2026-07-27T10:00:00"
}
```

| 字段 | 说明 |
|------|------|
| chunk_count | 文本切片数量（每个切片约 500 字） |

**错误:**
- `400` — 文件格式不支持 / 文件过大 / 文件名为空
- `500` — 向量化失败

---

### `GET /api/rag/documents` — 获取文档列表

**Response `200`:**
```json
[
  {
    "id": "doc_aaa",
    "filename": "三体简介.txt",
    "file_type": "txt",
    "file_size": 12345,
    "chunk_count": 8,
    "created_at": "2026-07-27T10:00:00"
  }
]
```

---

### `POST /api/rag/search` — 全库向量检索

> 在用户的所有文档中语义搜索相关片段。**与 `/api/chat/stream` 中的文档限定 RAG 不同**——此处搜索范围是整个知识库。

**Request Body:**
```json
{
  "query": "汪淼是谁",
  "top_k": 5
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| query | string | 是 | 查询文本 |
| top_k | int | 否 | 返回结果数，默认 5，范围 1-20 |

**Response `200`:**
```json
{
  "query": "汪淼是谁",
  "results": [
    {
      "chunk_id": "doc_aaa_0",
      "doc_id": "doc_aaa",
      "content": "汪淼是刘慈欣科幻小说《三体》的主角之一...",
      "source": "三体简介.txt",
      "score": 0.9123
    }
  ]
}
```

| 字段 | 说明 |
|------|------|
| score | 余弦相似度，0-1，越高越相关 |

---

### `DELETE /api/rag/documents/{doc_id}` — 删除文档

> 同时删除磁盘文件、ChromaDB 向量、DB 记录。

**Response:** `204 No Content`

**错误:** `404` — 文档不存在

---

### `DELETE /api/rag/clear` — 清空知识库

> 清空当前用户的所有文档、文件和向量数据。**不可恢复，谨慎操作。**

**Response:** `204 No Content`

---

## 5. 自定义智能体 `/api/agents`

智能体（Agent）是一组预设的 system prompt + 工具集 + 模型参数。创建后在对话时通过 `agent_id` 引用。

### `POST /api/agents` — 创建智能体

**Request Body:**
```json
{
  "name": "小说助手",
  "system_prompt": "你是一个专业的小说分析助手，擅长分析人物、情节和主题。",
  "tools_json": "[\"document_reader\", \"web_search\"]",
  "model": "qwen-plus",
  "temperature": "0.7"
}
```

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| name | string | 是 | 智能体名称，1-128 字符 |
| system_prompt | string | 是 | 系统提示词 |
| tools_json | string | 否 | 启用的工具列表 JSON 数组，默认 `"[]"` |
| model | string | 否 | 模型名，默认 `"qwen-plus"` |
| temperature | string | 否 | 温度参数，默认 `"0.7"` |

**Response `201`:**
```json
{
  "id": "agent_xxx",
  "name": "小说助手",
  "system_prompt": "你是一个专业的小说分析助手...",
  "tools_json": "[\"document_reader\", \"web_search\"]",
  "model": "qwen-plus",
  "temperature": "0.7",
  "created_at": "2026-07-27T10:00:00"
}
```

---

### `GET /api/agents` — 获取智能体列表

**Response `200`:** 数组格式，同创建响应

---

### `GET /api/agents/{agent_id}` — 获取智能体详情

**Response `200`:** 同创建响应

**错误:** `404` — 智能体不存在

---

### `PUT /api/agents/{agent_id}` — 更新智能体

> 所有字段可选，传哪个更新哪个。

**Request Body:**
```json
{
  "name": "新名称",
  "system_prompt": "新的提示词"
}
```

**Response `200`:** 同创建响应

---

### `DELETE /api/agents/{agent_id}` — 删除智能体

**Response:** `204 No Content`

---

## 6. 工具列表 `/api/tools`

### `GET /api/tools` — 获取所有内置工具

> 无需鉴权。返回所有可用工具的 JSON Schema 定义，前端 Agent 编辑页用此接口渲染工具复选框。

**Response `200`:**
```json
{
  "tools": [
    {
      "name": "calculator",
      "description": "执行数学计算",
      "parameters": { ... }
    },
    {
      "name": "document_reader",
      "description": "读取已上传文档内容",
      "parameters": { ... }
    }
  ]
}
```

---

## 7. SSE 事件格式

`POST /api/chat/stream` 返回 `text/event-stream`，包含以下事件类型：

### `token` — 文本片段
```json
{
  "type": "token",
  "content": "汪淼是"
}
```
> 逐字/逐块流式输出，前端累加拼接为完整回复。

### `tool_start` — 工具调用开始
```json
{
  "type": "tool_start",
  "tool_name": "document_reader",
  "arguments": { "doc_id": "abc" }
}
```

### `tool_end` — 工具执行完成
```json
{
  "type": "tool_end",
  "tool_name": "document_reader",
  "result": "文档内容前500字...",
  "result_full": "完整文档内容（可能很长）..."
}
```

### `done` — 回复结束
```json
{
  "type": "done"
}
```

### `error` — 异常
```json
{
  "type": "error",
  "message": "工具调用超过最大轮次限制（5）"
}
```

---

## 快速参考：前端典型交互流程

```
1. 注册/登录
   POST /api/auth/register  →  注册
   POST /api/auth/login     →  获取 Token

2. 上传知识库文档（可选）
   POST /api/rag/upload     →  上传向量化

3. 创建/选择智能体
   POST /api/agents         →  创建自定义智能体
   GET  /api/agents         →  获取列表供选择

4. 开始对话
   POST /api/chat/stream    →  不传 conversation_id → 自动创建新对话
   POST /api/chat/stream    →  传 conversation_id  → 继续对话（自动加载历史）

5. 切换对话（自动记忆）
   POST /api/chat/stream    →  传 previous_conversation_id → 自动为旧对话生成记忆

6. 查看记忆
   GET  /api/memory         →  所有长期记忆列表

7. 限定文档对话
   POST /api/chat/stream    →  传 document_ids → AI 只基于指定文档回答
```
