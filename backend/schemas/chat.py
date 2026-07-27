"""对话相关 Pydantic 模型"""

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    """SSE 对话请求"""
    message: str = Field(..., min_length=1, description="用户消息")
    agent_id: str | None = Field(None, description="智能体 ID，不传则使用默认配置")
    conversation_id: str | None = Field(None, description="对话 ID，不传则创建新对话")
    history: list[dict] = Field(default_factory=list, description="历史消息列表")
    document_ids: list[str] | None = Field(None, description="知识库文档 ID 列表，传入后自动注入上下文")
    previous_conversation_id: str | None = Field(None, description="上一个对话 ID，传入后自动为该对话生成长期记忆")


class ConversationCreate(BaseModel):
    """创建对话"""
    agent_id: str | None = None
    title: str = "新对话"


class ConversationResponse(BaseModel):
    """对话列表响应"""
    id: str
    agent_id: str | None = None
    title: str
    created_at: str

    class Config:
        from_attributes = True


class MessageResponse(BaseModel):
    """消息响应"""
    id: str
    conversation_id: str
    role: str
    content: str
    tool_name: str | None = None
    created_at: str

    class Config:
        from_attributes = True
