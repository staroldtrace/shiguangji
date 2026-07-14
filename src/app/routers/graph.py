"""
routers/graph.py — 知识图谱 API
图谱管理、节点 CRUD、边 CRUD、可视化数据
"""

from fastapi import APIRouter, Request

import database as db

router = APIRouter(prefix="/api", tags=["graph"])


# ─── 图谱管理 ──────────────────────────────────────────────

@router.get("/graphs")
async def list_graphs():
    return await db.get_graphs()


@router.post("/graphs")
async def create_graph(payload: dict):
    name = payload.get("name", "").strip()
    if not name:
        return {"error": "图谱名称不能为空"}
    graph_id = await db.create_graph(name, payload.get("description", ""))
    return {"ok": True, "id": graph_id}


@router.get("/graphs/{graph_id}")
async def get_graph(graph_id: str):
    g = await db.get_graph(graph_id)
    if not g:
        return {"error": "图谱不存在"}
    return g


@router.put("/graphs/{graph_id}")
async def update_graph(graph_id: str, payload: dict):
    await db.update_graph(graph_id, name=payload.get("name"), description=payload.get("description"))
    return {"ok": True}


@router.delete("/graphs/{graph_id}")
async def delete_graph(graph_id: str):
    if graph_id == "default":
        return {"error": "默认图谱不能删除"}
    await db.delete_graph(graph_id)
    return {"ok": True}


# ─── 图谱关系 ──────────────────────────────────────────────

@router.get("/graphs/{graph_id}/relations")
async def get_graph_relations(graph_id: str):
    return await db.get_graph_relations(graph_id)


@router.post("/graphs/{graph_id}/relations")
async def add_graph_relation(graph_id: str, payload: dict):
    target_id = payload.get("target_graph_id", "").strip()
    relationship = payload.get("relationship", "").strip()
    if not target_id or not relationship:
        return {"error": "目标图谱和关系类型不能为空"}
    await db.add_graph_relation(graph_id, target_id, relationship, payload.get("properties"))
    return {"ok": True}


@router.delete("/graphs/{graph_id}/relations/{target_id}/{relationship}")
async def delete_graph_relation(graph_id: str, target_id: str, relationship: str):
    await db.delete_graph_relation(graph_id, target_id, relationship)
    return {"ok": True}


# ─── 可视化数据 ────────────────────────────────────────────

@router.get("/graph/data")
async def get_graph_data(center: str = None, depth: int = 2, node_type: str = None,
                         search: str = None, graph_id: str = None):
    if center:
        return await db.kg_get_subgraph(center, depth, graph_id=graph_id)
    nodes = await db.kg_get_nodes(node_type=node_type, search=search, graph_id=graph_id)
    node_ids = {n["id"] for n in nodes}
    edges = []
    for n in nodes:
        edges.extend(await db.kg_get_edges(source=n["id"], graph_id=graph_id))
    seen = set()
    unique_edges = []
    for e in edges:
        key = (e["source"], e["target"], e["relationship"])
        if key not in seen:
            seen.add(key)
            unique_edges.append(e)
    return {"nodes": nodes, "edges": unique_edges}


# ─── 节点 CRUD ─────────────────────────────────────────────

@router.get("/graph/nodes")
async def get_graph_nodes(node_type: str = None, search: str = None, limit: int = 200,
                          graph_id: str = None, request: Request = None):
    # 免费版节点数限制
    if request:
        license_mgr = getattr(request.app.state, "license_mgr", None)
        if license_mgr and license_mgr.tier == "free":
            current = await db.kg_get_nodes(graph_id=graph_id or "default")
            if len(current) >= license_mgr.node_limit:
                return {
                    "error": f"免费版知识图谱最多 {license_mgr.node_limit} 个节点。升级至 Pro 版以解除限制。",
                    "node_limit": license_mgr.node_limit,
                    "current": len(current),
                }
    return await db.kg_get_nodes(node_type=node_type, search=search, limit=limit, graph_id=graph_id)


@router.get("/graph/nodes/{node_id}")
async def get_graph_node(node_id: str):
    node = await db.kg_get_node(node_id)
    if not node:
        return {"error": "节点不存在"}
    edges = await db.kg_get_edges(source=node_id) + await db.kg_get_edges(target=node_id)
    return {"node": node, "edges": edges}


@router.post("/graph/nodes")
async def add_graph_node(payload: dict, request: Request = None):
    # 许可检查
    graph_id = payload.get("graph_id", "default")
    if request:
        license_mgr = getattr(request.app.state, "license_mgr", None)
        if license_mgr and license_mgr.tier == "free":
            current_nodes = await db.kg_get_nodes(graph_id=graph_id)
            if len(current_nodes) >= license_mgr.node_limit:
                return {
                    "error": f"免费版知识图谱最多 {license_mgr.node_limit} 个节点。升级至 Pro 版以解除限制。",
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


@router.put("/graph/nodes/{node_id}")
async def update_graph_node(node_id: str, payload: dict):
    await db.kg_update_node(
        node_id=node_id,
        label=payload.get("label"),
        node_type=payload.get("type"),
        properties=payload.get("properties"),
    )
    return {"ok": True}


@router.delete("/graph/nodes/{node_id}")
async def delete_graph_node(node_id: str):
    await db.kg_delete_node(node_id)
    return {"ok": True}


# ─── 边 CRUD ───────────────────────────────────────────────

@router.post("/graph/edges")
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


@router.put("/graph/edges")
async def update_graph_edge(payload: dict):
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


@router.delete("/graph/edges/{source}/{target}/{relationship}")
async def delete_graph_edge(source: str, target: str, relationship: str):
    await db.kg_delete_edge(source, target, relationship)
    return {"ok": True}
