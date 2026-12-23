"""orders-api: an order service instrumented for Prometheus, with a web console.

Names, ports and metrics are fixed by docs/CONTRACT.md. Orders live in Redis
(store.py); the console's cluster view talks to the Kubernetes API (kube.py).
"""
import json
import os
import random
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from flask import Flask, Response, g, jsonify, request, send_from_directory
from prometheus_client import (CONTENT_TYPE_LATEST, Counter, Gauge, Histogram,
                               generate_latest)

from kube import Kube, KubeError
from store import StoreError, make_store

STATIC_DIR = Path(__file__).resolve().parent / "static"
app = Flask(__name__, static_folder=str(STATIC_DIR), static_url_path="/static")

APP_VERSION = os.getenv("APP_VERSION", "dev")
POD_NAME = os.getenv("POD_NAME", "local")
PRODUCTS = ["book", "laptop", "phone", "headphones", "keyboard"]
# In the cluster: http://prometheus.monitoring.svc.cluster.local:9090 (from the ConfigMap).
# Unset (e.g. `python app.py` on a laptop): the console simply hides the live metrics.
PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "").rstrip("/")
REDIS_URL = os.getenv("REDIS_URL", "")
STARTED_AT = time.time()
# What the console may change, and how far. The highest values together stay inside
# the namespace quota (10 pods), with room for one extra pod during a rolling update.
SCALABLE = {"orders-api": (1, 5), "loadgen": (0, 3), "redis": (0, 1)}
DELETABLE_APPS = {"orders-api", "loadgen", "redis"}

# ---------- Prometheus metrics (names fixed by docs/CONTRACT.md) ----------
REQUESTS = Counter("http_requests_total", "Total HTTP requests",
                   ["method", "endpoint", "status"])
LATENCY = Histogram("http_request_duration_seconds", "HTTP request latency",
                    ["endpoint"],
                    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5))
IN_PROGRESS = Gauge("http_requests_in_progress", "Requests currently being served")
ORDERS_CREATED = Counter("orders_created_total", "Orders created", ["product"])
ORDERS_IN_STORE = Gauge("orders_in_store", "Orders in the store (shared by all replicas when Redis is used)")
APP_INFO = Gauge("app_info", "Static build information", ["version"])
APP_INFO.labels(version=APP_VERSION).set(1)

# ---------- state ----------
store = make_store(REDIS_URL, PRODUCTS)
kube = Kube()
state = {"healthy": True, "ready": True,
         "error_rate": float(os.getenv("ERROR_RATE", "0.0"))}


def _watch_store():
    # Keeps orders_store_up current even when no orders arrive.
    while True:
        try:
            store.ping()
        except StoreError:
            pass
        time.sleep(5)


threading.Thread(target=_watch_store, daemon=True, name="store-watch").start()


# ---------- instrumentation middleware ----------
@app.before_request
def _start_timer():
    g.start = time.perf_counter()
    IN_PROGRESS.inc()


@app.after_request
def _record_metrics(response):
    # Route template (e.g. /api/orders), never the raw URL: keeps label cardinality bounded.
    endpoint = request.url_rule.rule if request.url_rule else "unmatched"
    if endpoint != "/metrics":          # don't count Prometheus's own scrapes
        REQUESTS.labels(request.method, endpoint, str(response.status_code)).inc()
        LATENCY.labels(endpoint).observe(time.perf_counter() - g.start)
    return response


@app.teardown_request
def _end_request(_exc):
    # teardown runs even when a handler raises, so the gauge can't drift upwards
    IN_PROGRESS.dec()


# ---------- business endpoints ----------
@app.get("/")
def index():
    # Browsers get the web console; curl, scripts and the contract get JSON as before.
    if request.accept_mimetypes.best_match(["application/json", "text/html"]) == "text/html":
        return send_from_directory(STATIC_DIR, "index.html")
    return jsonify(service="orders-api", version=APP_VERSION, pod=POD_NAME)


@app.get("/ui")
def ui():
    return send_from_directory(STATIC_DIR, "index.html")


def _store_down(exc):
    return jsonify(error="order database unavailable", detail=str(exc)), 503


@app.get("/api/orders")
def list_orders():
    try:
        limit = max(1, min(int(request.args.get("limit", 20)), 100))
    except ValueError:
        limit = 20
    try:
        orders, count = store.recent(limit)
    except StoreError as exc:
        return _store_down(exc)
    ORDERS_IN_STORE.set(count)
    return jsonify(count=count, orders=orders, store=store.backend)


@app.post("/api/orders")
def create_order():
    if random.random() < state["error_rate"]:
        return jsonify(error="simulated failure"), 500
    body = request.get_json(silent=True) or {}
    product = body.get("product", random.choice(PRODUCTS))
    if product not in PRODUCTS:
        return jsonify(error=f"unknown product '{product}'"), 400
    try:
        quantity = int(body.get("quantity", 1))
    except (TypeError, ValueError):
        return jsonify(error="quantity must be an integer"), 400
    if quantity < 1:
        return jsonify(error="quantity must be at least 1"), 400
    if quantity > 99:
        return jsonify(error="quantity must be at most 99"), 400
    time.sleep(random.uniform(0.005, 0.03))   # simulate payment/validation work
    try:
        order, count = store.add(product, quantity, POD_NAME)
    except StoreError as exc:
        return _store_down(exc)
    ORDERS_IN_STORE.set(count)
    ORDERS_CREATED.labels(product=product).inc()
    return jsonify(order), 201


@app.get("/api/slow")
def slow():
    delay = random.uniform(0.3, 2.0)
    time.sleep(delay)
    return jsonify(slept_seconds=round(delay, 3))


@app.get("/api/stats")
def stats():
    """State of the pod that answered, plus the shared order totals."""
    body = {"pod": POD_NAME, "version": APP_VERSION,
            "uptime_seconds": round(time.time() - STARTED_AT),
            "healthy": state["healthy"], "ready": state["ready"],
            "error_rate": state["error_rate"],
            "store": {"backend": store.backend, "up": True}}
    try:
        body.update(store.summary())
    except StoreError as exc:
        body["store"] = {"backend": store.backend, "up": False, "error": str(exc)}
    return jsonify(body)


# ---------- cluster view and controls for the console ----------
def _kube_unavailable():
    return jsonify(available=False, reason="not running in Kubernetes"), 503


@app.get("/api/cluster")
def cluster():
    if not kube.available:
        return jsonify(available=False, reason="not running in Kubernetes")
    try:
        pods, deps, events = (_pool.submit(kube.pods), _pool.submit(kube.deployments),
                              _pool.submit(kube.events))
        return jsonify(available=True, namespace=kube.namespace, pods=pods.result(),
                       deployments=deps.result(), events=events.result(),
                       limits={k: {"min": lo, "max": hi} for k, (lo, hi) in SCALABLE.items()})
    except KubeError as exc:
        return jsonify(available=False, reason=str(exc))


@app.post("/api/cluster/scale")
def cluster_scale():
    if not kube.available:
        return _kube_unavailable()
    body = request.get_json(silent=True) or {}
    name = body.get("deployment")
    if name not in SCALABLE:
        return jsonify(error=f"deployment must be one of {sorted(SCALABLE)}"), 400
    lo, hi = SCALABLE[name]
    try:
        replicas = int(body.get("replicas"))
    except (TypeError, ValueError):
        return jsonify(error="replicas must be an integer"), 400
    if not lo <= replicas <= hi:
        return jsonify(error=f"{name} can be scaled from {lo} to {hi}"), 400
    try:
        return jsonify(deployment=name, replicas=kube.scale(name, replicas), pod=POD_NAME)
    except KubeError as exc:
        return jsonify(error=str(exc)), exc.status if 400 <= exc.status < 600 else 502


@app.post("/api/cluster/delete-pod")
def cluster_delete_pod():
    if not kube.available:
        return _kube_unavailable()
    name = (request.get_json(silent=True) or {}).get("pod", "")
    try:
        pod = next((p for p in kube.pods() if p["name"] == name), None)
        if pod is None or pod["app"] not in DELETABLE_APPS:
            return jsonify(error="no such pod in this namespace"), 404
        kube.delete_pod(name)
    except KubeError as exc:
        return jsonify(error=str(exc)), exc.status if 400 <= exc.status < 600 else 502
    return jsonify(deleted=name, by=POD_NAME), 202


# ---------- live monitoring summary for the web console ----------
# A fixed set of queries, so this is not an open proxy to Prometheus.
_INSTANT_QUERIES = {
    "request_rate": 'orders_api:http_requests:rate1m',
    "error_ratio": 'orders_api:http_errors:ratio1m',
    "latency_p95": 'orders_api:latency_p95:5m',
    "pods_scraped": 'count(up{app="orders-api"} == 1)',
    "replicas_desired": 'sum(kube_deployment_spec_replicas{deployment="orders-api"})',
    "replicas_available": 'sum(kube_deployment_status_replicas_available{deployment="orders-api"})',
    "restarts_15m": 'sum(increase(kube_pod_container_status_restarts_total{namespace="demo-app",container="orders-api"}[15m]))',
    "orders_rate": 'sum(rate(orders_created_total{app="orders-api"}[1m]))',
    # SLO: 99 % of user requests succeed. Availability over the last hour, probes excluded.
    "availability_1h": '1 - ((sum(increase(http_requests_total{app="orders-api",endpoint!~"/health|/ready",status=~"5.."}[1h])) or vector(0))'
                       ' / sum(increase(http_requests_total{app="orders-api",endpoint!~"/health|/ready"}[1h])))',
    "db_up": 'min(orders_store_up{app="orders-api"})',
    "db_latency_p95": 'histogram_quantile(0.95, sum by (le) (rate(orders_store_operation_seconds_bucket{app="orders-api"}[5m])))',
    "db_ops": 'sum(rate(redis_commands_processed_total[1m]))',
    "db_memory": 'max(redis_memory_used_bytes)',
    "db_clients": 'max(redis_connected_clients)',
}
_RANGE_QUERIES = {
    "request_rate": 'orders_api:http_requests:rate1m',
    "error_ratio": 'orders_api:http_errors:ratio1m',
    "pod_rate": 'sum by (pod) (rate(http_requests_total{app="orders-api",endpoint!~"/health|/ready"}[1m]))',
    "latency_p95": 'histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{app="orders-api",endpoint!~"/health|/ready|/api/slow"}[1m])))',
    "replicas": 'sum(kube_deployment_status_replicas_available{deployment="orders-api"})',
    "pod_cpu": 'sum by (pod) (rate(container_cpu_usage_seconds_total{namespace="demo-app",container!=""}[1m]))',
    "pod_memory": 'sum by (pod) (container_memory_working_set_bytes{namespace="demo-app",container!=""})',
}
_pool = ThreadPoolExecutor(max_workers=8)


def _prom(path, params):
    url = f"{PROMETHEUS_URL}{path}?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(url, timeout=3) as resp:   # noqa: S310 (fixed, internal URL)
        body = json.load(resp)
    if body.get("status") != "success":
        raise RuntimeError(body.get("error", "query failed"))
    return body["data"]["result"]


def _scalar(result):
    try:
        value = float(result[0]["value"][1])
    except (IndexError, KeyError, ValueError):
        return None
    return None if value != value else value          # NaN -> None


@app.get("/api/insights")
def insights():
    if not PROMETHEUS_URL:
        return jsonify(available=False, reason="PROMETHEUS_URL is not set")
    try:
        minutes = max(5, min(int(request.args.get("minutes", 15)), 60))
    except ValueError:
        minutes = 15
    end = time.time()
    span = {"start": end - minutes * 60, "end": end, "step": max(15, minutes * 60 // 60)}
    try:
        inst = {k: _pool.submit(_prom, "/api/v1/query", {"query": q})
                for k, q in _INSTANT_QUERIES.items()}
        rng = {k: _pool.submit(_prom, "/api/v1/query_range", {"query": q, **span})
               for k, q in _RANGE_QUERIES.items()}
        alerts = _pool.submit(_prom, "/api/v1/query", {"query": 'ALERTS{alertstate!=""}'})
        now = {k: _scalar(f.result()) for k, f in inst.items()}
        series = {k: [{"labels": r["metric"],
                       "points": [[float(t), float(v)] for t, v in r["values"]]}
                      for r in f.result()] for k, f in rng.items()}
        alert_list = sorted(({"name": a["metric"].get("alertname"),
                              "state": a["metric"].get("alertstate"),
                              "severity": a["metric"].get("severity", "")}
                             for a in alerts.result()),
                            key=lambda a: (a["state"] != "firing", a["name"] or ""))
    except Exception as exc:                             # noqa: BLE001 (report, don't crash)
        return jsonify(available=False, reason=f"Prometheus unreachable: {exc}")
    return jsonify(available=True, minutes=minutes, now=now, series=series,
                   alerts=alert_list)


# ---------- health ----------
@app.get("/health")          # liveness: "is the process OK?"
def health():
    if state["healthy"]:
        return jsonify(status="ok"), 200
    return jsonify(status="broken"), 500


@app.get("/ready")           # readiness: "should I receive traffic?"
def ready():
    if state["ready"]:
        return jsonify(ready=True), 200
    return jsonify(ready=False), 503


# ---------- failure injection (demo only, no auth: see Limitations) ----------
@app.post("/admin/break-liveness")
def break_liveness():
    state["healthy"] = False
    return jsonify(message="liveness will now fail; kubelet should restart this container",
                   pod=POD_NAME), 202


def _restore_ready():
    state["ready"] = True


@app.post("/admin/toggle-ready")
def toggle_ready():
    # Optional {"seconds": N}: when going unready, come back by itself after N s.
    # The web console needs this: once a pod is unready the Service stops routing
    # to it, so a browser can never reach it again to toggle it back.
    state["ready"] = not state["ready"]
    restore_in = None
    if not state["ready"]:
        try:
            restore_in = int((request.get_json(silent=True) or {}).get("seconds", 0))
        except (TypeError, ValueError):
            return jsonify(error="seconds must be an integer"), 400
        if restore_in > 0:
            timer = threading.Timer(min(restore_in, 600), _restore_ready)
            timer.daemon = True
            timer.start()
    return jsonify(ready=state["ready"], pod=POD_NAME, restore_in_seconds=restore_in or None)


@app.post("/admin/error-rate")
def set_error_rate():
    try:
        rate = float((request.get_json(silent=True) or {}).get("rate", 0.0))
    except (TypeError, ValueError):
        return jsonify(error="rate must be a number between 0 and 1"), 400
    state["error_rate"] = max(0.0, min(rate, 1.0))
    return jsonify(error_rate=state["error_rate"], pod=POD_NAME)


# ---------- metrics ----------
@app.get("/metrics")
def metrics():
    return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
