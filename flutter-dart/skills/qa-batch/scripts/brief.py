#!/usr/bin/env python3
"""brief — 게이트 결과를 600자 이하 한 줄로 줄이는 공통 형식과, remote_ci.sh 출력을 줄이는 길.

왜 만들었나(2026-11-05, 오케스트레이터 토큰 절감 plan-4 대책 B). 오케스트레이터는 게이트 로그 전문을
문맥에 싣고, 그 문맥을 이후 모든 호출에서 다시 읽는다. 판정에 필요한 것은 «초록인가 빨강인가, 무엇이 깨졌나, 종료코드,
원본이 어디 있나» 뿐이다. 그래서 같은 형식 한 줄을 여러 도구가 낸다.

  요약 <판정> <대상> 종료코드=<n> [실패=<이름, …>] [<키>=<값> …] 로그=<원본 경로>

규칙(코드가 지킨다 — `--selftest`):
  · 판정이 초록이 아니면 실패 이름이 들어간다. 이름을 모르면 «이름 없음» 이라고 적는다(빈 칸으로 두지 않는다).
  · 종료코드와 원본 로그 경로는 언제나 들어간다. 모르면 `?` / `(없음)` 이다.
  · 한도(기본 600자)를 넘으면 실패 이름을 뒤에서부터 덜어 내고 «잘림(…)» 을 적는다. 몰래 자르지 않는다.
  · «다음» 명령은 `다음=` 키가 아니라 줄 맨 끝 ` 다음: <명령>` 에 공백·글자 그대로 싣는다(복사해 바로 칠 수 있어야 한다).
    너무 길면 자르되 «잘림(다음 안내 길이)» 를 적는다.
  · 초록 요약이 원문보다 길면 원문을 그대로 낸다(`pick`). 초록이 아닌 요약은 원문에 없는 실패 이름·종료코드를 담으므로 늘 요약이다.
  · 판정 낱말은 초록·빨강·주의·알수없음 넷이다. 초록은 «종료코드 0 이고 실패 이름이 없다» 일 때만 쓴다 — 호출하는 쪽이
    초록이라 해도 종료코드가 0 이 아니거나 실패 이름이 있으면 빨강으로 바꾼다(요약이 빨강을 초록으로 보이게 하지 않는다).

사용:
    brief.py ci --log <remote_ci.sh 출력 파일> [--rc <종료코드>] [--limit 600]
        # scripts/remote_ci.sh > build/ci.log 2>&1; rc=$?  뒤에 부른다. 로그 안 rcm 결과 JSON·::rcm::fail:: 표지로 정한다.
    brief.py --selftest

  exit(ci): 0 초록 · 1 그 밖(빨강·주의·알수없음) · 2 사용법. 줄은 stdout 이다.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
LIMIT = 600
NAME_MAX = 90              # 실패 이름 하나의 상한
GREEN, RED, WARN, UNKNOWN = "초록", "빨강", "주의", "알수없음"
VERDICTS = (GREEN, RED, WARN, UNKNOWN)
NO_NAME = "이름 없음(로그에서 확인)"
NO_LOG = "(없음)"
_WS = re.compile(r"\s+")


def _one(s, n):
    s = _WS.sub(" ", str(s)).strip()
    return s if len(s) <= n else s[:n - 1] + "…"


def _kv(extra):
    out = []
    for k, v in (extra or {}).items():
        if v is None or v == "":
            continue
        out.append(f"{k}={_one(v, 60).replace(' ', '_')}")
    return out


NEXT_MAX = 260             # «다음:» 명령 하나의 상한 — 넘으면 자르고 잘렸다고 적는다


def pick(line, original):
    """초록 요약이 원문보다 길면 원문을 그대로 낸다. 초록이 아닌 요약은 원문에 없는 이름·종료코드를 담으므로 늘 요약이다."""
    o = (original or "").strip()
    if line.startswith("요약 " + GREEN) and o and len(o) < len(line):
        return o
    return line


def brief(verdict, subject, rc, failed=None, log=None, extra=None, limit=LIMIT, nxt=None):
    """한 줄 요약. 초록 조건이 안 맞으면 빨강으로 낸다. 한도 안에서 실패 이름을 덜어 내고 잘렸다고 적는다.

    nxt = «다음에 칠 명령(또는 안내)». 줄 맨 끝 ` 다음: <nxt>` 에 공백·글자 그대로 싣는다(NEXT_MAX 를 넘으면 자르고 적는다)."""
    nxt_txt = _WS.sub(" ", str(nxt)).strip() if nxt else ""
    nxt_cut = len(nxt_txt) > NEXT_MAX
    if nxt_cut:
        nxt_txt = nxt_txt[:NEXT_MAX - 1] + "…"
    nxt_tail = f" 다음: {nxt_txt}" if nxt_txt else ""
    limit = max(200, limit - len(nxt_tail))      # 본문은 «다음» 자리를 뺀 한도 안에 둔다
    names = [_one(x, NAME_MAX) for x in (failed or []) if str(x).strip()]
    rc_txt = "?" if rc is None else str(rc)
    verdict = verdict if verdict in VERDICTS else UNKNOWN
    if verdict == GREEN and (rc != 0 or names):
        verdict = RED                       # 초록이라 해도 종료코드·실패 이름이 말이 다르면 빨강이다
    if verdict != GREEN and not names:
        names = [NO_NAME]                   # 초록이 아니면 이름 칸이 반드시 있다
    log_txt = log or NO_LOG
    head = f"요약 {verdict} {_one(subject, 80)} 종료코드={rc_txt}"
    cuts = []
    if len(head) + len(" 로그=") + len(log_txt) > limit - 120:      # 경로가 너무 길면 앞부분을 덜어 낸다(끝이 파일 이름이다)
        keep = max(20, limit - 120 - len(head) - len(" 로그=…"))
        log_txt = "…" + log_txt[-keep:]
        cuts.append("로그 경로 앞부분")
    tail = f" 로그={log_txt}"
    room = limit - len(head) - len(tail)
    reserve = 70                             # 잘림 표지가 들어갈 자리
    fail_txt = ""
    if names:
        budget = max(20, room - len(" 실패=") - reserve)
        pieces, used = [], 0
        for n in names:
            add = len(n) + (2 if pieces else 0)
            if pieces and used + add > budget:
                break
            pieces.append(n)
            used += add
        if len(pieces[0]) > budget:
            pieces[0] = _one(pieces[0], budget)
            cuts.append("실패 이름 길이")
        if len(pieces) < len(names):
            cuts.insert(0, f"실패 {len(names)}건 중 {len(pieces)}건만 · 나머지는 로그")
        fail_txt = " 실패=" + ", ".join(pieces)
    if nxt_cut:
        cuts.append("다음 안내 길이")
    spare = room - len(fail_txt) - (len(cuts) and 70)
    kept, dropped = "", 0
    for n in _kv(extra):                     # 보조 값은 실패 이름보다 뒤 — 자리가 없으면 먼저 버린다
        if spare >= len(n) + 1:
            kept += " " + n
            spare -= len(n) + 1
        else:
            dropped += 1
    if dropped:
        cuts.append(f"보조 값 {dropped}개 생략")
    cut_txt = f" 잘림({' · '.join(cuts)})" if cuts else ""
    line = head + fail_txt + kept + cut_txt + tail
    if len(line) > limit:                    # 마지막 안전망 — 이름 칸을 더 줄이고 그렇다고 적는다
        over = len(line) - limit
        fail_txt = _one(fail_txt, max(30, len(fail_txt) - over - 1))
        cut_txt = cut_txt or " 잘림(요약 한도)"
        line = head + fail_txt + kept + cut_txt + tail
    return line + nxt_tail


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules.setdefault(name, mod)
    spec.loader.exec_module(mod)
    return mod


def _all_result_jsons(text):
    """로그 안의 rcm 결과 JSON 줄 전부(앞에서 뒤로). 마지막 하나만 보면 앞선 실패를 초록 뒤에 숨긴다."""
    out = []
    for line in str(text).splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict) and (d.get("job_id") or d.get("id")) and "state" in d:
                out.append(d)
    return out


def ci_brief(text, rc, log, limit=LIMIT):
    """remote_ci.sh 출력 전문(text)과 종료코드 → (줄, 초록인가). gate_batch.py 의 판정 함수를 그대로 쓴다.

    초록은 «종료코드 0 · 결과 JSON 의 상태가 성공 · 실패 이름이 하나도 없음 · 앞선 결과 JSON 도 성공» 일 때만이다.
    실패 이름은 상태와 무관하게 늘 모은다(상태가 succeeded 여도 failures[] 가 있으면 초록이 아니다)."""
    gb = _load("gate_batch")
    raw = text.encode("utf-8", "replace")
    rj = gb.last_result_json(raw)
    status, ftype = gb.classify(rc if isinstance(rc, int) else -1, rj, bool(rj), False)
    names, _src = gb.failed_checks_of(rj, text)
    job = gb.result_job(rj)
    sha = gb.result_sha(rj)
    if status == "green" and rc == 0:
        verdict = GREEN
    elif status == "red" and rc not in (None, 0):
        verdict = RED
    elif status in ("infra", "cancelled", "timeout", "stale", "submit_error"):
        verdict = WARN
    else:
        verdict = UNKNOWN if status == "unknown" else RED
    if rc not in (None, 0) and status == "green":
        verdict = RED                      # 결과 JSON 은 성공인데 종료코드가 아니라면 믿지 않는다
    if names and verdict in (GREEN, UNKNOWN):
        verdict = RED                      # 성공이라는 상태값이 실패 이름을 지우지 못한다
        ftype = ftype or "succeeded_with_failures"
    earlier = []
    allj = _all_result_jsons(text)
    for d in allj[:-1] if allj else []:
        fl = [f.get("name") for f in (d.get("failures") or []) if isinstance(f, dict) and f.get("name")]
        if d.get("state") != "succeeded" or fl or d.get("failed_step"):
            earlier.append(f"앞선 잡#{d.get('job_id') or d.get('id')} {d.get('state')}" + (f"({', '.join(fl[:3])})" if fl else ""))
    if earlier and verdict == GREEN:
        verdict = WARN                     # 앞서 실패한 결과가 같은 로그에 있으면 마지막만 보고 초록이라 하지 않는다
        names = names + earlier
        ftype = ftype or "earlier_result_failed"
    partial = gb.test_list_partial(text) and status == "red"
    line = brief(verdict, f"게이트 잡#{job or '?'}" + ("(부분목록-첫 실패에서 멈춤)" if partial else ""), rc, names, log,
                 {"상태": status, "유형": ftype, "sha": (sha or "")[:9]}, limit)
    return line, verdict == GREEN


def cmd_ci(a):
    try:
        with open(a.log, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError as exc:
        print(brief(UNKNOWN, "게이트", a.rc, [f"로그를 못 읽었다: {exc}"], os.path.abspath(a.log), None, a.limit))
        return 1
    line, ok = ci_brief(text, a.rc, os.path.abspath(a.log), a.limit)
    print(line)
    return 0 if ok else 1


# ---------------------------------------------------------------- 자기검증
def selftest():
    fails, ran = [], [0]

    def check(name, cond):
        ran[0] += 1
        if not cond:
            fails.append(name)
            print(f"   ✗ {name}")

    LOG = "/w/repo-b0/build/gate.log"
    # ── 형식
    g = brief(GREEN, "B0", 0, [], LOG)
    check("초록은 판정·종료코드·로그 경로를 담는다", g.startswith("요약 초록 B0 종료코드=0") and g.endswith(f"로그={LOG}"))
    check("초록 줄에는 실패 칸이 없다", "실패=" not in g)
    r = brief(RED, "B0", 1, ["test/a_test.dart: 합계 계산", "test/b_test.dart"], LOG)
    check("빨강은 실패 이름 둘 다 담는다", "test/a_test.dart: 합계 계산" in r and "test/b_test.dart" in r)
    check("빨강은 종료코드·로그를 담는다", "종료코드=1" in r and r.endswith(f"로그={LOG}"))
    check("한 줄이다", "\n" not in r and "\n" not in g)
    # ── 빨강을 초록으로 보이게 하지 않는다(정상 초록 / 결함을 넣으면 빨강)
    check("초록이라 했어도 종료코드가 0 이 아니면 빨강", brief(GREEN, "B0", 1, [], LOG).startswith("요약 빨강"))
    check("초록이라 했어도 종료코드를 모르면 빨강", brief(GREEN, "B0", None, [], LOG).startswith("요약 빨강"))
    check("초록이라 했어도 실패 이름이 있으면 빨강", brief(GREEN, "B0", 0, ["x_test"], LOG).startswith("요약 빨강"))
    check("빨강인데 이름을 모르면 «이름 없음» 을 적는다(빈 칸 금지)", NO_NAME in brief(RED, "B0", 1, [], LOG))
    check("모르는 판정 낱말은 알수없음으로 낸다", brief("great", "B0", 0, [], LOG).startswith("요약 알수없음"))
    check("종료코드를 모르면 ? 로 적는다", "종료코드=?" in brief(UNKNOWN, "B0", None, [], LOG))
    check("로그 경로를 모르면 (없음) 으로 적는다", brief(RED, "B0", 1, ["x"], None).endswith("로그=(없음)"))
    # ── 한도·잘림
    many = [f"test/feature/f{i}/f{i}_test.dart: 시험 이름이 꽤 길다 {i}" for i in range(60)]
    t = brief(RED, "B0", 1, many, LOG)
    check("한도 600자를 넘지 않는다", len(t) <= LIMIT)
    check("잘리면 잘렸다고 적는다(건수 포함)", "잘림(실패 60건 중" in t)
    check("잘려도 첫 실패 이름·종료코드·로그 경로는 남는다", many[0] in t and "종료코드=1" in t and t.endswith(f"로그={LOG}"))
    check("잘리지 않으면 잘림 표지가 없다", "잘림" not in r)
    check("한도 인자를 줄 수 있다", len(brief(RED, "B0", 1, many, LOG, limit=300)) <= 300)
    long_path = "/w/" + "d" * 700 + "/gate.log"
    lp = brief(RED, "B0", 1, ["x"], long_path)
    check("경로가 한도를 넘어도 한도를 지키고 잘렸다고 적는다", len(lp) <= LIMIT and "잘림" in lp and lp.endswith("gate.log"))
    one_long = brief(RED, "B0", 1, ["가" * 400], LOG)
    check("이름 하나가 길면 그 이름만 자르고 줄은 한도 안이다", len(one_long) <= LIMIT and "종료코드=1" in one_long)
    check("줄바꿈이 든 이름도 한 줄이다", "\n" not in brief(RED, "B0", 1, ["a\nb"], LOG))
    check("보조 값이 넘치면 먼저 버리고 그렇다고 적는다",
          "생략" in brief(RED, "B0", 1, many, LOG, {"a": "x" * 50, "b": "y" * 50, "c": "z" * 50}))

    # ── remote_ci.sh 출력 줄이기 — 실제 gate_batch 판정 함수를 거친다
    sha = "a" * 40

    def out(state, ec, fail=(), job=901, partial=False):
        lines = ["rcm: step 1 ok"]
        for n in fail:
            lines.append(f"::rcm::fail::{n}")
        if partial:
            lines.append("::local_ci::test::partial")
        rj = {"job_id": job, "state": state, "exit_code": ec, "source": {"sha": sha},
              "failed_step": fail[0] if fail else None, "failures": [{"name": n} for n in fail]}
        lines.append(json.dumps(rj, ensure_ascii=False))
        return "\n".join(lines) + "\n"

    ok_line, ok = ci_brief(out("succeeded", 0), 0, LOG)
    check("[ci] 정상 초록 — 초록·잡 번호·로그", ok and ok_line.startswith("요약 초록 게이트 잡#901") and LOG in ok_line)
    # 동치 입력: 결과 JSON 앞뒤에 다른 줄이 끼고 진행 줄이 섞여도 같은 판정
    noisy = "#901 running · 3m\n" + out("succeeded", 0) + "━━━ [remote_ci] 게이트 통과\n"
    nl, nok = ci_brief(noisy, 0, LOG)
    check("[ci] 동치 입력(진행 줄·꼬리 문구가 섞임)도 초록", nok and nl.startswith("요약 초록"))
    bad_line, bad = ci_brief(out("failed", 1, ["test: 합계 계산이 틀리다", "analyze"]), 1, LOG)
    check("[ci] 실패 입력은 빨강이고 실패 이름이 든다", (not bad) and bad_line.startswith("요약 빨강") and "test: 합계 계산이 틀리다" in bad_line
          and "analyze" in bad_line)
    check("[ci]   종료코드와 원본 로그 경로가 든다", "종료코드=1" in bad_line and bad_line.endswith(f"로그={LOG}"))
    check("[ci]   600자 이하다", len(bad_line) <= LIMIT)
    big_line, _b = ci_brief(out("failed", 1, [f"test/f{i}_test.dart" for i in range(80)], partial=True), 1, LOG)
    check("[ci] 실패가 많으면 잘림을 적고 한도를 지킨다", len(big_line) <= LIMIT and "잘림" in big_line and "부분" in big_line)
    # 대상을 지우면(결과 JSON 이 없으면) 초록이 될 수 없다
    nj_line, nj = ci_brief("rcm: 아무것도 없음\n", 0, LOG)
    check("[ci] 검사 대상(결과 JSON)이 없으면 종료코드 0 이어도 초록이 아니다", (not nj) and not nj_line.startswith("요약 초록"))
    emp_line, emp = ci_brief("", 1, LOG)
    check("[ci] 빈 출력 + 종료코드 1 은 초록이 아니다", (not emp) and "종료코드=1" in emp_line)
    # 결과 JSON 은 성공인데 종료코드가 1 이면 믿지 않는다
    mm_line, mm = ci_brief(out("succeeded", 0), 1, LOG)
    check("[ci] 결과 JSON 과 종료코드가 다르면 초록이 아니다", (not mm) and not mm_line.startswith("요약 초록"))
    inf_line, inf = ci_brief(out("failed", 5), 5, LOG)
    check("[ci] 환경 종료코드(5)는 빨강이 아니라 주의다", (not inf) and inf_line.startswith("요약 주의"))

    # ── F2(a) 실패 이름이 있으면 어떤 상태값이든 초록이 아니다
    sf_line, sf_ok = ci_brief(out("succeeded", 0, ["x_test"]), 0, LOG)
    check("[F2a] ★ 상태가 succeeded 여도 failures[] 에 이름이 있으면 초록이 아니고 빨강이다", (not sf_ok) and sf_line.startswith("요약 빨강"))
    check("[F2a]   그 실패 이름과 종료코드·로그 경로가 줄에 든다", "x_test" in sf_line and "종료코드=0" in sf_line and sf_line.endswith(f"로그={LOG}"))
    mk_line, mk_ok = ci_brief("::rcm::fail::y_test\n" + out("succeeded", 0), 0, LOG)
    check("[F2a] ★ 성공 JSON 이어도 로그에 ::rcm::fail:: 표지가 있으면 초록이 아니다", (not mk_ok) and "y_test" in mk_line)
    two = out("failed", 1, ["old_test"], job=1) + out("succeeded", 0, job=2)
    tw_line, tw_ok = ci_brief(two, 0, LOG)
    check("[F2a] ★ 같은 로그에 앞선 실패 결과가 있으면 마지막이 성공이어도 초록이 아니다(주의)",
          (not tw_ok) and tw_line.startswith(("요약 주의", "요약 빨강")) and "old_test" in tw_line)
    only_json = "".join(json.dumps({"job_id": j, "state": st_, "exit_code": ec_, "source": {"sha": sha}, "failed_step": None,
                                    "failures": []}) + "\n" for j, st_, ec_ in ((1, "cancelled", None), (2, "succeeded", 0)))
    oj_line, oj_ok = ci_brief(only_json, 0, LOG)
    check("[F2a] ★ 마커 없이 앞선 결과 JSON 만 실패(취소)여도 마지막이 성공이라고 초록이 되지 않는다(주의)",
          (not oj_ok) and oj_line.startswith("요약 주의") and "앞선 잡#1" in oj_line)
    two_ok = out("succeeded", 0, job=1) + out("succeeded", 0, job=2)
    check("[F2a]   앞선 결과도 성공이면 초록이다(양성 대조)", ci_brief(two_ok, 0, LOG)[1])
    gbm = _load("gate_batch")
    check("[F2a] gate_batch.classify: succeeded + failures[] 는 green 이 아니다",
          gbm.classify(0, {"job_id": 1, "state": "succeeded", "exit_code": 0, "failures": [{"name": "a"}]}, True, False)[0] != "green"
          and gbm.classify(0, {"job_id": 1, "state": "succeeded", "exit_code": 0, "failures": []}, True, False)[0] == "green")
    # ── F2(b) 초록 요약이 원문보다 길면 원문을 그대로 낸다
    g_ = brief(GREEN, "B0", 0, [], LOG)
    check("[F2b] pick: 초록 요약이 원문보다 길면 원문이다", pick(g_, "짧다") == "짧다")
    check("[F2b] pick: 초록 요약이 원문보다 짧으면 요약이다", pick(g_, "가" * 500) == g_)
    check("[F2b] pick: ★ 빨강은 원문이 더 짧아도 요약이다(실패 이름·종료코드가 원문에 없다)",
          pick(brief(RED, "B0", 1, ["x"], LOG), "x").startswith("요약 빨강"))
    check("[F2b] pick: 원문이 비면 요약이다", pick(g_, "") == g_ and pick(g_, None) == g_)
    # ── F2(d) «다음» 명령은 잘리거나 바뀌지 않고 그대로 칠 수 있다
    cmd = "qab orca_batch.py release --run run_465b4e6e9e50 --dispatch ctx_8e28abf5ebbd --accept-incomplete --why '사유 한 줄'"
    nx = brief(GREEN, "collect ctx_8e28abf5ebbd", 0, [], LOG, {"단계": "diagnose"}, nxt=cmd)
    check("[F2d] ★ «다음» 명령이 줄 끝에 공백·따옴표 그대로 실린다(60자 절단·밑줄 치환 없음)",
          nx.endswith(" 다음: " + cmd) and "_" not in nx.split(" 로그=")[0].replace("collect_", "") .replace("ctx_8e28abf5ebbd", ""))
    check("[F2d]   «다음» 이 있어도 600자 이하다", len(nx) <= LIMIT)
    nx_red = brief(RED, "B0", 1, many, LOG, {"a": "x" * 50}, nxt=cmd)
    check("[F2d]   실패 이름이 많아도 «다음» 은 온전하고 줄은 한도 안이다", nx_red.endswith(" 다음: " + cmd) and len(nx_red) <= LIMIT)
    long_cmd = "qab " + "x" * 400
    nx_long = brief(GREEN, "B0", 0, [], LOG, nxt=long_cmd)
    check("[F2d]   너무 긴 «다음» 은 자르고 «잘림(다음 안내 길이)» 를 적는다", "잘림(다음 안내 길이)" in nx_long and len(nx_long) <= LIMIT)
    check("[F2d]   «다음» 이 없으면 « 다음:» 도 없다", " 다음:" not in brief(GREEN, "B0", 0, [], LOG))

    # CLI — 파일에서 읽고, 종료코드가 판정을 따른다
    with tempfile.TemporaryDirectory() as d:
        lp_ = os.path.join(d, "ci.log")
        with open(lp_, "w", encoding="utf-8") as fh:
            fh.write(out("failed", 1, ["test: 깨짐"]))
        import subprocess
        p = subprocess.run([sys.executable, os.path.abspath(__file__), "ci", "--log", lp_, "--rc", "1"],
                           capture_output=True, text=True, timeout=60)
        check("[ci] 명령행이 빨강 줄을 낸다(종료코드 1)", p.returncode == 1 and "test: 깨짐" in p.stdout and lp_ in p.stdout
              and len(p.stdout.strip().splitlines()) == 1)
        with open(lp_, "w", encoding="utf-8") as fh:
            fh.write(out("succeeded", 0))
        p = subprocess.run([sys.executable, os.path.abspath(__file__), "ci", "--log", lp_, "--rc", "0"],
                           capture_output=True, text=True, timeout=60)
        check("[ci] 명령행이 초록 줄을 낸다(종료코드 0)", p.returncode == 0 and p.stdout.startswith("요약 초록"))
        p = subprocess.run([sys.executable, os.path.abspath(__file__), "ci", "--log", os.path.join(d, "없음.log"), "--rc", "0"],
                           capture_output=True, text=True, timeout=60)
        check("[ci] 로그를 못 읽으면 초록이 아니다", p.returncode == 1 and "요약 알수없음" in p.stdout)

    MIN_CHECKS = 50
    if ran[0] < MIN_CHECKS:
        fails.append(f"검사가 {ran[0]}건만 돌았다 — 최소 {MIN_CHECKS}건")
        print(f"   ✗ {fails[-1]}")
    print(f"[brief] selftest {'FAIL' if fails else 'PASS'} ({len(fails)} 실패 · {ran[0]}건 돎, 최소 {MIN_CHECKS})")
    return 1 if fails else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="brief")
    ap.add_argument("--selftest", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("ci", help="remote_ci.sh 출력 파일 → 요약 한 줄")
    p.add_argument("--log", required=True)
    p.add_argument("--rc", type=int)
    p.add_argument("--limit", type=int, default=LIMIT)
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if a.cmd != "ci":
        ap.error("하위 명령이 필요하다(ci · 자기검증은 --selftest)")
    return cmd_ci(a)


if __name__ == "__main__":
    sys.exit(main())
