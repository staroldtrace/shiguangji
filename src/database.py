"""
database.py — SQLite 异步操作层
管理下载历史记录和应用配置
"""

import aiosqlite
import json
import os
import time
from pathlib import Path

from config import DB_PATH, DOWNLOAD_DIR


async def init_db():
    """初始化数据库，建表"""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS downloads (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                url         TEXT NOT NULL,
                title       TEXT,
                thumbnail   TEXT,
                duration    INTEGER,
                format_note TEXT,
                ext         TEXT,
                output_path TEXT,
                file_size   INTEGER,
                progress    REAL DEFAULT 0,
                status      TEXT DEFAULT 'pending',
                error_msg   TEXT,
                created_at  REAL,
                finished_at REAL
            )
        """)
        # 新增下载记录字段（兼容已有数据库）
        for col_sql in [
            "ALTER TABLE downloads ADD COLUMN progress REAL DEFAULT 0",
        ]:
            try:
                await db.execute(col_sql)
            except Exception:
                pass
        # 知识图谱表
        await db.execute("""
            CREATE TABLE IF NOT EXISTS kg_nodes (
                id TEXT PRIMARY KEY,
                type TEXT NOT NULL,
                label TEXT NOT NULL,
                properties TEXT DEFAULT '{}',
                created_at REAL,
                updated_at REAL
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS kg_edges (
                source TEXT NOT NULL REFERENCES kg_nodes(id),
                target TEXT NOT NULL REFERENCES kg_nodes(id),
                relationship TEXT NOT NULL,
                weight REAL DEFAULT 1.0,
                properties TEXT DEFAULT '{}',
                created_at REAL,
                PRIMARY KEY (source, target, relationship)
            )
        """)
        await db.execute("CREATE INDEX IF NOT EXISTS idx_kg_edges_source ON kg_edges(source)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_kg_edges_target ON kg_edges(target)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_kg_nodes_type ON kg_nodes(type)")
        # 多图谱支持：graphs 表和 graph_id 列迁移
        await db.execute("""
            CREATE TABLE IF NOT EXISTS graphs (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                description TEXT DEFAULT '',
                created_at REAL,
                updated_at REAL
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS graph_relations (
                source_graph_id TEXT NOT NULL REFERENCES graphs(id),
                target_graph_id TEXT NOT NULL REFERENCES graphs(id),
                relationship TEXT NOT NULL,
                properties TEXT DEFAULT '{}',
                created_at REAL,
                PRIMARY KEY (source_graph_id, target_graph_id, relationship)
            )
        """)
        # 兼容迁移：给已有节点和边加 graph_id 列
        for col_sql in [
            "ALTER TABLE kg_nodes ADD COLUMN graph_id TEXT DEFAULT 'default'",
            "ALTER TABLE kg_edges ADD COLUMN graph_id TEXT DEFAULT 'default'",
        ]:
            try:
                await db.execute(col_sql)
            except Exception:
                pass
        await db.execute("CREATE INDEX IF NOT EXISTS idx_kg_nodes_graph ON kg_nodes(graph_id)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_kg_edges_graph ON kg_edges(graph_id)")
        # 确保默认图谱存在
        await db.execute(
            "INSERT OR IGNORE INTO graphs (id, name, description, created_at, updated_at) VALUES (?,?,?,?,?)",
            ("default", "默认图谱", "系统默认知识图谱", time.time(), time.time()),
        )
        await db.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT
            )
        """)
        # 插入默认配置（如果不存在）
        defaults = {
            "download_dir": str(DOWNLOAD_DIR),
            "default_format": "m4a",
            "max_concurrent": "2",
            "speed_limit": "",
            "proxy": "",
            "ffmpeg_path": "",
            "output_template": "${日期}-${视频标题}",
            "embed_subtitles": "false",
            "embed_thumbnail": "true",
            "cookie_file": "",
            "cookie_browser": "",
            "ai_provider": "deepseek",
            "deepseek_api_key": "",
            "minimax_api_key": "",
            "openrouter_api_key": "",
            "ai_base_url": "",
            "ai_model": "",
            "ai_use_developer_key": "false",
        }
        for k, v in defaults.items():
            await db.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (k, v),
            )

        # 迁移：旧版 yt-dlp 模板 → 新版用户友好模板
        cursor = await db.execute(
            "SELECT value FROM settings WHERE key = 'output_template'"
        )
        row = await cursor.fetchone()
        if row and row[0] == "%(title)s.%(ext)s":
            await db.execute(
                "UPDATE settings SET value = ? WHERE key = 'output_template'",
                ("${日期}-${视频标题}",)
            )

        # ── Reader 表 ──
        await db.execute("""
            CREATE TABLE IF NOT EXISTS books (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                author TEXT DEFAULT '',
                file_path TEXT NOT NULL,
                cover_path TEXT DEFAULT '',
                format TEXT DEFAULT 'epub',
                metadata TEXT DEFAULT '{}',
                progress REAL DEFAULT 0,
                current_cfi TEXT DEFAULT '',
                total_chars INTEGER DEFAULT 0,
                status TEXT DEFAULT 'importing',
                created_at REAL,
                updated_at REAL
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS annotations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
                chapter TEXT DEFAULT '',
                cfi_range TEXT DEFAULT '',
                type TEXT NOT NULL,
                content TEXT DEFAULT '',
                color TEXT DEFAULT '#fdcb6e',
                created_at REAL
            )
        """)
        await db.execute("CREATE INDEX IF NOT EXISTS idx_annotations_book ON annotations(book_id)")
        await db.execute("""
            CREATE TABLE IF NOT EXISTS reading_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
                started_at REAL,
                ended_at REAL,
                duration_seconds INTEGER DEFAULT 0,
                pages_read INTEGER DEFAULT 0,
                chars_read INTEGER DEFAULT 0
            )
        """)
        await db.execute("CREATE INDEX IF NOT EXISTS idx_reading_sessions_book ON reading_sessions(book_id)")

        # ── Creation 表 ──
        await db.execute("""
            CREATE TABLE IF NOT EXISTS whispers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                content TEXT NOT NULL,
                category TEXT DEFAULT '',
                tags TEXT DEFAULT '[]',
                mood TEXT DEFAULT '',
                scene TEXT DEFAULT '',
                source TEXT DEFAULT 'manual',
                source_url TEXT DEFAULT '',
                status TEXT DEFAULT 'draft',
                created_at REAL,
                updated_at REAL
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS drafts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                whisper_ids TEXT DEFAULT '[]',
                title TEXT DEFAULT '',
                style TEXT DEFAULT '',
                prompt TEXT DEFAULT '',
                copy TEXT DEFAULT '',
                image_urls TEXT DEFAULT '[]',
                tags TEXT DEFAULT '[]',
                platform TEXT DEFAULT '',
                status TEXT DEFAULT 'pending',
                created_at REAL,
                updated_at REAL
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                description TEXT DEFAULT '',
                copy_prompt TEXT DEFAULT '',
                image_prompt TEXT DEFAULT '',
                tags TEXT DEFAULT '[]',
                platform_adaptation TEXT DEFAULT '{}',
                is_builtin INTEGER DEFAULT 0,
                created_at REAL
            )
        """)
        # 预置 5 种风格模板
        _seed_templates = [
            ("读书笔记", "从阅读中提炼感悟与思考", "你是一位文笔优美的书评人。请根据以下灵感，以「{mood}」的情绪基调，围绕「{themes}」主题，写一篇{aesthetic}风格的读书笔记。要求：有书名引入、核心观点提炼、个人感悟、金句摘录。800-1200字。", "书籍封面或阅读场景的文艺插画，暖色调，{aesthetic}风格", '["读书","书评","阅读笔记"]', 1),
            ("旅行游记", "用文字记录旅途见闻", "你是一位旅行作家。请根据以下灵感，以「{mood}」的情绪，围绕「{themes}」写一篇{aesthetic}风格的旅行游记。要求：有场景描写、感官细节、人文思考、实用tips。800-1200字。", "旅行目的地风景照片风格，{aesthetic}风格，自然光线", '["旅行","游记","探店"]', 1),
            ("社会评论", "对热点事件的深度思考", "你是一位理性客观的社会评论员。请根据以下灵感，围绕「{themes}」写一篇{aesthetic}风格的社会评论。要求：事件梳理、多角度分析、深层原因探讨、建设性建议。800-1200字。", "新闻纪实风格的场景插画，{aesthetic}风格", '["社会","评论","深度"]', 1),
            ("思辨随笔", "哲学与生活的碰撞", "你是一位善于思辨的散文家。请根据以下灵感，以「{mood}」的情绪，围绕「{themes}」写一篇{aesthetic}风格的思辨随笔。要求：从生活小事引入、哲学思辨、层层递进、开放性结尾。800-1200字。", "抽象艺术风格插画，{aesthetic}风格，留白较多", '["思考","哲学","随笔"]', 1),
            ("知识分享", "让复杂知识变得易懂", "你是一位知识博主。请根据以下灵感，围绕「{themes}」写一篇{aesthetic}风格的知识分享文。要求：痛点引入、核心知识点、实操步骤、总结回顾。800-1200字。语言亲切易懂。", "信息图表风格的知识卡片，{aesthetic}风格，清晰排版", '["知识","干货","教程"]', 1),
        ]
        for name, desc, cp, ip, tags, builtin in _seed_templates:
            await db.execute(
                "INSERT OR IGNORE INTO templates (name, description, copy_prompt, image_prompt, tags, is_builtin, created_at) VALUES (?,?,?,?,?,?,?)",
                (name, desc, cp, ip, tags, builtin, time.time()),
            )

        # ── Publish 表 ──
        await db.execute("""
            CREATE TABLE IF NOT EXISTS publish_accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                platform TEXT NOT NULL,
                account_name TEXT DEFAULT '',
                cookie_file TEXT DEFAULT '',
                status TEXT DEFAULT 'disconnected',
                last_checked REAL,
                extra_data TEXT DEFAULT '{}',
                created_at REAL
            )
        """)
        await db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_accounts_platform_name ON publish_accounts(platform, account_name)")
        await db.execute("""
            CREATE TABLE IF NOT EXISTS publish_posts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                draft_id INTEGER REFERENCES drafts(id),
                title TEXT DEFAULT '',
                content TEXT DEFAULT '',
                media_paths TEXT DEFAULT '[]',
                tags TEXT DEFAULT '[]',
                created_at REAL
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS publish_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                post_id INTEGER REFERENCES publish_posts(id),
                account_id INTEGER REFERENCES publish_accounts(id),
                platform TEXT NOT NULL,
                status TEXT DEFAULT 'pending',
                scheduled_at REAL,
                started_at REAL,
                finished_at REAL,
                error_msg TEXT DEFAULT '',
                publish_url TEXT DEFAULT '',
                created_at REAL
            )
        """)
        await db.execute("CREATE INDEX IF NOT EXISTS idx_publish_tasks_status ON publish_tasks(status)")

        # ── AI 用量 ──
        await db.execute("""
            CREATE TABLE IF NOT EXISTS ai_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                module TEXT NOT NULL,
                action TEXT NOT NULL,
                provider TEXT NOT NULL,
                model TEXT DEFAULT '',
                prompt_tokens INTEGER DEFAULT 0,
                completion_tokens INTEGER DEFAULT 0,
                cost_usd REAL DEFAULT 0,
                key_source TEXT DEFAULT 'user',
                created_at REAL
            )
        """)
        await db.execute("CREATE INDEX IF NOT EXISTS idx_ai_usage_created ON ai_usage(created_at)")

        await db.commit()


# ─── 下载历史 ─────────────────────────────────────────────

async def add_download(url: str, title: str = None, thumbnail: str = None,
                       duration: int = None, format_note: str = None,
                       ext: str = None) -> int:
    """新增下载记录，返回 id"""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """INSERT INTO downloads
               (url, title, thumbnail, duration, format_note, ext, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, 'downloading', ?)""",
            (url, title, thumbnail, duration, format_note, ext, time.time()),
        )
        await db.commit()
        return cursor.lastrowid


async def update_download(download_id: int, **kwargs):
    """更新下载记录字段"""
    sets = ", ".join(f"{k} = ?" for k in kwargs)
    vals = list(kwargs.values()) + [download_id]
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            f"UPDATE downloads SET {sets} WHERE id = ?", vals
        )
        await db.commit()


async def get_history(limit: int = 50, offset: int = 0, search: str = None):
    """获取下载历史"""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        if search:
            rows = await db.execute(
                """SELECT * FROM downloads
                   WHERE title LIKE ? OR url LIKE ?
                   ORDER BY created_at DESC LIMIT ? OFFSET ?""",
                (f"%{search}%", f"%{search}%", limit, offset),
            )
        else:
            rows = await db.execute(
                "SELECT * FROM downloads ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (limit, offset),
            )
        return [dict(r) for r in await rows.fetchall()]


async def delete_history(download_id: int):
    """删除单条历史"""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM downloads WHERE id = ?", (download_id,))
        await db.commit()


# ─── 配置 ─────────────────────────────────────────────────

async def get_settings() -> dict:
    """获取所有配置"""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute("SELECT key, value FROM settings")
        return {r["key"]: r["value"] for r in await rows.fetchall()}


async def set_setting(key: str, value: str):
    """设置单个配置项"""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            (key, value),
        )
        await db.commit()


async def set_settings(data: dict):
    """批量设置配置"""
    async with aiosqlite.connect(DB_PATH) as db:
        for k, v in data.items():
            await db.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
                (k, str(v)),
            )
        await db.commit()


# ─── 知识图谱 ─────────────────────────────────────────────

# ── 图谱管理 ──

async def create_graph(name: str, description: str = "") -> str:
    import uuid
    graph_id = str(uuid.uuid4())[:8]
    now = time.time()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO graphs (id, name, description, created_at, updated_at) VALUES (?,?,?,?,?)",
            (graph_id, name, description, now, now),
        )
        await db.commit()
    return graph_id


async def get_graphs():
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM graphs ORDER BY created_at") as cursor:
            rows = await cursor.fetchall()
            return [{"id": r[0], "name": r[1], "description": r[2], "created_at": r[3], "updated_at": r[4]} for r in rows]


async def get_graph(graph_id: str):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM graphs WHERE id = ?", (graph_id,)) as cursor:
            r = await cursor.fetchone()
            if not r:
                return None
            # 统计节点和边数量
            async with db.execute("SELECT COUNT(*) FROM kg_nodes WHERE graph_id = ?", (graph_id,)) as c1:
                node_count = (await c1.fetchone())[0]
            async with db.execute("SELECT COUNT(*) FROM kg_edges WHERE graph_id = ?", (graph_id,)) as c2:
                edge_count = (await c2.fetchone())[0]
            return {"id": r[0], "name": r[1], "description": r[2], "created_at": r[3], "updated_at": r[4],
                    "node_count": node_count, "edge_count": edge_count}


async def update_graph(graph_id: str, name: str = None, description: str = None):
    sets = []
    params = []
    if name is not None:
        sets.append("name = ?")
        params.append(name)
    if description is not None:
        sets.append("description = ?")
        params.append(description)
    sets.append("updated_at = ?")
    params.append(time.time())
    params.append(graph_id)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(f"UPDATE graphs SET {', '.join(sets)} WHERE id = ?", params)
        await db.commit()


async def delete_graph(graph_id: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM kg_edges WHERE graph_id = ?", (graph_id,))
        await db.execute("DELETE FROM kg_nodes WHERE graph_id = ?", (graph_id,))
        await db.execute("DELETE FROM graph_relations WHERE source_graph_id = ? OR target_graph_id = ?", (graph_id, graph_id))
        await db.execute("DELETE FROM graphs WHERE id = ?", (graph_id,))
        await db.commit()


# ── 图谱关系 ──

async def add_graph_relation(source_graph_id: str, target_graph_id: str, relationship: str, properties: dict = None):
    props = json.dumps(properties or {}, ensure_ascii=False)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO graph_relations (source_graph_id, target_graph_id, relationship, properties, created_at) VALUES (?,?,?,?,?)",
            (source_graph_id, target_graph_id, relationship, props, time.time()),
        )
        await db.commit()


async def get_graph_relations(graph_id: str = None):
    if graph_id:
        query = "SELECT * FROM graph_relations WHERE source_graph_id = ? OR target_graph_id = ?"
        params = [graph_id, graph_id]
    else:
        query = "SELECT * FROM graph_relations"
        params = []
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(query, params) as cursor:
            rows = await cursor.fetchall()
            return [{"source_graph_id": r[0], "target_graph_id": r[1], "relationship": r[2],
                     "properties": json.loads(r[3]) if r[3] else {}, "created_at": r[4]} for r in rows]


async def delete_graph_relation(source_graph_id: str, target_graph_id: str, relationship: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "DELETE FROM graph_relations WHERE source_graph_id = ? AND target_graph_id = ? AND relationship = ?",
            (source_graph_id, target_graph_id, relationship),
        )
        await db.commit()


# ── 节点 CRUD ──

async def kg_add_node(node_id: str, node_type: str, label: str, properties: dict = None, graph_id: str = "default"):
    props = json.dumps(properties or {}, ensure_ascii=False)
    now = time.time()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO kg_nodes (id, type, label, properties, graph_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
            (node_id, node_type, label, props, graph_id, now, now),
        )
        await db.commit()


async def kg_update_node(node_id: str, label: str = None, node_type: str = None, properties: dict = None):
    sets = []
    params = []
    if label is not None:
        sets.append("label = ?")
        params.append(label)
    if node_type is not None:
        sets.append("type = ?")
        params.append(node_type)
    if properties is not None:
        sets.append("properties = ?")
        params.append(json.dumps(properties, ensure_ascii=False))
    sets.append("updated_at = ?")
    params.append(time.time())
    params.append(node_id)
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(f"UPDATE kg_nodes SET {', '.join(sets)} WHERE id = ?", params)
        await db.commit()


async def kg_get_nodes(node_type: str = None, search: str = None, limit: int = 200, graph_id: str = None):
    query = "SELECT * FROM kg_nodes WHERE 1=1"
    params = []
    if graph_id:
        query += " AND graph_id = ?"
        params.append(graph_id)
    if node_type:
        query += " AND type = ?"
        params.append(node_type)
    if search:
        query += " AND label LIKE ?"
        params.append(f"%{search}%")
    query += f" LIMIT {limit}"
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(query, params) as cursor:
            rows = await cursor.fetchall()
            cols = [d[0] for d in cursor.description]
            results = []
            for r in rows:
                node = dict(zip(cols, r))
                node["properties"] = json.loads(node.get("properties", "{}") or "{}")
                results.append(node)
            return results


async def kg_get_node(node_id: str):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT * FROM kg_nodes WHERE id = ?", (node_id,)) as cursor:
            r = await cursor.fetchone()
            if not r:
                return None
            cols = [d[0] for d in cursor.description]
            node = dict(zip(cols, r))
            node["properties"] = json.loads(node.get("properties", "{}") or "{}")
            return node


async def kg_delete_node(node_id: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM kg_edges WHERE source = ? OR target = ?", (node_id, node_id))
        await db.execute("DELETE FROM kg_nodes WHERE id = ?", (node_id,))
        await db.commit()


async def kg_get_node_by_label(label: str, node_type: str = None, graph_id: str = None):
    query = "SELECT * FROM kg_nodes WHERE label = ?"
    params = [label]
    if node_type:
        query += " AND type = ?"
        params.append(node_type)
    if graph_id:
        query += " AND graph_id = ?"
        params.append(graph_id)
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(query, params) as cursor:
            row = await cursor.fetchone()
            if row:
                cols = [d[0] for d in cursor.description]
                node = dict(zip(cols, row))
                node["properties"] = json.loads(node.get("properties", "{}") or "{}")
                return node
            return None


# ── 边 CRUD ──

async def kg_add_edge(source: str, target: str, relationship: str, weight: float = 1.0, properties: dict = None, graph_id: str = "default"):
    props = json.dumps(properties or {}, ensure_ascii=False)
    now = time.time()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR REPLACE INTO kg_edges (source, target, relationship, weight, properties, graph_id, created_at) VALUES (?,?,?,?,?,?,?)",
            (source, target, relationship, weight, props, graph_id, now),
        )
        await db.commit()


async def kg_update_edge(source: str, target: str, relationship: str, weight: float = None, properties: dict = None):
    sets = []
    params = []
    if weight is not None:
        sets.append("weight = ?")
        params.append(weight)
    if properties is not None:
        sets.append("properties = ?")
        params.append(json.dumps(properties, ensure_ascii=False))
    if not sets:
        return
    params.extend([source, target, relationship])
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            f"UPDATE kg_edges SET {', '.join(sets)} WHERE source = ? AND target = ? AND relationship = ?",
            params,
        )
        await db.commit()


async def kg_get_edges(source: str = None, target: str = None, graph_id: str = None):
    query = "SELECT * FROM kg_edges WHERE 1=1"
    params = []
    if graph_id:
        query += " AND graph_id = ?"
        params.append(graph_id)
    if source:
        query += " AND source = ?"
        params.append(source)
    if target:
        query += " AND target = ?"
        params.append(target)
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(query, params) as cursor:
            rows = await cursor.fetchall()
            cols = [d[0] for d in cursor.description]
            results = []
            for r in rows:
                edge = dict(zip(cols, r))
                edge["properties"] = json.loads(edge.get("properties", "{}") or "{}")
                results.append(edge)
            return results


async def kg_delete_edge(source: str, target: str, relationship: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "DELETE FROM kg_edges WHERE source = ? AND target = ? AND relationship = ?",
            (source, target, relationship),
        )
        await db.commit()


async def kg_get_subgraph(center_id: str = None, depth: int = 2, graph_id: str = None):
    """Get subgraph around a center node, or all nodes if no center"""
    async with aiosqlite.connect(DB_PATH) as db:
        gid_filter = ""
        gid_params = []
        if graph_id:
            gid_filter = " AND graph_id = ?"
            gid_params = [graph_id]

        if center_id:
            # BFS from center node up to depth
            node_ids = {center_id}
            edges = []
            frontier = {center_id}
            for _ in range(depth):
                if not frontier:
                    break
                placeholders = ','.join('?' * len(frontier))
                q = f"SELECT * FROM kg_edges WHERE (source IN ({placeholders}) OR target IN ({placeholders})){gid_filter.replace(' AND', ' AND', 1) if gid_filter else ''}"
                p = list(frontier) + list(frontier) + gid_params
                async with db.execute(q, p) as cursor:
                    rows = await cursor.fetchall()
                    cols = [d[0] for d in cursor.description]
                next_frontier = set()
                for row in rows:
                    r = dict(zip(cols, row))
                    r["properties"] = json.loads(r.get("properties", "{}") or "{}")
                    edges.append(r)
                    for nid_key in ("source", "target"):
                        nid = r[nid_key]
                        if nid not in node_ids:
                            next_frontier.add(nid)
                            node_ids.add(nid)
                frontier = next_frontier
            # Get node details
            placeholders = ','.join('?' * len(node_ids))
            q = f"SELECT * FROM kg_nodes WHERE id IN ({placeholders}){gid_filter}"
            p = list(node_ids) + gid_params
            async with db.execute(q, p) as cursor:
                rows = await cursor.fetchall()
                cols = [d[0] for d in cursor.description]
            nodes = []
            for row in rows:
                node = dict(zip(cols, row))
                node["properties"] = json.loads(node.get("properties", "{}") or "{}")
                nodes.append(node)
            return {"nodes": nodes, "edges": edges}
        else:
            # All nodes and edges (with limit)
            q = f"SELECT * FROM kg_nodes WHERE 1=1{gid_filter} LIMIT 500"
            async with db.execute(q, gid_params) as cursor:
                rows = await cursor.fetchall()
                cols = [d[0] for d in cursor.description]
            nodes = []
            for row in rows:
                node = dict(zip(cols, row))
                node["properties"] = json.loads(node.get("properties", "{}") or "{}")
                nodes.append(node)
            q = f"SELECT * FROM kg_edges WHERE 1=1{gid_filter} LIMIT 2000"
            async with db.execute(q, gid_params) as cursor:
                rows = await cursor.fetchall()
                cols = [d[0] for d in cursor.description]
            edges = []
            for row in rows:
                edge = dict(zip(cols, row))
                edge["properties"] = json.loads(edge.get("properties", "{}") or "{}")
                edges.append(edge)
            return {"nodes": nodes, "edges": edges}


# ─── Reader ───────────────────────────────────────────────

async def add_book(title, author, file_path, cover_path="", metadata=None, total_chars=0):
    now = time.time()
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "INSERT INTO books (title, author, file_path, cover_path, metadata, total_chars, status, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (title, author, file_path, cover_path, json.dumps(metadata or {}, ensure_ascii=False), total_chars, "ready", now, now),
        )
        await db.commit()
        return cur.lastrowid


async def get_books(search=None, status=None, limit=50, offset=0):
    q = "SELECT * FROM books WHERE 1=1"
    p = []
    if search:
        q += " AND (title LIKE ? OR author LIKE ?)"
        p += [f"%{search}%", f"%{search}%"]
    if status:
        q += " AND status = ?"
        p.append(status)
    q += " ORDER BY updated_at DESC LIMIT ? OFFSET ?"
    p += [limit, offset]
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute(q, p)
        return [dict(r) for r in await rows.fetchall()]


async def get_book(book_id):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM books WHERE id = ?", (book_id,)) as cur:
            r = await cur.fetchone()
            if not r:
                return None
            book = dict(r)
            book["metadata"] = json.loads(book.get("metadata", "{}") or "{}")
            async with db.execute("SELECT COUNT(*) FROM annotations WHERE book_id = ?", (book_id,)) as c:
                book["annotation_count"] = (await c.fetchone())[0]
            async with db.execute("SELECT COALESCE(SUM(duration_seconds),0) FROM reading_sessions WHERE book_id = ?", (book_id,)) as c:
                book["reading_time"] = (await c.fetchone())[0]
            return book


async def update_book(book_id, **kwargs):
    if "metadata" in kwargs and isinstance(kwargs["metadata"], dict):
        kwargs["metadata"] = json.dumps(kwargs["metadata"], ensure_ascii=False)
    kwargs["updated_at"] = time.time()
    sets = ", ".join(f"{k} = ?" for k in kwargs)
    vals = list(kwargs.values()) + [book_id]
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(f"UPDATE books SET {sets} WHERE id = ?", vals)
        await db.commit()


async def delete_book(book_id):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM annotations WHERE book_id = ?", (book_id,))
        await db.execute("DELETE FROM reading_sessions WHERE book_id = ?", (book_id,))
        await db.execute("DELETE FROM books WHERE id = ?", (book_id,))
        await db.commit()


async def add_annotation(book_id, ann_type, chapter="", cfi_range="", content="", color="#fdcb6e"):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "INSERT INTO annotations (book_id, chapter, cfi_range, type, content, color, created_at) VALUES (?,?,?,?,?,?,?)",
            (book_id, chapter, cfi_range, ann_type, content, color, time.time()),
        )
        await db.commit()
        return cur.lastrowid


async def get_annotations(book_id, ann_type=None):
    q = "SELECT * FROM annotations WHERE book_id = ?"
    p = [book_id]
    if ann_type:
        q += " AND type = ?"
        p.append(ann_type)
    q += " ORDER BY created_at DESC"
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute(q, p)
        return [dict(r) for r in await rows.fetchall()]


async def update_annotation(ann_id, **kwargs):
    if not kwargs:
        return
    sets = ", ".join(f"{k} = ?" for k in kwargs)
    vals = list(kwargs.values()) + [ann_id]
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(f"UPDATE annotations SET {sets} WHERE id = ?", vals)
        await db.commit()


async def delete_annotation(ann_id):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM annotations WHERE id = ?", (ann_id,))
        await db.commit()


async def add_reading_session(book_id, duration_seconds, pages_read=0, chars_read=0):
    now = time.time()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO reading_sessions (book_id, started_at, ended_at, duration_seconds, pages_read, chars_read) VALUES (?,?,?,?,?,?)",
            (book_id, now - duration_seconds, now, duration_seconds, pages_read, chars_read),
        )
        await db.commit()


async def get_reading_stats(book_id=None, days=30):
    since = time.time() - days * 86400
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        if book_id:
            rows = await db.execute(
                "SELECT * FROM reading_sessions WHERE book_id = ? AND started_at >= ? ORDER BY started_at",
                (book_id, since),
            )
        else:
            rows = await db.execute(
                "SELECT * FROM reading_sessions WHERE started_at >= ? ORDER BY started_at",
                (since,),
            )
        sessions = [dict(r) for r in await rows.fetchall()]
        total_time = sum(s["duration_seconds"] for s in sessions)
        days_set = set()
        for s in sessions:
            days_set.add(int(s["started_at"] // 86400))
        streak = 0
        d = int(time.time() // 86400)
        while d in days_set:
            streak += 1
            d -= 1
        return {
            "total_sessions": len(sessions),
            "total_time": total_time,
            "daily_avg": total_time // max(len(days_set), 1),
            "streak": streak,
            "sessions": sessions[-20:],
        }


# ─── Creation ─────────────────────────────────────────────

async def add_whisper(content, category="", mood="", scene="", tags=None, source="manual", source_url=""):
    now = time.time()
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "INSERT INTO whispers (content, category, tags, mood, scene, source, source_url, status, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (content, category, json.dumps(tags or [], ensure_ascii=False), mood, scene, source, source_url, "draft", now, now),
        )
        await db.commit()
        return cur.lastrowid


async def get_whispers(category=None, status=None, search=None, limit=50, offset=0):
    q = "SELECT * FROM whispers WHERE 1=1"
    p = []
    if category:
        q += " AND category = ?"
        p.append(category)
    if status:
        q += " AND status = ?"
        p.append(status)
    if search:
        q += " AND content LIKE ?"
        p.append(f"%{search}%")
    q += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
    p += [limit, offset]
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute(q, p)
        results = []
        for r in await rows.fetchall():
            d = dict(r)
            d["tags"] = json.loads(d.get("tags", "[]") or "[]")
            results.append(d)
        return results


async def get_whisper_categories():
    async with aiosqlite.connect(DB_PATH) as db:
        rows = await db.execute("SELECT category, COUNT(*) as count FROM whispers GROUP BY category ORDER BY count DESC")
        return [{"name": r[0] or "未分类", "count": r[1]} for r in await rows.fetchall()]


async def get_whisper(whisper_id):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM whispers WHERE id = ?", (whisper_id,)) as cur:
            r = await cur.fetchone()
            if not r:
                return None
            d = dict(r)
            d["tags"] = json.loads(d.get("tags", "[]") or "[]")
            return d


async def update_whisper(whisper_id, **kwargs):
    if "tags" in kwargs and isinstance(kwargs["tags"], list):
        kwargs["tags"] = json.dumps(kwargs["tags"], ensure_ascii=False)
    kwargs["updated_at"] = time.time()
    sets = ", ".join(f"{k} = ?" for k in kwargs)
    vals = list(kwargs.values()) + [whisper_id]
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(f"UPDATE whispers SET {sets} WHERE id = ?", vals)
        await db.commit()


async def delete_whisper(whisper_id):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM whispers WHERE id = ?", (whisper_id,))
        await db.commit()


async def add_draft(whisper_ids=None, title="", style="", prompt="", copy_text="", tags=None, platform=""):
    now = time.time()
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "INSERT INTO drafts (whisper_ids, title, style, prompt, copy, tags, platform, status, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (json.dumps(whisper_ids or [], ensure_ascii=False), title, style, prompt, copy_text, json.dumps(tags or [], ensure_ascii=False), platform, "pending", now, now),
        )
        await db.commit()
        return cur.lastrowid


async def get_drafts(status=None, limit=50, offset=0):
    q = "SELECT * FROM drafts WHERE 1=1"
    p = []
    if status:
        q += " AND status = ?"
        p.append(status)
    q += " ORDER BY updated_at DESC LIMIT ? OFFSET ?"
    p += [limit, offset]
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute(q, p)
        results = []
        for r in await rows.fetchall():
            d = dict(r)
            d["whisper_ids"] = json.loads(d.get("whisper_ids", "[]") or "[]")
            d["image_urls"] = json.loads(d.get("image_urls", "[]") or "[]")
            d["tags"] = json.loads(d.get("tags", "[]") or "[]")
            results.append(d)
        return results


async def get_draft(draft_id):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM drafts WHERE id = ?", (draft_id,)) as cur:
            r = await cur.fetchone()
            if not r:
                return None
            d = dict(r)
            d["whisper_ids"] = json.loads(d.get("whisper_ids", "[]") or "[]")
            d["image_urls"] = json.loads(d.get("image_urls", "[]") or "[]")
            d["tags"] = json.loads(d.get("tags", "[]") or "[]")
            return d


async def update_draft(draft_id, **kwargs):
    for k in ("whisper_ids", "image_urls", "tags"):
        if k in kwargs and isinstance(kwargs[k], list):
            kwargs[k] = json.dumps(kwargs[k], ensure_ascii=False)
    kwargs["updated_at"] = time.time()
    sets = ", ".join(f"{k} = ?" for k in kwargs)
    vals = list(kwargs.values()) + [draft_id]
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(f"UPDATE drafts SET {sets} WHERE id = ?", vals)
        await db.commit()


async def delete_draft(draft_id):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM drafts WHERE id = ?", (draft_id,))
        await db.commit()


async def get_templates():
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute("SELECT * FROM templates ORDER BY is_builtin DESC, created_at")
        results = []
        for r in await rows.fetchall():
            d = dict(r)
            d["tags"] = json.loads(d.get("tags", "[]") or "[]")
            d["platform_adaptation"] = json.loads(d.get("platform_adaptation", "{}") or "{}")
            results.append(d)
        return results


async def get_template(template_id):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM templates WHERE id = ?", (template_id,)) as cur:
            r = await cur.fetchone()
            if not r:
                return None
            d = dict(r)
            d["tags"] = json.loads(d.get("tags", "[]") or "[]")
            d["platform_adaptation"] = json.loads(d.get("platform_adaptation", "{}") or "{}")
            return d


# ─── Publish ──────────────────────────────────────────────

async def add_publish_account(platform, account_name, cookie_file="", extra_data=None):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "INSERT INTO publish_accounts (platform, account_name, cookie_file, status, extra_data, created_at) VALUES (?,?,?,?,?,?)",
            (platform, account_name, cookie_file, "disconnected", json.dumps(extra_data or {}, ensure_ascii=False), time.time()),
        )
        await db.commit()
        return cur.lastrowid


async def get_publish_accounts(platform=None):
    q = "SELECT * FROM publish_accounts"
    p = []
    if platform:
        q += " WHERE platform = ?"
        p.append(platform)
    q += " ORDER BY created_at"
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute(q, p)
        results = []
        for r in await rows.fetchall():
            d = dict(r)
            d["extra_data"] = json.loads(d.get("extra_data", "{}") or "{}")
            results.append(d)
        return results


async def get_publish_account(account_id):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM publish_accounts WHERE id = ?", (account_id,)) as cur:
            r = await cur.fetchone()
            if not r:
                return None
            d = dict(r)
            d["extra_data"] = json.loads(d.get("extra_data", "{}") or "{}")
            return d


async def update_publish_account(account_id, **kwargs):
    if "extra_data" in kwargs and isinstance(kwargs["extra_data"], dict):
        kwargs["extra_data"] = json.dumps(kwargs["extra_data"], ensure_ascii=False)
    sets = ", ".join(f"{k} = ?" for k in kwargs)
    vals = list(kwargs.values()) + [account_id]
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(f"UPDATE publish_accounts SET {sets} WHERE id = ?", vals)
        await db.commit()


async def delete_publish_account(account_id):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM publish_accounts WHERE id = ?", (account_id,))
        await db.commit()


async def add_publish_post(draft_id=None, title="", content="", media_paths=None, tags=None):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "INSERT INTO publish_posts (draft_id, title, content, media_paths, tags, created_at) VALUES (?,?,?,?,?,?)",
            (draft_id, title, content, json.dumps(media_paths or [], ensure_ascii=False), json.dumps(tags or [], ensure_ascii=False), time.time()),
        )
        await db.commit()
        return cur.lastrowid


async def get_publish_posts(limit=50, offset=0):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute("SELECT * FROM publish_posts ORDER BY created_at DESC LIMIT ? OFFSET ?", (limit, offset))
        results = []
        for r in await rows.fetchall():
            d = dict(r)
            d["media_paths"] = json.loads(d.get("media_paths", "[]") or "[]")
            d["tags"] = json.loads(d.get("tags", "[]") or "[]")
            results.append(d)
        return results


async def add_publish_task(post_id, account_id, platform, scheduled_at=None):
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute(
            "INSERT INTO publish_tasks (post_id, account_id, platform, status, scheduled_at, created_at) VALUES (?,?,?,?,?,?)",
            (post_id, account_id, platform, "scheduled" if scheduled_at else "pending", scheduled_at, time.time()),
        )
        await db.commit()
        return cur.lastrowid


async def get_publish_tasks(status=None, limit=50):
    q = "SELECT t.*, p.title as post_title FROM publish_tasks t LEFT JOIN publish_posts p ON t.post_id = p.id WHERE 1=1"
    p = []
    if status:
        q += " AND t.status = ?"
        p.append(status)
    q += " ORDER BY t.created_at DESC LIMIT ?"
    p.append(limit)
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute(q, p)
        return [dict(r) for r in await rows.fetchall()]


async def update_publish_task(task_id, **kwargs):
    if not kwargs:
        return
    sets = ", ".join(f"{k} = ?" for k in kwargs)
    vals = list(kwargs.values()) + [task_id]
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(f"UPDATE publish_tasks SET {sets} WHERE id = ?", vals)
        await db.commit()


# ─── AI Usage ─────────────────────────────────────────────

async def log_ai_usage(module, action, provider, model="", prompt_tokens=0, completion_tokens=0, cost_usd=0, key_source="user"):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO ai_usage (module, action, provider, model, prompt_tokens, completion_tokens, cost_usd, key_source, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (module, action, provider, model, prompt_tokens, completion_tokens, cost_usd, key_source, time.time()),
        )
        await db.commit()


async def get_ai_usage(module=None, days=30):
    since = time.time() - days * 86400
    q = "SELECT * FROM ai_usage WHERE created_at >= ?"
    p = [since]
    if module:
        q += " AND module = ?"
        p.append(module)
    q += " ORDER BY created_at DESC"
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        rows = await db.execute(q, p)
        records = [dict(r) for r in await rows.fetchall()]
        total_tokens = sum(r["prompt_tokens"] + r["completion_tokens"] for r in records)
        total_cost = sum(r["cost_usd"] for r in records)
        return {"records": records[-50:], "total_tokens": total_tokens, "total_cost": total_cost, "total_calls": len(records)}
