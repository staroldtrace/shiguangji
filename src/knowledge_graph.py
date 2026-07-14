"""
knowledge_graph.py — 知识图谱自动入库
下载完成时自动从视频信息中提取实体和关系，写入图谱数据库
"""

import hashlib
import logging
import re
import uuid
from typing import Optional

logger = logging.getLogger("ytdlp_gui")


def _slug(text: str) -> str:
    """生成稳定的短 ID（基于内容哈希）"""
    return hashlib.md5(text.encode("utf-8")).hexdigest()[:12]


def _extract_topics_from_title(title: str) -> list[str]:
    """
    从标题中提取可能的主题关键词
    简单规则：提取中文词组（2-6字）、英文单词
    后续可接入 NLP 分词或 LLM 提取
    """
    topics = []
    # 提取【】、《》、[] 中的内容作为主题
    for match in re.finditer(r'[【《\[]([^】》\]]+)[】》\]]', title):
        topics.append(match.group(1).strip())
    return topics


class KnowledgeGraphBuilder:
    """
    知识图谱构建器
    
    在任务完成下载后调用，自动创建/更新节点和边：
    - 视频节点 (type=video)
    - UP主节点 (type=creator)
    - 主题节点 (type=topic) — 从标题提取
    - 关系边: created_by, belongs_to, tagged_with
    """

    def __init__(self, db):
        self.db = db

    async def on_download_completed(self, task_dict: dict, parse_info: dict = None):
        """
        下载完成时的回调，自动入库
        
        Args:
            task_dict: DownloadTask.to_dict() 的结果
            parse_info: parse_url() 返回的原始信息（可选，含更多元数据）
        """
        try:
            title = task_dict.get("title", "") or "未知"
            url = task_dict.get("url", "")
            uploader = ""
            tags = []

            # 从 parse_info 提取更多信息
            if parse_info:
                uploader = parse_info.get("uploader", "")
                tags = parse_info.get("tags", [])

            # 1. 创建视频节点
            video_id = _slug(url) if url else str(uuid.uuid4())[:12]
            await self.db.kg_add_node(
                node_id=video_id,
                node_type="video",
                label=title,
                properties={
                    "url": url,
                    "thumbnail": task_dict.get("thumbnail", ""),
                    "duration": task_dict.get("duration", 0),
                    "output_path": task_dict.get("output_path", ""),
                },
            )

            # 2. 创建/关联 UP主节点
            if uploader:
                creator_id = _slug(f"creator:{uploader}")
                existing = await self.db.kg_get_node_by_label(uploader, "creator")
                if not existing:
                    await self.db.kg_add_node(
                        node_id=creator_id,
                        node_type="creator",
                        label=uploader,
                        properties={"channel_url": ""},
                    )
                await self.db.kg_add_edge(
                    source=video_id,
                    target=creator_id,
                    relationship="created_by",
                )

            # 3. 从标题提取主题
            topics = _extract_topics_from_title(title)
            for topic in topics:
                topic_id = _slug(f"topic:{topic}")
                existing = await self.db.kg_get_node_by_label(topic, "topic")
                if not existing:
                    await self.db.kg_add_node(
                        node_id=topic_id,
                        node_type="topic",
                        label=topic,
                        properties={},
                    )
                await self.db.kg_add_edge(
                    source=video_id,
                    target=topic_id,
                    relationship="belongs_to",
                )

            # 4. 标签
            for tag in tags[:10]:  # 限制标签数量
                tag_id = _slug(f"tag:{tag}")
                existing = await self.db.kg_get_node_by_label(tag, "tag")
                if not existing:
                    await self.db.kg_add_node(
                        node_id=tag_id,
                        node_type="tag",
                        label=tag,
                        properties={},
                    )
                await self.db.kg_add_edge(
                    source=video_id,
                    target=tag_id,
                    relationship="tagged_with",
                )

            logger.info(f"[图谱] 自动入库完成: video={title[:30]}, topics={len(topics)}, tags={len(tags)}")

        except Exception as e:
            logger.error(f"[图谱] 自动入库失败: {e}", exc_info=True)
