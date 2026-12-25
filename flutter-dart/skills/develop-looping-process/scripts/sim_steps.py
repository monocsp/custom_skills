#!/usr/bin/env python3
"""sim_steps — 정해진 조작(누르기·글 넣기·끌기·기다리기·확인·캡처)을 모델 없이 차례로 돌리고 결과 JSON 하나를 남긴다.

sim_drive.py 와의 차이. sim_drive 는 시나리오 문장을 저렴한 모델에게 맡겨 몬다(화면을 보며 판단해야 할 때). 이 스크립트는
키(qa_*)로 짚을 수 있는 정해진 순서만 돈다 — 모델이 없어 빠르고 비용이 0 이다. 키가 없거나 화면을 보고 골라야 하면 sim_drive 를 쓴다.

단계(JSON 배열, 위에서부터 차례로):
  {"tap": "qa_x"}                         누르기. 키가 화면에 나올 때까지 기다린다(기본 8초, "timeout" 으로 바꾼다)
  {"long_press": "qa_x", "ms": 900}       길게 누르기
  {"text": "안녕", "key": "qa_input"}      글 넣기(key 를 빼면 지금 포커스된 칸)
  {"scroll_to": "qa_x"}                   스크롤해서 키를 화면에 들인다
  {"swipe": "qa_x", "dir": "up", "distance": 300}
  {"back": true}                          앱 안 뒤로 가기
  {"wait_for": "qa_x", "timeout": 10}     키가 보일 때까지 기다린다(못 보면 실패)
  {"wait_gone": "qa_x", "timeout": 10}    키가 사라질 때까지 기다린다
  {"expect": ["qa_a", "qa_b"]}            지금 보이는지 확인(기다리지 않는다)
  {"expect_absent": "qa_x"}               지금 안 보이는지 확인
  {"shot": "01_home"}                     캡처 → <out>/01_home.png
  {"sleep": 1.5}                          기다리기(초)
  {"ext": "app.rebuildTally", "args": {"action": "start"}}   QA 빌드의 확장 호출(결과 글을 남긴다)
  모든 단계에 "name"(사람이 읽을 이름)과 "optional": true(실패해도 계속)를 붙일 수 있다.

  사용:
    sim_steps.py --vm-uri ws://127.0.0.1:XXXX/xxxx=/ws --steps <steps.json> --out <폴더> [--udid <UDID> | --platform android]
                 [--keep-going]
    sim_steps.py --selftest

  실패한 단계에서는 그 순간의 캡처(<번호>_fail.png)와 보이는 키 목록을 남기고 멈춘다(--keep-going 이면 이어 간다).
  결과: <out>/result.json, 마지막 줄 ::sim-steps::<json>(passed·failed_at·steps·shots).
  exit: 0 모든 단계 통과 · 1 실패한 단계가 있다 · 2 연결·입력 오류
  ⚠️ 기기 하나에 조작하는 쪽은 하나만 둔다(sim_drive·marionette 도구와 같은 기기를 동시에 몰지 않는다).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import time

MARK = "::sim-steps::"
ACTIONS = ("tap", "long_press", "text", "scroll_to", "swipe", "back", "wait_for", "wait_gone", "expect",
           "expect_absent", "shot", "sleep", "ext")


def qa_key(key):
    return isinstance(key, str) and key.startswith("qa_") and len(key) > 3


def seconds(value):
    return type(value) in (int, float) and 0 <= value < math.inf


def validate(steps):
    probs = []
    if not isinstance(steps, list) or not steps:
        return ["단계는 비어 있지 않은 JSON 배열이어야 한다"]
    for i, s in enumerate(steps):
        if not isinstance(s, dict):
            probs.append(f"{i}: 객체가 아니다")
            continue
        acts = [k for k in ACTIONS if k in s]
        if len(acts) != 1:
            probs.append(f"{i}: 동작 키가 정확히 하나여야 한다(지금 {acts or '없음'}) — 쓸 수 있는 것: {', '.join(ACTIONS)}")
            continue
        a = acts[0]
        if a in ("tap", "long_press", "scroll_to", "swipe", "wait_for", "wait_gone", "expect_absent") \
                and not qa_key(s[a]):
            probs.append(f"{i}: {a} 값은 qa_ 로 시작하는 키여야 한다")
        if a == "expect":
            keys = s[a] if isinstance(s[a], list) else [s[a]]
            if not keys or not all(map(qa_key, keys)):
                probs.append(f"{i}: expect 값은 qa_ 키 또는 비어 있지 않은 키 목록이어야 한다")
        if a == "text" and (not isinstance(s[a], str) or ("key" in s and not qa_key(s["key"]))):
            probs.append(f"{i}: text 는 문자열, key 는 qa_ 키여야 한다")
        if "timeout" in s and not seconds(s["timeout"]):
            probs.append(f"{i}: timeout 값은 0 이상의 유한한 초다")
        if a == "ext" and (not isinstance(s[a], str) or not s[a] or not isinstance(s.get("args", {}), dict)):
            probs.append(f"{i}: ext 는 확장 이름, args 는 객체여야 한다")
        if a == "shot" and not (isinstance(s[a], str) and s[a] and "/" not in s[a] and ".." not in s[a]):
            probs.append(f"{i}: shot 값은 파일 이름(경로 없이)이어야 한다")
        if a == "swipe" and s.get("dir") not in ("up", "down", "left", "right"):
            probs.append(f"{i}: swipe 에는 dir(up·down·left·right)가 있어야 한다")
        if a == "sleep" and not seconds(s[a]):
            probs.append(f"{i}: sleep 값은 초(숫자)다")
    return probs


class Runner:
    def __init__(self, driver, out, shooter, keep_going=False, clock=time):
        self.d, self.out, self.shoot, self.keep, self.clock = driver, out, shooter, keep_going, clock

    def visible(self):
        return set(self.d.keys_full())

    @staticmethod
    def matches(key, visible):
        return [key] if key in visible else sorted(k for k in visible if k.startswith(key + "@"))

    def wait(self, key, timeout, gone=False):
        end = self.clock.time() + timeout
        while True:
            vis = self.visible()
            if bool(self.matches(key, vis)) != gone:
                return True, vis
            if self.clock.time() >= end:
                return False, vis
            self.clock.sleep(0.4)

    def one(self, i, s):
        a = next(k for k in ACTIONS if k in s)
        v = s[a]
        to = float(s.get("timeout", 8))
        if a in ("tap", "long_press", "swipe") or (a == "text" and s.get("key")):
            key = v if a != "text" else s["key"]
            ok, vis = self.wait(key, to)
            matches = self.matches(key, vis)
            if not ok or len(matches) != 1:
                reason = "여러 키와 일치한다" if ok else f"{to:g}초 안에 화면에 안 나왔다"
                return False, f"{key} {reason}", sorted(vis)[:40]
            key = matches[0]
        if a == "tap":
            self.d.tap(key)
        elif a == "long_press":
            self.d.long_press(key, s.get("ms"))
        elif a == "text":
            self.d.enter_text(v, key if s.get("key") else None)
        elif a == "scroll_to":
            self.d.scroll_to(v)
        elif a == "swipe":
            self.d.swipe(key, s["dir"], s.get("distance"))
        elif a == "back":
            self.d.press_back()
        elif a in ("wait_for", "wait_gone"):
            ok, vis = self.wait(v, to, gone=(a == "wait_gone"))
            if not ok:
                return False, f"{v} 가 {to:g}초 안에 {'사라지지' if a == 'wait_gone' else '나오지'} 않았다", sorted(vis)[:40]
        elif a == "expect":
            vis = self.visible()
            miss = [k for k in (v if isinstance(v, list) else [v]) if not self.matches(k, vis)]
            if miss:
                return False, "안 보인다: " + ", ".join(miss), sorted(vis)[:40]
        elif a == "expect_absent":
            vis = self.visible()
            if self.matches(v, vis):
                return False, f"{v} 가 보인다", sorted(vis)[:40]
        elif a == "shot":
            path = os.path.join(self.out, v if v.endswith(".png") else v + ".png")
            err = self.shoot(path)
            if err:
                return False, f"캡처 실패: {err}", []
            return True, path, []
        elif a == "sleep":
            self.clock.sleep(float(v))
        elif a == "ext":
            return True, (self.d.call_extension(v, s.get("args")) or "")[:400], []
        return True, "", []

    def run(self, steps):
        res, shots, failed_at = [], [], None
        for i, s in enumerate(steps):
            t0 = self.clock.time()
            try:
                ok, msg, vis = self.one(i, s)
            except Exception as e:  # noqa: BLE001  드라이버 오류도 그 단계의 실패로 남긴다
                ok, msg, vis = False, f"{type(e).__name__}: {str(e)[:300]}", []
            row = {"i": i, "step": s, "ok": ok, "ms": int((self.clock.time() - t0) * 1000)}
            if msg:
                row["detail"] = msg
            if ok and "shot" in s:
                shots.append(msg)
            if not ok:
                row["visible_keys"] = vis
                fp = os.path.join(self.out, f"{i:02d}_fail.png")
                try:
                    shot_error = self.shoot(fp)
                except (OSError, subprocess.SubprocessError) as e:
                    shot_error = str(e)
                if shot_error:
                    row["capture_error"] = shot_error
                else:
                    row["fail_shot"] = fp
                if not s.get("optional"):
                    failed_at = i if failed_at is None else failed_at
            res.append(row)
            if not ok and not s.get("optional") and not self.keep:
                break
        return {"passed": failed_at is None, "failed_at": failed_at, "steps": res, "shots": shots,
                "ran": len(res), "total": len(steps)}


def shooter_for(platform, udid):
    def shoot(path):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        if platform == "android":
            cmd = ["adb"] + (["-s", udid] if udid else []) + ["exec-out", "screencap", "-p"]
            r = subprocess.run(cmd, capture_output=True, timeout=30)
            if r.returncode != 0 or not r.stdout:
                return (r.stderr or b"").decode(errors="replace")[:200] or "빈 캡처"
            open(path, "wb").write(r.stdout)
            return None
        r = subprocess.run(["xcrun", "simctl", "io", udid or "booted", "screenshot", path], capture_output=True,
                           text=True, timeout=30)
        return None if r.returncode == 0 else (r.stderr or r.stdout)[:200]
    return shoot


def finish(res, rc, out=None):
    res["exit"] = rc
    if out:
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, "result.json"), "w", encoding="utf-8") as fh:
            json.dump(res, fh, ensure_ascii=False, indent=1)
    brief = {k: res.get(k) for k in ("passed", "failed_at", "ran", "total", "shots", "exit", "reasons", "result")}
    if res.get("failed_at") is not None:
        st = res["steps"][res["failed_at"]] if res["failed_at"] < len(res.get("steps", [])) else {}
        brief["failed"] = {k: st.get(k) for k in ("step", "detail", "fail_shot")}
    print(MARK + json.dumps(brief, ensure_ascii=False), flush=True)
    return rc


def selftest():
    import tempfile
    fails = []

    def check(n, c, d=""):
        if not c:
            fails.append(f"{n}: {d}")

    class Clock:
        def __init__(self):
            self.t = 0.0
        def time(self):
            return self.t
        def sleep(self, s):
            self.t += s

    class Fake:
        """화면 키를 단계마다 바꾸는 가짜 드라이버. appear[k] = 그 시각 뒤에 보인다."""
        def __init__(self, clock, screen, appear=None, gone_at=None):
            self.c, self.screen, self.appear, self.gone_at, self.calls = clock, set(screen), appear or {}, gone_at or {}, []
        def keys_full(self):
            vis = set(self.screen) | {k for k, t in self.appear.items() if self.c.t >= t}
            return sorted(k for k in vis if not (k in self.gone_at and self.c.t >= self.gone_at[k]))
        def tap(self, k):
            self.calls.append(("tap", k))
            if k == "qa_boom":
                raise RuntimeError("tool tap isError")
        def long_press(self, k, ms=None):
            self.calls.append(("long", k, ms))
        def enter_text(self, t, k=None):
            self.calls.append(("text", t, k))
        def scroll_to(self, k):
            self.calls.append(("scroll", k))
            self.screen.add(k)
        def swipe(self, k, d, dist=None):
            self.calls.append(("swipe", k, d, dist))
        def press_back(self):
            self.calls.append(("back",))
            return "ok"
        def call_extension(self, e, a=None):
            self.calls.append(("ext", e, a))
            return '{"rebuilt": 3}'

    tmp = tempfile.mkdtemp(prefix="sim_steps_selftest.")
    shots = []

    def shoot(p):
        shots.append(p)
        open(p, "wb").write(b"png")
        return None

    # ① 정상 흐름 — 늦게 나오는 키를 기다려 누른다, 글 넣기·확장·캡처·사라짐 기다리기
    c = Clock()
    f = Fake(c, {"qa_home", "qa_input"}, appear={"qa_next": 2.0}, gone_at={"qa_spinner": 3.0})
    f.screen.add("qa_spinner")
    steps = [{"tap": "qa_home"}, {"text": "안녕", "key": "qa_input"}, {"tap": "qa_next"},
             {"wait_gone": "qa_spinner", "timeout": 5}, {"ext": "app.rebuildTally", "args": {"action": "stop"}},
             {"shot": "01_done"}, {"expect": ["qa_home", "qa_next"]}, {"expect_absent": "qa_spinner"}, {"back": True},
             {"swipe": "qa_home", "dir": "up", "distance": 300}, {"long_press": "qa_home", "ms": 900}, {"sleep": 1}]
    check("검사 통과", validate(steps) == [], validate(steps))
    r = Runner(f, tmp, shoot, clock=c).run(steps)
    check("정상 흐름 통과", r["passed"] and r["ran"] == len(steps), r)
    check("늦은 키를 기다려 누름", ("tap", "qa_next") in f.calls and c.t >= 2.0, (f.calls, c.t))
    check("확장 결과 남김", '"rebuilt"' in r["steps"][4].get("detail", ""), r["steps"][4])
    check("캡처 경로", r["shots"] == [os.path.join(tmp, "01_done.png")], r["shots"])
    # ② 안 나오는 키 → 그 단계에서 멈추고 실패 캡처·보이는 키를 남긴다
    c = Clock()
    f = Fake(c, {"qa_home"})
    shots.clear()
    r = Runner(f, tmp, shoot, clock=c).run([{"tap": "qa_home"}, {"tap": "qa_missing", "timeout": 3}, {"tap": "qa_home"}])
    check("없는 키 실패", not r["passed"] and r["failed_at"] == 1 and r["ran"] == 2, r)
    check("실패 캡처", r["steps"][1].get("fail_shot", "").endswith("01_fail.png") and r["steps"][1]["visible_keys"] == ["qa_home"], r["steps"][1])
    check("기다린 시간", 3.0 <= c.t <= 3.5, c.t)
    # ③ optional 은 실패해도 계속, --keep-going 은 실패 뒤에도 끝까지
    c = Clock()
    f = Fake(c, {"qa_home"})
    r = Runner(f, tmp, shoot, clock=c).run([{"tap": "qa_x", "timeout": 1, "optional": True}, {"tap": "qa_home"}])
    check("optional 계속", r["passed"] and r["ran"] == 2, r)
    c = Clock()
    f = Fake(c, {"qa_home"})
    r = Runner(f, tmp, shoot, keep_going=True, clock=c).run([{"expect": "qa_x"}, {"tap": "qa_home"}])
    check("keep-going", not r["passed"] and r["failed_at"] == 0 and r["ran"] == 2, r)
    # ④ 드라이버 오류도 실패로 남긴다
    c = Clock()
    f = Fake(c, {"qa_boom"})
    r = Runner(f, tmp, shoot, clock=c).run([{"tap": "qa_boom"}])
    check("드라이버 오류", not r["passed"] and "isError" in r["steps"][0]["detail"], r)
    # ⑤ 키에 @ 꼬리가 붙은 항목도 찾는다(목록 항목 키)
    c = Clock()
    f = Fake(c, {"qa_notice_item_NULL@0b0f"})
    r = Runner(f, tmp, shoot, clock=c).run([{"expect": "qa_notice_item_NULL"}])
    check("@ 꼬리", r["passed"], r)
    # ⑥ 입력 검사
    bad = [{"tap": "home"}, {"tap": "qa_a", "shot": "x"}, {"swipe": "qa_a"}, {"shot": "../x"}, {"sleep": "1"}, {"fly": 1}]
    probs = validate(bad)
    check("입력 검사 6건", len(probs) == 6, probs)
    check("빈 단계", validate([]) != [])
    if fails:
        print("━━━ sim_steps selftest 실패 %d건" % len(fails))
        for x in fails:
            print("  ✗", x)
        return 1
    print("━━━ sim_steps selftest 통과 (6묶음)")
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--selftest"]:
        return selftest()
    ap = argparse.ArgumentParser(prog="sim_steps")
    ap.add_argument("--vm-uri", required=True)
    ap.add_argument("--steps", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--udid", required=True, help="VM URI 와 같은 기기의 UDID 또는 Android serial")
    ap.add_argument("--platform", choices=("ios", "android"), default="ios")
    ap.add_argument("--keep-going", action="store_true")
    a = ap.parse_args(argv)
    try:
        steps = json.load(open(a.steps, encoding="utf-8"))
    except (OSError, ValueError) as e:
        return finish({"reasons": [f"단계 파일을 못 읽었다: {e}"]}, 2)
    probs = validate(steps)
    if probs:
        return finish({"reasons": probs}, 2)
    from marionette_driver import MarionetteDriver  # noqa: E402
    d = MarionetteDriver(a.vm_uri)
    try:
        d.connect()
    except Exception as e:  # noqa: BLE001
        d.close()
        return finish({"reasons": [f"marionette 연결 실패: {e}"]}, 2)
    try:
        res = Runner(d, a.out, shooter_for(a.platform, a.udid), a.keep_going).run(steps)
    finally:
        d.close()
    return finish(res, 0 if res["passed"] else 1, a.out)


if __name__ == "__main__":
    sys.exit(main())
