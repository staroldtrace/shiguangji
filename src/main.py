"""
main.py — 拾光集 (Shiguangji) 他山石下载器
FastAPI + WebSocket 实时进度推送
"""

import asyncio
import json
import logging
import logging.handlers
import os
import sys
import time
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

import database as db
from config import APP_NAME, APP_VERSION, APP_TITLE, LOG_DIR, STATIC_DIR, DOWNLOAD_DIR, CONFIG_FILE, BASE_DIR
from downloader import DownloadManager
from knowledge_graph import KnowledgeGraphBuilder
from license_manager import LicenseManager, LicenseTier
from updater import Updater

# ─── 日志配置 ─────────────────────────────────────────────

LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE = LOG_DIR / "app.log"

logger = logging.getLogger("shiguangji")
logger.setLevel(logging.DEBUG)

# 文件 handler：滚动日志，单文件最大 5MB，保留 3 个备份
fh = logging.handlers.RotatingFileHandler(
    LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
)
fh.setLevel(logging.DEBUG)
fh.setFormatter(logging.Formatter(
    "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
))
logger.addHandler(fh)

# 同时输出到控制台
ch = logging.StreamHandler()
ch.setLevel(logging.INFO)
ch.setFormatter(logging.Formatter("[%(levelname)s] %(message)s"))
logger.addHandler(ch)

# ─── 全局状态 ─────────────────────────────────────────────

ws_connections: set[WebSocket] = set()
manager: DownloadManager = None
kg_builder: KnowledgeGraphBuilder = None
license_mgr: LicenseManager = None
updater: Updater = None


async def broadcast(msg: dict):
    """向所有 WebSocket 客户端广播"""
    data = json.dumps(msg, ensure_ascii=False)
    dead = set()
    for ws in ws_connections:
        try:
            await ws.send_text(data)
        except Exception:
            dead.add(ws)
    ws_connections -= dead


# ─── 生命周期 ─────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    global manager, kg_builder, license_mgr, updater
    logger.info(f"=== {APP_TITLE} v{APP_VERSION} 启动 ===")
    await db.init_db()
    settings = await db.get_settings()

    # 初始化许可证管理器
    license_mgr = LicenseManager()
    logger.info(f"许可证等级: {license_mgr.tier}")

    # 初始化下载管理器
    manager = DownloadManager(ws_broadcast=broadcast, logger=logger)
    manager.set_db(db)
    manager.update_settings(settings)

    # 初始化知识图谱构建器
    kg_builder = KnowledgeGraphBuilder(db)
    manager.set_kg_builder(kg_builder)

    # 初始化更新检查器
    updater = Updater()

    await manager.start_workers()
    logger.info(f"工作协程已启动 (并发数: {manager.max_concurrent})")

    # 后台检查更新
    asyncio.create_task(updater.check())

    yield
    await manager.stop_workers()
    logger.info(f"=== {APP_TITLE} 停止 ===")


app = FastAPI(title=APP_TITLE, version=APP_VERSION, lifespan=lifespan)

# 静态文件
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ─── 页面 ─────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def index():
    return FileResponse(STATIC_DIR / "index.html")


# ─── API: 解析 URL ───────────────────────────────────────

@app.post("/api/parse")
async def parse_url(payload: dict):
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


# ─── API: 创建下载 ───────────────────────────────────────

@app.post("/api/download")
async def create_download(payload: dict):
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

        # 写入数据库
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


# ─── API: 批量下载 ───────────────────────────────────────

@app.post("/api/download-batch")
async def create_batch_download(payload: dict):
    """批量下载：接收多个URL，为每个创建下载任务"""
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


# ─── API: 打开任务文件夹 ──────────────────────────────────

@app.get("/api/tasks/{task_id}/folder")
async def open_task_folder(task_id: str):
    """在文件管理器中打开任务下载文件夹"""
    task = manager.get_task(task_id)
    if not task:
        return {"error": "任务不存在"}

    folder = ""
    if task.output_path and os.path.isfile(task.output_path):
        folder = os.path.dirname(task.output_path)
    else:
        # 尝试从 download_dir + task_id 构造
        settings = await db.get_settings()
        download_dir = (settings.get("download_dir") or str(DOWNLOAD_DIR))
        folder = os.path.join(download_dir, task_id)

    if folder and os.path.isdir(folder):
        os.startfile(folder)
        return {"ok": True, "path": folder}
    return {"error": "文件夹不存在", "path": folder}


# ─── API: 任务管理 ────────────────────────────────────────

@app.get("/api/tasks")
async def get_tasks():
    return manager.get_tasks()


@app.get("/api/tasks/{task_id}")
async def get_task(task_id: str):
    t = manager.get_task(task_id)
    if not t:
        return {"error": "任务不存在"}
    return t


@app.delete("/api/tasks/{task_id}")
async def cancel_task(task_id: str):
    ok = await manager.cancel_task(task_id)
    return {"ok": ok}


@app.post("/api/tasks/{task_id}/remove")
async def remove_task(task_id: str):
    ok = await manager.remove_task(task_id)
    return {"ok": ok}


# ─── API: 下载历史 ────────────────────────────────────────

@app.get("/api/history")
async def get_history(limit: int = 50, offset: int = 0, search: str = None):
    return await db.get_history(limit, offset, search)


@app.delete("/api/history/{download_id}")
async def delete_history(download_id: int):
    await db.delete_history(download_id)
    return {"ok": True}


# ─── API: 知识图谱 — 图谱管理 ─────────────────────────────

@app.get("/api/graphs")
async def list_graphs():
    """列出所有图谱"""
    return await db.get_graphs()


@app.post("/api/graphs")
async def create_graph(payload: dict):
    """创建新图谱"""
    name = payload.get("name", "").strip()
    if not name:
        return {"error": "图谱名称不能为空"}
    graph_id = await db.create_graph(name, payload.get("description", ""))
    return {"ok": True, "id": graph_id}


@app.get("/api/graphs/{graph_id}")
async def get_graph(graph_id: str):
    """获取图谱详情（含节点/边统计）"""
    g = await db.get_graph(graph_id)
    if not g:
        return {"error": "图谱不存在"}
    return g


@app.put("/api/graphs/{graph_id}")
async def update_graph(graph_id: str, payload: dict):
    """更新图谱名称/描述"""
    await db.update_graph(graph_id, name=payload.get("name"), description=payload.get("description"))
    return {"ok": True}


@app.delete("/api/graphs/{graph_id}")
async def delete_graph(graph_id: str):
    """删除图谱及其所有节点和边"""
    if graph_id == "default":
        return {"error": "默认图谱不能删除"}
    await db.delete_graph(graph_id)
    return {"ok": True}


# ─── API: 知识图谱 — 图谱关系 ─────────────────────────────

@app.get("/api/graphs/{graph_id}/relations")
async def get_graph_relations(graph_id: str):
    """获取图谱的关联关系"""
    return await db.get_graph_relations(graph_id)


@app.post("/api/graphs/{graph_id}/relations")
async def add_graph_relation(graph_id: str, payload: dict):
    """添加图谱间关系"""
    target_id = payload.get("target_graph_id", "").strip()
    relationship = payload.get("relationship", "").strip()
    if not target_id or not relationship:
        return {"error": "目标图谱和关系类型不能为空"}
    await db.add_graph_relation(graph_id, target_id, relationship, payload.get("properties"))
    return {"ok": True}


@app.delete("/api/graphs/{graph_id}/relations/{target_id}/{relationship}")
async def delete_graph_relation(graph_id: str, target_id: str, relationship: str):
    """删除图谱关系"""
    await db.delete_graph_relation(graph_id, target_id, relationship)
    return {"ok": True}


# ─── API: 知识图谱 — 可视化数据 ───────────────────────────

@app.get("/api/graph/data")
async def get_graph_data(center: str = None, depth: int = 2, node_type: str = None, search: str = None, graph_id: str = None):
    """获取图谱可视化数据（支持 graph_id 过滤）"""
    if center:
        return await db.kg_get_subgraph(center, depth, graph_id=graph_id)
    nodes = await db.kg_get_nodes(node_type=node_type, search=search, graph_id=graph_id)
    node_ids = {n["id"] for n in nodes}
    edges = []
    for n in nodes:
        edges.extend(await db.kg_get_edges(source=n["id"], graph_id=graph_id))
    # 去重边
    seen = set()
    unique_edges = []
    for e in edges:
        key = (e["source"], e["target"], e["relationship"])
        if key not in seen:
            seen.add(key)
            unique_edges.append(e)
    return {"nodes": nodes, "edges": unique_edges}


# ─── API: 知识图谱 — 节点 CRUD ────────────────────────────

@app.get("/api/graph/nodes")
async def get_graph_nodes(node_type: str = None, search: str = None, limit: int = 200, graph_id: str = None):
    return await db.kg_get_nodes(node_type=node_type, search=search, limit=limit, graph_id=graph_id)


@app.get("/api/graph/nodes/{node_id}")
async def get_graph_node(node_id: str):
    """获取单个节点详情"""
    node = await db.kg_get_node(node_id)
    if not node:
        return {"error": "节点不存在"}
    # 附带关联的边
    edges = await db.kg_get_edges(source=node_id) + await db.kg_get_edges(target=node_id)
    return {"node": node, "edges": edges}


@app.post("/api/graph/nodes")
async def add_graph_node(payload: dict):
    # 许可检查：免费版限制节点数
    graph_id = payload.get("graph_id", "default")
    if license_mgr and license_mgr.tier == LicenseTier.FREE:
        current_nodes = await db.kg_get_nodes(graph_id=graph_id)
        if len(current_nodes) >= license_mgr.node_limit:
            return {
                "error": f"免费版知识图谱最多 {license_mgr.node_limit} 个节点。"
                          f"升级至 Pro 版以解除限制。",
                "node_limit": license_mgr.node_limit,
                "current": len(current_nodes),
            }
    node_id = payload.get("id", "")
    if not node_id:
        import uuid
        node_id = str(uuid.uuid4())[:12]
    await db.kg_add_node(
        node_id=node_id,
        node_type=payload.get("type", "topic"),
        label=payload.get("label", ""),
        properties=payload.get("properties", {}),
        graph_id=graph_id,
    )
    return {"ok": True, "id": node_id}


@app.put("/api/graph/nodes/{node_id}")
async def update_graph_node(node_id: str, payload: dict):
    """更新节点"""
    await db.kg_update_node(
        node_id=node_id,
        label=payload.get("label"),
        node_type=payload.get("type"),
        properties=payload.get("properties"),
    )
    return {"ok": True}


@app.delete("/api/graph/nodes/{node_id}")
async def delete_graph_node(node_id: str):
    await db.kg_delete_node(node_id)
    return {"ok": True}


# ─── API: 知识图谱 — 边 CRUD ──────────────────────────────

@app.post("/api/graph/edges")
async def add_graph_edge(payload: dict):
    await db.kg_add_edge(
        source=payload.get("source", ""),
        target=payload.get("target", ""),
        relationship=payload.get("relationship", "related_to"),
        weight=payload.get("weight", 1.0),
        properties=payload.get("properties"),
        graph_id=payload.get("graph_id", "default"),
    )
    return {"ok": True}


@app.put("/api/graph/edges")
async def update_graph_edge(payload: dict):
    """更新边（通过 source+target+relationship 定位）"""
    source = payload.get("source", "")
    target = payload.get("target", "")
    relationship = payload.get("relationship", "")
    if not source or not target or not relationship:
        return {"error": "source, target, relationship 不能为空"}
    await db.kg_update_edge(
        source=source, target=target, relationship=relationship,
        weight=payload.get("weight"),
        properties=payload.get("properties"),
    )
    return {"ok": True}


@app.delete("/api/graph/edges/{source}/{target}/{relationship}")
async def delete_graph_edge(source: str, target: str, relationship: str):
    """删除边"""
    await db.kg_delete_edge(source, target, relationship)
    return {"ok": True}


# ─── API: 设置 ────────────────────────────────────────────

@app.get("/api/settings")
async def get_settings():
    return await db.get_settings()


@app.post("/api/settings")
async def update_settings(payload: dict):
    await db.set_settings(payload)
    settings = await db.get_settings()
    manager.update_settings(settings)
    return {"ok": True, "settings": settings}


# ─── API: 调试日志 ────────────────────────────────────────

@app.post("/api/test-cookie")
async def test_cookie(payload: dict):
    """测试 Cookie 是否生效：直接运行 yt-dlp 并捕获完整输出用于诊断"""
    settings = await db.get_settings()
    cookie_browser = settings.get("cookie_browser", "")
    cookie_file = settings.get("cookie_file", "")

    if not cookie_browser and not cookie_file:
        return {"ok": False, "error": "未配置任何 Cookie 来源。请先选择浏览器或填写 Cookie 文件路径。"}

    test_url = "https://www.bilibili.com/video/BV1GJ411x7h7"
    logger.info(f"[Cookie测试] browser={cookie_browser}, file={cookie_file}")

    # 直接构建命令，分别捕获 stdout 和 stderr
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--dump-json", "--no-download",
        "--no-warnings",
        "--no-check-certificates",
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
        if stdout_text:
            logger.debug(f"[Cookie测试] stdout (前500): {stdout_text[:500]}")
        if stderr_text:
            logger.debug(f"[Cookie测试] stderr:\n{stderr_text}")

        if proc.returncode == 0 and stdout_text:
            try:
                info = json.loads(stdout_text.split("\n")[0])
                title = info.get("title", "未知标题")
                return {"ok": True, "title": title,
                        "message": f"Cookie 生效！成功解析：{title}"}
            except json.JSONDecodeError:
                return {"ok": True, "message": "Cookie 有效（yt-dlp 返回成功，但输出非 JSON）"}

        # 失败 — 分析 stderr 给出具体原因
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
        return {
            "ok": False,
            "error": "\n".join(hints),
            "debug": full_error,
        }

    except asyncio.TimeoutError:
        logger.error("[Cookie测试] 超时")
        return {"ok": False, "error": "测试超时（60秒），请检查网络连接"}
    except Exception as e:
        logger.error(f"[Cookie测试] 异常: {e}", exc_info=True)
        return {"ok": False, "error": f"测试异常: {e}"}


@app.get("/api/logs")
async def get_logs(lines: int = 200):
    """获取最近 N 行日志"""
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


@app.get("/api/logs/file")
async def download_log_file():
    """下载完整日志文件"""
    if LOG_FILE.exists():
        return FileResponse(LOG_FILE, filename="yt-dlp-gui.log",
                            media_type="text/plain")
    return PlainTextResponse("日志文件不存在")


# ─── API: 系统信息 ────────────────────────────────────────

@app.get("/api/system")
async def system_info():
    """检查 ffmpeg、yt-dlp 等依赖状态"""
    info = {
        "python": sys.executable,
        "yt_dlp_dir": "pip-installed",
        "ffmpeg": "未找到",
        "platform": sys.platform,
        "app_version": APP_VERSION,
    }
    # 检测 ffmpeg
    from downloader import FFMPEG_PATH
    if FFMPEG_PATH:
        info["ffmpeg"] = FFMPEG_PATH
    # 检测 downloads 目录大小
    dl_dir = DOWNLOAD_DIR
    if dl_dir.exists():
        total = sum(f.stat().st_size for f in dl_dir.rglob("*") if f.is_file())
        info["downloads_size"] = total
        info["downloads_size_human"] = _human_size(total)
    return info


# ─── API: 许可证管理 ───────────────────────────────────────

@app.get("/api/license/status")
async def license_status():
    """获取许可证状态"""
    return {
        "tier": license_mgr.tier,
        "machine_id": license_mgr.machine_id,
        "node_limit": license_mgr.node_limit,
    }


@app.post("/api/license/activate")
async def activate_license(payload: dict):
    """激活 Pro 许可证"""
    key = payload.get("key", "").strip()
    if not key:
        return {"error": "请输入许可证密钥"}
    ok = license_mgr.activate(key)
    return {"ok": ok, "tier": license_mgr.tier}


# ─── API: 用户协议 ────────────────────────────────────────

@app.get("/api/agreement/status")
async def agreement_status():
    """检查用户是否已同意协议"""
    config = {}
    if CONFIG_FILE.exists():
        try:
            config = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"agreed": config.get("user_agreed", False)}


@app.post("/api/agreement/accept")
async def accept_agreement():
    """接受用户协议"""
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


# ─── API: 更新检查 ────────────────────────────────────────

@app.get("/api/update/check")
async def check_update():
    """检查应用更新"""
    return await updater.check()


# ─── WebSocket ────────────────────────────────────────────

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    ws_connections.add(ws)
    try:
        # 连接时推送当前任务列表
        await ws.send_text(json.dumps({
            "type": "init",
            "data": {"tasks": manager.get_tasks()},
        }, ensure_ascii=False))

        while True:
            # 保持连接，接收客户端心跳
            data = await ws.receive_text()
            if data == "ping":
                await ws.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        ws_connections.discard(ws)


# ─── 工具函数 ─────────────────────────────────────────────

def _human_size(size: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024:
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} PB"


# ─── 启动入口 ─────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("YTDLP_PORT", 8080))
    print(f"  yt-dlp Web GUI 启动中...")
    print(f"  地址: http://localhost:{port}")
    print(f"  按 Ctrl+C 停止\n")

    # 延迟打开浏览器
    async def _open_browser():
        await asyncio.sleep(1.5)
        webbrowser.open(f"http://localhost:{port}")
    asyncio.ensure_future(_open_browser())

    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")
