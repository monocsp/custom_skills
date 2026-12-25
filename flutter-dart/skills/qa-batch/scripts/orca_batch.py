#!/usr/bin/env python3
"""orca_batch — qa-batch 오케스트레이터가 Orca 를 부르는 자리를 한 곳에 모은다.

왜 스크립트인가. SKILL.md 가 손으로 치게 하던 Orca 명령 순서에서 같은 사고가 회차마다 났다
(경위는 `references/incidents.md`):

  · run id 를 엉뚱한 칸에서 읽었다. `run-create` 응답의 run id 는 `result.run.id`(`run_` 접두)이고,
    최상위 `id` 는 그 요청의 UUID 다. 그 UUID 를 `--run` 에 넣으면 `run_not_found` 로 워커가 하나도
    안 뜬다(경위 G36). 그리고 실제 응답은 `result.runId` 가 **비어 있다** —
    그 칸을 읽으면 매번 `None` 을 받고 손으로 다시 찾게 된다.
  · dispatch id 도 같은 함정이다 — `worker-start` 응답의 `result.dispatchId`(`ctx_`)다.
  · spec 을 heredoc 으로 Bash 명령 안에 펼치면 ci_guard 가 그 산문을 명령으로 읽고 Bash 호출을 통째로
    거부한다(G37). 파일로 써서 넘기면 훅 밖이다.
  · `check --wait` 는 keepalive 줄을 섞어 내고(통째로 json.load 하면 터진다), heartbeat 가 대기를 깨우고,
    ack 전에는 같은 배달을 0.1초 만에 재생한다 — 루프에 넣으면 수십 바퀴가 순식간에 돈다(경위 G36).
    그리고 check 가 워커의 question 을 **한 번도 안 보여 주는** 경우가 있다(경위 S-inbox — 그
    질문은 inbox 에만 있다). 완료도 check 하나로 판정하면 worker_done 이 안 온 완료를 놓친다(경위 G40).

그래서 이 스크립트는 **접두가 맞는 id 만 받고 내보내며**, spec 은 파일로만 받는다. 기다릴 때는
check(heartbeat 배달은 스스로 ack) · inbox(run 앞으로 온 것) · worker-list(상태) · 워크트리 HEAD(커밋)
넷을 같이 보고, 새 사건이 생기면 출력하고 끝난다. 이 레포의 다른 도구처럼 판정은 순수 함수로 떼어
`--selftest` 가 거기부터 문다.

  사용:
    orca_batch.py run-create   --objective "<회차 목표>"
    orca_batch.py worker-start --run run_… --spec-file <spec.md> --branch <묶음 브랜치>
                               --title "<묶음> 1단계 진단" (--role diagnose|fix | --model <id> --effort <level>)
                               [--experiment <라벨>] [--kind qa|dev] [--orch <오케스트레이터 트리>]   # dev = develop-batch 회차
                               # --role 은 roles.json 의 값을 쓰고, 그와 다른 --model·--effort 는 --experiment 가 있어야 한다
    orca_batch.py worker-count --run run_… --expect <묶음 수>
    orca_batch.py wait         --run run_… [--interval 60] [--max-minutes 25] [--event-line]
                               # --event-line: 사건마다 «사건 <종류> <묶음id> <키=값 …> 로그=<경로>» 한 줄만 낸다(Monitor 도구용).
                               #   종류 = 질문 · 완료 · 실패 · 시간초과 · 무응답 · 커밋 · 상태 · 미확인배달 · 연락끊김 · 알수없음 · 오류
                               #   어떤 길로 끝나도 줄이 한 줄은 나온다(오류 = 줄 없이 끝날 뻔한 것: 잘못된 run id · 옵션 거부 · 락 · 예외 + 종료코드)
                               #   사건은 줄을 낸 뒤에 «봤다» 고 저장한다(출력이 끊기면 저장하지 않아 다음 wait 이 다시 낸다)
    orca_batch.py ack          --run run_… --delivery delivery_…
    orca_batch.py json         < orca 출력(keepalive 섞임)  → 응답 JSON 하나
    orca_batch.py status       --run run_… [--json]                      # dispatch 별 상태·heartbeat·HEAD·수집·release
    orca_batch.py collect      --run run_… --dispatch ctx_… --out <회차 폴더> [--limit 400] [--max-pages 200] [--json]
                               # worker-show·transcript(커서 끝까지)·worker_done·결과 JSON 을 가려 저장 → 요약만 낸다
                               # --source transcript 로 못 얻으면(transcript_required 등) --source auto 로 한 번 더 읽는다
                               # 전사본 한 쪽은 Orca 가 50행으로 자른다 — 더 읽으려면 --limit 이 아니라 --max-pages 를 올린다
                               # 끝까지 못 읽었으면(쪽 상한·커서 반복·표지 없이 꽉 찬 쪽·둘 다 못 읽음) release 가 막힌다
    orca_batch.py release      --run run_… --dispatch ctx_… [--accept-incomplete --why '<사유>'] [--json]
                               # collect 뒤에만 · release_unknown 만 실패 · 끝까지 못 읽은 회수는 사람이 사유를 적는
                               # 탈출구(--accept-incomplete --why)로만 release 한다(사유는 release 기록에 남는다)
    orca_batch.py settle       --run run_… [--json]                      # 회차 닫기 전 미정산 확인
    orca_batch.py audit snapshot --repo <레포 절대경로> --out <json> [--for-worktree <묶음WT>]
    orca_batch.py audit check  --stage diagnose|fix --worktree <묶음WT> [--before <json>] [--base-sha <sha>]
                               [--cases <id,…>] [--files <파일,…>] [--plan <계획 JSON>] [--allow <절대경로>]…
                               [--session <회차>] [--ledger <원장>] [--orch <트리>] [--json]
                               # base 를 안 주면 장부(origin/dev@sha), 케이스를 안 주면 계획·원장(branch)에서 끌어온다
    orca_batch.py --selftest

  exit: 0 정상(wait 는 «새 사건이 있다») · 1 거부했다(접두·spec·응답이 계약과 다름) 또는 orca 가
        실패했다 · 2 사용법 · 3 wait 시간 끝(새 사건 없음 — 실패가 아니라 체크포인트) ·
        4 wait: 이미 보고한 배달이 아직 ack 안 됐다(처리했으면 ack 부터)
        audit: 0 통과(경고는 있어도) · 1 위반, 또는 스냅샷이 없거나 비어 «밖이 그대로다» 를 증명 못 함 · 2 사용법
        collect: 0 회수 · 1 회수했지만 전사본을 끝까지 못 읽었거나(transcript_incomplete) 결과 JSON 이 계약과 다르다
                 (schema_invalid), 또는 orca 실패로 회수 못 함 · 2 사용법
        release: 0 released·already_released·retained·release_pending · 1 collect 전이거나 끝까지 못 읽은 회수인데
                 탈출구가 없다(not_collected)·release_unknown · 2 탈출구 사용법(--why 없음·빈 --why·--why 만)
        settle: 0 정산 끝 · 1 active·reclaimable·release_pending·release_unknown·미수집이 남았거나 대상이 0건
        새 하위 명령(status·collect·release·settle·audit)은 `--json` 이면 거부를 {ok:false, code, message, hint} 로
        낸다. code = usage · bad_id · not_in_run · not_collected · release_unknown · orca_failed · schema_invalid ·
        transcript_incomplete · unsettled · bad_snapshot · violation
  stdout: run-create 는 run id 한 줄, worker-start 는 dispatch id 한 줄 — 나머지 설명은 stderr 다.
          wait 는 사건을 stdout 으로 낸다(--event-line 이면 사건마다 한 줄 — Monitor 도구로 걸면 그 한 줄이 알림 본문으로 온다).
  환경: QA_BATCH_ORCA(시험용 orca 경로) · QA_BATCH_ORCA_STATE_DIR(상태 파일 자리, 기본
        ~/.cache/qa-batch/orca) · QA_BATCH_WORKER_RESULT(collect 가 부를 결과 검증기, 기본 이 폴더의
        worker_result.py) · QA_BATCH_ROLES(worker-start --role 이 읽을 역할 표, 기본 ../roles.json).
        모두 시험용 손잡이라 실제 회차에서 켜져 있으면 stderr 로 알린다.

⚠️ 이 스크립트는 원장(`qa_case.py`)을 부르지 않는다. 원장 쓰기는 이 루프에서 오케스트레이터 단독이다.
⚠️ `worker-start` 가 실패해도 **다시 띄우지 않는다.** orca 지침이 «비0 이면 재시작하지 말고 영수증의
   failedStage·residualResources 를 보라» 다 — 같은 묶음에 워커 둘이 뜨면 한 트리를 둘이 고친다.
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import datetime as _dt
import errno
import fcntl
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, "fixtures", "orca")

# id 의 종류별 접두. 실제 값 꼴은 `run_000000000101` · `ctx_000000000101` · `delivery_000000000103` ·
#   `msg_000000000104`. 접두 뒤는 영숫자만 받는다 — 따옴표·공백이 묻어 온 값을 거른다.
ID_PREFIX = {"run": "run_", "dispatch": "ctx_", "delivery": "delivery_", "message": "msg_"}
_ID_BODY = re.compile(r"^[A-Za-z0-9]+$")
_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")

TEST_KNOBS = ("QA_BATCH_ORCA", "QA_BATCH_ORCA_STATE_DIR", "QA_BATCH_WORKER_RESULT", "QA_BATCH_ROLES")
PROTECTED_BRANCHES = ("dev", "main", "master", "HEAD")


_ERR_TAIL = []      # eprint 한 글의 마지막 몇 개 — wait --event-line 이 줄 없이 끝날 때 사유로 쓴다


def eprint(*a):
    _ERR_TAIL.append(" ".join(str(x) for x in a))
    del _ERR_TAIL[:-8]
    print(*a, file=sys.stderr)


def now_iso():
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _decisions_mod():
    """회차 결정 기록(scripts/decisions.py) — 세션을 회차 폴더에 묶는 데 쓴다."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("decisions_for_orca_batch", os.path.join(HERE, "..", "..", "..", "..", "scripts", "decisions.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# 세션을 회차에 묶는 명령 — 오케스트레이터만 부르는 «강한» 명령뿐이다. run-create 는 회차 폴더를 모르고, wait·collect 는 분석·검증 세션도
# 부르므로 묶지 않는다. status_board.py 의 STRONG_SUBS["orca_batch.py"] 의 부분집합이어야 하고 decisions.py --selftest 가 대조한다.
BIND_CMDS = {"worker-start"}
BIND_NO_ROUND = {"run-create"}      # 강한 명령이지만 회차 폴더를 모른다 — decisions.py --selftest 가 BIND_CMDS | BIND_NO_ROUND == 강한 목록 을 대조한다


def bind_round(round_dir):
    """이 세션을 회차 폴더에 묶는다(압축 뒤 훅이 묶음 파일로 회차를 찾는다). worker-start 에서만 부른다. 회차 폴더가 아니거나 어떤 오류가 나도 조용히 넘긴다."""
    try:
        _decisions_mod().bind_session(round_dir)
    except BaseException:                       # noqa: BLE001
        pass


# ---------------------------------------------------------------- 순수 판정 — id
def id_problem(kind, value):
    """접두가 맞으면 None, 아니면 사람에게 보일 거부 사유.

    ⚠️ UUID 는 따로 짚는다. 응답 최상위 `id` 가 UUID 라서, 그 칸을 읽은 실수가 가장 흔하다(G36)."""
    prefix = ID_PREFIX[kind]
    v = (value or "").strip() if isinstance(value, str) else ""
    if not v:
        return f"{kind} id 가 비었다 — {prefix}… 꼴이어야 한다"
    if _UUID.match(v):
        return (f"{v} 는 요청 UUID 다(응답 최상위 `id`). {kind} id 는 `{prefix}` 로 시작한다 — "
                f"run 이면 run-create 응답의 result.run.id, dispatch 면 worker-start 응답의 result.dispatchId")
    if not v.startswith(prefix) or not _ID_BODY.match(v[len(prefix):]):
        return f"{v!r} 는 {kind} id 가 아니다 — `{prefix}` 다음에 영숫자만 오는 꼴이어야 한다"
    return None


def extract_run_id(resp):
    """run-create 응답에서 run id 를 꺼낸다 → (run_id, 거부 사유).

    지금 orca(1.4.215)는 `result.run.id` 에 준다. 옛 문서가 적은 `result.runId` 도 받되, 어느 칸이든
    접두를 다시 본다. **최상위 `id` 로는 절대 대신하지 않는다** — 그게 G36 의 사고 경로다."""
    if not isinstance(resp, dict):
        return None, "응답이 JSON 객체가 아니다"
    if resp.get("ok") is not True:
        err = resp.get("error") or {}
        return None, f"orca 가 실패를 돌려줬다: {err.get('code', '')} {err.get('message', '')}".strip()
    r = resp.get("result") or {}
    cands = []
    run = r.get("run")
    if isinstance(run, dict):
        cands.append(("result.run.id", run.get("id")))
    cands.append(("result.runId", r.get("runId")))
    for where, v in cands:
        if v:
            prob = id_problem("run", v)
            if prob:
                return None, f"{where}: {prob}"
            return v, None
    return None, (f"응답에 run id 가 없다(result.run.id · result.runId 둘 다 비었다). 최상위 id "
                  f"{resp.get('id')!r} 는 요청 UUID 라 --run 에 못 쓴다")


def _workspace_id(v):
    """`<저장소id>::<절대경로>` 꼴의 효과 id·workspace 값 → (경로 또는 None, 원문)."""
    if isinstance(v, str) and "::" in v:
        p = v.split("::", 1)[1]
        return (p if os.path.isabs(p) else None), v
    return None, v if isinstance(v, str) else repr(v)


def receipt_worktrees(resp):
    """worker-start 영수증이 말하는 «띄운 트리» 전부 → [(출처, 경로 또는 None, 원문)].

    · 옛 영수증(1.4.2xx 전체 보기): `result.effects[kind=worktree].id`
    · 새 영수증(1.4.247 간결 보기): `result.workspace`
    둘 다 `<저장소id>::<절대경로>` 꼴이다. 한쪽만 있어도 읽고, 둘 다 있으면 둘 다 돌려줘 서로 어긋나는지 보게 한다."""
    r = (resp or {}).get("result") if isinstance(resp, dict) else None
    r = r if isinstance(r, dict) else {}
    out = []
    for e in r["effects"] if isinstance(r.get("effects"), list) else []:
        if isinstance(e, dict) and e.get("kind") == "worktree":
            out.append(("effects[kind=worktree].id", *_workspace_id(e.get("id"))))
            break
    if "workspace" in r:
        out.append(("workspace", *_workspace_id(r.get("workspace"))))
    return out


def receipt_worktree(resp):
    """worker-start 영수증의 worktree → (경로 또는 None, 원문 또는 None). 첫 출처를 쓴다(출처 간 대조는 check_worker_start).

    효과 id 꼴은 `<저장소id>::<절대경로>` 다(worker-list 의 worktreeId 와 같은 꼴)."""
    rows = receipt_worktrees(resp)
    return (rows[0][1], rows[0][2]) if rows else (None, None)


def receipt_launch(resp):
    """worker-start 영수증이 말하는 실제 모델·effort → [(출처, 모델, effort)].

    · 옛: `result.launch.effective.{model,effort}` · 새(1.4.247): `result.{model,effort}`.
    새 영수증에 effort 칸이 없으면 effort 는 None 으로 남아 요청과 달라 거부된다(조용히 통과시키지 않는다)."""
    r = (resp or {}).get("result") if isinstance(resp, dict) else None
    r = r if isinstance(r, dict) else {}
    out = []
    eff = (r.get("launch") or {}).get("effective") if isinstance(r.get("launch"), dict) else None
    if isinstance(eff, dict):
        out.append(("launch.effective", eff.get("model"), eff.get("effort")))
    if "model" in r or "effort" in r:
        out.append(("result.model·effort", r.get("model"), r.get("effort")))
    if not out:
        out.append(("영수증", None, None))
    return out


def receipt_agents(resp):
    r = resp.get("result") if isinstance(resp, dict) else None
    r = r if isinstance(r, dict) else {}
    launch = r.get("launch")
    launch = launch if isinstance(launch, dict) else {}
    agents = {}
    for side in ("requested", "effective"):
        record = launch.get(side)
        agents[f"launch.{side}.agent"] = record.get("agent") if isinstance(record, dict) else None
    if "agent" in r:
        agents["result.agent"] = r["agent"]
    return agents


def check_worker_start(resp, run, model, effort, worktree=None, agent=None):
    """worker-start 응답을 계약과 대조한다 → (dispatch id 또는 None, 문제 목록).

    dispatch id 가 접두까지 맞으면 **문제가 있어도** 돌려준다 — 워커가 이미 떴을 수 있어서, 사람이
    그 id 로 worker-show 를 봐야 한다(다시 띄우면 안 된다).

    worktree(spec 의 «워크트리» 절대경로)를 주면 영수증이 말하는 «실제로 띄운 트리» 와 realpath 로 맞춘다.
    `--worktree branch:<브랜치>` 는 Orca 가 고르는 것이라, spec 경로를 검사해도 Orca 가 다른 트리를 고르면
    워커는 그 트리에서 돈다(빈 경로를 막는 것만으로는 이 경우를 못 잡는다)."""
    probs = []
    if not isinstance(resp, dict):
        return None, ["응답이 JSON 객체가 아니다"]
    r = resp.get("result")
    r = r if isinstance(r, dict) else {}
    if resp.get("ok") is not True:
        err = resp.get("error")
        err = err if isinstance(err, dict) else {}
        probs.append(f"ok 가 아니다: {err.get('code', '')} {err.get('message', '')}".strip())
    state = r.get("state")
    if state != "ready":
        probs.append(f"state={state!r} — ready 가 아니다(failedStage={r.get('failedStage') or r.get('stage')!r})")
    d = r.get("dispatchId")
    dprob = id_problem("dispatch", d)
    if dprob:
        probs.append(f"result.dispatchId: {dprob}")
        d = None
    if r.get("runId") != run:
        probs.append(f"응답의 runId {r.get('runId')!r} 가 --run {run} 과 다르다")
    for src, got_model, got_effort in receipt_launch(resp):
        if got_model != model or got_effort != effort:
            probs.append(f"실제로 뜬 모델·effort 가 요청과 다르다({src}) — 요청 {model}·{effort}, 실제 "
                         f"{got_model!r}·{got_effort!r}(`--effort` 는 `--model` 없이 조용히 기본값이 된다)")
    if agent is not None:
        for src, got_agent in receipt_agents(resp).items():
            if got_agent != agent:
                probs.append(f"영수증의 {src} 가 요청 --agent 와 다르거나 비었다 — 요청 {agent!r}, 영수증 {got_agent!r}")
    if r.get("residualResources"):
        probs.append(f"남은 자원이 있다: {json.dumps(r.get('residualResources'), ensure_ascii=False)[:300]}")
    if worktree:
        rows = receipt_worktrees(resp)
        if not rows:
            if state == "ready":     # 실패 영수증엔 효과가 없을 수 있다 — 거기엔 위 사유가 이미 있다
                probs.append("영수증에 worktree 가 없다(effects[kind=worktree] 도 workspace 도 없다) — Orca 가 어느 트리에 띄웠는지 모른다")
        for src, got, raw in rows:
            if not got:
                probs.append(f"영수증의 worktree({src})를 못 읽었다: {raw!r} — `<저장소id>::<절대경로>` 꼴이어야 한다")
            elif real(got) != real(worktree):
                probs.append(f"Orca 가 띄운 워크트리({got}, {src})가 spec 의 워크트리({worktree})와 다르다 — 워커가 다른 트리에서 돈다")
    return d, probs


# ---------------------------------------------------------------- 순수 판정 — spec
#   spec 머리의 다섯 줄(`워크트리 : …`). 값 뒤의 안내(`← …`·`※ …`)는 떼고 본다.
_SPEC_LINE = re.compile(r"^\s*(워크트리|묶음|케이스|단계|기기|브랜치|트랙)\s*[:：]\s*(.*?)\s*$")
_SPEC_NOTE = re.compile(r"\s+(?:←|※)")
_PLACEHOLDER = re.compile(r"<[^<>\n]{1,40}>")
SPEC_REQUIRED = ("워크트리", "묶음", "케이스", "단계")
# 개발 회차(develop-batch — `--kind dev`). 묶음은 브랜치가 아니라 회차 명세의 묶음 id(B0)이고 브랜치는 따로 적는다
#   (QA 쪽 «묶음» 은 브랜치명이라 두 뜻이 한 칸에 섞이지 않게 나눴다). 단계는 워커 몫인 P1·P2·P6 만, 토큰 그대로
#   (P10 이 P1 으로 읽히면 안 된다). 회차 명세와의 대조(트랙·워크트리가 그 묶음 것인가)는 round.py dispatch-check 몫이다.
SPEC_REQUIRED_DEV = ("워크트리", "묶음", "브랜치", "트랙", "단계")
DEV_STAGES = ("P1", "P2", "P6")
_DEV_BUNDLE = re.compile(r"^B[0-9A-Za-z_-]{1,20}$")
_STAGE_TOKEN = re.compile(r"^(P[0-9]+)(?![0-9A-Za-z])")


def spec_fields(text):
    fields = {}
    for line in (text or "").splitlines():
        m = _SPEC_LINE.match(line)
        if m and m.group(1) not in fields:
            fields[m.group(1)] = _SPEC_NOTE.split(m.group(2), 1)[0].strip()
    return fields


def spec_problems(fields, branch, kind="qa"):
    """파일 시스템을 안 보는 검사 — 자리표시자 · 빠진 줄 · 묶음과 브랜치의 어긋남."""
    if kind == "dev":
        return dev_spec_problems(fields, branch)
    probs = []
    for k in SPEC_REQUIRED:
        if not fields.get(k):
            probs.append(f"spec 에 «{k} : …» 줄이 없다")
    for k, v in fields.items():
        if _PLACEHOLDER.search(v):
            probs.append(f"«{k}» 줄에 자리표시자가 남았다: {v}")
    if fields.get("묶음") and not _PLACEHOLDER.search(fields["묶음"]) and fields["묶음"] != branch:
        probs.append(f"spec 의 묶음({fields['묶음']})과 --branch({branch})가 다르다")
    wt = fields.get("워크트리")
    if wt and not _PLACEHOLDER.search(wt) and not os.path.isabs(wt):
        probs.append(f"«워크트리» 가 절대경로가 아니다: {wt} — worker 는 상대경로를 자기 cwd 기준으로 읽는다")
    return probs


def dev_spec_problems(fields, branch):
    """개발 회차 spec 머리 — 워크트리·묶음(id)·브랜치·트랙·단계(P1·P2·P6)."""
    probs = []
    for k in SPEC_REQUIRED_DEV:
        if not fields.get(k):
            probs.append(f"spec 에 «{k} : …» 줄이 없다")
    for k, v in fields.items():
        if _PLACEHOLDER.search(v):
            probs.append(f"«{k}» 줄에 자리표시자가 남았다: {v}")
    b = fields.get("묶음")
    if b and not _PLACEHOLDER.search(b) and not _DEV_BUNDLE.match(b):
        probs.append(f"개발 spec 의 «묶음» 은 묶음 id(B0 같은)다 — 브랜치는 «브랜치» 줄에 적는다: {b}")
    br = fields.get("브랜치")
    if br and not _PLACEHOLDER.search(br) and br != branch:
        probs.append(f"spec 의 브랜치({br})와 --branch({branch})가 다르다")
    st = fields.get("단계")
    if st and not _PLACEHOLDER.search(st):
        m = _STAGE_TOKEN.match(st)
        if not m or m.group(1) not in DEV_STAGES:
            probs.append(f"개발 spec 의 «단계» 는 {'·'.join(DEV_STAGES)} 중 하나로 시작한다(워커 몫이 아닌 단계는 띄우지 않는다): {st}")
    wt = fields.get("워크트리")
    if wt and not _PLACEHOLDER.search(wt) and not os.path.isabs(wt):
        probs.append(f"«워크트리» 가 절대경로가 아니다: {wt} — worker 는 상대경로를 자기 cwd 기준으로 읽는다")
    return probs


# ---------------------------------------------------------------- 역할(roles.json) — 단계별 모델·effort 의 정본
#   값은 pack 담당이 출처(SKILL.md 단계 표 · 에이전트 정의)를 읽어 채운다. 이 스크립트는 roles[<역할>].model 과
#   .effort 만 읽는다. 바꾸는 것은 측정과 사용자 승인 뒤의 일이고, 그 전의 비교는 --experiment 라벨로 남긴다.
ROLE_STAGE = {"diagnose": "1", "fix": "3"}       # 역할 → spec «단계» 의 앞 숫자


def roles_path():
    return os.environ.get("QA_BATCH_ROLES") or os.path.join(HERE, "..", "roles.json")


def role_values(role):
    """roles.json 의 그 역할 → ((model, effort) 또는 None, 문제)."""
    p = roles_path()
    try:
        with open(p, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return None, f"roles.json 이 없다: {p}"
    except (OSError, ValueError) as exc:
        return None, f"roles.json 을 못 읽었다: {p} ({exc})"
    if not isinstance(data, dict) or data.get("schema_version") != 1 or not isinstance(data.get("roles"), dict):
        return None, f"roles.json 꼴이 아니다(schema_version 1 · roles 사전이어야 한다): {p}"
    r = data["roles"].get(role)
    if not isinstance(r, dict):
        return None, f"roles.json 에 «{role}» 역할이 없다(있는 것: {', '.join(sorted(data['roles'])) or '없음'}): {p}"
    m, e = r.get("model"), r.get("effort")
    if not (isinstance(m, str) and m.strip() and isinstance(e, str) and e.strip()):
        return None, f"roles.json 의 «{role}» 에 model·effort 가 비었다: {p}"
    return (m.strip(), e.strip()), None


def qa_stage_digit(fields):
    m = re.match(r"\s*([0-9]+)", fields.get("단계", "") or "")
    return m.group(1) if m else None


# ---------------------------------------------------------------- git (얇게)
def git(path, *args):
    try:
        p = subprocess.run(["git", "-C", path, *args], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def real(p):
    return os.path.realpath(p) if p else p


def worktree_problems(path, branch, orch_top):
    """spec 의 워크트리가 «그 묶음의 워크트리 맨 위» 인가."""
    if not os.path.isdir(path):
        return [f"워크트리 디렉토리가 없다: {path}"]
    top = git(path, "rev-parse", "--show-toplevel")
    if not top or real(top) != real(path):
        return [f"워크트리 맨 위가 아니다: {path}(git 맨 위 = {top!r})"]
    probs = []
    cur = git(path, "rev-parse", "--abbrev-ref", "HEAD")
    if cur != branch:
        probs.append(f"그 워크트리는 {cur!r} 브랜치에 서 있다 — --branch 는 {branch}")
    if orch_top and real(path) == real(orch_top):
        probs.append(f"spec 의 워크트리가 오케스트레이터 트리다({path}) — 묶음 담당이 회차 트리를 고치게 된다")
    return probs


# ---------------------------------------------------------------- orca 부르기
class OrcaError(Exception):
    pass


def orca_bin():
    return os.environ.get("QA_BATCH_ORCA") or shutil.which("orca") or "/usr/local/bin/orca"


def _is_keepalive_line(line):
    """한 줄 전체가 keepalive 객체인가 — `{"_keepalive":…}` 또는 옛 별칭 `{"_heartbeat":…}`.

    ⚠️ 줄 **전체**가 객체일 때만 버린다. `grep -v _keepalive` 처럼 낱말로 거르면 메시지 본문에
       그 낱말이 든 줄까지 지워 JSON 이 깨진다. heartbeat **메시지**(type=heartbeat)와는 다른 것이다."""
    s = line.strip()
    if not (s.startswith("{") and s.endswith("}")):
        return False
    try:
        obj = json.loads(s)
    except ValueError:
        return False
    return isinstance(obj, dict) and ("_keepalive" in obj or "_heartbeat" in obj)


def strip_keepalive(text):
    """keepalive 줄을 걷어 낸 본문과 걷어 낸 줄 수."""
    kept, dropped = [], 0
    for line in (text or "").splitlines(keepends=True):
        if _is_keepalive_line(line):
            dropped += 1
            continue
        kept.append(line)
    return "".join(kept), dropped


def parse_orca_json(text):
    """orca 출력에서 응답 객체 하나를 꺼낸다 — keepalive 줄을 먼저 걷고 남은 것을 훑는다."""
    return scan_response(strip_keepalive(text)[0])


def scan_response(text):
    """본문에서 «응답 객체» 를 찾는다. 응답이 여럿이면 마지막 것.

    응답 객체 = `ok`·`result`·`error` 중 하나를 가진 최상위 객체. 그 밖의 것(경고 문구, 줄바꿈 없이
    앞에 붙은 keepalive 객체)은 건너뛴다 — 줄 단위 필터가 못 거른 keepalive 를 여기서 한 번 더 거른다."""
    text = text or ""
    dec = json.JSONDecoder()
    found = None
    i, n = 0, len(text)
    while i < n:
        j = text.find("{", i)
        if j < 0:
            break
        try:
            obj, end = dec.raw_decode(text, j)
        except ValueError:
            i = j + 1
            continue
        if isinstance(obj, dict) and any(k in obj for k in ("ok", "result", "error")) \
                and "_keepalive" not in obj and "_heartbeat" not in obj:
            found = obj
        i = end
    return found


def orca(args, timeout=300):
    """`orca orchestration <args> --json` → (rc, 응답 dict 또는 None, stdout, stderr)."""
    argv = [orca_bin(), "orchestration", *args, "--json"]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise OrcaError(f"orca 를 못 찾았다: {argv[0]}")
    except subprocess.TimeoutExpired:
        raise OrcaError(f"orca 가 {timeout}초 안에 끝나지 않았다: {' '.join(args[:2])}")
    resp = parse_orca_json(p.stdout)
    if resp is None:
        resp = parse_orca_json((p.stdout or "") + "\n" + (p.stderr or ""))
    return p.returncode, resp, p.stdout, p.stderr


def warn_test_knobs(selftest=False):
    if selftest:
        return
    on = [k for k in TEST_KNOBS if os.environ.get(k)]
    if on:
        eprint(f"⚠️ [orca_batch] 시험용 손잡이가 켜져 있다: {', '.join(on)} — 진짜 Orca·진짜 상태 파일이 아닐 수 있다")


# ---------------------------------------------------------------- 상태 파일
#   Run 하나마다 파일 하나. 셸 상태가 Bash 호출 사이에 안 남으므로, 그 Run 에 무엇을 띄웠는지
#   (dispatch → 브랜치·워크트리)를 여기에 남긴다. 원장이 아니다 — 지워도 회차 기록은 안 잃는다.
def state_dir():
    return os.environ.get("QA_BATCH_ORCA_STATE_DIR") or os.path.join(
        os.path.expanduser("~"), ".cache", "qa-batch", "orca")


def state_path(run):
    return os.path.join(state_dir(), f"{run}.json")


def new_state(run, objective, baseline):
    return {"run_id": run, "objective": objective, "created_at": now_iso(), "baseline": baseline,
            "dispatches": {}}


def load_state(run):
    try:
        with open(state_path(run), encoding="utf-8") as fh:
            st = json.load(fh)
        return st if isinstance(st, dict) else None
    except (OSError, ValueError):
        return None


# ⚠️ 상태 파일은 여러 프로세스가 같이 쓴다 — Monitor 로 건 `wait` 와 그 사이의 포그라운드 `worker-start`·`ack`·`collect`.
#    예전 판은 각자 읽은 사본을 통째로 덮어써서, wait 가 시작할 때 읽은 사본이 그 사이 들어온 dispatch·acked 를
#    지웠다(HEAD 감시 대상과 worker_done 대조용 워크트리가 사라진다).
#    그래서 저장은 하나뿐이다: 락을 잡고, 최신 파일을 다시 읽고, «내가 바꾼 칸» 만 얹어서 쓴다.
SEEN_KEEP = 1000            # seen 은 최근 이만큼만 남긴다(한 Run 동안 끝없이 자랐다)
INBOX_LIMIT_MAX = SEEN_KEEP // 2   # wait 의 inbox 창 상한 — 창 안의 이 Run 메시지는 창 크기를 못 넘으므로, 창이
                                   #   보관 수의 절반 이하면 잘려 나간 id 가 «새 사건» 으로 다시 나올 수 없다
STATE_LOCK_TIMEOUT = 30.0
_MISSING = object()


class _StateLock:
    """`<run>.json.lock` 의 flock. 파일 내용이 아니라 락이 판정한다(worktree_registry.py 의 장부 락과 같은 발상)."""

    def __init__(self, run):
        self.path = state_path(run) + ".lock"
        self.fd = None

    def __enter__(self):
        os.makedirs(state_dir(), exist_ok=True)
        self.fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        deadline = time.monotonic() + STATE_LOCK_TIMEOUT
        while True:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError as exc:
                if exc.errno not in (errno.EAGAIN, errno.EACCES):
                    raise
                if time.monotonic() >= deadline:
                    os.close(self.fd)
                    self.fd = None
                    raise OrcaError(f"상태 파일 락을 {STATE_LOCK_TIMEOUT:g}초 안에 못 잡았다: {self.path} — "
                                    "다른 orca_batch 가 멈춰 있는지 본다(ps aux | grep orca_batch)")
                time.sleep(0.05)

    def __exit__(self, *exc):
        if self.fd is not None:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
            os.close(self.fd)
            self.fd = None
        return False


def _merge_value(out_v, base_v, mine_v, depth):
    """한 칸의 3방향 병합 — 내가 안 바꾼 칸(base == mine)은 최신(out)을 그대로 둔다.

    둘째 층까지는 사전을 칸마다 내려가 병합하고(dispatches·heads·done …), 목록은 합집합으로 잇는다(seen·acked·
    done[ctx] …). 그 아래(dispatch 기록 한 건 같은)는 내 값으로 바꾼다."""
    if base_v is not _MISSING and base_v == mine_v:
        return out_v
    if depth < 2 and isinstance(mine_v, dict) and isinstance(out_v, dict):
        b = base_v if isinstance(base_v, dict) else {}
        res = dict(out_v)
        for k in set(mine_v) | set(b):
            mv, bv, ov = mine_v.get(k, _MISSING), b.get(k, _MISSING), res.get(k, _MISSING)
            if mv is _MISSING:                       # 내가 지웠다 — 남이 그 뒤에 바꿨으면 남의 것을 둔다
                if ov is not _MISSING and bv is not _MISSING and ov == bv:
                    res.pop(k, None)
                continue
            nv = _merge_value(ov, bv, mv, depth + 1)
            if nv is _MISSING:
                res.pop(k, None)
            else:
                res[k] = nv
        return res
    if isinstance(mine_v, list) and isinstance(out_v, list):
        b = base_v if isinstance(base_v, list) else []
        return out_v + [x for x in mine_v if x not in b and x not in out_v]
    return mine_v


def merge_state(latest, base, mine):
    """최신 파일(latest) 위에 «base 이후 내가 바꾼 것» 만 얹는다. base 가 None 이면 mine 전부가 내 변경이다."""
    return _merge_value(latest if isinstance(latest, dict) else {}, base if isinstance(base, dict) else {}, mine, 0)


def save_state(run, st, base):
    """락 안에서 최신 파일을 다시 읽어 병합한 뒤 저장한다 → 저장한 상태(최신). 부르는 쪽은 이 값을 이어 쓴다.

    base 는 그 프로세스가 읽었던 사본(load_state 직후의 깊은 복사)이다 — 새 Run 이면 None."""
    with _StateLock(run):
        merged = merge_state(load_state(run), base, st)
        if isinstance(merged.get("seen"), list) and len(merged["seen"]) > SEEN_KEEP:
            merged["seen"] = merged["seen"][-SEEN_KEEP:]
        write_run_state(run, merged)
    return merged


def write_run_state(run, st):
    write_atomic(state_path(run), json.dumps(st, ensure_ascii=False, indent=1))
    try:
        os.chmod(state_path(run), 0o600)
    except OSError:
        pass


def reserve_worker_start(run, key):
    """Orca 호출 전에 예약한다. 영수증을 검증 못한 시작은 해제가 확인될 때까지 중복 실행을 막는다."""
    with _StateLock(run):
        st = load_state(run)
        if st is None and os.path.lexists(state_path(run)):
            raise OrcaError(f"Run 상태를 읽을 수 없다({state_path(run)}) — 앞선 워커를 확인할 때까지 시작을 멈춘다")
        if st is None:
            st = new_state(run, "", False)
        pending = st.setdefault("pending_starts", {})
        if key in pending:
            d = pending[key].get("dispatch")
            outcomes = (st.get("released") or {}).get(d) or []
            collected = (st.get("collected") or {}).get(d) or []
            settled = pending[key].get("start_ok") is True and collected and collected[-1].get("worker_settled") is True
            released = outcomes and outcomes[-1].get("rc") == 0 and outcomes[-1].get("outcome") in ("released", "already_released")
            if not settled and not released:
                return False, d
        pending[key] = {"at": now_iso()}
        write_run_state(run, st)
    return True, None


def edit_state(run, objective="", baseline=False):
    """(지금 상태, base) — base 는 save_state 에 같이 넘길 깊은 복사. 상태 파일이 없으면 새 상태와 None."""
    st = load_state(run)
    if st is None:
        return new_state(run, objective, baseline), None
    return st, copy.deepcopy(st)


def need_id(kind, value):
    prob = id_problem(kind, value)
    if prob:
        eprint(f"⛔ [orca_batch] --{'run' if kind == 'run' else kind}: {prob}")
        return False
    return True


# ---------------------------------------------------------------- 하위 명령
def cmd_run_create(a):
    if not (a.objective or "").strip():
        eprint("⛔ [orca_batch] --objective 가 비었다")
        return 1
    rc, resp, out, err = orca(["run-create", "--objective", a.objective])
    run, why = extract_run_id(resp)
    if why:
        eprint(f"⛔ [orca_batch] run-create: {why} (orca rc={rc})")
        eprint((out or err or "")[-800:])
        return 1
    st, base = edit_state(run, a.objective, baseline=True)
    save_state(run, st, base)
    print(run)
    eprint(f"✓ [orca_batch] Run {run} — 다음 블록부터 --run {run} 으로 준다(셸 상태는 호출 사이에 안 남는다).")
    eprint(f"  상태 파일: {state_path(run)}")
    return 0


def resolve_launch(a):
    """--role·--model·--effort·--experiment → (model, effort, role 기록, 종료코드 또는 None).

    --role 이 있으면 빠진 값은 roles.json 에서 채운다. 직접 준 값이 roles.json 과 다르면 --experiment 가 있어야 한다
    (비교 실험은 되고, 모르고 바꾸는 것은 안 된다). --role 이 없으면 옛 호출 그대로 --model·--effort 둘 다 필요하다."""
    if not a.role:
        if not a.model or not a.effort:
            eprint("⛔ [orca_batch] --role 없이 띄우려면 --model 과 --effort 를 둘 다 준다 — 빼면 Orca 가 조용히 기본값으로 "
                   "띄운다(`--effort` 는 `--model` 없이 못 쓴다)")
            eprint("   다음: --role diagnose|fix (roles.json 의 값) 또는 --model <id> --effort <level>")
            return None, None, None, 2
        return a.model, a.effort, {"role": None, "experiment": a.experiment, "override_of": None}, None
    if a.kind != "qa":
        eprint(f"⛔ [orca_batch] --role 은 QA 회차(--kind qa) 전용이다 — --kind dev 는 --model·--effort 로 띄운다")
        return None, None, None, 2
    vals, prob = role_values(a.role)
    if prob:
        eprint(f"⛔ [orca_batch] --role {a.role}: {prob}")
        eprint("   다음: roles.json 을 고치거나(정본 — 바꾸는 것은 사용자 승인 뒤) --model·--effort 를 직접 준다")
        return None, None, None, 1
    want_m, want_e = vals
    model, effort = a.model or want_m, a.effort or want_e
    overridden = (model, effort) != (want_m, want_e)
    if overridden and not a.experiment:
        eprint(f"⛔ [orca_batch] --role {a.role} 의 값은 {want_m}·{want_e} 인데 {model}·{effort} 로 띄우려 한다 — "
               "비교 실험이면 --experiment <라벨> 을 같이 준다(기록에 원래 값이 남는다)")
        eprint(f"   다음: --experiment <라벨> 을 붙이거나, --model·--effort 를 빼서 roles.json 값({want_m}·{want_e})으로 띄운다")
        return None, None, None, 2
    return model, effort, {"role": a.role, "experiment": a.experiment,
                           "override_of": {"model": want_m, "effort": want_e} if overridden else None}, None


def cmd_worker_start(a):
    if not need_id("run", a.run):
        return 1
    if a.branch in PROTECTED_BRANCHES or not a.branch.strip():
        eprint(f"⛔ [orca_batch] --branch {a.branch!r} 는 묶음 브랜치가 아니다")
        return 1
    if a.dev_stage and a.kind != "dev":
        eprint("⛔ [orca_batch] --dev-stage 는 --kind dev 에서만 쓴다")
        return 2
    if not a.agent.strip():
        eprint("⛔ [orca_batch] --agent 가 비었다")
        return 2
    model, effort, launch, rc_bad = resolve_launch(a)
    if rc_bad is not None:
        return rc_bad
    try:
        with open(a.spec_file, encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        eprint(f"⛔ [orca_batch] spec 파일을 못 읽었다: {a.spec_file} ({exc})")
        return 1
    if not text.strip():
        eprint(f"⛔ [orca_batch] spec 파일이 비었다: {a.spec_file}")
        return 1
    bind_round(os.path.dirname(os.path.abspath(a.spec_file)))     # 강한 명령이다 — spec 을 쓴 자리가 회차 폴더면 이 세션을 묶는다
    fields = spec_fields(text)
    probs = spec_problems(fields, a.branch, a.kind)
    digit = qa_stage_digit(fields) if a.kind == "qa" else None
    if launch["role"] and digit and digit != ROLE_STAGE[launch["role"]]:
        probs.append(f"--role {launch['role']} 인데 spec 의 «단계» 는 {digit} 이다 — 역할과 단계를 맞춘다"
                     f"({' · '.join(f'{k}={v}' for k, v in ROLE_STAGE.items())})")
    stage = launch["role"] or ({"1": "diagnose", "3": "fix"}.get(digit) if digit else None)
    if a.kind == "dev":
        m = _STAGE_TOKEN.match(fields.get("단계", ""))
        stage = m.group(1) if m else None
        if a.dev_stage and a.dev_stage != stage:
            probs.append(f"--dev-stage {a.dev_stage} 인데 spec 의 «단계» 는 {stage!r} 이다")
    wt = fields.get("워크트리")
    if wt and not _PLACEHOLDER.search(wt) and os.path.isabs(wt):
        # 개발 회차는 이 셸이 선 트리(메인 레포)가 아니라 회차 트리가 오케스트레이터 트리다 — --orch 로 받는다
        orch_top = a.orch or git(os.getcwd(), "rev-parse", "--show-toplevel")
        probs += worktree_problems(wt, a.branch, orch_top)
    if probs:
        eprint(f"⛔ [orca_batch] spec 을 넘기지 않는다 — {a.spec_file}")
        for p in probs:
            eprint(f"   · {p}")
        return 1

    key = json.dumps([real(wt), a.kind, stage or digit], ensure_ascii=False)
    reserved, prev = reserve_worker_start(a.run, key)
    if not reserved:
        eprint(f"⛔ [orca_batch] 앞서 요청한 워커 시작이 미확인 상태다({prev or 'dispatch id 없음'}) — 다시 띄우지 마라")
        return 1
    args = ["worker-start", "--spec", text, "--worktree", f"branch:{a.branch}", "--agent", a.agent,
            "--model", model, "--effort", effort, "--run", a.run, "--task-title", a.title, "--full"]
    try:
        rc, resp, out, err = orca(args)
    except OrcaError as exc:
        eprint(f"⛔ [orca_batch] {exc} — 시작 결과를 확인할 때까지 다시 띄우지 마라")
        return 1
    if a.save:
        try:
            with open(a.save, "w", encoding="utf-8") as fh:
                fh.write(out or "")
        except OSError as exc:
            eprint(f"⚠️ [orca_batch] 영수증을 못 남겼다: {a.save} ({exc})")
    d, probs = check_worker_start(resp, a.run, model, effort, worktree=wt, agent=a.agent)
    if rc != 0:
        probs.insert(0, f"orca 종료코드 {rc}")
    st, base = edit_state(a.run)
    pending = st.setdefault("pending_starts", {})
    if d:
        pending[key].update(dispatch=d, start_ok=not probs)
    if d:
        st.setdefault("dispatches", {})[d] = {"branch": a.branch, "worktree": wt, "title": a.title, "kind": a.kind,
                                               "bundle": fields.get("묶음"),
                                               "spec_file": os.path.abspath(a.spec_file),
                                               "receipt_worktree": receipt_worktree(resp)[0],
                                               "stage": stage, "model": model, "effort": effort, **launch,
                                               "agent": a.agent, "receipt_agents": receipt_agents(resp),
                                               "started_at": now_iso(), "start_ok": not probs}
    save_state(a.run, st, base)
    if probs:
        eprint(f"⛔ [orca_batch] worker-start 가 계약대로 끝나지 않았다 — {a.branch}")
        for p in probs:
            eprint(f"   · {p}")
        if d:
            eprint(f"   워커는 떴을 수 있다: {d}. **다시 띄우지 마라** — 먼저 "
                   f"`orca orchestration worker-show --dispatch {d} --json` 을 본다.")
        else:
            eprint("   **다시 띄우지 마라** — 위 사유와 영수증(failedStage·residualResources)을 사람에게 올린다.")
        return 1
    print(d)
    eprint(f"✓ [orca_batch] {a.branch} → {d} ({model}·{effort}"
           + (f" · 역할 {launch['role']}" if launch["role"] else "")
           + (f" · 실험 {launch['experiment']}" if launch["experiment"] else "") + ")")
    return 0


def normalize_worker_row(w):
    """worker-list 한 행을 옛 칸으로도 읽히게 채운다. Orca 1.4.247 의 행은 workerState·dispatchStatus·projection.liveness·
    resource.worktreeId 대신 `state`·`liveness`(문자열)·`workspace` 를 준다. 옛 칸이 있으면 건드리지 않고, 새 칸만 있을 때 옛 칸을 채운다.
    `state` 가 succeeded 면 dispatch 도 completed 로, 일하는 중인 정상 상태(ready·idle·working·waiting…)면 dispatched 로 본다(그 밖의 값은
    그대로 두 칸에 옮겨, 모르는 어휘는 «알수없음» 사건으로 드러난다)."""
    if not isinstance(w, dict):
        return w
    w = dict(w)
    st = w.get("state")
    if isinstance(st, str) and st:
        w.setdefault("workerState", st)
        w.setdefault("dispatchStatus", {"succeeded": "completed"}.get(st, "dispatched" if st in EVENT_LIVE_STATES else st))
    lv = w.get("liveness")
    if isinstance(lv, str) and lv and not (w.get("projection") or {}).get("liveness"):
        pj = dict(w.get("projection") or {})
        pj["liveness"] = {"verdict": lv}
        w["projection"] = pj
    ws = w.get("workspace")
    if isinstance(ws, str) and "::" in ws and not (w.get("resource") or {}).get("worktreeId"):
        rs = dict(w.get("resource") or {})
        rs["worktreeId"] = ws
        w["resource"] = rs
    return w


def list_workers(run):
    rows, cursor = [], None
    for _ in range(50):
        args = ["worker-list", "--run", run, "--limit", "100"]
        if cursor:
            args += ["--cursor", cursor]
        rc, resp, out, err = orca(args)
        if not isinstance(resp, dict) or resp.get("ok") is not True:
            raise OrcaError(f"worker-list 실패(rc={rc}): {(out or err or '')[-300:]}")
        r = resp.get("result") or {}
        ws = r.get("workers")
        if not isinstance(ws, list):
            raise OrcaError("worker-list 응답의 result.workers 가 목록이 아니다")
        rows += [normalize_worker_row(x) for x in ws]
        page = r.get("page") or {}
        if page.get("hasMore") and page.get("nextCursor"):
            cursor = page["nextCursor"]
            continue
        return rows
    raise OrcaError("worker-list 쪽수가 너무 많다(50쪽)")


def cmd_worker_count(a):
    if not need_id("run", a.run):
        return 1
    if a.expect < 1:
        eprint("⛔ [orca_batch] --expect 는 1 이상이다(묶음 수)")
        return 1
    try:
        rows = list_workers(a.run)
    except OrcaError as exc:
        eprint(f"⛔ [orca_batch] {exc}")
        return 1
    active = [w for w in rows if w.get("terminalState") == "active"]
    for w in rows:
        eprint(f"   {w.get('dispatchId')}  {w.get('workerState')}/{w.get('dispatchStatus')}/{w.get('terminalState')}")
    if len(active) != a.expect:
        eprint(f"⛔ [orca_batch] 떠 있는 워커가 {len(active)}개다 — 묶음 수 {a.expect} 와 다르다"
               + (" (0 이면 하나도 안 떴다 — run id 를 다시 봐라)" if not active else ""))
        return 1
    print(len(active))
    eprint(f"✓ [orca_batch] 떠 있는 워커 {len(active)}개 = 묶음 수")
    return 0


# ---------------------------------------------------------------- 기다리기
#   ⚠️ `check --wait` 를 루프의 심장으로 쓰지 않는다. 배달은 ack 전까지 같은 묶음이 재생되고, heartbeat
#      묶음이 쌓여 있으면 대기가 바로 깨어난다. 그래서 «기다리지 않는 check» 를 간격을 두고 부른다.
MIN_INTERVAL = 5.0          # 실제 회차에서 이보다 짧게 부르지 않는다(재생 묶음으로 수십 바퀴가 도는 것을 막는다)
DRAIN_LIMIT = 20            # 한 번 볼 때 heartbeat 묶음을 이만큼까지 비운다
EMPTY_WAITS_ENUMERATE = 3   # 빈 대기가 이만큼 이어지면 worker-list --include-remote 의 nextAction 을 낸다
ORCA_FAIL_LIMIT = 3         # orca 호출이 이만큼 연달아 실패하면 기다림을 멈추고 알린다


def _payload(m):
    p = m.get("payload")
    if isinstance(p, dict):
        return p
    if isinstance(p, str) and p.strip():
        try:
            v = json.loads(p)
            return v if isinstance(v, dict) else {}
        except ValueError:
            return {}
    return {}


def _liveness(w):
    lv = (w.get("projection") or {}).get("liveness")
    if isinstance(lv, dict):
        return str(lv.get("verdict") or lv.get("state") or lv.get("status") or "")
    return str(lv or "")


def _legacy_snapshot(snap):
    """옛 판이 worker-list 의 새 칸(state·liveness)을 못 읽어 `None/None/…` 으로 적어 둔 기준인가."""
    parts = str(snap).split("/")
    return len(parts) >= 2 and parts[0] == "None" and parts[1] == "None"


def worker_snapshot(w):
    """worker-list 한 행을 «바뀌었나» 로 대조할 문자열로."""
    snap = f"{w.get('workerState')}/{w.get('dispatchStatus')}/{w.get('terminalState')}"
    lv = _liveness(w)
    return f"{snap}/{lv}" if lv else snap


def classify_batch(messages, seen):
    """check 가 준 배달 한 묶음을 가른다 → (heartbeat 만인가, 새 메시지, 이미 보고한 메시지).

    파일도 orca 도 안 본다(자기검증이 여기부터 문다)."""
    real = [m for m in messages if m.get("type") != "heartbeat"]
    new = [m for m in real if m.get("id") not in seen]
    old = [m for m in real if m.get("id") in seen]
    return (not real), new, old


def inbox_events(messages, run, seen):
    """inbox 에서 이 Run 앞으로 온, heartbeat 가 아닌, 아직 안 본 메시지.

    ⚠️ `read`·`delivered_at` 로 거르지 않는다. check 가 놓친 질문은 이미 «읽음» 으로 찍혀 있었다
       (그래서 check 에 안 나온다 · 경위 S-inbox). 이 Run 의 상태 파일이 기억하는 id 만 뺀다."""
    want = f"run:{run}"
    return [m for m in messages
            if m.get("to_handle") == want and m.get("type") != "heartbeat" and m.get("id") not in seen]


def _git_head(wt):
    if not wt or not os.path.isdir(wt):
        return None, ""
    head = git(wt, "rev-parse", "HEAD")
    subj = (git(wt, "log", "-1", "--format=%s") or "") if head else ""
    return head, subj


def worktree_of(w):
    """worker-list 한 행의 워크트리 경로. `worktreeId` 꼴은 `<저장소id>::<경로>` 다."""
    for v in ((w.get("resource") or {}).get("worktreeId"),
              ((w.get("projection") or {}).get("workspace") or {}).get("id")):
        if isinstance(v, str) and "::" in v:
            p = v.split("::", 1)[1]
            if os.path.isabs(p):
                return p
    return None


def poll_once(run, st, inbox_limit):
    """한 번 본다 → (사건 목록, 오류 목록). 상태 파일(st)을 갱신한다(저장은 부르는 쪽)."""
    seen = set(st.setdefault("seen", []))
    workers = st.setdefault("workers", {})
    heads = st.setdefault("heads", {})
    beats = st.setdefault("heartbeats", {})
    events, errors = [], []

    def remember(m):
        seen.add(m.get("id"))
        st["seen"].append(m.get("id"))
        if m.get("type") == "worker_done":     # dispatch 별 완료 기록 — status·collect 가 «늦게 온·중복» 을 가른다
            d = _payload(m).get("dispatchId")
            if d:
                recs = st.setdefault("done", {}).setdefault(d, [])
                if m.get("id") not in {r.get("id") for r in recs}:
                    recs.append({"id": m.get("id"), "at": m.get("created_at"), "outcome": _payload(m).get("outcome")})

    # ① check — heartbeat 만 든 배달은 스스로 ack 하고 다음 배달을 본다. 사건이 든 배달은 ack 하지 않는다
    #   (처리하기 전에 ack 하면 질문이 사라진다 — orca 지침 «모든 메시지를 처리한 뒤 ack»).
    for _ in range(DRAIN_LIMIT):
        try:
            rc, resp, out, err = orca(["check", "--run", run])
        except OrcaError as exc:
            errors.append(f"check: {exc}")
            break
        if not isinstance(resp, dict) or resp.get("ok") is not True:
            errors.append(f"check 실패(rc={rc}): {(out or err or '')[-300:]}")
            break
        r = resp.get("result") or {}
        msgs = r.get("messages") or []
        if not msgs:
            break
        did = r.get("deliveryId")
        for m in msgs:
            if m.get("type") == "heartbeat":
                p = _payload(m)
                if p.get("dispatchId"):
                    beats[p["dispatchId"]] = {"phase": p.get("phase"), "at": m.get("created_at")}
        hb_only, new, old = classify_batch(msgs, seen)
        if hb_only:
            if id_problem("delivery", did):
                errors.append(f"heartbeat 배달의 deliveryId 가 이상하다: {did!r}")
                break
            try:
                rc, aresp, out, err = orca(["check", "--ack", did])
            except OrcaError as exc:
                errors.append(f"check --ack: {exc}")
                break
            if not isinstance(aresp, dict) or aresp.get("ok") is not True:
                errors.append(f"heartbeat 배달 ack 실패(rc={rc}): {(out or err or '')[-300:]}")
                break
            continue
        for m in new:
            remember(m)
            events.append({"kind": "message", "via": "check", "delivery": did, "m": m})
        if not new:
            events.append({"kind": "unacked", "delivery": did, "ids": [m.get("id") for m in old]})
        st["pending_delivery"] = did
        break

    # ② inbox — check 가 놓친 것(run 앞으로 온 질문·완료)을 여기서 잡는다
    try:
        rc, resp, out, err = orca(["inbox", "--limit", str(inbox_limit)])
        if isinstance(resp, dict) and resp.get("ok") is True:
            for m in inbox_events((resp.get("result") or {}).get("messages") or [], run, seen):
                remember(m)
                events.append({"kind": "message", "via": "inbox", "delivery": None, "m": m})
        else:
            errors.append(f"inbox 실패(rc={rc}): {(out or err or '')[-300:]}")
    except OrcaError as exc:
        errors.append(f"inbox: {exc}")

    # ③ worker-list — 상태가 바뀐 dispatch. 처음 보는 행은 기준만 잡는다(죽어 있으면 그것도 사건이다)
    watch = {}      # 워크트리 경로 → dispatch id (④ 가 본다)
    for d, info in (st.get("dispatches") or {}).items():
        if (info or {}).get("worktree"):
            watch[info["worktree"]] = d
    try:
        for w in list_workers(run):
            d = w.get("dispatchId")
            snap = worker_snapshot(w)
            prev = workers.get(d)
            if prev is not None and prev != snap:
                # 옛 판이 칸을 못 읽어 «None/None/…» 으로 적어 둔 기준은 새 판의 정상 상태와 비교해도 사건이 아니다. 하지만 새 스냅샷이
                # 실패·무응답·알수없음이면 기준만 덮고 넘어가지 않고 사건으로 낸다.
                if not (_legacy_snapshot(prev) and classify_state_change(snap) == "상태"):
                    events.append({"kind": "state", "dispatch": d, "prev": prev, "now": snap})
            elif prev is None and classify_state_change(snap) != "상태":
                events.append({"kind": "state", "dispatch": d, "prev": "(처음 봄)", "now": snap})     # 처음 본 행이 실패·무응답·모르는 상태면 그것도 사건이다
            workers[d] = snap
            p = worktree_of(w)
            if p and w.get("terminalState") == "active":
                watch[p] = d
    except OrcaError as exc:
        errors.append(f"worker-list: {exc}")

    # ④ 워크트리 HEAD — worker_done 없이 커밋만 하고 끝난 완료를 잡는다(G40)
    for wt, d in sorted(watch.items()):
        head, subj = _git_head(wt)
        if not head:
            continue
        prev = heads.get(wt)
        if prev and prev != head:
            info = (st.get("dispatches") or {}).get(d) or {}
            events.append({"kind": "commit", "dispatch": d, "branch": info.get("branch"), "worktree": wt,
                           "prev": prev, "now": head, "subject": subj})
        heads[wt] = head

    st["baseline"] = True
    st["last_poll_at"] = now_iso()
    return events, errors


def render_events(run, events, st):
    lines = [f"[orca_batch wait] {run} — 새 사건 {len(events)}건 ({time.strftime('%H:%M:%S')})"]
    acks = []
    for e in events:
        k = e["kind"]
        if k == "message":
            m, p = e["m"], _payload(e["m"])
            d = p.get("dispatchId") or "?"
            t = m.get("type")
            via = "check" if e["via"] == "check" else "inbox — check 에는 안 나왔다"
            lines.append(f"  - [{t}] {m.get('id')} · {d} · ({via})")
            lines.append(f"    제목: {m.get('subject')}")
            body = (m.get("body") or "").strip()
            if body:
                lines += ["    본문: " + ln for ln in body.splitlines()]
            if t == "question":
                lines.append(f"    답하기: orca orchestration reply --id {m.get('id')} --body \"<답>\" --json"
                             "  (답한 뒤 원장에 add-block · resolve-block 으로도 남긴다)")
            elif t == "worker_done":
                lines.append(f"    outcome={p.get('outcome')!r} · 보고 {p.get('reportPath')!r}")
                info = (st.get("dispatches") or {}).get(d) or {}
                wt = info.get("worktree")
                head, subj = _git_head(wt)
                lines.append(f"    완료 대조: worker-list {(st.get('workers') or {}).get(d, '?')} · "
                             + (f"HEAD {head[:9]} {subj!r}" if head else
                                "HEAD 모름 — 그 묶음 워크트리에서 git log 로 약속한 커밋을 본다"))
                lines.append(f"    회수 → 정리: qab orca_batch.py collect --run {run} --dispatch {d} --out <회차 폴더>"
                             f"  →  qab orca_batch.py release --run {run} --dispatch {d}"
                             "  (collect 가 transcript 를 가려 저장하고 요약만 낸다 · release 는 collect 뒤에만 된다)")
            if e.get("delivery"):
                acks.append(e["delivery"])
        elif k == "unacked":
            lines.append(f"  - [아직 ack 안 함] {e['delivery']} — 이미 보고한 메시지 {', '.join(e['ids'])} 가 든 배달이다")
            acks.append(e["delivery"])
        elif k == "state":
            lines.append(f"  - [상태] {e['dispatch']}: {e['prev']} → {e['now']}")
        elif k == "commit":
            lines.append(f"  - [커밋] {e['dispatch']} ({e.get('branch')}): {e['prev'][:9]} → {e['now'][:9]} {e['subject']!r}")
    for did in dict.fromkeys(acks):
        lines.append(f"처리한 뒤 ack: qab orca_batch.py ack --run {run} --delivery {did}")
    return "\n".join(lines)


def render_checkpoint(run, st, minutes, extra_rows):
    n = st.get("empty_waits", 0)
    lines = [f"[orca_batch wait] {run} — {minutes:g}분 동안 새 사건 없음. 실패가 아니라 체크포인트다(연속 {n}번째)."]
    beats = st.get("heartbeats") or {}
    for d, snap in sorted((st.get("workers") or {}).items()):
        b = beats.get(d) or {}
        lines.append(f"  {d}  {snap}" + (f" · 마지막 heartbeat {b.get('at')} {b.get('phase')}" if b else ""))
    if extra_rows is not None:
        lines.append(f"  빈 대기가 {n}번 이어졌다 — 각 행의 nextAction 을 그대로 따른다(worker-list --include-remote):")
        for w in extra_rows:
            pj = w.get("projection") or {}
            lines.append(f"    {w.get('dispatchId')} liveness={json.dumps(pj.get('liveness'), ensure_ascii=False)} "
                         f"attention={json.dumps(pj.get('attention'), ensure_ascii=False)} "
                         f"nextAction={json.dumps(pj.get('nextAction'), ensure_ascii=False)}")
        lines.append("  ⚠️ «멈춘 것 같다» 로 worker-stop·재시작 하지 마라 — exited 같은 적극적 증거가 있을 때만 움직인다.")
    lines.append("  다시 기다리려면 같은 명령을 다시 부른다.")
    return "\n".join(lines)


def effective_interval(requested, testing):
    """실제 회차에서는 MIN_INTERVAL 아래로 안 내려간다. 가짜 orca 를 꽂은 시험에서만 0 을 허락한다."""
    v = max(0.0, float(requested))
    return v if (testing or v >= MIN_INTERVAL) else MIN_INTERVAL


# ---------------------------------------------------------------- 사건 한 줄(--event-line)
#   백그라운드 Bash 알림에는 출력이 안 실려 오케스트레이터가 출력 파일을 다시 읽게 된다(되읽기 호출 하나가 문맥
#   전체를 다시 읽는다). Monitor 도구는 표준 출력 한 줄을 알림 본문에 그대로 싣는다. 그래서 사건 하나를 한 줄로
#   내고, 긴 원문은 로그 파일에 두고 그 경로만 줄에 단다.
#     사건 <종류> <묶음id> <키=값 …> 로그=<경로>
#   종류: 질문 · 완료 · 실패 · 시간초과 · 무응답 · 커밋 · 상태 · 미확인배달 · 연락끊김 · 알수없음. 알 수 없는 상태·메시지 유형은
#   조용히 넘기지 않고 «알수없음» 으로 낸다. 질문이 둘이면 줄도 둘이다.
EVENT_FAIL_WORDS = ("fail", "error", "abort", "cancel", "timed_out", "timeout", "crash", "denied", "rejected")
EVENT_GONE_WORDS = ("exited", "dead", "stalled", "silent", "unresponsive", "unreachable", "lost", "hung", "gone", "stuck")
EVENT_OK_OUTCOMES = ("succeeded", "success", "completed", "complete", "ok", "done")
EVENT_LIVE_STATES = ("ready", "starting", "running", "working", "idle", "busy", "waiting")            # 일하는 중인 정상 workerState(1.4.247 표본 포함)
EVENT_DONE_STATES = ("succeeded", "completed")
EVENT_KNOWN_STATE = (
    set(EVENT_LIVE_STATES) | set(EVENT_DONE_STATES),                                                      # workerState
    {"dispatched", "running", "in_progress", "queued", "pending", "completed"} | set(EVENT_LIVE_STATES),  # dispatchStatus
    {"active", "released", "reclaimable", "closed", "idle", "none",                                        # terminalState(none = 칸 없음)
     "release_pending", "retained", "release_unknown"},                                                    # release 도중·뒤에 settle·RELEASE_OUTCOMES 가 아는 값
)
EVENT_ENDED_TERMINAL = ("released", "reclaimable", "closed")
EVENT_TEXT_MAX = 140
EVENT_NEXT_MAX = 300           # nextAction 한 칸은 이 길이까지 공백 그대로 싣는다(넘으면 잘림 표시 + 전문은 로그)
EVENT_QUESTION_MAX = 1500       # 질문 본문은 사람에게 그대로 올릴 글이라 이 길이까지 한 줄에 온전히 싣는다


def _ev_text(s, n=EVENT_TEXT_MAX):
    s = re.sub(r"\s+", " ", str(s or "")).strip().replace('"', "'")
    return s if len(s) <= n else s[:n - 1] + "…"


def _ev_body(s, n=EVENT_QUESTION_MAX):
    """질문 본문 → 한 줄에 그대로 싣는 글. n자 이하면 자르지 않는다. 줄바꿈·탭·따옴표·역슬래시는 이스케이프해서(\\n \\t \\" \\\\)
    사건 줄이 한 줄로 남게 한다. n자를 넘으면 앞 n자만 싣고 «…(잘림: 전체 N자 중 n자 · 전문은 로그=)» 를 붙인다."""
    raw = str(s or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    cut = len(raw) > n
    t = raw[:n] if cut else raw
    t = t.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")
    t = re.sub(r"[\x00-\x1f\x7f\x85\u2028\u2029]", lambda m: "\\u%04x" % ord(m.group()), t)   # 남은 제어문자·유니코드 줄 끝도 줄을 깨지 않게
    return t + (f"…(잘림: 전체 {len(raw)}자 중 {n}자 · 전문은 로그=)" if cut else "")


def _ev_esc(s):
    """사건 줄의 값(결과·보고·id·브랜치·상태…) → 줄바꿈·탭·제어문자·유니코드 줄 끝을 이스케이프한 글. 사건 줄은 언제나 한 줄이어야 한다."""
    t = str(s if s is not None else "")
    t = t.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\\n").replace("\t", "\\t")
    return re.sub(r"[\x00-\x1f\x7f\x85\u2028\u2029]", lambda m: "\\u%04x" % ord(m.group()), t)


def _ev_has(s, words):
    s = str(s or "").lower()
    return any(w in s for w in words)


def classify_state_change(now):
    """worker-list 스냅샷(`워커/dispatch/터미널[/liveness]`) → 사건 종류. 어휘를 모르면 «알수없음» 이다.

    일이 끝난 워커(워커 succeeded·completed, 또는 터미널 released·reclaimable·closed)의 liveness exited 는 정상이다 — 무응답이 아니다."""
    parts = str(now).split("/")
    parts += [""] * (3 - len(parts)) if len(parts) < 3 else []
    live = parts[3] if len(parts) > 3 else ""
    ended = parts[0].lower() in EVENT_DONE_STATES or parts[2].lower() in EVENT_ENDED_TERMINAL
    if _ev_has(live, EVENT_GONE_WORDS) and not (ended and live.lower() == "exited"):
        return "무응답"
    if _ev_has("/".join(parts[:2]), EVENT_FAIL_WORDS):
        return "실패"
    live_ok = ("alive", "active", "ok", "live", "running", "working", "idle") + (("exited",) if ended else ())
    if all(parts[i].lower() in EVENT_KNOWN_STATE[i] for i in range(3)) and (not live or live.lower() in live_ok):
        return "상태"
    return "알수없음"


def bundle_of_dispatch(st, d):
    """dispatch → 묶음 id. worker-start 가 spec 의 «묶음» 줄을 적어 둔다(옛 기록은 제목·브랜치로 때운다)."""
    info = (st.get("dispatches") or {}).get(d) or {}
    if info.get("bundle"):
        return str(info["bundle"])
    m = re.match(r"^(B[0-9A-Za-z_-]{1,20})\b", str(info.get("title") or ""))
    return m.group(1) if m else (str(info.get("branch")) if info.get("branch") else "?")


def append_event_log(run, text):
    """사건 원문을 <상태 자리>/<run>.events.log 에 덧붙인다 → 경로(못 쓰면 «(쓰기실패)»). 줄에 단 경로가 이 파일이다."""
    path = os.path.join(state_dir(), f"{run}.events.log")
    try:
        os.makedirs(state_dir(), exist_ok=True)
        # 질문 원문이 담기므로 상태 파일처럼 0600 으로 만든다(이미 있던 느슨한 로그도 조인다)
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.fchmod(fd, 0o600)
        except OSError:
            pass
        with os.fdopen(fd, "a", encoding="utf-8", errors="backslashreplace") as fh:     # 고아 서로게이트 같은 글자도 로그를 죽이지 않는다
            fh.write(f"\n== {now_iso()} ==\n{text}\n")
        return path
    except (OSError, ValueError):
        return "(쓰기실패)"


def event_lines(run, events, st, log):
    """사건 목록 → 사건 한 줄씩. 순수에 가깝다(워커 완료의 HEAD 만 git 으로 본다). 값은 모두 줄바꿈을 이스케이프한다(한 줄 계약)."""
    out = []
    tail = f" 로그={log}"
    for e in events:
        k = e["kind"]
        if k == "message":
            m, p = e["m"], _payload(e["m"])
            d = _ev_esc(p.get("dispatchId") or "?")
            b = _ev_esc(bundle_of_dispatch(st, p.get("dispatchId") or "?"))
            t = m.get("type")
            base = f"d={d} 메시지={_ev_esc(m.get('id'))}" + (f" 배달={_ev_esc(e['delivery'])}" if e.get("delivery") else "")
            if t == "question":
                out.append(f"사건 질문 {b} {base} 제목=\"{_ev_text(m.get('subject'), 80)}\" 본문=\"{_ev_body(m.get('body'))}\"" + tail)
            elif t == "worker_done":
                oc = str(p.get("outcome") or "")
                if _ev_has(oc, EVENT_FAIL_WORDS):
                    kind = "실패"
                elif oc.lower() in EVENT_OK_OUTCOMES:
                    kind = "완료"
                else:
                    kind = "알수없음"
                wt = ((st.get("dispatches") or {}).get(p.get("dispatchId") or "?") or {}).get("worktree")
                head, _subj = _git_head(wt)
                out.append(f"사건 {kind} {b} {base} 결과={_ev_esc(oc or '?')} 보고={_ev_esc(p.get('reportPath') or '-')}"
                           f" HEAD={head[:9] if head else '?'} 워커={_ev_esc((st.get('workers') or {}).get(p.get('dispatchId') or '?', '?'))}" + tail)
            else:
                kind = "실패" if _ev_has(t, EVENT_FAIL_WORDS) else "알수없음"
                out.append(f"사건 {kind} {b} {base} 유형={_ev_esc(t)} 제목=\"{_ev_text(m.get('subject'), 80)}\" 본문=\"{_ev_text(m.get('body'))}\"" + tail)
        elif k == "unacked":
            out.append(f"사건 미확인배달 - 배달={_ev_esc(e['delivery'])} 메시지={','.join(_ev_esc(x) for x in e['ids'])}" + tail)
        elif k == "state":
            d = e["dispatch"]
            out.append(f"사건 {classify_state_change(e['now'])} {_ev_esc(bundle_of_dispatch(st, d))} d={_ev_esc(d)} "
                       f"이전={_ev_esc(e['prev'])} 현재={_ev_esc(e['now'])}" + tail)
        elif k == "commit":
            d = e["dispatch"]
            out.append(f"사건 커밋 {_ev_esc(bundle_of_dispatch(st, d))} d={_ev_esc(d)} 브랜치={_ev_esc(e.get('branch') or '?')} sha={_ev_esc(e['now'][:9])}"
                       f" 제목=\"{_ev_text(e.get('subject'), 80)}\"" + tail)
        else:
            out.append(f"사건 알수없음 - 종류={_ev_esc(k)}" + tail)
    return out


def checkpoint_event_line(st, minutes, log, extra_rows=None):
    """빈 대기(시간 초과) → 사건 한 줄. 워커마다 «dispatch:상태(마지막 heartbeat 단계)» 를 단다.
    빈 대기가 세 번 이어져 worker-list --include-remote 를 훑었으면(extra_rows) 각 행의 nextAction 을 `다음=` 에 요약해 싣는다
    (문서의 «세 번째 빈 대기에 같이 낸다» — 줄만 읽는 오케스트레이터가 로그를 열지 않고도 따를 수 있게)."""
    beats = st.get("heartbeats") or {}
    rows = []
    for d, snap in sorted((st.get("workers") or {}).items()):
        b = beats.get(d) or {}
        rows.append(f"{_ev_esc(d)}:{_ev_esc(snap)}" + (f"({_ev_esc(b.get('phase'))}@{_ev_esc(b.get('at'))})" if b else ""))
    line = (f"사건 시간초과 - 분={minutes:g} 연속={st.get('empty_waits', 0)} 워커={';'.join(rows) or '(없음)'}"
            " 안내=실패가_아니라_체크포인트(같은_명령을_다시_건다)")
    if extra_rows is not None:
        nexts = []
        for w in extra_rows:
            na = (w.get("projection") or {}).get("nextAction")
            na_txt = na if isinstance(na, str) else json.dumps(na, ensure_ascii=False)
            nexts.append(f"{_ev_esc(w.get('dispatchId'))}:{_ev_body(na_txt, EVENT_NEXT_MAX)}")      # 공백은 그대로, 줄바꿈만 이스케이프, 길면 잘림 표시
        line += f' 다음(nextAction)="{";".join(nexts) or "(행 없음)"}" 주의=exited_같은_적극적_증거_없이_worker-stop·재시작_금지'
    return line + " 로그=" + log


_LINED = [False]        # 이번 실행에서 사건 줄을 한 줄이라도 냈나 — wait --event-line 이 «줄 없이 끝남» 을 막는 데 쓴다


def _printable(text):
    """표준출력이 인코딩할 수 있는 글로 바꾼다 — 고아 서로게이트처럼 인코딩할 수 없는 글자는 \\udXXX 로 이스케이프한다.
    (이걸 안 하면 UnicodeEncodeError 가 끊긴 파이프로 오해돼 사건도 «사건 오류» 줄도 영영 못 나간다.)"""
    enc = getattr(sys.stdout, "encoding", None) or "utf-8"
    try:
        return str(text).encode(enc, "backslashreplace").decode(enc)
    except LookupError:
        return str(text).encode("utf-8", "backslashreplace").decode("utf-8")


def emit_line(text):
    """사건 줄(들)을 낸다: 쓰고 flush 한다. 실패하면 예외를 그대로 올린다(부르는 쪽이 «봤다» 고 저장하지 않는다).
    글은 먼저 안전하게 바꾸므로 여기서 나는 OSError·ValueError 는 끊긴 파이프·닫힌 출력뿐이다."""
    sys.stdout.write(_printable(text) + "\n")
    sys.stdout.flush()
    _LINED[0] = True


def _silence_stdout():
    """표준출력이 끊겼으면 종료 때 또 터지지 않게 /dev/null 로 돌린다."""
    try:
        fd = os.open(os.devnull, os.O_WRONLY)
        os.dup2(fd, sys.stdout.fileno())
    except (OSError, ValueError):
        pass


def error_event_line(run, rc, reason):
    """event-line 모드가 줄 없이 끝나려 할 때 내는 한 줄: 사건 오류 … 종료코드=N."""
    reason = re.sub(r"\s+", " ", str(reason or "(사유 모름)")).strip()
    log = "(없음)"
    if not id_problem("run", run):
        log = append_event_log(run, f"사건 오류: 종료코드={rc}\n{reason}")
    return (f"사건 오류 - 종료코드={rc} 사유=\"{_ev_text(reason, 200)}\" "
            f"안내=wait_가_줄_없이_끝났다(status_를_확인하고_같은_명령을_다시_건다) 로그={log}")


def _last_error_reason():
    for m in reversed(_ERR_TAIL):
        if "⛔" in m:
            return m
    return _ERR_TAIL[-1] if _ERR_TAIL else ""


def cmd_wait(a):
    """wait. --event-line 이면 어떤 길로 끝나도(잘못된 run id · 상태 락 · orca 호출 실패 · 예외) 사건 줄이 한 줄은 나온다."""
    if not a.event_line:
        return _cmd_wait(a)
    _LINED[0] = False
    del _ERR_TAIL[:]
    try:
        rc = _cmd_wait(a)
        reason = _last_error_reason()
    except KeyboardInterrupt:
        rc, reason = 130, "중단(KeyboardInterrupt)"
    except Exception as exc:                         # noqa: BLE001 — 줄 없이 끝나지 않게 모든 예외를 줄로 바꾼다
        rc, reason = 1, f"{type(exc).__name__}: {exc}"
        eprint(f"⛔ [orca_batch] wait: {reason}")
    if not _LINED[0]:
        try:
            emit_line(error_event_line(a.run, rc, reason))
        except (OSError, ValueError):
            _silence_stdout()
    return rc


def _cmd_wait(a):
    if not need_id("run", a.run):
        return 1
    interval = effective_interval(a.interval, bool(os.environ.get("QA_BATCH_ORCA")))
    if interval != max(0.0, a.interval):
        eprint(f"⚠️ [orca_batch] --interval {a.interval} 은 너무 짧다 — {interval:g}초로 올린다")
    inbox_limit = max(1, min(a.inbox_limit, INBOX_LIMIT_MAX))
    if a.inbox_limit > INBOX_LIMIT_MAX:
        eprint(f"⚠️ [orca_batch] --inbox-limit {a.inbox_limit} 은 seen 보관 수({SEEN_KEEP})의 절반을 넘는다 — "
               f"{inbox_limit} 로 줄인다(잘려 나간 메시지 id 가 «새 사건» 으로 다시 나오지 않게)")
    elif a.inbox_limit < 1:
        eprint(f"⚠️ [orca_batch] --inbox-limit {a.inbox_limit} 은 너무 작다 — 1 로 올린다")
    st, base = edit_state(a.run)
    if base is None:
        eprint(f"⚠️ [orca_batch] {a.run} 의 상태 파일이 없다(run-create 를 이 스크립트로 안 했다). 첫 번에는 이 Run 앞으로 "
               "온 지난 메시지까지 전부 사건으로 낸다 — 이미 처리한 것은 넘긴다.")
    deadline = time.monotonic() + max(0.0, a.max_minutes) * 60
    fails = 0
    while True:
        events, errors = poll_once(a.run, st, inbox_limit)
        if events:
            st["empty_waits"] = 0
            # 출력하고 flush 한 뒤에 «봤다» 고 저장한다. 그 사이에 끊기거나 출력이 실패하면 저장하지 않으므로 다음 wait 이 같은 사건을 다시 낸다
            # (같은 사건이 두 번 나오는 쪽이 사라지는 쪽보다 낫다). 그리는 데 쓰는 상태는 저장 없이 최신 파일에 내 변경을 얹은 사본이다.
            view = merge_state(load_state(a.run), base, st)
            if a.event_line:      # 글 만들기는 try 밖 — 여기서 난 예외가 끊긴 파이프로 오해되지 않게 한다(wrapper 가 «사건 오류» 줄로 바꾼다)
                full = render_events(a.run, events, view)
                text = "\n".join(event_lines(a.run, events, view, append_event_log(a.run, full)))
            else:
                text = render_events(a.run, events, view)
            try:
                emit_line(text)
            except (OSError, ValueError) as exc:         # 끊긴 파이프·닫힌 출력만 «저장하지 않음» 길이다
                _silence_stdout()
                eprint(f"⛔ [orca_batch] 사건을 출력하지 못했다({exc}) — 봤다고 저장하지 않았다. 다음 wait 이 같은 사건을 다시 낸다")
                return 1
            try:
                st = save_state(a.run, st, base)
            except Exception as exc:                      # noqa: BLE001 — 낸 뒤 저장이 실패해도 줄 없이 끝나지 않게 한다
                reason = f"사건은 냈지만 상태 파일을 저장하지 못했다({type(exc).__name__}: {exc}) — 다음 wait 이 같은 사건을 다시 낸다"
                eprint(f"⛔ [orca_batch] {reason}")
                if a.event_line:
                    try:
                        emit_line(error_event_line(a.run, 1, reason))
                    except (OSError, ValueError):
                        _silence_stdout()
                return 1
            for e in errors:
                eprint(f"⚠️ [orca_batch] {e}")
            return 4 if all(e["kind"] == "unacked" for e in events) else 0
        # 폴링마다 락 안에서 «이번에 바뀐 것» 만 얹고, 그 사이 남이 쓴 것(새 dispatch·ack)을 받아 다음 폴링에 쓴다
        st = save_state(a.run, st, base)
        base = copy.deepcopy(st)
        if errors:
            fails += 1
            for e in errors:
                eprint(f"⚠️ [orca_batch] {e}")
            if fails >= ORCA_FAIL_LIMIT:
                eprint(f"⛔ [orca_batch] orca 호출이 {fails}번 연달아 실패했다 — 기다림을 멈춘다. "
                       "연락이 끊긴 것은 워커가 죽은 것이 아니다(재시작하지 마라).")
                if a.event_line:
                    lg = append_event_log(a.run, "orca 호출 연속 실패:\n" + "\n".join(errors))
                    emit_line(f"사건 연락끊김 - 횟수={fails} 안내=워커가_죽은_것이_아님(재시작하지_말고_사람에게_알린다) "
                              f"마지막={_ev_text(errors[-1] if errors else '?', 100)} 로그={lg}")
                return 1
        else:
            fails = 0
        if time.monotonic() >= deadline:
            st["empty_waits"] = st.get("empty_waits", 0) + 1
            st = save_state(a.run, st, base)
            base = copy.deepcopy(st)
            extra = None
            if st["empty_waits"] >= EMPTY_WAITS_ENUMERATE:
                try:
                    rc, resp, out, err = orca(["worker-list", "--run", a.run, "--include-remote"])
                    extra = ((resp or {}).get("result") or {}).get("workers") or []
                except OrcaError as exc:
                    eprint(f"⚠️ [orca_batch] worker-list --include-remote: {exc}")
                    extra = []
            if a.event_line:
                lg = append_event_log(a.run, render_checkpoint(a.run, st, a.max_minutes, extra))
                emit_line(checkpoint_event_line(st, a.max_minutes, lg, extra))
            else:
                print(render_checkpoint(a.run, st, a.max_minutes, extra), flush=True)
            return 3
        time.sleep(min(interval, max(0.0, deadline - time.monotonic())) if interval else 0)


def cmd_ack(a):
    if not (need_id("run", a.run) and need_id("delivery", a.delivery)):
        return 1
    st, base = edit_state(a.run)
    seen = set(st.get("seen") or [])
    rc, resp, out, err = orca(["check", "--run", a.run])
    if not isinstance(resp, dict) or resp.get("ok") is not True:
        eprint(f"⛔ [orca_batch] check 실패(rc={rc}): {(out or err or '')[-300:]}")
        return 1
    r = resp.get("result") or {}
    did = r.get("deliveryId")
    if not did:
        eprint(f"✓ [orca_batch] 지금 걸린 배달이 없다 — {a.delivery} 는 이미 ack 됐다")
        return 0
    if did != a.delivery:
        eprint(f"⛔ [orca_batch] 지금 걸린 배달은 {did} 다 — {a.delivery} 가 아니다. wait 로 다시 본다.")
        return 1
    _hb, new, _old = classify_batch(r.get("messages") or [], seen)
    if new:
        eprint(f"⛔ [orca_batch] {did} 에 아직 안 본 메시지가 있다 — ack 하면 사라진다: "
               + ", ".join(f"{m.get('id')}({m.get('type')})" for m in new))
        eprint("   wait 로 먼저 보고 처리한 뒤 ack 한다.")
        return 1
    # 막지는 않는다 — ack 는 배달 처리일 뿐이다. 다만 회수 전에 정리부터 하는 순서(경위 S-harvest)를 여기서 짚는다
    for m in r.get("messages") or []:
        d = _payload(m).get("dispatchId") if m.get("type") == "worker_done" else None
        if not d:
            continue
        if not (st.get("collected") or {}).get(d):
            eprint(f"⚠️ [orca_batch] {d} 의 worker_done 은 아직 collect 전이다 — ack 는 하되, 정리 전에 "
                   f"qab orca_batch.py collect --run {a.run} --dispatch {d} --out <회차 폴더> → release 를 한다")
        elif not (st.get("released") or {}).get(d):
            eprint(f"⚠️ [orca_batch] {d} 는 collect 했지만 아직 release 전이다 — "
                   f"qab orca_batch.py release --run {a.run} --dispatch {d}")
    rc, aresp, out, err = orca(["check", "--ack", did])
    if not isinstance(aresp, dict) or aresp.get("ok") is not True:
        eprint(f"⛔ [orca_batch] ack 실패(rc={rc}): {(out or err or '')[-300:]}")
        return 1
    st.setdefault("acked", []).append(did)
    if st.get("pending_delivery") == did:
        st.pop("pending_delivery", None)
    save_state(a.run, st, base)
    print(did)
    eprint(f"✓ [orca_batch] ack {did}")
    return 0


def cmd_json(_a):
    text = sys.stdin.read()
    clean, dropped = strip_keepalive(text)
    obj = scan_response(clean)
    if obj is None:
        eprint(f"⛔ [orca_batch] 응답 JSON 을 못 찾았다(keepalive {dropped}줄은 걷었다)")
        return 1
    print(json.dumps(obj, ensure_ascii=False, indent=2))
    if dropped:
        eprint(f"✓ [orca_batch] keepalive {dropped}줄을 걷었다")
    return 0


# ---------------------------------------------------------------- 구조화된 오류(새 하위 명령 공통)
class CmdError(Exception):
    """새 하위 명령(audit·status·collect·release·settle)의 거부. `--json` 이면 {ok:false, code, message, hint}.

    code: usage(2) · bad_id · not_in_run · not_collected · release_unknown · orca_failed · schema_invalid ·
          bad_snapshot · violation(1). hint 에는 «다음에 칠 명령» 을 적는다 — 다음 회차는 문서보다 이 줄을 먼저 본다."""

    def __init__(self, code, message, hint="", rc=1, extra=None):
        super().__init__(message)
        self.code, self.message, self.hint, self.rc, self.extra = code, message, hint, rc, extra or {}


def emit_error(a, err):
    if getattr(a, "json", False):
        print(json.dumps({"ok": False, "code": err.code, "message": err.message, "hint": err.hint, **err.extra},
                         ensure_ascii=False, indent=1))
    else:
        eprint(f"⛔ [orca_batch] {err.message}")
        if err.hint:
            eprint(f"   다음: {err.hint}")
    return err.rc


def usage(message, hint=""):
    return CmdError("usage", message, hint, rc=2)


def write_atomic(path, data):
    """임시 파일 → fsync → 바꿔치기. 쓰다 죽어도 반쯤 쓴 파일이 그 자리에 남지 않는다."""
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix="." + os.path.basename(path) + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data if isinstance(data, bytes) else data.encode("utf-8"))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


# ---------------------------------------------------------------- 사후 검사(audit) — 1·3단계 워크트리 대조
#   Orca 워커는 도구 제한이 없다(1.4.224 의 worker-start 에 권한·도구·경로 옵션이 없다). 그래서 «진단은 코드를 안
#   고친다»·«수정은 자기 트리만 고친다» 를 실행 수준에서 못 막고, 끝난 뒤 이 대조로 잡는다. 읽기 접근·기기 접근은
#   어떤 사후 대조로도 못 잡는다(남는 위험).
#   옛 env.sh 판의 사각(모형 레포에서 재현된다): A 1단계 커밋 통과 · B 원장 수정 통과(면제 접두가
#   qa-cases/ 전체) · C 남의 트리 untracked 통과 · D 남의 트리 커밋 통과 · F 3단계 중 오케스트레이터의 원장 쓰기가
#   거짓 경보. 지문이 해시 한 줄이라 무엇이 바뀌었는지도 안 보였다.
LEDGER_REL = ("docs/project-guide/qa-cases/cases.json", "docs/project-guide/qa-cases/cases-status.md")
CASE_DIRS = ("docs/project-guide/qa-cases/", "docs/designs/handoff/qa-cases/")
SNAP_SCHEMA = "qa-batch-audit-snapshot/1"
DIGEST_MAX = 32 * 1024 * 1024    # 이보다 큰 파일은 크기·수정 시각으로 지문을 낸다(전부 읽지 않는다)
_CASE_ID = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._-]{0,120}$")
_SHA40 = re.compile(r"^[0-9a-f]{40}$")
STAGE_LABEL = {"diagnose": "1단계(진단)", "fix": "3단계(수정)"}


def git_raw(path, *args, timeout=60):
    """git 출력 바이트(-z 용). 실패하면 None. `--no-optional-locks` — 남의 트리의 index 를 덧쓰지 않는다."""
    try:
        p = subprocess.run(["git", "--no-optional-locks", "-C", path, *args], capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout if p.returncode == 0 else None


def git_rc(path, *args, timeout=60):
    try:
        return subprocess.run(["git", "--no-optional-locks", "-C", path, *args], capture_output=True,
                              timeout=timeout).returncode
    except (OSError, subprocess.SubprocessError):
        return None


def list_worktrees(repo):
    """`git worktree list --porcelain` → [{path, head, branch, detached}] (bare 제외). 못 읽으면 None."""
    out = git(repo, "worktree", "list", "--porcelain")
    if out is None:
        return None
    rows, cur = [], None
    for line in out.splitlines():
        if line.startswith("worktree "):
            cur = {"path": real(line[len("worktree "):]), "head": None, "branch": None, "detached": False,
                   "bare": False}
            rows.append(cur)
        elif cur is None:
            continue
        elif line.startswith("HEAD "):
            cur["head"] = line[5:].strip()
        elif line.startswith("branch "):
            b = line[7:].strip()
            cur["branch"] = b[len("refs/heads/"):] if b.startswith("refs/heads/") else b
        elif line == "detached":
            cur["detached"] = True
        elif line == "bare":
            cur["bare"] = True
        elif not line.strip():
            cur = None
    return [r for r in rows if not r["bare"]]


def status_entries(path):
    """`git status --porcelain=v1 -z --untracked-files=all` → [(xy, 경로, 옛 경로 또는 None)]. 못 읽으면 None."""
    raw = git_raw(path, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    if raw is None:
        return None
    toks, out, i = raw.split(b"\0"), [], 0
    while i < len(toks):
        t = toks[i]
        i += 1
        if len(t) < 4:
            continue
        s = t.decode("utf-8", "replace")
        xy, p, orig = s[:2], s[3:], None
        if "R" in xy or "C" in xy:           # -z 꼴의 이름 바꿈은 «새 경로\0옛 경로» 다
            if i < len(toks):
                orig = toks[i].decode("utf-8", "replace")
                i += 1
        out.append((xy, p, orig))
    return out


def file_digest(path):
    """작업 트리 파일의 내용 지문. 상태 줄(` M x`)이 같아도 내용이 또 바뀌었으면 다른 값이 나와야 한다."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return "absent"
    except OSError as exc:
        return f"error:{exc.errno}"
    if stat.S_ISLNK(st.st_mode):
        try:
            return "link:" + os.readlink(path)
        except OSError:
            return "link:?"
    if stat.S_ISDIR(st.st_mode):
        return "dir"
    if st.st_size > DIGEST_MAX:
        return f"big:{st.st_size}:{st.st_mtime_ns}"
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
    except OSError as exc:
        return f"error:{exc.errno}"
    return "sha256:" + h.hexdigest()


def worktree_state(w, skip_status=False):
    row = {"path": w["path"], "head": w.get("head"), "branch": w.get("branch"), "detached": bool(w.get("detached")),
           "status": "ok", "entries": []}
    if skip_status:              # 대조에서 빠지는 묶음 트리 자신 — status 를 안 읽는다
        row["status"] = "skipped"
        return row
    if not os.path.isdir(w["path"]):
        row["status"] = "missing"
        return row
    ents = status_entries(w["path"])
    if ents is None:
        row["status"] = "unreadable"
        return row
    row["entries"] = [{"xy": xy, "path": p, "orig": o, "digest": file_digest(os.path.join(w["path"], p))}
                      for xy, p, o in ents]
    return row


def take_snapshot(repo, orch, for_worktree=None, skip=None):
    """레포의 모든 워크트리(메인·오케스트레이터 트리 포함) → 스냅샷. 목록을 못 얻으면 None.

    skip 은 check 가 «지금» 을 찍을 때만 쓴다 — 대조에서 빠지는 묶음 트리의 status 를 읽지 않는다."""
    wts = list_worktrees(repo)
    if wts is None:
        return None
    sk = real(skip) if skip else None
    # 워크트리마다 git status 한 번(워크트리 수십 개를 차례로 읽으면 몇 초가 든다). 트리마다 index 가 따로라
    #   나란히 읽어도 서로 안 밟는다(--no-optional-locks 라 index 도 안 쓴다).
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=max(1, min(8, len(wts)))) as ex:
        rows = list(ex.map(lambda w: worktree_state(w, skip_status=(w["path"] == sk)), wts))
    return {"schema": SNAP_SCHEMA, "taken_at": now_iso(), "repo": real(repo), "orch": real(orch) if orch else None,
            "for_worktree": real(for_worktree) if for_worktree else None, "worktrees": rows}


def snapshot_problems(snap):
    """«안 바뀌었다» 를 증명할 수 있는 스냅샷인가 — 비었거나 꼴이 틀리면 대조 자체가 공허하다."""
    if not isinstance(snap, dict):
        return ["스냅샷이 JSON 객체가 아니다"]
    if snap.get("schema") != SNAP_SCHEMA:
        return [f"스냅샷 꼴이 아니다(schema={snap.get('schema')!r}, 기대 {SNAP_SCHEMA})"]
    wts = snap.get("worktrees")
    if not isinstance(wts, list) or not wts:
        return ["스냅샷에 워크트리가 하나도 없다 — 대조할 대상이 없으면 «밖이 그대로다» 를 증명할 수 없다"]
    for w in wts:
        if not isinstance(w, dict) or not isinstance(w.get("path"), str) or not isinstance(w.get("entries"), list):
            return ["스냅샷 항목 꼴이 틀렸다(path·entries 가 없다)"]
    return []


def _rule_hit(rules, wt, rel):
    """허용 규칙 — scope=tree 는 그 트리 전체(HEAD 이동 포함), scope=path 는 그 파일·폴더 아래 파일만."""
    for r in rules:
        if r["scope"] == "tree" and real(wt) == r["path"]:
            return r
        if r["scope"] == "path" and rel:
            ap = os.path.join(real(wt), rel)
            if ap == r["path"] or ap.startswith(r["path"].rstrip("/") + "/"):
                return r
    return None


def compare_outside(before, now, batch_wt, rules):
    """묶음 트리를 뺀 모든 워크트리의 전/후 → (위반, 허용). 사건마다 트리와 파일 이름을 단다.

    사건: worktree_added · worktree_removed · worktree_status · head_moved · file_added(새로 바뀜) ·
          file_changed(상태나 내용이 또 바뀜) · file_cleared(바뀌어 있던 것이 깨끗해짐 — 커밋이나 되돌림)."""
    b = {w["path"]: w for w in (before or {}).get("worktrees") or []}
    n = {w["path"]: w for w in (now or {}).get("worktrees") or []}
    me = real(batch_wt) if batch_wt else None
    events = []
    for p in sorted(set(b) | set(n)):
        if real(p) == me:
            continue
        wb, wn = b.get(p), n.get(p)
        if wb is None:
            events.append({"kind": "worktree_added", "worktree": p, "path": None, "after": wn.get("branch")})
            continue
        if wn is None:
            events.append({"kind": "worktree_removed", "worktree": p, "path": None, "before": wb.get("branch")})
            continue
        if wb.get("status") != wn.get("status"):
            events.append({"kind": "worktree_status", "worktree": p, "path": None,
                           "before": wb.get("status"), "after": wn.get("status")})
        if wb.get("head") != wn.get("head"):
            events.append({"kind": "head_moved", "worktree": p, "path": None,
                           "before": wb.get("head"), "after": wn.get("head")})
        eb = {e["path"]: e for e in wb.get("entries") or []}
        en = {e["path"]: e for e in wn.get("entries") or []}
        for f in sorted(set(eb) | set(en)):
            if f not in eb:
                events.append({"kind": "file_added", "worktree": p, "path": f, "after": en[f].get("xy")})
            elif f not in en:
                events.append({"kind": "file_cleared", "worktree": p, "path": f, "before": eb[f].get("xy")})
            elif (eb[f].get("xy"), eb[f].get("digest"), eb[f].get("orig")) != \
                    (en[f].get("xy"), en[f].get("digest"), en[f].get("orig")):
                events.append({"kind": "file_changed", "worktree": p, "path": f,
                               "before": eb[f].get("xy"), "after": en[f].get("xy")})
    viol, allowed = [], []
    for e in events:
        r = _rule_hit(rules, e["worktree"], e.get("path"))
        if r:
            allowed.append({**e, "why": r["why"]})
        else:
            viol.append(e)
    return viol, allowed


def in_case_dirs(rel, cases):
    return any(rel.startswith(f"{d}{c}/") for d in CASE_DIRS for c in cases)


def in_files(rel, files):
    return any(rel == f or rel.startswith(f.rstrip("/") + "/") for f in files)


def ledger_drift(wt, base):
    """묶음 트리의 원장 두 파일이 base 와 같은가. 원장은 오케스트레이터 단독이라 1·3단계 모두 위반이다.

    커밋한 것·안 한 것을 같이 본다(`git diff <base> --` 는 작업 트리를 base 와 댄다). git 이 실패하면 «같다» 로
    접지 않고 위반으로 낸다 — 대조를 못 한 것과 문제가 없는 것이 같은 색이면 검사가 꺼진 것이다."""
    lt = git(wt, "ls-tree", "--name-only", base, "--", *LEDGER_REL)
    if lt is None:
        return [{"kind": "ledger", "path": None, "detail": "원장 대조를 못 했다(git ls-tree 실패)"}]
    at_base = set(lt.splitlines())
    df = git(wt, "diff", "--name-only", base, "--", *LEDGER_REL) if at_base else ""
    if df is None:
        return [{"kind": "ledger", "path": None, "detail": "원장 대조를 못 했다(git diff 실패)"}]
    changed = set(df.splitlines())
    out = []
    for rel in LEDGER_REL:
        here = os.path.lexists(os.path.join(wt, rel))
        if rel in at_base:
            if rel in changed or not here:
                out.append({"kind": "ledger", "path": rel,
                            "detail": "원장이 지워졌다" if not here else "원장이 base 와 다르다"})
        elif here:
            out.append({"kind": "ledger", "path": rel, "detail": "base 에 없던 원장이 생겼다"})
    return out


def inside_diagnose(wt, base, head, cases):
    """1단계 — ①HEAD == base ②status 는 이 묶음 케이스 폴더 안에만 ③원장은 base 그대로."""
    viol, info = [], []
    if head != base:
        commits = (git(wt, "log", "--format=%h %s", "-n", "10", f"{base}..HEAD") or "").splitlines()
        files = [f for f in (git_raw(wt, "diff", "--name-only", "--no-renames", "-z", base, "HEAD") or b"")
                 .decode("utf-8", "replace").split("\0") if f]
        viol.append({"kind": "head_not_base", "path": None, "detail":
                     f"HEAD {head[:9]} 가 base {base[:9]} 와 다르다 — 1단계에서 커밋했다"
                     + (f" · 커밋 {len(commits)}개({'; '.join(commits[:3])})" if commits else "")
                     + (f" · 바뀐 파일 {', '.join(files[:20])}" if files else "")})
    ents = status_entries(wt)
    if ents is None:
        viol.append({"kind": "status_unreadable", "path": None, "detail": "git status 를 못 읽었다"})
        ents = []
    for xy, p, orig in ents:
        for q in (p, orig):
            if q and q not in LEDGER_REL and not in_case_dirs(q, cases):
                viol.append({"kind": "outside_diag_dirs", "path": q, "detail": f"진단 산출물 자리 밖이 바뀌었다({xy.strip() or xy})"})
    viol += ledger_drift(wt, base)
    return viol, [], info


def inside_fix(wt, base, head, cases, files):
    """3단계 — ①HEAD 가 base 의 후손 ②커밋 안 한 변경은 케이스 폴더 안에만(커밋은 워커가 한다) ③원장은 base 그대로
    ④커밋한 범위가 선스캔 files ∪ test/ ∪ 케이스 폴더 밖이면 경고(실패 아님 — 선스캔을 고치라는 신호)."""
    viol, warn, info = [], [], []
    if git_rc(wt, "merge-base", "--is-ancestor", base, head) != 0:
        viol.append({"kind": "not_descendant", "path": None,
                     "detail": f"HEAD {head[:9]} 가 base {base[:9]} 의 후손이 아니다 — 브랜치가 엉뚱한 곳에 서 있다"})
    ents = status_entries(wt)
    if ents is None:
        viol.append({"kind": "status_unreadable", "path": None, "detail": "git status 를 못 읽었다"})
        ents = []
    for xy, p, orig in ents:
        for q in (p, orig):
            if not q or q in LEDGER_REL:
                continue
            if in_case_dirs(q, cases):
                info.append(f"케이스 폴더의 미커밋 파일은 허용한다: {q}")
            else:
                viol.append({"kind": "uncommitted", "path": q,
                             "detail": f"커밋하지 않은 변경이 남았다({xy.strip() or xy}) — 커밋은 워커가 한다"})
    viol += ledger_drift(wt, base)
    if files is None:
        info.append("선스캔 목록(--files·--plan)이 없어 커밋 범위 대조를 건너뛴다")
    else:
        raw = git_raw(wt, "diff", "--name-only", "--no-renames", "-z", base, head)
        if raw is None:
            warn.append({"kind": "outside_plan", "path": "(모름)", "detail": "커밋 범위(git diff base..HEAD)를 못 읽었다 — 손으로 본다"})
        changed = [f for f in (raw or b"").decode("utf-8", "replace").split("\0") if f]
        for f in changed:
            if f in LEDGER_REL or in_files(f, files) or f.startswith("test/") or in_case_dirs(f, cases):
                continue
            warn.append({"kind": "outside_plan", "path": f,
                         "detail": "선스캔 밖 파일을 커밋했다 — 실패는 아니다. 선스캔(그 묶음 files)을 고치라는 신호다"})
    return viol, warn, info


def _registry_rows():
    """소유 장부(worktree_registry.py — QA_BATCH_REGISTRY_DIR 또는 ~/.cache/qa-batch) → (항목 목록, 문제)."""
    try:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import worktree_registry as wreg
    except ImportError as exc:
        return None, f"장부 모듈을 못 읽었다: {exc}"
    try:
        data = wreg._read(wreg.registry_path())
    except SystemExit as exc:
        return None, str(exc)
    return data.get("worktrees") or [], None


def registry_base(wt):
    """장부의 base(`origin/dev@<sha>` — setup_worktree.sh 가 적는다) → (sha 또는 None, 문제)."""
    rows, prob = _registry_rows()
    if rows is None:
        return None, prob
    for e in rows:
        if real(e.get("path") or "") == real(wt):
            b = str(e.get("base") or "")
            sha = b.rsplit("@", 1)[1] if "@" in b else ""
            return (sha, None) if _SHA40.match(sha) else (None, f"장부의 base 에 sha 가 없다: {b!r}")
    return None, "장부에 이 워크트리가 없다(setup_worktree.sh 로 만들지 않았다)"


def registry_siblings(session, wt):
    """장부에서 같은 세션(= 같은 회차)이 만든, 이 묶음 말고 다른 워크트리."""
    rows, _ = _registry_rows()
    return [real(e["path"]) for e in rows or [] if session and e.get("session") == session
            and isinstance(e.get("path"), str) and real(e["path"]) != real(wt)]


def ledger_cases(ledger, branch):
    """원장에서 이 브랜치에 걸린 케이스 id(0b 의 set-branch 가 남긴다) → (목록 또는 None, 문제)."""
    try:
        with open(ledger, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, f"원장을 못 읽었다: {ledger} ({exc})"
    cases = data.get("cases") if isinstance(data, dict) else data
    if not isinstance(cases, list):
        return None, f"원장 꼴이 아니다: {ledger}"
    return [c["id"] for c in cases if isinstance(c, dict) and c.get("branch") == branch
            and isinstance(c.get("id"), str)], None


def plan_batch(plan_path, branch):
    try:
        with open(plan_path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise usage(f"--plan 을 못 읽었다: {plan_path} ({exc})", "plan_batches.py 가 낸 배치 계획 JSON 경로를 준다")
    for b in (data or {}).get("batches") or []:
        if isinstance(b, dict) and b.get("branch") == branch:
            return b
    raise usage(f"배치 계획에 {branch} 묶음이 없다: {plan_path}", "그 묶음 브랜치가 든 계획을 주거나 --cases·--files 를 직접 준다")


def _split_list(v):
    return [x.strip() for x in (v or "").split(",") if x.strip()]


def _check_worktree_arg(w, orch):
    """묶음 워크트리 인자 → (realpath, HEAD, 브랜치). env.sh 의 wt() 와 같은 규칙에 오케스트레이터 트리 거부를 더한다."""
    hint = "묶음 워크트리 절대경로를 준다 — 셸 상태는 Bash 호출 사이에 안 남아 $WT 가 비어 올 수 있다(경위 H1)"
    if not w:
        raise usage("--worktree 가 비었다", hint)
    if not os.path.isabs(w):
        raise usage(f"--worktree 가 절대경로가 아니다: {w}", hint)
    if not os.path.isdir(w):
        raise usage(f"--worktree 디렉토리가 없다: {w}", hint)
    ident = git(w, "rev-parse", "--show-toplevel", "HEAD", "--abbrev-ref", "HEAD")    # git 한 번에 셋
    parts = ident.splitlines() if ident else []
    if len(parts) != 3:
        top = git(w, "rev-parse", "--show-toplevel")
        raise usage(f"--worktree 가 커밋이 있는 워크트리 맨 위가 아니다: {w} (git 맨 위 = {top!r})", hint)
    top, head, branch = parts
    if real(top) != real(w):
        raise usage(f"--worktree 가 워크트리 맨 위가 아니다: {w} (git 맨 위 = {top!r})", hint)
    if orch and real(w) == real(orch):
        raise usage(f"--worktree 가 오케스트레이터 트리다: {w}", "묶음 워크트리를 준다 — 오케스트레이터 트리를 검사하면 가드가 꺼진다")
    return real(w), head, branch


def _fmt_event(e):
    k, p = e["kind"], e.get("path")
    wt = e.get("worktree")
    where = f"{wt} — " if wt else ""
    if k == "head_moved":
        return f"{where}HEAD 이동 {str(e.get('before'))[:9]} → {str(e.get('after'))[:9]}"
    if k == "worktree_added":
        return f"{where}워크트리가 새로 생겼다({e.get('after')})"
    if k == "worktree_removed":
        return f"{where}워크트리가 사라졌다({e.get('before')})"
    if k == "worktree_status":
        return f"{where}워크트리 상태가 바뀌었다({e.get('before')} → {e.get('after')})"
    if k == "file_added":
        return f"{where}새로 바뀐 파일 {p} ({e.get('after')})"
    if k == "file_changed":
        return f"{where}또 바뀐 파일 {p} ({e.get('before')} → {e.get('after')}, 내용 지문 다름)"
    if k == "file_cleared":
        return f"{where}바뀌어 있던 파일이 깨끗해졌다 {p} ({e.get('before')} → 커밋이나 되돌림)"
    return f"{where}{(p + ' — ') if p else ''}{e.get('detail', k)}"


def audit_snapshot(a):
    if not a.repo or not os.path.isabs(a.repo):
        raise usage(f"--repo 는 레포(아무 워크트리) 절대경로다: {a.repo!r}", "qab orca_batch.py audit snapshot --repo \"$ORCH\" --out <json>")
    if not a.out or not os.path.isabs(a.out):
        raise usage(f"--out 은 절대경로다: {a.out!r}", "env.sh 의 outside_snapshot <묶음WT> 가 자리를 정해 준다")
    if a.for_worktree is not None and (not a.for_worktree or not os.path.isabs(a.for_worktree)):
        raise usage(f"--for-worktree 는 묶음 워크트리 절대경로다: {a.for_worktree!r}")
    top = git(a.repo, "rev-parse", "--show-toplevel")
    if not top:
        raise usage(f"--repo 가 git 워크트리가 아니다: {a.repo}")
    snap = take_snapshot(top, a.orch or top, a.for_worktree)
    probs = snapshot_problems(snap) if snap else ["워크트리 목록을 못 얻었다"]
    if probs:
        raise CmdError("bad_snapshot", f"스냅샷을 못 찍었다 — {probs[0]}", "git -C <레포> worktree list 로 본다")
    write_atomic(a.out, json.dumps(snap, ensure_ascii=False, indent=1) + "\n")
    n = len(snap["worktrees"])
    if a.json:
        print(json.dumps({"ok": True, "out": a.out, "worktrees": n}, ensure_ascii=False))
    else:
        print(f"✓ 바깥 스냅샷 워크트리 {n}개(묶음 트리 포함 · 원장 대조는 check 가 한다) — {a.out}")
    return 0


def audit_check(a):
    # ── 인자부터 다 본다(2) — 스냅샷을 읽기 전에
    for p in a.allow or []:
        if not p or not os.path.isabs(p):
            raise usage(f"--allow 는 절대경로다: {p!r}", "허용할 트리나 파일의 절대경로를 준다(예: 같은 회차의 다른 묶음 워크트리)")
    before = None
    if a.before is not None:
        if not a.before or not os.path.isabs(a.before):
            raise usage(f"--before 는 스냅샷 JSON 절대경로다: {a.before!r}")
    orch = a.orch or None
    W0 = a.worktree
    if a.before and os.path.isfile(a.before):
        try:
            with open(a.before, encoding="utf-8") as fh:
                before = json.load(fh)
        except (OSError, ValueError):
            before = "깨짐"
        if isinstance(before, dict) and not orch:
            orch = before.get("orch")
    if not orch:
        orch = git(os.getcwd(), "rev-parse", "--show-toplevel")
    if not orch:
        raise usage("오케스트레이터 트리를 모른다(지금 셸이 git 트리 밖이다)", "--orch \"$ORCH\" 를 준다")
    orch = real(orch)
    W, head, branch = _check_worktree_arg(W0, orch)
    batch = plan_batch(a.plan, branch) if a.plan else None
    # base — 직접 준 값 > 장부
    if a.base_sha:
        base = git(W, "rev-parse", "--verify", "--quiet", f"{a.base_sha}^{{commit}}")
        if not base:
            raise usage(f"base {a.base_sha} 를 이 워크트리에서 못 찾았다: {W}", "setup_worktree.sh 가 찍은 «base … = <sha>» 줄의 sha 를 준다")
    else:
        base, why = registry_base(W)
        if not base:
            raise usage(f"base 를 모른다 — {why}", f"--base-sha <sha> 를 직접 준다(장부: python3 {os.path.join(HERE, 'worktree_registry.py')} get --path {W})")
        if not git(W, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}"):
            raise usage(f"장부의 base {base[:12]} 를 이 워크트리에서 못 찾았다: {W}", "--base-sha 를 직접 준다")
    ledger = a.ledger or os.environ.get("QA_BATCH_LEDGER") or os.path.join(orch or "", LEDGER_REL[0])
    # 케이스 — 직접 준 값 > 배치 계획 > 원장(branch)
    if a.cases is not None:
        cases = _split_list(a.cases)
        if not cases:
            raise usage("--cases 가 비었다 — 진단 자리가 0개면 모든 산출물이 위반이 된다", "--cases <id,…> 를 준다")
    elif batch is not None:
        cases = [c for c in batch.get("cases") or [] if isinstance(c, str)]
    else:
        cases, why = ledger_cases(ledger, branch)
        if cases is None:
            raise usage(why, "--ledger <원장> 이나 --cases <id,…> 를 준다")
        if not cases:
            raise usage(f"원장에 {branch} 에 걸린 케이스가 없다: {ledger}",
                        f"0b 의 set-branch 를 먼저 한다(qc --file \"$LEDGER\" set-branch <case> --branch {branch}) — 아니면 --cases 를 준다")
    bad = [c for c in cases if not _CASE_ID.match(c)]
    if bad:
        raise usage(f"케이스 id 꼴이 아니다: {', '.join(bad)}", "원장의 케이스 id 를 쉼표로 준다")
    files = _split_list(a.files) if a.files is not None else (
        [f for f in batch.get("files") or [] if isinstance(f, str)] if batch is not None else None)

    # ── 스냅샷(1) — 비었거나 깨졌거나 짝이 안 맞으면 «밖이 그대로다» 를 증명하지 못한다
    if a.before is not None:
        if before is None:
            raise CmdError("bad_snapshot", f"스냅샷이 없다: {a.before}",
                           f"3단계 시작 **전에** outside_snapshot {W} 를 불렀어야 한다 — 이번 묶음은 사람에게 올린다")
        probs = snapshot_problems(before) if isinstance(before, dict) else ["스냅샷 JSON 이 깨졌다"]
        if probs:
            raise CmdError("bad_snapshot", f"스냅샷을 대조에 못 쓴다 — {probs[0]}: {a.before}",
                           "스냅샷을 다시 찍을 수는 없다(그 사이의 변화가 지워진다) — 사람에게 올린다")
        fw = before.get("for_worktree")
        if fw and real(fw) != W:
            raise CmdError("bad_snapshot", f"이 스냅샷은 다른 묶음({fw})의 것이다 — 짝이 안 맞는다(경위 G38)",
                           f"같은 묶음 워크트리 경로로 찍은 스냅샷을 준다(outside_snapshot {W})")

    viol, warn, info = [], [], []
    if a.stage == "diagnose":
        v, w_, i_ = inside_diagnose(W, base, head, cases)
    else:
        v, w_, i_ = inside_fix(W, base, head, cases, files)
    viol += [{**x, "worktree": W, "where": "inside"} for x in v]
    warn += [{**x, "worktree": W} for x in w_]
    info += i_
    allowed, compared = [], None
    if isinstance(before, dict):
        now = take_snapshot(before.get("repo") or orch, orch, W, skip=W)
        if now is None or snapshot_problems(now):
            raise CmdError("bad_snapshot", f"지금 워크트리 목록을 못 얻었다(레포 {before.get('repo')}) — 대조를 못 한다",
                           "git -C <레포> worktree list 로 본다")
        rules = [{"scope": "path", "path": real(os.path.join(orch, rel)), "why": "오케스트레이터 원장"} for rel in LEDGER_REL]
        if ledger:
            rules += [{"scope": "path", "path": real(ledger), "why": "회차 원장(--ledger)"},
                      {"scope": "path", "path": real(os.path.join(os.path.dirname(ledger), "cases-status.md")),
                       "why": "회차 원장 요약"}]
        rules += [{"scope": "tree", "path": real(p), "why": f"--allow {p}"} for p in a.allow or []
                  if real(p) in {w["path"] for w in before["worktrees"]} | {w["path"] for w in now["worktrees"]}]
        rules += [{"scope": "path", "path": real(p), "why": f"--allow {p}"} for p in a.allow or []]
        if a.session:
            rules += [{"scope": "tree", "path": s, "why": f"같은 회차 묶음(장부 session={a.session})"}
                      for s in registry_siblings(a.session, W)]
        ov, allowed = compare_outside(before, now, W, rules)
        viol += [{**x, "where": "outside"} for x in ov]
        compared = len(now["worktrees"]) - 1

    label = STAGE_LABEL[a.stage]
    hint = ""
    if viol:
        if a.stage == "diagnose":
            hint = (f"이 묶음은 1단계를 다시 한다 — 그 변경을 3단계 산출로 인정하지 않는다(사람 결정을 건너뛴 수정). "
                    f"무엇이 바뀌었나: git -C {W} status --short · git -C {W} log --oneline {base[:12]}..HEAD")
        else:
            hint = ("고치기 전에 사람에게 올린다. 바깥 위반이면 그 트리 주인(다른 세션)의 작업인지 먼저 본다 — 같은 회차의 다른 "
                    "묶음 트리면 --session <회차> 나 --allow <그 트리> 로 다시 본다. 커밋 안 한 변경이면 워커에게 커밋을 맡긴다")
        if any(x["kind"] == "ledger" for x in viol):
            hint += (f" · 원장은 오케스트레이터 단독이다 — 무엇이 바뀌었나: git -C {W} diff {base[:12]} -- "
                     f"{' '.join(LEDGER_REL)}")
    report = {"ok": not viol, "code": "violation" if viol else "ok",
              "message": (f"{label} 사후 검사 위반 {len(viol)}건 — {W}" if viol else f"{label} 사후 검사 통과 — {W}"),
              "hint": hint, "stage": a.stage, "worktree": W, "branch": branch, "base_sha": base, "head": head,
              "cases": cases, "files": files, "violations": viol, "warnings": warn, "allowed": allowed, "info": info,
              "outside": {"compared": compared}}
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 1 if viol else 0
    if viol:
        eprint(f"⛔ [audit] {report['message']}")
        for x in viol:
            if x.get("where") == "outside":
                eprint(f"   · 바깥: {_fmt_event(x)}")
            else:
                eprint(f"   · 안: {(x['path'] + ' — ') if x.get('path') else ''}{x['detail']}")
        eprint(f"   다음: {hint}")
    for x in warn:
        eprint(f"⚠️ [audit] {x['path']} — {x['detail']}")
    for x in allowed:
        eprint(f"   (허용) {_fmt_event(x)} — {x['why']}")
    for s in info:
        eprint(f"   (참고) {s}")
    if not viol:
        print(f"✓ [audit] {report['message']} (base {base[:9]} · 케이스 {', '.join(cases)}"
              + (f" · 바깥 워크트리 {compared}개 대조" if compared is not None else " · 바깥 대조 없음(--before 없음)") + ")")
    return 1 if viol else 0


def cmd_audit(a):
    return audit_snapshot(a) if a.audit_cmd == "snapshot" else audit_check(a)


# ---------------------------------------------------------------- 저장 전 비밀 가리기
#   워커 transcript 는 영구 보관된다(~/.claude/projects · 회차 폴더 사본). 워커가 비밀 파일을 cat 하거나 dart-define 이
#   찍히면 그대로 남고, worker-read 로 오케스트레이터 문맥에 가져오면 거기에도 들어간다. 그래서 collect 는 «가린 본»
#   만 저장하고, 오케스트레이터는 그 본만 읽는다.
REDACTED = "<REDACTED>"
SECRET_MIN = 8                                   # dev.secrets.json 의 값 가운데 이보다 짧은 것은 낱말과 겹쳐 가리지 않는다
_FIGMA_PAT = re.compile(r"figd_[A-Za-z0-9_-]{8,}")
_JWT = re.compile(r"eyJ[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{4,}")


def secret_values(wt):
    """그 워크트리의 config/dev.secrets.json 에서 SECRET_MIN 자 이상인 문자열 값 → (긴 것부터, 출처 상태)."""
    p = os.path.join(wt, "config", "dev.secrets.json") if wt else None
    if not p or not os.path.isfile(p):
        return [], "absent"
    try:
        with open(p, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return [], "unreadable"
    vals = []

    def walk(o):
        if isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
        elif isinstance(o, str) and len(o) >= SECRET_MIN:
            vals.append(o)
    walk(data)
    return sorted(set(vals), key=len, reverse=True), "loaded"


def redact_text(s, values, counts):
    for v in values:
        n = s.count(v)
        if n:
            s = s.replace(v, REDACTED)
            counts["secrets_file"] += n
    s, n = _FIGMA_PAT.subn(REDACTED, s)
    counts["figma_token"] += n
    s, n = _JWT.subn(REDACTED, s)
    counts["jwt"] += n
    return s


def redact_obj(o, values, counts):
    """JSON 값 안의 문자열을 하나씩 가린다(직렬화한 글자에서 바꾸면 이스케이프가 달라 놓친다)."""
    if isinstance(o, str):
        return redact_text(o, values, counts)
    if isinstance(o, list):
        return [redact_obj(x, values, counts) for x in o]
    if isinstance(o, dict):
        return {k: redact_obj(v, values, counts) for k, v in o.items()}
    return o


def _new_counts():
    return {"secrets_file": 0, "figma_token": 0, "jwt": 0}


# ---------------------------------------------------------------- 회수·정산 — status · collect · release · settle
#   손으로 치던 worker-show·worker-read·worker-release 와 정산 확인을 결정적 명령으로 옮겼다(나누기 전 SKILL.md «Orca 수명» ·
#   지금 `references/worker-lifecycle.md`).
#   collect 는 저장한 파일의 경로·sha256 을 상태 파일에 남기고 짧은 요약만 낸다 — 오케스트레이터는 transcript 전문을
#   문맥에 읽지 않고 그 요약(결과 JSON 의 검증 판정 · 상태 줄)으로 다음 단계를 정한다.
COLLECT_DIR = "orca-collect"
READ_LIMIT = 400                 # SKILL.md 가 손으로 치던 `worker-read --limit 400` 과 같다
READ_PAGES_MAX = 200             # 쪽 상한 — 전사본 한 쪽은 50행이라(↓) 1만 행까지 읽는다. 3단계 워커 전사본(응답 600개 안팎 ·
                                 #   메시지는 그 몇 배)에 넉넉하다. 스트림 꼴 커서를 끝없이 따라가지 않게 상한과 커서 반복 검사는 남긴다
TRANSCRIPT_PAGE_MAX = 50         # Orca 1.4.224 의 동작: 전사본 한 쪽은 Math.min(floor(limit), 50)(값이 없으면 40).
                                 #   그래서 --limit 을 50 위로 올려도 전사본은 더 안 온다 — 쪽 수(--max-pages)를 올린다
TERMINAL_LIVE_MAX = 2000         # 같은 소스 MUo: 살아 있는 워커의 터미널 화면 버퍼 한 번 읽기의 줄 상한
RELEASE_OUTCOMES = ("released", "already_released", "retained", "release_pending", "release_unknown")
SETTLED_WORKER = ("succeeded", "failed", "cancelled")
SETTLED_DISPATCH = ("completed", "failed", "cancelled")
_STAGE_OF_SPEC = {"1": "diagnose", "3": "fix"}


def dispatch_stage(info):
    """dispatch 의 qa 단계(diagnose|fix) — 기록된 stage, 없으면 spec 파일의 «단계 : 1|3»."""
    if not isinstance(info, dict):
        return None
    if info.get("stage") in ("diagnose", "fix"):
        return info["stage"]
    sf = info.get("spec_file")
    if isinstance(sf, str) and os.path.isfile(sf):
        try:
            with open(sf, encoding="utf-8") as fh:
                m = re.match(r"\s*([0-9]+)", spec_fields(fh.read()).get("단계", ""))
            return _STAGE_OF_SPEC.get(m.group(1)) if m else None
        except (OSError, UnicodeDecodeError):
            return None
    return None


def list_says_settled(row):
    """worker-list 한 행이 «끝났다» 인가 — 워커 상태·dispatch 상태가 끝났거나, 터미널이 active 가 아니다."""
    if not isinstance(row, dict):
        return False
    return (row.get("workerState") in SETTLED_WORKER or row.get("dispatchStatus") in SETTLED_DISPATCH
            or (row.get("terminalState") not in (None, "", "active")))


def release_outcome(resp):
    """worker-release 응답의 결과 낱말. 어느 칸에 오는지 재지 못해 여러 자리를 차례로 본다(픽스처 주석)."""
    r = (resp or {}).get("result") if isinstance(resp, dict) else None
    if not isinstance(r, dict):
        return None
    cands = [r.get("release"), (r.get("release") or {}).get("state") if isinstance(r.get("release"), dict) else None,
             r.get("outcome"), r.get("releaseState"), (r.get("resource") or {}).get("releaseState"), r.get("state")]
    for v in cands:
        if isinstance(v, str) and v in RELEASE_OUTCOMES:
            return v
    return None


_ROW_LIST = {"transcript": "messages", "terminal": "tail"}     # 갈래 → 행 목록 칸


def page_info(resp):
    """worker-read 한 쪽 → {kind, rows, more, next, archive_complete, clipping, warnings}.

    실제 응답(orca 1.4.224)은 result.transcript = {messages[], nextCursor, limited, returnedMessageCount}
    이고 hasMore 칸이 없다. 예전 판은 hasMore 만 봐서 첫 쪽만 읽고 «끝» 으로 적었다. 그래서 «hasMore 가
    참» 이거나 «limited 가 참» 이면 다음 쪽이 있다(more=True)로 읽고, 커서는 nextCursor 다. terminal 갈래(tail[])도 같은
    규칙이다. 갈래 칸이 없으면 쪽 표지를 못 읽은 것(more=None)이고, 행은 result.messages 가 목록일 때만 센다.
    contentComplete=false·clipping 은 Orca 보관본이 오래된 메시지를 덜어 냈다는 뜻이다 — 우리가 더 읽을 수 없다."""
    r = resp.get("result") if isinstance(resp, dict) else None
    r = r if isinstance(r, dict) else {}
    kind = next((k for k in _ROW_LIST if isinstance(r.get(k), dict)), None)
    rows = more = nxt = None
    older_missing = truncated = False
    if kind == "transcript":
        h = r[kind]
        lst = h.get(_ROW_LIST[kind])
        rows = len(lst) if isinstance(lst, list) else None
        if h.get("hasMore") is True or h.get("limited") is True:
            more = True
        elif h.get("hasMore") is False or h.get("limited") is False:
            more = False
        cur = h.get("nextCursor")
        nxt = cur if isinstance(cur, str) and cur else None
    elif kind == "terminal":
        h = r[kind]
        lst = h.get(_ROW_LIST[kind])
        rows = len(lst) if isinstance(lst, list) else None
        truncated = h.get("truncated") is True
        if "limited" in h:
            # 살아 있는 워커의 화면 버퍼. 커서 없이 읽으면 «최근» 줄을 주고, limited=true 는
            #   그 앞부분이 빠졌다는 뜻이다. nextCursor 는 버퍼 끝(앞으로 생길 출력)이라 따라가도 앞부분은 안 나온다
            more = False
            older_missing = h.get("limited") is True
        else:
            # 해제된 워커의 터미널 보관본. 처음부터 읽고, 남은 줄이 있을 때만 nextCursor 를 준다(끝이면 null)
            cur = h.get("nextCursor")
            nxt = cur if isinstance(cur, str) and cur else None
            more = nxt is not None
    elif isinstance(r.get("messages"), list):
        rows = len(r["messages"])
    clip = [c for c in r.get("clipping") or [] if isinstance(c, str)] if isinstance(r.get("clipping"), list) else []
    warns = [w for w in r.get("warnings") or [] if isinstance(w, str)] if isinstance(r.get("warnings"), list) else []
    src, fb = r.get("source"), r.get("fallbackReason")
    return {"kind": kind, "rows": rows, "more": more, "next": nxt, "older_missing": older_missing,
            "source": src if isinstance(src, str) else None, "fallback": fb if isinstance(fb, str) else None,
            "archive_complete": r.get("contentComplete") is not False and not clip and not truncated,
            "clipping": clip, "warnings": warns}


_STOP_WHY = {"page_cap": "쪽 상한(--max-pages)에서 멈췄다 — 뒤가 더 있다",
             "cursor_repeat": "같은 커서가 되풀이됐다 — 다음 쪽을 못 받았다",
             "no_cursor": "다음 쪽이 있다(limited·hasMore)면서 nextCursor 가 없다",
             "empty_page": "다음 쪽이 있다면서 빈 쪽이 왔다"}


def transcript_verdict(infos, stopped, limit, errors=()):
    """읽은 쪽들 → 전사본 요약. complete 는 «우리가 끝까지 읽었다» 이고, Orca 보관본이 덜어 낸 것(archive_complete)과는
    따로 센다 — 앞의 것만 release 를 막는다(마지막 보고는 최근 메시지라 보관본에 남는다).

    stopped=read_failed 는 transcript·auto 둘 다 못 읽은 것이고, errors 가 그 사유다. 꽉 찬 쪽의 기준은 --limit 이 아니라
    min(--limit, 50) 이다 — Orca 가 전사본 한 쪽을 50행으로 자르므로 기본 --limit(400)으로는 안전망이 안 켜졌다."""
    why = []
    if stopped == "read_failed":
        why.append("worker-read 가 아무것도 못 줬다 — " + " · ".join(errors))
    if stopped in _STOP_WHY:
        why.append(_STOP_WHY[stopped])
    if not infos and stopped != "read_failed":
        why.append("한 쪽도 못 읽었다")
    if any(i["rows"] is None for i in infos):
        why.append("행 수를 셀 수 없는 쪽이 있다(transcript.messages · terminal.tail 이 목록이 아니다)")
    if any(i.get("older_missing") for i in infos):
        why.append(f"살아 있는 터미널 출력은 최근 줄만 왔다(limited — 앞부분이 빠졌다 · 한 번에 최대 {TERMINAL_LIVE_MAX}줄)")
    full = min(limit, TRANSCRIPT_PAGE_MAX)
    last = infos[-1] if infos else None
    if stopped == "no_marker" and last and last["rows"] is not None and last["rows"] >= full:
        why.append(f"쪽 표지(limited·nextCursor)를 못 읽었는데 한 쪽이 {full}행만큼 꽉 찼다(전사본 한 쪽은 Orca 가 50행으로 "
                   "자른다) — 뒤가 더 있을 수 있다")
    rows = None if any(i["rows"] is None for i in infos) else sum(i["rows"] for i in infos)
    fallbacks = [i["fallback"] for i in infos if i.get("fallback")]
    return {"pages": len(infos), "stopped": stopped, "rows": rows, "complete": not why, "why": why,
            "sources": list(dict.fromkeys(i["source"] for i in infos if i.get("source"))),
            "fallback_reason": fallbacks[0] if fallbacks else None,
            "older_missing": any(i.get("older_missing") for i in infos),
            "archive_complete": all(i["archive_complete"] for i in infos),
            "clipping": list(dict.fromkeys(c for i in infos for c in i["clipping"])),
            "warnings": list(dict.fromkeys(w for i in infos for w in i["warnings"]))}


def harvest_hint(run, dispatch, out=None, terminal_short=False):
    """전사본을 끝까지 못 읽었을 때 다음에 칠 명령 — 쪽 수(--max-pages)를 먼저, 그다음 사람이 사유를 적는 탈출구."""
    o = out or "<회차 폴더>"
    parts = [f"--max-pages 를 올려 다시 회수한다: qab orca_batch.py collect --run {run} --dispatch {dispatch} --out {o} "
             "--max-pages <더 큰 수> (전사본 한 쪽은 Orca 가 50행으로 자르므로 --limit 을 50 위로 올려도 소용없다)"]
    if terminal_short:
        parts.append(f"살아 있는 터미널 출력이면 --limit 을 올린다(한 번에 최대 {TERMINAL_LIVE_MAX}줄)")
    parts.append(f"그래도 못 읽으면 사람이 확인하고 사유를 적어 release 한다: qab orca_batch.py release --run {run} "
                 f"--dispatch {dispatch} --accept-incomplete --why '<사유>' (사유는 release 기록에 남는다)")
    return " · ".join(parts)


def _sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def _short_repr(x, n=80):
    s = repr(x)
    return s if len(s) <= n else s[:n] + "…"


def result_view(res):
    """결과 JSON 에서 collect 요약이 쓰는 칸만 자료형을 확인해 꺼낸다 → (view, 어긋난 칸 목록).

    `"blocking_decisions": 3` 같은 값에서 len() 이 TypeError 로 collect 를 죽였다. 파일은
    쓴 뒤라 상태 기록 없이 죽고, 다시 해도 같은 값에서 죽어 release 가 not_collected 로 막혔다. 그래서 요약은 이 view 만
    읽는다. 칸이 없는 것(None)은 여기서 탓하지 않는다 — 필수 칸은 검증기(worker_result.py)가 본다. 자료형이 틀린
    것만 어긋남으로 내고, 부르는 쪽은 그것을 schema_invalid 로 친다."""
    view = {"status": None, "next_action": None, "head_sha": None, "case_ids": None, "blocking": None, "commit_shas": []}
    if not isinstance(res, dict):
        return view, [f"결과 JSON 이 객체가 아니다({type(res).__name__})"]
    probs = []
    for k in ("status", "next_action", "head_sha"):
        x = res.get(k)
        if x is None or isinstance(x, str):
            view[k] = x
        else:
            probs.append(f"{k} 는 문자열이다: {_short_repr(x)}")
    ids = res.get("case_ids")
    if ids is not None:
        if isinstance(ids, list) and all(isinstance(i, str) for i in ids):
            view["case_ids"] = ids
        else:
            probs.append(f"case_ids 는 문자열 배열이다: {_short_repr(ids)}")
    bd = res.get("blocking_decisions")
    if bd is not None:
        if isinstance(bd, list):
            view["blocking"] = len(bd)
        else:
            probs.append(f"blocking_decisions 는 배열이다: {_short_repr(bd)}")
    cs = res.get("cases")
    if cs is not None:
        if not isinstance(cs, list):
            probs.append(f"cases 는 배열이다: {_short_repr(cs)}")
        else:
            for i, c in enumerate(cs):
                if not isinstance(c, dict):
                    probs.append(f"cases[{i}] 는 객체다: {_short_repr(c)}")
                elif c.get("commit_sha") is not None:
                    if isinstance(c["commit_sha"], str):
                        view["commit_shas"].append(c["commit_sha"])
                    else:
                        probs.append(f"cases[{i}].commit_sha 는 문자열이다: {_short_repr(c['commit_sha'])}")
    return view, probs


def _promised_commits(stage, wt, base, head, view):
    """«약속한 커밋이 다 있나» → (True|False|None, 사유). None 은 «모른다» 다(settled 를 참으로 못 만든다).
    view 는 result_view 가 자료형을 확인한 것이다(결과 JSON 원문을 직접 읽지 않는다)."""
    if not wt or not head:
        return None, "워크트리 HEAD 를 못 읽어 커밋을 못 본다"
    if stage == "diagnose":
        if not base:
            return None, "base 를 몰라 1단계 HEAD 를 못 맞춘다"
        return (head == base), ("" if head == base else f"1단계인데 HEAD {head[:9]} 가 base {base[:9]} 와 다르다")
    if stage != "fix":
        return None, "단계를 몰라 커밋 약속을 못 본다"
    promised = [(view or {}).get("head_sha"), *((view or {}).get("commit_shas") or [])]
    promised = [p for p in promised if isinstance(p, str) and re.match(r"^[0-9a-f]{7,40}$", p)]
    if not promised:
        return None, "약속한 커밋을 모른다(결과 JSON 이 없거나 head_sha·commit_sha 가 없다) — git log 로 본다"
    for p in promised:
        if git_rc(wt, "merge-base", "--is-ancestor", p, head) != 0:
            return False, f"약속한 커밋 {p[:9]} 이 워크트리 HEAD({head[:9]})에 없다"
    return True, ""


def _dispatch_of_message(m):
    return _payload(m).get("dispatchId")


def _incomplete_hint(run, dispatch, out, rec):
    """끝까지 못 읽은 회수 기록 → 다음에 칠 명령(collect 요약과 release 거부가 같은 말을 한다)."""
    if (rec or {}).get("read_failed"):
        o = out or "<회차 폴더>"
        return (f"잠시 뒤 다시 회수한다(transcript·auto 둘 다 못 읽었다): qab orca_batch.py collect --run {run} --dispatch "
                f"{dispatch} --out {o} · 그래도 못 읽으면 사람이 확인하고 사유를 적어 release 한다: qab orca_batch.py release "
                f"--run {run} --dispatch {dispatch} --accept-incomplete --why '<사유>' (사유는 release 기록에 남는다)")
    return harvest_hint(run, dispatch, out, terminal_short=bool((rec or {}).get("older_missing")))


def _orca_error_text(resp, out="", err=""):
    """orca 실패 응답 → «code message» 한 줄(응답이 없으면 출력 꼬리)."""
    e = resp.get("error") if isinstance(resp, dict) else None
    if isinstance(e, dict) and (e.get("code") or e.get("message")):
        return f"{e.get('code') or ''} {e.get('message') or ''}".strip()[:300]
    return (out or err or "")[-300:].strip()


def _read_worker_output(a, source):
    """worker-read 를 그 source 로 쪽마다 끝까지 → (쪽 목록, 쪽 판정 목록, 멈춘 까닭, 오류 또는 None).

    멈추는 차례가 계약이다. 빈 쪽 검사가 커서 반복 검사보다 먼저다 — 실제 끝 모양은 «마지막 빈 쪽이 앞 쪽과 같은 커서
    문자열을 돌려준다»(커서는 위치로 만든다)라서, 차례가 바뀌면 끝까지 읽고도 cursor_repeat 로 «못 읽음» 이 된다."""
    pages, infos, cursor, used = [], [], None, set()
    for _ in range(a.max_pages):
        args = ["worker-read", "--dispatch", a.dispatch, "--source", source, "--limit", str(a.limit)]
        if cursor:
            args += ["--cursor", cursor]
        try:
            rc, page, out, err = orca(args)
        except OrcaError as exc:
            return pages, infos, None, f"{source}: {exc}"
        if not isinstance(page, dict) or page.get("ok") is not True:
            return pages, infos, None, f"{source}: {_orca_error_text(page, out, err) or f'rc={rc}'}"
        pi = page_info(page)
        pages.append(page)
        infos.append(pi)
        if pi["rows"] == 0 and len(infos) > 1:    # 앞 쪽의 커서로 더 달라고 했는데 빈 쪽 — 더 읽을 것이 없다
            return pages, infos, "end", None      #   (마지막 쪽에도 limited·같은 커서를 주는 꼴이어도 끝을 알아본다)
        if pi["more"] is not True:
            return pages, infos, ("end" if pi["more"] is False else "no_marker"), None
        if pi["rows"] == 0:
            return pages, infos, "empty_page", None
        if not pi["next"]:
            return pages, infos, "no_cursor", None
        if pi["next"] in used:
            return pages, infos, "cursor_repeat", None
        used.add(pi["next"])
        cursor = pi["next"]
    return pages, infos, "page_cap", None


def cmd_collect(a):
    if id_problem("run", a.run):
        raise CmdError("bad_id", f"--run: {id_problem('run', a.run)}", "run-create 가 낸 run_… 을 준다")
    if id_problem("dispatch", a.dispatch):
        raise CmdError("bad_id", f"--dispatch: {id_problem('dispatch', a.dispatch)}",
                       f"qab orca_batch.py status --run {a.run} 로 이 Run 의 dispatch id(ctx_…)를 본다")
    if not a.out or not os.path.isabs(a.out):
        raise usage(f"--out 은 회차 폴더 절대경로다: {a.out!r}", "회차 폴더(spec 을 쓴 자리) 절대경로를 준다")
    if a.limit < 1 or a.max_pages < 1:
        raise usage(f"--limit·--max-pages 는 1 이상이다: {a.limit}·{a.max_pages}")
    st, base = edit_state(a.run)
    info = (st.get("dispatches") or {}).get(a.dispatch)
    rows = list_workers(a.run)
    row = next((w for w in rows if w.get("dispatchId") == a.dispatch), None)
    if info is None and row is None:
        raise CmdError("not_in_run", f"{a.dispatch} 는 Run {a.run} 의 워커가 아니다(상태 파일에도 worker-list 에도 없다)",
                       f"qab orca_batch.py status --run {a.run}")
    wt = (info or {}).get("worktree") or (worktree_of(row) if row else None)
    if wt and (real(a.out) == real(wt) or real(a.out).startswith(real(wt).rstrip("/") + "/")):
        raise usage(f"회수 자리가 묶음 워크트리 안이다: {a.out}", "워크트리를 정리하면 증거가 같이 사라진다 — 회차 폴더를 준다")
    stage = a.stage or dispatch_stage(info)
    kind = (info or {}).get("kind") or "qa"
    values, src = secret_values(wt)
    counts = _new_counts()
    # ① worker-show — 판정에는 안 쓰는 참고 자료라, 실패해도 사유만 남기고 회수를 이어 간다(실패로 끝내면 또 막힌다)
    try:
        rc, show, out, err = orca(["worker-show", "--dispatch", a.dispatch])
        show_error = None if isinstance(show, dict) and show.get("ok") is True else (
            f"worker-show 실패(rc={rc}): {_orca_error_text(show, out, err)}")
    except OrcaError as exc:
        show, show_error = None, f"worker-show 실패: {exc}"
    if show_error:
        show = {"ok": False, "collect_note": show_error, "response": show}
    # ② worker-read — transcript 로 끝까지 읽고, 못 얻으면(transcript_required 등) auto 로 처음부터 한 번 더 읽는다.
    #   Orca 1.4.224 의 동작: transcript 는 세션이 없거나 전사본이 없거나 보관본이 터미널 출력뿐이면 transcript_required 를
    #   던지고, auto 는 같은 자리에서 터미널 출력으로 넘어간다(옛 손 절차의 기본 source 가 auto 였다)
    read_errors = []
    pages, infos, stopped, e1 = _read_worker_output(a, "transcript")
    source_requested = "transcript"
    if e1:
        read_errors.append(e1)
        pages, infos, stopped, e2 = _read_worker_output(a, "auto")
        source_requested = "auto"
        if e2:
            read_errors.append(e2)
            pages, infos, stopped = [], [], "read_failed"
    tverdict = transcript_verdict(infos, stopped, a.limit, read_errors)
    tverdict.update({"source": source_requested, "transcript_error": e1})
    # ③ worker_done(inbox + wait 가 적은 것)
    dones, inbox_ok = [], True
    try:
        rc, ib, out, err = orca(["inbox", "--limit", "200"])
        if isinstance(ib, dict) and ib.get("ok") is True:
            for m in (ib.get("result") or {}).get("messages") or []:
                if (m.get("to_handle") == f"run:{a.run}" and m.get("type") == "worker_done"
                        and _dispatch_of_message(m) == a.dispatch and m.get("id") not in {x.get("id") for x in dones}):
                    dones.append(m)
        else:
            inbox_ok = False
    except OrcaError:
        inbox_ok = False
    seen_ids = {x.get("id") for x in dones}
    for rec in (st.get("done") or {}).get(a.dispatch) or []:       # wait 가 먼저 받아 둔 것(본문은 inbox 쪽에만 있다)
        if rec.get("id") not in seen_ids:
            dones.append({"id": rec.get("id"), "type": "worker_done", "created_at": rec.get("at"), "via": "wait"})
            seen_ids.add(rec.get("id"))

    # ④ 결과 JSON — 있으면 검증기(worker_result.py validate)를 부른다
    head = git(wt, "rev-parse", "HEAD") if wt and os.path.isdir(wt) else None
    rbase, _ = registry_base(wt) if wt else (None, None)
    res_obj, res_ok, res_raw, res_path = None, False, None, None
    validation, vrc, vout = "not_applicable", None, None
    if kind == "qa" and stage in ("diagnose", "fix") and wt:
        res_path = os.path.join(wt, "build", "qa-batch", f"result-{stage}.json")
        if os.path.isfile(res_path):
            with open(res_path, "rb") as fh:
                res_raw = fh.read()
            try:
                res_obj, res_ok = json.loads(res_raw.decode("utf-8")), True
            except (UnicodeDecodeError, ValueError):
                res_obj, res_ok = None, False
            validation = "pending"
        else:
            validation = "no_result"
    # 요약은 자료형을 확인한 view 만 읽는다(어긋나면 schema_invalid — 검증기 판정과 따로 센다)
    rview, rprobs = result_view(res_obj) if res_ok else (result_view(None)[0], [])
    if res_raw is not None and not res_ok:
        rprobs = ["결과 JSON 을 못 읽었다(UTF-8 JSON 이 아니다)"]

    # ⑤ 저장 — 회차 폴더/orca-collect/<dispatch>/<번호>/ (덮지 않는다 · 번호가 오른다)
    prior = (st.get("collected") or {}).get(a.dispatch) or []
    seq = len(prior) + 1
    root = os.path.join(a.out, COLLECT_DIR, a.dispatch)
    while os.path.exists(os.path.join(root, f"{seq:02d}")):
        seq += 1
    cdir = os.path.join(root, f"{seq:02d}")
    os.makedirs(cdir)
    files = {}

    def put(name, obj=None, raw=None):
        data = raw if raw is not None else (json.dumps(obj, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
        p = os.path.join(cdir, name)
        write_atomic(p, data)
        files[name] = {"path": p, "sha256": _sha256_bytes(data), "bytes": len(data)}

    put("worker-show.json", redact_obj(show, values, counts))
    put("transcript.json", {"dispatch": a.dispatch, "source": source_requested, "sources": tverdict["sources"],
                            "transcript_error": e1, "read_errors": read_errors, "stopped": stopped,
                            "complete": tverdict["complete"], "why": tverdict["why"],
                            "pages": redact_obj(pages, values, counts)})
    put("worker-done.json", redact_obj(dones, values, counts))
    if res_raw is not None:
        rc0 = _new_counts()
        red = redact_obj(res_obj, values, rc0) if res_ok else redact_text(res_raw.decode("utf-8", "replace"), values, rc0)
        if sum(rc0.values()) == 0:
            put(f"result-{stage}.json", raw=res_raw)                    # 가릴 것이 없으면 바이트 그대로
        else:
            put(f"result-{stage}.json", red if res_ok else None, raw=None if res_ok else red.encode("utf-8"))
        for k, v in rc0.items():
            counts[k] += v
        vpath = os.environ.get("QA_BATCH_WORKER_RESULT") or os.path.join(HERE, "worker_result.py")
        if not os.path.isfile(vpath):
            validation = "unavailable"
        else:
            vdir = os.path.join(cdir, "validated")
            os.makedirs(vdir, exist_ok=True)
            argv = [sys.executable, vpath, "validate", "--result", res_path, "--worktree", wt, "--stage", stage,
                    "--out", vdir, "--json"]
            if rbase:
                argv += ["--base-sha", rbase]
            if a.pack:
                argv += ["--pack", a.pack]
            vstdout, vstderr = "", ""
            try:
                p = subprocess.run(argv, capture_output=True, text=True, timeout=120)
                vrc, vstdout, vstderr = p.returncode, p.stdout or "", p.stderr or ""
                validation = {0: "passed", 1: "rejected", 2: "usage_error"}.get(p.returncode, "error")
            except (OSError, subprocess.SubprocessError) as exc:
                vrc, vstderr, validation = None, str(exc), "error"
            try:
                vobj = json.loads(vstdout) if vstdout.strip() else None
            except ValueError:
                vobj = None
            vout = vstdout + (("\n" + vstderr) if vstderr else "")
            put("result-validation.json", redact_obj({"rc": vrc, "verdict": validation,
                                                      "output": vobj if vobj is not None else vout,
                                                      "stderr": vstderr if vobj is not None else None}, values, counts))
            if not os.listdir(vdir):
                os.rmdir(vdir)
    validator_verdict = validation
    if rprobs:                       # 검증기가 없거나 통과시켰어도 자료형이 틀린 결과는 받지 않는다
        validation = "rejected"

    # ⑥ 판정 — settled 는 worker_done ∧ worker-list 끝남 ∧ 약속한 커밋이 다 있음
    snap = worker_snapshot(row) if row else "(worker-list 에 없다)"
    by_list = list_says_settled(row)
    reasons = []
    if not dones:
        reasons.append("worker_done 이 아직 없다" + ("" if inbox_ok else "(inbox 를 못 읽었다)")
                       + " — G40: 커밋과 worker-list 로 판단한다")
    if not by_list:
        reasons.append(f"worker-list 가 아직 안 끝났다고 한다({snap})")
    ok_commits, why = _promised_commits(stage, wt, rbase, head, rview)
    if ok_commits is not True:
        reasons.append(why)
    summary = {"schema": "qa-batch-collect/1", "run": a.run, "dispatch": a.dispatch, "seq": seq, "collected_at": now_iso(),
               "stage": stage, "kind": kind, "branch": (info or {}).get("branch"), "worktree": wt, "head": head,
               "base_sha": rbase,
               "worker": {"state": snap, "settled_by_list": by_list},
               "worker_done": {"count": len(dones), "ids": [x.get("id") for x in dones], "duplicate": len(dones) > 1},
               "worker_show_error": show_error,
               "transcript": tverdict,
               "redactions": {**counts, "secrets_source": src},
               "result": {"path": res_path if res_raw is not None else None,
                          "source_sha256": _sha256_bytes(res_raw) if res_raw is not None else None,
                          "validation": validation, "validator_verdict": validator_verdict, "validator_rc": vrc,
                          "type_problems": rprobs,
                          "status": rview["status"], "next_action": rview["next_action"],
                          "case_ids": rview["case_ids"], "blocking": rview["blocking"]},
               "settled": not reasons, "settled_reasons": reasons, "files": files}
    sbytes = (json.dumps(summary, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    spath = os.path.join(cdir, "collect.json")
    write_atomic(spath, sbytes)
    rec = {"seq": seq, "dir": cdir, "at": summary["collected_at"], "stage": stage, "worker_settled": by_list,
           "settled": summary["settled"], "validation": validation,
           "transcript_complete": tverdict["complete"], "transcript_why": tverdict["why"], "type_problems": rprobs,
           "transcript_source": source_requested, "transcript_sources": tverdict["sources"],
           "older_missing": tverdict["older_missing"], "read_failed": stopped == "read_failed",
           "summary": {"path": spath, "sha256": _sha256_bytes(sbytes)},
           "files": {k: {"path": v["path"], "sha256": v["sha256"]} for k, v in files.items()}}
    st.setdefault("collected", {}).setdefault(a.dispatch, []).append(rec)
    drecs = st.setdefault("done", {}).setdefault(a.dispatch, [])       # inbox 에서 찾은 worker_done 도 dispatch 별로 남긴다
    for m in dones:
        if m.get("id") and m.get("id") not in {r.get("id") for r in drecs}:
            drecs.append({"id": m.get("id"), "at": m.get("created_at"), "outcome": _payload(m).get("outcome")})
    save_state(a.run, st, base)

    nxt = (f"qab orca_batch.py release --run {a.run} --dispatch {a.dispatch}" if by_list else
           "워커가 끝나면(worker-list 가 succeeded·failed) collect 를 다시 한다 — release 는 그 뒤다")
    rejected = validation in ("rejected", "usage_error", "error")
    if rejected:
        nxt = ("결과 JSON 이 계약과 다르다 — release 하기 전에 정한다(워커에게 고치게 하려면 release 하지 않고 reply). "
               + (f"자료형이 틀린 칸: {'; '.join(rprobs[:3])}" if rprobs else
                  f"사유: {files.get('result-validation.json', {}).get('path')}"))
    problems = []                              # (code, message) — 앞의 것이 --json 의 code 다
    if not tverdict["complete"]:
        problems.append(("transcript_incomplete", f"전사본을 끝까지 못 읽었다: {'; '.join(tverdict['why'])}"))
        nxt = _incomplete_hint(a.run, a.dispatch, a.out, rec) + " — 그 전에는 release 가 막힌다"
    if rejected:
        problems.append(("schema_invalid", f"결과 JSON 검증이 {validation} 이다"
                         + (f"(자료형이 틀린 칸 {len(rprobs)}개)" if rprobs else "")))
    if a.json:
        out = {"ok": not problems, **({"code": problems[0][0], "message": " · ".join(m for _, m in problems),
                                       "hint": nxt} if problems else {"hint": nxt}), **summary,
               "summary_path": spath, "summary_sha256": rec["summary"]["sha256"]}
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 1 if problems else 0
    r = summary["result"]
    t = tverdict
    print(f"{'⛔' if problems else '✓'} [collect] {a.dispatch} #{seq:02d} · {summary['branch']} · 단계 {stage}")
    print(f"  전사본: {t['pages']}쪽 · {t['rows'] if t['rows'] is not None else '?'}행 · "
          + ("끝까지 읽음" if t["complete"] else "⛔ 끝까지 못 읽음 — " + "; ".join(t["why"]))
          + f" · source {source_requested}" + (f"({', '.join(t['sources'])})" if t["sources"] else "")
          + (f" — transcript 는 못 읽었다: {e1}" if e1 else ""))
    if show_error:
        print(f"  ⚠️ {show_error} — 참고 자료라 회수는 이어 갔다")
    if not t["archive_complete"]:
        print(f"  ⚠️ Orca 보관본이 오래된 메시지를 덜어 냈다(clipping {', '.join(t['clipping']) or '?'}) — 우리가 더 읽을 수 "
              "없다. 막지는 않는다(마지막 보고는 최근 메시지라 보관본에 남는다)")
    print(f"  워커: {snap}({'끝남' if by_list else '아직'}) · worker_done {len(dones)}건"
          + (" (중복)" if len(dones) > 1 else "") + f" · settled={'예' if summary['settled'] else '아니오 — ' + '; '.join(reasons)}")
    print(f"  결과: {validation}" + (f" · status={r['status']} · next_action={r['next_action']} · "
                                    f"케이스 {len(r['case_ids'] or [])} · 차단 {r['blocking']}" if isinstance(res_obj, dict) else ""))
    if rprobs:
        print(f"  ⛔ 결과 JSON 칸의 자료형이 틀렸다: {'; '.join(rprobs[:3])}" + (f" 외 {len(rprobs) - 3}개" if len(rprobs) > 3 else ""))
    src_label = {"loaded": "읽음", "absent": "없음", "unreadable": "못 읽음"}.get(src, src)
    print(f"  가림: {sum(counts.values())}건(dev.secrets 값 {counts['secrets_file']} · figd_ {counts['figma_token']} · "
          f"JWT {counts['jwt']} — 그 트리의 config/dev.secrets.json {src_label})")
    print(f"  저장: {spath} (sha256 {rec['summary']['sha256'][:12]})")
    print(f"  다음: {nxt}")
    return 1 if problems else 0


def cmd_release(a):
    if id_problem("run", a.run) or id_problem("dispatch", a.dispatch):
        raise CmdError("bad_id", id_problem("run", a.run) or id_problem("dispatch", a.dispatch),
                       f"qab orca_batch.py status --run <run_…> 로 dispatch id 를 본다")
    # 탈출구 — 전사본을 끝까지 못 읽은 회수로 release 하는 유일한 길이다. 사유는 사람이 적고 release 기록에 남는다
    why_text = (a.why or "").strip()
    if a.accept_incomplete and not why_text:
        raise usage("탈출구 --accept-incomplete 에는 사람이 확인하고 적은 사유(--why '<사유>')가 있어야 한다 — 사유는 release "
                    "기록에 남는다", f"qab orca_batch.py release --run {a.run} --dispatch {a.dispatch} --accept-incomplete "
                                    "--why '<무엇을 확인했고 왜 이대로 정리하나>'")
    if a.why is not None and not a.accept_incomplete:
        raise usage("--why 는 탈출구 --accept-incomplete 와 같이 쓴다", "전사본을 끝까지 읽었으면 --why 없이 release 한다")
    st, base = edit_state(a.run)
    recs = (st.get("collected") or {}).get(a.dispatch) or []
    hint_collect = f"qab orca_batch.py collect --run {a.run} --dispatch {a.dispatch} --out <회차 폴더>"
    if not recs:
        raise CmdError("not_collected", f"{a.dispatch} 는 아직 collect 전이다 — release 하면 터미널이 닫혀 최종 보고를 "
                                        "다시 못 본다(경위 S-harvest)",
                       hint_collect + " (못 읽어도 시도 기록이 남아야 탈출구 --accept-incomplete 를 쓸 수 있다)")
    last = recs[-1]
    if not last.get("worker_settled"):
        raise CmdError("not_collected", f"{a.dispatch} 의 마지막 collect(#{last.get('seq')})는 워커가 끝나기 전이었다 — "
                                        "최종 보고가 빠졌을 수 있다", "워커가 끝난 뒤 " + hint_collect)
    accepted = None
    if last.get("transcript_complete") is not True:      # 기록이 없는 옛 회수도 «끝까지 읽었다» 로 치지 않는다
        why = "; ".join(last.get("transcript_why") or []) or "전사본을 끝까지 읽었는지 기록이 없다"
        if not a.accept_incomplete:
            raise CmdError("not_collected", f"{a.dispatch} 의 마지막 collect(#{last.get('seq')})는 전사본을 끝까지 못 읽었다 — "
                                            f"끝에 있는 최종 보고가 빠졌을 수 있다(경위 S-harvest): {why}",
                           _incomplete_hint(a.run, a.dispatch, None, last))
        accepted = {"why": why_text, "at": now_iso(), "seq": last.get("seq"), "transcript_why": last.get("transcript_why")}
        eprint(f"⚠️ [orca_batch] {a.dispatch}: 전사본을 끝까지 못 읽은 채 사람 사유로 release 한다 — {why_text} "
               f"(회수 #{last.get('seq')}: {why})")
    if last.get("validation") in ("rejected", "usage_error", "error"):
        eprint(f"⚠️ [orca_batch] {a.dispatch} 의 결과 JSON 검증이 {last.get('validation')} 였다 — release 하면 그 워커에게 "
               "다시 쓰게 할 수 없다")
    rc, resp, out, err = orca(["worker-release", "--dispatch", a.dispatch])
    outcome = release_outcome(resp)
    if outcome:
        st.setdefault("released", {}).setdefault(a.dispatch, []).append(
            {"at": now_iso(), "outcome": outcome, "rc": rc, **({"accepted_incomplete": accepted} if accepted else {})})
        save_state(a.run, st, base)
    if outcome == "release_unknown":
        raise CmdError("release_unknown", f"{a.dispatch} 의 release 결과를 Orca 도 모른다(release_unknown)",
                       f"orca orchestration worker-show --dispatch {a.dispatch} --json 으로 보고 사람에게 올린다 — "
                       "release 는 멱등이라 잠시 뒤 다시 불러도 된다")
    if rc != 0 or not isinstance(resp, dict) or resp.get("ok") is not True:
        raise CmdError("orca_failed", f"worker-release 실패(rc={rc}): {(out or err or '')[-300:]}",
                       f"orca orchestration worker-show --dispatch {a.dispatch} --json 으로 본다")
    if not outcome:
        eprint(f"⚠️ [orca_batch] release 응답에서 결과 낱말({'·'.join(RELEASE_OUTCOMES)})을 못 읽었다 — 응답 꼴이 바뀌었을 수 있다")
        st.setdefault("released", {}).setdefault(a.dispatch, []).append(
            {"at": now_iso(), "outcome": "ok_unknown", "rc": rc, **({"accepted_incomplete": accepted} if accepted else {})})
        save_state(a.run, st, base)
        outcome = "ok_unknown"
    if a.json:
        print(json.dumps({"ok": True, "dispatch": a.dispatch, "outcome": outcome}, ensure_ascii=False))
    else:
        print(f"{a.dispatch} {outcome}")
    return 0


def _run_view(run):
    """(상태 파일, worker-list 행) — 둘 다 비면 not_in_run(대상 0건은 정산이 아니다)."""
    st = load_state(run) or {}
    rows = list_workers(run)
    if not (st.get("dispatches") or {}) and not rows:
        raise CmdError("not_in_run", f"Run {run} 에 워커가 하나도 없다(상태 파일도 worker-list 도 비었다)",
                       "run id 를 다시 본다 — run-create 가 낸 run_… 이 맞나. 대상 0건은 정산 통과가 아니다")
    return st, rows


def cmd_status(a):
    if id_problem("run", a.run):
        raise CmdError("bad_id", f"--run: {id_problem('run', a.run)}", "run-create 가 낸 run_… 을 준다")
    st, rows = _run_view(a.run)
    disp = st.get("dispatches") or {}
    byid = {w.get("dispatchId"): w for w in rows}
    out = []
    for d in list(disp) + [d for d in byid if d not in disp]:
        info, w = disp.get(d) or {}, byid.get(d)
        col = ((st.get("collected") or {}).get(d) or [None])[-1]
        rel = ((st.get("released") or {}).get(d) or [None])[-1]
        hb = (st.get("heartbeats") or {}).get(d) or {}
        wt = info.get("worktree") or (worktree_of(w) if w else None)
        head = git(wt, "rev-parse", "--short=9", "HEAD") if wt and os.path.isdir(wt) else None
        out.append({"dispatch": d, "branch": info.get("branch"), "stage": dispatch_stage(info), "role": info.get("role"),
                    "kind": info.get("kind"), "tracked": d in disp,
                    "worker": worker_snapshot(w) if w else None, "terminalState": (w or {}).get("terminalState"),
                    "last_heartbeat": hb.get("at"), "head": head,
                    "worker_done": len((st.get("done") or {}).get(d) or []),
                    "collected": None if not col else {"seq": col.get("seq"), "settled": col.get("settled"),
                                                       "validation": col.get("validation"),
                                                       "summary": (col.get("summary") or {}).get("path")},
                    "released": (rel or {}).get("outcome")})
    if a.json:
        print(json.dumps({"ok": True, "run": a.run, "dispatches": out}, ensure_ascii=False, indent=1))
        return 0
    print(f"[orca_batch status] {a.run} — dispatch {len(out)}개(상태 파일 {len(disp)} · worker-list {len(rows)})")
    for r in out:
        c = r["collected"]
        print(f"  {r['dispatch']}  {r['branch'] or '?'}  단계 {r['stage'] or '?'}  {r['worker'] or '(worker-list 에 없다)'}"
              f"  HEAD {r['head'] or '?'}  worker_done {r['worker_done']}"
              f"  수집 {('#%02d %s' % (c['seq'], c['validation'])) if c else '없음'}  release {r['released'] or '없음'}"
              + ("" if r["tracked"] else "  ⚠️ 이 스크립트로 띄우지 않았다"))
    return 0


def cmd_settle(a):
    if id_problem("run", a.run):
        raise CmdError("bad_id", f"--run: {id_problem('run', a.run)}", "run-create 가 낸 run_… 을 준다")
    st, rows = _run_view(a.run)
    disp = st.get("dispatches") or {}
    collected = st.get("collected") or {}
    counts, problems, notes = {}, [], []
    hints = {"active": "아직 돈다 — wait 로 끝나기를 기다린다",
             "reclaimable": "collect → release 를 한다",
             "release_pending": "release 가 진행 중이다 — 잠시 뒤 settle 을 다시 부른다",
             "release_unknown": "worker-show 로 보고 사람에게 올린다"}
    for w in rows:
        ts = w.get("terminalState") or "?"
        d = w.get("dispatchId")
        counts.setdefault(ts, []).append(d)
        if ts in hints:
            problems.append({"dispatch": d, "terminalState": ts, "why": f"{ts} — {hints[ts]}"})
        elif ts == "retained":
            notes.append(f"{d} retained — 사람이 남긴 예외다(worker-retain). 정산은 막지 않는다")
    for d in disp:
        if not collected.get(d):
            problems.append({"dispatch": d, "terminalState": (next((w for w in rows if w.get("dispatchId") == d), {}) or {})
                             .get("terminalState"), "why": "collect 하지 않았다 — 보고문을 회수하지 않은 채 회차를 닫는다"
                                                           f"(qab orca_batch.py collect --run {a.run} --dispatch {d} --out <회차 폴더>)"})
    listed = {w.get("dispatchId") for w in rows}
    for d in disp:
        if d not in listed:
            notes.append(f"{d} 는 상태 파일에만 있다(worker-list 에 없다)")
    for d in listed - set(disp):
        notes.append(f"{d} 는 이 스크립트로 띄우지 않은 워커다(상태 파일에 없다)")
    copies = [rec.get("dir") for recs in collected.values() for rec in recs or []]
    ok = not problems
    if a.json:
        print(json.dumps({"ok": ok, **({} if ok else {"code": "unsettled", "message": f"정산이 안 끝났다 — {len(problems)}건",
                                                      "hint": "각 항목의 why 를 따른다"}),
                          "run": a.run, "counts": {k: len(v) for k, v in counts.items()}, "problems": problems,
                          "notes": notes, "collected_copies": copies}, ensure_ascii=False, indent=1))
        return 0 if ok else 1
    print(f"[orca_batch settle] {a.run} — " + " · ".join(f"{k} {len(v)}" for k, v in sorted(counts.items())))
    for p in problems:
        eprint(f"⛔ {p['dispatch']}: {p['why']}")
    for n in notes:
        print(f"  (참고) {n}")
    if copies:
        print(f"  회차 폴더의 transcript 사본 {len(copies)}벌 — 지울지는 사람이 정한다(자동으로 지우지 않는다)")
    print("✓ 정산 끝 — 회차를 닫아도 된다" if ok else f"⛔ 정산이 안 끝났다 — {len(problems)}건")
    return 0 if ok else 1


# ---------------------------------------------------------------- 자기검증
FAKE_ORCA = r'''#!@PY@
import json, os, subprocess, sys
scen_p, log_p = os.environ["FAKE_ORCA_SCENARIO"], os.environ["FAKE_ORCA_LOG"]
args = sys.argv[1:]
with open(log_p, "a", encoding="utf-8") as fh:
    fh.write(json.dumps(args, ensure_ascii=False) + "\n")
verb = args[1] if len(args) > 1 and args[0] == "orchestration" else "?"
if verb == "check" and "--ack" in args:
    verb = "check-ack"
with open(scen_p, encoding="utf-8") as fh:
    sc = json.load(fh)
q = sc.get(verb) or []
if not q:
    sys.stderr.write("fake orca: 준비된 응답이 없다: " + verb + "\n")
    sys.exit(9)
item = q.pop(0) if len(q) > 1 else q[0]      # 마지막 응답은 계속 되풀이한다
with open(scen_p, "w", encoding="utf-8") as fh:
    json.dump(sc, fh, ensure_ascii=False)
# «그 사이 다른 프로세스가 상태 파일을 썼다» 를 만드는 자리 — 응답을 내기 전에 그 명령을 돌린다
if item.get("side"):
    subprocess.run(item["side"], check=False)
out = item.get("stdout", "")
# 영수증 픽스처의 worktree 효과는 예시 경로(/repo/example-app)로 박혀 있다 — 모형 트리 경로로 바꿔 낸다
wt = os.environ.get("FAKE_ORCA_WORKTREE")
if wt and verb == "worker-start":
    out = out.replace("::/repo/example-app", "::" + wt)
sys.stdout.write(out)
sys.stderr.write(item.get("stderr", ""))
sys.exit(item.get("rc", 0))
'''


def fixture(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as fh:
        return fh.read()


def _read_skill_file(*rel):
    try:
        with open(os.path.join(HERE, "..", *rel), encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return None


# 본문의 경위 표지 — 괄호 안에서 «(… 경위 G36 · S-inbox)» 꼴로 쓴다. 머리말의 «경위 G36» 같은 설명은 괄호
#   밖이라 여기에 안 걸린다.
# ⚠️ 이 꼴은 규칙 줄에만 쓴다. 머리말·안내문에 «(경위 G44)» 꼴로 쓰면 그 규칙 줄의 표지가 빠져도 그 안내문이 참조로
#    세어져 아래 커버리지(④)가 초록이 된다(변이로 실증된다). 안내문에는 «항목 G44» 처럼 쓴다.
_TAG_REF = re.compile(r"[(·]\s*경위 ([^)\n]+)\)")
_TAG = re.compile(r"^(?:G\d+|H\d+|M\d+|D\d+|run [A-Z]|S-[A-Za-z0-9-]+)$")
INCIDENTS_POINTER = "references/incidents.md"
# 라우터와 references 를 합친 표지 참조 수의 하한(나누기 전 SKILL.md 한 파일의 수 51 에서 시작했다). 표지 꼴이 바뀌어
#   검사가 대상을 못 찾으면 초록이 되지 않게 아래로 못 내려간다.
MIN_TAG_REFS = 51


def skill_docs():
    """규칙 문서 → [(스킬 폴더 기준 상대경로, 본문)]. 라우터(SKILL.md)가 맨 앞이고 references/*.md 가 뒤따른다.
    경위 문서(incidents.md)는 뺀다. 못 읽은 문서의 본문은 None 이다.

    SKILL.md 를 라우터와 단계별 references 로 나눈 뒤에도 표지 검사와 spec 본보기 검사가 같은 범위를 보게 한다 —
    한 파일만 보면 references 로 옮긴 표지와 본보기가 «없다» 로 읽힌다."""
    docs = [("SKILL.md", _read_skill_file("SKILL.md"))]
    try:
        names = sorted(os.listdir(os.path.join(HERE, "..", "references")))
    except OSError:
        names = []
    for n in names:
        rel = f"references/{n}"
        if n.endswith(".md") and rel != INCIDENTS_POINTER:
            docs.append((rel, _read_skill_file("references", n)))
    return docs


def incident_tag_refs(skill_text):
    """본문의 경위 표지 → [(줄 번호, 표지)]."""
    refs = []
    for i, line in enumerate((skill_text or "").splitlines(), 1):
        for m in _TAG_REF.finditer(line):
            refs.extend((i, t.strip()) for t in m.group(1).split("·"))
    return refs


def incident_headings(incidents_text):
    """incidents.md 의 항목 이름(`### G36 · …` · `### H1·M11 · …` · `### D1(날짜) · …`)."""
    tags = set()
    for line in (incidents_text or "").splitlines():
        if line.startswith("### "):
            head = re.sub(r"\(.*?\)", "", line[4:].split(" · ")[0])
            tags.update(t.strip() for t in head.split("·") if t.strip())
    return tags


def incident_tag_problems(docs, incidents_text, min_refs=MIN_TAG_REFS, coverage=True):
    """문서만 읽는 쪽이 경위를 찾을 수 있나. docs 는 본문 하나(문자열)이거나 [(이름, 본문)] 목록(라우터 + references)이다.

    ① 표지가 전부 incidents.md 의 항목이다.
    ② 표지를 쓰는 문서마다 첫 표지보다 앞에서 그 문서를 가리킨다(표지가 많아도 본문에
       그 문서 이름이 한 번도 없으면 찾을 수 없다). references 문서 하나만 읽는 쪽도 경위를 찾아야 한다.
    ③ 합친 표지 수가 하한 이상이다.
    ④ coverage 면 incidents.md 의 항목이 전부 어느 문서에선가 표지로 불린다. 문서를 옮기다 규칙 문단이 통째로
       빠지면 그 규칙의 경위만 남아 고아가 된다 — 그 자리를 잡는다."""
    if docs is None or isinstance(docs, str):
        docs = [("SKILL.md", docs or "")]
    probs = []
    heads = incident_headings(incidents_text)
    total, used = 0, set()
    for name, text in docs:
        if text is None:
            probs.append(f"{name} 를 못 읽었다")
            continue
        refs = incident_tag_refs(text)
        total += len(refs)
        if not refs:
            continue
        lines = text.splitlines()
        pointer = next((i for i, ln in enumerate(lines, 1) if INCIDENTS_POINTER in ln), None)
        first = min(i for i, _ in refs)
        if pointer is None or pointer > first:
            probs.append(f"{name}: 첫 경위 표지보다 앞에서 {INCIDENTS_POINTER} 를 가리키지 않는다 — 그 문서만 읽는 쪽이 "
                         f"경위를 못 찾는다")
        for i, t in refs:
            if not _TAG.match(t):
                probs.append(f"{name} L{i}: 경위 표지 꼴이 아니다: {t!r}")
            elif t not in heads:
                probs.append(f"{name} L{i}: 경위 {t} 가 {INCIDENTS_POINTER} 의 항목에 없다")
            else:
                used.add(t)
    if total < min_refs:
        probs.append(f"본문의 경위 표지가 {total}개뿐이다 — 최소 {min_refs}개(표지 꼴이 바뀌어 대상을 놓쳤을 수 있다)")
    if coverage:
        for t in sorted(heads - used):
            probs.append(f"{INCIDENTS_POINTER} 의 항목 {t} 를 부르는 표지 참조가 없다 — 그 규칙 문단이 빠졌을 수 있다")
    return probs


def skill_spec_templates(docs=None):
    """문서가 보여 주는 spec 본보기(```text 블록 중 «워크트리 :» 와 «단계 :» 가 든 것) → [(문서, 블록)]."""
    out = []
    for name, text in (skill_docs() if docs is None else docs):
        for block in re.findall(r"```text\n(.*?)```", text or "", re.S):
            if re.search(r"^\s*워크트리\s*:", block, re.M) and re.search(r"^\s*단계\s*:", block, re.M):
                out.append((name, block))
    return out


def skill_spec_template(docs=None):
    """라우터와 references 를 통틀어 spec 본보기가 정확히 하나면 그 블록, 없거나 둘 이상이면 None.

    ⚠️ 문서의 본보기와 래퍼의 검사가 갈리면, 문서대로 쓴 spec 이 거부되거나 거부돼야 할 것이 통과한다.
       그래서 자기검증이 본보기를 문서에서 **직접** 읽는다 — 못 찾으면 그것도 실패다. 본보기가 두 문서에 따로
       있으면 한쪽만 고쳐져 갈리기 쉬워서 그것도 실패로 본다."""
    found = skill_spec_templates(docs)
    return found[0][1] if len(found) == 1 else None


def selftest():
    fails, ran = [], [0]

    def check(name, cond):
        ran[0] += 1
        if not cond:
            fails.append(name)
            print(f"   ✗ {name}")

    # ── 순수 판정: 접두
    check("run_ 접두를 받는다", id_problem("run", "run_000000000101") is None)
    check("ctx_ 접두를 받는다", id_problem("dispatch", "ctx_000000000101") is None)
    check("요청 UUID 를 run id 로 받았다(G36)",
          id_problem("run", "00000000-0000-4000-8000-000000000125") is not None)
    check("  그때 «요청 UUID» 라고 짚는다",
          "UUID" in (id_problem("run", "00000000-0000-4000-8000-000000000125") or ""))
    check("dispatch 자리에 run id 를 받았다", id_problem("dispatch", "run_000000000101") is not None)
    check("run 자리에 dispatch id 를 받았다", id_problem("run", "ctx_000000000101") is not None)
    check("빈 값을 받았다", id_problem("run", "") is not None and id_problem("run", None) is not None)
    check("따옴표가 묻은 값을 받았다", id_problem("run", '"run_000000000101"') is not None)
    check("접두만 있고 몸통이 없는 값을 받았다", id_problem("run", "run_") is not None)

    # ── 순수 판정: run-create 응답(실제 모양 = result.run.id)
    rc_fix = json.loads(fixture("run_create.json"))
    check("실제 run-create 응답에서 run id 를 못 꺼냈다", extract_run_id(rc_fix) == ("run_000000000101", None))
    alt = {"ok": True, "result": {"runId": "run_aaaa1111"}}
    check("result.runId 꼴도 받는다", extract_run_id(alt) == ("run_aaaa1111", None))
    only_top = {"id": "00000000-0000-4000-8000-000000000115", "ok": True, "result": {"run": {}}}
    check("⚠️ run id 가 없는데 최상위 id(UUID)로 대신했다", extract_run_id(only_top)[0] is None)
    bad_prefix = {"ok": True, "result": {"run": {"id": "00000000-0000-4000-8000-000000000115"}}}
    check("result.run.id 에 UUID 가 와도 접두를 다시 본다", extract_run_id(bad_prefix)[0] is None)
    check("ok:false 응답에서 run id 를 꺼냈다",
          extract_run_id({"ok": False, "result": {"run": {"id": "run_aaaa1111"}}})[0] is None)

    # ── 순수 판정: worker-start 응답
    ws_ok = json.loads(fixture("worker_start_ready.json"))
    d, p = check_worker_start(ws_ok, "run_000000000101", "claude-opus-5-5", "xhigh")
    check("실제 worker-start 응답이 통과하지 못했다", d == "ctx_000000000101" and p == [])
    d, p = check_worker_start(ws_ok, "run_000000000103", "claude-opus-5-5", "xhigh")
    check("다른 Run 의 영수증을 받아들였다", p != [])
    d, p = check_worker_start(ws_ok, "run_000000000101", "claude-opus-5-5", "max")
    check("실제로 뜬 effort 가 요청과 다른데 통과했다", p != [] and d == "ctx_000000000101")
    ws_fail = json.loads(fixture("worker_start_failed.json"))
    d, p = check_worker_start(ws_fail, "run_000000000101", "claude-opus-5-5", "xhigh")
    check("실패 영수증(ok:false · state=failed)을 받아들였다", len(p) >= 2)
    check("  실패해도 접두가 맞는 dispatch id 는 돌려준다(worker-show 용)", d == "ctx_00000000aaaa")
    no_ctx = json.loads(fixture("worker_start_ready.json"))
    no_ctx["result"]["dispatchId"] = no_ctx["id"]
    d, p = check_worker_start(no_ctx, "run_000000000101", "claude-opus-5-5", "xhigh")
    check("dispatch 자리에 UUID 가 온 영수증을 받아들였다", d is None and p != [])

    # ── 순수 판정: spec 머리
    good = ("너는 묶음 담당이다.\n\n워크트리 : /abs/wt          ← **필수.** 안내\n묶음     : fix/qa-demo\n"
            "케이스   : 260101-a-2, 260101-b-2\n단계     : 1(진단만 — 코드를 고치지 않는다)   ※ 3단계면 여기를 3 으로\n"
            "기기     : ABCD-1234 · 이 순번에만 쓴다\n")
    f = spec_fields(good)
    check("spec 머리 다섯 줄을 못 읽었다", f.get("워크트리") == "/abs/wt" and f.get("단계", "").startswith("1("))
    check("멀쩡한 spec 을 거부했다", spec_problems(f, "fix/qa-demo") == [])
    tmpl = good.replace("/abs/wt", "<절대경로>").replace("260101-a-2, 260101-b-2", "<case id 목록>")
    check("자리표시자가 남은 spec 을 받았다", len(spec_problems(spec_fields(tmpl), "fix/qa-demo")) >= 2)
    check("«워크트리» 줄이 빠진 spec 을 받았다(worker 는 --worktree 를 못 본다)",
          spec_problems(spec_fields(good.replace("워크트리 : /abs/wt", "")), "fix/qa-demo") != [])
    check("«단계» 줄이 빠진 spec 을 받았다",
          spec_problems(spec_fields(good.replace("단계     :", "단 계:")), "fix/qa-demo") != [])
    check("묶음과 --branch 가 다른 spec 을 받았다", spec_problems(f, "fix/qa-other") != [])
    check("상대경로 워크트리를 받았다",
          spec_problems(spec_fields(good.replace("/abs/wt", "wt/rel")), "fix/qa-demo") != [])

    # ── 순수 판정: 개발 회차 spec 머리(--kind dev)
    dev = ("너는 개발 일괄 진행의 묶음 담당이다.\n\n워크트리 : /abs/wt\n묶음     : B0\n브랜치   : feat/demo\n"
           "트랙     : sample/demo\n단계     : P1(계획 — 배치 모드)\n")
    fd = spec_fields(dev)
    check("멀쩡한 개발 spec 을 거부했다", spec_problems(fd, "feat/demo", "dev") == [])
    check("개발 spec 을 QA 규칙(기본값)으로 받았다 — 케이스 줄이 없는데", spec_problems(fd, "feat/demo") != [])
    check("«트랙» 줄이 빠진 개발 spec 을 받았다",
          spec_problems(spec_fields(dev.replace("트랙     : sample/demo\n", "")), "feat/demo", "dev") != [])
    check("단계 P10 을 P1 으로 받았다",
          spec_problems(spec_fields(dev.replace("P1(계획", "P10(계획")), "feat/demo", "dev") != [])
    check("워커 몫이 아닌 단계(P3)를 받았다",
          spec_problems(spec_fields(dev.replace("P1(계획", "P3(계획")), "feat/demo", "dev") != [])
    check("«묶음» 줄에 브랜치를 쓴 개발 spec 을 받았다",
          spec_problems(spec_fields(dev.replace("묶음     : B0", "묶음     : feat/demo")), "feat/demo", "dev") != [])
    check("«브랜치» 줄과 --branch 가 다른 개발 spec 을 받았다", spec_problems(fd, "feat/other", "dev") != [])
    check("자리표시자가 남은 개발 spec 을 받았다",
          spec_problems(spec_fields(dev.replace("sample/demo", "<트랙 id>")), "feat/demo", "dev") != [])

    # ── 문서 계약: 라우터·references 의 경위 표지 ↔ references/incidents.md
    #   SKILL.md 를 라우터와 references 로 나눈 뒤에도 같은 범위를 본다 — 표지가 references 로 옮겨 가도 합쳐서 센다.
    docs, inc = skill_docs(), _read_skill_file("references", "incidents.md")
    check("라우터·references·incidents.md 를 못 읽었다",
          inc is not None and docs[:1] and docs[0][0] == "SKILL.md" and all(t is not None for _, t in docs))
    check("라우터·references 의 경위 표지가 incidents.md 와 어긋났다(또는 그 문서를 안 가리키거나 고아 항목이 있다)",
          incident_tag_problems(docs, inc or "") == [])
    fake_inc = "### G36 · x\n### run C · y\n### H1·M11 · z\n### D1(격리 시험) · w\n"
    ok_doc = ("머리\n" + INCIDENTS_POINTER + " 를 본다\n본문(경위 G36 · run C)\n또(… · 경위 M11 · H1)\n"
              "그리고(경위 D1)\n")
    check("맞는 문서를 거부했다", incident_tag_problems(ok_doc, fake_inc, min_refs=3) == [])
    check("incidents.md 를 안 가리키는 본문을 받았다(양성 대조)",
          any("가리키지 않는다" in p for p in
              incident_tag_problems(ok_doc.replace(INCIDENTS_POINTER, "x"), fake_inc, min_refs=3)))
    check("가리키는 줄이 첫 표지보다 뒤인 본문을 받았다",
          any("가리키지 않는다" in p for p in
              incident_tag_problems("본문(경위 G36)\n" + INCIDENTS_POINTER + "\n", fake_inc, min_refs=1, coverage=False)))
    check("incidents.md 에 없는 표지를 받았다",
          any("항목에 없다" in p for p in incident_tag_problems(ok_doc.replace("G36", "G99"), fake_inc, min_refs=3)))
    check("표지를 하나도 못 찾았는데 초록이었다(대상 없음)",
          any("뿐이다" in p for p in incident_tag_problems(INCIDENTS_POINTER, fake_inc, min_refs=1)))
    check("incidents.md 항목 하나를 어느 문서도 안 가리키는데 받았다(커버리지)",
          any("표지 참조가 없다" in p for p in
              incident_tag_problems(ok_doc.replace("그리고(경위 D1)\n", ""), fake_inc, min_refs=3)))
    split = [("SKILL.md", "머리\n" + INCIDENTS_POINTER + " 를 본다\n본문(경위 G36 · run C)\n"),
             ("references/x.md", INCIDENTS_POINTER + " 를 본다\n또(… · 경위 M11 · H1)\n그리고(경위 D1)\n")]
    check("표지를 라우터와 references 로 나눈 맞는 문서를 거부했다", incident_tag_problems(split, fake_inc, min_refs=5) == [])
    check("references 문서가 incidents.md 를 안 가리키고 표지를 썼는데 받았다",
          any(p.startswith("references/x.md") and "가리키지 않는다" in p for p in
              incident_tag_problems([split[0], (split[1][0], split[1][1].replace(INCIDENTS_POINTER, "x"))],
                                    fake_inc, min_refs=5)))
    check("나눈 문서의 표지를 합쳐도 하한 아래인데 받았다",
          any("뿐이다" in p for p in incident_tag_problems(split, fake_inc, min_refs=6)))
    tmpl_doc = "```text\n워크트리 : <절대경로>\n단계     : 1\n```\n"
    check("spec 본보기가 하나인 문서에서 그 본보기를 못 찾았다",
          skill_spec_template([("SKILL.md", "x"), ("references/w.md", tmpl_doc)]) is not None)
    check("spec 본보기가 두 문서에 따로 있는데 하나로 골랐다(본보기가 갈린다)",
          skill_spec_template([("SKILL.md", tmpl_doc), ("references/w.md", tmpl_doc)]) is None)
    check("spec 본보기가 없는데 골랐다", skill_spec_template([("SKILL.md", "x")]) is None)

    # ── 순수 판정: keepalive 걷기(G36) — `check --wait` 가 섞어 내는 꼴 그대로
    q_txt = fixture("check_question.json")
    stream = ('{"_keepalive":true,"waitedMs":15000}\n{"_heartbeat":true,"waitedMs":30000}\n'
              + q_txt + '{"_keepalive":true,"waitedMs":45000}\n')
    naive = "".join(ln for ln in stream.splitlines(keepends=True) if "_keepalive" not in ln)
    try:
        json.loads(naive)
        naive_ok = True
    except ValueError:
        naive_ok = False
    # 양성 대조 — 픽스처가 정말로 «낱말 grep 이 JSON 을 깨는» 꼴인지 먼저 본다(아니면 아래 검사는 공허하다)
    check("픽스처가 낱말 grep 함정을 담고 있지 않다(양성 대조)", not naive_ok)
    clean, dropped = strip_keepalive(stream)
    check("keepalive 줄 셋을 다 못 걷었다(옛 별칭 _heartbeat 포함)", dropped == 3)
    try:
        cobj = json.loads(clean)
    except ValueError:
        cobj = None
    check("걷은 뒤 본문이 JSON 으로 안 읽힌다", isinstance(cobj, dict) and cobj.get("ok") is True)
    check("  메시지 본문의 `_keepalive` 낱말까지 지웠다",
          isinstance(cobj, dict) and "_keepalive" in cobj["result"]["messages"][1]["body"])
    check("keepalive 를 걷고 응답을 못 찾았다", (parse_orca_json(stream) or {}).get("id") == cobj.get("id")
          if isinstance(cobj, dict) else False)
    glued = '{"_keepalive":true,"ok":true} ' + json.dumps({"id": "r1", "ok": True, "result": {}}) + \
            ' {"_keepalive":true,"ok":true}'
    check("줄바꿈 없이 붙은 keepalive(ok 키 포함)를 응답으로 골랐다", (scan_response(glued) or {}).get("id") == "r1")
    check("응답이 없는 출력에서 무언가를 골랐다", parse_orca_json('{"_keepalive":true}\nwarning: x\n') is None)

    # ── 순수 판정: 배달 가르기 · inbox 거르기 · 간격 하한
    hb = json.loads(fixture("check_heartbeat.json"))["result"]["messages"]
    qm = json.loads(q_txt)["result"]["messages"]
    check("heartbeat 만 든 배달을 사건으로 봤다", classify_batch(hb, set()) == (True, [], []))
    hb_only, new, old = classify_batch(qm, set())
    check("질문이 든 배달에서 질문을 못 골랐다", (not hb_only) and [m["id"] for m in new] == ["msg_000000000103"])
    hb_only, new, old = classify_batch(qm, {"msg_000000000103"})
    check("이미 보고한 질문을 새 사건으로 봤다(재생 배달)", new == [] and [m["id"] for m in old] == ["msg_000000000103"])
    ib = json.loads(fixture("inbox.json"))["result"]["messages"]
    got = [m["id"] for m in inbox_events(ib, "run_000000000101", set())]
    check("inbox 에서 check 가 놓친 질문을 못 골랐다(read=1 이어도)", got == ["msg_000000000107"])
    check("  다른 Run · dispatch 앞 안내 · heartbeat 를 사건으로 골랐다", len(got) == 1)
    check("inbox 에서 이미 본 것을 또 골랐다", inbox_events(ib, "run_000000000101", {"msg_000000000107"}) == [])
    check("실제 회차에서 간격을 하한 아래로 내렸다", effective_interval(0, testing=False) == MIN_INTERVAL)
    check("하한 위 간격을 건드렸다", effective_interval(60, testing=False) == 60)
    check("시험에서 0 간격을 막았다", effective_interval(0, testing=True) == 0)
    wl = json.loads(fixture("worker_list.json"))["result"]["workers"]
    check("worktreeId 에서 워크트리 경로를 못 읽었다", worktree_of(wl[0]) == "/repo/example-app")
    moved = json.loads(json.dumps(wl[0]))
    moved.update({"workerState": "succeeded", "dispatchStatus": "completed", "terminalState": "reclaimable"})
    check("상태가 바뀐 행을 같은 것으로 봤다", worker_snapshot(moved) != worker_snapshot(wl[0]))

    # ── 실행 경로: 가짜 orca · 모형 레포
    sb = tempfile.mkdtemp(prefix="orca_batch_selftest_")
    saved_env = {k: os.environ.get(k) for k in TEST_KNOBS + ("FAKE_ORCA_SCENARIO", "FAKE_ORCA_LOG", "FAKE_ORCA_WORKTREE")}
    try:
        repo, wt = os.path.join(sb, "repo"), os.path.join(sb, "repo-qa-demo")
        os.makedirs(repo)

        def g(*a, cwd=repo):
            subprocess.run(["git", "-C", cwd, *a], capture_output=True)
        g("init", "-q", "-b", "dev")
        g("config", "user.email", "t@t")
        g("config", "user.name", "t")
        open(os.path.join(repo, "README.md"), "w").write("모형\n")
        g("add", "-A")
        g("commit", "-qm", "init")
        g("worktree", "add", "-q", "-b", "fix/qa-demo", wt)
        wt = real(wt)

        fake = os.path.join(sb, "orca")
        with open(fake, "w", encoding="utf-8") as fh:
            fh.write(FAKE_ORCA.replace("@PY@", sys.executable))
        os.chmod(fake, 0o755)
        scen, log = os.path.join(sb, "scenario.json"), os.path.join(sb, "orca_calls.log")
        os.environ.update({"QA_BATCH_ORCA": fake, "QA_BATCH_ORCA_STATE_DIR": os.path.join(sb, "state"),
                           "FAKE_ORCA_SCENARIO": scen, "FAKE_ORCA_LOG": log,
                           # 영수증의 worktree 효과를 이 모형 트리로 — 영수증 대조(O1)가 그 경로를 spec 과 맞춰 본다
                           "FAKE_ORCA_WORKTREE": wt})

        def scenario(**verbs):
            with open(scen, "w", encoding="utf-8") as fh:
                json.dump({k.replace("_", "-"): v for k, v in verbs.items()}, fh, ensure_ascii=False)
            open(log, "w").close()

        def calls():
            with open(log, encoding="utf-8") as fh:
                return [json.loads(x) for x in fh if x.strip()]

        def run(*args, cwd=repo):
            p = subprocess.run([sys.executable, os.path.abspath(__file__), *args],
                               capture_output=True, text=True, cwd=cwd, timeout=60)
            return p.returncode, p.stdout, p.stderr

        # run-create — 실제 모양 응답에서 run id 를 stdout 한 줄로
        scenario(run_create=[{"stdout": fixture("run_create.json")}])
        rc, out, err = run("run-create", "--objective", "QA 일괄 수정 — 시험")
        check("run-create 가 run id 를 내지 못했다", rc == 0 and out.strip() == "run_000000000101")
        check("  상태 파일을 남기지 않았다",
              os.path.isfile(os.path.join(sb, "state", "run_000000000101.json")))
        check("  시험용 손잡이가 켜졌다고 알리지 않았다", "시험용 손잡이" in err)
        uuid_only = json.dumps({"id": "00000000-0000-4000-8000-000000000115", "ok": True, "result": {}})
        scenario(run_create=[{"stdout": uuid_only}])
        rc, out, err = run("run-create", "--objective", "x")
        check("⚠️ run id 없는 응답에 UUID 를 run id 로 냈다", rc == 1 and out.strip() == "")

        # worker-start — spec 은 파일로, id 는 접두로
        spec_p = os.path.join(sb, "spec-fix-qa-demo.md")
        with open(spec_p, "w", encoding="utf-8") as fh:
            fh.write(good.replace("/abs/wt", wt) + "\n본문에 `flutter test test/feature/x/` 같은 문장이 있어도 된다.\n")
        base = ["worker-start", "--run", "run_000000000101", "--spec-file", spec_p, "--branch", "fix/qa-demo",
                "--title", "fix/qa-demo 1단계 진단", "--model", "claude-opus-5-5", "--effort", "xhigh"]
        scenario(worker_start=[{"stdout": fixture("worker_start_ready.json")}])
        rc, out, err = run(*base)
        check("worker-start 가 dispatch id 를 내지 못했다", rc == 0 and out.strip() == "ctx_000000000101")
        cl = calls()
        sent = cl[0] if cl else []
        check("  spec 파일 내용을 그대로 --spec 으로 넘기지 않았다",
              "--spec" in sent and sent[sent.index("--spec") + 1] == open(spec_p, encoding="utf-8").read())
        check("  --worktree branch:<브랜치> 를 넘기지 않았다",
              "--worktree" in sent and sent[sent.index("--worktree") + 1] == "branch:fix/qa-demo")
        check("  --model 과 --effort 를 같이 넘기지 않았다",
              "--model" in sent and "--effort" in sent and sent[sent.index("--effort") + 1] == "xhigh")
        st = json.load(open(os.path.join(sb, "state", "run_000000000101.json"), encoding="utf-8"))
        check("  상태 파일에 dispatch → 워크트리를 적지 않았다",
              (st.get("dispatches", {}).get("ctx_000000000101") or {}).get("worktree") == wt)

        scenario(worker_start=[{"stdout": fixture("worker_start_ready.json")}])
        rc, out, err = run(*[("00000000-0000-4000-8000-000000000125" if x == "run_000000000101" else x) for x in base])
        check("⚠️ --run 에 UUID 를 줬는데 orca 를 불렀다(G36)", rc == 1 and calls() == [])

        with open(os.path.join(sb, "spec-tmpl.md"), "w", encoding="utf-8") as fh:
            fh.write(good.replace("/abs/wt", "<절대경로>"))
        rc, out, err = run(*[(os.path.join(sb, "spec-tmpl.md") if x == spec_p else x) for x in base])
        check("자리표시자가 남은 spec 으로 orca 를 불렀다", rc == 1 and calls() == [])
        rc, out, err = run(*[(os.path.join(sb, "없는-spec.md") if x == spec_p else x) for x in base])
        check("없는 spec 파일로 orca 를 불렀다", rc == 1 and calls() == [])
        with open(os.path.join(sb, "spec-orch.md"), "w", encoding="utf-8") as fh:
            fh.write(good.replace("/abs/wt", real(repo)).replace("fix/qa-demo", "dev"))
        rc, out, err = run(*[(os.path.join(sb, "spec-orch.md") if x == spec_p else ("dev" if x == "fix/qa-demo" else x))
                             for x in base])
        check("dev(오케스트레이터 트리)에 워커를 띄우려 했다", rc == 1 and calls() == [])
        # 오케스트레이터 트리 검사만 따로 — 위 경우는 dev 라 보호 브랜치 검사가 먼저 막는다
        rc, out, err = run(*base, cwd=wt)
        check("지금 셸이 선 트리(오케스트레이터 트리)를 spec 의 워크트리로 넘겼다",
              rc == 1 and calls() == [] and "오케스트레이터 트리" in err)
        g("worktree", "add", "-q", "-b", "fix/qa-wrong", os.path.join(sb, "repo-qa-wrong"))
        with open(os.path.join(sb, "spec-wrongwt.md"), "w", encoding="utf-8") as fh:
            fh.write(good.replace("/abs/wt", real(os.path.join(sb, "repo-qa-wrong"))))
        rc, out, err = run(*[(os.path.join(sb, "spec-wrongwt.md") if x == spec_p else x) for x in base])
        check("spec 의 워크트리가 다른 브랜치인데 orca 를 불렀다", rc == 1 and calls() == [])

        # 개발 회차 — --kind dev 로 띄우면 상태 파일에 kind 가 남고, 같은 spec 을 QA 기본값으로 넘기면 orca 를 안 부른다
        dev_p = os.path.join(sb, "spec-dev.md")
        with open(dev_p, "w", encoding="utf-8") as fh:
            fh.write(dev.replace("/abs/wt", wt).replace("feat/demo", "fix/qa-demo"))
        dev_base = [(dev_p if x == spec_p else x) for x in base]
        scenario(worker_start=[{"stdout": fixture("worker_start_ready.json")}])
        rc, out, err = run(*dev_base, "--kind", "dev")
        check("개발 spec 을 --kind dev 로 넘겼는데 dispatch id 를 못 냈다", rc == 0 and out.strip() == "ctx_000000000101")
        st = json.load(open(os.path.join(sb, "state", "run_000000000101.json"), encoding="utf-8"))
        check("  상태 파일에 kind=dev 를 남기지 않았다",
              (st.get("dispatches", {}).get("ctx_000000000101") or {}).get("kind") == "dev")
        scenario(worker_start=[{"stdout": fixture("worker_start_ready.json")}])
        rc, out, err = run(*dev_base)
        check("개발 spec 을 QA 기본값으로 넘겼는데 orca 를 불렀다", rc == 1 and calls() == [])
        scenario(worker_start=[{"stdout": fixture("worker_start_ready.json")}])
        rc, out, err = run(*dev_base, "--kind", "dev", "--orch", wt)
        check("--orch(회차 트리)와 같은 워크트리에 워커를 띄우려 했다", rc == 1 and calls() == [] and "오케스트레이터 트리" in err)

        # 라우터·references 의 spec 본보기 — 자리표시자만 채우면 통과하고, 안 채우면 거부한다
        tmpl = skill_spec_template()
        check("라우터·references 에서 spec 본보기(```text 블록)를 정확히 하나 찾지 못했다(없거나 여럿이다)",
              tmpl is not None)
        tmpl = tmpl or ""
        check("채우지 않은 본보기를 받았다", len(spec_problems(spec_fields(tmpl), "fix/qa-demo")) >= 3)
        filled = (tmpl.replace("<절대경로>", wt).replace("<브랜치>", "fix/qa-demo")
                  .replace("<case id 목록>", "260101-a-2, 260101-b-2")
                  .replace("<UDID · 이 순번에만 쓴다>", "ABCD-1234 · 이 순번에만 쓴다"))
        tf = os.path.join(sb, "spec-from-skill.md")
        with open(tf, "w", encoding="utf-8") as fh:
            fh.write(filled)
        ref_run = "run_000000000101"
        doc_run = "run_000000000104"
        scenario(worker_start=[{"stdout": fixture("worker_start_ready.json").replace(ref_run, doc_run)}])
        rc, out, err = run(*[(tf if x == spec_p else doc_run if x == ref_run else x) for x in base])
        check("문서 본보기대로 채운 spec 을 거부했다(문서와 래퍼가 갈렸다)", rc == 0 and out.strip() == "ctx_000000000101")

        failed_run = "run_000000000105"
        scenario(worker_start=[{"stdout": fixture("worker_start_failed.json").replace(ref_run, failed_run), "rc": 1}])
        rc, out, err = run(*[(failed_run if x == ref_run else x) for x in base])
        check("실패 영수증에 0 으로 끝났다", rc == 1 and out.strip() == "")
        check("  «다시 띄우지 마라» 를 말하지 않았다", "다시 띄우지 마라" in err)
        check("  실패했는데 orca 를 다시 불렀다(재시작 금지)", len(calls()) == 1)

        # worker-count — 떠 있는(active) 행만 센다
        scenario(worker_list=[{"stdout": fixture("worker_list.json")}])
        rc, out, err = run("worker-count", "--run", "run_000000000101", "--expect", "1")
        check("active 1개 = 묶음 1개 인데 거부했다", rc == 0 and out.strip() == "1")
        rc, out, err = run("worker-count", "--run", "run_000000000101", "--expect", "2")
        check("released 행까지 세어 묶음 2개로 통과시켰다", rc == 1)
        empty = json.dumps({"ok": True, "result": {"workers": [], "page": {"hasMore": False}}})
        scenario(worker_list=[{"stdout": empty}])
        rc, out, err = run("worker-count", "--run", "run_000000000101", "--expect", "3")
        check("하나도 안 떴는데 통과했다", rc == 1 and "하나도 안 떴다" in err)
        bad_shape = json.dumps({"ok": True, "result": [{"dispatchId": "ctx_1"}]})
        scenario(worker_list=[{"stdout": bad_shape}])
        rc, out, err = run("worker-count", "--run", "run_000000000101", "--expect", "1")
        check("result 를 목록으로 읽어 셌다(옛 폴링 스크립트의 결함)", rc == 1)

        # ── wait: heartbeat 배달은 스스로 ack 하고, 질문이 든 배달은 ack 하지 않고 낸다
        R = "run_000000000101"
        ok_ack = json.dumps({"id": "a1", "ok": True, "result": {"acknowledged": "x", "messages": []}})
        wl_json = fixture("worker_list.json")
        scenario(check=[{"stdout": fixture("check_heartbeat.json")}, {"stdout": q_txt}],
                 check_ack=[{"stdout": ok_ack}],
                 inbox=[{"stdout": fixture("inbox.json")}],
                 worker_list=[{"stdout": wl_json}])
        rc, out, err = run("wait", "--run", R, "--interval", "0", "--max-minutes", "0")
        cl = calls()
        acked = [c[c.index("--ack") + 1] for c in cl if "--ack" in c]
        check("wait 가 새 질문에 0 으로 끝나지 않았다", rc == 0 and "msg_000000000103" in out)
        check("  heartbeat 배달을 스스로 ack 하지 않았다", acked == ["delivery_000000000101"])
        check("  ⚠️ 질문이 든 배달을 처리 전에 ack 했다", "delivery_000000000102" not in acked)
        check("  check 가 놓친 inbox 질문을 안 냈다", "msg_000000000107" in out and "check 에는 안 나왔다" in out)
        check("  답하는 명령(reply --id)을 안 알려 줬다", "reply --id msg_000000000103" in out)
        check("  ack 할 배달을 안 알려 줬다", "--delivery delivery_000000000102" in out)
        check("  다른 Run 의 완료를 사건으로 냈다", "msg_000000000108" not in out)

        # 같은 배달이 재생되면(ack 안 함) 이미 보고한 것이라 «ack 부터» 로 끝난다 — 40바퀴 돌지 않는다
        scenario(check=[{"stdout": q_txt}], check_ack=[{"stdout": ok_ack}],
                 inbox=[{"stdout": fixture("inbox.json")}], worker_list=[{"stdout": wl_json}])
        rc, out, err = run("wait", "--run", R, "--interval", "0", "--max-minutes", "0")
        check("재생 배달에 «ack 부터»(4)로 끝나지 않았다", rc == 4 and "아직 ack 안 함" in out)
        check("  재생 배달을 새 사건처럼 다시 냈다", "제목:" not in out)
        check("  재생 배달을 스스로 ack 했다", not any("--ack" in c for c in calls()))

        # ack — 지금 걸린 배달이고 다 본 것일 때만
        scenario(check=[{"stdout": q_txt}], check_ack=[{"stdout": ok_ack}])
        rc, out, err = run("ack", "--run", R, "--delivery", "delivery_0000aaaa")
        check("지금 걸린 배달이 아닌데 ack 했다", rc == 1 and not any("--ack" in c for c in calls()))
        scenario(check=[{"stdout": q_txt}], check_ack=[{"stdout": ok_ack}])
        rc, out, err = run("ack", "--run", R, "--delivery", "00000000-0000-4000-8000-000000000106")
        check("delivery 자리에 UUID 를 받았다", rc == 1 and calls() == [])
        rc, out, err = run("ack", "--run", R, "--delivery", "delivery_000000000102")
        check("다 본 배달의 ack 를 거부했다", rc == 0 and out.strip() == "delivery_000000000102")
        scenario(check=[{"stdout": fixture("check_worker_done.json")}], check_ack=[{"stdout": ok_ack}])
        rc, out, err = run("ack", "--run", R, "--delivery", "delivery_000000000103")
        check("⚠️ 아직 안 본 worker_done 이 든 배달을 ack 했다(그 보고가 사라진다)",
              rc == 1 and not any("--ack" in c for c in calls()))

        # 체크포인트 — 빈 대기는 실패가 아니고(3), 세 번 이어지면 nextAction 을 낸다
        empty_inbox = json.dumps({"ok": True, "result": {"messages": [], "count": 0}})
        for i in range(EMPTY_WAITS_ENUMERATE):
            scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}],
                     worker_list=[{"stdout": wl_json}])
            rc, out, err = run("wait", "--run", R, "--interval", "0", "--max-minutes", "0")
        check("빈 대기가 3(체크포인트)으로 끝나지 않았다", rc == 3 and "체크포인트" in out)
        check("  세 번째 빈 대기에 nextAction 을 안 냈다", "nextAction" in out and
              any("--include-remote" in c for c in calls()))
        check("  «멈춘 것 같다» 로 재시작하지 말라는 말이 없다", "worker-stop" in out)

        # 상태 변화 — worker_done 이 안 와도 worker-list 가 바뀌면 사건이다(G40)
        wl_moved = json.loads(wl_json)
        wl_moved["result"]["workers"][0].update(
            {"workerState": "succeeded", "dispatchStatus": "completed", "terminalState": "reclaimable"})
        scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}],
                 worker_list=[{"stdout": json.dumps(wl_moved)}])
        rc, out, err = run("wait", "--run", R, "--interval", "0", "--max-minutes", "0")
        check("worker_done 없이 상태만 바뀐 완료를 놓쳤다(G40)", rc == 0 and "[상태] ctx_000000000101" in out)
        stf = json.load(open(os.path.join(sb, "state", f"{R}.json"), encoding="utf-8"))
        check("  빈 대기 횟수를 사건 뒤에 되돌리지 않았다", stf.get("empty_waits") == 0)

        # 커밋 — 메시지도 상태 변화도 없이 워크트리 HEAD 만 움직여도 사건이다(G40 의 git log 쪽)
        open(os.path.join(wt, "fix.txt"), "w").write("고쳤다\n")
        g("add", "-A", cwd=wt)
        g("commit", "-qm", "fix(qa): 고친 커밋", cwd=wt)
        scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}],
                 worker_list=[{"stdout": json.dumps(wl_moved)}])
        rc, out, err = run("wait", "--run", R, "--interval", "0", "--max-minutes", "0")
        check("워크트리에 새 커밋이 생겼는데 사건으로 안 냈다", rc == 0 and "[커밋]" in out and "고친 커밋" in out)

        # orca 가 연달아 실패하면 멈추고 알린다(재시작하지 말라는 말과 함께)
        scenario(check=[{"stdout": "Orca is not running", "rc": 1}],
                 inbox=[{"stdout": "Orca is not running", "rc": 1}],
                 worker_list=[{"stdout": "Orca is not running", "rc": 1}])
        rc, out, err = run("wait", "--run", R, "--interval", "0", "--max-minutes", "0.05")
        check("orca 가 연달아 실패했는데 1 로 멈추지 않았다", rc == 1 and "재시작하지 마라" in err)

        # 상태 파일이 없는 Run(손으로 만든 Run) — 지난 메시지까지 한 번은 낸다
        R2 = "run_000000000106"
        ib2 = json.loads(fixture("inbox.json"))
        for m in ib2["result"]["messages"]:
            if m["run_id"] == "run_000000000101":
                m["run_id"], m["to_handle"] = R2, m["to_handle"].replace("run_000000000101", R2)
        scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": json.dumps(ib2)}],
                 worker_list=[{"stdout": json.dumps({"ok": True, "result": {"workers": []}})}])
        rc, out, err = run("wait", "--run", R2, "--interval", "0", "--max-minutes", "0")
        check("상태 파일 없는 Run 에서 지난 질문을 안 냈다", rc == 0 and "msg_000000000107" in out and "상태 파일이 없다" in err)

        # json — keepalive 섞인 출력을 응답 하나로
        p = subprocess.run([sys.executable, os.path.abspath(__file__), "json"], input=stream,
                           capture_output=True, text=True, timeout=60)
        try:
            jo = json.loads(p.stdout)
        except ValueError:
            jo = None
        check("json 이 keepalive 섞인 출력을 못 풀었다", p.returncode == 0 and isinstance(jo, dict)
              and jo.get("result", {}).get("deliveryId") == "delivery_000000000102")
        check("  걷은 줄 수를 안 알렸다", "keepalive 3줄" in p.stderr)
    finally:
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(sb, ignore_errors=True)

    _selftest_audit_collect(check)
    MIN_CHECKS = 440  # 기존 419 + Codex 영수증·단계·중복 시작 20 + 실패 dispatch 재호출 1
    # ⚠️ 실패 수만 세면 «검사가 0건 돌았다» 와 «문제가 없다» 가 같은 색이다(형제 스크립트와 같은 이유).
    if ran[0] < MIN_CHECKS:
        fails.append(f"검사가 {ran[0]}건만 돌았다 — 최소 {MIN_CHECKS}건")
        print(f"   ✗ {fails[-1]}")
    print(f"[orca_batch] selftest {'FAIL' if fails else 'PASS'} ({len(fails)} 실패 · {ran[0]}건 돎, 최소 {MIN_CHECKS})")
    return 1 if fails else 0


# ---------------------------------------------------------------- 자기검증 — 개선분
#   기존 selftest() 의 sandbox 는 이 함수를 부르기 전에 이미 지워진다. 그래서 모형 레포·가짜 orca·상태 자리를
#   따로 세운다. 기존 블록과 섞지 않으려고 검사 이름 앞에 과제 표지([O1]·[O2]·[O3]·[O4])를 붙인다.
class _SelftestBox:
    """모형 레포 + 묶음 워크트리 둘 + 가짜 orca. 환경변수는 들어올 때 갈고 나갈 때 되돌린다."""

    ENV = ("QA_BATCH_ORCA", "QA_BATCH_ORCA_STATE_DIR", "QA_BATCH_ROLES", "QA_BATCH_WORKER_RESULT",
           "QA_BATCH_REGISTRY_DIR", "QA_BATCH_LEDGER", "QA_BATCH_SESSION",
           "FAKE_ORCA_SCENARIO", "FAKE_ORCA_LOG", "FAKE_ORCA_WORKTREE", "FAKE_VALIDATOR_LOG", "FAKE_VALIDATOR_RC")

    def __enter__(self):
        self.saved = {k: os.environ.get(k) for k in self.ENV}
        self.sb = real(tempfile.mkdtemp(prefix="orca_batch_selftest2_"))
        self.repo = os.path.join(self.sb, "repo")
        os.makedirs(self.repo)
        self.g("init", "-q", "-b", "dev")
        self.g("config", "user.email", "t@t")
        self.g("config", "user.name", "t")
        self.write(self.repo, "README.md", "모형\n")
        self.g("add", "-A")
        self.g("commit", "-qm", "root")
        self.root = self.g_out("rev-parse", "HEAD")      # base 의 조상 — «base 의 후손이 아니다» 를 만들 자리
        for rel, body in (("lib/a.dart", "class A {}\n"), ("test/a_test.dart", "// a\n"),
                          ("docs/project-guide/qa-cases/cases.json", '{"schema_version": 2, "cases": []}\n'),
                          ("docs/project-guide/qa-cases/cases-status.md", "# 상태\n")):
            self.write(self.repo, rel, body)
        self.g("add", "-A")
        self.g("commit", "-qm", "base")
        self.base = self.g_out("rev-parse", "HEAD")
        self.wt = os.path.join(self.sb, "repo-qa-demo")
        self.wt2 = os.path.join(self.sb, "repo-qa-wrong")
        self.g("worktree", "add", "-q", "-b", "fix/qa-demo", self.wt)
        self.g("worktree", "add", "-q", "-b", "fix/qa-wrong", self.wt2)
        self.fake = os.path.join(self.sb, "orca")
        with open(self.fake, "w", encoding="utf-8") as fh:
            fh.write(FAKE_ORCA.replace("@PY@", sys.executable))
        os.chmod(self.fake, 0o755)
        self.scen, self.log = os.path.join(self.sb, "scenario.json"), os.path.join(self.sb, "orca_calls.log")
        self.state = os.path.join(self.sb, "state")
        for k in self.ENV:
            os.environ.pop(k, None)
        os.environ.update({"QA_BATCH_ORCA": self.fake, "QA_BATCH_ORCA_STATE_DIR": self.state,
                           "QA_BATCH_REGISTRY_DIR": os.path.join(self.sb, "registry"),
                           "FAKE_ORCA_SCENARIO": self.scen, "FAKE_ORCA_LOG": self.log})
        return self

    def __exit__(self, *exc):
        for k, v in self.saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.sb, ignore_errors=True)
        return False

    def g(self, *a, cwd=None):
        return subprocess.run(["git", "-C", cwd or self.repo, *a], capture_output=True, text=True)

    def g_out(self, *a, cwd=None):
        return self.g(*a, cwd=cwd).stdout.strip()

    @staticmethod
    def write(root, rel, body):
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(body)
        return p

    def scenario(self, **verbs):
        with open(self.scen, "w", encoding="utf-8") as fh:
            json.dump({k.replace("_", "-"): v for k, v in verbs.items()}, fh, ensure_ascii=False)
        open(self.log, "w").close()

    def calls(self):
        with open(self.log, encoding="utf-8") as fh:
            return [json.loads(x) for x in fh if x.strip()]

    def run(self, *args, cwd=None, timeout=120):
        p = subprocess.run([sys.executable, os.path.abspath(__file__), *args],
                           capture_output=True, text=True, cwd=cwd or self.repo, timeout=timeout)
        return p.returncode, p.stdout, p.stderr

    def call(self, *args):
        """같은 프로세스에서 main() — 진입점 시험은 run() 이 맡고, 판정 경로가 많은 시험은 이것으로 빨리 돈다
        (하위 프로세스 하나가 파이썬 기동·이 파일 컴파일로 0.2초쯤 든다)."""
        import contextlib
        import io
        import traceback
        o, e = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            try:
                rc = main(list(args))
            except SystemExit as exc:
                rc = exc.code if isinstance(exc.code, int) else 2
            except Exception:            # 명령이 터지면 그 검사만 빨갛게 — 자기검증 전체가 죽어 뒤 검사를 건너뛰지 않게
                traceback.print_exc()
                rc = 99
        return rc, o.getvalue(), e.getvalue()

    def state_of(self, run):
        try:
            with open(os.path.join(self.state, f"{run}.json"), encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return {}

    def worker_released(self, run, dispatch):
        st, base = edit_state(run)
        st.setdefault("released", {}).setdefault(dispatch, []).append({"outcome": "released", "rc": 0})
        save_state(run, st, base)

    def spec(self, name, worktree, branch="fix/qa-demo", stage="1(진단만 — 코드를 고치지 않는다)"):
        p = os.path.join(self.sb, name)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(f"너는 묶음 담당이다.\n\n워크트리 : {worktree}\n묶음     : {branch}\n"
                     f"케이스   : 260101-a\n단계     : {stage}\n기기     : 기기 미배분 — 못 찍음\n")
        return p


def _receipt_at(path, base=None):
    """worker-start 영수증 픽스처의 worktree 효과를 path 로 바꾼 사본(JSON 문자열)."""
    r = json.loads(base or fixture("worker_start_ready.json"))
    for e in r["result"]["effects"]:
        if e.get("kind") == "worktree":
            e["id"] = f"repo-id::{path}"
    return json.dumps(r, ensure_ascii=False)


def _st_receipt_worktree(check, T):
    """[O1] 영수증의 worktree 효과(`<repo-id>::<경로>`)를 spec 의 워크트리와 realpath 로 맞춘다."""
    R, M, E = "run_000000000101", "claude-opus-5-5", "xhigh"
    ws = json.loads(fixture("worker_start_ready.json"))

    def cws(resp, worktree):
        try:
            return check_worker_start(resp, R, M, E, worktree=worktree)
        except TypeError:          # 그 인자를 모르는 판 — 대조 자체가 없다
            return None, []
    d, p = cws(ws, "/repo/example-app")
    check("[O1] 영수증과 spec 의 워크트리가 같은데 거부했다", d == "ctx_000000000101" and p == [])
    d, p = cws(ws, "/repo/my-app-qa-other")
    check("[O1] Orca 가 다른 워크트리에 띄운 영수증을 받아들였다", any("다르다" in x for x in p))
    check("[O1]   그래도 dispatch id 는 돌려준다(worker-show 용 — 다시 띄우지 않게)", d == "ctx_000000000101")
    no_eff = json.loads(json.dumps(ws))
    no_eff["result"]["effects"] = [e for e in no_eff["result"]["effects"] if e.get("kind") != "worktree"]
    d, p = cws(no_eff, "/repo/example-app")
    check("[O1] worktree 효과가 없는 ready 영수증을 받아들였다(어디에 떴는지 모른다)", p != [])
    bad_id = json.loads(_receipt_at("x"))
    for e in bad_id["result"]["effects"]:
        if e.get("kind") == "worktree":
            e["id"] = "repo-id"
    d, p = cws(bad_id, "/repo/example-app")
    check("[O1] 꼴이 틀린 worktree 효과 id(`::` 없음)를 받아들였다", p != [])
    link = os.path.join(T.sb, "wt-link")
    os.symlink(T.wt, link)
    d, p = cws(json.loads(_receipt_at(link)), T.wt)
    check("[O1] 심볼릭 링크로 적은 같은 워크트리를 다르다고 했다(realpath 동치)", p == [] and d == "ctx_000000000101")
    d, p = cws(ws, None)
    check("[O1] 워크트리를 안 준 순수 호출(옛 호출 모양)이 깨졌다", p == [])

    # 실행 경로 — spec 은 qa-demo 인데 영수증은 qa-wrong. 1 로 끝나고, 다시 띄우지 말라고 하고, 상태 파일에 남긴다
    spec = T.spec("spec-o1.md", T.wt)
    args = ["worker-start", "--run", R, "--spec-file", spec, "--branch", "fix/qa-demo",
            "--title", "fix/qa-demo 1단계 진단", "--model", M, "--effort", E]
    T.scenario(worker_start=[{"stdout": _receipt_at(T.wt2)}])
    rc, out, err = T.run(*args)
    check("[O1] 다른 트리에 뜬 워커를 성공(0)으로 냈다", rc == 1 and out.strip() == "")
    check("[O1]   어느 트리에 떴는지 말하지 않았다", T.wt2 in err and "다르다" in err)
    check("[O1]   «다시 띄우지 마라» 와 worker-show 를 안내하지 않았다",
          "다시 띄우지 마라" in err and "worker-show --dispatch ctx_000000000101" in err)
    check("[O1]   거부한 뒤 orca worker-start 를 또 불렀다(재시작 금지)",
          sum(1 for c in T.calls() if c[1:2] == ["worker-start"]) == 1)
    rec = (T.state_of(R).get("dispatches") or {}).get("ctx_000000000101") or {}
    check("[O1]   상태 파일에 실패한 시작과 영수증의 트리를 안 남겼다",
          rec.get("start_ok") is False and rec.get("receipt_worktree") == T.wt2)
    T.scenario(worker_start=[{"stdout": _receipt_at(T.wt)}])
    rc, out, err = T.run(*args)
    check("[O1] 같은 단계 재호출은 기존 실패 dispatch 정리 전엔 시작하지 않는다",
          rc == 1 and not out and "다시 띄우지 마라" in err and T.calls() == [])
    T.worker_released(R, "ctx_000000000101")
    rc, out, err = T.run(*args)
    check("[O1] 같은 트리 영수증(양성 대조)을 거부했다", rc == 0 and out.strip() == "ctx_000000000101")
    # ── F1: 강한 명령 worker-start 는 spec 을 쓴 자리(회차 폴더)에 이 세션을 묶는다. 약한 명령(collect·wait)은 묶지 않는다
    sid_w, sdir_w = "99999999-aaaa-bbbb-cccc-00000000000a", os.path.join(T.sb, "bind-sessions-ws")
    saved_w = {k: os.environ.get(k) for k in ("CLAUDE_CODE_SESSION_ID", "DECISIONS_SESSION_DIR")}
    spec_dir_round = os.path.join(T.sb, "round.json")
    with open(spec_dir_round, "w", encoding="utf-8") as fh:
        fh.write("{}")
    os.environ.update({"CLAUDE_CODE_SESSION_ID": sid_w, "DECISIONS_SESSION_DIR": sdir_w})
    try:
        T.worker_released(R, "ctx_000000000101")
        T.scenario(worker_start=[{"stdout": _receipt_at(T.wt)}])
        rc_w, _o_w, _e_w = T.run(*args)
        try:
            got_w = [x["round_dir"] for x in json.load(open(os.path.join(sdir_w, f"{sid_w}.json"), encoding="utf-8"))["rounds"]]
        except (OSError, ValueError, KeyError):
            got_w = []
        check("[F1] ★ 강한 명령 worker-start 를 치면 이 세션이 spec 이 있는 회차 폴더에 묶인다", rc_w == 0 and got_w == [os.path.abspath(T.sb)])
    finally:
        for k_, v_ in saved_w.items():
            if v_ is None:
                os.environ.pop(k_, None)
            else:
                os.environ[k_] = v_
        os.remove(spec_dir_round)
        T.worker_released(R, "ctx_000000000101")

    # ── Orca 1.4.247 간결 영수증 형식 — launch.effective·effects 가 없고 result.model·effort·workspace 에 값이 있다(F4)
    NR, NM, NE = "run_000000000007", "claude-sonnet-5-5", "low"
    WT247 = "/repo/example-app"
    nw = json.loads(fixture("worker_start_ready_1_4_247.json"))
    d, p = check_worker_start(nw, NR, NM, NE, worktree=WT247)
    check("[F4] 1.4.247 정상 영수증 예시를 start_ok 로 받는다", d == "ctx_000000000005" and p == [])
    check("[F4]   receipt_worktree 가 result.workspace 의 경로를 읽는다", receipt_worktree(nw)[0] == WT247)
    d, p = check_worker_start(nw, NR, NM, NE)
    check("[F4]   워크트리를 안 준 호출도 정상이다", p == [])
    d, p = check_worker_start(nw, NR, "claude-opus-5-5", NE, worktree=WT247)
    check("[F4] ★ 1.4.247 영수증에서도 모델이 요청과 다르면 거부한다", any("모델·effort" in x for x in p) and d == "ctx_000000000005")
    d, p = check_worker_start(nw, NR, NM, "xhigh", worktree=WT247)
    check("[F4] ★ 1.4.247 영수증에서도 effort 가 요청과 다르면 거부한다", any("모델·effort" in x for x in p))
    d, p = check_worker_start(nw, NR, NM, NE, worktree="/repo/my-app-qa-other")
    check("[F4] ★ 1.4.247 영수증에서도 워크트리가 다르면 거부한다", any("다르다" in x and "workspace" in x for x in p))
    no_ws = json.loads(json.dumps(nw))
    del no_ws["result"]["workspace"]
    d, p = check_worker_start(no_ws, NR, NM, NE, worktree=WT247)
    check("[F4] ★ workspace 를 지우면(대상 삭제) 어디에 떴는지 모른다고 거부한다", any("worktree 가 없다" in x for x in p))
    no_model = json.loads(json.dumps(nw))
    del no_model["result"]["model"]
    d, p = check_worker_start(no_model, NR, NM, NE, worktree=WT247)
    check("[F4] ★ 모델 칸이 없는 영수증은 통과시키지 않는다", any("모델·effort" in x for x in p))
    no_eff = json.loads(json.dumps(nw))
    del no_eff["result"]["effort"]
    d, p = check_worker_start(no_eff, NR, NM, NE, worktree=WT247)
    check("[F4] ★ effort 칸이 없는 영수증은 통과시키지 않는다(없으면 worker-show 로 확인한다)", any("모델·effort" in x for x in p))
    bad_ws = json.loads(json.dumps(nw))
    bad_ws["result"]["workspace"] = "repo-id"
    d, p = check_worker_start(bad_ws, NR, NM, NE, worktree=WT247)
    check("[F4]   꼴이 틀린 workspace(`::` 없음)를 거부한다", any("못 읽었다" in x for x in p))
    # 옛 형식과 새 형식이 한 영수증에 같이 있을 때 — 서로 어긋나면 어느 쪽이든 거부
    both = json.loads(fixture("worker_start_ready.json"))
    both["result"].update({"model": "claude-opus-5-5", "effort": "xhigh",
                           "workspace": "repo-id::/repo/example-app"})
    d, p = check_worker_start(both, "run_000000000101", "claude-opus-5-5", "xhigh", worktree="/repo/example-app")
    check("[F4] 옛·새 칸이 서로 같으면 정상이다", p == [])
    both["result"]["workspace"] = "repo-id::/repo/my-app-qa-other"
    d, p = check_worker_start(both, "run_000000000101", "claude-opus-5-5", "xhigh", worktree="/repo/example-app")
    check("[F4] ★ 옛 칸은 맞고 새 칸의 트리가 다르면 거부한다", any("workspace" in x for x in p))
    both["result"]["workspace"] = "repo-id::/repo/example-app"
    both["result"]["model"] = "claude-sonnet-5-5"
    d, p = check_worker_start(both, "run_000000000101", "claude-opus-5-5", "xhigh", worktree="/repo/example-app")
    check("[F4] ★ 옛 칸은 맞고 새 칸의 모델이 다르면 거부한다", any("result.model" in x for x in p))
    # 출처가 하나도 없는 영수증과, 옛 칸만 틀린 섞인 영수증을 잠근다
    no_src = json.loads(json.dumps(nw))
    del no_src["result"]["model"], no_src["result"]["effort"]
    d, p = check_worker_start(no_src, NR, NM, NE, worktree=WT247)
    check("[F4] ★ 모델·effort 칸이 모두 없는 ready 영수증은 통과시키지 않는다", any("모델·effort" in x for x in p))
    both["result"]["model"] = "claude-opus-5-5"
    both["result"]["launch"]["effective"]["model"] = "claude-sonnet-5-5"
    d, p = check_worker_start(both, "run_000000000101", "claude-opus-5-5", "xhigh", worktree="/repo/example-app")
    check("[F4] ★ 새 칸은 맞고 옛 칸의 모델이 다르면 거부한다(새 칸이 옛 칸을 덮지 않는다)", any("launch.effective" in x for x in p))
    # 실행 경로 — 새 영수증으로 띄우면 start_ok 가 True 로 상태 파일에 남는다
    spec = T.spec("spec-f4.md", T.wt)
    args = ["worker-start", "--run", R, "--spec-file", spec, "--branch", "fix/qa-demo",
            "--title", "fix/qa-demo 1단계 진단", "--model", NM, "--effort", NE]

    def nreceipt(path, **kw):
        r = json.loads(fixture("worker_start_ready_1_4_247.json"))
        r["result"]["runId"] = R
        r["result"]["workspace"] = f"repo-id::{path}"
        launch = {"agent": "claude", "model": NM, "effort": NE}
        r["result"]["launch"] = {"requested": dict(launch), "effective": dict(launch)}
        r["result"].update(kw)
        return json.dumps(r)
    T.scenario(worker_start=[{"stdout": nreceipt(T.wt)}])
    rc, out, err = T.run(*args)
    rec = (T.state_of(R).get("dispatches") or {}).get("ctx_000000000005") or {}
    check("[F4] 실행 경로: 1.4.247 영수증으로 띄우면 0 으로 끝나고 start_ok=True·receipt_worktree 가 남는다",
          rc == 0 and out.strip() == "ctx_000000000005" and rec.get("start_ok") is True and rec.get("receipt_worktree") == T.wt)
    T.worker_released(R, "ctx_000000000005")
    T.scenario(worker_start=[{"stdout": nreceipt(T.wt2)}])
    rc, out, err = T.run(*args)
    rec = (T.state_of(R).get("dispatches") or {}).get("ctx_000000000005") or {}
    check("[F4] 실행 경로: ★ 1.4.247 영수증의 트리가 spec 과 다르면 1 이고 start_ok=False 다",
          rc == 1 and out.strip() == "" and rec.get("start_ok") is False and "다시 띄우지 마라" in err)
    T.worker_released(R, "ctx_000000000005")
    T.scenario(worker_start=[{"stdout": nreceipt(T.wt, model="claude-opus-5-5")}])
    rc, out, err = T.run(*args)
    check("[F4] 실행 경로: ★ 1.4.247 영수증의 모델이 다르면 1 이다", rc == 1 and "모델·effort" in err)
    T.worker_released(R, "ctx_000000000005")


def _st_audit(check, T):
    """[O2] 1·3단계 사후 검사 — 사각 A~D 는 잡고, 정상 E 는 계속 잡고, 거짓 경보 F 는 없앤다."""
    W, S, ORCH, B = T.wt, T.wt2, T.repo, T.base
    O = os.path.join(T.sb, "repo-other")
    T.g("worktree", "add", "-q", "-b", "someone/else", O)
    T.write(O, "lib/wip.dart", "// 남의 세션이 쓰던 것\n")          # 남의 트리에 원래 있던 미커밋 파일
    reg = os.path.join(HERE, "worktree_registry.py")
    for path, br, sess in ((W, "fix/qa-demo", "sess-1"), (S, "fix/qa-wrong", "sess-1"), (O, "someone/else", "sess-x")):
        subprocess.run([sys.executable, reg, "add", "--path", path, "--branch", br, "--kind", "fix",
                        "--base", f"origin/dev@{B}", "--session", sess], capture_output=True)
    ledger = T.write(T.sb, "ledger.json", json.dumps({"schema_version": 1, "cases": [
        {"id": "260101-a", "branch": "fix/qa-demo"}, {"id": "260101-b", "branch": "fix/qa-demo"},
        {"id": "260101-z", "branch": "fix/qa-wrong"}]}))
    snap = os.path.join(T.sb, "snap-demo.json")
    CA = "docs/project-guide/qa-cases/260101-a/"
    touched = set()          # 되돌릴 트리 — 모형 트리마다 git 두 번(약 40ms)이라 손댄 것만 되돌린다

    def w(tree, rel, body):
        touched.add(tree)
        return T.write(tree, rel, body)

    def gg(tree, *a):
        touched.add(tree)
        return T.g(*a, cwd=tree)

    def rm(tree, rel):
        touched.add(tree)
        os.remove(os.path.join(tree, rel))

    def commit(tree, rel, body, msg):
        w(tree, rel, body)
        gg(tree, "add", "-A")
        gg(tree, "commit", "-qm", msg)

    def reset():
        for tree in sorted(touched):
            T.g("reset", "-q", "--hard", B, cwd=tree)
            T.g("clean", "-qfd", *(("-e", "lib/wip.dart") if tree == O else ()), cwd=tree)
            if tree == O:
                T.write(O, "lib/wip.dart", "// 남의 세션이 쓰던 것\n")
        touched.clear()

    def audit(*args):
        return T.call("audit", *args)

    def diag(*extra, proc=False):
        args = ("audit", "check", "--stage", "diagnose", "--worktree", W, "--orch", ORCH, "--base-sha", B,
                "--cases", "260101-a,260101-b", *extra)
        return T.run(*args, cwd=ORCH) if proc else T.call(*args)

    def fix(*extra, before=True):
        pre = ["--before", snap] if before else []
        return audit("check", *pre, "--stage", "fix", "--worktree", W, "--orch", ORCH, "--base-sha", B,
                     "--cases", "260101-a,260101-b", "--files", "lib/a.dart", "--ledger", ledger, *extra)

    def snapshot():
        return audit("snapshot", "--repo", ORCH, "--for-worktree", W, "--out", snap)

    # ── 1단계(diagnose) — 진단 산출물 자리 밖은 위반, 원장은 그 자리 안이어도 위반
    w(W, CA + "case.md", "# 진단\n")
    w(W, "docs/designs/handoff/qa-cases/260101-b/before.png", "png")
    rc, out, err = diag(proc=True)
    check("[O2] 1단계 — 이 묶음 케이스 폴더에만 쓴 정상 진단을 거부했다(M11 거짓 경보)", rc == 0 and "통과" in out)
    reset()
    commit(W, "lib/a.dart", "class A { int x = 1; }\n", "1단계에서 몰래 고쳤다")
    rc, out, err = diag()
    check("[O2] 사각 A — 1단계 워커가 코드를 고치고 커밋했는데 통과했다", rc == 1 and "lib/a.dart" in err and "HEAD" in err)
    reset()
    w(W, "lib/a.dart", "class A { int y = 2; }\n")
    rc, out, err = diag()
    check("[O2] 1단계 — 커밋 안 한 코드 수정을 통과시켰다", rc == 1 and "lib/a.dart" in err)
    reset()
    w(W, "docs/project-guide/qa-cases/cases.json", '{"hack": 1}\n')
    rc, out, err = diag()
    check("[O2] 사각 B — 1단계 워커가 원장(cases.json)을 고쳤는데 통과했다", rc == 1 and "cases.json" in err)
    reset()
    w(W, "docs/project-guide/qa-cases/cases-status.md", "# 손댄 상태\n")
    rc, out, err = diag()
    check("[O2] 1단계 — 원장 요약(cases-status.md)을 고쳤는데 통과했다", rc == 1 and "cases-status.md" in err)
    reset()
    w(W, "docs/project-guide/qa-cases/260101-z/case.md", "# 남의 묶음 케이스\n")
    rc, out, err = diag()
    check("[O2] 1단계 — 다른 묶음 케이스 폴더에 쓴 것을 통과시켰다", rc == 1 and "260101-z" in err)
    reset()
    touched.add(W)
    os.makedirs(os.path.join(W, CA), exist_ok=True)
    gg(W, "mv", "lib/a.dart", CA + "a.dart")
    rc, out, err = diag()
    check("[O2] 1단계 — 코드를 진단 폴더로 옮긴(rename) 것을 통과시켰다(옛 경로를 안 봤다)", rc == 1 and "lib/a.dart" in err)

    # ── 3단계(fix) — 커밋 범위·미커밋·원장·base 후손
    reset()
    rc, out, err = snapshot()
    check("[O2] audit snapshot 이 스냅샷을 못 남겼다", rc == 0 and os.path.isfile(snap))
    commit(W, "lib/a.dart", "class A { int z = 3; }\n", "fix: 고침")
    commit(W, "test/a_test.dart", "// 회귀\n", "test: 잠금")
    rc, out, err = fix()
    check("[O2] 3단계 — 선스캔 파일과 test/ 만 커밋한 정상 수정을 거부했다", rc == 0 and "선스캔" not in err)
    commit(W, "lib/b.dart", "class B {}\n", "fix: 선스캔 밖")
    rc, out, err = fix()
    check("[O2] 3단계 — 선스캔 밖 커밋을 경고하지 않았다(실패는 아니어야 한다)",
          rc == 0 and "lib/b.dart" in err and "선스캔" in err)
    w(W, "lib/a.dart", "class A { /* 안 커밋 */ }\n")
    rc, out, err = fix()
    check("[O2] 3단계 — 커밋하지 않은 코드 변경을 통과시켰다(커밋은 워커가 한다)", rc == 1 and "lib/a.dart" in err)
    gg(W, "checkout", "-q", "--", "lib/a.dart")
    w(W, CA + "scenarios.md", "| 시나리오 |\n")
    rc, out, err = fix()
    check("[O2] 3단계 — 라우터가 케이스 폴더에 저장한 시나리오(미커밋)를 위반으로 봤다(G39)", rc == 0)
    rm(W, CA + "scenarios.md")
    commit(W, "docs/project-guide/qa-cases/cases.json", '{"x": 1}\n', "원장을 커밋했다")
    rc, out, err = fix()
    check("[O2] 3단계 — 워커가 원장을 커밋했는데 경고로만 넘겼다", rc == 1 and "cases.json" in err)
    gg(W, "reset", "-q", "--hard", T.root)
    rc, out, err = fix()
    check("[O2] 3단계 — HEAD 가 base 의 후손이 아닌데 통과했다", rc == 1 and "후손" in err)
    reset()
    commit(W, "lib/b.dart", "class B {}\n", "fix")
    rc, out, err = audit("check", "--stage", "fix", "--worktree", W, "--orch", ORCH, "--base-sha", B,
                         "--cases", "260101-a,260101-b", "--ledger", ledger)
    check("[O2] 3단계 — 선스캔 목록이 없을 때 대조를 건너뛴다고 말하지 않았다(또는 실패했다)",
          rc == 0 and "건너뛴다" in err)
    plan = T.write(T.sb, "plan.json", json.dumps({"batches": [
        {"order": 1, "branch": "fix/qa-demo", "cases": ["260101-a", "260101-b"], "files": ["lib/a.dart"]}]}))
    rc, out, err = audit("check", "--stage", "fix", "--worktree", W, "--orch", ORCH, "--base-sha", B,
                         "--plan", plan, "--ledger", ledger)
    check("[O2] 3단계 — --plan 의 묶음 files 로 선스캔 밖 커밋을 못 짚었다", rc == 0 and "lib/b.dart" in err)

    # ── 바깥 대조 — 남의 트리(사각 C·D, 정상 E), 이미 더럽던 파일, 오케스트레이터 원장(F), 같은 회차 묶음
    def outside_case(name, act, want_rc, needle=None, extra=()):
        reset()
        snapshot()
        act()
        rc, out, err = fix(*extra)
        check(name, rc == want_rc and (needle is None or needle in err))
        return rc, out, err
    outside_case("[O2] 사각 C — 남의 트리에 새(untracked) 파일이 생겼는데 통과했다",
                 lambda: w(O, "lib/new_untracked.dart", "x\n"), 1, "new_untracked.dart")
    outside_case("[O2] 사각 D — 남의 트리에 커밋이 생겼는데 통과했다",
                 lambda: commit(O, "lib/a.dart", "// 남의 트리를 밟았다\n", "남의 트리 커밋"), 1, "HEAD")
    outside_case("[O2] 정상 E — 남의 트리 추적 파일 수정을 못 잡았다",
                 lambda: w(O, "lib/a.dart", "// 수정\n"), 1, "lib/a.dart")
    outside_case("[O2] 남의 트리에서 원래 더럽던 파일을 또 고쳤는데 못 잡았다(상태 줄은 같고 내용만 다르다)",
                 lambda: w(O, "lib/wip.dart", "// 덧썼다\n"), 1, "lib/wip.dart")
    outside_case("[O2] 남의 트리의 미커밋 작업이 사라졌는데(되돌림) 못 잡았다",
                 lambda: rm(O, "lib/wip.dart"), 1, "lib/wip.dart")

    def orch_ledger_write():
        w(ORCH, "docs/project-guide/qa-cases/cases.json", '{"schema_version": 1, "cases": [1]}\n')
        w(ORCH, "docs/project-guide/qa-cases/cases-status.md", "# 갱신\n")
    rc, out, err = outside_case("[O2] 거짓 경보 F — 3단계 중 오케스트레이터의 원장 쓰기를 위반으로 봤다", orch_ledger_write, 0)
    check("[O2]   그 원장 쓰기를 «허용» 으로 보고하지 않았다", "허용" in err and "cases.json" in err)
    outside_case("[O2] 오케스트레이터 트리의 원장 밖 파일 변경까지 허용했다",
                 lambda: w(ORCH, "lib/a.dart", "// 오케스트레이터 트리를 밟았다\n"), 1, "lib/a.dart")
    outside_case("[O2] 같은 회차 묶음 트리의 커밋을 --allow 로 허용하지 못했다",
                 lambda: commit(S, "lib/a.dart", "// 그 묶음 워커의 정상 커밋\n", "fix"), 0, None, ("--allow", S))
    outside_case("[O2] 같은 회차 묶음 트리의 커밋을 --allow 없이 통과시켰다(허용 목록이 늘 켜져 있다)",
                 lambda: commit(S, "lib/a.dart", "// 그 묶음 워커의 정상 커밋\n", "fix"), 1, "HEAD")
    outside_case("[O2] 장부 세션(--session)으로 같은 회차 묶음 트리를 못 알아봤다",
                 lambda: commit(S, "lib/a.dart", "// 그 묶음 워커의 정상 커밋\n", "fix"), 0, None, ("--session", "sess-1"))
    outside_case("[O2] 다른 세션의 트리를 --session 이 허용했다",
                 lambda: commit(O, "lib/a.dart", "// 남의 커밋\n", "x"), 1, "HEAD", ("--session", "sess-1"))
    outside_case("[O2] 묶음 트리 자기 변경을 «바깥» 으로 봤다",
                 lambda: commit(W, "lib/a.dart", "// 내 트리\n", "fix"), 0)
    N = os.path.join(T.sb, "repo-new")
    outside_case("[O2] 스냅샷 뒤에 새로 생긴 워크트리를 못 잡았다",
                 lambda: T.g("worktree", "add", "-q", "-b", "late/new", N), 1, "repo-new")
    T.g("worktree", "remove", "--force", N)
    T.g("branch", "-D", "late/new")

    # ── 스냅샷이 비었거나 깨졌거나 짝이 안 맞으면 «안 바뀌었다» 를 증명하지 못한다 — 빨갛다
    reset()
    snapshot()
    good = open(snap, encoding="utf-8").read()
    for label, body in (("빈 파일", ""), ("깨진 JSON", "{"), ("워크트리 0개", json.dumps({**json.loads(good), "worktrees": []}))):
        with open(snap, "w", encoding="utf-8") as fh:
            fh.write(body)
        rc, out, err = fix()
        check(f"[O2] 스냅샷이 {label} 인데 통과했다", rc == 1)
    other = json.loads(good)
    other["for_worktree"] = S
    with open(snap, "w", encoding="utf-8") as fh:
        json.dump(other, fh)
    rc, out, err = fix()
    check("[O2] 다른 묶음 트리의 스냅샷과 대조했다(G38 짝 어긋남)", rc == 1 and "짝" in err)
    gone = json.loads(good)
    gone["repo"] = os.path.join(T.sb, "nope")
    with open(snap, "w", encoding="utf-8") as fh:
        json.dump(gone, fh)
    rc, out, err = fix()
    check("[O2] 지금 워크트리 목록을 못 얻었는데 통과했다", rc == 1)
    rc, out, err = audit("check", "--before", os.path.join(T.sb, "없는.json"), "--stage", "fix",
                         "--worktree", W, "--orch", ORCH, "--base-sha", B, "--cases", "260101-a")
    check("[O2] 스냅샷 파일이 없는데 통과했다", rc == 1)
    v, al = compare_outside({"worktrees": [{"path": O, "head": "a", "entries": []}]}, {"worktrees": []}, W, [])
    check("[O2] 순수 대조 — 지금 목록이 비었는데 위반이 없다", any(x["kind"] == "worktree_removed" for x in v))
    check("[O2] 순수 판정 — 빈 스냅샷을 문제없다고 봤다", snapshot_problems({"schema": SNAP_SCHEMA, "worktrees": []}) != [])

    # ── 사용법(2) — 빈 경로·상대경로·오케스트레이터 트리·워크트리 아님·base 못 찾음·케이스 빔·허용 상대경로
    base_args = ["check", "--stage", "diagnose", "--orch", ORCH, "--base-sha", B, "--cases", "260101-a"]
    plain = os.path.join(T.sb, "plain")
    os.makedirs(plain, exist_ok=True)
    for label, wt_arg in (("빈 값", ""), ("상대경로", "repo-qa-demo"), ("오케스트레이터 트리", ORCH),
                          ("워크트리가 아닌 폴더", plain)):
        rc, out, err = audit(*base_args, "--worktree", wt_arg)
        check(f"[O2] --worktree 가 {label} 인데 2 로 거부하지 않았다", rc == 2)
    rc, out, err = audit("check", "--stage", "diagnose", "--worktree", W, "--orch", ORCH, "--base-sha", "deadbeef" * 5,
                         "--cases", "260101-a")
    check("[O2] 이 트리에 없는 base 를 2 로 거부하지 않았다", rc == 2)
    rc, out, err = audit("check", "--stage", "diagnose", "--worktree", W, "--orch", ORCH, "--base-sha", B, "--cases", "")
    check("[O2] 빈 --cases 를 2 로 거부하지 않았다(진단 자리가 0개면 모든 산출물이 위반이 된다)", rc == 2)
    rc, out, err = audit("check", "--stage", "diagnose", "--worktree", W, "--orch", ORCH, "--base-sha", B, "--cases", "../x")
    check("[O2] 케이스 id 꼴이 아닌 값(../x)을 받았다", rc == 2)
    rc, out, err = fix("--allow", "lib")
    check("[O2] 상대경로 --allow 를 받았다", rc == 2)
    rc, out, err = audit("snapshot", "--repo", "repo", "--out", snap)
    check("[O2] 상대경로 --repo 로 스냅샷을 찍었다", rc == 2)

    # ── 유도값 — base 는 장부(origin/dev@sha), 케이스는 원장(branch), 둘 다 없으면 2
    commit(W, "lib/a.dart", "// 1단계 커밋\n", "x")
    rc, out, err = audit("check", "--stage", "diagnose", "--worktree", W, "--orch", ORCH, "--ledger", ledger)
    check("[O2] 장부·원장에서 base·케이스를 못 끌어왔다(또는 그 base 로 커밋을 못 잡았다)", rc == 1 and "HEAD" in err)
    reset()
    w(W, "docs/project-guide/qa-cases/260101-b/case.md", "x\n")
    rc, out, err = audit("check", "--stage", "diagnose", "--worktree", W, "--orch", ORCH, "--ledger", ledger)
    check("[O2] 원장이 이 브랜치에 건 케이스(260101-b)의 폴더를 거부했다", rc == 0)
    w(W, "docs/project-guide/qa-cases/260101-z/case.md", "x\n")
    rc, out, err = audit("check", "--stage", "diagnose", "--worktree", W, "--orch", ORCH, "--ledger", ledger)
    check("[O2] 원장이 다른 브랜치에 건 케이스(260101-z) 폴더를 이 묶음 것으로 봤다", rc == 1 and "260101-z" in err)
    rc, out, err = audit("check", "--stage", "diagnose", "--worktree", O, "--orch", ORCH, "--ledger", ledger)
    check("[O2] 원장에 케이스가 없는 브랜치를 2 로 거부하지 않았다(set-branch 안내)", rc == 2 and "set-branch" in err)
    subprocess.run([sys.executable, reg, "remove", "--path", S], capture_output=True)
    rc, out, err = audit("check", "--stage", "diagnose", "--worktree", S, "--orch", ORCH, "--ledger", ledger)
    check("[O2] 장부에 없는 트리의 base 를 지어냈다(2 로 거부해야 한다)", rc == 2 and "--base-sha" in err)

    # ── --json — 위반도 사용법 오류도 {ok:false, code, message, hint}
    reset()
    commit(W, "lib/a.dart", "// x\n", "x")
    rc, out, err = diag("--json", proc=True)
    try:
        jo = json.loads(out)
    except ValueError:
        jo = {}
    check("[O2] --json 위반 보고가 {ok:false, code, message, hint} 꼴이 아니다",
          rc == 1 and jo.get("ok") is False and jo.get("code") == "violation" and jo.get("message") and jo.get("hint")
          and jo.get("violations"))
    rc, out, err = T.run("audit", "check", "--stage", "diagnose", "--worktree", "", "--orch", ORCH, "--base-sha", B,
                         "--cases", "260101-a", "--json", cwd=ORCH)
    try:
        jo = json.loads(out)
    except ValueError:
        jo = {}
    check("[O2] --json 사용법 오류가 {ok:false, code:usage} 꼴이 아니다",
          rc == 2 and jo.get("ok") is False and jo.get("code") == "usage" and jo.get("hint"))
    reset()


_SIDE_WRITER = r'''
import json, sys
p = sys.argv[1]
with open(p, encoding="utf-8") as fh:
    st = json.load(fh)
st.setdefault("dispatches", {})["ctx_side0000beef"] = {"branch": "fix/qa-side", "worktree": None}
st.setdefault("acked", []).append("delivery_side0000aaaa")
st.pop("pending_delivery", None)
with open(p, "w", encoding="utf-8") as fh:
    json.dump(st, fh)
'''

_LOCK_HOLDER = r'''
import importlib.util, sys, time
spec = importlib.util.spec_from_file_location("ob", sys.argv[1])
ob = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ob)
run, mark = sys.argv[2], sys.argv[3]
with ob._StateLock(run):
    open(mark + ".locked", "w").close()
    time.sleep(1.0)
    with open(mark + ".released", "w") as fh:
        fh.write(repr(time.time()))
'''

_PAR_WRITER = r'''
import copy, importlib.util, sys, time
spec = importlib.util.spec_from_file_location("ob", sys.argv[1])
ob = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ob)
run, i = sys.argv[2], sys.argv[3]
st = ob.load_state(run) or {}
base = copy.deepcopy(st)
time.sleep(0.3)                       # 모두가 옛 사본을 쥔 채로 저장하게 — 락·병합이 없으면 마지막 하나만 남는다
st.setdefault("dispatches", {})["ctx_par" + i] = {"branch": "fix/qa-par" + i, "worktree": None}
st.setdefault("acked", []).append("delivery_par" + i)
ob.save_state(run, st, base)
'''


def _st_state_lock(check, T):
    """[O3] 상태 파일 lost update — wait 가 시작할 때 읽은 사본을 폴링마다 통째로 저장해, 그 사이 worker-start·ack 가
    쓴 dispatch·acked 가 지워졌다. 락 안에서 최신 파일을 다시 읽어 병합한다."""
    R = "run_000000000107"
    sp = os.path.join(T.state, f"{R}.json")
    os.makedirs(T.state, exist_ok=True)
    with open(sp, "w", encoding="utf-8") as fh:
        json.dump({"run_id": R, "objective": "시험", "created_at": now_iso(), "baseline": True, "dispatches": {},
                   "pending_delivery": "delivery_old0000beef"}, fh)
    empty_inbox = json.dumps({"ok": True, "result": {"messages": [], "count": 0}})
    no_workers = json.dumps({"ok": True, "result": {"workers": [], "page": {"hasMore": False}}})
    # wait 가 check 를 부르는 그 순간 «다른 프로세스» 가 dispatch 를 더하고 배달을 ack 한다(pending 도 걷는다)
    T.scenario(check=[{"stdout": fixture("check_empty.json"), "side": [sys.executable, "-c", _SIDE_WRITER, sp]},
                      {"stdout": fixture("check_empty.json")}],
               inbox=[{"stdout": empty_inbox}], worker_list=[{"stdout": no_workers}])
    rc, out, err = T.run("wait", "--run", R, "--interval", "0", "--max-minutes", "0")
    st = T.state_of(R)
    check("[O3] 재현 순서(load → 다른 프로세스가 dispatch 저장 → save) 뒤 그 dispatch 가 사라졌다(lost update)",
          rc == 3 and "ctx_side0000beef" in (st.get("dispatches") or {}))
    check("[O3]   다른 프로세스가 남긴 acked 가 사라졌다", "delivery_side0000aaaa" in (st.get("acked") or []))
    check("[O3]   다른 프로세스가 걷은 pending_delivery 를 wait 의 옛 사본이 되살렸다", "pending_delivery" not in st)
    check("[O3]   wait 자기 몫(last_poll_at·empty_waits)을 안 남겼다", st.get("last_poll_at") and st.get("empty_waits") == 1)
    check("[O3] 락 파일이 상태 파일 옆(<run>.json.lock)에 없다", os.path.isfile(sp + ".lock"))

    # 두 프로세스가 아니라 여섯이 옛 사본을 쥔 채 저장해도 전부 남는다(락 + 병합)
    R2 = "run_000000000108"
    procs = [subprocess.Popen([sys.executable, "-c", _PAR_WRITER, os.path.abspath(__file__), R2, str(i)],
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) for i in range(6)]
    for p in procs:
        p.communicate(timeout=60)
    st2 = T.state_of(R2)
    check("[O3] 여섯 프로세스가 번갈아 저장했는데 dispatch 가 빠졌다(또는 저장이 실패했다)",
          all(p.returncode == 0 for p in procs)
          and sorted((st2.get("dispatches") or {}).keys()) == [f"ctx_par{i}" for i in range(6)])
    check("[O3]   acked 가 빠졌다", sorted(st2.get("acked") or []) == [f"delivery_par{i}" for i in range(6)])
    # 경합 운에 기대지 않는 락 검사 — 다른 프로세스가 락을 쥔 1초 동안 저장은 기다려야 한다
    mark = os.path.join(T.sb, "lockmark")
    holder = subprocess.Popen([sys.executable, "-c", _LOCK_HOLDER, os.path.abspath(__file__), R2, mark],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    t0 = time.monotonic()
    while not os.path.exists(mark + ".locked") and time.monotonic() - t0 < 20:
        time.sleep(0.02)
    st4, base4 = edit_state(R2)
    st4["probe"] = "락 뒤에 저장"
    save_state(R2, st4, base4)
    saved_at = time.time()
    holder.communicate(timeout=30)
    try:
        released_at = float(open(mark + ".released").read())
    except (OSError, ValueError):
        released_at = None
    check("[O3] 다른 프로세스가 락을 쥔 동안 저장이 기다리지 않았다(flock 이 빠졌다)",
          os.path.exists(mark + ".locked") and released_at is not None and saved_at >= released_at
          and T.state_of(R2).get("probe") == "락 뒤에 저장")

    # 순수 병합 — 내가 안 바꾼 칸은 최신을 지키고, 내가 바꾼 칸만 얹는다
    base = {"dispatches": {"ctx_a": {"b": 1}}, "seen": ["m1"], "pending_delivery": "d1",
            "done": {"ctx_a": [{"id": "m1"}]}, "x": 1}
    mine = copy.deepcopy(base)
    mine["dispatches"]["ctx_b"] = {"b": 2}
    mine["seen"].append("m2")
    mine["done"]["ctx_a"].append({"id": "m2"})
    mine.pop("x")
    latest = copy.deepcopy(base)
    latest["dispatches"]["ctx_c"] = {"b": 3}
    latest["seen"].append("m3")
    latest["done"]["ctx_a"].append({"id": "m3"})
    latest.pop("pending_delivery")
    m = merge_state(latest, base, mine)
    check("[O3] 병합 — 남이 더한 dispatch 를 잃거나 내가 더한 것을 안 얹었다",
          sorted((m.get("dispatches") or {}).keys()) == ["ctx_a", "ctx_b", "ctx_c"])
    check("[O3] 병합 — 목록(seen)을 합집합으로 못 이었다", m.get("seen") == ["m1", "m3", "m2"])
    check("[O3] 병합 — 둘째 층 목록(done[ctx])을 합치지 못했다",
          [x["id"] for x in (m.get("done") or {}).get("ctx_a", [])] == ["m1", "m3", "m2"])
    check("[O3] 병합 — 내가 안 바꾼 pending_delivery 로 남이 걷은 것을 되살렸다", "pending_delivery" not in m)
    check("[O3] 병합 — 내가 지운 칸(x)을 남겼다", "x" not in m)
    latest2 = copy.deepcopy(base)
    latest2["x"] = 2
    m2 = merge_state(latest2, base, mine)
    check("[O3] 병합 — 남이 바꾼 칸을 내 «지움» 이 덮었다", m2.get("x") == 2)

    # seen 은 최근 SEEN_KEEP 개로 자른다 — 그리고 inbox 창은 그 절반을 못 넘는다(잘린 id 가 다시 «새 사건» 이 되지 않게)
    R3 = "run_000000000109"
    save_state(R3, {"run_id": R3, "seen": [f"msg_{i:06d}" for i in range(SEEN_KEEP + 500)]}, None)
    s3 = T.state_of(R3).get("seen") or []
    check("[O3] seen 을 최근 N개로 자르지 않았다(또는 오래된 쪽을 남겼다)",
          len(s3) == SEEN_KEEP and s3[-1] == f"msg_{SEEN_KEEP + 499:06d}" and s3[0] == f"msg_{500:06d}")
    T.scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}],
               worker_list=[{"stdout": no_workers}])
    rc, out, err = T.run("wait", "--run", R3, "--interval", "0", "--max-minutes", "0", "--inbox-limit", "100000")
    lim = [int(c[c.index("--limit") + 1]) for c in T.calls() if c[1:2] == ["inbox"] and "--limit" in c]
    check("[O3] inbox 창을 seen 보관 수의 절반 위로 열었다(잘린 id 가 새 사건으로 돌아온다)",
          lim == [SEEN_KEEP // 2] and "줄인다" in err)


_FAKE_VALIDATOR = r'''
import json, os, sys
with open(os.environ["FAKE_VALIDATOR_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps(sys.argv[1:], ensure_ascii=False) + "\n")
rc = int(os.environ.get("FAKE_VALIDATOR_RC", "0"))
print(json.dumps({"ok": rc == 0, "verdict": "pass" if rc == 0 else "reject",
                  "problems": [] if rc == 0 else ["case_ids 가 배정과 다르다"]}, ensure_ascii=False))
sys.exit(rc)
'''


def _st_collect(check, T):
    """[O3] status·collect·release·settle — 회수 전 release 금지(S-harvest), worker_done 없이 끝난 완료(G40),
    중복·지연 worker_done, 저장 전 비밀 가리기, 결과 검증기, 상태 파일의 경로·sha256 기록, 미정산 확인."""
    R, D, D2 = "run_000000000110", "ctx_000000000101", "ctx_000000000105"
    W = T.wt
    T.g("reset", "-q", "--hard", T.base, cwd=W)
    T.g("clean", "-qfd", cwd=W)
    out_dir = os.path.join(T.sb, "round")
    os.makedirs(out_dir)
    # 가짜 비밀 — 소스에 리터럴로 두지 않고 실행 때 조립한다(gitleaks · scripts/release/api_smoke.py 의 _fake_jwt 선례)
    fake_access = "fake-access-" + "a1b2" * 4
    fake_refresh = "ey" + "J" + "hbGciOiJIUzI1NiJ9" + "." + "ey" + "JzdWIiOiJxYSJ9" + "." + "c2lnbmF0dXJlLWZha2U"
    fig = "fig" + "d_" + "FAKE" + "0123456789abcdefABCD"
    jwt_other = "ey" + "J" + "0eXAiOiJKV1Qi" + "." + "ey" + "JleHAiOjB9" + "." + "AAAAbbbbCCCC"
    plain = "전사본 고유 문장 — eyJ 로 시작하는 낱말과 figd_ 접두는 가리지 않는다. abc 도 그대로다."
    T.write(W, "config/dev.secrets.json", json.dumps({"QA_ACCESS_TOKEN": fake_access,
                                                      "QA_REFRESH_TOKEN": fake_refresh, "SHORT": "abc"}))
    subprocess.run([sys.executable, os.path.join(HERE, "worktree_registry.py"), "add", "--path", W, "--branch", "fix/qa-demo",
                    "--kind", "fix", "--base", f"origin/dev@{T.base}", "--session", "sess-1"], capture_output=True)
    sp = os.path.join(T.state, f"{R}.json")
    os.makedirs(T.state, exist_ok=True)
    with open(sp, "w", encoding="utf-8") as fh:
        json.dump({"run_id": R, "objective": "회수 시험", "created_at": now_iso(), "baseline": True, "dispatches": {
            D: {"branch": "fix/qa-demo", "worktree": W, "kind": "qa", "stage": "fix", "title": "fix/qa-demo 3단계",
                "spec_file": None, "start_ok": True}}}, fh)
    vlog = os.path.join(T.sb, "validator.log")
    validator = T.write(T.sb, "fake_worker_result.py", _FAKE_VALIDATOR)
    os.environ.update({"QA_BATCH_WORKER_RESULT": validator, "FAKE_VALIDATOR_LOG": vlog, "FAKE_VALIDATOR_RC": "0"})

    def wl(ws, ds, ts, *more):
        rows = json.loads(fixture("worker_list.json"))
        r0 = rows["result"]["workers"][0]
        r0.update({"runId": R, "workerState": ws, "dispatchStatus": ds, "terminalState": ts})
        r0["resource"]["worktreeId"] = "repo-id::" + W
        extra = []
        for d, ts2 in more:
            r = copy.deepcopy(r0)
            r.update({"dispatchId": d, "terminalState": ts2})
            extra.append(r)
        rows["result"]["workers"] = [r0, *extra]
        return json.dumps(rows)
    # worker-read 두 쪽 — 실제 응답 꼴(transcript.limited·nextCursor). 둘째 쪽에 가짜 비밀과 평범한 문장
    p1 = json.loads(_tx_page(["1단계 진단을 시작한다.", "flutter test test/feature/x/ — 통과"], "cur_0001", True))
    p2 = json.loads(_tx_page([f"토큰을 출력했다 {fake_access} 와 {fake_refresh}", f"FIGMA_TOKEN={fig}",
                              f"Authorization: Bearer {jwt_other}", plain], None, False))
    done_msg = json.loads(fixture("check_worker_done.json"))["result"]["messages"][0]   # payload.dispatchId == D

    def inbox(*msgs):
        ms = []
        for m0 in msgs:
            m = copy.deepcopy(m0)
            m.update({"run_id": R, "to_handle": f"run:{R}"})
            ms.append(m)
        return json.dumps({"ok": True, "result": {"messages": ms, "count": len(ms)}})

    def scen(ws="succeeded", ds="completed", ts="reclaimable", msgs=(), read=None):
        T.scenario(worker_list=[{"stdout": wl(ws, ds, ts)}], worker_show=[{"stdout": fixture("worker_show.json")}],
                   worker_read=read or [{"stdout": json.dumps(p1)}, {"stdout": json.dumps(p2)}],
                   inbox=[{"stdout": inbox(*msgs)}])

    def jcall(*args):
        rc, out, err = T.call(*args, "--json")
        try:
            jo = json.loads(out)
        except ValueError:
            jo = {}
        return rc, jo, err

    def collect_j():
        return jcall("collect", "--run", R, "--dispatch", D, "--out", out_dir)

    def rel(outcome, where="release"):
        r = json.loads(fixture("worker_release.json"))
        r["result"].pop("release", None)
        if where == "resource":
            r["result"]["resource"] = {"releaseState": outcome}
        else:
            r["result"][where] = outcome
        return json.dumps(r)

    def released_calls():
        return [c for c in T.calls() if c[1:2] == ["worker-release"]]

    def sha_of(p):
        with open(p, "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()

    # ── release 는 collect 뒤에만(경위 S-harvest — release 하면 터미널이 닫혀 최종 보고를 못 본다)
    T.scenario(worker_release=[{"stdout": rel("released")}])
    rc, jo, err = jcall("release", "--run", R, "--dispatch", D)
    check("[O3] collect 없이 release 했다(경위 S-harvest)",
          rc == 1 and jo.get("code") == "not_collected" and not released_calls())
    check("[O3]   거부하면서 다음에 칠 collect 명령을 안 알려 줬다", "collect --run" in (jo.get("hint") or ""))

    # ── 떠 있는 워커도 collect 는 된다 — 다만 그 collect 로는 release 하지 않는다(최종 보고가 아직 없다)
    scen("ready", "dispatched", "active")
    rc, jo, err = collect_j()
    check("[O3] 떠 있는 워커를 collect 하지 못했다", rc == 0 and jo.get("ok") is True and jo.get("seq") == 1
          and (jo.get("worker") or {}).get("settled_by_list") is False)
    T.scenario(worker_release=[{"stdout": rel("released")}])
    rc, jo, err = jcall("release", "--run", R, "--dispatch", D)
    check("[O3] 워커가 끝나기 전에 한 collect 로 release 했다(최종 보고가 빠진다)",
          rc == 1 and jo.get("code") == "not_collected" and not released_calls())

    # ── worker_done 없이 끝난 완료(G40) — 커밋은 있고, worker-list 는 끝났다고 한다
    T.write(W, "lib/a.dart", "class A { int fixed = 1; }\n")
    T.g("add", "-A", "lib", cwd=W)
    T.g("commit", "-qm", "fix: 고침", cwd=W)
    head = T.g_out("rev-parse", "HEAD", cwd=W)
    res_p = T.write(W, "build/qa-batch/result-fix.json", json.dumps(
        {"schema_version": 1, "stage": "fix", "status": "ok", "head_sha": head, "case_ids": ["260101-a", "260101-b"],
         "blocking_decisions": [], "next_action": "ready_for_gate", "cases": [{"case_id": "260101-a", "commit_sha": head}]}))
    scen()
    rc, jo, err = collect_j()
    reads = [c for c in T.calls() if c[1:2] == ["worker-read"]]
    check("[O3] worker_done 없이 끝난 완료(G40)를 collect 가 못 받았다",
          rc == 0 and jo.get("seq") == 2 and (jo.get("worker") or {}).get("settled_by_list") is True)
    check("[O3]   worker_done 이 없는데 settled 로 냈다",
          jo.get("settled") is False and any("worker_done" in r for r in jo.get("settled_reasons") or []))
    check("[O3]   transcript 둘째 쪽을 커서로 이어 읽지 않았다",
          len(reads) == 2 and "--cursor" in reads[1] and reads[1][reads[1].index("--cursor") + 1] == "cur_0001"
          and (jo.get("transcript") or {}).get("pages") == 2)
    vcalls = [json.loads(x) for x in open(vlog, encoding="utf-8")] if os.path.isfile(vlog) else []
    va = vcalls[-1] if vcalls else []

    def opt(k):
        return va[va.index(k) + 1] if k in va and va.index(k) + 1 < len(va) else None
    check("[O3] 결과 검증기(worker_result.py validate)를 계약대로 부르지 않았다",
          va[:1] == ["validate"] and opt("--result") == res_p and opt("--worktree") == W and opt("--stage") == "fix"
          and opt("--base-sha") == T.base and opt("--out") and "--json" in va)
    check("[O3]   검증 판정과 결과 요약(status·next_action)을 안 실었다",
          (jo.get("result") or {}).get("validation") == "passed" and jo["result"].get("next_action") == "ready_for_gate"
          and jo["result"].get("status") == "ok")

    # ── 늦게 온 worker_done — 다시 collect 하면 settled 가 된다(번호가 올라가고 앞 기록은 그대로)
    scen(msgs=(done_msg,))
    rc, jo, err = collect_j()
    check("[O3] 늦게 온 worker_done 을 다시 collect 했는데 settled 가 안 됐다",
          rc == 0 and jo.get("seq") == 3 and jo.get("settled") is True and (jo.get("worker_done") or {}).get("count") == 1)
    dup = copy.deepcopy(done_msg)
    dup["id"] = "msg_1e0b90d0dup1"
    scen(msgs=(done_msg, dup))
    rc, jo, err = collect_j()
    check("[O3] 중복 worker_done 을 세지 않았거나 중복이라고 적지 않았다",
          rc == 0 and (jo.get("worker_done") or {}).get("count") == 2 and jo["worker_done"].get("duplicate") is True)

    # ── 저장 전 비밀 가리기 — 양성 대조(가짜 토큰이 원문엔 있다)와 음성 대조(평범한 문장은 그대로)
    raw = json.dumps(p2, ensure_ascii=False)
    check("[O3] 양성 대조 — 시험 원문에 가짜 비밀이 없다(아래 검사가 공허하다)",
          all(s in raw for s in (fake_access, fake_refresh, fig, jwt_other)))
    files = jo.get("files") or {}
    tx = open(files["transcript.json"]["path"], encoding="utf-8").read() if "transcript.json" in files else ""
    check("[O3] 가짜 비밀(dev.secrets 값·figd_·JWT)이 저장본에 남았다",
          tx and all(s not in tx for s in (fake_access, fake_refresh, fig, jwt_other)) and REDACTED in tx)
    check("[O3] 평범한 문장까지 가렸다(음성 대조 — 짧은 값 abc·낱말 eyJ·접두 figd_)", plain in tx)
    rd = jo.get("redactions") or {}
    check("[O3] 가린 개수를 종류별로 기록하지 않았다",
          rd.get("secrets_file", 0) >= 2 and rd.get("figma_token") == 1 and rd.get("jwt", 0) >= 1
          and rd.get("secrets_source") == "loaded")
    rec = ((T.state_of(R).get("collected") or {}).get(D) or [{}])[-1]
    check("[O3] 상태 파일의 회수 기록(경로·sha256)이 디스크의 파일과 다르다",
          rec.get("files") and all(sha_of(f["path"]) == f["sha256"] for f in rec["files"].values())
          and rec.get("summary", {}).get("sha256") == sha_of(rec["summary"]["path"]))
    rc, out, err = T.call("collect", "--run", R, "--dispatch", D, "--out", out_dir)
    check("[O3] collect 출력에 전사본 본문이 실렸다(요약만 내야 오케스트레이터 문맥을 아낀다)",
          rc == 0 and plain not in out + err and len(out.strip().splitlines()) <= 8)
    check("[O3]   요약 줄에 검증 판정과 다음 명령(release)이 없다", "passed" in out and "release --run" in out)

    # ── 검증기가 거부하면 1(schema_invalid)이되 회수 기록은 남는다 · 검증기가 없으면 unavailable · 결과가 없으면 no_result
    os.environ["FAKE_VALIDATOR_RC"] = "1"
    scen(msgs=(done_msg,))
    rc, jo, err = collect_j()
    rec = ((T.state_of(R).get("collected") or {}).get(D) or [{}])[-1]
    check("[O3] 결과 검증기가 거부했는데 collect 가 0 으로 끝났다", rc == 1 and jo.get("code") == "schema_invalid")
    check("[O3]   거부돼도 회수 기록을 안 남겼다(보고문은 남아야 한다)", rec.get("validation") == "rejected")
    os.environ["FAKE_VALIDATOR_RC"] = "0"
    os.environ["QA_BATCH_WORKER_RESULT"] = os.path.join(T.sb, "없는_검증기.py")
    scen(msgs=(done_msg,))
    rc, jo, err = collect_j()
    check("[O3] 검증기 파일이 없는데 unavailable 로 적지 않았다",
          rc == 0 and (jo.get("result") or {}).get("validation") == "unavailable")
    os.environ["QA_BATCH_WORKER_RESULT"] = validator
    os.remove(res_p)
    scen(msgs=(done_msg,))
    rc, jo, err = collect_j()
    check("[O3] 결과 JSON 이 없는데 no_result 로 적지 않았다",
          rc == 0 and (jo.get("result") or {}).get("validation") == "no_result")

    # ── 거부 사유 — 접두 틀린 id(bad_id) · 이 Run 이 아닌 dispatch(not_in_run) · orca 실패(orca_failed) · 사용법(2)
    T.scenario(worker_list=[{"stdout": wl("succeeded", "completed", "reclaimable")}])
    rc, jo, err = jcall("collect", "--run", R, "--dispatch", "00000000-0000-4000-8000-000000000125", "--out", out_dir)
    check("[O3] dispatch 자리의 UUID 로 collect 했다", rc == 1 and jo.get("code") == "bad_id" and T.calls() == [])
    rc, jo, err = jcall("collect", "--run", R, "--dispatch", "ctx_000000000106", "--out", out_dir)
    check("[O3] 이 Run 의 워커가 아닌 dispatch 를 collect 했다", rc == 1 and jo.get("code") == "not_in_run")
    n0 = len((T.state_of(R).get("collected") or {}).get(D) or [])
    scen(read=[{"stdout": "Orca is not running", "rc": 1}])
    rc, jo, err = collect_j()
    recs_now = (T.state_of(R).get("collected") or {}).get(D) or []
    # 2라운드 검증 뒤 계약: transcript·auto 둘 다 못 읽으면 기록 없이 끝내지 않고(그러면 release·settle 이 영영 막힌다)
    #   «끝까지 못 읽음» 시도 기록을 남긴다. 성공으로 적지 않는다는 뜻은 그대로다
    check("[O3] worker-read 가 실패했는데 회수했다고 적었다(끝까지 못 읽은 시도 기록이어야 한다)",
          rc == 1 and jo.get("code") == "transcript_incomplete" and len(recs_now) == n0 + 1
          and recs_now[-1].get("transcript_complete") is False and recs_now[-1].get("read_failed") is True)
    scen(msgs=(done_msg,))                     # 뒤의 release 시험이 쓸, 끝까지 읽은 회수를 다시 남긴다
    collect_j()
    rc, jo, err = jcall("collect", "--run", R, "--dispatch", D, "--out", "round")
    check("[O3] 상대경로 --out 을 받았다", rc == 2)
    rc, jo, err = jcall("collect", "--run", R, "--dispatch", D, "--out", os.path.join(W, "build", "collect"))
    check("[O3] 묶음 워크트리 안을 회수 자리로 받았다(정리 때 증거가 같이 사라진다)", rc == 2)

    # ── release — released·already_released(멱등)·retained·release_pending 은 0, release_unknown 만 1
    T.scenario(worker_release=[{"stdout": rel("released")}, {"stdout": rel("already_released")}])
    rc1, out1, _ = T.call("release", "--run", R, "--dispatch", D)
    rc2, out2, _ = T.call("release", "--run", R, "--dispatch", D)
    check("[O3] collect 뒤 release 가 0 으로 끝나지 않았다", rc1 == 0 and "released" in out1 and len(released_calls()) == 2)
    check("[O3] 두 번째 release(already_released)를 실패로 봤다(멱등)", rc2 == 0 and "already_released" in out2)
    T.scenario(worker_release=[{"stdout": rel("release_unknown"), "rc": 1}])
    rc, jo, err = jcall("release", "--run", R, "--dispatch", D)
    check("[O3] release_unknown 을 실패(1 · release_unknown)로 내지 않았다", rc == 1 and jo.get("code") == "release_unknown")
    T.scenario(worker_release=[{"stdout": rel("retained", where="resource")}, {"stdout": rel("release_pending", where="outcome")}])
    rc3, out3, _ = T.call("release", "--run", R, "--dispatch", D)
    rc4, out4, _ = T.call("release", "--run", R, "--dispatch", D)
    check("[O3] retained·release_pending 을 실패로 봤다(다른 칸에 온 결과 낱말도 읽어야 한다)",
          rc3 == 0 and "retained" in out3 and rc4 == 0 and "release_pending" in out4)
    rl = (T.state_of(R).get("released") or {}).get(D) or []
    check("[O3] 상태 파일에 release 결과를 남기지 않았다",
          [x.get("outcome") for x in rl] == ["released", "already_released", "release_unknown", "retained", "release_pending"])

    # ── settle — 미수집 dispatch · reclaimable · active · release_unknown 이면 1, 다 정산되면 0, 대상 0건이면 1
    T.scenario(worker_list=[{"stdout": wl("succeeded", "completed", "released")}])
    rc, out, err = T.call("settle", "--run", R)
    check("[O3] 다 회수·release 한 Run 을 settle 이 거부했다", rc == 0)
    for ts, label in (("reclaimable", "reclaimable"), ("active", "active"), ("release_unknown", "release_unknown")):
        T.scenario(worker_list=[{"stdout": wl("succeeded", "completed", ts)}])
        rc, out, err = T.call("settle", "--run", R)
        check(f"[O3] {label} 워커가 남았는데 settle 이 통과했다", rc == 1 and label in out + err)
    T.scenario(worker_list=[{"stdout": wl("succeeded", "completed", "retained")}])
    rc, out, err = T.call("settle", "--run", R)
    check("[O3] retained(사람이 남긴 것)를 실패로 봤거나 보고하지 않았다", rc == 0 and "retained" in out + err)
    st0, base0 = edit_state(R)
    st0["dispatches"][D2] = {"branch": "fix/qa-wrong", "worktree": T.wt2, "kind": "qa", "stage": "diagnose"}
    save_state(R, st0, base0)
    T.scenario(worker_list=[{"stdout": wl("succeeded", "completed", "released", (D2, "released"))}])
    rc, jo, err = jcall("settle", "--run", R)
    check("[O3] collect 하지 않은 dispatch 를 settle 이 못 잡았다",
          rc == 1 and any(D2 in json.dumps(p, ensure_ascii=False) for p in jo.get("problems") or []))
    T.scenario(worker_list=[{"stdout": json.dumps({"ok": True, "result": {"workers": [], "page": {"hasMore": False}}})}])
    rc, jo, err = jcall("settle", "--run", "run_000000000111")
    check("[O3] 대상 0건(상태 파일·worker-list 둘 다 빔)을 정산 통과로 봤다", rc == 1 and jo.get("code") == "not_in_run")

    # ── status — 상태 파일 + worker-list 를 dispatch 별 한 줄로
    T.scenario(worker_list=[{"stdout": wl("succeeded", "completed", "released", (D2, "released"))}])
    rc, jo, err = jcall("status", "--run", R)
    rows = {r.get("dispatch"): r for r in jo.get("dispatches") or []}
    check("[O3] status 가 dispatch 의 회수·release 상태를 안 냈다",
          rc == 0 and D in rows and rows[D].get("collected", {}).get("seq") and rows[D].get("released") == "release_pending"
          and rows.get(D2, {}).get("collected") is None)
    rc, out, err = T.call("status", "--run", R)
    check("[O3] status 사람용 표에 dispatch 줄이 없다", rc == 0 and D in out and D2 in out)
    T.scenario(worker_list=[{"stdout": json.dumps({"ok": True, "result": {"workers": [], "page": {"hasMore": False}}})}])
    rc, jo, err = jcall("status", "--run", "run_000000000111")
    check("[O3] 없는 Run 의 status 를 0 으로 냈다(run id 를 다시 봐야 한다)", rc == 1 and jo.get("code") == "not_in_run")

    # ── wait 는 worker_done 을 dispatch 별로 적고, ack 는 회수 전인 worker_done 이 든 배달이면 경고한다
    d2done = copy.deepcopy(json.loads(fixture("check_worker_done.json")))
    d2done["result"]["runId"] = R
    m = d2done["result"]["messages"][0]
    m.update({"id": "msg_000000000109", "run_id": R, "to_handle": f"run:{R}"})
    m["payload"] = json.dumps({"dispatchId": D2, "outcome": "succeeded"})
    T.scenario(check=[{"stdout": json.dumps(d2done)}], inbox=[{"stdout": inbox()}],
               worker_list=[{"stdout": wl("succeeded", "completed", "released", (D2, "reclaimable"))}])
    rc, out, err = T.run("wait", "--run", R, "--interval", "0", "--max-minutes", "0")
    done = (T.state_of(R).get("done") or {}).get(D2) or []
    check("[O3] wait 가 worker_done 을 dispatch 별로 안 적었다", rc == 0 and [x.get("id") for x in done] == ["msg_000000000109"])
    check("[O3]   wait 의 완료 안내가 collect → release 를 말하지 않는다", "collect --run" in out and "release --run" in out)
    ok_ack = json.dumps({"id": "a1", "ok": True, "result": {"acknowledged": "x", "messages": []}})
    T.scenario(check=[{"stdout": json.dumps(d2done)}], check_ack=[{"stdout": ok_ack}])
    rc, out, err = T.call("ack", "--run", R, "--delivery", "delivery_000000000103")
    check("[O3] 회수 전인 worker_done 이 든 배달을 경고 없이 ack 했다", rc == 0 and D2 in err and "collect" in err)
    os.remove(os.path.join(W, "config", "dev.secrets.json"))


def _st_codex_start(check, T):
    branch = "fix/qa-demo"
    model = "gpt-6.2-sol"

    def start(n, text_stage, requested_stage, patch=None, kind="dev"):
        run = f"run_c0de0000{n:04x}"
        dispatch = f"ctx_c0de0000{n:04x}"
        path = T.write(T.sb, f"codex-{n}.md",
                       f"워크트리: {T.wt}\n묶음: B0\n브랜치: {branch}\n트랙: x/y\n단계: {text_stage}\n")
        r = json.loads(_receipt_at(T.wt))
        r["result"].update(runId=run, dispatchId=dispatch)
        for launch in r["result"]["launch"].values():
            launch.update(agent="codex", model=model, effort="high")
        if patch:
            patch(r["result"])
        T.scenario(worker_start=[{"stdout": json.dumps(r)}])
        args = ["worker-start", "--kind", kind, "--run", run, "--spec-file", path, "--branch", branch,
                "--title", "Codex 단계 시험", "--agent", "codex", "--model", model, "--effort", "high"]
        if requested_stage:
            args += ["--dev-stage", requested_stage]
        return run, dispatch, args, T.call(*args)

    for i, stage in enumerate(DEV_STAGES, 1):
        run, d, args, (rc, out, err) = start(i, stage + " 계획", stage)
        calls = T.calls()
        rec = T.state_of(run).get("dispatches", {}).get(d, {})
        check(f"Codex {stage}: 전체 영수증으로 시작", rc == 0 and out.strip() == d and len(calls) == 1 and "--full" in calls[0]
              and rec.get("agent") == "codex" and rec.get("stage") == stage and rec.get("start_ok") is True)
        rc, out, err = T.call(*args)
        check(f"Codex {stage}: 살아 있는 워커를 중복 실행하지 않는다", rc == 1 and not out and len(T.calls()) == 1)
    for i, requested, actual in ((4, "P1", "P2"), (5, "P2", "P6"), (6, "P6", "P1")):
        _, _, _, (rc, out, err) = start(i, actual, requested)
        check(f"Codex {requested}: spec {actual} 이면 Orca 호출 전 거부", rc == 1 and "--dev-stage" in err and T.calls() == [])
    _, _, _, (rc, _, err) = start(7, "P1", "P1", kind="qa")
    check("QA에 --dev-stage 거부", rc == 2 and "--kind dev" in err and T.calls() == [])
    _, _, _, (rc, _, _) = start(8, "P2", None)
    check("개발 기존 호출은 명시 단계 없이 spec의 단계로 실행", rc == 0 and len(T.calls()) == 1)

    def bad_agent(side, value):
        def mutate(r):
            if value is None:
                r["launch"][side].pop("agent")
            else:
                r["launch"][side]["agent"] = value
        return mutate

    for i, (side, value) in enumerate((("requested", "claude"), ("effective", "claude"),
                                      ("requested", None), ("effective", None)), 9):
        run, d, args, (rc, out, err) = start(i, "P1", "P1", bad_agent(side, value))
        rec = T.state_of(run).get("dispatches", {}).get(d, {})
        check(f"Codex {side} agent {value!r} 거부", rc == 1 and not out and f"launch.{side}.agent" in err
              and rec.get("start_ok") is False and d in err)
        rc, _, err = T.call(*args)
        check(f"Codex {side} agent {value!r} 미확인 워커 중복 차단", rc == 1 and len(T.calls()) == 1
              and "다시 띄우지 마라" in err)
    _, _, args, (rc, _, _) = start(13, "P1", "P1", lambda r: r.pop("dispatchId"))
    retry_rc, _, _ = T.call(*args)
    check("dispatch ID 없는 시작 후에도 중복 차단", rc == 1 and retry_rc == 1 and len(T.calls()) == 1)


def _st_role(check, T):
    """[O4] worker-start --role diagnose|fix — 모델·effort 를 roles.json 에서 읽는다. 다르게 주면 --experiment 가 있어야
    하고, dispatch 기록에 role·experiment·override_of 를 남긴다. --role 없는 옛 호출과 영수증 대조는 그대로다."""
    R = "run_000000000101"
    roles = T.write(T.sb, "roles.json", json.dumps({"schema_version": 1, "roles": {
        "diagnose": {"runtime": "orca", "model": "claude-opus-5-5", "model_alias": "opus", "effort": "xhigh",
                     "agent_file": ".claude/agents/qa-batch-fixer.md", "decided_by": "시험", "decided_on": "2026-01-01", "note": ""},
        "fix": {"runtime": "orca", "model": "claude-opus-5-5", "model_alias": "opus", "effort": "max",
                "agent_file": ".claude/agents/qa-batch-fixer.md", "decided_by": "시험", "decided_on": "2026-01-01", "note": ""}}}))
    os.environ["QA_BATCH_ROLES"] = roles
    spec1 = T.spec("spec-role-1.md", T.wt)
    spec3 = T.spec("spec-role-3.md", T.wt, stage="3(수정 — 결정대로 고치고 회귀 테스트로 잠근다)")

    def receipt(model, effort):
        r = json.loads(_receipt_at(T.wt))
        r["result"]["launch"]["effective"].update({"model": model, "effort": effort})
        return json.dumps(r)

    def start(spec, *extra):
        rc, out, err = T.run("worker-start", "--run", R, "--spec-file", spec, "--branch", "fix/qa-demo",
                             "--title", "fix/qa-demo 역할 시험", *extra)
        if rc == 0:
            T.worker_released(R, out.strip())
        return rc, out, err

    def sent(flag):
        c = next((c for c in T.calls() if c[1:2] == ["worker-start"]), [])
        return c[c.index(flag) + 1] if flag in c else None

    def rec():
        return (T.state_of(R).get("dispatches") or {}).get("ctx_000000000101") or {}

    T.scenario(worker_start=[{"stdout": receipt("claude-opus-5-5", "xhigh")}])
    rc, out, err = start(spec1, "--role", "diagnose")
    check("[O4] --role diagnose 가 roles.json 의 모델·effort 로 띄우지 않았다",
          rc == 0 and sent("--model") == "claude-opus-5-5" and sent("--effort") == "xhigh")
    r0 = rec()
    check("[O4]   dispatch 기록에 role·stage 를 안 남겼다(실험 아님 · override_of 없음)",
          r0.get("role") == "diagnose" and r0.get("stage") == "diagnose" and r0.get("experiment") is None
          and r0.get("override_of") is None and r0.get("model") == "claude-opus-5-5" and r0.get("effort") == "xhigh")
    T.scenario(worker_start=[{"stdout": receipt("claude-opus-5-5", "max")}])
    rc, out, err = start(spec3, "--role", "fix")
    check("[O4] --role fix 가 fix 역할 값(effort max)으로 띄우지 않았다", rc == 0 and sent("--effort") == "max")
    T.scenario(worker_start=[{"stdout": receipt("claude-opus-5-5", "xhigh")}])
    rc, out, err = start(spec1, "--role", "fix")
    check("[O4] spec 의 «단계 : 1» 인데 --role fix 로 띄웠다(역할과 단계가 갈린다)", rc == 1 and T.calls() == [])
    rc, out, err = start(spec1, "--role", "diagnose", "--model", "claude-sonnet-4-5")
    check("[O4] roles.json 과 다른 --model 을 --experiment 없이 받았다", rc == 2 and T.calls() == [] and "--experiment" in err)
    rc, out, err = start(spec1, "--role", "diagnose", "--effort", "max")
    check("[O4] roles.json 과 다른 --effort 를 --experiment 없이 받았다",
          rc == 2 and T.calls() == [] and "--experiment" in err and "max" in err)
    T.scenario(worker_start=[{"stdout": receipt("claude-sonnet-4-5", "xhigh")}])
    rc, out, err = start(spec1, "--role", "diagnose", "--model", "claude-sonnet-4-5", "--experiment", "sonnet-diag-261017")
    r1 = rec()
    check("[O4] --experiment 를 준 비교 실험을 못 띄웠다", rc == 0 and sent("--model") == "claude-sonnet-4-5"
          and sent("--effort") == "xhigh")
    check("[O4]   실험 라벨과 원래 값(override_of)을 dispatch 기록에 안 남겼다",
          r1.get("experiment") == "sonnet-diag-261017"
          and r1.get("override_of") == {"model": "claude-opus-5-5", "effort": "xhigh"} and r1.get("role") == "diagnose")
    T.scenario(worker_start=[{"stdout": receipt("claude-opus-5-5", "xhigh")}])
    rc, out, err = start(spec1, "--role", "fix", "--model", "claude-opus-5-5", "--effort", "xhigh", "--experiment", "x")
    check("[O4] 실험이어도 역할·단계 어긋남은 막아야 한다", rc == 1 and T.calls() == [])
    T.scenario(worker_start=[{"stdout": receipt("claude-opus-5-5", "xhigh")}])
    rc, out, err = start(spec1, "--model", "claude-opus-5-5", "--effort", "xhigh")
    check("[O4] --role 없는 옛 호출(--model·--effort)이 깨졌다", rc == 0 and rec().get("role") is None)
    T.scenario(worker_start=[{"stdout": receipt("claude-opus-5-5", "xhigh")}])
    rc, out, err = start(spec1)
    check("[O4] --role 도 --model 도 없는데 띄웠다(Orca 가 조용히 기본값으로 돈다)",
          rc == 2 and T.calls() == [] and "--role" in err)
    rc, out, err = start(spec1, "--model", "claude-opus-5-5")
    check("[O4] --role 없이 --effort 를 빠뜨렸는데 띄웠다", rc == 2 and T.calls() == [] and "--effort" in err)
    rc, out, err = T.run("worker-start", "--run", R, "--spec-file", spec1, "--branch", "fix/qa-demo", "--title", "t",
                         "--role", "diagnose", "--kind", "dev")
    check("[O4] --kind dev 에 qa 역할(--role)을 받았다", rc == 2 and T.calls() == [] and "--kind dev" in err)
    T.scenario(worker_start=[{"stdout": receipt("claude-opus-5-5", "xhigh")}])
    rc, out, err = start(spec3, "--role", "fix")
    check("[O4] 영수증의 실제 effort(xhigh)가 역할 값(max)과 다른데 통과했다(영수증 대조는 그대로)",
          rc == 1 and "다르다" in err)
    for label, body in (("없는 roles.json", None), ("역할이 빠진 roles.json", {"schema_version": 1, "roles": {"fix": {}}}),
                        ("모델이 빈 역할", {"schema_version": 1, "roles": {"diagnose": {"model": "", "effort": "xhigh"}}}),
                        ("schema_version 이 다른 roles.json", {"schema_version": 2, "roles": {}})):
        p = os.path.join(T.sb, "roles-bad.json")
        if body is None:
            if os.path.exists(p):
                os.remove(p)
        else:
            with open(p, "w", encoding="utf-8") as fh:
                json.dump(body, fh)
        os.environ["QA_BATCH_ROLES"] = p
        T.scenario(worker_start=[{"stdout": receipt("claude-opus-5-5", "xhigh")}])
        rc, out, err = start(spec1, "--role", "diagnose")
        check(f"[O4] {label} 로 띄웠다(역할 값을 모르면 멈춘다)", rc == 1 and T.calls() == [] and "roles.json" in err)
    os.environ["QA_BATCH_ROLES"] = roles


def _tx_page(texts, nxt=None, limited=False, content_complete=True, clipping=(), marker=True, messages=None):
    """worker-read 한 쪽 — 실제 응답 꼴(fixtures/orca/worker_read_transcript.json)에 메시지와 쪽 표지만 바꿔 끼운다.

    marker=False 는 «쪽 표지를 못 읽는 꼴» 이다(transcript 칸 없이 메시지만 위에 있다)."""
    r = json.loads(fixture("worker_read_transcript.json"))
    res = r["result"]
    res["contentComplete"] = content_complete
    res["clipping"] = list(clipping)
    res["warnings"] = ["Older transcript messages were omitted from the bounded archive."] if clipping else []
    msgs = messages if messages is not None else [
        {"id": f"msg-fake-{i:04d}", "role": "assistant", "source": "transcript", "timestamp": "2026-10-17T01:00:00Z",
         "blocks": [{"type": "text", "text": t}]} for i, t in enumerate(texts)]
    t = res["transcript"]
    t.update({"messages": msgs, "nextCursor": nxt, "limited": limited,
              "returnedMessageCount": len(msgs) if isinstance(msgs, list) else 0})
    if not marker:
        res.pop("transcript")
        res["messages"] = msgs
    return json.dumps(r, ensure_ascii=False)


def _st_transcript(check, T):
    """[H1] collect 가 전사본을 끝까지 읽나 — 실제 worker-read 응답에는 hasMore 가 없고, 다음 쪽 표지는
    transcript.limited·transcript.nextCursor, 행은 transcript.messages 다. 예전 판은 hasMore 만 봐서 첫 쪽만 저장하고
    «끝(end)» 으로 적었다 — 긴 전사본이면 끝에 있는 최종 보고가 빠진 채 release 가 열린다(경위 S-harvest)."""
    R, D = "run_000000000112", "ctx_000000000101"
    W = T.wt
    out_dir = os.path.join(T.sb, "round-tx")
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(T.state, exist_ok=True)
    subprocess.run([sys.executable, os.path.join(HERE, "worktree_registry.py"), "add", "--path", W, "--branch", "fix/qa-demo",
                    "--kind", "fix", "--base", f"origin/dev@{T.base}", "--session", "sess-1"], capture_output=True)
    with open(os.path.join(T.state, f"{R}.json"), "w", encoding="utf-8") as fh:
        json.dump({"run_id": R, "objective": "전사본 시험", "created_at": now_iso(), "baseline": True, "dispatches": {
            D: {"branch": "fix/qa-demo", "worktree": W, "kind": "qa", "stage": "fix", "start_ok": True}}}, fh)
    os.environ["QA_BATCH_WORKER_RESULT"] = os.path.join(T.sb, "없는_검증기.py")
    res_p = os.path.join(W, "build", "qa-batch", "result-fix.json")
    if os.path.exists(res_p):
        os.remove(res_p)
    rows = json.loads(fixture("worker_list.json"))
    r0 = rows["result"]["workers"][0]
    r0.update({"runId": R, "workerState": "succeeded", "dispatchStatus": "completed", "terminalState": "reclaimable"})
    rows["result"]["workers"] = [r0]
    released = json.dumps({"ok": True, "result": {"dispatchId": D, "release": "released"}})
    empty_inbox = json.dumps({"ok": True, "result": {"messages": [], "count": 0}})

    def scen(*pages):
        T.scenario(worker_list=[{"stdout": json.dumps(rows)}], worker_show=[{"stdout": fixture("worker_show.json")}],
                   worker_read=[{"stdout": p} for p in pages], inbox=[{"stdout": empty_inbox}],
                   worker_release=[{"stdout": released}])

    def jcall(*args):
        rc, out, err = T.call(*args, "--json")
        try:
            jo = json.loads(out)
        except ValueError:
            jo = {}
        return rc, jo, err

    def collect(*extra):
        return jcall("collect", "--run", R, "--dispatch", D, "--out", out_dir, "--limit", "3", *extra)

    def tx(jo):
        return jo.get("transcript") or {}

    def reads():
        return [c for c in T.calls() if c[1:2] == ["worker-read"]]

    def releases():
        return [c for c in T.calls() if c[1:2] == ["worker-release"]]

    final = "최종 보고 — 고친 것 lib/a.dart · 돌린 테스트 test/a_test.dart(가짜)"
    scen(_tx_page(["a1", "a2", "a3"], "owr1_c1", True), _tx_page(["b1", "b2", "b3"], "owr1_c2", True),
         _tx_page([final], None, False))
    rc, jo, err = collect()
    rd = reads()
    cursors = [c[c.index("--cursor") + 1] for c in rd if "--cursor" in c]
    check("[H1] 실제 꼴(transcript.limited·nextCursor) 전사본의 다음 쪽을 안 따라갔다(첫 쪽만 저장)",
          len(rd) == 3 and cursors == ["owr1_c1", "owr1_c2"])
    stored = ""
    if "transcript.json" in (jo.get("files") or {}):
        stored = open(jo["files"]["transcript.json"]["path"], encoding="utf-8").read()
    check("[H1]   전사본 끝의 최종 보고를 저장하지 않았다", final in stored)
    check("[H1]   행 수를 transcript.messages 에서 세지 않았다", tx(jo).get("rows") == 7)
    check("[H1]   끝까지 읽었는데 complete 로 적지 않았다", rc == 0 and tx(jo).get("complete") is True)
    T.scenario(worker_release=[{"stdout": released}])
    rc, jr, err = jcall("release", "--run", R, "--dispatch", D)
    check("[H1] 끝까지 읽은 collect 뒤 release 가 안 됐다(양성 대조)", rc == 0 and len(releases()) == 1)

    def incomplete(name, *pages, extra=()):
        scen(*pages)
        rc, jo, err = collect(*extra)
        ok = rc == 1 and jo.get("code") == "transcript_incomplete" and tx(jo).get("complete") is False
        T.scenario(worker_release=[{"stdout": released}])
        rc2, jr, err2 = jcall("release", "--run", R, "--dispatch", D)
        check(name, ok and rc2 == 1 and jr.get("code") == "not_collected" and not releases()
              and "--limit" in (jr.get("hint") or ""))
        return jo
    jo = incomplete("[H1] 쪽 표지를 못 읽었는데 한 쪽이 --limit 만큼 꽉 찬 전사본으로 release 했다(경위 S-harvest)",
                    _tx_page(["x1", "x2", "x3"], marker=False))
    check("[H1]   그 사유를 회수 기록에 남기지 않았다", any("--limit" in r or "꽉" in r for r in tx(jo).get("why") or []))
    incomplete("[H1] 쪽 상한(page_cap)에서 멈춘 전사본으로 release 했다",
               *[_tx_page(["p1", "p2", "p3"], f"owr1_p{i}", True) for i in range(5)], extra=("--max-pages", "3"))
    incomplete("[H1] 같은 커서가 되풀이된(cursor_repeat) 전사본으로 release 했다",
               _tx_page(["r1", "r2", "r3"], "owr1_r1", True), _tx_page(["r4", "r5", "r6"], "owr1_r1", True))
    incomplete("[H1] 다음 쪽이 있다(limited)면서 커서가 없는 전사본으로 release 했다",
               _tx_page(["n1", "n2", "n3"], None, True))
    incomplete("[H1] 행 수를 셀 수 없는(messages 가 목록이 아님) 전사본으로 release 했다",
               _tx_page([], None, False, messages="깨진 칸"))

    scen(_tx_page(["s1"], marker=False))
    rc, jo, err = collect()
    check("[H1] 쪽 표지가 없어도 --limit 보다 덜 찬 한 쪽은 끝으로 봐야 한다", rc == 0 and tx(jo).get("complete") is True)
    scen(_tx_page(["l1", "l2", "l3"], "owr1_l1", True), _tx_page([final], "owr1_l2", True), _tx_page([], "owr1_l3", True))
    rc, jo, err = collect()
    check("[H1] 마지막 쪽에도 limited·커서가 붙는 꼴에서 뒤의 빈 쪽을 끝으로 못 알아봤다(release 가 영영 막힌다)",
          rc == 0 and tx(jo).get("complete") is True and tx(jo).get("rows") == 4 and len(reads()) == 3)
    clip = ("message_limit", "message_limit_or_scan_window", "transcript_payload")
    scen(_tx_page(["o1", final], None, False, content_complete=False, clipping=clip))
    rc, jo, err = collect()
    check("[H1] Orca 보관본이 덜어 낸 전사본(contentComplete=false)을 막았다 — 기록·경고만 해야 한다",
          rc == 0 and tx(jo).get("complete") is True and tx(jo).get("archive_complete") is False
          and tx(jo).get("clipping") == list(clip))
    scen(_tx_page(["o2"], None, False, content_complete=False, clipping=clip))
    rc, out, err = T.call("collect", "--run", R, "--dispatch", D, "--out", out_dir, "--limit", "3")
    check("[H1]   보관본이 덜어 냈다는 경고를 요약에 안 냈다", rc == 0 and "덜어" in out + err)
    T.scenario(worker_release=[{"stdout": released}])
    rc, jr, err = jcall("release", "--run", R, "--dispatch", D)
    check("[H1]   보관본이 덜어 낸 것만으로 release 를 막았다", rc == 0)
    st, base = edit_state(R)
    st.setdefault("collected", {}).setdefault(D, []).append({"seq": 99, "worker_settled": True, "validation": "no_result"})
    save_state(R, st, base)
    T.scenario(worker_release=[{"stdout": released}])
    rc, jr, err = jcall("release", "--run", R, "--dispatch", D)
    check("[H1] 전사본을 끝까지 읽었는지 적히지 않은 회수 기록으로 release 했다", rc == 1 and jr.get("code") == "not_collected")


def _st_result_types(check, T):
    """[H2] 결과 JSON 의 자료형이 틀리면 collect 가 TypeError 로 죽었다(`"blocking_decisions": 3` 의 len() 등). 파일은 쓴 뒤라
    상태 기록 없이 죽고, 다시 해도 같은 값에서 죽으며, release 는 not_collected 로 막혔다.
    요약에 쓰는 칸을 자료형으로 가드하고, 어긋나면 schema_invalid(1)로 내되 회수 기록은 남긴다. 가짜 검증기는 통과(0)를
    내게 둔다 — 검증기와 상관없이 collect 자신이 막아야 한다."""
    R, D = "run_000000000113", "ctx_000000000101"
    W = T.wt
    out_dir = os.path.join(T.sb, "round-types")
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(T.state, exist_ok=True)
    subprocess.run([sys.executable, os.path.join(HERE, "worktree_registry.py"), "add", "--path", W, "--branch", "fix/qa-demo",
                    "--kind", "fix", "--base", f"origin/dev@{T.base}", "--session", "sess-1"], capture_output=True)
    with open(os.path.join(T.state, f"{R}.json"), "w", encoding="utf-8") as fh:
        json.dump({"run_id": R, "objective": "자료형 시험", "created_at": now_iso(), "baseline": True, "dispatches": {
            D: {"branch": "fix/qa-demo", "worktree": W, "kind": "qa", "stage": "fix", "start_ok": True}}}, fh)
    validator = T.write(T.sb, "fake_worker_result_types.py", _FAKE_VALIDATOR)
    os.environ.update({"QA_BATCH_WORKER_RESULT": validator, "FAKE_VALIDATOR_LOG": os.path.join(T.sb, "validator-types.log"),
                       "FAKE_VALIDATOR_RC": "0"})
    rows = json.loads(fixture("worker_list.json"))
    r0 = rows["result"]["workers"][0]
    r0.update({"runId": R, "workerState": "succeeded", "dispatchStatus": "completed", "terminalState": "reclaimable"})
    rows["result"]["workers"] = [r0]
    head = T.g_out("rev-parse", "HEAD", cwd=W)
    res_p = os.path.join(W, "build", "qa-batch", "result-fix.json")
    good = {"schema_version": 1, "stage": "fix", "status": "ok", "head_sha": head, "case_ids": ["260101-a"],
            "blocking_decisions": [], "next_action": "ready_for_gate", "cases": [{"case_id": "260101-a", "commit_sha": head}]}

    def scen():
        T.scenario(worker_list=[{"stdout": json.dumps(rows)}], worker_show=[{"stdout": fixture("worker_show.json")}],
                   worker_read=[{"stdout": _tx_page(["끝 보고(가짜)"], None, False)}],
                   inbox=[{"stdout": json.dumps({"ok": True, "result": {"messages": [], "count": 0}})}],
                   worker_release=[{"stdout": json.dumps({"ok": True, "result": {"dispatchId": D, "release": "released"}})}])

    def put_result(obj):
        T.write(W, "build/qa-batch/result-fix.json", obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False))

    def n_recs():
        return len((T.state_of(R).get("collected") or {}).get(D) or [])

    def jcollect():
        rc, out, err = T.call("collect", "--run", R, "--dispatch", D, "--out", out_dir, "--json")
        try:
            jo = json.loads(out)
        except ValueError:
            jo = {}
        return rc, jo, err

    put_result(good)
    scen()
    rc, jo, err = jcollect()
    check("[H2] 자료형이 맞는 결과 JSON(양성 대조)을 거부했다",
          rc == 0 and (jo.get("result") or {}).get("validation") == "passed" and (jo.get("result") or {}).get("blocking") == 0)
    bad = (("blocking_decisions 가 숫자", {**good, "blocking_decisions": 3}),
           ("case_ids 가 숫자", {**good, "case_ids": 5}),
           ("cases 가 숫자", {**good, "cases": 7}),
           ("cases[0].commit_sha 가 숫자", {**good, "cases": [{"case_id": "260101-a", "commit_sha": 12345}]}),
           ("status 가 객체", {**good, "status": {"x": 1}}),
           ("결과 JSON 이 배열", [1, 2]),
           ("결과 JSON 이 JSON 이 아님", "{ 깨진"))
    for label, obj in bad:
        put_result(obj)
        before = n_recs()
        scen()
        rc, jo, err = jcollect()
        rec = ((T.state_of(R).get("collected") or {}).get(D) or [{}])[-1]
        check(f"[H2] {label} 인 결과 JSON 에서 collect 가 schema_invalid(1)로 끝나지 않았다(터졌거나 통과)",
              rc == 1 and jo.get("code") == "schema_invalid" and "Traceback" not in err)
        check(f"[H2]   {label} — 회수 기록을 남기지 않았다(검증 판정 rejected · 어긋난 칸)",
              n_recs() == before + 1 and rec.get("validation") == "rejected" and rec.get("type_problems"))
    put_result({**good, "case_ids": 5})
    scen()
    rc, out, err = T.call("collect", "--run", R, "--dispatch", D, "--out", out_dir)
    check("[H2] 사람용 요약을 찍다 case_ids 자료형에서 터졌다", rc == 1 and "Traceback" not in err and "schema_invalid" not in err
          and "case_ids" in out + err)
    # 회수 기록이 하나도 없는 새 Run — 터지던 값으로 처음 회수한 뒤에도 release 가 not_collected 로 막히면 안 된다
    R2 = "run_000000000114"
    with open(os.path.join(T.state, f"{R2}.json"), "w", encoding="utf-8") as fh:
        json.dump({"run_id": R2, "objective": "자료형 시험 2", "created_at": now_iso(), "baseline": True, "dispatches": {
            D: {"branch": "fix/qa-demo", "worktree": W, "kind": "qa", "stage": "fix", "start_ok": True}}}, fh)
    rows["result"]["workers"][0]["runId"] = R2
    put_result({**good, "blocking_decisions": 3})
    scen()
    rc, out, err = T.call("collect", "--run", R2, "--dispatch", D, "--out", out_dir, "--json")
    scen()
    rc2, out2, err2 = T.call("release", "--run", R2, "--dispatch", D)
    check("[H2] 자료형이 틀린 결과로 처음 회수한 뒤 release 가 not_collected 로 막혔다(회수 기록은 남아야 한다)",
          rc == 1 and rc2 == 0 and "released" in out2)
    os.remove(res_p)


def _term_page(kind, lines, nxt=None, limited=None):
    """터미널 갈래 한 쪽 — kind=archived(해제된 보관본 · lUr) | live(살아 있는 워커의 대체 출력 · sKr)."""
    r = json.loads(fixture(f"worker_read_terminal_{kind}.json"))
    t = r["result"]["terminal"]
    t.update({"tail": list(lines), "returnedLineCount": len(lines)})
    if kind == "archived":
        t["nextCursor"] = nxt
        r["result"]["cursor"] = nxt
    else:
        t["limited"] = bool(limited)
    return json.dumps(r, ensure_ascii=False)


def _st_read_fallback(check, T):
    """[R2] collect 가 --source transcript 만 요청해, Orca 가 transcript_required 를 던지면(세션이 없거나 전사본이 없거나,
    해제된 워커의 보관본이 터미널 출력뿐이면) 회수 기록 없이 orca_failed 로 끝났다. release 는 not_collected, settle 은
    «collect 하지 않았다» 로 영영 막혔다. 그래서 auto 로 한 번 더 읽고, 그래도
    못 읽으면 사유를 기록하고 사람이 사유를 적는 탈출구로만 release 한다. 같은 자리의 50행 상한과 끝 모양도 잠근다."""
    R, D = "run_000000000115", "ctx_000000000101"
    W = T.wt
    out_dir = os.path.join(T.sb, "round-fallback")
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(T.state, exist_ok=True)
    subprocess.run([sys.executable, os.path.join(HERE, "worktree_registry.py"), "add", "--path", W, "--branch", "fix/qa-demo",
                    "--kind", "fix", "--base", f"origin/dev@{T.base}", "--session", "sess-1"], capture_output=True)
    os.environ["QA_BATCH_WORKER_RESULT"] = os.path.join(T.sb, "없는_검증기.py")
    res_p = os.path.join(W, "build", "qa-batch", "result-fix.json")
    if os.path.exists(res_p):
        os.remove(res_p)
    rows = json.loads(fixture("worker_list.json"))
    r0 = rows["result"]["workers"][0]
    r0.update({"runId": R, "workerState": "succeeded", "dispatchStatus": "completed", "terminalState": "reclaimable"})
    rows["result"]["workers"] = [r0]
    empty_inbox = json.dumps({"ok": True, "result": {"messages": [], "count": 0}})
    released = json.dumps({"ok": True, "result": {"dispatchId": D, "state": "released", "processAction": "closed_agent_terminal"}})
    tx_req = {"stdout": fixture("worker_read_transcript_required.json"), "rc": 1}
    final = "최종 보고 — 고친 것과 돌린 테스트(가짜)"

    def fresh_state():
        with open(os.path.join(T.state, f"{R}.json"), "w", encoding="utf-8") as fh:
            json.dump({"run_id": R, "objective": "대체 읽기 시험", "created_at": now_iso(), "baseline": True, "dispatches": {
                D: {"branch": "fix/qa-demo", "worktree": W, "kind": "qa", "stage": "fix", "start_ok": True}}}, fh)

    def scen(*reads, show=None, ts="reclaimable"):
        r0["terminalState"] = ts
        T.scenario(worker_list=[{"stdout": json.dumps(rows)}],
                   worker_show=[show or {"stdout": fixture("worker_show.json")}],
                   worker_read=list(reads), inbox=[{"stdout": empty_inbox}], worker_release=[{"stdout": released}])

    def jcall(*args):
        rc, out, err = T.call(*args, "--json")
        try:
            jo = json.loads(out)
        except ValueError:
            jo = {}
        return rc, jo, err

    def collect(*extra):
        return jcall("collect", "--run", R, "--dispatch", D, "--out", out_dir, *extra)

    def reads():
        return [c for c in T.calls() if c[1:2] == ["worker-read"]]

    def opt(c, k):
        return c[c.index(k) + 1] if k in c else None

    def releases():
        return [c for c in T.calls() if c[1:2] == ["worker-release"]]

    def tx(jo):
        return jo.get("transcript") or {}

    # ── transcript_required 면 auto 로 한 번 더 — 해제된 터미널 보관본은 처음부터, nextCursor 가 null 일 때까지 이어 읽는다
    fresh_state()
    scen(tx_req, {"stdout": _term_page("archived", ["l1", "l2"], "owr1_ta1")}, {"stdout": _term_page("archived", [final])})
    rc, jo, err = collect()
    rd = reads()
    check("[R2] transcript_required 에서 --source auto 로 다시 읽지 않았다(회수 기록 없이 orca_failed 로 끝났다)",
          rc == 0 and [opt(c, "--source") for c in rd] == ["transcript", "auto", "auto"])
    check("[R2]   터미널 보관본의 다음 쪽(terminal.nextCursor)을 이어 읽지 않았다",
          opt(rd[-1], "--cursor") == "owr1_ta1" if rd else False)
    check("[R2]   어느 source 로 회수했는지 안 남겼다(요청 auto · 받은 terminal · transcript 오류)",
          tx(jo).get("source") == "auto" and tx(jo).get("sources") == ["terminal"]
          and "transcript_required" in (tx(jo).get("transcript_error") or ""))
    stored = open(jo["files"]["transcript.json"]["path"], encoding="utf-8").read() if "transcript.json" in (jo.get("files") or {}) else ""
    check("[R2]   끝까지 읽은 터미널 출력을 complete 로 적지 않았거나 마지막 줄을 안 남겼다",
          tx(jo).get("complete") is True and tx(jo).get("rows") == 3 and final in stored)
    rc, jr, err = jcall("release", "--run", R, "--dispatch", D)
    check("[R2]   터미널 보관본으로 끝까지 회수했는데 release 가 막혔다", rc == 0 and len(releases()) == 1)

    # ── 살아 있는 워커의 터미널 대체 출력 — limited=true 면 앞부분이 빠진 것(최근 줄만)이라 «끝까지 못 읽음» 이다
    fresh_state()
    scen(tx_req, {"stdout": _term_page("live", ["(가짜) 마지막 화면"], limited=True)})
    rc, jo, err = collect()
    check("[R2] 앞부분이 빠진(limited) 살아 있는 터미널 출력을 끝까지 읽었다고 적었다",
          rc == 1 and jo.get("code") == "transcript_incomplete" and tx(jo).get("complete") is False and len(reads()) == 2)
    rc, jr, err = jcall("release", "--run", R, "--dispatch", D)
    hint = jr.get("hint") or ""
    check("[R2]   그 회수로 release 했다(탈출구 없이)", rc == 1 and jr.get("code") == "not_collected" and not releases()
          and "끝까지" in (jr.get("message") or ""))
    check("[R2]   거부하면서 사람이 사유를 적는 탈출구(--accept-incomplete --why)를 안 알려 줬다",
          "--accept-incomplete" in hint and "--why" in hint)
    why = "워커가 일찍 죽어 전사본이 없다 — 화면 마지막 줄로 확인했다(사람)"
    rc, jr, err = jcall("release", "--run", R, "--dispatch", D, "--accept-incomplete", "--why", why)
    rel = ((T.state_of(R).get("released") or {}).get(D) or [{}])[-1]
    check("[R2] 사유를 적은 탈출구(--accept-incomplete --why)로도 release 가 안 됐다", rc == 0 and len(releases()) == 1)
    check("[R2]   탈출구의 사유를 release 기록에 안 남겼다",
          (rel.get("accepted_incomplete") or {}).get("why") == why and (rel.get("accepted_incomplete") or {}).get("seq"))
    fresh_state()
    scen(tx_req, {"stdout": _term_page("live", ["(가짜) 화면 전부"], limited=False)})
    rc, jo, err = collect()
    check("[R2] 앞부분이 안 빠진(limited=false) 터미널 출력을 «못 읽음» 으로 봤다", rc == 0 and tx(jo).get("complete") is True)

    # ── auto 마저 못 읽으면 — 회수 기록에 사유를 남기고(시도 기록), 탈출구로만 release · settle 도 영영 막히지 않는다
    fresh_state()
    auto_err = {"stdout": json.dumps({"id": "local", "ok": False, "error": {"code": "worker_identity_changed",
                                                                           "message": "Worker Dispatch no longer resolves."}}), "rc": 1}
    scen(tx_req, auto_err)
    rc, jo, err = collect()
    recs = (T.state_of(R).get("collected") or {}).get(D) or []
    check("[R2] transcript·auto 둘 다 못 읽었는데 회수 기록(사유)을 안 남겼다",
          rc == 1 and jo.get("code") == "transcript_incomplete" and len(recs) == 1
          and recs[-1].get("transcript_complete") is False
          and any("transcript_required" in w for w in recs[-1].get("transcript_why") or [])
          and any("worker_identity_changed" in w for w in recs[-1].get("transcript_why") or []))
    rc, jo, err = jcall("settle", "--run", R)
    check("[R2]   그 Run 의 settle 이 «collect 하지 않았다» 로 막혔다(시도 기록이 있으면 release 만 남는다)",
          rc == 1 and not any("collect 하지 않았다" in json.dumps(p, ensure_ascii=False) for p in jo.get("problems") or [])
          and any(p.get("terminalState") == "reclaimable" for p in jo.get("problems") or []))
    rc, jr, err = jcall("release", "--run", R, "--dispatch", D)
    check("[R2]   아무것도 못 읽은 회수로 탈출구 없이 release 했다", rc == 1 and jr.get("code") == "not_collected" and not releases()
          and "끝까지" in (jr.get("message") or ""))
    rc, jr, err = jcall("release", "--run", R, "--dispatch", D, "--accept-incomplete", "--why", "Orca 가 출력을 못 준다 — 사람이 확인")
    check("[R2]   아무것도 못 읽었어도 사유를 적은 탈출구로는 release 가 돼야 한다", rc == 0 and len(releases()) == 1)
    scen(ts="released")
    rc, jo, err = jcall("settle", "--run", R)
    check("[R2]   탈출구로 정리한 뒤 settle 이 통과하지 않았다", rc == 0)

    # ── 탈출구 사용법 — 사유가 없거나 비었으면 2, --why 만 주면 2, collect 시도 기록이 없으면 not_collected
    for label, extra in (("--why 없이", ("--accept-incomplete",)), ("빈 --why", ("--accept-incomplete", "--why", "  ")),
                         ("--accept-incomplete 없이 --why 만", ("--why", "사유"))):
        scen()
        rc, jr, err = jcall("release", "--run", R, "--dispatch", D, *extra)
        check(f"[R2] 탈출구를 {label} 받았다(사유는 사람이 적어야 한다)",
              rc == 2 and not releases() and "탈출구" in (jr.get("message") or ""))
    fresh_state()
    scen()
    rc, jr, err = jcall("release", "--run", R, "--dispatch", D, "--accept-incomplete", "--why", "collect 를 건너뛴다")
    check("[R2] collect 를 한 번도 안 했는데 탈출구로 release 했다(시도 기록이 있어야 한다)",
          rc == 1 and jr.get("code") == "not_collected" and not releases())

    # ── worker-show 가 실패해도 회수는 이어 간다(그 칸은 판정에 안 쓴다 — 실패로 끝내면 또 막힌다)
    fresh_state()
    scen({"stdout": _tx_page([final], None, False)},
         show={"stdout": json.dumps({"id": "local", "ok": False, "error": {"code": "dispatch_not_found", "message": "x"}}), "rc": 1})
    rc, jo, err = collect()
    check("[R2] worker-show 실패로 회수 기록 없이 끝났다", rc == 0 and tx(jo).get("complete") is True
          and len((T.state_of(R).get("collected") or {}).get(D) or []) == 1)

    # ── 50행 상한 — 전사본 한 쪽은 Orca 가 Math.min(floor(limit), 50) 으로 자른다. 표지 없이 50행이 꽉 찼으면 «못 읽음»
    fresh_state()
    scen({"stdout": _tx_page([f"m{i}" for i in range(50)], marker=False)})
    rc, jo, err = collect()
    check("[R2] 표지 없이 50행이 꽉 찬 쪽을 기본 --limit(400)에서 끝으로 봤다(안전망이 안 켜졌다)",
          rc == 1 and tx(jo).get("complete") is False)
    rc, jr, err = jcall("release", "--run", R, "--dispatch", D)
    hint = jr.get("hint") or ""
    check("[R2]   release 거부 안내가 --max-pages 를 먼저 권하지 않았다(--limit 은 50 위에서 소용없다)",
          "--max-pages" in hint and ("--limit" not in hint or hint.index("--max-pages") < hint.index("--limit"))
          and "--accept-incomplete" in hint)
    scen({"stdout": _tx_page([f"m{i}" for i in range(49)], marker=False)})
    rc, jo, err = collect()
    check("[R2] 표지 없이 49행(50 미만)인 한 쪽을 «못 읽음» 으로 봤다", rc == 0 and tx(jo).get("complete") is True)

    # ── 실제 끝 모양 — 마지막 빈 쪽이 앞 쪽과 같은 커서 문자열을 돌려준다(Orca 소스: 커서는 위치로 만든다). 빈 쪽 판정이
    #    커서 반복 판정보다 먼저여야 끝으로 읽힌다 — 이 순서를 잠근다
    fresh_state()
    scen({"stdout": _tx_page(["e1", "e2", "e3"], "owr1_pos3", True)}, {"stdout": _tx_page([final, "e5"], "owr1_pos5", True)},
         {"stdout": _tx_page([], "owr1_pos5", True)})
    rc, jo, err = collect()
    check("[R2] 마지막 빈 쪽이 앞 쪽과 같은 커서를 돌려주는 실제 끝 모양을 끝으로 못 읽었다(커서 반복으로 봤다)",
          rc == 0 and tx(jo).get("complete") is True and tx(jo).get("stopped") == "end" and tx(jo).get("rows") == 5
          and len(reads()) == 3)


def _st_event_line(check, T):
    """[C] wait --event-line — 사건마다 «사건 <종류> <묶음id> … 로그=<경로>» 한 줄. 질문 둘이 겹치면 둘 다, 알 수 없는 것은
    조용히 넘기지 않고 «알수없음», 실패·시간 초과·무응답·커밋도 각자 한 줄이다. 기본 출력은 따로 잠겨 있다."""
    R, D = "run_000000000116", "ctx_000000000101"
    W = T.wt
    T.g("reset", "-q", "--hard", T.base, cwd=W)
    T.g("clean", "-qfd", cwd=W)
    sp = os.path.join(T.state, f"{R}.json")
    os.makedirs(T.state, exist_ok=True)

    def reset_state(**kw):
        base = {"run_id": R, "objective": "사건 줄 시험", "created_at": now_iso(), "baseline": True,
                "dispatches": {D: {"branch": "fix/qa-demo", "worktree": W, "kind": "dev", "bundle": "B0", "title": "B0 P1 계획"}}}
        base.update(kw)
        with open(sp, "w", encoding="utf-8") as fh:
            json.dump(base, fh)
    empty_inbox = json.dumps({"ok": True, "result": {"messages": [], "count": 0}})
    wl_base = json.loads(fixture("worker_list.json"))
    wl_base["result"]["workers"][0]["resource"]["worktreeId"] = "repo-id::" + W
    ok_ack = json.dumps({"id": "a1", "ok": True, "result": {"acknowledged": "x", "messages": []}})

    def wl(ws="ready", ds="dispatched", ts="active", live=None):
        r = copy.deepcopy(wl_base)
        r["result"]["workers"][0].update({"workerState": ws, "dispatchStatus": ds, "terminalState": ts})
        if live:
            r["result"]["workers"][0]["projection"]["liveness"] = {"verdict": live}
        r["result"]["workers"] = r["result"]["workers"][:1]
        return json.dumps(r)

    def wait(*extra):
        rc, out, err = T.call("wait", "--run", R, "--interval", "0", "--max-minutes", "0", "--event-line", *extra)
        return rc, [x for x in out.splitlines() if x.strip()], out, err

    def only_events(lines):
        return bool(lines) and all(x.startswith("사건 ") for x in lines)

    # ① 질문 둘이 겹쳐도 둘 다 — 한 배달에 든 두 질문 + inbox 에만 있는 세 번째
    qd = json.loads(fixture("check_question.json"))
    q1 = qd["result"]["messages"][1]
    q2 = copy.deepcopy(q1)
    q2.update({"id": "msg_000000000110", "subject": "둘째 질문 — 토큰을 어디에 둘까"})
    qd["result"]["messages"] = [qd["result"]["messages"][0], q1, q2]
    reset_state()
    T.scenario(check=[{"stdout": json.dumps(qd)}], check_ack=[{"stdout": ok_ack}], inbox=[{"stdout": empty_inbox}],
               worker_list=[{"stdout": wl()}])
    rc, lines, out, err = wait()
    qs = [x for x in lines if x.startswith("사건 질문 ")]
    check("[C] 질문 둘이 겹치면 줄도 둘이다(둘 다 낸다)", rc == 0 and len(qs) == 2 and any("msg_000000000103" in x for x in qs)
          and any("msg_000000000110" in x for x in qs))
    check("[C]   stdout 에는 사건 줄만 있다(여러 줄 본문·안내가 섞이지 않았다)", only_events(lines) and len(lines) == 2)
    check("[C]   줄 모양: 사건 질문 <묶음id> … 로그=<경로>", bool(qs) and qs[0].startswith("사건 질문 B0 ") and " 로그=" in qs[0])
    check("[C]   질문 제목·본문 앞부분·배달 id 가 줄에 있다(답하고 ack 하는 데 필요하다)",
          bool(qs) and "붙여넣기 툴바" in qs[0] and "툴바를 없애면" in qs[0] and "배달=delivery_000000000102" in qs[0])
    lp = qs[0].split(" 로그=", 1)[1] if qs else ""
    check("[C]   줄에 단 로그 파일이 실제로 있고 원문 전체가 든다", os.path.isfile(lp) and "check --wait" in open(lp, encoding="utf-8").read())
    check("[C]   질문이 든 배달을 ack 하지 않았다", not any("--ack" in c and "delivery_000000000102" in c for c in T.calls()))
    rc, lines, out, err = wait()
    check("[C]   재생 배달은 «미확인배달» 한 줄이고 종료코드 4 다(질문을 또 새 사건으로 내지 않는다)",
          rc == 4 and len(lines) == 1 and lines[0].startswith("사건 미확인배달 ") and "msg_000000000103" in lines[0])

    # ①-b 질문 본문 — 1,500자 이하는 한 줄에 온전히, 넘으면 자르고 잘렸다고 표시, 줄바꿈은 이스케이프(F5)
    def q_with_body(body, mid="msg_000000000103"):
        d = json.loads(fixture("check_question.json"))
        for m in d["result"]["messages"]:
            if m.get("type") == "question":
                m["body"] = body
                m["id"] = mid
        return json.dumps(d)

    def q_line(body):
        reset_state()
        T.scenario(check=[{"stdout": q_with_body(body)}], check_ack=[{"stdout": ok_ack}], inbox=[{"stdout": empty_inbox}],
                   worker_list=[{"stdout": wl()}])
        rc, lines, out, err = wait()
        qs = [x for x in lines if x.startswith("사건 질문 ")]
        return rc, lines, qs
    short = "토큰을 어디에 둘까요? 기본값은 A 입니다."
    rc, lines, qs = q_line(short)
    check("[C] 질문 본문 짧은 것은 그대로 한 줄에 실린다", rc == 0 and len(lines) == 1 and f'본문="{short}"' in lines[0])
    edge = ("가나다라마바사아자차" * 150)[:1500]
    rc, lines, qs = q_line(edge)
    check("[C] ★ 질문 본문 1,500자(경계)는 자르지 않고 잘림 표시도 없다",
          rc == 0 and len(lines) == 1 and f'본문="{edge}"' in lines[0] and "잘림" not in lines[0])
    over = edge + "끝"
    rc, lines, qs = q_line(over)
    check("[C] ★ 질문 본문 1,501자는 앞 1,500자만 싣고 «잘림: 전체 1501자» 를 표시한다",
          rc == 0 and len(lines) == 1 and f'본문="{edge}…(잘림: 전체 1501자 중 1500자' in lines[0] and over not in lines[0])
    longbody = "긴질문" * 1000
    rc, lines, qs = q_line(longbody)
    check("[C]   3,000자 본문도 사건 한 줄이고 잘렸다고 표시한다(줄이 수천 자로 불지 않는다)",
          rc == 0 and len(lines) == 1 and "잘림: 전체 3000자" in lines[0] and len(lines[0]) < 1900)
    multi = '첫 줄 "인용"\n\n둘째 줄\t탭 \\경로\r\n셋째 줄\u2028끝'
    rc, lines, qs = q_line(multi)
    check("[C] ★ 줄바꿈·따옴표·역슬래시가 든 본문도 사건이 한 줄이고 이스케이프돼 있다",
          rc == 0 and len(lines) == 1 and len(qs) == 1 and "\\n\\n둘째 줄\\t탭" in qs[0] and '\\"인용\\"' in qs[0]
          and "\\\\경로" in qs[0] and "\\u2028끝" in qs[0] and "\r" not in qs[0] and "\u2028" not in qs[0])
    lp2 = qs[0].split(" 로그=", 1)[1] if qs else ""
    check("[C]   이스케이프한 줄에도 로그 경로가 그대로 달리고 로그에 원문이 든다", os.path.isfile(lp2) and "둘째 줄" in open(lp2, encoding="utf-8").read())
    # 겹친 질문 둘이 긴 본문이어도 둘 다 나온다(사건이 빠지면 빨개진다)
    qd2 = json.loads(q_with_body("가" * 2000))
    qa_ = [m for m in qd2["result"]["messages"] if m.get("type") == "question"][0]
    qb_ = copy.deepcopy(qa_)
    qb_["id"] = "msg_000000000110"
    qd2["result"]["messages"].append(qb_)
    reset_state()
    T.scenario(check=[{"stdout": json.dumps(qd2)}], check_ack=[{"stdout": ok_ack}], inbox=[{"stdout": empty_inbox}],
               worker_list=[{"stdout": wl()}])
    rc, lines, out, err = wait()
    qs = [x for x in lines if x.startswith("사건 질문 ")]
    check("[C]   긴 본문의 질문 둘이 겹쳐도 줄이 둘이고 둘 다 잘렸다고 표시한다",
          rc == 0 and len(qs) == 2 and all("잘림: 전체 2000자" in x for x in qs) and len(lines) == 2)
    check("[C]   _ev_body 단위: 비면 빈 문자열, 1,500자 경계, 제어문자 이스케이프",
          _ev_body("") == "" and _ev_body(None) == "" and _ev_body("a" * 1500) == "a" * 1500
          and _ev_body("a" * 1501).endswith("1501자 중 1500자 · 전문은 로그=)") and _ev_body("a\x0bb") == "a\\u000bb")

    # ② 완료·실패·알수없음 — worker_done 의 outcome 으로 가른다
    def done_with(outcome):
        d = json.loads(fixture("check_worker_done.json"))
        m = d["result"]["messages"][0]
        pl = json.loads(m["payload"])
        pl["outcome"] = outcome
        m["payload"] = json.dumps(pl)
        return json.dumps(d)
    for outcome, kind in (("succeeded", "완료"), ("failed", "실패"), ("weird_state", "알수없음")):
        reset_state()
        T.scenario(check=[{"stdout": done_with(outcome)}], inbox=[{"stdout": empty_inbox}], worker_list=[{"stdout": wl()}])
        rc, lines, out, err = wait()
        check(f"[C] worker_done outcome={outcome} → «사건 {kind} B0»", rc == 0 and len(lines) == 1
              and lines[0].startswith(f"사건 {kind} B0 ") and f"결과={outcome}" in lines[0] and "d=" + D in lines[0])
    check("[C]   완료 줄에 보고 경로·HEAD·워커 상태가 있다", all(t in lines[0] for t in ("보고=", "HEAD=", "워커=")) if lines else False)

    # ③ 시간 초과 — 실패가 아니라 체크포인트(3)
    reset_state()
    T.scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}], worker_list=[{"stdout": wl()}])
    rc, lines, out, err = wait()
    check("[C] 시간 초과는 «사건 시간초과» 한 줄이고 종료코드 3 이다",
          rc == 3 and len(lines) == 1 and lines[0].startswith("사건 시간초과 - ") and "체크포인트" in lines[0] and D in lines[0])

    # ④ 워커 무응답 — liveness 가 exited 로 바뀐 것 / ⑤ 실패 상태 / ⑥ 모르는 어휘
    reset_state(workers={D: "ready/dispatched/active"})
    T.scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}],
               worker_list=[{"stdout": wl(live="exited")}])
    rc, lines, out, err = wait()
    check("[C] liveness exited → «사건 무응답 B0»", rc == 0 and len(lines) == 1 and lines[0].startswith("사건 무응답 B0 ")
          and "현재=ready/dispatched/active/exited" in lines[0])
    reset_state(workers={D: "ready/dispatched/active"})
    T.scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}],
               worker_list=[{"stdout": wl("failed", "failed", "reclaimable")}])
    rc, lines, out, err = wait()
    check("[C] 워커 상태 failed → «사건 실패 B0»", rc == 0 and len(lines) == 1 and lines[0].startswith("사건 실패 B0 "))
    reset_state(workers={D: "ready/dispatched/active"})
    T.scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}],
               worker_list=[{"stdout": wl("zzz_new_state", "dispatched", "active")}])
    rc, lines, out, err = wait()
    check("[C] ★ 모르는 상태 어휘는 조용히 넘기지 않고 «사건 알수없음» 으로 낸다",
          rc == 0 and len(lines) == 1 and lines[0].startswith("사건 알수없음 B0 ") and "zzz_new_state" in lines[0])
    reset_state(workers={D: "ready/dispatched/active"})
    T.scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}],
               worker_list=[{"stdout": wl("succeeded", "completed", "reclaimable")}])
    rc, lines, out, err = wait()
    check("[C] 아는 어휘의 평범한 상태 변화는 «사건 상태»", rc == 0 and len(lines) == 1 and lines[0].startswith("사건 상태 B0 "))

    # ⑦ 모르는 메시지 유형
    odd = json.loads(fixture("check_worker_done.json"))
    odd["result"]["messages"][0]["type"] = "escalation"
    reset_state()
    T.scenario(check=[{"stdout": json.dumps(odd)}], inbox=[{"stdout": empty_inbox}], worker_list=[{"stdout": wl()}])
    rc, lines, out, err = wait()
    check("[C] ★ 모르는 메시지 유형(escalation)도 «사건 알수없음» 으로 낸다 — 유형을 줄에 적는다",
          rc == 0 and len(lines) == 1 and lines[0].startswith("사건 알수없음 B0 ") and "유형=escalation" in lines[0])
    err_msg = json.loads(fixture("check_worker_done.json"))
    err_msg["result"]["messages"][0]["type"] = "error"
    reset_state()
    T.scenario(check=[{"stdout": json.dumps(err_msg)}], inbox=[{"stdout": empty_inbox}], worker_list=[{"stdout": wl()}])
    rc, lines, out, err = wait()
    check("[C] error 유형 메시지는 «사건 실패»", rc == 0 and len(lines) == 1 and lines[0].startswith("사건 실패 B0 "))

    # ⑧ 커밋 — 메시지도 상태 변화도 없이 HEAD 만 움직여도 한 줄
    reset_state()
    T.scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}], worker_list=[{"stdout": wl()}])
    wait()                                                      # 기준 HEAD 를 잡는다(빈 대기)
    T.write(W, "ev.txt", "고쳤다\n")
    T.g("add", "-A", cwd=W)
    T.g("commit", "-qm", "fix(qa): 사건 줄 시험 커밋", cwd=W)
    T.scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}], worker_list=[{"stdout": wl()}])
    rc, lines, out, err = wait()
    check("[C] 워크트리 새 커밋은 «사건 커밋 B0» 한 줄이다", rc == 0 and len(lines) == 1 and lines[0].startswith("사건 커밋 B0 ")
          and "사건 줄 시험 커밋" in lines[0])

    # ⑨ orca 연속 실패 — 워커가 죽은 것이 아니다(연락끊김)
    reset_state()
    T.scenario(check=[{"stdout": "Orca is not running", "rc": 1}], inbox=[{"stdout": "Orca is not running", "rc": 1}],
               worker_list=[{"stdout": "Orca is not running", "rc": 1}])
    rc, out, err = T.call("wait", "--run", R, "--interval", "0", "--max-minutes", "0.05", "--event-line")
    lines = [x for x in out.splitlines() if x.strip()]
    check("[C] orca 가 연달아 실패하면 «사건 연락끊김» 한 줄이고 종료코드 1 이다(재시작하지 말라는 안내 포함)",
          rc == 1 and len(lines) == 1 and lines[0].startswith("사건 연락끊김 - ") and "재시작하지_말고" in lines[0])
    # ⑩ 기본 출력은 그대로 — --event-line 없이는 사건 줄이 안 나온다
    reset_state()
    T.scenario(check=[{"stdout": json.dumps(qd)}], check_ack=[{"stdout": ok_ack}], inbox=[{"stdout": empty_inbox}],
               worker_list=[{"stdout": wl()}])
    rc, out, err = T.call("wait", "--run", R, "--interval", "0", "--max-minutes", "0")
    check("[C] --event-line 이 없으면 예전 출력(제목:·답하기:)이고 «사건 » 줄이 없다",
          rc == 0 and "제목:" in out and "답하기:" in out and "사건 질문" not in out)

    # ⑪ Orca 1.4.247 worker-list 행 — state·liveness(문자열)·workspace. 옛 칸이 없어도 상태 변화가 «상태» 로 읽히고 «알수없음» 이 아니다(F6)
    r247 = json.loads(fixture("worker_list_1_4_247.json"))
    r247["result"]["workers"][0].update({"dispatchId": D, "workspace": "repo-id::" + W})
    nw = normalize_worker_row(r247["result"]["workers"][0])
    check("[F6] 1.4.247 행 정규화: workerState·dispatchStatus·liveness·worktreeId 가 채워진다",
          (nw["workerState"], nw["dispatchStatus"], nw["terminalState"]) == ("succeeded", "completed", "reclaimable")
          and _liveness(nw) == "live" and worktree_of(nw) == W)
    check("[F6]   스냅샷은 «succeeded/completed/reclaimable/live» 이고 «끝났다» 로 읽힌다",
          worker_snapshot(nw) == "succeeded/completed/reclaimable/live" and list_says_settled(nw))
    old_row = json.loads(fixture("worker_list.json"))["result"]["workers"][0]
    check("[F6]   옛 행(workerState 가 있는 것)은 건드리지 않는다", normalize_worker_row(old_row) == old_row)
    mixed = dict(r247["result"]["workers"][0], workerState="running", dispatchStatus="dispatched")
    check("[F6]   옛 칸과 새 칸이 같이 있으면 옛 칸이 이긴다", normalize_worker_row(mixed)["workerState"] == "running"
          and normalize_worker_row(mixed)["dispatchStatus"] == "dispatched")
    check("[F6]   모르는 state 는 두 칸에 그대로 옮겨 «알수없음» 이 된다(조용히 정상으로 읽지 않는다)",
          classify_state_change(worker_snapshot(normalize_worker_row({"state": "zzz_new", "terminalState": "active", "liveness": "live"})))
          == "알수없음")
    reset_state(workers={D: "ready/dispatched/active"})
    T.scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}], worker_list=[{"stdout": json.dumps(r247)}])
    rc, lines, out, err = wait()
    check("[F6] ★ 1.4.247 worker-list 로 wait: 상태 변화가 «사건 상태» 한 줄이다(None/None 이 아니다)",
          rc == 0 and len(lines) == 1 and lines[0].startswith("사건 상태 B0 ") and "현재=succeeded/completed/reclaimable/live" in lines[0]
          and "None" not in lines[0])

    # ⑫ H3 — 사건은 «출력하고 flush 한 뒤에» 봤다고 저장한다. 출력이 실패하면 저장하지 않아 다음 wait 이 같은 사건을 다시 낸다
    class _BrokenOut:
        def write(self, _s):
            raise BrokenPipeError(32, "Broken pipe")

        def flush(self):
            raise BrokenPipeError(32, "Broken pipe")

        def fileno(self):
            raise io.UnsupportedOperation("fileno")

        def isatty(self):
            return False

    def seen_ids():
        try:
            with open(sp, encoding="utf-8") as fh:
                return json.load(fh).get("seen") or []
        except (OSError, ValueError):
            return []
    reset_state()
    T.scenario(check=[{"stdout": json.dumps(qd)}], check_ack=[{"stdout": ok_ack}], inbox=[{"stdout": empty_inbox}],
               worker_list=[{"stdout": wl()}])
    eb = io.StringIO()
    with contextlib.redirect_stdout(_BrokenOut()), contextlib.redirect_stderr(eb):
        rc_h3 = main(["wait", "--run", R, "--interval", "0", "--max-minutes", "0", "--event-line"])
    check("[H3] ★ 사건 출력이 실패하면 «봤다» 고 저장하지 않고(seen 이 비어 있다) 종료코드 1 이다",
          rc_h3 == 1 and "msg_000000000103" not in seen_ids() and "출력하지 못했다" in eb.getvalue())
    rc, lines, out, err = wait()
    check("[H3] ★ 출력이 끊긴 사건은 다음 wait 이 같은 사건을 다시 낸다(사라지지 않는다 — 두 번 나오는 쪽이 낫다)",
          rc == 0 and any(x.startswith("사건 질문 ") and "msg_000000000103" in x for x in lines) and "msg_000000000103" in seen_ids())
    # 저장이 출력보다 앞서면 안 된다 — 출력 도중(flush 직전)에 상태 파일이 아직 비어 있어야 한다
    snap_at_write = []
    real_stdout = sys.stdout

    class _Spy:
        def write(self, text):
            snap_at_write.append(list(seen_ids()))
            return real_stdout.write(text)

        def flush(self):
            return real_stdout.flush()
    reset_state()
    T.scenario(check=[{"stdout": json.dumps(qd)}], check_ack=[{"stdout": ok_ack}], inbox=[{"stdout": empty_inbox}],
               worker_list=[{"stdout": wl()}])
    with contextlib.redirect_stdout(_Spy()):
        main(["wait", "--run", R, "--interval", "0", "--max-minutes", "0", "--event-line"])
    check("[H3]   출력하는 시점에는 아직 seen 에 사건이 없고 출력이 끝난 뒤에 저장된다",
          bool(snap_at_write) and all("msg_000000000103" not in x for x in snap_at_write) and "msg_000000000103" in seen_ids())

    # ⑫-b H6 — 인코딩할 수 없는 글자(고아 서로게이트)가 든 사건도 끊긴 파이프로 오해하지 않는다: 이스케이프해서 나가고, 저장되고, 로그도 쓴다
    class _StrictOut:
        encoding = "utf-8"

        def __init__(self):
            self.buf = []

        def write(self, t):
            t.encode("utf-8")           # 진짜 stdout 처럼 엄격하게 — 고아 서로게이트면 UnicodeEncodeError
            self.buf.append(t)
            return len(t)

        def flush(self):
            pass

        def fileno(self):
            raise io.UnsupportedOperation("fileno")

        def isatty(self):
            return False
    qd_bad = json.loads(json.dumps(qd))
    for m_ in qd_bad["result"]["messages"]:
        if m_.get("type") == "question":
            m_["subject"] = "깨진 글자 \ud800 제목"
            m_["body"] = "본문 \udcff 끝"
    reset_state()
    T.scenario(check=[{"stdout": json.dumps(qd_bad)}], check_ack=[{"stdout": ok_ack}], inbox=[{"stdout": empty_inbox}],
               worker_list=[{"stdout": wl()}])
    so = _StrictOut()
    with contextlib.redirect_stdout(so), contextlib.redirect_stderr(io.StringIO()):
        rc_h6 = main(["wait", "--run", R, "--interval", "0", "--max-minutes", "0", "--event-line"])
    out_h6 = "".join(so.buf)
    check("[H6] ★ 고아 서로게이트가 든 질문도 이스케이프해서 사건 줄이 나가고 종료코드 0 이다(끊긴 파이프로 오해하지 않는다)",
          rc_h6 == 0 and out_h6.count("사건 질문 ") >= 1 and "\\ud800" in out_h6 and "\\udcff" in out_h6 and "사건 오류" not in out_h6)
    check("[H6]   나간 사건은 «봤다» 고 저장된다(영원히 같은 사건에서 실패하지 않는다)", "msg_000000000103" in seen_ids())
    lg_h6 = os.path.join(T.state, f"{R}.events.log")
    check("[H6]   원문 로그도 같은 글자에 죽지 않고 쓰인다", os.path.isfile(lg_h6) and "ud800" in open(lg_h6, encoding="utf-8").read())
    check("[H6]   append_event_log 단위: 고아 서로게이트에도 경로를 돌려준다(쓰기실패가 아니다)",
          append_event_log(R, "x \ud800 y") == lg_h6)
    check("[L] ★ 사건 원문 로그(events.log)는 0600 이다(질문 원문이 담긴다)", (os.stat(lg_h6).st_mode & 0o777) == 0o600)
    os.chmod(lg_h6, 0o644)
    append_event_log(R, "다시 쓴다")
    check("[L]   이미 느슨하게 만들어진 로그도 다음 기록에서 0600 으로 조인다", (os.stat(lg_h6).st_mode & 0o777) == 0o600)
    # 낸 뒤 상태 저장이 실패해도 «사건 오류» 한 줄이 나온다
    reset_state()
    T.scenario(check=[{"stdout": json.dumps(qd)}], check_ack=[{"stdout": ok_ack}], inbox=[{"stdout": empty_inbox}],
               worker_list=[{"stdout": wl()}])
    real_save = globals()["save_state"]

    def _save_fail(*_a, **_k):
        raise OrcaError("상태 파일 락을 30초 안에 못 잡았다: 시험")
    globals()["save_state"] = _save_fail
    try:
        rc, out, err = T.call("wait", "--run", R, "--interval", "0", "--max-minutes", "0", "--event-line")
    finally:
        globals()["save_state"] = real_save
    lines = [x for x in out.splitlines() if x.strip()]
    check("[H6] ★ 사건을 낸 뒤 상태 저장이 실패하면 사건 줄 다음에 «사건 오류 … 종료코드=1» 한 줄이 더 나온다",
          rc == 1 and len(lines) >= 2 and lines[0].startswith("사건 질문 ") and lines[-1].startswith("사건 오류 - 종료코드=1") and "저장하지 못했다" in lines[-1])

    # ⑬ H4 — --event-line 의 모든 종료 길에서 사건 줄이 한 줄은 나온다
    def one_error_line(lines, rc_expect, rc):
        return rc == rc_expect and len(lines) == 1 and lines[0].startswith("사건 오류 - ") and f"종료코드={rc_expect}" in lines[0]
    rc, out, err = T.call("wait", "--run", "run bad/id", "--event-line")
    lines = [x for x in out.splitlines() if x.strip()]
    check("[H4] ★ 잘못된 run id 로 끝나도 «사건 오류 … 종료코드=1» 한 줄이 나온다", one_error_line(lines, 1, rc))
    rc, out, err = T.call("wait", "--run", R, "--event-line", "--no-such-option")
    lines = [x for x in out.splitlines() if x.strip()]
    check("[H4] ★ 옵션을 거부당해도 «사건 오류 … 종료코드=2» 한 줄이 나오고 사유가 옵션 거부다",
          one_error_line(lines, 2, rc) and "옵션 거부" in lines[0] and "no-such-option" in err)
    check("[H4]   --event-line 이 없는 wait 의 옵션 거부는 사건 줄을 내지 않는다(예전 그대로)",
          T.call("wait", "--run", R, "--no-such-option")[1].strip() == "")
    reset_state()
    T.scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}], worker_list=[{"stdout": wl()}])
    import fcntl as _fcntl
    lock_fd = os.open(sp + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
    _fcntl.flock(lock_fd, _fcntl.LOCK_EX)
    saved_timeout = STATE_LOCK_TIMEOUT
    globals()["STATE_LOCK_TIMEOUT"] = 0.2
    try:
        rc, out, err = T.call("wait", "--run", R, "--interval", "0", "--max-minutes", "0", "--event-line")
    finally:
        globals()["STATE_LOCK_TIMEOUT"] = saved_timeout
        _fcntl.flock(lock_fd, _fcntl.LOCK_UN)
        os.close(lock_fd)
    lines = [x for x in out.splitlines() if x.strip()]
    check("[H4] ★ 상태 파일 락을 못 잡아 끝나도 «사건 오류 … 종료코드=1» 한 줄이 나오고 사유에 락이 든다",
          one_error_line(lines, 1, rc) and "락" in lines[0])
    real_poll = globals()["poll_once"]

    def _poll_timeout(*_a, **_k):
        raise OrcaError("orca 가 300초 안에 끝나지 않았다: worker-list --run")
    globals()["poll_once"] = _poll_timeout
    try:
        rc, out, err = T.call("wait", "--run", R, "--interval", "0", "--max-minutes", "0", "--event-line")
    finally:
        globals()["poll_once"] = real_poll
    lines = [x for x in out.splitlines() if x.strip()]
    check("[H4] ★ orca 호출이 300초에 걸려 예외로 끝나도 «사건 오류 … 종료코드=1» 한 줄이 나온다",
          one_error_line(lines, 1, rc) and "300초" in lines[0])
    rc, out, err = T.call("wait", "--run", R, "--interval", "0", "--max-minutes", "0")
    check("[H4]   --event-line 이 없으면 오류 줄을 내지 않는다(예전 출력)", "사건 오류" not in out)

    # ⑭ M3 — 빈 대기가 세 번째이면 시간초과 줄에 nextAction 요약이 실린다
    wl_na = json.loads(wl())
    wl_na["result"]["workers"][0]["projection"]["nextAction"] = {"kind": "wait", "hint": "터미널을 읽어 본다"}
    reset_state(empty_waits=2)
    T.scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}], worker_list=[{"stdout": json.dumps(wl_na)}])
    rc, lines, out, err = wait()
    check("[M3] ★ 빈 대기 세 번째의 시간초과 줄에 nextAction 요약이 실린다(연속=3 · 다음(nextAction)=<dispatch>:…)",
          rc == 3 and len(lines) == 1 and "연속=3" in lines[0] and f'다음(nextAction)="{D}:' in lines[0] and "터미널을 읽어 본다" in lines[0] and "_읽어_" not in lines[0])
    reset_state(empty_waits=0)
    T.scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}], worker_list=[{"stdout": json.dumps(wl_na)}])
    rc, lines, out, err = wait()
    check("[M3]   첫 번째 빈 대기의 시간초과 줄에는 nextAction 이 없다", rc == 3 and len(lines) == 1 and "연속=1" in lines[0]
          and "nextAction" not in lines[0])

    # M9 — nextAction 은 공백을 그대로 두고 줄바꿈만 이스케이프하며, 길면 300자까지 싣고 잘림을 표시한다
    long_na = ("다음에는 터미널을 읽어 본다. " * 40) + "\n끝"
    wl_long = json.loads(wl())
    wl_long["result"]["workers"][0]["projection"]["nextAction"] = long_na
    reset_state(empty_waits=2)
    T.scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}], worker_list=[{"stdout": json.dumps(wl_long)}])
    rc, lines, out, err = wait()
    check("[M9] ★ nextAction 이 길면 공백은 그대로 300자까지 싣고 «잘림: 전체 N자» 를 표시한다(80자에서 자르거나 밑줄로 바꾸지 않는다)",
          rc == 3 and len(lines) == 1 and "다음에는 터미널을 읽어 본다. 다음에는" in lines[0] and f"잘림: 전체 {len(long_na)}자 중 300자" in lines[0]
          and "\n" not in lines[0].replace("\\n", ""))
    reset_state(empty_waits=2)
    wl_short = json.loads(wl())
    wl_short["result"]["workers"][0]["projection"]["nextAction"] = "한 줄\n둘째 줄"
    T.scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}], worker_list=[{"stdout": json.dumps(wl_short)}])
    rc, lines, out, err = wait()
    check("[M9]   줄바꿈이 든 짧은 nextAction 은 줄바꿈만 이스케이프하고 사건은 한 줄이다",
          rc == 3 and len(lines) == 1 and "한 줄\\n둘째 줄" in lines[0] and "잘림" not in lines[0])

    # ⑮ M6 — 결과·보고 칸의 줄바꿈도 이스케이프한다(사건 줄은 언제나 한 줄)
    d_nl = json.loads(fixture("check_worker_done.json"))
    pl_nl = json.loads(d_nl["result"]["messages"][0]["payload"])
    pl_nl.update({"outcome": "succeeded\nsecond", "reportPath": "/tmp/a\nb\u2028c.md"})
    d_nl["result"]["messages"][0]["payload"] = json.dumps(pl_nl)
    reset_state()
    T.scenario(check=[{"stdout": json.dumps(d_nl)}], inbox=[{"stdout": empty_inbox}], worker_list=[{"stdout": wl()}])
    rc, out, err = T.call("wait", "--run", R, "--interval", "0", "--max-minutes", "0", "--event-line")
    ls_nl = out.split("\n")
    check("[M6] ★ 결과·보고 칸에 줄바꿈이 있어도 사건이 한 줄이고 이스케이프돼 있다",
          rc == 0 and len([x for x in ls_nl if x.strip()]) == 1 and "결과=succeeded\\nsecond" in out and "보고=/tmp/a\\nb\\u2028c.md" in out
          and "\u2028" not in out)

    # ⑯ M2 — Orca 1.4.247 의 정상 상태는 알려진 상태다. 끝난 뒤 liveness exited 는 무응답이 아니다. 처음 본 행도 이상하면 사건이다
    ok_all = True
    for st_ in ("ready", "idle", "working", "waiting", "running", "starting"):
        row = normalize_worker_row({"dispatchId": D, "state": st_, "liveness": "live", "terminalState": "active"})
        ok_all = ok_all and classify_state_change(worker_snapshot(row)) == "상태"
    check("[M2] ★ 1.4.247 의 정상 workerState(ready·idle·working·waiting·running·starting)는 «상태» 다(알수없음이 아니다)", ok_all)
    check("[M2] ★ 일이 끝난 워커(succeeded · reclaimable)의 liveness exited 는 «무응답» 이 아니라 «상태» 다",
          classify_state_change("succeeded/completed/reclaimable/exited") == "상태"
          and classify_state_change("ready/dispatched/released/exited") == "상태")
    check("[M2] ★ release 도중·뒤의 터미널 값(release_pending·retained·release_unknown)은 알려진 값이라 «알수없음» 이 아니라 «상태» 다",
          all(classify_state_change(f"succeeded/completed/{t_}/live") == "상태" for t_ in ("release_pending", "retained", "release_unknown"))
          and classify_state_change("succeeded/completed/zzz_new_terminal/live") == "알수없음" and RELEASE_OUTCOMES[2:] == ("retained", "release_pending", "release_unknown"))
    reset_state(workers={D: "succeeded/completed/reclaimable/live"})
    T.scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}],
               worker_list=[{"stdout": wl("succeeded", "completed", "release_pending", live="live")}])
    rc, lines, out, err = wait()
    check("[M2]   정상 release 도중(reclaimable → release_pending)의 wait 줄은 «사건 상태» 이고 «알수없음» 이 아니다",
          rc == 0 and len(lines) == 1 and lines[0].startswith("사건 상태 B0 ") and "현재=succeeded/completed/release_pending/live" in lines[0])
    check("[M2]   일하는 중인 워커의 liveness exited 는 여전히 «무응답» 이다(양성 대조)",
          classify_state_change("ready/dispatched/active/exited") == "무응답")
    for first_snap, want_event in (("ready/dispatched/active/live", False), ("idle/dispatched/active/live", False),
                                    ("succeeded/completed/reclaimable/exited", False), ("failed/failed/reclaimable/live", True),
                                    ("zzz_new/dispatched/active/live", True), ("ready/dispatched/active/exited", True)):
        parts_ = first_snap.split("/")
        r1 = copy.deepcopy(wl_base)
        r1["result"]["workers"][0].update({"workerState": parts_[0], "dispatchStatus": parts_[1], "terminalState": parts_[2]})
        r1["result"]["workers"][0]["projection"]["liveness"] = {"verdict": parts_[3]}
        r1["result"]["workers"] = r1["result"]["workers"][:1]
        reset_state()
        T.scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}], worker_list=[{"stdout": json.dumps(r1)}])
        rc, lines, out, err = wait()
        got_event = any(x.startswith("사건 ") and not x.startswith("사건 시간초과") for x in lines)
        check(f"[M2] ★ 처음 본 행 «{first_snap}» → 사건 {'있음' if want_event else '없음'}", got_event == want_event and (rc == 0) == want_event)
    for bad_label, bad_wl, bad_kind in (("실패", wl("failed", "failed", "reclaimable"), "사건 실패 "), ("무응답", wl("ready", "dispatched", "active", live="exited"), "사건 무응답 "),
                                         ("알수없음", wl("zzz_new_state", "dispatched", "active"), "사건 알수없음 ")):
        reset_state(workers={D: "None/None/active"})
        T.scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}], worker_list=[{"stdout": bad_wl}])
        rc, lines, out, err = wait()
        check(f"[M8] ★ 옛 «None/None» 기준에서 새 스냅샷이 {bad_label} 이면 기준만 덮지 않고 사건으로 낸다",
              rc == 0 and len(lines) == 1 and lines[0].startswith(bad_kind + "B0 ") and "이전=None/None/active" in lines[0])
    reset_state(workers={D: "None/None/active"})
    T.scenario(check=[{"stdout": fixture("check_empty.json")}], inbox=[{"stdout": empty_inbox}], worker_list=[{"stdout": wl("ready", "dispatched", "active", live="live")}])
    rc, lines, out, err = wait()
    check("[M2] ★ 옛 판이 «None/None/active» 로 적어 둔 진행 중 Run 의 첫 비교는 가짜 사건을 내지 않는다(기준만 새로 잡는다)",
          rc == 3 and not any(x.startswith("사건 상태") for x in lines))
    with open(sp, encoding="utf-8") as fh:
        check("[M2]   그리고 기준이 새 꼴로 바뀌었다", json.load(fh)["workers"][D].startswith("ready/dispatched/active"))


def _st_collect_bind(check, T):
    """[F1] collect 는 약한 명령이라 이 세션을 회차 폴더에 묶지 않고, 기본 출력은 여러 줄 그대로다(요약 줄 옵션은 없다)."""
    R, D = "run_000000000117", "ctx_000000000101"
    W = T.wt
    T.g("reset", "-q", "--hard", T.base, cwd=W)
    T.g("clean", "-qfd", cwd=W)
    subprocess.run([sys.executable, os.path.join(HERE, "worktree_registry.py"), "add", "--path", W, "--branch", "fix/qa-demo",
                    "--kind", "fix", "--base", f"origin/dev@{T.base}", "--session", "sess-bind"], capture_output=True)
    out_dir = os.path.join(T.sb, "round-bind")
    os.makedirs(out_dir)
    sp = os.path.join(T.state, f"{R}.json")
    os.makedirs(T.state, exist_ok=True)
    with open(sp, "w", encoding="utf-8") as fh:
        json.dump({"run_id": R, "objective": "묶음 시험", "created_at": now_iso(), "baseline": True, "dispatches": {
            D: {"branch": "fix/qa-demo", "worktree": W, "kind": "qa", "stage": "diagnose", "title": "fix/qa-demo 1단계",
                "start_ok": True}}}, fh)
    rows = json.loads(fixture("worker_list.json"))
    rows["result"]["workers"][0].update({"runId": R, "workerState": "succeeded", "dispatchStatus": "completed",
                                         "terminalState": "reclaimable"})
    rows["result"]["workers"][0]["resource"]["worktreeId"] = "repo-id::" + W
    rows["result"]["workers"] = rows["result"]["workers"][:1]
    done = json.loads(fixture("check_worker_done.json"))["result"]["messages"][0]
    done.update({"run_id": R, "to_handle": f"run:{R}"})
    inbox = json.dumps({"ok": True, "result": {"messages": [done], "count": 1}})
    p_done = json.loads(_tx_page(["끝"], None, False))

    def scen():
        T.scenario(worker_list=[{"stdout": json.dumps(rows)}], worker_show=[{"stdout": fixture("worker_show.json")}],
                   worker_read=[{"stdout": json.dumps(p_done)}], inbox=[{"stdout": inbox}])
    sid_b, sdir_b = "99999999-aaaa-bbbb-cccc-000000000009", os.path.join(T.sb, "bind-sessions")
    saved_b = {k: os.environ.get(k) for k in ("CLAUDE_CODE_SESSION_ID", "DECISIONS_SESSION_DIR")}
    with open(os.path.join(out_dir, "round.json"), "w", encoding="utf-8") as fh:
        fh.write("{}")
    os.environ.update({"CLAUDE_CODE_SESSION_ID": sid_b, "DECISIONS_SESSION_DIR": sdir_b})
    try:
        scen()
        rc, out, err = T.call("collect", "--run", R, "--dispatch", D, "--out", out_dir)
        try:
            got_b = [x["round_dir"] for x in json.load(open(os.path.join(sdir_b, f"{sid_b}.json"), encoding="utf-8"))["rounds"]]
        except (OSError, ValueError, KeyError):
            got_b = []
        check("[F1] ★ 약한 명령 collect 는 세션을 묶지 않는다(분석·검증 세션도 부르는 명령이다)", got_b == [])
    finally:
        for k_, v_ in saved_b.items():
            if v_ is None:
                os.environ.pop(k_, None)
            else:
                os.environ[k_] = v_
        os.remove(os.path.join(out_dir, "round.json"))
    check("[B] collect 의 기본 출력은 여러 줄 그대로다(요약 줄 옵션이 없다)", "[collect]" in out and "전사본:" in out and not out.startswith("요약 "))
    summary_opt = "--" + "bri" + "ef"       # 수거 요약 옵션 이름 — 글자 그대로 적지 않는다(이 옵션은 수거에 없다)
    rc2, out2, err2 = T.call("collect", "--run", R, "--dispatch", D, "--out", out_dir, summary_opt)
    check("[B] ★ 수거(collect)에는 요약 줄 옵션이 없다 — 주면 거부한다(종료코드 2 · 요약 줄 없음)", rc2 == 2 and "요약 " not in out2)


def _selftest_audit_collect(check):
    with _SelftestBox() as T:
        _st_receipt_worktree(check, T)
        _st_codex_start(check, T)
        _st_audit(check, T)
        _st_state_lock(check, T)
        _st_event_line(check, T)
        _st_collect_bind(check, T)
        _st_collect(check, T)
        _st_role(check, T)
        _st_transcript(check, T)
        _st_result_types(check, T)
        _st_read_fallback(check, T)


_ARGV = []


class _Parser(argparse.ArgumentParser):
    """`--json` 을 준 호출의 사용법 오류도 {ok:false, code:"usage", message, hint} 로 낸다(종료코드 2 는 그대로)."""

    def error(self, message):
        if "--json" in _ARGV:
            print(json.dumps({"ok": False, "code": "usage", "message": message, "hint": f"{self.prog} --help"},
                             ensure_ascii=False))
            sys.exit(2)
        super().error(message)


def main(argv=None):
    global _ARGV
    _ARGV = list(sys.argv[1:] if argv is None else argv)
    ap = _Parser(prog="orca_batch")
    ap.add_argument("--selftest", action="store_true")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("run-create", help="회차 Run 을 만들고 run id(run_…)를 한 줄로 낸다")
    p.add_argument("--objective", required=True)

    p = sub.add_parser("worker-start", help="묶음 담당 워커 하나를 띄우고 dispatch id(ctx_…)를 한 줄로 낸다")
    p.add_argument("--run", required=True)
    p.add_argument("--spec-file", required=True, help="spec 본문 파일(Write 툴로 쓴다 — heredoc 금지)")
    p.add_argument("--branch", required=True, help="묶음 브랜치(--worktree branch:<이것>)")
    p.add_argument("--title", required=True, help="--task-title")
    p.add_argument("--role", choices=tuple(ROLE_STAGE), help="roles.json 의 역할 — 모델·effort 를 거기서 읽는다(QA 회차 전용)")
    p.add_argument("--model", help="--role 이 없으면 필수. --role 의 값과 다르게 주려면 --experiment 가 필요하다")
    p.add_argument("--effort", help="--role 이 없으면 필수(`--effort` 는 `--model` 없이 조용히 기본값이 된다)")
    p.add_argument("--experiment", help="roles.json 과 다른 모델·effort 로 띄우는 비교 실험의 라벨(dispatch 기록에 남는다)")
    p.add_argument("--agent", default="claude")
    p.add_argument("--save", help="worker-start 영수증(JSON 원문)을 남길 자리")
    p.add_argument("--kind", choices=("qa", "dev"), default="qa",
                   help="spec 머리 규칙 — qa(케이스, 기본) · dev(develop-batch: 묶음 id·브랜치·트랙·단계 P1/P2/P6)")
    p.add_argument("--dev-stage", choices=DEV_STAGES, help="개발 회차 요청 단계. spec 의 단계와 같아야 한다")
    p.add_argument("--orch", help="오케스트레이터 트리(기본: 지금 셸이 선 트리). develop-batch 는 회차 트리를 준다")

    p = sub.add_parser("worker-count", help="떠 있는 워커 수가 묶음 수와 같은가")
    p.add_argument("--run", required=True)
    p.add_argument("--expect", type=int, required=True)

    p = sub.add_parser("wait", help="새 사건(질문·완료·상태 변화·커밋)이 생길 때까지 기다린다")
    p.add_argument("--run", required=True)
    p.add_argument("--interval", type=float, default=60.0, help="보는 간격(초). 실제 회차 하한 %g초" % MIN_INTERVAL)
    p.add_argument("--max-minutes", type=float, default=25.0,
                   help="이만큼 기다려도 없으면 3 으로 끝난다(체크포인트). Monitor 시간 제한(30분 이하)보다 짧게")
    p.add_argument("--inbox-limit", type=int, default=200)
    p.add_argument("--event-line", action="store_true",
                   help="사건마다 «사건 <종류> <묶음id> <키=값> 로그=<경로>» 한 줄만 낸다(Monitor 도구용 — 출력 한 줄이 알림 본문이다). "
                        "원문은 <상태 자리>/<run>.events.log 에 덧붙인다. 종료코드는 그대로(0·3·4·1)")

    p = sub.add_parser("ack", help="처리한 배달을 ack 한다(안 본 메시지가 있으면 거부)")
    p.add_argument("--run", required=True)
    p.add_argument("--delivery", required=True)

    sub.add_parser("json", help="stdin 의 orca 출력에서 keepalive 를 걷고 응답 JSON 하나를 낸다")

    p = sub.add_parser("status", help="상태 파일 + worker-list 를 dispatch 별 한 줄로(단계·상태·heartbeat·HEAD·수집·release)")
    p.add_argument("--run", required=True)
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("collect", help="worker-show·transcript·worker_done·결과 JSON 을 가려서 회차 폴더에 남기고 요약만 낸다")
    p.add_argument("--run", required=True)
    p.add_argument("--dispatch", required=True)
    p.add_argument("--out", required=True, help="회차 폴더 절대경로 — <out>/orca-collect/<dispatch>/<번호>/ 에 쓴다(덮지 않는다)")
    p.add_argument("--stage", choices=("diagnose", "fix"), help="결과 JSON 단계(기본: dispatch 기록 · spec 의 «단계»)")
    p.add_argument("--pack", help="worker_result.py validate 에 넘길 context pack")
    p.add_argument("--limit", type=int, default=READ_LIMIT, help="worker-read 한 쪽의 행 수")
    p.add_argument("--max-pages", type=int, default=READ_PAGES_MAX,
                   help="worker-read 쪽 상한 — 여기서 멈추면 «끝까지 못 읽음» 으로 적고 release 가 막힌다")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("release", help="collect 한 워커의 터미널을 닫는다(collect 전이면 거부 · release_unknown 만 실패)")
    p.add_argument("--run", required=True)
    p.add_argument("--dispatch", required=True)
    p.add_argument("--accept-incomplete", action="store_true",
                   help="탈출구 — 전사본을 끝까지 못 읽은 회수로도 release 한다(--why 필수 · collect 시도 기록이 있어야 한다)")
    p.add_argument("--why", help="탈출구의 사유(사람이 확인하고 적는다 · release 기록에 남는다)")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("settle", help="회차를 닫기 전 미정산 확인(active·reclaimable·release_pending·release_unknown·미수집)")
    p.add_argument("--run", required=True)
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("audit", help="1·3단계 사후 검사 — 묶음 트리 안쪽과 바깥 워크트리 전/후 대조")
    asub = p.add_subparsers(dest="audit_cmd")
    q = asub.add_parser("snapshot", help="레포의 모든 워크트리 {path, HEAD, branch, status 항목} 을 JSON 으로")
    q.add_argument("--repo", required=True, help="레포의 아무 워크트리 절대경로(보통 \"$ORCH\")")
    q.add_argument("--out", required=True, help="스냅샷 JSON 자리(절대경로)")
    q.add_argument("--for-worktree", help="이 스냅샷을 대조할 묶음 워크트리 — check 가 짝을 본다(G38)")
    q.add_argument("--orch", help="오케스트레이터 트리(기본: --repo 의 맨 위)")
    q.add_argument("--json", action="store_true")
    q = asub.add_parser("check", help="단계별 안쪽 검사 + (--before 가 있으면) 바깥 대조")
    q.add_argument("--before", help="audit snapshot 이 남긴 JSON(3단계 시작 전) — 없으면 바깥 대조를 안 한다")
    q.add_argument("--stage", required=True, choices=("diagnose", "fix"))
    q.add_argument("--worktree", required=True, help="묶음 워크트리 절대경로")
    q.add_argument("--base-sha", help="묶음 base(기본: 장부의 origin/dev@<sha>)")
    q.add_argument("--cases", help="이 묶음 케이스 id 쉼표 목록(기본: --plan 의 묶음 · 원장에서 이 브랜치에 걸린 것)")
    q.add_argument("--files", help="선스캔 files 쉼표 목록 — 3단계 커밋 범위 대조(벗어나면 경고)")
    q.add_argument("--allow", action="append", help="바깥 대조에서 허용할 절대경로(트리 맨 위면 그 트리 전체) — 여러 번")
    q.add_argument("--orch", help="오케스트레이터 트리(기본: 스냅샷의 orch · 지금 셸의 트리)")
    q.add_argument("--ledger", help="회차 원장(기본: $QA_BATCH_LEDGER · <orch>/docs/project-guide/qa-cases/cases.json)")
    q.add_argument("--plan", help="plan_batches.py 배치 계획 — 이 브랜치 묶음의 cases·files 를 쓴다")
    q.add_argument("--session", help="장부의 회차 이름 — 같은 세션이 만든 다른 묶음 트리는 바깥 대조에서 허용")
    q.add_argument("--json", action="store_true")

    wait_lines = "--event-line" in _ARGV and "wait" in _ARGV          # wait --event-line 은 옵션이 거부돼도 사건 줄을 한 줄 낸다
    err_cap = io.StringIO() if wait_lines else None
    try:
        if err_cap is not None:
            with contextlib.redirect_stderr(err_cap):
                a = ap.parse_args(argv)
        else:
            a = ap.parse_args(argv)
    except SystemExit as exc:
        if err_cap is not None:
            sys.stderr.write(err_cap.getvalue())
            if exc.code not in (0, None):
                try:
                    run_ = _ARGV[_ARGV.index("--run") + 1] if "--run" in _ARGV and _ARGV.index("--run") + 1 < len(_ARGV) else ""
                    emit_line(error_event_line(run_, exc.code, "옵션 거부: " + (err_cap.getvalue().strip().splitlines() or ["?"])[-1]))
                except (OSError, ValueError):
                    pass
        raise
    if a.selftest:
        return selftest()
    if not a.cmd:
        ap.error("하위 명령이 필요하다 (자기검증은 --selftest)")
    if a.cmd == "audit" and not getattr(a, "audit_cmd", None):
        ap.error("audit 는 snapshot 이나 check 가 필요하다")
    if a.cmd != "json":
        warn_test_knobs()
    try:
        return {"run-create": cmd_run_create, "worker-start": cmd_worker_start,
                "worker-count": cmd_worker_count, "wait": cmd_wait, "ack": cmd_ack,
                "json": cmd_json, "audit": cmd_audit, "status": cmd_status, "collect": cmd_collect,
                "release": cmd_release, "settle": cmd_settle}[a.cmd](a)
    except CmdError as err:
        return emit_error(a, err)
    except OrcaError as exc:
        if getattr(a, "json", False):
            return emit_error(a, CmdError("orca_failed", str(exc), "Orca 가 떠 있는지 본다 — 연락이 끊긴 것은 워커가 죽은 것이 아니다(재시작하지 마라)"))
        eprint(f"⛔ [orca_batch] {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
