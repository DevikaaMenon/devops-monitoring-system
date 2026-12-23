"""A very small Kubernetes API client for the console (no extra dependencies).

Inside a pod it uses the pod's service account. The Role in k8s/app/12-rbac.yaml
limits it to the app's own namespace: read pods, events and deployments, delete
pods, and change the replica count of deployments.
"""
import json
import os
import ssl
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

SA_DIR = "/var/run/secrets/kubernetes.io/serviceaccount"


class KubeError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def _ts(value):
    if not value:
        return None
    return datetime.strptime(value[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()


class Kube:
    def __init__(self, sa_dir=SA_DIR):
        self.sa_dir = sa_dir
        # Local development: `kubectl proxy` + KUBE_PROXY_URL=http://127.0.0.1:8001 (no token needed).
        self.proxy = os.getenv("KUBE_PROXY_URL", "").rstrip("/")
        if self.proxy:
            self.available, self.base, self._ctx = True, self.proxy, None
            self.namespace = os.getenv("POD_NAMESPACE", "demo-app")
            return
        host = os.getenv("KUBERNETES_SERVICE_HOST")
        port = os.getenv("KUBERNETES_SERVICE_PORT", "443")
        self.available = bool(host) and os.path.exists(f"{sa_dir}/token")
        if not self.available:
            self.namespace = os.getenv("POD_NAMESPACE", "")
            return
        self.base = f"https://{host}:{port}"
        with open(f"{sa_dir}/namespace", encoding="utf-8") as fh:
            self.namespace = fh.read().strip()
        self._ctx = ssl.create_default_context(cafile=f"{sa_dir}/ca.crt")

    def _request(self, method, path, body=None, content_type="application/json"):
        headers = {"Accept": "application/json", "Content-Type": content_type}
        if not self.proxy:
            # Re-read on every call: projected tokens are rotated by the kubelet.
            with open(f"{self.sa_dir}/token", encoding="utf-8") as fh:
                headers["Authorization"] = f"Bearer {fh.read().strip()}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, context=self._ctx, timeout=4) as resp:  # noqa: S310
                return json.load(resp)
        except urllib.error.HTTPError as exc:
            try:
                message = json.load(exc).get("message", exc.reason)
            except ValueError:
                message = exc.reason
            raise KubeError(exc.code, message) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise KubeError(502, f"Kubernetes API unreachable: {exc}") from exc

    # ---------- reads ----------
    def pods(self):
        now = time.time()
        items = self._request("GET", f"/api/v1/namespaces/{self.namespace}/pods")["items"]
        pods = []
        for p in items:
            meta, spec, status = p["metadata"], p["spec"], p.get("status", {})
            statuses = status.get("containerStatuses", [])
            reason = None
            for cs in statuses:
                waiting = cs.get("state", {}).get("waiting")
                if waiting and waiting.get("reason") not in (None, "ContainerCreating"):
                    reason = waiting["reason"]
            started = _ts(status.get("startTime") or meta.get("creationTimestamp"))
            pods.append({
                "name": meta["name"],
                "app": meta.get("labels", {}).get("app.kubernetes.io/name", ""),
                "phase": status.get("phase", "Unknown"),
                "ready": bool(statuses) and all(cs.get("ready") for cs in statuses),
                "containers": len(spec.get("containers", [])),
                "containers_ready": sum(1 for cs in statuses if cs.get("ready")),
                "restarts": sum(cs.get("restartCount", 0) for cs in statuses),
                "age_seconds": round(now - started) if started else None,
                "ip": status.get("podIP"),
                "node": spec.get("nodeName"),
                "image": spec["containers"][0]["image"],
                "terminating": bool(meta.get("deletionTimestamp")),
                "reason": reason,
            })
        return sorted(pods, key=lambda x: (x["app"], x["name"]))

    def deployments(self):
        items = self._request("GET", f"/apis/apps/v1/namespaces/{self.namespace}/deployments")["items"]
        return [{
            "name": d["metadata"]["name"],
            "desired": d["spec"].get("replicas", 0),
            "ready": d.get("status", {}).get("readyReplicas", 0),
            "available": d.get("status", {}).get("availableReplicas", 0),
            "updated": d.get("status", {}).get("updatedReplicas", 0),
            "image": d["spec"]["template"]["spec"]["containers"][0]["image"],
        } for d in items]

    def events(self, limit=40):
        items = self._request("GET", f"/api/v1/namespaces/{self.namespace}/events")["items"]
        events = []
        for e in items:
            when = _ts(e.get("lastTimestamp") or e.get("eventTime") or e["metadata"].get("creationTimestamp"))
            obj = e.get("involvedObject", {})
            events.append({"type": e.get("type", "Normal"), "reason": e.get("reason", ""),
                           "object": f"{obj.get('kind', '')}/{obj.get('name', '')}",
                           "message": e.get("message", ""), "count": e.get("count") or 1,
                           "time": when})
        events.sort(key=lambda x: x["time"] or 0, reverse=True)
        return events[:limit]

    # ---------- changes ----------
    def scale(self, deployment, replicas):
        path = f"/apis/apps/v1/namespaces/{self.namespace}/deployments/{deployment}/scale"
        body = self._request("PATCH", path, {"spec": {"replicas": replicas}},
                             content_type="application/merge-patch+json")
        return body.get("spec", {}).get("replicas", 0)   # the API omits replicas: 0

    def delete_pod(self, name):
        self._request("DELETE", f"/api/v1/namespaces/{self.namespace}/pods/{name}")
