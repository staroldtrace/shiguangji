"""
updater.py — 平台 Soul 更新器
读取某平台爆款特征（hit_patterns），归纳成 auto_rules，
更新 platform_souls（version+1 并留档 soul_versions）。
AI 可用时调用 LLM 归纳；不可用时降级为规则模板拼接。
"""

import database as db


async def update_platform_soul(platform, ai_gateway=None):
    """
    用爆款特征更新某平台的 Soul auto_rules。

    Args:
        platform: 平台名（xiaohongshu/douyin/bilibili/wechat ...）
        ai_gateway: 可选的 AIGateway 实例，用于 LLM 归纳

    Returns:
        dict: {"platform":..., "new_version":..., "rules":..., "patterns_count":...}
    """
    patterns = await db.get_hit_patterns(platform=platform, limit=50)
    if not patterns:
        return {"platform": platform, "new_version": None, "reason": "暂无爆款特征，请先执行爆款分析"}

    feat_text = "\n".join(f"- [{p['feature_type']}] {p['pattern_desc']}" for p in patterns)

    auto_rules = ""

    # 优先用 LLM 归纳
    if ai_gateway:
        try:
            prompt = (
                f"以下是平台「{platform}」近期爆款内容的特征统计。"
                f"请归纳成 3-5 条简洁、可执行的创作规律，供 AI 生成文案时遵循。"
                f"只输出规律要点，每条一行，不要序号不要解释。\n\n{feat_text}"
            )
            result = await ai_gateway.generate_text(
                prompt=prompt,
                system_prompt="你是一位资深内容运营专家，擅长从数据中提炼可执行规律。",
                module="souls",
            )
            text = result.get("text", "")
            if text and not text.startswith("[Error"):
                auto_rules = text.strip()
        except Exception:
            auto_rules = ""

    # 降级：规则模板拼接（保证无 AI key 时也能闭环）
    if not auto_rules:
        lines = [f"基于 {len(patterns)} 条爆款特征归纳："]
        for p in patterns:
            lines.append(f"- {p['pattern_desc']}")
        auto_rules = "\n".join(lines)

    new_version = await db.update_platform_soul_auto_rules(platform, auto_rules, len(patterns))

    return {
        "platform": platform,
        "new_version": new_version,
        "rules": auto_rules,
        "patterns_count": len(patterns),
    }


async def build_soul_system_prompt(platform):
    """
    构建某平台的 Soul system prompt（tone + auto_rules），
    供创作生成时注入 ai_gateway 的 system_prompt。
    平台不存在或无规则时返回空字符串。
    """
    if not platform:
        return ""
    soul = await db.get_platform_soul(platform)
    if not soul:
        return ""
    parts = []
    if soul.get("tone"):
        parts.append(f"【平台调性】{soul['tone']}")
    if soul.get("auto_rules"):
        parts.append(f"【爆款规律 v{soul.get('version', 1)}】\n{soul['auto_rules']}")
    return "\n\n".join(parts)
