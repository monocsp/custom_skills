#!/usr/bin/env python3
"""scenario_input — 시나리오 저자(qa-scenario-author)가 읽을 입력을 수정 이전 시점으로 고정한다.

왜 있나. 시나리오 저자는 수정 diff 에 물들지 않아야 한다(처음에는 수정 워커와 같은 메시지에서 띄웠고,
2026-11-25 부터는 진단 회수 직후 수정 워커보다 먼저 띄운다). 그런데 저자의
읽기 도구는 절대경로면 어느 트리든 읽고, 막는 것은 «수정 워크트리는 읽지 마라» 는 프롬프트 문장뿐이었다. 저자 정의는
«같은 작업 트리에서 병렬로 돈다» 고까지 적었다. 무엇을 읽혀야 하는지도 문서끼리 어긋났다(qa-batch 는 진단 카드 전체,
qa-defect-fix 는 §3 원인·§5 수정 계획은 주지 말라). 그래서 저자 입력을 폴더 하나로 굳힌다:

  · input.json — 원장의 기대 결과(expected), 재현 레시피, 사람 결정 질문·답 원문, 종류·기능, 신고 원문.
  · case-sections.md — 승인된 진단 카드(원장 plan 증거의 sha256 과 바이트가 같은 case.md)에서 행동 수준 절만 원문 그대로.
    §0 한눈에·§3 원인·§5 수정 계획·§6 회귀 계획, 카드의 «코드»·«반영 계획»·«왜 이렇게 됐나» 행은 뺀다.
  · 코드 읽기 루트 — `git archive <base> -- lib test assets/i18n` 를 이 폴더의 tree/ 에 푼 사본, 또는 HEAD 가 base 이고
    lib·test·assets/i18n 이 깨끗한 것을 확인한 트리(--read-root). 어느 쪽인지 input.json 에 적는다.

  input_digest = input.json 에서 input_digest 를 뺀 객체를 sort_keys·(",", ":")·ensure_ascii=False 로 직렬화한 UTF-8 바이트의
  sha256. 시각 칸은 넣지 않는다(같은 입력이면 같은 지문). 라우터는 build 의 마지막 stdout 줄(표지)을 scenarios.md 첫 줄로 쓴다:
    <!-- scenario-input sha256=<input_digest> base=<base_sha> -->

  사용:
    scenario_input.py build --case <id> --ledger <cases.json> --base-sha <sha> --repo <git 저장소> --out <폴더>
                            [--read-root <깨끗한 트리>]
    scenario_input.py check --input <폴더|input.json> [--scenarios <scenarios.md>]
    scenario_input.py --selftest

  exit: 0 정상(마지막 stdout 줄 = 표지) · 1 거부(미해소 ⛔ · 승인 카드를 못 찾음 · 트리가 깨끗하지 않음 · 손상) · 2 사용법
  ⚠️ 원장은 읽기만 한다. --out 에 다른 입력이 이미 있으면 덮지 않는다.
  2026-11-25: qa-batch 는 저자를 수정 워커보다 먼저, 진단 회수 직후(2단계)에 띄운다. 그 케이스에 미해소 ⛔ 가 있으면 build 가 거부하므로
  진단 ⛔ 를 add-block 하기 전에 만든다(references/worker-lifecycle.md «2) 결정»). 위 «3단계는 … 같은 메시지에서 띄운다» 는 그 전의 순서다.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import context_pack  # noqa: E402 — case.md 절 고르기(extract_sections)를 검증자 pack 과 같은 규칙으로 쓴다

SCHEMA_VERSION = 1
ARCHIVE_PATHS = ("lib", "test", "assets/i18n")
INPUT_NAME = "input.json"
SECTIONS_NAME = "case-sections.md"
TREE_DIR = "tree"
TREE_MANIFEST = "tree-files.sha256"
_MARKER = re.compile(r"^<!-- scenario-input sha256=([0-9a-f]{64}) base=([0-9a-f]{40}) -->$")
Refuse = context_pack.Refuse
git = context_pack.git
sha256_file = context_pack.sha256_file
sha256_bytes = context_pack.sha256_bytes


def eprint(*a):
    print(*a, file=sys.stderr)


def input_digest(obj):
    o = {k: v for k, v in obj.items() if k != "input_digest"}
    return sha256_bytes(json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))


def marker(obj):
    return f"<!-- scenario-input sha256={obj['input_digest']} base={obj['base_sha']} -->"


# ---------------------------------------------------------------- git 도구
def _git_bytes(repo, *args):
    env = {k: v for k, v in os.environ.items() if k not in context_pack._GIT_STRIP}
    try:
        p = subprocess.run(["git", "-C", repo, *args], capture_output=True, env=env, timeout=300)
    except (OSError, subprocess.SubprocessError) as exc:
        return 99, b"", str(exc).encode()
    return p.returncode, p.stdout, p.stderr


def _git_blob_id(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _porcelain_paths(out):
    parts, paths, i = out.split("\0"), [], 0
    while i < len(parts):
        ent = parts[i]
        if ent:
            paths.append(ent[3:])
            if "R" in ent[:2] or "C" in ent[:2]:
                i += 1
        i += 1
    return paths


def _toplevel(path):
    rc, out, _ = git(path, "rev-parse", "--show-toplevel")
    return os.path.realpath(out.strip()) if rc == 0 else None


def _worktrees(repo):
    rc, out, _ = git(repo, "worktree", "list", "--porcelain")
    if rc != 0:
        return []
    return [os.path.realpath(ln[len("worktree "):]) for ln in out.splitlines() if ln.startswith("worktree ")]


def _read_tree_files(root):
    """{상대경로: 바이트} — 링크는 가리키는 글자를 바이트로(git 이 링크를 그렇게 담는다)."""
    out = {}
    for dp, dn, fn in os.walk(root):
        for name in fn + [d for d in dn if os.path.islink(os.path.join(dp, d))]:
            full = os.path.join(dp, name)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            if os.path.islink(full):
                out[rel] = os.readlink(full).encode("utf-8")
            else:
                with open(full, "rb") as fh:
                    out[rel] = fh.read()
    return out


# ---------------------------------------------------------------- 읽기 루트
_LAST_EXTRACT = {}


def _tar_supports_filter():
    return hasattr(tarfile, "data_filter")


def _extract_tar(data, dest):
    """tar 바이트를 dest 에 푼다. 먼저 멤버를 전부 검사한다 — 절대경로·«..»·링크(심볼릭·하드)·일반 파일이 아닌 항목이
    하나라도 있으면 아무것도 풀지 않고 거부한다. tarfile 이 filter 인자를 지원하면(3.12 부터, 3.9 는 3.9.17 부터)
    filter="data" 로 한 번 더 막고, 지원하지 않으면(러너의 CLT python3 3.9.6) 검사를 마친 멤버를 하나씩 손으로 쓴다.
    링크를 두 판 모두에서 거부하는 것은 판에 따라 푼 결과(그래서 input_digest)가 갈리지 않게 하려는 것이다."""
    real_dest = os.path.realpath(dest)
    with tarfile.open(fileobj=io.BytesIO(data)) as tf:
        members = tf.getmembers()
        for m in members:
            parts = m.name.split("/")
            if m.name.startswith("/") or ".." in parts or os.path.isabs(m.name):
                raise Refuse(f"base 사본에 밖을 가리키는 경로가 있다: {m.name}")
            if m.issym() or m.islnk():
                raise Refuse(f"base 사본에 링크가 있다: {m.name} → {m.linkname} — 링크가 든 트리는 --read-root 로 읽는다")
            if not (m.isfile() or m.isdir()):
                raise Refuse(f"base 사본에 일반 파일이 아닌 항목이 있다: {m.name}")
            target = os.path.realpath(os.path.join(real_dest, m.name))
            if target != real_dest and not target.startswith(real_dest + os.sep):
                raise Refuse(f"base 사본에 밖을 가리키는 경로가 있다: {m.name}")
        if _tar_supports_filter():
            _LAST_EXTRACT["mode"] = "filter"
            tf.extractall(real_dest, members=members, filter="data")
            return
        _LAST_EXTRACT["mode"] = "manual"
        for m in members:
            target = os.path.join(real_dest, m.name)
            if m.isdir():
                os.makedirs(target, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            src = tf.extractfile(m)
            with open(target, "wb") as fh:
                shutil.copyfileobj(src, fh)


def _materialize_archive(repo, base, dest):
    """`git archive <base> -- lib test assets/i18n` 를 dest 에 풀고, 푼 파일이 base 의 blob 과 같은지 대조한다
    → 사본 목록 줄(«<sha256>  <경로>»). 하나라도 다르면 거부한다(export-subst 같은 속성이 내용을 바꿨을 수 있다)."""
    paths = [p for p in ARCHIVE_PATHS if git(repo, "rev-parse", "--verify", "-q", f"{base}:{p}")[0] == 0]
    os.makedirs(dest, exist_ok=True)
    if not paths:
        return []
    rc, data, err = _git_bytes(repo, "archive", "--format=tar", base, "--", *paths)
    if rc != 0:
        raise Refuse(f"git archive 가 실패했다: {err.decode('utf-8', 'replace')[:300]}")
    _extract_tar(data, dest)
    rc, out, _ = git(repo, "ls-tree", "-r", "-z", base, "--", *paths)
    if rc != 0:
        raise Refuse("git ls-tree 를 못 읽었다")
    expected = {}
    for ent in out.split("\0"):
        if ent and "\t" in ent:
            meta, path = ent.split("\t", 1)
            _mode, typ, obj = meta.split()
            if typ == "blob":
                expected[path] = obj
    actual = _read_tree_files(dest)
    if set(actual) != set(expected):
        extra, missing = sorted(set(actual) - set(expected)), sorted(set(expected) - set(actual))
        raise Refuse(f"푼 base 사본의 파일 목록이 base 와 다르다 — 더한 것 {extra[:5]} · 빠진 것 {missing[:5]}")
    for rel, blob in expected.items():
        if _git_blob_id(actual[rel]) != blob:
            raise Refuse(f"푼 base 사본의 {rel} 이 base 의 blob 과 다르다(.gitattributes 의 export 속성일 수 있다)")
    return [f"{sha256_bytes(actual[rel])}  {rel}\n" for rel in sorted(actual)]


def _verify_clean(read_root, base):
    """HEAD 가 base 이고 lib·test·assets/i18n 에 커밋 안 된 변경·추적 안 되는 파일이 없는 트리인가 → 그 실제 경로."""
    rr = os.path.realpath(read_root or "")
    if not os.path.isdir(rr) or _toplevel(rr) != rr:
        raise Refuse(f"--read-root 가 git 트리의 맨 위가 아니다: {read_root}")
    rc, head, _ = git(rr, "rev-parse", "HEAD")
    if rc != 0 or head.strip() != base:
        raise Refuse(f"읽기 루트의 HEAD {head.strip()[:12]} 가 base {str(base)[:12]} 와 다르다 — 수정이 든 트리일 수 있다. "
                     f"base 에 선 깨끗한 트리를 주거나 --read-root 를 빼 base 사본을 푼다")
    rc, out, _ = git(rr, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--", *ARCHIVE_PATHS)
    if rc != 0:
        raise Refuse(f"읽기 루트의 git status 를 못 읽었다: {rr}")
    dirty = _porcelain_paths(out)
    if dirty:
        raise Refuse(f"읽기 루트의 lib·test·assets/i18n 에 커밋 안 된 변경이 있다: {dirty[:8]} — 깨끗한 트리를 주거나 "
                     f"--read-root 를 빼 base 사본을 푼다")
    return rr


# ---------------------------------------------------------------- 진단 카드와 원장 칸
def _locate_card(case, repo, ledger_path):
    """원장 plan 증거가 기록한 해시와 바이트가 같은 case.md 를 찾는다 → (상대경로, 바이트, 맞춘 해시, 원장 칸 이름).

    찾는 자리는 --repo 트리, 원장이 든 트리, git worktree 목록의 트리 전부다. 승인된 원래 판(sha256)을 먼저 찾고,
    없으면 원장이 교체를 기록한 판(superseded_sha256)을 받는다. 기록 없이 바뀐 판은 받지 않는다."""
    cid = case.get("id")
    plans = [e for e in (case.get("evidence") or []) if isinstance(e, dict) and e.get("kind") == "plan" and e.get("path")]
    if not plans:
        raise Refuse(f"{cid}: 원장에 진단 카드(plan 증거)가 없다 — B3 를 마친 케이스만 시나리오 입력을 만든다")
    ev, rel = plans[-1], plans[-1]["path"]
    wants = [("sha256", ev.get("sha256")), ("superseded_sha256", ev.get("superseded_sha256"))]
    trees = []
    for t in [_toplevel(repo), context_pack._tree_of_ledger(ledger_path)] + _worktrees(repo):
        if t and t not in trees:
            trees.append(t)
    for field, want in wants:
        if not want:
            continue
        for t in trees:
            p = os.path.join(t, rel)
            if os.path.isfile(p) and sha256_file(p) == want:
                with open(p, "rb") as fh:
                    return rel, fh.read(), want, field
    raise Refuse(f"{cid}: 원장의 진단 카드(sha256 {str(ev.get('sha256'))[:12]}…)와 바이트가 같은 {rel} 을 못 찾았다 — 수정 "
                 f"워커가 이미 덧썼을 수 있다. 3단계 워커를 띄우기 전에 만들거나, 바뀐 판이 맞으면 supersede-evidence 로 "
                 f"원장에 기록한 뒤 만든다")


def ledger_fields(c):
    rep, exp, rp = c.get("reported") or {}, c.get("expected") or {}, c.get("repro") or {}
    return {"id": c.get("id"), "title": c.get("title"), "kind": c.get("kind") or "defect", "feature": c.get("feature"),
            "reported": {"raw": rep.get("raw")},
            "expected": {"source": exp.get("source"), "ref": exp.get("ref"), "text": exp.get("text")},
            "repro": {"recipe": rp.get("recipe")},
            "blocks": [{"id": b.get("id"), "q": b.get("q"), "answer": b.get("answer")}
                       for b in (c.get("blocks") or []) if isinstance(b, dict)]}


# ---------------------------------------------------------------- 만들기·검사
def build(a):
    """→ (input.json 객체, new|same). 입력 폴더는 옆 임시 폴더에 다 만든 뒤 한 번에 옮긴다(반쯤 만든 폴더를 남기지 않는다)."""
    ledger_path = os.path.realpath(a.ledger)
    ledger = context_pack._load_json(ledger_path, "원장")
    case = next((c for c in (ledger.get("cases") or []) if isinstance(c, dict) and c.get("id") == a.case), None)
    if case is None:
        raise Refuse(f"원장에 케이스가 없다: {a.case}")
    opens = [b.get("id") for b in (case.get("blocks") or []) if isinstance(b, dict) and not b.get("resolved_at")]
    if opens:
        raise Refuse(f"{a.case}: 미해소 ⛔ {opens} 가 있다 — 사람 결정이 나야 기대 결과가 정해진다(2단계 resolve-block 뒤에 만든다)")
    repo = os.path.realpath(a.repo)
    if git(repo, "rev-parse", "--git-dir")[0] != 0:
        raise Refuse(f"--repo 가 git 저장소가 아니다: {a.repo}")
    rc, out, _ = git(repo, "rev-parse", "--verify", "-q", f"{a.base_sha}^{{commit}}")
    if rc != 0:
        raise Refuse(f"이 저장소에 없는 커밋이다: {a.base_sha}")
    base = out.strip()
    base_tree = {}
    for p in ARCHIVE_PATHS:
        rc, out, _ = git(repo, "rev-parse", "--verify", "-q", f"{base}:{p}")
        base_tree[p] = out.strip() if rc == 0 else None
    rel, card, card_sha, field = _locate_card(case, repo, ledger_path)
    try:
        text = card.decode("utf-8")
    except UnicodeDecodeError:
        raise Refuse(f"{rel} 이 UTF-8 이 아니다") from None
    ex = context_pack.extract_sections(text, context_pack.SCENARIO_SECTIONS)
    sections = (f"<!-- 진단 카드 {rel} (sha256 {card_sha}) 에서 시나리오 저자 몫인 행동 수준 절만 원문 그대로 옮겼다 -->\n\n"
                + ex["text"]).encode("utf-8")
    out_dir = os.path.abspath(a.out)
    os.makedirs(os.path.dirname(out_dir), exist_ok=True)
    stage = tempfile.mkdtemp(prefix=".scenario-input-", dir=os.path.dirname(out_dir))
    try:
        with open(os.path.join(stage, SECTIONS_NAME), "wb") as fh:
            fh.write(sections)
        materials = [{"name": "case_sections", "path": SECTIONS_NAME, "sha256": sha256_bytes(sections),
                      "source": {"path": rel, "sha256": card_sha, "ledger_field": field}}]
        if a.read_root:
            read_root = {"path": _verify_clean(a.read_root, base), "mode": "verified_clean"}
        else:
            lines = _materialize_archive(repo, base, os.path.join(stage, TREE_DIR))
            man = "".join(lines).encode("utf-8")
            with open(os.path.join(stage, TREE_MANIFEST), "wb") as fh:
                fh.write(man)
            materials.append({"name": "tree_manifest", "path": TREE_MANIFEST, "sha256": sha256_bytes(man),
                              "files": len(lines)})
            read_root = {"path": TREE_DIR, "mode": "archive"}
        dov = {b["id"]: b["default_overridden"] for b in (case.get("blocks") or [])
               if isinstance(b, dict) and isinstance(b.get("default_overridden"), bool) and b.get("id")}
        obj = {"schema_version": SCHEMA_VERSION, "case_id": a.case, "base_sha": base, "base_tree": base_tree,
               "read_root": read_root, "materials": materials, "ledger_fields": ledger_fields(case),
               "excluded": {"sections": ex["dropped_sections"], "rows": ex["dropped_rows"]},
               "default_overridden": dov or None}
        obj["input_digest"] = input_digest(obj)
        data = (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
        with open(os.path.join(stage, INPUT_NAME), "wb") as fh:
            fh.write(data)
        if os.path.exists(out_dir):
            cur_p = os.path.join(out_dir, INPUT_NAME)
            cur = open(cur_p, "rb").read() if os.path.isfile(cur_p) else None
            if cur != data:
                raise Refuse(f"같은 자리에 다른 입력이 이미 있다 — 덮지 않는다: {out_dir}(새 폴더를 주거나, 지운 뒤 다시 만든다)")
            probs = check_folder(out_dir)
            if probs:
                raise Refuse("같은 자리의 입력 폴더가 만든 뒤 바뀌었다: " + "; ".join(probs[:5]))
            return obj, "same"
        os.rename(stage, out_dir)
        stage = None
        return obj, "new"
    finally:
        if stage:
            shutil.rmtree(stage, ignore_errors=True)


def check_folder(folder):
    """입력 폴더가 만든 그대로인가 — 지문·재료 해시·사본 목록(archive) 또는 깨끗한 base 트리(verified_clean)."""
    p = os.path.join(folder, INPUT_NAME)
    try:
        with open(p, encoding="utf-8") as fh:
            obj = json.load(fh)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [f"input.json 을 못 읽었다: {p} ({exc})"]
    if not isinstance(obj, dict):
        return ["input.json 이 객체가 아니다"]
    probs = []
    if obj.get("schema_version") != SCHEMA_VERSION:
        probs.append(f"schema_version 이 {SCHEMA_VERSION} 이 아니다")
    for k in ("case_id", "base_sha", "input_digest", "read_root", "materials", "ledger_fields"):
        if k not in obj:
            probs.append(f"input.json 에 {k} 가 없다")
    if obj.get("input_digest") != input_digest(obj):
        probs.append("input_digest 가 내용과 다르다 — input.json 이 만든 뒤 바뀌었다")
    mats = obj.get("materials") if isinstance(obj.get("materials"), list) else []
    for m in mats:
        mp = os.path.join(folder, str(m.get("path") or ""))
        if not os.path.isfile(mp):
            probs.append(f"재료가 없다: {m.get('path')}")
        elif sha256_file(mp) != m.get("sha256"):
            probs.append(f"재료 {m.get('path')} 의 sha256 이 다르다 — 만든 뒤 바뀌었다")
    rr = obj.get("read_root") if isinstance(obj.get("read_root"), dict) else {}
    if rr.get("mode") == "archive":
        man = next((m for m in mats if m.get("name") == "tree_manifest"), None)
        tree = os.path.join(folder, str(rr.get("path") or TREE_DIR))
        try:
            with open(os.path.join(folder, str((man or {}).get("path") or TREE_MANIFEST)), encoding="utf-8") as fh:
                want = dict(reversed(ln.rstrip("\n").split("  ", 1)) for ln in fh if ln.strip())
        except (OSError, ValueError) as exc:
            return probs + [f"사본 목록을 못 읽었다: {exc}"]
        got = {rel: sha256_bytes(b) for rel, b in _read_tree_files(tree).items()} if os.path.isdir(tree) else {}
        extra, missing = sorted(set(got) - set(want)), sorted(set(want) - set(got))
        changed = sorted(r for r in set(got) & set(want) if got[r] != want[r])
        if extra:
            probs.append(f"base 사본에 목록에 없는 파일이 끼었다: {extra[:5]}")
        if missing:
            probs.append(f"base 사본에서 파일이 빠졌다: {missing[:5]}")
        if changed:
            probs.append(f"base 사본의 파일이 바뀌었다: {changed[:5]}")
    elif rr.get("mode") == "verified_clean":
        try:
            _verify_clean(rr.get("path"), obj.get("base_sha"))
        except Refuse as exc:
            probs.append(f"읽기 루트가 더 이상 깨끗한 base 트리가 아니다: {exc}")
    else:
        probs.append(f"read_root.mode 를 모른다: {rr.get('mode')!r}")
    return probs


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


M_CAUSE = "표지-원인절"
M_PLAN = "표지-수정계획절"
M_TEST = "표지-회귀계획절"
M_SUMMARY = "표지-한눈에"
M_FIX = "표지-수정기록"
M_ROW = "표지-구현행"
ANSWER = "b «8 로 띄운다» 를 골랐다.\n의견: \"아이폰은 그대로\" — 역슬래시 \\ 와 $HOME 과 `백틱` 그대로"
RAW = "입력창이 바닥에 붙어요\n둘째 줄"
RECIPE = "3버튼 내비를 켠다.\n홈 qa_home_talk → 자유대화 → 키보드 없이 캡처."
CASE_MD = f"""# c1 입력창

> {RAW.splitlines()[0]}

## 0. 한눈에

{M_SUMMARY}

## 1. 관측

관측 본문 — 입력창이 막대에 닿는다

## 2. 어디·무엇이 맞나

| 행 | 내용 |
|---|---|
| 서버가 주는 것 | 없다 |
| 코드 · 반영 계획 | {M_ROW} |
| 왜 이렇게 됐나 | {M_ROW} |

## 2b. 재현

{RECIPE}

## 3. 원인

{M_CAUSE}

## 4. 기대 동작

막대 위로 띄운다.

## 5. 수정 계획

{M_PLAN}

## 6. 회귀 테스트 계획

{M_TEST}

## 7. 사람 결정

BLK1 은 b 로 정했다.

## 9. 수정(B4)

{M_FIX}
"""


def _fixture(sb):
    orch = os.path.realpath(os.path.join(sb, "orch"))
    os.makedirs(orch)
    _g(orch, "init", "-q", "-b", "dev")
    _w(orch, ".gitignore", "/build/\ndocs/designs/\n")
    _w(orch, "lib/feature/x/a.dart", "".join(f"// a {i}\n" for i in range(1, 21)))
    _w(orch, "lib/feature/x/sub/b.dart", "// b\n")
    _w(orch, "test/feature/x/a_test.dart", "void main() {}\n")
    _w(orch, "assets/i18n/ko.json", '{"k": "값"}\n')
    _w(orch, "assets/images/big.png", b"\x89PNG not in archive")
    _w(orch, "docs/renew-guide/qa-cases/cases.json", '{"schema_version": 1, "cases": []}\n')
    _g(orch, "add", "-A")
    _g(orch, "commit", "-qm", "base")
    base = _g(orch, "rev-parse", "HEAD")
    wt = os.path.realpath(os.path.join(sb, "orch-qa-a"))
    _g(orch, "worktree", "add", "-q", "-b", "fix/qa-a", wt, base)
    md_sha = _w(wt, "docs/renew-guide/qa-cases/c1/case.md", CASE_MD)
    case = {"id": "c1", "title": "입력창이 막대에 붙는다", "feature": "free_chat", "kind": "defect",
            "reported": {"at": "2026-10-17T09:00:00+0900", "raw": RAW},
            "expected": {"source": "user", "ref": "신고 원문", "text": "막대 위로 띄운다"},
            "repro": {"confirmed": True, "attempts": 2, "successes": 2, "recipe": RECIPE, "flaky": False},
            "blocks": [{"id": "BLK1", "q": "[POLICY] 간격은? 기본(추천): 12", "answer": ANSWER,
                        "opened_at": "x", "resolved_at": "y"}],
            "verify": {"history": [{"note": "표지-검증자결론"}]},
            "evidence": [{"kind": "plan", "at": "x", "note": "", "path": "docs/renew-guide/qa-cases/c1/case.md",
                          "sha256": md_sha},
                         {"kind": "verifier", "note": "표지-검증자결론", "verifier_id": "A", "core": "yes", "round": 1}],
            "phases": {"B4": {"state": "pass", "note": "표지-자평"}}}
    ledger = {"schema_version": 1, "cases": [case]}
    ledger_path = os.path.join(orch, "docs/renew-guide/qa-cases/cases.json")
    _w(orch, "docs/renew-guide/qa-cases/cases.json", json.dumps(ledger, ensure_ascii=False))
    return {"orch": orch, "wt": wt, "base": base, "ledger": ledger_path, "ledger_obj": ledger, "md_sha": md_sha,
            "rounds": os.path.join(orch, "docs", "designs", "handoff", "qa-round-x", "scenario-input")}


def _args(fx, out_rel, **kw):
    a = argparse.Namespace(case="c1", ledger=fx["ledger"], base_sha=fx["base"], repo=fx["wt"],
                           out=os.path.join(fx["rounds"], out_rel), read_root=None)
    for k, v in kw.items():
        setattr(a, k, v)
    return a


def _tree_files(root):
    out = {}
    for dp, _dn, fn in os.walk(root):
        for f in fn:
            p = os.path.join(dp, f)
            out[os.path.relpath(p, root).replace(os.sep, "/")] = sha256_file(p)
    return out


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
        except Exception as exc:  # noqa: BLE001
            print(f"      (거부가 아니라 {type(exc).__name__}: {exc})")
            return False
        return False

    sb = tempfile.mkdtemp(prefix="scenario_input_selftest_")
    try:
        fx = _fixture(sb)
        wt, base, orch = fx["wt"], fx["base"], fx["orch"]
        a1 = _args(fx, "c1")
        obj, how = build(a1)
        out1 = a1.out
        check("입력 폴더를 만든다", how == "new" and os.path.isfile(os.path.join(out1, INPUT_NAME)))
        raw1 = open(os.path.join(out1, INPUT_NAME), "rb").read() if os.path.isfile(os.path.join(out1, INPUT_NAME)) else b""
        on_disk = json.loads(raw1 or b"{}")
        check("input.json 의 최소 칸(schema_version·case_id·base_sha·input_digest)이 있다",
              on_disk.get("schema_version") == 1 and on_disk.get("case_id") == "c1" and on_disk.get("base_sha") == base
              and bool(on_disk.get("input_digest")))
        check("input_digest 는 input_digest 를 뺀 객체의 정렬 직렬화 sha256 이다(공유 인터페이스 3)",
              on_disk.get("input_digest") == input_digest(on_disk) and on_disk.get("input_digest") == sha256_bytes(
                  json.dumps({k: v for k, v in on_disk.items() if k != "input_digest"}, sort_keys=True,
                             separators=(",", ":"), ensure_ascii=False).encode("utf-8")))
        mk = marker(on_disk) if on_disk.get("input_digest") else ""
        check("표지는 «<!-- scenario-input sha256=<64> base=<40> -->» 꼴이다", bool(_MARKER.match(mk)))
        lf = on_disk.get("ledger_fields") or {}
        check("원장 칸(기대 결과·재현 레시피·결정 질문과 답·종류·기능·신고 원문)이 글자 하나 안 바뀌고 들어간다",
              lf.get("expected") == {"source": "user", "ref": "신고 원문", "text": "막대 위로 띄운다"}
              and lf.get("repro", {}).get("recipe") == RECIPE and lf.get("kind") == "defect"
              and lf.get("feature") == "free_chat" and lf.get("reported", {}).get("raw") == RAW
              and (lf.get("blocks") or [{}])[0].get("answer") == ANSWER
              and (lf.get("blocks") or [{}])[0].get("q") == "[POLICY] 간격은? 기본(추천): 12")
        check("시각 칸을 넣지 않는다(같은 입력이면 같은 지문)", "generated_at" not in on_disk and "built_at" not in on_disk)
        secp = os.path.join(out1, SECTIONS_NAME)
        sec = open(secp, encoding="utf-8").read() if os.path.isfile(secp) else ""
        check("진단 카드의 행동 수준 절(관측·어디·재현·기대 동작·사람 결정)은 원문 그대로 들어간다",
              "관측 본문 — 입력창이 막대에 닿는다" in sec and RECIPE in sec and "막대 위로 띄운다." in sec
              and "| 서버가 주는 것 | 없다 |" in sec and "BLK1 은 b 로 정했다." in sec)
        check("§0 한눈에·§3 원인·§5 수정 계획·§6 회귀 계획·수정 기록 절과 카드의 «코드»·«반영 계획»·«왜 이렇게 됐나» 행이 없다",
              bool(sec) and all(m not in sec for m in (M_SUMMARY, M_CAUSE, M_PLAN, M_TEST, M_FIX, M_ROW)))
        check("input.json·case-sections.md 어디에도 원장의 검증자 결론·자평(«표지-검증자결론»·«표지-자평»)이 없다",
              bool(raw1) and "표지-검증자결론".encode() not in raw1 and "표지-자평".encode() not in raw1
              and "표지-검증자결론" not in sec and "표지-자평" not in sec)
        ex = on_disk.get("excluded") or {}
        check("뺀 절·행을 이름으로 남긴다", {"0. 한눈에", "3. 원인", "5. 수정 계획", "6. 회귀 테스트 계획"} <= set(ex.get("sections", []))
              and {"코드 · 반영 계획", "왜 이렇게 됐나"} <= set(ex.get("rows", [])))
        mats = {m.get("name"): m for m in on_disk.get("materials", [])}
        cs = mats.get("case_sections", {})
        check("진단 카드 원본의 경로·sha256 과 원장 어느 해시와 맞췄는지 남긴다",
              cs.get("source") == {"path": "docs/renew-guide/qa-cases/c1/case.md", "sha256": fx["md_sha"],
                                   "ledger_field": "sha256"}
              and cs.get("sha256") == (sha256_file(secp) if os.path.isfile(secp) else None))
        rr = on_disk.get("read_root") or {}
        check("--read-root 가 없으면 base 사본(archive)을 입력 폴더 안 tree/ 에 푼다",
              rr == {"path": TREE_DIR, "mode": "archive"} and os.path.isdir(os.path.join(out1, TREE_DIR)))
        bt = on_disk.get("base_tree") or {}
        check("base_tree 는 base 의 lib·test·assets/i18n 하위 트리 id 다",
              bt.get("lib") == _g(orch, "rev-parse", f"{base}:lib") and bt.get("test") == _g(orch, "rev-parse", f"{base}:test")
              and bt.get("assets/i18n") == _g(orch, "rev-parse", f"{base}:assets/i18n"))
        files = _tree_files(os.path.join(out1, TREE_DIR)) if os.path.isdir(os.path.join(out1, TREE_DIR)) else {}
        want = {}
        for path in _g(orch, "ls-tree", "-r", "--name-only", base, "--", *ARCHIVE_PATHS).splitlines():
            rc, blob, _ = (lambda r: (r.returncode, r.stdout, r.stderr))(subprocess.run(
                ["git", "-C", orch, "show", f"{base}:{path}"], capture_output=True))
            want[path] = sha256_bytes(blob)
        check("archive 의 파일마다 sha256 이 git show <base>:<path> 와 같고 빠진 것·더한 것이 없다",
              bool(files) and files == want)
        check("  사본 밖 경로(assets/images)는 풀지 않는다", "assets/images/big.png" not in files)

        # ── D10: tarfile 의 filter 인자가 없는 판(3.12 전·3.9.17 전 — 러너의 CLT python3 3.9.6)을 흉내 낸다
        real_sup = globals()["_tar_supports_filter"]
        check("filter 인자 감지 함수가 이 기계의 tarfile 과 같은 답을 낸다", real_sup() == hasattr(tarfile, "data_filter"))
        globals()["_tar_supports_filter"] = lambda: False
        try:
            objn = build(_args(fx, "c1-nofilter"))[0]
        except Exception as exc:  # noqa: BLE001
            print(f"      (filter 없는 길에서 {type(exc).__name__}: {exc})")
            objn = {}
        finally:
            globals()["_tar_supports_filter"] = real_sup
        nf_tree = os.path.join(_args(fx, "c1-nofilter").out, TREE_DIR)
        check("감지가 «없음» 이면 filter 인자 없이 멤버를 하나씩 검사해 손으로 푸는 길을 탄다",
              _LAST_EXTRACT.get("mode") == "manual")
        check("filter 인자가 없는 판을 흉내 내도 같은 base 사본을 풀어 지문이 같다(판에 따라 지문이 갈리지 않는다)",
              bool(objn.get("input_digest")) and objn.get("input_digest") == on_disk.get("input_digest")
              and os.path.isdir(nf_tree) and _tree_files(nf_tree) == want)

        def evil_tar(name, kind):
            bio = io.BytesIO()
            with tarfile.open(fileobj=bio, mode="w") as tf:
                ti = tarfile.TarInfo(name)
                if kind == "file":
                    ti.size = 1
                    tf.addfile(ti, io.BytesIO(b"x"))
                else:
                    ti.type = {"sym": tarfile.SYMTYPE, "hard": tarfile.LNKTYPE, "fifo": tarfile.FIFOTYPE}[kind]
                    ti.linkname = {"sym": "/etc/hosts", "hard": "lib/a.dart"}.get(kind, "")
                    tf.addfile(ti)
            return bio.getvalue()
        for sup in (True, False):
            globals()["_tar_supports_filter"] = (lambda v=sup: v)
            try:
                for name, kind, word in (("/abs.txt", "file", "밖"), ("../evil.txt", "file", "밖"),
                                         ("lib/link", "sym", "링크"), ("lib/hard", "hard", "링크"),
                                         ("lib/pipe", "fifo", "일반 파일")):
                    dest = tempfile.mkdtemp(prefix="evil_", dir=sb)
                    check(f"filter {'있는' if sup else '없는'} 판: {name}({kind}) 이 든 사본은 풀지 않고 거부한다",
                          refuses(lambda: _extract_tar(evil_tar(name, kind), dest), word)
                          and not os.path.exists(os.path.join(sb, "evil.txt")) and os.listdir(dest) == [])
            finally:
                globals()["_tar_supports_filter"] = real_sup

        # ── 음성 대조 준비: 작업 트리를 그대로 복사하는 순진한 구현으로 사본 함수를 잠깐 바꿔 끼운다
        real_materialize = globals()["_materialize_archive"]

        def naive(repo, base_sha, dest):
            lines = []
            for rel in ARCHIVE_PATHS:
                src = os.path.join(repo, rel)
                if os.path.isdir(src):
                    shutil.copytree(src, os.path.join(dest, rel))
            for rel, sha in sorted(_tree_files(dest).items()):
                lines.append(f"{sha}  {rel}\n")
            return lines
        globals()["_materialize_archive"] = naive
        try:
            naive_before = build(_args(fx, "naive-before"))[0].get("input_digest")
        finally:
            globals()["_materialize_archive"] = real_materialize

        # ── 수정 브랜치가 lib/ 를 고쳐 커밋해도 같은 --base-sha 로 다시 만들면 지문이 같다
        _w(wt, "lib/feature/x/a.dart", "// 수정했다\n")
        _w(wt, "lib/feature/x/new.dart", "// 새 파일\n")
        _g(wt, "add", "-A", "lib")
        _g(wt, "commit", "-qm", "수정")
        obj2, how2 = build(_args(fx, "c1-again"))
        check("수정 커밋 뒤 같은 --base-sha 로 다시 만들어도 input_digest 가 같다(완료 조건)",
              bool(on_disk.get("input_digest")) and obj2.get("input_digest") == on_disk.get("input_digest"))
        files2 = _tree_files(os.path.join(_args(fx, "c1-again").out, TREE_DIR)) \
            if os.path.isdir(os.path.join(_args(fx, "c1-again").out, TREE_DIR)) else {}
        check("  그 사본에는 수정 뒤 파일(new.dart·고친 a.dart)이 없다", bool(files2) and files2 == want)
        obj3, how3 = build(_args(fx, "c1"))
        check("같은 자리에 같은 입력을 다시 만들면 same 이다", how3 == "same" and obj3.get("input_digest") == on_disk.get("input_digest"))
        globals()["_materialize_archive"] = naive
        try:
            naive_after = build(_args(fx, "naive-after"))[0].get("input_digest")
        finally:
            globals()["_materialize_archive"] = real_materialize
        check("음성 대조: 작업 트리를 그대로 읽는 구현이었다면 수정 전후 input_digest 가 달라진다(위 시험이 그 차이를 잡는다)",
              bool(naive_before) and bool(naive_after) and naive_before != naive_after)

        # ── 깨끗한 트리 확인(--read-root)
        clean = os.path.realpath(os.path.join(sb, "clean-base"))
        _g(orch, "worktree", "add", "-q", "--detach", clean, base)
        objc, _ = build(_args(fx, "c1-clean", read_root=clean))
        check("HEAD 가 base 이고 깨끗한 트리를 주면 그 경로를 verified_clean 으로 쓴다(사본을 안 푼다)",
              objc.get("read_root") == {"path": clean, "mode": "verified_clean"}
              and not os.path.exists(os.path.join(_args(fx, "c1-clean").out, TREE_DIR)))
        _w(clean, "lib/feature/x/a.dart", "// 몰래 고쳤다\n")
        check("읽기 루트의 lib 추적 파일이 바뀌어 있으면 거부한다",
              refuses(lambda: build(_args(fx, "c1-dirty", read_root=clean)), "lib/feature/x/a.dart"))
        _g(clean, "checkout", "--", "lib/feature/x/a.dart")
        _w(clean, "test/feature/x/new_test.dart", "// 추적 안 되는 새 시험\n")
        check("읽기 루트의 test 에 추적 안 되는 파일이 있어도 거부한다",
              refuses(lambda: build(_args(fx, "c1-untracked", read_root=clean)), "test/feature/x/new_test.dart"))
        os.remove(os.path.join(clean, "test/feature/x/new_test.dart"))
        check("읽기 루트의 HEAD 가 base 가 아니면 거부한다(수정 워크트리를 읽기 루트로 줬다)",
              refuses(lambda: build(_args(fx, "c1-head", read_root=wt)), "HEAD"))

        # ── 거부
        led = json.loads(json.dumps(fx["ledger_obj"]))
        led["cases"][0]["blocks"].append({"id": "BLK2", "q": "[POLICY] 열린 질문", "answer": None,
                                          "opened_at": "x", "resolved_at": None})
        open_l = os.path.join(orch, "docs/renew-guide/qa-cases/cases-open.json")
        _w(orch, "docs/renew-guide/qa-cases/cases-open.json", json.dumps(led, ensure_ascii=False))
        check("미해소 ⛔ 가 있으면 만들지 않는다(기대 결과가 아직 안 정해졌다)",
              refuses(lambda: build(_args(fx, "x1", ledger=open_l)), "BLK2"))
        led = json.loads(json.dumps(fx["ledger_obj"]))
        led["cases"][0]["evidence"] = [e for e in led["cases"][0]["evidence"] if e["kind"] != "plan"]
        nop = os.path.join(orch, "docs/renew-guide/qa-cases/cases-noplan.json")
        _w(orch, "docs/renew-guide/qa-cases/cases-noplan.json", json.dumps(led, ensure_ascii=False))
        check("원장에 진단 카드(plan 증거)가 없으면 거부한다", refuses(lambda: build(_args(fx, "x2", ledger=nop)), "plan"))
        check("원장에 없는 케이스는 거부한다", refuses(lambda: build(_args(fx, "x3", case="c404")), "c404"))
        check("없는 base 커밋은 거부한다", refuses(lambda: build(_args(fx, "x4", base_sha="0" * 40)), "커밋"))
        _w(wt, "docs/renew-guide/qa-cases/c1/case.md", CASE_MD + "\n## 10. 3단계에 덧쓴 절\n\n덧쓴 내용\n")
        check("진단 카드가 원장 기록과 다르게 바뀌었으면(수정 워커가 덧썼다) 거부한다",
              refuses(lambda: build(_args(fx, "x5")), "sha256"))
        led = json.loads(json.dumps(fx["ledger_obj"]))
        cur = sha256_file(os.path.join(wt, "docs/renew-guide/qa-cases/c1/case.md"))
        led["cases"][0]["evidence"][0].update(superseded_at="z", superseded_sha256=cur, superseded_why="3단계 수정 기록 누적")
        sup = os.path.join(orch, "docs/renew-guide/qa-cases/cases-sup.json")
        _w(orch, "docs/renew-guide/qa-cases/cases-sup.json", json.dumps(led, ensure_ascii=False))
        objs, _ = build(_args(fx, "c1-sup", ledger=sup))
        check("원장이 교체를 기록한 판(superseded_sha256)이면 받고, 어느 해시로 맞췄는지 적는다",
              next((m for m in objs.get("materials", []) if m.get("name") == "case_sections"), {})
              .get("source", {}).get("ledger_field") == "superseded_sha256")
        _w(wt, "docs/renew-guide/qa-cases/c1/case.md", CASE_MD)
        check("교체 기록이 있어도 원래 판이 남아 있으면 원래 판(sha256)으로 맞추고, 같은 입력이라 same 이다",
              build(_args(fx, "c1", ledger=sup))[1] == "same")
        led = json.loads(json.dumps(fx["ledger_obj"]))
        led["cases"][0]["blocks"].append({"id": "BLK2", "q": "[POLICY] 둘째", "answer": "기본과 반대로 a",
                                          "opened_at": "x", "resolved_at": "y", "default_overridden": True})
        dov = os.path.join(orch, "docs/renew-guide/qa-cases/cases-dov.json")
        _w(orch, "docs/renew-guide/qa-cases/cases-dov.json", json.dumps(led, ensure_ascii=False))
        objd, _ = build(_args(fx, "c1-dov", ledger=dov))
        check("원장이 «기본값과 반대로 났다» 를 적어 둔 결정만 default_overridden 에 옮긴다",
              objd.get("default_overridden") == {"BLK2": True} and on_disk.get("default_overridden") is None)
        check("같은 자리에 다른 입력이 이미 있으면 덮지 않는다",
              refuses(lambda: build(_args(fx, "c1", ledger=dov)), "덮지"))

        # ── check: 손상과 표지
        check("check 는 갓 만든 입력 폴더를 통과시킨다", check_folder(out1) == [])
        sc = os.path.join(sb, "scenarios.md")
        _w(sb, "scenarios.md", (mk + "\n| # | 축 |\n|---|---|\n") if mk else "")
        p = subprocess.run([sys.executable, os.path.abspath(__file__), "check", "--input", out1, "--scenarios", sc],
                           capture_output=True, text=True, timeout=120)
        check("check --scenarios 는 첫 줄이 이 입력의 표지면 0 이고 마지막 줄이 표지다",
              p.returncode == 0 and p.stdout.strip().splitlines()[-1:] == [mk])
        _w(sb, "scenarios.md", "<!-- scenario-input sha256=" + "0" * 64 + f" base={base} -->\n| x |\n")
        p = subprocess.run([sys.executable, os.path.abspath(__file__), "check", "--input", out1, "--scenarios", sc],
                           capture_output=True, text=True, timeout=120)
        check("  다른 입력의 표지면 1 이다", p.returncode == 1)
        tamper = os.path.join(_args(fx, "c1-again").out, TREE_DIR, "lib/feature/x/a.dart")
        if os.path.isfile(tamper):
            _w(os.path.dirname(tamper), os.path.basename(tamper), "// 사본을 고쳤다\n")
        check("사본(tree/) 파일이 바뀌면 check 가 잡는다", bool(check_folder(_args(fx, "c1-again").out)))
        _w(os.path.join(out1, TREE_DIR), "lib/feature/x/extra.dart", "// 끼워 넣은 파일\n")
        check("사본에 파일을 끼워 넣어도 check 가 잡는다", bool(check_folder(out1)))
        os.remove(os.path.join(out1, TREE_DIR, "lib/feature/x/extra.dart"))
        _w(out1, SECTIONS_NAME, (sec + "\n덧붙임\n") if sec else "x")
        check("case-sections.md 가 바뀌면 check 가 잡는다", bool(check_folder(out1)))
        _w(out1, SECTIONS_NAME, sec)
        tampered = dict(on_disk, ledger_fields=dict(lf, kind="change"))
        _w(out1, INPUT_NAME, json.dumps(tampered, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
        check("input.json 내용이 바뀌면(지문 불일치) check 가 잡는다", bool(check_folder(out1)))
        _w(out1, INPUT_NAME, raw1)
        check("되돌리면 check 가 다시 통과한다(앞의 빨강이 남은 흔적 때문이 아니다)", check_folder(out1) == [])
        check("깨끗한 트리가 그사이 더러워지면 verified_clean 입력의 check 가 잡는다",
              _dirty_then_check(clean, _args(fx, "c1-clean").out))

        # ── 명령행
        me = os.path.abspath(__file__)
        cli = lambda *x: subprocess.run([sys.executable, me, *x], capture_output=True, text=True, timeout=120)  # noqa: E731
        p = cli("build", "--case", "c1", "--ledger", fx["ledger"], "--base-sha", base, "--repo", wt,
                "--out", os.path.join(fx["rounds"], "cli"))
        check("명령행 build 는 0 이고 마지막 stdout 줄이 표지다", p.returncode == 0
              and bool(_MARKER.match((p.stdout.strip().splitlines() or [""])[-1])))
        p = cli("build", "--case", "c404", "--ledger", fx["ledger"], "--base-sha", base, "--repo", wt,
                "--out", os.path.join(fx["rounds"], "cli-x"))
        check("명령행 거부는 1 이다", p.returncode == 1)
        p = cli("build", "--case", "c1")
        check("필수 인자가 빠지면 사용법 오류(2)다", p.returncode == 2)
    except Exception as exc:  # noqa: BLE001 — 예상 밖 예외는 실패 한 건으로 세고 요약까지 간다
        check(f"자기검증 본문이 예외 없이 끝난다 ({type(exc).__name__}: {str(exc)[:160]})", False)
    finally:
        shutil.rmtree(sb, ignore_errors=True)

    MIN_CHECKS = 57  # 지금 실제 건수. 느슨하게 두면 검사 여럿이 사라져도 통과한다
    if ran[0] < MIN_CHECKS:
        fails.append(f"검사가 {ran[0]}건만 돌았다 — 최소 {MIN_CHECKS}건")
        print(f"   ✗ {fails[-1]}")
    print(f"[scenario_input] selftest {'FAIL' if fails else 'PASS'} ({len(fails)} 실패 · {ran[0]}건 돎, 최소 {MIN_CHECKS})")
    return 1 if fails else 0


def _dirty_then_check(clean, folder):
    p = os.path.join(clean, "lib", "feature", "x", "a.dart")
    with open(p, "a", encoding="utf-8") as fh:
        fh.write("// 나중에 더러워졌다\n")
    try:
        return bool(check_folder(folder))
    finally:
        git(clean, "checkout", "--", "lib/feature/x/a.dart")


# ---------------------------------------------------------------- 명령행
def main(argv=None):
    ap = argparse.ArgumentParser(prog="scenario_input", description="시나리오 저자 입력을 수정 이전 시점으로 고정한다")
    ap.add_argument("--selftest", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("build", help="입력 폴더(input.json·case-sections.md·읽기 루트)를 만든다")
    p.add_argument("--case", required=True)
    p.add_argument("--ledger", required=True)
    p.add_argument("--base-sha", required=True)
    p.add_argument("--repo", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--read-root")
    p = sub.add_parser("check", help="입력 폴더가 만든 그대로인지, scenarios.md 첫 줄이 그 표지인지 본다")
    p.add_argument("--input", required=True)
    p.add_argument("--scenarios")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.cmd:
        ap.error("하위 명령이 필요하다(자기검증은 --selftest)")
    try:
        if a.cmd == "build":
            obj, how = build(a)
            eprint(f"✓ [scenario_input] {a.case} — {'새로 만들었다' if how == 'new' else '같은 입력이 이미 있다'}: "
                   f"{os.path.abspath(a.out)} (읽기 루트 {obj['read_root']['mode']})")
            print(marker(obj))
            return 0
        folder = a.input if os.path.isdir(a.input) else os.path.dirname(os.path.abspath(a.input))
        probs = check_folder(folder)
        obj = None
        if not probs:
            with open(os.path.join(folder, INPUT_NAME), encoding="utf-8") as fh:
                obj = json.load(fh)
            if a.scenarios:
                try:
                    with open(a.scenarios, encoding="utf-8") as fh:
                        first = fh.readline().rstrip("\n")
                except OSError as exc:
                    probs.append(f"scenarios.md 를 못 읽었다: {a.scenarios} ({exc})")
                else:
                    if first != marker(obj):
                        probs.append(f"scenarios.md 첫 줄이 이 입력의 표지와 다르다 — 첫 줄 {first[:100]!r} · 표지 {marker(obj)}")
        for p in probs:
            print(f"  · {p}")
        print(f"[scenario_input] check {'FAIL' if probs else 'PASS'} — {folder}")
        if not probs:
            print(marker(obj))
        return 1 if probs else 0
    except Refuse as exc:
        eprint(f"⛔ [scenario_input] {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
