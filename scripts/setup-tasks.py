"""One-time VPS setup. Run from the monitoring checkout with Grafana running."""
import base64
import json
from pathlib import Path
import secrets
import subprocess
from urllib.request import Request, urlopen


def grafana(data=None):
    password = Path("secrets/grafana_admin_password").read_bytes().strip()
    auth = base64.b64encode(b"admin:" + password).decode()
    request = Request("http://127.0.0.1:3000/api/datasources",
                      json.dumps(data).encode() if data else None,
                      {"Authorization": "Basic " + auth, "Content-Type": "application/json"})
    with urlopen(request, timeout=15) as response:
        return json.load(response)


if __name__ == "__main__":
    if any(ds["uid"] == "vk19-tasks" for ds in grafana()):
        raise SystemExit("Data source already exists")
    subnet = subprocess.check_output(["docker", "network", "inspect",
        "automatization-app-laravel_vk19-network", "--format", "{{(index .IPAM.Config 0).Subnet}}"],
        text=True).strip()
    if subnet != "172.18.0.0/16":
        raise SystemExit("Check the MySQL account subnet before setup")
    password = secrets.token_hex(32)
    account = "'grafana_tasks'@'172.18.0.0/16'"
    sql = f"""CREATE USER {account} IDENTIFIED BY '{password}' WITH MAX_USER_CONNECTIONS 3;
GRANT SELECT (id, publication_id, type, status, created_at, updated_at)
ON vk19.publication_tasks TO {account};
GRANT SELECT (failed_at) ON vk19.failed_jobs TO {account};"""
    subprocess.run(["docker", "exec", "-i", "vk19-mysql", "sh", "-ec",
                    'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot'],
                   input=sql, text=True, check=True, stderr=subprocess.DEVNULL)
    grafana({"uid": "vk19-tasks", "name": "VK19 Tasks", "type": "mysql", "access": "proxy",
             "url": "vk19-mysql:3306", "user": "grafana_tasks", "database": "vk19",
             "jsonData": {"database": "vk19", "timezone": "+00:00", "maxOpenConns": 3,
                          "maxIdleConns": 1, "maxIdleConnsAuto": False},
             "secureJsonData": {"password": password}})
