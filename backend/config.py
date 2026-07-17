"""
语音想法 - 配置模块
支持通过环境变量或 .env 文件配置
"""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# ---------- 路径配置 ----------
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_DIR = DATA_DIR / "db"
DB_DIR.mkdir(parents=True, exist_ok=True)
# 数据库文件路径
DB_PATH = DB_DIR / "voice_thoughts.db"

# ---------- 数据库 ----------
DATABASE_URL = f"sqlite+aiosqlite:///{DB_PATH}"

# ---------- LLM 配置 ----------
LLM_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
LLM_API_URL = os.getenv("LLM_API_URL", "https://api.deepseek.com/v1/chat/completions")
LLM_MODEL = os.getenv("LLM_MODEL", "deepseek-chat")
LLM_ENABLED = bool(LLM_API_KEY)

# ---------- 服务器配置 ----------
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8177"))
