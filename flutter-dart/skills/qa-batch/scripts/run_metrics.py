#!/usr/bin/env python3
"""run_metrics — run-manifest.json 의 창·세션·단계 경계와 Claude Code 기록(~/.claude/projects JSONL)으로 qa-batch 회차를
역할별·단계별로 잰다.

왜 만들었나. usage_report.py --qa-run 은 Orca Run 상태 파일로 회차를 찾는다. Run 은 1단계에서야 생기고,
상태 파일이 없으면 회차를 못 잰다. 단계 경계 기록도 없으면 오케스트레이터 비용을 단계별로
가를 수 없고, 도구 호출 수·읽은 파일·벽시계·게이트 재실행은 기록에는 있어도 뽑히지 않는다. 이 스크립트는
회차 매니페스트(run_manifest.py)가 준 창과 세션으로 그것들을 잰다.

규칙. 토큰(input · output · cache read · cache write 5m/1h)과 환산은 usage_report.py 의 함수를 **그대로 가져다** 같은 규칙으로
센다 — 응답 ID 마다 하나·출력은 최대값(read_session), 오케스트레이터의 생존 신호 대기 턴(is_wait_turn), 워커 세션 표지
(collect · qa_worker_marks), 하위 에이전트 역할(qa_subagent_role), 한도 소진(LIMIT_RE), 일반 에이전트 규칙(on_general_rule),
qa 단위 지표(qa_units). 그래서 창 전체의 roles · totals · units 는 usage_report 의 report() 와 같은 숫자이고(자기검증이
대조한다), 기준값 파일(references/usage-baseline-example.json)과 같은 이름으로 나온다.
  · 단계는 응답의 **첫 줄 시각**이 든 단계 창으로 가른다(창은 [그 단계 시각, 다음 단계 시각)). 그래서 단계별 합이 창 전체와
    같다. 첫 단계 기록 전의 응답은 «_before_first_stage» 로 따로 센다. 창(started_at ~ ended_at) 밖은 세지 않는다.
  · 도구 호출 수는 tool_use 블록(그 id 로 한 번), 도구 결과 크기는 tool_result 본문 바이트(UTF-8)다. 읽은 파일은 Read 도구의
    file_path·결과 바이트로만 센다 — Bash 로 읽은 것(cat·sed·head)은 명령만 보고 셀 수 없어 unavailable 로 둔다.
  · 셀 수 없는 값은 숫자를 지어내지 않는다. metrics_catalog 에 «measured / partial / unavailable + 이유» 로 적는다.
    덜 센 값은 partial 이다 — 묶음이 없거나 워크트리를 모르는 묶음·기록을 못 찾은 세션이 있으면 그 몫이 빠진 합계를
    rep["partial"] 에 올리고 경고한다(M3). 게이트 재실행은 매니페스트 행만 세므로, 오케스트레이터 기록의
    `gate_batch.py run` 호출 수와 행 수가 다르면 partial 이다. files_read.result_bytes 는 파일 크기가 아니라 Read 결과로
    문맥에 들어온 바이트이고, defects 는 결함 수가 아니라 케이스 수다(M4).
⚠️ 원장(cases.json)·기록·Orca 상태는 **읽기만** 한다.

  run_metrics.py --round-dir <회차 폴더> [--json] [--until ISO] [--projects-root <dir>] [--baseline <json>]
  run_metrics.py --selftest

  exit: 0 냈다 · 1 매니페스트를 못 읽었거나 형식을 어긴다 · 2 사용법
"""
from __future__ import annotations

import argparse
import datetime as _dt
import glob
import hashlib
import importlib.util
import json
import os
import re
import shutil
import statistics
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
USAGE_REPORT = os.path.join(HERE, "..", "..", "develop-batch", "scripts", "usage_report.py")
ORCH_ROLE = "오케스트레이터"
BEFORE = "_before_first_stage"
NO_STAGES = "_no_stages"
TOKEN_KEYS = ("responses", "output", "input", "cache_read", "cache_write_5m", "cache_write_1h")
# 지표 — 하나도 빠짐없이 metrics_catalog 에 «measured / unavailable» 로 나와야 한다(자기검증의 커버리지 단언)
GATE_RUN_RE = re.compile(r"\bgate_batch\.py\s+run\b")   # 오케스트레이터가 게이트를 낸 호출(qab gate_batch.py run …)
# 세션을 빠뜨리면 숫자가 덜 센 값이 되는 자리 — 빠진 세션이 하나라도 있으면 rep["partial"] 에 이 키들을 올린다(M3)
SESSION_DERIVED = ("totals", "roles", "units", "agents_by_role", "cost_share_by_kind", "activity", "activity_by_role",
                   "stages", "sessions")
P18_METRICS = ("run_id", "dispatch_id", "stage", "role", "model", "effort", "tokens_in_out", "cache_read_write",
               "tool_calls", "files_read", "wall_clock", "retries", "ci_reruns", "defects", "final_result")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def usage_report():
    return _load("qa_batch_usage_report", os.path.abspath(USAGE_REPORT))


def run_manifest():
    return _load("qa_batch_run_manifest", os.path.join(HERE, "run_manifest.py"))


def parse_ts(ur, v):
    """usage_report 와 같은 시각 해석(창 안·밖 판정이 read_session 과 한 글자도 다르면 안 된다)."""
    f = getattr(ur, "_ts", None)
    if f is not None:
        return f(v)
    if not isinstance(v, str) or not v:
        return None
    try:
        d = _dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=_dt.timezone.utc)


def iso(d):
    return d.astimezone(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


# ---------------------------------------------------------------- 활동 훑기(도구 · 읽은 파일 · 첫 줄 시각)
def _result_size(content):
    """tool_result 본문 → (텍스트 바이트, 이미지 블록 수)."""
    if isinstance(content, str):
        return len(content.encode("utf-8")), 0
    text, img = 0, 0
    if isinstance(content, list):
        for c in content:
            if isinstance(c, dict):
                if c.get("type") == "text" and isinstance(c.get("text"), str):
                    text += len(c["text"].encode("utf-8"))
                elif c.get("type") == "image":
                    img += 1
    return text, img


def scan_activity(path, since, until, ts):
    """기록 하나 → 창 안의 {응답 id → 첫 줄 시각, tool_use, tool_result, 첫·끝 시각}. 응답 판정은 read_session 과 같은 조건이다."""
    first, tools, results, tmin, tmax = {}, {}, {}, None, None
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return None
    read_ranges, read_digests = {}, {}
    with fh:
        for line in fh:
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if not isinstance(o, dict):
                continue
            t = ts(o.get("timestamp"))
            if not (t and since <= t < until):
                continue
            tmin = t if tmin is None or t < tmin else tmin
            tmax = t if tmax is None or t > tmax else tmax
            m = o.get("message") if isinstance(o.get("message"), dict) else {}
            kind = o.get("type")
            if kind == "assistant":
                mid, model = m.get("id"), m.get("model")
                if mid and model != "<synthetic>" and mid not in first:
                    first[mid] = t
                for b in (m.get("content") if isinstance(m.get("content"), list) else []):
                    if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("id") and b["id"] not in tools:
                        inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                        fp = inp.get("file_path") if b.get("name") == "Read" else None
                        if isinstance(fp, str):
                            read_ranges[b["id"]] = tuple(str(inp.get(k, "")) for k in ("offset", "limit", "pages"))
                        cmd = inp.get("command") if b.get("name") == "Bash" else None
                        tools[b["id"]] = (str(b.get("name") or "?"), t, fp if isinstance(fp, str) else None,
                                          cmd if isinstance(cmd, str) else None)
            elif kind == "user":
                c = m.get("content")
                for x in (c if isinstance(c, list) else []):
                    if isinstance(x, dict) and x.get("type") == "tool_result" and x.get("tool_use_id"):
                        tid = x["tool_use_id"]
                        if tid not in results:
                            nbytes, nimg = _result_size(x.get("content"))
                            results[tid] = (nbytes, nimg, bool(x.get("is_error")))
                            content = x.get("content")
                            if tid in read_ranges and nbytes and not nimg and not x.get("is_error"):
                                if isinstance(content, list) and all(isinstance(v, dict) and v.get("type") == "text" for v in content):
                                    content = json.dumps(content, ensure_ascii=False, sort_keys=True)
                                if isinstance(content, str):
                                    read_digests[tid] = hashlib.sha256(content.encode()).digest()
    return {"read_ranges": read_ranges, "read_digests": read_digests, "first": first, "tools": tools, "results": results, "tmin": tmin, "tmax": tmax}



# ---------------------------------------------------------------- 다른 회차가 섞였나
# 지휘 세션 하나가 QA 회차와 개발 회차(develop-batch·한 기능 개발 루프)를 함께 돌리면, 창 안의 하위 에이전트와 지휘 응답에
# 개발 몫이 섞인다. 그러면 QA 단계 비용으로 적힌 값의 큰 몫이 실제로는 개발 회차 몫일 수 있다. 섞인 몫은 빼지 않고
# (어느 응답이 어느 회차 것인지 지휘 세션 안에서는 가를 수 없다) 경고와 rep["foreign_suspects"] 로 밝힌다.
DEV_AGENT_TYPES = {"plan-lead", "build-lead", "develop-batch-worker", "roi-screen-author", "game-developer"}
DEV_DESC_RE = re.compile(r"(?<![A-Za-z0-9])P[1-7](?![0-9])|개발 ?루프|develop|dlp|리비전|트랙")
QA_DESC_RE = re.compile(r"(?<![A-Za-z0-9])B[1-6](?![0-9A-Za-z])|QA|qa-|결함|케이스")  # B3b 같은 개발 묶음 이름은 QA 단계가 아니다
FOREIGN_ORCH_MIN = 5
DEV_CMD_RE = re.compile(r"\bdlp\.py\b|develop-batch/scripts|develop_batch")


def foreign_mark(meta, case_ids):
    """하위 에이전트 meta → 다른 회차(개발) 것으로 보이면 그 이유, 아니면 None. 이 회차의 케이스 id 가 설명에 있으면 QA 것으로 본다."""
    at, d = meta.get("agentType") or "", meta.get("description") or ""
    if any(c and c in d for c in case_ids):
        return None
    if at in DEV_AGENT_TYPES:
        return f"개발 전용 에이전트({at})"
    if DEV_DESC_RE.search(d) and not QA_DESC_RE.search(d):
        return "설명이 개발 단계(P1~P7·트랙·리비전)를 가리킨다"
    return None

# ---------------------------------------------------------------- 단계 창
def stage_windows(m, since, until, ts):
    """매니페스트 stages → [(이름, 시작, 끝)] — 창 [since, until) 안으로 자른다. 첫 단계 전 구간은 BEFORE."""
    rows = []
    for s in m.get("stages") or []:
        t = ts(s.get("at"))
        if t is not None:
            rows.append((s["name"], t))
    rows.sort(key=lambda x: x[1])          # 안정 정렬 — 같은 초면 기록 순서
    if not rows:
        return [(NO_STAGES, since, until)]
    out = []
    if rows[0][1] > since:
        out.append((BEFORE, since, min(rows[0][1], until)))
    for i, (name, t) in enumerate(rows):
        start = max(t, since)
        end = min(rows[i + 1][1], until) if i + 1 < len(rows) else until
        if end > start:
            out.append((name, start, end))
    return out or [(NO_STAGES, since, until)]


def stage_of(t, windows):
    """시각 → 창 번호(창 밖이면 None)."""
    if t is None:
        return None
    for i, (_n, s, e) in enumerate(windows):
        if s <= t < e:
            return i
    return None


# ---------------------------------------------------------------- 세션 찾기
def find_transcript(root, session_id):
    hits = sorted(glob.glob(os.path.join(root, "*", session_id + ".jsonl")))
    return hits[0] if hits else None


FORK_SCAN_LINES = 2000   # forkedFrom 표지를 찾는 앞부분 줄 수 — 이어서 연 세션은 앞 세션 기록을 맨 앞에 복사해 담는다


def forked_from(path, limit=FORK_SCAN_LINES):
    """기록 앞부분의 forkedFrom.sessionId 집합. 지휘 세션이 이어서 열리면(fork·계정 전환 재개) 새 id 의 기록이 생기고,
    앞 세션에서 복사해 온 줄마다 이 표지가 붙는다."""
    out = set()
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for n, line in enumerate(fh):
                if n >= limit:
                    break
                if '"forkedFrom"' not in line:
                    continue
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                ff = o.get("forkedFrom") if isinstance(o, dict) else None
                if isinstance(ff, dict) and isinstance(ff.get("sessionId"), str):
                    out.add(ff["sessionId"])
    except OSError:
        pass
    return out


def continued_sessions(paths, since):
    """오케스트레이터 기록과 같은 폴더에서 그 세션을 이어서 연 기록을 끝까지(이은 것을 또 이은 것까지) 따라간다.
    창 시작 전에 수정이 끝난 파일은 보지 않는다. 매니페스트의 지휘 세션이 다른 id 로 이어지면,
    이것 없이는 지휘 몫이 통째로 빠진다."""
    known = {os.path.basename(p)[:-len(".jsonl")] for p in paths}
    cands = []
    for d in sorted({os.path.dirname(p) for p in paths}):
        for p in sorted(glob.glob(os.path.join(d, "*.jsonl"))):
            sid = os.path.basename(p)[:-len(".jsonl")]
            if sid in known:
                continue
            try:
                if os.path.getmtime(p) < since.timestamp():
                    continue
            except OSError:
                continue
            parents = forked_from(p)
            if parents:
                cands.append((p, sid, parents))
    found, grew = [], True
    while grew:
        grew = False
        for p, sid, parents in cands:
            if sid not in known and parents & known:
                known.add(sid)
                found.append(p)
                grew = True
    return found


def sessions_of(ur, m, since, until, root, rnd, warnings, gaps):
    """(세션 목록 [(path, role, extra)], 오케스트레이터를 어디서 찾았나). 워커는 usage_report.collect 와 같은 규칙으로 찾는다.
    찾지 못한 세션은 gaps 에 적는다 — 그 몫이 빠진 합계는 partial 이다(M3)."""
    orch_paths, extra = [], []
    for s in m.get("sessions") or []:
        sid, role = s.get("session_id"), s.get("role")
        p = find_transcript(root, sid) if isinstance(sid, str) else None
        if role == "orchestrator":
            if p:
                orch_paths.append(p)
            else:
                warnings.append(f"매니페스트의 오케스트레이터 세션 {sid} 기록을 못 찾았다({root}) — 그 몫이 빠진 숫자다")
                gaps.append(f"오케스트레이터 세션 {sid} 기록 없음")
                orch_paths.append(os.path.join(ur.project_dir(root, m["orch_tree"]), f"{sid}.jsonl"))
        elif p:
            extra.append((p, role, {"source": "manifest"}))
        else:
            warnings.append(f"매니페스트의 {role} 세션 {sid} 기록을 못 찾았다 — 그 몫이 빠진 숫자다")
            gaps.append(f"{role} 세션 {sid} 기록 없음")
    cont = continued_sessions([p for p in orch_paths if os.path.isfile(p)], since)
    for p in cont:
        warnings.append(f"매니페스트의 지휘 세션을 이어서 연 기록 {os.path.basename(p)[:-len('.jsonl')]} 을 오케스트레이터로 더했다"
                        "(forkedFrom) — 복사해 온 응답은 한 번만 센다")
    orch_paths = orch_paths + cont
    cont_real = {os.path.realpath(p) for p in cont}
    source = "manifest" if orch_paths else "usage_report_heuristic"
    if not orch_paths:
        warnings.append("매니페스트에 오케스트레이터 세션이 없다 — usage_report 의 판정(--run 을 단 Orca 명령 5회 이상)으로 찾았다")
    found = ur.collect(rnd, since, until, root, orch_paths or None, warnings)
    have = {os.path.realpath(p) for p, _r, _e in found}
    rows = [(p, r, dict(e, source="continued" if os.path.realpath(p) in cont_real
                        else "manifest" if r == ORCH_ROLE and source == "manifest" else e.get("source", "discovered")))
            for p, r, e in found]
    for p, r, e in extra:
        if os.path.realpath(p) not in have:
            rows.append((p, r, e))
            have.add(os.path.realpath(p))
    if not any(r == ORCH_ROLE for _p, r, _e in rows):
        gaps.append("오케스트레이터 기록을 하나도 못 찾았다")
    return rows, source


# ---------------------------------------------------------------- 집계
def _bucket():
    return {"responses": 0, "output": 0, "input": 0, "cache_read": 0, "cache_write_5m": 0, "cache_write_1h": 0,
            "usd": 0.0, "ctx": [], "agents": 0, "lost": 0, "models": {}}


def _small():
    return {**{k: 0 for k in TOKEN_KEYS}, "usd": 0.0}


def _act():
    return {"tool_calls_by_name": {}, "tool_errors_by_name": {}, "tool_result_bytes_by_name": {},
            # result_bytes = Read 결과로 문맥에 들어온 바이트(파일 크기가 아니다 — 부분 읽기·잘린 결과·줄번호가 섞인다)
            "files_read": {"calls": 0, "distinct": 0, "result_bytes": 0, "image_results": 0, "_paths": set(), "_repeat_bytes": {}, "repeat_calls": 0, "repeat_result_bytes": 0}}


def _fold_activity(acc, scan, windows, stage_acts, role_act):
    """훑은 도구 기록을 창 전체(acc) · 단계별 · 역할별로 더한다."""
    last_read = {}  # 한 transcript 안의 같은 경로·범위에서 직전 성공 결과와 비교한다.
    for tid, (name, t, fp, _cmd) in scan["tools"].items():
        res = scan["results"].get(tid)
        repeated = False
        if fp:
            key = (fp, scan["read_ranges"][tid])
            digest = scan["read_digests"].get(tid)
            repeated = digest is not None and last_read.get(key) == digest
            last_read[key] = digest
        si = stage_of(t, windows)
        for a in [acc, role_act] + ([stage_acts[si]] if si is not None else []):
            a["tool_calls_by_name"][name] = a["tool_calls_by_name"].get(name, 0) + 1
            if res:
                a["tool_result_bytes_by_name"][name] = a["tool_result_bytes_by_name"].get(name, 0) + res[0]
                if res[2]:
                    a["tool_errors_by_name"][name] = a["tool_errors_by_name"].get(name, 0) + 1
            if name == "Read":
                fr = a["files_read"]
                fr["calls"] += 1
                if repeated:
                    fr["repeat_calls"] += 1
                    fr["repeat_result_bytes"] += res[0]
                    paths = fr["_repeat_bytes"]
                    paths[fp] = paths.get(fp, 0) + res[0]
                if fp:
                    fr["_paths"].add(fp)
                if res:
                    fr["result_bytes"] += res[0]
                    fr["image_results"] += 1 if res[1] else 0


def _finish_act(a):
    fr = a["files_read"]
    paths = fr.pop("_repeat_bytes")
    fr["top_repeat_paths"] = sorted(paths.items(), key=lambda entry: (-entry[1], entry[0]))[:10]
    fr["distinct"] = len(fr.pop("_paths"))
    for k in ("tool_calls_by_name", "tool_errors_by_name", "tool_result_bytes_by_name"):
        a[k] = dict(sorted(a[k].items()))
    a["tool_calls"] = sum(a["tool_calls_by_name"].values())
    return a


def cost_parts(ur, r):
    """응답 하나의 종류별 환산(응답마다 그 모델 단가) — usage_report 의 cost_parts 가 있으면 그것을 쓴다."""
    f = getattr(ur, "cost_parts", None)
    if f is not None:
        return f(r)
    p = ur.price_of(r["model"])
    return {"input": r["inp"] * p["inp"] / 1e6, "cache_read": r["cr"] * p["cr"] / 1e6, "output": r["out"] * p["out"] / 1e6,
            "cache_write": (r["c5"] * p["c5"] + r["c1"] * p["c1"]) / 1e6}


def gate_metrics(gates):
    """매니페스트 gates → 실행 수 · 재실행(같은 sha 재제출 / 수정 뒤 다시) · 상태별."""
    by, seen_sha, seen_branch, same, after = {}, set(), set(), 0, 0
    for g in gates:
        by[g.get("status")] = by.get(g.get("status"), 0) + 1
        k_sha, k_br = (g.get("branch"), g.get("sha"), g.get("scope")), (g.get("branch"), g.get("scope"))
        if k_sha in seen_sha:
            same += 1
        elif k_br in seen_branch:
            after += 1
        seen_sha.add(k_sha)
        seen_branch.add(k_br)
    return {"runs": len(gates), "full_runs": sum(1 for g in gates if g.get("scope") == "full"),
            "by_status": dict(sorted(by.items(), key=lambda kv: str(kv[0]))), "reruns_same_sha": same,
            "reruns_after_change": after, "branches": len({g.get("branch") for g in gates})}


def case_outcomes(m, warnings):
    """묶음의 케이스 id → 원장(읽기만)의 status · resolution · kind · verify.rounds."""
    ids = []
    for b in m.get("batches") or []:
        for c in b.get("case_ids") or []:
            if c not in ids:
                ids.append(c)
    out = {"count": len(ids), "outcomes": [], "by_status": {}, "by_resolution": {}, "by_kind": {}, "available": False}
    if not ids:
        return out
    try:
        with open(m["ledger"]["path"], encoding="utf-8") as fh:
            led = json.load(fh)
        cases = {c.get("id"): c for c in led.get("cases") or [] if isinstance(c, dict)}
    except (OSError, ValueError, AttributeError) as exc:
        warnings.append(f"원장을 못 읽어 케이스 결과를 못 냈다: {exc}")
        return out
    out["available"] = True
    for cid in ids:
        c = cases.get(cid)
        if c is None:
            warnings.append(f"원장에 케이스 {cid} 가 없다")
            out["outcomes"].append({"id": cid, "status": None, "resolution": None, "kind": None, "verify_rounds": None})
            continue
        v = c.get("verify") if isinstance(c.get("verify"), dict) else {}
        row = {"id": cid, "status": c.get("status"), "resolution": c.get("resolution"), "kind": c.get("kind"),
               "verify_rounds": v.get("rounds") if isinstance(v.get("rounds"), int) else None}
        out["outcomes"].append(row)
        for key, fld in (("by_status", "status"), ("by_resolution", "resolution"), ("by_kind", "kind")):
            out[key][str(row[fld])] = out[key].get(str(row[fld]), 0) + 1
    return out


def measure(m, root, until_override=None, ur=None):
    ur = ur or usage_report()
    ts = lambda v: parse_ts(ur, v)  # noqa: E731
    warnings = []
    since = ts(m["started_at"])
    window_open = False
    if until_override:
        until = ts(until_override)
    elif m.get("ended_at"):
        until = ts(m["ended_at"])
    else:
        until, window_open = _dt.datetime.now(_dt.timezone.utc), True
        warnings.append("회차가 아직 닫히지 않았다(ended_at 없음) — 지금까지만 셌다")
    case_ids = sorted({c for b in m.get("batches") or [] for c in b.get("case_ids") or []})
    # 오케스트레이터는 회차 트리에서 돈다 — main_repo 를 비우면 usage_report 가 «메인 레포를 모른다» 경고를 늘 붙인다
    rnd = {"id": m.get("run_id") or os.path.basename(m["round_dir"]), "kind": "qa", "orca_run": m.get("run_id"),
           "orchestrator": {"main_repo": m["orch_tree"], "tree": m["orch_tree"]},
           "bundles": [{"id": b["branch"], "worktree": b["worktree"]} for b in m.get("batches") or [] if b.get("worktree")],
           "cases": len(case_ids) or None}
    windows = stage_windows(m, since, until, ts)
    gaps = []
    batches = m.get("batches") or []
    if not batches:
        warnings.append("매니페스트에 묶음(batches)이 없다 — 1·3단계 워커 세션을 찾을 자리가 없어 그 몫이 빠졌다"
                        "(0b 뒤 run_manifest.py batches 를 부른다)")
        gaps.append("묶음(batches) 없음 — 워커 세션 몫이 빠졌다")
    holes = [b.get("branch") for b in batches if not b.get("worktree")]
    if holes:
        warnings.append(f"워크트리를 모르는 묶음 {len(holes)}개({', '.join(map(str, holes))}) — 그 워커 세션을 못 찾아 그 몫이 "
                        "빠졌다(워크트리를 세운 뒤 run_manifest.py batches 를 다시 부른다)")
        gaps.append(f"워크트리 모르는 묶음 {', '.join(map(str, holes))} — 워커 세션 몫이 빠졌다")
    sessions, orch_source = sessions_of(ur, m, since, until, root, rnd, warnings, gaps)
    gate_calls = 0 if any(r == ORCH_ROLE for _p, r, _e in sessions) else None

    roles, units, rows, agents_by_role, off_rule = {}, {"heartbeat_wakes": 0, "heartbeat_responses": 0,
                                                       "heartbeat_cache_read": 0, "component_reviews": 0,
                                                       "re_reviews": 0, "lost_agents": 0, "general_agents": 0,
                                                       "general_agents_opus": 0, "general_agents_off_rule": 0}, [], {}, []
    stage_roles = [{} for _ in windows]
    stage_acts = [_act() for _ in windows]
    acts, role_acts = _act(), {}
    kind_cost = {k: 0.0 for k in ("input", "cache_read", "output", "cache_write")}
    unattributed = [0]
    foreign = {"agents": [], "usd": 0.0, "orchestrator_dev_calls": 0}

    def add(role, s, ids, scan, agent=False, lost=False):
        g = roles.setdefault(role, _bucket())
        for i in ids:
            r = s["by"][i]
            g["responses"] += 1; g["output"] += r["out"]; g["input"] += r["inp"]; g["cache_read"] += r["cr"]
            g["cache_write_5m"] += r["c5"]; g["cache_write_1h"] += r["c1"]; g["usd"] += ur.usd(r); g["ctx"].append(ur._ctx(r))
            key = f"{r['model']}·{r['effort']}"
            g["models"][key] = g["models"].get(key, 0) + 1
            for k, v in cost_parts(ur, r).items():
                kind_cost[k] += v
            si = stage_of((scan or {}).get("first", {}).get(i), windows)
            if si is None:
                unattributed[0] += 1
                continue
            sg = stage_roles[si].setdefault(role, _small())
            for k, rk in (("output", "out"), ("input", "inp"), ("cache_read", "cr"), ("cache_write_5m", "c5"),
                          ("cache_write_1h", "c1")):
                sg[k] += r[rk]
            sg["responses"] += 1
            sg["usd"] += ur.usd(r)
        if agent:
            g["agents"] += 1
            g["lost"] += 1 if lost else 0

    seen_resp, seen_tools = set(), set()     # 이어서 연 세션은 앞 세션의 응답·도구 줄을 복사해 담는다 — 기록 사이에서 한 번만 센다
    for path, role, extra in sessions:
        s = ur.read_session(path, since, until, with_turns=(role == ORCH_ROLE))
        if s is None:
            warnings.append(f"기록을 못 읽었다: {path}")
            gaps.append(f"기록을 못 읽었다: {os.path.basename(path)}")
            continue
        s["ids"] = [i for i in s["ids"] if i not in seen_resp]
        seen_resp.update(s["ids"])
        scan = scan_activity(path, since, until, ts) or {"first": {}, "tools": {}, "results": {}, "tmin": None, "tmax": None}
        scan["tools"] = {k: v for k, v in scan["tools"].items() if k not in seen_tools}
        seen_tools.update(scan["tools"])
        ra = role_acts.setdefault(role, _act())
        _fold_activity(acts, scan, windows, stage_acts, ra)
        rows.append({"path": path, "role": role, **extra, "responses": len(s["ids"]),
                     "first_at": iso(scan["tmin"]), "last_at": iso(scan["tmax"]),
                     "span_seconds": int((scan["tmax"] - scan["tmin"]).total_seconds()) if scan["tmin"] else 0})
        if role == ORCH_ROLE:
            gate_calls = (gate_calls or 0) + sum(len(GATE_RUN_RE.findall(c or "")) for n_, _t, _f, c in scan["tools"].values()
                                                 if n_ == "Bash")
            foreign["orchestrator_dev_calls"] += sum(1 for n_, _t, _f, c in scan["tools"].values()
                                                     if n_ in ("Bash", "REPL") and DEV_CMD_RE.search(c or ""))
            hb_ids = set()
            for tr in s["turns"]:
                if ur.is_wait_turn(tr):
                    units["heartbeat_wakes"] += 1
                    hb_ids.update(tr["ids"])
            hb = [i for i in s["ids"] if i in hb_ids]
            units["heartbeat_responses"] += len(hb)
            units["heartbeat_cache_read"] += sum(s["by"][i]["cr"] for i in hb)
            add("오케스트레이터: 생존 신호 대기", s, hb, scan)
            add("오케스트레이터: 그 밖", s, [i for i in s["ids"] if i not in hb_ids], scan)
        else:
            add(role, s, s["ids"], scan)
        for mp in sorted(glob.glob(os.path.join(path[:-len(".jsonl")], "subagents", "agent-*.meta.json"))):
            try:
                with open(mp, encoding="utf-8", errors="replace") as fh:
                    meta = json.load(fh)
            except (OSError, ValueError):
                meta = {}
            meta = meta if isinstance(meta, dict) else {}
            sp = mp[:-len(".meta.json")] + ".jsonl"
            sub = ur.read_session(sp, since, until)
            if not sub or not sub["responses"]:
                continue
            srole = ur.qa_subagent_role(meta)
            why = foreign_mark(meta, case_ids)
            if why:
                usd = sum(ur.usd(sub["by"][i]) for i in sub["ids"])
                foreign["usd"] += usd
                foreign["agents"].append({"description": meta.get("description") or "", "agent_type": meta.get("agentType") or "",
                                          "reason": why, "usd": round(usd, 2)})
            lost = bool(ur.LIMIT_RE.search(sub["last_text"] or ""))
            sscan = scan_activity(sp, since, until, ts) or {"first": {}, "tools": {}, "results": {}}
            _fold_activity(acts, sscan, windows, stage_acts, role_acts.setdefault(srole, _act()))
            add(srole, sub, sub["ids"], sscan, agent=True, lost=lost)
            units["lost_agents"] += 1 if lost else 0
            if srole == ur.QA_GENERAL_ROLE:
                units["general_agents"] += 1
                units["general_agents_opus"] += 1 if "opus" in ur.major_model(sub["responses"]) else 0
                model, effort = ur.major_pair(sub["responses"])
                if not ur.on_general_rule(model, effort):
                    units["general_agents_off_rule"] += 1
                    off_rule.append({"launcher": role, "description": meta.get("description") or "",
                                     "model": model, "effort": effort})
            agents_by_role[srole] = agents_by_role.get(srole, 0) + 1
    # 지휘 세션의 개발 도구 호출 몇 번(상태 조회 등)만으로는 울리지 않는다
    if foreign_warns(len(foreign["agents"]), foreign["orchestrator_dev_calls"]):
        ex = " · ".join(a["description"][:30] for a in foreign["agents"][:3])
        warnings.append(f"⚠️ 같은 구간에 다른 회차(개발) 작업이 섞였다 — 하위 에이전트 {len(foreign['agents'])}명 "
                        f"${foreign['usd']:.2f}{' (' + ex + ')' if ex else ''} · 지휘 세션의 개발 도구 호출 "
                        f"{foreign['orchestrator_dev_calls']}회. 이 몫은 빼지 않고 위 합계와 단계 비용에 들어 있다 — "
                        "QA 비용으로 인용하기 전에 foreign_suspects 를 보고 나눠라")
    foreign["usd"] = round(foreign["usd"], 2)
    if unattributed[0]:
        warnings.append(f"단계 창에 못 넣은 응답 {unattributed[0]}개 — 첫 줄 시각을 못 찾았다(단계별 합이 창 전체보다 작다)")

    total = sum(g["usd"] for g in roles.values()) or 1.0
    out_roles = {}
    for k, g in sorted(roles.items(), key=lambda kv: -kv[1]["usd"]):
        ctx = g.pop("ctx")
        out_roles[k] = {**g, "usd": round(g["usd"], 2), "share": round(g["usd"] / total, 4),
                        "ctx_median": int(statistics.median(ctx)) if ctx else 0}
    tot = {k: sum(g[k] for g in out_roles.values()) for k in
           ("responses", "output", "input", "cache_read", "cache_write_5m", "cache_write_1h", "agents", "lost")}
    tot["usd"] = round(sum(g["usd"] for g in out_roles.values()), 2)
    units["usd_per_component_review"] = round(out_roles.get("P2 컴포넌트 검토", {}).get("usd", 0) /
                                              max(units["component_reviews"], 1), 3)
    units.update(ur.qa_units(rnd, out_roles, tot))
    all_usd = sum(kind_cost.values()) or 1e-9

    stages = []
    for i, (name, s0, s1) in enumerate(windows):
        sr = {k: {**v, "usd": round(v["usd"], 2)} for k, v in sorted(stage_roles[i].items())}
        st_tot = {k: sum(v[k] for v in stage_roles[i].values()) for k in TOKEN_KEYS}
        st_tot["usd"] = round(sum(v["usd"] for v in stage_roles[i].values()), 2)
        stages.append({"index": i, "name": name, "start": iso(s0), "end": iso(s1),
                       "wall_seconds": int((s1 - s0).total_seconds()), "totals": st_tot, "roles": sr,
                       **{k: v for k, v in _finish_act(stage_acts[i]).items()}})
    activity = _finish_act(acts)
    by_role_act = {k: _finish_act(v) for k, v in sorted(role_acts.items())}
    gates = gate_metrics(m.get("gates") or [])
    gates["orchestrator_run_calls"] = gate_calls       # None = 오케스트레이터 기록이 없어 못 셌다
    if gate_calls is not None and gates["full_runs"] and gate_calls != gates["full_runs"]:
        warnings.append(f"오케스트레이터 기록의 gate_batch.py run 호출 {gate_calls}회와 매니페스트 full 게이트 행 "
                        f"{gates['full_runs']}개가 다르다 — 매니페스트에 안 적힌 게이트(또는 거부된 호출)가 있다. "
                        "재실행 수는 적힌 행만 센다")
    cases = case_outcomes(m, warnings)
    models = sorted({mk for g in out_roles.values() for mk in g["models"]})
    rep = {"schema_version": 1, "kind": "qa", "round": rnd["id"], "run_id": m.get("run_id"), "round_dir": m["round_dir"],
           "window": {"since": since.isoformat(), "until": until.isoformat(), "open": window_open,
                      "wall_seconds": int((until - since).total_seconds())},
           "orchestrator_source": orch_source, "warnings": warnings, "sessions": rows,
           "roles": out_roles, "totals": tot, "units": units, "agents_by_role": dict(sorted(agents_by_role.items())),
           "off_rule_agents": off_rule, "foreign_suspects": foreign,
           "cost_share_by_kind": {k: round(kind_cost[k] / all_usd, 4) for k in ("cache_read", "output", "cache_write")},
           "cost_share_method": "per_response",
           "stages": stages, "activity": activity, "activity_by_role": by_role_act, "gates": gates, "cases": cases}
    # 덜 센 값 — 빠진 세션이 있으면 그 몫이 들어가야 할 합계를 partial 로 밝힌다(숫자를 지어내지 않는다 · M3)
    partial = {k: list(gaps) for k in SESSION_DERIVED} if gaps else {}
    if unattributed[0]:
        partial.setdefault("stages", []).append(f"단계 창에 못 넣은 응답 {unattributed[0]}개")
    rep["partial"] = partial
    rep["metrics_catalog"] = catalog(rep, m, models, gaps)
    return rep


def catalog(rep, m, models, gaps=()):
    """지표마다 «measured(어디에) · partial(어디에 · 무엇이 빠졌나) · unavailable(왜)».

    제공 안 되면 unavailable, 추정 금지. 셀 수 있는 것은 세되 덜 센 것은 partial 로 밝힌다(M4)."""
    has_effort = any("·None" not in k for k in models)
    all_effort = bool(models) and all("·None" not in k for k in models)
    gap = "빠진 세션: " + " · ".join(gaps) if gaps else ""

    def ms(metric, key, note=""):
        return {"metric": metric, "status": "measured", "key": key, "note": note}

    def pa(metric, key, reason):
        return {"metric": metric, "status": "partial", "key": key, "reason": reason}

    def na(metric, reason):
        return {"metric": metric, "status": "unavailable", "reason": reason}

    def by_sessions(metric, key, note=""):     # 세션 기록에서 센 값 — 빠진 세션이 있으면 partial
        return pa(metric, key, gap + (f" · {note}" if note else "")) if gaps else ms(metric, key, note)

    fr = rep["activity"]["files_read"]
    if fr.get("repeat_calls"):
        lines.append(f"같은 세션·경로·범위의 동일 Read 응답 {fr['repeat_calls']}회 · {fr['repeat_result_bytes']:,} B (절감액 미측정)")
        lines.extend(f"  {path} · {size:,} B" for path, size in fr["top_repeat_paths"])
    gm = rep["gates"]
    calls, rows = gm.get("orchestrator_run_calls"), gm.get("full_runs", 0)
    if not m.get("gates"):
        ci = (pa("ci_reruns", "gates.orchestrator_run_calls",
                 f"매니페스트에 게이트 행이 없어 재실행 구분(같은 sha · 수정 뒤)을 못 한다 — 오케스트레이터 기록의 "
                 f"gate_batch.py run 호출 수({calls}회)만 셌다") if calls
              else na("ci_reruns", "매니페스트에 게이트 행이 없다(gate 로 찍는다)"))
    elif calls is None:
        ci = pa("ci_reruns", "gates.reruns_same_sha · gates.reruns_after_change",
                "오케스트레이터 기록을 못 찾아 매니페스트 행과 대조하지 못했다 — 적힌 행만 셌다")
    elif calls != rows:
        ci = pa("ci_reruns", "gates.reruns_same_sha · gates.reruns_after_change · gates.orchestrator_run_calls",
                f"오케스트레이터 기록의 gate_batch.py run 호출 {calls}회와 매니페스트 full 게이트 행 {rows}개가 다르다 — "
                "적힌 행만 셌다")
    else:
        ci = ms("ci_reruns", "gates.reruns_same_sha · gates.reruns_after_change",
                f"매니페스트 행 {rows}개 = 오케스트레이터 기록의 gate_batch.py run 호출 {calls}회")

    c = [ms("run_id", "run_id") if m.get("run_id") else na("run_id", "매니페스트에 Run 이 아직 없다(Orca Run 은 1단계에서 생긴다 — run-id 로 붙인다)"),
         na("dispatch_id", "워커 세션과 Orca dispatch 를 잇는 기록이 없다 — 워크트리·spec 머리 표지로 근사할 수는 있지만 추정이라 내지 않는다"),
         ((pa("stage", "stages", "; ".join(x for x in rep["partial"].get("stages", []) if x.startswith("단계 창에 못 넣은")))
           if any(x.startswith("단계 창에 못 넣은") for x in rep["partial"].get("stages", []))
           else ms("stage", "stages", "응답 첫 줄 시각이 든 단계 창")) if m.get("stages")
          else na("stage", "매니페스트에 단계 경계가 없다(stage 로 찍는다)")),
         by_sessions("role", "roles"), by_sessions("model", "roles[].models"),
         (by_sessions("effort", "roles[].models", "기록 줄의 effort 칸") if all_effort
          else pa("effort", "roles[].models", "일부 응답의 기록 줄에 effort 칸이 없다(model·None 으로 센다)"
                  + (f" · {gap}" if gap else "")) if has_effort else na("effort", "기록에 effort 칸이 없다")),
         by_sessions("tokens_in_out", "totals.input · totals.output"),
         by_sessions("cache_read_write", "totals.cache_read · totals.cache_write_5m · totals.cache_write_1h"),
         by_sessions("tool_calls", "activity.tool_calls_by_name · stages[].tool_calls_by_name"),
         pa("files_read", "activity.files_read.calls · distinct · result_bytes",
            "Read 도구만 센다 — Bash 로 읽은 것(cat·sed·head)은 빠진다. result_bytes 는 파일 크기가 아니라 Read 결과로 "
            "문맥에 들어온 바이트다" + (f" · {gap}" if gap else "")),
         ms("wall_clock", "window.wall_seconds · stages[].wall_seconds · sessions[].span_seconds"),
         na("retries", "«재시도» 의 정의가 정해지지 않았다(같은 명령 반복·도구 오류 뒤 재호출·워커 재기동이 섞인다). "
                       "관련 값으로 도구 오류 수(activity.tool_errors_by_name)와 게이트 재제출(gates.reruns_same_sha)만 잰다"),
         ci,
         (pa("defects", "cases.count · cases.by_kind",
             "결함 수가 아니라 이 회차가 다룬 케이스 수다(kind 가 defect 인 것은 cases.by_kind.defect). 검증 라운드의 "
             "HIGH·MED·LOW 발견 수는 세지 않는다 — 원장 Finding 구조(P0-3)가 정해진 뒤 잇는다")
          if rep["cases"]["available"] else na("defects", "묶음의 케이스 id 나 원장이 없다")),
         ms("final_result", "cases.outcomes[].status · resolution") if rep["cases"]["available"]
         else na("final_result", "묶음의 케이스 id 나 원장이 없다")]
    return c


# ---------------------------------------------------------------- 사람이 읽는 꼴
def render(rep, base=None):
    w = rep["window"]
    lines = [f"회차 {rep['round']} · {w['since']} ~ {w['until']}" + (" (열림)" if w["open"] else "")
             + f" · 벽시계 {w['wall_seconds'] // 60}분",
             f"세션 {len(rep['sessions'])}개 · 응답 {rep['totals']['responses']} · 하위 에이전트 {rep['totals']['agents']} · "
             f"환산 합계 ${rep['totals']['usd']} · 도구 호출 {rep['activity']['tool_calls']} · "
             f"Read {rep['activity']['files_read']['calls']}회({rep['activity']['files_read']['distinct']}개 파일, "
             f"결과 {rep['activity']['files_read']['result_bytes']:,} B)"
             + (" · ⚠️ 부분값(빠진 세션이 있다): " + " · ".join(sorted(rep["partial"])) if rep.get("partial") else ""), "",
             "| 역할 | 응답 | 생성 | 캐시 읽기 | 문맥 중앙값 | 에이전트 | 환산 비중 |", "|---|---:|---:|---:|---:|---:|---:|"]
    for k, g in rep["roles"].items():
        lines.append(f"| {k} | {g['responses']} | {g['output']:,} | {g['cache_read']:,} | {g['ctx_median']:,} | "
                     f"{g['agents']} | {g['share'] * 100:.1f}% |")
    lines += ["", "| 단계 | 시작 | 벽시계 | 응답 | 환산 | 도구 호출 | Read 결과(B) |", "|---|---|---:|---:|---:|---:|---:|"]
    for s in rep["stages"]:
        lines.append(f"| {s['name']} | {s['start']} | {s['wall_seconds'] // 60}분 | {s['totals']['responses']} | "
                     f"${s['totals']['usd']} | {s['tool_calls']} | {s['files_read']['result_bytes']:,} |")
    gm = rep["gates"]
    lines += ["", f"게이트 {gm['runs']}회(full {gm['full_runs']}) · 같은 sha 재제출 {gm['reruns_same_sha']} · 수정 뒤 다시 "
                  f"{gm['reruns_after_change']} · " + " · ".join(f"{k} {v}" for k, v in gm["by_status"].items())
                  + f" · 오케스트레이터 기록의 gate_batch.py run 호출 "
                  + (f"{gm['orchestrator_run_calls']}회" if gm.get("orchestrator_run_calls") is not None else "못 셌다")]
    cs = rep["cases"]
    lines.append(f"케이스 {cs['count']}건" + ((" · " + " · ".join(f"{k} {v}" for k, v in cs["by_status"].items()))
                                            if cs["available"] else " · 원장 결과 없음"))
    if base:
        lines += ["", "| 단위 지표 | 값 | 기준 |", "|---|---:|---:|"]
        for k in sorted(set(rep["units"]) | set((base.get("units") or {}))):
            lines.append(f"| {k} | {rep['units'].get(k)} | {(base.get('units') or {}).get(k)} |")
        if base.get("kind", "qa") != "qa":
            rep["warnings"].append(f"기준값은 {base.get('kind')} 회차다 — 단위 지표를 나란히 읽지 마라")
    lines += ["", "| P1-8 지표 | 상태 | 어디에 · 왜 |", "|---|---|---|"]
    for c in rep["metrics_catalog"]:
        why = " — ".join(x for x in (c.get("key"), c.get("reason") if c["status"] != "measured" else c.get("note")) if x)
        lines.append(f"| {c['metric']} | {c['status']} | {why} |")
    if rep["warnings"]:
        lines += ["", "경고 — 이 숫자가 덮지 못한 자리:"] + [f"- {x}" for x in rep["warnings"]]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="run_metrics", description="qa-batch 회차 계측(run-manifest.json + 기록)")
    ap.add_argument("--round-dir")
    ap.add_argument("--json", action="store_true", help="결과 JSON 을 낸다(기준값 파일과 같은 이름의 roles·totals·units 포함)")
    ap.add_argument("--until", help="ISO 시각 — 닫히지 않은 회차를 여기까지 센다(기본: ended_at, 없으면 지금)")
    ap.add_argument("--projects-root", default=os.path.expanduser("~/.claude/projects"))
    ap.add_argument("--baseline", help="나란히 볼 기준값 JSON(예: references/usage-baseline-example.json)")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not a.round_dir or not os.path.isabs(a.round_dir):
        ap.error("--round-dir 는 회차 폴더 절대경로다")
    rm = run_manifest()
    try:
        m = rm.load(os.path.realpath(a.round_dir))
    except rm.Refuse as exc:
        print(f"⛔ [run_metrics] {exc}", file=sys.stderr)
        return 1
    rep = measure(m, a.projects_root, a.until)
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1, sort_keys=True))
    else:
        base = None
        if a.baseline:
            with open(a.baseline, encoding="utf-8") as fh:
                base = json.load(fh)
        print(render(rep, base))
    return 0


# ---------------------------------------------------------------- 자기검증
SELFTEST_MIN = 66   # 현재 실제 건수. 느슨하게 두면 검사 여럿이 사라져도 통과한다(올리기만 한다)


def selftest():
    fails, ran = [], [0]

    def check(name, cond):
        ran[0] += 1
        if not cond:
            fails.append(name)
            print(f"   ✗ {name}")

    ur = usage_report()
    sb = os.path.realpath(tempfile.mkdtemp(prefix="run_metrics_selftest_"))
    try:
        selftest_body(check, ur, sb)
    finally:
        shutil.rmtree(sb, ignore_errors=True)
    if ran[0] < SELFTEST_MIN:
        fails.append(f"검사가 {ran[0]}건만 돌았다 — 최소 {SELFTEST_MIN}건")
        print(f"   ✗ {fails[-1]}")
    print(f"[run_metrics] selftest {'FAIL' if fails else 'PASS'} ({len(fails)} 실패 · {ran[0]}건 돎, 최소 {SELFTEST_MIN})")
    return 1 if fails else 0


def _line(kind, ts_, **kw):
    return json.dumps({"type": kind, "timestamp": ts_, **kw}, ensure_ascii=False)


def _resp(ts_, mid, out=10, inp=1, cr=100, c5=5, c1=0, model="claude-opus-5-5", effort="max", content=None):
    return _line("assistant", ts_, effort=effort, message={
        "id": mid, "model": model, "content": content or [{"type": "text", "text": "ok"}],
        "usage": {"input_tokens": inp, "output_tokens": out, "cache_read_input_tokens": cr,
                  "cache_creation_input_tokens": c5 + c1,
                  "cache_creation": {"ephemeral_5m_input_tokens": c5, "ephemeral_1h_input_tokens": c1}}})


def _user(ts_, content):
    return _line("user", ts_, message={"role": "user", "content": content})


def _tool_use(tid, name, **inp):
    return {"type": "tool_use", "id": tid, "name": name, "input": inp}


def _tool_result(tid, content, is_error=False):
    return {"type": "tool_result", "tool_use_id": tid, "content": content, "is_error": is_error}


def foreign_warns(n_agents, orch_dev_calls):
    """다른 회차 섞임 경고를 낼지: 개발 하위 에이전트가 하나라도 있거나, 지휘 세션의 개발 도구 호출이 FOREIGN_ORCH_MIN 회 이상."""
    return n_agents > 0 or orch_dev_calls >= FOREIGN_ORCH_MIN


def selftest_body(check, ur, sb):
    # 경고 문턱 — 지휘 세션의 개발 도구 호출 4회는 조용하고 5회는 울린다(FOREIGN_ORCH_MIN), 하위 에이전트 1명이면 늘 울린다
    check("개발 도구 호출 4회에 섞임 경고를 냈다", not foreign_warns(0, FOREIGN_ORCH_MIN - 1))
    check("개발 도구 호출 5회에 섞임 경고를 안 냈다", foreign_warns(0, FOREIGN_ORCH_MIN) and FOREIGN_ORCH_MIN == 5)
    check("개발 하위 에이전트 1명에 섞임 경고를 안 냈다", foreign_warns(1, 0))
    # 다른 회차 섞임 판정 — 개발 전용 에이전트·개발 단계 설명은 잡고, 이 회차 케이스·QA 단계는 놓아 둔다
    check("개발 전용 에이전트를 다른 회차로 못 봤다", foreign_mark({"agentType": "build-lead", "description": "P2 구현"}, ["c1"]))
    check("개발 단계 설명을 다른 회차로 못 봤다", foreign_mark({"agentType": "isolated-adversarial-verifier",
                                                           "description": "P3 시각 검증 2라운드"}, ["c1"]))
    check("개발 묶음 이름(B3b)이 붙은 개발 단계를 QA 단계로 봤다",
          foreign_mark({"agentType": "runtime-qa-verifier", "description": "B3b P4 검증 Opus"}, ["c1"]))
    check("이 회차 케이스 id 가 든 하위 에이전트를 다른 회차로 봤다",
          foreign_mark({"agentType": "build-lead", "description": "c1 수정"}, ["c1"]) is None)
    check("QA 단계 하위 에이전트를 다른 회차로 봤다",
          foreign_mark({"agentType": "runtime-qa-verifier", "description": "B5 2라운드 기기 검증 A"}, ["c1"]) is None)
    check("지휘 세션의 개발 도구 호출을 못 알아봤다", bool(DEV_CMD_RE.search("python3 scripts/dlp.py set-phase t r P2 pass"))
          and not DEV_CMD_RE.search("python3 scripts/qa_case.py set-phase c1 B5 pass"))
    # 같은 바이트 수의 다른 내용, 범위 변경, 오류, 재전송, 세션 경계를 함께 확인한다.
    sample = os.path.join(sb, "reads.jsonl")
    lines = []
    for i, (offset, body, error) in enumerate([(1, "AAA", False), (1, "BBB", False),
                                              (1, "BBB", False), (5, "BBB", False),
                                              (5, "BBB", True), (5, "BBB", False)]):
        tid = f"read{i}"
        lines.extend([_resp("t", tid, content=[_tool_use(tid, "Read", file_path="sample", offset=offset)]),
                      _user("t", [_tool_result(tid, body, error)])])
    with open(sample, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines + lines[-2:]))
    scan = scan_activity(sample, "a", "z", lambda t: t)
    total = _act()
    for _ in range(2):
        _fold_activity(total, scan, [], [], _act())
    fr = _finish_act(total)["files_read"]
    check("세션 경계와 중복 전송을 구분해 동일 응답만 집계", fr["repeat_calls"] == 2 and fr["calls"] == 12)
    check("동일 길이의 내용 변경·범위 변경·오류를 제외한 결과 바이트", fr["repeat_result_bytes"] == 6)
    check("반복 경로와 크기를 보고하되 본문을 싣지 않는다", fr["top_repeat_paths"] == [("sample", 6)])
    root = os.path.join(sb, "projects")
    orch = os.path.join(sb, "orch")
    wt = os.path.join(sb, "orch-qa-one")
    other = os.path.join(sb, "elsewhere")
    rd = os.path.join(orch, "docs", "designs", "handoff", "qa-round-x")
    for d in (root, orch, wt, other, rd):
        os.makedirs(d, exist_ok=True)
    ORCH_ID, WORKER_ID, EXTRA_ID, MISS_ID = ("11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222",
                                             "33333333-3333-3333-3333-333333333333", "44444444-4444-4444-4444-444444444444")
    T = lambda h, m=0, s=0: f"2026-10-17T{h:02d}:{m:02d}:{s:02d}.000Z"   # noqa: E731
    pd = lambda p: ur.project_dir(root, p)                                # noqa: E731

    def write(path, lines):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")

    # 오케스트레이터 — 창 10:00~19:00 · 단계 0@11:00 · 1@13:00 · 3@15:00
    write(os.path.join(pd(orch), ORCH_ID + ".jsonl"), [
        _user(T(9, 0), "qa-batch 회차를 시작한다"),
        _resp(T(9, 50), "m_before_window", out=999, content=[_tool_use("tu0", "Read", file_path="/x/z.md")]),  # 창 앞
        _user(T(9, 51), [_tool_result("tu0", "창 앞에서 읽은 것")]),
        _resp(T(10, 30), "m_pre", out=11, content=[_tool_use("tu1", "Read", file_path="/x/a.md")]),
        _user(T(10, 31), [_tool_result("tu1", "hello\n")]),
        _resp(T(11, 10), "m_s0", out=1, content=[_tool_use("tu2", "Bash", command="ls")]),   # 스트림 첫 줄(출력 1)
        _resp(T(11, 10, 2), "m_s0", out=50, content=[_tool_use("tu2", "Bash", command="ls")]),  # 같은 응답 마지막 줄(출력 50 · 같은 tool_use)
        _user(T(11, 11), [_tool_result("tu2", "boom", is_error=True)]),
        _user(T(13, 5), "<orchestration message> [heartbeat] 워커 생존 신호"),
        _resp(T(13, 6), "m_hb", out=3),
        _user(T(13, 7), "다음으로 간다"),
        _resp(T(14, 59, 59), "m_straddle", out=7),                                            # 첫 줄은 단계 1
        _resp(T(15, 0, 2), "m_straddle", out=70),                                             # 마지막 줄은 단계 3
        _resp(T(15, 1), "m_s3", out=20, content=[_tool_use("tu3", "Read", file_path="/x/a.md"),
                                                  _tool_use("tu4", "Read", file_path="/x/b.md"),
                                                  _tool_use("tg1", "Bash", command="qab gate_batch.py run --worktree /w"),
                                                  _tool_use("tg2", "Bash", command="qab gate_batch.py run --worktree /w"),
                                                  _tool_use("tg3", "Bash", command="qab gate_batch.py run --worktree /w")]),
        _user(T(15, 2), [_tool_result("tu3", "abc"), _tool_result("tu4", [{"type": "text", "text": "ééé"}])]),
        _line("assistant", T(15, 3), message={"id": "m_syn", "model": "<synthetic>", "content": [{"type": "text", "text": "x"}]}),
        _resp(T(19, 0, 1), "m_after_window", out=999),                                        # 창 뒤 — 안 센다
    ])
    sub = os.path.join(pd(orch), ORCH_ID, "subagents")
    for name, meta, lines in (
            ("agent-a1", {"agentType": "regression-test-author", "description": "회귀 테스트 c1"},
             [_resp(T(15, 10), "s_reg1", out=40), _resp(T(15, 20), "s_reg2", out=41)]),
            ("agent-a2", {"agentType": "general-purpose", "description": "캡처 정리"},
             [_resp(T(15, 30), "s_gen_ok", model="claude-sonnet-5-5", effort="medium")]),   # 손일 규칙(Sonnet·medium)
            ("agent-a3", {"description": "손일"}, [_resp(T(15, 40), "s_gen_off", model="claude-opus-5-5", effort="max")]),
            ("agent-a4", {"agentType": "runtime-qa-verifier", "description": "B5 검증 1"},
             [_resp(T(16, 0), "s_ver", out=5, content=[{"type": "text", "text": "You've hit your weekly limit · resets"}])])):
        write(os.path.join(sub, name + ".jsonl"), lines)
        with open(os.path.join(sub, name + ".meta.json"), "w", encoding="utf-8") as fh:
            json.dump(meta, fh)
    # 묶음 워크트리의 워커(표지 있음) · 같은 자리의 손 작업(표지 없음 — 워커로 안 센다) · 매니페스트에 적힌 다른 세션
    write(os.path.join(pd(wt), WORKER_ID + ".jsonl"), [
        _user(T(15, 29), "묶음 : fix/qa-one\n단계 : 3(수정)\n작업 지시"), _resp(T(15, 30), "w_1", out=30)])
    write(os.path.join(pd(wt), "55555555-5555-5555-5555-555555555555.jsonl"), [
        _user(T(15, 31), "손으로 확인"), _resp(T(15, 32), "h_1", out=1)])
    # 매니페스트에 적힌 다른 세션 — 응답이 단계 1 시작 **정각**(13:00:00.000)이다. 창은 [시작, 끝) 이라 단계 1 이다
    write(os.path.join(pd(other), EXTRA_ID + ".jsonl"), [_user(T(12, 59), "검증"), _resp(T(13, 0, 0), "x_1", out=9)])

    # 기록 파일의 수정 시각을 창 끝으로 고정한다 — usage_report.collect 는 수정 시각이 창 시작보다 이르면 안 읽는다.
    #   지금 시각에 기대면 자기검증이 도는 시각에 따라 워커를 못 찾는다
    t_end = parse_ts(ur, "2026-10-17T19:00:00Z").timestamp()
    for dp, _dn, fns in os.walk(root):
        for fn in fns:
            os.utime(os.path.join(dp, fn), (t_end, t_end))
    ledger = os.path.join(sb, "cases.json")
    with open(ledger, "w", encoding="utf-8") as fh:
        json.dump({"schema_version": 1, "cases": [
            {"id": "c1", "status": "closed", "resolution": "fixed", "kind": "defect", "verify": {"rounds": 2}},
            {"id": "c2", "status": "active", "resolution": None, "kind": "change", "verify": {}}]}, fh)
    A, B = "a" * 40, "b" * 40

    def manifest(**over):
        mm = {"schema_version": 1, "run_id": "run_abc", "round_dir": rd, "orch_tree": orch,
              "ledger": {"path": ledger, "sha256_at_start": "0" * 64}, "base": {"ref": "origin/dev", "sha": A},
              "device": {"udid": "SIM-1", "owner_batch": None}, "started_at": "2026-10-17T10:00:00Z",
              "ended_at": "2026-10-17T19:00:00Z",
              "sessions": [{"role": "orchestrator", "session_id": ORCH_ID}, {"role": "verifier", "session_id": EXTRA_ID}],
              "stages": [{"name": "0", "at": "2026-10-17T11:00:00Z"}, {"name": "1", "at": "2026-10-17T13:00:00Z"},
                         {"name": "3", "at": "2026-10-17T15:00:00Z"}],
              "gates": [{"job": 1, "branch": "fix/qa-one", "sha": A, "scope": "full", "status": "red", "at": "2026-10-17T16:00:00Z"},
                        {"job": 2, "branch": "fix/qa-one", "sha": B, "scope": "full", "status": "green", "at": "2026-10-17T17:00:00Z"},
                        {"job": 3, "branch": "fix/qa-one", "sha": B, "scope": "full", "status": "green", "at": "2026-10-17T18:00:00Z"}],
              "batches": [{"order": 1, "branch": "fix/qa-one", "worktree": wt, "case_ids": ["c1", "c2"], "depends_on": [],
                           "files": ["lib/a.dart"]}], "plan": None}
        mm.update(over)
        return mm

    rm = run_manifest()
    m = manifest()
    check("전제: 시험 매니페스트가 run_manifest 형식을 지킨다", rm.manifest_problems(m, rd) == [])
    rep = measure(m, root, ur=ur)
    rep2 = measure(manifest(), root, ur=ur)
    check("결정적이지 않다(같은 입력에 다른 JSON)",
          json.dumps(rep, sort_keys=True, ensure_ascii=False) == json.dumps(rep2, sort_keys=True, ensure_ascii=False))

    # 창 · 응답 수 — 창 앞뒤 · <synthetic> 는 안 센다. 스트림 첫 줄·마지막 줄은 한 응답(출력은 최대값)
    roles = rep["roles"]
    orch_other = roles.get("오케스트레이터: 그 밖", {})
    check("창 밖 응답이나 <synthetic> 를 셌다(오케스트레이터 그 밖 = pre·s0·straddle·s3 넷)", orch_other.get("responses") == 4)
    check("같은 응답 id 의 출력을 최대값으로 안 셌다", orch_other.get("output") == 11 + 50 + 70 + 20)
    check("생존 신호 대기 턴을 못 갈랐다", roles.get("오케스트레이터: 생존 신호 대기", {}).get("responses") == 1
          and rep["units"]["heartbeat_wakes"] == 1)
    check("묶음 워크트리의 표지 있는 워커를 못 찾았다 · 표지 없는 손 작업을 워커로 셌다",
          roles.get("3단계 워커", {}).get("responses") == 1 and not any("h_1" in json.dumps(r) for r in rep["sessions"])
          and sum(1 for r in rep["sessions"] if r["role"] == "3단계 워커") == 1)
    check("매니페스트에 적힌 다른 세션(verifier)을 안 셌다", roles.get("verifier", {}).get("responses") == 1)
    check("하위 에이전트 역할·한도 소진·일반 에이전트 규칙을 usage_report 와 다르게 셌다",
          roles.get("회귀 테스트 작성", {}).get("agents") == 1 and rep["units"]["lost_agents"] == 1
          and rep["units"]["general_agents"] == 2 and rep["units"]["general_agents_off_rule"] == 1)
    check("케이스 수를 qa 단위 지표에 안 넣었다", rep["units"].get("cases") == 2 and rep["units"].get("usd_per_case") is not None)

    # usage_report.report() 와 같은 규칙인가 — 매니페스트의 다른 세션(verifier)을 뺀 회차로 나란히 잰다
    m_b = manifest(sessions=[{"role": "orchestrator", "session_id": ORCH_ID}])
    mine = measure(m_b, root, ur=ur)
    since, until = parse_ts(ur, m_b["started_at"]), parse_ts(ur, m_b["ended_at"])
    rnd = {"id": "run_abc", "kind": "qa", "orca_run": "run_abc", "orchestrator": {"main_repo": orch, "tree": orch},
           "bundles": [{"id": "fix/qa-one", "worktree": wt}], "cases": 2}
    theirs = ur.report(rnd, since, until, root, [os.path.join(pd(orch), ORCH_ID + ".jsonl")])
    keys = ("responses", "output", "input", "cache_read", "cache_write_5m", "cache_write_1h", "agents", "lost")
    check("창 전체 totals 가 usage_report.report() 와 다르다",
          all(mine["totals"][k] == theirs["totals"][k] for k in keys)
          and abs(mine["totals"]["usd"] - theirs["totals"]["usd"]) <= 0.05)
    rk = ("responses", "output", "input", "cache_read", "cache_write_5m", "cache_write_1h", "usd", "agents", "lost",
          "models", "ctx_median", "share")
    check("역할별 숫자가 usage_report.report() 와 다르다",
          set(mine["roles"]) == set(theirs["roles"])
          and all(mine["roles"][r][k] == theirs["roles"][r][k] for r in mine["roles"] for k in rk))
    uk = [k for k in ur.QA_UNIT_KEYS if k in theirs["units"]]

    def same(x, y):          # 환산($)은 합계 반올림 방식(usage_report 판마다 다르다)에 따라 1~2센트 갈릴 수 있다
        return abs(x - y) <= 0.02 if isinstance(x, float) and isinstance(y, float) else x == y
    check("qa 단위 지표가 usage_report.report() 와 다르다",
          all(same(mine["units"].get(k), theirs["units"][k]) for k in uk) and len(uk) >= 10)
    check("기준값 파일과 같은 이름(roles·totals·units·agents_by_role·cost_share_by_kind)이 아니다",
          all(k in mine for k in ("roles", "totals", "units", "agents_by_role", "cost_share_by_kind", "window", "kind")))
    try:
        with open(os.path.join(HERE, "..", "references", "usage-baseline-example.json"), encoding="utf-8") as fh:
            basef = json.load(fh)
    except (OSError, ValueError):
        basef = {}
    check("기준값 파일의 totals·units 키를 다 안 냈다",
          bool(basef) and set(basef.get("totals", {})) <= set(mine["totals"]) and set(basef.get("units", {})) <= set(mine["units"]))
    check("기준값 파일의 역할 칸(응답·생성·캐시·환산·비중·문맥 중앙값)을 다 안 냈다",
          bool(basef) and all(set(next(iter(basef["roles"].values()))) <= set(v) for v in mine["roles"].values()))

    # 단계 — 응답은 첫 줄 시각의 단계로 · 단계 합 = 창 전체 · 첫 단계 전은 따로
    st = {s["name"]: s for s in rep["stages"]}
    names = [s["name"] for s in rep["stages"]]
    check("단계 창이 [첫 단계 전, 0, 1, 3] 이 아니다", names == [BEFORE, "0", "1", "3"])
    check("첫 단계 전 응답을 따로 안 셌다", st[BEFORE]["totals"]["responses"] == 1)
    check("두 단계에 걸친 응답을 첫 줄 단계(1)에 안 넣었다 · 두 번 셌다",
          st["1"]["roles"].get("오케스트레이터: 그 밖", {}).get("responses") == 1
          and st["1"]["roles"].get("오케스트레이터: 그 밖", {}).get("output") == 70
          and st["3"]["roles"].get("오케스트레이터: 그 밖", {}).get("responses") == 1)
    check("단계별 합이 창 전체와 다르다", all(sum(s["totals"][k] for s in rep["stages"]) == rep["totals"][k] for k in TOKEN_KEYS))
    check("단계 시작 정각의 응답을 앞 단계에 넣었다(창은 [시작, 끝))",
          st["1"]["roles"].get("verifier", {}).get("responses") == 1 and "verifier" not in st["0"]["roles"])
    check("단계 벽시계가 창 길이가 아니다", st["0"]["wall_seconds"] == 7200 and st["3"]["wall_seconds"] == 4 * 3600
          and rep["window"]["wall_seconds"] == 9 * 3600)
    check("단계 경고가 났다(못 넣은 응답이 없어야 한다)", not any("단계 창에 못 넣은" in w for w in rep["warnings"]))

    # 도구 · 읽은 파일 — tool_use id 로 한 번 · 결과 바이트 · 오류 · Read 의 파일 수
    act = rep["activity"]
    check("도구 호출 수가 이름별로 안 맞다", act["tool_calls_by_name"] == {"Bash": 4, "Read": 3} and act["tool_calls"] == 7)
    check("도구 오류를 못 셌다", act["tool_errors_by_name"] == {"Bash": 1})
    check("읽은 파일 수·바이트가 안 맞다(Read 3회 · 2개 파일 · 6+3+6 B)",
          act["files_read"]["calls"] == 3 and act["files_read"]["distinct"] == 2 and act["files_read"].get("result_bytes") == 15)
    check("Read 바이트를 파일 크기처럼 «bytes» 로 냈다(문맥에 들어온 결과 바이트 — result_bytes 여야 한다)",
          "bytes" not in act["files_read"] and all("bytes" not in s_["files_read"] for s_ in rep["stages"]))
    check("도구 호출을 단계별로 못 갈랐다",
          st[BEFORE]["tool_calls_by_name"] == {"Read": 1} and st["0"]["tool_calls_by_name"] == {"Bash": 1}
          and st["3"]["tool_calls_by_name"] == {"Bash": 3, "Read": 2})
    check("역할별 도구 호출을 못 냈다", rep["activity_by_role"].get("오케스트레이터", {}).get("tool_calls") == 7)
    # ci_reruns — 오케스트레이터 기록의 gate_batch.py run 호출 수와 매니페스트 게이트 행 수를 대조한다(M4)
    check("게이트 호출 수(오케스트레이터 기록)를 못 셌다", rep["gates"].get("orchestrator_run_calls") == 3)
    check("호출 수와 게이트 행이 같은데 ci_reruns 를 measured 로 안 냈다",
          {c["metric"]: c["status"] for c in rep["metrics_catalog"]}.get("ci_reruns") == "measured")
    short = measure(manifest(gates=manifest()["gates"][:2]), root, ur=ur)
    cat_s = {c["metric"]: c for c in short["metrics_catalog"]}
    check("게이트 행(2)이 호출 수(3)보다 적은데 ci_reruns 를 measured 로 냈다(partial + 경고여야 한다)",
          cat_s["ci_reruns"]["status"] == "partial" and "3" in cat_s["ci_reruns"].get("reason", "")
          and any("gate_batch.py run" in w and "3" in w and "2" in w for w in short["warnings"]))

    # 게이트 · 케이스
    gm = rep["gates"]
    check("게이트 실행·재실행을 못 셌다(3회 · 같은 sha 1 · 수정 뒤 1)",
          gm["runs"] == 3 and gm["reruns_same_sha"] == 1 and gm["reruns_after_change"] == 1
          and gm["by_status"] == {"green": 2, "red": 1})
    cs = rep["cases"]
    check("케이스 결과를 원장에서 못 읽었다",
          cs["available"] and cs["count"] == 2 and cs["by_status"] == {"active": 1, "closed": 1}
          and [o["resolution"] for o in cs["outcomes"]] == ["fixed", None] and cs["outcomes"][0]["verify_rounds"] == 2)

    # 지표 — 빠짐없이 한 번씩 · measured 는 그 자리에 값이 있다 · unavailable 은 이유가 있다
    cat = rep["metrics_catalog"]
    check("P1-8 지표가 빠지거나 겹쳤다(커버리지)", sorted(c["metric"] for c in cat) == sorted(P18_METRICS))
    check("unavailable 에 이유가 없다", all(c.get("reason") for c in cat if c["status"] == "unavailable"))
    st_of = {c["metric"]: c["status"] for c in cat}
    check("dispatch_id·retries 를 지어냈다(셀 수 없는 값)", st_of.get("dispatch_id") == "unavailable" and st_of.get("retries") == "unavailable")
    check("잴 수 있는 지표를 unavailable 로 냈거나 덜 센 것을 measured 로 냈다",
          all(st_of.get(k) == "measured" for k in ("run_id", "stage", "role", "model", "effort", "tokens_in_out",
                                               "cache_read_write", "tool_calls", "wall_clock", "ci_reruns",
                                               "final_result"))
          and st_of.get("files_read") == "partial" and st_of.get("defects") == "partial")
    cat_d = {c["metric"]: c for c in cat}
    check("files_read 가 «Read 결과로 문맥에 들어온 바이트» 라고 밝히지 않았다",
          "result_bytes" in cat_d["files_read"].get("key", "") and "문맥" in cat_d["files_read"].get("reason", ""))
    check("defects 가 결함 수가 아니라 케이스 수라고 밝히지 않았다", "케이스 수" in cat_d["defects"].get("reason", ""))
    check("partial 에 이유가 없다", all(c.get("reason") for c in cat if c["status"] == "partial"))
    check("빠진 세션이 없는데 합계를 partial 로 냈다", rep.get("partial") == {})
    check("셀 수 없는 값을 숫자로 채웠다(retries·dispatch 키가 결과에 있다)",
          "retries" not in rep and "dispatch_id" not in rep and "retries" not in rep["units"])

    # 빈 자리 — 단계·게이트·Run·케이스가 없으면 unavailable · 세션 기록이 없으면 경고 · 열린 회차는 경고
    bare = measure(manifest(run_id=None, stages=[], gates=[], batches=[],
                            sessions=[{"role": "orchestrator", "session_id": ORCH_ID},
                                      {"role": "verifier", "session_id": MISS_ID}]), root, ur=ur)
    st_b = {c["metric"]: c["status"] for c in bare["metrics_catalog"]}
    check("빈 매니페스트의 run_id·stage·defects·final_result 를 measured 로 냈다",
          all(st_b.get(k) == "unavailable" for k in ("run_id", "stage", "defects", "final_result")))
    check("게이트 행이 없는데 기록에서 센 호출 수를 버렸거나 ci_reruns 를 measured 로 냈다(partial 이어야 한다)",
          st_b.get("ci_reruns") == "partial" and bare["gates"].get("orchestrator_run_calls") == 3)
    check("단계 기록이 없을 때 창 하나(_no_stages)로 안 셌다", [s["name"] for s in bare["stages"]] == [NO_STAGES])
    check("기록이 없는 매니페스트 세션을 조용히 넘겼다", any(MISS_ID in w for w in bare["warnings"]))
    # M3 — 묶음이 없거나 워크트리를 모르는 묶음이 있으면 그 워커 몫이 빠진다. 경고에 이름을 올리고 합계를 partial 로
    check("묶음이 없는데 워커 몫이 빠졌다는 경고가 없다", any("묶음" in w and "워커" in w for w in bare["warnings"]))
    check("묶음이 없는데 totals·units(usd_per_case) 를 partial 로 안 밝혔다",
          "totals" in (bare.get("partial") or {}) and "units" in (bare.get("partial") or {}))
    check("묶음이 없는데 토큰 지표를 measured 로 냈다",
          st_b.get("tokens_in_out") == "partial" and st_b.get("cache_read_write") == "partial")
    nob = measure(manifest(batches=[]), root, ur=ur)       # 묶음만 비고 세션은 다 있다 — 이 빈자리 하나로 partial 이어야 한다
    check("묶음만 빈 매니페스트에서 합계를 partial 로 안 밝혔다(사유에 «묶음» 이 있어야 한다)",
          any("묶음" in r for r in (nob.get("partial") or {}).get("totals", []))
          and {c["metric"]: c["status"] for c in nob["metrics_catalog"]}.get("tokens_in_out") == "partial")
    holed = measure(manifest(batches=manifest()["batches"] + [
        {"order": 2, "branch": "fix/qa-two", "worktree": None, "case_ids": ["c2"], "depends_on": [], "files": []}]), root, ur=ur)
    check("워크트리를 모르는 묶음(fix/qa-two)의 이름을 경고에 안 올렸다", any("fix/qa-two" in w for w in holed["warnings"]))
    check("워크트리를 모르는 묶음이 있는데 합계를 partial 로 안 밝혔다",
          any("fix/qa-two" in r for r in (holed.get("partial") or {}).get("totals", []))
          and {c["metric"]: c["status"] for c in holed["metrics_catalog"]}.get("tokens_in_out") == "partial")
    opened = measure(manifest(ended_at=None), root, until_override="2026-10-17T19:00:00Z", ur=ur)
    check("--until 로 연 회차를 그 시각까지 세지 않았다",
          opened["totals"]["responses"] == rep["totals"]["responses"] and opened["window"]["open"] is False)
    live = measure(manifest(ended_at=None), root, ur=ur)
    check("닫히지 않은 회차를 경고 없이 셌다", live["window"]["open"] is True and any("닫히지" in w for w in live["warnings"]))
    no_orch = measure(manifest(sessions=[]), root, ur=ur)
    check("오케스트레이터 세션이 없을 때 어디서 찾았는지 안 밝혔다",
          no_orch["orchestrator_source"] == "usage_report_heuristic" and any("오케스트레이터 세션이 없다" in w for w in no_orch["warnings"]))
    cat_n = {c["metric"]: c for c in no_orch["metrics_catalog"]}
    check("오케스트레이터 기록을 하나도 못 찾았는데 합계·ci_reruns 를 partial 로 안 밝혔다",
          "totals" in (no_orch.get("partial") or {}) and cat_n["ci_reruns"]["status"] == "partial"
          and no_orch["gates"].get("orchestrator_run_calls") is None)

    # 이어서 연 지휘 세션 — 매니페스트에는 옛 id 만 있다. forkedFrom 으로 따라가 더하고, 복사해 온 응답·도구는 한 번만 센다.
    #   이은 것을 또 이은 기록까지 따라가고, 남의 세션에서 이어 연 기록은 더하지 않는다
    root2 = os.path.join(sb, "projects-fork")
    shutil.copytree(root, root2)
    FORK_ID, FORK2_ID, STRAY_ID = ("77777777-7777-7777-7777-777777777777", "23232323-2323-2323-2323-232323232323",
                                   "99999999-9999-9999-9999-999999999999")
    ff = lambda sid: {"sessionId": sid, "messageUuid": "u0"}   # noqa: E731
    odir = pd(orch).replace(root, root2, 1)
    write(os.path.join(odir, FORK_ID + ".jsonl"), [
        _line("system", T(9, 0), subtype="compact_boundary", forkedFrom=ff(ORCH_ID)),
        _line("assistant", T(11, 10, 2), forkedFrom=ff(ORCH_ID),        # 복사해 온 응답·도구 — 다시 세면 안 된다
              message={"id": "m_s0", "model": "claude-opus-5-5", "usage": {"output_tokens": 50},
                       "content": [_tool_use("tu2", "Bash", command="ls")]}),
        _resp(T(16, 0), "f_1", out=5, content=[_tool_use("tg4", "Bash", command="qab gate_batch.py run --worktree /w")])])
    write(os.path.join(odir, FORK2_ID + ".jsonl"), [
        _line("system", T(9, 0), subtype="compact_boundary", forkedFrom=ff(FORK_ID)), _resp(T(17, 0), "f_2", out=6)])
    write(os.path.join(odir, STRAY_ID + ".jsonl"), [
        _line("system", T(9, 0), subtype="compact_boundary", forkedFrom=ff(MISS_ID)), _resp(T(17, 30), "x_stray", out=7)])
    for dp, _dn, fns in os.walk(root2):
        for fn in fns:
            os.utime(os.path.join(dp, fn), (t_end, t_end))
    fk = measure(manifest(), root2, ur=ur)
    fo = fk["roles"].get("오케스트레이터: 그 밖", {})
    check("이어서 연 지휘 세션(이은 것을 또 이은 것까지)을 오케스트레이터로 안 셌다",
          fo.get("responses") == 4 + 2 and fo.get("output") == 11 + 50 + 70 + 20 + 5 + 6)
    check("남의 세션에서 이어 연 기록을 오케스트레이터로 셌다",
          not any(STRAY_ID in r["path"] for r in fk["sessions"]) and not any("x_stray" in json.dumps(r) for r in fk["sessions"]))
    check("이어서 연 기록을 어디서 찾았는지(continued·경고) 안 밝혔다",
          sorted(r["role"] + ":" + r.get("source", "") for r in fk["sessions"] if FORK_ID in r["path"] or FORK2_ID in r["path"])
          == ["오케스트레이터:continued", "오케스트레이터:continued"]
          and sum(1 for w in fk["warnings"] if "이어서 연 기록" in w) == 2)
    check("복사해 온 도구 호출을 두 번 셌다 · 이어서 연 세션의 게이트 호출을 안 셌다",
          fk["activity"]["tool_calls_by_name"].get("Bash") == 5 and fk["gates"].get("orchestrator_run_calls") == 4)

    # CLI — 매니페스트를 못 읽으면 1 · --json 은 JSON · 사람이 읽는 꼴에 표가 있다
    with open(os.path.join(rd, "run-manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(m, fh)
    import io
    import contextlib as _cl
    buf = io.StringIO()
    with _cl.redirect_stdout(buf):
        rc = main(["--round-dir", rd, "--json", "--projects-root", root])
    try:
        cli = json.loads(buf.getvalue())
    except ValueError:
        cli = None
    check("--json 이 JSON 이 아니거나 measure 와 다르다", rc == 0 and cli is not None and cli["totals"] == rep["totals"])
    buf = io.StringIO()
    with _cl.redirect_stdout(buf):
        rc = main(["--round-dir", rd, "--projects-root", root,
                   "--baseline", os.path.join(HERE, "..", "references", "usage-baseline-example.json")])
    txt = buf.getvalue()
    check("사람이 읽는 꼴에 역할·단계·P1-8 표가 없다",
          rc == 0 and "| 역할 |" in txt and "| 단계 |" in txt and "| P1-8 지표 |" in txt and "| 단위 지표 | 값 | 기준 |" in txt)
    with open(os.path.join(rd, "run-manifest.json"), "w", encoding="utf-8") as fh:
        fh.write("{깨진")
    err = io.StringIO()
    with _cl.redirect_stderr(err), _cl.redirect_stdout(io.StringIO()):
        rc = main(["--round-dir", rd, "--projects-root", root])
    check("깨진 매니페스트에 1 을 안 냈다", rc == 1 and "run_metrics" in err.getvalue())


if __name__ == "__main__":
    sys.exit(main())
