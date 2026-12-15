"""One trusted Stop hook for Stean's interactive and scripted fixture turns."""

import json
import os
from pathlib import Path
import stat

COLLECTOR = "http://127.0.0.1:17445/v1/traces"
ORIGIN = "https://left:8443"
PLUGIN = "tracing@codex-observability-plugin"
HOOK = PLUGIN + ":hooks/hooks.json:stop:0:0"
HOOK_HASH = "sha256:69a05cbfa6984ec5f1433343b45480d5239c119e7332ae863f9865edc2efec74"
CONTENT_HASH = "sha256:f8112f4fac96878e77429ad0bda9b766822d00717df91f99dcbf6c589d0c15fd"


def enrolled(home, env):
    """Only the local, private operator enrollment may receive a transcript."""
    base = home / ".codex"
    project = base / "langfuse.json"
    if Path(env.get("CODEX_HOME", base)) != base or base.is_symlink():
        return False
    if env.get("TRACE_TO_LANGFUSE", "true").lower() not in {"true", "1"}:
        return False
    try:
        info = project.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_mode & 0o077
        ):
            return False
        config = json.loads(project.read_bytes())
        return bool(
            isinstance(config, dict)
            # Provisioning keeps raw CLI tracing off. Only the isolated
            # launcher opts in, scoped to this existing project.
            and config.get("enabled") is False
            and config.get("environment") == "codex-cli-direct"
            and config.get("base_url") == ORIGIN
            and config.get("public_key")
            and config.get("secret_key")
        )
    except (OSError, ValueError):
        return False


def overrides(host):
    if host not in {"left", "right"}:
        raise ValueError("Unknown fixture guest")
    return [
        "features.hooks=true",
        f'hooks.state={{"{HOOK}"={{enabled=true,trusted_hash="{HOOK_HASH}",'
        f'trusted_content_hash="{CONTENT_HASH}"}}}}',
        f'otel.environment="stean-fixture-{host}"',
        "otel.trace_exporter={otlp-http={"
        f'endpoint="{COLLECTOR}",protocol="binary"'
        "}}",
    ]


def trace_env(host, directory, env, *, strict=False):
    # Let the verified plugin read its own keys. Never pass keys as arguments
    # or allow an inherited endpoint or parent trace to redirect this session.
    result = {k: v for k, v in env.items() if not k.startswith("LANGFUSE_")}
    # The official hook invokes "node" by name. A minimal SSH/sudo PATH
    # excludes the pinned runtime on Kali and would silently lose the turn.
    paths = ["/usr/local/bin", "/usr/bin", "/bin", *env.get("PATH", "").split(":")]
    result.update(
        PATH=":".join(dict.fromkeys(filter(None, paths))),
        TRACE_TO_LANGFUSE="true",
        NODE_EXTRA_CA_CERTS="/usr/local/share/ca-certificates/stean-ca.crt",
        LANGFUSE_CODEX_METADATA=json.dumps(
            {"codex.host": host, "codex.directory": str(directory)}
        ),
    )
    if strict:
        result["LANGFUSE_CODEX_FAIL_ON_ERROR"] = "true"
    return result
