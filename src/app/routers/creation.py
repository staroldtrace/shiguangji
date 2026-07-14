"""
routers/creation.py -- AI 创作工坊模块
灵感碎片 (Whispers)、模板 (Templates)、草稿 (Drafts)、AI 生成
"""

import logging

from fastapi import APIRouter, Request, Query
from fastapi.responses import JSONResponse

import database as db

logger = logging.getLogger("shiguangji")

router = APIRouter(prefix="/api/creation", tags=["creation"])


# ── Helpers ────────────────────────────────────────────────

def _get_ai_gateway(request: Request):
    """获取 AI 网关实例，未初始化时返回 None"""
    return getattr(request.app.state, "ai_gateway", None)


# ── Whispers CRUD ─────────────────────────────────────────

@router.get("/whispers")
async def list_whispers(
    category: str = None,
    status: str = None,
    search: str = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    """获取灵感碎片列表"""
    try:
        items = await db.get_whispers(
            category=category, status=status, search=search,
            limit=limit, offset=offset,
        )
        return items
    except Exception as e:
        logger.error(f"[creation] 获取 whispers 失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": f"获取灵感列表失败: {e}"})


@router.post("/whispers")
async def create_whisper(payload: dict):
    """新增灵感碎片"""
    content = (payload.get("content") or "").strip()
    if not content:
        return JSONResponse(status_code=400, content={"error": "内容不能为空"})
    try:
        new_id = await db.add_whisper(
            content=content,
            category=payload.get("category", ""),
            mood=payload.get("mood", ""),
            scene=payload.get("scene", ""),
            tags=payload.get("tags"),
        )
        return {"id": new_id}
    except Exception as e:
        logger.error(f"[creation] 创建 whisper 失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": f"创建灵感失败: {e}"})


@router.get("/whispers/{whisper_id}")
async def get_whisper(whisper_id: int):
    """获取单条灵感碎片"""
    try:
        item = await db.get_whisper(whisper_id)
        if not item:
            return JSONResponse(status_code=404, content={"error": "灵感不存在"})
        return item
    except Exception as e:
        logger.error(f"[creation] 获取 whisper {whisper_id} 失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": f"获取灵感失败: {e}"})


@router.put("/whispers/{whisper_id}")
async def update_whisper(whisper_id: int, payload: dict):
    """更新灵感碎片"""
    try:
        kwargs = {}
        for field in ("content", "category", "mood", "scene", "tags", "status"):
            if field in payload:
                kwargs[field] = payload[field]
        if not kwargs:
            return JSONResponse(status_code=400, content={"error": "没有需要更新的字段"})
        await db.update_whisper(whisper_id, **kwargs)
        return {"ok": True}
    except Exception as e:
        logger.error(f"[creation] 更新 whisper {whisper_id} 失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": f"更新灵感失败: {e}"})


@router.delete("/whispers/{whisper_id}")
async def delete_whisper(whisper_id: int):
    """删除灵感碎片"""
    try:
        await db.delete_whisper(whisper_id)
        return {"ok": True}
    except Exception as e:
        logger.error(f"[creation] 删除 whisper {whisper_id} 失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": f"删除灵感失败: {e}"})


# ── Categories ────────────────────────────────────────────

@router.get("/categories")
async def list_categories():
    """获取灵感分类统计"""
    try:
        return await db.get_whisper_categories()
    except Exception as e:
        logger.error(f"[creation] 获取分类失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": f"获取分类失败: {e}"})


# ── Templates ─────────────────────────────────────────────

@router.get("/templates")
async def list_templates():
    """获取全部创作模板"""
    try:
        return await db.get_templates()
    except Exception as e:
        logger.error(f"[creation] 获取模板列表失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": f"获取模板失败: {e}"})


@router.get("/templates/{template_id}")
async def get_template(template_id: int):
    """获取单个模板详情"""
    try:
        tpl = await db.get_template(template_id)
        if not tpl:
            return JSONResponse(status_code=404, content={"error": "模板不存在"})
        return tpl
    except Exception as e:
        logger.error(f"[creation] 获取模板 {template_id} 失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": f"获取模板失败: {e}"})


# ── Drafts ────────────────────────────────────────────────

@router.post("/drafts")
async def create_draft(payload: dict):
    """
    从灵感碎片创建草稿：
    1. 加载 whisper_ids 对应的灵感记录
    2. 拼接内容，提取 mood / tags
    3. 按 style 查找模板，填充 prompt
    4. 写入 drafts 表，返回草稿（含 prompt 供前端预览/编辑）
    """
    whisper_ids = payload.get("whisper_ids") or []
    if not whisper_ids:
        return JSONResponse(status_code=400, content={"error": "请选择至少一条灵感"})

    style = (payload.get("style") or "").strip()
    platform = (payload.get("platform") or "").strip()

    try:
        # ── 加载灵感记录 ──
        whispers = []
        for wid in whisper_ids:
            w = await db.get_whisper(wid)
            if w:
                whispers.append(w)
        if not whispers:
            return JSONResponse(status_code=400, content={"error": "未找到任何有效灵感记录"})

        # ── 拼接内容 & 提取元信息 ──
        combined_content = "\n\n".join(w["content"] for w in whispers)
        mood = whispers[0].get("mood", "") or ""

        # 合并所有 whispers 的 tags（去重）
        all_tags = []
        seen_tags = set()
        for w in whispers:
            for tag in (w.get("tags") or []):
                if tag and tag not in seen_tags:
                    seen_tags.add(tag)
                    all_tags.append(tag)
        themes = "、".join(all_tags) if all_tags else ""

        # ── 查找匹配模板并填充 prompt ──
        prompt = ""
        if style:
            # 按 name 查找模板
            templates = await db.get_templates()
            matched_tpl = None
            for tpl in templates:
                if tpl.get("name") == style:
                    matched_tpl = tpl
                    break
            if matched_tpl:
                copy_prompt = matched_tpl.get("copy_prompt", "")
                prompt = copy_prompt.format(
                    mood=mood,
                    themes=themes,
                    aesthetic=style,
                )

        # ── 生成初始标题 ──
        title = payload.get("title", "")
        if not title:
            first_content = whispers[0]["content"]
            title = first_content[:20] + ("..." if len(first_content) > 20 else "")

        # ── 存储草稿 ──
        draft_id = await db.add_draft(
            whisper_ids=whisper_ids,
            title=title,
            style=style,
            prompt=prompt,
            copy_text=combined_content,
            tags=all_tags,
            platform=platform,
        )

        # ── 返回完整草稿供前端使用 ──
        draft = await db.get_draft(draft_id)
        return draft

    except JSONResponse:
        raise
    except Exception as e:
        logger.error(f"[creation] 创建草稿失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": f"创建草稿失败: {e}"})


@router.get("/drafts")
async def list_drafts(
    status: str = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    """获取草稿列表"""
    try:
        return await db.get_drafts(status=status, limit=limit, offset=offset)
    except Exception as e:
        logger.error(f"[creation] 获取草稿列表失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": f"获取草稿列表失败: {e}"})


@router.get("/drafts/{draft_id}")
async def get_draft(draft_id: int):
    """获取单个草稿详情"""
    try:
        draft = await db.get_draft(draft_id)
        if not draft:
            return JSONResponse(status_code=404, content={"error": "草稿不存在"})
        return draft
    except Exception as e:
        logger.error(f"[creation] 获取草稿 {draft_id} 失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": f"获取草稿失败: {e}"})


@router.put("/drafts/{draft_id}")
async def update_draft(draft_id: int, payload: dict):
    """更新草稿"""
    try:
        kwargs = {}
        for field in ("title", "copy", "tags", "status", "image_urls", "platform"):
            if field in payload:
                kwargs[field] = payload[field]
        if not kwargs:
            return JSONResponse(status_code=400, content={"error": "没有需要更新的字段"})
        await db.update_draft(draft_id, **kwargs)
        return {"ok": True}
    except Exception as e:
        logger.error(f"[creation] 更新草稿 {draft_id} 失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": f"更新草稿失败: {e}"})


@router.delete("/drafts/{draft_id}")
async def delete_draft(draft_id: int):
    """删除草稿"""
    try:
        await db.delete_draft(draft_id)
        return {"ok": True}
    except Exception as e:
        logger.error(f"[creation] 删除草稿 {draft_id} 失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": f"删除草稿失败: {e}"})


# ── AI Features ───────────────────────────────────────────

@router.post("/ai/generate-text")
async def ai_generate_text(payload: dict, request: Request):
    """调用 AI 生成文案"""
    prompt = (payload.get("prompt") or "").strip()
    if not prompt:
        return JSONResponse(status_code=400, content={"error": "提示词不能为空"})

    gateway = _get_ai_gateway(request)
    if not gateway:
        return JSONResponse(status_code=503, content={"error": "AI 服务未初始化，请检查配置"})

    system_prompt = payload.get("system_prompt", "")
    model = payload.get("model", "")

    try:
        result = await gateway.generate_text(
            prompt=prompt,
            system_prompt=system_prompt,
            model=model,
        )
        text = result.get("text", "")
        tokens_used = result.get("tokens_used", 0)
        model_used = result.get("model", model or "unknown")

        # 记录用量
        try:
            await db.log_ai_usage(
                module="creation",
                action="generate_text",
                provider=result.get("provider", ""),
                model=model_used,
                prompt_tokens=result.get("prompt_tokens", 0),
                completion_tokens=result.get("completion_tokens", 0),
                cost_usd=result.get("cost_usd", 0),
                key_source=result.get("key_source", "user"),
            )
        except Exception as log_err:
            logger.warning(f"[creation] AI 用量记录失败: {log_err}")

        return {"text": text, "tokens_used": tokens_used, "model": model_used}

    except Exception as e:
        logger.error(f"[creation] AI 文案生成失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": f"AI 生成失败: {e}"})


@router.post("/ai/generate-image")
async def ai_generate_image(payload: dict, request: Request):
    """调用 AI 生成配图"""
    prompt = (payload.get("prompt") or "").strip()
    if not prompt:
        return JSONResponse(status_code=400, content={"error": "图片提示词不能为空"})

    gateway = _get_ai_gateway(request)
    if not gateway:
        return JSONResponse(status_code=503, content={"error": "AI 服务未初始化，请检查配置"})

    provider = payload.get("provider", "minimax")

    try:
        result = await gateway.generate_image(
            prompt=prompt,
            provider=provider,
        )
        return {
            "image_url": result.get("image_url", ""),
            "path": result.get("path", ""),
        }

    except Exception as e:
        logger.error(f"[creation] AI 配图生成失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": f"AI 配图生成失败: {e}"})


@router.get("/ai/usage")
async def ai_usage(
    module: str = "creation",
    days: int = Query(default=30, ge=1, le=365),
):
    """获取 AI 用量统计"""
    try:
        return await db.get_ai_usage(module=module, days=days)
    except Exception as e:
        logger.error(f"[creation] 获取 AI 用量失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": f"获取用量失败: {e}"})


# ── Module Status ─────────────────────────────────────────

@router.get("/status")
async def creation_status():
    """创作模块状态"""
    return {"status": "active", "module": "creation"}
