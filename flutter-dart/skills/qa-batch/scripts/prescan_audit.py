#!/usr/bin/env python3
"""prescan_audit — qa 스캔 담당자(0a 선스캔)가 묶음 경계를 얼마나 맞혔는지 회차마다 세어 한 곳에 모은다.

왜 만들었나(2026-11-25 «Claude 설정 결정 3차» T2). 사용자가 선스캔 에이전트(qa-prescan)의 effort 를 «바로 xhigh 로 내린다»
를 고르며 메모를 남겼다: «다만, 나중에 max에서 내려서 잠재적 이슈가 더 많이 발생했는지 비교할 수 있게 따로 어디에 모아둘 수
있도록 해줘볼래?». 선스캔이 내는 `files` 가 묶음 경계를 정하므로, 빗나가면 두 묶음이 같은 파일을 고치게 되고 그 값은 3단계 충돌·
게이트 재실행으로 돌아온다(qa-prescan.md 머리말). 그래서 그 «빗나감» 을 회차마다 같은 방법으로 세어 effort 값과 함께 남긴다.

무엇을 세나(회차 하나):
  · cases · batches          — 선스캔한 케이스 수, 계획의 묶음 수
  · corrected_cases          — 오케스트레이터가 선스캔 결과를 손으로 고친 케이스 수(원본 prescan 과 고친 판 prescan-corrected·prescan-vN 의 files 가 다름)
  · merged_batches           — 회차 기간에 dev 로 머지된 PR 을 찾은 묶음 수(못 찾은 묶음은 세지 않는다)
  · missed_files · batches_with_miss — 묶음 PR 이 실제로 바꾼 앱 파일 가운데 원본 선스캔이 짚지 못한 것(디렉터리 항목은 그 아래 파일을 덮는다)
  · overlap_files            — 회차 안에서 두 묶음 이상의 PR 이 함께 바꾼 앱 파일(묶음 경계가 실제로 겹친 곳)
  · effort · model           — 그 회차 선스캔의 값(새 회차는 roles.json 의 prescan, 지난 회차는 --effort 로 준다)
묶음 목록은 run-manifest.json 의 batches(실제로 돈 묶음)를 먼저 쓰고, 없을 때만 batch-plan 을 쓴다. 머지는 회차 시작부터 --until(기본은 지금)까지 센다.
«앱 파일» 은 lib/ · test/ · assets/ · packages/ · ios/ · android/ 아래 파일이다. 원장·문서·하네스는 묶음 경계와 상관이 적어 뺀다.

자리: 레포의 `docs/renew-guide/qa-cases/prescan-audit.jsonl` — 한 줄이 한 회차(run_id 로 덮어쓴다). qa-cases 원장 폴더라
게이트 뒤에 덧붙여도 게이트를 다시 돌리지 않는다(pr_ready «원장만 바뀐 경우»).

  사용:
    prescan_audit.py round --dir <회차 폴더> [--effort max|xhigh|…] [--ref origin/dev] [--until <ISO>] [--append [<기록 파일>]] [--repo <레포>]
    prescan_audit.py report [--ledger <기록 파일>]          # effort 값별로 묶어 비율을 낸다
    prescan_audit.py --selftest
  종료: 0 정상 · 2 사용법 오류·회차 폴더에 필요한 파일이 없음
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
LEDGER = "docs/renew-guide/qa-cases/prescan-audit.jsonl"
APP_PREFIXES = ("lib/", "test/", "assets/", "packages/", "ios/", "android/")
MERGE_RE = re.compile(r"^Merge pull request #(\d+) from [^/\s]+/(.+)$")


class UsageError(Exception):
    pass


def _read_rows(p):
    """prescan.json(배열 또는 {"cases"|"prescan": [...]}) · prescan.jsonl → {case_id: files 목록 또는 None}."""
    text = Path(p).read_text(encoding="utf-8")
    rows = []
    if p.suffix == ".jsonl":
        rows = [json.loads(l) for l in text.splitlines() if l.strip()]
    else:
        d = json.loads(text)
        rows = d if isinstance(d, list) else (d.get("cases") or d.get("prescan") or [])
    out = {}
    for r in rows:
        if isinstance(r, dict) and r.get("case_id"):
            f = r.get("files")
            out[r["case_id"]] = sorted(set(f)) if isinstance(f, list) else None
    return out


def _pick(d, stem):
    """회차 폴더에서 stem(prescan · batch-plan)의 원본과 마지막 고친 판을 고른다."""
    cands = [p for p in d.iterdir() if p.is_file() and p.name.startswith(stem) and p.suffix in (".json", ".jsonl")]
    base = [p for p in cands if p.stem == stem]
    def ver(p):
        m = re.search(r"-v(\d+)$", p.stem)
        return (1 if "corrected" in p.stem else 0, int(m.group(1)) if m else 0, p.stat().st_mtime)
    fixed = sorted([p for p in cands if p.stem != stem and ("corrected" in p.stem or re.search(r"-v\d+$", p.stem))], key=ver)
    return (base[0] if base else None), (fixed[-1] if fixed else None)


def _git(repo, *args):
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if p.returncode != 0:
        raise UsageError(f"git {' '.join(args[:2])} 실패: {p.stderr.strip()[:200]}")
    return p.stdout


def _merges(repo, ref, since, until):
    """ref 의 첫 부모 줄에서 since~until 에 들어온 «Merge pull request #N from org/<branch>» → {branch: [sha…]}."""
    args = ["log", ref, "--first-parent", "--merges", "--format=%H%x09%cI%x09%s", f"--since={since}"]
    if until:
        args.append(f"--until={until}")
    out = {}
    for line in _git(repo, *args).splitlines():
        sha, _when, subj = (line.split("\t", 2) + ["", ""])[:3]
        m = MERGE_RE.match(subj.strip())
        if m:
            out.setdefault(m.group(2).strip(), []).append(sha)
    return out


def _changed(repo, sha):
    return [f for f in _git(repo, "diff", "--name-only", f"{sha}^1", sha).splitlines() if f]


def _covered(path, predicted):
    return any(path == e or path.startswith(e.rstrip("/") + "/") for e in predicted)


def _current_effort():
    try:
        roles = json.loads((REPO / ".claude/skills/qa-batch/roles.json").read_text(encoding="utf-8"))["roles"]
        r = roles["prescan"]
        return r.get("effort"), r.get("model_alias")
    except (OSError, KeyError, ValueError):
        return None, None


def audit_round(rdir, ref="origin/dev", until=None, effort=None, model=None, repo=REPO):
    rdir = Path(rdir)
    man_p = rdir / "run-manifest.json"
    if not man_p.is_file():
        raise UsageError(f"run-manifest.json 이 없다: {rdir}")
    man = json.loads(man_p.read_text(encoding="utf-8"))
    pre_p, pre_fix_p = _pick(rdir, "prescan")
    plan_base, plan_fix = _pick(rdir, "batch-plan")
    plan_p = plan_fix or plan_base
    if pre_p is None or (plan_p is None and not man.get("batches")):
        raise UsageError(f"선스캔(prescan.*)이나 묶음 목록(run-manifest 의 batches · batch-plan.*)이 없다: {rdir}")
    pre = _read_rows(pre_p)
    pre_fix = _read_rows(pre_fix_p) if pre_fix_p else {}
    # 묶음은 매니페스트(실제로 돈 묶음)를 먼저 쓴다. 계획 파일은 고친 판이 여럿이라 어느 것이 실행됐는지 알 수 없다(261116 은 v2 가 아니라 처음 계획이 돌았다).
    man_batches = [b for b in man.get("batches") or [] if isinstance(b, dict) and b.get("branch")]
    if man_batches:
        batches = [{"branch": b["branch"], "cases": b.get("case_ids") or b.get("cases") or []} for b in man_batches]
        batch_src = "run-manifest.json"
    else:
        plan = json.loads(plan_p.read_text(encoding="utf-8"))
        batches = [b for b in plan.get("batches") or [] if isinstance(b, dict) and b.get("branch")]
        batch_src = plan_p.name
    since = man.get("started_at")
    if not since:
        raise UsageError("run-manifest.json 에 started_at 이 없다")
    # 끝 시각(ended_at)으로 자르지 않는다 — 묶음 PR 은 회차를 닫은 뒤에 머지되기도 한다(261109·261116 실측). 지난 회차를 셀 때는
    #   --until 에 다음 회차 시작 시각을 줘서, 같은 이름의 브랜치가 다음 회차에 다시 머지된 것이 섞이지 않게 한다.
    merges = _merges(repo, ref, since, until)
    corrected = sorted(c for c, f in pre_fix.items() if c in pre and pre[c] != f)
    per_batch, file_owner = [], {}
    no_prescan = sorted({c for b in batches for c in b.get("cases") or [] if c not in pre})
    for b in batches:
        predicted = sorted({x for c in b.get("cases") or [] for x in (pre.get(c) or [])})
        shas = merges.get(b["branch"], [])
        actual = sorted({f for s in shas for f in _changed(repo, s) if f.startswith(APP_PREFIXES)})
        missed = [f for f in actual if not _covered(f, predicted)]
        # 넓게 잡은 항목 — 선스캔이 적었지만 그 묶음 PR 이 그 아래 파일을 하나도 안 바꾼 것(묶음이 불필요하게 합쳐지는 쪽의 신호)
        unused = [e for e in predicted if not any(_covered(f, [e]) for f in actual)] if shas else []
        for f in actual:
            file_owner.setdefault(f, set()).add(b["branch"])
        per_batch.append({"branch": b["branch"], "cases": b.get("cases") or [], "merged": bool(shas),
                          "prs": len(shas), "app_files": len(actual), "missed": missed, "unused_predicted": unused})
    overlap = sorted(f for f, owners in file_owner.items() if len(owners) > 1)
    eff, mdl = _current_effort()
    merged = [p for p in per_batch if p["merged"]]
    missed_all = [f for p in merged for f in p["missed"]]
    return {
        "run_id": man.get("run_id") or rdir.name, "round_dir": rdir.name, "started_at": since,
        "effort": effort or eff, "model": model or mdl,
        "prescan_file": pre_p.name, "corrected_file": pre_fix_p.name if pre_fix_p else None, "batches_from": batch_src, "until": until,
        "cases": len(pre), "batches": len(batches), "merged_batches": len(merged),
        "corrected_cases": len(corrected), "corrected_case_ids": corrected,
        "missed_files": len(missed_all), "batches_with_miss": sum(1 for p in merged if p["missed"]),
        # 선스캔 계약(qa-prescan.md)은 lib 파일을 예측하고 테스트 파일은 꼭 적으라고 하지 않는다 — 효과는 lib 쪽에서 본다
        "missed_lib": sum(1 for f in missed_all if not f.startswith("test/")), "missed_test": sum(1 for f in missed_all if f.startswith("test/")),
        "unused_predicted": sum(len(p["unused_predicted"]) for p in merged),
        "unmerged_batches": [p["branch"] for p in per_batch if not p["merged"]], "cases_without_prescan": no_prescan,
        "round_open": man.get("ended_at") is None,
        "overlap_files": overlap, "per_batch": per_batch,
        "audited_at": _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat(),
    }


def append(row, ledger):
    ledger = Path(ledger)
    rows = []
    if ledger.is_file():
        rows = [json.loads(l) for l in ledger.read_text(encoding="utf-8").splitlines() if l.strip()]
    rows = [r for r in rows if r.get("run_id") != row["run_id"]] + [row]
    rows.sort(key=lambda r: r.get("started_at") or "")
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
    return len(rows)


def report(ledger):
    rows = [json.loads(l) for l in Path(ledger).read_text(encoding="utf-8").splitlines() if l.strip()]
    groups = {}
    for r in rows:
        groups.setdefault(f"{r.get('model')}·{r.get('effort')}", []).append(r)
    lines = ["| 선스캔 값 | 회차(열린 회차) | 케이스 | 손으로 고친 케이스 | 머지된 묶음 | 놓친 파일이 있던 묶음 | 놓친 앱 파일(lib · test) | 넓게 잡은 항목 | 두 묶음이 함께 고친 파일 |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for k, rs in groups.items():
        c = sum(r["cases"] for r in rs)
        if not c:
            lines.append(f"| {k} | {len(rs)} | 0 | - | - | - | - | - | - |")
            continue
        cc = sum(r["corrected_cases"] for r in rs)
        mb = sum(r["merged_batches"] for r in rs)
        bm = sum(r["batches_with_miss"] for r in rs)
        op = sum(1 for r in rs if r.get("round_open"))
        lines.append(f"| {k} | {len(rs)}({op}) | {c} | {cc} ({cc / c:.0%}) | {mb} | {bm} ({(bm / mb) if mb else 0:.0%}) | "
                     f"{sum(r.get('missed_lib', 0) for r in rs)} · {sum(r.get('missed_test', 0) for r in rs)} | "
                     f"{sum(r.get('unused_predicted', 0) for r in rs)} | {sum(len(r['overlap_files']) for r in rs)} |")
    return "\n".join(lines)


# ---------------------------------------------------------------- 자기 시험
def selftest():
    fails, ran = [], [0]

    def check(name, ok):
        ran[0] += 1
        if not ok:
            fails.append(name)

    with tempfile.TemporaryDirectory(prefix="prescan_audit_") as td:
        T = Path(td)
        repo = T / "repo"
        repo.mkdir()
        g = lambda *a, **k: subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, **k)  # noqa: E731
        env = dict(os.environ, GIT_AUTHOR_DATE="", GIT_COMMITTER_DATE="")
        g("init", "-q", "-b", "dev")
        g("config", "user.email", "t@example.com")
        g("config", "user.name", "t")

        def commit(files, msg, date):
            for f, body in files.items():
                p = repo / f
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(body, encoding="utf-8")
            g("add", "-A")
            e = dict(env, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
            subprocess.run(["git", "-C", str(repo), "commit", "-qm", msg], env=e, capture_output=True)

        def merge(branch, n, date):
            e = dict(env, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
            subprocess.run(["git", "-C", str(repo), "checkout", "-q", "dev"], capture_output=True)
            subprocess.run(["git", "-C", str(repo), "merge", "-q", "--no-ff", branch, "-m",
                            f"Merge pull request #{n} from org/{branch}"], env=e, capture_output=True)

        commit({"lib/shared.dart": "0", "lib/a.dart": "0", "lib/b.dart": "0", "docs/x.md": "0"}, "base", "2026-11-01T00:00:00Z")
        # 회차 전의 같은 이름 브랜치 머지 — 기간 밖이라 세지 않아야 한다
        g("checkout", "-q", "-b", "fix/a")
        commit({"lib/old.dart": "old"}, "old a", "2026-11-02T00:00:00Z")
        merge("fix/a", 1, "2026-11-02T01:00:00Z")
        g("branch", "-q", "-D", "fix/a")
        # 회차 안의 두 묶음 — 둘 다 lib/shared.dart 를 고친다
        g("checkout", "-q", "-b", "fix/a")
        commit({"lib/a.dart": "1", "lib/shared.dart": "1", "docs/x.md": "1"}, "a", "2026-11-10T00:00:00Z")
        g("checkout", "-q", "dev")
        g("checkout", "-q", "-b", "fix/b")
        commit({"lib/feature/b/b2.dart": "1", "lib/shared.dart": "2"}, "b", "2026-11-10T00:10:00Z")
        merge("fix/a", 2, "2026-11-10T02:00:00Z")
        r = subprocess.run(["git", "-C", str(repo), "merge", "-q", "--no-ff", "fix/b", "-m", "Merge pull request #3 from org/fix/b"],
                           env=dict(env, GIT_AUTHOR_DATE="2026-11-10T03:00:00Z", GIT_COMMITTER_DATE="2026-11-10T03:00:00Z"),
                           capture_output=True, text=True)
        if r.returncode != 0:      # shared.dart 충돌 — 실제 회차처럼 b 쪽으로 풀고 머지 커밋을 만든다
            (repo / "lib/shared.dart").write_text("2", encoding="utf-8")
            g("add", "-A")
            subprocess.run(["git", "-C", str(repo), "commit", "-qm", "Merge pull request #3 from org/fix/b"],
                           env=dict(env, GIT_AUTHOR_DATE="2026-11-10T03:00:00Z", GIT_COMMITTER_DATE="2026-11-10T03:00:00Z"),
                           capture_output=True)
        rd = T / "qa-round-test"
        rd.mkdir()
        (rd / "run-manifest.json").write_text(json.dumps({"run_id": "run_test", "started_at": "2026-11-09T00:00:00Z", "ended_at": None}), encoding="utf-8")
        (rd / "prescan.jsonl").write_text(
            json.dumps({"case_id": "c1", "files": ["lib/a.dart"]}) + "\n" + json.dumps({"case_id": "c2", "files": ["lib/feature/b"]}) + "\n", encoding="utf-8")
        (rd / "prescan-v2.jsonl").write_text(
            json.dumps({"case_id": "c1", "files": ["lib/a.dart", "lib/shared.dart"]}) + "\n" + json.dumps({"case_id": "c2", "files": ["lib/feature/b"]}) + "\n", encoding="utf-8")
        (rd / "batch-plan.json").write_text(json.dumps({"batches": [
            {"branch": "fix/a", "cases": ["c1"]}, {"branch": "fix/b", "cases": ["c2"]}, {"branch": "fix/never", "cases": []}]}), encoding="utf-8")

        row = audit_round(rd, ref="dev", effort="xhigh", model="sonnet", repo=repo)
        check("놓친 앱 파일을 lib 와 test 로 나눈다", row["missed_lib"] == 2 and row["missed_test"] == 0)
        check("머지를 못 찾은 묶음을 이름으로 남긴다", row["unmerged_batches"] == ["fix/never"])
        check("열린 회차(끝 시각 없음)를 표시한다", row["round_open"] is True)
        # .json 입력(배열)과 고친 판 고르기(corrected 가 -vN 보다 뒤)
        js = T / "qa-round-json"
        js.mkdir()
        (js / "run-manifest.json").write_text(json.dumps({"run_id": "run_js", "started_at": "2026-11-09T00:00:00Z", "ended_at": "2026-11-11T00:00:00Z",
                                                          "batches": [{"branch": "fix/a", "case_ids": ["c1"]}]}), encoding="utf-8")
        (js / "prescan.json").write_text(json.dumps([{"case_id": "c1", "files": ["lib/a.dart", "lib/unused.dart"]}]), encoding="utf-8")
        (js / "prescan-v2.json").write_text(json.dumps({"cases": [{"case_id": "c1", "files": ["lib/a.dart"]}]}), encoding="utf-8")
        (js / "prescan-corrected.json").write_text(json.dumps([{"case_id": "c1", "files": ["lib/a.dart", "lib/shared.dart"]}]), encoding="utf-8")
        jrow = audit_round(js, ref="dev", effort="max", model="sonnet", repo=repo)
        check("★ .json(배열) 선스캔을 읽는다", jrow["cases"] == 1 and jrow["prescan_file"] == "prescan.json")
        check("고친 판이 여럿이면 corrected 를 쓴다", jrow["corrected_file"] == "prescan-corrected.json" and jrow["corrected_cases"] == 1)
        check("★ 넓게 잡은 항목(예측했지만 PR 이 안 바꾼 것)을 센다", jrow["unused_predicted"] == 1
              and jrow["per_batch"][0]["unused_predicted"] == ["lib/unused.dart"] and jrow["round_open"] is False)
        man_rd = T / "qa-round-man"
        man_rd.mkdir()
        for f in ("prescan.jsonl", "prescan-v2.jsonl", "batch-plan.json"):
            (man_rd / f).write_text((rd / f).read_text(encoding="utf-8"), encoding="utf-8")
        (man_rd / "run-manifest.json").write_text(json.dumps({"run_id": "run_man", "started_at": "2026-11-09T00:00:00Z",
                                                              "batches": [{"branch": "fix/b", "case_ids": ["c2"]}]}), encoding="utf-8")
        mrow = audit_round(man_rd, ref="dev", effort="xhigh", model="sonnet", repo=repo)
        check("★ 매니페스트에 묶음이 있으면 계획보다 먼저 쓴다", mrow["batches"] == 1 and mrow["batches_from"] == "run-manifest.json")
        early = audit_round(rd, ref="dev", until="2026-11-10T02:30:00Z", effort="xhigh", model="sonnet", repo=repo)
        check("--until 뒤의 머지는 세지 않는다", early["merged_batches"] == 1 and early["overlap_files"] == [])
        pb = {p["branch"]: p for p in row["per_batch"]}
        check("케이스·묶음 수를 센다", row["cases"] == 2 and row["batches"] == 3)
        check("★ 손으로 고친 케이스(원본과 고친 판의 files 가 다름)를 센다", row["corrected_cases"] == 1 and row["corrected_case_ids"] == ["c1"])
        check("회차 기간에 머지된 PR 만 찾는다(같은 이름의 지난 머지는 뺀다)", pb["fix/a"]["prs"] == 1 and "lib/old.dart" not in str(pb["fix/a"]))
        check("머지를 못 찾은 묶음은 merged=false 이고 세지 않는다", pb["fix/never"]["merged"] is False and row["merged_batches"] == 2)
        check("★ 원본 선스캔이 놓친 앱 파일을 센다", pb["fix/a"]["missed"] == ["lib/shared.dart"] and pb["fix/b"]["missed"] == ["lib/shared.dart"])
        check("디렉터리 항목은 그 아래 파일을 덮는다", "lib/feature/b/b2.dart" not in pb["fix/b"]["missed"])
        check("앱 파일만 센다(docs 는 뺀다)", "docs/x.md" not in str(row["per_batch"]))
        check("★ 두 묶음이 함께 고친 앱 파일을 센다", row["overlap_files"] == ["lib/shared.dart"])
        check("합계: 놓친 파일 2 · 놓친 묶음 2", row["missed_files"] == 2 and row["batches_with_miss"] == 2)
        check("effort·model 을 남긴다", row["effort"] == "xhigh" and row["model"] == "sonnet")

        led = T / "ledger.jsonl"
        n1 = append(row, led)
        n2 = append(row, led)
        check("같은 회차는 덮어쓴다(한 줄)", n1 == 1 and n2 == 1)
        old = dict(row, run_id="run_old", started_at="2026-10-01T00:00:00Z", effort="max", corrected_cases=0, batches_with_miss=0,
                   missed_files=0, overlap_files=[])
        append(old, led)
        rep = report(led)
        check("report 는 effort 값별로 줄을 낸다", "sonnet·max" in rep and "sonnet·xhigh" in rep)
        check("report 의 xhigh 줄에 손으로 고친 비율·lib/test·넓게 잡음·겹친 파일 수가 있다", "| sonnet·xhigh | 1(1) | 2 | 1 (50%) | 2 | 2 (100%) | 2 · 0 | 0 | 1 |" in rep)
        (T / "empty.jsonl").write_text(json.dumps(dict(old, run_id="run_zero", cases=0)) + "\n", encoding="utf-8")
        check("케이스가 0인 회차만 있으면 나누기 없이 빈 칸으로 낸다", "| sonnet·max | 1 | 0 | - |" in report(T / "empty.jsonl"))

        bad = T / "empty-round"
        bad.mkdir()
        p = subprocess.run([sys.executable, __file__, "round", "--dir", str(bad), "--repo", str(repo), "--ref", "dev"], capture_output=True, text=True)
        check("회차 폴더에 매니페스트가 없으면 조용히 빈 줄을 내지 않고 거부한다(종료코드 2)", p.returncode == 2 and p.stdout == "")
        (bad / "run-manifest.json").write_text(json.dumps({"run_id": "x", "started_at": "2026-11-01T00:00:00Z"}), encoding="utf-8")
        p = subprocess.run([sys.executable, __file__, "round", "--dir", str(bad), "--repo", str(repo), "--ref", "dev"], capture_output=True, text=True)
        check("선스캔·계획 파일이 없어도 거부한다(종료코드 2)", p.returncode == 2 and "prescan" in p.stderr)
        stale = T / "qa-round-stale"
        stale.mkdir()
        (stale / "run-manifest.json").write_text(json.dumps({"run_id": "run_stale", "started_at": "2026-12-01T00:00:00Z",
                                                             "batches": [{"branch": "fix/a", "case_ids": ["c1"]}]}), encoding="utf-8")
        (stale / "prescan.jsonl").write_text(json.dumps({"case_id": "c1", "files": ["lib/a.dart"]}) + "\n", encoding="utf-8")
        p = subprocess.run([sys.executable, __file__, "round", "--dir", str(stale), "--repo", str(repo), "--ref", "dev", "--append", str(T / "x.jsonl")],
                           capture_output=True, text=True)
        check("★ 머지된 묶음이 하나도 없으면 경고하고 --append 를 거부한다(묵은 ref 로 빈 줄이 쌓이지 않게)",
              p.returncode == 2 and "머지를 못 찾은 묶음" in p.stderr and not (T / "x.jsonl").exists())

    MIN_CHECKS = 25
    if ran[0] < MIN_CHECKS:
        fails.append(f"검사가 {ran[0]}건만 돌았다 — 최소 {MIN_CHECKS}건")
    for f in fails:
        print(f"SELFTEST FAIL: {f}", file=sys.stderr)
    print(f"[prescan_audit] selftest {'FAIL' if fails else 'PASS'} ({len(fails)} 실패 · {ran[0]}건 돎, 최소 {MIN_CHECKS})")
    return 1 if fails else 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--selftest"]:
        return selftest()
    ap = argparse.ArgumentParser(prog="prescan_audit.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("round")
    r.add_argument("--dir", required=True)
    r.add_argument("--effort")
    r.add_argument("--model")
    r.add_argument("--ref", default="origin/dev")
    r.add_argument("--until")
    r.add_argument("--repo", default=str(REPO))
    r.add_argument("--append", nargs="?", const=str(REPO / LEDGER))
    s = sub.add_parser("report")
    s.add_argument("--ledger", default=str(REPO / LEDGER))
    a = ap.parse_args(argv)
    try:
        if a.cmd == "round":
            row = audit_round(a.dir, a.ref, a.until, a.effort, a.model, Path(a.repo))
            if row["unmerged_batches"]:
                print(f"[prescan_audit] ⚠️ {a.ref} 에서 머지를 못 찾은 묶음: {', '.join(row['unmerged_batches'])} — "
                      f"아직 머지 전이거나 {a.ref} 가 묵었다(git fetch origin dev 뒤 다시 돌린다)", file=sys.stderr)
            if row["cases_without_prescan"]:
                print(f"[prescan_audit] ⚠️ 선스캔에 없는 케이스: {', '.join(row['cases_without_prescan'])} — 그 묶음의 앱 파일은 모두 «놓침» 으로 센다",
                      file=sys.stderr)
            if a.append and row["merged_batches"] == 0:
                raise UsageError("머지된 묶음을 하나도 못 찾아 기록하지 않는다 — 머지가 끝났는지, origin/dev 를 받았는지 확인한다")
            if a.append:
                n = append(row, a.append)
                print(f"[prescan_audit] {row['run_id']} 을 기록했다({a.append} · {n}회차)", file=sys.stderr)
            print(json.dumps({k: v for k, v in row.items() if k != "per_batch"}, ensure_ascii=False))
            return 0
        print(report(a.ledger))
        return 0
    except UsageError as exc:
        print(f"[prescan_audit] ❌ {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
