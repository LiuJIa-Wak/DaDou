"""SSE 流式对话接口路由"""

import json

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from agent.agent_loop import agent_loop_stream
from api.dependencies import get_current_user
from core.encryption import decrypt_api_key
from core.logger import logger
from db.database import get_db
from db.models import Agent, Conversation, Document, Memory, Message, User
from rag.chroma_store import get_chunks_by_doc_ids, search_in_documents
from schemas.chat import ChatRequest, ConversationCreate, ConversationResponse, MessageResponse
from services.memory_service import (
    format_memory_context,
    generate_memory_from_conversation,
    retrieve_relevant_memories,
)

router = APIRouter(prefix="/api/chat", tags=["chat"])


@router.post("/stream")
async def chat_stream(
    body: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """SSE 流式对话接口

    接收用户消息，通过 Agent Loop 进行工具调用和流式回复。
    """
    # 解析智能体配置
    system_prompt = "你是一个有用的AI助手。"
    tool_names: list[str] | None = None
    model: str | None = None
    temperature: float = 0.7

    if body.agent_id:
        agent = (
            db.query(Agent)
            .filter(Agent.id == body.agent_id, Agent.user_id == current_user.id)
            .first()
        )
        if not agent:
            raise HTTPException(status_code=404, detail="智能体不存在")
        system_prompt = agent.system_prompt
        if agent.tools_json:
            try:
                tool_names = json.loads(agent.tools_json)
            except json.JSONDecodeError:
                tool_names = None
        model = agent.model
        try:
            temperature = float(agent.temperature)
        except (ValueError, TypeError):
            temperature = 0.7

    # ========== 知识库文档上下文注入（Document-scoped RAG）==========
    if body.document_ids:
        # 验证文档归属（用户只能用自己的文档）
        user_docs = (
            db.query(Document)
            .filter(
                Document.id.in_(body.document_ids),
                Document.user_id == current_user.id,
            )
            .all()
        )
        valid_ids = [d.id for d in user_docs]

        if valid_ids:
            # ===== 意图判断：全文遍历 vs 向量检索 =====
            # 统计/概括/章节类问题需要看到完整文档结构，不能只给 top-5 碎片
            FULL_DOC_KEYWORDS = [
                "多少字", "多少行", "多少个", "统计", "总共", "全文",
                "全部", "完整", "总结", "概括", "大纲", "目录", "章节",
                "所有", "列出", "有哪些", "包含哪些", "结构", "一共",
            ]
            needs_full_doc = any(kw in body.message for kw in FULL_DOC_KEYWORDS)

            if needs_full_doc:
                # 全文加载：按 chunk_index 排序返回全部切片
                chunks = get_chunks_by_doc_ids(valid_ids, current_user.id)
                if chunks:
                    context_parts = []
                    for c in chunks:
                        context_parts.append(
                            f"【{c['source']} - 片段{c['chunk_index']+1}】\n{c['content']}"
                        )
                    context_text = "\n\n---\n\n".join(context_parts)
                    system_prompt = (
                        f"## 参考文档（全文）\n"
                        f"以下是用户选中文档的完整内容。请基于全文回答用户问题：\n\n"
                        f"{context_text}\n\n"
                        f"---\n\n"
                        f"{system_prompt}"
                    )
                    logger.info(
                        f"文档全文注入: {len(valid_ids)} 个文档 → "
                        f"{len(chunks)} 个切片, 共 {len(context_text)} 字符"
                    )
            else:
                # 向量检索：只取 top-5 最相关片段
                results = search_in_documents(
                    query=body.message,
                    doc_ids=valid_ids,
                    user_id=current_user.id,
                    top_k=5,
                )
                if results:
                    context_parts = []
                    for r in results:
                        context_parts.append(
                            f"【来源：{r['source']}】\n{r['content']}"
                        )
                    context_text = "\n\n---\n\n".join(context_parts)
                    system_prompt = (
                        f"## 参考文档\n"
                        f"用户选择了以下知识库文件作为参考范围。以下是这些文件中与用户问题相关的片段：\n\n"
                        f"{context_text}\n\n"
                        f"请基于以上参考内容回答问题。如果参考内容不足以回答，请如实说明。\n\n"
                        f"---\n\n"
                        f"{system_prompt}"
                    )
                    logger.info(
                        f"文档限定RAG注入: {len(valid_ids)} 个文档 → "
                        f"检索到 {len(results)} 个相关片段, "
                        f"共 {len(context_text)} 字符"
                    )
        else:
            logger.warning(f"document_ids 校验失败，无有效文档: {body.document_ids}")

    # ========== 长期记忆检索与注入 ==========
    memories = retrieve_relevant_memories(
        user_message=body.message,
        user_id=current_user.id,
        top_k=3,
    )
    if memories:
        memory_context = format_memory_context(memories)
        system_prompt = f"{system_prompt}\n\n{memory_context}"
        logger.info(f"记忆注入: 检索到 {len(memories)} 条相关记忆")

    # 获取或创建对话
    conversation_id = body.conversation_id
    history = body.history  # 前端传来的历史（可能为空）

    if conversation_id:
        # 验证对话归属（防止用户向他人对话注入消息）
        conv = (
            db.query(Conversation)
            .filter(
                Conversation.id == conversation_id,
                Conversation.user_id == current_user.id,
            )
            .first()
        )
        if not conv:
            raise HTTPException(status_code=404, detail="对话不存在")

        # 如果前端没传历史消息，自动从 DB 加载（同对话内记忆）
        if not history:
            db_messages = (
                db.query(Message)
                .filter(Message.conversation_id == conversation_id)
                .order_by(Message.created_at.asc())
                .all()
            )
            history = [
                {"role": m.role, "content": m.content}
                for m in db_messages
            ]
            if history:
                logger.info(f"自动加载对话历史: {len(history)} 条消息")
    else:
        # 创建新对话前，自动为上一个对话生成长期记忆
        if body.previous_conversation_id:
            try:
                api_key_for_mem = decrypt_api_key(current_user.api_key) if current_user.api_key else None
                base_url_for_mem = current_user.api_base_url or None
                generated = generate_memory_from_conversation(
                    conversation_id=body.previous_conversation_id,
                    user_id=current_user.id,
                    db=db,
                    api_key=api_key_for_mem,
                    base_url=base_url_for_mem,
                )
                if generated:
                    logger.info(f"自动生成长期记忆: {generated.title}")
            except Exception as e:
                logger.warning(f"自动记忆生成失败（不影响主流程）: {e}")

        conv = Conversation(
            user_id=current_user.id,
            agent_id=body.agent_id,
            title=body.message[:50] if body.message else "新对话",
        )
        db.add(conv)
        db.commit()
        db.refresh(conv)
        conversation_id = conv.id

    # 保存用户消息
    user_msg = Message(
        conversation_id=conversation_id,
        role="user",
        content=body.message,
    )
    db.add(user_msg)
    db.commit()

    # 构建 LLM 参数（解密存储的 API Key）
    api_key = decrypt_api_key(current_user.api_key) if current_user.api_key else None
    base_url = current_user.api_base_url or None

    async def event_generator():
        """SSE 事件生成器"""
        full_response = ""

        async for sse_event in agent_loop_stream(
            system_prompt=system_prompt,
            user_message=body.message,
            history=history,
            tool_names=tool_names,
            user_id=current_user.id,
            api_key=api_key,
            base_url=base_url,
            model=model,
            temperature=temperature,
        ):
            # 收集完整回复内容
            if "token" in sse_event:
                try:
                    data = json.loads(sse_event.replace("data: ", "").strip())
                    full_response += data.get("content", "")
                except json.JSONDecodeError:
                    pass

            yield sse_event

        # 保存 assistant 回复
        if full_response:
            assistant_msg = Message(
                conversation_id=conversation_id,
                role="assistant",
                content=full_response,
            )
            db.add(assistant_msg)
            db.commit()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/conversations", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
def create_conversation(
    body: ConversationCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """创建新对话"""
    conv = Conversation(
        user_id=current_user.id,
        agent_id=body.agent_id,
        title=body.title,
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return _conv_to_response(conv)


@router.get("/conversations", response_model=list[ConversationResponse])
def list_conversations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取当前用户的所有对话"""
    convs = (
        db.query(Conversation)
        .filter(Conversation.user_id == current_user.id)
        .order_by(Conversation.created_at.desc())
        .all()
    )
    return [_conv_to_response(c) for c in convs]


@router.delete("/conversations/{conv_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conv_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """删除对话及其消息"""
    conv = (
        db.query(Conversation)
        .filter(Conversation.id == conv_id, Conversation.user_id == current_user.id)
        .first()
    )
    if not conv:
        raise HTTPException(status_code=404, detail="对话不存在")
    # 级联删除消息和记忆
    db.query(Message).filter(Message.conversation_id == conv_id).delete()
    db.query(Memory).filter(Memory.conversation_id == conv_id).delete()
    db.delete(conv)
    db.commit()


@router.get("/conversations/{conv_id}/messages", response_model=list[MessageResponse])
def get_messages(
    conv_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取对话的历史消息"""
    conv = (
        db.query(Conversation)
        .filter(Conversation.id == conv_id, Conversation.user_id == current_user.id)
        .first()
    )
    if not conv:
        raise HTTPException(status_code=404, detail="对话不存在")
    messages = (
        db.query(Message)
        .filter(Message.conversation_id == conv_id)
        .order_by(Message.created_at.asc())
        .all()
    )
    return [
        MessageResponse(
            id=m.id,
            conversation_id=m.conversation_id,
            role=m.role,
            content=m.content,
            tool_name=m.tool_name,
            created_at=m.created_at.isoformat() if m.created_at else "",
        )
        for m in messages
    ]


def _conv_to_response(c: Conversation) -> ConversationResponse:
    return ConversationResponse(
        id=c.id,
        agent_id=c.agent_id,
        title=c.title,
        created_at=c.created_at.isoformat() if c.created_at else "",
    )
