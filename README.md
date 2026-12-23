# DevOps Monitoring Platform

An order service on Kubernetes with a Redis database, monitored with Prometheus and Grafana, operated from its own web console, and deployed with one Ansible command. CI runs the tests and checks on every push.

```text
browser ──▶ orders-api (2+ pods, NodePort 30080) ──▶ Redis (PVC) + redis_exporter
               │  /metrics          │ console: /api/insights ──▶ Prometheus
               │                    │          /api/cluster  ──▶ Kubernetes API (namespaced Role)
loadgen ───────┘        Prometheus ◀── node-exporter, kube-state-metrics, cAdvisor
                             └──▶ alert rules ──▶ Grafana dashboards (NodePort 30030)
```

**Team:** Divyanth (app) · Devika (automation) · Bhavana (monitoring)

**Status:** app, monitoring and the one-command Ansible deploy are done and tested ([docs/test-results.md](docs/test-results.md)). Left: demo rehearsal (see [PLAN.md](PLAN.md)).

## Start here

1. Read [PLAN.md](PLAN.md) and find your name.
2. Check your laptop:
   ```bash
   git clone https://github.com/DevikaaMenon/devops-monitoring-system.git
   cd devops-monitoring-system
   ./scripts/check-env.sh "<your name>" <M1|M2|M3>
   ```
3. Read [CONTRIBUTING.md](CONTRIBUTING.md) (one page) before your first pull request.

## Run it

```bash
./scripts/bootstrap.sh                          # once: installs Ansible and asks for the Vault password
cd ansible
ansible-playbook install.yml -K                 # once: Docker, kubectl, Minikube (log out and in afterwards)
ansible-playbook deploy.yml    # deploys everything and checks it
```

Then open **`http://$(minikube ip):30080` in a browser for the Orders Console**, `:30030` for Grafana and `:30090` for Prometheus.

## The console

Open the app in a browser. `curl` and scripts still get JSON from `GET /`.

| View | What it shows and does |
|---|---|
| **Overview** | Throughput, errors, p95 latency, a 99 % availability SLO with its error budget, replicas and database health; traffic, latency, error and replica charts; alerts; a map of every pod |
| **Cluster** | Deployments with scale controls (orders-api 1–5, loadgen 0–3, redis 0–1), pod cards with CPU, memory, restarts and age, delete per pod, the namespace's Kubernetes events, and a load-balancing sampler |
| **Orders** | Place orders, units sold per product, recent orders with the pod that handled each one. Orders live in Redis, so every replica sees the same list |
| **Chaos** | Kill a pod, break liveness, pull a pod from service, error spike, database outage, traffic surge |

Behind the console: `GET /api/insights` runs a fixed set of Prometheus queries, and `GET /api/cluster` reads the namespace through the app's service account. The Role ([k8s/app/12-rbac.yaml](k8s/app/12-rbac.yaml)) only allows reading pods, events and deployments, deleting pods and changing replica counts in `demo-app`. Like the admin endpoints, these have no login: they are for a local demo cluster.

Scaling from the console is imperative: the next `deploy.yml` sets the declared counts again (scenarios S5–S7).

**Run the console from your laptop against the cluster** (no image rebuild while you work on it):

```bash
kubectl proxy --port=8001 &
kubectl -n demo-app port-forward svc/redis 16379:6379 &
cd app && KUBE_PROXY_URL=http://127.0.0.1:8001 PROMETHEUS_URL=http://$(minikube ip):30090 \
  REDIS_URL=redis://127.0.0.1:16379/0 python app.py        # http://localhost:8000
```

**Grafana theme.** The dashboards share the console's look: a frosted header strip with links between the three dashboards and back to the console, and the console's colours for series and thresholds. [scripts/grafana_theme.py](scripts/grafana_theme.py) writes this into the dashboard JSON from [grafana/theme/](grafana/theme/). Run it after you edit a dashboard. CI runs it with `--check`. The stylesheet sits in an HTML text panel, so Grafana runs with `GF_PANELS_DISABLE_SANITIZE_HTML=true`. Without that setting Grafana removes the `<style>` and the dashboards keep the default look. Turn it off only if people you don't trust can edit dashboards.

```bash
python3 scripts/grafana_theme.py          # after editing anything in grafana/dashboards/ or grafana/theme/
```

Other commands:

```bash
ansible-playbook deploy.yml --tags app -e app_replicas=5   # scale the app
ansible-playbook verify.yml                                # check everything works
ansible-playbook teardown.yml                              # delete the namespaces, keep the cluster
ansible-playbook teardown.yml -e full_teardown=true        # delete the whole cluster
```

## Run only the app

You don't need the full platform to work on the app.

**Locally with Python:**

```bash
cd app
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -v                    # 15 passed
python app.py                # http://localhost:8000 (orders kept in memory without REDIS_URL)
```

**In Docker:**

```bash
docker build -t orders-api:2.0.3 app/
docker run -d --name orders-test -p 8000:8000 orders-api:2.0.3
curl -s localhost:8000/ | jq          # {"pod":"local","service":"orders-api","version":"2.0.3"}
docker rm -f orders-test
```

**On Minikube by hand** (what Ansible's `app_deploy` role does for you):

```bash
minikube image load orders-api:2.0.3
kubectl apply -f k8s/app/
kubectl -n demo-app rollout status deploy/orders-api
curl -s http://$(minikube ip):30080/ | jq
```

## The app

`orders-api` is a Flask order service backed by Redis. All names, ports and metrics are fixed in [docs/CONTRACT.md](docs/CONTRACT.md).

| Endpoint | What it does |
|---|---|
| `GET /` | Version and the pod that answered |
| `GET /api/orders?limit=20` | Newest orders first (from Redis, shared by all pods) |
| `POST /api/orders` | `{"product": "book", "quantity": 1}`. Products: book, laptop, phone, headphones, keyboard |
| `GET /api/slow` | Waits 0.3–2 s (for latency graphs) |
| `GET /health`, `GET /ready` | Liveness and readiness probes |
| `POST /admin/break-liveness` | Makes `/health` fail, so Kubernetes restarts the container |
| `POST /admin/toggle-ready` | Turns readiness off/on, so the pod leaves/rejoins the Service. `{"seconds": 60}` turns it back on by itself |
| `POST /admin/error-rate` | `{"rate": 0.5}` makes half of new orders fail with 500 |
| `GET /metrics` | Prometheus metrics |
| `GET /api/stats` | The answering pod's state, plus order totals and database status |
| `GET /api/insights?minutes=15` | Live numbers and series from Prometheus (fixed queries, used by the console) |
| `GET /api/cluster` | Pods, deployments and events in the namespace |
| `POST /api/cluster/scale` | `{"deployment": "orders-api", "replicas": 3}`, within the limits above |
| `POST /api/cluster/delete-pod` | `{"pod": "<name>"}` |

If Redis is down, orders return 503 but `/ready` stays 200: the pods keep serving the console and the failure shows up in the metrics and the `OrdersDatabaseDown` alert.

The admin endpoints have no authentication. They are for the demo only.

**Releasing a new version:** bump the version in `app/Dockerfile` (`APP_VERSION`), `k8s/app/10-configmap.yaml`, `k8s/app/20-deployment.yaml` and `app_version` in `ansible/group_vars/all/vars.yml`. Never reuse a tag, because Minikube won't reload an image whose tag it already has.

## Failure demos

```bash
./scripts/chaos.sh kill-pod           # pod deleted, a new one replaces it (~13 s)
./scripts/chaos.sh break-liveness     # container restarted, RESTARTS +1 (~16 s)
./scripts/chaos.sh unready            # pod leaves the Service; run again to bring it back
./scripts/chaos.sh error-spike 0.5    # half the orders fail; Kubernetes doesn't notice, monitoring does
./scripts/chaos.sh heal               # error rate back to 0
```

Results are in [docs/scenarios.md](docs/scenarios.md). The full demo script is [docs/demo.md](docs/demo.md).

## URLs

| What | URL |
|---|---|
| App and Orders Console | `http://$(minikube ip):30080` |
| Prometheus | `http://$(minikube ip):30090` |
| Grafana | `http://$(minikube ip):30030` (user `admin`, password in the Ansible Vault) |

If `minikube ip` isn't reachable from your browser, run `minikube service <name> -n <namespace> --url` and keep that terminal open.

## Troubleshooting

| Problem | Fix |
|---|---|
| Pods stuck in `ErrImagePull` / `ImagePullBackOff` | The image isn't inside Minikube: `minikube image load orders-api:2.0.3`, check with `minikube image ls \| grep orders` |
| `CrashLoopBackOff` | `kubectl -n demo-app logs <pod> --previous` |
| Pod `0/1` READY forever | Readiness is failing: `kubectl -n demo-app describe pod <pod>`, look at Events. If you ran `chaos.sh unready`, run it again |
| `OOMKilled` | Raise the memory limit in the Deployment to 192Mi |
| `port is already allocated` on `docker run` | Stop the local `python app.py` (or the old container) first |
| `415 Unsupported Media Type` | Add `-H 'Content-Type: application/json'` to the curl |
| `permission denied ... docker.sock` | Log out and back in after `install.yml` (docker group), or run `newgrp docker` |
| Minikube won't start (not enough CPU/memory) | On 8–14 GB laptops use 2 CPUs / 4096 MB: `-e minikube_cpus=2 -e minikube_memory_mb=4096` |
| Grafana keeps restarting (`OOMKilled`) | Its memory limit must be 1Gi with `GOMEMLIMIT` set (`k8s/monitoring/60-grafana.yaml`); 512Mi is not enough for 13.2.6 |
| Grafana panel shows "No data" | Check the loadgen is running: `kubectl -n demo-app get pods -l app.kubernetes.io/name=loadgen`. Try *Last 5 minutes* |

## Folders

```text
app/                  Flask app, tests, Dockerfile
k8s/app/              app Kubernetes files (k8s/app/optional/ = autoscaler, not applied by default)
k8s/monitoring/       Prometheus, Grafana, exporters
grafana/dashboards/   one dashboard JSON per member
grafana/theme/        stylesheet and header strip shared by the dashboards
ansible/              playbooks and roles
scripts/              check-env, chaos and helper scripts
docs/                 plan, guide, contract, tests, demo
```
