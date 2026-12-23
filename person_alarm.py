import threading
import time
from pathlib import Path
import logging
from collections import deque

from video_stream import MAX_AGE


def make_detector():
    import cv2
    import numpy as np
    import mediapipe as mp
    from mediapipe.tasks.python import vision, BaseOptions
    model = Path.home() / 'class/vision/efficientdet_lite0.tflite'
    detector = vision.ObjectDetector.create_from_options(vision.ObjectDetectorOptions(
        base_options=BaseOptions(model_asset_path=str(model)),
        category_allowlist=['person'], score_threshold=0.35, max_results=8))
    def detect(jpeg):
        frame = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_REDUCED_COLOR_2)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        result = detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
        h, w = rgb.shape[:2]
        boxes = []
        for item in result.detections:
            b = item.bounding_box
            boxes.append([b.origin_x/w, b.origin_y/h, b.width/w, b.height/h,
                          round(item.categories[0].score*100)])
        return boxes
    detect.close = detector.close
    return detect

REENTRY_SCORE = 60
REARM_SECONDS = 2

class Alarm:
    def __init__(self, stream, buzzer, save):
        self.stream, self.buzzer, self.save = stream, buzzer, save
        self.stopping = threading.Event()
        self.sound_enabled = False
        self.after = 0
        self.reentry = False
        self.history = deque(maxlen=3)
        self.boxes = []
        self.checked = 0
        self.last_seen = self.last_photo = self.error = None
        self.lock = threading.RLock()

    def switch(self, on):
        with self.lock:
            self.sound_enabled = on
            if not on:
                self.buzzer.off()

    def status(self):
        with self.lock:
            now = time.monotonic()
            live = self.stream.latest()[1] is not None
            fresh = live and now - self.checked < MAX_AGE
            if self.error:
                label = self.error
            elif not live:
                label = "영상 대기 중"
            elif not fresh:
                label = "분석 준비 중"
            elif self.last_seen is not None:
                if self.checked == self.last_seen:
                    label = "사람 감지 중 · 중복 촬영 방지"
                else:
                    label = f"재알림 대기 중 · {max(0, REARM_SECONDS-(now-self.last_seen)):.1f}초 남음"
            elif self.reentry and not any(b[-1] >= REENTRY_SCORE for b in self.boxes):
                label = "재진입 감지 대기 중 · 60% 이상"
            elif self.boxes:
                label = "사람 확인 중"
            else:
                label = "감지 대기 중"
            return dict(buzzer=self.sound_enabled, camera_ok=live, last_photo=self.last_photo,
                        alarm_error=self.error, alarm_state=label,
                        boxes=self.boxes if fresh else [],
                        confirmed=fresh and self.last_seen is not None and self.checked == self.last_seen)

    def beep(self):
        with self.lock:
            if not self.sound_enabled:
                return False
            self.buzzer.beep(on_time=.15, off_time=.1, n=3)
            return True

    def check(self, detect):
        with self.lock:
            stamp, frame = self.stream.latest()
            if not frame or stamp <= self.after:
                return
            self.after = stamp
        found = detect(frame)
        with self.lock:
            if self.stopping.is_set() or time.monotonic() - stamp >= MAX_AGE:
                return
            if stamp - self.checked > MAX_AGE:
                self.history.clear()
            self.checked = stamp
            self.boxes = found
            if self.should_capture(stamp, found):
                self.beep()
                self.last_photo = self.save(frame)
            self.error = None

    def should_capture(self, stamp, found):
        strong = any(box[-1] >= REENTRY_SCORE for box in found)
        if self.last_seen is not None:
            if stamp - self.last_seen < REARM_SECONDS:
                if strong:
                    self.last_seen = stamp
                return False
            self.last_seen = None
            self.history.clear()

        hit = strong if self.reentry else bool(found)
        self.history.append(hit)
        if not hit or sum(self.history) < 2:
            return False
        self.reentry = True
        self.last_seen = stamp
        self.history.clear()
        return True

    def stop(self):
        self.stopping.set()

    def run(self):
        detect = None
        try:
            while not self.stopping.wait(.15):
                try:
                    if detect is None:
                        detect = make_detector()
                    self.check(detect)
                except Exception:
                    logging.exception("Person alarm failed")
                    with self.lock:
                        self.error = "감지 또는 저장 오류"
                    self.stopping.wait(3)
        finally:
            if detect is not None:
                detect.close()
