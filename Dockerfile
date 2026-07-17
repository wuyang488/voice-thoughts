FROM python:3.11

WORKDIR /app

# 复制并安装 Python 依赖
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

# 复制后端代码
COPY backend /app/backend

# 复制前端（虽然 Railway 不会用，但保持完整）
COPY frontend /app/frontend

# Railway 会自动设置 PORT 环境变量
EXPOSE 8177

CMD ["python", "backend/main.py"]
