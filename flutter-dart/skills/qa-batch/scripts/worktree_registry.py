#!/usr/bin/env python3
"""worktree_registry — /qa-batch 가 만든 워크트리를 «레포 밖» 한 곳에 적어 두는 소유 장부.

왜 레포 밖인가: 워크트리 안에 마커 파일을 두면 그게 미커밋 변경으로 잡혀 게이트 제출
(`scripts/remote_ci.sh`)이 «작업 트리가 더럽다» 로 멈춘다. 커밋할 수도 없다 — 로컬 전용
정보라 남의 체크아웃에 가면 거짓말이 된다. 같은 이유로 `scripts/ci_lock.py` 도 락 파일을
레포 밖(`~/.cache/my-app`)에 둔다. 여기도 같은 자리를 쓴다.

왜 장부가 필요한가: 이 레포는 같은 형제 경로·같은 접두로 **남의 워크트리가 여러 개 살아
있다**(2026-09-17 기준 6개). 정리 단계가 「내가 만든 것」과 「남의 것」을 구별하지 못하면
살아 있는 세션의 작업을 지운다. 지우는 쪽은 여기 적힌 것만 건드린다.

  python3 worktree_registry.py add --path <abs> --branch <b> --kind fix|verify [--base <ref>]
  python3 worktree_registry.py owns --path <abs>      # 등록돼 있으면 exit 0, 아니면 1
  python3 worktree_registry.py get --path <abs>       # 등록 내용을 JSON 으로
  python3 worktree_registry.py path --branch <b>      # 그 브랜치의 워크트리 경로
  python3 worktree_registry.py list [--json] [--kind fix|verify]
  python3 worktree_registry.py remove --path <abs>
  python3 worktree_registry.py prune [--repo <dir>] [--dry-run]
  python3 worktree_registry.py --selftest

장부 자리: `$QA_BATCH_REGISTRY_DIR` 또는 `~/.cache/qa-batch` 의 `worktrees.json`.
(`QA_BATCH_REGISTRY_DIR` 는 자기검증·테스트가 실제 장부를 안 건드리게 하는 통로다.)

⚠️ 쓰기는 **flock 으로 직렬화**한다 — 3단계에서 묶음 M개가 동시에 워크트리를 만들면 같은
   파일을 동시에 고친다. 락 없이 read-modify-write 하면 먼저 쓴 항목이 사라지고, 사라진
   항목은 「남의 것」으로 보여 영영 정리되지 않는다.

⚠️ 장부는 **stale 해진다**(사람이 워크트리를 손으로 지우는 경우). 그래서 «있다» 는 판정은
   언제나 디스크·git 과 대조한 뒤에만 쓴다 — `prune` 이 그 대조를 한다. 장부에만 있고 실재
   하지 않는 항목은 조용히 걷어낸다(없는 것을 지우려다 실패하면 정리가 통째로 막힌다).

표준 라이브러리만 쓴다.
"""
from __future__ import annotations

import argparse
import errno
import fcntl
import json
import os
import subprocess
import sys
import tempfile
import time

SCHEMA = 1
KINDS = {"fix", "verify"}


def registry_dir() -> str:
    return os.environ.get("QA_BATCH_REGISTRY_DIR") or os.path.expanduser("~/.cache/qa-batch")


def registry_path() -> str:
    return os.path.join(registry_dir(), "worktrees.json")


def norm(path: str) -> str:
    """경로 표기 차이로 같은 워크트리를 둘로 세지 않게 한다(끝 슬래시·상대경로·심볼릭 링크)."""
    p = os.path.abspath(os.path.expanduser(path.strip()))
    # realpath 는 /tmp → /private/tmp 처럼 macOS 에서 표기를 바꾼다. 장부와 조회가 같은 규칙을
    # 쓰기만 하면 되므로 양쪽 다 realpath 로 접는다.
    try:
        p = os.path.realpath(p)
    except OSError:
        pass
    return p.rstrip("/") or "/"


def _empty() -> dict:
    return {"schema": SCHEMA, "worktrees": []}


def _read(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return _empty()
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        # 장부가 깨졌을 때 조용히 빈 장부로 접으면 **남의 것이 아니라 내 것을 못 알아보게** 된다
        # (그래서 정리가 안 된다). 그건 조용한 실패라 차라리 시끄럽게 멈춘다.
        raise SystemExit(f"[registry] 장부가 깨졌다: {path} — {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("worktrees"), list):
        raise SystemExit(f"[registry] 장부 모양이 아니다: {path}")
    return data


def _atomic_write(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".worktrees.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


class _Lock:
    """장부 전용 락. 파일 내용이 아니라 flock 이 판정한다(ci_lock.py 와 같은 이유)."""

    def __init__(self, timeout: float = 20.0):
        self.path = os.path.join(registry_dir(), ".worktrees.lock")
        self.timeout = timeout
        self.fh = None

    def __enter__(self):
        os.makedirs(registry_dir(), exist_ok=True)
        self.fh = open(self.path, "a+")
        deadline = time.time() + self.timeout
        while True:
            try:
                fcntl.flock(self.fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError as exc:
                if exc.errno not in (errno.EAGAIN, errno.EACCES):
                    raise
                if time.time() >= deadline:
                    raise SystemExit(f"[registry] 장부 락을 {self.timeout:.0f}초 안에 못 잡았다: {self.path}")
                time.sleep(0.05)

    def __exit__(self, *exc):
        if self.fh:
            fcntl.flock(self.fh.fileno(), fcntl.LOCK_UN)
            self.fh.close()
            self.fh = None
        return False


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _find(data: dict, path: str):
    for entry in data["worktrees"]:
        if entry.get("path") == path:
            return entry
    return None


# ------------------------------------------------------------------ commands
def cmd_add(a) -> int:
    if a.kind not in KINDS:
        print(f"[registry] kind 는 {sorted(KINDS)} 중 하나여야 한다: {a.kind}", file=sys.stderr)
        return 2
    path = norm(a.path)
    entry = {
        "path": path,
        "branch": a.branch,
        "kind": a.kind,
        "base": a.base or "",
        "session": a.session or os.environ.get("QA_BATCH_SESSION", ""),
        "created": _now(),
        "created_by": a.created_by or "qa-batch",
        "note": a.note or "",
    }
    with _Lock():
        data = _read(registry_path())
        old = _find(data, path)
        if old:
            # 같은 경로를 다시 등록하는 것은 «되찾기» 다(전 실행이 죽어서 반쯤 만들어졌을 때).
            # 덮어쓰되 최초 생성 시각은 남긴다 — 「언제부터 있던 것인가」가 정리 판단에 쓰인다.
            entry["created"] = old.get("created", entry["created"])
            data["worktrees"] = [e for e in data["worktrees"] if e.get("path") != path]
        data["worktrees"].append(entry)
        _atomic_write(registry_path(), data)
    print(path)
    return 0


def cmd_owns(a) -> int:
    path = norm(a.path)
    data = _read(registry_path())
    entry = _find(data, path)
    if entry is None:
        print(f"[registry] 장부에 없다(= 내 것이 아니다): {path}", file=sys.stderr)
        return 1
    return 0


def cmd_get(a) -> int:
    path = norm(a.path)
    entry = _find(_read(registry_path()), path)
    if entry is None:
        print(f"[registry] 장부에 없다: {path}", file=sys.stderr)
        return 1
    print(json.dumps(entry, ensure_ascii=False, indent=2))
    return 0


def cmd_path(a) -> int:
    """브랜치 이름으로 경로를 찾는다 — 지우는 쪽이 「그 이름이 어디였더라」를 추측하지 않게."""
    hits = [e for e in _read(registry_path())["worktrees"] if e.get("branch") == a.branch]
    if not hits:
        print(f"[registry] 그 브랜치로 등록된 워크트리가 없다: {a.branch}", file=sys.stderr)
        return 1
    if len(hits) > 1:
        # 같은 이름이 둘이면 어느 쪽을 지울지 스크립트가 고르면 안 된다(하나는 남의 것일 수 있다).
        for e in hits:
            print(f"[registry]   {e['path']}", file=sys.stderr)
        print(f"[registry] 같은 브랜치로 둘 이상 등록돼 있다 — 경로로 지목해라: {a.branch}", file=sys.stderr)
        return 1
    print(hits[0]["path"])
    return 0


def cmd_list(a) -> int:
    data = _read(registry_path())
    rows = [e for e in data["worktrees"] if not a.kind or e.get("kind") == a.kind]
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    if not rows:
        print("(장부가 비었다)")
        return 0
    # ⚠️ 이건 **장부 전부**다 — 「내가 만든 것」이 아니다. 그래서 `session` 을 같이 찍고, 내 회차
    #    것은 `*` 로 표시한다. 이 구분이 없으면 목록을 「내 것」으로 읽고 남의 워크트리를 지운다
    #    (2026-09-20 run E).
    me = os.environ.get("QA_BATCH_SESSION", "")
    for e in rows:
        alive = "있음" if os.path.isdir(e.get("path", "")) else "없음(stale)"
        sess = e.get("session") or "(없음)"
        mark = "*" if me and sess == me else " "
        print(f"{mark}{e.get('kind','?'):6} {e.get('branch','?'):40} {e.get('path','?')}  "
              f"[{alive}] session={sess}")
    if me:
        print(f"\n  * = 내 회차({me}). 표시 없는 것은 **남의 것일 수 있다** — destroy 전에 확인해라.")
    else:
        print("\n  ⚠️ QA_BATCH_SESSION 이 없어 내 것을 가릴 수 없다 — env.sh 를 source 해라.")
    return 0


def cmd_remove(a) -> int:
    path = norm(a.path)
    with _Lock():
        data = _read(registry_path())
        before = len(data["worktrees"])
        data["worktrees"] = [e for e in data["worktrees"] if e.get("path") != path]
        removed = before - len(data["worktrees"])
        if removed:
            _atomic_write(registry_path(), data)
    if not removed and a.require:
        print(f"[registry] 장부에 없어 지울 것이 없다: {path}", file=sys.stderr)
        return 1
    return 0


def _git_worktree_paths(repo: str):
    try:
        out = subprocess.run(
            ["git", "-C", repo, "worktree", "list", "--porcelain"],
            capture_output=True, text=True, check=True,
        ).stdout
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    return {norm(line[9:]) for line in out.splitlines() if line.startswith("worktree ")}


def cmd_prune(a) -> int:
    """실재하지 않는 항목을 장부에서 걷어낸다.

    ⚠️ 판정은 **둘 다** 본다 — 디렉토리가 없거나(사람이 rm 했다), git 이 워크트리로 모르거나
       (`git worktree remove` 는 됐는데 장부만 남았다). 하나만 보면 반쪽이 남는다.
    """
    live = _git_worktree_paths(a.repo) if a.repo else None
    stale, kept = [], []
    data = _read(registry_path())
    for e in data["worktrees"]:
        p = e.get("path", "")
        gone = not os.path.isdir(p) or (live is not None and p not in live)
        (stale if gone else kept).append(e)
    for e in stale:
        print(f"[registry] stale — 걷어냄: {e.get('branch','?')} {e.get('path','?')}", file=sys.stderr)
    if a.dry_run:
        print(len(stale))
        return 0
    if stale:
        with _Lock():
            cur = _read(registry_path())
            gone_paths = {e.get("path") for e in stale}
            cur["worktrees"] = [e for e in cur["worktrees"] if e.get("path") not in gone_paths]
            _atomic_write(registry_path(), cur)
    print(len(stale))
    return 0


# ----------------------------------------------------------------- selftest
def cmd_selftest(_a) -> int:
    import contextlib
    import io
    import shutil

    fails = []

    ran = [0]

    def check(name, cond):
        ran[0] += 1
        if not cond:
            fails.append(name)

    sandbox = tempfile.mkdtemp(prefix="qa_batch_registry_selftest_")
    old_dir = os.environ.get("QA_BATCH_REGISTRY_DIR")
    os.environ["QA_BATCH_REGISTRY_DIR"] = os.path.join(sandbox, "cache")
    # 검사 대부분이 「거부되나」를 보는 음성 케이스라 안내문이 그대로 새면 사람이 실패로 읽는다.
    # 판정은 반환코드로 하고 말은 삼킨다(마지막 요약만 진짜 stdout 으로 나간다).
    hush = contextlib.ExitStack()
    hush.enter_context(contextlib.redirect_stdout(io.StringIO()))
    hush.enter_context(contextlib.redirect_stderr(io.StringIO()))
    try:

        wt = os.path.join(sandbox, "wt-a")
        os.makedirs(wt)
        ns = argparse.Namespace

        check("빈 장부에서 owns 는 «내 것 아님»", cmd_owns(ns(path=wt)) == 1)
        check("add 가 성공한다", cmd_add(ns(path=wt, branch="fix/qa-x", kind="fix", base="origin/dev",
                                          session="s1", created_by="selftest", note="")) == 0)
        check("등록 뒤 owns 는 0", cmd_owns(ns(path=wt)) == 0)
        check("끝 슬래시가 붙어도 같은 것으로 본다", cmd_owns(ns(path=wt + "/")) == 0)
        check("남의 경로는 0 이 아니다", cmd_owns(ns(path=os.path.join(sandbox, "wt-남의것"))) == 1)
        check("잘못된 kind 는 거부", cmd_add(ns(path=wt, branch="b", kind="mystery", base="",
                                             session="", created_by="", note="")) == 2)

        # 동시 쓰기: 두 항목을 따로 넣어도 둘 다 남아야 한다(read-modify-write 유실 방지).
        wt2 = os.path.join(sandbox, "wt-b")
        os.makedirs(wt2)
        cmd_add(ns(path=wt2, branch="fix/qa-y", kind="verify", base="", session="", created_by="", note=""))
        data = _read(registry_path())
        check("두 항목이 모두 남는다", len(data["worktrees"]) == 2)

        # prune: 디렉토리를 지우면 stale 로 걷힌다.
        shutil.rmtree(wt2)
        check("prune 이 stale 1건을 걷어낸다", cmd_prune(ns(repo=None, dry_run=False)) == 0)
        check("걷어낸 뒤 장부엔 1건", len(_read(registry_path())["worktrees"]) == 1)
        check("걷힌 것은 owns 가 1", cmd_owns(ns(path=wt2)) == 1)
        check("살아 있는 것은 그대로 0", cmd_owns(ns(path=wt)) == 0)

        check("브랜치로 경로를 찾는다", cmd_path(ns(branch="fix/qa-x")) == 0)
        check("없는 브랜치는 1", cmd_path(ns(branch="fix/qa-없음")) == 1)

        check("remove 가 지운다", cmd_remove(ns(path=wt, require=True)) == 0)
        check("지운 뒤 owns 는 1", cmd_owns(ns(path=wt)) == 1)
        check("없는 것을 --require 로 지우면 1", cmd_remove(ns(path=wt, require=True)) == 1)
    finally:
        hush.close()
        if old_dir is None:
            os.environ.pop("QA_BATCH_REGISTRY_DIR", None)
        else:
            os.environ["QA_BATCH_REGISTRY_DIR"] = old_dir
        shutil.rmtree(sandbox, ignore_errors=True)

    for f in fails:
        print(f"   ✗ {f}", file=sys.stderr)
    MIN_CHECKS = 16
    # ⚠️ **커버리지 바닥.** 실패 수만 세면 «검사가 0건 돌았다» 와 «문제가 없다» 가 같은 색이다
    #    — 조기 return 하나로 `PASS (0 실패)` rc=0 이 나온다(2026-09-20 run F 가 사본에 변이를
    #    심어 실증했다). **현재 실제 건수로 못박는다** — 느슨한 floor 는 검사 여럿이
    #    사라져도 통과시킨다(감사가 형제 파일의 35/24 슬랙을 그렇게 지적했다).
    #    검사를 줄였으면 이 숫자도 같이 낮춰라 — 조용히 사라지지 않게.
    if ran[0] < MIN_CHECKS:
        fails.append(f"검사가 {ran[0]}건만 돌았다 — 최소 {MIN_CHECKS}건")
        print(f"   ✗ {fails[-1]}")
    print(f"[registry] selftest {'FAIL' if fails else 'PASS'} "
          f"({len(fails)} 실패 · {ran[0]}건 돎, 최소 {MIN_CHECKS})")
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="worktree_registry")
    ap.add_argument("--selftest", action="store_true", help="자기검증(장부를 안 건드린다)")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("add"); p.add_argument("--path", required=True); p.add_argument("--branch", required=True)
    p.add_argument("--kind", required=True); p.add_argument("--base", default="")
    p.add_argument("--session", default=""); p.add_argument("--created-by", dest="created_by", default="")
    p.add_argument("--note", default="")

    p = sub.add_parser("owns"); p.add_argument("--path", required=True)
    p = sub.add_parser("get"); p.add_argument("--path", required=True)
    p = sub.add_parser("path"); p.add_argument("--branch", required=True)
    p = sub.add_parser("list"); p.add_argument("--json", action="store_true"); p.add_argument("--kind", default="")
    p = sub.add_parser("remove"); p.add_argument("--path", required=True); p.add_argument("--require", action="store_true")
    p = sub.add_parser("prune"); p.add_argument("--repo", default=""); p.add_argument("--dry-run", action="store_true")

    a = ap.parse_args(argv)
    if a.selftest:
        return cmd_selftest(a)
    if not a.cmd:
        ap.print_help(sys.stderr)
        return 2
    return {
        "add": cmd_add, "owns": cmd_owns, "get": cmd_get, "path": cmd_path,
        "list": cmd_list, "remove": cmd_remove, "prune": cmd_prune,
    }[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
