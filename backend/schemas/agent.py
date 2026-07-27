"""智能体相关 Pydantic 模型"""

from pydantic import BaseModel, Field


class AgentCreate(BaseModel):
    """创建智能体"""
    name: str = Field(..., min_length=1, max_length=128, description="智能体名称")
    system_prompt: str = Field(..., min_length=1, description="系统提示词")
    tools_json: str = Field(default="[]", description="工具列表 JSON 数组")
    model: str = Field(default="qwen-plus", description="模型名")
    temperature: str = Field(default="0.7", description="温度参数")


class AgentUpdate(BaseModel):
    """更新智能体"""
    name: str | None = None
    system_prompt: str | None = None
    tools_json: str | None = None
    model: str | None = None
    temperature: str | None = None


class AgentResponse(BaseModel):
    """智能体响应"""
    id: str
    name: str
    system_prompt: str
    tools_json: str
    model: str
    temperature: str
    created_at: str

    class Config:
        from_attributes = True
