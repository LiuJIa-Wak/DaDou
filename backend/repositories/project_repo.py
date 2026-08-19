"""小说项目数据访问层"""

from sqlalchemy import select, func, delete as sa_delete
from sqlalchemy.orm import Session

from db.models import (
    Project, Chapter,
    PlotSummary, Character, CharacterRelation, StorySetting,
    WritingSession, WritingMessage,
)


def get_by_id(db: Session, project_id: str, user_id: str) -> Project | None:
    return db.execute(
        select(Project).where(Project.id == project_id, Project.user_id == user_id)
    ).scalar_one_or_none()


def list_by_user(db: Session, user_id: str) -> list[Project]:
    return (
        db.execute(
            select(Project)
            .where(Project.user_id == user_id)
            .order_by(Project.updated_at.desc())
        )
        .scalars()
        .all()
    )


def create(
    db: Session,
    user_id: str,
    title: str,
    genre: str | None = None,
    synopsis: str | None = None,
    word_count_target: int = 0,
) -> Project:
    project = Project(
        user_id=user_id,
        title=title,
        genre=genre,
        synopsis=synopsis,
        word_count_target=word_count_target,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


def update(db: Session, project: Project, **kwargs) -> Project:
    for key, value in kwargs.items():
        if value is not None:
            setattr(project, key, value)
    db.commit()
    db.refresh(project)
    return project


def delete(db: Session, project: Project) -> None:
    """删除项目及其全部关联数据"""
    project_id = project.id

    # 1. 该项目的写作消息（通过 session 间接关联，需子查询）
    session_ids = select(WritingSession.id).where(WritingSession.project_id == project_id)
    db.execute(sa_delete(WritingMessage).where(WritingMessage.session_id.in_(session_ids)))

    # 2. 该项目的写作会话
    db.execute(sa_delete(WritingSession).where(WritingSession.project_id == project_id))

    # 3. 章节、剧情摘要、长期记忆设定（人物 / 关系 / 设定）
    db.execute(sa_delete(Chapter).where(Chapter.project_id == project_id))
    db.execute(sa_delete(PlotSummary).where(PlotSummary.project_id == project_id))
    db.execute(sa_delete(Character).where(Character.project_id == project_id))
    db.execute(sa_delete(CharacterRelation).where(CharacterRelation.project_id == project_id))
    db.execute(sa_delete(StorySetting).where(StorySetting.project_id == project_id))

    # 4. 项目本体
    db.execute(sa_delete(Project).where(Project.id == project_id))
    db.commit()



def get_stats(db: Session, project_id: str) -> tuple[int, int]:
    """返回 (chapter_count, total_words)"""
    result = db.execute(
        select(
            func.count(Chapter.id),
            func.coalesce(func.sum(Chapter.word_count), 0),
        ).where(Chapter.project_id == project_id)
    ).one()
    return result[0], result[1]
