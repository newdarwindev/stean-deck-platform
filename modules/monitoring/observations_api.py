"""Read the isolated project through Langfuse's v4 observations API."""

import base64
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from urllib.parse import quote, unquote, urlencode, urlsplit
from urllib.request import Request, urlopen


class Project:
    def __init__(self):
        config = json.loads((Path.home() / ".config/stean/monitor.json").read_text())
        self.origin = config["origin"]
        if urlsplit(self.origin).scheme != "https":
            raise ValueError("The monitoring origin requires TLS")
        self.project = config.get("project", "conversations")
        self.trace_url = config.get(
            "traces", f"{self.origin}/project/{quote(self.project, safe='')}/traces"
        )
        origin, trace = urlsplit(self.origin), urlsplit(self.trace_url)
        if (trace.scheme, trace.netloc) != (origin.scheme, origin.netloc) or unquote(
            trace.path
        ) != f"/project/{self.project}/traces":
            raise ValueError(
                "The trace link must identify the configured project and origin"
            )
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
            "expandMetadata": "codex.chat_name,codex.last_reply_line",
            **filters,
        }
        rows = self.get("/api/public/v2/observations?" + urlencode(params))
        return [
            r
            for r in rows
            if r.get("projectId") == self.project
            and r.get("environment") == environment
        ]
