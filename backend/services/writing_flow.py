"""写作流程编排服务 — 组装完整上下文 + 流式响应编排

把原本散落在 api 层的「记忆/RAG 注入」「SSE 流式编排」收口到这里，
让 api 层回归薄路由：校验 → 调 service → 格式化响应。
"""

import json
import threading
from typing import AsyncGenerator

from sqlalchemy.orm import Session

from agent.agent_loop import agent_loop_stream
from core.logger import logger
from db.models import Chapter, Project, WritingSession
from rag.chroma_store import search_chapters, search_memories
from rag.embedding import get_single_embedding
from repositories import session_repo
from services.context_builder import build_writing_context
from services.plot_memory import format_plot_injection, get_plot_summary_text
from services.writing_memory_service import (
    compress_session_rolling,
    format_summary_injection,
)


def build_full_system_prompt(
    project: Project,
    chapter: Chapter | None,
    session: WritingSession,
    user_message: str,
    db: Session,
) -> str:
    """组装完整系统提示词 = 基础写作上下文 + 三层记忆 + 章节 RAG。

    基础上下文由 context_builder 组装；这里再叠加：
    - 会话滚动摘要（当前会话的早前对话压缩，仅当前会话）
    - 中期剧情摘要（全项目滚动）
    - 长期设定检索（语义检索，带相似度阈值过滤）
    - 其他章节 RAG（排除当前章，避免重复注入）
    """
    system_prompt = build_writing_context(project=project, chapter=chapter)

    # 会话滚动摘要（更早对话的压缩记忆，仅当前会话）
    if session.rolling_summary:
        system_prompt += f"\n\n{format_summary_injection(session.rolling_summary)}"
        logger.info(f"滚动摘要注入: {len(session.rolling_summary)} 字")

    # 中期记忆（滚动剧情摘要）
    plot_text = get_plot_summary_text(project.id, db)
    if plot_text:
        system_prompt += f"\n\n{format_plot_injection(plot_text)}"

    # 长期记忆 + 章节 RAG 共用同一条 query，只算一次 embedding
    query_embedding = get_single_embedding(user_message)

    # 长期记忆（语义检索 5-8 条相关设定）
    long_term = []
    if query_embedding is not None:
        long_term = search_memories(
            query=user_message,
            project_id=project.id,
            top_k=8,
            query_embedding=query_embedding,
        )
    if long_term:
        lines = ["\n## 🧠 相关长期设定"]
        for m in long_term:
            lines.append(f"- {m['content']}")
        system_prompt += "\n" + "\n".join(lines)
        logger.info(f"长期记忆注入: 命中 {len(long_term)} 条")

    # 章节 RAG 检索（搜索其他章节相关内容）
    if chapter is not None and query_embedding is not None:
        chapter_rag = search_chapters(
            query=user_message,
            project_id=project.id,
            exclude_chapter_id=chapter.id,
            top_k=3,
            query_embedding=query_embedding,
        )
        if chapter_rag:
            rag_lines = ["\n## 🔍 小说中的相关内容（来自其他章节）"]
            for r in chapter_rag:
                rag_lines.append(f"【{r['source']}】{r['content']}")
            system_prompt += "\n" + "\n\n".join(rag_lines)
            logger.info(f"章节RAG注入: 命中 {len(chapter_rag)} 条")

    return system_prompt


async def stream_agent_response(
    *,
    system_prompt: str,
    user_message: str,
    history: list[dict],
    tool_names: list[str],
    user_id: str,
    api_key: str | None,
    base_url: str | None,
    model: str,
    db: Session,
    project_id: str,
    chapter_id: str | None,
    session_id: str,
) -> AsyncGenerator[str, None]:
    """流式调用 Agent Loop，产出 SSE 事件。

    结束后把 assistant 回复（含思考过程）落库，并在后台触发会话滚动压缩。
    """
    full_response = ""
    full_thinking = ""

    async for sse_event in agent_loop_stream(
        system_prompt=system_prompt,
        user_message=user_message,
        history=history,
        tool_names=tool_names,
        user_id=user_id,
        api_key=api_key,
        base_url=base_url,
        model=model,
        db=db,
        project_id=project_id,
        chapter_id=chapter_id,
    ):
        payload = sse_event[6:] if sse_event.startswith("data: ") else sse_event
        try:
            data = json.loads(payload.strip())
            etype = data.get("type")
            if etype == "token":
                full_response += data.get("content", "")
            elif etype == "thinking":
                full_thinking += data.get("content", "")
        except (json.JSONDecodeError, AttributeError):
            pass
        yield sse_event

    # 保存 assistant 回复（含思考过程）
    if full_response:
        session_repo.create_message(
            db, session_id, role="assistant",
            content=full_response,
            thinking=full_thinking or None,
        )
        logger.info("=" * 70)
        logger.info(f"AI 回复（共 {len(full_response)} 字符）")
        logger.info("=" * 70)
        logger.info(full_response)
        logger.info("=" * 70)

    # 流结束后后台触发滚动压缩（不阻塞连接关闭）
    threading.Thread(
        target=compress_session_rolling,
        args=(session_id, api_key, base_url),
        daemon=True,
    ).start()
