"""力量训练记录管理器 — 记录健身房训练数据.

存储在 data/strength_records.json, 所有设备共享同一份数据.
支持: 动作名称、训练部位、组数、次数、重量、自动训练量计算.
"""

import json
import os
import time
from datetime import datetime, timedelta


STRENGTH_CATEGORIES = {"胸", "背", "腿", "核心", "肩", "臂"}


class StrengthManager:
    """管理力量训练记录的增删改查."""

    def __init__(self, data_file=None):
        if data_file is None:
            base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            data_file = os.path.join(base, "data", "strength_records.json")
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
            r.setdefault("total_volume", 0)
            r.setdefault("category", "核心")
            r.setdefault("notes", "")
        return self._records

    def _save(self):
        """保存记录到文件."""
        os.makedirs(os.path.dirname(self.data_file), exist_ok=True)
        with open(self.data_file, "w", encoding="utf-8") as f:
            json.dump(self._records, f, ensure_ascii=False, indent=2)

    @staticmethod
    def _calc_volume(sets, reps, weight_kg):
        """计算训练量 = 组数 * 次数 * 重量."""
        s = sets or 0
        r = reps or 0
        w = weight_kg or 0
        return round(s * r * w, 1)

    def list_all(self, filter_type="all"):
        """返回记录列表, 按日期倒序排列.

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

    def create(self, date, category, exercise_name, sets, reps,
               weight_kg, notes=""):
        """创建新力量训练记录, 自动计算训练量."""
        now = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
        if category not in STRENGTH_CATEGORIES:
            category = "核心"
        volume = self._calc_volume(sets, reps, weight_kg)
        record = {
            "id": f"str_{int(time.time() * 1000)}",
            "date": date,
            "category": category,
            "exercise_name": exercise_name or "",
            "sets": sets or 0,
            "reps": reps or 0,
            "weight_kg": round(weight_kg, 1) if weight_kg else 0,
            "total_volume": volume,
            "notes": notes or "",
            "createdAt": now,
            "updatedAt": now,
        }
        self._load().append(record)
        self._save()
        return record

    def update(self, record_id, **kwargs):
        """更新力量训练记录, 重新计算训练量."""
        records = self._load()
        for r in records:
            if r["id"] == record_id:
                for k, v in kwargs.items():
                    if k in r:
                        r[k] = v
                r["total_volume"] = self._calc_volume(
                    r.get("sets", 0),
                    r.get("reps", 0),
                    r.get("weight_kg", 0),
                )
                r["updatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
                self._save()
                return r
        return None

    def delete(self, record_id):
        """删除力量训练记录."""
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
                "total_sessions": 0,
                "total_volume_kg": 0,
                "by_category": {},
                "avg_volume_per_session": 0,
            }

        total_volume = sum(r.get("total_volume", 0) for r in records)
        by_category = {}
        for r in records:
            cat = r.get("category", "核心")
            by_category[cat] = by_category.get(cat, 0) + 1

        return {
            "total_sessions": len(records),
            "total_volume_kg": round(total_volume, 1),
            "by_category": by_category,
            "avg_volume_per_session": round(total_volume / len(records), 1) if records else 0,
        }

    def get_category_chart(self):
        """返回各部位训练次数, 供前端柱状图."""
        records = self._load()
        chart = {cat: 0 for cat in STRENGTH_CATEGORIES}
        for r in records:
            cat = r.get("category", "核心")
            if cat in chart:
                chart[cat] += 1
        # 按次数降序返回
        return sorted(chart.items(), key=lambda x: x[1], reverse=True)
