"""DashScope Embedding 向量化服务"""

import time
from typing import Any

import dashscope
from dashscope import TextEmbedding

from core.config import settings
from core.logger import logger

# 初始化 DashScope API Key
dashscope.api_key = settings.DASHSCOPE_API_KEY


def get_embeddings(texts: list[str]) -> list[list[float]] | None:
    """批量文本向量化

    调用 DashScope TextEmbedding API，将文本列表转为向量列表。

    Args:
        texts: 待向量化的文本列表

    Returns:
        向量列表，每个向量为 float 列表；失败返回 None
    """
    if not texts:
        return []

    # DashScope 单次最多 10 条
    batch_size = 10
    all_embeddings: list[list[float]] = []

    for i in range(0, len(texts), batch_size):
        batch = texts[i:i + batch_size]
        resp = TextEmbedding.call(
            model=settings.QWEN_EMBEDDING_MODEL,
            input=batch,
        )

        if resp.status_code != 200:
            logger.error(f"Embedding 请求失败: {resp.code} - {resp.message}")
            # 重试一次
            time.sleep(1)
            resp = TextEmbedding.call(
                model=settings.QWEN_EMBEDDING_MODEL,
                input=batch,
            )
            if resp.status_code != 200:
                logger.error(f"Embedding 重试仍失败: {resp.code}")
                return None

        # 按输入顺序提取向量
        embeddings_data = resp.output.get("embeddings", [])
        batch_embeddings = [e["embedding"] for e in embeddings_data]
        all_embeddings.extend(batch_embeddings)

    return all_embeddings


def get_single_embedding(text: str) -> list[float] | None:
    """单条文本向量化"""
    result = get_embeddings([text])
    if result and len(result) > 0:
        return result[0]
    return None
