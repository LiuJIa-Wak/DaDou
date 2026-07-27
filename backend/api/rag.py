"""RAG 知识库接口路由 — 上传、列表、删除、检索、清空"""

import os
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from api.dependencies import get_current_user
from core.config import settings
from core.logger import logger
from db.database import get_db
from db.models import Document, User
from rag.chroma_store import add_document, clear_user_collection, delete_document, search_similar
from rag.document_processor import save_upload_file
from schemas.rag_schemas import (
    DocumentResponse,
    RAGSearchRequest,
    RAGSearchResponse,
    RAGSearchResult,
)

router = APIRouter(prefix="/api/rag", tags=["rag"])

# 允许的文件后缀
ALLOWED_EXTENSIONS = {".txt", ".md", ".markdown", ".pdf"}


@router.post("/upload", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """上传文档并自动向量化入库

    支持格式：txt / md / pdf
    文件大小限制由配置 MAX_UPLOAD_SIZE_MB 控制
    """
    # 文件后缀校验
    if not file.filename:
        raise HTTPException(status_code=400, detail="文件名不能为空")
    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件格式 {ext}，仅支持: {ALLOWED_EXTENSIONS}",
        )

    # 文件大小检查
    content = await file.read()
    max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=400,
            detail=f"文件过大，超出 {settings.MAX_UPLOAD_SIZE_MB}MB 限制",
        )

    # 保存文件到磁盘
    file_path = save_upload_file(content, file.filename, current_user.id)

    # 创建数据库记录
    doc = Document(
        user_id=current_user.id,
        filename=file.filename,
        file_path=file_path,
        file_type=ext.lstrip("."),
        file_size=len(content),
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    # 向量化入库
    try:
        chunk_count = add_document(file_path, current_user.id, doc.id)
        doc.chunk_count = chunk_count
        db.commit()
        db.refresh(doc)
    except Exception as e:
        logger.error(f"文档向量化失败: {e}")
        db.delete(doc)
        db.commit()
        raise HTTPException(status_code=500, detail=f"文档向量化失败: {str(e)}")

    return _doc_to_response(doc)


@router.get("/documents", response_model=list[DocumentResponse])
def list_documents(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取当前用户上传的所有文档"""
    docs = (
        db.query(Document)
        .filter(Document.user_id == current_user.id)
        .order_by(Document.created_at.desc())
        .all()
    )
    return [_doc_to_response(d) for d in docs]


@router.delete("/documents/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_document(
    doc_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """删除指定文档（同时删除磁盘文件和向量数据）"""
    doc = (
        db.query(Document)
        .filter(Document.id == doc_id, Document.user_id == current_user.id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")

    # 删除磁盘文件
    if doc.file_path and os.path.exists(doc.file_path):
        os.remove(doc.file_path)

    # 删除向量数据
    delete_document(doc_id, current_user.id)

    # 删除数据库记录
    db.delete(doc)
    db.commit()


@router.delete("/clear", status_code=status.HTTP_204_NO_CONTENT)
def clear_knowledge_base(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """清空当前用户的所有文档和向量数据"""
    # 删除数据库记录
    docs = db.query(Document).filter(Document.user_id == current_user.id).all()
    for doc in docs:
        if doc.file_path and os.path.exists(doc.file_path):
            os.remove(doc.file_path)
        db.delete(doc)

    # 清空向量库
    clear_user_collection(current_user.id)
    db.commit()


@router.post("/search", response_model=RAGSearchResponse)
def search_documents(
    body: RAGSearchRequest,
    current_user: User = Depends(get_current_user),
):
    """在用户私有知识库中检索相似文档片段"""
    results = search_similar(
        query=body.query,
        user_id=current_user.id,
        top_k=body.top_k,
    )

    return RAGSearchResponse(
        query=body.query,
        results=[
            RAGSearchResult(
                chunk_id=r["chunk_id"],
                doc_id=r["doc_id"],
                content=r["content"],
                source=r["source"],
                score=r["score"],
            )
            for r in results
        ],
    )


def _doc_to_response(d: Document) -> DocumentResponse:
    return DocumentResponse(
        id=d.id,
        filename=d.filename,
        file_type=d.file_type,
        file_size=d.file_size,
        chunk_count=d.chunk_count,
        created_at=d.created_at.isoformat() if d.created_at else "",
    )
