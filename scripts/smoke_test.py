from __future__ import annotations

import importlib
from pathlib import Path
import sys


REQUIRED_MODULES = [
    "cv2",
    "numpy",
    "mediapipe",
    "onnxruntime",
    "paho.mqtt.client",
]


def check_module(name: str) -> None:
    importlib.import_module(name)
    print(f"[ok] import {name}")


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))

    for module_name in REQUIRED_MODULES:
        check_module(module_name)

    from src.face_lock import FaceLockSystem  # noqa: F401
    from pc_vision.mqtt_publisher import MQTTPublisher  # noqa: F401
    import pc_vision.main as pc_main  # noqa: F401

    print("[ok] import project modules")

    model_path = root / "models" / "embedder_arcface.onnx"
    if model_path.exists():
        print(f"[ok] model present: {model_path}")
    else:
        print(f"[warn] model missing: {model_path}")

    db_path = root / "data" / "db" / "face_db.npz"
    if db_path.exists():
        print(f"[ok] face database present: {db_path}")
    else:
        print(f"[warn] face database missing: {db_path}")

    print("[ok] smoke test completed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
