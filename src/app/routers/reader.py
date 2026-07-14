"""
routers/reader.py — 阅读器模块（Phase 2 占位）
"""

from fastapi import APIRouter

router = APIRouter(prefix="/api/reader", tags=["reader"])


@router.get("/status")
async def reader_status():
    return {
        "status": "coming_soon",
        "module": "智能阅读器 (smartread)",
        "phase": "Phase 2",
        "features": ["AI 电子书阅读", "RAG 智能问答", "笔记与标注", "书架管理"],
    }
