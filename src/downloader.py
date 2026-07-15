"""
downloader.py — yt-dlp 进程封装
负责 URL 解析、下载任务管理、进度解析、进程控制
"""

import asyncio
import json
import logging
import os
import re
import ssl
import sys
import time
import urllib.request
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Optional, Callable

# Python 解释器路径
PYTHON = sys.executable

from config import DOWNLOAD_DIR


def _find_ffmpeg():
    """自动查找 ffmpeg 可执行文件路径（需要同时有 ffprobe）"""
    import shutil

    def _check_dir(d):
        """检查目录是否同时包含 ffmpeg 和 ffprobe"""
        if not d or not os.path.isdir(d):
            return ""
        has_ffmpeg = any((Path(d) / f).exists() for f in ("ffmpeg.exe", "ffmpeg", "ffmpeg.EXE"))
        has_ffprobe = any((Path(d) / f).exists() for f in ("ffprobe.exe", "ffprobe", "ffprobe.EXE"))
        if has_ffmpeg and has_ffprobe:
            ffmpeg_path = next(
                (str(Path(d) / f) for f in ("ffmpeg.exe", "ffmpeg", "ffmpeg.EXE") if (Path(d) / f).exists()),
                ""
            )
            return ffmpeg_path
        return ""

    # 1. 尝试 static_ffmpeg（同时包含 ffmpeg + ffprobe）
    try:
        import static_ffmpeg
        static_ffmpeg.add_paths()
        ff = shutil.which("ffmpeg")
        fp = shutil.which("ffprobe")
        if ff and fp:
            return ff
    except Exception:
        pass

    # 2. 尝试 PATH 中查找（需同时有 ffprobe）
    ff = shutil.which("ffmpeg")
    fp = shutil.which("ffprobe")
    if ff and fp:
        return ff

    # 3. 尝试 imageio-ffmpeg（仅 ffmpeg，检查同目录是否有 ffprobe）
    try:
        import imageio_ffmpeg
        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        d = os.path.dirname(ffmpeg_exe)
        result = _check_dir(d)
        if result:
            return result
    except Exception:
        pass

    # 4. 常见安装路径
    candidates = [
        Path("C:/ffmpeg/bin"),
        Path("/usr/local/bin"),
    ]
    for d in candidates:
        result = _check_dir(str(d))
        if result:
            return result
    return ""


FFMPEG_PATH = _find_ffmpeg()


# ── 用户友好模板 → yt-dlp 模板 变量映射 ───────────────────
_TEMPLATE_VAR_MAP = {
    '${视频标题}': '%(title)s',
    '${日期}':    '%(upload_date)s',
    '${平台}':    '%(extractor)s',
    '${UP主}':    '%(uploader)s',
    '${时长}':    '%(duration_string)s',
}

def translate_output_template(user_template: str) -> str:
    """将用户友好的 ${变量} 模板翻译为 yt-dlp 的 %(field)s 模板"""
    result = user_template or '${日期}-${视频标题}'
    for user_var, ytdlp_token in _TEMPLATE_VAR_MAP.items():
        result = result.replace(user_var, ytdlp_token)
    # 如果没有扩展名 token，自动追加
    if '%(ext)s' not in result:
        result += '.%(ext)s'
    # 清理 Windows 不允许的文件名字符（不影响 %(token)s 内部）
    result = re.sub(r'[<>:"|?*]', '_', result)
    return result


@dataclass
class DownloadTask:
    """下载任务"""
    id: str = ""
    url: str = ""
    title: str = ""
    thumbnail: str = ""
    duration: int = 0
    status: str = "pending"          # pending / downloading / completed / failed / cancelled
    progress: float = 0.0
    speed: str = ""
    eta: str = ""
    filename: str = ""
    total_files: int = 0
    current_file: int = 0
    error_msg: str = ""
    format_note: str = ""
    ext: str = ""
    output_path: str = ""
    file_size: int = 0
    created_at: float = 0.0
    finished_at: float = 0.0
    db_id: int = 0                   # 对应数据库中的 id
    # 下载参数（不序列化到前端）
    _cmd_args: list = field(default_factory=list, repr=False)
    _process: Optional[asyncio.subprocess.Process] = field(default=None, repr=False)
    _cancel_flag: bool = field(default=False, repr=False)
    _parse_info: dict = field(default_factory=dict, repr=False)

    def to_dict(self):
        return {
            "id": self.id,
            "url": self.url,
            "title": self.title,
            "thumbnail": self.thumbnail,
            "duration": self.duration,
            "status": self.status,
            "progress": self.progress,
            "speed": self.speed,
            "eta": self.eta,
            "filename": self.filename,
            "total_files": self.total_files,
            "current_file": self.current_file,
            "error_msg": self.error_msg,
            "format_note": self.format_note,
            "ext": self.ext,
            "output_path": self.output_path,
            "file_size": self.file_size,
            "created_at": self.created_at,
            "finished_at": self.finished_at,
            "db_id": self.db_id,
        }


class DownloadManager:
    """下载管理器：管理任务队列、并发控制、进度推送"""

    def __init__(self, ws_broadcast: Callable = None, logger=None):
        self.tasks: dict[str, DownloadTask] = {}
        self.queue: asyncio.Queue = asyncio.Queue()
        self.max_concurrent = 2
        self._workers: list[asyncio.Task] = []
        self._ws_broadcast = ws_broadcast
        self._settings: dict = {}
        self._log = logger or logging.getLogger("ytdlp_gui")
        self._db = None
        self._kg_builder = None

    def update_settings(self, settings: dict):
        self._settings = settings
        try:
            self.max_concurrent = int(settings.get("max_concurrent", 2))
        except (ValueError, TypeError):
            self.max_concurrent = 2

    def set_db(self, db):
        """设置数据库引用，用于同步任务状态到数据库"""
        self._db = db

    def set_kg_builder(self, kg_builder):
        """设置知识图谱构建器，下载完成后自动创建图谱节点"""
        self._kg_builder = kg_builder

    async def start_workers(self):
        """启动工作协程"""
        for i in range(self.max_concurrent):
            w = asyncio.create_task(self._worker(i))
            self._workers.append(w)

    async def stop_workers(self):
        for w in self._workers:
            w.cancel()
        self._workers.clear()

    async def _worker(self, idx: int):
        """工作协程：从队列取任务并执行"""
        while True:
            task_id = await self.queue.get()
            task = self.tasks.get(task_id)
            if task and not task._cancel_flag:
                await self._execute(task)
            self.queue.task_done()

    # ─── URL 解析 ─────────────────────────────────────────

    def _add_common_headers(self, cmd: list, url: str = ""):
        """添加通用请求头，解决 B站等站点 412/403 问题"""
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        cmd.extend(["--user-agent", ua])
        # B站专用头 + 防限流
        if "bilibili.com" in url or "b23.tv" in url:
            cmd.extend([
                "--add-header", "Referer:https://www.bilibili.com",
                "--add-header", "Origin:https://www.bilibili.com",
                "--sleep-requests", "2",
                "--sleep-interval", "3",
            ])
        # YouTube
        elif "youtube.com" in url or "youtu.be" in url:
            cmd.extend([
                "--add-header", "Referer:https://www.youtube.com",
            ])

    def _apply_keyword_filter(self, cmd: list, keyword_filter: str):
        """应用关键词过滤：逗号=OR, &=AND, !前缀=排除, 支持正则"""
        if not keyword_filter or not keyword_filter.strip():
            return
        kw = keyword_filter.strip()

        # 排除关键词 (!前缀)
        excludes = [k.strip() for k in kw.split(',') if k.strip().startswith('!')]
        includes = [k.strip() for k in kw.split(',') if k.strip() and not k.strip().startswith('!')]

        for excl in excludes:
            excl_clean = excl[1:].strip()
            if excl_clean:
                cmd.extend(["--reject-title", excl_clean])

        if includes:
            # AND 组: 用 & 连接，每个组单独 --match-title
            # OR: 逗号分隔，合并为一个正则 (a|b|c)
            and_groups = [k.strip() for k in includes if '&' in k]
            or_terms = [k.strip() for k in includes if '&' not in k]

            for group in and_groups:
                parts = [p.strip() for p in group.split('&') if p.strip()]
                if parts:
                    cmd.extend(["--match-title", '.*'.join(parts)])

            if or_terms:
                if len(or_terms) == 1:
                    cmd.extend(["--match-title", or_terms[0]])
                else:
                    cmd.extend(["--match-title", "|".join(or_terms)])

    async def parse_url(self, url: str, fetch_count: int = 50) -> dict:
        """解析 URL，返回视频信息（标题、格式列表、缩略图等）"""
        cmd = [
            PYTHON, "-m", "yt_dlp",
            "--dump-json",
            "--flat-playlist",
            "--no-download",
            "--playlist-end", str(fetch_count),
            "--no-warnings",
            "--no-check-certificates",
        ]
        self._add_common_headers(cmd, url)
        # 代理
        proxy = self._settings.get("proxy", "")
        if proxy:
            cmd.extend(["--proxy", proxy])
        # Cookie：优先用文件，否则从浏览器提取
        cookie = self._settings.get("cookie_file", "")
        if cookie and os.path.isfile(cookie):
            cmd.extend(["--cookies", cookie])
        else:
            browser = self._settings.get("cookie_browser", "")
            if browser:
                cmd.extend(["--cookies-from-browser", browser])

        cmd.append(url)

        self._log.debug(f"[解析] 执行命令: {' '.join(cmd)}")
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=None,
            )
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=90)

            if proc.returncode != 0:
                err = stderr.decode("utf-8", errors="replace").strip()
                self._log.error(f"[解析] yt-dlp 返回码 {proc.returncode}: {err}")
                # 412 错误提示 Cookie
                if "412" in err or "Precondition Failed" in err:
                    err += "\n\n💡 B站 412 通常需要 Cookie。请在设置中选择「从浏览器提取 Cookie」并确保该浏览器已登录 B站。"
                return {"error": err or f"yt-dlp 返回码 {proc.returncode}"}

            # 解析 yt-dlp 输出
            raw = stdout.decode("utf-8", errors="replace").strip()
            all_lines = [l.strip() for l in raw.split("\n") if l.strip()]

            # 解析所有有效 JSON 行
            entries = []
            for line in all_lines:
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    continue

            if not entries:
                self._log.error(f"[解析] 无有效 JSON 输出。原始输出前500字符:\n{raw[:500]}")
                return {"error": "yt-dlp 未返回任何视频信息"}

            # 记录原始输出结构，方便调试
            first_obj = entries[0]
            has_entries_field = "entries" in first_obj
            entries_type = type(first_obj.get("entries")).__name__ if has_entries_field else "N/A"
            entries_len = len(first_obj["entries"]) if has_entries_field and isinstance(first_obj["entries"], list) else 0
            self._log.info(
                f"[解析] 输出结构: {len(all_lines)} 行JSON, "
                f"_type={first_obj.get('_type', 'N/A')}, "
                f"has_entries={has_entries_field} (type={entries_type}, len={entries_len}), "
                f"n_entries={first_obj.get('n_entries', 'N/A')}"
            )
            # 记录第一个条目的字段名，用于调试 flat-playlist 字段差异
            self._log.debug(f"[解析] 第一个条目字段: {list(first_obj.keys())}")
            self._log.debug(f"[解析] 第一个条目(截断): {json.dumps(first_obj, ensure_ascii=False)[:600]}")

            # 保留播放列表级别的元信息（在展开 entries 之前）
            # flat-playlist 模式下标题在 playlist_title / playlist_uploader 字段
            playlist_meta = {
                "uploader": first_obj.get("uploader", "") or first_obj.get("playlist_uploader", ""),
                "title": first_obj.get("title", "") or first_obj.get("playlist_title", ""),
                "n_entries": first_obj.get("n_entries", 0),
                "_type": first_obj.get("_type", ""),
            }

            # 场景1: 单个 JSON 对象含 entries 数组（某些播放列表/频道提取器）
            if has_entries_field and isinstance(first_obj["entries"], list) and first_obj["entries"]:
                self._log.info(f"[解析] 场景1: entries 数组，含 {len(first_obj['entries'])} 个视频")
                entries = first_obj["entries"]
                if not playlist_meta["n_entries"] or playlist_meta["n_entries"] < len(entries):
                    playlist_meta["n_entries"] = len(entries)

            # 场景2: entries 字段存在但为 None（懒加载生成器未展开）
            # 这意味着 yt-dlp 知道这是播放列表但没有展开内容
            elif has_entries_field and first_obj["entries"] is None:
                self._log.warning("[解析] 场景2: entries 为 None（懒加载未展开），回退到单视频模式")

            # 场景3: 多行 JSON（每行一个视频）
            elif len(entries) > 1:
                self._log.info(f"[解析] 场景3: 多行 JSON，共 {len(entries)} 个视频")

            # 场景4: 单行 JSON，单个视频
            else:
                self._log.info("[解析] 场景4: 单个视频")

            self._log.info(f"[解析] 最终视频条目数: {len(entries)}")

            # ─── B站 flat-playlist 标题补充 ─────────────────────────
            # --flat-playlist 返回的B站条目有 id 和 url，但没有 title/duration
            # 用B站 API 批量获取标题，比逐个 yt-dlp 调用快得多
            needs_title = [e for e in entries if not e.get("title") and e.get("id")]
            is_bilibili = any("bilibili" in (e.get("url", "") + e.get("webpage_url", ""))
                              for e in entries[:3])
            if needs_title and is_bilibili:
                self._log.info(f"[解析] B站 flat-playlist: {len(needs_title)} 个条目缺少标题，批量获取中...")
                ctx = ssl.create_default_context()
                api_headers = {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                    "Referer": "https://www.bilibili.com",
                }

                def _fetch_bili_title(bvid):
                    api_url = f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}"
                    req = urllib.request.Request(api_url, headers=api_headers)
                    resp = urllib.request.urlopen(req, context=ctx, timeout=10)
                    data = json.loads(resp.read().decode())
                    if data.get("code") == 0:
                        d = data["data"]
                        return d.get("title", ""), d.get("duration", 0), d.get("pic", "")
                    return "", 0, ""

                async def _fetch_one(bvid):
                    try:
                        title, dur, pic = await asyncio.to_thread(_fetch_bili_title, bvid)
                        return bvid, title, dur, pic
                    except Exception as ex:
                        self._log.debug(f"[解析] B站API获取 {bvid} 标题失败: {ex}")
                        return bvid, "", 0, ""

                tasks = [_fetch_one(e["id"]) for e in needs_title]
                results = await asyncio.gather(*tasks)
                fetched = 0
                for bvid, title, dur, pic in results:
                    if title:
                        for e in needs_title:
                            if e["id"] == bvid:
                                e["title"] = title
                                e["duration"] = dur
                                if pic and not e.get("thumbnail"):
                                    e["thumbnail"] = pic
                                fetched += 1
                                break
                self._log.info(f"[解析] B站API批量获取: {fetched}/{len(needs_title)} 个标题成功")

            # 第一个视频用于展示详情（格式、缩略图等）
            info = entries[0]

            # 提取格式列表（基于第一个视频）
            formats = []
            for f in info.get("formats", []):
                if f.get("vcodec") != "none":
                    note = f.get("format_note", "")
                    ext = f.get("ext", "")
                    res = f.get("resolution", "")
                    fid = f.get("format_id", "")
                    formats.append({
                        "format_id": fid,
                        "ext": ext,
                        "resolution": res,
                        "format_note": note,
                        "filesize": f.get("filesize") or f.get("filesize_approx"),
                        "type": "video",
                    })
                elif f.get("acodec") != "none":
                    formats.append({
                        "format_id": f.get("format_id", ""),
                        "ext": f.get("ext", ""),
                        "abr": f.get("abr"),
                        "format_note": f.get("format_note", ""),
                        "filesize": f.get("filesize") or f.get("filesize_approx"),
                        "type": "audio",
                    })

            # 检测是否为播放列表/多视频
            is_playlist = (playlist_meta["_type"] in ("playlist", "multi_video")
                           or playlist_meta["n_entries"] > 1
                           or len(entries) > 1)
            playlist_count = playlist_meta["n_entries"] if playlist_meta["n_entries"] else len(entries)

            # 频道/播放列表：优先用播放列表级别的标题和 UP主名
            display_title = (playlist_meta["title"] if is_playlist and playlist_meta["title"]
                            else info.get("title") or info.get("fulltitle") or info.get("id") or "未知标题")
            display_uploader = playlist_meta["uploader"] if playlist_meta["uploader"] else (info.get("uploader") or "")

            # 构建视频列表摘要（频道/播放列表时展示）
            entry_list = []
            if is_playlist and len(entries) > 1:
                for e in entries:  # 返回全量列表，由前端选择下载
                    # --flat-playlist 模式下字段可能不同：
                    # title 可能在 fulltitle，webpage_url 可能不存在（需从 id 构造）
                    title = e.get("title") or e.get("fulltitle") or e.get("id") or "未知"
                    duration = e.get("duration") or 0
                    video_id = e.get("id") or ""
                    webpage_url = e.get("webpage_url") or e.get("url") or ""
                    # B站：如果没有 webpage_url，用 id 构造
                    if not webpage_url and video_id:
                        ie = e.get("ie_key", "").lower()
                        if "bilibili" in ie or "bilibili" in url:
                            webpage_url = f"https://www.bilibili.com/video/{video_id}"
                    entry_list.append({
                        "id": video_id,
                        "title": title,
                        "duration": duration,
                        "webpage_url": webpage_url,
                    })

            return {
                "title": display_title or info.get("id") or "未知标题",
                "thumbnail": info.get("thumbnail", ""),
                "duration": info.get("duration", 0),
                "uploader": display_uploader,
                "description": (info.get("description", "") or "")[:500],
                "formats": formats[:50],  # 限制数量
                "is_playlist": is_playlist,
                "playlist_count": playlist_count,
                "total_count": playlist_meta.get("n_entries", 0) or len(entries),
                "fetched_count": len(entries),
                "entries": entry_list,
                "subtitles": list(info.get("subtitles", {}).keys()),
                "auto_subtitles": list(info.get("automatic_captions", {}).keys()),
                "webpage_url": info.get("webpage_url", url),
            }
        except asyncio.TimeoutError:
            self._log.error(f"[解析] 超时: {url}")
            return {"error": "解析超时（90秒），请检查URL是否正确。频道/播放列表解析需要更长时间。"}
        except json.JSONDecodeError as e:
            raw = stdout.decode("utf-8", errors="replace")[:500]
            self._log.error(f"[解析] JSON 解析失败: {e}\n原始输出: {raw}")
            return {"error": f"解析返回数据失败: {e}"}
        except Exception as e:
            self._log.error(f"[解析] 异常: {e}", exc_info=True)
            return {"error": str(e)}

    # ─── 创建下载任务 ─────────────────────────────────────

    async def create_task(self, url: str, options: dict) -> DownloadTask:
        """创建下载任务并加入队列"""
        task_id = str(uuid.uuid4())[:8]
        task = DownloadTask(
            id=task_id,
            url=url,
            created_at=time.time(),
            status="pending",
        )

        # 构建 yt-dlp 命令
        task._cmd_args = self._build_cmd(url, options, task_id)
        self.tasks[task_id] = task
        await self.queue.put(task_id)
        await self._broadcast("task_added", task.to_dict())
        return task

    def _build_cmd(self, url: str, options: dict, task_id: str = "") -> list:
        """根据选项构建 yt-dlp 命令"""
        download_dir = (options.get("download_dir")
                        or self._settings.get("download_dir")
                        or str(DOWNLOAD_DIR))
        # Create per-task subfolder to organize downloads
        if task_id:
            download_dir = os.path.join(download_dir, task_id)
        os.makedirs(download_dir, exist_ok=True)

        raw_template = self._settings.get("output_template", "${日期}-${视频标题}")
        output_template = translate_output_template(raw_template)
        output_path = os.path.join(download_dir, output_template)

        cmd = [
            PYTHON, "-m", "yt_dlp",
            "--newline",              # 每行输出，方便实时解析
            "--no-playlist",          # 默认不下载整个播放列表（除非明确指定）
            "--no-mtime",             # 不修改文件时间戳，减少文件操作
            "-o", output_path,
            "--no-warnings",
            "--no-check-certificates",
            "-i",                     # 忽略错误继续
        ]

        # 通用请求头（解决 B站 412 等）
        self._add_common_headers(cmd, url)

        # 格式选择
        fmt = options.get("format", "m4a")
        if fmt == "best":
            cmd.extend(["-f", "bestvideo+bestaudio/best"])
        elif fmt == "1080p":
            cmd.extend(["-f", "bestvideo[height<=1080]+bestaudio/best[height<=1080]"])
        elif fmt == "720p":
            cmd.extend(["-f", "bestvideo[height<=720]+bestaudio/best[height<=720]"])
        elif fmt == "480p":
            cmd.extend(["-f", "bestvideo[height<=480]+bestaudio/best[height<=480]"])
        elif fmt == "4k":
            cmd.extend(["-f", "bestvideo[height<=2160]+bestaudio/best[height<=2160]"])
        elif fmt == "mp3":
            cmd.extend(["-x", "--audio-format", "mp3", "--audio-quality", "0"])
        elif fmt == "m4a":
            cmd.extend(["-x", "--audio-format", "m4a", "--audio-quality", "0"])
        elif fmt == "wav":
            cmd.extend(["-x", "--audio-format", "wav"])
        elif fmt == "flac":
            cmd.extend(["-x", "--audio-format", "flac"])
        elif fmt == "opus":
            cmd.extend(["-x", "--audio-format", "opus", "--audio-quality", "0"])
        elif fmt.startswith("custom:"):
            cmd.extend(["-f", fmt[7:]])
        # else: 不指定 -f，使用 yt-dlp 默认

        # 字幕
        if options.get("embed_subtitles") or self._settings.get("embed_subtitles") == "true":
            cmd.extend(["--write-subs", "--embed-subs", "--sub-langs", "all"])

        # 缩略图
        if options.get("embed_thumbnail", True) or self._settings.get("embed_thumbnail") == "true":
            cmd.extend(["--embed-thumbnail"])

        # 元数据
        cmd.extend(["--embed-metadata"])

        # 限速
        speed = options.get("speed_limit") or self._settings.get("speed_limit", "")
        if speed:
            cmd.extend(["--limit-rate", f"{speed}K"])

        # 代理
        proxy = self._settings.get("proxy", "")
        if proxy:
            cmd.extend(["--proxy", proxy])

        # Cookie：优先用文件，否则从浏览器提取
        cookie = self._settings.get("cookie_file", "")
        if cookie and os.path.isfile(cookie):
            cmd.extend(["--cookies", cookie])
        else:
            browser = self._settings.get("cookie_browser", "")
            if browser:
                cmd.extend(["--cookies-from-browser", browser])

        # ffmpeg 路径
        ffmpeg = self._settings.get("ffmpeg_path", "")
        if ffmpeg and os.path.isfile(ffmpeg):
            cmd.extend(["--ffmpeg-location", os.path.dirname(ffmpeg)])
        elif FFMPEG_PATH:
            cmd.extend(["--ffmpeg-location", os.path.dirname(FFMPEG_PATH)])

        # 播放列表选项
        if options.get("playlist"):
            cmd = [c for c in cmd if c != "--no-playlist"]
            pl_range = options.get("playlist_range", "")
            if pl_range:
                cmd.extend(["--playlist-items", pl_range])

        # 额外参数
        extra = options.get("extra_args", "")
        if extra:
            cmd.extend(extra.split())

        # 关键词过滤
        keyword_filter = options.get("keyword_filter", "")
        if keyword_filter:
            self._apply_keyword_filter(cmd, keyword_filter)
            # 过滤时自动启用播放列表模式（移除 --no-playlist）
            cmd = [c for c in cmd if c != "--no-playlist"]
            # 默认最多扫描100个视频，防止UP主视频太多无限扫描
            if "--playlist-end" not in cmd:
                cmd.extend(["--playlist-end", "100"])

        # 打印最终文件路径，用于捕获输出文件位置
        cmd.extend(["--print", "after_move:filepath"])

        cmd.append(url)
        return cmd

    # ─── 执行下载 ─────────────────────────────────────────

    async def _execute(self, task: DownloadTask):
        """执行单个下载任务"""
        task.status = "downloading"
        self._log.info(f"[下载] 开始: id={task.id}, url={task.url}")
        self._log.debug(f"[下载] 命令: {' '.join(task._cmd_args)}")
        await self._broadcast("task_update", task.to_dict())
        await self._sync_db(task, status="downloading")

        try:
            task._process = await asyncio.create_subprocess_exec(
                *task._cmd_args,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                cwd=None,
            )

            while True:
                if task._cancel_flag:
                    task._process.terminate()
                    task.status = "cancelled"
                    await self._sync_db(task, status="cancelled", finished_at=task.finished_at)
                    break

                try:
                    line = await asyncio.wait_for(
                        task._process.stdout.readline(), timeout=300
                    )
                except asyncio.TimeoutError:
                    task.status = "failed"
                    task.error_msg = "下载超时（5分钟无输出）"
                    await self._sync_db(task, status="failed", error_msg=task.error_msg,
                                        finished_at=task.finished_at)
                    break

                if not line:
                    break

                text = line.decode("utf-8", errors="replace").rstrip()
                if not text:
                    continue

                self._parse_progress(task, text)
                await self._broadcast("task_update", task.to_dict())

            await task._process.wait()

            if task.status == "downloading":
                if task._process.returncode == 0:
                    task.status = "completed"
                    task.progress = 100.0
                    self._log.info(f"[下载] 完成: id={task.id}")
                    await self._sync_db(task, status="completed", progress=100.0,
                                        output_path=task.output_path, file_size=task.file_size,
                                        finished_at=task.finished_at)
                    # 自动入库：下载完成后创建知识图谱节点
                    if self._kg_builder:
                        try:
                            await self._kg_builder.on_download_completed(
                                task.to_dict(),
                                parse_info=task._parse_info
                            )
                            self._log.info(f"[知识图谱] 已入库: {task.title}")
                        except Exception as e:
                            self._log.error(f"[知识图谱] 入库失败: {e}")
                else:
                    task.status = "failed"
                    if not task.error_msg:
                        task.error_msg = f"yt-dlp 返回码 {task._process.returncode}"
                    self._log.error(f"[下载] 失败: id={task.id}, rc={task._process.returncode}, err={task.error_msg}")
                    await self._sync_db(task, status="failed", error_msg=task.error_msg,
                                        finished_at=task.finished_at)

        except Exception as e:
            task.status = "failed"
            task.error_msg = str(e)
            self._log.error(f"[下载] 异常: id={task.id}, err={e}", exc_info=True)
            await self._sync_db(task, status="failed", error_msg=task.error_msg,
                                finished_at=task.finished_at)
        finally:
            task._process = None
            task.finished_at = time.time()
            await self._broadcast("task_update", task.to_dict())

    def _parse_progress(self, task: DownloadTask, line: str):
        """解析 yt-dlp 输出行，更新任务进度"""
        # [download]  45.2% of 120.5MiB at  5.2MiB/s ETA 00:15
        m = re.search(
            r"\[download\]\s+([\d.]+)%\s+of\s+~?([\d.]+\w+)\s+at\s+([\d.]+\w+/s)\s+ETA\s+(\S+)",
            line,
        )
        if m:
            task.progress = float(m.group(1))
            task.file_size = _parse_size(m.group(2))
            task.speed = m.group(3)
            task.eta = m.group(4)
            return

        # 单文件百分比（无总大小）
        m = re.search(r"\[download\]\s+([\d.]+)%", line)
        if m:
            task.progress = float(m.group(1))
            return

        # Destination: 文件名
        if "Destination:" in line:
            task.filename = line.split("Destination:")[-1].strip()
            return

        # [Merger] / [FixupM3u8] 等后处理
        if "[Merger]" in line or "[Fixup" in line or "[ExtractAudio]" in line:
            task.filename = "后处理中..."
            return

        # 已下载
        if "has already been downloaded" in line:
            task.progress = 100.0
            return

        # 错误
        if "ERROR:" in line:
            task.error_msg = line.split("ERROR:")[-1].strip()[:200]

        # 捕获 --print after_move:filepath 输出的最终文件路径
        # 该输出没有 [tag] 前缀，是一个绝对路径
        if line and not line.startswith("["):
            stripped = line.strip()
            # Windows absolute path (e.g. C:\... or D:\...) or Unix absolute path (e.g. /home/...)
            if os.path.isabs(stripped) or (len(stripped) > 3 and stripped[1] == ':'):
                task.output_path = stripped
                task.filename = os.path.basename(stripped)

    # ─── 任务控制 ─────────────────────────────────────────

    async def cancel_task(self, task_id: str) -> bool:
        """取消任务"""
        task = self.tasks.get(task_id)
        if not task:
            return False
        if task.status in ("pending", "downloading"):
            task._cancel_flag = True
            if task._process:
                try:
                    task._process.terminate()
                except Exception:
                    pass
            task.status = "cancelled"
            task.finished_at = time.time()
            await self._broadcast("task_update", task.to_dict())
        return True

    async def remove_task(self, task_id: str) -> bool:
        """移除任务"""
        task = self.tasks.pop(task_id, None)
        if task:
            if task._process:
                try:
                    task._process.kill()
                except Exception:
                    pass
        return task is not None

    def get_tasks(self) -> list[dict]:
        return [t.to_dict() for t in self.tasks.values()]

    def get_task(self, task_id: str) -> Optional[dict]:
        t = self.tasks.get(task_id)
        return t.to_dict() if t else None

    # ─── WebSocket 广播 ───────────────────────────────────

    async def _broadcast(self, event_type: str, data: dict):
        if self._ws_broadcast:
            try:
                await self._ws_broadcast({"type": event_type, "data": data})
            except Exception:
                pass

    async def _sync_db(self, task: DownloadTask, **kwargs):
        """同步任务状态到数据库"""
        if self._db and task.db_id:
            try:
                await self._db.update_download(task.db_id, **kwargs)
            except Exception as e:
                self._log.debug(f"[DB同步] 失败: {e}")


def _parse_size(s: str) -> int:
    """解析文件大小字符串为字节数"""
    s = s.strip().upper()
    units = {"B": 1, "KIB": 1024, "MIB": 1024**2, "GIB": 1024**3,
             "KB": 1000, "MB": 1000**2, "GB": 1000**3}
    for u, m in units.items():
        if s.endswith(u):
            try:
                return int(float(s[:-len(u)]) * m)
            except ValueError:
                return 0
    return 0
