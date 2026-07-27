"""8 个内置工具的 OpenAI Function Calling JSON Schema 定义

前端通过 /api/tools 接口获取此列表，渲染 Agent 编辑页的复选框。
"""

TOOL_DEFINITIONS: list[dict] = [
    {
        "name": "document_reader",
        "description": "读取用户上传的本地 txt/md 文件内容。仅限用户上传目录下的文件，禁止读取系统文件。",
        "parameters": {
            "type": "object",
            "properties": {
                "file_path": {
                    "type": "string",
                    "description": "要读取的文件名或相对路径，如 'novel.txt' 或 'notes/readme.md'",
                }
            },
            "required": ["file_path"],
        },
    },
    {
        "name": "text_summarizer",
        "description": "接收长文本，调用大模型生成精简摘要。适用于快速提炼文档核心内容。",
        "parameters": {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "需要生成摘要的长文本内容",
                }
            },
            "required": ["text"],
        },
    },
    {
        "name": "keyword_extractor",
        "description": "从文本中提取核心关键词，返回关键词列表。适用于标签生成、内容索引。",
        "parameters": {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "需要提取关键词的文本内容",
                },
                "top_k": {
                    "type": "integer",
                    "description": "提取关键词数量，默认 10",
                    "default": 10,
                },
            },
            "required": ["text"],
        },
    },
    {
        "name": "calculator",
        "description": "安全数学计算器，使用 AST 安全解析数学表达式，支持四则运算、幂运算、括号。禁止执行任意代码。",
        "parameters": {
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "数学表达式，如 '2 + 3 * (4 - 1) ** 2'",
                }
            },
            "required": ["expression"],
        },
    },
    {
        "name": "text_translate",
        "description": "文本翻译工具，将输入文本翻译为目标语言。",
        "parameters": {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "需要翻译的文本",
                },
                "target_language": {
                    "type": "string",
                    "description": "目标语言，如 '英文'、'中文'、'日文'、'法文' 等",
                },
            },
            "required": ["text", "target_language"],
        },
    },
    {
        "name": "outline_generator",
        "description": "大纲生成工具，根据输入的文本或主题，生成结构化的内容大纲。",
        "parameters": {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "需要生成大纲的文本或主题描述",
                }
            },
            "required": ["text"],
        },
    },
    {
        "name": "sentiment_analysis",
        "description": "文本情感分析工具，分析输入文本的情感倾向（正面/负面/中性）及强度。",
        "parameters": {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "需要进行情感分析的文本",
                }
            },
            "required": ["text"],
        },
    },
    {
        "name": "text_rewrite",
        "description": "文本改写工具，对输入文本进行润色、优化表达、调整风格。",
        "parameters": {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "需要改写的文本",
                },
                "style": {
                    "type": "string",
                    "description": "改写风格：'正式'、'口语化'、'简洁'、'学术' 等",
                    "enum": ["正式", "口语化", "简洁", "学术", "文学"],
                },
            },
            "required": ["text"],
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
