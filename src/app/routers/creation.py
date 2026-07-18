"""
routers/creation.py -- AI 创作工坊模块
灵感碎片 (Whispers)、模板 (Templates)、草稿 (Drafts)、AI 生成
"""

import logging

from fastapi import APIRouter, Request, Query
from fastapi.responses import JSONResponse

import database as db
import soul_analyzer as sa
from souls import updater as soul_updater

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


# ── Soul Analyzer ────────────────────────────────────────

@router.post("/analyze")
async def analyze_content(payload: dict):
    """分析灵感内容，提取情绪/主题/美学/推荐风格"""
    content = (payload.get("content") or "").strip()
    if not content:
        return JSONResponse(status_code=400, content={"error": "内容不能为空"})
    try:
        result = sa.analyze_content(content)
        return result
    except Exception as e:
        logger.error(f"[creation] 分析失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": f"分析失败: {e}"})


# ── Draft Generation Pipeline ────────────────────────────

@router.post("/drafts/generate")
async def generate_draft_pipeline(payload: dict, request: Request):
    """
    一键生成流水线：灵感 → 分析 → 模板匹配 → AI生成文案 → 存草稿
    参数:
        whisper_ids: 灵感ID列表
        style: 风格模板名（可选，不传则自动匹配）
        platform: 目标平台（可选）
        auto_generate: 是否自动调用AI生成文案（默认 true）
    """
    whisper_ids = payload.get("whisper_ids") or []
    if not whisper_ids:
        return JSONResponse(status_code=400, content={"error": "请选择至少一条灵感"})

    platform = (payload.get("platform") or "").strip()
    auto_generate = payload.get("auto_generate", True)

    try:
        # ── 1. 加载灵感 ──
        whispers = []
        for wid in whisper_ids:
            w = await db.get_whisper(wid)
            if w:
                whispers.append(w)
        if not whispers:
            return JSONResponse(status_code=400, content={"error": "未找到任何有效灵感记录"})

        # ── 2. Soul Analyzer 分析 ──
        analysis = sa.analyze_whispers(whispers)
        mood = analysis["mood"]
        themes = analysis["themes"]
        aesthetic = analysis["aesthetic"]
        all_tags = analysis["all_tags"]
        combined = analysis["combined_content"]

        # ── 3. 风格匹配 ──
        style = (payload.get("style") or "").strip()
        if not style:
            style = analysis["recommended_style"]

        # ── 4. 构建提示词 ──
        themes_str = "、".join(themes)
        prompts = sa.build_prompt(style, combined, mood, themes_str, aesthetic, platform)

        # ── 4.5 注入平台 Soul（爆款规律反哺生成）──
        # 读取该平台由爆款分析动态更新的 tone + auto_rules，叠加到 system_prompt
        soul_extra = await soul_updater.build_soul_system_prompt(platform)
        if soul_extra:
            prompts["system_prompt"] = (prompts["system_prompt"] + "\n\n" + soul_extra).strip()

        # ── 5. 生成标题 ──
        title = payload.get("title", "")
        if not title:
            first = whispers[0]["content"]
            title = first[:20] + ("..." if len(first) > 20 else "")

        # ── 6. 存储初始草稿 ──
        draft_id = await db.add_draft(
            whisper_ids=whisper_ids,
            title=title,
            style=style,
            prompt=prompts["copy_prompt"],
            copy_text=combined,
            tags=all_tags,
            platform=platform,
        )

        # ── 7. 可选: 自动调用 AI 生成文案 ──
        generated_text = ""
        image_url = ""
        if auto_generate:
            gateway = _get_ai_gateway(request)
            if gateway:
                # 生成文案
                result = await gateway.generate_text(
                    prompt=prompts["copy_prompt"],
                    system_prompt=prompts["system_prompt"],
                    module="creation",
                )
                generated_text = result.get("text", "")
                if generated_text and not generated_text.startswith("[Error"):
                    await db.update_draft(draft_id, copy=generated_text)

                # 生成配图
                try:
                    img_result = await gateway.generate_image(
                        prompt=prompts["image_prompt"],
                    )
                    image_url = img_result.get("image_url", "")
                    if image_url:
                        await db.update_draft(draft_id, image_urls=[image_url])
                except Exception as img_err:
                    logger.warning(f"[creation] 配图生成失败（非致命）: {img_err}")

        # ── 8. 返回完整结果 ──
        draft = await db.get_draft(draft_id)
        return {
            **draft,
            "analysis": {
                "mood": mood,
                "themes": themes,
                "aesthetic": aesthetic,
                "recommended_style": analysis["recommended_style"],
            },
            "prompts": prompts,
            "generated_text": generated_text,
            "image_url": image_url,
        }

    except JSONResponse:
        raise
    except Exception as e:
        logger.error(f"[creation] 一键生成失败: {e}", exc_info=True)
        return JSONResponse(status_code=500, content={"error": f"生成失败: {e}"})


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
            module="creation",
        )
        text = result.get("text", "")
        tokens_used = result.get("tokens_used", 0)
        model_used = result.get("model", model or "unknown")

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
