#!/usr/bin/env python3
"""worker_result — 묶음 담당(Orca worker)이 남긴 결과 JSON 을 검사하고, 통과하면 회차 폴더에 사본을 남긴다.

왜 있나. 1·3단계 워커의 결과는 자유 글이었다. 오케스트레이터가 그 글(과 transcript)을 읽고 원인 파일:라인,
책임 층, 차단질문, 커밋 sha, 회귀 테스트 경로를 손으로 원장에 옮겼다. 글을 읽는 데 토큰이 들고, 옮기다 틀려도
잡을 자리가 없었다. 그래서 워커는 `<워크트리>/build/qa-batch/result-<stage>.json` 에 정해진 꼴(스키마 v1,
`../schemas/worker-result.v1.json`)로 쓰고, 이 스크립트가 그 내용이 **실제와 맞는지** 기계로 본다 — 적힌
파일이 워크트리 안에 실재하나, 줄 번호가 파일 안인가, 커밋이 base 의 후손이고 HEAD 의 조상인가, 선언한 바뀐
파일이 실제 diff 와 같은가, 해시가 맞나, ⛔ 태그 규칙(Decision preflight)을 지켰나. 통과한 것만 원장에 옮긴다.

  사용:
    worker_result.py validate --result <경로> --worktree <워크트리> --stage diagnose|fix
                              [--pack <pack.json>] [--base-sha <sha>] [--out <폴더>] [--json]
    worker_result.py example  --stage diagnose|fix      # 빈칸 본보기(자리표시자 그대로면 validate 가 거부한다)
    worker_result.py --selftest

  exit: 0 통과 · 1 거부(결과가 계약과 다르거나 실제와 안 맞는다 — 결과 파일이 없거나 JSON 이 아닌 것도) · 2 사용법
  --out: 통과하면 그 폴더에 `result-<stage>-<묶음>.json`(원본 바이트 그대로)과 `.sha256` 을 남긴다. 같은 이름에
         다른 내용이 이미 있으면 덮지 않고 `-2`, `-3` … 을 붙인다. 마지막 stdout 줄이 사본 경로다.
  ⚠️ 이 스크립트는 원장(`qa_case.py`)을 부르지도 쓰지도 않는다. 원장 쓰기는 오케스트레이터 단독이다.
"""
from __future__ import annotations

import argparse
import ast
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
DEFAULT_ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
SCHEMA_PATH = os.path.join(HERE, "..", "schemas", "worker-result.v1.json")
QA_CASE_PATH = os.path.join(HERE, "..", "..", "qa-defect-loop", "scripts", "qa_case.py")
LEDGER_REL = "docs/renew-guide/qa-cases/cases.json"
PACK_KIND = "qa-batch-context-pack"

SCHEMA_VERSION = 1
STAGES = ("diagnose", "fix")
STATUSES = ("ok", "blocked", "failed")
NEXT_ACTIONS = {"diagnose": ("await_decision", "ready_for_fix", "needs_replan", "human"),
                "fix": ("ready_for_gate", "await_decision", "needs_replan", "human")}
TAGS = ("EXTERNAL", "POLICY", "RESOLVED")
VERIFIED = ("reversed-repro", "hypothesis")
# qa_case.py 의 CAUSE_LAYERS 와 같아야 한다(자기검증이 그 파일과 대조한다).
CAUSE_LAYERS = ("ui", "cubit", "domain", "repository", "provider", "model", "core",
                "design_system", "app", "asset", "platform", "build", "server")
CHANGE_KINDS = ("A", "M", "D")
COLORS = ("green", "red")
MUTATION_EXPECTED = {"equivalent_refactor": "green", "defect_in_refactor": "red", "target_deleted": "red"}
ORACLES = ("test", "device")
CONFIDENCE = ("high", "low")

TOP_REQUIRED = ("schema_version", "stage", "status", "batch", "worktree", "base_sha", "head_sha", "case_ids", "cases",
                "blocking_decisions", "new_case_candidates", "prescan_corrections", "rcm_test_paths", "next_action", "logs")
TOP_OPTIONAL = ("run_id", "dispatch_id", "notes")
DIAG_CASE_REQUIRED = ("case_id", "root_cause", "affected_files", "cause_layer", "layer_evidence", "proposed_changes",
                      "regression_plan", "other_screens_impact", "capture_refs", "card_path")
FIX_CASE_REQUIRED = ("case_id", "changed_files", "test_files", "red_check", "green_check", "mutation_checks",
                     "commit_sha", "leftover")
CASE_OPTIONAL = ("notes",)
DECISION_KEYS = ("case_id", "id", "tag", "question", "default", "evidence_ref", "blocking")
PRESCAN_KEYS = ("case_id", "files", "oracle", "oracle_why", "confidence")
PRESCAN_REQUIRED = ("case_id", "oracle", "confidence")
FILE_REF_KEYS = ("kind", "path", "sha256", "src", "note")
LOG_KEYS = ("kind", "path", "sha256")
CHECK_RUN_KEYS = ("cmd", "exit_code", "log_path")
MUTATION_KEYS = ("expected", "observed", "log_path")

_SHA40 = re.compile(r"^[0-9a-f]{40}$")
_SHA64 = re.compile(r"^[0-9a-f]{64}$")
_PLACEHOLDER = re.compile(r"<[^<>\n]{1,40}>")
_FILE_LINE = re.compile(r"((?:[\w.@+-]+/)*[\w.@+-]+\.[A-Za-z0-9]+):(\d+)(?:-(\d+))?")
_GIT_STRIP = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
              "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_PREFIX")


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
    """정렬된 키 · 공백 없는 구분자 · ensure_ascii=False 로 직렬화한 UTF-8 바이트의 sha256(context_pack 과 같은 규칙)."""
    o = {k: v for k, v in obj.items() if k not in drop}
    return sha256_bytes(json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def git(wt, *args):
    env = {k: v for k, v in os.environ.items() if k not in _GIT_STRIP}
    try:
        p = subprocess.run(["git", "-C", wt, *args], capture_output=True, text=True, env=env, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        return 99, "", str(exc)
    return p.returncode, p.stdout, p.stderr


# ---------------------------------------------------------------- 스키마 문서 대조(드리프트 잠금)
def schema_doc_problems(doc):
    """schemas/worker-result.v1.json 의 칸·허용 값이 이 코드의 상수와 같은가. 문서와 검사가 갈리면 워커는 문서대로
    쓰고 검사는 다른 것을 요구한다."""
    probs = []

    def eq(where, got, want):
        if set(got or []) != set(want):
            probs.append(f"스키마 문서 {where} = {sorted(map(str, got or []))} 인데 코드는 {sorted(map(str, want))}")
    try:
        d = doc["$defs"]
        eq("required", doc["required"], TOP_REQUIRED)
        eq("properties", doc["properties"].keys(), TOP_REQUIRED + TOP_OPTIONAL)
        eq("stage.enum", doc["properties"]["stage"]["enum"], STAGES)
        eq("status.enum", doc["properties"]["status"]["enum"], STATUSES)
        eq("next_action.enum", doc["properties"]["next_action"]["enum"], set(NEXT_ACTIONS["diagnose"]) | set(NEXT_ACTIONS["fix"]))
        eq("decision.required", d["decision"]["required"], DECISION_KEYS)
        eq("decision.properties", d["decision"]["properties"].keys(), DECISION_KEYS)
        eq("decision.tag.enum", d["decision"]["properties"]["tag"]["enum"], TAGS)
        eq("prescan_correction.required", d["prescan_correction"]["required"], PRESCAN_REQUIRED)
        eq("prescan_correction.properties", d["prescan_correction"]["properties"].keys(), PRESCAN_KEYS)
        eq("prescan_correction.oracle.enum", d["prescan_correction"]["properties"]["oracle"]["enum"], ORACLES)
        eq("prescan_correction.confidence.enum", d["prescan_correction"]["properties"]["confidence"]["enum"], CONFIDENCE)
        eq("log.properties", d["log"]["properties"].keys(), LOG_KEYS)
        eq("file_ref.properties", d["file_ref"]["properties"].keys(), FILE_REF_KEYS)
        eq("check_run.properties", d["check_run"]["properties"].keys(), CHECK_RUN_KEYS)
        eq("mutation.properties", d["mutation"]["properties"].keys(), MUTATION_KEYS)
        eq("mutation.expected.enum", d["mutation"]["properties"]["expected"]["enum"], COLORS)
        eq("mutation.observed.enum", d["mutation"]["properties"]["observed"]["enum"], COLORS)
        dc, fc = d["diagnose_case"], d["fix_case"]
        eq("diagnose_case.required", dc["required"], DIAG_CASE_REQUIRED)
        eq("diagnose_case.properties", dc["properties"].keys(), DIAG_CASE_REQUIRED + CASE_OPTIONAL)
        eq("diagnose_case.cause_layer.enum", [x for x in dc["properties"]["cause_layer"]["enum"] if x is not None],
           CAUSE_LAYERS)
        eq("diagnose_case.root_cause.verified.enum", dc["properties"]["root_cause"]["properties"]["verified"]["enum"],
           VERIFIED)
        eq("fix_case.required", fc["required"], FIX_CASE_REQUIRED)
        eq("fix_case.properties", fc["properties"].keys(), FIX_CASE_REQUIRED + CASE_OPTIONAL)
        eq("fix_case.changed_files.change.enum", fc["properties"]["changed_files"]["items"]["properties"]["change"]["enum"],
           CHANGE_KINDS)
        eq("fix_case.mutation_checks.properties", fc["properties"]["mutation_checks"]["properties"].keys(),
           MUTATION_EXPECTED.keys())
    except (KeyError, TypeError, AttributeError) as exc:
        probs.append(f"스키마 문서 꼴을 못 읽었다(칸 {exc}) — worker-result.v1.json 과 이 코드를 같이 고친다")
    return probs


# ---------------------------------------------------------------- 판정 도구
class _Ctx:
    def __init__(self, wt, stage):
        self.wt, self.stage, self.probs = wt, stage, []

    def add(self, where, msg):
        self.probs.append(f"{where}: {msg}" if where else msg)


def _str(v, empty_ok=False):
    return isinstance(v, str) and (empty_ok or bool(v.strip()))


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _keys(ctx, where, obj, required, optional=()):
    """닫힌 꼴 — 필수 칸이 다 있고 모르는 칸이 없나. 객체가 아니면 False."""
    if not isinstance(obj, dict):
        ctx.add(where, "객체여야 한다")
        return False
    for k in required:
        if k not in obj:
            ctx.add(where, f"필수 칸 {k} 가 없다")
    extra = sorted(set(obj) - set(required) - set(optional))
    if extra:
        ctx.add(where, f"모르는 칸 {extra} — 스키마 v1 에 없는 칸이다(오타면 고치고, 새 칸이면 스키마와 이 검사를 같이 고친다)")
    return True


def _resolve(ctx, where, p, must_exist=True):
    """워크트리 안의 경로인가 → (워크트리 기준 상대경로, 실제 경로) 또는 None. 링크를 풀어 밖을 가리키면 거부한다."""
    if not _str(p):
        ctx.add(where, "경로가 비었다 — 워크트리 기준 상대경로를 적는다")
        return None
    if _PLACEHOLDER.search(p):
        ctx.add(where, f"자리표시자가 남았다: {p}")
        return None
    full = p if os.path.isabs(p) else os.path.join(ctx.wt, p)
    real = os.path.realpath(full)
    if real != ctx.wt and not real.startswith(ctx.wt + os.sep):
        ctx.add(where, f"워크트리 밖을 가리킨다: {p} — 이 워크트리 안의 경로만 적는다")
        return None
    if must_exist and not os.path.exists(real):
        ctx.add(where, f"없는 파일이다: {p}")
        return None
    rel = os.path.relpath(real, ctx.wt) if os.path.isabs(p) else os.path.normpath(p)
    return rel.replace(os.sep, "/"), real


def _line_count(path):
    with open(path, "rb") as fh:
        data = fh.read()
    if not data:
        return 0
    return data.count(b"\n") + (0 if data.endswith(b"\n") else 1)


def _check_refs(ctx, where, text, need_one):
    """글 안의 `파일:라인`(또는 `파일:시작-끝`) 근거가 전부 워크트리 안에 실재하고 줄이 파일 안인가."""
    refs = list(_FILE_LINE.finditer(text or ""))
    if need_one and not refs:
        ctx.add(where, "파일:라인 근거가 없다 — `lib/…/x.dart:12` 꼴로 적는다")
    for m in refs:
        r = _resolve(ctx, where, m.group(1))
        if not r:
            continue
        if not os.path.isfile(r[1]):
            ctx.add(where, f"{m.group(1)} 는 파일이 아니다")
            continue
        n, lo = _line_count(r[1]), int(m.group(2))
        hi = int(m.group(3)) if m.group(3) else lo
        if lo < 1 or hi < lo or hi > n:
            ctx.add(where, f"{m.group(0)} 의 줄이 파일 줄 수({n})를 벗어난다 — 실제 줄 번호로 고친다")


def check_dart_regression_tag(code: str) -> tuple[bool, str]:
    """Dart 테스트 파일 최상단(첫 번째 최상위 '{' 이전)에 파일 단위 @Tags(['regression']) 선언이 있는지 검사한다.

    판정 규칙:
    - 통과: 공백/줄바꿈/따옴표 형태 유효한 파일 단위 태그
      (예: @Tags(['regression']), @Tags(["regression"]), 줄바꿈이 들어간 목록, @Tags(['foo', 'regression']))
    - 거부: 태그 없음, 개별 test(..., tags:)에만 태그, 주석(//, /* */) 안의 태그, 문자열 리터럴 안의 태그 모양,
           함수 본문 안의 태그, 태그에 regression 누락.
    문자열은 자리표시로 바꾼 헤더에서 @Tags 를 찾고, 그 목록 안의 자리표시만 원래 문자열로 되돌려 본다.
    그래서 문자열 안에 적힌 «@Tags([...])» 글자는 헤더에서 사라져 태그로 읽히지 않는다(2026-10-20 Claude 검토).
    """
    pattern = re.compile(
        r'(?P<comment_ml>/\*[\s\S]*?\*/)'
        r'|(?P<comment_sl>//[^\r\n]*)'
        r'|(?P<str_multi>r?("""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'))'
        r'|(?P<str_single>r?("(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'))'
        r'|(?P<brace>\{)'
    )

    header_parts = []
    strings = []
    last_idx = 0
    hit_brace = False

    for m in pattern.finditer(code):
        header_parts.append(code[last_idx:m.start()])
        last_idx = m.end()

        if m.group('comment_ml') or m.group('comment_sl'):
            header_parts.append('\n' * m.group(0).count('\n'))
        elif m.group('str_multi') or m.group('str_single'):
            strings.append(m.group(0))
            header_parts.append(f"\x00{len(strings) - 1}\x00")
        elif m.group('brace'):
            hit_brace = True
            break

    if not hit_brace:
        header_parts.append(code[last_idx:])

    header = ''.join(header_parts)

    m_tags = re.search(r'@Tags\s*\(\s*\[([^\]]*)\]\s*\)', header)
    if not m_tags:
        return False, "파일 최상단에 @Tags(['regression']) 선언이 없다 (첫 번째 '{' 이전 선언 필요)"

    values = [strings[int(i)] for i in re.findall(r'\x00(\d+)\x00', m_tags.group(1))]
    if not any(re.fullmatch(r"""r?('''|\"\"\"|'|")regression\1""", v) for v in values):
        shown = re.sub(r'\x00(\d+)\x00', lambda x: strings[int(x.group(1))], m_tags.group(0))
        return False, f"@Tags 목록에 'regression' 태그가 없다: {shown}"

    return True, ""


def _check_regression_tag_in_file(ctx, where, path):
    if not os.path.isfile(path):
        ctx.add(where, f"{path} 는 파일이 아니다")
        return
    try:
        with open(path, "r", encoding="utf-8") as fh:
            code = fh.read()
    except OSError as err:
        ctx.add(where, f"파일을 읽을 수 없다: {err}")
        return
    ok, reason = check_dart_regression_tag(code)
    if not ok:
        ctx.add(where, f"회귀 테스트 태그 위반: {reason}")


def _commit_exists(wt, sha):
    return git(wt, "cat-file", "-e", f"{sha}^{{commit}}")[0] == 0


def _is_ancestor(wt, a, b):
    return git(wt, "merge-base", "--is-ancestor", a, b)[0] == 0


def _diff(wt, a, b):
    """{경로: A|M|D} — 이름 바꾸기는 지우기+더하기로 본다."""
    rc, out, _ = git(wt, "diff", "--name-status", "--no-renames", "-z", a, b)
    if rc != 0:
        return None
    parts, res = out.split("\0"), {}
    for i in range(0, len(parts) - 1, 2):
        if parts[i]:
            res[parts[i + 1]] = parts[i][0]
    return res


def _dirty_paths(wt):
    rc, out, _ = git(wt, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    if rc != 0:
        return None
    parts, paths, i = out.split("\0"), [], 0
    while i < len(parts):
        ent = parts[i]
        if ent:
            paths.append(ent[3:])
            if "R" in ent[:2] or "C" in ent[:2]:
                i += 1
                if i < len(parts) and parts[i]:
                    paths.append(parts[i])
        i += 1
    return paths


# ---------------------------------------------------------------- 판정 — 케이스·⛔·목록
def _file_ref(ctx, where, ref):
    if not _keys(ctx, where, ref, ("kind", "path", "sha256"), ("src", "note")):
        return
    if not _str(ref.get("kind")):
        ctx.add(f"{where}.kind", "증거 종류(capture·control_capture·annotated 등)를 적는다")
    r = _resolve(ctx, f"{where}.path", ref.get("path"))
    sha = ref.get("sha256")
    if not (isinstance(sha, str) and _SHA64.match(sha)):
        ctx.add(f"{where}.sha256", "64자 16진수 sha256 이다")
    elif r and os.path.isfile(r[1]):
        got = sha256_file(r[1])
        if got != sha:
            ctx.add(f"{where}.sha256", f"파일 해시({got[:12]}…)와 다르다 — 적은 뒤 파일이 바뀌었거나 잘못 적었다")
    if ref.get("kind") == "annotated" and not _str(ref.get("src")):
        ctx.add(f"{where}.src", "annotated 는 표시를 얹은 원본 캡처(src)가 필요하다(원장 I-8)")
    elif "src" in ref:
        _resolve(ctx, f"{where}.src", ref.get("src"))
    if "note" in ref and not isinstance(ref["note"], str):
        ctx.add(f"{where}.note", "문자열이다")


def _diag_case(ctx, where, c, status):
    if not _keys(ctx, where, c, DIAG_CASE_REQUIRED, CASE_OPTIONAL):
        return
    cid, ok = c.get("case_id"), status == "ok"
    layer = c.get("cause_layer")
    if (layer is None and ok) or (layer is not None and layer not in CAUSE_LAYERS):
        ctx.add(f"{where}.cause_layer", f"{'·'.join(CAUSE_LAYERS)} 가운데 하나다(서버 탓이면 server): {layer!r}")
    server = layer == "server"
    rc = c.get("root_cause")
    if rc is None:
        if ok:
            ctx.add(f"{where}.root_cause", "ok 인데 원인이 없다")
    elif _keys(ctx, f"{where}.root_cause", rc, ("summary", "verified", "verification_note")):
        if not _str(rc.get("summary")):
            ctx.add(f"{where}.root_cause.summary", "원인 한 줄이 비었다")
        if rc.get("verified") not in VERIFIED:
            ctx.add(f"{where}.root_cause.verified", f"{'·'.join(VERIFIED)} 가운데 하나다: {rc.get('verified')!r}")
        if not isinstance(rc.get("verification_note"), str):
            ctx.add(f"{where}.root_cause.verification_note", "문자열이다")
        elif rc.get("verified") == "reversed-repro" and not _str(rc.get("verification_note")):
            ctx.add(f"{where}.root_cause.verification_note", "뒤집기로 실증했다면 무엇을 뒤집어 무엇이 재현됐는지 적는다")
    af = c.get("affected_files")
    if not isinstance(af, list):
        ctx.add(f"{where}.affected_files", "배열이다")
    else:
        if not af and ok and not server:
            ctx.add(f"{where}.affected_files", "서버 탓이 아닌데 원인 파일:라인이 없다")
        for j, f in enumerate(af):
            fw = f"{where}.affected_files[{j}]"
            if not _keys(ctx, fw, f, ("path", "line_start", "line_end")):
                continue
            r = _resolve(ctx, f"{fw}.path", f.get("path"))
            ls, le = f.get("line_start"), f.get("line_end")
            if not (_int(ls) and _int(le)):
                ctx.add(fw, "line_start·line_end 는 정수다")
                continue
            if ls < 1 or ls > le:
                ctx.add(fw, f"line_start({ls})는 1 이상이고 line_end({le}) 이하다")
                continue
            if r and not os.path.isfile(r[1]):
                ctx.add(f"{fw}.path", "파일이 아니다(디렉토리)")
            elif r and le > _line_count(r[1]):
                ctx.add(f"{fw}.line_end", f"{le} 가 파일 줄 수({_line_count(r[1])})보다 크다 — 실제 줄 번호로 고친다")
    ev = c.get("layer_evidence")
    if ev is not None and not isinstance(ev, str):
        ctx.add(f"{where}.layer_evidence", "문자열이거나 null 이다")
    elif ok and not server:
        if not _str(ev):
            ctx.add(f"{where}.layer_evidence", "그 층을 고른 근거 파일:라인을 적는다")
        else:
            _check_refs(ctx, f"{where}.layer_evidence", ev, need_one=True)
    elif _str(ev):
        _check_refs(ctx, f"{where}.layer_evidence", ev, need_one=False)
    pc = c.get("proposed_changes")
    if not isinstance(pc, list):
        ctx.add(f"{where}.proposed_changes", "배열이다")
    else:
        if not pc and ok and not server:
            ctx.add(f"{where}.proposed_changes", "서버 탓이 아닌데 수정 계획이 없다")
        for j, p in enumerate(pc):
            pw = f"{where}.proposed_changes[{j}]"
            if _keys(ctx, pw, p, ("path", "change")):
                _resolve(ctx, f"{pw}.path", p.get("path"), must_exist=False)
                if not _str(p.get("change")):
                    ctx.add(f"{pw}.change", "무엇을 어떻게 바꾸는지 적는다")
    rp = c.get("regression_plan")
    if rp is None:
        if ok and not server:
            ctx.add(f"{where}.regression_plan", "서버 탓이 아닌데 회귀 테스트 계획이 없다")
    elif _keys(ctx, f"{where}.regression_plan", rp, ("test_path", "assertion", "red_expected", "fail_open_check")):
        tp = rp.get("test_path")
        if not _str(tp) or not tp.startswith("test/"):
            ctx.add(f"{where}.regression_plan.test_path", f"회귀 테스트는 test/ 아래다: {tp!r}")
        else:
            _resolve(ctx, f"{where}.regression_plan.test_path", tp, must_exist=False)
        for k in ("assertion", "red_expected", "fail_open_check"):
            if not _str(rp.get(k)):
                ctx.add(f"{where}.regression_plan.{k}", "비었다")
    osi = c.get("other_screens_impact")
    if osi is None:
        if ok:
            ctx.add(f"{where}.other_screens_impact", "ok 인데 다른 화면 영향(없으면 none true 와 그 근거)이 없다")
    elif _keys(ctx, f"{where}.other_screens_impact", osi, ("none", "evidence")):
        if not isinstance(osi.get("none"), bool):
            ctx.add(f"{where}.other_screens_impact.none", "true·false 다")
        if not _str(osi.get("evidence")):
            ctx.add(f"{where}.other_screens_impact.evidence", "근거(grep 결과 등)가 비었다")
    caps = c.get("capture_refs")
    if not isinstance(caps, list):
        ctx.add(f"{where}.capture_refs", "배열이다(못 찍었으면 빈 배열)")
    else:
        for j, ref in enumerate(caps):
            _file_ref(ctx, f"{where}.capture_refs[{j}]", ref)
    card = c.get("card_path")
    r = _resolve(ctx, f"{where}.card_path", card)
    if r and _str(cid) and not r[0].startswith(f"docs/renew-guide/qa-cases/{cid}/"):
        ctx.add(f"{where}.card_path", f"진단 카드는 케이스 폴더 docs/renew-guide/qa-cases/{cid}/ 안이다: {card}")


def _fix_case(ctx, where, c, status, log_paths):
    if not _keys(ctx, where, c, FIX_CASE_REQUIRED, CASE_OPTIONAL):
        return
    ok = status == "ok"
    cf = c.get("changed_files")
    if not isinstance(cf, list):
        ctx.add(f"{where}.changed_files", "배열이다")
    else:
        if ok and not cf:
            ctx.add(f"{where}.changed_files", "ok 인데 바뀐 파일이 없다")
        for j, f in enumerate(cf):
            fw = f"{where}.changed_files[{j}]"
            if not _keys(ctx, fw, f, ("path", "change")):
                continue
            if f.get("change") not in CHANGE_KINDS:
                ctx.add(f"{fw}.change", f"{'·'.join(CHANGE_KINDS)} 가운데 하나다: {f.get('change')!r}")
            _resolve(ctx, f"{fw}.path", f.get("path"), must_exist=f.get("change") != "D")
    tf = c.get("test_files")
    if not isinstance(tf, list):
        ctx.add(f"{where}.test_files", "배열이다")
    else:
        if ok and not tf:
            ctx.add(f"{where}.test_files", "ok 인데 회귀 테스트 파일이 없다")
        for j, t in enumerate(tf):
            if not _str(t) or not t.startswith("test/"):
                ctx.add(f"{where}.test_files[{j}]", f"회귀 테스트는 test/ 아래다: {t!r}")
            else:
                r = _resolve(ctx, f"{where}.test_files[{j}]", t)
                if r:
                    _check_regression_tag_in_file(ctx, f"{where}.test_files[{j}]", r[1])

    def logref(w, p):
        r = _resolve(ctx, w, p)
        if r and r[0] not in log_paths:
            ctx.add(w, f"{r[0]} 가 logs 에 없다 — logs[] 에 {{kind, path, sha256}} 로 적는다")
    for key in ("red_check", "green_check"):
        v = c.get(key)
        if v is None:
            if ok:
                ctx.add(f"{where}.{key}", "ok 인데 비었다")
            continue
        if not _keys(ctx, f"{where}.{key}", v, CHECK_RUN_KEYS):
            continue
        if not _str(v.get("cmd")):
            ctx.add(f"{where}.{key}.cmd", "돌린 명령을 적는다")
        code = v.get("exit_code")
        if not _int(code):
            ctx.add(f"{where}.{key}.exit_code", "정수다")
        elif ok and key == "red_check" and code == 0:
            ctx.add(f"{where}.{key}", "수정 전 빨강이어야 하는데 종료코드가 0 이다 — RED 를 못 본 테스트는 이 결함을 안 잡는다")
        elif ok and key == "green_check" and code != 0:
            ctx.add(f"{where}.{key}", f"수정 뒤 초록(0)이어야 하는데 {code} 다 — status ok 와 모순이다")
        logref(f"{where}.{key}.log_path", v.get("log_path"))
    mc = c.get("mutation_checks")
    if mc is None:
        if ok:
            ctx.add(f"{where}.mutation_checks", "ok 인데 fail-open 반증(변이 셋)이 없다")
    elif _keys(ctx, f"{where}.mutation_checks", mc, tuple(MUTATION_EXPECTED)):
        for k, want in MUTATION_EXPECTED.items():
            m = mc.get(k)
            mw = f"{where}.mutation_checks.{k}"
            if not _keys(ctx, mw, m, MUTATION_KEYS):
                continue
            exp, obs = m.get("expected"), m.get("observed")
            if exp not in COLORS or obs not in COLORS:
                ctx.add(mw, f"expected·observed 는 {'·'.join(COLORS)} 다")
                continue
            if exp != want:
                ctx.add(mw, f"expected 는 {want} 다(고정 계약 — 동치 리팩터 green · 그 리팩터에 넣은 결함 red · 대상 삭제 red)")
            if ok and obs != want:
                ctx.add(mw, f"{obs} 였다 — {want} 여야 한다(이 검사는 fail-open 이거나 구현 세부를 잠갔다)")
            logref(f"{mw}.log_path", m.get("log_path"))
    cs = c.get("commit_sha")
    if cs is not None and not (isinstance(cs, str) and _SHA40.match(cs)):
        ctx.add(f"{where}.commit_sha", f"40자 16진수 커밋 sha 이거나 null 이다: {cs!r}")
    lo = c.get("leftover")
    if not isinstance(lo, list) or not all(isinstance(x, str) for x in lo):
        ctx.add(f"{where}.leftover", "문자열 배열이다(없으면 빈 배열)")


def _decisions(ctx, ds, case_set):
    if not isinstance(ds, list):
        ctx.add("blocking_decisions", "배열이다(없으면 빈 배열)")
        return 0
    seen, blocking = set(), 0
    for i, d in enumerate(ds):
        w = f"blocking_decisions[{i}]"
        if not _keys(ctx, w, d, DECISION_KEYS):
            continue
        cid, tag, bl = d.get("case_id"), d.get("tag"), d.get("blocking")
        if cid not in case_set:
            ctx.add(f"{w}.case_id", f"배정받지 않은 케이스다: {cid!r}")
        if not _str(d.get("id")):
            ctx.add(f"{w}.id", "비었다")
        elif (cid, d["id"]) in seen:
            ctx.add(f"{w}.id", f"같은 케이스에 같은 id {d['id']!r} 가 두 번 있다")
        seen.add((cid, d.get("id")))
        if not _str(d.get("question")):
            ctx.add(f"{w}.question", "질문이 비었다")
        if tag not in TAGS:
            ctx.add(f"{w}.tag", f"{'·'.join(TAGS)} 가운데 하나다(AGENTS.md Decision preflight): {tag!r}")
        if not isinstance(bl, bool):
            ctx.add(f"{w}.blocking", "true·false 로 적는다(EXTERNAL 은 차단인지 비차단인지 밝힌다)")
        for k in ("default", "evidence_ref"):
            if d.get(k) is not None and not isinstance(d[k], str):
                ctx.add(f"{w}.{k}", "문자열이거나 null 이다")
        if tag == "POLICY":
            if not _str(d.get("default")):
                ctx.add(f"{w}.default", "POLICY 는 기본값(추천)을 함께 적는다")
            if bl is False:
                ctx.add(f"{w}.blocking", "POLICY 는 사람 답 전까지 막는다(무응답은 승인이 아니다)")
        if tag == "RESOLVED":
            if not _str(d.get("evidence_ref")):
                ctx.add(f"{w}.evidence_ref", "RESOLVED 는 이미 답이 있는 자리 파일:라인을 적는다")
            else:
                _check_refs(ctx, f"{w}.evidence_ref", d["evidence_ref"], need_one=True)
            if bl is True:
                ctx.add(f"{w}.blocking", "RESOLVED 는 답이 이미 있어 막지 않는다 — 질문으로 올리지 않는다")
        if bl is True and tag in ("POLICY", "EXTERNAL"):
            blocking += 1
    return blocking


def _git_checks(ctx, stage, status, shas, cases, case_set):
    wt = ctx.wt
    rc, out, _ = git(wt, "rev-parse", "HEAD")
    head = out.strip() if rc == 0 else None
    base, hs = shas.get("base_sha"), shas.get("head_sha")
    if base and not _commit_exists(wt, base):
        ctx.add("base_sha", f"이 저장소에 없는 커밋이다: {base}")
        base = None
    if hs and head and hs != head:
        ctx.add("head_sha", f"{hs[:12]} 가 지금 HEAD {head[:12]} 와 다르다 — 끝낼 때의 HEAD 를 적는다")
    if base and head and not _is_ancestor(wt, base, head):
        ctx.add("base_sha", f"base {base[:12]} 가 HEAD 의 조상이 아니다 — pack 의 base_sha 를 그대로 적는다")
        base = None
    dirty = _dirty_paths(wt)
    if dirty is None:
        ctx.add("", "git status 를 못 읽었다")
        dirty = []
    allowed = tuple(f"docs/renew-guide/qa-cases/{c}/" for c in sorted(case_set)) + \
        tuple(f"docs/designs/handoff/qa-cases/{c}/" for c in sorted(case_set))
    if LEDGER_REL in dirty:
        ctx.add("", f"원장({LEDGER_REL})이 워크트리에서 바뀌어 있다 — 원장은 오케스트레이터만 쓴다. 되돌린다")
    outside = [p for p in dirty if p != LEDGER_REL and not p.startswith(allowed)]
    if stage == "diagnose":
        if base and head and head != base:
            ctx.add("head_sha", "진단인데 HEAD 가 base 와 다르다(커밋했다) — 1단계는 코드를 고치지 않는다")
        if outside:
            ctx.add("", f"진단인데 진단 폴더 밖이 바뀌어 있다: {outside[:8]} — 1단계는 코드를 고치지 않는다"
                        "(산출물은 docs/renew-guide/qa-cases/<케이스>/ 와 docs/designs/handoff/qa-cases/<케이스>/ 안)")
        return
    if status == "ok" and outside:
        ctx.add("", f"커밋하지 않은 변경이 남았다: {outside[:8]} — 커밋하거나 되돌린 뒤 끝낸다")
    if not (base and head):
        return
    diff = _diff(wt, base, head)
    if diff is None:
        ctx.add("", "git diff 를 못 읽었다")
        return
    if LEDGER_REL in diff:
        ctx.add("", f"수정 커밋이 원장({LEDGER_REL})을 고쳤다 — 원장은 오케스트레이터만 쓴다")
    if status == "ok" and not diff:
        ctx.add("", "수정 ok 인데 base..HEAD 에 커밋이 없다 — 고친 것을 커밋한 뒤 끝낸다")
    declared, files_by_case = {}, {}
    for c in cases:
        if not isinstance(c, dict):
            continue
        mine = set()
        for f in c.get("changed_files") or []:
            if isinstance(f, dict) and _str(f.get("path")):
                p = os.path.normpath(f["path"]).replace(os.sep, "/")
                declared[p] = f.get("change")
                mine.add(p)
        for t in c.get("test_files") or []:
            if _str(t):
                mine.add(os.path.normpath(t).replace(os.sep, "/"))
        files_by_case[c.get("case_id")] = mine
    every = set().union(*files_by_case.values()) if files_by_case else set()
    undeclared = sorted(set(diff) - every)
    if undeclared:
        ctx.add("", f"diff(base..HEAD)에 있는데 선언하지 않은 파일: {undeclared[:8]} — changed_files 에 적는다")
    phantom = sorted(every - set(diff))
    if phantom:
        ctx.add("", f"선언했는데 diff 에 없다(base..HEAD): {phantom[:8]}")
    for p, kind in sorted(declared.items()):
        if p in diff and kind in CHANGE_KINDS and diff[p] != kind:
            ctx.add(f"changed_files {p}", f"바뀐 종류를 {kind} 로 적었는데 diff 는 {diff[p]} 다")
    for i, c in enumerate(cases):
        if not isinstance(c, dict):
            continue
        cs, cid = c.get("commit_sha"), c.get("case_id")
        w = f"cases[{i}].commit_sha"
        if cs is None:
            if status == "ok":
                ctx.add(w, "ok 인데 이 케이스의 수정 커밋이 없다")
            continue
        if not (isinstance(cs, str) and _SHA40.match(cs)):
            continue
        if not _commit_exists(wt, cs):
            ctx.add(w, f"이 저장소에 없는 커밋이다: {cs}")
        elif cs == base or not _is_ancestor(wt, base, cs):
            ctx.add(w, f"{cs[:12]} 가 base 의 후손이 아니다 — 이 묶음에서 만든 수정 커밋을 적는다")
        elif not _is_ancestor(wt, cs, head):
            ctx.add(w, f"{cs[:12]} 가 HEAD 의 조상이 아니다(곁가지) — 이 브랜치에 든 커밋을 적는다")
        else:
            upto = _diff(wt, base, cs) or {}
            missing = sorted(files_by_case.get(cid, set()) - set(upto))
            if missing:
                ctx.add(w, f"{cid} 의 파일 {missing[:6]} 이 그 커밋({cs[:12]})까지의 diff 에 없다 — 그 케이스의 수정이 든 마지막 커밋을 적는다")


def _pack_checks(ctx, pack, obj, stage, result_path):
    if not isinstance(pack, dict):
        ctx.add("pack", "pack 이 JSON 객체가 아니다")
        return
    if pack.get("kind") != PACK_KIND:
        ctx.add("pack", f"context pack 이 아니다(kind {pack.get('kind')!r})")
    if pack.get("pack_digest") != canonical_digest(pack, ("pack_digest", "generated_at")):
        ctx.add("pack", "pack_digest 가 내용과 다르다 — pack 이 만들어진 뒤 바뀌었다(context_pack.py 로 다시 만든다)")
    if pack.get("stage") != stage:
        ctx.add("pack", f"pack 의 단계 {pack.get('stage')!r} 와 --stage {stage} 가 다르다")
    if pack.get("batch") != obj.get("batch"):
        ctx.add("batch", f"pack 의 묶음 {pack.get('batch')!r} 와 결과의 묶음 {obj.get('batch')!r} 이 다르다")
    pw = pack.get("worktree")
    if not _str(pw) or os.path.realpath(pw) != ctx.wt:
        ctx.add("worktree", f"pack 의 워크트리 {pw!r} 가 --worktree 와 다르다")
    if pack.get("base_sha") != obj.get("base_sha"):
        ctx.add("base_sha", f"pack 의 base_sha {pack.get('base_sha')!r} 를 그대로 적는다")
    if pack.get("run_id") and pack.get("run_id") != obj.get("run_id"):
        ctx.add("run_id", f"pack 의 run_id {pack['run_id']} 를 그대로 적는다: {obj.get('run_id')!r}")
    pids = {c.get("id") for c in (pack.get("cases") or []) if isinstance(c, dict)}
    if pids != set(obj.get("case_ids") or []):
        ctx.add("case_ids", f"pack 의 케이스 {sorted(map(str, pids))} 와 결과의 케이스가 다르다")
    rp = (pack.get("result") or {}).get("path") if isinstance(pack.get("result"), dict) else None
    if result_path and rp and os.path.realpath(rp) != os.path.realpath(result_path):
        ctx.add("pack", f"pack 이 정한 결과 경로 {rp} 와 --result 가 다르다")


# ---------------------------------------------------------------- 판정 — 전체
def validate_obj(obj, wt, stage, pack=None, base_sha=None, result_path=None):
    """결과 객체를 계약과 실제(워크트리·git·파일)에 대조한다 → (문제 목록, 요약)."""
    if not isinstance(obj, dict):
        return ["결과 최상위가 JSON 객체가 아니다"], {}
    ctx = _Ctx(wt, stage)
    _keys(ctx, "", obj, TOP_REQUIRED, TOP_OPTIONAL)
    if obj.get("schema_version") != SCHEMA_VERSION:
        ctx.add("schema_version", f"{SCHEMA_VERSION} 이어야 한다: {obj.get('schema_version')!r}")
    if obj.get("stage") != stage:
        ctx.add("stage", f"결과의 stage {obj.get('stage')!r} 가 --stage {stage} 와 다르다")
    status, na = obj.get("status"), obj.get("next_action")
    if status not in STATUSES:
        ctx.add("status", f"{'·'.join(STATUSES)} 가운데 하나다: {status!r}")
    if na not in NEXT_ACTIONS[stage]:
        ctx.add("next_action", f"{stage} 단계는 {'·'.join(NEXT_ACTIONS[stage])} 가운데 하나다: {na!r}")
    for k, prefix in (("run_id", "run_"), ("dispatch_id", "ctx_")):
        v = obj.get(k)
        if v is not None and not (isinstance(v, str) and re.match("^" + prefix + r"[A-Za-z0-9]+$", v)):
            ctx.add(k, f"{prefix}… 꼴이거나 null 이다: {v!r}")
    batch = obj.get("batch")
    if not _str(batch) or _PLACEHOLDER.search(batch):
        ctx.add("batch", f"묶음 브랜치가 비었거나 자리표시자가 남았다: {batch!r}")
    else:
        rc, out, _ = git(wt, "rev-parse", "--abbrev-ref", "HEAD")
        cur = out.strip() if rc == 0 else None
        if cur != batch:
            ctx.add("batch", f"{batch} 인데 워크트리는 {cur!r} 브랜치에 서 있다")
    w = obj.get("worktree")
    if not _str(w) or _PLACEHOLDER.search(w):
        ctx.add("worktree", f"비었거나 자리표시자가 남았다: {w!r}")
    elif os.path.realpath(w) != wt:
        ctx.add("worktree", f"{w} 가 --worktree {wt} 와 다르다")
    shas = {}
    for k in ("base_sha", "head_sha"):
        v = obj.get(k)
        if isinstance(v, str) and _PLACEHOLDER.search(v):
            ctx.add(k, f"자리표시자가 남았다: {v}")
        elif not (isinstance(v, str) and _SHA40.match(v)):
            ctx.add(k, f"40자 16진수 커밋 sha 다: {v!r}")
        else:
            shas[k] = v
    if base_sha:
        rc, out, _ = git(wt, "rev-parse", "--verify", f"{base_sha}^{{commit}}")
        want = out.strip() if rc == 0 else base_sha
        if shas.get("base_sha") and want != shas["base_sha"]:
            ctx.add("base_sha", f"--base-sha {base_sha} 와 다르다: {shas['base_sha']}")
    ids, cases = obj.get("case_ids"), obj.get("cases")
    if not isinstance(ids, list) or not all(_str(x) for x in ids):
        ctx.add("case_ids", "케이스 id 문자열 배열이다")
        ids = []
    if not isinstance(cases, list):
        ctx.add("cases", "배열이다")
        cases = []
    if not ids or not cases:
        ctx.add("cases", "케이스가 0건이다 — 배정받은 케이스마다 하나씩 적는다")
    for x in ids:
        if _PLACEHOLDER.search(x):
            ctx.add("case_ids", f"자리표시자가 남았다: {x}")
    dup = sorted({x for x in ids if ids.count(x) > 1})
    if dup:
        ctx.add("case_ids", f"같은 케이스가 두 번 나온다: {dup}")
    cids = [c.get("case_id") for c in cases if isinstance(c, dict)]
    dupc = sorted({str(x) for x in cids if cids.count(x) > 1})
    if dupc:
        ctx.add("cases", f"같은 케이스가 두 번 나온다: {dupc}")
    case_set = set(ids)
    if set(cids) != case_set:
        ctx.add("cases", f"케이스 집합이 case_ids 와 다르다 — case_ids {sorted(case_set)} · cases {sorted(map(str, set(cids)))}")
    log_paths = {}
    logs = obj.get("logs")
    if not isinstance(logs, list):
        ctx.add("logs", "배열이다(없으면 빈 배열)")
        logs = []
    for i, entry in enumerate(logs):
        lw = f"logs[{i}]"
        if not _keys(ctx, lw, entry, LOG_KEYS):
            continue
        if not _str(entry.get("kind")):
            ctx.add(f"{lw}.kind", "로그 종류를 적는다")
        r = _resolve(ctx, f"{lw}.path", entry.get("path"))
        sha = entry.get("sha256")
        if not (isinstance(sha, str) and _SHA64.match(sha)):
            ctx.add(f"{lw}.sha256", "64자 16진수 sha256 이다")
        elif r and os.path.isfile(r[1]) and sha256_file(r[1]) != sha:
            ctx.add(f"{lw}.sha256", "파일 해시와 다르다 — 적은 뒤 로그가 바뀌었거나 잘못 적었다")
        if r:
            log_paths[r[0]] = entry
    for i, c in enumerate(cases):
        if stage == "diagnose":
            _diag_case(ctx, f"cases[{i}]", c, status)
        else:
            _fix_case(ctx, f"cases[{i}]", c, status, log_paths)
    blocking = _decisions(ctx, obj.get("blocking_decisions"), case_set)
    for key in ("new_case_candidates", "prescan_corrections", "rcm_test_paths"):
        if not isinstance(obj.get(key), list):
            ctx.add(key, "배열이다(없으면 빈 배열)")
    for i, n in enumerate(obj.get("new_case_candidates") if isinstance(obj.get("new_case_candidates"), list) else []):
        if _keys(ctx, f"new_case_candidates[{i}]", n, ("title", "why")):
            if not (_str(n.get("title")) and _str(n.get("why"))):
                ctx.add(f"new_case_candidates[{i}]", "title·why 가 비었다")
    pcs = obj.get("prescan_corrections") if isinstance(obj.get("prescan_corrections"), list) else []
    for i, p in enumerate(pcs):
        pw = f"prescan_corrections[{i}]"
        if not _keys(ctx, pw, p, PRESCAN_REQUIRED, tuple(k for k in PRESCAN_KEYS if k not in PRESCAN_REQUIRED)):
            continue
        if p.get("case_id") not in case_set:
            ctx.add(f"{pw}.case_id", f"배정받지 않은 케이스다: {p.get('case_id')!r}")
        if p.get("oracle") not in ORACLES:
            ctx.add(f"{pw}.oracle", f"{'·'.join(ORACLES)} 가운데 하나다(애매하면 device): {p.get('oracle')!r}")
        if p.get("confidence") not in CONFIDENCE:
            ctx.add(f"{pw}.confidence", f"{'·'.join(CONFIDENCE)} 가운데 하나다: {p.get('confidence')!r}")
        files = p.get("files")
        if files is not None and not (isinstance(files, list) and all(
                _str(f) and not os.path.isabs(f) and ".." not in f.split("/") for f in files)):
            ctx.add(f"{pw}.files", "레포 기준 상대경로 배열이다(모르면 키를 뺀다 — 빈 배열은 «건드릴 파일 없음»)")
        if "oracle_why" in p and not isinstance(p["oracle_why"], str):
            ctx.add(f"{pw}.oracle_why", "문자열이다")
    for i, t in enumerate(obj.get("rcm_test_paths") if isinstance(obj.get("rcm_test_paths"), list) else []):
        tw = f"rcm_test_paths[{i}]"
        if not _str(t) or not t.startswith("test/"):
            ctx.add(tw, f"rcm 으로 돌릴 경로는 test/ 아래다: {t!r}")
        else:
            _resolve(ctx, tw, t, must_exist=(stage == "fix"))
    if "notes" in obj and not isinstance(obj["notes"], str):
        ctx.add("notes", "문자열이다")
    # 다음 행동과 상태의 모순
    if blocking and na != "await_decision":
        ctx.add("next_action", f"막는 ⛔ 가 {blocking}건 있으니 await_decision 이다: {na!r}")
    if na == "await_decision" and not blocking:
        ctx.add("next_action", "await_decision 인데 막는 ⛔ 가 없다 — 막는 질문을 blocking_decisions 에 적거나 다음 행동을 고친다")
    if na == "needs_replan" and not pcs:
        ctx.add("next_action", "needs_replan 이면 묶음을 다시 짤 근거(prescan_corrections)를 적는다")
    if stage == "fix" and status == "ok" and na != "ready_for_gate":
        ctx.add("next_action", f"수정 ok 면 ready_for_gate 다: {na!r}")
    if status == "blocked" and na != "await_decision":
        ctx.add("next_action", f"blocked 면 await_decision 이다: {na!r}")
    if status == "failed" and na not in ("human", "needs_replan"):
        ctx.add("next_action", f"failed 면 human 이나 needs_replan 이다: {na!r}")
    if not any(p.startswith(("case_ids", "cases:", "cases ")) for p in ctx.probs):
        _git_checks(ctx, stage, status, shas, cases, case_set)
    if pack is not None:
        _pack_checks(ctx, pack, obj, stage, result_path)
    return ctx.probs, _summary(obj, stage)


def _summary(obj, stage):
    s = {"status": obj.get("status"), "next_action": obj.get("next_action"), "head_sha": obj.get("head_sha"),
         "cases": [], "decisions": [], "rcm_test_paths": obj.get("rcm_test_paths") or [],
         "new_case_candidates": obj.get("new_case_candidates") or []}
    for c in obj.get("cases") or []:
        if not isinstance(c, dict):
            continue
        if stage == "diagnose":
            af = (c.get("affected_files") or [None])[0] or {}
            rc = c.get("root_cause") or {}
            s["cases"].append({"case_id": c.get("case_id"),
                               "cause": f"{af.get('path')}:{af.get('line_start')}" if af else None,
                               "cause_layer": c.get("cause_layer"), "verified": rc.get("verified"),
                               "card_path": c.get("card_path"), "summary": rc.get("summary")})
        else:
            s["cases"].append({"case_id": c.get("case_id"), "commit_sha": c.get("commit_sha"),
                               "test_files": c.get("test_files") or [], "changed_files": len(c.get("changed_files") or [])})
    for d in obj.get("blocking_decisions") or []:
        if isinstance(d, dict):
            s["decisions"].append({k: d.get(k) for k in DECISION_KEYS})
    return s


def validate(result_path, worktree, stage, pack_path=None, base_sha=None):
    """→ (문제 목록, 요약, 결과 객체, 원본 바이트). 파일이 없거나 JSON 이 아니면 그것도 거부 사유다."""
    wt = os.path.realpath(worktree)
    try:
        with open(result_path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        return [f"결과 파일을 못 읽었다: {result_path} ({exc.strerror}) — 워커가 결과를 남기지 않았다"], {}, None, None
    try:
        obj = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [f"결과가 JSON 이 아니다: {exc}"], {}, None, raw
    pack = None
    if pack_path:
        try:
            with open(pack_path, encoding="utf-8") as fh:
                pack = json.load(fh)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            return [f"pack 을 못 읽었다: {pack_path} ({exc})"], {}, obj, raw
    probs, summary = validate_obj(obj, wt, stage, pack, base_sha, result_path)
    return probs, summary, obj, raw


def save_copy(out_dir, stage, batch, raw):
    """통과한 결과를 바이트 그대로 남긴다 → (경로, sha256, new|same). 다른 내용이 이미 있으면 -2, -3 … 으로 피한다."""
    os.makedirs(out_dir, exist_ok=True)
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", batch or "").strip("-") or "batch"
    sha = sha256_bytes(raw)
    n = 1
    while True:
        name = f"result-{stage}-{slug}" + ("" if n == 1 else f"-{n}") + ".json"
        p = os.path.join(out_dir, name)
        if not os.path.exists(p):
            tmp = p + ".tmp"
            with open(tmp, "wb") as fh:
                fh.write(raw)
            os.replace(tmp, p)
            with open(p + ".sha256", "w", encoding="utf-8") as fh:
                fh.write(f"{sha}  {name}\n")
            return p, sha, "new"
        if sha256_file(p) == sha:
            if not os.path.isfile(p + ".sha256"):
                with open(p + ".sha256", "w", encoding="utf-8") as fh:
                    fh.write(f"{sha}  {name}\n")
            return p, sha, "same"
        n += 1


def example(stage):
    """빈칸 본보기. 자리표시자(<…>)를 그대로 두고 내면 validate 가 거부한다."""
    common = {"schema_version": SCHEMA_VERSION, "stage": stage, "status": "ok", "run_id": None, "dispatch_id": None,
              "batch": "<묶음 브랜치>", "worktree": "<워크트리 절대경로>", "base_sha": "<pack 의 base_sha>",
              "head_sha": "<끝낼 때의 git HEAD>", "case_ids": ["<케이스 id>"],
              "new_case_candidates": [], "prescan_corrections": [], "rcm_test_paths": []}
    if stage == "diagnose":
        common.update({
            "cases": [{"case_id": "<케이스 id>",
                       "root_cause": {"summary": "<원인 한 줄>", "verified": "reversed-repro",
                                      "verification_note": "<무엇을 뒤집어 무엇이 재현됐나>"},
                       "affected_files": [{"path": "<lib/…/x.dart>", "line_start": 1, "line_end": 1}],
                       "cause_layer": "ui", "layer_evidence": "<파일:라인 — 그 층을 고른 근거>",
                       "proposed_changes": [{"path": "<lib/…/x.dart>", "change": "<무엇을 어떻게>"}],
                       "regression_plan": {"test_path": "test/<…>_test.dart", "assertion": "<단언 한 줄>",
                                           "red_expected": "<수정 전 왜 빨간가>",
                                           "fail_open_check": "<대상을 지우면 빨개지는지 어떻게 보나>"},
                       "other_screens_impact": {"none": True, "evidence": "<grep 결과>"},
                       "capture_refs": [{"kind": "capture", "path": "<docs/designs/handoff/qa-cases/…png>",
                                         "sha256": "<64자 sha256>"}],
                       "card_path": "docs/renew-guide/qa-cases/<케이스 id>/case.md"}],
            "blocking_decisions": [{"case_id": "<케이스 id>", "id": "Q1", "tag": "POLICY",
                                    "question": "<화면에 보이는 말로 쓴 질문>", "default": "<기본값(추천)>",
                                    "evidence_ref": None, "blocking": True}],
            "next_action": "await_decision",
            "logs": [{"kind": "diagnose", "path": "build/qa-batch/logs/<이름>.log", "sha256": "<64자 sha256>"}]})
    else:
        def run(n):
            return {"cmd": "<flutter test test/…_test.dart>", "exit_code": 1 if n == "red" else 0,
                    "log_path": f"build/qa-batch/logs/<{n}>.log"}
        common.update({
            "cases": [{"case_id": "<케이스 id>",
                       "changed_files": [{"path": "<lib/…/x.dart>", "change": "M"},
                                         {"path": "<test/…_test.dart>", "change": "A"}],
                       "test_files": ["<test/…_test.dart>"], "red_check": run("red"), "green_check": run("green"),
                       "mutation_checks": {k: {"expected": v, "observed": v, "log_path": f"build/qa-batch/logs/<{k}>.log"}
                                           for k, v in MUTATION_EXPECTED.items()},
                       "commit_sha": "<이 케이스 수정 커밋 sha>", "leftover": []}],
            "blocking_decisions": [], "next_action": "ready_for_gate",
            "logs": [{"kind": "test", "path": "build/qa-batch/logs/<이름>.log", "sha256": "<64자 sha256>"}]})
    return common


# ---------------------------------------------------------------- 출력
def render(probs, summary, stage, batch, copy_info):
    if probs:
        lines = [f"[worker_result] 거부 — {len(probs)}건 ({stage} · {batch or '?'})"]
        lines += [f"  · {p}" for p in probs]
        return "\n".join(lines)
    lines = [f"[worker_result] PASS — {stage} · {batch} · 케이스 {len(summary.get('cases', []))} · "
             f"상태 {summary.get('status')} · 다음 {summary.get('next_action')}"]
    for c in summary.get("cases", []):
        lines.append("  · " + " · ".join(f"{k} {v}" for k, v in c.items() if v not in (None, "", [])))
    for d in summary.get("decisions", []):
        lines.append(f"  ⛔ {d['case_id']} {d['id']} {d['tag']}{' (막음)' if d['blocking'] else ''} — {d['question']}")
    if summary.get("rcm_test_paths"):
        lines.append("  rcm 으로 돌릴 테스트: " + ", ".join(summary["rcm_test_paths"]))
    if copy_info:
        lines.append(f"  사본 sha256 {copy_info[1]} ({copy_info[2]})")
        lines.append(copy_info[0])
    return "\n".join(lines)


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


def _mk_repo(sb):
    wt = os.path.realpath(os.path.join(sb, "wt"))
    os.makedirs(wt)
    _g(wt, "init", "-q", "-b", "fix/qa-x")
    _w(wt, ".gitignore", "/build/\ndocs/designs/\n")
    _w(wt, "lib/feature/x/a.dart", "".join(f"// a {i}\n" for i in range(1, 31)))
    _w(wt, "lib/feature/x/b.dart", "".join(f"// b {i}\n" for i in range(1, 11)))
    _w(wt, "test/feature/x/a_test.dart", "void main() {}\n")
    _w(wt, LEDGER_REL, '{"schema_version": 1, "cases": []}\n')
    _w(wt, "ai_specs/x.md", "".join(f"스펙 {i}\n" for i in range(1, 21)))
    _g(wt, "add", "-A")
    _g(wt, "commit", "-qm", "pre")
    pre = _g(wt, "rev-parse", "HEAD")
    _w(wt, "lib/feature/x/a.dart", "".join(f"// a {i}\n" for i in range(1, 31)) + "// base\n")
    _g(wt, "commit", "-qam", "base")
    base = _g(wt, "rev-parse", "HEAD")
    return wt, pre, base


def _diag_fixture(wt, base):
    _w(wt, "docs/renew-guide/qa-cases/c1/case.md", "# c1 진단 카드\n")
    _w(wt, "docs/renew-guide/qa-cases/c2/case.md", "# c2 진단 카드\n")
    cap = _w(wt, "docs/designs/handoff/qa-cases/c1/cap.png", b"\x89PNG fake capture")
    ann = _w(wt, "docs/designs/handoff/qa-cases/c1/cap-annot.png", b"\x89PNG annotated")
    log = _w(wt, "build/qa-batch/logs/diag.log", "진단 로그\n")

    def case(cid, extra=None):
        c = {"case_id": cid,
             "root_cause": {"summary": f"{cid} 원인 요지", "verified": "reversed-repro",
                            "verification_note": "a.dart:12 를 뒤집으면 증상이 사라진다"},
             "affected_files": [{"path": "lib/feature/x/a.dart", "line_start": 12, "line_end": 14}],
             "cause_layer": "ui", "layer_evidence": "lib/feature/x/a.dart:12 이 화면 배치를 정한다",
             "proposed_changes": [{"path": "lib/feature/x/a.dart", "change": "12줄 간격을 12 로"}],
             "regression_plan": {"test_path": "test/feature/x/a_regression_test.dart", "assertion": "간격 12",
                                 "red_expected": "수정 전 0", "fail_open_check": "키를 지우면 찾지 못함"},
             "other_screens_impact": {"none": True, "evidence": "grep 결과 a.dart 를 쓰는 화면은 하나"},
             "capture_refs": [], "card_path": f"docs/renew-guide/qa-cases/{cid}/case.md"}
        c.update(extra or {})
        return c
    c1 = case("c1", {"capture_refs": [
        {"kind": "capture", "path": "docs/designs/handoff/qa-cases/c1/cap.png", "sha256": cap},
        {"kind": "annotated", "path": "docs/designs/handoff/qa-cases/c1/cap-annot.png", "sha256": ann,
         "src": "docs/designs/handoff/qa-cases/c1/cap.png", "note": "① 간격"}]})
    return {
        "schema_version": 1, "stage": "diagnose", "status": "ok", "run_id": "run_abc123", "dispatch_id": None,
        "batch": "fix/qa-x", "worktree": wt, "base_sha": base, "head_sha": base,
        "case_ids": ["c1", "c2"], "cases": [c1, case("c2")],
        "blocking_decisions": [
            {"case_id": "c1", "id": "Q1", "tag": "POLICY", "question": "간격을 몇으로 띄울까요?", "default": "12",
             "evidence_ref": None, "blocking": True},
            {"case_id": "c2", "id": "Q1", "tag": "RESOLVED", "question": "스펙에 이미 답이 있다", "default": None,
             "evidence_ref": "ai_specs/x.md:3", "blocking": False}],
        "new_case_candidates": [{"title": "곁가지 결함", "why": "이 묶음 범위 밖"}],
        "prescan_corrections": [], "rcm_test_paths": ["test/feature/x/"], "next_action": "await_decision",
        "logs": [{"kind": "diagnose", "path": "build/qa-batch/logs/diag.log", "sha256": log}], "notes": "메모"}


def _fix_fixture(wt, base, c1, c2):
    logs, shas = {}, {}
    for name in ("red-c1", "green-c1", "eq-c1", "defect-c1", "del-c1", "red-c2", "green-c2", "eq-c2", "defect-c2",
                 "del-c2"):
        rel = f"build/qa-batch/logs/{name}.log"
        shas[rel] = _w(wt, rel, f"{name} 출력\n")
        logs[name] = rel

    def case(cid, commit, files, tests):
        def run(n, code):
            return {"cmd": f"flutter test {tests[0]}", "exit_code": code, "log_path": logs[f"{n}-{cid}"]}
        return {"case_id": cid, "changed_files": files, "test_files": tests,
                "red_check": run("red", 1), "green_check": run("green", 0),
                "mutation_checks": {"equivalent_refactor": {"expected": "green", "observed": "green",
                                                            "log_path": logs[f"eq-{cid}"]},
                                    "defect_in_refactor": {"expected": "red", "observed": "red",
                                                           "log_path": logs[f"defect-{cid}"]},
                                    "target_deleted": {"expected": "red", "observed": "red",
                                                       "log_path": logs[f"del-{cid}"]}},
                "commit_sha": commit, "leftover": []}
    return {
        "schema_version": 1, "stage": "fix", "status": "ok", "run_id": "run_abc123", "dispatch_id": "ctx_def456",
        "batch": "fix/qa-x", "worktree": wt, "base_sha": base, "head_sha": c2, "case_ids": ["c1", "c2"],
        "cases": [case("c1", c1, [{"path": "lib/feature/x/a.dart", "change": "M"},
                                  {"path": "test/feature/x/a_regression_test.dart", "change": "A"}],
                       ["test/feature/x/a_regression_test.dart"]),
                  case("c2", c2, [{"path": "lib/feature/x/b.dart", "change": "M"}],
                       ["test/feature/x/b_regression_test.dart"])],
        "blocking_decisions": [], "new_case_candidates": [], "prescan_corrections": [],
        "rcm_test_paths": ["test/feature/x/a_regression_test.dart"], "next_action": "ready_for_gate",
        "logs": [{"kind": "test", "path": p, "sha256": s} for p, s in sorted(shas.items())]}


def selftest():
    fails, ran = [], [0]

    def check(name, cond):
        ran[0] += 1
        if not cond:
            fails.append(name)
            print(f"   ✗ {name}")

    sb = tempfile.mkdtemp(prefix="worker_result_selftest_")
    try:
        wt, pre, base = _mk_repo(sb)
        rpath = os.path.join(wt, "build", "qa-batch", "result-diagnose.json")

        def run(obj, stage="diagnose", pack=None, base_sha=None, path=None):
            p = path or os.path.join(wt, "build", "qa-batch", f"result-{stage}.json")
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(obj, ensure_ascii=False, indent=2))
            return validate(p, wt, stage, pack, base_sha)[0]

        def has(probs, *words):
            return bool(probs) and any(all(w in p for w in words) for p in probs)

        diag = _diag_fixture(wt, base)
        probs = run(diag)
        check("정상 진단 결과가 통과한다", probs == [])
        if probs:
            print("      ", probs[:5])

        def mut(f, stage="diagnose", src=None):
            o = copy.deepcopy(src if src is not None else diag)
            f(o)
            return run(o, stage)

        # ── 꼴(필수 칸·허용 값·집합)
        check("필수 칸(root_cause)이 빠지면 거부한다", has(mut(lambda o: o["cases"][0].pop("root_cause")), "root_cause"))
        check("모르는 책임 층(widget)은 거부한다", has(mut(lambda o: o["cases"][0].update(cause_layer="widget")), "cause_layer"))
        check("모르는 상태(done)는 거부한다", has(mut(lambda o: o.update(status="done")), "status"))
        check("모르는 최상위 칸은 거부한다", has(mut(lambda o: o.update(extra=1)), "extra"))
        check("모르는 케이스 칸은 거부한다", has(mut(lambda o: o["cases"][0].update(caseId="c1")), "caseId"))
        check("schema_version 이 1 이 아니면 거부한다", has(mut(lambda o: o.update(schema_version=2)), "schema_version"))
        check("case_ids 와 cases 의 케이스 집합이 다르면 거부한다",
              has(mut(lambda o: o.update(case_ids=["c1"])), "케이스 집합"))
        check("케이스가 0건인 결과는 거부한다", has(mut(lambda o: o.update(case_ids=[], cases=[],
                                                                   blocking_decisions=[], next_action="ready_for_fix")),
                                              "0건"))
        check("같은 케이스가 두 번 나오면 거부한다",
              has(mut(lambda o: o.update(case_ids=["c1", "c1", "c2"])), "두 번"))
        check("stage 가 --stage 와 다르면 거부한다", has(run(diag, "fix"), "stage"))
        check("자리표시자가 남은 묶음 이름은 거부한다", has(mut(lambda o: o.update(batch="<묶음 브랜치>")), "자리표시자"))
        check("묶음이 워크트리의 브랜치와 다르면 거부한다", has(mut(lambda o: o.update(batch="fix/qa-other")), "브랜치"))
        check("worktree 가 --worktree 와 다르면 거부한다", has(mut(lambda o: o.update(worktree=sb)), "worktree"))
        check("base_sha 가 40자 16진수가 아니면 거부한다", has(mut(lambda o: o.update(base_sha="abc")), "base_sha"))

        # ── 경로·줄·해시
        check("워크트리 밖 상대경로(../)는 거부한다", has(mut(lambda o: o["cases"][0]["affected_files"][0].update(
            path="../outside.dart")), "워크트리 밖"))
        check("워크트리 밖 절대경로는 거부한다", has(mut(lambda o: o["cases"][0]["affected_files"][0].update(
            path="/etc/hosts")), "워크트리 밖"))
        # 형제 워크트리는 이름 앞부분이 같다(…-renew 와 …-renew-qa-…). 글자 앞부분만 비교하면 형제 트리를 «안» 으로 읽는다.
        _w(sb, "wt-sibling/lib/feature/x/a.dart", "".join(f"// s {i}\n" for i in range(1, 31)))
        check("이름 앞부분이 같은 형제 워크트리의 파일은 거부한다", has(mut(lambda o: o["cases"][0]["affected_files"][0].update(
            path=os.path.join(sb, "wt-sibling", "lib", "feature", "x", "a.dart"))), "워크트리 밖"))
        os.symlink("/etc", os.path.join(wt, "lib", "escape"))
        check("워크트리 안 링크가 밖을 가리키면 거부한다", has(mut(lambda o: o["cases"][0]["affected_files"][0].update(
            path="lib/escape/hosts")), "워크트리 밖"))
        os.remove(os.path.join(wt, "lib", "escape"))
        check("없는 파일은 거부한다", has(mut(lambda o: o["cases"][0]["affected_files"][0].update(
            path="lib/feature/x/zzz.dart")), "없는 파일"))
        check("line_end 가 파일 줄 수보다 크면 거부한다", has(mut(lambda o: o["cases"][0]["affected_files"][0].update(
            line_end=999)), "줄 수"))
        check("line_start 가 line_end 보다 크면 거부한다", has(mut(lambda o: o["cases"][0]["affected_files"][0].update(
            line_start=20, line_end=10)), "line_start"))
        check("캡처 해시가 다르면 거부한다", has(mut(lambda o: o["cases"][0]["capture_refs"][0].update(
            sha256="0" * 64)), "sha256"))
        check("annotated 캡처에 원본(src)이 없으면 거부한다", has(mut(lambda o: o["cases"][0]["capture_refs"][1].pop(
            "src")), "src"))
        check("로그 해시가 다르면 거부한다", has(mut(lambda o: o["logs"][0].update(sha256="1" * 64)), "sha256"))
        check("진단 카드가 케이스 폴더 밖이면 거부한다", has(mut(lambda o: o["cases"][0].update(card_path="ai_specs/x.md")),
                                               "케이스 폴더"))
        check("서버 탓이 아닌데 책임 층 근거에 파일:라인이 없으면 거부한다",
              has(mut(lambda o: o["cases"][0].update(layer_evidence="화면 쪽이다")), "파일:라인"))
        check("책임 층 근거의 줄이 파일 밖이면 거부한다",
              has(mut(lambda o: o["cases"][0].update(layer_evidence="lib/feature/x/b.dart:500")), "줄 수"))
        check("서버 탓이면 고칠 파일·회귀 계획이 비어도 받는다", mut(lambda o: o["cases"][1].update(
            cause_layer="server", affected_files=[], proposed_changes=[], regression_plan=None,
            layer_evidence="프로브 응답 원문이 그 값을 준다")) == [])
        check("서버 탓이 아닌데 고칠 파일이 비면 거부한다", has(mut(lambda o: o["cases"][1].update(affected_files=[])),
                                                  "affected_files"))
        check("실증했다면서 실증 메모가 비면 거부한다", has(mut(lambda o: o["cases"][0]["root_cause"].update(
            verification_note="")), "verification_note"))
        check("회귀 계획의 테스트가 test/ 밖이면 거부한다", has(mut(lambda o: o["cases"][0]["regression_plan"].update(
            test_path="lib/x_test.dart")), "test/"))

        # ── ⛔ 태그(Decision preflight)와 다음 행동
        check("POLICY 에 기본값이 없으면 거부한다", has(mut(lambda o: o["blocking_decisions"][0].update(default=None)),
                                               "POLICY"))
        check("POLICY 가 막지 않는다고 적히면 거부한다", has(mut(lambda o: o["blocking_decisions"][0].update(
            blocking=False)), "POLICY"))
        check("RESOLVED 에 근거가 없으면 거부한다", has(mut(lambda o: o["blocking_decisions"][1].update(
            evidence_ref=None)), "RESOLVED"))
        check("RESOLVED 근거의 줄이 파일 밖이면 거부한다", has(mut(lambda o: o["blocking_decisions"][1].update(
            evidence_ref="ai_specs/x.md:300")), "줄 수"))
        check("RESOLVED 가 막는다고 적히면 거부한다", has(mut(lambda o: o["blocking_decisions"][1].update(
            blocking=True)), "RESOLVED"))
        check("모르는 태그는 거부한다", has(mut(lambda o: o["blocking_decisions"][0].update(tag="ASK")), "tag"))
        check("배정 밖 케이스의 ⛔ 는 거부한다", has(mut(lambda o: o["blocking_decisions"][0].update(case_id="c9")), "c9"))
        check("막는 ⛔ 가 있는데 다음 행동이 ready_for_fix 면 거부한다",
              has(mut(lambda o: o.update(next_action="ready_for_fix")), "await_decision"))
        check("막는 ⛔ 없이 await_decision 이면 거부한다",
              has(mut(lambda o: o.update(blocking_decisions=[])), "await_decision"))
        check("진단에 ready_for_gate 는 없다", has(mut(lambda o: o.update(next_action="ready_for_gate",
                                                                    blocking_decisions=[])), "next_action"))
        check("needs_replan 인데 선스캔 정정이 없으면 거부한다", has(mut(lambda o: o.update(
            next_action="needs_replan", blocking_decisions=[])), "prescan_corrections"))
        check("선스캔 정정에 키를 더하면 거부한다", has(mut(lambda o: o.update(prescan_corrections=[
            {"case_id": "c1", "files": [], "oracle": "test", "confidence": "high", "why": "x"}])), "why"))
        check("선스캔 정정의 oracle 이 test·device 가 아니면 거부한다", has(mut(lambda o: o.update(prescan_corrections=[
            {"case_id": "c1", "files": ["lib/x.dart"], "oracle": "maybe", "confidence": "high"}])), "oracle"))
        check("선스캔 정정에서 files 키를 뺀 «모름» 은 받는다", mut(lambda o: o.update(prescan_corrections=[
            {"case_id": "c1", "oracle": "device", "oracle_why": "렌더 결과", "confidence": "low"}])) == [])
        check("rcm 테스트 경로가 test/ 밖이면 거부한다", has(mut(lambda o: o.update(rcm_test_paths=["lib/"])), "test/"))

        # ── git: 진단은 커밋·코드 수정·원장 수정 금지
        _w(wt, "lib/feature/x/b.dart", "// 진단 중에 고쳤다\n")
        check("진단인데 코드 파일이 바뀌어 있으면 거부한다", has(run(diag), "lib/feature/x/b.dart"))
        _g(wt, "checkout", "--", "lib/feature/x/b.dart")
        _w(wt, LEDGER_REL, '{"schema_version": 1, "cases": [{"id": "몰래"}]}\n')
        check("진단인데 원장(cases.json)이 바뀌어 있으면 거부한다", has(run(diag), "원장"))
        _g(wt, "checkout", "--", LEDGER_REL)
        check("되돌린 뒤에는 다시 통과한다(앞 두 거부가 남은 흔적 때문이 아니다)", run(diag) == [])

        # ── 3단계(수정) — 커밋 전: 막힌 결과·커밋 없는 ok
        fixed_blocked = {
            "schema_version": 1, "stage": "fix", "status": "blocked", "run_id": "run_abc123", "dispatch_id": None,
            "batch": "fix/qa-x", "worktree": wt, "base_sha": base, "head_sha": base, "case_ids": ["c1"],
            "cases": [{"case_id": "c1", "changed_files": [], "test_files": [], "red_check": None, "green_check": None,
                       "mutation_checks": None, "commit_sha": None, "leftover": ["⛔ 답을 기다린다"]}],
            "blocking_decisions": [{"case_id": "c1", "id": "Q2", "tag": "POLICY", "question": "기존 테스트가 잠근 값을 바꿀까요?",
                                    "default": "바꾸지 않는다", "evidence_ref": None, "blocking": True}],
            "new_case_candidates": [], "prescan_corrections": [], "rcm_test_paths": [], "next_action": "await_decision",
            "logs": []}
        check("수정 중 새 ⛔ 로 막힌 결과(커밋 없음)는 받는다", run(fixed_blocked, "fix") == [])
        ok_no_commit = copy.deepcopy(fixed_blocked)
        ok_no_commit.update(status="ok", next_action="ready_for_gate", blocking_decisions=[])
        check("수정 ok 인데 커밋이 하나도 없으면 거부한다", has(run(ok_no_commit, "fix"), "커밋"))

        # ── 3단계 커밋 두 개
        _w(wt, "lib/feature/x/a.dart", "".join(f"// a {i}\n" for i in range(1, 31)) + "// base\n// 수정 c1\n")
        _w(wt, "test/feature/x/a_regression_test.dart", "@Tags(['regression'])\nvoid main() {}\n")
        _g(wt, "add", "-A", "lib", "test")
        _g(wt, "commit", "-qm", "c1 수정")
        c1 = _g(wt, "rev-parse", "HEAD")
        _w(wt, "lib/feature/x/b.dart", "// b 수정\n")
        _w(wt, "test/feature/x/b_regression_test.dart", "@Tags(['regression'])\nvoid main() {}\n")
        _g(wt, "add", "-A", "lib", "test")
        _g(wt, "commit", "-qm", "c2 수정")
        c2 = _g(wt, "rev-parse", "HEAD")
        fix = _fix_fixture(wt, base, c1, c2)
        fix["cases"][1]["changed_files"].append({"path": "test/feature/x/b_regression_test.dart", "change": "A"})
        probs = run(fix, "fix")
        check("정상 수정 결과가 통과한다", probs == [])
        if probs:
            print("      ", probs[:5])

        def fmut(f):
            return mut(f, "fix", fix)
        check("진단 결과인데 HEAD 가 base 와 다르면(커밋했다) 거부한다",
              has(run(dict(diag, head_sha=c2)), "HEAD"))
        check("head_sha 가 지금 HEAD 와 다르면 거부한다", has(fmut(lambda o: o.update(head_sha=c1)), "HEAD"))
        check("없는 커밋은 거부한다", has(fmut(lambda o: o["cases"][0].update(commit_sha="0" * 40)), "커밋"))
        check("base 자체를 수정 커밋이라고 하면 거부한다", has(fmut(lambda o: o["cases"][0].update(commit_sha=base)),
                                                  "후손"))
        check("base 이전 커밋은 거부한다", has(fmut(lambda o: o["cases"][0].update(commit_sha=pre)), "후손"))
        side = _g(wt, "commit-tree", base + "^{tree}", "-p", base, "-m", "곁가지")
        check("HEAD 의 조상이 아닌 커밋(곁가지)은 거부한다", has(fmut(lambda o: o["cases"][0].update(commit_sha=side)),
                                                    "조상"))
        check("diff 에 있는데 선언 안 한 파일이 있으면 거부한다", has(fmut(lambda o: o["cases"][1].update(
            changed_files=[{"path": "test/feature/x/b_regression_test.dart", "change": "A"}])), "선언하지 않은"))
        check("선언했는데 diff 에 없는 파일은 거부한다", has(fmut(lambda o: o["cases"][1]["changed_files"].append(
            {"path": "test/feature/x/a_test.dart", "change": "M"})), "diff 에 없다"))
        check("바뀐 종류(A·M·D)가 diff 와 다르면 거부한다", has(fmut(lambda o: o["cases"][0]["changed_files"][0].update(
            change="A")), "종류"))
        check("케이스 파일이 그 케이스 커밋까지의 diff 에 없으면 거부한다",
              has(fmut(lambda o: o["cases"][1].update(commit_sha=c1)), "c2"))
        check("ok 인데 green 이 0 이 아니면 거부한다", has(fmut(lambda o: o["cases"][0]["green_check"].update(
            exit_code=1)), "green_check"))
        check("ok 인데 red 확인이 통과(0)였으면 거부한다", has(fmut(lambda o: o["cases"][0]["red_check"].update(
            exit_code=0)), "red_check"))
        check("검사 대상을 지웠는데 초록이었다(fail-open)면 거부한다", has(fmut(
            lambda o: o["cases"][0]["mutation_checks"]["target_deleted"].update(observed="green")), "target_deleted"))
        check("변이의 기대 색을 바꿔 적으면 거부한다", has(fmut(
            lambda o: o["cases"][0]["mutation_checks"]["equivalent_refactor"].update(expected="red", observed="red")),
            "equivalent_refactor"))
        check("로그가 logs 에 없으면 거부한다", has(fmut(lambda o: o.update(logs=o["logs"][1:])), "logs"))
        check("회귀 테스트 파일이 diff 에 없으면 거부한다", has(fmut(lambda o: o["cases"][0].update(
            test_files=["test/feature/x/a_test.dart"])), "diff"))
        check("rcm 테스트 경로가 없으면 거부한다", has(fmut(lambda o: o.update(rcm_test_paths=["test/feature/none/"])),
                                             "없는"))

        # ── 회귀 태그 검사 (@Tags(['regression']))
        # 단위 판정 함수
        check("회귀 태그 통과: 기본 싱글쿼트", check_dart_regression_tag("@Tags(['regression'])\nvoid main() {}")[0])
        check("회귀 태그 통과: 더블쿼트", check_dart_regression_tag('@Tags(["regression"])\nvoid main() {}')[0])
        check("회귀 태그 통과: 줄바꿈·공백", check_dart_regression_tag("@Tags([\n  'regression'\n])\nvoid main() {}")[0])
        check("회귀 태그 통과: 여러 태그 중 포함", check_dart_regression_tag("@Tags(['smoke', 'regression'])\nvoid main() {}")[0])
        check("회귀 태그 통과: 뒤에 위치한 regression", check_dart_regression_tag("@Tags(['foo', 'bar', 'regression'])\nvoid main() {}")[0])
        check("회귀 태그 거부: 태그 없음", not check_dart_regression_tag("void main() {}")[0])
        check("회귀 태그 거부: 개별 test 에만 태그", not check_dart_regression_tag("void main() {\n  test('a', tags: ['regression'], () {});\n}")[0])
        check("회귀 태그 거부: 한 줄 주석 안", not check_dart_regression_tag("// @Tags(['regression'])\nvoid main() {}")[0])
        check("회귀 태그 거부: 블록 주석 안", not check_dart_regression_tag("/*\n@Tags(['regression'])\n*/\nvoid main() {}")[0])
        check("회귀 태그 거부: 함수 본문 안", not check_dart_regression_tag("void main() {\n  @Tags(['regression'])\n}")[0])
        check("회귀 태그 거부: regression 누락", not check_dart_regression_tag("@Tags(['smoke'])\nvoid main() {}")[0])
        check("회귀 태그 거부: not_regression 오탐 방지", not check_dart_regression_tag("@Tags(['not_regression'])\nvoid main() {}")[0])
        check("회귀 태그 거부: 최상위 문자열 상수 안", not check_dart_regression_tag("const note = \"@Tags(['regression'])\";\nvoid main() {}")[0])
        check("회귀 태그 거부: import 뒤 문자열 안", not check_dart_regression_tag("import 'package:x/x.dart';\nfinal s = '@Tags([\"regression\"])';\nvoid main() {}")[0])
        # 전체 검증 흐름 연동
        _w(wt, "test/feature/x/a_regression_test.dart", "void main() {}\n")
        check("회귀 테스트 파일에 @Tags(['regression']) 가 없으면 거부한다", has(run(fix, "fix"), "회귀 테스트 태그 위반"))
        _w(wt, "test/feature/x/a_regression_test.dart", "// @Tags(['regression'])\nvoid main() {}\n")
        check("주석 안 태그는 거부한다", has(run(fix, "fix"), "회귀 테스트 태그 위반"))
        _w(wt, "test/feature/x/a_regression_test.dart", "@Tags(['smoke'])\nvoid main() {}\n")
        check("regression 이 아닌 다른 태그만 있으면 거부한다", has(run(fix, "fix"), "회귀 테스트 태그 위반"))
        _g(wt, "checkout", "--", "test/feature/x/a_regression_test.dart")
        check("원래 @Tags(['regression']) 로 되돌리면 다시 통과한다", run(fix, "fix") == [])
        _w(wt, "test/feature/x/b_regression_test.dart", "void main() {}\n")
        check("여러 회귀 테스트 중 하나라도 태그가 빠지면 거부한다", has(run(fix, "fix"), "회귀 테스트 태그 위반"))
        _g(wt, "checkout", "--", "test/feature/x/b_regression_test.dart")
        check("둘 다 태그를 달면 다시 통과한다", run(fix, "fix") == [])
        check("수정 ok 인데 막는 ⛔ 가 남았으면 거부한다", has(fmut(lambda o: o.update(blocking_decisions=[
            {"case_id": "c1", "id": "Q3", "tag": "EXTERNAL", "question": "서버가 값을 주나?", "default": None,
             "evidence_ref": None, "blocking": True}])), "await_decision"))
        _w(wt, "lib/feature/x/b.dart", "// 커밋 안 한 수정\n")
        check("커밋하지 않은 코드 변경이 남았으면 거부한다", has(run(fix, "fix"), "커밋하지 않은"))
        _g(wt, "checkout", "--", "lib/feature/x/b.dart")

        # ── pack 대조
        pack = {"schema_version": 1, "kind": PACK_KIND, "stage": "fix", "batch": "fix/qa-x", "worktree": wt,
                "base_sha": base, "run_id": "run_abc123", "cases": [{"id": "c1"}, {"id": "c2"}],
                "result": {"path": os.path.join(wt, "build", "qa-batch", "result-fix.json")}, "generated_at": None}

        def write_pack(p, digest=True):
            p = copy.deepcopy(p)
            if digest:
                p["pack_digest"] = canonical_digest(p, ("pack_digest", "generated_at"))
            path = os.path.join(sb, "pack.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(p, ensure_ascii=False))
            return path
        check("pack 과 맞는 결과가 통과한다", run(fix, "fix", pack=write_pack(pack)) == [])
        tampered = dict(pack, pack_digest="0" * 64)
        check("만든 뒤 바뀐 pack(지문 불일치)은 거부한다", has(run(fix, "fix", pack=write_pack(tampered, digest=False)),
                                                    "pack_digest"))
        check("다른 묶음의 pack 이면 거부한다", has(run(fix, "fix", pack=write_pack(dict(pack, batch="fix/qa-y"))), "묶음"))
        check("pack 의 케이스 집합과 다르면 거부한다",
              has(run(fix, "fix", pack=write_pack(dict(pack, cases=[{"id": "c1"}]))), "케이스"))
        check("pack 의 run_id 와 다르면 거부한다",
              has(run(fix, "fix", pack=write_pack(dict(pack, run_id="run_zzz999"))), "run_id"))
        check("pack 이 정한 결과 경로와 다르면 거부한다",
              has(run(fix, "fix", pack=write_pack(dict(pack, result={"path": "/elsewhere.json"}))), "결과 경로"))
        check("pack 의 단계와 다르면 거부한다", has(run(fix, "fix", pack=write_pack(dict(pack, stage="diagnose"))), "단계"))
        check("--base-sha 와 다르면 거부한다", has(run(fix, "fix", base_sha=pre), "base_sha"))

        # ── 원장이 diff 에 들어가면(커밋으로 고쳤다) 거부한다 — 마지막에 둔다(HEAD 가 움직인다)
        _w(wt, LEDGER_REL, '{"schema_version": 1, "cases": [{"id": "커밋으로"}]}\n')
        _g(wt, "commit", "-qam", "원장 고침")
        c3 = _g(wt, "rev-parse", "HEAD")
        led = copy.deepcopy(fix)
        led["head_sha"] = c3
        led["cases"][1]["changed_files"].append({"path": LEDGER_REL, "change": "M"})
        check("수정 커밋이 원장을 고쳤으면 거부한다", has(run(led, "fix"), "원장"))
        _g(wt, "reset", "-q", "--hard", c2)

        # ── 사본(--out)
        out_dir = os.path.join(sb, "round", "results")
        raw = json.dumps(fix, ensure_ascii=False, indent=2).encode("utf-8")
        p1, s1, how1 = save_copy(out_dir, "fix", "fix/qa-x", raw)
        check("통과한 결과는 바이트 그대로 사본을 남긴다", bool(p1) and open(p1, "rb").read() == raw
              and s1 == sha256_bytes(raw) and how1 == "new")
        check("사본 옆에 sha256 파일을 남긴다", bool(p1) and os.path.isfile(p1 + ".sha256")
              and open(p1 + ".sha256", encoding="utf-8").read().split()[0] == s1)
        p2, _s2, how2 = save_copy(out_dir, "fix", "fix/qa-x", raw)
        check("같은 내용을 다시 남기면 같은 사본을 쓴다(멱등)", p2 == p1 and how2 == "same")
        p3, _s3, _how3 = save_copy(out_dir, "fix", "fix/qa-x", raw + b"\n")
        check("다른 내용은 덮지 않고 새 이름(-2)으로 남긴다", bool(p3) and p3 != p1 and p3.endswith("-2.json")
              and open(p1, "rb").read() == raw)

        # ── 스키마 문서·원장 책임 층과의 대조(드리프트 잠금)
        doc = json.load(open(SCHEMA_PATH, encoding="utf-8"))
        check("스키마 문서의 칸·허용 값이 이 코드와 같다", schema_doc_problems(doc) == [])
        bad = copy.deepcopy(doc)
        bad["required"] = [k for k in bad["required"] if k != "logs"]
        check("스키마 문서에서 필수 칸 하나를 빼면 대조가 빨갛다", bool(schema_doc_problems(bad)))
        bad = copy.deepcopy(doc)
        bad["$defs"]["decision"]["properties"]["tag"]["enum"] = ["EXTERNAL", "POLICY"]
        check("스키마 문서에서 허용 값 하나를 빼면 대조가 빨갛다", bool(schema_doc_problems(bad)))
        layers = None
        try:
            for n in ast.parse(open(QA_CASE_PATH, encoding="utf-8").read()).body:
                if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "CAUSE_LAYERS" for t in n.targets):
                    layers = tuple(ast.literal_eval(n.value))
        except (OSError, SyntaxError, ValueError):
            layers = None
        check("책임 층 목록이 qa_case.py CAUSE_LAYERS 와 같다(원장이 받는 값만 받는다)", layers == CAUSE_LAYERS)

        # ── 본보기
        ex_d, ex_f = example("diagnose"), example("fix")
        check("본보기는 단계마다 필수 칸을 다 갖는다",
              set(TOP_REQUIRED) <= set(ex_d) and set(DIAG_CASE_REQUIRED) <= set((ex_d.get("cases") or [{}])[0])
              and set(FIX_CASE_REQUIRED) <= set((ex_f.get("cases") or [{}])[0]))
        check("본보기를 그대로 내면 자리표시자로 거부한다", has(run(ex_d), "자리표시자"))

        # ── 명령행
        me = os.path.abspath(__file__)
        fixp = os.path.join(wt, "build", "qa-batch", "result-fix.json")
        with open(fixp, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(fix, ensure_ascii=False))
        cli = lambda *a: subprocess.run([sys.executable, me, *a], capture_output=True, text=True, timeout=120)  # noqa: E731
        p = cli("validate", "--result", fixp, "--worktree", wt, "--stage", "fix", "--out", out_dir)
        last = (p.stdout.strip().splitlines() or [""])[-1]
        check("명령행 통과는 0 이고 마지막 줄이 사본 경로다", p.returncode == 0 and os.path.isfile(last))
        p = cli("validate", "--result", fixp, "--worktree", wt, "--stage", "diagnose")
        check("명령행 거부는 1 이다", p.returncode == 1 and "거부" in p.stdout)
        p = cli("validate", "--result", os.path.join(wt, "build", "none.json"), "--worktree", wt, "--stage", "fix")
        check("결과 파일이 없으면 거부(1)다", p.returncode == 1)
        with open(os.path.join(wt, "build", "broken.json"), "w") as fh:
            fh.write("{ 깨짐")
        p = cli("validate", "--result", os.path.join(wt, "build", "broken.json"), "--worktree", wt, "--stage", "fix")
        check("JSON 이 아니면 거부(1)다", p.returncode == 1)
        p = cli("validate", "--result", fixp, "--worktree", os.path.join(sb, "없음"), "--stage", "fix")
        check("워크트리가 없으면 사용법 오류(2)다", p.returncode == 2)
        p = cli("validate", "--result", fixp, "--worktree", wt, "--stage", "fix", "--json")
        try:
            jo = json.loads(p.stdout)
        except json.JSONDecodeError:
            jo = {}
        check("--json 은 ok·problems·summary 를 낸다", jo.get("ok") is True and jo.get("problems") == []
              and len(jo.get("summary", {}).get("cases", [])) == 2)
        p = cli("example", "--stage", "fix")
        try:
            ex = json.loads(p.stdout)
        except json.JSONDecodeError:
            ex = {}
        check("example 은 JSON 본보기를 낸다", p.returncode == 0 and ex.get("stage") == "fix")
    except Exception as exc:  # noqa: BLE001 — 예상 밖 예외는 실패 한 건으로 세고 요약까지 간다(뒤 검사가 빠진 것은 MIN_CHECKS 가 잡는다)
        check(f"자기검증 본문이 예외 없이 끝난다 ({type(exc).__name__}: {str(exc)[:160]})", False)
    finally:
        shutil.rmtree(sb, ignore_errors=True)

    MIN_CHECKS = 118  # 지금 실제 건수. 느슨하게 두면 검사 여럿이 사라져도 통과한다
    if ran[0] < MIN_CHECKS:
        fails.append(f"검사가 {ran[0]}건만 돌았다 — 최소 {MIN_CHECKS}건")
        print(f"   ✗ {fails[-1]}")
    print(f"[worker_result] selftest {'FAIL' if fails else 'PASS'} ({len(fails)} 실패 · {ran[0]}건 돎, 최소 {MIN_CHECKS})")
    return 1 if fails else 0


# ---------------------------------------------------------------- 명령행
def main(argv=None):
    ap = argparse.ArgumentParser(prog="worker_result", description="묶음 담당 결과 JSON 검사")
    ap.add_argument("--selftest", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("validate", help="결과 JSON 을 검사하고 통과하면 사본을 남긴다")
    p.add_argument("--result", required=True)
    p.add_argument("--worktree", required=True)
    p.add_argument("--stage", required=True, choices=STAGES)
    p.add_argument("--pack")
    p.add_argument("--base-sha")
    p.add_argument("--out")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("example", help="빈칸 본보기 JSON")
    p.add_argument("--stage", required=True, choices=STAGES)
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.cmd:
        ap.error("하위 명령이 필요하다(자기검증은 --selftest)")
    if a.cmd == "example":
        print(json.dumps(example(a.stage), ensure_ascii=False, indent=2))
        return 0
    wt = os.path.realpath(a.worktree)
    if not os.path.isdir(wt):
        eprint(f"⛔ [worker_result] --worktree 가 디렉토리가 아니다: {a.worktree}")
        return 2
    rc, top, _ = git(wt, "rev-parse", "--show-toplevel")
    if rc != 0 or os.path.realpath(top.strip()) != wt:
        eprint(f"⛔ [worker_result] --worktree 가 git 워크트리의 맨 위가 아니다: {a.worktree}")
        return 2
    if a.pack and not os.path.isfile(a.pack):
        eprint(f"⛔ [worker_result] --pack 파일이 없다: {a.pack}")
        return 2
    probs, summary, obj, raw = validate(a.result, wt, a.stage, a.pack, a.base_sha)
    copy_info = None
    if not probs and a.out:
        try:
            copy_info = save_copy(a.out, a.stage, obj.get("batch", ""), raw)
        except OSError as exc:
            eprint(f"⛔ [worker_result] 사본을 못 남겼다: {a.out} ({exc})")
            return 2
    batch = obj.get("batch") if isinstance(obj, dict) else None
    if a.json:
        print(json.dumps({"ok": not probs, "stage": a.stage, "batch": batch, "result": os.path.abspath(a.result),
                          "result_sha256": sha256_bytes(raw) if raw is not None else None, "problems": probs,
                          "summary": summary if not probs else None,
                          "copy": {"path": copy_info[0], "sha256": copy_info[1], "how": copy_info[2]} if copy_info else None},
                         ensure_ascii=False, indent=2))
    else:
        print(render(probs, summary or {}, a.stage, batch, copy_info))
    return 1 if probs else 0


if __name__ == "__main__":
    sys.exit(main())
