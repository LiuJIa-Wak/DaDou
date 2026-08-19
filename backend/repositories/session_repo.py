"""写作会话 & 消息数据访问层"""

from sqlalchemy import select, delete as sa_delete
from sqlalchemy.orm import Session

from db.models import WritingSession, WritingMessage


# ============================================================
# WritingSession
# ============================================================

def get_session_by_id(db: Session, session_id: str, user_id: str) -> WritingSession | None:
    return db.execute(
        select(WritingSession).where(
            WritingSession.id == session_id, WritingSession.user_id == user_id
        )
    ).scalar_one_or_none()


def list_sessions_by_project(db: Session, project_id: str, user_id: str) -> list[WritingSession]:
    return (
        db.execute(
            select(WritingSession)
            .where(
                WritingSession.project_id == project_id,
                WritingSession.user_id == user_id,
            )
            .order_by(WritingSession.created_at.desc())
        )
        .scalars()
        .all()
    )


def create_session(
    db: Session,
    user_id: str,
    project_id: str,
    title: str = "新对话",
) -> WritingSession:
    session = WritingSession(
        user_id=user_id,
        project_id=project_id,
        title=title,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def delete_session(db: Session, session: WritingSession) -> None:
    # 先删消息，再删会话
    db.execute(
        sa_delete(WritingMessage).where(WritingMessage.session_id == session.id)
    )
    db.delete(session)
    db.commit()


# ============================================================
# WritingMessage
# ============================================================

def list_messages_by_session(db: Session, session_id: str) -> list[WritingMessage]:
    return (
        db.execute(
            select(WritingMessage)
            .where(WritingMessage.session_id == session_id)
            .order_by(WritingMessage.created_at.asc())
        )
        .scalars()
        .all()
    )


def create_message(
    db: Session,
    session_id: str,
    role: str,
    content: str,
    tool_name: str | None = None,
    thinking: str | None = None,
) -> WritingMessage:
    msg = WritingMessage(
        session_id=session_id,
        role=role,
        content=content,
        tool_name=tool_name,
        thinking=thinking,
    )
    db.add(msg)
    db.commit()
    return msg
