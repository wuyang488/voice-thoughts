"""
语音想法 - FastAPI 主应用
"""

import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Form, Depends, HTTPException, Query, Body
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from config import HOST, PORT, LLM_ENABLED
from models import (
    init_db, get_session, KnowledgeEntry, Task
)
from thought_processor import process_text

# ---------- 日志 ----------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("voice-thoughts")

# ---------- App ----------
app = FastAPI(title="语音想法", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ==================== 启动事件 ====================

@app.on_event("startup")
async def startup():
    await init_db()
    logger.info("✅ 数据库初始化完成")
    if LLM_ENABLED:
        logger.info("✅ LLM 模式已启用（DeepSeek API Key 已配置）")
    else:
        logger.info("ℹ️  未配置 LLM API Key，使用规则回退模式。配置 DEEPSEEK_API_KEY 以启用 AI 理解。")


# ==================== 文本提交与处理 ====================

@app.post("/api/texts/submit")
async def submit_text(
    data: dict = Body(...),
    session: AsyncSession = Depends(get_session)
):
    """提交语音转文字后的文本，自动分类归档"""
    text = (data.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "文本不能为空")

    logger.info(f"📝 收到文本: {text[:60]}...")

    try:
        # AI 理解分类
        result = await process_text(text)

        # 创建知识条目
        entry = KnowledgeEntry(
            title=result.title,
            summary=result.summary,
            category=result.category,
            subcategory=result.subcategory,
            tags=",".join(result.tags),
            full_text=text,
        )
        session.add(entry)
        await session.flush()

        # 创建待办任务
        task_count = 0
        for task_info in result.tasks:
            task_title, task_desc, task_priority, task_due_str = task_info
            if not task_title:
                continue
            try:
                due_date = _parse_due_date(task_due_str, datetime.now(timezone.utc))
            except Exception as e:
                logger.warning(f"日期解析失败: {task_due_str} -> {e}")
                due_date = None
            task = Task(
                knowledge_entry_id=entry.id,
                title=task_title,
                description=task_desc,
                priority=task_priority,
                due_date=due_date,
                source_recording_date=datetime.now(timezone.utc),
            )
            session.add(task)
            task_count += 1

        await session.commit()

        logger.info(f"✅ 保存完成: 标题='{result.title}', 分类={result.category}, 待办={task_count}个")

        return {
            "id": entry.id,
            "title": result.title,
            "category": result.category,
            "task_count": task_count,
            "message": "想法已保存"
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"❌ 保存失败: {e}", exc_info=True)
        raise HTTPException(500, f"保存失败: {str(e)}")


# ==================== 日期解析 ====================
    """解析自然语言中的截止日期"""
    if not due_str:
        return None

    base = base_time or datetime.now(timezone.utc)
    due_str = due_str.strip()

    today_map = {
        "今天": base,
        "今天下午": base.replace(hour=18, minute=0),
        "今天上午": base.replace(hour=12, minute=0),
        "明天": base + timedelta(days=1),
        "后天": base + timedelta(days=2),
    }

    weekday_map = {
        "周一": 0, "周二": 1, "周三": 2, "周四": 3, "周五": 4,
        "星期六": 5, "周日": 6,
        "下周一": 0, "下周二": 1, "下周三": 2, "下周四": 3, "下周五": 4,
    }

    for key, val in today_map.items():
        if key in due_str:
            return val

    if "下周" in due_str:
        days_ahead = 7 - base.weekday()  # 下周一
        return (base + timedelta(days=days_ahead)).replace(hour=9, minute=0)

    if "下个月" in due_str:
        month = base.month + 1
        year = base.year + (month // 12)
        month = month % 12
        return base.replace(year=year, month=month, day=1, hour=9, minute=0)

    return None


# ==================== 知识库 API ====================

@app.get("/api/knowledge")
async def list_knowledge(
    category: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: AsyncSession = Depends(get_session)
):
    """获取知识库列表，支持分类筛选和搜索"""
    query = select(KnowledgeEntry).order_by(desc(KnowledgeEntry.created_at))

    if category:
        query = query.where(KnowledgeEntry.category == category)
    if search:
        query = query.where(
            KnowledgeEntry.title.contains(search) |
            KnowledgeEntry.full_text.contains(search)
        )

    # 总数
    count_q = select(func.count()).select_from(query.subquery())
    total = (await session.execute(count_q)).scalar()

    # 分页
    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await session.execute(query)
    entries = result.scalars().all()

    return {
        "items": [_entry_to_dict(e) for e in entries],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@app.get("/api/knowledge/{entry_id}")
async def get_knowledge(
    entry_id: int,
    session: AsyncSession = Depends(get_session)
):
    """获取知识条目详情（含派生任务）"""
    result = await session.execute(
        select(KnowledgeEntry).where(KnowledgeEntry.id == entry_id)
    )
    entry = result.scalar_one_or_none()
    if not entry:
        raise HTTPException(404, "知识条目不存在")

    # 获取关联任务
    tasks = await entry.awaitable_attrs.tasks

    return {
        **_entry_to_dict(entry),
        "tasks": [_task_to_dict(t) for t in tasks],
    }


@app.put("/api/knowledge/{entry_id}")
async def update_knowledge(
    entry_id: int,
    title: Optional[str] = Form(None),
    category: Optional[str] = Form(None),
    subcategory: Optional[str] = Form(None),
    tags: Optional[str] = Form(None),
    summary: Optional[str] = Form(None),
    is_favorited: Optional[bool] = Form(None),
    session: AsyncSession = Depends(get_session)
):
    """更新知识条目"""
    result = await session.execute(
        select(KnowledgeEntry).where(KnowledgeEntry.id == entry_id)
    )
    entry = result.scalar_one_or_none()
    if not entry:
        raise HTTPException(404, "知识条目不存在")

    if title is not None:
        entry.title = title
    if category is not None:
        entry.category = category
    if subcategory is not None:
        entry.subcategory = subcategory
    if tags is not None:
        entry.tags = tags
    if summary is not None:
        entry.summary = summary
    if is_favorited is not None:
        entry.is_favorited = is_favorited

    await session.commit()
    return _entry_to_dict(entry)


@app.delete("/api/knowledge/{entry_id}")
async def delete_knowledge(
    entry_id: int,
    session: AsyncSession = Depends(get_session)
):
    """删除知识条目"""
    result = await session.execute(
        select(KnowledgeEntry).where(KnowledgeEntry.id == entry_id)
    )
    entry = result.scalar_one_or_none()
    if not entry:
        raise HTTPException(404, "知识条目不存在")
    await session.delete(entry)
    await session.commit()
    return {"ok": True}


@app.get("/api/knowledge/stats/categories")
async def knowledge_stats(
    session: AsyncSession = Depends(get_session)
):
    """知识库分类统计"""
    query = select(
        KnowledgeEntry.category,
        func.count(KnowledgeEntry.id).label("count")
    ).group_by(KnowledgeEntry.category)

    result = await session.execute(query)
    rows = result.all()

    # 本周新增
    week_start = datetime.now(timezone.utc) - timedelta(days=7)
    week_q = select(func.count(KnowledgeEntry.id)).where(
        KnowledgeEntry.created_at >= week_start
    )
    week_count = (await session.execute(week_q)).scalar()

    return {
        "categories": {row.category: row.count for row in rows},
        "total": sum(row.count for row in rows),
        "this_week": week_count,
    }


# ==================== 任务 API ====================

@app.get("/api/tasks")
async def list_tasks(
    status: Optional[str] = Query(None),
    priority: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    session: AsyncSession = Depends(get_session)
):
    """获取任务列表"""
    query = select(Task).order_by(
        # 未完成的排前面，按优先级排序
        Task.status.desc(),
        Task.priority.asc(),
    )

    if status:
        query = query.where(Task.status == status)
    if priority:
        query = query.where(Task.priority == priority)

    count_q = select(func.count()).select_from(query.subquery())
    total = (await session.execute(count_q)).scalar()

    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await session.execute(query)
    tasks = result.scalars().all()

    return {
        "items": [_task_to_dict(t) for t in tasks],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@app.put("/api/tasks/{task_id}")
async def update_task(
    task_id: int,
    status: Optional[str] = Form(None),
    priority: Optional[str] = Form(None),
    title: Optional[str] = Form(None),
    session: AsyncSession = Depends(get_session)
):
    """更新任务状态"""
    result = await session.execute(select(Task).where(Task.id == task_id))
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(404, "任务不存在")

    if status is not None:
        task.status = status
        if status == "done":
            task.completed_at = datetime.now(timezone.utc)
    if priority is not None:
        task.priority = priority
    if title is not None:
        task.title = title

    await session.commit()
    return _task_to_dict(task)


@app.get("/api/tasks/stats/overview")
async def task_stats(
    session: AsyncSession = Depends(get_session)
):
    """任务概览统计"""
    now = datetime.now(timezone.utc)

    # 各状态数量
    status_q = select(Task.status, func.count(Task.id)).group_by(Task.status)
    status_rows = (await session.execute(status_q)).all()
    status_counts = {row.status: row.count for row in status_rows}

    # 逾期待办（已过期且未完成）
    overdue_q = select(func.count(Task.id)).where(
        Task.due_date.isnot(None),
        Task.due_date < now,
        Task.status.in_(["pending", "in_progress"])
    )
    overdue = (await session.execute(overdue_q)).scalar()

    # 本周已完成
    week_start = now - timedelta(days=7)
    done_this_week_q = select(func.count(Task.id)).where(
        Task.status == "done",
        Task.completed_at >= week_start
    )
    done_this_week = (await session.execute(done_this_week_q)).scalar()

    return {
        "status_counts": status_counts,
        "overdue": overdue,
        "done_this_week": done_this_week,
        "total": sum(status_counts.values()),
    }


# ==================== 回顾 API ====================

@app.get("/api/review/daily")
async def daily_review(
    session: AsyncSession = Depends(get_session)
):
    """每日回顾"""
    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)

    # 今日文本提交数（代替录音数）
    submissions_today = (await session.execute(
        select(func.count(KnowledgeEntry.id)).where(KnowledgeEntry.created_at >= today_start)
    )).scalar()

    # 今日知识新增
    knowledge_today = submissions_today

    # 今日提取的任务
    tasks_today = (await session.execute(
        select(Task).where(Task.created_at >= today_start)
    )).scalars().all()

    # 今日截止的任务
    today_end = today_start + timedelta(days=1)
    due_today = (await session.execute(
        select(Task).where(
            Task.due_date >= today_start,
            Task.due_date < today_end,
            Task.status.in_(["pending", "in_progress"])
        )
    )).scalars().all()

    return {
        "date": today_start.date().isoformat(),
        "recordings": submissions_today,
        "new_knowledge": knowledge_today,
        "new_tasks": [_task_to_dict(t) for t in tasks_today],
        "due_today": [_task_to_dict(t) for t in due_today],
    }


@app.get("/api/review/weekly")
async def weekly_review(
    session: AsyncSession = Depends(get_session)
):
    """每周回顾"""
    now = datetime.now(timezone.utc)
    week_start = now - timedelta(days=7)

    # 本周数据
    recordings = (await session.execute(
        select(func.count(KnowledgeEntry.id)).where(KnowledgeEntry.created_at >= week_start)
    )).scalar()

    knowledge = recordings

    # 本周新增任务
    new_tasks = (await session.execute(
        select(func.count(Task.id)).where(Task.created_at >= week_start)
    )).scalar()

    # 本周完成任务
    done_tasks = (await session.execute(
        select(func.count(Task.id)).where(
            Task.status == "done",
            Task.completed_at >= week_start
        )
    )).scalar()

    # 逾期待办
    overdue = (await session.execute(
        select(func.count(Task.id)).where(
            Task.due_date.isnot(None),
            Task.due_date < now,
            Task.status.in_(["pending", "in_progress"])
        )
    )).scalar()

    # 热门主题（本周知识条目的分类分布）
    cat_query = select(
        KnowledgeEntry.category,
        func.count(KnowledgeEntry.id).label("count")
    ).where(
        KnowledgeEntry.created_at >= week_start
    ).group_by(KnowledgeEntry.category)

    cat_rows = (await session.execute(cat_query)).all()
    categories = {row.category: row.count for row in cat_rows}

    # 推荐重温（本周高赞或收藏的旧条目：近期收藏）
    fav_query = select(KnowledgeEntry).where(
        KnowledgeEntry.is_favorited == True
    ).order_by(desc(KnowledgeEntry.updated_at)).limit(5)
    fav_rows = (await session.execute(fav_query)).scalars().all()

    return {
        "period": f"{week_start.date().isoformat()} ~ {now.date().isoformat()}",
        "stats": {
            "recordings": recordings,
            "new_knowledge": knowledge,
            "new_tasks": new_tasks,
            "done_tasks": done_tasks,
            "overdue_tasks": overdue,
        },
        "category_distribution": categories,
        "favorites": [_entry_to_dict(e) for e in fav_rows],
    }


# ==================== 辅助函数 ====================

def _entry_to_dict(entry: KnowledgeEntry) -> dict:
    return {
        "id": entry.id,
        "recording_id": entry.recording_id,
        "title": entry.title,
        "summary": entry.summary,
        "category": entry.category,
        "subcategory": entry.subcategory,
        "tags": entry.tags.split(",") if entry.tags else [],
        "is_favorited": entry.is_favorited,
        "created_at": entry.created_at.isoformat() if entry.created_at else None,
        "updated_at": entry.updated_at.isoformat() if entry.updated_at else None,
    }


def _task_to_dict(task: Task) -> dict:
    return {
        "id": task.id,
        "knowledge_entry_id": task.knowledge_entry_id,
        "title": task.title,
        "description": task.description,
        "status": task.status,
        "priority": task.priority,
        "due_date": task.due_date.isoformat() if task.due_date else None,
        "source_recording_date": task.source_recording_date.isoformat() if task.source_recording_date else None,
        "completed_at": task.completed_at.isoformat() if task.completed_at else None,
        "created_at": task.created_at.isoformat() if task.created_at else None,
    }


# ==================== 健康检查 ====================

@app.get("/api/health")
async def health():
    return {"status": "ok", "llm_enabled": LLM_ENABLED}


# ==================== 前端页面（兜底路由） ====================

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

@app.get("/")
async def serve_frontend():
    return FileResponse(FRONTEND_DIR / "index.html", media_type="text/html")

@app.get("/{filename:path}")
async def serve_static(filename: str):
    """提供前端静态文件"""
    file_path = FRONTEND_DIR / filename
    if file_path.exists() and file_path.is_file():
        return FileResponse(str(file_path))
    return FileResponse(FRONTEND_DIR / "index.html", media_type="text/html")


# ==================== 启动 ====================

if __name__ == "__main__":
    import uvicorn
    print(f"🎙️  语音想法服务启动: http://{HOST}:{PORT}")
    print(f"📱 手机访问: http://<本机IP>:{PORT}")
    print(f"ℹ️  LLM 模式: {'已启用' if LLM_ENABLED else '规则回退 (未配置 API Key)'}")
    uvicorn.run(app, host=HOST, port=PORT)
