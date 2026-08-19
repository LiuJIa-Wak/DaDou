"""工具注册中心 — 统一的工具执行调度器

Agent Loop 通过 execute_tool(name, args) 调用工具，不关心内部实现。
"""

from sqlalchemy.orm import Session

from tools.chapter_tools import read_chapter


async def execute_tool(
    name: str,          # 工具名称
    arguments: dict,    # LLM 解析出的工具参数
    user_id: str,
    api_key: str | None = None,
    base_url: str | None = None,
    db: Session | None = None,
    project_id: str | None = None,
    chapter_id: str | None = None,
) -> str:
    """统一的工具执行入口

    Args:
        name: 工具名称
        arguments: LLM 解析出的工具参数
        user_id: 当前用户 ID（保留兼容）
        api_key: 用户自定义 LLM API Key
        base_url: 用户自定义 LLM Base URL

    Returns:
        工具执行结果字符串
    """
    if name == "read_chapter":
        return read_chapter(
            db=db,
            project_id=project_id,
            chapter_id=chapter_id,
            offset=arguments.get("offset", 0),
            limit=arguments.get("limit", 6000),
        )

    else:
        return f"错误：未知工具 '{name}'"


# 导出给 API 接口
__all__ = ["execute_tool"]
