#!/usr/bin/env python3
"""수정 전/후(+기대) 캡처를 라벨 붙여 한 장으로 잇는다 — 보고서의 기본 그림.

    python3 stitch_compare.py out.png "수정 전:before.png" "수정 후:after.png" ["정본(Figma):fig.png"]
      [--height 1200] [--crop x,y,w,h@패널번호]

  왜 스크립트인가: 사람이 읽는 보고서에서 가장 많이 하는 일이 "같은 자리 두 장을 나란히 놓기"인데,
  매번 PIL 스니펫을 새로 쓰면 패널 높이·라벨·여백이 보고서마다 달라져 비교가 안 된다.
  캡처 해상도(2x/3x)가 서로 달라도 **높이를 맞춰** 나란히 놓는다.

  ⚠️ 여기서 나온 그림은 '대조'만 한다. 어디가 문제인지 **표시**는 annotate.py 가 한다
     (docs/project-guide/impl/settings-understanding/annotate.py — 번호박스·화살표·말풍선).
     순서: 캡처 → annotate.py 로 각 장에 표시 → 이 스크립트로 나란히.
"""
import argparse
import sys

from PIL import Image, ImageDraw, ImageFont

PAD, LABEL_H, GAP = 24, 56, 20
BG, FG = (250, 249, 248), (37, 32, 30)


def font(size, bold=True):
    cands = (["/System/Library/Fonts/Supplemental/AppleGothic.ttf",
              "/System/Library/Fonts/AppleSDGothicNeo.ttc"] if not bold else
             ["/System/Library/Fonts/AppleSDGothicNeo.ttc",
              "/System/Library/Fonts/Supplemental/AppleGothic.ttf"])
    for p in cands:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default()


def parse_panel(spec):
    if ":" not in spec:
        sys.exit(f"패널 형식은 '라벨:경로' 다: {spec!r}")
    label, path = spec.split(":", 1)
    return label.strip(), path.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("panels", nargs="+", help="'라벨:경로' 를 2~4개")
    ap.add_argument("--height", type=int, default=1200, help="패널 세로 픽셀(기본 1200)")
    ap.add_argument("--crop", help="x,y,w,h — 모든 패널에 같은 비율로 잘라 확대(원본 논리폭 기준)")
    ap.add_argument("--frame-width", type=float, default=None,
                    help="--crop 좌표가 기준하는 논리 폭(예 SE 375 · 16 Pro 402). 생략 시 픽셀 좌표로 본다")
    a = ap.parse_args()
    if not 2 <= len(a.panels) <= 4:
        sys.exit("패널은 2~4개")

    imgs, labels = [], []
    for spec in a.panels:
        label, path = parse_panel(spec)
        im = Image.open(path).convert("RGB")
        if a.crop:
            x, y, w, h = (float(v) for v in a.crop.split(","))
            k = im.width / a.frame_width if a.frame_width else 1.0
            im = im.crop((int(x * k), int(y * k), int((x + w) * k), int((y + h) * k)))
        scale = a.height / im.height
        imgs.append(im.resize((max(1, int(im.width * scale)), a.height), Image.LANCZOS))
        labels.append(label)

    W = PAD * 2 + sum(i.width for i in imgs) + GAP * (len(imgs) - 1)
    H = LABEL_H + a.height + PAD
    canvas = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(canvas)
    f = font(max(20, a.height // 46))

    x = PAD
    for im, label in zip(imgs, labels):
        d.text((x, (LABEL_H - f.size) // 2), label, fill=FG, font=f)
        canvas.paste(im, (x, LABEL_H))
        d.rectangle([x, LABEL_H, x + im.width - 1, LABEL_H + im.height - 1],
                    outline=(220, 216, 213), width=1)
        x += im.width + GAP

    canvas.save(a.out)
    print(f"[stitch] {a.out}  {W}x{H}  패널 {len(imgs)}")


if __name__ == "__main__":
    main()
