"""영상에서 «화면이 멈춘» 구간을 찾는다 — 연속 동일 프레임.

왜 이게 필요한가: 「버벅인다」는 신고를 눈으로 재현하려 들면 놓친다. 30fps 로 펴서 직전
프레임과 픽셀이 **완전히 동일한** 구간을 세면, 「대기 중이라 정적인 화면」과 「렌더가 아예
안 도는 프레임」이 갈린다. 후자만 결함 후보다.

usage: find_stalls.py <video.mp4> [최소정지초=0.2]
"""
import pathlib, shutil, subprocess, sys, tempfile
from PIL import Image, ImageChops

src = pathlib.Path(sys.argv[1])
min_s = float(sys.argv[2]) if len(sys.argv) > 2 else 0.2
tmp = pathlib.Path(tempfile.mkdtemp())
subprocess.run(['ffmpeg', '-v', 'error', '-i', str(src), '-vf', 'fps=30,scale=180:-1',
                str(tmp / '%05d.png'), '-y'], check=True)
fs = sorted(tmp.glob('*.png'))
prev, runs, cur, st = None, [], 0, 0
for i, f in enumerate(fs):
    im = Image.open(f).convert('RGB')
    if prev is not None:
        if ImageChops.difference(im, prev).getbbox() is None:
            if cur == 0: st = i
            cur += 1
        else:
            if cur >= min_s * 30: runs.append((st, cur))
            cur = 0
    prev = im
if cur >= min_s * 30: runs.append((st, cur))
print(f'{src.name}: {len(fs)}프레임 ({len(fs)/30:.1f}s) · 정지 {len(runs)}구간')
for s, n in runs:
    print(f'  {s/30:7.2f}s ~ {(s+n)/30:7.2f}s   {n:4d}프레임  {n/30:.2f}s')
shutil.rmtree(tmp, ignore_errors=True)
