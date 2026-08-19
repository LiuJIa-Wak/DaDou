"""会话滚动压缩服务 — 对话累计超阈值时把更早对话压缩成单一摘要

每轮对话结束后（后台线程）统计会话总字数，超过阈值时把「最新一轮之前」
的更早对话压缩成一个 ≤500 字的滚动摘要，保留最新一轮原文；续聊时注入。
"""

from langchain_core.messages import HumanMessage, SystemMessage

from core.llm_client import get_qwen_client
from core.logger import logger
from db.database import SessionLocal
from db.models import WritingMessage, WritingSession
from repositories import session_repo
from core.utils import count_words

# 会话总字数超过此阈值才触发滚动压缩
COMPRESS_THRESHOLD_CHARS = 4000
# 滚动摘要最大长度（字）
SUMMARY_MAX_CHARS = 500


COMPRESS_SUMMARY_PROMPT = """你是小说创作记录助手。请把下面这段写作对话的「早期对话」压缩成一份连贯的创作摘要，供后续写作时回顾。

## 要求
- 只保留对后续创作有价值的信息：已确定的情节决策、人物特征与关系、世界观规则、重要的创作方向
- 删除寒暄、客套、重复表述和无实质内容
- 用简洁的叙事性文字组织，不要用列表堆砌
- 总长度控制在 {max_chars} 字以内
- 只输出摘要正文，不要任何标题、解释或前缀"""


def compress_session_rolling(
    session_id: str,
    api_key: str | None = None,
    base_url: str | None = None,
) -> None:
    """后台滚动压缩：统计会话总字数，超阈值时压缩「最新一轮之前」的旧对话。

    自建独立 SessionLocal（后台线程无请求上下文），失败仅记日志、不更新
    摘要与边界，下次触发时重试。
    """
    db = SessionLocal()
    try:
        sess = db.get(WritingSession, session_id)
        if not sess:
            return

        messages = session_repo.list_messages_by_session(db, session_id)
        conv = [m for m in messages if m.role in ("user", "assistant")]
        if not conv:
            return

        # 1. 总字数统计（中文按字、英文按词）
        total = sum(count_words(m.content or "") for m in conv)
        if total <= COMPRESS_THRESHOLD_CHARS:
            return

        # 2. 最新一轮边界 = 最后一条 user 消息
        last_user_idx = None
        for i in range(len(conv) - 1, -1, -1):
            if conv[i].role == "user":
                last_user_idx = i
                break
        if last_user_idx is None or last_user_idx == 0:
            return  # 没有更早内容（尚未形成第二轮）

        older = conv[:last_user_idx]
        if not older:
            return

        # 3. 增量：只取边界之后新增的旧消息，避免重复压缩全量旧对话
        new_older = older
        upto_id = sess.rolling_summary_upto_id
        if upto_id:
            for i, m in enumerate(older):
                if m.id == upto_id:
                    new_older = older[i + 1:]
                    break
        if not new_older:
            return  # 无新增旧消息，无需重压

        transcript = _build_transcript(new_older)
        if not transcript.strip():
            return

        # 4. LLM 压缩：旧摘要 + 新增旧对话 → 新摘要
        new_summary = _call_compress_llm(
            prev_summary=sess.rolling_summary,
            transcript=transcript,
            api_key=api_key,
            base_url=base_url,
        )
        if new_summary is None:
            return

        # 5. 落库（摘要 + 增量边界一起更新）
        sess.rolling_summary = new_summary
        sess.rolling_summary_upto_id = older[-1].id
        db.commit()
        logger.info(f"会话滚动压缩完成: {session_id}，摘要 {len(new_summary)} 字")
    except Exception as e:
        logger.warning(f"会话滚动压缩失败: {e}")
    finally:
        db.close()


def format_summary_injection(summary: str | None) -> str:
    """格式化滚动摘要为 system_prompt 注入文本"""
    if not summary:
        return ""
    return f"## 📌 早前对话摘要\n{summary}"


def _call_compress_llm(
    prev_summary: str | None,
    transcript: str,
    api_key: str | None,
    base_url: str | None,
) -> str | None:
    """LLM 压缩：旧摘要 + 新增旧对话 → 新摘要（≤ SUMMARY_MAX_CHARS）"""
    client = get_qwen_client(
        api_key=api_key, base_url=base_url,
        streaming=False, temperature=0.3,
    )

    user_text = _build_compress_input(prev_summary, transcript)
    try:
        response = client.invoke([
            SystemMessage(content="你是专业的创作记录助手，只输出摘要正文。"),
            HumanMessage(content=user_text),
        ])
    except Exception as e:
        logger.warning(f"滚动压缩 LLM 调用失败: {e}")
        return None

    result = (response.content or "").strip()
    if not result:
        return None
    # 兜底截断到上限（LLM 偶发超长）
    if len(result) > SUMMARY_MAX_CHARS:
        result = result[:SUMMARY_MAX_CHARS]
    return result


def _build_compress_input(prev_summary: str | None, transcript: str) -> str:
    """拼 LLM 输入：上一版摘要作为前置语境 + 新增旧对话"""
    parts = [COMPRESS_SUMMARY_PROMPT.format(max_chars=SUMMARY_MAX_CHARS)]
    if prev_summary:
        parts.append(f"## 已有的早前摘要（在此基础上合并）\n{prev_summary}")
    parts.append(f"## 新增的早期对话\n{transcript}")
    return "\n\n".join(parts)


def _build_transcript(messages: list[WritingMessage], max_messages: int = 80) -> str:
    """消息列表 → 对话文本（跳过 tool，每条截 500 字）"""
    subset = messages[-max_messages:]
    lines = []
    for m in subset:
        if m.role == "tool":
            continue
        role = "用户" if m.role == "user" else "AI"
        content = m.content[:500] if m.content else ""
        lines.append(f"{role}: {content}")
    return "\n".join(lines)
