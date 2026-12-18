"""A tiny thread-safe TTL cache with stale-if-error and negative caching.

Why not st.cache_data?  It can't be used safely from worker threads, it can't
serve *stale* data when the upstream is down, and it can't remember failures
(so one LTA outage used to mean one 6-second timeout per simulated leg).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any


class TTLCache:
    def __init__(self, max_items: int = 512):
        self._ok: dict[Any, tuple[float, Any]] = {}
        self._fail: dict[Any, tuple[float, str]] = {}
        self._lock = threading.Lock()
        self._flight: dict[Any, threading.Lock] = {}  # single-flight: one upstream call per key
        self._max = max_items

    def clear(self, key=None) -> None:
        with self._lock:
            if key is None:
                self._ok.clear()
                self._fail.clear()
            else:
                self._ok.pop(key, None)
                self._fail.pop(key, None)

    def _evict(self) -> None:
        if len(self._ok) > self._max:
            oldest = sorted(self._ok.items(), key=lambda kv: kv[1][0])[: self._max // 4]
            for k, _ in oldest:
                self._ok.pop(k, None)
        if len(self._fail) > self._max:
            self._fail.clear()

    def call(
        self,
        key,
        fn: Callable[[], Any],
        ttl: float,
        *,
        stale_ttl: float = 0.0,
        neg_ttl: float = 10.0,
    ):
        """Return (value, meta).  meta = {"stale": bool, "age": seconds}.

        * fresh hit (age <= ttl)            → served from cache
        * recent failure (<= neg_ttl ago)   → don't hammer upstream: serve stale
                                              if acceptable, otherwise raise
        * upstream fails, stale acceptable  → serve stale (age <= ttl + stale_ttl)
        * upstream fails, nothing to serve  → raise (and remember the failure)
        """
        with self._lock:
            flight = self._flight.setdefault(key, threading.Lock())
        # Concurrent callers for the same key wait for the first one instead of all
        # hitting the upstream (e.g. 8 simulated options sharing one bus stop).
        with flight:
            try:
                return self._call(key, fn, ttl, stale_ttl, neg_ttl)
            finally:
                with self._lock:
                    if len(self._flight) > self._max:  # drop only idle locks: nobody is waiting on them
                        self._flight = {k: f for k, f in self._flight.items() if f.locked()}

    def _call(self, key, fn, ttl, stale_ttl, neg_ttl):
        now = time.time()
        with self._lock:
            ok = self._ok.get(key)
            fail = self._fail.get(key)

        def stale_ok():
            return ok is not None and now - ok[0] <= ttl + stale_ttl

        if ok and now - ok[0] <= ttl:
            return ok[1], {"stale": False, "age": now - ok[0]}
        if fail and now - fail[0] <= neg_ttl:
            if stale_ok():
                return ok[1], {"stale": True, "age": now - ok[0]}
            raise RuntimeError(fail[1])
        try:
            val = fn()
        except Exception as e:  # noqa: BLE001 - re-raised below when nothing to serve
            with self._lock:
                self._fail[key] = (time.time(), str(e) or e.__class__.__name__)  # after the call: it may have been slow
            if stale_ok():
                return ok[1], {"stale": True, "age": now - ok[0]}
            raise
        with self._lock:
            self._ok[key] = (time.time(), val)
            self._fail.pop(key, None)
            self._evict()
        return val, {"stale": False, "age": 0.0}
