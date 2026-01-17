# Kids Choreboard

Components:
- backend (Flask + MQTT)
- voice assistant (Porcupine wake word + Whisper STT + MQTT)
- kiosk UI
- mosquitto config

## Repo does not include secrets or wake-word models
Do not commit:
- PICOVOICE_ACCESS_KEY
- any `.ppn` file

## Voice assistant setup (Raspberry Pi OS)
1. Create env file:
   ~/.config/kids-voice.env (see systemd/kids-voice.env.example)

2. Install venv:
   python3 -m venv ~/kids-voice-venv
   source ~/kids-voice-venv/bin/activate
   pip install -r voice/requirements.txt

3. Install user service:
   mkdir -p ~/.config/systemd/user
   cp systemd/kids-voice.service ~/.config/systemd/user/kids-voice.service
   systemctl --user daemon-reload
   systemctl --user enable --now kids-voice.service
