"""工具注册中心 — 统一的工具执行调度器

Agent Loop 通过 execute_tool(name, args) 调用工具，不关心内部实现。
"""

from tools.calculator import safe_calc
from tools.definitions import TOOL_DEFINITIONS, get_tool_names
from tools.document_reader import safe_read_file
from tools.llm_tools import (
    keyword_extract,
    outline_generate,
    sentiment_analyze,
    text_rewrite,
    text_summarize,
    text_translate,
)


async def execute_tool(
    name: str,
    arguments: dict,
    user_id: str,
    api_key: str | None = None,
    base_url: str | None = None,
) -> str:
    """统一的工具执行入口

    Args:
        name: 工具名称
        arguments: LLM 解析出的工具参数
        user_id: 当前用户 ID（用于文档读取的路径校验）
        api_key: 用户自定义 LLM API Key
        base_url: 用户自定义 LLM Base URL

    Returns:
        工具执行结果字符串

    Raises:
        ValueError: 未知的工具名称
    """
    if name == "document_reader":
        return safe_read_file(
            file_path=arguments.get("file_path", ""),
            user_id=user_id,
        )

    elif name == "text_summarizer":
        return text_summarize(
            text=arguments.get("text", ""),
            api_key=api_key,
            base_url=base_url,
        )

    elif name == "keyword_extractor":
        return keyword_extract(
            text=arguments.get("text", ""),
            top_k=arguments.get("top_k", 10),
            api_key=api_key,
            base_url=base_url,
        )

    elif name == "calculator":
        try:
            result = safe_calc(arguments.get("expression", ""))
            return str(result)
        except ValueError as e:
            return f"计算错误: {e}"

    elif name == "text_translate":
        return text_translate(
            text=arguments.get("text", ""),
            target_language=arguments.get("target_language", "中文"),
            api_key=api_key,
            base_url=base_url,
        )

    elif name == "outline_generator":
        return outline_generate(
            text=arguments.get("text", ""),
            api_key=api_key,
            base_url=base_url,
        )

    elif name == "sentiment_analysis":
        return sentiment_analyze(
            text=arguments.get("text", ""),
            api_key=api_key,
            base_url=base_url,
        )

    elif name == "text_rewrite":
        return text_rewrite(
            text=arguments.get("text", ""),
            style=arguments.get("style"),
            api_key=api_key,
            base_url=base_url,
        )

    else:
        return f"错误：未知工具 '{name}'"


# 导出给 API 接口
__all__ = ["TOOL_DEFINITIONS", "get_tool_names", "execute_tool"]
