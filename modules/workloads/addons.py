"""Application-specific network, storage, telemetry and TLS integrations."""

import hashlib
import json
from pathlib import Path

NS = "stean"


def obj(kind, name, spec, api="v1"):
    return {
        "apiVersion": api,
        "kind": kind,
        "metadata": {"name": name, "namespace": NS},
        "spec": spec,
    }


def service(name, selector, port):
    return obj(
        "Service",
        name,
        {
            "selector": selector,
            "ports": [{"name": "tcp", "port": port, "targetPort": port}],
        },
    )


def env(name, value=None, secret=None):
    if secret:
        return {
            "name": name,
            "valueFrom": {"secretKeyRef": {"name": secret[0], "key": secret[1]}},
        }
    return {"name": name, "value": value}


def container(name, port):
    return {
        "name": name,
        "image": "localhost/stean/" + name + ":locked",
        "imagePullPolicy": "Never",
        "ports": [{"containerPort": port}],
        "resources": {"requests": {"cpu": "50m", "memory": "64Mi"}},
    }


def deploy(name, c):
    labels = {"app": name}
    return obj(
        "Deployment",
        name,
        {
            "replicas": 1,
            "strategy": {"type": "Recreate"},
            "selector": {"matchLabels": labels},
            "template": {
                "metadata": {"labels": labels},
                "spec": {"automountServiceAccountToken": False, "containers": [c]},
            },
        },
        "apps/v1",
    )


def volume(pod, c, name, source, path):
    pod.setdefault("volumes", []).append({"name": name, **source})
    c.setdefault("volumeMounts", []).append({"name": name, "mountPath": path})


def config(name, data):
    return {
        "apiVersion": "v1",
        "kind": "ConfigMap",
        "metadata": {"namespace": NS, "name": name},
        "data": data,
    }


def tls_proxy(name, port, upstream):
    c = container("caddy", port)
    c.update(
        command=["caddy"],
        args=["run", "--config", "/etc/stean/Caddyfile", "--adapter", "caddyfile"],
    )
    body = (
        "{\n admin off\n auto_https off\n}\n:"
        + str(port)
        + " {\n tls /tls/tls.crt /tls/tls.key\n"
    )
    if name == "tokscale-gateway":
        body += """
 @devices {
  path /api/users/stean-fixture/devices
  method GET HEAD
 }
 handle @devices {
  basic_auth {
   owner {$PASSWORD_HASH}
   usage-reader {$READER_HASH}
  }
  reverse_proxy UPSTREAM
 }
 handle {
  respond /healthz 200
  @ui not path /healthz /api/submit /api/auth/token /api/auth/github/callback
  basic_auth @ui {
   owner {$PASSWORD_HASH}
  }
  reverse_proxy UPSTREAM
 }
""".replace("UPSTREAM", upstream)
        c["env"] = [
            env("PASSWORD_HASH", secret=("tokscale-auth", "gateway-hash")),
            env("READER_HASH", secret=("tokscale-reader", "hash")),
        ]
    elif name == "homarr-native-tls":
        body += " handle /deck/overview.html {\n root * /srv\n file_server\n }\n"
        body += " handle {\n reverse_proxy " + upstream + "\n }\n"
    else:
        body += " reverse_proxy " + upstream + "\n"
    cm = config(name, {"Caddyfile": body + "}\n"})
    return c, cm


def attach_tls(obj_):
    name = obj_["metadata"]["name"]
    port = 8443 if name == "langfuse-web" else 8444
    proxy = "langfuse-native-tls" if port == 8443 else "homarr-native-tls"
    pod = obj_["spec"]["template"]["spec"]
    c, cm = tls_proxy(proxy, port, "127.0.0.1:" + ("3000" if port == 8443 else "7575"))
    volume(pod, c, "proxy-config", {"configMap": {"name": proxy}}, "/etc/stean")
    volume(pod, c, "proxy-cert", {"secret": {"secretName": "apps-tls"}}, "/tls")
    if name == "homarr-workload":
        volume(
            pod,
            c,
            "deck-overview",
            {
                "hostPath": {
                    "path": "/var/lib/stean-health/public",
                    "type": "DirectoryOrCreate",
                }
            },
            "/srv/deck",
        )
        c["volumeMounts"][-1]["readOnly"] = True
    pod["containers"].append(c)
    return [cm, service(proxy, obj_["spec"]["selector"]["matchLabels"], port)]


def telemetry_env(endpoint, conversation_secret):
    return [
        env("LANGFUSE_TRACES_ENDPOINT", endpoint + "/api/public/otel/v1/traces"),
        env(
            "LANGFUSE_CONVERSATION_AUTHORIZATION",
            secret=(conversation_secret, "authorization"),
        ),
        env(
            "LANGFUSE_DIAGNOSTIC_AUTHORIZATION",
            secret=("otel-diagnostics", "authorization"),
        ),
        {
            "name": "STEAN_TRACE_START_NS",
            "valueFrom": {
                "configMapKeyRef": {"name": "stean-telemetry-policy", "key": "start-ns"}
            },
        },
    ]


def telemetry_annotation(configuration):
    return {
        "stean.invalid/collector-config": hashlib.sha256(
            configuration.encode()
        ).hexdigest()
    }


def database():
    c = container("tokscale-postgres", 5432)
    c["env"] = [
        env("POSTGRES_PASSWORD", secret=("tokscale-db", "password")),
        env("POSTGRES_USER", "tokscale"),
        env("POSTGRES_DB", "tokscale"),
        env("PGDATA", "/data/postgres"),
    ]
    c["args"] = [
        "postgres",
        "-c",
        "ssl=on",
        "-c",
        "ssl_cert_file=/tls/tls.crt",
        "-c",
        "ssl_key_file=/tls/tls.key",
    ]
    d = deploy("tokscale-postgres", c)
    d["kind"] = "StatefulSet"
    d["spec"].pop("strategy")
    d["spec"]["serviceName"] = "tokscale-postgres"
    pod = d["spec"]["template"]["spec"]
    pod["securityContext"] = {"fsGroup": 70}
    volume(
        pod,
        c,
        "db-tls",
        {"secret": {"secretName": "db-tls", "defaultMode": 0o440}},
        "/tls",
    )
    d["spec"]["volumeClaimTemplates"] = [
        {
            "metadata": {"name": "database"},
            "spec": {
                "storageClassName": "stean-retain",
                "accessModes": ["ReadWriteOnce"],
                "resources": {"requests": {"storage": "4Gi"}},
            },
        }
    ]
    c["volumeMounts"].append({"name": "database", "mountPath": "/data"})
    return d


def extras():
    db = database()
    hub = container("tokscale-hub", 3000)
    hub["env"] = [
        env("DATABASE_URL", secret=("tokscale-db", "url")),
        env("DATABASE_SSL", "verify-full"),
        env("DATABASE_CA_FILE", "/database-ca/ca.crt"),
        env("APP_URL", "https://left:8445"),
        env("CSRF_ALLOWED_ORIGINS", "https://left:8445"),
        env("GITHUB_CLIENT_ID", secret=("tokscale-auth", "client-id")),
        env("GITHUB_CLIENT_SECRET", secret=("tokscale-auth", "client-secret")),
        env("AUTH_SECRET", secret=("tokscale-auth", "secret")),
    ]
    hub["readinessProbe"] = {
        "httpGet": {"path": "/", "port": 3000},
        "periodSeconds": 10,
        "timeoutSeconds": 5,
    }
    app = deploy("tokscale-hub", hub)
    volume(
        app["spec"]["template"]["spec"],
        hub,
        "ca",
        {"configMap": {"name": "stean-ca"}},
        "/database-ca",
    )
    c, cm = tls_proxy("tokscale-gateway", 8445, "tokscale-hub:3000")
    gateway = deploy("tokscale-gateway", c)
    pod = gateway["spec"]["template"]["spec"]
    volume(
        pod,
        c,
        "proxy-config",
        {"configMap": {"name": "tokscale-gateway"}},
        "/etc/stean",
    )
    volume(pod, c, "proxy-cert", {"secret": {"secretName": "apps-tls"}}, "/tls")
    collector = container("codex-otel-collector", 4318)
    collector["args"] = ["--config=/stean/collector.yaml"]
    collector["readinessProbe"] = {"tcpSocket": {"port": 4318}, "periodSeconds": 2}
    collector["env"] = telemetry_env("https://langfuse-native-tls:8443", "otel-project")
    configuration = (Path(__file__).parent / "otel.yaml").read_text()
    otel = deploy("codex-otel-collector", collector)
    template = otel["spec"]["template"]
    template["metadata"]["annotations"] = telemetry_annotation(configuration)
    pod = template["spec"]
    volume(pod, collector, "ca", {"configMap": {"name": "stean-ca"}}, "/stean-ca")
    volume(pod, collector, "config", {"configMap": {"name": "codex-otel"}}, "/stean")
    volume(
        pod,
        collector,
        "queue",
        {"persistentVolumeClaim": {"claimName": "otel-queue"}},
        "/queue",
    )
    pod["securityContext"] = {"fsGroup": 10001}
    queue = obj(
        "PersistentVolumeClaim",
        "otel-queue",
        {
            "storageClassName": "stean-retain",
            "accessModes": ["ReadWriteOnce"],
            "resources": {"requests": {"storage": "1Gi"}},
        },
    )
    conf = config(
        "codex-otel",
        {"collector.yaml": configuration},
    )
    front = container("private-app-gateway", 9443)
    front["args"] = [
        "--entryPoints.private.address=:9443",
        "--providers.file.filename=/etc/stean/routes.yaml",
        "--global.checkNewVersion=false",
        "--global.sendAnonymousUsage=false",
        "--log.level=ERROR",
    ]
    frontdep = deploy("private-app-gateway", front)
    frontpod = frontdep["spec"]["template"]["spec"]
    volume(
        frontpod,
        front,
        "router",
        {"configMap": {"name": "stean-gateway"}},
        "/etc/stean",
    )
    volume(frontpod, front, "tls", {"secret": {"secretName": "apps-tls"}}, "/tls")
    routes = {
        "tls": {
            "certificates": [{"certFile": "/tls/tls.crt", "keyFile": "/tls/tls.key"}]
        },
        "http": {
            "routers": {
                "board": {
                    "rule": "PathPrefix(`/`)",
                    "entryPoints": ["private"],
                    "service": "board",
                    "tls": {},
                }
            },
            "services": {
                "board": {
                    "loadBalancer": {
                        "servers": [{"url": "http://homarr-workload:7575"}]
                    }
                }
            },
        },
    }
    docs = [
        db,
        app,
        gateway,
        cm,
        otel,
        conf,
        queue,
        frontdep,
        config("stean-gateway", {"routes.yaml": json.dumps(routes)}),
        service("private-app-gateway", {"app": "private-app-gateway"}, 9443),
    ]
    for name, port in [
        ("tokscale-postgres", 5432),
        ("tokscale-hub", 3000),
        ("tokscale-gateway", 8445),
        ("codex-otel-collector", 4318),
    ]:
        docs.append(service(name, {"app": name}, port))
    return docs
