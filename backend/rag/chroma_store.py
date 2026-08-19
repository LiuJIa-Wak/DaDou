"""ChromaDB 向量存储 — 章节内容 RAG 检索"""

import os
from typing import Any

import chromadb
from chromadb.config import Settings as ChromaSettings

from core.config import settings
from core.logger import logger
from rag.document_processor import chunk_text
from rag.embedding import get_embeddings, get_single_embedding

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


# ================================================================
# 章节向量存储（小说内容 RAG）
# ================================================================

def _get_novel_collection_name(project_id: str) -> str:
    """小说项目专属 Collection 名称"""
    return f"novel_{project_id}"


def _get_novel_collection(project_id: str):
    """获取或创建小说项目的 Collection"""
    client = _get_client()
    name = _get_novel_collection_name(project_id)
    try:
        return client.get_collection(name)
    except Exception:
        return client.create_collection(name)


def index_chapter(project_id: str, chapter_id: str, title: str, content: str) -> int:
    """章节保存时自动向量化索引

    500 字切片 → embedding → novel_{project_id} collection

    Returns: 切片数量
    """
    if not content.strip():
        return 0

    chunks = chunk_text(content)
    if not chunks:
        return 0

    embeddings = get_embeddings(chunks)
    if embeddings is None:
        logger.error(f"章节向量化失败: chapter_id={chapter_id}")
        return 0

    collection = _get_novel_collection(project_id)

    # 先删除旧切片（幂等更新）
    try:
        old = collection.get(where={"chapter_id": chapter_id})
        if old and old.get("ids"):
            collection.delete(ids=old["ids"])
    except Exception:
        pass

    chunk_ids = [f"{chapter_id}_{i}" for i in range(len(chunks))]
    metadatas = [
        {"chapter_id": chapter_id, "chunk_index": i, "source": title}
        for i in range(len(chunks))
    ]
    collection.add(
        ids=chunk_ids,
        embeddings=embeddings,
        documents=chunks,
        metadatas=metadatas,
    )
    logger.info(f"章节索引: {title} → {len(chunks)} 个切片")
    return len(chunks)


def delete_chapter_vectors(project_id: str, chapter_id: str) -> bool:
    """删除章节的所有向量切片"""
    collection = _get_novel_collection(project_id)
    try:
        old = collection.get(where={"chapter_id": chapter_id})
        if old and old.get("ids"):
            collection.delete(ids=old["ids"])
            return True
    except Exception as e:
        logger.warning(f"删除章节向量失败: {e}")
    return False


def delete_project_novel_collection(project_id: str) -> bool:
    """删除整个项目的章节向量 collection"""
    client = _get_client()
    name = _get_novel_collection_name(project_id)
    try:
        client.delete_collection(name)
        return True
    except Exception as e:
        logger.warning(f"删除项目向量库失败: {e}")
        return False


# ================================================================
# 长期记忆向量存储（人物/关系/设定）
# ================================================================

def _get_memory_collection_name(project_id: str) -> str:
    """项目专属长期记忆 Collection 名称"""
    return f"memory_{project_id}"


def _get_memory_collection(project_id: str):
    """获取或创建项目长期记忆 Collection"""
    client = _get_client()
    name = _get_memory_collection_name(project_id)
    try:
        return client.get_collection(name)
    except Exception:
        return client.create_collection(name)


def index_memory(
    project_id: str,
    sql_id: str,
    entity_type: str,
    name: str,
    text: str,
) -> bool:
    """向量化一条长期记忆（幂等：先删旧向量再写入）

    entity_type: character / relation / setting
    text: 用于向量化的文本（名称 + 描述/内容）
    """
    if not text.strip():
        return False

    embedding = get_single_embedding(text)
    if embedding is None:
        logger.error(f"长期记忆向量化失败: sql_id={sql_id}")
        return False

    collection = _get_memory_collection(project_id)

    # 幂等：删除旧向量
    try:
        old = collection.get(where={"sql_id": sql_id})
        if old and old.get("ids"):
            collection.delete(ids=old["ids"])
    except Exception:
        pass

    collection.add(
        ids=[f"{entity_type}_{sql_id}"],
        embeddings=[embedding],
        documents=[text],
        metadatas=[{
            "sql_id": sql_id,
            "entity_type": entity_type,
            "name": name,
        }],
    )
    return True


# 长期记忆检索相似度阈值（score = 1 - L2 距离，越大越相似）
# 低于此阈值的记忆视为与用户输入不相关，不注入 system prompt
MEMORY_SCORE_THRESHOLD = 0.5


def search_memories(
    query: str,
    project_id: str,
    top_k: int = 8,
    query_embedding: list[float] | None = None,
) -> list[dict]:
    """语义检索项目长期记忆

    query_embedding: 预计算的 query 向量；与 search_chapters 共用同一条 query 时，
    由调用方算一次后传入，避免重复调用 embedding API。不传则内部自行计算。

    Returns: [{sql_id, entity_type, name, content, score}, ...]
    """
    if not query:
        return []

    if query_embedding is None:
        query_embedding = get_single_embedding(query)
    if query_embedding is None:
        return []

    collection = _get_memory_collection(project_id)
    try:
        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=min(top_k, 50),
            include=["documents", "metadatas", "distances"],
        )
    except Exception:
        return []

    if not results or not results.get("ids") or not results["ids"][0]:
        return []

    docs = []
    ids_list = results["ids"][0]
    docs_list = results["documents"][0]
    metas_list = results["metadatas"][0]
    distances_list = results["distances"][0]

    for i in range(len(ids_list)):
        meta = metas_list[i] if i < len(metas_list) else {}
        score = round(1 - distances_list[i], 4)
        # 相似度阈值过滤：低于阈值视为不相关，不注入（避免无关记忆污染 prompt）
        if score < MEMORY_SCORE_THRESHOLD:
            continue
        docs.append({
            "sql_id": meta.get("sql_id", ""),
            "entity_type": meta.get("entity_type", ""),
            "name": meta.get("name", ""),
            "content": docs_list[i] if docs_list[i] else "",
            "score": score,
        })

    return docs


def delete_memory_vector(project_id: str, sql_id: str) -> bool:
    """删除单条长期记忆向量"""
    collection = _get_memory_collection(project_id)
    try:
        old = collection.get(where={"sql_id": sql_id})
        if old and old.get("ids"):
            collection.delete(ids=old["ids"])
            return True
    except Exception as e:
        logger.warning(f"删除长期记忆向量失败: {e}")
    return False


def delete_project_memory_collection(project_id: str) -> bool:
    """删除整个项目的长期记忆 collection"""
    client = _get_client()
    name = _get_memory_collection_name(project_id)
    try:
        client.delete_collection(name)
        return True
    except Exception as e:
        logger.warning(f"删除项目长期记忆库失败: {e}")
        return False


def search_chapters(
    query: str,
    project_id: str,
    exclude_chapter_id: str | None = None,
    top_k: int = 3,
    query_embedding: list[float] | None = None,
) -> list[dict]:
    """语义检索小说其他章节内容

    排除当前章节（已完整注入 context），只搜索其他章节。
    query_embedding: 预计算的 query 向量，与 search_memories 共用，避免重复调用。

    Returns: [{chapter_id, chunk_index, content, source, score}, ...]
    """
    if not query:
        return []

    if query_embedding is None:
        query_embedding = get_single_embedding(query)
    if query_embedding is None:
        return []

    collection = _get_novel_collection(project_id)
    try:
        results = collection.query(
            query_embeddings=[query_embedding],
            n_results=min(top_k + 1, 50),  # 多取一个，可能排除当前章节
            include=["documents", "metadatas", "distances"],
        )
    except Exception:
        return []

    if not results or not results.get("ids") or not results["ids"][0]:
        return []

    docs = []
    ids_list = results["ids"][0]
    docs_list = results["documents"][0]
    metas_list = results["metadatas"][0]
    distances_list = results["distances"][0]

    for i in range(len(ids_list)):
        meta = metas_list[i] if i < len(metas_list) else {}
        # 排除当前章节
        if exclude_chapter_id and meta.get("chapter_id") == exclude_chapter_id:
            continue
        docs.append({
            "chapter_id": meta.get("chapter_id", ""),
            "chunk_index": meta.get("chunk_index", i),
            "content": docs_list[i] if docs_list[i] else "",
            "source": meta.get("source", ""),
            "score": round(1 - distances_list[i], 4),
        })
        if len(docs) >= top_k:
            break

    if docs:
        logger.info(f"章节RAG检索: 项目={project_id}, 命中 {len(docs)} 条")
    return docs
