"""ChromaDB 向量存储 — 按用户隔离的文档向量管理"""

import os
import uuid
from typing import Any

import chromadb
from chromadb.config import Settings as ChromaSettings

from core.config import settings
from core.logger import logger
from rag.document_processor import chunk_text, extract_text
from rag.embedding import get_embeddings

# 全局 ChromaDB 持久化客户端
_client: Any = None


def _get_client() -> Any:
    """获取 ChromaDB 持久化客户端（懒加载）"""
    global _client
    if _client is None:
        os.makedirs(settings.CHROMA_PERSIST_DIR, exist_ok=True)
        _client = chromadb.PersistentClient(
            path=settings.CHROMA_PERSIST_DIR,
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        logger.info(f"ChromaDB 初始化完成: {settings.CHROMA_PERSIST_DIR}")
    return _client


def _get_user_collection_name(user_id: str) -> str:
    """用户专属 Collection 名称"""
    # ChromaDB collection 名称限制：3-63 字符，字母数字 + `_` + `-`
    return f"user_{user_id}"


def _get_collection(user_id: str):
    """获取或创建用户的 Collection"""
    client = _get_client()
    name = _get_user_collection_name(user_id)
    try:
        return client.get_collection(name)
    except Exception:
        return client.create_collection(name)


def add_document(file_path: str, user_id: str, doc_id: str) -> int:
    """将文档向量化并存入 ChromaDB

    Args:
        file_path: 文档文件路径
        user_id: 用户 ID
        doc_id: 文档记录 ID（用于关联删除）

    Returns:
        切片数量
    """
    # 提取文本 → 切片
    text = extract_text(file_path)
    chunks = chunk_text(text)
    if not chunks:
        return 0

    # 生成向量
    embeddings = get_embeddings(chunks)
    if embeddings is None:
        raise RuntimeError("向量生成失败")

    # 存入 ChromaDB
    collection = _get_collection(user_id)
    chunk_ids = [f"{doc_id}_{i}" for i in range(len(chunks))]
    metadatas = [
        {"doc_id": doc_id, "chunk_index": i, "source": os.path.basename(file_path)}
        for i in range(len(chunks))
    ]

    collection.add(
        ids=chunk_ids,
        embeddings=embeddings,
        documents=chunks,
        metadatas=metadatas,
    )

    logger.info(f"文档入库: {os.path.basename(file_path)} → {len(chunks)} 条向量")
    return len(chunks)


def delete_document(doc_id: str, user_id: str) -> bool:
    """从 ChromaDB 中删除指定文档的所有切片"""
    collection = _get_collection(user_id)
    # 查询该 doc_id 的所有切片
    try:
        results = collection.get(where={"doc_id": doc_id})
        if results and results.get("ids"):
            collection.delete(ids=results["ids"])
            logger.info(f"已删除文档向量: doc_id={doc_id}, 条数={len(results['ids'])}")
            return True
        return False
    except Exception as e:
        logger.error(f"删除文档向量失败: {e}")
        return False


def clear_user_collection(user_id: str):
    """清空用户的所有向量数据"""
    client = _get_client()
    name = _get_user_collection_name(user_id)
    try:
        client.delete_collection(name)
        logger.info(f"已清空用户 {user_id} 的向量库")
    except Exception as e:
        logger.warning(f"清空向量库失败（可能不存在）: {e}")


def get_chunks_by_doc_ids(doc_ids: list[str], user_id: str) -> list[dict]:
    """按文档 ID 列表获取所有切片（不依赖向量检索）

    用于 chat/stream 接口的 document_ids 参数：
    前端传入已选中文档 ID → 后端直接查 ChromaDB → 注入上下文

    Returns:
        [{content, source, doc_id, chunk_index}, ...] 按 chunk_index 排序
    """
    if not doc_ids:
        return []

    collection = _get_collection(user_id)
    all_chunks: list[dict] = []

    for doc_id in doc_ids:
        try:
            results = collection.get(
                where={"doc_id": doc_id},
                include=["documents", "metadatas"],
            )
        except Exception as e:
            logger.warning(f"查询文档切片失败: doc_id={doc_id}, {e}")
            continue

        if not results or not results.get("ids"):
            continue

        ids_list = results["ids"]
        docs_list = results.get("documents") or []
        metas_list = results.get("metadatas") or []

        for i in range(len(ids_list)):
            meta = metas_list[i] if i < len(metas_list) else {}
            content = docs_list[i] if i < len(docs_list) else ""
            all_chunks.append({
                "chunk_id": ids_list[i],
                "doc_id": meta.get("doc_id", doc_id),
                "chunk_index": meta.get("chunk_index", i),
                "content": content,
                "source": meta.get("source", ""),
            })

    # 按 source + chunk_index 排序
    all_chunks.sort(key=lambda c: (c["source"], c["chunk_index"]))
    logger.info(f"按文档ID获取切片: {len(doc_ids)} 个文档 → {len(all_chunks)} 块")
    return all_chunks


def search_in_documents(
    query: str,
    doc_ids: list[str],
    user_id: str,
    top_k: int = 5,
) -> list[dict]:
    """在指定文档范围内做向量相似度检索

    与全局 search_similar() 的区别：
    - search_similar 在全库中搜索
    - 本方法通过 ChromaDB where 过滤，只在 doc_ids 对应的 chunks 中检索

    Args:
        query: 用户查询文本（通常是当前用户消息）
        doc_ids: 限定检索的文档 ID 列表
        user_id: 用户 ID
        top_k: 返回最相关的结果数量

    Returns:
        [{doc_id, chunk_index, content, source, score}, ...] 按相似度降序
    """
    if not doc_ids or not query:
        return []

    from rag.embedding import get_single_embedding

    query_embedding = get_single_embedding(query)
    if query_embedding is None:
        logger.error("search_in_documents: 查询向量化失败")
        return []

    collection = _get_collection(user_id)
    try:
        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=min(top_k, 50),  # 安全上限，避免请求过大
            where={"doc_id": {"$in": doc_ids}},
            include=["documents", "metadatas", "distances"],
        )
    except Exception as e:
        logger.error(f"search_in_documents 查询失败: {e}")
        return []

    if not results or not results.get("ids") or not results["ids"][0]:
        return []

    docs = []
    ids_list = results["ids"][0]
    docs_list = results["documents"][0]
    metas_list = results["metadatas"][0]
    distances_list = results["distances"][0]

    for i in range(len(ids_list)):
        docs.append({
            "chunk_id": ids_list[i],
            "doc_id": metas_list[i].get("doc_id", "") if metas_list[i] else "",
            "chunk_index": metas_list[i].get("chunk_index", i) if metas_list[i] else i,
            "content": docs_list[i] if docs_list[i] else "",
            "source": metas_list[i].get("source", "") if metas_list[i] else "",
            "score": round(1 - distances_list[i], 4),
        })

    logger.info(
        f"限定文档向量检索: query='{query[:30]}...', "
        f"{len(doc_ids)} 个文档 → 返回 {len(docs)} 条结果"
    )
    return docs


def search_similar(
    query: str,
    user_id: str,
    top_k: int = 5,
) -> list[dict]:
    """向量相似度检索

    Args:
        query: 查询文本
        user_id: 用户 ID
        top_k: 返回结果数

    Returns:
        [{doc_id, chunk_index, content, source, score}, ...]
    """
    from rag.embedding import get_single_embedding

    query_embedding = get_single_embedding(query)
    if query_embedding is None:
        logger.error("查询向量化失败")
        return []

    collection = _get_collection(user_id)
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=top_k,
        include=["documents", "metadatas", "distances"],
    )

    if not results or not results.get("ids") or not results["ids"][0]:
        return []

    docs = []
    ids_list = results["ids"][0]
    docs_list = results["documents"][0]
    metas_list = results["metadatas"][0]
    distances_list = results["distances"][0]

    for i in range(len(ids_list)):
        docs.append({
            "chunk_id": ids_list[i],
            "doc_id": metas_list[i].get("doc_id", "") if metas_list[i] else "",
            "chunk_index": metas_list[i].get("chunk_index", i) if metas_list[i] else i,
            "content": docs_list[i] if docs_list[i] else "",
            "source": metas_list[i].get("source", "") if metas_list[i] else "",
            "score": round(1 - distances_list[i], 4),  # 距离转相似度
        })

    return docs


# ========== 长期记忆向量存储（独立 collection，与文档隔离）==========

def _get_memory_collection_name(user_id: str) -> str:
    """记忆专属 Collection 名称"""
    return f"memories_{user_id}"


def _get_memory_collection(user_id: str):
    """获取或创建用户的记忆 Collection"""
    client = _get_client()
    name = _get_memory_collection_name(user_id)
    try:
        return client.get_collection(name)
    except Exception:
        return client.create_collection(name)


def add_memory_vector(
    memory_id: str,
    user_id: str,
    title: str,
    summary: str,
    embedding: list[float],
) -> bool:
    """将一条记忆向量存入 ChromaDB

    Args:
        memory_id: 记忆记录 ID（与 DB 中 Memory.id 一致）
        user_id: 用户 ID
        title: 记忆标题
        summary: 记忆摘要（也作为向量检索的 document 内容）
        embedding: 摘要的向量

    Returns:
        是否成功
    """
    try:
        collection = _get_memory_collection(user_id)
        # 使用 upsert 支持幂等：重复 memory_id 时更新而非报错
        collection.upsert(
            ids=[memory_id],
            embeddings=[embedding],
            documents=[f"{title}\n{summary}"],
            metadatas=[{
                "memory_id": memory_id,
                "user_id": user_id,
                "title": title,
                "summary": summary,
            }],
        )
        logger.info(f"记忆向量已存储: memory_id={memory_id}, title={title}")
        return True
    except Exception as e:
        logger.error(f"存储记忆向量失败: {e}")
        return False


def search_memories(
    query_embedding: list[float],
    user_id: str,
    top_k: int = 3,
) -> list[dict]:
    """语义检索用户的历史记忆

    Args:
        query_embedding: 用户当前消息的向量
        user_id: 用户 ID
        top_k: 返回最相关的记忆数量

    Returns:
        [{memory_id, title, summary, score}, ...] 按相似度降序
    """
    collection = _get_memory_collection(user_id)
    try:
        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k,
            include=["metadatas", "documents", "distances"],
        )
    except Exception as e:
        logger.warning(f"检索记忆失败（可能 collection 不存在）: {e}")
        return []

    if not results or not results.get("ids") or not results["ids"][0]:
        return []

    docs = []
    ids_list = results["ids"][0]
    metas_list = results["metadatas"][0]
    distances_list = results["distances"][0]

    for i in range(len(ids_list)):
        meta = metas_list[i] if i < len(metas_list) else {}
        docs.append({
            "memory_id": meta.get("memory_id", ids_list[i]),
            "title": meta.get("title", ""),
            "summary": meta.get("summary", ""),
            "score": round(1 - distances_list[i], 4),
        })

    logger.info(f"记忆检索: 返回 {len(docs)} 条相关记忆")
    return docs


def delete_memory_vector(memory_id: str, user_id: str) -> bool:
    """从向量库中删除一条记忆"""
    collection = _get_memory_collection(user_id)
    try:
        collection.delete(ids=[memory_id])
        logger.info(f"已删除记忆向量: memory_id={memory_id}")
        return True
    except Exception as e:
        logger.warning(f"删除记忆向量失败: {e}")
        return False


def clear_memory_vectors(user_id: str) -> bool:
    """清空用户的所有记忆向量"""
    client = _get_client()
    name = _get_memory_collection_name(user_id)
    try:
        client.delete_collection(name)
        logger.info(f"已清空用户 {user_id} 的记忆向量库")
        return True
    except Exception as e:
        logger.warning(f"清空记忆向量库失败（可能不存在）: {e}")
        return False
