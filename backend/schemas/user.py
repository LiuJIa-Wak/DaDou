"""用户相关 Pydantic 模型"""

from pydantic import BaseModel, Field


class UserRegister(BaseModel):
    """用户注册请求"""
    username: str = Field(..., min_length=2, max_length=64, description="用户名")
    password: str = Field(..., min_length=6, max_length=128, description="密码（6-128位）")


class UserLogin(BaseModel):
    """用户登录请求"""
    username: str = Field(..., description="用户名")
    password: str = Field(..., description="密码")


class UserResponse(BaseModel):
    """用户信息响应"""
    id: str
    username: str
    has_custom_llm: bool = False   # 是否配置了自定义 LLM
    created_at: str | None = None

    class Config:
        from_attributes = True


class TokenResponse(BaseModel):
    """登录返回 Token"""
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class UserUpdateLLM(BaseModel):
    """更新自定义 LLM 配置"""
    api_key: str | None = None
    api_base_url: str | None = None
