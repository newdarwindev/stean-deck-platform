"""Initialize fresh lab credentials, preserving each value across redeploys."""

import base64
import json
import os
from pathlib import Path
import secrets
import subprocess
import time

NS = "stean"


def apply(kind, name, **fields):
    data = dict(
        apiVersion="v1", kind=kind, metadata={"namespace": NS, "name": name}, **fields
    )
    subprocess.run(
        ["kubectl", "apply", "--server-side", "-f", "-"],
        input=json.dumps(data).encode(),
        check=True,
    )


def ensure(name, factory):
    result = subprocess.check_output(
        ["kubectl", "-n", NS, "get", "secret", name, "--ignore-not-found", "-o", "name"]
    )
    if result.strip():
        return
    values = factory()
    obj = {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {"namespace": NS, "name": name},
        "data": {k: base64.b64encode(v.encode()).decode() for k, v in values.items()},
    }
    subprocess.run(
        ["kubectl", "create", "-f", "-"], input=json.dumps(obj).encode(), check=True
    )


def random():
    return secrets.token_hex(32)


def project():
    return dict(
        ORG_ID="lab",
        ORG_NAME="Isolated Lab",
        PROJECT_ID="conversations",
        PROJECT_NAME="Conversations",
        PROJECT_PUBLIC_KEY="pk-lf-" + secrets.token_hex(16),
        PROJECT_SECRET_KEY="sk-lf-" + random(),
        USER_EMAIL="operator@stean.invalid",
        USER_NAME="Operator",
        USER_PASSWORD=random(),
    )


def storage():
    a, b = random(), random()
    identities = [
        {
            "name": "lab",
            "credentials": [{"accessKey": a, "secretKey": b}],
            "actions": ["Admin", "Read", "Write", "List", "Tagging"],
        }
    ]
    return {
        "accessKey": a,
        "secretKey": b,
        "seaweedfs_s3_config": json.dumps({"identities": identities}),
    }


def bootstrap():
    policy = subprocess.check_output(
        [
            "kubectl",
            "-n",
            NS,
            "get",
            "configmap",
            "stean-telemetry-policy",
            "--ignore-not-found",
            "-o",
            "name",
        ]
    )
    if not policy.strip():
        apply(
            "ConfigMap",
            "stean-telemetry-policy",
            data={"start-ns": str(time.time_ns())},
        )
    ensure("stean-project", project)
    ensure(
        "langfuse-bootstrap",
        lambda: {
            key: random() for key in ["salt", "encryption-key", "nextauth-secret"]
        },
    )
    ensure(
        "langfuse-postgresql-auth",
        lambda: dict(
            POSTGRES_DB="langfuse",
            USERDB_USER="langfuse",
            POSTGRES_PASSWORD=random(),
            USERDB_PASSWORD=random(),
        ),
    )
    ensure("langfuse-redis-auth", lambda: {"default": random()})
    ensure("langfuse-clickhouse-auth", lambda: {"password": random()})
    ensure("langfuse-s3-auth", storage)
    ensure("homarr-workload-encryption", lambda: {"db-encryption-key": random()})
    password = random()
    ensure(
        "tokscale-db",
        lambda: {
            "password": password,
            "url": "postgresql://tokscale:"
            + password
            + "@tokscale-postgres:5432/tokscale",
        },
    )

    def bcrypt(password):
        import ctypes

        lib = ctypes.CDLL("libcrypt.so.1")
        lib.crypt_gensalt.restype = ctypes.c_char_p
        lib.crypt.restype = ctypes.c_char_p
        salt = lib.crypt_gensalt(b"$2b$", 12, None, 0)
        hashed = lib.crypt(password.encode(), salt).decode()
        if not hashed.startswith("$2b$"):
            raise RuntimeError("bcrypt generation failed")
        return hashed

    def tok_auth():
        password = random()
        return {
            "client-id": random(),
            "client-secret": random(),
            "secret": random(),
            "gateway-password": password,
            "gateway-hash": bcrypt(password),
        }

    ensure("tokscale-auth", tok_auth)

    def reader_auth():
        password = random()
        return {"password": password, "hash": bcrypt(password)}

    ensure("tokscale-reader", reader_auth)
    certdir = Path("/var/lib/stean/certs")
    certdir.mkdir(mode=0o700, parents=True, exist_ok=True)
    ca = certdir / "ca.crt"
    ca_key = certdir / "ca.key"
    if not ca_key.exists():
        subprocess.run(
            [
                "openssl",
                "genpkey",
                "-algorithm",
                "RSA",
                "-pkeyopt",
                "rsa_keygen_bits:3072",
                "-out",
                str(ca_key),
            ],
            check=True,
            stderr=subprocess.DEVNULL,
        )
    usage = (
        subprocess.check_output(["openssl", "x509", "-in", str(ca), "-noout", "-text"])
        if ca.exists()
        else b""
    )
    if b"Certificate Sign" not in usage:
        temp = ca.with_suffix(".new")
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-new",
                "-key",
                str(ca_key),
                "-days",
                "3650",
                "-subj",
                "/CN=Stean Lab CA",
                "-addext",
                "basicConstraints=critical,CA:TRUE",
                "-addext",
                "keyUsage=critical,keyCertSign,cRLSign",
                "-out",
                str(temp),
            ],
            check=True,
        )
        temp.replace(ca)
    for name, names in [
        (
            "apps",
            "DNS:left,DNS:localhost,IP:127.0.0.1,DNS:langfuse-native-tls,DNS:homarr-native-tls",
        ),
        ("db", "DNS:tokscale-postgres,DNS:tokscale-postgres.stean.svc.cluster.local"),
    ]:
        crt = certdir / (name + ".crt")
        key = certdir / (name + ".key")
        if not crt.exists():
            csr = certdir / (name + ".csr")
            subprocess.run(
                [
                    "openssl",
                    "req",
                    "-new",
                    "-newkey",
                    "rsa:2048",
                    "-nodes",
                    "-subj",
                    "/CN=" + name,
                    "-keyout",
                    str(key),
                    "-out",
                    str(csr),
                ],
                check=True,
                stderr=subprocess.DEVNULL,
            )
            ext = certdir / (name + ".ext")
            ext.write_text(
                "subjectAltName=" + names + "\nextendedKeyUsage=serverAuth\n"
            )
            subprocess.run(
                [
                    "openssl",
                    "x509",
                    "-req",
                    "-in",
                    str(csr),
                    "-CA",
                    str(ca),
                    "-CAkey",
                    str(certdir / "ca.key"),
                    "-CAcreateserial",
                    "-days",
                    "365",
                    "-extfile",
                    str(ext),
                    "-out",
                    str(crt),
                ],
                check=True,
            )
        ensure(
            name + "-tls",
            lambda: {"tls.crt": crt.read_text(), "tls.key": key.read_text()},
        )
    apply("ConfigMap", "stean-ca", data={"ca.crt": ca.read_text()})
    prof = json.loads(
        subprocess.check_output(
            ["kubectl", "-n", NS, "get", "secret", "stean-project", "-o", "json"]
        )
    )["data"]
    auth = base64.b64encode(
        base64.b64decode(prof["PROJECT_PUBLIC_KEY"])
        + b":"
        + base64.b64decode(prof["PROJECT_SECRET_KEY"])
    ).decode()
    ensure("otel-project", lambda: {"authorization": "Basic " + auth})
    dest = Path("/home/operator/.config/stean")
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / "monitor.json"
    target.write_text(
        json.dumps(
            dict(
                origin="https://localhost:8443",
                project=base64.b64decode(prof["PROJECT_ID"]).decode(),
                public=base64.b64decode(prof["PROJECT_PUBLIC_KEY"]).decode(),
                secret=base64.b64decode(prof["PROJECT_SECRET_KEY"]).decode(),
            )
        )
    )
    subprocess.run(["chown", "-R", "operator:operator", str(dest)], check=True)
    subprocess.run(
        [
            "install",
            "-m",
            "0644",
            str(ca),
            "/usr/local/share/ca-certificates/stean-ca.crt",
        ],
        check=True,
    )
    subprocess.run(["update-ca-certificates"], check=True)


if __name__ == "__main__":
    os.umask(0o077)
    bootstrap()
