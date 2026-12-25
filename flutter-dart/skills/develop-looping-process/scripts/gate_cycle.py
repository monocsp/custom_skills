#!/usr/bin/env python3
"""gate_cycle — 게이트 한 바퀴(dev 받아 합치기 → 푸시 → 전체 게이트 → 결과 기록)를 명령 하나로 돈다.

순서(어느 단계에서 멈췄는지 마지막 줄 JSON 의 stage 가 말한다):
  1 검사    워크트리 맨 위인가 · dev/main 이 아닌가 · 미커밋이 없는가(--allow-dirty 면 경고만) · 진행 중인 merge 가 없는가
  2 합치기  origin/<base> 를 받아 HEAD 에 없으면 merge --no-edit. 충돌이면 merge --abort 로 되돌리고 충돌 파일을 낸 뒤 멈춘다
  3 구조 지도 origin/<base> 와 갈린 뒤 lib/ 가 바뀌었으면 tools.app_map 을 돌려, 스냅샷이 바뀌면 그 파일만 커밋한다(--no-app-map 으로 끈다)
  4 푸시    origin <브랜치> 로 밀고(첫 push 의 upstream 이 origin/<base> 여도 브랜치 이름으로 민다) 원격 sha 가 HEAD 와 같은지 본다
  5 게이트  ci.remote 명령을 전체 게이트로 부르고 출력을 화면과 build/gate.log 에 같이 쓴다
  6 판정    로그 안 서버 결과 JSON 으로만 정한다(gate_batch.py 와 같은 함수). 시작 HEAD = 끝 HEAD = 서버가 검사한 sha 여야 초록
  7 기록    --dlp 면 진행판에 gate 증거(+ --ac-spec 이면 ac_check), --qa 면 QA 원장에 set-gate 를 적는다

  사용:
    gate_cycle.py run [--worktree <절대경로>] [--dlp <트랙> <리비전> --phase P2|P6 [--carry-p3] [--triage-fix] [--ac-spec <spec>.md]]
                      [--qa <케이스 id> ...] [--qa-ledger <cases.json>] [--mutation force] [--allow-dirty]
                      [--no-merge] [--no-app-map] [--brief] [--dry-run]
    gate_cycle.py --selftest

  ⚠️ 게이트는 수십 분 걸릴 수 있다. Bash 도구로 부를 땐 run_in_background 로 걸고 끝 알림을 기다린다(타임아웃 10분에 걸린다).
  ⚠️ 마지막 줄은 늘 ::gate-cycle::<json> 이다. 로그 전문을 읽지 말고 이 줄만 읽는다. 실패한 검사·FAIL 발췌가 들어 있다.

  exit: 0 초록 · 1 게이트 빨강(검사 실패) · 2 게이트를 끝까지 못 봤다(제출 실패·인프라·취소·시간초과·결과 모름)
        · 3 시작 전에 멈췄다(검사 거부·합치기 충돌·푸시 실패·구조 지도 실패) · 4 게이트는 초록인데 기록이 거부됐다
"""
from __future__ import annotations

from pathlib import Path

import dlp

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import shlex
import signal
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
GATE_BATCH = HERE.parent.parent / "qa-batch/scripts/gate_batch.py"
PROTECTED = ("dev", "main", "master", "HEAD", "")
APP_MAP_DIR = "docs/architecture/graph"
MARK = "::gate-cycle::"


def _load_gate_batch():
    """게이트 결과 해석은 gate_batch.py 의 함수를 그대로 쓴다(같은 로그를 두 도구가 다르게 읽지 않게)."""
    spec = importlib.util.spec_from_file_location("gate_batch_for_cycle", GATE_BATCH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GB = _load_gate_batch()


def eprint(*a):
    print(*a, file=sys.stderr, flush=True)


def git(wt, *args, check=False, env=None):
    r = subprocess.run(["git", "-C", wt, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=env)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} 실패(rc {r.returncode}): {(r.stderr or r.stdout).strip()[:400]}")
    return r


def out(wt, *args):
    r = git(wt, *args)
    return r.stdout.strip() if r.returncode == 0 else ""


class Stop(Exception):
    def __init__(self, stage, rc, reasons, **extra):
        super().__init__("; ".join(reasons))
        self.stage, self.rc, self.reasons, self.extra = stage, rc, reasons, extra


# ---------------------------------------------------------------- 1 검사
def precheck(wt, allow_dirty, base):
    reasons = []
    if not os.path.isabs(wt):
        raise Stop("check", 3, [f"--worktree 는 절대경로여야 한다: {wt!r}"])
    if not os.path.isdir(wt):
        raise Stop("check", 3, [f"디렉토리가 없다: {wt}"])
    top = out(wt, "rev-parse", "--show-toplevel")
    if not top:
        raise Stop("check", 3, [f"git 워크트리가 아니다: {wt}"])
    if os.path.realpath(top) != os.path.realpath(wt):
        raise Stop("check", 3, [f"워크트리 맨 위가 아니다: {wt} (맨 위 = {top})"])
    branch = out(wt, "rev-parse", "--abbrev-ref", "HEAD")
    if branch in (*PROTECTED, base):
        reasons.append(f"{branch or '(분리된 HEAD)'} 에서는 돌리지 않는다 — 기능 브랜치에서 부른다")
    gd = out(wt, "rev-parse", "--absolute-git-dir")
    for f in ("MERGE_HEAD", "REBASE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD"):
        if gd and os.path.exists(os.path.join(gd, f)):
            reasons.append(f"진행 중인 {f.split('_')[0].lower()} 가 있다 — 먼저 끝내거나 되돌린다")
    if os.path.isdir(os.path.join(gd or "", "rebase-merge")) or os.path.isdir(os.path.join(gd or "", "rebase-apply")):
        reasons.append("진행 중인 rebase 가 있다")
    dirty = [ln for ln in git(wt, "status", "--porcelain", "--untracked-files=no").stdout.splitlines() if ln.strip()]
    warnings = []
    if dirty:
        if allow_dirty:
            warnings.append(f"미커밋 {len(dirty)}개는 게이트에 안 들어간다(서버는 푸시된 커밋만 본다): "
                            + ", ".join(d[3:] for d in dirty[:8]))
        else:
            reasons.append("커밋하지 않은 변경이 있다(서버는 푸시된 커밋만 본다): "
                           + ", ".join(d[3:] for d in dirty[:10])
                           + (f" …외 {len(dirty) - 10}개" if len(dirty) > 10 else "")
                           + " — scripts/commit_push.py 로 커밋하거나, 게이트와 무관하면 --allow-dirty")
    if reasons:
        raise Stop("check", 3, reasons, branch=branch)
    return branch, gd, warnings


# ---------------------------------------------------------------- 2 합치기
def merge_base(wt, base, steps):
    ref = f"refs/remotes/origin/{base}"
    r = git(wt, "fetch", "-q", "origin", f"refs/heads/{base}:{ref}")
    if r.returncode != 0:
        raise Stop("merge", 3, [f"git fetch origin {base} 실패: {(r.stderr or r.stdout).strip()[:300]}"])
    behind = git(wt, "rev-list", "--count", f"HEAD..{ref}", check=True).stdout.strip()
    if behind == "0":
        steps.append(f"{base}: 이미 최신(origin/{base} 가 HEAD 에 들어 있다)")
        return
    r = git(wt, "merge", "--no-edit", "-q", ref)
    if r.returncode != 0:
        conflicts = out(wt, "diff", "--name-only", "--diff-filter=U").splitlines()
        if out(wt, "rev-parse", "--verify", "MERGE_HEAD"):
            git(wt, "merge", "--abort", check=True)
        raise Stop("merge", 3, [f"origin/{base} 합치기 실패: {(r.stderr or r.stdout).strip()[-400:]}"],
                   conflicts=conflicts)
    steps.append(f"{base}: origin/{base} 새 커밋 {behind}개를 합쳤다 → {out(wt, 'rev-parse', '--short', 'HEAD')}")


# ---------------------------------------------------------------- 3 구조 지도
def app_map(wt, base_branch, steps, cmd, snapshot_dir):
    base = out(wt, "merge-base", "HEAD", f"refs/remotes/origin/{base_branch}")
    changed = out(wt, "diff", "--name-only", f"{base}..HEAD", "--", "lib/") if base else ""
    if not changed:
        steps.append("구조 지도: lib/ 변경 없음 — 건너뛴다")
        return
    dirty = git(wt, "status", "--porcelain", "--untracked-files=no", check=True).stdout
    snapshots = git(wt, "status", "--porcelain", "--", snapshot_dir, check=True).stdout
    if dirty or snapshots:
        raise Stop("app_map", 3, ["구조 지도를 갱신하려면 추적 파일과 스냅샷의 변경을 먼저 정리한다"])
    r = subprocess.run(cmd, cwd=wt, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       stdin=subprocess.DEVNULL, timeout=900)
    if r.returncode != 0:
        raise Stop("app_map", 3, ["구조 지도 갱신 실패: " + (r.stderr or r.stdout).strip()[-400:]])
    snap = [ln[3:] for ln in git(wt, "status", "--porcelain", "--", snapshot_dir).stdout.splitlines() if ln.strip()]
    other = [ln[3:] for ln in git(wt, "status", "--porcelain", "--untracked-files=no").stdout.splitlines()
             if ln.strip() and not ln[3:].startswith(snapshot_dir + "/")]
    if other:
        raise Stop("app_map", 3, ["구조 지도 명령이 스냅샷 밖 파일을 바꿨다 — 손대지 않고 멈춘다: " + ", ".join(other[:8])])
    if not snap:
        steps.append("구조 지도: 스냅샷이 이미 최신")
        return
    git(wt, "add", "-A", "--", snapshot_dir, check=True)
    msg = ("chore(app-map): 화면 구조 지도 스냅샷을 지금 lib/ 에 맞춘다\n\n"
           "gate_cycle.py 가 게이트 전에 구조 지도 명령을 돌려 바뀐 스냅샷만 커밋했다.\n")
    git(wt, "commit", "-q", "-m", msg, "--", snapshot_dir, check=True)
    steps.append(f"구조 지도: 스냅샷 {len(snap)}개를 커밋했다 → {out(wt, 'rev-parse', '--short', 'HEAD')}")


# ---------------------------------------------------------------- 4 푸시
def push(wt, branch, steps):
    head = out(wt, "rev-parse", "HEAD")
    r = git(wt, "push", "-q", "-u", "origin", f"HEAD:refs/heads/{branch}")
    if r.returncode != 0:
        msg = (r.stderr or r.stdout).strip()
        hint = ""
        if "non-fast-forward" in msg or "fetch first" in msg or "rejected" in msg:
            hint = (" — 원격 브랜치에 이 트리에 없는 커밋이 있다(다른 세션이 같은 브랜치에 밀었을 수 있다). "
                    f"git -C {wt} fetch origin {branch} 로 받아 확인한 뒤 다시")
        raise Stop("push", 3, [f"git push 실패: {msg[-400:]}{hint}"])
    remote = ""
    for _ in range(3):
        lr = git(wt, "ls-remote", "origin", f"refs/heads/{branch}").stdout.split()
        remote = lr[0] if lr else ""
        if remote == head:
            break
        time.sleep(2)
    if remote != head:
        raise Stop("push", 3, [f"푸시 뒤 원격 {branch} 가 {remote[:9] or '(없음)'} 이고 HEAD 는 {head[:9]} 다"])
    steps.append(f"푸시: origin/{branch} = {head[:9]}")
    return head


# ---------------------------------------------------------------- 5·6 게이트와 판정
def run_gate(wt, branch, gd, pushed_head, log_rel, mutation, brief, allow_dirty, gate_cmd):
    lp = GB.log_problem(log_rel)
    if lp:
        raise Stop("gate", 3, [lp])
    sp = GB.summary_path_problem(wt)
    if sp:
        raise Stop("gate", 3, [sp])
    head_start = out(wt, "rev-parse", "HEAD")
    if head_start != pushed_head:
        raise Stop("gate", 3, ["푸시 뒤 HEAD 가 바뀌었다"])
    fh, log_abs, why = GB.open_gate_log(wt, log_rel)
    if why:
        raise Stop("gate", 3, [why])
    werr = GB.write_gate_marker(gd, 0, branch, head_start, GB.RUNNING_MARK)
    if werr:
        fh.close()
        raise Stop("gate", 3, [f"게이트 기록을 «도는 중» 으로 못 덮었다: {werr}"])
    werr = GB.write_summary(wt, {"schema_version": GB.SUMMARY_SCHEMA, "kind": "cycle",
                                 "status": "unknown", "failure_type": "running"})
    if werr:
        fh.close()
        raise Stop("gate", 3, [werr])
    rec_file = os.path.join(gd, GB.RCM_RECORD)
    before = os.stat(rec_file).st_mtime_ns if os.path.exists(rec_file) else None
    args = gate_cmd + (["--mutation", mutation] if mutation != "auto" else [])
    if allow_dirty:
        args += ["--allow-dirty"]
    eprint(f"[gate_cycle] 게이트를 낸다 — {branch} @ {head_start[:9]} · 로그 {log_rel}")
    started = time.time()
    captured = bytearray()
    with fh:
        proc = subprocess.Popen(args, cwd=wt, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL)

        def _forward(signum, _f):
            try:
                proc.send_signal(signum)
            except OSError:
                pass
        prev = {s: signal.signal(s, _forward) for s in (signal.SIGTERM, signal.SIGINT)}
        try:
            while True:
                chunk = proc.stdout.read1(65536)
                if not chunk:
                    break
                fh.write(chunk)
                fh.flush()
                captured.extend(chunk)
                if not brief:
                    sys.stdout.buffer.write(chunk)
                    sys.stdout.buffer.flush()
            rc = proc.wait()
        finally:
            for s, h in prev.items():
                signal.signal(s, h)
    after = os.stat(rec_file).st_mtime_ns if os.path.exists(rec_file) else None
    record_changed = after is not None and after != before
    head_end = out(wt, "rev-parse", "HEAD")
    rj = GB.last_result_json(bytes(captured))
    text = bytes(captured).decode("utf-8", errors="replace")
    status, ftype = GB.classify(rc, rj, record_changed, False)
    src = GB.result_sha(rj)
    rec, _f, _why = GB.read_record(wt) if record_changed else (None, None, None)
    job = GB.result_job(rj)
    if rec and GB.record_problems(rec, branch, head_start, any_scope=True):
        rec = None
    if rec and rec.get("scope") not in ("", "full"):
        rec = None
    if not job:
        rec = None
    _checked_rc, status, ftype, problems, write_ok = GB.qa_post_check(
        rc, status, ftype, rj, rec, head_start, head_end, False)
    file_sha = GB.sha256_file(log_abs)
    if file_sha != hashlib.sha256(captured).hexdigest():
        status, ftype, write_ok = "unknown", "log_mismatch", False
        problems.append("원본 로그가 이번 게이트 출력과 다르다")
    if write_ok:
        werr = GB.write_gate_record(gd, rec)
        if werr:
            status, ftype = "unknown", "record_write_failed"
            problems.append(werr)
    else:
        GB.write_gate_marker(gd, job or 0, branch, head_start,
                             status if re.fullmatch(r"[a-z_]+", status) else "unknown")
    names, names_src = GB.failed_checks_of(rj, text)
    partial = GB.list_partial_of(status, text)
    summary = {"schema_version": GB.SUMMARY_SCHEMA, "kind": "cycle", "worktree": wt, "branch": branch, "scope": "full",
               "no_wait": False, "status": status, "failure_type": ftype, "rc": {"green": 0, "red": 1}.get(status, 2),
               "remote_ci_rc": rc, "source_sha": src, "head_at_start": head_start, "head_at_end": head_end,
               "job_id": int(job) if job else None, "failed_step": rj.get("failed_step") or None,
               "state": rj.get("state"), "exit_code": rj.get("exit_code"), "record_updated": record_changed,
               "failed_checks": names, "failed_checks_source": names_src,
               "failure_list_complete": not partial, "test_fail_fast": partial,
               "fail_excerpt": GB.fail_excerpt(text) if status != "green" else [],
               "tail": GB.tail_of(text) if status not in ("green", "red") else [],
               "result_summary": rj.get("summary") if isinstance(rj, dict) else None,
               "raw_log_path": os.path.realpath(log_abs), "log_sha256": file_sha, "minutes": round((time.time() - started) / 60, 1),
               "finished_at": GB.utc_now(), "problems": problems}
    werr = GB.write_summary(wt, summary)
    if werr:
        GB.write_gate_marker(gd, job or 0, branch, head_start, "unknown")
        summary.update(status="unknown", failure_type="summary_write_failed")
        summary["problems"].append(f"요약 파일을 못 썼다: {werr}")
    return summary


# ---------------------------------------------------------------- 7 기록
def record_cmds(a, wt, summary):
    """기록 명령 목록(argv). 초록·빨강일 때만 적는다 — 게이트를 끝까지 못 본 판(infra 등)은 증거가 아니다."""
    st = summary["status"]
    if st not in ("green", "red"):
        return []
    head = summary["head_at_start"]
    cmds = []
    if a.dlp:
        track, rev = a.dlp
        cmd = [sys.executable, str(HERE / "dlp.py"), "add-evidence", track, rev, "gate",
               "--phase", a.phase, "--result", "GREEN" if st == "green" else "RED", "--head-commit", head,
               "--command", f"scripts/gate_cycle.py run (rcm #{summary.get('job_id') or '?'}, full, "
                            f"{summary.get('result_summary') or st})"]
        if st == "green" and a.carry_p3:
            cmd.append("--carry-p3")
        if st == "green" and a.triage_fix:
            cmd.append("--triage-fix")
        cmds.append(cmd)
        if st == "green" and a.ac_spec:
            cmds.append([sys.executable, str(HERE / "dlp.py"), "add-evidence", track, rev, "ac_check",
                         "--spec", a.ac_spec, "--head-commit", head])
    for case in a.qa or []:
        qc = os.path.join(wt, ".claude", "skills", "qa-defect-loop", "scripts", "qa_case.py")
        cmd = [sys.executable, "-W", "ignore", qc]
        if ledger := a.qa_ledger or dlp.load_config(Path(wt))["qa_cases_dir"]:
            cmd += ["--file", ledger if a.qa_ledger else str(Path(ledger) / "cases.json")]
        cmd += ["set-gate", case, "GREEN" if st == "green" else "RED", "--log", a.log]
        if st == "green":
            cmd += ["--summary", GB.SUMMARY_FILE]
        cmds.append(cmd)
    return cmds


def run_records(cmds, wt, head):
    done = []
    fake = os.environ.get("GATE_CYCLE_RECORD_LOG")       # 자기 시험 전용: 실행 대신 argv 를 적는다
    for cmd in cmds:
        if out(wt, "rev-parse", "HEAD") != head:
            done.append({"rc": 2, "out": ["기록 전에 HEAD 가 바뀌었다"]})
            break
        shown = " ".join(c if c != sys.executable else "python3" for c in cmd)
        if fake:
            with open(fake, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(cmd[1:], ensure_ascii=False) + "\n")
            done.append({"cmd": shown, "rc": 0, "out": ""})
            continue
        r = subprocess.run(cmd, cwd=wt, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           stdin=subprocess.DEVNULL, env={**os.environ, "DLP_ROOT": wt})
        tail = [ln for ln in (r.stdout + r.stderr).splitlines() if ln.strip() and "SyntaxWarning" not in ln
                and not ln.strip().startswith('"""')][-4:]
        done.append({"cmd": shown, "rc": r.returncode, "out": tail})
        if r.returncode != 0:
            break                                          # 앞 기록이 거부되면 뒤 기록은 근거가 없다
    return done


# ---------------------------------------------------------------- 실행
def finish(result, rc):
    result["exit"] = rc
    print(MARK + json.dumps(result, ensure_ascii=False, sort_keys=True), flush=True)
    return rc


def cmd_run(a):
    wt = os.path.realpath(a.worktree or out(os.getcwd(), "rev-parse", "--show-toplevel") or os.getcwd())
    result = {"worktree": wt, "stage": "check", "steps": [], "warnings": []}
    if a.dlp and not a.phase:
        return finish(dict(result, reasons=["--dlp 는 --phase P2|P6 와 함께 준다"]), 3)
    if (a.carry_p3 or a.triage_fix or a.ac_spec) and not a.dlp:
        return finish(dict(result, reasons=["--carry-p3·--triage-fix·--ac-spec 는 --dlp 와 함께 준다"]), 3)
    if a.ac_spec and not os.path.isfile(os.path.join(wt, a.ac_spec)):
        return finish(dict(result, reasons=[f"--ac-spec 파일이 없다: {a.ac_spec}"]), 3)
    try:
        cfg = dlp.load_config(Path(wt))
        base = a.base or cfg["pr"]["base"]
        if not base:
            remote_head = out(wt, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
            base = remote_head.removeprefix("origin/") if remote_head.startswith("origin/") else ""
        if (base and git(wt, "check-ref-format", f"refs/heads/{base}").returncode) or (not base and not a.no_merge):
            raise Stop("check", 3, ["유효한 base 가 필요하다: --base 또는 pr.base 를 지정한다"])
        branch, gd, warns = precheck(wt, a.allow_dirty, base)
        remote_cmd = a.gate_command or cfg["ci"]["remote"]
        gate_cmd = (json.loads(os.environ["GATE_CYCLE_GATE_CMD"]) if os.environ.get("GATE_CYCLE_GATE_CMD")
                    else shlex.split(remote_cmd) if remote_cmd else None)
        if not gate_cmd:
            raise Stop("check", 3, ["ci.remote 또는 --gate-command 에 호환 원격 게이트 명령을 지정한다"])
        if gate_cmd[0].endswith(".sh"):
            gate_cmd.insert(0, "bash")
        mapper = cfg["tools"]["app_map"]
        map_cmd = (json.loads(os.environ["GATE_CYCLE_APP_MAP_CMD"]) if os.environ.get("GATE_CYCLE_APP_MAP_CMD")
                   else shlex.split(mapper) if mapper else None)
        snapshot_dir = Path(a.app_map_dir)
        if (map_cmd and not a.no_app_map and
                (snapshot_dir.is_absolute() or ".." in snapshot_dir.parts or str(snapshot_dir) == "." or
                 not (Path(wt) / snapshot_dir).resolve().is_relative_to(Path(wt)))):
            raise Stop("check", 3, ["--app-map-dir 은 작업 트리 안의 상대 디렉터리여야 한다"])
        if a.qa and not (Path(wt) / ".claude/skills/qa-defect-loop/scripts/qa_case.py").is_file():
            if not os.environ.get("GATE_CYCLE_RECORD_LOG"):  # selftest records argv instead
                raise Stop("check", 3, ["--qa 를 쓰려면 대상 프로젝트에 qa-loop 를 설치한다"])
        path_problem = GB.log_problem(a.log) or GB.summary_path_problem(wt)
        if path_problem:
            raise Stop("check", 3, [path_problem])
        result.update(branch=branch, warnings=warns)
        if a.dry_run:
            plan = [f"origin/{base} 받아 합치기" if not a.no_merge else "합치기 건너뜀",
                    f"lib/ 가 바뀌었으면 구조 지도 갱신: {mapper or map_cmd}" if map_cmd and not a.no_app_map else "구조 지도 건너뜀",
                    f"origin {branch} 로 푸시", f"전체 게이트: {shlex.join(gate_cmd)}", "결과 판정"]
            fake = {"status": "green", "head_at_start": out(wt, "rev-parse", "HEAD"), "job_id": "<잡>",
                    "result_summary": "<요약>"}
            plan += ["기록: " + " ".join(c if c != sys.executable else "python3" for c in cmd)
                     for cmd in record_cmds(a, wt, fake)]
            return finish(dict(result, stage="dry_run", plan=plan), 0)
        result["stage"] = "merge"
        if not a.no_merge:
            merge_base(wt, base, result["steps"])
        result["stage"] = "app_map"
        if base and map_cmd and not a.no_app_map:
            app_map(wt, base, result["steps"], map_cmd, str(snapshot_dir))
        result["stage"] = "push"
        pushed_head = push(wt, branch, result["steps"])
        result["stage"] = "gate"
        summary = run_gate(wt, branch, gd, pushed_head, a.log, a.mutation, a.brief, a.allow_dirty, gate_cmd)
    except Stop as s:
        return finish(dict(result, stage=s.stage, reasons=s.reasons, **s.extra), s.rc)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as e:
        return finish(dict(result, reasons=[str(e)]), 3)
    keep = ("status", "failure_type", "job_id", "source_sha", "head_at_start", "failed_checks",
            "failure_list_complete", "fail_excerpt", "tail", "result_summary", "raw_log_path", "minutes", "problems")
    result.update({k: summary.get(k) for k in keep})
    result["stage"] = "record"
    recs = run_records(record_cmds(a, wt, summary), wt, summary["head_at_start"])
    result["records"] = recs
    st = summary["status"]
    rc = 0 if st == "green" else 1 if st == "red" else 2
    if st == "red" and not summary.get("failure_list_complete", True):
        result["next"] = "첫 실패에서 멈춘 판이다 — 고치기 전에 프로젝트 게이트의 전체 테스트 모드로 실패 목록을 받는다"
    if any(r["rc"] != 0 for r in recs):
        result["reasons"] = ["기록이 거부됐다 — records 의 out 을 본다"]
        rc = 4 if rc == 0 else rc
    result["stage"] = "done"
    return finish(result, rc)


# ---------------------------------------------------------------- 자기 시험
def selftest():
    fails = []
    tmp = tempfile.mkdtemp(prefix="gate_cycle_selftest.")
    env0 = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
                GIT_COMMITTER_EMAIL="t@t", GIT_CONFIG_GLOBAL="/dev/null")

    def sh(cwd, *cmd, ok=True):
        r = subprocess.run(list(cmd), cwd=cwd, capture_output=True, text=True, env=env0)
        if ok and r.returncode != 0:
            raise RuntimeError(f"{cmd}: {r.stderr}")
        return r

    def check(name, cond, detail=""):
        if not cond:
            fails.append(f"{name}: {detail}")

    remote = os.path.join(tmp, "remote.git")
    sh(tmp, "git", "init", "-q", "--bare", "-b", "dev", remote)
    seed = os.path.join(tmp, "seed")
    sh(tmp, "git", "clone", "-q", remote, seed)
    os.makedirs(os.path.join(seed, "scripts"))
    os.makedirs(os.path.join(seed, "lib"))
    with open(os.path.join(seed, "scripts", "remote_ci.sh"), "w") as fh:
        fh.write("#!/bin/sh\nexit 0\n")
    with open(os.path.join(seed, "lib", "a.dart"), "w") as fh:
        fh.write("// a\n")
    with open(os.path.join(seed, ".gitignore"), "w") as fh:
        fh.write("build/\n")
    sh(seed, "git", "add", "-A")
    sh(seed, "git", "commit", "-q", "-m", "seed")
    sh(seed, "git", "push", "-q", "origin", "HEAD:dev")
    wt = os.path.join(tmp, "wt")
    sh(tmp, "git", "clone", "-q", "-b", "dev", remote, wt)
    sh(wt, "git", "checkout", "-q", "-b", "feat/x")

    # 가짜 게이트: 지금 HEAD 를 기록 파일에 쓰고 결과 JSON 한 줄을 찍는다. FAKE_STATE 로 초록·빨강을 고른다.
    fake = os.path.join(tmp, "fake_gate.py")
    with open(fake, "w") as fh:
        fh.write(r'''import json,os,subprocess,sys
wt=os.getcwd(); sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
gd=subprocess.check_output(["git","rev-parse","--absolute-git-dir"],text=True).strip()
br=subprocess.check_output(["git","rev-parse","--abbrev-ref","HEAD"],text=True).strip()
st=os.environ.get("FAKE_STATE","succeeded"); job=int(os.environ.get("FAKE_JOB","4242"))
if st=="nojob": print("rcm: 401"); sys.exit(2)
open(os.path.join(gd,"rcm-last-job"),"w").write(f"{job} {br} {sha}\n")
srcsha=os.environ.get("FAKE_SHA",sha)
if os.environ.get("FAKE_MOVE"):                       # 게이트 도중 다른 손이 커밋해 HEAD 가 움직인 경우
    open("moved.txt","w").write("m"); subprocess.check_call(["git","add","moved.txt"]); subprocess.check_call(["git","commit","-q","-m","moved"])
d={"job_id":job,"state":st,"source":{"sha":srcsha},"summary":"ALL GREEN" if st=="succeeded" else "test 실패"}
if st=="failed": d.update(exit_code=1,failed_step="test",failures=[{"name":"test"}]); print("FAIL: test/x_test.dart\n  expected 1")
print(json.dumps(d)); sys.exit(0 if st=="succeeded" else 1)
''')
    rec_log = os.path.join(tmp, "records.jsonl")

    def run(*args, state="succeeded", extra_env=None):
        env = dict(env0, GATE_CYCLE_GATE_CMD=json.dumps([sys.executable, fake]), FAKE_STATE=state,
                   GATE_CYCLE_RECORD_LOG=rec_log)
        env.update(extra_env or {})
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "run", "--worktree", wt, "--brief", *args],
                           capture_output=True, text=True, env=env)
        last = [ln for ln in r.stdout.splitlines() if ln.startswith(MARK)]
        return r.returncode, (json.loads(last[-1][len(MARK):]) if last else {}), r

    # ① 초록 + dlp·qa 기록
    with open(os.path.join(wt, "lib", "b.dart"), "w") as fh:
        fh.write("// b\n")
    sh(wt, "git", "add", "-A")
    sh(wt, "git", "commit", "-q", "-m", "b")
    rc, j, r = run("--dlp", "t/x", "v1", "--phase", "P2", "--carry-p3", "--qa", "C1")
    check("초록 rc", rc == 0, f"{rc} {j} {r.stderr[-400:]}")
    check("초록 status", j.get("status") == "green", j)
    recs = [json.loads(x) for x in open(rec_log)] if os.path.exists(rec_log) else []
    check("dlp gate 기록", any("gate" in c and "GREEN" in c and "--carry-p3" in c for c in recs), recs)
    check("qa set-gate 기록", any("set-gate" in c and "C1" in c and "GREEN" in c for c in recs), recs)
    remote_head = sh(wt, "git", "ls-remote", "origin", "refs/heads/feat/x").stdout.split()[0]
    check("푸시됨", remote_head == sh(wt, "git", "rev-parse", "HEAD").stdout.strip())
    gr = open(os.path.join(wt, ".git", GB.GATE_RECORD)).read().split()
    check("게이트 기록 full", gr[-1] == "full" and gr[0] == "4242", gr)
    check("요약 파일", json.load(open(os.path.join(wt, GB.SUMMARY_FILE)))["status"] == "green")

    # ② 빨강 — RED 기록, 발췌
    os.remove(rec_log)
    rc, j, _ = run("--dlp", "t/x", "v1", "--phase", "P2", "--carry-p3", state="failed")
    check("빨강 rc", rc == 1, j)
    check("빨강 실패 이름", j.get("failed_checks") == ["test"], j)
    check("빨강 발췌", any("FAIL:" in x for x in j.get("fail_excerpt") or []), j)
    recs = [json.loads(x) for x in open(rec_log)]
    check("빨강은 RED·carry 없음", any("RED" in c for c in recs) and not any("--carry-p3" in c for c in recs), recs)
    gr = open(os.path.join(wt, ".git", GB.GATE_RECORD)).read().split()
    check("빨강 기록은 full 아님", gr[-1] == "red", gr)

    # ③ 제출 실패 — 기록 안 함, rc 2
    os.remove(rec_log)
    rc, j, _ = run("--dlp", "t/x", "v1", "--phase", "P2", state="nojob")
    check("제출 실패 rc", rc == 2 and j.get("status") == "submit_error", j)
    check("제출 실패는 기록 없음", not os.path.exists(rec_log))

    # ④ 서버가 다른 sha 를 봤다 → stale, rc 2
    rc, j, _ = run(extra_env={"FAKE_SHA": "0" * 40})
    check("sha 어긋남 stale", rc == 2 and j.get("status") == "stale", j)

    # ④-b 게이트 도중 HEAD 가 움직였다 → 서버는 시작 sha 를 봤어도 초록으로 적지 않는다
    if os.path.exists(rec_log):
        os.remove(rec_log)
    rc, j, _ = run("--dlp", "t/x", "v1", "--phase", "P2", extra_env={"FAKE_MOVE": "1"})
    check("HEAD 이동 stale", rc == 2 and j.get("status") == "stale" and "움직였다" in " ".join(j.get("problems") or []), j)
    check("HEAD 이동은 기록 없음", not os.path.exists(rec_log))
    sh(wt, "git", "reset", "-q", "--hard", "HEAD~1")
    sh(wt, "git", "push", "-q", "-f", "origin", "HEAD:refs/heads/feat/x")

    # ⑤ 미커밋 → 거부(rc 3), --allow-dirty 면 경고만
    with open(os.path.join(wt, "lib", "b.dart"), "a") as fh:
        fh.write("// dirty\n")
    rc, j, _ = run()
    check("미커밋 거부", rc == 3 and j.get("stage") == "check" and "b.dart" in " ".join(j.get("reasons", [])), j)
    rc, j, _ = run("--allow-dirty")
    check("allow-dirty 경고", rc == 0 and j.get("warnings"), j)
    sh(wt, "git", "checkout", "-q", "--", "lib/b.dart")

    # ⑥ dev 새 커밋 → 합친 HEAD 로 게이트
    with open(os.path.join(seed, "lib", "c.dart"), "w") as fh:
        fh.write("// c\n")
    sh(seed, "git", "add", "-A")
    sh(seed, "git", "commit", "-q", "-m", "c")
    sh(seed, "git", "push", "-q", "origin", "HEAD:dev")
    rc, j, _ = run()
    check("dev 합치기", rc == 0 and any("합쳤다" in s for s in j.get("steps", [])), j)
    check("dev 커밋 포함", os.path.exists(os.path.join(wt, "lib", "c.dart")))

    # ⑦ dev 충돌 → abort 후 rc 3, 트리는 깨끗
    with open(os.path.join(seed, "lib", "a.dart"), "w") as fh:
        fh.write("// dev 쪽\n")
    sh(seed, "git", "commit", "-q", "-am", "dev a")
    sh(seed, "git", "push", "-q", "origin", "HEAD:dev")
    with open(os.path.join(wt, "lib", "a.dart"), "w") as fh:
        fh.write("// 기능 쪽\n")
    sh(wt, "git", "commit", "-q", "-am", "feat a")
    rc, j, _ = run()
    check("충돌 rc", rc == 3 and j.get("stage") == "merge" and j.get("conflicts") == ["lib/a.dart"], j)
    check("충돌 뒤 깨끗", not os.path.exists(os.path.join(wt, ".git", "MERGE_HEAD"))
          and sh(wt, "git", "status", "--porcelain").stdout.strip() == "")
    rc, j, _ = run("--no-merge")
    check("--no-merge", rc == 0, j)

    # ⑧ dev 브랜치에서는 거부
    sh(wt, "git", "checkout", "-q", "dev")
    rc, j, _ = run()
    check("dev 거부", rc == 3 and "dev" in " ".join(j.get("reasons", [])), j)
    sh(wt, "git", "checkout", "-q", "feat/x")

    # ⑨ 원격이 앞서 있으면(다른 세션 push) push 거부 rc 3
    other = os.path.join(tmp, "other")
    sh(tmp, "git", "clone", "-q", "-b", "feat/x", remote, other)
    with open(os.path.join(other, "lib", "o.dart"), "w") as fh:
        fh.write("// o\n")
    sh(other, "git", "add", "-A")
    sh(other, "git", "commit", "-q", "-m", "o")
    sh(other, "git", "push", "-q", "origin", "feat/x")
    rc, j, _ = run("--no-merge")
    check("원격 앞섬 거부", rc == 3 and j.get("stage") == "push" and "다른 세션" in " ".join(j.get("reasons", [])), j)
    sh(wt, "git", "pull", "-q", "--no-rebase", "--no-edit", "origin", "feat/x")

    # ⑩ 구조 지도: 스냅샷이 바뀌면 그 파일만 커밋
    os.makedirs(os.path.join(wt, "tool", "app_graph"), exist_ok=True)
    open(os.path.join(wt, "tool", "app_graph", "render_map.py"), "w").close()
    sh(wt, "git", "add", "-A")
    sh(wt, "git", "commit", "-q", "-m", "tool")
    mapper = json.dumps(["sh", "-c", f"mkdir -p {APP_MAP_DIR} && echo 1 > {APP_MAP_DIR}/g.json"])
    rc, j, _ = run("--no-merge", extra_env={"GATE_CYCLE_APP_MAP_CMD": mapper})
    msg = sh(wt, "git", "log", "-1", "--format=%s").stdout
    check("구조 지도 커밋", rc == 0 and "app-map" in msg, (j, msg))
    bad = json.dumps(["sh", "-c", "echo x >> lib/a.dart"])
    rc, j, _ = run("--no-merge", extra_env={"GATE_CYCLE_APP_MAP_CMD": bad})
    check("구조 지도가 다른 파일을 바꾸면 멈춤", rc == 3 and j.get("stage") == "app_map", j)
    sh(wt, "git", "checkout", "-q", "--", "lib/a.dart")

    # ⑪ 인자 검사·dry-run
    rc, j, _ = run("--carry-p3")
    check("carry-p3 단독 거부", rc == 3, j)
    rc, j, _ = run("--dry-run", "--dlp", "t/x", "v1", "--phase", "P6", "--qa", "C2")
    check("dry-run", rc == 0 and j.get("stage") == "dry_run" and any("set-gate" in p for p in j.get("plan", [])), j)

    shutil.rmtree(tmp, ignore_errors=True)
    if fails:
        print("━━━ gate_cycle selftest 실패 %d건" % len(fails))
        for f in fails:
            print("  ✗", f)
        return 1
    print("━━━ gate_cycle selftest 통과 (12묶음)")
    return 0


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if argv[:1] == ["--selftest"]:
        return selftest()
    ap = argparse.ArgumentParser(prog="gate_cycle", description="게이트 한 바퀴(합치기·푸시·게이트·기록)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("run")
    p.add_argument("--worktree", help="워크트리 절대경로(기본 지금 git 맨 위)")
    p.add_argument("--dlp", nargs=2, metavar=("TRACK", "REV"), help="진행판에 gate 증거를 적는다")
    p.add_argument("--phase", choices=("P2", "P6"))
    p.add_argument("--carry-p3", action="store_true")
    p.add_argument("--triage-fix", action="store_true")
    p.add_argument("--ac-spec", help="초록이면 ac_check 도 적는다(레포 상대 스펙 경로)")
    p.add_argument("--qa", nargs="+", metavar="CASE", help="QA 원장에 set-gate 를 적는다(케이스 여럿 가능)")
    p.add_argument("--qa-ledger", help="원장 경로(기본 이 트리의 cases.json)")
    p.add_argument("--mutation", choices=("auto", "force"), default="auto")
    p.add_argument("--allow-dirty", action="store_true")
    p.add_argument("--base", help="대상 브랜치(기본 pr.base 또는 origin/HEAD)")
    p.add_argument("--gate-command", help="호환 원격 전체 게이트 명령(기본 ci.remote)")
    p.add_argument("--app-map-dir", default=APP_MAP_DIR, help="구조 지도 스냅샷 디렉터리")
    p.add_argument("--no-merge", action="store_true", help="base 합치기를 건너뛴다")
    p.add_argument("--no-app-map", action="store_true", help="구조 지도 스냅샷 단계를 건너뛴다")
    p.add_argument("--log", default=GB.DEFAULT_LOG)
    p.add_argument("--brief", action="store_true", help="게이트 원본 출력은 로그에만 쓴다")
    p.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    return cmd_run(a)


if __name__ == "__main__":
    sys.exit(main())
