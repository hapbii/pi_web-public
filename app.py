"""Flask endpoints and ownership of Raspberry Pi resources."""
import os
import signal
import sys
import threading
from contextlib import ExitStack
from pathlib import Path

VENV = Path.home() / "class/vision/venv"
if __name__ == "__main__" and Path(sys.prefix) != VENV:
    python = str(VENV / "bin/python")
    os.execv(python, [python, *sys.argv])

from flask import Flask, Response, abort, jsonify, render_template

from person_alarm import Alarm
from photo_store import PhotoStore
from video_stream import Stream


def create_app(stream, alarm, photos, leds, sensor):
    app = Flask(__name__)
    photos.register(app)

    def state():
        return {**{name: led.is_lit for name, led in leds.items()}, **alarm.status()}

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/video")
    def video():
        return Response(stream.frames(), mimetype="multipart/x-mixed-replace; boundary=frame")

    @app.post("/capture")
    def capture():
        _, frame = stream.latest()
        if not frame:
            return jsonify(error="영상 대기 중"), 503
        return jsonify(name=photos.save(frame))

    @app.get("/status")
    def status():
        return jsonify(distance=round(sensor.distance * 100, 1), **state())

    @app.post("/control/<device>/<action>")
    def control(device, action):
        if action not in ("on", "off"):
            abort(404)
        if device == "buzzer":
            alarm.switch(action == "on")
        elif device in leds:
            getattr(leds[device], action)()
        else:
            abort(404)
        return jsonify(state())

    @app.post("/beep")
    def beep():
        return jsonify(ok=alarm.beep())

    return app


def terminate(signum, frame):
    raise SystemExit(0)


def main():
    from gpiozero import LED, DistanceSensor
    from picamera2 import Picamera2
    from picamera2.encoders import MJPEGEncoder
    from picamera2.outputs import FileOutput
    from passive_buzzer import PassiveBuzzer

    signal.signal(signal.SIGTERM, terminate)
    photos = PhotoStore(Path(__file__).resolve().parent / "photos")
    with ExitStack() as stack:
        leds = {name: stack.enter_context(LED(pin))
                for name, pin in (("red", 17), ("green", 22))}
        sensor = stack.enter_context(DistanceSensor(echo=6, trigger=5, max_distance=4))
        buzzer = PassiveBuzzer(23, frequency=2000)
        stack.callback(buzzer.close)
        stream = stack.enter_context(Stream())
        camera = Picamera2()
        stack.callback(camera.close)
        camera.configure(camera.create_video_configuration(main={"size": (1280, 960)}))
        camera.start_recording(MJPEGEncoder(), FileOutput(stream))
        stack.callback(camera.stop_recording)
        alarm = Alarm(stream, buzzer, photos.save_auto)
        worker = threading.Thread(target=alarm.run, name="person-detector", daemon=True)
        worker.start()
        stack.callback(worker.join, 5)
        stack.callback(alarm.stop)
        app = create_app(stream, alarm, photos, leds, sensor)
        app.run(host="0.0.0.0", port=5000, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
