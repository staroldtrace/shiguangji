"""
routers/publish.py — 发布管理模块
"""

from fastapi import APIRouter, Request, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import Optional, List
import time

import database as db

router = APIRouter(prefix="/api/publish", tags=["publish"])


# ── Request Models ──────────────────────────────────────────────

class AccountCreate(BaseModel):
    platform: str
    account_name: str

class PostCreate(BaseModel):
    draft_id: Optional[int] = None
    title: str = ""
    content: str = ""
    media_paths: Optional[List[str]] = None
    tags: Optional[List[str]] = None

class PublishRequest(BaseModel):
    post_id: int
    account_ids: List[int]

class ScheduleRequest(BaseModel):
    post_id: int
    account_ids: List[int]
    scheduled_at: float  # Unix timestamp


# ── 1. GET /api/publish/platforms ──────────────────────────────

@router.get("/platforms")
async def get_platforms(request: Request):
    """Returns static list of supported platforms."""
    ps = request.app.state.publish_service
    return ps.get_platforms()


# ── 2. GET /api/publish/accounts ───────────────────────────────

@router.get("/accounts")
async def list_accounts(request: Request, platform: Optional[str] = None):
    """List publish accounts, optionally filtered by platform."""
    accounts = await db.get_publish_accounts(platform=platform)
    return accounts


# ── 3. POST /api/publish/accounts ──────────────────────────────

@router.post("/accounts")
async def create_account(request: Request, body: AccountCreate):
    """Add a new publish account."""
    ps = request.app.state.publish_service
    cookie_file = str(ps.get_cookie_path(body.platform, body.account_name))
    new_id = await db.add_publish_account(
        platform=body.platform,
        account_name=body.account_name,
        cookie_file=cookie_file,
    )
    return {"id": new_id}


# ── 4. POST /api/publish/accounts/{account_id}/login ──────────

@router.post("/accounts/{account_id}/login")
async def login_account(request: Request, account_id: int):
    """Trigger login flow for a specific account."""
    account = await db.get_publish_account(account_id)
    if not account:
        return JSONResponse(status_code=404, content={"error": "账号不存在"})

    ps = request.app.state.publish_service
    result = await ps.login(account["platform"], account["account_name"])

    # Update account status based on login result
    status_map = {
        "success": "active",
        "already_logged_in": "active",
        "failed": "error",
        "timeout": "error",
        "error": "error",
        "sau_not_found": "error",
    }
    new_status = status_map.get(result.get("status"), "error")
    await db.update_publish_account(account_id, status=new_status)

    return result


# ── 5. GET /api/publish/accounts/{account_id}/check ───────────

@router.get("/accounts/{account_id}/check")
async def check_account(request: Request, account_id: int):
    """Check if an account's cookie is still valid."""
    account = await db.get_publish_account(account_id)
    if not account:
        return JSONResponse(status_code=404, content={"error": "账号不存在"})

    ps = request.app.state.publish_service
    result = await ps.check_cookie(account["platform"], account["account_name"])

    # Update account status and last_checked timestamp
    new_status = "active" if result.get("valid") else "expired"
    await db.update_publish_account(
        account_id,
        status=new_status,
        last_checked=time.time(),
    )

    return result


# ── 6. DELETE /api/publish/accounts/{account_id} ──────────────

@router.delete("/accounts/{account_id}")
async def delete_account(request: Request, account_id: int):
    """Delete a publish account."""
    await db.delete_publish_account(account_id)
    return {"ok": True}


# ── 7. POST /api/publish/posts ────────────────────────────────

@router.post("/posts")
async def create_post(request: Request, body: PostCreate):
    """Create a publish post (content ready for publishing)."""
    new_id = await db.add_publish_post(
        draft_id=body.draft_id,
        title=body.title,
        content=body.content,
        media_paths=body.media_paths,
        tags=body.tags,
    )
    return {"id": new_id}


# ── 8. GET /api/publish/posts ─────────────────────────────────

@router.get("/posts")
async def list_posts(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """List publish posts."""
    posts = await db.get_publish_posts(limit=limit, offset=offset)
    return posts


# ── 9. POST /api/publish/publish ──────────────────────────────

@router.post("/publish")
async def publish_now(request: Request, body: PublishRequest):
    """Publish a post to one or more accounts immediately."""
    post = await db.get_publish_posts(limit=1, offset=0)
    # Fetch the specific post by scanning (MVP approach)
    all_posts = await db.get_publish_posts(limit=1000, offset=0)
    target_post = None
    for p in all_posts:
        if p["id"] == body.post_id:
            target_post = p
            break

    if not target_post:
        return JSONResponse(status_code=404, content={"error": "Post 不存在"})

    ps = request.app.state.publish_service
    results = []

    for account_id in body.account_ids:
        account = await db.get_publish_account(account_id)
        if not account:
            results.append({"account_id": account_id, "status": "error", "message": "账号不存在"})
            continue

        # Create a publish task record
        task_id = await db.add_publish_task(
            post_id=body.post_id,
            account_id=account_id,
            platform=account["platform"],
        )

        # Execute publish inline (MVP)
        import json
        media_paths = target_post.get("media_paths") or []
        if isinstance(media_paths, str):
            try:
                media_paths = json.loads(media_paths)
            except (json.JSONDecodeError, TypeError):
                media_paths = [media_paths]

        tags = target_post.get("tags") or []
        if isinstance(tags, str):
            try:
                tags = json.loads(tags)
            except (json.JSONDecodeError, TypeError):
                tags = []

        publish_result = await ps.publish(
            platform=account["platform"],
            account_name=account["account_name"],
            media_paths=media_paths,
            title=target_post.get("title", ""),
            content=target_post.get("content", ""),
            tags=tags,
        )

        # Update task status based on publish result
        task_status = "success" if publish_result.get("status") == "success" else "failed"
        await db.update_publish_task(
            task_id,
            status=task_status,
            result=json.dumps(publish_result, ensure_ascii=False),
            completed_at=time.time(),
        )

        results.append({
            "task_id": task_id,
            "account_id": account_id,
            "platform": account["platform"],
            **publish_result,
        })

    return {"results": results}


# ── 10. POST /api/publish/schedule ────────────────────────────

@router.post("/schedule")
async def schedule_publish(request: Request, body: ScheduleRequest):
    """Schedule a post for future publishing to one or more accounts."""
    task_ids = []
    for account_id in body.account_ids:
        account = await db.get_publish_account(account_id)
        if not account:
            continue

        task_id = await db.add_publish_task(
            post_id=body.post_id,
            account_id=account_id,
            platform=account["platform"],
            scheduled_at=body.scheduled_at,
        )
        task_ids.append(task_id)

    return {"task_ids": task_ids}


# ── 11. GET /api/publish/tasks ────────────────────────────────

@router.get("/tasks")
async def list_tasks(
    request: Request,
    status: Optional[str] = None,
    limit: int = Query(50, ge=1, le=200),
):
    """List publish tasks, optionally filtered by status."""
    tasks = await db.get_publish_tasks(status=status, limit=limit)
    return tasks


# ── 12. DELETE /api/publish/tasks/{task_id} ───────────────────

@router.delete("/tasks/{task_id}")
async def cancel_task(request: Request, task_id: int):
    """Cancel a scheduled publish task."""
    await db.update_publish_task(task_id, status="cancelled")
    return {"ok": True}


# ── 13. GET /api/publish/history ──────────────────────────────

@router.get("/history")
async def publish_history(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    """Get publish history (all tasks regardless of status)."""
    tasks = await db.get_publish_tasks(limit=limit)
    return tasks


# ── 14. GET /api/publish/status ───────────────────────────────

@router.get("/status")
async def publish_status(request: Request):
    """Return publish module status."""
    ps = request.app.state.publish_service
    return {
        "status": "active",
        "module": "publish",
        "sau_available": bool(ps._find_sau()),
    }
