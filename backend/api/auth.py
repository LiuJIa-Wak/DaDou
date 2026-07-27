"""用户鉴权路由 — 注册、登录、LLM 配置"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from api.dependencies import get_current_user
from core.encryption import encrypt_api_key
from core.security import create_access_token, hash_password, verify_password
from db.database import get_db
from db.models import User
from schemas.user import (
    TokenResponse,
    UserLogin,
    UserRegister,
    UserResponse,
    UserUpdateLLM,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(body: UserRegister, db: Session = Depends(get_db)):
    """用户注册"""
    existing = db.query(User).filter(User.username == body.username).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="用户名已存在",
        )

    user = User(
        username=body.username,
        password_hash=hash_password(body.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return _user_to_response(user)


@router.post("/login", response_model=TokenResponse)
def login(body: UserLogin, db: Session = Depends(get_db)):
    """用户登录，返回 JWT Token"""
    user = db.query(User).filter(User.username == body.username).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
        )

    token = create_access_token(data={"sub": user.id})
    return TokenResponse(
        access_token=token,
        user=_user_to_response(user),
    )


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    """获取当前登录用户信息"""
    return _user_to_response(current_user)


@router.put("/me/llm", response_model=UserResponse)
def update_llm(
    body: UserUpdateLLM,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """更新自定义 LLM 配置"""
    if body.api_key is not None:
        current_user.api_key = encrypt_api_key(body.api_key)
    if body.api_base_url is not None:
        current_user.api_base_url = body.api_base_url
    db.commit()
    db.refresh(current_user)
    return _user_to_response(current_user)


def _user_to_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        username=user.username,
        has_custom_llm=bool(user.api_key),
        created_at=user.created_at.isoformat() if user.created_at else None,
    )
