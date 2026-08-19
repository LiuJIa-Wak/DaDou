"""Agent Loop — 基于 LangGraph StateGraph 的 ReAct 循环

流程:
  1. 格式化消息 + 过滤工具
  2. 无工具 → 直接流式输出
  3. 有工具 → LangGraph 跑 ReAct 循环（非流式）
     ├─ agent 节点: LLM 推理 → 检测 tool_calls
     ├─ tools 节点: 执行工具 → 结果回填
     └─ 循环直到无 tool_calls 或超限
  4. 最终流式调用 LLM 生成回复
"""

import json
from typing import AsyncGenerator

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from sqlalchemy.orm import Session

from agent.graph import MAX_ITERATIONS, build_react_graph
from core.llm_client import get_qwen_client
from tools.definitions import get_tool_definition


def _format_messages(
    system_prompt: str,
    history: list[dict],
    user_message: str,
) -> list:
    """将前端传来的对话历史格式化为 LangChain Message 列表"""
    messages = []

    if system_prompt:
        messages.append(SystemMessage(content=system_prompt))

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

    messages.append(HumanMessage(content=user_message))

    return messages


def _filter_tools(tool_names: list[str] | None) -> list[dict]:
    """根据名称列表过滤工具定义，返回 OpenAI Function Calling 格式"""
    if not tool_names:
        return []

    filtered = []
    for name in tool_names:
        tool_def = get_tool_definition(name)
        if tool_def:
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
    db: Session | None = None,
    project_id: str | None = None,
    chapter_id: str | None = None,
) -> AsyncGenerator[str, None]:
    """Agent Loop 主入口，流式生成 SSE 事件

    使用 LangGraph StateGraph 管理 ReAct 循环:
      - agent 节点负责 LLM 推理和 tool_calls 检测
      - tools 节点负责执行工具调用
      - 条件边根据 tool_calls 决定继续循环还是结束
      - 循环结束后，由本函数做最终流式输出
    """
    messages = _format_messages(system_prompt, history, user_message)
    tools = _filter_tools(tool_names)

    client_kwargs = dict(
        api_key=api_key,
        base_url=base_url,
        model=model,
        temperature=temperature,
    )

    # ================================================================
    # 路径 A: 无工具 → 直接流式输出
    # ================================================================
    if not tools:
        stream_client = get_qwen_client(streaming=True, **client_kwargs)
        for chunk in stream_client.stream(messages):
            if chunk.content:
                yield _build_sse_event("token", {"content": chunk.content})
        yield _build_sse_event("done", {})
        return

    # ================================================================
    # 路径 B: 有工具 → LangGraph ReAct 循环
    # ================================================================
    non_stream_llm = get_qwen_client(streaming=False, **client_kwargs)
    graph = build_react_graph(
        llm=non_stream_llm,
        tools=tools,
        user_id=user_id,
        api_key=api_key,
        base_url=base_url,
        db=db,
        project_id=project_id,
        chapter_id=chapter_id,
    )

    initial_state = {
        "messages": list(messages),
        "iteration": 0,
    }

    # stream_mode="updates" 每次 yield 一个 {node_name: state_update}
    # 同时追踪累积的消息列表用于最终输出
    final_msgs = list(messages)
    async for chunk in graph.astream(initial_state, stream_mode="updates"):
        for node_name, state_update in chunk.items():
            updated_msgs = state_update.get("messages", [])
            final_msgs.extend(updated_msgs)

            if node_name == "agent":
                last_msg = updated_msgs[-1] if updated_msgs else None

                if isinstance(last_msg, AIMessage) and last_msg.tool_calls:
                    # 模型调用工具前的计划文字 → 作为思考过程发出去
                    plan = (last_msg.content or "").strip()
                    if plan:
                        yield _build_sse_event("thinking", {"content": plan})

                    # 通知前端每个工具的开始
                    for tc in last_msg.tool_calls:
                        yield _build_sse_event("tool_start", {
                            "tool_name": tc.get("name", "unknown"),
                            "arguments": tc.get("args", {}),
                        })

            elif node_name == "tools":
                for tm in updated_msgs:
                    if isinstance(tm, ToolMessage):
                        tool_name = getattr(tm, "name", "") or ""
                        result = tm.content or ""
                        # 工具返回结果 → 作为思考过程发出去（截断预览，避免撑爆）
                        preview = result if len(result) <= 300 else result[:300] + "…"
                        yield _build_sse_event("thinking", {
                            "content": f"【{tool_name} 返回】{preview}",
                        })
                        yield _build_sse_event("tool_end", {
                            "tool_name": tool_name,
                            "result": result[:500],
                            "result_full": result,
                        })

    # ================================================================
    # 检查是否超限（最后一次 agent 响应仍有 tool_calls）
    # ================================================================
    last_msg = final_msgs[-1] if final_msgs else None

    if isinstance(last_msg, AIMessage) and last_msg.tool_calls:
        # 超限：最后一条消息仍有 tool_calls 但迭代已达上限
        yield _build_sse_event("error", {
            "message": f"工具调用超过最大轮次限制（{MAX_ITERATIONS}）",
        })
        return

    # ================================================================
    # 最终输出（真流式）
    # ================================================================
    # ReAct 循环里最后一次 agent 响应（无 tool_calls）是非流式生成的候选答案，
    # 不能直接拿来当最终回复（那样只有切块模拟的假流式）。这里把这条候选答案
    # 从历史里移除，再用流式 LLM 基于完整的工具往返历史重新生成最终正文。
    # 注意：这次不传 tools，模型不会再触发工具调用，只会生成纯文本答案。
    answer_msgs = list(final_msgs)
    if isinstance(last_msg, AIMessage) and not last_msg.tool_calls:
        answer_msgs = answer_msgs[:-1]

    stream_client = get_qwen_client(streaming=True, **client_kwargs)
    for chunk in stream_client.stream(answer_msgs):
        if chunk.content:
            yield _build_sse_event("token", {"content": chunk.content})

    yield _build_sse_event("done", {})
