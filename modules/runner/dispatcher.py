"""Start one isolated QEMU process per reservation and serve local runner state."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import threading
import time

import ledger


def observe(slot):
    path = Path(f"/run/stean-runner/{slot}.json")
    try:
        live = json.loads(path.read_text())
        proc = Path(f"/proc/{live['pid']}/cmdline").read_bytes().split(b"\0")
        if b"-name" in proc and live["name"].encode() in proc:
            return {"ActiveState": "active", "resource_id": live["resource_id"]}
    except (OSError, ValueError):
        pass
    return {"ActiveState": "inactive", "resource_id": None}


def command(*argv):
    subprocess.run(argv, check=True, stdout=subprocess.DEVNULL, timeout=10)


def cancelled(job_id):
    with ledger.connect() as db:
        return bool(
            ledger.one(db, "SELECT cancel_requested FROM jobs WHERE id=?", (job_id,))[
                "cancel_requested"
            ]
        )


def stop(vm):
    if vm.poll() is None:
        vm.terminate()
        try:
            vm.wait(timeout=5)
        except subprocess.TimeoutExpired:
            vm.kill()
            vm.wait()


def run_job(row):
    slot, job_id, kind = row["slot"], row["requested_job"], row["kind"]
    rid = row["id"]
    name = f"stean-slot-{slot}-{rid}"
    tap = f"sdpjob{slot}"
    runtime = Path(f"/run/stean-runner/{slot}.json")
    image = ledger.ROOT / "image"
    work = ledger.ROOT / "jobs" / rid
    work.mkdir(mode=0o700, exist_ok=True)
    overlay = work / "job.qcow2"
    serial = work / "serial.log"
    vm = None
    verdict = "failure"
    disk, canaries = None, None
    try:
        if cancelled(job_id):
            verdict = "cancelled"
            return
        # A resumed reservation keeps its IDs and gets a fresh writable disk.
        if Path(f"/sys/class/net/{tap}").exists():
            command("ip", "link", "delete", tap)
        overlay.unlink(missing_ok=True)
        serial.unlink(missing_ok=True)
        command(
            "qemu-img",
            "create",
            "-f",
            "qcow2",
            "-F",
            "raw",
            "-b",
            str(image / "base.raw"),
            str(overlay),
        )
        command("ip", "tuntap", "add", "dev", tap, "mode", "tap")
        Path(f"/proc/sys/net/ipv6/conf/{tap}/disable_ipv6").write_text("1")
        command("ip", "link", "set", "dev", tap, "up")
        addresses = (image / "canaries").read_text().split()
        checksum = (image / "payload.sha256").read_text().strip()
        if kind == "checksum-failure":
            checksum = "0" * 64
        args = [
            "qemu-system-x86_64",
            "-name",
            name,
            "-machine",
            "q35,accel=kvm:tcg",
            "-smp",
            "1",
            "-m",
            "192",
            "-nodefaults",
            "-display",
            "none",
            "-no-reboot",
            "-serial",
            f"file:{serial}",
            "-kernel",
            str(image / "kernel"),
            "-initrd",
            str(image / "initramfs.gz"),
            "-drive",
            f"file={overlay},if=none,id=job,format=qcow2",
            "-device",
            "virtio-blk-pci,drive=job",
            "-netdev",
            f"tap,id=private,ifname={tap},script=no,downscript=no",
            "-device",
            f"virtio-net-pci,netdev=private,mac=52:54:00:44:90:{slot:02x}",
            "-append",
            f"console=ttyS0 rdinit=/init panic=-1 quiet job_id={rid} "
            f"job_kind={kind} job_sha256={checksum} canary_hosts={','.join(addresses)}",
        ]
        vm = subprocess.Popen(args)
        temp = runtime.with_suffix(".new")
        temp.write_text(json.dumps({"pid": vm.pid, "name": name, "resource_id": rid}))
        temp.replace(runtime)
        ledger.transition(row, "assigned", instance_pid=vm.pid, tap=tap)
        expires = time.monotonic() + (600 if kind == "hold" else 35)
        while time.monotonic() < expires:
            exited = vm.poll() is not None
            if serial.is_file():
                lines = serial.read_bytes().splitlines()
                disk = next(
                    (
                        state
                        for state in ("pass", "fail")
                        if f"STEAN {rid} disk {state}".encode() in lines
                    ),
                    None,
                )
                canaries = next(
                    (
                        state
                        for state in ("blocked", "reachable")
                        if f"STEAN {rid} canaries {state}".encode() in lines
                    ),
                    None,
                )
            if cancelled(job_id):
                verdict = "cancelled"
                break
            if exited:
                if vm.returncode == 0 and disk == "pass" and canaries == "blocked":
                    verdict = "success"
                break
            time.sleep(0.2)
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Runner slot {slot} failed: {error}", flush=True)
    finally:
        if vm is not None:
            stop(vm)
        if (
            verdict == "failure"
            and (disk is None or canaries is None)
            and serial.is_file()
        ):
            print(f"Runner slot {slot} did not report a complete result", flush=True)
            print(serial.read_bytes()[-4096:].decode(errors="replace"), flush=True)
        runtime.unlink(missing_ok=True)
        if Path(f"/sys/class/net/{tap}").exists():
            command("ip", "link", "delete", tap)
        shutil.rmtree(work)
        ledger.transition(
            row, "destroyed", conclusion=verdict, disk=disk, canaries=canaries
        )


class Observer(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            body = self.lookup(self.path.strip("/").split("/"))
        except (ValueError, sqlite3.Error, subprocess.SubprocessError):
            self.send_error(503)
            return
        if body is None:
            self.send_error(404)
            return
        payload = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def lookup(self, path):
        if path == ["slots"]:
            return list(ledger.slots())
        if path == ["repositories"]:
            tip = subprocess.check_output(
                [
                    "git",
                    "-C",
                    str(ledger.ROOT / "repository"),
                    "log",
                    "-1",
                    "--format=%h %s",
                ],
                text=True,
                timeout=2,
            ).strip()
            return [
                {"name": ledger.REPOSITORY, "open_prs": 0, "open_issues": 0, "tip": tip}
            ]
        if len(path) != 2 or not path[1].isdecimal():
            return None
        kind, number = path[0], int(path[1])
        if kind == "slots" and number in ledger.slots():
            return observe(number)
        if kind == "runners" and number - 100 in ledger.slots():
            return ledger.runner(number - 100)
        if kind == "jobs":
            with ledger.connect() as db:
                return ledger.one(
                    db,
                    """SELECT id,run_id,name,status,conclusion,runner_id,runner_name
                                         FROM jobs WHERE id=?""",
                    (number,),
                )
        return None

    def log_message(self, *_args):
        pass


def serve():
    with ThreadingHTTPServer(ledger.ADDRESS, Observer) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with ThreadPoolExecutor(max_workers=3) as executor:
            live = {}
            while True:
                for rid, worker in list(live.items()):
                    if worker.done():
                        worker.result()
                        del live[rid]
                with ledger.connect() as db:
                    pending = db.execute("""SELECT resources.*,jobs.kind FROM resources
                           JOIN jobs ON jobs.id=resources.requested_job
                           WHERE resources.phase <> 'destroyed' ORDER BY updated""").fetchall()
                for row in pending:
                    if row["id"] not in live:
                        live[row["id"]] = executor.submit(run_job, row)
                time.sleep(0.5)


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("serve")
    commands.add_parser("initialize")
    submit = commands.add_parser("submit")
    submit.add_argument("kind", choices=ledger.JOBS)
    submit.add_argument("--slot", type=int)
    cancel = commands.add_parser("cancel")
    cancel.add_argument("job", type=int)
    args = parser.parse_args()
    if args.command == "serve":
        serve()
    elif args.command == "initialize":
        ledger.initialize()
    elif args.command == "submit":
        print(json.dumps(ledger.submit(args.kind, args.slot)))
    else:
        with ledger.connect(write=True) as db:
            result = db.execute(
                """UPDATE jobs SET cancel_requested=1
                                   WHERE id=? AND status <> 'completed'""",
                (args.job,),
            )
            if not result.rowcount:
                parser.error("Job is absent or finished")


if __name__ == "__main__":
    main()
