"""
main.py — 拾光集 (Shiguangji) 统一入口
模块化架构：路由分散在各 router 中，此文件仅负责编排
"""

import asyncio
import json
import logging
import logging.handlers
import os
import webbrowser
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

import database as db
from config import APP_NAME, APP_VERSION, APP_TITLE, LOG_DIR, STATIC_DIR, EPUB_DIR, PUBLISH_COOKIES_DIR
from downloader import DownloadManager
from knowledge_graph import KnowledgeGraphBuilder
from license_manager import LicenseManager
from ai_gateway import AIGateway
from epub_service import EpubService
from publish_service import PublishService
from updater import Updater
from app.ws import WSManager

# ── 路由模块 ──────────────────────────────────────────────
from app.routers import download, graph, settings, reader, creation, publish, analytics, souls, radar

# ─── 日志配置 ─────────────────────────────────────────────

LOG_DIR.mkdir(parents=True, exist_ok=True)

logger = logging.getLogger("shiguangji")
logger.setLevel(logging.DEBUG)

_fh = logging.handlers.RotatingFileHandler(
    LOG_DIR / "app.log", maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
)
_fh.setLevel(logging.DEBUG)
_fh.setFormatter(logging.Formatter(
    "%(asctime)s [%(levelname)s] %(name)s: %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
))
logger.addHandler(_fh)

_ch = logging.StreamHandler()
_ch.setLevel(logging.INFO)
_ch.setFormatter(logging.Formatter("[%(levelname)s] %(message)s"))
logger.addHandler(_ch)


# ─── WebSocket 管理器 ──────────────────────────────────────

ws_manager = WSManager()


# ─── 定时发布 Worker ─────────────────────────────────────

async def _scheduled_publish_worker(publish_svc, interval=60):
    """Background task: check for scheduled publish tasks and execute when due."""
    import time as _time
    while True:
        try:
            tasks = await db.get_publish_tasks(status="scheduled", limit=20)
            now = _time.time()
            for task in tasks:
                scheduled = task.get("scheduled_at")
                if not scheduled or scheduled > now:
                    continue
                # Time to execute
                account = await db.get_publish_account(task["account_id"])
                post_rows = await db.get_publish_posts(limit=1000, offset=0)
                post = None
                for p in post_rows:
                    if p["id"] == task["post_id"]:
                        post = p
                        break
                if not post or not account:
                    await db.update_publish_task(task["id"], status="failed", error_msg="帖子或账号不存在", finished_at=now)
                    continue

                try:
                    result = await publish_svc.publish(
                        platform=account["platform"],
                        account_name=account["account_name"],
                        media_paths=post.get("media_paths") or [],
                        title=post.get("title", ""),
                        content=post.get("content", ""),
                        tags=post.get("tags") or [],
                    )
                    status = "success" if result.get("status") == "success" else "failed"
                    error_msg = result.get("message", "") if status == "failed" else ""
                    await db.update_publish_task(task["id"], status=status, error_msg=error_msg, finished_at=now)
                    logger.info(f"[定时发布] 任务 #{task['id']} 完成: {status}")
                except Exception as e:
                    await db.update_publish_task(task["id"], status="failed", error_msg=str(e), finished_at=now)
                    logger.error(f"[定时发布] 任务 #{task['id']} 失败: {e}")
        except Exception as e:
            logger.error(f"[定时发布] Worker 异常: {e}")
        await asyncio.sleep(interval)


# ─── 生命周期 ─────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"=== {APP_TITLE} v{APP_VERSION} 启动 ===")
    await db.init_db()
    cfg = await db.get_settings()

    license_mgr = LicenseManager()
    logger.info(f"许可证等级: {license_mgr.tier}")

    mgr = DownloadManager(ws_broadcast=ws_manager.broadcast, logger=logger)
    mgr.set_db(db)
    mgr.update_settings(cfg)

    kg = KnowledgeGraphBuilder(db)
    mgr.set_kg_builder(kg)

    upd = Updater()

    # AI 网关 — 统一的 AI 调用入口
    ai_gw = AIGateway(logger=logger)
    await ai_gw.load_config()

    # EPUB 服务 — 电子书解析与管理
    epub_svc = EpubService(epub_dir=EPUB_DIR)

    # 发布服务 — 多平台发布桥接
    publish_svc = PublishService(cookies_dir=PUBLISH_COOKIES_DIR, logger=logger)

    # 共享状态挂载到 app.state，各 router 通过 request.app.state 访问
    app.state.manager = mgr
    app.state.logger = logger
    app.state.license_mgr = license_mgr
    app.state.updater = upd
    app.state.ai_gateway = ai_gw
    app.state.epub_service = epub_svc
    app.state.publish_service = publish_svc

    await mgr.start_workers()
    logger.info(f"工作协程已启动 (并发数: {mgr.max_concurrent})")
    asyncio.create_task(upd.check())
    asyncio.create_task(_scheduled_publish_worker(publish_svc))
    logger.info("定时发布 Worker 已启动 (每60秒检查)")

    yield

    await mgr.stop_workers()
    logger.info(f"=== {APP_TITLE} 停止 ===")


# ─── FastAPI 实例 ─────────────────────────────────────────

app = FastAPI(title=APP_TITLE, version=APP_VERSION, lifespan=lifespan)

# 静态资源
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", response_class=HTMLResponse)
async def index():
    return FileResponse(STATIC_DIR / "index.html")


# ── 注册路由模块 ──────────────────────────────────────────
app.include_router(download.router)
app.include_router(graph.router)
app.include_router(settings.router)
app.include_router(reader.router)
app.include_router(creation.router)
app.include_router(publish.router)
app.include_router(analytics.router)
app.include_router(souls.router)
app.include_router(radar.router)


# ─── WebSocket ────────────────────────────────────────────

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws_manager.connect(ws)
    try:
        await ws.send_text(json.dumps({
            "type": "init",
            "data": {"tasks": app.state.manager.get_tasks()},
        }, ensure_ascii=False))
        while True:
            data = await ws.receive_text()
            if data == "ping":
                await ws.send_text(json.dumps({"type": "pong"}))
    except (WebSocketDisconnect, Exception):
        pass
    finally:
        ws_manager.disconnect(ws)


# ─── 启动入口 ─────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("YTDLP_PORT", 8080))
    print(f"  {APP_TITLE} v{APP_VERSION}")
    print(f"  地址: http://localhost:{port}")
    print(f"  按 Ctrl+C 停止\n")

    async def _open_browser():
        await asyncio.sleep(1.5)
        webbrowser.open(f"http://localhost:{port}")
    asyncio.ensure_future(_open_browser())

    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")
