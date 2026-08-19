# DaDou（大逗）

> 基于 FastAPI + LangGraph 的智能体平台 — ReAct 推理循环 · 长期记忆 · RAG 向量检索 · SSE 流式对话

[![Python](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.139-green.svg)](https://fastapi.tiangolo.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-ReAct-orange.svg)](https://langchain-ai.github.io/langgraph/)
[![ChromaDB](https://img.shields.io/badge/ChromaDB-vector-purple.svg)](https://www.trychroma.com/)
[![License](https://img.shields.io/badge/license-MIT-brightgreen.svg)](LICENSE)

## ✨ 核心特性

- **ReAct 推理循环** — LangGraph StateGraph 驱动，Agent 自主思考 → 调用工具 → 观察结果，循环直至得出答案
- **长期记忆** — 对话结束后 LLM 自动生成摘要并向量化存储，支持渐进式更新（增量合并），下次对话自动语义检索注入
- **RAG 私有知识库** — 支持 txt/md/pdf 上传，ChromaDB 向量检索 Top-K 片段，Agent 可按需调用 `read_user_document` 工具获取全文
- **9 个内置工具** — 计算器、文档阅读、文本摘要、翻译、关键词提取、大纲生成、情感分析、文本改写 + 用户文档全文读取
- **SSE 流式输出** — `token` / `tool_start` / `tool_end` / `done` / `error` 事件，前端逐字渲染 + 工具调用可视化
- **多用户隔离** — JWT 鉴权，每个用户独立的知识库、记忆和自定义智能体配置

## 🏗️ 架构

```
用户请求 → FastAPI → Context Builder（注入记忆 + RAG片段）
                         ↓
              LangGraph ReAct Agent Loop
              ┌─────────────────────────┐
              │  agent_node（LLM推理）    │
              │  有 tool_calls？          │
              │    ↓ YES           ↓ NO  │
              │  tools_node → 回到agent   END（流式输出结果）
              └─────────────────────────┘
```

### ReAct 循环流程

1. **agent** 节点：LLM 接收 system_prompt + 历史消息，推理下一步（直接回答 或 调用工具）
2. 有 tool_calls → **tools** 节点执行工具，结果以 ToolMessage 追加回消息列表，回到 agent 继续推理
3. 无 tool_calls → 结束，SSE 流式返回最终回答

## 🛠️ 技术栈

| 层 | 技术 |
|---|---|
| Web 框架 | FastAPI + Uvicorn |
| Agent 引擎 | LangGraph（StateGraph）+ LangChain |
| LLM / Embedding | 阿里云 DashScope（QWEN） |
| 关系数据库 | SQLite（可切换 MySQL） |
| 向量数据库 | ChromaDB（按用户隔离） |
| 认证 | JWT（python-jose + bcrypt） |
| API Key 加密 | Fernet（cryptography） |
| 包管理 | uv |

## 🚀 快速开始

### 环境要求

- Python 3.13+
- [uv](https://docs.astral.sh/uv/) 包管理工具

### 1. 克隆项目

```bash
git clone git@gitee.com:liu-jia_Wak/dadou.git
cd dadou/backend
```

### 2. 配置环境变量

编辑 `backend/.env`：

```env
DASHSCOPE_API_KEY=your_dashscope_api_key    # 必填：阿里云 DashScope
JWT_SECRET_KEY=your_random_secret           # 修改为随机字符串
ENCRYPTION_KEY=your_encryption_key          # 修改为随机字符串
DEBUG=true
```

### 3. 安装依赖 & 启动

```bash
uv sync
uv run python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

### 4. 验证

```bash
curl http://localhost:8000/
# {"name":"DaDou","version":"0.1.0","status":"running"}
```

服务运行后访问 http://localhost:8000/docs 查看 Swagger API 文档。

## 📁 项目结构

```
dadou/
├── API文档.md                  # 完整 API 文档
├── pyproject.toml
└── backend/
    ├── main.py                 # FastAPI 入口，路由注册，全局异常处理
    ├── .env                    # 环境变量配置
    ├── Dockerfile              # Docker 部署
    ├── api/                    # 路由层
    │   ├── auth.py             #   用户注册/登录/LLM 配置
    │   ├── chat.py             #   SSE 流式对话 + 记忆自动生成
    │   ├── agent.py            #   智能体 CRUD
    │   ├── memory_api.py       #   记忆查询 API
    │   ├── rag.py              #   知识库文档上传/管理
    │   ├── tools_api.py        #   工具列表查询
    │   ├── dependencies.py     #   JWT 鉴权依赖
    │   └── exceptions.py       #   全局异常处理器
    ├── agent/                  # LangGraph ReAct Agent
    │   ├── graph.py            #   StateGraph 定义（agent ↔ tools 循环）
    │   └── agent_loop.py       #   流式执行器
    ├── core/                   # 核心基础设施
    │   ├── config.py           #   Pydantic Settings 配置
    │   ├── security.py         #   JWT + bcrypt
    │   ├── encryption.py       #   Fernet 加密
    │   ├── llm_client.py       #   QWEN LLM 客户端
    │   └── logger.py           #   日志配置
    ├── db/                     # 数据库
    │   ├── database.py         #   SQLAlchemy 引擎 + 会话
    │   └── models.py           #   6 张表：User/Agent/Document/Conversation/Message/Memory
    ├── repositories/           # 数据仓库层（解耦业务与 ORM）
    ├── services/               # 业务逻辑层
    │   ├── context_builder.py  #   上下文组装器（RAG 片段 + 文档清单 + 记忆注入）
    │   └── memory_service.py   #   长期记忆生成/检索/渐进式更新
    ├── rag/                    # RAG 知识库
    │   ├── chroma_store.py     #   ChromaDB CRUD（文档向量 + 记忆向量，按用户隔离）
    │   ├── document_processor.py # 文件解析 + 切片
    │   └── embedding.py        #   DashScope Embedding 服务（含网络异常兜底）
    └── tools/                  # 工具注册中心
        ├── definitions.py      #   工具 JSON Schema 定义
        ├── registry.py         #   统一调度 execute_tool()
        ├── reader_tools.py     #   read_user_document（ReAct 全文读取）
        ├── calculator.py       #   AST 安全计算器
        ├── document_reader.py  #   本地文件安全读取
        └── llm_tools.py        #   LLM 工具集（摘要/翻译/改写/情感/关键词/大纲）
```

## 🔌 API 模块

| 模块 | 路径 | 说明 |
|---|---|---|
| 鉴权 | `/api/auth` | 注册、登录、LLM 配置 |
| 对话 | `/api/chat` | SSE 流式对话（含记忆自动生成） |
| 记忆 | `/api/memory` | 记忆查询、删除 |
| 知识库 | `/api/rag` | 文档上传、列表、删除 |
| 智能体 | `/api/agents` | 自定义 Agent CRUD |
| 工具 | `/api/tools` | 内置工具列表查询 |

详细接口文档见 [API文档.md](API文档.md)。

## 🗄️ 数据模型

| 表 | 说明 |
|---|---|
| `users` | 用户（JWT + 自定义 LLM 配置） |
| `agents` | 自定义智能体（system_prompt + 工具集 + 参数） |
| `documents` | 上传的知识库文档（按用户隔离） |
| `conversations` | 对话记录 |
| `messages` | 消息记录（user/assistant/tool） |
| `memories` | 长期记忆（每对话一条，LLM 生成摘要，渐进式更新） |

## 📄 License

MIT
