#!/usr/bin/env python3
"""commit_push — 정해 준 경로만 커밋하고(포맷 검사 포함) 원격에 올린 뒤 로컬·원격 커밋이 같은지까지 한 번에 한다.

규칙:
  · 경로를 꼭 준다(--paths). 레포 전체(-A·.)는 받지 않는다 — 남의 미커밋·QA 산출물이 섞인다. 추적 파일 수정만 모두 담으려면 --tracked.
  · 이미 스테이징된 파일 가운데 --paths 밖의 것이 있으면 멈춘다(--include-staged 로 함께 커밋한다).
  · 비밀·산출물은 거부한다: config/*.secrets.json · .env · .claude/settings.local.json · build/ · docs/designs/ 아래 그림·영상.
  · 커밋할 .dart 가 프로젝트 포맷 범위에 들면 dart format 으로 검사하고, 틀리면 고친 뒤 다시 담는다
    (--no-format 이면 고치지 않고 멈춘다).
  · dev·main·분리된 HEAD 에서는 커밋하지 않는다. 푸시는 origin <브랜치> 로 하고 강제 푸시는 하지 않는다.
  · 바뀐 것이 없으면 커밋하지 않고 0 으로 끝낸다(앞서 있는 커밋이 있으면 그것은 민다).

  사용:
    commit_push.py [--worktree <절대경로>] (--paths <경로> [...] | --tracked) (-m <메시지> | -F <메시지 파일>)
                   [--no-push] [--no-format] [--include-staged] [--dry-run]
    commit_push.py --selftest

  마지막 줄은 늘 ::commit-push::<json> 이다(committed·sha·files·formatted·pushed·remote_sha·reasons).
  exit: 0 됐다(바뀐 것 없음 포함) · 3 시작 전에 거부했다(경로·비밀·브랜치·포맷·메시지) · 1 git 이 실패했다(커밋·푸시)
"""
from __future__ import annotations

from pathlib import Path

import dlp

import argparse
import fnmatch
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

PROTECTED = ("dev", "main", "master", "HEAD", "")
MARK = "::commit-push::"
DENY = ["config/*.secrets.json", "*.env", ".env", "*/.env", ".env.*", ".claude/settings.local.json", "build/*",
        "docs/designs/*.png", "docs/designs/*.jpg", "docs/designs/*.jpeg", "docs/designs/*.webp",
        "docs/designs/*.gif", "docs/designs/*.mp4", "docs/designs/*.mov"]


def git(wt, *args, input=None):
    return subprocess.run(["git", "--literal-pathspecs", "-C", wt, *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", input=input)


def out(wt, *args):
    r = git(wt, *args)
    return r.stdout.strip() if r.returncode == 0 else ""


def zlist(wt, sub, *args):
    r = git(wt, sub, "-z", *args)          # -z 는 하위 명령 바로 뒤에 둔다(-- 뒤에 가면 경로로 읽힌다)
    return [p for p in r.stdout.split("\0") if p] if r.returncode == 0 else []


def finish(res, rc):
    res["exit"] = rc
    print(MARK + json.dumps(res, ensure_ascii=False, sort_keys=True), flush=True)
    return rc


def denied(path):
    p = path.replace("\\", "/")
    return any(fnmatch.fnmatch(p, pat) or fnmatch.fnmatch(os.path.basename(p), pat) for pat in DENY)


def formatter(wt):
    cmd = os.environ.get("COMMIT_PUSH_FORMATTER")  # 자기 시험 전용
    if cmd:
        return json.loads(cmd)
    sdk = Path(wt) / ".fvm/flutter_sdk/bin/dart"
    dart = str(sdk) if os.access(sdk, os.X_OK) else shutil.which("dart")
    return [dart] if dart else None


def format_roots(cfg):
    layout = cfg["layout"]
    return tuple(dict.fromkeys(("lib", layout["test_root"], "tool", "harness_lints", "packages",
                                "integration_test", layout["app_root"], layout["feature_root"],
                                layout["core_root"], layout["design_system_root"])))


def run(a):
    wt = os.path.realpath(a.worktree or out(os.getcwd(), "rev-parse", "--show-toplevel") or os.getcwd())
    res = {"worktree": wt, "committed": False, "pushed": False, "formatted": [], "reasons": []}
    top = out(wt, "rev-parse", "--show-toplevel")
    if not top or os.path.realpath(top) != wt:
        return finish(dict(res, reasons=[f"git 워크트리 맨 위가 아니다: {wt}"]), 3)
    branch = out(wt, "rev-parse", "--abbrev-ref", "HEAD")
    res["branch"] = branch
    cfg = dlp.load_config(Path(wt))
    if branch in (*PROTECTED, cfg["pr"]["base"]):
        return finish(dict(res, reasons=[f"{branch or '(분리된 HEAD)'} 에서는 커밋하지 않는다 — 기능 브랜치에서 부른다"]), 3)
    if bool(a.paths) == bool(a.tracked):
        return finish(dict(res, reasons=["--paths 와 --tracked 가운데 하나만 준다"]), 3)
    rel = []
    for p in a.paths or []:
        if not p or p in (".", "./", "*") or p.startswith(("-", ":")):
            return finish(dict(res, reasons=[f"레포 전체를 담는 경로는 받지 않는다: {p!r} — 파일·폴더를 하나씩 준다"]), 3)
        absolute = os.path.abspath(os.path.join(wt, p))
        parent = Path(absolute).parent.resolve()
        if absolute == wt or not parent.is_relative_to(wt):
            return finish(dict(res, reasons=[f"워크트리 밖 경로다: {p}"]), 3)
        rel.append(os.path.relpath(absolute, wt))
    msg = a.message
    if a.file:
        try:
            msg = open(a.file, encoding="utf-8").read()
        except OSError as e:
            return finish(dict(res, reasons=[f"메시지 파일을 못 읽었다: {e}"]), 3)
    if not msg or not msg.strip():
        return finish(dict(res, reasons=["커밋 메시지가 비었다(-m 또는 -F)"]), 3)
    if len(msg.strip().splitlines()[0]) > 100:
        res["warnings"] = ["제목 줄이 100자를 넘는다"]

    # 무엇이 담길지 미리 센다
    pre_staged = set(zlist(wt, "diff", "--cached", "--name-only"))
    if a.tracked:
        cand = set(zlist(wt, "diff", "--name-only")) | pre_staged
    else:
        missing = [p for p in rel if not os.path.lexists(os.path.join(wt, p))
                   and not zlist(wt, "ls-files", "--", p)]
        if missing:
            return finish(dict(res, reasons=["없는 경로다(오타?): " + ", ".join(missing)]), 3)
        cand = set(zlist(wt, "ls-files", "--modified", "--deleted", "--others", "--exclude-standard", "--", *rel))
        cand |= {p for p in pre_staged if any(p == r or p.startswith(r.rstrip("/") + "/") for r in rel)}
    outside = sorted(p for p in pre_staged if p not in cand)
    if outside and not a.include_staged:
        return finish(dict(res, reasons=["이미 스테이징된 파일 가운데 이번 경로 밖의 것이 있다: " + ", ".join(outside[:10])
                                         + " — 같이 커밋하려면 --include-staged, 아니면 git restore --staged 로 내린다"]), 3)
    files = sorted(cand | (set(outside) if a.include_staged else set()))
    private = cfg["private_dir"].rstrip("/") + "/"
    media = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".mov")
    bad = [p for p in files if denied(p) or (p.startswith(private) and p.lower().endswith(media))]
    if bad:
        return finish(dict(res, reasons=["비밀·산출물은 커밋하지 않는다: " + ", ".join(bad[:10])]), 3)
    res["files"] = files
    if a.dry_run:
        return finish(dict(res, dry_run=True), 0)

    # 검사 또는 포맷 실패 때 원래 스테이징 내용은 그대로 복구한다.
    index_tree = out(wt, "write-tree")
    if not index_tree:
        return finish(dict(res, reasons=["현재 인덱스를 저장할 수 없다"]), 3)

    # 담기
    if files:
        r = git(wt, "add", "-A", "--", *files)
        if r.returncode != 0:
            git(wt, "read-tree", index_tree)
            return finish(dict(res, reasons=["git add 실패: " + r.stderr.strip()[-300:]]), 1)

    # 포맷 — 담긴 .dart 가운데 게이트 format 범위만
    roots = tuple(r.rstrip("/") + "/" for r in format_roots(cfg))
    staged = zlist(wt, "diff", "--cached", "--name-only", "--diff-filter=ACMR")
    darts = [p for p in staged if p.endswith(".dart") and p.startswith(roots) and os.path.isfile(os.path.join(wt, p))]
    if darts:
        fmt = formatter(wt)
        if not fmt:
            res.setdefault("warnings", []).append("dart 를 못 찾아 포맷 검사를 건너뛰었다 — 게이트 format 단계가 본다")
        else:
            chk = subprocess.run([*fmt, "format", "--output=none", "--set-exit-if-changed", *darts], cwd=wt,
                                 capture_output=True, text=True, stdin=subprocess.DEVNULL)
            changed = [ln[len("Changed "):].strip() for ln in chk.stdout.splitlines() if ln.startswith("Changed ")]
            if chk.returncode not in (0, 1) or (chk.returncode == 1 and not changed):
                git(wt, "read-tree", index_tree)
                detail = (chk.stderr or chk.stdout).strip()[-300:]
                return finish(dict(res, reasons=[f"Dart 포맷 검사 실패: {detail}"]), 1)
            elif changed:
                if a.no_format:
                    git(wt, "read-tree", index_tree)
                    return finish(dict(res, reasons=["포맷이 안 된 .dart: " + ", ".join(changed[:15])
                                                     + " — --no-format 을 빼면 고쳐서 커밋한다"]), 3)
                applied = subprocess.run([*fmt, "format", *changed], cwd=wt, capture_output=True, text=True,
                                         stdin=subprocess.DEVNULL)
                if applied.returncode or git(wt, "add", "--", *changed).returncode:
                    git(wt, "read-tree", index_tree)
                    return finish(dict(res, reasons=["Dart 포맷 또는 재스테이징 실패", applied.stderr[-300:]]), 1)
                res["formatted"] = changed

    if not zlist(wt, "diff", "--cached", "--name-only"):
        res["reasons"].append("바뀐 것이 없어 커밋하지 않았다")
    else:
        with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8", suffix=".msg") as fh:
            fh.write(msg if msg.endswith("\n") else msg + "\n")
            mpath = fh.name
        r = git(wt, "commit", "-q", "-F", mpath)
        os.unlink(mpath)
        if r.returncode != 0:
            return finish(dict(res, reasons=["git commit 실패: " + (r.stderr or r.stdout).strip()[-400:]]), 1)
        res["committed"] = True
    res["sha"] = out(wt, "rev-parse", "HEAD")

    if a.no_push:
        return finish(res, 0)
    remote_ref = f"refs/heads/{branch}"
    remote = git(wt, "ls-remote", "origin", remote_ref).stdout.split()
    if remote and remote[0] == res["sha"]:
        res["remote_sha"] = remote[0]
        res["reasons"].append("원격이 이미 같은 커밋이다")
        return finish(res, 0)
    r = git(wt, "push", "-q", "-u", "origin", f"HEAD:refs/heads/{branch}")
    if r.returncode != 0:
        m = (r.stderr or r.stdout).strip()
        hint = (" — 원격 브랜치에 이 트리에 없는 커밋이 있다(다른 세션이 밀었을 수 있다). 받아서 확인한 뒤 다시"
                if ("rejected" in m or "fetch first" in m or "non-fast-forward" in m) else "")
        return finish(dict(res, reasons=[f"git push 실패: {m[-400:]}{hint}"]), 1)
    remote = ""
    for _ in range(3):
        lr = git(wt, "ls-remote", "origin", f"refs/heads/{branch}").stdout.split()
        remote = lr[0] if lr else ""
        if remote == res["sha"]:
            break
        time.sleep(2)
    res["remote_sha"] = remote
    res["pushed"] = remote == res["sha"]
    if not res["pushed"]:
        return finish(dict(res, reasons=[f"푸시 뒤 원격이 {remote[:9] or '(없음)'} 다 — HEAD {res['sha'][:9]} 와 다르다"]), 1)
    return finish(res, 0)


def selftest():
    import shutil
    fails = []
    tmp = tempfile.mkdtemp(prefix="commit_push_selftest.")
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t", GIT_CONFIG_GLOBAL="/dev/null")

    def sh(cwd, *cmd):
        r = subprocess.run(list(cmd), cwd=cwd, capture_output=True, text=True, env=env)
        if r.returncode != 0:
            raise RuntimeError(f"{cmd}: {r.stderr}")
        return r.stdout

    def check(name, cond, detail=""):
        if not cond:
            fails.append(f"{name}: {detail}")

    remote = os.path.join(tmp, "r.git")
    sh(tmp, "git", "init", "-q", "--bare", "-b", "dev", remote)
    wt = os.path.join(tmp, "wt")
    sh(tmp, "git", "clone", "-q", remote, wt)
    for d in ("lib", "config", "docs/designs/x", "build"):
        os.makedirs(os.path.join(wt, d), exist_ok=True)
    open(os.path.join(wt, "lib", "a.dart"), "w").write("// a\n")
    open(os.path.join(wt, "README"), "w").write("r\n")
    sh(wt, "git", "add", "-A")
    sh(wt, "git", "commit", "-q", "-m", "seed")
    sh(wt, "git", "push", "-q", "origin", "HEAD:dev")
    sh(wt, "git", "checkout", "-q", "-b", "feat/y")
    # 가짜 포맷터: «BAD» 가 든 파일을 포맷 안 된 것으로 보고, 고칠 땐 BAD 를 지운다
    fmt = os.path.join(tmp, "fmt.py")
    open(fmt, "w").write(r'''import sys,os
args=sys.argv[1:]; check="--set-exit-if-changed" in args; files=[a for a in args if a.endswith(".dart")]
bad=[f for f in files if "BAD" in open(f).read()]
for f in bad:
    print("Changed "+f)
    if not check: open(f,"w").write(open(f).read().replace("BAD",""))
sys.exit(1 if (check and bad) else 0)
''')
    me = os.path.abspath(__file__)

    def run_(*args, extra=None):
        e = dict(env, COMMIT_PUSH_FORMATTER=json.dumps([sys.executable, fmt, "dart-shim"]))
        e.update(extra or {})
        r = subprocess.run([sys.executable, me, "--worktree", wt, *args], capture_output=True, text=True, env=e)
        last = [ln for ln in r.stdout.splitlines() if ln.startswith(MARK)]
        return r.returncode, (json.loads(last[-1][len(MARK):]) if last else {"raw": r.stdout + r.stderr})

    # ① 경로 커밋 + 푸시 + 원격 일치
    open(os.path.join(wt, "lib", "b.dart"), "w").write("// b\n")
    open(os.path.join(wt, "README"), "w").write("changed but not asked\n")
    rc, j = run_("--paths", "lib/b.dart", "-m", "feat: b")
    check("경로 커밋 rc", rc == 0 and j.get("committed") and j.get("pushed"), j)
    check("요청 밖 파일은 그대로", "README" in sh(wt, "git", "status", "--porcelain"))
    check("커밋 파일 목록", j.get("files") == ["lib/b.dart"], j)
    check("원격 일치", j.get("remote_sha") == sh(wt, "git", "rev-parse", "HEAD").strip(), j)
    # ② 포맷: 고쳐서 커밋
    open(os.path.join(wt, "lib", "c.dart"), "w").write("// cBAD\n")
    rc, j = run_("--paths", "lib/c.dart", "-m", "feat: c")
    check("포맷 고침", rc == 0 and j.get("formatted") == ["lib/c.dart"], j)
    shown = subprocess.run(["git", "show", "HEAD:lib/c.dart"], cwd=wt, capture_output=True, text=True, env=env)
    check("포맷된 내용 커밋", shown.returncode == 0 and "BAD" not in shown.stdout, (j, shown.stderr))
    # ③ --no-format 이면 멈추고 스테이징을 되돌린다
    open(os.path.join(wt, "lib", "d.dart"), "w").write("// dBAD\n")
    rc, j = run_("--paths", "lib/d.dart", "-m", "feat: d", "--no-format")
    check("no-format 거부", rc == 3 and "d.dart" in " ".join(j.get("reasons", [])), j)
    check("거부 뒤 스테이징 없음", sh(wt, "git", "diff", "--cached", "--name-only").strip() == "")
    os.remove(os.path.join(wt, "lib", "d.dart"))
    # ④ 레포 전체 경로 거부
    rc, j = run_("--paths", ".", "-m", "x")
    check("점 거부", rc == 3, j)
    # ⑤ 비밀·산출물 거부
    open(os.path.join(wt, "config", "dev.secrets.json"), "w").write("{}")
    rc, j = run_("--paths", "config", "-m", "x")
    check("비밀 거부", rc == 3 and "secrets" in " ".join(j.get("reasons", [])), j)
    os.remove(os.path.join(wt, "config", "dev.secrets.json"))
    open(os.path.join(wt, "docs", "designs", "x", "s.png"), "w").write("png")
    rc, j = run_("--paths", "docs", "-m", "x")
    check("캡처 거부", rc == 3, j)
    os.remove(os.path.join(wt, "docs", "designs", "x", "s.png"))
    # ⑥ 스테이징된 남의 파일이 있으면 멈춤 · --include-staged 면 함께
    sh(wt, "git", "add", "README")
    open(os.path.join(wt, "lib", "e.dart"), "w").write("// e\n")
    rc, j = run_("--paths", "lib/e.dart", "-m", "feat: e")
    check("남의 스테이징 거부", rc == 3 and "README" in " ".join(j.get("reasons", [])), j)
    rc, j = run_("--paths", "lib/e.dart", "-m", "feat: e", "--include-staged")
    check("include-staged", rc == 0 and set(j.get("files", [])) == {"README", "lib/e.dart"}, j)
    # ⑦ 지운 파일·새 폴더
    os.remove(os.path.join(wt, "lib", "e.dart"))
    os.makedirs(os.path.join(wt, "lib", "n"))
    open(os.path.join(wt, "lib", "n", "f.dart"), "w").write("// f\n")
    rc, j = run_("--paths", "lib/e.dart", "lib/n", "-m", "feat: mv")
    check("삭제·새 폴더", rc == 0 and set(j.get("files", [])) == {"lib/e.dart", "lib/n/f.dart"}, j)
    # ⑧ 바뀐 것 없음 → 0, 커밋 없음
    rc, j = run_("--paths", "lib/a.dart", "-m", "noop")
    check("변경 없음", rc == 0 and not j.get("committed"), j)
    # ⑨ 없는 경로
    rc, j = run_("--paths", "lib/zzz.dart", "-m", "x")
    check("없는 경로", rc == 3, j)
    # ⑩ --tracked: 추적 파일 수정만(새 파일 제외)
    open(os.path.join(wt, "lib", "a.dart"), "w").write("// a2\n")
    open(os.path.join(wt, "lib", "new.dart"), "w").write("// new\n")
    rc, j = run_("--tracked", "-F", os.path.join(tmp, "nomsg"))
    check("메시지 파일 없음 거부", rc == 3, j)
    open(os.path.join(tmp, "m.txt"), "w").write("chore: tracked\n\n본문\n")
    rc, j = run_("--tracked", "-F", os.path.join(tmp, "m.txt"))
    check("tracked", rc == 0 and j.get("files") == ["lib/a.dart"] and "lib/new.dart" not in sh(wt, "git", "show", "--stat", "HEAD"), j)
    os.remove(os.path.join(wt, "lib", "new.dart"))
    # ⑪ dev 에서는 거부
    sh(wt, "git", "checkout", "-q", "dev")
    rc, j = run_("--paths", "lib/a.dart", "-m", "x")
    check("dev 거부", rc == 3, j)
    sh(wt, "git", "checkout", "-q", "feat/y")
    # ⑫ 원격이 앞서면 push 실패 rc 1 + 힌트, 강제 푸시 안 함
    other = os.path.join(tmp, "o")
    sh(tmp, "git", "clone", "-q", "-b", "feat/y", remote, other)
    open(os.path.join(other, "o.txt"), "w").write("o")
    sh(other, "git", "add", "-A")
    sh(other, "git", "commit", "-q", "-m", "o")
    sh(other, "git", "push", "-q", "origin", "feat/y")
    open(os.path.join(wt, "lib", "g.dart"), "w").write("// g\n")
    rc, j = run_("--paths", "lib/g.dart", "-m", "feat: g")
    check("원격 앞섬", rc == 1 and j.get("committed") and "다른 세션" in " ".join(j.get("reasons", [])), j)
    check("강제 푸시 안 함", "o.txt" in sh(other, "git", "ls-tree", "--name-only", "-r", "origin/feat/y"))
    # ⑬ --no-push
    open(os.path.join(wt, "lib", "h.dart"), "w").write("// h\n")
    rc, j = run_("--paths", "lib/h.dart", "-m", "feat: h", "--no-push")
    check("no-push", rc == 0 and j.get("committed") and not j.get("pushed"), j)
    shutil.rmtree(tmp, ignore_errors=True)
    if fails:
        print("━━━ commit_push selftest 실패 %d건" % len(fails))
        for f in fails:
            print("  ✗", f)
        return 1
    print("━━━ commit_push selftest 통과 (13묶음)")
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--selftest"]:
        return selftest()
    ap = argparse.ArgumentParser(prog="commit_push", description="정해 준 경로만 커밋하고 푸시한다")
    ap.add_argument("--worktree")
    ap.add_argument("--paths", nargs="+")
    ap.add_argument("--tracked", action="store_true", help="추적 파일의 수정·삭제만 모두 담는다(새 파일 제외)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("-m", "--message")
    g.add_argument("-F", "--file")
    ap.add_argument("--no-push", action="store_true")
    ap.add_argument("--no-format", action="store_true")
    ap.add_argument("--include-staged", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    return run(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
