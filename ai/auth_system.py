"""简单的用户认证系统"""

from __future__ import annotations

import json
import hmac
import hashlib
import secrets
import os
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional, Dict

from ai.user_management import UserProfile, UserRole


class SimpleAuthSystem:
    """简单的用户认证系统"""

    def __init__(self, users_file: Path = Path("config/users.json")):
        self.users_file = users_file
        self.users_file.parent.mkdir(parents=True, exist_ok=True)
        self._init_default_users()
        self._migrate_password_storage()

    def _hash_password(self, password: str, *, iterations: int = 260000) -> str:
        salt = secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"

    def _is_pbkdf2_password(self, stored: object) -> bool:
        return str(stored or "").startswith("pbkdf2_sha256$")

    def _verify_password(self, password: str, stored: str) -> bool:
        raw = str(stored or "")
        if self._is_pbkdf2_password(raw):
            try:
                _, iter_str, salt_hex, digest_hex = raw.split("$", 3)
                iterations = int(iter_str)
                salt = bytes.fromhex(salt_hex)
                expected = bytes.fromhex(digest_hex)
            except Exception:
                return False
            actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
            return hmac.compare_digest(actual, expected)
        # 兼容旧明文格式（迁移期）
        return hmac.compare_digest(raw, password)

    def _parse_is_active(self, value: object) -> bool:
        if isinstance(value, bool):
            return value
        if value is None:
            return True
        token = str(value).strip().lower()
        if token in {"", "1", "true", "yes", "on"}:
            return True
        if token in {"0", "false", "no", "off"}:
            return False
        return bool(value)

    def _parse_datetime_or_now(self, value: object) -> datetime:
        if isinstance(value, datetime):
            return value
        raw = str(value or "").strip()
        if not raw:
            return datetime.now()
        try:
            return datetime.fromisoformat(raw)
        except Exception:
            return datetime.now()

    def _get_user_record(self, users: Dict, user_id: str) -> Dict | None:
        user_data = users.get(user_id)
        if not isinstance(user_data, dict):
            return None
        return user_data

    def _save_users(self, users: Dict) -> None:
        self.users_file.write_text(
            json.dumps(users, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _migrate_password_storage(self) -> None:
        users = self.load_users()
        if not users:
            return
        changed = False
        for _uid, user_data in users.items():
            if not isinstance(user_data, dict):
                continue
            pwd = str(user_data.get("password") or "")
            if not pwd:
                continue
            if not self._is_pbkdf2_password(pwd):
                user_data["password"] = self._hash_password(pwd)
                changed = True
        if changed:
            self._save_users(users)

    def _init_default_users(self):
        """初始化默认用户"""
        if self.users_file.exists():
            return
        # 默认不写入弱口令账户；仅在明确开启时生成演示账号（随机密码+哈希存储）
        allow_demo = str(os.environ.get("AI_ALLOW_DEMO_USERS", "")).strip().lower() in {"1", "true", "yes", "on"}
        if not allow_demo:
            self._save_users({})
            return

        now = datetime.now().isoformat()
        demo_users = {
            "demo_user": {
                "password": self._hash_password(secrets.token_urlsafe(12)),
                "username": "演示用户",
                "role": "user",
                "email": "demo@example.com",
                "created_at": now,
            },
            "demo_vip": {
                "password": self._hash_password(secrets.token_urlsafe(12)),
                "username": "VIP演示用户",
                "role": "vip",
                "email": "vip@example.com",
                "created_at": now,
                "vip_until": (datetime.now() + timedelta(days=30)).isoformat(),
            },
            "admin": {
                "password": self._hash_password(secrets.token_urlsafe(16)),
                "username": "管理员",
                "role": "admin",
                "email": "admin@example.com",
                "created_at": now,
            },
        }
        self._save_users(demo_users)

    def load_users(self) -> Dict:
        """加载用户数据"""
        if not self.users_file.exists():
            return {}
        try:
            loaded = json.loads(self.users_file.read_text(encoding="utf-8"))
            return loaded if isinstance(loaded, dict) else {}
        except Exception:
            return {}

    def authenticate(self, user_id: str, password: str) -> Optional[UserProfile]:
        """认证用户"""
        users = self.load_users()
        user_data = self._get_user_record(users, user_id)
        if user_data is None:
            return None
        stored_pwd = str(user_data.get("password") or "")
        if not self._verify_password(password, stored_pwd):
            return None
        is_active = self._parse_is_active(user_data.get("is_active", True))
        if not is_active:
            return None
        # 登录成功后，如果仍为旧明文，自动迁移为哈希
        if stored_pwd and not self._is_pbkdf2_password(stored_pwd):
            users[user_id]["password"] = self._hash_password(password)
            self._save_users(users)

        # 构建用户档案
        try:
            role = UserRole(user_data.get('role', 'user'))
        except Exception:
            role = UserRole.USER

        vip_until = None
        if 'vip_until' in user_data:
            try:
                vip_until = datetime.fromisoformat(user_data['vip_until'])
            except Exception:
                pass

        return UserProfile(
            user_id=user_id,
            username=user_data.get('username', user_id),
            role=role,
            email=user_data.get('email', ''),
            created_at=self._parse_datetime_or_now(user_data.get("created_at")),
            vip_until=vip_until,
            is_active=is_active,
        )

    def is_user_active(self, user_id: str) -> bool:
        users = self.load_users()
        user_data = self._get_user_record(users, user_id)
        if user_data is None:
            return False
        return self._parse_is_active(user_data.get("is_active", True))

    def create_user(
        self,
        user_id: str,
        password: str,
        username: str,
        email: str,
        role: str = "user",
    ) -> bool:
        """创建新用户"""
        users = self.load_users()

        if user_id in users:
            return False

        users[user_id] = {
            'password': self._hash_password(password),
            'username': username,
            'email': email,
            'role': role,
            'created_at': datetime.now().isoformat(),
            'is_active': True,
        }
        self._save_users(users)
        return True

    def upgrade_to_vip(self, user_id: str, days: int = 30) -> bool:
        """升级用户为VIP"""
        users = self.load_users()
        user_data = self._get_user_record(users, user_id)
        if user_data is None:
            return False

        user_data['role'] = 'vip'
        user_data['vip_until'] = (
            datetime.now() + timedelta(days=days)
        ).isoformat()

        self._save_users(users)
        return True

    def downgrade_to_user(self, user_id: str) -> bool:
        """降级用户为普通用户"""
        users = self.load_users()
        user_data = self._get_user_record(users, user_id)
        if user_data is None:
            return False

        user_data['role'] = 'user'
        user_data.pop('vip_until', None)

        self._save_users(users)
        return True


# 全局认证系统实例
_auth_system = SimpleAuthSystem()


def get_auth_system() -> SimpleAuthSystem:
    """获取全局认证系统"""
    return _auth_system
