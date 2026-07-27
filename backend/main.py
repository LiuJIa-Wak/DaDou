"""DaDou Backend — 程序入口"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from core.config import settings
from core.logger import logger
from db.database import Base, engine


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期：启动时创建表，关闭时清理资源"""
    logger.info("正在初始化数据库表...")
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
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ========== 注册路由 ==========
from api.agent import router as agent_router  # noqa: E402
from api.auth import router as auth_router  # noqa: E402
from api.chat import router as chat_router  # noqa: E402
from api.memory_api import router as memory_router  # noqa: E402
from api.rag import router as rag_router  # noqa: E402
from api.tools_api import router as tools_router  # noqa: E402

app.include_router(auth_router)
app.include_router(agent_router)
app.include_router(chat_router)
app.include_router(memory_router)
app.include_router(rag_router)
app.include_router(tools_router)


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
