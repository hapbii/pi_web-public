import threading
from gpiozero import PWMOutputDevice


class PassiveBuzzer:
    """Send three short tones without blocking the camera or HTTP requests."""

    def __init__(self, pin, frequency=2000):
        self.output = PWMOutputDevice(pin, frequency=frequency, initial_value=0)
        self.stop = threading.Event()
        self.worker = None

    # Alarm serializes beep and off with its lock.
    def off(self):
        self.stop.set()
        if self.worker is not None:
            self.worker.join()
            self.worker = None
        self.output.off()

    def beep(self, on_time, off_time, n):
        self.off()
        self.stop.clear()
        self.worker = threading.Thread(target=self._play, args=(on_time, off_time, n),
                                       daemon=True)
        self.worker.start()

    def _play(self, on_time, off_time, n):
        try:
            for i in range(n):
                if i and self.stop.wait(off_time):
                    break
                self.output.value = 0.5
                if self.stop.wait(on_time):
                    break
                self.output.off()
        finally:
            self.output.off()

    def close(self):
        self.off()
        self.output.close()
