"""Repository 层 — 统一导出

所有数据库操作通过 Repository 访问，消解直接的 db.query() 调用。
使用方式: from repositories import user_repo; user_repo.get_by_id(db, uid)
"""
