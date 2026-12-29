"""Validate dashboard queries with default filters. Never print log records."""
import argparse
import base64
import json
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def render(expr):
    defaults = {"environment": "production", "channel": "all",
                "log_type": "all", "log_status": "all"}

    def replace(match):
        name, fmt = match.groups()
        return defaults.get(name, ".*" if fmt == "regex" else "")

    expr = re.sub(r"\$\{(\w+):(regex|percentencode)\}", replace, expr)
    end = int(time.time() * 1000)
    return (expr.replace("$__range", "24h").replace("${__from}", str(end - 86400000))
            .replace("${__to}", str(end)))


def check_tasks(panel_id, query):
    password = Path("secrets/grafana_admin_password").read_bytes().strip()
    auth = base64.b64encode(b"admin:" + password).decode()
    payload = {"queries": [dict(query, rawSql=render(query["rawSql"]))]}
    request = Request("http://127.0.0.1:3000/api/ds/query", json.dumps(payload).encode(),
                      {"Authorization": "Basic " + auth, "Content-Type": "application/json"})
    with urlopen(request, timeout=15) as response:
        result = json.load(response)["results"]["A"]
    assert not result.get("error")
    columns = result["frames"][0]["data"]["values"]
    if panel_id == 74:
        assert len(columns) == 7 and len(set(columns[0])) == len(columns[0])
    else:
        assert len(columns) == (1 if panel_id == 107 else 3)
        assert all(len(col) == 1 and int(col[0]) >= 0 for col in columns)
    print(f"{panel_id}A", len(columns[0]), flush=True)


def execute(query, expr, loki_only):
    params = {"query": expr}
    if query["datasource"]["type"] == "loki":
        path = "query"
        if query["queryType"] == "range":
            path = "query_range"
            params.update(start=time.time_ns() - 86400 * 10**9, limit=5)
        loki = "http://127.0.0.1:13100" if loki_only else "http://loki:3100"
        url = f"{loki}/loki/api/v1/{path}"
    else:
        url = "http://prometheus:9090/api/v1/query"
    cmd = ["curl", "-fsS", "--max-time", "15", url + "?" + urlencode(params)]
    if not loki_only:
        cmd = ["docker", "exec", "app-monitoring-grafana-1"] + cmd
    result = json.loads(subprocess.check_output(cmd))
    assert result["status"] == "success"
    return result["data"]["result"]


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--loki-only", action="store_true")
    args = parser.parse_args()
    dashboard = json.loads(Path("grafana/dashboards/vk19.json").read_text(encoding="utf-8"))
    panels = {p["id"]: p for p in dashboard["panels"]}
    assert len(panels) == len(dashboard["panels"])
    assert dashboard["uid"] == "vk19"
    assert dashboard["timezone"] == "Europe/Moscow" and dashboard["time"]["from"] == "now-24h"
    timeline = panels[61]["targets"][0]
    assert timeline["maxLines"] == 1000 and "selection_log_" not in timeline["expr"]
    for panel_id in (74, 107, 108):
        tasks = panels[panel_id]["targets"][0]
        sql = tasks["rawSql"]
        assert r"\n" not in sql
        assert "${__from}" in sql and "${__to}" in sql
        assert tasks["datasource"]["uid"] == "vk19-tasks" and "$" not in render(sql)
        if args.live:
            check_tasks(panel_id, tasks)
    assert 'outcome="processing"' in panels[68]["targets"][0]["expr"]
    assert 'count(sum by (task_key)' in panels[69]["targets"][0]["expr"]
    assert 'class="2xx"' in panels[70]["targets"][0]["expr"]
    assert 'context.validation' in panels[35]["targets"][0]["expr"]
    assert any('result="draft"' in t["expr"] for t in panels[31]["targets"])
    for panel_id, metric, labels in [
        (71, "vk19_publications", ("complete", "incomplete", "legacy", "cancelled", "skipped")),
        (72, "vk19_publication_delays", ("blocked", "stale_dispatch", "unconfirmed", "overdue_loop")),
        (73, "vk19_publication_oldest_delay_seconds", ("blocked", "stale_dispatch", "unconfirmed", "overdue_loop")),
    ]:
        targets = panels[panel_id]["targets"]
        assert len(targets) == len(labels)
        for label in labels:
            assert any(metric in t["expr"] and f'="{label}"' in t["expr"] for t in targets)
    occupied = set()
    for panel in panels.values():
        pos = panel["gridPos"]
        assert 0 <= pos["x"] < pos["x"] + pos["w"] <= 24
        for y in range(pos["y"], pos["y"] + pos["h"]):
            for x in range(pos["x"], pos["x"] + pos["w"]):
                assert (x, y) not in occupied, panel["id"]
                occupied.add((x, y))
    rules = []
    failures = []
    for panel in dashboard["panels"]:
        if panel["type"] == "row" or panel["id"] in (74, 107, 108):
            continue
        found = False
        for query in panel["targets"]:
            label = str(panel["id"]) + query["refId"]
            expr = render(query["expr"])
            assert "$" not in expr, label
            is_log = query["datasource"]["type"] == "loki"
            if not is_log:
                rules.append({"record": "validation_" + label, "expr": expr})
            if not args.live and not (is_log and args.loki_only):
                continue
            try:
                rows = execute(query, expr, args.loki_only)
                print(label, len(rows), flush=True)
                found |= bool(rows)
                if panel["id"] == 27:
                    assert panel["type"] == "table"
                    assert all(r["metric"]["kind"] and r["metric"]["outcome"] in ("success", "failed")
                               for r in rows)
                if panel["id"] in (1, 46, 47, 48, 9):
                    assert len(rows) == (4 if panel["id"] == 9 else 1)
                    assert all(float(row["value"][1]) == 1 for row in rows)
                if 50 <= panel["id"] <= 55:
                    assert {r["metric"]["name"] for r in rows} == {
                        "vk19-" + name for name in ("app", "mysql", "nginx", "scheduler", "queue")}
            except (subprocess.CalledProcessError, ValueError, KeyError, AssertionError):
                failures.append(label)
        # Sparse event streams and ratios can legitimately be empty.
        if args.live and not found and panel["id"] not in (27, 33, 35, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70):
            failures.append(str(panel["id"]))
    if failures:
        raise SystemExit("Failed panel/target checks: " + ", ".join(failures))
    if not args.live and not args.loki_only:
        print(json.dumps({"groups": [{"name": "dashboard", "rules": rules}]}))


if __name__ == "__main__":
    main()
