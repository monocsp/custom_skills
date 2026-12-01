#!/usr/bin/env python3
"""gate_batch — 묶음 워크트리의 게이트를 «그 트리에서» 돌리고, 그 잡 번호를 «그 트리의 기록에서» 읽는다.

왜 스크립트인가. SKILL.md §4(지금은 `references/gate-and-verification.md` «4) 게이트»)는 오케스트레이터에게 이 순서를 손으로 치게 했다:

    WT="$(wt '<묶음 워크트리>')" || exit 1
    ( cd "$WT" && mkdir -p build && scripts/remote_ci.sh 2>&1 | tee build/gate.log )
    git -C "$WT" rev-parse --git-dir | xargs -I{} cat {}/rcm-last-job

세 줄 모두 사고가 난 자리다(경위는 `references/incidents.md`):

  · `$WT` 는 Bash 호출을 건너면 비어 있고, `cd ""` 는 bash·zsh 모두 **성공하는 no-op** 이다. 게이트가
    오케스트레이터 트리에서 18분 돌았고, 그 로그로 `set-gate GREEN` 을 찍으면 검사하지 않은 코드에
    초록 봉인이 박힌다(2026-09-20 적대 감사 H2).
  · 새 워크트리엔 `build/` 가 없다(gitignore). `mkdir -p` 를 빼면 tee 가 로그를 못 남기는데 게이트
    출력은 화면으로 계속 나가서, 18분을 다 태운 뒤에야 `set-gate` 가 «로그가 없다» 로 거부한다(run C).
  · 큐 화면으로 «내 잡» 을 알아보면 안 된다 — 요청자 라벨을 이 기계의 모든 세션이 같이 쓴다. 라우터가
    남의 잡을 자기 것으로 세 번 오인했다(2026-09-20). 번호는 그 워크트리의 git 디렉토리에만 있다.
  · 그런데 `rcm-last-job` 은 범위를 적지 않는다(`<잡> <브랜치> <sha>` 세 칸). `--fast`·`--test` 도 같은 자리를
    지금 HEAD 로 덮어서, 게이트 뒤에 `--test` 를 한 번 치면 그 번호가 게이트 잡처럼 보인다(1라운드 격리 시험 D1).

그래서 이 스크립트는 셸에서 `cd` 하지 않는다. 경로를 검증한 뒤 그 경로를 작업 디렉토리로 게이트를
부르고, 출력을 화면과 `build/gate.log` 에 같이 쓰고(`set -o pipefail` 과 같게 게이트의 종료코드를 그대로
돌려준다), 이번 실행이 남긴 잡 번호만 읽는다. 그 번호는 git 디렉토리의 **자기 기록**(`qa-batch-gate-job`,
넷째 칸 `full`)에 따로 적고, `last-job` 은 그 기록만 믿는다. 범위 칸이 없는 세 칸 기록은 full 로 보지 않는다.

  사용:
    gate_batch.py run      --worktree <묶음 워크트리 절대경로> [--no-wait] [--log build/gate.log] [--mutation auto|force]
                           # --mutation: mutation testing 모드(doc 40 PR-1b). 기본 auto 는 remote_ci.sh 에 아무것도 안 붙이고,
                           #   force 만 `--mutation force` 로 넘긴다. 전체 게이트라 skip 은 받지 않는다(argparse 가 rc 2 로 거부)
    gate_batch.py run      --kind dev --round <회차 명세 절대경로> --bundle B0 --worktree <그 묶음 워크트리> [...]
                           # develop-batch: 회차 트리의 round.py gate-check 가 «결과·로컬·원격 HEAD 일치» 를 확인한 뒤에만
                           #   게이트를 부르고, 끝난 뒤 다시 대조한다. qa_case.py 판 대조는 하지 않는다(진행판은 회차 트리만 쓴다)
    gate_batch.py last-job --worktree <묶음 워크트리 절대경로> [--allow-stale] [--any-scope]
    gate_batch.py summary  --worktree <묶음 워크트리 절대경로>
    gate_batch.py --selftest

  exit(run):      remote_ci.sh 의 종료코드 그대로(0 통과 · 1 게이트 빨강 · 2 못 돌렸다) · 검증에서
                  거부하면 게이트를 안 부르고 1 이다. **3** = 경로는 맞는데 그 트리에 remote_ci.sh 가 없다.
                  qa 갈래는 0 을 받아도 게이트 뒤 대조(시작 HEAD = 끝 HEAD = 서버가 검사한 sha, 잡 기록 = 이번
                  실행의 잡, 서버 상태 succeeded)가 어긋나면 1 이다 — 실패를 성공으로 바꾸는 방향은 없다.
  exit(last-job): 0 번호를 냈다 · 1 자기 기록이 없거나 이 트리의 지금 HEAD·full 것이 아니다(초록으로 확인되지 않은 run 의
                  표지면 그렇다고 말한다 — 그 잡 번호는 build/gate-summary.json 의 job_id 다)
  exit(summary):  0 요약이 원본 로그와 맞는다(초록이면 지금 HEAD 의 것이다) · 1 어긋났거나 없다
  stdout(last-job): 잡 번호 한 줄 — 설명은 stderr 다. `--any-scope` 면 범위를 모르는 `rcm-last-job` 을 읽는다
                    (취소·로그 회수용. set-gate 증거로 쓰지 않는다).

게이트 결과 요약(P1-5). `run` 은 끝날 때 **화면 마지막 줄**에 `::qa-batch::gate-summary::<json>` 한 줄을 내고 같은 내용을
`<워크트리>/build/gate-summary.json` 에 쓴다. 오케스트레이터는 게이트를 기다린 뒤 로그 전문 대신 이 한 줄(`tail -1`)만 읽고
다음 단계로 간다. 키는 status · failure_type · source_sha · head_at_start · head_at_end · job_id · scope · branch · failed_step ·
failed_checks · raw_log_path · log_sha256 · finished_at(+ 보조 키). status 는 green · red · infra · submit_error · cancelled ·
timeout · stale · unknown 가운데 하나이고, **로그 안 서버 결과 JSON**(state · exit_code · failed_step · failures[] · source.sha ·
job_id)으로만 정한다. 재료가 없으면 unknown 이다(추정하지 않는다). 실패면 실패한 검사 이름과 `FAIL:` 발췌·짧은 꼬리를 싣는다.
  · `failure_list_complete`·`test_fail_fast` — status 가 red 이고 로그에 `::local_ci::test::partial`(첫 실패에서 멈춘 full
    게이트)이 있으면 false·true 다(infra·timeout 같은 «같은 sha 로 다시 낸다» 갈래에는 안 붙인다). 그때 failed_checks·발췌는 «중단 전 관측된» 실패라 총수가 아니다. 사람용 출력이 «수정 파동을 열기 전에
    `scripts/remote_ci.sh --test`» 를 안내한다(develop-batch P2·P6 도 같은 줄을 받는다). `summary` 가 원본 표지와 대조한다.
  · 원본 로그는 지우거나 거르지 않는다 — 요약은 로그 **밖**에 따로 쓰고, 로그의 sha256 을 요약에 박는다.
  · 게이트를 부르기 전에 요약 자리에 «running»(unknown)을 먼저 쓴다. 중간에 끊기면 옛 초록 요약이 남지 않는다.
  · qa 갈래는 같은 때 게이트 기록(qa-batch-gate-job)도 `0 <브랜치> <시작 HEAD> running` 으로 덮고, 끝에 **검증된 초록일 때만**
    `<잡> <브랜치> <sha> full` 로 바꾼다. 그 밖(red·infra·stale·unknown·--no-wait…)은 넷째 칸에 그 status 를 둔다. 원장
    (qa_case.py gate_binding)은 넷째 칸 full 만 봉인에 묶고, 이 파일이 있으면 rcm-last-job 으로 내려가지 않는다(M1).
  · `summary` 는 그 파일을 다시 읽어 원본 로그의 해시·결과 JSON 과 대조한 뒤 한 줄로 낸다(초록이면 지금 HEAD 까지 본다).
  · 요약 줄 `::rcm::summary::` 는 이 스트림 로그에 없다(rcm logs 원본에만 있다 — 2026-10-17 실측 스트림 7개 0건).
    그래서 요약 재료는 rcm 이 마지막에 찍는 결과 JSON 이다(실측 스트림 7개 모두 있다).

⚠️ 이 스크립트는 원장(`qa_case.py`)을 부르지 않는다. `set-gate` 는 오케스트레이터가 그 묶음 워크트리의
   스크립트로 부른다(`references/execution-contract.md` «`set-gate GREEN` 은 수정이 든 워크트리에서 부른다» · 라우터 «봉인의 형태»).
⚠️ 게이트(인자 없는 remote_ci.sh)를 돌리는 쪽은 오케스트레이터 하나다 — 묶음 담당 에이전트는 이 명령을
   부르지 않는다.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

PROTECTED_BRANCHES = ("dev", "main", "master", "HEAD")
LOG_DIR = "build"
DEFAULT_LOG = os.path.join(LOG_DIR, "gate.log")
SUMMARY_FILE = os.path.join(LOG_DIR, "gate-summary.json")      # run 이 끝날 때마다 덮는다 — 원본 로그와 따로 둔다
SUMMARY_MARK = "::qa-batch::gate-summary::"                    # 화면 마지막 줄의 머리
SUMMARY_SCHEMA = 1
STATUSES = ("green", "red", "infra", "submit_error", "cancelled", "timeout", "stale", "unknown")
# local_ci.sh 의 `_names_exit` 가 스텝 이름을 **대지 않는** 종료코드(0 빼고) — 3 호스트 가드 거부 · 5 락 대기 시간초과 ·
#   129·130·131·143 신호 · 141 깨진 파이프. 이 값으로 끝난 잡은 «어느 검사가 깨졌다» 가 아니라 환경이다
#   (local_ci.sh 머리말 «실패 선언» 과 `_on_exit` ②). 자기검증이 local_ci.sh 의 그 줄과 이 값을 대조한다.
INFRA_EXIT_CODES = (3, 5, 129, 130, 131, 141, 143)
ACTIVE_STATES = ("uploading", "queued", "running", "cancelling")   # rcm core/model.py 의 «아직 안 끝난» 상태
EXCERPT_MAX_LINES, TAIL_MAX_LINES, LINE_MAX = 14, 8, 200
# local_ci.sh `_test_fail_fast_note` 가 첫 실패에서 멈춘 full 게이트에서만 내는 고정 줄(doc 40 PR-5). 이 줄이 있으면 로그의
#   깨진 테스트 목록과 `::rcm::fail::` 이름(= failed_checks)은 «중단 전 관측된» 것이지 전부가 아니다.
PARTIAL_MARK = re.compile(r"^::local_ci::test::partial\s*$", re.M)
FULL_LIST_HINT = ("실패 목록이 전체가 아니다(첫 실패에서 멈춘 판 · failure_list_complete=false) — 수정 파동을 열기 전에 "
                  "그 워크트리에서 `scripts/remote_ci.sh --test` 로 전체 실패 목록을 한 번 받는다. 한 파일의 명백한 국소 "
                  "회귀면 예외다. 첫 실패는 표본이다 — 동시 실행이라 판마다 바뀌고 flaky 가 진짜 실패를 가릴 수 있다")
FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "gate")
RUNNING_MARK = "running"     # qa-batch-gate-job 넷째 칸 — 게이트가 도는 동안(끊기면 그대로 남아 결과로 안 읽힌다)
# 이 스크립트가 든 트리. `qab gate_batch.py` 로 부르면 오케스트레이터 트리다(원장 스크립트 판을 대조하는 기준).
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))
LEDGER_SCRIPT = os.path.join(".claude", "skills", "qa-defect-loop", "scripts", "qa_case.py")
# remote_ci.sh 가 남기는 한 줄: `<잡번호> <브랜치> <sha>` · 아직 병합 안 된 판은 넷째 칸에 범위를 붙인다.
_RECORD = re.compile(r"^(\d+) (\S+) ([0-9a-f]{7,40})?(?: (\S+))?\s*$")
RCM_RECORD = "rcm-last-job"            # remote_ci.sh 가 쓴다 — 범위를 모른다(--fast·--test 도 덮는다)
GATE_RECORD = "qa-batch-gate-job"      # 이 스크립트의 run 만 쓴다 — 넷째 칸이 늘 full 이다


def eprint(*a):
    print(*a, file=sys.stderr)


def git(path, *args):
    try:
        p = subprocess.run(["git", "-C", path, *args], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def real(p):
    return os.path.realpath(p)


# ---------------------------------------------------------------- 순수 판정
def path_problem(path):
    """파일 시스템을 안 보는 검사 — 빈 값과 상대경로."""
    if not (path or "").strip():
        return ("--worktree 가 비었다. 셸 변수는 Bash 호출을 건너면 비고, `cd \"\"` 는 아무 일도 안 하고 "
                "성공한다 — 그대로 두면 게이트가 오케스트레이터 트리에서 돈다(H2). 경로를 이 호출에서 다시 준다")
    if not os.path.isabs(path):
        return f"--worktree 는 절대경로여야 한다: {path!r} — 상대경로는 지금 셸의 cwd 기준이라 엉뚱한 트리를 가리킨다"
    return None


def log_problem(log):
    """--log 는 묶음 워크트리의 `build/` 아래 **파일 이름**이어야 한다(파일 시스템을 안 보는 검사).

    ⚠️ «워크트리 안 상대경로» 면 받던 판은 `.git`(워크트리의 gitdir 포인터 파일)·추적 파일·`scripts/remote_ci.sh`
       를 게이트 로그로 덮었고, `.`·`build/` 는 게이트를 띄운 뒤에 로그를 열다 터졌다(2라운드 격리 시험).
       `build/` 는 gitignore 라 추적 파일이 없고, set-gate 는 그 트리 기준 상대경로로 찾는다."""
    raw = (log or "").replace("\\", "/")
    if not raw.strip() or os.path.isabs(raw) or raw.endswith("/"):
        return f"--log 는 {LOG_DIR}/ 아래 파일 이름이어야 한다: {log!r}"
    parts = [p for p in raw.split("/") if p not in ("", ".")]
    if ".." in parts or len(parts) < 2 or parts[0] != LOG_DIR:
        return (f"--log 는 {LOG_DIR}/ 아래 파일 이름이어야 한다: {log!r} — 그 밖은 .git·추적 파일·게이트 스크립트를 "
                "덮을 수 있다")
    return None


def sha256_file(path):
    try:
        with open(path, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return None


def ledger_script_problem(wt, root=None):
    """묶음 워크트리의 원장 스크립트가 이 스크립트가 든 트리(오케스트레이터 트리)의 것과 같은 판인가(G13).

    다르면 게이트를 부르지 않는다. 묶음 워크트리는 계획 시점의 base 에서 잘려서, 그 사이 qa_case.py 가 자랐으면
    set-gate 가 엉뚱한 불변식 이름으로 죽고 원인이 안 보인다 — 실전 1회차에 게이트를 여섯 번 돌렸다.
    ⚠️ 문서 블록에서 `qc_match … || echo` 로 경고만 찍으면 게이트는 그대로 돈다(2라운드 격리 시험). 그래서 여기서 막는다."""
    root = root or ROOT
    if real(root) == real(wt):
        return ("이 gate_batch.py 는 묶음 워크트리 자신의 것이다 — 같은 트리끼리는 원장 스크립트 판을 대조할 수 없다. "
                "qab(오케스트레이터 트리의 것)로 부른다")
    a = sha256_file(os.path.join(root, LEDGER_SCRIPT))
    b = sha256_file(os.path.join(wt, LEDGER_SCRIPT))
    if a is None or b is None:
        return f"qa_case.py 를 한쪽에서 못 읽었다 — 오케스트레이터={root} · 워크트리={wt}"
    if a != b:
        return (f"이 워크트리의 원장 스크립트(qa_case.py)가 오케스트레이터 것과 다르다 — 그대로 돌리면 set-gate 가 "
                f"구버전 불변식으로 죽는다(G13). git -C {wt} merge --no-edit origin/dev 뒤 다시")
    return None


def open_gate_log(wt, log):
    """게이트를 부르기 **전에** 로그 파일을 연다 → (파일, 절대경로, 거부 사유).

    여기서 실패하면 게이트를 부르지 않는다. 예전 판은 게이트를 띄운 뒤에 열다 터져서, 트레이스백이 나는 동안
    게이트는 계속 돌았다(로그도 증거도 없이)."""
    rel = os.path.normpath(log)
    path = os.path.join(wt, rel)
    build = os.path.join(wt, LOG_DIR)
    if os.path.lexists(build) and (os.path.islink(build) or not os.path.isdir(build)):
        return None, path, f"{build} 가 디렉토리가 아니거나 링크다 — 로그를 거기 쓰지 않는다"
    if os.path.lexists(path) and (os.path.islink(path) or not os.path.isfile(path)):
        return None, path, f"{path} 는 일반 파일이 아니다(디렉토리·링크 등) — 덮지 않는다"
    if git(wt, "ls-files", "--error-unmatch", "--", rel):
        return None, path, f"{rel} 는 추적 파일이다 — 게이트 로그로 덮지 않는다"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)       # 새 워크트리엔 build/ 가 없다(gitignore)
        parent = real(os.path.dirname(path))
        if parent != real(build) and not parent.startswith(real(build) + os.sep):
            return None, path, f"로그 자리가 {LOG_DIR}/ 밖으로 이어진다(링크) — 덮지 않는다"
        fh = open(path, "wb")
    except OSError as exc:
        return None, path, f"로그를 열지 못했다: {path} ({exc})"
    return fh, path, None


def parse_record(text):
    """잡 기록 한 줄(rcm-last-job · qa-batch-gate-job) → dict 또는 None(형식이 틀렸다)."""
    m = _RECORD.match((text or "").strip("\n"))
    if not m:
        return None
    return {"job": m.group(1), "branch": m.group(2), "sha": m.group(3) or "", "scope": m.group(4) or ""}


def record_problems(rec, branch, head, allow_stale=False, any_scope=False):
    """기록이 «이 트리의 지금 HEAD 의 게이트» 인가."""
    probs = []
    if rec["branch"] != branch:
        probs.append(f"기록된 잡 #{rec['job']} 은 {rec['branch']} 브랜치 것이다 — 이 트리는 {branch}")
    if not rec["sha"]:
        probs.append(f"기록된 잡 #{rec['job']} 에 sha 가 없다 — 어느 커밋의 게이트인지 모른다")
    elif not head or not head.startswith(rec["sha"]) and not rec["sha"].startswith(head):
        if not allow_stale:
            probs.append(f"기록된 잡 #{rec['job']} 은 {rec['sha'][:9]} 의 게이트다 — 지금 HEAD 는 {(head or '?')[:9]} "
                         "(그 뒤에 커밋이 생겼다. 이 번호로 set-gate 하면 검사하지 않은 코드에 봉인이 박힌다)")
    # ⚠️ 범위 칸이 **비어도** 거부한다. 세 칸 기록은 full 인지 모른다 — 오늘 remote_ci.sh 는 범위와 상관없이
    #    세 칸을 쓰고 --fast·--test 도 지금 HEAD 를 적어서, 칸이 빈 것을 «검사 건너뜀» 으로 두면 같은 브랜치·
    #    같은 HEAD 의 --test 기록이 게이트 잡 번호로 나갔다(1라운드 격리 시험 D1).
    if rec["scope"] != "full" and not any_scope:
        if rec["scope"] == RUNNING_MARK:
            probs.append("이 트리의 게이트 기록은 «도는 중» 표지다 — gate_batch.py run 이 아직 돌거나 중간에 끊겼다"
                         "(결과가 아니다)")
        elif rec["scope"] in STATUSES:
            probs.append(f"이 트리의 마지막 run(잡 #{rec['job']})은 초록으로 확인되지 않았다(status={rec['scope']}) — "
                         "full 게이트 기록이 아니라 set-gate 증거가 아니다. 그 잡 번호·사유는 build/gate-summary.json 의 "
                         "job_id·failure_type 으로 본다")
        elif rec["scope"]:
            probs.append(f"기록된 잡 #{rec['job']} 은 scope={rec['scope']} 다 — full 게이트가 아니라 set-gate 증거가 아니다")
        else:
            probs.append(f"기록된 잡 #{rec['job']} 에 범위 칸이 없다 — 세 칸 기록은 full 인지 모른다"
                         "(--fast·--test 도 같은 꼴로 적힌다)")
    return probs


# ---------------------------------------------------------------- 워크트리 검증
def worktree_problems(path, cwd_top):
    prob = path_problem(path)
    if prob:
        return [prob], None
    if not os.path.isdir(path):
        return [f"디렉토리가 없다: {path}"], None
    top = git(path, "rev-parse", "--show-toplevel")
    if not top:
        return [f"git 워크트리가 아니다: {path}"], None
    if real(top) != real(path):
        return [f"워크트리 맨 위가 아니다: {path} (맨 위 = {top}) — 하위 폴더에서 돌리면 게이트가 다른 트리를 볼 수 있다"], None
    probs = []
    branch = git(path, "rev-parse", "--abbrev-ref", "HEAD")
    if branch in PROTECTED_BRANCHES or not branch:
        probs.append(f"{path} 는 {branch!r} 에 서 있다 — 묶음 브랜치가 아니다")
    if cwd_top and real(cwd_top) == real(path):
        probs.append(f"{path} 는 지금 셸이 서 있는 트리(오케스트레이터 트리)다 — `cd \"\"` 가 지나갔을 때와 "
                     "같은 결과다. 묶음 워크트리 경로를 준다")
    return probs, branch


def gitdir_of(path):
    return git(path, "rev-parse", "--absolute-git-dir")


def read_record(path, name=RCM_RECORD):
    gd = gitdir_of(path)
    if not gd:
        return None, None, "git 디렉토리를 못 찾았다"
    f = os.path.join(gd, name)
    try:
        with open(f, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        if name == GATE_RECORD:
            return None, f, (f"이 워크트리에서 gate_batch.py run 으로 낸 게이트 기록이 없다({f}). "
                             f"{RCM_RECORD} 은 범위를 안 적어서(--fast·--test 도 같은 자리를 덮는다) 게이트 잡 번호로 "
                             "믿지 않는다 — 게이트는 gate_batch.py run 으로 낸다")
        return None, f, f"이 워크트리에서 낸 잡 기록이 없다({f})"
    rec = parse_record(text)
    if rec is None:
        return None, f, f"잡 기록의 형식이 틀렸다({f}): {text.strip()[:120]!r}"
    return rec, f, None


def _write_record_line(gitdir, line):
    """기록 파일을 원자적으로 덮는다 → 거부 사유(썼으면 None)."""
    try:
        fd, tmp = tempfile.mkstemp(dir=gitdir, prefix=f".{GATE_RECORD}.", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(line)
        os.replace(tmp, os.path.join(gitdir, GATE_RECORD))
    except OSError as exc:
        return f"게이트 기록을 쓰지 못했다({exc})"
    return None


def write_gate_record(gitdir, rec):
    """이번 run 이 낸 full 게이트의 번호를 자기 기록에 남긴다 → 거부 사유(남겼으면 None).

    `run` 은 remote_ci.sh 를 범위 인자 없이(= full) 부르므로 넷째 칸은 늘 `full` 이다. remote_ci.sh 의 기록에
    넷째 칸이 있는데 full 이 아니면(그럴 수 없지만) 남기지 않는다. ⚠️ qa 갈래는 이 함수를 **검증된 초록에만** 부른다
    (그 밖의 결과는 write_gate_marker). 원장(qa_case.py gate_binding)이 넷째 칸 full 만 봉인에 묶기 때문이다."""
    if rec.get("scope") and rec["scope"] != "full":
        return f"remote_ci.sh 기록이 scope={rec['scope']} 라 게이트 기록에 안 남긴다"
    return _write_record_line(gitdir, f"{rec['job']} {rec['branch']} {rec['sha']} full\n")


def write_gate_marker(gitdir, job, branch, sha, mark):
    """«full 이 아닌» 표지를 같은 꼴(`<잡> <브랜치> <sha> <표지>`)로 덮는다 → 거부 사유(썼으면 None).

    왜. 예전 판은 stale·unknown 이면 새 기록을 안 썼지만 **앞 기록을 지우지도 않았다.** 같은 HEAD 의 옛 full 기록이
    남아 있으면 원장(qa_case.py gate_binding)이 그것으로 이번 초록을 묶었다 — 이 run 은 초록이 아닌데도(2026-10-17 격리
    검증 M1). 그래서 qa 갈래는 게이트를 부르기 전에 `0 <브랜치> <시작 HEAD> running` 을 쓰고, 끝에 검증된 초록일 때만
    full 기록으로 바꾸며, 그 밖에는 넷째 칸에 결과 status(red·stale·unknown…)를 둔다. 원장은 이 파일이 있으면 rcm-last-job
    으로 내려가지 않으므로 «옛 기록이나 rcm-last-job 으로 되돌아가 묶는» 길이 같이 닫힌다."""
    if mark == "full" or not re.fullmatch(r"[a-z_]+", mark or ""):
        return f"게이트 기록 표지가 틀렸다({mark!r}) — full 은 write_gate_record 로만 쓴다"
    job = str(job) if str(job).isdigit() else "0"
    sha = sha if _hex_sha(sha) else ""
    return _write_record_line(gitdir, f"{job} {branch} {sha} {mark}\n")


# ---------------------------------------------------------------- run
def last_result_json(buf):
    """remote_ci.sh(rcm run) 출력의 마지막 JSON 줄 → dict(없으면 빈 dict). 잡 번호·검사한 sha·상태가 든다.
    rcm 클라이언트(remote_ci_monitor/cli.py `_wait`)가 서버의 잡 정보에 job_id·wait_exit_code(합류면 joined)를 붙여
    한 줄로 찍는다 — `id`·`job_id`·`state`("succeeded")·`source.sha`. 2026-10-05 #1863 실출력으로 확인했다."""
    for line in reversed(buf.decode("utf-8", errors="replace").splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict) and (d.get("job_id") or d.get("id")):
                return d
    return {}


# ---------------------------------------------------------------- 게이트 결과 요약(P1-5)
def utc_now():
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _hex_sha(v):
    return v if isinstance(v, str) and re.fullmatch(r"[0-9a-f]{7,40}", v) else None


def result_job(rj):
    """결과 JSON 의 잡 번호(문자열 · 없으면 빈 문자열)."""
    v = rj.get("job_id") or rj.get("id") if isinstance(rj, dict) else None
    return str(v) if isinstance(v, int) and not isinstance(v, bool) or (isinstance(v, str) and v.isdigit()) else ""


def result_sha(rj):
    """서버가 검사한 sha — 기다린 잡은 source.sha, --no-wait 는 맨 위 sha 에 온다(dev 대조와 같은 식). 모양이 틀리면 None."""
    if not isinstance(rj, dict):
        return None
    src = rj.get("source")
    return _hex_sha(rj.get("sha")) or (_hex_sha(src.get("sha")) if isinstance(src, dict) else None)


def classify(rc, rj, record_changed, no_wait):
    """(status, failure_type) — **로그 안 서버 결과 JSON** 으로만 정한다. 재료가 없으면 unknown 이다(추정하지 않는다).

    rc 는 remote_ci.sh 의 종료코드, record_changed 는 이번 실행이 rcm-last-job 을 갱신했나(= 잡이 생겼나)다.
    rc 와 서버 상태가 서로 다른 말을 하면 어느 쪽도 믿지 않는다(unknown) — 실패를 성공으로 접는 길을 두지 않는다."""
    if not rj:
        if rc != 0 and not record_changed:
            return "submit_error", "no_job"
        return "unknown", "no_result_json"
    if rj.get("detached"):
        return "unknown", "detached"
    if no_wait:
        return "unknown", "not_waited"
    state, ec = rj.get("state"), rj.get("exit_code")
    ec = ec if isinstance(ec, int) and not isinstance(ec, bool) else None
    if state == "succeeded":
        if any(isinstance(f, dict) and f.get("name") for f in (rj.get("failures") if isinstance(rj.get("failures"), list) else [])):
            return "unknown", "succeeded_with_failures"          # 성공이라는 상태값이 실패 이름을 지우지 못한다
        return ("green", None) if rc == 0 and ec in (0, None) else ("unknown", "rc_state_mismatch")
    if rc == 0:
        return "unknown", "rc_state_mismatch"
    if state == "failed":
        if ec in INFRA_EXIT_CODES:
            return "infra", "infra_exit_code"
        if isinstance(rj.get("failed_step"), str) and rj["failed_step"]:
            return "red", "check_failed"
        return "infra", "no_failed_step"
    if state == "cancelled":
        return "cancelled", "cancelled"
    if state == "timed_out":
        return "timeout", "timed_out"
    if state == "lost":
        return "infra", "job_lost"
    return "unknown", "not_finished"


def failed_checks_of(rj, text):
    """실패한 검사 이름 → (이름 목록, 출처). 서버의 failures[] 가 정본이고, 없을 때만 로그의 ::rcm::fail:: 표지를 본다."""
    names = []
    for it in (rj.get("failures") if isinstance(rj, dict) and isinstance(rj.get("failures"), list) else []):
        n = it.get("name") if isinstance(it, dict) else None
        if isinstance(n, str) and n and n not in names:
            names.append(n)
    src = "result_json" if names else "none"
    if not names:
        for m in re.finditer(r"^::rcm::fail::(.+?)\s*$", text, re.M):
            if m.group(1) not in names:
                names.append(m.group(1))
        src = "log_markers" if names else "none"
    fs = rj.get("failed_step") if isinstance(rj, dict) else None
    if isinstance(fs, str) and fs and fs not in names:
        names.append(fs)
        src = src if src != "none" else "result_json"
    return names, src


def _cut(s):
    s = s.rstrip()
    return s if len(s) <= LINE_MAX else s[:LINE_MAX - 1] + "…"


def fail_excerpt(text):
    """`FAIL:` 줄과 그 밑의 들여쓴 두 줄 · rcm 의 «failed:» 줄 — 원본에서 **읽기만** 한다(로그는 그대로 둔다)."""
    lines, out = text.splitlines(), []
    for i, ln in enumerate(lines):
        if ln.startswith("rcm: failed:") or ln.startswith("FAIL:"):
            out.append(_cut(ln))
            if ln.startswith("FAIL:"):
                out.extend(_cut(x) for x in lines[i + 1:i + 3] if x.startswith((" ", "\t")))
        if len(out) >= EXCERPT_MAX_LINES:
            break
    return out[:EXCERPT_MAX_LINES]


def test_list_partial(text):
    """로그에 «첫 실패에서 멈춘 판» 표지가 있나 — 있으면 실패 목록(failed_checks 포함)이 부분이다. bytes 도 받는다."""
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    return PARTIAL_MARK.search(text) is not None


def list_partial_of(status, text):
    """요약의 failure_list_complete=false 판정 — status 가 red 이고 표지가 있을 때만. run 이 쓰고 summary 가 대조하는 한 공식이다.
    infra·timeout·cancelled·stale 은 «같은 sha 로 다시 낸다» 갈래라 «수정 전에 --test» 를 붙이지 않는다(PR #816 격리 검토 nit)."""
    return status == "red" and test_list_partial(text)


def tail_of(text):
    """로그 끝 몇 줄(빈 줄·진행 폴링 줄 빼고)."""
    keep = [ln for ln in text.splitlines()
            if ln.strip() and not ln.startswith("::rcm::progress::") and not re.match(r"^#\d+ running ·", ln)]
    return [_cut(x) for x in keep[-TAIL_MAX_LINES:]]


def steps_of(rj):
    """서버 step_timeline → {total, ok, not_ok[이름]}. 없으면 None."""
    st = rj.get("step_timeline") if isinstance(rj, dict) else None
    steps = st.get("steps") if isinstance(st, dict) and isinstance(st.get("steps"), list) else None
    if steps is None:
        return None
    bad = [s.get("name") for s in steps if isinstance(s, dict) and s.get("ok") is not True]
    total = st.get("steps_total") if isinstance(st.get("steps_total"), int) else len(steps)
    return {"total": total, "ok": sum(1 for s in steps if isinstance(s, dict) and s.get("ok") is True),
            "not_ok": [b for b in bad if isinstance(b, str)][:10]}


def summary_path_problem(wt):
    """요약 자리(build/gate-summary.json)를 덮어도 되나 — 로그 자리와 같은 규칙(링크·디렉토리·추적 파일 거부)."""
    path = os.path.join(wt, SUMMARY_FILE)
    build = os.path.join(wt, LOG_DIR)
    if os.path.lexists(build) and (os.path.islink(build) or not os.path.isdir(build)):
        return f"{build} 가 디렉토리가 아니거나 링크다 — 요약을 거기 쓰지 않는다"
    if os.path.lexists(path) and (os.path.islink(path) or not os.path.isfile(path)):
        return f"{path} 는 일반 파일이 아니다(디렉토리·링크 등) — 요약으로 덮지 않는다"
    if git(wt, "ls-files", "--error-unmatch", "--", SUMMARY_FILE):
        return f"{SUMMARY_FILE} 는 추적 파일이다 — 요약으로 덮지 않는다"
    return None


def write_summary(wt, d):
    """요약 파일을 원자적으로 쓴다(임시 파일 → fsync → os.replace) → 거부 사유(썼으면 None)."""
    why = summary_path_problem(wt)
    if why:
        return why
    build = os.path.join(wt, LOG_DIR)
    try:
        os.makedirs(build, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=build, prefix=".gate-summary.", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False, indent=1, sort_keys=True)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, os.path.join(wt, SUMMARY_FILE))
    except OSError as exc:
        return f"요약을 쓰지 못했다: {exc}"
    return None


def summary_line(d):
    return SUMMARY_MARK + json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _brief_mod():
    """공통 요약 형식(brief.py) — 같은 폴더. 못 불러오면 요약을 못 만든다(조용히 기본 출력으로 돌아가지 않는다)."""
    spec = importlib.util.spec_from_file_location("brief", os.path.join(os.path.dirname(os.path.abspath(__file__)), "brief.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def brief_of_summary(d, rc, nxt=None):
    """게이트 요약 사전 → 600자 이하 한 줄(brief.py 형식). 초록은 status 가 green 이고 종료코드가 0 일 때만이다.

    초록이 아니고 실패한 검사 이름이 없는데 문제 사유(problems)가 있으면 이름 칸에 그 사유를 싣는다(「이름 없음」 으로 두면 대조 어긋남·
    HEAD 이동 같은 이유가 --brief 에서만 사라진다). nxt 는 줄 맨 끝 ` 다음: …` 에 싣는 안내(진행판 기록·--no-wait 대기)다."""
    b = _brief_mod()
    st = d.get("status")
    verdict = b.GREEN if st == "green" else (b.RED if st == "red" else (b.WARN if st in ("infra", "cancelled", "timeout", "stale",
                                                                                          "submit_error") else b.UNKNOWN))
    names = list(d.get("failed_checks") or [])
    if not names and d.get("failed_step"):
        names = [d["failed_step"]]
    probs = [x for x in (d.get("problems") or []) if isinstance(x, str)]
    if not names and probs and (st != "green" or rc != 0):
        names = ["사유: " + probs[0]]
    subject = "게이트 " + (f"잡#{d['job_id']}" if d.get("job_id") else "잡#?") + (f" {d['branch']}" if d.get("branch") else "")
    if d.get("failure_list_complete") is False:
        subject += "(부분목록-첫 실패에서 멈춤)"
    return b.brief(verdict, subject, rc, names, d.get("raw_log_path"),
                   {"상태": st, "유형": d.get("failure_type"), "sha": (d.get("source_sha") or "")[:9],
                    "사유": probs[0] if probs and not (names and names[0].startswith("사유: ")) else None}, nxt=nxt)


def refusal_summary(a, failure_type, reasons):
    """게이트를 부르기 **전에** 멈춘 경우의 요약 — 화면에만 낸다(파일은 남의 트리일 수 있어 안 쓴다)."""
    return {"schema_version": SUMMARY_SCHEMA, "kind": a.kind, "status": "submit_error", "failure_type": failure_type,
            "rc": 3 if failure_type == "no_remote_ci" else 1, "remote_ci_rc": None, "worktree": a.worktree,
            "source_sha": None, "head_at_start": None, "head_at_end": None, "job_id": None, "scope": "full",
            "branch": None, "failed_step": None, "failed_checks": [], "raw_log_path": None, "log_sha256": None,
            "finished_at": utc_now(), "problems": [_cut(r) for r in reasons][:5]}


def stale_reasons(head_start, head_end, src):
    """시작 HEAD · 끝 HEAD · 서버가 검사한 sha 가 모두 같은가 → (failure_type, 사유) 또는 (None, None)."""
    if not head_start or not head_end or head_start != head_end:
        return "head_moved", (f"게이트가 도는 사이 HEAD 가 움직였다({(head_start or '?')[:9]} → {(head_end or '?')[:9]}) — "
                              "끝난 결과는 지금 트리의 것이 아니다")
    if src and src != head_start:
        return "source_sha_mismatch", (f"서버가 검사한 sha({src[:9]})가 이 트리의 HEAD({head_start[:9]})가 아니다 — "
                                       "그 사이 원격 브랜치가 움직였다")
    return None, None


def qa_post_check(rc, status, ftype, rj, rec, head_start, head_end, no_wait):
    """qa 갈래 게이트 뒤 대조 → (rc, status, failure_type, 문제 목록, 게이트 기록을 남겨도 되나).

    dev 갈래(round.py gate-check 재대조)와 같은 뜻을 qa 에도 준다. 결과가 «이 트리의 지금 HEAD 의 full 게이트» 일 때만
    0 과 게이트 기록(qa-batch-gate-job)을 낸다. 규칙:
      ① 잡 기록(rcm-last-job)의 번호가 이번 실행 결과 JSON 의 잡이 아니면 그 기록을 안 남긴다(같은 트리의 다른 잡이 덮었다).
      ② 판정이 난 결과(green·red·infra)와 --no-wait 접수는 시작 HEAD = 끝 HEAD = 서버가 검사한 sha 여야 한다. 아니면 stale.
      ③ 0 으로 끝났는데(기다린 실행) 초록으로 확인되지 않으면 1 이다. --no-wait 는 stale·남의 잡일 때만 1 이다.
    종료코드는 0 → 1 쪽으로만 바뀐다(1·2 는 그대로). 실패를 성공으로 바꾸는 길은 없다."""
    rc0, probs = rc, []
    job_json, src = result_job(rj), result_sha(rj)
    job_mismatch = bool(rec and job_json and str(rec["job"]) != job_json)
    if job_mismatch:
        probs.append(f"잡 기록 #{rec['job']} 이 이번 실행 결과의 잡 #{job_json} 이 아니다 — 같은 트리의 다른 잡이 기록을 덮었다")
        if status == "green" or no_wait:
            status, ftype = "unknown", "job_record_mismatch"
    if status in ("green", "red", "infra") or (no_wait and src):
        st, why = stale_reasons(head_start, head_end, src)
        if st:
            probs.append(why)
            status, ftype = "stale", st
        elif status == "green" and not src:
            probs.append("결과 JSON 에 서버가 검사한 sha 가 없다 — 이 트리의 HEAD 와 대조할 수 없다")
            status, ftype = "unknown", "no_source_sha"
    if rc0 == 0 and not no_wait:
        if status == "green" and not rec:
            probs.append("이번 실행의 잡 기록을 못 읽었다 — 어느 잡의 초록인지 모른다")
            status, ftype = "unknown", "no_job_record"
        if status != "green":
            if not probs:
                probs.append(f"종료코드는 0 인데 서버 결과가 초록이 아니다({status} · {ftype}) — 초록으로 치지 않는다")
            rc = 1
    elif rc0 == 0 and no_wait and (status == "stale" or ftype == "job_record_mismatch"):
        rc = 1
    # full 기록은 **검증된 초록**에만 — 이번 잡이 이 HEAD 의 게이트이고 대조를 다 통과했을 때(M1). 빨강·stale·unknown·
    #   --no-wait 는 full 이 아닌 표지로 덮는다(cmd_run). 원장은 넷째 칸 full 만 봉인에 묶는다.
    write_ok = status == "green" and rc == 0 and bool(rec) and not job_mismatch and not no_wait
    return rc, status, ftype, probs, write_ok


def dev_gate_check(a):
    """develop-batch: 회차 트리의 round.py gate-check 를 부른다. (HEAD, 문제 목록, 그 묶음 정보)."""
    if not (a.round and os.path.isabs(a.round) and a.bundle):
        return None, ["--kind dev 는 --round(회차 명세 절대경로)와 --bundle 이 필요하다"], {}
    if a.no_wait:
        return None, ["--kind dev 는 --no-wait 를 받지 않는다 — 게이트 뒤 대조(gate-check 를 다시 부르고 잡 sha 를 본다)를 "
                      "이 명령이 해야 진행판 기록 안내가 나온다. 기다리기 싫으면 이 명령 전체를 백그라운드로 돌린다"], {}
    tree = git(os.path.dirname(a.round), "rev-parse", "--show-toplevel")
    if not tree:
        return None, [f"회차 명세가 git 트리 안에 있지 않다: {a.round}"], {}
    rpy = os.path.join(tree, ".claude", "skills", "develop-batch", "scripts", "round.py")
    try:
        with open(a.round, encoding="utf-8") as fh:
            spec = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, [f"회차 명세를 못 읽었다: {exc}"], {}
    b = next((x for x in (spec.get("bundles") or []) if isinstance(x, dict) and x.get("id") == a.bundle), None)
    if not b:
        return None, [f"회차 명세에 묶음 {a.bundle} 이 없다"], {}
    if real(b.get("worktree") or "") != real(a.worktree):
        return None, [f"--worktree 가 회차 명세의 {a.bundle} 워크트리({b.get('worktree')})가 아니다"], b
    p = subprocess.run([sys.executable, rpy, "--round", a.round, "gate-check", "--bundle", a.bundle],
                       capture_output=True, text=True)
    if p.returncode != 0:
        return None, [f"round.py gate-check 가 거부했다: {(p.stderr or p.stdout).strip()[-300:]}"], b
    lines = p.stdout.strip().splitlines()
    head = (lines or [""])[0].strip()
    stage = lines[1].strip() if len(lines) > 1 else "P2"     # 둘째 줄 = 그 HEAD 를 낸 구현 단계(3판 round.py — 옛 판은 한 줄)
    if stage not in ("P2", "P6"):
        return None, [f"gate-check 가 낸 단계({stage!r})가 P2·P6 이 아니다"], b
    now = git(a.worktree, "rev-parse", "HEAD")
    if head != now:
        return None, [f"gate-check 가 낸 HEAD({head[:9]})가 워크트리 HEAD({str(now)[:9]})와 다르다"], b
    return head, [], dict(b, _gate_stage=stage)


def _refuse(a, failure_type, msgs, rc):
    """게이트를 부르지 않고 멈출 때도 화면 마지막 줄은 요약이다(파일은 쓰지 않는다 — 검증 전 경로라 남의 트리일 수 있다)."""
    if getattr(a, "brief", False):
        print(brief_of_summary(refusal_summary(a, failure_type, msgs), rc), flush=True)
        return rc
    print(summary_line(refusal_summary(a, failure_type, msgs)), flush=True)
    return rc


def cmd_run(a):
    dev_head, dev_b = None, {}
    if a.kind == "dev":
        dev_head, probs_dev, dev_b = dev_gate_check(a)
        if probs_dev:
            eprint("⛔ [gate_batch] 게이트를 부르지 않는다(develop-batch)")
            for p in probs_dev:
                eprint(f"   · {p}")
            return _refuse(a, "refused", probs_dev, 1)
    cwd_top = git(os.getcwd(), "rev-parse", "--show-toplevel")
    probs, branch = worktree_problems(a.worktree, cwd_top)
    lp = log_problem(a.log)
    if lp:
        probs.append(lp)
    if probs:
        eprint("⛔ [gate_batch] 게이트를 부르지 않는다")
        for p in probs:
            eprint(f"   · {p}")
        return _refuse(a, "refused", probs, 1)
    wt = real(a.worktree)
    script = os.path.join(wt, "scripts", "remote_ci.sh")
    if not os.path.isfile(script):
        msg = f"{wt} 에 scripts/remote_ci.sh 가 없다 — 옛 base 에서 잘린 트리다. dev 를 머지하고 다시"
        eprint(f"⛔ [gate_batch] {msg}")
        return _refuse(a, "no_remote_ci", [msg], 3)
    lsp = ledger_script_problem(wt) if a.kind == "qa" else None
    if lsp:
        eprint(f"⛔ [gate_batch] 게이트를 부르지 않는다 — {lsp}")
        return _refuse(a, "refused", [lsp], 1)
    # 요약 자리를 로그보다 먼저 본다 — 로그를 연(= 덮은) 뒤에 거부하면 앞 게이트의 로그만 잃는다
    sp = summary_path_problem(wt)
    if sp:
        eprint(f"⛔ [gate_batch] 게이트를 부르지 않는다 — {sp}")
        return _refuse(a, "refused", [sp], 1)

    # 로그 파일을 게이트보다 **먼저** 연다. 여기서 실패하면 게이트를 부르지 않는다.
    fh, log_abs, why = open_gate_log(wt, a.log)
    if why:
        eprint(f"⛔ [gate_batch] 게이트를 부르지 않는다 — {why}")
        return _refuse(a, "refused", [why], 1)
    head_start = git(wt, "rev-parse", "HEAD")
    base = {"schema_version": SUMMARY_SCHEMA, "kind": a.kind, "worktree": wt, "branch": branch, "scope": "full",
            "no_wait": bool(a.no_wait), "head_at_start": head_start, "raw_log_path": real(log_abs),
            "started_at": utc_now()}
    # 게이트를 부르기 **전에** 요약을 «도는 중» 으로 덮는다 — 이번 실행이 끊기면 앞 게이트의 초록 요약이 이번 결과로 읽힌다
    werr = write_summary(wt, dict(base, status="unknown", failure_type="running", rc=None, remote_ci_rc=None,
                                  source_sha=None, head_at_end=None, job_id=None, failed_step=None, failed_checks=[],
                                  log_sha256=None, finished_at=None))
    if werr:
        fh.close()
        eprint(f"⛔ [gate_batch] 게이트를 부르지 않는다 — {werr}")
        return _refuse(a, "refused", [werr], 1)
    gd = gitdir_of(wt)
    if a.kind == "qa":
        # 게이트를 부르기 **전에** 게이트 기록을 «도는 중» 표지로 덮는다 — 이번 run 이 초록으로 확인되기 전까지 같은 HEAD 의
        #   옛 full 기록이 원장 결합에 쓰이지 않게(M1). 못 덮으면 게이트를 부르지 않는다.
        werr = write_gate_marker(gd, 0, branch, head_start, RUNNING_MARK) if gd else "git 디렉토리를 못 찾았다"
        if werr:
            fh.close()
            eprint(f"⛔ [gate_batch] 게이트를 부르지 않는다 — 게이트 기록을 «도는 중» 표지로 못 덮었다: {werr}")
            return _refuse(a, "refused", [werr], 1)
    rec_file = os.path.join(gd, RCM_RECORD) if gd else None
    before = os.stat(rec_file).st_mtime_ns if rec_file and os.path.exists(rec_file) else None

    # mutation testing 모드(doc 40 PR-1b) — auto(기본)는 아무것도 안 붙인다. 그래야 `--mutation` 을 모르는 옛 base 의
    #   remote_ci.sh 도 지금처럼 돈다. force 만 넘긴다. skip 은 argparse 가 이미 막았다(전체 게이트는 skip 을 받지 않는다).
    args = (["bash", script] + (["--no-wait"] if a.no_wait else [])
            + (["--mutation", a.mutation] if a.mutation != "auto" else []))
    eprint(f"[gate_batch] {wt} ({branch}) 에서 게이트를 낸다 → {a.log}")
    if a.mutation != "auto":
        eprint(f"[gate_batch] mutation testing 모드 {a.mutation} — remote_ci.sh --mutation {a.mutation}")
    started = time.time()
    captured = bytearray()   # 이번 실행의 출력 — rcm 이 마지막에 찍는 결과 JSON 을 여기서 읽는다(PR #629 R2C-4)
    with fh:
        proc = subprocess.Popen(args, cwd=wt, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

        def _forward(signum, _frame):        # 백그라운드 작업이 끊기면 자식도 같이 끝낸다(서버 잡은 그대로 돈다)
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
                if not getattr(a, "brief", False):   # --brief 는 원본을 로그에만 남긴다 — 화면에는 끝에 요약 한 줄뿐이다
                    sys.stdout.buffer.write(chunk)
                    sys.stdout.buffer.flush()
            rc = proc.wait()
        finally:
            for s, h in prev.items():
                signal.signal(s, h)

    mins = (time.time() - started) / 60
    after = os.stat(rec_file).st_mtime_ns if rec_file and os.path.exists(rec_file) else None
    head_end = git(wt, "rev-parse", "HEAD")
    rc0 = rc                     # remote_ci.sh 가 낸 그대로 — 요약에 같이 싣는다
    record_changed = after is not None and after != before
    rj = last_result_json(bytes(captured))
    text = bytes(captured).decode("utf-8", errors="replace")
    status, ftype = classify(rc0, rj, record_changed, a.no_wait)
    out = [f"[gate_batch] remote_ci.sh 종료코드 {rc} ({mins:.1f}분) · 로그 {wt}/{a.log}"]
    job = None
    this_rec = None      # 이번 실행이 읽은 잡 기록 하나 — 잡 번호와 sha 를 같은 기록에서 쓴다(PR #629 Codex C-3)
    if record_changed:
        rec, _f, why = read_record(wt)
        if rec:
            job = rec["job"]
            this_rec = rec
            out.append(f"[gate_batch] 이번 잡 #{rec['job']} ({rec['branch']} @ {rec['sha'][:9]}"
                       + (f" · scope={rec['scope']}" if rec["scope"] else "") + ")")
            # 기록은 이번 실행 결과와 대조를 통과한 뒤에만 남긴다(dev 는 PR #629 R3C-2, qa 는 아래 qa_post_check) — 먼저
            # 남기면 대조가 실패해도 last-job 이 그 번호를 게이트 증거로 낸다
            if rec.get("scope") and rec["scope"] != "full":
                out.append(f"[gate_batch] ⚠️ remote_ci.sh 기록이 scope={rec['scope']} 라 게이트 기록에 안 남긴다")
                this_rec = None      # full 이 아닌 기록은 이번 게이트의 증거로 쓰지 않는다
        else:
            out.append(f"[gate_batch] ⚠️ 잡 기록을 못 읽었다: {why}")
    else:
        out.append("[gate_batch] ⚠️ 이번 실행은 잡 번호를 남기지 않았다 — 제출이 잡이 되기 전에 튕겼다. "
                   "같은 명령을 다시 쳐도 똑같이 튕긴다(위 메시지를 본다). 전에 남은 기록은 이번 잡이 아니다")
    file_sha = sha256_file(log_abs)
    log_ok = file_sha is not None and file_sha == hashlib.sha256(bytes(captured)).hexdigest()
    log_why = "로그 파일이 이번 실행 출력과 다르다(다른 쪽이 같은 파일에 썼다) — 그 로그를 증거로 쓰지 않는다"
    post = []
    if a.kind == "qa":
        rc, status, ftype, post, write_ok = qa_post_check(rc0, status, ftype, rj, this_rec, head_start, head_end,
                                                          a.no_wait)
        if not log_ok:
            post.append(log_why)
            status, ftype = "unknown", "log_mismatch"
            if rc == 0:
                rc = 1
            write_ok = False
        if write_ok:
            werr = write_gate_record(gd, this_rec)
            if werr:
                out.append(f"[gate_batch] ⚠️ {werr} — 기록은 «도는 중» 표지로 남는다(증거로 안 읽힌다)")
        else:
            mark_job = result_job(rj) or ((this_rec or {}).get("job") if this_rec and not any(
                p.startswith("잡 기록 #") for p in post) else "") or "0"
            werr = write_gate_marker(gd, mark_job, branch, head_start, status)
            out.append(f"[gate_batch] 게이트 기록은 «{status}» 표지다(잡 #{mark_job}) — 초록으로 확인된 run 만 full 로 남는다"
                       "(last-job·원장 결합이 이 run 을 게이트 증거로 쓰지 않는다)"
                       + (f" · ⚠️ {werr} — «도는 중» 표지가 그대로 남는다" if werr else ""))
        for p in post:
            out.append(f"[gate_batch] ⚠️ 게이트 뒤 대조: {p}")
    checks, checks_src = failed_checks_of(rj, text) if status != "green" else ([], "none")
    brief_next = None      # --brief 가 줄 맨 끝에 싣는 안내 — 아래 갈래가 out 에 적는 «다음에 할 일» 의 줄임이다
    if rc0 == 0 and a.no_wait and rc == 0:
        jn = job or "<번호>"
        out.append(f"[gate_batch] 큐에 들어갔다. 그 자리에서 `rcm wait --job {jn}` 을 백그라운드로 건다 — 대기를 안 걸면 "
                   f"이미 죽은 잡을 «돌고 있다» 고 보고하게 된다. 끝나면 `rcm logs {jn}` 출력을 그대로 {a.log} 에 둔다"
                   "(본문의 FAIL: 을 손으로 지우지 않는다)")
        brief_next = (f"rcm wait --job {jn} 을 백그라운드로 건다(안 걸면 죽은 잡을 돌고 있다고 보고한다) · "
                      f"끝나면 rcm logs {jn} 출력을 그대로 {a.log} 에 둔다")
    elif rc0 == 0 and a.kind == "dev":
        again, probs_dev, _b = dev_gate_check(a)
        job_sha = (this_rec or {}).get("sha")
        run_job = str(rj.get("job_id") or rj.get("id") or "")
        src = rj.get("source")
        run_sha = rj.get("sha") or (src.get("sha") if isinstance(src, dict) else None)   # 모양이 틀리면 None — 대조 실패(R3C-3)
        # 공용 기록 파일(rcm-last-job)은 같은 트리의 다른 잡이 덮을 수 있다 — 이번 실행 출력의 결과 JSON 과 맞을 때만 믿는다
        if (probs_dev or again != dev_head or job_sha != dev_head or not this_rec or str(this_rec["job"]) != run_job
                or run_sha != dev_head or rj.get("state") != "succeeded"):
            out.append(f"[gate_batch] ⚠️ 게이트 뒤 대조가 어긋났다(gate-check {again} · 잡 기록 #{(this_rec or {}).get('job')} "
                       f"@ {job_sha} · 이번 실행 결과 #{run_job or '?'} @ {run_sha} {rj.get('state') or '?'} · 시작 {dev_head}) — "
                       "진행판에 기록하지 않는다. 원인을 본 뒤 다시 낸다")
            # --brief 는 out 을 버린다 — 같은 이유를 요약의 문제 목록(problems → 사유)에도 남긴다(초록으로 읽히지 않게)
            post.append(f"대조 어긋남: gate-check {(again or '?')[:9]} · 기록 #{(this_rec or {}).get('job')}@{(job_sha or '?')[:9]} · "
                        f"결과 #{run_job or '?'}@{(run_sha or '?')[:9]} {rj.get('state') or '?'} · 시작 {(dev_head or '?')[:9]}"
                        " — 진행판에 기록하지 않는다")
            rc = 1
        elif write_gate_record(gd, this_rec):
            out.append("[gate_batch] ⚠️ 게이트 기록을 남기지 못했다 — 진행판에 기록하지 않는다")
            post.append("게이트 기록을 남기지 못했다 — 진행판에 기록하지 않는다")
            rc = 1
        elif dev_b.get("_gate_stage") == "P6":
            t, rv = dev_b.get("track"), dev_b.get("rev")
            out.append("[gate_batch] 초록(P6 결과) — 회차 트리에서 진행판에 기록한다(env.sh 의 dlp, 그 묶음이 파동 밖일 때). "
                       "순서는 SKILL.md «P6 닫은 뒤»:\n"
                       f"  dlp add-evidence {t} {rv} regression --phase P6 --test-ref <회귀 테스트> --red-proven --note \"<GAP·명령·실패 요약>\""
                       "   (결과의 fixes 마다)\n"
                       f"  dlp add-evidence {t} {rv} note --phase P6 --theme <근본 원인> --redesign --note \"<무엇을 바꿨나>\""
                       "   (결과 notes 에 «재설계: …» 가 있을 때만)\n"
                       f"  dlp add-evidence {t} {rv} gate --phase P2 --result GREEN --head-commit {dev_head} "
                       f"--command \"scripts/remote_ci.sh (rcm #{job}, scope full)\" --carry-p3   # 새 head — P3~P6 pass·counts 가 되돌아간다"
                       "(바뀐 파일이 전부 화면과 무관하면 P3 만 이어받는다)\n"
                       f"  dlp set-head {t} {rv} {dev_head}\n"
                       f"  DLP_AC_ROOT=<묶음 트리> dlp add-evidence {t} {rv} ac_check --spec <승인 스펙> --head-commit {dev_head}"
                       "   (수용조건 대조 표지 리비전만)\n"
                       "  그다음 P3~P5 를 이 head 로 다시 통과시키고(P5 재감사가 GAP 재판정 겸용) counts 를 적은 뒤 P6 pass")
            brief_next = (f"진행판(P6 결과) — SKILL.md «P6 닫은 뒤» 순서: 결과의 fixes 마다 dlp add-evidence {t} {rv} regression → "
                          f"gate: dlp add-evidence {t} {rv} gate --phase P2 --result GREEN --head-commit {dev_head} --carry-p3 ... → set-head → (표지 리비전) ac_check")
        else:
            t, rv = dev_b.get("track"), dev_b.get("rev")
            out.append("[gate_batch] 초록 — 회차 트리에서 진행판에 기록한다(env.sh 의 dlp, 파동 밖):\n"
                       f"  dlp add-evidence {t} {rv} gate --phase P2 --result GREEN --head-commit {dev_head} "
                       f"--command \"scripts/remote_ci.sh (rcm #{job}, scope full)\" --carry-p3\n"
                       f"  dlp set-head {t} {rv} {dev_head}\n"
                       f"  DLP_AC_ROOT=<묶음 트리> dlp add-evidence {t} {rv} ac_check --spec <승인 스펙> --head-commit {dev_head}"
                       "   (수용조건 대조 표지 리비전만 — 대조 리뷰 기록도, SKILL.md «P2 닫은 뒤»)\n"
                       f"  dlp set-phase {t} {rv} P2 pass --side logic   (ui 절반도 — SKILL.md «P2 닫은 뒤»)")
            brief_next = (f"진행판: dlp add-evidence {t} {rv} gate --phase P2 --result GREEN --head-commit {dev_head} "
                          f"--command \"scripts/remote_ci.sh (rcm #{job}, scope full)\" --carry-p3 (이어서 set-head·ac_check·set-phase — «P2 닫은 뒤»)")
    elif rc0 == 0 and rc == 0:
        out.append("[gate_batch] 초록이면 그 묶음 워크트리의 스크립트로 봉인한다: "
                   f"qcw \"{wt}\" --file \"$LEDGER\" set-gate <case> GREEN --log {a.log}")
        brief_next = f"초록이면 그 묶음 워크트리의 스크립트로 봉인한다: qcw \"{wt}\" --file \"$LEDGER\" set-gate <case> GREEN --log {a.log}"
    elif rc0 == 0:
        out.append("[gate_batch] ⛔ remote_ci.sh 는 0 으로 끝났지만 결과가 «이 트리의 지금 HEAD 의 초록» 으로 확인되지 않는다 — "
                   "set-gate 하지 않는다(원장을 건드리지 않는다). 위 대조 사유를 고친 뒤(HEAD 를 움직였으면 push 하고) 다시 낸다")
    elif rc == 1 and a.kind == "dev":
        st = dev_b.get("_gate_stage") or "P2"
        reopen = (f"complete 로 닫힌 P6 차례를 먼저 다시 열고(dbr p6-gaps --bundle {a.bundle} --reopen --why \"<게이트 빨강 "
                  f"rcm #{job or '<번호>'}>\") " if st == "P6" else "")
        out.append(f"[gate_batch] 게이트 빨강 — 로그의 실패한 검사를 보고 {reopen}같은 묶음으로 다음 {st} 파동을 열어 워커에게 "
                   f"고치게 한다(SKILL.md «{st} 닫은 뒤»). 진행판에는 기록하지 않는다. 실패한 검사 이름이 없으면 인프라로 보고 같은 "
                   "sha 로 다시 낸다")
    elif status == "red":
        out.append(f"[gate_batch] 게이트 빨강 — 실패한 검사: {', '.join(checks[:6]) or '?'}. 그 묶음만 3 으로 되돌린다")
    elif status == "stale":
        out.append("[gate_batch] 이 결과는 이 트리의 지금 HEAD 의 것이 아니다(stale) — 원장을 건드리지 않는다. 지금 HEAD 로 다시 낸다")
    elif status == "infra":
        out.append(f"[gate_batch] 인프라 실패({ftype}) — 실패한 검사 이름이 없거나 환경 종료코드다. 원장을 건드리지 않는다. "
                   "같은 sha 로 다시 낸다")
    elif rc == 1:
        out.append("[gate_batch] 게이트 빨강 — 로그에 실패한 검사 이름이 있으면 그 묶음만 3 으로 되돌린다. "
                   "이름이 없으면 인프라로 다룬다(원장을 건드리지 않는다)")
    else:
        out.append(f"[gate_batch] 게이트를 돌리지 못했다(인프라 · {status}) — 원장을 건드리지 않는다. 같은 sha 로 다시 낸다")
    if a.kind == "dev":
        # dev 갈래의 rc 는 위 대조(round.py gate-check)가 정한다. 요약에는 같은 기준(시작·끝 HEAD · 서버 sha)을 싣기만 한다
        if status in ("green", "red", "infra"):
            st_ft, why = stale_reasons(head_start, head_end, result_sha(rj))
            if st_ft:
                post.append(why)
                status, ftype = "stale", st_ft
        if status == "green" and rc != 0:
            status, ftype = "unknown", "dev_post_check"
        if not log_ok:
            post.append(log_why)
            status, ftype = "unknown", "log_mismatch"
    # 최종 status 가 정해진 뒤에 판정한다 — summary 대조(summary_issues)와 같은 함수다
    partial = list_partial_of(status, text)
    if partial:
        # 위 안내(qa: 그 묶음만 3 으로 · dev: 다음 P2/P6 파동)보다 먼저 할 일이다 — develop-batch 도 이 줄로 받는다
        out.append(f"[gate_batch] ⚠️ {FULL_LIST_HINT}")
    ec = rj.get("exit_code")
    fs = rj.get("failed_step")
    jid = result_job(rj) or str((this_rec or {}).get("job") or "")
    summary = dict(base, status=status, failure_type=ftype, rc=rc, remote_ci_rc=rc0, source_sha=result_sha(rj),
                   head_at_end=head_end, job_id=int(jid) if jid.isdigit() else None,
                   failed_step=fs if isinstance(fs, str) and fs else None, failed_checks=checks,
                   failed_checks_source=checks_src, log_sha256=file_sha,
                   log_bytes=os.path.getsize(log_abs) if os.path.isfile(log_abs) else None, finished_at=utc_now(),
                   state=rj.get("state"), exit_code=ec if isinstance(ec, int) and not isinstance(ec, bool) else None,
                   url=rj.get("url") if isinstance(rj.get("url"), str) else None, steps=steps_of(rj),
                   record_updated=record_changed, minutes=round(mins, 1), problems=[_cut(p) for p in post][:5],
                   # 첫 실패에서 멈춘 판이면 failed_checks·fail_excerpt 는 «중단 전 관측된» 것이다 — 총수로 읽지 않는다
                   test_fail_fast=partial, failure_list_complete=not partial)
    if status != "green":
        summary["fail_excerpt"] = fail_excerpt(text)
        summary["tail"] = tail_of(text)
    werr = write_summary(wt, summary)
    if werr:
        out.append(f"[gate_batch] ⚠️ {werr} — 요약 파일은 «도는 중» 으로 남는다(초록으로 읽히지 않는다)")
    if getattr(a, "brief", False):
        print(brief_of_summary(summary, rc, brief_next), flush=True)     # 600자 이하 한 줄 — 실패 이름(없으면 사유)·종료코드·원본 로그 경로·다음 안내
        return rc
    print("\n".join(out), flush=True)
    print(summary_line(summary), flush=True)     # 화면 마지막 줄 — 오케스트레이터는 `tail -1` 만 읽는다
    return rc


# ---------------------------------------------------------------- last-job
def cmd_last_job(a):
    probs, branch = worktree_problems(a.worktree, git(os.getcwd(), "rev-parse", "--show-toplevel"))
    if probs:
        eprint("⛔ [gate_batch] 잡 번호를 읽지 않는다")
        for p in probs:
            eprint(f"   · {p}")
        return 1
    wt = real(a.worktree)
    # 기본은 이 스크립트의 run 이 남긴 자기 기록이다. --any-scope 일 때만 범위를 모르는 rcm-last-job 을 본다.
    rec, f, why = read_record(wt, RCM_RECORD if a.any_scope else GATE_RECORD)
    if why:
        eprint(f"⛔ [gate_batch] {why}")
        eprint("   큐 화면(rcm jobs)으로 «내 잡» 을 고르지 마라 — 요청자 라벨을 이 기계의 세션이 다 같이 쓴다.")
        return 1
    head = git(wt, "rev-parse", "HEAD")
    probs = record_problems(rec, branch, head, a.allow_stale, a.any_scope)
    if probs:
        eprint(f"⛔ [gate_batch] {f}")
        for p in probs:
            eprint(f"   · {p}")
        return 1
    stale = rec["sha"] and head and not head.startswith(rec["sha"])
    print(rec["job"])
    eprint(f"✓ [gate_batch] 잡 #{rec['job']} — {rec['branch']} @ {rec['sha'][:9]}"
           + (f" · scope={rec['scope']}" if rec["scope"] else " · 범위 모름(rcm-last-job — set-gate 증거로 쓰지 않는다)")
           + (" · ⚠️ 지금 HEAD 의 게이트가 아니다(--allow-stale)" if stale else ""))
    if not a.any_scope:
        later, _lf, _lw = read_record(wt, RCM_RECORD)
        if later and later["job"] != rec["job"]:
            eprint(f"  (그 뒤 이 워크트리에서 다른 잡 #{later['job']} 이 나갔다 — --fast·--test 같은 잡이다. "
                   f"게이트 잡은 #{rec['job']} 이다)")
    return 0


# ---------------------------------------------------------------- summary
def read_summary(wt):
    p = os.path.join(wt, SUMMARY_FILE)
    if os.path.islink(p) or not os.path.isfile(p):
        return None, f"요약 파일이 없다({p}) — gate_batch.py run 이 남긴다"
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, f"요약 파일을 못 읽었다({p}): {exc}"
    if not isinstance(d, dict):
        return None, f"요약 파일의 모양이 틀렸다({p})"
    return d, None


def summary_issues(d, wt, head_now):
    """요약이 원본 로그로 뒷받침되나 → 어긋난 것 목록(비면 믿어도 된다).

    ① 원본 로그가 이 워크트리 build/ 안에 있고 sha256 이 같다 ② 요약이 결과 JSON 에서 옮긴 칸(sha·잡·상태·failed_step·
    종료코드)이 지금 로그의 결과 JSON 과 같다 ③ 상태가 원본으로 다시 판정한 값과 맞는다 ④ 초록이면 시작·끝 HEAD·서버 sha 가
    같고 그것이 **지금** HEAD 다(그 뒤 커밋이 생기면 그 초록은 지금 트리의 것이 아니다)."""
    issues = []
    if d.get("schema_version") != SUMMARY_SCHEMA:
        issues.append(f"요약 schema_version 이 {SUMMARY_SCHEMA} 이 아니다({d.get('schema_version')!r})")
    st, ft = d.get("status"), d.get("failure_type")
    if st not in STATUSES:
        issues.append(f"모르는 status({st!r})")
    if ft == "running":
        issues.append("이 요약은 «도는 중» 이다 — 게이트가 아직 돌거나 중간에 끊겼다(결과가 아니다)")
        return issues
    raw = d.get("raw_log_path")
    build = real(os.path.join(wt, LOG_DIR))
    if not isinstance(raw, str) or not real(raw).startswith(build + os.sep):
        issues.append(f"원본 로그 경로가 이 워크트리 build/ 밖이다({raw!r})")
        return issues
    if os.path.islink(raw) or not os.path.isfile(raw):
        issues.append(f"원본 로그가 없다({raw})")
        return issues
    with open(raw, "rb") as fh:
        body = fh.read()
    if hashlib.sha256(body).hexdigest() != d.get("log_sha256"):
        issues.append("원본 로그의 sha256 이 요약과 다르다 — 로그를 고쳤거나 다른 실행의 로그다")
        return issues
    rj = last_result_json(body)
    ec = rj.get("exit_code")
    fs = rj.get("failed_step")
    jj = result_job(rj)
    pairs = (("source_sha", result_sha(rj)), ("state", rj.get("state")),
             ("failed_step", fs if isinstance(fs, str) and fs else None),
             ("exit_code", ec if isinstance(ec, int) and not isinstance(ec, bool) else None))
    for key, val in pairs:
        if d.get(key) != val:
            issues.append(f"요약의 {key}({d.get(key)!r})가 원본 결과 JSON({val!r})과 다르다")
    if jj and d.get("job_id") != int(jj):
        issues.append(f"요약의 job_id({d.get('job_id')!r})가 원본 결과 JSON(#{jj})과 다르다")
    # 옛 요약(이 칸이 없던 판)은 건너뛴다. 있으면 원본 로그의 표지와 같아야 한다 — «부분» 을 «전부» 로 덮어 쓴 요약을 막는다
    if "failure_list_complete" in d:
        part = list_partial_of(st, body)
        if d.get("failure_list_complete") is not (not part) or d.get("test_fail_fast") is not part:
            issues.append(f"요약의 failure_list_complete({d.get('failure_list_complete')!r})·test_fail_fast"
                          f"({d.get('test_fail_fast')!r})가 원본 로그의 «첫 실패에서 멈춘 판» 표지({part})와 다르다")
    rc0 = d.get("remote_ci_rc")
    base_st, base_ft = classify(rc0 if isinstance(rc0, int) else -1, rj, bool(d.get("record_updated")),
                                bool(d.get("no_wait")))
    if st == "green":
        if base_st != "green":
            issues.append(f"요약은 green 인데 원본 결과로 다시 판정하면 {base_st}({base_ft})다")
        src = d.get("source_sha")
        if not (src and src == d.get("head_at_start") == d.get("head_at_end")):
            issues.append("초록인데 시작 HEAD · 끝 HEAD · 서버 sha 가 다 같지 않다")
        if d.get("rc") != 0:
            issues.append(f"초록인데 종료코드가 0 이 아니다({d.get('rc')!r})")
        if head_now != src:
            issues.append(f"지금 HEAD({(head_now or '?')[:9]})가 요약의 sha({(src or '?')[:9]})가 아니다 — 게이트 뒤 커밋이 "
                          "생겼다. 이 초록은 지금 트리의 것이 아니다")
    elif st == "stale":
        if not stale_reasons(d.get("head_at_start"), d.get("head_at_end"), d.get("source_sha"))[0]:
            issues.append("stale 인데 시작 HEAD · 끝 HEAD · 서버 sha 가 다 같다")
    elif st in ("red", "infra", "cancelled", "timeout", "submit_error") and (base_st, base_ft) != (st, ft):
        issues.append(f"요약({st} · {ft})이 원본 결과로 다시 판정한 값({base_st} · {base_ft})과 다르다")
    return issues


def cmd_summary(a):
    probs, _branch = worktree_problems(a.worktree, git(os.getcwd(), "rev-parse", "--show-toplevel"))
    if probs:
        eprint("⛔ [gate_batch] 요약을 읽지 않는다")
        for p in probs:
            eprint(f"   · {p}")
        return 1
    wt = real(a.worktree)
    d, why = read_summary(wt)
    if why:
        eprint(f"⛔ [gate_batch] {why}")
        return 1
    issues = summary_issues(d, wt, git(wt, "rev-parse", "HEAD"))
    if issues:
        eprint("⛔ [gate_batch] 요약을 믿지 않는다 — 원본 로그와 어긋난다:")
        for i in issues:
            eprint(f"   · {i}")
        return 1
    eprint(f"✓ [gate_batch] 요약이 원본 로그와 맞는다 — {d.get('status')} · {(d.get('source_sha') or '?')[:9]}"
           f" · 잡 #{d.get('job_id')}")
    print(summary_line(d))
    return 0


# ---------------------------------------------------------------- 자기검증
FAKE_ROUND_PY = r'''#!/usr/bin/env python3
# 가짜 round.py — gate-check 만 흉내 낸다. 부를 때마다 횟수를 적고, 몇 번째 호출에서 거부할지 env 로 고른다.
import json, os, subprocess, sys
cnt_file = os.environ.get("FAKE_ROUND_COUNTER")
n = 1
if cnt_file:
    n = (int(open(cnt_file).read() or "0") if os.path.exists(cnt_file) else 0) + 1
    open(cnt_file, "w").write(str(n))
rc = int(os.environ.get("FAKE_ROUND_RC2" if n >= 2 else "FAKE_ROUND_RC", "0") or "0")
if rc:
    print(f"[fake round] gate-check 거부 (호출 {n})", file=sys.stderr)
    sys.exit(rc)
a = sys.argv[1:]
if a[2:3] != ["gate-check"]:
    print(f"[fake round] 모르는 명령 {a}", file=sys.stderr)
    sys.exit(2)
spec = json.load(open(a[a.index("--round") + 1], encoding="utf-8"))
b = a[a.index("--bundle") + 1]
wt = next(x["worktree"] for x in spec["bundles"] if x["id"] == b)
head = os.environ.get("FAKE_ROUND_HEAD") or subprocess.run(
    ["git", "-C", wt, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
if n >= 2 and os.environ.get("FAKE_ROUND_CLOBBER"):
    # 게이트 뒤 재대조 사이에 같은 트리의 다른 잡이 기록을 덮어쓴 흉내(PR #629 Codex C-3)
    gd = subprocess.run(["git", "-C", wt, "rev-parse", "--absolute-git-dir"], capture_output=True, text=True).stdout.strip()
    open(os.path.join(gd, "rcm-last-job"), "w").write("999 feat/b0 " + "e" * 40 + "\n")
print(head)
if os.environ.get("FAKE_ROUND_STAGE"):      # 3판 round.py 는 둘째 줄에 그 HEAD 를 낸 단계(P2·P6)를 낸다
    print(os.environ["FAKE_ROUND_STAGE"])
'''


FAKE_REMOTE_CI = r'''#!/usr/bin/env bash
# 가짜 remote_ci.sh — 게이트를 돌리지 않는다. 어디서 불렸는지와 인자를 찍고 잡 기록만 남긴다.
echo "[fake remote_ci] cwd=$(pwd -P) args=$*"
if [ -n "${FAKE_GATE_NO_RECORD:-}" ] && [ -z "${FAKE_GATE_FIXTURE:-}" ]; then
  echo "━━━ [remote_ci] ⛔ 제출하지 못했다 (가짜)"; exit 2
fi
gd="$(git rev-parse --absolute-git-dir)"
sha="${FAKE_GATE_SHA:-$(git rev-parse HEAD)}"
job="${FAKE_GATE_JOB:-901}"
br="$(git rev-parse --abbrev-ref HEAD)"
[ -n "${FAKE_GATE_NO_RECORD:-}" ] || printf '%s %s %s\n' "${FAKE_GATE_RECORD_JOB:-$job}" "$br" "$sha" > "$gd/rcm-last-job"
if [ -n "${FAKE_GATE_WAIT_FILE:-}" ]; then      # 시험이 «도는 동안» 의 요약을 읽을 수 있게 멈춘다(최대 60초)
  n=0; while [ ! -e "${FAKE_GATE_WAIT_FILE}" ] && [ $n -lt 1200 ]; do sleep 0.05; n=$((n+1)); done
fi
if [ -n "${FAKE_GATE_MOVE_HEAD:-}" ]; then      # 게이트가 도는 사이 그 트리에 커밋이 생겼다
  echo "// moved" >> lib/moved.dart; git add -A >/dev/null 2>&1; git commit -qm "게이트 도중 커밋(가짜)" >/dev/null 2>&1
fi
if [ -n "${FAKE_GATE_CLOBBER_LOG:-}" ]; then    # 같은 로그 파일에 다른 쪽이 썼다(원본 ≠ 이번 출력)
  # 남은 출력보다 크게 붙인다 — 작으면 gate_batch 의 다음 쓰기가 그 자리를 다시 덮어 흔적이 안 남는다
  head -c 200000 /dev/zero | tr '\0' 'x' >> build/gate.log
fi
if [ -n "${FAKE_GATE_FIXTURE:-}" ]; then        # 실제 스트림 로그 모양(fixtures/gate)을 그대로 낸다
  # remote_ci.sh 가 찍는 줄(큐에 넣는다 · 게이트 통과)은 로컬에서 fetch 한 sha, rcm 이 찍는 줄(submitted · 결과 JSON)은
  #   서버가 ref 를 확정한 sha 다. FAKE_GATE_SRC_SHA 는 서버 쪽만 바꾼다 — 그사이 원격 브랜치가 움직인 실제 stale 로그 모양
  src="${FAKE_GATE_SRC_SHA:-$sha}"
  sed -e "s/__SRV_SHA__/${src}/g" -e "s/__SRV_SHA7__/${src:0:7}/g" -e "s/__SHA__/${sha}/g" -e "s/__SHA8__/${sha:0:8}/g" \
      -e "s/__SHA7__/${sha:0:7}/g" -e "s/__JOB__/${job}/g" -e "s|__BRANCH__|${br}|g" "${FAKE_GATE_FIXTURE}"
  exit "${FAKE_GATE_RC:-0}"
fi
i=0; while [ $i -lt 200 ]; do echo "step $i ok"; i=$((i+1)); done
st=succeeded; [ "${FAKE_GATE_RC:-0}" = 0 ] || st=failed
if [ -n "${FAKE_GATE_BAD_SOURCE:-}" ]; then
  printf '{"job_id": %s, "state": "%s", "source": "git"}\n' "${FAKE_GATE_JOB:-901}" "$st"
else
  printf '{"job_id": %s, "state": "%s", "source": {"sha": "%s"}}\n' "${FAKE_GATE_JOB:-901}" "$st" "${FAKE_GATE_SHA:-$(git rev-parse HEAD)}"
fi
if [ "${FAKE_GATE_RC:-0}" = 0 ]; then echo "━━━ [remote_ci] ✅ 게이트 통과 (가짜)"; else echo "FAIL: 가짜 실패"; fi
exit "${FAKE_GATE_RC:-0}"
'''


SUMMARY_INTERFACE_KEYS = ("status", "failure_type", "source_sha", "head_at_start", "head_at_end", "job_id", "scope",
                          "branch", "failed_step", "failed_checks", "raw_log_path", "log_sha256", "finished_at")


def names_exit_codes_in_local_ci(path):
    """local_ci.sh 의 `_names_exit` 가 이름을 **안 대는** 종료코드 집합(0 포함) — 못 찾으면 None."""
    try:
        with open(path, encoding="utf-8") as fh:
            body = fh.read()
    except OSError:
        return None
    m = re.search(r'^_names_exit\(\)\s*\{[^\n]*\n\s*case "\$1" in ([0-9|]+)\)', body, re.M)
    return {int(x) for x in m.group(1).split("|")} if m else None


def ledger_module():
    """원장 스크립트(qa_case.py)를 모듈로 읽는다 — 자기검증이 원장의 실제 결합 함수(gate_binding)로 기록을 대조한다.
    원장 파일을 고치지 않고, 모형 레포의 git 디렉토리만 읽는다. 못 읽으면 None(그 검사들이 이름을 대고 빨개진다)."""
    try:
        spec = importlib.util.spec_from_file_location("qa_case_for_gate_selftest", os.path.join(ROOT, LEDGER_SCRIPT))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod if callable(getattr(mod, "gate_binding", None)) else None
    except Exception:          # noqa: BLE001 — 원장 쪽이 무엇으로 깨지든 «못 읽었다» 로 접는다(검사가 빨개진다)
        return None


def ledger_record_re():
    """qa_case.py 의 _GATE_RECORD_RE 를 소스에서 그대로 꺼낸다(원장이 기록을 읽는 꼴과 한 벌인지 대조하려고)."""
    try:
        with open(os.path.join(ROOT, LEDGER_SCRIPT), encoding="utf-8") as fh:
            m = re.search(r'^_GATE_RECORD_RE = re\.compile\(r"(.+?)"\)', fh.read(), re.M)
        return re.compile(m.group(1)) if m else None
    except (OSError, re.error):
        return None


def selftest_summary_pure(check):
    """요약 분류의 순수 판정 — 파일·git 을 안 본다."""
    sha = "a" * 40

    def j(state, ec=None, fs=None, **kw):
        return dict({"job_id": 1, "state": state, "exit_code": ec, "failed_step": fs, "source": {"sha": sha}}, **kw)

    check("분류: succeeded·0 이 green 이 아니다", classify(0, j("succeeded", 0), True, False) == ("green", None))
    for code in INFRA_EXIT_CODES:
        check(f"분류: failed·exit {code}(이름 안 대는 값)가 infra 가 아니다",
              classify(1, j("failed", code, "test"), True, False) == ("infra", "infra_exit_code"))
    check("분류: failed·exit 1·failed_step 이 red 가 아니다", classify(1, j("failed", 1, "test"), True, False) == ("red", "check_failed"))
    check("분류: failed·exit 2·failed_step 이 red 가 아니다(local_ci 는 2 에도 이름을 댄다)",
          classify(1, j("failed", 2, "analyze"), True, False) == ("red", "check_failed"))
    check("분류: failed·이름 없음이 infra(no_failed_step)가 아니다",
          classify(1, j("failed", 1, None), True, False) == ("infra", "no_failed_step"))
    check("분류: 빈 문자열 failed_step 을 이름으로 쳤다", classify(1, j("failed", 1, ""), True, False)[0] == "infra")
    check("분류: lost 가 infra(job_lost)가 아니다", classify(2, j("lost"), True, False) == ("infra", "job_lost"))
    check("분류: cancelled·timed_out 을 구분하지 못했다",
          classify(2, j("cancelled"), True, False)[0] == "cancelled" and classify(2, j("timed_out", 143), True, False)[0] == "timeout")
    check("분류: 안 끝난 잡(running)을 판정했다", classify(2, j("running"), True, False) == ("unknown", "not_finished"))
    check("분류: 끊고 나온 대기(detached)를 판정했다", classify(2, j("running", detached=True), True, False) == ("unknown", "detached"))
    check("분류: 종료코드 0 인데 서버가 failed 라는 것을 믿었다", classify(0, j("failed", 1, "test"), True, False) == ("unknown", "rc_state_mismatch"))
    check("분류: 종료코드 1 인데 서버가 succeeded 라는 것을 초록으로 접었다",
          classify(1, j("succeeded", 0), True, False) == ("unknown", "rc_state_mismatch"))
    check("분류: succeeded 인데 exit_code 가 0 이 아닌 것을 초록으로 쳤다", classify(0, j("succeeded", 1), True, False)[0] == "unknown")
    check("분류: 결과 JSON·잡 기록 없는 2 가 submit_error 가 아니다", classify(2, {}, False, False) == ("submit_error", "no_job"))
    check("분류: 잡 기록은 생겼는데 결과 JSON 이 없는 것을 제출 실패로 단정했다", classify(2, {}, True, False) == ("unknown", "no_result_json"))
    check("분류: 결과 JSON 없는 0 을 초록으로 쳤다(재료가 없으면 unknown)", classify(0, {}, True, False) == ("unknown", "no_result_json"))
    check("분류: --no-wait 접수를 판정했다", classify(0, j("queued"), True, True) == ("unknown", "not_waited"))
    check("분류: 상태 집합 밖의 값을 냈다", all(classify(*x)[0] in STATUSES for x in (
        (0, j("succeeded", 0), True, False), (1, j("failed", 5), True, False), (2, {}, False, False), (3, j("weird"), True, False))))

    # local_ci.sh 의 «이름 안 대는 종료코드» 와 한 벌이다 — 그쪽에 값이 늘면 여기 분류도 같이 늘려야 한다
    want = names_exit_codes_in_local_ci(os.path.join(ROOT, "scripts", "local_ci.sh"))
    check(f"local_ci.sh `_names_exit` 의 이름 안 대는 종료코드({sorted(want) if want else '못 찾음'})가 "
          f"INFRA_EXIT_CODES+0 과 다르다", want is not None and want == {0, *INFRA_EXIT_CODES})

    check("서버 sha: 기다린 잡의 source.sha 를 못 읽었다", result_sha(j("succeeded")) == sha)
    check("서버 sha: --no-wait 의 맨 위 sha 를 못 읽었다", result_sha({"job_id": 2, "sha": "b" * 40}) == "b" * 40)
    check("서버 sha: 모양이 틀린 sha 를 받았다", result_sha({"source": {"sha": "nothex!"}}) is None
          and result_sha({"source": "git"}) is None)
    check("잡 번호: 불리언을 잡 번호로 받았다", result_job({"job_id": True}) == "" and result_job({"id": 7}) == "7")
    names, src = failed_checks_of({}, "x\n::rcm::fail::test\n::rcm::fail::analyze\n::rcm::fail::test\n")
    check("실패 이름: failures[] 가 없을 때 로그 표지로 물러서지 못했다", names == ["test", "analyze"] and src == "log_markers")
    names, src = failed_checks_of({"failures": [{"name": "a"}, {"bad": 1}, "x"], "failed_step": "b"}, "")
    check("실패 이름: failures[] 정본 + failed_step 을 못 모았다(모양이 틀린 항목은 건너뛴다)", names == ["a", "b"] and src == "result_json")
    long = "FAIL: " + "가" * 500
    ex = fail_excerpt(f"{long}\n  첫째\n  둘째\n  셋째\nrcm: failed: test\n")
    check("발췌: FAIL: 줄 + 들여쓴 두 줄 + rcm failed 줄이 아니다",
          len(ex) == 4 and ex[1] == "  첫째" and ex[2] == "  둘째" and ex[3] == "rcm: failed: test" and len(ex[0]) == LINE_MAX)
    check("발췌: 상한을 넘겼다", len(fail_excerpt("FAIL: x\n" * 100)) == EXCERPT_MAX_LINES)
    check("부분 표지: 줄 전체가 표지일 때만 읽는다(문장 속 언급·들여쓴 줄은 아니다)",
          test_list_partial("x\n::local_ci::test::partial\ny\n") and test_list_partial(b"::local_ci::test::partial\n")
          and not test_list_partial("안내: ::local_ci::test::partial 은 …\n  ::local_ci::test::partial\n")
          and not test_list_partial(""))
    mark = "x\n::local_ci::test::partial\n"
    check("부분 판정: red 가 아닌 status(infra·timeout·cancelled·stale·unknown·green)에 부분 목록을 붙였다",
          list_partial_of("red", mark) and not any(list_partial_of(st, mark) for st in STATUSES if st != "red")
          and not list_partial_of("red", "x\n"))
    # 짝 잠금 — local_ci.sh 가 실제로 그 줄을 낸다(글자를 바꾸면 여기서 빨개진다)
    try:
        with open(os.path.join(ROOT, "scripts", "local_ci.sh"), encoding="utf-8") as fh:
            lsrc = fh.read()
    except OSError:
        lsrc = ""
    check("부분 표지: local_ci.sh 가 표지 줄(`  echo \"::local_ci::test::partial\"`)을 안 낸다 — 짝이 끊겼다",
          '\n  echo "::local_ci::test::partial"\n' in lsrc)
    tl = tail_of("a\n::rcm::progress::1/3::test::run\n#12 running · step 1\n\nb\n")
    check("꼬리: 진행 폴링 줄·빈 줄을 뺐다", tl == ["a", "b"])

    st, _w = stale_reasons(sha, sha, sha)
    check("대조: 셋이 같은데 stale 이라고 했다", st is None)
    check("대조: 끝 HEAD 가 달라도 stale 이 아니다", stale_reasons(sha, "b" * 40, sha)[0] == "head_moved")
    check("대조: 서버 sha 가 달라도 stale 이 아니다", stale_reasons(sha, sha, "c" * 40)[0] == "source_sha_mismatch")
    check("대조: 끝 HEAD 를 못 읽었는데(None) 같다고 했다", stale_reasons(sha, None, sha)[0] == "head_moved")
    rec = {"job": "1", "branch": "fix/qa-x", "sha": sha, "scope": ""}
    r = qa_post_check(0, "green", None, j("succeeded", 0), rec, sha, sha, False)
    check("사후 대조: 다 맞는 초록을 0·기록 남김으로 안 냈다", r[0] == 0 and r[1] == "green" and r[4] is True and r[3] == [])
    r = qa_post_check(0, "green", None, j("succeeded", 0), dict(rec, job="9"), sha, sha, False)
    check("사후 대조: 남의 잡 기록을 이번 초록으로 받았다", r[0] == 1 and r[2] == "job_record_mismatch" and r[4] is False)
    r = qa_post_check(0, "green", None, j("succeeded", 0), None, sha, sha, False)
    check("사후 대조: 잡 기록 없는 초록을 받았다", r[0] == 1 and r[2] == "no_job_record" and r[4] is False)
    r = qa_post_check(0, "green", None, {"job_id": 1, "state": "succeeded", "exit_code": 0}, rec, sha, sha, False)
    check("사후 대조: 서버 sha 없는 초록을 받았다", r[0] == 1 and r[2] == "no_source_sha")
    r = qa_post_check(1, "red", "check_failed", j("failed", 1, "test"), rec, sha, sha, False)
    check("사후 대조: 이 HEAD 의 빨강을 바꿨거나 full 기록 대상으로 쳤다(1·red·full 안 남김)",
          r[0] == 1 and r[1] == "red" and r[4] is False)
    r = qa_post_check(1, "red", "check_failed", dict(j("failed", 1, "test"), source={"sha": "d" * 40}), rec, sha, sha, False)
    check("사후 대조: 다른 sha 의 빨강을 이 HEAD 의 빨강으로 냈다", r[0] == 1 and r[1] == "stale" and r[4] is False)
    r = qa_post_check(2, "cancelled", "cancelled", j("cancelled"), rec, sha, sha, False)
    check("사후 대조: 취소의 종료코드를 바꿨다", r[0] == 2 and r[1] == "cancelled")
    r = qa_post_check(0, "unknown", "not_waited", {"job_id": 1, "state": "queued"}, rec, sha, sha, True)
    check("사후 대조: sha 없는 --no-wait 접수를 실패로 바꿨거나 full 기록 대상으로 쳤다(접수는 됐다 · 초록은 아니다)",
          r[0] == 0 and r[4] is False)
    lre = ledger_record_re()
    for line, want in ((f"0 fix/qa-x {sha} running", ("0", "running")), (f"902 fix/qa-x {sha} stale", ("902", "stale")),
                       (f"0 fix/qa-x  running", ("0", "running")), (f"901 fix/qa-x {sha} full", ("901", "full"))):
        m = lre.match(line) if lre else None
        check(f"원장 정규식(qa_case.py _GATE_RECORD_RE)이 기록 {line.split()[-1]} 을 같은 꼴로 못 읽는다",
              bool(m) and (m.group(1), m.group(4)) == want and parse_record(line + "\n") is not None)
    for r_ in ((0, "green"), (1, "red"), (1, "infra"), (2, "cancelled")):
        got = qa_post_check(r_[0], r_[1], None, j("succeeded" if r_[1] == "green" else "failed", 0 if r_[0] == 0 else 1,
                                                    "test" if r_[1] == "red" else None), rec, sha, "e" * 40, False)
        check(f"사후 대조: 종료코드 {r_[0]} 을 더 «좋은» 쪽으로 바꿨다(0→1 만 허용)", got[0] >= r_[0])


def selftest_summary(check, sb, g, run, read, gate_of, oldwt):
    """게이트 결과 요약 계약(P1-5) — 픽스처마다 run 을 돌려 화면 마지막 줄 · build/gate-summary.json · 종료코드 ·
    원본 로그를 같이 본다. «게이트를 불렀나» 는 가짜 remote_ci 가 찍는 줄과 잡 기록으로 본다."""
    swt = os.path.join(sb, "repo-qa-sum")
    g("worktree", "add", "-q", "-b", "fix/qa-sum", swt)
    sum_p = os.path.join(swt, "build", "gate-summary.json")
    slog = os.path.join(swt, "build", "gate.log")

    def fx(name):
        return os.path.join(FIXTURES, name)

    def line_of(out):
        lines = [ln for ln in out.splitlines() if ln.strip()]
        last = lines[-1] if lines else ""
        if not last.startswith(SUMMARY_MARK):
            return None
        try:
            return json.loads(last[len(SUMMARY_MARK):])
        except ValueError:
            return None

    def file_of():
        try:
            with open(sum_p, encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return None

    def srun(fixture=None, env=None, args=(), wt=swt):
        e = dict(env or {})
        if fixture:
            e["FAKE_GATE_FIXTURE"] = fx(fixture)
        rc, out, err = run("run", "--worktree", wt, *args, env_extra=e)
        return rc, out, err, (line_of(out) or {}), (file_of() or {})

    def sub(name, sha, job, srv=None):
        try:
            with open(fx(name), encoding="utf-8") as fh:
                t = fh.read()
        except OSError:
            return "\0픽스처 없음"      # 픽스처가 사라지면 «원본과 같다» 검사가 예외 없이 빨개진다
        srv = srv or sha
        return (t.replace("__SRV_SHA__", srv).replace("__SRV_SHA7__", srv[:7])
                .replace("__SHA8__", sha[:8]).replace("__SHA7__", sha[:7]).replace("__SHA__", sha)
                .replace("__JOB__", str(job)).replace("__BRANCH__", "fix/qa-sum"))

    def rec_now():
        return parse_record(read(gate_of(swt))) or {}

    def bind_now(log_text):
        """원장(qa_case.py)의 실제 결합 함수로 «이 트리의 지금 HEAD 의 full 게이트» 를 묻는다 → (bind|None, 문제)."""
        if qc is None:
            return "원장 모듈을 못 읽었다", ["import 실패"]
        return qc.gate_binding(swt, head(), log_text)

    qc = ledger_module()

    def head():
        return git(swt, "rev-parse", "HEAD")

    check("전제: 픽스처 열 개가 다 있다", all(os.path.isfile(fx(n)) for n in (
        "green.stream", "red_test.stream", "red_test_partial.stream", "infra_no_step.stream", "infra_exit5.stream",
        "submit_error.stream", "cancelled.stream", "timed_out.stream", "timed_out_partial.stream",
        "no_result_json.stream")))

    # 초록 — 통과 단계와 SHA 만. 요약 줄이 화면 **마지막 줄**이고 파일과 같다. 로그 해시가 원본과 같다.
    h0 = head()
    rc, out, err, s, f = srun("green.stream", {"FAKE_GATE_JOB": "9101"})
    check("요약: 초록에 0 을 안 돌려줬다", rc == 0)
    check("요약: 화면 마지막 줄이 요약 줄이 아니다", bool(s))
    check("요약: 요약 파일이 화면 요약과 다르다", bool(f) and f == s)
    check("요약: 초록이 status=green 이 아니다", s.get("status") == "green" and s.get("failure_type") is None)
    check("요약: 서버가 검사한 sha · 시작 HEAD · 끝 HEAD 가 안 실렸다",
          s.get("source_sha") == h0 and s.get("head_at_start") == h0 and s.get("head_at_end") == h0)
    check("요약: 잡 번호 · 범위 · 브랜치가 안 실렸다",
          s.get("job_id") == 9101 and s.get("scope") == "full" and s.get("branch") == "fix/qa-sum")
    check("요약: 원본 로그 경로가 아니다", s.get("raw_log_path") == real(slog))
    check("요약: 로그 sha256 이 저장된 원본과 다르다", bool(s.get("log_sha256")) and s.get("log_sha256") == sha256_file(slog))
    check("요약: 초록에 통과 단계 수가 없다", (s.get("steps") or {}).get("ok") == 5 and (s.get("steps") or {}).get("total") == 5)
    check("요약: 초록에 실패 발췌·꼬리를 실었다(초록은 단계와 SHA 만)",
          "fail_excerpt" not in s and "tail" not in s and s.get("failed_checks") == [])
    check("요약: 공유 인터페이스 키(원장 담당이 읽는다)가 빠졌다", all(k in s for k in SUMMARY_INTERFACE_KEYS))
    check("요약: status 가 정해진 여덟 값 밖이다", s.get("status") in STATUSES)
    check("요약: 끝난 시각이 없다", isinstance(s.get("finished_at"), str) and s["finished_at"].endswith("Z"))
    check("요약: 원본 로그가 픽스처 출력과 다르다(로그를 거르거나 덧붙였다)",
          read(slog).endswith(sub("green.stream", h0, 9101)) and SUMMARY_MARK not in read(slog))
    check("요약: 초록인데 게이트 기록(full)을 안 남겼다", read(gate_of(swt)) == f"9101 fix/qa-sum {h0} full\n")
    b, _bp = bind_now(read(slog))
    check("원장: 검증된 초록의 기록에 원장 결합(gate_binding)이 안 묶였다",
          isinstance(b, dict) and b.get("job") == "9101" and b.get("source") == "qa-batch-gate-job")
    check("요약: 초록인데 봉인 안내가 없다", "set-gate <case> GREEN" in out)

    # 빨강 — 실패한 검사 이름 · FAIL: 발췌 · 짧은 꼬리. 원본 로그의 FAIL: 줄은 하나도 안 빠진다.
    rc, out, err, s, f = srun("red_test.stream", {"FAKE_GATE_RC": "1", "FAKE_GATE_JOB": "9102"})
    check("요약: 빨강이 1 이 아니다(종료코드를 그대로)", rc == 1)
    check("요약: 빨강이 status=red 가 아니다", s.get("status") == "red" and s.get("failure_type") == "check_failed")
    check("요약: 빨강에 failed_step 이 없다", s.get("failed_step") == "test")
    check("요약: 실패한 검사 이름(failures[])이 다 안 실렸다",
          s.get("failed_checks") == ["test/app/sample_allowance_test.dart", "test", "secret-scan"])
    ex = s.get("fail_excerpt") or []
    check("요약: FAIL: 발췌에 첫 실패 줄과 깨진 테스트가 없다",
          "FAIL: test (exit 1) — 깨진 테스트 2건(최대 80):" in ex and any("sample_allowance_test.dart" in x for x in ex))
    check("요약: 빨강에 짧은 꼬리가 없다", 0 < len(s.get("tail") or []) <= TAIL_MAX_LINES)
    want = sub("red_test.stream", h0, 9102)
    check("요약: 원본 로그의 FAIL: 줄이 빠졌다",
          read(slog).count("FAIL:") == want.count("FAIL:") == 4 and read(slog).endswith(want))
    check("요약: 빨강 로그 sha256 이 원본과 다르다", s.get("log_sha256") == sha256_file(slog))
    check("요약: 빨강 요약 파일이 화면 요약과 다르다", f == s)
    check("요약: 빨강 요약에 공유 인터페이스 키가 빠졌다", all(k in s for k in SUMMARY_INTERFACE_KEYS))
    check("요약: 빨강 안내에 실패한 검사 이름이 없다", "실패한 검사: test/app/sample_allowance_test.dart" in out)
    check("요약: 끝까지 돈 빨강을 «부분 목록» 으로 표시했다(표지가 없으면 failure_list_complete=true)",
          s.get("failure_list_complete") is True and s.get("test_fail_fast") is False and FULL_LIST_HINT not in out)
    check("요약: 끝까지 돈 빨강의 요약을 summary 대조가 믿지 않는다", summary_issues(s, swt, head()) == [])

    # 첫 실패에서 멈춘 빨강(doc 40 PR-5) — 표지가 있으면 목록이 부분이라고 요약 JSON 과 안내에 싣는다(develop-batch 도 이 줄로 받는다)
    rc, out, err, s, f = srun("red_test_partial.stream", {"FAKE_GATE_RC": "1", "FAKE_GATE_JOB": "9112"})
    check("부분: 멈춘 빨강이 1·red 가 아니다(표지는 판정을 안 바꾼다)", rc == 1 and s.get("status") == "red")
    check("부분: 요약 JSON 에 failure_list_complete=false · test_fail_fast=true 가 없다",
          s.get("failure_list_complete") is False and s.get("test_fail_fast") is True and f == s)
    check("부분: 사람용 출력에 «전체 목록 아님 — 수정 파동 전에 --test» 안내가 없다",
          FULL_LIST_HINT in out and "scripts/remote_ci.sh --test" in out)
    check("부분: 안내가 화면 마지막 줄(요약 줄)을 밀어냈다", bool(s))
    check("부분: summary 대조가 원본 표지와 맞는 요약을 거부했다", summary_issues(s, swt, head()) == [])
    forged = dict(s, failure_list_complete=True, test_fail_fast=False)
    check("부분: «부분» 을 «전부» 로 덮어 쓴 요약을 summary 대조가 못 잡는다",
          any("failure_list_complete" in i for i in summary_issues(forged, swt, head())))

    # 인프라 — 실패했는데 스텝 이름이 없다 · local_ci.sh 가 이름을 안 대는 종료코드(5 락 대기)
    rc, out, err, s, f = srun("infra_no_step.stream", {"FAKE_GATE_RC": "1", "FAKE_GATE_JOB": "9103"})
    check("요약: 이름 없는 실패가 infra(no_failed_step)가 아니다",
          rc == 1 and s.get("status") == "infra" and s.get("failure_type") == "no_failed_step")
    rc, out, err, s, f = srun("infra_exit5.stream", {"FAKE_GATE_RC": "1", "FAKE_GATE_JOB": "9104"})
    check("요약: 종료코드 5(락 대기)가 infra(infra_exit_code)가 아니다",
          rc == 1 and s.get("status") == "infra" and s.get("failure_type") == "infra_exit_code" and s.get("exit_code") == 5)
    check("요약: 인프라 실패에 봉인 안내를 냈다", "set-gate <case> GREEN" not in out)

    # 제출 실패 — 잡 번호가 안 생겼다(rc=2). 옛 잡 번호를 이번 잡이라고 하지 않는다
    rc, out, err, s, f = srun("submit_error.stream", {"FAKE_GATE_RC": "2", "FAKE_GATE_NO_RECORD": "1"})
    check("요약: 제출 실패가 2 · submit_error(no_job) 가 아니다",
          rc == 2 and s.get("status") == "submit_error" and s.get("failure_type") == "no_job" and s.get("job_id") is None)
    rc, out, err, s, f = srun("cancelled.stream", {"FAKE_GATE_RC": "2", "FAKE_GATE_JOB": "9105"})
    check("요약: 취소가 cancelled 가 아니다", rc == 2 and s.get("status") == "cancelled")
    rc, out, err, s, f = srun("timed_out.stream", {"FAKE_GATE_RC": "2", "FAKE_GATE_JOB": "9106"})
    check("요약: 시간초과가 timeout 이 아니다(종료코드 143 이어도 인프라가 아니라 시간초과)",
          rc == 2 and s.get("status") == "timeout")
    # 표지가 있어도 timeout 은 «같은 sha 로 다시 낸다» 갈래다 — «수정 전에 --test» 안내·부분 목록 칸을 붙이지 않는다
    rc, out, err, s, f = srun("timed_out_partial.stream", {"FAKE_GATE_RC": "2", "FAKE_GATE_JOB": "9107"})
    check("부분: timeout + 표지에 «--test» 안내나 failure_list_complete=false 를 붙였다(red 일 때만이다)",
          rc == 2 and s.get("status") == "timeout" and FULL_LIST_HINT not in out
          and s.get("failure_list_complete") is True and s.get("test_fail_fast") is False)
    check("부분: timeout + 표지 요약을 summary 대조가 거부했다(쓰는 쪽과 대조하는 쪽의 공식이 다르다)",
          summary_issues(s, swt, head()) == [])

    # 재료가 없다 — 통과 문구만 있고 결과 JSON 이 없으면 초록으로 치지 않는다
    # 전제를 직접 깐다 — 같은 HEAD 의 옛 full 기록(앞 run 들이 남긴 표지와 상관없이). 원장이 그것을 묶는 것까지 본다
    def plant_full():
        open(gate_of(swt), "w").write(f"9101 fix/qa-sum {head()} full\n")
        pb = bind_now(read(slog))[0]
        return isinstance(pb, dict) and pb.get("job") == "9101"
    before_rec = read(gate_of(swt))
    planted = plant_full()
    rc, out, err, s, f = srun("no_result_json.stream", {"FAKE_GATE_JOB": "9107"})
    check("요약: 결과 JSON 없는 «통과» 가 1 · unknown(no_result_json) 이 아니다",
          rc == 1 and s.get("status") == "unknown" and s.get("failure_type") == "no_result_json")
    check("  그때 같은 HEAD 의 옛 full 기록이 남았다(초록이 확인되지 않았다 — unknown 표지여야 한다)",
          planted and rec_now().get("scope") == "unknown" and rec_now().get("job") == "9107")
    check("  그때 봉인 안내를 냈다", "set-gate <case> GREEN" not in out)

    # 사후 대조(qa) — 서버가 다른 sha 를 검사했다 · 게이트 도중 커밋이 생겼다 · 잡 기록이 이번 잡이 아니다
    planted = plant_full()
    rc, out, err, s, f = srun("green.stream", {"FAKE_GATE_JOB": "9108", "FAKE_GATE_SRC_SHA": "e" * 40})
    check("요약: 서버가 다른 sha 를 검사했는데 0 을 냈다(stale)", rc == 1)
    check("  status 가 stale(source_sha_mismatch)가 아니다",
          s.get("status") == "stale" and s.get("failure_type") == "source_sha_mismatch" and s.get("source_sha") == "e" * 40)
    check("  stale 뒤 옛 full 기록이 남았다(원장이 그 기록으로 초록을 묶을 수 있다 — stale 표지여야 한다)",
          planted and rec_now() == {"job": "9108", "branch": "fix/qa-sum", "sha": head(), "scope": "stale"})
    check("  그때 봉인 안내를 냈다", "set-gate <case> GREEN" not in out)
    # 실제 stale 로그 모양 — 통과 줄은 로컬 sha, rcm 의 submitted 줄과 결과 JSON 만 서버 sha 다
    lg = read(slog)
    check("  stale 픽스처가 실제 모양이 아니다(통과 줄은 로컬 sha · JSON 은 서버 sha)",
          f"게이트 통과 (Mac mini · fix/qa-sum @ {head()[:8]} · scope=full)" in lg and f'"sha":"{"e" * 40}"' in lg
          and f"@{'e' * 7})" in lg and lg.endswith(sub("green.stream", head(), 9108, srv="e" * 40)))
    b, bp = bind_now(lg)
    check("원장: stale 뒤 원장 결합이 묶였다(옛 기록이나 rcm-last-job 으로 되돌아갔다)", b is None and any("stale" in x for x in bp))
    # 양성 대조 — 표지가 없으면 원장은 rcm-last-job(로컬 sha 세 칸)과 로그의 통과 줄로 묶는다. 표지가 그 길을 막는다
    gpath = gate_of(swt)
    os.rename(gpath, gpath + ".off")
    b_off, _ = bind_now(lg)
    os.rename(gpath + ".off", gpath)
    check("원장: (양성 대조) 표지를 치우면 rcm-last-job+로그로 묶여야 하는데 안 묶였다 — 시험이 그 길을 못 본다",
          isinstance(b_off, dict) and b_off.get("source") == "rcm-last-job+log")
    rc, out, err, s, f = srun("green.stream", {"FAKE_GATE_JOB": "9109", "FAKE_GATE_MOVE_HEAD": "1"})
    check("요약: 게이트 도중 HEAD 가 움직였는데 0 을 냈다(stale)",
          rc == 1 and s.get("status") == "stale" and s.get("failure_type") == "head_moved"
          and s.get("head_at_start") != s.get("head_at_end") and s.get("head_at_end") == head())
    check("  그때 게이트 기록이 stale 표지가 아니다(움직이기 전 HEAD 의 stale)",
          rec_now().get("scope") == "stale" and rec_now().get("job") == "9109" and rec_now().get("sha") != head())
    h1 = head()
    rc, out, err, s, f = srun("green.stream", {"FAKE_GATE_JOB": "9110", "FAKE_GATE_RECORD_JOB": "9199"})
    check("요약: 잡 기록이 이번 잡이 아닌데 0 을 냈다",
          rc == 1 and s.get("status") == "unknown" and s.get("failure_type") == "job_record_mismatch")
    check("  그때 남의 잡 번호를 게이트 기록(full)에 남겼다",
          "9199" not in read(gate_of(swt)) and rec_now().get("scope") == "unknown" and rec_now().get("job") == "9110")
    rc, out, err, s, f = srun("red_test.stream", {"FAKE_GATE_RC": "1", "FAKE_GATE_JOB": "9111",
                                                   "FAKE_GATE_SRC_SHA": "d" * 40})
    check("요약: 다른 sha 의 빨강을 이 HEAD 의 빨강으로 냈다(stale 이어야 한다 · 종료코드는 1 그대로)",
          rc == 1 and s.get("status") == "stale" and s.get("failed_checks") and rec_now().get("scope") == "stale")
    rc, out, err, s, f = srun("green.stream", {"FAKE_GATE_JOB": "9112", "FAKE_GATE_CLOBBER_LOG": "1"})
    check("요약: 로그 파일이 이번 출력과 다른데 0 을 냈다(원본 ≠ 요약)",
          rc == 1 and s.get("status") == "unknown" and s.get("failure_type") == "log_mismatch"
          and rec_now().get("scope") == "unknown")

    # --no-wait — 결과를 안 기다렸으니 초록이 아니다(unknown · not_waited). 다른 sha 면 그 자리에서 stale
    rc, out, err, s, f = srun("green.stream", {"FAKE_GATE_JOB": "9113"}, args=("--no-wait",))
    check("요약: --no-wait 가 0 · unknown(not_waited) 이 아니다",
          rc == 0 and s.get("status") == "unknown" and s.get("failure_type") == "not_waited" and s.get("job_id") == 9113)
    check("  --no-wait 접수를 full 기록으로 남겼다(결과를 안 기다렸다)",
          rec_now() == {"job": "9113", "branch": "fix/qa-sum", "sha": head(), "scope": "unknown"})
    rc, out, err, s, f = srun("green.stream", {"FAKE_GATE_JOB": "9114", "FAKE_GATE_SRC_SHA": "c" * 40}, args=("--no-wait",))
    check("요약: --no-wait 인데 다른 sha 를 받은 잡을 0 으로 냈다", rc == 1 and s.get("status") == "stale")

    # 거부 — 게이트를 안 부른 경우도 화면 마지막 줄은 요약이다. 파일은 남기지 않는다(남의 트리에 build/ 를 안 만든다)
    nowhere = os.path.join(sb, "nope-sum")
    rc, out, err = run("run", "--worktree", nowhere)
    s = line_of(out) or {}
    check("요약: 거부에 submit_error(refused) 요약 줄이 없다",
          rc == 1 and s.get("status") == "submit_error" and s.get("failure_type") == "refused")
    check("  거부 요약에 공유 인터페이스 키가 빠졌다", all(k in s for k in SUMMARY_INTERFACE_KEYS))
    check("  거부하고 그 자리에 요약 파일을 만들었다", not os.path.exists(os.path.join(nowhere, "build")))
    rc, out, err = run("run", "--worktree", oldwt)
    s = line_of(out) or {}
    check("요약: remote_ci.sh 없는 트리(3)에 submit_error(no_remote_ci) 요약 줄이 없다",
          rc == 3 and s.get("status") == "submit_error" and s.get("failure_type") == "no_remote_ci")
    check("  그 트리에 요약 파일을 만들었다", not os.path.exists(os.path.join(oldwt, "build", "gate-summary.json")))

    # 요약 자리가 링크 · 추적 파일이면 게이트를 부르기 전에 거부한다(로그도 안 덮는다)
    os.makedirs(os.path.join(swt, "build"), exist_ok=True)
    keep_log = read(slog)
    if os.path.lexists(sum_p):
        os.remove(sum_p)
    os.symlink(os.path.join(swt, "lib", "a.dart"), sum_p)
    rc, out, err, s, f = srun("green.stream", {"FAKE_GATE_JOB": "9115"})
    check("요약: 요약 자리가 링크인데 게이트를 불렀다",
          rc == 1 and "[fake remote_ci]" not in out and read(os.path.join(swt, "lib", "a.dart")) == "// a\n")
    check("  그때 원본 로그를 덮었다", read(slog) == keep_log)
    if os.path.lexists(sum_p):
        os.remove(sum_p)

    # 도는 동안 — 게이트를 부르기 전에 요약을 «running» 으로 덮는다(끊기면 옛 초록이 남지 않는다)
    wait_f = os.path.join(sb, "release-gate")
    env = dict(os.environ, FAKE_GATE_FIXTURE=fx("green.stream"), FAKE_GATE_JOB="9116", FAKE_GATE_WAIT_FILE=wait_f)
    for k in ("FAKE_GATE_RC", "FAKE_GATE_NO_RECORD", "FAKE_GATE_SHA", "FAKE_GATE_RECORD_JOB", "FAKE_GATE_SRC_SHA",
              "FAKE_GATE_MOVE_HEAD", "FAKE_GATE_CLOBBER_LOG"):
        env.pop(k, None)
    planted_run = plant_full()                # 같은 HEAD 의 옛 full 기록 — 시작 표지가 없으면 도는 동안 원장이 이것을 묶는다
    p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "run", "--worktree", swt], cwd=sb, env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    mid = None
    for _ in range(400):                      # 가짜 게이트가 떠서 멈춘 뒤(첫 줄을 찍었다) — 요약·기록 표지를 다 쓴 뒤다
        mid = file_of()
        if mid and mid.get("failure_type") == "running" and "[fake remote_ci]" in read(slog):
            break
        time.sleep(0.05)
    mid_rec = read(gate_of(swt))           # 가짜 게이트가 멈춰 있는 동안 읽는다(대기 파일을 만들기 전)
    mid_bind = bind_now(read(slog))[0]
    open(wait_f, "w").close()
    out, _err = p.communicate(timeout=120)
    check("기록: 도는 동안 게이트 기록이 «0 <브랜치> <시작 HEAD> running» 표지가 아니다(옛 full 기록이 남는다)",
          mid_rec == f"0 fix/qa-sum {head()} running\n")
    check("원장: 도는 동안 원장 결합이 묶였다(옛 full 기록이 그대로 쓰였다)", planted_run and mid_bind is None)
    check("  끝난 뒤 검증된 초록의 full 기록으로 안 바뀌었다", read(gate_of(swt)) == f"9116 fix/qa-sum {head()} full\n")
    check("요약: 도는 동안 요약이 unknown(running) 이 아니다(옛 결과가 남는다)",
          bool(mid) and mid.get("status") == "unknown" and mid.get("failure_type") == "running"
          and mid.get("head_at_start") == head() and mid.get("log_sha256") is None)
    check("  끝난 뒤 요약이 초록으로 안 바뀌었다", p.returncode == 0 and (file_of() or {}).get("status") == "green")

    # summary — 파일을 다시 읽어 원본 로그와 대조한다(해시 · 결과 JSON · 초록이면 지금 HEAD)
    rc, out, err = run("summary", "--worktree", swt)
    check("summary: 맞는 요약을 거부했다", rc == 0 and (line_of(out) or {}).get("status") == "green")
    keep = read(slog)
    with open(slog, "w", encoding="utf-8") as fh:
        fh.write(keep.replace("━━━ [remote_ci] ✅", "━━━ [remote_ci] ✅ (손댐)"))
    rc, out, err = run("summary", "--worktree", swt)
    check("summary: 원본 로그를 고쳤는데 받았다(해시 대조)", rc == 1 and "sha256" in err)
    with open(slog, "w", encoding="utf-8") as fh:
        fh.write(keep)
    good = file_of() or {}
    with open(sum_p, "w", encoding="utf-8") as fh:
        json.dump(dict(good, status="green", source_sha="b" * 40), fh)
    rc, out, err = run("summary", "--worktree", swt)
    check("summary: 원본 결과 JSON 과 다른 sha 를 받았다", rc == 1)
    with open(sum_p, "w", encoding="utf-8") as fh:
        json.dump(dict(good, status="red"), fh)
    rc, out, err = run("summary", "--worktree", swt)
    check("summary: 원본은 초록인데 red 라고 적힌 요약을 받았다", rc == 1)
    with open(sum_p, "w", encoding="utf-8") as fh:
        json.dump(good, fh)
    rc, out, err = run("summary", "--worktree", swt)
    check("  되돌린 요약을 거부했다", rc == 0)
    open(os.path.join(swt, "lib", "after.dart"), "w").write("// 게이트 뒤 커밋\n")
    g("add", "-A", cwd=swt)
    g("commit", "-qm", "게이트 뒤 커밋", cwd=swt)
    rc, out, err = run("summary", "--worktree", swt)
    check("summary: 게이트 뒤 커밋이 생겼는데 초록 요약을 지금 HEAD 의 것으로 냈다", rc == 1 and "HEAD" in err)
    if os.path.lexists(sum_p):
        os.remove(sum_p)
    rc, out, err = run("summary", "--worktree", swt)
    check("summary: 요약 파일이 없는데 0 을 냈다", rc == 1)
    rc, out, err = run("summary", "--worktree", "")
    check("summary: 빈 --worktree 를 받았다", rc == 1)


def selftest():
    fails, ran = [], [0]

    def check(name, cond):
        ran[0] += 1
        if not cond:
            fails.append(name)
            print(f"   ✗ {name}")

    # ── 순수 판정
    check("빈 --worktree 를 받았다(H2)", path_problem("") is not None and path_problem("  ") is not None)
    check("상대경로 --worktree 를 받았다", path_problem("my-app-qa-x") is not None)
    check("절대경로를 거부했다", path_problem("/abs/wt") is None)
    check("워크트리 밖으로 나가는 --log 를 받았다", log_problem("../gate.log") is not None
          and log_problem("/tmp/gate.log") is not None and log_problem("build/../../x") is not None)
    for bad in (".git", "README.md", "scripts/remote_ci.sh", ".", "build/", "build", "build/."):
        check(f"--log {bad!r} 를 받았다(build/ 아래 파일 이름이 아니다)", log_problem(bad) is not None)
    check("build/ 아래 파일 이름을 거부했다", log_problem(DEFAULT_LOG) is None
          and log_problem("./build/gate.log") is None and log_problem("build/sub/x.log") is None)
    check("같은 트리끼리 원장 스크립트 판을 대조했다(묶음 워크트리 자신의 gate_batch.py)",
          ledger_script_problem(ROOT, root=ROOT) is not None)
    sha = "05ed4add7a08425445b6e88c15d8c1e7bc6af5fb"
    r3 = parse_record(f"1458 fix/qa-bag {sha}\n")
    check("옛 세 칸 기록을 못 읽었다", r3 == {"job": "1458", "branch": "fix/qa-bag", "sha": sha, "scope": ""})
    r4 = parse_record(f"238 chore/x {sha} fast\n")
    check("새 네 칸 기록(scope)을 못 읽었다", (r4 or {}).get("scope") == "fast")
    check("sha 칸이 빈 기록을 못 읽었다", (parse_record("77 fix/qa-x \n") or {}).get("sha") == "")
    check("형식이 틀린 기록을 받았다", parse_record("잡 #77 fix/qa-x") is None and parse_record("") is None)
    rf = parse_record(f"1458 fix/qa-bag {sha} full\n")
    check("같은 브랜치·같은 HEAD 의 full 기록을 거부했다", record_problems(rf, "fix/qa-bag", sha) == [])
    check("⚠️ 세 칸 기록(범위 모름)을 full 게이트로 믿었다(D1)", record_problems(r3, "fix/qa-bag", sha) != [])
    check("  --any-scope 가 세 칸 기록을 안 풀었다", record_problems(r3, "fix/qa-bag", sha, any_scope=True) == [])
    check("다른 브랜치 기록을 받았다", record_problems(rf, "fix/qa-other", sha) != [])
    check("HEAD 가 움직인 뒤의 기록을 받았다", record_problems(rf, "fix/qa-bag", "f" * 40) != [])
    check("  --allow-stale 이 HEAD 대조를 안 풀었다", record_problems(rf, "fix/qa-bag", "f" * 40, allow_stale=True) == [])
    check("  --allow-stale 이 브랜치 대조까지 풀었다", record_problems(rf, "fix/qa-x", sha, allow_stale=True) != [])
    check("scope=fast 기록을 게이트로 받았다", record_problems(r4, "chore/x", sha) != [])
    check("  --any-scope 가 scope 대조를 안 풀었다", record_problems(r4, "chore/x", sha, any_scope=True) == [])
    selftest_summary_pure(check)      # 게이트 결과 요약(P1-5)의 분류·대조 — 순수 판정

    # ── 실행 경로: 모형 레포 · 가짜 remote_ci
    sb = tempfile.mkdtemp(prefix="gate_batch_selftest_")
    try:
        sb = real(sb)
        repo = os.path.join(sb, "repo")
        os.makedirs(os.path.join(repo, "scripts"))
        os.makedirs(os.path.join(repo, "lib"))

        def g(*a, cwd=repo):
            subprocess.run(["git", "-C", cwd, *a], capture_output=True)
        g("init", "-q", "-b", "dev")
        g("config", "user.email", "t@t")
        g("config", "user.name", "t")
        with open(os.path.join(repo, "scripts", "remote_ci.sh"), "w", encoding="utf-8") as fh:
            fh.write(FAKE_REMOTE_CI)
        # 원장 스크립트 — 오케스트레이터 트리(이 스크립트가 든 트리)의 것과 같은 판을 넣어 둔다
        led = os.path.join(repo, LEDGER_SCRIPT)
        os.makedirs(os.path.dirname(led))
        shutil.copyfile(os.path.join(ROOT, LEDGER_SCRIPT), led)
        open(os.path.join(repo, "lib", "a.dart"), "w").write("// a\n")
        open(os.path.join(repo, ".gitignore"), "w").write("build/\n")
        g("add", "-A")
        g("commit", "-qm", "init")
        wt = os.path.join(sb, "repo-qa-demo")
        g("worktree", "add", "-q", "-b", "fix/qa-demo", wt)
        mainwt = os.path.join(sb, "repo-main")
        g("worktree", "add", "-q", "-b", "main", mainwt)
        oldwt = os.path.join(sb, "repo-qa-old")
        g("worktree", "add", "-q", "-b", "fix/qa-old", oldwt)
        os.remove(os.path.join(oldwt, "scripts", "remote_ci.sh"))

        def run(*args, cwd=repo, env_extra=None):
            env = dict(os.environ)
            for k in ("FAKE_GATE_RC", "FAKE_GATE_NO_RECORD", "FAKE_GATE_JOB", "FAKE_GATE_SHA", "FAKE_GATE_RECORD_JOB",
                      "FAKE_GATE_BAD_SOURCE", "FAKE_GATE_FIXTURE", "FAKE_GATE_SRC_SHA", "FAKE_GATE_WAIT_FILE",
                      "FAKE_GATE_MOVE_HEAD", "FAKE_GATE_CLOBBER_LOG",
                      "FAKE_ROUND_RC", "FAKE_ROUND_RC2",
                      "FAKE_ROUND_HEAD", "FAKE_ROUND_COUNTER", "FAKE_ROUND_CLOBBER"):
                env.pop(k, None)
            env.update(env_extra or {})
            p = subprocess.run([sys.executable, os.path.abspath(__file__), *args],
                               capture_output=True, text=True, cwd=cwd, env=env, timeout=120)
            return p.returncode, p.stdout, p.stderr

        rec_of = lambda w: os.path.join(gitdir_of(w), RCM_RECORD)     # noqa: E731
        gate_of = lambda w: os.path.join(gitdir_of(w), GATE_RECORD)   # noqa: E731

        def read(p):
            return open(p, encoding="utf-8").read() if os.path.isfile(p) else ""

        # 거부 — 게이트를 아예 안 부른다(가짜가 불렸으면 잡 기록이 생긴다)
        for name, target in (("빈 경로(H2)", ""), ("상대경로", "repo-qa-demo"),
                             ("하위 폴더", os.path.join(wt, "lib")), ("없는 경로", os.path.join(sb, "nope")),
                             ("오케스트레이터 트리(지금 셸의 트리)", repo), ("main 브랜치 워크트리", mainwt)):
            rc, out, err = run("run", "--worktree", target)
            check(f"{name} 에서 게이트를 불렀다", rc == 1 and "[fake remote_ci]" not in out)
        check("거부한 경로들에 잡 기록이 생겼다",
              not any(os.path.exists(rec_of(w)) or os.path.exists(gate_of(w)) for w in (repo, wt, mainwt)))
        check("거부하고도 build/ 를 만들었다", not os.path.exists(os.path.join(wt, "build")))
        # 오케스트레이터 트리 검사만 따로 — 기능 브랜치에 선 트리에서 자기 자신을 대상으로 부른다
        #   (위의 «오케스트레이터 트리» 경우는 dev 위라 보호 브랜치 검사가 먼저 막아서, 이 검사를 지워도 초록이었다)
        rc, out, err = run("run", "--worktree", wt, cwd=wt)
        check("지금 셸이 선 기능 브랜치 트리를 대상으로 게이트를 불렀다(cd \"\" 와 같은 결과)",
              rc == 1 and "[fake remote_ci]" not in out and "지금 셸이 서 있는 트리" in err)
        rc, out, err = run("run", "--worktree", wt, "--log", "../escape.log")
        check("워크트리 밖 --log 로 게이트를 불렀다", rc == 1 and not os.path.exists(os.path.join(sb, "escape.log")))
        rc, out, err = run("run", "--worktree", oldwt)
        check("remote_ci.sh 가 없는 옛 트리에서 3 으로 안 멈췄다", rc == 3)

        # G13 — 묶음 워크트리의 원장 스크립트가 오케스트레이터 것과 다르면 게이트를 부르지 않는다.
        #   (문서 블록의 `qc_match … || echo` 는 경고만 찍고 게이트를 그대로 돌렸다 — 2라운드 격리 시험)
        led_wt = os.path.join(wt, LEDGER_SCRIPT)
        with open(led_wt, "a", encoding="utf-8") as fh:
            fh.write("# 구버전 흉내\n")
        rc, out, err = run("run", "--worktree", wt)
        check("원장 스크립트 판이 다른 워크트리에서 게이트를 불렀다(G13)",
              rc == 1 and "[fake remote_ci]" not in out and "원장 스크립트" in err)
        check("  그때 잡 기록이 생겼다", not os.path.exists(rec_of(wt)))
        g("checkout", "--", LEDGER_SCRIPT, cwd=wt)
        check("원장 스크립트가 없는 트리를 같은 판으로 봤다", ledger_script_problem(sb, root=ROOT) is not None)

        # 정상 — build/ 가 없는 새 워크트리에서, 다른 cwd 에서 불러도 그 트리에서 돈다
        check("전제: 새 워크트리에 build/ 가 없다", not os.path.exists(os.path.join(wt, "build")))
        rc, out, err = run("run", "--worktree", wt, cwd=sb)
        log_p = os.path.join(wt, "build", "gate.log")
        logged = open(log_p, encoding="utf-8").read() if os.path.isfile(log_p) else ""
        check("새 워크트리에서 build/gate.log 를 못 남겼다(mkdir)", os.path.isfile(log_p))
        check("게이트가 그 워크트리가 아닌 곳에서 돌았다", f"cwd={real(wt)} " in logged)
        check("로그가 화면 출력과 다르다(tee)", logged.strip() != "" and logged in out)
        check("로그에 통과 표시까지 다 안 들어갔다", "게이트 통과" in logged and logged.count("step ") == 200)
        check("통과에 0 을 안 돌려줬다", rc == 0)
        check("이번 잡 번호를 안 알렸다", "이번 잡 #901" in out)
        check("이번 full 게이트 번호를 자기 기록(넷째 칸 full)에 안 남겼다",
              read(gate_of(wt)) == f"901 fix/qa-demo {git(wt, 'rev-parse', 'HEAD')} full\n")
        check("set-gate 를 그 트리의 스크립트로 부르라고 안 알렸다", f'qcw "{real(wt)}"' in out)

        # 빨강 — 게이트의 종료코드를 그대로(파이프 끝 명령의 0 으로 덮지 않는다)
        rc, out, err = run("run", "--worktree", wt, env_extra={"FAKE_GATE_RC": "1", "FAKE_GATE_JOB": "902"})
        logged = open(log_p, encoding="utf-8").read()
        check("게이트 빨강이 0 으로 덮였다(pipefail)", rc == 1)
        check("  빨강 로그가 안 남았다", "FAIL: 가짜 실패" in logged)
        check("  빨강 잡 번호를 안 알렸다", "이번 잡 #902" in out)
        _sl = [ln for ln in out.splitlines() if ln.startswith(SUMMARY_MARK)]
        _st = json.loads(_sl[-1][len(SUMMARY_MARK):]).get("status") if _sl else None
        check("  빨강(rc 1)을 full 기록으로 남겼다(검증된 초록만 full — 넷째 칸은 요약 status 여야 한다)",
              _st not in (None, "green") and read(gate_of(wt)) == f"902 fix/qa-demo {git(wt, 'rev-parse', 'HEAD')} {_st}\n")

        # 제출이 튕겼다 — 옛 기록(#902)을 이번 잡이라고 말하면 안 된다
        rc, out, err = run("run", "--worktree", wt, env_extra={"FAKE_GATE_NO_RECORD": "1"})
        check("튕긴 제출의 종료코드를 바꿨다", rc == 2)
        check("  튕긴 제출에 옛 잡 번호를 이번 잡이라고 했다", "이번 잡 #" not in out and "잡 번호를 남기지 않았다" in out)
        check("  튕긴 제출 뒤 게이트 기록이 full 이거나 옛 잡(#902)을 이번 잡처럼 남겼다(0 · submit_error 표지여야 한다)",
              read(gate_of(wt)) == f"0 fix/qa-demo {git(wt, 'rev-parse', 'HEAD')} submit_error\n")

        rc, out, err = run("run", "--worktree", wt, "--no-wait", env_extra={"FAKE_GATE_JOB": "903"})
        check("--no-wait 를 remote_ci.sh 에 안 넘겼다", "args=--no-wait" in open(log_p, encoding="utf-8").read())
        check("  --no-wait 에 이번 잡의 대기·로그 안내가 없다",
              rc == 0 and "rcm wait --job 903" in out and "rcm logs 903" in out)
        check("  --no-wait 접수를 full 기록으로 남겼다(결과를 안 기다렸다 — unknown 표지여야 한다)",
              read(gate_of(wt)) == f"903 fix/qa-demo {git(wt, 'rev-parse', 'HEAD')} unknown\n")
        rc, out, err = run("run", "--worktree", wt, "--no-wait", "--brief", env_extra={"FAKE_GATE_JOB": "904"})
        bl = [x for x in out.splitlines() if x.strip()]
        check("[M4] ★ --no-wait --brief 줄 끝에 «rcm wait --job N» 대기 안내가 «다음:» 으로 실린다(안 걸면 죽은 잡을 돌고 있다고 보고한다)",
              rc == 0 and len(bl) == 1 and " 다음: rcm wait --job 904 을 백그라운드로 건다" in bl[0] and "rcm logs 904" in bl[0] and len(bl[0]) <= 600)
        rc, out, err = run("run", "--worktree", wt, env_extra={"FAKE_GATE_JOB": "907"})
        check("  기다린 초록이 full 기록을 안 남겼다", rc == 0
              and read(gate_of(wt)) == f"907 fix/qa-demo {git(wt, 'rev-parse', 'HEAD')} full\n")
        # --mutation(doc 40 PR-1b) — force 만 remote_ci.sh 에 넘기고, auto(기본)는 아무것도 안 붙인다(옛 remote_ci.sh 호환).
        #   «넘겼나» 는 가짜 remote_ci 가 찍는 `args=` 줄로 본다. 위 초록(#907)이 auto 의 양성 대조다.
        _args_line = lambda: next((ln for ln in read(log_p).splitlines() if ln.startswith("[fake remote_ci] ")), "")
        check("--mutation 을 안 줬는데 remote_ci.sh 에 무언가 붙였다(auto 는 아무것도 안 넘긴다)",
              _args_line().endswith(" args="))
        rc, out, err = run("run", "--worktree", wt, "--mutation", "auto", env_extra={"FAKE_GATE_JOB": "908"})
        check("--mutation auto 를 remote_ci.sh 에 붙였다(옛 base 의 remote_ci.sh 가 사용법으로 죽는다)",
              rc == 0 and _args_line().endswith(" args="))
        rc, out, err = run("run", "--worktree", wt, "--mutation", "force", env_extra={"FAKE_GATE_JOB": "909"})
        check("--mutation force 를 remote_ci.sh 에 안 넘겼다",
              rc == 0 and _args_line().endswith(" args=--mutation force") and "mutation testing 모드 force" in err)
        check("  force 판이 기록 형식을 바꿨다(넷째 칸 full 그대로여야 한다)",
              read(gate_of(wt)) == f"909 fix/qa-demo {git(wt, 'rev-parse', 'HEAD')} full\n")
        rc, out, err = run("run", "--worktree", wt, "--no-wait", "--mutation", "force", env_extra={"FAKE_GATE_JOB": "910"})
        check("--no-wait 와 --mutation force 를 같이 안 넘겼다", _args_line().endswith(" args=--no-wait --mutation force"))

        # ── --brief (plan-4 대책 B) — 화면에는 요약 한 줄만, 원본은 로그에 그대로. 기본 출력은 위 검사들이 그대로 잠근다
        rc, out, err = run("run", "--worktree", wt, "--brief", env_extra={"FAKE_GATE_JOB": "911"})
        bl = [x for x in out.splitlines() if x.strip()]
        check("[brief] 초록: 정확히 한 줄이고 «요약 초록» 으로 시작하고 600자 이하다",
              rc == 0 and len(bl) == 1 and bl[0].startswith("요약 초록") and len(bl[0]) <= 600)
        check("[brief]   게이트 원본은 화면에 안 흐르고 로그에는 전부 있다", "step 12 ok" not in out and read(log_p).count("step ") == 200)
        check("[brief]   종료코드·원본 로그 경로가 줄에 든다", bool(bl) and "종료코드=0" in bl[0] and f"로그={real(wt)}/build/gate.log" in bl[0])
        check("[brief]   요약 파일(build/gate-summary.json)은 기본과 같이 남는다",
              json.load(open(os.path.join(wt, SUMMARY_FILE), encoding="utf-8")).get("status") == "green")
        rc, out, err = run("run", "--worktree", wt, "--brief",
                           env_extra={"FAKE_GATE_RC": "1", "FAKE_GATE_JOB": "912",
                                      "FAKE_GATE_FIXTURE": os.path.join(FIXTURES, "red_test.stream")})
        bl = [x for x in out.splitlines() if x.strip()]
        check("[brief] 빨강: 한 줄이고 «요약 빨강» 이며 종료코드 1 을 말한다",
              rc == 1 and len(bl) == 1 and bl[0].startswith("요약 빨강") and "종료코드=1" in bl[0] and len(bl[0]) <= 600)
        check("[brief]   실패한 검사 이름(test/app/sample_allowance_test.dart)이 든다", bool(bl) and "test/app/sample_allowance_test.dart" in bl[0])
        check("[brief]   원본 로그 경로가 든다", bool(bl) and f"로그={real(wt)}/build/gate.log" in bl[0])
        rc, out, err = run("run", "--worktree", wt, "--brief",
                           env_extra={"FAKE_GATE_RC": "1", "FAKE_GATE_JOB": "913",
                                      "FAKE_GATE_FIXTURE": os.path.join(FIXTURES, "red_test_partial.stream")})
        bl = [x for x in out.splitlines() if x.strip()]
        check("[brief] 첫 실패에서 멈춘 빨강은 줄에 «부분목록» 을 적는다", rc == 1 and bool(bl) and "부분목록" in bl[0])
        rc, out, err = run("run", "--worktree", oldwt, "--brief")
        bl = [x for x in out.splitlines() if x.strip()]
        check("[brief] 게이트를 못 부른 거부도 한 줄이고 초록이 아니다(종료코드 3)",
              rc == 3 and len(bl) == 1 and bl[0].startswith("요약 ") and not bl[0].startswith("요약 초록") and "종료코드=3" in bl[0])
        rc, out, err = run("run", "--worktree", wt)
        check("[brief] --brief 가 없으면 예전처럼 원본 전체와 요약 JSON 줄이 나온다",
              rc == 0 and "step 12 ok" in out and out.strip().splitlines()[-1].startswith(SUMMARY_MARK))
        # 순수 판정 — 결함을 넣으면 빨강, 대상을 지워도 빨강
        _d = {"status": "green", "failed_checks": [], "raw_log_path": "/w/build/gate.log", "job_id": 5, "branch": "b"}
        check("[brief] 순수: green + 종료코드 0 → 초록", brief_of_summary(_d, 0).startswith("요약 초록"))
        check("[brief] 순수: ★ green 인데 종료코드가 1 이면 초록이 아니다", brief_of_summary(_d, 1).startswith("요약 빨강"))
        check("[brief] 순수: ★ green 인데 실패 검사가 있으면 초록이 아니다", brief_of_summary(dict(_d, failed_checks=["x"]), 0).startswith("요약 빨강"))
        _r = dict(_d, status="red", failed_checks=["test/a_test.dart", "analyze"])
        check("[brief] 순수: red → 실패 이름 둘·종료코드·경로", all(t in brief_of_summary(_r, 1) for t in
              ("요약 빨강", "test/a_test.dart", "analyze", "종료코드=1", "로그=/w/build/gate.log")))
        check("[brief] 순수: ★ 검사 대상(실패 이름·로그 경로)을 지워도 red 는 빨강이고 이름 없음·(없음)을 적는다",
              all(t in brief_of_summary(dict(_r, failed_checks=[], raw_log_path=None), 1) for t in ("요약 빨강", "이름 없음", "로그=(없음)")))
        check("[brief] 순수: infra 는 주의이고 초록이 아니다", brief_of_summary(dict(_d, status="infra"), 5).startswith("요약 주의"))
        check("[brief] 순수: 모르는 status 는 알수없음이다", brief_of_summary(dict(_d, status="???"), 0).startswith("요약 알수없음"))
        check("[brief] 순수: 실패가 많아도 600자 이하이고 잘렸다고 적는다",
              len(brief_of_summary(dict(_r, failed_checks=[f"t{i}" * 8 for i in range(100)]), 1)) <= 600
              and "잘림" in brief_of_summary(dict(_r, failed_checks=[f"t{i}" * 8 for i in range(100)]), 1))
        _before = read(log_p)
        rc, out, err = run("run", "--worktree", wt, "--mutation", "skip")
        check("★ 전체 게이트에 --mutation skip 을 받았다(argparse 가 rc 2 로 거부해야 한다 · 게이트를 안 부른다)",
              rc == 2 and read(log_p) == _before and "invalid choice" in err)
        rc, out, err = run("run", "--worktree", wt, env_extra={"FAKE_GATE_JOB": "907"})   # 뒤 시험이 기대하는 상태(#907 full)로 되돌린다

        # --log — build/ 아래 일반 파일만 받고, 게이트를 부르기 **전에** 연다(2라운드 격리 시험).
        #   «게이트를 불렀나» 는 가짜 remote_ci 가 찍는 줄로 본다. 거부는 트레이스백 없이 1 이어야 한다.
        dotgit = read(os.path.join(wt, ".git"))
        rec_before = read(rec_of(wt))      # 가짜 게이트가 불리면 이 기록이 바뀐다(출력을 버리는 변형도 잡는다)
        for bad in (".git", "scripts/remote_ci.sh", ".", "build/"):
            rc, out, err = run("run", "--worktree", wt, "--log", bad)
            check(f"--log {bad} 로 게이트를 불렀다", rc == 1 and "[fake remote_ci]" not in out and "Traceback" not in err)
        check("  .git 포인터 파일이 바뀌었다(그 뒤 git 이 그 트리를 못 읽는다)",
              read(os.path.join(wt, ".git")) == dotgit and git(wt, "status", "--porcelain") is not None)
        check("  게이트 스크립트가 바뀌었다", read(os.path.join(wt, "scripts", "remote_ci.sh")) == FAKE_REMOTE_CI)
        os.makedirs(os.path.join(wt, "build", "dirlog"))
        rc, out, err = run("run", "--worktree", wt, "--log", "build/dirlog")
        check("디렉토리 자리를 로그로 받았다", rc == 1 and "[fake remote_ci]" not in out and "Traceback" not in err)
        # 앞의 검사들로는 못 걸러지고 open() 에서만 실패하는 이름 — 여는 순서만 따로 잰다
        rc, out, err = run("run", "--worktree", wt, "--log", "build/" + "x" * 300 + ".log")
        check("로그를 못 여는데 게이트를 먼저 불렀다(여는 순서)",
              rc == 1 and "[fake remote_ci]" not in out and "Traceback" not in err)
        os.symlink(os.path.join(wt, "lib", "a.dart"), os.path.join(wt, "build", "link.log"))
        rc, out, err = run("run", "--worktree", wt, "--log", "build/link.log")
        check("링크를 따라 다른 파일을 덮었다", rc == 1 and read(os.path.join(wt, "lib", "a.dart")) == "// a\n")
        os.symlink(os.path.join(wt, "lib"), os.path.join(wt, "build", "out"))
        rc, out, err = run("run", "--worktree", wt, "--log", "build/out/x.log")
        check("build/ 밖을 가리키는 하위 폴더 링크로 밖에 썼다",
              rc == 1 and not os.path.exists(os.path.join(wt, "lib", "x.log")))
        check("거부한 --log 들 사이에 게이트가 불렸다(잡 기록이 바뀌었다)", read(rec_of(wt)) == rec_before)
        blink = os.path.join(sb, "repo-qa-blink")
        g("worktree", "add", "-q", "-b", "fix/qa-blink", blink)
        os.makedirs(os.path.join(sb, "outside"))
        os.symlink(os.path.join(sb, "outside"), os.path.join(blink, "build"))
        rc, out, err = run("run", "--worktree", blink)
        check("build/ 자체가 밖을 가리키는 링크인데 거기에 로그를 썼다",
              rc == 1 and "[fake remote_ci]" not in out and os.listdir(os.path.join(sb, "outside")) == [])
        trk = os.path.join(sb, "repo-qa-trk")
        g("worktree", "add", "-q", "-b", "fix/qa-trk", trk)
        os.makedirs(os.path.join(trk, "build"), exist_ok=True)
        open(os.path.join(trk, "build", "tracked.log"), "w").write("추적 중\n")
        g("add", "-f", "build/tracked.log", cwd=trk)
        g("commit", "-qm", "추적 로그", cwd=trk)
        rc, out, err = run("run", "--worktree", trk, "--log", "build/tracked.log")
        check("build/ 아래 추적 파일을 게이트 로그로 덮었다",
              rc == 1 and "[fake remote_ci]" not in out and read(os.path.join(trk, "build", "tracked.log")) == "추적 중\n")

        # ── --kind dev(develop-batch) — 회차 트리의 round.py gate-check 가 허락할 때만 게이트를 부르고, 끝난 뒤 다시 본다.
        #   «게이트를 불렀나» 는 가짜 remote_ci 가 남기는 잡 기록으로 본다(출력을 버리는 변형도 잡는다).
        rt = os.path.join(sb, "round-tree")
        os.makedirs(os.path.join(rt, ".claude", "skills", "develop-batch", "scripts"))
        os.makedirs(os.path.join(rt, "docs", "r"))
        subprocess.run(["git", "init", "-q", "-b", "docs/dev-round-x", rt], capture_output=True)
        with open(os.path.join(rt, ".claude", "skills", "develop-batch", "scripts", "round.py"), "w", encoding="utf-8") as fh:
            fh.write(FAKE_ROUND_PY)
        dwt = os.path.join(sb, "repo-dev-b0")
        g("worktree", "add", "-q", "-b", "feat/b0", dwt)
        other = os.path.join(sb, "repo-dev-b5")
        g("worktree", "add", "-q", "-b", "feat/b5", other)
        rspec = os.path.join(rt, "docs", "r", "round.json")
        with open(rspec, "w", encoding="utf-8") as fh:
            json.dump({"bundles": [{"id": "B0", "worktree": dwt, "track": "emotion/x", "rev": "v1"},
                                   {"id": "B5", "worktree": other, "track": "emotion/y", "rev": "v1"}]}, fh)
        cnt = os.path.join(sb, "round-calls")
        dhead = git(dwt, "rev-parse", "HEAD")

        def drun(*extra, env_extra=None, bundle="B0", worktree=dwt, spec=rspec):
            if os.path.exists(cnt):
                os.remove(cnt)
            args = ["run", "--kind", "dev", "--worktree", worktree]
            if spec is not None:
                args += ["--round", spec]
            if bundle is not None:
                args += ["--bundle", bundle]
            return run(*args, *extra, cwd=rt, env_extra={"FAKE_ROUND_COUNTER": cnt, **(env_extra or {})})

        def gate_called():
            return os.path.exists(rec_of(dwt))

        for name, kw in (("--round 없이", {"spec": None}), ("--bundle 없이", {"bundle": None}),
                         ("상대경로 --round", {"spec": "docs/r/round.json"}),
                         ("회차 명세에 없는 묶음", {"bundle": "B9"}),
                         ("명세의 그 묶음 워크트리가 아닌 --worktree", {"bundle": "B5"})):
            rc, out, err = drun(**kw)
            check(f"dev: {name} 게이트를 불렀다", rc == 1 and not gate_called() and "[fake remote_ci]" not in out)
        rc, out, err = drun(env_extra={"FAKE_ROUND_RC": "1"})
        check("dev: round.py gate-check 가 거부했는데 게이트를 불렀다",
              rc == 1 and not gate_called() and "gate-check 가 거부했다" in err)
        rc, out, err = drun(env_extra={"FAKE_ROUND_HEAD": "f" * 40})
        check("dev: gate-check 가 낸 HEAD 가 워크트리 HEAD 와 다른데 게이트를 불렀다",
              rc == 1 and not gate_called() and "워크트리 HEAD" in err)
        rc, out, err = drun("--no-wait")
        check("dev: --no-wait 로 게이트를 불렀다(게이트 뒤 대조를 건너뛴다)",
              rc == 1 and not gate_called() and "--no-wait" in err)
        # 게이트 뒤 대조 — 두 번째 gate-check 가 거부하면 진행판 기록을 안내하지 않는다
        rc, out, err = drun(env_extra={"FAKE_ROUND_RC2": "1", "FAKE_GATE_JOB": "931"})
        check("dev: 게이트 뒤 gate-check 가 거부했는데 진행판 기록을 안내했다",
              rc == 1 and gate_called() and "어긋났다" in out and "dlp add-evidence" not in out)
        check("  게이트 앞뒤로 gate-check 를 두 번 안 불렀다", read(cnt).strip() == "2")
        os.remove(rec_of(dwt))
        # M4 — --brief 가 dev 대조 어긋남 사유를 버리지 않는다(초록이 아니면 그 사유가 요약 줄에 있다)
        rc, out, err = drun("--brief", env_extra={"FAKE_ROUND_RC2": "1", "FAKE_GATE_JOB": "931"})
        bl = [x for x in out.splitlines() if x.strip()]
        check("[M4] ★ dev 대조가 어긋나면 --brief 줄이 초록이 아니고 «대조 어긋남» 사유와 종료코드 1 을 싣는다",
              rc == 1 and len(bl) == 1 and not bl[0].startswith("요약 초록") and "대조 어긋남" in bl[0] and "종료코드=1" in bl[0]
              and "이름 없음" not in bl[0] and len(bl[0]) <= 600)
        os.remove(rec_of(dwt))
        # 서버가 검사한 sha 가 시작 HEAD 가 아니다(그 사이 다른 커밋이 푸시됐다) — 이 HEAD 의 초록이 아니다
        rc, out, err = drun(env_extra={"FAKE_GATE_SHA": "e" * 40, "FAKE_GATE_JOB": "933"})
        check("dev: 잡이 다른 sha 를 검사했는데 진행판 기록을 안내했다",
              rc == 1 and gate_called() and "어긋났다" in out and "dlp add-evidence" not in out)
        os.remove(rec_of(dwt))
        # 기록 파일의 잡이 이번 실행의 잡이 아니다(첫 읽기 전에 같은 트리의 다른 잡이 덮었다 — PR #629 R2C-4)
        if os.path.exists(gate_of(dwt)):
            os.remove(gate_of(dwt))
        rc, out, err = drun(env_extra={"FAKE_GATE_JOB": "960", "FAKE_GATE_RECORD_JOB": "961"})
        check("dev: 잡 기록이 이번 실행의 잡이 아닌데 진행판 기록을 안내했다",
              rc == 1 and "어긋났다" in out and "dlp add-evidence" not in out)
        check("  대조가 실패했는데 그 잡을 full 게이트 기록(last-job 이 읽는 자리)에 남겼다", not os.path.exists(gate_of(dwt)))
        os.remove(rec_of(dwt))
        rc, out, err = drun(env_extra={"FAKE_GATE_BAD_SOURCE": "1", "FAKE_GATE_JOB": "962"})
        check("dev: 결과 JSON 의 source 모양이 틀리면 예외 없이 거부해야 한다",
              rc == 1 and "Traceback" not in err and "어긋났다" in out)
        os.remove(rec_of(dwt))
        rc, out, err = drun(env_extra={"FAKE_GATE_RC": "1", "FAKE_GATE_JOB": "951"})
        check("dev: 게이트 빨강에 QA 원장 안내를 냈다(개발 회차는 다음 P2 파동)",
              rc == 1 and "다음 P2 파동" in out and "원장" not in out and "dlp add-evidence" not in out)
        check("dev: 끝까지 돈 빨강에 «전체 목록 아님» 안내를 냈다", FULL_LIST_HINT not in out)
        os.remove(rec_of(dwt))
        # 첫 실패에서 멈춘 빨강 — develop-batch 는 하네스 파일을 안 고치고 이 안내와 요약 칸으로 «파동 전에 --test» 를 받는다
        rc, out, err = drun(env_extra={"FAKE_GATE_RC": "1", "FAKE_GATE_JOB": "953",
                                       "FAKE_GATE_FIXTURE": os.path.join(FIXTURES, "red_test_partial.stream")})
        last = [ln for ln in out.splitlines() if ln.strip()][-1:] or [""]
        dsum = json.loads(last[0][len(SUMMARY_MARK):]) if last[0].startswith(SUMMARY_MARK) else {}
        check("dev: 첫 실패에서 멈춘 빨강에 «파동 전에 --test» 안내나 요약 칸(failure_list_complete=false)이 없다",
              rc == 1 and "다음 P2 파동" in out and FULL_LIST_HINT in out and dsum.get("failure_list_complete") is False)
        if os.path.exists(rec_of(dwt)):
            os.remove(rec_of(dwt))
        # 잡 번호와 sha 는 이번 실행이 읽은 기록 하나에서 — 그 뒤 같은 트리의 다른 잡이 기록을 덮어도 흔들리지 않는다
        rc, out, err = drun(env_extra={"FAKE_ROUND_CLOBBER": "1", "FAKE_GATE_JOB": "941"})
        check("dev: 게이트 뒤 기록이 덮어써지자 잡 번호와 sha 를 다른 기록에서 섞어 읽었다",
              rc == 0 and "rcm #941" in out and "dlp add-evidence" in out)
        os.remove(rec_of(dwt))
        # 원장 스크립트(qa_case.py) 판 대조는 qa 회차만 — dev 묶음 트리에 다른 판이 있어도 막지 않는다
        with open(os.path.join(dwt, LEDGER_SCRIPT), "a", encoding="utf-8") as fh:
            fh.write("# 옛 판 흉내\n")
        rc, out, err = drun(env_extra={"FAKE_GATE_JOB": "932"})
        g("checkout", "--", LEDGER_SCRIPT, cwd=dwt)
        check("dev: 통과에 0 을 안 돌려줬다(원장 스크립트 판이 달라도)", rc == 0 and gate_called())
        check("  진행판 기록 안내(add-evidence·set-head·set-phase)가 없다",
              f"dlp add-evidence emotion/x v1 gate --phase P2 --result GREEN --head-commit {dhead}" in out
              and f"dlp set-head emotion/x v1 {dhead}" in out and "dlp set-phase emotion/x v1 P2 pass" in out)
        check("  안내에 이번 잡 번호가 없다", "rcm #932" in out)
        check("  qa 회차의 원장 봉인(qcw)을 안내했다", "qcw" not in out)
        check("  게이트가 그 묶음 워크트리가 아닌 곳에서 돌았다",
              f"cwd={real(dwt)} " in read(os.path.join(dwt, "build", "gate.log")))
        os.remove(rec_of(dwt))
        rc, out, err = drun("--brief", env_extra={"FAKE_GATE_JOB": "932"})
        bl = [x for x in out.splitlines() if x.strip()]
        check("[M4] ★ dev 초록의 --brief 줄 끝에 진행판 기록 안내(dlp add-evidence … → set-head → set-phase)가 «다음:» 으로 실린다",
              rc == 0 and len(bl) == 1 and bl[0].startswith("요약 초록")
              and " 다음: 진행판: dlp add-evidence emotion/x v1 gate --phase P2 --result GREEN --head-commit " + dhead in bl[0]
              and "rcm #932" in bl[0] and all(k in bl[0] for k in ("set-head", "ac_check", "set-phase"))
              and "잘림" not in bl[0] and len(bl[0]) <= 600)
        os.remove(rec_of(dwt))
        # develop-batch 도 P2·P6 게이트를 이 도구로 올린다 — --kind dev 도 --mutation force 를 넘겨야 한다(doc 40 PR-1b)
        rc, out, err = drun("--mutation", "force", env_extra={"FAKE_GATE_JOB": "936"})
        check("dev: --mutation force 를 remote_ci.sh 에 안 넘겼다",
              rc == 0 and f"cwd={real(dwt)} args=--mutation force" in read(os.path.join(dwt, "build", "gate.log")))
        os.remove(rec_of(dwt))
        rc, out, err = drun("--mutation", "skip")
        check("dev: ★ --mutation skip 을 받았다(전체 게이트 — argparse 거부 rc 2 · 게이트를 안 부른다)",
              rc == 2 and not gate_called())
        rc, out, err = drun("--brief", env_extra={"FAKE_GATE_JOB": "937", "FAKE_ROUND_STAGE": "P6"})
        bl = [x for x in out.splitlines() if x.strip()]
        check("[M4]   dev P6 초록의 --brief 줄 끝에도 P6 순서 안내가 «다음:» 으로 실린다",
              rc == 0 and len(bl) == 1 and bl[0].startswith("요약 초록") and "다음: 진행판(P6 결과)" in bl[0] and "P6 닫은 뒤" in bl[0])
        os.remove(rec_of(dwt))
        rc, out, err = drun(env_extra={"FAKE_GATE_JOB": "934", "FAKE_ROUND_STAGE": "P6"})
        check("dev: P6 결과의 초록에 P6 순서(회귀 증거 → 새 head 의 P2 게이트 재기록 → set-head)를 안내하지 않았다",
              rc == 0 and "regression --phase P6" in out
              and f"dlp add-evidence emotion/x v1 gate --phase P2 --result GREEN --head-commit {dhead}" in out
              and "set-phase emotion/x v1 P2 pass" not in out and "P6 닫은 뒤" in out)
        os.remove(rec_of(dwt))
        rc, out, err = drun(env_extra={"FAKE_GATE_RC": "1", "FAKE_GATE_JOB": "935", "FAKE_ROUND_STAGE": "P6"})
        check("dev: P6 결과의 빨강에 «차례를 다시 열고 다음 P6 파동» 이 아닌 안내를 냈다",
              rc == 1 and "다음 P6 파동" in out and "--reopen" in out)
        os.remove(rec_of(dwt))
        rc, out, err = drun(env_extra={"FAKE_ROUND_STAGE": "P9"})
        check("dev: gate-check 가 모르는 단계를 냈는데 게이트를 불렀다", rc == 1 and not gate_called() and "P2·P6" in err)

        # last-job — 지금 HEAD 의 기록만
        rc, out, err = run("last-job", "--worktree", wt)
        check("지금 HEAD 의 잡 번호를 못 읽었다", rc == 0 and out.strip() == "907")
        rc, out, err = run("last-job", "--worktree", "")
        check("빈 --worktree 로 오케스트레이터 트리의 기록을 읽었다", rc == 1 and out.strip() == "")

        # D1 — 게이트 뒤에 같은 HEAD 로 `remote_ci.sh --test` 를 쳐서 rcm-last-job 이 세 칸으로 덮였다.
        #   오늘 remote_ci.sh 는 범위와 상관없이 세 칸을 쓰고, --fast·--test 도 sha 칸에 지금 HEAD 를 적는다.
        open(rec_of(wt), "w").write(f"912 fix/qa-demo {git(wt, 'rev-parse', 'HEAD')}\n")
        rc, out, err = run("last-job", "--worktree", wt)
        check("⚠️ 게이트 뒤 --test 기록(세 칸)을 게이트 잡 번호로 냈다(D1)", rc == 0 and out.strip() == "907")
        check("  그 뒤에 나간 다른 잡을 알리지 않았다", "#912" in err)
        rc, out, err = run("last-job", "--worktree", wt, "--any-scope")
        check("--any-scope 에 범위 모르는 rcm-last-job 번호를 안 냈다",
              rc == 0 and out.strip() == "912" and "범위 모름" in err)
        fresh = os.path.join(sb, "repo-qa-fresh")
        g("worktree", "add", "-q", "-b", "fix/qa-fresh", fresh)
        open(rec_of(fresh), "w").write(f"913 fix/qa-fresh {git(fresh, 'rev-parse', 'HEAD')}\n")
        rc, out, err = run("last-job", "--worktree", fresh)
        check("⚠️ 게이트 기록 없이 세 칸 fast 기록만 있는데 번호를 냈다(D1)",
              rc == 1 and out.strip() == "" and "범위를 안 적어서" in err)
        open(os.path.join(wt, "lib", "b.dart"), "w").write("// b\n")
        g("add", "-A", cwd=wt)
        g("commit", "-qm", "게이트 뒤 커밋", cwd=wt)
        rc, out, err = run("last-job", "--worktree", wt)
        check("HEAD 가 움직였는데 옛 잡 번호를 냈다", rc == 1 and out.strip() == "" and "그 뒤에 커밋이 생겼다" in err)
        rc, out, err = run("last-job", "--worktree", wt, "--allow-stale")
        check("--allow-stale 에 번호를 안 냈다", rc == 0 and out.strip() == "907" and "지금 HEAD 의 게이트가 아니다" in err)
        head = git(wt, "rev-parse", "HEAD")
        open(gate_of(wt), "w").write(f"904 fix/qa-other {head} full\n")
        rc, out, err = run("last-job", "--worktree", wt)
        check("다른 브랜치의 기록을 냈다", rc == 1 and out.strip() == "")
        open(gate_of(wt), "w").write(f"905 fix/qa-demo {head} fast\n")
        rc, out, err = run("last-job", "--worktree", wt)
        check("scope=fast 기록을 게이트 잡 번호로 냈다", rc == 1 and "full 게이트가 아니라" in err)
        open(gate_of(wt), "w").write(f"906 fix/qa-demo {head}\n")
        rc, out, err = run("last-job", "--worktree", wt)
        check("범위 칸이 빈 게이트 기록을 full 로 믿었다", rc == 1 and "범위 칸이 없다" in err)
        open(gate_of(wt), "w").write(f"0 fix/qa-demo {head} running\n")
        rc, out, err = run("last-job", "--worktree", wt)
        check("도는 중 표지(running)를 게이트 잡 번호로 냈다", rc == 1 and out.strip() == "" and "도는 중" in err)
        open(gate_of(wt), "w").write(f"908 fix/qa-demo {head} stale\n")
        rc, out, err = run("last-job", "--worktree", wt)
        check("초록이 확인되지 않은 run 의 표지(stale)를 게이트 잡 번호로 냈다",
              rc == 1 and out.strip() == "" and "초록으로 확인되지 않았다" in err and "gate-summary.json" in err)
        open(gate_of(wt), "w").write("잡 번호 없음\n")
        rc, out, err = run("last-job", "--worktree", wt)
        check("형식이 틀린 기록에서 번호를 냈다", rc == 1 and out.strip() == "")
        os.remove(gate_of(wt))
        rc, out, err = run("last-job", "--worktree", wt)
        check("기록이 없는데 번호를 냈다", rc == 1 and "rcm jobs" in err)

        # ── 게이트 결과 요약(P1-5) — 오케스트레이터가 로그 전문 대신 마지막 한 줄로 다음 단계로 간다.
        #   원본 로그 · FAIL: · 종료코드는 그대로다. 픽스처(fixtures/gate)는 실제 스트림 로그 모양을 본떴다.
        selftest_summary(check, sb, g, run, read, gate_of, oldwt)
    finally:
        subprocess.run(["git", "-C", os.path.join(sb, "repo"), "worktree", "prune"], capture_output=True)
        shutil.rmtree(sb, ignore_errors=True)

    MIN_CHECKS = 285  # 현재 실제 건수(107 + 게이트 결과 요약 116 + 기록 표지·원장 결합 17 + mutation 모드 전달 8 + 부분 목록 표지 15 + --brief 18 + --brief 사유·다음 안내 4). 느슨하게 두면 검사가 사라져도 통과한다
    # ⚠️ 실패 수만 세면 «검사가 0건 돌았다» 와 «문제가 없다» 가 같은 색이다(형제 스크립트와 같은 이유).
    if ran[0] < MIN_CHECKS:
        fails.append(f"검사가 {ran[0]}건만 돌았다 — 최소 {MIN_CHECKS}건")
        print(f"   ✗ {fails[-1]}")
    print(f"[gate_batch] selftest {'FAIL' if fails else 'PASS'} ({len(fails)} 실패 · {ran[0]}건 돎, 최소 {MIN_CHECKS})")
    return 1 if fails else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="gate_batch")
    ap.add_argument("--selftest", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("run", help="묶음 워크트리에서 게이트를 내고 build/gate.log 에 같이 쓴다")
    p.add_argument("--worktree", required=True, help="묶음 워크트리 절대경로(블록마다 다시 준다)")
    p.add_argument("--no-wait", action="store_true", help="제출만 하고 끝낸다(remote_ci.sh --no-wait)")
    p.add_argument("--log", default=DEFAULT_LOG, help="워크트리 안 상대경로(기본 build/gate.log)")
    p.add_argument("--kind", choices=("qa", "dev"), default="qa", help="dev = develop-batch(회차 명세·묶음 대조)")
    p.add_argument("--mutation", choices=("auto", "force"), default="auto",
                   help="mutation testing 모드(doc 40). auto = 바뀐 변이 목록만(기본 · 아무것도 안 넘김) · force = 재사용 없이 전부. "
                        "전체 게이트라 skip 은 없다")
    p.add_argument("--round", help="--kind dev: 회차 명세 절대경로")
    p.add_argument("--bundle", help="--kind dev: 묶음 id")
    p.add_argument("--brief", action="store_true",
                   help="화면에 게이트 출력을 흘리지 않고 끝에 «요약 …» 한 줄(600자 이하)만 낸다. 원본은 --log 에 그대로 남는다. "
                        "기본 출력은 그대로다")
    p = sub.add_parser("last-job", help="그 워크트리에서 run 으로 낸 full 게이트의 잡 번호를 한 줄로 낸다")
    p.add_argument("--worktree", required=True)
    p.add_argument("--allow-stale", action="store_true", help="HEAD 가 움직였어도 번호를 낸다(로그 회수용)")
    p.add_argument("--any-scope", action="store_true",
                   help="자기 기록 대신 범위를 모르는 rcm-last-job 을 읽는다(취소·로그 회수용 — set-gate 증거 아님)")
    p = sub.add_parser("summary", help="run 이 남긴 build/gate-summary.json 을 원본 로그와 대조한 뒤 한 줄로 낸다")
    p.add_argument("--worktree", required=True)
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.cmd:
        ap.error("하위 명령이 필요하다 (자기검증은 --selftest)")
    return {"run": cmd_run, "last-job": cmd_last_job, "summary": cmd_summary}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
