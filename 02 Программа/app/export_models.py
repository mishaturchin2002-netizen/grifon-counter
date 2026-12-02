"""Export optional CPU models locally from the prepared release weights."""
import argparse

from vision_modes import MODELS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format", dest="formats", action="append", choices=("onnx", "openvino"))
    args = parser.parse_args()
    from ultralytics import YOLO
    weights = MODELS / "yolov8n.pt"
    if not weights.is_file():
        parser.error("Run setup.ps1 to download the model first.")
    formats = args.formats or ("onnx", "openvino")
    for target in formats:
        extra = {"simplify": False} if target == "onnx" else {}
        YOLO(str(weights)).export(format=target, imgsz=320, device="cpu", dynamic=False, **extra)


if __name__ == "__main__":
    main()
