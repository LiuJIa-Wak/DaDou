"""小说项目 / 章节 — CRUD 接口路由"""

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy.orm import Session

from core.encryption import decrypt_api_key
from core.logger import logger
from core.utils import count_words
from rag.chroma_store import (
    delete_chapter_vectors,
    delete_project_memory_collection,
    delete_project_novel_collection,
)

from api.dependencies import get_current_user
from db.database import get_db
from db.models import Chapter, Project, User
from repositories import chapter_repo, project_repo
from schemas.chapter import (
    ChapterCreate,
    ChapterReorder,
    ChapterResponse,
    ChapterUpdate,
)
from schemas.project import ProjectCreate, ProjectResponse, ProjectUpdate
from services.chapter_compress import COMPRESS_MIN_CHARS, content_hash
from services.chapter_lifecycle import (
    compress_chapter_async,
    on_chapter_completed,
    refresh_plot_summary_async,
)

router = APIRouter(prefix="/api", tags=["novel"])


# ================================================================
# 项目 CRUD
# ================================================================

@router.post("/projects", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(
    body: ProjectCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """创建小说项目"""
    project = project_repo.create(
        db,
        user_id=current_user.id,
        title=body.title,
        genre=body.genre,
        synopsis=body.synopsis,
        word_count_target=body.word_count_target,
    )
    return _project_to_response(project, db)


@router.get("/projects", response_model=list[ProjectResponse])
def list_projects(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取项目列表（按更新时间倒序）"""
    projects = project_repo.list_by_user(db, current_user.id)
    return [_project_to_response(p, db) for p in projects]


@router.get("/projects/{project_id}", response_model=ProjectResponse)
def get_project(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取项目详情"""
    project = project_repo.get_by_id(db, project_id, current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    return _project_to_response(project, db)


@router.put("/projects/{project_id}", response_model=ProjectResponse)
def update_project(
    project_id: str,
    body: ProjectUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """更新项目"""
    project = project_repo.get_by_id(db, project_id, current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    project = project_repo.update(
        db, project,
        title=body.title,
        genre=body.genre,
        synopsis=body.synopsis,
        word_count_target=body.word_count_target,
    )
    return _project_to_response(project, db)


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """删除项目（级联删除所有章节、写作会话）"""
    project = project_repo.get_by_id(db, project_id, current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    project_repo.delete(db, project)
    # 清理向量库
    delete_project_novel_collection(project_id)
    delete_project_memory_collection(project_id)


# ================================================================
# 章节 CRUD
# ================================================================

@router.post(
    "/projects/{project_id}/chapters",
    response_model=ChapterResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_chapter(
    project_id: str,
    body: ChapterCreate,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """创建章节；传入 finalize_chapter_id 时把上一章定稿（更新剧情摘要 + 抽取长期记忆）"""
    project = project_repo.get_by_id(db, project_id, current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")

    chapter = chapter_repo.create(db, project_id=project_id, title=body.title)

    # 新建章节 = 上一章定稿 → 异步更新剧情摘要 + 抽取长期记忆
    if body.finalize_chapter_id:
        api_key = decrypt_api_key(current_user.api_key) if current_user.api_key else None
        base_url = current_user.api_base_url or None
        background_tasks.add_task(
            on_chapter_completed,
            project_id,
            body.finalize_chapter_id,
            api_key,
            base_url,
        )
        logger.info(f"新建章节，上一章 {body.finalize_chapter_id} 已定稿，调度记忆更新")

    return _chapter_to_response(chapter)


@router.get("/projects/{project_id}/chapters", response_model=list[ChapterResponse])
def list_chapters(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取章节列表（按 sort_order 升序）"""
    project = project_repo.get_by_id(db, project_id, current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    chapters = chapter_repo.list_by_project(db, project_id)
    return [_chapter_to_response(c) for c in chapters]


@router.get("/projects/{project_id}/chapters/{chapter_id}", response_model=ChapterResponse)
def get_chapter(
    project_id: str,
    chapter_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """获取章节详情（含完整正文）"""
    project = project_repo.get_by_id(db, project_id, current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    chapter = chapter_repo.get_by_id(db, chapter_id, project_id)
    if not chapter:
        raise HTTPException(status_code=404, detail="章节不存在")
    return _chapter_to_response(chapter)


@router.put("/projects/{project_id}/chapters/{chapter_id}", response_model=ChapterResponse)
def update_chapter(
    project_id: str,
    chapter_id: str,
    body: ChapterUpdate,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """保存章节（自动统计字数）"""
    project = project_repo.get_by_id(db, project_id, current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    chapter = chapter_repo.get_by_id(db, chapter_id, project_id)
    if not chapter:
        raise HTTPException(status_code=404, detail="章节不存在")

    kwargs: dict = {}
    if body.title is not None:
        kwargs["title"] = body.title
    if body.content is not None:
        kwargs["content"] = body.content
        kwargs["word_count"] = count_words(body.content)

        api_key = decrypt_api_key(current_user.api_key) if current_user.api_key else None
        base_url = current_user.api_base_url or None

        # 变更检测：正文自上次压缩后没变就不重压，变了则先失效旧压缩再后台异步重压
        new_hash = content_hash(body.content)
        content_changed = chapter.content_compressed_hash != new_hash
        if content_changed:
            chapter.content_compressed = None  # 立即失效，防止 stream 读到过期压缩版
            if len(body.content) < COMPRESS_MIN_CHARS:
                # 短章无需压缩，直接标记已处理，避免每次保存都调度后台任务
                chapter.content_compressed_hash = new_hash
            else:
                chapter.content_compressed_hash = None
                background_tasks.add_task(
                    compress_chapter_async,
                    project_id,
                    chapter_id,
                    api_key,
                    base_url,
                )

        # 切回已定稿旧章修改：正文变化 → 后台刷新剧情摘要（增量压缩并入）
        if content_changed and chapter.is_finalized:
            background_tasks.add_task(
                refresh_plot_summary_async,
                project_id,
                chapter_id,
                api_key,
                base_url,
            )

    chapter = chapter_repo.update(db, chapter, **kwargs)

    return _chapter_to_response(chapter)


@router.patch("/projects/{project_id}/chapters/reorder", response_model=list[ChapterResponse])
def reorder_chapters(
    project_id: str,
    body: ChapterReorder,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """拖拽排序章节"""
    project = project_repo.get_by_id(db, project_id, current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    chapters = chapter_repo.reorder(db, project_id, body.order)
    return [_chapter_to_response(c) for c in chapters]


@router.delete(
    "/projects/{project_id}/chapters/{chapter_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_chapter(
    project_id: str,
    chapter_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """删除章节"""
    project = project_repo.get_by_id(db, project_id, current_user.id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    chapter = chapter_repo.get_by_id(db, chapter_id, project_id)
    if not chapter:
        raise HTTPException(status_code=404, detail="章节不存在")
    chapter_repo.delete(db, chapter)
    # 清理向量索引
    delete_chapter_vectors(project_id, chapter_id)


# ================================================================
# 响应格式化
# ================================================================

def _project_to_response(p: Project, db: Session) -> ProjectResponse:
    ch_count, total_wc = project_repo.get_stats(db, p.id)
    return ProjectResponse(
        id=p.id,
        title=p.title,
        genre=p.genre,
        synopsis=p.synopsis,
        word_count_target=p.word_count_target or 0,
        chapter_count=ch_count,
        total_words=total_wc,
        created_at=p.created_at.isoformat() if p.created_at else "",
        updated_at=p.updated_at.isoformat() if p.updated_at else "",
    )


def _chapter_to_response(c: Chapter) -> ChapterResponse:
    return ChapterResponse(
        id=c.id,
        project_id=c.project_id,
        title=c.title,
        content=c.content or "",
        word_count=c.word_count or 0,
        sort_order=c.sort_order or 0,
        created_at=c.created_at.isoformat() if c.created_at else "",
        updated_at=c.updated_at.isoformat() if c.updated_at else "",
    )
