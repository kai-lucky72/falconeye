# System Architecture — Face-Locked Servo (Phase 1)

Distributed vision–control system. **Vision computes. Devices speak MQTT.
Browsers speak WebSocket. The backend relays in real time.**

Paste the block below into any Mermaid renderer
([mermaid.live](https://mermaid.live), GitHub, VS Code Mermaid preview).

```mermaid
---
id: 18b5b207-82f5-43fe-bc60-c93b989cadea
---
flowchart LR
    subgraph PC["PC Vision Node — laptop, CPU-only"]
        direction TB
        CAM["Camera<br/>(mounted on servo)"]
        DET["Face detection<br/>Haar 5-pt / MediaPipe"]
        REC["Face recognition<br/>ArcFace ONNX + 5-pt align"]
        LOCK["Face lock<br/>single speaker"]
        MOVE["MovementDetector<br/>MOVED_LEFT · MOVED_RIGHT<br/>CENTERED · STOPPED<br/>OUT_OF_FRAME · SCAN"]
        PUB["MQTT Publisher<br/>anti-flooding"]
        CAM --> DET --> REC --> LOCK --> MOVE --> PUB
    end

    BROKER(["MQTT Broker<br/>Mosquitto :1883<br/>topic: vision/teamalpha/movement"])

    subgraph ESP["ESP8266 + Servo"]
        direction TB
        SUB["MQTT Subscriber"]
        SERVO["Pan servo — D5 / GPIO14<br/>sweep · track · center"]
        SUB --> SERVO
    end

    subgraph BACK["Backend relay — PC or VPS"]
        RELAY["ws_relay.py<br/>MQTT &rarr; WebSocket :9002"]
    end

    DASH["Dashboard — browser<br/>WebSocket :9002<br/>live status + confidence"]

    PUB -- "MQTT publish" --> BROKER
    BROKER -- "MQTT subscribe" --> SUB
    BROKER -- "MQTT subscribe" --> RELAY
    RELAY -- "WebSocket push" --> DASH

    SERVO -. "aims camera at speaker<br/>(closed-loop)" .-> CAM

    classDef vision fill:#eef2ff,stroke:#6366f1,color:#1e1b4b;
    classDef broker fill:#ecfeff,stroke:#06b6d4,color:#083344;
    classDef device fill:#fef3c7,stroke:#f59e0b,color:#451a03;
    classDef web fill:#dcfce7,stroke:#10b981,color:#052e16;
    class CAM,DET,REC,LOCK,MOVE,PUB vision;
    class BROKER broker;
    class SUB,SERVO device;
    class RELAY,DASH web;
```

## Component roles

| Component  | Speaks           | Forbidden                    |
|------------|------------------|------------------------------|
| PC Vision  | MQTT only        | WebSocket, HTTP, direct ESP  |
| ESP8266    | MQTT only        | WebSocket, HTTP, browser     |
| Backend    | MQTT + WebSocket | Business logic               |
| Dashboard  | WebSocket only   | MQTT, polling                |

## MQTT topic

`vision/teamalpha/movement` — payload example:

```json
{ "status": "MOVED_LEFT", "confidence": 0.87, "timestamp": 1730000000 }
```

Movement states: `MOVED_LEFT`, `MOVED_RIGHT`, `CENTERED`, `STOPPED`, `OUT_OF_FRAME`, `SCAN`.
