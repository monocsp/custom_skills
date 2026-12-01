#!/bin/bash
# 실기기 화면 1장 — iOS 17+ DVT 경로. 빌드 모드 무관(debug/profile/release).
#   usage: shot.sh <out.png>
set -euo pipefail
OUT="${1:?usage: shot.sh <out.png>}"
export PATH="$HOME/.local/bin:$PATH"

if ! command -v pymobiledevice3 >/dev/null 2>&1; then
  echo "FAIL: pymobiledevice3 미설치 — 'pipx install pymobiledevice3'"; exit 1
fi
mkdir -p "$(dirname "$OUT")"
# ⚠️ `developer screenshot`(Deprecated API)이 아니라 `developer dvt screenshot` 이다.
#   전자는 iOS 17+ 에서 죽은 screenshotr 서비스를 탄다.
if pymobiledevice3 developer dvt screenshot "$OUT" >/dev/null 2>&1 && [ -s "$OUT" ]; then
  echo "ok: $OUT"
else
  echo "FAIL: 캡처 실패 — 기기 잠금 해제·신뢰·Developer Mode 를 확인해라"
  echo "  developer-mode: $(pymobiledevice3 amfi developer-mode-status 2>&1 | tail -1)"
  exit 1
fi
