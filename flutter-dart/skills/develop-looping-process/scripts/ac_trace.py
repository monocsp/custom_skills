#!/usr/bin/env python3
"""수용조건 ID 와 테스트 태그를 대조한다.

## 왜 있나

개발 루프 P2 는 승인 스펙의 수용조건을 테스트로 옮기고(TDD), QA 루프 B4 는 진단 카드 §4 기대 동작을 회귀 테스트로
잠근다. 그런데 «모든 조건에 테스트가 있나» 는 구현한 에이전트가 직접 적는 대응표(층 대응 칸)에만 기대고 있었고,
진행판·원장 어디에서도 세지 않았다. 이 파일이 그 집합 대조를 한다. 테스트가 조건을 «얼마나 강하게» 단언하는지는
여기서 못 본다 — 그건 구현 코드를 보지 않는 격리 대조 검증자의 몫이다(스킬 `_shared/ac-trace.md`).

## 형식(정본 스킬 `_shared/ac-trace.md`)

- 스펙(또는 case.md)에 접두어를 한 번 선언한다: `<!-- ac-prefix: RR -->` (대문자로 시작, 2~12자).
- 조건 한 줄은 목록·체크박스·번호 목록·표의 첫 칸이 ID 로 시작한다: `- RR-01 · <조건>` · `1. RR-01 …` · `| RR-01 | … |`.
  조건은 선언 줄부터 다음 마크다운 제목(`#`) 전까지의 블록에서만 센다. 인수조건 절이 여럿이면 절마다 같은 선언을 둔다.
  블록 밖에서 ID 로 시작하는 줄, 블록 안에서 위 표지가 아닌 것(표지 없음·`>`·`•`·`-RR-01` 따위)으로 시작하는 ID 줄,
  표의 둘째 칸 이후에 둔 ID 는 거부한다 — 조용히 버리면 그 조건이 승인 지문과 대조에서 빠진다.
- 조건 줄 바로 아래에 들여 쓴 줄(빈 줄 없이 이어지는 Then 따위)은 그 조건의 문장으로 보고 지문에 넣는다.
- 테스트로 잠글 수 없는 조건(화면 모양·실기기 동작)은 그 줄에 `(기기)` 를 적는다. 테스트 대조에서 빠지고
  실기기 시나리오(P4·B5)가 확인한다.
- 테스트는 이름(설명 문자열)에 `[RR-01]` 을 넣는다. 대조는 시험 폴더(`layout.test_root`, 기본 `test/`) 아래 `.dart` 파일 본문에서 찾는다.

## 무엇을 거부하나

접두어 선언이 없거나 둘 이상 · ID 가 하나도 없음 · 조건이 전부 `(기기)` · 같은 ID 가 두 번 · 형식이 틀린 ID 나 태그
(`RR-3`·`[RR-3]` 처럼 숫자가 두세 자리가 아님) · 위의 «자리가 틀린 ID 줄» · 테스트가 없는 조건(missing) · 스펙에 없는 ID 를
단 테스트(orphan, 오타나 지운 조건) · 다른 스펙이 같은 접두어를 씀(collision) · 테스트 폴더 없음.
«대상을 못 찾음» 과 «문제 없음» 이 같은 결과가 되지 않게, 찾지 못한 것은 전부 실패로 돌려준다.

쓰는 곳: 같은 폴더의 `dlp.py approve --ac-spec`·`add-evidence … ac_check` · 프로젝트에 QA 결함 루프 도구가 있으면 그것(B3·B4 통과).
사람이 미리 볼 때(종료 0 통과 · 1 거부, `<at>` = 이 파일 경로):
  python3 <at> spec    --spec ai_specs/<f>.md            # 스펙만(선언·형식·중복·충돌) — 승인 전에
  python3 <at> check   --spec ai_specs/<f>.md [--json]   # 스펙과 테스트 대조
  python3 <at> excerpt --spec <case.md>                  # 선언 블록만 뽑는다(QA 대조 검토 스냅숏용)
  python3 <at> fingerprint --spec <스펙> [--rev <커밋>] [--json]   # 태그 단 시험·test/ 도우미 지문(대조 리뷰를 묶는 값)
  python3 <at> delta   --spec <스펙> --base <앞 검토 커밋> [--head <커밋>] [--json|--files|--diff]
                                        # 앞 검토 뒤 조건·시험이 바뀐 항목(다시 받는 검토용 — 아래 «delta» 주석)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import posixpath
import re
import subprocess
import sys

PREFIX_DECL = re.compile(r"<!--\s*ac-prefix:\s*([A-Za-z0-9_<>-]*)\s*-->")
PREFIX_OK = re.compile(r"^[A-Z][A-Z0-9]{1,11}$")
DEVICE_MARK = "(기기)"
# 다른 스펙이 같은 접두어를 쓰는지 볼 자리와 시험 폴더는 대조 루트의 `.dlp/config.json` 에서 읽는다(project_dirs).
#   spec_dir(기본 ai_specs) + qa_cases_dir(기본 없음) · layout.test_root(기본 test). 템플릿은 접두어 자리표시만 있어 걸리지 않는다.
CONFIG_REL = os.path.join(".dlp", "config.json")
DEFAULT_SPEC_DIR = "ai_specs"
DEFAULT_TEST_DIR = "test"


def _clean(v):
    return v.strip().strip("/") if isinstance(v, str) and v.strip() else None


def project_dirs(root):
    """대조 루트의 설정 → {spec_dirs: (스펙 폴더, QA 케이스 폴더…), qa_cases_dir: 폴더 또는 None, test_dir: 시험 폴더}.

    develop-batch 는 대조 루트가 묶음 워크트리라서, 그 트리의 설정을 읽는다(같은 레포라 내용은 같다). 설정이 없거나 깨졌으면 기본값."""
    cfg = {}
    try:
        with open(os.path.join(root, CONFIG_REL), encoding="utf-8") as fh:
            cfg = json.load(fh)
    except (OSError, ValueError):
        cfg = {}
    if not isinstance(cfg, dict):
        cfg = {}
    lay = cfg.get("layout") if isinstance(cfg.get("layout"), dict) else {}
    spec = _clean(cfg.get("spec_dir")) or DEFAULT_SPEC_DIR
    qa = _clean(cfg.get("qa_cases_dir"))
    return {"spec_dirs": tuple(x for x in (spec, qa) if x), "qa_cases_dir": qa,
            "test_dir": _clean(lay.get("test_root")) or DEFAULT_TEST_DIR}


def find_root():
    """--root 기본값 — dlp.py 의 find_root 와 같은 순서: DLP_ROOT → .dlp/config.json 상향 탐색 → git 최상위 → cwd."""
    env = os.environ.get("DLP_ROOT")
    if env:
        return os.path.realpath(os.path.expanduser(env))
    cur = os.path.realpath(os.getcwd())
    d = cur
    while True:
        if os.path.isfile(os.path.join(d, CONFIG_REL)):
            return d
        up = os.path.dirname(d)
        if up == d:
            break
        d = up
    try:
        r = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=cur, capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return os.path.realpath(r.stdout.strip())
    except OSError:
        pass
    return cur


_LEAD = r"^\s*(?:[-*+]\s+(?:\[[ xX]\]\s+)?|\d+[.)]\s+|\|\s*)(?:\*\*|`|\[)?"
TABLE_ROW = re.compile(r"^\s*\|")
HEADING = re.compile(r"^\s{0,3}#{1,6}\s")


def _id_line_re(prefix):
    p = re.escape(prefix)
    return re.compile(_LEAD + rf"({p}-\d{{2,3}})(?:\*\*|`|\])?(?=[\s|·:.,)]|$)")


def _id_like_re(prefix):
    """형식과 상관없이 줄 첫머리의 «접두어-숫자» — 형식이 틀린 ID 를 조용히 버리지 않으려고 쓴다."""
    return re.compile(_LEAD + rf"({re.escape(prefix)}-\d+)")


def _tag_re(prefix):
    return re.compile(rf"\[({re.escape(prefix)}-\d{{2,3}})\]")


def _tag_like_re(prefix):
    return re.compile(rf"\[({re.escape(prefix)}-\d+)\]")


def parse_spec(text):
    """스펙 본문 → {prefix, ids(나온 순서), device_ids, problems}."""
    out = {"prefix": None, "ids": [], "device_ids": [], "texts": {}, "problems": [], "supersedes": [], "superseded": {}}
    for ln, line in enumerate(text.splitlines(), 1):          # 대체 선언(«대체된 조건» 주석). 줄 어디에 있든 모은다
        for m in SUPERSEDE_DECL.finditer(line):
            out["supersedes"].append((m.group(1), m.group(2), ln))
    decl = PREFIX_DECL.findall(text)
    if not decl:
        out["problems"].append("접두어 선언 `<!-- ac-prefix: XX -->` 이 없다 — 수용조건에 ID 를 붙이지 않은 스펙이다")
        return out
    if len(set(decl)) > 1:
        out["problems"].append(f"접두어 선언이 여럿이다({', '.join(sorted(set(decl)))}) — 스펙 하나에 하나만 둔다")
        return out
    prefix = decl[0]
    if not PREFIX_OK.match(prefix):
        out["problems"].append(f"접두어 {prefix!r} 가 형식에 맞지 않는다(대문자로 시작하는 영문 대문자·숫자 2~12자)")
        return out
    out["prefix"] = prefix
    line_re, like_re = _id_line_re(prefix), _id_like_re(prefix)
    seen = {}
    in_block = False
    last = None       # 바로 앞 조건 ID — 들여 쓴 이어지는 줄을 그 조건의 문장에 붙인다
    for ln, line in enumerate(text.splitlines(), 1):
        if PREFIX_DECL.search(line):
            in_block = True
            last = None
            continue
        if in_block and HEADING.match(line):
            in_block = False
        if not in_block:
            last = None
            stray = like_re.match(line)
            if stray:
                out["problems"].append(f"{ln}행의 {stray.group(1)} 줄이 선언 블록 밖에 있다 — 조건은 `<!-- ac-prefix -->` 아래 "
                                       "다음 제목 전까지 모아 적고, 다른 절의 줄은 ID 로 시작하지 않는다")
            continue
        m = line_re.match(line)
        if not m:
            bad = like_re.match(line)
            # 표지가 없거나 다른 기호(`>`·`•`·붙여 쓴 `-`)로 시작하는 ID 줄 — 세지 않고 넘기면 조건이 조용히 빠진다
            bare = re.match(rf"^\s*[^\w\s]{{0,3}}\s*[*`]*({re.escape(prefix)}-\d+)", line)
            if bad:
                out["problems"].append(f"{ln}행의 {bad.group(1)} 는 ID 형식이 아니다(숫자 두세 자리: {prefix}-01)")
            elif bare:
                out["problems"].append(f"{ln}행의 {bare.group(1)} 줄이 `-`·`*`·`+`·`1.`·표 첫 칸으로 시작하지 않는다 — "
                                       f"`- {bare.group(1)} · …` 처럼 목록 표지를 쓴다(다른 기호는 조건으로 세지 않는다)")
            elif TABLE_ROW.match(line) and re.search(rf"\b{re.escape(prefix)}-\d+\b", line):
                out["problems"].append(f"{ln}행: 표의 첫 칸이 ID 가 아니다 — 조건 표는 첫 칸에 {prefix}-NN 을 둔다")
            elif last and line[:1].isspace() and line.strip() and not TABLE_ROW.match(line):
                out["texts"][last] += " " + " ".join(line.split())
                if DEVICE_MARK in line and last not in out["device_ids"]:
                    out["device_ids"].append(last)
                continue
            last = None
            continue
        i = m.group(1)
        if i in seen:
            out["problems"].append(f"{i} 가 두 번 나온다({seen[i]}행 · {ln}행)")
            continue
        seen[i] = ln
        last = i
        out["ids"].append(i)
        out["texts"][i] = " ".join(line.split())
        if DEVICE_MARK in line:
            out["device_ids"].append(i)
    if not out["ids"]:
        out["problems"].append(f"접두어 {prefix} 는 선언했는데 그 아래(다음 제목 전까지)에 `- {prefix}-01 …` 꼴의 수용조건 줄이 "
                               "하나도 없다")
    elif len(out["device_ids"]) == len(out["ids"]):
        out["problems"].append("조건이 전부 (기기) 다 — 테스트로 잠글 조건이 하나도 없으면 대조가 아무것도 확인하지 못한다")
    for i in out["ids"]:                                     # 옛 스펙의 `[대체됨 → 새 ID]` 표기(«대체된 조건» 주석)
        m = SUPERSEDED_MARK.search(out["texts"].get(i, ""))
        if m:
            out["superseded"][i] = m.group(1)
    return out


def excerpt(text):
    """선언 블록(선언 줄부터 다음 제목 전까지)만 이어 붙여 돌려준다 — QA 대조 검토자에게 §3 원인·§5 수정 계획을 주지 않으려고."""
    out, in_block = [], False
    for line in text.splitlines():
        if PREFIX_DECL.search(line):
            in_block = True
            out.append(line)
            continue
        if in_block and HEADING.match(line):
            in_block = False
        if in_block:
            out.append(line)
    return "\n".join(out) + ("\n" if out else "")


def check_spec(spec, root):
    """스펙만 본다(테스트 없이) — 선언·형식·중복·전부 (기기)·접두어 충돌. 승인 전과 QA B3 통과에서 쓴다."""
    root = os.path.realpath(root)
    sp = os.path.realpath(spec if os.path.isabs(spec) else os.path.join(root, spec))
    res = {"spec": None, "prefix": None, "ids": [], "device_ids": [], "texts": {}, "digest": None, "problems": []}
    if os.path.commonpath([root, sp]) != root:
        res["problems"].append(f"스펙이 레포 밖에 있다: {spec}")
        return res
    res["spec"] = os.path.relpath(sp, root)
    try:
        with open(sp, encoding="utf-8") as fh:
            ps = parse_spec(fh.read())
    except (OSError, UnicodeDecodeError) as exc:
        res["problems"].append(f"스펙을 읽지 못했다: {res['spec']} ({exc})")
        return res
    res.update(prefix=ps["prefix"], ids=ps["ids"], device_ids=ps["device_ids"], texts=ps["texts"])
    res["problems"] += ps["problems"]
    if ps["prefix"] and ps["ids"]:
        res["digest"] = ac_digest(ps["prefix"], ps["ids"], ps["device_ids"], ps["texts"])
        owners = prefix_owners(root, ps["prefix"], sp)
        if owners:
            res["problems"].append(f"접두어 {ps['prefix']} 를 다른 스펙도 선언했다: {', '.join(owners)} — 접두어를 바꾼다")
        res["problems"] += supersede_problems(root, sp, ps)
    return res


def ac_digest(prefix, ids, device_ids, texts=None):
    """수용조건의 지문 — ID·(기기) 표시·조건 줄의 문장으로 만든다. 테스트 파일과는 무관하다(조건이 바뀌면 대조 검증을 다시 받는다)."""
    body = json.dumps({"prefix": prefix, "ids": sorted(ids), "device": sorted(device_ids), "texts": texts or {}},
                      ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _dart_files(test_root):
    for d, _dirs, files in os.walk(test_root):
        for f in sorted(files):
            if f.endswith(".dart"):
                yield os.path.join(d, f)


def scan_tags(test_root, prefix, root, malformed=None, dead=None, errors=None, raw=None):
    """test_root 아래 .dart 의 세는 `[PREFIX-NN]` 태그 → {id: ["상대경로:줄", …]}(«세는 태그와 세지 않는 태그» 주석).

    malformed 목록을 주면 형식이 틀린 태그를, dead 사전을 주면 세지 않은 태그({id: ["상대경로:줄 (까닭)", …]})를, errors 목록을 주면
    해석하지 못한 파일을, raw 사전을 주면 자리와 상관없이 본문에 나온 모든 태그를 담는다."""
    tag, like = _tag_re(prefix), _tag_like_re(prefix)
    hits = {}
    for path in _dart_files(test_root):
        try:
            with open(path, encoding="utf-8") as fh:
                src = fh.read()
        except (OSError, UnicodeDecodeError):
            continue
        if f"[{prefix}-" not in src:
            continue
        rel = os.path.relpath(path, root)
        for ln, line in enumerate(src.splitlines(), 1):
            if raw is not None:
                for m in tag.finditer(line):
                    raw.setdefault(m.group(1), []).append(f"{rel}:{ln}")
            if malformed is not None:
                for m in like.finditer(line):
                    if not tag.fullmatch(m.group(0)):
                        malformed.append(f"{m.group(0)} ({rel}:{ln})")
        live, gone, err = live_tags(src, prefix)
        if err:
            if errors is not None:
                errors.append(f"{rel} ({err})")
            continue
        for i, lns in live.items():
            hits.setdefault(i, []).extend(f"{rel}:{ln}" for ln in lns)
        if dead is not None:
            for i, xs in gone.items():
                dead.setdefault(i, []).extend(f"{rel}:{ln} ({why})" for ln, why in xs)
    return hits


def prefix_owners(root, prefix, exclude):
    """같은 접두어를 선언한 다른 스펙(레포 상대 경로)."""
    owners = []
    ex = os.path.realpath(exclude)
    # QA 케이스는 폴더 하나가 케이스 하나다 — 같은 폴더의 다른 문서(plan·triage·HANDOFF)가 선언을 옮겨 적은 것은 충돌이 아니다
    dirs = project_dirs(root)
    qa_base = os.path.realpath(os.path.join(root, dirs["qa_cases_dir"])) if dirs["qa_cases_dir"] else None
    same_case = os.path.dirname(ex) if qa_base and os.path.dirname(os.path.dirname(ex)) == qa_base else None
    for sd in dirs["spec_dirs"]:
        base = os.path.join(root, sd)
        if not os.path.isdir(base):
            continue
        for d, _dirs, files in os.walk(base):
            for f in files:
                if not f.endswith(".md"):
                    continue
                p = os.path.join(d, f)
                if os.path.realpath(p) == ex or (same_case and os.path.dirname(os.path.realpath(p)) == same_case):
                    continue
                try:
                    with open(p, encoding="utf-8") as fh:
                        txt = fh.read()
                except (OSError, UnicodeDecodeError):
                    continue
                if prefix in PREFIX_DECL.findall(txt):
                    owners.append(os.path.relpath(p, root))
    return sorted(owners)


def check(spec, root, test_files=None):
    """스펙 하나를 테스트와 대조한다.

    spec       : 스펙 경로(root 상대 또는 절대). root 밖이면 거부한다.
    root       : 레포 루트(테스트는 root/<layout.test_root>, 접두어 충돌은 root/<spec_dir>·root/<qa_cases_dir> — project_dirs).
    test_files : 주면 «테스트가 있다» 를 이 파일들 안에서만 인정한다(QA 루프 — 원장에 건 회귀 테스트).
                 orphan 은 어느 경우든 test/ 전체에서 찾는다.
    결과의 problems 가 비어야 통과다.
    """
    root = os.path.realpath(root)
    sp = spec if os.path.isabs(spec) else os.path.join(root, spec)
    sp = os.path.realpath(sp)
    res = {"spec": None, "prefix": None, "ids": [], "device_ids": [], "covered": {}, "missing": [],
           "orphans": {}, "collisions": [], "digest": None, "problems": []}
    if os.path.commonpath([root, sp]) != root:
        res["problems"].append(f"스펙이 레포 밖에 있다: {spec}")
        return res
    res["spec"] = os.path.relpath(sp, root)
    try:
        with open(sp, encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        res["problems"].append(f"스펙을 읽지 못했다: {res['spec']} ({exc})")
        return res
    ps = parse_spec(text)
    res["prefix"], res["ids"], res["device_ids"] = ps["prefix"], ps["ids"], ps["device_ids"]
    res["problems"] += ps["problems"]
    if not ps["prefix"] or not ps["ids"]:
        return res
    res["digest"] = ac_digest(ps["prefix"], ps["ids"], ps["device_ids"], ps["texts"])
    test_dir = project_dirs(root)["test_dir"]
    test_root = os.path.join(root, test_dir)
    if not os.path.isdir(test_root):
        res["problems"].append(f"테스트 폴더가 없다: {test_dir}/")
        return res
    bad_tags, dead, unparsed, raw = [], {}, [], {}
    hits = scan_tags(test_root, ps["prefix"], root, bad_tags, dead, unparsed, raw)
    res["dead"] = dead
    allowed = None
    if test_files is not None:
        allowed = {os.path.normpath(os.path.relpath(os.path.realpath(t), root) if os.path.isabs(t) else t) for t in test_files}
        if not allowed:
            res["problems"].append("인정할 테스트 파일 목록이 비었다 — 회귀 테스트를 원장에 먼저 건다")
    # 대체된 옛 조건(«대체된 조건» 주석)은 테스트가 있어야 할 조건에서 빠진다. 그 태그가 남아 있으면 아래에서 거부한다
    want = [i for i in ps["ids"] if i not in ps["device_ids"] and i not in ps["superseded"]]
    for i in want:
        locs = hits.get(i, [])
        if allowed is not None:
            locs = [x for x in locs if os.path.normpath(x.rsplit(":", 1)[0]) in allowed]
        if locs:
            res["covered"][i] = locs
        else:
            res["missing"].append(i)
    declared = set(ps["ids"])
    res["orphans"] = {k: v for k, v in sorted(raw.items()) if k not in declared}   # 오타·지운 조건은 자리와 상관없이 본다
    res["collisions"] = prefix_owners(root, ps["prefix"], sp)
    res["covered_files"] = sorted({x.rsplit(":", 1)[0] for locs in res["covered"].values() for x in locs})
    if res["missing"]:
        where = " (원장에 건 회귀 테스트 안에서)" if allowed is not None else ""
        res["problems"].append(f"테스트가 없는 수용조건{where}: {', '.join(res['missing'])} — 테스트 이름에 `[ID]` 를 넣거나, "
                               f"테스트로 잠글 수 없는 조건이면 스펙 그 줄에 `{DEVICE_MARK}` 를 적는다")
        gone = [f"{i} {', '.join(dead[i][:2])}" for i in res["missing"] if dead.get(i)]
        if gone:
            res["problems"].append("세지 않은 태그만 있는 조건: " + "; ".join(gone) + ". 주석과 건너뛴(skip) 시험의 태그는 "
                                   "세지 않는다. 건너뛰지 않은 시험의 이름에 단다")
    if unparsed:
        res["problems"].append(f"태그 단 시험 파일을 해석하지 못해 태그를 셀 수 없다: {'; '.join(unparsed[:3])}. 괄호·문자열 짝을 확인한다")
    res["problems"] += supersede_problems(root, sp, ps) + superseded_tag_problems(root, ps)
    if res["orphans"]:
        shown = "; ".join(f"{k} ({', '.join(v[:2])})" for k, v in res["orphans"].items())
        res["problems"].append(f"스펙에 없는 ID 를 단 테스트: {shown} — 오타이거나 스펙에서 지운 조건이다")
    if bad_tags:
        res["problems"].append(f"형식이 틀린 태그: {'; '.join(bad_tags[:4])} — 숫자는 두세 자리다([{ps['prefix']}-01])")
    if res["collisions"]:
        res["problems"].append(f"접두어 {ps['prefix']} 를 다른 스펙도 선언했다: {', '.join(res['collisions'])} — 접두어를 바꾼다")
    return res


# ── 다시 받는 검토의 «바뀐 항목»(delta) ─────────────────────────
# 대조 검토를 두 번째부터 받을 때 검토자는 바로 앞 검토 뒤에 시험이나 조건이 바뀐 항목만 새로 판정하고, 앞에서 COVERED 였고
# 그대로인 항목은 이월한다(스킬 `_shared/ac-trace.md` «다시 받는 검토»). 어느 항목이 바뀌었는지를 사람이 고르면 바뀐
# 항목을 이월해 약해진 단언을 놓칠 수 있다. 그래서 두 커밋을 비교해 이 함수가 고르고, 모르면 «바뀜» 으로 낸다.
#   · 조건 줄의 문장이나 `(기기)` 표시가 바뀐 항목
#   · 그 ID 의 시험 단위 본문이 바뀐 항목. 시험 단위는 태그가 든 문자열을 감싼 가장 안쪽 시험 호출(이름에 test·group 이 든 호출 —
#     test·testWidgets·blocTest·group 따위)이다. 태그가 든 파일이 생기거나 없어진 항목도 여기에 든다
#   · 태그가 든 파일에서 시험 단위 밖의 본문(setUp·파일 안 도우미·import·태그 없는 시험)이 바뀌면 그 파일의 모든 ID. 밖의 본문은
#     공백을 접어 비교한다(태그 단 시험을 더하거나 빼며 생기는 빈 줄 때문에 파일 전체가 바뀐 것으로 보지 않으려고). 태그 없는
#     시험도 밖의 본문에 남긴다 — 이름으로 시험과 도우미 호출(makeTestData 따위)을 가르면 setUp 의 값이 바뀐 것을 놓친다
#   · 그 파일이 상대경로로 import·export·part 하는 `test/` 아래 도우미가 바뀌면(이어서 부르는 것까지) 그 파일의 모든 ID
#   · 주석처럼 문자열 밖에 단 태그는 그 자리를 감싼 가장 안쪽 시험 호출을 단위로 본다. 감싼 시험이 없거나 파일을 해석하지
#     못하면 그 ID 는 파일 전체를 단위로 본다
DART_REL_IMPORT = re.compile(r"""^\s*(?:import|export|part)\s+(['"])([^'"]+)\1""", re.M)
_CALL_NAME = re.compile(r"([A-Za-z_$][\w$]*)\s*(?:<[^()]*>)?\s*$")
_TEST_CALL = re.compile(r"(?i)test|group")


def _dart_strings(src, comments=None):
    """Dart 본문의 문자열 조각과 둥근 괄호 짝을 훑는다 → (strings, parens).

    strings = [(시작, 끝, 그때 열려 있던 '(' 위치 목록 — 바깥부터)], parens = {'(' 위치: ')' 위치}.
    주석(중첩 블록 주석 포함)·원시 문자열(r'…')·세 겹 따옴표·문자열 보간(${…})을 안다. 짝이 맞지 않거나 닫히지 않으면 ValueError.
    comments 목록을 주면 문자열 밖 주석의 (시작, 끝) 을 담는다(시험 단위 대조와 테스트 지문이 쓴다)."""
    strings, parens, stack = [], {}, []
    n = len(src)
    closes = {")": "(", "]": "[", "}": "{"}

    def block_comment(i):
        depth, i = 1, i + 2
        while i < n and depth:
            if src.startswith("/*", i):
                depth, i = depth + 1, i + 2
            elif src.startswith("*/", i):
                depth, i = depth - 1, i + 2
            else:
                i += 1
        if depth:
            raise ValueError("블록 주석이 닫히지 않았다")
        return i

    def string(i, raw):
        q = src[i:i + 3] if src[i:i + 3] in ("'''", '"""') else src[i]
        start = i - 1 if raw else i
        opens = [p for ch, p in stack if ch == "("]
        i += len(q)
        while i < n:
            if src.startswith(q, i):
                i += len(q)
                strings.append((start, i, opens))
                return i
            c = src[i]
            if len(q) == 1 and c == "\n":
                raise ValueError("한 줄 문자열이 줄을 넘는다")
            if not raw and c == "\\":
                i += 2
                continue
            if not raw and src.startswith("${", i):
                i = code(i + 2, True)
                continue
            i += 1
        raise ValueError("문자열이 닫히지 않았다")

    def code(i, interp):
        base = len(stack)
        while i < n:
            c = src[i]
            if src.startswith("//", i):
                j = src.find("\n", i)
                end = n if j < 0 else j
                if comments is not None:
                    comments.append((i, end))
                i = n if j < 0 else j + 1
                continue
            if src.startswith("/*", i):
                j = block_comment(i)
                if comments is not None:
                    comments.append((i, j))
                i = j
                continue
            if c in "'\"":
                raw = i > 0 and src[i - 1] in "rR" and (i < 2 or not (src[i - 2].isalnum() or src[i - 2] in "_$"))
                i = string(i, raw)
                continue
            if c in "([{":
                stack.append((c, i))
            elif c in ")]}":
                if interp and c == "}" and len(stack) == base:
                    return i + 1
                if len(stack) <= base or stack[-1][0] != closes[c]:
                    raise ValueError(f"괄호 짝이 맞지 않는다({i}번째 글자)")
                o, p = stack.pop()
                if o == "(":
                    parens[p] = i
            i += 1
        if interp or stack:
            raise ValueError("괄호나 문자열 보간이 닫히지 않았다")
        return i

    code(0, False)
    return strings, parens


def _test_units(src, prefix):
    """시험 파일 본문 → (units, outside, whole).

    units   = {id: [그 ID 태그가 든 시험 단위의 본문…]}
    outside = 태그 단 시험 단위를 뺀 나머지 본문(공백을 접었다)
    whole   = 파일 전체를 단위로 볼 ID 집합(어느 시험 호출에도 들지 않은 자리에 태그가 있거나 파일을 해석하지 못했다)"""
    tag = _tag_re(prefix)
    all_ids = {m.group(1) for m in tag.finditer(src)}
    try:
        strings, parens = _dart_strings(src)
    except ValueError:
        return {}, " ".join(src.split()), set(all_ids)
    calls = {}       # (시작, 끝) → 그 호출에 든 ID 집합
    placed = set()   # 단위를 정한 태그의 위치
    for s, e, opens in strings:
        span = None
        for p in reversed(opens):
            lo = max(0, p - 200)
            m = _CALL_NAME.search(src[lo:p])
            if m and _TEST_CALL.search(m.group(1)) and p in parens:
                end = parens[p] + 1
                semi = re.match(r"\s*;", src[end:end + 64])       # 문장 끝 `;` 도 단위에 넣는다 — 시험을 더할 때 밖에 `;` 가 늘지 않게
                span = (lo + m.start(1), end + (semi.end() if semi else 0))
                break
        if span is None:
            continue
        ids = calls.setdefault(span, set())
        for m in tag.finditer(src, s, e):
            ids.add(m.group(1))
            placed.add(m.start())
    whole = set()
    for m in tag.finditer(src):          # 주석처럼 문자열 밖의 태그 — 그 자리를 감싼 가장 안쪽 시험 호출이 단위다
        if m.start() in placed:
            continue
        around = [sp for sp in calls if sp[0] <= m.start() < sp[1]]
        if around:
            calls[min(around, key=lambda sp: sp[1] - sp[0])].add(m.group(1))
        else:
            whole.add(m.group(1))
    units = {}
    cut = []
    for span, ids in calls.items():
        if ids:
            cut.append(span)
        for i in ids:
            units.setdefault(i, []).append(src[span[0]:span[1]])
    rest, pos = [], 0
    for a, b in sorted(cut):
        if a > pos:
            rest.append(src[pos:a])
        pos = max(pos, b)
    rest.append(src[pos:])
    return {k: sorted(v) for k, v in units.items()}, " ".join(" ".join(rest).split()), whole


# ── 세는 태그와 세지 않는 태그(테스트 약화 막기 ④) ──────────────────────────
# check 는 예전에 시험 파일 본문의 `[ID]` 문자열을 모두 셌다. 그래서 주석에 단 태그, 건너뛴(skip) 시험의 태그, 시험 호출 밖 문자열의
# 태그도 «테스트가 있다» 로 통과했다. 이제 delta 와 같은 시험 단위로 본다.
#   · 태그는 문자열 안에 있어야 센다. 주석 안의 태그는 세지 않는다
#   · 태그를 감싼 시험 호출(이름에 test·group 이 든 호출. test·testWidgets·blocTest·group 따위)이나 감싼 group 의 최상위 인자에 `skip:` 이 있고 값이 false·null·정수가 아니면 세지 않는다(blocTest 의 `skip:` 는
#     앞 상태를 건너뛸 개수라 정수면 시험을 건너뛰는 것이 아니다). 파일 머리에 `@Skip` 이 있으면 그 파일의 태그는 모두 세지 않는다
#   · 시험 호출 밖 문자열(순회로 시험을 만들며 목록·변수에 둔 태그)은 센다. 그 태그가 건너뛴 시험에 붙는지는 기계가 잇지 못한다
#   · 파일을 해석하지 못하면(괄호·문자열 짝) 세지 않고 그 까닭을 거부 사유로 낸다(못 본 것과 문제없는 것을 같은 색으로 두지 않는다)
_SKIP_ANNOT = re.compile(r"(?m)^\s*@Skip\b")


def _blank(src, spans):
    """spans 자리의 글자를 공백으로 바꾼다(줄바꿈은 둔다). 문자열·주석을 지운 코드 모양."""
    chars = list(src)
    for a, b in spans:
        for k in range(a, min(b, len(chars))):
            if chars[k] != "\n":
                chars[k] = " "
    return "".join(chars)


def _top_args(mask, p, q):
    """mask[p] 가 '(' 이고 mask[q] 가 짝 ')' 인 호출의 최상위 인자 조각 [(시작, 끝)…]."""
    out, depth, start = [], 0, p + 1
    for k in range(p + 1, q):
        c = mask[k]
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == "," and depth == 0:
            out.append((start, k))
            start = k + 1
    out.append((start, q))
    return out


def _call_skipped(mask, p, q):
    for a, b in _top_args(mask, p, q):
        m = re.match(r"\s*skip\s*:(.*)$", mask[a:b], re.S)
        if m:
            v = m.group(1).strip()
            return not (v in ("false", "null") or re.fullmatch(r"\d+", v))
    return False


def live_tags(src, prefix):
    """시험 파일 본문 → (live, dead, error).

    live  = {id: [줄…]}            세는 태그(문자열 안, 건너뛰지 않은 시험)
    dead  = {id: [(줄, 까닭)…]}    세지 않는 태그(주석 · 건너뛴 시험 · @Skip 파일)
    error = 파일을 해석하지 못했을 때의 문구(그때 live·dead 는 비어 있다)"""
    tag = _tag_re(prefix)
    if not tag.search(src):
        return {}, {}, None
    comments = []
    try:
        strings, parens = _dart_strings(src, comments)
    except ValueError as exc:
        return {}, {}, str(exc)
    mask = _blank(src, [(s, e) for s, e, _o in strings] + comments)
    file_skip = bool(_SKIP_ANNOT.search(mask))

    def line_of(pos):
        return src.count("\n", 0, pos) + 1
    live, dead, placed = {}, {}, set()
    for s, e, opens in strings:
        hits = [m for m in tag.finditer(src, s, e) if m.start() not in placed]
        if not hits:
            continue
        calls = []
        for p in opens:
            lo = max(0, p - 200)
            mm = _CALL_NAME.search(src[lo:p])
            if mm and _TEST_CALL.search(mm.group(1)) and p in parens:
                calls.append(p)
        # 시험 호출 밖 문자열은 센다. 순회로 시험을 만들 때 태그를 목록·변수에 글자 그대로 두고 이름에 보간하는 선례가 있다.
        #   그 태그는 어느 시험에 붙는지 기계가 잇지 못한다
        why = ("파일 머리의 @Skip" if file_skip else
               "건너뛴(skip) 시험" if any(_call_skipped(mask, p, parens[p]) for p in calls) else None)
        for m in hits:
            placed.add(m.start())
            if why:
                dead.setdefault(m.group(1), []).append((line_of(m.start()), why))
            else:
                live.setdefault(m.group(1), []).append(line_of(m.start()))
    for m in tag.finditer(src):
        if m.start() not in placed:
            dead.setdefault(m.group(1), []).append((line_of(m.start()), "주석"))
    return live, dead, None


# ── 대체된 조건(테스트 약화 막기 ④) ─────────────────────────────────────────
# 뒤 스펙이 앞 스펙의 조건을 바꿨는데 앞 스펙 문장을 안 고치면, 앞 ID 태그가 붙은 시험이 반대 동작을 검사하면서도 대조를 통과한다
# (그런 실패가 실제로 있었다). 그래서 표기를 정하고 양쪽을 대조한다.
#   · 새 스펙: 새 조건 줄 바로 아래 들여 쓴 줄에 `대체: OLD-24 → NEW-30` (`->` 도 받는다). 조건 문장에 들어가 승인 지문에 묶인다
#   · 옛 스펙: 대체된 조건 줄 끝에 `[대체됨 → NEW-30]`
# check 와 spec 이 보는 것: (a) 선언한 옛 ID 의 옛 스펙 줄에 표기가 없거나 옛 ID 를 못 찾으면 실패, 표기만 있고 선언이 없어도 실패,
# 선언의 새 ID 가 그 스펙의 조건이 아니면 실패. check 만 보는 것: (b) 대체된 ID 의 태그가 시험에 살아 있으면 실패(새 ID 로 옮긴다).
# 대체된 옛 조건은 «테스트가 있어야 할 조건» 에서 빠진다.
_ID_PAT = r"[A-Z][A-Z0-9]{1,11}-\d{2,3}"
SUPERSEDE_DECL = re.compile(rf"대체\s*:\s*({_ID_PAT})\s*(?:→|->)\s*({_ID_PAT})")
SUPERSEDED_MARK = re.compile(rf"\[대체됨\s*(?:→|->)\s*({_ID_PAT})\]")


def _id_prefix(i):
    return i.rsplit("-", 1)[0]


def _spec_files(root):
    for sd in project_dirs(root)["spec_dirs"]:
        base = os.path.join(root, sd)
        if not os.path.isdir(base):
            continue
        for d, _dirs, files in os.walk(base):
            for f in sorted(files):
                if f.endswith(".md"):
                    yield os.path.join(d, f)


def _read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError):
        return None


def supersede_problems(root, sp, ps):
    """(a) 대체 선언과 옛 스펙 표기가 맞는가. 문구 목록(빈 목록 = 맞다)."""
    out = []
    here = os.path.realpath(sp)
    for old, new, ln in ps.get("supersedes", []):
        if new not in ps["ids"]:
            out.append(f"{ln}행의 대체 선언 «{old} → {new}» 의 새 ID {new} 가 이 스펙의 조건이 아니다")
            continue
        op = _id_prefix(old)
        if op == ps["prefix"]:
            owners = [here]
        else:
            owners = [os.path.join(root, x) for x in prefix_owners(root, op, here)]
        found = None
        for o in owners:
            body = _read(o)
            ops = parse_spec(body) if body is not None else None
            if ops and old in ops["ids"]:
                found = (o, ops)
                break
        if not found:
            out.append(f"대체 선언 «{old} → {new}» 의 옛 ID {old} 를 담은 스펙을 찾지 못했다. ID 를 확인한다")
        elif found[1]["superseded"].get(old) != new:
            out.append(f"대체 선언 «{old} → {new}» 인데 옛 스펙 {os.path.relpath(found[0], root)} 의 {old} 줄에 "
                       f"`[대체됨 → {new}]` 가 없다. 옛 스펙 그 줄 끝에 적는다(스킬 _shared/ac-trace.md «대체된 조건»)")
    marks = ps.get("superseded", {})
    if marks:
        decls = set()
        for f in _spec_files(root):
            body = _read(f)
            if body and "대체" in body:
                decls |= {(m.group(1), m.group(2)) for m in SUPERSEDE_DECL.finditer(body)}
        for old, new in sorted(marks.items()):
            if (old, new) not in decls:
                out.append(f"{old} 줄에 `[대체됨 → {new}]` 를 적었는데 `대체: {old} → {new}` 를 선언한 스펙이 없다. "
                           f"{new} 를 담은 새 스펙의 그 조건 아래에 선언한다")
    return out


def superseded_tag_problems(root, ps):
    """(b) 대체된 ID 의 태그가 시험에 살아 있나. 문구 목록."""
    olds = dict(ps.get("superseded", {}))
    for old, new, _ln in ps.get("supersedes", []):
        olds.setdefault(old, new)
    out = []
    test_root = os.path.join(root, project_dirs(root)["test_dir"])
    if not olds or not os.path.isdir(test_root):
        return out
    by_prefix = {}
    for old in olds:
        by_prefix.setdefault(_id_prefix(old), []).append(old)
    for pfx, ids in sorted(by_prefix.items()):
        hits = scan_tags(test_root, pfx, root)
        for old in sorted(ids):
            if hits.get(old):
                out.append(f"대체된 {old} 의 태그가 시험에 남아 있다({', '.join(hits[old][:3])}). 그 시험을 새 조건 {olds[old]} 에 맞게 "
                           f"고치고 태그를 [{olds[old]}] 로 옮긴다")
    return out


# ── 시험 지문(테스트 약화 막기 ①) ───────────────────────────────────────────
# 대조 검토(커버리지 충족)는 그때의 «태그 단 시험 파일 + 그 파일이 상대경로로 부르는 test/ 도우미» 를 본 것이다. 진행판은 이 지문을
# ac_check 마다 적고, 대조 리뷰가 본 지문과 다르면 리뷰를 다시 받게 한다(dlp.py AC_TRACE 주석). 지문은 주석을 빼고 문자열 밖
# 공백을 지운 본문으로 센다. dart format·주석만 바꾼 것은 같은 지문이고, 단언·값·도우미가 바뀌면 다른 지문이다.
def normalize_dart(src):
    comments = []
    try:
        strings, _p = _dart_strings(src, comments)
    except ValueError:
        return " ".join(src.split())
    spans = sorted([(s, e, "s") for s, e, _o in strings] + [(a, b, "c") for a, b in comments])
    tops = []
    for a, b, kind in spans:
        if tops and a < tops[-1][1]:
            continue                       # 보간 안의 문자열·주석은 바깥 문자열에 든다
        tops.append((a, b, kind))

    def squeeze(code):
        code = re.sub(r"\s+", " ", code)
        return re.sub(r"(?<=[^\w$]) | (?=[^\w$])", "", code).strip()
    out, pos, code = [], 0, []
    for a, b, kind in tops:
        code.append(src[pos:a])
        if kind == "c":
            code.append(" ")
        else:
            out.append(squeeze("".join(code)))
            out.append(src[a:b])
            code = []
        pos = b
    code.append(src[pos:])
    out.append(squeeze("".join(code)))
    return "\x1f".join(out)


def tests_fingerprint(root, prefix, rev=None):
    """태그 단 시험 파일(`[PREFIX-` 가 든 test/ 아래 .dart)과 그 파일이 상대경로로 부르는 test/ 도우미의 지문.

    rev 가 없으면 작업 트리를, 있으면 그 커밋을 읽는다. 결과 {digest, files, helpers}."""
    root = os.path.realpath(root)
    test_dir = project_dirs(root)["test_dir"]
    if rev is None:
        def read(path):
            return _read(os.path.join(root, path))
        files = []
        test_root = os.path.join(root, test_dir)
        if os.path.isdir(test_root):
            for p in _dart_files(test_root):
                rel = os.path.relpath(p, root).replace(os.sep, "/")
                body = read(rel)
                if body is not None and f"[{prefix}-" in body:
                    files.append(rel)
    else:
        cache = {}

        def read(path):
            if path not in cache:
                cache[path] = _git_text(root, rev, path)
            return cache[path]
        files = _git_tagged(root, rev, prefix)
    seen, todo, helpers = set(files), list(files), []
    while todo:
        cur = todo.pop()
        for m in DART_REL_IMPORT.finditer(read(cur) or ""):
            uri = m.group(2)
            if ":" in uri:
                continue
            dep = posixpath.normpath(posixpath.join(posixpath.dirname(cur), uri))
            if dep.startswith(test_dir + "/") and dep.endswith(".dart") and dep not in seen:
                seen.add(dep)
                helpers.append(dep)
                todo.append(dep)
    h = hashlib.sha256()
    for path in sorted(seen):
        body = read(path)
        h.update(path.encode("utf-8") + b"\0")
        h.update((hashlib.sha256(normalize_dart(body).encode("utf-8")).hexdigest() if body is not None else "없음")
                 .encode("utf-8") + b"\n")
    return {"digest": h.hexdigest(), "files": sorted(files), "helpers": sorted(helpers)}


def _git(root, *args):
    r = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode, r.stdout, r.stderr


def _git_text(root, rev, path):
    """그 커밋의 파일 본문. 그 커밋에 없으면 None."""
    rc, out, _err = _git(root, "cat-file", "-e", f"{rev}:{path}")
    if rc != 0:
        return None
    rc, out, err = _git(root, "show", f"{rev}:{path}")
    if rc != 0:
        raise RuntimeError(f"{rev[:9]}:{path} 를 읽지 못했다({err.strip()[:120]})")
    return out


def _git_tagged(root, rev, prefix):
    """그 커밋의 test/ 아래 .dart 가운데 `[PREFIX-` 가 든 파일."""
    rc, out, err = _git(root, "grep", "-l", "-F", "-e", f"[{prefix}-", rev, "--", project_dirs(root)["test_dir"])
    if rc not in (0, 1):
        raise RuntimeError(f"{rev[:9]} 에서 태그를 찾지 못했다({err.strip()[:120]})")
    files = []
    for line in out.splitlines():
        path = line.split(":", 1)[1] if line.startswith(f"{rev}:") else line
        if path.endswith(".dart"):
            files.append(path)
    return files


def _helpers(root, revs, path, cache):
    """path 가 상대경로로 부르는 test/ 아래 .dart 를 이어서 모은다(두 커밋의 본문을 다 본다)."""
    seen, todo = set(), [path]
    test_dir = project_dirs(root)["test_dir"]
    while todo:
        cur = todo.pop()
        for rev in revs:
            key = (rev, cur)
            if key not in cache:
                cache[key] = _git_text(root, rev, cur)
            body = cache[key]
            if body is None:
                continue
            for m in DART_REL_IMPORT.finditer(body):
                uri = m.group(2)
                if ":" in uri:          # package:·dart: 는 lib/ 와 SDK 다 — 검토자가 보는 시험이 아니다
                    continue
                dep = posixpath.normpath(posixpath.join(posixpath.dirname(cur), uri))
                if dep.startswith(test_dir + "/") and dep.endswith(".dart") and dep != path and dep not in seen:
                    seen.add(dep)
                    todo.append(dep)
    return sorted(seen)


def delta(spec, root, base, head="HEAD"):
    """앞 검토 커밋(base)과 지금 커밋(head) 사이에 조건이나 시험이 바뀐 항목을 고른다.

    결과: {base, head, spec, prefix, changed, context, added, removed, unchanged, changed_files, notes, problems}.
    problems 가 비어야 통과다. changed({id: [사유…]})·added 는 새로 판정할 항목, context({id: [사유…]})는 그 ID 의 시험 본문은
    그대로이고 같은 파일의 시험 밖 본문이나 부르는 도우미만 바뀐 항목(이월하되 검토자가 바뀐 곳을 보고 반례를 찾는다), unchanged 는
    그대로 이월할 항목이다. changed_files 는 두 커밋 사이에 바뀐 시험·도우미 파일이다(스냅숏에 diff 를 넣을 목록)."""
    root = os.path.realpath(root)
    res = {"base": None, "head": None, "spec": None, "prefix": None, "changed": {}, "context": {}, "added": [],
           "removed": [], "unchanged": [], "changed_files": [], "notes": [], "problems": []}
    sp = os.path.realpath(spec if os.path.isabs(spec) else os.path.join(root, spec))
    if os.path.commonpath([root, sp]) != root:
        res["problems"].append(f"스펙이 레포 밖에 있다: {spec}")
        return res
    rel = os.path.relpath(sp, root).replace(os.sep, "/")
    res["spec"] = rel
    for key, rev in (("base", base), ("head", head)):
        rc, out, err = _git(root, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
        if rc != 0 or not out.strip():
            res["problems"].append(f"{key} 커밋을 찾지 못했다: {rev!r} {err.strip()[:120]}".rstrip())
        else:
            res[key] = out.strip()
    if res["problems"]:
        return res
    b, h = res["base"], res["head"]
    try:
        head_text = _git_text(root, h, rel)
        base_text = _git_text(root, b, rel)
    except RuntimeError as exc:
        res["problems"].append(str(exc))
        return res
    if head_text is None:
        res["problems"].append(f"지금 커밋({h[:9]})에 스펙이 없다: {rel}")
        return res
    hs = parse_spec(head_text)
    if hs["problems"]:
        res["problems"] += [f"지금 커밋의 스펙: {p}" for p in hs["problems"]]
        return res
    prefix = res["prefix"] = hs["prefix"]
    bs = parse_spec(base_text) if base_text is not None else None
    if bs is None or bs["problems"] or bs["prefix"] != prefix:
        why = ("앞 커밋에 스펙이 없다" if bs is None else
               "앞 커밋의 접두어가 다르다" if not bs["problems"] else "앞 커밋의 스펙을 해석하지 못했다")
        res["notes"].append(f"{why} — 모든 항목을 새 항목으로 본다")
        res["added"] = list(hs["ids"])
        return res
    base_ids = set(bs["ids"])
    hard = {i: [] for i in hs["ids"] if i in base_ids}    # 새로 판정할 사유
    soft = {i: [] for i in hard}                          # 이월하되 바뀐 곳을 확인할 사유
    for i in hard:
        if bs["texts"].get(i) != hs["texts"].get(i) or (i in bs["device_ids"]) != (i in hs["device_ids"]):
            hard[i].append("조건 문장")
    touched = set()
    try:
        files = sorted(set(_git_tagged(root, b, prefix)) | set(_git_tagged(root, h, prefix)))
        cache = {}

        def text(rev, path):
            if (rev, path) not in cache:
                cache[(rev, path)] = _git_text(root, rev, path)
            return cache[(rev, path)]

        for f in files:
            tb, th = text(b, f), text(h, f)
            if tb != th:
                touched.add(f)
            ub, ob, wb = _test_units(tb or "", prefix)
            uh, oh, wh = _test_units(th or "", prefix)
            ids = [i for i in sorted(set(ub) | wb | set(uh) | wh) if i in hard]
            if tb is None or th is None:
                for i in ids:
                    hard[i].append(f"태그 단 파일이 {'생김' if tb is None else '없어짐'} {f}")
                continue
            helpers = [d for d in _helpers(root, (b, h), f, cache) if text(b, d) != text(h, d)]
            touched.update(helpers)
            for i in ids:
                if (i in wb or i in wh) and tb != th:
                    hard[i].append(f"파일 전체(태그가 시험 이름 밖에 있다) {f}")
                elif ub.get(i) != uh.get(i):
                    hard[i].append(f"시험 본문 {f}")
                if ob != oh:
                    soft[i].append(f"시험 밖 본문 {f}")
                if helpers:
                    soft[i].append(f"도우미 {', '.join(helpers[:3])}{' 외' if len(helpers) > 3 else ''} ({f} 이 부름)")
    except RuntimeError as exc:
        res["problems"].append(str(exc))
        return res
    for i in hs["ids"]:
        if i not in base_ids:
            res["added"].append(i)
        elif hard[i]:
            res["changed"][i] = hard[i] + soft[i]
        elif soft[i]:
            res["context"][i] = sorted(set(soft[i]))
        else:
            res["unchanged"].append(i)
    res["changed_files"] = sorted(touched)
    res["removed"] = [i for i in bs["ids"] if i not in set(hs["ids"])]
    return res


def delta_summary(res):
    lines = [f"delta {(res.get('base') or '?')[:9]}..{(res.get('head') or '?')[:9]} · spec {res.get('spec')} · "
             f"prefix {res.get('prefix')}"]
    if res["problems"]:
        return "\n".join(lines + [f"거부: {p}" for p in res["problems"]])
    lines += [f"참고: {x}" for x in res["notes"]]
    for i, why in res["changed"].items():
        lines.append(f"새로 판정(바뀜): {i} — {' · '.join(why)}")
    if res["added"]:
        lines.append(f"새로 판정(새 항목): {', '.join(res['added'])}")
    for i, why in res["context"].items():
        lines.append(f"이월하되 바뀐 곳 확인(주변만 바뀜): {i} — {' · '.join(why)}")
    if res["removed"]:
        lines.append(f"지운 항목: {', '.join(res['removed'])}")
    lines.append(f"이월(그대로): {', '.join(res['unchanged']) or '없음'}")
    if res["changed_files"]:
        lines.append(f"바뀐 시험·도우미 파일: {', '.join(res['changed_files'])}")
    lines.append("통과")
    return "\n".join(lines)


def summary(res):
    lines = [f"spec {res.get('spec')} · prefix {res.get('prefix')} · 조건 {len(res.get('ids') or [])}개"
             f"(기기 {len(res.get('device_ids') or [])}) · 테스트 확인 {len(res.get('covered') or {})}개"]
    if res.get("digest"):
        lines.append(f"digest {res['digest']}")
    if res["problems"]:
        lines += [f"거부: {p}" for p in res["problems"]]
    else:
        lines.append("통과")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ac_trace", description="수용조건 ID ↔ 테스트 태그 대조")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ck = sub.add_parser("check")
    ck.add_argument("--spec", required=True)
    ck.add_argument("--root", default=find_root())
    ck.add_argument("--json", action="store_true")
    ck.add_argument("--tests", nargs="*", help="이 파일들 안의 태그만 인정한다(QA: 원장에 걸 회귀 테스트) — 게이트 전에 미리 본다")
    ck.add_argument("--files", action="store_true", help="태그가 달린 테스트 파일만 한 줄에 하나씩 낸다(대조 검증 스냅숏용)")
    default_root = ck.get_default("root")
    sk = sub.add_parser("spec", help="스펙만 본다(선언·형식·중복·충돌) — 승인 전에")
    sk.add_argument("--spec", required=True)
    sk.add_argument("--root", default=default_root)
    ex = sub.add_parser("excerpt", help="선언 블록만 낸다(QA 대조 검토 스냅숏용)")
    ex.add_argument("--spec", required=True)
    ex.add_argument("--root", default=default_root, help="--spec 의 상대경로를 이 트리 기준으로 읽는다(check·spec 과 같다)")
    fp = sub.add_parser("fingerprint", help="태그 단 시험과 그 test/ 도우미의 지문(대조 리뷰를 묶는 값, «시험 지문» 주석)")
    fp.add_argument("--spec", required=True)
    fp.add_argument("--rev", help="이 커밋을 읽는다(없으면 작업 트리)")
    fp.add_argument("--root", default=default_root)
    fp.add_argument("--json", action="store_true")
    dl = sub.add_parser("delta", help="앞 검토 커밋 뒤 조건·시험이 바뀐 항목을 고른다(다시 받는 검토용)")
    dl.add_argument("--spec", required=True)
    dl.add_argument("--base", required=True, help="바로 앞 대조 검토가 본 커밋(검토 답 첫 줄의 reviewed)")
    dl.add_argument("--head", default="HEAD", help="이번 검토가 볼 커밋(기본 HEAD)")
    dl.add_argument("--root", default=default_root, help="--spec 의 상대경로와 git 을 이 트리 기준으로 읽는다")
    dl.add_argument("--json", action="store_true")
    dl.add_argument("--files", action="store_true", help="바뀐 시험·도우미 파일만 한 줄에 하나씩 낸다")
    dl.add_argument("--diff", action="store_true",
                    help="바뀐 시험·도우미 파일의 git diff 만 낸다(재검토 스냅숏의 changed.diff — test/ 밖은 넣지 않는다)")
    a = ap.parse_args(argv)
    if a.cmd == "fingerprint":
        cs = check_spec(a.spec, a.root)
        if not cs["prefix"]:
            print(summary({**cs, "covered": {}}))
            return 1
        try:
            fpr = tests_fingerprint(a.root, cs["prefix"], a.rev)
        except RuntimeError as exc:
            print(f"거부: {exc}")
            return 1
        print(json.dumps(fpr, ensure_ascii=False, indent=2) if a.json else
              f"tests {fpr['digest']} · 시험 {len(fpr['files'])}개 · 도우미 {len(fpr['helpers'])}개")
        return 0
    if a.cmd == "delta":
        res = delta(a.spec, a.root, a.base, a.head)
        if a.files and not res["problems"]:
            print("\n".join(res["changed_files"]))
            return 0
        if a.diff and not res["problems"]:
            # 파일 목록이 비면 아무것도 내지 않는다 — 경로 없는 git diff 는 lib/ 까지 내 «구현을 보지 않는다» 가 무너진다
            if res["changed_files"]:
                rc, out, err = _git(a.root, "diff", res["base"], res["head"], "--", *res["changed_files"])
                if rc != 0:
                    print(f"거부: diff 를 내지 못했다({err.strip()[:120]})")
                    return 1
                sys.stdout.write(out)
            return 0
        print(json.dumps(res, ensure_ascii=False, indent=2) if a.json else delta_summary(res))
        return 1 if res["problems"] else 0
    if a.cmd == "spec":
        res = check_spec(a.spec, a.root)
        print(summary({**res, "covered": {}}) if res["problems"] else f"spec {res['spec']} · prefix {res['prefix']} · "
              f"조건 {len(res['ids'])}개(기기 {len(res['device_ids'])}) · digest {res['digest']}\n통과")
        return 1 if res["problems"] else 0
    if a.cmd == "excerpt":
        sp_ = a.spec if os.path.isabs(a.spec) else os.path.join(a.root, a.spec)
        try:
            with open(sp_, encoding="utf-8") as fh:
                body = excerpt(fh.read())
        except (OSError, UnicodeDecodeError) as exc:
            print(f"거부: 읽지 못했다({exc})")
            return 1
        if not body:
            print("거부: 선언 블록이 없다")
            return 1
        sys.stdout.write(body)
        return 0
    res = check(a.spec, a.root, test_files=a.tests)
    if a.files and not res["problems"]:
        print("\n".join(res["covered_files"]))
        return 0
    print(json.dumps(res, ensure_ascii=False, indent=2) if a.json else summary(res))
    return 1 if res["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
