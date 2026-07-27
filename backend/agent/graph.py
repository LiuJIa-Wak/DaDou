"""LangGraph ReAct Agent — 用 StateGraph 替代手写 while 循环

核心概念:
  StateGraph  — 定义节点和边的状态图
  Node        — 处理单元（agent 推理 / 工具执行）
  Conditional Edge — 根据状态决定下一步（有 tool_calls → 执行工具 / 无 → 结束）
  add_messages — Reducer，自动追加消息到历史列表

图结构:
  [agent] ──(有tool_calls)──▶ [tools] ──▶ [agent]  (循环)
     │                            │
     └──(无tool_calls)──▶ END     └──(超限)──▶ END
"""

from langgraph.graph import StateGraph, END
from langgraph.graph.message import add_messages
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from typing_extensions import TypedDict
from typing import Annotated

from core.logger import logger
from tools.registry import execute_tool

MAX_ITERATIONS = 5


# ============================================================
# State 定义 — 图中流转的数据结构
# ============================================================
class AgentState(TypedDict):
    """Agent 状态

    messages 使用 add_messages reducer，每次节点返回的新消息会
    自动追加到历史末尾，而不是覆盖。
    """
    messages: Annotated[list[BaseMessage], add_messages]
    iteration: int


# ============================================================
# Node: agent — 调用 LLM 推理
# ============================================================
def _make_agent_node(llm, tools: list[dict]):
    """创建 agent 节点（闭包注入 LLM 和工具列表）"""

    def agent_node(state: AgentState) -> dict:
        iteration = state.get("iteration", 0) + 1
        logger.debug(f"Agent Node 第 {iteration} 轮, 消息数: {len(state['messages'])}")

        invoke_kwargs = {}
        if tools:
            invoke_kwargs["tools"] = tools
            invoke_kwargs["tool_choice"] = "auto"

        response: AIMessage = llm.invoke(state["messages"], **invoke_kwargs)

        return {
            "messages": [response],
            "iteration": iteration,
        }

    return agent_node


# ============================================================
# Node: tools — 执行工具调用
# ============================================================
def _make_tools_node(user_id: str, api_key: str | None, base_url: str | None):
    """创建工具执行节点（闭包注入用户上下文）"""

    async def tools_node(state: AgentState) -> dict:
        last_msg = state["messages"][-1]
        if not isinstance(last_msg, AIMessage) or not last_msg.tool_calls:
            return {"messages": []}

        results: list[ToolMessage] = []

        for tc in last_msg.tool_calls:
            tool_name = tc.get("name", "unknown")
            tool_args = tc.get("args", {})
            tool_call_id = tc.get("id", "")

            logger.info(f"执行工具: {tool_name}, 参数: {tool_args}")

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

            # 将 tool_name 存入 name 字段，方便外层读取并生成 SSE 事件
            results.append(ToolMessage(
                content=result,
                tool_call_id=tool_call_id,
                name=tool_name,
            ))

        return {"messages": results}

    return tools_node


# ============================================================
# Conditional Edge: 决定下一步
# ============================================================
def _route_agent(state: AgentState) -> str:
    """agent 节点后的路由判断

    有 tool_calls 且未超限 → 执行工具
    无 tool_calls → 结束（外层做流式输出）
    超限 → 结束（外层发 error）
    """
    last_msg = state["messages"][-1]
    iteration = state.get("iteration", 0)

    if isinstance(last_msg, AIMessage) and last_msg.tool_calls:
        if iteration >= MAX_ITERATIONS:
            logger.warning(f"工具调用超过最大轮次限制（{MAX_ITERATIONS}）")
            return "error"
        return "tools"

    return "end"


# ============================================================
# 构建 Graph
# ============================================================
def build_react_graph(
    llm,
    tools: list[dict],
    user_id: str,
    api_key: str | None = None,
    base_url: str | None = None,
):
    """构建 ReAct Agent 的 StateGraph

    Args:
        llm: LangChain ChatOpenAI 实例（非流式）
        tools: Function Calling 格式的工具列表
        user_id: 当前用户 ID
        api_key: 用户自定义 API Key
        base_url: 用户自定义 Base URL

    Returns:
        编译后的 Graph（Runnable）
    """
    workflow = StateGraph(AgentState)

    # 注册节点
    workflow.add_node("agent", _make_agent_node(llm, tools))
    workflow.add_node("tools", _make_tools_node(user_id, api_key, base_url))

    # 入口
    workflow.set_entry_point("agent")

    # 条件边: agent → tools / end / error
    workflow.add_conditional_edges("agent", _route_agent, {
        "tools": "tools",
        "end": END,
        "error": END,
    })

    # 普通边: tools → agent（循环回去继续推理）
    workflow.add_edge("tools", "agent")

    return workflow.compile()
