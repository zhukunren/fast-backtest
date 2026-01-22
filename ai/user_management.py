"""用户权限和功能管理系统"""

from __future__ import annotations

from enum import Enum
from dataclasses import dataclass
from typing import List, Optional
from datetime import datetime


class UserRole(Enum):
    """用户角色"""
    GUEST = "guest"           # 游客
    USER = "user"             # 普通用户
    VIP = "vip"               # VIP用户
    ADMIN = "admin"           # 管理员


class FeatureType(Enum):
    """功能类型"""
    # 基础功能（所有用户）
    AI_BASIC_GENERATION = "ai_basic_generation"      # 基础AI生成
    BACKTEST = "backtest"                            # 回测
    VIEW_RESULTS = "view_results"                    # 查看结果

    # VIP功能
    AI_ITERATION = "ai_iteration"                    # 迭代优化
    CONSTRAINT_OPTIMIZATION = "constraint_optimization"  # 约束优化
    ADVANCED_METRICS = "advanced_metrics"            # 高级指标
    BATCH_GENERATION = "batch_generation"            # 批量生成
    EXPORT_STRATEGY = "export_strategy"              # 导出策略


@dataclass
class Feature:
    """功能描述"""
    name: str
    type: FeatureType
    description: str
    required_role: UserRole
    api_endpoint: str
    max_calls_per_day: Optional[int] = None  # None表示无限制


class FeatureManager:
    """功能管理器"""

    # 定义所有功能
    FEATURES = {
        # ====== 普通用户功能 ======
        FeatureType.AI_BASIC_GENERATION: Feature(
            name="AI基础生成",
            type=FeatureType.AI_BASIC_GENERATION,
            description="使用AI生成一个策略",
            required_role=UserRole.USER,
            api_endpoint="/api/ai/generate-basic",
            max_calls_per_day=5,
        ),
        FeatureType.BACKTEST: Feature(
            name="回测",
            type=FeatureType.BACKTEST,
            description="对策略进行回测",
            required_role=UserRole.USER,
            api_endpoint="/api/backtest",
            max_calls_per_day=10,
        ),
        FeatureType.VIEW_RESULTS: Feature(
            name="查看结果",
            type=FeatureType.VIEW_RESULTS,
            description="查看回测结果和指标",
            required_role=UserRole.USER,
            api_endpoint="/api/results",
            max_calls_per_day=None,
        ),

        # ====== VIP功能 ======
        FeatureType.AI_ITERATION: Feature(
            name="迭代优化",
            type=FeatureType.AI_ITERATION,
            description="AI自动迭代优化策略以满足目标",
            required_role=UserRole.VIP,
            api_endpoint="/api/ai/iterate",
            max_calls_per_day=10,
        ),
        FeatureType.CONSTRAINT_OPTIMIZATION: Feature(
            name="约束优化",
            type=FeatureType.CONSTRAINT_OPTIMIZATION,
            description="根据收益、回撤等目标自动优化",
            required_role=UserRole.VIP,
            api_endpoint="/api/ai/optimize",
            max_calls_per_day=20,
        ),
        FeatureType.ADVANCED_METRICS: Feature(
            name="高级指标",
            type=FeatureType.ADVANCED_METRICS,
            description="13+个高级回测指标",
            required_role=UserRole.VIP,
            api_endpoint="/api/metrics/advanced",
            max_calls_per_day=None,
        ),
        FeatureType.BATCH_GENERATION: Feature(
            name="批量生成",
            type=FeatureType.BATCH_GENERATION,
            description="批量生成多个策略",
            required_role=UserRole.VIP,
            api_endpoint="/api/ai/batch-generate",
            max_calls_per_day=3,
        ),
        FeatureType.EXPORT_STRATEGY: Feature(
            name="导出策略",
            type=FeatureType.EXPORT_STRATEGY,
            description="导出策略代码和配置",
            required_role=UserRole.VIP,
            api_endpoint="/api/export",
            max_calls_per_day=None,
        ),
    }

    @classmethod
    def get_feature(cls, feature_type: FeatureType) -> Optional[Feature]:
        """获取功能信息"""
        return cls.FEATURES.get(feature_type)

    @classmethod
    def get_user_features(cls, role: UserRole) -> List[Feature]:
        """获取用户可用的功能"""
        return [
            feature for feature in cls.FEATURES.values()
            if cls._has_permission(role, feature.required_role)
        ]

    @classmethod
    def _has_permission(cls, user_role: UserRole, required_role: UserRole) -> bool:
        """检查用户是否有权限"""
        role_hierarchy = {
            UserRole.GUEST: 0,
            UserRole.USER: 1,
            UserRole.VIP: 2,
            UserRole.ADMIN: 3,
        }
        return role_hierarchy.get(user_role, 0) >= role_hierarchy.get(required_role, 0)

    @classmethod
    def has_feature(cls, user_role: UserRole, feature_type: FeatureType) -> bool:
        """用户是否有该功能"""
        feature = cls.get_feature(feature_type)
        if not feature:
            return False
        return cls._has_permission(user_role, feature.required_role)


@dataclass
class UserProfile:
    """用户档案"""
    user_id: str
    username: str
    role: UserRole
    email: str
    created_at: datetime
    vip_until: Optional[datetime] = None  # VIP过期时间
    is_active: bool = True

    def is_vip(self) -> bool:
        """检查是否为有效的VIP"""
        if self.role != UserRole.VIP:
            return False
        if self.vip_until is None:
            return True
        return datetime.now() < self.vip_until

    def get_effective_role(self) -> UserRole:
        """获取有效的角色"""
        if self.role == UserRole.VIP and not self.is_vip():
            return UserRole.USER
        return self.role


class CallLimiter:
    """API调用限制器"""

    def __init__(self):
        self.calls_today = {}  # {user_id: {feature_type: call_count}}
        self.last_reset = datetime.now()

    def check_and_increment(
        self,
        user_id: str,
        feature_type: FeatureType,
    ) -> tuple[bool, Optional[str]]:
        """
        检查并增加调用计数

        Returns:
            (是否允许, 错误信息)
        """
        self._reset_if_needed()

        feature = FeatureManager.get_feature(feature_type)
        if not feature or feature.max_calls_per_day is None:
            return True, None

        if user_id not in self.calls_today:
            self.calls_today[user_id] = {}

        current_count = self.calls_today[user_id].get(feature_type, 0)

        if current_count >= feature.max_calls_per_day:
            return False, f"今天已达调用上限 ({feature.max_calls_per_day} 次)"

        self.calls_today[user_id][feature_type] = current_count + 1
        return True, None

    def get_remaining_calls(self, user_id: str, feature_type: FeatureType) -> Optional[int]:
        """获取剩余调用次数"""
        self._reset_if_needed()

        feature = FeatureManager.get_feature(feature_type)
        if not feature or feature.max_calls_per_day is None:
            return None

        if user_id not in self.calls_today:
            return feature.max_calls_per_day

        current_count = self.calls_today[user_id].get(feature_type, 0)
        return max(0, feature.max_calls_per_day - current_count)

    def _reset_if_needed(self):
        """每天重置调用计数"""
        now = datetime.now()
        if now.date() != self.last_reset.date():
            self.calls_today = {}
            self.last_reset = now


# 全局实例
_call_limiter = CallLimiter()


def get_call_limiter() -> CallLimiter:
    """获取全局调用限制器"""
    return _call_limiter
