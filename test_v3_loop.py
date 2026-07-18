"""v3 闭环集成测试：init_db → 灌数据 → 爆款分析 → Soul 更新 → 生成注入。
用临时数据库，不污染真实数据。
运行: python test_v3_loop.py
"""
import asyncio
import sys
import tempfile
from pathlib import Path

# 让 import 能找到 src 下的模块
SRC = Path(__file__).parent / "src"
sys.path.insert(0, str(SRC))

# 用临时 db
import database as db
tmp_db = Path(tempfile.gettempdir()) / "sgj_v3_test.db"
if tmp_db.exists():
    tmp_db.unlink()
db.DB_PATH = tmp_db

from analytics import collector, hit_finder
from souls import updater


async def main():
    print("== 1. init_db ==")
    await db.init_db()
    souls = await db.get_all_platform_souls()
    print(f"  表创建完成，预置平台 Soul: {[s['platform'] for s in souls]}")

    print("\n== 2. seed_demo_metrics（数据回收演示）==")
    r = await collector.seed_demo_metrics()
    print(f"  {r}")

    overview = await db.get_metrics_overview()
    print(f"  互动总览: {[(o['platform'], o['posts'], 'views='+str(o['views'])) for o in overview]}")

    print("\n== 3. find_hits（爆款分析）==")
    r = await hit_finder.find_hits()
    print(f"  analyzed={r['analyzed']} hits={r['hits']}")
    for p in r.get("platforms", []):
        print(f"    {p['platform']}: {p['hits']}/{p['total']} 爆款 (阈值 {p['threshold']})")

    print("\n== 4. update_platform_soul（Soul 反哺，无 AI 走降级）==")
    target = None
    for p in r.get("platforms", []):
        if p["hits"] > 0:
            target = p["platform"]
            break
    if not target:
        target = "xiaohongshu"
    r = await updater.update_platform_soul(target, ai_gateway=None)
    print(f"  平台={r.get('platform')} new_version={r.get('new_version')} patterns={r.get('patterns_count')}")
    print(f"  rules 预览: {(r.get('rules') or '')[:120]}...")

    print("\n== 5. build_soul_system_prompt（生成时注入）==")
    sp = await updater.build_soul_system_prompt(target)
    print(f"  {target} Soul prompt 长度={len(sp)}")
    print(f"  内容预览: {sp[:200]}")

    print("\n== 6. hit_patterns 与 soul_versions 留档 ==")
    patterns = await db.get_hit_patterns(platform=target)
    print(f"  {target} 爆款特征 {len(patterns)} 条")
    versions = await db.get_soul_versions(platform=target)
    print(f"  {target} Soul 版本历史 {len(versions)} 条")

    print("\n== 7. 选题候选（发现端）==")
    tid = await db.add_topic_candidate(source="download", title="测试选题：AI 与内容创作", heat_score=88)
    topics = await db.get_topic_candidates(limit=5)
    print(f"  选题候选 {len(topics)} 条，首条: {topics[0]['title'] if topics else '无'}")

    print("\n✅ v3 闭环测试全部通过")


if __name__ == "__main__":
    asyncio.run(main())
