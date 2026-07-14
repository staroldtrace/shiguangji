"""
routers/creation.py — AI 创作模块（Phase 3 占位）
"""

from fastapi import APIRouter

router = APIRouter(prefix="/api/creation", tags=["creation"])


@router.get("/status")
async def creation_status():
    return {
        "status": "coming_soon",
        "module": "AI 创作工坊 (autosocialmedia)",
        "phase": "Phase 3",
        "features": ["灵感库与素材收集", "AI 文案生成", "AI 配图生成", "多风格模板"],
    }
