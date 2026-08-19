"""LLM 客户端 — DashScope Qwen 封装（OpenAI 兼容模式）"""

from langchain_core.messages import SystemMessage, HumanMessage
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


def llm_tool_call(
    system_prompt: str,
    user_text: str,
    api_key: str | None = None,
    base_url: str | None = None,
) -> str:
    """工具调用专用：同步 LLM 调用（非流式），返回文本结果"""
    client = get_qwen_client(api_key=api_key, base_url=base_url, streaming=False)
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_text),
    ]
    response = client.invoke(messages)
    return response.content
