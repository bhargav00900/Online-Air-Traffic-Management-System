"""Small in-process rate limiter.

Sufficient for a single Render instance and for the offline demo. If the app is
scaled to several instances, move this to a shared store (for example a
PostgreSQL table or Redis).
"""

import threading
import time
from collections import deque

_LOCK = threading.Lock()
_HITS: dict[str, deque] = {}


def hit(key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
    """Record one attempt. Returns (allowed, retry_after_seconds)."""
    now = time.time()
    with _LOCK:
        if len(_HITS) > 5000:  # keep memory bounded
            for stale in [k for k, q in _HITS.items() if not q or now - q[-1] > 3600]:
                _HITS.pop(stale, None)
        queue = _HITS.setdefault(key, deque())
        while queue and now - queue[0] > window_seconds:
            queue.popleft()
        if len(queue) >= limit:
            return False, max(1, int(window_seconds - (now - queue[0])))
        queue.append(now)
        return True, 0


def clear(key: str) -> None:
    with _LOCK:
        _HITS.pop(key, None)
