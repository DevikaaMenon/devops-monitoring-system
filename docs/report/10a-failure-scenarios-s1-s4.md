# 10. Failure, Scaling and Recovery Analysis: S1–S4 (failures)

*Author: Divyanth · Script: `scripts/chaos.sh` · Raw results: `docs/scenarios.md` · Task T10.1. S5–S7: Bhavana; S8–S9: Devika.*

## 10.1 Approach

Each scenario injects one kind of failure into a running system (2 replicas, load generator on) and records what Kubernetes does and what the monitoring shows. `chaos.sh` uses `kubectl exec` to call the app's admin endpoints *inside* a specific pod. Going through the Service would hit a random pod.

The four scenarios were chosen because each one triggers a **different** reaction:

| | S1 Pod deleted | S2 Liveness fails | S3 Readiness fails | S4 App errors |
|---|---|---|---|---|
| Who reacts | ReplicaSet controller | kubelet | Endpoints controller | **Nobody in Kubernetes** |
| Reaction | New pod (new name) | Same pod, container restarted | Pod kept, removed from Service | None |
| Seen in | Pod list, *Healthy targets*, *Desired vs available* | RESTARTS column, *Container restarts*, `PodRestarted` | Endpoints, *Request rate by pod* | *Error ratio*, *Requests by status*, `OrdersApiHighErrorRate` |

## 10.2 Results

Measured on 2026-11-29 on Minikube (Kubernetes v1.37.0, 2 CPU / 4 GB):

| ID | Command | Expected | Observed | Time | Pass |
|---|---|---|---|---|---|
| S1 | `chaos.sh kill-pod` | New pod created, back to 2/2 Ready in < 30 s | Pod `…-kctmp` deleted; `…-wdfp5` created and Ready | **13 s** | ✅ |
| S2 | `chaos.sh break-liveness` | Restart after 3 failed probes, RESTARTS = 1 in < 30 s | `…-lhjzv` RESTARTS 0 → 1, same pod name | **16 s** | ✅ |
| S3 | `chaos.sh unready` ×2 | Pod Running but 0/1, out of endpoints, no restart | Endpoints 2 → 1 IP; no restart; restored by second run | **12 s** out, **3 s** back | ✅ |
| S4 | `chaos.sh error-spike 0.5` | Kubernetes does nothing; errors only in monitoring | Both pods stayed 1/1 Ready; 17 of 40 POSTs returned 500; after `heal`, 10/10 returned 201 | immediate | ✅ |

Monitoring side, measured on 2026-12-02 with the full stack (details: `docs/scenarios.md`; screenshots: `docs/screenshots/TC-11-*`, `TC-12-*`):

| ID | What Prometheus and Grafana showed | Time from command |
|---|---|---|
| S1 | Available replicas 2 → 1 → 2; new pod discovered automatically; `OrdersApiDegraded` Pending only | back to 2 at ~21 s |
| S2 | Restarts +1; `PodRestarted` Firing | ~36 s |
| S3 | Traffic moved to the other pod; `OrdersApiDegraded` Firing | ~58 s |
| S4 | Error ratio 20–23 %; `OrdersApiHighErrorRate` Pending, then Firing; resolved after `heal` | Pending ~41 s, Firing ~99 s, resolved ~52 s after heal |

## 10.3 Analysis

**S1: pod deleted.** The ReplicaSet controller saw 1 pod instead of the declared 2 and created a replacement immediately. Most of the 13 s is container start plus the readiness probe's 3 s initial delay. The Service kept answering throughout from the surviving pod, which shows why we run 2 replicas. The new pod has a new name and IP. Prometheus discovers it through the Kubernetes API without a config change, and the old pod's series simply stop.

**S2: liveness failure.** `/health` started returning 500. The probe runs every 5 s and needs 3 consecutive failures, so the earliest restart is about 15 s after the break; we measured 16 s. The kubelet restarted only the *container*. The pod name, IP and Service membership stayed the same, and RESTARTS became 1. The restart also reset the in-memory state, so the "broken" flag cleared and the pod healed itself, which is exactly what a liveness probe is for. During the restart the pod was briefly 0/1, so readiness removed it from traffic first.

**S3: readiness failure.** `/ready` returned 503. After 2 failures (about 10 s), the pod was marked not ready and taken out of the Service endpoints, so all traffic went to the other pod. It was **not** restarted, because liveness still passed. Readiness is for "alive but shouldn't get traffic right now" (warming up, overloaded, dependency down). Restoring readiness put it back within one probe period (3 s).

**S4: application errors.** This is the key result of the project. With half of all new orders failing, both pods stayed `Running` and `1/1 Ready`, no restarts happened and the Service kept sending them traffic. From Kubernetes' point of view, everything was healthy. The failure is visible **only** through application metrics. We measured 17 of 40 POSTs (43 %) returning 500. With the load generator's mix (about half GETs), the error ratio was expected to be about 25 % of all requests. We measured 20–23 % (probe requests dilute it), well above the 5 % threshold of `OrdersApiHighErrorRate`, which went Pending after ~41 s and Firing after ~99 s, and resolved ~52 s after `heal`. Without application-level monitoring, users would find this outage before the operators did.

## 10.4 Lessons

1. Self-healing covers **crashes and hangs** (S1, S2) and **temporary unavailability** (S3) automatically and within seconds. Monitoring of these events is for awareness and trend-spotting (for example, a pod restarting every hour).
2. Self-healing does **not** cover a process that is running but doing the wrong thing (S4). That needs application metrics and alerts on them.
3. **Probe traffic counts as traffic.** In S3 the 503 answers to the readiness probe pushed the 5xx ratio to 5.1 % and `OrdersApiHighErrorRate` went Pending, although no user saw an error. The rule should exclude `/health` and `/ready`.
4. Probe settings are a trade-off. Shorter periods mean faster recovery, but also a higher risk of killing a pod that is only briefly slow. We kept liveness slower than readiness on purpose.
