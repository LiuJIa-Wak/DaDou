"""中期记忆服务 — 滚动压缩剧情摘要

章节定稿（或切回已定稿旧章修改）时，把该章剧情增量并入滚动剧情摘要：
- LLM 压缩：旧摘要 + 本章最新剧情 → 新摘要（≤800 字）
- 切回旧章 = 同名章节以最新内容为准更新，不追加重复、冲突以最新覆盖
- 失败不落库，下次定稿/保存重试
"""

from sqlalchemy.orm import Session

from core.llm_client import llm_tool_call
from core.logger import logger
from repositories import memory_repo

# 滚动剧情摘要长度上限（字），超过则硬截断（LLM 偶发超长兜底）
PLOT_SUMMARY_MAX_CHARS = 800
# 参与压缩的章节内容上限（字，取末段，避免超长章撑爆输入）
CHAPTER_CONTENT_LIMIT = 6000


ROLLING_PLOT_PROMPT = """你是小说剧情记录助手。请把新完成的章节剧情并入已有的滚动剧情摘要，供后续续写时回顾剧情进度。

## 已有剧情摘要（在此基础上更新）
{prev_summary}

## 新完成的章节：{chapter_title}

## 要求
- 把本章关键剧情并入摘要，形成连贯的剧情进度线
- 若已有摘要中已包含本章（同名章节）的剧情，以本次最新内容为准**更新**，不要重复追加第二份
- 与本次最新内容冲突的旧信息必须被新内容覆盖
- 保留对后续续写最有价值的剧情信息：主线推进、重要转折、伏笔、人物状态变化
- 总长度控制在 {max_chars} 字以内
- 只输出摘要正文，不要标题、解释或前缀"""


def get_plot_summary_text(project_id: str, db: Session) -> str:
    """读取当前滚动剧情摘要（用于注入 prompt）"""
    summary = memory_repo.get_plot_summary(db, project_id)
    return summary.content if summary else ""


def update_plot_summary(
    project_id: str,
    chapter_title: str,
    chapter_content: str,
    db: Session,
    api_key: str | None = None,
    base_url: str | None = None,
):
    """章节定稿 / 切回旧章修改后，把该章剧情增量压缩并入滚动剧情摘要。

    旧摘要 + 本章最新剧情 → LLM 压缩成 ≤800 字新摘要（不追加原文、不硬截断）。
    切回旧章时，prompt 指令让 LLM 以最新内容为准更新而非重复追加。
    失败返回 None（不落库，下次重试）。返回更新后的 PlotSummary。
    """
    if not chapter_content.strip():
        logger.info(f"章节 {chapter_title} 无正文，跳过剧情摘要更新")
        return None

    old = memory_repo.get_plot_summary(db, project_id)
    prev_summary = old.content if old else "（暂无，这是第一版剧情摘要）"

    # 取末段，避免超长章节撑爆输入
    snippet = chapter_content[-CHAPTER_CONTENT_LIMIT:]
    if len(chapter_content) > CHAPTER_CONTENT_LIMIT:
        snippet = f"（前文省略）\n{snippet}"

    prompt = ROLLING_PLOT_PROMPT.format(
        prev_summary=prev_summary,
        chapter_title=chapter_title,
        max_chars=PLOT_SUMMARY_MAX_CHARS,
    )

    try:
        result = llm_tool_call(
            system_prompt=prompt,
            user_text=snippet,
            api_key=api_key,
            base_url=base_url,
        )
    except Exception as e:
        logger.warning(f"剧情摘要压缩失败: {e}")
        return None

    new_summary = (result or "").strip()
    if not new_summary:
        return None
    # 兜底截断到上限（LLM 偶发超长）
    if len(new_summary) > PLOT_SUMMARY_MAX_CHARS:
        new_summary = new_summary[:PLOT_SUMMARY_MAX_CHARS]

    summary = memory_repo.upsert_plot_summary(db, project_id, new_summary)
    logger.info(f"剧情摘要已更新（滚动压缩，{len(new_summary)} 字）")
    return summary


def format_plot_injection(summary_text: str) -> str:
    """格式化剧情摘要为 system_prompt 注入文本"""
    if not summary_text:
        return ""
    return f"## 📜 剧情进度（滚动摘要）\n{summary_text}"
