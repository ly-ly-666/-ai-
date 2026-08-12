"""跑者档案管理 — 本地 JSON 持久化 + 个性化建议生成."""

import json
import os
from dataclasses import dataclass, asdict, field
from datetime import datetime
from typing import Dict, List, Optional

DEFAULT_PROFILE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data", "runner_profile.json"
)

LEVEL_THRESHOLDS = {
    "初级": {"max_weekly_km": 30, "desc": "跑龄<1年或周跑量<30km"},
    "中级": {"max_weekly_km": 60, "desc": "跑龄1-3年或周跑量30-60km"},
    "高级": {"max_weekly_km": 999, "desc": "跑龄>3年或周跑量>60km"},
}


@dataclass
class RunnerProfile:
    """跑者档案数据模型."""
    level: str = "初级"
    event: str = ""               # 5K/10K/半马/全马
    pb: Dict[str, int] = field(default_factory=dict)  # {"5K": 1200, ...} 秒
    weekly_mileage: float = 0     # 周跑量(km)
    training_days: int = 3        # 每周训练天数
    longest_run: float = 0        # 最长单次跑距(km)
    goal: str = ""
    goal_event: str = ""
    goal_time: str = ""
    injury_history: List[str] = field(default_factory=list)
    running_years: float = 0
    # 身体数据
    gender: str = ""              # 男/女
    age: int = 0
    height_cm: float = 0
    weight_kg: float = 0
    # 心率数据
    resting_hr: int = 0           # 静息心率
    max_hr: int = 0               # 最大心率
    hr_zone_preference: str = ""  # 心率区间偏好
    updated_at: str = ""


class ProfileManager:
    """档案管理器: 加载/保存/更新/个性化建议."""

    def __init__(self, profile_path=None):
        self.profile_path = profile_path or DEFAULT_PROFILE_PATH
        self._ensure_dir()

    def _ensure_dir(self):
        os.makedirs(os.path.dirname(self.profile_path), exist_ok=True)

    def load(self) -> RunnerProfile:
        """加载档案, 不存在则返回默认档案."""
        if not os.path.exists(self.profile_path):
            return RunnerProfile()
        try:
            with open(self.profile_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            valid_keys = RunnerProfile.__dataclass_fields__
            return RunnerProfile(**{k: v for k, v in data.items() if k in valid_keys})
        except (json.JSONDecodeError, TypeError):
            return RunnerProfile()

    def save(self, profile: RunnerProfile):
        """保存档案到 JSON."""
        self._ensure_dir()
        with open(self.profile_path, "w", encoding="utf-8") as f:
            json.dump(asdict(profile), f, ensure_ascii=False, indent=2)

    def update(self, partial_data: dict) -> RunnerProfile:
        """部分更新档案, 返回更新后的档案."""
        profile = self.load()
        for key, value in partial_data.items():
            if hasattr(profile, key):
                setattr(profile, key, value)
        if "weekly_mileage" in partial_data or "running_years" in partial_data:
            profile.level = self._infer_level(profile)
        profile.updated_at = datetime.now().isoformat()
        self.save(profile)
        return profile

    def _infer_level(self, profile: RunnerProfile) -> str:
        """根据周跑量和跑龄自动推断水平."""
        km = profile.weekly_mileage
        years = profile.running_years
        if km <= 0 and years <= 0:
            return profile.level
        score = km / 10 + years
        if score < 4:
            return "初级"
        elif score < 8:
            return "中级"
        return "高级"

    def get_personalization_context(self, profile: RunnerProfile) -> dict:
        """生成个性化上下文, 供答案合成器使用."""
        bmi = 0
        if profile.height_cm > 0 and profile.weight_kg > 0:
            bmi = round(profile.weight_kg / (profile.height_cm / 100) ** 2, 1)
        return {
            "level": profile.level,
            "level_desc": LEVEL_THRESHOLDS.get(profile.level, {}).get("desc", ""),
            "event": profile.event,
            "weekly_mileage": profile.weekly_mileage,
            "goal": profile.goal,
            "has_injury_history": len(profile.injury_history) > 0,
            "injury_warnings": self._get_injury_warnings(profile),
            "mileage_warning": self._get_mileage_warning(profile),
            "pb_formatted": self._format_pb(profile.pb),
            "bmi": bmi,
            "gender": profile.gender,
            "age": profile.age,
            "resting_hr": profile.resting_hr,
            "max_hr": profile.max_hr,
            "hr_zone_preference": profile.hr_zone_preference,
        }

    def _get_injury_warnings(self, profile: RunnerProfile) -> List[str]:
        """根据伤病史生成警告."""
        warnings = []
        for injury in profile.injury_history:
            if "膝" in injury:
                warnings.append("你有膝关节伤病史, 建议关注跑姿和力量训练, 避免下坡跑过多")
            if "跟腱" in injury:
                warnings.append("你有跟腱伤病史, 建议避免过多的速度训练, 加强小腿力量")
            if "足底" in injury:
                warnings.append("你有足底筋膜炎病史, 建议注意跑鞋选择和足底拉伸")
            if "髂胫束" in injury or "ITB" in injury.upper():
                warnings.append("你有髂胫束伤病史, 建议加强臀部力量和侧向训练")
        return warnings

    def _get_mileage_warning(self, profile: RunnerProfile) -> Optional[str]:
        """周跑量安全检查."""
        if profile.weekly_mileage > 0 and profile.longest_run > 0:
            if profile.longest_run > profile.weekly_mileage * 0.4:
                return "单次最长跑距超过周跑量的40%, 建议适当分散训练负荷"
        if profile.weekly_mileage > 80:
            return "周跑量较高, 请注意恢复和伤病预防"
        return None

    def _format_pb(self, pb: dict) -> dict:
        """将秒数格式化为可读时间."""
        formatted = {}
        for event, seconds in pb.items():
            if seconds and seconds > 0:
                h = seconds // 3600
                m = (seconds % 3600) // 60
                s = seconds % 60
                if h > 0:
                    formatted[event] = f"{h}:{m:02d}:{s:02d}"
                else:
                    formatted[event] = f"{m}:{s:02d}"
        return formatted
