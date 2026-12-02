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
| TC-07 | Prometheus targets | Divyanth | ✅ |
| TC-08 | Metric collection | Divyanth | ✅ |
| TC-09 | Grafana data source | Divyanth | ✅ |
| TC-10 | Dashboards | Divyanth | ✅ |
| TC-11 | Alerts | Divyanth | ✅ |
| TC-12 | Failure + recovery | Divyanth | ✅ |
| TC-13 | Scale up/down | Bhavana | ✅ (S5, S6) |
| TC-13b | Quota | Devika | ✅ (S8) |
| TC-14 | `verify.yml` | Bhavana | ✅ |
| TC-15 | Repeatability / idempotency | Devika (a), Bhavana (b), Divyanth (b, second laptop) | ✅ (a: `install.yml` on Divyanth's laptop still to run) |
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

After the DNS change: a lookup inside the Minikube node takes 0.04 s (was 8 s), a new image pulls in 4.7 s, and plain `docker build` works without workarounds. Divyanth still needs to run `install.yml` (Bhavana shares Devika's laptop).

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

## TC-07 to TC-12: monitoring, alerts, failures (tasks T9.3, T10.1, tested by Divyanth)

Tested 2026-12-02 on Divyanth's laptop (4 CPUs, 14 GiB): fresh Minikube profile `proj31` (2 CPU / 4 GB, Kubernetes v1.37.0), deployed with `deploy.yml`. The Vault password wasn't on this laptop, so the run used a throwaway Grafana password in a scratch copy of the repo. Screenshots are in [screenshots/](screenshots/); Grafana images for S1–S3 and the "after" images were rendered from Prometheus history for the exact time window of each scenario.

| ID | Test | Expected | Actual | Result | Evidence |
|---|---|---|---|---|---|
| TC-07 | Prometheus targets | 5 jobs, all up; pod labels present | prometheus 1, kubernetes-pods 2, node-exporter 1, kube-state-metrics 1, cadvisor 1: 6/6 up; `pod`, `namespace`, `app` on the app targets | ✅ Pass | `TC-07-targets.png` |
| TC-08 | The 8 queries of T6.7; rules | All return data; Q2 = 2; 3 + 4 rules | 8/8 return data; Q2 = 2; 3 recording + 4 alert rules, all health `ok` | ✅ Pass | `TC-08-rules.png` |
| TC-09 | Grafana data source | Status OK | Health API: `"Successfully queried the Prometheus API."`, `OK` | ✅ Pass | `TC-09-datasource.png` |
| TC-10 | 3 dashboards; survive a Grafana pod delete | Data in every panel; dashboards return | app-overview 13/13, k8s-workloads 12/13, node-platform 15/15 queries (the empty one lists firing alerts; it fills in `TC-12-S2-after.png`); 3 dashboards back after pod delete | ✅ Pass after fix 1 | `TC-10-*.png` |
| TC-11 | `error-spike 0.5`, then `heal` | Inactive → Pending → Firing → resolved | Pending ~41 s, Firing ~99 s, resolved ~52 s after `heal` | ✅ Pass | `TC-11-*.png` |
| TC-12 | S1, S2, S3 (and S4) | Recovery in time, visible on dashboards | See [scenarios.md](scenarios.md) | ✅ Pass | `TC-12-*.png` |

**Problems found and fixed:**

1. **Grafana was OOM-killed when a browser opened it** (256 Mi limit; kernel log "Memory cgroup out of memory", exit 137). 512 Mi still crashed. 1 Gi with `GOMEMLIMIT=640MiB` holds: ~690 MB after 18 page loads plus 4 parallel tabs, 0 OOM kills, 0 restarts. API-only checks did not show this. Devika's file, so needs Devika's review.
2. **Rolling updates dropped requests** (8 of 659 failed going 1.0.0 → 1.0.1). Added a 5 s `preStop` pause: 955 of 955 OK over two updates.
3. `ansible-lint` failed on 3 variable names in `app_deploy` and `yamllint -s` on spacing in two monitoring files. Both are clean now.

Open finding: probe 503s count as errors (see S3 in [scenarios.md](scenarios.md)).

## TC-15 (part b) on a second laptop and T8.2 checks (task T8.6, tested by Divyanth)

| ID | Test | Expected | Actual | Result |
|---|---|---|---|---|
| TC-15b | `deploy.yml` on a profile that never ran the platform, then again | Works with no manual steps; second run `changed=0` | Run 1: `ok=30 changed=12 failed=0` in **6 min 26 s** (image pulls included). Run 2: `ok=26 changed=0 failed=0` in 56 s. With the fixes applied: again `changed=0` | ✅ Pass |
| T8.2 | `--tags app -e app_replicas=4`, then without `-e` | 4 pods, then 2 | 4/4, then 2/2 | ✅ Pass |
| T8.2 | `-e app_version=1.0.1` under continuous traffic | Pods roll with zero downtime | 8 of 659 requests failed before the fix; 955/955 OK after it | ✅ Pass after fix 2 |
| TC-14 | `verify.yml` | All checks pass | `ok=9 changed=0 failed=0`, 6 targets, 2 app pods | ✅ Pass |
