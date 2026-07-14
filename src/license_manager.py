"""
license_manager.py — 拾光集许可证管理系统
离线 RSA 签名验证，无需服务器
"""

import hashlib
import json
import time
from pathlib import Path

from config import CONFIG_FILE


# ── 内置公钥（用于验证许可证签名）──────────────────────────
# 注意：实际部署时替换为正式 RSA 公钥
PUBLIC_KEY_PEM = """-----BEGIN PUBLIC KEY-----
MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEA0Z3N4v7x9K0l5m8n2qR
tY6w3uB0pL1mJ8k9vH4n5xQ2rS7tU0wA1bC3dE5fG7hI9jK1lM3nO5pQ7rS9tU1
vW2xY4zA6B8cD0eF2gH4iJ6kL8mN0oP2qR4sT6uV8wX0yZ2aB4cD6eF8gH0iJ2k
L4mN6oP8qR0sT2uV4wX6yZ8aB0cD2eF4gH6iJ8kL0mN2oP4qR6sT8uV0wX2yZ4a
B6cD8eF0gH2iJ4kL6mN8oP0qR2sT4uV6wX8yZ0aB2cD4eF6gH8iJ0kL2mN4oP6q
R8sT0uV2wX4yZ6aB8cD0eF2gH4iJ6kL8mN0oP2qR4sT6uV8wX0yZ2aB4cD6eF8g
H0iJ2kL4mN6oP8qR0sT2uV4wX6yZ8aB0cD2eF4gH6iJ8kL0mN2oP4qR6sT8uV0w
X2yZ4aB6cD8eF0gH2iJ4kL6mN8oP0qR2sT4uV6wX8yZ0aB2cD4eF6gH8iJ0kL2m
N4oP6qR8sT0uV2wX4yZ6aB8cD0eF2gH4iJ6kL8mN0oP2qR4sT6uV8wX20CAwEAAQ==
-----END PUBLIC KEY-----"""


class LicenseTier:
    FREE = "free"
    PRO = "pro"


class LicenseManager:
    """许可证管理器"""

    FREE_NODE_LIMIT = 50  # 免费版知识图谱节点上限

    def __init__(self):
        self._license_data = None
        self._load_license()

    # ── 机器标识 ──────────────────────────────────────────

    def _get_machine_id(self) -> str:
        """基于硬件信息生成唯一机器标识"""
        import platform
        import uuid as _uuid
        raw = f"{platform.node()}|{_uuid.getnode()}"
        return hashlib.sha256(raw.encode()).hexdigest()[:16]

    # ── 许可证加载与验证 ──────────────────────────────────

    def _load_license(self):
        """从配置文件加载许可证"""
        if CONFIG_FILE.exists():
            try:
                config = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                license_key = config.get("license_key", "")
                if license_key:
                    self._license_data = self._verify_license(license_key)
                else:
                    self._license_data = {
                        "tier": LicenseTier.FREE,
                        "machine_id": self._get_machine_id(),
                    }
            except Exception:
                self._license_data = {
                    "tier": LicenseTier.FREE,
                    "machine_id": self._get_machine_id(),
                }
        else:
            self._license_data = {
                "tier": LicenseTier.FREE,
                "machine_id": self._get_machine_id(),
            }

    def _verify_license(self, license_key: str) -> dict:
        """
        验证许可证签名
        返回解析后的 license 数据，验证失败返回 None
        """
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        from cryptography.hazmat.backends import default_backend
        import base64

        try:
            public_key = serialization.load_pem_public_key(
                PUBLIC_KEY_PEM.encode(), backend=default_backend()
            )
            # license_key 格式: base64(signature) + ":" + base64(payload)
            sig_b64, payload_b64 = license_key.split(":")
            signature = base64.urlsafe_b64decode(sig_b64)
            payload_raw = base64.urlsafe_b64decode(payload_b64)

            public_key.verify(
                signature,
                payload_raw,
                padding.PKCS1v15(),
                hashes.SHA256(),
            )

            payload = json.loads(payload_raw.decode())
            # 验证 machine_id 匹配
            if payload.get("machine_id") != self._get_machine_id():
                return None
            # 验证未过期
            expiry = payload.get("expiry", 0)
            if expiry and time.time() > expiry:
                return None

            return payload
        except Exception:
            return None

    def activate(self, license_key: str) -> bool:
        """激活许可证"""
        result = self._verify_license(license_key)
        if result:
            config = {}
            if CONFIG_FILE.exists():
                try:
                    config = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                except Exception:
                    pass
            config["license_key"] = license_key
            config["license_tier"] = result.get("tier", LicenseTier.PRO)
            CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
            CONFIG_FILE.write_text(
                json.dumps(config, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            self._license_data = result
            return True
        return False

    # ── 属性 ──────────────────────────────────────────────

    @property
    def tier(self) -> str:
        if self._license_data:
            return self._license_data.get("tier", LicenseTier.FREE)
        return LicenseTier.FREE

    @property
    def node_limit(self) -> int:
        if self.tier == LicenseTier.PRO:
            return float("inf")  # 无限制
        return self.FREE_NODE_LIMIT

    @property
    def machine_id(self) -> str:
        return self._get_machine_id()

    # ── 许可检查 ──────────────────────────────────────────

    def can_add_node(self, current_node_count: int) -> bool:
        """检查是否可以创建新节点"""
        if self.tier == LicenseTier.PRO:
            return True
        return current_node_count < self.FREE_NODE_LIMIT
