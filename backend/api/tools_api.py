"""工具列表接口 — 前端 Agent 编辑页复选框渲染"""

from fastapi import APIRouter

from tools.definitions import TOOL_DEFINITIONS

router = APIRouter(prefix="/api/tools", tags=["tools"])


@router.get("")
def list_tools():
    """获取全部 8 个内置工具的 JSON Schema 定义列表

    前端 Agent 编辑页通过此接口渲染工具复选框。
    """
    return {"tools": TOOL_DEFINITIONS}
