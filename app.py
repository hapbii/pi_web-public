"""Flask endpoints and ownership of Raspberry Pi resources."""
import os
import signal
import subprocess
import sys
import threading
from contextlib import ExitStack
from pathlib import Path

VENV = Path.home() / "class/vision/venv"
if __name__ == "__main__" and Path(sys.prefix) != VENV:
    python = str(VENV / "bin/python")
    os.execv(python, [python, *sys.argv])

from flask import Flask, Response, abort, jsonify, render_template, request
from werkzeug.serving import make_server

from person_alarm import Alarm
from photo_store import PhotoStore
from video_stream import Stream


POWER_OFF = ["/usr/bin/systemctl", "poweroff"]


def permitted_host():
    return os.getenv("PI_WEB_ADMIN_IP") or os.getenv("SSH_CLIENT", "").partition(" ")[0]


def can_power_off():
    try:
        result = subprocess.run(["/usr/bin/sudo", "-n", "-l", *POWER_OFF],
                                capture_output=True, timeout=3)
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def create_app(stream, alarm, photos, leds, sensor, shutdown=None):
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

    stopping = threading.Event()
    shutdown_lock = threading.Lock()

    @app.post("/shutdown/<action>")
    def stop_server(action):
        if action not in ("app", "poweroff"):
            abort(404)
        if (not request.remote_addr or
                request.remote_addr not in ("127.0.0.1", "::1", permitted_host()) or
                request.headers.get("Origin") != request.host_url.rstrip("/") or
                request.headers.get("X-Pi-Action") != "shutdown"):
            return jsonify(error="라파 자체 또는 지정된 관리 기기에서 종료해 주세요."), 403
        if shutdown is None:
            abort(503)
        with shutdown_lock:
            if stopping.is_set():
                return jsonify(error="이미 종료 중입니다."), 409
            if action == "poweroff" and not can_power_off():
                return jsonify(error="라파 전원 종료 권한이 없습니다. 서버는 계속 실행됩니다."), 503
            stopping.set()
        response = jsonify(accepted=True)
        # Let the HTTP response finish before stopping the request loop.
        response.call_on_close(lambda: shutdown(action))
        return response, 202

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
        power_off = threading.Event()

        def shutdown(action):
            if action == "poweroff":
                power_off.set()
            server.shutdown()

        app = create_app(stream, alarm, photos, leds, sensor, shutdown)
        server = make_server("0.0.0.0", 5000, app, threaded=True)
        stack.callback(server.server_close)
        print("Running on http://0.0.0.0:5000", flush=True)
        server.serve_forever()

    # Camera, GPIO and detector cleanup runs before requesting OS shutdown.
    if power_off.is_set():
        subprocess.run(["/usr/bin/sudo", "-n", *POWER_OFF], check=True, timeout=15)


if __name__ == "__main__":
    main()
