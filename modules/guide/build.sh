#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
py=${PYTHON:-python3}
req="$here/requirements.txt"
if "$py" - "$req" <<'PY'
from importlib import metadata
import sys
try:
    with open(sys.argv[1]) as files:
        for line in files:
            name,version=line.strip().split("==")
            if metadata.version(name)!=version:sys.exit(1)
except metadata.PackageNotFoundError:
    sys.exit(1)
PY
then
    exec "$py" -B "$here/build_guide.py" "$@"
elif command -v uv >/dev/null; then
    exec uv run --no-project --with-requirements "$req" python -B "$here/build_guide.py" "$@"
fi
# Do not install build tools into the controller's global Python.
workspace=$(mktemp -d)
trap 'rm -rf "$workspace"' EXIT
"$py" -m venv "$workspace"
"$workspace/bin/python" -m pip install --disable-pip-version-check -q -r "$req"
"$workspace/bin/python" -B "$here/build_guide.py" "$@"
