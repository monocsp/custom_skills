#!/usr/bin/env python3
"""이미 실행 중인 Flutter QA 앱에 연결하는 Marionette MCP stdio 클라이언트."""
import sys
import os
import re
import glob
import json
import time
import queue
import shlex
import threading
import subprocess

REPO = os.getcwd()
DART_BIN = os.path.join(REPO, ".fvm", "flutter_sdk", "bin")
PUBCACHE_BIN = os.path.expanduser("~/.pub-cache/bin")
PUBCACHE_GLOBAL = os.path.expanduser("~/.pub-cache/global_packages")


def _fvm_version():
    fvmrc = os.path.join(REPO, ".fvmrc")
    try:
        text = open(fvmrc).read()
    except OSError:
        return None
    match = re.search(r'"flutter"\s*:\s*"([^"]+)"', text)
    return match.group(1) if match else None


def _dart_executable():
    env_dart = os.environ.get("MARIONETTE_DART")
    if env_dart and os.path.exists(env_dart):
        return env_dart

    candidates = [
        os.path.join(REPO, ".fvm", "flutter_sdk", "bin", "cache", "dart-sdk", "bin", "dart"),
    ]
    version = _fvm_version()
    if version:
        candidates.append(
            os.path.expanduser(f"~/fvm/versions/{version}/bin/cache/dart-sdk/bin/dart")
        )
    for path in candidates:
        if os.path.exists(path):
            return path
    return "dart"


def _marionette_command():
    env_command = os.environ.get("MARIONETTE_MCP_COMMAND")
    if env_command:
        return shlex.split(env_command)

    snapshots = sorted(
        glob.glob(
            os.path.join(
                PUBCACHE_GLOBAL,
                "marionette_mcp",
                "bin",
                "marionette_mcp.dart-*.snapshot",
            )
        )
    )
    if snapshots:
        return [_dart_executable(), snapshots[-1], "--log-level", "WARNING"]
    return ["marionette_mcp", "--log-level", "WARNING"]


def log(msg):
    print(f"[driver] {msg}", file=sys.stderr)


class MarionetteDriver:
    def __init__(self, ws):
        self.ws = ws
        self.proc = None
        self.q = queue.Queue()
        self._id = 0

    # ---- MCP stdio ----
    def _start_mcp(self):
        env = dict(os.environ)
        env["PATH"] = DART_BIN + ":" + PUBCACHE_BIN + ":" + env.get("PATH", "")
        self.proc = subprocess.Popen(_marionette_command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=None, text=True, env=env, bufsize=1)
        def read(stream):
            with stream:
                for line in stream:
                    self.q.put(line)
            self.q.put(None)

        threading.Thread(target=read, args=(self.proc.stdout,), daemon=True).start()

    def _send(self, method, params=None, notify=False):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not notify:
            self._id += 1
            msg["id"] = self._id
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()
        return msg.get("id")

    def _wait(self, wid, timeout=45):
        end = time.time() + timeout
        while time.time() < end:
            try:
                line = self.q.get(timeout=1)
            except queue.Empty:
                continue
            if line is None:
                raise RuntimeError("Marionette MCP 연결이 끊겼다")
            line = line.strip()
            if not line:
                continue
            try:
                o = json.loads(line)
            except Exception:
                continue
            if o.get("id") == wid:
                return o
        return None

    def _call(self, name, args=None, timeout=45):
        r = self._wait(self._send("tools/call", {"name": name, "arguments": args or {}}), timeout)
        if not r or "result" not in r:
            raise RuntimeError(f"tool {name} 실패: {json.dumps(r)[:200] if r else 'timeout'}")
        if r["result"].get("isError"):
            raise RuntimeError(f"tool {name} isError: {self._text(r)[:200]}")
        return r

    @staticmethod
    def _text(r):
        return "\n".join(b.get("text", "") for b in r.get("result", {}).get("content", []) if isinstance(b, dict))

    # ---- lifecycle ----
    def connect(self, connect_retries=5):
        # adapter 가 준 ws 로 marionette_mcp 핸드셰이크 → connect. launch 직후 일시 실패가 흔해(앱 초기화 중) 재시도.
        self._start_mcp()
        init = self._wait(self._send("initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                                                   "clientInfo": {"name": "sim_steps", "version": "1"}}))
        if not init or "result" not in init:
            raise RuntimeError("Marionette MCP 초기화 실패")
        self._send("notifications/initialized", notify=True)
        last = None
        for i in range(connect_retries):
            try:
                self._call("connect", {"uri": self.ws})
                log("connected")
                return self.ws
            except Exception as e:  # noqa: BLE001
                last = e
                log(f"connect 재시도 {i + 1}/{connect_retries}: {str(e)[:70]}")
                time.sleep(2)
        raise RuntimeError(f"connect 실패(재시도 {connect_retries}): {last}")

    # ---- actions ----
    def get_elements_raw(self):
        return self._text(self._call("get_interactive_elements"))

    def tap(self, key):
        self._call("tap", {"key": key})

    def long_press(self, key, duration_ms=None):
        """길게 누르기 — 편집 모드 진입처럼 «탭이 아닌» 제스처를 chunk 가 낼 수 있게.

        ⚠️ `tap` 과 달리 **팝업·OS 창 흡수 재시도를 여기서 하지 않는다.** 길게 누름은
           «누르고 있는 동안» 이 의미라 중간에 창이 끼면 제스처가 갈라진다 —
           다시 누르면 앞 절반이 남아 상태가 꼬인다(홈 편집 모드가 반쯤 켜진다).
           그래서 실패는 그대로 올리고, 창을 걷는 일은 부르는 쪽이 앞 스텝에서 한다.
        ⚠️ marionette 기본 600ms 는 Flutter `LongPressGestureRecognizer` 의 기준(500ms)을
           갓 넘긴 값이다. 홈 편집처럼 «누르는 동안 애니가 돌고 그다음 판정» 인 화면은
           넉넉히 줘라(`duration_ms`).
        """
        args = {"key": key}
        if duration_ms:
            args["duration"] = duration_ms
        self._call("long_press", args)

    def swipe(self, key, direction, distance=None):
        """키 위젯 **위에서 시작해** 한 방향으로 한 번 끈다(marionette `swipe`, 기본 거리 200px).

        ⚠️ `scroll_to` 와 다르다 — 그쪽은 marionette 가 스크롤 영역 **정중앙**에서 끌어서, 그 자리에
           끌기를 먹는 위젯(볼륨 알약 등)이 오면 화면이 안 움직인다. 이건 시작점을 부르는 쪽이 고른다.
        ⚠️ 움직였는지는 스스로 모른다 — 부르는 쪽이 결과(키가 보이나)를 기다려 판정한다.
        """
        args = {"key": key, "direction": direction}
        if distance:
            args["distance"] = distance
        self._call("swipe", args)

    def press_back(self):
        """뒤로가기 한 번 — **앱 안에서** 최상단 라우트를 pop 한다.

        ⚠️ OS 키가 아니다. marionette 의 `press_back_button` 은 앱 바인딩의
           `WidgetsBinding.handlePopRoute()` 를 부르는 것이라(marionette_flutter 0.6.0
           `marionette_binding.dart` — `marionette.pressBackButton`) **iOS·Android 가 똑같이
           돈다**. `adb shell input keyevent 4` 처럼 한쪽만 되는 길과 다르고, 그래서 기기층
           (`device_adapter`·`device.sh`)을 아예 안 거친다.
        ⚠️ 팝을 막는 것(`PopScope`)이 있거나 최상단이 루트면 아무 일도 안 일어난다. 그러니
           **눌렀다는 사실로 판정하지 마라** — 부르는 쪽이 화면이 어떻게 변했는지를 보고 정한다.
        """
        return self._text(self._call("press_back_button"))

    def scroll_to(self, key):
        # 스크롤 가능한 조상을 스크롤해 key 요소를 뷰포트로(화면 밖 위젯을 단언 전에 노출).
        self._call("scroll_to", {"key": key})

    def enter_text(self, text, key=None):
        # marionette 는 «키로 지목» 과 «지금 포커스된 칸» 중 하나를 반드시 요구한다. key 를 안 주고
        #   focused_element 도 안 붙이면 "requires exactly one selector" 로 거절당한다(2026-09-06 실측).
        args = {"input": text}
        if key:
            args["key"] = key
        else:
            args["focused_element"] = True
        self._call("enter_text", args)

    # 키 접미사까지 유지해야 조작 대상을 정확히 찾을 수 있다.
    _FULL_KEY_RE = re.compile(r'(?:Key|identifier):\s*"([^"]+)"')

    def keys_full(self, visible_only=True):
        out = []
        for line in self.get_elements_raw().splitlines():
            if visible_only and "visible: false" in line:
                continue
            out += [k for k in self._FULL_KEY_RE.findall(line) if k.startswith("qa_")]
        return sorted(set(out))

    def call_extension(self, extension, args=None):
        # 앱이 등록한 커스텀 VM service extension 호출(marionette `call_custom_extension`).
        #   extension = 'ext.flutter.' 접두 없는 이름(예: 'app.setQaState'). args = 문자열 k/v.
        #   앱측 seam(QA_MODE 빌드의 registerMarionetteExtension)이 판정을 런타임 주입하는 통로.
        #   반환 = 서버가 준 JSON(text). 실패(미등록/앱 미준비)면 tool isError → RuntimeError 로 올라간다.
        payload = {"extension": extension}
        if args:
            payload["args"] = {k: str(v) for k, v in args.items() if v is not None}
        return self._text(self._call("call_custom_extension", payload))

    def disconnect(self):
        try:
            self._send("disconnect", notify=True)
        except Exception:
            pass

    def close(self):
        # disconnect 통지 → stdin 닫기 → terminate → wait → (timeout)kill. 좀비 marionette_mcp 방지(codex#9).
        # stdout/stderr 는 프로세스 사망 시 EOF 가 되어 reader 스레드가 자연 종료 → 명시적 close 로 reader 와
        # 레이스(닫힌 파이프 읽기 traceback)를 만들지 않는다.
        self.disconnect()
        p = self.proc
        self.proc = None
        if not p:
            return
        try:
            if p.stdin:
                p.stdin.close()
        except Exception:
            pass
        try:
            p.terminate()
        except Exception:
            pass
        try:
            p.wait(timeout=3)
        except Exception:
            try:
                p.kill()
                p.wait()
            except Exception:
                pass

