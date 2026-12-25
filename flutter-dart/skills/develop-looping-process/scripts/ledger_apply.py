#!/usr/bin/env python3
"""ledger_apply — 검증 결과를 다수결로 세고(tally), 진행판·QA 원장 기록 여러 줄을 사본에서 먼저 돌려 본 뒤 한 번에 적는다(run).

  tally  검증자 결과 JSON 여러 개를 읽어 항목마다 다수결로 확정하고 HIGH·MED·LOW 수와, 적을 기록 명령(계획 JSON)을 낸다.
         다수결 규칙은 isolated-adversarial-verifier.md 정본 그대로다:
           · 동수·불확실(UNSURE)은 결함이다. 검증자가 2명이면 한 명만 결함이라고 해도 결함이다.
           · RARE 는 검증자가 모두 해당 항목에 RARE 일 때만 RARE 다. 하나라도 GAP 이면 GAP 이다.
           · 결함의 심각도는 결함이라고 한 표 가운데 가장 높은 것이다. 심각도가 없는 결함 표는 불확실이라 HIGH 로 본다.
         입력 형식 둘을 받는다.
           행 판정형 — 항목마다 verdict 가 있다(P5 의 [{"scenario_id","verdict","severity",…}] 등).
           지적형    — 항목이 곧 결함 지적이다(verdict 없음. P3 의 [{"widget","severity",…}] 등). 같은 키를 든 검증자 수가 표다.
         파일은 JSON 배열이거나 {"verifier","model","items":[…]} 이다. 마크다운 코드 울타리와 앞뒤 글은 벗긴다.
         ⚠️ 한 명만 짚은 지적의 사실 확인(파일:줄을 열어 보는 일)은 이 도구가 하지 않는다. 결과의 single_vote_defects 를 보고 지휘 세션이 한다.
         ⚠️ 검증자가 새로 찾은 엣지에 서로 다른 이름을 붙이면 둘로 센다(과거 30라운드 재집계에서 1번). 내용이 같으면 --same 으로 합친다.
  run    계획 JSON 의 기록 명령을 원장 사본에서 차례로 돌려 보고, 모두 통과할 때만 진짜 원장에 같은 순서로 적는다.
         사본에서 하나라도 거부되면 진짜 원장은 건드리지 않고 거부된 줄과 그 출력을 낸다.

  사용:
    ledger_apply.py tally <결과.json> [...] [--dlp <트랙> <리비전> --phase P3|P4|P5] [--qa <케이스> --round N --mode device|code_capture]
                          [--author-id <작업자 ID>] [--out <계획.json>]
    ledger_apply.py run <계획.json> [--worktree <절대경로>] [--dry-run]
    ledger_apply.py --selftest

  계획 JSON: {"ops": [{"tool": "dlp", "args": ["add-cycle", "<트랙>", "v1", "--phase", "P5", …]},
                      {"tool": "qa",  "args": ["set-verify", "<케이스>", "--round", "1", …]}],
              "qa_ledger": "<cases.json 경로, 없으면 이 트리의 것>"}
  마지막 줄은 늘 ::ledger-apply::<json> 이다.
  exit: 0 됐다 · 1 사본에서 거부됐다(진짜 원장은 그대로) · 2 진짜 원장에 적다가 멈췄다(applied 까지 적혔다) · 3 입력이 틀렸다
"""
from __future__ import annotations

from pathlib import Path

import dlp

import argparse
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
MARK = "::ledger-apply::"
FENCE = "\x60" * 3
SEV_RANK = {"HIGH": 3, "MED": 2, "LOW": 1}
DEFECT = {"GAP", "FAIL", "UNSURE", "DEFECT", "UNSOUND"}
KEYS = ("scenario_id", "id", "row", "widget", "item", "key")


def finish(res, rc):
    res["exit"] = rc
    print(MARK + json.dumps(res, ensure_ascii=False, sort_keys=True), flush=True)
    return rc


# ---------------------------------------------------------------- tally
def norm_sev(v):
    s = str(v or "").strip().upper()
    return {"HIGH": "HIGH", "H": "HIGH", "MED": "MED", "MEDIUM": "MED", "M": "MED", "MID": "MED", "LOW": "LOW",
            "L": "LOW"}.get(s)


def load_verdicts(path, require_id=False):
    raw = open(path, encoding="utf-8").read().strip()
    m = re.search(re.escape(FENCE) + r"(?:json)?\s*(.*?)" + re.escape(FENCE), raw, re.S)
    if m:
        raw = m.group(1).strip()
    if not raw.startswith(("[", "{")):                       # 앞에 글이 붙었으면 첫 JSON 덩어리부터
        idx = [x for x in (raw.find("["), raw.find("{")) if x >= 0]
        if not idx:
            raise ValueError(f"{path}: JSON 이 없다")
        raw = raw[min(idx):]
    try:
        data, _ = json.JSONDecoder().raw_decode(raw)
    except ValueError as e:
        raise ValueError(f"{path}: JSON 을 못 읽었다({e})")
    name = os.path.splitext(os.path.basename(path))[0]
    ident = data.get("verifier") if isinstance(data, dict) else None
    model = data.get("model") if isinstance(data, dict) else None
    if require_id and not (isinstance(ident, str) and ident):
        raise ValueError(f"{path}: 실제 검증자의 verifier ID가 필요하다")
    if isinstance(data, dict):
        name = data.get("verifier") or name
        data = data.get("items", data.get("findings"))
    if not isinstance(data, list):
        raise ValueError(f"{path}: 항목 배열이 아니다")
    codex = (isinstance(ident, str) and ident.lower().startswith(("codex:", "/root/"))
             or isinstance(model, str) and model.lower().startswith("gpt-"))
    return str(name), data, codex


def item_key(it):
    for k in KEYS:
        if it.get(k) not in (None, ""):
            return str(it[k]).strip()
    return None


def tally(files, same=None, *, identified=False):
    alias = {}
    for pair in same or []:                      # --same X1=EXTRA-1 : 이름만 다른 같은 지적을 앞 이름으로 합친다
        keep, _, other = pair.partition("=")
        for o in other.split(","):
            if keep.strip() and o.strip():
                alias[o.strip()] = keep.strip()
    if len({Path(f).resolve() for f in files}) != len(files):
        raise ValueError("같은 검증표 파일을 두 번 입력했다")
    voters, rows_mode, saw_codex = [], None, False
    votes, unkeyed = {}, []
    for f in files:
        name, items, codex = load_verdicts(f, require_id=identified)
        saw_codex |= codex
        if name in voters:
            raise ValueError(f"{f}: 검증자 ID {name} 가 중복됐다")
        voters.append(name)
        seen = set()
        for it in items:
            if not isinstance(it, dict):
                raise ValueError(f"{f}: 검증 항목은 객체여야 한다")
            has_verdict = "verdict" in it
            rows_mode = has_verdict if rows_mode is None else (rows_mode or has_verdict)
            verdict = str(it.get("verdict") or ("GAP" if not has_verdict else "UNSURE")).strip().upper()
            if verdict not in DEFECT | {"RARE", "HANDLED", "INTENDED", "NEEDS_SIM", "PASS", "SOUND"}:
                raise ValueError(f"{f}: 알 수 없는 판정 {verdict}")
            entry = (name, verdict, norm_sev(it.get("severity")), it)
            k = item_key(it)
            k = alias.get(k, k)
            if k is not None:
                if k in seen:
                    raise ValueError(f"{f}: 같은 항목 {k} 에 표가 두 개 있다")
                seen.add(k)
                votes.setdefault(k, []).append(entry)
            else:
                unkeyed.append(entry)
    n = len(voters)
    confirmed = []
    for k, vs in votes.items():
        verdicts = [v for _, v, _, _ in vs]
        if rows_mode:
            base = len(vs)
            defect_votes = [x for x in vs if x[1] in DEFECT]
            if len(vs) == n and all(v == "RARE" for v in verdicts):
                final = "RARE"
            elif defect_votes and len(defect_votes) * 2 >= base:
                final = "GAP"
            elif any(v == "RARE" for v in verdicts) and defect_votes:
                final = "GAP"
            elif all(v == "RARE" for v in verdicts):
                final = "GAP"
            else:
                rest = [v for v in verdicts if v not in DEFECT and v != "RARE"] or verdicts
                top = max(rest.count(v) for v in set(rest))
                tied = sorted({v for v in rest if rest.count(v) == top})
                final = "GAP" if len(tied) > 1 else tied[0]
        else:
            base, defect_votes = n, vs
            final = "GAP" if len({x[0] for x in vs}) * 2 >= n else "DROPPED"
        sev = None
        if final == "GAP":
            ranked = [x[2] or "HIGH" for x in defect_votes] or ["HIGH"]
            sev = max(ranked, key=lambda s: SEV_RANK[s])
        themes = sorted({str(x[3].get("root_cause_theme")) for x in defect_votes if x[3].get("root_cause_theme")})
        notes = [str(x[3].get("failure_path") or x[3].get("note") or x[3].get("evidence") or x[3].get("kind") or "")[:160]
                 for x in defect_votes]
        confirmed.append({"id": k, "final": final, "severity": sev, "votes": {x[0]: x[1] for x in vs},
                          "of": base, "themes": themes, "note": next((s for s in notes if s), "")})
    for name, verdict, sev, it in unkeyed:                      # 키 없는 지적은 합칠 근거가 없어 하나씩 결함으로 센다
        if not rows_mode or verdict in DEFECT:
            confirmed.append({"id": f"(키 없음·{name})", "final": "GAP", "severity": sev or "HIGH", "votes": {name: verdict},
                              "of": n, "themes": [], "note": json.dumps(it, ensure_ascii=False)[:160]})
    confirmed.sort(key=lambda c: (c["final"] != "GAP", -SEV_RANK.get(c["severity"] or "", 0), c["id"]))
    gaps = [c for c in confirmed if c["final"] == "GAP"]
    counts = {s: sum(1 for c in gaps if c["severity"] == s) for s in ("HIGH", "MED", "LOW")}
    return {"verifiers": voters, "identified_codex": saw_codex,
            "mode": "rows" if rows_mode else "findings", "items": confirmed, "counts": counts,
            "open_gaps_high": counts["HIGH"], "needs_sim": sum(1 for c in confirmed if c["final"] == "NEEDS_SIM"),
            "rare": [c["id"] for c in confirmed if c["final"] == "RARE"],
            "single_vote_defects": [c["id"] for c in gaps if sum(1 for v in c["votes"].values() if v in DEFECT or not rows_mode) == 1 and len(voters) > 1],
            "themes": sorted({t for c in gaps for t in c["themes"]})}


def suggest(t, a):
    ops = []
    c = t["counts"]
    if a.dlp:
        track, rev = a.dlp
        args = ["add-cycle", track, rev, "--phase", a.phase, "--high", str(c["HIGH"]), "--medium", str(c["MED"]),
                "--low", str(c["LOW"])]
        if getattr(a, "author_id", None) is not None:
            args += ["--author-id", a.author_id]
            for verifier in t["verifiers"]:
                args += ["--verifier-id", verifier]
        elif not a.legacy:
            args += ["--verifier-count", str(len(t["verifiers"]))]
        if a.phase == "P5":
            for th in t["themes"]:
                args += ["--root-theme", th]
        ops.append({"tool": "dlp", "args": args})
        if a.phase == "P5":
            ops.append({"tool": "dlp", "args": ["set-counts", track, rev, "--open-gaps", str(t["open_gaps_high"]),
                                                 "--needs-sim", str(t["needs_sim"])]})
    if a.qa:
        args = ["set-verify", a.qa, "--round", str(a.round), "--high", str(c["HIGH"]), "--medium", str(c["MED"]),
                "--low", str(c["LOW"]), "--mode", a.mode, "--verifiers", str(len(t["verifiers"]))]
        if c["HIGH"]:
            args += ["--found-by", f"verifier={c['HIGH']}"]
        for it in t["items"]:
            if it["final"] == "GAP" and it["severity"] in ("MED", "LOW"):
                word = "medium" if it["severity"] == "MED" else "low"
                args += ["--defer", f"{word}: {it['id']} {it['note']}".strip()[:200]]
        ops.append({"tool": "qa", "args": args})
    return ops


def cmd_tally(a):
    if a.dlp and not a.phase:
        return finish({"reasons": ["--dlp 는 --phase 와 함께 준다"]}, 3)
    if a.qa and (a.round is None or not a.mode):
        return finish({"reasons": ["--qa 는 --round 와 --mode 를 함께 준다"]}, 3)
    if a.author_id is not None and (not a.dlp or a.phase not in ("P3", "P4", "P5")):
        return finish({"reasons": ["--author-id 는 --dlp 의 P3·P4·P5 라운드에서만 쓴다"]}, 3)
    try:
        t = tally(a.files, a.same, identified=a.author_id is not None)
        if a.dlp and a.author_id is None and t["identified_codex"]:
            raise ValueError("Codex 검증 결과를 DLP 에 기록하려면 --author-id 와 각 JSON 의 verifier ID가 필요하다")
        if a.author_id is not None:
            problem = dlp.panel_problem({"panel_rev": dlp.PANEL_REV, "author_id": a.author_id,
                                         "verifier_ids": t["verifiers"], "verifier_count": len(t["verifiers"])})
            if problem:
                raise ValueError(problem)
    except (OSError, ValueError) as e:
        return finish({"reasons": [str(e)]}, 3)
    plan = {"ops": suggest(t, a)}
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(plan, fh, ensure_ascii=False, indent=1)
    t["plan"] = plan
    return finish(t, 0)


# ---------------------------------------------------------------- run
def qa_script(wt):
    return os.path.join(wt, ".claude", "skills", "qa-defect-loop", "scripts", "qa_case.py")


def tool_cmd(tool, wt, qa_file):
    if tool == "dlp":
        return [sys.executable, str(HERE / "dlp.py")]
    qc = qa_script(wt)
    return [sys.executable, "-W", "ignore", qc] + (["--file", qa_file] if qa_file else [])


def _run(cmd, wt, env):
    r = subprocess.run(cmd, cwd=wt, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                       stdin=subprocess.DEVNULL)
    lines = [ln for ln in (r.stdout + r.stderr).splitlines()
             if ln.strip() and "SyntaxWarning" not in ln and not ln.strip().startswith('"""')]
    return r.returncode, lines[-6:]


def cmd_run(a):
    wt = os.path.realpath(a.worktree) if a.worktree else str(dlp.find_root())
    try:
        plan = json.load(open(a.plan, encoding="utf-8"))
    except (OSError, ValueError) as e:
        return finish({"reasons": [f"계획 JSON 을 못 읽었다: {e}"]}, 3)
    ops = plan.get("ops") if isinstance(plan, dict) else None
    if not isinstance(ops, list) or not ops:
        return finish({"reasons": ["계획에 ops 가 없다"]}, 3)
    for i, op in enumerate(ops):
        if not isinstance(op, dict) or op.get("tool") not in ("dlp", "qa") or not isinstance(op.get("args"), list) \
                or not op["args"] or not all(isinstance(x, str) for x in op["args"]):
            return finish({"reasons": [f"ops[{i}] 형식이 틀렸다 — {{\"tool\": \"dlp\"|\"qa\", \"args\": [문자열…]}}"]}, 3)
    cfg = dlp.load_config(Path(wt))
    if "dlp_cmd" in plan or any(op["args"][0].startswith("-") for op in ops):
        return finish({"reasons": ["원장 명령은 번들의 명령 이름으로 시작해야 한다"]}, 3)
    qa_dir = cfg["qa_cases_dir"] or "docs/project-guide/qa-cases"
    qa_real = Path(wt) / (plan.get("qa_ledger") or f"{qa_dir}/cases.json")
    dlp_state = Path(wt) / os.environ.get("DLP_STATE", f'{cfg["docs_dir"]}/develop-looping-process-state.json')
    dlp_status = Path(wt) / os.environ.get("DLP_STATUS", f'{cfg["docs_dir"]}/develop-looping-process-status.md')
    if any(op["tool"] == "qa" for op in ops) and not Path(qa_script(wt)).is_file():
        return finish({"reasons": ["대상 프로젝트에 qa-loop 를 설치한다"]}, 3)
    originals = {}
    tmp = tempfile.mkdtemp(prefix="ledger_apply.")
    try:
        env = {**os.environ, "DLP_ROOT": wt}
        if any(op["tool"] == "dlp" for op in ops):
            if not os.path.isfile(dlp_state):
                return finish({"reasons": [f"진행판이 없다: {dlp_state}"]}, 3)
            env["DLP_STATE"] = os.path.join(tmp, "state.json")
            env["DLP_STATUS"] = os.path.join(tmp, "status.md")
            originals[dlp_state] = dlp_state.read_bytes()
            Path(env["DLP_STATE"]).write_bytes(originals[dlp_state])
            if os.path.isfile(dlp_status):
                shutil.copy2(dlp_status, env["DLP_STATUS"])
        qa_copy = os.path.join(tmp, "qa", "cases.json")
        if any(op["tool"] == "qa" for op in ops):
            if not os.path.isfile(qa_real):
                return finish({"reasons": [f"QA 원장이 없다: {qa_real}"]}, 3)
            os.makedirs(os.path.dirname(qa_copy))
            originals[qa_real] = qa_real.read_bytes()
            Path(qa_copy).write_bytes(originals[qa_real])
        for i, op in enumerate(ops):
            rc, tail = _run(tool_cmd(op["tool"], wt, qa_copy) + op["args"], wt, env)
            if rc != 0:
                return finish({"stage": "rehearsal", "failed": i, "args": op["args"], "out": tail,
                               "reasons": [f"사본에서 ops[{i}] 가 거부됐다 — 진짜 원장은 건드리지 않았다"]}, 1)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if a.dry_run:
        return finish({"stage": "dry_run", "ops": len(ops), "reasons": ["사본에서 모두 통과했다 — --dry-run 이라 적지 않았다"]}, 0)
    if any(not path.is_file() or path.read_bytes() != data for path, data in originals.items()):
        return finish({"stage": "apply", "applied": 0, "reasons": ["사본 검증 중 원장이 바뀌었다. 최신 원장으로 다시 검증한다"]}, 2)
    applied = []
    for i, op in enumerate(ops):
        rc, tail = _run(tool_cmd(op["tool"], wt, str(qa_real)) + op["args"], wt,
                        {**os.environ, "DLP_ROOT": wt, "DLP_STATE": str(dlp_state), "DLP_STATUS": str(dlp_status)})
        applied.append({"i": i, "rc": rc, "out": tail[-2:]})
        if rc != 0:
            return finish({"stage": "apply", "applied": i, "failed": i, "args": op["args"], "out": tail,
                           "reasons": [f"진짜 원장에서 ops[{i}] 가 거부됐다 — 앞 {i}개는 적혔다(사본과 진짜 사이에 원장이 바뀌었을 수 있다)"]}, 2)
    return finish({"stage": "done", "applied": len(ops), "results": applied}, 0)


# ---------------------------------------------------------------- 자기 시험
def selftest():
    fails = []
    tmp = tempfile.mkdtemp(prefix="ledger_apply_selftest.")

    def check(name, cond, detail=""):
        if not cond:
            fails.append(f"{name}: {detail}")

    def w(name, obj, fence=False):
        p = os.path.join(tmp, name)
        s = json.dumps(obj, ensure_ascii=False)
        open(p, "w", encoding="utf-8").write(f"결과입니다\n{FENCE}json\n{s}\n{FENCE}\n끝" if fence else s)
        return p

    a = w("A.json", [{"scenario_id": "E1", "verdict": "GAP", "severity": "low", "root_cause_theme": "t1"},
                     {"scenario_id": "E2", "verdict": "HANDLED", "severity": None},
                     {"scenario_id": "E3", "verdict": "RARE", "severity": None},
                     {"scenario_id": "E4", "verdict": "RARE", "severity": None},
                     {"scenario_id": "E5", "verdict": "NEEDS_SIM", "severity": None},
                     {"scenario_id": "E6", "verdict": "GAP", "severity": "med"},
                     {"scenario_id": "E7", "verdict": "HANDLED"}], fence=True)
    b = w("B.json", {"verifier": "B", "items": [
                     {"scenario_id": "E1", "verdict": "GAP", "severity": "high", "root_cause_theme": "t1"},
                     {"scenario_id": "E2", "verdict": "GAP", "severity": "med"},
                     {"scenario_id": "E3", "verdict": "RARE"},
                     {"scenario_id": "E4", "verdict": "GAP", "severity": "low"},
                     {"scenario_id": "E5", "verdict": "NEEDS_SIM"},
                     {"scenario_id": "E6", "verdict": "GAP", "severity": "low"},
                     {"scenario_id": "E7", "verdict": "UNSURE"}]})
    t = tally([a, b])
    by = {c["id"]: c for c in t["items"]}
    check("E1 심각도 최댓값", by["E1"]["final"] == "GAP" and by["E1"]["severity"] == "HIGH", by["E1"])
    check("E2 동수=GAP", by["E2"]["final"] == "GAP" and by["E2"]["severity"] == "MED", by["E2"])
    check("E3 만장일치 RARE", by["E3"]["final"] == "RARE", by["E3"])
    check("E4 RARE·GAP → GAP", by["E4"]["final"] == "GAP" and by["E4"]["severity"] == "LOW", by["E4"])
    check("E5 NEEDS_SIM", by["E5"]["final"] == "NEEDS_SIM", by["E5"])
    check("E6 심각도 최댓값 MED", by["E6"]["severity"] == "MED", by["E6"])
    check("E7 불확실=결함·심각도 없음은 HIGH", by["E7"]["final"] == "GAP" and by["E7"]["severity"] == "HIGH", by["E7"])
    check("카운트", t["counts"] == {"HIGH": 2, "MED": 2, "LOW": 1}, t["counts"])
    check("open_gaps 는 HIGH 만", t["open_gaps_high"] == 2, t)
    check("테마", t["themes"] == ["t1"], t["themes"])
    check("한 표 결함 목록", sorted(t["single_vote_defects"]) == ["E2", "E4", "E7"], t["single_vote_defects"])
    c = w("C.json", [{"scenario_id": "E2", "verdict": "HANDLED"}])
    t3 = tally([a, b, c])
    check("3명 과반 HANDLED", {x["id"]: x for x in t3["items"]}["E2"]["final"] == "HANDLED", t3["items"])
    f1 = w("F1.json", [{"widget": "qa_a", "severity": "HIGH"}, {"widget": "qa_b", "severity": "LOW"}])
    f2 = w("F2.json", [{"widget": "qa_a", "severity": "MED"}])
    tf = tally([f1, f2])
    check("지적형 2명", tf["mode"] == "findings" and tf["counts"] == {"HIGH": 1, "MED": 0, "LOW": 1}, tf)
    f3 = w("F3.json", [])
    tf3 = tally([f1, f2, f3])
    tm = tally([w("M1.json", [{"scenario_id": "X1", "verdict": "GAP", "severity": "high"}]),
                w("M2.json", [{"scenario_id": "EXTRA-1", "verdict": "GAP", "severity": "med"}])], ["X1=EXTRA-1"])
    check("--same 합치기", [(i["id"], i["severity"], len(i["votes"])) for i in tm["items"]] == [("X1", "HIGH", 2)], tm["items"])
    check("지적형 3명 과반", {x["id"]: x["final"] for x in tf3["items"]} == {"qa_a": "GAP", "qa_b": "DROPPED"}, tf3["items"])

    class NS:
        pass
    aa = NS(); aa.dlp = ("t/x", "v1"); aa.phase = "P5"; aa.legacy = False; aa.qa = "C1"; aa.round = 2; aa.mode = "device"
    ops = suggest(t, aa)
    check("dlp add-cycle", ops[0]["args"][:5] == ["add-cycle", "t/x", "v1", "--phase", "P5"]
          and "--root-theme" in ops[0]["args"], ops)
    check("set-counts HIGH 만", ops[1]["args"][-4:] == ["--open-gaps", "2", "--needs-sim", "1"], ops)
    q = ops[2]["args"]
    check("qa set-verify defer 수", sum(1 for x in q if x == "--defer") == 3 and "--found-by" in q, q)
    identified_a = w("CA.json", {"verifier": "codex:/root/reviewer-a", "model": "gpt-6.2-sol", "items": []})
    identified_b = w("CB.json", {"verifier": "codex:/root/reviewer-b", "model": "gpt-6.3-astra", "items": []})

    def tally_cmd(*args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = main(["tally", "--dlp", "t/x", "v1", "--phase", "P5", *args])
        return rc, json.loads(out.getvalue().split(MARK, 1)[1])

    author = ("--author-id", "codex:/root/implementer")
    rc, out = tally_cmd(identified_a, identified_b, *author)
    args = out.get("plan", {}).get("ops", [{}])[0].get("args", [])
    check("tally 가 Codex 검증자 ID를 add-cycle 에 전달",
          rc == 0 and args[-6:] == [*author, "--verifier-id", "codex:/root/reviewer-a",
                                    "--verifier-id", "codex:/root/reviewer-b"] and "--verifier-count" not in args, out)
    for label, files, opts in (("숫자만 출력", (identified_a, identified_b), ()),
                               ("중복 표", (identified_a, identified_a), author),
                               ("자기검증", (identified_a, identified_b), ("--author-id", "codex:/root/reviewer-a")),
                               ("파일명으로 ID 추정", (identified_a, c), author)):
        rc, out = tally_cmd(*files, *opts)
        check(f"Codex tally {label} 거부", rc == 3 and "plan" not in out, out)
    bad = os.path.join(tmp, "bad.json")
    open(bad, "w").write("검증 결과 없음")
    try:
        tally([bad])
        check("깨진 입력 거부", False)
    except ValueError:
        pass

    fake = os.path.join(tmp, "fake_tool.py")
    open(fake, "w").write(r'''import json,os,sys
p=os.environ["DLP_STATE"]; s=json.load(open(p)); a=sys.argv[1:]
if a and a[0]=="boom": print("거부: 규칙 위반"); sys.exit(1)
s.setdefault("log",[]).append(a); json.dump(s,open(p,"w")); print("ok")
''')
    st = os.path.join(tmp, "state.json")
    json.dump({"log": []}, open(st, "w"))
    env_backup = dict(os.environ)
    os.environ["DLP_STATE"] = st
    os.environ["DLP_STATUS"] = os.path.join(tmp, "status.md")
    wtd = os.path.join(tmp, "wt")
    os.makedirs(os.path.join(wtd, "scripts"))
    global HERE
    real_here = HERE
    HERE = Path(wtd) / "scripts"
    shutil.copy2(fake, HERE / "dlp.py")
    try:
        def run_plan(p, dry=False):
            r = NS(); r.plan = p; r.worktree = wtd; r.dry_run = dry
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cmd_run(r)
            return rc, json.loads(buf.getvalue().strip().splitlines()[-1][len(MARK):])
        good = w("plan_ok.json", {"ops": [{"tool": "dlp", "args": ["one"]}, {"tool": "dlp", "args": ["two"]}]})
        badp = w("plan_bad.json", {"ops": [{"tool": "dlp", "args": ["one"]}, {"tool": "dlp", "args": ["boom"]}]})
        rc, j = run_plan(badp)
        check("사본 거부", rc == 1 and j.get("failed") == 1, j)
        check("사본 거부면 진짜 그대로", json.load(open(st))["log"] == [], json.load(open(st)))
        rc, j = run_plan(good, dry=True)
        check("dry-run 은 안 적음", rc == 0 and json.load(open(st))["log"] == [], j)
        rc, j = run_plan(good)
        check("통과하면 순서대로 적음", rc == 0 and json.load(open(st))["log"] == [["one"], ["two"]], (j, json.load(open(st))))
        rc, j = run_plan(w("plan_fmt.json", {"ops": [{"tool": "rm", "args": ["x"]}]}))
        check("모르는 도구 거부", rc == 3, j)
    finally:
        HERE = real_here
        os.environ.clear()
        os.environ.update(env_backup)
    shutil.rmtree(tmp, ignore_errors=True)
    if fails:
        print("━━━ ledger_apply selftest 실패 %d건" % len(fails))
        for f in fails:
            print("  ✗", f)
        return 1
    print("━━━ ledger_apply selftest 통과 (다수결·검증자 신원·기록)")
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--selftest"]:
        return selftest()
    ap = argparse.ArgumentParser(prog="ledger_apply")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("tally")
    p.add_argument("files", nargs="+")
    p.add_argument("--dlp", nargs=2, metavar=("TRACK", "REV"))
    p.add_argument("--author-id", help="DLP 검증 대상 작업자 ID. 각 입력 JSON 의 verifier ID를 기록 명령에 보존한다")
    p.add_argument("--phase", choices=("P3", "P4", "P5"))
    p.add_argument("--legacy", action="store_true", help="검증 정책 표지가 없는 DLP 리비전의 라운드 기록을 만든다")
    p.add_argument("--qa")
    p.add_argument("--round", type=int)
    p.add_argument("--mode", choices=("device", "code_capture"))
    p.add_argument("--out")
    p.add_argument("--same", action="append", metavar="KEEP=OTHER[,OTHER]",
                   help="이름만 다른 같은 지적을 합친다(지휘 세션이 내용을 보고 정한다). 여러 번 줄 수 있다")
    p = sub.add_parser("run")
    p.add_argument("plan")
    p.add_argument("--worktree")
    p.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    try:
        return cmd_tally(a) if a.cmd == "tally" else cmd_run(a)
    except (OSError, TypeError, ValueError) as e:
        return finish({"reasons": [str(e)]}, 3)


if __name__ == "__main__":
    sys.exit(main())
