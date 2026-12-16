"""Ephemeral speech and music with one GPU admission lock across both guests."""

import array
import fcntl
import hashlib
import io
import wave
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
MUSIC = json.loads((ASSETS / "music.json").read_text())
CUDA = {"piper", "kokoro", "acestep"}
MUSIC_SECONDS = 12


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


def recipe(music=False):
    assets = ("Music.Dockerfile", "music.json") if music else CONTEXT
    return hashlib.sha256(
        "".join(digest(ASSETS / name) for name in assets).encode()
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
                    "--connect-timeout",
                    "25",
                    "--max-time",
                    "2000" if "size" in entry else "240",
                    *(
                        ["--limit-rate", "3400K", "--max-filesize", str(entry["size"])]
                        if "size" in entry
                        else []
                    ),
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


def image_id(cache, music=False):
    stamp = cache / ("music-image.json" if music else "speech-image.json")
    if stamp.is_file():
        info = json.loads(stamp.read_text())
        if info["source"] == recipe(music) and re.fullmatch(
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
    stage_bundle(cache)
    stage_bundle(cache, music=True)


def stage_bundle(cache, music=False):
    family = "music" if music else "speech"
    files = MUSIC["models"] if music else MODELS
    directory = cache / family
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.is_symlink():
        raise ValueError("Expected dedicated model cache")
    for name, entry in files.items():
        model_cache(directory, name, entry)
    if set(p.name for p in directory.iterdir()) != set(files):
        raise ValueError("Unexpected files in the dedicated model directory")
    image = image_id(cache, music)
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
            for name in ("Music.Dockerfile",) if music else CONTEXT:
                file = context / ("Dockerfile" if music else name)
                shutil.copyfile(ASSETS / name, file)
                file.chmod(0o600)
            if music:
                for name, entry in MUSIC["sources"].items():
                    model_cache(context, name, entry)
                    (context / name).chmod(0o600)
            tag = f"stean-{family}:" + recipe(music)[:16]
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
                timeout=7200 if music else 1500,
            )
            image = (work / "id").read_text().strip()
            if not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
                raise RuntimeError("Unexpected image ID")
            stamp = work / "ready"
            stamp.write_text(json.dumps(dict(source=recipe(music), image=image)) + "\n")
            stamp.replace(cache / f"{family}-image.json")
    print(
        f"{family.title()} image {image[:19]} and {len(files)} model files verified",
        flush=True,
    )


def gpu_ready(reserve, music=False):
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
    if memory < reserve + (1792 if music else 1536):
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
    return free >= (5200 if music else 3072) and used < 65


def container(cache, image, music=False):
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", image):
        raise ValueError("Missing approved image")
    cmd = [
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
        "--memory=1536m" if music else "--memory=1500m",
        "--memory-swap=1536m" if music else "--memory-swap=1500m",
        "--pids-limit=96",
        "--cpus=2" if music else "--cpus=1.5",
        "--mount",
        f"type=bind,source={cache / ('music' if music else 'speech')},target=/models,readonly",
    ]
    if music:
        return cmd + [
            "--tmpfs",
            "/tmp:rw,noexec,nodev,nosuid,size=64m,mode=1777",
            image,
        ]
    return cmd + [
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


def compose(entry, text):
    """Music prompting is data on stdin. No shell arguments or external model names."""
    model = "acestep-v15-" + entry["voice"] + "-Q4_K_M.gguf"
    if model not in MUSIC["models"]:
        raise ValueError("Unregistered music checkpoint")
    return dict(
        task_type="text2music",
        caption=text,
        lyrics="[Instrumental]",
        duration=MUSIC_SECONDS,
        seed=int.from_bytes(hashlib.sha256(text.encode()).digest()[:4], "big") >> 1,
        synth_model=model,
        inference_steps=entry["steps"],
        shift=1 if entry["voice"] == "sft" else 3,
        guidance_scale=1.0,
        output_format="wav16",
        peak_clip=0,
    )


def instrumental(result, model):
    if result.stderr.strip().splitlines()[-1:] != [("CUDA0 " + model).encode()]:
        raise RuntimeError("Cannot verify CUDA music model")
    size = MUSIC_SECONDS * 48000
    if not 4 * size <= len(result.stdout) <= 4 * size + 4096:
        raise RuntimeError("Unexpected music length")
    try:
        with wave.open(io.BytesIO(result.stdout)) as music:
            if (
                music.getnchannels(),
                music.getsampwidth(),
                music.getframerate(),
                music.getnframes(),
            ) != (2, 2, 48000, size):
                raise RuntimeError("Unexpected music format")
            audio = array.array("h", music.readframes(size))
    except (wave.Error, EOFError) as error:
        raise RuntimeError("Invalid music") from error
    if len(audio) != 2 * size or max(audio) < 40 or min(audio) > -40:
        raise RuntimeError("Empty music")
    # Tame full-scale peaks and fade the short preview at each end without
    # touching the user's mixer settings. Keep both stereo channels distinct.
    for i in range(0, len(audio), 2):
        scale = min(1, (len(audio) - 2 - i) / 38400, i / 2400) * 0.28
        audio[i] = int(audio[i] * scale)
        audio[i + 1] = int(audio[i + 1] * scale)
    return 48000, audio.tobytes()


def synthesize(cache, reserve, voice, text):
    if not valid(voice, text):
        raise ValueError("Invalid speech request")
    entry = VOICES[voice]
    gpu = entry["engine"] in CUDA
    music = entry["engine"] == "acestep"
    message = (
        compose(entry, text)
        if music
        else dict(text=text, voice=entry["voice"], engine=entry["engine"])
    )
    data = json.dumps(message, ensure_ascii=False).encode()
    with (cache / ("speech-gpu.lock" if gpu else "speech-cpu.lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if gpu:
            image = image_id(cache, music)
            if not image:
                raise RuntimeError("Missing GPU model")
            if not gpu_ready(reserve, music):
                raise BlockingIOError("Host reserve")
            cmd = container(cache, image, music)
        else:
            cmd = [sys.executable, "-B", str(HERE / "cpu.py")]
        result = subprocess.run(
            cmd,
            input=data,
            capture_output=True,
            timeout=70 if music else 42 if gpu else 8,
            check=True,
        )
    if music:
        return instrumental(result, message["synth_model"])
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
