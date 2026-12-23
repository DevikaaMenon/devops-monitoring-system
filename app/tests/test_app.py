import pytest

import app as app_module


@pytest.fixture()
def client():
    app_module.state.update(healthy=True, ready=True, error_rate=0.0)
    app_module.app.config["TESTING"] = True
    return app_module.app.test_client()


def metric_value(client, line_prefix):
    for line in client.get("/metrics").get_data(as_text=True).splitlines():
        if line.startswith(line_prefix):
            return float(line.split()[-1])
    return 0.0


def test_health_and_ready(client):
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 200
    client.post("/admin/toggle-ready")
    assert client.get("/ready").status_code == 503
    client.post("/admin/toggle-ready")
    assert client.get("/ready").status_code == 200


def test_create_order_increments_counter(client):
    key = 'orders_created_total{product="book"}'
    before = metric_value(client, key)
    resp = client.post("/api/orders", json={"product": "book", "quantity": 1})
    assert resp.status_code == 201
    assert metric_value(client, key) == before + 1


def test_bad_input_returns_400(client):
    assert client.post("/api/orders", json={"product": "car"}).status_code == 400
    assert client.post("/api/orders", json={"product": "book", "quantity": "two"}).status_code == 400
    assert client.post("/api/orders", json={"product": "book", "quantity": 0}).status_code == 400


def test_error_injection(client):
    client.post("/admin/error-rate", json={"rate": 1})
    assert client.post("/api/orders", json={}).status_code == 500
    client.post("/admin/error-rate", json={"rate": 0})
    assert client.post("/api/orders", json={}).status_code == 201


def test_break_liveness(client):
    assert client.post("/admin/break-liveness").status_code == 202
    assert client.get("/health").status_code == 500


def test_metrics_endpoint_exposes_contract_metrics(client):
    client.get("/")
    body = client.get("/metrics").get_data(as_text=True)
    for name in ["http_requests_total", "http_request_duration_seconds_bucket",
                 "http_requests_in_progress", "orders_created_total",
                 "orders_in_store", "app_info"]:
        assert name in body
    # route template, not the raw URL, and /metrics itself is not counted
    assert 'endpoint="/"' in body
    assert 'endpoint="/metrics"' not in body


def test_root_serves_json_to_clients_and_html_to_browsers(client):
    resp = client.get("/")
    assert resp.is_json and resp.get_json()["service"] == "orders-api"
    resp = client.get("/", headers={"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"})
    assert resp.status_code == 200 and b"<!DOCTYPE html>" in resp.data
    assert client.get("/ui").status_code == 200


def test_stats_reports_this_pod(client):
    client.post("/api/orders", json={"product": "phone", "quantity": 3})
    body = client.get("/api/stats").get_json()
    assert body["pod"] == "local" and body["ready"] and body["orders"] >= 1
    assert body["units_by_product"]["phone"] >= 3


def test_insights_without_prometheus(client, monkeypatch):
    monkeypatch.setattr(app_module, "PROMETHEUS_URL", "")
    assert client.get("/api/insights").get_json()["available"] is False
    monkeypatch.setattr(app_module, "PROMETHEUS_URL", "http://127.0.0.1:9")   # nothing listens
    body = client.get("/api/insights").get_json()
    assert body["available"] is False and "unreachable" in body["reason"]


def test_toggle_ready_restores_itself(client):
    import time
    assert client.post("/admin/toggle-ready", json={"seconds": 1}).get_json()["ready"] is False
    assert client.get("/ready").status_code == 503
    time.sleep(1.3)
    assert client.get("/ready").status_code == 200


def test_orders_are_listed_newest_first(client):
    a = client.post("/api/orders", json={"product": "book"}).get_json()["id"]
    b = client.post("/api/orders", json={"product": "phone"}).get_json()["id"]
    ids = [o["id"] for o in client.get("/api/orders").get_json()["orders"]]
    assert ids.index(b) < ids.index(a)


def test_database_down_returns_503_and_counts_error(client, monkeypatch):
    from store import RedisStore
    monkeypatch.setattr(app_module, "store", RedisStore("redis://127.0.0.1:9/0", app_module.PRODUCTS))
    assert client.post("/api/orders", json={"product": "book"}).status_code == 503
    assert client.get("/api/orders").status_code == 503
    body = client.get("/api/stats").get_json()
    assert body["store"]["up"] is False
    assert metric_value(client, "orders_store_up") == 0
    assert metric_value(client, 'orders_store_errors_total{operation="add"}') >= 1
    assert client.get("/ready").status_code == 200      # readiness does not depend on the database


def test_cluster_endpoints_outside_kubernetes(client):
    assert client.get("/api/cluster").get_json()["available"] is False
    assert client.post("/api/cluster/scale", json={"deployment": "orders-api", "replicas": 3}).status_code == 503
    assert client.post("/api/cluster/delete-pod", json={"pod": "x"}).status_code == 503


def test_scale_limits(client, monkeypatch):
    class FakeKube:
        available = True
        def scale(self, name, replicas):
            return replicas
    monkeypatch.setattr(app_module, "kube", FakeKube())
    assert client.post("/api/cluster/scale", json={"deployment": "orders-api", "replicas": 3}).status_code == 200
    assert client.post("/api/cluster/scale", json={"deployment": "orders-api", "replicas": 9}).status_code == 400
    assert client.post("/api/cluster/scale", json={"deployment": "prometheus", "replicas": 1}).status_code == 400
    assert client.post("/api/cluster/scale", json={"deployment": "redis", "replicas": "x"}).status_code == 400


def test_console_assets_are_served(client):
    assert client.get("/static/console.js").status_code == 200
    assert client.get("/static/console.css").status_code == 200


def test_kube_scale_to_zero_reply_without_replicas(monkeypatch):
    # The API server omits "replicas" from the Scale reply when it is 0.
    from kube import Kube
    k = Kube(sa_dir="/nonexistent")
    monkeypatch.setattr(k, "_request", lambda *a, **kw: {"spec": {}})
    assert k.scale("redis", 0) == 0
