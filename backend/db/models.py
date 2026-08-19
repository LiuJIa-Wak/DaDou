"""数据库表模型 — DaDou 小说写作助手"""

import datetime as _dt
import uuid

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from db.database import Base


def gen_uuid() -> str:
    return uuid.uuid4().hex


def _now():
    return _dt.datetime.now(_dt.UTC).replace(tzinfo=None)


# ============================================================
# 用户
# ============================================================

class User(Base):
    """用户表"""
    __tablename__ = "users"

    id = Column(String(32), primary_key=True, default=gen_uuid)
    username = Column(String(64), unique=True, nullable=False, index=True)
    password_hash = Column(String(128), nullable=False)           # bcrypt 哈希
    api_key = Column(Text, nullable=True)                          # 用户自定义 LLM API Key（加密存储）
    api_base_url = Column(String(512), nullable=True)              # 用户自定义 LLM Base URL
    created_at = Column(DateTime, default=_now)

    # 关联
    projects = relationship("Project", back_populates="owner", cascade="all, delete-orphan")


# ============================================================
# 小说项目 & 章节 & 设定
# ============================================================

class Project(Base):
    """小说项目表"""
    __tablename__ = "projects"

    id = Column(String(32), primary_key=True, default=gen_uuid)
    user_id = Column(String(32), ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(256), nullable=False)                    # 小说标题
    genre = Column(String(64), nullable=True)                      # 小说类型（玄幻/都市/科幻…）
    synopsis = Column(Text, nullable=True)                         # 故事梗概
    word_count_target = Column(Integer, default=0)                 # 目标总字数
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)

    owner = relationship("User", back_populates="projects")
    chapters = relationship("Chapter", back_populates="project", cascade="all, delete-orphan",
                            order_by="Chapter.sort_order")
    plot_summary = relationship("PlotSummary", back_populates="project", cascade="all, delete-orphan",
                                uselist=False)
    characters = relationship("Character", back_populates="project", cascade="all, delete-orphan")
    character_relations = relationship("CharacterRelation", back_populates="project", cascade="all, delete-orphan")
    story_settings = relationship("StorySetting", back_populates="project", cascade="all, delete-orphan")


class Chapter(Base):
    """章节表"""
    __tablename__ = "chapters"

    id = Column(String(32), primary_key=True, default=gen_uuid)
    project_id = Column(String(32), ForeignKey("projects.id"), nullable=False, index=True)
    title = Column(String(256), nullable=False)                    # 章节标题
    content = Column(Text, default="")                             # 章节正文
    content_compressed = Column(Text, nullable=True)               # 去噪压缩版正文（注入提示词用，短章/失败时为 None）
    content_compressed_hash = Column(String(64), nullable=True)    # 压缩版对应的正文指纹（判断是否有变化）
    word_count = Column(Integer, default=0)                        # 字数（自动统计）
    is_finalized = Column(Boolean, default=False, nullable=False)  # 是否已定稿（定稿章修改后需刷新剧情摘要）
    sort_order = Column(Integer, default=0)                        # 排序序号
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)

    project = relationship("Project", back_populates="chapters")


# ============================================================
# 三层记忆：中期剧情摘要 & 长期记忆（人物 / 关系 / 设定）
# ============================================================

class PlotSummary(Base):
    """中期记忆 — 滚动剧情摘要（每项目一条，随章节完成持续更新压缩）"""
    __tablename__ = "plot_summaries"

    id = Column(String(32), primary_key=True, default=gen_uuid)
    project_id = Column(String(32), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    content = Column(Text, nullable=False)                         # 滚动剧情摘要
    updated_at = Column(DateTime, default=_now, onupdate=_now)

    project = relationship("Project", back_populates="plot_summary")


class Character(Base):
    """长期记忆 — 人物设定（关系图节点）"""
    __tablename__ = "characters"

    id = Column(String(32), primary_key=True, default=gen_uuid)
    project_id = Column(String(32), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(64), nullable=False, index=True)          # 人物名
    description = Column(Text, nullable=False)                     # 人物设定（≤100字）
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)

    project = relationship("Project", back_populates="characters")


class CharacterRelation(Base):
    """长期记忆 — 人物关系（关系图边）"""
    __tablename__ = "character_relations"

    id = Column(String(32), primary_key=True, default=gen_uuid)
    project_id = Column(String(32), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    source_name = Column(String(64), nullable=False)               # 起点人物名
    target_name = Column(String(64), nullable=False)               # 终点人物名
    relation = Column(String(64), nullable=False)                  # 关系类型（师徒/夫妻/敌人…）
    description = Column(Text, nullable=True)                      # 关系说明（≤100字）
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)

    project = relationship("Project", back_populates="character_relations")


class StorySetting(Base):
    """长期记忆 — 小说设定（硬性机制 / 装备机制 / 小说背景 / 其他设定）"""
    __tablename__ = "story_settings"

    id = Column(String(32), primary_key=True, default=gen_uuid)
    project_id = Column(String(32), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    category = Column(String(16), nullable=False)                  # setting / mechanism / background
    name = Column(String(128), nullable=False)                     # 设定名称
    content = Column(Text, nullable=False)                         # 设定内容（≤100字）
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)

    project = relationship("Project", back_populates="story_settings")


# ============================================================
# 写作对话会话 & 消息
# ============================================================

class WritingSession(Base):
    """写作对话会话表"""
    __tablename__ = "writing_sessions"

    id = Column(String(32), primary_key=True, default=gen_uuid)
    user_id = Column(String(32), ForeignKey("users.id"), nullable=False, index=True)
    project_id = Column(String(32), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(256), default="新对话")                   # 首条消息截取
    model_used = Column(String(64), nullable=True)                 # 实际使用的模型名
    rolling_summary = Column(Text, nullable=True)                  # 滚动压缩摘要（更早对话 ≤500 字浓缩）
    rolling_summary_upto_id = Column(String(32), nullable=True)    # 已压缩到的最后一条消息 id（增量边界）
    created_at = Column(DateTime, default=_now)


class WritingMessage(Base):
    """写作消息表"""
    __tablename__ = "writing_messages"

    id = Column(String(32), primary_key=True, default=gen_uuid)
    session_id = Column(String(32), ForeignKey("writing_sessions.id"), nullable=False, index=True)
    role = Column(String(16), nullable=False)                      # user / assistant / tool
    content = Column(Text, nullable=False)
    thinking = Column(Text, nullable=True)                         # 助手消息的思考过程（决策轨迹）
    tool_name = Column(String(64), nullable=True)                  # tool 消息时记录工具名
    created_at = Column(DateTime, default=_now)


