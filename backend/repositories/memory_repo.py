"""三层记忆数据访问层 — 中期剧情摘要 + 长期记忆（人物/关系/设定）"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from db.models import Character, CharacterRelation, PlotSummary, StorySetting


# ============================================================
# PlotSummary（中期记忆 — 滚动剧情摘要）
# ============================================================

def get_plot_summary(db: Session, project_id: str) -> PlotSummary | None:
    return db.execute(
        select(PlotSummary).where(PlotSummary.project_id == project_id)
    ).scalar_one_or_none()


def upsert_plot_summary(db: Session, project_id: str, content: str) -> PlotSummary:
    summary = get_plot_summary(db, project_id)
    if summary is None:
        summary = PlotSummary(project_id=project_id, content=content)
        db.add(summary)
    else:
        summary.content = content
    db.commit()
    db.refresh(summary)
    return summary


# ============================================================
# Character（长期记忆 — 人物，关系图节点）
# ============================================================

def list_characters(db: Session, project_id: str) -> list[Character]:
    return (
        db.execute(
            select(Character)
            .where(Character.project_id == project_id)
            .order_by(Character.updated_at.desc())
        )
        .scalars()
        .all()
    )


def get_character_by_id(db: Session, character_id: str, project_id: str) -> Character | None:
    return db.execute(
        select(Character).where(
            Character.id == character_id, Character.project_id == project_id
        )
    ).scalar_one_or_none()


def get_character_by_name(db: Session, project_id: str, name: str) -> Character | None:
    return db.execute(
        select(Character).where(
            Character.project_id == project_id, Character.name == name
        )
    ).scalar_one_or_none()


def create_character(db: Session, project_id: str, name: str, description: str) -> Character:
    character = Character(project_id=project_id, name=name, description=description)
    db.add(character)
    db.commit()
    db.refresh(character)
    return character


def update_character(db: Session, character: Character, description: str) -> Character:
    character.description = description
    db.commit()
    db.refresh(character)
    return character


def delete_character(db: Session, character: Character) -> None:
    db.delete(character)
    db.commit()


# ============================================================
# CharacterRelation（长期记忆 — 人物关系，关系图边）
# ============================================================

def list_relations(db: Session, project_id: str) -> list[CharacterRelation]:
    return (
        db.execute(
            select(CharacterRelation)
            .where(CharacterRelation.project_id == project_id)
            .order_by(CharacterRelation.updated_at.desc())
        )
        .scalars()
        .all()
    )


def get_relation_by_id(db: Session, relation_id: str, project_id: str) -> CharacterRelation | None:
    return db.execute(
        select(CharacterRelation).where(
            CharacterRelation.id == relation_id, CharacterRelation.project_id == project_id
        )
    ).scalar_one_or_none()


def get_relation_by_triple(
    db: Session, project_id: str, source_name: str, target_name: str
) -> CharacterRelation | None:
    """按 (source, target) 去重（关系方向归一：双向只保留一条）"""
    return db.execute(
        select(CharacterRelation).where(
            CharacterRelation.project_id == project_id,
            (
                (CharacterRelation.source_name == source_name)
                & (CharacterRelation.target_name == target_name)
            )
            | (
                (CharacterRelation.source_name == target_name)
                & (CharacterRelation.target_name == source_name)
            ),
        )
    ).scalar_one_or_none()


def create_relation(
    db: Session,
    project_id: str,
    source_name: str,
    target_name: str,
    relation: str,
    description: str,
) -> CharacterRelation:
    rel = CharacterRelation(
        project_id=project_id,
        source_name=source_name,
        target_name=target_name,
        relation=relation,
        description=description,
    )
    db.add(rel)
    db.commit()
    db.refresh(rel)
    return rel


def update_relation(db: Session, rel: CharacterRelation, relation: str, description: str) -> CharacterRelation:
    rel.relation = relation
    rel.description = description
    db.commit()
    db.refresh(rel)
    return rel


def delete_relation(db: Session, rel: CharacterRelation) -> None:
    db.delete(rel)
    db.commit()


# ============================================================
# StorySetting（长期记忆 — 小说设定 / 机制 / 背景）
# ============================================================

def list_story_settings(db: Session, project_id: str) -> list[StorySetting]:
    return (
        db.execute(
            select(StorySetting)
            .where(StorySetting.project_id == project_id)
            .order_by(StorySetting.category.asc(), StorySetting.updated_at.desc())
        )
        .scalars()
        .all()
    )


def get_story_setting_by_id(db: Session, setting_id: str, project_id: str) -> StorySetting | None:
    return db.execute(
        select(StorySetting).where(
            StorySetting.id == setting_id, StorySetting.project_id == project_id
        )
    ).scalar_one_or_none()


def get_story_setting_by_name(db: Session, project_id: str, name: str) -> StorySetting | None:
    return db.execute(
        select(StorySetting).where(
            StorySetting.project_id == project_id, StorySetting.name == name
        )
    ).scalar_one_or_none()


def create_story_setting(
    db: Session, project_id: str, category: str, name: str, content: str
) -> StorySetting:
    setting = StorySetting(
        project_id=project_id, category=category, name=name, content=content
    )
    db.add(setting)
    db.commit()
    db.refresh(setting)
    return setting


def update_story_setting(db: Session, setting: StorySetting, content: str) -> StorySetting:
    setting.content = content
    db.commit()
    db.refresh(setting)
    return setting


def delete_story_setting(db: Session, setting: StorySetting) -> None:
    db.delete(setting)
    db.commit()
