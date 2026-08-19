"""DaDou 小说写作助手 — 程序入口"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text

from core.config import settings
from core.logger import logger
from db.database import Base, engine


def _run_migrations():
    """开发期轻量迁移（无 Alembic）：删除已废弃的字段"""
    inspector = inspect(engine)
    if "chapters" not in inspector.get_table_names():
        return
    columns = {col["name"] for col in inspector.get_columns("chapters")}
    if "status" in columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE chapters DROP COLUMN status"))
        logger.info("迁移：已删除废弃字段 chapters.status")
    if "content_compressed" not in columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE chapters ADD COLUMN content_compressed TEXT NULL"))
        logger.info("迁移：已新增字段 chapters.content_compressed")
    if "content_compressed_hash" not in columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE chapters ADD COLUMN content_compressed_hash VARCHAR(64) NULL"))
        logger.info("迁移：已新增字段 chapters.content_compressed_hash")
    if "is_finalized" not in columns:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE chapters ADD COLUMN is_finalized BOOLEAN NOT NULL DEFAULT 0"))
        logger.info("迁移：已新增字段 chapters.is_finalized")

    if "writing_messages" in inspector.get_table_names():
        msg_columns = {col["name"] for col in inspector.get_columns("writing_messages")}
        if "thinking" not in msg_columns:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE writing_messages ADD COLUMN thinking TEXT NULL"))
            logger.info("迁移：已新增字段 writing_messages.thinking")

    if "writing_sessions" in inspector.get_table_names():
        sess_columns = {col["name"] for col in inspector.get_columns("writing_sessions")}
        if "rolling_summary" not in sess_columns:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE writing_sessions ADD COLUMN rolling_summary TEXT NULL"))
            logger.info("迁移：已新增字段 writing_sessions.rolling_summary")
        if "rolling_summary_upto_id" not in sess_columns:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE writing_sessions ADD COLUMN rolling_summary_upto_id VARCHAR(32) NULL"))
            logger.info("迁移：已新增字段 writing_sessions.rolling_summary_upto_id")

    if "writing_memories" in inspector.get_table_names():
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE writing_memories"))
        logger.info("迁移：已删除废弃表 writing_memories（会话记忆改为滚动摘要）")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期：启动时迁移并创建表，关闭时清理资源"""
    logger.info("正在初始化数据库表...")
    _run_migrations()
    Base.metadata.create_all(bind=engine)
    logger.info("数据库表初始化完成")
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    lifespan=lifespan,
)

# CORS 中间件
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ========== 全局异常处理器 ==========
from api.exceptions import global_exception_handler  # noqa: E402

app.add_exception_handler(Exception, global_exception_handler)

# ========== 注册路由 ==========
from api.auth import router as auth_router        # noqa: E402
from api.memory_api import router as memory_router  # noqa: E402
from api.novel_api import router as novel_router   # noqa: E402
from api.tools_api import router as tools_router   # noqa: E402
from api.writing_api import router as writing_router  # noqa: E402

app.include_router(auth_router)      # /api/auth
app.include_router(memory_router)    # /api/projects/{id}/graph|long-term-memory
app.include_router(novel_router)     # /api/projects, /api/projects/{id}/chapters
app.include_router(writing_router)   # /api/writing
app.include_router(tools_router)     # /api/tools


@app.get("/health")
async def health_check():
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG,
    )
