import threading
import time

import cv2

from config import ESP32_IP

URL = f"http://{ESP32_IP}:81/stream"


class LatestFrameReader:
    """Continuously drains the MJPEG stream and keeps only the newest frame."""

    def __init__(self, url: str):
        self.url = url
        self.cap = cv2.VideoCapture(self.url, cv2.CAP_FFMPEG)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        self.frame = None
        self.lock = threading.Lock()
        self.running = True
        self.thread = threading.Thread(target=self._update, daemon=True)
        self.thread.start()

        self.fps = 0
        self.frame_count = 0
        self.fps_start = time.perf_counter()

    def _update(self):
        while self.running:
            ret, frame = self.cap.read()

            # Rotate 90 degrees clockwise to compensate for physical rotation
            frame = cv2.rotate(frame, cv2.ROTATE_90_CLOCKWISE)

            if ret:
                with self.lock:
                    self.frame = frame
                    self.frame_count += 1

                elapsed = time.perf_counter() - self.fps_start
                if elapsed >= 1.0:
                    self.fps = self.frame_count / elapsed
                    self.frame_count = 0
                    self.fps_start = time.perf_counter()

            else:
                # Brief backoff and reconnect if the stream drops
                time.sleep(0.1)
                self.cap.release()
                self.cap = cv2.VideoCapture(self.url, cv2.CAP_FFMPEG)
                self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    def read(self):
        with self.lock:
            return None if self.frame is None else self.frame.copy()

    def stop(self):
        self.running = False
        self.thread.join(timeout=1.0)
        self.cap.release()


def main():
    reader = LatestFrameReader(URL)
    print(f"Connecting to {URL} (press 'q' to quit)...")

    try:
        while True:
            frame = reader.read()
            if frame is None:
                time.sleep(0.01)
                continue

            print(f"FPS: {reader.fps:.1f}", end="\r")

            cv2.imshow("ESP32-S3 Stream", frame)
            if cv2.waitKey(1) & 0xFF == ord("q"):
                break
    finally:
        reader.stop()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
