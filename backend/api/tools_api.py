"""工具列表接口"""

from fastapi import APIRouter

from tools.definitions import TOOL_DEFINITIONS

router = APIRouter(prefix="/api/tools", tags=["tools"])


@router.get("")
def list_tools():
    """获取全部内置工具的 JSON Schema 定义列表"""
    return {"tools": TOOL_DEFINITIONS}
