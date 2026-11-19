# pc_vision/main.py
"""
PC Vision Node — Entry Point

Opens the camera, runs the face-locking system, derives movement
state (MOVE_LEFT / MOVE_RIGHT / CENTERED / NO_FACE), and publishes
changes over MQTT to the VPS broker.

Architecture:
    Camera → FaceLockSystem → MovementDetector → MQTTPublisher
                                                     ↓
                                              MQTT Broker (VPS)

Usage:
    cd Face-Locking-with-servo
    python -m pc_vision.main

Controls:
    r : release lock
    q : quit
"""

from __future__ import annotations
import sys
import time
from pathlib import Path

import cv2

# Add project root so we can import from src.*
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.face_lock import FaceLockSystem
from src.camera_display import CameraDisplay
from pc_vision.config import CAMERA_INDEX, MQTT_TOPIC_MOVEMENT
from pc_vision.movement_detector import MovementDetector
from pc_vision.mqtt_publisher import MQTTPublisher
from pc_vision.command_logger import CommandLogger


def main():
    # ── 1. Initialize face-lock system ──────────────────────────────
    system = FaceLockSystem(
        enroll_dir=Path("data/enroll"),
        distance_threshold=0.54,
        recognition_interval=5,    # was 15 — re-recognize 3x more often so the
                                   # lock survives movement and re-locks fast
        min_face_size=60,
        min_lock_confidence=0.55,  # was 0.65 — your confidence hovers ~0.65, so
                                   # the lock sat on the edge; give it margin
        lock_timeout_frames=45,    # was 30 — more grace before dropping the lock
                                   # on a brief detection miss (no premature SCAN)
        recognize_all_faces=True,  # label every face (others -> Unknown) for the
                                   # speaker-lock demo; does not affect tracking
    )

    if not system.db_names:
        print("No enrolled faces found. Run enrollment first:")
        print("  python -m src.enroll")
        return

    print("\n" + "=" * 70)
    print("PC VISION NODE — PHASE 1 (MQTT Publisher)")
    print("=" * 70)
    print(f"Available faces: {', '.join(system.db_names)}")
    print(f"MQTT topic:      {MQTT_TOPIC_MOVEMENT}\n")

    # ── 2. Select target identity ───────────────────────────────────
    while True:
        target = input("Select face to lock (or 'q' to quit): ").strip()
        if target.lower() == "q":
            return
        if system.select_target(target):
            print(f"✓ Target selected: {target}")
            break
        print(f"✗ Face '{target}' not found. Try again.")

    # ── 3. Connect MQTT ─────────────────────────────────────────────
    mqtt_pub = MQTTPublisher()
    try:
        mqtt_pub.connect()
    except ConnectionError as e:
        print(f"\n✗ {e}")
        print("  Make sure Mosquitto is running on the VPS.")
        return

    # ── 4. Initialize movement detector + evidence logger ───────────
    movement = MovementDetector()
    cmd_logger = CommandLogger()
    print(f"[Log] Commands -> {cmd_logger.path}")

    # ── 5. Open camera ──────────────────────────────────────────────
    cap = cv2.VideoCapture(CAMERA_INDEX)
    if not cap.isOpened():
        print(f"✗ Camera index {CAMERA_INDEX} not available")
        mqtt_pub.disconnect()
        return

    display = CameraDisplay(mode=CameraDisplay.LARGE)
    display.create_window("PC Vision Node", resizable=True)

    print("\nStreaming started. Controls: r=release lock, q=quit")
    print("=" * 70 + "\n")

    t0 = time.time()
    frames = 0
    fps = 0.0
    last_status_printed = ""

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break

            H, W = frame.shape[:2]

            # ── Process frame (fast-path optimized) ─────────────────
            result = system.process_frame(frame)

            # ── Derive movement and publish ─────────────────────────
            payload = movement.compute(result, frame_width=W)
            if payload is not None:
                # Attach analytics for the dashboard (relay forwards as-is).
                locked_id = result.get("locked_identity")
                locked_dist = None
                for fi in result.get("all_faces", []):
                    if fi["identity"] == locked_id:
                        locked_dist = round(float(fi["distance"]), 3)
                        break
                payload["speaker"] = locked_id
                payload["locked"] = (result["state"] == "locked")
                payload["faces"] = len(result.get("all_faces", []))
                payload["fps"] = round(float(fps), 1)
                if locked_dist is not None:
                    payload["distance"] = locked_dist
                    payload["similarity"] = round(1.0 - locked_dist, 3)
                mqtt_pub.publish_movement(payload)
                # Evidence log: speaker id, confidence, timestamp, command
                cmd_logger.log(
                    speaker_id=result.get("locked_identity"),
                    confidence=payload["confidence"],
                    command=payload["status"],
                )
                # Print status changes to terminal
                if payload["status"] != last_status_printed:
                    print(f"  → {payload['status']}  (conf={payload['confidence']:.2f})")
                    last_status_printed = payload["status"]

            # ── Visualize ───────────────────────────────────────────
            vis = frame.copy()

            # State bar
            state = result["state"].upper()
            if result["state"] == "locked":
                sc = (0, 255, 0)
            elif result["state"] == "lost":
                sc = (0, 165, 255)
            else:
                sc = (0, 0, 255)

            cv2.rectangle(vis, (5, 5), (W - 5, 50), (0, 0, 0), -1)
            cv2.putText(vis, f"Lock: {state} | Target: {result['locked_identity']}",
                        (15, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.8, sc, 2)

            # Movement status overlay
            mv = payload["status"] if payload else (last_status_printed or "---")
            cv2.putText(vis, f"MQTT: {mv}", (15, H - 20),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)

            # ── Draw OTHER detected faces (recognized / Unknown) with scores ──
            # The locked target itself is drawn separately below from face_box,
            # so it stays visible on EVERY frame (incl. fast tracker frames where
            # all_faces is empty). This avoids the box flickering/disappearing.
            for face_info in result.get("all_faces", []):
                identity = face_info["identity"] if face_info["identity"] else "Unknown"
                # Skip the locked target here — drawn stably below.
                if identity == result["locked_identity"] and result["state"] == "locked":
                    continue
                fx1, fy1, fx2, fy2 = face_info["bbox"]
                dist = face_info["distance"]
                sim = 1.0 - dist  # cosine similarity
                fc = (0, 255, 255) if identity != "Unknown" else (0, 0, 255)
                cv2.rectangle(vis, (fx1, fy1), (fx2, fy2), fc, 2)
                cv2.putText(vis, f"{identity}", (fx1, max(20, fy1 - 26)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, fc, 2)
                cv2.putText(vis, f"dist={dist:.3f} sim={sim:.3f}", (fx1, max(34, fy1 - 8)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, fc, 1)

            # ── Locked target box — drawn EVERY frame from face_box (stable) ──
            if result["face_box"]:
                lx1, ly1, lx2, ly2 = result["face_box"]
                cv2.rectangle(vis, (lx1, ly1), (lx2, ly2), sc, 4)
                tag = "[LOCKED]" if result["state"] == "locked" else result["state"].upper()
                cv2.putText(vis, f"{result['locked_identity']} {tag}",
                            (lx1, max(20, ly1 - 8)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, sc, 2)
                if result["face_kps"] is not None:
                    for (px, py) in result["face_kps"].astype(int):
                        cv2.circle(vis, (int(px), int(py)), 3, sc, -1)

            # Center dead-zone guide lines
            cxl = int(W / 2 - W * movement.dead_zone_ratio)
            cxr = int(W / 2 + W * movement.dead_zone_ratio)
            cv2.line(vis, (cxl, 0), (cxl, H), (200, 200, 200), 1)
            cv2.line(vis, (cxr, 0), (cxr, H), (200, 200, 200), 1)

            # FPS
            frames += 1
            dt = time.time() - t0
            if dt >= 1.0:
                fps = frames / dt
                frames = 0
                t0 = time.time()
            cv2.putText(vis, f"FPS: {fps:.1f}", (W - 150, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)

            cv2.imshow("PC Vision Node", vis)

            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            elif key == ord("r"):
                system.release_lock()
                print("  ✗ Lock released by user")

    finally:
        cap.release()
        cv2.destroyAllWindows()
        mqtt_pub.disconnect()
        history = system.finalize_session()
        print(f"\n✓ Session ended")
        if history:
            print(f"✓ History: {history}")


if __name__ == "__main__":
    main()
