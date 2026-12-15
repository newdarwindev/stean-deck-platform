"""Install pinned upstream tools from verified distribution archives."""

import base64
import concurrent.futures
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import shutil
import tempfile
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hypervisor"))
from guest import ROOT, STATE, PROFILE, ssh


def install(item):
    name, spec = item
    archive = STATE / "cache" / (name + ".tgz")
    if not archive.is_file():
        part = archive.with_suffix(".part")
        subprocess.run(
            ["curl", "-fsSL", "--retry", "4", "-o", str(part), spec["url"]], check=True
        )
        part.replace(archive)
    data = archive.read_bytes()
    if "sha256" in spec:
        valid = hashlib.sha256(data).hexdigest() == spec["sha256"]
    else:
        valid = (
            base64.b64encode(hashlib.sha512(data).digest()).decode() == spec["sha512"]
        )
    if not valid:
        raise ValueError("Archive integrity failed for " + name)
    with tarfile.open(archive) as f:
        if "members" in spec:
            install_langfuse(f, spec["members"])
            return
        binaries = [m for m in f if m.isfile() and Path(m.name).name == spec["member"]]
        if len(binaries) != 1:
            raise ValueError("Unexpected archive members for " + name)
        for role in (
            ["right", "left"]
            if name in ("k9s", "tokscale", "codex", "node")
            else ["right"]
            if name == "lazydocker"
            else ["left"]
        ):
            with (
                f.extractfile(binaries[0]) as member,
                tempfile.TemporaryFile() as stream,
            ):
                shutil.copyfileobj(member, stream)
                stream.seek(0)
                checksum = hashlib.file_digest(stream, "sha256").hexdigest()
                stream.seek(0)
                if (
                    ssh(
                        PROFILE["roles"][role]["ssh"],
                        f"test ! -f /usr/local/bin/{name} || sha256sum /usr/local/bin/{name}",
                        stdout=subprocess.PIPE,
                    )
                    .stdout.decode()
                    .startswith(checksum + " ")
                ):
                    continue
                ssh(
                    PROFILE["roles"][role]["ssh"],
                    f"sudo sh -ec 'cat >/usr/local/bin/{name}.new; chmod 755 /usr/local/bin/{name}.new; mv /usr/local/bin/{name}.new /usr/local/bin/{name}'",
                    stdin=stream,
                )


def install_langfuse(archive, members):
    with tempfile.TemporaryFile() as stream:
        with tarfile.open(fileobj=stream, mode="w") as bundle:
            for name in members:
                source = archive.getmember("package/" + name)
                if not source.isfile():
                    raise ValueError("Unexpected Langfuse archive member " + name)
                target = tarfile.TarInfo("plugins/tracing/" + name)
                target.size = source.size
                target.mode = 0o644
                with archive.extractfile(source) as handle:
                    bundle.addfile(target, handle)
        for role in ("left", "right"):
            stream.seek(0)
            ssh(
                PROFILE["roles"][role]["ssh"],
                "sudo install -d /opt/stean/langfuse-marketplace && "
                "sudo tar -xf - -C /opt/stean/langfuse-marketplace",
                stdin=stream,
            )


if __name__ == "__main__":
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        list(
            pool.map(
                install,
                json.loads((ROOT / "platform/desktop-tools.json").read_text()).items(),
            )
        )
