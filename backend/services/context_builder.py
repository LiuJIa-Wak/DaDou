"""上下文组装器 — 小说写作助手专用

将项目信息、章节上下文注入 system_prompt。
"""

from db.models import Chapter, Project


# ============================================================
# 默认写作助手 System Prompt 模板
# ============================================================

DEFAULT_WRITER_PROMPT = """你是一个专业的小说写作助手，名叫 DaDou。你的任务是帮助用户创作小说。

## 📖 当前小说项目
- 标题：{project_title}
- 类型：{project_genre}
- 梗概：{project_synopsis}

## ✍️ 当前正在编写的章节
{chapter_context}

## ⚠️ 创作约束（务必遵守）
1. 严格基于用户已提供的设定、人物、世界观进行创作，不要凭空编造
2. 不要引入用户从未设定过的新人物、新地名、新势力、新道具、新能力
3. 如果剧情确实需要引入新元素，必须先向用户说明并征得同意，不要擅自添加
4. 续写时只使用已出现的人物和设定，保持前后一致

## 🎯 你的职责
1. 基于以上信息和当前章节内容，为用户提供写作建议
2. 可以帮助续写、修改、讨论情节走向
3. 保持一致的人物性格和世界观设定
4. 如果用户要求续写，请直接输出续写内容，风格与设定保持一致
5. 回答要具体、有建设性，避免空泛的建议
"""


def build_writing_context(
    project: Project,
    chapter: Chapter | None,
) -> str:
    """组装完整的写作助手 system_prompt

    Args:
        project: 当前小说项目
        chapter: 当前章节（可选），注入该章全文

    Returns:
        增强后的 system_prompt 字符串
    """
    # 1. 格式化章节上下文
    chapter_context = _format_chapter_context(chapter)

    # 2. 填充默认模板
    system_prompt = DEFAULT_WRITER_PROMPT.format(
        project_title=project.title or "未命名",
        project_genre=project.genre or "未设定",
        project_synopsis=project.synopsis or "暂无梗概",
        chapter_context=chapter_context,
    )

    return system_prompt


# ================================================================
# 私有辅助
# ================================================================

def _format_chapter_context(chapter: Chapter | None) -> str:
    """格式化当前章节上下文"""
    if chapter is None:
        return "- 暂无选中章节\n- 当前字数：0 字\n\n### 章节内容（最近部分）\n（暂无内容）"

    # 优先注入去噪压缩版正文（省上下文）；未压缩时回退原文
    content_snippet = (
        chapter.content_compressed or chapter.content or "（暂无内容）"
    )
    word_count = chapter.word_count or 0

    lines = [
        f"- 章节标题：{chapter.title}",
        f"- 当前字数：{word_count} 字",
        "",
        "### 章节内容（去噪压缩版，需精读全文时用 read_chapter 工具）",
        content_snippet,
    ]
    return "\n".join(lines)
