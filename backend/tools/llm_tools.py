"""基于 LLM 的工具实现 — 摘要、关键词、翻译、大纲、情感、改写"""

from langchain_core.messages import HumanMessage, SystemMessage

from core.llm_client import get_qwen_client


def _llm_call(system_prompt: str, user_text: str, api_key: str | None = None, base_url: str | None = None) -> str:
    """通用 LLM 同步调用（非流式），用于工具执行"""
    client = get_qwen_client(api_key=api_key, base_url=base_url, streaming=False)
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_text),
    ]
    response = client.invoke(messages)
    return response.content


# ==================== 文本摘要 ====================

SUMMARY_PROMPT = """你是一个专业的文本摘要助手。请对用户提供的文本生成精炼摘要，要求：
1. 保留核心信息和关键观点
2. 语言简洁清晰
3. 摘要长度控制在原文的 20%-30%
4. 使用中文输出摘要"""


def text_summarize(text: str, api_key: str | None = None, base_url: str | None = None) -> str:
    return _llm_call(SUMMARY_PROMPT, text, api_key=api_key, base_url=base_url)


# ==================== 关键词提取 ====================

KEYWORD_PROMPT = """你是一个关键词提取专家。请从用户提供的文本中提取核心关键词，要求：
1. 提取最有代表性和区分度的关键词
2. 关键词以 JSON 数组格式返回，如 ["关键词1", "关键词2", ...]
3. 只返回 JSON 数组，不要包含其他文字"""


def keyword_extract(text: str, top_k: int = 10, api_key: str | None = None, base_url: str | None = None) -> str:
    prompt = KEYWORD_PROMPT + f"\n请提取 {top_k} 个关键词。"
    return _llm_call(prompt, text, api_key=api_key, base_url=base_url)


# ==================== 文本翻译 ====================

TRANSLATE_PROMPT = """你是一个专业翻译助手。请将用户提供的文本翻译为目标语言，要求：
1. 翻译准确、流畅、自然
2. 保留原文的语气和风格
3. 只返回翻译结果，不要包含其他文字"""


def text_translate(text: str, target_language: str, api_key: str | None = None, base_url: str | None = None) -> str:
    prompt = TRANSLATE_PROMPT + f"\n目标语言：{target_language}"
    return _llm_call(prompt, text, api_key=api_key, base_url=base_url)


# ==================== 大纲生成 ====================

OUTLINE_PROMPT = """你是一个专业的内容大纲生成器。请根据用户提供的文本或主题，生成结构化的内容大纲，要求：
1. 使用层级编号（1. / 1.1 / 1.1.1）
2. 逻辑清晰、层次分明
3. 每个层级节点有简洁明确的标题
4. 覆盖全面，不遗漏重要内容"""


def outline_generate(text: str, api_key: str | None = None, base_url: str | None = None) -> str:
    return _llm_call(OUTLINE_PROMPT, text, api_key=api_key, base_url=base_url)


# ==================== 情感分析 ====================

SENTIMENT_PROMPT = """你是一个情感分析专家。请分析用户提供的文本的情感倾向，要求：
1. 判断情感类型：正面 / 负面 / 中性
2. 评估情感强度：1-10（1最弱，10最强）
3. 简要说明分析依据
4. 以 JSON 格式返回：{"sentiment": "正面|负面|中性", "intensity": 数字, "reason": "分析依据"}"""


def sentiment_analyze(text: str, api_key: str | None = None, base_url: str | None = None) -> str:
    return _llm_call(SENTIMENT_PROMPT, text, api_key=api_key, base_url=base_url)


# ==================== 文本改写 ====================

REWRITE_PROMPT = """你是一个专业的文本改写助手。请根据用户指定的风格对文本进行改写润色，要求：
1. 保持原意不变
2. 语言流畅自然
3. 符合指定的风格要求
4. 只返回改写后的文本，不要包含其他文字"""


def text_rewrite(text: str, style: str | None = None, api_key: str | None = None, base_url: str | None = None) -> str:
    prompt = REWRITE_PROMPT
    if style:
        prompt += f"\n改写风格：{style}"
    return _llm_call(prompt, text, api_key=api_key, base_url=base_url)
