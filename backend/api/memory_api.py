"""长期记忆 & 关系图接口路由"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from api.dependencies import get_current_user
from db.database import get_db
from db.models import User
from rag.chroma_store import delete_memory_vector
from repositories import memory_repo, project_repo
from schemas.graph import (
    GraphEdge,
    GraphNode,
    GraphResponse,
    LongTermCharacter,
    LongTermMemoryResponse,
    LongTermRelation,
    LongTermSetting,
)

router = APIRouter(prefix="/api", tags=["memory"])


def _iso(dt) -> str:
    return dt.isoformat() if dt else ""


@router.get("/projects/{project_id}/graph", response_model=GraphResponse)
def get_graph(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取人物关系图数据（节点 = 人物，边 = 关系）"""
    project = project_repo.get_by_id(db, project_id, current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    characters = memory_repo.list_characters(db, project_id)
    relations = memory_repo.list_relations(db, project_id)

    nodes = [
        GraphNode(id=c.id, name=c.name, description=c.description)
        for c in characters
    ]
    edges = [
        GraphEdge(
            id=r.id,
            source=r.source_name,
            target=r.target_name,
            relation=r.relation,
            description=r.description or "",
        )
        for r in relations
    ]

    return GraphResponse(nodes=nodes, edges=edges)


@router.get(
    "/projects/{project_id}/long-term-memory",
    response_model=LongTermMemoryResponse,
)
def list_long_term_memory(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取项目全部长期记忆（人物 / 关系 / 设定）"""
    project = project_repo.get_by_id(db, project_id, current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    characters = [
        LongTermCharacter(
            id=c.id, name=c.name, description=c.description,
            created_at=_iso(c.created_at), updated_at=_iso(c.updated_at),
        )
        for c in memory_repo.list_characters(db, project_id)
    ]
    relations = [
        LongTermRelation(
            id=r.id, source_name=r.source_name, target_name=r.target_name,
            relation=r.relation, description=r.description or "",
            created_at=_iso(r.created_at), updated_at=_iso(r.updated_at),
        )
        for r in memory_repo.list_relations(db, project_id)
    ]
    settings = [
        LongTermSetting(
            id=s.id, category=s.category, name=s.name, content=s.content,
            created_at=_iso(s.created_at), updated_at=_iso(s.updated_at),
        )
        for s in memory_repo.list_story_settings(db, project_id)
    ]

    return LongTermMemoryResponse(characters=characters, relations=relations, settings=settings)


@router.delete(
    "/projects/{project_id}/characters/{character_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_character(
    project_id: str,
    character_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """删除人物（含向量）"""
    project = project_repo.get_by_id(db, project_id, current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    character = memory_repo.get_character_by_id(db, character_id, project_id)
    if not character:
        raise HTTPException(status_code=404, detail="人物不存在")
    memory_repo.delete_character(db, character)
    delete_memory_vector(project_id, character_id)


@router.delete(
    "/projects/{project_id}/relations/{relation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_relation(
    project_id: str,
    relation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """删除人物关系（含向量）"""
    project = project_repo.get_by_id(db, project_id, current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    relation = memory_repo.get_relation_by_id(db, relation_id, project_id)
    if not relation:
        raise HTTPException(status_code=404, detail="关系不存在")
    memory_repo.delete_relation(db, relation)
    delete_memory_vector(project_id, relation_id)


@router.delete(
    "/projects/{project_id}/story-settings/{setting_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_story_setting(
    project_id: str,
    setting_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """删除小说设定（含向量）"""
    project = project_repo.get_by_id(db, project_id, current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    setting = memory_repo.get_story_setting_by_id(db, setting_id, project_id)
    if not setting:
        raise HTTPException(status_code=404, detail="设定不存在")
    memory_repo.delete_story_setting(db, setting)
    delete_memory_vector(project_id, setting_id)
