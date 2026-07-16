import asyncio
import json
import os
import base64
import logging
import sys
from pathlib import Path


# Correct Python path for this Windows environment
_PYTHON_PATH = r"C:\Users\32485\.workbuddy\binaries\python\versions\3.13.12\python.exe"
_FALLBACK_PYTHON = sys.executable  # Current Python interpreter

# sau CLI known locations
_SAU_CANDIDATES = [
    Path("D:/AI/Github/auto_socitymedia_upload/social-auto-upload-main/sau_cli.py"),
    Path("D:/AI/Github/auto_socitymedia_upload/social-auto-upload-main/.venv/Scripts/sau.exe"),
]


class PublishService:
    PLATFORMS = [
        {"id": "douyin", "name": "抖音", "supports_video": True, "supports_image": True},
        {"id": "xiaohongshu", "name": "小红书", "supports_video": True, "supports_image": True},
        {"id": "kuaishou", "name": "快手", "supports_video": True, "supports_image": True},
        {"id": "bilibili", "name": "B站", "supports_video": True, "supports_image": False},
        {"id": "tencent", "name": "腾讯视频号", "supports_video": True, "supports_image": False},
        {"id": "baijiahao", "name": "百家号", "supports_video": True, "supports_image": False},
    ]

    def __init__(self, cookies_dir, logger=None):
        self.cookies_dir = Path(cookies_dir)
        self.cookies_dir.mkdir(parents=True, exist_ok=True)
        self.logger = logger or logging.getLogger(__name__)
        self._sau_path = None  # Auto-detect

    def _find_sau(self):
        """Find sau CLI executable"""
        # Check if sau is in PATH
        try:
            import shutil
            sau = shutil.which("sau")
            if sau:
                return sau
        except Exception:
            pass
        # Check known locations
        for c in _SAU_CANDIDATES:
            if c.exists():
                return str(c)
        return None

    def _get_python(self):
        """Get the correct Python executable path"""
        if os.path.isfile(_PYTHON_PATH):
            return _PYTHON_PATH
        return _FALLBACK_PYTHON

    def _build_cmd(self, *args):
        """Build a command with the correct Python + sau CLI"""
        sau = self._find_sau()
        if not sau:
            return None
        python = self._get_python()
        if sau.endswith('.py'):
            return [python, sau] + list(args)
        else:
            # sau.exe (compiled), no Python needed
            return [sau] + list(args)

    def get_platforms(self):
        return self.PLATFORMS

    def get_cookie_path(self, platform, account_name):
        return self.cookies_dir / f"{platform}_{account_name}.json"

    async def login(self, platform, account_name):
        """Start login flow - returns status message (QR code flow needs browser)"""
        cookie_path = self.get_cookie_path(platform, account_name)
        if cookie_path.exists():
            return {"status": "already_logged_in", "cookie_file": str(cookie_path)}

        cmd = self._build_cmd("login", "--platform", platform, "--account", account_name)
        if not cmd:
            return {
                "status": "sau_not_found",
                "message": "未找到 social-auto-upload。请安装: pip install social-auto-upload 或将项目放在 D:/AI/Github/auto_socitymedia_upload/"
            }

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(self.cookies_dir.parent),
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=120)

            if proc.returncode == 0:
                return {"status": "success", "message": "登录成功", "cookie_file": str(cookie_path)}
            else:
                return {"status": "failed", "message": stderr.decode("utf-8", errors="replace")}
        except asyncio.TimeoutError:
            return {"status": "timeout", "message": "登录超时，请重试"}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    async def check_cookie(self, platform, account_name):
        """Check if cookie is still valid"""
        cookie_path = self.get_cookie_path(platform, account_name)
        if not cookie_path.exists():
            return {"valid": False, "message": "Cookie 文件不存在"}

        cmd = self._build_cmd("check", "--platform", platform, "--account", account_name)
        if not cmd:
            # If sau not found, just check file exists and is not empty
            size = cookie_path.stat().st_size
            return {"valid": size > 10, "message": f"Cookie 文件存在 ({size} bytes)，但未安装 sau 无法在线验证"}

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(self.cookies_dir.parent),
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=60)
            output = stdout.decode("utf-8", errors="replace")
            valid = "valid" in output.lower() or "true" in output.lower() or proc.returncode == 0
            return {"valid": valid, "message": output.strip() or ("Cookie 有效" if valid else "Cookie 可能已过期")}
        except Exception as e:
            return {"valid": False, "message": f"检查失败: {str(e)}"}

    async def publish(self, platform, account_name, media_paths, title="", content="", tags=None, content_type="video"):
        """Publish content to a platform"""
        cmd_args = ["publish", "--platform", platform, "--account", account_name]

        if content_type == "video" and media_paths:
            cmd_args.extend(["--type", "video", "--video", media_paths[0]])
        elif content_type == "image" and media_paths:
            for p in media_paths:
                cmd_args.extend(["--image", p])

        if title:
            cmd_args.extend(["--title", title])
        if content:
            cmd_args.extend(["--desc", content])
        if tags:
            for t in tags[:5]:
                cmd_args.extend(["--tag", t])

        cmd = self._build_cmd(*cmd_args)
        if not cmd:
            return {"status": "error", "message": "未找到 social-auto-upload"}

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(self.cookies_dir.parent),
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=300)
            output = stdout.decode("utf-8", errors="replace")

            if proc.returncode == 0:
                return {"status": "success", "message": "发布成功", "output": output.strip()}
            else:
                err = stderr.decode("utf-8", errors="replace")
                return {"status": "failed", "message": err.strip() or output.strip()}
        except asyncio.TimeoutError:
            return {"status": "timeout", "message": "发布超时"}
        except Exception as e:
            return {"status": "error", "message": str(e)}
