"""记事本管理器 — 服务器端存储, 支持多设备同步.

存储在 data/notes.json, 所有设备共享同一份数据.
支持待办基本功能: 截止日期(due_date)、优先级(priority)、完成时间(completed_at)、按日期筛选.
"""

import json
import os
import time
from datetime import datetime, timedelta


PRIORITY_ORDER = {"high": 0, "normal": 1, "low": 2}


class NotesManager:
    """管理训练笔记/待办的增删改查."""

    def __init__(self, data_file=None):
        if data_file is None:
            base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            data_file = os.path.join(base, "data", "notes.json")
        self.data_file = data_file
        self._notes = None

    def _load(self):
        """从文件加载笔记, 并向后兼容补齐新字段默认值."""
        if self._notes is not None:
            return self._notes
        if os.path.exists(self.data_file):
            try:
                with open(self.data_file, "r", encoding="utf-8") as f:
                    self._notes = json.load(f)
            except (json.JSONDecodeError, OSError):
                self._notes = []
        else:
            self._notes = []

        # 向后兼容: 给旧数据补默认值 (due_date/priority/completed_at)
        for n in self._notes:
            n.setdefault("due_date", None)
            n.setdefault("priority", "normal")
            n.setdefault("completed_at", None)
        return self._notes

    def _save(self):
        """保存笔记到文件."""
        os.makedirs(os.path.dirname(self.data_file), exist_ok=True)
        with open(self.data_file, "w", encoding="utf-8") as f:
            json.dump(self._notes, f, ensure_ascii=False, indent=2)

    def list_all(self, filter_type="all"):
        """返回笔记列表, 支持筛选, 按规则排序.

        filter_type: all | today | week | done
        排序: 未完成在前 -> 优先级(high<normal<low) -> 到期日期升序(None排最后) -> 更新时间倒序
        """
        notes = self._load()
        today = time.strftime("%Y-%m-%d", time.localtime())

        if filter_type == "today":
            notes = [n for n in notes
                     if n.get("due_date") == today and not n.get("completed")]
        elif filter_type == "week":
            today_dt = datetime.strptime(today, "%Y-%m-%d")
            week_end = (today_dt + timedelta(days=7)).strftime("%Y-%m-%d")
            notes = [n for n in notes
                     if n.get("due_date")
                     and n["due_date"] <= week_end
                     and not n.get("completed")]
        elif filter_type == "done":
            notes = [n for n in notes if n.get("completed")]
        # all: 不筛选

        def sort_key(n):
            done = 1 if n.get("completed") else 0
            pri = PRIORITY_ORDER.get(n.get("priority", "normal"), 1)
            due = n.get("due_date") or "9999-12-31"
            return (done, pri, due, n.get("updatedAt", ""))

        return sorted(notes, key=sort_key)

    def get(self, note_id):
        """获取单个笔记."""
        for note in self._load():
            if note["id"] == note_id:
                return note
        return None

    def create(self, title, content, due_date=None, priority="normal"):
        """创建新待办."""
        now = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
        today = time.strftime("%Y-%m-%d", time.localtime())
        note = {
            "id": f"note_{int(time.time() * 1000)}",
            "title": title,
            "content": content,
            "completed": False,
            "date": today,
            "due_date": due_date if due_date else None,
            "priority": priority or "normal",
            "completed_at": None,
            "createdAt": now,
            "updatedAt": now,
        }
        self._load().append(note)
        self._save()
        return note

    def update(self, note_id, title, content, due_date=None, priority=None):
        """更新待办. due_date 传空串清除, priority 传 None 不变."""
        notes = self._load()
        for note in notes:
            if note["id"] == note_id:
                note["title"] = title
                note["content"] = content
                if due_date is not None:
                    note["due_date"] = due_date if due_date else None
                if priority is not None:
                    note["priority"] = priority or "normal"
                note["updatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
                self._save()
                return note
        return None

    def toggle(self, note_id):
        """切换待办完成状态, 同时记录完成时间."""
        notes = self._load()
        for note in notes:
            if note["id"] == note_id:
                note["completed"] = not note.get("completed", False)
                now = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())
                note["completed_at"] = now if note["completed"] else None
                note["updatedAt"] = now
                self._save()
                return note
        return None

    def delete(self, note_id):
        """删除笔记."""
        notes = self._load()
        before = len(notes)
        self._notes = [n for n in notes if n["id"] != note_id]
        if len(self._notes) < before:
            self._save()
            return True
        return False

    def batch_delete(self, note_ids):
        """批量删除笔记, 返回删除数量."""
        id_set = set(note_ids)
        notes = self._load()
        before = len(notes)
        self._notes = [n for n in notes if n["id"] not in id_set]
        deleted = before - len(self._notes)
        if deleted > 0:
            self._save()
        return deleted
