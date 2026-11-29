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

## Monitoring side (to fill in once Prometheus and Grafana are deployed)

| ID | Expected on dashboards / Prometheus | Observed | Time | Pass |
|---|---|---|---|---|
| S1 | *Healthy app targets* 2 → 1 → 2; *Desired vs available* dips; new `pod` line in *Request rate by pod*; `OrdersApiDegraded` may go Pending | | | |
| S2 | *Container restarts* +1; `PodRestarted` Firing | | | |
| S3 | That pod's line in *Request rate by pod* drops to ~0; the other pod takes all traffic | | | |
| S4 | *Error ratio* ~25 %; 500s in *Requests by status code*; `OrdersApiHighErrorRate` Pending → Firing after 1 min; back to 0 after `heal` | | | |

Screenshots (before / during / after): `docs/screenshots/TC-12-S1-*.png` … `TC-12-S4-*.png`.
