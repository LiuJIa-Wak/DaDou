"""文档处理器 — 文本提取 + 切片"""

import os
import re
from pathlib import Path

from core.config import settings
from core.logger import logger

# 切片参数
CHUNK_SIZE = 500       # 每块字符数
CHUNK_OVERLAP = 50     # 块间重叠字符数


def extract_text(file_path: str) -> str:
    """从文件中提取纯文本

    支持: .txt, .md, .pdf
    """
    ext = Path(file_path).suffix.lower()

    if ext == ".pdf":
        import fitz
        doc = fitz.open(file_path)
        text_parts = []
        for page in doc:
            text_parts.append(page.get_text())
        doc.close()
        return "\n\n".join(text_parts)

    elif ext in (".txt", ".md", ".markdown"):
        # 尝试多种编码
        for encoding in ["utf-8", "gbk", "gb2312", "latin-1"]:
            try:
                with open(file_path, "r", encoding=encoding) as f:
                    return f.read()
            except UnicodeDecodeError:
                continue
        # 最后的兜底
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()

    else:
        raise ValueError(f"不支持的文件类型: {ext}")


def chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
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
        if len(chunk) < 10:  # 过滤过短的无意义块
            continue
        final_chunks.append(chunk)

    logger.info(f"文本切片完成: {len(text)} 字符 → {len(final_chunks)} 块")
    return final_chunks


def save_upload_file(file_content: bytes, filename: str, user_id: str) -> str:
    """保存上传文件到用户目录

    Returns:
        文件的绝对路径
    """
    user_dir = Path(settings.UPLOAD_DIR) / user_id
    user_dir.mkdir(parents=True, exist_ok=True)

    # 安全文件名
    safe_name = Path(filename).name
    file_path = user_dir / safe_name

    # 如已存在则覆盖
    with open(file_path, "wb") as f:
        f.write(file_content)

    return str(file_path)


def get_user_upload_dir(user_id: str) -> Path:
    """获取用户上传目录"""
    return Path(settings.UPLOAD_DIR) / user_id
