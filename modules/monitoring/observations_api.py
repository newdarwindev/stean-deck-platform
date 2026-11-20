"""Read the isolated project through Langfuse's v4 observations API."""

import base64
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen


class Project:
    def __init__(self):
        config = json.loads((Path.home() / ".config/stean/monitor.json").read_text())
        self.origin = config["origin"]
        if urlsplit(self.origin).scheme != "https":
            raise ValueError("The monitoring origin requires TLS")
        self.project = config.get("project", "conversations")
        self.auth = base64.b64encode(
            f"{config['public']}:{config['secret']}".encode()
        ).decode()

    def get(self, path):
        request = Request(
            self.origin + path, headers={"Authorization": "Basic " + self.auth}
        )
        with urlopen(request, timeout=5) as response:
            return json.load(response)["data"]

    def observations(self, environment="codex-cli-direct", **filters):
        if self.project not in {p["id"] for p in self.get("/api/public/projects")}:
            raise ValueError(
                "The installed credentials do not identify the provisioned project"
            )
        params = {
            "environment": environment,
            "limit": 60,
            "fromStartTime": (
                datetime.now(timezone.utc) - timedelta(days=30)
            ).isoformat(),
            "fields": "core,basic,time,io,metadata,model,usage,prompt,metrics,trace_context",
            **filters,
        }
        rows = self.get("/api/public/v2/observations?" + urlencode(params))
        return [
            r
            for r in rows
            if r.get("projectId") == self.project
            and r.get("environment") == environment
        ]
