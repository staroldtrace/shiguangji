"""
collector.py — 数据回收
demo 阶段：手动录入互动数据 + 灌入演示数据让爆款分析可跑。
真实平台抓取留 adapter 占位（需登录态，避免脆弱爬虫，后续按平台接入）。
"""

import random

import database as db


async def record_metrics(post_id, platform, views, likes, collects=0, comments=0, shares=0):
    """手动录入某条发布内容的互动数据（post_id + platform 唯一，可重复更新）"""
    return await db.upsert_publish_metrics(
        post_id=post_id, platform=platform,
        views=views, likes=likes, collects=collects,
        comments=comments, shares=shares,
    )


async def seed_demo_metrics():
    """
    为已发布内容灌入演示互动数据，让爆款分析有数据可跑。
    若无任何 publish_posts，先造 5 条虚拟发布内容。
    幂等：ON CONFLICT 更新，可重复调用刷新数据。
    """
    posts = await db.get_publish_posts(limit=100)

    if not posts:
        # 造 5 条虚拟发布内容（带标题与标签，便于特征提取）
        demo_posts = [
            ("读完《活着》：人为什么还要活下去", ["读书笔记", "余华", "活着"], "xiaohongshu"),
            ("3个方法帮你戒掉信息焦虑", ["成长", "自律", "干货"], "xiaohongshu"),
            ("合肥方塘探店：便宜到离谱的早餐", ["探店", "合肥", "美食"], "xiaohongshu"),
            ("为什么我劝你别再熬夜了", ["健康", "科普"], "bilibili"),
            ("RAG 到底是啥？一分钟讲明白", ["AI", "技术", "科普"], "bilibili"),
            ("深夜随笔：我们都在假装长大", ["随笔", "深夜", "情感"], "wechat"),
        ]
        for title, tags, _plat in demo_posts:
            await db.add_publish_post(title=title, content="", tags=tags)
        posts = await db.get_publish_posts(limit=100)

    if not posts:
        return {"seeded": 0, "reason": "无法创建演示发布内容"}

    seeded = 0
    # 给每条 post 分配平台并灌入随机互动数据（约 25% 爆款）
    plat_cycle = ["xiaohongshu", "bilibili", "wechat"]
    for idx, p in enumerate(posts):
        platform = plat_cycle[idx % len(plat_cycle)]
        views = random.randint(500, 50000)
        if random.random() > 0.75:  # 爆款
            likes = random.randint(2000, 8000)
            collects = random.randint(1000, 5000)
            comments = random.randint(200, 1000)
            shares = random.randint(100, 800)
        else:
            likes = random.randint(10, 300)
            collects = random.randint(5, 200)
            comments = random.randint(0, 50)
            shares = random.randint(0, 30)
        await db.upsert_publish_metrics(
            post_id=p["id"], platform=platform,
            views=views, likes=likes, collects=collects,
            comments=comments, shares=shares,
        )
        seeded += 1

    return {"seeded": seeded, "note": "演示数据已灌入，可执行爆款分析"}
