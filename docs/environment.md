# Laptops

Run `./scripts/check-env.sh "<name>" <M1|M2|M3>` and paste the row it prints.

| Name | Role | OS | CPUs | RAM | Free disk | VT-x/AMD-V | Python | Docker | kubectl | Minikube | Minikube CPU / MB | Checked |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Devika | M2 | Ubuntu 24.04.5 LTS | 16 | 23 GiB | 138 GiB | yes | 3.12 | 29.8.1 | v1.37.2 | v1.39.0 | 4 / 6144 | 2026-11-26 |
| Divyanth | M1 | Ubuntu 24.04.4 LTS | 4 | 14 GiB | 350 GiB | yes | 3.12 | 29.6.1 | v1.37.2 | v1.39.0 | 2 / 4096 | 2026-11-29 |
| Bhavana | M3 | Ubuntu 24.04.5 LTS | 16 | 23 GiB | 128 GiB | yes | 3.12 | 29.8.1 | v1.37.2 | v1.39.0 | 4 / 6144 | 2026-12-01 |

**Note for Devika:** Docker, kubectl and Minikube are already installed at the right versions. Run `minikube delete` before task T5.1 to remove the old cluster.

**Note for Bhavana:** works on Devika's laptop (shared), in her own clone `~/Documents/bhavana-devops` with her own Git identity and GitHub login.
