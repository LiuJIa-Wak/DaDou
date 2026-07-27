"""文档读取工具 — 带路径安全校验"""

import os
from pathlib import Path

from core.config import settings


def safe_read_file(file_path: str, user_id: str) -> str:
    """安全读取用户上传目录下的文件

    安全策略：
    1. 将输入路径规范化，拒绝 ../ 等路径穿越
    2. 限制只能读取 ./uploads/{user_id}/ 目录下的文件
    3. 禁止读取系统目录和敏感文件

    Args:
        file_path: 文件名或相对路径
        user_id: 当前用户 ID（用于限定目录范围）

    Returns:
        文件内容字符串

    Raises:
        ValueError: 路径不安全时抛出
        FileNotFoundError: 文件不存在时抛出
    """
    # 用户上传根目录
    user_upload_dir = Path(settings.UPLOAD_DIR).resolve() / user_id

    # 拼接并规范化路径
    requested_path = (user_upload_dir / file_path).resolve()

    # 安全检查 1：路径必须在用户目录下
    if not str(requested_path).startswith(str(user_upload_dir)):
        raise ValueError(f"路径越权：禁止访问用户目录以外的文件: {file_path}")

    # 安全检查 2：禁止读取敏感系统路径
    forbidden_prefixes = ["/etc/", "/proc/", "/sys/", "C:\\Windows", "C:\\windows"]
    path_str = str(requested_path)
    for prefix in forbidden_prefixes:
        if path_str.startswith(prefix):
            raise ValueError(f"安全限制：禁止读取系统文件: {file_path}")

    # 安全检查 3：文件后缀白名单
    allowed_extensions = {".txt", ".md", ".markdown", ".pdf"}
    ext = requested_path.suffix.lower()
    if ext not in allowed_extensions:
        raise ValueError(f"文件类型不支持: {ext}，仅支持 {allowed_extensions}")

    # 安全检查 4：必须是普通文件（非符号链接、非目录）
    if not requested_path.is_file():
        raise FileNotFoundError(f"文件不存在或不是普通文件: {file_path}")

    # 安全检查 5：文件大小限制
    max_size = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if requested_path.stat().st_size > max_size:
        raise ValueError(f"文件过大，超出 {settings.MAX_UPLOAD_SIZE_MB}MB 限制")

    # 读取文件
    if ext == ".pdf":
        return _read_pdf(str(requested_path))
    else:
        return requested_path.read_text(encoding="utf-8")


def _read_pdf(file_path: str) -> str:
    """读取 PDF 文件的文本内容"""
    import fitz  # PyMuPDF

    doc = fitz.open(file_path)
    text_parts = []
    for page in doc:
        text_parts.append(page.get_text())
    doc.close()
    return "\n\n".join(text_parts)
