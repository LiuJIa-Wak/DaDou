"""章节读取工具 — 让 LLM 按需分段读取当前章节完整正文

系统注入的是去噪压缩版正文，本工具返回完整原文，
供 LLM 在需要核对原文、精读某一段或拿精确用词时按 offset/limit 分段读取。
"""

from sqlalchemy.orm import Session

from repositories import chapter_repo


def read_chapter(
    db: Session | None,
    project_id: str | None,
    chapter_id: str | None,
    offset: int = 0,
    limit: int = 6000,
) -> str:
    """读取当前章节完整原文（按需分段）

    Args:
        db: 数据库会话
        project_id: 项目 ID
        chapter_id: 当前章节 ID（来自写作请求的 chapter_id）
        offset: 起始字符偏移（0 = 从头）
        limit: 单次读取最大字符数

    Returns:
        章节标题 + 指定区间的原文，并提示是否读完
    """
    if db is None or not chapter_id:
        return "错误：当前没有可读取的章节。"
    if not project_id:
        return "错误：缺少项目上下文。"

    chapter = chapter_repo.get_by_id(db, chapter_id, project_id)
    if not chapter:
        return "错误：章节不存在。"

    content = chapter.content or ""
    total = len(content)
    if total == 0:
        return f"章节《{chapter.title}》暂无正文。"

    offset = max(0, offset)
    limit = max(1, limit)
    if offset >= total:
        return f"章节《{chapter.title}》共 {total} 字，已读到末尾。"

    snippet = content[offset:offset + limit]
    end = offset + len(snippet)

    header = f"章节《{chapter.title}》共 {total} 字，本次读取 [{offset}:{end}]"
    if end < total:
        header += f"，还有 {total - end} 字未读，可传 offset={end} 继续读取"

    return f"{header}\n\n{snippet}"
