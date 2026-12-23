"""orders-api: a small order service instrumented for Prometheus.

Names, ports and metrics are fixed by docs/CONTRACT.md.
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

STATIC_DIR = Path(__file__).resolve().parent / "static"
app = Flask(__name__, static_folder=str(STATIC_DIR), static_url_path="/static")

APP_VERSION = os.getenv("APP_VERSION", "dev")
POD_NAME = os.getenv("POD_NAME", "local")
PRODUCTS = ["book", "laptop", "phone", "headphones", "keyboard"]
# In the cluster: http://prometheus.monitoring.svc.cluster.local:9090 (from the ConfigMap).
# Unset (e.g. `python app.py` on a laptop): the console simply hides the live metrics.
PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "").rstrip("/")
STARTED_AT = time.time()

# ---------- Prometheus metrics (names fixed by docs/CONTRACT.md) ----------
REQUESTS = Counter("http_requests_total", "Total HTTP requests",
                   ["method", "endpoint", "status"])
LATENCY = Histogram("http_request_duration_seconds", "HTTP request latency",
                    ["endpoint"],
                    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5))
IN_PROGRESS = Gauge("http_requests_in_progress", "Requests currently being served")
ORDERS_CREATED = Counter("orders_created_total", "Orders created", ["product"])
ORDERS_IN_STORE = Gauge("orders_in_store", "Orders currently held in memory")
APP_INFO = Gauge("app_info", "Static build information", ["version"])
APP_INFO.labels(version=APP_VERSION).set(1)

# ---------- in-memory state ----------
_orders = []
_lock = threading.Lock()
_orders_by_product = {p: 0 for p in PRODUCTS}
state = {"healthy": True, "ready": True,
         "error_rate": float(os.getenv("ERROR_RATE", "0.0"))}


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


@app.get("/api/orders")
def list_orders():
    with _lock:
        return jsonify(count=len(_orders), orders=_orders[-20:])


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
    time.sleep(random.uniform(0.005, 0.05))   # simulate DB write latency
    with _lock:
        order = {"id": len(_orders) + 1, "product": product,
                 "quantity": quantity, "served_by": POD_NAME}
        _orders.append(order)
        _orders_by_product[product] += quantity
        ORDERS_IN_STORE.set(len(_orders))
    ORDERS_CREATED.labels(product=product).inc()
    return jsonify(order), 201


@app.get("/api/slow")
def slow():
    delay = random.uniform(0.3, 2.0)
    time.sleep(delay)
    return jsonify(slept_seconds=round(delay, 3))


@app.get("/api/stats")
def stats():
    """State of the pod that answered (each replica has its own in-memory store)."""
    with _lock:
        count = len(_orders)
        by_product = dict(_orders_by_product)
    return jsonify(pod=POD_NAME, version=APP_VERSION,
                   uptime_seconds=round(time.time() - STARTED_AT),
                   healthy=state["healthy"], ready=state["ready"],
                   error_rate=state["error_rate"], orders=count,
                   units_by_product=by_product)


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
}
_RANGE_QUERIES = {
    "request_rate": 'orders_api:http_requests:rate1m',
    "error_ratio": 'orders_api:http_errors:ratio1m',
    "pod_rate": 'sum by (pod) (rate(http_requests_total{app="orders-api",endpoint!~"/health|/ready"}[1m]))',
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
