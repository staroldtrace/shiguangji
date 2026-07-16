"""
Soul Analyzer — 灵感分析引擎
移植自 Soul Catcher (soul_catcher/modules/soul/parser.py + templates.py)
分析随想/灵感内容，提取情绪、主题、美学倾向，自动匹配风格模板。
"""

from typing import List, Dict, Optional


# ─── 关键词映射表 ─────────────────────────────────────────

MOOD_KEYWORDS = {
    "温暖": ["温暖", "暖", "阳光", "温馨", "温柔", "善意", "幸福", "感动"],
    "冷静": ["冷静", "平静", "安静", "沉思", "理性", "淡然", "从容"],
    "激动": ["激动", "兴奋", "震撼", "惊喜", "狂喜", "热血", "燃"],
    "忧郁": ["忧郁", "悲伤", "阴郁", "低沉", "落寞", "孤独", "惆怅"],
    "怀旧": ["回忆", "过去", "童年", "曾经", "旧时光", "怀念", "老照片"],
    "未来感": ["未来", "科技", "AI", "智能", "前沿", "赛博", "数字"],
}

THEME_KEYWORDS = {
    "生活": ["生活", "日常", "居家", "美食", "旅行", "购物", "穿搭", "做饭"],
    "技术": ["技术", "编程", "代码", "AI", "算法", "开发", "Python", "JavaScript", "工具"],
    "艺术": ["艺术", "设计", "绘画", "音乐", "电影", "摄影", "美学"],
    "情感": ["情感", "爱情", "友情", "亲情", "心情", "感受", "恋爱"],
    "职场": ["工作", "职场", "会议", "项目", "加班", "升职", "面试", "创业"],
    "读书": ["读书", "书", "阅读", "笔记", "小说", "作者", "文字"],
    "自然": ["自然", "风景", "山", "海", "森林", "花", "天气", "季节"],
}

AESTHETIC_KEYWORDS = {
    "极简": ["简单", "极简", "留白", "纯粹", "干净", "简约", "素"],
    "复古": ["复古", "怀旧", "经典", "老式", "vintage", "胶片", "年代"],
    "赛博": ["赛博", "科技", "未来", "霓虹", "数字", "电子", "虚拟"],
    "自然": ["自然", "森林", "海洋", "山川", "花鸟", "田园", "草地"],
    "梦幻": ["梦幻", "童话", "仙境", "唯美", "朦胧", "魔幻", "奇幻"],
}


# ─── 风格模板定义 (与数据库种子数据保持一致) ──────────────────

STYLE_TEMPLATES = {
    "温柔叙事": {
        "description": "适合生活感悟、情感随笔，文字温暖，画面柔和",
        "copy_prompt": (
            "请用温柔、细腻的笔触，将以下内容改写为一篇自媒体文案。"
            "要求：字数300-500字，开头有吸引人的场景描写，结尾有互动引导。\n\n"
            "内容：{content}\n情绪基调：{mood}\n主题：{themes}\n美学风格：{aesthetic}"
        ),
        "image_prompt": (
            "A soft, warm, minimalist scene: {content}. "
            "Style: {aesthetic}, warm lighting, pastel colors, cinematic composition."
        ),
        "tags": ["温柔", "生活记录", "情感", "治愈"],
        "platform_adaptation": {
            "xiaohongshu": "标题要带emoji，文案要亲切如闺蜜聊天",
            "douyin": "开头3秒要有视觉冲击或情感共鸣",
            "kuaishou": "接地气，贴近普通人生活",
            "bilibili": "可以稍长，有深度分析或个人感悟",
        },
    },
    "犀利观点": {
        "description": "适合评论、观点输出，文字犀利，观点明确",
        "copy_prompt": (
            "请用犀利、有态度的语言，将以下内容改写为一篇观点鲜明的自媒体文案。"
            "要求：直击痛点，有理有据，结尾引发讨论。\n\n"
            "内容：{content}\n情绪基调：{mood}\n主题：{themes}"
        ),
        "image_prompt": (
            "A bold, high-contrast image representing: {content}. "
            "Style: {aesthetic}, dramatic lighting, strong colors, sharp edges."
        ),
        "tags": ["观点", "犀利", "深度", "思考"],
        "platform_adaptation": {
            "xiaohongshu": "用'姐妹们'开头，语气要像在爆料",
            "douyin": "语速要快，节奏感强，金句频出",
            "kuaishou": "说人话，直接点，别绕弯子",
            "bilibili": "可以有数据、有引用，做成科普or吐槽风格",
        },
    },
    "美学欣赏": {
        "description": "适合艺术、设计、摄影内容，文字有审美，画面讲究",
        "copy_prompt": (
            "请用有审美品味的语言，将以下内容改写为一篇艺术欣赏类文案。"
            "要求：用词典雅，描写细腻，有画面感。\n\n"
            "内容：{content}\n美学风格：{aesthetic}\n情绪基调：{mood}"
        ),
        "image_prompt": (
            "An artistic, aesthetic masterpiece: {content}. "
            "Style: {aesthetic}, museum quality, perfect composition, artistic lighting."
        ),
        "tags": ["美学", "艺术", "设计", "欣赏"],
        "platform_adaptation": {
            "xiaohongshu": "标题要文艺，文案要有'氛围感'",
            "douyin": "画面要美，BGM要搭",
            "kuaishou": "朴实点说'这玩意儿真好看'",
            "bilibili": "可以做成'审美提升'系列，有深度",
        },
    },
    "技术拆解": {
        "description": "适合技术分享、教程，逻辑清晰，步骤详细",
        "copy_prompt": (
            "请用清晰、专业的语言，将以下内容改写为一篇技术分享文案。"
            "要求：逻辑清晰，步骤详细，有代码示例或实操建议。\n\n"
            "内容：{content}\n主题：{themes}"
        ),
        "image_prompt": (
            "A clean, tech-themed visual: {content}. "
            "Style: {aesthetic}, clean lines, tech blue and white, minimalist tech."
        ),
        "tags": ["技术", "教程", "干货", "编程"],
        "platform_adaptation": {
            "xiaohongshu": "开头要'程序员必看'这种吸引眼球的",
            "douyin": "快节奏，直接上干货",
            "kuaishou": "接地气地讲技术，别整专业词",
            "bilibili": "详细教程风，可以有代码讲解、实操演示",
        },
    },
    "抽象诗意": {
        "description": "适合氛围感、意识流内容，文字朦胧，画面抽象",
        "copy_prompt": (
            "请用诗意的、朦胧的语言，将以下内容改写为一篇氛围感文案。"
            "要求：文字要有画面感，留白多，引发想象。\n\n"
            "内容：{content}\n情绪基调：{mood}\n美学风格：{aesthetic}"
        ),
        "image_prompt": (
            "An abstract, dreamy scene: {content}. "
            "Style: {aesthetic}, soft focus, dreamy lighting, surreal elements."
        ),
        "tags": ["诗意", "氛围感", "抽象", "艺术"],
        "platform_adaptation": {
            "xiaohongshu": "标题要'读不懂但好看'那种感觉",
            "douyin": "画面要美，音乐要意境",
            "kuaishou": "简单点说'这玩意儿挺玄乎'",
            "bilibili": "可以做成'深夜电台'风格，慢节奏",
        },
    },
}


# ─── 分析函数 ────────────────────────────────────────────

def detect_mood(content: str) -> str:
    """检测情绪基调"""
    scores = {}
    for mood, keywords in MOOD_KEYWORDS.items():
        score = sum(1 for kw in keywords if kw in content)
        if score > 0:
            scores[mood] = score
    if scores:
        return max(scores, key=scores.get)
    return "平静"


def detect_themes(content: str) -> List[str]:
    """检测主题领域（可返回多个）"""
    themes = []
    for theme, keywords in THEME_KEYWORDS.items():
        for kw in keywords:
            if kw in content:
                themes.append(theme)
                break
    return themes if themes else ["生活"]


def detect_aesthetic(content: str) -> str:
    """检测美学风格倾向"""
    scores = {}
    for aesthetic, keywords in AESTHETIC_KEYWORDS.items():
        score = sum(1 for kw in keywords if kw in content)
        if score > 0:
            scores[aesthetic] = score
    if scores:
        return max(scores, key=scores.get)
    return "极简"


def match_template(mood: str, themes: List[str], aesthetic: str) -> str:
    """根据分析结果自动匹配最合适的风格模板"""
    if "技术" in themes:
        return "技术拆解"
    if mood in ("忧郁", "怀旧"):
        return "抽象诗意"
    if "艺术" in themes or aesthetic in ("复古", "梦幻"):
        return "美学欣赏"
    if mood in ("激动",) and "技术" not in themes:
        return "犀利观点"
    return "温柔叙事"


def analyze_content(content: str) -> Dict:
    """
    完整分析一段内容，返回情绪/主题/美学/推荐风格。

    Returns:
        dict: {
            "mood": str,
            "themes": List[str],
            "aesthetic": str,
            "recommended_style": str,
        }
    """
    mood = detect_mood(content)
    themes = detect_themes(content)
    aesthetic = detect_aesthetic(content)
    recommended_style = match_template(mood, themes, aesthetic)
    return {
        "mood": mood,
        "themes": themes,
        "aesthetic": aesthetic,
        "recommended_style": recommended_style,
    }


def analyze_whispers(whispers: List[Dict]) -> Dict:
    """
    分析多条灵感记录，合并分析结果。

    Args:
        whispers: list of dict with keys: content, mood, tags, category

    Returns:
        dict: {
            "combined_content": str,
            "mood": str,
            "themes": List[str],
            "aesthetic": str,
            "recommended_style": str,
            "all_tags": List[str],
        }
    """
    combined = "\n\n".join(w.get("content", "") for w in whispers)

    # 优先使用用户手动标记的 mood
    user_mood = ""
    for w in whispers:
        m = w.get("mood", "")
        if m:
            user_mood = m
            break

    detected = analyze_content(combined)

    # 合并所有 tags（去重）
    all_tags = []
    seen = set()
    for w in whispers:
        for tag in (w.get("tags") or []):
            if tag and tag not in seen:
                seen.add(tag)
                all_tags.append(tag)

    # 如果用户有手动标记的 mood，覆盖检测结果
    if user_mood:
        detected["mood"] = user_mood

    detected["combined_content"] = combined
    detected["all_tags"] = all_tags
    return detected


def build_prompt(style_name: str, content: str, mood: str, themes: str, aesthetic: str, platform: str = "") -> Dict:
    """
    根据风格模板构建 AI 提示词。

    Returns:
        dict: {"copy_prompt": str, "image_prompt": str, "system_prompt": str}
    """
    tpl = STYLE_TEMPLATES.get(style_name, STYLE_TEMPLATES["温柔叙事"])

    try:
        copy_prompt = tpl["copy_prompt"].format(
            content=content, mood=mood, themes=themes, aesthetic=aesthetic,
        )
    except (KeyError, IndexError):
        copy_prompt = tpl["copy_prompt"]

    try:
        image_prompt = tpl["image_prompt"].format(
            content=content[:100], aesthetic=aesthetic,
        )
    except (KeyError, IndexError):
        image_prompt = tpl["image_prompt"]

    # 如果指定了平台，追加平台适配指令
    system_prompt = "你是一个优秀的内容创作者，擅长将随想转化为吸引人的自媒体文案。"
    if platform and platform in tpl.get("platform_adaptation", {}):
        platform_hint = tpl["platform_adaptation"][platform]
        system_prompt += f"\n\n平台适配要求（{platform}）：{platform_hint}"

    return {
        "copy_prompt": copy_prompt,
        "image_prompt": image_prompt,
        "system_prompt": system_prompt,
    }


def get_template(style_name: str) -> Dict:
    """获取指定风格的模板"""
    return STYLE_TEMPLATES.get(style_name, STYLE_TEMPLATES["温柔叙事"])


def list_templates() -> List[str]:
    """列出所有风格模板名称"""
    return list(STYLE_TEMPLATES.keys())
