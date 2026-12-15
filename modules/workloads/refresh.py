"""Upgrade only the two gateways involved in a retained telemetry upgrade."""

import json
from pathlib import Path
import subprocess
from addons import extras
from bootstrap import ensure, reader_auth, telemetry_policy
from diagnostics import provision


def plan():
    allowed = {
        ("ConfigMap", "codex-otel"),
        ("ConfigMap", "tokscale-gateway"),
        ("Deployment", "codex-otel-collector"),
        ("Deployment", "tokscale-gateway"),
    }
    result = {}
    for item in extras():
        key = item["kind"], item["metadata"]["name"]
        if key in allowed:
            result[key] = item
    if result.keys() != allowed:
        raise RuntimeError("Incomplete retained telemetry plan")
    return [result[key] for key in sorted(result)]


def main():
    resources = plan()
    base = ["kubectl", "-n", "stean"]
    # Keep the original live resources for rollback. This archive contains
    # references to Secrets, never the Secret values.
    backup = Path("/var/lib/stean/pre-split-telemetry.json")
    if not backup.exists():
        original = subprocess.check_output(
            [
                *base,
                "get",
                *[o["kind"].lower() + "/" + o["metadata"]["name"] for o in resources],
                "-o",
                "json",
            ]
        )
        with backup.open("xb") as out:
            out.write(original)
    telemetry_policy()
    ensure("tokscale-reader", reader_auth)
    provision()
    for item in resources:
        subprocess.run(
            [*base, "apply", "--server-side", "-f", "-"],
            input=json.dumps(item).encode(),
            check=True,
        )
    for name in ("codex-otel-collector", "tokscale-gateway"):
        subprocess.run(
            [*base, "rollout", "status", f"deploy/{name}", "--timeout=120s"], check=True
        )


if __name__ == "__main__":
    import os

    os.umask(0o077)
    main()
