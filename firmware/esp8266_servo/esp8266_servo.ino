/*
 * esp8266_servo.ino — ESP8266 Face-Tracking Servo Controller (Arduino IDE)
 *
 * Arduino equivalent of the project's MicroPython esp8266/main.py.
 *
 * Subscribes to MQTT topic  vision/<TEAM_ID>/movement  and drives a pan
 * servo based on motion-control commands published by the PC vision node
 * (BENAX exam spec command set):
 *
 *     MOVED_LEFT    -> step servo left   (pan toward speaker)
 *     MOVED_RIGHT   -> step servo right  (pan toward speaker)
 *     CENTERED      -> hold position     (speaker centered)
 *     STOPPED       -> hold position     (brief occlusion)
 *     OUT_OF_FRAME  -> hold position     (speaker gone, wait)
 *     SCAN          -> sweep slowly L<->R (controlled search to re-acquire)
 *
 * Architecture rule: MQTT only. No WebSocket / HTTP / browser.
 *
 * ─── REQUIRED LIBRARY ──────────────────────────────────────────────
 *   PubSubClient by Nick O'Leary
 *   Install via: Arduino IDE -> Tools -> Manage Libraries -> search
 *   "PubSubClient" -> Install.
 *
 * ─── BOARD SETTINGS (Tools menu) ───────────────────────────────────
 *   Board:  "NodeMCU 1.0 (ESP-12E Module)"  (or your specific ESP8266)
 *   Port:   the COM port of your board
 *
 * Edit the CONFIG block below before uploading.
 */

#include <ESP8266WiFi.h>
#include <PubSubClient.h>
#include <Servo.h>

// ─── CONFIG (matches esp8266/config.py) ────────────────────────────
// WiFi
const char* WIFI_SSID     = "MW40V_11E5";        // same Wi-Fi as the PC
const char* WIFI_PASSWORD = "raphael159";        // its password

// MQTT broker = your PC's local IP (NOT localhost / 127.0.0.1)
const char* MQTT_BROKER   = "192.168.1.200";    // PC LAN IP (Wi-Fi)
const int   MQTT_PORT     = 1883;
const char* TEAM_ID       = "teamalpha";        // must match PC & relay

// Built from TEAM_ID (don't edit)
String MQTT_TOPIC = String("vision/") + TEAM_ID + "/movement";
String CLIENT_ID  = String("esp8266_") + TEAM_ID;

// Servo
const int SERVO_PIN       = 14;   // GPIO14 = D5 on NodeMCU
const int SERVO_MIN_ANGLE = 15;   // soft limits: cheap servos grind/tremble
const int SERVO_MAX_ANGLE = 165;  // when driven to their physical end-stops
const int SERVO_CENTER    = 90;
const int SERVO_STEP      = 2;    // degrees per MOVE command (small = no overshoot)
const unsigned long TRACK_MIN_MS = 25;   // min ms between tracking steps (anti-hunting)

// SCAN (search) sweep — slow & smooth so the camera dwells long enough
// for recognition to lock before sweeping past the face.
// Speed = SCAN_STEP / SCAN_INTERVAL_MS. 1 deg every 45 ms ≈ 22 deg/s,
// a steady ~8 s per full 0->180 pass. Fine 1-deg steps = robot-smooth.
const int SCAN_STEP       = 1;    // degrees per sweep tick (fine steps = smooth)
const unsigned long SCAN_INTERVAL_MS = 30;  // ms between sweep ticks (higher = slower)

// ─── Globals ───────────────────────────────────────────────────────
WiFiClient   espClient;
PubSubClient mqtt(espClient);
Servo        servo;
int          servoAngle = SERVO_CENTER;

bool          scanning = true;    // start sweeping on boot; tracking stops it
int           scanDir  = 1;       // +1 / -1 sweep direction
unsigned long lastScanTick = 0;
unsigned long lastTrackStep = 0;  // last time a MOVED_* step was applied

// ─── Servo helpers ─────────────────────────────────────────────────
void setAngle(int angle) {
  if (angle < SERVO_MIN_ANGLE) angle = SERVO_MIN_ANGLE;
  if (angle > SERVO_MAX_ANGLE) angle = SERVO_MAX_ANGLE;
  servoAngle = angle;
  servo.write(servoAngle);   // Servo lib handles 50 Hz PWM + pulse timing
}

// ─── WiFi ──────────────────────────────────────────────────────────
void connectWiFi() {
  Serial.print("[WiFi] Connecting to ");
  Serial.println(WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  int tries = 0;
  while (WiFi.status() != WL_CONNECTED && tries < 40) {  // ~20s
    delay(500);
    Serial.print(".");
    tries++;
  }

  if (WiFi.status() == WL_CONNECTED) {
    Serial.print("\n[WiFi] Connected! IP: ");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("\n[WiFi] FAILED. Check SSID/password.");
  }
}

// ─── MQTT message handler ──────────────────────────────────────────
// Payload example: {"status":"MOVED_LEFT","confidence":0.87,"timestamp":123}
// We just look for the status keyword (no JSON library needed).
// Order matters: check MOVED_* before any shorter substrings.
void onMessage(char* topic, byte* payload, unsigned int length) {
  String msg;
  msg.reserve(length);
  for (unsigned int i = 0; i < length; i++) msg += (char)payload[i];

  unsigned long nowMs = millis();

  if (msg.indexOf("MOVED_LEFT") >= 0) {
    scanning = false;
    if (nowMs - lastTrackStep >= TRACK_MIN_MS) {   // anti-hunting rate limit
      lastTrackStep = nowMs;
      setAngle(servoAngle + SERVO_STEP);   // face on image LEFT -> pan camera to ITS left
      Serial.printf("[Servo] MOVED_LEFT   -> %d deg\n", servoAngle);
    }
  } else if (msg.indexOf("MOVED_RIGHT") >= 0) {
    scanning = false;
    if (nowMs - lastTrackStep >= TRACK_MIN_MS) {   // anti-hunting rate limit
      lastTrackStep = nowMs;
      setAngle(servoAngle - SERVO_STEP);   // face on image RIGHT -> pan camera to ITS right
      Serial.printf("[Servo] MOVED_RIGHT  -> %d deg\n", servoAngle);
    }
  } else if (msg.indexOf("CENTERED") >= 0) {
    scanning = false;                 // speaker centered: hold aim
    Serial.printf("[Servo] CENTERED (hold) -> %d deg\n", servoAngle);
  } else if (msg.indexOf("SCAN") >= 0) {
    scanning = true;                  // begin controlled search sweep
    Serial.println("[Servo] SCAN (searching for speaker)");
  } else if (msg.indexOf("STOPPED") >= 0 ||
             msg.indexOf("OUT_OF_FRAME") >= 0) {
    // Brief loss: do NOT interrupt an ongoing sweep. If we were tracking,
    // 'scanning' is already false (hold); if we were searching, keep
    // sweeping until a real lock (MOVED_*/CENTERED) arrives.
    Serial.println("[Servo] keep state (speaker temporarily lost)");
  } else {
    Serial.print("[MQTT] Unknown payload: ");
    Serial.println(msg);
  }
}

// Non-blocking sweep used while in SCAN mode.
void scanTick() {
  if (!scanning) return;
  unsigned long nowMs = millis();
  if (nowMs - lastScanTick < SCAN_INTERVAL_MS) return;
  lastScanTick = nowMs;

  int next = servoAngle + scanDir * SCAN_STEP;
  if (next >= SERVO_MAX_ANGLE) { next = SERVO_MAX_ANGLE; scanDir = -1; }
  if (next <= SERVO_MIN_ANGLE) { next = SERVO_MIN_ANGLE; scanDir =  1; }
  setAngle(next);
}

// ─── MQTT connect / reconnect ──────────────────────────────────────
void connectMQTT() {
  while (!mqtt.connected()) {
    Serial.print("[MQTT] Connecting to ");
    Serial.print(MQTT_BROKER);
    Serial.print(" ... ");
    if (mqtt.connect(CLIENT_ID.c_str())) {
      Serial.println("connected");
      mqtt.subscribe(MQTT_TOPIC.c_str());
      Serial.print("[MQTT] Subscribed to: ");
      Serial.println(MQTT_TOPIC);
    } else {
      Serial.print("failed, rc=");
      Serial.print(mqtt.state());
      Serial.println(" — retrying in 5s");
      delay(5000);
    }
  }
}

// ─── Setup / Loop ──────────────────────────────────────────────────
void setup() {
  Serial.begin(115200);
  delay(100);
  Serial.println("\n[Boot] ESP8266 Face-Tracking Servo (Arduino)");

  servo.attach(SERVO_PIN, 500, 2400);  // explicit pulse range for a standard 180-deg servo
  setAngle(SERVO_CENTER);
  Serial.printf("[Servo] Initialized at %d deg\n", servoAngle);

  connectWiFi();

  mqtt.setServer(MQTT_BROKER, MQTT_PORT);
  mqtt.setCallback(onMessage);
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) connectWiFi();
  if (!mqtt.connected())             connectMQTT();
  mqtt.loop();
  scanTick();      // sweep servo when in SCAN search mode
  delay(20);
}
