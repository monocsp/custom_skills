#!/usr/bin/env python3
"""collect_evidence — 원장이 가리키는 증거를 **회차 트리 한 곳으로** 모은다(해시 대조 포함).

왜 스크립트인가. 이 루프에는 서로 옳은 두 규칙이 정면으로 부딪히는 자리가 있다(G23):

  · 에이전트에게는 「내 워크트리 밖을 건드리지 마라」가 박혀 있다 — 형제 워크트리는 살아 있는
    남의 세션이라 그 규칙은 옳다.
  · 그런데 B6(보고서)은 **회차 워크트리**에서 도는데, 원장이 가리키는 증거(회귀 테스트·case.md·
    게이트 로그·진단 이미지)는 **수정 워크트리**에 있다.

그래서 보고서 담당은 구조적으로 못 닫는다 — 2026-09-21 실측: 담당 4명 **전원**이 같은 자리에서
멈췄고, 넷 다 「오케스트레이터가 회수하거나 supersede 해야 한다」고 정확히 보고했다.
그중 둘은 **커밋된** 파일만 `git show origin/dev:<path>` 로 스스로 복원했다(해시까지 맞췄다).

그 «회수» 를 사람 손이 아니라 여기서 한다. 규칙은 셋:

  ① **해시가 맞는 것만 옮긴다.** 안 맞으면 옮기지 말고 보고한다 — 조용히 덮으면 그게 증거 위조다.
  ② **이미 있는 것은 절대 덮지 않는다.** 회차 트리에 파일이 있고 해시가 다르면 `conflict` 로 낸다.
  ③ **원장을 쓰지 않는다.** 경로는 그대로 두고 파일만 실재하게 만든다. 원장 쓰기는 오케스트레이터가
     `qa_case.py` 로만 한다(이 루프의 단일 기록자 규칙).

찾는 순서 — 싼 것부터:

  1. 회차 트리에 이미 있나 (해시 일치면 끝)
  2. 형제 워크트리들 (`git worktree list`) 의 같은 상대경로
  3. git 안 (`git show <ref>:<path>` — 기본 `origin/dev` · `dev` · `HEAD`)
  4. 못 찾으면 `missing` 으로 **목록에 낸다**(추측으로 만들어 내지 않는다)

  ⚠️ 3 은 G24 도 같이 닫는다 — 회차 워크트리는 계획 시점에서 잘려 있어 그 뒤 dev 에 들어간
     회귀 테스트 파일이 **없다.** R10(회귀 테스트 실재)이 그래서 막힌다.
  ⚠️ 게이트 로그는 gitignore 라 3 에서 안 나온다. 2 가 유일한 길이고, 그마저 놓치면 복구가
     없다(`rcm logs` 출력은 바이트 단위로 안 정해져 있어 해시가 안 맞는다 — 실측 2026-09-21).
     그래서 `qa_case.py set-gate` 가 애초에 고유 경로로 사본을 뜬다(G22). 이 스크립트는
     **워크트리를 지우기 전에** 돌려야 한다.

  사용:
    collect_evidence.py --ledger <cases.json> --case <id> [--case <id> ...] [--into <트리>]
                        [--from <워크트리> ...] [--ref origin/dev] [--dry-run] [--json]
    collect_evidence.py --selftest

  exit: 0 전부 해결 · 1 못 채운 것이 있다(missing·conflict) · 2 사용법
  stdout: 사람이 읽는 표(또는 --json)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
DEFAULT_REFS = ("origin/dev", "dev", "HEAD")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    if not os.path.isfile(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def git_out(repo, *args):
    """stdout 을 **바이트로** 돌려준다. 텍스트로 받으면 개행 변환·인코딩으로 해시가 어긋난다."""
    try:
        r = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def sibling_worktrees(repo, exclude):
    """`git worktree list` 로 형제 트리를 모은다 — 사람이 손으로 적지 않게."""
    out = git_out(repo, "worktree", "list", "--porcelain")
    if out is None:
        return []
    paths = []
    for line in out.decode("utf-8", "replace").splitlines():
        if line.startswith("worktree "):
            p = line[len("worktree "):].strip()
            if p and os.path.abspath(p) != os.path.abspath(exclude):
                paths.append(p)
    return paths


# ---------------------------------------------------------------- 순수 판정
def classify(want_sha, into_sha):
    """회차 트리의 현재 상태만으로 나는 결론. 파일도 git 도 안 본다(자기검증이 여기부터 문다).

      ok        — 이미 있고 해시가 맞다(할 일 없음)
      conflict  — 있는데 해시가 다르다 ⚠️ **덮지 않는다**
      need      — 없다(찾아와야 한다)
    """
    if into_sha is None:
        return "need"
    if want_sha and into_sha == want_sha:
        return "ok"
    return "conflict"


def _selftest_pure(check):
    check("있고 해시가 맞으면 ok", classify("a" * 64, "a" * 64) == "ok")
    check("없으면 need", classify("a" * 64, None) == "need")
    check("있는데 해시가 다르면 conflict(덮지 않는다)", classify("a" * 64, "b" * 64) == "conflict")
    # ⚠️ 원장에 해시가 없는 증거는 «맞다» 고 말할 근거가 없다 — 있어도 conflict 로 낸다.
    check("원장에 해시가 없으면 있어도 conflict", classify(None, "b" * 64) == "conflict")
    check("원장에 해시가 없고 파일도 없으면 need", classify(None, None) == "need")


# ---------------------------------------------------------------- 회수
def find_in_worktrees(rel, want_sha, worktrees):
    for w in worktrees:
        cand = os.path.join(w, rel)
        s = sha256_file(cand)
        if s is None:
            continue
        if want_sha and s != want_sha:
            continue                      # 같은 이름의 **다른** 파일이다. 옮기면 위조가 된다
        return cand, s
    return None, None


def find_in_git(repo, rel, want_sha, refs):
    for ref in refs:
        blob = git_out(repo, "show", f"{ref}:{rel}")
        if blob is None:
            continue
        if want_sha and sha256_bytes(blob) != want_sha:
            continue
        return ref, blob
    return None, None


def collect(ledger, case_ids, into, worktrees, refs, dry_run):
    state = json.load(open(ledger, encoding="utf-8"))
    by_id = {c["id"]: c for c in state.get("cases", [])}
    unknown = [cid for cid in case_ids if cid not in by_id]
    rows = []
    for cid in case_ids:
        c = by_id.get(cid)
        if c is None:
            continue
        for e in c.get("evidence", []):
            rel = e.get("path")
            if not rel:
                continue
            want = e.get("sha256")
            dest = os.path.join(into, rel)
            verdict = classify(want, sha256_file(dest))
            row = {"case": cid, "kind": e.get("kind"), "path": rel,
                   "state": verdict, "from": "", "note": ""}
            if verdict != "need":
                if verdict == "conflict":
                    row["note"] = ("원장 해시와 다른 파일이 이미 있다 — 덮지 않았다"
                                   if want else "원장에 sha256 이 없다(대조 불가)")
                rows.append(row)
                continue

            # ⚠️ 해시가 없는 증거는 **회수하지 않는다.** 대조할 기준이 없으니 무엇을 가져와도
            #   「맞다」고 말할 수 없고, 그 자리에 파일을 놓는 순간 다음 사람에게는 봉인된 증거처럼
            #   보인다 — 그게 증거 위조다. (원장 불변식상 PATH_REQUIRED 는 sha256 이 필수라
            #   여기 오는 것은 옛 데이터·손상뿐이다. 조용히 메우지 말고 목록에 낸다.)
            if not want:
                row["state"] = "missing"
                row["note"] = "원장에 sha256 이 없다 — 대조할 기준이 없어 회수하지 않았다"
                rows.append(row)
                continue

            src, _ = find_in_worktrees(rel, want, worktrees)
            if src:
                row["from"] = src
                if not dry_run:
                    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
                    shutil.copyfile(src, dest)
                    if sha256_file(dest) != want:
                        row["state"], row["note"] = "conflict", "복사본이 원장 해시와 다르다"
                        rows.append(row)
                        continue
                row["state"] = "copied"
                rows.append(row)
                continue

            ref, blob = find_in_git(into, rel, want, refs)
            if ref:
                row["from"] = f"git {ref}"
                if not dry_run:
                    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
                    with open(dest, "wb") as fh:
                        fh.write(blob)
                    if sha256_file(dest) != want:
                        row["state"], row["note"] = "conflict", "복원본이 원장 해시와 다르다"
                        rows.append(row)
                        continue
                row["state"] = "restored"
                rows.append(row)
                continue

            row["state"] = "missing"
            row["note"] = ("형제 워크트리에도 git 에도 **해시가 맞는 것이** 없다 — "
                           "워크트리를 이미 지웠거나 한 번도 커밋되지 않았다")
            rows.append(row)
    return rows, unknown


def render(rows, unknown, into, dry_run):
    out = []
    if unknown:
        out.append(f"⚠️ 원장에 없는 케이스: {', '.join(unknown)}")
    order = ["missing", "conflict", "copied", "restored", "ok"]
    rows = sorted(rows, key=lambda r: (order.index(r["state"]), r["case"], r["path"]))
    mark = {"ok": "·", "copied": "←", "restored": "←git", "conflict": "⚠️", "missing": "⛔"}
    out.append(f"[collect_evidence] 회차 트리 = {into}" + ("  (dry-run)" if dry_run else ""))
    out.append("| 상태 | 케이스 | 종류 | 경로 | 어디서 |")
    out.append("|---|---|---|---|---|")
    for r in rows:
        out.append(f"| {mark[r['state']]} {r['state']} | {r['case']} | {r['kind']} | "
                   f"`{r['path']}` | {r['from'] or r['note']} |")
    n = {k: sum(1 for r in rows if r["state"] == k) for k in order}
    out.append(f"합계 — 이미 있음 {n['ok']} · 워크트리에서 {n['copied']} · git 에서 {n['restored']} · "
               f"⚠️충돌 {n['conflict']} · ⛔없음 {n['missing']}")
    if n["missing"] or n["conflict"]:
        out.append("")
        out.append("⛔ 못 채운 것이 있다. **지어내지 마라** — 아래 둘 중 하나로 간다:")
        out.append("   · 그 증거가 정말 사라졌으면 `qa_case.py supersede-evidence … --why` 로 경위를 남긴다")
        out.append("     (⚠️ `capture`·`control_capture` 는 교체가 막혀 있다 — 케이스의 전제라서다)")
        out.append("   · 해시가 다른 파일이 이미 있으면 **덮지 말고** 어느 쪽이 맞는지 사람에게 묻는다")
    return "\n".join(out)


# ---------------------------------------------------------------- 자기검증
def selftest():
    fails, ran = [], [0]

    def check(name, cond):
        ran[0] += 1
        if not cond:
            fails.append(name)
            print(f"   ✗ {name}")

    _selftest_pure(check)

    sb = tempfile.mkdtemp(prefix="collect_evidence_selftest_")
    try:
        into = os.path.join(sb, "round")
        sib = os.path.join(sb, "fixwt")
        os.makedirs(os.path.join(into, "docs"), exist_ok=True)
        os.makedirs(os.path.join(sib, "build", "evidence", "c1"), exist_ok=True)
        os.makedirs(os.path.join(sib, "test"), exist_ok=True)

        def w(base, rel, body):
            p = os.path.join(base, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "wb").write(body.encode())
            return sha256_bytes(body.encode())

        # ① 형제 워크트리에만 있는 게이트 로그(gitignore 라 git 에는 영영 없다)
        g_rel = "build/evidence/c1/gate-01.log"
        g_sha = w(sib, g_rel, "ALL GREEN 1회차\n")
        # ② 커밋된 회귀 테스트 — 회차 트리엔 없고 git 에만 있다(G24)
        t_rel = "test/feature/x/x_test.dart"
        t_body = "@Tags(['regression'])\nvoid main() {}\n"
        # ③ 회차 트리에 이미 있고 해시도 맞는 것
        ok_rel = "docs/ok.md"
        ok_sha = w(into, ok_rel, "그대로 있다\n")
        # ④ 회차 트리에 있는데 **다른 내용** — 덮으면 안 된다
        cf_rel = "docs/conflict.md"
        w(into, cf_rel, "회차 트리의 판\n")
        cf_sha = sha256_bytes("원장이 기억하는 판\n".encode())
        # ⑤ 아무 데도 없다
        gone_rel = "docs/gone.png"
        gone_sha = "f" * 64
        # ⑥ 형제 트리에 **같은 이름 다른 내용** — 해시가 안 맞으니 옮기면 안 된다
        wrong_rel = "docs/wrong.md"
        w(sib, wrong_rel, "다른 파일이다\n")
        wrong_sha = sha256_bytes("원장이 기억하는 판\n".encode())
        # ⑦ 형제 트리에 있는데 **원장에 해시가 없다** — 대조 기준이 없어 회수하면 안 된다
        nosha_rel = "docs/nosha.md"
        w(sib, nosha_rel, "형제 트리엔 있다\n")

        # into 를 git 저장소로 만들고 ② 를 커밋한다
        def g(*a):
            subprocess.run(["git", "-C", into, *a], capture_output=True)
        g("init", "-q", "-b", "dev")
        g("config", "user.email", "t@t")
        g("config", "user.name", "t")
        t_sha = w(into, t_rel, t_body)
        g("add", "-A")
        g("commit", "-qm", "init")
        os.remove(os.path.join(into, t_rel))      # 회차 트리에서는 사라진 상태로 둔다

        ledger = os.path.join(sb, "cases.json")
        json.dump({"schema_version": 2, "cases": [{"id": "c1", "evidence": [
            {"kind": "gate", "path": g_rel, "sha256": g_sha},
            {"kind": "test", "path": t_rel, "sha256": t_sha},
            {"kind": "plan", "path": ok_rel, "sha256": ok_sha},
            {"kind": "plan", "path": cf_rel, "sha256": cf_sha},
            {"kind": "capture", "path": gone_rel, "sha256": gone_sha},
            {"kind": "plan", "path": wrong_rel, "sha256": wrong_sha},
            {"kind": "log", "path": nosha_rel},
            {"kind": "cause", "note": "경로 없는 증거는 건너뛴다"},
        ]}]}, open(ledger, "w", encoding="utf-8"))

        # ── dry-run 은 아무것도 안 만든다
        rows, unknown = collect(ledger, ["c1"], into, [sib], ["dev", "HEAD"], dry_run=True)
        st = {r["path"]: r["state"] for r in rows}
        check("dry-run 이 회수 계획을 낸다", st.get(g_rel) == "copied" and st.get(t_rel) == "restored")
        check("dry-run 이 파일을 만들었다", not os.path.exists(os.path.join(into, t_rel)))

        rows, unknown = collect(ledger, ["c1"], into, [sib], ["dev", "HEAD"], dry_run=False)
        st = {r["path"]: r["state"] for r in rows}
        check("경로 없는 증거를 행으로 냈다", len(rows) == 7)
        check("형제 워크트리의 게이트 로그를 못 가져왔다", st.get(g_rel) == "copied")
        check("  가져온 바이트가 원장 해시와 다르다",
              sha256_file(os.path.join(into, g_rel)) == g_sha)
        check("커밋된 회귀 테스트를 git 에서 못 복원했다(G24)", st.get(t_rel) == "restored")
        check("  복원한 바이트가 원장 해시와 다르다",
              sha256_file(os.path.join(into, t_rel)) == t_sha)
        check("이미 맞는 것을 건드렸다", st.get(ok_rel) == "ok")
        check("⚠️ 해시가 다른데 덮어썼다(증거 위조)", st.get(cf_rel) == "conflict")
        check("  그 파일이 실제로 안 바뀌었다",
              open(os.path.join(into, cf_rel), encoding="utf-8").read() == "회차 트리의 판\n")
        check("없는 것을 지어냈다", st.get(gone_rel) == "missing")
        check("  없는 것을 파일로 만들었다", not os.path.exists(os.path.join(into, gone_rel)))
        check("⚠️ 형제 트리의 **같은 이름 다른 내용** 을 옮겼다", st.get(wrong_rel) == "missing")
        check("  그래서 회차 트리에 안 생겼다", not os.path.exists(os.path.join(into, wrong_rel)))
        check("⚠️ 해시 없는 증거를 형제 트리에서 회수했다(대조 기준이 없다)",
              st.get(nosha_rel) == "missing")
        check("  그래서 회차 트리에 안 생겼다(해시 없음)",
              not os.path.exists(os.path.join(into, nosha_rel)))
        check("원장에 없는 케이스를 조용히 넘겼다",
              collect(ledger, ["c1", "nope"], into, [sib], ["dev"], True)[1] == ["nope"])

        # ── 두 번 돌려도 같은 답(멱등) — 회수한 뒤에는 전부 ok 여야 한다
        rows2, _ = collect(ledger, ["c1"], into, [sib], ["dev", "HEAD"], dry_run=False)
        st2 = {r["path"]: r["state"] for r in rows2}
        check("두 번째 실행에서 회수분이 ok 로 안 남는다",
              st2.get(g_rel) == "ok" and st2.get(t_rel) == "ok")

        # ── 종료코드 계약
        check("못 채운 게 있으면 비0 이어야",
              any(r["state"] in ("missing", "conflict") for r in rows2))
    finally:
        shutil.rmtree(sb, ignore_errors=True)

    MIN_CHECKS = 24
    # ⚠️ 실패 수만 세면 «검사가 0건 돌았다» 와 «문제가 없다» 가 같은 색이다(형제 스크립트와 같은 이유).
    if ran[0] < MIN_CHECKS:
        fails.append(f"검사가 {ran[0]}건만 돌았다 — 최소 {MIN_CHECKS}건")
        print(f"   ✗ {fails[-1]}")
    print(f"[collect_evidence] selftest {'FAIL' if fails else 'PASS'} "
          f"({len(fails)} 실패 · {ran[0]}건 돎, 최소 {MIN_CHECKS})")
    return 1 if fails else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="collect_evidence")
    ap.add_argument("--ledger", help="cases.json 절대경로")
    ap.add_argument("--case", action="append", default=[], help="케이스 id(여러 번)")
    ap.add_argument("--into", default=ROOT, help="증거를 모을 트리(기본: 이 스크립트가 있는 트리)")
    ap.add_argument("--from", dest="froms", action="append", default=[],
                    help="찾아볼 워크트리(여러 번). 안 주면 `git worktree list` 전부")
    ap.add_argument("--ref", action="append", default=[],
                    help=f"git 에서 찾을 ref(여러 번). 기본 {', '.join(DEFAULT_REFS)}")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)

    if a.selftest:
        return selftest()
    if not a.ledger or not a.case:
        ap.error("--ledger 와 --case 가 필요하다 (자기검증은 --selftest)")
    if not os.path.isfile(a.ledger):
        print(f"[collect_evidence] ✗ 원장이 없다: {a.ledger}", file=sys.stderr)
        return 2

    into = os.path.abspath(a.into)
    worktrees = [os.path.abspath(w) for w in a.froms] or sibling_worktrees(into, into)
    refs = a.ref or list(DEFAULT_REFS)
    rows, unknown = collect(a.ledger, a.case, into, worktrees, refs, a.dry_run)
    if a.json:
        print(json.dumps({"into": into, "rows": rows, "unknown": unknown},
                         ensure_ascii=False, indent=2))
    else:
        print(render(rows, unknown, into, a.dry_run))
    bad = [r for r in rows if r["state"] in ("missing", "conflict")]
    return 1 if (bad or unknown) else 0


if __name__ == "__main__":
    sys.exit(main())
