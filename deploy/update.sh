#!/usr/bin/env bash
# Installed outside the checkout. Only a tested, fast-forward master may run.
set -euo pipefail
cd /opt/automatization-app/automatization-app-monitoring
exec 9>/run/vk19-monitoring-deploy.lock
flock -n 9 || exit 0
repo=https://github.com/timowa/automatization-app-monitoring.git
export GIT_TERMINAL_PROMPT=0
refs=$(timeout 30 git ls-remote "$repo" refs/heads/master refs/heads/deploy/vps)
master=$(awk '$2=="refs/heads/master"{print $1}' <<<"$refs")
approved=$(awk '$2=="refs/heads/deploy/vps"{print $1}' <<<"$refs")
[[ -n "$master" && "$master" == "$approved" ]] || exit 0
[[ $(git branch --show-current) == master && -z $(git status --porcelain) ]] || {
    echo "Expected clean master. Inspect the VPS checkout." >&2
    exit 1
}
previous=$(git rev-parse HEAD)
[[ "$previous" != "$master" ]] || exit 0
if [[ -f runtime/rejected-revision && $(cat runtime/rejected-revision) == "$master" ]]; then
    exit 0
fi
timeout 90 git fetch --no-tags "$repo" refs/heads/master
[[ $(git rev-parse FETCH_HEAD) == "$master" ]] || exit 0
git merge-base --is-ancestor HEAD "$master"
# Grafana polls the mounted dashboard directory every 30 seconds.
restart=1
if git diff --quiet "$previous" "$master" -- . ':!grafana/dashboards' ':!scripts' ':!deploy' ':!.github' ':!*.md'; then
    restart=0
fi
test -s runtime/vk19-scrape.yml
test -s secrets/vk19_metrics_token
test -s secrets/grafana_admin_password
docker network inspect vk19-monitoring_query >/dev/null
base=(docker compose -p app-monitoring -f compose.yaml -f compose.vk19.yaml)
vps=("${base[@]}" -f compose.vk19-vps.yaml)
apply_stack() {
    "$@" up -d --wait --wait-timeout 120 --no-deps node-exporter cadvisor &&
    "$@" up -d --force-recreate --wait --wait-timeout 120 --no-deps prometheus grafana
}
started=0
rollback() {
    trap - ERR TERM INT
    echo "Deployment failed. Restoring previous monitoring revision." >&2
    echo "$master" >runtime/rejected-revision
    git switch master
    if (( started )); then
        if [[ -f compose.vk19-vps.yaml ]]; then
            apply_stack "${vps[@]}"
        else
            apply_stack "${base[@]}"
        fi
    fi
    exit 1
}
git switch --detach "$master"
trap rollback ERR TERM INT
"${vps[@]}" config -q
bash scripts/test.sh
if (( restart )); then
    started=1
    apply_stack "${vps[@]}"
    # Allow for cAdvisor housekeeping and two 30-second scrapes for rate().
    sleep 100
else
    sleep 35
fi
docker exec app-monitoring-grafana-1 curl -fsS --max-time 8 http://loki:3100/ready
python3 scripts/check-dashboard.py --live
git update-ref refs/heads/master "$master" "$previous"
git switch master
trap - ERR TERM INT
echo "Deployed monitoring $master"
