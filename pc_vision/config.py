# pc_vision/config.py
"""
Configuration for the PC Vision MQTT publisher.
Edit these values to match your deployment environment.
"""

# ─── MQTT Broker (localhost — everything runs on this PC) ───────────
MQTT_BROKER_IP = "127.0.0.1"
MQTT_BROKER_PORT = 1883
MQTT_KEEPALIVE = 60  # seconds

# ─── Team Isolation ─────────────────────────────────────────────────
TEAM_ID = "teamalpha"
MQTT_TOPIC_MOVEMENT = f"vision/{TEAM_ID}/movement"
MQTT_TOPIC_HEARTBEAT = f"vision/{TEAM_ID}/heartbeat"

# ─── Movement Detection ────────────────────────────────────────────
# Face position thresholds relative to frame center.
# If the face center is within ±DEAD_ZONE_RATIO of frame center → CENTERED.
# Outside that → MOVE_LEFT or MOVE_RIGHT.
DEAD_ZONE_RATIO = 0.12  # 12% of frame width on each side of center

# ─── Anti-Flooding ──────────────────────────────────────────────────
# Only publish when state CHANGES, but also re-publish the current
# state at most once every MIN_PUBLISH_INTERVAL seconds (heartbeat).
MIN_PUBLISH_INTERVAL = 0.5  # seconds between forced re-publishes

# ─── Occlusion / Re-acquisition (Speaker Lost Handling) ─────────────
# When the locked speaker disappears (occlusion, leaves frame), the
# system transitions through three phases for robust re-acquisition:
#   lost <= STOPPED_GRACE_S            -> STOPPED      (brief occlusion: hold)
#   STOPPED_GRACE_S < lost <= SCAN_S   -> OUT_OF_FRAME (speaker gone)
#   lost > SCAN_S                      -> SCAN         (controlled search)
STOPPED_GRACE_S = 0.8   # hold position during brief occlusion
SCAN_DELAY_S    = 2.5   # after this long lost, begin sweeping search

# ─── Logging ────────────────────────────────────────────────────────
COMMAND_LOG_CSV = "logs/commands.csv"  # speaker id, confidence, ts, command

# ─── Camera ─────────────────────────────────────────────────────────
CAMERA_INDEX = 1  # OpenCV VideoCapture index (0=built-in, 1=external)
