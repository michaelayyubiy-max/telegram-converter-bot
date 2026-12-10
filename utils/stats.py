import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Dict, Any
from config import BASE_DIR

UZ_TZ = timezone(timedelta(hours=5))
STATS_FILE = BASE_DIR / "temp" / "stats.json"


def _today() -> str:
    return datetime.now(UZ_TZ).strftime("%Y-%m-%d")


class StatsStore:
    def __init__(self, path: Path = STATS_FILE):
        self._path = path
        self._data: Dict[str, Any] = {
            "users": {},
            "daily_active": {},
            "total_conversions": 0,
            "daily_conversions": {},
        }
        self._load()

    def _load(self):
        try:
            if self._path.exists():
                with open(self._path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    self._data.update(loaded)
        except Exception:
            pass

    def _save(self):
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with open(self._path, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False)
        except Exception:
            pass

    def record_user(self, user_id: int, full_name: str = "", username: str = "") -> bool:
        """Records user activity. Returns True if user is new."""
        uid = str(user_id)
        today = _today()
        is_new = uid not in self._data["users"]

        if is_new:
            self._data["users"][uid] = {
                "name": full_name,
                "username": username or "",
                "first_seen": today,
                "last_seen": today,
            }
        else:
            self._data["users"][uid]["last_seen"] = today
            if full_name:
                self._data["users"][uid]["name"] = full_name
            if username:
                self._data["users"][uid]["username"] = username

        active_list = self._data["daily_active"].setdefault(today, [])
        if uid not in active_list:
            active_list.append(uid)

        self._save()
        return is_new

    def record_conversion(self, user_id: int):
        today = _today()
        self._data["total_conversions"] = self._data.get("total_conversions", 0) + 1
        dc = self._data.setdefault("daily_conversions", {})
        dc[today] = dc.get(today, 0) + 1

        uid = str(user_id)
        active_list = self._data["daily_active"].setdefault(today, [])
        if uid not in active_list:
            active_list.append(uid)

        self._save()

    def get_stats(self) -> Dict[str, int]:
        today = _today()
        users = self._data.get("users", {})
        new_today = sum(1 for u in users.values() if u.get("first_seen") == today)
        active_today = len(self._data.get("daily_active", {}).get(today, []))
        return {
            "total_users": len(users),
            "new_today": new_today,
            "active_today": active_today,
            "total_conversions": self._data.get("total_conversions", 0),
            "conversions_today": self._data.get("daily_conversions", {}).get(today, 0),
        }


stats_store = StatsStore()
