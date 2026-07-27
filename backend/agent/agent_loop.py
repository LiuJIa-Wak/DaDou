"""自研 Agent Loop — 核心 Function Call 循环逻辑

实现 OpenAI 兼容的 Function Calling 流程：
1. 非流式调用 LLM，检测是否需要工具调用
2. 需要工具：执行工具 → 结果回填 → 第二轮流式调用
3. 无需工具：直接流式返回
4. 支持最多 5 轮工具调用迭代（工具链式调用）
"""

import json
from typing import AsyncGenerator

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from core.llm_client import get_qwen_client
from core.logger import logger
from tools.definitions import TOOL_DEFINITIONS, get_tool_definition
from tools.registry import execute_tool

MAX_ITERATIONS = 5


def _format_messages(
    system_prompt: str,
    history: list[dict],
    user_message: str,
) -> list:
    """将前端传来的对话历史格式化为 LangChain Message 列表"""
    messages = []

    if system_prompt:
        messages.append(SystemMessage(content=system_prompt))

    # 历史消息（user / assistant / tool 角色交替）
    for msg in history:
        role = msg.get("role", "")
        content = msg.get("content", "")
        if role == "user":
            messages.append(HumanMessage(content=content))
        elif role == "assistant":
            messages.append(AIMessage(content=content))
        elif role == "tool":
            messages.append(ToolMessage(
                content=content,
                tool_call_id=msg.get("tool_call_id", ""),
            ))

    # 当前用户消息
    messages.append(HumanMessage(content=user_message))

    return messages


def _filter_tools(tool_names: list[str] | None) -> list[dict]:
    """根据名称列表过滤工具定义，返回 LLM 可用的工具列表"""
    if not tool_names:
        return []

    filtered = []
    for name in tool_names:
        tool_def = get_tool_definition(name)
        if tool_def:
            # 转换为 OpenAI Function Calling 格式
            filtered.append({
                "type": "function",
                "function": {
                    "name": tool_def["name"],
                    "description": tool_def["description"],
                    "parameters": tool_def["parameters"],
                },
            })
    return filtered


def _build_sse_event(event_type: str, data: dict) -> str:
    """构建 SSE 格式的事件字符串"""
    return f"data: {json.dumps({'type': event_type, **data}, ensure_ascii=False)}\n\n"


async def agent_loop_stream(
    system_prompt: str,
    user_message: str,
    history: list[dict],
    tool_names: list[str] | None,
    user_id: str,
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
    temperature: float = 0.7,
) -> AsyncGenerator[str, None]:
    """Agent Loop 主循环，流式生成 SSE 事件

    Args:
        system_prompt: 系统提示词
        user_message: 当前用户提问
        history: 对话历史 [{"role": "user/assistant/tool", "content": "..."}]
        tool_names: 启用的工具名称列表，None 表示无工具
        user_id: 当前用户 ID
        api_key: 用户自定义 API Key
        base_url: 用户自定义 Base URL
        model: 模型名
        temperature: 温度参数

    Yields:
        SSE 格式字符串
    """
    tools = _filter_tools(tool_names)
    messages = _format_messages(system_prompt, history, user_message)

    client_kwargs = dict(
        api_key=api_key,
        base_url=base_url,
        model=model,
        temperature=temperature,
    )

    iteration = 0
    while iteration < MAX_ITERATIONS:
        iteration += 1
        logger.debug(f"Agent Loop 第 {iteration} 轮，消息数: {len(messages)}，工具数: {len(tools)}")

        # ========== 第 1 步：非流式调用，检测 tool_calls ==========
        non_stream_client = get_qwen_client(streaming=False, **client_kwargs)
        invoke_kwargs = {}
        if tools:
            invoke_kwargs["tools"] = tools
            invoke_kwargs["tool_choice"] = "auto"

        response: AIMessage = non_stream_client.invoke(messages, **invoke_kwargs)

        # 将 assistant 消息加入历史
        messages.append(response)

        # ========== 第 2 步：处理 tool_calls ==========
        if response.tool_calls:
            tool_calls = response.tool_calls

            for tc in tool_calls:
                tool_name = tc.get("name", "unknown")
                tool_args = tc.get("args", {})
                tool_call_id = tc.get("id", "")

                # 通知前端工具调用开始
                yield _build_sse_event("tool_start", {
                    "tool_name": tool_name,
                    "arguments": tool_args,
                })

                logger.info(f"执行工具: {tool_name}, 参数: {tool_args}")

                # 执行工具
                try:
                    result = await execute_tool(
                        name=tool_name,
                        arguments=tool_args,
                        user_id=user_id,
                        api_key=api_key,
                        base_url=base_url,
                    )
                except Exception as e:
                    result = f"工具执行异常: {str(e)}"
                    logger.error(f"工具 {tool_name} 执行失败: {e}")

                # 通知前端工具执行完成
                yield _build_sse_event("tool_end", {
                    "tool_name": tool_name,
                    "result": result[:500],  # 前端展示截断
                    "result_full": result,
                })

                # 将工具结果加入消息历史
                messages.append(ToolMessage(
                    content=result,
                    tool_call_id=tool_call_id,
                ))

            # 继续下一轮（第二轮将使用流式输出最终答案）
            continue

        # ========== 第 3 步：无 tool_calls → 流式输出最终答案 ==========
        else:
            content = response.content or ""

            if iteration == 1:
                # 第一轮就无需工具：直接返回了完整内容，模拟流式输出
                # 按字符逐字输出，模拟流式效果
                chunk_size = 3  # 每次输出 3 个字符
                for i in range(0, len(content), chunk_size):
                    chunk = content[i:i + chunk_size]
                    yield _build_sse_event("token", {"content": chunk})
            else:
                # 工具调用后第二轮：使用真正的流式输出获取最终答案
                stream_client = get_qwen_client(streaming=True, **client_kwargs)
                for chunk in stream_client.stream(messages):
                    if chunk.content:
                        yield _build_sse_event("token", {"content": chunk.content})

            # 结束
            yield _build_sse_event("done", {})
            return

    # 超出最大迭代次数
    yield _build_sse_event("error", {
        "message": f"工具调用超过最大轮次限制（{MAX_ITERATIONS}）",
    })
