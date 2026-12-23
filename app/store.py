"""Order storage.

In the cluster the orders live in Redis (REDIS_URL), so every replica sees the same
orders and they survive pod restarts. Without REDIS_URL (laptop, unit tests) an
in-memory store is used instead.
"""
import json
import threading
import time

from prometheus_client import Counter, Gauge, Histogram

STORE_UP = Gauge("orders_store_up", "1 if the order store answered its last check, else 0")
STORE_LATENCY = Histogram("orders_store_operation_seconds", "Time spent in the order store",
                          ["operation"],
                          buckets=(0.0005, 0.001, 0.0025, 0.005, 0.01, 0.025, 0.05, 0.1, 0.5))
STORE_ERRORS = Counter("orders_store_errors_total", "Failed order store operations", ["operation"])

RECENT_KEEP = 200     # how many recent orders Redis keeps in its list


class StoreError(Exception):
    """The store could not be reached or answered with an error."""


def _timed(operation):
    def wrap(fn):
        def inner(self, *args, **kwargs):
            start = time.perf_counter()
            try:
                result = fn(self, *args, **kwargs)
            except StoreError:
                STORE_ERRORS.labels(operation).inc()
                STORE_UP.set(0)
                raise
            STORE_LATENCY.labels(operation).observe(time.perf_counter() - start)
            STORE_UP.set(1)
            return result
        return inner
    return wrap


class MemoryStore:
    backend = "memory"

    def __init__(self, products):
        self._orders = []
        self._units = {p: 0 for p in products}
        self._lock = threading.Lock()
        STORE_UP.set(1)

    @_timed("add")
    def add(self, product, quantity, pod):
        with self._lock:
            order = {"id": len(self._orders) + 1, "product": product, "quantity": quantity,
                     "served_by": pod, "created_at": round(time.time(), 3)}
            self._orders.append(order)
            self._units[product] = self._units.get(product, 0) + quantity
            return order, len(self._orders)

    @_timed("recent")
    def recent(self, limit=20):
        with self._lock:
            return list(reversed(self._orders[-limit:])), len(self._orders)

    @_timed("summary")
    def summary(self):
        with self._lock:
            return {"orders": len(self._orders), "units_by_product": dict(self._units)}

    @_timed("ping")
    def ping(self):
        return True


class RedisStore:
    backend = "redis"

    def __init__(self, url, products):
        import redis   # imported here so the in-memory path needs no Redis client
        self._redis = redis
        self._r = redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5,
                                       decode_responses=True, health_check_interval=10)
        self._products = products

    def _call(self, fn):
        try:
            return fn()
        except self._redis.RedisError as exc:
            raise StoreError(str(exc)) from exc

    @_timed("add")
    def add(self, product, quantity, pod):
        def run():
            order_id = self._r.incr("orders:seq")
            order = {"id": order_id, "product": product, "quantity": quantity,
                     "served_by": pod, "created_at": round(time.time(), 3)}
            pipe = self._r.pipeline()
            pipe.lpush("orders:recent", json.dumps(order))
            pipe.ltrim("orders:recent", 0, RECENT_KEEP - 1)
            pipe.hincrby("orders:units", product, quantity)
            pipe.execute()
            return order, order_id
        return self._call(run)

    @_timed("recent")
    def recent(self, limit=20):
        def run():
            pipe = self._r.pipeline()
            pipe.lrange("orders:recent", 0, limit - 1)
            pipe.get("orders:seq")
            items, seq = pipe.execute()
            return [json.loads(i) for i in items], int(seq or 0)
        return self._call(run)

    @_timed("summary")
    def summary(self):
        def run():
            pipe = self._r.pipeline()
            pipe.get("orders:seq")
            pipe.hgetall("orders:units")
            seq, units = pipe.execute()
            return {"orders": int(seq or 0),
                    "units_by_product": {p: int(units.get(p, 0)) for p in self._products}}
        return self._call(run)

    @_timed("ping")
    def ping(self):
        return self._call(self._r.ping)


def make_store(url, products):
    return RedisStore(url, products) if url else MemoryStore(products)
