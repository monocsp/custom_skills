#!/usr/bin/env python3
"""plan_batches — 선스캔 결과를 충돌 그래프로 묶어 «머지 순서가 있는 묶음 계획» 을 만든다.

왜 스크립트인가: 「같은 파일을 건드리는 케이스는 같은 브랜치로」 를 눈으로 하면 반드시 샌다.
A와 B가 겹치고 B와 C가 겹치는데 A와 C는 안 겹치는 경우(연결 성분) 사람은 A|BC 로 가르고,
그렇게 갈라 놓은 두 브랜치는 머지할 때 같은 파일에서 충돌한다. 충돌은 «나중에» 나오므로
그때는 이미 게이트를 두 번 태운 뒤다. 그래서 묶기는 손이 아니라 union-find 가 한다.

계약 정본 = docs/renew-guide/qa-cases/qa-batch-build-spec.md §1-1(입력) · §1-2(출력).
`--print-contract` 로 이 스크립트가 실제로 읽고 쓰는 키 집합을 찍어 볼 수 있다.

  python3 plan_batches.py --in <prescan.json|-> [--out plan.json] [--now <ISO8601>]
                          [--branch-prefix fix/qa-] [--exclude <case_id>[:<why>]]
                          [--depends <child_case>:<parent_case>]
                          [--isolate <case_id>[:<why>]]
  python3 plan_batches.py --selftest
  python3 plan_batches.py --print-contract

exit: 0 계획을 냈다 · 1 입력이 계약을 어겼다(중복 id·순환·형 오류 — 아무것도 안 낸다) · 2 사용법

⚠️ **모른다고 남과 합치지 않는다.** `files: []`(선스캔이 「건드릴 파일 없음」 이라고 판단)는
   단독 묶음으로 뗀다. 합치면 그 케이스가 실제로 건드리는 파일이 남의 묶음과 겹쳐도 드러나지
   않는다 — 충돌을 숨기는 쪽이 갈라 두는 쪽보다 비싸다.

⚠️ **오라클은 엄한 쪽이 이긴다.** 묶음 안에 `device` 가 하나라도 있으면 묶음은 `device` 다.
   반대로 접으면 기기를 안 거치고 닫히는 케이스가 생긴다(빌드섹 §3-7).
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import sys

# ------------------------------------------------------------------ 계약
INPUT_KEYS = {
    "case_id": "필수. 원장의 케이스 id",
    "files": "필수. 레포 루트 기준 상대경로 배열. 빈 배열 = 「건드릴 파일 없음」 → 단독 묶음",
    "oracle": '"test" | "device". 빠지거나 알 수 없으면 "device"(fail-open 방지)',
    "oracle_why": "선택. 오라클을 그렇게 정한 이유(계획에 그대로 싣지 않고 사람이 읽는다)",
    "confidence": '"high" | "low". high 가 아니면 needs_review 로 센다',
    "depends_on": "선택(확장). 먼저 머지돼야 하는 케이스 id 배열 — 묶음 의존으로 옮긴다",
    "skip_why": "선택(확장). 값이 있으면 계획에 안 넣고 unbatched 로 뗀다",
}
OUTPUT_KEYS = {
    "generated_at": "ISO8601(+09:00)",
    "batches[].order": "1부터. 머지 순서. depends_on 은 반드시 자기보다 작다",
    "batches[].branch": "fix/qa-<주제>. 중복 없음",
    "batches[].cases": "case_id 배열(문자열)",
    "batches[].files": "묶음이 건드리는 파일 합집합(정렬)",
    "batches[].oracle": '"test" | "device" — 멤버 중 하나라도 device 면 device',
    "batches[].depends_on": "먼저 머지돼야 하는 묶음의 order 배열(오름차순)",
    "batches[].note": "사람이 읽는 한 줄",
    "batches[].needs_review": "bool — 이 묶음에 confidence!=high 인 케이스가 있나(§1-1)",
    "batches[].needs_review_cases": "그 케이스 id 배열(빈 배열은 truthy 라 bool 을 따로 둔다)",
    "unbatched[].case_id": "계획에 못 넣은 케이스",
    "unbatched[].why": "왜 못 넣었나",
}

CLI_FLAGS = {
    "--exclude <case>[:<why>]": "계획에서 빼고 unbatched 로 뗀다(사유가 unbatched[].why 로 간다)",
    "--depends <나중>:<먼저>": "케이스 사이 머지 선후 — 묶음 depends_on 으로 옮긴다",
    "--isolate <case>[:<why>]": ("파일이 겹쳐도 단독 묶음으로 뗀다. 겹치는 상대 묶음이 "
                                 "먼저 머지되도록 depends_on 이 자동으로 붙고, 사유는 note 에 남는다"),
}

ORACLES = ("test", "device")
DEFAULT_PREFIX = "fix/qa-"
KST = _dt.timezone(_dt.timedelta(hours=9))


class ContractError(Exception):
    """입력이 §1-1 계약을 어겼다. 부분 계획을 내지 않고 통째로 거부한다."""


# ------------------------------------------------------------------ 입력
def load_cases(text: str, source: str) -> list:
    """JSON 배열 · `{"cases": [...]}` · JSONL 셋 다 받는다(선스캔 에이전트 N개의 출력을 그대로
    이어 붙이면 JSONL 이 되기 때문)."""
    stripped = text.strip()
    if not stripped:
        raise ContractError(f"{source}: 입력이 비었다")
    try:
        data = json.loads(stripped)
    except json.JSONDecodeError:
        rows = []
        for lineno, line in enumerate(stripped.splitlines(), 1):
            line = line.strip()
            if not line or line.startswith("//"):
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ContractError(f"{source}:{lineno}: JSON 도 JSONL 도 아니다 — {exc}") from None
        return rows
    if isinstance(data, dict):
        # ⚠️ 케이스가 **한 건뿐인 JSONL** 은 json.loads 가 그냥 객체로 읽는다(줄이 하나라
        #    배열 괄호가 없다). 예전엔 그걸 「'cases' 키가 없는 객체」로 거부해서, 선스캔
        #    에이전트 하나만 돌린 회차가 손으로 `[ … ]` 를 씌워야 했다(G35 · 2026-09-22).
        #    그래서 «케이스 한 건» 의 표식인 `case_id` 가 있으면 한 줄짜리 JSONL 로 읽는다.
        #    묶음 판정은 `case_id` 없이는 아무것도 못 하므로, 이 표식이 없는 객체는 여전히
        #    거부한다 — 「무엇을 줬는지 모르겠다」와 「케이스 한 건이다」가 같은 색이면 안 된다.
        if "case_id" in data:
            return [data]
        data = data.get("cases", data.get("prescan"))
        if data is None:
            raise ContractError(f"{source}: 객체를 줬으면 'cases' 키가 있어야 한다"
                                "(케이스 한 건이면 'case_id' 를 가진 객체 그대로도 된다)")
    if not isinstance(data, list):
        raise ContractError(f"{source}: 배열이어야 한다(받은 것: {type(data).__name__})")
    return data


def norm_path(raw: str) -> str:
    """경로 표기를 접는다 — `./a`·`a//b`·`a/b/` 가 같은 자리를 가리키게."""
    p = raw.strip().replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    p = re.sub(r"/{2,}", "/", p).rstrip("/")
    return p


def is_ancestor(parent: str, child: str) -> bool:
    """`lib/feature/mypage` 가 `lib/feature/mypage/ui/a.dart` 의 상위인가.

    ⚠️ 문자열 prefix 로 보면 `lib/feature/mypage` 가 `lib/feature/mypage_extra/a.dart` 를
       삼킨다. 경로 요소 단위로 본다."""
    if parent == child:
        return False
    pc, cc = parent.split("/"), child.split("/")
    return len(pc) < len(cc) and cc[:len(pc)] == pc


def parse_case(raw, index: int) -> dict:
    where = f"[{index}]"
    if not isinstance(raw, dict):
        raise ContractError(f"{where}: 케이스는 객체여야 한다(받은 것: {type(raw).__name__})")
    cid = raw.get("case_id")
    if not isinstance(cid, str) or not cid.strip():
        raise ContractError(f"{where}: case_id 가 비었다")
    cid = cid.strip()

    warnings = []
    has_files = "files" in raw
    files = []
    if has_files:
        fv = raw["files"]
        if fv is None:
            has_files = False          # null 은 «답 안 함» — 키가 없는 것과 같게 본다
        elif not isinstance(fv, list):
            # 문자열을 받아 글자 단위로 펼치면 묶음이 조용히 엉킨다. 거부가 낫다.
            raise ContractError(f"{where} {cid}: files 는 배열이어야 한다(받은 것: {type(fv).__name__})")
        else:
            for item in fv:
                if not isinstance(item, str) or not item.strip():
                    raise ContractError(f"{where} {cid}: files 항목은 빈 문자열이 아닌 문자열이어야 한다")
                p = norm_path(item)
                if p.startswith("/") or p.startswith("../") or p == "..":
                    raise ContractError(f"{where} {cid}: files 는 레포 루트 기준 상대경로여야 한다 — {item}")
                # ⚠️ 글롭은 **거부**한다(2026-09-17). 받아 주면 조용히 fail-open 이 된다 —
                #   `lib/feature/x/**` 는 리터럴 경로로 들어와 `lib/feature/x/ui/p.dart` 와
                #   상하위로 안 이어지고(is_ancestor 는 경로 요소 비교다), 같은 파일을 만지는 두
                #   케이스가 **다른 묶음·다른 브랜치**로 갈린다. 이 스크립트가 존재하는 단 하나의
                #   이유를 못 막고, 실패는 5단계 머지 충돌로야 드러난다.
                #   펼치지 않고 거부하는 이유: 계약이 «레포 체크아웃이 있다» 를 전제하지 않는다.
                #   qa-prescan.md 도 「글롭은 거부된다」고 이미 가르치고 있었다(문서만 맞고 코드가 달랐다).
                if any(ch in p for ch in "*?[]"):
                    raise ContractError(
                        f"{where} {cid}: files 에 글롭을 쓰지 마라 — {item}. "
                        "디렉토리(`lib/feature/x`)나 파일 경로를 그대로 줘라. "
                        "글롭은 겹침 판정을 조용히 비껴간다.")
                if p and p not in files:
                    files.append(p)

    oracle = raw.get("oracle")
    if oracle not in ORACLES:
        warnings.append(f"{cid}: oracle 이 {oracle!r} 라 device 로 둔다(기본값)")
        oracle = "device"

    confidence = raw.get("confidence")
    if confidence not in ("high", "low"):
        warnings.append(f"{cid}: confidence 가 {confidence!r} 라 low 로 둔다(needs_review)")
        confidence = "low"

    deps = raw.get("depends_on") or []
    if not isinstance(deps, list) or any(not isinstance(d, str) for d in deps):
        raise ContractError(f"{where} {cid}: depends_on 은 case_id 문자열 배열이어야 한다")

    skip_why = raw.get("skip_why")
    if skip_why is not None and not isinstance(skip_why, str):
        raise ContractError(f"{where} {cid}: skip_why 는 문자열이어야 한다")

    return {
        "case_id": cid,
        "files": files,
        "has_files": has_files,
        "oracle": oracle,
        "oracle_why": raw.get("oracle_why") or "",
        "confidence": confidence,
        "depends_on": [d.strip() for d in deps if d.strip()],
        "skip_why": (skip_why or "").strip() or None,
        "index": index,
        "warnings": warnings,
    }


# ------------------------------------------------------------------ 묶기
class UnionFind:
    def __init__(self, n: int):
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


# ⚠️ 끝의 `(?:/|$)` 를 빼지 마라. 선스캔은 «이 기능 전체» 를 `lib/feature/app_info` 로 내는데
#    정규화가 끝 슬래시를 떼므로, `/` 만 받으면 **그 케이스의 주 기능이 통째로 안 보인다.**
#    2026-09-18 실측: app_info 디렉토리 + signup 파일 1개짜리 케이스가 `fix/qa-signup` 이 됐다.
FEATURE_RE = re.compile(r"^(?:lib|test|integration_test)/feature/([a-z0-9_]+)(?:/|$)")

# 「공용을 건드리는 묶음이 먼저 간다」(references/batching.md §5)를 판정하는 자리들.
# ⚠️ 끝 슬래시 **없이** 적는다. norm_path() 가 끝 슬래시를 떼므로, 선스캔이 「이 층 전체」를
#    `lib/core` 로 내면 접두 `"lib/core/"` 로는 **안 잡힌다** — FEATURE_RE 가 `(?:/|$)` 로 고친
#    것과 같은 결함이다(2026-09-18 감사가 쌍둥이로 잡았다).
COMMON_ROOTS = ("lib/design_system", "lib/core", "lib/app", "lib/l10n", "assets/i18n")


def is_common_path(f: str) -> bool:
    """그 경로가 공용 자리인가 — 그 자리 자체이거나 그 아래이거나."""
    return any(f == r or f.startswith(r + "/") for r in COMMON_ROOTS)
DATE_PREFIX_RE = re.compile(r"^\d{6}-")


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return re.sub(r"-{2,}", "-", s)


def topic_of(cases: list, files: list) -> str:
    """브랜치 이름의 «주제» — 파일이 알려 주면 기능명, 아니면 케이스 id 에서 뽑는다."""
    # 등장 순서가 아니라 **파일 수**로 고른다(동수면 먼저 나온 쪽). 곁가지 파일 하나가 주제를
    # 가져가는 것을 막는다 — 실측: app_info 디렉토리 vs signup 파일 1개.
    seen, weight = [], {}
    for f in files:
        m = FEATURE_RE.match(f)
        if not m:
            continue
        k = m.group(1)
        if k not in weight:
            seen.append(k)
            weight[k] = 0
        weight[k] += 1
    feats = sorted(seen, key=lambda k: (-weight[k], seen.index(k)))
    # ⚠️ **기능이 흩어졌고** 공용 파일이 더 많으면 공용이 주제다. feature/ 만 세면 design_system
    #    10개 · notification 2 · auth 1 · bag 1 · gallery_picker 1 인 묶음이 `notification-auth-…`
    #    이 된다 — 주제가 곁가지로 간다(2026-09-18 run D).
    #    ⚠️ 「흩어졌다」를 셋 이상으로 잡는 이유: 둘이면 대개 주·부가 뚜렷해서 기능 이름이 맞다
    #    (실측 260904 = app_info 디렉토리 + signup 파일 1개 + core 1 + design_system 2 → `app-info-signup`).
    common_n = sum(1 for f in files if is_common_path(f))
    if common_n and len(feats) >= 3 and common_n > sum(weight.values()):
        roots = []
        for f in files:
            for r in COMMON_ROOTS:
                if (f == r or f.startswith(r + "/")) and r not in roots:
                    roots.append(r)
        return slugify("-".join(r.split("/")[-1] for r in roots[:2])) + ("-etc" if len(roots) > 2 else "")
    if len(feats) == 1:
        return slugify(feats[0])
    if len(feats) > 1:
        # ⚠️ 접미는 **ASCII 만.** 예전엔 `-외` 를 붙였는데 `setup_worktree.sh` 의 `suffix_of()` 가
        #    `tr -c 'a-z0-9._-'` 로 한글을 먹어, 브랜치 `…-외` ↔ 디렉토리 `…-auth-`(끝이 `-`)로
        #    갈렸다 — 문서가 대문자에 대해 경고한 그 비대칭을 하네스가 스스로 만들었다(2026-09-18 run D).
        return slugify("-".join(feats[:2])) + ("-etc" if len(feats) > 2 else "")
    if files:
        # 기능 폴더 밖(design_system·core·scripts…) — 의미 있는 상위 두 조각을 쓴다
        parts = [p for p in files[0].split("/")[:2] if p]
        if parts:
            return slugify("-".join(parts))
    cid = cases[0]
    return slugify(DATE_PREFIX_RE.sub("", cid))[:40].strip("-") or slugify(cid)[:40]


def make_branch(prefix: str, topic: str, taken: set) -> str:
    base = f"{prefix}{topic}" if topic else f"{prefix}case"
    name, n = base, 2
    while name in taken:
        name = f"{base}-{n}"
        n += 1
    taken.add(name)
    return name


def paths_overlap(a: str, b: str) -> bool:
    """두 경로가 같은 자리를 만지나 — 같거나 상하위거나."""
    return a == b or is_ancestor(a, b) or is_ancestor(b, a)


def build_batches(cases: list, isolated=frozenset()) -> list:
    uf = UnionFind(len(cases))
    # 파일이 겹치는 케이스를 잇는다. `files: []` 는 아무와도 안 잇는다(단독 묶음 규칙).
    # ⚠️ `--isolate` 로 떼라고 한 케이스도 아무와도 **안 잇는다.** 다만 겹침 자체는 사라지지
    #    않으므로 그 사실을 `depends_on`(머지 순서)으로 옮긴다 — isolate_edges() 가 한다.
    owners = {}                      # 정규화 경로 → 처음 그 경로를 가진 케이스 index
    for i, c in enumerate(cases):
        if c["case_id"] in isolated:
            continue
        for p in c["files"]:
            if p in owners:
                uf.union(i, owners[p])
            else:
                owners[p] = i
    # 상위/하위 관계(디렉토리로 찍힌 후보)도 겹침으로 본다 — 갈라 둬서 충돌이 숨는 쪽이 비싸다.
    paths = sorted(owners)
    for a_i, a in enumerate(paths):
        for b in paths[a_i + 1:]:
            if is_ancestor(a, b) or is_ancestor(b, a):
                uf.union(owners[a], owners[b])

    groups = {}
    for i, c in enumerate(cases):
        groups.setdefault(uf.find(i), []).append(c)

    batches = []
    for root in sorted(groups, key=lambda r: min(c["index"] for c in groups[r])):
        members = sorted(groups[root], key=lambda c: c["index"])
        ids = [c["case_id"] for c in members]
        files = sorted({p for c in members for p in c["files"]})
        oracle = "device" if any(c["oracle"] == "device" for c in members) else "test"
        review = [c["case_id"] for c in members if c["confidence"] != "high"]
        batches.append({
            "topic": topic_of(ids, files),
            "cases": ids,
            "files": files,
            "oracle": oracle,
            "needs_review": bool(review),
            "needs_review_cases": review,
            "_members": members,
        })
    return batches


def isolate_edges(batches: list, isolates: dict):
    """격리 묶음이 «겹치는 상대» 뒤에 머지되도록 간선을 만든다(케이스 쌍으로 돌려준다).

    `--isolate` 의 뜻은 「파일이 겹쳐도 이 케이스는 따로 간다」다. 겹침은 남아 있으니 머지 순서를
    안 적으면 두 브랜치가 같은 파일을 들고 부딪힌다 — 그 순서가 사람 머릿속에만 있던 것이
    G34 다(2026-09-22: 계획 파일이 둘로 갈렸다). 기본은 **상대가 먼저, 격리 묶음이 나중** —
    격리는 대개 「이건 따로 떼어 나중에 보자」라서다. 반대로 가야 하면 `--depends` 로 명시해라.

    ⚠️ 격리끼리 겹치면 간선을 **안 건다.** 양쪽에 걸면 곧바로 순환이라 계획 자체가 안 나온다 —
       어느 쪽이 먼저인지는 스크립트가 정할 일이 아니라서 경고로 올리고 사람이 `--depends` 로
       정한다.
    """
    edges, warnings = [], []
    solo_of = {}                      # 격리 케이스 → 그 케이스만 든 묶음 index
    for i, b in enumerate(batches):
        if len(b["cases"]) == 1 and b["cases"][0] in isolates:
            solo_of[b["cases"][0]] = i
    for cid in isolates:
        me = solo_of.get(cid)
        if me is None:
            continue
        mine = batches[me]["files"]
        for j, other in enumerate(batches):
            if j == me:
                continue
            if not any(paths_overlap(f, g) for f in mine for g in other["files"]):
                continue
            if len(other["cases"]) == 1 and other["cases"][0] in isolates:
                warnings.append(
                    f"{cid}: 격리 케이스끼리 파일이 겹친다({other['cases'][0]}) — "
                    "순서를 스크립트가 정하지 않는다. 필요하면 `--depends` 로 박아라")
                continue
            edges.append((cid, other["cases"][0]))
    return edges, warnings


# ------------------------------------------------------------------ 순서
def order_batches(batches: list, extra_edges: list, case_to_batch: dict) -> list:
    """의존을 묶음 단위로 옮기고 위상정렬해 `order` 를 준다(순환이면 거부)."""
    n = len(batches)
    deps = {i: set() for i in range(n)}          # i 는 deps[i] 다음에 머지된다
    for i, b in enumerate(batches):
        for member in b["_members"]:
            for target in member["depends_on"]:
                if target not in case_to_batch:
                    raise ContractError(
                        f"{member['case_id']}: depends_on 이 계획에 없는 케이스를 가리킨다 — {target}")
                j = case_to_batch[target]
                if j != i:
                    deps[i].add(j)
    for child, parent in extra_edges:
        if child not in case_to_batch or parent not in case_to_batch:
            missing = child if child not in case_to_batch else parent
            raise ContractError(f"--depends 가 계획에 없는 케이스를 가리킨다 — {missing}")
        ci, pi = case_to_batch[child], case_to_batch[parent]
        if ci != pi:
            deps[ci].add(pi)

    # Kahn — 준비된 것 중 ①**공용을 건드리는** 묶음 ②입력에 먼저 나온 묶음 순으로 둔다.
    # ①이 references/batching.md §5 의 「공용을 건드리는 묶음이 먼저 간다」다. 예전엔 이 줄이
    # 문서에만 있고 코드에 없어서 design_system 을 건드리는 묶음이 order 2 로 나왔다(2026-09-18 실측).
    def _touches_common(i):
        return any(is_common_path(f) for f in batches[i].get("files", []))

    remaining = {i: set(v) for i, v in deps.items()}
    ordered = []
    while remaining:
        ready = sorted((i for i, d in remaining.items() if not d),
                       key=lambda i: (0 if _touches_common(i) else 1, i))
        if not ready:
            stuck = sorted(remaining)
            names = ", ".join(batches[i]["cases"][0] for i in stuck)
            raise ContractError(f"depends_on 에 순환이 있다 — 머지 순서를 정할 수 없다: {names}")
        pick = ready[0]
        ordered.append(pick)
        del remaining[pick]
        for d in remaining.values():
            d.discard(pick)

    pos = {b_i: k + 1 for k, b_i in enumerate(ordered)}
    out = []
    for b_i in ordered:
        b = batches[b_i]
        b["order"] = pos[b_i]
        b["depends_on"] = sorted(pos[j] for j in deps[b_i])
        out.append(b)
    return out


def note_for(batch: dict) -> str:
    bits = [f"케이스 {len(batch['cases'])}건", f"파일 {len(batch['files'])}개"]
    if batch["oracle"] == "device":
        whys = [m["oracle_why"] for m in batch["_members"] if m["oracle"] == "device" and m["oracle_why"]]
        bits.append("기기 오라클" + (f"({whys[0]})" if whys else ""))
    else:
        bits.append("테스트 오라클")
    if batch["needs_review"]:
        bits.append(f"선스캔 신뢰 낮음 {len(batch['needs_review_cases'])}건 — 사람이 파일 후보를 다시 본다")
    if batch.get("isolated_why") is not None:
        bits.append("격리(--isolate)" + (f": {batch['isolated_why']}" if batch["isolated_why"] else ""))
    if batch["depends_on"]:
        bits.append("먼저 머지: " + ", ".join(f"#{o}" for o in batch["depends_on"]))
    return " · ".join(bits)


def plan(rows: list, *, prefix=DEFAULT_PREFIX, now=None, excludes=None, extra_depends=None,
         isolates=None):
    excludes = dict(excludes or {})
    isolates = dict(isolates or {})
    warnings, unbatched, parsed = [], [], []

    seen = {}
    for i, raw in enumerate(rows):
        c = parse_case(raw, i)
        if c["case_id"] in seen:
            # 같은 케이스가 두 묶음에 들어가면 두 브랜치가 같은 수정을 갖게 되고, 머지 때
            # 한쪽이 조용히 덮인다. 「어느 쪽이 맞나」를 스크립트가 고를 수 없으니 거부한다.
            raise ContractError(
                f"case_id 가 두 번 나왔다: {c['case_id']} (입력 [{seen[c['case_id']]}] 와 [{i}])")
        seen[c["case_id"]] = i
        warnings.extend(c["warnings"])
        parsed.append(c)

    for cid, why in excludes.items():
        if cid not in seen:
            raise ContractError(f"--exclude 가 입력에 없는 케이스를 가리킨다 — {cid}")
    for cid in isolates:
        if cid not in seen:
            raise ContractError(f"--isolate 가 입력에 없는 케이스를 가리킨다 — {cid}")
        if cid in excludes:
            # 「빼라」와 「따로 묶어라」는 반대 지시다. 하나를 조용히 이기게 두면 사람이
            # 무엇을 시켰는지 계획만 보고는 알 수 없다.
            raise ContractError(f"같은 케이스를 --exclude 와 --isolate 로 동시에 줬다 — {cid}")

    keep = []
    for c in parsed:
        if c["case_id"] in excludes:
            unbatched.append({"case_id": c["case_id"],
                              "why": excludes[c["case_id"]] or "오케스트레이터가 계획에서 뺐다"})
        elif c["skip_why"]:
            unbatched.append({"case_id": c["case_id"], "why": c["skip_why"]})
        elif not c["has_files"]:
            # `files` 키 자체가 없다 = 선스캔이 답을 못 냈다. 빈 배열(「없다고 판단」)과 다르다.
            unbatched.append({"case_id": c["case_id"], "why": "선스캔이 files 를 안 냈다(키 없음)"})
        else:
            keep.append(c)

    dropped = {u["case_id"] for u in unbatched}
    for cid in isolates:
        if cid in dropped:
            raise ContractError(
                f"--isolate 가 계획 밖으로 떨어진 케이스를 가리킨다 — {cid} "
                "(skip_why 가 붙었거나 선스캔이 files 를 안 냈다)")

    batches = build_batches(keep, isolated=set(isolates))
    for b in batches:
        b["isolated_why"] = isolates.get(b["cases"][0]) if len(b["cases"]) == 1 else None
        if b["isolated_why"] is None and len(b["cases"]) == 1 and b["cases"][0] in isolates:
            b["isolated_why"] = ""
    iso_edges, iso_warnings = isolate_edges(batches, isolates)
    warnings.extend(iso_warnings)
    case_to_batch = {cid: i for i, b in enumerate(batches) for cid in b["cases"]}
    for child, parent in (extra_depends or []):
        if child in dropped or parent in dropped:
            raise ContractError(f"--depends 가 unbatched 케이스를 가리킨다 — {child}:{parent}")
    batches = order_batches(batches, list(extra_depends or []) + iso_edges, case_to_batch)

    # 브랜치명은 **순서가 정해진 뒤** 준다 — 이름이 겹쳐 `-2` 가 붙을 때 먼저 머지되는 쪽이
    # 맨 이름을 갖게 하려고. (먼저 가는 브랜치가 `-2` 면 사람이 순서를 거꾸로 읽는다.)
    taken = set()
    for b in sorted(batches, key=lambda x: x["order"]):
        b["branch"] = make_branch(prefix, b["topic"], taken)
        b["note"] = note_for(b)

    generated = now or _dt.datetime.now(KST).isoformat(timespec="seconds")
    out = {
        "generated_at": generated,
        "batches": [
            {
                "order": b["order"],
                "branch": b["branch"],
                "cases": b["cases"],
                "files": b["files"],
                "oracle": b["oracle"],
                "depends_on": b["depends_on"],
                "note": b["note"],
                "needs_review": b["needs_review"],
                "needs_review_cases": b["needs_review_cases"],
            }
            for b in sorted(batches, key=lambda x: x["order"])
        ],
        "unbatched": unbatched,
    }
    return out, warnings


# ------------------------------------------------------------------ 자기검증
FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def _fixture(name: str):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as fh:
        return load_cases(fh.read(), name)


def _plan(name: str, **kw):
    return plan(_fixture(name), now="2026-09-17T12:00:00+09:00", **kw)[0]


def _plan_from(records: list, **kw):
    """픽스처 파일 없이 레코드 목록으로 바로 계획을 낸다(순서 검사용)."""
    return plan(records, now="2026-09-17T12:00:00+09:00", **kw)[0]


def _refuses(name: str, needle: str, **kw):
    try:
        _plan(name, **kw)
    except ContractError as exc:
        return needle in str(exc)
    return False


def cmd_selftest() -> int:
    fails = []

    ran = [0]

    def check(name, cond):
        ran[0] += 1
        if not cond:
            fails.append(name)

    def attempt(name, fn, default):
        """변이 주행에서 **예외로 죽지 않게** 한다 — 프로세스가 죽으면 남은 검사가 통째로
        안 돌고 커버리지 바닥도 못 짖는다(그건 「빨갛다」가 아니라 「못 봤다」다)."""
        try:
            return fn()
        except Exception as exc:                                  # noqa: BLE001
            check(f"{name} 가 예외로 죽었다: {exc}", False)
            return default

    def one(rows, default=None):
        """목록에서 하나만 꺼낸다 — 비면 예외 대신 빈 값(위와 같은 이유)."""
        return rows[0] if rows else (default if default is not None else {})

    # C1 — 안 겹치면 따로
    p = _plan("prescan_c1_no_overlap.json")
    check("C1 묶음 3개", len(p["batches"]) == 3)
    check("C1 order 가 1..3 으로 유일", sorted(b["order"] for b in p["batches"]) == [1, 2, 3])
    check("C1 브랜치명 중복 없음", len({b["branch"] for b in p["batches"]}) == 3)
    check("C1 한 케이스는 한 묶음에만",
          sorted(c for b in p["batches"] for c in b["cases"]) == sorted({c for b in p["batches"] for c in b["cases"]}))

    # C2 — 같은 파일이면 한 묶음
    p = _plan("prescan_c2_shared_file.json")
    check("C2 묶음 2개", len(p["batches"]) == 2)
    shared = [b for b in p["batches"] if len(b["cases"]) == 2]
    check("C2 같은 파일 둘이 한 묶음",
          len(shared) == 1 and set(shared[0]["cases"]) == {"260901-dialog-title", "260902-dialog-button"})

    # C3 — A-B, B-C 는 셋이 한 묶음(연결 성분)
    p = _plan("prescan_c3_chain.json")
    check("C3 묶음 1개", len(p["batches"]) == 1)
    check("C3 셋이 한 묶음", len(p["batches"][0]["cases"]) == 3)

    # C4 — files: [] 는 단독
    p = _plan("prescan_c4_empty_files.json")
    solo = [b for b in p["batches"] if b["cases"] == ["260904-unknown-surface"]]
    check("C4 파일 없는 케이스가 단독 묶음", len(solo) == 1 and solo[0]["files"] == [])
    check("C4 나머지 둘은 겹쳐서 한 묶음",
          any(len(b["cases"]) == 2 for b in p["batches"]) and len(p["batches"]) == 2)
    # 파일 없는 케이스가 둘이어도 서로 합쳐지지 않는다(「모름」끼리 묶으면 충돌이 숨는다)
    two_blank = plan([{"case_id": "x", "files": [], "oracle": "test", "confidence": "high"},
                      {"case_id": "y", "files": [], "oracle": "test", "confidence": "high"}],
                     now="t")[0]
    check("C4 「모름」 둘이 서로 합쳐지지 않는다", len(two_blank["batches"]) == 2)
    tail_blank = plan([{"case_id": "f1", "files": ["lib/a.dart"], "oracle": "test", "confidence": "high"},
                       {"case_id": "f2", "files": ["lib/a.dart"], "oracle": "test", "confidence": "high"},
                       {"case_id": "blank", "files": [], "oracle": "test", "confidence": "high"}],
                      now="t")[0]
    check("C4 파일 없는 케이스가 뒤에 와도 혼자다",
          any(b["cases"] == ["blank"] for b in tail_blank["batches"]) and len(tail_blank["batches"]) == 2)

    # C5 · C6 — 거부
    check("C5 중복 case_id 를 거부", _refuses("prescan_c5_duplicate.json", "두 번"))
    check("C6 순환을 거부", _refuses("prescan_c6_cycle.json", "순환"))
    # C13 — 글롭 거부. 받아 주면 `lib/x/**` 가 `lib/x/ui/p.dart` 와 **union 이 안 돼**
    #   같은 파일을 만지는 두 케이스가 다른 브랜치로 갈린다(이 스크립트가 존재하는 이유를 못 막는다).
    #   실패는 5단계 머지 충돌로야 드러나고 경고도 없다 — 그래서 입력에서 거부한다.
    check("C13 글롭을 거부", _refuses("prescan_c13_glob.json", "글롭"))
    check("C13 음성 대조 — 글롭을 뺀 같은 입력은 한 묶음",
          len(plan([
              {"case_id": "g-dir", "files": ["lib/feature/mailbox"],
               "oracle": "test", "oracle_why": "x", "confidence": "high"},
              {"case_id": "g-file", "files": ["lib/feature/mailbox/ui/mailbox_page.dart"],
               "oracle": "test", "oracle_why": "x", "confidence": "high"},
          ], now="t")[0]["batches"]) == 1)

    # 오라클·needs_review·unbatched
    p = _plan("prescan_mixed.json")
    dev = [b for b in p["batches"] if "260907-mailbox-z-order" in b["cases"]]
    check("묶음 오라클은 엄한 쪽(device)이 이긴다", dev and dev[0]["oracle"] == "device")
    rev = [b for b in p["batches"] if b["needs_review"]]
    check("confidence low 가 needs_review 로 잡힌다",
          rev and "260908-notice-html-overflow" in rev[0]["needs_review_cases"])
    check("needs_review 없는 묶음은 false", any(b["needs_review"] is False for b in p["batches"]))
    check("files 키가 없으면 unbatched",
          [u["case_id"] for u in p["unbatched"]] == ["260909-unknown-crash"])
    check("depends_on 이 자기보다 작은 order 만 가리킨다",
          all(all(d < b["order"] for d in b["depends_on"]) for b in p["batches"]))
    check("의존이 실제로 순서를 바꾼다", any(b["depends_on"] for b in p["batches"]))

    # 출력 키가 계약과 글자 단위로 같다
    top = set(p.keys())
    check(f"최상위 키 = generated_at·batches·unbatched (받은 것: {sorted(top)})",
          top == {"generated_at", "batches", "unbatched"})
    bkeys = set(p["batches"][0].keys())
    check(f"묶음 키 집합 (받은 것: {sorted(bkeys)})",
          bkeys == {"order", "branch", "cases", "files", "oracle", "depends_on", "note",
                    "needs_review", "needs_review_cases"})
    check("unbatched 키 집합", set(p["unbatched"][0].keys()) == {"case_id", "why"})
    check("브랜치는 fix/qa- 로 시작", all(b["branch"].startswith("fix/qa-") for b in p["batches"]))

    # ── 2026-09-18 스모크가 연 셋 ────────────────────────────────────────────
    # ① 기능 디렉토리 통째도 기능으로 읽는다 (끝 슬래시 없이 온다)
    check("`lib/feature/x` 를 기능으로 읽는다", topic_of(["c"], ["lib/feature/app_info"]) == "app-info")
    check("`lib/feature/x/…` 도 그대로", topic_of(["c"], ["lib/feature/app_info/ui/a.dart"]) == "app-info")
    # ② 기능이 여럿이면 파일이 많은 쪽이 주제를 가져간다 (곁가지 1개에 안 뺏긴다)
    real = ["lib/core/terms/provider/terms_source.dart",
            "lib/design_system/component_specs/control_specs.dart",
            "lib/design_system/components/action/app_dropdown.dart",
            "lib/feature/app_info",
            "lib/feature/signup/model/term_model.dart"]
    check(f"주 기능이 주제를 가져간다 (받은 것: {topic_of(['260904-app-info-term-history'], real)})",
          topic_of(["260904-app-info-term-history"], real).startswith("app-info"))
    many = ["lib/feature/bag/a.dart", "lib/feature/bag/b.dart", "lib/feature/bag/c.dart",
            "lib/feature/home/z.dart"]
    check("파일 수가 등장 순서를 이긴다", topic_of(["c"], ["lib/feature/home/z.dart"] + many[:3]) == "home-bag"
          or topic_of(["c"], many) == "bag-home")
    check("  (많은 쪽이 앞)", topic_of(["c"], ["lib/feature/home/z.dart"] + many[:3]).startswith("bag"))
    # ③ 공용을 건드리는 묶음이 먼저 간다 (batching.md §5)
    common_plan = _plan_from([
        {"case_id": "260101-plain-one", "files": ["lib/feature/alpha/a.dart"],
         "oracle": "test", "oracle_why": "w", "confidence": "high"},
        {"case_id": "260102-touches-ds", "files": ["lib/design_system/components/x.dart"],
         "oracle": "test", "oracle_why": "w", "confidence": "high"},
    ])
    first = min(common_plan["batches"], key=lambda b: b["order"])
    check(f"design_system 을 건드리는 묶음이 order 1 (받은 것: {first['branch']})",
          "260102-touches-ds" in first["cases"])
    core_plan = _plan_from([
        {"case_id": "260101-aaa-plain", "files": ["lib/feature/alpha/a.dart"],
         "oracle": "test", "oracle_why": "w", "confidence": "high"},
        {"case_id": "260102-zzz-core", "files": ["lib/core/http/api_manager.dart"],
         "oracle": "test", "oracle_why": "w", "confidence": "high"},
    ])
    check("core/ 도 마찬가지(입력 순서·이름 순서를 이긴다)",
          "260102-zzz-core" in min(core_plan["batches"], key=lambda b: b["order"])["cases"])
    check("공용 판정은 그 자리 자체도 본다", is_common_path("lib/core") and is_common_path("lib/design_system"))
    check("  그 아래도 본다", is_common_path("lib/core/http/api_manager.dart"))
    check("  남의 자리는 아니다", not is_common_path("lib/corelike/x.dart") and not is_common_path("lib/feature/core/x.dart"))
    dir_plan = _plan_from([
        {"case_id": "260101-aaa-plain", "files": ["lib/feature/alpha/a.dart"],
         "oracle": "test", "oracle_why": "w", "confidence": "high"},
        {"case_id": "260102-zzz-dir", "files": ["lib/core"],          # ← 끝 슬래시 없는 디렉토리형
         "oracle": "test", "oracle_why": "w", "confidence": "high"},
    ])
    check("디렉토리형 공용 경로도 먼저 간다",
          "260102-zzz-dir" in min(dir_plan["batches"], key=lambda b: b["order"])["cases"])
    slash_plan = _plan_from([
        {"case_id": "260101-aaa-plain", "files": ["lib/feature/alpha/a.dart"],
         "oracle": "test", "oracle_why": "w", "confidence": "high"},
        {"case_id": "260102-zzz-slash", "files": ["lib/design_system/"],   # 정규화가 슬래시를 뗀다
         "oracle": "test", "oracle_why": "w", "confidence": "high"},
    ])
    check("주제 접미는 ASCII 만(한글 -외 금지 — suffix_of 가 먹어 이름이 갈린다)",
          topic_of(["c"], ["lib/feature/a/x.dart", "lib/feature/b/y.dart", "lib/feature/c/z.dart"])
          .isascii())
    check("  셋 이상이면 -etc", topic_of(["c"], ["lib/feature/a/x.dart", "lib/feature/b/y.dart",
                                              "lib/feature/c/z.dart"]).endswith("-etc"))
    scatter = (["lib/design_system/x%d.dart" % i for i in range(10)]
               + ["lib/feature/notification/a.dart", "lib/feature/notification/b.dart",
                  "lib/feature/auth/c.dart", "lib/feature/bag/d.dart"])
    check(f"기능이 흩어지고 공용이 다수면 공용이 주제다 (받은 것: {topic_of(['c'], scatter)})",
          topic_of(["c"], scatter) == "design-system")
    check("  기능이 둘뿐이면 공용이 많아도 기능이 주제다(주·부가 뚜렷하다)",
          topic_of(["c"], ["lib/core/a.dart", "lib/design_system/b.dart", "lib/design_system/c.dart",
                           "lib/feature/app_info", "lib/feature/signup/x.dart"]) == "app-info-signup")
    check("  공용이 적으면 기능이 주제다",
          topic_of(["c"], ["lib/design_system/a.dart", "lib/feature/notification/x.dart",
                           "lib/feature/notification/y.dart"]) == "notification")
    check("끝 슬래시를 붙여 와도 먼저 간다",
          "260102-zzz-slash" in min(slash_plan["batches"], key=lambda b: b["order"])["cases"])

    # 입력 형 오류
    check("files 가 문자열이면 거부",
          _refuses_rows([{"case_id": "a", "files": "lib/x.dart", "oracle": "test", "confidence": "high"}],
                        "배열이어야"))
    check("case_id 가 비면 거부", _refuses_rows([{"case_id": "  ", "files": []}], "case_id"))
    check("절대경로는 거부",
          _refuses_rows([{"case_id": "a", "files": ["/etc/passwd"]}], "상대경로"))
    check("없는 케이스를 exclude 하면 거부",
          _refuses("prescan_c1_no_overlap.json", "--exclude", excludes={"없는케이스": ""}))

    # 경로 표기 접기 — ./a 와 a 는 같은 자리
    same = plan([{"case_id": "a", "files": ["./lib/x.dart"], "oracle": "test", "confidence": "high"},
                 {"case_id": "b", "files": ["lib//x.dart"], "oracle": "test", "confidence": "high"}],
                now="t")[0]
    check("표기만 다른 같은 파일은 한 묶음", len(same["batches"]) == 1)
    # 디렉토리 후보는 그 아래 파일과 겹친다 — 단, 이름이 닮은 옆 폴더는 아니다
    dir_overlap = plan([{"case_id": "a", "files": ["lib/feature/mypage"], "oracle": "test", "confidence": "high"},
                        {"case_id": "b", "files": ["lib/feature/mypage/ui/p.dart"], "oracle": "test", "confidence": "high"},
                        {"case_id": "c", "files": ["lib/feature/mypage_extra/p.dart"], "oracle": "test", "confidence": "high"}],
                       now="t")[0]
    check("디렉토리와 그 아래 파일은 한 묶음", any(set(b["cases"]) == {"a", "b"} for b in dir_overlap["batches"]))
    check("이름만 닮은 옆 폴더는 안 합친다", any(b["cases"] == ["c"] for b in dir_overlap["batches"]))

    # 오라클 기본값 — 빠지면 device
    d = plan([{"case_id": "a", "files": ["lib/x.dart"]}], now="t")[0]
    check("oracle 이 없으면 device", d["batches"][0]["oracle"] == "device")
    check("confidence 가 없으면 needs_review", d["batches"][0]["needs_review"] is True)

    # 결정성 — 같은 입력이면 같은 계획
    a1 = _plan("prescan_mixed.json")
    a2 = _plan("prescan_mixed.json")
    check("같은 입력이면 같은 계획", json.dumps(a1, sort_keys=True) == json.dumps(a2, sort_keys=True))

    # ── G35 (2026-09-22) 한 줄짜리 JSONL 도 케이스 목록이다 ──────────────────
    one_line = '{"case_id": "260922-mailbox-empty", "files": ["lib/feature/mailbox/a.dart"], ' \
               '"oracle": "device", "confidence": "high"}'
    rows_one = attempt("한 줄 JSONL 읽기", lambda: load_cases(one_line, "one.jsonl"), [])
    check("한 줄짜리 JSONL 을 케이스 한 건으로 못 읽는다(G35)",
          len(rows_one) == 1 and rows_one[0]["case_id"] == "260922-mailbox-empty")
    check("  그대로 계획까지 간다",
          len(attempt("한 줄 JSONL 계획", lambda: _plan_from(rows_one), {"batches": []})["batches"]) == 1)
    pretty = '{\n  "case_id": "260922-mailbox-empty",\n  "files": []\n}'
    check("  여러 줄로 예쁘게 찍힌 한 건도 읽는다",
          len(attempt("예쁜 한 건 읽기", lambda: load_cases(pretty, "p.json"), [])) == 1)
    # 음성 대조 — `case_id` 도 `cases` 도 없는 객체는 **여전히** 거부한다(판별이 꺼지지 않았다)
    try:
        load_cases('{"foo": 1}', "x.json")
        check("⚠️ case_id 도 cases 도 없는 객체를 받았다(G35 판별이 헐거워졌다)", False)
    except ContractError as exc:
        check("⚠️ 거부 문구가 'cases' 를 안 가리킨다", "cases" in str(exc))
    check("  배열·cases 키 경로는 그대로 산다",
          len(attempt("배열 입력", lambda: load_cases('[{"case_id": "a"}]', "a.json"), [])) == 1
          and len(attempt("cases 키 입력",
                          lambda: load_cases('{"cases": [{"case_id": "a"}]}', "b.json"), [])) == 1)

    # ── G34 (2026-09-22) --isolate ────────────────────────────────────────
    iso_rows = [
        {"case_id": "260922-mypage-hairline", "files": ["lib/feature/mypage/ui/p.dart"],
         "oracle": "device", "oracle_why": "w", "confidence": "high"},
        {"case_id": "260922-mypage-title", "files": ["lib/feature/mypage/ui/p.dart"],
         "oracle": "test", "oracle_why": "w", "confidence": "high"},
    ]
    # 음성 대조 먼저 — 격리를 안 주면 둘은 **한 묶음**이다(안 그러면 아래가 공허하다)
    check("전제: 같은 파일 둘은 원래 한 묶음",
          len(attempt("격리 없는 계획", lambda: _plan_from(iso_rows), {"batches": []})["batches"]) == 1)
    iso = attempt("격리 계획", lambda: _plan_from(
        iso_rows, isolates={"260922-mypage-hairline": "토큰 재동기화가 먼저다"}), {"batches": []})
    by_case = {b["cases"][0]: b for b in iso["batches"] if len(b["cases"]) == 1}
    check(f"격리했는데 묶음이 둘이 아니다 (받은 것: {[b['cases'] for b in iso['batches']]})",
          len(iso["batches"]) == 2 and len(by_case) == 2)
    solo = by_case.get("260922-mypage-hairline") or {}
    mate = by_case.get("260922-mypage-title") or {}
    check("격리 묶음이 상대 뒤로 안 갔다", solo.get("order") == 2 and mate.get("order") == 1)
    check("격리 묶음에 depends_on 이 안 붙었다", solo.get("depends_on") == [1])
    check("  상대 묶음에는 거꾸로 안 붙는다", mate.get("depends_on") == [])
    check("격리 사유가 note 에 없다", "토큰 재동기화가 먼저다" in (solo.get("note") or ""))
    check("  상대 묶음 note 에는 격리 표시가 없다", "격리" not in (mate.get("note") or ""))
    # 사유 없이도 격리 자체는 된다(표시는 남는다)
    iso_nowhy = attempt("사유 없는 격리", lambda: _plan_from(
        iso_rows, isolates={"260922-mypage-hairline": ""}), {"batches": []})
    check("사유 없는 격리가 안 먹는다", len(iso_nowhy["batches"]) == 2)
    check("  사유가 없어도 «격리» 표시는 남는다",
          any("격리" in b["note"] for b in iso_nowhy["batches"]))
    # 겹치지 않는 케이스를 격리하면 의존이 안 생긴다(없는 순서를 지어내지 않는다)
    free = attempt("안 겹치는 격리", lambda: _plan_from(
        [iso_rows[0], {"case_id": "260922-home-x", "files": ["lib/feature/home/z.dart"],
                       "oracle": "test", "oracle_why": "w", "confidence": "high"}],
        isolates={"260922-mypage-hairline": "따로"}), {"batches": []})
    check("안 겹치는데 의존을 지어냈다",
          all(b["depends_on"] == [] for b in free["batches"]))
    # 격리 케이스가 여러 상대와 겹치면 둘 다 먼저다
    multi = attempt("여러 상대와 겹치는 격리", lambda: _plan_from([
        {"case_id": "260922-iso", "files": ["lib/feature/a/x.dart", "lib/feature/b/y.dart"],
         "oracle": "test", "oracle_why": "w", "confidence": "high"},
        {"case_id": "260922-a", "files": ["lib/feature/a/x.dart"],
         "oracle": "test", "oracle_why": "w", "confidence": "high"},
        {"case_id": "260922-b", "files": ["lib/feature/b/y.dart"],
         "oracle": "test", "oracle_why": "w", "confidence": "high"},
    ], isolates={"260922-iso": "따로"}), {"batches": []})
    iso_b = one([b for b in multi["batches"] if b["cases"] == ["260922-iso"]],
                {"depends_on": [], "order": None})
    check(f"겹치는 상대가 둘인데 depends_on 이 {iso_b['depends_on']} 다",
          sorted(iso_b["depends_on"]) == [1, 2] and iso_b["order"] == 3)
    # 디렉토리–파일 상하위도 겹침으로 본다(union 과 같은 판정을 쓴다)
    dirdep = attempt("상하위 겹침 격리", lambda: _plan_from([
        {"case_id": "260922-iso-dir", "files": ["lib/feature/mypage"],
         "oracle": "test", "oracle_why": "w", "confidence": "high"},
        {"case_id": "260922-file", "files": ["lib/feature/mypage/ui/p.dart"],
         "oracle": "test", "oracle_why": "w", "confidence": "high"},
    ], isolates={"260922-iso-dir": "따로"}), {"batches": []})
    check("상하위 겹침에 순서를 안 걸었다",
          one([b for b in dirdep["batches"] if b["cases"] == ["260922-iso-dir"]],
              {"depends_on": []})["depends_on"] == [1])
    # 격리끼리 겹치면 간선을 안 걸고 경고만 낸다(양쪽에 걸면 곧바로 순환이다)
    both_out, both_warn = attempt("격리끼리 겹침", lambda: plan(
        iso_rows, now="t",
        isolates={"260922-mypage-hairline": "", "260922-mypage-title": ""}), ({"batches": []}, []))
    check("격리끼리 겹쳤는데 순서를 지어냈다",
          all(b["depends_on"] == [] for b in both_out["batches"]))
    check("  그 사실을 경고로 안 알린다", any("격리 케이스끼리" in w for w in both_warn))
    # 순환 — 상대가 격리 묶음 뒤에 오라고 --depends 로 시키면 계획을 안 낸다
    check("격리 의존 + --depends 로 만든 순환을 안 막았다",
          _refuses_rows(iso_rows, "순환",
                        isolates={"260922-mypage-hairline": ""},
                        extra_depends=[("260922-mypage-title", "260922-mypage-hairline")]))
    check("없는 케이스를 isolate 하면 거부",
          _refuses_rows(iso_rows, "--isolate", isolates={"없는케이스": ""}))
    check("같은 케이스를 --exclude 와 --isolate 로 동시에 주면 거부",
          _refuses_rows(iso_rows, "동시에", excludes={"260922-mypage-title": "x"},
                        isolates={"260922-mypage-title": ""}))
    check("계획 밖으로 떨어진 케이스를 isolate 하면 거부",
          _refuses_rows([{"case_id": "260922-noflies", "skip_why": "이번 회차 아님"}],
                        "계획 밖", isolates={"260922-noflies": ""}))
    check("--print-contract 가 --isolate 를 안 적는다",
          any("--isolate" in k for k in CLI_FLAGS))

    for f in fails:
        print(f"   ✗ {f}", file=sys.stderr)
    MIN_CHECKS = 77
    # ⚠️ **커버리지 바닥.** 실패 수만 세면 «검사가 0건 돌았다» 와 «문제가 없다» 가 같은 색이다
    #    — 조기 return 하나로 `PASS (0 실패)` rc=0 이 나온다(2026-09-20 run F 가 사본에 변이를
    #    심어 실증했다). **현재 실제 건수로 못박는다** — 느슨한 floor 는 검사 여럿이
    #    사라져도 통과시킨다(감사가 형제 파일의 35/24 슬랙을 그렇게 지적했다).
    #    검사를 줄였으면 이 숫자도 같이 낮춰라 — 조용히 사라지지 않게.
    if ran[0] < MIN_CHECKS:
        fails.append(f"검사가 {ran[0]}건만 돌았다 — 최소 {MIN_CHECKS}건")
        print(f"   ✗ {fails[-1]}")
    print(f"[plan_batches] selftest {'FAIL' if fails else 'PASS'} "
          f"({len(fails)} 실패 · {ran[0]}건 돎, 최소 {MIN_CHECKS})")
    return 1 if fails else 0


def _refuses_rows(rows, needle, **kw):
    try:
        plan(rows, now="t", **kw)
    except ContractError as exc:
        return needle in str(exc)
    return False


# ------------------------------------------------------------------ main
def parse_pair(spec: str, flag: str):
    if ":" not in spec:
        raise SystemExit(f"{flag} 는 '<child>:<parent>' 꼴이어야 한다 — {spec}")
    child, parent = spec.split(":", 1)
    if not child.strip() or not parent.strip():
        raise SystemExit(f"{flag} 양쪽이 모두 있어야 한다 — {spec}")
    return child.strip(), parent.strip()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="plan_batches", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="infile", help="선스캔 JSON/JSONL 경로. '-' 면 표준입력")
    ap.add_argument("--out", help="계획을 쓸 경로(기본 표준출력)")
    ap.add_argument("--now", help="generated_at 을 고정(테스트·재현용)")
    ap.add_argument("--branch-prefix", default=DEFAULT_PREFIX)
    ap.add_argument("--exclude", action="append", default=[],
                    metavar="CASE[:WHY]", help="계획에서 빼고 unbatched 로 뗀다")
    ap.add_argument("--depends", action="append", default=[],
                    metavar="CHILD:PARENT", help="케이스 사이 머지 선후(묶음 의존으로 옮긴다)")
    ap.add_argument("--isolate", action="append", default=[],
                    metavar="CASE[:WHY]",
                    help="파일이 겹쳐도 그 케이스를 단독 묶음으로 뗀다 — "
                         "겹치는 상대 묶음이 먼저 머지되도록 depends_on 이 자동으로 붙는다")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--print-contract", action="store_true")
    a = ap.parse_args(argv)

    if a.selftest:
        return cmd_selftest()
    if a.print_contract:
        print("# 선스캔 입력 (§1-1)")
        for k, v in INPUT_KEYS.items():
            print(f"  {k:14} {v}")
        print("# 묶음 계획 출력 (§1-2)")
        for k, v in OUTPUT_KEYS.items():
            print(f"  {k:28} {v}")
        print("# 오케스트레이터 플래그 (references/batching.md §5)")
        for k, v in CLI_FLAGS.items():
            print(f"  {k:28} {v}")
        return 0
    if not a.infile:
        ap.error("--in 이 필요하다 (또는 --selftest / --print-contract)")

    try:
        text = sys.stdin.read() if a.infile == "-" else open(a.infile, encoding="utf-8").read()
    except OSError as exc:
        print(f"[plan_batches] 입력을 못 읽었다: {exc}", file=sys.stderr)
        return 1

    excludes = {}
    for spec in a.exclude:
        cid, _, why = spec.partition(":")
        excludes[cid.strip()] = why.strip()
    depends = [parse_pair(s, "--depends") for s in a.depends]
    isolates = {}
    for spec in a.isolate:
        cid, _, why = spec.partition(":")
        isolates[cid.strip()] = why.strip()

    try:
        rows = load_cases(text, a.infile)
        out, warnings = plan(rows, prefix=a.branch_prefix, now=a.now,
                             excludes=excludes, extra_depends=depends, isolates=isolates)
    except ContractError as exc:
        print(f"[plan_batches] 입력이 계약을 어겼다 — 계획을 내지 않는다: {exc}", file=sys.stderr)
        return 1

    for w in warnings:
        print(f"[plan_batches] ⚠️  {w}", file=sys.stderr)

    text_out = json.dumps(out, ensure_ascii=False, indent=2) + "\n"
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(text_out)
        print(f"[plan_batches] 묶음 {len(out['batches'])}개 · unbatched {len(out['unbatched'])}건 → {a.out}",
              file=sys.stderr)
    else:
        sys.stdout.write(text_out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
