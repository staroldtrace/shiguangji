"""
拾光集 (Shiguangji) 配置中心
统一管理所有路径、版本和平台适配
"""

import os
import sys
from pathlib import Path


def _get_data_dir() -> Path:
    """获取用户数据目录（平台自适应）"""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))
        return Path(base) / "Shiguangji"
    elif sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Shiguangji"
    else:
        return Path.home() / ".local" / "share" / "shiguangji"


# ── 应用基础路径 ──────────────────────────────────────────
# PyInstaller 打包时 sys._MEIPASS 指向临时解压目录
if getattr(sys, "frozen", False):
    BASE_DIR = Path(sys._MEIPASS)
else:
    BASE_DIR = Path(__file__).parent

# ── 用户数据路径 ──────────────────────────────────────────
USER_DATA_DIR = _get_data_dir()
DB_PATH = USER_DATA_DIR / "data" / "app.db"
LOG_DIR = USER_DATA_DIR / "logs"
DOWNLOAD_DIR = USER_DATA_DIR / "downloads"
EPUB_DIR = USER_DATA_DIR / "epubs"
PUBLISH_COOKIES_DIR = USER_DATA_DIR / "publish_cookies"
CONFIG_FILE = USER_DATA_DIR / "config.json"

# ── 静态资源路径 ──────────────────────────────────────────
STATIC_DIR = BASE_DIR / "static"

# ── 自动创建目录 ──────────────────────────────────────────
for _dir in [DB_PATH.parent, LOG_DIR, DOWNLOAD_DIR, EPUB_DIR, PUBLISH_COOKIES_DIR]:
    _dir.mkdir(parents=True, exist_ok=True)

# ── 应用元信息 ────────────────────────────────────────────
APP_VERSION = "1.1.0"
APP_NAME = "拾光集"
APP_TITLE = "拾光集"
