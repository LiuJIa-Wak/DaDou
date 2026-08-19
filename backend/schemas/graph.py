"""关系图 & 长期记忆 Schema"""

from pydantic import BaseModel


class GraphNode(BaseModel):
    """关系图节点（人物）"""
    id: str
    name: str
    description: str


class GraphEdge(BaseModel):
    """关系图边（人物关系）"""
    id: str
    source: str
    target: str
    relation: str
    description: str


class GraphResponse(BaseModel):
    """关系图数据"""
    nodes: list[GraphNode]
    edges: list[GraphEdge]


class LongTermCharacter(BaseModel):
    id: str
    name: str
    description: str
    created_at: str
    updated_at: str


class LongTermRelation(BaseModel):
    id: str
    source_name: str
    target_name: str
    relation: str
    description: str
    created_at: str
    updated_at: str


class LongTermSetting(BaseModel):
    id: str
    category: str
    name: str
    content: str
    created_at: str
    updated_at: str


class LongTermMemoryResponse(BaseModel):
    """长期记忆全量（人物 + 关系 + 设定）"""
    characters: list[LongTermCharacter]
    relations: list[LongTermRelation]
    settings: list[LongTermSetting]
