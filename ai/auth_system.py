"""简单的用户认证系统"""

from __future__ import annotations

import json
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

    def _init_default_users(self):
        """初始化默认用户"""
        if self.users_file.exists():
            return

        default_users = {
            "demo_user": {
                "password": "demo123",
                "username": "演示用户",
                "role": "user",
                "email": "demo@example.com",
                "created_at": datetime.now().isoformat(),
            },
            "demo_vip": {
                "password": "vip123",
                "username": "VIP演示用户",
                "role": "vip",
                "email": "vip@example.com",
                "created_at": datetime.now().isoformat(),
                "vip_until": (datetime.now() + timedelta(days=30)).isoformat(),
            },
            "admin": {
                "password": "admin123",
                "username": "管理员",
                "role": "admin",
                "email": "admin@example.com",
                "created_at": datetime.now().isoformat(),
            },
        }

        self.users_file.write_text(
            json.dumps(default_users, ensure_ascii=False, indent=2),
            encoding='utf-8'
        )

    def load_users(self) -> Dict:
        """加载用户数据"""
        if not self.users_file.exists():
            return {}
        try:
            return json.loads(self.users_file.read_text(encoding='utf-8'))
        except:
            return {}

    def authenticate(self, user_id: str, password: str) -> Optional[UserProfile]:
        """认证用户"""
        users = self.load_users()

        if user_id not in users:
            return None

        user_data = users[user_id]
        if user_data.get('password') != password:
            return None

        # 构建用户档案
        try:
            role = UserRole(user_data.get('role', 'user'))
        except:
            role = UserRole.USER

        vip_until = None
        if 'vip_until' in user_data:
            try:
                vip_until = datetime.fromisoformat(user_data['vip_until'])
            except:
                pass

        return UserProfile(
            user_id=user_id,
            username=user_data.get('username', user_id),
            role=role,
            email=user_data.get('email', ''),
            created_at=datetime.fromisoformat(user_data.get('created_at', datetime.now().isoformat())),
            vip_until=vip_until,
            is_active=user_data.get('is_active', True),
        )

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
            'password': password,
            'username': username,
            'email': email,
            'role': role,
            'created_at': datetime.now().isoformat(),
            'is_active': True,
        }

        self.users_file.write_text(
            json.dumps(users, ensure_ascii=False, indent=2),
            encoding='utf-8'
        )
        return True

    def upgrade_to_vip(self, user_id: str, days: int = 30) -> bool:
        """升级用户为VIP"""
        users = self.load_users()

        if user_id not in users:
            return False

        users[user_id]['role'] = 'vip'
        users[user_id]['vip_until'] = (
            datetime.now() + timedelta(days=days)
        ).isoformat()

        self.users_file.write_text(
            json.dumps(users, ensure_ascii=False, indent=2),
            encoding='utf-8'
        )
        return True

    def downgrade_to_user(self, user_id: str) -> bool:
        """降级用户为普通用户"""
        users = self.load_users()

        if user_id not in users:
            return False

        users[user_id]['role'] = 'user'
        users[user_id].pop('vip_until', None)

        self.users_file.write_text(
            json.dumps(users, ensure_ascii=False, indent=2),
            encoding='utf-8'
        )
        return True


# 全局认证系统实例
_auth_system = SimpleAuthSystem()


def get_auth_system() -> SimpleAuthSystem:
    """获取全局认证系统"""
    return _auth_system
