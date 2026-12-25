#!/usr/bin/env python3
"""verify_roles — qa-batch 역할별 모델·effort 정본(roles.json)이 실제로 쓰이는 자리와 맞는지 본다.

왜 있나. 역할마다 모델과 effort 가 열두 곳 넘게 흩어져 있었다(SKILL.md 단계 표·Orca 절의 산문, 에이전트 정의
frontmatter 일곱 곳, usage_report.py 의 손일 규칙). 서로 맞는지 보는 검사가 하나도 없어서, 한 자리만 고치면
나머지는 조용히 옛 값으로 남는다(별칭은 새 모델을 가리키는데 Orca 플래그만 옛 모델에 박혀 있는 식이다).
그래서 값을 roles.json 한 곳에 적고, 이 스크립트가 나머지 자리를 그 정본과 대조한다.

  대조 일곱 가지:
    schema       roles.json 꼴 — 필수 역할·필수 칸·허용 값·cross_check. 이게 깨지면 나머지 여섯은 돌지 않는다
    frontmatter  에이전트 정의(.claude/agents/*.md) 머리의 model·effort 가 roles.json 의 model_alias·effort 와 같다.
                 호출 인자로 effort 를 주는 역할(effort_via: call)은 model 만 본다 — effort 는 정의가 아니라 호출이 정한다
    table        SKILL.md 의 «<!-- roles:begin -->» 와 «<!-- roles:end -->» 사이 표가 roles.json 과 같다.
                 표 모양은 정하지 않는다 — 한 줄 안에서 역할 이름(역할 키·에이전트 이름·doc_labels)과
                 model·effort 짝이 함께 나오면 그 짝이 그 역할 값과 같아야 하고, skill_table 이 true 인 역할은
                 표 어딘가에 제 값으로 나와야 한다. 표지가 없으면 «표지 없음» 으로 실패한다
    pairing      별칭(opus·sonnet)과 고정 id(claude-opus-5-5 등)의 계열이 같고, 고정 id 가 usage_report.py 단가표에 있다
    usage        usage_report.py 의 손일 규칙(on_general_rule)이 roles.json 손일 역할의 별칭·effort 와 같다
    calls        호출 인자로 effort 를 주는 역할(effort_via: call)의 호출 자리가 그 값을 적는다. 모델까지 호출로 덮는 역할
                 (model_via: call — 계획-테스트 대조 검증자를 Opus 로)은 그 자리에 model 인자도 있어야 한다. 스킬·에이전트 문서
                 (.claude/skills/**/*.md · .claude/agents/*.md)에서 `effort: "<값>"` 이 그 역할의 doc_labels 와
                 같은 줄이나 CALL_WINDOW 줄 위 안에 나오면 호출 자리로 읽는다. 그 값이 roles.json 과 같아야 하고,
                 찾은 자리는 전부 call_sites 의 파일에 있어야 하며, 파일마다 찾은 자리 수가 call_sites 에 적은 수와
                 같아야 한다(자리가 둘인 파일에서 하나만 지워도 빨갛다)
                 (수용조건 대조 검증자 ac_verifier 가 첫 역할이고,
                 서버 탓 반증 검증자 server_refute_verifier 가 둘째다. 두 역할의 doc_labels 는 서로 겹치지 않아야
                 한다. 겹치면 한 자리를 두 역할이 다 읽어 call_sites 에 없다고 빨개진다)
    mix          교차 검증 짝(같은 대상을 격리 에이전트 두 명 이상이 볼 때)에 Opus 와 Sonnet 을 한 명 이상씩 둔다는 규칙이
                 자리마다 적혀 있다. roles.json 의 cross_check 에 규칙 문장(anchor)과 그 문장이 있는
                 파일·개수(sites)를 적는다. ① 스킬·에이전트 문서에서 찾은 문장 수가 파일마다 sites 와 같고(다른 파일에 있으면
                 빨갛다) ② 문장의 위아래 MIX_WINDOW 줄 안에 호출 인자 `model: "opus"` 가 있고 ③ 검증자 여럿을 띄우는 문장
                 (인원 낱말 — 정족수만큼·2명·3인·≥2·둘·셋 — 이 있는 줄과 그 위아래 한 줄 안에 검증자 이름과 띄우는 동사가
                 함께 있는 문장) 근처에 규칙 문장이 있어야 한다. 표의 줄에 있는 규칙 문장은 같은 줄에서 model: "opus" 를 찾는다.
                 원장과 진행판은 검증자 모델을 기록하지 않아서, 띄우는 지시문 쪽을 잠근다

  사용:
    verify_roles.py [--root <트리>] [--check schema|frontmatter|table|pairing|usage|calls|mix ...] [--json]
    verify_roles.py --selftest

  exit: 0 전부 맞다 · 1 어긋난 곳이 있다 · 2 사용법
  ⚠️ 이 스크립트는 아무 파일도 고치지 않는다. 어긋나면 어느 쪽이 맞는지 사람이 정한다(값 변경은 사용자 승인 뒤).
"""
from __future__ import annotations

import argparse
import ast
import copy
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
ROLES_REL = ".claude/skills/qa-batch/roles.json"
SKILL_REL = ".claude/skills/qa-batch/SKILL.md"
USAGE_REL = ".claude/skills/develop-batch/scripts/usage_report.py"

SCHEMA_VERSION = 1
# orca_batch.py 가 읽는 두 역할(diagnose·fix)을 포함해 지금 qa-batch 가 띄우는 역할 전부. 하나라도 빠지면 실패다.
REQUIRED_ROLES = ("diagnose", "fix", "prescan", "regression_test", "scenario_author", "device_verifier",
                  "isolated_verifier", "ac_verifier", "server_refute_verifier", "handwork", "triage")
# 호출 인자로 effort 를 주기로 사람이 정한 역할. 이 역할을 정의 값 역할로 되돌리면 calls 가 볼 역할이 없어져 문서의 낡은
#   호출 인자가 어떤 대조에도 안 걸린다. 바꾸려면 이 목록도 사람이 고친다.
#   ac_verifier 와 server_refute_verifier 가 그 역할이다.
REQUIRED_CALL_ROLES = ("ac_verifier", "server_refute_verifier")
RUNTIMES = ("orca", "agent", "general")
ALIASES = ("opus", "sonnet", "haiku", "fable", "inherit")
EFFORTS = ("low", "medium", "high", "xhigh", "max", "inherit")
EFFORT_VIA = ("definition", "call")   # 칸이 없으면 definition — 정의 frontmatter 의 effort 로 뜬다
ROLE_KEYS_REQUIRED = ("runtime", "model", "model_alias", "effort", "agent_file", "stages", "skill_table",
                      "decided_by", "decided_on", "note")
ROLE_KEYS_OPTIONAL = ("doc_labels", "usage_rule", "effort_via", "model_via", "call_sites", "inprocess_fallback")
MARK_BEGIN = "<!-- roles:begin -->"
MARK_END = "<!-- roles:end -->"
CHECKS = ("schema", "frontmatter", "table", "pairing", "usage", "calls", "mix")
PAIR_GAP = 40   # 모델 낱말과 effort 낱말 사이가 이만큼(글자) 안이면 한 짝으로 읽는다
# 호출 자리를 찾는 문서. 스킬과 에이전트 정의가 Agent 호출을 적는 곳은 이 둘뿐이다.
CALL_SCAN_GLOBS = (".claude/skills/**/*.md", ".claude/agents/*.md")
CALL_WINDOW = 2   # effort 줄에서 이만큼 위 줄까지 역할 이름(doc_labels)을 찾는다 — 문장이 줄을 넘겨 이어진다
_CALL_EFFORT = re.compile(r'effort:\s*"(low|medium|high|xhigh|max)"')
# 그 호출의 모델 인자 — effort 인자 바로 앞에 쉼표나 가운뎃점 하나로 붙은 것만 인정한다(`model: "opus"`, `effort: "high"`).
#   글자 수 창으로 보면 «`model: "opus"` 없이 `effort: …`» 같은 부정문이나 바로 앞 다른 호출의 인자가 가려 준다
#   이음은 쉼표 · 가운뎃점 · «과·와·및» 하나다. effort 뒤에 붙여 적은 꼴(`effort: "high"`, `model: "opus"`)도 같은 호출로 본다
#   («과» 로 이은 꼴을 놓치거나 거짓 빨강으로 잡던 것)
_CALL_JOIN = r'`?\s*(?:[,·]|과|와|및)\s*`?'
_CALL_MODEL_JOIN = re.compile(r'model:\s*"(opus|sonnet|haiku|fable)"' + _CALL_JOIN + r'\s*$')
_CALL_MODEL_AFTER = re.compile(_CALL_JOIN + r'model:\s*"(opus|sonnet|haiku|fable)"')
# mix 대조(교차 검증 짝에 Opus 와 Sonnet 을 함께 둔다)
CROSS_KEYS = ("anchor", "sites", "decided_by", "decided_on", "note")
MIX_WINDOW = 3   # 규칙 문장과 `model: "opus"`, 띄우는 문장과 규칙 문장이 이만큼(줄) 안에 있어야 한 자리로 본다
_MIX_OPUS_ARG = re.compile(r'model:\s*"opus"')
_MIX_VERIFIER = re.compile(r"(?<![A-Za-z0-9_-])(isolated-adversarial-verifier|runtime-qa-verifier)(?![A-Za-z0-9_-])"
                           r"|격리 검증자|격리 서브에이전트|격리 에이전트")
# 인원 낱말. «3인»·«둘»·«셋까지» 를 못 읽으면 교차 검증 자리를 놓친다
# «2명을·2명이» 처럼 조사가 붙은 꼴도 읽는다. «인» 만 뒤 글자를 본다(«2인분» 같은 낱말을 거른다).
#   «둘째·셋째·리셋·둘 다» 는 인원이 아니다(N6)
_MIX_MANY = re.compile(r"정족수만큼|≥\s?[2-9]|(?<![0-9])[2-9]\s?명|(?<![0-9])[2-9]\s?인(?![가-힣])|두 명|세 명|여러 명"
                       r"|둘(?!\s?다|째)|(?<!리)셋(?!\s?다|째)|여럿|네 명|다섯 명|(?<![0-9])[1-9][0-9]\s?명")
_MIX_SPAWN = re.compile(r"스폰|띄운|띄워|띄우|동시에|부른다|불러|(?:둘|셋|여럿|[2-9]\s?명)에게")
MIX_SPAN = 1     # 띄우는 문장: 인원 낱말이 있는 줄의 위아래 이만큼 안에 검증자 이름과 띄우는 동사가 있으면 한 문장으로 본다

_MODEL_ID = re.compile(r"^claude-(opus|sonnet|haiku|fable)-\d+(?:-\d+)*$")
_MODEL_TOKEN = re.compile(r"(?<![A-Za-z0-9_.-])(claude-(?:opus|sonnet|haiku|fable)-\d+(?:-\d+)*|opus|sonnet|haiku|fable)"
                          r"(?![A-Za-z0-9_-])", re.I)
# effort 낱말은 소문자만 읽는다 — 표에는 심각도 «HIGH 0» 같은 대문자 낱말이 섞여 있다.
_EFFORT_TOKEN = re.compile(r"(?<![A-Za-z0-9_-])(xhigh|high|medium|low|max)(?![A-Za-z0-9_-])")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def eprint(*a):
    print(*a, file=sys.stderr)


def read_text(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError):
        return None


def load_json(path):
    text = read_text(path)
    if text is None:
        return None, f"{path} 를 못 읽었다"
    try:
        return json.loads(text), None
    except json.JSONDecodeError as exc:
        return None, f"{path} 가 JSON 이 아니다: {exc}"


# ---------------------------------------------------------------- 순수 판정 — roles.json 꼴
def _is_str(v, empty_ok=False):
    return isinstance(v, str) and (empty_ok or bool(v.strip()))


def schema_problems(doc, root):
    """roles.json 이 정본 꼴인가. 여기서 걸리면 나머지 대조는 기준이 없어 돌지 않는다."""
    if not isinstance(doc, dict):
        return ["roles.json 최상위가 객체가 아니다"]
    probs = []
    if doc.get("schema_version") != SCHEMA_VERSION:
        probs.append(f"schema_version 이 {SCHEMA_VERSION} 이 아니다: {doc.get('schema_version')!r}")
    roles = doc.get("roles")
    if not isinstance(roles, dict) or not roles:
        return probs + ["역할이 0개다(roles 가 비었다) — 정본이 없으면 대조할 기준도 없다"]
    for k in REQUIRED_CALL_ROLES:
        if isinstance(roles.get(k), dict) and roles[k].get("effort_via") != "call":
            probs.append(f"{k}: 호출 인자로 effort 를 주는 역할(effort_via: call)이어야 한다 — 정의 값으로 되돌렸으면 "
                         f"verify_roles.py 의 REQUIRED_CALL_ROLES 도 사람이 고치고, 문서의 호출 인자도 같이 걷어낸다")
    probs += cross_check_schema_problems(doc.get("cross_check"), root)
    for k in REQUIRED_ROLES:
        if k not in roles:
            probs.append(f"필수 역할 {k} 가 없다 — qa-batch 가 이 역할을 띄운다(지웠으면 verify_roles.py 의 REQUIRED_ROLES 도 사람이 고친다)")
    for k, r in roles.items():
        if not isinstance(r, dict):
            probs.append(f"{k}: 역할 값이 객체가 아니다")
            continue
        for key in ROLE_KEYS_REQUIRED:
            if key not in r:
                probs.append(f"{k}: 필수 칸 {key} 가 없다")
        unknown = sorted(set(r) - set(ROLE_KEYS_REQUIRED) - set(ROLE_KEYS_OPTIONAL))
        if unknown:
            probs.append(f"{k}: 모르는 칸 {unknown} — 오타면 고치고, 새 칸이면 verify_roles.py 의 칸 목록에 더한다")
        if r.get("runtime") not in RUNTIMES:
            probs.append(f"{k}: runtime 은 {'·'.join(RUNTIMES)} 가운데 하나다: {r.get('runtime')!r}")
        if r.get("model_alias") not in ALIASES:
            probs.append(f"{k}: model_alias 는 {'·'.join(ALIASES)} 가운데 하나다: {r.get('model_alias')!r}")
        if r.get("effort") not in EFFORTS:
            probs.append(f"{k}: effort 는 {'·'.join(EFFORTS)} 가운데 하나다: {r.get('effort')!r}")
        if "model" in r and r["model"] is not None and not _is_str(r["model"]):
            probs.append(f"{k}: model 은 고정 id 문자열이거나 null 이다")
        af = r.get("agent_file")
        if af is not None:
            if not _is_str(af) or os.path.isabs(af):
                probs.append(f"{k}: agent_file 은 레포 기준 상대경로 문자열이거나 null 이다: {af!r}")
            elif not os.path.isfile(os.path.join(root, af)):
                probs.append(f"{k}: agent_file 이 없다: {af}")
        if r.get("runtime") == "general" and af:
            probs.append(f"{k}: general 은 정의 파일 없이 띄우는 일반 에이전트다 — agent_file 을 null 로 둔다")
        st = r.get("stages")
        if not isinstance(st, list) or not st or not all(_is_str(s) for s in st):
            probs.append(f"{k}: stages 는 단계 이름 문자열 배열이다(비면 안 된다)")
        if "skill_table" in r and not isinstance(r["skill_table"], bool):
            probs.append(f"{k}: skill_table 은 true·false 다")
        if "decided_by" in r and not _is_str(r["decided_by"]):
            probs.append(f"{k}: decided_by 가 비었다 — 누가 정했는지 적는다")
        if "decided_on" in r and not (isinstance(r["decided_on"], str) and _DATE.match(r["decided_on"])):
            probs.append(f"{k}: decided_on 은 YYYY-MM-DD 다: {r.get('decided_on')!r}")
        if "note" in r and not _is_str(r["note"]):
            probs.append(f"{k}: note 가 비었다 — 값의 출처·이력을 한 줄 적는다")
        if "doc_labels" in r and not (isinstance(r["doc_labels"], list) and all(_is_str(x) for x in r["doc_labels"])):
            probs.append(f"{k}: doc_labels 는 문자열 배열이다")
        if "usage_rule" in r and not _is_str(r["usage_rule"]):
            probs.append(f"{k}: usage_rule 은 usage_report.py 의 함수 이름이다")
        probs += _call_role_problems(k, r, root)
        mv = r.get("model_via", "definition")
        if mv not in ("definition", "call"):
            probs.append(f"{k}: model_via 는 definition·call 가운데 하나다: {mv!r}")
        elif mv == "call" and not _via_call(r):
            probs.append(f"{k}: model_via: call 은 effort_via: call 인 역할에만 둔다 — 호출 자리를 call_sites 로 대조해야 모델도 본다")
        if "inprocess_fallback" in r:
            # Orca 워커는 worker-start --role 이 roles.json 값으로 띄우고 정의 frontmatter 는 인프로세스로 뜰 때만 걸린다.
            # 그래서 같은 정의를 쓰는 Orca 역할끼리 effort 가 다르면, 정의가 맞출 역할 하나를 이 칸으로 고른다.
            if r["inprocess_fallback"] is not True:
                probs.append(f"{k}: inprocess_fallback 은 true 만 적는다(아니면 칸을 뺀다): {r['inprocess_fallback']!r}")
            if r.get("runtime") != "orca":
                probs.append(f"{k}: inprocess_fallback 은 Orca 역할(runtime orca)에만 둔다 — 인프로세스 역할은 정의 값으로 뜬다")
    by_file = {}
    for k, r in roles.items():
        if isinstance(r, dict) and _is_str(r.get("agent_file")):
            by_file.setdefault(r["agent_file"], []).append(k)
    for af, ks in sorted(by_file.items()):
        # 호출 인자로 모델을 덮는 역할(model_via: call)은 정의의 모델을 쓰지 않으므로 별칭 대조에서 뺀다
        # 대체용이 아닌 Orca 역할도 뺀다. worker-start 가 roles.json 의 모델로 띄우고 정의 frontmatter 는 인프로세스 대체용
        #   역할 값만 따른다(진단 Opus high · 수정 Sonnet high 로 같은 정의의 두 역할 모델이 갈렸다)
        aliases = {roles[k].get("model_alias") for k in ks
                   if not _model_via_call(roles[k]) and not _orca_not_fallback(roles, k)}
        if len(aliases) > 1:
            probs.append(f"같은 정의 파일({af})을 쓰는 역할 {ks} 의 별칭이 다르다 — frontmatter 하나로는 둘 다 맞출 수 없다")
            continue
        # 호출 인자로 effort 를 주는 역할은 정의의 effort 를 쓰지 않으므로 같은 파일을 써도 값이 달라도 된다.
        defined = [k for k in ks if not _via_call(roles[k])]
        efforts = {roles[k].get("effort") for k in defined}
        fallback = [k for k in defined if roles[k].get("inprocess_fallback") is True]
        if len(fallback) > 1:
            probs.append(f"같은 정의 파일({af})에 inprocess_fallback 역할이 {fallback} 둘 이상이다 — 정의가 맞출 역할은 하나다")
            continue
        if (len(efforts) > 1 and len(fallback) == 1
                and all(roles[k].get("runtime") == "orca" for k in defined)):
            continue   # Orca 역할은 roles.json 값으로 뜬다. 정의 effort 는 fallback 역할 값으로 frontmatter 대조가 본다
        if len(efforts) > 1:
            probs.append(f"같은 정의 파일({af})을 쓰는 역할 {defined} 의 effort 가 다르다 — frontmatter 하나로는 둘 다 맞출 수 "
                         f"없다(자리마다 값이 달라야 하면 한쪽을 effort_via: call 로 두고 call_sites 를 적는다. 모두 Orca 역할이면 "
                         f"정의가 맞출 하나에 inprocess_fallback: true 를 단다)")
    return probs


def cross_check_schema_problems(cc, root):
    """roles.json 의 cross_check 꼴. 교차 검증 규칙을 잠그는 정본이라 없으면 빨갛다."""
    if not isinstance(cc, dict):
        return ["cross_check 가 없다(또는 객체가 아니다) — 교차 검증 짝에 Opus 와 Sonnet 을 함께 둔다는 규칙의 문장과 자리를 적는다"]
    probs = [f"cross_check: 필수 칸 {k} 가 없다" for k in CROSS_KEYS if k not in cc]
    unknown = sorted(set(cc) - set(CROSS_KEYS))
    if unknown:
        probs.append(f"cross_check: 모르는 칸 {unknown}")
    if "anchor" in cc and not _is_str(cc["anchor"]):
        probs.append("cross_check: anchor 는 규칙 문장 조각(비지 않은 문자열)이다")
    sites = cc.get("sites")
    if "sites" in cc:
        if not (isinstance(sites, dict) and sites):
            probs.append("cross_check: sites 는 {레포 기준 상대경로: 규칙 문장 수} 객체다(비면 안 된다)")
        else:
            for f, n in sites.items():
                if not _is_str(f) or os.path.isabs(f) or not os.path.isfile(os.path.join(root, f)):
                    probs.append(f"cross_check: sites 의 파일이 없다(또는 절대경로다): {f}")
                if not (isinstance(n, int) and not isinstance(n, bool) and n >= 1):
                    probs.append(f"cross_check: sites 의 {f} 문장 수는 1 이상의 정수다: {n!r}")
    if "decided_by" in cc and not _is_str(cc["decided_by"]):
        probs.append("cross_check: decided_by 가 비었다")
    if "decided_on" in cc and not (isinstance(cc["decided_on"], str) and _DATE.match(cc["decided_on"])):
        probs.append(f"cross_check: decided_on 은 YYYY-MM-DD 다: {cc.get('decided_on')!r}")
    if "note" in cc and not _is_str(cc["note"]):
        probs.append("cross_check: note 가 비었다")
    return probs


def _via_call(r):
    return isinstance(r, dict) and r.get("effort_via") == "call"


def _model_via_call(r):
    return isinstance(r, dict) and r.get("model_via") == "call"


def _orca_not_fallback(roles, k):
    """정의 effort 를 대조하지 않을 Orca 역할인가 — 같은 정의를 쓰는 다른 Orca 역할이 인프로세스 대체용으로 정해졌을 때."""
    r = roles.get(k)
    if not isinstance(r, dict) or r.get("runtime") != "orca" or r.get("inprocess_fallback") is True:
        return False
    return any(o is not r and isinstance(o, dict) and o.get("agent_file") == r.get("agent_file")
               and o.get("runtime") == "orca" and o.get("inprocess_fallback") is True for o in roles.values())


def _call_role_problems(k, r, root):
    """effort_via·call_sites 칸의 꼴. call 역할은 정의를 덮어 쓰는 것이라 정의·자리 목록·찾을 이름이 다 있어야 한다."""
    probs = []
    via = r.get("effort_via", "definition")
    if via not in EFFORT_VIA:
        return [f"{k}: effort_via 는 {'·'.join(EFFORT_VIA)} 가운데 하나다: {via!r}"]
    sites = r.get("call_sites")
    if via != "call":
        if "call_sites" in r:
            probs.append(f"{k}: call_sites 는 effort_via: call 인 역할에만 둔다 — 정의 값으로 뜨는 역할은 호출 자리를 대조하지 않는다")
        return probs
    if r.get("runtime") != "agent":
        probs.append(f"{k}: effort_via: call 은 정의가 있는 인프로세스 에이전트(runtime agent)에만 쓴다: {r.get('runtime')!r}")
    if not _is_str(r.get("agent_file")):
        probs.append(f"{k}: effort_via: call 은 정의의 effort 를 호출 인자로 덮는 것이다 — agent_file 이 있어야 한다"
                     f"(정의가 없으면 runtime general 이다)")
    if r.get("effort") == "inherit":
        probs.append(f"{k}: effort_via: call 인데 effort 가 inherit 이다 — 호출에 넘길 값을 적는다")
    if not (isinstance(r.get("doc_labels"), list) and any(_is_str(x) for x in r["doc_labels"])):
        probs.append(f"{k}: effort_via: call 은 호출 자리를 doc_labels 로 찾는다 — doc_labels 가 비었다")
    if not (isinstance(sites, dict) and sites and all(_is_str(s) for s in sites)):
        probs.append(f"{k}: effort_via: call 은 call_sites 가 있어야 한다 — {{레포 기준 상대경로: 그 파일의 호출 자리 수}} 객체다")
        return probs
    for s, n in sites.items():
        if os.path.isabs(s) or not os.path.isfile(os.path.join(root, s)):
            probs.append(f"{k}: call_sites 의 파일이 없다(또는 절대경로다): {s}")
        if not (isinstance(n, int) and not isinstance(n, bool) and n >= 1):
            probs.append(f"{k}: call_sites 의 {s} 자리 수는 1 이상의 정수다: {n!r}")
    return probs


# ---------------------------------------------------------------- 순수 판정 — 에이전트 정의 frontmatter
def parse_frontmatter(text):
    """`---` 로 둘러싼 머리의 맨 바깥 `키: 값` 만 읽는다. 주석 줄·들여쓴 하위 값은 건너뛴다. 닫히지 않으면 None."""
    lines = (text or "").splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    out = {}
    for ln in lines[1:]:
        if ln.strip() == "---":
            return out
        if not ln.strip() or ln.lstrip().startswith("#") or ln[:1].isspace():
            continue
        m = re.match(r"^([A-Za-z_][\w-]*)\s*:\s*(.*)$", ln)
        if m and m.group(1) not in out:
            v = re.split(r"\s+#", m.group(2), maxsplit=1)[0].strip().strip('"').strip("'")
            out[m.group(1)] = v
    return None


def frontmatter_problems(roles, root):
    probs, seen = [], 0
    for k, r in roles.items():
        af = r.get("agent_file")
        if not af:
            continue
        seen += 1
        text = read_text(os.path.join(root, af))
        if text is None:
            probs.append(f"{k}: 에이전트 정의를 못 읽었다: {af}")
            continue
        fm = parse_frontmatter(text)
        if fm is None:
            probs.append(f"{af}: frontmatter(맨 위 `---` 로 시작해 `---` 로 닫는 머리)를 못 읽었다")
            continue
        # model_via: call 은 calls 대조가 모델을 본다. 대체용이 아닌 Orca 역할은 worker-start 가 roles.json 모델로 띄운다
        fields = [] if (_model_via_call(r) or _orca_not_fallback(roles, k)) else [("model", r.get("model_alias"))]
        if not _via_call(r) and not _orca_not_fallback(roles, k):
            # call 역할의 effort 는 정의가 아니라 호출 자리가 정한다 — calls 대조가 본다.
            # 대체용이 아닌 Orca 역할은 worker-start 가 roles.json 값으로 띄우므로 정의 effort 를 보지 않는다.
            fields.append(("effort", r.get("effort")))
        for field, want in fields:
            got = fm.get(field)
            if got is None:
                probs.append(f"{af}: frontmatter 에 {field} 가 없다 — roles.json 의 {k} 는 {want}")
            elif got != want:
                probs.append(f"{af}: frontmatter {field}={got} 인데 roles.json 의 {k} 는 {want} — 둘 중 틀린 쪽을 고친다"
                             f"(값을 바꾸는 것이면 사용자 승인 뒤에 두 자리를 같이)")
    if seen == 0:
        probs.append("agent_file 을 가진 역할이 하나도 없다 — 대조할 정의가 없으면 이 대조는 꺼진 것이다")
    return probs


# ---------------------------------------------------------------- 순수 판정 — SKILL.md 역할 표
def marked_region(text):
    """표지 사이의 본문과 그 첫 줄 번호(1부터). 표지가 없거나 어긋나면 문제 목록."""
    lines = (text or "").splitlines()
    b = [i for i, ln in enumerate(lines) if MARK_BEGIN in ln]
    e = [i for i, ln in enumerate(lines) if MARK_END in ln]
    if not b and not e:
        return None, None, [f"SKILL.md 에 역할 표 표지가 없다(«{MARK_BEGIN}» … «{MARK_END}») — 단계 표를 두 표지 사이에 둔다"]
    if len(b) != 1 or len(e) != 1:
        return None, None, [f"역할 표 표지가 하나씩이어야 한다 — 시작 {len(b)}개 · 끝 {len(e)}개"]
    if e[0] <= b[0]:
        return None, None, ["끝 표지가 시작 표지보다 앞에 있다(또는 같은 줄이다)"]
    return "\n".join(lines[b[0] + 1:e[0]]), b[0] + 2, []


def scan_pairs(line):
    """한 줄에서 (모델 낱말 집합, effort) 짝을 읽는다. 모델 낱말이 이어지다 PAIR_GAP 글자 안에 effort 가 오면 한 짝이다."""
    toks = [(m.start(), m.end(), "model", m.group(1).lower()) for m in _MODEL_TOKEN.finditer(line)]
    toks += [(m.start(), m.end(), "effort", m.group(1)) for m in _EFFORT_TOKEN.finditer(line)]
    toks.sort()
    pairs, group, last_end = [], [], None
    for s, e, kind, val in toks:
        if kind == "model":
            if group and s - last_end > PAIR_GAP:
                group = []
            group.append(val)
            last_end = e
        else:
            if group and s - last_end <= PAIR_GAP:
                pairs.append((frozenset(group), val))
            group, last_end = [], None
    return pairs


def role_mentioned(line, key, role):
    """그 줄이 이 역할을 가리키나 — 역할 키(백틱 안이나 칸 하나 전부), 에이전트 이름, doc_labels."""
    k = re.escape(key)
    if re.search(r"`" + k + r"`", line) or re.search(r"\|\s*(?:\*\*)?" + k + r"(?:\*\*)?\s*\|", line):
        return True
    af = role.get("agent_file")
    if af:
        stem = re.escape(os.path.splitext(os.path.basename(af))[0])
        if re.search(r"(?<![A-Za-z0-9_-])" + stem + r"(?![A-Za-z0-9_-])", line):
            return True
    return any(lab and lab in line for lab in (role.get("doc_labels") or []))


_ROW_STAGE = re.compile(r"^\s*\|\s*\*{0,2}([0-9][0-9a-z.\-]*|B[0-9]+)(?=[\s*|])")


def mentioned_by_agent_only(line, key, role):
    """역할 키·doc_labels 없이 에이전트 이름으로만 가리켰나(정의를 함께 쓰는 역할이 둘 이상이면 이것만으로는 못 가른다)."""
    k = re.escape(key)
    if re.search(r"`" + k + r"`", line) or re.search(r"\|\s*(?:\*\*)?" + k + r"(?:\*\*)?\s*\|", line):
        return False
    return not any(lab and lab in line for lab in (role.get("doc_labels") or []))


def row_stage(line):
    """단계 표 줄의 첫 칸에 적힌 단계 이름(«**1 진단**» → 1, «**B5 격리검증**» → B5). 못 읽으면 None."""
    m = _ROW_STAGE.match(line or "")
    return m.group(1) if m else None


def pair_matches(pair, role):
    """짝의 effort 가 같고, 짝의 모델 낱말이 전부 그 역할의 고정 id 나 별칭인가."""
    models, effort = pair
    if effort != role.get("effort"):
        return False
    allowed = {str(role.get("model_alias") or "").lower()}
    if role.get("model"):
        allowed.add(str(role["model"]).lower())
    return bool(models) and set(models) <= allowed


def _fmt_role(r):
    return f"{r.get('model') or r.get('model_alias')}·{r.get('effort')}"


def _inherits(r):
    return r.get("effort") == "inherit" or r.get("model_alias") == "inherit"


def table_problems(roles, skill_text):
    region, start, probs = marked_region(skill_text)
    if probs:
        return probs
    covered, lines_with_pairs = set(), 0
    for i, line in enumerate(region.splitlines()):
        pairs = scan_pairs(line)
        if not pairs:
            continue
        lines_with_pairs += 1
        ln = start + i
        mentioned = [k for k, r in roles.items() if role_mentioned(line, k, r)]
        stage = row_stage(line)
        if stage is not None:
            # 정의를 함께 쓰는 역할(진단·수정)은 이름이 같다. 이름으로만 가리킨 역할은 그 줄의 단계가 맡은 단계일 때만 그 줄의 역할이다.
            mentioned = [k for k in mentioned if not mentioned_by_agent_only(line, k, roles[k])
                         or stage in (roles[k].get("stages") or [])]
        if not mentioned:
            probs.append(f"SKILL.md:{ln}: 어느 역할 줄인지 모르는데 model·effort 가 있다 — 역할 키(`{'`·`'.join(sorted(roles))}`)"
                         f"나 에이전트 이름을 그 줄에 적는다: {line.strip()[:100]}")
            continue
        for p in pairs:
            if not any(pair_matches(p, roles[k]) for k in mentioned):
                want = " · ".join(f"{k}={_fmt_role(roles[k])}" for k in mentioned if not _inherits(roles[k]))
                probs.append(f"SKILL.md:{ln}: {'/'.join(sorted(p[0]))}·{p[1]} 이 이 줄의 역할 값과 다르다 — roles.json 은 {want}")
        for k in mentioned:
            r = roles[k]
            if _inherits(r):
                continue
            if any(pair_matches(p, r) for p in pairs):
                covered.add(k)
            elif r.get("skill_table"):
                probs.append(f"SKILL.md:{ln}: {k} 를 가리키는 줄인데 그 값({_fmt_role(r)})이 없다 — 표를 roles.json 에 맞춘다")
    if lines_with_pairs == 0:
        probs.append("표지 사이에 model·effort 짝이 하나도 없다 — 표가 비었거나 꼴을 못 읽었다(대상을 못 찾은 것은 맞는 것이 아니다)")
    for k, r in roles.items():
        if r.get("skill_table") and not _inherits(r) and k not in covered:
            probs.append(f"표에 {k} 의 값({_fmt_role(r)})이 나오는 줄이 없다(skill_table: true)")
    return probs


# ---------------------------------------------------------------- 순수 판정 — 별칭·고정 id · usage_report
def _parse_py(text):
    try:
        return ast.parse(text or ""), None
    except SyntaxError as exc:
        return None, f"usage_report.py 를 파싱하지 못했다: {exc}"


def price_ids(usage_text):
    """usage_report.py 의 단가표(PRICE) 키 = 이 레포가 아는 고정 id."""
    tree, err = _parse_py(usage_text)
    if err:
        return None, err
    for n in tree.body:
        targets = n.targets if isinstance(n, ast.Assign) else ([n.target] if isinstance(n, ast.AnnAssign) else [])
        if any(isinstance(t, ast.Name) and t.id == "PRICE" for t in targets) and isinstance(n.value, ast.Dict):
            keys = {k.value for k in n.value.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}
            if keys:
                return keys, None
    return None, "usage_report.py 에서 단가표(PRICE)를 못 찾았다 — 고정 id 가 알려진 모델인지 못 본다"


def pairing_problems(roles, usage_text):
    probs = []
    ids, err = price_ids(usage_text) if usage_text is not None else (None, "usage_report.py 를 못 읽었다")
    if err:
        probs.append(err)
    for k, r in roles.items():
        alias, model = r.get("model_alias"), r.get("model")
        if r.get("runtime") == "orca" and not model:
            probs.append(f"{k}: orca 역할은 Orca 에 넘길 고정 id(model)가 있어야 한다 — 별칭만 주면 판이 바뀌어도 모른다")
        if not model:
            continue
        if alias == "inherit":
            probs.append(f"{k}: 별칭이 inherit 인데 고정 id({model})가 있다 — 둘 중 하나다")
            continue
        m = _MODEL_ID.match(str(model))
        if not m:
            probs.append(f"{k}: model {model!r} 은 고정 id 꼴(claude-<계열>-<판>)이 아니다")
            continue
        if m.group(1) != alias:
            probs.append(f"{k}: 고정 id {model} 은 {m.group(1)} 계열인데 별칭은 {alias} 다 — 같은 모델을 가리켜야 한다")
        if ids is not None and model not in ids:
            probs.append(f"{k}: 고정 id {model} 이 usage_report.py 단가표(PRICE)에 없다 — 오타이거나 단가표에 새 모델을 더해야 한다")
    return probs


def usage_rule_values(usage_text, fname):
    """손일 규칙 함수에서 `"<모델>" in …` 의 모델 낱말과 `effort == "<값>"` 의 값을 모은다."""
    tree, err = _parse_py(usage_text)
    if err:
        return None, err
    fn = next((n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == fname), None)
    if fn is None:
        return None, (f"usage_report.py 에 손일 규칙 함수 {fname} 가 없다 — 이름이 바뀌었으면 roles.json 의 usage_rule 을 "
                      f"같이 고친다")
    models, efforts = [], []
    for n in ast.walk(fn):
        if not (isinstance(n, ast.Compare) and len(n.ops) == 1):
            continue
        op, left, right = n.ops[0], n.left, n.comparators[0]
        if isinstance(op, ast.In) and isinstance(left, ast.Constant) and isinstance(left.value, str):
            models.append(left.value)
        if isinstance(op, ast.Eq):
            for a, b in ((left, right), (right, left)):
                if isinstance(a, ast.Name) and a.id == "effort" and isinstance(b, ast.Constant) and isinstance(b.value, str):
                    efforts.append(b.value)
    return (models, efforts), None


def usage_problems(roles, usage_text):
    if usage_text is None:
        return ["usage_report.py 를 못 읽었다"]
    ruled = [(k, r) for k, r in roles.items() if r.get("usage_rule")]
    if not ruled:
        return ["usage_rule 을 단 역할이 없다 — 손일 규칙과 대조할 정본이 없다(handwork 에 usage_rule 을 둔다)"]
    probs = []
    for k, r in ruled:
        vals, err = usage_rule_values(usage_text, r["usage_rule"])
        if err:
            probs.append(err)
            continue
        models, efforts = vals
        if len(models) != 1 or len(efforts) != 1:
            probs.append(f"{r['usage_rule']} 에서 모델 낱말 하나와 effort 값 하나를 못 읽었다(모델 {models} · effort {efforts}) — "
                         f"규칙 모양이 바뀌었으면 verify_roles.py 의 읽는 법도 같이 고친다")
            continue
        if models[0] != r.get("model_alias") or efforts[0] != r.get("effort"):
            probs.append(f"usage_report.py {r['usage_rule']} 는 {models[0]}·{efforts[0]} 를 규칙으로 세는데 roles.json 의 {k} 는 "
                         f"{r.get('model_alias')}·{r.get('effort')} 다")
    return probs


# ---------------------------------------------------------------- 순수 판정 — 호출 인자 자리(effort_via: call)
def call_hits(text, labels, window=CALL_WINDOW):
    """문서 한 편에서 `effort: "<값>"` 가운데 그 줄이나 window 줄 위 안에 역할 이름(labels)이 있는 것 → [(줄 번호, 값)]."""
    lines = (text or "").splitlines()
    hits = []
    for i, ln in enumerate(lines):
        for m in _CALL_EFFORT.finditer(ln):
            near = lines[max(0, i - window):i + 1]
            if any(lab and lab in w for w in near for lab in labels):
                hits.append((i + 1, m.group(1)))
    return hits


def scan_files(root):
    """호출 자리를 찾을 문서(레포 기준 상대경로, 정렬)."""
    out = set()
    for pat in CALL_SCAN_GLOBS:
        for p in glob.glob(os.path.join(root, pat), recursive=True):
            if os.path.isfile(p):
                out.add(os.path.relpath(p, root))
    return sorted(out)


def calls_problems(roles, root):
    called = [(k, r) for k, r in roles.items() if _via_call(r)]
    if not called:
        return []   # 볼 역할이 없다 — REQUIRED_CALL_ROLES 의 역할을 정의 값 역할로 바꾸면 schema 가 먼저 잡는다
    files = scan_files(root)
    if not files:
        return [f"호출 자리를 찾을 문서가 하나도 없다({' · '.join(CALL_SCAN_GLOBS)}) — 대상을 못 찾은 것은 맞는 것이 아니다"]
    texts = {f: read_text(os.path.join(root, f)) for f in files}
    probs = []
    for k, r in called:
        labels = [x for x in r.get("doc_labels") or [] if _is_str(x)]
        sites = dict(r.get("call_sites") or {})
        found = {}
        for f in files:
            hs = call_hits(texts[f], labels)
            if hs:
                found[f] = hs
        alias = str(r.get("model_alias"))
        for f, hs in sorted(found.items()):
            flines = texts[f].splitlines()
            nth = {}
            for ln, val in hs:
                # 그 호출의 모델 인자는 effort 인자에 바로 붙은 것만 인정한다(_CALL_MODEL_JOIN). 이웃 행이나 같은 줄의
                #   다른 호출에 있는 `model: "opus"` 가 가려 주지 않게 한다
                line = flines[ln - 1]
                j = nth.get(ln, 0)
                nth[ln] = j + 1
                ms = list(_CALL_EFFORT.finditer(line))
                mj = (_CALL_MODEL_JOIN.search(line[:ms[j].start()]) or _CALL_MODEL_AFTER.match(line[ms[j].end():])) if j < len(ms) else None
                got = mj.group(1) if mj else None
                if _model_via_call(r) and got is None:
                    probs.append(f"{f}:{ln}: {k} 호출 자리의 effort 바로 앞에 모델 인자 `model: \"{alias}\"` 가 없다(model_via: call) — "
                                 f"`model: \"{alias}\"`, `effort: \"…\"` 꼴로 붙여 적는다")
                elif got and got != alias:
                    how = ("정본이 호출 인자로 모델을 덮는다(model_via: call) — 이 자리를 정본 모델로 고친다" if _model_via_call(r)
                           else "둘 중 틀린 쪽을 고친다(정의와 다른 모델을 쓰면 model_via: call 을 단다)")
                    probs.append(f"{f}:{ln}: {k} 호출 자리의 모델 인자가 {got} 인데 roles.json 의 {k} 는 {alias} 다 — {how}")
                if val != r.get("effort"):
                    probs.append(f"{f}:{ln}: {k} 호출 자리의 effort 가 {val} 인데 roles.json 의 {k} 는 {r.get('effort')} — "
                                 f"둘 중 틀린 쪽을 고친다(값을 바꾸는 것이면 사용자 승인 뒤에 roles.json 과 자리 전부를 같이)")
            if f not in sites:
                probs.append(f"{f}:{hs[0][0]}: {k} 의 호출 자리인데 call_sites 에 없다 — 이 자리를 call_sites 에 더하거나, "
                             f"이 역할이 아니면 그 문장에서 «{'»·«'.join(labels)}» 와 effort 가 같은 자리에 오지 않게 고친다")
        for s, want in sorted(sites.items()):
            got = len(found.get(s, []))
            if got != want:
                where = " · ".join(str(ln) for ln, _ in found.get(s, [])) or "없음"
                head = "하나도 못 찾았다" if got == 0 else f"{got}개 찾았다(줄 {where})"
                probs.append(f"{s}: call_sites 에 {k} 호출 자리 {want}개를 적었는데 {head} — 호출에서 effort 가 빠졌거나, "
                             f"표기가 `effort: \"<값>\"` 꼴이 아니게 됐거나, «{'»·«'.join(labels)}» 와 두 줄 넘게 멀어졌거나, "
                             f"자리가 늘었다. 맞는 쪽으로 문서나 call_sites 의 수를 고친다(대상을 못 찾은 것은 맞는 것이 아니다)")
    return probs


# ---------------------------------------------------------------- 순수 판정 — 교차 검증 짝의 두 모델(cross_check)
def mix_problems(cc, root):
    anchor, sites = cc["anchor"], dict(cc["sites"])
    files = scan_files(root)
    if not files:
        return [f"규칙 문장을 찾을 문서가 하나도 없다({' · '.join(CALL_SCAN_GLOBS)}) — 대상을 못 찾은 것은 맞는 것이 아니다"]
    probs, found = [], {}
    for f in files:
        lines = (read_text(os.path.join(root, f)) or "").splitlines()
        idx = [i for i, ln in enumerate(lines) if anchor in ln]
        if idx:
            found[f] = idx
        for i in idx:
            # 표의 줄은 이웃 줄이 다른 행이라 같은 줄만 본다(이웃 행이 가려 주는 fail-open)
            near = [lines[i]] if lines[i].lstrip().startswith("|") else lines[max(0, i - MIX_WINDOW):i + MIX_WINDOW + 1]
            if not any(_MIX_OPUS_ARG.search(w) for w in near):
                probs.append(f"{f}:{i + 1}: 교차 검증 규칙 문장 근처({MIX_WINDOW}줄)에 호출 인자 `model: \"opus\"` 가 없다 — "
                             f"누구를 Opus 로 띄우는지 그 자리에 적는다")
        for i, ln in enumerate(lines):
            row = ln.lstrip().startswith("|")
            # 표의 줄은 이웃 행이 다른 자리라 그 줄 안에서만 본다(이웃 행이 가려 주는 fail-open)
            span = [ln] if row else lines[max(0, i - MIX_SPAN):i + MIX_SPAN + 1]
            if (_MIX_MANY.search(ln) and any(_MIX_VERIFIER.search(w) for w in span)
                    and any(_MIX_SPAWN.search(w) for w in span)):
                near = [ln] if row else lines[max(0, i - MIX_WINDOW):i + MIX_WINDOW + 1]
                if not any(anchor in w for w in near):
                    probs.append(f"{f}:{i + 1}: 검증자 여럿을 띄우는 문장인데 근처({MIX_WINDOW}줄)에 «{anchor}» 가 없다 — "
                                 f"두 모델을 섞는 문장을 그 자리에 적고 cross_check.sites 의 수를 고친다: {ln.strip()[:80]}")
    for f, idx in sorted(found.items()):
        if f not in sites:
            probs.append(f"{f}:{idx[0] + 1}: 교차 검증 규칙 문장이 있는데 cross_check.sites 에 없다 — sites 에 그 파일과 수를 더한다")
    for f, want in sorted(sites.items()):
        got = len(found.get(f, []))
        if got != want:
            where = " · ".join(str(i + 1) for i in found.get(f, [])) or "없음"
            probs.append(f"{f}: cross_check.sites 에 규칙 문장 {want}개를 적었는데 {got}개 찾았다(줄 {where}) — 문장이 지워졌거나 "
                         f"바뀌었거나 늘었다. 맞는 쪽으로 문서나 sites 의 수를 고친다(대상을 못 찾은 것은 맞는 것이 아니다)")
    return probs


def run_checks(root, checks):
    """대조를 돌려 {대조: 문제 목록} 과 역할 수를 낸다. schema 가 깨지면 나머지는 «못 했다» 로 빨갛게 둔다."""
    results = {}
    doc, err = load_json(os.path.join(root, ROLES_REL))
    sp = [err] if err else schema_problems(doc, root)
    if "schema" in checks or sp:
        results["schema"] = sp
    if sp:
        for c in checks:
            if c != "schema":
                results[c] = ["roles.json 이 정본 꼴이 아니라 이 대조를 못 했다 — schema 문제부터 고친다"]
        roles = doc.get("roles") if isinstance(doc, dict) and isinstance(doc.get("roles"), dict) else {}
        return {c: results[c] for c in CHECKS if c in results}, len(roles)
    roles = doc["roles"]
    usage_text = read_text(os.path.join(root, USAGE_REL))
    if "frontmatter" in checks:
        results["frontmatter"] = frontmatter_problems(roles, root)
    if "table" in checks:
        skill = read_text(os.path.join(root, SKILL_REL))
        results["table"] = ["SKILL.md 를 못 읽었다"] if skill is None else table_problems(roles, skill)
    if "pairing" in checks:
        results["pairing"] = pairing_problems(roles, usage_text)
    if "usage" in checks:
        results["usage"] = usage_problems(roles, usage_text)
    if "calls" in checks:
        results["calls"] = calls_problems(roles, root)
    if "mix" in checks:
        results["mix"] = mix_problems(doc["cross_check"], root)
    return {c: results[c] for c in CHECKS if c in results}, len(roles)


def render(results, nroles):
    lines = []
    for c, probs in results.items():
        lines.append(f"  {'✓' if not probs else '✗'} {c}" + (f" — {len(probs)}건" if probs else ""))
        lines += [f"     · {p}" for p in probs]
    bad = sum(1 for p in results.values() if p)
    lines.append(f"[verify_roles] {'FAIL' if bad else 'PASS'} (역할 {nroles}개 · 대조 {len(results)}개 중 {bad}개 어긋남)")
    return "\n".join(lines)


# ---------------------------------------------------------------- 자기검증
_AC_LABELS = ("대조 검증자", "수용조건 대조", "계획-테스트 대조", "대조 검토", "대조 리뷰")   # roles.json 의 doc_labels 와 같다
_SRV_LABELS = ("서버 탓 반증",)   # roles.json 의 server_refute_verifier doc_labels 와 같다. 위 이름들과 겹치지 않는다
_SRV_SITE = ".claude/skills/server-api-smoke-probe/SKILL.md"
# 시험용 호출 자리(실제 문서 꼴 그대로). ac-trace 는 자리가 둘이다 — 하나는 제목이 이름을 대고(두 줄 위), 하나는 이름과
#   effort 가 한 줄에 있다. qa-defect-fix 는 자리가 하나이고 이름이 두 줄 위에 있다. 스모크 프로브는 자리가 하나이고
#   이름과 effort 가 한 줄에 있다.
_CALL_SITE_TEXTS = {
    ".claude/skills/_shared/ac-trace.md":
        "# 대조\n\n### 대조 검증자 프롬프트\n\n`isolated-adversarial-verifier` 를 1명 띄우고, Agent 호출에 "
        "`effort: \"xhigh\"` 를 함께 넘긴다.\n\n## 다시 대조\n\n고친 뒤 대조 검증자 1명에게(Agent 호출에 "
        "`effort: \"xhigh\"`) 다시 묻는다.\n",
    ".claude/skills/qa-defect-fix/SKILL.md":
        "# B4\n\n**대조 검토.** 회귀 테스트를 커밋한 뒤 받는다. 구현 코드를 보지 않는\n"
        "`isolated-adversarial-verifier` 1명에게\n(Agent 호출에 `effort: \"xhigh\"`)\n항목마다 판정받는다.\n",
    _SRV_SITE:
        "# 스모크 프로브\n\n### 6. 반증받는다\n\n**렌즈를 갈라 여럿에게 시킨다** — 정규화기 / UI / 계약문서.\n\n"
        "**호출 인자로 effort 를 준다.** 서버 탓 반증 검증자는 렌즈마다 1명씩 띄우고, 그 Agent 호출마다 "
        "`effort: \"xhigh\"` 를 함께 넘긴다.\n",
}
_CALL_SITE_COUNTS = {".claude/skills/_shared/ac-trace.md": 2, ".claude/skills/qa-defect-fix/SKILL.md": 1}
_MIX_ANCHOR = "교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 둔다"
_MIX_SITE = ".claude/skills/fake-loop/SKILL.md"
# 시험용 교차 검증 자리. 띄우는 문장 · 규칙 문장 · 호출 인자가 붙어 있고, 띄우는 문장이 아닌 «검증자 2명» 설명 문단(음성 대조)이 있다.
_MIX_SITE_TEXT = ("# 시험 루프\n\n메인이 `isolated-adversarial-verifier` 를 정족수만큼 한 메시지에 스폰한다.\n"
                  f"{_MIX_ANCHOR}: 한 명은 정의대로, 다른 한 명은 Agent 호출에 `model: \"opus\"` 를 넘긴다.\n\n"
                  "설명 문단 — 라운드마다 검증자 2명이라고 적어도 정의 이름이 없으면 띄우는 문장이 아니다.\n")
_MIX_FIXTURE = {"anchor": _MIX_ANCHOR, "sites": {_MIX_SITE: 1}, "decided_by": "사용자", "decided_on": "2026-01-01",
                "note": "시험용 교차 검증 정본"}
_SRV_SITE_COUNTS = {_SRV_SITE: 1}


def _fixture_roles():
    """roles.json 의 한 시점 값으로 만든 시험용 역할표(자기검증은 실제 파일에 기대지 않는다 · 지금 값과 다를 수 있다)."""
    def role(runtime, model, alias, effort, agent, stages, table, **extra):
        r = {"runtime": runtime, "model": model, "model_alias": alias, "effort": effort, "agent_file": agent,
             "stages": stages, "skill_table": table, "decided_by": "사용자", "decided_on": "2026-01-01",
             "note": "시험용"}
        r.update(extra)
        return r
    return {
        "diagnose": role("orca", "claude-opus-5-5", "opus", "xhigh", ".claude/agents/qa-batch-fixer.md", ["1"], True),
        "fix": role("orca", "claude-opus-5-5", "opus", "xhigh", ".claude/agents/qa-batch-fixer.md", ["3"], True),
        "prescan": role("agent", None, "sonnet", "max", ".claude/agents/qa-prescan.md", ["0a"], True),
        "regression_test": role("agent", None, "opus", "max", ".claude/agents/regression-test-author.md", ["3"], True),
        "scenario_author": role("agent", None, "sonnet", "xhigh", ".claude/agents/qa-scenario-author.md", ["3"], False),
        "device_verifier": role("agent", None, "sonnet", "high", ".claude/agents/runtime-qa-verifier.md", ["B5"], True),
        "isolated_verifier": role("agent", None, "sonnet", "max", ".claude/agents/isolated-adversarial-verifier.md",
                                  ["B5"], False),
        # 같은 정의 파일을 쓰지만 호출 인자로 effort 를 준다. 정의가 먼저 나오는 isolated_verifier 값(max)으로 만들어진다.
        "ac_verifier": role("agent", None, "sonnet", "xhigh", ".claude/agents/isolated-adversarial-verifier.md",
                            ["3"], False, doc_labels=list(_AC_LABELS), effort_via="call", call_sites=dict(_CALL_SITE_COUNTS)),
        # 같은 정의 파일을 쓰는 둘째 호출 인자 역할. 이름 목록과 호출 자리가 ac_verifier 와 겹치지 않는다.
        "server_refute_verifier": role("agent", None, "sonnet", "xhigh", ".claude/agents/isolated-adversarial-verifier.md",
                                       ["0-pre"], False, doc_labels=list(_SRV_LABELS), effort_via="call",
                                       call_sites=dict(_SRV_SITE_COUNTS)),
        "handwork": role("general", None, "sonnet", "high", None, ["0-pre", "4.5", "6"], True,
                         doc_labels=["일반 에이전트"], usage_rule="on_general_rule"),
        "triage": role("agent", None, "inherit", "inherit", None, ["0-pre"], False, doc_labels=["qa-defect-triage"]),
    }


# SKILL.md 단계 표 그대로 — 지금 꼴을 그대로 읽는지 본다.
_OLD_TABLE = """| 단계 | 누가 | 병렬 | 모델·effort | 들어가는 조건 | 나오는 조건 |
|---|---|---|---|---|---|
| **0-pre 접수** | 오케스트레이터(`qab intake.py`) + `qa-defect-triage` × N, 기기 순회는 일반 에이전트 | 읽기 O · **기기 직렬** | 기기 순회 `sonnet`·`high`(↓ «손일은 일반 에이전트(Sonnet high)에 맡긴다») | **신고 N건**(케이스가 아직 없다) + 접수 명세 JSON | 케이스 N건 · B1·B2 pass · `route` 가 **B3** |
| **0a 선스캔** | `qa-prescan` × N | O | **`sonnet`·`max`** | 대상 케이스 id 목록 | 케이스마다 §1-1 JSON 1건(`files`·`oracle`) |
| **0b 묶음** | 오케스트레이터 | — | — | 0a JSON 전부 | 배치 계획 + **사람 승인** + 원장 `set-branch` |
| **1 진단** | `qa-batch-fixer` × M — **Orca worker** | 읽기 O · **기기 직렬** | **`claude-opus-5-5`·`xhigh`** | 승인된 계획 | 원인 파일:라인 · 수정계획 · ⛔ 목록. **코드는 안 고친다** |
| **2 결정** | 사람 | — | — | ⛔ 모음 | 답변 원문 → `reply` + `resolve-block` |
| **3 수정** | `qa-batch-fixer` × M — **Orca worker** | O | **`claude-opus-5-5`·`xhigh`**, 회귀 테스트는 `regression-test-author`(`opus`·`max`) | 그 묶음의 ⛔ 0건 | 수정 + 회귀 테스트(RED→GREEN) + 커밋 |
| **4 게이트** | 오케스트레이터 | 큐 직렬 | — | 3 끝 · 푸시됨 | 묶음마다 초록 → **그 워크트리에서** `set-gate GREEN` |
| **4.5 기기** | 오케스트레이터(판정) + 일반 에이전트(빌드·캡처·측정) | 단일 레인 | 일반 에이전트 `sonnet`·`high`(↓ «손일은 일반 에이전트(Sonnet high)에 맡긴다») | 전 묶음 초록 | 임시 통합 브랜치 빌드 **1회** · 전/후 캡처 |
| **B5 격리검증** | `runtime-qa-verifier` ≥3 | **직렬** | `sonnet`·`high`(정의) | 4.5 통과 | 옛 케이스는 HIGH 0 인 라운드 **2연속**, 새 케이스는 마지막 라운드 HIGH 0 · B5 2라운드 이상 · 고친 뒤 기기 라운드(`qa-defect-verify` §4) → `set-verify` → `set-phase B5 pass` |
| **5 머지** | 오케스트레이터 | — | — | B5 pass | 묶음마다 PR → `dev` |
| **5.5 증거수집** | 오케스트레이터 | — | — | 머지 · **워크트리 살아 있을 때** | 원장이 가리키는 증거가 **회차 트리에** 해시까지 맞게 모임 |
| **6 보고서** | 오케스트레이터 + 일반 에이전트(전후 그림·B6 재료) | — | 일반 에이전트 `sonnet`·`high`(↓ «손일은 일반 에이전트(Sonnet high)에 맡긴다») | 5.5 초록 | B6 + 아티팩트 발행 + 사용량 측정 → **그 다음에** 워크트리 정리 |
"""

_USAGE_STUB = '''PRICE = {
    "claude-opus-5-5": {"inp": 4.0},
    "claude-sonnet-5-5": {"inp": 2.0},
    "claude-haiku-5-5": {"inp": 0.1},
}


def on_general_rule(model, effort):
    """손일 규칙."""
    return "sonnet" in (model or "") and effort == "high"
'''


def _column_table(roles):
    rows = ["| 역할 | 실행 | 고정 id | 별칭 | effort |", "|---|---|---|---|---|"]
    for k, r in roles.items():
        if r["effort"] == "inherit":
            rows.append(f"| `{k}` | {r['runtime']} | — | 물려받음 | 물려받음 |")
        else:
            rows.append(f"| `{k}` | {r['runtime']} | {r.get('model') or '—'} | {r['model_alias']} | {r['effort']} |")
    return "\n".join(rows) + "\n"


def _write(root, rel, text):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(text)


def _agent_md(stem, alias, effort, nested=False, comment=True):
    lines = ["---", f"name: {stem}", "description: 시험용 정의 — model: haiku 라고 적힌 설명은 읽지 않는다",
             "tools: Read, Grep", f"model: {alias}", f"effort: {effort}"]
    if comment:
        lines.append("# effort: low  ← 주석은 읽지 않는다")
    if nested:
        lines += ["experimental:", "  effort: low"]
    lines += ["---", "", "본문", ""]
    return "\n".join(lines)


def _build_tree(base, roles, table, usage=_USAGE_STUB, skill_markers=True):
    root = tempfile.mkdtemp(prefix="vr_tree_", dir=base)
    _write(root, ROLES_REL, json.dumps({"schema_version": SCHEMA_VERSION, "roles": roles,
                                        "cross_check": copy.deepcopy(_MIX_FIXTURE)}, ensure_ascii=False, indent=2))
    _write(root, _MIX_SITE, _MIX_SITE_TEXT)
    done = set()
    for k, r in roles.items():
        af = r.get("agent_file")
        if af and af not in done:
            done.add(af)
            fb = [o for o in roles.values() if o.get("agent_file") == af and o.get("inprocess_fallback") is True]
            r = fb[0] if fb else r   # 정의는 인프로세스 대체용 역할 값을 따른다
            stem = os.path.splitext(os.path.basename(af))[0]
            _write(root, af, _agent_md(stem, r["model_alias"], r["effort"], nested=(stem == "qa-prescan")))
    for rel, text in _CALL_SITE_TEXTS.items():
        _write(root, rel, text)
    body = "# qa-batch\n\n## 단계\n\n"
    body += (MARK_BEGIN + "\n" + table + MARK_END + "\n") if skill_markers else table
    body += "\n그 밖의 산문 — opus·max 같은 낱말이 표 밖에 있어도 대조하지 않는다.\n"
    # 음성 대조: 다른 역할의 호출 인자(손일 high)는 이름이 근처에 없으니 calls 가 읽지 않는다.
    body += "\n판정 없는 손일은 일반 에이전트에 `model: \"sonnet\"`, `effort: \"high\"` 로 맡긴다.\n"
    _write(root, SKILL_REL, body)
    _write(root, USAGE_REL, usage)
    return root


def selftest():
    fails, ran = [], [0]

    def check(name, cond):
        ran[0] += 1
        if not cond:
            fails.append(name)
            print(f"   ✗ {name}")

    sb = tempfile.mkdtemp(prefix="verify_roles_selftest_")
    try:
        base_roles = _fixture_roles()

        def results_for(roles=None, table=None, usage=_USAGE_STUB, markers=True, mutate=None):
            roles = copy.deepcopy(base_roles if roles is None else roles)
            root = _build_tree(sb, roles, _OLD_TABLE if table is None else table, usage, markers)
            if mutate:
                mutate(root)
            return run_checks(root, CHECKS)[0], root

        def only(res, name):
            """그 대조만 빨갛고 나머지는 초록인가(엉뚱한 대조가 대신 잡으면 그 대조는 시험되지 않은 것이다)."""
            return bool(res.get(name)) and all(not v for k, v in res.items() if k != name)

        # ── 양성 대조: 지금 꼴(옛 단계 표)과 열 표 둘 다 통과한다
        res, root = results_for()
        check("지금 SKILL.md 단계 표 꼴과 정본이 같으면 일곱 대조가 전부 초록이다",
              all(not v for v in res.values()) and set(res) == set(CHECKS))
        res, _ = results_for(table=_column_table(base_roles))
        check("열마다 값을 나눈 표도 같은 정본으로 읽는다", all(not v for v in res.values()))

        # ── schema
        def roles_doc(mut):
            def f(root):
                p = os.path.join(root, ROLES_REL)
                doc = json.load(open(p, encoding="utf-8"))
                mut(doc)
                open(p, "w", encoding="utf-8").write(json.dumps(doc, ensure_ascii=False))
            return f
        res, _ = results_for(mutate=roles_doc(lambda d: d.update(roles={})))
        check("roles.json 을 비우면 schema 가 빨갛다", bool(res["schema"]))
        check("  그때 나머지 대조도 «정본이 없어 못 한다» 로 빨갛다(초록으로 남지 않는다)",
              all(res[c] for c in CHECKS))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"].pop("handwork")))
        check("필수 역할(handwork)을 지우면 schema 가 빨갛다", bool(res["schema"])
              and any("handwork" in p for p in res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["prescan"].update(effort="ultra")))
        check("effort 에 없는 값(ultra)을 넣으면 schema 가 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d.update(schema_version=2)))
        check("schema_version 이 1 이 아니면 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["fix"].update(modle="x")))
        check("모르는 칸(오타 modle)을 넣으면 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["fix"].pop("decided_on")))
        check("필수 칸(decided_on)을 빼면 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["fix"].update(decided_on="10월 1일")))
        check("decided_on 이 YYYY-MM-DD 가 아니면 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["fix"].update(effort="max")))
        check("같은 정의 파일을 쓰는 diagnose·fix 의 값이 갈리면 빨갛다",
              bool(res["schema"]) and any("같은 정의" in p for p in res["schema"]))
        # ── 진단(1)은 high, 수정(3)은 xhigh — 같은 정의를 쓰는 Orca 역할이 다른 effort 로 뜬다
        split_table = _OLD_TABLE.replace("**`claude-opus-5-5`·`xhigh`** | 승인된", "**`claude-opus-5-5`·`high`** | 승인된")
        check("  (갈래 표 준비) 1 진단 줄만 high 로 바뀌었다", split_table != _OLD_TABLE)

        def split(fb_on="fix", diag="high"):
            def m(d):
                d["roles"]["diagnose"]["effort"] = diag
                if fb_on:
                    for x in fb_on.split(","):
                        d["roles"][x]["inprocess_fallback"] = True
            return roles_doc(m)
        res, _ = results_for(table=split_table, mutate=split())
        check("진단 high·수정 xhigh 에 수정을 인프로세스 대체용으로 고르면 일곱 대조가 전부 초록이다",
              all(not v for v in res.values()))
        res, _ = results_for(mutate=split())
        check("  표의 1 진단 줄이 수정 값(xhigh)으로 남아 있으면 table 만 빨갛다(단계로 가른 뒤에도 꺼지지 않는다)",
              only(res, "table") and any("diagnose" in p for p in res["table"]))
        res, _ = results_for(table=split_table.replace("**`claude-opus-5-5`·`xhigh`**, 회귀", "**`claude-opus-5-5`·`high`**, 회귀"),
                             mutate=split())
        check("  표의 3 수정 줄을 진단 값(high)으로 바꾸면 table 만 빨갛다", only(res, "table")
              and any("fix" in p for p in res["table"]))
        check("  줄 머리 단계 읽기: «**1 진단**»→1 · «**B5 격리검증**»→B5 · «**0-pre 접수**»→0-pre · 열 표의 역할 키 줄→없음",
              row_stage("| **1 진단** | x |") == "1" and row_stage("| **B5 격리검증** | x |") == "B5"
              and row_stage("| **0-pre 접수** | x |") == "0-pre" and row_stage("| `diagnose` | orca |") is None)
        res, _ = results_for(table=split_table, mutate=split(fb_on=""))
        check("  대체용을 안 고르면 «같은 정의» 로 schema 가 빨갛다",
              bool(res["schema"]) and any("같은 정의" in p for p in res["schema"]))
        res, _ = results_for(table=split_table, mutate=split(fb_on="diagnose"))
        check("  정의(xhigh)와 다른 진단(high)을 대체용으로 고르면 frontmatter 가 빨갛다", only(res, "frontmatter"))
        res, _ = results_for(table=split_table, mutate=split(fb_on="diagnose,fix"))
        check("  대체용이 둘이면 schema 가 빨갛다", bool(res["schema"]) and any("둘 이상" in p for p in res["schema"]))
        res, _ = results_for(table=split_table, mutate=lambda root: (split()(root), _write(
            root, ".claude/agents/qa-batch-fixer.md", _agent_md("qa-batch-fixer", "opus", "high"))))
        check("  대체용(수정 xhigh)과 정의 effort(high)가 다르면 frontmatter 가 빨갛다(대체용은 계속 대조한다)",
              only(res, "frontmatter"))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["prescan"].update(inprocess_fallback=True)))
        check("  인프로세스 역할(prescan)에 inprocess_fallback 을 달면 schema 가 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["fix"].update(inprocess_fallback="yes")))
        check("  inprocess_fallback 이 true 가 아니면 schema 가 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["fix"].update(model_alias="sonnet", model="claude-sonnet-5-5")))
        check("같은 정의 파일을 쓰는 diagnose·fix 의 별칭이 갈리면 schema 가 «별칭» 을 짚는다",
              bool(res["schema"]) and any("별칭이 다르다" in p for p in res["schema"]))
        # ── 진단(1)은 Opus high, 수정(3)은 Sonnet high. 같은 정의의 Orca 두 역할이 모델까지 갈린다
        def model_split(fb_on="fix", fm_alias=None):
            r2 = copy.deepcopy(base_roles)
            r2["diagnose"].update(effort="high")
            r2["fix"].update(model="claude-sonnet-5-5", model_alias="sonnet", effort="high")
            if fb_on:
                r2[fb_on]["inprocess_fallback"] = True
            def m(root):
                if fm_alias:
                    _write(root, ".claude/agents/qa-batch-fixer.md", _agent_md("qa-batch-fixer", fm_alias, "high"))
            return r2, m
        ms_table = split_table.replace("**`claude-opus-5-5`·`xhigh`**, 회귀", "**`claude-sonnet-5-5`·`high`**, 회귀")
        check("  (모델 갈래 표 준비) 3 수정 줄만 sonnet·high 로 바뀌었다", ms_table != split_table)
        r2, m2 = model_split()
        res, _ = results_for(roles=r2, table=ms_table, mutate=m2)
        check("진단 Opus high · 수정 Sonnet high 에 수정을 대체용으로 고르면 일곱 대조가 전부 초록이다(정의는 sonnet·high)",
              all(not v for v in res.values()))
        r2, m2 = model_split(fb_on="")
        res, _ = results_for(roles=r2, table=ms_table, mutate=m2)
        check("  대체용을 안 고르면 모델이 갈린 두 Orca 역할을 schema 가 «별칭» 으로 짚는다",
              bool(res["schema"]) and any("별칭이 다르다" in p for p in res["schema"]))
        r2, m2 = model_split(fm_alias="opus")
        res, _ = results_for(roles=r2, table=ms_table, mutate=m2)
        check("  정의 model 이 대체용(수정 sonnet)과 다르면(opus) frontmatter 가 빨갛다(대체용 모델은 계속 대조한다)",
              only(res, "frontmatter") and any("model=opus" in p for p in res["frontmatter"]))
        res, _ = results_for(roles=r2, table=ms_table.replace("**`claude-sonnet-5-5`·`high`**, 회귀",
                                                              "**`claude-opus-5-5`·`high`**, 회귀"), mutate=model_split()[1])
        check("  표의 3 수정 줄만 옛 모델(opus)로 남으면 table 이 빨갛다", bool(res["table"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["ac_verifier"].update(model_alias="opus")))
        check("호출 인자 역할(ac_verifier)도 같은 정의를 쓰는 역할과 별칭이 갈리면 schema 가 빨갛다",
              bool(res["schema"]) and any("별칭이 다르다" in p for p in res["schema"]))
        res, _ = results_for(mutate=lambda root: os.remove(os.path.join(root, ".claude/agents/qa-prescan.md")))
        check("정의 파일이 없으면 schema 가 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["handwork"].update(
            agent_file=".claude/agents/qa-prescan.md")))
        check("general(정의 없이 띄우는 일반 에이전트)에 정의 파일을 적으면 빨갛다", bool(res["schema"]))

        # ── frontmatter
        def agent(stem, **kw):
            def f(root):
                r = [v for v in base_roles.values() if v.get("agent_file", "") and stem in v["agent_file"]][0]
                _write(root, f".claude/agents/{stem}.md",
                       _agent_md(stem, kw.get("alias", r["model_alias"]), kw.get("effort", r["effort"]),
                                 comment=kw.get("comment", True)) if not kw.get("raw") else kw["raw"])
            return f
        res, _ = results_for(mutate=agent("qa-prescan", effort="high"))
        check("정의 frontmatter 의 effort 가 정본과 다르면(qa-prescan high) frontmatter 만 빨갛다", only(res, "frontmatter"))
        res, _ = results_for(mutate=agent("runtime-qa-verifier", alias="opus"))
        check("정의 frontmatter 의 model 이 정본과 다르면 빨갛다", only(res, "frontmatter"))
        res, _ = results_for(mutate=agent("qa-batch-fixer", raw="---\nname: qa-batch-fixer\nmodel: opus\n---\n본문\n"))
        check("frontmatter 에 effort 가 없으면 빨갛다", only(res, "frontmatter"))
        res, _ = results_for(mutate=agent("qa-batch-fixer", raw="---\nname: qa-batch-fixer\nmodel: opus\neffort: xhigh\n"))
        check("frontmatter 가 닫히지 않으면 빨갛다", only(res, "frontmatter"))
        res, _ = results_for(mutate=agent("qa-batch-fixer", raw="---\nname: x\n# model: opus\n# effort: xhigh\n---\n"))
        check("주석으로만 적힌 model·effort 는 값으로 치지 않는다", only(res, "frontmatter"))
        fm = parse_frontmatter(_agent_md("x", "sonnet", "max", nested=True))
        check("frontmatter 의 주석·들여쓴 하위 값·설명 속 «model:» 을 값으로 읽지 않는다",
              fm.get("model") == "sonnet" and fm.get("effort") == "max")

        # ── table
        res, _ = results_for(markers=False)
        check("SKILL.md 에 표지가 없으면 table 만 빨갛고 «표지» 를 짚는다",
              only(res, "table") and any("표지" in p for p in res["table"]))
        res, _ = results_for(table=_OLD_TABLE + MARK_BEGIN + "\n")
        check("시작 표지가 둘이면 빨갛다", only(res, "table"))
        res, _ = results_for(table="표가 없다\n")
        check("표지 사이에 model·effort 짝이 하나도 없으면 빨갛다(대상을 못 찾은 것과 맞는 것을 가른다)",
              only(res, "table"))
        res, _ = results_for(table=_OLD_TABLE.replace("**`claude-opus-5-5`·`xhigh`** | 승인된",
                                                      "**`claude-opus-5-5`·`max`** | 승인된"))
        check("1 진단 줄의 effort 를 표에서만 max 로 바꾸면 빨갛다", only(res, "table"))
        res, _ = results_for(table=_OLD_TABLE.replace("(`opus`·`max`)", "(`opus`·`xhigh`)"))
        check("3 수정 줄의 회귀 테스트 값을 바꾸면(다른 역할 값과 우연히 같아도) 빨갛다", only(res, "table")
              and any("regression_test" in p for p in res["table"]))
        res, _ = results_for(table=_OLD_TABLE.replace("**`sonnet`·`max`** | 대상", "**`sonnet`·`high`** | 대상"))
        check("0a 줄의 값을 손일 값(sonnet·high)으로 바꾸면 빨갛다", only(res, "table"))
        res, _ = results_for(table=_OLD_TABLE.replace("`claude-opus-5-5`·`xhigh`** | 승인된",
                                                      "`claude-opus-5`·`xhigh`** | 승인된"))
        check("1 진단 줄의 고정 id 를 옛 판(claude-opus-5)으로 바꾸면 빨갛다", only(res, "table"))
        b5 = [ln for ln in _OLD_TABLE.splitlines() if ln.startswith("| **B5")][0]
        res, _ = results_for(table=_OLD_TABLE.replace(b5 + "\n", ""))
        check("skill_table 역할(device_verifier)의 줄을 지우면 빨갛다", only(res, "table")
              and any("device_verifier" in p for p in res["table"]))
        res, _ = results_for(table=_OLD_TABLE + "| **7 덤** | 누군가 | — | `sonnet`·`max` | — | — |\n")
        check("어느 역할인지 모르는 줄에 model·effort 가 있으면 빨갛다", only(res, "table"))
        bad_col = _column_table(base_roles).replace("| `prescan` | agent | — | sonnet | max |",
                                                    "| `prescan` | agent | — | opus | max |")
        res, _ = results_for(table=bad_col)
        check("열 표에서 별칭 하나만 틀려도 빨갛다", only(res, "table"))
        check("표 밖 산문의 opus·max 는 대조하지 않는다(양성 대조가 초록이었다)", True)
        pairs = scan_pairs("| `fix` | orca | claude-opus-5-5 | opus | xhigh |")
        check("열 표의 «고정 id · 별칭 · effort» 를 한 짝으로 읽는다",
              pairs == [(frozenset({"claude-opus-5-5", "opus"}), "xhigh")])
        check("심각도 «HIGH 0» 는 effort 로 읽지 않는다", scan_pairs("| sonnet | HIGH 0 |") == [])
        check("xhigh 안의 high 를 따로 읽지 않는다", scan_pairs("opus·xhigh") == [(frozenset({"opus"}), "xhigh")])
        check("fix/qa-… 같은 브랜치 이름은 fix 역할을 가리키는 것으로 읽지 않는다",
              not role_mentioned("| `fix/qa-a` | sonnet·max |", "fix", base_roles["fix"])
              and role_mentioned("| `fix` | x |", "fix", base_roles["fix"]))

        # ── pairing
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["diagnose"].update(model=None)))
        check("orca 역할에 고정 id 가 없으면 pairing 이 빨갛다", bool(res["pairing"]))
        def alias_flip(d):
            d["roles"]["isolated_verifier"].update(model="claude-opus-5-5")
        res, _ = results_for(mutate=roles_doc(alias_flip))
        check("별칭 sonnet 에 opus 고정 id 를 붙이면 pairing 이 빨갛다", bool(res["pairing"]))
        def unknown_id(d):
            for k in ("diagnose", "fix"):
                d["roles"][k].update(model="claude-opus-5-6")
        res, _ = results_for(mutate=roles_doc(unknown_id),
                             table=_OLD_TABLE.replace("claude-opus-5-5", "claude-opus-5-6"))
        check("단가표에 없는 고정 id(claude-opus-5-6)는 pairing 만 빨갛다", only(res, "pairing"))
        def dotted(d):
            for k in ("diagnose", "fix"):
                d["roles"][k].update(model="claude-opus-5.5")
        res, _ = results_for(mutate=roles_doc(dotted))
        check("고정 id 꼴이 아니면(claude-opus-5.5) pairing 이 빨갛다", bool(res["pairing"]))
        res, _ = results_for(usage=_USAGE_STUB.replace("PRICE = {", "PRICES = {"))
        check("usage_report.py 에서 단가표를 못 찾으면 pairing 이 빨갛다(못 본 것을 맞다고 하지 않는다)",
              bool(res["pairing"]))

        # ── usage
        res, _ = results_for(usage=_USAGE_STUB.replace('effort == "high"', 'effort == "max"'))
        check("usage_report.py 손일 규칙의 effort 가 정본과 다르면 usage 만 빨갛다", only(res, "usage"))
        res, _ = results_for(usage=_USAGE_STUB.replace('"sonnet" in', '"opus" in'))
        check("손일 규칙의 모델이 정본과 다르면 usage 만 빨갛다", only(res, "usage"))
        res, _ = results_for(usage=_USAGE_STUB.replace("def on_general_rule", "def on_rule"))
        check("손일 규칙 함수가 없으면 usage 가 빨갛다", bool(res["usage"]))
        res, _ = results_for(usage=_USAGE_STUB.replace('return "sonnet" in (model or "") and effort == "high"',
                                                       'return effort == "high" and "sonnet" in (model or "")'))
        check("손일 규칙을 같은 뜻으로 순서만 바꾸면 초록이다(구현 모양을 잠그지 않는다)",
              all(not v for v in res.values()))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["handwork"].pop("usage_rule")))
        check("usage_rule 을 단 역할이 없으면 usage 가 빨갛다", bool(res["usage"]))

        # ── calls — 호출 인자로 effort 를 주는 역할(ac_verifier)
        AC, FIX = ".claude/skills/_shared/ac-trace.md", ".claude/skills/qa-defect-fix/SKILL.md"

        def edit_file(rel, fn):
            def f(root):
                _write(root, rel, fn(read_text(os.path.join(root, rel)) or ""))
            return f
        res, _ = results_for(mutate=edit_file(AC, lambda t: t.replace('effort: "xhigh"', 'effort: "max"', 1)))
        check("호출 자리 하나의 effort 를 정의 값(max)으로 바꾸면 calls 만 빨갛다", only(res, "calls"))
        res, _ = results_for(mutate=edit_file(AC, lambda t: t.replace("(Agent 호출에 `effort: \"xhigh\"`) 다시", "다시")))
        check("자리가 둘인 파일에서 한 자리의 호출 인자만 지워도 calls 가 빨갛다(파일이 아니라 자리를 센다)",
              only(res, "calls") and any("2개를 적었는데 1개 찾았다" in p for p in res["calls"]))
        res, _ = results_for(mutate=edit_file(AC, lambda t: t.replace("### 대조 검증자 프롬프트", "### 검증 프롬프트")))
        check("이름을 대던 제목을 바꿔 자리가 안 보이게 되면 calls 가 빨갛다", only(res, "calls"))
        res, _ = results_for(mutate=edit_file(AC, lambda t: t + "\n대조 검증자를 한 번 더(Agent 호출에 `effort: \"xhigh\"`).\n"))
        check("call_sites 의 파일에 자리가 하나 늘어도(값이 같아도) calls 가 빨갛다(적은 수와 다르다)", only(res, "calls"))
        res, _ = results_for(mutate=edit_file(AC, lambda t: t.replace('`effort: "xhigh"` 를 함께', "`effort: 'xhigh'` 를 함께")))
        check("호출 인자를 다른 따옴표 꼴로 바꿔 읽히지 않게 되면 calls 가 빨갛다(못 읽은 자리를 맞다고 하지 않는다)",
              only(res, "calls"))
        res, _ = results_for(mutate=edit_file(FIX, lambda t: t.replace('effort: "xhigh"', 'effort: "high"')))
        check("이름이 두 줄 위에 있는 호출 자리의 값을 바꿔도 calls 만 빨갛다", only(res, "calls"))
        res, _ = results_for(mutate=edit_file(FIX, lambda t: t.replace("(Agent 호출에 `effort: \"xhigh\"`)\n", "")))
        check("call_sites 파일에서 호출 인자를 지우면 calls 만 빨갛고 «못 찾았다» 를 짚는다",
              only(res, "calls") and any("못 찾았다" in p for p in res["calls"]))
        res, _ = results_for(mutate=lambda root: _write(
            root, ".claude/agents/develop-batch-worker.md", "6b. 대조 검증자 1명에게(Agent 호출에 `effort: \"xhigh\"`) 묻는다.\n"))
        check("call_sites 밖 문서에 호출 자리가 새로 생기면 calls 만 빨갛다(목록이 자리를 전부 덮는다)",
              only(res, "calls") and any("call_sites 에 없다" in p for p in res["calls"]))
        res, _ = results_for(mutate=edit_file(FIX, lambda t: t.replace(
            "`isolated-adversarial-verifier` 1명에게\n(Agent 호출에 `effort: \"xhigh\"`)\n",
            "`isolated-adversarial-verifier` 1명에게(Agent 호출에 `effort: \"xhigh\"`)\n")))
        check("호출 문장을 한 줄로 합쳐도 초록이다(줄 모양을 잠그지 않는다)", all(not v for v in res.values()))
        res, _ = results_for(mutate=edit_file(FIX, lambda t: t.replace("대조 검토", "검토")))
        check("호출 자리에서 역할 이름을 지우면(그 자리를 못 찾으면) calls 가 빨갛다", only(res, "calls"))
        check("이름이 두 줄 위면 호출 자리로 읽는다",
              call_hits("대조 검토\n가\n`effort: \"xhigh\"`", _AC_LABELS) == [(3, "xhigh")])
        check("이름이 세 줄 위면 읽지 않는다(창 밖)", call_hits("대조 검토\n가\n나\n`effort: \"xhigh\"`", _AC_LABELS) == [])
        check("이름 없는 손일 호출(effort high)은 읽지 않는다",
              call_hits('일반 에이전트에 `model: "sonnet"`, `effort: "high"` 로 맡긴다', _AC_LABELS) == [])
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["ac_verifier"].pop("effort_via")))
        check("ac_verifier 의 effort_via 를 지우면 같은 정의를 쓰는 isolated_verifier 와 effort 가 갈려 schema 가 빨갛다",
              bool(res["schema"]) and any("같은 정의" in p for p in res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["ac_verifier"].update(effort_via="arg")))
        check("effort_via 에 없는 값(arg)을 넣으면 schema 가 빨갛다", bool(res["schema"]))

        def to_definition(d):   # 정본만 정의 값(max)으로 되돌리고 문서의 xhigh 호출 인자는 그대로 둔다
            a = d["roles"]["ac_verifier"]
            a.pop("effort_via"); a.pop("call_sites"); a.update(effort="max")
        res, _ = results_for(mutate=roles_doc(to_definition))
        check("ac_verifier 를 정의 값 역할로 되돌리면(문서의 호출 인자는 그대로) schema 가 «호출 인자» 역할이어야 한다고 짚는다",
              bool(res["schema"]) and any("REQUIRED_CALL_ROLES" in p for p in res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["ac_verifier"].update(doc_labels=[])))
        check("effort_via: call 인데 doc_labels 가 빈 목록이면 schema 가 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["ac_verifier"].update(effort="inherit")))
        check("effort_via: call 인데 effort 가 inherit 이면 schema 가 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["ac_verifier"].update(runtime="orca")))
        check("effort_via: call 인데 runtime 이 agent 가 아니면 schema 가 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["ac_verifier"].pop("call_sites")))
        check("effort_via: call 인데 call_sites 가 없으면 schema 가 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["ac_verifier"]["call_sites"].update(
            {".claude/skills/없는/SKILL.md": 1})))
        check("call_sites 에 없는 파일이 있으면 schema 가 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["ac_verifier"].update(call_sites=[AC, FIX])))
        check("call_sites 를 자리 수 없는 목록으로 적으면 schema 가 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["ac_verifier"]["call_sites"].update({AC: 0})))
        check("call_sites 의 자리 수가 1 미만이면 schema 가 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["ac_verifier"].pop("doc_labels")))
        check("effort_via: call 인데 doc_labels 가 없으면(자리를 찾을 이름이 없으면) schema 가 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["ac_verifier"].update(agent_file=None)))
        check("effort_via: call 인데 정의 파일이 없으면 schema 가 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["isolated_verifier"].update(call_sites={AC: 2})))
        check("정의 값으로 뜨는 역할에 call_sites 를 적으면 schema 가 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=agent("isolated-adversarial-verifier", alias="opus"))
        check("call 역할도 정의의 model 은 대조한다(정의 model 이 바뀌면 ac_verifier 도 짚는다)",
              only(res, "frontmatter") and any("ac_verifier" in p for p in res["frontmatter"]))

        # ── calls — 호출 인자로 effort 를 주는 둘째 역할(server_refute_verifier). 첫째(ac_verifier)와 서로 안 섞인다
        SRV = _SRV_SITE
        res, _ = results_for(mutate=edit_file(SRV, lambda t: t.replace('effort: "xhigh"', 'effort: "max"')))
        check("서버 탓 반증 호출 자리의 effort 를 정의 값(max)으로 바꾸면 calls 만 빨갛고 그 역할을 짚는다",
              only(res, "calls") and any("server_refute_verifier" in p and "effort 가 max" in p for p in res["calls"]))
        res, _ = results_for(mutate=edit_file(SRV, lambda t: t.replace('`effort: "xhigh"` 를 함께 ', "")))
        check("서버 탓 반증 호출 자리에서 호출 인자를 지우면 calls 만 빨갛고 «못 찾았다» 를 짚는다",
              only(res, "calls") and any("server_refute_verifier" in p and "못 찾았다" in p for p in res["calls"]))
        res, _ = results_for(mutate=edit_file(SRV, lambda t: t.replace("서버 탓 반증", "서버 쪽")))
        check("서버 탓 반증 호출 자리에서 역할 이름을 지우면(그 자리를 못 찾으면) calls 가 빨갛다", only(res, "calls"))
        res, _ = results_for(mutate=edit_file(SRV, lambda t: t.replace('`effort: "xhigh"`', "`effort: 'xhigh'`")))
        check("서버 탓 반증 호출 인자를 다른 따옴표 꼴로 바꿔 읽히지 않게 되면 calls 가 빨갛다(못 읽은 자리를 맞다고 하지 않는다)",
              only(res, "calls"))
        res, _ = results_for(mutate=lambda root: _write(
            root, ".claude/skills/feature-implement/SKILL.md",
            "서버 탓 반증 검증자 1명에게(Agent 호출에 `effort: \"xhigh\"`) 묻는다.\n"))
        check("call_sites 밖 문서에 서버 탓 반증 호출 자리가 새로 생기면 calls 만 빨갛고 그 역할을 짚는다",
              only(res, "calls") and any("server_refute_verifier" in p and "call_sites 에 없다" in p for p in res["calls"]))
        res, _ = results_for(mutate=edit_file(SRV, lambda t: t.replace("서버 탓 반증 검증자", "대조 검증자")))
        check("서버 탓 반증 자리에 수용조건 대조 쪽 이름을 쓰면 그 자리가 ac_verifier 몫으로 읽혀 calls 만 빨갛다(두 역할이 섞이지 않는다)",
              only(res, "calls") and any("ac_verifier" in p and "call_sites 에 없다" in p for p in res["calls"])
              and any("server_refute_verifier" in p and "못 찾았다" in p for p in res["calls"]))
        res, _ = results_for(mutate=edit_file(FIX, lambda t: t.replace("대조 검토", "서버 탓 반증")))
        check("수용조건 대조 자리에 서버 탓 반증 쪽 이름을 쓰면 그 자리가 server_refute_verifier 몫으로 읽혀 calls 만 빨갛다",
              only(res, "calls") and any("server_refute_verifier" in p and "call_sites 에 없다" in p for p in res["calls"])
              and any("ac_verifier" in p and "못 찾았다" in p for p in res["calls"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"].pop("server_refute_verifier")))
        check("필수 역할(server_refute_verifier)을 지우면 schema 가 빨갛다",
              bool(res["schema"]) and any("server_refute_verifier" in p for p in res["schema"]))

        def srv_to_definition(d):   # 정본만 정의 값(max)으로 되돌리고 문서의 xhigh 호출 인자는 그대로 둔다
            a = d["roles"]["server_refute_verifier"]
            a.pop("effort_via"); a.pop("call_sites"); a.update(effort="max")
        res, _ = results_for(mutate=roles_doc(srv_to_definition))
        check("server_refute_verifier 를 정의 값 역할로 되돌리면(문서의 호출 인자는 그대로) schema 가 «호출 인자» 역할이어야 한다고 짚는다",
              bool(res["schema"]) and any("server_refute_verifier" in p and "REQUIRED_CALL_ROLES" in p for p in res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["server_refute_verifier"]["call_sites"].update({SRV: 0})))
        check("server_refute_verifier 의 call_sites 자리 수가 1 미만이면 schema 가 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["server_refute_verifier"].update(
            call_sites={".claude/skills/없는/SKILL.md": 1})))
        check("server_refute_verifier 의 call_sites 파일이 없으면 schema 가 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["server_refute_verifier"]["call_sites"].update({SRV: 2})))
        check("server_refute_verifier 의 자리 수를 실제보다 많이 적으면 calls 만 빨갛고 «1개 찾았다» 를 짚는다",
              only(res, "calls") and any("2개를 적었는데 1개 찾았다" in p and "server_refute_verifier" in p for p in res["calls"]))
        check("서버 탓 반증 이름이 두 줄 위면 호출 자리로 읽는다",
              call_hits("서버 탓 반증\n가\n`effort: \"xhigh\"`", _SRV_LABELS) == [(3, "xhigh")])
        check("서버 탓 반증 이름이 세 줄 위면 읽지 않는다(창 밖)",
              call_hits("서버 탓 반증\n가\n나\n`effort: \"xhigh\"`", _SRV_LABELS) == [])
        check("두 호출 인자 역할의 이름 목록은 서로의 문장을 읽지 않는다",
              bool(_SRV_LABELS) and bool(_AC_LABELS)
              and call_hits("대조 검증자 1명에게 `effort: \"xhigh\"`", _SRV_LABELS) == []
              and call_hits("서버 탓 반증 검증자 1명에게 `effort: \"xhigh\"`", _AC_LABELS) == [])

        # ── 실제로 내보내는 roles.json 은 정본 꼴이다(값 자체는 대조 모드가 본다)
        real, err = load_json(os.path.join(DEFAULT_ROOT, ROLES_REL))
        check("이 트리의 roles.json 이 정본 꼴이다", err is None and schema_problems(real, DEFAULT_ROOT) == [])
        _rr = (real or {}).get("roles", {}) if err is None else {}
        _ac = list((_rr.get("ac_verifier") or {}).get("doc_labels") or [])
        _sv = list((_rr.get("server_refute_verifier") or {}).get("doc_labels") or [])
        check("실제 roles.json 의 두 호출 인자 역할 이름 목록이 시험 상수와 같고 서로 겹치지 않는다",
              _ac == list(_AC_LABELS) and _sv == list(_SRV_LABELS)
              and not any(a in b or b in a for a in _ac for b in _sv))

        # ── 명령행: 종료코드와 --check
        # ── mix(교차 검증 짝의 두 모델)
        def edit_file(rel, fn):
            def f(root):
                p = os.path.join(root, rel)
                text = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
                _write(root, rel, fn(text))
            return f
        res, _ = results_for(mutate=roles_doc(lambda d: d.pop("cross_check")))
        check("mix: roles.json 에서 cross_check 를 지우면 schema 가 빨갛다", bool(res["schema"])
              and any("cross_check" in p for p in res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["cross_check"]["sites"].update({"없는/파일.md": 1})))
        check("mix: sites 에 없는 파일을 적으면 schema 가 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=edit_file(_MIX_SITE, lambda t: t.replace(_MIX_ANCHOR, "두 모델을 섞는다")))
        check("mix: 규칙 문장을 지우면 mix 만 빨갛다(수 불일치와 띄우는 문장 근처의 문장 없음)", only(res, "mix")
              and any("1개를 적었는데 0개" in p for p in res["mix"]) and any("띄우는 문장인데" in p for p in res["mix"]))
        res, _ = results_for(mutate=edit_file(_MIX_SITE, lambda t: t.replace('`model: "opus"`', "Opus 로")))
        check("mix: 규칙 문장 근처에서 호출 인자 model: \"opus\" 를 지우면 mix 만 빨갛다", only(res, "mix")
              and any("호출 인자" in p for p in res["mix"]))
        res, _ = results_for(mutate=edit_file(_MIX_SITE, lambda t: t.replace(
            f"{_MIX_ANCHOR}:", "\n\n\n\n" + _MIX_ANCHOR + ":")))
        check("mix: 규칙 문장이 띄우는 문장에서 MIX_WINDOW 줄보다 멀어지면 빨갛다", only(res, "mix")
              and any("띄우는 문장인데" in p for p in res["mix"]))
        res, _ = results_for(mutate=edit_file(".claude/skills/other-loop/SKILL.md",
                                              lambda t: "# 다른 루프\n\n판정은 `runtime-qa-verifier` 를 2명 차례로 띄운다.\n"))
        check("mix: 규칙 문장 없이 검증자 여럿을 띄우는 새 문장이 생기면 mix 만 빨갛다(커버리지)", only(res, "mix")
              and any("other-loop" in p and "띄우는 문장인데" in p for p in res["mix"]))
        res, _ = results_for(mutate=edit_file(".claude/agents/other.md",
                                              lambda t: f"# 다른 정의\n\n{_MIX_ANCHOR}: 한 명은 `model: \"opus\"`.\n"))
        check("mix: sites 에 없는 파일에 규칙 문장이 있으면 mix 만 빨갛다", only(res, "mix")
              and any("sites 에 없다" in p for p in res["mix"]))
        res, _ = results_for(mutate=edit_file(".claude/skills/other-loop/SKILL.md",
                                              lambda t: "# 다른 루프\n\n**격리 서브에이전트 3인**(`isolated-adversarial-verifier`)을 한 메시지에 동시에 띄운다.\n"))
        check("mix: «3인» 처럼 2명 밖의 인원 낱말로 여럿을 띄워도 규칙 문장이 없으면 빨갛다", only(res, "mix")
              and any("other-loop" in p and "띄우는 문장인데" in p for p in res["mix"]))
        res, _ = results_for(mutate=edit_file(".claude/skills/other-loop/SKILL.md",
                                              lambda t: "# 다른 루프\n\n판정 — `runtime-qa-verifier`\n둘에게 증거 폴더를 준다.\n"))
        check("mix: 검증자 이름과 인원 낱말이 줄바꿈으로 갈려도(위아래 한 줄) 띄우는 문장으로 읽는다", only(res, "mix")
              and any("other-loop" in p for p in res["mix"]))
        tbl = (f"| 자리 | 값 |\n|---|---|\n| P4 판정 | {_MIX_ANCHOR}. 한 명은 `model: \"opus\"` |\n"
               f"| P5 판정 | {_MIX_ANCHOR}. 한 명은 `model: \"opus\"` |\n")
        def tbl_doc(drop):
            def f(root):
                _write(root, ".claude/skills/table-loop/SKILL.md", tbl if not drop else tbl.replace(
                    f"| P4 판정 | {_MIX_ANCHOR}. 한 명은 `model: \"opus\"` |", f"| P4 판정 | {_MIX_ANCHOR}. |"))
                roles_doc(lambda d: d["cross_check"]["sites"].update({".claude/skills/table-loop/SKILL.md": 2}))(root)
            return f
        res, _ = results_for(mutate=tbl_doc(False))
        check("mix: 표의 줄마다 규칙 문장과 model: \"opus\" 가 있으면 초록이다", all(not v for v in res.values()))
        res, _ = results_for(mutate=tbl_doc(True))
        check("mix: 표의 한 줄에서 model: \"opus\" 를 빼면 이웃 행이 있어도 빨갛다", only(res, "mix")
              and any("table-loop" in p and "호출 인자" in p for p in res["mix"]))
        res, _ = results_for(mutate=edit_file(".claude/skills/other-loop/SKILL.md",
                                              lambda t: "# 다른 루프\n\n판정은 `isolated-adversarial-verifier` 2명을 한 메시지에 띄운다.\n"))
        check("mix: «2명을» 처럼 조사가 붙은 인원 낱말도 읽는다(규칙 문장이 없으면 빨갛다)", only(res, "mix")
              and any("other-loop" in p for p in res["mix"]))
        res, _ = results_for(mutate=edit_file(".claude/skills/other-loop/SKILL.md",
                                              lambda t: "# 다른 루프\n\n격리 에이전트 여러 명을 한 메시지에 동시에 띄운다.\n"))
        check("mix: «격리 에이전트 여러 명» 도 띄우는 문장으로 읽는다", only(res, "mix") and any("other-loop" in p for p in res["mix"]))
        res, _ = results_for(mutate=edit_file(".claude/skills/other-loop/SKILL.md",
                                              lambda t: "# 다른 루프\n\n둘째 검증자를 띄운다. 리셋 뒤 셋째 줄을 본다.\n"))
        check("mix: «둘째·셋째·리셋» 은 인원 낱말이 아니다(초록)", all(not v for v in res.values()))
        def tbl_gap(root):
            _write(root, ".claude/skills/table-loop/SKILL.md",
                   f"| 자리 | 값 |\n|---|---|\n| P5 판정 | {_MIX_ANCHOR}. 한 명은 `model: \"opus\"` |\n"
                   "| P6 판정 | `isolated-adversarial-verifier` 2명 띄운다 |\n")
            roles_doc(lambda d: d["cross_check"]["sites"].update({".claude/skills/table-loop/SKILL.md": 1}))(root)
        res, _ = results_for(mutate=tbl_gap)
        check("mix: 표에서 규칙 문장 없는 행은 이웃 행에 규칙 문장이 있어도 빨갛다", only(res, "mix")
              and any("table-loop" in p and "띄우는 문장인데" in p for p in res["mix"]))
        # ── model_via: call(호출 인자로 모델까지 덮는 역할)
        def opus_ac(with_model):
            def f(root):
                roles_doc(lambda d: d["roles"]["ac_verifier"].update(model_alias="opus", model_via="call"))(root)
                if with_model:
                    for rel in _CALL_SITE_COUNTS:
                        edit_file(rel, lambda t: t.replace('`effort: \"xhigh\"`', '`model: \"opus\"`, `effort: \"xhigh\"`'))(root)
            return f
        res, _ = results_for(mutate=opus_ac(True))
        check("model_via: 호출 자리마다 model 인자가 있으면 정의와 별칭이 달라도 초록이다", all(not v for v in res.values()))
        def opus_form(form, model="opus", via=True):
            def f(root):
                if via:
                    roles_doc(lambda d: d["roles"]["ac_verifier"].update(model_alias="opus", model_via="call"))(root)
                for rel in _CALL_SITE_COUNTS:
                    edit_file(rel, lambda t: t.replace('`effort: \"xhigh\"`', form.replace("M", model)))(root)
            return f
        res, _ = results_for(mutate=opus_form('`model: "M"` 과 `effort: "xhigh"`'))
        check("model_via: «과» 로 이은 model 인자도 그 호출의 것으로 읽는다(초록)", all(not v for v in res.values()))
        res, _ = results_for(mutate=opus_form('`effort: "xhigh"`, `model: "M"`'))
        check("model_via: effort 뒤에 붙여 적은 model 인자도 그 호출의 것으로 읽는다(초록)", all(not v for v in res.values()))
        res, _ = results_for(mutate=opus_form('`model: "M"` 과 `effort: "xhigh"`', via=False))
        check("«과» 로 이은 문서는 opus 인데 정본은 sonnet 이면 calls 가 빨갛다", only(res, "calls")
              and any("모델 인자가 opus" in p for p in res["calls"]))
        res, _ = results_for(mutate=opus_form('`model: "M"`, `effort: "xhigh"`', model="sonnet"))
        check("model_via: 다른 모델이 적혀 있으면 «없다» 가 아니라 그 모델을 말한다", only(res, "calls")
              and any("모델 인자가 sonnet" in p for p in res["calls"]))
        res, _ = results_for(mutate=opus_ac(False))
        check("model_via: 호출 자리에서 model 인자가 빠지면 calls 만 빨갛다", only(res, "calls")
              and any("모델 인자" in p for p in res["calls"]))
        def opus_one_missing(root):
            opus_ac(True)(root)
            edit_file(".claude/skills/_shared/ac-trace.md",
                      lambda t: t.replace('`model: "opus"`, `effort: "xhigh"` 를 함께 넘긴다', '`effort: "xhigh"` 를 함께 넘긴다', 1))(root)
        res, _ = results_for(mutate=opus_one_missing)
        check("model_via: 한 자리에서만 model 인자가 빠져도(같은 파일 다른 줄에 있어도) calls 가 빨갛다", only(res, "calls")
              and any("모델 인자" in p and "ac-trace" in p for p in res["calls"]))
        def opus_same_line_mask(root):
            opus_ac(True)(root)
            edit_file(".claude/skills/qa-defect-fix/SKILL.md",
                      lambda t: t.replace('(Agent 호출에 `model: "opus"`, `effort: "xhigh"`)',
                                          '(판정 짝에서 한 명은 `model: "opus"` 로 띄운다. 이 검토자는 Agent 호출에 `effort: "xhigh"`)'))(root)
        res, _ = results_for(mutate=opus_same_line_mask)
        check("model_via: 같은 줄의 다른 호출에 있는 model 인자는 인정하지 않는다(가림 반례)", only(res, "calls")
              and any("qa-defect-fix" in p and "모델 인자" in p for p in res["calls"]))
        for name, repl in (("짧은 부정문", '(Agent 호출에 `model: "opus"` 없이 `effort: "xhigh"`)'),
                           ("짧은 가림", '(한 명은 `model: "opus"`, 이 검토자는 `effort: "xhigh"`)')):
            def short_mask(root, repl=repl):
                opus_ac(True)(root)
                edit_file(".claude/skills/qa-defect-fix/SKILL.md",
                          lambda t: t.replace('(Agent 호출에 `model: "opus"`, `effort: "xhigh"`)', repl))(root)
            res, _ = results_for(mutate=short_mask)
            check(f"model_via: {name}의 model 인자도 그 호출의 것으로 인정하지 않는다", only(res, "calls")
                  and any("qa-defect-fix" in p and "모델 인자" in p for p in res["calls"]))
        def doc_opus_roles_sonnet(root):
            for rel in _CALL_SITE_COUNTS:
                edit_file(rel, lambda t: t.replace('`effort: "xhigh"`', '`model: "opus"`, `effort: "xhigh"`'))(root)
        res, _ = results_for(mutate=doc_opus_roles_sonnet)
        check("문서의 호출 자리는 opus 인데 roles.json 은 sonnet 이면 calls 가 빨갛다(정본만 되돌린 경우)", only(res, "calls")
              and any("모델 인자가 opus" in p for p in res["calls"]))
        res, _ = results_for(mutate=edit_file(".claude/skills/other-loop/SKILL.md",
                                              lambda t: "# 다른 루프\n\n`isolated-adversarial-verifier` 네 명을 동시에 띄운다.\n"))
        check("mix: «네 명» 도 인원 낱말로 읽는다", only(res, "mix"))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["ac_verifier"].update(model_alias="opus")))
        check("model_via 없이 같은 정의 파일 역할의 별칭만 바꾸면 schema 가 빨갛다", bool(res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["roles"]["prescan"].update(model_via="call")))
        check("model_via: call 은 effort_via: call 역할에만 둔다(아니면 schema 빨강)", bool(res["schema"])
              and any("model_via" in p for p in res["schema"]))
        res, _ = results_for(mutate=roles_doc(lambda d: d["cross_check"]["sites"].update({_MIX_SITE: 2})))
        check("mix: sites 의 수가 찾은 수와 다르면 mix 만 빨갛다", only(res, "mix")
              and any("2개를 적었는데 1개" in p for p in res["mix"]))
        res, _ = results_for(mutate=edit_file(_MIX_SITE, lambda t: t.replace(
            "메인이 `isolated-adversarial-verifier` 를 정족수만큼 한 메시지에 스폰한다.\n",
            "메인이 `isolated-adversarial-verifier` 하나를 띄운다.\n")))
        check("mix: 한 명만 띄우는 문장은 띄우는 문장으로 세지 않는다(규칙 문장이 있어도 초록)", all(not v for v in res.values()))

        me = os.path.abspath(__file__)
        ok_root = _build_tree(sb, copy.deepcopy(base_roles), _OLD_TABLE)
        p = subprocess.run([sys.executable, me, "--root", ok_root], capture_output=True, text=True, timeout=60)
        check("맞는 트리에서 종료코드 0", p.returncode == 0 and "PASS" in p.stdout)
        bad_root = _build_tree(sb, copy.deepcopy(base_roles), _OLD_TABLE, skill_markers=False)
        p = subprocess.run([sys.executable, me, "--root", bad_root], capture_output=True, text=True, timeout=60)
        check("어긋난 트리에서 종료코드 1 이고 어느 대조인지 낸다", p.returncode == 1 and "✗ table" in p.stdout)
        p = subprocess.run([sys.executable, me, "--root", bad_root, "--check", "frontmatter", "--check", "usage"],
                           capture_output=True, text=True, timeout=60)
        check("--check 로 고른 대조만 돈다", p.returncode == 0 and "table" not in p.stdout)
        p = subprocess.run([sys.executable, me, "--root", bad_root, "--check", "nope"],
                           capture_output=True, text=True, timeout=60)
        check("모르는 --check 는 사용법 오류(2)", p.returncode == 2)
        p = subprocess.run([sys.executable, me, "--root", ok_root, "--json"], capture_output=True, text=True, timeout=60)
        try:
            jo = json.loads(p.stdout)
        except json.JSONDecodeError:
            jo = {}
        check("--json 은 대조별 문제 목록을 낸다", jo.get("ok") is True and set(jo.get("checks", {})) == set(CHECKS))
    except Exception as exc:  # noqa: BLE001 — 예상 밖 예외는 실패 한 건으로 세고 요약까지 간다(뒤 검사가 빠진 것은 MIN_CHECKS 가 잡는다)
        check(f"자기검증 본문이 예외 없이 끝난다 ({type(exc).__name__}: {str(exc)[:160]})", False)
    finally:
        shutil.rmtree(sb, ignore_errors=True)

    MIN_CHECKS = 142  # 지금 실제 건수(+5 모델이 갈린 역할 대조). 느슨하게 두면 검사 여럿이 사라져도 통과한다
    if ran[0] < MIN_CHECKS:
        fails.append(f"검사가 {ran[0]}건만 돌았다 — 최소 {MIN_CHECKS}건")
        print(f"   ✗ {fails[-1]}")
    print(f"[verify_roles] selftest {'FAIL' if fails else 'PASS'} ({len(fails)} 실패 · {ran[0]}건 돎, 최소 {MIN_CHECKS})")
    return 1 if fails else 0


# ---------------------------------------------------------------- 명령행
def main(argv=None):
    ap = argparse.ArgumentParser(prog="verify_roles", description="roles.json 정본과 실제 자리를 대조한다")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--root", default=DEFAULT_ROOT, help="대조할 트리(기본: 이 스크립트가 든 트리)")
    ap.add_argument("--check", action="append", choices=CHECKS, help="이 대조만 돈다(여러 번 줄 수 있다)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    checks = tuple(c for c in CHECKS if c in (a.check or CHECKS))
    results, nroles = run_checks(os.path.abspath(a.root), checks)
    bad = any(results.values())
    if a.json:
        print(json.dumps({"ok": not bad, "roles": nroles, "checks": results}, ensure_ascii=False, indent=2))
    else:
        print(f"[verify_roles] {os.path.join(a.root, ROLES_REL)}")
        print(render(results, nroles))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
