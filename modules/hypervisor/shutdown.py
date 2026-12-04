"""Request an ACPI shutdown and wait before systemd stops QEMU."""
import json
from pathlib import Path
import socket
import sys
import time


def shutdown(path):
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(5)
        try:
            client.connect(str(path))
        except (FileNotFoundError, ConnectionRefusedError):
            return
        stream = client.makefile('rwb', buffering=0)
        stream.readline()
        for command in ('qmp_capabilities', 'system_powerdown'):
            stream.write((json.dumps({'execute': command}) + '\n').encode())
            while True:
                reply = json.loads(stream.readline())
                if 'return' in reply:
                    break
                if 'error' in reply:
                    raise RuntimeError(reply['error'])
    deadline = time.monotonic() + 150
    while Path(path).exists() and time.monotonic() < deadline:
        time.sleep(1)
    if Path(path).exists():
        raise TimeoutError('Guest did not complete ACPI shutdown')


if __name__ == '__main__':
    shutdown(sys.argv[1])
