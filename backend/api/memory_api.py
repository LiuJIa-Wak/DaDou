"""长期记忆 API 路由"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from api.dependencies import get_current_user
from core.encryption import decrypt_api_key
from core.logger import logger
from db.database import get_db
from db.models import Agent, Conversation, Memory, User
from schemas.memory import MemoryGenerateRequest, MemoryResponse
from services.memory_service import (
    clear_all_memories,
    delete_memory_by_id,
    generate_memory_from_conversation,
)

router = APIRouter(prefix="/api/memory", tags=["memory"])


@router.get("", response_model=list[MemoryResponse])
def list_memories(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取当前用户的所有记忆列表（按时间倒序）"""
    memories = (
        db.query(Memory)
        .filter(Memory.user_id == current_user.id)
        .order_by(Memory.created_at.desc())
        .all()
    )

    # 批量加载关联数据（避免 N+1 查询）
    conv_ids = [m.conversation_id for m in memories]
    convs = {
        c.id: c
        for c in db.query(Conversation).filter(Conversation.id.in_(conv_ids)).all()
    }
    agent_ids = [c.agent_id for c in convs.values() if c.agent_id]
    agents = {
        a.id: a
        for a in db.query(Agent).filter(Agent.id.in_(agent_ids)).all()
    } if agent_ids else {}

    result = []
    for m in memories:
        conv = convs.get(m.conversation_id)
        conv_title = conv.title if conv else ""
        agent_name = ""
        if conv and conv.agent_id:
            agent = agents.get(conv.agent_id)
            if agent:
                agent_name = agent.name

        result.append(MemoryResponse(
            id=m.id,
            title=m.title,
            summary=m.summary,
            conversation_id=m.conversation_id,
            conversation_title=conv_title,
            agent_name=agent_name,
            created_at=m.created_at.isoformat() if m.created_at else "",
        ))

    return result


@router.post("/generate", status_code=status.HTTP_201_CREATED)
def generate_memory(
    body: MemoryGenerateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """为指定对话生成长期记忆

    前端在用户切换到新对话时调用此接口，对刚结束的对话生成摘要。
    """
    # 验证对话归属
    conv = (
        db.query(Conversation)
        .filter(
            Conversation.id == body.conversation_id,
            Conversation.user_id == current_user.id,
        )
        .first()
    )
    if not conv:
        raise HTTPException(status_code=404, detail="对话不存在")

    # 解密 API Key（捕获异常避免 500）
    try:
        api_key = decrypt_api_key(current_user.api_key) if current_user.api_key else None
    except Exception as e:
        logger.error(f"API Key 解密失败: {e}")
        api_key = None
    base_url = current_user.api_base_url or None

    memory = generate_memory_from_conversation(
        conversation_id=body.conversation_id,
        user_id=current_user.id,
        db=db,
        api_key=api_key,
        base_url=base_url,
    )

    if memory is None:
        raise HTTPException(
            status_code=400,
            detail="记忆生成失败：对话消息不足或已存在记忆",
        )

    return {
        "id": memory.id,
        "title": memory.title,
        "summary": memory.summary,
    }


@router.delete("/clear", status_code=status.HTTP_204_NO_CONTENT)
def clear_memories(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """清空当前用户的所有记忆"""
    count = clear_all_memories(current_user.id, db)
    logger.info(f"用户 {current_user.username} 清空了 {count} 条记忆")


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_memory(
    memory_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """删除单条记忆"""
    success = delete_memory_by_id(memory_id, current_user.id, db)
    if not success:
        raise HTTPException(status_code=404, detail="记忆不存在")
