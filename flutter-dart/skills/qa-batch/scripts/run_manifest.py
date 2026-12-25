#!/usr/bin/env python3
"""run_manifest — qa-batch 회차 하나의 «무엇을 언제 했나» 를 회차 폴더의 run-manifest.json 한 파일에 모은다.

왜 만들었나. 회차 비용을 재려면 창(시작·끝)·세션 id·단계 경계·게이트 실행 행이 필요한데 어디에도
한 곳에 남지 않는다.
  · Orca Run 상태 파일이 없는 회차는 usage_report.py --qa-run 이 회차를 못 찾는다. 다른
    작업이 섞인 세션의 시간 창으로 잴 수밖에 없고, 그 값은 회차 비용으로 쓸 수 없다.
  · 단계 경계 기록이 없어 오케스트레이터 비용을 단계별로 가를 수 없었다. 게이트 기록은 git 디렉토리에 마지막 한 건만
    남아(rcm-last-job) 재실행 횟수를 셀 수 없었다.
  · 시작 시각은 SKILL.md 가 «started_at 파일에 남긴다» 고만 적어 두었고, 지켜졌는지 보는 장치가 없었다.
이 파일은 그 넷을 회차가 도는 동안 한 줄 명령으로 쌓는다. 읽는 쪽은 run_metrics.py(계측)와 context_pack.py(워커 입력 묶음,
읽기만 한다)다. 형식은 아래 «형식» 이고, 키를 더할 수는 있어도 지금 키의 뜻·모양을 바꾸지 않는다.

  run_manifest.py init     --round-dir <d> --orch-tree <p> --ledger <p> --base-ref <ref> [--run-id run_…] [--udid <udid>]
                           [--session-id <id>]   # 생략하면 $CLAUDE_CODE_SESSION_ID 를 오케스트레이터 세션으로 적는다
  run_manifest.py stage    --round-dir <d> --name <단계>        # 0 · 0-pre · 0a · 0b · 1 · 2 · 3 · 4 · 4.5 · B5 · 5 · 5.5 · 6
  run_manifest.py gate     --round-dir <d> --job <n> --branch <b> --sha <s> --scope full|fast|test --status <…>
  run_manifest.py gate     --round-dir <d> --from-summary <묶음 워크트리>/build/gate-summary.json   # gate_batch.py run 의 요약
  run_manifest.py batches  --round-dir <d> --plan <plan.json>   # plan_batches.py 출력 · 워크트리는 git worktree list 로 찾는다
  run_manifest.py session  --round-dir <d> --role <역할> [--session-id <id>]
  run_manifest.py run-id   --round-dir <d> --run-id run_…       # Orca Run 은 1단계에서야 생긴다 — init 뒤에 붙인다
  run_manifest.py device   --round-dir <d> (--owner-batch <브랜치> | --release)
  run_manifest.py close    --round-dir <d>
  run_manifest.py show     --round-dir <d> [--json]
  run_manifest.py --selftest

  exit: 0 기록했다(또는 같은 값이라 할 일이 없었다) · 1 거부했다(파일을 안 바꿨다) · 2 사용법

쓰기는 전부 «잠금 → 읽기 → 검증 → 바꾸기 → 임시 파일 · fsync · os.replace» 한 묶음이다. 잠금은 회차 폴더의
`.run-manifest.lock` 에 거는 flock 이라 프로세스가 죽으면 저절로 풀린다. 읽은 매니페스트가 형식을 어기거나 다른 회차
폴더의 것이면 아무것도 쓰지 않는다. 닫은(close) 회차에는 더 쓰지 않는다 — 계측 창이 닫힌 뒤에 행이 붙지 않게.

형식(schema_version 1):
  {"schema_version": 1, "run_id": "run_…"|null, "round_dir": 절대경로, "orch_tree": 절대경로,
   "ledger": {"path", "sha256_at_start"}, "base": {"ref", "sha"}, "device": {"udid", "owner_batch"}|null,
   "started_at": UTC ISO8601, "ended_at": null|UTC ISO8601, "sessions": [{"role", "session_id", …}],
   "stages": [{"name", "at"}], "gates": [{"job", "branch", "sha", "scope", "status", "at", …}],
   "batches": [{"order", "branch", "worktree", "case_ids", "depends_on", "files"}], "plan": {"path", "sha256"}|null}

⚠️ 원장(cases.json)은 읽기만 한다(시작 해시). ⚠️ 이 스크립트는 게이트·Orca·기기를 부르지 않는다.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

SCHEMA = 1
COMPACT_HINT = "결정은 decide 로 적었는지 확인한 뒤 지금 /compact 를 치면 좋습니다"
MANIFEST = "run-manifest.json"
LOCK = ".run-manifest.lock"
# SKILL.md «단계» 표의 이름 그대로 + 0(preflight). 오타가 들어가면 계측이 단계를 조용히 둘로 가른다 — 그래서 받지 않는다.
STAGES = ("0", "0-pre", "0a", "0b", "1", "2", "3", "4", "4.5", "B5", "5", "5.5", "6")
SCOPES = ("full", "fast", "test")
# gate_batch.py 의 STATUSES 와 한 벌(자기검증이 그 파일과 대조한다)
GATE_STATUSES = ("green", "red", "infra", "submit_error", "cancelled", "timeout", "stale", "unknown")
RUN_ID = re.compile(r"^run_[A-Za-z0-9]+$")
SESSION_ID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
ROLE = re.compile(r"^[a-z][a-z0-9_:.-]{0,47}$")
SHA = re.compile(r"^[0-9a-f]{7,40}$")
TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
HERE = os.path.dirname(os.path.abspath(__file__))


class Refuse(Exception):
    """거부 — 파일을 바꾸지 않고 1 로 끝낸다."""


def now():
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git(path, *args):
    try:
        p = subprocess.run(["git", "-C", path, *args], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def real(p):
    return os.path.realpath(p)


# ---------------------------------------------------------------- 형식 검증(순수)
def _is_ts(v):
    return isinstance(v, str) and bool(TS.match(v))


def manifest_problems(m, round_dir=None):
    """매니페스트가 형식을 지키나 → 문제 목록(비면 성하다). round_dir 를 주면 그 폴더의 것인지도 본다."""
    if not isinstance(m, dict):
        return ["매니페스트가 JSON 객체가 아니다"]
    p = []
    if m.get("schema_version") != SCHEMA:
        p.append(f"schema_version 이 {SCHEMA} 이 아니다({m.get('schema_version')!r})")
    if m.get("run_id") is not None and not (isinstance(m["run_id"], str) and RUN_ID.match(m["run_id"])):
        p.append(f"run_id 가 run_… 이 아니다({m.get('run_id')!r})")
    for k in ("round_dir", "orch_tree"):
        if not (isinstance(m.get(k), str) and os.path.isabs(m[k])):
            p.append(f"{k} 가 절대경로가 아니다({m.get(k)!r})")
    if round_dir and isinstance(m.get("round_dir"), str) and real(m["round_dir"]) != real(round_dir):
        p.append(f"이 매니페스트는 다른 회차 폴더의 것이다({m['round_dir']}) — 복사해 온 파일에 이어 쓰지 않는다")
    led = m.get("ledger")
    if not (isinstance(led, dict) and isinstance(led.get("path"), str) and os.path.isabs(led["path"])
            and isinstance(led.get("sha256_at_start"), str) and re.fullmatch(r"[0-9a-f]{64}", led["sha256_at_start"])):
        p.append("ledger 가 {path(절대경로), sha256_at_start(64자)} 가 아니다")
    base = m.get("base")
    if not (isinstance(base, dict) and isinstance(base.get("ref"), str) and base["ref"]
            and isinstance(base.get("sha"), str) and SHA.match(base["sha"])):
        p.append("base 가 {ref, sha} 가 아니다")
    dev = m.get("device")
    if dev is not None and not (isinstance(dev, dict) and isinstance(dev.get("udid"), str) and dev["udid"]
                                and (dev.get("owner_batch") is None or isinstance(dev.get("owner_batch"), str))):
        p.append("device 가 null 또는 {udid, owner_batch} 가 아니다")
    if not _is_ts(m.get("started_at")):
        p.append(f"started_at 이 UTC ISO8601(…Z)이 아니다({m.get('started_at')!r})")
    if m.get("ended_at") is not None and not _is_ts(m["ended_at"]):
        p.append(f"ended_at 이 null 또는 UTC ISO8601 이 아니다({m.get('ended_at')!r})")
    for key, need in (("sessions", ("role", "session_id")), ("stages", ("name", "at")),
                      ("gates", ("job", "branch", "sha", "scope", "status", "at")),
                      ("batches", ("order", "branch", "worktree", "case_ids", "depends_on", "files"))):
        rows = m.get(key)
        if not isinstance(rows, list):
            p.append(f"{key} 가 배열이 아니다")
            continue
        for i, r in enumerate(rows):
            if not isinstance(r, dict) or any(k not in r for k in need):
                p.append(f"{key}[{i}] 에 {'·'.join(need)} 가 다 있지 않다")
    for i, s in enumerate(m.get("stages") if isinstance(m.get("stages"), list) else []):
        if isinstance(s, dict) and (s.get("name") not in STAGES or not _is_ts(s.get("at"))):
            p.append(f"stages[{i}] 의 이름·시각이 틀렸다({s.get('name')!r} · {s.get('at')!r})")
    for i, g in enumerate(m.get("gates") if isinstance(m.get("gates"), list) else []):
        if isinstance(g, dict) and (g.get("scope") not in SCOPES or g.get("status") not in GATE_STATUSES):
            p.append(f"gates[{i}] 의 scope·status 가 틀렸다({g.get('scope')!r} · {g.get('status')!r})")
    plan = m.get("plan")
    if plan is not None and not (isinstance(plan, dict) and isinstance(plan.get("path"), str)
                                 and isinstance(plan.get("sha256"), str)):
        p.append("plan 이 null 또는 {path, sha256} 가 아니다")
    return p


# ---------------------------------------------------------------- 읽기·쓰기
def manifest_path(round_dir):
    return os.path.join(round_dir, MANIFEST)


def load(round_dir):
    path = manifest_path(round_dir)
    if not os.path.isfile(path):
        raise Refuse(f"매니페스트가 없다({path}) — 회차 시작에 init 을 먼저 부른다")
    try:
        with open(path, encoding="utf-8") as fh:
            m = json.load(fh)
    except (OSError, ValueError) as exc:
        raise Refuse(f"매니페스트를 못 읽었다({path}): {exc} — 고치지 않고 멈춘다(덮으면 기록을 잃는다)")
    probs = manifest_problems(m, round_dir)
    if probs:
        raise Refuse("매니페스트가 형식을 어긴다 — 쓰지 않는다: " + " · ".join(probs[:5]))
    return m


def save(round_dir, m):
    """임시 파일 → fsync → os.replace → 폴더 fsync. 중간에 죽으면 옛 파일이 그대로 남는다(반쯤 쓴 파일이 없다)."""
    probs = manifest_problems(m, round_dir)
    if probs:
        raise Refuse("쓰려는 매니페스트가 형식을 어긴다: " + " · ".join(probs[:5]))
    fd, tmp = tempfile.mkstemp(dir=round_dir, prefix=".run-manifest.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(m, fh, ensure_ascii=False, indent=1)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, manifest_path(round_dir))
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    dfd = os.open(round_dir, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


@contextlib.contextmanager
def locked(round_dir):
    fd = os.open(os.path.join(round_dir, LOCK), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)       # 프로세스가 죽으면 커널이 푼다
        yield
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def round_dir_of(a):
    d = a.round_dir or ""
    if not d.strip() or not os.path.isabs(d):
        raise Refuse(f"--round-dir 는 절대경로여야 한다({d!r}) — 셸 변수는 호출을 건너면 비고 상대경로는 cwd 를 탄다")
    return real(d)


# 오케스트레이터만 부르는 쓰기 명령. 이 명령을 매니페스트에 없는 세션 id 가 부르면 지휘 세션이 이어서 열린 것이다(fork·계정 전환 재개로
# id 가 바뀐다). init·session 은 세션을 스스로 적고, gate·show 는 분석·검증 세션도 부르므로 넣지 않는다(_BIND_CMDS 와 같은 생각).
_CONTINUE_CMDS = {"stage", "batches", "run-id", "device", "close"}


def note_continued_orchestrator(a, m):
    """이어서 열린 지휘 세션을 오케스트레이터로 더한다. init 을 부른 세션이 다른 id 로 이어졌는데 매니페스트에
    옛 id 만 있으면 run_metrics 가 지휘 몫을 통째로 빼고 비용을 실제보다 적게 센다. 더했으면 True."""
    if getattr(a, "cmd", None) not in _CONTINUE_CMDS:
        return False
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not sid or not SESSION_ID.match(sid):
        return False
    if any(s.get("role") == "orchestrator" and s.get("session_id") == sid for s in m["sessions"]):
        return False
    m["sessions"].append({"role": "orchestrator", "session_id": sid, "at": now(), "source": "env-continued"})
    return True


def update(a, fn):
    """잠금 안에서 읽고 → fn(m) 이 바꾸고 → 저장. fn 이 False 를 내면(할 일 없음) 저장하지 않는다.
    오케스트레이터 명령이면 부른 세션이 이어서 열린 지휘 세션인지도 보고, 그렇다면 그것만으로도 저장한다."""
    rd = round_dir_of(a)
    if not os.path.isdir(rd):
        raise Refuse(f"회차 폴더가 없다({rd})")
    with locked(rd):
        m = load(rd)
        if m.get("ended_at"):
            raise Refuse(f"닫힌 회차다(ended_at {m['ended_at']}) — 더 쓰지 않는다")
        changed = fn(m)
        noted = note_continued_orchestrator(a, m)
        if changed is not False or noted:
            save(rd, m)
    return m, changed


# ---------------------------------------------------------------- 하위 명령
def cmd_init(a):
    rd = round_dir_of(a)
    for k in ("orch_tree", "ledger"):
        v = getattr(a, k) or ""
        if not os.path.isabs(v):
            raise Refuse(f"--{k.replace('_', '-')} 는 절대경로여야 한다({v!r})")
    orch = real(a.orch_tree)
    top = git(orch, "rev-parse", "--show-toplevel")
    if not top or real(top) != orch:
        raise Refuse(f"--orch-tree 가 git 워크트리의 맨 위가 아니다({a.orch_tree})")
    if not os.path.isfile(a.ledger):
        raise Refuse(f"--ledger 파일이 없다({a.ledger})")
    if a.run_id is not None and not RUN_ID.match(a.run_id):
        raise Refuse(f"--run-id 는 run_… 이다({a.run_id!r}) — 요청 UUID(ctx_…·req_…)를 넣지 않는다")
    base_sha = git(orch, "rev-parse", "--verify", "--quiet", f"{a.base_ref}^{{commit}}")
    if not base_sha:
        raise Refuse(f"--base-ref {a.base_ref!r} 를 {orch} 에서 못 찾았다(fetch 했나)")
    sid = a.session_id if a.session_id is not None else os.environ.get("CLAUDE_CODE_SESSION_ID")
    if sid is not None and not SESSION_ID.match(sid):
        raise Refuse(f"세션 id 가 UUID 가 아니다({sid!r})")
    os.makedirs(rd, exist_ok=True)
    with locked(rd):
        if os.path.exists(manifest_path(rd)):
            raise Refuse(f"이미 있다({manifest_path(rd)}) — 이어 쓰려면 다른 하위 명령, 새 회차면 새 폴더")
        t = now()
        m = {"schema_version": SCHEMA, "run_id": a.run_id, "round_dir": rd, "orch_tree": orch,
             "ledger": {"path": real(a.ledger), "sha256_at_start": sha256_file(a.ledger)},
             "base": {"ref": a.base_ref, "sha": base_sha},
             "device": {"udid": a.udid, "owner_batch": None} if a.udid else None,
             "started_at": t, "ended_at": None,
             "sessions": ([{"role": "orchestrator", "session_id": sid, "at": t,
                            "source": "arg" if a.session_id is not None else "env"}] if sid else []),
             "stages": [], "gates": [], "batches": [], "plan": None}
        save(rd, m)
    print(f"✓ [run_manifest] {manifest_path(rd)} — 시작 {t} · base {a.base_ref}@{base_sha[:9]}"
          + (f" · 기기 {a.udid}" if a.udid else " · 기기 없음") + (f" · 세션 {sid[:8]}" if sid else " · 세션 미기록"))
    return 0


def cmd_stage(a):
    if a.name not in STAGES:
        raise Refuse(f"모르는 단계 {a.name!r} — {' · '.join(STAGES)} 가운데 하나(오타는 계측을 조용히 가른다)")
    t = now()

    def fn(m):
        if m["stages"] and m["stages"][-1]["name"] == a.name:
            return False                      # 같은 단계를 연달아 두 번 — 경계가 아니다
        m["stages"].append({"name": a.name, "at": t})
        return True
    _m, changed = update(a, fn)
    print(f"✓ [run_manifest] 단계 {a.name}" + (f" — {t}" if changed is not False else " — 이미 그 단계다(기록 안 함)"))
    if changed is not False:
        print(f"  {COMPACT_HINT}")           # 단계가 바뀌는 자리는 압축하기 좋은 자리다 — 결정을 먼저 적었는지 확인시킨다
    return 0


def gate_row_from_summary(path):
    """gate_batch.py 의 build/gate-summary.json → 게이트 행. 요약이 «도는 중» 이면 받지 않는다."""
    if not os.path.isabs(path or "") or not os.path.isfile(path):
        raise Refuse(f"--from-summary 는 있는 파일의 절대경로다({path!r})")
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError) as exc:
        raise Refuse(f"요약을 못 읽었다({path}): {exc}")
    if not isinstance(d, dict) or d.get("failure_type") == "running":
        raise Refuse("요약이 «도는 중» 이다 — 게이트가 끝난 뒤에 기록한다")
    job = d.get("job_id")
    sha = d.get("source_sha") or d.get("head_at_start")
    row = {"job": job, "branch": d.get("branch"), "sha": sha, "scope": d.get("scope"), "status": d.get("status"),
           "failure_type": d.get("failure_type"), "summary_path": real(path), "log_sha256": d.get("log_sha256"),
           "finished_at": d.get("finished_at")}
    return row


def check_gate_row(row):
    if row["status"] not in GATE_STATUSES:
        raise Refuse(f"--status 는 {' · '.join(GATE_STATUSES)} 가운데 하나다({row['status']!r})")
    if row["scope"] not in SCOPES:
        raise Refuse(f"--scope 는 full · fast · test 가운데 하나다({row['scope']!r})")
    if not (isinstance(row["branch"], str) and row["branch"]):
        raise Refuse("--branch 가 비었다")
    if not (isinstance(row["sha"], str) and SHA.match(row["sha"])):
        raise Refuse(f"--sha 가 7~40자 16진수가 아니다({row['sha']!r})")
    job = row["job"]
    if job is None and row["status"] != "submit_error":
        raise Refuse("잡 번호가 없다 — 잡이 안 생긴 것은 submit_error 뿐이다")
    if job is not None and not (isinstance(job, int) and not isinstance(job, bool) and job > 0):
        raise Refuse(f"--job 은 양의 정수다({job!r})")


def gate_brief(row, summary_path, manifest_file):
    """게이트 기록 한 줄 요약(brief.py 형식). 요약 파일(gate_batch.py run)에서 옮겼으면 실패 검사·종료코드·원본 로그 경로를 거기서
    읽는다. 손으로 칸을 줬으면 그것들을 모르므로 «이름 없음»·종료코드 ? 로 적는다(지어내지 않는다)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("brief", os.path.join(HERE, "brief.py"))
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    d = {}
    if summary_path:
        try:
            with open(summary_path, encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            d = {}
    rc = d.get("rc") if isinstance(d.get("rc"), int) and not isinstance(d.get("rc"), bool) else None
    st = row.get("status")
    verdict = b.GREEN if st == "green" else (b.RED if st == "red" else (
        b.WARN if st in ("infra", "cancelled", "timeout", "stale", "submit_error") else b.UNKNOWN))
    names = list(d.get("failed_checks") or [])
    if not names and d.get("failed_step"):
        names = [d["failed_step"]]
    line = b.brief(verdict, f"게이트기록 잡#{row.get('job')} {row.get('branch')}", rc, names,
                   d.get("raw_log_path") or manifest_file,
                   {"범위": row.get("scope"), "상태": st, "sha": (row.get("sha") or "")[:9],
                    "출처": "요약 파일" if d else "손으로 준 칸(실패 이름·종료코드 모름)"})
    return b.pick(line, gate_plain(row))          # 초록 요약이 옛 확인 문구보다 길면 옛 문구를 그대로 낸다


def gate_plain(row):
    """--brief 없이 내던 확인 문구 한 줄(옛 출력)."""
    return f"✓ [run_manifest] 게이트 #{row.get('job')} {row.get('branch')} @ {(row.get('sha') or '')[:9]} · {row.get('scope')} · {row.get('status')}"


def cmd_gate(a):
    if a.from_summary:
        if any(v is not None for v in (a.job, a.branch, a.sha, a.scope, a.status)):
            raise Refuse("--from-summary 와 --job·--branch·--sha·--scope·--status 를 같이 주지 않는다")
        row = gate_row_from_summary(a.from_summary)
    else:
        if any(v is None for v in (a.job, a.branch, a.sha, a.scope, a.status)):
            raise Refuse("--job · --branch · --sha · --scope · --status 를 다 주거나 --from-summary 하나를 준다")
        row = {"job": a.job, "branch": a.branch, "sha": a.sha, "scope": a.scope, "status": a.status}
    check_gate_row(row)
    row["at"] = now()
    update(a, lambda m: m["gates"].append(row))
    if getattr(a, "brief", False):
        print(gate_brief(row, a.from_summary, manifest_path(round_dir_of(a))), flush=True)
        return 0
    print(gate_plain(row))
    return 0


def worktrees_by_branch(orch):
    """git worktree list → {브랜치: 절대경로}. 묶음 워크트리는 0b 에서 setup_worktree.sh 가 만든다(그 전이면 비어 있다)."""
    out = git(orch, "worktree", "list", "--porcelain") or ""
    res, cur = {}, None
    for ln in out.splitlines():
        if ln.startswith("worktree "):
            cur = ln[len("worktree "):]
        elif ln.startswith("branch refs/heads/") and cur:
            res[ln[len("branch refs/heads/"):]] = real(cur)
    return res


def plan_batches_rows(plan, wts):
    if not isinstance(plan, dict) or not isinstance(plan.get("batches"), list):
        raise Refuse("plan.json 에 batches 배열이 없다(plan_batches.py 출력인가)")
    rows, seen_o, seen_b = [], set(), set()
    for i, b in enumerate(plan["batches"]):
        if not isinstance(b, dict):
            raise Refuse(f"batches[{i}] 가 객체가 아니다")
        order, branch, cases = b.get("order"), b.get("branch"), b.get("cases")
        if not (isinstance(order, int) and not isinstance(order, bool) and order >= 1) or order in seen_o:
            raise Refuse(f"batches[{i}].order 가 1 이상의 겹치지 않는 정수가 아니다({order!r})")
        if not (isinstance(branch, str) and branch) or branch in seen_b:
            raise Refuse(f"batches[{i}].branch 가 비었거나 겹친다({branch!r})")
        if not (isinstance(cases, list) and cases and all(isinstance(c, str) and c for c in cases)):
            raise Refuse(f"batches[{i}].cases 가 케이스 id 배열이 아니다")
        seen_o.add(order)
        seen_b.add(branch)
        rows.append({"order": order, "branch": branch, "worktree": wts.get(branch), "case_ids": list(cases),
                     "depends_on": [d for d in (b.get("depends_on") or []) if isinstance(d, int)],
                     "files": [f for f in (b.get("files") or []) if isinstance(f, str)]})
    return sorted(rows, key=lambda r: r["order"])


def cmd_batches(a):
    if not os.path.isabs(a.plan or "") or not os.path.isfile(a.plan):
        raise Refuse(f"--plan 은 있는 파일의 절대경로다({a.plan!r})")
    try:
        with open(a.plan, encoding="utf-8") as fh:
            plan = json.load(fh)
    except (OSError, ValueError) as exc:
        raise Refuse(f"plan.json 을 못 읽었다: {exc}")
    digest = sha256_file(a.plan)

    def fn(m):
        rows = plan_batches_rows(plan, worktrees_by_branch(m["orch_tree"]))
        m["batches"] = rows
        m["plan"] = {"path": real(a.plan), "sha256": digest}
        fn.rows = rows
        return True
    update(a, fn)
    rows = fn.rows
    found = sum(1 for r in rows if r["worktree"])
    print(f"✓ [run_manifest] 묶음 {len(rows)}개 · 워크트리 찾음 {found}/{len(rows)} · 계획 {digest[:12]}"
          + ("" if found == len(rows) else " — 워크트리를 만든 뒤 다시 부르면 채워진다"))
    return 0


def cmd_session(a):
    sid = a.session_id if a.session_id is not None else os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not sid or not SESSION_ID.match(sid):
        raise Refuse(f"세션 id 가 UUID 가 아니다({sid!r}) — --session-id 로 주거나 Claude Code 셸에서 부른다")
    if not ROLE.match(a.role or ""):
        raise Refuse(f"--role 은 영문 소문자로 시작하는 짧은 이름이다({a.role!r}, 예: orchestrator)")

    def fn(m):
        if any(s.get("role") == a.role and s.get("session_id") == sid for s in m["sessions"]):
            return False
        m["sessions"].append({"role": a.role, "session_id": sid, "at": now(),
                              "source": "arg" if a.session_id is not None else "env"})
        return True
    _m, changed = update(a, fn)
    print(f"✓ [run_manifest] 세션 {a.role} {sid[:8]}" + ("" if changed is not False else " — 이미 있다"))
    return 0


def cmd_run_id(a):
    if not RUN_ID.match(a.run_id or ""):
        raise Refuse(f"--run-id 는 run_… 이다({a.run_id!r}) — 요청 UUID(ctx_…·req_…)를 넣지 않는다")

    def fn(m):
        if m["run_id"] == a.run_id:
            return False
        if m["run_id"] is not None:
            raise Refuse(f"이미 다른 Run 이 적혀 있다({m['run_id']}) — 한 회차에 Run 하나다")
        m["run_id"] = a.run_id
        return True
    update(a, fn)
    print(f"✓ [run_manifest] Run {a.run_id}")
    return 0


def cmd_device(a):
    if bool(a.owner_batch) == bool(a.release):
        raise Refuse("--owner-batch <브랜치> 와 --release 가운데 하나만 준다")

    def fn(m):
        if m["device"] is None:
            raise Refuse("이 회차는 기기가 없다(init 에 --udid 를 안 줬다)")
        if a.owner_batch:
            branches = {b["branch"] for b in m["batches"]}
            if branches and a.owner_batch not in branches:
                raise Refuse(f"{a.owner_batch} 는 이 회차의 묶음이 아니다({', '.join(sorted(branches))})")
            cur = m["device"].get("owner_batch")
            if cur and cur != a.owner_batch:
                raise Refuse(f"기기는 지금 {cur} 가 쓰고 있다 — 한 번에 한 묶음이다(먼저 --release)")
            if cur == a.owner_batch:
                return False
            m["device"]["owner_batch"] = a.owner_batch
        else:
            if m["device"].get("owner_batch") is None:
                return False
            m["device"]["owner_batch"] = None
        return True
    update(a, fn)
    print(f"✓ [run_manifest] 기기 " + (f"→ {a.owner_batch}" if a.owner_batch else "풀었다"))
    return 0


def cmd_close(a):
    t = now()
    update(a, lambda m: m.__setitem__("ended_at", t))
    print(f"✓ [run_manifest] 회차를 닫았다 — {t}")
    return 0


def cmd_show(a):
    rd = round_dir_of(a)
    m = load(rd)
    if a.json:
        print(json.dumps(m, ensure_ascii=False, indent=1))
        return 0
    gates = m["gates"]
    by = {}
    for g in gates:
        by[g["status"]] = by.get(g["status"], 0) + 1
    print(f"회차 {rd}\n  Run {m['run_id'] or '(아직 없음)'} · 시작 {m['started_at']} · 끝 {m['ended_at'] or '(열림)'}"
          f" · base {m['base']['ref']}@{m['base']['sha'][:9]}")
    print(f"  단계 {' → '.join(s['name'] for s in m['stages']) or '(기록 없음)'}")
    print(f"  게이트 {len(gates)}회" + (" · " + " · ".join(f"{k} {v}" for k, v in sorted(by.items())) if by else ""))
    print(f"  묶음 {len(m['batches'])}개 · 세션 {len(m['sessions'])}개 · 기기 "
          + (f"{m['device']['udid']}({m['device'].get('owner_batch') or '비어 있음'})" if m["device"] else "없음"))
    return 0


# ---------------------------------------------------------------- 자기검증
def selftest():
    fails, ran = [], [0]

    def check(name, cond):
        ran[0] += 1
        if not cond:
            fails.append(name)
            print(f"   ✗ {name}")

    me = os.path.abspath(__file__)
    sb = real(tempfile.mkdtemp(prefix="run_manifest_selftest_"))
    env0 = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}

    def run(*args, env_extra=None, timeout=60):
        env = dict(env0)
        env.update(env_extra or {})
        p = subprocess.run([sys.executable, me, *args], capture_output=True, text=True, cwd=sb, env=env, timeout=timeout)
        return p.returncode, p.stdout, p.stderr

    def mf(rd):
        try:
            with open(manifest_path(rd), encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return None

    def raw(rd):
        try:
            with open(manifest_path(rd), "rb") as fh:
                return fh.read()
        except OSError:
            return b""

    try:
        orch = os.path.join(sb, "orch")
        os.makedirs(orch)
        g = lambda *a_, cwd=orch: subprocess.run(["git", "-C", cwd, *a_], capture_output=True, text=True)  # noqa: E731
        g("init", "-q", "-b", "dev")
        g("config", "user.email", "t@t")
        g("config", "user.name", "t")
        open(os.path.join(orch, "a.txt"), "w").write("a\n")
        g("add", "-A")
        g("commit", "-qm", "init")
        head = g("rev-parse", "HEAD").stdout.strip()
        wt1 = os.path.join(sb, "orch-qa-one")
        g("worktree", "add", "-q", "-b", "fix/qa-one", wt1)
        ledger = os.path.join(sb, "cases.json")
        open(ledger, "w").write('{"schema_version": 1, "cases": []}\n')
        rd = os.path.join(sb, "round")
        S1, S2 = "11111111-2222-3333-4444-555555555555", "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"

        # ── 거부 — 파일을 안 만든다
        for name, args in (("상대경로 --round-dir", ["--round-dir", "round"]),
                           ("빈 --round-dir", ["--round-dir", ""]),
                           ("없는 원장", ["--round-dir", rd, "--ledger", os.path.join(sb, "nope.json")]),
                           ("틀린 Run id(요청 UUID)", ["--round-dir", rd, "--run-id", "ctx_abc"]),
                           ("없는 base-ref", ["--round-dir", rd, "--base-ref", "origin/nope"]),
                           ("UUID 아닌 세션 id", ["--round-dir", rd, "--session-id", "abc"]),
                           ("git 맨 위가 아닌 오케스트레이터 트리", ["--round-dir", rd, "--orch-tree", sb])):
            base = {"--round-dir": rd, "--orch-tree": orch, "--ledger": ledger, "--base-ref": "dev"}
            for i in range(0, len(args), 2):
                base[args[i]] = args[i + 1]
            argv = ["init"] + [x for kv in base.items() for x in kv]
            rc, out, err = run(*argv)
            check(f"init: {name} 를 받았다", rc == 1 and not os.path.exists(manifest_path(rd)))

        # ── init
        rc, out, err = run("init", "--round-dir", rd, "--orch-tree", orch, "--ledger", ledger, "--base-ref", "dev",
                           "--udid", "SIM-1", env_extra={"CLAUDE_CODE_SESSION_ID": S1})
        m = mf(rd) or {}
        check("init: 만들지 못했다", rc == 0 and bool(m))
        keys = {"schema_version", "run_id", "round_dir", "orch_tree", "ledger", "base", "device", "started_at", "ended_at",
                "sessions", "stages", "gates", "batches", "plan"}
        check("init: 공유 형식의 키가 정확히 그 집합이 아니다", set(m) == keys)
        check("init: 원장 시작 해시가 원장 파일과 다르다", (m.get("ledger") or {}).get("sha256_at_start") == sha256_file(ledger))
        check("init: base 가 그 트리의 dev 커밋이 아니다", m.get("base") == {"ref": "dev", "sha": head})
        check("init: 기기가 {udid, owner_batch: null} 가 아니다", m.get("device") == {"udid": "SIM-1", "owner_batch": None})
        check("init: 오케스트레이터 세션을 환경변수에서 안 적었다",
              [(s["role"], s["session_id"], s["source"]) for s in m.get("sessions", [])] == [("orchestrator", S1, "env")])
        check("init: 시작 시각이 UTC ISO8601 이 아니다 · 끝이 null 이 아니다", _is_ts(m.get("started_at")) and m.get("ended_at") is None)
        check("init: run_id·plan 이 null 이 아니다", m.get("run_id") is None and m.get("plan") is None)
        check("init: 형식 검사가 방금 쓴 파일을 거부한다", manifest_problems(m, rd) == [])
        before = raw(rd)
        rc, out, err = run("init", "--round-dir", rd, "--orch-tree", orch, "--ledger", ledger, "--base-ref", "dev")
        check("init: 이미 있는 매니페스트를 덮었다", rc == 1 and raw(rd) == before)
        rd2 = os.path.join(sb, "round2")
        rc, out, err = run("init", "--round-dir", rd2, "--orch-tree", orch, "--ledger", ledger, "--base-ref", "dev")
        m2 = mf(rd2) or {}
        check("init: 기기·세션 없이 시작하면 device null · sessions [] 가 아니다",
              rc == 0 and m2.get("device") is None and m2.get("sessions") == [])

        # ── stage
        rc, out, err = run("stage", "--round-dir", rd, "--name", "0")
        rc2, out2, err2 = run("stage", "--round-dir", rd, "--name", "0")
        rc3, out3, err3 = run("stage", "--round-dir", rd, "--name", "0a")
        names = [s["name"] for s in (mf(rd) or {}).get("stages", [])]
        check("stage: 단계를 못 적었다 · 같은 단계를 연달아 두 번 적었다", rc == rc2 == rc3 == 0 and names == ["0", "0a"])
        check("stage: 단계가 바뀌면 출력에 /compact 안내가 정확히 한 줄 있다(문구 고정)",
              out.count(COMPACT_HINT) == 1 and out3.count(COMPACT_HINT) == 1
              and COMPACT_HINT == "결정은 decide 로 적었는지 확인한 뒤 지금 /compact 를 치면 좋습니다")
        check("stage: ★ 같은 단계를 또 적은 호출(기록 안 함)에는 안내가 없다", COMPACT_HINT not in out2)
        before = raw(rd)
        rc, out, err = run("stage", "--round-dir", rd, "--name", "0A")
        check("stage: 모르는 단계 이름(오타)을 받았다", rc == 1 and raw(rd) == before)
        rc, out, err = run("stage", "--round-dir", rd, "--name", "0")
        check("stage: 앞서 지난 단계로 돌아가는 것(재진입)을 막았다",
              rc == 0 and [s["name"] for s in mf(rd)["stages"]] == ["0", "0a", "0"])

        # ── gate
        rc, out, err = run("gate", "--round-dir", rd, "--job", "2124", "--branch", "fix/qa-one", "--sha", head,
                           "--scope", "full", "--status", "green")
        gl = (mf(rd) or {}).get("gates", [])
        check("gate: 게이트 행을 못 적었다", rc == 0 and len(gl) == 1 and gl[0]["job"] == 2124 and gl[0]["status"] == "green"
              and _is_ts(gl[0].get("at")))
        before = raw(rd)
        for name, extra in (("모르는 status", ["--status", "passed"]), ("모르는 scope", ["--scope", "full2"]),
                            ("16진수 아닌 sha", ["--sha", "zzz"]), ("0 번 잡", ["--job", "0"])):
            base = {"--job": "2125", "--branch": "fix/qa-one", "--sha": head, "--scope": "full", "--status": "red"}
            for i in range(0, len(extra), 2):
                base[extra[i]] = extra[i + 1]
            rc, out, err = run("gate", "--round-dir", rd, *[x for kv in base.items() for x in kv])
            check(f"gate: {name} 를 받았다", rc == 1 and raw(rd) == before)
        rc, out, err = run("gate", "--round-dir", rd, "--job", "2125")
        check("gate: 칸을 빠뜨린 행을 받았다", rc == 1 and raw(rd) == before)
        summ = os.path.join(wt1, "build", "gate-summary.json")
        os.makedirs(os.path.dirname(summ))
        with open(summ, "w", encoding="utf-8") as fh:
            json.dump({"status": "stale", "failure_type": "head_moved", "job_id": 2126, "branch": "fix/qa-one",
                       "source_sha": head, "head_at_start": head, "scope": "full", "log_sha256": "0" * 64,
                       "finished_at": "2026-10-17T00:00:00Z"}, fh)
        rc, out, err = run("gate", "--round-dir", rd, "--from-summary", summ)
        gl = (mf(rd) or {}).get("gates", [])
        check("gate --from-summary: 요약에서 행을 못 옮겼다",
              rc == 0 and len(gl) == 2 and gl[1]["job"] == 2126 and gl[1]["status"] == "stale"
              and gl[1]["failure_type"] == "head_moved" and gl[1]["summary_path"] == real(summ))
        with open(summ, "w", encoding="utf-8") as fh:
            json.dump({"status": "unknown", "failure_type": "running", "branch": "fix/qa-one", "scope": "full"}, fh)
        before = raw(rd)
        rc, out, err = run("gate", "--round-dir", rd, "--from-summary", summ)
        check("gate --from-summary: «도는 중» 요약을 결과로 받았다", rc == 1 and raw(rd) == before)
        with open(summ, "w", encoding="utf-8") as fh:
            json.dump({"status": "submit_error", "failure_type": "no_job", "job_id": None, "branch": "fix/qa-one",
                       "source_sha": None, "head_at_start": head, "scope": "full"}, fh)
        rc, out, err = run("gate", "--round-dir", rd, "--from-summary", summ)
        check("gate --from-summary: 잡이 안 생긴 제출 실패를 못 적었다(재제출 횟수를 세야 한다)",
              rc == 0 and mf(rd)["gates"][-1]["job"] is None and mf(rd)["gates"][-1]["status"] == "submit_error")
        rc, out, err = run("gate", "--round-dir", rd, "--from-summary", summ, "--job", "1")
        check("gate: --from-summary 와 칸 인자를 같이 받았다", rc == 1)

        # ── gate --brief — 기본 출력은 그대로, 요약 줄은 600자 이하·초록은 초록일 때만
        rdb = os.path.join(sb, "round-brief")           # 위 기록의 «게이트 3회» 를 흔들지 않게 따로 연다
        run("init", "--round-dir", rdb, "--orch-tree", orch, "--ledger", ledger, "--base-ref", "dev")
        rawlog = os.path.join(wt1, "build", "gate.log")
        with open(rawlog, "w", encoding="utf-8") as fh:
            fh.write("로그\n")
        for case, body, want in (
                ("green", {"status": "green", "failure_type": None, "job_id": 3001, "rc": 0, "failed_checks": []}, ("요약 초록", "종료코드=0")),
                ("red", {"status": "red", "failure_type": "check_failed", "job_id": 3002, "rc": 1,
                         "failed_checks": ["test/a_test.dart", "analyze"]},
                 ("요약 빨강", "종료코드=1", "test/a_test.dart", "analyze")),
                ("red 인데 이름이 없다", {"status": "red", "failure_type": "check_failed", "job_id": 3003, "rc": 1, "failed_checks": []},
                 ("요약 빨강", "이름 없음")),
                ("infra", {"status": "infra", "failure_type": "infra_exit_code", "job_id": 3004, "rc": 5, "failed_checks": []},
                 ("요약 주의", "종료코드=5"))):
            with open(summ, "w", encoding="utf-8") as fh:
                json.dump(dict({"branch": "fix/qa-one", "source_sha": head, "head_at_start": head, "scope": "full",
                                "raw_log_path": rawlog, "log_sha256": "0" * 64, "finished_at": "2026-10-17T00:00:00Z"}, **body), fh)
            rc, out, err = run("gate", "--round-dir", rdb, "--from-summary", summ, "--brief")
            ls = [x for x in out.splitlines() if x.strip()]
            if case == "green":
                # 초록 요약(189자)이 옛 확인 문구보다 길면 옛 문구를 그대로 낸다 — 요약이 원문보다 길지 않다
                plain = f"✓ [run_manifest] 게이트 #3001 fix/qa-one @ {head[:9]} · full · green"
                check("gate --brief(green): ★ 초록은 요약이 옛 확인 문구보다 길어서 옛 문구를 그대로 낸다(한 줄)",
                      rc == 0 and len(ls) == 1 and ls[0] == plain and len(ls[0]) <= 600)
                continue
            check(f"gate --brief({case}): 한 줄이고 600자 이하이며 {' · '.join(want)} 가 든다",
                  rc == 0 and len(ls) == 1 and len(ls[0]) <= 600 and all(w in ls[0] for w in want))
            check(f"gate --brief({case}): 원본 로그 경로가 든다", bool(ls) and f"로그={rawlog}" in ls[0])
        _row = {"job": 3020, "branch": "fix/qa-one", "sha": head, "scope": "full", "status": "red"}
        _gl = gate_brief(_row, None, "/m/run-manifest.json")
        check("gate --brief: ★ 빨강은 옛 확인 문구가 더 짧아도 요약을 낸다(실패 이름·종료코드 칸을 잃지 않는다)",
              _gl.startswith("요약 빨강") and len(gate_plain(_row)) < len(_gl))
        rc, out, err = run("gate", "--round-dir", rdb, "--job", "3010", "--branch", "fix/qa-one", "--sha", head,
                           "--scope", "full", "--status", "red", "--brief")
        check("gate --brief: 손으로 준 빨강은 이름을 지어내지 않고 «이름 없음» · 종료코드 ? 로 적는다",
              rc == 0 and out.startswith("요약 빨강") and "이름 없음" in out and "종료코드=?" in out)
        rc, out, err = run("gate", "--round-dir", rdb, "--job", "3011", "--branch", "fix/qa-one", "--sha", head,
                           "--scope", "full", "--status", "green", "--brief")
        check("gate --brief: ★ 손으로 준 초록은 종료코드를 모르므로 초록이라 하지 않는다(빨강으로 낸다)",
              rc == 0 and out.startswith("요약 빨강") and "종료코드=?" in out)
        rc, out, err = run("gate", "--round-dir", rdb, "--job", "3012", "--branch", "fix/qa-one", "--sha", "zzz",
                           "--scope", "full", "--status", "green", "--brief")
        check("gate --brief: 거부는 요약 줄을 내지 않고 1 이다", rc == 1 and not out.startswith("요약 "))
        rc, out, err = run("gate", "--round-dir", rdb, "--job", "3013", "--branch", "fix/qa-one", "--sha", head,
                           "--scope", "full", "--status", "green")
        check("gate: --brief 가 없으면 예전 확인 문구다", rc == 0 and out.startswith("✓ [run_manifest] 게이트 #3013"))
        # ── 세션 묶음(F1) — 회차를 쓰는 명령은 이 세션을 그 회차에 묶고, 읽기 전용 show 는 묶지 않는다
        sdir_ = os.path.join(sb, "bind-sessions")
        sid_ = "99999999-aaaa-bbbb-cccc-000000000009"
        bx = {"CLAUDE_CODE_SESSION_ID": sid_, "DECISIONS_SESSION_DIR": sdir_}
        bound_file = os.path.join(sdir_, f"{sid_}.json")
        rc, out, err = run("show", "--round-dir", rdb, env_extra=bx)
        check("묶음: 읽기 전용 show 는 세션을 묶지 않는다", rc == 0 and not os.path.exists(bound_file))
        rc, out, err = run("stage", "--round-dir", rdb, "--name", "3", env_extra=bx)
        try:
            bound_ = [x["round_dir"] for x in json.load(open(bound_file, encoding="utf-8"))["rounds"]]
        except (OSError, ValueError, KeyError):
            bound_ = []
        check("묶음: ★ stage 를 치면 이 세션이 그 회차 폴더에 묶인다(CLAUDE_CODE_SESSION_ID)", rc == 0 and bound_ == [os.path.realpath(rdb)])
        rc, out, err = run("stage", "--round-dir", rdb, "--name", "3", env_extra={"DECISIONS_SESSION_DIR": sdir_})
        check("묶음: 세션 id 가 없어도 명령은 그대로 돈다(묶기는 부가 기능)", rc == 0)
        os.remove(bound_file)
        rc, out, err = run("gate", "--round-dir", rdb, "--job", "3014", "--branch", "fix/qa-one", "--sha", head,
                           "--scope", "full", "--status", "green", env_extra=bx)
        check("묶음: ★ 약한 명령 gate 는 세션을 묶지 않는다(분석·검증 세션도 부르는 명령이다)", rc == 0 and not os.path.exists(bound_file))

        # ── batches
        plan = os.path.join(rd, "plan.json")
        with open(plan, "w", encoding="utf-8") as fh:
            json.dump({"generated_at": "2026-10-17T09:00:00+09:00",
                       "batches": [{"order": 2, "branch": "fix/qa-two", "cases": ["c2"], "files": ["lib/b.dart"],
                                    "depends_on": [1], "oracle": "test"},
                                   {"order": 1, "branch": "fix/qa-one", "cases": ["c1", "c3"], "files": ["lib/a.dart"],
                                    "depends_on": [], "oracle": "device"}], "unbatched": []}, fh)
        rc, out, err = run("batches", "--round-dir", rd, "--plan", plan)
        m = mf(rd) or {}
        bl = m.get("batches", [])
        check("batches: 묶음을 order 순으로 못 옮겼다", rc == 0 and [b["order"] for b in bl] == [1, 2])
        check("batches: case_ids·files·depends_on 을 못 옮겼다",
              bl and bl[0]["case_ids"] == ["c1", "c3"] and bl[0]["files"] == ["lib/a.dart"] and bl[1]["depends_on"] == [1])
        check("batches: 있는 워크트리를 git 에서 못 찾았다 · 없는 것을 지어냈다",
              bl and bl[0]["worktree"] == real(wt1) and bl[1]["worktree"] is None)
        check("batches: 계획 해시를 안 적었다", m.get("plan") == {"path": real(plan), "sha256": sha256_file(plan)})
        wt2 = os.path.join(sb, "orch-qa-two")
        g("worktree", "add", "-q", "-b", "fix/qa-two", wt2)
        rc, out, err = run("batches", "--round-dir", rd, "--plan", plan)
        check("batches: 다시 부르면 새로 생긴 워크트리를 채우지 않는다", rc == 0 and mf(rd)["batches"][1]["worktree"] == real(wt2))
        bad = os.path.join(rd, "bad-plan.json")
        for name, body in (("order 가 겹친다", [{"order": 1, "branch": "a", "cases": ["x"]}, {"order": 1, "branch": "b", "cases": ["y"]}]),
                           ("브랜치가 겹친다", [{"order": 1, "branch": "a", "cases": ["x"]}, {"order": 2, "branch": "a", "cases": ["y"]}]),
                           ("케이스가 비었다", [{"order": 1, "branch": "a", "cases": []}])):
            with open(bad, "w", encoding="utf-8") as fh:
                json.dump({"batches": body}, fh)
            before = raw(rd)
            rc, out, err = run("batches", "--round-dir", rd, "--plan", bad)
            check(f"batches: {name} 계획을 받았다", rc == 1 and raw(rd) == before)

        # ── session · run-id · device
        rc, out, err = run("session", "--round-dir", rd, "--role", "worker", "--session-id", S2)
        rc2, out2, err2 = run("session", "--round-dir", rd, "--role", "worker", "--session-id", S2)
        ss = [(s["role"], s["session_id"]) for s in mf(rd)["sessions"]]
        check("session: 세션을 못 적었다 · 같은 세션을 두 번 적었다", rc == rc2 == 0 and ss == [("orchestrator", S1), ("worker", S2)])
        before = raw(rd)
        rc, out, err = run("session", "--round-dir", rd, "--role", "worker")
        check("session: 세션 id 없이(환경변수도 없이) 적었다", rc == 1 and raw(rd) == before)
        rc, out, err = run("session", "--round-dir", rd, "--role", "Bad Role", "--session-id", S2)
        check("session: 틀린 역할 이름을 받았다", rc == 1 and raw(rd) == before)
        rc, out, err = run("run-id", "--round-dir", rd, "--run-id", "run_abc123")
        rc2, out2, err2 = run("run-id", "--round-dir", rd, "--run-id", "run_abc123")
        check("run-id: Run 을 못 붙였다 · 같은 값에 실패했다", rc == rc2 == 0 and mf(rd)["run_id"] == "run_abc123")
        # 이어서 열린 지휘 세션 — 오케스트레이터 명령을 새 id 가 부르면 오케스트레이터로 더하고, 한 번만 더하고, 다른 명령은 더하지 않는다
        S5, S6 = "55555555-6666-7777-8888-999999999999", "66666666-7777-8888-9999-aaaaaaaaaaaa"
        rc, out, err = run("run-id", "--round-dir", rd, "--run-id", "run_abc123", env_extra={"CLAUDE_CODE_SESSION_ID": S5})
        rc2, out2, err2 = run("run-id", "--round-dir", rd, "--run-id", "run_abc123", env_extra={"CLAUDE_CODE_SESSION_ID": S5})
        orch_rows = [s for s in mf(rd)["sessions"] if s["role"] == "orchestrator"]
        check("이어서 열린 지휘 세션(할 일 없는 명령)을 오케스트레이터로 안 더했다 · 두 번 더했다",
              rc == rc2 == 0 and [(s["session_id"], s.get("source")) for s in orch_rows] == [(S1, "env"), (S5, "env-continued")])
        sess_before = mf(rd)["sessions"]
        rc, out, err = run("gate", "--round-dir", rd, "--job", "2199", "--branch", "fix/qa-one", "--sha", head,
                           "--scope", "full", "--status", "green", env_extra={"CLAUDE_CODE_SESSION_ID": S6})
        check("분석 세션도 부르는 gate 를 부른 세션을 오케스트레이터로 더했다", rc == 0 and mf(rd)["sessions"] == sess_before)
        before = raw(rd)
        rc, out, err = run("run-id", "--round-dir", rd, "--run-id", "run_abc123", env_extra={"CLAUDE_CODE_SESSION_ID": "abc"})
        check("UUID 가 아닌 세션 id 를 오케스트레이터로 더했다", rc == 0 and raw(rd) == before)
        before = raw(rd)
        rc, out, err = run("run-id", "--round-dir", rd, "--run-id", "run_other")
        check("run-id: 다른 Run 으로 갈아 끼웠다", rc == 1 and raw(rd) == before)
        rc, out, err = run("device", "--round-dir", rd, "--owner-batch", "fix/qa-one")
        check("device: 기기 소유 묶음을 못 적었다", rc == 0 and mf(rd)["device"]["owner_batch"] == "fix/qa-one")
        before = raw(rd)
        rc, out, err = run("device", "--round-dir", rd, "--owner-batch", "fix/qa-two")
        check("device: 다른 묶음이 쓰는 기기를 넘겨받았다(한 번에 한 묶음)", rc == 1 and raw(rd) == before)
        rc, out, err = run("device", "--round-dir", rd, "--owner-batch", "fix/qa-nope")
        check("device: 회차에 없는 묶음을 받았다", rc == 1 and raw(rd) == before)
        rc, out, err = run("device", "--round-dir", rd, "--release")
        check("device: 기기를 못 풀었다", rc == 0 and mf(rd)["device"]["owner_batch"] is None)
        rc, out, err = run("device", "--round-dir", rd2, "--owner-batch", "fix/qa-one")
        check("device: 기기 없는 회차에 소유를 적었다", rc == 1)

        # ── 잠금 — 남이 잡고 있으면 기다리고(L1), 기다린 뒤 **잠금 안에서** 읽는다(L2: 잠근 동안 바뀐 것을 잃지 않는다)
        # 홀더도 **이 파일의 locked()** 로 잡는다 — 생 flock 으로 잡으면 코드가 공유 잠금으로 바뀌어도 시험이 못 본다
        hold_src = ("import importlib.util,sys,time\n"
                    f"sp=importlib.util.spec_from_file_location('rm',{me!r})\n"
                    "rm=importlib.util.module_from_spec(sp);sp.loader.exec_module(rm)\n"
                    f"cm=rm.locked({rd!r})\ncm.__enter__()\nprint('held',flush=True)\n")
        holder = subprocess.Popen([sys.executable, "-c", hold_src + "sys.stdin.readline()\n"],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        holder.stdout.readline()
        S3 = "33333333-2222-3333-4444-555555555555"
        S4 = "44444444-2222-3333-4444-555555555555"
        env = dict(env0)
        waiter = subprocess.Popen([sys.executable, me, "session", "--round-dir", rd, "--role", "verifier", "--session-id", S3],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env, cwd=sb)
        time.sleep(1.0)
        blocked = waiter.poll() is None
        m = mf(rd)
        m["sessions"].append({"role": "verifier", "session_id": S4, "at": now(), "source": "arg"})
        save(rd, m)                                   # 잠근 쪽이 그사이 쓴 것(직접 저장 — 잠금은 holder 가 쥐고 있다)
        holder.stdin.write("\n")
        holder.stdin.flush()
        holder.wait(timeout=10)
        waiter.communicate(timeout=30)
        ids = [s["session_id"] for s in mf(rd)["sessions"]]
        check("잠금 L1: 남이 잠근 동안 기다리지 않고 썼다", blocked)
        check("잠금 L2: 잠근 동안 바뀐 행을 잃었다(잠금 밖에서 읽었다)", waiter.returncode == 0 and S3 in ids and S4 in ids)
        # 동시에 여럿 — 열 개가 다 남는다
        procs = []
        for i in range(10):
            sid = f"{i:08d}-0000-0000-0000-000000000000"
            procs.append(subprocess.Popen([sys.executable, me, "session", "--round-dir", rd, "--role", "verifier",
                                           "--session-id", sid], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                          env=env, cwd=sb))
        rcs = [p.wait(timeout=60) for p in procs]
        ids = {s["session_id"] for s in mf(rd)["sessions"]}
        check("동시 쓰기: 열 개 가운데 잃은 행이 있다", all(r == 0 for r in rcs)
              and all(f"{i:08d}-0000-0000-0000-000000000000" in ids for i in range(10)))
        # 잠금을 쥔 채 죽었다(kill -9) — 커널이 풀어서 다음 쓰기가 막히지 않는다
        holder = subprocess.Popen([sys.executable, "-c", hold_src + "time.sleep(120)\n"],
                                  stdout=subprocess.PIPE, text=True)
        holder.stdout.readline()
        os.kill(holder.pid, signal.SIGKILL)
        holder.wait(timeout=10)
        rc, out, err = run("stage", "--round-dir", rd, "--name", "1", timeout=20)
        check("죽은 프로세스의 잠금에 막혔다", rc == 0 and mf(rd)["stages"][-1]["name"] == "1")
        # 쓰다 만 임시 파일이 남아도 읽기·쓰기가 성하다 · 성공한 쓰기는 임시 파일을 안 남긴다
        stray = os.path.join(rd, ".run-manifest.crash.tmp")
        open(stray, "w").write('{"반쯤')
        rc, out, err = run("stage", "--round-dir", rd, "--name", "2")
        left = [f for f in os.listdir(rd) if f.endswith(".tmp") and f != os.path.basename(stray)]
        check("쓰다 만 임시 파일 때문에 쓰기가 깨졌다", rc == 0 and mf(rd)["stages"][-1]["name"] == "2")
        check("성공한 쓰기가 임시 파일을 남겼다", left == [])
        os.remove(stray)
        # 쓰는 도중 실패(디스크 가득 흉내) — 원본은 그대로이고 임시 파일도 안 남는다(제자리 쓰기면 반쪽 파일이 남는다)
        before = raw(rd)
        orig_dump = json.dump

        def _half(obj, fh, **kw):
            fh.write('{"half": ')
            raise OSError("디스크 가득(흉내)")
        json.dump = _half
        try:
            save(rd, json.loads(before))
            wrote = True
        except OSError:
            wrote = False
        finally:
            json.dump = orig_dump
        check("쓰는 도중 실패했는데 원본이 바뀌었다(원자적 교체가 아니다)",
              not wrote and raw(rd) == before and not [f for f in os.listdir(rd) if f.endswith(".tmp")])

        # ── 깨진 매니페스트 · 다른 폴더의 매니페스트에는 쓰지 않는다
        good = raw(rd)
        with open(manifest_path(rd), "wb") as fh:
            fh.write(good[: len(good) // 2])
        rc, out, err = run("stage", "--round-dir", rd, "--name", "3")
        check("깨진 매니페스트에 덮어썼다", rc == 1 and raw(rd) == good[: len(good) // 2])
        with open(manifest_path(rd), "wb") as fh:
            fh.write(good)
        rd3 = os.path.join(sb, "round3")
        os.makedirs(rd3)
        shutil.copyfile(manifest_path(rd), manifest_path(rd3))
        rc, out, err = run("stage", "--round-dir", rd3, "--name", "3")
        check("다른 회차 폴더에서 복사해 온 매니페스트에 이어 썼다", rc == 1 and raw(rd3) == good)
        m = json.loads(good)
        del m["gates"]
        check("형식 검사가 키 빠진 매니페스트를 받았다", manifest_problems(m, rd) != [])
        m = json.loads(good)
        m["stages"].append({"name": "9", "at": now()})
        check("형식 검사가 모르는 단계를 받았다", manifest_problems(m, rd) != [])

        # ── close · show
        rc, out, err = run("show", "--round-dir", rd, "--json")
        check("show --json 이 파일과 다르다", rc == 0 and json.loads(out) == json.loads(good))
        rc, out, err = run("show", "--round-dir", rd)
        check("show 가 단계·게이트 요약을 안 냈다", rc == 0 and "0 → 0a → 0 → 1 → 2" in out and "게이트 4회" in out)   # 넷째는 이어진 지휘 세션 시험의 gate
        rc, out, err = run("close", "--round-dir", rd)
        ended = (mf(rd) or {}).get("ended_at")
        check("close: 끝 시각을 못 적었다", rc == 0 and _is_ts(ended))
        before = raw(rd)
        rc, out, err = run("close", "--round-dir", rd)
        check("close: 닫힌 회차를 다시 닫아 끝 시각을 옮겼다", rc == 1 and raw(rd) == before)
        rc, out, err = run("stage", "--round-dir", rd, "--name", "6")
        check("닫힌 회차에 단계를 붙였다(계측 창 밖)", rc == 1 and raw(rd) == before)
        rc, out, err = run("show", "--round-dir", rd)
        check("닫힌 회차를 못 보여 줬다", rc == 0 and "끝 " + ended in out)

        # ── gate_batch.py 의 status 집합과 한 벌이다
        try:
            body = open(os.path.join(HERE, "gate_batch.py"), encoding="utf-8").read()
            mm = re.search(r'^STATUSES = \(([^)]*)\)', body, re.M)
            gb = tuple(x.strip().strip('"') for x in mm.group(1).split(",") if x.strip()) if mm else None
        except OSError:
            gb = None
        check(f"게이트 status 집합이 gate_batch.py 의 STATUSES 와 다르다({gb})", gb == GATE_STATUSES)
    finally:
        subprocess.run(["git", "-C", os.path.join(sb, "orch"), "worktree", "prune"], capture_output=True)
        shutil.rmtree(sb, ignore_errors=True)

    need = SELFTEST_MIN
    if ran[0] < need:
        fails.append(f"검사가 {ran[0]}건만 돌았다 — 최소 {need}건")
        print(f"   ✗ {fails[-1]}")
    print(f"[run_manifest] selftest {'FAIL' if fails else 'PASS'} ({len(fails)} 실패 · {ran[0]}건 돎, 최소 {need})")
    return 1 if fails else 0


SELFTEST_MIN = 88   # 현재 실제 건수. 느슨하게 두면 검사 여럿이 사라져도 통과한다(올리기만 한다)


# 세션을 회차에 묶는 명령 — 오케스트레이터만 부르는 «강한» 명령뿐이다. gate·show 는 분석·검증 세션도 부르므로 묶지 않는다(묶으면 그 세션이
# 압축될 때 남의 회차 결정이 들어간다). status_board.py 의 STRONG_SUBS["run_manifest.py"] 와 같아야 하고 decisions.py --selftest 가 대조한다.
_BIND_CMDS = {"init", "stage", "batches", "session", "run-id", "device", "close"}


def _bind_session(a):
    """이 세션을 회차 폴더에 묶는다(압축 뒤 훅이 묶음 파일로 회차를 찾는다). 강한 명령만 묶는다. 실패는 조용히 넘기고 부른 명령을 막지 않는다."""
    try:
        if a.cmd not in _BIND_CMDS or not getattr(a, "round_dir", None):
            return
        import importlib.util
        spec = importlib.util.spec_from_file_location("decisions_for_run_manifest", os.path.join(HERE, "..", "..", "..", "..", "scripts", "decisions.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.bind_session(a.round_dir)
    except BaseException:                       # noqa: BLE001
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(prog="run_manifest", description="qa-batch 회차 매니페스트(run-manifest.json)")
    ap.add_argument("--selftest", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("init")
    p.add_argument("--round-dir", required=True)
    p.add_argument("--orch-tree", required=True)
    p.add_argument("--ledger", required=True)
    p.add_argument("--base-ref", required=True)
    p.add_argument("--run-id")
    p.add_argument("--udid")
    p.add_argument("--session-id")
    p = sub.add_parser("stage")
    p.add_argument("--round-dir", required=True)
    p.add_argument("--name", required=True)
    p = sub.add_parser("gate")
    p.add_argument("--round-dir", required=True)
    p.add_argument("--job", type=int)
    p.add_argument("--branch")
    p.add_argument("--sha")
    p.add_argument("--scope")
    p.add_argument("--status")
    p.add_argument("--from-summary")
    p.add_argument("--brief", action="store_true",
                   help="확인 문구 대신 «요약 …» 한 줄(600자 이하)을 낸다 — 실패 이름·종료코드·원본 로그 경로가 든다")
    p = sub.add_parser("batches")
    p.add_argument("--round-dir", required=True)
    p.add_argument("--plan", required=True)
    p = sub.add_parser("session")
    p.add_argument("--round-dir", required=True)
    p.add_argument("--role", required=True)
    p.add_argument("--session-id")
    p = sub.add_parser("run-id")
    p.add_argument("--round-dir", required=True)
    p.add_argument("--run-id", required=True)
    p = sub.add_parser("device")
    p.add_argument("--round-dir", required=True)
    p.add_argument("--owner-batch")
    p.add_argument("--release", action="store_true")
    p = sub.add_parser("close")
    p.add_argument("--round-dir", required=True)
    p = sub.add_parser("show")
    p.add_argument("--round-dir", required=True)
    p.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.cmd:
        ap.error("하위 명령이 필요하다 (자기검증은 --selftest)")
    fn = {"init": cmd_init, "stage": cmd_stage, "gate": cmd_gate, "batches": cmd_batches, "session": cmd_session,
          "run-id": cmd_run_id, "device": cmd_device, "close": cmd_close, "show": cmd_show}[a.cmd]
    try:
        return fn(a)
    except Refuse as exc:
        print(f"⛔ [run_manifest] {exc}", file=sys.stderr)
        return 1
    finally:
        _bind_session(a)


if __name__ == "__main__":
    sys.exit(main())
