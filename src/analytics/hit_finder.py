"""
hit_finder.py — 爆款分析引擎
从发布互动数据中识别爆款（按平台 interaction_rate 的 P75 阈值），
提取可复用特征（标题结构 / 标签 / 互动结构），写入 hit_patterns。
"""

import time
from collections import Counter

import database as db


def _percentile(values, p):
    """纯 Python 算分位数（无需 numpy）"""
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * (p / 100.0)
    f = int(k)
    c = k - f
    if f + 1 < len(s):
        return s[f] + (s[f + 1] - s[f]) * c
    return float(s[f])


async def find_hits(platform=None, threshold_pct=75):
    """
    识别爆款：按平台算 interaction_rate，超过 P75 且 views>0 标记为爆款。
    然后清空旧 hit_patterns，重新提取特征。

    Returns:
        dict: {"analyzed": int, "hits": int, "platforms": [{"platform","total","hits","threshold"}]}
    """
    metrics = await db.get_publish_metrics(platform=platform, only_hits=False, limit=1000)
    if not metrics:
        return {"analyzed": 0, "hits": 0, "platforms": [], "reason": "暂无互动数据，请先录入或灌入演示数据"}

    # 按平台分组
    by_plat = {}
    for m in metrics:
        by_plat.setdefault(m["platform"], []).append(m)

    total_hits = 0
    platforms_result = []
    for plat, items in by_plat.items():
        rates = [i["interaction_rate"] for i in items]
        threshold = _percentile(rates, threshold_pct)
        hit_count = 0
        for i in items:
            is_hit = 1 if (i["interaction_rate"] >= threshold and i["views"] > 0) else 0
            i["is_hit"] = is_hit  # 同步内存，供后续 _extract_patterns 使用
            await db.set_metric_hit(i["post_id"], plat, is_hit)
            if is_hit:
                hit_count += 1
        total_hits += hit_count
        platforms_result.append({
            "platform": plat,
            "total": len(items),
            "hits": hit_count,
            "threshold": round(threshold, 4),
        })

    # 清空旧特征，重新提取
    await db.clear_hit_patterns(platform=platform)
    for plat, items in by_plat.items():
        hits = [i for i in items if i["is_hit"]]
        if hits:
            await _extract_patterns(plat, hits)

    return {
        "analyzed": len(metrics),
        "hits": total_hits,
        "platforms": platforms_result,
    }


async def _extract_patterns(platform, hits):
    """从爆款列表提取特征，写入 hit_patterns"""
    evidence = [h["id"] for h in hits]
    conf = min(round(len(hits) / 10, 2), 1.0)

    # 1. 标题结构特征
    titles = [h.get("post_title") or "" for h in hits]
    titles = [t for t in titles if t]
    if titles:
        num_start = sum(1 for t in titles if t and t[0].isdigit())
        has_question = sum(1 for t in titles if any(c in t for c in "？?吗呢为什么如何"))
        avg_len = sum(len(t) for t in titles) / max(len(titles), 1)
        desc = (
            f"爆款标题共{len(titles)}条：数字开头 {num_start}/{len(titles)}，"
            f"含疑问/悬念词 {has_question}/{len(titles)}，平均长度 {avg_len:.0f} 字。"
        )
        await db.add_hit_pattern(platform, "title", desc, evidence, confidence=conf)

    # 2. 标签高频
    tag_counter = Counter()
    for h in hits:
        for t in (h.get("post_tags") or []):
            tag_counter[t] += 1
    if tag_counter:
        top = tag_counter.most_common(8)
        desc = "爆款高频标签：" + "、".join(f"{t}({c}次)" for t, c in top)
        await db.add_hit_pattern(platform, "tag", desc, evidence, confidence=conf)

    # 3. 互动结构
    total_views = sum(h["views"] for h in hits)
    total_likes = sum(h["likes"] for h in hits)
    total_collects = sum(h["collects"] for h in hits)
    if total_views > 0:
        desc = (
            f"爆款平均点赞率 {total_likes/total_views:.2%}"
            f"（{total_likes} 赞 / {total_views} 浏览），"
            f"收藏率 {total_collects/total_views:.2%}。"
        )
        await db.add_hit_pattern(platform, "interaction", desc, evidence, confidence=conf)
