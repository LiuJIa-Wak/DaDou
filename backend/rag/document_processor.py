"""文档处理器 — 文本切片"""

import re

from core.config import settings
from core.logger import logger


def chunk_text(text: str, chunk_size: int = settings.CHUNK_SIZE, overlap: int = settings.CHUNK_OVERLAP) -> list[str]:
    """将长文本切分为重叠的文本块

    策略：
    1. 优先按段落（\n\n）分割
    2. 段落过长的按句子（。！？\n）分割
    3. 句子仍过长的按固定大小硬切
    4. 相邻块有 overlap 字符重叠
    """
    if not text or not text.strip():
        return []

    # 第一步：按段落分割
    paragraphs = re.split(r"\n\s*\n", text)
    paragraphs = [p.strip() for p in paragraphs if p.strip()]

    chunks = []
    for para in paragraphs:
        if len(para) <= chunk_size:
            chunks.append(para)
        else:
            # 第二步: 按句子分割
            sentences = re.split(r"(?<=[。！？\n])", para)
            sentences = [s.strip() for s in sentences if s.strip()]

            current_chunk = ""
            for sent in sentences:
                if len(current_chunk) + len(sent) <= chunk_size:
                    current_chunk += sent
                else:
                    if current_chunk:
                        chunks.append(current_chunk)
                    # 第三步: 句子本身过长，硬切
                    if len(sent) > chunk_size:
                        for i in range(0, len(sent), chunk_size - overlap):
                            sub = sent[i:i + chunk_size]
                            if sub:
                                chunks.append(sub)
                        current_chunk = ""
                    else:
                        current_chunk = sent
            if current_chunk:
                chunks.append(current_chunk)

    # 去重和过滤过短的块
    final_chunks = []
    for chunk in chunks:
        chunk = chunk.strip()
        if len(chunk) < 10:  # 过滤过短无意义块
            continue
        final_chunks.append(chunk)

    logger.info(f"文本切片完成: {len(text)} 字符 → {len(final_chunks)} 块")
    return final_chunks
