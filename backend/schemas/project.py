"""小说项目 Schema"""

from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    """创建小说项目"""
    title: str = Field(..., min_length=1, max_length=256, description="小说标题")
    genre: str | None = Field(None, max_length=64, description="小说类型")
    synopsis: str | None = Field(None, description="故事梗概")
    word_count_target: int = Field(0, ge=0, description="目标总字数")


class ProjectUpdate(BaseModel):
    """更新小说项目 — 所有字段可选"""
    title: str | None = Field(None, max_length=256)
    genre: str | None = Field(None, max_length=64)
    synopsis: str | None = None
    word_count_target: int | None = Field(None, ge=0)


class ProjectResponse(BaseModel):
    """小说项目响应"""
    id: str
    title: str
    genre: str | None = None
    synopsis: str | None = None
    word_count_target: int = 0
    chapter_count: int = 0
    total_words: int = 0
    created_at: str
    updated_at: str

    class Config:
        from_attributes = True
