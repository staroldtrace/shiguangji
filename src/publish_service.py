import asyncio
import json
import os
import base64
import logging
from pathlib import Path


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
        except:
            pass
        # Check common locations
        candidates = [
            Path.home() / ".local" / "bin" / "sau",
            Path("D:/AI/Github/auto_socitymedia_upload/social-auto-upload-main/sau_cli.py"),
        ]
        for c in candidates:
            if c.exists():
                return str(c)
        return None

    def get_platforms(self):
        return self.PLATFORMS

    def get_cookie_path(self, platform, account_name):
        return self.cookies_dir / f"{platform}_{account_name}.json"

    async def login(self, platform, account_name):
        """Start login flow - returns status message (QR code flow needs browser)"""
        cookie_path = self.get_cookie_path(platform, account_name)
        if cookie_path.exists():
            return {"status": "already_logged_in", "cookie_file": str(cookie_path)}

        sau = self._find_sau()
        if not sau:
            return {
                "status": "sau_not_found",
                "message": "未找到 social-auto-upload。请安装: pip install social-auto-upload 或将项目放在 D:/AI/Github/auto_socitymedia_upload/"
            }

        try:
            cmd = ["python", sau, "login", "--platform", platform, "--account", account_name]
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

        sau = self._find_sau()
        if not sau:
            # If sau not found, just check file exists and is not empty
            size = cookie_path.stat().st_size
            return {"valid": size > 10, "message": f"Cookie 文件存在 ({size} bytes)，但未安装 sau 无法在线验证"}

        try:
            cmd = ["python", sau, "check", "--platform", platform, "--account", account_name]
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
        sau = self._find_sau()
        if not sau:
            return {"status": "error", "message": "未找到 social-auto-upload"}

        cmd = ["python", sau, "publish", "--platform", platform, "--account", account_name]

        if content_type == "video" and media_paths:
            cmd.extend(["--type", "video", "--video", media_paths[0]])
        elif content_type == "image" and media_paths:
            for p in media_paths:
                cmd.extend(["--image", p])

        if title:
            cmd.extend(["--title", title])
        if content:
            cmd.extend(["--desc", content])
        if tags:
            for t in tags[:5]:
                cmd.extend(["--tag", t])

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
