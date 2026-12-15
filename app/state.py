"""Shared transient state (login lockouts, rate limits) that must work across processes/replicas.

Backends, all fixed-window counters with the same interface:
  RedisStore   - production choice when REDIS_URL is set; falls back to the DB if Redis is down
  DbStore      - default when no Redis: counters live in the shared database (works for SQLite
                 files and PostgreSQL, so several workers/containers agree)
  MemoryStore  - single process only (unit tests, STATE_BACKEND=memory)
"""
import logging
import random
import threading
import time

log = logging.getLogger("pulsemex.state")


class MemoryStore:
    name = "memory"

    def __init__(self):
        self._d, self._lock = {}, threading.Lock()

    def incr(self, key: str, ttl: int) -> int:
        now = time.time()
        with self._lock:
            n, exp = self._d.get(key, (0, 0.0))
            if exp <= now:
                n, exp = 0, now + ttl
            n += 1
            self._d[key] = (n, exp)
            return n

    def get(self, key: str) -> int:
        n, exp = self._d.get(key, (0, 0.0))
        return n if exp > time.time() else 0

    def delete(self, key: str) -> None:
        with self._lock:
            self._d.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._d.clear()

    def ping(self) -> bool:
        return True


MEMORY = MemoryStore()


class DbStore:
    name = "db"

    def __init__(self, db):
        self.db = db

    def incr(self, key: str, ttl: int) -> int:
        now = int(time.time())
        exp = now + ttl
        with self.db.tx() as c:
            c.execute("""INSERT INTO rate_counters(key,hits,expires_at) VALUES (?,1,?)
                         ON CONFLICT(key) DO UPDATE SET
                           hits = CASE WHEN rate_counters.expires_at <= ? THEN 1 ELSE rate_counters.hits + 1 END,
                           expires_at = CASE WHEN rate_counters.expires_at <= ? THEN ? ELSE rate_counters.expires_at END""",
                      (key, exp, now, now, exp))
            n = c.execute("SELECT hits FROM rate_counters WHERE key=?", (key,)).fetchone()["hits"]
            if random.random() < 0.01:                       # opportunistic cleanup
                c.execute("DELETE FROM rate_counters WHERE expires_at <= ?", (now,))
        return n

    def get(self, key: str) -> int:
        r = self.db.one("SELECT hits FROM rate_counters WHERE key=? AND expires_at > ?", (key, int(time.time())))
        return r["hits"] if r else 0

    def delete(self, key: str) -> None:
        with self.db.tx() as c:
            c.execute("DELETE FROM rate_counters WHERE key=?", (key,))

    def ping(self) -> bool:
        return self.db.ping()


class RedisStore:
    name = "redis"

    def __init__(self, url=None, client=None, fallback=None, prefix="pulsemex:"):
        if client is None:
            import redis  # pip install redis
            client = redis.Redis.from_url(url, socket_timeout=2, socket_connect_timeout=2, decode_responses=True)
        self.r, self.fallback, self.prefix = client, fallback, prefix

    def _do(self, op, *args):
        try:
            return getattr(self, "_" + op)(*args)
        except Exception as e:
            if self.fallback is None:
                raise
            log.warning("Redis unavailable (%s); using database counters", e)
            return getattr(self.fallback, op)(*args)

    def _incr(self, key, ttl):
        pipe = self.r.pipeline(transaction=True)
        pipe.set(self.prefix + key, 0, ex=ttl, nx=True)     # start the window once
        pipe.incr(self.prefix + key)
        return int(pipe.execute()[-1])

    def _get(self, key):
        v = self.r.get(self.prefix + key)
        return int(v) if v else 0

    def _delete(self, key):
        self.r.delete(self.prefix + key)

    def _ping(self):
        return bool(self.r.ping())

    def incr(self, key, ttl): return self._do("incr", key, ttl)
    def get(self, key): return self._do("get", key)
    def delete(self, key): self._do("delete", key)
    def ping(self): return self._do("ping")


_redis_cache: dict = {}


def get_store(db, settings):
    backend = settings.state_backend
    if backend == "memory":
        return MEMORY
    if backend == "redis" or (backend == "auto" and settings.redis_url):
        if settings.redis_url not in _redis_cache:
            _redis_cache[settings.redis_url] = RedisStore(url=settings.redis_url)
        base = _redis_cache[settings.redis_url]
        return RedisStore(client=base.r, fallback=DbStore(db))
    return DbStore(db)
