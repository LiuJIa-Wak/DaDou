"""RAG 知识库相关 Pydantic 模型"""

from pydantic import BaseModel, Field


class DocumentResponse(BaseModel):
    """文档响应"""
    id: str
    filename: str
    file_type: str
    file_size: int
    chunk_count: int
    created_at: str

    class Config:
        from_attributes = True


class RAGSearchRequest(BaseModel):
    """RAG 检索请求"""
    query: str = Field(..., min_length=1, description="查询文本")
    top_k: int = Field(default=5, ge=1, le=20, description="返回 Top-K 结果数")


class RAGSearchResult(BaseModel):
    """单条检索结果"""
    chunk_id: str
    doc_id: str
    content: str
    source: str
    score: float


class RAGSearchResponse(BaseModel):
    """检索响应"""
    query: str
    results: list[RAGSearchResult]
