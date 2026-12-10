#!/usr/bin/env python3
"""Marionette 조작을 세션에서 여섯 번 따로 호출하면 sim_steps 사용을 한 번 알린다."""
import fcntl
import json
import os
import re
import sys
import tempfile
from pathlib import Path

THRESHOLD = 6
OPS = re.compile(r"^mcp__marionette__(tap|enter_text|scroll_to|swipe|long_press|press_back_button)$")
STORE = os.path.join(os.path.expanduser("~"), ".cache", "flutter-dart-skills", "marionette_hint")
HINT = ("[marionette_hint] 이 세션에서 marionette 조작을 %d번 따로 불렀다. 누를 키(qa_*)와 순서가 정해져 있으면 "
        ".claude/skills/develop-looping-process/scripts/sim_steps.py 로 한 번에 돌린다. 단계 JSON([{\"tap\":\"qa_x\"},{\"wait_for\":\"qa_y\"},{\"shot\":\"01\"}…])을 "
        "쓰고 «python3 .claude/skills/develop-looping-process/scripts/sim_steps.py --vm-uri <ws://…/ws> --udid <UDID> --steps <파일> --out <폴더>» 를 부른다. "
        "늦게 뜨는 키는 스스로 기다리고, 실패한 단계에서 캡처와 보이는 키 목록을 남긴다. 화면을 보며 골라야 하는 조작만 지금처럼 한다.")


def decide(payload, store=STORE):
    name = str(payload.get("tool_name") or "")
    if not OPS.match(name):
        return None
    sid = re.sub(r"[^A-Za-z0-9_-]", "", str(payload.get("session_id") or "nosession"))[:80] or "nosession"
    os.makedirs(store, exist_ok=True)
    path = os.path.join(store, sid)
    with open(path, "a+", encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        fh.seek(0)
        count = fh.read().strip()
        n = (int(count) if count.isdecimal() else 0) + 1
        fh.seek(0)
        fh.truncate()
        fh.write(str(n))
        fh.flush()
    if n != THRESHOLD:
        return None
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": HINT % n}}


def selftest():
    import shutil
    d = tempfile.mkdtemp()
    fails = []
    outs = [decide({"tool_name": "mcp__marionette__tap", "session_id": "s1"}, d) for _ in range(9)]
    if [i for i, o in enumerate(outs) if o] != [THRESHOLD - 1]:
        fails.append(f"한 번만 {THRESHOLD}번째: {[bool(o) for o in outs]}")
    if decide({"tool_name": "mcp__marionette__take_screenshots", "session_id": "s2"}, d) is not None:
        fails.append("캡처는 세지 않는다")
    if decide({"tool_name": "Bash", "session_id": "s2"}, d) is not None:
        fails.append("다른 도구")
    outs2 = [decide({"tool_name": "mcp__marionette__enter_text", "session_id": "s3"}, d) for _ in range(THRESHOLD)]
    if not outs2[-1] or "sim_steps.py" not in outs2[-1]["hookSpecificOutput"]["additionalContext"]:
        fails.append("세션별로 따로 센다")
    shutil.rmtree(d, ignore_errors=True)
    # 배선: marionette-hook.json 의 PostToolUse 에 이 훅이 탭 matcher 로 걸려 있나
    template = Path(__file__).resolve().parent.parent / "references/marionette-hook.json"
    try:
        hooks = json.loads(template.read_text(encoding="utf-8"))["hooks"]["PostToolUse"]
        wired = [h for h in hooks if any("marionette_hint.py" in x.get("command", "") for x in h.get("hooks", []))]
        if not wired or not all(re.search(wired[0]["matcher"], "mcp__marionette__" + op) for op in ("tap", "enter_text", "scroll_to")):
            fails.append("marionette-hook.json PostToolUse 배선이 없거나 matcher 가 탭·글 넣기·스크롤을 못 잡는다")
    except (OSError, ValueError, KeyError) as e:
        fails.append(f"marionette-hook.json 을 못 읽었다: {e}")
    print("━━━ marionette_hint selftest " + ("통과" if not fails else "실패: " + "; ".join(fails)))
    return 1 if fails else 0


def main():
    if sys.argv[1:2] == ["--selftest"]:
        return selftest()
    try:
        out = decide(json.load(sys.stdin))
        if out:
            sys.stdout.write(json.dumps(out, ensure_ascii=False))
    except Exception:  # noqa: BLE001 훅은 작업을 막지 않는다
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
