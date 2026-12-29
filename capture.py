import urllib.request
from datetime import datetime
from pathlib import Path

from config import ESP32_IP
from utils import timer

CAPTURE_URL = f"http://{ESP32_IP}/capture"
OUT_DIR = Path("captures")


@timer
def capture_image(timeout: float = 10.0) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    filename = (
        OUT_DIR
        / f"esp32_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')[:-3]}.jpg"
    )

    with urllib.request.urlopen(CAPTURE_URL, timeout=timeout) as resp:
        data = resp.read()

    if not data.startswith(b"\xff\xd8"):
        raise ValueError("Response is not a valid JPEG image.")

    filename.write_bytes(data)
    print(f"Saved {filename} ({len(data)} bytes)")
    return filename


if __name__ == "__main__":
    capture_image()
