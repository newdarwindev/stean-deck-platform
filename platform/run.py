"""Execute a host command with the installation's guarded environment."""
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'modules/hypervisor'))
import installation

os.execvp(sys.argv[1], sys.argv[1:])
