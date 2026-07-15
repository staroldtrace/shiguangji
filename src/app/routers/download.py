"""
routers/download.py — 下载模块 API
URL解析、下载任务管理、历史记录、Cookie测试、系统信息、日志
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, PlainTextResponse

import database as db
from config import DOWNLOAD_DIR, LOG_DIR

router = APIRouter(prefix="/api", tags=["download"])


def _get_manager(request: Request):
    return request.app.state.manager


def _get_logger(request: Request):
    return request.app.state.logger


# ─── URL 解析 ──────────────────────────────────────────────

@router.post("/parse")
async def parse_url(payload: dict, request: Request):
    manager = _get_manager(request)
    logger = _get_logger(request)
    url = payload.get("url", "").strip()
    if not url:
        return {"error": "请输入URL"}
    fetch_count = payload.get("fetch_count", 50)
    logger.info(f"[解析] URL: {url}, fetch_count={fetch_count}")
    result = await manager.parse_url(url, fetch_count=fetch_count)
    if result.get("error"):
        logger.warning(f"[解析] 失败: {result['error']}")
    else:
        logger.info(f"[解析] 成功: {result.get('title', '?')}")
    return result


# ─── 创建下载 ──────────────────────────────────────────────

@router.post("/download")
async def create_download(payload: dict, request: Request):
    manager = _get_manager(request)
    logger = _get_logger(request)
    url = payload.get("url", "").strip()
    if not url:
        return {"error": "请输入URL"}
    try:
        options = {
            "format": payload.get("format", "mp3"),
            "download_dir": payload.get("download_dir", ""),
            "embed_subtitles": payload.get("embed_subtitles", False),
            "embed_thumbnail": payload.get("embed_thumbnail", True),
            "speed_limit": payload.get("speed_limit", ""),
            "playlist": payload.get("playlist", False),
            "playlist_range": payload.get("playlist_range", ""),
            "keyword_filter": payload.get("keyword_filter", ""),
            "extra_args": payload.get("extra_args", ""),
        }
        task = await manager.create_task(url, options)
        logger.info(f"[下载] 任务已创建: id={task.id}, url={url}, format={options.get('format')}")
        db_id = await db.add_download(
            url=url,
            title=payload.get("title", ""),
            thumbnail=payload.get("thumbnail", ""),
            duration=payload.get("duration", 0),
            format_note=options.get("format", ""),
        )
        task.db_id = db_id
        return {"task_id": task.id, "status": "queued"}
    except Exception as e:
        logger.error(f"[下载] 创建任务失败: {e}", exc_info=True)
        return {"error": f"创建下载任务失败: {e}"}


# ─── 批量下载 ──────────────────────────────────────────────

@router.post("/download-batch")
async def create_batch_download(payload: dict, request: Request):
    manager = _get_manager(request)
    logger = _get_logger(request)
    urls = payload.get("urls", [])
    if not urls:
        return {"error": "未选择任何视频"}
    options = {
        "format": payload.get("format", "mp3"),
        "download_dir": payload.get("download_dir", ""),
        "embed_subtitles": payload.get("embed_subtitles", False),
        "embed_thumbnail": payload.get("embed_thumbnail", True),
        "speed_limit": payload.get("speed_limit", ""),
        "playlist": False,
        "keyword_filter": payload.get("keyword_filter", ""),
        "extra_args": payload.get("extra_args", ""),
    }
    import uuid
    batch_id = str(uuid.uuid4())[:8]
    task_ids = []
    for item in urls:
        url = item.get("url", "").strip() if isinstance(item, dict) else str(item).strip()
        title = item.get("title", "") if isinstance(item, dict) else ""
        if not url:
            continue
        try:
            task = await manager.create_task(url, options)
            task.title = title or task.title
            db_id = await db.add_download(
                url=url, title=title,
                thumbnail=item.get("thumbnail", "") if isinstance(item, dict) else "",
                duration=item.get("duration", 0) if isinstance(item, dict) else 0,
                format_note=options.get("format", ""),
            )
            task.db_id = db_id
            task_ids.append(task.id)
        except Exception as e:
            logger.error(f"[批量下载] 创建任务失败 url={url}: {e}")
    logger.info(f"[批量下载] batch_id={batch_id}, 创建 {len(task_ids)}/{len(urls)} 个任务")
    return {"batch_id": batch_id, "task_ids": task_ids, "count": len(task_ids)}


# ─── 任务管理 ──────────────────────────────────────────────

@router.get("/tasks")
async def get_tasks(request: Request):
    return _get_manager(request).get_tasks()


@router.get("/tasks/{task_id}")
async def get_task(task_id: str, request: Request):
    t = _get_manager(request).get_task(task_id)
    if not t:
        return {"error": "任务不存在"}
    return t


@router.delete("/tasks/{task_id}")
async def cancel_task(task_id: str, request: Request):
    ok = await _get_manager(request).cancel_task(task_id)
    return {"ok": ok}


@router.post("/tasks/{task_id}/remove")
async def remove_task(task_id: str, request: Request):
    ok = await _get_manager(request).remove_task(task_id)
    return {"ok": ok}


@router.get("/tasks/{task_id}/folder")
async def open_task_folder(task_id: str, request: Request):
    manager = _get_manager(request)
    task = manager.get_task(task_id)
    if not task:
        return {"error": "任务不存在"}
    folder = ""
    if task.get("output_path") and os.path.isfile(task["output_path"]):
        folder = os.path.dirname(task["output_path"])
    else:
        settings = await db.get_settings()
        download_dir = settings.get("download_dir") or str(DOWNLOAD_DIR)
        folder = os.path.join(download_dir, task_id)
    if folder and os.path.isdir(folder):
        os.startfile(folder)
        return {"ok": True, "path": folder}
    return {"error": "文件夹不存在", "path": folder}


# ─── 下载历史 ──────────────────────────────────────────────

@router.get("/history")
async def get_history(limit: int = 50, offset: int = 0, search: str = None):
    return await db.get_history(limit, offset, search)


@router.delete("/history/{download_id}")
async def delete_history(download_id: int):
    await db.delete_history(download_id)
    return {"ok": True}


@router.post("/open-folder")
async def open_folder_by_path(payload: dict):
    """通过路径打开文件夹（用于历史页面）"""
    path = (payload.get("path") or "").strip()
    if not path:
        return {"error": "路径为空"}
    if os.path.isfile(path):
        folder = os.path.dirname(path)
    elif os.path.isdir(path):
        folder = path
    else:
        return {"error": "路径不存在", "path": path}
    try:
        os.startfile(folder)
        return {"ok": True, "path": folder}
    except Exception as e:
        return {"error": f"无法打开文件夹: {e}"}


# ─── Cookie 测试 ───────────────────────────────────────────

@router.post("/test-cookie")
async def test_cookie(payload: dict, request: Request):
    manager = _get_manager(request)
    logger = _get_logger(request)
    settings = await db.get_settings()
    cookie_browser = settings.get("cookie_browser", "")
    cookie_file = settings.get("cookie_file", "")
    if not cookie_browser and not cookie_file:
        return {"ok": False, "error": "未配置任何 Cookie 来源。请先选择浏览器或填写 Cookie 文件路径。"}
    test_url = "https://www.bilibili.com/video/BV1GJ411x7h7"
    logger.info(f"[Cookie测试] browser={cookie_browser}, file={cookie_file}")
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--dump-json", "--no-download",
        "--no-warnings", "--no-check-certificates",
        "--playlist-items", "1",
    ]
    manager._add_common_headers(cmd, test_url)
    if cookie_file and os.path.isfile(cookie_file):
        cmd.extend(["--cookies", cookie_file])
    elif cookie_browser:
        cmd.extend(["--cookies-from-browser", cookie_browser])
    cmd.append(test_url)
    logger.info(f"[Cookie测试] 命令: {' '.join(cmd)}")
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=None,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=60)
        stdout_text = stdout.decode("utf-8", errors="replace").strip() if stdout else ""
        stderr_text = stderr.decode("utf-8", errors="replace").strip() if stderr else ""
        logger.info(f"[Cookie测试] returncode={proc.returncode}")
        if proc.returncode == 0 and stdout_text:
            try:
                info = json.loads(stdout_text.split("\n")[0])
                title = info.get("title", "未知标题")
                return {"ok": True, "title": title, "message": f"Cookie 生效！成功解析：{title}"}
            except json.JSONDecodeError:
                return {"ok": True, "message": "Cookie 有效（yt-dlp 返回成功，但输出非 JSON）"}
        err_lower = stderr_text.lower()
        hints = []
        if "could not open" in err_lower or "database" in err_lower or "locked" in err_lower:
            hints.append("Cookie 数据库被锁定 — 请先完全关闭 Edge 浏览器（包括托盘图标），再重试")
        if "no suitable" in err_lower or "no cookies" in err_lower or "could not find" in err_lower:
            hints.append("未找到该浏览器的 Cookie — 确认浏览器已安装并至少登录过一次B站")
        if "profile" in err_lower:
            hints.append("浏览器配置文件路径异常 — 可尝试指定 PROFILE 名称，如 edge::Default")
        if "decrypt" in err_lower or "key" in err_lower or "secret" in err_lower:
            hints.append("Cookie 解密失败 — 这是 Windows DPAPI 限制，请换用 Cookie 文件方案")
        if "412" in stderr_text or "Precondition Failed" in stderr_text:
            hints.append("Cookie 已提取但B站仍返回 412 — 浏览器可能未登录B站，或登录态已过期")
        if not hints:
            hints.append(f"yt-dlp 返回码 {proc.returncode}")
        full_error = stderr_text[-600:] if len(stderr_text) > 600 else stderr_text
        return {"ok": False, "error": "\n".join(hints), "debug": full_error}
    except asyncio.TimeoutError:
        logger.error("[Cookie测试] 超时")
        return {"ok": False, "error": "测试超时（60秒），请检查网络连接"}
    except Exception as e:
        logger.error(f"[Cookie测试] 异常: {e}", exc_info=True)
        return {"ok": False, "error": f"测试异常: {e}"}


# ─── 系统信息 ──────────────────────────────────────────────

@router.get("/system")
async def system_info(request: Request):
    from config import APP_VERSION
    from downloader import FFMPEG_PATH
    info = {
        "python": sys.executable,
        "yt_dlp_dir": "pip-installed",
        "ffmpeg": FFMPEG_PATH or "未找到",
        "platform": sys.platform,
        "app_version": APP_VERSION,
    }
    dl_dir = DOWNLOAD_DIR
    if dl_dir.exists():
        total = sum(f.stat().st_size for f in dl_dir.rglob("*") if f.is_file())
        info["downloads_size"] = total
        info["downloads_size_human"] = _human_size(total)
    return info


# ─── 日志 ──────────────────────────────────────────────────

@router.get("/logs")
async def get_logs(lines: int = 200, request: Request = None):
    LOG_FILE = LOG_DIR / "app.log"
    try:
        if not LOG_FILE.exists():
            return {"lines": [], "file": str(LOG_FILE)}
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            all_lines = f.readlines()
        return {
            "lines": [l.rstrip() for l in all_lines[-lines:]],
            "file": str(LOG_FILE),
            "total_lines": len(all_lines),
        }
    except Exception as e:
        return {"error": str(e), "lines": []}


@router.get("/logs/file")
async def download_log_file():
    LOG_FILE = LOG_DIR / "app.log"
    if LOG_FILE.exists():
        return FileResponse(LOG_FILE, filename="shiguangji.log", media_type="text/plain")
    return PlainTextResponse("日志文件不存在")


# ─── 工具函数 ──────────────────────────────────────────────

def _human_size(size: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} PB"
