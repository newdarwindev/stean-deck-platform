"""Read the isolated project through Langfuse's v4 observations API."""

import base64
from http.client import HTTPException
from threading import Thread
from functools import lru_cache
import ssl
import time
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from urllib.parse import quote, unquote, urlencode, urlsplit
from urllib.request import (
    HTTPRedirectHandler,
    HTTPSHandler,
    ProxyHandler,
    Request,
    build_opener,
)


FETCH_ERRORS = (OSError, HTTPException, ValueError, TypeError, KeyError)


def scan_projects(projects, pending, schedule, publish):
    """Confine state changes to the UI thread. A slow history only delays itself."""

    def collect(pid, client):
        try:
            rows = client.inventory()
        except FETCH_ERRORS:
            rows = None
        schedule(publish, pid, rows)

    for pid, client in projects.items():
        if pid not in pending:
            pending.add(pid)
            Thread(target=collect, args=(pid, client), daemon=True).start()


class NoRedirect(HTTPRedirectHandler):
    """Keep the authorization header on the enrolled private origin."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@lru_cache(maxsize=1)
def transport():
    # Projects never share credentials. Reuse only the immutable trust store
    # and stateless handlers. Building them on every poll retains cycles and
    # reloads every CA in the guest on each request.
    context = ssl.create_default_context()
    context.set_alpn_protocols(["http/1.1"])
    return build_opener(ProxyHandler({}), NoRedirect(), HTTPSHandler(context=context))


def retired_sample(row):
    # The old emitter owned these sessions. Match all three fields, never
    # a prompt, tool name or model that can appear in actual usage.
    return (
        row.get("projectId") == "conversations"
        and row.get("environment") == "codex-cli-direct"
        and row.get("sessionId") in ("session-left", "session-right")
    )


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
        with transport().open(request, timeout=5) as response:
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
        now = time.monotonic()
        # A complete scan establishes trace identity. Overlap recent pages for
        # late arrivals, and periodically rebuild to include older backfills.
        previous = getattr(self, "_snapshot", {})
        rebuild = not previous or now - getattr(self, "_full_at", 0) >= 3600
        if rebuild:
            environments = {}
        else:
            environments = {
                name: {"traces": set(item["traces"]), "latest": item["latest"]}
                for name, item in previous.items()
            }
            params["fromStartTime"] = (
                self._checked_at - timedelta(minutes=10)
            ).isoformat()
        cursors = set()
        while True:
            page = self.page("/api/public/v2/observations?" + urlencode(params))
            for row in page["data"]:
                if row["projectId"] != self.project or retired_sample(row):
                    continue
                entry = environments.setdefault(
                    row["environment"], {"traces": set(), "latest": ""}
                )
                entry["traces"].add(row["traceId"])
                entry["latest"] = max(entry["latest"], row["startTime"])
            cursor = page["meta"].get("cursor")
            if not cursor:
                self._snapshot = environments
                self._checked_at = datetime.fromisoformat(params["toStartTime"])
                if rebuild:
                    self._full_at = now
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
            and not retired_sample(r)
        ]
