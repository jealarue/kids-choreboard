#!/usr/bin/env python3
"""
Kids Choreboard Backend

A Flask REST API with MQTT integration for tracking kids' chore tokens.
Designed to run in Docker on a Raspberry Pi with a kiosk display.

API Endpoints:
  GET  /                    -> Serves the kiosk UI (index.html)
  GET  /api/tokens          -> Returns all token data as JSON
  POST /api/change          -> Modify tokens: {"kid": "...", "day": "...", "delta": <int>}
  POST /api/set             -> Set tokens: {"kid": "...", "day": "...", "value": <int>}

MQTT Integration:
  Subscribes to: {MQTT_PREFIX}/command/change
  Publishes to:  {MQTT_PREFIX}/state

Environment Variables:
  MQTT_BROKER        - MQTT broker address (e.g., "mqtt" or "192.168.1.100:1883")
  MQTT_TOPIC_PREFIX  - MQTT topic prefix (default: "home/kids_choreboard")

Data Persistence:
  tokens.json in /data directory (mounted volume in Docker)
"""

from flask import Flask, jsonify, request, send_from_directory
import os
import json
import threading
import time

try:
    import paho.mqtt.client as mqtt
    MQTT_AVAILABLE = True
except ImportError:
    MQTT_AVAILABLE = False
    print("WARNING: paho-mqtt not available, MQTT features disabled")

# ============================================================================
# CONFIGURATION
# ============================================================================

DATA_DIR = os.environ.get('DATA_DIR', '/data')
TOKENS_FILE = os.path.join(DATA_DIR, 'tokens.json')
KIOSK_DIR = '/kids-choreboard/kiosk'

MQTT_BROKER = os.environ.get('MQTT_BROKER')
MQTT_PREFIX = os.environ.get('MQTT_TOPIC_PREFIX', 'home/kids_choreboard')

DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
KIDS = ['Carmen', 'Jorden', 'Lillian', 'Evelynn']

# ============================================================================
# FLASK APP
# ============================================================================

app = Flask(__name__)
token_lock = threading.Lock()
mqtt_client = None

# ============================================================================
# DATA PERSISTENCE
# ============================================================================

def load_tokens():
    """Load tokens from disk, or return default structure."""
    if os.path.exists(TOKENS_FILE):
        try:
            with open(TOKENS_FILE, 'r') as f:
                data = json.load(f)
                # Ensure all days and kids exist
                for day in DAYS:
                    if day not in data:
                        data[day] = {}
                    for kid in KIDS:
                        if kid not in data[day]:
                            data[day][kid] = 0
                return data
        except Exception as e:
            print(f"Error loading tokens: {e}")
    
    # Default structure
    return {day: {kid: 0 for kid in KIDS} for day in DAYS}


def save_tokens(tokens):
    """Persist tokens to disk."""
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(TOKENS_FILE, 'w') as f:
            json.dump(tokens, f, indent=2)
    except Exception as e:
        print(f"Error saving tokens: {e}")


# Initialize token data
_tokens = load_tokens()


def publish_state():
    """Publish current token state to MQTT."""
    if MQTT_AVAILABLE and mqtt_client and MQTT_BROKER:
        topic = f"{MQTT_PREFIX}/state"
        try:
            mqtt_client.publish(topic, json.dumps(_tokens), qos=0, retain=True)
            print(f"Published state to {topic}")
        except Exception as e:
            print(f"Error publishing state: {e}")

# ============================================================================
# HTTP API ROUTES
# ============================================================================

@app.route('/')
def serve_index():
    """Serve the kiosk UI."""
    return send_from_directory(KIOSK_DIR, 'index.html')


@app.route('/<path:filename>')
def serve_static(filename):
    """Serve static files from kiosk directory."""
    return send_from_directory(KIOSK_DIR, filename)


@app.route('/api/tokens', methods=['GET'])
def get_tokens():
    """Return all token data."""
    with token_lock:
        return jsonify(_tokens)


@app.route('/api/change', methods=['POST'])
def change_tokens():
    """
    Modify token count by delta.
    
    Request body: {"kid": "Carmen", "day": "Monday", "delta": 5}
    """
    data = request.get_json(force=True)
    kid = data.get('kid')
    day = data.get('day')
    delta = data.get('delta')
    
    if not kid or not day or delta is None:
        return jsonify({"ok": False, "error": "Required: kid, day, delta"}), 400
    
    if day not in DAYS:
        return jsonify({"ok": False, "error": f"Invalid day. Must be one of: {DAYS}"}), 400
    
    try:
        delta = int(delta)
    except (ValueError, TypeError):
        return jsonify({"ok": False, "error": "delta must be an integer"}), 400
    
    with token_lock:
        if day not in _tokens:
            _tokens[day] = {}
        
        current = _tokens[day].get(kid, 0)
        new_value = max(0, current + delta)
        _tokens[day][kid] = new_value
        
        save_tokens(_tokens)
        publish_state()
        
        print(f"Changed {kid} on {day}: {current} + {delta} = {new_value}")
        
        return jsonify({
            "ok": True,
            "kid": kid,
            "day": day,
            "previous": current,
            "delta": delta,
            "new_value": new_value
        })


@app.route('/api/set', methods=['POST'])
def set_tokens():
    """
    Set token count to specific value.
    
    Request body: {"kid": "Jorden", "day": "Tuesday", "value": 10}
    """
    data = request.get_json(force=True)
    kid = data.get('kid')
    day = data.get('day')
    value = data.get('value')
    
    if not kid or not day or value is None:
        return jsonify({"ok": False, "error": "Required: kid, day, value"}), 400
    
    if day not in DAYS:
        return jsonify({"ok": False, "error": f"Invalid day. Must be one of: {DAYS}"}), 400
    
    try:
        value = int(value)
    except (ValueError, TypeError):
        return jsonify({"ok": False, "error": "value must be an integer"}), 400
    
    with token_lock:
        if day not in _tokens:
            _tokens[day] = {}
        
        previous = _tokens[day].get(kid, 0)
        _tokens[day][kid] = max(0, value)
        
        save_tokens(_tokens)
        publish_state()
        
        print(f"Set {kid} on {day}: {previous} → {value}")
        
        return jsonify({
            "ok": True,
            "kid": kid,
            "day": day,
            "previous": previous,
            "new_value": value
        })

# ============================================================================
# MQTT INTEGRATION
# ============================================================================

def mqtt_on_connect(client, userdata, flags, rc, properties=None):
    """Callback when MQTT connects."""
    if rc == 0:
        print(f"MQTT connected to {MQTT_BROKER}")
        cmd_topic = f"{MQTT_PREFIX}/command/#"
        client.subscribe(cmd_topic)
        print(f"Subscribed to {cmd_topic}")
        publish_state()
    else:
        print(f"MQTT connection failed with code {rc}")


def mqtt_on_message(client, userdata, msg):
    """
    Handle incoming MQTT commands.
    
    Expected payload: {"action": "change", "kid": "...", "day": "...", "delta": <int>}
                  or: {"action": "set", "kid": "...", "day": "...", "value": <int>}
    """
    try:
        payload = json.loads(msg.payload.decode('utf-8'))
        action = payload.get('action')
        kid = payload.get('kid')
        day = payload.get('day')
        
        if not kid or not day or day not in DAYS:
            print(f"Invalid MQTT command: {payload}")
            return
        
        with token_lock:
            if day not in _tokens:
                _tokens[day] = {}
            
            if action == 'change' and 'delta' in payload:
                delta = int(payload['delta'])
                current = _tokens[day].get(kid, 0)
                new_value = max(0, current + delta)
                _tokens[day][kid] = new_value
                save_tokens(_tokens)
                publish_state()
                print(f"MQTT change: {kid} on {day}: {current} + {delta} = {new_value}")
                
            elif action == 'set' and 'value' in payload:
                value = max(0, int(payload['value']))
                _tokens[day][kid] = value
                save_tokens(_tokens)
                publish_state()
                print(f"MQTT set: {kid} on {day} = {value}")
                
    except Exception as e:
        print(f"Error processing MQTT message: {e}")


def start_mqtt():
    """Initialize MQTT connection in background thread."""
    global mqtt_client
    
    if not MQTT_AVAILABLE:
        print("MQTT not available (paho-mqtt not installed)")
        return
    
    if not MQTT_BROKER:
        print("MQTT_BROKER not configured, skipping MQTT")
        return
    
    try:
        host, _, port = MQTT_BROKER.partition(':')
        port = int(port) if port else 1883
        
        mqtt_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        mqtt_client.on_connect = mqtt_on_connect
        mqtt_client.on_message = mqtt_on_message
        
        mqtt_client.connect(host, port, 60)
        
        # Run MQTT loop in background thread
        mqtt_thread = threading.Thread(target=mqtt_client.loop_forever, daemon=True)
        mqtt_thread.start()
        
        print(f"MQTT thread started, connecting to {host}:{port}")
        
    except Exception as e:
        print(f"Failed to start MQTT: {e}")
        mqtt_client = None

# ============================================================================
# MAIN
# ============================================================================

if __name__ == '__main__':
    print("=" * 60)
    print("Kids Choreboard Backend")
    print("=" * 60)
    print(f"Data directory: {DATA_DIR}")
    print(f"Tokens file: {TOKENS_FILE}")
    print(f"Kiosk directory: {KIOSK_DIR}")
    print(f"MQTT Broker: {MQTT_BROKER or 'Not configured'}")
    print(f"MQTT Prefix: {MQTT_PREFIX}")
    print("=" * 60)
    
    # Start MQTT if configured
    start_mqtt()
    
    # Start Flask server
    app.run(host='0.0.0.0', port=5000, debug=False)
