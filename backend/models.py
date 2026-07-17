"""
语音想法 - 数据库模型
"""

from datetime import datetime, timezone
from sqlalchemy import (
    Column, Integer, String, Text, DateTime, Float,
    Boolean, ForeignKey, Enum as SAEnum
)
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncAttrs
from sqlalchemy.orm import DeclarativeBase, relationship
import enum

from config import DATABASE_URL


class Base(AsyncAttrs, DeclarativeBase):
    pass


# ---------- 枚举 ----------
class KnowledgeCategory(str, enum.Enum):
    WORK = "work"
    LIFE = "life"
    GROWTH = "growth"
    CREATION = "creation"
    OTHER = "other"


class TaskStatus(str, enum.Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    ARCHIVED = "archived"


class Priority(str, enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


# ---------- 录音记录 ----------
class Recording(Base):
    __tablename__ = "recordings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    filename = Column(String(255), nullable=False)       # 原始音频文件名
    file_path = Column(String(512), nullable=False)       # 存储路径
    duration_seconds = Column(Float, default=0)
    file_size_bytes = Column(Integer, default=0)
    raw_text = Column(Text, default="")                   # ASR 转写原始文本
    transcribed = Column(Boolean, default=False)          # 是否已完成转写
    processed = Column(Boolean, default=False)            # 是否已完成 LLM 处理
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    knowledge_entry = relationship("KnowledgeEntry", back_populates="recording", uselist=False)


# ---------- 知识条目 ----------
class KnowledgeEntry(Base):
    __tablename__ = "knowledge_entries"

    id = Column(Integer, primary_key=True, autoincrement=True)
    recording_id = Column(Integer, ForeignKey("recordings.id"), nullable=True)
    title = Column(String(255), default="未命名想法")
    summary = Column(Text, default="")
    category = Column(SAEnum(KnowledgeCategory), default=KnowledgeCategory.OTHER)
    subcategory = Column(String(100), default="")
    tags = Column(Text, default="")                       # 逗号分隔
    full_text = Column(Text, default="")
    is_favorited = Column(Boolean, default=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    recording = relationship("Recording", back_populates="knowledge_entry")
    tasks = relationship("Task", back_populates="knowledge_entry")


# ---------- 待办任务 ----------
class Task(Base):
    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    knowledge_entry_id = Column(Integer, ForeignKey("knowledge_entries.id"), nullable=True)
    title = Column(String(255), nullable=False)
    description = Column(Text, default="")
    status = Column(SAEnum(TaskStatus), default=TaskStatus.PENDING)
    priority = Column(SAEnum(Priority), default=Priority.MEDIUM)
    due_date = Column(DateTime, nullable=True)
    source_recording_date = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    knowledge_entry = relationship("KnowledgeEntry", back_populates="tasks")


# ---------- 引擎 & Session ----------
engine = create_async_engine(DATABASE_URL, echo=False)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_session():
    async with AsyncSessionLocal() as session:
        yield session
