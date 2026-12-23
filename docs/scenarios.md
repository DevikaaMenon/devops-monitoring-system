# Failure scenarios (T10.1)

Run with `./scripts/chaos.sh <scenario>`. Expected behaviour comes from [guide.md](guide.md#t101-failure-injection-script-and-scenarios).

## Kubernetes side (checked 2026-11-29, Divyanth's laptop, Minikube 2 CPU / 4 GB, 2 replicas)

| ID | Command | Expected | Observed | Time | Pass |
|---|---|---|---|---|---|
| S1 | `chaos.sh kill-pod` | ReplicaSet creates a new pod, READY 1/1 | Pod `…-kctmp` deleted, `…-wdfp5` created and Ready; still 2/2 | 13 s to 2/2 Ready | ✅ (< 30 s) |
| S2 | `chaos.sh break-liveness` | Container restarted after 3 failed probes, same pod name, RESTARTS = 1 | `…-lhjzv` RESTARTS 0 → 1, same pod name | 16 s to restart | ✅ (< 30 s) |
| S3 | `chaos.sh unready` (run twice) | Pod stays Running but READY 0/1 and leaves the Service endpoints; no restart | 0/1 Running, endpoints 2 → 1 IP; second run restored 2 IPs; no extra restart | 12 s out, 3 s back | ✅ |
| S4 | `chaos.sh error-spike 0.5`, then `chaos.sh heal` | Nothing happens in Kubernetes; pods stay Ready | Both pods stayed 1/1 Ready. 40 POSTs through the NodePort: 23 × 201, 17 × 500. After `heal`: 10/10 × 201 | immediate | ✅ |

S4 is the point of the project: Kubernetes thinks everything is fine while users get errors. Only the app metrics show it.

## Monitoring side (checked 2026-12-02, Divyanth's laptop, Minikube profile `proj31`, 2 CPU / 4 GB)

Prometheus sampled about every 5 s during each scenario (scrape interval 15 s), 2 replicas, loadgen on. Times are from the moment the command was run.

| ID | Expected on dashboards / Prometheus | Observed | Time | Pass |
|---|---|---|---|---|
| S1 | *Healthy app targets* 2 → 1 → 2; *Desired vs available* dips; new `pod` line in *Request rate by pod*; `OrdersApiDegraded` may go Pending | Available 2 → 1 → 2; new pod's line appeared. *Healthy targets* showed 2 → **3** → 2, not a dip: the old pod keeps answering scrapes while it shuts down (`preStop` pause). `OrdersApiDegraded` Pending, never Firing | Ready again in ~11 s; metric back to 2 available at ~21 s | ✅ (with the difference noted) |
| S2 | *Container restarts* +1; `PodRestarted` Firing | Restarts 0 → 1; `PodRestarted` **Firing**; healthy targets briefly 1; `ScrapeTargetDown` Pending only | Restart visible at ~31 s, alert at ~36 s | ✅ |
| S3 | That pod's line in *Request rate by pod* drops to ~0; the other pod takes all traffic | 1.64 → 0.40 req/s (the rest is probes), other pod 2.0 → 3.6 req/s; no restart; `OrdersApiDegraded` Firing; all alerts clear after restore | Out of service ~11 s; alert Firing at ~58 s; back ~5 s after restore | ✅ |
| S4 | *Error ratio* ~25 %; 500s in *Requests by status code*; `OrdersApiHighErrorRate` Pending → Firing after 1 min; back to 0 after `heal` | Error ratio ~20–23 %; pods stayed 2/2 Ready, 0 restarts; Pending → **Firing** → resolved; ratio 0 after `heal` | Pending ~41 s, Firing ~99 s; resolved ~52 s after heal, ratio 0 at ~63 s | ✅ |

**Finding (S3):** `/ready` answering 503 is counted in `http_requests_total`, so a pod that is merely not ready raised the 5xx ratio to 5.1 % and put `OrdersApiHighErrorRate` in Pending, although no user saw an error. **Fixed in 1.1.0:** `orders_api:http_errors:ratio1m` now leaves out `/health` and `/ready`.

## Resource governance: S8–S9 (Devika, T10.3)

Checked 2026-11-30 on Devika's laptop: Minikube profile `proj31` (4 CPU / 6 GB), 2 replicas + loadgen, Prometheus from the guide, quota `pods: 10`.

| ID | Command | Expected | Observed | Pass |
|---|---|---|---|---|
| S8 | `kubectl -n demo-app scale deploy/orders-api --replicas=12` | Only 9 app pods (+ loadgen = 10); `exceeded quota` event; desired 12 vs available 9; `OrdersApiDegraded` fires; quota pods 100 % | 9 app pods Running, 10 pods in namespace; event `exceeded quota: demo-app-quota, requested: pods=1`; Prometheus: desired 12 / available 9, quota pods 100 %; `OrdersApiDegraded` **firing** within 46 s | ✅ |
| S8 restore | `ansible-playbook deploy.yml --tags app` | Ansible puts the declared 2 replicas back (drift corrected) | Only `20-deployment.yaml` reported `changed`; back to 2/2 | ✅ |
| S9 | `kubectl -n demo-app run hey --image=williamyeh/hey --restart=Never -- -z 75s -c 30 http://orders-api/api/orders` | CPU vs limit near 100 % (throttled at 250m); node CPU rises | CPU vs limit: 1 % → **100 %** and 83 % for the two pods; node CPU 7.4 % → 12.4 %; 264 req/s, 19 864 × 200, average 113 ms on the client | ✅ |

Since 2.0 the namespace also runs Redis, so S8 now tops out at 8 app pods (8 + loadgen + redis = 10).

**Finding (S9):** the client saw average latency rise from about 10 ms to 113 ms, but the app's own p95 (`orders_api:latency_p95:5m`) did not rise. The histogram only times the Flask handler, not the time a request waits in gunicorn's queue when all 4 threads are busy. CPU throttling is visible in the container metrics, but queueing delay is not. That's worth a line in the limitations, or a fix later (more threads, or measure at the Service/ingress).

## Scaling: S5–S7 (Bhavana, T10.2)

Checked 2026-12-01 on Minikube profile `proj31`, loadgen running, Prometheus scraping every 15 s.

| ID | Command | Expected | Observed | Pass |
|---|---|---|---|---|
| S5 | `ansible-playbook deploy.yml --tags app -e app_replicas=5`, then `verify.yml -e app_replicas=5` | 5 pods; Prometheus finds the 3 new pods **without any config change**; traffic spreads over 5 pods | 5/5 Ready 19 s after the command; Prometheus already scraped all 5 by then; `verify`: "app pods seen by Prometheus: 5", `changed=0`; per-pod rate 1.07–1.47 req/s (was about 2.45 with 2 pods) | ✅ |
| S6 | `ansible-playbook deploy.yml --tags app` (back to `app_replicas: 2`) | 3 pods stop; their series end; targets back to 2 | 2 pods after 12 s; Prometheus target count back to 2 within about 30 s (removed pods are marked stale after a scrape) | ✅ |
| S7 | `kubectl -n demo-app scale deploy/orders-api --replicas=4`, then `ansible-playbook deploy.yml --tags app` | kubectl creates drift; Ansible puts back the declared 2 | 4/4 after kubectl; Ansible changed only `20-deployment.yaml`; back to 2/2 | ✅ |

**Why S5 matters:** nobody edited `prometheus.yml`. The `kubernetes-pods` job asks the Kubernetes API for pods with the `prometheus.io/scrape` annotation, so new replicas are scraped as soon as they're Running. **Why S7 matters:** the declared state lives in Git (`group_vars`), so a manual change is undone by the next Ansible run.

## Console scenarios: S1, S10, S11 (2.0)

Checked 2026-12-23 on Minikube profile `proj31` (4 CPU / 6 GB), release 2.0.1–2.0.2, through the console's API (the same calls its buttons make).

| ID | Action in the console | Expected | Observed | Pass |
|---|---|---|---|---|
| S1 | Chaos → Kill a pod (`POST /api/cluster/delete-pod`) | Deployment replaces the pod | Pod deleted; 2/2 Ready again after 6 s | ✅ |
| S10 | Chaos → Stop Redis (scale `redis` to 0), then Start | Orders fail with 503; pods stay Ready; `OrdersDatabaseDown` fires; no orders lost | `POST /api/orders` → 503, `/ready` 200, console still served; `orders_store_up` 0; `OrdersDatabaseDown` **firing** after ~60 s, `OrdersApiHighErrorRate` pending; after Start, orders accepted again within 3 s; order count 481 → 485 (nothing lost, data on the PVC) | ✅ |
| S11 | Chaos → Traffic surge, load generators 1 → 3 | Throughput rises in steps; user latency stays flat | 3.7 → 10.3 req/s; p95 44 → 43 ms; CPU per pod visible on the Cluster view | ✅ |
| Limits | Scale orders-api to 9 from the API | Refused (max 5 keeps the namespace inside its quota) | `400 orders-api can be scaled from 1 to 5` | ✅ |

**Findings fixed in 2.0.2:**
- Scaling to 0 answered 500 although the scale happened: the API server leaves `replicas` out of the reply when it is 0.
- The headline p95 (`orders_api:latency_p95:5m`, Grafana's percentile panel) rose from 45 ms to 646 ms during S11 although the app was not slower. Probes and the deliberately slow `/api/slow` were included, so a bigger traffic share for `/api/slow` moved the 95th percentile. Both now leave them out; *Latency by endpoint* still shows `/api/slow` on its own.
