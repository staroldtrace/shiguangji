"""
routers/radar.py — 选题雷达（发现端）API
下载完成自动入选题池 + 手动添加选题候选 + 标记已用
"""

import logging

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

import database as db

logger = logging.getLogger("shiguangji")

router = APIRouter(prefix="/api/radar", tags=["radar"])


@router.get("/topics")
async def list_topics(
    source: str = None,
    status: str = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    """获取选题候选列表（按热度降序）"""
    try:
        return await db.get_topic_candidates(source=source, status=status, limit=limit, offset=offset)
    except Exception as e:
        logger.error(f"[radar] 获取选题失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": str(e)})


@router.post("/topics")
async def add_topic(payload: dict):
    """手动添加选题候选"""
    try:
        title = (payload.get("title") or "").strip()
        if not title:
            return JSONResponse(status_code=400, content={"error": "标题不能为空"})
        tid = await db.add_topic_candidate(
            source=payload.get("source", "manual"),
            title=title,
            summary=payload.get("summary", ""),
            heat_score=payload.get("heat_score", 0),
            platform=payload.get("platform", ""),
            url=payload.get("url", ""),
        )
        return {"id": tid}
    except Exception as e:
        logger.error(f"[radar] 添加选题失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": str(e)})


@router.post("/topics/{topic_id}/use")
async def use_topic(topic_id: int):
    """标记选题已使用（跳转创作）"""
    try:
        await db.update_topic_status(topic_id, "used")
        return {"ok": True}
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})
