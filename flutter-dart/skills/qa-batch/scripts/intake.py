#!/usr/bin/env python3
"""intake — QA 신고 N건을 케이스 N건으로 옮긴다 (`/qa-batch` §0-pre 「일괄 접수」 · `references/intake.md`).

왜 스크립트인가 (G1). `/qa-batch` 는 **케이스가 이미 있는 것**만 받는데 실제 QA 회차는
**신고 N건**으로 온다. 그래서 신고를 케이스로 만드는 B1·B2 를 건마다 `qa-defect-loop` 로
돌려야 했고 — 그게 이 스킬이 없애려던 왕복 그 자체다(실전 1회차 2026-09-20 실측:
5건 · 2패스 · 도구 호출 약 60회). 절차는 qa-batch `references/intake.md`(나누기 전 SKILL.md §0-pre)가 정본이고, 이 파일은 그 절차를
**대신 돌려 준다**. 설계를 여기서 새로 하지 않는다.

  세 모드 — 무엇을 쓰나로 갈린다:

    --validate  명세만 검사한다. **원장을 한 바이트도 안 쓴다.**
    --plan      접수 표(사람 승인용) + **기기 순회 목록**(한 빌드로 무엇을 어느 순서로 찍나).
                증거 파일이 아직 없어도 된다 — 그게 이 모드의 용도다(찍기 «전»).
    --apply     원장에 옮긴다: new → set-kind/branch → set-expected → add-evidence ×N →
                set-sim → set-repro → set-phase B1 pass → set-phase B2 pass.

  지키는 성질 넷:

  ① **원장 쓰기는 `qa_case.py` 를 통해서만** 한다. `cases.json` 을 직접 열어 쓰지 않는다 —
     그 파일이 세우는 검사(I-1·I-6·해시·이미지 매직넘버)를 한 번에 건너뛰게 된다.
     **판정과 상수도 그 파일에서 빌려 온다**(import) — 종류별 요구를 여기에 베껴 쓰면
     `qa_case.py` 가 바뀔 때 두 곳이 갈라진다.
  ② **멱등.** 이미 들어간 것은 건너뛰고 빠진 것만 채운다. 두 번 돌려도 증거가 두 배가 되지
     않는다. 경로가 있는 증거는 **경로**로, 경로가 없는 증거(`repro_run`)는 note 에 박은
     **마커**(`[intake:repro_run#1]`)로 가린다.
  ③ **부분 실패에 안전.** 3건 중 2건이 막혀도 1건은 들어가고, 무엇이 왜 막혔는지 정확히 말한다.
     한 건 안에서 중간에 실패하면 그 건만 멈추고 다음 건으로 간다(그 건이 어디까지 갔는지 찍는다).
  ④ **기기 캡처는 여기서 하지 않는다.** 오케스트레이터가 단일 레인으로 찍고 그 경로를 명세에
     적어 `--apply` 로 넘긴다. `--plan` 의 «기기 순회 목록» 이 그 다리다.

  ⚠️ **`reports` 가 비면 실패다.** 0건이 조용히 「성공」이 되면 명세를 잘못 만든 회차가
     그대로 넘어간다 — 검사 대상이 없는 것과 문제가 없는 것은 같은 색이면 안 된다.

  사용:
    intake.py --spec <명세.json> --validate [--ledger <cases.json>] [--json]
    intake.py --spec <명세.json> --plan     [--ledger <cases.json>] [--json]
    intake.py --spec <명세.json> --apply    [--ledger <cases.json>] [--json]
    intake.py --selftest

  exit: 0 정상 · 1 막힌 건이 있다 · 2 사용법·명세를 읽을 수 없다

  명세 형식(다섯 칸 = id · 제목 · 기능 · 종류 · 기대출처 — `references/intake.md` 의 접수 표):

    {
      "round": "260921",
      "sim": {"udid": "<UDID>", "device": "iPhone 16 Pro"},
      "reports": [
        {"id": "260921-mailbox-riv-replace", "feature": "mailbox", "kind": "asset",
         "title": "<신고 요지>", "raw": "<신고 원문 그대로>",
         "branch": "fix/qa-mailbox-riv",
         "expected": {"source": "figma", "ref": "4060:10473", "text": "<원래 뭐가 맞나>"},
         "evidence": {"capture": "<지금 화면 경로>",
                      "control": "<정상 쪽 — 시안 렌더·납품 파일>",
                      "repro": [{"result": "success", "note": "<무엇을 했더니>"}],
                      "extra": [{"kind": "log", "note": "<덧붙일 것>"}],
                      "build_defines": {"QA_TUTORIAL_STEP": "bag1"}},
         "recipe": "<기기·계정·절차>",
         "screen": "홈 → 우체통", "order": 2,
         "sim": {"udid": "<이 건만 다른 기기>", "device": "..."}}
      ]
    }

  · `kind` 를 빼면 `defect` 다 — 그러면 재현 성공 **2회**와 **실제 이미지** 대조군을 요구받는다.
  · `branch` 는 **선택**이다(G8). 자리표시자 `dev` 를 넣지 마라 — 진짜 브랜치는 0b 가 박는다.
  · `sim` 은 최상위가 기본값이고 건마다 덮을 수 있다. 빠지면 B2=pass 가 I-1 로 막힌다
    (원장은 「시뮬을 켠 적이 없다」로 읽는다).

  «고치지 않는 결말» 레인 (G32 · 2026-09-22). B1 에서 이미 서버 탓·결함 아님으로 끝나는 신고가
  있다. 그러면 기기 재현(B2)이 없어서 `capture`·`control`·`repro` 를 요구하는 기본 레인이
  성립하지 않고, 지난 회차는 그 두 건을 명세에서 빼고 손으로 쳤다 — §0-pre 가 없애려던 손
  작업 그 자체다. 그래서 신고에 `resolution` 을 달면 레인이 갈린다:

    {"id": …, "resolution": "server_side",
     "resolution_why": "<왜 그렇게 판정했나 — not_a_defect 는 필수>",
     "evidence": {"capture": "<화면은 그래도 한 장 남긴다>",
                  "extra": [{"kind": "probe", "note": "<API 프로브 결과 — server_side 는 필수>"}]}}

  · 값은 `server_side` · `not_a_defect` 둘뿐이다. 나머지 결말(`fixed`·`cannot_reproduce`…)은
    접수 시점에 알 수 있는 것이 아니라 뒤 단계가 발급한다.
  · 요구가 바뀐다 — 대조군·재현·레시피·`sim.udid` 를 안 묻고, 대신 `server_side` 는 프로브
    증거를, `not_a_defect` 는 판정 근거(`resolution_why`)를 요구한다. **캡처는 그대로 받는다**
    (원장 I-9: 「서버가 그 값을 줬다」와 「화면이 그렇게 보인다」는 다른 사실이다).
  · `--apply` 는 new → set-expected → add-evidence → set-phase B1 pass → set-resolution 순으로
    친다. **B2 를 손으로 pass 시키지 않는다** — 기기 재현이 없었다는 것이 이 레인의 사실이고,
    `set-resolution` 이 그 자리를 알아서 접는다(`server_side` 는 B2 를 프로브로 대체해 `na` 로
    발급한다 — 그래서 증거가 **먼저** 들어가 있어야 한다).

  빌드 define 축 (G28 · 2026-09-22). 한 화면이 `--dart-define` 으로만 나오면 그 캡처는 목록
  빌드와 **같은 빌드에 못 담긴다**(지난 회차 10컷에 빌드가 5회 들었다). `evidence.build_defines`
  에 그 집합을 적으면 `--plan` 의 순회 목록이 define 집합별로 그룹을 갈라 「빌드 N회」를 위에
  세고, 마지막 그룹이 실앱(빈 define)인지 표시한다. `{"KEY": "값"}` 도 `["KEY=값"]` 도 받는다.
  건 전체에 걸려면 `evidence.build_defines`, 캡처 한 장만 다르면 그 캡처 항목 안에 쓴다.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    "..", "..", "..", ".."))
DEFAULT_QA_CASE = os.path.join(ROOT, ".claude", "skills", "qa-defect-loop", "scripts", "qa_case.py")
DEFAULT_LEDGER = os.path.join(ROOT, "docs", "renew-guide", "qa-cases", "cases.json")

# 케이스 id = `<YYMMDD>-<기능>-<증상>`. 실제 원장 83건이 전부 이 모양이다(2026-09-21 실측).
ID_RE = re.compile(r"^\d{6}-[a-z0-9]+(?:-[a-z0-9]+)+$")
# 경로 없는 증거를 두 번 넣지 않으려고 note 끝에 박는 마커. **회차 이름을 안 넣는다** —
# 같은 명세를 다른 `round` 로 다시 돌려도 멱등이어야 하기 때문.
MARK = "[intake:{kind}#{n}]"
# 접수 시점에 **알 수 있는** 결말 둘. 나머지(`fixed`·`cannot_reproduce`·`wontfix`·
# `fixed_elsewhere`)는 뒤 단계가 발급하는 것이라 명세가 미리 박을 수 없다 — 받아 주면
# 접수가 B3~B6 를 건너뛰는 통로가 된다.
INTAKE_RESOLUTIONS = ("server_side", "not_a_defect")
# 결말 근거를 원장에 남길 때 쓰는 마커(멱등 판정용).
RESOLUTION_MARK = "[intake:resolution#1]"
DEFINE_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*$")


def defines_key(raw):
    """빌드 define 집합을 **한 문자열**로 접는다 — 표기가 달라도 같은 빌드면 같은 키.

    `{"QA_TUTORIAL_STEP": "bag1"}` 와 `["QA_TUTORIAL_STEP=bag1"]` 는 같은 값이고, 키 순서도
    뜻이 없다(정렬해서 접는다). 빈 집합 = 실앱(define 없는 빌드).
    ⚠️ 모양이 이상하면 «없음» 으로 접지 말고 던진다 — 조용히 빈 집합이 되면 그 캡처가
       실앱 그룹에 섞여 「빌드 한 번이면 된다」로 잘못 세어진다.
    """
    if raw is None:
        return ""
    pairs = {}
    if isinstance(raw, dict):
        items = list(raw.items())
    elif isinstance(raw, (list, tuple)):
        items = []
        for x in raw:
            if not isinstance(x, str):
                raise ValueError(f"build_defines 항목은 'KEY=값' 문자열이어야 한다: {x!r}")
            k, _, v = x.partition("=")
            items.append((k, v))
    elif isinstance(raw, str):
        k, _, v = raw.partition("=")
        items = [(k, v)]
    else:
        raise ValueError(f"build_defines 는 객체나 배열이어야 한다(받은 것: {type(raw).__name__})")
    for k, v in items:
        k = (k or "").strip()
        if not DEFINE_KEY_RE.match(k):
            raise ValueError(f"build_defines 키가 dart-define 이름이 아니다: {k!r}")
        if v is None:
            v = ""
        if not isinstance(v, (str, int, bool)):
            raise ValueError(f"build_defines 값은 문자열·숫자여야 한다: {k}={v!r}")
        v = str(v).strip()
        if k in pairs and pairs[k] != v:
            raise ValueError(f"build_defines 에 같은 키가 다른 값으로 두 번 들었다: {k}")
        pairs[k] = v
    return " ".join(f"{k}={pairs[k]}" if pairs[k] else k for k in sorted(pairs))


# ─────────────────────────────────────────────────────────────── qa_case 빌려 오기
def load_qa_case(path):
    """`qa_case.py` 를 모듈로 읽는다 — **판정·상수만** 빌리고 쓰기는 CLI 로만 한다.

    베껴 쓰지 않는 이유: 종류별 요구(재현 횟수·대조군 형식·이미지 문턱)가 두 곳에 있으면
    한쪽만 바뀌는 날 이 스크립트가 원장보다 헐거워진다 — 그때 접수는 통과하는데 `set-phase`
    가 막히고, 그 사이에 원장은 반쯤 채워진 채 남는다.
    ⚠️ 증거 경로는 **그 파일의 `ROOT`** 기준으로 풀린다(qa_case.py 가 그렇게 검사한다).
    """
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    spec = importlib.util.spec_from_file_location("qa_case_for_intake", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def stub_case(kind, resolution=None):
    """종류 판정에 먹일 최소 케이스 — `qa_case` 의 순수 함수가 보는 두 키만 든다.

    ⚠️ `resolution` 을 같이 실어야 «고치지 않는 결말» 의 완화(재현 1회·대조군 면제)를
       원장과 **같은 함수**가 판정한다. 여기서 따로 접으면 두 곳이 갈라진다.
    """
    return {"kind": kind, "resolution": resolution}


def spec_template():
    """빈 명세 한 장. **문서의 예시가 썩지 않게** 자기검증이 이걸 자기 검사기에 먹인다.

    (경로만 사람이 채우면 그대로 도는 모양이어야 한다 — 파일 실재는 `--plan` 기준으로 본다.)
    """
    return {
        "round": "<YYMMDD>",
        "sim": {"udid": "<이 회차가 소유한 UDID>", "device": "iPhone 16 Pro"},
        "reports": [
            {"id": "260921-mailbox-riv-replace", "feature": "mailbox", "kind": "asset",
             "title": "우체통 일러스트를 새 riv 로 교체", "order": 1, "screen": "홈 → 우체통",
             "raw": "<QA 가 말한 문장 그대로 — 요약하면 거부된다>",
             "expected": {"source": "figma", "ref": "4060:10473",
                          "text": "<원래는 뭐가 맞나 — 한 줄>"},
             "evidence": {
                 "capture": "docs/designs/handoff/qa-round-260921/mailbox-now.png",
                 "control": "docs/designs/handoff/qa-round-260921/inputs/mailbox_new.riv",
                 "repro": [{"result": "success", "note": "<무엇을 했더니>"}]},
             "recipe": "<기기·계정·절차>"},
            {"id": "260921-home-signpost-drag-dead", "feature": "home", "order": 2,
             "title": "홈 편집 모드에서 팻말만 안 끌린다", "screen": "홈 → 편집 모드",
             "raw": "<QA 가 말한 문장 그대로>",
             "expected": {"source": "user", "ref": "<사용자가 말한 문장 그대로>",
                          "text": "<원래는 뭐가 맞나>"},
             "evidence": {
                 # 그 화면이 `--dart-define` 으로만 나오면 여기에 적는다 — 순회 목록이 define
                 # 집합별로 그룹을 갈라 「빌드 N회」를 센다(G28). `["KEY=값"]` 꼴도 된다.
                 "build_defines": {"QA_TUTORIAL_STEP": "bag1"},
                 "capture": "docs/designs/handoff/qa-round-260921/signpost-now.png",
                 "control": "docs/designs/handoff/qa-round-260921/signpost-ok.png",
                 "repro": [{"result": "success", "note": "<1회차 — 무엇을 했더니>"},
                           {"result": "success", "note": "<2회차 — 앱 재시작 뒤 같은 절차>"}]},
             "recipe": "<기기·계정·절차>"},
            # 「고치지 않는 결말」 레인(G32) — B1 에서 이미 서버 탓으로 끝난 신고.
            # 대조군·재현·레시피를 안 묻는 대신 프로브 증거를 요구한다. 캡처는 그대로 받는다.
            {"id": "260921-chat-answer-blank", "feature": "chat_conversation", "order": 3,
             "title": "대화 2단계 답변이 빈 문장으로 온다", "screen": "감정대화 → S2",
             "raw": "<QA 가 말한 문장 그대로>",
             "resolution": "server_side",
             "resolution_why": "<왜 서버 탓이라고 판정했나 — 한 줄>",
             "expected": {"source": "user", "ref": "<사용자가 말한 문장 그대로>",
                          "text": "<원래는 뭐가 맞나>"},
             "evidence": {
                 "capture": "docs/designs/handoff/qa-round-260921/chat-blank.png",
                 "extra": [{"kind": "probe",
                            "note": "<프로브 결과 — 표본 수까지. 서버가 준 값 그대로>"}]}},
        ],
    }


# ─────────────────────────────────────────────────────────────── 순수 — 명세 펴기
def _as_items(raw, defines=None):
    """`"a.png"` · `["a.png", …]` · `[{"path":…, "note":…}, …]` 를 한 모양으로 편다.

    `defines` 는 그 건 전체에 걸린 빌드 define(키 문자열)이고, 항목이 자기 `build_defines` 를
    들고 있으면 그 항목만 덮는다. 모양이 이상하면 `defines_error` 에 사유를 담아 보낸다 —
    여기서 던지면 명세 한 줄 때문에 `--plan` 표가 통째로 안 나온다(검사는 check_report 가 한다).
    """
    def item(path, note="", raw_def=None):
        d, err = defines or "", None
        if raw_def is not None:
            try:
                d = defines_key(raw_def)
            except ValueError as exc:
                d, err = defines or "", str(exc)
        return {"path": path, "note": note, "defines": d, "defines_error": err}

    if raw is None:
        return []
    if isinstance(raw, (str, os.PathLike)):
        return [item(str(raw))]
    if isinstance(raw, dict):
        return [item(raw.get("path"), raw.get("note") or "", raw.get("build_defines"))]
    out = []
    for x in raw:
        if isinstance(x, (str, os.PathLike)):
            out.append(item(str(x)))
        elif isinstance(x, dict):
            out.append(item(x.get("path"), x.get("note") or "", x.get("build_defines")))
        else:
            out.append(item(None))
    return out


def normalize(rep, defaults, index):
    """신고 한 건을 한 모양으로 편다. **검사하지 않는다**(검사는 `check_report`)."""
    ev = rep.get("evidence") or {}
    try:
        defines, defines_error = defines_key(ev.get("build_defines")), None
    except ValueError as exc:
        defines, defines_error = "", str(exc)
    sim = rep.get("sim") or defaults.get("sim") or {}
    repros = []
    for x in (ev.get("repro") or []):
        if isinstance(x, dict):
            repros.append({"result": x.get("result") or "success", "note": x.get("note") or ""})
        else:
            repros.append({"result": "success", "note": str(x)})
    extras = []
    for x in (ev.get("extra") or []):
        if isinstance(x, dict):
            extras.append({"kind": x.get("kind"), "path": x.get("path"),
                           "note": x.get("note") or "", "result": x.get("result")})
    return {
        "index": index,
        "id": (rep.get("id") or "").strip(),
        "feature": (rep.get("feature") or "").strip(),
        # ⚠️ 종류는 «명세가 말했나» 를 기억한다. 안 말했으면 `--kind` 를 안 넘겨 원장의
        #    기본값(defect)이 그대로 서게 둔다 — 기본값을 여기서 다시 쓰면 두 곳이 된다.
        "kind": (rep.get("kind") or None),
        "title": (rep.get("title") or "").strip(),
        "raw": rep.get("raw") or "",
        "branch": (rep.get("branch") or None),
        "recipe": (rep.get("recipe") or "").strip(),
        "screen": (rep.get("screen") or "").strip(),
        "order": rep.get("order"),
        "sim": {"udid": (sim.get("udid") or "").strip(), "device": (sim.get("device") or "").strip()},
        "expected": {
            "source": ((rep.get("expected") or {}).get("source") or "").strip(),
            "ref": ((rep.get("expected") or {}).get("ref") or "").strip(),
            "text": ((rep.get("expected") or {}).get("text") or "").strip(),
        },
        "captures": _as_items(ev.get("capture"), defines),
        "controls": _as_items(ev.get("control"), defines),
        "repros": repros,
        "extras": extras,
        # 접수 시점에 이미 정해진 «고치지 않는 결말»(G32). None 이면 보통 레인.
        "resolution": (rep.get("resolution") or None),
        "resolution_why": (rep.get("resolution_why") or "").strip(),
        "defines": defines,
        "defines_error": defines_error,
    }


def load_spec(path):
    with open(path, encoding="utf-8") as fh:
        spec = json.load(fh)
    if not isinstance(spec, dict):
        raise ValueError("명세의 최상위는 객체여야 한다")
    defaults = {"sim": spec.get("sim") or {}}
    reports = spec.get("reports")
    if reports is None:
        raise ValueError("`reports` 키가 없다")
    if not isinstance(reports, list):
        raise ValueError("`reports` 는 배열이어야 한다")
    return {
        "round": str(spec.get("round") or "").strip(),
        "reports": [normalize(r, defaults, i) for i, r in enumerate(reports)],
    }


# ─────────────────────────────────────────────────────────────── 순수 — 검사
def _file_state(qc, rel):
    """(실재하나, 절대경로, 바이트수)."""
    if not rel:
        return False, None, 0
    full = os.path.join(qc.ROOT, rel)
    if not os.path.isfile(full):
        return False, full, 0
    return True, full, os.path.getsize(full)


def _is_image(qc, full):
    with open(full, "rb") as fh:
        head = fh.read(8)
    return any(head.startswith(m) for m in qc.IMAGE_MAGIC)


def _sha(full):
    h = hashlib.sha256()
    with open(full, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def check_report(n, qc, seen, strict_files=True):
    """신고 한 건이 접수 가능한가 — 오류 문자열 목록(빈 목록 = 통과).

    `strict_files=False` 는 `--plan` 전용이다: 그때는 증거를 «아직 안 찍었다» 로 읽는다
    (기기 순회 목록이 바로 그걸 찍으라고 내는 표다). `--validate`·`--apply` 는 참이다.
    """
    e = []
    t = f"#{n['index'] + 1}"
    cid = n["id"]
    if not cid:
        e.append(f"{t} id 가 없다")
    elif not ID_RE.match(cid):
        e.append(f"{t} id 형식이 아니다: {cid!r} — `<YYMMDD>-<기능>-<증상>`(소문자·숫자·하이픈)")
    if cid and cid in seen:
        e.append(f"{t} 명세 안에서 id 가 겹친다: {cid}")
    t = f"[{cid or t}]"
    if not n["feature"]:
        e.append(f"{t} feature 가 없다")
    if not n["title"]:
        e.append(f"{t} title 이 없다")
    # `new` 가 5자 미만을 거부한다 — 여기서 먼저 잡아야 절반만 들어가는 일이 없다.
    if len(n["raw"].strip()) < 5:
        e.append(f"{t} 신고 원문(raw)이 너무 짧다({len(n['raw'].strip())}자) — "
                 "요약하지 말고 QA 가 말한 문장을 그대로 넣어라")
    if n["kind"] is not None and n["kind"] not in qc.CASE_KINDS:
        e.append(f"{t} kind 불명: {n['kind']!r} ({'|'.join(sorted(qc.CASE_KINDS))})")
    if n["branch"]:
        try:
            qc._check_branch_name(n["branch"])
        except ValueError as exc:
            e.append(f"{t} branch: {exc}")
        if n["branch"] in ("dev", "main"):
            e.append(f"{t} branch 가 자리표시자다({n['branch']}) — `branch` 는 선택이니 "
                     "접수 때는 **빼라**. 진짜 브랜치는 0b 가 `set-branch` 로 박는다(G8)")
    no_fix = n["resolution"] is not None
    if no_fix and n["resolution"] not in INTAKE_RESOLUTIONS:
        known = "|".join(INTAKE_RESOLUTIONS)
        if n["resolution"] in qc.RESOLUTIONS:
            e.append(f"{t} resolution {n['resolution']!r} 는 접수가 박을 결말이 아니다({known}) — "
                     "나머지 결말은 뒤 단계가 발급한다")
        else:
            e.append(f"{t} resolution 불명: {n['resolution']!r} ({known})")
    # ⚠️ 아래 둘은 **B2=pass 가 요구하는 것**이다. 기기 재현이 아예 없는 「고치지 않는 결말」
    #    레인은 B2 를 안 밟으므로 묻지 않는다 — 대신 그 레인은 프로브·판정 근거를 요구받는다.
    if not no_fix:
        if not n["recipe"]:
            e.append(f"{t} recipe 가 없다 — B2=pass 가 재현 레시피를 요구한다(I-1)")
        if not n["sim"]["udid"]:
            e.append(f"{t} sim.udid 가 없다 — B2=pass 는 「시뮬을 켠 적이 있나」를 본다(I-1). "
                     "최상위 `sim` 으로 한 번에 줘도 된다")

    src, ref = n["expected"]["source"], n["expected"]["ref"]
    if not src:
        e.append(f"{t} 기대동작 출처(expected.source)가 없다 — «원래는 뭐가 맞나» 가 "
                 f"없으면 지어낸 정상 위에서 고치게 된다(I-8). "
                 f"({'|'.join(sorted(qc.EXPECTED_SOURCES))})")
    elif src not in qc.EXPECTED_SOURCES:
        e.append(f"{t} expected.source 불명: {src!r} ({'|'.join(sorted(qc.EXPECTED_SOURCES))})")
    elif not ref:
        e.append(f"{t} expected.ref 가 없다")
    else:
        # `qa_case._check_expected_ref` 와 **같은 규칙**을 미리 태운다(그쪽은 die 라 import 로
        # 직접 못 쓴다). 출처별 요구가 한 곳에서만 바뀌도록 아래도 그 함수를 따라 적었다.
        if src == "figma" and not qc.FIGMA_REF_RE.search(ref):
            e.append(f"{t} figma 근거는 node-id 여야 한다(예 4060:10473): {ref!r}")
        elif src == "user" and len(ref.strip()) < 5:
            e.append(f"{t} user 근거는 사용자가 말한 문장을 그대로 적어라")
        elif src in ("code", "spec", "origin_app"):
            m = qc.FILE_LINE_RE.search(ref)
            p = m.group(1) if m else ref.split()[0].split("§")[0].split("#")[0]
            cands = [p, os.path.join(qc.ROOT, p)]
            if src == "origin_app":
                cands.append(os.path.join(os.path.dirname(qc.ROOT), "origin-app", p))
            if not any(os.path.exists(x) for x in cands):
                e.append(f"{t} 기대동작 근거가 실재하지 않는다: {p}")
    if not n["expected"]["text"]:
        e.append(f"{t} expected.text 가 없다 — 「원래 뭐가 맞나」를 한 줄로 적어라")

    # ── 종류별 요구. **판정은 qa_case 가 한다** — 표를 여기 베끼면 두 곳이 갈라진다.
    case = stub_case(n["kind"], n["resolution"])
    want = qc.required_repro_successes(case)
    ok_runs = [r for r in n["repros"] if r["result"] == "success"]
    for r in n["repros"]:
        if r["result"] not in ("success", "fail"):
            e.append(f"{t} repro.result 는 success|fail 이다: {r['result']!r}")
    if no_fix:
        want = 0                     # 기기 재현이 없었다는 것이 이 레인의 사실이다
    if len(ok_runs) < want:
        e.append(f"{t} 재현 성공 {len(ok_runs)}건 — 이 종류(kind={qc.case_kind(case)})는 "
                 f"{want}건이 필요하다"
                 + ("(1회는 우연·타이밍일 수 있다)" if want > 1 else ""))
    if not n["captures"]:
        e.append(f"{t} 결함 캡처(evidence.capture)가 없다 — «지금 화면» 이 없으면 전/후가 안 선다")
    if qc.needs_control_capture(case) and not n["controls"]:
        e.append(f"{t} 대조군(evidence.control)이 없다 — «무엇과 비교해 틀렸나» 가 사라진다"
                 + ("(change·asset 은 시안 렌더·납품 파일도 대조군이 된다)"
                    if qc.is_relaxed_kind(case) else ""))

    # ── 「고치지 않는 결말」 레인의 요구. 캡처·대조군·재현을 안 묻는 대신 **이쪽을 묻는다** —
    #    안 물으면 그냥 검사를 끈 레인이 된다.
    if no_fix and n["resolution"] == "server_side":
        if not any(x["kind"] == "probe" for x in n["extras"]):
            e.append(f"{t} server_side 인데 프로브 증거가 없다 — "
                     "`evidence.extra` 에 `{\"kind\": \"probe\", \"note\": …}` 로 넣어라"
                     "(원장 I-9 가 닫을 때 요구한다. 추정으로 서버 탓을 하지 않는다)")
    if no_fix and n["resolution"] == "not_a_defect":
        if len(n["resolution_why"]) < 10:
            e.append(f"{t} not_a_defect 인데 판정 근거(resolution_why)가 없다 — "
                     "«무엇을 보고 결함이 아니라고 했나» 를 한 줄로 남겨라"
                     f"(지금 {len(n['resolution_why'])}자)")
    if n["resolution_why"] and not no_fix:
        e.append(f"{t} resolution 없이 resolution_why 만 있다 — 결말을 안 박으면 그 문장은 "
                 "아무 데도 안 남는다")

    # ── 빌드 define 축(G28). 모양이 틀리면 조용히 «없음» 으로 접지 않는다 —
    #    접히는 순간 그 캡처가 실앱 그룹에 섞여 「빌드 한 번이면 된다」로 잘못 세어진다.
    if n["defines_error"]:
        e.append(f"{t} evidence.build_defines: {n['defines_error']}")
    for it in n["captures"] + n["controls"]:
        if it.get("defines_error"):
            e.append(f"{t} {it['path']} 의 build_defines: {it['defines_error']}")

    # ── 증거 파일 — 실재·형식. `--plan` 은 「아직 안 찍음」이라 건너뛴다.
    shas = {}
    for kind, items in (("capture", n["captures"]), ("control_capture", n["controls"])):
        must_img = qc.evidence_must_be_image(case, kind)
        for it in items:
            rel = it["path"]
            if not rel:
                e.append(f"{t} {kind} 증거에 path 가 없다")
                continue
            exists, full, size = _file_state(qc, rel)
            if not exists:
                if strict_files:
                    e.append(f"{t} {kind} 파일이 없다: {rel} (기준 {qc.ROOT})")
                continue
            if must_img:
                if not _is_image(qc, full):
                    e.append(f"{t} {kind} 는 실제 이미지여야 한다 — {rel} 는 이미지가 아니다")
                elif size < qc.MIN_IMAGE_BYTES:
                    e.append(f"{t} {kind} {rel} 가 {size}바이트다 — 시뮬 캡처가 아니다")
            elif size < qc.MIN_ARTIFACT_BYTES:
                e.append(f"{t} {kind} {rel} 가 {size}바이트다 — 빈 파일은 대조군이 아니다"
                         f"(최소 {qc.MIN_ARTIFACT_BYTES}바이트)")
            shas.setdefault(_sha(full), []).append((kind, rel))
    for sha, rows in shas.items():
        if len({k for k, _ in rows}) > 1:
            e.append(f"{t} 같은 파일({sha[:8]})을 서로 다른 역할로 냈다: "
                     + ", ".join(f"{k}={p}" for k, p in rows)
                     + " — 원장이 거부한다(전/후가 같은 그림이면 아무것도 안 보여 준다)")

    for x in n["extras"]:
        if x["kind"] not in qc.EVIDENCE_KINDS:
            e.append(f"{t} extra.kind 불명: {x['kind']!r}")
            continue
        if x["kind"] in qc.IMAGE_KINDS:
            e.append(f"{t} extra 로는 이미지 증거를 넣지 마라({x['kind']}) — "
                     "capture·control 자리를 쓰거나 B3 가 등록한다")
        if x["kind"] in qc.PATH_REQUIRED:
            exists, _, _ = _file_state(qc, x["path"])
            if not x["path"]:
                e.append(f"{t} extra {x['kind']} 에는 path 가 필요하다")
            elif strict_files and not exists:
                e.append(f"{t} extra {x['kind']} 파일이 없다: {x['path']}")
        if not (x["note"] or "").strip() and x["kind"] not in qc.PATH_REQUIRED:
            e.append(f"{t} extra {x['kind']} 에 note 가 없다")
    return e


def check_spec(spec, qc, strict_files=True):
    """(케이스별 오류 dict, 명세 전체 오류 목록)."""
    top = []
    if not spec["reports"]:
        # ⚠️ 0건을 조용히 「성공」으로 만들면 명세를 잘못 만든 회차가 그대로 지나간다.
        top.append("`reports` 가 비었다 — 접수할 신고가 0건이면 그건 성공이 아니라 명세 오류다")
    per, seen = {}, set()
    for n in spec["reports"]:
        errs = check_report(n, qc, seen, strict_files=strict_files)
        if n["id"]:
            seen.add(n["id"])
        per[n["id"] or f"#{n['index'] + 1}"] = errs
    return per, top


# ─────────────────────────────────────────────────────────────── 순수 — 단계 계산
def _ev_of(case, kind):
    return [x for x in (case.get("evidence") or []) if x.get("kind") == kind]


def _has_path(case, kind, rel):
    return any(x.get("path") == rel for x in _ev_of(case, kind))


def _has_mark(case, kind, mark):
    return any(mark in (x.get("note") or "") for x in _ev_of(case, kind))


def plan_steps(n, case, qc):
    """이 신고를 원장에 앉히기까지 남은 `qa_case.py` 호출들.

    `case` 가 None 이면 «아직 없는 케이스». 각 원소는
    `{"label": 사람이 읽는 말, "argv": [...], "skip": None|"이미 …"}`.
    **순서가 계약이다** — I-6 이 B1 을 B2 보다 먼저 요구하고, `set-repro --confirmed true`
    는 재현 성공 기록이 먼저 들어와 있어야 통과한다.
    """
    cid = n["id"]
    steps = []

    def add(label, argv, skip=None):
        steps.append({"label": label, "argv": argv, "skip": skip})

    if case is None:
        argv = ["new", cid, "--title", n["title"], "--feature", n["feature"], "--raw", n["raw"]]
        if n["kind"]:
            argv += ["--kind", n["kind"]]
        if n["branch"]:
            argv += ["--branch", n["branch"]]
        add("케이스 생성", argv)
        case = {}      # 아래 비교들이 «아무것도 없다» 로 읽게 한다
        fresh = True
    else:
        fresh = False
        add("케이스 생성", ["new", cid, "--title", n["title"], "--feature", n["feature"],
                        "--raw", n["raw"]], skip="이미 있는 케이스")

    if n["kind"] and not fresh and qc.case_kind(case) != n["kind"]:
        add("종류 고쳐 적기", ["set-kind", cid, n["kind"]])
    elif n["kind"]:
        add("종류 고쳐 적기", ["set-kind", cid, n["kind"]],
            skip=("생성 때 같이 넣는다" if fresh else f"이미 {n['kind']}"))

    if n["branch"]:
        if not fresh and (case.get("branch") or None) != n["branch"]:
            add("브랜치 적기", ["set-branch", cid, "--branch", n["branch"]])
        else:
            add("브랜치 적기", ["set-branch", cid, "--branch", n["branch"]],
                skip=("생성 때 같이 넣는다" if fresh else "이미 같은 브랜치"))

    exp = case.get("expected") or {}
    want_exp = n["expected"]
    same_exp = (exp.get("source") == want_exp["source"] and exp.get("ref") == want_exp["ref"]
                and exp.get("text") == want_exp["text"])
    add("기대동작 출처", ["set-expected", cid, "--source", want_exp["source"],
                    "--ref", want_exp["ref"], "--text", want_exp["text"]],
        skip="이미 같은 값" if same_exp else None)

    for kind, items in (("capture", n["captures"]), ("control_capture", n["controls"])):
        for it in items:
            argv = ["add-evidence", cid, "--kind", kind, "--path", it["path"]]
            if it["note"]:
                argv += ["--note", it["note"]]
            add(f"{kind} 등록 {it['path']}", argv,
                skip="이미 등록된 경로" if _has_path(case, kind, it["path"]) else None)

    for i, r in enumerate(n["repros"], start=1):
        mark = MARK.format(kind="repro_run", n=i)
        note = (r["note"] + " " if r["note"] else "") + mark
        add(f"재현 시도 {i} ({r['result']})",
            ["add-evidence", cid, "--kind", "repro_run", "--result", r["result"], "--note", note],
            skip="이미 등록(마커)" if _has_mark(case, "repro_run", mark) else None)

    for i, x in enumerate(n["extras"], start=1):
        mark = MARK.format(kind=x["kind"], n=i)
        note = ((x["note"] + " ") if x["note"] else "") + mark
        argv = ["add-evidence", cid, "--kind", x["kind"], "--note", note]
        if x["path"]:
            argv += ["--path", x["path"]]
        if x["result"]:
            argv += ["--result", x["result"]]
        dup = (_has_path(case, x["kind"], x["path"]) if x["path"]
               else _has_mark(case, x["kind"], mark))
        add(f"덧붙인 증거 {x['kind']} {i}", argv, skip="이미 등록" if dup else None)

    sim = case.get("sim") or {}
    if n["sim"]["udid"]:
        argv = ["set-sim", cid, n["sim"]["udid"]]
        if n["sim"]["device"]:
            argv += ["--device", n["sim"]["device"]]
        same_sim = (sim.get("udid") == n["sim"]["udid"]
                    and (sim.get("device") or "") == n["sim"]["device"])
        add("시뮬 기록", argv, skip="이미 같은 기기" if same_sim else None)

    if n["resolution"]:
        # ── 「고치지 않는 결말」 레인(G32). **B2 를 밟지 않는다** — 기기 재현이 없었다는 것이
        #    이 레인의 사실이고, 억지로 pass 를 주면 원장 I-1 이 (옳게) 막는다.
        #    결말은 **맨 끝**이다: `set-resolution server_side` 가 프로브 증거를 요구하도록
        #    원장이 조여지는 중이라(2026-09-22), 증거가 먼저 들어가 있어야 한다.
        if n["resolution_why"]:
            note = f"결말 {n['resolution']} 근거: {n['resolution_why']} {RESOLUTION_MARK}"
            add("결말 근거 남기기", ["add-evidence", cid, "--kind", "log", "--note", note],
                skip="이미 등록(마커)" if _has_mark(case, "log", RESOLUTION_MARK) else None)
        st = ((case.get("phases") or {}).get("B1") or {}).get("state")
        add("B1 pass", ["set-phase", cid, "B1", "pass"],
            skip="이미 B1=pass" if st == "pass" else None)
        add(f"결말 {n['resolution']}", ["set-resolution", cid, n["resolution"]],
            skip=f"이미 {n['resolution']}" if case.get("resolution") == n["resolution"] else None)
        return steps

    rep = case.get("repro") or {}
    same_repro = bool(rep.get("confirmed")) and (rep.get("recipe") or "") == n["recipe"]
    add("재현 확정", ["set-repro", cid, "--confirmed", "true", "--recipe", n["recipe"]],
        skip="이미 확정·같은 레시피" if same_repro else None)

    for p in ("B1", "B2"):
        st = ((case.get("phases") or {}).get(p) or {}).get("state")
        add(f"{p} pass", ["set-phase", cid, p, "pass"],
            skip=f"이미 {p}=pass" if st == "pass" else None)
    return steps


# ─────────────────────────────────────────────────────────────── 순수 — 순회 목록
def shots_of(n, qc, ledger_case=None):
    """이 건에서 **기기로 찍어야 하는 것**. 이미 파일이 있으면 「있음」으로 표시한다.

    `defines` 는 그 컷을 찍으려면 필요한 빌드 define 집합(빈 문자열 = 실앱)이다 — 순회 목록이
    그것으로 그룹을 갈라 「빌드 N회」를 센다(G28).
    """
    case = stub_case(n["kind"], n["resolution"])
    out = []
    for it in n["captures"]:
        exists, _, _ = _file_state(qc, it["path"])
        out.append({"what": "결함 캡처", "path": it["path"], "have": exists, "device": True,
                    "defines": it.get("defines") or ""})
    if qc.needs_control_capture(case):
        on_device = qc.evidence_must_be_image(case, "control_capture")
        for it in (n["controls"] or [{"path": None}]):
            exists, _, _ = _file_state(qc, it["path"])
            out.append({"what": "대조군(정상)" if on_device else "대조군(시안·납품 파일)",
                        "path": it["path"], "have": exists, "device": on_device,
                        "defines": (it.get("defines") or "") if on_device else ""})
    if n["resolution"]:
        # 기기 재현이 없는 레인 — 남은 일은 보고서뿐이라는 것을 목록에 그대로 적는다(G32).
        out.append({"what": f"이후 절차 없음 — 결말 {n['resolution']} · 보고서(B6)만",
                    "path": None, "have": True, "device": False, "defines": ""})
        return out
    want = qc.required_repro_successes(case)
    out.append({"what": f"재현 {want}회", "path": None,
                "have": len([r for r in n["repros"] if r["result"] == "success"]) >= want,
                "device": True, "defines": n["defines"]})
    return out


def tour_rows(spec, qc):
    """기기 순회 목록 — 한 빌드로 무엇을 어느 순서로 찍나. 기기별로 묶고 `order` 로 센다."""
    rows = []
    for n in spec["reports"]:
        order = n["order"] if isinstance(n["order"], int) else n["index"] + 1
        rows.append({"order": order, "udid": n["sim"]["udid"], "device": n["sim"]["device"],
                     "id": n["id"], "screen": n["screen"] or "(화면 미기재)",
                     "defines": n["defines"], "resolution": n["resolution"],
                     "shots": shots_of(n, qc)})
    rows.sort(key=lambda r: (r["udid"], r["order"], r["id"]))
    return rows


def tour_groups(rows):
    """순회 목록을 **(기기, define 집합)** 별로 가른다 — 그룹 하나가 빌드 하나다(G28).

    ⚠️ 실앱(빈 define) 그룹을 **맨 뒤**에 둔다. 마지막에 구운 빌드가 기기에 남기 때문에,
       프리뷰 빌드로 끝내면 다음 담당(4.5·B5)이 재설치부터 해야 한다. 그 상태를 목록이
       미리 알려 주면 없어지는 왕복이다(2026-09-22 실측: 10컷에 빌드 5회, 마지막이 프리뷰).
    """
    groups, seq = {}, {}
    for r in rows:
        for sh in r["shots"]:
            key = (r["udid"], sh.get("defines") or "")
            if key not in groups:
                seq[key] = len(seq)
                groups[key] = {"udid": r["udid"], "device": r["device"],
                               "defines": key[1], "rows": []}
            groups[key]["rows"].append((r, sh))
    out = sorted(groups.values(),
                 key=lambda g: (g["udid"], g["defines"] == "", seq[(g["udid"], g["defines"])]))
    for g in out:
        g["needs_build"] = any(sh["device"] for _, sh in g["rows"])
    return out


# ─────────────────────────────────────────────────────────────── 실행
def run_qc(qa_case, ledger, argv):
    r = subprocess.run([sys.executable, qa_case, "--file", ledger, *argv],
                       capture_output=True, text=True)
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


def read_ledger(path):
    if not os.path.isfile(path):
        return {"schema_version": None, "cases": []}
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def find_case(state, cid):
    for c in state.get("cases", []):
        if c.get("id") == cid:
            return c
    return None


def apply_spec(spec, qc, qa_case, ledger, per_errs):
    """검사를 통과한 건만 원장에 옮긴다. **한 건이 막혀도 나머지는 간다.**"""
    state = read_ledger(ledger)
    results = []
    for n in spec["reports"]:
        key = n["id"] or f"#{n['index'] + 1}"
        if per_errs.get(key):
            results.append({"id": key, "state": "blocked", "done": 0, "skipped": 0,
                            "why": "명세 검사에서 막혔다", "errors": per_errs[key], "steps": []})
            continue
        case = find_case(state, n["id"])
        steps = plan_steps(n, case, qc)
        done, skipped, log, failed = 0, 0, [], None
        for s in steps:
            if s["skip"]:
                skipped += 1
                log.append({"label": s["label"], "state": "skip", "why": s["skip"]})
                continue
            rc, out, err = run_qc(qa_case, ledger, s["argv"])
            if rc != 0:
                failed = {"label": s["label"], "state": "fail", "rc": rc,
                          "why": (err or out or f"rc={rc}")}
                log.append(failed)
                break
            done += 1
            log.append({"label": s["label"], "state": "ok"})
        # 한 건이 끝날 때마다 원장을 다시 읽는다 — 다음 건의 «이미 있나» 판정이 최신이어야 한다.
        state = read_ledger(ledger)
        results.append({
            "id": key, "state": "failed" if failed else ("done" if done else "already"),
            "done": done, "skipped": skipped,
            "why": failed["why"] if failed else "", "errors": [], "steps": log,
        })
    return results


# ─────────────────────────────────────────────────────────────── 출력
def render_table(spec, qc, per_errs, top_errs, ledger_state):
    out = [f"## 접수 표 — 회차 {spec['round'] or '(이름 없음)'} · 신고 {len(spec['reports'])}건", "",
           "| # | id | 기능 | 종류 | 기대출처 | 브랜치 | 원장 상태 | 판정 |",
           "|---|---|---|---|---|---|---|---|"]
    for n in spec["reports"]:
        key = n["id"] or f"#{n['index'] + 1}"
        errs = per_errs.get(key) or []
        case = find_case(ledger_state, n["id"])
        if case is None:
            st = "없음(새로 만든다)"
        else:
            ph = case.get("phases") or {}
            st = "B1={} B2={}".format((ph.get("B1") or {}).get("state"),
                                      (ph.get("B2") or {}).get("state"))
        kind_cell = n["kind"] or "defect(기본)"
        if n["resolution"]:
            kind_cell += f" · 결말 {n['resolution']}(기기 밖 · 보고서만)"
        out.append("| {} | `{}` | {} | {} | {} {} | {} | {} | {} |".format(
            n["index"] + 1, key, n["feature"] or "—", kind_cell,
            n["expected"]["source"] or "—", n["expected"]["ref"] or "",
            n["branch"] or "—(0b 가 박는다)", st,
            "✗ " + str(len(errs)) + "건" if errs else "✓"))
    if top_errs:
        out += ["", "**명세 오류**"] + [f"- {x}" for x in top_errs]
    bad = {k: v for k, v in per_errs.items() if v}
    if bad:
        out += ["", "**막힌 건**"]
        for k, v in bad.items():
            out.append(f"- `{k}`")
            out += [f"    - {x}" for x in v]
    return "\n".join(out)


def render_tour(rows):
    groups = tour_groups(rows)
    builds = [g for g in groups if g["needs_build"]]
    out = ["", f"## 기기 순회 목록 — **빌드 {len(builds)}회** · 이 순서대로 찍는다", "",
           "⚠️ **한 빌드 안에서는** 케이스마다 굽지 마라(4.5·B5 와 같은 규칙 — 시간이 N배가 된다).",
           "⚠️ 빌드가 갈리는 축은 `--dart-define` 이다 — 아래 그룹 하나가 빌드 하나고, "
           "그룹을 넘어갈 때만 다시 굽는다."]
    by_udid = {}
    for g in builds:
        by_udid.setdefault(g["udid"], []).append(g)
    for udid, gs in by_udid.items():
        if gs[-1]["defines"]:
            out.append(f"⚠️ 기기 `{udid or '(UDID 미기재)'}` 의 **마지막 빌드가 프리뷰**"
                       f"(`{gs[-1]['defines']}`)다 — 순회가 끝나면 그 빌드가 기기에 남는다. "
                       "다음 담당(4.5·B5)은 실앱 재설치부터 해야 한다.")
    cur, n_build = None, 0
    for g in groups:
        if g["udid"] != cur:
            cur, n_build = g["udid"], 0
            out += ["", f"### 기기 `{cur or '(UDID 미기재)'}` {g['device'] or ''}".rstrip()]
        if g["needs_build"]:
            n_build += 1
            head = (f"#### 빌드 {n_build} — define 없음(실앱)" if not g["defines"]
                    else f"#### 빌드 {n_build} — `{g['defines']}`")
        else:
            head = "#### 기기 밖 — 굽지 않는다"
        out += ["", head, "",
                "| 순번 | 화면 | 케이스 | 찍을 것 | 자리 | 상태 |", "|---|---|---|---|---|---|"]
        for r, sh in g["rows"]:
            out.append("| {} | {} | `{}` | {} | {} | {} |".format(
                r["order"], r["screen"], r["id"], sh["what"],
                "기기" if sh["device"] else "기기 밖",
                "있음" if sh["have"] else "**아직 안 찍음**"))
    todo = sum(1 for r in rows for s in r["shots"] if not s["have"])
    out += ["", f"남은 촬영 {todo}건. 찍은 뒤 그 경로를 명세에 적고 `--apply` 로 넘긴다."]
    return "\n".join(out)


def render_apply(results):
    out = ["", "## 원장 반영", "",
           "| id | 결과 | 실행 | 건너뜀 | 비고 |", "|---|---|---|---|---|"]
    mark = {"done": "✓ 반영", "already": "= 이미 접수됨", "failed": "✗ 실패", "blocked": "✗ 막힘"}
    for r in results:
        out.append("| `{}` | {} | {} | {} | {} |".format(
            r["id"], mark.get(r["state"], r["state"]), r["done"], r["skipped"],
            (r["why"] or "").replace("\n", " ")[:160]))
    bad = [r for r in results if r["state"] in ("failed", "blocked")]
    if bad:
        out += ["", "**막힌 건 — 무엇이 왜**"]
        for r in bad:
            out.append(f"- `{r['id']}` — {r['why']}")
            for x in r["errors"]:
                out.append(f"    - {x}")
            for s in r["steps"]:
                if s["state"] == "fail":
                    out.append(f"    - 멈춘 자리: {s['label']} → {s['why']}")
    ok = [r for r in results if r["state"] in ("done", "already")]
    out += ["", f"반영 {len(ok)}건 · 막힘 {len(bad)}건. "
                "막힌 건만 고쳐서 다시 돌려라 — **이미 들어간 건은 두 번 안 들어간다**(멱등)."]
    return "\n".join(out)


# ─────────────────────────────────────────────────────────────── selftest
def _dig(d, *keys):
    """중첩 읽기 — 없으면 None. 변이 주행에서 앞 단계가 실패해도 **예외 대신 빨강**이 되게 한다."""
    for k in keys:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def _png(size=4096):
    """이미지 매직넘버를 가진 더미 — `qa_case._check_image` 가 보는 두 축(매직·크기)만 맞춘다."""
    return b"\x89PNG\r\n\x1a\n" + b"0" * (size - 8)


def _sandbox(sb, qa_case_src):
    """`qa_case.py` 를 같은 상대 깊이로 복사해 그 사본의 ROOT 가 샌드박스가 되게 한다.

    증거 경로는 **qa_case 의 ROOT** 기준으로 검사되므로, 진짜 워크트리의 스크립트를 쓰면
    자기검증이 레포 안에 더미 파일을 만들어야 한다 — 그건 하면 안 된다.
    """
    dst = os.path.join(sb, ".claude", "skills", "qa-defect-loop", "scripts", "qa_case.py")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(qa_case_src, dst)
    return dst


def _tree_digest(root):
    """샌드박스 전체의 지문 — 「안 썼다」를 파일 하나가 아니라 트리로 본다."""
    h = hashlib.sha256()
    for base, dirs, files in os.walk(root):
        dirs.sort()
        for f in sorted(files):
            p = os.path.join(base, f)
            h.update(os.path.relpath(p, root).encode())
            h.update(b"\0")
            h.update(_sha(p).encode())
    return h.hexdigest()


def _spec_of(sb, reports, round_name="260921"):
    p = os.path.join(sb, "spec.json")
    with open(p, "w", encoding="utf-8") as fh:
        json.dump({"round": round_name, "sim": {"udid": "UDID-1", "device": "iPhone 16 Pro"},
                   "reports": reports}, fh, ensure_ascii=False)
    return p


def selftest():
    fails, ran = [], [0]

    def check(name, cond):
        ran[0] += 1
        if not cond:
            fails.append(name)
            print(f"   ✗ {name}")

    sb = tempfile.mkdtemp(prefix="qa_intake_selftest_", dir=os.environ.get("TMPDIR") or None)
    # qa_case.py 의 원장 락 파일은 기본으로 ~/.cache/qa-batch/locks/ 에 생긴다. 시험이 부르는 qa_case 쓰기가
    # 실제 캐시에 흔적을 남기지 않게 락 자리도 이 모래상자 안으로 돌린다(서브프로세스가 환경을 물려받는다).
    os.environ["QA_CASE_LOCK_DIR"] = os.path.join(sb, "locks")
    try:
        qa_case = _sandbox(sb, DEFAULT_QA_CASE)
        qc = load_qa_case(qa_case)
        ledger = os.path.join(sb, "docs", "renew-guide", "qa-cases", "cases.json")
        os.makedirs(os.path.dirname(ledger), exist_ok=True)

        ev = os.path.join(sb, "docs", "designs", "handoff", "qa-round-260921")
        os.makedirs(ev, exist_ok=True)

        def w(rel, body):
            p = os.path.join(sb, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as fh:
                fh.write(body)
            return rel

        cap_a = w("docs/designs/handoff/qa-round-260921/a-now.png", _png(4096))
        ctl_a = w("docs/designs/handoff/qa-round-260921/a-ok.png", _png(5000))
        cap_b = w("docs/designs/handoff/qa-round-260921/b-now.png", _png(6000))
        riv_b = w("docs/designs/handoff/qa-round-260921/b-new.riv", b"RIVE" + b"z" * 300)
        tiny = w("docs/designs/handoff/qa-round-260921/tiny.riv", b"ab")
        txt = w("docs/designs/handoff/qa-round-260921/not-an-image.txt", b"x" * 4096)

        def rep(cid, kind=None, **kw):
            r = {"id": cid, "feature": kw.pop("feature", "mailbox"),
                 "title": "제목", "raw": "QA 가 말한 문장 그대로다",
                 "expected": {"source": "figma", "ref": "4060:10473", "text": "원래는 이게 맞다"},
                 "evidence": {"capture": cap_a, "control": ctl_a,
                              "repro": [{"result": "success", "note": "1회차"},
                                        {"result": "success", "note": "2회차"}]},
                 "recipe": "iPhone 16 Pro · dev · QA 계정 · 홈 → 우체통",
                 "screen": "홈 → 우체통"}
            if kind:
                r["kind"] = kind
            r.update(kw)
            return r

        # ── ① 순수 검사 — 종류별 요구 -------------------------------------
        def errs_of(report, strict=True):
            spec = load_spec(_spec_of(sb, [report]))
            per, top = check_spec(spec, qc, strict_files=strict)
            return sum(per.values(), []) + top

        good_defect = rep("260921-mailbox-a-defect")
        check("정직한 defect 신고가 막혔다: " + "; ".join(errs_of(good_defect)),
              not errs_of(good_defect))

        one_run = rep("260921-mailbox-a-defect")
        one_run["evidence"]["repro"] = [{"result": "success", "note": "1회차"}]
        check("defect 를 재현 1회로 받았다",
              any("2건이 필요" in x for x in errs_of(one_run)))

        asset_one = rep("260921-mailbox-riv-replace", kind="asset")
        asset_one["evidence"] = {"capture": cap_b, "control": riv_b,
                                 "repro": [{"result": "success", "note": "1회차"}]}
        check("asset 을 재현 1회 + 납품 파일 대조군으로 못 받았다: " + "; ".join(errs_of(asset_one)),
              not errs_of(asset_one))

        defect_nonimage = rep("260921-mailbox-a-defect")
        defect_nonimage["evidence"]["control"] = txt
        check("defect 의 대조군이 이미지가 아닌데 받았다",
              any("실제 이미지여야" in x for x in errs_of(defect_nonimage)))

        asset_tiny = dict(asset_one)
        asset_tiny["evidence"] = dict(asset_one["evidence"], control=tiny)
        check("빈 파일을 대조군으로 받았다",
              any("빈 파일은 대조군이 아니다" in x for x in errs_of(asset_tiny)))

        change_one = rep("260921-mailbox-x-button", kind="change")
        change_one["evidence"] = {"capture": cap_b, "control": ctl_a,
                                  "repro": [{"result": "success", "note": "1회차"}]}
        check("change 를 재현 1회로 못 받았다: " + "; ".join(errs_of(change_one)),
              not errs_of(change_one))

        # ⚠️ 종류별 요구가 **한 값으로 굳어 있지 않은지** — 셋이 같은 답을 내면 완화가 죽은 것이다.
        wants = {k: qc.required_repro_successes(stub_case(k)) for k in ("defect", "change", "asset")}
        check(f"종류별 재현 요구가 갈리지 않는다: {wants}", wants["defect"] != wants["asset"])
        imgs = {k: qc.evidence_must_be_image(stub_case(k), "control_capture")
                for k in ("defect", "change", "asset")}
        check(f"종류별 대조군 형식이 갈리지 않는다: {imgs}", imgs["defect"] != imgs["asset"])

        # ── ② 형식·필수칸 --------------------------------------------------
        check("id 형식을 안 봤다",
              any("id 형식" in x for x in errs_of(rep("mailbox-no-date"))))
        check("대문자 id 를 받았다",
              any("id 형식" in x for x in errs_of(rep("260921-Mailbox-A"))))
        short = rep("260921-mailbox-a-defect"); short["raw"] = "짧"
        check("짧은 신고 원문을 받았다(`new` 가 거부한다)",
              any("너무 짧다" in x for x in errs_of(short)))
        noexp = rep("260921-mailbox-a-defect"); noexp["expected"] = {}
        check("기대출처 없이 받았다", any("기대동작 출처" in x for x in errs_of(noexp)))
        badfig = rep("260921-mailbox-a-defect")
        badfig["expected"] = {"source": "figma", "ref": "그냥 말", "text": "t"}
        check("figma 근거가 node-id 가 아닌데 받았다",
              any("node-id" in x for x in errs_of(badfig)))
        badspec = rep("260921-mailbox-a-defect")
        badspec["expected"] = {"source": "spec", "ref": "ai_specs/없는파일.md", "text": "t"}
        check("실재하지 않는 스펙 근거를 받았다",
              any("실재하지 않는다" in x for x in errs_of(badspec)))
        badkind = rep("260921-mailbox-a-defect", kind=None); badkind["kind"] = "typo"
        check("모르는 kind 를 받았다", any("kind 불명" in x for x in errs_of(badkind)))
        nosim = rep("260921-mailbox-a-defect"); nosim["sim"] = {"udid": "", "device": ""}
        check("sim.udid 없이 받았다(I-1)", any("sim.udid" in x for x in errs_of(nosim)))
        norecipe = rep("260921-mailbox-a-defect"); norecipe["recipe"] = ""
        check("재현 레시피 없이 받았다(I-1)", any("recipe" in x for x in errs_of(norecipe)))
        placeholder = rep("260921-mailbox-a-defect"); placeholder["branch"] = "dev"
        check("자리표시자 브랜치 `dev` 를 받았다(G8)",
              any("자리표시자" in x for x in errs_of(placeholder)))
        badbranch = rep("260921-mailbox-a-defect"); badbranch["branch"] = "fix/x..y"
        check("git 이 못 받는 브랜치명을 받았다", any("branch:" in x for x in errs_of(badbranch)))
        same = rep("260921-mailbox-a-defect"); same["evidence"]["control"] = cap_a
        check("같은 파일을 결함·대조군 양쪽으로 받았다",
              any("서로 다른 역할" in x for x in errs_of(same)))
        gone = rep("260921-mailbox-a-defect")
        gone["evidence"]["capture"] = "docs/designs/handoff/qa-round-260921/없다.png"
        check("없는 캡처 파일을 받았다", any("파일이 없다" in x for x in errs_of(gone)))
        check("--plan 에서도 없는 파일을 막았다(그러면 찍기 전에 못 쓴다)",
              not any("파일이 없다" in x for x in errs_of(gone, strict=False)))

        dup = load_spec(_spec_of(sb, [rep("260921-mailbox-a-defect"), rep("260921-mailbox-a-defect")]))
        per_dup, _ = check_spec(dup, qc)
        check("명세 안 id 중복을 못 잡았다",
              any("id 가 겹친다" in x for x in sum(per_dup.values(), [])))

        empty = load_spec(_spec_of(sb, []))
        per_e, top_e = check_spec(empty, qc)
        check("⚠️ reports 0건이 조용히 통과했다", bool(top_e))

        # ── ②b 문서의 예시가 썩지 않는다 — 템플릿을 자기 검사기에 먹인다.
        #    (파일 실재만 빼고 = `--plan` 기준. 경로는 사람이 채우는 자리다.)
        tpl_path = os.path.join(sb, "template.json")
        with open(tpl_path, "w", encoding="utf-8") as fh:
            json.dump(spec_template(), fh, ensure_ascii=False)
        tpl = load_spec(tpl_path)
        tpl_errs = sum(check_spec(tpl, qc, strict_files=False)[0].values(), []) \
            + check_spec(tpl, qc, strict_files=False)[1]
        check("⚠️ --spec-template 이 자기 검사기를 못 지난다: " + "; ".join(tpl_errs), not tpl_errs)
        check("  템플릿이 두 종류(defect·asset)를 다 보여 주지 않는다",
              {n["kind"] for n in tpl["reports"]} == {"asset", None})
        check("  템플릿이 «고치지 않는 결말» 레인을 안 보여 준다(G32)",
              {n["resolution"] for n in tpl["reports"]} == {None, "server_side"})
        check("  템플릿이 빌드 define 축을 안 보여 준다(G28)",
              any(n["defines"] for n in tpl["reports"]))

        # ── ③ 세 모드의 쓰기 여부 -------------------------------------------
        spec_ok = load_spec(_spec_of(sb, [good_defect, asset_one]))
        before = _tree_digest(sb)
        check_spec(spec_ok, qc)
        tour_rows(spec_ok, qc)
        render_table(spec_ok, qc, {}, [], read_ledger(ledger))
        check("⚠️ --validate·--plan 이 트리를 건드렸다", _tree_digest(sb) == before)

        # ── ④ --apply : 실제로 들어가나 -------------------------------------
        per, top = check_spec(spec_ok, qc)
        res = apply_spec(spec_ok, qc, qa_case, ledger, per)
        check("apply 가 두 건을 다 넣지 못했다: " + json.dumps(
            [(r["id"], r["state"], r["why"]) for r in res], ensure_ascii=False),
              all(r["state"] == "done" for r in res))
        st = read_ledger(ledger)
        c1 = find_case(st, "260921-mailbox-a-defect")
        c2 = find_case(st, "260921-mailbox-riv-replace")
        check("케이스가 원장에 없다", c1 is not None and c2 is not None)
        # ⚠️ 여기서부터는 **터지지 않게** 읽는다. 앞이 실패한 변이 주행에서 예외로 죽으면
        #    남은 검사가 통째로 안 돌고, 그건 「빨갛다」가 아니라 「못 봤다」다(커버리지 바닥도
        #    프로세스가 죽으면 못 짖는다). 이름 있는 실패로 지게 한다.
        c1, c2 = c1 or {}, c2 or {}
        check("B1·B2 가 pass 가 아니다",
              _dig(c1, "phases", "B1", "state") == "pass"
              and _dig(c1, "phases", "B2", "state") == "pass")
        check("종류가 asset 으로 안 들어갔다", qc.case_kind(c2) == "asset")
        check("재현 성공 수가 2 가 아니다", _dig(c1, "repro", "successes") == 2)
        check("asset 은 재현 1회여야 한다", _dig(c2, "repro", "successes") == 1)
        check("재현이 확정되지 않았다", _dig(c1, "repro", "confirmed") is True)
        check("시뮬 UDID 가 안 들어갔다", _dig(c1, "sim", "udid") == "UDID-1")
        check("브랜치를 안 줬는데 dev 가 들어갔다", c1.get("branch") in (None, ""))
        check("대조군에 납품 riv 가 안 걸렸다",
              any(e.get("kind") == "control_capture" and e.get("path") == riv_b
                  for e in (c2.get("evidence") or [])))
        rc, out, err = run_qc(qa_case, ledger, ["validate"])
        check(f"반영 뒤 원장이 성하지 않다: {out} {err}", rc == 0)
        rc, out, _ = run_qc(qa_case, ledger, ["route", "--case", "260921-mailbox-a-defect"])
        check(f"접수 뒤 다음 단계가 B3 가 아니다: {out}", "B3" in out)

        # ── ⑤ 멱등 ---------------------------------------------------------
        digest_after_first = _tree_digest(os.path.dirname(ledger))
        snap = json.dumps(read_ledger(ledger), ensure_ascii=False, sort_keys=True)
        res2 = apply_spec(spec_ok, qc, qa_case, ledger, per)
        check("두 번째 apply 가 무언가를 또 실행했다",
              all(r["done"] == 0 and r["state"] == "already" for r in res2))
        check("⚠️ 두 번 돌렸더니 원장이 달라졌다(멱등 깨짐)",
              json.dumps(read_ledger(ledger), ensure_ascii=False, sort_keys=True) == snap)
        check("  원장 디렉토리 지문도 같아야 한다",
              _tree_digest(os.path.dirname(ledger)) == digest_after_first)
        c1b = find_case(read_ledger(ledger), "260921-mailbox-a-defect") or {}
        check("⚠️ 증거가 두 배가 됐다",
              len((c1b or {}).get("evidence") or []) == len(c1.get("evidence") or []))
        check("⚠️ 재현 성공 수가 부풀었다", _dig(c1b, "repro", "successes") == 2)

        # ── ⑥ 부분 실패 — 한 건이 막혀도 나머지는 들어간다 ---------------------
        bad_one = rep("260921-mailbox-c-bad")
        bad_one["expected"] = {"source": "figma", "ref": "노드 아님", "text": "t"}
        fine_one = rep("260921-mailbox-d-fine")
        spec_mix = load_spec(_spec_of(sb, [bad_one, fine_one]))
        per_mix, _ = check_spec(spec_mix, qc)
        res3 = apply_spec(spec_mix, qc, qa_case, ledger, per_mix)
        by = {r["id"]: r for r in res3}
        check("막힌 건이 blocked 로 안 났다", _dig(by, "260921-mailbox-c-bad", "state") == "blocked")
        check("  사유가 비었다", bool(_dig(by, "260921-mailbox-c-bad", "errors")))
        check("⚠️ 한 건이 막히자 나머지가 안 들어갔다",
              _dig(by, "260921-mailbox-d-fine", "state") == "done")
        st3 = read_ledger(ledger)
        check("막힌 건이 원장에 반쯤 들어갔다", find_case(st3, "260921-mailbox-c-bad") is None)
        check("멀쩡한 건이 원장에 없다", find_case(st3, "260921-mailbox-d-fine") is not None)

        # ⚠️ 명세는 성한데 **원장이 거부하는** 경우 — 그 건만 멈추고 다음 건은 간다.
        #    (여기서는 존재하지 않는 기대동작 근거를 `--plan` 검사 뒤에 만들 수 없으니,
        #     이미 B2=pass 인 케이스를 `defect` 로 되돌리는 «조이는 방향» 으로 재현한다.)
        tighten = rep("260921-mailbox-riv-replace", kind="defect")
        tighten["evidence"] = {"capture": cap_b, "control": riv_b,
                               "repro": [{"result": "success", "note": "1회차"}]}
        after = rep("260921-mailbox-e-after")
        spec_t = load_spec(_spec_of(sb, [tighten, after]))
        per_t, _ = check_spec(spec_t, qc)
        # 명세 자체는 defect+재현1회라 여기서 먼저 걸린다 — 그건 그것대로 맞다.
        check("조이는 명세가 명세 검사에서 안 걸렸다", bool(per_t["260921-mailbox-riv-replace"]))
        res4 = apply_spec(spec_t, qc, qa_case, ledger, per_t)
        by4 = {r["id"]: r for r in res4}
        check("⚠️ 앞 건이 막히자 뒤 건이 안 들어갔다",
              _dig(by4, "260921-mailbox-e-after", "state") == "done")

        # 원장이 실제로 거부하는 자리 — 같은 파일을 두 역할로(명세 검사를 지나가도 원장이 문다).
        # `plan_steps` 가 낸 argv 를 그대로 태워 «실패하면 그 건만 멈춘다» 를 본다.
        rc, _, err = run_qc(qa_case, ledger, ["add-evidence", "260921-mailbox-d-fine",
                                              "--kind", "control_capture", "--path", txt])
        check("원장이 이미지 아닌 대조군을 받았다(defect)", rc != 0)

        # ── ⑦ 순회 목록 -----------------------------------------------------
        rows = tour_rows(load_spec(_spec_of(sb, [good_defect, asset_one])), qc)
        check("순회 목록이 비었다", bool(rows))
        flat = [s for r in rows for s in r["shots"]]
        check("대조군이 기기 밖(파일)임을 안 가렸다",
              any(s["what"].startswith("대조군") and not s["device"] for s in flat))
        check("결함 캡처를 기기 자리로 안 셌다",
              all(s["device"] for s in flat if s["what"] == "결함 캡처"))
        missing = tour_rows(load_spec(_spec_of(sb, [gone])), qc)
        check("아직 안 찍은 것을 「있음」으로 셌다",
              any(not s["have"] for r in missing for s in r["shots"]))

        # ── ⑧ 단계 계산(순수) — 이미 채워진 케이스는 건너뛴다 ------------------
        steps_fresh = plan_steps(normalize(good_defect, {"sim": {"udid": "U", "device": "D"}}, 0),
                                 None, qc)
        check("새 케이스인데 생성 단계가 없다",
              steps_fresh[0]["argv"][0] == "new" and steps_fresh[0]["skip"] is None)
        steps_done = plan_steps(
            normalize(good_defect, {"sim": {"udid": "UDID-1", "device": "iPhone 16 Pro"}}, 0),
            find_case(read_ledger(ledger), "260921-mailbox-a-defect"), qc)
        check("다 채워진 케이스인데 실행할 단계가 남았다",
              all(s["skip"] for s in steps_done))
        check("  순서가 계약이다 — B1 이 B2 보다 앞",
              [s["argv"][2] for s in steps_done if s["argv"][0] == "set-phase"] == ["B1", "B2"])

        # ── ⑩ G32 — «고치지 않는 결말» 레인 -----------------------------------
        def nofix(cid, resolution, **kw):
            """기기 재현이 없는 신고 — 레시피·시뮬을 일부러 **안 준다**."""
            r = {"id": cid, "feature": "chat_conversation", "title": "제목",
                 "raw": "QA 가 말한 문장 그대로다", "resolution": resolution,
                 "expected": {"source": "figma", "ref": "4060:10473", "text": "원래는 이게 맞다"},
                 "evidence": {"capture": cap_a,
                              "extra": [{"kind": "probe", "note": "프로브 40건 중 0건 도달"}]},
                 "recipe": "", "sim": {"udid": "", "device": ""}, "screen": "감정대화 → S2"}
            r.update(kw)
            return r

        srv = nofix("260921-chat-answer-blank", "server_side",
                    resolution_why="프로브 40건 0건 도달 — 서버가 그 필드를 안 준다")
        check("서버 탓 레인이 막혔다: " + "; ".join(errs_of(srv)), not errs_of(srv))
        # 음성 대조 — **결말 키가 없으면** 같은 내용이 여러 군데서 막혀야 한다(레인이 문이지
        # 검사를 끈 것이 아니다). 안 그러면 완화가 명세 전체로 샌 것이다.
        plain = dict(srv); plain.pop("resolution"); plain.pop("resolution_why")
        plain_errs = errs_of(plain)
        check("⚠️ 결말 없이도 통과했다 — 완화가 레인 밖으로 샜다", bool(plain_errs))
        check("  레시피를 안 물었다", any("recipe" in x for x in plain_errs))
        check("  시뮬 UDID 를 안 물었다", any("sim.udid" in x for x in plain_errs))
        check("  재현 2회를 안 물었다", any("2건이 필요" in x for x in plain_errs))
        check("  대조군을 안 물었다", any("대조군" in x for x in plain_errs))
        # 레인 안에서도 **캡처는 그대로 받는다**(원장 I-9 — 화면이 그렇게 보인다는 건 다른 사실이다)
        nocap = nofix("260921-chat-answer-blank", "server_side")
        nocap["evidence"] = {"extra": [{"kind": "probe", "note": "프로브 결과"}]}
        check("결말이 있으면 캡처도 안 받았다", any("결함 캡처" in x for x in errs_of(nocap)))
        noprobe = nofix("260921-chat-answer-blank", "server_side")
        noprobe["evidence"] = {"capture": cap_a}
        check("server_side 를 프로브 증거 없이 받았다",
              any("프로브 증거가 없다" in x for x in errs_of(noprobe)))
        nad = nofix("260921-chat-answer-blank", "not_a_defect")
        check("not_a_defect 를 판정 근거 없이 받았다",
              any("판정 근거" in x for x in errs_of(nad)))
        nad_ok = nofix("260921-chat-answer-blank", "not_a_defect",
                       resolution_why="시안 5352:216184 가 이 간격이라 화면이 맞다")
        check("근거를 붙인 not_a_defect 가 막혔다: " + "; ".join(errs_of(nad_ok)), not errs_of(nad_ok))
        check("뒤 단계가 발급할 결말(fixed)을 접수가 받았다",
              any("접수가 박을 결말이 아니다" in x
                  for x in errs_of(nofix("260921-chat-answer-blank", "fixed"))))
        check("모르는 결말을 받았다",
              any("resolution 불명" in x
                  for x in errs_of(nofix("260921-chat-answer-blank", "대충"))))
        why_only = rep("260921-mailbox-f-why"); why_only["resolution_why"] = "사유만 적었다"
        check("결말 없이 근거만 적은 것을 받았다",
              any("결말을 안 박으면" in x for x in errs_of(why_only)))

        spec_srv = load_spec(_spec_of(sb, [srv]))
        per_s, _ = check_spec(spec_srv, qc)
        res_s = apply_spec(spec_srv, qc, qa_case, ledger, per_s)
        check("서버 탓 건이 원장에 안 들어갔다: " + json.dumps(
            [(r["id"], r["state"], r["why"]) for r in res_s], ensure_ascii=False),
              all(r["state"] == "done" for r in res_s))
        cs = find_case(read_ledger(ledger), "260921-chat-answer-blank") or {}
        check("결말이 원장에 안 박혔다", cs.get("resolution") == "server_side")
        check("B1 이 pass 가 아니다", _dig(cs, "phases", "B1", "state") == "pass")
        check("⚠️ B2 를 밟았다 — 기기 재현이 없었다는 것이 이 레인의 사실이다",
              _dig(cs, "phases", "B2", "state") != "pass")
        check("B3~B5 가 na 로 안 접혔다",
              [_dig(cs, "phases", x, "state") for x in ("B3", "B4", "B5")] == ["na"] * 3)
        check("프로브 증거가 안 남았다",
              any(e.get("kind") == "probe" for e in (cs.get("evidence") or [])))
        check("판정 근거가 원장에 안 남았다",
              any(e.get("kind") == "log" and RESOLUTION_MARK in (e.get("note") or "")
                  for e in (cs.get("evidence") or [])))
        rc_s, out_s, err_s = run_qc(qa_case, ledger, ["validate"])
        check(f"서버 탓 건을 넣고 나니 원장이 성하지 않다: {out_s} {err_s}", rc_s == 0)
        snap_s = json.dumps(read_ledger(ledger), ensure_ascii=False, sort_keys=True)
        res_s2 = apply_spec(spec_srv, qc, qa_case, ledger, per_s)
        check("서버 탓 레인이 멱등이 아니다",
              all(r["done"] == 0 and r["state"] == "already" for r in res_s2))
        check("  두 번 돌렸더니 원장이 달라졌다",
              json.dumps(read_ledger(ledger), ensure_ascii=False, sort_keys=True) == snap_s)
        # 다른 결말(not_a_defect)도 같은 순서로 들어가고 원장이 성해야 한다 — server_side 만
        # 보면 「그 결말 하나에만 맞춘 배선」이 통과한다.
        spec_nad = load_spec(_spec_of(sb, [dict(nad_ok, id="260921-chat-tone-copy")]))
        per_n, _ = check_spec(spec_nad, qc)
        res_n = apply_spec(spec_nad, qc, qa_case, ledger, per_n)
        check("not_a_defect 건이 원장에 안 들어갔다: " + json.dumps(
            [(r["id"], r["state"], r["why"]) for r in res_n], ensure_ascii=False),
              all(r["state"] == "done" for r in res_n))
        rc_n, out_n, err_n = run_qc(qa_case, ledger, ["validate"])
        check(f"not_a_defect 를 넣고 나니 원장이 성하지 않다: {out_n} {err_n}", rc_n == 0)

        steps_srv = plan_steps(normalize(nad_ok, {"sim": {}}, 0), None, qc)
        labels = [x["argv"][0] for x in steps_srv]
        check("결말이 마지막 단계가 아니다(프로브 증거가 먼저 들어가야 한다)",
              labels[-1] == "set-resolution")
        check("  레인에 set-repro·B2 가 섞였다",
              "set-repro" not in labels
              and not any(x["argv"][:3] == ["set-phase", nad_ok["id"], "B2"] for x in steps_srv))
        check("  판정 근거를 log 증거로 안 남긴다",
              any(x["argv"][0] == "add-evidence" and "--kind" in x["argv"]
                  and x["argv"][x["argv"].index("--kind") + 1] == "log" for x in steps_srv))
        check("  시뮬을 안 줬는데 set-sim 을 친다", "set-sim" not in labels)
        srv_rows = tour_rows(spec_srv, qc)
        srv_shots = [sh for r in srv_rows for sh in r["shots"]]
        check("순회 목록이 «보고서만» 을 안 알린다",
              any("보고서" in sh["what"] and not sh["device"] for sh in srv_shots))
        check("  결말 레인에 재현 컷이 남아 있다",
              not any(sh["what"].startswith("재현") for sh in srv_shots))
        check("접수 표가 결말을 안 적는다",
              "server_side" in render_table(spec_srv, qc, {}, [], read_ledger(ledger)))

        # ── ⑪ G28 — 빌드 define 축 --------------------------------------------
        check("define 표기가 접히지 않는다(dict vs 배열)",
              defines_key({"QA_TUTORIAL_STEP": "bag1"}) == defines_key(["QA_TUTORIAL_STEP=bag1"]))
        check("  키 순서가 결과를 바꾼다",
              defines_key({"A": "1", "B": "2"}) == defines_key({"B": "2", "A": "1"}) == "A=1 B=2")
        check("  값 없는 define 도 받는다", defines_key(["QA_MODE"]) == "QA_MODE")
        check("  없으면 빈 문자열(실앱)", defines_key(None) == "")
        for bad, why in ((["소문자 아님=1"], "키가 이상"), ({"A B": "1"}, "공백 키"),
                         (3, "숫자"), ([{"A": 1}], "객체 항목")):
            try:
                defines_key(bad)
                check(f"⚠️ 이상한 build_defines 를 받았다({why})", False)
            except ValueError:
                check(f"({why}) 거부", True)
        badspec_def = rep("260921-mailbox-g-define")
        badspec_def["evidence"] = dict(badspec_def["evidence"], build_defines="=값만")
        check("명세의 이상한 build_defines 를 안 잡았다",
              any("build_defines" in x for x in errs_of(badspec_def)))

        def with_def(cid, defines, **kw):
            r = rep(cid, **kw)
            r["evidence"] = dict(r["evidence"], build_defines=defines)
            return r

        preview_a = with_def("260921-home-tutorial-fire", {"QA_TUTORIAL_STEP": "fire1"},
                             feature="home")
        preview_b = with_def("260921-home-tutorial-line", ["QA_TUTORIAL_STEP=bag1"],
                             feature="home")
        real_app = rep("260921-mailbox-h-plain")
        multi_spec = load_spec(_spec_of(sb, [preview_a, preview_b, real_app]))
        gs = tour_groups(tour_rows(multi_spec, qc))
        builds = [g for g in gs if g["needs_build"]]
        check(f"define 집합별로 빌드를 안 갈랐다 (받은 것: {[g['defines'] for g in gs]})",
              len(builds) == 3)
        check("실앱(빈 define) 그룹을 마지막에 안 뒀다", builds[-1]["defines"] == "")
        # ⚠️ 명세에 **실앱 건이 먼저** 적혀 있어도 그 그룹은 맨 뒤로 가야 한다 — 입력 순서가
        #    이미 그 모양이면 정렬이 죽어도 초록이라, 순서를 뒤집어 한 번 더 본다.
        gs_rev = tour_groups(tour_rows(load_spec(_spec_of(sb, [real_app, preview_a, preview_b])), qc))
        builds_rev = [g for g in gs_rev if g["needs_build"]]
        check(f"실앱 건이 먼저 적히면 프리뷰로 끝난다 (받은 것: {[g['defines'] for g in builds_rev]})",
              builds_rev[-1]["defines"] == "" and len(builds_rev) == 3)
        tour_txt = render_tour(tour_rows(multi_spec, qc))
        check("순회 머리에 «빌드 3회» 가 없다", "빌드 3회" in tour_txt)
        check("  마지막이 실앱인데 프리뷰 경고가 붙었다", "마지막 빌드가 프리뷰" not in tour_txt)
        check("  그룹 머리에 define 을 안 적는다", "QA_TUTORIAL_STEP=fire1" in tour_txt)
        only_preview = load_spec(_spec_of(sb, [preview_a, preview_b]))
        txt_p = render_tour(tour_rows(only_preview, qc))
        check("⚠️ 마지막 빌드가 프리뷰인데 경고가 없다(다음 담당은 재설치부터다)",
              "마지막 빌드가 프리뷰" in txt_p)
        check("  빌드 수를 2 로 안 센다", "빌드 2회" in txt_p)
        # 음성 대조 — define 이 하나도 없으면 옛 동작 그대로 «빌드 1회»
        plain_spec = load_spec(_spec_of(sb, [real_app, rep("260921-mailbox-i-plain")]))
        txt_one = render_tour(tour_rows(plain_spec, qc))
        check("define 이 없는데 빌드를 쪼갰다", "빌드 1회" in txt_one)
        check("  실앱 그룹을 실앱이라고 안 적는다", "define 없음(실앱)" in txt_one)
        # 캡처 한 장만 다른 define 이면 그 컷만 다른 그룹으로 간다
        per_shot = rep("260921-mailbox-j-two-shots")
        per_shot["evidence"] = dict(
            per_shot["evidence"],
            capture=[{"path": cap_a}, {"path": cap_b, "build_defines": {"QA_TUTORIAL_STEP": "fire1"}}])
        gs2 = tour_groups(tour_rows(load_spec(_spec_of(sb, [per_shot])), qc))
        check("캡처별 define 이 그룹을 안 가른다",
              sorted(g["defines"] for g in gs2) == ["", "QA_TUTORIAL_STEP=fire1"])
        # 결말 레인은 캡처 한 장 말고는 기기를 안 쓴다 — 빌드 수를 부풀리면 안 된다.
        srv_same_dev = dict(srv, sim={"udid": "UDID-1", "device": "iPhone 16 Pro"})
        gs3 = tour_groups(tour_rows(load_spec(_spec_of(sb, [real_app, srv_same_dev])), qc))
        check(f"결말 레인이 빌드 수를 부풀린다 (받은 것: {[g['defines'] for g in gs3]})",
              len([g for g in gs3 if g["needs_build"]]) == 1)
        check("  «보고서만» 줄이 기기 자리로 세어진다",
              all(not sh["device"] for g in gs3 for _, sh in g["rows"] if "보고서" in sh["what"]))

        # ── ⑨ G8 — 머지 검사가 자리표시자를 건너뛴다 ---------------------------
        # ⚠️ **양성 대조 없이는 이 블록이 통째로 공허하다.** 샌드박스가 git 레포가 아니면
        #    `branch_already_merged` 는 자리표시자든 아니든 128(그런 ref 없음)→None 을 내서,
        #    G8 을 통째로 되돌려도 초록이다(뮤테이션 M7 이 실제로 그랬다). 그래서 여기서
        #    **진짜 레포**를 만든다 — `dev` 가 `origin/dev` 의 조상이고, 안 머지된 브랜치와
        #    머지된 브랜치가 각각 있는 상태.
        def g(*args):
            return subprocess.run(["git", "-C", sb, *args], capture_output=True, text=True)

        g("init", "-q", "-b", "dev")
        g("config", "user.email", "t@t")
        g("config", "user.name", "t")
        w("seed.txt", b"seed\n")
        g("add", "seed.txt")
        g("commit", "-qm", "seed")
        head = g("rev-parse", "HEAD").stdout.strip()
        g("update-ref", "refs/remotes/origin/dev", head)
        g("branch", "fix/qa-merged", head)           # 머지된 브랜치(= origin/dev 와 같은 자리)
        # ⚠️ `main` 도 **실재**해야 아래 검사가 공허하지 않다 — 없으면 git 이 128(그런 ref
        #    없음)을 내서 자리표시자 건너뛰기를 지워도 똑같이 None 이 된다.
        g("branch", "main", head)
        g("checkout", "-q", "-b", "fix/qa-unmerged")
        w("ahead.txt", b"ahead\n")
        g("add", "ahead.txt")
        g("commit", "-qm", "ahead")
        g("checkout", "-q", "dev")

        check("전제: git 이 `dev` 를 origin/dev 의 조상이라고 답해야 한다(아니면 아래가 공허하다)",
              g("merge-base", "--is-ancestor", "dev", "origin/dev").returncode == 0)
        check("양성 대조: 머지된 진짜 브랜치를 True 로 못 읽는다(검출기가 죽었다)",
              qc.branch_already_merged("fix/qa-merged") is True)
        check("양성 대조: 안 머지된 브랜치를 False 로 못 읽는다",
              qc.branch_already_merged("fix/qa-unmerged") is False)
        check("⚠️ `dev` 를 머지 검사가 그대로 판정한다(G8 — git 은 True 라고 답한다)",
              qc.branch_already_merged("dev") is None)
        check("⚠️ `main` 을 머지 검사가 그대로 판정한다(G8)",
              qc.branch_already_merged("main") is None)
        check("빈 브랜치를 판정했다", qc.branch_already_merged("") is None)
        check("`origin/dev` 도 자리표시자다", qc.branch_already_merged("origin/dev") is None)
        check("실재하지 않는 브랜치는 모른다(None)여야 한다",
              qc.branch_already_merged("fix/qa-정말없는브랜치") is None)

        # 끝에서 끝까지 — 자리표시자를 박은 케이스에 ⚠️ 가 붙나(G8 의 실제 증상).
        rc, out, _ = run_qc(qa_case, ledger, ["batch-candidates", "--quiet"])
        check(f"batch-candidates 가 죽었다: {out}", rc == 0)
        check("⚠️ 브랜치 없는 케이스에 «이미 머지됨» 경고가 붙었다", "이미 dev 에 있다" not in out)
        run_qc(qa_case, ledger, ["set-branch", "260921-mailbox-a-defect", "--branch", "fix/qa-merged"])
        _, out_m, _ = run_qc(qa_case, ledger, ["batch-candidates", "--quiet"])
        check("양성 대조: 진짜 머지된 브랜치에 경고가 안 붙는다(경고 자체가 죽었다)",
              "이미 dev 에 있다" in out_m)
        run_qc(qa_case, ledger, ["set-branch", "260921-mailbox-a-defect", "--branch", "dev"])
        _, out_p, _ = run_qc(qa_case, ledger, ["batch-candidates", "--quiet"])
        check("⚠️ 자리표시자 `dev` 케이스에 «이미 머지됨» 경고가 붙었다(G8 그 증상)",
              "이미 dev 에 있다" not in out_p)
    finally:
        shutil.rmtree(sb, ignore_errors=True)

    MIN_CHECKS = 127
    # ⚠️ **커버리지 바닥.** 실패 수만 세면 «검사가 0건 돌았다» 와 «문제가 없다» 가 같은 색이다 —
    #    조기 return 하나로 `PASS (0 실패)` rc=0 이 나온다(형제 스크립트가 실증했다).
    #    검사를 줄였으면 이 숫자도 같이 낮춰라.
    if ran[0] < MIN_CHECKS:
        fails.append(f"검사가 {ran[0]}건만 돌았다 — 최소 {MIN_CHECKS}건(앞에서 죽었거나 누가 지웠다)")
        print(f"   ✗ {fails[-1]}")
    print(f"[intake] selftest {'FAIL' if fails else 'PASS'} "
          f"({len(fails)} 실패 · {ran[0]}건 돎, 최소 {MIN_CHECKS})")
    return 1 if fails else 0


# ─────────────────────────────────────────────────────────────── main
def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="intake", description="QA 신고 N건 → 케이스 N건 (/qa-batch §0-pre 일괄 접수 · references/intake.md)")
    ap.add_argument("--spec", help="접수 명세 JSON")
    ap.add_argument("--ledger", help="cases.json 경로(기본: $QA_BATCH_LEDGER → 이 트리)")
    ap.add_argument("--qa-case", dest="qa_case", default=DEFAULT_QA_CASE,
                    help="원장 스크립트 경로(증거 경로는 이 파일의 ROOT 기준으로 풀린다)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--validate", action="store_true", help="명세만 검사한다(원장을 안 쓴다)")
    mode.add_argument("--plan", action="store_true", help="접수 표 + 기기 순회 목록(원장을 안 쓴다)")
    mode.add_argument("--apply", action="store_true", help="원장에 옮긴다")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--spec-template", dest="spec_template", action="store_true",
                    help="빈 명세를 찍는다(경로만 채우면 그대로 돈다 — 자기검증이 이걸 검사기에 먹인다)")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)

    if a.selftest:
        return selftest()
    if a.spec_template:
        print(json.dumps(spec_template(), ensure_ascii=False, indent=2))
        return 0
    if not a.spec:
        ap.error("--spec 이 필요하다 (자기검증은 --selftest)")
    if not (a.validate or a.plan or a.apply):
        ap.error("--validate · --plan · --apply 중 하나를 골라라")
    if not os.path.isfile(a.spec):
        print(f"[intake] ✗ 명세가 없다: {a.spec}", file=sys.stderr)
        return 2
    if not os.path.isfile(a.qa_case):
        print(f"[intake] ✗ 원장 스크립트가 없다: {a.qa_case}", file=sys.stderr)
        return 2

    ledger = a.ledger or os.environ.get("QA_BATCH_LEDGER") or DEFAULT_LEDGER
    try:
        qc = load_qa_case(a.qa_case)
    except Exception as exc:                                    # noqa: BLE001
        print(f"[intake] ✗ 원장 스크립트를 읽을 수 없다: {exc}", file=sys.stderr)
        return 2
    try:
        spec = load_spec(a.spec)
    except (OSError, ValueError) as exc:
        print(f"[intake] ✗ 명세를 읽을 수 없다: {exc}", file=sys.stderr)
        return 2

    per, top = check_spec(spec, qc, strict_files=not a.plan)
    state = read_ledger(ledger)
    blocked = [k for k, v in per.items() if v]

    print(f"[intake] 원장 {ledger}")
    print(f"[intake] 증거 기준 트리 {qc.ROOT}")
    print()
    print(render_table(spec, qc, per, top, state))

    results = None
    if a.plan:
        print(render_tour(tour_rows(spec, qc)))
    if a.apply:
        if top:
            print("\n[intake] ✗ 명세 오류가 있어 아무것도 옮기지 않는다.", file=sys.stderr)
            return 2
        results = apply_spec(spec, qc, qa_case=a.qa_case, ledger=ledger, per_errs=per)
        print(render_apply(results))

    if a.json:
        print(json.dumps({"ledger": ledger, "root": qc.ROOT, "round": spec["round"],
                          "errors": per, "spec_errors": top,
                          "tour": tour_rows(spec, qc) if a.plan else None,
                          "results": results}, ensure_ascii=False, indent=2))

    if top:
        return 2
    if a.apply and results is not None:
        return 1 if any(r["state"] in ("failed", "blocked") for r in results) else 0
    return 1 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())
