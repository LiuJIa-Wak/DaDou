"""章节去噪压缩服务 — 把章节正文压缩成适合注入提示词的版本

构建提示词时注入「去噪压缩版」而非全文，压缩上下文、加快主 LLM 响应；
完整原文由 read_chapter 工具按需读取兜底。
"""

import hashlib

from core.llm_client import llm_tool_call
from core.logger import logger

# 低于此字数的章节不压缩，直接注入原文（避免短章白花一次 LLM 调用）
COMPRESS_MIN_CHARS = 4000
# 压缩后最大长度（字）
COMPRESS_MAX_CHARS = 6000

def content_hash(text: str) -> str:
    """正文指纹，用于判断章节正文自上次压缩后是否有变化"""
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


COMPRESS_PROMPT = f"""你是小说编辑助手。请对下面这章小说正文做「去噪压缩」，用于节省上下文：

## 要求
- 删除编辑残留、重复段落、草稿标记、无关注释、半截未完成的句子
- 压缩冗余描写和重复信息，但必须保留：所有情节推进、人物对白、关键细节、叙事文风
- 不要写成摘要或大纲，保持连贯的小说正文
- 输出长度尽量控制在原文一半左右，且不超过 {COMPRESS_MAX_CHARS} 字
- 只输出处理后的正文，不要任何解释、标题或前缀"""


def compress_chapter(
    content: str,
    api_key: str | None = None,
    base_url: str | None = None,
) -> str | None:
    """对章节正文去噪压缩，返回压缩版文本。

    短章（< COMPRESS_MIN_CHARS）或失败时返回 None，调用方回退原文。
    """
    if not content or len(content) < COMPRESS_MIN_CHARS:
        return None

    try:
        result = llm_tool_call(
            system_prompt=COMPRESS_PROMPT,
            user_text=content,
            api_key=api_key,
            base_url=base_url,
        )
    except Exception as e:
        logger.warning(f"章节去噪压缩失败: {e}")
        return None

    result = (result or "").strip()
    # 压缩无效（没变短）也回退原文
    if not result or len(result) >= len(content):
        return None
    return result
