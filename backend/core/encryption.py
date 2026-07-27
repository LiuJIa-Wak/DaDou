"""API Key 加密存储 — 使用 Fernet 对称加密"""

from cryptography.fernet import Fernet

from core.config import settings


def _get_fernet() -> Fernet:
    """从配置密钥生成 Fernet 实例

    Fernet 要求密钥为 32 字节 base64-urlsafe 编码。
    如果配置值不符合要求，自动转换。
    """
    import base64
    import hashlib

    key = settings.ENCRYPTION_KEY.encode("utf-8")
    # 使用 SHA256 派生 32 字节密钥
    derived = hashlib.sha256(key).digest()
    fernet_key = base64.urlsafe_b64encode(derived)
    return Fernet(fernet_key)


def encrypt_api_key(plain_text: str) -> str:
    """加密 API Key"""
    if not plain_text:
        return ""
    f = _get_fernet()
    return f.encrypt(plain_text.encode("utf-8")).decode("utf-8")


def decrypt_api_key(cipher_text: str) -> str:
    """解密 API Key"""
    if not cipher_text:
        return ""
    f = _get_fernet()
    return f.decrypt(cipher_text.encode("utf-8")).decode("utf-8")
