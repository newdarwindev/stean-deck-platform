"""Synthesize a single plain-text request using the host's small speech libraries."""

import ctypes as c
import json
from pathlib import Path
import struct
import sys
import tempfile
import wave


def espeak(voice, text):
    lib = c.CDLL("libespeak-ng.so.1")
    # Synchronous retrieval. No interaction with devices or a speech daemon.
    rate = lib.espeak_Initialize(2, 0, None, 0)
    if rate <= 0 or lib.espeak_SetVoiceByName(voice.encode("ascii")):
        raise RuntimeError("Unavailable eSpeak language")
    audio = bytearray()

    @c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_int, c.c_void_p)
    def receive(samples, n, events):
        if samples and n:
            if len(audio) + 2 * n > rate * 90:
                return 1
            audio.extend(c.string_at(samples, n * 2))
        return 0

    lib.espeak_SetSynthCallback(receive)
    raw = text.encode("utf-8")
    # espeakCHARS_UTF8 only. SSML and phonetic input are disabled.
    if lib.espeak_Synth(raw, c.c_size_t(len(raw) + 1), 0, 1, 0, 1, None, None):
        raise RuntimeError("Synthesis failed")
    return rate, audio


def flite(voice, text):
    if voice not in ("slt", "rms", "kal16", "awb"):
        raise ValueError("Unavailable Flite voice")
    lib = c.CDLL("libflite.so.1")
    lib.flite_init()
    model = c.CDLL(f"libflite_cmu_us_{voice}.so.1")
    register = getattr(model, f"register_cmu_us_{voice}")
    register.restype = c.c_void_p
    handle = register(None)
    if not handle:
        raise RuntimeError("Cannot load voice")
    lib.flite_text_to_speech.argtypes = [c.c_char_p, c.c_void_p, c.c_char_p]
    lib.flite_text_to_speech.restype = c.c_float
    with tempfile.TemporaryDirectory(dir="/dev/shm") as tmp:
        path = Path(tmp) / "audio.wav"
        lib.flite_text_to_speech(text.encode("utf-8"), handle, bytes(path))
        with wave.open(str(path), "rb") as source:
            if source.getnchannels() != 1 or source.getsampwidth() != 2:
                raise RuntimeError("Wrong wave format")
            rate = source.getframerate()
            return rate, source.readframes(rate * 45)


if __name__ == "__main__":
    data = json.loads(sys.stdin.buffer.read(4096))
    if not 0 < len(data["text"]) <= 240:
        sys.exit("Invalid text length")
    rate, audio = {"espeak": espeak, "flite": flite}[data["engine"]](
        data["voice"], data["text"]
    )
    sys.stdout.buffer.write(struct.pack(">I", rate))
    sys.stdout.buffer.write(audio)
