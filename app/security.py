"""Controles simples de segurança em memória.

Em produção com múltiplos workers/containers, substitua por Redis ou outro
armazenamento compartilhado para rate limit e idempotência.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class InMemoryRateLimiter:
    def __init__(self, limit: int, window_seconds: int) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()
        self._max_keys = 10000

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            if key not in self._events and len(self._events) >= self._max_keys:
                # Remove chaves cujas janelas já expiraram para limitar memória.
                stale = [k for k, values in self._events.items() if not values or values[-1] <= cutoff]
                for stale_key in stale:
                    self._events.pop(stale_key, None)
                if len(self._events) >= self._max_keys:
                    return False
            events = self._events[key]
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= self.limit:
                return False
            events.append(now)
            return True


class InMemoryDeduplicator:
    def __init__(self, ttl_seconds: int = 86400, max_items: int = 10000) -> None:
        self.ttl_seconds = ttl_seconds
        self.max_items = max_items
        self._seen: dict[str, float] = {}
        self._lock = threading.Lock()

    def forget(self, message_id: str) -> None:
        with self._lock:
            self._seen.pop(message_id, None)

    def already_seen(self, message_id: str) -> bool:
        now = time.monotonic()
        with self._lock:
            expired = [key for key, expiry in self._seen.items() if expiry <= now]
            for key in expired:
                self._seen.pop(key, None)
            if message_id in self._seen:
                return True
            if len(self._seen) >= self.max_items:
                oldest = min(self._seen, key=self._seen.get)
                self._seen.pop(oldest, None)
            self._seen[message_id] = now + self.ttl_seconds
            return False
