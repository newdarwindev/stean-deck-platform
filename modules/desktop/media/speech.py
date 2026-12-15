"""Short-lived CPU or CUDA speech, with a single GPU admission lock across guests."""

import array
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ASSETS = HERE.parents[1] / "telemetry/fixtures/tts"
VOICES = json.loads((ASSETS / "index.json").read_text(encoding="utf-8"))
MODELS = json.loads((ASSETS / "models.json").read_text(encoding="utf-8"))
CONTEXT = ("Dockerfile", "requirements.txt", "infer.py")
CUDA = {"piper", "kokoro"}


def valid(voice, text):
    return (
        isinstance(voice, str)
        and voice in VOICES
        and isinstance(text, str)
        and 0 < len(text) <= 240
        and bool(text.strip())
        and text.isprintable()
    )


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def recipe():
    return hashlib.sha256(
        "".join(digest(ASSETS / name) for name in CONTEXT).encode()
    ).hexdigest()


def model_cache(directory, name, entry):
    if Path(name).name != name or not re.fullmatch(r"[a-zA-Z0-9._-]+", name):
        raise ValueError("Invalid model name")
    file = directory / name
    if not file.exists():
        with tempfile.TemporaryDirectory(dir=directory.parent) as tmp:
            path = Path(tmp) / "data"
            subprocess.run(
                [
                    "curl",
                    "--proto",
                    "=https",
                    "-fsSL",
                    "--retry",
                    "3",
                    "--max-time",
                    "240",
                    "-o",
                    path,
                    entry["url"],
                ],
                check=True,
            )
            if digest(path) != entry["sha256"]:
                raise ValueError("Invalid speech model")
            path.replace(file)
    if file.is_symlink() or digest(file) != entry["sha256"]:
        raise ValueError(f"Unexpected data in {file}. Preserving the local copy.")


def image_id(cache):
    stamp = cache / "speech-image.json"
    if stamp.is_file():
        info = json.loads(stamp.read_text())
        if info["source"] == recipe() and re.fullmatch(
            r"sha256:[a-f0-9]{64}", info["image"]
        ):
            return info["image"]
    return None


def stage(cache):
    if not shutil.which("pw-play"):
        print("Audio unavailable without a PipeWire playback client")
        return
    if not all(shutil.which(name) for name in ("docker", "nvidia-smi")):
        print("Using CPU speech only")
        return
    directory = cache / "speech"
    directory.mkdir(mode=0o700, exist_ok=True)
    for name, entry in MODELS.items():
        model_cache(directory, name, entry)
    if set(p.name for p in directory.iterdir()) != set(MODELS):
        raise ValueError("Unexpected files in the dedicated model directory")
    image = image_id(cache)
    if (
        not image
        or subprocess.run(
            ["docker", "image", "inspect", image], capture_output=True
        ).returncode
    ):
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            work = Path(tmp)
            context = work / "context"
            context.mkdir()
            for name in CONTEXT:
                file = context / name
                shutil.copyfile(ASSETS / name, file)
                file.chmod(0o600)
            tag = "stean-speech:" + recipe()[:16]
            subprocess.run(
                [
                    "docker",
                    "build",
                    "--quiet",
                    "--iidfile",
                    work / "id",
                    "-t",
                    tag,
                    context,
                ],
                check=True,
                timeout=1500,
            )
            image = (work / "id").read_text().strip()
            if not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
                raise RuntimeError("Unexpected image ID")
            stamp = work / "ready"
            stamp.write_text(json.dumps(dict(source=recipe(), image=image)) + "\n")
            stamp.replace(cache / "speech-image.json")
    print(
        f"Speech image {image[:19]} and {len(MODELS)} model files verified", flush=True
    )


def gpu_ready(reserve):
    memory = (
        int(
            next(
                row.split()[1]
                for row in Path("/proc/meminfo").read_text().splitlines()
                if row.startswith("MemAvailable:")
            )
        )
        // 1024
    )
    if memory < reserve + 1536:
        return False
    line = subprocess.check_output(
        [
            "nvidia-smi",
            "-i",
            "0",
            "--query-gpu=memory.free,utilization.gpu",
            "--format=csv,noheader,nounits",
        ],
        text=True,
        timeout=3,
    )
    free, used = map(int, line.strip().split(","))
    return free >= 3072 and used < 65


def container(cache, image):
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
        raise ValueError("Missing approved image")
    return [
        "docker",
        "run",
        "--rm",
        "--pull=never",
        "-i",
        "--read-only",
        "--network=none",
        "--user",
        f"{os.getuid()}:{os.getgid()}",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--device",
        "nvidia.com/gpu=0",
        "--memory=1500m",
        "--memory-swap=1500m",
        "--pids-limit=96",
        "--cpus=1.5",
        "--mount",
        f"type=bind,source={cache / 'speech'},target=/models,readonly",
        # phonemizer loads a per-process copy of its bundled eSpeak library.
        "--tmpfs",
        "/tmp:rw,exec,nodev,nosuid,size=128m,mode=1777",
        "--entrypoint",
        "/usr/bin/timeout",
        image,
        "-k",
        "2",
        "32",
        "/usr/local/bin/python",
        "-B",
        "/opt/infer.py",
    ]


def synthesize(cache, reserve, voice, text):
    if not valid(voice, text):
        raise ValueError("Invalid speech request")
    entry = VOICES[voice]
    gpu = entry["engine"] in CUDA
    data = json.dumps(
        dict(text=text, voice=entry["voice"], engine=entry["engine"]),
        ensure_ascii=False,
    ).encode()
    with (cache / ("speech-gpu.lock" if gpu else "speech-cpu.lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if gpu:
            image = image_id(cache)
            if not image:
                raise RuntimeError("Missing GPU model")
            if not gpu_ready(reserve):
                raise BlockingIOError("Host reserve")
            cmd = container(cache, image)
        else:
            cmd = [sys.executable, "-B", str(HERE / "cpu.py")]
        result = subprocess.run(
            cmd, input=data, capture_output=True, timeout=42 if gpu else 8, check=True
        )
    data = result.stdout
    if not 2004 <= len(data) <= 4 + 48000 * 45 or len(data) % 2:
        raise RuntimeError("Unexpected audio length")
    rate = struct.unpack(">I", data[:4])[0]
    wave = array.array("h", data[4:])
    if rate not in (16000, 22050, 24000) or len(wave) > 45 * rate or max(wave) < 40:
        raise RuntimeError("Unavailable audio")
    if gpu and not re.search(
        rf"CUDA kernels=[1-9][0-9]* samples={len(wave)} rate={rate}\b".encode(),
        result.stderr,
    ):
        raise RuntimeError("Cannot verify CUDA execution")
    return rate, data[4:]
