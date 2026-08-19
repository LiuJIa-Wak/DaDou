"""章节生命周期服务 — 定稿 / 保存 / 切回旧章后的后台任务

- 定稿：标记 is_finalized → 向量索引 → 更新剧情摘要 → 抽取长期记忆
- 切回已定稿旧章修改：刷新该章剧情摘要
- 保存：异步去噪压缩正文
"""

from core.logger import logger
from db.database import SessionLocal
from rag.chroma_store import index_chapter
from repositories import chapter_repo
from services.chapter_compress import compress_chapter, content_hash
from services.long_term_memory import extract_long_term_memory
from services.plot_memory import update_plot_summary


def on_chapter_completed(
    project_id: str,
    chapter_id: str,
    api_key: str | None,
    base_url: str | None,
):
    """章节定稿后异步：更新滚动剧情摘要 + 抽取长期记忆"""
    db = SessionLocal()
    try:
        chapter = chapter_repo.get_by_id(db, chapter_id, project_id)
        if not chapter:
            logger.warning(f"定稿章节不存在: {chapter_id}")
            return

        content = chapter.content or ""

        # 标记定稿（切回旧章修改后据此判断是否需要刷新剧情摘要）
        chapter.is_finalized = True
        db.commit()

        # 定稿时向量化索引到 ChromaDB（供后续章节 RAG 检索）
        try:
            index_chapter(project_id, chapter_id, chapter.title, content)
        except Exception as e:
            logger.warning(f"章节定稿向量化失败: {e}")

        update_plot_summary(
            project_id, chapter.title, content, db,
            api_key=api_key, base_url=base_url,
        )
        extract_long_term_memory(
            project_id, chapter.title, content, db,
            api_key=api_key, base_url=base_url,
        )
    except Exception as e:
        logger.error(f"章节定稿后的记忆更新失败: {e}")
    finally:
        db.close()


def refresh_plot_summary_async(
    project_id: str,
    chapter_id: str,
    api_key: str | None,
    base_url: str | None,
):
    """切回已定稿旧章修改后，后台刷新该章剧情摘要（增量压缩并入）"""
    db = SessionLocal()
    try:
        chapter = chapter_repo.get_by_id(db, chapter_id, project_id)
        if not chapter or not chapter.is_finalized:
            return

        update_plot_summary(
            project_id, chapter.title, chapter.content or "", db,
            api_key=api_key, base_url=base_url,
        )
    except Exception as e:
        logger.error(f"切回旧章刷新剧情摘要失败: {e}")
    finally:
        db.close()


def compress_chapter_async(
    project_id: str,
    chapter_id: str,
    api_key: str | None,
    base_url: str | None,
):
    """章节保存后异步去噪压缩：不阻塞保存请求，压缩完写回 content_compressed。

    变更检测在保存时完成（正文没变不会调度本任务），这里只负责压缩当前正文。
    """
    db = SessionLocal()
    try:
        chapter = chapter_repo.get_by_id(db, chapter_id, project_id)
        if not chapter:
            return
        content = chapter.content or ""
        result = compress_chapter(content, api_key, base_url)

        # 防并发：压缩期间若正文又被改（又一次保存），丢弃本次结果，交给更新的任务
        db.refresh(chapter)
        if (chapter.content or "") != content:
            logger.info(f"压缩期间章节正文已变更，丢弃本次结果: {chapter_id}")
            return

        chapter.content_compressed = result
        # 只有压缩成功才落指纹；失败/短章留 None，下次保存重试
        chapter.content_compressed_hash = content_hash(content) if result else None
        db.commit()
        if result:
            logger.info(f"章节异步压缩完成: {chapter_id}，压缩为 {len(result)} 字")
        else:
            logger.info(f"章节异步压缩完成: {chapter_id}，短章或失败，回退原文")
    except Exception as e:
        logger.warning(f"章节异步压缩失败: {e}")
    finally:
        db.close()
