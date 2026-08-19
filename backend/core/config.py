"""核心配置 — 读取 .env 环境变量"""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # 服务
    APP_NAME: str = "DaDou"
    APP_VERSION: str = "0.1.0"
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    DEBUG: bool = True

    # JWT
    JWT_SECRET_KEY: str = "change-me"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440  # 24小时

    # DashScope
    DASHSCOPE_API_KEY: str = ""
    DASHSCOPE_BASE_URL: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    QWEN_MODEL: str = "qwen-plus"
    QWEN_EMBEDDING_MODEL: str = "text-embedding-v3"

    # MySQL（默认值；.env 里可覆盖为其他连接串）
    DATABASE_URL: str = "mysql+pymysql://root:1234@localhost:3306/dadou?charset=utf8mb4"

    # ChromaDB
    CHROMA_PERSIST_DIR: str = "./data/chroma"

    # 文件上传
    UPLOAD_DIR: str = "./uploads"
    MAX_UPLOAD_SIZE_MB: int = 50

    # 加密密钥
    ENCRYPTION_KEY: str = "change-me"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"

    # 切片参数
    CHUNK_SIZE: int = 500  # 每块字符数
    CHUNK_OVERLAP: int = 50  # 块间重叠字符数


settings = Settings()
