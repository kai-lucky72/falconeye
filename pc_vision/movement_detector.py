# pc_vision/movement_detector.py
"""
Derives motion-control status from the face-lock bounding box.

Motion statuses (match BENAX exam spec §1.2c + search mode):
    MOVED_LEFT    – speaker is LEFT of frame center   (camera pans left)
    MOVED_RIGHT   – speaker is RIGHT of frame center  (camera pans right)
    CENTERED      – speaker is within the dead-zone    (hold / centered)
    STOPPED       – speaker briefly lost / occluded    (hold position)
    OUT_OF_FRAME  – speaker gone for a short while      (no target)
    SCAN          – speaker lost for too long           (controlled search)

Re-acquisition behaviour (feature d): on loss of the locked speaker the
status transitions  CENTERED/MOVED_* → STOPPED → OUT_OF_FRAME → SCAN,
and snaps back to active tracking the instant the speaker re-appears.

Only reports state CHANGES (plus a periodic heartbeat) to avoid
flooding the MQTT broker.
"""

from __future__ import annotations
import time
from typing import Dict, Optional

from .config import (
    DEAD_ZONE_RATIO,
    MIN_PUBLISH_INTERVAL,
    STOPPED_GRACE_S,
    SCAN_DELAY_S,
)


# Motion statuses (exact strings the assessors look for)
MOVED_LEFT = "MOVED_LEFT"
MOVED_RIGHT = "MOVED_RIGHT"
CENTERED = "CENTERED"
STOPPED = "STOPPED"
OUT_OF_FRAME = "OUT_OF_FRAME"
SCAN = "SCAN"


class MovementDetector:
    """Converts face-lock frame results into discrete motion commands."""

    def __init__(self, dead_zone_ratio: float = DEAD_ZONE_RATIO):
        """
        Args:
            dead_zone_ratio: fraction of frame width (each side of center)
                             within which the speaker is considered CENTERED.
        """
        self.dead_zone_ratio = float(dead_zone_ratio)
        self._prev_state: Optional[str] = None
        self._last_publish_time: float = 0.0
        self._last_seen_time: float = 0.0  # last time speaker was tracked

    def compute(
        self,
        frame_result: Dict,
        frame_width: int,
    ) -> Optional[Dict]:
        """
        Analyse a single frame result from FaceLockSystem.process_frame().

        Returns:
            A dict ready for MQTT publishing if the state changed (or
            MIN_PUBLISH_INTERVAL elapsed), otherwise None (skip publish).
            Format: {"status": "...", "confidence": 0.87, "timestamp": 1730...}
        """
        now = time.time()
        state = frame_result.get("state", "searching")
        face_box = frame_result.get("face_box")  # (x1, y1, x2, y2) or None
        confidence = frame_result.get("lock_confidence", 0.0)

        # ── Speaker actively tracked: derive horizontal motion ──────────
        if state == "locked" and face_box is not None:
            self._last_seen_time = now
            x1, y1, x2, y2 = face_box
            face_cx = (x1 + x2) / 2.0
            frame_cx = frame_width / 2.0
            offset = (face_cx - frame_cx) / frame_width  # fraction of width

            if abs(offset) <= self.dead_zone_ratio:
                movement = CENTERED
            elif offset < 0:
                movement = MOVED_LEFT
            else:
                movement = MOVED_RIGHT

        # ── Speaker lost: graded re-acquisition (STOPPED→OUT_OF_FRAME→SCAN)
        else:
            lost_for = now - self._last_seen_time if self._last_seen_time else 1e9
            confidence = 0.0
            if lost_for <= STOPPED_GRACE_S:
                movement = STOPPED        # brief occlusion — hold position
            elif lost_for <= SCAN_DELAY_S:
                movement = OUT_OF_FRAME    # speaker gone
            else:
                movement = SCAN            # controlled search to re-acquire

        # ── Anti-flooding: publish only on change or periodic refresh ───
        state_changed = (movement != self._prev_state)
        interval_elapsed = (now - self._last_publish_time) >= MIN_PUBLISH_INTERVAL

        if not state_changed and not interval_elapsed:
            return None  # skip — nothing new to report

        self._prev_state = movement
        self._last_publish_time = now

        return {
            "status": movement,
            "confidence": round(float(confidence), 3),
            "timestamp": int(now),
        }
