"""通用工具函数 — 与具体业务无关的小工具"""

import re


def count_words(text: str) -> int:
    """字数统计：中文字符 + 英文单词"""
    chinese = len(re.findall(r'[一-鿿]', text))
    english = len(re.findall(r'[a-zA-Z]+', text))
    return chinese + english
