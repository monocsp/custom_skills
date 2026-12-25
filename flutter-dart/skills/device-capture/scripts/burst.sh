#!/bin/bash
# 실기기 연속 캡처 — **한 프로세스에서** 돌려 터널 비용을 1회만 낸다.
#   usage: burst.sh <outdir> <장수> [간격초=0]
#   ⚠️ shot.sh 를 반복 호출하면 매 장마다 터널을 새로 만들어 10~20초씩 샌다.
set -euo pipefail
OUT="${1:?usage: burst.sh <outdir> <count> [gap]}"; N="${2:?}"; GAP="${3:-0}"
export PATH="$HOME/.local/bin:$PATH"
mkdir -p "$OUT"
python3 - "$OUT" "$N" "$GAP" <<'PY'
import subprocess, sys, time, pathlib
out, n, gap = pathlib.Path(sys.argv[1]), int(sys.argv[2]), float(sys.argv[3])
ok = 0
for i in range(1, n + 1):
    p = out / f"{i:03d}.png"
    r = subprocess.run(["pymobiledevice3", "developer", "dvt", "screenshot", str(p)],
                       capture_output=True, timeout=180)
    if p.exists() and p.stat().st_size > 0:
        ok += 1
    else:
        print(f"  {i:03d} 실패: {r.stderr.decode(errors='replace')[-160:]}")
    if gap: time.sleep(gap)
print(f"ok: {ok}/{n} → {out}")
PY
