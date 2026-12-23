#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
root="$HOME/class/vision"
venv="$root/venv"
model="$root/efficientdet_lite0.tflite"
url=https://storage.googleapis.com/mediapipe-models/object_detector/efficientdet_lite0/int8/1/efficientdet_lite0.tflite
digest=0720bf247bd76e6594ea28fa9c6f7c5242be774818997dbbeffc4da460c723bb
fail() { echo "$*" >&2; exit 1; }
verify_model() { printf '%s  %s\n' "$digest" "$1" | sha256sum -c -; }
[[ $EUID != 0 ]] || fail "sudo 없이 bash setup.sh 로 실행하세요."
[[ $(uname -m) == aarch64 ]] && [[ $(getconf LONG_BIT) == 64 ]] && python3 -c 'import sys; assert sys.version_info[:2] == (3,11)' ||
    fail "Raspberry Pi OS Bookworm 64비트와 Python 3.11이 필요합니다."
if [[ -e "$model" ]]; then
    verify_model "$model" || fail "기존 모델이 다릅니다. 원본을 백업한 뒤 경로를 확인하세요."
fi
if [[ -e "$venv" && ! -f "$venv/.pi-web-public" ]]; then
    fail "이미 있는 가상환경은 변경하지 않습니다. README의 기존 환경 항목을 확인하세요."
fi
echo '[1/4] 카메라와 GPIO 패키지 설치'
sudo apt-get update
sudo apt-get install -y python3-venv python3-pip python3-flask python3-picamera2 python3-gpiozero python3-lgpio rpicam-apps curl libportaudio2 libgl1 libopenblas0-pthread
echo '[2/4] 전용 Python 환경과 인식 라이브러리 설치'
mkdir -p "$root"
if [[ ! -e "$venv" ]]; then
    python3 -m venv --system-site-packages "$venv"
    touch "$venv/.pi-web-public"
fi
"$venv/bin/python" -m pip install --only-binary=:all: -r requirements.txt
echo '[3/4] 사람 감지 모델 준비'
if [[ ! -e "$model" ]]; then
    tmp=$(mktemp "$root/model.XXXXXX")
    trap 'rm -f "$tmp"' EXIT
    curl -fL --retry 2 "$url" -o "$tmp"
    verify_model "$tmp"
    mv "$tmp" "$model"
fi
echo '[4/4] 설치 확인'
"$venv/bin/python" check_setup.py
