"""Available model presets. Exported engines are optional."""
from importlib.util import find_spec
from pathlib import Path

MODELS = Path(__file__).resolve().parent / "models"
MODES = {
    "PyTorch · 640": ("yolov8n.pt", 640, None),
    "ONNX Runtime · 320": ("yolov8n.onnx", 320, "onnxruntime"),
    "OpenVINO · 320": ("yolov8n_openvino_model", 320, "openvino"),
}
DEFAULT_MODE = next(iter(MODES))


def options():
    return tuple(name for name, (model, _, library) in MODES.items()
                 if (MODELS / model).exists() and (library is None or find_spec(library) is not None))


def configure(config, mode):
    if mode not in options():
        raise ValueError("Режим недоступен. Выберите PyTorch · 640 или установите нужный движок.")
    model, size, _ = MODES[mode]
    return dict(config, model=model, imgsz=size, rect=False if mode != DEFAULT_MODE else True)


def torso_color(cv, frame, bounds):
    """A short-lived color histogram of the middle of a box. No image is retained."""
    x1, y1, x2, y2 = bounds
    width, height = x2 - x1, y2 - y1
    rows, cols = frame.shape[:2]
    if y1 < 1 or x1 < 1 or y2 >= rows - 1 or x2 >= cols - 1:
        return None  # A clipped box does not reliably locate the torso.
    patch = frame[y1 + height * 30 // 100:y1 + height * 62 // 100,
                  x1 + width // 4:x2 - width // 4]
    if patch.shape[0] < 16 or patch.shape[1] < 12:
        return None
    hsv = cv.cvtColor(cv.resize(patch, (32, 32)), cv.COLOR_BGR2HSV)
    hist = cv.calcHist([hsv], [0, 1], None, [12, 4], [0, 180, 0, 256]).ravel()
    return tuple(float(n) / patch_count for n in hist) if (patch_count := hist.sum()) else None
