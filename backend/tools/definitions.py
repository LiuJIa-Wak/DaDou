"""内置工具 — OpenAI Function Calling JSON Schema 定义

前端通过 /api/tools 接口获取此列表，渲染 Agent 编辑页的复选框。
"""

TOOL_DEFINITIONS: list[dict] = [
    # ==================== 写作专用工具 ====================
    {
        "name": "read_chapter",
        "description": (
            "读取当前正在编写的章节完整正文。系统注入的只是去噪压缩版，"
            "当需要核对原文、精读某一段或拿到精确用词时调用本工具。支持 offset 分段读取。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "offset": {
                    "type": "integer",
                    "description": "从第几个字符开始读取，默认 0（从头）",
                },
                "limit": {
                    "type": "integer",
                    "description": "最多读取多少字符，默认 6000",
                },
            },
        },
    },
]


def get_tool_definition(name: str) -> dict | None:
    """按名称获取单个工具定义"""
    for tool in TOOL_DEFINITIONS:
        if tool["name"] == name:
            return tool
    return None


def get_tool_names() -> list[str]:
    """获取所有工具名称列表"""
    return [t["name"] for t in TOOL_DEFINITIONS]
