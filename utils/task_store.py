import time
from typing import Dict, Any, Optional

class TaskStore:
    def __init__(self, ttl_seconds: int = 1800):
        self._tasks: Dict[str, Dict[str, Any]] = {}
        self._active_batches: Dict[int, str] = {}
        self._waiting_suggestions: set[int] = set()
        self._ttl = ttl_seconds

    def add_task(self, task_id: str, data: Dict[str, Any]):
        data["created_at"] = time.time()
        self._tasks[task_id] = data
        self._cleanup()

    def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        self._cleanup()
        return self._tasks.get(task_id)

    def remove_task(self, task_id: str):
        if task_id in self._tasks:
            del self._tasks[task_id]

    def set_active_batch(self, user_id: int, batch_id: str):
        self._active_batches[user_id] = batch_id

    def get_active_batch(self, user_id: int) -> Optional[str]:
        batch_id = self._active_batches.get(user_id)
        if not batch_id:
            return None
        if not self.get_task(batch_id):
            del self._active_batches[user_id]
            return None
        return batch_id

    def clear_active_batch(self, user_id: int):
        self._active_batches.pop(user_id, None)

    def set_waiting_suggestion(self, user_id: int, waiting: bool = True):
        if waiting:
            self._waiting_suggestions.add(user_id)
        else:
            self._waiting_suggestions.discard(user_id)

    def is_waiting_suggestion(self, user_id: int) -> bool:
        return user_id in self._waiting_suggestions

    def _cleanup(self):
        now = time.time()
        expired = [tid for tid, d in self._tasks.items() if now - d.get("created_at", 0) > self._ttl]
        for tid in expired:
            del self._tasks[tid]

# Global singleton
task_store = TaskStore()
