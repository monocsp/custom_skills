#!/usr/bin/env python3
"""screen_json_map.py — 화면 캡처 위 네모 ↔ 응답 JSON 날것 줄을 선으로 잇는 그림을 만든다.

api-contract-map-report 스킬의 도구다. BE 가 준 API 문서의 응답 예시를 요약하지 않고 줄 그대로 오른쪽에
나열하고, 왼쪽 캡처에서 그 값이 그려지는 자리에 번호 네모를 친 뒤 같은 색 선으로 그 줄들과 잇는다.
서버 연동 계획서 2절에 쓰는 모양을 그대로 굳혔다.

명령
  grid   <out.png> <캡처…>            캡처에 5% 격자를 깔아 나란히 붙인다(네모 좌표를 읽는 용도)
  check  <spec.json> [--source 문서]  스펙을 검사한다. --source 를 주면 JSON 줄이 문서 원문에 있는지도 본다
  render <spec.json> <out.html> [--fragment]
                                       그림 HTML 을 만든다(캡처는 WebP data URI 로 박는다).
                                       --fragment 면 다른 보고서에 넣을 조각(<style> + 그림들)만 쓴다

스펙(JSON)
{
  "title": "쿠폰 — 화면과 응답 JSON",                // render 가 쓰는 페이지 제목(조각이면 무시)
  "screens": [{
    "key": "menu",                                  // 화면 id(겹치지 않게)
    "title": "④ 쿠폰 고르기",
    "source": "GET status → steps[0]",              // 오른쪽 위 회색 머리말
    "image": "<private>/handoff/…/a04.png",         // 스펙 파일 기준 상대경로나 절대경로
    "boxes": [                                      // 번호는 1부터 순서대로(배열 순서 = 번호)
      {"label": "할인", "box": [3, 79, 31, 14]},     // 캡처 폭·높이에 대한 퍼센트 x, y, w, h
      {"label": "안내 문구", "box": [22,77,56,7], "status": "decide"}   // decide = 사람이 정할 것(노랑 점선)
    ],
    "json": [                                       // 문서의 응답 예시 줄 그대로. 앞의 [n] 이 네모 번호
      "[1]    { \"code\": \"discount\", \"label\": \"할인\", \"keyword\": \"기본\" },",
      "// 주석 줄은 // 로 시작한다(회색, 연결해도 된다)"
    ]
  }]
}
status: wired(기본, 실선) · decide(사람 결정 필요, 점선) · missing(서버가 안 줌·앱이 안 읽음, 빨강 점선)

의존: Pillow. 그 밖에는 표준 라이브러리만 쓴다.
"""
import base64
import html
import io
import json
import pathlib
import re
import sys

try:
    from PIL import Image, ImageDraw
except ImportError:  # pragma: no cover
    sys.exit("Pillow 가 필요하다: python3 -m pip install Pillow")

COLS = ["#e11d48", "#2563eb", "#16a34a", "#d97706", "#7c3aed", "#0891b2", "#db2777", "#65a30d"]
DASH = {"wired": None, "decide": "6 4", "missing": "3 3"}
TAG = re.compile(r"^\[(\d{1,2})\]")
W_SVG, IW, IX, IY, PX, TX, LH = 800, 240, 10, 34, 300, 322, 15

CSS = """
.sjm{--sjm-fg:#111;--sjm-mut:#6b7280;--sjm-line:#d1d5db;--sjm-card:#fff;--sjm-fld:#f3f4f6}
@media (prefers-color-scheme:dark){.sjm{--sjm-fg:#e5e7eb;--sjm-mut:#9ca3af;--sjm-line:#374151;--sjm-card:#111827;--sjm-fld:#1f2937}}
.sjm .wide{overflow-x:auto;margin:14px 0;background:var(--sjm-card);border:1px solid var(--sjm-line);border-radius:10px;padding:6px}
.sjm svg .ft{font-size:14px;font-weight:700;fill:var(--sjm-fg)}
.sjm svg .fs{font-size:11px;fill:var(--sjm-mut)}
.sjm svg .j{font:10.5px ui-monospace,Menlo,monospace;fill:var(--sjm-fg)}
.sjm svg .jc{font:10.5px ui-monospace,Menlo,monospace;fill:var(--sjm-mut)}
.sjm svg .jbg{fill:var(--sjm-fld);stroke:var(--sjm-line)}
.sjm svg .frame{fill:none;stroke:var(--sjm-line)}
.sjm svg .bn{font-size:10px;font-weight:700;fill:#fff}
"""


def esc(s):
    return html.escape(str(s), quote=True)


def parse_line(raw):
    tags, s = [], raw
    while True:
        m = TAG.match(s)
        if not m:
            break
        tags.append(int(m.group(1)))
        s = s[m.end():]
    return tags, s


def resolve(spec_path, p):
    q = pathlib.Path(p)
    return q if q.is_absolute() else (pathlib.Path(spec_path).parent / q)


def load(spec_path):
    return json.loads(pathlib.Path(spec_path).read_text(encoding="utf-8"))


# ── check ──────────────────────────────────────────────────────────────

def _norm(s):
    return re.sub(r"\s+", "", s)


def _core(s):
    """대조할 몸통 — 끝의 쉼표·닫는 괄호는 줄을 나눈 자리에 따라 붙고 떨어지므로 뺀다."""
    return re.sub(r"[,\s]+$", "", _norm(s))


def _cols(s):
    """고정폭 글꼴에서 차지하는 칸 수(한글·전각은 2칸)."""
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in s)


MAX_COLS = 74  # 패널(폭 470px, 10.5px 고정폭)에 들어가는 칸 수


def check(spec_path, source=None):
    spec = load(spec_path)
    errs, warns = [], []
    src = _norm(pathlib.Path(source).read_text(encoding="utf-8")) if source else None
    screens = spec.get("screens")
    if not isinstance(screens, list) or not screens:
        sys.exit("✗ screens 가 비어 있다")
    keys = set()
    for si, sc in enumerate(screens):
        where = f"screens[{si}]({sc.get('key', '?')})"
        for f in ("key", "title", "image", "boxes", "json"):
            if f not in sc:
                errs.append(f"{where}: '{f}' 없음")
        if errs:
            continue
        if sc["key"] in keys:
            errs.append(f"{where}: key 가 겹친다")
        keys.add(sc["key"])
        img = resolve(spec_path, sc["image"])
        if not img.exists():
            errs.append(f"{where}: 캡처 없음 {img}")
        n_box = len(sc["boxes"])
        if n_box > len(COLS):
            errs.append(f"{where}: 네모가 {n_box}개 — {len(COLS)}개까지만 색이 갈린다. 화면을 나눠라")
        for bi, b in enumerate(sc["boxes"], 1):
            x, y, w, h = b.get("box", [None] * 4)
            if None in (x, y, w, h) or w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > 100.5 or y + h > 100.5:
                errs.append(f"{where} 네모 {bi}({b.get('label')}): box 가 0~100 퍼센트 범위 밖이다 {b.get('box')}")
            if b.get("status", "wired") not in DASH:
                errs.append(f"{where} 네모 {bi}: status 는 wired·decide·missing 가운데 하나다")
        used = set()
        for li, raw in enumerate(sc["json"], 1):
            tags, body = parse_line(raw)
            for t in tags:
                if t < 1 or t > n_box:
                    errs.append(f"{where} json {li}줄: [{t}] 에 해당하는 네모가 없다")
                used.add(t)
            if _cols(body) > MAX_COLS:
                warns.append(f"{where} json {li}줄이 {_cols(body)}칸이라 패널을 넘는다({MAX_COLS}칸까지) — 줄을 나눠라")
            if src is not None:
                core = body.split("//")[0] if not body.lstrip().startswith("//") else ""
                if core.strip() and "…" not in core and _core(core) not in src:
                    warns.append(f"{where} json {li}줄이 문서에 그대로 없다: {core.strip()[:70]}")
        for bi in range(1, n_box + 1):
            if bi not in used:
                errs.append(f"{where}: 네모 {bi}({sc['boxes'][bi-1].get('label')}) 와 이어진 JSON 줄이 없다")
    for w in warns:
        print("△", w)
    for e in errs:
        print("✗", e)
    print(f"{'OK' if not errs else 'FAIL'} — 화면 {len(screens)}개 · 오류 {len(errs)} · 문서 대조 경고 {len(warns)}")
    return 1 if errs else 0


# ── render ─────────────────────────────────────────────────────────────

def data_uri(path, width=480):
    im = Image.open(path).convert("RGB")
    h = round(im.height * width / im.width)
    im = im.resize((width, h))
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=72)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode(), im.width, im.height


def figure(spec_path, sc):
    uri, w0, h0 = data_uri(resolve(spec_path, sc["image"]))
    ih = round(IW * h0 / w0)
    py0 = IY + 16
    lines = [parse_line(r) for r in sc["json"]]
    out = [f'<text x="{IX}" y="20" class="ft">{esc(sc["title"])}</text>',
           f'<text x="{PX}" y="20" class="fs">{esc(sc.get("source", ""))}</text>',
           f'<image href="{uri}" x="{IX}" y="{IY}" width="{IW}" height="{ih}"/>',
           f'<rect x="{IX}" y="{IY}" width="{IW}" height="{ih}" class="frame"/>',
           f'<rect x="{PX}" y="{py0-12}" width="{W_SVG-PX-6}" height="{len(lines)*LH+12}" rx="6" class="jbg"/>']
    runs = {}
    for i, (tags, _) in enumerate(lines):
        for t in tags:
            r = runs.setdefault(t, [])
            if r and r[-1][1] == i - 1:
                r[-1][1] = i
            else:
                r.append([i, i])
    for i, (tags, body) in enumerate(lines):
        y = py0 + i * LH
        if tags:
            c = COLS[(tags[0] - 1) % len(COLS)]
            out.append(f'<rect x="{TX-4}" y="{y-10.5}" width="{W_SVG-TX-8}" height="{LH-1}" rx="3" fill="{c}" fill-opacity="0.13"/>')
        cls = "jc" if body.lstrip().startswith("//") else "j"
        out.append(f'<text x="{TX}" y="{y}" class="{cls}" xml:space="preserve">{esc(body)}</text>')
    for bi, b in enumerate(sc["boxes"]):
        n, c = bi + 1, COLS[bi % len(COLS)]
        dash = DASH[b.get("status", "wired")]
        da = f' stroke-dasharray="{dash}"' if dash else ""
        x, y, w, h = b["box"]
        bx, by, bw, bh = IX + IW * x / 100, IY + ih * y / 100, IW * w / 100, ih * h / 100
        bar = TX - 6 - (n - 1) * 4
        out.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="3" fill="none" stroke="{c}" stroke-width="2.2"{da}/>')
        out.append(f'<circle cx="{bx+2:.1f}" cy="{by+2:.1f}" r="8" fill="{c}"/>'
                   f'<text x="{bx+2:.1f}" y="{by+5.5:.1f}" text-anchor="middle" class="bn">{n}</text>')
        sx, sy = min(bx + bw, IX + IW), by + bh / 2
        for a, z in runs.get(n, []):
            y1, y2 = py0 + a * LH - 10, py0 + z * LH + 3
            my = (y1 + y2) / 2
            out.append(f'<line x1="{bar}" y1="{y1}" x2="{bar}" y2="{y2}" stroke="{c}" stroke-width="3" stroke-linecap="round"/>')
            out.append(f'<path d="M{sx:.1f},{sy:.1f} C{sx+40:.1f},{sy:.1f} {bar-45},{my:.1f} {bar-1},{my:.1f}" '
                       f'fill="none" stroke="{c}" stroke-width="1.6"{da}/>')
            out.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="2.6" fill="{c}"/>')
    ly = py0 + len(lines) * LH + 14
    legend = "   ".join(
        f'<tspan fill="{COLS[i % len(COLS)]}" font-weight="700">{i+1}</tspan> {esc(b.get("label", ""))}'
        + (" (결정 필요)" if b.get("status") == "decide" else " (빠짐)" if b.get("status") == "missing" else "")
        for i, b in enumerate(sc["boxes"]))
    out.append(f'<text x="{PX}" y="{ly}" class="fs">{legend}</text>')
    hh = max(IY + ih + 10, ly + 10)
    return (f'<div class="wide" data-scroll-ok="화면 캡처와 JSON 줄을 선으로 잇는 관계도 — 좌우 위치가 곧 뜻">'
            f'<svg viewBox="0 0 {W_SVG} {hh}" style="width:{W_SVG}px;height:auto;display:block" role="img" '
            f'aria-label="{esc(sc["title"])} 매핑">{"".join(out)}</svg></div>')


def render(spec_path, out_path, fragment=False):
    spec = load(spec_path)
    figs = "\n".join(figure(spec_path, sc) for sc in spec["screens"])
    body = f'<style>{CSS}</style>\n<div class="sjm">\n{figs}\n</div>'
    if not fragment:
        title = esc(spec.get("title", "화면과 응답 JSON"))
        body = (f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">'
                f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>'
                f'<style>body{{margin:0;padding:16px;font-family:-apple-system,"Apple SD Gothic Neo",sans-serif;}}'
                f'@media (prefers-color-scheme:dark){{body{{background:#0b0f17;color:#e5e7eb}}}}</style></head>'
                f'<body><h1 style="font-size:20px">{title}</h1>\n{body}\n</body></html>')
    pathlib.Path(out_path).write_text(body, encoding="utf-8")
    print(f"OK — {out_path} (화면 {len(spec['screens'])}개, {len(body)//1024}KB)")
    return 0


# ── grid ───────────────────────────────────────────────────────────────

def grid(out, files, width=330):
    tiles = []
    for f in files:
        im = Image.open(f).convert("RGB")
        h = int(im.height * width / im.width)
        im = im.resize((width, h))
        d = ImageDraw.Draw(im)
        for i in range(1, 20):
            x, y = int(width * i / 20), int(h * i / 20)
            d.line([(x, 0), (x, h)], fill=(255, 0, 0) if i % 2 == 0 else (255, 180, 180), width=1)
            d.line([(0, y), (width, y)], fill=(0, 0, 255) if i % 2 == 0 else (180, 180, 255), width=1)
            if i % 2 == 0:
                d.text((x + 1, 1), str(i * 5), fill=(255, 0, 0))
                d.text((1, y + 1), str(i * 5), fill=(0, 0, 255))
        tiles.append(im)
    H = max(t.height for t in tiles)
    cv = Image.new("RGB", (width * len(tiles) + 6 * (len(tiles) - 1), H), "white")
    for k, t in enumerate(tiles):
        cv.paste(t, (k * (width + 6), 0))
    cv.save(out)
    print(f"OK — {out} ({len(files)}장, 격자 5% · 진한 선 10%)")
    return 0


def main(argv):
    if len(argv) < 2 or argv[1] not in ("grid", "check", "render"):
        print(__doc__)
        return 2
    cmd, rest = argv[1], argv[2:]
    if cmd == "grid" and len(rest) >= 2:
        return grid(rest[0], rest[1:])
    if cmd == "check" and rest:
        src = rest[rest.index("--source") + 1] if "--source" in rest else None
        return check(rest[0], src)
    if cmd == "render" and len(rest) >= 2:
        return render(rest[0], rest[1], "--fragment" in rest)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))