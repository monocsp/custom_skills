#!/usr/bin/env python3
"""context_pack — 묶음 담당(1·3단계 Orca worker)과 B5 격리 검증자에게 줄 입력을 JSON 한 장(pack)으로 묶는다.

왜 있나. 워커 입력은 spec 머리 다섯 줄과 «이 정의를 읽어라» 뿐이었고, 나머지(신고 원문, 재현 레시피, 사람 결정 답
원문, 선스캔 결과)는 오케스트레이터가 그때그때 산문으로 옮기거나 아예 안 줬다. 0-pre 로 새로 접수한 케이스는 워커 트리에
원장이 없을 수도 있다. 그 산문이 회차마다 길어졌고(SKILL.md 전체를 읽으라는 지시까지 붙었다), 옮기다 빠뜨려도 잡을 자리가
없었다. 그래서:

  · 지금 각 역할이 받는 입력을 **구조로만** 바꾼다. 범위를 넓히거나 좁히지 않는다. 지금 전달 경로가 없어 못 받던
    것(케이스 신고 원문, 재현 레시피, 사람 결정 `blocks[].answer` 원문)만 더한다.
  · 원문은 발췌하지 않고 그대로 복사하며, 원본을 다시 열 수 있게 {path, sha256} 를 남긴다.
  · 같은 입력이면 같은 바이트가 나온다(정렬된 키). 시각은 --now 로만 받고 지문(pack_digest)에서 뺀다.
  · 독립 검증자(verify) pack 에는 다른 검증자의 결론과 구현자의 자기평가가 들어가지 않는다 — 원장의 verify·verifier
    증거·test 증거·phases 메모·case.md 의 수정 기록 절·수정 결과 JSON 을 아예 읽지 않고, 다 만든 pack 을 허용 목록으로
    한 번 더 검사해 어기면 쓰지 않는다.
  · 워커는 자기 워크트리 안만 읽는다. 그래서 pack 을 회차 폴더(--out, 기록)와 묶음 워크트리의 build/qa-batch/pack-<stage>.json
    (gitignore, 워커가 읽는 사본)에 같은 바이트로 쓴다. 증거·진단 카드처럼 워커가 열 파일은 abs_path(절대경로)로 적는다.
    원장 경로는 add-evidence 를 부른 트리 기준이라 워커 트리에서는 상대경로로 안 열릴 수 있다.
  · spec 은 머리 다섯 줄 + «읽을 것: <워커 사본>» + «끝낼 때: <결과 경로>, 스키마 v1» 이다. orca_batch.py 의 spec 검사를
    그 자리에서 통과시켜 보고, 통과 못 하면 쓰지 않는다. SKILL.md 를 읽으라는 말은 넣지 않는다.
  · --stage verify 는 아직 B5 흐름에 연결하지 않았다(독립성 검사 보강 전)
  · --same-tree 는 한 건 루프(qa-defect-loop)의 B3·B4 단계 담당용이다(2026-11-25 사용자 결정 «B3·B4 를 맡긴다»). 그 루프는
    회차 폴더도 묶음 워크트리도 없고 본 세션과 담당이 한 트리·한 브랜치를 쓴다. 그래서 «묶음 워크트리가 원장 트리다» 거부를
    이 플래그일 때만 건너뛴다. run-manifest·verify 단계와는 함께 쓰지 않고, 워크트리가 원장 트리와 다르면 거부한다.
    직접 부르지 말고 `.claude/skills/qa-defect-loop/scripts/stage_lead.py prepare` 가 부르게 한다.

  사용:
    context_pack.py pack --stage diagnose|fix|verify --batch <브랜치> --round-dir <회차 폴더> --ledger <cases.json>
                         --plan <plan.json> [--case <id> ...] [--manifest <run-manifest.json>] [--worktree <절대경로>]
                         [--base-sha <sha>] [--prescan <선스캔 JSON>] [--diagnosis-result <검사 통과한 result-diagnose 사본>]
                         [--override "<그 회차에만 더하는 지시>" ...] [--now <ISO8601>] [--replace-copy] [--same-tree]
                         --out <pack.json>
    context_pack.py spec --stage diagnose|fix --batch <브랜치> --pack <pack.json> --worktree <절대경로>
                         --cases <id,…> --device <udid|없음> --out <spec 경로>
    context_pack.py check --pack <pack.json>
    context_pack.py --selftest

  exit: 0 정상 · 1 거부(입력끼리 어긋남 · 미해소 ⛔ · 지문 불일치 · 검증자 pack 오염) · 2 사용법
  ⚠️ 원장(`qa_case.py`)과 run-manifest 는 읽기만 한다. pack·spec 은 --out 한 곳에만 쓰고, 같은 자리에 다른 내용이
     이미 있으면 덮지 않는다.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROLES_PATH = os.path.join(HERE, "..", "roles.json")
SCHEMA_REL = ".claude/skills/qa-batch/schemas/worker-result.v1.json"
LEDGER_REL = "docs/renew-guide/qa-cases/cases.json"
PACK_KIND = "qa-batch-context-pack"
RESULT_SCHEMA = "qa-batch-worker-result/1"
STAGES = ("diagnose", "fix", "verify")
SAME_TREE_BASE_BRANCHES = ("dev", "main", "master", "HEAD")   # --same-tree 담당은 지금 브랜치에 커밋한다 — 기본 브랜치는 받지 않는다
SPEC_STAGES = ("diagnose", "fix")
# 1단계 줄의 «로컬 실행 금지» 는 2026-10-18 사용자 지시(«진단단계에서 그렇게 하지 않도록 스킬까지 수정해서»)다. 워커가
#   원인을 실증한다며 위젯 테스트 탐침을 로컬에서 돌려 기계가 무거워졌다(워커 7개 · load 30). 실행은 rcm 이 한다.
STAGE_LINE = {"diagnose": "1(진단만 — 코드를 고치지 않고, 로컬에서 flutter test·analyze·custom_lint·빌드도 돌리지 않는다. 실행이 필요하면 ask 로 요청한다)",
              "fix": "3(수정 — 이 워크트리 안에서 고치고 회귀 테스트로 잠근 뒤 커밋한다)"}
NO_DEVICE = ("없음", "none", "-", "")
NO_DEVICE_LINE = "기기 미배분 — 못 찍음"

# 원장 증거 가운데 역할마다 지금 받는 것. verify 는 증거를 받지 않는다(지금 검증자 지시서에 없다).
EVIDENCE_BY_STAGE = {"diagnose": ("capture", "control_capture", "repro_run", "probe", "log"),
                     "fix": ("capture", "control_capture", "repro_run", "probe", "log", "cause", "plan", "annotated"),
                     "verify": ()}
# 검증자 pack 의 허용 목록(이 밖의 칸이 생기면 쓰지 않는다)과 어디에도 있으면 안 되는 칸·경로
VERIFY_TOP_KEYS = frozenset({"schema_version", "kind", "stage", "batch", "worktree", "round_dir", "base_sha", "target_sha",
                             "run_id", "device", "cases", "fix_files", "rules", "allowed_write", "forbidden", "sources",
                             "generated_at", "pack_digest"})
VERIFY_CASE_KEYS = frozenset({"id", "title", "feature", "kind", "reported", "expected", "repro", "blocks", "cause",
                              "case_sections", "scenarios"})
VERIFY_FORBIDDEN_KEYS = frozenset({"verify", "history", "deferred", "verifier", "verifier_id", "core", "rounds",
                                   "clean_streak", "open_medium", "open_low", "red_check", "green_check",
                                   "mutation_checks", "leftover", "phases", "cycles", "verify_override", "verify_policy",
                                   "evidence", "session_overrides", "diagnosis", "result", "notes", "prescan",
                                   "batch_plan", "self_check", "test_results"})
VERIFY_FORBIDDEN_PATHS = ("/build/qa-batch/result-", "result-fix", "result-diagnose", "/implementation/",
                          "/verification/")

# case.md 절 고르기 — 절 «이름» 의 낱말이 정한다. 번호는 꼴마다 뜻이 달라서(qa-defect-loop 꼴의 «## 3. 원인» 과 진단 카드
#   꼴의 «## 1. 원인»·«## 4. 수정 계획» 이 둘 다 실제 원장에 있다) 떼기만 하고 믿지 않는다. 낱말을 못 찾으면 뺀다.
_LABEL_TOKENS = (   # (낱말, 분류) — 걸리는 분류를 전부 단다
    ("원인", "cause"), ("왜 이렇게", "cause"), ("책임 층", "cause"), ("실증", "cause"),
    ("반영", "plan"), ("계획", "plan"), ("수정", "plan"), ("고칠 곳", "plan"), ("코드", "plan"),
    ("다른 화면 영향", "plan"), ("바꾸", "plan"), ("바꾼", "plan"), ("바뀐", "plan"), ("바꿀", "plan"), ("바꿔", "plan"),
    ("바꿨", "plan"), ("diff", "plan"), ("변경", "plan"),
    ("회귀", "test_plan"), ("빨개질", "test_plan"), ("RED", "test_plan"), ("fail-open", "test_plan"),
    ("뮤테이션", "test_plan"),
    ("한눈에", "summary"), ("하네스", "harness"),
    ("선스캔", "other"), ("단계 결과", "other"), ("검증", "other"), ("새 케이스", "other"), ("범위 밖", "other"),
    ("남은 것", "other"), ("게이트", "other"), ("머지", "other"),
    ("기대", "expected"), ("재현", "repro"),
    ("관측", "observation"), ("캡처", "observation"), ("고장 난 사용자 결과", "observation"), ("요청", "observation"),
    ("신고", "observation"),
    ("어디", "where"), ("서버가 주는 것", "where"), ("앱이 정하는 것", "where"), ("실측", "where"), ("조사", "where"),
    ("결정", "decision"), ("차단질문", "decision"), ("⛔", "decision"), ("정한 것", "decision"),
)
# 검증자 몫 = qa-defect-verify §2 지시서의 «case.md ← 기대 동작(§4)·원인(§3)».
VERIFY_SECTIONS = frozenset({"cause", "expected"})
# 시나리오 저자 몫 = qa-defect-fix §0 의 §1·§2·§2b·§4 + 진단 카드의 행동 수준 행(사람 결정 포함).
SCENARIO_SECTIONS = frozenset({"observation", "where", "repro", "expected", "decision"})

_SHA40 = re.compile(r"^[0-9a-f]{40}$")
_GIT_STRIP = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
              "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_PREFIX")


class Refuse(Exception):
    """입력끼리 어긋나 pack·spec 을 만들지 않는다(종료코드 1)."""


def eprint(*a):
    print(*a, file=sys.stderr)


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_digest(obj, drop=()):
    """정렬된 키 · 공백 없는 구분자 · ensure_ascii=False 로 직렬화한 UTF-8 바이트의 sha256(worker_result 와 같은 규칙)."""
    o = {k: v for k, v in obj.items() if k not in drop}
    return sha256_bytes(json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def dump(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def git(wt, *args):
    env = {k: v for k, v in os.environ.items() if k not in _GIT_STRIP}
    try:
        p = subprocess.run(["git", "-C", wt, *args], capture_output=True, text=True, env=env, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return 99, "", str(exc)
    return p.returncode, p.stdout, p.stderr


# ---------------------------------------------------------------- case.md 절 고르기
#   제목과 표 행 이름의 낱말이 정한다. 낱말이 여러 분류에 걸리면(«재현·원인») 그 분류가 전부 허용될 때만 남긴다 —
#   애매하거나 낱말이 없으면 뺀다. 이름에 «카드» 가 든 절(진단 카드·카드 한 장)은 상자로 보고 그 안의 표 행을 행 이름으로
#   하나씩 고른다. «3단계 결과» 는 §3 이 아니고, 코드 블록 안의 «#» 는 제목이 아니다.
# 코드 울타리 — 목록 번호 뒤에 붙은 것(«2. ```bash»)도 연다. 닫는 쪽은 같은 글자·같거나 긴 길이·뒤에 아무것도 없을 때다.
_FENCE = re.compile(r"^\s*(?:(?:[-*+]|\d+[.)])\s+)?(`{3,}|~{3,})(.*)$")
_SEP_ROW = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


def label_categories(text):
    t = re.sub(r"[`*_]", "", text or "")
    return {cat for tok, cat in _LABEL_TOKENS if tok in t}


def _base_name(name):
    """제목의 덧붙인 꼬리(«(B2) — 2/2 성공» 같은)를 떼고 이름만."""
    n = re.sub(r"[`*_]", "", name or "").strip()
    return re.split(r"\s*(?:\(|—|–| - |:)", n, maxsplit=1)[0].strip()


def _row_label(line):
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    return re.sub(r"[`*_]", "", cells[0]).strip() if cells else ""


def _fence_step(state, line):
    """울타리 상태(None = 밖, (글자, 길이) = 안)를 한 줄 넘긴다 → (새 상태, 이 줄이 울타리 줄인가)."""
    m = _FENCE.match(line)
    if not m:
        return state, False
    mark, rest = m.group(1), m.group(2)
    if state is None:
        return (mark[0], len(mark)), True
    if mark[0] == state[0] and len(mark) >= state[1] and not rest.strip():
        return None, True
    return state, False


def _fences_balanced(lines):
    state = None
    for ln in lines:
        state, _ = _fence_step(state, ln)
    return state is None


def _filter_body(body, allow, container, dropped_rows, dropped_heads, use_fences=True):
    out, fence, skip = [], None, None
    for i, ln in enumerate(body):
        if use_fences:
            fence, is_fence = _fence_step(fence, ln)
            if is_fence or fence is not None:
                if skip is None:
                    out.append(ln)
                continue
        m = re.match(r"^(#{3,6})\s+(.*)$", ln)
        if m:
            lvl = len(m.group(1))
            if skip is not None and lvl > skip:
                continue
            skip = None
            cats = label_categories(m.group(2))
            if cats and not cats <= allow:
                skip = lvl
                dropped_heads.append(_base_name(m.group(2)))
                continue
            out.append(ln)
            continue
        if skip is not None:
            continue
        if ln.lstrip().startswith("|") and not _SEP_ROW.match(ln):
            nxt = body[i + 1] if i + 1 < len(body) else ""
            if _SEP_ROW.match(nxt):
                out.append(ln)            # 표 머리
                continue
            label = _row_label(ln)
            cats = label_categories(label)
            keep = (bool(cats) and cats <= allow) if container else (not cats or cats <= allow)
            if not keep:
                dropped_rows.append(label)
                continue
        out.append(ln)
    return out


def extract_sections(text, category_allow):
    """허용한 절만 원문 그대로 남긴다 → {text, kept(남긴 제목), dropped_sections, dropped_rows}."""
    lines = (text or "").splitlines()
    # 울타리 짝이 안 맞는 문서는 울타리를 무시하고 읽는다 — 그러면 코드 블록 안 «##» 도 절이 되어 더 많이 빠진다(안전한 쪽).
    use_fences = _fences_balanced(lines)
    sections, head, cur, fence = [], None, [], None
    for ln in lines:
        is_fence = False
        if use_fences:
            fence, is_fence = _fence_step(fence, ln)
        if not is_fence and fence is None and re.match(r"^#{1,2}\s+", ln):
            sections.append((head, cur))
            head, cur = ln, []
            continue
        cur.append(ln)
    sections.append((head, cur))
    out, kept, dropped_heads, dropped_rows = [], [], [], []
    for head, body in sections:
        if head is None or head.startswith("# "):
            if (head or any(ln.strip() for ln in body)) and "(머리말)" not in dropped_heads:
                dropped_heads.append("(머리말)")
            continue
        name = head.lstrip("#").strip()
        cats = label_categories(name)
        container = not cats and "카드" in name
        if not (container or (cats and cats <= category_allow)):
            dropped_heads.append(_base_name(name))
            continue
        kept.append(head.strip())
        out.append(head.rstrip())
        out.extend(_filter_body(body, category_allow, container, dropped_rows, dropped_heads, use_fences))
    body = "\n".join(out).rstrip("\n")
    return {"text": body + "\n" if body else "", "kept": kept, "dropped_sections": dropped_heads,
            "dropped_rows": dropped_rows}


# ---------------------------------------------------------------- pack 꼴 검사
def verify_pack_problems(pack):
    """검증자 pack 이 허용 목록 안에 있나 — 다른 검증자 결론·구현자 자평·덧붙인 지시·수정 결과 경로가 끼면 문제다."""
    if not isinstance(pack, dict):
        return ["pack 이 JSON 객체가 아니다"]
    probs = []
    extra = sorted(set(pack) - VERIFY_TOP_KEYS)
    if extra:
        probs.append(f"검증자 pack 에 허용 목록 밖 칸이 있다: {extra}")
    for i, c in enumerate(pack.get("cases") or []):
        if not isinstance(c, dict):
            probs.append(f"cases[{i}] 가 객체가 아니다")
            continue
        e = sorted(set(c) - VERIFY_CASE_KEYS)
        if e:
            probs.append(f"cases[{i}] 에 허용 목록 밖 칸이 있다: {e}")

    def walk(o, where):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in VERIFY_FORBIDDEN_KEYS:
                    probs.append(f"{where}.{k}: 검증자 pack 에 들어가면 안 되는 칸이다(다른 검증자 결론·구현자 자평·덧붙인 지시)")
                walk(v, f"{where}.{k}")
        elif isinstance(o, list):
            for j, v in enumerate(o):
                walk(v, f"{where}[{j}]")
        elif isinstance(o, str):
            for pat in VERIFY_FORBIDDEN_PATHS:
                if pat in o:
                    probs.append(f"{where}: 수정 결과·검증 결과 자리({pat})를 가리킨다 — 검증자에게 주지 않는다")
    walk(pack, "pack")
    return probs


def pack_problems(pack):
    """pack 을 그대로 써도 되나 — 지문·꼴, 그리고 검증자 pack 이면 허용 목록."""
    if not isinstance(pack, dict):
        return ["pack 이 JSON 객체가 아니다"]
    probs = []
    if pack.get("kind") != PACK_KIND:
        probs.append(f"kind 가 {PACK_KIND} 가 아니다: {pack.get('kind')!r}")
    if pack.get("schema_version") != 1:
        probs.append(f"schema_version 이 1 이 아니다: {pack.get('schema_version')!r}")
    if pack.get("stage") not in STAGES:
        probs.append(f"stage 가 {'·'.join(STAGES)} 가운데 하나가 아니다: {pack.get('stage')!r}")
    if pack.get("pack_digest") != canonical_digest(pack, ("pack_digest", "generated_at")):
        probs.append("pack_digest 가 내용과 다르다 — pack 이 만들어진 뒤 바뀌었다(context_pack.py pack 으로 다시 만든다)")
    if not pack.get("cases"):
        probs.append("케이스가 0건이다")
    for k in ("batch", "worktree", "base_sha"):
        if not pack.get(k):
            probs.append(f"{k} 가 비었다")
    if pack.get("stage") in SPEC_STAGES and not (pack.get("result") or {}).get("path"):
        probs.append("결과 경로(result.path)가 없다")
    if pack.get("stage") == "verify":
        probs += verify_pack_problems(pack)
    return probs


# ---------------------------------------------------------------- pack 만들기
def _load_json(path, what):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        raise Refuse(f"{what} 파일이 없다: {path}") from None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Refuse(f"{what} 를 못 읽었다: {path} ({exc})") from None


def _inside(path, root):
    rp, rr = os.path.realpath(path), os.path.realpath(root)
    return rp == rr or rp.startswith(rr + os.sep)


def _ref(path):
    return {"path": os.path.realpath(path), "sha256": sha256_file(path)}


def _tree_of_ledger(ledger_path):
    tail = os.sep + LEDGER_REL.replace("/", os.sep)
    if ledger_path.endswith(tail):
        return ledger_path[:-len(tail)]
    rc, out, _ = git(os.path.dirname(ledger_path), "rev-parse", "--show-toplevel")
    return os.path.realpath(out.strip()) if rc == 0 else None


def _worktree_from_git(orch, branch):
    if not orch:
        return None
    rc, out, _ = git(orch, "worktree", "list", "--porcelain")
    if rc != 0:
        return None
    path = None
    for ln in out.splitlines() + [""]:
        if ln.startswith("worktree "):
            path = ln[len("worktree "):]
        elif ln == f"branch refs/heads/{branch}" and path:
            return os.path.realpath(path)
        elif not ln:
            path = None
    return None


def _check_manifest(m, round_dir, ledger_path):
    if not isinstance(m, dict) or m.get("schema_version") != 1:
        raise Refuse("run-manifest 의 schema_version 이 1 이 아니다")
    rd = m.get("round_dir")
    if not rd or os.path.realpath(rd) != round_dir:
        raise Refuse(f"run-manifest 의 회차 폴더({rd})가 --round-dir({round_dir})와 다르다")
    lp = (m.get("ledger") or {}).get("path") if isinstance(m.get("ledger"), dict) else None
    if not lp or os.path.realpath(lp) != ledger_path:
        raise Refuse(f"run-manifest 의 원장({lp})이 --ledger({ledger_path})와 다르다")
    rid = m.get("run_id")
    if rid is not None and not (isinstance(rid, str) and re.match(r"^run_[A-Za-z0-9]+$", rid)):
        raise Refuse(f"run-manifest 의 run_id 가 run_… 꼴이 아니다: {rid!r}")


def _resolve_worktree(a, man_batch, orch):
    cands = []
    if a.worktree:
        cands.append(("--worktree", os.path.realpath(a.worktree)))
    if man_batch and man_batch.get("worktree"):
        cands.append(("run-manifest", os.path.realpath(man_batch["worktree"])))
    if not cands:
        found = _worktree_from_git(orch, a.batch)
        if found:
            cands.append(("git worktree list", found))
    if not cands:
        raise Refuse(f"{a.batch} 의 워크트리를 못 찾았다 — --worktree 나 --manifest 를 준다(setup_worktree.sh 가 만든 그 경로)")
    if len({p for _, p in cands}) > 1:
        raise Refuse("묶음 워크트리가 출처마다 다르다: " + " · ".join(f"{w}={p}" for w, p in cands))
    return cands[0][1]


def _check_worktree(wt, batch, orch):
    if not os.path.isdir(wt):
        raise Refuse(f"워크트리 디렉토리가 없다: {wt}")
    rc, top, _ = git(wt, "rev-parse", "--show-toplevel")
    if rc != 0 or os.path.realpath(top.strip()) != wt:
        raise Refuse(f"워크트리 맨 위가 아니다: {wt}")
    rc, cur, _ = git(wt, "rev-parse", "--abbrev-ref", "HEAD")
    if cur.strip() != batch:
        raise Refuse(f"그 워크트리는 {cur.strip()!r} 브랜치에 서 있다 — 묶음 {batch} 의 워크트리를 준다")
    if orch and wt == os.path.realpath(orch):
        raise Refuse(f"묶음 워크트리가 오케스트레이터 트리다({wt}) — 묶음 담당이 회차 트리를 고치게 된다")


def _rev(wt, ref):
    rc, out, _ = git(wt, "rev-parse", "--verify", f"{ref}^{{commit}}")
    if rc != 0:
        raise Refuse(f"이 저장소에 없는 커밋이다: {ref}")
    return out.strip()


def _ancestor(wt, a, b):
    return git(wt, "merge-base", "--is-ancestor", a, b)[0] == 0


def _load_prescan(path):
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        raise Refuse(f"선스캔 파일을 못 읽었다: {path} ({exc})") from None
    try:
        rows = json.loads(text)
    except json.JSONDecodeError:
        try:
            rows = [json.loads(ln) for ln in text.splitlines() if ln.strip()]
        except json.JSONDecodeError as exc:
            raise Refuse(f"선스캔이 JSON 배열도 JSONL 도 아니다: {path} ({exc})") from None
    if not isinstance(rows, list):
        raise Refuse(f"선스캔은 §1-1 객체의 배열이다: {path}")
    out = {}
    for r in rows:
        if isinstance(r, dict) and r.get("case_id") and r["case_id"] not in out:
            out[r["case_id"]] = r
    return out


def _load_diagnosis(path, batch):
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        raise Refuse(f"진단 결과를 못 읽었다: {path} ({exc})") from None
    side = path + ".sha256"
    try:
        with open(side, encoding="utf-8") as fh:
            want = (fh.read().split() or [""])[0]
    except OSError:
        raise Refuse(f"진단 결과 옆에 sha256 파일이 없다: {side} — worker_result.py validate --out 이 남긴 사본만 받는다") from None
    if want != sha256_bytes(raw):
        raise Refuse(f"진단 결과 사본이 옆 sha256 파일과 다르다 — 검사 뒤 바뀌었다: {path}")
    try:
        res = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Refuse(f"진단 결과가 JSON 이 아니다: {path} ({exc})") from None
    if not isinstance(res, dict) or res.get("stage") != "diagnose":
        raise Refuse(f"진단(diagnose) 결과가 아니다: {path}")
    if res.get("batch") != batch:
        raise Refuse(f"진단 결과의 묶음({res.get('batch')})이 {batch} 와 다르다")
    return res, {"path": os.path.realpath(path), "sha256": sha256_bytes(raw)}


def _locate(rel, hashes, trees):
    """원장의 상대경로를 trees(이름, 뿌리) 순서로 찾는다 → {abs_path, found_in, sha256_ok}.

    원장 경로는 add-evidence 를 부른 트리 기준이라(접수 캡처는 회차 트리, 진단 카드는 묶음 워크트리) 워커 트리에서
    상대경로로는 안 열릴 수 있다. 그래서 워커가 열 자리를 절대경로로 적는다. 해시가 맞는 판을 먼저 고르고, 해시가 다른
    파일만 있으면 그 경로를 sha256_ok false 로 낸다. 원장에 해시가 없으면 sha256_ok 는 null(대조 못 함)이다."""
    none = {"abs_path": None, "found_in": None, "sha256_ok": False}
    if not isinstance(rel, str) or not rel.strip():
        return none
    want = {h for h in hashes if h}
    cands = [("absolute", rel)] if os.path.isabs(rel) else [(n, os.path.join(r, rel)) for n, r in trees if r]
    mismatch = None
    for name, p in cands:
        if not os.path.isfile(p):
            continue
        if not want:
            return {"abs_path": os.path.realpath(p), "found_in": name, "sha256_ok": None}
        if sha256_file(p) in want:
            return {"abs_path": os.path.realpath(p), "found_in": name, "sha256_ok": True}
        mismatch = mismatch or {"abs_path": os.path.realpath(p), "found_in": name, "sha256_ok": False}
    return mismatch or none


def _with_location(entry, trees):
    """원장 증거 사본에 abs_path·found_in·sha256_ok 를 붙인다(경로가 없는 증거는 그대로)."""
    e = copy.deepcopy(entry)
    if e.get("path"):
        e.update(_locate(e["path"], (e.get("sha256"), e.get("superseded_sha256")), trees))
    return e


def _latest(evidence, kind):
    xs = [e for e in evidence if isinstance(e, dict) and e.get("kind") == kind and e.get("path")]
    return xs[-1] if xs else None


def _case_common(c):
    rep, exp = c.get("reported") or {}, c.get("expected") or {}
    return {"id": c.get("id"), "title": c.get("title"), "feature": c.get("feature"), "kind": c.get("kind") or "defect",
            "reported": {"at": rep.get("at"), "raw": rep.get("raw")},
            "expected": {"source": exp.get("source"), "ref": exp.get("ref"), "text": exp.get("text")}}


def _blocks(c, full):
    out = []
    for b in c.get("blocks") or []:
        if not isinstance(b, dict):
            continue
        e = {"id": b.get("id"), "q": b.get("q"), "answer": b.get("answer")}
        if full:
            e.update(opened_at=b.get("opened_at"), resolved_at=b.get("resolved_at"))
        out.append(e)
    return out


def _case_sections(wt, c, allow):
    plan = _latest(c.get("evidence") or [], "plan")
    if not plan:
        raise Refuse(f"{c.get('id')}: 원장에 진단 카드(plan 증거)가 없다 — B3 를 마친 케이스만 검증자에게 넘긴다")
    full = os.path.join(wt, plan["path"])
    if not os.path.isfile(full):
        raise Refuse(f"{c.get('id')}: 진단 카드가 워크트리에 없다: {plan['path']}")
    with open(full, encoding="utf-8") as fh:
        ex = extract_sections(fh.read(), allow)
    return {"source": {"path": plan["path"], "sha256": sha256_file(full)}, "kept": ex["kept"], "text": ex["text"]}


def _scenarios(wt, c):
    s = c.get("scenarios") or {}
    cid = c.get("id")
    if not s.get("path"):
        raise Refuse(f"{cid}: 원장에 시나리오가 없다 — 3단계에서 set-scenarios 를 먼저 한다")
    full = os.path.join(wt, s["path"])
    if not os.path.isfile(full):
        raise Refuse(f"{cid}: 시나리오 파일이 워크트리에 없다: {s['path']}")
    got = sha256_file(full)
    if s.get("sha256") and got != s["sha256"]:
        raise Refuse(f"{cid}: 시나리오가 원장 등록 뒤 바뀌었다(지금 {got[:12]}… · 원장 {s['sha256'][:12]}…) — "
                     f"원래 판으로 되돌리거나 다시 set-scenarios 한다")
    return {"path": s["path"], "sha256": got, "count": s.get("count")}


def build_pack(a):
    stage = a.stage
    round_dir = os.path.realpath(a.round_dir)
    if not os.path.isdir(round_dir):
        raise Refuse(f"회차 폴더가 없다: {a.round_dir}")
    if not _inside(a.out, round_dir):
        raise Refuse(f"--out 은 회차 폴더 안이어야 한다(회차 기록과 함께 남긴다): {a.out}")
    if stage == "verify" and a.override:
        raise Refuse("verify(검증자) pack 에는 덧붙인 지시를 넣지 않는다 — 다른 검증자 결론이 섞이는 길이다")
    if a.diagnosis_result and stage != "fix":
        raise Refuse("--diagnosis-result 는 3단계(fix) pack 에만 준다")
    ledger_path = os.path.realpath(a.ledger)
    ledger = _load_json(ledger_path, "원장")
    by_id = {c.get("id"): c for c in (ledger.get("cases") or []) if isinstance(c, dict)}
    plan = _load_json(a.plan, "묶음 계획")
    batch = next((b for b in (plan.get("batches") or []) if isinstance(b, dict) and b.get("branch") == a.batch), None)
    if batch is None:
        raise Refuse(f"묶음 계획에 {a.batch} 가 없다 — plan_batches.py 가 낸 브랜치 이름을 그대로 준다")
    ids = [x for x in (batch.get("cases") or []) if isinstance(x, str)]
    if a.case:
        wanted = [x.strip() for part in a.case for x in part.split(",") if x.strip()]
        outside = [x for x in wanted if x not in ids]
        if outside:
            raise Refuse(f"묶음 {a.batch} 에 없는 케이스다: {outside}")
        ids = [x for x in ids if x in wanted]
    if not ids:
        raise Refuse(f"묶음 {a.batch} 의 케이스가 0건이다")
    missing = [x for x in ids if x not in by_id]
    if missing:
        raise Refuse(f"원장에 없는 케이스다: {missing}")
    if stage == "fix":
        opens = [f"{cid} {b.get('id')}" for cid in ids for b in (by_id[cid].get("blocks") or [])
                 if isinstance(b, dict) and not b.get("resolved_at")]
        if opens:
            raise Refuse(f"미해소 ⛔ 가 있어 3단계 pack 을 만들지 않는다: {opens} — 2단계 resolve-block 뒤에 만든다")
    manifest = man_batch = None
    if a.manifest:
        manifest = _load_json(a.manifest, "run-manifest")
        _check_manifest(manifest, round_dir, ledger_path)
        man_batch = next((b for b in (manifest.get("batches") or [])
                          if isinstance(b, dict) and b.get("branch") == a.batch), None)
    orch = os.path.realpath(manifest["orch_tree"]) if manifest and manifest.get("orch_tree") else _tree_of_ledger(ledger_path)
    wt = _resolve_worktree(a, man_batch, orch)
    same = bool(getattr(a, "same_tree", False))
    if same:
        if a.manifest:
            raise Refuse("--same-tree 는 한 건 루프용이다 — run-manifest(회차)와 함께 쓰지 않는다")
        if stage == "verify":
            raise Refuse("--same-tree 는 B3·B4 담당(diagnose·fix) pack 에만 쓴다")
        if a.batch in SAME_TREE_BASE_BRANCHES:
            raise Refuse(f"--same-tree 인데 묶음이 기본 브랜치({a.batch})다 — 담당이 그 브랜치에 커밋하게 된다. 케이스 브랜치에서 만든다")
        if not orch or wt != os.path.realpath(orch):
            raise Refuse(f"--same-tree 인데 워크트리({wt})가 원장 트리({orch})와 다르다 — 한 건 루프는 원장이 든 트리에서 만든다")
    _check_worktree(wt, a.batch, None if same else orch)
    head = _rev(wt, "HEAD")
    round_base = ((manifest or {}).get("base") or {}).get("sha") if isinstance((manifest or {}).get("base"), dict) else None
    if round_base and not _ancestor(wt, _rev(wt, round_base), head):
        raise Refuse(f"이 워크트리 HEAD 가 회차 base({round_base[:12]})의 후손이 아니다 — 다른 base 에서 잘린 트리다")
    base = _rev(wt, a.base_sha) if a.base_sha else None
    if stage == "diagnose":
        if base and base != head:
            raise Refuse(f"진단 pack 의 base 는 지금 HEAD({head[:12]})다 — 워크트리에 이미 커밋이 있다(진단은 커밋 없는 자리에서 시작한다)")
        base = head
    elif stage == "fix":
        base = base or head
        if not _ancestor(wt, base, head):
            raise Refuse(f"--base-sha {base[:12]} 가 HEAD 의 조상이 아니다")
    else:
        base = base or (_rev(wt, round_base) if round_base else None)
        if not base:
            raise Refuse("verify pack 에는 수정 이전 base 가 필요하다 — --base-sha 나 --manifest 를 준다")
        if not _ancestor(wt, base, head):
            raise Refuse(f"base {base[:12]} 가 HEAD 의 조상이 아니다")
    roles = _load_json(ROLES_PATH, "roles.json").get("roles") or {}
    sources = {"ledger": _ref(ledger_path), "plan": _ref(a.plan), "manifest": _ref(a.manifest) if a.manifest else None,
               "roles": _ref(ROLES_PATH)}
    device = copy.deepcopy(manifest.get("device")) if manifest and isinstance(manifest.get("device"), dict) else None
    run_id = manifest.get("run_id") if manifest else None
    common = {"schema_version": 1, "kind": PACK_KIND, "stage": stage, "batch": a.batch, "worktree": wt,
              "round_dir": round_dir, "base_sha": base, "run_id": run_id, "device": device, "sources": sources,
              "generated_at": a.now}
    if stage == "verify":
        rc, out, _ = git(wt, "diff", "--name-only", "-z", base, head)
        if rc != 0:
            raise Refuse("git diff 를 못 읽었다")
        rules = {}
        for key, rel, extra in (("agents", "AGENTS.md", {}),
                                ("severity", ".claude/agents/isolated-adversarial-verifier.md",
                                 {"section": "심각도와 고치는 범위의 정본"}),
                                ("rebuild_measure", "docs/renew-guide/impl/rebuild-measure.md", {})):
            p = os.path.join(wt, rel)
            if os.path.isfile(p):
                rules[key] = dict(_ref(p), **extra)
        cases = []
        for cid in ids:
            c = by_id[cid]
            vc = _case_common(c)
            vc.update(repro={"recipe": (c.get("repro") or {}).get("recipe")}, blocks=_blocks(c, full=False),
                      cause={"layer": c.get("cause_layer"),
                             "statements": [e.get("note") for e in (c.get("evidence") or [])
                                            if isinstance(e, dict) and e.get("kind") == "cause"]},
                      case_sections=_case_sections(wt, c, VERIFY_SECTIONS), scenarios=_scenarios(wt, c))
            cases.append(vc)
        sources.pop("roles")
        pack = dict(common, target_sha=head, fix_files=sorted(x for x in out.split("\0") if x), rules=rules,
                    allowed_write=[], cases=cases,
                    forbidden=["코드·git 수정(검증 중 코드가 바뀌면 그 라운드는 무효다)", "다른 검증자의 결과 보기",
                               "원장 쓰기(qa_case.py)"])
        probs = verify_pack_problems(pack)
        if probs:
            raise Refuse("검증자 pack 이 허용 목록을 어긴다: " + "; ".join(probs))
    else:
        role = roles.get(stage) or {}
        if not role.get("agent_file"):
            raise Refuse(f"roles.json 에 {stage} 역할의 agent_file 이 없다")
        prescan = _load_prescan(a.prescan) if a.prescan else {}
        if a.prescan:
            sources["prescan"] = _ref(a.prescan)
        dres = None
        if a.diagnosis_result:
            dres, sources["diagnosis_result"] = _load_diagnosis(a.diagnosis_result, a.batch)
        result_path = os.path.join(wt, "build", "qa-batch", f"result-{stage}.json")
        schema_file = os.path.join(wt, SCHEMA_REL)
        if not os.path.isfile(schema_file):
            schema_file = os.path.realpath(os.path.join(HERE, "..", "schemas", "worker-result.v1.json"))
        trees = [("worktree", wt), ("orchestrator", orch)]   # 워커 자기 트리가 먼저, 그다음 접수 증거가 남는 회차 트리
        cases = []
        for cid in ids:
            c = by_id[cid]
            ent = _case_common(c)
            ent.update(repro={k: (c.get("repro") or {}).get(k) for k in ("confirmed", "attempts", "successes", "recipe", "flaky")},
                       blocks=_blocks(c, full=True), prescan=copy.deepcopy(prescan.get(cid)),
                       evidence=[_with_location(e, trees) for e in (c.get("evidence") or [])
                                 if isinstance(e, dict) and e.get("kind") in EVIDENCE_BY_STAGE[stage]],
                       case_dir=f"{wt}/docs/renew-guide/qa-cases/{cid}/")
            if stage == "fix":
                ev = c.get("evidence") or []
                plan_ev = _latest(ev, "plan")
                d = {"cause_layer": c.get("cause_layer"),
                     "cause_notes": [e.get("note") for e in ev if isinstance(e, dict) and e.get("kind") == "cause"],
                     "plan": dict({k: plan_ev[k] for k in ("path", "sha256", "superseded_sha256", "superseded_why")
                                   if k in plan_ev}, **_locate(plan_ev["path"], (plan_ev.get("sha256"),
                                                                                 plan_ev.get("superseded_sha256")), trees))
                     if plan_ev else None}
                if dres is not None:
                    rcase = next((x for x in (dres.get("cases") or []) if isinstance(x, dict) and x.get("case_id") == cid), None)
                    if rcase is not None:
                        d["result"] = {k: copy.deepcopy(rcase.get(k)) for k in (
                            "root_cause", "affected_files", "cause_layer", "layer_evidence", "proposed_changes",
                            "regression_plan", "other_screens_impact", "capture_refs", "card_path")}
                        d["result"]["decisions"] = [copy.deepcopy(x) for x in (dres.get("blocking_decisions") or [])
                                                    if isinstance(x, dict) and x.get("case_id") == cid]
                ent["diagnosis"] = d
            cases.append(ent)
        if stage == "diagnose":
            allowed = sorted({f"{wt}/docs/renew-guide/qa-cases/{cid}/" for cid in ids}
                             | {f"{wt}/docs/designs/handoff/qa-cases/{cid}/" for cid in ids} | {f"{wt}/build/qa-batch/"})
            forbidden = ["코드 수정(진단 폴더 밖 쓰기)", "커밋"]
        else:
            allowed = [wt + "/"]
            forbidden = []
        # 읽기 금지는 정의(qa-batch-fixer.md «예외는 읽기 하나다»)와 같은 예외를 단다 — 예외 없이 «읽기와 쓰기» 를 막으면
        #   같은 pack 의 abs_path(회차 트리의 신고 캡처)와 반대 지시가 된다
        forbidden += ["원장 쓰기(qa_case.py)", "게이트(scripts/remote_ci.sh · scripts/local_ci.sh · rcm run)",
                      "push · checkout · merge", "다른 워크트리 · 메인 레포에 쓰기",
                      f"이 워크트리 밖 읽기(예외: pack 의 {' · '.join(READ_EXCEPTION_FIELDS)} 이 가리키는 파일은 읽기만 한다)",
                      "배분받지 않은 기기"]
        worker_copy = os.path.join(wt, "build", "qa-batch", f"pack-{stage}.json")
        pack = dict(common, agent={"role": stage, "file": os.path.join(wt, role["agent_file"])}, worker_copy=worker_copy,
                    result={"path": result_path, "schema": RESULT_SCHEMA, "schema_file": schema_file,
                            "check": f"python3 .claude/skills/qa-batch/scripts/worker_result.py validate --result "
                                     f"{result_path} --worktree {wt} --stage {stage} --pack {worker_copy}"},
                    allowed_write=allowed, forbidden_paths=[os.path.join(wt, LEDGER_REL)], forbidden=forbidden,
                    read_exception_fields=list(READ_EXCEPTION_FIELDS),
                    batch_plan={k: copy.deepcopy(batch.get(k)) for k in (
                        "order", "files", "oracle", "depends_on", "note", "needs_review", "needs_review_cases")},
                    cases=cases, session_overrides=[{"text": t} for t in a.override])
    pack["pack_digest"] = canonical_digest(pack, ("pack_digest", "generated_at"))
    return pack


VERIFY_NOT_WIRED = "--stage verify 는 아직 B5 흐름에 연결하지 않았다(독립성 검사 보강 전)"


# 워커가 워크트리 밖이어도 «읽기만» 해도 되는 pack 칸. pack 의 금지 문구와 read_exception_fields 가 이 상수로 만들어지고,
#   qa-batch-fixer.md 의 «예외는 읽기 하나다» 문장도 같은 칸을 백틱으로 적어야 한다(자기검증이 대조한다).
READ_EXCEPTION_FIELDS = ("abs_path", "result.schema_file")
_FIXER_EXCEPTION = re.compile(r"예외는 읽기 하나다\.(.*?)(?=\n- |\n## |\Z)", re.S)


def fixer_read_exception(fixer_text):
    """qa-batch-fixer.md 의 읽기 예외 문장이 백틱으로 적은 칸 이름 집합. 문장이 없으면 None."""
    m = _FIXER_EXCEPTION.search(fixer_text or "")
    return set(re.findall(r"`([^`]+)`", m.group(1))) if m else None


def exception_alignment_problems(pack, fixer_text):
    """pack 이 내는 금지·예외와 정의의 읽기 예외가 같은 대상을 말하나. 어긋나면 워커는 서로 반대인 두 지시를 받는다."""
    probs = []
    want = set(READ_EXCEPTION_FIELDS)
    fields = fixer_read_exception(fixer_text)
    if fields is None:
        probs.append("qa-batch-fixer.md 에 «예외는 읽기 하나다» 문장이 없다 — pack 은 워크트리 밖 파일(abs_path)을 가리키는데 "
                     "정의가 그 읽기를 막는다")
    elif fields != want:
        probs.append(f"정의의 읽기 예외 대상 {sorted(fields)} 와 pack 의 예외 대상 {sorted(want)} 이 다르다 — 둘을 같이 고친다")
    if set(pack.get("read_exception_fields") or []) != want:
        probs.append(f"pack 의 read_exception_fields {pack.get('read_exception_fields')!r} 가 예외 대상 {sorted(want)} 과 다르다")
    reads = [f for f in (pack.get("forbidden") or []) if isinstance(f, str) and "읽기" in f]
    if not reads:
        probs.append("pack 의 금지 목록에 이 워크트리 밖 읽기 금지가 없다 — 예외만 있고 원칙이 빠졌다")
    for f in reads:
        missing = [x for x in READ_EXCEPTION_FIELDS if x not in f]
        if missing:
            probs.append(f"pack 의 읽기 금지 «{f}» 가 예외 대상 {missing} 을 말하지 않는다 — 정의의 예외와 반대 지시가 된다")
    if not (pack.get("result") or {}).get("schema_file"):
        probs.append("예외 대상 result.schema_file 이 pack 에 없다")
    return probs


def _write_plan(path, data, replace):
    """쓰기 전에 판정만 한다 → new | same | replaced. 다른 내용이 있는데 replace 가 아니면 None(덮지 않는다)."""
    if not os.path.exists(path):
        return "new"
    with open(path, "rb") as fh:
        if fh.read() == data:
            return "same"
    return "replaced" if replace else None


def _atomic_write(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)


def emit_pack(pack, out, replace_copy=False):
    """pack 을 회차 원본(--out)과 워커 사본(pack.worker_copy)에 같은 바이트로 쓴다 → (원본, 사본) 판정.

    워커는 자기 워크트리 안만 읽으므로 사본을 그 워크트리의 build/qa-batch/(gitignore)에 둔다. 원본은 회차 기록이라 다른
    내용으로 덮지 않는다. 사본도 기본은 덮지 않고, 워커가 그 사본을 읽는 중이 아닐 때만 replace_copy 로 바꾼다. 둘 다
    판정을 먼저 마친 뒤에 쓰므로 한쪽만 쓰인 채로 남지 않는다."""
    data = dump(pack)
    out_how = _write_plan(out, data, replace=False)
    if out_how is None:
        raise Refuse(f"같은 자리에 다른 내용이 이미 있다 — 덮지 않는다: {os.path.abspath(out)}(새 이름을 쓰거나, 지운 뒤 다시 만든다)")
    wc = pack.get("worker_copy")
    copy_how = _write_plan(wc, data, replace=replace_copy) if wc else None
    if wc and copy_how is None:
        raise Refuse(f"워커 사본 자리에 다른 pack 이 있다 — 덮지 않는다: {wc}(그 워커가 사본을 읽는 중이 아니면 "
                     f"--replace-copy 로 바꾼다)")
    if out_how == "new":
        _atomic_write(out, data)
    if wc and copy_how in ("new", "replaced"):
        _atomic_write(wc, data)
    return out_how, copy_how


def _pack_help():
    return _parser()[1]["pack"].format_help()


def write_once(path, data):
    """처음이면 쓴다(new), 같은 바이트가 이미 있으면 그대로 둔다(same), 다른 내용이 있으면 덮지 않고 거부한다."""
    path = os.path.abspath(path)
    if os.path.exists(path):
        with open(path, "rb") as fh:
            if fh.read() == data:
                return "same"
        raise Refuse(f"같은 자리에 다른 내용이 이미 있다 — 덮지 않는다: {path}(새 이름을 쓰거나, 지운 뒤 다시 만든다)")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)
    return "new"


def build_spec(a):
    if a.stage not in SPEC_STAGES:
        raise Refuse("spec 은 diagnose·fix 단계만 만든다(검증자는 Orca worker 가 아니다)")
    pack = _load_json(a.pack, "pack")
    probs = pack_problems(pack)
    if probs:
        raise Refuse("pack 을 그대로 못 쓴다: " + "; ".join(probs))
    if pack.get("stage") != a.stage:
        raise Refuse(f"pack 의 단계({pack.get('stage')})와 --stage {a.stage} 가 다르다")
    if pack.get("batch") != a.batch:
        raise Refuse(f"pack 의 묶음({pack.get('batch')})과 --batch {a.batch} 가 다르다")
    wt = os.path.realpath(a.worktree)
    if os.path.realpath(pack.get("worktree") or "/") != wt:
        raise Refuse(f"pack 의 워크트리({pack.get('worktree')})와 --worktree({a.worktree})가 다르다")
    wanted = [x.strip() for x in (a.cases or "").split(",") if x.strip()]
    pids = [c.get("id") for c in pack.get("cases") or [] if isinstance(c, dict)]
    if sorted(wanted) != sorted(pids) or len(set(wanted)) != len(wanted):
        raise Refuse(f"--cases {wanted} 와 pack 의 케이스 {pids} 가 다르다")
    dev, pdev = (a.device or "").strip(), pack.get("device") if isinstance(pack.get("device"), dict) else None
    if dev.lower() in NO_DEVICE:
        dev_line = NO_DEVICE_LINE
    else:
        if pdev and pdev.get("udid") and pdev["udid"] != dev:
            raise Refuse(f"--device {dev} 가 회차 기기({pdev['udid']})와 다르다 — 남의 기기를 배분하지 않는다")
        if pdev and pdev.get("udid") == dev and pdev.get("owner_batch") not in (None, "", a.batch):
            raise Refuse(f"기기 {dev} 는 지금 {pdev['owner_batch']} 묶음이 쓴다 — 기기는 한 번에 한 묶음이다")
        dev_line = f"{dev} · 이 순번에만 쓴다"
    # 워커는 자기 워크트리 안만 읽는다 — «읽을 것» 은 회차 폴더의 원본이 아니라 워크트리 안 사본이고, 두 바이트가 같아야 한다
    wc = pack.get("worker_copy")
    if not wc:
        raise Refuse("pack 에 워커 사본 자리(worker_copy)가 없다 — context_pack.py pack 으로 다시 만든다")
    wc_real = os.path.realpath(wc)
    if not wc_real.startswith(os.path.join(wt, "build", "qa-batch") + os.sep):
        raise Refuse(f"워커 사본 자리가 그 워크트리의 build/qa-batch/ 밖이다: {wc}")
    try:
        with open(wc_real, "rb") as fh:
            copy_bytes = fh.read()
    except OSError:
        raise Refuse(f"워커 사본이 없다: {wc} — context_pack.py pack 을 다시 돌려 워크트리에 사본을 놓는다") from None
    with open(a.pack, "rb") as fh:
        if fh.read() != copy_bytes:
            raise Refuse(f"워커 사본이 --pack 과 다르다: {wc} — 같은 pack 을 다시 내거나(--replace-copy) 그 사본의 pack 으로 spec 을 만든다")
    agent_file = (pack.get("agent") or {}).get("file") or os.path.join(wt, ".claude/agents/qa-batch-fixer.md")
    lines = [f"너는 QA 일괄 수정의 묶음 담당이다. 역할 정의 {agent_file} 를 먼저 읽고 그대로 따른다.",
             f"워크트리 : {wt}", f"묶음     : {a.batch}", f"케이스   : {', '.join(pids)}",
             f"단계     : {STAGE_LINE[a.stage]}", f"기기     : {dev_line}",
             f"읽을 것: {wc_real}", f"끝낼 때: {pack['result']['path']}, 스키마 v1"]
    text = "\n".join(lines) + "\n"
    if "SKILL.md" in text:
        raise Refuse("spec 에 SKILL.md 가 들어갔다 — 워커는 에이전트 정의와 pack 만 읽는다")
    sys.path.insert(0, HERE)
    try:
        import orca_batch  # noqa: E402 — worker-start 가 넘기기 직전에 하는 검사를 여기서 먼저 탄다
    except Exception as exc:  # noqa: BLE001
        raise Refuse(f"orca_batch.py 를 못 불러 spec 검사를 못 한다: {exc}") from None
    probs = orca_batch.spec_problems(orca_batch.spec_fields(text), a.batch)
    if probs:
        raise Refuse("만든 spec 이 orca_batch.py 의 검사를 못 넘는다: " + "; ".join(probs))
    return text


# ---------------------------------------------------------------- 명령
def cmd_pack(a):
    pack = build_pack(a)
    how, copy_how = emit_pack(pack, a.out, a.replace_copy)
    say = {"new": "새로 썼다", "same": "같은 내용이 이미 있다", "replaced": "새 pack 으로 바꿨다"}
    eprint(f"✓ [context_pack] {pack.get('stage')} pack — {pack.get('batch')} · 케이스 {len(pack.get('cases', []))} "
           f"· {say[how]}" + (f" · 워커 사본 {pack['worker_copy']} {say[copy_how]}" if copy_how else ""))
    print(os.path.realpath(a.out))
    return 0


def cmd_spec(a):
    text = build_spec(a)
    how = write_once(a.out, text.encode("utf-8"))
    eprint(f"✓ [context_pack] spec — {a.batch} · {'새로 썼다' if how == 'new' else '같은 내용이 이미 있다'}")
    print(os.path.realpath(a.out))
    return 0


def cmd_check(a):
    try:
        with open(a.pack, encoding="utf-8") as fh:
            pack = json.load(fh)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        eprint(f"⛔ [context_pack] pack 을 못 읽었다: {a.pack} ({exc})")
        return 1
    probs = pack_problems(pack)
    for p in probs:
        print(f"  · {p}")
    print(f"[context_pack] check {'FAIL' if probs else 'PASS'} — {a.pack}")
    return 1 if probs else 0


# ---------------------------------------------------------------- 자기검증
def _w(root, rel, body):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    data = body if isinstance(body, bytes) else body.encode("utf-8")
    with open(p, "wb") as fh:
        fh.write(data)
    return sha256_bytes(data)


def _g(wt, *args):
    rc, out, err = git(wt, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args)
    if rc != 0:
        raise RuntimeError(f"git {' '.join(args)} 실패: {err}")
    return out.strip()


# 자기검증 표지 — 검증자 pack 에 이 글자가 하나라도 나오면 오염이다.
MARK_VERIFIER = "표지-다른검증자결론"
MARK_SELF = "표지-구현자자기평가"
MARK_FIXREC = "표지-수정기록절"
MARK_DEFER = "표지-미룬지적"
MARK_CYCLE = "표지-사이클"
MARK_RESULT = "표지-수정결과JSON"
MARK_PLAN5 = "표지-수정계획절"
MARK_CAUSE0 = "표지-한눈에원인"

RAW_REPORT = "입력창이 \"바닥\"에 붙어요\n두 번째 줄 — 역슬래시 \\ 와 $HOME 과 «꺾쇠» 그대로"
ANSWER_1 = "a «막대 위로 12 띄운다» 선택.\n의견: \"아이폰은 그대로\" — 줄바꿈·따옴표·역슬래시 \\n 보존"
RECIPE = "에뮬 3버튼 내비를 켠다(settings get secure navigation_mode = 0).\n홈 qa_home_talk → 자유대화 → 키보드 없이 캡처."

CASE_MD_NUMBERED = f"""# c1 입력창이 바닥에 붙는다

> {RAW_REPORT.splitlines()[0]}

머리말 — 원장 위치 같은 메모

## 0. 한눈에

| 칸 | 내용 |
|---|---|
| 원인 | {MARK_CAUSE0} lib/feature/x/a.dart:3 |

## 1. 관측

| 칸 | 내용 |
|---|---|
| 어디서 | 자유대화 화면 |
| 무엇이 보였나 | 입력창 아래 끝이 막대에 닿는다 |

## 2. 어디·무엇이 맞나

### 위젯과 값의 출처

- 입력창은 `qa_free_chat_composer` 영역이다.

| 행 | 내용 |
|---|---|
| 서버가 주는 것 | 없다 |
| 코드 · 반영 계획 | 숨어든 구현 행 — 빠져야 한다 |

```text
## 9. 코드 블록 안 제목은 제목이 아니다
```

### 원인 후보

숨어든 원인 하위 절 — 빠져야 한다

## 2b. 재현

{RECIPE}

1. 시뮬을 띄운다.
2. ```bash
   flutter run --flavor dev -d <UDID>
   ```
3. 캡처한다.

## 3. 원인

검증자에게는 가는 원인 절이다.

## 3단계 결과

번호 3 처럼 보이지만 3 절이 아니다 — 빠져야 한다

## 4. 기대 동작

막대 위로 띄워야 한다.

## 5. 수정 계획

{MARK_PLAN5}

## 6. 회귀 테스트 계획

테스트 계획

## 7. 사람 결정

BLK1 답 요약

## 8-1. 바꾼 것

번호 꼴이 아니다 — 빠져야 한다

## 9. 수정(B4)

{MARK_FIXREC} 뮤테이션 셋 다 기대대로였다(자평)
"""

CASE_MD_ALTNUM = """# c9 진단 카드 꼴(번호 뜻이 다르다)

## 3. 카드 한 장

| 행 | 내용 |
|---|---|
| 재현 | 항상 |
| 코드 · 반영 계획 | 빠져야 한다 |

## 1. 원인 — 파일:라인

숨은 원인 1

## 2. 조사

조사 본문

### 2-4. 치수를 53 으로 바꾸면

바꾸면 미리보기 — 빠져야 한다

## 2. 실측

실측 본문

## 3. 결정 ⛔

결정 본문

## 4. 수정 계획

숨은 계획 4

## 4. 원인

숨은 원인 4
"""

CASE_MD_CARD = f"""# c2 진단 카드 (1단계)

## 진단 카드

| 행 | 내용 |
|---|---|
| 캡처 | 첫 그림의 ① |
| 고장 난 사용자 결과 | 스낵바가 안 뜬다 |
| 서버가 주는 것 | 목록 또는 실패 |
| 실측 | 4초 |
| 재현 | 위젯북 c8 |
| 왜 이렇게 됐나 | 2026-10-05 결정 — 빠져야 한다 |
| 결정 | RESOLVED: 공통 규칙대로 |
| 코드 · 반영 계획 | 상태 줄을 없앤다 — 빠져야 한다 |
| 책임 층 | ui — 빠져야 한다 |
| 그 층에서 빨개질 테스트 | test/x_test.dart — 빠져야 한다 |
| 다른 화면 영향 | 없다 — 빠져야 한다 |

## 원인과 실증

카드 꼴 원인 절 — 검증자에게만 간다.

## 반영 계획 (3단계)

{MARK_PLAN5}

## 기대 동작

두담이 머리 위에 재시도 스낵바.

## 3단계 수정 기록

{MARK_FIXREC}
"""


def _fixture(sb):
    """오케스트레이터 트리(dev) + 묶음 워크트리(fix/qa-a) + 원장·계획·manifest·선스캔 — 전부 임시 디렉토리 안."""
    orch = os.path.realpath(os.path.join(sb, "orch"))
    os.makedirs(orch)
    _g(orch, "init", "-q", "-b", "dev")
    _w(orch, ".gitignore", "/build/\ndocs/designs/\n")
    _w(orch, "lib/feature/x/a.dart", "".join(f"// a {i}\n" for i in range(1, 31)))
    _w(orch, "lib/feature/x/b.dart", "".join(f"// b {i}\n" for i in range(1, 11)))
    _w(orch, "test/feature/x/a_test.dart", "void main() {}\n")
    _w(orch, "AGENTS.md", "# 규칙\n")
    _w(orch, ".claude/agents/isolated-adversarial-verifier.md", "---\nname: v\n---\n## 심각도와 고치는 범위의 정본\n")
    _w(orch, "docs/renew-guide/impl/rebuild-measure.md", "# 다시 그려진 수\n")
    _w(orch, LEDGER_REL, '{"schema_version": 1, "cases": []}\n')
    _g(orch, "add", "-A")
    _g(orch, "commit", "-qm", "base")
    base = _g(orch, "rev-parse", "HEAD")
    wt = os.path.realpath(os.path.join(sb, "orch-qa-a"))
    _g(orch, "worktree", "add", "-q", "-b", "fix/qa-a", wt, base)
    md1 = _w(wt, "docs/renew-guide/qa-cases/c1/case.md", CASE_MD_NUMBERED)
    md2 = _w(wt, "docs/renew-guide/qa-cases/c2/case.md", CASE_MD_CARD)
    sc_body = "| # | 축 | 시나리오 |\n|---|---|---|\n| 1 | 핵심 | 막대 위 12 |\n| 2 | 비회귀 | 아이폰 그대로 |\n"
    sc1 = _w(wt, "docs/renew-guide/qa-cases/c1/scenarios.md", sc_body)
    sc2 = _w(wt, "docs/renew-guide/qa-cases/c2/scenarios.md", sc_body)
    cap = _w(wt, "docs/designs/handoff/qa-cases/c1/cap.png", b"\x89PNG cap")
    rep = _w(orch, "docs/designs/handoff/qa-cases/c1/reported.png", b"\x89PNG reported")   # 접수 때 회차 트리에만 남은 신고 캡처
    _w(wt, "docs/designs/handoff/qa-cases/c1/dup.png", b"\x89PNG worktree-other")             # 같은 이름, 다른 내용
    dup = _w(orch, "docs/designs/handoff/qa-cases/c1/dup.png", b"\x89PNG ledger-version")     # 원장이 기록한 판
    _w(wt, "docs/designs/handoff/qa-cases/c1/changed.png", b"\x89PNG changed-after")          # 기록 뒤 바뀐 파일만 있다
    ctl = _w(wt, "docs/designs/handoff/qa-cases/c1/ctl.png", b"\x89PNG ctl")
    ann = _w(wt, "docs/designs/handoff/qa-cases/c1/ann.png", b"\x89PNG ann")

    def ev(kind, note="", path=None, sha=None, **kw):
        e = {"kind": kind, "at": "2026-10-17T10:00:00+0900", "note": note}
        if path:
            e.update(path=path, sha256=sha)
        e.update(kw)
        return e

    def case(cid, md_sha, sc_sha, blocks, cause):
        return {
            "id": cid, "title": f"{cid} 입력창이 바닥에 붙는다", "feature": "free_chat", "branch": "fix/qa-a",
            "kind": "defect", "status": "active", "cause_layer": "ui",
            "reported": {"at": "2026-10-17T09:00:00+0900", "raw": RAW_REPORT},
            "phases": {"B1": {"state": "pass", "at": None, "note": "분류"},
                       "B4": {"state": "pass", "at": None, "note": f"{MARK_SELF} 게이트 초록"}},
            "expected": {"source": "user", "ref": "신고 원문", "text": "막대 위로 띄운다"},
            "repro": {"confirmed": True, "attempts": 2, "successes": 2, "recipe": RECIPE, "flaky": False},
            "verify": {"rounds": 1, "clean_streak": 1, "open_medium": 1, "open_low": 0,
                       "deferred": [{"id": "DEF1", "round": 1, "severity": "medium", "note": MARK_DEFER}],
                       "history": [{"round": 1, "high": 0, "medium": 1, "low": 0, "note": MARK_VERIFIER}]},
            "scenarios": {"path": f"docs/renew-guide/qa-cases/{cid}/scenarios.md", "count": 2,
                          "authored_at": "2026-10-17T11:00:00+0900", "sha256": sc_sha},
            "evidence": [
                ev("capture", "지금 화면", "docs/designs/handoff/qa-cases/c1/cap.png", cap),
                ev("control_capture", "정상 쪽", "docs/designs/handoff/qa-cases/c1/ctl.png", ctl),
                ev("repro_run", "run1 재현", result="success"),
                ev("probe", "응답 원문 없음"),
                ev("log", "곁가지 관측"),
                ev("log", "신고 캡처(접수)", "docs/designs/handoff/qa-cases/c1/reported.png", rep),
                ev("log", "사라진 캡처", "docs/designs/handoff/qa-cases/c1/gone.png", "4" * 64),
                ev("log", "두 곳에 있는 캡처", "docs/designs/handoff/qa-cases/c1/dup.png", dup),
                ev("log", "바뀐 캡처", "docs/designs/handoff/qa-cases/c1/changed.png", "5" * 64),
                ev("cause", cause),
                ev("plan", "", f"docs/renew-guide/qa-cases/{cid}/case.md", md_sha),
                ev("annotated", "① 간격", "docs/designs/handoff/qa-cases/c1/ann.png", ann,
                   src="docs/designs/handoff/qa-cases/c1/cap.png"),
                ev("test", f"{MARK_SELF} RED→GREEN, 뮤테이션 셋 기대대로", "test/feature/x/a_test.dart", "0" * 64),
                ev("gate", f"{MARK_SELF} ALL GREEN", "build/evidence/c1/gate-01.log", "1" * 64),
                ev("after_capture", f"{MARK_SELF} 고친 뒤", "docs/designs/handoff/qa-cases/c1/after.png", "2" * 64),
                ev("verifier", f"{MARK_VERIFIER} 핵심 현상 소멸", verifier_id="A", core="yes", round=1)],
            "blocks": blocks, "cycles": [{"round": 1, "note": MARK_CYCLE}]}
    ledger = {"schema_version": 1, "cases": [
        case("c1", md1, sc1, [{"id": "BLK1", "q": "[POLICY] 간격은? 기본(추천): 12", "answer": ANSWER_1,
                               "opened_at": "2026-10-17T09:30:00+0900", "resolved_at": "2026-10-17T09:40:00+0900"}],
             "lib/feature/x/a.dart:3 — 바닥 거리가 안전 영역 그대로다"),
        case("c2", md2, sc2, [], "lib/feature/x/b.dart:2 — 표면 고르기가 세 갈래다"),
        case("c3", md2, sc2, [{"id": "BLK1", "q": "[POLICY] 열린 질문", "answer": None,
                               "opened_at": "2026-10-17T09:30:00+0900", "resolved_at": None}],
             "lib/feature/x/b.dart:4 — 다른 묶음")]}
    ledger_path = os.path.join(orch, LEDGER_REL)
    _w(orch, LEDGER_REL, json.dumps(ledger, ensure_ascii=False, indent=1))
    round_dir = os.path.join(orch, "docs", "designs", "handoff", "qa-round-x")
    plan = {"generated_at": "2026-10-17T10:00:00+09:00", "unbatched": [], "batches": [
        {"order": 1, "branch": "fix/qa-a", "cases": ["c1", "c2"], "files": ["lib/feature/x/a.dart", "lib/feature/x/b.dart"],
         "oracle": "device", "depends_on": [], "note": "자유대화 입력창", "needs_review": False, "needs_review_cases": []},
        {"order": 2, "branch": "fix/qa-b", "cases": ["c3"], "files": ["lib/feature/y.dart"], "oracle": "test",
         "depends_on": [1], "note": "다른 묶음", "needs_review": True, "needs_review_cases": ["c3"]}]}
    plan_sha = _w(round_dir, "plan.json", json.dumps(plan, ensure_ascii=False))
    manifest = {"schema_version": 1, "run_id": "run_abc123", "round_dir": round_dir, "orch_tree": orch,
                "ledger": {"path": ledger_path, "sha256_at_start": "3" * 64}, "base": {"ref": "origin/dev", "sha": base},
                "device": {"udid": "SIM-1", "owner_batch": "fix/qa-a"}, "started_at": "2026-10-17T01:00:00Z",
                "ended_at": None, "sessions": [{"role": "orchestrator", "session_id": "s1"}], "stages": [], "gates": [],
                "batches": [{"order": 1, "branch": "fix/qa-a", "worktree": wt, "case_ids": ["c1", "c2"],
                             "depends_on": [], "files": ["lib/feature/x/a.dart"]}],
                "plan": {"path": os.path.join(round_dir, "plan.json"), "sha256": plan_sha}}
    _w(round_dir, "run-manifest.json", json.dumps(manifest, ensure_ascii=False))
    prescan = [{"case_id": "c1", "files": ["lib/feature/x/a.dart"], "oracle": "device", "oracle_why": "렌더 결과",
                "confidence": "high"},
               {"case_id": "c2", "files": ["lib/feature/x/b.dart"], "oracle": "test", "confidence": "low"}]
    _w(round_dir, "prescan.json", json.dumps(prescan, ensure_ascii=False))
    return {"orch": orch, "wt": wt, "base": base, "round": round_dir, "ledger": ledger_path, "ledger_obj": ledger,
            "plan": os.path.join(round_dir, "plan.json"), "manifest": os.path.join(round_dir, "run-manifest.json"),
            "prescan": os.path.join(round_dir, "prescan.json"), "md1": md1, "sc1": sc1}


def _args(fx, stage, out_rel, **kw):
    a = argparse.Namespace(stage=stage, batch="fix/qa-a", round_dir=fx["round"], ledger=fx["ledger"], plan=fx["plan"],
                           case=[], manifest=fx["manifest"], worktree=None, base_sha=None, prescan=None,
                           diagnosis_result=None, override=[], now=None, out=os.path.join(fx["round"], out_rel))
    for k, v in kw.items():
        setattr(a, k, v)
    return a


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
            return all(w in str(exc) for w in words)
        except Exception as exc:  # noqa: BLE001 — 거부 대신 엉뚱한 예외로 죽으면 그것도 실패로 센다
            print(f"      (거부가 아니라 {type(exc).__name__}: {exc})")
            return False
        return False

    # ── case.md 절 고르기
    ex = extract_sections(CASE_MD_NUMBERED, SCENARIO_SECTIONS)
    t = ex["text"]
    check("qa-defect-loop 꼴: 시나리오 입력은 §1·§2·§2b·§4 와 §7(사람 결정)만 남긴다",
          [k.split(".")[0] for k in ex["kept"]] == ["## 1", "## 2", "## 2b", "## 4", "## 7"] and "BLK1 답 요약" in t)
    check("  §0(한눈에)·§3·§5·§6·§9 와 숨어든 원인 하위 절·구현 행이 빠진다",
          all(m not in t for m in (MARK_CAUSE0, MARK_PLAN5, MARK_FIXREC, "숨어든 구현 행", "숨어든 원인 하위 절",
                                   "검증자에게는 가는", "테스트 계획")))
    check("  «3단계 결과» 는 §3 이 아니고, «8-1.» 은 번호 절이 아니라 빠진다",
          "번호 3 처럼" not in t and "번호 꼴이 아니다" not in t)
    check("  남긴 절의 원문은 그대로다(표·목록·재현 레시피·코드 블록 안 제목까지)",
          "| 서버가 주는 것 | 없다 |" in t and "입력창은 `qa_free_chat_composer` 영역이다." in t and RECIPE in t
          and "## 9. 코드 블록 안 제목은 제목이 아니다" in t and "막대 위로 띄워야 한다." in t)
    check("  빠진 행·절을 이름으로 남긴다", "코드 · 반영 계획" in ex["dropped_rows"]
          and {"5. 수정 계획", "3. 원인", "원인 후보", "(머리말)"} <= set(ex["dropped_sections"]))
    exv = extract_sections(CASE_MD_NUMBERED, VERIFY_SECTIONS)
    check("번호 꼴: 검증자에게는 §3·§4 만 간다(수정 기록 절·«3단계 결과» 는 빠진다)",
          [k.split(".")[0] for k in exv["kept"]] == ["## 3", "## 4"] and MARK_FIXREC not in exv["text"]
          and "번호 3 처럼" not in exv["text"])
    exc = extract_sections(CASE_MD_CARD, SCENARIO_SECTIONS)
    tc = exc["text"]
    check("카드 꼴: 행동 수준 행(캡처·고장 난 결과·서버·실측·재현·결정)은 남고 기대 동작 절도 남는다",
          all(f"| {r} |" in tc for r in ("캡처", "고장 난 사용자 결과", "서버가 주는 것", "실측", "재현", "결정"))
          and "두담이 머리 위에 재시도 스낵바." in tc)
    check("  구현 수준 행(코드·반영 계획·왜 이렇게 됐나·책임 층·빨개질 테스트·다른 화면 영향)과 원인·계획·수정 기록 절이 빠진다",
          "빠져야 한다" not in tc and MARK_PLAN5 not in tc and MARK_FIXREC not in tc and "카드 꼴 원인 절" not in tc
          and set(exc["dropped_rows"]) >= {"왜 이렇게 됐나", "코드 · 반영 계획", "책임 층", "그 층에서 빨개질 테스트",
                                            "다른 화면 영향"})
    excv = extract_sections(CASE_MD_CARD, VERIFY_SECTIONS)
    check("카드 꼴: 검증자에게는 원인 절과 기대 동작 절이 가고 반영 계획·수정 기록은 안 간다",
          "카드 꼴 원인 절" in excv["text"] and "두담이 머리 위에" in excv["text"]
          and MARK_PLAN5 not in excv["text"] and MARK_FIXREC not in excv["text"])
    exa = extract_sections(CASE_MD_ALTNUM, SCENARIO_SECTIONS)
    ta = exa["text"]
    check("번호 뜻이 다른 꼴(«## 1. 원인»·«## 4. 수정 계획»·«## 4. 원인»)은 번호가 아니라 이름으로 빠진다",
          all(m not in ta for m in ("숨은 원인 1", "숨은 계획 4", "숨은 원인 4", "바꾸면 미리보기")))
    check("  그 꼴의 조사·실측·결정 절과 «카드 한 장» 의 행동 행은 남는다",
          "조사 본문" in ta and "실측 본문" in ta and "결정 본문" in ta and "| 재현 | 항상 |" in ta
          and "| 코드 · 반영 계획 |" not in ta)
    exav = extract_sections(CASE_MD_ALTNUM, VERIFY_SECTIONS)
    check("  검증자 몫에서는 그 꼴의 원인 절(«## 1. 원인»·«## 4. 원인»)이 가고 수정 계획은 안 간다",
          "숨은 원인 1" in exav["text"] and "숨은 원인 4" in exav["text"] and "숨은 계획 4" not in exav["text"])
    check("목록 번호 뒤에 붙은 코드 울타리(«2. ```bash»)를 짝지어 읽어 그 뒤 §3·§5 가 코드 블록 안으로 숨지 않는다",
          "flutter run --flavor dev -d <UDID>" in t and "검증자에게는 가는" not in t and MARK_PLAN5 not in t)
    broken = "## 1. 관측\n\n관측 본문\n\n```dart\n코드\n\n## 3. 원인\n\n숨은 원인\n"
    exb = extract_sections(broken, SCENARIO_SECTIONS)
    check("울타리 짝이 안 맞는 문서는 울타리를 무시해 원인 절이 따로 빠진다(안전한 쪽)",
          "관측 본문" in exb["text"] and "숨은 원인" not in exb["text"])
    check("이름 분류: «관측과 기대 동작» 은 관측·기대, «재현·원인» 은 재현·원인",
          label_categories("관측과 기대 동작") == {"observation", "expected"}
          and label_categories("재현·원인") == {"repro", "cause"})

    sb = tempfile.mkdtemp(prefix="context_pack_selftest_")
    try:
        fx = _fixture(sb)
        wt, base, rd = fx["wt"], fx["base"], fx["round"]

        # ── diagnose pack
        a = _args(fx, "diagnose", "packs/diag.json", prescan=fx["prescan"], override=["이번 회차만: 캡처는 SE 로"])
        pack = build_pack(a)
        raw = dump(pack)
        check("진단 pack 을 만든다", pack.get("stage") == "diagnose" and pack.get("kind") == PACK_KIND)
        check("같은 입력이면 같은 바이트다", dump(build_pack(a)) == raw)
        a2 = _args(fx, "diagnose", "packs/diag.json", prescan=fx["prescan"], override=["이번 회차만: 캡처는 SE 로"],
                   now="2026-10-17T03:00:00Z")
        p2 = build_pack(a2)
        check("--now 는 바이트를 바꾸되 지문(pack_digest)은 그대로다", dump(p2) != raw
              and p2.get("pack_digest") == pack.get("pack_digest") is not None and p2.get("generated_at") == "2026-10-17T03:00:00Z")
        check("pack_digest 가 내용과 맞고 check 가 통과한다",
              bool(pack.get("pack_digest")) and pack.get("pack_digest") == canonical_digest(pack, ("pack_digest", "generated_at"))
              and pack_problems(pack) == [])
        c1 = next((c for c in pack.get("cases", []) if c.get("id") == "c1"), {})
        check("신고 원문·기대 결과·재현 레시피·결정 답이 글자 하나 안 바뀌고 들어간다",
              c1.get("reported", {}).get("raw") == RAW_REPORT and c1.get("expected", {}).get("text") == "막대 위로 띄운다"
              and c1.get("repro", {}).get("recipe") == RECIPE and (c1.get("blocks") or [{}])[0].get("answer") == ANSWER_1)
        kinds = {e.get("kind") for c in pack.get("cases", []) for e in c.get("evidence", [])}
        check("진단 pack 의 증거는 지금 진단이 받는 것(캡처·대조군·재현·프로브·로그)뿐이다",
              kinds == {"capture", "control_capture", "repro_run", "probe", "log"})
        check("진단 pack 에 검증자 결론·자평·미룬 지적·사이클이 없다",
              all(m.encode() not in raw for m in (MARK_VERIFIER, MARK_SELF, MARK_DEFER, MARK_CYCLE)))
        check("원본을 다시 열 수 있게 원장·계획·manifest·선스캔·역할표의 경로와 sha256 을 남긴다",
              pack.get("sources", {}).get("ledger", {}).get("sha256") == sha256_file(fx["ledger"])
              and pack["sources"].get("plan", {}).get("sha256") == sha256_file(fx["plan"])
              and pack["sources"].get("manifest", {}).get("path") == fx["manifest"]
              and pack["sources"].get("prescan", {}).get("sha256") == sha256_file(fx["prescan"])
              and bool(pack["sources"].get("roles", {}).get("sha256")))
        check("run_id·기기·워크트리는 manifest, base 는 지금 HEAD 다",
              pack.get("run_id") == "run_abc123" and pack.get("device", {}).get("udid") == "SIM-1"
              and pack.get("worktree") == wt and pack.get("base_sha") == base)
        check("결과 경로·스키마·쓸 수 있는 자리가 진단 몫으로 정해진다",
              pack.get("result", {}).get("path") == os.path.join(wt, "build", "qa-batch", "result-diagnose.json")
              and pack["result"].get("schema") == RESULT_SCHEMA
              and os.path.join(wt, "docs", "renew-guide", "qa-cases", "c1") + "/" in pack.get("allowed_write", [])
              and not any(p == wt + "/" for p in pack.get("allowed_write", [])))
        check("선스캔(§1-1)과 묶음 계획이 케이스·묶음에 붙는다",
              c1.get("prescan", {}).get("oracle_why") == "렌더 결과" and pack.get("batch_plan", {}).get("order") == 1)
        check("그 회차에만 더한 지시가 원문 그대로 남는다",
              pack.get("session_overrides") == [{"text": "이번 회차만: 캡처는 SE 로"}])
        # ── D5: 워커는 자기 워크트리 안의 pack 사본을 읽고, pack 이 가리키는 입력은 절대경로다
        wc = os.path.join(wt, "build", "qa-batch", "pack-diagnose.json")
        check("pack 은 워커가 읽을 사본 자리(워크트리 build/qa-batch/pack-<stage>.json)를 적는다",
              pack.get("worker_copy") == wc)
        evp = {e.get("path"): e for e in c1.get("evidence", [])}
        e_rep = evp.get("docs/designs/handoff/qa-cases/c1/reported.png", {})
        check("회차 트리에만 있는 신고 캡처는 그 절대경로와 해시 일치를 적는다",
              e_rep.get("abs_path") == os.path.join(fx["orch"], "docs/designs/handoff/qa-cases/c1/reported.png")
              and e_rep.get("found_in") == "orchestrator" and e_rep.get("sha256_ok") is True)
        e_cap = evp.get("docs/designs/handoff/qa-cases/c1/cap.png", {})
        check("워크트리에 있는 증거는 워크트리 쪽 절대경로를 적는다(같은 파일이 두 곳에 있으면 워크트리가 먼저)",
              e_cap.get("abs_path") == os.path.join(wt, "docs/designs/handoff/qa-cases/c1/cap.png")
              and e_cap.get("found_in") == "worktree" and e_cap.get("sha256_ok") is True)
        e_gone = evp.get("docs/designs/handoff/qa-cases/c1/gone.png", {})
        check("어디에도 없는 증거는 abs_path 가 null 이고 해시 일치가 false 다(원장 경로는 그대로 남긴다)",
              "abs_path" in e_gone and e_gone.get("abs_path") is None and e_gone.get("sha256_ok") is False
              and e_gone.get("path") == "docs/designs/handoff/qa-cases/c1/gone.png")
        e_dup = evp.get("docs/designs/handoff/qa-cases/c1/dup.png", {})
        check("같은 이름이 두 곳에 있으면 원장 해시와 맞는 쪽(회차 트리)을 고른다",
              e_dup.get("abs_path") == os.path.join(fx["orch"], "docs/designs/handoff/qa-cases/c1/dup.png")
              and e_dup.get("sha256_ok") is True)
        e_chg = evp.get("docs/designs/handoff/qa-cases/c1/changed.png", {})
        check("해시가 다른 파일만 있으면 그 경로를 적되 sha256_ok 를 false 로 둔다",
              e_chg.get("abs_path") == os.path.join(wt, "docs/designs/handoff/qa-cases/c1/changed.png")
              and e_chg.get("sha256_ok") is False)
        check("케이스 폴더는 워크트리 안 절대경로이고 결과 검사 명령의 --pack 은 워커 사본이다",
              c1.get("case_dir") == wt + "/docs/renew-guide/qa-cases/c1/"
              and f"--pack {wc}" in (pack.get("result") or {}).get("check", ""))

        def abs_paths(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    if k == "abs_path" and v is not None:
                        yield v
                    else:
                        yield from abs_paths(v)
            elif isinstance(o, list):
                for v in o:
                    yield from abs_paths(v)
        aps = list(abs_paths(pack))
        check("pack 안의 abs_path 는 전부 절대경로이고 하나 이상 있다", bool(aps) and all(os.path.isabs(x) for x in aps))
        fixer = os.path.join(HERE, "..", "..", "..", "agents", "qa-batch-fixer.md")
        try:
            fixer_text = open(fixer, encoding="utf-8").read()
        except OSError:
            fixer_text = ""
        check("묶음 담당 정의가 pack 의 abs_path 입력을 읽기만 해도 된다는 예외를 적고 있다(없으면 워커가 첫 줄에서 선다)",
              "`abs_path`" in fixer_text and "읽기만" in fixer_text)
        # ── 금지 목록과 정의 예외가 같은 대상을 말하나(2라운드 HIGH — 반대 지시 두 개를 받은 워커는 열기를 거부하거나 선다)
        check("pack 의 금지·예외 문구와 qa-batch-fixer.md 의 읽기 예외가 같은 대상을 말한다",
              exception_alignment_problems(pack, fixer_text) == [])
        check("  수정 pack 도 같다", exception_alignment_problems(build_pack(_args(fx, "fix", "packs/fx-align.json")),
                                                          fixer_text) == [])
        no_exc = re.sub(r"예외는 읽기 하나다\..*?(?=\n- )", "", fixer_text, count=1, flags=re.S)
        check("  정의에서 예외 문장을 지우면 빨갛다", no_exc != fixer_text and bool(exception_alignment_problems(pack, no_exc)))
        more = fixer_text.replace("`result.schema_file` 이 가리키는", "`result.schema_file`·`sources` 가 가리키는", 1)
        check("  정의의 예외 대상만 늘리면(sources) 빨갛다", more != fixer_text and bool(exception_alignment_problems(pack, more)))
        fewer = fixer_text.replace("`abs_path` 칸과 `result.schema_file` 이 가리키는", "`abs_path` 칸이 가리키는", 1)
        check("  정의의 예외 대상만 줄이면(result.schema_file 빼기) 빨갛다",
              fewer != fixer_text and bool(exception_alignment_problems(pack, fewer)))
        old_forbid = copy.deepcopy(pack)
        old_forbid["forbidden"] = [x for x in old_forbid.get("forbidden", []) if "읽기" not in x] + \
            ["다른 워크트리 · 메인 레포 읽기와 쓰기"]
        check("  pack 금지 목록을 예외 없는 «읽기와 쓰기» 로 되돌리면 빨갛다", bool(exception_alignment_problems(old_forbid, fixer_text)))
        half = copy.deepcopy(pack)
        half["forbidden"] = [x for x in half.get("forbidden", []) if "읽기" not in x] + \
            ["이 워크트리 밖 읽기(예외: pack 의 abs_path 가 가리키는 파일은 읽기만 한다)"]
        check("  pack 의 읽기 금지 문구가 예외 대상 하나(result.schema_file)를 빠뜨리면 빨갛다",
              bool(exception_alignment_problems(half, fixer_text)))
        narrow = copy.deepcopy(pack)
        narrow["read_exception_fields"] = ["abs_path"]
        check("  pack 의 예외 대상만 줄이면 빨갛다", bool(exception_alignment_problems(narrow, fixer_text)))
        check("도움말과 머리 설명이 verify 단계는 아직 B5 흐름에 연결하지 않았다고 적는다",
              VERIFY_NOT_WIRED in (__doc__ or "") and VERIFY_NOT_WIRED in _pack_help())
        check("역할 정의 파일을 워크트리 안 경로로 가리킨다",
              pack.get("agent", {}).get("file") == os.path.join(wt, ".claude/agents/qa-batch-fixer.md"))
        p1 = build_pack(_args(fx, "diagnose", "packs/d1.json", case=["c2"]))
        check("--case 로 묶음 안 케이스 하나만 고른다", [c["id"] for c in p1.get("cases", [])] == ["c2"])
        check("묶음 밖 케이스(--case c3)는 거부한다", refuses(lambda: build_pack(_args(fx, "diagnose", "x.json", case=["c3"])),
                                                    "c3"))
        check("계획에 없는 묶음은 거부한다", refuses(lambda: build_pack(_args(fx, "diagnose", "x.json", batch="fix/qa-z")),
                                               "계획"))
        bad_plan = json.load(open(fx["plan"], encoding="utf-8"))
        bad_plan["batches"][0]["cases"].append("c404")
        _w(rd, "plan-bad.json", json.dumps(bad_plan))
        check("원장에 없는 케이스가 계획에 있으면 거부한다",
              refuses(lambda: build_pack(_args(fx, "diagnose", "x.json", plan=os.path.join(rd, "plan-bad.json"))), "c404"))
        man = json.load(open(fx["manifest"], encoding="utf-8"))
        _w(rd, "m-round.json", json.dumps(dict(man, round_dir=os.path.join(sb, "elsewhere"))))
        check("manifest 의 회차 폴더가 --round-dir 와 다르면 거부한다",
              refuses(lambda: build_pack(_args(fx, "diagnose", "x.json", manifest=os.path.join(rd, "m-round.json"))),
                      "회차 폴더"))
        _w(rd, "m-ledger.json", json.dumps(dict(man, ledger={"path": "/elsewhere/cases.json", "sha256_at_start": "x"})))
        check("manifest 의 원장이 --ledger 와 다르면 거부한다",
              refuses(lambda: build_pack(_args(fx, "diagnose", "x.json", manifest=os.path.join(rd, "m-ledger.json"))), "원장"))
        check("--worktree 가 manifest 의 묶음 워크트리와 다르면 거부한다",
              refuses(lambda: build_pack(_args(fx, "diagnose", "x.json", worktree=fx["orch"])), "워크트리"))
        pn = build_pack(_args(fx, "diagnose", "packs/nomani.json", manifest=None))
        check("manifest 없이도 git worktree 목록에서 묶음 워크트리를 찾는다(run_id·기기는 null)",
              pn.get("worktree") == wt and pn.get("run_id") is None and pn.get("device") is None)
        check("오케스트레이터 트리(dev)를 묶음 워크트리로 주면 거부한다",
              refuses(lambda: build_pack(_args(fx, "diagnose", "x.json", manifest=None, worktree=fx["orch"])), "브랜치"))
        check("--out 이 회차 폴더 밖이면 거부한다",
              refuses(lambda: build_pack(_args(fx, "diagnose", "x.json", out=os.path.join(sb, "out.json"))), "회차 폴더"))

        # ── 한 건 루프(--same-tree): 원장이 든 트리를 그대로 담당 워크트리로 쓴다(2026-11-25 «B3·B4 를 맡긴다»)
        _w(wt, LEDGER_REL, json.dumps(fx["ledger_obj"], ensure_ascii=False, indent=1))
        srd = os.path.join(wt, "docs", "designs", "stage-handoff", "qa-cases", "c1")
        _w(srd, "plan.json", json.dumps({"batches": [{"order": 1, "branch": "fix/qa-a", "cases": ["c1"]}]}))

        def solo(**kw):
            base_kw = dict(round_dir=srd, ledger=os.path.join(wt, LEDGER_REL), plan=os.path.join(srd, "plan.json"),
                           manifest=None, worktree=wt, out=os.path.join(srd, "pack.json"))
            base_kw.update(kw)
            return _args(fx, "diagnose", "unused.json", **base_kw)
        check("한 트리(원장 트리 = 담당 트리)는 --same-tree 없이 거부한다",
              refuses(lambda: build_pack(solo()), "오케스트레이터 트리"))
        ps = build_pack(solo(same_tree=True))
        check("--same-tree 면 같은 트리로 진단 pack 을 만든다(워크트리·base·케이스)",
              ps.get("worktree") == wt and ps.get("base_sha") == _g(wt, "rev-parse", "HEAD")
              and [c["id"] for c in ps.get("cases") or []] == ["c1"])
        check("--same-tree 는 run-manifest 와 함께 쓰면 거부한다",
              refuses(lambda: build_pack(solo(same_tree=True, manifest=fx["manifest"])), "run-manifest"))
        check("--same-tree 인데 워크트리가 원장 트리와 다르면 거부한다",
              refuses(lambda: build_pack(solo(same_tree=True, ledger=fx["ledger"])), "원장 트리"))
        ord_ = os.path.join(fx["orch"], "docs", "designs", "stage-handoff", "qa-cases", "c1")
        _w(ord_, "plan.json", json.dumps({"batches": [{"order": 1, "branch": "dev", "cases": ["c1"]}]}))
        _w(fx["orch"], LEDGER_REL, json.dumps(fx["ledger_obj"], ensure_ascii=False, indent=1))
        check("--same-tree 는 기본 브랜치(dev) 묶음을 거부한다",
              refuses(lambda: build_pack(_args(fx, "diagnose", "unused.json", batch="dev", round_dir=ord_, ledger=fx["ledger"],
                                               plan=os.path.join(ord_, "plan.json"), manifest=None, worktree=fx["orch"],
                                               out=os.path.join(ord_, "pack.json"), same_tree=True)), "기본 브랜치(dev)"))
        check("--same-tree 는 verify pack 에 쓰지 않는다",
              refuses(lambda: build_pack(_args(fx, "verify", "unused.json", round_dir=srd, ledger=os.path.join(wt, LEDGER_REL),
                                               plan=os.path.join(srd, "plan.json"), manifest=None, worktree=wt,
                                               out=os.path.join(srd, "v.json"), same_tree=True)), "diagnose·fix"))
        _g(wt, "checkout", "-q", "--", LEDGER_REL)

        # ── fix pack
        check("묶음 케이스에 미해소 ⛔ 가 있으면 3단계 pack 을 만들지 않는다",
              refuses(lambda: build_pack(_args(fx, "fix", "x.json", batch="fix/qa-b", manifest=None,
                                               worktree=wt)), "c3", "BLK1"))
        led = copy.deepcopy(fx["ledger_obj"])
        led["cases"][0]["blocks"].append({"id": "BLK2", "q": "[POLICY] 새 질문", "answer": None,
                                          "opened_at": "x", "resolved_at": None})
        _w(fx["orch"], "docs/renew-guide/qa-cases/cases-open.json", json.dumps(led, ensure_ascii=False))
        open_ledger = os.path.join(fx["orch"], "docs/renew-guide/qa-cases/cases-open.json")
        check("  같은 묶음 안 케이스(c1 BLK2)가 열려 있어도 거부한다",
              refuses(lambda: build_pack(_args(fx, "fix", "x.json", ledger=open_ledger, manifest=None)), "BLK2"))
        fp = build_pack(_args(fx, "fix", "packs/fix.json", prescan=fx["prescan"]))
        f1 = next((c for c in fp.get("cases", []) if c.get("id") == "c1"), {})
        dg = f1.get("diagnosis") or {}
        check("수정 pack 은 승인된 진단 카드(plan 증거)의 경로·sha256 과 원인 메모·책임 층을 싣는다",
              dg.get("plan", {}).get("sha256") == fx["md1"] and dg.get("cause_layer") == "ui"
              and dg.get("cause_notes") == ["lib/feature/x/a.dart:3 — 바닥 거리가 안전 영역 그대로다"])
        check("수정 pack 의 증거에 진단 산출(원인·계획·표시본)이 더해진다",
              {e["kind"] for e in f1.get("evidence", [])} >= {"cause", "plan", "annotated"}
              and not {e["kind"] for e in f1.get("evidence", [])} & {"verifier", "test", "gate", "after_capture"})
        check("수정 pack 은 쓸 수 있는 자리가 워크트리 전체이고 원장은 금지 자리다",
              fp.get("allowed_write") == [wt + "/"] and os.path.join(wt, LEDGER_REL) in fp.get("forbidden_paths", []))
        dres = {"schema_version": 1, "stage": "diagnose", "batch": "fix/qa-a", "cases": [
            {"case_id": "c1", "root_cause": {"summary": "바닥 거리", "verified": "reversed-repro", "verification_note": "뒤집음"},
             "affected_files": [{"path": "lib/feature/x/a.dart", "line_start": 3, "line_end": 3}],
             "cause_layer": "ui", "layer_evidence": "lib/feature/x/a.dart:3",
             "proposed_changes": [{"path": "lib/feature/x/a.dart", "change": "12 를 더한다"}],
             "regression_plan": {"test_path": "test/feature/x/a_regression_test.dart", "assertion": "12",
                                 "red_expected": "0", "fail_open_check": "키 삭제"},
             "other_screens_impact": {"none": True, "evidence": "grep"}, "capture_refs": [],
             "card_path": "docs/renew-guide/qa-cases/c1/case.md"}],
            "blocking_decisions": [{"case_id": "c1", "id": "Q1", "tag": "POLICY", "question": "간격?",
                                    "default": "12", "evidence_ref": None, "blocking": True}]}
        dres_raw = json.dumps(dres, ensure_ascii=False).encode("utf-8")
        _w(rd, "results/result-diagnose-fix-qa-a.json", dres_raw)
        _w(rd, "results/result-diagnose-fix-qa-a.json.sha256", f"{sha256_bytes(dres_raw)}  result-diagnose-fix-qa-a.json\n")
        dpath = os.path.join(rd, "results", "result-diagnose-fix-qa-a.json")
        fp2 = build_pack(_args(fx, "fix", "packs/fix2.json", diagnosis_result=dpath))
        r1 = (next((c for c in fp2.get("cases", []) if c.get("id") == "c1"), {}).get("diagnosis") or {}).get("result") or {}
        check("검사 통과한 진단 결과를 주면 케이스별 원인·계획·회귀 계획·질문을 그대로 싣는다",
              r1.get("proposed_changes") == dres["cases"][0]["proposed_changes"]
              and r1.get("decisions") == dres["blocking_decisions"]
              and fp2.get("sources", {}).get("diagnosis_result", {}).get("sha256") == sha256_bytes(dres_raw))
        _w(rd, "results/result-diagnose-fix-qa-a.json.sha256", f"{'9' * 64}  result-diagnose-fix-qa-a.json\n")
        check("진단 결과 사본이 옆 sha256 과 다르면 거부한다",
              refuses(lambda: build_pack(_args(fx, "fix", "x.json", diagnosis_result=dpath)), "sha256"))
        other = json.dumps(dict(dres, batch="fix/qa-b")).encode("utf-8")
        _w(rd, "results/other.json", other)
        _w(rd, "results/other.json.sha256", f"{sha256_bytes(other)}  other.json\n")
        _w(rd, "results/nosidecar.json", dres_raw)
        check("검사를 거친 사본(옆 sha256 파일)이 아니면 거부한다",
              refuses(lambda: build_pack(_args(fx, "fix", "x.json",
                                               diagnosis_result=os.path.join(rd, "results/nosidecar.json"))), "sha256"))
        check("다른 묶음의 진단 결과는 거부한다",
              refuses(lambda: build_pack(_args(fx, "fix", "x.json", diagnosis_result=os.path.join(rd, "results/other.json"))),
                      "묶음"))

        # ── 수정 커밋 뒤 verify pack
        _w(wt, "lib/feature/x/a.dart", "".join(f"// a {i}\n" for i in range(1, 31)) + "// 수정\n")
        _g(wt, "commit", "-qam", "수정")
        head = _g(wt, "rev-parse", "HEAD")
        _w(wt, "build/qa-batch/result-fix.json", json.dumps({"stage": "fix", "notes": MARK_RESULT}, ensure_ascii=False))
        _w(wt, "docs/renew-guide/qa-cases/c1/case.md", CASE_MD_NUMBERED)   # 지문 그대로(진단 카드 그대로)
        check("진단 pack 의 base 를 HEAD 와 다르게(옛 base) 주면 거부한다 — 진단은 커밋이 없는 자리에서 시작한다",
              refuses(lambda: build_pack(_args(fx, "diagnose", "x.json", base_sha=base)), "HEAD"))
        vp = build_pack(_args(fx, "verify", "packs/verify.json"))
        vraw = dump(vp)
        check("검증자 pack 을 만들고 대상 sha 는 지금 HEAD, 수정 파일 목록은 git diff 에서 읽는다",
              vp.get("target_sha") == head and vp.get("base_sha") == base and vp.get("fix_files") == ["lib/feature/x/a.dart"])
        check("검증자 pack 은 허용 목록 검사를 통과한다", verify_pack_problems(vp) == [] and pack_problems(vp) == [])
        check("검증자 pack 에 다른 검증자 결론·구현자 자평·수정 기록 절·수정 결과 JSON·수정 계획·한눈에 원인이 없다",
              all(m.encode() not in vraw for m in (MARK_VERIFIER, MARK_SELF, MARK_FIXREC, MARK_DEFER, MARK_CYCLE,
                                                   MARK_RESULT, MARK_PLAN5, MARK_CAUSE0)))
        v1 = next((c for c in vp.get("cases", []) if c.get("id") == "c1"), {})
        v2 = next((c for c in vp.get("cases", []) if c.get("id") == "c2"), {})
        check("검증자에게 신고 원문·기대·재현 레시피·결정 답 원문이 간다",
              v1.get("reported", {}).get("raw") == RAW_REPORT and v1.get("repro", {}).get("recipe") == RECIPE
              and (v1.get("blocks") or [{}])[0].get("answer") == ANSWER_1 and set(v1.get("expected", {})) == {"source", "ref", "text"})
        check("검증자에게 시나리오 경로·sha256 과 case.md §3·§4 원문이 간다(카드 꼴은 원인·기대 절)",
              v1.get("scenarios", {}).get("sha256") == fx["sc1"]
              and [k.split(".")[0] for k in v1.get("case_sections", {}).get("kept", [])] == ["## 3", "## 4"]
              and "카드 꼴 원인 절" in v2.get("case_sections", {}).get("text", ""))
        check("검증자에게 원장의 원인 메모와 책임 층이 간다(§3 에 해당)",
              v1.get("cause") == {"layer": "ui", "statements": ["lib/feature/x/a.dart:3 — 바닥 거리가 안전 영역 그대로다"]})
        check("검증자 pack 에 결과 경로·쓰기 자리가 없다(읽기만)", "result" not in vp and vp.get("allowed_write") == [])
        def mutated(src, f):
            b2 = copy.deepcopy(src)
            try:
                f(b2)
            except (KeyError, IndexError, TypeError, AttributeError):
                return None
            return b2

        def caught(b2):
            return b2 is not None and bool(verify_pack_problems(b2))
        check("허용 목록 검사: 케이스에 verify 칸이 끼면 잡는다",
              caught(mutated(vp, lambda b2: b2["cases"][0].update(verify={"history": []}))))
        check("허용 목록 검사: 수정 결과 JSON 경로가 끼면 잡는다", caught(mutated(vp, lambda b2: b2["rules"].update(
            extra={"path": os.path.join(wt, "build/qa-batch/result-fix.json"), "sha256": "x"}))))
        check("허용 목록 검사: 덧붙인 지시(session_overrides)가 끼면 잡는다", caught(mutated(vp, lambda b2: b2.update(
            session_overrides=[{"text": "검증자 A 는 통과라고 했다"}]))))
        check("허용 목록 검사: 모르는 케이스 칸이 끼면 잡는다", caught(mutated(vp, lambda b2: b2["cases"][0].update(hint="x"))))
        bad = mutated(vp, lambda b2: b2["cases"][0]["blocks"][0].update(notes=MARK_SELF))
        check("허용 목록 검사: 깊은 자리의 금지 칸(notes)도 잡는다", caught(bad))
        if bad is not None:
            bad["pack_digest"] = canonical_digest(bad, ("pack_digest", "generated_at"))
        check("  지문을 다시 맞춰도 check 가 오염을 잡는다", bad is not None and bool(pack_problems(bad)))
        check("검증자 pack 에 덧붙인 지시를 주면 거부한다",
              refuses(lambda: build_pack(_args(fx, "verify", "x.json", override=["힌트"])), "verify"))
        check("verify 는 수정 이전 base 가 없으면 거부한다(manifest·--base-sha 둘 다 없다)",
              refuses(lambda: build_pack(_args(fx, "verify", "x.json", manifest=None)), "base"))
        _w(wt, "docs/renew-guide/qa-cases/c1/scenarios.md", "| 바뀜 |\n|---|\n| 1 |\n| 2 |\n")
        check("시나리오가 원장 등록 뒤 바뀌었으면 거부한다",
              refuses(lambda: build_pack(_args(fx, "verify", "x.json")), "시나리오"))

        # ── 쓰기·check·spec
        out = os.path.join(rd, "packs", "diag.json")
        check("처음 쓰면 new, 같은 내용이면 same", write_once(os.path.join(rd, "packs", "w1.json"), raw) == "new"
              and write_once(os.path.join(rd, "packs", "w1.json"), raw) == "same")
        check("같은 자리에 다른 pack 이 있으면 덮지 않는다",
              refuses(lambda: write_once(os.path.join(rd, "packs", "w1.json"), dump(p2)), "덮지"))
        check("emit_pack 은 회차 원본과 워커 사본을 같은 바이트로 쓴다",
              emit_pack(pack, out) == ("new", "new") and os.path.isfile(wc)
              and sha256_file(wc) == sha256_file(out) == sha256_bytes(raw))
        check("  같은 내용을 다시 내면 둘 다 same 이다", emit_pack(pack, out) == ("same", "same"))
        other_out = os.path.join(rd, "packs", "diag-now.json")
        check("  워커 사본 자리에 다른 pack 이 있으면 덮지 않고, 회차 원본도 쓰지 않는다",
              refuses(lambda: emit_pack(p2, other_out), "사본") and not os.path.exists(other_out))
        check("  --replace-copy 면 사본을 새 pack 으로 바꾼다",
              emit_pack(p2, other_out, replace_copy=True) == ("new", "replaced") and sha256_file(wc) == sha256_file(other_out))
        check("  되돌려 놓는다(원래 pack 으로 다시 바꾼다)",
              emit_pack(pack, out, replace_copy=True) == ("same", "replaced") and sha256_file(wc) == sha256_file(out))
        tampered = copy.deepcopy(pack)
        tampered["batch"] = "fix/qa-b"
        check("check: 만든 뒤 바뀐 pack(지문 불일치)을 잡는다", any("pack_digest" in p for p in pack_problems(tampered)))

        def spec_args(**kw):
            s = argparse.Namespace(stage="diagnose", batch="fix/qa-a", pack=out, worktree=wt, cases="c1,c2",
                                   device="SIM-1", out=os.path.join(rd, "spec-fix-qa-a-1.md"))
            for k, v in kw.items():
                setattr(s, k, v)
            return s
        text = build_spec(spec_args())
        lines = text.splitlines()
        check("spec 은 역할 줄 + 머리 다섯 줄 + 읽을 것 + 끝낼 때 다", len(lines) == 8
              and lines[1:6] == [f"워크트리 : {wt}", "묶음     : fix/qa-a", "케이스   : c1, c2",
                                 f"단계     : {STAGE_LINE['diagnose']}", "기기     : SIM-1 · 이 순번에만 쓴다"]
              and lines[6] == f"읽을 것: {wc}"
              and lines[7] == f"끝낼 때: {os.path.join(wt, 'build', 'qa-batch', 'result-diagnose.json')}, 스키마 v1")
        check("spec 에 «SKILL.md» 가 없다", "SKILL.md" not in text)
        try:
            sys.path.insert(0, HERE)
            import orca_batch  # noqa: E402 — 같은 폴더의 래퍼가 worker-start 직전에 하는 검사를 그대로 탄다
            ob_probs = orca_batch.spec_problems(orca_batch.spec_fields(text), "fix/qa-a")
        except Exception as exc:  # noqa: BLE001
            ob_probs = [f"orca_batch 를 못 불렀다: {exc}"]
        check("spec 이 orca_batch.py 의 spec 검사(spec_fields·spec_problems)를 통과한다", ob_probs == [])
        b, s = re.search(r"묶음\s*[:：]\s*(\S+)", text), re.search(r"단계\s*[:：]\s*([0-9])", text)
        check("사용량 측정이 spec 머리에서 묶음·단계를 읽는다(묶음 fix/qa-a · 단계 1)",
              bool(b and s) and b.group(1) == "fix/qa-a" and s.group(1) == "1")
        check("같은 입력이면 같은 spec 이다", build_spec(spec_args()) == text)
        check("--pack 으로 워커 사본을 줘도 같은 spec 이다", build_spec(spec_args(pack=wc)) == text)
        saved = open(wc, "rb").read()
        os.remove(wc)
        check("워커 사본이 없으면 spec 을 만들지 않는다(워커가 읽을 자리가 없다)", refuses(lambda: build_spec(spec_args()), "사본"))
        _w(os.path.dirname(wc), os.path.basename(wc), saved + b" ")
        check("워커 사본이 회차 원본과 다르면 spec 을 만들지 않는다", refuses(lambda: build_spec(spec_args()), "사본"))
        _w(os.path.dirname(wc), os.path.basename(wc), saved)
        check("기기 «없음» 이면 «기기 미배분 — 못 찍음» 이다",
              f"기기     : {NO_DEVICE_LINE}" in build_spec(spec_args(device="없음")).splitlines())
        check("--cases 가 pack 의 케이스와 다르면 거부한다", refuses(lambda: build_spec(spec_args(cases="c1")), "케이스"))
        check("--worktree 가 pack 과 다르면 거부한다", refuses(lambda: build_spec(spec_args(worktree=fx["orch"])), "워크트리"))
        check("--stage 가 pack 과 다르면 거부한다", refuses(lambda: build_spec(spec_args(stage="fix")), "단계"))
        check("회차 기기와 다른 UDID 를 주면 거부한다", refuses(lambda: build_spec(spec_args(device="SIM-9")), "SIM-9"))
        dev_other = copy.deepcopy(pack)
        dev_other["device"] = {"udid": "SIM-1", "owner_batch": "fix/qa-b"}
        dev_other["pack_digest"] = canonical_digest(dev_other, ("pack_digest", "generated_at"))
        _w(rd, "packs/dev-other.json", dump(dev_other))
        check("다른 묶음이 쓰는 기기를 주면 거부한다(기기는 한 번에 한 묶음)",
              refuses(lambda: build_spec(spec_args(pack=os.path.join(rd, "packs/dev-other.json"))), "fix/qa-b"))
        _w(rd, "packs/tampered.json", dump(tampered))
        check("지문이 안 맞는 pack 으로는 spec 을 만들지 않는다",
              refuses(lambda: build_spec(spec_args(pack=os.path.join(rd, "packs/tampered.json"))), "pack_digest"))
        fout = os.path.join(rd, "packs", "fix.json")
        emit_pack(fp, fout)
        ftext = build_spec(spec_args(stage="fix", pack=fout))
        check("진단 spec 의 단계 줄이 로컬 테스트·분석·빌드 금지와 ask 요청을 말한다(2026-10-18 사용자 지시)",
              all(w in lines[4] for w in ("flutter test", "analyze", "custom_lint", "빌드", "ask")))
        check("수정 spec 의 단계 줄에는 진단의 로컬 실행 금지가 없다(3단계는 파일 하나짜리 RED→GREEN 만 허용)",
              "flutter test" not in STAGE_LINE["fix"] and "flutter test" in STAGE_LINE["diagnose"])
        check("수정 spec 은 단계 3·result-fix.json 이다", f"단계     : {STAGE_LINE['fix']}" in ftext
              and ftext.rstrip().endswith(f"{os.path.join(wt, 'build', 'qa-batch', 'result-fix.json')}, 스키마 v1"))

        # ── worker_result 와 맞물림
        try:
            import worker_result as wr  # noqa: E402
            same = wr.canonical_digest(pack, ("pack_digest", "generated_at")) == pack["pack_digest"]
            ctx = wr._Ctx(wt, "diagnose")
            res = {"batch": "fix/qa-a", "base_sha": base, "run_id": "run_abc123", "case_ids": ["c1", "c2"]}
            wr._pack_checks(ctx, pack, res, "diagnose", pack["result"]["path"])
            joined = ctx.probs
        except Exception as exc:  # noqa: BLE001
            same, joined = False, [f"worker_result 를 못 불렀다: {exc}"]
        check("worker_result 와 지문 규칙이 같다", same)
        check("진단 pack 그대로 쓴 결과는 worker_result 의 pack 대조를 통과한다", joined == [])

        # ── 명령행
        me = os.path.abspath(__file__)
        cli = lambda *x: subprocess.run([sys.executable, me, *x], capture_output=True, text=True, timeout=120)  # noqa: E731
        common = ["--batch", "fix/qa-a", "--round-dir", rd, "--ledger", fx["ledger"], "--plan", fx["plan"],
                  "--manifest", fx["manifest"]]
        p = cli("pack", "--stage", "fix", *common, "--out", os.path.join(rd, "packs", "cli-fix.json"), "--replace-copy")
        fwc = os.path.join(wt, "build", "qa-batch", "pack-fix.json")
        check("명령행 pack 은 0 이고 마지막 줄이 pack 경로이며 워커 사본도 같은 바이트다", p.returncode == 0
              and p.stdout.strip().splitlines()[-1:] == [os.path.realpath(os.path.join(rd, "packs", "cli-fix.json"))]
              and os.path.isfile(fwc) and sha256_file(fwc) == sha256_file(os.path.join(rd, "packs", "cli-fix.json")))
        p = cli("pack", "--stage", "fix", *common, "--out", os.path.join(rd, "packs", "cli-fix.json"))
        check("같은 입력으로 다시 부르면 0(같은 내용)", p.returncode == 0)
        p = cli("pack", "--stage", "fix", *common, "--now", "2026-10-17T05:00:00Z", "--out", os.path.join(rd, "packs", "cli-fix-2.json"))
        check("다른 pack 이 워커 사본 자리에 있으면 명령행도 1 이고 회차 원본을 쓰지 않는다",
              p.returncode == 1 and not os.path.exists(os.path.join(rd, "packs", "cli-fix-2.json")))
        p = cli("pack", "--stage", "diagnose", *common, "--case", "c3", "--out", os.path.join(rd, "packs", "cli-x.json"))
        check("명령행 거부는 1 이다", p.returncode == 1)
        p = cli("spec", "--stage", "verify", "--batch", "fix/qa-a", "--pack", out, "--worktree", wt, "--cases", "c1,c2",
                "--device", "없음", "--out", os.path.join(rd, "spec-v.md"))
        check("verify 단계 spec 은 사용법 오류(2)다(검증자는 Orca worker 가 아니다)", p.returncode == 2)
        p = cli("check", "--pack", os.path.join(rd, "packs/tampered.json"))
        check("명령행 check 는 오염·지문 불일치에 1 이다", p.returncode == 1)
    except Exception as exc:  # noqa: BLE001 — 예상 밖 예외는 실패 한 건으로 세고 요약까지 간다(뒤 검사가 빠진 것은 MIN_CHECKS 가 잡는다)
        check(f"자기검증 본문이 예외 없이 끝난다 ({type(exc).__name__}: {str(exc)[:160]})", False)
    finally:
        shutil.rmtree(sb, ignore_errors=True)

    MIN_CHECKS = 122  # 지금 실제 건수. 느슨하게 두면 검사 여럿이 사라져도 통과한다(2026-10-18: +2 진단 단계 줄의 로컬 실행 금지 ·
    #                   2026-11-25: +6 한 건 루프의 --same-tree)
    if ran[0] < MIN_CHECKS:
        fails.append(f"검사가 {ran[0]}건만 돌았다 — 최소 {MIN_CHECKS}건")
        print(f"   ✗ {fails[-1]}")
    print(f"[context_pack] selftest {'FAIL' if fails else 'PASS'} ({len(fails)} 실패 · {ran[0]}건 돎, 최소 {MIN_CHECKS})")
    return 1 if fails else 0


# ---------------------------------------------------------------- 명령행
def _parser():
    """명령행 파서 → (최상위 파서, {하위 명령: 파서}). 도움말 시험이 같은 파서를 본다."""
    ap = argparse.ArgumentParser(prog="context_pack", description="워커·검증자 입력 pack 과 spec 을 만든다")
    ap.add_argument("--selftest", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    subs = {}
    p = subs["pack"] = sub.add_parser(
        "pack", help="역할별 입력 pack(JSON)을 만든다", formatter_class=argparse.RawDescriptionHelpFormatter,
        description="역할별 입력 pack 을 회차 폴더(--out)와 묶음 워크트리의 build/qa-batch/pack-<stage>.json 에 같은 바이트로 쓴다.\n"
                    + VERIFY_NOT_WIRED)
    p.add_argument("--stage", required=True, choices=STAGES)
    p.add_argument("--batch", required=True)
    p.add_argument("--round-dir", required=True)
    p.add_argument("--ledger", required=True)
    p.add_argument("--plan", required=True)
    p.add_argument("--case", action="append", default=[])
    p.add_argument("--manifest")
    p.add_argument("--worktree")
    p.add_argument("--base-sha")
    p.add_argument("--prescan")
    p.add_argument("--diagnosis-result")
    p.add_argument("--override", action="append", default=[])
    p.add_argument("--now")
    p.add_argument("--out", required=True)
    p.add_argument("--replace-copy", action="store_true",
                   help="워커 사본 자리에 다른 pack 이 있으면 바꾼다(그 워커가 사본을 읽는 중이 아닐 때만)")
    p.add_argument("--same-tree", action="store_true",
                   help="한 건 루프 단계 담당용 — 원장 트리를 그대로 담당의 워크트리로 쓴다(stage_lead.py prepare 가 준다)")
    p = subs["spec"] = sub.add_parser("spec", help="Orca worker spec(머리 다섯 줄 + pack + 결과 경로)을 만든다")
    p.add_argument("--stage", required=True, choices=STAGES)
    p.add_argument("--batch", required=True)
    p.add_argument("--pack", required=True)
    p.add_argument("--worktree", required=True)
    p.add_argument("--cases", required=True)
    p.add_argument("--device", required=True)
    p.add_argument("--out", required=True)
    p = subs["check"] = sub.add_parser("check", help="pack 의 지문·꼴·검증자 pack 오염을 본다")
    p.add_argument("--pack", required=True)
    return ap, subs


def main(argv=None):
    ap = _parser()[0]
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.cmd:
        ap.error("하위 명령이 필요하다(자기검증은 --selftest)")
    if a.cmd == "spec" and a.stage not in SPEC_STAGES:
        eprint("⛔ [context_pack] verify 검증자는 Orca worker 가 아니라 인프로세스 runtime-qa-verifier 다 — spec 대신 "
               "pack 만 만들고 지시서는 qa-defect-verify §2 본보기를 쓴다")
        return 2
    try:
        return {"pack": cmd_pack, "spec": cmd_spec, "check": cmd_check}[a.cmd](a)
    except Refuse as exc:
        eprint(f"⛔ [context_pack] {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
