"""Limits how many questions /api/ask accepts, because each one is a paid Claude call.

Counts are kept in memory, so they start over when the server restarts (Render's free tier
restarts after it sleeps). The monthly spending limit in the Claude Console is the real cap.
"""
import time
from collections import deque
from threading import Lock


class QuestionLimit:
    def __init__(self, per_minute: int, per_day: int):
        self.per_minute, self.per_day = per_minute, per_day
        self._recent: dict[str, deque] = {}
        self._all: deque = deque()
        self._lock = Lock()

    def refusal(self, person: str) -> str | None:
        """None and count the question, or the message to show when a limit is reached."""
        with self._lock:
            now = time.monotonic()
            while self._all and now - self._all[0] >= 86400:
                self._all.popleft()
            for key in [k for k, times in self._recent.items() if now - times[-1] >= 60]:
                del self._recent[key]
            mine = self._recent.get(person, deque())
            while mine and now - mine[0] >= 60:
                mine.popleft()
            if len(self._all) >= self.per_day:
                return "The daily question limit has been reached. Please try again tomorrow."
            if len(mine) >= self.per_minute:
                return "Too many questions at once. Please wait a minute and try again."
            mine.append(now)
            self._recent[person] = mine
            self._all.append(now)
            return None
