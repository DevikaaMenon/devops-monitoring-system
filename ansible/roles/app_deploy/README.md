# Role `app_deploy` (T8.2, owner Divyanth)

Builds the `orders-api` image, loads it into Minikube, renders the app manifests to `k8s/rendered/app/` and applies them.

All values come from `ansible/group_vars/all/vars.yml`: `app_name`, `app_namespace`, `app_image`, `app_version`,
`app_replicas`, `app_error_rate`, `app_nodeport`, `quota_max_pods`, `loadgen_sleep_seconds`, `rendered_dir`, `project_root`.

| Template | Content owner |
|---|---|
| `00-namespace`, `10-configmap`, `20-deployment`, `30-service` | Divyanth |
| `05-limits-quota` | Devika (T5.6) |
| `40-loadgen` | Bhavana (T5.5) |

The Deployment carries a `checksum/config` annotation, so changing the ConfigMap rolls the pods.
The image is only built when the tag doesn't exist yet: **bump `app_version` on every code change**.
