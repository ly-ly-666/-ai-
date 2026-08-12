"""训练记录管理器 — 记录实际跑步数据.

存储在 data/training_records.json, 所有设备共享同一份数据.
支持: 距离、时长、自动配速、跑步类型、心率、RPE、感受、天气、备注.
"""

import json
import os
import time
from datetime import datetime, timedelta


RUN_TYPES = {"easy", "tempo", "interval", "long", "race", "recovery", "other"}


class TrainingManager:
    """管理训练记录的增删改查."""

    def __init__(self, data_file=None):
        if data_file is None:
            base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            data_file = os.path.join(base, "data", "training_records.json")
        self.data_file = data_file
        self._records = None

    def _load(self):
        """从文件加载记录, 并向后兼容补齐默认值."""
        if self._records is not None:
            return self._records
        if os.path.exists(self.data_file):
            try:
                with open(self.data_file, "r", encoding="utf-8") as f:
                    self._records = json.load(f)
            except (json.JSONDecodeError, OSError):
                self._records = []
        else:
            self._records = []

        for r in self._records:
            r.setdefault("duration_sec", 0)
            r.setdefault("pace_sec_per_km", 0)
            r.setdefault("run_type", "other")
            r.setdefault("avg_hr", None)
            r.setdefault("rpe", None)
            r.setdefault("feeling", "")
            r.setdefault("weather", "")
            r.setdefault("location", "")
            r.setdefault("notes", "")
        return self._records

    def _save(self):
        """保存记录到文件."""
        os.makedirs(os.path.dirname(self.data_file), exist_ok=True)
        with open(self.data_file, "w", encoding="utf-8") as f:
            json.dump(self._records, f, ensure_ascii=False, indent=2)

    @staticmethod
    def _calc_pace(distance_km, duration_min, duration_sec):
        """计算配速 (秒/公里), distance 为 0 时返回 0."""
        if not distance_km or distance_km <= 0:
            return 0
        total_sec = duration_min * 60 + duration_sec
        if total_sec <= 0:
            return 0
        return round(total_sec / distance_km)

    def list_all(self, filter_type="all"):
        """返回记录列表, 按日期倒序排列 (最新在前).

        filter_type: all | week | month
        """
        records = self._load()
        today = time.strftime("%Y-%m-%d", time.localtime())

        if filter_type == "week":
            today_dt = datetime.strptime(today, "%Y-%m-%d")
            week_start = (today_dt - timedelta(days=today_dt.weekday())).strftime("%Y-%m-%d")
            records = [r for r in records if r.get("date", "") >= week_start]
        elif filter_type == "month":
            month_start = today[:7] + "-01"
            records = [r for r in records if r.get("date", "") >= month_start]

        return sorted(records, key=lambda r: r.get("date", ""), reverse=True)

    def get(self, record_id):
        """获取单条记录."""
        for r in self._load():
            if r["id"] == record_id:
                return r
        return None

    def create(self, date, distance_km, duration_min, duration_sec,
               run_type="easy", avg_hr=None, rpe=None, feeling="",
               weather="", location="", notes="", shoe_id=None,
               shoe_manager=None):
        """创建新训练记录, 自动计算配速.

        如果传入 shoe_id 且 shoe_manager 存在, 自动累加跑鞋里程.
        """
        now = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
        pace = self._calc_pace(distance_km, duration_min, duration_sec)
        if run_type not in RUN_TYPES:
            run_type = "other"
        record = {
            "id": f"rec_{int(time.time() * 1000)}",
            "date": date,
            "distance_km": round(distance_km, 2) if distance_km else 0,
            "duration_min": duration_min or 0,
            "duration_sec": duration_sec or 0,
            "pace_sec_per_km": pace,
            "run_type": run_type,
            "avg_hr": avg_hr,
            "rpe": rpe,
            "feeling": feeling or "",
            "weather": weather or "",
            "location": location or "",
            "notes": notes or "",
            "shoe_id": shoe_id or None,
            "createdAt": now,
            "updatedAt": now,
        }
        self._load().append(record)
        self._save()
        if shoe_id and shoe_manager:
            shoe_manager.add_mileage(shoe_id, distance_km or 0)
        return record

    def update(self, record_id, shoe_manager=None, **kwargs):
        """更新训练记录, 重新计算配速.

        如果 shoe_id 发生变化, 自动调整跑鞋里程:
        - 旧跑鞋: 减去本次距离
        - 新跑鞋: 加上本次距离
        """
        records = self._load()
        old_shoe_id = None
        old_distance = 0
        for r in records:
            if r["id"] == record_id:
                old_shoe_id = r.get("shoe_id")
                old_distance = r.get("distance_km", 0)
                for k, v in kwargs.items():
                    if k in r:
                        r[k] = v
                r["pace_sec_per_km"] = self._calc_pace(
                    r.get("distance_km", 0),
                    r.get("duration_min", 0),
                    r.get("duration_sec", 0),
                )
                r["updatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
                self._save()

                new_shoe_id = r.get("shoe_id")
                new_distance = r.get("distance_km", 0)
                if shoe_manager:
                    if old_shoe_id and old_shoe_id != new_shoe_id:
                        shoe_manager.add_mileage(old_shoe_id, -old_distance)
                    if new_shoe_id and new_shoe_id != old_shoe_id:
                        shoe_manager.add_mileage(new_shoe_id, new_distance)
                return r
        return None

    def delete(self, record_id):
        """删除训练记录."""
        records = self._load()
        before = len(records)
        self._records = [r for r in records if r["id"] != record_id]
        if len(self._records) < before:
            self._save()
            return True
        return False

    def get_stats(self, period="week"):
        """返回统计数据.

        period: week | month | all
        """
        records = self.list_all(period)
        if not records:
            return {
                "total_runs": 0,
                "total_distance_km": 0,
                "avg_pace_sec": 0,
                "avg_hr": 0,
                "total_duration_min": 0,
                "longest_run_km": 0,
                "streak_days": self.get_streak(),
                "by_type": {},
            }

        total_distance = sum(r.get("distance_km", 0) for r in records)
        total_duration = sum(
            r.get("duration_min", 0) * 60 + r.get("duration_sec", 0)
            for r in records
        )
        paces = [r.get("pace_sec_per_km", 0) for r in records if r.get("pace_sec_per_km", 0) > 0]
        hrs = [r.get("avg_hr") for r in records if r.get("avg_hr")]
        by_type = {}
        for r in records:
            t = r.get("run_type", "other")
            by_type[t] = by_type.get(t, 0) + 1

        return {
            "total_runs": len(records),
            "total_distance_km": round(total_distance, 1),
            "avg_pace_sec": round(sum(paces) / len(paces)) if paces else 0,
            "avg_hr": round(sum(hrs) / len(hrs)) if hrs else 0,
            "total_duration_min": round(total_duration / 60),
            "longest_run_km": max(r.get("distance_km", 0) for r in records),
            "streak_days": self.get_streak(),
            "by_type": by_type,
        }

    def get_weekly_chart(self, weeks=4):
        """返回最近N周的跑量数据, 供前端画柱状图."""
        records = self._load()
        today_dt = datetime.strptime(
            time.strftime("%Y-%m-%d", time.localtime()), "%Y-%m-%d"
        )
        chart = []
        for i in range(weeks - 1, -1, -1):
            week_end = today_dt - timedelta(days=i * 7)
            week_start = week_end - timedelta(days=6)
            ws_str = week_start.strftime("%Y-%m-%d")
            we_str = week_end.strftime("%Y-%m-%d")
            week_records = [
                r for r in records
                if ws_str <= r.get("date", "") <= we_str
            ]
            distance = sum(r.get("distance_km", 0) for r in week_records)
            label = f"{week_start.month}/{week_start.day}-{week_end.month}/{week_end.day}"
            chart.append({
                "week_label": label,
                "distance_km": round(distance, 1),
                "runs": len(week_records),
            })
        return chart

    def get_streak(self):
        """计算当前连续训练天数 (从今天往前推)."""
        records = self._load()
        if not records:
            return 0
        dates = set(r.get("date", "") for r in records if r.get("date"))
        today_str = time.strftime("%Y-%m-%d", time.localtime())
        today_dt = datetime.strptime(today_str, "%Y-%m-%d")
        streak = 0
        check_dt = today_dt
        while check_dt.strftime("%Y-%m-%d") in dates:
            streak += 1
            check_dt -= timedelta(days=1)
        return streak
