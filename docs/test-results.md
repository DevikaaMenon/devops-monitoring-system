# Test Results

Test definitions: [testing.md](testing.md). Each person adds the rows they ran, with the date and where it ran.

## Overview (test plan, T9.1)

| ID | Area | Tester | Status |
|---|---|---|---|
| TC-01 | App + unit tests | Devika | ✅ |
| TC-02 | Docker image | Devika | ✅ |
| TC-03 | Pods | Devika | ✅ |
| TC-04 | Service | Devika | ✅ |
| TC-05 | Replicas / load balancing | Devika | ✅ |
| TC-06 | Metrics endpoint | Devika | ✅ |
| TC-07 | Prometheus targets | Divyanth | ⬜ (all targets up in Bhavana's run, see [promql-validation.md](promql-validation.md)) |
| TC-08 | Metric collection | Divyanth | ⬜ (8/8 queries pass in [promql-validation.md](promql-validation.md)) |
| TC-09 | Grafana data source | Divyanth | ⬜ (`verify.yml` checks it: OK) |
| TC-10 | Dashboards | Divyanth | ⬜ (all panels return data via Grafana API; screenshots still needed) |
| TC-11 | Alerts | Divyanth | ⬜ |
| TC-12 | Failure + recovery | Divyanth | ⬜ (Kubernetes side done in [scenarios.md](scenarios.md); monitoring side pending) |
| TC-13 | Scale up/down | Bhavana | ✅ (S5, S6) |
| TC-13b | Quota | Devika | ✅ (S8) |
| TC-14 | `verify.yml` | Bhavana | ✅ |
| TC-15 | Repeatability / idempotency | Devika (a), Bhavana (b) | ✅ |
| TC-16 | Config change through Ansible | Bhavana | ✅ |

## TC-01 to TC-06: app, Docker, Kubernetes (task T9.2, tested by Devika)

Tested 2026-11-30 on Devika's laptop: Minikube profile `proj31` (4 CPU / 6 GB, Kubernetes v1.37.0), deployed with `ansible-playbook deploy.yml --tags cluster,app`.

| ID | Test | Expected | Actual | Result |
|---|---|---|---|---|
| TC-01 | Unit tests + local run | 6 tests pass; `/`, `/health`, `/ready` return 200 | `pytest`: 6 passed in 0.19 s. Under gunicorn: `/` 200, `/ready` 200, order created 201, unknown product 400 | ✅ Pass |
| TC-02 | Docker image | Builds; < 250 MB; container `healthy`; runs as uid 10001; `/metrics` works | 188 MB; `healthy` after 30 s; `uid=10001(appuser)`; all 6 contract metrics present | ✅ Pass* |
| TC-03 | Pods | Deployment 2/2; pods Running 1/1; 0 restarts | `orders-api` 2/2, `loadgen` 1/1; all Running, 0 restarts | ✅ Pass |
| TC-04 | Service | HTTP 200 on NodePort 30080; 2 endpoints | `GET /` → 200 with pod name; endpoints `10.244.0.4:8000, 10.244.0.5:8000` | ✅ Pass |
| TC-05 | Load balancing | Both pods answer | 20 requests: 8 to one pod, 12 to the other | ✅ Pass |
| TC-06 | Metrics in the cluster | All contract metrics, non-zero with loadgen running | `http_requests_total`, `orders_created_total` (all 5 products), `orders_in_store`, `http_requests_in_progress`, `app_info{version="1.0.0"}` all present and counting | ✅ Pass |

\* On this laptop, `docker build` can't look up `pypi.org` because `/etc/docker/daemon.json` points at campus-only DNS servers. The test build passed the PyPI addresses with `--add-host`. The permanent fix is the `docker_dns` setting in `ansible/host_vars/localhost.yml`, applied by `ansible-playbook install.yml -K`. The Dockerfile itself is fine.

**Ansible idempotency (extra):** `deploy.yml --tags cluster` second run `changed=0`; `deploy.yml --tags app` second run `changed=0`.

## TC-13b: resource governance (scenario S8, tested by Devika)

| ID | Test | Expected | Actual | Result |
|---|---|---|---|---|
| TC-13b | Scale to 12 with quota `pods: 10` | Max 10 pods; `exceeded quota` event; `OrdersApiDegraded` fires | 9 app + 1 loadgen = 10; event present; alert firing within 46 s; Ansible restored 2 replicas | ✅ Pass |

## TC-15 (part a): provisioning with Ansible on Devika's laptop

| ID | Test | Expected | Actual | Result |
|---|---|---|---|---|
| TC-15a | `ansible-playbook install.yml -K`, run until stable, then once more | Last run `changed=0, failed=0` | Run 1: inotify limits raised, DNS fixed, Docker restarted. Run 2: fixed DNS list removed. Run 3: `ok=12 changed=0 failed=0 skipped=3` (Docker's apt source already existed, so it was skipped) | ✅ Pass |

After the DNS change: a lookup inside the Minikube node takes 0.04 s (was 8 s), a new image pulls in 4.7 s, and plain `docker build` works without workarounds. Divyanth and Bhavana still need to run `install.yml` on their laptops.

## TC-13, TC-14, TC-16: scaling, verification, config change (task T9.4/T10.2, tested by Bhavana)

Tested 2026-12-01 on Minikube profile `proj31` from Bhavana's own clone.

| ID | Test | Expected | Actual | Result |
|---|---|---|---|---|
| TC-13 | Scale 2 → 5 → 2 | Pods and Prometheus targets follow, no config change; `verify` passes at 5 and at 2 | 5 pods in 19 s, Prometheus already scraping all 5; back to 2 in 12 s, targets 2 within ~30 s; `verify` passed at 5 (see S5–S6 in [scenarios.md](scenarios.md)) | ✅ Pass |
| TC-14 | `ansible-playbook verify.yml` | All checks pass, summary shows URLs and 2 app pods | `ok=9 changed=0 failed=0`; "Targets up: 6 · app pods seen by Prometheus: 2" | ✅ Pass |
| TC-16 | `deploy.yml --tags monitoring -e prometheus_scrape_interval=10s`, then without `-e` | Only the Prometheus config + Deployment change; `/config` shows 10s; revert works | Only `20-prometheus-config` and `30-prometheus` changed (`changed=2`); Prometheus restarted by the config checksum; 15s → 10s → 15s | ✅ Pass |

## TC-15 (part b): full rebuild with one command (tested by Bhavana)

| ID | Test | Expected | Actual | Result |
|---|---|---|---|---|
| TC-15b | `teardown.yml` → `deploy.yml` → `deploy.yml` again | Rebuild works with no manual steps and its checks pass; second run `changed=0` | Teardown removed both namespaces and the cluster-wide permissions. Rebuild: `ok=27 failed=0` in **164 s**, verify "Targets up: 6 · app pods seen by Prometheus: 2". Second run: `ok=26 changed=0 failed=0` | ✅ Pass |
