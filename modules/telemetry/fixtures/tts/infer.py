"""One request per networkless GPU container. Write mono s16le to stdout."""

import json
import struct
import sys
import unicodedata

import numpy as np
import onnxruntime as ort
from kokoro_onnx import Kokoro


PIPER = {
    "de_DE-thorsten-low": "de",
    "fr_FR-siwis-low": "fr-fr",
    "en_US-ljspeech-medium": "en-us",
}


def piper(session, voice, text):
    import espeakng_loader
    from phonemizer.backend import EspeakBackend
    from phonemizer.backend.espeak.wrapper import EspeakWrapper

    with open(f"/models/{voice}.onnx.json", encoding="utf-8") as stream:
        info = json.load(stream)
    EspeakWrapper.set_library(espeakng_loader.get_library_path())
    EspeakWrapper.set_data_path(espeakng_loader.get_data_path())
    backend = EspeakBackend(PIPER[voice], preserve_punctuation=True, with_stress=True)
    line = backend.phonemize([text], strip=True)[0]
    # A start symbol, blank-separated IPA code points and one end symbol.
    keys = info["phoneme_id_map"]
    ids = keys["^"] + keys["_"]
    for phoneme in unicodedata.normalize("NFD", line):
        if phoneme in keys:
            ids += keys[phoneme] + keys["_"]
    if not 4 <= len(ids) <= 1152:
        sys.exit("Unsupported speech length")
    ids += keys["$"]
    params = info["inference"]
    inputs = {
        "input": np.array([ids], dtype=np.int64),
        "input_lengths": np.array([len(ids)], dtype=np.int64),
        "scales": np.array(
            [params[k] for k in ("noise_scale", "length_scale", "noise_w")],
            dtype=np.float32,
        ),
    }
    return session.run(None, inputs)[0].flatten(), info["audio"]["sample_rate"]


def main():
    request = json.loads(sys.stdin.buffer.read(4096))
    text, voice = request["text"], request["voice"]
    if not 0 < len(text) <= 240 or (
        voice not in PIPER and not voice.startswith(("af_", "am_", "bf_", "bm_"))
    ):
        sys.exit("Unsupported voice or length")
    ort.set_default_logger_severity(3)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.log_severity_level = 3
    options.enable_profiling = True
    options.profile_file_prefix = "/tmp/speech"
    session = ort.InferenceSession(
        f"/models/{voice}.onnx"
        if voice in PIPER
        else "/models/kokoro-v1.0.fp16-gpu.onnx",
        sess_options=options,
        providers=[
            (
                "CUDAExecutionProvider",
                {
                    "device_id": 0,
                    "gpu_mem_limit": 1073741824,
                    "arena_extend_strategy": "kSameAsRequested",
                    "cudnn_conv_algo_search": "HEURISTIC",
                },
            ),
            "CPUExecutionProvider",
        ],
    )
    if "CUDAExecutionProvider" not in session.get_providers():
        sys.exit("No CUDA provider")
    if voice in PIPER:
        wave, rate = piper(session, voice, text)
    else:
        engine = Kokoro.from_session(session, "/models/voices-v1.0.bin")
        wave, rate = engine.create(
            text, voice=voice, lang="en-gb" if voice.startswith("b") else "en-us"
        )
    with open(session.end_profiling(), encoding="utf-8") as stream:
        count = sum(
            item.get("args", {}).get("provider") == "CUDAExecutionProvider"
            for item in json.load(stream)
        )
    if (
        not count
        or rate not in (16000, 22050, 24000)
        or np.max(np.abs(wave)) < 0.005
        or not 1200 <= len(wave) <= rate * 45
        or not np.all(np.isfinite(wave))
    ):
        sys.exit("No verified GPU waveform")
    print(f"CUDA kernels={count} samples={len(wave)} rate={rate}", file=sys.stderr)
    sys.stdout.buffer.write(struct.pack(">I", rate))
    sys.stdout.buffer.write((np.clip(wave, -1, 1) * 30000).astype("<i2").tobytes())


if __name__ == "__main__":
    main()
