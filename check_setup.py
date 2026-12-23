"""Load dependencies and run one inference without opening the camera or GPIO."""
import sys
from pathlib import Path
import cv2
import numpy as np
import flask
import gpiozero
import lgpio
from picamera2 import Picamera2
from person_alarm import make_detector

if Path(sys.prefix) != Path.home() / "class/vision/venv":
    raise SystemExit("실행 경로 확인: ~/class/vision/venv/bin/python check_setup.py")

detect = make_detector()
ok, jpeg = cv2.imencode(".jpg", np.zeros((480, 640, 3), dtype=np.uint8))
if not ok:
    raise SystemExit("JPEG 생성 실패")
detect(jpeg.tobytes())
print("설치 확인 완료 · 라이브러리와 AI 모델이 동작합니다.")
print("카메라와 배선은 README의 실물 테스트에서 확인하세요.")
