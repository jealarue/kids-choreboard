#!/usr/bin/env python3
import os
import re
import time
import json
import subprocess
import numpy as np
import soundfile as sf
import whisper
import pvporcupine
import paho.mqtt.client as mqtt
from difflib import get_close_matches

# =====================
# CONFIG
# =====================

MQTT_HOST = "192.168.4.212"
MQTT_PORT = 1883
MQTT_TOPIC = "home/kids_choreboard/command/change"

KIDS = ["carmen", "evelynn", "jorden", "lillian"]

NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10
}

SAMPLE_RATE = 16000
RECORD_SECONDS = 3.0
WHISPER_MODEL = "tiny.en"

PPN_PATH = "/kids-choreboard/voice/hey-pico_en_raspberry-pi_v4_0_0.ppn"
TEMP_WAV = "/tmp/voice_cmd.wav"

# =====================
# WAKE WORD (Porcupine via PipeWire)
# =====================

def wait_for_wake_word(porcupine):
    # Read raw PCM from default PipeWire input
    cmd = [
        "pw-cat",
        "-r",
        "--format", "s16",
        "--rate", str(porcupine.sample_rate),
        "--channels", "1",
        "-"
    ]

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0
    )

    frame_bytes = porcupine.frame_length * 2  # int16 mono
    try:
        print("Idle. Waiting for wake word.")
        while True:
            data = proc.stdout.read(frame_bytes)
            if not data or len(data) < frame_bytes:
                err = proc.stderr.read().decode(errors="ignore")
                raise RuntimeError(f"pw-cat audio stream ended/starved. stderr: {err}")

            pcm = np.frombuffer(data, dtype=np.int16)
            if porcupine.process(pcm) >= 0:
                print("Wake word detected")
                return
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()

# =====================
# AUDIO RECORDING (PipeWire -> WAV)
# =====================

def record_audio():
    # timeout exit code is 124. Accept it.
    result = subprocess.run(
        [
            "timeout", str(RECORD_SECONDS),
            "pw-record",
            "--rate", str(SAMPLE_RATE),
            "--channels", "1",
            TEMP_WAV
        ],
        capture_output=True,
        text=True
    )

    if result.returncode not in (0, 124):
        print(f"Recording failed: rc={result.returncode} stderr={result.stderr.strip()}")
        return None

    if not os.path.exists(TEMP_WAV):
        print("Recording failed: output file missing")
        return None

    audio, sr = sf.read(TEMP_WAV)
    try:
        os.remove(TEMP_WAV)
    except FileNotFoundError:
        pass

    if audio is None:
        return None

    if isinstance(audio, np.ndarray) and audio.ndim > 1:
        audio = audio[:, 0]

    audio = audio.astype(np.float32, copy=False)

    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak < 0.01:
        return None

    return audio / peak

# =====================
# NLP HELPERS
# =====================

def extract_number(text: str):
    for w, v in NUMBER_WORDS.items():
        if w in text:
            return v
    m = re.search(r"\b(\d+)\b", text)
    return int(m.group(1)) if m else None

def extract_kid(text: str):
    for word in text.split():
        match = get_close_matches(word, KIDS, n=1, cutoff=0.7)
        if match:
            return match[0]
    return None

def detect_delta(text: str):
    n = extract_number(text)
    if not n:
        return None
    if any(w in text for w in ["add", "plus", "give"]):
        return n
    if any(w in text for w in ["remove", "minus", "take", "subtract"]):
        return -n
    return None

# =====================
# MQTT
# =====================

client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)

def on_connect(client, userdata, flags, rc, properties=None):
    print("MQTT connected")

client.on_connect = on_connect
client.connect(MQTT_HOST, MQTT_PORT, 60)
client.loop_start()

# =====================
# MAIN
# =====================

def main():
    access_key = os.environ.get("PICOVOICE_ACCESS_KEY", "").strip()
    if not access_key:
        raise RuntimeError("PICOVOICE_ACCESS_KEY is not set in the service environment")

    if not os.path.exists(PPN_PATH):
        raise RuntimeError(f"Porcupine keyword file not found: {PPN_PATH}")

    porcupine = pvporcupine.create(
        access_key=access_key,
        keyword_paths=[PPN_PATH],
    )

    print("Loading Whisper...")
    model = whisper.load_model(WHISPER_MODEL)

    try:
        while True:
            wait_for_wake_word(porcupine)

            audio = record_audio()
            if audio is None:
                continue

            result = model.transcribe(
                audio,
                language="en",
                fp16=False,
                condition_on_previous_text=False,
                initial_prompt="Add or remove tokens for Carmen, Evelynn, Jorden, Lillian."
            )

            text = (result.get("text") or "").lower().strip()
            text = re.sub(r"[^\w\s]", "", text)
            print("Heard:", repr(text))

            kid = extract_kid(text)
            delta = detect_delta(text)

            if not kid or delta is None:
                print("Ignored: incomplete command")
                continue

            payload = {
                "action": "change",
                "kid": kid.capitalize(),
                "day": time.strftime("%A"),
                "delta": int(delta),
            }

            client.publish(MQTT_TOPIC, json.dumps(payload), qos=1)
            print("Published:", payload)

            time.sleep(0.25)

    finally:
        porcupine.delete()

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    finally:
        client.loop_stop()
        client.disconnect()
