"""长期记忆服务 — 抽取小说设定（人物 / 关系 / 机制 / 装备 / 背景）

章节标记「已完成」时，从正文中抽取需长期保存的设定：
- 抽取前先对照已有长期记忆，避免重复添加
- 已存在则合并更新（upsert by name / 关系三元组）
- 每条 ≤100 字，存入 SQL 并向量化到 Chroma（memory_{project_id}）
"""

import json

from sqlalchemy.orm import Session

from core.llm_client import llm_tool_call
from core.logger import logger
from rag.chroma_store import index_memory
from repositories import memory_repo

# 参与抽取的章节内容上限（字，取末段）
CHAPTER_CONTENT_LIMIT = 6000
# 设定类别
VALID_CATEGORIES = {"setting", "mechanism", "background"}

EXTRACT_PROMPT = """你是小说长期记忆抽取助手。请从新完成的章节中抽取需要长期保存的设定。

## 抽取范围（每条描述/内容 ≤100 字）
1. 人物（characters）：新出现或发生重要变化的人物，name=人物名，description=人物设定（性格/外貌/能力）
2. 人物关系（relations）：人物之间的关系，source_name / target_name=两个人物名，relation=关系类型（师徒/夫妻/敌人等），description=关系说明
3. 小说设定（category="setting"）：剧情相关的重要设定
4. 硬性机制（category="mechanism"）：世界观运行规则、能力/修炼体系
5. 小说背景（category="background"）：时代、地理、势力等背景信息

## 已有长期记忆（抽取时先对照）
{existing}

## 规则
- 如果某个人物 / 关系 / 设定在「已有长期记忆」里已存在，请沿用相同名称并在原基础上合并更新，不要重复新增
- 没有新设定的类别返回空数组
- 只抽取章节中明确出现的信息，不要推断、脑补或扩写
- 只输出纯 JSON，不要 markdown 代码块标记

## 输出格式
{{"characters": [{{"name": "", "description": ""}}], "relations": [{{"source_name": "", "target_name": "", "relation": "", "description": ""}}], "settings": [{{"category": "setting|mechanism|background", "name": "", "content": ""}}]}}"""


def extract_long_term_memory(
    project_id: str,
    chapter_title: str,
    chapter_content: str,
    db: Session,
    api_key: str | None = None,
    base_url: str | None = None,
) -> tuple[int, int] | None:
    """章节完成时抽取长期记忆

    Returns: (新增数量, 更新数量)，失败返回 None
    """
    if not chapter_content.strip():
        return (0, 0)

    # 1. 读取已有长期记忆（用于去重 + 合并）
    existing_text = _format_existing(
        memory_repo.list_characters(db, project_id),
        memory_repo.list_relations(db, project_id),
        memory_repo.list_story_settings(db, project_id),
    )

    # 2. 截取章节末段
    snippet = chapter_content[-CHAPTER_CONTENT_LIMIT:]
    if len(chapter_content) > CHAPTER_CONTENT_LIMIT:
        snippet = f"（前文省略）\n{snippet}"

    user_text = f"## 新完成的章节：{chapter_title}\n{snippet}"
    prompt = EXTRACT_PROMPT.format(existing=existing_text)

    # 3. LLM 抽取
    try:
        result = llm_tool_call(
            system_prompt=prompt,
            user_text=user_text,
            api_key=api_key,
            base_url=base_url,
        )
    except Exception as e:
        logger.error(f"长期记忆抽取失败: {e}")
        return None

    # 4. 解析 JSON（清理 markdown 代码块）
    data = _parse_json(result or "")
    if data is None:
        return None

    # 5. 应用 upsert
    return _apply_extraction(project_id, data, db)


# ============================================================
# 私有辅助
# ============================================================

def _format_existing(chars, relations, settings) -> str:
    lines: list[str] = []
    if chars:
        lines.append("【人物】")
        for c in chars:
            lines.append(f"- {c.name}：{c.description}")
    if relations:
        lines.append("【人物关系】")
        for r in relations:
            lines.append(f"- {r.source_name} -{r.relation}-> {r.target_name}：{r.description}")
    if settings:
        lines.append("【设定】")
        for s in settings:
            lines.append(f"- [{s.category}] {s.name}：{s.content}")
    return "\n".join(lines) if lines else "（暂无）"


def _parse_json(raw: str) -> dict | None:
    """清理 markdown 代码块并解析 JSON"""
    content = raw.strip()
    if content.startswith("```"):
        content = content.split("\n", 1)[-1] if "\n" in content else content
        content = content.rsplit("```", 1)[0] if content.endswith("```") else content
        content = content.strip()

    try:
        return json.loads(content)
    except json.JSONDecodeError as e:
        logger.error(f"长期记忆 JSON 解析失败: {e}\n原始内容: {raw[:500]}")
        return None


def _apply_extraction(project_id: str, data: dict, db: Session) -> tuple[int, int]:
    """把 LLM 抽取结果 upsert 到 SQL + 向量库"""
    created = 0
    updated = 0

    # 人物
    for item in data.get("characters", []):
        name = str(item.get("name", "")).strip()
        desc = str(item.get("description", "")).strip()
        if not name or not desc:
            continue
        existing = memory_repo.get_character_by_name(db, project_id, name)
        if existing:
            ch = memory_repo.update_character(db, existing, desc)
            updated += 1
        else:
            ch = memory_repo.create_character(db, project_id, name, desc)
            created += 1
        _index_memory(project_id, ch.id, "character", name, f"{name}：{desc}")

    # 人物关系
    for item in data.get("relations", []):
        source = str(item.get("source_name", "")).strip()
        target = str(item.get("target_name", "")).strip()
        relation = str(item.get("relation", "")).strip()
        desc = str(item.get("description", "")).strip()
        if not source or not target or not relation:
            continue
        existing = memory_repo.get_relation_by_triple(db, project_id, source, target)
        if existing:
            rel = memory_repo.update_relation(db, existing, relation, desc)
            updated += 1
        else:
            rel = memory_repo.create_relation(db, project_id, source, target, relation, desc)
            created += 1
        _index_memory(
            project_id, rel.id, "relation", f"{source}-{target}",
            f"{source}与{target}的关系：{relation}。{desc}",
        )

    # 设定
    for item in data.get("settings", []):
        category = str(item.get("category", "setting")).strip()
        name = str(item.get("name", "")).strip()
        content = str(item.get("content", "")).strip()
        if not name or not content:
            continue
        if category not in VALID_CATEGORIES:
            category = "setting"
        existing = memory_repo.get_story_setting_by_name(db, project_id, name)
        if existing:
            st = memory_repo.update_story_setting(db, existing, content)
            updated += 1
        else:
            st = memory_repo.create_story_setting(db, project_id, category, name, content)
            created += 1
        _index_memory(project_id, st.id, "setting", name, f"{name}：{content}")

    logger.info(f"长期记忆抽取完成: 新增 {created} 条, 更新 {updated} 条")
    return (created, updated)


def _index_memory(project_id: str, sql_id: str, entity_type: str, name: str, text: str) -> None:
    try:
        index_memory(project_id, sql_id, entity_type, name, text)
    except Exception as e:
        logger.warning(f"长期记忆向量化失败（不影响 SQL 存储）: {e}")
