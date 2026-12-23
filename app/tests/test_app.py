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
