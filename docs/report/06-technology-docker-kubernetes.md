# 6. Technology Descriptions: Docker and Kubernetes

*Author: Divyanth. Ansible and Grafana: Devika. Prometheus and metric types: Bhavana.*

## 6.1 Docker

**What it is.** Docker packages an application together with everything it needs to run (language runtime, libraries, configuration defaults) into an **image**. A running instance of an image is a **container**. Containers share the host's Linux kernel but get their own filesystem, process list and network, using kernel namespaces and cgroups. This makes them much lighter than virtual machines: they start in about a second and use only a few megabytes of extra memory.

**Key concepts used in this project.**

| Concept | Meaning | Where we use it |
|---|---|---|
| Image | Read-only template built from a `Dockerfile` | `orders-api:1.0.0`, built from `app/Dockerfile` |
| Layer | Each Dockerfile instruction adds a cached layer | Requirements are installed before the code is copied, so a code change rebuilds only the last layers |
| Tag | Version label of an image | Semantic versions (`1.0.0`), never `latest` |
| Base image | The image we build on | `python:3.12-slim` (about 130 MB instead of about 1 GB for the full image) |
| Non-root user | Container process runs without root rights | `USER 10001` |
| `HEALTHCHECK` | Docker probes the container periodically | Calls `/health`. Used with plain `docker run`; Kubernetes uses its own probes instead |
| `.dockerignore` | Files never sent to the build | Virtualenv, tests, caches |

**Why we need it.** The same image runs on all three laptops and inside the cluster, so "it works on my machine" problems disappear. The image is also the unit Kubernetes deploys, scales and replaces.

## 6.2 Kubernetes

**What it is.** Kubernetes is a container **orchestrator**. You describe the *desired state* ("2 copies of this image, each with at most 250 millicores of CPU, reachable on port 30080") in YAML **manifests**. Kubernetes' controllers then keep working to make the actual state match. If a container crashes, it is restarted. If a pod disappears, a new one is created. If you ask for 5 replicas, 3 more are started.

We run it with **Minikube**, which creates a single-node cluster inside a Docker container on the laptop (Kubernetes v1.37.0).

**Objects used in this project.**

| Object | What it does | Our use |
|---|---|---|
| Namespace | Groups and isolates objects | `demo-app` for the app, `monitoring` for Prometheus/Grafana |
| Pod | Smallest unit: one or more containers sharing an IP | One `orders-api` container per pod |
| Deployment | Declares the pod template and replica count; manages rolling updates | `orders-api`, 2 replicas |
| ReplicaSet | Created by the Deployment; keeps exactly N pods running | Replaces a deleted pod in about 13 s (S1) |
| Service | Stable name and virtual IP that load-balances across ready pods | `orders-api`, type NodePort, port 80 → 8000, NodePort 30080 |
| Endpoints / EndpointSlice | The list of pod IPs behind a Service | Only *ready* pods are listed (S3) |
| ConfigMap | Configuration kept outside the image | `APP_VERSION`, `ERROR_RATE` as environment variables |
| Liveness probe | "Is the process healthy?" Failure → container restarted | `GET /health` every 5 s, 3 failures allowed |
| Readiness probe | "Should it get traffic?" Failure → removed from the Service | `GET /ready` every 5 s, 2 failures allowed |
| Requests / limits | Guaranteed and maximum CPU/memory | Request 50m / 64Mi, limit 250m / 128Mi |
| LimitRange / ResourceQuota | Defaults and caps per namespace | Max 10 pods in `demo-app` (Devika, T5.6) |
| HorizontalPodAutoscaler | Changes the replica count from observed CPU | Optional: 2–6 replicas at 60 % CPU (T5.7) |

**How a request reaches a pod.** A browser calls `http://<minikube-ip>:30080`. kube-proxy on the node forwards it to the Service's virtual IP, which picks one of the *ready* pod IPs. In our test, 20 requests were split 13/7 between the two pods. When a pod becomes unready, it is removed from this list within seconds, but it is not restarted.

**Why we need it.** Kubernetes gives us self-healing (restarts and replacement), scaling with one number, zero-downtime rolling updates and resource isolation. Through its API it also tells Prometheus where every pod is, which is how monitoring keeps up with pods that come and go (Section 7.5).

## 6.3 How Docker and Kubernetes fit together here

```text
app/ source ──docker build──▶ orders-api:1.0.0 ──minikube image load──▶ Minikube node image store
                                                                           │
k8s/app/*.yaml ──kubectl apply / Ansible app_deploy──▶ Deployment ──▶ ReplicaSet ──▶ 2 Pods ◀── Service :30080
```

The image is loaded straight into Minikube instead of being pushed to a registry. The Deployment therefore uses `imagePullPolicy: IfNotPresent` and a unique tag for every version, because Kubernetes never re-pulls a tag it already has.
