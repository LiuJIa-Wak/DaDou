"""长期记忆服务 — 对话摘要生成、记忆检索、去重"""

import json

from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy.orm import Session

from core.llm_client import get_qwen_client
from core.logger import logger
from db.models import Conversation, Memory, Message
from rag.chroma_store import (
    add_memory_vector,
    delete_memory_vector,
    search_memories,
)
from rag.embedding import get_single_embedding

# 跳过摘要的最短消息数
MIN_MESSAGES_FOR_MEMORY = 4
# 检索记忆数量
MEMORY_TOP_K = 3


def _build_transcript(messages: list[Message], max_messages: int = 20) -> str:
    """将消息列表拼成对话文本（只取最后 max_messages 条，避免 token 超限）

    Args:
        messages: DB Message 列表
        max_messages: 最多取的消息数

    Returns:
        格式化的对话文本
    """
    recent = messages[-max_messages:]
    lines = []
    for m in recent:
        if m.role == "user":
            role = "用户"
        elif m.role == "tool":
            # 工具消息跳过（避免原始 JSON/数据污染摘要）
            continue
        else:
            role = "AI"
        # 截断过长消息
        content = m.content[:500] if m.content else ""
        lines.append(f"{role}: {content}")
    return "\n".join(lines)


def generate_memory_from_conversation(
    conversation_id: str,
    user_id: str,
    db: Session,
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
) -> Memory | None:
    """从对话历史生成一条长期记忆

    流程：
    1. 加载对话消息 → 消息太少则跳过
    2. 去重检查 → 该对话已生成过记忆则跳过
    3. LLM 生成标题 + 摘要
    4. 存入 DB
    5. 向量化摘要并存入 ChromaDB

    Args:
        conversation_id: 对话 ID
        user_id: 用户 ID
        db: 数据库会话
        api_key: 用户自定义 API Key
        base_url: 用户自定义 Base URL
        model: 模型名

    Returns:
        Memory 对象，或 None（消息太少/已存在/生成失败）
    """
    # 1. 加载消息
    messages = (
        db.query(Message)
        .filter(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc())
        .all()
    )
    if len(messages) < MIN_MESSAGES_FOR_MEMORY:
        logger.info(f"对话 {conversation_id} 消息量不足（{len(messages)}），跳过记忆生成")
        return None

    # 2. 去重：检查是否已为该对话生成过记忆
    existing = (
        db.query(Memory)
        .filter(Memory.conversation_id == conversation_id)
        .first()
    )
    if existing:
        logger.info(f"对话 {conversation_id} 已存在记忆，跳过重复生成")
        return existing

    # 3. 拼对话文本
    transcript = _build_transcript(messages)

    # 4. 调用 LLM 生成摘要
    client_kwargs = dict(
        api_key=api_key,
        base_url=base_url,
        model=model or "qwen-plus",
        temperature=0.3,  # 摘要生成用低温度，保证稳定
    )

    summary_prompt = f"""你是一个对话摘要生成器。请为以下对话片段生成一个标题和简短摘要。

要求：
- 标题：10字以内，概括对话核心话题
- 摘要：200字以内，包含用户问了什么、AI 回答了什么、关键结论
- 只输出纯 JSON，不要有 markdown 代码块标记

对话内容：
{transcript}

输出格式：
{{"title": "标题", "summary": "摘要内容"}}"""

    try:
        client = get_qwen_client(streaming=False, **client_kwargs)
        response = client.invoke([
            SystemMessage(content="你是一个专业的对话摘要生成器，只输出 JSON。"),
            HumanMessage(content=summary_prompt),
        ])

        content = response.content or ""
        # 清理可能的 markdown 代码块标记
        content = content.strip()
        if content.startswith("```"):
            # 去掉 ```json 和尾部的 ```
            content = content.split("\n", 1)[-1] if "\n" in content else content
            content = content.rsplit("```", 1)[0] if content.endswith("```") else content
            content = content.strip()

        result = json.loads(content)
        title = result.get("title", "未命名对话").strip()
        summary = result.get("summary", "").strip()

        if not summary:
            logger.warning(f"LLM 摘要生成为空: {content}")
            return None

    except json.JSONDecodeError as e:
        logger.error(f"LLM 摘要 JSON 解析失败: {e}, 原始内容: {content}")
        return None
    except Exception as e:
        logger.error(f"LLM 摘要生成异常: {e}")
        return None

    # 5. 存入 DB
    # 获取 agent_id（从对话记录中取）
    conv = db.query(Conversation).filter(Conversation.id == conversation_id).first()
    agent_id = conv.agent_id if conv else None

    memory = Memory(
        user_id=user_id,
        agent_id=agent_id,
        conversation_id=conversation_id,
        title=title,
        summary=summary,
    )
    db.add(memory)
    db.commit()
    db.refresh(memory)

    # 6. 向量化并存入 ChromaDB
    embedding = get_single_embedding(summary)
    if embedding:
        add_memory_vector(
            memory_id=memory.id,
            user_id=user_id,
            title=title,
            summary=summary,
            embedding=embedding,
        )
    else:
        logger.warning(f"记忆向量化失败: memory_id={memory.id}，但仍保存在 DB")

    logger.info(f"记忆生成成功: memory_id={memory.id}, title={title}")
    return memory


def retrieve_relevant_memories(
    user_message: str,
    user_id: str,
    top_k: int = MEMORY_TOP_K,
) -> list[dict]:
    """语义检索与当前消息相关的历史记忆

    Args:
        user_message: 用户当前消息
        user_id: 用户 ID
        top_k: 返回数量

    Returns:
        [{memory_id, title, summary, score}, ...]
    """
    if not user_message:
        return []

    # 向量化用户消息
    query_embedding = get_single_embedding(user_message)
    if query_embedding is None:
        logger.error("记忆检索: 用户消息向量化失败")
        return []

    # 语义搜索
    results = search_memories(
        query_embedding=query_embedding,
        user_id=user_id,
        top_k=top_k,
    )

    if results:
        logger.info(
            f"记忆检索命中: query='{user_message[:30]}...' → "
            f"{len(results)} 条, 最高分={results[0].get('score', 0)}"
        )

    return results


def format_memory_context(memories: list[dict]) -> str:
    """将检索到的记忆格式化为 system prompt 片段

    Args:
        memories: 记忆列表 [{title, summary, score}, ...]

    Returns:
        格式化的字符串，可直接拼入 system prompt
    """
    if not memories:
        return ""

    parts = ["## 🧠 长期记忆", "以下是用户之前与 AI 讨论过的相关内容，可参考但不必全部引用：\n"]
    for i, mem in enumerate(memories, 1):
        score = mem.get("score", 0)
        # 低相关度的记忆前面加个提示
        relevance = "高相关" if score >= 0.7 else "参考"
        parts.append(
            f"### 记忆 {i}：{mem.get('title', '无标题')}（{relevance}）\n"
            f"{mem.get('summary', '')}"
        )

    return "\n".join(parts)


def delete_memory_by_id(memory_id: str, user_id: str, db: Session) -> bool:
    """删除一条记忆（DB + 向量库）"""
    memory = (
        db.query(Memory)
        .filter(Memory.id == memory_id, Memory.user_id == user_id)
        .first()
    )
    if not memory:
        return False

    # 先删向量
    vector_deleted = delete_memory_vector(memory_id, user_id)
    if not vector_deleted:
        logger.warning(f"记忆向量删除失败，但继续删除 DB 记录: memory_id={memory_id}")
    # 再删 DB
    db.delete(memory)
    db.commit()
    logger.info(f"记忆已删除: memory_id={memory_id}")
    return True


def clear_all_memories(user_id: str, db: Session) -> int:
    """清空用户的所有记忆（DB + 向量库）

    Returns:
        删除的记忆数量
    """
    from rag.chroma_store import clear_memory_vectors

    count = (
        db.query(Memory)
        .filter(Memory.user_id == user_id)
        .delete()
    )
    db.commit()
    clear_memory_vectors(user_id)
    logger.info(f"已清空用户 {user_id} 的全部记忆，共 {count} 条")
    return count
