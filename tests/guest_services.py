"""Run inside the left guest. Check application content and migrated data over real interfaces."""

import base64
import json
import subprocess
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def get(url, headers=None):
    with urlopen(Request(url, headers=headers or {}), timeout=15) as response:
        return response.read()


def kube(*args):
    return subprocess.check_output(["kubectl", "-n", "stean", *args])


assert json.loads(get("https://localhost:8443/api/public/ready"))
board = get("https://localhost:8444/boards/Stean-status").decode()
assert all(
    label in board
    for label in (
        "Stean-status",
        "Conversations",
        "Sessions",
        "Usage",
        "/deck/overview.html",
    )
)
overview = get("https://localhost:8444/deck/overview.html").decode()
assert all(
    label in overview
    for label in (
        "fixture-history",
        "archive",
        "Tokscale",
        "local fixture",
        "deck-runner-0",
    )
)
devices = int(
    kube(
        "exec",
        "sts/tokscale-postgres",
        "--",
        "psql",
        "-U",
        "tokscale",
        "-Atc",
        "select count(distinct b.submitted_device_id) from daily_breakdown b join submitted_devices d on d.id=b.submitted_device_id join users u on u.id=d.user_id where u.username='stean-fixture' and b.tokens>0",
    )
)
assert devices >= 2, "Both fixture devices must submit usage"
gateway = "https://localhost:8445/"
try:
    get(gateway)
except HTTPError as error:
    assert error.code == 401
else:
    raise ValueError("Anonymous access to the usage hub")
password = base64.b64decode(
    kube("get", "secret", "tokscale-auth", "-o", "jsonpath={.data.gateway-password}")
)
token = base64.b64encode(b"owner:" + password).decode()
assert b"tokscale" in get(gateway, {"Authorization": "Basic " + token}).lower()
tables = kube(
    "exec",
    "sts/tokscale-postgres",
    "--",
    "psql",
    "-U",
    "tokscale",
    "-Atc",
    "select count(*) from pg_catalog.pg_tables where schemaname='public'",
)
assert int(tables) > 0
profile = get(gateway + "u/stean-fixture", {"Authorization": "Basic " + token})
assert b"stean-fixture" in profile
tokens = int(
    kube(
        "exec",
        "sts/tokscale-postgres",
        "--",
        "psql",
        "-U",
        "tokscale",
        "-Atc",
        "select coalesce(sum(s.total_tokens),0) from submissions s join users u on u.id=s.user_id where u.username='stean-fixture'",
    )
)
assert tokens > 0, "Synthetic usage was not submitted to the private hub"
claims = json.loads(kube("get", "pvc", "-o", "json"))["items"]
assert claims and all(item["status"]["phase"] == "Bound" for item in claims)
print(
    json.dumps(
        {
            "homarrBoard": "Stean-status",
            "usageTables": int(tables),
            "usageDevices": devices,
            "persistedUsageTokens": tokens,
            "boundClaims": len(claims),
        }
    )
)
