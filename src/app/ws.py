"""
ws.py — WebSocket 广播管理器
"""

import json
from fastapi import WebSocket


class WSManager:
    """管理所有 WebSocket 连接并提供广播功能"""

    def __init__(self):
        self.connections: set[WebSocket] = set()

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.connections.add(ws)

    def disconnect(self, ws: WebSocket):
        self.connections.discard(ws)

    async def broadcast(self, msg: dict):
        """向所有连接的客户端广播消息"""
        data = json.dumps(msg, ensure_ascii=False)
        dead = set()
        for ws in self.connections:
            try:
                await ws.send_text(data)
            except Exception:
                dead.add(ws)
        self.connections -= dead
