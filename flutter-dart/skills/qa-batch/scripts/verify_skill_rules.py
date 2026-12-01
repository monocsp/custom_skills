#!/usr/bin/env python3
"""verify_skill_rules.py — qa-batch 스킬 문서를 라우터와 references 로 나눠도 규칙이 사라지지 않았나 대조한다.

## 왜 이게 있나

qa-batch 의 SKILL.md 는 규칙과 그 규칙이 생긴 사고 경위를 한 파일에 담아 100KB 를 넘었다. 스킬을 부를 때마다
그 전부가 문맥에 들어온다. 라우터(SKILL.md)와 단계별 문서(references/*.md)로 나누면 한 단계에 읽는 양이 줄지만,
나누다가 규칙 한 줄이 빠져도 게이트는 초록이다. 이 파일이 그 구멍을 막는다.

규칙 목록은 `rule-anchors.json` 이 갖는다. 규칙마다 «그 규칙만 갖는 문장 조각»(앵커)과 그 앵커가 있어야 하는
문서(home)를 적는다. 문서를 옮기면 매니페스트의 home 도 같이 고쳐야 초록이 된다.

## 무엇을 보나

    ALIVE   앵커가 라우터와 references/*.md 어딘가에 있다. 경위 문서(history)는 빼고 본다 —
            규칙이 경위 이야기 속에만 남으면 규칙으로 읽히지 않는다.
    HOME    앵커가 선언한 문서(router 또는 references/<파일>)에 있다.
    ORPHAN  라우터의 reference 지도(<!-- refmap:begin --> 와 <!-- refmap:end --> 사이)에 없는 references 파일이
            없고, 지도와 문서가 가리키는 references 경로는 전부 실재한다.
    CONST   qa_case.py 의 B5 통과 조건 상수와 문서 문장 속 숫자가 같다. 대상 문장을 하나도 못 찾아도 빨강이다.
    LINK    라우터와 references/*.md(경위 문서 포함)의 상대 링크가 그 문서 자리 기준으로 실제 파일을 가리킨다.
            나누기 전 SKILL.md 자리 기준으로 쓴 링크(`../_shared/…`)를 references 로 옮기면 안 풀린다. 코드 블록과
            코드 조각 안의 링크 모양, URL, 문서 안 앵커(#…)는 세지 않는다.
    MANIFEST 매니페스트 자체가 온전하다(필수 칸, 중복 id, 너무 짧은 앵커, 없는 경위 표지, 최소 건수).

## 쓰기

    python3 .claude/skills/qa-batch/scripts/verify_skill_rules.py              # 0 초록 · 1 빨강 · 2 매니페스트를 못 읽음
    python3 .claude/skills/qa-batch/scripts/verify_skill_rules.py --selftest   # 합성 트리로 검사가 살아 있는지 + 실제 문서

## 못 보는 것

문장이 뜻을 유지했는지는 못 본다. 앵커 조각이 남아 있으면 뜻이 뒤집혀도 초록이다. 그 축은 사람의 검토가 맡는다.
"""
import ast
import json
import os
import re
import shutil
import sys
import tempfile
from urllib.parse import unquote

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(HERE)
MANIFEST_NAME = "rule-anchors.json"
REFMAP_BEGIN = "<!-- refmap:begin -->"
REFMAP_END = "<!-- refmap:end -->"

# 매니페스트의 규칙 수 하한. 규칙을 지우면서 매니페스트에서도 같이 지우면 ALIVE·HOME 이 초록이 된다 — 그 길을 막는다.
#   줄이려면 이 숫자도 같이 낮춰야 하고, 그건 사람이 리뷰에서 보는 변경이다.
MIN_RULES = 199               # 2026-11-25: +5 (D6 질문 창 금지 · D7 저자 질문 같은 페이지·build 는 add-block 전 · T11 추천값 진행 · I9 간단 확인 승인 · O25 세션 전환 함정).
#                               2026-11-06: +2 (같은 사건 중복 처리 표 · 질문 뒤 ack 와 wait 재걸기). 2026-10-18: +1 (D5 1단계 워커 로컬 실행 금지)
MIN_ANCHORS = 399             # also 조각까지 센 앵커 수. 라우터의 약속 한 줄(also)만 지워도 초록이 되지 않게 한다
#                               2026-11-25: +16 (새 규칙 다섯의 앵커 — D6 2 · D7 3 · T11 4 · I9 3 · O25 4. T1 은 앵커 수가 그대로다)
#                               2026-10-18: +2 (D5 1단계 워커 로컬 실행 금지 — 정본 문서 한 줄 · 라우터 약속 한 줄)
#                               2026-10-18: +4 (3라운드 격리 검증 D1·D2 — 표지 케이스 plan 교체 자리 · 머지 뒤 pull 금지)
MIN_CONSTANTS = 7             # 2026-10-18: +1 (N7 MAX_VERIFIERS — 케이스별 승인 인원 상한을 기본 인원과 따로 대조한다)
MIN_ANCHOR_CHARS = 6          # «B5» 같은 조각은 어디에나 있어 앵커 구실을 못 한다
MIN_SELFTEST_CHECKS = 49      # 자기검증 건수 하한(지금 실제 건수). 검사가 통째로 사라져도 초록이 되지 않게 한다


def norm(s):
    """대조용 정규화 — 줄머리 인용 표시(>)·강조(**)·백틱을 지우고 공백·줄바꿈을 한 칸으로 접는다.
    인용문이나 문단을 다시 감싸도 앵커가 산다."""
    s = re.sub(r"(?m)^[ \t]*>[ \t]?", "", s or "")
    s = s.replace("**", "").replace("`", "")
    return re.sub(r"\s+", " ", s).strip()


_REF_MENTION = re.compile(r"references/([A-Za-z0-9_-]+(?:\.[A-Za-z0-9]+)+)")
_OTHER_SKILL_PREFIX = re.compile(r"skills/([\w-]+)/$")


def _read_text(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return None


def ref_mentions(text, skill_name):
    """본문이 가리키는 이 스킬의 references 경로 → {파일 이름}. 다른 스킬의 references 는 세지 않는다."""
    out = set()
    for m in _REF_MENTION.finditer(text or ""):
        pm = _OTHER_SKILL_PREFIX.search(text[max(0, m.start() - 80):m.start()])
        if pm and pm.group(1) != skill_name:
            continue
        out.add(m.group(1))
    return out


_FENCE = re.compile(r"^\s*(```|~~~)")
_CODE_SPAN = re.compile(r"(`+)(?:(?!\1).)*?\1")
_INLINE_LINK = re.compile(r"!?\[(?:[^\]\\]|\\.)*\]\(\s*(<[^>]*>|[^()\s]+)(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)")
_REF_DEF = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*(<[^>]*>|\S+)")
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


def relative_links(text):
    """문서의 상대 링크 → [(줄 번호, 대상)]. 코드 블록·코드 조각 안의 링크 모양, URL(scheme:), 문서 안 앵커(#…)는 뺀다."""
    out, fence = [], None
    for i, line in enumerate((text or "").splitlines(), 1):
        m = _FENCE.match(line)
        if m:
            fence = None if fence == m.group(1) else (fence or m.group(1))
            continue
        if fence:
            continue
        prose = _CODE_SPAN.sub("", line)
        targets = [x.group(1) for x in _INLINE_LINK.finditer(prose)]
        d = _REF_DEF.match(prose)
        if d:
            targets.append(d.group(1))
        for t in targets:
            t = t[1:-1] if t.startswith("<") and t.endswith(">") else t
            if not t or t.startswith("#") or _SCHEME.match(t):
                continue
            out.append((i, t))
    return out


def link_target(doc_path, target):
    """링크 대상을 그 문서 자리 기준으로 푼 경로(조각 #… 과 %인코딩을 걷는다)."""
    return os.path.normpath(os.path.join(os.path.dirname(doc_path), unquote(target.split("#", 1)[0])))


def refmap_entries(router_text):
    """라우터의 reference 지도 → {파일 이름} 또는 None(표지가 없다)."""
    t = router_text or ""
    b, e = t.find(REFMAP_BEGIN), t.find(REFMAP_END)
    if b < 0 or e < 0 or e < b:
        return None
    return {m.group(1) for m in _REF_MENTION.finditer(t[b:e])}


def module_constants(path):
    """파이썬 파일의 모듈 수준 `이름 = 상수` 를 실행하지 않고 읽는다(ast). 못 읽으면 None."""
    src = _read_text(path)
    if src is None:
        return None
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return None
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) \
                and isinstance(node.value, ast.Constant) and isinstance(node.value.value, (int, bool)):
            out[node.targets[0].id] = node.value.value
    return out


def _load_manifest(path):
    text = _read_text(path)
    if text is None:
        return None, f"매니페스트를 읽지 못했다: {path}"
    try:
        m = json.loads(text)
    except ValueError as e:
        return None, f"매니페스트를 읽지 못했다(JSON 아님): {e}"
    if not isinstance(m, dict):
        return None, "매니페스트를 읽지 못했다(최상위가 객체가 아니다)"
    return m, None


def _incident_tags(history_text):
    """경위 문서의 항목 이름(`### G36 · …` · `### H1·M11 · …` · `### D1(날짜) · …`)."""
    tags = set()
    for line in (history_text or "").splitlines():
        if line.startswith("### "):
            head = re.sub(r"\(.*?\)", "", line[4:].split(" · ")[0])
            tags.update(t.strip() for t in head.split("·") if t.strip())
    return tags


def check_tree(root, manifest_path=None, min_rules=MIN_RULES, min_constants=MIN_CONSTANTS, min_anchors=MIN_ANCHORS,
               stats=None):
    """스킬 트리 하나를 대조해 [(분류, 메시지)] 를 낸다. 비면 초록이다. stats(dict)를 주면 대조한 건수를 채운다."""
    probs = []
    st = stats if stats is not None else {}
    st.update(rules=0, anchors=0, docs=0, refmap=0, patterns=0, matches=0, links=0)

    def bad(cat, msg):
        probs.append((cat, msg))

    root = os.path.abspath(root)
    skill_name = os.path.basename(root)
    man, err = _load_manifest(manifest_path or os.path.join(root, MANIFEST_NAME))
    if man is None:
        bad("MANIFEST", err)
        return probs

    router_rel = man.get("router") or "SKILL.md"
    ref_dir_rel = man.get("references_dir") or "references"
    history = set(man.get("history") or [])
    ref_dir = os.path.join(root, ref_dir_rel)

    # ── 문서 읽기: 라우터 + references/*.md. 경위 문서(history)는 따로 둔다.
    docs = {}
    router_text = _read_text(os.path.join(root, router_rel))
    if router_text is None:
        bad("MANIFEST", f"라우터를 읽지 못했다: {router_rel}")
        return probs
    docs["router"] = router_text
    on_disk = set()
    if os.path.isdir(ref_dir):
        for name in sorted(os.listdir(ref_dir)):
            p = os.path.join(ref_dir, name)
            if name.startswith(".") or not os.path.isfile(p):
                continue
            on_disk.add(name)
            if name.endswith(".md"):
                docs[f"{ref_dir_rel}/{name}"] = _read_text(p) or ""
    history_text = "\n".join(docs.get(h, "") for h in sorted(history))
    for h in sorted(history):
        if h not in docs:
            bad("MANIFEST", f"경위 문서가 없다: {h}")
    rule_docs = {k: norm(v) for k, v in docs.items() if k not in history}
    union = "\n".join(rule_docs.values())
    st["docs"] = len(rule_docs)

    # ── MANIFEST: 규칙 목록 자체
    rules = man.get("rules")
    if not isinstance(rules, list):
        bad("MANIFEST", "rules 가 목록이 아니다")
        rules = []
    if len(rules) < min_rules:
        bad("MANIFEST", f"규칙이 {len(rules)}건뿐이다 — 최소 {min_rules}건(규칙을 지우며 매니페스트에서도 지웠을 수 있다)")
    n_anchors = sum(1 + len(r.get("also") or []) for r in rules if isinstance(r, dict))
    st["rules"], st["anchors"] = len(rules), n_anchors
    if n_anchors < min_anchors:
        bad("MANIFEST", f"앵커가 {n_anchors}개뿐이다 — 최소 {min_anchors}개(also 조각을 지웠을 수 있다)")
    known_tags = _incident_tags(history_text)
    seen_ids, seen_anchors = set(), {}
    for i, r in enumerate(rules):
        if not isinstance(r, dict):
            bad("MANIFEST", f"rules[{i}] 가 객체가 아니다")
            continue
        rid = r.get("id") or f"rules[{i}]"
        for key in ("id", "rule", "anchor", "home", "enforced_by"):
            if not isinstance(r.get(key), str) or not r.get(key).strip():
                bad("MANIFEST", f"{rid}: «{key}» 칸이 비었다")
        if rid in seen_ids:
            bad("MANIFEST", f"{rid}: 같은 id 가 두 번 나온다")
        seen_ids.add(rid)
        for tag in r.get("incident") or []:
            if tag not in known_tags:
                bad("MANIFEST", f"{rid}: 경위 표지 {tag} 가 경위 문서의 항목에 없다")
        pairs = [(r.get("anchor"), r.get("home"))]
        for j, extra in enumerate(r.get("also") or []):
            if not isinstance(extra, dict):
                bad("MANIFEST", f"{rid}: also[{j}] 가 객체가 아니다")
                continue
            pairs.append((extra.get("anchor"), extra.get("home")))
        for anchor, home in pairs:
            if not isinstance(anchor, str) or not isinstance(home, str):
                continue
            a = norm(anchor)
            if len(a) < MIN_ANCHOR_CHARS:
                bad("MANIFEST", f"{rid}: 앵커가 너무 짧다({len(a)}자): {a!r}")
                continue
            if a in seen_anchors and seen_anchors[a] != rid:
                bad("MANIFEST", f"{rid}: 앵커가 {seen_anchors[a]} 와 같다 — 규칙마다 고유해야 한다: {a!r}")
            seen_anchors.setdefault(a, rid)
            if home in history:
                bad("MANIFEST", f"{rid}: home 이 경위 문서다 — 규칙은 경위 이야기 속에 두지 않는다: {home}")
                continue
            if home != "router" and home not in docs:
                bad("MANIFEST", f"{rid}: home 문서가 없다: {home}")
                continue
            # ALIVE — 어딘가에 살아 있나
            if a not in union:
                bad("ALIVE", f"{rid}: 앵커가 라우터와 references 어디에도 없다: {a!r}")
                continue
            # HOME — 선언한 자리에 있나
            if a not in rule_docs.get(home, ""):
                where = [k for k, v in rule_docs.items() if a in v]
                bad("HOME", f"{rid}: 앵커가 {home} 에 없다(지금 자리: {', '.join(where)}): {a!r}")

    # ── ORPHAN: 지도와 파일
    entries = refmap_entries(router_text)
    if entries is None:
        bad("ORPHAN", f"라우터에 reference 지도 표지({REFMAP_BEGIN} … {REFMAP_END})가 없다")
    else:
        st["refmap"] = len(entries)
        if not entries:
            bad("ORPHAN", "reference 지도가 비었다")
        for name in sorted(on_disk - entries):
            bad("ORPHAN", f"지도에 없는 references 파일이 있다: {ref_dir_rel}/{name}")
        for name in sorted(entries - on_disk):
            bad("ORPHAN", f"지도가 가리키는 파일이 없다: {ref_dir_rel}/{name}")
    for key, text in docs.items():
        for name in sorted(ref_mentions(text, skill_name) - on_disk):
            bad("ORPHAN", f"{key} 가 없는 references 경로를 가리킨다: {ref_dir_rel}/{name}")

    # ── LINK: 상대 링크가 그 문서 자리 기준으로 실제 파일을 가리키나(경위 문서도 본다)
    for key, text in docs.items():
        doc_path = os.path.join(root, router_rel if key == "router" else key)
        for line_no, target in relative_links(text):
            st["links"] += 1
            if not os.path.exists(link_target(doc_path, target)):
                where = os.path.relpath(link_target(doc_path, target), root)
                bad("LINK", f"{router_rel if key == 'router' else key}:{line_no}: 상대 링크 {target} 가 가리키는 파일이 없다"
                            f"(이 문서 자리에서 풀면 스킬 폴더 기준 {where})")

    # ── CONST: 상수와 문서 숫자
    consts = man.get("constants")
    if not isinstance(consts, list):
        bad("MANIFEST", "constants 가 목록이 아니다")
        consts = []
    if len(consts) < min_constants:
        bad("MANIFEST", f"상수 항목이 {len(consts)}건뿐이다 — 최소 {min_constants}건")
    cache = {}
    for i, c in enumerate(consts):
        if not isinstance(c, dict):
            bad("MANIFEST", f"constants[{i}] 가 객체가 아니다")
            continue
        cid = c.get("id") or f"constants[{i}]"
        name, src, kind = c.get("name"), c.get("source"), c.get("kind", "int")
        pats = c.get("patterns") or []
        if not name or not src or kind not in ("int", "flag") or not pats:
            bad("MANIFEST", f"{cid}: name·source·kind(int|flag)·patterns 가 다 있어야 한다")
            continue
        src_path = os.path.normpath(os.path.join(root, src))
        if src_path not in cache:
            cache[src_path] = module_constants(src_path)
        values = cache[src_path]
        if values is None:
            bad("CONST", f"{cid}: 상수 원본을 읽지 못했다: {src}")
            continue
        if name not in values:
            bad("CONST", f"{cid}: {src} 에 상수 {name} 가 없다")
            continue
        value = values[name]
        for p in pats:
            rx, where = (p or {}).get("re"), (p or {}).get("in", "skill")
            try:
                cre = re.compile(rx or "")
            except re.error as e:
                bad("MANIFEST", f"{cid}: 정규식이 깨졌다: {rx!r} ({e})")
                continue
            if kind == "int" and cre.groups != 1:
                bad("MANIFEST", f"{cid}: int 상수의 정규식은 숫자 묶음 하나를 가져야 한다: {rx!r}")
                continue
            if where == "skill":
                text = union
            else:
                raw = _read_text(os.path.normpath(os.path.join(root, where)))
                if raw is None:
                    bad("CONST", f"{cid}: 대조할 문서를 읽지 못했다: {where}")
                    continue
                text = norm(raw)
            found = list(cre.finditer(text))
            st["patterns"] += 1
            st["matches"] += len(found)
            if kind == "flag":
                if bool(value) and not found:
                    bad("CONST", f"{cid}: {name}={value} 인데 {where} 에 그 문장이 없다: {rx!r}")
                elif not bool(value) and found:
                    bad("CONST", f"{cid}: {name}={value} 인데 {where} 에 그 문장이 남았다: {found[0].group(0)!r}")
                continue
            if not found:
                bad("CONST", f"{cid}: {where} 에서 {name} 문장을 못 찾았다: {rx!r}")
                continue
            for m in found:
                if int(m.group(1)) != int(value):
                    bad("CONST", f"{cid}: {where} 의 «{m.group(0)}» 가 {name}={value} 와 다르다")
    return probs


def main(argv):
    if "--selftest" in argv:
        return selftest()
    root = SKILL_ROOT
    if "--root" in argv:
        root = argv[argv.index("--root") + 1]
    stats = {}
    probs = check_tree(root, stats=stats)
    for cat, msg in probs:
        print(f"{cat:8} {msg}")
    print(f"규칙 {stats.get('rules', 0)}건 · 앵커 {stats.get('anchors', 0)}개 · 문서 {stats.get('docs', 0)}개 · "
          f"지도 {stats.get('refmap', 0)}개 · 링크 {stats.get('links', 0)}개 · 상수 문장 패턴 {stats.get('patterns', 0)}개(찾은 문장 {stats.get('matches', 0)}개)")
    if any(cat == "MANIFEST" and "읽지 못했다" in msg for cat, msg in probs):
        print("FAIL — 매니페스트를 읽지 못했다")
        return 2
    print("FAIL" if probs else "PASS")
    return 1 if probs else 0


# ───────────────────────────── 자기검증 ─────────────────────────────

_ROUTER = """---
name: qa-batch
description: 합성 라우터
---
# 합성 라우터

> 정책: **원장에 쓰는 것은 오케스트레이터 하나다.** 서브에이전트는 원장을 쓰지 않는다.
> 본문의 «경위 G13» 같은 표지는 `references/incidents.md` 의 항목 이름이다.

B5 는 `runtime-qa-verifier` ≥3 이 돈다. 옛 케이스는 HIGH 0 인 라운드 **2연속**, 새 케이스는 고친 뒤 기기 라운드가 있어야 한다.
단계에 들어가면 먼저 `references/stage.md` 를 읽는다.
결정은 [결정 페이지](../_shared/decision-page.md) 로 올린다.

<!-- refmap:begin -->
| 문서 | 담은 것 |
|---|---|
| `references/stage.md` | 단계 절차 |
| `references/incidents.md` | 사고 경위 |
| `references/data.json` | 기준값 |
<!-- refmap:end -->
"""

_STAGE = """# 합성 단계 문서

이 문서의 «경위 G13» 같은 표지는 `references/incidents.md` 의 항목 이름이다.

⚠️ **게이트를 내기 전에 원장 스크립트 판을 맞춘다**(경위 G13). 판이 다르면 게이트를 부르지 않는다.
격리 검증자 증거 3명을 먼저 건다. 3라운드에 못 채우면 사람이 닫는다.
여러 묶음의 결정은 [결정 페이지](../../_shared/decision-page.md) 하나로 모은다.
"""

_INCIDENTS = """# 합성 경위

### G13 · 옛 base 에서 잘린 트리

원장 스크립트가 구버전이었다. 게이트를 내기 전에 원장 스크립트 판을 맞춘다 는 이 사고에서 나왔다.
"""

_QA_CASE = """MAX_VERIFY_ROUNDS = 3
REQUIRED_VERIFIERS = 3
REQUIRED_CLEAN_STREAK = 2
REQUIRE_DEVICE_AFTER_FIX = True
"""

_LOOP_SKILL = """# 합성 qa-defect-loop
새 케이스는 라운드마다 격리 검증자 3명이 돈다.
"""


def _manifest():
    return {
        "schema_version": 1,
        "router": "SKILL.md",
        "references_dir": "references",
        "history": ["references/incidents.md"],
        "rules": [
            {"id": "K1", "rule": "원장은 오케스트레이터만 쓴다", "anchor": "원장에 쓰는 것은 오케스트레이터 하나다",
             "home": "router", "enforced_by": "약속"},
            {"id": "G3", "rule": "게이트 전에 원장 스크립트 판을 맞춘다", "anchor": "게이트를 내기 전에 원장 스크립트 판을 맞춘다",
             "home": "references/stage.md", "enforced_by": "gate_batch.py", "incident": ["G13"],
             "also": [{"anchor": "판이 다르면 게이트를 부르지 않는다", "home": "references/stage.md"}]},
            {"id": "W1", "rule": "단계 문서를 먼저 읽는다", "anchor": "단계에 들어가면 먼저 references/stage.md 를 읽는다",
             "home": "router", "enforced_by": "약속"},
        ],
        "constants": [
            {"id": "N1", "name": "REQUIRED_VERIFIERS", "source": "../qa-defect-loop/scripts/qa_case.py", "kind": "int",
             "patterns": [{"re": r"runtime-qa-verifier ≥\s*(\d+)", "in": "skill"},
                          {"re": r"격리 검증자 증거 (\d+)명", "in": "skill"},
                          {"re": r"라운드마다 격리 검증자 (\d+)명", "in": "../qa-defect-loop/SKILL.md"}]},
            {"id": "N2", "name": "REQUIRED_CLEAN_STREAK", "source": "../qa-defect-loop/scripts/qa_case.py", "kind": "int",
             "patterns": [{"re": r"HIGH 0 인 라운드 (\d+)연속", "in": "skill"}]},
            {"id": "N4", "name": "MAX_VERIFY_ROUNDS", "source": "../qa-defect-loop/scripts/qa_case.py", "kind": "int",
             "patterns": [{"re": r"(\d+)라운드에 못 채우면", "in": "skill"}]},
            {"id": "N6", "name": "REQUIRE_DEVICE_AFTER_FIX", "source": "../qa-defect-loop/scripts/qa_case.py", "kind": "flag",
             "patterns": [{"re": r"고친 뒤 기기 라운드", "in": "skill"}]},
        ],
    }


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _make_tree(base):
    skill = os.path.join(base, "skills", "qa-batch")
    _write(os.path.join(skill, "SKILL.md"), _ROUTER)
    _write(os.path.join(skill, "references", "stage.md"), _STAGE)
    _write(os.path.join(skill, "references", "incidents.md"), _INCIDENTS)
    _write(os.path.join(skill, "references", "data.json"), "{}\n")
    _write(os.path.join(base, "skills", "qa-defect-loop", "scripts", "qa_case.py"), _QA_CASE)
    _write(os.path.join(base, "skills", "qa-defect-loop", "SKILL.md"), _LOOP_SKILL)
    _write(os.path.join(base, "skills", "_shared", "decision-page.md"), "# 합성 결정 페이지\n")
    _write(os.path.join(skill, MANIFEST_NAME), json.dumps(_manifest(), ensure_ascii=False, indent=1))
    return skill


def selftest():
    fails, ran = [], [0]

    def check(name, cond):
        ran[0] += 1
        if not cond:
            fails.append(name)
            print(f"   ✗ {name}")

    tmp = tempfile.mkdtemp(prefix="verify-skill-rules-")
    try:
        base_root = _make_tree(os.path.join(tmp, "base"))
        n = [0]

        def case(label, expect, mutate=None, want_msg=None):
            """기준 트리를 복사해 mutate 를 적용하고 대조한다. expect 는 'green' 이거나 빨개져야 할 분류 이름."""
            n[0] += 1
            d = os.path.join(tmp, f"c{n[0]}")
            shutil.copytree(os.path.join(tmp, "base"), d)
            skill = os.path.join(d, "skills", "qa-batch")
            if mutate:
                mutate(skill)
            probs = check_tree(skill, min_rules=3, min_constants=4, min_anchors=4)   # 기준 트리의 건수 그대로
            if expect == "green":
                ok = probs == []
            else:
                ok = any(c == expect and (want_msg is None or want_msg in m) for c, m in probs)
            check(f"{label} — 기대 {expect}, 결과 {[c for c, _ in probs] or 'green'}", ok)
            if not ok and probs:
                for c, m in probs[:4]:
                    print(f"      {c}: {m}")

        def edit(rel, old, new):
            def f(skill):
                p = os.path.join(skill, rel)
                t = _read(p)
                assert old in t, (rel, old)
                _write(p, t.replace(old, new))
            return f

        def edit_manifest(fn):
            def f(skill):
                p = os.path.join(skill, MANIFEST_NAME)
                m = json.loads(_read(p))
                fn(m)
                _write(p, json.dumps(m, ensure_ascii=False, indent=1))
            return f

        def both(*fs):
            def f(skill):
                for g in fs:
                    g(skill)
            return f

        print("[1] 기준 트리")
        case("손대지 않은 합성 트리는 초록", "green")

        print("[2] 동치 리팩터 — 초록이어야 한다")
        case("앵커 문장을 줄바꿈으로 다시 감쌌다", "green",
             edit("SKILL.md", "원장에 쓰는 것은 오케스트레이터 하나다.", "원장에 쓰는 것은\n> 오케스트레이터 하나다."))
        case("앵커 일부에 강조와 백틱을 더했다", "green",
             edit("references/stage.md", "판이 다르면 게이트를 부르지 않는다", "판이 다르면 **게이트를** `부르지` 않는다"))
        case("규칙 문단을 라우터에서 reference 로 옮기고 home 을 고쳤다", "green",
             both(edit("SKILL.md", "단계에 들어가면 먼저 `references/stage.md` 를 읽는다.\n", ""),
                  edit("references/stage.md", "# 합성 단계 문서\n",
                       "# 합성 단계 문서\n\n단계에 들어가면 먼저 `references/stage.md` 를 읽는다.\n"),
                  edit_manifest(lambda m: m["rules"][2].update(home="references/stage.md"))))
        case("≥ 와 숫자 사이에 공백을 넣었다", "green", edit("SKILL.md", "≥3", "≥ 3"))

        print("[3] ALIVE — 앵커가 사라지면 빨강")
        case("라우터에서 정책 문장을 지웠다", "ALIVE",
             edit("SKILL.md", "원장에 쓰는 것은 오케스트레이터 하나다.", "원장은 아무나 쓴다."))
        case("규칙을 경위 문서 안에만 남겼다(경위 문서는 세지 않는다)", "ALIVE",
             edit("references/stage.md", "⚠️ **게이트를 내기 전에 원장 스크립트 판을 맞춘다**(경위 G13). ", ""))
        case("also 앵커만 지웠다", "ALIVE", edit("references/stage.md", "판이 다르면 게이트를 부르지 않는다.", ""))
        case("리팩터한(줄바꿈한) 앵커 안의 낱말을 바꿨다", "ALIVE",
             edit("SKILL.md", "원장에 쓰는 것은 오케스트레이터 하나다.", "원장에 쓰는 것은\n> 오케스트레이터 여럿이다."))

        print("[4] HOME — 선언한 자리에 없으면 빨강")
        case("앵커를 다른 문서로 옮기고 home 은 그대로 뒀다", "HOME",
             both(edit("SKILL.md", "단계에 들어가면 먼저 `references/stage.md` 를 읽는다.\n", ""),
                  edit("references/stage.md", "# 합성 단계 문서\n",
                       "# 합성 단계 문서\n\n단계에 들어가면 먼저 `references/stage.md` 를 읽는다.\n")))
        case("home 을 없는 문서로 적었다", "MANIFEST",
             edit_manifest(lambda m: m["rules"][0].update(home="references/nope.md")))
        case("home 을 경위 문서로 적었다", "MANIFEST",
             edit_manifest(lambda m: m["rules"][0].update(home="references/incidents.md")))

        print("[5] ORPHAN — 지도와 파일이 어긋나면 빨강")
        case("지도에 없는 references 파일을 더했다", "ORPHAN",
             lambda s: _write(os.path.join(s, "references", "extra.md"), "# 아무도 안 가리킨다\n"))
        case("지도가 가리키는 파일을 지웠다", "ORPHAN", lambda s: os.remove(os.path.join(s, "references", "data.json")))
        case("지도 표지를 지웠다", "ORPHAN", edit("SKILL.md", "<!-- refmap:begin -->\n", ""))
        case("지도를 비웠다", "ORPHAN",
             edit("SKILL.md", "| `references/stage.md` | 단계 절차 |\n| `references/incidents.md` | 사고 경위 |\n"
                              "| `references/data.json` | 기준값 |\n", ""))
        case("본문이 없는 references 경로를 가리킨다", "ORPHAN",
             edit("references/stage.md", "격리 검증자", "`references/ghost.md` 를 보고 격리 검증자"))
        case("다른 스킬의 references 경로는 세지 않는다", "green",
             edit("references/stage.md", "격리 검증자", "`.claude/skills/qa-defect-repro/references/ghost.md` 를 보고 격리 검증자"))

        print("[6] CONST — 상수와 문서 숫자가 갈리면 빨강")
        loop_case = os.path.join("..", "qa-defect-loop", "scripts", "qa_case.py")
        case("qa_case.py 의 REQUIRED_VERIFIERS 를 4 로 바꿨다", "CONST",
             edit(loop_case, "REQUIRED_VERIFIERS = 3", "REQUIRED_VERIFIERS = 4"))
        case("문서의 검증자 수를 4 로 바꿨다", "CONST", edit("references/stage.md", "증거 3명", "증거 4명"))
        case("다른 스킬 문서의 검증자 수를 2 로 바꿨다", "CONST",
             edit(os.path.join("..", "qa-defect-loop", "SKILL.md"), "검증자 3명", "검증자 2명"))
        case("상수 문장을 통째로 지웠다(대상 없음)", "CONST", edit("references/stage.md", "3라운드에 못 채우면 사람이 닫는다.", ""))
        case("qa_case.py 에서 상수를 지웠다", "CONST", edit(loop_case, "REQUIRED_CLEAN_STREAK = 2\n", ""))
        case("flag 상수가 True 인데 문장이 없다", "CONST", edit("SKILL.md", "고친 뒤 기기 라운드가 있어야 한다", "더 할 것이 없다"))
        case("flag 상수를 False 로 바꿨는데 문장이 남았다", "CONST",
             edit(loop_case, "REQUIRE_DEVICE_AFTER_FIX = True", "REQUIRE_DEVICE_AFTER_FIX = False"))
        case("flag 상수를 False 로 바꾸고 문장도 지웠다", "green",
             both(edit(loop_case, "REQUIRE_DEVICE_AFTER_FIX = True", "REQUIRE_DEVICE_AFTER_FIX = False"),
                  edit("SKILL.md", "고친 뒤 기기 라운드가 있어야 한다", "더 할 것이 없다")))

        print("[7] MANIFEST — 매니페스트가 비거나 깨지면 빨강")
        case("규칙을 매니페스트에서 지웠다(하한 아래)", "MANIFEST", edit_manifest(lambda m: m.update(rules=m["rules"][:1])))
        case("상수 항목을 지웠다(하한 아래)", "MANIFEST", edit_manifest(lambda m: m.update(constants=m["constants"][:1])))
        case("also 조각을 매니페스트에서 지웠다(앵커 하한 아래)", "MANIFEST", edit_manifest(lambda m: m["rules"][1].pop("also")))
        case("같은 id 를 두 번 적었다", "MANIFEST",
             edit_manifest(lambda m: m["rules"].append(dict(m["rules"][0], anchor="서브에이전트는 원장을 쓰지 않는다"))))
        case("너무 짧은 앵커를 적었다", "MANIFEST", edit_manifest(lambda m: m["rules"][0].update(anchor="원장")))
        case("경위 문서에 없는 표지를 적었다", "MANIFEST", edit_manifest(lambda m: m["rules"][1].update(incident=["G99"])))
        case("enforced_by 를 비웠다", "MANIFEST", edit_manifest(lambda m: m["rules"][0].update(enforced_by="")))
        case("같은 앵커를 두 규칙에 적었다", "MANIFEST",
             edit_manifest(lambda m: m["rules"].append(dict(m["rules"][0], id="K9"))))
        case("매니페스트가 JSON 이 아니다", "MANIFEST", lambda s: _write(os.path.join(s, MANIFEST_NAME), "{ 깨짐"))
        case("매니페스트 파일이 없다", "MANIFEST", lambda s: os.remove(os.path.join(s, MANIFEST_NAME)))
        case("정규식에 숫자 묶음이 없다", "MANIFEST",
             edit_manifest(lambda m: m["constants"][0]["patterns"][0].update(re="runtime-qa-verifier")))

        print("[8] LINK — 상대 링크가 그 문서 자리에서 안 풀리면 빨강")
        st = {}
        check_tree(base_root, min_rules=3, min_constants=4, min_anchors=4, stats=st)
        check(f"기준 트리의 상대 링크 2개를 다 셌다(센 수 {st.get('links')}) — 0 이면 검출기가 꺼진 것이다",
              st.get("links") == 2)
        case("라우터 자리 기준 링크(../_shared/…)를 references 로 그대로 옮겼다", "LINK",
             edit("references/stage.md", "](../../_shared/decision-page.md)", "](../_shared/decision-page.md)"),
             want_msg="references/stage.md:")
        case("라우터 링크가 없는 파일을 가리킨다", "LINK",
             edit("SKILL.md", "](../_shared/decision-page.md)", "](../_shared/gone.md)"), want_msg="SKILL.md:")
        case("링크가 가리키던 파일을 지웠다", "LINK",
             lambda s: os.remove(os.path.join(s, "..", "_shared", "decision-page.md")))
        case("경위 문서의 깨진 링크도 잡는다", "LINK",
             edit("references/incidents.md", "원장 스크립트가 구버전이었다.", "원장 스크립트가 구버전이었다([판](../gone.md))."),
             want_msg="references/incidents.md:")
        case("참조식 링크 정의도 본다", "LINK",
             edit("references/stage.md", "# 합성 단계 문서\n", "# 합성 단계 문서\n\n[판]: ../gone.md\n"))
        case("코드 블록과 코드 조각 안의 링크 모양은 세지 않는다", "green",
             edit("references/stage.md", "# 합성 단계 문서\n",
                  "# 합성 단계 문서\n\n```\n[x](../gone.md)\n```\n`[y](../gone.md)` 는 예시다.\n"))
        case("URL·문서 안 앵커·조각이 붙은 링크·꺾쇠 링크는 초록", "green",
             edit("references/stage.md", "# 합성 단계 문서\n",
                  "# 합성 단계 문서\n\n[u](https://example.com/x.md) [a](#절) "
                  "[f](../../_shared/decision-page.md#q) [l](<../../_shared/decision-page.md>)\n"))

        print("[9] 실제 qa-batch 문서")
        real = check_tree(SKILL_ROOT)
        check("실제 qa-batch 문서가 초록이다", real == [])
        for c, m in real[:20]:
            print(f"      {c}: {m}")
        try:
            man = json.loads(_read(os.path.join(SKILL_ROOT, MANIFEST_NAME)))
        except (OSError, ValueError):
            man = {}
        check(f"실제 매니페스트 규칙이 {MIN_RULES}건 이상이다", len(man.get("rules") or []) >= MIN_RULES > 0)
        check(f"실제 매니페스트 상수 항목이 {MIN_CONSTANTS}건 이상이다",
              len(man.get("constants") or []) >= MIN_CONSTANTS > 0)
        check(f"실제 매니페스트 앵커가 {MIN_ANCHORS}개 이상이다",
              sum(1 + len(r.get("also") or []) for r in man.get("rules") or []) >= MIN_ANCHORS > 0)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    if ran[0] < MIN_SELFTEST_CHECKS or MIN_SELFTEST_CHECKS <= 0:
        fails.append(f"검사가 {ran[0]}건만 돌았다 — 최소 {MIN_SELFTEST_CHECKS}건")
    print(f"[verify_skill_rules] selftest {'FAIL' if fails else 'PASS'} "
          f"({len(fails)} 실패 · {ran[0]}건 돎, 최소 {MIN_SELFTEST_CHECKS})")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
