"""LLM 客户端 — DashScope Qwen 封装（OpenAI 兼容模式）"""

from langchain_openai import ChatOpenAI

from core.config import settings


def get_qwen_client(
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    temperature: float = 0.7,
    streaming: bool = True,
) -> ChatOpenAI:
    """获取 Qwen LLM 客户端实例

    Args:
        api_key: DashScope API Key，不传则用全局配置
        base_url: API 地址，不传则用全局配置
        model: 模型名，不传则用全局配置
        temperature: 温度参数
        streaming: 是否启用流式输出
    """
    return ChatOpenAI(
        api_key=api_key or settings.DASHSCOPE_API_KEY,
        base_url=base_url or settings.DASHSCOPE_BASE_URL,
        model=model or settings.QWEN_MODEL,
        temperature=temperature,
        streaming=streaming,
    )


def get_embedding_client() -> ChatOpenAI:
    """获取 Embedding 客户端（非流式，仅用于生成向量）"""
    return ChatOpenAI(
        api_key=settings.DASHSCOPE_API_KEY,
        base_url=settings.DASHSCOPE_BASE_URL,
        model=settings.QWEN_EMBEDDING_MODEL,
        streaming=False,
    )
