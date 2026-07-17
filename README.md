# 🎙 语音想法 - Voice Thoughts

碎片想法录音沉淀系统。手机录音 → 自动转文字 → AI 分类整理 → 知识库 + 待办。

## 使用方式

### 方案 A：云端部署（推荐）

部署到 Railway / Render，手机直接访问 URL。

**一键部署到 Railway：**

[![Deploy on Railway](https://railway.app/button.svg)](https://railway.app/template/xxx)

或手动部署：

1. 注册 [Railway](https://railway.app)（GitHub 登录即可）
2. 点击 **New Project** → **Deploy from GitHub repo**
3. 选择本仓库
4. 在 **Variables** 中设置 `DEEPSEEK_API_KEY`（可选）
5. 部署完成后，打开 Railway 分配的 URL

### 方案 B：本地运行

```bash
cd backend
pip install -r requirements.txt
python main.py
```

浏览器打开 `http://localhost:8177`

## 架构

```
📱 手机 Chrome → 浏览器语音转文字 → 纯文本 → ☁️ 云端后端
                                                ↓
                                        AI 理解分类 + 待办提取
                                                ↓
                                          知识库 + 待办管理
```

- 录音在手机本地完成，不上传音频
- 浏览器自带语音识别（免费、离线）
- 只传输文本到服务器，省流量、省算力

## 技术栈

- **后端**: Python FastAPI + SQLAlchemy + SQLite
- **语音转文字**: 手机浏览器 Web Speech API（本地免费）
- **AI 理解**: DeepSeek API（可选，不填则用规则模式）
- **前端**: 移动端 PWA（添加到桌面即用）

## 文件结构

```
voice-thoughts/
├── backend/
│   ├── main.py              # FastAPI 主应用
│   ├── models.py            # 数据库模型
│   ├── config.py            # 配置
│   └── thought_processor.py # AI 理解分类
├── frontend/
│   ├── index.html           # 移动端页面
│   ├── manifest.json        # PWA 配置
│   └── sw.js                # Service Worker
├── railway.json             # Railway 部署配置
├── render.yaml              # Render 部署配置
└── README.md
```
