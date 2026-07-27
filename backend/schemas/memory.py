"""记忆相关 Pydantic 模型"""

from pydantic import BaseModel, Field


class MemoryGenerateRequest(BaseModel):
    """记忆生成请求"""
    conversation_id: str = Field(..., min_length=1, description="要生成摘要的对话 ID")


class MemoryResponse(BaseModel):
    """记忆列表响应"""
    id: str
    title: str
    summary: str
    conversation_id: str
    conversation_title: str = ""
    agent_name: str = ""
    created_at: str

    class Config:
        from_attributes = True
