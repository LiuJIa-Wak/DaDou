# -*- coding: utf-8 -*-
"""单元测试 - 小说写作助手核心模块"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from db.database import SessionLocal
from db.models import Chapter, Project
from repositories import (
    user_repo, project_repo,
    chapter_repo, session_repo,
)
from core.utils import count_words
from services.context_builder import (
    build_writing_context,
    _format_chapter_context,
)
from services.plot_memory import format_plot_injection
from services.writing_memory_service import format_summary_injection
from core.security import hash_password, verify_password, create_access_token, decode_access_token
from core.encryption import encrypt_api_key, decrypt_api_key

errors = []


def check(name, condition, detail=""):
    if condition:
        print(f"  OK  {name}")
    else:
        errors.append(f"  FAIL  {name}: {detail}")
        print(f"  FAIL  {name}: {detail}")


# ================================================================
# 1. Security
# ================================================================
print("=== 1. Security ===")

pwd = hash_password("test123")
check("hash_password generates hash", pwd != "test123" and pwd.startswith("$2"))
check("verify_password correct", verify_password("test123", pwd))
check("verify_password wrong", not verify_password("wrong", pwd))

token = create_access_token({"sub": "user123"})
check("create_access_token", bool(token))
payload = decode_access_token(token)
check("decode_access_token ok", payload is not None and payload.get("sub") == "user123")
check("decode bad token", decode_access_token("bad.token.here") is None)

# ================================================================
# 2. Encryption
# ================================================================
print("=== 2. Encryption ===")

encrypted = encrypt_api_key("sk-test-key-12345")
check("encrypt produces different string", encrypted != "sk-test-key-12345" and len(encrypted) > 20)
decrypted = decrypt_api_key(encrypted)
check("decrypt matches original", decrypted == "sk-test-key-12345")
check("encrypt empty returns empty", encrypt_api_key("") == "")
check("decrypt empty returns empty", decrypt_api_key("") == "")

# ================================================================
# 3. Repository Layer (新模型)
# ================================================================
print("=== 3. Repository Layer ===")

db = SessionLocal()
try:
    # --- User ---
    existing = user_repo.get_by_username(db, "__test_user__")
    if existing:
        db.delete(existing)
        db.commit()

    user = user_repo.create(db, "__test_user__", hash_password("test"))
    check("user_repo.create", user.id is not None and len(user.id) == 32)
    check("user_repo.get_by_username", user_repo.get_by_username(db, "__test_user__") is not None)
    check("user_repo.get_by_id", user_repo.get_by_id(db, user.id) is not None)

    uid = user.id

    # --- Project ---
    project = project_repo.create(db, uid, "测试小说", genre="玄幻",
                                  synopsis="一个测试项目", word_count_target=100000)
    check("project_repo.create", project.id is not None)
    check("project_repo.get_by_id", project_repo.get_by_id(db, project.id, uid) is not None)

    projects = project_repo.list_by_user(db, uid)
    check("project_repo.list_by_user", len(projects) >= 1)

    ch_count, total_wc = project_repo.get_stats(db, project.id)
    check("project_repo.get_stats", ch_count == 0 and total_wc == 0)

    # --- Chapter ---
    chapter = chapter_repo.create(db, project.id, "第一章 觉醒")
    check("chapter_repo.create", chapter.id is not None and chapter.sort_order == 0)
    check("chapter_repo.get_by_id", chapter_repo.get_by_id(db, chapter.id, project.id) is not None)

    chapters = chapter_repo.list_by_project(db, project.id)
    check("chapter_repo.list_by_project", len(chapters) == 1)

    chapter2 = chapter_repo.create(db, project.id, "第二章 觉醒之日")
    check("chapter_repo.create auto sort_order", chapter2.sort_order == 1)

    # 拖拽排序
    reordered = chapter_repo.reorder(db, project.id, [chapter2.id, chapter.id])
    check("chapter_repo.reorder count", len(reordered) == 2)
    check("chapter_repo.reorder first", reordered[0].sort_order == 0 and reordered[0].id == chapter2.id)

    # --- WritingSession ---
    sess = session_repo.create_session(db, uid, project.id, title="测试写作")
    check("session_repo.create_session", sess.id is not None)
    check("session_repo.get_session_by_id", session_repo.get_session_by_id(db, sess.id, uid) is not None)

    sessions = session_repo.list_sessions_by_project(db, project.id, uid)
    check("session_repo.list_sessions_by_project", len(sessions) == 1)

    msg = session_repo.create_message(db, sess.id, "user", "帮我续写")
    check("session_repo.create_message", msg.id is not None)

    msgs = session_repo.list_messages_by_session(db, sess.id)
    check("session_repo.list_messages_by_session", len(msgs) == 1)

    # --- Update chapter ---
    chapter = chapter_repo.update(db, chapter,
                                  content="天元大陆，青阳城。\n\n叶凡睁开双眼...",
                                  word_count=15)
    check("chapter_repo.update", chapter.word_count == 15)

    # --- Cleanup ---
    session_repo.delete_session(db, sess)
    check("session_repo.delete_session",
          session_repo.get_session_by_id(db, sess.id, uid) is None)

    chapter_repo.delete(db, chapter)
    chapter_repo.delete(db, chapter2)
    check("chapter_repo.delete", chapter_repo.get_by_id(db, chapter.id, project.id) is None)

    project_repo.delete(db, project)
    check("project_repo.delete", project_repo.get_by_id(db, project.id, uid) is None)

    db.delete(user)
    db.commit()

finally:
    db.close()

# ================================================================
# 4. Context Builder — 写作上下文
# ================================================================
print("=== 4. Context Builder ===")


class _MockProject:
    def __init__(self):
        self.title = "修仙传"
        self.genre = "玄幻"
        self.synopsis = "一个少年的修仙之路"


class _MockChapter:
    def __init__(self):
        self.title = "第一章 觉醒"
        self.content = "天元大陆，青阳城。" + "测试内容。" * 500
        self.content_compressed = None
        self.word_count = 3000


# 5.1 章节上下文格式化
ch = _MockChapter()
ctx = _format_chapter_context(ch)
check("chapter_context has title", "第一章 觉醒" in ctx)
check("chapter_context has word count", "3000" in ctx)

ctx_none = _format_chapter_context(None)
check("chapter_context none", "暂无选中章节" in ctx_none)

# 5.2 完整上下文
project = _MockProject()
result = build_writing_context(project, ch)
check("build_context has project title", "修仙传" in result)
check("build_context has genre", "玄幻" in result)
check("build_context has synopsis", "修仙之路" in result)
check("build_context has chapter", "第一章 觉醒" in result)
check("build_context has duties", "你的职责" in result)

# 5.3 字数统计
check("count_words chinese", count_words("你好世界") == 4)
check("count_words english", count_words("hello world") == 2)
check("count_words mixed", count_words("hello 世界") == 3)
check("count_words empty", count_words("") == 0)

# ================================================================
# 5. Rolling Summary — 滚动摘要格式化
# ================================================================
print("=== 5. Rolling Summary ===")

check("format empty summary", format_summary_injection("") == "")
check("format none summary", format_summary_injection(None) == "")
result = format_summary_injection("主角已确定复仇路线，世界观为东方玄幻")
check("format summary has header", "早前对话摘要" in result)
check("format summary has content", "复仇路线" in result)

# ================================================================
# 6. Plot Summary — 中期剧情摘要格式化
# ================================================================
print("=== 6. Plot Summary ===")

check("format empty plot", format_plot_injection("") == "")
check("format none plot", format_plot_injection(None) == "")
plot_result = format_plot_injection("主角觉醒血脉，踏上复仇之路")
check("format plot has header", "剧情进度" in plot_result)
check("format plot has content", "复仇之路" in plot_result)

# ================================================================
# Summary
# ================================================================
print()
print("=" * 50)
if errors:
    print(f"{len(errors)} FAILURES:")
    for e in errors:
        print(e)
else:
    print("ALL UNIT TESTS PASSED")
print("=" * 50)
