"""
routers/analytics.py — 数据回收与爆款分析 API（v3 闭环反馈端）
互动数据录入、总览、爆款识别、爆款特征查询、演示数据灌入
"""

import logging

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

import database as db
from analytics import hit_finder, collector

logger = logging.getLogger("shiguangji")

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/metrics")
async def list_metrics(
    platform: str = None,
    only_hits: bool = False,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    """获取发布互动数据列表（带帖子标题/标签）"""
    try:
        return await db.get_publish_metrics(platform=platform, only_hits=only_hits, limit=limit, offset=offset)
    except Exception as e:
        logger.error(f"[analytics] 获取互动数据失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": str(e)})


@router.post("/metrics")
async def record_metrics(payload: dict):
    """手动录入某条发布内容的互动数据（post_id + platform 唯一，可重复更新）"""
    try:
        post_id = payload.get("post_id")
        platform = (payload.get("platform") or "").strip()
        if not post_id or not platform:
            return JSONResponse(status_code=400, content={"error": "post_id 和 platform 必填"})
        rate = await collector.record_metrics(
            post_id=post_id, platform=platform,
            views=payload.get("views", 0), likes=payload.get("likes", 0),
            collects=payload.get("collects", 0), comments=payload.get("comments", 0),
            shares=payload.get("shares", 0),
        )
        return {"ok": True, "interaction_rate": rate}
    except Exception as e:
        logger.error(f"[analytics] 录入互动数据失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": str(e)})


@router.get("/overview")
async def overview():
    """按平台聚合的互动数据总览（数据看板用）"""
    try:
        return await db.get_metrics_overview()
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


@router.post("/hits/find")
async def find_hits(payload: dict = None):
    """触发爆款分析：按平台 P75 识别爆款并提取特征"""
    try:
        payload = payload or {}
        platform = payload.get("platform")
        threshold = payload.get("threshold_pct", 75)
        return await hit_finder.find_hits(platform=platform, threshold_pct=threshold)
    except Exception as e:
        logger.error(f"[analytics] 爆款分析失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": str(e)})


@router.get("/hits")
async def list_hit_patterns(platform: str = None):
    """获取爆款特征列表"""
    try:
        return await db.get_hit_patterns(platform=platform)
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


@router.post("/seed")
async def seed_demo():
    """灌入演示互动数据（无真实发布时造虚拟内容，让闭环可跑通）"""
    try:
        return await collector.seed_demo_metrics()
    except Exception as e:
        logger.error(f"[analytics] 灌入演示数据失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": str(e)})
