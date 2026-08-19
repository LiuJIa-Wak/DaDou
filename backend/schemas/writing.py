"""写作 AI 对话 Schema"""

from pydantic import BaseModel, Field


class WritingStreamRequest(BaseModel):
    """SSE 流式写作对话请求"""
    message: str = Field(..., min_length=1, description="用户消息")
    project_id: str = Field(..., min_length=1, description="小说项目 ID")
    chapter_id: str | None = Field(None, description="当前章节 ID，传入后自动注入章节全文")
    session_id: str | None = Field(None, description="写作会话 ID，不传则创建新会话")
    history: list[dict] = Field(default_factory=list, description="历史消息，不传后端自动从 DB 加载")


class WritingSessionResponse(BaseModel):
    """写作会话列表响应"""
    id: str
    project_id: str
    title: str
    created_at: str

    class Config:
        from_attributes = True


class WritingMessageResponse(BaseModel):
    """写作消息响应"""
    id: str
    session_id: str
    role: str
    content: str
    tool_name: str | None = None
    thinking: str | None = None
    created_at: str

    class Config:
        from_attributes = True
