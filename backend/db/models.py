"""数据库表模型"""

import datetime
import uuid

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from db.database import Base


def gen_uuid() -> str:
    return uuid.uuid4().hex


class User(Base):
    """用户表"""
    __tablename__ = "users"

    id = Column(String(32), primary_key=True, default=gen_uuid)
    username = Column(String(64), unique=True, nullable=False, index=True)
    password_hash = Column(String(128), nullable=False)           # bcrypt 哈希
    api_key = Column(Text, nullable=True)                          # 用户自定义 LLM API Key（加密存储）
    api_base_url = Column(String(512), nullable=True)              # 用户自定义 LLM Base URL
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    # 关联
    agents = relationship("Agent", back_populates="owner", cascade="all, delete-orphan")
    documents = relationship("Document", back_populates="owner", cascade="all, delete-orphan")


class Agent(Base):
    """自定义智能体表"""
    __tablename__ = "agents"

    id = Column(String(32), primary_key=True, default=gen_uuid)
    user_id = Column(String(32), ForeignKey("users.id"), nullable=False, index=True)
    name = Column(String(128), nullable=False)                     # 智能体名称
    system_prompt = Column(Text, nullable=False)                   # 系统提示词
    tools_json = Column(Text, default="[]")                        # 工具列表 JSON 数组，如 ["document_reader", "calculator"]
    model = Column(String(64), default="qwen-plus")                # 可选模型覆盖
    temperature = Column(String(8), default="0.7")                 # 温度参数
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    owner = relationship("User", back_populates="agents")


class Document(Base):
    """用户上传文档表"""
    __tablename__ = "documents"

    id = Column(String(32), primary_key=True, default=gen_uuid)
    user_id = Column(String(32), ForeignKey("users.id"), nullable=False, index=True)
    filename = Column(String(256), nullable=False)                 # 原始文件名
    file_path = Column(String(512), nullable=False)                # 存储路径
    file_type = Column(String(16), nullable=False)                 # txt / md / pdf
    file_size = Column(Integer, default=0)                         # 字节数
    chunk_count = Column(Integer, default=0)                       # 切片数量
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    owner = relationship("User", back_populates="documents")


class Conversation(Base):
    """对话记录表"""
    __tablename__ = "conversations"

    id = Column(String(32), primary_key=True, default=gen_uuid)
    user_id = Column(String(32), ForeignKey("users.id"), nullable=False, index=True)
    agent_id = Column(String(32), ForeignKey("agents.id"), nullable=True)
    title = Column(String(256), default="新对话")
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class Message(Base):
    """消息表"""
    __tablename__ = "messages"

    id = Column(String(32), primary_key=True, default=gen_uuid)
    conversation_id = Column(String(32), ForeignKey("conversations.id"), nullable=False, index=True)
    role = Column(String(16), nullable=False)                      # user / assistant / tool
    content = Column(Text, nullable=False)
    tool_name = Column(String(64), nullable=True)                  # tool 消息时记录工具名
    created_at = Column(DateTime, default=datetime.datetime.utcnow)


class Memory(Base):
    """长期记忆表 — 对话结束后 AI 自动生成摘要并向量化存储"""
    __tablename__ = "memories"

    id = Column(String(32), primary_key=True, default=gen_uuid)
    user_id = Column(String(32), ForeignKey("users.id"), nullable=False, index=True)
    agent_id = Column(String(32), ForeignKey("agents.id"), nullable=True)
    conversation_id = Column(String(32), ForeignKey("conversations.id"), nullable=False)
    title = Column(String(256), nullable=False)                    # AI 自动生成的标题（≤10字）
    summary = Column(Text, nullable=False)                         # 对话摘要（200字以内）
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    # ORM 关系（支持预加载，避免 N+1 查询）
    conversation = relationship("Conversation", backref="memories")
    agent = relationship("Agent", backref="memories")
