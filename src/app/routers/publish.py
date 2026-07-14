"""
routers/publish.py — 发布管理模块（Phase 3 占位）
"""

from fastapi import APIRouter

router = APIRouter(prefix="/api/publish", tags=["publish"])


@router.get("/status")
async def publish_status():
    return {
        "status": "coming_soon",
        "module": "发布管理中心",
        "phase": "Phase 3",
        "features": ["多平台账号管理", "内容排期日历", "一键多平台发布", "数据分析看板"],
    }
