"""Prepare the exact release weights used for the documented tests."""
from hashlib import file_digest
from shutil import copyfileobj
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from vision_modes import MODELS

URL = "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolov8n.pt"
SHA256 = "f59b3d833e2ff32e194b5bb8e08d211dc7c5bdf144b90d2c8412c47ccfc83b36"


def checksum(path):
    with path.open("rb") as weights:
        return file_digest(weights, "sha256").hexdigest()


def main():
    MODELS.mkdir(exist_ok=True)
    weights = MODELS / "yolov8n.pt"
    if weights.is_file():
        if checksum(weights) != SHA256:
            raise SystemExit("The existing model differs from the documented release weights.")
        return
    with TemporaryDirectory(dir=MODELS) as work:
        from pathlib import Path
        download = Path(work) / weights.name
        with urlopen(URL, timeout=60) as response, download.open("wb") as out:
            copyfileobj(response, out)
        if checksum(download) != SHA256:
            raise SystemExit("The model download did not match the expected SHA-256.")
        download.rename(weights)


if __name__ == "__main__":
    main()
