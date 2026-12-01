# PromQL Validation (T6.7)

Checked 2026-12-01 by Bhavana on Minikube profile `proj31` (Prometheus v3.15.1, 2 app replicas, loadgen running).

| # | Query | Kind | Expected | Result |
|---|---|---|---|---|
| Q1 | `up` | both | every series = 1 | 6 series, all 1 (prometheus, 2 × orders-api, node-exporter, kube-state-metrics, cadvisor) ✅ |
| Q2 | `count(up{app="orders-api"} == 1)` | app | 2 | 2 ✅ |
| Q3 | `sum(rate(http_requests_total{app="orders-api"}[1m])) by (pod)` | app | 2 series, about equal | 2.47 and 2.44 req/s ✅ |
| Q4 | `orders_api:http_errors:ratio1m` | app | about 0 (loadgen only makes 400s) | 0 ✅ (shows "No data" without the `or vector(0)` fix) |
| Q5 | `orders_api:latency_p95:5m` | app | 0.05–1.5 s | 0.049 s ✅ |
| Q6 | `sum(rate(container_cpu_usage_seconds_total{namespace="demo-app",container!=""}[1m])) by (pod)` | infra (cAdvisor) | 3 series | 3 (2 app + loadgen) ✅ |
| Q7 | `kube_deployment_status_replicas_available{namespace="demo-app"}` | infra (KSM) | orders-api 2, loadgen 1 | orders-api 2, loadgen 1 ✅ |
| Q8 | `100 * (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)` | infra (node) | 0–100 % | 32.8 % ✅ |

**Rules:** 3 recording + 4 alerting rules loaded, all health `ok`; all 4 alerts `inactive` in steady state.

**Dashboards (every panel query run through Grafana's API):** Application Overview 13/13, Kubernetes Workloads 12/13, Node & Platform 15/15 return data. The one empty query lists firing alerts, and none were firing.
