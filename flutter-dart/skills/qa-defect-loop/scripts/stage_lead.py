#!/usr/bin/env python3
"""stage_lead — 한 건 루프(qa-defect-loop)의 B3·B4 를 맡길 단계 담당의 입력을 한 줄로 준비한다.

왜 있나. 2026-11-25 사용자 결정(«Claude 설정 결정 3차» T3, 답 a «B3·B4 를 맡긴다»)으로 한 건 루프의 B3 원인 찾기와 B4 수정을
본 세션이 직접 하지 않고, 단계마다 새로 띄우는 담당(`qa-batch-fixer` 정의를 Agent 로)에게 맡긴다. 담당은 qa-batch 1·3단계와
같은 입력(pack·spec)을 받고 같은 결과 JSON 을 돌려준다. 그런데 한 건 루프에는 회차 폴더도, 묶음 계획도, 묶음 워크트리도 없다.
그래서 본 세션이 케이스마다 그 셋을 손으로 꾸며야 하는데, 손으로 하면 틀리기 쉽다(묶음 이름과 브랜치가 어긋나거나, 원장을 커밋하지
않은 채 띄워 결과 검사가 거부하거나, 앞 단계의 결과 파일이 남아 새 담당이 그것을 고쳐 쓰는 일). 이 도구가 그 준비를 맡는다.

  · 회차 폴더 대신 gitignore 된 `docs/designs/stage-handoff/qa-cases/<케이스>/` 를 쓴다(개발 루프의 단계 담당 자리와 같은 꼴).
  · 그 자리에 한 묶음짜리 계획 `<B3|B4>-<번호>-plan.json`(묶음 하나 = 지금 브랜치 · 이 케이스)을 쓰고,
    `context_pack.py pack --same-tree` 와 `spec` 으로 `<…>-pack.json` · `<…>-spec.md` 를 만든다. 번호는 담당을 새로 띄울 때마다
    올라가고 앞 번호의 파일을 덮지 않는다.
  · 담당 사본(`build/qa-batch/pack-<단계>.json`)은 한 건 루프에 담당이 하나뿐이라 새 pack 으로 바꾼다. 그래서 앞 담당이 아직 도는
    중에는 부르지 않는다. pack·spec 이 다 만들어진 뒤에만 앞 담당이 남긴 `build/qa-batch/result-<단계>.json` 을 `.prev-<k>` 로 옮겨
    새 담당이 이어 쓰지 않게 한다. pack·spec 이 거부되면 이번 번호의 계획·pack 을 지우고 앞 결과도 그대로 둔다.
  · Agent 호출 값(정의 이름·모델 별칭·effort)은 qa-batch/roles.json 의 diagnose·fix 를 읽어 찍는다(값을 여기 따로 적지 않는다).
  · 거부: 기본 브랜치(dev·main·master)나 떨어진 HEAD, 워크트리 맨 위가 아님, 원장(cases.json·cases-status.md)이나 케이스 폴더 밖의
    커밋하지 않은 변경(B4 는 케이스 폴더까지 깨끗해야 한다), 원장에 없는 케이스, 케이스 브랜치와 다른 브랜치, 단계 순서(B3 는 B2 통과
    뒤·B3 통과 전, B4 는 B3 통과 뒤·B4 통과 전·미해소 ⛔ 없음·시나리오 등록 뒤), roles.json 을 못 읽음.

  사용:
    stage_lead.py prepare --stage diagnose|fix --case <id> [--worktree <절대경로>] [--device <udid|없음>]
                          [--diagnosis-result <validate --out 사본>] [--now <ISO8601>]
    stage_lead.py --selftest

  prepare 가 끝에 찍는 것: 만든 파일 경로, Agent 호출 값(subagent_type · model · effort), 담당이 끝난 뒤 본 세션이 돌릴
  검사 명령(`worker_result.py validate … --out <인계 폴더>`). 마지막 stdout 줄은 spec 경로다 — 그 파일 내용을 Agent 프롬프트로 준다.
  exit: 0 정상 · 1 거부 · 2 사용법
  ⚠️ 원장(`qa_case.py`)은 읽기만 한다. 원장 기록·게이트·검증자 띄우기는 본 세션이 한다(`.claude/skills/_shared/stage-lead.md`).
"""
from __future__ import annotations

import argparse
import datetime
import glob
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
CONTEXT_PACK = os.path.join(HERE, "..", "..", "qa-batch", "scripts", "context_pack.py")
ROLES_PATH = os.path.join(HERE, "..", "..", "qa-batch", "roles.json")
WORKER_RESULT_REL = ".claude/skills/qa-batch/scripts/worker_result.py"
LEDGER_REL = "docs/renew-guide/qa-cases/cases.json"
STATUS_REL = "docs/renew-guide/qa-cases/cases-status.md"
HANDOFF_REL = "docs/designs/stage-handoff/qa-cases"
STAGES = ("diagnose", "fix")
LABEL = {"diagnose": "B3", "fix": "B4"}
BASE_BRANCHES = ("dev", "main", "master", "HEAD")

SINGLE_LOOP = ("한 건 루프(qa-defect-loop)의 단계 담당이다(2026-11-25 사용자 결정 «B3·B4 를 맡긴다»). 묶음 워크트리가 따로 없고 "
               "본 세션과 같은 워크트리·브랜치를 쓴다. 원장 기록·게이트·push·검증자 띄우기·사람에게 묻기·기기는 본 세션이 한다. "
               "Orca 의 ask 는 없다 — 사람 결정이 필요하면 결과 JSON 의 blocking_decisions 에 담아 돌려준다. "
               "셸은 늘 `cd <워크트리 절대경로> && …` 로 친다.")
OVERRIDES = {
    "diagnose": (SINGLE_LOOP,
                 "진단 카드는 docs/renew-guide/qa-cases/<케이스>/case.md 에 쓴다. B1·B2 가 쓴 절(관측·어디·재현·기획서 대조 표)은 지우거나 "
                 "고치지 않고, 그 뒤에 카드(열두 행 표)와 `## 기대 동작` 절을 잇는다. 카드 뒤에 `## 현상 도식` 절을 두고 mermaid 그림 하나를 "
                 "그린다(qa-defect-diagnose §3 의 그림 고르기 표 — B6 보고서 §3 이 옮긴다). 캡처는 pack 의 B2 증거(abs_path)를 annotate.py 로 "
                 "표시해 docs/designs/handoff/qa-cases/<케이스>/ 에 두고 capture_refs 에 annotated(src 포함)로 적는다. 정상과 나란히 놓는 "
                 "그림(stitch_compare)은 본 세션이 한다. spec 단계 줄의 «실행이 필요하면 ask 로 요청한다» 는 한 건 루프에서 결과 JSON 의 "
                 "rcm_test_paths 와 root_cause.verified=hypothesis 로 갈음한다 — 본 세션이 rcm 으로 돌려 답을 잇는다."),
    "fix": (SINGLE_LOOP,
            "회귀 테스트는 regression-test-author 의 red·prove 까지 하고 커밋해 돌려준다. 3b 의 기대 동작 검토자(isolated-adversarial-verifier)는 "
            "띄우지 않는다 — 한 건 루프는 본 세션이 띄운다. 시나리오 표·수정 후 캡처·게이트도 본 세션이 한다. 결과의 cases[].notes 에 "
            "검토에 줄 회귀 테스트 파일(태그 단 것과 import 하는 test/ 도우미)을 적는다."),
}


class Refuse(Exception):
    """준비를 하지 않는다(종료코드 1)."""


def eprint(*a):
    print(*a, file=sys.stderr)


def git(wt, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    p = subprocess.run(["git", "-C", wt, *args], capture_output=True, text=True, env=env)
    return p.returncode, p.stdout, p.stderr


def agent_values(stage, roles_path=ROLES_PATH):
    """Agent 호출 값(subagent_type, model, effort) — roles.json 의 diagnose·fix 가 정본이다(2026-11-25 사용자 결정 T3 «B3·B4 를
    맡긴다» 의 «qa-batch 1·3단계와 같은 일과 값»). 값을 여기 따로 적지 않아야 roles.json 을 바꿀 때 한 건 루프가 옛 값에 남지 않는다."""
    try:
        with open(roles_path, encoding="utf-8") as fh:
            role = (json.load(fh).get("roles") or {})[stage]
        return os.path.splitext(os.path.basename(role["agent_file"]))[0], role["model_alias"], role["effort"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise Refuse(f"roles.json 에서 {stage} 역할 값을 못 읽었다: {roles_path} ({exc})") from None


def dirty_paths(wt):
    rc, out, _ = git(wt, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    if rc != 0:
        raise Refuse(f"git status 를 못 읽었다: {wt}")
    parts, paths, i = out.split("\0"), [], 0
    while i < len(parts):
        ent = parts[i]
        if ent:
            paths.append(ent[3:])
            if "R" in ent[:2] or "C" in ent[:2]:
                i += 1
        i += 1
    return paths


def _phase(case, p):
    ph = (case.get("phases") or {}).get(p) or {}
    return ph.get("state") if isinstance(ph, dict) else None


def next_number(hdir, label):
    nums = [int(m.group(1)) for f in (os.listdir(hdir) if os.path.isdir(hdir) else [])
            for m in [re.match(rf"^{label}-(\d+)-", f)] if m]
    return max(nums, default=0) + 1


def batch_slug(branch):
    """worker_result.py save_copy 가 사본 이름에 쓰는 묶음 표기와 같은 규칙(자기 시험이 그 함수와 대조한다)."""
    return re.sub(r"[^A-Za-z0-9._-]+", "-", branch or "").strip("-") or "batch"


def latest_diagnosis_copy(hdir, branch, cid):
    """worker_result.py validate --out 이 남긴 진단 결과 사본 가운데 이 케이스를 담은 가장 최근 것(옆에 .sha256 이 있는 것만)."""
    slug = batch_slug(branch)
    cands = []
    for p in glob.glob(os.path.join(hdir, f"result-diagnose-{glob.escape(slug)}*.json")):
        name = os.path.basename(p)
        if not re.fullmatch(rf"result-diagnose-{re.escape(slug)}(-\d+)?\.json", name) or not os.path.isfile(p + ".sha256"):
            continue
        try:
            with open(p, encoding="utf-8") as fh:
                ids = json.load(fh).get("case_ids") or []
        except (OSError, ValueError, AttributeError):
            continue
        if cid in ids:
            cands.append(p)
    return max(cands, key=os.path.getmtime) if cands else None


def check_inputs(wt, stage, cid):
    rc, top, _ = git(wt, "rev-parse", "--show-toplevel")
    if rc != 0 or os.path.realpath(top.strip()) != wt:
        raise Refuse(f"워크트리 맨 위가 아니다: {wt}")
    rc, br, _ = git(wt, "rev-parse", "--abbrev-ref", "HEAD")
    branch = br.strip()
    if rc != 0 or branch in BASE_BRANCHES:
        raise Refuse(f"지금 브랜치가 {branch or '없음'} 이다 — 담당은 지금 브랜치에 커밋하므로 케이스 브랜치(fix/qa-…)에 선 트리에서 "
                     f"준비한다")
    try:
        with open(os.path.join(wt, LEDGER_REL), encoding="utf-8") as fh:
            ledger = json.load(fh)
    except (OSError, ValueError) as exc:
        raise Refuse(f"원장을 못 읽었다: {LEDGER_REL} ({exc})") from None
    case = next((c for c in ledger.get("cases") or [] if isinstance(c, dict) and c.get("id") == cid), None)
    if case is None:
        raise Refuse(f"원장에 없는 케이스다: {cid}")
    if case.get("branch") and case["branch"] != branch:
        raise Refuse(f"케이스 브랜치({case['branch']})와 지금 브랜치({branch})가 다르다 — 담당이 커밋할 브랜치가 케이스 브랜치여야 "
                     f"게이트 기록이 묶인다. `qa_case.py set-branch {cid} --branch {branch}` 로 맞추거나 그 브랜치로 옮긴다")
    allowed = (f"docs/renew-guide/qa-cases/{cid}/", f"docs/designs/handoff/qa-cases/{cid}/")
    dirty = dirty_paths(wt)
    if stage == "fix":
        bad = dirty
        why = "B4 담당은 커밋한 트리에서 시작한다(결과 검사가 base..HEAD 의 diff 를 담당이 선언한 파일과 맞춘다)"
    else:
        bad = [p for p in dirty if not p.startswith(allowed)]
        why = "B3 담당이 돌아온 뒤 결과 검사가 케이스 폴더 밖 변경을 «진단인데 코드를 고쳤다» 로 거부한다"
    if bad:
        ledger_hit = [p for p in bad if p in (LEDGER_REL, STATUS_REL)]
        raise Refuse(f"커밋하지 않은 변경이 있다: {bad[:8]} — {why}. 본 세션이 바꾼 파일"
                     f"{'(원장 ' + ', '.join(ledger_hit) + ' 포함)' if ledger_hit else ''}은 먼저 커밋하고, 이 케이스와 무관한 임시 "
                     f"파일은 치우거나 워크트리 밖으로 옮긴다")
    if stage == "diagnose":
        if _phase(case, "B2") != "pass":
            raise Refuse(f"{cid}: B2 가 pass 가 아니다({_phase(case, 'B2')}) — 재현 없이 진단 없다(I-1)")
        if _phase(case, "B3") == "pass":
            raise Refuse(f"{cid}: B3 가 이미 pass 다 — 다시 진단하려면 원장을 먼저 되돌린다")
    else:
        if _phase(case, "B3") != "pass":
            raise Refuse(f"{cid}: B3 가 pass 가 아니다({_phase(case, 'B3')}) — 진단 카드가 원장에 걸린 뒤에 B4 담당을 띄운다")
        if _phase(case, "B4") == "pass":
            raise Refuse(f"{cid}: B4 가 이미 pass 다")
        opens = [b.get("id") for b in case.get("blocks") or [] if isinstance(b, dict) and not b.get("resolved_at")]
        if opens:
            raise Refuse(f"{cid}: 미해소 ⛔ {opens} 가 있다 — 답을 resolve-block 으로 적고 원장을 커밋한 뒤 B4 담당을 띄운다(I-5)")
        if not (case.get("scenarios") or {}).get("path"):
            raise Refuse(f"{cid}: 시나리오가 원장에 없다 — qa-defect-fix §0 의 시나리오 저자를 담당보다 먼저 띄워 set-scenarios 까지 "
                         f"끝낸다(수정 diff 가 생기기 전에 써야 한다)")
    return branch, case


def run_tool(args):
    p = subprocess.run([sys.executable, os.path.realpath(CONTEXT_PACK), *args], capture_output=True, text=True)
    if p.returncode != 0:
        raise Refuse(f"context_pack.py {args[0]} 가 거부했다(종료코드 {p.returncode}): {(p.stderr or p.stdout).strip()[-600:]}")
    return p.stdout.strip().splitlines()[-1]


def prepare(a):
    """계획·pack·spec 을 만든다. pack·spec 가운데 하나라도 거부되면 이번 번호의 계획·pack 을 지우고, 앞 담당의 결과 파일은
    옮기지 않는다(번호를 허비하지 않고, 끊긴 세션이 이어받을 결과를 남겨 둔다). 앞 담당이 아직 도는 중에는 부르지 않는다 —
    담당이 읽는 사본(build/qa-batch/pack-<단계>.json)을 새 pack 으로 바꾼다."""
    stage, cid = a.stage, a.case
    if stage != "fix" and a.diagnosis_result:
        raise Refuse("--diagnosis-result 는 B4(fix) 준비에만 준다")
    sub, model, effort = agent_values(stage)
    wt = os.path.realpath(a.worktree or ROOT)
    branch, _case = check_inputs(wt, stage, cid)
    label = LABEL[stage]
    hdir = os.path.join(wt, HANDOFF_REL, cid)
    os.makedirs(hdir, exist_ok=True)
    n = next_number(hdir, label)
    stem = os.path.join(hdir, f"{label}-{n}")
    now = a.now or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    dres = None
    if stage == "fix":
        dres = os.path.realpath(a.diagnosis_result) if a.diagnosis_result else latest_diagnosis_copy(hdir, branch, cid)
    plan = {"generated_at": now, "unbatched": [], "loop": "qa-defect-loop",
            "batches": [{"order": 1, "branch": branch, "cases": [cid], "depends_on": [],
                         "note": f"한 건 루프 · {label} 단계 담당 {n}번", "needs_review": False, "needs_review_cases": []}]}
    plan_path, pack_out = stem + "-plan.json", stem + "-pack.json"
    with open(plan_path, "x", encoding="utf-8") as fh:
        json.dump(plan, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    pack_args = ["pack", "--stage", stage, "--batch", branch, "--round-dir", hdir, "--ledger", os.path.join(wt, LEDGER_REL),
                 "--plan", plan_path, "--case", cid, "--worktree", wt, "--same-tree", "--replace-copy", "--now", now,
                 "--out", pack_out]
    for o in OVERRIDES[stage]:
        pack_args += ["--override", o]
    if dres:
        pack_args += ["--diagnosis-result", dres]
    try:
        pack_path = run_tool(pack_args)
        spec_path = run_tool(["spec", "--stage", stage, "--batch", branch, "--pack", pack_path, "--worktree", wt, "--cases", cid,
                              "--device", a.device or "없음", "--out", stem + "-spec.md"])
    except Refuse:
        for f in (plan_path, pack_out):
            if os.path.exists(f):
                os.remove(f)
        raise
    moved = None
    result_path = os.path.join(wt, "build", "qa-batch", f"result-{stage}.json")
    if os.path.exists(result_path):
        k = 1
        while os.path.exists(f"{result_path}.prev-{k}"):
            k += 1
        moved = f"{result_path}.prev-{k}"
        os.replace(result_path, moved)
    worker_copy = os.path.join(wt, "build", "qa-batch", f"pack-{stage}.json")
    print(f"인계 폴더  : {hdir}")
    print(f"계획       : {plan_path}")
    print(f"pack       : {pack_path}")
    if stage == "fix":
        print(f"진단 결과  : {dres}" if dres else
              "진단 결과  : 없음 — 인계 폴더에 검사를 통과한 진단 결과 사본이 없어 pack 에는 원장의 진단 카드(plan 증거)만 실린다")
    if moved:
        print(f"앞 결과    : {result_path} → {moved}")
    print(f"Agent      : subagent_type {sub} · model \"{model}\" · effort \"{effort}\" · 프롬프트 = spec 파일 내용 그대로")
    print(f"끝난 뒤    : python3 {WORKER_RESULT_REL} validate --result {result_path} --worktree {wt} --stage {stage} "
          f"--pack {worker_copy} --out {hdir}")
    print(spec_path)
    return 0


# ---------------------------------------------------------------- 자기검증
def _w(root, rel, body):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    data = body if isinstance(body, bytes) else body.encode("utf-8")
    with open(p, "wb") as fh:
        fh.write(data)
    import hashlib
    return hashlib.sha256(data).hexdigest()


def _g(wt, *args):
    rc, out, err = git(wt, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args)
    if rc != 0:
        raise RuntimeError(f"git {' '.join(args)} 실패: {err}")
    return out.strip()


CARD = """# c1 입력창이 바닥에 붙는다

## 1. 관측

입력창 아래 끝이 막대에 닿는다.

## 2. 어디·무엇이 맞나

자유대화 입력창. 기대: 막대 위로 띄운다(사용자 신고).

## 2b. 재현

자유대화를 열고 키보드 없이 캡처한다.

## 진단 카드

| 행 | 내용 |
|---|---|
| 캡처 | ann.png 의 ① |
| 고장 난 사용자 결과 | 입력창이 막대에 붙는다 |
| 서버가 주는 것 | 앱이 전부 정한다 |
| 앱이 정하는 것 | 바닥 여백 ① |
| 실측 | 0pt · 표본 2 |
| 재현 | iPhone 16 Pro · dev |
| 왜 이렇게 됐나 | 안전 영역을 빼먹은 커밋 |
| 결정 | 없음 |
| 코드 · 반영 계획 | lib/feature/x/a.dart:12 바닥 여백을 12 로 · 위젯 테스트로 잠근다 |
| 책임 층 | ui — lib/feature/x/a.dart:12 |
| 그 층에서 빨개질 테스트 | test/feature/x/a_regression_test.dart — 여백 12 |
| 다른 화면 영향 | 없음 — grep 결과 하나 |

## 기대 동작

<!-- ac-prefix: BARGAP -->
- BARGAP-01 · 입력창 아래 끝과 막대 사이가 12 떨어진다
- BARGAP-02 · 그 간격이 기기마다 같아 보인다 (기기)

## 현상 도식

```mermaid
flowchart TD
  A[열림] --> B[바닥 여백 0]
```
"""


def _sandbox(sb):
    wt = os.path.realpath(os.path.join(sb, "wt"))
    os.makedirs(wt)
    _g(wt, "init", "-q", "-b", "fix/qa-bargap")
    _w(wt, ".gitignore", "/build/\ndocs/designs/\n")
    _w(wt, "lib/feature/x/a.dart", "".join(f"// a {i}\n" for i in range(1, 31)))
    _w(wt, "test/feature/x/a_test.dart", "void main() {}\n")
    _w(wt, "docs/renew-guide/qa-cases/c1/case.md", CARD.split("## 진단 카드")[0])
    cap = _w(wt, "docs/designs/handoff/qa-cases/c1/cap.png", b"\x89PNG cap")
    ctl = _w(wt, "docs/designs/handoff/qa-cases/c1/ctl.png", b"\x89PNG ctl")
    case = {"id": "c1", "title": "입력창이 바닥에 붙는다", "feature": "x", "branch": "fix/qa-bargap", "kind": "defect",
            "status": "active", "reported": {"at": "2026-11-25T09:00:00+0900", "raw": "입력창이 바닥에 붙어요"},
            "expected": {"source": "user", "ref": "신고", "text": "막대 위로 띄운다"},
            "repro": {"confirmed": True, "attempts": 2, "successes": 2, "recipe": "자유대화를 연다", "flaky": False},
            "phases": {p: {"state": "pass" if p in ("B1", "B2") else "pending", "at": None, "note": ""}
                       for p in ("B1", "B2", "B3", "B4", "B5", "B6")},
            "artifacts": {"docs": "docs/renew-guide/qa-cases/c1", "handoff": "docs/designs/handoff/qa-cases/c1"},
            "evidence": [{"kind": "capture", "at": "x", "note": "지금 화면", "path": "docs/designs/handoff/qa-cases/c1/cap.png",
                          "sha256": cap},
                         {"kind": "control_capture", "at": "x", "note": "정상", "path": "docs/designs/handoff/qa-cases/c1/ctl.png",
                          "sha256": ctl}],
            "blocks": []}
    _w(wt, LEDGER_REL, json.dumps({"schema_version": 1, "cases": [case]}, ensure_ascii=False, indent=1))
    _w(wt, STATUS_REL, "# 현황\n")
    _g(wt, "add", "-A")
    _g(wt, "commit", "-qm", "base")
    return wt, case


def _load(name, path):
    import importlib.util
    import warnings
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    keep = sys.dont_write_bytecode
    sys.dont_write_bytecode = True   # 스킬 폴더에 바이트코드를 남기지 않는다
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)   # 불러오는 파일의 문자열 경고는 이 검사의 대상이 아니다
            spec.loader.exec_module(m)
    finally:
        sys.dont_write_bytecode = keep
    return m


def selftest():
    fails, ran = [], [0]

    def check(name, cond):
        ran[0] += 1
        if not cond:
            fails.append(name)
            print(f"   ✗ {name}")

    def refuses(f, *words):
        try:
            f()
        except Refuse as exc:
            ok = all(w in str(exc) for w in words)
            if not ok:
                print(f"      (거부 문구: {exc})")
            return ok
        except Exception as exc:  # noqa: BLE001
            print(f"      (거부가 아니라 {type(exc).__name__}: {exc})")
            return False
        return False

    def ns(**kw):
        d = dict(stage="diagnose", case="c1", worktree=wt, device=None, diagnosis_result=None, now="2026-11-25T01:00:00Z")
        d.update(kw)
        return argparse.Namespace(**d)

    def done_cmd(text):
        """prepare 가 찍은 «끝난 뒤» 줄의 명령을 그대로 argv 로 — 시험이 자기 argv 로 돌리면 찍힌 명령이 틀려도 모른다."""
        line = next((ln for ln in text.splitlines() if ln.startswith("끝난 뒤")), "")
        argv = shlex.split(line.split(":", 1)[1]) if ":" in line else []
        return [sys.executable] + argv[1:] if argv[:1] == ["python3"] else [sys.executable, "-c", "raise SystemExit(9)"]

    def quiet(f):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            f()
        return buf.getvalue()

    sb = tempfile.mkdtemp(prefix="stage-lead-selftest-")
    try:
        wt, case = _sandbox(sb)
        hdir = os.path.join(wt, HANDOFF_REL, "c1")
        led_path = os.path.join(wt, LEDGER_REL)

        # ── 거부
        _w(wt, LEDGER_REL, open(led_path, encoding="utf-8").read() + "\n")
        check("원장을 커밋하지 않았으면 B3 준비를 거부한다(결과 검사가 원장 변경을 거부하는 자리)",
              refuses(lambda: prepare(ns()), "커밋하지 않은 변경", "원장"))
        _g(wt, "checkout", "-q", "--", LEDGER_REL)
        _w(wt, "lib/feature/x/a.dart", "// 고친 줄\n")
        check("케이스 폴더 밖 코드 변경이 있으면 B3 준비를 거부한다", refuses(lambda: prepare(ns()), "lib/feature/x/a.dart"))
        _g(wt, "checkout", "-q", "--", "lib/feature/x/a.dart")
        check("원장에 없는 케이스는 거부한다", refuses(lambda: prepare(ns(case="c404")), "c404"))
        check("워크트리 맨 위가 아니면 거부한다", refuses(lambda: prepare(ns(worktree=os.path.join(wt, "lib"))), "맨 위"))
        for base_br in ("main", "master"):
            _g(wt, "checkout", "-q", "-b", base_br)
            check(f"기본 브랜치({base_br})에서는 거부한다", refuses(lambda: prepare(ns()), f"지금 브랜치가 {base_br}"))
            _g(wt, "checkout", "-q", "fix/qa-bargap")
        _g(wt, "checkout", "-q", "--detach")
        check("떨어진 HEAD 에서는 거부한다", refuses(lambda: prepare(ns()), "지금 브랜치가 HEAD"))
        _g(wt, "checkout", "-q", "fix/qa-bargap")
        _g(wt, "checkout", "-q", "-b", "dev")
        check("기본 브랜치(dev)에서는 거부한다(케이스 브랜치 대조보다 먼저)", refuses(lambda: prepare(ns()), "지금 브랜치가 dev"))
        _g(wt, "checkout", "-q", "-b", "fix/qa-other")
        check("케이스 브랜치와 지금 브랜치가 다르면 거부한다", refuses(lambda: prepare(ns()), "set-branch"))
        _g(wt, "checkout", "-q", "fix/qa-bargap")
        led = json.load(open(led_path, encoding="utf-8"))
        led["cases"][0]["phases"]["B2"]["state"] = "pending"
        _w(wt, LEDGER_REL, json.dumps(led, ensure_ascii=False, indent=1))
        _g(wt, "commit", "-qam", "b2 pending")
        check("B2 통과 전에는 B3 담당을 준비하지 않는다", refuses(lambda: prepare(ns()), "B2"))
        led["cases"][0]["phases"]["B2"]["state"] = "pass"
        _w(wt, LEDGER_REL, json.dumps(led, ensure_ascii=False, indent=1))
        _g(wt, "commit", "-qam", "b2 pass")
        check("B3 통과 전에는 B4 담당을 준비하지 않는다", refuses(lambda: prepare(ns(stage="fix")), "B3"))
        check("담당 준비가 거부되면 인계 폴더에 계획을 남기지 않는다",
              not glob.glob(os.path.join(hdir, "B3-*-plan.json")) and not glob.glob(os.path.join(hdir, "B4-*-plan.json")))

        # ── B3 준비
        _w(wt, "docs/renew-guide/qa-cases/c1/case.md", CARD.split("## 진단 카드")[0] + "\n<!-- B1·B2 덧쓰기 -->\n")
        _w(wt, "build/qa-batch/result-diagnose.json", "{\"앞\": \"담당\"}")
        out = quiet(lambda: prepare(ns()))
        last = out.strip().splitlines()[-1]
        check("케이스 폴더만 바뀐 트리에서 B3 준비가 되고 마지막 줄이 spec 경로다", last == os.path.join(hdir, "B3-1-spec.md"))
        plan = json.load(open(os.path.join(hdir, "B3-1-plan.json"), encoding="utf-8"))
        check("계획은 묶음 하나 = 지금 브랜치 · 이 케이스다",
              [(b["branch"], b["cases"]) for b in plan["batches"]] == [("fix/qa-bargap", ["c1"])])
        pack = json.load(open(os.path.join(hdir, "B3-1-pack.json"), encoding="utf-8"))
        check("pack 은 같은 트리·진단 단계·HEAD base 다",
              pack["stage"] == "diagnose" and pack["worktree"] == wt and pack["base_sha"] == _g(wt, "rev-parse", "HEAD"))
        texts = [o["text"] for o in pack.get("session_overrides") or []]
        check("pack 에 한 건 루프 지시(진단 카드 자리·현상 도식)가 실린다",
              texts == list(OVERRIDES["diagnose"]) and "현상 도식" in texts[1] and "B1·B2" in texts[1])
        check("pack 에 B2 증거가 절대경로로 실린다",
              {e["kind"] for e in pack["cases"][0]["evidence"]} == {"capture", "control_capture"}
              and all(e.get("abs_path", "").startswith(wt) for e in pack["cases"][0]["evidence"]))
        spec = open(last, encoding="utf-8").read()
        check("spec 은 진단 단계 줄·기기 미배분·담당 사본 경로를 적는다",
              "단계     : 1(진단만" in spec and "기기 미배분" in spec and os.path.join(wt, "build/qa-batch/pack-diagnose.json") in spec)
        roles = json.load(open(ROLES_PATH, encoding="utf-8"))["roles"]
        want = {st: (os.path.splitext(os.path.basename(roles[st]["agent_file"]))[0], roles[st]["model_alias"], roles[st]["effort"])
                for st in STAGES}
        check("Agent 값은 roles.json 의 diagnose 값(정의 이름·별칭·effort)이다",
              agent_values("diagnose") == want["diagnose"]
              and 'subagent_type {} · model "{}" · effort "{}"'.format(*want["diagnose"]) in out)
        check("roles.json 을 못 읽으면 준비를 거부한다",
              refuses(lambda: agent_values("diagnose", os.path.join(sb, "없는-roles.json")), "roles.json"))
        check("앞 담당의 결과 파일은 .prev 로 옮겨 새 담당이 이어 쓰지 않는다",
              not os.path.exists(os.path.join(wt, "build/qa-batch/result-diagnose.json"))
              and os.path.exists(os.path.join(wt, "build/qa-batch/result-diagnose.json.prev-1")))
        _w(wt, "build/qa-batch/result-diagnose.json", "{\"둘째\": \"담당\"}")
        out2 = quiet(lambda: prepare(ns()))
        check("다시 준비하면 번호가 올라가고 앞 번호를 덮지 않는다",
              out2.strip().splitlines()[-1] == os.path.join(hdir, "B3-2-spec.md")
              and json.load(open(os.path.join(hdir, "B3-1-pack.json"), encoding="utf-8")) == pack)
        check("앞 결과가 또 있으면 .prev-2 로 옮기고 .prev-1 은 그대로 둔다",
              open(os.path.join(wt, "build/qa-batch/result-diagnose.json.prev-1"), encoding="utf-8").read() == "{\"앞\": \"담당\"}"
              and os.path.exists(os.path.join(wt, "build/qa-batch/result-diagnose.json.prev-2")))

        # ── 담당이 카드를 쓰고 결과를 남겼다고 치고 — 결과 검사·원장 규칙이 카드 꼴을 받는지
        _w(wt, "docs/renew-guide/qa-cases/c1/case.md", CARD)
        ann = _w(wt, "docs/designs/handoff/qa-cases/c1/ann.png", b"\x89PNG ann")
        base = _g(wt, "rev-parse", "HEAD")
        res = {"schema_version": 1, "stage": "diagnose", "status": "ok", "run_id": None, "dispatch_id": None,
               "batch": "fix/qa-bargap", "worktree": wt, "base_sha": base, "head_sha": base, "case_ids": ["c1"],
               "cases": [{"case_id": "c1",
                          "root_cause": {"summary": "바닥 여백이 0 이다", "verified": "hypothesis", "verification_note": "rcm 확인 필요"},
                          "affected_files": [{"path": "lib/feature/x/a.dart", "line_start": 12, "line_end": 12}],
                          "cause_layer": "ui", "layer_evidence": "lib/feature/x/a.dart:12 이 여백을 정한다",
                          "proposed_changes": [{"path": "lib/feature/x/a.dart", "change": "여백 12"}],
                          "regression_plan": {"test_path": "test/feature/x/a_regression_test.dart", "assertion": "여백 12",
                                              "red_expected": "수정 전 0", "fail_open_check": "입력창을 지우면 못 찾는다"},
                          "other_screens_impact": {"none": True, "evidence": "grep 결과 하나"},
                          "capture_refs": [{"kind": "annotated", "path": "docs/designs/handoff/qa-cases/c1/ann.png",
                                            "sha256": ann, "src": "docs/designs/handoff/qa-cases/c1/cap.png", "note": "①"}],
                          "card_path": "docs/renew-guide/qa-cases/c1/case.md"}],
               "blocking_decisions": [], "new_case_candidates": [], "prescan_corrections": [],
               "rcm_test_paths": ["test/feature/x/a_test.dart"], "next_action": "ready_for_fix", "logs": []}
        _w(wt, "build/qa-batch/result-diagnose.json", json.dumps(res, ensure_ascii=False))
        vr = subprocess.run(done_cmd(out2), cwd=ROOT, capture_output=True, text=True)
        first_copy = latest_diagnosis_copy(hdir, "fix/qa-bargap", "c1")
        check("B3 준비가 찍은 «끝난 뒤» 명령 그대로 진단 결과가 검사를 통과하고 인계 폴더에 사본이 남는다",
              vr.returncode == 0 and first_copy is not None)
        if vr.returncode != 0:
            print("      " + (vr.stdout + vr.stderr).strip()[-600:])
        wr = _load("stage_lead_worker_result", os.path.join(ROOT, WORKER_RESULT_REL))
        slug_dir = os.path.join(sb, "slug")
        got = wr.save_copy(slug_dir, "diagnose", "fix/qa+bar gap", b"{}")
        got = got[0] if isinstance(got, tuple) else got
        check("사본 이름의 묶음 표기가 worker_result.save_copy 와 같다(/ 밖의 문자도)",
              os.path.basename(got) == f"result-diagnose-{batch_slug('fix/qa+bar gap')}.json")
        other = os.path.join(hdir, "result-diagnose-fix-qa-bargap-7.json")
        _w(hdir, os.path.basename(other), json.dumps({"case_ids": ["c9"]}))
        _w(hdir, os.path.basename(other) + ".sha256", "x\n")
        os.utime(other, (2_000_000_000, 2_000_000_000))
        check("더 새 사본이라도 이 케이스를 담지 않으면 고르지 않는다", latest_diagnosis_copy(hdir, "fix/qa-bargap", "c1") == first_copy)
        check("이 케이스의 사본이 없으면 None 이다", latest_diagnosis_copy(hdir, "fix/qa-bargap", "c404") is None)
        os.remove(other)
        os.remove(other + ".sha256")
        newer = os.path.join(hdir, "result-diagnose-fix-qa-bargap-2.json")
        _w(hdir, os.path.basename(newer), json.dumps({"case_ids": ["c1"]}))
        _w(hdir, os.path.basename(newer) + ".sha256", "x\n")
        os.utime(newer, (2_000_000_000, 2_000_000_000))
        check("이 케이스를 담은 사본이 둘이면 더 새것(다시 돌린 B3)을 고른다", latest_diagnosis_copy(hdir, "fix/qa-bargap", "c1") == newer)
        os.remove(newer + ".sha256")
        check("  .sha256 짝이 없는 사본은 더 새것이라도 고르지 않는다", latest_diagnosis_copy(hdir, "fix/qa-bargap", "c1") == first_copy)
        os.remove(newer)
        alien = os.path.join(hdir, "result-diagnose-fix-qa-bargap-old.json")
        _w(hdir, os.path.basename(alien), json.dumps({"case_ids": ["c1"]}))
        _w(hdir, os.path.basename(alien) + ".sha256", "x\n")
        os.utime(alien, (2_000_000_000, 2_000_000_000))
        check("  묶음 표기 뒤가 번호가 아닌 이름(다른 묶음)은 고르지 않는다", latest_diagnosis_copy(hdir, "fix/qa-bargap", "c1") == first_copy)
        os.remove(alien)
        os.remove(alien + ".sha256")
        sb_scripts = os.path.join(wt, "scripts")
        os.makedirs(sb_scripts, exist_ok=True)
        shutil.copy(os.path.join(ROOT, "scripts", "ac_trace.py"), os.path.join(sb_scripts, "ac_trace.py"))
        qc = _load("stage_lead_qa_case", os.path.join(HERE, "qa_case.py"))

        def b3_ok(c):
            import contextlib
            import io
            try:
                with contextlib.redirect_stderr(io.StringIO()):   # 거부 문구는 기대한 출력이다
                    qc._check_ac_spec(c, wt)
                return True
            except SystemExit:
                return False
        check("카드 꼴 case.md 의 `## 기대 동작` 이 원장의 B3 기대 동작 검사를 통과한다", b3_ok(case))
        _w(wt, "docs/renew-guide/qa-cases/c1/case.md", CARD.replace("<!-- ac-prefix: BARGAP -->\n", ""))
        check("  (대조) 접두어 선언을 지우면 같은 검사가 거부한다", not b3_ok(case))
        _w(wt, "docs/renew-guide/qa-cases/c1/case.md", CARD)
        act = _load("stage_lead_ac_trace", os.path.join(sb_scripts, "ac_trace.py"))
        _w(wt, "test/feature/x/a_regression_test.dart",
           "@Tags(['regression'])\nlibrary;\nvoid main() { testWidgets('[BARGAP-01] 여백 12', (t) async {}); }\n")
        rr = act.check("docs/renew-guide/qa-cases/c1/case.md", wt, test_files=["test/feature/x/a_regression_test.dart"])
        check("카드의 기대 동작 ID 를 단 회귀 테스트가 B4 의 태그 대조를 통과한다", not rr["problems"])
        _w(wt, "test/feature/x/a_regression_test.dart", "void main() { testWidgets('여백 12', (t) async {}); }\n")
        rr = act.check("docs/renew-guide/qa-cases/c1/case.md", wt, test_files=["test/feature/x/a_regression_test.dart"])
        check("  (대조) 태그를 지우면 같은 대조가 거부한다", bool(rr["problems"]))
        os.remove(os.path.join(wt, "test/feature/x/a_regression_test.dart"))
        shutil.rmtree(sb_scripts)

        # ── B4 준비 — 본 세션이 원장에 B3·시나리오를 적고 커밋했다고 친다
        led = json.load(open(led_path, encoding="utf-8"))
        led["cases"][0]["phases"]["B3"]["state"] = "pass"
        _w(wt, LEDGER_REL, json.dumps(led, ensure_ascii=False, indent=1))
        _g(wt, "add", "-A")
        _g(wt, "commit", "-qm", "b3 pass")
        check("B3 가 이미 pass 면 B3 담당을 준비하지 않는다", refuses(lambda: prepare(ns()), "B3 가 이미 pass"))
        check("시나리오를 등록하기 전에는 B4 담당을 준비하지 않는다", refuses(lambda: prepare(ns(stage="fix")), "시나리오"))
        _w(wt, "docs/renew-guide/qa-cases/c1/scenarios.md", "| # | 축 |\n|---|---|\n| 1 | 핵심 |\n")
        led["cases"][0]["scenarios"] = {"path": "docs/renew-guide/qa-cases/c1/scenarios.md", "count": 1}
        _w(wt, LEDGER_REL, json.dumps(led, ensure_ascii=False, indent=1))
        check("B4 는 케이스 폴더 변경도 커밋해야 준비한다", refuses(lambda: prepare(ns(stage="fix")), "커밋하지 않은 변경"))
        led["cases"][0]["blocks"] = [{"id": "BLK1", "q": "[POLICY] 여백은? 기본(추천): 12", "answer": None,
                                      "opened_at": "x", "resolved_at": None}]
        _w(wt, LEDGER_REL, json.dumps(led, ensure_ascii=False, indent=1))
        _g(wt, "add", "-A")
        _g(wt, "commit", "-qm", "scenarios + block")
        check("미해소 ⛔ 가 있으면 pack 을 만들기 전에(입력 검사에서) B4 준비를 거부한다",
              refuses(lambda: prepare(ns(stage="fix")), "미해소", "BLK1", "원장을 커밋한 뒤 B4 담당을 띄운다"))
        led["cases"][0]["blocks"][0].update(answer="12 로", resolved_at="y")
        _w(wt, LEDGER_REL, json.dumps(led, ensure_ascii=False, indent=1))
        _g(wt, "commit", "-qam", "resolve")
        check("B3 준비에 --diagnosis-result 를 주면 거부한다(B4 에만 준다)",
              refuses(lambda: prepare(ns(diagnosis_result="/x.json")), "B4"))
        _w(wt, "build/qa-batch/result-fix.json", "{\"앞\": \"수정\"}")
        check("pack 이 거부되면 준비 전체를 거부한다",
              refuses(lambda: prepare(ns(stage="fix", diagnosis_result=os.path.join(sb, "없는.json"))), "context_pack.py pack"))
        check("  그때 이번 번호의 계획을 지우고 앞 결과를 옮기지 않는다",
              not glob.glob(os.path.join(hdir, "B4-*")) and os.path.exists(os.path.join(wt, "build/qa-batch/result-fix.json")))
        out = quiet(lambda: prepare(ns(stage="fix")))
        fpack = json.load(open(os.path.join(hdir, "B4-1-pack.json"), encoding="utf-8"))
        check("B4 준비는 인계 폴더의 검사 통과 진단 결과를 골라 pack 에 원인·계획을 싣는다",
              "진단 결과  :" in out and (fpack["cases"][0].get("diagnosis") or {}).get("result", {}).get("cause_layer") == "ui")
        check("B4 pack 에 한 건 루프 지시(검토자는 본 세션)가 실린다",
              [o["text"] for o in fpack.get("session_overrides") or []] == list(OVERRIDES["fix"]))
        check("Agent 값은 roles.json 의 fix 값이다",
              agent_values("fix") == want["fix"] and 'subagent_type {} · model "{}" · effort "{}"'.format(*want["fix"]) in out)
        check("거부 뒤 다시 준비하면 번호를 허비하지 않고(B4-1) 그때 앞 결과를 옮긴다",
              out.strip().splitlines()[-1] == os.path.join(hdir, "B4-1-spec.md")
              and os.path.exists(os.path.join(wt, "build/qa-batch/result-fix.json.prev-1")))
        check("B4 spec 은 수정 단계 줄을 적는다",
              "단계     : 3(수정" in open(out.strip().splitlines()[-1], encoding="utf-8").read())
        check("B3 와 B4 번호는 따로 센다", os.path.isfile(os.path.join(hdir, "B4-1-spec.md"))
              and os.path.isfile(os.path.join(hdir, "B3-2-spec.md")))
        check("인계 폴더는 gitignore 자리다(커밋되지 않는다)", not any(p.startswith(HANDOFF_REL) for p in dirty_paths(wt)))

        # ── 담당이 고치고 커밋했다고 치고 — 같은 트리의 수정 결과가 결과 검사를 통과하는지
        fbase = fpack["base_sha"]
        _w(wt, "lib/feature/x/a.dart", "".join(f"// a {i}\n" for i in range(1, 12)) + "// 여백 12\n"
           + "".join(f"// a {i}\n" for i in range(13, 31)))
        _w(wt, "test/feature/x/a_regression_test.dart",
           "@Tags(['regression'])\nlibrary;\nvoid main() { testWidgets('[BARGAP-01] 여백 12', (t) async {}); }\n")
        _g(wt, "add", "-A")
        _g(wt, "commit", "-qm", "fix: 여백 12")
        head = _g(wt, "rev-parse", "HEAD")
        logs = {n: f"build/qa-batch/logs/{n}.log" for n in ("red", "green", "eq", "defect", "del")}
        for n, rel in logs.items():
            _w(wt, rel, f"{n} 출력\n")

        def run(n, code):
            return {"cmd": "flutter test test/feature/x/a_regression_test.dart", "exit_code": code, "log_path": logs[n]}
        fres = {"schema_version": 1, "stage": "fix", "status": "ok", "run_id": None, "dispatch_id": None,
                "batch": "fix/qa-bargap", "worktree": wt, "base_sha": fbase, "head_sha": head, "case_ids": ["c1"],
                "cases": [{"case_id": "c1", "changed_files": [{"path": "lib/feature/x/a.dart", "change": "M"},
                                                              {"path": "test/feature/x/a_regression_test.dart", "change": "A"}],
                           "test_files": ["test/feature/x/a_regression_test.dart"],
                           "red_check": run("red", 1), "green_check": run("green", 0),
                           "mutation_checks": {"equivalent_refactor": {"expected": "green", "observed": "green", "log_path": logs["eq"]},
                                               "defect_in_refactor": {"expected": "red", "observed": "red", "log_path": logs["defect"]},
                                               "target_deleted": {"expected": "red", "observed": "red", "log_path": logs["del"]}},
                           "commit_sha": head, "leftover": []}],
                "blocking_decisions": [], "new_case_candidates": [], "prescan_corrections": [], "rcm_test_paths": [],
                "next_action": "ready_for_gate",
                "logs": [{"kind": "test", "path": rel, "sha256": _w(wt, rel, f"{n} 출력\n")} for n, rel in sorted(logs.items())]}
        _w(wt, "build/qa-batch/result-fix.json", json.dumps(fres, ensure_ascii=False))
        vf = subprocess.run(done_cmd(out), cwd=ROOT, capture_output=True, text=True)
        check("B4 준비가 찍은 «끝난 뒤» 명령 그대로 수정 결과가 검사를 통과한다", vf.returncode == 0)
        if vf.returncode != 0:
            print("      " + (vf.stdout + vf.stderr).strip()[-600:])
        _w(wt, LEDGER_REL, open(led_path, encoding="utf-8").read() + "\n")
        vf2 = subprocess.run(done_cmd(out), cwd=ROOT, capture_output=True, text=True)
        check("  (대조) 담당이 일하는 동안 원장을 쓰면 같은 결과 검사가 거부한다 — ⛔ 는 담당을 잇지 않고 새로 띄우는 이유",
              vf2.returncode == 1)
        _g(wt, "checkout", "-q", "--", LEDGER_REL)
        led["cases"][0]["phases"]["B4"]["state"] = "pass"
        _w(wt, LEDGER_REL, json.dumps(led, ensure_ascii=False, indent=1))
        _g(wt, "commit", "-qam", "b4 pass")
        check("B4 가 이미 pass 면 B4 담당을 준비하지 않는다", refuses(lambda: prepare(ns(stage="fix")), "B4 가 이미 pass"))
    except Exception as exc:  # noqa: BLE001 — 예상 밖 예외는 실패 한 건으로 세고 요약까지 간다
        check(f"자기검증 본문이 예외 없이 끝난다 ({type(exc).__name__}: {str(exc)[:200]})", False)
    finally:
        shutil.rmtree(sb, ignore_errors=True)

    MIN_CHECKS = 51  # 지금 실제 건수. 검사가 빠져도 통과하지 않게 정확히 둔다
    if ran[0] < MIN_CHECKS:
        fails.append(f"검사가 {ran[0]}건만 돌았다 — 최소 {MIN_CHECKS}건")
        print(f"   ✗ {fails[-1]}")
    print(f"[stage_lead] selftest {'FAIL' if fails else 'PASS'} ({len(fails)} 실패 · {ran[0]}건 돎, 최소 {MIN_CHECKS})")
    return 1 if fails else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="stage_lead", description="한 건 루프 B3·B4 단계 담당의 계획·pack·spec 을 준비한다")
    ap.add_argument("--selftest", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("prepare", help="계획·pack·spec 을 인계 폴더에 만든다")
    p.add_argument("--stage", required=True, choices=STAGES)
    p.add_argument("--case", required=True)
    p.add_argument("--worktree", help="기본값은 이 스크립트가 든 트리")
    p.add_argument("--device", help="담당에게 배분할 UDID(기본 없음 — 캡처는 B2 증거를 쓴다)")
    p.add_argument("--diagnosis-result", help="B4 만 — worker_result.py validate --out 사본(기본: 인계 폴더의 가장 최근 것)")
    p.add_argument("--now")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.cmd != "prepare":
        ap.error("하위 명령이 필요하다(prepare, 자기검증은 --selftest)")
    try:
        return prepare(a)
    except Refuse as exc:
        eprint(f"⛔ [stage_lead] {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
