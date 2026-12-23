"""Share one immutable JPEG between inference, snapshots and MJPEG clients."""
import io
import threading
import time

MAX_AGE = 2
BOUNDARY = b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"


class Stream(io.BufferedIOBase):
    def __init__(self):
        super().__init__()
        self._condition = threading.Condition()
        self._stamp = 0
        self._frame = None

    def write(self, buf):
        with self._condition:
            if self.closed:
                raise ValueError("Stream closed")
            self._frame = bytes(buf)
            self._stamp = time.monotonic()
            self._condition.notify_all()
        return len(buf)

    def latest(self):
        with self._condition:
            if time.monotonic() - self._stamp >= MAX_AGE:
                return self._stamp, None
            return self._stamp, self._frame

    def close(self):
        with self._condition:
            super().close()
            self._frame = None
            self._condition.notify_all()

    def frames(self, timeout=5):
        previous = 0
        while True:
            with self._condition:
                ready = self._condition.wait_for(
                    lambda: self.closed or self._stamp > previous, timeout
                )
                if self.closed or not ready:
                    return
                previous, frame = self.latest()
            if frame is not None:
                # Never wait for network IO while holding the camera lock.
                yield BOUNDARY
                yield frame
                yield b"\r\n"
                del frame
