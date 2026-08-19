"""章节数据访问层"""

from sqlalchemy import func, select, update as sa_update
from sqlalchemy.orm import Session

from db.models import Chapter


def get_by_id(db: Session, chapter_id: str, project_id: str) -> Chapter | None:
    return db.execute(
        select(Chapter).where(Chapter.id == chapter_id, Chapter.project_id == project_id)
    ).scalar_one_or_none()


def list_by_project(db: Session, project_id: str) -> list[Chapter]:
    return (
        db.execute(
            select(Chapter)
            .where(Chapter.project_id == project_id)
            .order_by(Chapter.sort_order.asc())
        )
        .scalars()
        .all()
    )


def create(db: Session, project_id: str, title: str) -> Chapter:
    # 自动分配 sort_order
    max_order = db.execute(
        select(func.coalesce(func.max(Chapter.sort_order), -1))
        .where(Chapter.project_id == project_id)
    ).scalar()
    chapter = Chapter(
        project_id=project_id,
        title=title,
        sort_order=max_order + 1,
    )
    db.add(chapter)
    db.commit()
    db.refresh(chapter)
    return chapter


def update(db: Session, chapter: Chapter, **kwargs) -> Chapter:
    for key, value in kwargs.items():
        if value is not None:
            setattr(chapter, key, value)
    db.commit()
    db.refresh(chapter)
    return chapter


def delete(db: Session, chapter: Chapter) -> None:
    db.delete(chapter)
    db.commit()


def reorder(db: Session, project_id: str, ordered_ids: list[str]) -> list[Chapter]:
    """批量更新 sort_order，按 ordered_ids 的顺序分配 0, 1, 2..."""
    db.execute(
        sa_update(Chapter)
        .where(Chapter.project_id == project_id)
        .values(sort_order=9999)  # 先置为临时值，防止唯一约束冲突
    )
    for idx, ch_id in enumerate(ordered_ids):
        db.execute(
            sa_update(Chapter)
            .where(Chapter.id == ch_id, Chapter.project_id == project_id)
            .values(sort_order=idx)
        )
    db.commit()
    return list_by_project(db, project_id)
