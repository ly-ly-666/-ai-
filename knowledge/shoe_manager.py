"""跑鞋管理器 — 记录跑鞋信息并追踪里程.

存储在 data/shoes.json, 所有设备共享同一份数据.
支持: 跑鞋 CRUD、里程累计、退役状态、到800km预警.
"""

import json
import os
import time


SHOE_TYPES = ["daily", "race", "trail", "recovery"]
RETIRE_MILEAGE = 800  # km


class ShoeManager:
    """管理跑鞋的增删改查."""

    def __init__(self, data_file=None):
        if data_file is None:
            base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            data_file = os.path.join(base, "data", "shoes.json")
        self.data_file = data_file
        self._shoes = None

    def _load(self):
        """从文件加载跑鞋."""
        if self._shoes is not None:
            return self._shoes
        if os.path.exists(self.data_file):
            try:
                with open(self.data_file, "r", encoding="utf-8") as f:
                    self._shoes = json.load(f)
            except (json.JSONDecodeError, OSError):
                self._shoes = []
        else:
            self._shoes = []

        for s in self._shoes:
            s.setdefault("brand", "")
            s.setdefault("model", "")
            s.setdefault("color", "")
            s.setdefault("purchase_date", "")
            s.setdefault("shoe_type", "daily")
            s.setdefault("current_mileage_km", 0)
            s.setdefault("retired", False)
        return self._shoes

    def _save(self):
        """保存跑鞋到文件."""
        os.makedirs(os.path.dirname(self.data_file), exist_ok=True)
        with open(self.data_file, "w", encoding="utf-8") as f:
            json.dump(self._shoes, f, ensure_ascii=False, indent=2)

    def list_all(self):
        """返回跑鞋列表, 未退役的排在前面, 按购买日期倒序."""
        shoes = self._load()
        return sorted(shoes, key=lambda s: (s.get("retired", False), s.get("purchase_date", "")), reverse=True)

    def get(self, shoe_id):
        """获取单双跑鞋."""
        for s in self._load():
            if s["id"] == shoe_id:
                return s
        return None

    def create(self, brand, model, color="", purchase_date="",
               shoe_type="daily", current_mileage_km=0):
        """创建新跑鞋."""
        now = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
        shoe = {
            "id": f"shoe_{int(time.time() * 1000)}",
            "brand": brand or "",
            "model": model or "",
            "color": color or "",
            "purchase_date": purchase_date or "",
            "shoe_type": shoe_type if shoe_type in SHOE_TYPES else "daily",
            "current_mileage_km": round(current_mileage_km, 1) if current_mileage_km else 0,
            "retired": False,
            "createdAt": now,
            "updatedAt": now,
        }
        self._load().append(shoe)
        self._save()
        return shoe

    def update(self, shoe_id, **kwargs):
        """更新跑鞋信息."""
        shoes = self._load()
        for s in shoes:
            if s["id"] == shoe_id:
                for k, v in kwargs.items():
                    if k in s:
                        if k == "current_mileage_km":
                            s[k] = round(v, 1) if v else 0
                        elif k == "shoe_type":
                            s[k] = v if v in SHOE_TYPES else "daily"
                        else:
                            s[k] = v
                s["updatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
                self._save()
                return s
        return None

    def delete(self, shoe_id):
        """删除跑鞋."""
        shoes = self._load()
        before = len(shoes)
        self._shoes = [s for s in shoes if s["id"] != shoe_id]
        if len(self._shoes) < before:
            self._save()
            return True
        return False

    def add_mileage(self, shoe_id, km):
        """为某双跑鞋累加里程 (训练记录关联时调用)."""
        shoe = self.get(shoe_id)
        if not shoe:
            return None
        shoe["current_mileage_km"] = round(shoe.get("current_mileage_km", 0) + (km or 0), 1)
        shoe["updatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
        self._save()
        return shoe

    def get_need_replace(self):
        """返回需要更换的跑鞋 (里程>=800且未退役)."""
        return [s for s in self._load()
                if not s.get("retired") and s.get("current_mileage_km", 0) >= RETIRE_MILEAGE]
