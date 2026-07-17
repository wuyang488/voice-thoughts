"""
语音想法 - AI 理解与分类模块
支持 LLM API（默认 DeepSeek）和规则回退双模式
"""

import json
import logging
import re
from datetime import datetime, timezone
from typing import Optional

import httpx

from config import LLM_API_KEY, LLM_API_URL, LLM_MODEL, LLM_ENABLED

logger = logging.getLogger(__name__)


class ProcessedResult:
    """LLM 处理结果"""
    def __init__(self, title: str = "", summary: str = "",
                 category: str = "other", subcategory: str = "",
                 tags: list = None,
                 tasks: list = None):
        self.title = title
        self.summary = summary
        self.category = category
        self.subcategory = subcategory
        self.tags = tags or []
        self.tasks = tasks or []  # [(title, description, priority, due_date_str), ...]


async def process_text(text: str, recording_date: Optional[datetime] = None) -> ProcessedResult:
    """
    处理文本：理解、分类、提取待办
    有 API Key 时使用 LLM，否则使用规则回退
    """
    if LLM_ENABLED:
        return await _process_with_llm(text, recording_date)
    else:
        return _process_with_rules(text)


# ==================== LLM 模式 ====================

SYSTEM_PROMPT = """你是一个智能想法处理助手。用户会给你一段语音转写的碎片想法文本，你需要：

1. **提取标题**：用一句话概括核心内容
2. **生成摘要**：1-2 句话简洁总结
3. **分类**：从以下分类中选择最合适的（仅选一个一级分类）：
   - work（工作）- 产品方案、技术方案、团队管理、客户沟通等
   - life（生活）- 读书笔记、生活感悟、理财投资、健康等
   - growth（个人成长）- 技能学习、认知启发、职业规划等
   - creation（兴趣创作）- 写作灵感、项目点子、副业等
   - other（其他）
4. **子分类**：在上述一级分类下给一个二级分类名（如 "产品方案"、"读书笔记"）
5. **标签**：提取 2-5 个关键词标签
6. **提取任务**：如果文本中包含待办事项、需要跟进的事情，提取为任务列表。每个任务包含：标题、描述、优先级(high/medium/low)、截止日期（如果文中提到了具体时间）

请以 JSON 格式返回，必须严格遵循以下结构：
{
  "title": "标题",
  "summary": "摘要",
  "category": "work|life|growth|creation|other",
  "subcategory": "二级分类",
  "tags": ["标签1", "标签2"],
  "tasks": [
    {
      "title": "任务标题",
      "description": "任务描述",
      "priority": "high|medium|low",
      "due_date": "截止日期文本（原文中的表述，如'今天下午'、'下周'），如果没有则为空字符串"
    }
  ]
}

如果没有可提取的任务，tasks 字段返回空数组 []。
"""


async def _process_with_llm(text: str, recording_date: Optional[datetime] = None) -> ProcessedResult:
    """使用 LLM API 处理文本"""
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(
                LLM_API_URL,
                headers={
                    "Authorization": f"Bearer {LLM_API_KEY}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": LLM_MODEL,
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": f"请处理以下语音转写文本：\n\n{text}"}
                    ],
                    "temperature": 0.3,
                    "max_tokens": 1024
                }
            )
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"].strip()

        # 尝试从返回中提取 JSON
        return _parse_llm_response(content, text)

    except Exception as e:
        logger.warning(f"LLM 处理失败，回退到规则模式: {e}")
        return _process_with_rules(text)


def _parse_llm_response(content: str, original_text: str) -> ProcessedResult:
    """解析 LLM 返回的 JSON"""
    # 尝试提取 JSON 块（可能被 ```json 包裹）
    json_match = re.search(r'```(?:json)?\s*\n?(.*?)\n?```', content, re.DOTALL)
    if json_match:
        content = json_match.group(1).strip()

    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        logger.warning("无法解析 LLM 返回的 JSON，使用规则回退")
        return _process_with_rules(original_text)

    tasks = []
    for t in data.get("tasks", []):
        tasks.append((
            t.get("title", ""),
            t.get("description", ""),
            t.get("priority", "medium"),
            t.get("due_date", "")
        ))

    return ProcessedResult(
        title=data.get("title", "未命名想法")[:200],
        summary=data.get("summary", ""),
        category=data.get("category", "other"),
        subcategory=data.get("subcategory", ""),
        tags=data.get("tags", []),
        tasks=tasks
    )


# ==================== 规则回退模式 ====================

def _process_with_rules(text: str) -> ProcessedResult:
    """无 API Key 时，用简单规则处理"""
    text = text.strip()
    if not text:
        return ProcessedResult(title="空想法")

    # 简单提取标题：取第一句或前 30 字
    first_sentence = re.split(r'[。！？\n]', text)[0].strip()
    title = first_sentence[:50] if len(first_sentence) > 50 else first_sentence
    if not title:
        title = text[:50]

    # 简单分类：基于关键词
    category, subcategory = _rule_based_category(text)

    # 提取标签
    tags = _rule_based_tags(text, category)

    # 提取待办
    tasks = _rule_based_tasks(text)

    return ProcessedResult(
        title=title,
        summary=text[:200],
        category=category,
        subcategory=subcategory,
        tags=tags,
        tasks=tasks
    )


def _rule_based_category(text: str):
    """基于关键词的简单分类"""
    text_lower = text.lower()

    work_kw = ["开会", "项目", "方案", "客户", "汇报", "团队", "同事", "老板",
               "产品", "需求", "上线", "bug", "代码", "技术", "架构", "面试",
               "招聘", "KPI", "OKR", "绩效", "预算", "工作", "报表"]
    life_kw = ["读书", "书里", "学到", "感悟", "孩子", "家人", "朋友",
               "旅行", "理财", "基金", "股票", "保险", "健康", "运动", "饮食"]
    growth_kw = ["学习", "课程", "技能", "英语", "编程", "思维", "认知",
                 "习惯", "目标", "计划", "成长", "提升"]
    creation_kw = ["灵感", "创意", "想法", "写文章", "写书", "副业",
                   "自媒体", "视频", "公众号", "小红书", "设计", "创作"]

    def score(kw_list):
        return sum(1 for kw in kw_list if kw in text)

    scores = [
        ("work", score(work_kw)),
        ("life", score(life_kw)),
        ("growth", score(growth_kw)),
        ("creation", score(creation_kw)),
    ]
    scores.sort(key=lambda x: -x[1])

    cat_map = {
        "work": "工作",
        "life": "生活",
        "growth": "个人成长",
        "creation": "兴趣创作",
    }

    best_cat = scores[0][0] if scores[0][1] > 0 else "other"
    return best_cat, cat_map.get(best_cat, "其他")


def _rule_based_tags(text: str, category: str):
    """简单标签提取"""
    # 常见名词性关键词
    common_nouns = [
        "产品", "功能", "方案", "技术", "AI", "数据", "用户", "市场",
        "团队", "管理", "沟通", "效率", "读书", "写作", "投资", "理财",
        "健康", "运动", "学习", "技能", "思维", "设计", "代码", "项目",
        "客户", "需求", "灵感", "创意", "副业", "自媒体"
    ]
    found = [kw for kw in common_nouns if kw in text]
    found = list(dict.fromkeys(found))  # 去重保序
    if not found:
        found = [{"work": "工作", "life": "生活", "growth": "成长",
                  "creation": "创作", "other": "其他"}.get(category, "其他")]
    return found[:5]


def _rule_based_tasks(text: str):
    """简单待办提取"""
    # 常见的待办信号词
    task_patterns = [
        r'(?:记得|需要|要|得|必须|应该|别忘了|务必)(.{5,30})',
        r'(?:安排|通知|联系|找|问|确认|核实|检查|提交|发|写|做|买|约)(.{5,30})',
        r'(?:今天|明天|下周|下午|晚上|周末)(.{5,30}(?:做|处理|搞定|完成|提交))',
    ]

    tasks = []
    for pattern in task_patterns:
        matches = re.findall(pattern, text)
        for m in matches:
            task_text = m.strip()
            if len(task_text) > 5 and task_text not in [t[0] for t in tasks]:
                # 判断优先级
                priority = "medium"
                if any(kw in text for kw in ["紧急", "重要", "今天", "马上", "立刻"]):
                    priority = "high"
                elif any(kw in text for kw in ["回头", "有空", "下周", "以后"]):
                    priority = "low"

                # 提取日期信息
                due = ""
                date_match = re.search(r'(今天|明天|后天|下周[一二三四五六日]?|周[一二三四五六日]|下个月|下周一|下周二|下周三|下周四|下周五)', text)
                if date_match:
                    due = date_match.group(1)

                tasks.append((task_text, "", priority, due))

    return tasks[:5]
