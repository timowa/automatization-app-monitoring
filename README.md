# Host and Docker Monitoring v0.1.0

[Русская документация](README.ru.md)

A single-host monitoring stack for Linux and Docker. It requires no application instrumentation or application Docker network.

## Architecture

| Service | Official image | Function | RAM | CPU cores |
| --- | --- | --- | ---: | ---: |
| Grafana | `grafana/grafana:13.4.0-ubuntu` | Dashboards and PromQL Explore | 256 MiB | 0.50 |
| Prometheus | `quay.io/prometheus/prometheus:v3.17.0` | Scrapes itself and the two exporters every 30 seconds | 384 MiB | 0.75 |
| Node Exporter | `quay.io/prometheus/node-exporter:v1.13.1` | Linux host metrics | 64 MiB | 0.25 |
| cAdvisor | `ghcr.io/google/cadvisor:v0.61.1` pinned by digest | Docker CPU, working-set memory, network I/O and last-seen timestamps | 128 MiB | 0.50 |

Grafana, Prometheus and cAdvisor share an internal Docker bridge. Grafana queries Prometheus by service name. Node Exporter uses the host network namespace for real host interface counters and listens only on the monitoring bridge gateway. Prometheus resolves its address through a Compose host entry. A second bridge carries the loopback port mapping for Grafana, its only member. Docker Engine requires a non-internal endpoint to apply the port mapping. [Docker Engine discussion](https://github.com/moby/moby/discussions/53256)

Grafana provisions the Prometheus data source, **Overview**, **Infrastructure Dashboard** and **Docker Containers Dashboard** on startup. The dashboards are authored in this repository. All panels query Prometheus.

## Requirements

- Ubuntu 24.04 LTS, Linux 6.8, 2 vCPU and 4 GB RAM. Allow disk headroom for images, logs, the Grafana database and Prometheus compaction and WAL.
- Rootful Docker Engine with cgroup v2, the `systemd` cgroup driver, the containerd image store with the `overlayfs` snapshotter and Docker root `/var/lib/docker`. Use a supported Engine release with the Docker 28+ localhost publishing fix. The target Compose release is v5.8.x.
- Local Docker access, SSH with local forwarding enabled, OpenSSL, curl and an unused host TCP port 3000. Host firewall policy must allow bridge traffic from Prometheus to the monitoring gateway on TCP 9100, and prevent access to that listener from untrusted interfaces or networks with routes to the bridge. Docker's published-port rules do not manage this host-network listener.

Inspect the host before launching:

```bash
uname -r
docker compose version
docker info --format '{{.Driver}} {{.CgroupDriver}} {{.CgroupVersion}} {{.DockerRootDir}}'
sudo test -S /var/run/docker.sock
sudo test -S /run/containerd/containerd.sock
ip -4 route
```

The expected Docker values are `overlayfs systemd 2 /var/lib/docker`. If Docker uses a different containerd socket, check that socket and set `CONTAINERD_SOCKET` in `.env`. [Docker containerd image store](https://docs.docker.com/engine/storage/containerd/) · [Docker port publishing](https://docs.docker.com/engine/network/port-publishing/)

## First launch

Run from the repository root on the target Linux host. Generate the bootstrap password once, then store it in your password manager. The bind-mounted secret is readable by Grafana's numeric UID 472.

```bash
cp -n .env.example .env
install -d -m 0700 secrets
(umask 077; set -o noclobber; openssl rand -hex 32 > secrets/grafana_admin_password)
sudo chown 472 secrets/grafana_admin_password
sudo chmod 0400 secrets/grafana_admin_password
docker compose config --quiet
docker compose pull
docker compose up -d --wait --wait-timeout 120
docker compose ps
curl -fsS http://127.0.0.1:3000/api/health
```

Read the generated password locally with `sudo cat secrets/grafana_admin_password`. Sign in as `admin`. The file supplies the bootstrap password for a new Grafana database. With an existing database, change the password in Grafana. Keep the bootstrap file available for container starts and protect it and database backups.

From your workstation, substitute your SSH user and host alias:

```bash
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:3000:127.0.0.1:3000 SSH_USER@SSH_HOST
```

Open [Grafana](http://127.0.0.1:3000). After two or more scrapes, check the Overview, the host network interfaces and at least one ordinary bridge-networked container with active CPU, memory and traffic. Validate on a representative Ubuntu staging host before use in production.

## Environment

| Setting | Meaning |
| --- | --- |
| `GRAFANA_MEM_LIMIT`, `PROMETHEUS_MEM_LIMIT`, `NODE_EXPORTER_MEM_LIMIT`, `CADVISOR_MEM_LIMIT` | Hard Docker memory limits. The suffix `m` specifies MiB. |
| `GRAFANA_CPUS`, `PROMETHEUS_CPUS`, `NODE_EXPORTER_CPUS`, `CADVISOR_CPUS` | Per-container CPU quota in CPU cores. |
| `MONITORING_SUBNET`, `MONITORING_GATEWAY` | Private Docker subnet and one usable IP inside it. Change both for a route or Docker network overlap. Recreate the network with `docker compose down` followed by `docker compose up -d`. |
| `CONTAINERD_SOCKET` | Absolute host path to the containerd socket used by Docker. |

The initial limits are sized for a small host with modest container churn. Review `docker stats --no-stream`, Prometheus active series and scrape failures before raising the limits.

## Data, updates and removal

The named `grafana_data` volume holds Grafana's database and local state. The named `prometheus_data` volume holds its TSDB. Prometheus expires blocks on the first applicable retention policy, **15 days** or **2 GB** in Prometheus binary units. Retention operates on blocks, and total disk use can exceed the threshold because of WAL, head data and compaction. Each service rotates local Docker logs at three 10 MB files before compression. [Prometheus storage](https://prometheus.io/docs/prometheus/latest/storage/)

Back up both volumes with the services stopped for a consistent filesystem copy. Protect the backup and retain the Compose and provisioning files at the corresponding Git revision. For upgrades, read upstream release notes and advisories, update image tags and any accompanying digest in `compose.yaml`, then validate and test on staging. Pull and recreate with `docker compose pull` and `docker compose up -d --wait`. Restore a compatible backup if a database migration prevents rollback.

`docker compose down` removes the containers and network and preserves data. To intentionally erase both databases and metric history, use `docker compose down --volumes`. Remove the local secret and `.env` separately when retiring the installation.

## Security and coverage

- Grafana disables anonymous access, self-signup, usage reporting, automatic plugin installation, UI plugin administration, and the bundled Jaeger and Tempo plugins. The Prometheus data source ships with the selected image and is provisioned locally. The bootstrap password is mounted as a Compose file secret. Standalone Compose sources it from a host file, so host ownership and permissions matter. [Grafana Prometheus data source](https://grafana.com/docs/grafana/latest/datasources/prometheus/)
- All services drop default capabilities, use read-only container root filesystems and disable privilege escalation. cAdvisor runs as root with the host cgroup namespace and adds `DAC_READ_SEARCH` and `SYS_PTRACE` for read access to host paths and per-PID network counters. It mounts the host root, sysfs and the Docker and containerd sockets read-only. This exposes host files and highly privileged runtime APIs. Read-only socket mounts still permit API calls, including state-changing calls. Treat cAdvisor compromise as potential host compromise. [Docker daemon attack surface](https://docs.docker.com/engine/security/#docker-daemon-attack-surface)
- Node Exporter runs as the image's unprivileged user with a read-only host-root bind using `rslave` to see host mounts, and host PID and network namespaces for host process and traffic metrics. Keep the monitoring bridge exclusive to trusted services.
- cAdvisor uses an empty environment allowlist and disables export of arbitrary container labels. Docker inspect can still return container configuration, including environment values, to cAdvisor. Prometheus retains selected metric families and only the expected cAdvisor labels, including container name and cgroup ID. Treat stored names, device names and mountpoints as operational metadata.
- Docker presence is inferred from recent observations. Stopped containers disappear, missed observations are ambiguous, and HTTP scrape health alone cannot prove Docker handlers are working. Network I/O is namespace-scoped. Containers sharing a network namespace can have shared counters or missing per-container counters.
- cAdvisor excludes container filesystem usage collection to limit I/O and avoid the known snapshotter path issue. Host disk capacity and I/O come from Node Exporter. The Node Exporter process panel counts host processes. [cAdvisor issue #3976](https://github.com/google/cadvisor/issues/3976)

## Version and security review

Upstream releases and advisories were reviewed on **2026-12-16**. Grafana 13.4.0 includes the fix for CVE-2026-88965. The Jaeger plugin advisory CVE-2026-89048 is relevant to installations using that plugin. Keep it out of this deployment. Prometheus 3.17.0 includes fixes for CVE-2026-111943, CVE-2026-78661 and CVE-2026-97045. The Node Exporter and cAdvisor project advisory pages listed no published advisories. Image-layer and transitive dependency coverage requires an image scan. CI reports high and critical findings using Trivy for review. [Grafana security advisories](https://grafana.com/security/security-advisories/) · [Prometheus release](https://github.com/prometheus/prometheus/releases/tag/v3.17.0) · [Node Exporter release](https://github.com/prometheus/node_exporter/releases/tag/v1.13.1) · [Node Exporter advisories](https://github.com/prometheus/node_exporter/security/advisories) · [cAdvisor release](https://github.com/google/cadvisor/releases/tag/v0.61.1) · [cAdvisor advisories](https://github.com/google/cadvisor/security/advisories)

Trivy 0.77.0 scanned the pinned Linux amd64 images on the same date. Counts below are distinct CVE IDs at each severity.

| Image | High | Critical | Findings |
| --- | ---: | ---: | --- |
| Grafana Ubuntu | 3 | 0 | Ubuntu glibc (CVE-2026-136270) and the bundled Tempo plugin. Tempo is disabled in this stack. The standard Alpine image had five high-severity CVEs in the same scan. |
| Prometheus | 0 | 0 | Zero findings at these severities in this scan. |
| Node Exporter | 0 | 0 | Zero findings at these severities in this scan. |
| cAdvisor | 13 | 0 | Alpine packages, Go standard library and libraries including gRPC and `golang.org/x/net`. |

Review the remaining findings before a production rollout, particularly for cAdvisor given its access to host files and runtime APIs. Re-scan the exact image digests on the deployment architecture. Grafana's image selection preserves the bundled Prometheus plugin without an installation-time download.

## Diagnostics and CI

```bash
docker compose ps
docker compose logs --tail=100 grafana prometheus node-exporter cadvisor
docker compose exec -T prometheus promtool query instant http://127.0.0.1:9090 'up'
docker compose exec -T prometheus promtool query instant http://127.0.0.1:9090 'container_last_seen'
docker compose exec -T prometheus promtool query instant http://127.0.0.1:9090 'node_network_receive_bytes_total'
```

- If Node Exporter cannot bind or its scrape fails, inspect the monitoring bridge IPAM, local routes, port conflicts and host INPUT rules. Compare exported devices with `ip -s link`.
- If cAdvisor is up but no Docker series appear, check its logs, both socket mounts, and that Docker uses the expected containerd instance and cgroup driver. If only network series are missing, test a bridge-networked container and check host AppArmor/audit logs and procfs restrictions.
- If Grafana is unhealthy, check ownership and permissions on the bootstrap secret. If panels are empty, use Grafana Explore or the Prometheus queries above. Inspect `scrape_samples_post_metric_relabeling` and Prometheus logs for sample-limit failures.
- On repeated restarts, inspect OOM status and memory usage. Busy hosts may need higher memory or lower cardinality. A healthcheck reports readiness and does not restart a running unhealthy container.

GitHub Actions validates YAML and dashboard JSON, runs Compose v5.8 validation and the matching image's `promtool`, scans Git history with Gitleaks and reports image advisories. To repeat the Prometheus config check locally:

```bash
docker compose --env-file .env.example config --quiet
docker compose --env-file .env.example run --rm --no-deps --entrypoint /bin/promtool \
  prometheus check config /etc/prometheus/prometheus.yml
```
