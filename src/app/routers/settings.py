"""
routers/settings.py — 系统设置、许可证、更新检查 API
"""

import json
from fastapi import APIRouter, Request

import database as db
from config import CONFIG_FILE

router = APIRouter(prefix="/api", tags=["settings"])


# ─── 设置 ──────────────────────────────────────────────────

@router.get("/settings")
async def get_settings():
    return await db.get_settings()


@router.post("/settings")
async def update_settings(payload: dict, request: Request):
    await db.set_settings(payload)
    settings = await db.get_settings()
    request.app.state.manager.update_settings(settings)
    # Reload AI gateway config if settings include AI-related fields
    ai_gw = getattr(request.app.state, "ai_gateway", None)
    if ai_gw:
        await ai_gw.load_config()
    return {"ok": True, "settings": settings}


# ─── 许可证 ────────────────────────────────────────────────

@router.get("/license/status")
async def license_status(request: Request):
    license_mgr = request.app.state.license_mgr
    return {
        "tier": license_mgr.tier,
        "machine_id": license_mgr.machine_id,
        "node_limit": license_mgr.node_limit,
    }


@router.post("/license/activate")
async def activate_license(payload: dict, request: Request):
    license_mgr = request.app.state.license_mgr
    key = payload.get("key", "").strip()
    if not key:
        return {"error": "请输入许可证密钥"}
    ok = license_mgr.activate(key)
    return {"ok": ok, "tier": license_mgr.tier}


# ─── 用户协议 ──────────────────────────────────────────────

@router.get("/agreement/status")
async def agreement_status():
    config = {}
    if CONFIG_FILE.exists():
        try:
            config = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"agreed": config.get("user_agreed", False)}


@router.post("/agreement/accept")
async def accept_agreement():
    config = {}
    if CONFIG_FILE.exists():
        try:
            config = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    config["user_agreed"] = True
    CONFIG_FILE.write_text(
        json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return {"ok": True}


# ─── 更新检查 ──────────────────────────────────────────────

@router.get("/update/check")
async def check_update(request: Request):
    updater = request.app.state.updater
    return await updater.check()
