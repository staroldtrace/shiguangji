"""
routers/souls.py — 平台 Soul 文件管理 API（v3 闭环：爆款反哺生成）
读取/更新平台 Soul、触发爆款规律归纳、查看版本历史
"""

import logging

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

import database as db
from souls import updater

logger = logging.getLogger("shiguangji")

router = APIRouter(prefix="/api/souls", tags=["souls"])


def _get_ai_gateway(request: Request):
    return getattr(request.app.state, "ai_gateway", None)


@router.get("")
async def list_souls():
    """列出所有平台 Soul"""
    try:
        return await db.get_all_platform_souls()
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


@router.get("/{platform}")
async def get_soul(platform: str):
    """获取某平台 Soul 详情"""
    try:
        soul = await db.get_platform_soul(platform)
        if not soul:
            return JSONResponse(status_code=404, content={"error": "平台 Soul 不存在"})
        return soul
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


@router.put("/{platform}/tone")
async def update_tone(platform: str, payload: dict):
    """更新人工维护的平台调性段（auto_rules 不受影响）"""
    try:
        tone = payload.get("tone", "")
        await db.update_platform_soul_tone(platform, tone)
        return {"ok": True}
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


@router.post("/{platform}/update")
async def update_soul(platform: str, request: Request):
    """用爆款特征更新该平台 Soul 的 auto_rules（version+1 并留档）"""
    try:
        gateway = _get_ai_gateway(request)
        return await updater.update_platform_soul(platform, ai_gateway=gateway)
    except Exception as e:
        logger.error(f"[souls] 更新 Soul 失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": str(e)})


@router.get("/{platform}/versions")
async def soul_versions(platform: str):
    """获取某平台 Soul 的版本历史"""
    try:
        return await db.get_soul_versions(platform=platform)
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})
