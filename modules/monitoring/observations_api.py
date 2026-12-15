"""Read the isolated project through Langfuse's v4 observations API."""

import base64
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from urllib.parse import quote, unquote, urlencode, urlsplit
from urllib.request import Request, urlopen


class Project:
    def __init__(self, filename="monitor.json"):
        config = json.loads((Path.home() / ".config/stean" / filename).read_text())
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

    def page(self, path):
        request = Request(
            self.origin + path, headers={"Authorization": "Basic " + self.auth}
        )
        with urlopen(request, timeout=5) as response:
            return json.load(response)

    def get(self, path):
        return self.page(path)["data"]

    def verify(self):
        if {p["id"] for p in self.get("/api/public/projects")} != {self.project}:
            raise ValueError(
                "The installed credentials do not identify the provisioned project"
            )

    def inventory(self):
        self.verify()
        params = {
            "limit": 1000,
            "fields": "core,basic",
            "toStartTime": datetime.now(timezone.utc).isoformat(),
        }
        environments = {}
        cursors = set()
        while True:
            page = self.page("/api/public/v2/observations?" + urlencode(params))
            for row in page["data"]:
                if row["projectId"] != self.project:
                    continue
                entry = environments.setdefault(
                    row["environment"], {"traces": set(), "latest": ""}
                )
                entry["traces"].add(row["traceId"])
                entry["latest"] = max(entry["latest"], row["startTime"])
            cursor = page["meta"].get("cursor")
            if not cursor:
                return environments
            if cursor in cursors:
                raise ValueError("Repeated observation cursor")
            params["cursor"] = cursor
            cursors.add(cursor)

    def observations(self, environment="codex-cli-direct", **filters):
        self.verify()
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
