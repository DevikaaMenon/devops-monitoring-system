# Architecture Diagrams (T11.1)

GitHub draws these automatically. For the report or slides, paste a diagram into [mermaid.live](https://mermaid.live) and export it as PNG or SVG.

## 1. High-level view

```mermaid
flowchart LR
  subgraph laptop["Laptop (Ubuntu)"]
    git["Git repo<br/>app · k8s · ansible · grafana"]
    ans["Ansible<br/>install · deploy · verify · teardown"]
    dock["Docker Engine"]
    web["Browser"]
  end
  subgraph mk["Minikube cluster"]
    app["orders-api<br/>2+ pods"]
    prom["Prometheus"]
    graf["Grafana"]
  end
  git --> ans
  ans -- "installs, builds image" --> dock
  ans -- "creates cluster, applies manifests, checks" --> mk
  dock -- "image loaded into" --> app
  prom -- "scrapes /metrics" --> app
  graf -- "PromQL queries" --> prom
  web -- ":30080 app · :30090 Prometheus · :30030 Grafana" --> mk
```

## 2. Components inside the cluster

```mermaid
flowchart TB
  subgraph demo["namespace demo-app (quota: 10 pods)"]
    lg["loadgen<br/>curl loop"]
    svc["Service orders-api<br/>port 80 · NodePort 30080"]
    p1["orders-api pod 1<br/>:8000 /metrics"]
    p2["orders-api pod 2<br/>:8000 /metrics"]
    lg --> svc --> p1 & p2
  end
  subgraph mon["namespace monitoring"]
    prom["Prometheus<br/>:9090 · NodePort 30090<br/>3 recording + 4 alert rules"]
    ne["node-exporter<br/>DaemonSet :9100"]
    ksm["kube-state-metrics<br/>:8080"]
    graf["Grafana<br/>:3000 · NodePort 30030<br/>3 provisioned dashboards"]
  end
  api["Kubernetes API server"]
  kubelet["kubelet + cAdvisor"]
  prom -- "1 discover pods / nodes" --> api
  prom -- "2 scrape app metrics" --> p1 & p2
  prom -- "node metrics" --> ne
  prom -- "object state" --> ksm
  prom -- "container CPU/memory (via API proxy)" --> kubelet
  ksm -- "watch" --> api
  graf -- "data source uid prometheus" --> prom
```

## 3. From one request to a dashboard line

```mermaid
sequenceDiagram
  participant L as loadgen
  participant S as Service orders-api
  participant A as orders-api pod
  participant P as Prometheus
  participant G as Grafana
  L->>S: POST /api/orders
  S->>A: forwarded to a ready pod
  A-->>L: 201 Created
  Note over A: counters + latency histogram updated<br/>(http_requests_total, orders_created_total, …)
  loop every 15 s
    P->>A: GET /metrics
    A-->>P: current values
  end
  Note over P: stores samples, evaluates rules and alerts
  loop every 5 s (dashboard refresh)
    G->>P: PromQL, e.g. sum(rate(http_requests_total[1m])) by (pod)
    P-->>G: time series
  end
```

## 4. What Ansible does

```mermaid
flowchart LR
  subgraph install["install.yml (sudo, once per laptop)"]
    c["common<br/>packages · inotify limits"] --> d["docker<br/>Docker CE · DNS · docker group"] --> k["k8s_tools<br/>kubectl · minikube"]
  end
  subgraph deploy["deploy.yml (every time)"]
    m["minikube_cluster<br/>start only if needed · addons"] --> a["app_deploy<br/>build · load image · render · apply"] --> mo["monitoring<br/>render · apply · dashboards"] --> v["verify<br/>HTTP checks"]
  end
  vars[("group_vars + Vault<br/>one place for every value")] -.-> install & deploy
  install --> deploy
```

## 5. How a failure shows up

```mermaid
flowchart LR
  f1["Pod deleted"] --> k1["ReplicaSet creates a new pod"] --> d1["Targets 2→1→2<br/>replicas dip"]
  f2["Liveness fails"] --> k2["kubelet restarts container"] --> d2["Restarts +1<br/>PodRestarted alert"]
  f3["Readiness fails"] --> k3["Pod leaves the Service"] --> d3["That pod's traffic → 0"]
  f4["App returns 500s"] --> k4["Kubernetes sees nothing"] --> d4["Error ratio rises<br/>OrdersApiHighErrorRate alert"]
```
