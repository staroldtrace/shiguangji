"""
updater.py — 拾光集自动更新检查
启动时检查更新服务器，通知前端
"""

import asyncio
import json
import logging
import urllib.request
from config import APP_VERSION

logger = logging.getLogger("shiguangji")

UPDATE_URL = "https://update.shiguangji.example.com/version.json"


class Updater:
    """自动更新检查器"""

    def __init__(self):
        self.latest_version = APP_VERSION
        self.update_available = False
        self.download_url = ""
        self.release_notes = ""

    async def check(self) -> dict:
        """检查更新，返回更新信息"""
        try:
            req = urllib.request.Request(
                UPDATE_URL,
                headers={"User-Agent": f"Shiguangji/{APP_VERSION}"},
            )
            resp = await asyncio.to_thread(
                urllib.request.urlopen, req, timeout=10
            )
            data = json.loads(resp.read().decode())
            latest = data.get("version", APP_VERSION)
            self.latest_version = latest
            if self._version_gt(latest, APP_VERSION):
                self.update_available = True
                self.download_url = data.get("download_url", "")
                self.release_notes = data.get("release_notes", "")
            return {
                "current_version": APP_VERSION,
                "latest_version": latest,
                "update_available": self.update_available,
                "download_url": self.download_url,
                "release_notes": self.release_notes,
            }
        except Exception as e:
            logger.debug(f"更新检查失败: {e}")
            return {
                "current_version": APP_VERSION,
                "latest_version": APP_VERSION,
                "update_available": False,
                "error": str(e),
            }

    @staticmethod
    def _version_gt(a: str, b: str) -> bool:
        """简单版本比较，支持 x.y.z 格式"""
        try:
            parts_a = [int(x) for x in a.split(".")]
            parts_b = [int(x) for x in b.split(".")]
            return parts_a > parts_b
        except Exception:
            return False
