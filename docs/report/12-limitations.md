# 12. Limitations

*Author: Divyanth*

The platform meets its goals for a laptop-based project, but it is not a production system. These are its known limitations, and why each is acceptable here.

| # | Limitation | Effect | Why acceptable / how it would be fixed |
|---|---|---|---|
| 1 | **Single-node cluster** (Minikube) | No real high availability; a node failure can't be demonstrated; all replicas share one machine | Fits on a laptop. Fix: a multi-node cluster (e.g. kubeadm on VMs provisioned by the same Ansible roles) |
| 2 | **No persistent storage** for Prometheus and Grafana (`emptyDir`) | Metric history is lost when the Prometheus pod restarts. Dashboards survive because they are provisioned from Git | Keeps setup simple. Fix: PersistentVolumeClaims |
| 3 | **In-memory order store** | Orders are lost on restart, and each replica has its own store, so `GET /api/orders` depends on which pod answers | The app only exists to produce realistic metrics. Fix: a shared database (e.g. PostgreSQL) |
| 4 | **Admin/failure endpoints have no authentication** | Anyone who can reach the app can break it | Demo only; never exposed outside the laptop. Fix: remove from production builds, or protect with auth / a separate admin port |
| 5 | **Alerts are not delivered anywhere** | Alerts are only visible on Prometheus's *Alerts* page | Fix: Alertmanager with email or Slack |
| 6 | **node-exporter with the Docker driver** | Reports largely host-level figures, not an isolated node | Known Minikube behaviour; acceptable for a demo |
| 7 | **Kubernetes Secrets are only base64-encoded** | The Grafana password is encrypted in Git (Ansible Vault) but not encrypted at rest inside the cluster | Fix: etcd encryption at rest, or an external secret manager |
| 8 | **Image is loaded into Minikube, not pushed to a registry** | Each laptop builds its own image; no image signing or scanning | Avoids a registry dependency. Fix: a private registry plus a CI pipeline that tests, scans and pushes |
| 9 | **One gunicorn worker per container** | A single pod is limited to one CPU-bound process | Needed for correct per-process metrics; we scale with replicas instead. Fix: prometheus-client multiprocess mode |
| 10 | **Autoscaling only on CPU, and optional** | HPA conflicts with Ansible's fixed `app_replicas`, so it is off by default | Fix: let the HPA own the replica count and remove `replicas` from the template; scale on request rate with prometheus-adapter |
| 11 | **No Ingress or TLS** | Access is plain HTTP on NodePorts | Fine on a local machine. Fix: an Ingress controller with cert-manager |
| 12 | **Version must be bumped in several places** | `APP_VERSION` is in the Dockerfile, ConfigMap, Deployment and `group_vars`; forgetting one can deploy an old image | Documented in the README. Fix: one source of truth (pass the version as a build arg from Ansible) |
| 13 | **Probe requests count in the error ratio** | A not-ready pod can raise the 5xx ratio above the alert threshold (seen in S3) | Fix: exclude `/health` and `/ready` in the recording rule |
