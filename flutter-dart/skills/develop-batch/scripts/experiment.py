#!/usr/bin/env python3
"""조사 묶기 실험 기록: develop-batch 회차의 묶음을 실험군·대조군으로 나누고, 실험군 워커 지시(spec)에만 조사 묶기 지침을
붙이고, 회차가 끝나면 묶음별 지표·수용조건 대조·게이트 결과를 git 밖 자리에 남긴다(실험은 하되
기록과 로그는 git 에 올라가지 않는 자리에 저장한다).

왜 새 파일인가: Orca dispatch 기록에는 이미 실험 라벨 칸(orca_batch.py worker-start --experiment)이 있지만, 그것은 모델·effort 를
바꾼 비교만 적는다. 지침 한 단락을 붙인 묶음과 안 붙인 묶음을 가르고, 회차가 끝난 뒤 둘을 같은 지표로 비교하는 장치는 없었다.

기록 자리: <회차 트리>/<private>/dev-batch-experiments/<라벨>/<회차 id>/: <private> 는 회차 트리 `.dlp/config.json` 의 private_dir
(기본 docs/designs)이고 .gitignore 에 둔다. 이 스크립트는 쓰기 전에 git check-ignore 로 그 자리가 git 밖인지 확인하고, 아니면 쓰지 않는다.

  experiment.py assign --round <round.json> --label <라벨> --exp B1,B2 --ctl B3,B4
  experiment.py apply-spec --round <round.json> --label <라벨> --bundle B1 --spec-file <spec>   # 실험군이면 지침을 덧붙인다(멱등)
  experiment.py record --round <round.json> --label <라벨> --usage <usage_report --json 결과> [--dlp-state <진행판 JSON>]
  experiment.py compare --round <round.json> --label <라벨>        # 그 라벨의 회차 기록 전부를 군별로 모아 비교한다
  experiment.py --selftest

  exit: 0 했다 · 1 거부(자리가 git 안이다·모르는 묶음·군 배정 없음 등) · 2 사용법
"""
from __future__ import annotations

import argparse
import datetime as _dt
import glob
import hashlib
import json
import os
import subprocess
import sys
import tempfile

# 정해 둔 지침 원문. 실험군 묶음의 워커 지시에만 붙인다. 글자를 고치면 guide_sha256 이 바뀌어 회차 사이 비교가
#   «다른 지침» 으로 갈린다. compare 가 지침 지문이 둘 이상이면 알린다.
GUIDE = ("같은 조사 목적의 독립적인 읽기·검색·상태 조회는 한 스크립트에 묶는다. 검색 결과에서 경로를 뽑아 읽는 것처럼 선택 규칙이 "
         "분명한 다음 단계는 스크립트 안에서 처리한다. 코드 의미 해석이나 가설 수정이 필요한 단계에서는 결과를 받아 판단한 뒤 다음 "
         "조사를 한다. 판단에 필요한 원문·경로·줄 번호와 검색 범위를 보존하고, 결과 없음·실패·생략·잘림을 반드시 드러낸다. 호출 수를 "
         "줄이려고 조사 범위나 검증을 생략하지 않으며, 수정과 상태 변경은 조사 묶음에 섞지 않는다.")
GUIDE_MARK = "[dev-batch-experiment: investigation-batching]"   # 꺾쇠를 쓰지 않는다. round.py dispatch-check 가 자리표시자로 읽는다
GROUPS = ("exp", "ctl")
DEFAULT_PRIVATE_DIR = "docs/designs"
EXPERIMENT_DIR = "dev-batch-experiments"
REL_ROOT = os.path.join(*DEFAULT_PRIVATE_DIR.split("/"), EXPERIMENT_DIR)   # 기본 설정일 때의 자리. 실제 자리는 rel_root(tree)
# usage_report 세션 줄(sessions[].usage)에서 묶음별로 더하는 지표: 응답 모양(3의 b·c)과 같은 Read 반복(3의 d)
USAGE_KEYS = ("responses", "usd", "poll_only_responses", "poll_only_usd", "read_script_responses", "read_chain_responses",
              "read_chain_runs", "read_chain_usd", "read_calls", "repeat_read_calls", "repeat_read_bytes")


class Refused(Exception):
    pass


def now_iso():
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def guide_sha():
    return hashlib.sha256(GUIDE.encode("utf-8")).hexdigest()


def load_round(path):
    with open(path, encoding="utf-8") as fh:
        r = json.load(fh)
    if not isinstance(r, dict) or not r.get("id"):
        raise Refused(f"회차 명세가 아니다(id 없음): {path}")
    return r


def tree_of(r, round_path):
    t = (r.get("orchestrator") or {}).get("tree") if isinstance(r.get("orchestrator"), dict) else None
    return t or os.path.dirname(os.path.abspath(round_path))


def rel_root(tree):
    """기록 자리의 트리 상대경로: 회차 트리 `.dlp/config.json` 의 private_dir 아래(설정이 없거나 깨졌으면 기본값)."""
    private = None
    try:
        with open(os.path.join(tree, ".dlp", "config.json"), encoding="utf-8") as fh:
            cfg = json.load(fh)
        v = cfg.get("private_dir") if isinstance(cfg, dict) else None
        private = v.strip().strip("/") if isinstance(v, str) and v.strip() else None
    except (OSError, ValueError):
        private = None
    return os.path.join(*(private or DEFAULT_PRIVATE_DIR).split("/"), EXPERIMENT_DIR)


def record_dir(r, round_path, label):
    if not label or "/" in label or label.startswith("."):
        raise Refused(f"실험 라벨이 이상하다: {label!r}(경로 구분자 없이)")
    tree = tree_of(r, round_path)
    return os.path.join(tree, rel_root(tree), label, str(r["id"]))


def ensure_ignored(tree, path):
    """그 자리가 git 밖(.gitignore)인지: 아니면 거부한다. git 이 못 답하면 거부한다(모르면 쓰지 않는다)."""
    rel = os.path.relpath(path, tree)
    try:
        p = subprocess.run(["git", "-C", tree, "check-ignore", "-q", "--no-index", rel], capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        raise Refused("git check-ignore 를 못 돌렸다. 기록 자리가 git 밖인지 모르니 쓰지 않는다")
    if p.returncode != 0:
        raise Refused(f"기록 자리 {rel} 가 .gitignore 밖이다. 실험 기록은 git 에 올리지 않는다")


def _write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.replace(tmp, path)


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def cmd_assign(a):
    r = load_round(a.round)
    d = record_dir(r, a.round, a.label)
    ensure_ignored(tree_of(r, a.round), d)
    known = {b.get("id") for b in r.get("bundles") or [] if isinstance(b, dict)}
    exp = [x for x in (a.exp or "").split(",") if x]
    ctl = [x for x in (a.ctl or "").split(",") if x]
    if not exp or not ctl:
        raise Refused("실험군(--exp)과 대조군(--ctl)을 하나 이상씩 준다. 한쪽만 있으면 비교가 안 된다")
    if set(exp) & set(ctl):
        raise Refused(f"한 묶음이 두 군에 들었다: {sorted(set(exp) & set(ctl))}")
    unknown = sorted((set(exp) | set(ctl)) - known)
    if unknown:
        raise Refused(f"회차 명세에 없는 묶음: {unknown}(있는 것: {sorted(x for x in known if x)})")
    p = os.path.join(d, "assignment.json")
    if os.path.exists(p):
        raise Refused(f"이미 배정했다: {p}: 회차 중간에 군을 바꾸지 않는다")
    _write(p, {"label": a.label, "round": r["id"], "at": now_iso(), "groups": {**{b: "exp" for b in exp}, **{b: "ctl" for b in ctl}},
               "guide": GUIDE, "guide_sha256": guide_sha(), "unassigned": sorted(known - set(exp) - set(ctl))})
    print(f"[experiment] {a.label} · {r['id']}: 실험군 {exp} · 대조군 {ctl} → {p}")
    print(f"  워커를 띄울 때 worker-start 에 --experiment {a.label}:<exp|ctl> 를 붙이면 Orca dispatch 기록에도 군이 남는다")
    return 0


def assignment(r, round_path, label):
    p = os.path.join(record_dir(r, round_path, label), "assignment.json")
    if not os.path.isfile(p):
        raise Refused(f"군 배정이 없다: {p}: 먼저 assign")
    return _read(p)


def cmd_apply_spec(a):
    r = load_round(a.round)
    asg = assignment(r, a.round, a.label)
    g = asg["groups"].get(a.bundle)
    if g is None:
        raise Refused(f"{a.bundle} 는 이 실험에 배정되지 않았다(배정: {asg['groups']})")
    with open(a.spec_file, encoding="utf-8") as fh:
        body = fh.read()
    if g == "ctl":
        if GUIDE_MARK in body:
            raise Refused(f"{a.bundle} 는 대조군인데 spec 에 조사 묶기 지침이 들어 있다. 지침을 빼고 다시 쓴다")
        print(f"[experiment] {a.bundle} 대조군: spec 을 그대로 둔다")
        return 0
    if GUIDE_MARK in body:
        print(f"[experiment] {a.bundle} 실험군: 지침이 이미 있다(그대로 둔다)")
        return 0
    with open(a.spec_file, "a", encoding="utf-8") as fh:
        fh.write(("" if body.endswith("\n") else "\n") + f"\n{GUIDE_MARK}\n조사 묶기(실험 {a.label}) : {GUIDE}\n")
    print(f"[experiment] {a.bundle} 실험군: spec 끝에 조사 묶기 지침을 붙였다")
    return 0


def bundle_usage(usage, bid):
    """usage_report --json 의 세션 줄에서 그 묶음(bundle)의 지표를 더한다. 없으면 None(그 묶음 세션을 못 찾았다)."""
    rows = [s for s in usage.get("sessions") or [] if isinstance(s, dict) and s.get("bundle") == bid]
    if not rows:
        return None
    out = {k: 0 for k in USAGE_KEYS}
    missing = set()
    for s in rows:
        u = s.get("usage") or {}
        for k in USAGE_KEYS:
            if isinstance(u.get(k), (int, float)) and not isinstance(u.get(k), bool):
                out[k] += u[k]
            else:
                missing.add(k)
    out = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in out.items()}
    out["sessions"] = len(rows)
    if missing:
        out["unavailable"] = sorted(missing)          # 숫자를 지어내지 않는다. 셀 수 없던 지표는 이름으로 남긴다
    return out


def bundle_ledger(state, b):
    """진행판에서 그 묶음 트랙·리비전의 수용조건 대조(ac_check)와 P2 게이트 기록."""
    tr = next((t for t in state.get("tracks") or [] if isinstance(t, dict) and t.get("id") == b.get("track")), None)
    if tr is None:
        return {"ac_check": None, "gate": None, "why": f"진행판에 트랙 {b.get('track')} 이 없다"}
    rev = next((x for x in tr.get("revisions") or [] if isinstance(x, dict) and x.get("rev") == b.get("rev")), None)
    if rev is None:
        return {"ac_check": None, "gate": None, "why": f"트랙 {b.get('track')} 에 리비전 {b.get('rev')} 가 없다"}
    ev = [e for e in rev.get("evidence") or [] if isinstance(e, dict)]
    ac = [e for e in ev if e.get("kind") == "ac_check"]
    gates = [e for e in ev if e.get("kind") == "gate" and e.get("phase") == "P2"]
    return {"ac_check": {"count": len(ac), "last_ids": len((ac[-1].get("ids") or [])) if ac else 0,
                         "last_head": ac[-1].get("head_commit") if ac else None},
            "gate": {"count": len(gates), "results": [g.get("result") for g in gates],
                     "last": gates[-1].get("result") if gates else None},
            "phases": {p: ((rev.get("phases") or {}).get(p) or {}).get("status") for p in ("P2", "P3", "P4", "P5", "P6")}}


def cmd_record(a):
    r = load_round(a.round)
    asg = assignment(r, a.round, a.label)
    d = record_dir(r, a.round, a.label)
    ensure_ignored(tree_of(r, a.round), d)
    usage = _read(a.usage)
    state = _read(a.dlp_state) if a.dlp_state else None
    bundles = {b.get("id"): b for b in r.get("bundles") or [] if isinstance(b, dict)}
    out, warn = {}, []
    for bid, g in sorted(asg["groups"].items()):
        u = bundle_usage(usage, bid)
        if u is None:
            warn.append(f"{bid}: usage_report 에 그 묶음 세션이 없다. 지표가 빠졌다")
        led = bundle_ledger(state, bundles.get(bid) or {}) if state is not None else {"why": "--dlp-state 를 안 줬다"}
        out[bid] = {"group": g, "usage": u, **led}
    rec = {"label": a.label, "round": r["id"], "at": now_iso(), "guide_sha256": asg.get("guide_sha256"),
           "window": usage.get("window"), "bundles": out, "warnings": warn}
    p = os.path.join(d, "record.json")
    _write(p, rec)
    print(f"[experiment] 기록 → {p}" + (f" · 경고 {len(warn)}건" if warn else ""))
    for w in warn:
        print(f"  ⚠️ {w}")
    return 0


def compare(records):
    """회차 기록 여러 개 → 군별 합과 묶음당 평균. 지침 지문이 둘 이상이면 알린다."""
    acc = {g: {"bundles": 0, **{k: 0 for k in USAGE_KEYS}, "gate_runs": 0, "gate_red": 0, "ac_checks": 0} for g in GROUPS}
    shas = set()
    for rec in records:
        shas.add(rec.get("guide_sha256"))
        for _bid, x in (rec.get("bundles") or {}).items():
            g = x.get("group")
            if g not in acc or not x.get("usage"):
                continue
            a = acc[g]
            a["bundles"] += 1
            for k in USAGE_KEYS:
                v = x["usage"].get(k)
                a[k] += v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0
            gate = x.get("gate") or {}
            a["gate_runs"] += gate.get("count") or 0
            a["gate_red"] += sum(1 for res in gate.get("results") or [] if res != "GREEN")
            a["ac_checks"] += (x.get("ac_check") or {}).get("count") or 0
    per = {g: {k: (round(v / acc[g]["bundles"], 4) if acc[g]["bundles"] else None) for k, v in acc[g].items() if k != "bundles"}
           for g in GROUPS}
    return {"rounds": len(records), "totals": acc, "per_bundle": per, "guide_versions": len(shas - {None})}


def cmd_compare(a):
    r = load_round(a.round)
    base = os.path.dirname(record_dir(r, a.round, a.label))
    recs = [_read(p) for p in sorted(glob.glob(os.path.join(base, "*", "record.json")))]
    if not recs:
        raise Refused(f"기록이 없다: {base}/*/record.json")
    c = compare(recs)
    print(f"[experiment] {a.label}: 회차 {c['rounds']}개" + (" · ⚠️ 지침 판이 둘 이상이다" if c["guide_versions"] > 1 else ""))
    print("| 지표(묶음당) | 실험군 | 대조군 |")
    print("|---|---:|---:|")
    for k in (*USAGE_KEYS, "gate_runs", "gate_red", "ac_checks"):
        print(f"| {k} | {c['per_bundle']['exp'].get(k)} | {c['per_bundle']['ctl'].get(k)} |")
    print(f"(묶음 수 실험군 {c['totals']['exp']['bundles']} · 대조군 {c['totals']['ctl']['bundles']})")
    return 0


def selftest():
    ran, fails = [0], []

    def check(name, cond):
        ran[0] += 1
        print(("  ok  " if cond else "  FAIL ") + name)
        if not cond:
            fails.append(name)

    with tempfile.TemporaryDirectory() as d:
        tree = os.path.join(d, "tree")
        os.makedirs(tree)
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
        subprocess.run(["git", "init", "-q", tree], capture_output=True, env=env)
        with open(os.path.join(tree, ".gitignore"), "w") as fh:
            fh.write("docs/designs/\n")
        rp = os.path.join(tree, "docs", "designs", "dev-round-x", "round.json")
        os.makedirs(os.path.dirname(rp))
        r = {"id": "260101-x", "orchestrator": {"tree": tree},
             "bundles": [{"id": "B1", "track": "t1", "rev": "v1"}, {"id": "B2", "track": "t2", "rev": "v1"},
                         {"id": "B3", "track": "t3", "rev": "v1"}]}
        with open(rp, "w") as fh:
            json.dump(r, fh)

        def run(*argv):
            try:
                return main(list(argv))
            except SystemExit as e:
                return e.code
        import contextlib
        import io

        def q(*argv):
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                return run(*argv)
        check("한쪽 군만 준 배정을 받았다", q("assign", "--round", rp, "--label", "batch1", "--exp", "B1") != 0
              and q("assign", "--round", rp, "--label", "batch1", "--exp", "B1", "--ctl", "") == 1)
        check("회차에 없는 묶음 배정을 받았다", q("assign", "--round", rp, "--label", "batch1", "--exp", "B1", "--ctl", "B9") == 1)
        check("배정을 못 했다", q("assign", "--round", rp, "--label", "batch1", "--exp", "B1", "--ctl", "B2") == 0)
        ap = os.path.join(tree, REL_ROOT, "batch1", "260101-x", "assignment.json")
        asg = _read(ap) if os.path.isfile(ap) else {}
        check("배정 기록에 군·지침 원문·지침 지문·배정 안 된 묶음이 없다",
              asg.get("groups") == {"B1": "exp", "B2": "ctl"} and asg.get("guide") == GUIDE
              and asg.get("guide_sha256") == guide_sha() and asg.get("unassigned") == ["B3"])
        check("회차 중간에 군을 다시 배정했다", q("assign", "--round", rp, "--label", "batch1", "--exp", "B2", "--ctl", "B1") == 1)
        s1, s2 = os.path.join(d, "s1.md"), os.path.join(d, "s2.md")
        for s in (s1, s2):
            with open(s, "w") as fh:
                fh.write("묶음     : B?\n")
        q("apply-spec", "--round", rp, "--label", "batch1", "--bundle", "B1", "--spec-file", s1)
        q("apply-spec", "--round", rp, "--label", "batch1", "--bundle", "B1", "--spec-file", s1)
        q("apply-spec", "--round", rp, "--label", "batch1", "--bundle", "B2", "--spec-file", s2)
        b1, b2 = open(s1).read(), open(s2).read()
        check("실험군 spec 에 지침을 한 번만 붙이지 않았다", b1.count(GUIDE_MARK) == 1 and GUIDE in b1)
        check("대조군 spec 에 지침을 붙였다", GUIDE_MARK not in b2 and GUIDE not in b2)
        import importlib.util
        spec_ = importlib.util.spec_from_file_location("exp_round", os.path.join(os.path.dirname(os.path.abspath(__file__)), "round.py"))
        rmod = importlib.util.module_from_spec(spec_)
        try:
            spec_.loader.exec_module(rmod)
            left = rmod._PLACEHOLDER.findall(b1)
        except Exception as e:          # round.py 를 못 부르면 대조하지 못한 것이다. 통과로 치지 않는다
            left = [f"round.py 를 못 불렀다: {e!r}"]
        check(f"지침을 붙인 spec 을 round.py dispatch-check 가 자리표시자로 읽는다: {left}", left == [])
        check("배정 안 된 묶음의 spec 을 받았다",
              q("apply-spec", "--round", rp, "--label", "batch1", "--bundle", "B3", "--spec-file", s2) == 1)
        with open(s2, "a") as fh:
            fh.write(GUIDE_MARK + "\n")
        check("대조군 spec 에 지침이 섞였는데 받았다",
              q("apply-spec", "--round", rp, "--label", "batch1", "--bundle", "B2", "--spec-file", s2) == 1)
        up = os.path.join(d, "usage.json")
        row = {k: 1 for k in USAGE_KEYS}
        with open(up, "w") as fh:
            json.dump({"window": {"since": "a", "until": "b"}, "sessions": [
                {"bundle": "B1", "usage": dict(row, read_chain_responses=4)}, {"bundle": "B1", "usage": row},
                {"bundle": "B2", "usage": {k: v for k, v in row.items() if k != "repeat_read_calls"}}]}, fh)
        sp = os.path.join(d, "state.json")
        with open(sp, "w") as fh:
            json.dump({"tracks": [{"id": "t1", "revisions": [{"rev": "v1", "phases": {"P2": {"status": "pass"}}, "evidence": [
                {"kind": "gate", "phase": "P2", "result": "RED"}, {"kind": "gate", "phase": "P2", "result": "GREEN"},
                {"kind": "ac_check", "ids": ["A1", "A2"], "head_commit": "h1"}]}]}]}, fh)
        check("기록을 못 남겼다", q("record", "--round", rp, "--label", "batch1", "--usage", up, "--dlp-state", sp) == 0)
        rec = _read(os.path.join(tree, REL_ROOT, "batch1", "260101-x", "record.json"))
        e1, e2 = rec["bundles"].get("B1") or {}, rec["bundles"].get("B2") or {}
        check("묶음별 지표(세션 둘 합)·군을 남기지 않았다",
              e1.get("group") == "exp" and (e1.get("usage") or {}).get("read_chain_responses") == 5
              and (e1.get("usage") or {}).get("sessions") == 2)
        check("수용조건 대조·게이트 결과를 남기지 않았다",
              (e1.get("gate") or {}).get("results") == ["RED", "GREEN"] and (e1.get("ac_check") or {}).get("count") == 1
              and (e1.get("ac_check") or {}).get("last_ids") == 2)
        check("셀 수 없던 지표를 0 으로 지어냈다(이름으로 남겨야 한다)",
              (e2.get("usage") or {}).get("unavailable") == ["repeat_read_calls"] and "트랙 t2" in (e2.get("why") or ""))
        c = compare([rec])
        check("군별 묶음당 비교가 틀렸다",
              c["per_bundle"]["exp"]["read_chain_responses"] == 5 and c["per_bundle"]["ctl"]["read_chain_responses"] == 1
              and c["per_bundle"]["exp"]["gate_red"] == 1 and c["totals"]["ctl"]["bundles"] == 1)
        check("지침 판이 다른 기록을 알리지 않았다", compare([rec, dict(rec, guide_sha256="x")])["guide_versions"] == 2)
        os.makedirs(os.path.join(tree, ".dlp"))
        with open(os.path.join(tree, ".dlp", "config.json"), "w") as fh:
            json.dump({"private_dir": "work/private"}, fh)
        check("기록 자리가 설정의 private_dir 을 따르지 않는다",
              rel_root(tree) == os.path.join("work", "private", EXPERIMENT_DIR)
              and record_dir(r, rp, "batch1") == os.path.join(tree, "work", "private", EXPERIMENT_DIR, "batch1", "260101-x")
              and q("assign", "--round", rp, "--label", "batch2", "--exp", "B1", "--ctl", "B2") == 1)   # 그 자리는 .gitignore 밖이다
        os.remove(os.path.join(tree, ".dlp", "config.json"))
        with open(os.path.join(tree, ".gitignore"), "w") as fh:
            fh.write("")
        check("git 에 올라가는 자리에 기록했다", q("record", "--round", rp, "--label", "batch1", "--usage", up) == 1)
    if ran[0] < 18:  # 지금 실제 건수. 검사가 사라져도 초록이 되지 않게 한다
        fails.append(f"검사가 {ran[0]}건만 돌았다(최소 18)")
    print(f"[experiment] selftest {'PASS' if not fails else 'FAIL'} ({len(fails)} 실패 · {ran[0]}건 돎)")
    return 1 if fails else 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--selftest"]:
        return selftest()
    ap = argparse.ArgumentParser(prog="experiment.py", description="develop-batch 조사 묶기 실험 기록")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("assign", "apply-spec", "record", "compare"):
        p = sub.add_parser(name)
        p.add_argument("--round", required=True)
        p.add_argument("--label", required=True)
        if name == "assign":
            p.add_argument("--exp", required=True)
            p.add_argument("--ctl", required=True)
        if name == "apply-spec":
            p.add_argument("--bundle", required=True)
            p.add_argument("--spec-file", required=True)
        if name == "record":
            p.add_argument("--usage", required=True, help="usage_report.py --round … --json <파일> 의 결과")
            p.add_argument("--dlp-state", help="진행판 JSON(develop-looping-process-state.json): 수용조건 대조·게이트")
    a = ap.parse_args(argv)
    try:
        return {"assign": cmd_assign, "apply-spec": cmd_apply_spec, "record": cmd_record, "compare": cmd_compare}[a.cmd](a)
    except Refused as e:
        print(f"⛔ [experiment] {e}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as e:
        print(f"⛔ [experiment] 파일을 못 읽었다: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
