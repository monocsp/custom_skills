#!/usr/bin/env python3
"""회차 사용량 측정 — develop-batch 회차의 메인·워커·하위 에이전트 기록(~/.claude/projects JSONL)을 한 방식으로 센다.

왜 만들었나:
  · 메인 세션과 그 직속 에이전트만 센 집계는 회차 비용의 절반도 덮지 못한다. 묶음 워크트리의 워커 세션과 그 하위
    에이전트가 빠진다. 이 도구는 회차 명세(round.json)에서 메인 레포·회차 트리·묶음 워크트리를 읽어 다 모은다.
  · 서브에이전트 기록은 같은 응답 ID 의 첫 줄에 스트림 시작 값(출력 수 토큰)이 적히고 마지막 줄에 최종 값이 적힌다.
    첫 줄로 중복을 지우면 생성 토큰이 20분의 1로 나온다. 그래서 응답 ID 마다 출력은 최대값을 쓴다.
  · 비용은 생성 토큰보다 «문맥 크기 × 턴 수»(캐시 읽기)가 크다. 그래서 역할별 문맥 중앙값과 응답 수를 같이 낸다.
  · 환산 비중은 claude-api 스킬의 단가표로 낸 상대값이다. 청구액도 구독 한도 소모량도 아니다.

QA 일괄 회차도 같은 방식으로 센다 — 프로젝트에 qa-batch 스킬(orca_batch.py)이 있을 때만 쓴다:
  · qa-batch 에는 round.json 이 없다. 대신 orca_batch.py 가 Run 마다 남기는 상태 파일(~/.cache/qa-batch/orca/<run>.json)에
    dispatch 별 묶음 워크트리와 spec 파일 경로가 있다. --qa-run 은 거기서 묶음 워크트리와 회차 트리를 읽는다.
  · Run 은 1단계 진단을 띄울 때 만든다. 그 앞의 0-pre·0a·0b 까지 세려면 회차 시작 시각을 --since 로 준다.
  · qa 워커 spec 머리는 «묶음 : fix/…» 와 «단계 : 1|3» 이다. 하위 에이전트는 정의(agentType)로 역할을 가른다.
  · 판정 없는 손일은 일반 에이전트에 Sonnet medium 으로 맡긴다(develop-batch SKILL.md «판정이 없는 일은 가벼운 설정으로 띄운다»).
    그래서 일반 에이전트 가운데 가장 많이
    쓴 (모델, effort) 짝이 Sonnet·medium 이 아닌 수(general_agents_off_rule)와 그 목록(off_rule_agents)을 낸다. Opus 로 돈
    수(general_agents_opus)는 모델만 봐서 effort 를 빠뜨린 경우를 못 잡는다 — 지켜졌나는 off_rule 로 본다.

응답 모양과 같은 Read 반복(조사 묶기 실험의 비교 지표):
  · turn_shapes: 역할별 «Poll 만 부른 응답» 수·환산, «읽기·검색만 한 스크립트 응답이 연달아 이어진 응답» 수·묶음 수·환산.
    스크립트 응답은 Code Mode 의 REPL 코드로 가른다(script_is_read_only: 애매하면 읽기가 아니다).
  · reads: qa-batch run_metrics.py 의 같은 Read 반복 계측(같은 세션·경로·범위·내용)을 그대로 불러 역할별로 낸다.

사용:
  python3 usage_report.py --round <round.json> [--since ISO] [--until ISO] [--orchestrator <jsonl> …] [--json out.json]
  python3 usage_report.py --round <round.json> --subagent-attribution description  # 겹친 회차의 하위 에이전트 분리
  python3 usage_report.py --round <round.json> --baseline before.json     # 단위당 지표를 나란히 비교
  python3 usage_report.py --qa-run <run_…> --since <회차 시작> [--cases N] [--baseline before.json] [--json out.json]
  python3 usage_report.py --selftest
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import glob
import io
import importlib.util
import json
import os
import re
import statistics
import sys
import tempfile

# $/MTok — claude-api 스킬 단가표. 상대 비중에만 쓴다. Haiku 의 캐시 단가는 입력의 배수로 어림했다.
#   Sonnet 5.5 는 공식 가격표 값을 쓴다. 공식 가격표: 입력 $2 · 5분 쓰기 $2.50 ·
#   1시간 쓰기 $4 · 캐시 읽기 $0.10 · 출력 $10.
PRICE = {
    "claude-opus-5-5": {"inp": 4.0, "out": 20.0, "cr": 0.20, "c5": 5.0, "c1": 8.0},
    "claude-sonnet-5-5": {"inp": 2.0, "out": 10.0, "cr": 0.10, "c5": 2.5, "c1": 4.0},
    "claude-haiku-5-5": {"inp": 0.10, "out": 0.50, "cr": 0.01, "c5": 0.125, "c1": 0.20},
}
FALLBACK_PRICE = "claude-opus-5-5"     # 모르는 모델은 가장 비싼 단가로 센다(과소 추정을 막는다)
# 한도 소진으로 결과 없이 끝난 에이전트의 마지막 문구(예: "You've hit your weekly limit · resets …").
#   «rate limit» 같은 낱말 검색은 429 를 분석한 정상 보고까지 잃은 에이전트로 센다.
LIMIT_RE = re.compile(r"you(?:'ve| have) hit your (?:weekly |session |daily |usage )?limit", re.I)
ORCH_MIN_HITS = 5                      # 오케스트레이터 세션 판정 — «--run <Run id>» 를 단 Orca 명령이 이만큼 이상이다
# 알림 턴의 결과에서 Orca 메시지 종류를 읽는다 — 글 형식 «[worker_done]» 과 --json 형식 «"type": "worker_done"» 둘 다.
#   숫자로 시작하는 대괄호(날짜 등)는 종류로 보지 않는다.
_MSG_TYPE = re.compile(r"\[([a-z][a-z0-9_-]*)\]")
_JSON_TYPE = re.compile(r'"type"\s*:\s*"([a-z][a-z0-9_-]*)"')
# 알림 턴에서 «기다림» 으로 치는 명령 — Orca 를 읽기만 하는 것. 이 밖의 도구를 쓴 턴은 일을 한 턴이다.
_ORCA_READ = re.compile(r"\borca\s+orchestration\s+(?:check|inbox|worker-list)\b|\borca_batch\.py\s+(?:check|inbox|wait|status)\b")
_WORKER_MARK = re.compile(r"묶음\s*[:：]\s*(B[\w-]+)")
# qa-batch 워커 spec 머리 — «묶음 : fix/qa-settings» · «단계 : 3(수정 — …)». 묶음 이름이 B 로 시작하지 않는다.
_QA_BUNDLE = re.compile(r"묶음\s*[:：]\s*(\S+)")
_QA_STAGE = re.compile(r"단계\s*[:：]\s*([0-9])")
QA_STATE_DIR = os.path.join(os.path.expanduser("~"), ".cache", "qa-batch", "orca")   # orca_batch.py 의 Run 상태 파일 자리
# qa 회차 하위 에이전트의 역할 — 정의(agentType)로 가른다. 여기 없는 것(general-purpose·Plan·Explore·fork 등)은 일반 에이전트다.
QA_AGENT_ROLE = {
    "runtime-qa-verifier": "B5 기기 검증",
    "isolated-adversarial-verifier": "격리 검증(정독)",
    "regression-test-author": "회귀 테스트 작성",
    "qa-scenario-author": "시나리오 작성",
    "qa-prescan": "0a 선스캔",
    "qa-batch-fixer": "수정 담당(인프로세스)",
    "korean-writer": "글쓰기",
}
QA_TRIAGE_ROLE = "B1 분류"                # 정의 없이 띄운 분류 에이전트(설명에 «B1»). 호출 인자 Opus·medium
QA_GENERAL_ROLE = "일반 에이전트"         # 판정 없는 손일 — Sonnet medium 으로 띄운다
_QA_TRIAGE_DESC = re.compile(r"(?<![A-Za-z0-9])B1(?![0-9])")
# 응답 모양: 역할별로 «Poll 만 부른 응답» 과 «읽기·검색만 한 스크립트 응답이 연달아 이어진 응답» 을 센다.
#   스크립트 응답은 Code Mode 의 REPL 코드 내용으로 가른다. 파일 읽기(file()·Read·Grep·Glob)와 읽기 전용 셸 명령(grep·cat·
#   sed -n·git log 따위)만 있고 edit·write·에이전트·테스트 실행·파일로 내보내기(>)가 없을 때만 «읽기만» 이다. 애매하면 읽기가
#   아니다. 이 지표는 «묶을 수 있었던 조사» 를 세는 것이라 과대보다 과소가 낫다. Poll 만 부른 응답은 연속을 끊지도 잇지도 않는다.
POLL_TOOLS = ("Poll",)
SCRIPT_TOOLS = ("REPL",)
_JS_SHELL = re.compile(r"\$`((?:[^`\\]|\\.)*)`")
_JS_SHELL_STR = re.compile(r"\$\(\s*(['\"])((?:(?!\1)[^\\]|\\.)*)\1")
_JS_READ = re.compile(r"(?<![\w.])file\s*\(|\btools\.(?:Read|Grep|Glob)\s*\(")
_JS_WRITE = re.compile(r"(?<![\w.])(?:edit|write)\s*\(|\btools\.(?:Edit|Write|NotebookEdit|Agent|Skill|Bash|SendMessage|TaskStop|Monitor)\b")
_SH_READ = {"grep", "rg", "egrep", "fgrep", "cat", "head", "tail", "ls", "find", "wc", "stat", "file", "tree", "sort", "uniq",
            "cut", "tr", "echo", "printf", "jq", "diff", "comm", "basename", "dirname", "realpath", "pwd", "true", "column",
            "nl", "awk", "sed", "git", "du", "test", "[", "xargs"}
_GIT_READ = {"status", "log", "diff", "show", "grep", "ls-files", "ls-tree", "rev-parse", "branch", "blame", "merge-base",
             "cat-file", "describe", "shortlog", "rev-list", "name-rev", "worktree", "remote", "config", "for-each-ref"}
_SH_SAFE_REDIRECT = re.compile(r"(?:[0-9]?>&[0-9]|&?[0-9]?>\s*/dev/null)")
DEV_UNIT_KEYS = ("heartbeat_wakes", "heartbeat_responses", "heartbeat_cache_read", "component_reviews", "re_reviews",
                 "usd_per_component_review", "lost_agents")
QA_UNIT_KEYS = ("cases", "usd_per_case", "orchestrator_share", "orchestrator_responses", "orchestrator_ctx_median",
                "heartbeat_wakes", "verifiers", "usd_per_verifier", "regression_runs", "usd_per_regression_run",
                "general_agents", "general_agents_opus", "general_agents_off_rule", "general_agents_share", "lost_agents")


def _int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0


def price_of(model):
    """모델 id → 단가. 날짜가 붙은 id(claude-sonnet-5-5-20261001)는 앞부분으로 찾고, 모르면 가장 비싼 단가다."""
    if isinstance(model, str):
        for k in sorted(PRICE, key=len, reverse=True):
            if model == k or model.startswith(k + "-"):
                return PRICE[k]
    return PRICE[FALLBACK_PRICE]


def orca_hits(cmds, run_id):
    """«--run <Run id>» 를 단 Orca 명령 수. Run id 를 grep 한 분석 세션은 세지 않는다."""
    rx = re.compile(r"\b(?:orca\s+orchestration|orca_batch\.py)\b[^\n]*--run[ =]+[\"']?" + re.escape(run_id) + r"\b")
    return sum(1 for c in cmds if rx.search(c))


def msg_kinds(text):
    return set(_MSG_TYPE.findall(text or "")) | set(_JSON_TYPE.findall(text or ""))


def is_wait_turn(tr):
    """Orca 알림 턴이 «기다림» 이었나 — 생존 신호 밖의 메시지가 없고, Orca 를 읽는 명령 밖의 도구를 안 썼다.

    도구 없이 한 줄로 답한 턴(SKILL.md «알림에는 도구를 쓰지 않는다»)도 기다림이다. 예전에는 결과가 비면 «그 밖» 으로
    세서, 규칙을 지킬수록 대기가 줄어 보이는 착시가 났다(격리 검증)."""
    if tr.get("kind") != "orca":
        return False
    if msg_kinds("\n".join(tr.get("results") or [])) - {"heartbeat"}:
        return False
    return all(n == "Bash" and _ORCA_READ.search(c or "") for n, c in tr.get("tools") or [])


def _ts(v):
    """ISO 시각 → aware datetime(못 읽으면 None)."""
    if not isinstance(v, str) or not v:
        return None
    try:
        d = _dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=_dt.timezone.utc)


def project_dir(root, path):
    """Claude Code 의 프로젝트 기록 폴더 이름 — 경로의 영숫자 밖 문자를 '-' 로 바꾼다."""
    return os.path.join(root, re.sub(r"[^A-Za-z0-9]", "-", path))


def _text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        out = []
        for c in content:
            if isinstance(c, dict):
                if c.get("type") == "text":
                    out.append(c.get("text") or "")
                elif c.get("type") == "tool_result":
                    out.append(_text_of(c.get("content")))
        return "\n".join(out)
    return ""


def read_session(path, since, until, with_turns=False):
    """세션 하나 → {responses, turns, first_user, last_text, cmds}. 응답은 ID 마다 하나이고 출력은 최대값이다."""
    by, order, turns, cur = {}, [], [], None
    first_user, last_text, cmds, tools_by = None, "", [], {}
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return None
    with fh:
        for line in fh:
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if not isinstance(o, dict):
                continue
            t, ts = o.get("type"), _ts(o.get("timestamp"))
            m = o.get("message") if isinstance(o.get("message"), dict) else {}
            in_win = bool(ts and since <= ts < until)
            if t == "user":
                c = m.get("content")
                is_result = isinstance(c, list) and any(isinstance(x, dict) and x.get("type") == "tool_result" for x in c)
                if first_user is None and not is_result:
                    first_user = _text_of(c)
                if with_turns and in_win:
                    if not is_result:
                        txt = _text_of(c)
                        cur = {"kind": "orca" if "orchestration message" in txt else "other", "ids": [], "results": [],
                               "tools": []}
                        turns.append(cur)
                    elif cur is not None:
                        cur["results"].append(_text_of(c))
                continue
            if t != "assistant":
                continue
            blocks = m.get("content") if isinstance(m.get("content"), list) else []
            bmid = m.get("id")
            for b in blocks:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "text" and isinstance(b.get("text"), str) and b["text"].strip():
                    last_text = b["text"]
                if b.get("type") == "tool_use":
                    inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                    cmd = str(inp.get("command", ""))[:4000] if b.get("name") == "Bash" else ""
                    if b.get("name") == "Bash":
                        cmds.append(cmd)
                    if bmid and in_win:
                        # 응답 모양(response_shape)용: 도구 이름과 REPL 코드. 같은 tool_use id 는 한 번만
                        code = inp.get("code") if b.get("name") in SCRIPT_TOOLS else None
                        tools_by.setdefault(bmid, {}).setdefault(b.get("id") or len(tools_by.get(bmid, {})),
                                                                 (b.get("name"), str(code)[:20000] if code is not None else None))
                    if with_turns and in_win and cur is not None:
                        cur["tools"].append((b.get("name"), cmd))
            if not in_win:
                continue
            mid, model = m.get("id"), m.get("model")
            if not mid or model == "<synthetic>":
                if model == "<synthetic>":
                    last_text = _text_of(m.get("content")) or last_text
                continue
            u = m.get("usage") if isinstance(m.get("usage"), dict) else {}
            out_tok = _int(u.get("output_tokens"))
            if mid in by:
                by[mid]["out"] = max(by[mid]["out"], out_tok)
            else:
                cc = u.get("cache_creation") if isinstance(u.get("cache_creation"), dict) else {}
                c5, c1 = _int(cc.get("ephemeral_5m_input_tokens")), _int(cc.get("ephemeral_1h_input_tokens"))
                rest = max(_int(u.get("cache_creation_input_tokens")) - c5 - c1, 0)
                by[mid] = {"model": model, "effort": o.get("effort"), "out": out_tok, "inp": _int(u.get("input_tokens")),
                           "cr": _int(u.get("cache_read_input_tokens")), "c5": c5 + rest, "c1": c1}
                order.append(mid)
            if with_turns and cur is not None and mid not in cur["ids"]:
                cur["ids"].append(mid)
    for i in order:
        by[i]["tools"] = list(tools_by.get(i, {}).values())
    return {"responses": [by[i] for i in order], "ids": order, "by": by, "turns": turns,
            "first_user": first_user or "", "last_text": last_text, "cmds": cmds}


def cost_parts(r):
    """응답마다 실제 모델 단가로 종류별 비용을 계산한다."""
    p = price_of(r["model"])
    return {"input": r["inp"] * p["inp"] / 1e6,
            "cache_read": r["cr"] * p["cr"] / 1e6,
            "output": r["out"] * p["out"] / 1e6,
            "cache_write": (r["c5"] * p["c5"] + r["c1"] * p["c1"]) / 1e6}


def usd(r):
    return sum(cost_parts(r).values())


def description_attribution(rnd, meta):
    """설명의 회차 날짜와 묶음 표지로만 확정한다. 빠짐·혼합은 미확정이다."""
    desc = meta.get("description") or ""
    target = set(re.findall(r"(?<![0-9])([0-9]{6})(?![0-9])", str(rnd.get("id") or "")))
    rounds = set(re.findall(r"(?<![0-9])([0-9]{6})(?![0-9])", desc))
    bundles = set(re.findall(r"(?<![A-Za-z0-9_])(B[0-9]+[A-Za-z]?)(?![A-Za-z0-9_])", desc))
    declared = {b.get("id") for b in rnd.get("bundles") or [] if isinstance(b, dict)}
    if len(target) != 1:
        return False, "회차 명세의 날짜 표지 미확정"
    if rounds != target:
        return False, "다른 회차 또는 회차 표지 미확정"
    if not bundles or not bundles <= declared:
        return False, "묶음 표지 미확정"
    return True, "설명으로 회차·묶음 확정"


def _ctx(r):
    return r["inp"] + r["c5"] + r["c1"] + r["cr"]


def _shell_segment_reads(seg):
    """셸 명령 한 토막이 읽기·검색·git 조회만 하나: (판정, 읽었나). 판정이 False 면 읽기 전용이 아니다."""
    seg = _SH_SAFE_REDIRECT.sub(" ", seg)
    if ">" in seg:
        return False, False                           # 파일로 내보낸다(내용과 상관없이 쓰기로 친다)
    words = seg.split()
    while words and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=\S*", words[0]):
        words = words[1:]                             # VAR=값 접두
    if not words:
        return True, False
    w = os.path.basename(words[0])
    if w == "cd":
        return True, False
    if w not in _SH_READ:
        return False, False
    if w == "sed" and any(x.startswith("-i") or x == "--in-place" for x in words[1:]):
        return False, False
    if w == "find" and any(x in ("-delete", "-exec", "-execdir", "-ok") for x in words[1:]):
        return False, False
    if w == "xargs":
        rest = [x for x in words[1:] if not x.startswith("-")]
        return (bool(rest) and os.path.basename(rest[0]) in _SH_READ - {"xargs", "sed", "find", "git"}), True
    if w == "git":
        i, args = 1, words
        while i < len(args) and args[i].startswith("-"):
            i += 2 if args[i] in ("-C", "-c") else 1
        sub = args[i] if i < len(args) else ""
        rest = args[i + 1:]
        if sub not in _GIT_READ:
            return False, False
        if sub == "branch" and any(x in ("-d", "-D", "-m", "-M", "-c", "-C", "--delete", "--move", "--copy") for x in rest):
            return False, False
        if sub == "worktree" and rest[:1] != ["list"]:
            return False, False
        if sub == "remote" and rest[:1] not in ([], ["-v"], ["get-url"], ["show"]):
            return False, False
        if sub == "config" and not any(x in ("--get", "--get-all", "--list", "-l", "--get-regexp") for x in rest):
            return False, False
    return True, True


def script_is_read_only(code):
    """Code Mode 의 REPL 코드가 파일 읽기·검색·git 조회만 하나(응답 모양 주석). 읽은 것이 하나도 없으면 False 다."""
    if not isinstance(code, str) or not code.strip() or _JS_WRITE.search(code):
        return False
    reads = bool(_JS_READ.search(code))
    cmds = [m.group(1) for m in _JS_SHELL.finditer(code)] + [m.group(2) for m in _JS_SHELL_STR.finditer(code)]
    for cmd in cmds:
        cmd = re.sub(r"\$\{[^}]*\}", "X", cmd)          # 템플릿 안 값은 낱말 하나로 본다
        for seg in re.split(r"&&|\|\||;|\||\n", cmd):
            ok, did = _shell_segment_reads(seg.strip())
            if not ok:
                return False
            reads = reads or did
    return reads


def response_shape(r):
    """응답 하나의 모양: "poll"(Poll 만 불렀다) · "read_script"(읽기만 한 스크립트) · "other"."""
    tools = r.get("tools") or []
    names = [n for n, _c in tools]
    if names and all(n in POLL_TOOLS for n in names):
        return "poll"
    rest = [(n, c) for n, c in tools if n not in POLL_TOOLS]
    if rest and all(n in SCRIPT_TOOLS and script_is_read_only(c) for n, c in rest):
        return "read_script"
    return "other"


def mark_shapes(responses):
    """세션의 응답(순서대로)에 모양 표지를 단다. 읽기만 한 스크립트 응답이 둘 이상 이어지면 그 응답들에 read_chain 을 단다.
    Poll 만 부른 응답은 잇지도 끊지도 않는다(스크립트 결과를 기다린 응답이다). 다른 응답이 오면 연속이 끊긴다."""
    run = []

    def close():
        if len(run) >= 2:
            for i, x in enumerate(run):
                x["read_chain"], x["read_chain_start"] = True, i == 0
        run.clear()

    for r in responses:
        r["shape"], r["read_chain"], r["read_chain_start"] = response_shape(r), False, False
        if r["shape"] == "poll":
            continue
        if r["shape"] == "read_script":
            run.append(r)
        else:
            close()
    close()
    return responses


def _run_metrics_mod():
    """qa-batch run_metrics.py(같은 Read 반복 계측의 정본)를 경로로 부른다. 못 부르면 None."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "qa-batch", "scripts", "run_metrics.py")
    if not os.path.isfile(path):
        return None
    try:
        spec = importlib.util.spec_from_file_location("usage_report_run_metrics", os.path.abspath(path))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if "repeat_calls" not in mod._act()["files_read"]:   # 같은 Read 반복을 세지 않는 옛 계측기도 못 부른 것으로 본다
            return None
    except Exception:            # 계측기가 깨졌으면 못 부른 것과 같다. 숫자를 지어내지 않고 unavailable 로 둔다
        return None
    return mod


def worker_marks(first_user):
    """워커 spec 머리의 «묶음 · 단계 · 파동» 표지."""
    g = lambda pat: (re.search(pat, first_user or "") or [None, None])[1]
    return g(_WORKER_MARK), g(r"단계\s*[:：]\s*(P\d)"), g(r"파동\s*[:：]\s*(W[\w-]+)")


def subagent_role(stage, meta):
    at, d = meta.get("agentType") or "", meta.get("description") or ""
    stages = set(re.findall(r"(?<![A-Za-z0-9])P[1-6](?![0-9])", d))
    if len(stages) > 1:
        return "여러 단계"
    if at == "korean-writer":
        return "글쓰기"
    if at == "roi-screen-author":      # P1 화면 작업자 — 계획 검증과 섞이면 «첫 적용 때 잰다» 의 비용을 못 가른다
        return "P1 화면 ROI 초안"
    for p in ("P3", "P4", "P5", "P6"):
        if p in stages:
            return f"{p} 검증·수정"
    if stage == "P1":
        return "P1 계획 검증"
    if stage == "P2":                  # 컴포넌트 검토는 격리 검증자만이다 — 린트 수정·자료 수집 같은 일반 에이전트는 따로 센다
        return "P2 컴포넌트 검토" if at == "isolated-adversarial-verifier" else "P2 그 밖 하위"
    return "기타 하위"


def qa_worker_marks(first_user):
    """qa 워커 spec 머리의 «묶음 · 단계» 표지(단계 1 = 진단, 3 = 수정)."""
    b, s = _QA_BUNDLE.search(first_user or ""), _QA_STAGE.search(first_user or "")
    return (b.group(1) if b else None), (s.group(1) if s else None)


def qa_subagent_role(meta):
    at = meta.get("agentType") or ""
    if at in QA_AGENT_ROLE:
        return QA_AGENT_ROLE[at]
    return QA_TRIAGE_ROLE if _QA_TRIAGE_DESC.search(meta.get("description") or "") else QA_GENERAL_ROLE


def major_model(responses):
    """응답이 가장 많이 쓴 모델 id(없으면 빈 문자열)."""
    counts = {}
    for r in responses:
        counts[r.get("model") or ""] = counts.get(r.get("model") or "", 0) + 1
    return max(counts, key=counts.get) if counts else ""


def major_pair(responses):
    """응답이 가장 많이 쓴 (모델 id, effort) 짝(없으면 ("", None))."""
    counts = {}
    for r in responses:
        k = (r.get("model") or "", r.get("effort"))
        counts[k] = counts.get(k, 0) + 1
    return max(counts, key=counts.get) if counts else ("", None)


def on_general_rule(model, effort):
    """판정 없는 일반 에이전트 규칙(develop-batch SKILL.md «판정이 없는 일은 가벼운 설정으로 띄운다») — Sonnet 이고 effort 가 medium 인가.

    기록에 effort 가 없으면(None) 규칙 밖으로 센다. 모르는 것은 지켜진 쪽이 아니라 확인할 쪽에 둔다."""
    return "sonnet" in (model or "") and effort == "medium"


def qa_round_from_state(state, main_repo):
    """orca_batch.py 의 Run 상태 파일 → collect·report 가 읽는 회차 모양(kind=qa).

    묶음은 dispatch 의 워크트리다(같은 워크트리는 한 번만). 회차 트리는 spec 파일 경로의 «/docs/designs/handoff/» 앞이다 —
    0b 지시서가 회차 폴더에 있다. 메인 레포는 상태 파일에 없어서 부르는 쪽이 준다."""
    disp = state.get("dispatches") if isinstance(state.get("dispatches"), dict) else {}
    bundles, seen, trees, kinds = [], set(), [], set()
    for d in disp.values():
        if not isinstance(d, dict):
            continue
        if isinstance(d.get("kind"), str):
            kinds.add(d["kind"])
        wt = d.get("worktree")
        if isinstance(wt, str) and wt and wt not in seen:
            seen.add(wt)
            bundles.append({"id": d.get("branch") or os.path.basename(wt), "worktree": wt})
        sf = d.get("spec_file")
        if isinstance(sf, str) and "/docs/designs/handoff/" in sf:
            trees.append(sf.split("/docs/designs/handoff/")[0])
    tree = max(sorted(set(trees)), key=trees.count) if trees else None
    return {"id": state.get("run_id"), "kind": "qa", "orca_run": state.get("run_id"), "created_at": state.get("created_at"),
            "orchestrator": {"main_repo": main_repo, "tree": tree}, "bundles": bundles, "dispatch_kinds": sorted(kinds)}


def default_main_repo(start=None):
    """start(기본: 이 스크립트 폴더)가 든 레포의 메인 워크트리 — git 공용 디렉토리(.git)의 부모. 못 찾으면 None."""
    import subprocess
    try:
        out = subprocess.run(["git", "-C", start or os.path.dirname(os.path.abspath(__file__)), "rev-parse",
                              "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    d = out.stdout.strip()
    return os.path.dirname(d) if out.returncode == 0 and d.endswith("/.git") else None


def _recent(paths, since):
    """수정 시각이 창 시작보다 이른 기록은 창 안의 줄을 가질 수 없다 — 읽지 않는다(회차가 길면 기록이 수백 개다)."""
    out = []
    for p in paths:
        try:
            if os.path.getmtime(p) >= since.timestamp():
                out.append(p)
        except OSError:
            continue
    return out


def collect(rnd, since, until, root, orchestrators=None, warnings=None):
    """회차 명세 → 세션 목록 [(path, role, extra)]. 덮지 못한 자리는 warnings 에 적는다(조용히 빠지면 비교가 틀린다)."""
    warnings = warnings if warnings is not None else []
    orch = rnd.get("orchestrator") if isinstance(rnd.get("orchestrator"), dict) else {}
    run_id = rnd.get("orca_run") if isinstance(rnd.get("orca_run"), str) else None
    qa = rnd.get("kind") == "qa"
    if qa:
        if rnd.get("dispatch_kinds") and "qa" not in rnd["dispatch_kinds"]:
            warnings.append(f"이 Run 의 dispatch 종류가 {rnd['dispatch_kinds']} 다 — 개발 회차면 --round 로 센다")
        if not orch.get("main_repo"):
            warnings.append("메인 레포를 몰라 그쪽 오케스트레이터 세션을 못 찾는다 — --main-repo 로 준다")
        if rnd.get("since_from_run"):
            warnings.append("--since 없이 Run 을 만든 시각부터 셌다 — 그 앞의 0-pre·0a·0b 가 빠진다")
    sessions = []
    if orchestrators:
        for p in orchestrators:
            if os.path.isfile(p):
                sessions.append((p, "오케스트레이터", {}))
            else:
                warnings.append(f"--orchestrator 기록이 없다: {p}")
    else:
        if not run_id:
            warnings.append("회차 명세에 orca_run 이 없어 오케스트레이터 세션을 못 찾는다 — --orchestrator 로 준다")
        for base in sorted({orch.get("main_repo"), orch.get("tree")} - {None}):
            for p in _recent(sorted(glob.glob(os.path.join(project_dir(root, base), "*.jsonl"))), since):
                s = read_session(p, since, until)
                if s and s["responses"] and run_id and orca_hits(s["cmds"], run_id) >= ORCH_MIN_HITS:
                    sessions.append((p, "오케스트레이터", {}))
    if not any(r == "오케스트레이터" for _, r, _ in sessions):
        warnings.append("오케스트레이터 세션을 하나도 못 찾았다 — 대기·조율 비용이 빠진 숫자다")
    seen_wt = set()
    for b in rnd.get("bundles") or []:
        wt = b.get("worktree") if isinstance(b, dict) else None
        if not wt:
            continue
        # 이어 가는 묶음(continues)은 앞 묶음과 워크트리를 같이 쓴다 — 같은 세션을 두 번 세지 않는다. 세션의 묶음은 spec
        #   표지(worker_marks)가 정하므로 워크트리를 한 번만 훑어도 묶음별로 갈린다
        key = os.path.realpath(wt)
        if key in seen_wt:
            continue
        seen_wt.add(key)
        found, skipped = 0, 0
        for p in _recent(sorted(glob.glob(os.path.join(project_dir(root, wt), "*.jsonl"))), since):
            s = read_session(p, since, until)
            if not s or not s["responses"]:
                continue
            if qa:
                (bid, stage), wave = qa_worker_marks(s["first_user"]), None
            else:
                bid, stage, wave = worker_marks(s["first_user"])
            if bid is None:
                skipped += 1                 # 그 워크트리에서 돈 다른 세션(사람의 손 작업 등)은 워커로 세지 않는다
                continue
            found += 1
            role = f"{stage or '?'}단계 워커" if qa else f"{stage or '?'} 워커"
            sessions.append((p, role, {"bundle": bid, "stage": stage, "wave": wave}))
        if skipped:
            mark = "묶음 : <브랜치> · 단계 : N" if qa else "묶음 : Bn"
            warnings.append(f"{b.get('id')}: 워커 표지({mark}) 없는 세션 {skipped}개를 뺐다 — 손 작업이 아니면 표지 형식을 본다")
    return sessions


def report(rnd, since, until, root, orchestrators=None, subagent_attribution="window"):
    qa = rnd.get("kind") == "qa"
    roles, units, rows = {}, {"heartbeat_wakes": 0, "heartbeat_responses": 0, "heartbeat_cache_read": 0,
                              "component_reviews": 0, "re_reviews": 0, "lost_agents": 0}, []
    if qa:
        units.update({"general_agents": 0, "general_agents_opus": 0, "general_agents_off_rule": 0})
    agents_by_role, off_rule, excluded = {}, [], []
    kind_cost = {k: 0.0 for k in ("input", "cache_read", "output", "cache_write")}
    shapes = {}            # 역할 → 응답 모양 지표(응답 모양 주석). roles 와 따로 둔다. run_metrics 가 roles 를 대조한다
    rm = _run_metrics_mod()
    rm_windows = [("all", since, until)]
    reads_by_role, reads_all = {}, (rm._act() if rm else None)

    def fold_reads(path, role, row_act=None):
        """같은 Read 반복: qa-batch run_metrics 의 scan_activity·_fold_activity 를 그대로 쓴다(같은 세션·경로·범위·내용).
        row_act 를 주면 그 세션 줄(sessions[])의 몫도 따로 센다(창이 하나라 단계 자리에 넣는다)."""
        if rm is None:
            return
        scan = rm.scan_activity(path, since, until, _ts)
        if scan:
            rm._fold_activity(reads_all, scan, rm_windows, [row_act if row_act is not None else rm._act()],
                              reads_by_role.setdefault(role, rm._act()))

    def row_usage(resps, row_act):
        """세션 줄(그 세션 + 하위 에이전트)의 응답 모양·같은 Read 반복: 묶음별 비교(조사 묶기 실험)에 쓴다."""
        u_ = {"responses": len(resps), "usd": round(sum(usd(r) for r in resps), 4),
              "poll_only_responses": sum(1 for r in resps if r.get("shape") == "poll"),
              "poll_only_usd": round(sum(usd(r) for r in resps if r.get("shape") == "poll"), 4),
              "read_script_responses": sum(1 for r in resps if r.get("shape") == "read_script"),
              "read_chain_responses": sum(1 for r in resps if r.get("read_chain")),
              "read_chain_runs": sum(1 for r in resps if r.get("read_chain_start")),
              "read_chain_usd": round(sum(usd(r) for r in resps if r.get("read_chain")), 4)}
        if row_act is not None:
            fr = rm._finish_act(row_act)["files_read"]
            u_.update(read_calls=fr["calls"], repeat_read_calls=fr["repeat_calls"], repeat_read_bytes=fr["repeat_result_bytes"])
        return u_

    def add(role, resp_list, agent=False, lost=False):
        g = roles.setdefault(role, {"responses": 0, "output": 0, "input": 0, "cache_read": 0, "cache_write_5m": 0,
                                    "cache_write_1h": 0, "usd": 0.0, "ctx": [], "agents": 0, "lost": 0,
                                    "models": {}})
        for r in resp_list:
            for kind, cost in cost_parts(r).items():
                kind_cost[kind] += cost
            g["responses"] += 1; g["output"] += r["out"]; g["input"] += r["inp"]; g["cache_read"] += r["cr"]
            g["cache_write_5m"] += r["c5"]; g["cache_write_1h"] += r["c1"]; g["usd"] += usd(r); g["ctx"].append(_ctx(r))
            key = f"{r['model']}·{r['effort']}"
            g["models"][key] = g["models"].get(key, 0) + 1
            sh = shapes.setdefault(role, {"poll_only_responses": 0, "poll_only_usd": 0.0, "read_chain_responses": 0,
                                          "read_chain_runs": 0, "read_chain_usd": 0.0, "read_script_responses": 0})
            if r.get("shape") == "poll":
                sh["poll_only_responses"] += 1
                sh["poll_only_usd"] += usd(r)
            if r.get("shape") == "read_script":
                sh["read_script_responses"] += 1
            if r.get("read_chain"):
                sh["read_chain_responses"] += 1
                sh["read_chain_usd"] += usd(r)
                sh["read_chain_runs"] += 1 if r.get("read_chain_start") else 0
        if agent:
            g["agents"] += 1
            g["lost"] += 1 if lost else 0

    warnings = []
    if rm is None:
        warnings.append("qa-batch run_metrics.py 를 못 불러 같은 Read 반복을 세지 못했다(reads=unavailable)")
    for path, role, extra in collect(rnd, since, until, root, orchestrators, warnings):
        s = read_session(path, since, until, with_turns=(role == "오케스트레이터"))
        if s is None:
            warnings.append(f"기록을 못 읽었다: {path}")
            continue
        row = {"path": path, "role": role, **extra, "responses": len(s["responses"])}
        rows.append(row)
        row_act = rm._act() if rm else None
        mark_shapes(s["responses"])
        fold_reads(path, role, row_act)
        row_resps = list(s["responses"])
        if role == "오케스트레이터":
            hb_ids = set()
            for tr in s["turns"]:
                if is_wait_turn(tr):
                    units["heartbeat_wakes"] += 1
                    hb_ids.update(tr["ids"])
            hb = [s["by"][i] for i in s["ids"] if i in hb_ids]
            units["heartbeat_responses"] += len(hb)
            units["heartbeat_cache_read"] += sum(r["cr"] for r in hb)
            add("오케스트레이터: 생존 신호 대기", hb)
            add("오케스트레이터: 그 밖", [s["by"][i] for i in s["ids"] if i not in hb_ids])
        else:
            add(role, s["responses"])
        for mp in sorted(glob.glob(os.path.join(path[:-len(".jsonl")], "subagents", "agent-*.meta.json"))):
            try:
                with open(mp, encoding="utf-8", errors="replace") as fh:
                    meta = json.load(fh)
            except (OSError, ValueError):
                meta = {}
            meta = meta if isinstance(meta, dict) else {}
            sub = read_session(mp[:-len(".meta.json")] + ".jsonl", since, until)
            if not sub or not sub["responses"]:
                continue
            if not qa and subagent_attribution == "description":
                belongs, reason = description_attribution(rnd, meta)
                if not belongs:
                    excluded.append({"path": mp, "description": meta.get("description") or "", "reason": reason,
                                     "responses": len(sub["responses"]), "usd": sum(usd(r) for r in sub["responses"])})
                    continue
            srole = qa_subagent_role(meta) if qa else subagent_role(extra.get("stage"), meta)
            mark_shapes(sub["responses"])
            fold_reads(mp[:-len(".meta.json")] + ".jsonl", srole, row_act)
            row_resps += sub["responses"]
            lost = bool(LIMIT_RE.search(sub["last_text"] or ""))
            add(srole, sub["responses"], agent=True, lost=lost)
            units["lost_agents"] += 1 if lost else 0
            if qa and srole == QA_GENERAL_ROLE:
                units["general_agents"] += 1
                units["general_agents_opus"] += 1 if "opus" in major_model(sub["responses"]) else 0
                model, effort = major_pair(sub["responses"])
                if not on_general_rule(model, effort):     # 모델이든 effort 든 하나라도 빠뜨리면 여기 걸린다
                    units["general_agents_off_rule"] += 1
                    off_rule.append({"launcher": role, "description": meta.get("description") or "",
                                     "model": model, "effort": effort})
            if srole == "P2 컴포넌트 검토":
                units["component_reviews"] += 1
                d = meta.get("description") or ""
                units["re_reviews"] += 1 if ("2차" in d or "재검토" in d) else 0
            agents_by_role.setdefault(srole, 0)
            agents_by_role[srole] += 1
        row["usage"] = row_usage(row_resps, row_act)
    if not qa and subagent_attribution == "description":
        warnings.append(f"설명 귀속으로 하위 에이전트 {len(excluded)}개를 제외했다 — 제외 목록을 확인한다. "
                        "오케스트레이터 본문·워커 응답은 시간 창 집계이므로 공유 세션의 회차별 비용으로 확정할 수 없다")
    total_cost = sum(g["usd"] for g in roles.values())
    total = total_cost or 1.0
    out_roles = {}
    for k, g in sorted(roles.items(), key=lambda kv: -kv[1]["usd"]):
        ctx = g.pop("ctx")
        out_roles[k] = {**g, "usd": round(g["usd"], 2), "share": round(g["usd"] / total, 4),
                        "ctx_median": int(statistics.median(ctx)) if ctx else 0}
    tot = {k: sum(g[k] for g in out_roles.values()) for k in
           ("responses", "output", "input", "cache_read", "cache_write_5m", "cache_write_1h", "agents", "lost")}
    tot["usd"] = round(total_cost, 2)
    units["usd_per_component_review"] = round(out_roles.get("P2 컴포넌트 검토", {}).get("usd", 0) /
                                              max(units["component_reviews"], 1), 3)
    extra = {}
    if qa:
        units.update(qa_units(rnd, out_roles, tot))
        extra["off_rule_agents"] = off_rule
        orch_cfg = rnd.get("orchestrator") if isinstance(rnd.get("orchestrator"), dict) else {}
        extra["orchestrator_dirs"] = {"main_repo": orch_cfg.get("main_repo"), "tree": orch_cfg.get("tree")}   # 어디서 찾았나
    out_shapes = {k: {**v, "poll_only_usd": round(v["poll_only_usd"], 4), "read_chain_usd": round(v["read_chain_usd"], 4)}
                  for k, v in sorted(shapes.items())}
    if rm is not None:
        keep = ("calls", "distinct", "result_bytes", "repeat_calls", "repeat_result_bytes", "top_repeat_paths")
        def fin(a):
            fr = rm._finish_act(a)["files_read"]      # 한 번만 부른다. 부르면 내부 칸을 걷어 낸다
            return {x: fr[x] for x in keep}
        reads = {"total": fin(reads_all), "by_role": {k: fin(v) for k, v in sorted(reads_by_role.items())}}
    else:
        reads = {"unavailable": "qa-batch run_metrics.py 를 못 불렀다"}
    return {"round": rnd.get("id"), "kind": "qa" if qa else "dev",
            "window": {"since": since.isoformat(), "until": until.isoformat()}, **extra,
            "turn_shapes": out_shapes, "reads": reads,
            "warnings": warnings, "sessions": rows, "roles": out_roles, "totals": tot, "units": units, "agents_by_role": agents_by_role,
            "subagent_attribution": subagent_attribution, "excluded_subagents": excluded,
            "cost_share_by_kind": {k: v / total if total_cost else 0.0 for k, v in kind_cost.items()}}


def qa_units(rnd, out_roles, tot):
    """qa 회차의 단위 지표 — 케이스당 환산, 오케스트레이터 비중·문맥, 검증자·회귀 테스트 1회당 환산, 일반 에이전트 비중."""
    def r(name, key, default=0):
        return out_roles.get(name, {}).get(key, default)
    cases = rnd.get("cases") if isinstance(rnd.get("cases"), int) and not isinstance(rnd.get("cases"), bool) \
        and rnd.get("cases") > 0 else None
    ver = r("B5 기기 검증", "agents") + r("격리 검증(정독)", "agents")
    ver_usd = r("B5 기기 검증", "usd", 0.0) + r("격리 검증(정독)", "usd", 0.0)
    reg = r("회귀 테스트 작성", "agents")
    return {"cases": cases,
            "usd_per_case": round(tot["usd"] / cases, 2) if cases else None,
            "orchestrator_share": round(sum(g["share"] for k, g in out_roles.items() if k.startswith("오케스트레이터")), 4),
            "orchestrator_responses": r("오케스트레이터: 그 밖", "responses"),
            "orchestrator_ctx_median": r("오케스트레이터: 그 밖", "ctx_median"),
            "verifiers": ver,
            "usd_per_verifier": round(ver_usd / ver, 3) if ver else None,
            "regression_runs": reg,
            "usd_per_regression_run": round(r("회귀 테스트 작성", "usd", 0.0) / reg, 3) if reg else None,
            "general_agents_share": r(QA_GENERAL_ROLE, "share", 0.0)}


def render_md(rep, base=None):
    qa = rep.get("kind") == "qa"
    lines = [f"회차 {rep['round']} · {rep['window']['since']} ~ {rep['window']['until']}",
             f"세션 {len(rep['sessions'])}개 · 응답 {rep['totals']['responses']} · 하위 에이전트 {rep['totals']['agents']} · "
             f"결과 없이 끝난 에이전트 {rep['units']['lost_agents']} · 환산 합계 ${rep['totals']['usd']}", "",
             "| 역할 | 응답 | 생성 | 캐시 읽기 | 문맥 중앙값 | 에이전트 | 환산 비중 |", "|---|---:|---:|---:|---:|---:|---:|"]
    for k, g in rep["roles"].items():
        lines.append(f"| {k} | {g['responses']} | {g['output']:,} | {g['cache_read']:,} | {g['ctx_median']:,} | "
                     f"{g['agents']} | {g['share'] * 100:.1f}% |")
    u = rep["units"]
    lines += ["", "| 단위 지표 | 값 |" + (" 기준 |" if base else ""), "|---|---:|" + ("---:|" if base else "")]
    for k in (QA_UNIT_KEYS if qa else DEV_UNIT_KEYS):
        lines.append(f"| {k} | {u.get(k)} |" + (f" {(base.get('units') or {}).get(k)} |" if base else ""))
    shares = rep["cost_share_by_kind"]
    # 표시 반올림도 합계 100.00% 로 맞춘다(잔여 소수부가 큰 항목부터 0.01% 배분).
    basis_points = {k: int(v * 10000) for k, v in shares.items()}
    remainder = round(sum(shares.values()) * 10000) - sum(basis_points.values())
    for k in sorted(shares, key=lambda k: shares[k] * 10000 - basis_points[k], reverse=True)[:remainder]:
        basis_points[k] += 1
    lines += ["", "토큰 종류별 환산 비중: " + " · ".join(f"{k} {v / 100:.2f}%" for k, v in basis_points.items())]
    ts_, rd = rep.get("turn_shapes") or {}, rep.get("reads") or {}
    by_read = rd.get("by_role") or {}
    if ts_ or by_read:
        lines += ["", "| 역할 | Poll 만 부른 응답 | 그 환산 | 읽기만 한 스크립트 연속 응답(묶음) | 그 환산 | Read | 같은 Read 반복 | 반복 결과(B) |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|"]
        for k in sorted(set(ts_) | set(by_read)):
            s_, f_ = ts_.get(k) or {}, by_read.get(k) or {}
            lines.append(f"| {k} | {s_.get('poll_only_responses', 0)} | ${s_.get('poll_only_usd', 0)} | "
                         f"{s_.get('read_chain_responses', 0)}({s_.get('read_chain_runs', 0)}) | ${s_.get('read_chain_usd', 0)} | "
                         f"{f_.get('calls', 0)} | {f_.get('repeat_calls', 0)} | {f_.get('repeat_result_bytes', 0):,} |")
    if rd.get("unavailable"):
        lines += ["", f"같은 Read 반복: unavailable: {rd['unavailable']}"]
    if qa and rep.get("off_rule_agents"):
        lines += ["", "Sonnet·medium 이 아닌 일반 에이전트(누가 띄웠나 · 모델·effort · 설명):"]
        lines += [f"- {a['launcher']} · {a['model']}·{a['effort']} · {a['description']}" for a in rep["off_rule_agents"]]
    if rep.get("excluded_subagents"):
        lines += ["", "설명 귀속에서 제외한 하위 에이전트:"]
        lines += [f"- {e['reason']} · {e['description']} · {e['path']}" for e in rep["excluded_subagents"]]
    warnings = list(rep.get("warnings") or [])
    if base and base.get("kind", "dev") != rep.get("kind", "dev"):
        warnings.append(f"기준값은 {base.get('kind', 'dev')} 회차이고 이번은 {rep.get('kind', 'dev')} 회차다 — 단위 지표를 나란히 읽지 마라")
    if warnings:
        lines += ["", "경고 — 이 숫자가 덮지 못한 자리:"] + [f"- {w}" for w in warnings]
    return "\n".join(lines)


EXPECTED_CHECKS = 58   # 확인 수: 블록 하나를 지우면 이 수와 달라져 빨개진다(확인을 더하면 이 수도 올린다)


def selftest():
    fails, ran = [], []

    def check(name, cond):
        ran.append(name)
        print(("  ok  " if cond else "  FAIL ") + name)
        if not cond:
            fails.append(name)

    check("기록 폴더 이름은 Claude Code 규칙과 같다(경로의 영숫자 밖 문자를 '-' 로)",
          project_dir("/r", "/Users/me/src/app-batch-cost")
          == "/r/-Users-me-src-app-batch-cost")
    check("날짜가 붙은 모델 id 는 앞부분 단가로, 모르는 모델은 가장 비싼 단가로 센다",
          price_of("claude-sonnet-5-5-20261001") is PRICE["claude-sonnet-5-5"] and price_of("x-model") is PRICE[FALLBACK_PRICE]
          and price_of("claude-sonnet-5-55") is PRICE[FALLBACK_PRICE])
    with tempfile.TemporaryDirectory() as d:
        root = os.path.join(d, "projects")
        main_repo, wt, wt2 = "/w/repo", "/w/repo-b1", "/w/repo-b2"
        orch_dir, wk_dir, wk2_dir = project_dir(root, main_repo), project_dir(root, wt), project_dir(root, wt2)
        os.makedirs(orch_dir); os.makedirs(os.path.join(wk_dir, "S2", "subagents")); os.makedirs(wk2_dir)

        def asst(mid, ts, out, cr=1000, model="claude-opus-5-5", text=None, cmd=None, tool=None, effort="xhigh"):
            content = [{"type": "text", "text": text}] if text else []
            if cmd:
                content.append({"type": "tool_use", "name": "Bash", "input": {"command": cmd}})
            if tool:
                content.append({"type": "tool_use", "name": tool, "input": {"file_path": "/w/x"}})
            return {"type": "assistant", "timestamp": ts, "effort": effort,
                    "message": {"id": mid, "model": model, "content": content,
                                "usage": {"input_tokens": 1, "output_tokens": out, "cache_read_input_tokens": cr,
                                          "cache_creation_input_tokens": 10,
                                          "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 10}}}}

        def user(ts, text=None, result=None):
            c = text if text is not None else [{"type": "tool_result", "content": result}]
            return {"type": "user", "timestamp": ts, "message": {"content": c}}

        def write(path, rows_):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(x if isinstance(x, str) else json.dumps(x, ensure_ascii=False) for x in rows_))
        notif = "\nYou have 1 orchestration message. Run `orca orchestration check`"
        chk_cmd = "orca orchestration check --run run_x --json"
        orch = [user("2026-10-11T12:00:00Z", "회차 시작"),
                *[asst(f"o{i}", "2026-10-11T12:00:01Z", 50, cmd="orca orchestration check --run run_x") for i in range(5)],
                # 기다림: 생존 신호만 든 글 형식 결과
                user("2026-10-11T13:00:00Z", notif), asst("hb1", "2026-10-11T13:00:01Z", 5, cr=900000, cmd=chk_cmd),
                user("2026-10-11T13:00:02Z", result='msg_1 [heartbeat] from=term_1 "alive"'),
                asst("hb2", "2026-10-11T13:00:03Z", 5, cr=900000, text="생존 신호다"),
                # 사건: worker_done
                user("2026-10-11T14:00:00Z", notif), asst("wd1", "2026-10-11T14:00:01Z", 5, cmd=chk_cmd),
                user("2026-10-11T14:00:02Z", result="msg_2 [worker_done] from=term_1"),
                # 기다림: 도구 없이 한 줄로 답했다(새 규칙)
                user("2026-10-11T14:10:00Z", notif), asst("nt1", "2026-10-11T14:10:01Z", 5, text="wait 가 본다"),
                # 기다림: --json 형식의 생존 신호
                user("2026-10-11T14:20:00Z", notif), asst("js1", "2026-10-11T14:20:01Z", 5, cmd=chk_cmd),
                user("2026-10-11T14:20:02Z", result='{"messages":[{"id":"m3","type":"heartbeat"}]}'),
                # 사건: --json 형식의 질문
                user("2026-10-11T14:30:00Z", notif), asst("js2", "2026-10-11T14:30:01Z", 5, cmd=chk_cmd),
                user("2026-10-11T14:30:02Z", result='{"messages":[{"id":"m4","type":"question"}]}'),
                # 일: 생존 신호뿐이어도 Orca 밖의 도구를 썼다
                user("2026-10-11T14:40:00Z", notif), asst("wk1", "2026-10-11T14:40:01Z", 5, tool="Read"),
                user("2026-10-11T14:40:02Z", result="[heartbeat]"),
                # 기다림: 날짜 대괄호는 메시지 종류가 아니다
                user("2026-10-11T14:50:00Z", notif), asst("dt1", "2026-10-11T14:50:01Z", 5, cmd=chk_cmd),
                user("2026-10-11T14:50:02Z", result="msg_5 [heartbeat] at [2026-10-11]"),
                asst("late", "2026-10-13T00:00:00Z", 999),                                  # 창 밖
                {"type": "assistant", "timestamp": "2026-10-11T14:00:03Z",
                 "message": {"id": "syn", "model": "<synthetic>", "content": [{"type": "text", "text": "x"}]}}]
        write(os.path.join(orch_dir, "S1.jsonl"), orch)
        write(os.path.join(orch_dir, "S9.jsonl"), [user("2026-10-11T12:00:00Z", "분석만 한다"), asst("x1", "2026-10-11T12:00:01Z", 10)])
        write(os.path.join(orch_dir, "S8.jsonl"), [user("2026-10-11T12:00:00Z", "기록을 grep 해 비용을 분석한다"),
                                                   *[asst(f"g{i}", "2026-10-11T12:00:02Z", 10, cmd=f"grep -c run_x log{i}.jsonl")
                                                     for i in range(6)]])
        # 워커 기록 — 모양이 어긋난 줄(목록·문자열·숫자가 아닌 usage·문자열 content)이 섞여도 죽지 않는다
        write(os.path.join(wk_dir, "S2.jsonl"), [
            user("2026-10-11T15:00:00Z", "묶음     : B1\n단계     : P2(구현 — 배치 모드)\n파동     : W2"),
            asst("w1", "2026-10-11T15:00:01Z", 100), "[1, 2]", '"문자열 줄"', "{깨진 줄",
            {"type": "assistant", "timestamp": "2026-10-11T15:00:02Z",
             "message": {"id": "w2", "model": "claude-opus-5-5", "content": "plain", "usage": {"output_tokens": "12"}}}])
        write(os.path.join(wk_dir, "S3.jsonl"), [user("2026-10-11T15:00:00Z", "손으로 고친다"), asst("h1", "2026-10-11T15:00:01Z", 7)])
        write(os.path.join(wk2_dir, "S4.jsonl"), [user("2026-10-11T16:00:00Z", "묶음：B2\n단계：P1\n파동：W1"),
                                                  asst("p1", "2026-10-11T16:00:01Z", 3)])
        # 하위 에이전트: 같은 응답 ID 의 첫 줄은 스트림 시작 값(8), 마지막 줄이 최종 값(500)
        sub = [user("2026-10-11T15:01:00Z", "c01 검토"),
               asst("s1", "2026-10-11T15:01:01Z", 8, model="claude-sonnet-5-5"),
               asst("s1", "2026-10-11T15:01:02Z", 500, model="claude-sonnet-5-5")]
        lost = [user("2026-10-11T15:02:00Z", "c02 검토"), asst("s2", "2026-10-11T15:02:01Z", 30, model="claude-sonnet-5-5"),
                {"type": "assistant", "timestamp": "2026-10-11T15:02:02Z", "message": {
                    "id": "e", "model": "<synthetic>", "content": [{"type": "text", "text": "You've hit your weekly limit · resets"}]}}]
        lint = [user("2026-10-11T15:03:00Z", "린트 고침"),
                asst("s3", "2026-10-11T15:03:01Z", 40, model="claude-sonnet-5-5", text="rate limit 429 처리를 고쳤다")]
        sd = os.path.join(wk_dir, "S2", "subagents")
        for name, rows_, at, desc in (("agent-a", sub, "isolated-adversarial-verifier", "c01 격리 검토"),
                                      ("agent-b", lost, "isolated-adversarial-verifier", "c02 2차 격리 검토"),
                                      ("agent-c", lint, "general-purpose", "c03 린트 수정")):
            write(os.path.join(sd, name + ".jsonl"), rows_)
            with open(os.path.join(sd, name + ".meta.json"), "w", encoding="utf-8") as fh:
                json.dump({"agentType": at, "description": desc}, fh, ensure_ascii=False)
        with open(os.path.join(sd, "agent-z.meta.json"), "w", encoding="utf-8") as fh:
            fh.write("[1]")                                          # dict 가 아닌 meta 는 빈 meta 로 본다
        write(os.path.join(sd, "agent-z.jsonl"), [asst("sz", "2026-10-11T15:04:01Z", 1, model="claude-sonnet-5-5")])
        rnd = {"id": "t", "orca_run": "run_x", "orchestrator": {"main_repo": main_repo, "tree": "/w/repo-round"},
               "bundles": [{"id": "B1", "worktree": wt}, {"id": "B2", "worktree": wt2}]}
        since, until = _ts("2026-10-11T00:00:00Z"), _ts("2026-10-12T00:00:00Z")
        rep = report(rnd, since, until, root)
        roles, u = rep["roles"], rep["units"]
        check("오케스트레이터는 --run 을 단 Orca 명령으로 찾고, Run id 를 grep 한 분석 세션은 뺀다", [r["path"].endswith("S1.jsonl") for r in rep["sessions"]
                                                                        if r["role"] == "오케스트레이터"] == [True])
        check("워커는 spec 표지로 단계를 읽는다(전각 콜론 포함)",
              any(r["role"] == "P2 워커" and r.get("bundle") == "B1" for r in rep["sessions"])
              and any(r["role"] == "P1 워커" and r.get("bundle") == "B2" for r in rep["sessions"]))
        check("표지 없는 세션은 빼고 경고로 남긴다", not any(r["path"].endswith("S3.jsonl") for r in rep["sessions"])
              and any("B1" in w and "1개" in w for w in rep["warnings"]))
        check("기다림 = 생존 신호뿐(글·JSON)·도구 없이 답함·날짜 대괄호 무시 — 네 턴", u["heartbeat_wakes"] == 4
              and roles["오케스트레이터: 생존 신호 대기"]["responses"] == 5)
        check("사건(worker_done·질문)과 Orca 밖 도구를 쓴 턴은 기다림이 아니다(음성 대조)",
              roles["오케스트레이터: 그 밖"]["responses"] == 8)
        check("창 밖 응답과 합성 응답은 빠진다", sum(g["responses"] for k, g in roles.items() if k.startswith("오케스트레이터")) == 13)
        check("응답 ID 마다 출력은 마지막(최대) 값이다", roles["P2 컴포넌트 검토"]["output"] == 530)
        check("컴포넌트 검토는 격리 검증자만 센다(일반 에이전트는 따로)", u["component_reviews"] == 2
              and roles["P2 그 밖 하위"]["agents"] == 2)
        check("재검토를 센다", u["re_reviews"] == 1)
        check("한도 소진 문구만 결과 없이 끝난 에이전트로 센다(«rate limit» 낱말은 아니다)", u["lost_agents"] == 1)
        check("모양이 어긋난 줄이 있어도 죽지 않고 숫자가 아닌 usage 는 0 으로 센다",
              roles["P2 워커"]["responses"] == 2 and roles["P2 워커"]["output"] == 100)
        check("환산 비중의 합은 1 이다", abs(sum(g["share"] for g in roles.values()) - 1) < 0.01)
        check("표와 경고가 그려진다", "| 역할 |" in render_md(rep, rep) and "경고" in render_md(rep, rep))
        check("이 픽스처에서는 오케스트레이터 경고가 없다(경고가 늘 뜨지 않는다)",
              not any("오케스트레이터" in w for w in rep["warnings"]))
        rep2 = report(rnd, since, until, root, orchestrators=[os.path.join(d, "nope.jsonl")])
        check("없는 --orchestrator 기록은 경고로 남기고 죽지 않는다",
              any("--orchestrator 기록이 없다" in w for w in rep2["warnings"])
              and any("하나도 못 찾았다" in w for w in rep2["warnings"]))
        rep_c = report({**rnd, "bundles": rnd["bundles"] + [{"id": "B1b", "worktree": wt, "continues": "B1"}]},
                       since, until, root)
        check("같은 워크트리를 쓰는 이어 가는 묶음이 있어도 워커 세션을 한 번만 센다",
              rep_c["roles"]["P2 워커"]["responses"] == roles["P2 워커"]["responses"]
              and len(rep_c["sessions"]) == len(rep["sessions"]))
        rep3 = report({**rnd, "orca_run": None}, since, until, root)
        check("orca_run 이 없으면 오케스트레이터를 못 찾는다고 경고한다", any("orca_run" in w for w in rep3["warnings"]))
        os.utime(os.path.join(orch_dir, "S1.jsonl"), (1_000_000_000, 1_000_000_000))
        rep4 = report(rnd, since, until, root)
        check("수정 시각이 창보다 이른 기록은 읽지 않는다", not any(r["path"].endswith("S1.jsonl") for r in rep4["sessions"]))
        check("창 밖 기록만 남으면 오케스트레이터 경고가 뜬다", any("하나도 못 찾았다" in w for w in rep4["warnings"]))
        check("is_wait_turn: 알림 턴이 아니면 기다림이 아니다", not is_wait_turn({"kind": "other", "results": [], "tools": []}))
        dmd = render_md(rep)
        check("개발 회차 보고는 kind=dev 이고 개발 단위 지표 일곱 가지(스냅숏)와 환산 합계를 그린다(qa 지표는 안 그린다)",
              rep["kind"] == "dev" and DEV_UNIT_KEYS == ("heartbeat_wakes", "heartbeat_responses", "heartbeat_cache_read",
                                                         "component_reviews", "re_reviews", "usd_per_component_review",
                                                         "lost_agents")
              and all(f"| {k} |" in dmd for k in DEV_UNIT_KEYS) and "환산 합계 $" in dmd and "usd_per_case" not in dmd)
        rj, dout = os.path.join(d, "round.json"), os.path.join(d, "dev_out.json")
        with open(rj, "w", encoding="utf-8") as fh:
            json.dump(rnd, fh, ensure_ascii=False)
        try:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                drc = main(["--round", rj, "--projects-root", root, "--since", "2026-10-11T00:00:00Z",
                            "--until", "2026-10-12T00:00:00Z", "--json", dout])
            with open(dout, encoding="utf-8") as fh:
                dsaved = json.load(fh)
        except (SystemExit, OSError, ValueError) as e:
            drc, dsaved = f"죽음: {e!r}", {}
        check("main --round 가 회차 명세를 읽어 개발 보고 JSON 을 남긴다(예전 호출 모양 그대로)",
              drc == 0 and dsaved.get("kind") == "dev"
              and ((dsaved.get("roles") or {}).get("P2 워커") or {}).get("responses") == 2
              and (dsaved.get("units") or {}).get("component_reviews") == 2)

    # 겹친 회차·여러 단계·혼합 모델 비용 회귀. 실제 세션/메타 파일을 읽는 경로까지 검사한다.
    with tempfile.TemporaryDirectory() as d:
        rnd = {"id": "270115-api", "bundles": [{"id": "B2"}]}
        samples = [("현재", "270115 B2 P3 캡처", True), ("앞회차", "270111 B2 P3 캡처", False),
                   ("표지없음", "B2 P3 캡처", False), ("다른묶음", "270115 B9 P3", False),
                   ("혼합회차", "270115 B2 + 270111 B2", False), ("묶음없음", "270115 P3", False)]
        check("설명 귀속은 현재 회차·묶음만 포함하고 앞 회차·누락·다른 묶음·혼합 회차를 제외한다",
              [description_attribution(rnd, {"description": desc})[0] for _, desc, _ in samples]
              == [expected for _, _, expected in samples])
        check("여러 단계는 첫 단계로 몰지 않고 P30·XP3 는 단계로 오인하지 않는다",
              subagent_role(None, {"description": "B2 P3 캡처 5라운드 + P4 기기 4라운드"}) == "여러 단계"
              and subagent_role(None, {"description": "B2 P3 캡처"}) == "P3 검증·수정"
              and subagent_role(None, {"description": "P30 XP3"}) == "기타 하위")
        check("P1 화면 작업자는 계획 검증과 따로 센다(정의로 가른다)",
              subagent_role("P1", {"agentType": "roi-screen-author", "description": "P1 화면 ROI 초안 settings__toggle__on"}) == "P1 화면 ROI 초안"
              and subagent_role("P1", {"agentType": "isolated-adversarial-verifier", "description": "P1 계획 검증 1라운드"}) == "P1 계획 검증"
              and subagent_role("P1", {"agentType": "isolated-adversarial-verifier", "description": "P1 화면 ROI 초안 점검"}) == "P1 계획 검증"
              and subagent_role("P1", {"agentType": "roi-screen-author", "description": "settings 화면"}) == "P1 화면 ROI 초안"
              and subagent_role(None, {"agentType": "roi-screen-author", "description": "settings 화면"}) == "P1 화면 ROI 초안"
              and subagent_role("P2", {"agentType": "roi-screen-author", "description": "P3 화면"}) == "P1 화면 ROI 초안"
              and subagent_role("P1", {"agentType": "roi-screen-author", "description": "P1 P3 화면"}) == "여러 단계"
              and subagent_role("P6", {"agentType": "regression-test-author", "description": "P6 회귀 테스트 작성"}) == "P6 검증·수정")
        op = os.path.join(d, "orch.jsonl")
        sd = os.path.join(d, "orch", "subagents")
        os.makedirs(sd)
        write(op, [asst("orch", "2026-10-11T01:00:01Z", 100)])
        for name, desc, _ in samples + [("여러단계", "270115 B2 P3 + P4", True)]:
            write(os.path.join(sd, f"agent-{name}.jsonl"), [asst(name, "2026-10-11T02:00:01Z", 100)])
            with open(os.path.join(sd, f"agent-{name}.meta.json"), "w", encoding="utf-8") as fh:
                json.dump({"description": desc}, fh)
        sr = report(rnd, since, until, d, [op], "description")
        wr = report(rnd, since, until, d, [op])
        check("집계도 설명 귀속을 적용하고 제외 사유·목록을 남긴다(시간 창 기본값은 호환 유지)",
              sr["totals"]["agents"] == 2 and len(sr["excluded_subagents"]) == 5
              and wr["totals"]["agents"] == 7 and len(wr["excluded_subagents"]) == 0
              and sr["roles"].get("여러 단계", {}).get("agents") == 1 and "앞회차" in render_md(sr))
        round_path, output_path = os.path.join(d, "round.json"), os.path.join(d, "selected.json")
        with open(round_path, "w", encoding="utf-8") as fh:
            json.dump(rnd, fh)
        with contextlib.redirect_stdout(io.StringIO()):
            selected_rc = main(["--round", round_path, "--subagent-attribution", "description",
                                "--orchestrator", op, "--projects-root", d,
                                "--since", since.isoformat(), "--until", until.isoformat(), "--json", output_path])
        with open(output_path, encoding="utf-8") as fh:
            selected = json.load(fh)
        check("명령행의 설명 귀속 옵션도 집계까지 전달된다",
              selected_rc == 0 and selected["subagent_attribution"] == "description"
              and selected["totals"]["agents"] == 2 and len(selected["excluded_subagents"]) == 5)
        # 같은 역할에 다른 모델을 섞어 최다 모델 근사로는 맞힐 수 없게 한다.
        responses = [asst("o", "2026-10-11T01:00:01Z", 1000, cr=100, model="claude-opus-5-5"),
                     asst("h", "2026-10-11T01:00:02Z", 50000, cr=7000, model="claude-haiku-5-5")]
        write(op, responses)
        mixed = report(rnd, since, until, d, [op], "description")
        rs = read_session(op, since, until)["responses"]
        # 에이전트 2개의 Opus 비용도 포함한다.
        all_rs = rs + [read_session(os.path.join(sd, f"agent-{n}.jsonl"), since, until)["responses"][0]
                       for n in ("현재", "여러단계")]
        expected_out = (1000 * 20 + 50000 * .5 + 200 * 20) / 1e6
        expected_sum = sum(usd(r) for r in all_rs)
        shares = mixed["cost_share_by_kind"]
        check("종류별 비중은 응답별 모델 단가이며 반올림 전 총비용을 분모로 쓴다",
              abs(shares["output"] - expected_out / expected_sum) < 1e-12
              and abs(sum(shares.values()) - 1) < 1e-12 and shares["input"] > 0
              and abs(sum(float(v) for v in re.findall(r"([0-9]+\.[0-9]+)%",
                  render_md(mixed).split("토큰 종류별 환산 비중: ")[1].split("\n")[0])) - 100) < 1e-9)
        check("모르는 모델과 날짜 접미 모델도 같은 응답별 단가 경로로 계산한다",
              cost_parts({**rs[0], "model": "알수없음"}) == cost_parts(rs[0])
              and cost_parts({**rs[0], "model": "claude-opus-5-5-20261001"}) == cost_parts(rs[0]))
        write(op, [user("2026-10-11T01:00:01Z", "응답 없음")])
        # 에이전트를 제거하면 분자도 0 이어야 한다.
        import shutil
        shutil.rmtree(sd)
        empty = report(rnd, since, until, d, [op], "description")
        check("응답과 검사 대상을 지우면 비용 비중도 모두 0 이고 귀속 확정도 되지 않는다",
              all(v == 0 for v in empty["cost_share_by_kind"].values())
              and not description_attribution(rnd, {})[0] and empty["totals"]["agents"] == 0)

    # ── qa-batch 회차(--qa-run) ──────────────────────────────────────────────────────────────────────
    with tempfile.TemporaryDirectory() as d:
        root = os.path.join(d, "projects")
        main_repo, tree, wt, wt2 = "/q/repo", "/q/repo-round", "/q/repo-qa-a", "/q/repo-qa-b"
        # 오케스트레이터는 회차 트리 기록 폴더에 둔다(실제 회차가 그렇다). 메인 레포 폴더에는 --run 을 단 Orca 명령이
        #   4건뿐인 세션을 둬서 문턱(5) 아래 세션을 오케스트레이터로 세지 않는지 본다. 개수는 상수와 따로 적는다
        o_dir, m_dir, w_dir = project_dir(root, tree), project_dir(root, main_repo), project_dir(root, wt)
        os.makedirs(os.path.join(o_dir, "O1", "subagents")); os.makedirs(m_dir)
        os.makedirs(os.path.join(w_dir, "W1", "subagents"))
        orca_cmd = "qab orca_batch.py wait --run run_q"
        write(os.path.join(o_dir, "O1.jsonl"), [user("2026-10-11T00:00:00Z", "qa 회차"),
                                                *[asst(f"q{i}", "2026-10-11T00:00:01Z", 20, cmd=orca_cmd) for i in range(5)]])
        write(os.path.join(m_dir, "D4.jsonl"), [user("2026-10-11T00:00:00Z", "다른 일"),
                                                *[asst(f"d{i}", "2026-10-11T00:00:01Z", 20, cmd=orca_cmd) for i in range(4)]])
        write(os.path.join(w_dir, "W1.jsonl"), [user("2026-10-11T01:00:00Z", "워크트리 : /q/repo-qa-a\n묶음     : fix/qa-a\n"
                                                                             "단계     : 1(진단만 — 코드를 고치지 않는다)"),
                                                asst("w1", "2026-10-11T01:00:01Z", 100)])
        write(os.path.join(w_dir, "W2.jsonl"), [user("2026-10-11T02:00:00Z", "묶음：fix/qa-a\n단계：3(수정)"),
                                                asst("w2", "2026-10-11T02:00:01Z", 50)])
        write(os.path.join(w_dir, "W3.jsonl"), [user("2026-10-11T02:30:00Z", "손으로 고친다"), asst("w3", "2026-10-11T02:30:01Z", 7)])
        sub_rows = lambda mid, model, effort, cr: [user("2026-10-11T03:00:00Z", "일"),            # noqa: E731
                                                   asst(mid, "2026-10-11T03:00:01Z", 10, cr=cr, model=model, effort=effort)]
        S, O = "claude-sonnet-5-5", "claude-opus-5-5"
        # 환산값이 반올림으로 0 이 되지 않게 검증자·회귀 테스트에는 캐시 읽기를 크게 준다. 셋의 값이 서로 달라야 분모가
        #   바뀐 것(검증자 수 ↔ 회귀 테스트 수)을 잡는다. 역할표 일곱 가지가 모두 나오고, 일반 에이전트는 규칙대로(Sonnet·medium)
        #   하나, Opus·max 둘(분류 아닌 Plan 포함), effort 만 빠진 Sonnet·max 하나, model 만 빠진 Opus·high 하나, 워커가 띄운
        #   것 하나다. 규칙 판정의 두 조건(모델·effort)이 각각 한 에이전트로 갈린다
        for where, name, at, desc, model, effort, cr in (
                ("O1", "agent-v1", "runtime-qa-verifier", "B5 1라운드 검증자 A", S, "max", 3_000_000),
                ("O1", "agent-v2", "isolated-adversarial-verifier", "B5 2라운드 정독 검증자 D", S, "max", 1_000_000),
                ("O1", "agent-g1", "general-purpose", "4.5 전후 캡처", O, "max", 1000),
                ("O1", "agent-g2", "general-purpose", "전후 그림 쌓기", S, "medium", 1000),
                ("O1", "agent-g3", "general-purpose", "곡선 측정", S, "max", 1000),
                ("O1", "agent-g4", "general-purpose", "전후 그림 번호 주석", O, "high", 1000),
                ("O1", "agent-t1", "Plan", "B1 분류: 사진 패널 움직임", O, "max", 1000),
                ("O1", "agent-p1", "Plan", "B10 자료 모으기", O, "max", 1000),
                ("O1", "agent-s1", "qa-scenario-author", "시나리오 작성: 원 전환", S, "max", 1000),
                ("O1", "agent-x1", "qa-prescan", "선스캔 1", S, "max", 1000),
                ("O1", "agent-k1", "korean-writer", "B6 설명 문장", O, "high", 1000),
                ("W1", "agent-r1", "regression-test-author", "회귀 테스트 RED 작성", O, "max", 2_500_000),
                ("W1", "agent-f1", "qa-batch-fixer", "인프로세스 수정", O, "xhigh", 1000),
                ("W1", "agent-gw", "general-purpose", "워커의 자료 모으기", O, "xhigh", 1000)):
            sd = os.path.join(o_dir if where == "O1" else w_dir, where, "subagents")
            write(os.path.join(sd, name + ".jsonl"), sub_rows("m-" + name, model, effort, cr))
            with open(os.path.join(sd, name + ".meta.json"), "w", encoding="utf-8") as fh:
                json.dump({"agentType": at, "description": desc}, fh, ensure_ascii=False)
        # 규칙대로인 g2 에는 응답 다섯을 섞는다 — 가장 많이 쓴 짝(Sonnet·medium 셋)으로 판정해야 한다. 첫 응답(Opus·max)·
        #   마지막 응답(Opus·xhigh)·가장 적은 짝으로 판정하면 규칙 밖·Opus 수가 하나씩 늘어난다
        write(os.path.join(o_dir, "O1", "subagents", "agent-g2.jsonl"),
              [user("2026-10-11T03:00:00Z", "일"), asst("m-g2a", "2026-10-11T03:00:01Z", 10, model=O, effort="max"),
               *[asst(f"m-g2{c}", "2026-10-11T03:00:02Z", 10, model=S, effort="medium") for c in "bcd"],
               asst("m-g2e", "2026-10-11T03:00:03Z", 10, model=O, effort="xhigh")])
        spec = lambda b: f"{tree}/docs/designs/handoff/qa-round-x/0b/spec-{b}.md"   # noqa: E731
        state = {"run_id": "run_q", "created_at": "2026-10-11T00:30:00Z", "dispatches": {
            "ctx_1": {"branch": "fix/qa-a", "worktree": wt, "kind": "qa", "spec_file": spec("a-s1")},
            "ctx_2": {"branch": "fix/qa-a", "worktree": wt, "kind": "qa", "spec_file": spec("a-s3")},
            "ctx_3": {"branch": "fix/qa-b", "worktree": wt2, "kind": "qa", "spec_file": spec("b-s1")},
            "bad": "문자열"}}
        q = qa_round_from_state(state, main_repo)
        check("qa Run 상태 → 묶음은 워크트리마다 한 번, 회차 트리는 spec 경로의 handoff 앞, 메인 레포는 받은 값",
              [b["worktree"] for b in q["bundles"]] == [wt, wt2] and q["orchestrator"] == {"main_repo": main_repo, "tree": tree}
              and q["kind"] == "qa" and q["orca_run"] == "run_q" and q["dispatch_kinds"] == ["qa"])
        since, until = _ts("2026-10-10T00:00:00Z"), _ts("2026-10-12T00:00:00Z")
        qrep = report({**q, "cases": 4}, since, until, root)
        qr, qu = qrep["roles"], qrep["units"]
        qg = lambda role, key: (qr.get(role) or {}).get(key)   # noqa: E731 — 역할이 없으면 None(KeyError 로 죽지 않고 FAIL 한다)
        qusd = lambda role: qg(role, "usd") or 0.0              # noqa: E731
        check("qa 워커는 «묶음 · 단계» 표지로 1단계·3단계를 가르고(전각 콜론 포함) 표지 없는 세션은 경고로 뺀다",
              qg("1단계 워커", "responses") == 1 and qg("3단계 워커", "responses") == 1
              and any("묶음 : <브랜치> · 단계 : N" in w and "1개" in w for w in qrep["warnings"]))
        check("오케스트레이터는 회차 트리 기록 폴더에서도 찾고, --run 을 단 Orca 명령이 4건인 세션은 오케스트레이터가 아니다",
              [os.path.basename(r["path"]) for r in qrep["sessions"] if r["role"] == "오케스트레이터"] == ["O1.jsonl"]
              and all(r["path"].startswith(o_dir) for r in qrep["sessions"] if r["role"] == "오케스트레이터"))
        check("qa 하위 에이전트는 정의로 역할을 가르고(역할표 일곱 가지 모두), 설명에 B1 이 든 정의 없는 에이전트만 분류로 센다"
              "(B10 은 아니다)",
              all(qg(r, "agents") == 1 for r in ("B5 기기 검증", "격리 검증(정독)", "회귀 테스트 작성", "시나리오 작성",
                                                  "0a 선스캔", "수정 담당(인프로세스)", "글쓰기", QA_TRIAGE_ROLE))
              and qg(QA_GENERAL_ROLE, "agents") == 6)
        check("일반 에이전트는 Opus 로 돈 것을 따로 센다(Sonnet 은 빼고, 분류 에이전트도 빼고, 워커가 띄운 것도 센다)",
              qu["general_agents"] == 6 and qu["general_agents_opus"] == 4)
        offs = qrep.get("off_rule_agents") or []
        qmd = render_md(qrep)
        check("일반 에이전트 가운데 Sonnet·medium 이 아닌 것(effort 만, model 만 빠뜨린 것 포함)을 세고, 누가 띄웠는지 남겨 그린다",
              qu["general_agents_off_rule"] == 5 and len(offs) == 5
              and sorted(a["launcher"] for a in offs) == ["1단계 워커"] + ["오케스트레이터"] * 4
              and {"launcher": "오케스트레이터", "description": "곡선 측정", "model": S, "effort": "max"} in offs
              and {"launcher": "오케스트레이터", "description": "전후 그림 번호 주석", "model": O, "effort": "high"} in offs
              and {"launcher": "1단계 워커", "description": "워커의 자료 모으기", "model": O, "effort": "xhigh"} in offs
              and "Sonnet·medium 이 아닌 일반 에이전트" in qmd and f"- 오케스트레이터 · {S}·max · 곡선 측정" in qmd)
        exp_ver = round((qusd("B5 기기 검증") + qusd("격리 검증(정독)")) / 2, 3)
        exp_reg = round(qusd("회귀 테스트 작성") / 1, 3)
        check("qa 단위 지표 — 케이스당·검증자 1회당·회귀 테스트 1회당 환산이 역할 환산과 맞고(0 이 아니다) 단위 키(스냅숏)가 다 있다",
              QA_UNIT_KEYS == ("cases", "usd_per_case", "orchestrator_share", "orchestrator_responses", "orchestrator_ctx_median",
                               "heartbeat_wakes", "verifiers", "usd_per_verifier", "regression_runs", "usd_per_regression_run",
                               "general_agents", "general_agents_opus", "general_agents_off_rule", "general_agents_share",
                               "lost_agents")
              and all(k in qu for k in QA_UNIT_KEYS) and qu["cases"] == 4 and qrep["totals"]["usd"] > 0.5
              and qu["usd_per_case"] == round(qrep["totals"]["usd"] / 4, 2)
              and qu["verifiers"] == 2 and qu["usd_per_verifier"] == exp_ver == 0.2
              and qu["regression_runs"] == 1 and qu["usd_per_regression_run"] == exp_reg == 0.5
              and qu["orchestrator_responses"] == 5 and 0 < qu["orchestrator_share"] < 1)
        nrep = report({**q, "cases": None, "since_from_run": True}, since, until, root)
        check("케이스 수가 없으면 케이스당 환산을 비우고, --since 를 안 줬으면 0-pre·0a·0b 가 빠졌다고 경고한다",
              nrep["units"]["usd_per_case"] is None and any("0-pre·0a·0b" in w for w in nrep["warnings"]))
        drep = report({**qa_round_from_state({"run_id": "run_d", "dispatches": {
            "c": {"branch": "B1", "worktree": wt, "kind": "dev"}}}, None)}, since, until, root)
        check("개발 Run 을 --qa-run 으로 주면, 메인 레포를 모르면 경고한다",
              any("개발 회차면 --round" in w for w in drep["warnings"]) and any("--main-repo" in w for w in drep["warnings"]))
        md = render_md(qrep, rep)
        check("qa 보고는 qa 단위 지표를 그리고, 기준값의 회차 종류가 다르면 경고한다",
              qrep["kind"] == "qa" and "| usd_per_case |" in md and "| component_reviews |" not in md and "나란히 읽지 마라" in md)
        old_base = {k: v for k, v in rep.items() if k != "kind"}    # kind 필드가 생기기 전에 만든 기준값(개발 회차)
        check("kind 없는 예전 기준값은 개발 보고와 경고 없이 나란히 읽히고, qa 보고에는 경고가 붙는다",
              "나란히 읽지 마라" not in render_md(rep, old_base) and "나란히 읽지 마라" in render_md(qrep, old_base))

        def run_main(args, out=None):
            try:
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    code = main(args)
                if out is None:
                    return code, {}
                with open(out, encoding="utf-8") as fh:
                    return code, json.load(fh)
            except SystemExit as e:
                return f"exit {e.code}", {}
            except (OSError, ValueError) as e:
                return f"죽음 {e!r}", {}

        sp, out_json, out_ns = os.path.join(d, "run_q.json"), os.path.join(d, "out.json"), os.path.join(d, "out_ns.json")
        with open(sp, "w", encoding="utf-8") as fh:
            json.dump(state, fh, ensure_ascii=False)
        base_args = ["--qa-run", "run_q", "--orca-state", sp, "--main-repo", main_repo, "--projects-root", root,
                     "--until", "2026-10-12T00:00:00Z"]
        rc, saved = run_main(base_args + ["--since", "2026-10-10T00:00:00Z", "--cases", "4", "--json", out_json], out_json)
        check("main --qa-run 이 상태 파일을 읽어 qa 보고를 JSON 으로 남긴다",
              rc == 0 and saved.get("kind") == "qa" and (saved.get("units") or {}).get("cases") == 4
              and (saved.get("units") or {}).get("verifiers") == 2)
        rc_ns, saved_ns = run_main(base_args + ["--json", out_ns], out_ns)
        check("main 을 --since 없이 부르면 0-pre·0a·0b 가 빠졌다고 경고하고, --since 를 주면 그 경고가 없다",
              rc_ns == 0 and any("0-pre·0a·0b" in w for w in saved_ns.get("warnings") or [])
              and rc == 0 and not any("0-pre·0a·0b" in w for w in saved.get("warnings") or []))
        refused = []
        for bad in (["--qa-run", "run_other", "--orca-state", sp], ["--qa-run", "run_q", "--orca-state", sp + ".none"],
                    ["--round", sp, "--qa-run", "run_q", "--orca-state", sp, "--projects-root", root]):
            refused.append(run_main(bad)[0] == "exit 2")
        check("run_id 가 다른 상태 파일·없는 상태 파일·--round 와 --qa-run 동시 지정(상태 파일은 멀쩡하다)은 거부한다",
              refused == [True, True, True])
        import subprocess
        # 임시 저장소는 실행 환경(전역 git 설정·훅·GIT_* 환경변수)에 안 흔들리게 따로 꾸린다. git 이 없거나 멈추면 죽지 않고 FAIL 한다
        genv = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        genv.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
                     "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})

        def git(*a):
            try:
                return subprocess.run(["git", *a], capture_output=True, text=True, timeout=60, env=genv).returncode == 0
            except (OSError, subprocess.SubprocessError):
                return False

        grepo, gwt, plain = os.path.join(d, "g-repo"), os.path.join(d, "g-wt"), os.path.join(d, "plain")
        os.makedirs(plain)
        made = (git("init", "-q", grepo) and git("-C", grepo, "commit", "-q", "--allow-empty", "-m", "x")
                and git("-C", grepo, "worktree", "add", "-q", "--detach", gwt))
        saved_env, saved_cwd = dict(os.environ), os.getcwd()
        script_dir = os.path.dirname(os.path.abspath(__file__))
        try:
            for k in [k for k in os.environ if k.startswith("GIT_")]:
                os.environ.pop(k)
            os.environ["GIT_CEILING_DIRECTORIES"] = os.path.realpath(d)   # 임시 폴더가 다른 저장소 안에 있어도 위로 찾지 않는다
            in_wt, in_repo, outside = default_main_repo(gwt), default_main_repo(grepo), default_main_repo(plain)
            os.chdir(plain)                               # 인자 없는 기본값은 현재 폴더가 아니라 이 스크립트 폴더를 본다
            default_here, default_script = default_main_repo(), default_main_repo(script_dir)
            out_dm = os.path.join(d, "out_dm.json")
            rc_dm, saved_dm = run_main(["--qa-run", "run_q", "--orca-state", sp, "--projects-root", root,
                                        "--since", "2026-10-10T00:00:00Z", "--until", "2026-10-12T00:00:00Z",
                                        "--json", out_dm], out_dm)
        finally:
            os.chdir(saved_cwd)
            os.environ.clear()
            os.environ.update(saved_env)
        rp = os.path.realpath
        check("default_main_repo 는 워크트리에서도 메인 워크트리를 찾고, git 밖이면 None 이다",
              made and rp(in_wt or "/없음") == rp(grepo) and rp(in_repo or "/없음") == rp(grepo) and outside is None)
        check("main 은 --main-repo 를 그대로 쓰고, 없으면 이 스크립트가 든 저장소를 찾는다(현재 폴더와 상관없다)",
              (saved.get("orchestrator_dirs") or {}).get("main_repo") == main_repo
              and (saved.get("orchestrator_dirs") or {}).get("tree") == tree
              and default_here == default_script
              and rc_dm == 0 and (saved_dm.get("orchestrator_dirs") or {}).get("main_repo") == default_script)
        check("qa_worker_marks 는 표지가 없으면 (None, None) 이다", qa_worker_marks("그냥 일") == (None, None))
    # ── 측정 지표: Sonnet 캐시 읽기 단가 · Poll 만 부른 응답 · 읽기만 한 스크립트 연속 · 같은 Read 반복 ──────────
    check("Sonnet 5.5 단가가 공식 가격표(입력 2 · 5분 쓰기 2.50 · 1시간 쓰기 4 · 캐시 읽기 0.10 · 출력 10)와 다르다",
          PRICE["claude-sonnet-5-5"] == {"inp": 2.0, "out": 10.0, "cr": 0.10, "c5": 2.5, "c1": 4.0})
    read_codes = ["const a = await $`cd /w && grep -n foo a.py | head -5`.text(); a",
                  "await Promise.all([file('/w/a.py').slice(1, 40), $`git -C /w log --oneline -3`.text()])",
                  "await $`sed -n 1,40p /w/a.md 2>&1; ls /w`.nothrow()", "await tools.Read({file_path: '/w/a'})"]
    write_codes = ["await edit('/w/a.py', 'x', 'y')", "await write('/w/a.md', 'x')",
                   "await $`cd /w && python3 x.py --selftest`", "await $`sed -i s/a/b/ /w/a.py`",
                   "await $`grep x /w/a > /w/out.txt`", "await $`flutter test test/x`", "const n = 1 + 1; n",
                   "await $`git -C /w commit -qm x`", "await $`git -C /w branch -D old`",
                   "await tools.Agent({prompt: 'x'})"]
    check("읽기·검색·git 조회만 한 스크립트를 읽기로 보지 않았다",
          [script_is_read_only(c) for c in read_codes] == [True] * len(read_codes))
    check("edit·write·테스트 실행·파일로 내보내기·git 쓰기·에이전트·읽은 것 없는 스크립트를 읽기로 봤다",
          [script_is_read_only(c) for c in write_codes] == [False] * len(write_codes))
    with tempfile.TemporaryDirectory() as d:
        root = os.path.join(d, "projects")
        od = project_dir(root, "/w/sh")
        os.makedirs(os.path.join(od, "SH", "subagents"))
        n = [0]

        def resp(mid, tools_, text=None, model="claude-opus-5-5"):
            content = [{"type": "text", "text": text}] if text else []
            for name, inp in tools_:
                n[0] += 1
                content.append({"type": "tool_use", "id": f"tu{n[0]}", "name": name, "input": inp})
            return {"type": "assistant", "timestamp": "2026-12-09T01:00:01Z", "effort": "high",
                    "message": {"id": mid, "model": model, "content": content,
                                "usage": {"input_tokens": 1, "output_tokens": 10, "cache_read_input_tokens": 100000,
                                          "cache_creation_input_tokens": 0}}}

        def res(tid, body):
            return {"type": "user", "timestamp": "2026-12-09T01:00:02Z",
                    "message": {"content": [{"type": "tool_result", "tool_use_id": tid, "content": body}]}}

        R = ("REPL", {"code": "await $`grep -n a /w/x`.text()"})
        E = ("REPL", {"code": "await edit('/w/x', 'a', 'b')"})
        P = ("Poll", {})
        rows_ = [{"type": "user", "timestamp": "2026-12-09T01:00:00Z", "message": {"content": "--run run_s 조사"}},
                 *[resp(f"orc{i}", [("Bash", {"command": "orca orchestration check --run run_s"})]) for i in range(5)],
                 resp("r1", [R, P]), resp("p1", [P]), resp("r2", [R]),          # 연속 둘(사이의 Poll 은 끊지 않는다)
                 resp("e1", [E]), resp("r3", [R]), resp("t1", [], text="끝"),    # 끊긴 뒤 하나뿐인 읽기는 연속이 아니다
                 resp("p2", [P])]
        with open(os.path.join(od, "SH.jsonl"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(json.dumps(x, ensure_ascii=False) for x in rows_))
        # 하위 에이전트: 같은 파일·같은 범위·같은 내용 두 번(반복 1) · 범위가 다른 읽기 · 내용이 바뀐 읽기(반복 아님)
        sub_ = [{"type": "user", "timestamp": "2026-12-09T01:00:00Z", "message": {"content": "읽기"}},
                resp("s1", [("Read", {"file_path": "/w/a.md"})], model="claude-sonnet-5-5"), res("tu" + str(n[0]), "같은 내용"),
                resp("s2", [("Read", {"file_path": "/w/a.md"})], model="claude-sonnet-5-5"), res("tu" + str(n[0]), "같은 내용"),
                resp("s3", [("Read", {"file_path": "/w/a.md", "offset": 5})], model="claude-sonnet-5-5"),
                res("tu" + str(n[0]), "같은 내용"),
                resp("s4", [("Read", {"file_path": "/w/b.md"})], model="claude-sonnet-5-5"), res("tu" + str(n[0]), "처음"),
                resp("s5", [("Read", {"file_path": "/w/b.md"})], model="claude-sonnet-5-5"), res("tu" + str(n[0]), "바뀜")]
        with open(os.path.join(od, "SH", "subagents", "agent-r.jsonl"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(json.dumps(x, ensure_ascii=False) for x in sub_))
        with open(os.path.join(od, "SH", "subagents", "agent-r.meta.json"), "w", encoding="utf-8") as fh:
            json.dump({"agentType": "general-purpose", "description": "읽기"}, fh)
        srep = report({"id": "s", "orca_run": "run_s", "orchestrator": {"main_repo": "/w/sh"}, "bundles": []},
                      _ts("2026-12-09T00:00:00Z"), _ts("2026-12-10T00:00:00Z"), root)
        osh = (srep.get("turn_shapes") or {}).get("오케스트레이터: 그 밖") or {}
        by = read_session(os.path.join(od, "SH.jsonl"), _ts("2026-12-09T00:00:00Z"), _ts("2026-12-10T00:00:00Z"))["by"]
        check(f"Poll 만 부른 응답을 역할별로 세고 그 환산을 냈다(REPL 과 같이 부른 응답은 빼고): {osh}",
              osh.get("poll_only_responses") == 2 and abs(osh.get("poll_only_usd", 0) - round(usd(by["p1"]) + usd(by["p2"]), 4)) < 1e-9)
        check(f"읽기만 한 스크립트가 연달아 이어진 응답(사이의 Poll 은 잇는다)을 세고, 끊긴 뒤 하나뿐인 읽기는 세지 않았다: {osh}",
              osh.get("read_chain_responses") == 2 and osh.get("read_chain_runs") == 1 and osh.get("read_script_responses") == 3
              and abs(osh.get("read_chain_usd", 0) - round(usd(by["r1"]) + usd(by["r2"]), 4)) < 1e-9)
        rall = (srep.get("reads") or {}).get("total") or {}
        check(f"같은 Read 반복을 run_metrics 와 같은 규칙(같은 경로·범위·내용)으로 세지 않았다: {rall}",
              rall.get("calls") == 5 and rall.get("repeat_calls") == 1 and rall.get("repeat_result_bytes") == len("같은 내용".encode())
              and rall.get("top_repeat_paths") == [("/w/a.md", len("같은 내용".encode()))])
        check(f"같은 Read 반복을 역할별로 나누지 않았다: {sorted(((srep.get('reads') or {}).get('by_role') or {}).keys())}",
              sum(v.get("repeat_calls", 0) for v in ((srep.get("reads") or {}).get("by_role") or {}).values()) == 1)
        smd = render_md(srep)
        check("응답 모양·같은 Read 반복 표를 그리지 않았다", "Poll 만 부른 응답" in smd and "같은 Read 반복" in smd)
        su = (srep["sessions"][0] if srep.get("sessions") else {}).get("usage") or {}
        check(f"세션 줄이 그 세션과 하위 에이전트의 응답 모양·같은 Read 반복을 묶음별 비교용으로 싣지 않았다: {su}",
              su.get("poll_only_responses") == 2 and su.get("read_chain_responses") == 2 and su.get("read_chain_runs") == 1
              and su.get("read_calls") == 5 and su.get("repeat_read_calls") == 1 and su.get("responses") == 17)
    if len(ran) != EXPECTED_CHECKS:
        fails.append(f"확인이 {len(ran)}건 돌았다 — 정확히 {EXPECTED_CHECKS}건이어야 한다")
        print(f"  FAIL 확인 수 {len(ran)} ≠ {EXPECTED_CHECKS}")
    print(("[usage_report] selftest PASS" if not fails else f"[usage_report] selftest FAIL {len(fails)}건") + f" ({len(ran)}건 돎)")
    return 1 if fails else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="usage_report.py", description="develop-batch·qa-batch 회차 사용량 측정")
    ap.add_argument("--round", help="develop-batch 회차 명세(round.json) 절대경로")
    ap.add_argument("--subagent-attribution", choices=("window", "description"), default="window",
                    help="--round 하위 에이전트 귀속: 시간 창(기본) 또는 설명의 회차 날짜·묶음 표지로 확정한 것만")
    ap.add_argument("--qa-run", help="qa-batch 회차의 Orca Run id(run_…) — Run 상태 파일에서 묶음 워크트리·회차 트리를 읽는다")
    ap.add_argument("--orca-state", help="Run 상태 파일 경로(기본: ~/.cache/qa-batch/orca/<run>.json)")
    ap.add_argument("--main-repo", help="qa 오케스트레이터가 돈 메인 레포(기본: 이 스크립트가 든 레포의 메인 워크트리 — 스킬을 레포 밖에 설치했으면 꼭 준다)")
    ap.add_argument("--cases", type=int, help="qa 회차의 케이스 수(주면 케이스당 환산을 낸다)")
    ap.add_argument("--since", help="ISO 시각(기본: 회차 created_at · qa 는 Run 을 만든 시각)")
    ap.add_argument("--until", help="ISO 시각(기본: 지금)")
    ap.add_argument("--orchestrator", action="append", help="오케스트레이터 세션 JSONL(주면 자동 판정 대신 이것만 쓴다)")
    ap.add_argument("--projects-root", default=os.path.expanduser("~/.claude/projects"))
    ap.add_argument("--json", help="결과 JSON 을 쓸 경로")
    ap.add_argument("--baseline", help="비교할 이전 결과 JSON")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if bool(a.round) == bool(a.qa_run):
        ap.error("--round(develop-batch)와 --qa-run(qa-batch) 가운데 하나만 준다")
    if a.subagent_attribution == "description" and not a.round:
        ap.error("설명 귀속은 --round 와 함께만 쓴다")
    if a.qa_run:
        sp = a.orca_state or os.path.join(QA_STATE_DIR, a.qa_run + ".json")
        try:
            with open(sp, encoding="utf-8") as fh:
                state = json.load(fh)
        except (OSError, ValueError) as e:
            ap.error(f"Run 상태 파일을 못 읽었다: {sp} ({e})")
        if not isinstance(state, dict) or state.get("run_id") != a.qa_run:
            ap.error(f"Run 상태 파일의 run_id 가 {a.qa_run} 가 아니다: {sp}")
        rnd = qa_round_from_state(state, a.main_repo or default_main_repo())
        rnd["cases"] = a.cases
        rnd["since_from_run"] = not a.since
    else:
        rnd = json.load(open(a.round, encoding="utf-8"))
    since = _ts(a.since or rnd.get("created_at"))
    until = _ts(a.until) if a.until else _dt.datetime.now(_dt.timezone.utc)
    if since is None or until is None:
        ap.error("--since·--until 을 읽지 못했다(ISO 시각)")
    rep = report(rnd, since, until, a.projects_root, a.orchestrator, a.subagent_attribution)
    base = json.load(open(a.baseline, encoding="utf-8")) if a.baseline else None
    print(render_md(rep, base))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(rep, fh, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
