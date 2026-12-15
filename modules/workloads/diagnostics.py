"""Provision the diagnostics project through the pinned Langfuse web application."""

import base64
from http.cookiejar import CookieJar, MozillaCookieJar
from pathlib import Path
import os
from tempfile import NamedTemporaryFile
import json
import subprocess
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener
from urllib.request import urlopen

from bootstrap import ensure

ORIGIN = "https://localhost:8443"
SECRET = "otel-diagnostics"
PROJECT_NAME = "Diagnostics"


def secret(name):
    output = subprocess.check_output(
        [
            "kubectl",
            "-n",
            "stean",
            "get",
            "secret",
            name,
            "--ignore-not-found",
            "-o",
            "json",
        ]
    )
    return (
        {
            key: base64.b64decode(value).decode()
            for key, value in json.loads(output)["data"].items()
        }
        if output.strip()
        else {}
    )


def request(client, path, data=None, content_type="application/json", headers=None):
    req = Request(
        ORIGIN + path,
        data=data,
        headers={"Content-Type": content_type, **(headers or {})},
    )
    try:
        with client(req, timeout=20) as response:
            return json.load(response)
    except HTTPError as error:
        raise RuntimeError(f"Langfuse {path} returned HTTP {error.code}") from error


def mutation(client, procedure, data):
    response = request(
        client,
        "/api/trpc/" + procedure,
        json.dumps({"json": data}).encode(),
    )
    if "error" in response:
        raise RuntimeError(f"Langfuse procedure failed: {procedure}")
    return response["result"]["data"]["json"]


def sign_in(operator, jar):
    client = build_opener(HTTPCookieProcessor(jar)).open
    csrf = request(client, "/api/auth/csrf")["csrfToken"]
    request(
        client,
        "/api/auth/callback/credentials",
        urlencode(
            {
                "csrfToken": csrf,
                "email": operator["USER_EMAIL"],
                "password": operator["USER_PASSWORD"],
                "callbackUrl": ORIGIN,
                "json": "true",
            }
        ).encode(),
        "application/x-www-form-urlencoded",
    )
    session = request(client, "/api/auth/session")
    return client, session


def write_browser_profiles(operator, diagnostic_project):
    """Publish independent native web sessions for the isolated operator."""
    directory = Path("/home/operator/.config/stean")
    owner = directory.stat()
    urls = {
        "diagnostics": f"{ORIGIN}/project/{diagnostic_project}/traces",
        "sessions": f"{ORIGIN}/project/{operator['PROJECT_ID']}/sessions",
    }
    for name in urls:
        jar = MozillaCookieJar()
        _, session = sign_in(operator, jar)
        if not session.get("user"):
            raise RuntimeError("Langfuse browser sign-in failed")
        for cookie in jar:
            if not cookie.domain_specified and cookie.domain == "localhost.local":
                cookie.domain = "localhost"
            if cookie.has_nonstandard_attr("HttpOnly"):
                cookie.set_nonstandard_attr("HTTPOnly", "")
        with NamedTemporaryFile(dir=directory, delete=False) as temp:
            path = Path(temp.name)
        try:
            jar.save(str(path), ignore_discard=True)
            os.chown(path, owner.st_uid, owner.st_gid)
            path.replace(directory / (name + ".cookies"))
        finally:
            path.unlink(missing_ok=True)
    with NamedTemporaryFile(mode="w", dir=directory, delete=False) as temp:
        json.dump(urls, temp)
        os.fchown(temp.fileno(), owner.st_uid, owner.st_gid)
        path = Path(temp.name)
    path.replace(directory / "browser.json")


def provision():
    credentials = secret(SECRET)
    if not credentials:
        operator = secret("stean-project")
        client, session = sign_in(operator, CookieJar())
        org = next(
            item
            for item in session["user"]["organizations"]
            if item["id"] == operator["ORG_ID"]
        )
        project = next(
            (item for item in org["projects"] if item["name"] == PROJECT_NAME), None
        )
        if project is None:
            project = mutation(
                client,
                "projects.create",
                {
                    "orgId": org["id"],
                    "name": PROJECT_NAME,
                },
            )
        key = mutation(
            client,
            "projectApiKeys.create",
            {
                "projectId": project["id"],
                "name": "Stean diagnostics collector",
            },
        )
        token = base64.b64encode(
            (key["publicKey"] + ":" + key["secretKey"]).encode()
        ).decode()
        credentials = {"authorization": "Basic " + token, "project-id": project["id"]}
        ensure(SECRET, lambda: credentials)

    projects = request(
        urlopen,
        "/api/public/projects",
        headers={
            "Authorization": credentials["authorization"],
        },
    )["data"]
    if [item["id"] for item in projects] != [credentials["project-id"]]:
        raise RuntimeError(
            "Diagnostics collector credential has the wrong project scope"
        )

    write_browser_profiles(secret("stean-project"), credentials["project-id"])
    directory = Path("/home/operator/.config/stean")
    owner = directory.stat()
    public, private = (
        base64.b64decode(credentials["authorization"].split()[1]).decode().split(":", 1)
    )
    with NamedTemporaryFile(mode="w", dir=directory, delete=False) as output:
        json.dump(
            dict(
                origin=ORIGIN,
                project=credentials["project-id"],
                public=public,
                secret=private,
            ),
            output,
        )
        os.fchown(output.fileno(), owner.st_uid, owner.st_gid)
    Path(output.name).replace(directory / "diagnostics.json")


if __name__ == "__main__":
    provision()
