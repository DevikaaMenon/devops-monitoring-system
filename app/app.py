"""orders-api: a small order service instrumented for Prometheus.

Names, ports and metrics are fixed by docs/CONTRACT.md.
"""
import os
import random
import threading
import time

from flask import Flask, Response, g, jsonify, request
from prometheus_client import (CONTENT_TYPE_LATEST, Counter, Gauge, Histogram,
                               generate_latest)

app = Flask(__name__)

APP_VERSION = os.getenv("APP_VERSION", "dev")
POD_NAME = os.getenv("POD_NAME", "local")
PRODUCTS = ["book", "laptop", "phone", "headphones", "keyboard"]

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
    return jsonify(service="orders-api", version=APP_VERSION, pod=POD_NAME)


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
        ORDERS_IN_STORE.set(len(_orders))
    ORDERS_CREATED.labels(product=product).inc()
    return jsonify(order), 201


@app.get("/api/slow")
def slow():
    delay = random.uniform(0.3, 2.0)
    time.sleep(delay)
    return jsonify(slept_seconds=round(delay, 3))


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
    return jsonify(message="liveness will now fail; kubelet should restart this container"), 202


@app.post("/admin/toggle-ready")
def toggle_ready():
    state["ready"] = not state["ready"]
    return jsonify(ready=state["ready"])


@app.post("/admin/error-rate")
def set_error_rate():
    try:
        rate = float((request.get_json(silent=True) or {}).get("rate", 0.0))
    except (TypeError, ValueError):
        return jsonify(error="rate must be a number between 0 and 1"), 400
    state["error_rate"] = max(0.0, min(rate, 1.0))
    return jsonify(error_rate=state["error_rate"])


# ---------- metrics ----------
@app.get("/metrics")
def metrics():
    return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000)
