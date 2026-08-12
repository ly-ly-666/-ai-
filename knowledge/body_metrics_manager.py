"""身体指标追踪管理器 — 每日记录体重/静息心率/睡眠/心情.

存储在 data/body_metrics.json, 所有设备共享同一份数据.
支持: 体重趋势、静息心率趋势、恢复分数计算、过度训练预警.
"""

import json
import os
import time
from datetime import datetime, timedelta


class BodyMetricsManager:
    """管理每日身体指标记录的增删改查."""

    def __init__(self, data_file=None):
        if data_file is None:
            base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            data_file = os.path.join(base, "data", "body_metrics.json")
        self.data_file = data_file
        self._records = None

    def _load(self):
        """从文件加载记录."""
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
            r.setdefault("weight_kg", 0)
            r.setdefault("resting_hr", 0)
            r.setdefault("sleep_hours", 0)
            r.setdefault("sleep_quality", 0)
            r.setdefault("mood", "")
            r.setdefault("notes", "")

        return self._records

    def _save(self):
        """保存记录到文件."""
        os.makedirs(os.path.dirname(self.data_file), exist_ok=True)
        with open(self.data_file, "w", encoding="utf-8") as f:
            json.dump(self._records, f, ensure_ascii=False, indent=2)

    def list_all(self, filter_type="all"):
        """返回记录列表, 按日期倒序排列.

        filter_type: all | week | month | recent30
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
        elif filter_type == "recent30":
            today_dt = datetime.strptime(today, "%Y-%m-%d")
            cutoff = (today_dt - timedelta(days=30)).strftime("%Y-%m-%d")
            records = [r for r in records if r.get("date", "") >= cutoff]

        return sorted(records, key=lambda r: r.get("date", ""), reverse=True)

    def get(self, record_id):
        """获取单条记录."""
        for r in self._load():
            if r["id"] == record_id:
                return r
        return None

    def get_by_date(self, date_str):
        """按日期获取记录 (每天最多一条)."""
        for r in self._load():
            if r.get("date") == date_str:
                return r
        return None

    def create(self, date, weight_kg, resting_hr, sleep_hours,
               sleep_quality, mood, notes=""):
        """创建或更新当日身体指标记录.

        如果同一天已有记录, 则更新而非新建.
        """
        existing = self.get_by_date(date)
        if existing:
            return self.update(existing["id"], weight_kg=weight_kg,
                               resting_hr=resting_hr, sleep_hours=sleep_hours,
                               sleep_quality=sleep_quality, mood=mood,
                               notes=notes)

        now = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
        record = {
            "id": f"body_{int(time.time() * 1000)}",
            "date": date,
            "weight_kg": round(weight_kg, 1) if weight_kg else 0,
            "resting_hr": resting_hr or 0,
            "sleep_hours": round(sleep_hours, 1) if sleep_hours else 0,
            "sleep_quality": sleep_quality or 0,
            "mood": mood or "",
            "notes": notes or "",
            "createdAt": now,
            "updatedAt": now,
        }
        self._load().append(record)
        self._save()
        return record

    def update(self, record_id, **kwargs):
        """更新身体指标记录."""
        records = self._load()
        for r in records:
            if r["id"] == record_id:
                for k, v in kwargs.items():
                    if k in r:
                        if k in ("weight_kg", "sleep_hours") and v:
                            r[k] = round(v, 1)
                        else:
                            r[k] = v
                r["updatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
                self._save()
                return r
        return None

    def delete(self, record_id):
        """删除身体指标记录."""
        records = self._load()
        before = len(records)
        self._records = [r for r in records if r["id"] != record_id]
        if len(self._records) < before:
            self._save()
            return True
        return False

    def get_trend(self, metric="weight_kg", days=30):
        """返回最近 N 天某指标的趋势数据, 供前端折线图.

        metric: weight_kg | resting_hr | sleep_hours | sleep_quality
        days: 返回天数
        返回: [{date, value}, ...] 按日期正序
        """
        records = self.list_all("recent30")
        if not records:
            return []

        # 按 date 正序
        records = sorted(records, key=lambda r: r.get("date", ""))

        trend = []
        for r in records:
            val = r.get(metric, 0)
            if val:
                trend.append({"date": r.get("date", ""), "value": val})

        return trend[-days:] if len(trend) > days else trend

    def get_latest(self):
        """返回最近一条记录."""
        records = self.list_all("all")
        if not records:
            return None
        return records[0]

    def get_recovery_score(self):
        """计算恢复分数 (0-100).

        算法:
        - 睡眠质量 (40%): sleep_quality * 0.4
        - 静息心率稳定性 (30%): 与近期均值比较, 偏差越小越好
        - 训练负荷恢复 (30%): 简化 — 基于最近是否有休息
        """
        latest = self.get_latest()
        if not latest:
            return {"score": 0, "level": "无数据", "factors": {}}

        factors = {}
        score = 0

        # 睡眠质量 (40分)
        sq = latest.get("sleep_quality", 0)
        sleep_score = min(sq * 0.4, 40) if sq else 0
        factors["sleep"] = f"睡眠质量{sq}/5 ({round(sleep_score, 0)}分)"
        score += sleep_score

        # 静息心率稳定性 (30分)
        hr = latest.get("resting_hr", 0)
        if hr:
            trend = self.get_trend("resting_hr", 14)
            if len(trend) >= 3:
                avg_hr = sum(t["value"] for t in trend[:-1]) / max(len(trend) - 1, 1)
                diff = abs(hr - avg_hr)
                hr_score = max(0, 30 - diff * 3)
            else:
                hr_score = 20  # 数据不足, 给中等分
            factors["hr"] = f"静息心率{hr}bpm (偏差{round(abs(hr - (sum(t['value'] for t in trend[:-1])/max(len(trend)-1,1)) if len(trend)>=3 else hr), 1)}bpm, {round(hr_score, 0)}分)"
            score += hr_score
        else:
            factors["hr"] = "无心率数据 (0分)"

        # 睡眠时长 (30分) — 用睡眠时长替代训练负荷
        sh = latest.get("sleep_hours", 0)
        if sh:
            if sh >= 7.5:
                sleep_hours_score = 30
            elif sh >= 6:
                sleep_hours_score = 20
            elif sh >= 5:
                sleep_hours_score = 12
            else:
                sleep_hours_score = 5
            factors["sleep_hours"] = f"睡眠{sh}h ({round(sleep_hours_score, 0)}分)"
            score += sleep_hours_score
        else:
            factors["sleep_hours"] = "无睡眠时长 (0分)"

        level = "极佳" if score >= 80 else "良好" if score >= 60 else "一般" if score >= 40 else "疲劳" if score >= 20 else "很差"

        return {
            "score": round(score),
            "level": level,
            "factors": factors,
            "resting_hr": hr,
            "weight_kg": latest.get("weight_kg", 0),
        }

    def get_overtraining_warning(self):
        """检测过度训练: 静息心率连续3天高于基线7+bpm."""
        trend = self.get_trend("resting_hr", 14)
        if len(trend) < 4:
            return {"warning": False, "message": "数据不足, 需至少4天记录"}

        recent = trend[-3:]  # 最近3天
        baseline = trend[:-3]  # 之前作为基线
        if len(baseline) < 1:
            return {"warning": False, "message": "基线数据不足"}

        avg_baseline = sum(t["value"] for t in baseline) / len(baseline)
        elevated = all(t["value"] > avg_baseline + 7 for t in recent)

        if elevated:
            avg_recent = sum(t["value"] for t in recent) / 3
            return {
                "warning": True,
                "message": f"静息心率连续3天高于基线{round(avg_recent - avg_baseline, 1)}bpm, 可能过度训练",
                "baseline": round(avg_baseline, 1),
                "recent_avg": round(avg_recent, 1),
            }

        return {"warning": False, "message": "静息心率正常"}

    def get_stats(self, period="week"):
        """返回统计摘要."""
        records = self.list_all(period)
        if not records:
            return {
                "count": 0,
                "avg_weight": 0,
                "avg_resting_hr": 0,
                "avg_sleep_hours": 0,
                "avg_sleep_quality": 0,
                "recovery": self.get_recovery_score(),
                "overtraining": self.get_overtraining_warning(),
            }

        weights = [r["weight_kg"] for r in records if r.get("weight_kg")]
        hrs = [r["resting_hr"] for r in records if r.get("resting_hr")]
        sleeps = [r["sleep_hours"] for r in records if r.get("sleep_hours")]
        sqs = [r["sleep_quality"] for r in records if r.get("sleep_quality")]

        return {
            "count": len(records),
            "avg_weight": round(sum(weights) / len(weights), 1) if weights else 0,
            "avg_resting_hr": round(sum(hrs) / len(hrs), 1) if hrs else 0,
            "avg_sleep_hours": round(sum(sleeps) / len(sleeps), 1) if sleeps else 0,
            "avg_sleep_quality": round(sum(sqs) / len(sqs), 1) if sqs else 0,
            "recovery": self.get_recovery_score(),
            "overtraining": self.get_overtraining_warning(),
        }
