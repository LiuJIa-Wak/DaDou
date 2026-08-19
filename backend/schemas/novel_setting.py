"""小说设定 Schema"""

from pydantic import BaseModel, Field


class NovelSettingCreate(BaseModel):
    """添加设定"""
    category: str = Field(..., pattern=r"^(character|world|plot|style)$", description="设定类别")
    name: str = Field(..., min_length=1, max_length=128, description="设定名称")
    content: str = Field(..., min_length=1, description="设定内容")


class NovelSettingUpdate(BaseModel):
    """更新设定 — 所有字段可选"""
    category: str | None = Field(None, pattern=r"^(character|world|plot|style)$")
    name: str | None = Field(None, max_length=128)
    content: str | None = None


class NovelSettingResponse(BaseModel):
    """设定响应"""
    id: str
    project_id: str
    category: str
    name: str
    content: str
    sort_order: int = 0
    created_at: str
    updated_at: str

    class Config:
        from_attributes = True
