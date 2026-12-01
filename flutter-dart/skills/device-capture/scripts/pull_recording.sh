#!/bin/bash
# 기기 화면 기록(제어센터로 찍은 것)을 가장 최근 1개 가져온다.
#   실기기는 프레임 단위 캡처가 안 되고(장당 10~20초), USB 미연결이면 AVFoundation 에도
#   안 잡힌다 → release/profile 의 프레임 분석은 이 경로가 유일하다.
#   usage: pull_recording.sh [out.mp4]
set -euo pipefail
OUT="${1:-/tmp/device_recording.mp4}"
export PATH="$HOME/.local/bin:$PATH"
LATEST="$(pymobiledevice3 afc ls /DCIM/100APPLE 2>/dev/null | grep -iE '\.(mp4|mov)$' | tail -1)"
if [ -z "${LATEST}" ]; then
  echo "FAIL: /DCIM/100APPLE 에 영상이 없다 — 제어센터로 화면 기록을 먼저 찍어라"; exit 1
fi
echo "가져오는 중: ${LATEST}"
pymobiledevice3 afc pull "${LATEST}" "${OUT}" >/dev/null 2>&1
[ -s "$OUT" ] && echo "ok: $OUT ($(du -h "$OUT" | cut -f1))" || { echo "FAIL: 내려받기 실패"; exit 1; }
