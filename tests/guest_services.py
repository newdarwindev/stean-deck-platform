"""Run inside the left guest. Check application content and migrated data over real interfaces."""

import base64
import json
from pathlib import Path
import time
import subprocess
from urllib.error import HTTPError
from urllib.request import Request, urlopen

DEVICES = "api/users/stean-fixture/devices"
NAMES = {"Stean left", "Stean right"}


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
device_count = int(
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
assert device_count >= 2, "Both fixture devices must submit usage"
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
headers = {"Authorization": "Basic " + token}
for _ in range(8):
    devices = json.loads(get(gateway + DEVICES, headers))["devices"]
    assert {row["displayName"] for row in devices} == NAMES, devices
    assert len({row["deviceKey"] for row in devices}) == 2
    assert all(row["totalTokens"] > 0 and row["activeDays"] > 0 for row in devices)
    profile = get(gateway + "u/stean-fixture", headers).decode()
    if all(name in profile for name in NAMES):
        break
    time.sleep(2)
else:
    raise AssertionError("Tokscale did not render both devices in the native profile")

device_totals = json.loads(
    kube(
        "exec",
        "sts/tokscale-postgres",
        "--",
        "psql",
        "-U",
        "tokscale",
        "-Atc",
        """select jsonb_object_agg(device_key,tokens) from
       (select d.device_key, sum(b.tokens) tokens
        from submitted_devices d join users u on d.user_id=u.id
        join daily_breakdown b on d.id=b.submitted_device_id
        where u.username='stean-fixture' group by d.device_key) totals""",
    )
)
assert {row["deviceKey"]: row["totalTokens"] for row in devices} == device_totals
reader = Path("/home/operator/.config/stean/usage-reader")
assert reader.stat().st_mode & 0o077 == 0
auth = "Basic " + base64.b64encode(b"usage-reader:" + reader.read_bytes()).decode()
for path in ("u/stean-fixture", "api/users/another/devices"):
    try:
        get(gateway + path, {"Authorization": auth})
    except HTTPError as error:
        assert error.code == 401
    else:
        raise AssertionError("The device reader can access another route")
rows = json.loads(
    subprocess.check_output(
        [
            "runuser",
            "-u",
            "operator",
            "--",
            "python3",
            "/opt/stean/modules/monitoring/left/usage_panel.py",
            "--json",
        ]
    )
)
assert {row["name"]: row["totalTokens"] for row in rows} == {
    row["displayName"]: row["totalTokens"] for row in devices
}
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
            "persistedUsageTokens": tokens,
            "usageDevices": [
                {
                    "name": device["displayName"],
                    "id": device["deviceKey"],
                    "tokens": device["totalTokens"],
                }
                for device in devices
            ],
            "boundClaims": len(claims),
        }
    )
)
