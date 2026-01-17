# Voice Assistant

Offline voice assistant using:
- Picovoice Porcupine (wake word)
- OpenAI Whisper (speech-to-text)
- PipeWire audio (pw-cat / pw-record)
- MQTT output

## Wake Word (Porcupine)

This repo does NOT include a `.ppn` file.

1. Create a Picovoice account and get an Access Key.
2. Download or generate a wake-word `.ppn` for Raspberry Pi. (https://picovoice.ai/)
3. Place it here:

voice/hey-wakeword.ppn

Or set an environment variable:

PICO_PPN_PATH=/absolute/path/to/your.ppn

## Environment Variables

PICOVOICE_ACCESS_KEY=...
PICO_PPN_PATH=/absolute/path/to/your.ppn   (optional) ex: home/user/kids-choreboard/voice/hey-wakeword.ppn
MQTT_HOST=192.168.x.x                      (your pi ip Address)
MQTT_PORT=1883
MQTT_TOPIC=home/kids_choreboard/command/change

## System Dependencies (Raspberry Pi OS)

sudo apt update
sudo apt install -y pipewire pipewire-audio-client-libraries portaudio19-dev

## Install (Python venv)

python3 -m venv ~/kids-voice-venv
source ~/kids-voice-venv/bin/activate
pip install -r requirements.txt

## Run

source ~/kids-voice-venv/bin/activate
python voice_tokens.py
