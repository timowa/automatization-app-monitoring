#!/usr/bin/env bash
set -euo pipefail

compose=(docker compose --env-file .env.example)
"${compose[@]}" config -q
vps=("${compose[@]}" -f compose.yaml -f compose.vk19.yaml -f compose.vk19-vps.yaml)
"${vps[@]}" config -q
image=$("${vps[@]}" config --images prometheus)
tmp=$(mktemp -d "$PWD/.promtool.XXXXXXXX")
trap 'rm -f "$tmp/dashboard.yml"; rmdir "$tmp"' EXIT
python3 scripts/check-dashboard.py > "$tmp/dashboard.yml"

# No application network, token or production volumes in these tests.
tool=(docker run --rm --network none --entrypoint /bin/promtool
    -v "$PWD/prometheus/prometheus.yml:/etc/prometheus/prometheus.yml:ro"
    -v "$PWD/prometheus/vk19:/tests:ro"
    -v "$tmp/dashboard.yml:/dashboard.yml:ro")
"${tool[@]}" -v "$PWD/prometheus/targets:/etc/prometheus/targets:ro" "$image" check config /etc/prometheus/prometheus.yml
"${tool[@]}" -v "$PWD/prometheus/vk19/vps-targets:/etc/prometheus/targets:ro" \
    -v "$PWD/prometheus/vk19/scrape.example.yml:/etc/prometheus/vk19/production.scrape.yml:ro" \
    -v "$PWD/prometheus/vk19/rules.yml:/etc/prometheus/vk19/production.rules.yml:ro" \
    -v "$PWD/.env.example:/run/secrets/vk19_metrics_token:ro" \
    "$image" check config /etc/prometheus/prometheus.yml
"${tool[@]}" "$image" check rules /dashboard.yml
"${tool[@]}" -w /tests "$image" test rules rules.test.yml
bash -n deploy/update.sh
