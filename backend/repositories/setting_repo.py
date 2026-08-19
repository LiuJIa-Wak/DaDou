"""小说设定数据访问层"""

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from db.models import NovelSetting


def get_by_id(db: Session, setting_id: str, project_id: str) -> NovelSetting | None:
    return db.execute(
        select(NovelSetting).where(
            NovelSetting.id == setting_id, NovelSetting.project_id == project_id
        )
    ).scalar_one_or_none()


def list_by_project(db: Session, project_id: str) -> list[NovelSetting]:
    return (
        db.execute(
            select(NovelSetting)
            .where(NovelSetting.project_id == project_id)
            .order_by(NovelSetting.category.asc(), NovelSetting.sort_order.asc())
        )
        .scalars()
        .all()
    )


def create(
    db: Session,
    project_id: str,
    category: str,
    name: str,
    content: str,
) -> NovelSetting:
    max_order = db.execute(
        select(func.coalesce(func.max(NovelSetting.sort_order), -1))
        .where(NovelSetting.project_id == project_id, NovelSetting.category == category)
    ).scalar()
    setting = NovelSetting(
        project_id=project_id,
        category=category,
        name=name,
        content=content,
        sort_order=max_order + 1,
    )
    db.add(setting)
    db.commit()
    db.refresh(setting)
    return setting


def update(db: Session, setting: NovelSetting, **kwargs) -> NovelSetting:
    for key, value in kwargs.items():
        if value is not None:
            setattr(setting, key, value)
    db.commit()
    db.refresh(setting)
    return setting


def delete(db: Session, setting: NovelSetting) -> None:
    db.delete(setting)
    db.commit()
