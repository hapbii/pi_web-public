import io, os, time, threading
import sys
venv = os.path.expanduser("~/class/vision/venv")
if __name__ == "__main__" and sys.prefix != venv:
    python = os.path.join(venv, "bin/python")
    os.execv(python, [python, *sys.argv])
from person_alarm import Alarm
import photo_store
from datetime import datetime
from flask import Flask, Response, render_template, jsonify, send_from_directory, abort
from gpiozero import LED, DistanceSensor
from passive_buzzer import PassiveBuzzer
from picamera2 import Picamera2
from picamera2.encoders import MJPEGEncoder
from picamera2.outputs import FileOutput

# GPIO 번호(BCM). 배선에 맞게 수정
leds = {"red": LED(17), "green": LED(22)}
buzzer = PassiveBuzzer(23, frequency=2000)  # 수동 부저, 2 kHz
sensor = DistanceSensor(echo=6, trigger=5, max_distance=4)

PHOTO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "photos")
os.makedirs(PHOTO_DIR, exist_ok=True)


class Stream(io.BufferedIOBase):
    def __init__(self):
        self.frame = None
        self.stamp = 0
        self.cond = threading.Condition()

    def write(self, buf):
        with self.cond:
            self.frame = bytes(buf)
            self.stamp = time.monotonic()
            self.cond.notify_all()


stream = Stream()
camera = Picamera2()
camera.configure(camera.create_video_configuration(main={"size": (1280, 960)}))
camera.start_recording(MJPEGEncoder(), FileOutput(stream))
lock = threading.Lock()
app = Flask(__name__)
photo_store.register(app, PHOTO_DIR, lock)


def frames():
    while True:
        with stream.cond:
            stream.cond.wait()
            frame = stream.frame
        yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + frame + b"\r\n"


def save_frame(frame, prefix=""):
    name = prefix + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".jpg"
    path = os.path.join(PHOTO_DIR, name)
    with lock:
        with open(path + ".tmp", "wb") as f:
            f.write(frame)
        os.replace(path + ".tmp", path)
    return name


alarm = Alarm(stream, buzzer, lambda frame: save_frame(frame, "auto_"))
threading.Thread(target=alarm.run, daemon=True).start()


def state():
    return {"red": leds["red"].is_lit, "green": leds["green"].is_lit,
            **alarm.status()}

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/video")
def video():
    return Response(frames(), mimetype="multipart/x-mixed-replace; boundary=frame")


@app.post("/capture")
def capture():
    with stream.cond:
        if not stream.frame or time.monotonic()-stream.stamp > 2:
            return jsonify(error="영상 대기 중"), 503
        frame = stream.frame
    return jsonify(name=save_frame(frame))


@app.route("/photos")
def photos():
    return jsonify(sorted((f for f in os.listdir(PHOTO_DIR) if photo_store.pattern.fullmatch(f)), key=lambda n:n.removeprefix("auto_"), reverse=True))


@app.route("/photos/<name>")
def photo(name):
    return send_from_directory(PHOTO_DIR, name)


@app.route("/status")
def status():
    return jsonify(distance=round(sensor.distance * 100, 1), **state())


@app.post("/control/<device>/<action>")
def control(device, action):
    target = buzzer if device == "buzzer" else leds.get(device)
    if target is None or action not in ("on", "off"):
        abort(404)
    if device == "buzzer":
        alarm.switch(action == "on")
    else:
        getattr(target, action)()
    return jsonify(state())


@app.post("/beep")
def beep():
    return jsonify(ok=alarm.beep())


if __name__ == "__main__":
    # debug=True 는 카메라를 두 번 열어서 오류가 남
    app.run(host="0.0.0.0", port=5000, threaded=True)
