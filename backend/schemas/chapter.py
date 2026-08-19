"""章节 Schema"""

from pydantic import BaseModel, Field


class ChapterCreate(BaseModel):
    """创建章节"""
    title: str = Field(..., min_length=1, max_length=256, description="章节标题")
    finalize_chapter_id: str | None = Field(
        None, description="上一章 ID（新建章节时把上一章定稿：更新剧情摘要 + 抽取长期记忆）"
    )


class ChapterUpdate(BaseModel):
    """保存章节 — 所有字段可选"""
    title: str | None = Field(None, max_length=256)
    content: str | None = None


class ChapterReorder(BaseModel):
    """拖拽排序"""
    order: list[str] = Field(..., min_length=1, description="章节 ID 排序列表")


class ChapterResponse(BaseModel):
    """章节响应"""
    id: str
    project_id: str
    title: str
    content: str = ""
    word_count: int = 0
    sort_order: int = 0
    created_at: str
    updated_at: str

    class Config:
        from_attributes = True
