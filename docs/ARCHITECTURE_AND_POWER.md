# FalconEye V1 — Architecture, Power & Safety

AI-Powered Single-Speaker Face Recognition & Camera Tracking System
(BENAX Technologies integrated assessment).

---

## 1. System Block Diagram

```
        ┌──────────────────────────── PC (Vision + Control) ────────────────────────────┐
        │                                                                                │
 USB ───┤  Camera ─▶ Face Detect ─▶ Embedding ─▶ Speaker-Lock ─▶ Track ─▶ Command Gen   │
 Cam    │  (OpenCV)   (Haar/MP)     (ArcFace)    (1 identity)   (bbox)   (MOVED_LEFT...)  │
        │                                                              │       │         │
        │                                              CSV evidence log│       │ publish │
        └──────────────────────────────────────────────────┬─────────┘       │         │
                                                            │                 ▼         │
                                                   logs/commands.csv   ┌───────────────┐
                                                                       │  MQTT Broker   │
                                                                       │  Mosquitto     │
                                                                       │  :1883         │
                                                                       └───┬───────┬────┘
                                                              MQTT (Wi-Fi) │       │ MQTT
                                                                           ▼       ▼
                                                                  ┌────────────┐  ┌──────────────┐
                                                                  │  ESP8266   │  │  ws_relay    │
                                                                  │ subscriber │  │ MQTT→WebSocket│
                                                                  └─────┬──────┘  └──────┬───────┘
                                                                        │ PWM            │ WebSocket
                                                                        ▼                ▼
                                                                  ┌──────────┐    ┌────────────┐
                                                                  │  Servo   │    │ Dashboard  │
                                                                  │ (pan)    │    │ (browser)  │
                                                                  └──────────┘    └────────────┘
```

**Golden rule:** Vision computes · Devices speak MQTT · Browsers speak WebSocket · Backend relays.

---

## 2. Recognize → Track → Command Pipeline (Flowchart)

```
        ┌─────────────┐
        │  Read frame │◀───────────────────────────┐
        └──────┬──────┘                            │
               ▼                                    │
        ┌─────────────┐                             │
        │ Detect faces│  (all faces in frame)       │
        └──────┬──────┘                             │
               ▼                                    │
        ┌──────────────────┐                        │
        │ Embed + match vs │                        │
        │ enrolled speaker │                        │
        └──────┬───────────┘                        │
               ▼                                    │
        ┌──────────────────────────┐   no           │
        │ Enrolled speaker present? ├───────┐        │
        │ (similarity ≥ threshold)  │       │        │
        └──────┬───────────────────┘       ▼        │
               │ yes              ┌──────────────────┴────┐
               ▼                  │  lost ≤ 0.8s → STOPPED │
        ┌──────────────┐         │  ≤ 2.5s → OUT_OF_FRAME │
        │ Ignore other │         │  > 2.5s → SCAN (sweep) │
        │ faces; lock  │         └────────────┬──────────┘
        └──────┬───────┘                      │ publish
               ▼                              │
        ┌──────────────────────────┐         │
        │ error = face_cx - frame_cx│        │
        └──────┬───────────────────┘         │
               ▼                              │
        ┌──────────────────────────┐         │
        │ |error| ≤ deadband → CENTERED       │
        │ error < 0       → MOVED_LEFT        │
        │ error > 0       → MOVED_RIGHT       │
        └──────┬───────────────────┘          │
               ▼                              │
        ┌──────────────────────────┐          │
        │ Anti-flood (change + 0.5s)│         │
        │ Publish MQTT + log CSV    │─────────┘
        └──────────────────────────┘
```

**Commands (exam §1.2c + search):** `MOVED_LEFT`, `MOVED_RIGHT`, `CENTERED`,
`STOPPED`, `OUT_OF_FRAME`, `SCAN`.

---

## 3. Power Architecture

| Rail | Source | Feeds | Notes |
|------|--------|-------|-------|
| 5 V (logic) | PC USB / Micro-USB → ESP8266 **VIN** | ESP8266 on-board 3.3 V regulator | Powers the MCU |
| 5 V (servo) | **VIN** (shared 5 V) or separate 5 V supply | Servo **+** lead | SG90 draws 100–250 mA idle, **>600 mA stall** |
| GND (common) | — | ESP GND **and** servo GND tied together | **Mandatory common ground** |
| Signal | ESP **D5 / GPIO14** | Servo signal (orange) | 50 Hz PWM |

```
   USB 5V ──┬─────────────▶ ESP8266 VIN ──▶ (3.3V reg) ──▶ MCU
            │
            └─────────────▶ Servo  +  (red)
   GND ─────┴──── common ──▶ ESP GND  +  Servo GND (brown)
   ESP D5 (GPIO14) ───────▶ Servo signal (orange)
```

**Key rules**
- **Never power the servo from the 3.3 V pin** — it browns out the MCU and causes resets/jitter.
- Servo **+** goes to **5 V (VIN)**, not 3V3.
- **Common ground** between ESP and servo is required or the PWM is not referenced correctly.
- If the servo stalls or the ESP resets under load, give the **servo its own 5 V supply** and only share **GND** with the ESP. A **USB hub with external power** covers this in the kit.
- Add a **470–1000 µF electrolytic cap** across the servo 5 V/GND to absorb stall current spikes (recommended).

---

## 4. Safety Measures

- **Angle limits in firmware:** `setAngle()` clamps to `[0, 180]` so the gear train is never driven past its mechanical stops.
- **Smooth motion:** fixed `SERVO_STEP` (5°) per command + non-blocking `SCAN` sweep (2° / 40 ms) → no slamming, no jitter.
- **Brown-out protection:** separate servo supply + bulk capacitor (see §3) prevents MCU resets during stall current.
- **Anti-flooding:** PC publishes only on state change + 0.5 s heartbeat → the ESP and broker are never flooded.
- **Fail-safe on speaker loss:** `STOPPED`/`OUT_OF_FRAME` **hold position** (no wild motion) before a controlled `SCAN`.
- **Mechanical:** 2-DOF mount tilt is manually set and fixed; only the pan axis is motorised, limiting pinch/whip hazards.
- **Wiring:** male-to-female jumpers fully seated; signal and power kept away from the moving horn.

---

## 5. Evidence Logging

`logs/commands.csv` — one row per published command:

| iso_time | epoch | speaker_id | confidence | command |
|----------|-------|-----------|-----------|---------|
| 2026-06-12T09:34:48.224 | 1781249688.225 | Kai | 0.810 | MOVED_LEFT |

This is the verifiable audit trail (feature **e**): proves the enrolled
speaker was recognised (id + confidence) and which motor command was
issued, with timestamps. The per-session human-readable action history is
additionally written to `data/face_histories/`.
```
