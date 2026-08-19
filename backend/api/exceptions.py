"""全局异常处理器"""

from fastapi import Request
from fastapi.responses import JSONResponse

from core.config import settings
from core.logger import logger


async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """兜底所有未捕获异常，避免堆栈信息泄露到前端"""
    logger.error(
        f"未处理异常: {request.method} {request.url.path} — {exc}",
        exc_info=True,
    )

    if settings.DEBUG:
        return JSONResponse(
            status_code=500,
            content={
                "detail": str(exc),
                "type": type(exc).__name__,
            },
        )
    return JSONResponse(
        status_code=500,
        content={"detail": "服务器内部错误"},
    )
