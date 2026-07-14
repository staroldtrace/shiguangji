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
            "output_template": "%(title)s.%(ext)s",
            "embed_subtitles": "false",
            "embed_thumbnail": "true",
            "cookie_file": "",
            "cookie_browser": "",
        }
        for k, v in defaults.items():
            await db.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (k, v),
            )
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
