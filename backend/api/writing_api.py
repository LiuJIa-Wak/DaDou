"""SSE 流式写作对话接口路由"""

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from api.dependencies import get_current_user
from core.config import settings
from core.encryption import decrypt_api_key
from core.logger import logger
from db.database import get_db
from db.models import User, WritingSession
from repositories import chapter_repo, project_repo, session_repo
from schemas.writing import (
    WritingMessageResponse,
    WritingSessionResponse,
    WritingStreamRequest,
)
from services.writing_flow import build_full_system_prompt, stream_agent_response
from tools.definitions import get_tool_names

# ================================================================
# 历史消息注入上限 — 滞后压缩：保留最近一轮原文，其余历史仅取少量
# ================================================================
HISTORY_MAX_MESSAGES = 2    # 最多注入最近 N 条消息（保留紧邻上一轮原文）
HISTORY_MAX_CHARS = 6000    # 注入历史的总字符预算（超过则丢最旧的消息）


def _build_history(db_messages: list) -> tuple[list[dict], int]:
    """把 DB 消息转成注入 LLM 的历史，按「字符预算 + 条数上限」做滑动窗口。

    从最新一条往前取，直到超出预算或上限；最后按时间正序返回。
    至少保留最新一条，保证紧邻上文不丢。
    """
    if not db_messages:
        return [], 0

    selected: list[dict] = []
    total_chars = 0
    for m in reversed(db_messages):
        if len(selected) >= HISTORY_MAX_MESSAGES:
            break
        content = m.content or ""
        total_chars += len(content)
        selected.append({"role": m.role, "content": content})
        if total_chars >= HISTORY_MAX_CHARS:
            break

    selected.reverse()
    return selected, total_chars


router = APIRouter(prefix="/api/writing", tags=["writing"])


@router.post("/stream")
async def writing_stream(
    body: WritingStreamRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """SSE 流式写作对话接口

    接收用户消息，注入项目信息 + 设定 + 章节上下文 + 记忆 + 相关章节RAG，
    通过 Agent Loop 进行工具调用和流式回复。
    """
    # ========== 1. 加载项目 ==========
    project = project_repo.get_by_id(db, body.project_id, current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    # ========== 2. 加载章节（可选）==========
    chapter = None
    if body.chapter_id:
        chapter = chapter_repo.get_by_id(db, body.chapter_id, body.project_id)

    # ========== 3. 获取或创建写作会话 + 历史 ==========
    session_id = body.session_id
    history = body.history

    if session_id:
        sess = session_repo.get_session_by_id(db, session_id, current_user.id)
        if not sess:
            raise HTTPException(status_code=404, detail="写作会话不存在")

        if not history:
            db_messages = session_repo.list_messages_by_session(db, session_id)
            history, history_chars = _build_history(db_messages)
            if history:
                logger.info(
                    f"自动加载写作历史: 共 {len(db_messages)} 条，"
                    f"注入最近 {len(history)} 条（{history_chars} 字）"
                )
    else:
        sess = session_repo.create_session(
            db,
            user_id=current_user.id,
            project_id=body.project_id,
            title=body.message[:50] if body.message else "新对话",
        )
        session_id = sess.id

    # ========== 4. 组装完整系统提示词（基础上下文 + 三层记忆 + 章节 RAG）==========
    system_prompt = build_full_system_prompt(
        project=project,
        chapter=chapter,
        session=sess,
        user_message=body.message,
        db=db,
    )

    # ========== 打印最终构建的完整 System Prompt ==========
    logger.info("=" * 70)
    logger.info(f"最终 System Prompt（共 {len(system_prompt)} 字符）")
    logger.info("=" * 70)
    logger.info(system_prompt)
    logger.info("=" * 70)

    # 保存用户消息
    session_repo.create_message(db, session_id, role="user", content=body.message)

    # LLM 凭证
    api_key = decrypt_api_key(current_user.api_key) if current_user.api_key else None
    base_url = current_user.api_base_url or None

    return StreamingResponse(
        stream_agent_response(
            system_prompt=system_prompt,
            user_message=body.message,
            history=history,
            tool_names=get_tool_names(),
            user_id=current_user.id,
            api_key=api_key,
            base_url=base_url,
            model=settings.QWEN_MODEL,
            db=db,
            project_id=body.project_id,
            chapter_id=body.chapter_id,
            session_id=session_id,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ================================================================
# 写作会话管理
# ================================================================

@router.get(
    "/projects/{project_id}/sessions",
    response_model=list[WritingSessionResponse],
)
def list_sessions(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取写作会话列表"""
    project = project_repo.get_by_id(db, project_id, current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    sessions = session_repo.list_sessions_by_project(db, project_id, current_user.id)
    return [_session_to_response(s) for s in sessions]


@router.get(
    "/sessions/{session_id}/messages",
    response_model=list[WritingMessageResponse],
)
def get_messages(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取写作会话的历史消息"""
    sess = session_repo.get_session_by_id(db, session_id, current_user.id)
    if not sess:
        raise HTTPException(status_code=404, detail="写作会话不存在")
    messages = session_repo.list_messages_by_session(db, session_id)
    return [
        WritingMessageResponse(
            id=m.id,
            session_id=m.session_id,
            role=m.role,
            content=m.content,
            tool_name=m.tool_name,
            thinking=m.thinking,
            created_at=m.created_at.isoformat() if m.created_at else "",
        )
        for m in messages
    ]


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """删除写作会话及其消息"""
    sess = session_repo.get_session_by_id(db, session_id, current_user.id)
    if not sess:
        raise HTTPException(status_code=404, detail="写作会话不存在")
    session_repo.delete_session(db, sess)


def _session_to_response(s: WritingSession) -> WritingSessionResponse:
    return WritingSessionResponse(
        id=s.id,
        project_id=s.project_id,
        title=s.title,
        created_at=s.created_at.isoformat() if s.created_at else "",
    )
