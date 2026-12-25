#!/usr/bin/env python3
"""qa_case — QA 신고 1건(=케이스)을 B1~B6 로 굴리는 검증 가능한 상태 머신.

  왜 스크립트인가: 이 루프에서 가장 많이 속는 지점이 "재현 못 했는데 재현했다고 넘어감",
  "대조군 없이 결함이라 단정", "회귀 테스트 없이 닫음", "증거 없는 보고서" 넷이다.
  넷 다 **원장이 마크다운이면 그냥 통과한다.** 그래서 상태는 JSON 이고, 다음 액션은 순수 함수가
  계산하고, 전이는 불변식이 거부한다(dlp.py 와 같은 철학 — 그쪽은 기능 개발, 이쪽은 신고 1건).

  ⚠️ 설계 원칙: **자기신고를 믿지 않는다.** "재현했다"는 플래그가 아니라 성공 시도 2건이고,
  "대조군"은 종류 문자열이 아니라 결함 캡처와 **다른 해시의 실제 이미지**이고, "게이트 초록"은
  로그 파일이고, "검증자 2명"은 서로 다른 id 다. 이 파일의 대부분은 그 확인이다.

  SSOT = docs/project-guide/qa-cases/cases.json (커밋 대상)

    python3 .claude/skills/qa-defect-loop/scripts/qa_case.py <cmd> ...

  읽기: validate · route · render · show · selftest · metrics(두 원장 비교용 지표)
  쓰기: new · set-branch · set-kind · set-recur(닫힌 같은 기능 케이스와 같은 증상 재발) · set-phase · set-expected · set-repro · add-evidence · supersede-evidence
        · add-block · resolve-block · verify-override(수렴 미달을 사람이 넘긴 기록 — who·why 필수)
        · verify-policy(케이스별 정족수 승인 — 다음 라운드부터, 수렴 면제 없음)
        · verify-close(B5 3라운드 상한에서 사람 판단으로 닫는 정식 전이 — 답 원문·라운드별 사실 필수)
        · add-cycle · set-gate · set-scenarios · set-verify · add-finding · resolve-finding · set-resolution · set-sim
        · set-cause-layer · close · reopen
        · ack-analysis(검증 정책 표지 케이스 — B5 3라운드에도 HIGH 일 때 원인 분석 기록, 있어야 4라운드가 열린다)
        · add-triage(검증 정책 표지 케이스 — B5 통과 뒤 마지막 라운드 MEDIUM·LOW 마무리 정리, 다 적어야 B6 통과)

  모든 쓰기는 끝에 validate 를 돌리고, 깨지면 파일을 안 바꾼다(거부). 표준 라이브러리만 쓴다.
  쓰기는 원장마다 락 하나를 잡고 읽기·검사·쓰기를 한 번에 하며 원자적으로 바꿔 끼운다 — 종료코드 75 = BLOCK
  (락을 시간 안에 못 잡았거나 읽은 뒤 원장이 바뀌었다. 아무것도 안 덮었다).
"""
from __future__ import annotations

import argparse
import collections
import copy
import datetime as _dt
import errno
import hashlib
import contextlib
import io
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
STATE_PATH = os.path.join(ROOT, "docs", "project-guide", "qa-cases", "cases.json")

SCHEMA_VERSION = 2
PHASES = ["B1", "B2", "B3", "B4", "B5", "B6"]
PHASE_SKILL = {
    "B1": "qa-defect-triage", "B2": "qa-defect-repro", "B3": "qa-defect-diagnose",
    "B4": "qa-defect-fix", "B5": "qa-defect-verify", "B6": "qa-defect-report",
}
PHASE_STATE = {"unknown", "wip", "pass", "na"}
CASE_STATUS = {"active", "parked", "closed"}
# 케이스의 «종류». 원장은 오래도록 **결함 하나만** 알았다 — B2 가 요구하는 「재현 2회 + 대조군
#   (정상) 캡처」는 «버튼을 누르면 죽는다» 를 전제로 한 요구이기 때문이다.
#   그런데 QA 회차로 들어오는 신고의 상당수는 결함이 아니라 **디자인 변경·자산 교체**다
#   (예: 일러스트 `.riv` 교체 · 아이콘 획 2px→1.5px ·
#   입력창 X 버튼 추가). 그런 건 **「정상 화면」이 존재하지 않는다** — 정상이 Figma
#   시안이거나 디자이너가 준 납품 **파일**이지 앱 화면이 아니다. 그래서 대조군을 못 내고
#   **일괄 접수에서 탈락**해 결국 한 건씩 `qa-defect-loop` 를 다시 돌게 된다. 왕복을
#   줄이려고 만든 `/qa-batch` 의 일감이 그만큼 밖으로 샌다.
#
# ⚠️ **키가 없으면 `defect` 다 — 이게 계약이다.** 그래서 기존 케이스는 마이그레이션이 0 이고,
#    옛 원장은 한 글자도 안 바꾼 채 새 규칙 아래에서 전과 **완전히 같게** 돈다.
# ⚠️ 그리고 완화는 **`defect` 에는 절대 닿지 않는다.** 결함의 요구는 지금 그대로다.
CASE_KINDS = {"defect", "change", "asset"}
DEFAULT_CASE_KIND = "defect"
# 완화를 받는 종류 — 「정상」이 앱 화면이 **아닌** 것들.
#   `change` = 디자인이 바뀌었다(시안이 정본) · `asset` = 자산을 갈아 끼운다(납품 파일이 정본).
RELAXED_KINDS = {"change", "asset"}
# 대조군이 이미지가 아닐 때의 최소 크기. 이미지 문턱(MIN_IMAGE_BYTES)을 그대로 쓰면 작은
#   `.svg` 아이콘(수백 바이트)이 걸린다 — 그런데 문턱을 아주 없애면 `touch foo.riv` 가 통과한다.
MIN_ARTIFACT_BYTES = 64
# 수정으로 끝나는 결말은 fixed 하나. 나머지는 "고치지 않고 닫는" 결말이라 B3~B5 를 건너뛴다.
# ⚠️ `fixed_elsewhere` — **고쳐진 건 맞는데 그 증거가 남아 있지 않다.**
#    이 어휘가 없던 동안 그런 케이스는 어느 결말로도 못 닫혔다: `fixed` 는 B1~B6 pass 를
#    요구하는데 캡처가 워크트리와 함께 사라졌고, 나머지 넷은 전부
#    「안 고쳤다」는 뜻이라 거짓이다. 그래서 장부가 코드보다 뒤처진 채 굳었고, `/qa-batch` 가
#    그걸 일감으로 읽어 **매 회차 «고칠 코드가 없다»** 를 냈다.
#    대신 이 결말은 **다른 증거**를 요구한다 — 그 수정이 정말 base 에 들어갔다는 것을 git 이
#    말해 줘야 하고(`_preflight_pass`), 왜 증거 없이 닫는지 사람 말로 남아야 한다.
RESOLUTIONS = {"fixed", "fixed_elsewhere", "not_a_defect", "server_side",
               "cannot_reproduce", "wontfix"}
FIXED_RESOLUTIONS = {"fixed", "fixed_elsewhere"}
NO_FIX_RESOLUTIONS = RESOLUTIONS - FIXED_RESOLUTIONS
EXPECTED_SOURCES = {"user", "figma", "spec", "code", "origin_app"}
EVIDENCE_KINDS = {
    "capture", "control_capture", "after_capture", "annotated", "repro_run",
    "cause", "plan", "test", "gate", "verifier", "report", "probe", "log",
    "ac_review",   # 표지 케이스의 기대 동작-테스트 대조 검토(구현 코드를 보지 않는 격리 검증자 1명 · AC_TRACE 주석)
    "ac_accept",   # 사람이 마지막 UNSOUND 대조 검토를 받아들인 기록(AC_ACCEPT 주석)
}
PATH_REQUIRED = {"capture", "control_capture", "after_capture", "annotated", "plan", "test", "report", "gate", "ac_review",
                 "ac_accept"}
IMAGE_KINDS = {"capture", "control_capture", "after_capture", "annotated"}
# 교체로 기록할 수 없는 증거 — 「문제가 있었다」를 세우는 자리라 바뀌면 케이스의 전제가 무너진다.
NEVER_SUPERSEDE = {"capture", "control_capture"}
IMAGE_MAGIC = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"RIFF", b"GIF8")
MIN_IMAGE_BYTES = 2048          # 시뮬 캡처는 최소 수십 KB — 2KB 미만은 캡처가 아니다
MAX_REPRO_ATTEMPTS = 3
MAX_VERIFY_ROUNDS = 3
# 라운드 하나에 걸려야 하는 서로 다른 격리 검증자 수. 새 케이스는 B5 라운드마다 세고 Codex 표는 빼며,
#   옛 케이스는 마지막 라운드에서 센다. 예전 값 3 에서 2 로 줄였다. 원장에 3명으로 이미 적힌 라운드는 그대로 통과한다(3 ≥ 2).
#   범위는 QA 결함 루프뿐이다. 개발 루프의 정족수는 scripts/dlp.py 의 REVIEW_MIN 이 따로 갖는다.
REQUIRED_VERIFIERS = 2
# 케이스별 승인(verify-policy --minimum · verify-override --min-verifiers)이 받는 인원의 상한.
#   기본값을 2 로 내린 뒤에도 사람이 그 케이스만 3명으로 더 엄하게 정할 수 있도록 상한을 따로 둔다.
MAX_VERIFIERS = 3
REQUIRED_CLEAN_STREAK = 2
REQUIRED_REPRO_SUCCESSES = 2    # 1회는 우연·타이밍일 수 있다

# 검증 라운드의 «클린» 기준 — **HIGH 발견 0**.
#   옛 기준은 «발견 0» 이라 LOW 하나에도 clean_streak 이 0 으로 떨어져 같은 루프를 다시 돌았다
#   (그래서 라운드가 끝없이 늘었다). 그 대부분이 「고칠 가치보다
#   다시 도는 비용이 큰」 LOW 였다. 그래서 MEDIUM·LOW 는 streak 을 안 깨되 **증발하지도 않게**
#   원장이 들고 있고(verify.open_medium/open_low + verify.deferred), B6 가 그걸 싣기 전에는
#   validate 가 B6=pass 를 거부한다(I-11). 기준을 느슨하게 하는 대신 남은 것을 드러내는 쪽이다.
#   ⚠️ 완화는 /qa-batch 전용이 아니라 이 레포의 **모든 케이스**에 적용된다(승인된 블라스트 반경).
DEFER_SEVERITIES = ("medium", "low")
MIN_FINDING_NOTE = 8            # 「LOW 3」 같은 개수만 적고 넘어가면 나중에 아무도 못 고친다
FINDINGS_REV = 1

# 측정 필드. 규칙을 바꾼 뒤 효과가 있었는지 재려면 라운드마다 무엇이
#   나왔는지가 남아 있어야 하는데, `set-verify` 는 라운드마다 개수를 **덮어써서**(open_medium·open_low)
#   라운드별 HIGH·발견 주체·책임 층·닫힌 시각이 원장 어디에도 없었다.
# ⚠️ 새 요건은 **이 표지가 붙은 케이스에만** 건다. 표지는 `new` 가 붙이고 이 변경 전 케이스에는 없다 —
#    날짜로 가르지 않는 이유: 이 변경이 머지되기 전에 옛 도구로 만든 케이스가 그 날짜 뒤에도
#    생기는데, 날짜로 가르면 그 케이스들이 머지 직후 한꺼번에 거부된다. 표지는 만든 도구가 붙이므로
#    «이 요건을 아는 도구로 만든 케이스» 와 정확히 같다. 원장의 기존 레코드는 한 줄도 안 바뀐다.
# ⚠️ 라운드 요건은 케이스가 아니라 **라운드**로 가른다 — 옛 케이스에서도 이 변경 뒤에 적는 라운드는
#    `verify.history` 에 한 줄을 남기고, 이력이 있는 라운드만 새 검사를 받는다.
METRICS_REV = 1
VERIFY_MODES = ("device", "code_capture")     # 실빌드 기기 검증 · 기기 없이 코드와 캡처 정독
FOUND_BY = ("verifier", "codex", "gate", "human")   # HIGH 를 누가 찾았나(격리 검증자·Codex·게이트·사람)
# 새로 적을 때 받는 주체. 게이트 빨강은 HIGH 가 아니라 «검증 시작 조건» 미충족이다
# (정본 .claude/agents/isolated-adversarial-verifier.md «검증 시작 조건»). gate 는 옛 기록을 읽고 세는 데만 남긴다.
FOUND_BY_WRITE = ("verifier", "codex", "human")
# 결함 책임 층. 앱 층(ui→cubit→repository→provider)과 그 곁(domain·model·core·design_system·app),
#   앱 밖(asset·platform·build·server)으로 나눈다. «기타» 칸은 두지 않는다 — 두면 분포가 그 칸으로 샌다.
CAUSE_LAYERS = ("ui", "cubit", "domain", "repository", "provider", "model", "core",
                "design_system", "app", "asset", "platform", "build", "server")
TS_FORMAT = "%Y-%m-%dT%H:%M:%S%z"              # now() 가 찍는 모양

# 사람 판단 종료(라운드는 2~3회까지만 돈다).
#   B5 가 상한(MAX_VERIFY_ROUNDS)에 닿으면 사람이 «여기서 닫는다» 를 정식 전이로 남긴다.
#   예전엔 이걸 `verify-override` 로 넘겼다 — 그건 «수렴 전에 사람이 멈췄다» 는 일반 예외라, 상한에서
#   결정대로 닫은 것과 부하 때문에 멈춘 것이 같은 칸에 섞였다.
#   그래서 같은 칸(verify_override)을 쓰되 종류를 남기고, 누가(사용자 답
#   원문)·왜(라운드별 사실)를 필수로 받는다. 통과 조건(I-3)은 이 칸을 예전과 똑같이 읽는다.
HUMAN_CLOSE = "human_close"
MIN_HUMAN_CLOSE_WHY = 20
# B5 종료 조건 — **새 케이스(metrics_rev)만**. 라운드 상한(MAX_VERIFY_ROUNDS)을 적용한다. 라운드 1 은 기기 검증, HIGH 0 이면 라운드 2 는
#   기기 없이 코드·캡처를 정독하는 검증으로 끝낸다(라운드마다 검증자 REQUIRED_VERIFIERS 명). HIGH 가 나오면 고친 뒤
#   한 라운드만 더(최대 3).
#   통과 ⇔ 마지막 라운드 클린(HIGH 0 · 검증자 REQUIRED_VERIFIERS 명 이상 만장일치) ∧ B5 라운드 ≥ MIN_B5_ROUNDS ∧
#          마지막 HIGH 라운드 뒤에 기기 라운드가 있다(HIGH 가 없었으면 전체에 기기 라운드가 있다).
#   쉬운 말로: 2라운드 HIGH 0 이면 통과, 2라운드에도 HIGH 면 고친 뒤 3라운드까지.
#   옛 케이스(표지 없음)는 예전 규칙(HIGH 0 연속 REQUIRED_CLEAN_STREAK 회, 상한을 넘어야 STOP)을 그대로 쓴다.
MIN_B5_ROUNDS = 2
# 고친 뒤 통과하려면 HIGH 가 나온 라운드 **뒤에** 기기 라운드가 있어야 하나. 오케스트레이터가 정한 기본값이고
#   사용자 확인을 기다린다 — False 로 바꾸면 기기 라운드가 B5 전체에 하나만 있으면 된다.
REQUIRE_DEVICE_AFTER_FIX = True
# Codex 에 «이 MEDIUM·LOW 가운데 숨은 HIGH 가 있나» 를 물어볼 라운드.
#   한 라운드 MEDIUM·LOW 합이 이 수 이상일 때만 묻고, Codex 는 정족수로 세지 않는다.
#   도구는 묻기를 강제하지 않는다 — 라운드를 적을 때 안내만 한다.
CODEX_HIDDEN_HIGH_MIN = 10

# 검증 정책 표지. 정본은 `.claude/agents/isolated-adversarial-verifier.md` 의
#   «라운드·종료·마무리 정리» 절이고, 이 파일은 그 절을 기계로 강제한다. 요지:
#   ① B5 라운드마다 격리 검증자 2명(한 명만 결함이라고 해도 결함) ② 1·2라운드는 돌고, 2라운드 이상 · 마지막 라운드
#   HIGH 0 이면 마친다 ③ 3라운드에도 HIGH 면 멈추고 격리 에이전트로 원인을 분석한다 — 정책 충돌이면 ⛔, 아니면 분석을
#   적고(`ack-analysis`) 4라운드 ④ 4라운드에도 HIGH 면 사용자에게 보고한다 ⑤ 마친 뒤 마지막 라운드의 MEDIUM·LOW 를
#   하나씩 정리(트리아지)하고, 고쳐야 하는 항목을 고친 뒤 게이트를 다시 초록으로 만든 다음 B6 로 간다.
# ⚠️ 표지는 `new` 가 붙이고, 표지가 없는 케이스(옛 케이스 · 표지 도입 전의 새 케이스)는 지금 규칙 그대로다. 다른 세션이
#    굴리는 회차를 중간에 바꾸지 않으려는 것이다(METRICS_REV 주석과 같은 이유).
# ⚠️ 키 이름이 `verify_policy` 가 아닌 이유: 그 키는 이미 «케이스별 정족수 승인»(`verify-policy` 명령) 객체가 쓴다.
VERIFY_RULE = "2026-11-02"
VERIFY_RULES = (VERIFY_RULE,)          # validate 가 아는 표지 값
# 기대 동작 대조 표지(개발 루프 dlp.py AC_TRACE 와 같은 장치). 그전에는 진단 카드 §4 기대 동작이
#   여러 항목일 때 항목마다 회귀 테스트가 있는지 아무도 세지 않았다. 표지 케이스는 §4 에 접두어(`<!-- ac-prefix: XX -->`)와 항목
#   ID 를 적고, 회귀 테스트 이름에 `[ID]` 를 넣는다. B4 통과 때 scripts/ac_trace.py 가 «원장에 건 회귀 테스트 안에 항목마다 태그가
#   있다» 와 «test/ 에 case.md 에 없는 태그가 없다» 를 본다. 테스트로 잠글 수 없는 항목은 그 줄에 `(기기)` — B5 가 기기로 본다.
#   표지 없는 케이스는 그대로다. 정본 = .claude/skills/_shared/ac-trace.md.
#   대조 검토: B4 끝(게이트 전)에 구현 코드를 보지 않는 격리 검증자 1명이 §4 항목마다
#   COVERED·WEAK·MISSING 을 판정하고, 그 검토(ac_review 증거)가 SOUND 이고 지금 §4·회귀 테스트와 같은 내용을 본 것이어야 B4 를
#   통과한다. 개발 루프 P2 의 대조 검증자와 같은 장치다.
AC_TRACE = "2026-11-20"
AC_TRACES = (AC_TRACE,)
RULE_VERIFIERS = 2                     # 표지 케이스의 B5 라운드당 격리 검증자 수(REQUIRED_VERIFIERS 와 따로 묶는다)
RULE_ANALYSIS_ROUND = 3                # 이 B5 라운드에도 HIGH 면 멈추고 원인 분석
RULE_REPORT_ROUND = 4                  # 분석 뒤 한 번 더 돈 라운드 — 여기서도 HIGH 면 사용자 보고
MIN_ANALYSIS_CAUSE = 20                # 원인 분석 한 줄(파일:라인 포함)의 최소 길이
# B5 1라운드 종료(HIGH 0건 · MEDIUM 3건 이하). 그전에는 QA 결함 루프(B5)가 2라운드 규칙만 따랐다.
#   표지 케이스의 첫 B5 라운드에 기기 판정 짝과
#   정독 짝을 함께 적고(표마다 --lane device|read · --model sonnet|opus), 두 짝 모두 Sonnet·Opus 표가 있고 그 라운드가 HIGH 0 ·
#   MEDIUM ONE_ROUND_MED_MAX 건 이하 · 핵심 판정 만장일치면 그 라운드로 B5 를 마친다. MEDIUM 은 마무리 정리에서 모두 고치고
#   (TRIAGE_ONE_ROUND_RULE), 고친 뒤에는 게이트만 다시 초록으로 만든다(검증을 다시 돌리지 않는다). HIGH 가 있거나 MEDIUM 이
#   ONE_ROUND_MED_MAX 를 넘으면 지금처럼 다음 라운드다. 표에 모델·갈래가 없으면(옛 도구로 적은 표) 1라운드로 마치지 않는다 : 
#   그래서 이미 도는 케이스는 2라운드 규칙 그대로 간다. 개발 루프의 1라운드 종료(dlp.py CLOSE_RULE)와는 따로다.
ONE_ROUND_MED_MAX = 3
CLAUDE_VERIFIER_MODELS = ("sonnet", "opus")  # 교차 검증 짝의 두 역할
CODEX_VERIFIER_ROLES = {"gpt-6.2-sol": "sonnet", "gpt-6.3-astra": "opus"}
VERIFIER_MODELS = (*CLAUDE_VERIFIER_MODELS, *CODEX_VERIFIER_ROLES)
CODEX_VERIFIER_ID = re.compile(r"codex-[A-Za-z0-9][A-Za-z0-9._-]*")
VERIFIER_LANES = ("device", "read")       # 기기 판정 짝 · 코드·캡처 정독 짝
LANE_NAME = {"device": "기기 판정", "read": "정독"}
# 재라운드 인원. 앞 B5 라운드에 HIGH 가 있었던 재라운드는 기기 판정 Sonnet 1명
#   (앞 HIGH 가 닫혔나 · 같은 요구의 다른 입력 · 수정이 바꾼 동작)과 수정 diff 를 읽는 Opus 정독 1명으로 돈다. 근거: 닫힘 확인
#   재라운드에서 «닫혔나» 를 두고 두 검증자가 갈리는 일은 드물고, 판정이 갈리는 HIGH 는 대개 수정 주변의
#   새 결함이다. 같은 증상이 닫힌 뒤 새 케이스로 다시 들어온 기능(`new --recur-of`)은 기기 판정을 REROUND_DEVICE_RECUR 명으로
#   되돌린다. 표지(reround_rule)가 있는 케이스만 받는다 — 옛 케이스는 지금 규칙 그대로다.
REROUND_RULE = "2026-12-14"
REROUND_DEVICE_MIN = 1
REROUND_DEVICE_RECUR = 2
# 마무리 정리(트리아지) — 영향·난이도·시간을 H·M·L 로 매기고, «고쳐야 하는 항목» 은 판정 함수 하나
#   (triage_must_fix)와 아래 상수 하나가 정한다. 종합 등급 LOW 항목만 고친다:
#   H=3·M=2·L=1 로 더해 3~4 = 종합 LOW(고친다), 5~6 = MID, 7~9 = HIGH(둘 다 고치지 않고 보고서에 남긴다).
#   항목의 상태는 판정과 정확히 같아야 한다 — 고쳐야 하면 fixed 만, 아니면 reported 만 받는다(«남은 항목은 고치지 않는다»).
#   다른 기준으로 바꾸려면 TRIAGE_FIX_RULE 한 줄만 바꾼다("all_low" = 셋 다 LOW · "any_low" = 하나라도 LOW).
#   항목마다 기록 당시의 기준(fix_rule)을 같이 적어서, 기준을 바꿔도 이미 적힌 항목은 그 기준으로 읽힌다.
TRIAGE_GRADES = ("H", "M", "L")
TRIAGE_SCORE = {"L": 1, "M": 2, "H": 3}
TRIAGE_OVERALL_LOW_MAX = 4             # 합 3~4 = 종합 LOW
TRIAGE_OVERALL_MID_MAX = 6             # 합 5~6 = 종합 MID, 7~9 = 종합 HIGH
TRIAGE_FIX_RULES = ("overall_low", "all_low", "any_low", "one_round_med")
# 1라운드 종료 케이스의 마무리 정리 기준(ONE_ROUND_MED_MAX 주석): MEDIUM 은 등급과 상관없이 모두 고치고, LOW 는 overall_low 다.
#   add-triage 가 케이스를 보고 고른다(triage_rule_of). 손으로 고를 수 있는 기준이 아니다.
TRIAGE_ONE_ROUND_RULE = "one_round_med"
TRIAGE_FIX_RULE = "overall_low"
TRIAGE_STATUSES = ("fixed", "reported")
TRIAGE_AXES = ("impact", "difficulty", "time")

FILE_LINE_RE = re.compile(r"((?:[\w.-]+/)*[\w.-]+\.(?:dart|py|json|yaml|sh|md)):(\d+)")
FIGMA_REF_RE = re.compile(r"\d+[:\-]\d+")


def now() -> str:
    return _dt.datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")


def die(msg, code=2):
    print(f"[qa_case] ✗ {msg}", file=sys.stderr)
    sys.exit(code)


def _parse_ledger(raw, path):
    """원장 바이트 → 상태. 파일이 없으면(None) 빈 원장이다. 깨진 파일은 traceback 대신 무엇을 할지 말한다."""
    if raw is None:
        return {"schema_version": SCHEMA_VERSION, "cases": []}
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        die(f"원장을 읽을 수 없다(JSON 이 깨졌다): {path} ({exc}) — 이 파일은 쓰지 않았다. "
            f"`git -C <트리> diff -- {os.path.basename(path)}` 로 무엇이 바뀌었는지 보고 "
            "`git checkout -- <원장>` 으로 되돌린 뒤 다시 친다")


def _read_ledger_bytes(path):
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except FileNotFoundError:
        return None


def load(path=STATE_PATH):
    return _parse_ledger(_read_ledger_bytes(path), path)


def _ledger_bytes(state):
    return (json.dumps(state, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def save(state, path):
    """원장을 통째로 바꿔 끼운다(임시 파일 → fsync → os.replace → 디렉터리 fsync).

    ⚠️ 옛 판은 `open(path, "w")` 로 파일을 먼저 잘라 낸 뒤 썼다. 쓰는 도중에 죽으면 원장이 반쪽이 되고,
       같은 순간 읽는 쪽은 잘린 JSON 을 읽었다(겹친 쓰기의 대부분이
       UnicodeDecodeError 로 끝났다). 지금은 읽는 쪽이 늘 «전» 아니면 «후» 의 온전한 파일만 본다.
    락 안에서 읽은 원장이면(ledger_txn) 바꿔 끼우기 직전에 그 뒤로 파일이 바뀌지 않았는지 다시 본다.
    """
    _atomic_write(path, _ledger_bytes(state), guard=lambda: _guard_unchanged(path))


# ---------------------------------------------------------------- 원장 락 · 원자적 쓰기
# 왜. 원장은 큰 파일 하나이고, 오케스트레이터가 한 응답에서 Bash 를 병렬로 내면 쓰기 둘이 겹친다.
#   옛 판은 락이 없어서 두 프로세스가 서로 다른 케이스를 고치면 먼저 쓴 쪽이 사라졌는데, 사라진 쪽도
#   «✓ 기록됨» 을 냈다(결정적으로 재현된다). 그래서 쓰기 명령 하나는 «락 → 읽기 → 바꾸기 → 검사 → 쓰기»
#   를 한 덩어리로 하고(ledger_txn), 쓰기는 원자적 교체로 한다(_atomic_write).
# ⚠️ 락은 원장 파일이 아니라 **따로 둔 락 파일**에 건다. os.replace 가 원장의 inode 를 바꾸므로 원장에 건
#    flock 은 교체 한 번에 의미를 잃는다. 락 파일 자리는 원장 실경로의 sha1 이라 워크트리 스크립트가
#    `--file $ORCH/…` 로 같은 원장을 가리켜도 같은 락을 잡는다.
# ⚠️ 락을 안 잡는 손 편집과 `git pull` 은 락이 못 막는다 — 그래서 바꿔 끼우기 직전에 «락 안에서 읽은
#    바이트» 와 지금 파일을 한 번 더 대조하고, 다르면 덮어쓰지 않고 LOCK_EXIT 로 멈춘다.
LOCK_EXIT = 75                  # EX_TEMPFAIL — «지금은 못 썼다. 아무것도 덮어쓰지 않았다»
DEFAULT_LOCK_TIMEOUT = 30.0     # 초. QA_CASE_LOCK_TIMEOUT 으로 바꾼다
STALE_TMP_SECONDS = 600         # 락을 쥔 채 보이는 임시 파일 가운데 이만큼 묵은 것은 죽은 쓰기의 잔해다
TMP_SUFFIX = ".tmp"
TEST_CRASH_EXIT = 86            # 자기검증 전용 «쓰는 도중 죽기» 훅의 종료코드
_TXN = {}                       # realpath(원장) → 락 안에서 읽은 바이트의 sha256(파일이 없었으면 None)
_CMDLINE = []                   # 락 보유자 정보에 적는 명령줄(main 이 채운다)
# 락을 안 잡는 명령 — 원장을 쓰지 않는다(`render --check` 도 여기에 든다. main 이 따로 가른다).
READ_ONLY_CMDS = frozenset({"validate", "route", "show", "metrics", "batch-candidates", "selftest", "--selftest"})


def _rp(path):
    return os.path.realpath(os.path.abspath(path))


def lock_dir():
    """락 파일 자리. 기본은 레포 밖 `~/.cache/qa-batch/locks` — 레포 안에 두면 원장 폴더 규칙
    (pr_ready 의 확장자 검사)과 지문의 미추적 파일 검사에 걸린다. 자기검증은 QA_CASE_LOCK_DIR 로 비켜 간다."""
    d = os.environ.get("QA_CASE_LOCK_DIR")
    if d:
        return os.path.abspath(os.path.expanduser(d))
    return os.path.join(os.path.expanduser("~"), ".cache", "qa-batch", "locks")


def lock_path(ledger):
    return os.path.join(lock_dir(), hashlib.sha1(_rp(ledger).encode("utf-8")).hexdigest() + ".lock")


def lock_timeout():
    raw = (os.environ.get("QA_CASE_LOCK_TIMEOUT") or "").strip()
    if not raw:
        return DEFAULT_LOCK_TIMEOUT
    try:
        return max(0.0, float(raw))
    except ValueError:
        die(f"QA_CASE_LOCK_TIMEOUT 이 초 단위 숫자가 아니다: {raw!r} — 비우면 {DEFAULT_LOCK_TIMEOUT:g}초다")


def _under_tempdir(path):
    """자기검증용 훅이 실제 원장에 닿지 않게 — 임시 디렉터리 아래 원장에서만 켠다."""
    t = _rp(tempfile.gettempdir())
    p = _rp(path)
    return p == t or p.startswith(t + os.sep)


def _test_crash(point, ledger):
    """자기검증 전용: QA_CASE_TEST_CRASH=<point> 이면 그 자리에서 정리 없이 죽는다(전원이 나간 것처럼).
    임시 디렉터리 아래 원장에서만 듣는다 — 실제 원장 쓰기를 이 손잡이로 죽이는 길은 없다."""
    if os.environ.get("QA_CASE_TEST_CRASH") == point and _under_tempdir(ledger):
        sys.stderr.flush()
        os._exit(TEST_CRASH_EXIT)


def _read_holder(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            txt = fh.read().strip()
    except OSError:
        return "알 수 없음(락 파일을 못 읽었다)"
    try:
        h = json.loads(txt)
        return f"pid={h.get('pid')} · 명령={h.get('cmd')!r} · 시각={h.get('at')}"
    except ValueError:
        return f"알 수 없음({txt[:120]!r})"


@contextlib.contextmanager
def ledger_lock(ledger):
    """원장 하나의 프로세스 간 배타 락. 시간 안에 못 잡으면 쓰지 않고 LOCK_EXIT 로 멈춘다(자동 재시도 없음).

    flock 은 프로세스가 죽으면 커널이 푼다 — 그래서 «주인 없이 남은 락» 은 생기지 않는다. 락 파일에 적힌
    보유자 정보는 안내용이고, 락 자체는 그 정보와 무관하다.
    """
    import fcntl

    path = lock_path(ledger)
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        wait = lock_timeout()
        deadline = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if exc.errno not in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EACCES):
                    raise
                if time.monotonic() >= deadline:
                    die(f"BLOCK: 원장 락을 {wait:g}초 안에 못 잡았다 — 다른 qa_case 가 같은 원장을 쓰는 중이다"
                        f"(보유자 {_read_holder(path)} · 락 {path}). 아무것도 덮어쓰지 않았다. "
                        "그 명령이 끝난 뒤 같은 명령을 다시 친다(기다림을 늘리려면 QA_CASE_LOCK_TIMEOUT=<초>)",
                        LOCK_EXIT)
                time.sleep(0.05)
        holder = json.dumps({"pid": os.getpid(), "cmd": " ".join(_CMDLINE) or "?", "at": now(),
                             "ledger": _rp(ledger)}, ensure_ascii=False)
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, holder.encode("utf-8"))
        yield path
    finally:
        os.close(fd)        # 닫으면 flock 이 풀린다


def _digest_bytes(raw):
    return None if raw is None else hashlib.sha256(raw).hexdigest()


@contextlib.contextmanager
def ledger_txn(path):
    """쓰기 명령 하나 = 락 → 읽기(바이트 지문 기억) → [명령이 바꾸고 commit 이 검사·저장] → 락 해제."""
    with ledger_lock(path):
        raw = _read_ledger_bytes(path)
        key = _rp(path)
        _TXN[key] = _digest_bytes(raw)
        try:
            _sweep_stale_tmp(path)
            yield _parse_ledger(raw, path)
        finally:
            _TXN.pop(key, None)


def _guard_unchanged(path):
    """락 안에서 읽은 뒤 원장이 바뀌었으면(손 편집·git pull·락을 모르는 옛 판) 덮어쓰지 않는다."""
    key = _rp(path)
    if key not in _TXN:
        return
    cur = _digest_bytes(_read_ledger_bytes(path))
    if cur != _TXN[key]:
        die("BLOCK: 원장이 읽은 뒤 바뀌었다 — 락을 안 잡는 쪽(손 편집·git pull·락이 없는 옛 qa_case)이 그 사이에 "
            f"썼다({(_TXN[key] or '없음')[:12]} → {(cur or '없음')[:12]}). 이 명령의 변경은 쓰지 않았다. "
            f"`git -C <트리> diff -- {os.path.basename(path)}` 로 그 변경이 의도한 것인지 본 뒤 같은 명령을 다시 친다",
            LOCK_EXIT)


def _fsync_dir(d):
    try:
        fd = os.open(d, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _atomic_write(path, data, guard=None):
    """같은 디렉터리의 임시 파일에 쓰고 flush·fsync 한 뒤 os.replace 로 바꿔 끼우고 디렉터리를 fsync 한다.
    원래 파일의 권한 비트를 이어받는다(mkstemp 는 0600 으로 만든다)."""
    d = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(d, exist_ok=True)
    try:
        mode = os.stat(path).st_mode & 0o7777
    except FileNotFoundError:
        um = os.umask(0)
        os.umask(um)
        mode = 0o666 & ~um
    fd, tmp = tempfile.mkstemp(dir=d, prefix=f".{os.path.basename(path)}.", suffix=TMP_SUFFIX)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        _test_crash("after_tmp", path)
        if guard:
            guard()
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    _fsync_dir(d)


def _sweep_stale_tmp(ledger):
    """락을 쥔 채로, 원장 폴더에 남은 죽은 쓰기의 임시 파일(STALE_TMP_SECONDS 보다 묵은 것)을 지운다."""
    d = os.path.dirname(os.path.abspath(ledger)) or "."
    names = (os.path.basename(ledger), "cases-status.md")
    try:
        entries = os.listdir(d)
    except OSError:
        return
    cutoff = time.time() - STALE_TMP_SECONDS
    for n in entries:
        if not (n.endswith(TMP_SUFFIX) and any(n.startswith(f".{b}.") for b in names)):
            continue
        p = os.path.join(d, n)
        try:
            if os.path.isfile(p) and not os.path.islink(p) and os.path.getmtime(p) < cutoff:
                os.unlink(p)
        except OSError:
            pass


def find(state, case_id):
    for c in state.get("cases", []):
        if c["id"] == case_id:
            return c
    die(f"케이스 없음: {case_id}")


def sha256(path):
    if not os.path.exists(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# 지문에서 빼는 경로 — 원장 자신이다. 원장은 커밋 대상이고 이 루프의 **모든 단계가** 그걸
# 쓴다. 안 빼면 `set-gate GREEN` 이 지문을 찍은 직후 그 커밋이 지문을 바꿔서, 다음 기록
# 하나만으로 B5 가 «게이트 초록 이후 코드가 바뀌었다» 로 죽는다 = 루프가 B5 를 영영 못 넘는다.
LEDGER_PATHS = ("docs/project-guide/qa-cases",)


def source_digest(root=ROOT):
    """작업 트리의 현재 내용 지문. 게이트 초록 이후 **코드**가 바뀌면 이 값이 달라진다.

    커밋을 안 하는 루프라 HEAD 만으로는 stale 초록을 못 잡는다 → 미커밋 변경까지 넣는다.
    셋을 다 본다:
      ① HEAD ② 추적 파일의 미커밋 diff ③ **미추적 파일**의 경로+내용
    ③ 이 필요한 이유: `git diff HEAD` 는 새 파일을 안 본다. 그런데 이 루프가 B4 에서 반드시
    만드는 회귀 테스트가 바로 새 파일이라, ③ 이 없으면 «게이트 이후에 만든, 한 번도 안 돌아간
    테스트» 를 B6 증거로 등록해도 봉인이 조용히 통과한다(fail-open).
    원장 경로(LEDGER_PATHS)는 ②③ 에서 뺀다 — 위 주석 참조.

    git 이 없거나 실패하면 None(그 경우 결박 검사는 SKIP 이고, set-gate 가 그 사실을 노트에 남긴다).
    """
    ex = [f":(exclude){p}" for p in LEDGER_PATHS]
    try:
        head = subprocess.run(["git", "-C", root, "rev-parse", "HEAD"],
                              capture_output=True, text=True, timeout=20)
        diff = subprocess.run(["git", "-C", root, "diff", "HEAD", "--", ".", *ex],
                              capture_output=True, text=True, timeout=60)
        untr = subprocess.run(["git", "-C", root, "ls-files", "-o", "--exclude-standard",
                               "--", ".", *ex],
                              capture_output=True, text=True, timeout=60)
        if head.returncode or diff.returncode or untr.returncode:
            return None
        h = hashlib.sha256()
        h.update(head.stdout.encode())
        h.update(diff.stdout.encode())
        for rel in sorted(x for x in untr.stdout.splitlines() if x.strip()):
            h.update(b"\0U\0" + rel.encode())
            h.update((sha256(os.path.join(root, rel)) or "").encode())
        return h.hexdigest()[:16]
    except (OSError, subprocess.SubprocessError):
        return None


# ---------------------------------------------------------------- 증거 신선도 · B5 봉인 · 게이트 결합
# 왜. 증거에는 «무엇을 검증한 것인가» 가 없었다. HIGH 로 B4 를 되돌린 뒤 새 수정 후 캡처 없이도 B4 가 통과했고,
#   코드가 바뀐 뒤 아무 초록 로그로 `set-gate GREEN` 을 다시 부르면 새 지문으로 봉인되면서 B4·B5 pass 가 그대로
#   남았다. 그래서 표지(evidence_rev) 케이스부터:
#   - fix_epoch(수정 회차) — HIGH 로 B4 를 되돌릴 때·--amend·reopen·set-gate RED·B4 가 pass 에서 내려갈 때 1 오른다.
#     «후» 성격 증거(after_capture·gate)와 B5 의 마지막 라운드는 지금 회차에 묶여야 통과한다.
#   - «전» 성격 증거(capture·control_capture)는 지금 코드와 맞추지 않는다. 맞추려고 다시 찍으면 «전» 이 «후» 가
#     되는 위조다. 대신 B4 가 이미 pass 인데 새로 걸면 사유(--late-before-why)를 요구하고 원장에 남긴다.
#   - B5 를 통과하는 순간 b5_seal{tree_digest·head·base_sha·base_ref·patch_id·patch_algo} 를 남긴다. patch_id 는 칸 이름만
#     옛 patch-id 를 따랐고, 값은 맥락 없는 diff 본문의 sha256 이다(patch_id_of). 그 뒤 set-gate GREEN 이 지문을 바꾸려 하면
#     수정 내용 지문을 다시 센다. 같으면(dev 머지만 섞였다) reseals[] 에 남기고 받고, 다르면 거부한다.
#   - set-gate GREEN 은 그 트리 git 디렉터리의 게이트 기록(qa-batch-gate-job → 없으면 rcm-last-job)이 지금 HEAD 의
#     full 게이트일 때만 증거에 묶는다(bind.gate). 표지 케이스는 기록이 없거나 어긋나면 사유(--unbound-why) 없이는 거부한다.
#   - 수정 후 캡처·검증자 표는 등록 순간의 수정 내용 지문(fix — patch_id_of 와 같은 셈법, base 는 merge-base HEAD origin/dev)을
#     갖는다. B4 통과는 지금 회차 수정 후 캡처 가운데 지금 지문과 같은 것이, B5 통과는 거기에 더해 마지막 라운드 표 전부가
#     지금 지문과 같아야 한다. 회차는 그 케이스의 HIGH 로만 오르므로, 같은 묶음(같은 브랜치)의 다른 케이스를 다시 고쳐 코드가
#     바뀌면 회차만으로는 옛 캡처·옛 표가 그대로 지났다(D1). dev 머지만 섞이면 지문이 같아 그대로 지난다.
#   - 게이트(set-gate GREEN)·B4·B5 통과·지문 증거는 그 케이스 브랜치에 선 트리에서 부를 때만 받는다(branch_check). 다른 묶음
#     워크트리의 스크립트로 불러도 전부 통과했다(D2). 케이스에 브랜치가 없으면 대조를 건너뛰고 그 사실을 증거·봉인에 남긴다.
# ⚠️ 표지가 없는 옛 케이스(원장의 기존 레코드 전부)는 지금 동작 그대로다. 증거 필드를 추측으로 채우지 않는다.
EVIDENCE_REV = 1
AFTER_KINDS = ("after_capture", "gate")
BEFORE_KINDS = ("capture", "control_capture")
STAGE_KINDS = ("verifier", "after_capture")
FIX_KINDS = ("after_capture", "verifier")    # 등록 순간의 수정 내용 지문(fix)을 갖는 증거
_HEX64 = re.compile(r"[0-9a-f]{64}")
MIN_LATE_BEFORE_WHY = 10
MIN_UNBOUND_WHY = 10
MIN_REUSE_WHY = 10              # 지난 회차 캡처를 지금 회차 수정 후 캡처로 다시 쓰는 사유(--reuse-why)
SEAL_BASE_REF_DEFAULT = "origin/dev"     # 수정 내용 지문을 잴 base. 묶음 브랜치는 이 ref 에서 잘려 PR 로 간다(QA_CASE_SEAL_BASE)
GATE_RECORDS = ("qa-batch-gate-job", "rcm-last-job")     # gate_batch.py run · remote_ci.sh 가 쓰는 자리(그 순서로 본다)
_GATE_RECORD_RE = re.compile(r"^(\d+) (\S+) ([0-9a-f]{7,40})?(?: (\S+))?\s*$")   # gate_batch.py _RECORD 와 같은 꼴
STAGE_MANIFEST = "qa-batch-stage.json"   # verify_stage.sh create 가 무대 git 디렉터리에 쓴다
# remote_ci.sh 가 full 게이트 초록에서 찍는 줄(scripts/remote_ci.sh «이 한 줄이 게이트 증거다»). 범위 칸이 없는 세 칸
#   rcm-last-job 은 이 줄이 같은 sha 의 scope=full 을 말할 때만 결합으로 친다 — 단건 루프(qa-defect-fix §3)는
#   gate_batch.py 없이 remote_ci.sh 로 게이트를 낸다.
# B5 이어받기. B5 판정(마지막 라운드 표 · B5 봉인)이 본 수정 내용과 지금 수정 내용이 다를 때,
#   달라진 파일이 모두 화면과 무관한 경로면 그 판정을 이어받는다. 판정은 개발 루프 P3 이어받기(dlp.py --carry-p3)와 같은 함수 : 
#   scripts/render_paths.py 의 carry_paths_problem 이다(assets/·*.rois.json 은 언제나 화면 쪽, 목록 밖은 전부 화면 쪽).
#   달라진 파일은 두 수정 내용 지문의 파일별 diff 를 비교해 구한다(fix_changed_paths). 두 커밋 사이 diff 로 구하면 dev 머지가 섞여
#   화면 쪽으로 넘어가기 쉽다. 이어받으면 원장 b5_carries[] 에 {바뀐 경로 · 판정 · 두 지문 · 두 HEAD · 어디서} 를 남긴다.
#   이어받는 자리는 둘이다. B5 통과(set-phase B5 pass)에서 마지막 라운드 표·수정 후 캡처가 본 지문이 지금과 다를 때,
#   B5 봉인 뒤 set-gate GREEN 이 지문이 바뀐 코드를 봉인하려 할 때. 판정 모듈을 못 부르거나 git 이 실패하면 이어받지 않는다.
#   마무리 정리 봉인(triage_seals) 뒤의 변경은 이 길을 타지 않는다(그쪽은 고친 항목의 근거로 설명한다).
B5_CARRY_WHERE = ("B5 pass", "set-gate")
_REMOTE_FULL_RE = re.compile(r"게이트 통과 \(.*@ ([0-9a-f]{7,40}) · scope=([A-Za-z0-9_-]+)")


def is_evidence_case(case):
    """증거 신선도 요건을 받는 케이스인가 — `new` 가 붙인 표지가 있을 때만(값이 이상해도 참 — is_metrics_case 와 같다)."""
    return case.get("evidence_rev") is not None


def fix_epoch(case):
    v = case.get("fix_epoch")
    return v if _nn_int(v) else 0


def evidence_epoch(e):
    """그 증거가 묶인 수정 회차. 수정 후 캡처를 같은 경로로 다시 찍어 «교체» 로 적었으면 교체한 때의 회차다.
    게이트는 교체로 회차를 옮기지 않는다 — 새 회차의 게이트는 set-gate GREEN(기록 결합)으로만 생긴다."""
    if e.get("kind") == "after_capture" and _nn_int(e.get("superseded_epoch")):
        return e["superseded_epoch"]
    v = e.get("epoch")
    return v if _nn_int(v) else None


def fresh_evidence(case, kind):
    ep = fix_epoch(case)
    return [e for e in ev(case, kind) if evidence_epoch(e) == ep]


def epoch_started_at(case):
    """지금 수정 회차가 시작된 때(UTC epoch 초) — 회차 0 이거나 기록이 없으면 None."""
    log = case.get("fix_epoch_log") or []
    if not fix_epoch(case) or not log or not isinstance(log[-1], dict):
        return None
    try:
        return _dt.datetime.strptime(log[-1].get("at") or "", TS_FORMAT).timestamp()
    except ValueError:
        return None


def stale_after_problems(case, full, sha, cur_fix=None):
    """이 파일을 지금 회차의 수정 후 캡처로 받으면 안 되는 이유(빈 목록 = 받아도 된다) — 표지 케이스만.

    ① 같은 케이스의 **앞 회차** 수정 후 캡처와 내용이 같다 — 고치기 전 화면을 다시 건 것이다.
    ② 파일 시각이 지금 회차가 시작된 때보다 이르다 — 고치기 전에 찍었다.
    ③ 같은 회차라도 지금(cur_fix)과 **다른 수정 내용 지문**으로 건 수정 후 캡처와 내용이 같다 — 묶음 코드가 바뀌기 전 화면을
       다시 걸어 새 지문만 받는 길이다(D1).
    다른 케이스와 내용이 같은 것은 보지 않는다 — 한 빌드로 여러 케이스를 검증하며 캡처를 나눠 쓰는 것이 정상 경로다.
    """
    ep, out = fix_epoch(case), []
    # 한 기록에 짝이 둘일 수 있다 — 처음 건 내용(epoch·sha256·fix)과 교체한 내용(superseded_epoch·superseded_sha256·
    #   superseded_fix). 회차를 모르는 짝은 앞 회차로 친다(fail-closed).
    pairs = []
    for e in ev(case, "after_capture"):
        pairs.append((e.get("epoch"), e.get("sha256"), e.get("path"), e.get("fix")))
        if e.get("superseded_sha256"):
            pairs.append((e.get("superseded_epoch"), e.get("superseded_sha256"), e.get("path"), e.get("superseded_fix")))
    hit = next(((e_ep, p) for e_ep, e_sha, p, _f in pairs if e_sha == sha and e_ep != ep), None)
    if hit:
        out.append(f"이 파일은 수정 회차 {hit[0]} 의 수정 후 캡처({hit[1]})와 같은 내용이다(sha {sha[:12]})")
    if cur_fix is not None:
        moved = next(((p, f) for e_ep, e_sha, p, f in pairs
                      if e_sha == sha and e_ep == ep and isinstance(f, dict) and f.get("patch_id")
                      and not fix_matches(f, cur_fix)), None)
        if moved:
            out.append(f"이 파일은 수정 내용 지문 {str(moved[1].get('patch_id'))[:12]} 일 때 건 수정 후 캡처({moved[0]})와 같은 "
                       f"내용이다 — 지금 지문은 {str(cur_fix.get('patch_id'))[:12]} 다(그 뒤 이 묶음의 코드가 바뀌었다)")
    started = epoch_started_at(case)
    if started is not None:
        try:
            mt = os.path.getmtime(full)
        except OSError:
            mt = None
        if mt is not None and mt < started:
            out.append(f"이 파일의 시각({_mtime_utc(full)})이 지금 수정 회차 {ep} 이 시작된 때"
                       f"({case['fix_epoch_log'][-1].get('at')})보다 이르다 — 고치기 전에 찍었다")
    return out


def _bump_epoch(case, why):
    """수정 회차를 하나 올린다(표지 케이스만). 지난 회차의 B5 봉인은 b5_seal_history 로 옮긴다 — 고친 뒤의 B5 는 새로 봉인한다."""
    if not is_evidence_case(case):
        return
    case["fix_epoch"] = fix_epoch(case) + 1
    case.setdefault("fix_epoch_log", []).append({"epoch": case["fix_epoch"], "at": now(), "why": why})
    seal = case.pop("b5_seal", None)
    reseals = case.pop("reseals", None)
    tseals = case.pop("triage_seals", None)     # 마무리 정리 봉인도 그 B5 봉인에 딸린 기록이라 같이 옮긴다(표지 케이스만 생긴다)
    if seal is not None:
        rec = {"seal": seal, "reseals": reseals or [], "retired_at": now(), "why": why}
        if tseals:
            rec["triage_seals"] = tseals
        case.setdefault("b5_seal_history", []).append(rec)


def _git(root, *args, input_text=None, timeout=60):
    """git 한 번 — (종료코드, stdout). 못 돌면 (None, "")."""
    try:
        r = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True, timeout=timeout,
                           input=input_text)
    except (OSError, subprocess.SubprocessError):
        return None, ""
    return r.returncode, r.stdout


def git_head(root=ROOT):
    rc, out = _git(root, "rev-parse", "HEAD", timeout=20)
    return out.strip() if rc == 0 and out.strip() else None


def seal_base_ref():
    return (os.environ.get("QA_CASE_SEAL_BASE") or "").strip() or SEAL_BASE_REF_DEFAULT


PATCH_ALGO = "u0-sha256-v2"      # 수정 내용 지문의 셈법 이름 — 봉인·재봉인에 같이 남기고, 다르면 대조하지 않는다(fail-closed)
#   v2: 원장 폴더(LEDGER_PATHS)를 뺀다. v1 은 케이스 카드만 고친 커밋도 «수정 내용이 바뀌었다» 로 셌다.


def patch_id_of(root, base_sha, head):
    """base_sha...head 의 수정 내용 지문(칸 이름은 옛 patch-id 를 따라 patch_id 다). 못 세면 None.

    `git diff -U0 --binary` 본문에서 위치에 딸린 줄만 지우고 나머지 바이트를 그대로 sha256 한다.
      · hunk 머리(`@@ -a,b +c,d @@ <함수 문맥>`)는 `@@` 로 — 줄 번호와 함수 문맥은 dev 가 위·아래를 바꾸면 달라진다.
      · `index <앞 blob>..<뒤 blob>` 줄은 뺀다 — dev 가 같은 파일의 먼 줄을 바꾸면 두 blob sha 가 다 바뀐다.
    맥락 줄(-U0)이 없어 dev 가 수정 hunk 옆 줄만 바꾼 머지는 같은 값이고, 공백을 그대로 세어 문자열 속
    띄어쓰기만 바꾼 수정은 다른 값이 나온다(`git patch-id` 는 공백을 무시했다). 이진 자산은 --binary 본문으로 센다.
    원장 폴더(LEDGER_PATHS)는 세지 않는다. source_digest·tracked_changes 와 같은 기준이다. 묶음 브랜치에는 케이스 카드만 고친
    커밋이 실제로 들어가는데, 그 커밋까지 세면 B5 봉인 뒤의 재봉인이 «B4 부터 다시» 로 거부됐다.
    """
    if not base_sha or not head or base_sha == head:
        return None
    try:
        r = subprocess.run(["git", "-C", root, "-c", "core.quotepath=false", "diff", "-U0", "--binary", "--no-color",
                            "--no-ext-diff", "--no-textconv", "--no-renames", "--src-prefix=a/", "--dst-prefix=b/",
                            f"{base_sha}...{head}", "--", ".", *[f":(exclude){p}" for p in LEDGER_PATHS]],
                           capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0 or not r.stdout.strip():
        return None
    body = []
    for ln in r.stdout.split(b"\n"):
        if ln.startswith(b"@@"):
            body.append(b"@@")
        elif ln.startswith(b"index "):
            continue
        else:
            body.append(ln)
    return hashlib.sha256(b"\n".join(body)).hexdigest()


def fix_fingerprint(root=ROOT, tip=None, base_ref=None, fallback_base=None):
    """수정 내용 지문 — {patch_id, patch_algo, head, base_sha, base_ref}. 못 세면 patch_id 가 None.

    tip 을 주면 HEAD 대신 그 커밋을 잰다(4.5 무대가 구운 그 케이스 브랜치의 끝). fallback_base 는 그 끝이 이미 base 에
    들어가 merge-base 가 끝과 같아졌을 때 대신 쓸 base 다(B5 봉인 때의 base — seal_drift_warning 과 같은 이유)."""
    base_ref = base_ref or seal_base_ref()
    head = tip or git_head(root)
    base = None
    if head:
        rc, mb = _git(root, "merge-base", head, base_ref, timeout=30)
        base = mb.strip() if rc == 0 and mb.strip() else None
    if fallback_base and base == head:
        base = fallback_base
    return {"patch_id": patch_id_of(root, base, head), "patch_algo": PATCH_ALGO, "head": head,
            "base_sha": base, "base_ref": base_ref}


def seal_now(root=ROOT, base_ref=None):
    """지금 트리의 봉인 값 — {tree_digest, head, base_sha, base_ref, patch_id, patch_algo, at}. 하나라도 못 세면 그 칸이 None."""
    fx = fix_fingerprint(root, base_ref=base_ref)
    return {"tree_digest": source_digest(root), "head": fx["head"], "base_sha": fx["base_sha"], "base_ref": fx["base_ref"],
            "patch_id": fx["patch_id"], "patch_algo": PATCH_ALGO, "at": now()}


def fix_matches(f, ref):
    """두 수정 내용 지문이 같은 수정을 말하나 — 셈법이 지금 것이고 지문이 있고 같을 때만. 못 센 쪽이 있으면 다르다로 친다."""
    return (isinstance(f, dict) and isinstance(ref, dict) and f.get("patch_algo") == PATCH_ALGO
            and ref.get("patch_algo") == PATCH_ALGO and bool(f.get("patch_id")) and f.get("patch_id") == ref.get("patch_id"))


def evidence_fix(e):
    """그 증거가 본 수정 내용 지문 — 수정 후 캡처를 같은 자리에 다시 찍어 교체로 적었으면 교체한 때의 지문(evidence_epoch 와 같다)."""
    f = e.get("superseded_fix") if e.get("kind") == "after_capture" and "superseded_fix" in e else e.get("fix")
    return f if isinstance(f, dict) else None


_RENDER_PATHS_CACHE = {}


def load_render_paths(root=None):
    """화면 무관 경로의 공용 판정 모듈(<레포>/scripts/render_paths.py)을 경로로 부른다. 못 부르면 None(이어받지 않는다).
    sys.path 를 건드리지 않고 바이트코드도 남기지 않는다(load_ac_trace 와 같은 이유)."""
    import importlib.util
    path = os.path.join(root or ROOT, "scripts", "render_paths.py")
    if path in _RENDER_PATHS_CACHE:
        return _RENDER_PATHS_CACHE[path]
    mod = None
    if os.path.isfile(path):
        spec = importlib.util.spec_from_file_location("qa_case_render_paths", path)
        mod = importlib.util.module_from_spec(spec)
        prev = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            spec.loader.exec_module(mod)
        except Exception:            # 판정기가 깨졌으면 못 부른 것과 같다. 부른 쪽이 이어받지 않는다
            mod = None
        finally:
            sys.dont_write_bytecode = prev
    _RENDER_PATHS_CACHE[path] = mod
    return mod


def fix_file_digests(root, base_sha, head):
    """base_sha...head 수정 내용의 파일별 지문 {경로: sha256}: patch_id_of 와 같은 diff·같은 정규화를 파일마다 나눠 센다.
    못 세면 None. 따옴표로 감싼 경로(특수 문자)는 가르지 못하니 None 이다(모르면 이어받지 않는다)."""
    if not base_sha or not head or base_sha == head:
        return None
    try:
        r = subprocess.run(["git", "-C", root, "-c", "core.quotepath=false", "diff", "-U0", "--binary", "--no-color",
                            "--no-ext-diff", "--no-textconv", "--no-renames", "--src-prefix=a/", "--dst-prefix=b/",
                            f"{base_sha}...{head}", "--", ".", *[f":(exclude){p}" for p in LEDGER_PATHS]],
                           capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    out, cur, body = {}, None, []
    lines = r.stdout.split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()                      # 출력 끝 줄바꿈: 남기면 마지막 파일만 지문이 달라진다(순서에 따라 같은 diff 가 다르게 센다)
    for ln in lines:
        if ln.startswith(b"diff --git "):
            if cur is not None:
                out[cur] = hashlib.sha256(b"\n".join(body)).hexdigest()
            rest = ln[len(b"diff --git "):]
            k = (len(rest) - 5) // 2           # rest = a/<경로> b/<경로>(이름 바꿈을 끄고 있어 두 경로가 같다)
            if not rest.startswith(b"a/") or (len(rest) - 5) % 2 or rest[2 + k:5 + k] != b" b/" or rest[2:2 + k] != rest[5 + k:]:
                return None
            cur, body = rest[2:2 + k].decode("utf-8", errors="replace"), []
        elif cur is not None and not ln.startswith(b"index "):
            body.append(b"@@" if ln.startswith(b"@@") else ln)
    if cur is not None:
        out[cur] = hashlib.sha256(b"\n".join(body)).hexdigest()
    return out


def fix_changed_paths(root, a, b):
    """두 수정 내용 지문(a → b) 사이에 diff 가 달라진 파일: 한쪽에만 있는 파일 포함. 못 세면 None."""
    da = fix_file_digests(root, (a or {}).get("base_sha"), (a or {}).get("head"))
    db = fix_file_digests(root, (b or {}).get("base_sha"), (b or {}).get("head"))
    if da is None or db is None:
        return None
    return sorted(p for p in set(da) | set(db) if da.get(p) != db.get(p))


def b5_carry_problem(from_fix, to_fix, root=None):
    """(바뀐 경로 목록|None, 이어받기를 막는 이유|None): B5 이어받기 판정(B5_CARRY_WHERE 주석)."""
    if not (isinstance(from_fix, dict) and isinstance(to_fix, dict) and from_fix.get("patch_algo") == PATCH_ALGO
            and to_fix.get("patch_algo") == PATCH_ALGO and from_fix.get("patch_id") and to_fix.get("patch_id")):
        return None, "수정 내용 지문이 없거나 셈법이 지금 것이 아니다. 무엇이 바뀌었는지 대조할 수 없다"
    rp = load_render_paths()
    if rp is None:
        return None, "화면 무관 경로 판정(scripts/render_paths.py)을 못 불렀다. 판정 없이 이어받지 않는다"
    paths = fix_changed_paths(root or ROOT, from_fix, to_fix)
    return paths, rp.carry_paths_problem(paths)


def b5_carries(c):
    """지금 수정 회차의 B5 이어받기 기록: 모양이 맞고 지금 판정(render_paths)을 지나는 것만. 판정 모듈을 못 부르면 없다."""
    ep, rp = fix_epoch(c), load_render_paths()
    if rp is None:
        return []
    return [x for x in c.get("b5_carries") or [] if isinstance(x, dict) and x.get("epoch") == ep
            and x.get("patch_algo") == PATCH_ALGO and x.get("from_patch_id") and x.get("to_patch_id")
            and isinstance(x.get("paths"), list) and rp.carry_paths_problem(x["paths"]) is None]


def carried_to(c, from_pid, to_pid):
    """from_pid 의 판정이 이어받기 기록을 따라 to_pid 까지 이어지나(같으면 참)."""
    if not from_pid or not to_pid:
        return False
    edges = {}
    for x in b5_carries(c):
        edges.setdefault(x["from_patch_id"], set()).add(x["to_patch_id"])
    seen, todo = {from_pid}, [from_pid]
    while todo:
        for n in edges.get(todo.pop(), ()):
            if n not in seen:
                seen.add(n)
                todo.append(n)
    return to_pid in seen


def fix_matches_carried(c, f, ref):
    """fix_matches 이거나, f 의 판정을 이어받기 기록으로 ref 까지 이어받았다."""
    if fix_matches(f, ref):
        return True
    return (isinstance(f, dict) and isinstance(ref, dict) and f.get("patch_algo") == PATCH_ALGO
            and ref.get("patch_algo") == PATCH_ALGO and carried_to(c, f.get("patch_id"), ref.get("patch_id")))


def _carry_record(c, from_fix, to_fix, paths, where):
    rp = load_render_paths()
    return {"at": now(), "epoch": fix_epoch(c), "where": where, "patch_algo": PATCH_ALGO,
            "from_patch_id": from_fix.get("patch_id"), "to_patch_id": to_fix.get("patch_id"),
            "from_head": from_fix.get("head"), "to_head": to_fix.get("head"), "paths": list(paths),
            "verdict": getattr(rp, "VERDICT", "non_render"), "judge": "scripts/render_paths.py"}


_AFTER_COMMIT = []      # 저장이 끝난 뒤에 알릴 문장(이어받기): 저장이 거부되면 알리지 않는다


def _carry_errs(c, t):
    """B5 이어받기 기록의 모양과 판정(I-13). 판정은 공용 함수로 다시 센다. 손으로 고친 경로 목록을 그대로 믿지 않는다."""
    raw = c.get("b5_carries")
    if raw is None:
        return []
    if not is_evidence_case(c):
        return [f"{t} I-13 b5_carries 는 증거 신선도 표지(evidence_rev) 케이스만 쓴다"]
    if not isinstance(raw, list):
        return [f"{t} I-13 b5_carries 는 목록이어야 한다"]
    e, rp = [], load_render_paths()
    for x in raw:
        if not (isinstance(x, dict) and _HEX64.fullmatch(str(x.get("from_patch_id") or ""))
                and _HEX64.fullmatch(str(x.get("to_patch_id") or "")) and x["from_patch_id"] != x["to_patch_id"]
                and _nn_int(x.get("epoch")) and x["epoch"] <= fix_epoch(c) and x.get("where") in B5_CARRY_WHERE
                and isinstance(x.get("patch_algo"), str) and x.get("verdict") == "non_render"
                and isinstance(x.get("paths"), list) and all(isinstance(p, str) for p in x["paths"])):
            e.append(f"{t} I-13 B5 이어받기 기록 모양이 틀렸다(from·to 지문 · epoch · where · verdict=non_render · paths): {x!r}"[:400])
            continue
        if rp is None:
            e.append(f"{t} I-13 B5 이어받기 기록을 다시 판정할 scripts/render_paths.py 를 못 불렀다")
            continue
        why = rp.carry_paths_problem(x["paths"])
        if why:
            e.append(f"{t} I-13 B5 이어받기 기록({x['from_patch_id'][:12]} → {x['to_patch_id'][:12]})이 판정을 못 지난다. {why}")
    return e


def _fix_ok(f):
    return (isinstance(f, dict) and isinstance(f.get("patch_algo"), str) and bool(f.get("patch_algo"))
            and bool(_HEX64.fullmatch(str(f.get("patch_id") or ""))))


def registration_fix(case, stage=None, root=ROOT):
    """(지문 dict, 거부 사유|None) — 표지 케이스의 수정 후 캡처·검증자 표에 적는 «그 증거가 본 수정 내용»(D1). 못 세면 거부한다.

    · --stage(4.5 무대 출처)를 주면 무대가 구운 그 케이스 브랜치의 끝을 잰다. 무대를 구운 뒤 브랜치가 움직였으면 지금 HEAD 가
      아니라 무대가 본 코드가 그 증거의 지문이다. 무대에 그 브랜치가 없으면 무엇을 봤는지 모르니 거부한다.
    · 아니면 이 트리의 HEAD 를 잰다. 원장 폴더 밖 추적 파일에 커밋하지 않은 변경이 있으면 거부한다 — 지문은 커밋된 수정만 센다.
    · 그 끝이 이미 base 에 머지됐으면 B5 봉인 때의 base 로 잰다(B6 에서 거는 증거).
    """
    fallback = (effective_seal(case) or {}).get("base_sha")
    if stage is not None:
        br = (case.get("branch") or "").strip()
        name = br[len("origin/"):] if br.startswith("origin/") else br
        tips = stage.get("branch_tips") or {}
        tip = (tips.get(name) or tips.get("origin/" + name)) if name else None
        if not tip:
            return None, (f"무대 {stage.get('stage_id')} 에서 이 케이스 브랜치({br or '없음'})의 끝을 못 찾았다 — 그 무대 빌드가 이 "
                          f"수정을 담았는지 모르니 수정 내용 지문을 적을 수 없다(무대에 합친 브랜치: {', '.join(sorted(tips)) or '없음'}). "
                          "이 케이스 브랜치를 넣어 무대를 다시 만들거나(`verify_stage.sh create --branches …`), 무대 없이 본 것이면 "
                          "--stage 를 뺀다")
        fx = dict(fix_fingerprint(root, tip=tip, fallback_base=fallback), source="stage")
    else:
        dirty = tracked_changes(root)
        if dirty is None:
            return None, "작업 트리 상태를 못 읽었다(git) — 이 증거가 본 수정 내용 지문을 셀 수 없다"
        if dirty:
            return None, (f"원장 폴더 밖 추적 파일에 커밋하지 않은 변경이 있다({len(dirty)}건: "
                          + ", ".join(ln.strip() for ln in dirty[:5])
                          + ") — 수정 내용 지문은 커밋된 수정만 센다. 커밋한 뒤 건다(의도하지 않은 변경이면 "
                          f"`git -C {root} diff` 로 보고 되돌린다)")
        fx = dict(fix_fingerprint(root, fallback_base=fallback), source="head")
    if not fx.get("patch_id"):
        return None, (f"수정 내용 지문을 세지 못했다(base {fx.get('base_ref')} · 끝 {str(fx.get('head') or '?')[:9]}) — 표지 케이스는 "
                      "지문 없이 수정 후 캡처·검증자 표를 받지 않는다. 수정이 이 트리의 브랜치에 커밋돼 있고 "
                      f"{fx.get('base_ref')} 가 있어야 한다(`git -C <묶음 워크트리> fetch origin` 뒤 그 트리의 qa_case.py 로 다시)")
    return fx, None


def tree_branch(root=ROOT):
    """그 트리가 서 있는 브랜치 — 못 읽으면 None, 브랜치에 서 있지 않으면(detached) "HEAD"."""
    rc, out = _git(root, "rev-parse", "--abbrev-ref", "HEAD", timeout=20)
    return out.strip() if rc == 0 and out.strip() else None


def branch_check(case, root=ROOT):
    """(기록 dict, 거부 사유|None) — 표지 케이스의 게이트·B4·B5 통과·지문 증거를 그 케이스 브랜치에 선 트리에서 불렀나(D2).

    qa-batch 는 묶음마다 `qcw "$WT"` 로 그 워크트리의 스크립트를 부른다. 셸 변수는 호출 사이에 사라져서, 다른 묶음 트리로 가도
    게이트·봉인이 전부 통과했다(D2). 케이스에 브랜치가 아직 없거나 자리표시자(dev·main)면 대조하지 않고
    그 사실을 기록에 남긴다(단건 루프 등).
    """
    want = (case.get("branch") or "").strip()
    tree = tree_branch(root)
    rec = {"case_branch": want or None, "tree_branch": tree}
    if is_placeholder_branch(want):
        rec["checked"] = False
        rec["why"] = ("케이스에 브랜치가 없다" if not want else f"케이스 브랜치가 자리표시자({want})다") + " — 트리 브랜치와 대조하지 않았다"
        return rec, None
    rec["checked"] = True
    name = want[len("origin/"):] if want.startswith("origin/") else want
    if tree == name:
        return rec, None
    where = ("브랜치를 못 읽었다(git)" if tree is None else
             "브랜치에 서 있지 않다(detached HEAD)" if tree == "HEAD" else f"{tree} 에 서 있다")
    return rec, (f"케이스 {case['id']} 는 {name} 에서 고친다 — 이 트리({root})는 {where}. 다른 묶음 워크트리의 스크립트로 불렀다"
                 "(셸 변수가 호출 사이에 사라지면 `qcw \"$WT\"` 가 엉뚱한 트리로 간다). 그 케이스 브랜치가 체크아웃된 워크트리의 "
                 f"qa_case.py 로 다시 부른다(qa-batch: `qcw \"<{name} 워크트리 절대경로>\" --file \"$LEDGER\" …`). 케이스 브랜치가 "
                 f"틀렸으면 `set-branch {case['id']} --branch <브랜치>`")


def human_covers_round(c, r):
    """사람 판단(verify-override·verify-close)이 라운드 r 뒤에 적혔나 — 그러면 «고친 뒤 다시 검증» 도 그 판단이 대신한다(I-3 과 같다).

    검증 정책 표지 케이스는 사람 판단 종료(verify-close)만 대신한다. 그 케이스의 verify-override 는 «다음 한 라운드를 받는다»
    는 뜻뿐이라 통과 조건도, 고친 뒤 다시 검증도 대신하지 않는다(b5_pass_waived 와 같다)."""
    ov = c.get("verify_override") if isinstance(c.get("verify_override"), dict) else None
    if ov and is_rule_case(c) and ov.get("kind") != HUMAN_CLOSE:
        return False
    return bool(ov and _nn_int(ov.get("rounds_done")) and ov["rounds_done"] >= r)


def b5_pass_waived(c):
    """B5 통과 조건(b5_pass_problems)을 사람 기록이 대신하나 — 표지 없는 케이스는 verify_override 가 있으면 대신한다(지금 규칙).

    검증 정책 표지 케이스는 사람 판단 종료(verify-close)만 대신한다. verify-override 는 정본대로 «다음 한 라운드를 받는다»
    뜻만 남기고, «2라운드 이상 · 마지막 라운드 HIGH 0 · 고친 뒤 기기 라운드» 는 B5 통과에 그대로 요구한다."""
    ov = c.get("verify_override")
    if not ov:
        return False
    if is_rule_case(c):
        return isinstance(ov, dict) and ov.get("kind") == HUMAN_CLOSE
    return True


def effective_seal(case):
    """지금 유효한 봉인 — 마지막 재봉인이 있으면 그것(머리·base 가 거기서 갱신된다), 없으면 B5 봉인.

    검증 정책 표지 케이스가 마무리 정리에서 고친 뒤 게이트를 다시 초록으로 만들었으면(triage_seals) 그 마지막 봉인이
    지금 유효한 봉인이다 — 그 뒤 대조는 «마무리 정리로 고친 코드» 를 기준으로 한다. 옛 케이스에는 그 칸이 없다."""
    seal = case.get("b5_seal")
    if not isinstance(seal, dict):
        return None
    ts = [r for r in case.get("triage_seals", []) or [] if isinstance(r, dict)]
    if ts:
        return ts[-1]
    rs = [r for r in case.get("reseals", []) or [] if isinstance(r, dict)]
    return rs[-1] if rs else seal


def seal_drift_warning(case, root=ROOT):
    """B5 봉인 뒤 수정 내용이 바뀌었나 — 경고 문장 또는 None. 거부로 올리지 않는다(사용자 승인 대상).

    그 트리가 케이스 브랜치에 서 있으면 HEAD 를, 아니면(오케스트레이터 트리에서 닫는다) 로컬 브랜치 끝을 본다.
    이미 base 에 머지돼 merge-base 가 끝과 같아졌으면 봉인 때의 base 로 잰다(안 그러면 늘 빈 diff 다).
    """
    seal = effective_seal(case)
    if seal is None:
        return None
    branch = case.get("branch") or ""
    rc, cur_branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD", timeout=20)
    if rc == 0 and cur_branch.strip() == branch:
        tip = git_head(root)
    else:
        rc, out = _git(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}^{{commit}}", timeout=20)
        tip = out.strip() if rc == 0 and out.strip() else None
    if not tip:
        return (f"⚠️ B5 봉인과 대조하지 못했다 — 이 트리에서 케이스 브랜치({branch or '없음'})의 끝을 못 찾았다. "
                "묶음 워크트리의 스크립트로 다시 부르면 대조한다")
    if tip == seal.get("head"):
        return None
    rc, mb = _git(root, "merge-base", tip, seal.get("base_ref") or seal_base_ref(), timeout=30)
    base = mb.strip() if rc == 0 and mb.strip() else None
    if base == tip or not base:
        base = seal.get("base_sha")
    cur = patch_id_of(root, base, tip)
    if cur and cur == seal.get("patch_id") and seal.get("patch_algo") == PATCH_ALGO:
        return None
    return (f"⚠️ B5 봉인 뒤 수정 내용이 바뀌었다(수정 내용 지문 {str(seal.get('patch_id'))[:12]} → {str(cur)[:12]} · "
            f"봉인 {str(seal.get('head'))[:9]} · 지금 {tip[:9]}). 기록만 하고 막지 않는다 — 보고서에 «검증 이후 수정 "
            "내용 변경» 을 적고, 다시 검증할지는 사람이 정한다")


def read_gate_record(root=ROOT):
    """그 트리 git 디렉터리의 게이트 기록 → (파일 이름, dict|None, 경로) — 하나도 없으면 (None, None, None)."""
    rc, gd = _git(root, "rev-parse", "--absolute-git-dir", timeout=20)
    if rc != 0 or not gd.strip():
        return None, None, None
    for name in GATE_RECORDS:
        p = os.path.join(gd.strip(), name)
        if os.path.isfile(p):
            try:
                text = open(p, encoding="utf-8", errors="replace").read()
            except OSError:
                return name, None, p
            m = _GATE_RECORD_RE.match(text.strip("\n"))
            if not m:
                return name, None, p
            return name, {"job": m.group(1), "branch": m.group(2), "sha": m.group(3) or "",
                          "scope": m.group(4) or ""}, p
    return None, None, None


def gate_binding(root=ROOT, head=None, log_body=None):
    """(bind dict | None, 문제 목록). bind = 지금 HEAD 의 full 게이트 기록 — gate_batch.py run 이 qa-batch-gate-job 을
    남긴다. remote_ci.sh 의 세 칸 rcm-last-job(범위 모름)은 게이트 로그의 통과 줄이 같은 sha·scope=full 일 때만 친다."""
    head = head or git_head(root)
    name, rec, path = read_gate_record(root)
    if name is None:
        return None, [f"이 트리의 git 디렉터리에 게이트 기록({' · '.join(GATE_RECORDS)})이 없다 — 게이트는 "
                      "`qab gate_batch.py run --worktree <이 트리>` 로 낸다(그 run 이 qa-batch-gate-job 을 남긴다)"]
    if rec is None:
        return None, [f"게이트 기록의 형식이 틀렸다({path})"]
    probs = []
    if not rec["sha"]:
        probs.append(f"기록된 잡 #{rec['job']} 에 sha 가 없다 — 어느 커밋의 게이트인지 모른다")
    elif not head or not head.startswith(rec["sha"]):
        probs.append(f"기록된 잡 #{rec['job']}({name}) 은 {rec['sha'][:9]} 의 게이트다 — 지금 HEAD 는 {(head or '?')[:9]}"
                     "(그 뒤 커밋이 생겼다. 그 HEAD 로 게이트를 다시 낸다)")
    source = name
    if rec["scope"] != "full":
        hits = _REMOTE_FULL_RE.findall(log_body or "") if name == "rcm-last-job" and not rec["scope"] else []
        last = hits[-1] if hits else None
        if last and last[1] == "full" and rec["sha"] and head and head.startswith(last[0]) and rec["sha"].startswith(last[0]):
            source = "rcm-last-job+log"          # 범위는 기록이 아니라 같은 sha 의 통과 줄이 말한다
        else:
            probs.append(f"기록된 잡 #{rec['job']}({name}) 의 범위가 {rec['scope'] or '비어 있다'} — full 게이트만 증거가 된다"
                         "(rcm-last-job 은 범위를 안 적는다 — 로그의 «게이트 통과 (… @ <sha> · scope=full)» 줄이 같은 sha 를 "
                         "말하거나, `qab gate_batch.py run` 이 남긴 qa-batch-gate-job 이어야 한다)")
    if probs:
        return None, probs
    return {"job": rec["job"], "sha": rec["sha"], "scope": "full", "source": source, "branch": rec["branch"]}, []


def tracked_changes(root=ROOT):
    """원장 폴더 밖 추적 파일의 커밋하지 않은 변경 — 게이트(푸시된 커밋)가 본 코드와 봉인할 코드가 다른 자리."""
    ex = [f":(exclude){p}" for p in LEDGER_PATHS]
    rc, out = _git(root, "status", "--porcelain", "--untracked-files=no", "--", ".", *ex)
    if rc != 0:
        return None
    return [ln for ln in out.splitlines() if ln.strip()]


def _mtime_utc(path):
    try:
        t = os.path.getmtime(path)
    except OSError:
        return None
    return _dt.datetime.fromtimestamp(t, tz=_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _provenance(case, path=None):
    """표지 케이스 증거에 자동으로 붙이는 출처 칸 — 회차·촬영 시각(파일 mtime)·회차 id·그 트리 HEAD."""
    out = {"epoch": fix_epoch(case)}
    if path:
        cap = _mtime_utc(path)
        if cap:
            out["captured_at"] = cap
    rid = (os.environ.get("QA_BATCH_RUN_ID") or "").strip()
    if rid:
        out["run_id"] = rid
    head = git_head(ROOT)
    if head:
        out["head_sha"] = head
    return out


def read_stage_manifest(path):
    """4.5 통합 무대 매니페스트 → dict. path 는 무대 워크트리(그 git 디렉터리의 qa-batch-stage.json) 또는 파일."""
    p = path
    if os.path.isdir(p):
        rc, gd = _git(p, "rev-parse", "--absolute-git-dir", timeout=20)
        if rc != 0 or not gd.strip():
            die(f"--stage {path}: git 워크트리가 아니다 — verify_stage.sh create 가 낸 무대 경로를 준다")
        p = os.path.join(gd.strip(), STAGE_MANIFEST)
    try:
        raw = open(p, "rb").read()
        m = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        die(f"--stage 매니페스트를 못 읽었다({p}: {exc}) — `qabsh verify_stage.sh create …` 가 무대 git 디렉터리에 "
            f"{STAGE_MANIFEST} 를 남긴다(이 판 이전에 만든 무대면 없다)")
    hexsha = re.compile(r"[0-9a-f]{40}")
    tips = m.get("branch_tips")
    if not (isinstance(m, dict) and m.get("schema_version") == 1 and isinstance(m.get("stage_id"), str)
            and hexsha.fullmatch(str(m.get("stage_head") or "")) and hexsha.fullmatch(str(m.get("base_sha") or ""))
            and isinstance(tips, dict) and tips and all(isinstance(k, str) and hexsha.fullmatch(str(v or ""))
                                                        for k, v in tips.items())
            and isinstance(m.get("created_at"), str)):
        die(f"--stage 매니페스트 모양이 틀렸다({p}) — schema_version 1 · stage_id · stage_head · base_sha · "
            "branch_tips{브랜치: sha} · created_at 이 있어야 한다")
    return {"stage_id": m["stage_id"], "stage_head": m["stage_head"], "base_sha": m["base_sha"],
            "base_ref": m.get("base_ref"), "branch_tips": dict(tips), "created_at": m["created_at"],
            "manifest_sha256": hashlib.sha256(raw).hexdigest()}


def blank_case(case_id, title, feature, branch, raw, kind=DEFAULT_CASE_KIND):
    return {
        "id": case_id, "title": title, "feature": feature, "branch": branch,
        # ⚠️ 새 케이스엔 **적어 둔다**(읽는 사람이 기본값을 추측하지 않게). 안 적힌 옛 케이스를
        #    `defect` 로 읽는 길(case_kind)은 그대로 살아 있다 — 둘은 서로를 대체하지 않는다.
        "kind": kind,
        # 측정 필드 요건을 받는 케이스라는 표지(METRICS_REV 주석). 책임 층은 B3 가, 닫힌 시각은 close 가 채운다.
        "metrics_rev": METRICS_REV, "cause_layer": None, "closed_at": None,
        "status": "active", "resolution": None, "closed_as": None,
        "reported": {"at": now(), "raw": raw},
        "phases": {p: {"state": "unknown", "at": None, "note": ""} for p in PHASES},
        "expected": {"source": None, "ref": None, "text": None},
        "repro": {"confirmed": False, "attempts": 0, "successes": 0, "recipe": None, "flaky": None},
        # open_medium·open_low = **마지막 라운드에 아직 서 있던** MEDIUM·LOW 개수(라운드마다 덮어쓴다 —
        # 고쳐졌으면 다음 라운드에 안 나온다). deferred = 그 개수가 가리키는 «무엇이» 남았나 한 줄씩.
        # history = 라운드마다 한 줄(덮어쓰지 않는다) — 라운드별 HIGH·검증자 수·방식·발견 주체.
        "verify": {"rounds": 0, "clean_streak": 0, "open_medium": 0, "open_low": 0, "deferred": [],
                   "history": []},
        "gate": "UNKNOWN", "source_digest": None, "parked_reason": None,
        "sim": {"udid": None, "device": None},
        "scenarios": {"path": None, "count": 0, "authored_at": None},
        "evidence": [], "blocks": [], "cycles": [],
        "artifacts": {"docs": f"docs/project-guide/qa-cases/{case_id}",
                      "handoff": f"docs/designs/handoff/qa-cases/{case_id}"},
    }


# ---------------------------------------------------------------- pure helpers
def ev(case, kind):
    return [e for e in case["evidence"] if e["kind"] == kind]


def open_blocks(case):
    return [b for b in case["blocks"] if not b.get("resolved_at")]


def resolved_blocks(case):
    return [b for b in case["blocks"] if b.get("resolved_at")]


def phase(case, p):
    return case["phases"][p]["state"]


def latest_round_verifiers(case):
    r = case["verify"]["rounds"]
    return [e for e in ev(case, "verifier") if e.get("round") == r]


def is_no_fix(case):
    return case.get("resolution") in NO_FIX_RESOLUTIONS


# ---------------------------------------------------------------- 케이스 종류 (pure)
def case_kind(case):
    """이 케이스의 «종류». **키가 없으면 `defect`** — 옛 원장 전체가 그 뜻이다(마이그레이션 0).

    ⚠️ 알 수 없는 값은 `defect` 로 접지 않고 **그대로** 돌려준다. 접으면 오타가 가장 엄한 쪽으로
      조용히 숨어 `validate` 가 못 잡는다. 대신 아래 판정들이 전부 「완화 목록에 있나」로 묻기
      때문에, 모르는 값은 자동으로 **가장 엄한 취급**을 받는다(fail-closed).
    """
    k = case.get("kind")
    return DEFAULT_CASE_KIND if k is None else k


def is_relaxed_kind(case):
    """B2 요구가 «다르게» 받아지는 종류인가 — 「정상」이 앱 화면이 아닌 것들."""
    return case_kind(case) in RELAXED_KINDS


def required_repro_successes(case):
    """B2 통과에 요구되는 재현 **성공 횟수**.

    2 = 결함(1회는 우연·타이밍일 수 있다).
    1 = ① 고치지 않는 결말(예전부터 있던 축) 또는 ② `change`·`asset`.
        ②의 사유는 ①과 다르다 — 「두 번 해 보면 두 번 다 나온다」가 성립할 **현상 자체가 없다.**
        지금 화면은 늘 그 모양이고, 달라야 한다고 말하는 것은 시안이다.
    """
    if is_no_fix(case) or is_relaxed_kind(case):
        return 1
    return REQUIRED_REPRO_SUCCESSES


def needs_control_capture(case):
    """대조군(정상)을 **요구하나.**

    ⚠️ `change`·`asset` 은 면제가 아니라 **형태가 바뀐다**(시안 렌더·납품 파일). 여기서 같이
      면제해 버리면 「무엇과 비교해 이게 틀렸다고 하나」가 통째로 사라진다 — 그건 완화가 아니라
      검사를 끈 것이다. 면제는 예나 지금이나 «고치지 않는 결말» 하나뿐이다.
    """
    return not is_no_fix(case)


def evidence_must_be_image(case, kind):
    """그 증거가 «실제 이미지» 여야 하나.

    예외는 **대조군 하나뿐**이고, 그것도 `change`·`asset` 에서만이다 — 그 «정상» 은 앱 화면이
    아니라 디자이너가 준 시안 렌더이거나 납품 파일(`.riv`·`.svg`)이라 PNG 가 아닐 수 있다.
    일러스트 riv 교체 같은 신고가 정확히 여기서 탈락한다(riv→png 렌더 도구도 없다).

    ⚠️ `capture`(지금 화면)·`after_capture`·`annotated` 는 종류와 무관하게 **실제 캡처**여야
      한다. 「지금 이렇다」와 「고치고 나니 이렇다」는 어떤 종류의 케이스에서도 화면으로 본다.
    """
    if kind != "control_capture":
        return True
    return not is_relaxed_kind(case)


def open_medium_low(case):
    """마지막 라운드 기준으로 아직 서 있는 (MEDIUM, LOW) 개수. 옛 원장(키 없음)은 0 으로 읽는다."""
    v = case.get("verify", {})
    return int(v.get("open_medium") or 0), int(v.get("open_low") or 0)


def deferred_of_round(case, rnd):
    """그 라운드에 «무엇이 남았나» 로 적어 둔 것들. 라운드가 다르면 안 센다 —
    옛 라운드의 메모를 그대로 두고 새 라운드를 클린으로 적는 길을 막는다.

    Codex 가 숨은 HIGH 라고 짚어 HIGH 로 옮긴 기록(`promoted`, `set-verify --amend --promote`)은 더 이상
    «남은 것» 이 아니라 뺀다. 기록 자체는 지우지 않는다 — 무엇을 왜 올렸는지가 감사 기록이다.
    """
    return [d for d in case.get("verify", {}).get("deferred", [])
            if d.get("round") == rnd and not d.get("promoted")]


# ---------------------------------------------------------------- 남은 MEDIUM·LOW 의 누적 (pure)
# 왜. I-11 은 B6 에서 **마지막 라운드** 개수와 그 라운드 기록만 맞춘다. 그래서 라운드 1 에 MEDIUM 2 를 적고
#   라운드 2 에 0 을 적으면 그 둘이 해소 기록 없이 사라져도 통과했다. 표지
#   (findings_rev) 케이스부터는 라운드마다 «그 라운드에 서 있던 기록» 과 개수가 같아야 한다:
#     standing(r, s) = 발견 라운드 ≤ r 이고, 아직 열려 있거나 해소 라운드 > r 인 심각도 s 기록 수
#   해소는 `resolve-finding` 이 근거와 함께 남기고 **다음 라운드부터** 반영된다. 같은 지적을 다시 보면 기록을
#   새로 만들지 않고 `--seen DEF<n>` 으로 마지막 본 라운드만 갱신한다.
# ⚠️ 표지가 없는 옛 케이스는 옛 I-11 그대로다(소급 없음). 기록의 `status` 가 없으면 open 으로 읽고, 옛
#    `promoted` 키는 status=promoted 로 읽는다.
FINDING_STATUSES = ("open", "escalated", "fixed", "withdrawn", "promoted")
RESOLVE_KINDS = ("escalated", "fixed", "withdrawn")
MIN_RESOLVE_WHY = MIN_FINDING_NOTE
MIN_WITHDRAW_WHY = 20           # 철회는 «검사를 끄는» 쪽이라 사유를 길게 받는다


def is_findings_case(case):
    return case.get("findings_rev") is not None


def finding_status(d):
    s = d.get("status")
    if s is not None:
        return s
    return "promoted" if d.get("promoted") else "open"


def finding_resolved_round(d):
    """그 지적이 «남은 것» 에서 빠지는 첫 라운드. 열려 있으면 None. HIGH 로 옮긴 것은 옮긴 그 라운드부터 빠진다."""
    st = finding_status(d)
    if st == "open":
        return None
    if st == "promoted" and isinstance(d.get("promoted"), dict):
        r = d["promoted"].get("round")
        return r if isinstance(r, int) and not isinstance(r, bool) else d.get("round")
    r = (d.get("resolved") or {}).get("round") if isinstance(d.get("resolved"), dict) else None
    return r if isinstance(r, int) and not isinstance(r, bool) else None


def standing_findings(case, rnd, severity=None):
    """라운드 rnd 에 서 있던 기록 — 그 라운드 이하에서 발견됐고 그 라운드까지 해소되지 않은 것."""
    out = []
    for d in case.get("verify", {}).get("deferred", []) or []:
        r = d.get("round")
        if not isinstance(r, int) or isinstance(r, bool) or r > rnd:
            continue
        if severity is not None and d.get("severity") != severity:
            continue
        rr = finding_resolved_round(d)
        if rr is not None and rr <= rnd:
            continue
        out.append(d)
    return out


def _finding_list(ds):
    return ", ".join(f"{d.get('id')} «{(d.get('note') or '')[:24]}»" for d in ds) or "없음"


# ---------------------------------------------------------------- 측정 필드 (pure)
def is_metrics_case(case):
    """측정 필드 요건을 받는 케이스인가 — `new` 가 붙인 표지가 있을 때만(METRICS_REV 주석).

    ⚠️ 값이 이상해도(문자열·0) **참으로** 읽는다. 표지를 지우는 대신 망가뜨려 요건을 피하는 길을
      막고, 이상한 값 자체는 validate 가 따로 짚는다.
    """
    return case.get("metrics_rev") is not None


def verify_history(case):
    """라운드 이력 — 옛 케이스(키 없음)는 빈 목록으로 읽는다."""
    h = case.get("verify", {}).get("history")
    return h if isinstance(h, list) else []


def history_of_round(case, rnd):
    """그 라운드의 이력 한 줄. 이 변경 전에 적은 라운드면 None — «모른다» 이지 «아니다» 가 아니다."""
    for h in verify_history(case):
        if isinstance(h, dict) and h.get("round") == rnd:
            return h
    return None


def b5_history(c):
    """B5 라운드의 이력만(b5=true), 라운드 순."""
    return [h for h in verify_history(c) if isinstance(h, dict) and h.get("b5") is True]


def _device_needed_after(c):
    """기기 라운드가 «이 라운드 뒤에» 있어야 한다는 기준 라운드 — 마지막 HIGH 라운드(없거나 꺼져 있으면 0)."""
    highs = [h.get("round", 0) for h in b5_history(c) if h.get("high")]
    return highs[-1] if (highs and REQUIRE_DEVICE_AFTER_FIX) else 0


def b5_pass_problems(c):
    """새 케이스의 B5 통과 조건 가운데 못 채운 것(빈 목록 = 채웠다) — 순수. MIN_B5_ROUNDS 주석."""
    hs = b5_history(c)
    out = []
    if len(hs) < MIN_B5_ROUNDS and one_round_close_problems(c):
        tail = ""
        if len(hs) == 1 and any(v.get("lane") for v in panel_votes(c, hs[0].get("round"))):
            tail = " · 1라운드 종료 조건 미달: " + "; ".join(one_round_close_problems(c))
        out.append(f"B5 라운드가 {len(hs)}개다(≥{MIN_B5_ROUNDS}{tail})")
    last = history_of_round(c, c["verify"]["rounds"])
    if not (isinstance(last, dict) and last.get("b5") is True and last.get("high") == 0):
        out.append("마지막 라운드가 HIGH 0 인 B5 라운드가 아니다")
    after = _device_needed_after(c)
    if not any(h.get("mode") == "device" for h in hs if h.get("round", 0) > after):
        out.append(f"라운드 {after} 의 HIGH 뒤에 기기 검증 라운드가 없다" if after
                   else "기기 검증 라운드가 없다")
    return out


def one_round_close_problems(c):
    """B5 를 첫 라운드로 마치지 못하는 이유(빈 목록 = 1라운드로 마친다): 순수. ONE_ROUND_MED_MAX 주석.

    표지 케이스이고 · B5 라운드가 하나이고 그것이 마지막 라운드이고 · 실빌드 기기 라운드이고 · HIGH 0 · MEDIUM ONE_ROUND_MED_MAX
    건 이하이고 · 그 라운드 표에 기기 판정 짝과 정독 짝이 있고 짝마다 Sonnet·Opus 표가 하나 이상씩이고 · 모든 표가 모델·갈래를
    적었고 · 핵심 판정이 만장일치 yes 일 때만 빈 목록이다. 검증자가 한 명뿐이면 짝이 안 차서 마치지 않는다."""
    if not is_rule_case(c):
        return ["검증 정책 표지 케이스가 아니다"]
    hs = b5_history(c)
    if len(hs) != 1:
        return [f"B5 라운드가 {len(hs)}개다(1라운드 종료는 B5 라운드가 하나일 때만)"]
    h, out = hs[0], []
    if h.get("round") != c["verify"]["rounds"]:
        out.append("마지막 라운드가 그 B5 라운드가 아니다")
    if h.get("mode") != "device":
        out.append("첫 B5 라운드가 실빌드 기기 라운드가 아니다")
    if h.get("high") != 0:
        out.append(f"HIGH 가 {h.get('high')}건이다(0 이어야 한다)")
    med = h.get("medium")
    if not _nn_int(med) or med > ONE_ROUND_MED_MAX:
        out.append(f"MEDIUM 이 {med}건이다({ONE_ROUND_MED_MAX}건 이하여야 한다)")
    rnd = h.get("round")
    votes = panel_votes(c, rnd)
    roles = [(v.get("lane"), verifier_role(c, v)) for v in votes]
    if any(lane not in VERIFIER_LANES or role is None for lane, role in roles):
        out.append("모델·갈래(--model·--lane)를 적지 않은 표가 있다")
    for lane in VERIFIER_LANES:
        got = {role for branch, role in roles if branch == lane}
        miss = [m for m in CLAUDE_VERIFIER_MODELS if m not in got]
        if miss:
            out.append(f"{LANE_NAME[lane]} 짝에 {'·'.join(miss)} 검증자 표가 없다")
    if any(v.get("core") != "yes" for v in votes):
        out.append("핵심 판정이 만장일치 yes 가 아니다")
    return out


def reround_panel_problems(c, rnd):
    """재라운드 짝 조건 가운데 못 채운 것(빈 목록 = 채움): 순수. REROUND_RULE 주석.

    표지 케이스이고 · rnd 가 B5 의 두 번째 이후 라운드이고 · 바로 앞 B5 라운드에 HIGH 가 있었을 때만 본다. 그때 표마다 모델·갈래가
    있고 · 기기 판정 표가 reround_device_min 명 이상이고 그중 Sonnet 이 있고 · 정독 표에 Opus 가 있어야 한다."""
    if not (is_rule_case(c) and c.get("reround_rule") == REROUND_RULE):
        return []
    hs = b5_history(c)
    rounds = [h.get("round") for h in hs]
    if rnd not in rounds or rounds.index(rnd) == 0:
        return []
    prev = hs[rounds.index(rnd) - 1]
    if not (_nn_int(prev.get("high")) and prev["high"] > 0):
        return []
    votes = panel_votes(c, rnd)
    out = []
    roles = [(v.get("lane"), verifier_role(c, v)) for v in votes]
    if any(lane not in VERIFIER_LANES or role is None for lane, role in roles):
        out.append(f"재라운드 {rnd} 에 모델·갈래(--model·--lane)를 적지 않은 표가 있다")
    need = c.get("reround_device_min", REROUND_DEVICE_MIN)
    if not _nn_int(need) or need < REROUND_DEVICE_MIN:
        # 손편집으로 문자열·0 이 들어가면 비교가 깨지거나 기기 판정 없이 통과한다 — 재발 기준(2명)으로 읽고 알린다
        out.append(f"reround_device_min 값이 {need!r} 이다({REROUND_DEVICE_MIN} 이상의 정수여야 한다) — 기기 판정 {REROUND_DEVICE_RECUR}명으로 본다")
        need = REROUND_DEVICE_RECUR
    dev = [role for lane, role in roles if lane == "device"]
    if len(dev) < need:
        why = " — 같은 증상이 다시 들어온 기능이라 기기 판정 2명으로 되돌렸다" if need > REROUND_DEVICE_MIN else ""
        out.append(f"재라운드 {rnd} 의 기기 판정 표가 {len(dev)}명이다(≥{need}){why}")
    if "sonnet" not in dev:
        out.append(f"재라운드 {rnd} 의 기기 판정 표에 sonnet 이 없다")
    if need >= REROUND_DEVICE_RECUR and "opus" not in dev:
        out.append(f"재라운드 {rnd} 는 재발 기능이라 기기 판정에 opus 도 있어야 한다(Sonnet·Opus 짝)")
    if ("read", "opus") not in roles:
        out.append(f"재라운드 {rnd} 에 수정 diff 를 읽는 opus 정독 표가 없다")
    return out


def b5_closed_one_round(c):
    """B5 를 통과했고 그것이 1라운드 종료였나."""
    return phase(c, "B5") == "pass" and not one_round_close_problems(c)


def triage_rule_of(c):
    """add-triage 가 이 케이스의 항목에 적을 판정 기준: 1라운드 종료면 TRIAGE_ONE_ROUND_RULE, 아니면 TRIAGE_FIX_RULE."""
    return TRIAGE_ONE_ROUND_RULE if b5_closed_one_round(c) else TRIAGE_FIX_RULE


def is_codex_vote(e):
    """Codex 가 낸 표인가 — verifier_id 가 codex 로 시작한다(대소문자 무관).

    새 케이스에서는 정족수와 만장일치에서 뺀다(Codex 는 정족수로 세지 않는다).
    표 자체는 원장에 그대로 남는다. 옛 케이스는 예전처럼 센다.
    """
    return str(e.get("verifier_id") or "").strip().lower().startswith("codex")


def verification_override_errors(c):
    """잘못된 승인 기록은 단계에 관계없이 거부한다. 옛 기록은 인원 면제가 아니다."""
    if "verify_override" not in c:
        return []
    ov = c["verify_override"]
    if not isinstance(ov, dict):
        return ["verify_override 는 객체여야 한다"]
    out = []
    for key in ("who", "why"):
        if not isinstance(ov.get(key), str) or not ov[key].strip():
            out.append(f"verify_override 에 {key} 답 원문/사유가 없다")
    if "min_verifiers" in ov and (type(ov["min_verifiers"]) is not int
                                  or not 1 <= ov["min_verifiers"] <= MAX_VERIFIERS):
        out.append(f"verify_override.min_verifiers 는 정수 1..{MAX_VERIFIERS} 이어야 한다(bool 금지)")
    if "allow_codex" in ov and type(ov["allow_codex"]) is not bool:
        out.append("verify_override.allow_codex 는 bool 이어야 한다")
    return out


def has_verifier_policy_override(c):
    ov = c.get("verify_override")
    return isinstance(ov, dict) and any(key in ov for key in ("min_verifiers", "allow_codex"))


def verification_policy_errors(c):
    """승인은 완료 라운드 뒤에서만 시작하며 수렴 예외와 독립이다."""
    if "verify_policy" not in c:
        return []
    p = c["verify_policy"]
    if not isinstance(p, dict):
        return ["verify_policy 는 객체여야 한다"]
    out = []
    # 상한은 기본 인원(REQUIRED_VERIFIERS)이 아니라 MAX_VERIFIERS 다 — 기본보다 엄한 승인(3명)도 받아야 한다.
    if type(p.get("minimum")) is not int or not 1 <= p["minimum"] <= MAX_VERIFIERS:
        out.append(f"verify_policy.minimum 은 정수 1..{MAX_VERIFIERS} 이어야 한다(bool 금지)")
    if type(p.get("allow_codex")) is not bool:
        out.append("verify_policy.allow_codex 는 bool 이어야 한다")
    if not isinstance(p.get("approval"), str) or not p["approval"].strip():
        out.append("verify_policy.approval 에 사용자 답 원문이 없다")
    if not _is_ts(p.get("approved_at")):
        out.append("verify_policy.approved_at 에 승인 시각이 없다")
    start, done = p.get("from_round"), p.get("rounds_done")
    if (type(start) is not int or type(done) is not int or done < 0
            or start != done + 1 or done > c["verify"]["rounds"]):
        out.append("verify_policy.from_round 는 승인 당시 완료 라운드(rounds_done) + 1 이어야 한다")
    return out


def verifier_policy(c, rnd=None):
    """라운드별 인원·표 자격의 단일 출처. 정책은 수렴 조건을 면제하지 않는다."""
    rnd = c["verify"]["rounds"] if rnd is None else rnd
    p = c.get("verify_policy")
    if p is not None and not verification_policy_errors(c) and rnd >= p["from_round"]:
        return p["minimum"], p["allow_codex"]
    # 기존 원장의 명시 override 는 호환을 유지한다. 새 승인은 verify-policy 로 기록한다.
    ov = c.get("verify_override") or {}
    if verification_override_errors(c):
        ov = {}
    if is_rule_case(c):
        # 검증 정책 표지 케이스는 정본 절이 정한 2명을 기본으로 한다(REQUIRED_VERIFIERS 가 바뀌어도 따로 간다).
        return ov.get("min_verifiers", RULE_VERIFIERS), ov.get("allow_codex", False)
    return ov.get("min_verifiers", REQUIRED_VERIFIERS), ov.get("allow_codex", not is_metrics_case(c))


def verifier_policy_text(c, rnd=None):
    minimum, codex = verifier_policy(c, rnd)
    return f"격리 검증자 증거 {minimum}명 이상" + ("(Codex 표 포함)" if codex else "(Codex 표는 세지 않는다)")


def codex_panel_allowed(c, rnd):
    """정식 승인 범위에 든 B5 라운드인지 확인한다. 기존 override 의 정족수 처리는 그대로 둔다."""
    p = c.get("verify_policy")
    if (p is None or verification_policy_errors(c) or not p["allow_codex"]
            or type(rnd) is not int or rnd < p["from_round"]):
        return False
    if rnd == c["verify"]["rounds"] + 1:
        return next_round_is_b5(c)
    return (history_of_round(c, rnd) or {}).get("b5") is True


def verifier_model_problem(c, vote, *, registering=False):
    model = vote.get("model")
    ident = vote.get("verifier_id")
    rnd = vote.get("round")
    codex = is_codex_vote(vote)
    if "model" in vote and model not in VERIFIER_MODELS:
        return f"verifier 증거의 model 불명: {model!r}"
    if model in CODEX_VERIFIER_ROLES:
        if not isinstance(ident, str) or not CODEX_VERIFIER_ID.fullmatch(ident):
            return "Codex 모델을 기록하려면 실제 검증자의 codex- 접두 ID가 필요하다"
        if not codex_panel_allowed(c, rnd):
            return "Codex 모델 표는 verify-policy --allow-codex 로 승인된 B5 라운드에만 기록한다"
        if registering and rnd != c["verify"]["rounds"] + 1:
            return "Codex 모델 표는 아직 완료하지 않은 다음 B5 라운드에 기록한다"
    elif codex and model in CLAUDE_VERIFIER_MODELS:
        return "codex 검증자 ID에 sonnet·opus 모델을 기록할 수 없다"
    elif codex and codex_panel_allowed(c, rnd) and rnd == c["verify"]["rounds"] + 1:
        return "승인된 B5의 새 Codex 표에는 --model gpt-6.2-sol 또는 gpt-6.3-astra가 필요하다"
    return None


def verifier_role(c, vote):
    """실제 모델 기록의 역할만 판정한다. 모델을 적지 않은 기존 표에는 역할을 부여하지 않는다."""
    if verifier_model_problem(c, vote):
        return None
    model = vote.get("model")
    return CODEX_VERIFIER_ROLES.get(model, model)


def panel_votes(c, rnd):
    """승인된 라운드 정책에 따른 실제 표. 빈 신원은 정족수에 포함하지 않는다."""
    _, allow_codex = verifier_policy(c, rnd)
    return [e for e in ev(c, "verifier") if e.get("round") == rnd
            and isinstance(e.get("verifier_id"), str) and e["verifier_id"].strip()
            and (allow_codex or not is_codex_vote(e))]


def last_round_split(c):
    """마지막 라운드 표가 만장일치 yes 가 아니면 그 판정 목록, 맞으면 None(표가 없어도 None).

    이 상태는 표를 더 걸어도 안 풀린다 — 이미 걸린 no·unsure 는 그대로 남는다. 다음 라운드를 돌거나
    (상한 전) 사람에게 넘긴다(상한).
    """
    votes = panel_votes(c, c["verify"]["rounds"])
    if votes and not all(e.get("core") == "yes" for e in votes):
        return [e.get("core") for e in votes]
    return None


def b5_verifier_problems(c):
    """새 케이스의 검증자 조건 가운데 못 채운 것 — B5 라운드마다 케이스 정책의 인원·표 자격,
    마지막 라운드는 그 표가 만장일치 yes. 라운드 1 «기기 검증자 정족수» 결정을 마지막 라운드만이 아니라
    모든 B5 라운드에 건다(라운드 1 이 1명이어도 통과했다). 정족수는 REQUIRED_VERIFIERS 다.

    ⚠️ B5 라운드가 **하나도 없으면** 그것부터 못 채운 것이다. 라운드마다 세는 검사는 라운드가 없으면
       셀 것이 없어 조용히 통과한다 — 사람 예외(`verify-override`)가 통과 조건을 건너뛰게 하자 검증 0라운드로
       B5 를 넘어 닫히기까지 했다. 사람 예외가 있어도 실제 표가 있는 B5 라운드
       하나는 있어야 한다. 명시 정책이 없는 옛 override 는 기본 인원을 면제하지 않는다.
    """
    out = []
    hs = b5_history(c)
    minimum, _ = verifier_policy(c)
    if not hs:
        out.append(f"B5 라운드가 하나도 없다 — 격리 검증자 {minimum}명이 돈 B5 라운드 없이는 "
                   "사람 예외가 있어도 통과하지 않는다")
    for h in hs:
        r = h.get("round")
        minimum, _ = verifier_policy(c, r)
        n = len({e.get("verifier_id") for e in panel_votes(c, r)})
        if n < minimum:
            out.append(f"B5 라운드 {r} 의 격리 검증자 증거가 {n}명이다(≥{minimum}; {verifier_policy_text(c, r)})")
    for h in hs:
        out += reround_panel_problems(c, h.get("round"))
    split = last_round_split(c)
    if split:
        out.append(f"마지막 라운드 핵심 판정이 만장일치가 아니다: {split}")
    return out


def verifier_blockers(c):
    """사람 판단 종료로도 못 넘기는 검증자 조건 가운데 못 채운 것 — 새 케이스는 b5_verifier_problems,
    옛 케이스는 I-3 이 옛 판대로 보는 두 가지(마지막 라운드 서로 다른 검증자 REQUIRED_VERIFIERS 명 · 핵심 판정
    만장일치). 옛 케이스도 인원은 같은 상수를 따른다 — 3명으로 적힌 옛 라운드는 그대로 지난다."""
    if is_metrics_case(c):
        return b5_verifier_problems(c)
    lr = panel_votes(c, c["verify"]["rounds"])
    minimum, _ = verifier_policy(c)
    out = []
    if len({e.get("verifier_id") for e in lr}) < minimum:
        out.append(f"마지막 라운드 서로 다른 검증자가 {len({e.get('verifier_id') for e in lr})}명이다"
                   f"(≥{minimum})")
    if lr and not all(e.get("core") == "yes" for e in lr):
        out.append(f"마지막 라운드 핵심 판정이 만장일치가 아니다: {[e.get('core') for e in lr]}")
    return out


def next_b5_mode(c):
    """새 케이스의 다음 B5 라운드를 어떤 방식으로 돌려야 하나 — "device" 또는 "code_capture"(정독도 된다)."""
    hs = b5_history(c)
    after = _device_needed_after(c)
    if not hs or not any(h.get("mode") == "device" for h in hs if h.get("round", 0) > after):
        return "device"            # 라운드 1 이거나, 고친 뒤 아직 기기로 확인하지 않았다
    return "code_capture"


def next_round_is_b5(c):
    """다음에 적을 라운드가 B5 라운드인가 — apply_verify_round 의 in_b5 와 같은 판정."""
    return phase(c, "B4") == "pass" or escalation_rounds(c) > 0 or bool(c["phases"]["B5"]["at"])


def new_round_guard(c, mode):
    """새 케이스에 다음 라운드를 적어도 되나 — 안 되면 사유(순수). 옛 케이스는 늘 None.

    ① 상한(MAX_VERIFY_ROUNDS)에 닿은 뒤에는 4라운드째를 적지 않는다. `verify-override`(더 돌리기로 한 사람
       예외)를 거친 뒤(그 기록 뒤로 새 라운드가 없을 때)만 예외다. 사람 판단 종료(`verify-close`)는 «여기서
       닫는다» 는 결정이라 예외가 아니다 — 닫은 뒤 4라운드째를 받으면 «4라운드 이상 돌리지 마라» 가 샌다.
       ② B5 첫 라운드는 실빌드 기기 검증이다(인원은 verifier_policy).
    """
    if not is_metrics_case(c) or not next_round_is_b5(c):
        return None
    if is_rule_case(c):
        return rule_round_guard(c, mode)
    esc = escalation_rounds(c)
    ov = c.get("verify_override") or {}
    if esc >= MAX_VERIFY_ROUNDS and ov.get("kind") == HUMAN_CLOSE:
        return (f"B5 를 사람 판단으로 닫았다(상한 {MAX_VERIFY_ROUNDS}) — 닫은 뒤에도 4라운드째는 적지 않는다. "
                "그래도 더 돌리기로 했으면 `verify-override --who … --why …` 를 먼저 적는다")
    if esc >= MAX_VERIFY_ROUNDS and not override_clears_escalation(c):
        return (f"B5 가 이미 {esc}라운드다 — 상한({MAX_VERIFY_ROUNDS})이라 다음 라운드를 적지 않는다. 사람에게 묻고 "
                "`verify-close`(사람 판단 종료)나 `park` 로 가고, 더 돌리기로 했으면 `verify-override` 를 먼저 적는다")
    if not b5_history(c) and mode != "device":
        return (f"새 케이스의 B5 첫 라운드는 실빌드 기기 검증이다"
                f"({verifier_policy_text(c, c['verify']['rounds'] + 1)}) — --mode device")
    return None


# ---------------------------------------------------------------- 검증 정책 표지 — 라운드·종료·마무리 정리 (pure)
def is_rule_case(case):
    """검증 정책 표지 케이스인가 — `new` 가 붙인 표지가 있을 때만(VERIFY_RULE 주석).

    ⚠️ 값이 이상해도 참으로 읽는다(is_metrics_case 와 같다). 표지를 망가뜨려 새 규칙을 피하는 길을 막고, 이상한 값은
      validate(I-14)가 따로 짚는다.
    """
    return case.get("verify_rule") is not None


def b5_round_entry(c, k):
    """k 번째 B5 라운드의 이력 한 줄(없으면 None)."""
    hs = b5_history(c)
    return hs[k - 1] if 1 <= k <= len(hs) else None


def b5_round_failed(c, k):
    """k 번째 B5 라운드가 결함을 냈나 — HIGH 가 있거나, 그 라운드 표 가운데 하나라도 핵심 판정이 yes 가 아니다.

    정본 절 1 «두 명 가운데 한 명만 결함이라고 해도 결함으로 본다(동수=결함)». 표지 케이스는 그런 라운드를 HIGH 0 으로
    적지 못하게 set-verify 와 validate(I-14)가 막으므로 둘째 조건은 손으로 고친 원장을 위한 것이다.
    """
    h = b5_round_entry(c, k)
    if h is None:
        return False
    if h.get("high"):
        return True
    return any(e.get("core") != "yes" for e in panel_votes(c, h.get("round")))


def rule_failed_rounds(c):
    """B5 RULE_ANALYSIS_ROUND 라운드부터 결함(HIGH 또는 yes 아닌 표)을 낸 B5 라운드 번호들."""
    return [k for k in range(RULE_ANALYSIS_ROUND, len(b5_history(c)) + 1) if b5_round_failed(c, k)]


def rule_analysis(c):
    """원인 분석 기록(ack-analysis) — 케이스에 하나만 둔다(없으면 None)."""
    for a in c.get("b5_analyses") or []:
        if isinstance(a, dict):
            return a
    return None


def _block_of(c, bid):
    return next((b for b in c.get("blocks", []) if isinstance(b, dict) and b.get("id") == bid), None)


def _ts(v):
    """now() 모양 시각 문자열 → datetime(못 읽으면 None)."""
    try:
        return _dt.datetime.strptime(v or "", TS_FORMAT)
    except (TypeError, ValueError):
        return None


def conflict_block_problem(c, an, k):
    """정책 충돌 원인 분석이 가리키는 ⛔ 의 문제(없으면 None) — B5 k라운드 HIGH 기록 뒤에 연 ⛔ 이고 답이 있어야 한다.

    이미 풀린 옛 ⛔(예: B1 에서 물은 것)를 가리키면 «사용자에게 다시 묻고 답을 받은 뒤» 가 공짜로 채워진다. 그 길을 막는다."""
    bid = an.get("block")
    b = _block_of(c, bid)
    if b is None:
        return f"원인 분석이 정책 충돌이라고 적었는데 ⛔ {bid!r} 가 이 케이스에 없다"
    h = b5_round_entry(c, k) or {}
    opened, at = _ts(b.get("opened_at")), _ts(h.get("at"))
    if opened is None or at is None or opened < at:
        return (f"⛔ {bid} 는 B5 {k}라운드 HIGH 기록({h.get('at')})보다 먼저 열렸다({b.get('opened_at')}) — 이 원인 분석으로 "
                f"새로 물은 ⛔ 가 아니다. `add-block {c.get('id')} --q '<사용자에게 물을 것>'` 으로 다시 묻는다")
    if not b.get("resolved_at"):
        return (f"원인 분석이 정책 충돌({bid})이라고 적혔다 — 사용자 답(`resolve-block {c.get('id')} {bid} "
                "--answer '<답 원문>'`)을 받은 뒤 진행한다")
    return None


def rule_analysis_gate(c):
    """B5 3라운드 이상에서 결함이 난 뒤로 넘어가도 되나(다음 라운드·사람 판단 종료·B5 통과) — 안 되면 사유(순수).

    정본 절 4: 3라운드에도 HIGH 면 격리 에이전트로 원인을 분석한다. 정책 충돌이면 ⛔ 로 다시 묻고 답을 받은 뒤 진행하고,
    아니면 한 번 더 고쳐 4라운드를 돈다. 그래서 분석 기록이 있어야 하고, 정책 충돌이면 그 결함 라운드 뒤에 연 ⛔ 가 풀려
    있어야 한다. `verify-override`(사람이 더 돌리기로 함)도 분석을 대신하지 않는다. 결함이 난 3라운드 이상이 없으면 None.
    """
    failed = rule_failed_rounds(c)
    if not failed:
        return None
    k = failed[0]
    cid = c.get("id")
    an = rule_analysis(c)
    if an is None:
        return (f"B5 {k}라운드에도 HIGH 가 나왔다 — 더 고치기 전에 격리 에이전트로 «왜 같은 오류가 계속 나는가» 를 "
                "파일:라인 근거로 분석한다. 정책 충돌(사용자 결정·시안·승인 스펙·계약끼리 부딪힘)이면 "
                f"`add-block {cid} --q '<사용자에게 물을 것>'` 뒤 `ack-analysis {cid} --by <분석 에이전트> --cause '<파일:라인 …>' "
                "--policy-conflict yes --block BLK<n>`, 아니면 "
                f"`ack-analysis {cid} --by <분석 에이전트> --cause '<파일:라인 …>' --policy-conflict no` 를 적은 뒤 고치고 "
                "다음 라운드를 돈다")
    if an.get("policy_conflict"):
        return conflict_block_problem(c, an, an.get("b5_round") if isinstance(an.get("b5_round"), int) else k)
    return None


def rule_round_guard(c, mode):
    """표지 케이스에 다음 B5 라운드를 적어도 되나 — 안 되면 사유(순수). new_round_guard 가 표지 케이스에서 부른다.

    ① 사람 판단 종료 뒤에는 적지 않는다(`verify-override` 를 먼저). ② 3라운드에 결함이 났으면 원인 분석(과 정책 충돌이면
    그 ⛔ 의 답)이 있어야 4라운드를 연다. ③ 4라운드까지 돌았으면 사용자 보고 — `verify-override`(더 돌리기) 뒤에만 다음
    라운드를 받는다. ④ B5 첫 라운드와 HIGH 를 고친 뒤 라운드는 실빌드 기기 검증이다(«고친 뒤 기기 라운드» 를 그 라운드에서
    채운다 — 정독으로 적으면 HIGH 가 없어도 통과 조건을 못 채워 라운드만 하나 더 쓴다).
    """
    esc = escalation_rounds(c)
    ov = c.get("verify_override") or {}
    nxt = verifier_policy_text(c, c["verify"]["rounds"] + 1)
    if esc >= RULE_ANALYSIS_ROUND and ov.get("kind") == HUMAN_CLOSE:
        return ("B5 를 사람 판단으로 닫았다 — 닫은 뒤에는 다음 라운드를 적지 않는다. 그래도 더 돌리기로 했으면 "
                "`verify-override --who … --why …` 를 먼저 적는다")
    if esc >= RULE_ANALYSIS_ROUND:
        why = rule_analysis_gate(c)
        if why:
            return why
    if esc >= RULE_REPORT_ROUND and not override_clears_escalation(c):
        return (f"B5 가 이미 {esc}라운드다 — 정본 절 4 대로 더 돌지 않고 사용자에게 보고한다. 사용자 답에 따라 닫기 "
                "`verify-close`, 미루기 `park`, 더 돌리기 `verify-override --who … --why …` 를 먼저 적는다")
    if phase(c, "B4") != "pass" or c.get("gate") != "GREEN":
        # 검증 시작 조건(정본 «검증 시작 조건»). HIGH 를 낸 라운드는 B4 를 wip 으로,
        # 게이트를 UNKNOWN 으로 되돌린다. 고치고 게이트를 다시 초록으로 만들기 전에는 다음 B5 라운드를 적지 않는다.
        return ("검증 시작 조건이 아니다 — B5 라운드는 게이트 초록(set-gate GREEN)과 B4 통과 뒤에 적는다"
                f"(지금 B4={phase(c, 'B4')} · 게이트={c.get('gate')}). 고치고 게이트를 다시 낸 뒤 "
                "`set-gate <id> GREEN --log …` · `set-phase <id> B4 pass` 를 먼저 적는다")
    if not b5_history(c) and mode != "device":
        return f"B5 첫 라운드는 실빌드 기기 검증이다({nxt}) — --mode device"
    if mode != "device" and next_b5_mode(c) == "device":
        return (f"HIGH 를 고친 뒤 B5 라운드는 실빌드 기기 검증이다({nxt}) — --mode device. «고친 뒤 기기 라운드» 를 이 "
                "라운드에서 채운다")
    return None


def rule_b5_stop(c):
    """표지 케이스를 B5 에서 사람에게 넘겨야 하나 — 넘겨야 하면 STOP 사유, 아니면 None(순수). route_case 가 부른다.

    · 2라운드 이상 · 마지막 라운드 HIGH 0 · 고친 뒤 기기 라운드 · 검증자 조건을 채우면 멈추지 않는다(통과로 보낸다).
    · 3라운드에 결함이 났고 원인 분석이 없으면(또는 정책 충돌 ⛔ 의 답이 없으면) 멈춘다 — 분석을 적어야 4라운드가 열린다.
    · 4라운드에도 통과하지 못했으면 멈추고 사용자 보고로 간다. 이어지는 길은 지금과 같다: 닫기 `verify-close`(검증자 조건을
      채웠을 때만) · 미루기 `park` · 더 돌리기 `verify-override`(그 뒤 한 라운드만 받는다).
    """
    if phase(c, "B5") in ("pass", "na"):
        return None
    esc = escalation_rounds(c)
    ov = c.get("verify_override") or {}
    cleared = override_clears_escalation(c)
    vp = b5_verifier_problems(c)
    if ov.get("kind") == HUMAN_CLOSE and cleared:
        if not vp:
            return None
        return ("B5 를 사람 판단으로 닫았지만 검증자 조건을 못 채워 B5 를 통과시킬 수 없다(" + "; ".join(vp) + ") — "
                "사람 판단 종료는 통과 조건만 대신한다. 미루면 `park`, 그래도 더 돌리기로 하면 "
                "`verify-override --who … --why …` 를 적고 다음 라운드를 돈다")
    if esc < RULE_ANALYSIS_ROUND:
        return None
    gate = rule_analysis_gate(c)
    if gate:
        return f"B5 {esc}라운드 — " + gate
    if cleared:
        return None
    probs = b5_pass_problems(c) + vp
    if not probs:
        return None
    if esc < RULE_REPORT_ROUND:
        if rule_failed_rounds(c):
            return None             # 분석을 마쳤다 — 고치고(B4) 4라운드
        return (f"B5 {esc}라운드 — HIGH 는 없는데 통과 조건을 못 채웠다({'; '.join(probs)}). 사람에게 묻고, 미루면 `park`, "
                "더 돌리기로 하면 `verify-override --who … --why …` 를 적고 다음 라운드를 돈다")
    cid = c.get("id")
    close = ("닫기 = `verify-close " + cid + " --who '<답 원문>' --why '<라운드별 사실>'` 뒤 B4 를 다시 통과시키고 "
             f"`set-phase {cid} B5 pass`") if not vp else (
        "검증자 조건을 못 채워 `verify-close` 는 거부된다(" + "; ".join(vp) + ")")
    return (f"B5 {esc}라운드에도 통과하지 못했다({'; '.join(probs)}) — 정본 절 4 대로 더 돌지 않고 사용자에게 보고한다. "
            "무엇이 왜 생겼고, 왜 문제였고, 무엇을 시도했는지를 이해하기 쉽게 쓴다(라운드별 사실은 "
            f"`show {cid}` 의 verify.history, {RULE_ANALYSIS_ROUND}라운드 원인 분석은 b5_analyses). 사용자 답에 따라: {close} · "
            f"미루기 = `park {cid} --why …` · 더 돌리기 = `verify-override {cid} --who … --why …` 뒤 다음 라운드")


def triage_range(c, root=ROOT, to=None):
    """(기준 head, 끝 head, 커밋 집합, 바뀐 파일 목록, 거부 사유|None) — 지금 유효한 봉인(B5 봉인·재봉인·마무리 정리 봉인)
    뒤로 들어온 커밋과 그 구간에서 바뀐 파일. 마무리 정리에서 «고쳤다» 의 근거는 이 구간 안에 있어야 한다."""
    frm = (effective_seal(c) or {}).get("head")
    to = to or git_head(root)
    if not frm or not to:
        return frm, to, set(), [], "봉인 기준 HEAD 나 지금 HEAD 를 못 읽었다(git) — 이 트리가 케이스 브랜치에 서 있어야 한다"
    # 원장 폴더(LEDGER_PATHS)는 세지 않는다 — 수정 내용 지문(patch_id_of)과 같은 기준이다. 원장·케이스 카드만 바꾼 커밋이나
    #   원장 파일을 «고친 근거» 로 받으면 코드를 안 고치고도 fixed 가 된다.
    spec = ["--", ".", *[f":(exclude){p}" for p in LEDGER_PATHS]]
    rc, out = _git(root, "rev-list", f"{frm}..{to}", *spec, timeout=30)
    if rc != 0:
        return frm, to, set(), [], f"봉인 기준 {frm[:9]} 에서 {to[:9]} 까지의 커밋을 못 읽었다(git rev-list)"
    commits = set(out.split())
    rc, out = _git(root, "-c", "core.quotepath=false", "diff", "--name-only", "--no-renames", frm, to, *spec, timeout=30)
    if rc != 0:
        return frm, to, commits, [], f"봉인 기준 {frm[:9]} 에서 {to[:9]} 까지 바뀐 파일을 못 읽었다(git diff --name-only)"
    return frm, to, commits, sorted(ln.strip() for ln in out.splitlines() if ln.strip()), None


def card_dir(c):
    """그 케이스의 카드 폴더(레포 상대, 끝에 / ) — docs/project-guide/qa-cases/<케이스 id>/."""
    return f"{LEDGER_PATHS[0]}/{c.get('id')}/"


def triage_card_range(c, root=ROOT, to=None):
    """(기준 head, 끝 head, 커밋 집합, 바뀐 파일 목록, 거부 사유|None) — triage_range 와 같은 봉인 구간에서 **그 케이스의 카드
    폴더만** 본다(card_dir). 케이스 문서에 관한 지적(add-triage --doc-card)의 고친 근거는 이 구간 안에 있어야 한다.

    triage_range 는 원장 폴더를 통째로 빼서 «카드만 바꾼 커밋» 을 근거로 받지 않는다(코드 지적을 문서 편집으로 닫는 길을 막는다).
    그래서 문서 오기·표기·기획서 대조 줄처럼 지적 자체가 카드 문서에 관한 것이면 고쳐도 적을 길이 없었다.
    이 구간은 --doc-card 표지를 준 항목에만 쓰고, 다른 케이스의 카드는 넣지 않는다."""
    frm = (effective_seal(c) or {}).get("head")
    to = to or git_head(root)
    if not frm or not to:
        return frm, to, set(), [], "봉인 기준 HEAD 나 지금 HEAD 를 못 읽었다(git) — 이 트리가 케이스 브랜치에 서 있어야 한다"
    spec = ["--", card_dir(c)]
    rc, out = _git(root, "rev-list", f"{frm}..{to}", *spec, timeout=30)
    if rc != 0:
        return frm, to, set(), [], f"봉인 기준 {frm[:9]} 에서 {to[:9]} 까지의 카드 커밋을 못 읽었다(git rev-list)"
    commits = set(out.split())
    rc, out = _git(root, "-c", "core.quotepath=false", "diff", "--name-only", "--no-renames", frm, to, *spec, timeout=30)
    if rc != 0:
        return frm, to, commits, [], f"봉인 기준 {frm[:9]} 에서 {to[:9]} 까지 바뀐 카드 파일을 못 읽었다(git diff --name-only)"
    return frm, to, commits, sorted(ln.strip() for ln in out.splitlines() if ln.strip()), None


def triage_ref_in_range(ref, commits, files, root=ROOT):
    """마무리 정리의 고친 근거가 봉인 구간 안에 있나 — "path"(그 구간에서 바뀐 파일) · "commit"(그 구간의 커밋) · None."""
    ref = (ref or "").strip()
    if ref in files:
        return "path"
    if re.fullmatch(r"[0-9a-f]{7,40}", ref):
        rc, out = _git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", timeout=20)
        if rc == 0 and out.strip() in commits:
            return "commit"
    return None


def commit_files(sha, root=ROOT):
    """그 커밋이 바꾼 파일 목록(못 읽으면 빈 목록)."""
    rc, out = _git(root, "-c", "core.quotepath=false", "show", "--name-only", "--no-renames", "--format=", sha, timeout=30)
    return sorted(ln.strip() for ln in out.splitlines() if ln.strip()) if rc == 0 else []


def triage_overall(item):
    """영향·난이도·시간 세 등급의 종합 — 합(H=3·M=2·L=1)이 3~4 면 "L", 5~6 이면 "M", 7~9 면 "H". 등급이 틀렸으면 None."""
    try:
        s = sum(TRIAGE_SCORE[item.get(k)] for k in TRIAGE_AXES)
    except (KeyError, TypeError):
        return None
    if s <= TRIAGE_OVERALL_LOW_MAX:
        return "L"
    return "M" if s <= TRIAGE_OVERALL_MID_MAX else "H"


def triage_must_fix(item, rule=None):
    """마무리 정리에서 «고쳐야 하는 항목» 인가 — 이 판정은 이 함수 하나가 한다(정본 절 6). rule 을 안 주면 TRIAGE_FIX_RULE.

    overall_low = 종합 등급 LOW(합 3~4) · all_low = 셋 다 LOW · any_low = 하나라도 LOW. 등급이 H·M·L 가 아니거나 모르는
    기준이면 ValueError — 조용히 «안 고쳐도 된다» 로 접지 않는다.
    """
    rule = TRIAGE_FIX_RULE if rule is None else rule
    gs = [item.get(k) for k in TRIAGE_AXES]
    if any(g not in TRIAGE_GRADES for g in gs):
        raise ValueError(f"영향·난이도·시간은 {'|'.join(TRIAGE_GRADES)} 중 하나다: {gs}")
    if rule == "overall_low":
        return triage_overall(item) == "L"
    if rule == "all_low":
        return all(g == "L" for g in gs)
    if rule == "any_low":
        return any(g == "L" for g in gs)
    if rule == TRIAGE_ONE_ROUND_RULE:
        # B5 1라운드 종료 케이스(ONE_ROUND_MED_MAX 주석): MEDIUM 은 모두 고친다. LOW 는 종합 등급 LOW 만 고친다.
        return item.get("severity") == "medium" or triage_overall(item) == "L"
    raise ValueError(f"모르는 마무리 정리 기준: {rule!r} ({'|'.join(TRIAGE_FIX_RULES)})")


def triage_items(c, rnd=None):
    """마무리 정리 항목 — rnd 를 주면 그 라운드 것만."""
    ts = [t for t in c.get("triage") or [] if isinstance(t, dict)]
    return ts if rnd is None else [t for t in ts if t.get("round") == rnd]


def triage_unsealed(c):
    """마지막 라운드에서 고쳤다고 적은 항목 가운데 마지막 마무리 정리 봉인(게이트를 다시 초록으로 만든 기록)이 덮지 않은 것."""
    # 케이스 카드 문서만 고친 항목(ref_kind=card)은 코드가 바뀌지 않아 게이트를 다시 낼 까닭이 없다 — 봉인 대상에서 뺀다.
    fixed = [t.get("id") for t in triage_items(c, c["verify"].get("rounds", 0))
             if t.get("status") == "fixed" and t.get("ref_kind") != "card"]
    seals = [s for s in c.get("triage_seals") or [] if isinstance(s, dict)]
    covered = set(seals[-1].get("items") or []) if seals else set()
    return [i for i in fixed if i not in covered]


def triage_problems(c):
    """표지 케이스가 B6 로 가기 전에 마무리 정리에서 못 채운 것(빈 목록 = 채웠다) — 순수.

    대상은 B5 를 통과한 뒤 **마지막 라운드** 에 서 있던 MEDIUM·LOW 다(standing_findings — `--defer`·`--seen` 기록과
    1:1). 항목이 그 지적마다 하나씩 있어야 하고, 상태가 판정과 같아야 하고(고쳐야 하면 fixed, 아니면 reported), 고친 항목이
    있으면 그 뒤 게이트를
    다시 초록으로 만든 기록(triage_seals)이 그 항목을 덮어야 한다. B5 를 통과하지 않았으면 묻지 않는다.
    """
    if not is_rule_case(c) or phase(c, "B5") != "pass":
        return []
    cid = c.get("id")
    last = c["verify"].get("rounds", 0)
    want = [d.get("id") for d in standing_findings(c, last)]
    items = triage_items(c, last)
    got = [t.get("finding") for t in items]
    out = []
    missing = [i for i in want if i not in got]
    if missing:
        out.append(f"마지막 라운드 {last} 의 MEDIUM·LOW {len(want)}건 가운데 마무리 정리 항목이 없는 것 {missing} — "
                   f"`add-triage {cid} <DEF id> --detail … --how … --impact H|M|L --difficulty H|M|L --time H|M|L "
                   "--status fixed|reported`")
    extra = [i for i in got if i not in want]
    if extra:
        out.append(f"마지막 라운드 {last} 에 서 있지 않은 지적의 마무리 정리 항목 {extra}")
    dup = sorted({i for i in got if got.count(i) > 1})
    if dup:
        out.append(f"같은 지적에 마무리 정리 항목이 둘 이상이다 {dup}")
    for t in items:
        try:
            must = triage_must_fix(t, t.get("fix_rule"))
        except ValueError:
            continue                # 모양 오류는 _rule_errs 가 따로 말한다
        if must and t.get("status") != "fixed":
            out.append(f"{t.get('id')}({t.get('finding')}) 는 고쳐야 하는 항목인데 {t.get('status')!r} 로 남았다")
        if not must and t.get("status") != "reported":
            out.append(f"{t.get('id')}({t.get('finding')}) 는 고칠 대상이 아닌데 {t.get('status')!r} 로 적혔다")
    un = triage_unsealed(c)
    if un:
        out.append(f"마무리 정리에서 고친 항목 {un} 뒤에 게이트를 다시 초록으로 만들지 않았다 — 고친 코드를 커밋·푸시하고 "
                   f"게이트를 다시 낸 뒤 `set-gate {cid} GREEN --log <게이트 로그>`")
    return out


def _nn_int(v):
    """bool 이 아닌 0 이상 정수인가(bool 은 int 의 하위형이라 따로 막는다)."""
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def _is_ts(v):
    """now() 가 찍는 모양의 시각 문자열인가."""
    if not isinstance(v, str):
        return False
    try:
        _dt.datetime.strptime(v, TS_FORMAT)
        return True
    except ValueError:
        return False


# ---------------------------------------------------------------- validate (pure)
def validate(state):
    errs = []
    if state.get("schema_version") != SCHEMA_VERSION:
        errs.append(f"schema_version 이 {SCHEMA_VERSION} 이 아니다")
    case_ids = {c.get("id") for c in state.get("cases", []) if isinstance(c, dict)}
    seen = set()
    for c in state.get("cases", []):
        cid = c.get("id", "?")
        t = f"[{cid}]"
        override_errors = verification_override_errors(c) + verification_policy_errors(c)
        errs += [f"{t} I-3 {problem}" for problem in override_errors]
        if "verify_override" in c and not isinstance(c["verify_override"], dict):
            continue  # 모양이 깨진 기록은 거부하며 아래의 필드 접근까지 보내지 않는다.
        if cid in seen:
            errs.append(f"{t} id 중복")
        seen.add(cid)
        if c.get("status") not in CASE_STATUS:
            errs.append(f"{t} status 불명: {c.get('status')}")
        # 키가 없으면 defect 로 읽힌다(계약). 있는데 모르는 값이면 막는다 — 오타가 조용히
        # 「가장 엄한 쪽」으로 숨으면 나중에 그 케이스가 왜 막히는지 아무도 못 찾는다.
        if case_kind(c) not in CASE_KINDS:
            errs.append(f"{t} kind 불명: {c.get('kind')!r} (defect|change|asset, 없으면 defect)")
        for f in ("resolution", "closed_as"):
            if c.get(f) and c[f] not in RESOLUTIONS:
                errs.append(f"{t} {f} 불명: {c[f]}")
        if (c.get("status") == "closed") != bool(c.get("closed_as")):
            errs.append(f"{t} I-7 status=closed 와 closed_as 는 짝이어야 한다")
        if c.get("closed_as") and c["closed_as"] != c.get("resolution"):
            errs.append(f"{t} I-7 closed_as 는 미리 정한 resolution 과 같아야 한다")
        for p in PHASES:
            if c["phases"].get(p, {}).get("state") not in PHASE_STATE:
                errs.append(f"{t} {p} state 불명")

        # --- 증거 스키마 -------------------------------------------------
        img_sha = {}
        vids = []
        for e in c["evidence"]:
            k = e.get("kind")
            if k not in EVIDENCE_KINDS:
                errs.append(f"{t} evidence.kind 불명: {k}")
                continue
            if k in PATH_REQUIRED and not e.get("path"):
                errs.append(f"{t} {k} 증거에 path 가 없다(글만 적고 넘어가는 것을 막는다)")
            if k in PATH_REQUIRED and e.get("path") and not e.get("sha256"):
                errs.append(f"{t} {k} 증거에 sha256 이 없다 — 사후 교체를 못 잡는다")
            if k in IMAGE_KINDS and e.get("sha256"):
                img_sha.setdefault(e["sha256"], []).append(k)
            if k == "cause" and not FILE_LINE_RE.search(e.get("note", "") or ""):
                errs.append(f"{t} cause 증거에 파일:라인 근거가 없다: {e.get('note')!r}")
            if k == "annotated" and not e.get("src"):
                errs.append(f"{t} annotated 증거에 원본 캡처 src 가 없다")
            sup = [f for f in ("superseded_at", "superseded_sha256", "superseded_why") if e.get(f)]
            if sup and len(sup) != 3:
                errs.append(f"{t} 증거 교체 기록이 반쪽이다({sup}) — 언제·무엇으로·왜 셋이 다 있어야 한다")
            if sup and not e.get("sha256"):
                errs.append(f"{t} 교체를 기록하면서 원래 해시를 지웠다 — 옛 해시가 감사 기준점이다")
            if k == "verifier":
                if not isinstance(e.get("verifier_id"), str) or not e["verifier_id"].strip():
                    errs.append(f"{t} verifier 증거에 verifier_id 가 없다 — 한 명이 여러 표를 낼 수 있다")
                if e.get("core") not in ("yes", "no", "unsure"):
                    errs.append(f"{t} verifier 증거에 core(핵심 현상 소멸) 판정이 없다")
                problem = verifier_model_problem(c, e)
                if problem:
                    errs.append(f"{t} {problem}")
                if "lane" in e and e["lane"] not in VERIFIER_LANES:
                    errs.append(f"{t} verifier 증거의 lane 불명: {e['lane']!r} ({'|'.join(VERIFIER_LANES)})")
                vids.append((e.get("round"), e.get("verifier_id")))
        for sha, kinds in img_sha.items():
            if len({k for k in kinds if k in ("capture", "control_capture", "after_capture")}) > 1:
                errs.append(f"{t} 같은 이미지({sha[:8]})가 서로 다른 역할로 등록됐다: {sorted(set(kinds))}")
        if len(vids) != len(set(vids)):
            errs.append(f"{t} 같은 검증자가 같은 라운드에 두 표를 냈다")

        # --- I-1 재현 -----------------------------------------------------
        if phase(c, "B2") == "pass":
            r = c["repro"]
            if not r["confirmed"]:
                errs.append(f"{t} I-1 B2=pass 인데 repro.confirmed=false")
            if not r["recipe"]:
                errs.append(f"{t} I-1 B2=pass 인데 재현 레시피 없음")
            if not c["sim"].get("udid"):
                errs.append(f"{t} I-1 B2=pass 인데 시뮬 UDID 가 없다 — 시뮬을 켠 적이 없다는 뜻")
            # ⚠️ 두 축은 **따로 논다.** 횟수 완화는 `change`·`asset` 도 받지만, 대조군 면제는
            #    「고치지 않는 결말」 하나뿐이다(needs_control_capture 주석).
            want = required_repro_successes(c)
            if r["successes"] < want:
                errs.append(f"{t} I-1 재현 성공 {r['successes']}회 (<{want}) — "
                            + ("1회는 우연일 수 있다" if want > 1 else "화면을 한 번은 봐야 한다"))
            if len([e for e in ev(c, "repro_run") if e.get("result") == "success"]) < want:
                errs.append(f"{t} I-1 성공한 재현 시도 기록(repro_run)이 모자란다")
            if not ev(c, "capture"):
                errs.append(f"{t} I-1 B2=pass 인데 결함 캡처 0건 — «지금 화면» 이 없으면 전/후가 안 선다")
            if needs_control_capture(c) and not ev(c, "control_capture"):
                errs.append(f"{t} I-1 B2=pass 인데 대조군(정상) 캡처 0건 — 결함 판정 불가"
                            + (" (change·asset 은 시안 렌더·납품 파일도 대조군이 된다)"
                               if is_relaxed_kind(c) else ""))

        # --- I-8 기대동작 · 원인 · 계획 ------------------------------------
        # 출처는 **B1** 에서 받는다. 「원래는 뭐가 맞나」를 정하는 게 B1 의 일이고, 그게
        # 비면 B2 재현부터 이미 무엇과 비교하는지 모르는 채로 돈다. B3 로 미루면 그때까진
        # 지어낸 정상 위에서 굴러간다 — triage SKILL.md 도 「B1 통과 금지」라고 약속한다.
        if phase(c, "B1") == "pass":
            exp = c["expected"]
            if not exp.get("source") or not exp.get("ref"):
                errs.append(f"{t} I-8 B1=pass 인데 기대동작 출처(source·ref) 미기재 "
                            "— 지어낸 정상으로 고치게 된다")
            elif exp["source"] not in EXPECTED_SOURCES:
                errs.append(f"{t} I-8 expected.source 불명: {exp['source']}")
        if phase(c, "B3") == "pass":
            if not ev(c, "cause"):
                errs.append(f"{t} I-8 B3=pass 인데 근본 원인 증거 0건")
            if not ev(c, "plan"):
                errs.append(f"{t} I-8 B3=pass 인데 수정 계획서 증거 0건")
            if not ev(c, "annotated"):
                errs.append(f"{t} I-8 B3=pass 인데 표시(주석) 캡처 0건 — 사용자가 명시 요구한 산출물이다")

        # --- I-2 수정 ------------------------------------------------------
        if phase(c, "B4") == "pass":
            if c["gate"] != "GREEN":
                errs.append(f"{t} I-2 B4=pass 인데 gate={c['gate']}")
            if not ev(c, "gate"):
                errs.append(f"{t} I-2 B4=pass 인데 게이트 로그 증거가 없다(초록 자기신고 금지)")
            if not ev(c, "test"):
                errs.append(f"{t} I-2 B4=pass 인데 회귀 테스트 증거 0건")
            if not ev(c, "after_capture"):
                errs.append(f"{t} I-2 B4=pass 인데 수정 후 캡처 0건")
            s = c["scenarios"]
            if not s.get("path") or s.get("count", 0) < 1:
                errs.append(f"{t} I-2 B4=pass 인데 QA 시나리오가 비었다(path·count)")

        # --- I-3 검증 ------------------------------------------------------
        if phase(c, "B5") == "pass":
            ov = c.get("verify_override")
            if is_metrics_case(c):
                # 새 케이스: 새 종료 조건(MIN_B5_ROUNDS 주석). 사람 예외가 있으면 그것이 대신한다.
                #   검증자 조건(명시 케이스 정책 · 마지막 만장일치)은 수렴 예외로 면제되지 않는다.
                if not b5_pass_waived(c):
                    errs += [f"{t} I-3 B5=pass 인데 {p}" for p in b5_pass_problems(c)]
                errs += [f"{t} I-3 B5=pass 인데 {p}" for p in b5_verifier_problems(c)]
            elif c["verify"]["clean_streak"] < REQUIRED_CLEAN_STREAK and not ov:
                errs.append(f"{t} I-3 B5=pass 인데 clean_streak={c['verify']['clean_streak']}"
                            f" (<{REQUIRED_CLEAN_STREAK})")
            # ⚠️ 수렴 미달을 **사람이** 넘긴 경우. 상수를 낮추면 저장소의 모든 케이스가 같이
            #   헐거워지므로, 대신 그 예외를 **이 케이스에만·드러내 놓고** 남긴다
            #   (`--force-local`·`ALLOW_BUILD_NUMBER_REGRESSION` 과 같은 계열).
            #   ⚠️ 이건 «검증을 했다» 가 아니라 «수렴 전에 사람이 멈췄다» 는 기록이다 —
            #     B6 보고서가 이걸 그대로 실어야 한다(아래 I-4).
            if ov and not (ov.get("who") and ov.get("why")):
                errs.append(f"{t} I-3 verify_override 에 who·why 가 없다 — "
                            "누가 왜 넘겼는지 없는 예외는 기록이 아니다")
            if not is_metrics_case(c):
                errs += [f"{t} I-3 B5=pass 인데 {problem}" for problem in verifier_blockers(c)]

        # --- I-3b 사람 판단 종료의 모양 — 종류가 적힌 기록(이 변경 뒤)만 본다 -----
        errs += _human_close_errs(c, t)

        # --- I-4 보고 ------------------------------------------------------
        if phase(c, "B6") == "pass" and not ev(c, "report"):
            errs.append(f"{t} I-4 B6=pass 인데 보고서 증거 0건")

        if phase(c, "B6") == "pass" and has_verifier_policy_override(c):
            if not any(e.get("verify_override") == c["verify_override"] for e in ev(c, "report")):
                errs.append(f"{t} I-4 B6 보고 증거에 현재 사람 검증 예외 스냅샷이 없다 — report 증거를 다시 등록해라")

        if phase(c, "B6") == "pass" and "verify_policy" in c:
            if not any(e.get("verify_policy") == c["verify_policy"] for e in ev(c, "report")):
                errs.append(f"{t} I-4 B6 보고 증거에 현재 검증자 정책 스냅샷이 없다 — report 증거를 다시 등록해라")

        # --- I-11 남은 MEDIUM·LOW 는 증발하지 않는다 --------------------------
        # 수렴 기준을 HIGH 로 낮춘 값은 «남은 것을 드러낸다» 로 치른다. 개수만 남기고 닫으면
        # 그 완화는 그냥 검사를 끈 것이다 — 그래서 개수와 «무엇이» 를 1:1 로 맞춘다.
        for d in c.get("verify", {}).get("deferred", []):
            if d.get("severity") not in DEFER_SEVERITIES:
                errs.append(f"{t} I-11 남은 발견의 severity 불명: {d.get('severity')!r}")
            if len((d.get("note") or "").strip()) < MIN_FINDING_NOTE:
                errs.append(f"{t} I-11 남은 발견에 내용이 없다({d.get('note')!r}) — "
                            "개수만 남기면 다음 사람이 못 고친다")
            if not isinstance(d.get("round"), int):
                errs.append(f"{t} I-11 남은 발견에 라운드가 없다 — 어느 라운드 것인지 못 가린다")
            pr = d.get("promoted")
            if pr is not None and not (isinstance(pr, dict) and pr.get("to") == "high" and _is_ts(pr.get("at"))):
                errs.append(f"{t} I-11 HIGH 로 옮긴 기록({d.get('id')})의 모양이 틀렸다: {pr!r} — "
                            "`set-verify --amend --promote` 가 남긴 모양(to=high · 시각)이어야 한다")
        om, ol = open_medium_low(c)
        # 표지 케이스는 라운드마다 «개수 == 서 있던 기록» 을 본다(_findings_errs) — 아래 옛 판의 B6 마지막 라운드
        #   대조는 그것의 부분집합이라 표지 케이스에선 돌리지 않는다(돌리면 앞 라운드에서 넘어온 기록을 못 세 오판한다).
        errs += _findings_errs(c, t, case_ids)
        if phase(c, "B6") == "pass" and (om or ol) and not is_findings_case(c):
            last = c["verify"].get("rounds", 0)
            have = deferred_of_round(c, last)
            for sev, want in (("medium", om), ("low", ol)):
                got = len([d for d in have if d.get("severity") == sev])
                if got < want:
                    errs.append(f"{t} I-11 B6=pass 인데 라운드 {last} 에 남은 {sev.upper()} "
                                f"{want}건 중 {got}건만 원장에 적혀 있다 — "
                                "`add-finding` 으로 남은 것을 적고 보고서에 실어라")
                elif got > want:
                    # 개수는 줄었는데 미룬 기록은 그대로인 경우다 — 숨은 HIGH 로 올린 지적을 미룬 기록에서
                    #   안 옮겼다(안내가 «N건 중 N+1건만» 으로 거꾸로 나왔다).
                    errs.append(f"{t} I-11 B6=pass 인데 라운드 {last} 의 {sev.upper()} 는 {want}건인데 "
                                f"미룬 기록은 {got}건이다 — HIGH 로 올린 지적이면 미룬 기록에서 옮긴다"
                                f"(다음 라운드를 적기 전 `set-verify <id> --round {last} --amend … --promote <DEF id>`)")

        if c["status"] == "parked" and not (c.get("parked_reason") or "").strip():
            errs.append(f"{t} parked 인데 사유가 없다 — 다음 사람이 깨울 근거가 없다")

        # --- I-12 측정 필드 — 새 레코드만 요건을 받는다(METRICS_REV 주석) -----
        errs += _metrics_errs(c, t)

        # --- I-13 증거 신선도 — 표지(evidence_rev) 케이스만(EVIDENCE_REV 주석) -----
        errs += _freshness_errs(c, t)

        # --- I-14 검증 정책 표지 — 라운드·원인 분석·마무리 정리(VERIFY_RULE 주석) -----
        errs += _rule_errs(c, t)
        # --- I-15 기대 동작 대조 표지 — 값만 본다. 대조 자체는 파일을 봐야 해서 B4 통과(_check_ac_trace)가 한다 -----
        if "ac_trace" in c and c.get("ac_trace") not in AC_TRACES:
            errs.append(f"{t} I-15 ac_trace 불명: {c.get('ac_trace')!r} ({'|'.join(AC_TRACES)}) — `new` 만 붙인다")

        # --- I-5 ⛔ / I-6 순서 ---------------------------------------------
        if open_blocks(c):
            for p in ("B4", "B5", "B6"):
                if phase(c, p) == "pass":
                    errs.append(f"{t} I-5 미해소 ⛔BLOCK 이 있는데 {p}=pass")
        for i, p in enumerate(PHASES):
            if phase(c, p) == "pass":
                for q in PHASES[:i]:
                    if phase(c, q) not in ("pass", "na"):
                        errs.append(f"{t} I-6 {p}=pass 인데 선행 {q}={phase(c, q)}")

        # --- I-10 na 는 «고치지 않는 결말» 에서만, 그것도 B3~B5 만 ----------
        #     예외 하나: `fixed_elsewhere` 는 B3~B6 를 na 로 넘길 수 있다. 「우리가 이 회차에서
        #     안 했다」가 그 결말의 뜻이고, **보고는 면제가 아니라 형태가 바뀐다** — `_closure_errs`
        #     가 log 증거의 note 에 **커밋·PR 지목**을 요구한다(사람 말 + git 확인 둘 다).
        elsewhere = c.get("resolution") == "fixed_elsewhere" or c.get("closed_as") == "fixed_elsewhere"
        # 예외 둘: `server_side` 는 **B2** 를 na 로 넘길 수 있다. 서버가 그 값을 준다는 것을
        # API 프로브가 실증하면 그게 「재현」이고, 기기 재현은 애초에 불가능할 수 있다 —
        # 오늘 서버 상태가 그 화면에 도달하지 않거나 서버가 고치고 나면 영영 안 나온다
        # (그런 케이스가 B6 까지 통과하고도 못 닫힌 일이 있었다).
        # ⚠️ 프로브가 **실제로 붙어 있을 때만** 이다. 결말 이름만으로 열면 「서버 탓이라고
        #    적으면 재현이 면제된다」가 되어 B2 가 통째로 꺼진다.
        server_side = c.get("resolution") == "server_side" or c.get("closed_as") == "server_side"
        for p in PHASES:
            if phase(c, p) == "na":
                if p == "B1":
                    errs.append(f"{t} I-10 B1 는 건너뛸 수 없다(조사는 모든 결말에 필요)")
                elif p == "B2" and not server_side:
                    errs.append(f"{t} I-10 B2 는 건너뛸 수 없다(재현은 모든 결말에 필요)"
                                " — 서버 탓(server_side)만 API 프로브로 대신한다")
                elif p == "B2" and not ev(c, "probe"):
                    errs.append(f"{t} I-10 B2=na 는 server_side 에 **프로브 증거가 붙어 있을 때만**"
                                " — 결말 이름만으로는 재현을 건너뛸 수 없다")
                elif p == "B6" and not elsewhere:
                    errs.append(f"{t} I-10 B6 는 건너뛸 수 없다(보고는 모든 결말에 필요)")
                elif not (is_no_fix(c) or elsewhere):
                    errs.append(f"{t} I-10 {p}=na 인데 resolution 이 '고치지 않는 결말'이 아니다")

        # --- I-9 결말별 요구 증거 ------------------------------------------
        if c.get("closed_as"):
            for p in PHASES:
                if phase(c, p) not in ("pass", "na"):
                    errs.append(f"{t} I-9 닫혔는데 {p}={phase(c, p)}")
            errs += _closure_errs(c, t)
    return errs


def _freshness_errs(c, t):
    """증거 신선도(I-13 · evidence_rev 표지 케이스만). 옛 케이스는 빈 목록 — 증거 필드를 추측으로 채우지 않는다."""
    if not is_evidence_case(c):
        return _carry_errs(c, t)
    e = _carry_errs(c, t)
    rev = c.get("evidence_rev")
    if not (_nn_int(rev) and rev >= 1):
        e.append(f"{t} I-13 evidence_rev 불명: {rev!r} (정수 {EVIDENCE_REV} 이상)")
    if not _nn_int(c.get("fix_epoch")):
        e.append(f"{t} I-13 fix_epoch 불명: {c.get('fix_epoch')!r} (0 이상 정수)")
    ep = fix_epoch(c)
    for x in c.get("evidence", []):
        for key in ("epoch", "superseded_epoch"):
            xe = x.get(key)
            if xe is not None and not (_nn_int(xe) and xe <= ep):
                e.append(f"{t} I-13 {x.get('kind')} 증거의 {key}={xe!r} 가 지금 수정 회차({ep}) 밖이다")
        lw = x.get("late_before_why")
        if lw is not None and len(str(lw).strip()) < MIN_LATE_BEFORE_WHY:
            e.append(f"{t} I-13 B4 뒤에 건 «전» 증거({x.get('path')})의 사유가 짧다")
        if x.get("kind") in FIX_KINDS:
            # D1 — 수정 후 캡처·검증자 표는 등록 순간의 수정 내용 지문을 갖는다(add-evidence·supersede-evidence 가 적는다).
            who = x.get("path") or x.get("verifier_id")
            if not _fix_ok(x.get("fix")):
                e.append(f"{t} I-13 {x.get('kind')} 증거({who})에 등록 순간의 수정 내용 지문(fix)이 없거나 모양이 틀렸다 — "
                         "`add-evidence` 가 남긴다(patch_id 64자 16진 · patch_algo)")
            if "superseded_fix" in x and not _fix_ok(x["superseded_fix"]):
                e.append(f"{t} I-13 {x.get('kind')} 증거({who})의 교체 때 수정 내용 지문(superseded_fix) 모양이 틀렸다")
    if phase(c, "B4") == "pass":
        if not fresh_evidence(c, "after_capture"):
            e.append(f"{t} I-13 B4=pass 인데 지금 수정 회차({ep})의 수정 후 캡처가 없다 — 지난 회차 캡처는 지금 코드를 "
                     "증명하지 못한다. 고친 코드로 **새로** 찍은 캡처를 `add-evidence --kind after_capture` 로 건다(같은 경로에 "
                     "새로 찍었으면 `supersede-evidence`). 지난 회차 파일을 그대로 다시 걸면 거부된다")
        bound = [g for g in fresh_evidence(c, "gate")
                 if (g.get("bind") or {}).get("gate") or len((g.get("unbound_why") or "").strip()) >= MIN_UNBOUND_WHY]
        if not bound:
            e.append(f"{t} I-13 B4=pass 인데 지금 수정 회차({ep})의 결합된 게이트 증거가 없다 — "
                     "`qab gate_batch.py run --worktree <묶음 워크트리>` 뒤 `set-gate <id> GREEN --log …` 를 다시")
        if not re.fullmatch(r"[0-9a-f]{64}", str((c.get("scenarios") or {}).get("input_digest") or "")):
            e.append(f"{t} I-2 B4=pass 인데 시나리오 입력 고정 기록(scenarios.input_digest)이 없다 — "
                     "`set-scenarios <id> --path … --count … --input <input.json>`")
    if phase(c, "B5") == "pass":
        r = c["verify"]["rounds"]
        human = human_covers_round(c, r)
        if not human:
            # 사람 판단 종료·사람 예외가 이 라운드에 적혀 있으면 «고친 뒤 다시 검증» 도 그 판단이 대신한다(I-3 과 같다).
            last = history_of_round(c, r)
            if last is not None and last.get("epoch") != ep:
                e.append(f"{t} I-13 B5=pass 인데 마지막 라운드 {r} 은 수정 회차 {last.get('epoch')!r} 를 검증했다(지금 {ep}) — "
                         "고친 코드로 라운드를 다시 돈다")
            stale = sorted({x.get("verifier_id") for x in panel_votes(c, r) if x.get("epoch") != ep})
            if stale:
                e.append(f"{t} I-13 B5=pass 인데 마지막 라운드 {r} 의 표 {stale} 가 지금 수정 회차({ep})의 것이 아니다")
        if not isinstance(c.get("b5_seal"), dict):
            e.append(f"{t} I-13 B5=pass 인데 B5 봉인(b5_seal)이 없다 — `set-phase <id> B5 pass` 가 남긴다")
        else:
            # D1 — B5 봉인이 센 수정 내용(그 순간의 지금 지문)과 같은 «후» 가 있어야 한다. 표는 사람 판단이 대신하면 안 본다
            #   (위 회차 대조와 같다). 수정 후 캡처는 사람 판단이 대신하지 않는다.
            sref = {"patch_id": c["b5_seal"].get("patch_id"), "patch_algo": c["b5_seal"].get("patch_algo")}
            sp = str(sref["patch_id"] or "")[:12]
            caps = fresh_evidence(c, "after_capture")
            if caps and not any(fix_matches_carried(c, evidence_fix(x), sref) for x in caps):
                e.append(f"{t} I-13 B5=pass 인데 지금 회차 수정 후 캡처 가운데 B5 봉인의 수정 내용(지문 {sp})을 찍은 것이 없다 — "
                         "검증 뒤 코드가 바뀌었다(다른 케이스 재수정 등). 수정 후 캡처를 다시 찍는다")
            if not human:
                bad = sorted({v.get("verifier_id") for v in panel_votes(c, r) if not fix_matches_carried(c, evidence_fix(v), sref)})
                if bad:
                    e.append(f"{t} I-13 B5=pass 인데 마지막 라운드 {r} 의 표 {bad} 가 B5 봉인의 수정 내용(지문 {sp})을 검증하지 "
                             "않았다 — 검증 뒤 코드가 바뀌었다. B5 를 다시 돈다")
    seal = c.get("b5_seal")
    if seal is not None and not (isinstance(seal, dict) and all(
            isinstance(seal.get(k), str) and seal.get(k) for k in ("tree_digest", "head", "base_sha", "patch_id"))):
        e.append(f"{t} I-13 b5_seal 모양이 틀렸다(tree_digest·head·base_sha·patch_id): {seal!r}")
    for rs in c.get("reseals", []) or []:
        if not (isinstance(rs, dict) and isinstance(seal, dict) and (rs.get("patch_id") == seal.get("patch_id") or (
                rs.get("carried") is True and carried_to(c, seal.get("patch_id"), rs.get("patch_id"))))):
            e.append(f"{t} I-13 재봉인 기록의 수정 내용 지문이 B5 봉인과 다르다 — 재봉인은 수정 내용이 같거나 화면과 무관한 변경을 "
                     "이어받았을 때(b5_carries)만 생긴다")
    return e


def _findings_errs(c, t, case_ids=()):
    """남은 MEDIUM·LOW 의 누적(I-11 · findings_rev 표지 케이스만) — 라운드마다 개수 == 그 라운드에 서 있던 기록,
    해소 기록은 종류마다 근거가 있다. 옛 케이스는 빈 목록(옛 I-11 이 그대로 본다)."""
    if not is_findings_case(c):
        return []
    e = []
    frev = c.get("findings_rev")
    if not (_nn_int(frev) and frev >= 1):
        e.append(f"{t} I-11 findings_rev 불명: {frev!r} (정수 {FINDINGS_REV} 이상)")
    v = c.get("verify", {}) or {}
    rounds = v.get("rounds", 0) if _nn_int(v.get("rounds", 0)) else 0
    ids = set()
    for d in v.get("deferred", []) or []:
        if not isinstance(d, dict):
            e.append(f"{t} I-11 남은 발견 항목이 dict 가 아니다: {d!r}")
            continue
        did, st = d.get("id"), finding_status(d)
        where = f"{t} I-11 남은 발견 {did}"
        if did in ids:
            e.append(f"{where} id 가 겹친다")
        ids.add(did)
        if st not in FINDING_STATUSES:
            e.append(f"{where} 상태 불명: {st!r} ({'|'.join(FINDING_STATUSES)})")
            continue
        if d.get("promoted") and st != "promoted":
            e.append(f"{where} HIGH 로 옮긴 기록인데 상태가 {st!r} 다")
        lsr = d.get("last_seen_round")
        if lsr is not None and not (_nn_int(lsr) and isinstance(d.get("round"), int) and d["round"] <= lsr <= rounds):
            e.append(f"{where} last_seen_round={lsr!r} 가 발견 라운드({d.get('round')})~마지막 라운드({rounds}) 밖이다")
        res = d.get("resolved")
        if st == "open":
            if res is not None:
                e.append(f"{where} 열린 지적에 해소 기록이 붙어 있다 — 해소했으면 status 를 그 종류로 적는다")
            continue
        if st == "promoted":
            continue
        # escalated · fixed · withdrawn
        if not isinstance(res, dict):
            e.append(f"{where} 상태가 {st} 인데 해소 기록(resolved)이 없다 — `resolve-finding` 이 남긴다")
            continue
        if res.get("kind") != st:
            e.append(f"{where} 상태({st})와 해소 종류({res.get('kind')!r})가 다르다")
        rr, fr = res.get("round"), d.get("round")
        if not (_nn_int(rr) and isinstance(fr, int) and fr < rr <= rounds + 1):
            e.append(f"{where} 해소 라운드 {rr!r} 는 발견 라운드({fr}) 뒤이고 다음 라운드({rounds + 1}) 이하여야 한다")
        if not _is_ts(res.get("at")):
            e.append(f"{where} 해소 시각이 없다")
        ref, why = (res.get("ref") or "").strip(), (res.get("why") or "").strip()
        if not ref:
            e.append(f"{where} 해소 근거(ref)가 없다")
        if len(why) < (MIN_WITHDRAW_WHY if st == "withdrawn" else MIN_RESOLVE_WHY):
            e.append(f"{where} 해소 사유가 짧다({len(why)}자)")
        if st == "escalated" and (ref not in case_ids or ref == c.get("id")):
            e.append(f"{where} 올린 새 케이스 {ref!r} 가 원장에 없다(또는 자기 자신이다)")
        if st == "withdrawn" and not (res.get("by") or "").strip():
            e.append(f"{where} 철회를 판단한 검증자(by)가 없다")
    for h in verify_history(c):
        r = h.get("round") if isinstance(h, dict) else None
        if not _nn_int(r):
            continue
        for sev in DEFER_SEVERITIES:
            want = h.get(sev)
            if not _nn_int(want):
                continue
            got = standing_findings(c, r, sev)
            if len(got) != want:
                e.append(f"{t} I-11 라운드 {r} 의 {sev.upper()} 는 {want}건인데 그 라운드에 서 있던 기록은 {len(got)}건이다"
                         f"({_finding_list(got)}) — 개수만 적거나 해소 기록 없이 0 으로 적으면 지적이 사라진다")
    if history_of_round(c, rounds) is not None:
        for sev, cnt in zip(DEFER_SEVERITIES, open_medium_low(c)):
            got = standing_findings(c, rounds, sev)
            if len(got) != cnt:
                e.append(f"{t} I-11 마지막 라운드 {rounds} 에 남은 {sev.upper()} 가 {cnt}건으로 적혀 있는데 서 있는 기록은 "
                         f"{len(got)}건이다({_finding_list(got)})")
    return e


def _metrics_errs(c, t):
    """측정 필드(I-12). 값의 모양은 누구에게나 보고, «빠졌다» 는 새 레코드에만 묻는다.

    - 케이스 요건(책임 층·닫힌 시각·이력 완결)은 `metrics_rev` 표지가 있는 케이스만.
    - 라운드 요건(필드 모양)은 이력 한 줄 한 줄에 — 이력은 이 변경 뒤에 적은 라운드에만 생긴다.
    옛 케이스는 키가 없으니 아무것도 안 걸린다(null 로 읽는다).
    """
    e = []
    new = is_metrics_case(c)
    mrev = c.get("metrics_rev")
    if new and not (_nn_int(mrev) and mrev >= 1):
        e.append(f"{t} I-12 metrics_rev 불명: {mrev!r} (정수 {METRICS_REV} 이상)")

    layer = c.get("cause_layer")
    if layer is not None and layer not in CAUSE_LAYERS:
        e.append(f"{t} I-12 cause_layer 불명: {layer!r} ({'|'.join(CAUSE_LAYERS)})")
    if new and phase(c, "B3") == "pass" and layer is None:
        e.append(f"{t} I-12 B3=pass 인데 책임 층(cause_layer)이 없다 — "
                 "`set-cause-layer <id> <층>` 을 B3 통과 전에 적어라")

    closed_at = c.get("closed_at")
    if closed_at is not None:
        if not _is_ts(closed_at):
            e.append(f"{t} I-12 closed_at 형식이 아니다: {closed_at!r}")
        if c.get("status") != "closed":
            e.append(f"{t} I-12 closed_at 이 있는데 닫힌 케이스가 아니다(reopen 이 지워야 한다)")
    if new and c.get("status") == "closed" and closed_at is None:
        e.append(f"{t} I-12 닫혔는데 closed_at 이 없다 — `close` 가 찍는다(손으로 닫지 마라)")

    raw = c.get("verify", {}).get("history")
    if raw is not None and not isinstance(raw, list):
        e.append(f"{t} I-12 verify.history 는 목록이어야 한다")
        return e
    if new and raw is None:
        e.append(f"{t} I-12 verify.history 가 없다 — 새 케이스는 라운드마다 이력을 남긴다")
    rounds = c.get("verify", {}).get("rounds", 0)
    prev = 0
    for h in raw or []:
        if not isinstance(h, dict):
            e.append(f"{t} I-12 라운드 이력 항목이 dict 가 아니다: {h!r}")
            continue
        r = h.get("round")
        where = f"{t} I-12 라운드 이력({r!r})"
        if not (_nn_int(r) and r >= 1):
            e.append(f"{where} round 는 1 이상 정수여야 한다")
        elif r <= prev:
            e.append(f"{where} 순서가 뒤집혔거나 겹친다(앞 {prev})")
        elif r > rounds:
            e.append(f"{where} 가 verify.rounds={rounds} 보다 크다")
        if _nn_int(r):
            prev = max(prev, r)
        if not _is_ts(h.get("at")):
            e.append(f"{where} at 이 시각이 아니다: {h.get('at')!r}")
        if not isinstance(h.get("b5"), bool):
            e.append(f"{where} b5(B5 라운드였나)가 bool 이 아니다")
        if h.get("mode") not in VERIFY_MODES:
            e.append(f"{where} mode 불명: {h.get('mode')!r} ({'|'.join(VERIFY_MODES)})")
        for k in ("verifiers", "high", "medium", "low"):
            if not _nn_int(h.get(k)):
                e.append(f"{where} {k} 는 0 이상 정수여야 한다: {h.get(k)!r}")
        fb = h.get("found_by")
        if not isinstance(fb, dict):
            e.append(f"{where} found_by 는 dict 여야 한다(HIGH 0 이면 빈 dict)")
        else:
            bad = sorted(k for k in fb if k not in FOUND_BY)
            if bad:
                e.append(f"{where} found_by 에 모르는 주체 {bad} ({'|'.join(FOUND_BY)})")
            elif not all(_nn_int(v) for v in fb.values()):
                e.append(f"{where} found_by 값은 0 이상 정수여야 한다")
            elif _nn_int(h.get("high")) and sum(fb.values()) != h["high"]:
                e.append(f"{where} 발견 주체 합 {sum(fb.values())} 이 HIGH {h['high']} 와 다르다")
    if new:
        got = [h.get("round") for h in raw or [] if isinstance(h, dict)]
        if got != list(range(1, rounds + 1)):
            e.append(f"{t} I-12 라운드 이력이 빠졌다 — 라운드 {rounds} 개인데 이력은 {got} "
                     "(새 케이스는 모든 라운드를 `set-verify` 로 적는다)")
    return e


def _human_close_errs(c, t):
    """사람 판단 종료 기록이 «상한에서·누가·왜» 를 다 갖췄나(I-3b).

    옛 `verify_override`(종류 칸 없음)는 건드리지 않는다 — 그 칸이 있는 기록은 `verify-close` 만
    만든다. 손으로 종류만 적어 상한 전에 닫는 길과, 라운드 사실 없이 닫는 길을 여기서 막는다.
    """
    ov = c.get("verify_override")
    if not isinstance(ov, dict) or ov.get("kind") is None:
        return []
    if ov["kind"] != HUMAN_CLOSE:
        return [f"{t} I-3b verify_override.kind 불명: {ov['kind']!r} ({HUMAN_CLOSE})"]
    e = []
    if not (ov.get("who") or "").strip():
        e.append(f"{t} I-3b 사람 판단 종료에 누가(사용자 답 원문)가 없다")
    if len((ov.get("why") or "").strip()) < MIN_HUMAN_CLOSE_WHY:
        e.append(f"{t} I-3b 사람 판단 종료에 왜(라운드별 사실)가 {MIN_HUMAN_CLOSE_WHY}자 미만이다")
    b5 = ov.get("rounds_b5")
    if not (_nn_int(b5) and b5 >= MAX_VERIFY_ROUNDS):
        e.append(f"{t} I-3b 사람 판단 종료가 B5 {b5!r}라운드에서 적혔다 — "
                 f"상한({MAX_VERIFY_ROUNDS}) 전에는 닫지 않는다")
    done = ov.get("rounds_done")
    facts = ov.get("round_facts")
    if not (_nn_int(done) and isinstance(facts, list)
            and [f.get("round") for f in facts if isinstance(f, dict)] == list(range(1, done + 1))):
        e.append(f"{t} I-3b 사람 판단 종료에 라운드별 사실(round_facts)이 라운드마다 없다")
    return e


def _rule_errs(c, t):
    """검증 정책 표지(I-14 · verify_rule 케이스만). 표지 없는 케이스는 새 칸이 비어 있어야 한다(손으로 붙여 섞는 길을 막는다)."""
    e = []
    if not is_rule_case(c):
        for k in ("b5_analyses", "triage", "triage_seals"):
            if c.get(k):
                e.append(f"{t} I-14 {k} 는 검증 정책 표지(verify_rule) 케이스만 쓴다")
        return e
    if c.get("verify_rule") not in VERIFY_RULES:
        e.append(f"{t} I-14 verify_rule 불명: {c.get('verify_rule')!r} ({'|'.join(VERIFY_RULES)})")
    for k in ("metrics_rev", "findings_rev", "evidence_rev"):
        if c.get(k) is None:
            e.append(f"{t} I-14 검증 정책 표지 케이스에 {k} 표지가 없다 — `new` 가 함께 붙인다(표지만 손으로 붙이지 않는다)")
    if not isinstance(c.get("verify"), dict):
        return e
    # 정본 절 1 — 두 명 가운데 한 명만 결함이라고 해도 결함이다. HIGH 0 으로 적은 B5 라운드의 표는 전부 yes 여야 한다.
    for h in b5_history(c):
        if h.get("high") == 0:
            bad = sorted({str(v.get("verifier_id")) for v in panel_votes(c, h.get("round")) if v.get("core") != "yes"})
            if bad:
                e.append(f"{t} I-14 B5 라운드 {h.get('round')} 을 HIGH 0 으로 적었는데 표 {bad} 의 핵심 판정이 yes 가 아니다 — "
                         "두 명 가운데 한 명만 결함이라고 해도 결함이다(동수=결함). 그 라운드는 HIGH 로 적는다")
    # 원인 분석 기록(ack-analysis)
    raw = c.get("b5_analyses")
    if raw is not None and not isinstance(raw, list):
        e.append(f"{t} I-14 b5_analyses 는 목록이어야 한다")
        raw = []
    seen = set()
    for a in raw or []:
        if not isinstance(a, dict):
            e.append(f"{t} I-14 원인 분석 항목이 dict 가 아니다: {a!r}")
            continue
        k = a.get("b5_round")
        where = f"{t} I-14 원인 분석(B5 {k!r}라운드)"
        if k not in rule_failed_rounds(c):
            e.append(f"{where} 은 B5 {RULE_ANALYSIS_ROUND}라운드 이상에서 결함이 난 라운드에만 적는다")
        if k in seen:
            e.append(f"{where} 이 둘 이상이다 — 덮어쓰지 않는다")
        seen.add(k)
        if not (a.get("by") or "").strip():
            e.append(f"{where} 에 분석한 격리 에이전트(by)가 없다")
        cause = (a.get("cause") or "").strip()
        if len(cause) < MIN_ANALYSIS_CAUSE or not FILE_LINE_RE.search(cause):
            e.append(f"{where} 의 원인(cause)에 파일:라인 근거가 없거나 {MIN_ANALYSIS_CAUSE}자 미만이다")
        if type(a.get("policy_conflict")) is not bool:
            e.append(f"{where} 의 policy_conflict 는 bool 이어야 한다")
        elif a["policy_conflict"] and _block_of(c, a.get("block")) is None:
            e.append(f"{where} 이 정책 충돌인데 사용자에게 물은 ⛔({a.get('block')!r})가 원장에 없다")
        elif not a["policy_conflict"] and a.get("block") is not None:
            e.append(f"{where} 이 정책 충돌이 아닌데 ⛔ 를 가리킨다")
        if not _nn_int(a.get("rounds_done")) or not _is_ts(a.get("at")):
            e.append(f"{where} 에 적은 때(rounds_done·at)가 없다")
    esc = escalation_rounds(c)
    why = rule_analysis_gate(c)
    if why:
        failed = rule_failed_rounds(c)
        if phase(c, "B5") == "pass":
            # 정본 절 4 — verify-override 와 set-phase B5 pass 로 원인 분석을 건너뛰는 길을 막는다.
            e.append(f"{t} I-14 B5=pass 인데 B5 {failed[0]}라운드 결함 뒤의 원인 분석 조건을 못 채웠다 — {why}")
        elif len(b5_history(c)) > failed[0]:
            e.append(f"{t} I-14 B5 가 {esc}라운드인데 {failed[0]}라운드 뒤로 넘어가는 조건을 못 채웠다 — {why}")
    # 마무리 정리(add-triage)
    items = c.get("triage")
    if items is not None and not isinstance(items, list):
        e.append(f"{t} I-14 triage 는 목록이어야 한다")
        items = []
    defs = {d.get("id"): d for d in c["verify"].get("deferred") or [] if isinstance(d, dict)}
    ids, pairs, fixed_ids = set(), set(), set()
    for x in items or []:
        if not isinstance(x, dict):
            e.append(f"{t} I-14 마무리 정리 항목이 dict 가 아니다: {x!r}")
            continue
        tid = x.get("id")
        where = f"{t} I-14 마무리 정리 {tid}"
        if not re.fullmatch(r"TRI\d+", str(tid or "")) or tid in ids:
            e.append(f"{where} 의 id 가 TRI<n> 이 아니거나 겹친다")
        ids.add(tid)
        d = defs.get(x.get("finding"))
        if d is None:
            e.append(f"{where} 가 가리키는 지적({x.get('finding')!r})이 원장의 남은 발견에 없다")
        elif x.get("severity") != d.get("severity"):
            e.append(f"{where} 의 심각도({x.get('severity')!r})가 지적 {x.get('finding')} 의 심각도({d.get('severity')!r})와 다르다")
        if not (_nn_int(x.get("round")) and x["round"] >= 1):
            e.append(f"{where} 에 라운드가 없다")
        pair = (x.get("finding"), x.get("round"))
        if pair in pairs:
            e.append(f"{where} — 같은 라운드의 같은 지적에 항목이 둘 이상이다")
        pairs.add(pair)
        for k in ("detail", "how"):
            if len((x.get(k) or "").strip()) < MIN_FINDING_NOTE:
                e.append(f"{where} 의 {k} 가 {MIN_FINDING_NOTE}자 미만이다")
        bad_g = [k for k in TRIAGE_AXES if x.get(k) not in TRIAGE_GRADES]
        if bad_g:
            e.append(f"{where} 의 {bad_g} 등급이 {'|'.join(TRIAGE_GRADES)} 가 아니다")
        st = x.get("status")
        if st not in TRIAGE_STATUSES:
            e.append(f"{where} 의 상태 불명: {st!r} ({'|'.join(TRIAGE_STATUSES)})")
        rule = x.get("fix_rule")
        if rule not in TRIAGE_FIX_RULES:
            e.append(f"{where} 의 판정 기준(fix_rule) 불명: {rule!r} ({'|'.join(TRIAGE_FIX_RULES)})")
        elif (phase(c, "B5") == "pass" and x.get("round") == c["verify"].get("rounds")
              and (rule == TRIAGE_ONE_ROUND_RULE) != b5_closed_one_round(c)):
            # 1라운드로 마친 케이스는 MEDIUM 을 모두 고친다. 다른 기준으로 적어 MEDIUM 을 남기는 길과, 2라운드 이상 돈 케이스에
            #   이 기준을 붙이는 길을 둘 다 막는다(ONE_ROUND_MED_MAX 주석).
            e.append(f"{where} 의 판정 기준({rule})이 B5 종료 방식과 맞지 않는다. 1라운드로 마친 케이스만 {TRIAGE_ONE_ROUND_RULE} 를 쓴다")
        elif not bad_g:
            must = triage_must_fix(x, rule)
            if x.get("must_fix") is not must:
                e.append(f"{where} 의 must_fix={x.get('must_fix')!r} 가 판정({rule} → {must})과 다르다")
            if must and st == "reported":
                e.append(f"{where} 는 고쳐야 하는 항목({rule})인데 reported 로 남았다")
            if not must and st == "fixed":
                e.append(f"{where} 는 고칠 대상이 아닌 항목({rule})인데 fixed 로 적혔다 — 상태는 판정과 같아야 한다")
            if "overall" in x and x["overall"] != triage_overall(x):
                e.append(f"{where} 의 종합 등급({x.get('overall')!r})이 영향·난이도·시간에서 센 값({triage_overall(x)})과 다르다")
        if st == "fixed":
            fixed_ids.add(tid)
            if not (x.get("ref") or "").strip() or x.get("ref_kind") not in ("path", "commit", "card"):
                e.append(f"{where} 는 fixed 인데 고친 근거(ref · ref_kind=path|commit|card)가 없다")
            if (x.get("ref_kind") == "card") != (x.get("doc_card") is True):
                e.append(f"{where} 의 근거 종류(ref_kind={x.get('ref_kind')!r})와 카드 문서 표지(doc_card={x.get('doc_card')!r})가 "
                         "맞지 않는다 — 카드 문서 근거(card)는 `add-triage … --doc-card` 로 적은 항목만 갖는다")
            rg = x.get("range")
            if not (isinstance(rg, dict) and rg.get("match") == x.get("ref_kind")
                    and isinstance(rg.get("from_head"), str) and isinstance(rg.get("to_head"), str)):
                e.append(f"{where} 는 fixed 인데 근거가 봉인 구간 안에 있다는 기록(range)이 없다 — `add-triage` 가 남긴다")
        if not _is_ts(x.get("at")):
            e.append(f"{where} 에 적은 때(at)가 없다")
    seals = c.get("triage_seals")
    if seals is not None and not isinstance(seals, list):
        e.append(f"{t} I-14 triage_seals 는 목록이어야 한다")
        seals = []
    for s in seals or []:
        if not (isinstance(s, dict) and _HEX64.fullmatch(str(s.get("patch_id") or "")) and s.get("patch_algo")
                and isinstance(s.get("head"), str) and s.get("head") and isinstance(s.get("items"), list)
                and isinstance(s.get("from_head"), str) and isinstance(s.get("files"), list)
                and isinstance(s.get("unexplained_files"), list)):
            e.append(f"{t} I-14 마무리 정리 봉인 모양이 틀렸다(patch_id·patch_algo·head·from_head·items·files·unexplained_files): {s!r}")
            continue
        stray = [i for i in s["items"] if i not in fixed_ids]
        if stray:
            e.append(f"{t} I-14 마무리 정리 봉인이 fixed 가 아닌 항목 {stray} 를 덮는다고 적혀 있다")
    if phase(c, "B6") == "pass":
        e += [f"{t} I-14 B6=pass 인데 {p}" for p in triage_problems(c)]
    return e


def _closure_errs(c, t):
    """결말마다 요구되는 증거 — «아무 이유로 즉시 종료» 를 막는다."""
    e = []
    r = c["closed_as"]
    if r == "fixed":
        for p in PHASES:
            if phase(c, p) != "pass":
                e.append(f"{t} I-9 fixed 는 B1~B6 전부 pass 여야 한다({p}={phase(c, p)})")
    if r == "fixed_elsewhere":
        if not ev(c, "cause"):
            e.append(f"{t} I-9 fixed_elsewhere 는 «무엇이 원인이었나» 기록(cause)이 필요하다")
        notes = [x.get("note") or "" for x in c.get("evidence", []) if x.get("kind") == "log"]
        # ⚠️ 길이만 보면 아무 문장이나 통과한다. **어디서 고쳐졌는지**를 지목해야 한다 —
        #    커밋 sha(7자 이상) 또는 PR 번호. 이 결말은 캡처·검증 라운드를 면제받는 대신
        #    「그 수정이 저기 있다」는 포인터를 반드시 남긴다.
        import re as _re
        pointer = _re.compile(r"(#\d+|\b[0-9a-f]{7,40}\b)")
        if not any(len(n) >= 20 and pointer.search(n) for n in notes):
            e.append(f"{t} I-9 fixed_elsewhere 는 «어디서 고쳐졌고 왜 증거가 없나» 를 log 증거의"
                     " note 로 남겨야 한다 — **커밋 sha 나 PR 번호를 지목**해라(20자 이상)")
    if r == "server_side" and not ev(c, "probe"):
        e.append(f"{t} I-9 server_side 는 API 프로브 증거가 필요하다(추정 금지)")
    if r in ("not_a_defect", "wontfix") and not resolved_blocks(c):
        e.append(f"{t} I-9 {r} 는 사용자 동의(해소된 ⛔)가 필요하다 — 혼자 닫지 않는다")
    if r == "cannot_reproduce":
        if c["repro"]["attempts"] < MAX_REPRO_ATTEMPTS:
            e.append(f"{t} I-9 cannot_reproduce 는 시도 {MAX_REPRO_ATTEMPTS}회 기록이 필요하다")
        if not c["blocks"]:
            e.append(f"{t} I-9 cannot_reproduce 는 사용자에게 조건을 물은 기록이 필요하다")
    if r in NO_FIX_RESOLUTIONS and not ev(c, "capture"):
        e.append(f"{t} I-9 {r} 로 닫아도 화면 재현 캡처 1장은 필요하다"
                 " — 서버가 그 값을 줬다는 것과 화면이 그렇게 보인다는 것은 다른 사실이다")
    return e


# ---------------------------------------------------------------- route (pure)
def route_case(c):
    if c["status"] == "closed":
        return ("DONE", f"닫힘({c['closed_as']})")
    if c["status"] == "parked":
        return ("STOP", "케이스가 parked — 사람이 다시 열어야 한다")
    ob = open_blocks(c)
    if ob:
        return ("STOP", "⛔BLOCK 미해소: " + " / ".join(b["q"] for b in ob))
    if not c["repro"]["confirmed"] and c["repro"]["attempts"] >= MAX_REPRO_ATTEMPTS:
        return ("STOP", f"재현 {c['repro']['attempts']}회 실패 — 사람에게 조건 확인"
                        "(계정·기기·빌드·데이터·타이밍). 추측으로 고치지 마라")
    esc = escalation_rounds(c)
    if is_rule_case(c):
        # 검증 정책 표지 케이스 — 3라운드 HIGH 는 원인 분석, 4라운드 HIGH 는 사용자 보고로 멈춘다.
        stop = rule_b5_stop(c)
        if stop:
            return ("STOP", stop)
        tp = triage_problems(c)
        if tp and phase(c, "B6") not in ("pass", "na"):
            # B5 를 통과했고 마지막 라운드의 MEDIUM·LOW 정리가 남았다 — B6 전에 qa-defect-verify «마무리 정리» 절로.
            return ("ACTION", ("B5", PHASE_SKILL["B5"],
                               "B5 통과 — 마무리 정리가 남았다(정본 «라운드·종료·마무리 정리» 5~7): " + "; ".join(tp)))
    elif is_metrics_case(c):
        stop = b5_cap_stop(c)
        if stop:
            return ("STOP", stop)
    elif verify_cap_hit(c) and not override_clears_escalation(c):
        return ("STOP", f"B5 검증 {esc}라운드 — 에스컬레이션(스펙·하네스 문제 가능). "
                        "사람이 여기서 닫기로 했으면 `verify-close --who '<답 원문>' --why '<라운드별 사실>'`, "
                        "계속하기로 했으면 `verify-override --who … --why …`")
    for p in PHASES:
        if phase(c, p) in ("pass", "na"):
            continue
        return ("ACTION", (p, PHASE_SKILL[p], _why(c, p, phase(c, p))))
    return ("DONE", "B1~B6 통과 — `close` 로 결말을 봉인해라")


def verify_cap_hit(c):
    """B5 라운드 상한에 걸렸나(2~3회까지).

    새 케이스(metrics_rev)는 3라운드째에 통과 조건(b5_pass_problems)이나 검증자 조건(b5_verifier_problems)을
    하나라도 못 채웠으면 멈춘다 — 연속 클린을 채우려고 4라운드를 돌리지 않는다. 그 사이 둘 다 채웠으면 멈추지
    않고 B5 통과로 보낸다. 검증자 조건을 빼고 보면 만장일치만 깨진 3라운드가 멈추지 않고 «표를 더 걸어라» 를
    되풀이했다.
    ⚠️ 옛 케이스(표지 없음)는 예전 규칙(상한을 **넘으면** STOP)을 그대로 쓴다. 다른 세션이 옛 도구로
       시작한 케이스가 이 판을 만나 갑자기 다른 규칙으로 멈추지 않게 하려는 것이다.
    """
    esc = escalation_rounds(c)
    if is_metrics_case(c):
        return esc >= MAX_VERIFY_ROUNDS and bool(b5_pass_problems(c) or b5_verifier_problems(c))
    return esc > MAX_VERIFY_ROUNDS


def b5_cap_stop(c):
    """새 케이스를 B5 상한에서 사람에게 넘겨야 하나 — 넘겨야 하면 STOP 사유, 아니면 None(순수).

    ① 상한(3라운드)에서 통과 조건이든 검증자 조건이든 하나라도 못 채웠으면 멈춘다(verify_cap_hit).
    ② 검증자 조건(라운드마다 격리 검증자 정족수 · 마지막 라운드 핵심 판정 만장일치)은 그 라운드에서는 표를 더
       걸어도 안 풀리고, 사람 판단 종료도 대신하지 않는다. 그래서 그때는 `verify-close` 를 권하지 않고
       `park`·`verify-override` 만 권한다. 예전엔 이 경우 멈추지 않고 «표를 add-evidence 로 건다» 를 되풀이했고,
       안내대로 닫아도 B5 통과가 I-3 으로 거부됐다.
    ③ 사람 판단 종료 뒤에도 검증자 조건이 깨져 있으면 B5 통과를 안내하지 않고 멈춘다(통과가 거부되므로).
    """
    if phase(c, "B5") in ("pass", "na"):
        return None
    esc = escalation_rounds(c)
    ov = c.get("verify_override") or {}
    cleared = override_clears_escalation(c)
    vp = b5_verifier_problems(c)
    if ov.get("kind") == HUMAN_CLOSE and cleared:
        if not vp:
            return None
        return ("B5 를 사람 판단으로 닫았지만 검증자 조건을 못 채워 B5 를 통과시킬 수 없다(" + "; ".join(vp) + ") — "
                "사람 판단 종료는 통과 조건만 대신한다. 미루면 `park`, 그래도 더 돌리기로 하면 "
                "`verify-override --who … --why …` 를 적고 다음 라운드를 돈다")
    if cleared or not verify_cap_hit(c):
        return None
    pp = b5_pass_problems(c)
    head = f"B5 검증 {esc}라운드 — 상한({MAX_VERIFY_ROUNDS})에 닿았는데 "
    if vp:
        return (head + f"검증자 조건을 못 채웠다({'; '.join(vp + pp)}). 라운드 상한에 따라 4라운드를 돌리지 않는다. "
                "그 라운드의 판정은 표를 더 걸어도 안 바뀌고, 사람 판단 종료(`verify-close`)는 통과 조건만 "
                "대신해서 이 경우엔 닫을 수 없다 — 사람에게 묻고, 미루면 `park`, 그래도 더 돌리기로 하면 "
                "`verify-override --who … --why …` 를 적고 4라운드째를 돈다")
    return (head + f"통과 조건을 못 채웠다({'; '.join(pp)}). 라운드 상한에 따라 4라운드를 돌리지 않는다 — "
            "사람에게 묻고, 닫기로 하면 `verify-close --who '<답 원문>' --why '<라운드별 사실>'`, "
            "미루면 `park`, 그래도 더 돌리기로 하면 `verify-override --who … --why …`")


def override_clears_escalation(c):
    """사람이 「수렴 전에 멈추기로」 결정했으면 그 뒤로는 에스컬레이션이 안 막는다.

    ⚠️ 이게 없으면 문서가 제시한 유일한 처방이 **막다른 길**이다 — `verify-override` 는
       `verify_override` 를 적기만 하고 라운드를 되돌리는 명령이 없어서, 사람이 「계속한다」고
       결정한 케이스를 `route`·`batch-candidates` 가 영원히 STOP 으로 되던졌다.
    ⚠️ 그렇다고 영구 면제는 아니다 — 예외를 적은 **뒤에 새 라운드가 돌면 다시 막힌다.**
       한 번의 예외가 에스컬레이션을 통째로 끄면 그건 상수를 낮춘 것과 같다.
    """
    ov = c.get("verify_override")
    if not (ov and ov.get("who") and ov.get("why")):
        return False
    return c["verify"]["rounds"] <= ov.get("rounds_done", -1)


def escalation_rounds(c):
    """에스컬레이션이 세는 것은 **B5 런타임 검증** 라운드뿐이다.

    B4 안에서 돌린 적대검증도 같은 `verify.rounds` 를 올린다. 둘을 같이 세면 «고치기 전에
    꼼꼼히 본 케이스» 가 B5 를 한 번도 안 돌고 영구 STOP 이 된다 — 실제로
    한 케이스는 `rounds 4 / B5 unknown / 검증증거 4건이 전부 B4 pass
    이전 시각` 인데 route 가 「검증 4라운드」로 막았다. 라운드를 되돌리는 명령이 없어
    `verify-override`(사람 who/why) 말고는 빠져나갈 길이 없었다.
    """
    v = c["verify"]
    if "rounds_b5" in v:
        return v["rounds_b5"]
    # 스탬프 이전 데이터 — B5 를 한 번도 건드린 적이 없으면 그 라운드들은 B4 것이다.
    # (건드린 적이 있으면 보수적으로 전부 센다 — 살아 있던 에스컬레이션을 풀지 않는다.)
    return v["rounds"] if c["phases"]["B5"]["at"] else 0


def _why(c, p, st):
    ov = c.get("verify_override") or {}
    if p == "B5" and ov.get("kind") == HUMAN_CLOSE and override_clears_escalation(c):
        # 사람이 상한에서 닫았다 — «이어서» 라고 쓰면 라운드를 하나 더 돌게 된다(그게 막으려던 것이다).
        return (f"B5 사람 판단 종료가 기록됐다({ov.get('at')}) — 라운드를 더 돌리지 말고 "
                f"`set-phase {c['id']} B5 pass`")
    if p == "B5" and is_metrics_case(c):
        policy = verifier_policy_text(c, c["verify"]["rounds"] + 1)
        probs = [] if b5_pass_waived(c) else b5_pass_problems(c)
        vprobs = b5_verifier_problems(c)
        if not probs and vprobs and last_round_split(c):
            how = (f"실빌드 기기 {policy}(`--mode device`)" if next_b5_mode(c) == "device"
                   else f"기기 없이 코드·캡처를 정독하는 {policy}(`--mode code_capture`)으로 채워도 된다")
            return (f"B5 라운드 {c['verify']['rounds'] + 1} — 마지막 라운드 핵심 판정이 만장일치가 아니다"
                    f"({'; '.join(vprobs)}). 그 라운드의 판정은 표를 더 걸어도 안 바뀐다 — 다음 라운드는 {how}")
        if not probs and vprobs:
            return (f"B5 라운드 구성은 채웠는데 검증자 증거가 모자라다({'; '.join(vprobs)}) — "
                    "그 라운드의 표를 `add-evidence --kind verifier --round <n> --verifier-id … --core …` 로 건다")
        if not probs:
            tail = ""
            one = is_rule_case(c) and not one_round_close_problems(c)
            if one:
                tail = (f": 1라운드 종료(HIGH 0 · MEDIUM {open_medium_low(c)[0]}건 ≤ {ONE_ROUND_MED_MAX}). 통과 뒤 마무리 정리에서 "
                        "MEDIUM 은 모두 고치고, 고친 뒤에는 게이트만 다시 초록으로 만든다(검증을 다시 돌리지 않는다)")
            elif is_rule_case(c) and sum(open_medium_low(c)):
                tail = (f" — 통과 뒤 마지막 라운드의 MEDIUM·LOW {sum(open_medium_low(c))}건을 마무리 정리한다"
                        f"(`add-triage {c['id']} <DEF id> …`, qa-defect-verify «마무리 정리»)")
            return (f"B5 통과 조건을 채웠다(마지막 라운드 클린 · B5 {len(b5_history(c))}라운드 · 기기 라운드 있음 · "
                    f"라운드마다 {policy} 만장일치) — `set-phase {c['id']} B5 pass`" + tail)
        # (1라운드 종료를 못 받은 이유는 b5_pass_problems 의 «B5 라운드가 1개다» 문장 끝에 붙는다)
        how = (f"실빌드 기기 {policy}(`--mode device`)" if next_b5_mode(c) == "device"
               else f"기기 없이 코드·캡처를 정독하는 {policy}(`--mode code_capture`)으로 채워도 된다")
        return f"B5 라운드 {c['verify']['rounds'] + 1} — 다음 라운드는 {how} (남은 조건: {'; '.join(probs)})"
    base = f"{p} {'진행 중 — 이어서' if st == 'wip' else '미착수'}"
    if p == "B2" and c["repro"]["attempts"]:
        base += f" (시도 {c['repro']['attempts']}회, 성공 {c['repro']['successes']}회)"
    if p == "B5" and c["verify"]["rounds"]:
        esc = escalation_rounds(c)
        extra = "" if esc == c["verify"]["rounds"] else f" 중 B5 {esc}"
        base += (f" (라운드 {c['verify']['rounds']}{extra}, "
                 f"HIGH무발견연속 {c['verify']['clean_streak']})")
    if p == "B6":
        if "verify_policy" in c:
            base += " (검증자 승인 정책을 보고서에 그대로 실어라: " + json.dumps(c["verify_policy"], ensure_ascii=False, sort_keys=True) + ")"
        if ov:
            base += " (사람 검증 예외를 보고서에 그대로 실어라: " + json.dumps(ov, ensure_ascii=False, sort_keys=True) + ")"
        if b5_carries(c):
            # B5 이어받기(B5_CARRY_WHERE 주석): 검증 뒤 바뀐 파일과 판정을 보고서에 싣는다.
            base += (f" (B5 이어받기 {len(b5_carries(c))}건: 검증 뒤 바뀐 파일과 «화면과 무관» 판정을 보고서에 실어라: "
                     + "; ".join(", ".join(x['paths'][:4]) for x in b5_carries(c)) + ")")
        om, ol = open_medium_low(c)
        if om or ol:
            # HIGH 로 수렴해 넘어온 케이스다. 남은 것을 보고서가 실어야 B6 가 통과한다(I-11).
            base += f" (남은 MEDIUM {om}·LOW {ol} — 보고서에 그대로 실어라)"
        if is_rule_case(c):
            cur = triage_items(c, c["verify"]["rounds"])
            rep = [t.get("id") for t in cur if t.get("status") == "reported"]
            fixed = [t.get("id") for t in cur if t.get("status") == "fixed"]
            if rep or fixed:
                # 보고서 증거 게이트 R14 가 남긴 항목의 상세·고치는 방법을, R13 이 고친 항목의 근거를 본문에서 찾는다.
                base += (f" (마무리 정리 — 남긴 항목 {rep or '없음'} 의 상세·고치는 방법·영향·난이도·시간, "
                         f"고친 항목 {fixed or '없음'} 의 근거를 보고서에 실어라)")
    return base


# ---------------------------------------------------------------- render
def render(state):
    out = ["# QA 케이스 진행판 (생성물 — 손편집 금지, `qa_case.py render`)", "",
           "| case | 기능 | B1 | B2 | B3 | B4 | B5 | B6 | gate | 재현 | ⛔ | 다음 |",
           "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    mark = {"pass": "✅", "wip": "🔄", "unknown": "·", "na": "—"}
    for c in state.get("cases", []):
        kind, payload = route_case(c)
        nxt = {"DONE": "완료", "STOP": "⛔ 사람"}.get(kind) or payload[1]
        cells = " | ".join(mark[phase(c, p)] for p in PHASES)
        r = c["repro"]
        rep = f"{r['successes']}/{r['attempts']}" if r["attempts"] else "·"
        out.append(f"| `{c['id']}` | {c['feature']} | {cells} | {c['gate']} | {rep} "
                   f"| {len(open_blocks(c))} | {nxt} |")
    out.append("")
    for c in state.get("cases", []):
        if c.get("verify_override"):
            out.append(f"- `{c['id']}` 사람 검증 예외: " + json.dumps(c["verify_override"], ensure_ascii=False, sort_keys=True))
        if "verify_policy" in c:
            out.append(f"- `{c['id']}` 검증자 승인 정책: " + json.dumps(c["verify_policy"], ensure_ascii=False, sort_keys=True))
        for an in c.get("b5_analyses") or []:
            if isinstance(an, dict):
                out.append(f"- `{c['id']}` B5 {an.get('b5_round')}라운드 원인 분석: "
                           + json.dumps(an, ensure_ascii=False, sort_keys=True))
        if c["status"] == "closed":
            continue
        exp = c["expected"]
        out += [f"## `{c['id']}` — {c['title']}",
                f"- 신고 원문: {c['reported']['raw']}",
                f"- 기대동작: {exp['text'] or '(미기재)'} — 출처 `{exp['source']}` {exp['ref'] or ''}",
                f"- 재현 레시피: {c['repro']['recipe'] or '(미확정)'}"]
        out += [f"- ⛔ {b['q']}" for b in open_blocks(c)]
        out.append("")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- mutation infra
def _touch(c, p, st, note=""):
    c["phases"][p] = {"state": st, "at": now(), "note": note}


def _invalidate_after(c, p):
    for q in PHASES[PHASES.index(p) + 1:]:
        if phase(c, q) == "pass":
            if q == "B4":
                _bump_epoch(c, f"{p} 되돌림으로 B4 무효화")
            _touch(c, q, "unknown", f"{p} 되돌림으로 무효화")


def commit(state, path):
    errs = validate(state)
    if errs:
        print("[qa_case] ✗ 불변식 위반 — 파일을 바꾸지 않았다:", file=sys.stderr)
        for e in errs:
            print("   " + e, file=sys.stderr)
        sys.exit(1)
    save(state, path)
    # 원장과 뷰 사이에서 죽으면 뷰만 낡는다 — `render --check` 가 잡고 `render` 한 번으로 돌아온다.
    _test_crash("after_ledger", path)
    view = os.path.join(os.path.dirname(path) or ".", "cases-status.md")
    _atomic_write(view, render(state).encode("utf-8"))
    print("[qa_case] ✓ 기록됨")


# ---------------------------------------------------------------- commands
def cmd_new(a, state):
    """신고를 케이스로 앉힌다.

    ⚠️ **`--branch` 는 선택이다.** 접수 시점엔 어느 브랜치로 갈지 모르는 게
      보통이라 예전엔 자리표시자 `dev` 를 넣었는데, `dev` 는 늘
      `origin/dev` 의 조상이라 `branch_already_merged` 가 **전 건에 ⚠️** 를 달아 진짜 신호가
      묻혔다. 이제 비워 두고, 묶음이 정해질 때 0b 가 `set-branch` 로 박는다.
    ⚠️ 주면 **이름을 검사한다.** 여태 `new` 는 아무 문자열이나 받았고(`set-branch` 만 검사했다)
      오타 난 이름이 원장에 앉아 있다가 한참 뒤 워크트리 생성·머지에서 터졌다.
    """
    if any(c["id"] == a.id for c in state["cases"]):
        die(f"이미 있는 케이스: {a.id}")
    if len(a.raw.strip()) < 5:
        die("신고 원문이 너무 짧다 — 요약하지 말고 QA 가 말한 문장을 그대로 넣어라")
    branch = None
    if a.branch is not None:
        try:
            branch = _check_branch_name(a.branch)
        except ValueError as exc:
            die(str(exc))
    case = blank_case(a.id, a.title, a.feature, branch, a.raw, kind=a.kind or DEFAULT_CASE_KIND)
    _stamp_new_case(case)
    recur = getattr(a, "recur_of", None)
    if recur is not None:
        problem = mark_recur(state["cases"], case, recur)
        if problem:
            die(problem)
    elif any(c.get("recur_of") and c.get("feature") == a.feature for c in state["cases"]):
        # 같은 기능에 «닫힌 뒤 같은 증상 재발» 케이스가 이미 있으면 그 기능의 재라운드는 기기 판정 2명이다(REROUND_RULE 주석).
        case["reround_device_min"] = REROUND_DEVICE_RECUR
    state["cases"].append(case)
    commit(state, a.file)


def _stamp_new_case(case):
    """`new` 가 만드는 케이스에만 붙이는 표지 — 이 표지가 있는 케이스만 새 요건을 받는다(METRICS_REV 주석과 같은 이유).
    blank_case 에 넣지 않는 이유: 자기검증의 «옛 모양» 케이스(_ok_case)가 blank_case 에서 나온다."""
    case["findings_rev"] = FINDINGS_REV
    case["evidence_rev"] = EVIDENCE_REV
    case["fix_epoch"] = 0
    case["verify_rule"] = VERIFY_RULE          # 검증 정책(VERIFY_RULE 주석) — 이 표지가 있는 케이스만 새 규칙을 받는다
    case["ac_trace"] = AC_TRACE                # 기대 동작 대조(AC_TRACE 주석)
    case["reround_rule"] = REROUND_RULE        # 재라운드 인원(REROUND_RULE 주석)
    return case


def mark_recur(cases, case, old_id):
    """case 를 «닫힌 old_id 와 같은 증상 재발» 로 적고, 같은 기능의 열린 표지 케이스까지 재라운드 기기 판정을 2명으로 올린다.
    문제가 있으면 그 문장을, 없으면 None 을 돌려준다(REROUND_RULE 주석)."""
    old = next((c for c in cases if c["id"] == old_id), None)
    if old is None:
        return f"재발 원본 케이스가 원장에 없다: {old_id}"
    if old is case:
        return "자기 자신을 재발 원본으로 적을 수 없다"
    if old.get("feature") != case.get("feature"):
        return (f"재발 원본은 같은 기능의 케이스여야 한다: {old_id} 는 {old.get('feature')!r}, "
                f"이 케이스는 {case.get('feature')!r}")
    if old.get("status") != "closed":
        return f"재발 원본 {old_id} 이 아직 닫히지 않았다(status={old.get('status')!r}) — 열린 케이스와 같은 증상이면 그 케이스에 붙인다"
    case["recur_of"] = old_id
    for c in list(cases) + [case]:
        if c.get("feature") == case.get("feature") and c.get("reround_rule") == REROUND_RULE and c.get("status") != "closed":
            c["reround_device_min"] = REROUND_DEVICE_RECUR
    return None


def cmd_set_recur(a, state):
    """B1 이 «닫힌 같은 기능 케이스와 같은 증상» 으로 판정했을 때 접수 뒤에 재발 표시를 단다(손편집 대신 문)."""
    case = find(state, a.id)
    problem = mark_recur(state["cases"], case, a.of)
    if problem:
        die(problem)
    commit(state, a.file)


def cmd_set_kind(a, state):
    """접수 뒤에 종류가 갈릴 때 바꿔 적는다(B1 이 「이건 결함이 아니라 시안 변경이다」로 판정).

    ⚠️ 손편집 대신 문을 내는 이유는 `set-branch` 와 같다 — 원장을 에디터로 열면 이 파일이 세우는
      모든 검사를 한 번에 건너뛴다.
    ⚠️ **조이는 방향은 저절로 막힌다.** `commit` 이 뒤에 `validate` 를 돌리므로, 이미 B2=pass 인
      `asset` 케이스를 `defect` 로 되돌리면 재현 1회/대조군 형식이 그 자리에서 거부된다.
    """
    c = find(state, a.case)
    c["kind"] = a.kind
    commit(state, a.file)


# git 이 ref 로 거부하는 것들(`git check-ref-format` 의 실무 부분집합). 여기서 안 막으면
# 오타 난 브랜치명이 원장에 앉아 있다가 **한참 뒤** 워크트리 생성·머지에서 터진다 —
# 그때는 원인이 원장이라는 게 안 보인다. git 을 부르지 않는 순수 검사라 selftest 가 그대로 태운다.
_BRANCH_BAD_SUBSTR = ("..", "@{", "//", "\\", "~", "^", ":", "?", "*", "[", " ", "\t")


def _check_branch_name(name):
    n = (name or "").strip()
    if not n:
        raise ValueError("브랜치명이 비었다")
    if n != (name or ""):
        raise ValueError(f"앞뒤 공백이 붙어 있다: {name!r}")
    for bad in _BRANCH_BAD_SUBSTR:
        if bad in n:
            raise ValueError(f"git 이 못 받는 문자가 들어 있다({bad!r}): {n}")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in n):
        raise ValueError(f"제어문자가 들어 있다: {n!r}")
    if n.startswith(("-", "/")) or n.endswith(("/", ".")) or n.endswith(".lock") or n == "@":
        raise ValueError(f"git ref 로 못 쓰는 모양이다: {n}")
    return n


def cmd_set_branch(a, state):
    """케이스가 어느 브랜치에서 고쳐지는지 바꿔 기록한다.

    여태 `branch` 는 `new` 에서 한 번만 받았다. 그런데 신고를 접수하는 시점(B1 이전)엔 어느
    브랜치로 갈지 모르는 게 보통이라 대개 `dev` 로 접수되고,
    묶음·워크트리가 정해진 뒤에 고칠 길이 없어 **원장을 손으로 여는** 수밖에 없었다.
    손편집은 이 파일이 세우는 모든 검사를 한 번에 건너뛴다 — 그래서 문을 낸다.
    """
    c = find(state, a.case)
    try:
        c["branch"] = _check_branch_name(a.branch)
    except ValueError as exc:
        die(str(exc))
    commit(state, a.file)


def _check_expected_ref(source, ref):
    """지어낸 근거를 막는다 — 파일 기반 출처는 실재를 확인한다."""
    if source in ("code", "spec", "origin_app"):
        m = FILE_LINE_RE.search(ref)
        path = m.group(1) if m else ref.split()[0].split("§")[0].split("#")[0]
        cands = [path, os.path.join(ROOT, path)]
        if source == "origin_app":
            cands.append(os.path.join(os.path.dirname(ROOT), "origin-app", path))
        if not any(os.path.exists(p) for p in cands):
            die(f"기대동작 근거가 실재하지 않는다: {path}\n"
                "   → 실재하는 파일·스펙을 가리키거나, 근거가 없으면 add-block 으로 사람에게 물어라")
        if m:
            full = next(p for p in cands if os.path.exists(p))
            n = sum(1 for _ in open(full, encoding="utf-8", errors="replace"))
            if int(m.group(2)) > n:
                die(f"기대동작 근거 라인이 파일 범위를 벗어난다: {ref} (파일 {n}줄)")
    elif source == "figma" and not FIGMA_REF_RE.search(ref):
        die(f"figma 근거는 node-id 여야 한다(예 123:456): {ref!r}")
    elif source == "user" and len(ref.strip()) < 5:
        die("user 근거는 사용자가 말한 문장을 그대로 적어라")


def cmd_set_expected(a, state):
    _check_expected_ref(a.source, a.ref)
    find(state, a.case)["expected"] = {"source": a.source, "ref": a.ref, "text": a.text}
    commit(state, a.file)


def cmd_set_phase(a, state):
    _AFTER_COMMIT.clear()
    c = find(state, a.case)
    if a.state == "na":
        die("na 는 손으로 못 준다 — `set-resolution <고치지 않는 결말>` 이 B3~B5 를 na 로 만든다"
            "(`server_side` 는 프로브 증거가 있으면 B2 까지)")
    if a.state in ("wip", "unknown"):
        if a.phase == "B4" and phase(c, "B4") == "pass":
            _bump_epoch(c, f"set-phase B4 {a.state}")
        _invalidate_after(c, a.phase)
    warn = None
    if a.state == "pass":
        _preflight_pass(c, a.phase)
        if a.phase == "B5" and is_evidence_case(c):
            _seal_b5(c)
        if a.phase == "B6" and is_evidence_case(c):
            warn = seal_drift_warning(c)
    _touch(c, a.phase, a.state, a.note or "")
    commit(state, a.file)
    while _AFTER_COMMIT:
        print(_AFTER_COMMIT.pop(0))
    if warn:
        print(warn)


def _seal_b5(c):
    """표지 케이스가 B5 를 통과하는 순간의 봉인. 못 세면 통과시키지 않는다(fail-closed) — 봉인 없는 B5 통과는
    뒤의 재봉인이 «수정 내용이 그대로인가» 를 확인할 기준이 없다는 뜻이다."""
    seal = seal_now(ROOT)
    missing = [k for k in ("tree_digest", "head", "base_sha", "patch_id") if not seal.get(k)]
    if missing:
        die(f"B5 봉인을 세지 못했다({', '.join(missing)} 없음) — 이 트리({ROOT})가 케이스 브랜치에 서 있고 "
            f"{seal['base_ref']} 가 있어야 한다(`git -C <묶음 워크트리> fetch origin` 뒤 그 트리의 qa_case.py 로 다시)")
    old = c.get("b5_seal")
    if isinstance(old, dict):
        prev = effective_seal(c) or old
        if prev.get("patch_algo") != PATCH_ALGO or prev.get("patch_id") != seal["patch_id"]:
            die(f"B5 를 다시 통과시키려는데 수정 내용이 지난 B5 봉인과 다르다(수정 내용 지문 {str(prev.get('patch_id'))[:12]} → "
                f"{seal['patch_id'][:12]}) — 고친 코드는 다시 검증해야 한다. `set-phase {c['id']} B4 wip` 로 되돌린 뒤 "
                "게이트·수정 후 캡처·B5 라운드를 다시 돈다")
        rec = {"seal": old, "reseals": c.pop("reseals", []), "retired_at": now(), "why": "B5 재통과"}
        tseals = c.pop("triage_seals", None)
        if tseals:
            rec["triage_seals"] = tseals
        c.setdefault("b5_seal_history", []).append(rec)
    seal["branch_check"] = branch_check(c)[0]      # 어느 트리에서 봉인했나(D2) — 대조를 건너뛰었으면 그 사유도 남는다
    c["b5_seal"] = seal


def cmd_verify_policy(a, state):
    """사용자 승인 정족수를 다음 라운드부터 기록한다. 기존 라운드는 고치지 않는다."""
    c = find(state, a.case)
    if c["status"] == "closed":
        die("닫힌 케이스다 — 다시 다루려면 `reopen`")
    if "verify_policy" in c:
        die("이미 검증자 승인 정책이 있다 — 승인 기록을 덮어쓰지 않는다")
    if a.from_round != c["verify"]["rounds"] + 1:
        die("--from-round 는 다음 라운드여야 한다 — 완료 라운드에 소급 적용하지 않는다")
    c["verify_policy"] = {"minimum": a.minimum, "allow_codex": a.allow_codex,
                          "from_round": a.from_round, "approval": a.approval,
                          "approved_at": now(), "rounds_done": c["verify"]["rounds"]}
    commit(state, a.file)


def cmd_verify_override(a, state):
    """수렴 미달·명시 인원/Codex 정책을 사람이 승인한다 — 전역 상수는 그대로다.

    ⚠️ 이건 «검증을 통과했다» 가 **아니다.** «검증이 수렴하기 전에 사람이 멈추기로 했다» 는
      기록이고, 그래서 who·why 가 필수다. B6 보고서가 이 사실을 실어야 한다.
    ⚠️ 라운드를 손으로 «클린» 이라고 적는 길은 여전히 막혀 있다(`set-verify` 는 실제 기록만 받는다).
      돌리지 않은 검증을 돌렸다고 적는 것과, 덜 돌린 채 멈췄다고 적는 것은 다르다.
    --min-verifiers/--allow-codex 는 명시한 경우에만 저장한다. 생략하면 기본 정책으로 돌아간다.
    """
    c = find(state, a.case)
    v = c["verify"]
    c["verify_override"] = {
        "who": a.who, "why": a.why,
        "at": now(),
        "rounds_done": v["rounds"], "clean_streak": v["clean_streak"],
        "required_clean_streak": REQUIRED_CLEAN_STREAK,
    }
    if a.min_verifiers is not None:
        c["verify_override"]["min_verifiers"] = a.min_verifiers
    if a.allow_codex:
        c["verify_override"]["allow_codex"] = True
    commit(state, a.file)


def round_facts(c):
    """라운드별 사실 — 사람 판단 종료가 «왜» 와 함께 그대로 싣는다(순수).

    이력이 있는 라운드는 이력에서(방식·HIGH·MEDIUM·LOW·발견 주체), 이 변경 전 라운드는 걸린
    검증자 증거에서(인원·핵심 판정) 센다. 이력이 없는 칸은 None 이다 — 지어내지 않는다.
    """
    out = []
    for r in range(1, c["verify"]["rounds"] + 1):
        votes = [e for e in ev(c, "verifier") if e.get("round") == r]
        h = history_of_round(c, r) or {}
        core = collections.Counter(e.get("core") for e in votes)
        out.append({"round": r, "b5": h.get("b5"), "mode": h.get("mode"),
                    "verifiers": h.get("verifiers", len({e.get("verifier_id") for e in votes})),
                    "high": h.get("high"), "medium": h.get("medium"), "low": h.get("low"),
                    "found_by": h.get("found_by"),
                    "core": {k: core[k] for k in ("yes", "no", "unsure") if core[k]}})
    return out


def cmd_verify_close(a, state):
    """B5 를 **사람 판단으로 닫는다** — 상한(MAX_VERIFY_ROUNDS)에 닿은 뒤에만 여는 정식 전이.

    ⚠️ «검증을 통과했다» 가 아니다. «상한에서 사람이 그만 돌리기로 했다» 는 기록이고, 그래서
      누가(사용자 답 원문)·왜(라운드별 사실)를 필수로 받고 라운드별 사실을 원장이 직접 붙인다.
      B6 보고서가 이걸 그대로 싣는다. 이 뒤의 B5 통과는 예전 `verify-override` 와 같은 길이다 —
      핵심 판정 만장일치·검증자 정족수는 그대로 요구하고, 연속 클린 2회만 사람 판단이 대신한다.
    ⚠️ 상한 전에는 열지 않는다. 그 전에 멈춰야 하면 이유를 남기는 `verify-override` 를 쓴다.
    ⚠️ 검증자 조건(verifier_blockers)을 못 채웠으면 닫지 않는다 — 닫아도 B5 통과가 I-3 으로 거부되는데, 예전엔
      받아 놓고 라우터가 «B5 pass» 를 안내해 같은 거부를 되풀이했다.
    """
    c = find(state, a.case)
    if c["status"] == "closed":
        die("닫힌 케이스다 — 다시 다루려면 `reopen`")
    if phase(c, "B5") == "pass":
        die("B5 가 이미 통과했다 — 사람 판단 종료가 필요 없다")
    esc = escalation_rounds(c)
    if esc < MAX_VERIFY_ROUNDS:
        die(f"B5 가 {esc}라운드다 — 사람 판단 종료는 상한({MAX_VERIFY_ROUNDS}라운드)에 닿은 뒤에만 연다. "
            "그 전에는 라운드를 더 돌리고, 꼭 멈춰야 하면 `verify-override --who … --why …`")
    if is_rule_case(c):
        # 정본 절 4 — 3라운드에도 HIGH 면 원인 분석이 먼저다(정책 충돌이면 그 ⛔ 의 답까지). 분석 없이 닫지 않는다.
        why = rule_analysis_gate(c)
        if why:
            die("검증 정책 표지 케이스는 원인 분석을 적기 전에 사람 판단으로 닫지 않는다 — " + why)
    vb = verifier_blockers(c)
    if vb:
        die("검증자 조건을 못 채웠다(" + "; ".join(vb) + ") — 사람 판단 종료는 통과 조건만 대신하고, 검증자 수와 "
            "마지막 라운드 핵심 판정 만장일치는 대신하지 않는다(닫아도 B5 통과가 I-3 으로 거부된다). 그 라운드의 "
            "판정은 표를 더 걸어도 안 바뀐다 — 미루면 `park`, 더 돌리기로 하면 `verify-override --who … --why …` "
            "를 적고 다음 라운드를 돈다")
    who, why = (a.who or "").strip(), (a.why or "").strip()
    if not who:
        # 결정 페이지 답은 «a»·«가»·«예» 처럼 한 글자인 경우가 흔하다 — 길이로 거르면 원문을 못 적는다.
        die("--who 에 사용자 답 원문을 그대로 적어라(요약 금지)")
    if len(why) < MIN_HUMAN_CLOSE_WHY:
        die(f"--why 에 라운드별 사실을 적어라({MIN_HUMAN_CLOSE_WHY}자 이상) — "
            "라운드마다 무엇이 나왔고 무엇을 고쳤는지. 원장이 라운드별 숫자를 따로 붙인다")
    v = c["verify"]
    prior_policy = copy.deepcopy(c["verify_override"]) if has_verifier_policy_override(c) else None
    c["verify_override"] = {
        "kind": HUMAN_CLOSE, "who": who, "why": why, "at": now(),
        "rounds_done": v["rounds"], "rounds_b5": esc, "clean_streak": v["clean_streak"],
        "required_clean_streak": REQUIRED_CLEAN_STREAK, "round_facts": round_facts(c),
    }
    if prior_policy:
        for key in ("min_verifiers", "allow_codex"):
            if key in prior_policy:
                c["verify_override"][key] = prior_policy[key]
        c["verify_override"]["verifier_policy_approval"] = prior_policy
    commit(state, a.file)
    print(f"[qa_case] 다음: B4 가 통과 상태면 `set-phase {c['id']} B5 pass` — 라운드를 더 돌리지 않는다"
          "(새 라운드를 적으면 이 종료는 풀리고 다시 STOP 이다)")


def _fix_ids(evs):
    return ", ".join(sorted({str((evidence_fix(x) or {}).get("patch_id") or "없음")[:12] for x in evs}))


def _check_fix_current(c, p):
    """표지 케이스의 B4·B5 통과 — 지금 회차 수정 후 캡처(B5 는 마지막 라운드 표까지)가 지금 수정 내용 지문으로 찍혔나(D1).

    같은 묶음(같은 브랜치)의 다른 케이스를 다시 고치면 이 케이스의 회차는 그대로인데 코드는 바뀐다. 회차만 보면 옛 캡처·옛 표로
    지나가고 B5 가 새 코드를 봉인했다(D1). dev 머지만 섞였으면 지문이 같아 그대로 지난다. 지금 회차 수정 후
    캡처가 하나도 없으면 여기서 보지 않는다 — validate(I-13)가 그 사실을 따로 말한다. 지문을 못 세면 거부한다(봉인 규칙과 같다).
    """
    cur = fix_fingerprint(ROOT)
    cid = c["id"]
    if not cur.get("patch_id"):
        die(f"수정 내용 지문을 세지 못했다(base {cur.get('base_ref')} · HEAD {str(cur.get('head') or '?')[:9]}) — 표지 케이스는 지금 "
            f"코드가 수정 후 캡처·검증자 표가 본 코드와 같은지 모르면 {p} 를 통과시키지 않는다. 이 트리({ROOT})가 케이스 브랜치에 "
            f"서 있고 수정이 커밋돼 있고 {cur.get('base_ref')} 가 있어야 한다(`git -C <묶음 워크트리> fetch origin` 뒤 그 트리의 "
            "qa_case.py 로 다시)")
    caps = fresh_evidence(c, "after_capture")
    stale_caps = bool(caps) and not any(fix_matches_carried(c, evidence_fix(x), cur) for x in caps)
    r = c["verify"]["rounds"]
    votes = panel_votes(c, r) if p == "B5" and not human_covers_round(c, r) else []
    stale_votes = [v for v in votes if not fix_matches_carried(c, evidence_fix(v), cur)]
    if not (stale_caps or stale_votes):
        return
    carry_why = None
    if p == "B5":
        # B5 이어받기(B5_CARRY_WHERE 주석): 표·캡처가 본 수정 내용과 지금 수정 내용 사이에 바뀐 파일이 모두 화면과 무관하면
        #   그 판정을 이어받는다. 출처 지문마다 한 번씩 판정하고, 하나라도 막히면 하나도 적지 않는다.
        froms = {}
        for v in stale_votes:
            f = evidence_fix(v) or {}
            froms.setdefault(f.get("patch_id"), f)
        if stale_caps:
            f = evidence_fix(caps[-1]) or {}
            froms.setdefault(f.get("patch_id"), f)
        recs = []
        for f in froms.values():
            paths, why = b5_carry_problem(f, cur)
            if why:
                carry_why = f"지문 {str(f.get('patch_id') or '없음')[:12]} → {cur['patch_id'][:12]}: {why}"
                break
            recs.append(_carry_record(c, f, cur, paths, "B5 pass"))
        if carry_why is None:
            c.setdefault("b5_carries", []).extend(recs)
            for x in recs:
                _AFTER_COMMIT.append(f"[qa_case] B5 이어받기: 수정 내용 지문 {x['from_patch_id'][:12]} → {x['to_patch_id'][:12]} 사이에 "
                                     f"바뀐 파일 {len(x['paths'])}개가 모두 화면과 무관하다({', '.join(x['paths'][:6])}"
                                     f"{' …' if len(x['paths']) > 6 else ''}). 마지막 라운드 판정을 이어받았다(b5_carries)")
            return
    now_fx = f"지금 수정 내용 지문 {cur['patch_id'][:12]}(HEAD {str(cur.get('head'))[:9]})"
    cap_cmd = (f"고친 코드로 다시 찍어 `add-evidence {cid} --kind after_capture --path <새 캡처>`(같은 경로에 다시 찍었으면 "
               f"`supersede-evidence {cid} --path <그 경로> --why '<사유>'`)")
    if p == "B4":
        die("이 묶음의 코드가 수정 후 캡처 뒤에 바뀌었다(다른 케이스 재수정 등). 수정 후 캡처를 다시 찍는다 — "
            f"{now_fx}인데 지금 회차 수정 후 캡처는 지문 {_fix_ids(caps)} 로 찍혔다. 칠 명령: 1) {cap_cmd} → "
            f"2) `set-phase {cid} B4 pass`")
    facts, cmds = [], []
    if stale_caps:
        facts.append(f"지금 회차 수정 후 캡처 지문 {_fix_ids(caps)}")
        cmds.append(cap_cmd)
    if stale_votes:
        facts.append(f"라운드 {r} 표 {sorted({v.get('verifier_id') for v in stale_votes})} 의 지문 {_fix_ids(stale_votes)}")
        cmds += [f"새 라운드 표 `add-evidence {cid} --kind verifier --round {r + 1} --verifier-id <id> --core yes|no|unsure "
                 "--note …` 를 검증자마다",
                 f"`set-verify {cid} --round {r + 1} --mode device|code_capture --high <n>`"]
    cmds.append(f"`set-phase {cid} B5 pass`")
    die("이 묶음의 코드가 검증 뒤에 바뀌었다(다른 케이스 재수정 등). 수정 후 캡처를 다시 찍고 B5 를 다시 돈다 — "
        f"{now_fx}인데 " + " · ".join(facts) + f". 화면과 무관한 변경이 아니라 판정을 이어받지 않는다({carry_why}). 칠 명령: "
        + " → ".join(f"{i}) {x}" for i, x in enumerate(cmds, 1)))


def check_dart_regression_tag(code: str) -> tuple[bool, str]:
    """Dart 테스트 파일 최상단(첫 번째 최상위 '{' 이전)에 파일 단위 @Tags(['regression']) 선언이 있는지 검사한다.

    판정 규칙:
    - 통과: 공백/줄바꿈/따옴표 형태 유효한 파일 단위 태그
      (예: @Tags(['regression']), @Tags(["regression"]), 줄바꿈이 들어간 목록, @Tags(['foo', 'regression']))
    - 거부: 태그 없음, 개별 test(..., tags:)에만 태그, 주석(//, /* */) 안의 태그, 문자열 리터럴 안의 태그 모양,
           함수 본문 안의 태그, 태그에 regression 누락.
    문자열은 자리표시로 바꾼 헤더에서 @Tags 를 찾고, 그 목록 안의 자리표시만 원래 문자열로 되돌려 본다.
    그래서 문자열 안에 적힌 «@Tags([...])» 글자는 헤더에서 사라져 태그로 읽히지 않는다.
    """
    pattern = re.compile(
        r'(?P<comment_ml>/\*[\s\S]*?\*/)'
        r'|(?P<comment_sl>//[^\r\n]*)'
        r'|(?P<str_multi>r?("""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'))'
        r'|(?P<str_single>r?("(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'))'
        r'|(?P<brace>\{)'
    )

    header_parts = []
    strings = []
    last_idx = 0
    hit_brace = False

    for m in pattern.finditer(code):
        header_parts.append(code[last_idx:m.start()])
        last_idx = m.end()

        if m.group('comment_ml') or m.group('comment_sl'):
            header_parts.append('\n' * m.group(0).count('\n'))
        elif m.group('str_multi') or m.group('str_single'):
            strings.append(m.group(0))
            header_parts.append(f"\x00{len(strings) - 1}\x00")
        elif m.group('brace'):
            hit_brace = True
            break

    if not hit_brace:
        header_parts.append(code[last_idx:])

    header = ''.join(header_parts)

    m_tags = re.search(r'@Tags\s*\(\s*\[([^\]]*)\]\s*\)', header)
    if not m_tags:
        return False, "파일 최상단에 @Tags(['regression']) 선언이 없다 (첫 번째 '{' 이전 선언 필요)"

    values = [strings[int(i)] for i in re.findall(r'\x00(\d+)\x00', m_tags.group(1))]
    if not any(re.fullmatch(r"""r?('''|\"\"\"|'|")regression\1""", v) for v in values):
        shown = re.sub(r'\x00(\d+)\x00', lambda x: strings[int(x.group(1))], m_tags.group(0))
        return False, f"@Tags 목록에 'regression' 태그가 없다: {shown}"

    return True, ""


def _check_regression_tags(c):
    """B4 통과 전제 — c의 모든 test 증거 파일에 파일 단위 @Tags(['regression']) 가 있어야 한다."""
    tests = ev(c, "test")
    if not tests:
        die("B4 통과에는 회귀 테스트 증거(ev kind=test)가 필요하다")
    for t in tests:
        p = t.get("path")
        if not p:
            die("회귀 테스트 증거에 path 가 없다")
        full = os.path.join(ROOT, p)
        if not os.path.isfile(full):
            die(f"회귀 테스트 파일이 실재하지 않는다: {p}")
        try:
            with open(full, "r", encoding="utf-8") as fh:
                code = fh.read()
        except OSError as exc:
            die(f"회귀 테스트 파일을 읽을 수 없다: {p} ({exc})")
        ok, reason = check_dart_regression_tag(code)
        if not ok:
            die(f"회귀 테스트 {p} 에 파일 단위 @Tags(['regression']) 가 없다: {reason}")


def is_ac_case(case):
    return case.get("ac_trace") is not None


def load_ac_trace(root):
    """root/scripts/ac_trace.py 를 경로로 불러온다(못 찾으면 None). sys.path 를 건드리지 않고 바이트코드 파일도 남기지 않는다 —
    자기검증의 모형 저장소에 `scripts/__pycache__` 가 생기면 그 뒤 «케이스 카드만 바꾼 커밋» 에 코드 파일이 섞인다."""
    import importlib.util
    path = os.path.join(root, "scripts", "ac_trace.py")
    if not os.path.isfile(path):
        return None
    spec = importlib.util.spec_from_file_location("qa_case_ac_trace", path)
    mod = importlib.util.module_from_spec(spec)
    prev = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(mod)
    except Exception:            # 대조기가 깨졌으면 못 부른 것과 같다 — 부른 쪽이 fail-closed 로 막는다
        return None
    finally:
        sys.dont_write_bytecode = prev
    return mod


AC_VERDICT_RE = re.compile(r"^verdict\s*:\s*(SOUND|UNSOUND)\b", re.I)
AC_REVIEWED_RE = re.compile(r"^reviewed\s*:\s*([0-9a-f]{7,40})\b", re.I)
AC_DIGEST_ECHO_RE = re.compile(r"^ac-digest\s*:\s*([0-9a-f]{64})\b", re.I)


def _plain(line):
    """`**verdict: SOUND**` · `**reviewed:** \`sha\`` 처럼 줄 안 어디에 있든 굵게·백틱 꾸밈을 벗긴다."""
    return re.sub(r"[*`]", "", line).strip()


def _bytes_digest(h, path, data):
    h.update(path.encode("utf-8") + b"\0")
    h.update((hashlib.sha256(data).hexdigest() if data is not None else "없음").encode("utf-8") + b"\n")


def _tests_digest(root, tests):
    """원장에 건 회귀 테스트(작업 트리) 내용의 지문."""
    h = hashlib.sha256()
    for t in sorted(set(tests)):
        p = os.path.join(root, t)
        data = None
        if os.path.isfile(p):
            with open(p, "rb") as fh:
                data = fh.read()
        _bytes_digest(h, t, data)
    return h.hexdigest()


def _tests_digest_at(root, rev, tests):
    """커밋 rev 에 있던 회귀 테스트 내용의 지문 — 검증자가 본 테스트와 지금 테스트가 같은지 가른다. 못 읽으면 None."""
    h = hashlib.sha256()
    for t in sorted(set(tests)):
        r = subprocess.run(["git", "-C", root, "show", f"{rev}:{t}"], capture_output=True)
        _bytes_digest(h, t, r.stdout if r.returncode == 0 else None)
    return h.hexdigest()


def _ac_review_fields(c, a, root=None):
    """ac_review 증거를 받을 때의 확인(AC_TRACE 주석).

    원문 첫머리에 검증자가 본 커밋(`reviewed: <sha>`)과 §4 지문(`ac-digest: <64자>`)이 있어야 하고, 마지막 줄 `verdict:` 가
    --result 와 같아야 한다. 그 커밋의 회귀 테스트가 지금과 같고 그 지문이 지금 §4 와 같아야 받는다 — 검토 뒤에 테스트를 고쳤거나
    (prove 단계 등) 다른 케이스의 원문이면 거부된다. SOUND 면 §4 항목마다 표 행이 있고 전부 COVERED(기기 항목은 DEVICE_OK)여야
    한다. 기계 대조가 먼저 통과해야 한다."""
    root = root or ROOT
    if not is_ac_case(c):
        die("ac_review 는 기대 동작 대조 표지(ac_trace) 케이스만 쓴다")
    if a.result not in ("SOUND", "UNSOUND"):
        die("ac_review 에는 --result SOUND|UNSOUND 가 필요하다")
    try:
        with open(os.path.join(root, a.path), encoding="utf-8") as fh:
            lines = [x for x in fh.read().splitlines() if x.strip()]
    except (OSError, UnicodeDecodeError) as exc:
        die(f"대조 검토 원문을 읽지 못했다({a.path}): {exc}")
    m = AC_VERDICT_RE.match(_plain(lines[-1])) if lines else None
    if not m or m.group(1).upper() != a.result:
        die(f"대조 검토 원문의 마지막 줄 `verdict: …` 가 --result {a.result} 와 다르다 — 검증자 답을 그대로 저장한다"
            f"(지금 마지막 줄: {lines[-1][:80] if lines else '없음'})")
    ac_trace = load_ac_trace(root)
    if ac_trace is None:
        die(f"기대 동작 대조기(scripts/ac_trace.py)를 불러오지 못했다 — 이 트리({root})가 레포 루트인지 확인한다")
    tests = [t.get("path") for t in ev(c, "test") if t.get("path")]
    res = ac_trace.check(os.path.join(c["artifacts"]["docs"], "case.md"), root, test_files=tests)
    if res["problems"]:
        die("기계 대조가 먼저 통과해야 대조 검토를 건다 — " + " / ".join(res["problems"]))
    _check_ac_frozen(c, res["digest"])            # B3 에서 승인한 §4 그대로인가(테스트 약화 막기)
    head = [_plain(x) for x in lines[:4]]
    rv_m = next((AC_REVIEWED_RE.match(x) for x in head if AC_REVIEWED_RE.match(x)), None)
    dg_m = next((AC_DIGEST_ECHO_RE.match(x) for x in head if AC_DIGEST_ECHO_RE.match(x)), None)
    if not rv_m or not dg_m:
        die("대조 검토 원문 첫머리에 `reviewed: <검토한 커밋>` 과 `ac-digest: <§4 지문>` 두 줄이 없다 — 검증자에게 받은 값을 그대로 "
            "첫 줄에 적으라고 시킨다(.claude/skills/_shared/ac-trace.md «QA 결함 루프»)")
    if dg_m.group(1).lower() != res["digest"]:
        die("대조 검토가 본 §4 기대 동작(ac-digest)이 지금 §4 와 다르다 — 다른 케이스의 원문이거나 검토 뒤 §4 가 바뀌었다. 다시 받는다")
    rev = subprocess.run(["git", "-C", root, "rev-parse", "--verify", "--quiet", f"{rv_m.group(1)}^{{commit}}"],
                         capture_output=True, text=True).stdout.strip()
    if not rev:
        die(f"대조 검토가 본 커밋 {rv_m.group(1)} 을 이 트리({root})에서 찾지 못했다")
    now_digest = _tests_digest(root, tests)
    if _tests_digest_at(root, rev, tests) != now_digest:
        die(f"대조 검토 뒤 회귀 테스트가 바뀌었다(검토한 커밋 {rev[:9]} 과 지금 내용이 다르다) — 지금 커밋으로 다시 받는다")
    if a.result == "SOUND":
        row = re.compile(rf"^\|\s*({re.escape(res['prefix'])}-\d{{2,3}})\s*\|\s*([A-Z_]+)\s*\|")
        got = {}
        for x in lines:
            mm = row.match(_plain(x))
            if mm:
                got[mm.group(1)] = mm.group(2).upper()
        bad = []
        for i in res["ids"]:
            want = "DEVICE_OK" if i in res["device_ids"] else "COVERED"
            if got.get(i) != want:
                bad.append(f"{i}={got.get(i, '행 없음')}")
        if bad:
            die("SOUND 인데 표가 맞지 않는다(항목마다 COVERED, 기기 항목은 DEVICE_OK 여야 한다): " + ", ".join(bad))
    return {"result": a.result, "ac_digest": res["digest"], "tests_digest": now_digest, "reviewed": rev}


# AC_ACCEPT — 원장 도구에 사람 승인 기록을 둔다. 대조 검토가 상한(다섯 번)까지 UNSOUND 이거나
#   사람이 «기기로 판정한다·지금 상태로 진행한다» 고 정해도, 예전에는 B4 가 마지막 검토 SOUND 만 받아서 사람 결정을 적을 칸이 없었다.
#   이 증거는 «바로 그 마지막 검토» 를 받아들였다는 기록이다. 사람 답 원문(--note)과 결정 페이지
#   주소(--page)를 필수로 받고, 그 검토가 본 §4·회귀 테스트가 지금과 같을 때만 받는다. 그 뒤 새 검토가 들어오거나 §4·테스트가 바뀌면
#   그 받아들임은 쓰이지 않는다(B4 가 «마지막 검토» 와 짝을 맞춰 본다).
AC_ACCEPT_MIN_NOTE = 10


def _ac_accept_fields(c, a, root=None):
    root = root or ROOT
    if not is_ac_case(c):
        die("ac_accept 는 기대 동작 대조 표지(ac_trace) 케이스만 쓴다")
    revs = ev(c, "ac_review")
    if not revs:
        die("받아들일 대조 검토가 없다 — 먼저 검토를 받아 --kind ac_review 로 건다")
    rv = revs[-1]
    if rv.get("result") == "SOUND":
        die("마지막 대조 검토가 이미 SOUND 다 — 받아들일 것이 없다")
    if rv.get("path") != a.path:
        die(f"ac_accept 의 --path 는 마지막 대조 검토 원문({rv.get('path')})이어야 한다 — 그 검토를 받아들인다는 기록이다")
    if len((a.note or "").strip()) < AC_ACCEPT_MIN_NOTE:
        die(f"ac_accept 에는 --note 로 사람 답 원문({AC_ACCEPT_MIN_NOTE}자 이상)을 적는다 — 에이전트가 혼자 받아들이지 못한다")
    page = (getattr(a, "page", None) or "").strip()
    if not page.startswith("https://"):
        die("ac_accept 에는 --page <결정 페이지 주소> 가 필요하다 — 사람이 그 검토를 받아들이기로 한 자리다")
    ac_trace = load_ac_trace(root)
    if ac_trace is None:
        die(f"기대 동작 대조기(scripts/ac_trace.py)를 불러오지 못했다 — 이 트리({root})가 레포 루트인지 확인한다")
    tests = [t.get("path") for t in ev(c, "test") if t.get("path")]
    res = ac_trace.check(os.path.join(c["artifacts"]["docs"], "case.md"), root, test_files=tests)
    if res["problems"]:
        die("기계 대조가 먼저 통과해야 한다 — " + " / ".join(res["problems"]))
    if rv.get("ac_digest") != res["digest"]:
        die("받아들이려는 대조 검토 뒤 §4 기대 동작이 바뀌었다 — 지금 §4 로 검토를 다시 받는다")
    if rv.get("tests_digest") != _tests_digest(root, tests):
        die("받아들이려는 대조 검토 뒤 회귀 테스트가 바뀌었다 — 지금 테스트로 검토를 다시 받는다")
    return {"accepts": rv.get("path"), "ac_digest": rv.get("ac_digest"), "tests_digest": rv.get("tests_digest"),
            "page": page}


def _ac_accept_for(c, rv):
    """마지막 대조 검토 rv 를 받아들인 사람 기록(rv 뒤에 적힌, 같은 원문·같은 지문)이 있으면 그 기록을 돌려준다."""
    seen = False
    for e in c["evidence"]:
        if e is rv:
            seen = True
            continue
        if (seen and e.get("kind") == "ac_accept" and e.get("accepts") == rv.get("path")
                and e.get("ac_digest") == rv.get("ac_digest") and e.get("tests_digest") == rv.get("tests_digest")):
            return e
    return None


def _check_ac_spec(c, root=None):
    """표지 케이스의 B3 통과 — case.md §4 에 접두어 선언과 항목 ID 가 있고 형식·중복·접두어 충돌이 없나(AC_TRACE 주석).
    B4 에서 처음 알면 게이트(약 50분)를 돈 뒤에 막히므로 진단 카드를 승인받는 자리에서 먼저 본다. 테스트는 아직 없으니 보지 않는다.
    통과하면 원장에 동결할 §4 지문 기록을 돌려준다(_check_ac_frozen)."""
    root = root or ROOT
    ac_trace = load_ac_trace(root)
    if ac_trace is None:
        die(f"기대 동작 대조기(scripts/ac_trace.py)를 불러오지 못했다 — 이 트리({root})가 레포 루트인지 확인한다")
    case_md = os.path.join(c["artifacts"]["docs"], "case.md")
    try:
        with open(os.path.join(root, case_md), encoding="utf-8") as fh:
            ps = ac_trace.parse_spec(fh.read())
    except (OSError, UnicodeDecodeError) as exc:
        die(f"진단 카드를 읽지 못했다({case_md}): {exc}")
    probs = list(ps["problems"])
    if ps["prefix"]:
        owners = ac_trace.prefix_owners(root, ps["prefix"], os.path.join(root, case_md))
        if owners:
            probs.append(f"접두어 {ps['prefix']} 를 다른 스펙·케이스도 선언했다: {', '.join(owners)} — 접두어를 바꾼다")
    if probs:
        die(f"진단 카드 §4 의 기대 동작 ID 가 갖춰지지 않았다({case_md}) — 표지 케이스는 `<!-- ac-prefix: XX -->` 와 "
            "`- XX-01 · <기대>` 줄을 적는다(.claude/skills/_shared/ac-trace.md): " + " / ".join(probs))
    return {"digest": ac_trace.ac_digest(ps["prefix"], ps["ids"], ps["device_ids"], ps["texts"]), "prefix": ps["prefix"],
            "ids": ps["ids"], "spec": case_md, "at": now()}


def _check_ac_frozen(c, digest=None, root=None):
    """B3 에서 승인한 §4 기대 동작이 지금 case.md §4 와 같은가(테스트 약화 막기).

    B3 통과(set-phase B3 pass)가 §4 지문을 원장 ac_frozen 에 동결한다. 대조 검토 기록·B4 통과·B5 봉인이 이 함수를 부른다. 그전에는
    지문을 남기지 않아서, 수정 담당이 §4 와 회귀 테스트를 함께 고치면 대조 검토가 바뀐 §4 를 기준으로 통과했다. 동결 기록이 없는
    케이스(이 규칙 전에 B3 를 통과한 케이스)는 보지 않는다. digest 를 주면 그 값을, 안 주면 지금 case.md 를 읽어 비교한다."""
    fz = c.get("ac_frozen")
    if not isinstance(fz, dict) or not fz.get("digest"):
        return
    if digest is None:
        root = root or ROOT
        ac_trace = load_ac_trace(root)
        if ac_trace is None:
            die(f"기대 동작 대조기(scripts/ac_trace.py)를 불러오지 못했다. 이 트리({root})가 레포 루트인지 확인한다")
        case_md = os.path.join(c["artifacts"]["docs"], "case.md")
        try:
            with open(os.path.join(root, case_md), encoding="utf-8") as fh:
                ps = ac_trace.parse_spec(fh.read())
        except (OSError, UnicodeDecodeError) as exc:
            die(f"진단 카드를 읽지 못했다({case_md}): {exc}")
        digest = (ac_trace.ac_digest(ps["prefix"], ps["ids"], ps["device_ids"], ps["texts"])
                  if ps["prefix"] and ps["ids"] else None)
    if digest != fz["digest"]:
        die(f"B3 승인 뒤 §4 기대 동작이 바뀌었다(승인 지문 {str(fz['digest'])[:12]} → 지금 {str(digest)[:12]}). 수정 담당은 §4 를 "
            f"고치지 않는다. §4 를 바꾸려면 B3 결정 페이지로 다시 승인받는다: `set-phase {c['id']} B3 wip` → 결정 페이지에서 사람 답 → "
            f"`set-phase {c['id']} B3 pass` 가 새 §4 를 동결한다(.claude/skills/_shared/ac-trace.md «QA 결함 루프»)")


def _check_ac_trace(c, root=None):
    """표지 케이스의 B4 통과 — 진단 카드 §4 의 기대 동작 ID 마다 원장에 건 회귀 테스트 안에 `[ID]` 태그가 있나(AC_TRACE 주석).
    대조기를 못 불러오거나 case.md 가 없으면 통과시키지 않는다(fail-closed — 못 본 것과 문제없는 것을 같은 색으로 두지 않는다).
    회귀 테스트는 커밋된 것만 인정한다 — 게이트가 본 커밋에 없는 태그로 통과하지 않게."""
    root = root or ROOT
    ac_trace = load_ac_trace(root)
    if ac_trace is None:
        die(f"기대 동작 대조기(scripts/ac_trace.py)를 불러오지 못했다 — 이 트리({root})가 레포 루트인지 확인한다")
    case_md = os.path.join(c["artifacts"]["docs"], "case.md")
    tests = [t.get("path") for t in ev(c, "test") if t.get("path")]
    if tests:
        st = subprocess.run(["git", "-C", root, "status", "--porcelain", "--", *tests], capture_output=True, text=True)
        if st.returncode != 0 or st.stdout.strip():
            die("원장에 건 회귀 테스트에 커밋하지 않은 변경이 있다 — 커밋한 뒤 B4 를 통과시킨다: " + " ".join(st.stdout.split()[:6]))
    res = ac_trace.check(case_md, root, test_files=tests)
    if res["problems"]:
        die(f"기대 동작과 회귀 테스트가 맞지 않는다({case_md}) — 표지 케이스는 §4 항목마다 회귀 테스트 이름에 `[ID]` 를 단다"
            "(.claude/skills/_shared/ac-trace.md):\n" + ac_trace.summary(res))
    revs = ev(c, "ac_review")
    rv = revs[-1] if revs else None
    how = (f"`add-evidence {c['id']} --kind ac_review --path <검토 원문> --result SOUND|UNSOUND` "
           "(구현 코드를 보지 않는 격리 검증자 1명 — .claude/skills/_shared/ac-trace.md «QA 결함 루프»)")
    if not rv:
        die("기대 동작-테스트 대조 검토가 없다 — " + how)
    if rv.get("result") != "SOUND" and not _ac_accept_for(c, rv):
        die("가장 최근 대조 검토가 SOUND 가 아니다 — 테스트를 고쳐 커밋하고 다시 받는다: " + how +
            f". 사람이 그 검토를 받아들이기로 했으면 add-evidence {c['id']} --kind ac_accept --path <그 검토 원문> "
            "--note '<사람 답 원문>' --page <결정 페이지> (AC_ACCEPT 주석)")
    if rv.get("ac_digest") != res["digest"]:
        die("대조 검토 뒤 §4 기대 동작이 바뀌었다 — 검토를 다시 받는다: " + how)
    if rv.get("tests_digest") != _tests_digest(root, tests):
        die("대조 검토 뒤 회귀 테스트가 바뀌었다 — 검토를 다시 받는다: " + how)


def _preflight_pass(c, p):
    """파일·git 을 봐야 하는 검사(validate 는 순수하게 두려고 여기에 둔다)."""
    if p in ("B4", "B5") and is_ac_case(c):
        _check_ac_frozen(c)                       # B3 에서 승인한 §4 그대로인가. 다른 사유보다 먼저 알린다
    if p == "B5" and is_rule_case(c):
        why = rule_analysis_gate(c)
        if why:
            # 정본 절 4 «verify-override 도 분석을 대신하지 않는다» — 사람 기록이 있어도 분석 없이 B5 를 넘기지 않는다.
            die("검증 정책 표지 케이스는 원인 분석 없이 B5 를 통과시키지 않는다 — " + why)
    if p == "B6":
        tp = triage_problems(c)
        if tp:
            # 검증 정책 표지 케이스 — 마무리 정리를 마치기 전에는 B6 로 가지 않는다(정본 절 5~7). 표지 없는 케이스는 빈 목록이다.
            #   아래 봉인 대조보다 먼저 본다 — 마무리 정리에서 고친 코드는 «게이트 초록 이후 코드가 바뀌었다(B4 부터)» 가
            #   아니라 «게이트를 다시 초록으로(set-gate)» 가 맞는 안내다.
            die("마무리 정리를 마치지 않았다(검증 정책 표지 케이스) — " + "; ".join(tp))
    fixed = p in ("B4", "B5") and is_evidence_case(c)
    if fixed:
        # D2 — 다른 묶음 트리의 스크립트로 불렀으면 아래 지문·봉인이 엉뚱한 브랜치를 잰다. 그것부터 말한다.
        _rec, why = branch_check(c)
        if why:
            die(why)
    if p in ("B5", "B6") and c.get("source_digest"):
        cur = source_digest()
        if cur is None:
            # ⚠️ fail-closed. 예전엔 `if cur and …` 라 **못 쟀을 때 그냥 통과**했다 —
            #    git 이 죽은 환경(샌드박스 EPERM 등)에서 B5·B6 봉인검사가 통째로 꺼졌고,
            #    그 사실이 아무 데도 안 남았다.
            die("봉인을 다시 잴 수 없다(git 이 응답하지 않는다) — 이 상태로는 "
                f"«게이트 초록({c['source_digest']}) 이후 코드가 그대로인가» 를 확인할 수 없다. "
                "레포에서 git 이 도는 자리에서 다시 불러라")
        if cur != c["source_digest"]:
            die(f"게이트 초록 이후 코드가 바뀌었다({c['source_digest']}→{cur}) — "
                "B4 부터 다시(게이트·수정후 캡처 재수집)")
    if fixed:
        _check_fix_current(c, p)
        if p == "B4":
            _check_regression_tags(c)
    if p == "B3" and is_ac_case(c):
        # B3 통과가 §4 를 동결한다(_check_ac_frozen). 다시 승인하면 새 §4 로 바꾸고 앞 기록은 이력에 남긴다. 거부되면 die 라 원장에 안 남는다
        frozen = _check_ac_spec(c)
        if isinstance(c.get("ac_frozen"), dict) and c["ac_frozen"].get("digest") != frozen["digest"]:
            c.setdefault("ac_frozen_history", []).append(c["ac_frozen"])
        c["ac_frozen"] = frozen
    if p == "B4" and is_ac_case(c):
        _check_ac_trace(c)
    if p == "B6":
        rep = ev(c, "report")
        if not rep:
            die("B6 통과에는 report 증거가 필요하다")
        receipt = os.path.join(ROOT, c["artifacts"]["handoff"], ".report-receipt.json")
        if not os.path.exists(receipt):
            die("증거 무결성 게이트 영수증이 없다 — "
                "`validate_report_evidence.py --case <id>` 를 먼저 통과시켜라")
        try:
            r = json.load(open(receipt, encoding="utf-8"))
        except (OSError, ValueError):
            die("영수증을 읽을 수 없다 — 게이트를 다시 돌려라")
        if not r.get("ok"):
            die("영수증이 FAIL 이다 — 빠진 증거를 채우고 게이트를 다시 돌려라")
        want = sha256(os.path.join(ROOT, rep[-1]["path"]))
        if r.get("report_sha256") != want:
            die("영수증이 가리키는 보고서와 지금 보고서가 다르다 — 게이트를 다시 돌려라")


def cmd_set_repro(a, state):
    c = find(state, a.case)
    r = c["repro"]
    if a.recipe is not None:
        r["recipe"] = a.recipe
    if a.confirmed is not None:
        want = required_repro_successes(c)
        if a.confirmed == "true" and r["successes"] < want:
            die(f"재현 성공 기록이 {r['successes']}건이다(이 케이스는 {want}건 필요 — "
                f"kind={case_kind(c)}) — 확정 전에 "
                "`add-evidence --kind repro_run --result success` 로 실제 시도를 남겨라")
        r["confirmed"] = a.confirmed == "true"
    r["flaky"] = None if r["successes"] == 0 else (r["successes"] < 2)
    commit(state, a.file)


def _check_image(path, kind):
    full = os.path.join(ROOT, path)
    with open(full, "rb") as fh:
        head = fh.read(8)
    if not any(head.startswith(m) for m in IMAGE_MAGIC):
        die(f"{kind} 는 실제 이미지여야 한다 — {path} 는 이미지가 아니다")
    if os.path.getsize(full) < MIN_IMAGE_BYTES:
        die(f"{kind} {path} 가 {os.path.getsize(full)}바이트다 — 시뮬 캡처가 아니다")


def _check_artifact(path, kind):
    """이미지가 아니어도 되는 증거(= change·asset 의 대조군)의 최소 검사.

    ⚠️ 이미지 검사를 통째로 끄면 `touch a.riv` 가 대조군이 된다. 형식은 못 정해도 «빈 파일은
      증거가 아니다» 는 정할 수 있다 — 그 한 칸만 남긴다.
    """
    n = os.path.getsize(os.path.join(ROOT, path))
    if n < MIN_ARTIFACT_BYTES:
        die(f"{kind} {path} 가 {n}바이트다 — 빈 파일은 대조군이 아니다"
            f"(최소 {MIN_ARTIFACT_BYTES}바이트)")


def cmd_add_evidence(a, state):
    c = find(state, a.case)
    if a.kind in PATH_REQUIRED and not a.path:
        die(f"{a.kind} 증거에는 --path 가 필요하다(글만 적고 넘어가지 마라)")
    fixed = is_evidence_case(c) and a.kind in FIX_KINDS
    brec = None
    if fixed:
        # D2 — 다른 묶음 트리의 스크립트로 불렀으면 아래 지문이 엉뚱한 브랜치를 잰다. 그것부터 말한다.
        brec, bwhy = branch_check(c)
        if bwhy:
            die(bwhy)
    late_why = (getattr(a, "late_before_why", None) or "").strip()
    late = is_evidence_case(c) and a.kind in BEFORE_KINDS and phase(c, "B4") == "pass"
    if late and len(late_why) < MIN_LATE_BEFORE_WHY:
        die(f"B4 가 이미 통과한 케이스에 «전» 증거({a.kind})를 새로 건다 — 수정 뒤에 찍은 화면은 «전» 이 아니다. "
            "B2·1단계에서 찍은 것을 쓰고, 정말 지금 걸어야 하면(예: base 커밋을 따로 빌드해 다시 찍었다) "
            f"`--late-before-why '<{MIN_LATE_BEFORE_WHY}자 이상 사유>'` 를 준다(원장에 남는다)")
    if late_why and not late:
        die("--late-before-why 는 표지 케이스에서 B4 통과 뒤 «전» 증거(capture·control_capture)를 걸 때만 쓴다 — 빼라")
    reuse_why = (getattr(a, "reuse_why", None) or "").strip()
    if reuse_why and not (is_evidence_case(c) and a.kind == "after_capture"):
        die("--reuse-why 는 표지 케이스의 수정 후 캡처(after_capture)에만 쓴다 — 빼라")
    if getattr(a, "stage", None) and a.kind not in STAGE_KINDS:
        die(f"--stage 는 {'·'.join(STAGE_KINDS)} 증거에만 붙인다 — 무대 빌드로 본 것(검증 표·수정 후 캡처)의 출처 기록이다")
    stage = read_stage_manifest(a.stage) if getattr(a, "stage", None) else None
    fx = None
    if fixed:
        # D1 — 이 증거가 본 수정 내용 지문(무대 출처면 무대가 구운 브랜치 끝). 못 세면 받지 않는다.
        fx, fwhy = registration_fix(c, stage)
        if fwhy:
            die(fwhy)
    e = {"kind": a.kind, "at": now(), "note": a.note or ""}
    if a.kind == "report" and has_verifier_policy_override(c):
        e["verify_override"] = copy.deepcopy(c["verify_override"])
    if a.kind == "report" and "verify_policy" in c:
        e["verify_policy"] = copy.deepcopy(c["verify_policy"])
    if a.path:
        if not os.path.exists(os.path.join(ROOT, a.path)):
            die(f"증거 파일이 실재하지 않는다: {a.path}")
        if a.kind in IMAGE_KINDS:
            if evidence_must_be_image(c, a.kind):
                _check_image(a.path, a.kind)
            else:
                _check_artifact(a.path, a.kind)
        e["path"] = a.path
        e["sha256"] = sha256(os.path.join(ROOT, a.path))
        if is_evidence_case(c) and a.kind == "after_capture":
            stale = stale_after_problems(c, os.path.join(ROOT, a.path), e["sha256"], fx)
            if stale and len(reuse_why) < MIN_REUSE_WHY:
                die("지금 수정 회차의 수정 후 캡처로 받지 않는다 — " + "; ".join(stale) + ". 고친 코드로 새로 찍어 건다. "
                    "정말 이 파일을 써야 하면(예: 그 빌드가 이미 이번 수정을 담고 있었다) "
                    f"`--reuse-why '<{MIN_REUSE_WHY}자 이상 사유>'` 를 준다(사유와 이유가 원장에 남는다)")
            if reuse_why and not stale:
                die("이 캡처는 지금 회차에 새로 찍은 것이라 --reuse-why 가 필요 없다 — 빼라")
            if stale:
                e["reuse_why"], e["reuse_problems"] = reuse_why, stale
    if a.kind == "repro_run":
        if a.result not in ("success", "fail"):
            die("repro_run 에는 --result success|fail 이 필요하다")
        e["result"] = a.result
        c["repro"]["attempts"] += 1
        if a.result == "success":
            c["repro"]["successes"] += 1
        c["repro"]["flaky"] = None if c["repro"]["successes"] == 0 else (c["repro"]["successes"] < 2)
    if a.kind == "ac_review":
        e.update(_ac_review_fields(c, a))
    if a.kind == "ac_accept":
        e.update(_ac_accept_fields(c, a))
    elif getattr(a, "page", None):
        die("--page 는 ac_accept 증거에만 붙인다")
    if a.kind == "verifier":
        if not a.verifier_id:
            die("verifier 증거에는 --verifier-id 가 필요하다(같은 사람이 여러 표를 내는 것을 막는다)")
        if a.core not in ("yes", "no", "unsure"):
            die("verifier 증거에는 --core yes|no|unsure(핵심 현상이 사라졌나)가 필요하다")
        e.update(verifier_id=a.verifier_id, core=a.core, round=a.round or c["verify"]["rounds"] + 1)
        # 1라운드 종료(ONE_ROUND_MED_MAX 주석)는 짝마다 두 모델이 있었는지를 이 두 칸으로 센다. 빼도 받지만 그 라운드로는 마치지 않는다.
        if getattr(a, "model", None):
            e["model"] = a.model
        if getattr(a, "lane", None):
            e["lane"] = a.lane
        problem = verifier_model_problem(c, e, registering=True)
        if problem:
            die(problem)
    elif getattr(a, "model", None) or getattr(a, "lane", None):
        die("--model·--lane 은 verifier 증거에만 붙인다")
    if a.kind == "cause":
        m = FILE_LINE_RE.search(a.note or "")
        if not m:
            die("cause 증거의 note 에 `파일:라인` 근거를 적어라")
        f = os.path.join(ROOT, m.group(1))
        if not os.path.exists(f):
            die(f"cause 가 가리키는 파일이 없다: {m.group(1)}")
        n = sum(1 for _ in open(f, encoding="utf-8", errors="replace"))
        if int(m.group(2)) > n:
            die(f"cause 라인이 파일 범위를 벗어난다: {m.group(0)} (파일 {n}줄)")
    if a.src:
        e["src"] = a.src
        if not os.path.exists(os.path.join(ROOT, a.src)):
            die(f"주석본의 원본 캡처가 없다: {a.src}")
    if a.round is not None:
        e["round"] = a.round
    if is_evidence_case(c):
        e.update(_provenance(c, os.path.join(ROOT, a.path) if a.path else None))
        if late:
            e["late_before_why"] = late_why
    warn = None
    if stage is not None:
        e["stage"] = stage
        br = (c.get("branch") or "").strip()
        tips = e["stage"]["branch_tips"]
        tip = tips.get(br) or tips.get(f"origin/{br}")
        head = git_head(ROOT)
        if not br or tip is None:
            warn = (f"⚠️ 무대 {e['stage']['stage_id']} 에 이 케이스의 브랜치({br or '없음'})가 없다 — 이 증거가 이 수정을 본 "
                    f"것인지 원장이 확인하지 못한다(합친 브랜치: {', '.join(sorted(tips))})")
        elif head and tip != head:
            warn = (f"⚠️ 무대가 {br} 의 {tip[:9]} 로 구워졌는데 지금 HEAD 는 {head[:9]} 다 — 그 뒤 커밋은 무대에 없다"
                    "(기록만 하고 막지 않는다)")
            if fixed:
                now_fx = fix_fingerprint(ROOT, fallback_base=(effective_seal(c) or {}).get("base_sha"))
                if not fix_matches(fx, now_fx):
                    warn += (f" · 수정 내용 지문도 다르다(무대 {str(fx.get('patch_id'))[:12]} → 지금 "
                             f"{str(now_fx.get('patch_id') or '못 셌다')[:12]}) — 이 증거로는 B4·B5 를 통과하지 못한다. "
                             "지금 브랜치 끝으로 무대를 다시 만들어 본다")
    if fixed:
        e["fix"], e["branch_check"] = fx, brec
    c["evidence"].append(e)
    commit(state, a.file)
    if warn:
        print(warn)


def cmd_supersede_evidence(a, state):
    """같은 자리의 증거를 다시 만들었을 때 «몰래 바꿔치기» 가 아니라 «기록된 교체» 로 남긴다.

    왜 필요한가. 이 루프는 B5 가 새 발견을 내면 **B4 로 되돌아가** 다시 고치고·다시 게이트를
      돌리고·다시 찍게 되어 있다(qa-defect-verify §3). 그때 `case.md` 와 회귀 테스트 파일은
      **경로가 계약이라** 같은 자리가 자라고, 게이트 로그·수정 후 캡처도 보통 같은 이름으로 다시
      받는다. 그러면 보고서 게이트의 R08(원장 증거 해시)이 무는데, 그 검사가 잡으려는 것은
      «사후 바꿔치기» 지 «라운드가 돌았다» 가 아니다 — 고치면서 두 라운드 이상 돈 케이스는
      구조적으로 봉인이 막힌다.

    그래서 해시를 몰래 갱신하는 길 대신, **옛 해시를 남긴 채 교체를 사유와 함께 적는** 길을 낸다.
    ⚠️ 검사의 이빨은 그대로다 — ①기록 없이 바뀐 파일은 여전히 R08 결함이고, ②교체를 적어 둔 뒤
      파일이 **또** 바뀌면 다시 결함이다(봉인 시점의 바이트와 기록이 일치해야 한다).
      ③원래 해시(`sha256`)는 지우지 않는다. 그게 «무엇에서 무엇으로 바뀌었나» 의 기준점이다.
    """
    c = find(state, a.case)
    why = (a.why or "").strip()
    if len(why) < 10:
        die("--why 에 교체 사유를 적어라(무엇을 왜 다시 만들었나 — 한 줄이면 된다)")
    brec = None
    if is_evidence_case(c) and any(e.get("kind") == "after_capture" and e.get("path") == a.path for e in c["evidence"]):
        # D2 — 수정 후 캡처의 교체는 지금 수정 내용 지문을 다시 적는다. 다른 묶음 트리에서 부르면 엉뚱한 브랜치를 잰다.
        brec, bwhy = branch_check(c)
        if bwhy:
            die(bwhy)
    full = os.path.join(ROOT, a.path)
    if not os.path.exists(full):
        die(f"증거 파일이 실재하지 않는다: {a.path}")
    cur = sha256(full)
    known = [e for e in c["evidence"] if e.get("path") == a.path and e.get("sha256")]
    if not known:
        die(f"원장에 그 경로의 증거가 없다: {a.path} (교체가 아니라 새 등록이면 add-evidence)")
    stale = [e for e in known if e["sha256"] != cur and e.get("superseded_sha256") != cur]
    if not stale:
        die(f"바뀐 게 없다 — 원장 해시가 지금 파일과 이미 일치한다: {a.path} "
            "(미리 교체 표시를 해 두는 길은 열지 않는다)")
    kinds = {e["kind"] for e in stale}
    # ⚠️ «문제가 있었다» 를 세우는 증거는 교체할 수 없다. 결함·대조군 캡처가 바뀌면 그 케이스의
    #   전제 자체가 무너진다 — 다시 찍었으면 교체가 아니라 **새 경로로** add-evidence 해라.
    forbidden = kinds & NEVER_SUPERSEDE
    if forbidden:
        die(f"«{'·'.join(sorted(forbidden))}» 증거는 교체로 기록할 수 없다 — "
            "결함·대조군 캡처는 그 케이스의 전제다. 다시 찍었으면 새 경로로 add-evidence 해라")
    # ⚠️ 게이트 로그는 «초록인가» 를 다시 본다. 안 그러면 set-gate 가 강제하는 마크 검사를
    #   교체로 우회해 빨간 로그가 원장에 초록으로 남는다.
    if "gate" in kinds:
        body = _read_gate_log(full)
        ok, verdict_why = gate_log_verdict(body)
        if not ok:
            die(f"교체하려는 게이트 로그가 초록이 아니다 — {verdict_why}")
    reuse_why = (getattr(a, "reuse_why", None) or "").strip()
    reuse = []
    fx = None
    if is_evidence_case(c) and "after_capture" in kinds:
        # D1 — 교체한 수정 후 캡처는 교체한 때의 수정 내용 지문으로 묶는다(evidence_fix). 못 세면 받지 않는다.
        fx, fwhy = registration_fix(c)
        if fwhy:
            die(fwhy)
        # 교체도 같은 규칙을 탄다 — 앞 회차 캡처와 같은 내용이나 회차 시작 전 시각의 파일로 갈아 끼우지 않는다.
        reuse = stale_after_problems(c, full, cur, fx)
        if reuse and len(reuse_why) < MIN_REUSE_WHY:
            die("지금 수정 회차의 수정 후 캡처로 교체하지 않는다 — " + "; ".join(reuse) + ". 고친 코드로 새로 찍어 교체한다. "
                f"정말 이 파일을 써야 하면 `--reuse-why '<{MIN_REUSE_WHY}자 이상 사유>'` 를 준다(원장에 남는다)")
    if reuse_why and not reuse:
        die("--reuse-why 는 표지 케이스에서 지난 회차 캡처로 수정 후 캡처를 교체할 때만 쓴다 — 빼라")
    for e in stale:
        e["superseded_at"] = now()
        e["superseded_sha256"] = cur
        e["superseded_why"] = why
        if reuse and e.get("kind") == "after_capture":
            e["superseded_reuse_why"], e["superseded_reuse_problems"] = reuse_why, reuse
        if is_evidence_case(c) and e.get("kind") == "after_capture":
            # 같은 자리를 다시 찍은 수정 후 캡처 — 교체한 지금의 수정 회차·수정 내용 지문에 묶는다(evidence_epoch·evidence_fix).
            e["superseded_epoch"] = fix_epoch(c)
            e["superseded_fix"], e["superseded_branch_check"] = fx, brec
            cap = _mtime_utc(full)
            if cap:
                e["superseded_captured_at"] = cap
    commit(state, a.file)


def cmd_add_block(a, state):
    c = find(state, a.case)
    c["blocks"].append({"id": f"BLK{len(c['blocks']) + 1}", "q": a.q, "opened_at": now(),
                        "resolved_at": None, "answer": None})
    commit(state, a.file)


def cmd_resolve_block(a, state):
    c = find(state, a.case)
    for b in c["blocks"]:
        if b["id"] == a.block:
            if len(a.answer.strip()) < 2:
                die("답변 원문을 그대로 적어라(요약 금지)")
            b["resolved_at"], b["answer"] = now(), a.answer
            commit(state, a.file)
            return
    die(f"블록 없음: {a.block}")


def cmd_add_cycle(a, state):
    find(state, a.case)["cycles"].append(
        {"round": a.round, "found": a.found, "fixed": a.fixed, "open": a.open,
         "at": now(), "note": a.note or ""})
    commit(state, a.file)


def normalize_found_by(found_by, high):
    """발견 주체 개수를 정리한다 — 0 인 칸은 빼고, 합이 HIGH 와 같아야 한다.

    HIGH 가 있으면 «누가 찾았나» 가 전부 계정돼야 한다(발견 주체별 HIGH 기여를 재려고 남기는 칸이라
    한 건이라도 빠지면 그 지표가 틀린다). HIGH 0 이면 비어 있어야 한다.
    """
    fb = {}
    for k, v in (found_by or {}).items():
        if k not in FOUND_BY:
            raise ValueError(f"발견 주체 {k!r} 를 모른다({'|'.join(FOUND_BY)})")
        if not _nn_int(v):
            raise ValueError(f"발견 주체 {k} 의 개수는 0 이상 정수여야 한다: {v!r}")
        if v:
            fb[k] = fb.get(k, 0) + v
    if sum(fb.values()) != high:
        raise ValueError(f"발견 주체 합 {sum(fb.values())} 이 HIGH {high} 와 다르다 — "
                         "HIGH 가 있으면 `--found-by verifier=<n>[,codex=<n>,human=<n>]` 로 "
                         "전부 계정하고, HIGH 0 이면 비워 둔다")
    return fb


def apply_verify_round(c, rnd, high, medium=0, low=0, *, mode=None, verifiers=None,
                       found_by=None, at=None):
    """검증 라운드 1회의 상태 전이 — 순수. selftest 가 이 함수를 그대로 태운다.

    **클린 = HIGH 0.** MEDIUM·LOW 는 streak 을 안 깬다(위 DEFER_SEVERITIES 주석).
    대신 개수를 원장에 적어 두고, B6 로 갈 때 «무엇이» 남았는지까지 요구한다(I-11).

    HIGH 가 있었으면 다시 **고쳐야** 한다. B5 만 무효화하면 라우터가 «고치지도 않고 재검증» 으로
    보내 같은 라운드를 헛돈다. B4 를 wip 으로 되돌리고 게이트·결박도 되돌린다.

    ⚠️ 세 번째 인자는 이제 개수(int)다 — 옛 `clean` 불리언을 그대로 넘기면 **뜻이 뒤집힌다**
      (`clean=True` → `high=1` = 「HIGH 1건 발견」). bool 은 int 의 하위형이라 조용히 통과하므로
      명시적으로 거부한다. CLI 의 `--clean` 하위호환은 cmd_set_verify 가 개수로 옮겨 준다.

    `mode` 를 주면 라운드 이력(verify.history)에 한 줄을 남긴다 — CLI(`set-verify`)는 늘 준다.
    안 주면 이력 없이 전이만 한다: 이 변경 전 라운드를 흉내 내는 selftest 용이고, 새 케이스에서
    그렇게 적으면 validate 가 «라운드 이력이 빠졌다» 로 거부한다(I-12).
    """
    for name, n in (("high", high), ("medium", medium), ("low", low)):
        if isinstance(n, bool):
            raise ValueError(f"{name} 는 개수(int)여야 한다 — 옛 clean 불리언을 그대로 넘기면 뜻이 뒤집힌다")
        if not isinstance(n, int) or n < 0:
            raise ValueError(f"{name} 는 0 이상의 정수여야 한다: {n!r}")
    if rnd != c["verify"]["rounds"] + 1:
        raise ValueError(f"라운드는 {c['verify']['rounds'] + 1} 이어야 한다(같은 라운드 중복·역행 금지)")
    entry = None
    if mode is not None:
        if mode not in VERIFY_MODES:
            raise ValueError(f"mode 는 {'|'.join(VERIFY_MODES)} 중 하나다: {mode!r}")
        if not _nn_int(verifiers):
            raise ValueError(f"verifiers 는 0 이상 정수여야 한다: {verifiers!r}")
        entry = {"round": rnd, "at": at or now(), "b5": False, "mode": mode,
                 "verifiers": verifiers, "high": high, "medium": medium, "low": low,
                 "found_by": normalize_found_by(found_by, high)}
        if is_evidence_case(c):
            entry["epoch"] = fix_epoch(c)      # 이 라운드가 검증한 수정 회차(HIGH 로 올리기 전 값)
    v = c["verify"]
    v.setdefault("deferred", [])
    legacy = escalation_rounds(c)      # rounds 를 갱신하기 **전에** 잡는다(아래 base 가 쓴다)
    clean = high == 0
    v["rounds"] = rnd
    # 이 라운드가 B5 것인지 스탬프한다. 에스컬레이션은 이 수만 센다(escalation_rounds 주석).
    # ⚠️ **한 번 켜지면 붙는다.** 「B4 가 지금 pass 인가」만 보면, HIGH 를 발견한 바로 이 함수가
    #    아래에서 B4 를 wip 으로 내리므로 2라운드부터 영영 안 세어진다 — 에스컬레이션이 존재하는
    #    이유가 정확히 「HIGH 가 안 없어지는 루프」인데 그 루프에서 브레이크가 안 걸린다.
    #    B5 에 들어온 적이 있으면 그 뒤 라운드는 전부 B5 것이다.
    # ⚠️ **레거시 추정값을 버리지 마라.** 스탬프가 없는 옛 케이스는 escalation_rounds() 가
    #    `rounds`(예: 4)로 추정하는데, 여기서 0 부터 세기 시작하면 다음 라운드 한 번에
    #    4 → 1 로 떨어져 **who/why 없이 에스컬레이션이 풀린다**(실제로
    #    재현된다: route STOP → ACTION). `verify-override` 를 유일한 탈출로로 세운 계약이 무너진다.
    base = v["rounds_b5"] if "rounds_b5" in v else legacy
    in_b5 = phase(c, "B4") == "pass" or base > 0 or bool(c["phases"]["B5"]["at"])
    v["rounds_b5"] = base + (1 if in_b5 else 0)
    v["clean_streak"] = v["clean_streak"] + 1 if clean else 0
    v["open_medium"], v["open_low"] = medium, low
    if entry is not None:
        entry["b5"] = in_b5
        v.setdefault("history", []).append(entry)
    if not clean:
        _bump_epoch(c, f"검증 라운드 {rnd} 에서 HIGH {high}건 — 재수정")
        _touch(c, "B4", "wip", f"검증 라운드 {rnd} 에서 HIGH {high}건 — 재수정 필요")
        _invalidate_after(c, "B4")
        c["gate"] = "UNKNOWN"
        c["source_digest"] = None
    return c


def amend_verify_round(c, rnd, high, medium, low, found_by, promote=()):
    """가장 최근 라운드를 **Codex 가 찾은 숨은 HIGH** 로 고쳐 쓴다 — 순수. selftest 가 그대로 태운다.

    왜: Codex 안내는 라운드를 적은 **뒤에** 나온다(codex_hint). 그 뒤 Codex 가 MEDIUM·LOW 가운데 숨은
      HIGH 를 찾아도 고쳐 쓸 길이 없으면 그 라운드는 클린으로 남고 연속이 이어진다 — Codex 규칙이
      원장에서 아무 일도 안 하게 된다.
    무엇만 허락하나: ① 가장 최근 라운드 하나(다음 라운드를 적기 전) ② 이력이 있는 라운드 ③ HIGH 를
      **늘리는** 쪽만, 늘어난 수는 전부 `codex` 로(다른 주체의 수는 그대로) ④ 그 라운드 뒤에 사람이
      판단(override·사람 판단 종료)을 적지 않았을 때. 사람이 옛 사실로 판단했으면 새 사실로 다시 묻는다.
    다시 계산하는 것: 그 라운드는 이제 HIGH 가 있으니 클린이 아니다 — 연속 0, B4 를 wip 으로, 게이트·결박을
      되돌린다(apply_verify_round 의 HIGH 분기와 같다). 고치기 전 값은 이력의 `amended_from` 에 남긴다.
    `promote`: MEDIUM·LOW 로 미뤄 둔 지적 가운데 HIGH 로 올린 것의 id(`DEF<n>`). 그 기록에 `promoted` 를
      붙여 «남은 것» 에서 뺀다(deferred_of_round). 개수를 줄였는데 미룬 기록이 더 많으면 거부한다 — 안 그러면
      B6 의 I-11 이 «개수와 미룬 기록이 다르다» 로 막는데 미룬 기록을 지울 길이 없어 막다른 길이 된다
      (MEDIUM·LOW 가운데 하나를 올리고 개수를 줄여 적으면 B6 가 영영 막혔다).
    """
    for name, n in (("high", high), ("medium", medium), ("low", low)):
        if not _nn_int(n):
            raise ValueError(f"{name} 는 0 이상 정수여야 한다: {n!r}")
    v = c["verify"]
    if rnd != v["rounds"] or rnd < 1:
        raise ValueError(f"고쳐 쓸 수 있는 것은 가장 최근 라운드({v['rounds']}) 하나뿐이다 — "
                         "다음 라운드를 적은 뒤에는 못 고친다")
    h = history_of_round(c, rnd)
    if h is None:
        raise ValueError(f"라운드 {rnd} 에 이력이 없다(--mode 없이 적은 옛 형태) — 고쳐 쓰기는 이력이 있는 라운드만 된다")
    ov = c.get("verify_override")
    if isinstance(ov, dict) and _nn_int(ov.get("rounds_done")) and ov["rounds_done"] >= rnd:
        raise ValueError(f"라운드 {rnd} 뒤에 사람 판단(override·사람 판단 종료)이 이미 적혔다 — "
                         "고친 사실로 사람에게 다시 묻는다")
    old_high = h.get("high") or 0
    if high <= old_high:
        raise ValueError(f"고쳐 쓰기는 Codex 가 찾은 숨은 HIGH 를 더할 때만 쓴다 — --high 가 지금 {old_high} 보다 커야 한다")
    fb = normalize_found_by(found_by, high)
    old_fb = dict(h.get("found_by") or {})
    want = dict(old_fb)
    want["codex"] = want.get("codex", 0) + (high - old_high)
    if fb != {k: n for k, n in want.items() if n}:
        raise ValueError(f"발견 주체가 맞지 않는다 — 원래 {old_fb or '{}'} 에 더해진 {high - old_high}건을 codex 로 "
                         f"적어야 한다(--found-by {','.join(f'{k}={n}' for k, n in want.items() if n)})")
    # 미룬 기록 가운데 HIGH 로 올린 것 — 이 라운드의, 아직 안 옮긴 MEDIUM·LOW 만 받는다.
    #   표지(findings_rev) 케이스는 «그 라운드에 서 있던» 기록 전체다(앞 라운드에서 넘어와 이 라운드에도 센 것 포함).
    findings = is_findings_case(c)
    live = (standing_findings(c, rnd) if findings
            else [d for d in v.get("deferred", []) if d.get("round") == rnd and not d.get("promoted")])
    by_id = {d.get("id"): d for d in live}
    picked = []
    for pid in promote or ():
        if pid in picked:
            raise ValueError(f"--promote {pid} 를 두 번 줬다")
        if pid not in by_id:
            have = ", ".join(str(d.get("id")) for d in live) or "없음"
            raise ValueError(f"라운드 {rnd} 에 아직 남은 미룬 기록 가운데 {pid} 가 없다(있는 것: {have})")
        picked.append(pid)
    if len(picked) > high - old_high:
        raise ValueError(f"HIGH 로 옮긴 미룬 기록 {len(picked)}건이 이번에 더한 HIGH {high - old_high}건보다 많다")
    for sev, n in (("medium", medium), ("low", low)):
        left = [d for d in live if d.get("severity") == sev and d.get("id") not in picked]
        if findings and len(left) != n:
            raise ValueError(f"라운드 {rnd} 의 {sev.upper()} 를 {n}건으로 고쳐 적는데 그 라운드에 서 있는 기록은 "
                             f"{len(left)}건이다({_finding_list(left)}) — HIGH 로 올린 지적만 `--promote <id>` 로 빼고, "
                             "나머지는 그대로 센다(해소는 다음 라운드 전에 `resolve-finding`)")
        if len(left) > n:
            listing = ", ".join(f"{d.get('id')} «{(d.get('note') or '')[:24]}»" for d in left)
            raise ValueError(f"라운드 {rnd} 의 {sev.upper()} 를 {n}건으로 고쳐 적는데 미룬 기록은 {len(left)}건이다 — "
                             f"HIGH 로 올린 지적을 `--promote <id>` 로 미룬 기록에서 옮긴다({listing})")
    stamp = now()
    for d in live:
        if d.get("id") in picked:
            d["promoted"] = {"to": "high", "at": stamp, "round": rnd}
            if findings or "status" in d:
                # 표지 케이스의 기록은 `--defer` 가 status:"open" 을 적는다. 상태를 같이 옮기지 않으면 «HIGH 로 옮겼는데
                #   열려 있다» 가 되어 그 라운드 개수와 어긋난다.
                d["status"] = "promoted"
    h["amended_from"] = {"high": old_high, "medium": h.get("medium"), "low": h.get("low"), "found_by": old_fb}
    h["amended_at"] = stamp
    if picked:
        h["promoted"] = list(picked)
    h.update(high=high, medium=medium, low=low, found_by=fb)
    v["clean_streak"] = 0
    v["open_medium"], v["open_low"] = medium, low
    _bump_epoch(c, f"검증 라운드 {rnd} 를 Codex 결과로 고쳐 적음 — HIGH {high}건")
    _touch(c, "B4", "wip", f"검증 라운드 {rnd} 를 Codex 결과로 고쳐 적었다 — HIGH {high}건, 재수정 필요")
    _invalidate_after(c, "B4")
    c["gate"] = "UNKNOWN"
    c["source_digest"] = None
    return c


def _severity_counts(a):
    """`--high` (새) 와 `--clean` (옛) 을 하나의 개수 조합으로 모은다.

    하위호환: `--clean true` = HIGH 0 · `--clean false` = HIGH 1. 옛 호출자
    (`qa-defect-verify/SKILL.md`)가 그대로 돈다. 둘을 같이 주는 건 거부한다 — 어긋나면
    어느 쪽이 사실인지 도구가 정할 수 없고, 조용히 한쪽을 고르면 그게 fail-open 이다.
    """
    if a.high is None and a.clean is None:
        die("--high <n> 이 필요하다(옛 호출이면 --clean true|false)")
    if a.high is not None and a.clean is not None:
        die("--high 와 --clean 을 같이 주지 마라 — 어긋났을 때 어느 쪽이 사실인지 알 수 없다")
    high = a.high if a.high is not None else (0 if a.clean == "true" else 1)
    return high, a.medium or 0, a.low or 0


def _add_deferred(c, severity, note):
    """이번(=마지막) 라운드에 남은 것 한 줄. 개수(open_*)와 1:1 로 맞물린다."""
    if severity not in DEFER_SEVERITIES:
        die(f"severity 는 {'/'.join(DEFER_SEVERITIES)} 중 하나다: {severity!r}")
    note = (note or "").strip()
    if len(note) < MIN_FINDING_NOTE:
        die("남은 발견은 «무엇이» 남았는지 한 줄로 적어라(개수만 적으면 나중에 못 고친다)")
    v = c["verify"]
    v.setdefault("deferred", [])
    rec = {"id": f"DEF{len(v['deferred']) + 1}", "round": v["rounds"],
           "severity": severity, "note": note, "at": now()}
    if is_findings_case(c):
        rec["status"] = "open"
    v["deferred"].append(rec)
    om, ol = open_medium_low(c)
    want = {"medium": om, "low": ol}[severity]
    got = len(standing_findings(c, v["rounds"], severity) if is_findings_case(c)
              else [d for d in deferred_of_round(c, v["rounds"]) if d.get("severity") == severity])
    if got > want:
        die(f"라운드 {v['rounds']} 의 {severity.upper()} 는 {want}건으로 기록돼 있는데 {got}건을 적었다 "
            f"— 개수가 틀렸으면 그 라운드를 그렇게 적은 것부터 고쳐라")


def _findings_precheck(c, rnd, medium, low, defers, seen_ids):
    """표지 케이스의 set-verify 를 **적기 전에** 맞춘다 — 그 라운드의 MEDIUM·LOW 개수 == 넘어온 열린 지적 + 새 --defer.

    옛 판은 이 대조를 B6 에서야 해서(I-11) 게이트·기기 검증·격리 검증을 다 태운 뒤에 막혔고, 그나마 마지막
    라운드만 봐서 앞 라운드 지적은 0 을 적으면 사라졌다. 돌려주는 것은 `--seen` 으로 다시 본 기록들이다.
    """
    if not is_findings_case(c):
        if seen_ids:
            die("--seen 은 표지(findings_rev) 케이스만 쓴다 — 옛 케이스는 예전처럼 마지막 라운드에 같은 개수와 "
                "메모를 다시 적는다(--defer)")
        return []
    carried = standing_findings(c, rnd)
    by_id = {d.get("id"): d for d in carried}
    new = []
    for raw in defers:
        sev, note = _parse_defer(raw)
        if sev not in DEFER_SEVERITIES:
            die(f"--defer 의 severity 는 {'/'.join(DEFER_SEVERITIES)} 중 하나다: {raw!r}")
        new.append(sev)
    picked = []
    for sid in seen_ids:
        sid = (sid or "").strip()
        if sid in picked:
            die(f"--seen {sid} 를 두 번 줬다")
        if sid not in by_id:
            die(f"--seen {sid}: 라운드 {rnd} 로 넘어오는 열린 지적이 아니다(넘어오는 것: {_finding_list(carried)}) — "
                "해소한 지적은 다시 보지 않는다. 같은 문제가 다시 나왔으면 `--defer` 로 새로 적는다")
        picked.append(sid)
    notes = {re.sub(r"\s+", "", (d.get("note") or "")): d.get("id") for d in carried}
    redone = [notes[re.sub(r"\s+", "", _parse_defer(raw)[1])] for raw in defers
              if re.sub(r"\s+", "", _parse_defer(raw)[1]) in notes]
    if redone:
        # 옛 안내(«같은 개수와 같은 메모를 다시 적는다»)대로 앞 라운드 지적을 --defer 로 또 적으면 기록이 둘이 된다.
        die(f"앞 라운드에서 넘어온 지적({', '.join(redone)})을 --defer 로 다시 적었다 — 표지 케이스는 기록을 새로 만들지 "
            f"않는다. 그 --defer 줄을 빼고 `--seen {' --seen '.join(redone)}` 로 바꾼다(넘어온 열린 지적은 개수에 그대로 센다)")
    for sev, given in (("medium", medium), ("low", low)):
        car = [d for d in carried if d.get("severity") == sev]
        want = len(car) + new.count(sev)
        if given < want:
            die(f"라운드 {rnd} 의 {sev.upper()} 를 {given}건으로 적는데, 앞 라운드에서 넘어온 열린 지적이 {len(car)}건"
                f"({_finding_list(car)})이고 새로 적는 것이 {new.count(sev)}건이다 — 지적은 해소 근거 없이 사라지지 않는다. "
                f"고쳐졌거나 철회됐거나 새 케이스로 올렸으면 먼저 `resolve-finding {c['id']} DEF<n> --kind fixed|withdrawn|escalated "
                "--ref <근거> --why <사유>` 를 치고, 아직 남았으면 개수에 넣고 `--seen DEF<n>` 으로 다시 본 것을 적는다")
        if given > want:
            die(f"라운드 {rnd} 의 {sev.upper()} 가 {given}건인데 기록은 {want}건이다(넘어온 {len(car)} · 새로 적는 "
                f"{new.count(sev)}) — 새로 나온 것은 `--defer '{sev}: <무엇이 남았나>'` 로 한 줄씩 적는다")
    return [by_id[sid] for sid in picked]


def _parse_defer(raw):
    """`--defer "low: 스낵바가 반 박자 늦게 뜬다"` → ("low", "스낵바가 …")."""
    sev, _, note = (raw or "").partition(":")
    return sev.strip().lower(), note.strip()


def _parse_found_by(raws):
    """`--found-by verifier=2,codex=1` (여러 번 줘도 된다) → {"verifier": 2, "codex": 1}."""
    out = {}
    for raw in raws or []:
        for part in (raw or "").split(","):
            part = part.strip()
            if not part:
                continue
            k, sep, v = part.partition("=")
            k = k.strip()
            if not sep or not v.strip().isdigit():
                die(f"--found-by 는 «주체=개수» 모양이다({'|'.join(FOUND_BY_WRITE)}): {part!r}")
            if k == "gate":
                die("--found-by gate= 는 받지 않는다 — 게이트 빨강(컴파일·analyze·lint·시험 실패)은 HIGH 가 아니라 "
                    "B4 로 돌아가는 일이다(정본 «검증 시작 조건»). 고친 뒤 게이트를 다시 "
                    "초록으로 만들고(set-gate GREEN) B4 를 통과시킨 다음 B5 라운드를 적는다")
            out[k] = out.get(k, 0) + int(v.strip())
    return out


def _round_verifiers(c, rnd, given):
    """이 라운드의 검증자 수. 기본은 원장에 걸린 verifier 증거의 **서로 다른 id 수**다.

    자기신고를 믿지 않는 원장이라, 손으로 적는 숫자보다 이미 걸린 증거를 센다. 증거 없이 끝난
    라운드(게이트·사람이 HIGH 를 찾아 검증자를 안 돌린 경우)만 `--verifiers` 로 적고, 그 값은
    걸린 증거 수보다 작을 수 없다.
    """
    have = len({e.get("verifier_id") for e in panel_votes(c, rnd)})
    if is_metrics_case(c) and given is not None and given != have:
        die(f"새 케이스는 검증자 수를 걸린 증거로만 센다 — 라운드 {rnd} 에 격리 검증자 증거가 {have}명이다"
            f"; {verifier_policy_text(c, rnd)}. --verifiers 를 빼거나 증거를 먼저 건다")
    if given is None:
        if have == 0:
            die(f"라운드 {rnd} 에 걸린 검증자 증거가 없다 — `add-evidence --kind verifier --round {rnd}` 를 "
                "먼저 걸어라(검증자 없이 끝난 라운드면 `--verifiers 0`)")
        return have
    if given < have:
        die(f"라운드 {rnd} 에 검증자 증거가 {have}명 걸려 있는데 --verifiers {given} 으로 적었다")
    return given


def _cmd_amend_round(a, state, c):
    """`set-verify --amend` — 가장 최근 라운드를 Codex 결과로 고쳐 쓴다(amend_verify_round)."""
    if a.clean is not None or a.high is None:
        die("--amend 는 --high <고친 뒤 이 라운드의 HIGH 수> 로 적는다(--clean 은 못 쓴다)")
    if a.mode is not None or a.verifiers is not None:
        die("--amend 는 방식·검증자 수를 고치지 않는다 — --mode·--verifiers 를 빼라")
    h = history_of_round(c, a.round) or {}
    medium = a.medium if a.medium is not None else (h.get("medium") or 0)
    low = a.low if a.low is not None else (h.get("low") or 0)
    try:
        amend_verify_round(c, a.round, a.high, medium, low, _parse_found_by(a.found_by),
                           promote=[x.strip() for x in (a.promote or [])])
    except ValueError as exc:
        die(str(exc))
    for raw in (a.defer or []):
        sev, note = _parse_defer(raw)
        _add_deferred(c, sev, note)
    commit(state, a.file)
    print(f"[qa_case] 라운드 {a.round} 를 Codex 결과로 고쳐 적었다 — HIGH {a.high}건이라 클린이 아니다. "
          "B4 로 돌아가 고친 뒤 다음 라운드를 돌린다")


def cmd_set_verify(a, state):
    c = find(state, a.case)
    if a.amend:
        return _cmd_amend_round(a, state, c)
    if a.promote:
        die("--promote 는 --amend 와 함께만 쓴다 — 이미 적은 라운드의 미룬 지적을 HIGH 로 옮기는 자리다")
    high, medium, low = _severity_counts(a)
    if a.round != c["verify"]["rounds"] + 1:       # 검증자 수를 세기 전에 — 틀린 라운드면 그 안내가 먼저다
        die(f"라운드는 {c['verify']['rounds'] + 1} 이어야 한다(같은 라운드 중복·역행 금지)")
    seen = _findings_precheck(c, a.round, medium, low, a.defer or [], a.seen or [])
    found_by = _parse_found_by(a.found_by)
    if a.mode is None:
        # ⚠️ 옛 형태(--mode 없음)는 표지 없는 옛 케이스에서만 받는다 — 옛 판과 **같은 전이**(이력 없음)다.
        #    새 케이스(`metrics_rev`)는 라운드마다 이력을 남기므로 방식이 필수다(I-12).
        if is_metrics_case(c):
            die("새 케이스는 --mode device|code_capture 가 필수다 — 실빌드 기기에서 검증했으면 device, "
                "기기 없이 코드와 캡처를 정독했으면 code_capture")
        if found_by or a.verifiers is not None:
            die("--found-by·--verifiers 는 라운드 이력을 남길 때(--mode 를 줄 때) 함께 준다 — "
                "옛 형태로 적으려면 둘 다 빼라")
        try:
            apply_verify_round(c, a.round, high, medium, low)
        except ValueError as exc:
            die(str(exc))
    else:
        guard = new_round_guard(c, a.mode)
        if guard:
            die(guard)
        if a.verifiers is not None and a.verifiers < 0:
            die("--verifiers 는 0 이상이다")
        verifiers = _round_verifiers(c, a.round, a.verifiers)
        minimum, _ = verifier_policy(c, a.round)
        if is_metrics_case(c) and next_round_is_b5(c) and verifiers < minimum:
            die(f"새 케이스의 B5 라운드는 서로 다른 격리 검증자 증거 {minimum}명 이상이 먼저 걸려야 한다 — "
                f"라운드 {a.round} 는 {verifiers}명이다; {verifier_policy_text(c, a.round)}")
        if is_rule_case(c) and next_round_is_b5(c) and high == 0:
            # 정본 절 1 — 두 명 가운데 한 명만 결함이라고 해도 결함이다(동수=결함).
            split = sorted({str(v.get("verifier_id")) for v in panel_votes(c, a.round) if v.get("core") != "yes"})
            if split:
                die(f"라운드 {a.round} 의 표 {split} 가 핵심 현상이 남았다(no·unsure)고 했다 — 검증 정책 표지 케이스는 "
                    "한 명만 결함이라고 해도 결함이다. --high 를 1 이상으로 적고 --found-by verifier=<n> 으로 계정한다")
        try:
            apply_verify_round(c, a.round, high, medium, low, mode=a.mode, verifiers=verifiers,
                               found_by=found_by)
        except ValueError as exc:
            die(str(exc))
    for raw in (a.defer or []):
        sev, note = _parse_defer(raw)
        _add_deferred(c, sev, note)
    for d in seen:
        d["last_seen_round"] = a.round
    commit(state, a.file)
    hint = codex_hint(a.round, medium, low, history_of_round(c, a.round) is not None)
    if hint:
        print(hint)


def codex_hint(rnd, medium, low, amendable=True):
    """MEDIUM·LOW 가 많이 나온 라운드면 Codex 에 숨은 HIGH 를 물어보라는 안내(강제하지 않는다).

    `amendable` = 그 라운드에 이력이 있나. 이력 없이(--mode 없이) 적은 옛 형태 라운드는 `--amend` 가
    «이력이 없다» 로 거부하므로, 그 명령 대신 B4 로 되돌리는 길을 안내한다.
    """
    if medium + low < CODEX_HIDDEN_HIGH_MIN:
        return None
    head = (f"[qa_case] 라운드 {rnd} 의 MEDIUM·LOW 합이 {medium + low}건이다(≥{CODEX_HIDDEN_HIGH_MIN}) — "
            "Codex 에 «이 가운데 숨은 HIGH 가 있나» 를 물어볼 라운드다(정족수로 세지 않는다). ")
    if not amendable:
        return head + ("이 라운드는 --mode 없이(이력 없이) 적어서 고쳐 쓸 수 없다 — 숨은 HIGH 가 나오면 "
                       "`set-phase <id> B4 wip` 로 되돌려 고치고 다음 라운드에 적는다")
    return head + ("숨은 HIGH 가 나오면 다음 라운드를 적기 전에 이 라운드를 고쳐 적는다: "
                   f"`set-verify <id> --round {rnd} --amend --high <고친 뒤 HIGH 수> --found-by <원래 주체>,codex=<더한 수> "
                   "[--medium <n> --low <n>] [--promote <DEF id>]`. MEDIUM·LOW 가운데 하나를 HIGH 로 올렸으면 그만큼 "
                   "줄인 수를 적고, 미룬 기록에 있던 그 지적은 `--promote <DEF id>` 로 옮긴다(id 는 `show <id>`)")


def cmd_add_finding(a, state):
    """마지막 라운드에 남은 MEDIUM·LOW 를 뒤늦게 적는다(set-verify 의 `--defer` 와 같은 자리).

    라운드는 되돌려 적을 수 없어서(중복·역행 금지) 이 문이 없으면, 개수만 적고 넘어간 케이스가
    B6 에서 영영 막힌다 — 규칙이 막다른 길이 되면 사람은 규칙을 우회한다.
    """
    c = find(state, a.case)
    if c["verify"]["rounds"] < 1:
        die("검증 라운드가 아직 없다 — `set-verify` 로 라운드를 먼저 기록해라")
    if is_findings_case(c):
        # 표지 케이스는 set-verify 가 개수와 기록을 그 자리에서 맞추므로 «개수만 적고 넘어간» 라운드가 없다.
        #   여기 오는 것은 검증자가 보고했는데 옮겨 적다 빠뜨린 지적이다 — 기록과 함께 그 라운드의 개수도 올려
        #   «개수 == 서 있던 기록» 을 지킨다(그 사실은 기록의 late 와 이력의 late_findings 에 남는다).
        if a.severity not in DEFER_SEVERITIES:
            die(f"severity 는 {'/'.join(DEFER_SEVERITIES)} 중 하나다: {a.severity!r}")
        v = c["verify"]
        key = "open_medium" if a.severity == "medium" else "open_low"
        v[key] = int(v.get(key) or 0) + 1
        h = history_of_round(c, v["rounds"])
        if h is not None:
            h[a.severity] = int(h.get(a.severity) or 0) + 1
        _add_deferred(c, a.severity, a.note)
        v["deferred"][-1]["late"] = True
        if h is not None:
            h.setdefault("late_findings", []).append(v["deferred"][-1]["id"])
        commit(state, a.file)
        return
    _add_deferred(c, a.severity, a.note)
    commit(state, a.file)


def _fixed_ref_kind(ref, root=ROOT):
    """fixed 의 근거가 실물인가 — 레포 안에 있는 파일 경로면 "path", 그 트리 git 이 아는 커밋이면 "commit", 아니면 None."""
    if ref and not os.path.isabs(ref) and ".." not in ref.split("/") and os.path.isfile(os.path.join(root, ref)):
        return "path"
    if re.fullmatch(r"[0-9a-f]{7,40}", ref or ""):
        try:
            r = subprocess.run(["git", "-C", root, "cat-file", "-e", f"{ref}^{{commit}}"],
                               capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.SubprocessError):
            return None
        if r.returncode == 0:
            return "commit"
    return None


def cmd_resolve_finding(a, state):
    """남은 MEDIUM·LOW 하나를 근거와 함께 닫는다(표지 케이스만) — **다음 라운드부터** 남은 지적에서 빠진다.

    종류마다 근거를 실물로 본다: escalated = 원장에 실제로 있는 다른 케이스 id · fixed = 레포에 있는 파일(대개
    회귀 테스트) 경로나 git 이 아는 커밋 · withdrawn = 20자 이상 사유 + 철회를 판단한 검증자(원장의 verifier
    증거에 있는 id 또는 human:<누구>). 해소 기록은 덮어쓰지 않는다.
    """
    c = find(state, a.case)
    if not is_findings_case(c):
        die("resolve-finding 은 표지(findings_rev) 케이스만 쓴다 — 옛 케이스의 I-11 은 해소 기록을 모르고 남은 것으로 "
            "센다(옛 흐름대로 마지막 라운드에 같은 개수와 메모를 다시 적는다)")
    if c["status"] == "closed":
        die("닫힌 케이스다 — 다시 다루려면 `reopen`")
    defs = c["verify"].get("deferred", []) or []
    d = next((x for x in defs if x.get("id") == a.finding), None)
    if d is None:
        die(f"{a.finding} 가 없다(있는 것: {_finding_list(defs)}) — id 는 `show {c['id']}` 로 본다")
    st = finding_status(d)
    if st != "open":
        die(f"{a.finding} 는 이미 {st} 다 — 해소 기록은 덮어쓰지 않는다")
    kind, ref, why = a.kind, (a.ref or "").strip(), (a.why or "").strip()
    need = MIN_WITHDRAW_WHY if kind == "withdrawn" else MIN_RESOLVE_WHY
    if len(why) < need:
        die(f"--why 에 왜 닫는지 {need}자 이상 적는다(지금 {len(why)}자) — 다음 사람이 이 기록만 보고 판단할 수 있어야 한다")
    if not ref:
        die("--ref 가 비었다 — escalated 는 새 케이스 id, fixed 는 테스트 경로나 커밋 sha, withdrawn 은 판단 근거")
    res = {"round": c["verify"]["rounds"] + 1, "kind": kind, "ref": ref, "why": why, "at": now()}
    if kind == "escalated":
        if ref == c["id"] or not any(x.get("id") == ref for x in state.get("cases", [])):
            die(f"--ref 는 원장에 실제로 있는 **다른** 케이스 id 여야 한다: {ref!r} — 먼저 "
                "`new <id> --title … --feature … --raw …` 로 새 케이스를 만든 뒤 그 id 를 준다")
    elif kind == "fixed":
        rk = _fixed_ref_kind(ref)
        if rk is None:
            die(f"--ref {ref!r} 가 이 트리({ROOT})에 있는 파일도, git 이 아는 커밋도 아니다 — 그 지적을 잠근 회귀 테스트 "
                "경로(레포 상대)나 고친 커밋 sha 를 준다")
        res["ref_kind"] = rk
    if kind == "withdrawn" or a.by:
        by = (a.by or "").strip()
        known = sorted({e.get("verifier_id") for e in ev(c, "verifier") if e.get("verifier_id")})
        if not by:
            die("withdrawn 은 --by 가 필요하다 — 철회를 판단한 검증자 id(원장의 verifier 증거에 있는 것)나 human:<누구>")
        if not (by in known or (by.startswith("human:") and len(by.strip()) > len("human:") + 1)):
            die(f"--by {by!r} 는 이 케이스의 검증자가 아니다(있는 것: {known or '없음'}) — 사람이 판단했으면 human:<누구>")
        res["by"] = by
    d["status"] = kind
    d["resolved"] = res
    commit(state, a.file)
    print(f"[qa_case] {a.finding} 를 {kind} 로 닫았다 — 라운드 {res['round']} 부터 남은 지적에서 빠진다"
          "(보고서는 이 기록을 해소 근거와 함께 싣는다)")


def _file_line_problem(text):
    """`파일:라인` 근거가 이 레포에 실재하나 — 문제 문장 또는 None(add-evidence --kind cause 와 같은 기준)."""
    m = FILE_LINE_RE.search(text or "")
    if not m:
        return "`파일:라인` 근거가 없다"
    f = os.path.join(ROOT, m.group(1))
    if not os.path.isfile(f):
        return f"가리키는 파일이 없다: {m.group(1)}"
    n = sum(1 for _ in open(f, encoding="utf-8", errors="replace"))
    if int(m.group(2)) > n:
        return f"라인이 파일 범위를 벗어난다: {m.group(0)} (파일 {n}줄)"
    return None


def cmd_ack_analysis(a, state):
    """검증 정책 표지 케이스가 B5 3라운드에도 HIGH 를 냈을 때의 원인 분석을 적는다 — 이 기록이 있어야 4라운드가 열린다.

    정본 절 4: 격리 에이전트를 붙여 «왜 같은 오류가 계속 나는가» 를 파일:라인 근거로 밝힌다. 원인이 정책 충돌이면 ⛔ 로
    사용자에게 다시 묻고(`add-block` 을 먼저 하고 그 id 를 --block 으로) 답을 받은 뒤 진행하고, 아니면 한 번 더 고쳐
    4라운드를 돈다. 분석 기록은 덮어쓰지 않는다.
    """
    c = find(state, a.case)
    if not is_rule_case(c):
        die("ack-analysis 는 검증 정책 표지(verify_rule) 케이스만 쓴다 — 표지 없는 케이스는 지금 규칙대로 B5 상한에서 "
            "`verify-close`·`park`·`verify-override` 로 간다")
    if c["status"] == "closed":
        die("닫힌 케이스다 — 다시 다루려면 `reopen`")
    if phase(c, "B5") in ("pass", "na"):
        die("B5 가 이미 끝났다 — 원인 분석은 B5 가 열려 있을 때 적는다")
    esc = escalation_rounds(c)
    failed = rule_failed_rounds(c)
    if not failed:
        die(f"원인 분석은 B5 {RULE_ANALYSIS_ROUND}라운드 이상에서 HIGH 가 나왔을 때 적는다 — 지금 B5 {esc}라운드이고 "
            f"{RULE_ANALYSIS_ROUND}라운드 이상에 결함 라운드가 없다")
    if rule_analysis(c) is not None:
        die("이미 원인 분석이 적혀 있다 — 분석 기록은 덮어쓰지 않는다")
    k = failed[0]
    by = (a.by or "").strip()
    if len(by) < 2:
        die("--by 에 원인을 분석한 격리 에이전트를 적는다(자평 금지 — 고친 쪽이 아닌 에이전트)")
    cause = (a.cause or "").strip()
    if len(cause) < MIN_ANALYSIS_CAUSE:
        die(f"--cause 에 «왜 같은 오류가 계속 나는가» 를 {MIN_ANALYSIS_CAUSE}자 이상, 파일:라인 근거와 함께 적는다")
    prob = _file_line_problem(cause)
    if prob:
        die(f"--cause 의 근거를 확인하지 못했다 — {prob}")
    conflict = a.policy_conflict == "yes"
    block = (a.block or "").strip() or None
    if conflict:
        if not block:
            die(f"정책 충돌이면 먼저 `add-block {c['id']} --q '<사용자에게 물을 것>'` 으로 묻고 그 id 를 --block 으로 준다")
        if _block_of(c, block) is None:
            die(f"⛔ {block} 이 이 케이스에 없다(있는 것: {[b.get('id') for b in c.get('blocks', [])] or '없음'})")
        prob = conflict_block_problem(c, {"block": block}, k)
        if prob and "먼저 열렸다" in prob:
            die(prob)
    elif block:
        die("--block 은 --policy-conflict yes 일 때만 준다")
    c.setdefault("b5_analyses", []).append({
        "b5_round": k, "rounds_done": c["verify"]["rounds"], "by": by, "cause": cause,
        "policy_conflict": conflict, "block": block, "at": now()})
    commit(state, a.file)
    if conflict:
        print(f"[qa_case] 원인 분석을 적었다(정책 충돌) — ⛔ {block} 의 답을 `resolve-block` 으로 받은 뒤, 답에 따라 고치고 "
              f"{RULE_REPORT_ROUND}라운드를 돌거나 `verify-close` 로 닫는다")
    else:
        print(f"[qa_case] 원인 분석을 적었다 — 고치고(B4) 게이트를 초록으로 만든 뒤 {RULE_REPORT_ROUND}라운드"
              f"(격리 검증자 {RULE_VERIFIERS}명 · 실빌드 기기)를 돈다")


def cmd_add_triage(a, state):
    """검증 정책 표지 케이스의 마무리 정리 — B5 를 마친 뒤 마지막 라운드 MEDIUM·LOW 하나에 항목 하나를 적는다(정본 절 5~7).

    항목 = 상세 내용 · 고치는 방법 · 영향 · 난이도 · 시간(H·M·L) · 상태(fixed|reported). 상태는 판정(triage_must_fix ·
    TRIAGE_FIX_RULE)과 정확히 같아야 한다 — 고쳐야 하는 항목은 fixed 만, 고칠 대상이 아닌 항목은 reported 만 받는다. fixed 는 근거(회귀 테스트 경로나 커밋)를 받고, 그 지적(DEF)을 fixed 로 같이
    닫는다(다음 라운드부터 남은 지적에서 빠진다 — resolve-finding 과 같은 기록). 고친 뒤에는 게이트를 다시 초록으로
    만들어야 B6 가 통과한다(triage_problems). 항목은 덮어쓰지 않는다.
    """
    c = find(state, a.case)
    if not is_rule_case(c):
        die("add-triage 는 검증 정책 표지(verify_rule) 케이스만 쓴다 — 표지 없는 케이스는 지금처럼 `--defer` 로 남기고 "
            "B6 보고서에 싣는다")
    if c["status"] == "closed":
        die("닫힌 케이스다 — 다시 다루려면 `reopen`")
    if phase(c, "B5") != "pass":
        die("마무리 정리는 B5 를 통과한 뒤 한 번 한다(정본 절 5) — 대상은 검증을 마친 마지막 라운드의 MEDIUM·LOW 다")
    if phase(c, "B6") == "pass":
        die("B6 가 이미 통과했다 — 마무리 정리는 B6 전에 한다")
    last = c["verify"]["rounds"]
    standing = standing_findings(c, last)
    d = next((x for x in standing if x.get("id") == a.finding), None)
    if d is None:
        die(f"{a.finding} 는 마지막 라운드 {last} 에 서 있는 MEDIUM·LOW 가 아니다(있는 것: {_finding_list(standing)}) — "
            "앞 라운드 것은 마무리 정리 대상이 아니다")
    if any(t.get("finding") == a.finding for t in triage_items(c, last)):
        die(f"{a.finding} 의 마무리 정리 항목이 이미 있다 — 덮어쓰지 않는다")
    detail, how = (a.detail or "").strip(), (a.how or "").strip()
    if len(detail) < MIN_FINDING_NOTE or len(how) < MIN_FINDING_NOTE:
        die(f"--detail(상세 내용)과 --how(고치는 방법)를 각각 {MIN_FINDING_NOTE}자 이상 적는다 — 다음 사람이 이 기록만 보고 고칠 수 있어야 한다")
    item = {"impact": a.impact, "difficulty": a.difficulty, "time": a.time}
    rule = triage_rule_of(c)        # 1라운드 종료 케이스면 MEDIUM 은 모두 고친다(ONE_ROUND_MED_MAX 주석)
    must = triage_must_fix({**item, "severity": d.get("severity")}, rule)
    if a.status == "reported" and must:
        die(f"{a.finding} 는 고쳐야 하는 항목이다(기준 {rule} · 종합 {triage_overall(item)}): 고친 뒤 "
            "`--status fixed --ref <회귀 테스트 경로나 커밋 sha>` 로 적는다")
    if a.status == "fixed" and not must:
        # 정본 절 7 «남은 항목은 고치지 않고 보고서에 넣는다» — 상태는 판정과 정확히 같아야 한다.
        die(f"{a.finding} 는 고칠 대상이 아니다(기준 {rule} · 종합 {triage_overall(item)}): 고치지 않고 "
            "`--status reported` 로 남겨 보고서에 싣는다. 이미 고쳤으면 그 변경을 되돌린다")
    ref = (a.ref or "").strip()
    rk = rng = None
    doc_card = bool(getattr(a, "doc_card", False))
    if doc_card and a.status != "fixed":
        die("--doc-card 는 --status fixed 와 같이 쓴다 — 케이스 카드 문서로 고친 근거를 받는 표지다. 남기는 항목은 근거를 받지 않는다")
    if a.status == "fixed":
        if not ref:
            die("fixed 는 --ref 가 필요하다 — 고친 커밋 sha 나 그 지적을 잠근 회귀 테스트 경로(레포 상대)")
        _brec, bwhy = branch_check(c)
        if bwhy:
            die(bwhy)
        if doc_card:
            # 지적이 케이스 카드 문서에 관한 것(문서 오기·표기·기획서 대조 줄)일 때만 — 근거는 봉인 뒤 그 케이스 카드 폴더를 바꾼
            #   커밋이나 그 폴더에서 바뀐 파일이다. 코드 커밋·다른 케이스 카드는 받지 않는다. 봉인 대상이 아니다(triage_unsealed).
            frm, to, commits, files, why = triage_card_range(c)
            if why:
                die(why)
            if triage_ref_in_range(ref, commits, files) is None:
                die(f"--ref {ref!r} 는 마지막 봉인(HEAD {str(frm)[:9]}) 뒤 지금 HEAD({str(to)[:9]})까지 이 케이스 카드 폴더"
                    f"({card_dir(c)})를 바꾼 커밋이나 그 폴더에서 바뀐 파일이 아니다(바뀐 카드 파일: {files[:6] or '없음'}). "
                    "--doc-card 는 케이스 카드 문서에 관한 지적을 그 문서로 고쳤을 때만 쓴다")
            rk = "card"
        else:
            # 근거는 레포에 있기만 하면 안 된다 — 마지막 봉인 뒤에 들어온 커밋이거나 그 구간에서 바뀐 파일이어야 한다.
            frm, to, commits, files, why = triage_range(c)
            if why:
                die(why)
            rk = triage_ref_in_range(ref, commits, files)
            if rk is None:
                die(f"--ref {ref!r} 는 마지막 봉인(HEAD {str(frm)[:9]}) 뒤 지금 HEAD({str(to)[:9]})까지의 구간에 없다 — 그 구간의 "
                    f"커밋이거나 그 구간에서 바뀐 파일이어야 한다(이 구간에서 바뀐 파일: {files[:6] or '없음'}). 고친 커밋을 먼저 "
                    "이 브랜치에 올린다. 지적이 케이스 카드 문서({card_dir(c)})에 관한 것이고 그 문서로 고쳤으면 --doc-card 를 준다")
        rng = {"from_head": frm, "to_head": to, "match": rk}
    elif ref:
        die("reported 는 --ref 를 받지 않는다 — 고치지 않고 보고서에 남기는 항목이다")
    tid = f"TRI{len(c.get('triage') or []) + 1}"
    rec = {"id": tid, "finding": a.finding, "round": last, "severity": d.get("severity"), "detail": detail, "how": how,
           **item, "overall": triage_overall(item), "fix_rule": rule, "must_fix": must,
           "status": a.status, "at": now()}
    if a.status == "fixed":
        rec.update(ref=ref, ref_kind=rk, range=rng)
        if doc_card:
            rec["doc_card"] = True
        if finding_status(d) == "open":
            d["status"] = "fixed"
            d["resolved"] = {"round": last + 1, "kind": "fixed", "ref": ref, "ref_kind": rk,
                             "why": f"마무리 정리 {tid}: {how}", "at": rec["at"], "triage": tid}
    if is_evidence_case(c):
        rec["epoch"] = fix_epoch(c)
    c.setdefault("triage", []).append(rec)
    commit(state, a.file)
    left = triage_problems(c)
    print(f"[qa_case] {tid}({a.finding}) — 종합 {rec['overall']} · {'고쳐야 하는 항목' if must else '보고서에 남기는 항목'} · "
          f"{a.status}")
    if left:
        print("[qa_case] 마무리 정리에 남은 것: " + "; ".join(left))
    else:
        print("[qa_case] 마무리 정리를 마쳤다 — B6 로 간다(남긴 항목은 보고서에 싣는다)")


# 게이트 로그를 «봤다» 고 하려면 읽어야 한다. 파일 존재만 보면 RED 로그도 GREEN 이 된다 —
# 그리고 문서가 시키는 `( … ) 2>&1 | tee $LOG` 는 pipefail 이 없으면 종료코드가 tee 것(0)이라
# 셸도 실패를 안 알려준다. «local_ci 종료코드가 tail 것으로 덮인다» 는 실제로 겪은 실패다.
# ⚠️ **두 경로가 서로 다른 문구를 찍는다.** 게이트 진입점은 `scripts/remote_ci.sh` 인데,
#   그건 성공 시 "게이트 통과" 라고 찍고 "ALL GREEN" 은 `local_ci.sh` 만 찍는다. 옛날엔 여기가
#   "ALL GREEN" 하나만 받아서, 정책대로 원격으로 돌린 사람이 원장에서 거부당하고 **`--force-local`
#   로 떠밀리는** 상태였다 — 정책이 스스로를 배신하는 자리였다.
#   둘 다 받되, 아무 문자열이나 받지는 않는다(아래 GATE_BAD_MARKS 와 짝).
GATE_OK_MARKS = (
    "ALL GREEN",        # local_ci.sh (러너에서 · 또는 --force-local)
    "게이트 통과",       # remote_ci.sh (dispatch 후 결과까지 기다린 경우)
)
GATE_OK_MARK = GATE_OK_MARKS[0]                  # 메시지용 대표값(하위호환)
GATE_BAD_MARKS = ("FAIL:", "Some tests failed", "error •", "Error:", "✗")
# ⚠️ **요약 줄이 있으면 그것이 정본이다.** `local_ci.sh` 는 마지막에 `::rcm::summary::ALL GREEN`
#   (또는 실패 요약)을 한 줄 찍는다. 그 위의 본문엔 게이트가 **일부러** 찍는 실패 문구가 있다 —
#   QA 하네스 자기검증(`orchestrator_test.py`)이 가짜 스텝을 돌려 `[orch] step 0 … FAIL:` 을
#   출력한다(ALL GREEN 인데 set-gate 가 거부한 일이 있었다). 그래서 요약 줄이
#   있는 로그는 마크 스캔을 건너뛰고 요약으로만 판정하고, 요약 줄이 없는 로그(옛 형식·손으로
#   돌린 local_ci)만 GATE_OK_MARKS/GATE_BAD_MARKS 로 본다. 요약이 초록이 아니면 본문에
#   «ALL GREEN» 이 있어도 거부한다 — 이쪽은 예전보다 조인다.
GATE_SUMMARY_PREFIX = "::rcm::summary::"
# ⚠️ 초록 요약 뒤에 mutation testing 모드와 재사용 수가 붙는다 —
#   `::rcm::summary::ALL GREEN · mutation auto(재사용 9 · 실행 1)`. 그래서 «정확히 ALL GREEN» 이 아니라
#   «ALL GREEN» 하나이거나 «ALL GREEN · » 로 시작하는 요약을 초록으로 본다. `ALL GREENISH`·`ALL GREEN?` 같은
#   비슷한 말은 받지 않는다(구분자까지 맞아야 한다).
GATE_SUMMARY_TAIL_SEP = " · "


def gate_log_verdict(body):
    """(ok, why). ok=True 면 초록. why 는 거부 사유(ok=True 면 빈 문자열)."""
    if not (body or "").strip():
        return False, "게이트 로그가 비었다 — 게이트를 실제로 돌린 출력을 붙여라"
    summ = [ln.strip() for ln in body.splitlines() if ln.strip().startswith(GATE_SUMMARY_PREFIX)]
    if summ:
        last = summ[-1][len(GATE_SUMMARY_PREFIX):].strip()
        if last == GATE_OK_MARK or last.startswith(GATE_OK_MARK + GATE_SUMMARY_TAIL_SEP):
            return True, ""
        return False, f"게이트 요약 줄이 초록이 아니다({GATE_SUMMARY_PREFIX}{last})"
    if not any(m in body for m in GATE_OK_MARKS):
        return False, (f"게이트 로그에 통과 표시가 없다(«{'» 또는 «'.join(GATE_OK_MARKS)}») — 통과한 출력이 아니다. "
                       "⚠️ `| tee` 로 받았다면 `set -o pipefail` 없이는 종료코드가 tee 것(0)이라 "
                       "실패가 가려진다. 파이프 앞 명령의 종료코드를 확인해라")
    hit = [m for m in GATE_BAD_MARKS if m in body]
    if hit:
        return False, f"게이트 로그에 실패 표시가 있다({', '.join(hit)}) — 초록이 아니다"
    return True, ""


def _read_gate_log(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


# 원장이 박는 게이트 로그 경로는 **스크립트가 정한다** — `--log` 를 그대로 쓰지 않는다.
#
# ⚠️ 왜. `--log` 는 관례상 `build/gate.log` 하나다. 그래서 그 경로를 그대로 박으면
#   ①케이스마다 같은 경로를 가리키고 ②같은 워크트리에서 게이트를 다시 돌리면 앞 로그가
#   **덮어써진다.** 그러면 게이트를 두 번 이상 돌린 케이스는 R08(원장 증거 해시)을 영영
#   못 넘는다 — 그렇게 gate 증거가 소실되어
#   B6 보고서 담당이 모두 같은 자리에서 멈춘 일이 있었다.
# ⚠️ **그리고 되받아도 복원이 안 된다.** `rcm logs <N>` 출력은 바이트 단위로 안정적이지 않다
#   (`server: found <호스트> …` 탐색 줄이 붙었다 말았다 하고 `[rcm] checked out <sha>` 도 갈린다).
#   같은 잡을 다시 받아 해시를 떠 보니 원본과 달랐다 — 해시로 되짚는 복구가 원리적으로 없다.
#   그래서 **기록하는 순간 사본을 뜨는 것**이 유일한 방어다.
# ⚠️ 사본도 `build/` 라 gitignore 다. 「워크트리를 지우면 사라진다」는 성질은 그대로 남고,
#   그건 회차 트리로 모으는 `qa-batch/scripts/collect_evidence.py` 가 맡는다. 여기서 없애는 것은
#   **덮어쓰기와 케이스 간 충돌** 둘이다.
GATE_EVIDENCE_DIR = ("build", "evidence")


def _safe_case_dirname(case_id):
    """케이스 id 를 디렉토리 한 칸으로 — id 는 자유 문자열이라 `/`·`..` 가 들어올 수 있다."""
    name = re.sub(r"[^A-Za-z0-9._-]", "-", str(case_id)).strip("-.") or "case"
    return name


def gate_log_dest(c, root=ROOT):
    """이 케이스의 다음 게이트 로그 자리(레포 루트 기준 상대경로).

    번호는 «그 케이스의 기존 gate 증거 수 + 1». 그 자리에 파일이 이미 있으면 **절대 덮지 않고**
    다음 번호로 민다 — 원장이 비어 있는데 디스크에 남아 있는 경우(원장을 바꿔 끼웠다·복구했다)에도
    앞 증거를 뭉개지 않기 위해서다.
    """
    rel_dir = os.path.join(*GATE_EVIDENCE_DIR, _safe_case_dirname(c["id"]))
    n = sum(1 for e in c.get("evidence", []) if e.get("kind") == "gate") + 1
    while True:
        rel = os.path.join(rel_dir, f"gate-{n:02d}.log")
        if not os.path.exists(os.path.join(root, rel)):
            return rel
        n += 1


GATE_SUMMARY_REL = os.path.join("build", "gate-summary.json")     # gate_batch.py run 이 그 트리에 남기는 요약


def _log_result_json(body):
    """게이트 로그 안의 rcm 결과 JSON 한 줄(맨 뒤의 것) → dict, 없으면 빈 dict. gate_batch.last_result_json 과 같은 꼴 —
    `{` 로 시작하고 job_id 나 id 가 든 줄이다. 기다린 잡은 source.sha, --no-wait 는 맨 위 sha 에 검사한 sha 가 온다."""
    for line in reversed((body or "").splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict) and (d.get("job_id") or d.get("id")):
                return d
    return {}


def _result_sha(rj):
    src = rj.get("source")
    for v in (rj.get("sha"), src.get("sha") if isinstance(src, dict) else None):
        if isinstance(v, str) and re.fullmatch(r"[0-9a-f]{7,40}", v):
            return v
    return None


def _result_job(rj):
    v = rj.get("job_id") or rj.get("id")
    if isinstance(v, int) and not isinstance(v, bool):
        return str(v)
    return v if isinstance(v, str) and v.isdigit() else ""


def _read_gate_summary(path, head, log_sha=None):
    """gate_batch.py 가 쓰는 build/gate-summary.json 을 읽는다 → (요약 dict, 문제 목록).

    초록이고(도는 중이 아니고), 검사한 sha 가 지금 HEAD 이고, 요약이 말하는 원본 로그가 지금 --log 로 준 로그여야 한다."""
    full = path if os.path.isabs(path) else os.path.join(ROOT, path)
    try:
        raw = open(full, "rb").read()
        sm = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return None, [f"게이트 요약을 못 읽었다({path}: {exc})"]
    if not isinstance(sm, dict):
        return None, [f"게이트 요약이 객체가 아니다({path})"]
    probs = []
    if sm.get("schema_version") != 1:
        probs.append(f"게이트 요약의 schema_version 이 1 이 아니다({sm.get('schema_version')!r})")
    if sm.get("status") != "green" or sm.get("failure_type") == "running":
        probs.append(f"게이트 요약이 초록이 아니다(status={sm.get('status')!r} · failure_type={sm.get('failure_type')!r})")
    src = str(sm.get("source_sha") or "")
    if not (len(src) >= 7 and head and head.startswith(src)):
        probs.append(f"게이트 요약의 source_sha({src[:9] or '없음'})가 지금 HEAD({(head or '?')[:9]})가 아니다")
    if log_sha and sm.get("log_sha256") and sm["log_sha256"] != log_sha:
        probs.append("--log 로 준 로그가 요약이 말하는 게이트의 원본 로그가 아니다(sha256 이 다르다)")
    return {"path": path, "sha256": hashlib.sha256(raw).hexdigest(), "status": sm.get("status"),
            "source_sha": src, "job_id": sm.get("job_id"), "log_sha256": sm.get("log_sha256")}, probs


def cmd_set_gate(a, state):
    c = find(state, a.case)
    flagged = is_evidence_case(c)
    if a.value == "GREEN":
        brec = None
        if flagged:
            # D2 — 이 트리가 그 케이스 브랜치에 서 있어야 게이트 기록·지문·봉인이 그 수정을 말한다. 그것부터 말한다.
            brec, bwhy = branch_check(c)
            if bwhy:
                die(bwhy)
        if not a.log or not os.path.exists(os.path.join(ROOT, a.log)):
            die("초록은 자기신고로 못 만든다 — `--log <게이트 출력 파일>` 을 붙여라")
        body = _read_gate_log(os.path.join(ROOT, a.log))
        if body is None:
            die("게이트 로그를 읽을 수 없다")
        ok, why = gate_log_verdict(body)
        if not ok:
            die(why)
        # ── 게이트 결합 — 이 로그가 «지금 HEAD 의 full 게이트» 인가를 그 트리의 기록으로 본다.
        head = git_head(ROOT)
        bind, bprobs = gate_binding(ROOT, head, body)
        _rname, rec, _rpath = read_gate_record(ROOT)
        log_sha = sha256(os.path.join(ROOT, a.log))
        summary_path = getattr(a, "summary", None)
        if not summary_path and flagged:
            # 표지 케이스는 그 트리에 요약이 있으면 그것이 정본이다 — 기록 파일은 빨간 full 게이트도 남긴다.
            auto = os.path.join(ROOT, GATE_SUMMARY_REL)
            if os.path.isfile(auto) and not os.path.islink(auto):
                summary_path = GATE_SUMMARY_REL
        summary = None
        if summary_path:
            summary, sprobs = _read_gate_summary(summary_path, head, log_sha)
            if summary is not None and rec and str(summary.get("job_id")) != str(rec["job"]):
                sprobs.append(f"게이트 요약의 잡 #{summary.get('job_id')} 와 그 트리 기록의 잡 #{rec['job']} 가 다르다")
            if sprobs:
                die("게이트 요약이 이 초록을 뒷받침하지 않는다 — " + "; ".join(sprobs)
                    + ". 요약이 정본이라 기록과 상관없이 받지 않는다. 같은 HEAD 로 "
                    "`qab gate_batch.py run --worktree <이 트리>` 를 다시 내고 그 로그(build/gate.log)로 부른다")
        rj = _log_result_json(body) if flagged else {}
        if rj:
            # 로그 안 rcm 결과 JSON 이 말하는 검사 대상이 지금 HEAD 여야 한다 — 다른 커밋의 초록 로그를 걸지 못하게.
            rs, rst, rjob = _result_sha(rj), rj.get("state"), _result_job(rj)
            rprobs = []
            if not (rs and head and head.startswith(rs)):
                rprobs.append(f"결과 JSON 이 검사한 sha({(rs or '없음')[:9]})가 지금 HEAD({(head or '?')[:9]})가 아니다")
            if rst and rst != "succeeded":
                rprobs.append(f"결과 JSON 의 state 가 succeeded 가 아니다({rst!r})")
            if rec and rjob and rjob != str(rec["job"]):
                rprobs.append(f"결과 JSON 의 잡 #{rjob} 이 그 트리 기록의 잡 #{rec['job']} 이 아니다")
            if rprobs:
                die("이 게이트 로그는 지금 코드의 초록이 아니다 — " + "; ".join(rprobs)
                    + ". 지금 HEAD 로 낸 게이트의 로그를 그대로 준다")
        if flagged and bind and bind["source"] == "qa-batch-gate-job" and summary is None:
            bind, bprobs = None, [f"게이트 요약({GATE_SUMMARY_REL})이 없다 — qa-batch-gate-job 은 빨간 full 게이트도 남겨서 "
                                  "기록만으로는 초록인지 모른다. 요약은 `qab gate_batch.py run --worktree <이 트리>` 이 남긴다"]
        unbound_why = (getattr(a, "unbound_why", None) or "").strip()
        if unbound_why and bind:
            die("게이트 기록이 지금 HEAD 의 full 게이트와 맞는데 --unbound-why 를 줬다 — 결합이 되면 사유는 필요 없다(빼라)")
        if flagged:
            if bprobs and len(unbound_why) < MIN_UNBOUND_WHY:
                die("이 초록을 게이트 기록에 묶지 못했다 — " + "; ".join(bprobs)
                    + f". 기록 없이 받아야 하는 사정이면 `--unbound-why '<{MIN_UNBOUND_WHY}자 이상 사유>'` 를 준다"
                    "(그 사유가 증거에 남는다)")
            dirty = tracked_changes(ROOT)
            if dirty is None:
                die("작업 트리 상태를 못 읽었다(git) — 게이트가 본 코드와 봉인할 코드가 같은지 확인할 수 없다")
            if dirty:
                die(f"원장 폴더 밖 추적 파일에 커밋하지 않은 변경이 있다({len(dirty)}건: "
                    + ", ".join(ln.strip() for ln in dirty[:5])
                    + ") — 게이트는 푸시된 커밋을 봤는데 봉인은 이 작업 트리를 찍는다. 커밋·푸시하고 게이트를 다시 내거나, "
                    f"의도하지 않은 변경이면 `git -C {ROOT} diff` 로 보고 되돌린다")
        dg = source_digest()
        reseal = None
        tseal = None
        carry = None
        # 검증 정책 표지 케이스의 마무리 정리(정본 절 6 «고친 뒤에는 게이트를 다시 초록으로»). B5 를 통과한 뒤 마지막 라운드의
        #   MEDIUM·LOW 를 고쳤다고 적었으면(add-triage --status fixed) 수정 내용 지문이 B5 봉인과 달라지는 것이 정상이다.
        #   그 초록은 재봉인(reseals — 지문이 같아야 한다)이 아니라 마무리 정리 봉인(triage_seals)으로 받는다. 덮을 새 항목이
        #   없는데 지문이 바뀌었으면 예전처럼 거부한다. 표지 없는 케이스는 이 갈래를 타지 않는다.
        uncovered = triage_unsealed(c) if (flagged and is_rule_case(c) and c.get("b5_seal")) else []
        triage_track = bool(flagged and is_rule_case(c) and c.get("b5_seal") and (uncovered or c.get("triage_seals")))
        if triage_track and (uncovered or dg != c.get("source_digest")):
            prev = effective_seal(c)
            cur = seal_now(ROOT, prev.get("base_ref"))
            if prev.get("patch_algo") != PATCH_ALGO:
                die(f"B5 봉인의 지문 셈법({prev.get('patch_algo') or '옛 git patch-id'})이 지금 셈법({PATCH_ALGO})과 달라 "
                    "수정 내용을 대조할 수 없다 — "
                    f"`set-phase {c['id']} B4 wip` 로 되돌리고 B4·B5 를 다시 돈다")
            if not cur.get("patch_id"):
                die(f"수정 내용 지문을 세지 못했다(base {cur.get('base_ref')} · HEAD {str(cur.get('head') or '?')[:9]}) — "
                    "마무리 정리 봉인을 남길 수 없다. 이 트리가 케이스 브랜치에 서 있고 수정이 커밋돼 있어야 한다")
            if not uncovered and cur["patch_id"] != prev.get("patch_id"):
                die(f"마무리 정리 봉인 뒤 수정 내용이 바뀌었다(지문 {str(prev.get('patch_id'))[:12]} → {cur['patch_id'][:12]}) — "
                    f"마무리 정리에서 더 고쳤으면 그 항목을 `add-triage {c['id']} <DEF id> … --status fixed --ref …` 로 먼저 "
                    f"적는다. 그 밖의 변경이면 `set-phase {c['id']} B4 wip` 로 되돌리고 B4·B5 를 다시 돈다")
            # 이 봉인 구간(앞 봉인 HEAD..지금 HEAD)에서 바뀐 파일을 남기고, 새로 덮는 고친 항목의 근거가 그 구간 안에 있는지 다시
            #   본다. 근거로 설명되지 않는 파일(unexplained_files)은 막지 않고 남기고 알린다 — 근거 커밋 안에 섞인 무관한 변경까지는
            #   기계로 가르지 못한다(qa-defect-verify §5 의 한계 한 줄).
            frm, _to, commits, files, rwhy = triage_range(c, to=cur["head"])
            if rwhy:
                die(rwhy)
            by_id = {t.get("id"): t for t in triage_items(c, c["verify"]["rounds"])}
            explained = set()
            for tid in uncovered:
                t = by_id.get(tid) or {}
                m = triage_ref_in_range(t.get("ref"), commits, files)
                if m is None:
                    die(f"{tid} 의 고친 근거({t.get('ref')!r})가 이 봉인 구간(HEAD {str(frm)[:9]}..{cur['head'][:9]})에 없다 — 그 구간의 "
                        "커밋이거나 그 구간에서 바뀐 파일이어야 한다")
                explained.update([t.get("ref")] if m == "path" else commit_files(t.get("ref")))
            if uncovered and cur["patch_id"] == prev.get("patch_id"):
                # 고쳤다고 적은 항목이 있는데 수정 내용 지문이 그대로면 고친 코드가 이 브랜치에 없다(되돌렸거나 원장만 바꿨다).
                die(f"고쳤다고 적은 항목 {uncovered} 이 있는데 수정 내용 지문이 앞 봉인과 같다({cur['patch_id'][:12]}) — 고친 코드가 "
                    "이 브랜치에 커밋돼 있지 않다. 고친 커밋을 올린 뒤 게이트를 다시 내고 부른다")
            unexplained = [f for f in files if uncovered and f not in explained]
            tseal = {"at": now(), "from_digest": c.get("source_digest"), "to_digest": dg, "head": cur["head"],
                     "base_sha": cur["base_sha"], "base_ref": cur["base_ref"], "patch_id": cur["patch_id"],
                     "patch_algo": PATCH_ALGO, "from_patch_id": prev.get("patch_id"), "from_head": frm,
                     "items": [t.get("id") for t in triage_items(c, c["verify"]["rounds"]) if t.get("status") == "fixed"],
                     "new_items": list(uncovered), "files": files, "unexplained_files": unexplained,
                     "gate_job": (bind or {}).get("job")}
        elif flagged and c.get("b5_seal") and dg != c.get("source_digest"):
            # B5 를 통과한 수정에 새 지문을 박으려 한다 — 수정 내용이 그대로인지(수정 내용 지문) 다시 센다.
            prev = effective_seal(c)
            cur = seal_now(ROOT, prev.get("base_ref"))
            if prev.get("patch_algo") != PATCH_ALGO:
                die(f"B5 봉인의 지문 셈법({prev.get('patch_algo') or '옛 git patch-id'})이 지금 셈법({PATCH_ALGO})과 달라 "
                    "수정 내용을 대조할 수 없다. 수정 내용이 B5 검증 뒤에 바뀌었는지 모르니 B4 부터 다시 해야 한다 — "
                    f"`set-phase {c['id']} B4 wip` 로 되돌리고 B4·B5 를 다시 돈다")
            if not cur.get("patch_id") or cur["patch_id"] != prev.get("patch_id"):
                # B5 이어받기(B5_CARRY_WHERE 주석): 봉인 뒤 바뀐 파일이 모두 화면과 무관하면 B5 판정을 이어받아 재봉인한다.
                paths, cwhy = (b5_carry_problem(prev, cur) if cur.get("patch_id")
                               else (None, "지금 수정 내용 지문을 세지 못했다"))
                if cwhy:
                    die(f"수정 내용이 B5 검증 뒤에 바뀌었다. B4 부터 다시 해야 한다. 수정 내용 지문 "
                        f"{str(prev.get('patch_id'))[:12]} → {str(cur.get('patch_id') or '못 셌다(git·base 확인)')[:24]}"
                        f"(봉인 HEAD {str(prev.get('head'))[:9]} · 지금 {str(cur.get('head'))[:9]} · base {cur.get('base_ref')}). "
                        f"화면과 무관한 변경이 아니라 판정을 이어받지 않는다({cwhy}). "
                        f"`set-phase {c['id']} B4 wip` 로 되돌리고, 고친 코드로 게이트·수정 후 캡처·B5 라운드를 다시 돈다")
                carry = _carry_record(c, prev, cur, paths, "set-gate")
            reseal = {"at": now(), "from_digest": c.get("source_digest"), "to_digest": dg, "head": cur["head"],
                      "base_sha": cur["base_sha"], "base_ref": cur["base_ref"], "patch_id": cur["patch_id"],
                      "patch_algo": PATCH_ALGO, "gate_job": (bind or {}).get("job")}
            if carry:
                reseal["carried"] = True
        elif not flagged and phase(c, "B5") == "pass" and dg != c.get("source_digest"):
            print("[qa_case] ⚠️ B5 통과 뒤 봉인을 다시 찍는다 — 표지 없는 옛 케이스라 수정 내용이 그대로인지 "
                  "도구가 대조하지 않는다. dev 머지만 섞였는지 `git diff <base>...HEAD` 로 직접 본다", file=sys.stderr)
        # 원장이 가리킬 자리로 **사본을 뜬다**(↑ gate_log_dest 의 사유). `--log` 는 여기까지만 쓴다.
        src = os.path.join(ROOT, a.log)
        rel = gate_log_dest(c)
        dest = os.path.join(ROOT, rel)
        try:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copyfile(src, dest)
        except OSError as exc:
            die(f"게이트 로그를 원장 자리로 복사하지 못했다: {rel} ({exc})")
        if sha256(src) != sha256(dest):
            die(f"게이트 로그 사본이 원본과 다르다 — 복사가 끊겼다: {rel}")
        dg = source_digest()
        note = a.note or "format·analyze·custom_lint·test"
        if dg is None:
            note += "  ⚠️봉인 SKIP(git 지문 계산 실패 — 이후 B5·B6 결박 검사가 안 돈다)"
        if os.path.normpath(a.log) != os.path.normpath(rel):
            note += f"  (원본 {a.log} 에서 복사 — 그 자리는 다음 게이트가 덮어쓴다)"
        gev = {"kind": "gate", "at": now(), "path": rel, "sha256": sha256(dest), "note": note}
        if bind:
            gev["bind"] = {"gate": bind}
        if summary:
            gev.setdefault("bind", {})["summary"] = summary
        if rj:
            gev.setdefault("bind", {})["result"] = {"job": _result_job(rj), "sha": _result_sha(rj), "state": rj.get("state")}
        gev["gate_bound"] = bool(bind)
        if flagged:
            gev.update(_provenance(c, src))
            gev["branch_check"] = brec
            if not bind:
                gev["unbound_why"] = unbound_why
        c["evidence"].append(gev)
        if reseal:
            c.setdefault("reseals", []).append(reseal)
        if carry:
            c.setdefault("b5_carries", []).append(carry)
        if tseal:
            c.setdefault("triage_seals", []).append(tseal)
        c["source_digest"] = dg
    else:
        if a.value == "RED":
            _bump_epoch(c, "set-gate RED")
        _invalidate_after(c, "B4")
        c["source_digest"] = None
    c["gate"] = a.value
    commit(state, a.file)
    if a.value == "GREEN" and reseal and carry:
        print(f"[qa_case] B5 봉인 뒤 재봉인: 수정 내용 지문이 {carry['from_patch_id'][:12]} → {carry['to_patch_id'][:12]} 로 바뀌었지만 "
              f"바뀐 파일 {len(carry['paths'])}개가 모두 화면과 무관해 B5 판정을 이어받았다({', '.join(carry['paths'][:6])}"
              f"{' …' if len(carry['paths']) > 6 else ''}). reseals·b5_carries 에 남겼다")
    elif a.value == "GREEN" and reseal:
        print(f"[qa_case] B5 봉인 뒤 재봉인 — 수정 내용(지문 {reseal['patch_id'][:12]})은 그대로이고 트리 지문만 바뀌었다"
              "(dev 머지). reseals 에 남겼다")
    if a.value == "GREEN" and tseal:
        print(f"[qa_case] 마무리 정리 봉인 — 고친 항목 {tseal['items']} 뒤 게이트 초록을 남겼다(수정 내용 지문 "
              f"{str(tseal['from_patch_id'])[:12]} → {tseal['patch_id'][:12]}). triage_seals 에 남겼다")
        if tseal["unexplained_files"]:
            print(f"[qa_case] ⚠️ 이 봉인 구간에 고친 항목의 근거로 설명되지 않는 변경이 있다 {tseal['unexplained_files']} — "
                  "마무리 정리와 무관한 변경이면 B4 부터 다시 해야 한다. 보고서에 이 목록을 싣는다(기록만 하고 막지 않는다)")


def cmd_set_scenarios(a, state):
    c = find(state, a.case)
    full = os.path.join(ROOT, a.path)
    if not os.path.exists(full):
        die(f"시나리오 파일이 없다: {a.path}")
    body = open(full, encoding="utf-8").read()
    rows = [l for l in body.splitlines() if l.strip().startswith("|") and l.count("|") >= 4]
    if len(rows) < 4:                       # 헤더 2 + 최소 2행
        die(f"시나리오 표가 비었다({len(rows)}줄) — 서브에이전트 산출을 확인해라")
    if a.count < 1:
        die("count 는 1 이상이어야 한다")
    rec = {"path": a.path, "count": a.count, "authored_at": now(), "sha256": sha256(full)}
    inp = getattr(a, "input", None)
    if is_evidence_case(c) and not inp:
        die("표지 케이스는 시나리오 입력 고정 기록이 필요하다 — 저자를 띄우기 전에 "
            "`python3 .claude/skills/qa-batch/scripts/scenario_input.py build …` 로 입력을 고정하고, scenarios.md 첫 줄에 "
            "`<!-- scenario-input sha256=<input_digest> base=<base_sha> -->` 를 적은 뒤 `--input <input.json>` 을 준다")
    if inp:
        rec.update(_check_scenario_input(c, inp, body))
    c["scenarios"] = rec
    commit(state, a.file)


SCENARIO_MARK_RE = re.compile(r"^<!-- scenario-input sha256=([0-9a-f]{64}) base=([0-9a-f]{7,40}) -->$")


def scenario_input_digest(obj):
    """공유 인터페이스 3 — input.json 에서 input_digest 키를 뺀 객체를 정렬·압축 직렬화한 UTF-8 의 sha256 전체."""
    rest = {k: v for k, v in obj.items() if k != "input_digest"}
    return hashlib.sha256(json.dumps(rest, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode("utf-8")).hexdigest()


def _check_scenario_input(c, inp, body):
    """시나리오가 고정된 입력에서 나왔나 — case_id · 다시 센 input_digest · scenarios.md 첫 줄 표지를 본다."""
    full = inp if os.path.isabs(inp) else os.path.join(ROOT, inp)
    try:
        obj = json.loads(open(full, "rb").read().decode("utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        die(f"--input 을 못 읽었다({inp}: {exc})")
    if not isinstance(obj, dict) or obj.get("schema_version") != 1:
        die(f"--input 모양이 틀렸다({inp}) — schema_version 1 인 객체여야 한다(scenario_input.py build 의 출력)")
    if obj.get("case_id") != c["id"]:
        die(f"--input 은 케이스 {obj.get('case_id')!r} 의 입력이다 — 이 케이스({c['id']})의 입력을 준다")
    base = str(obj.get("base_sha") or "")
    if not re.fullmatch(r"[0-9a-f]{7,40}", base):
        die(f"--input 에 변경 이전 기준 sha(base_sha)가 없다: {base!r}")
    want = scenario_input_digest(obj)
    if obj.get("input_digest") != want:
        die(f"--input 의 input_digest 가 내용과 다르다(적힌 {str(obj.get('input_digest'))[:12]} · 다시 센 {want[:12]}) — "
            "입력이 고정된 뒤 바뀌었다. scenario_input.py build 로 다시 고정하고 저자를 다시 띄운다")
    first = (body.splitlines() or [""])[0].strip()
    m = SCENARIO_MARK_RE.match(first)
    if not m or m.group(1) != want or m.group(2) != base:
        die("scenarios.md 첫 줄의 입력 표지가 이 입력과 맞지 않는다 — 첫 줄에 "
            f"`<!-- scenario-input sha256={want} base={base} -->` 를 적는다(지금: {first[:100]!r})")
    return {"input_digest": want, "input_path": inp, "base_sha": base}


def cmd_set_sim(a, state):
    find(state, a.case)["sim"] = {"udid": a.udid, "device": a.device}
    commit(state, a.file)


def cmd_set_resolution(a, state):
    c = find(state, a.case)
    probes = ev(c, "probe")
    if a.kind == "server_side":
        # ⚠️ 서버 탓 케이스의 「재현」은 기기가 아니라 **프로브**다. 응답 원문이 그 값을
        #    보여 주면 그것이 재현이고, 기기 재현은 애초에 불가능할 수 있다 — 오늘 서버가 그
        #    화면에 도달하지 않거나, 서버가 고치고 나면 다시는 안 나온다. 그래서 여기가 B2 를
        #    na 로 발급하는 유일한 자리다(손으로는 여전히 못 준다).
        #    대신 **면제가 아니라 대체**다 — 프로브와 신고 캡처 둘 다 있어야 받아 준다.
        if not probes:
            die("server_side 는 API 프로브 증거가 먼저다 — 그 프로브가 B2 「기기에서 재현」을\n"
                "   대신한다. 없으면 «서버 탓» 은 추정이다.\n"
                f"   add-evidence {a.case} probe --note '<엔드포인트 · 응답 원문에서 본 값>'")
        if not ev(c, "capture"):
            die("server_side 라도 화면 캡처 1장은 필요하다 — 서버가 그 값을 줬다는 것과 화면이\n"
                "   그렇게 보인다는 것은 다른 사실이다.\n"
                f"   add-evidence {a.case} capture --path <신고 화면 캡처>")
    c["resolution"] = a.kind
    if a.kind in NO_FIX_RESOLUTIONS:
        for p in ("B3", "B4", "B5"):
            if phase(c, p) != "pass":
                _touch(c, p, "na", f"{a.kind} — 고치지 않는 결말")
        if a.kind == "server_side" and phase(c, "B2") != "pass":
            where = probes[-1].get("path") or probes[-1].get("note") or "(프로브 증거)"
            _touch(c, "B2", "na", f"서버 응답 프로브로 재현 — {where}")
    elif a.kind == "fixed_elsewhere":
        # ⚠️ B6 까지 na 다 — 「우리가 이 회차에서 안 했다」가 이 결말의 뜻이고, 보고는 면제가
        #    아니라 **형태가 바뀐다**(`_closure_errs` 가 log 증거의 note 에 커밋·PR 지목을 요구).
        #    `na` 를 손으로 못 주는 규칙은 그대로 — 여기가 유일한 발급처다.
        for p in ("B3", "B4", "B5", "B6"):
            if phase(c, p) != "pass":
                _touch(c, p, "na", "fixed_elsewhere — 다른 곳에서 고쳐졌고 증거가 남지 않았다")
    commit(state, a.file)


def cmd_close(a, state):
    c = find(state, a.case)
    if not c.get("resolution"):
        die("먼저 `set-resolution` 으로 결말을 정해라(그래야 B6 가 그 결말에 맞는 보고서를 낸다)")
    if c["resolution"] == "fixed_elsewhere":
        # ⚠️ **사람 말만 믿지 않는다.** 이 결말은 증거(캡처·검증 라운드)를 면제받는 대신,
        #    「그 수정이 정말 base 에 들어갔나」를 git 에게 묻는다. 안 물으면 이건 «고쳐졌다» 를
        #    아무 근거 없이 주장하는 통로가 된다 — 면제와 무검사는 다르다.
        #    ⚠️ **자리표시자(`dev`·`main`·빈값)로는 못 닫는다**. 그 이름은 늘 `origin/dev` 의
        #      조상이라 「고쳐졌다」에 아무 답도 못 하는데, 예전엔 그게 `True` 로 와서 이 검사를
        #      공짜로 통과시켰다 — 면제와 무검사는 다르다는 이 함수의 전제가 거기서 새고 있었다.
        merged = branch_already_merged(c.get("branch"))
        if merged is not True:
            why = ("자리표시자라 판정 자체가 불가" if is_placeholder_branch(c.get("branch"))
                   else "None=그런 ref 가 없다 · False=아직 조상이 아니다")
            die(f"fixed_elsewhere 는 그 수정이 정말 base 에 있어야 한다 — "
                f"branch={c.get('branch')!r} 판정={merged} ({why}). "
                "실재하는 브랜치·태그·커밋을 `set-branch` 로 적어라")
    warn = seal_drift_warning(c) if (is_evidence_case(c) and c["resolution"] == "fixed") else None
    c["status"], c["closed_as"] = "closed", c["resolution"]
    # 닫힌 시각 — «열림부터 닫힘까지 걸린 시간» 을 재는 유일한 칸이다. 옛 케이스도 지금 닫으면 찍는다.
    c["closed_at"] = now()
    commit(state, a.file)
    if warn:
        print(warn)


def cmd_reopen(a, state):
    c = find(state, a.case)
    if is_evidence_case(c) and c.get("status") == "closed":
        # 닫힌 케이스를 다시 열면 지난 수정·검증은 «지금» 의 증거가 아니다 — 회차를 올리고, 고친 케이스면 B4 부터 다시 한다.
        # ⚠️ park 를 깨우는 reopen 은 회차를 안 올린다. 잠깐 세워 둔 것은 다시 고친다는 뜻이 아니고, 올리면 코드가
        #    그대로여도 게이트·수정 후 캡처를 다시 해야 한다. 그 사이 코드가 바뀌었으면 지문(source_digest)과 B5 봉인
        #    (수정 내용 지문)이 B5·B6 통과와 재봉인에서 잡는다.
        _bump_epoch(c, "reopen")
        if phase(c, "B4") == "pass":
            _touch(c, "B4", "wip", "reopen — 수정 회차가 올라 B4 부터 다시(수정 후 캡처·게이트를 새로 건다)")
            _invalidate_after(c, "B4")
    c["status"], c["closed_as"] = "active", None
    c["parked_reason"] = None
    if "closed_at" in c:            # 옛 케이스(키 없음)에는 키를 새로 만들지 않는다
        c["closed_at"] = None
    commit(state, a.file)


def cmd_set_cause_layer(a, state):
    """결함 책임 층을 적는다 — B3 가 원인(파일:라인)을 찾은 뒤, B3 통과 전에.

    층 분포는 «어느 층의 테스트가 결함을 놓치나» 를 재는 칸이라 원인 증거 없이 적지 못하게 한다
    (서버 탓은 프로브가 그 자리다). 새 케이스는 이게 없으면 B3=pass 가 거부된다(I-12).
    """
    c = find(state, a.case)
    if not (ev(c, "cause") or ev(c, "probe")):
        die("책임 층은 원인 증거(`add-evidence --kind cause --note '<파일:라인> …'`, 서버 탓이면 probe)"
            " 를 건 뒤에 적는다")
    c["cause_layer"] = a.layer
    commit(state, a.file)


def cmd_park(a, state):
    """급하지 않거나 밖의 무언가를 기다리는 케이스를 재워 둔다(route 가 STOP 을 낸다).

    ⛔BLOCK 과 다르다 — ⛔ 는 «이 질문에 답해 줘» 라 답이 오면 저절로 풀리고, park 는
    «지금은 안 본다» 라 사람이 reopen 해야 깨어난다. 사유를 반드시 남긴다: 왜 재웠는지
    없이 재운 케이스는 다음 사람이 열어 볼 근거가 없어 영영 잠든다.
    """
    c = find(state, a.case)
    if c["status"] == "closed":
        die("닫힌 케이스는 park 하지 않는다 — 다시 다루려면 `reopen`")
    c["status"], c["parked_reason"] = "parked", a.why
    commit(state, a.file)


def cmd_validate(a, state):
    errs = validate(state)
    for e in errs:
        print("   " + e)
    print(f"[qa_case] {'✗ ' + str(len(errs)) + '건' if errs else '✓ 성함'}")
    sys.exit(1 if errs else 0)


def cmd_route(a, state):
    cases = [find(state, a.case)] if a.case else [c for c in state["cases"] if c["status"] != "closed"]
    if not cases:
        print("NONE    열린 케이스가 없다 — 신고를 접수하려면 `new` 를 쓴다")
        return
    for c in cases:
        kind, payload = route_case(c)
        if kind == "ACTION":
            p, skill, why = payload
            print(f"ACTION  {c['id']}  {p} → /{skill}   ({why})")
        else:
            print(f"{kind:<7} {c['id']}  {payload}")


BATCH_FIXABLE = ("B3", "B4")


def batch_candidacy(c):
    """qa-batch 가 이 케이스를 «지금 고칠 수 있나». (적격?, 사유) 를 돌려준다.

    ⚠️ 스킬 문서가 적어 둔 선정 조건 넷(`repro.confirmed` · `repro.recipe` ·
    `expected.source` · ⛔ 0건)은 **이미 고쳐진 케이스도 전부 만족한다.** 한
    스모크에서 두 주행이 서로 모르는 채 같은 자리를 밟았다 — 고른 케이스가 모두
    B1~B4 pass · gate GREEN 이었고(하나는 `resolution: fixed` 까지), 묶음 담당들이
    「고칠 코드가 없다」로 돌아왔다. 그래서 조건을 손으로 훑지 말고 이 문을 지나게 한다.
    """
    if c["status"] == "closed":
        return False, "닫힌 케이스"
    if c["status"] == "parked":
        return False, "parked — 사람이 다시 열어야 한다"
    if c.get("resolution") == "fixed":
        return False, "이미 fixed — 남은 것은 검증·보고서다"
    kind, payload = route_case(c)
    if kind == "STOP":
        return False, f"STOP: {payload}"
    if kind == "DONE":
        return False, "B1~B6 통과 — `close` 로 봉인만 남았다"
    nxt = payload[0]
    if nxt not in BATCH_FIXABLE:
        return False, f"다음 단계가 {nxt} — 일괄 수정 대상이 아니다(고칠 것이 안 남았다)"
    if not c["repro"]["confirmed"]:
        return False, "재현 미확인 — 추측으로 고치지 마라"
    if not c["repro"].get("recipe"):
        return False, "재현 레시피 없음"
    if not (c.get("expected") or {}).get("source"):
        return False, "기대값 출처 없음 — «원래는 뭐가 맞나» 가 안 정해졌다"
    return True, f"{nxt} 부터"


# 접수 시점의 «아직 안 정해졌다» 자리를 메우던 이름들. 이것들은 **늘** `origin/dev` 의 조상이라
#   머지 검사가 전 건에 ⚠️ 를 달았고, 그 안에 진짜 신호(머지된 fix 브랜치)가 묻혔다.
#   그래서 이 이름들은 «모른다»(None)로 접는다 —
#   이 검사는 「이미 고쳐졌나」를 묻는 것이고, 자리표시자는 그 질문에 아무 답도 못 한다.
#   ⚠️ 접는 방향이 **관대**해 보이지만 반대다: `fixed_elsewhere` 를 닫을 때 `is True` 를
#      요구하므로, 「브랜치를 dev 라고 적고 고쳐졌다고 주장하는」 길이 여기서 막힌다.
PLACEHOLDER_BRANCHES = {"dev", "main"}


def is_placeholder_branch(branch):
    """접수 자리표시자인가 — `origin/` 접두는 벗겨서 본다(같은 것을 두 이름으로 쓰지 않게)."""
    n = (branch or "").strip()
    if n.startswith("origin/"):
        n = n[len("origin/"):]
    return not n or n in PLACEHOLDER_BRANCHES


def branch_already_merged(branch, into="origin/dev", root=None):
    """그 브랜치가 이미 `into` 에 들어가 있나 — (참/거짓/None=모른다).

    ⚠️ `root` 는 **자기검증용 seam** 이다(기본값은 이 레포). 레포가 아닌 자리에서 부르면 git 이
       128 을 내고 전부 None 이 되는데, 그러면 「자리표시자라서 None」과 「레포가 아니라서 None」이
       같은 색이 된다 — 그 상태로는 이 함수의 어떤 변이도 못 잡는다(자리표시자 처리를
       통째로 되돌려도 자기검증이 초록이었다). 그래서 진짜 모형 레포를 만들어 넣는다.

    ⚠️ 원장은 **자기 상태만** 안다. 그래서 「수정은 이미 dev 에 들어갔는데 원장이 B4 를 아직
       안 찍은」 케이스가 선정 조건을 그대로 통과한다 — 실제로 뽑힌 케이스가 정확히
       그랬고(커밋이 전부 dev 의 조상), 묶음 담당이 「고칠 코드가 없다」로 돌아왔다.
       앞의 같은 증상이 모양만 바꿔 남아 있었다는 뜻이다.
    ⚠️ 하드 필터가 아니라 **경고**다 — `branch` 는 계획값이라 실재하지 않는 경우가 많고
       (`references/batching.md` §5), 없는 브랜치를 「고칠 게 없다」로 읽으면 반대로 샌다.
    """
    if is_placeholder_branch(branch):
        return None
    # ⚠️ **로컬 이름만 보면 안 된다.** 머지되면 원격 브랜치는 보통 지워지고 로컬도 안 남는다 —
    #    그러면 git 이 128(그런 ref 없음)을 내고 「모른다」로 접혀 **경고가 안 뜬다.** 즉 이 검사는
    #    낡은 로컬 브랜치가 우연히 남아 있는 기계에서만 작동했고, 새 clone·rcm 러너에서는 전부
    #    조용했다(맞은 것은 그 우연 덕이었고, 정작 놓친 것이 이미
    #    머지된 것이었다). 그래서 `<branch>` · `origin/<branch>` 둘 다 본다.
    cands = [branch] if branch.startswith("origin/") else [branch, "origin/" + branch]
    seen_missing = False
    for ref in cands:
        try:
            r = subprocess.run(["git", "-C", root or ROOT, "merge-base", "--is-ancestor", ref, into],
                               capture_output=True, text=True)
        except (OSError, subprocess.SubprocessError):
            return None
        if r.returncode == 0:
            return True
        if r.returncode == 1:
            return False        # ref 는 있는데 조상이 아니다 — 확실히 «아직 아니다»
        seen_missing = True     # 128 = 그런 ref 가 없다
    return None if seen_missing else False


def cmd_batch_candidates(a, state):
    rows = [(c, *batch_candidacy(c)) for c in state["cases"]
            if c["status"] != "closed" or a.all]
    ok = [(c, why) for c, good, why in rows if good]
    no = [(c, why) for c, good, why in rows if not good]
    if a.json:
        print(json.dumps({"eligible": [{"id": c["id"], "feature": c["feature"],
                                        "title": c["title"], "why": w,
                                        "branch_merged": (None if a.no_git
                                                          else branch_already_merged(c.get("branch")))}
                                       for c, w in ok],
                          "rejected": [{"id": c["id"], "why": w} for c, w in no]},
                         ensure_ascii=False, indent=2))
        return
    stale = {c["id"]: branch_already_merged(c.get("branch")) for c, _ in ok} if not a.no_git else {}
    print(f"적격 {len(ok)}건 — 일괄 수정에 넣을 수 있다")
    for c, w in ok:
        mark = "  ⚠️ 그 브랜치는 이미 dev 에 있다 — 원장이 코드보다 뒤처졌는지 먼저 봐라" \
            if stale.get(c["id"]) else ""
        print(f"  ✓ {c['id']:<44} {c['feature']:<22} {w}{mark}")
    if any(stale.values()):
        print("\n⚠️ 위 ⚠️ 표시는 **하드 필터가 아니다.** 원장의 `branch` 는 계획값이라 실재하지 않는\n"
              "   경우가 많아 없는 브랜치를 「고칠 게 없다」로 접으면 반대로 샌다. 표시된 케이스는\n"
              "   0a 선스캔 전에 코드를 한 번 보고, 이미 고쳐졌으면 묶음이 아니라 B5·B6 로 보내라.")
    if not a.quiet:
        print(f"\n제외 {len(no)}건 — 사유를 배치 계획 표의 «비고» 에 그대로 옮겨라")
        for c, w in no:
            print(f"  · {c['id']:<44} {w}")


def cmd_show(a, state):
    print(json.dumps(find(state, a.case), ensure_ascii=False, indent=2))


def cmd_render(a, state):
    text = render(state)
    view = os.path.join(os.path.dirname(a.file) or ".", "cases-status.md")
    if a.check:
        cur = open(view, encoding="utf-8").read() if os.path.exists(view) else ""
        if cur != text:
            die("뷰 드리프트 — `render` 로 다시 뽑아라", 1)
        print("[qa_case] ✓ 뷰 최신")
        return
    _atomic_write(view, text.encode("utf-8"))
    print(text)


# ---------------------------------------------------------------- metrics (읽기 전용)
def _median(xs):
    return statistics.median(xs) if xs else None


def _mean(xs):
    return round(statistics.mean(xs), 3) if xs else None


def _ratio(a, b):
    return round(a / b, 3) if b else None


def _hours_between(t0, t1):
    try:
        d = _dt.datetime.strptime(t1, TS_FORMAT) - _dt.datetime.strptime(t0, TS_FORMAT)
    except (TypeError, ValueError):
        return None
    return round(d.total_seconds() / 3600, 2)


def ledger_metrics(cases):
    """케이스 묶음 하나의 지표 — 규칙을 바꾼 효과를 재는 데 쓰는 값을 센다.

    정의는 기준선 집계와 맞춘다(앞선 값과 나란히 놓으려고):
    - 검증 라운드 = `verify.rounds` 가 1 이상인 케이스의 그 값(B4 안 적대검증 포함)
    - B5 라운드 = `escalation_rounds()` 가 세는 값(에스컬레이션이 보는 수)
    - override 비율 = 검증 라운드가 있는 케이스 중 `verify_override` 가 있는 비율.
      그중 `kind=human_close` 는 3라운드 상한에서 사람이 닫은 정식 전이로 따로 센다.
    - park 비율 = 지금 parked 인 케이스 / 전체
    이력(`verify.history`)에서 나오는 값은 이 변경 뒤에 적은 라운드만 센다 — 옛 라운드는 «모른다» 다.
    """
    cases = [c for c in cases if isinstance(c, dict)]
    reached = [c for c in cases if (c.get("verify") or {}).get("rounds", 0) > 0]
    rounds = [c["verify"]["rounds"] for c in reached]
    b5 = [r for r in (escalation_rounds(c) for c in cases) if r > 0]
    ov = [c for c in reached if c.get("verify_override")]
    human = [c for c in ov if (c.get("verify_override") or {}).get("kind") == "human_close"]
    parked = [c for c in cases if c.get("status") == "parked"]
    blocks = [b for c in cases for b in c.get("blocks", []) if isinstance(b, dict)]
    resolved = [b for b in blocks if b.get("resolved_at")]
    per_round = collections.Counter()
    for c in cases:
        ids = collections.defaultdict(set)
        for e in ev(c, "verifier"):
            ids[e.get("round")].add(e.get("verifier_id"))
        per_round.update(len(s) for s in ids.values())
    hist = [h for c in cases for h in verify_history(c) if isinstance(h, dict)]
    by_found = collections.Counter()
    for h in hist:
        by_found.update(h.get("found_by") or {})
    complete = [c for c in reached
                if [h.get("round") for h in verify_history(c)] == list(range(1, c["verify"]["rounds"] + 1))]
    after_high = [c["verify"]["rounds"] - max((h["round"] for h in verify_history(c) if h.get("high")),
                                              default=0) for c in complete]
    closed = [c for c in cases if c.get("status") == "closed"]
    stamped = [c for c in closed if c.get("closed_at")]
    to_close = [x for x in (_hours_between((c.get("reported") or {}).get("at"), c["closed_at"])
                            for c in stamped) if x is not None]
    block_hours = [x for x in (_hours_between(b.get("opened_at"), b.get("resolved_at")) for b in resolved)
                   if x is not None]
    # 검증 정책 표지 — 원인 분석과 마무리 정리가 얼마나 나왔나. 키를 더하기만 하고 옛 키는 그대로 둔다.
    analyses = [x for c in cases for x in (c.get("b5_analyses") or []) if isinstance(x, dict)]
    tri = [x for c in cases for x in (c.get("triage") or []) if isinstance(x, dict)]
    return {
        "cases": len(cases),
        "status": dict(sorted(collections.Counter(c.get("status") for c in cases).items())),
        "closed_as": dict(sorted(collections.Counter(c.get("closed_as") for c in closed).items())),
        "verify_reached": len(reached),
        "verify_rounds_median": _median(rounds),
        "verify_rounds_mean": _mean(rounds),
        "b5_rounds_cases": len(b5),
        "b5_rounds_median": _median(b5),
        "b5_rounds_mean": _mean(b5),
        "verifiers_per_round_from_evidence": dict(sorted(per_round.items())),
        "override": len(ov),
        "override_ratio": _ratio(len(ov), len(reached)),
        "human_close": len(human),
        "override_other": len(ov) - len(human),
        "parked": len(parked),
        "parked_ratio": _ratio(len(parked), len(cases)),
        "blocks": len(blocks),
        "blocks_resolved": len(resolved),
        "block_resolve_hours_median": _median(block_hours),
        "gate_evidence": sum(len(ev(c, "gate")) for c in cases),
        "metrics_rev_cases": sum(1 for c in cases if is_metrics_case(c)),
        "history_rounds": len(hist),
        "history_mode": dict(sorted(collections.Counter(h.get("mode") for h in hist).items())),
        "history_high": sum(h.get("high") or 0 for h in hist),
        "history_medium": sum(h.get("medium") or 0 for h in hist),
        "history_low": sum(h.get("low") or 0 for h in hist),
        "history_high_by_found_by": {k: by_found.get(k, 0) for k in FOUND_BY},
        "history_complete_cases": len(complete),
        "rounds_after_last_high_mean": _mean(after_high),
        "cause_layer": dict(sorted(collections.Counter(
            c.get("cause_layer") for c in cases if c.get("cause_layer")).items())),
        "closed_with_closed_at": len(stamped),
        "hours_to_close_median": _median(to_close),
        "verify_rule_cases": sum(1 for c in cases if is_rule_case(c)),
        "rule_analyses": len(analyses),
        "rule_analyses_policy_conflict": sum(1 for x in analyses if x.get("policy_conflict") is True),
        "triage_items": len(tri),
        "triage_fixed": sum(1 for x in tri if x.get("status") == "fixed"),
        "triage_reported": sum(1 for x in tri if x.get("status") == "reported"),
        "triage_must_fix": sum(1 for x in tri if x.get("must_fix") is True),
    }


def metrics_report(state, since=None):
    """원장 전체를 코호트로 나눠 지표를 낸다 — 규칙을 바꾼 뒤엔 «그 뒤에 만든 케이스» 끼리 비교한다."""
    cases = state.get("cases", [])
    cohorts = {"all": ledger_metrics(cases)}
    if since:
        cohorts[f"reported_since_{since}"] = ledger_metrics(
            [c for c in cases if ((c.get("reported") or {}).get("at") or "")[:10] >= since])
    cohorts["metrics_rev"] = ledger_metrics([c for c in cases if is_metrics_case(c)])
    return {"ledger": "docs/project-guide/qa-cases/cases.json", "cohorts": cohorts}


def cmd_metrics(a, state):
    if a.since and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.since):
        die(f"--since 는 YYYY-MM-DD 다: {a.since!r}")
    rep = metrics_report(state, a.since)
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        return
    for name, m in rep["cohorts"].items():
        print(f"## {name}")
        for k, v in m.items():
            print(f"  {k}: {v}")


# ---------------------------------------------------------------- selftest
def _ok_case():
    """B1~B6 를 정직하게 통과한 케이스 — 여기서 하나씩 빼며 불변식이 무는지 본다.

    ⚠️ **측정 필드 이전 모양**이다(표지·책임 층·닫힌 시각·라운드 이력 없음). 원장의 기존 레코드가
      전부 이 모양이라, 이 케이스로 도는 수백 건의 검사가 곧 «옛 레코드는 새 validate 를 그대로
      지난다» 의 증명이다. 새 케이스 모양은 `_ok_new_case()`.
    """
    c = blank_case("t", "t", "f", "dev", "신고 원문 그대로")
    for k in ("metrics_rev", "cause_layer", "closed_at"):
        c.pop(k, None)
    for p in PHASES:
        _touch(c, p, "pass")
    c["expected"] = {"source": "figma", "ref": "123:456", "text": "검정 테두리"}
    c["repro"] = {"confirmed": True, "attempts": 2, "successes": 2, "recipe": "탭", "flaky": False}
    c["sim"] = {"udid": "UDID-1", "device": "iPhone 16 Pro"}
    c["gate"] = "GREEN"
    c["scenarios"] = {"path": "s.md", "count": 18, "authored_at": "x"}
    c["verify"] = {"rounds": 2, "clean_streak": 2}
    c["evidence"] = [
        {"kind": "capture", "at": "x", "note": "", "path": "a.png", "sha256": "A"},
        {"kind": "control_capture", "at": "x", "note": "", "path": "b.png", "sha256": "B"},
        {"kind": "after_capture", "at": "x", "note": "", "path": "c.png", "sha256": "C"},
        {"kind": "annotated", "at": "x", "note": "", "path": "d.png", "sha256": "D", "src": "a.png"},
        {"kind": "repro_run", "at": "x", "note": "", "result": "success"},
        {"kind": "repro_run", "at": "x", "note": "", "result": "success"},
        {"kind": "cause", "at": "x", "note": "lib/x.dart:10 고정색"},
        {"kind": "plan", "at": "x", "note": "", "path": "p.md", "sha256": "P"},
        {"kind": "test", "at": "x", "note": "", "path": "t.dart", "sha256": "T"},
        {"kind": "gate", "at": "x", "note": "", "path": "g.log", "sha256": "G"},
        {"kind": "report", "at": "x", "note": "", "path": "REPORT.md", "sha256": "R"},
    ] + [{"kind": "verifier", "at": "x", "note": "", "round": 2,
          "verifier_id": f"v{i}", "core": "yes"} for i in (1, 2, 3)]
    return c


def _hist(rnd, mode="device", high=0, medium=0, low=0, found_by=None, b5=True, verifiers=3):
    """라운드 이력 한 줄(selftest 용)."""
    return {"round": rnd, "at": f"2026-10-02T1{rnd % 10}:00:00+0900", "b5": b5, "mode": mode,
            "verifiers": verifiers, "high": high, "medium": medium, "low": low,
            "found_by": dict(found_by or {})}


def _ok_new_case():
    """측정 필드까지 갖춘 새 케이스 — `_ok_case()` 에 표지·책임 층·라운드 이력 둘을 더했다.

    라운드 1 은 기기 검증, 라운드 2 는 기기 없이 코드와 캡처 정독(기본 모양).
    """
    c = _ok_case()
    c["metrics_rev"], c["cause_layer"], c["closed_at"] = METRICS_REV, "ui", None
    c["verify"] = {"rounds": 2, "clean_streak": 2, "open_medium": 0, "open_low": 0, "deferred": [],
                   "rounds_b5": 2, "history": [_hist(1), _hist(2, mode="code_capture")]}
    # 새 케이스는 B5 라운드마다 정족수 이상의 격리 검증자 표가 있어야 한다(라운드 2 표는 _ok_case 가 이미 건다).
    #   옛 원장처럼 라운드마다 3명을 건다 — 정족수가 2명이 된 뒤에도 이 모양이 그대로 지나는지가 호환 검사다.
    c["evidence"] += [{"kind": "verifier", "at": "x", "note": "", "round": 1,
                       "verifier_id": f"v{i}", "core": "yes"} for i in (1, 2, 3)]
    return c


# ---------------------------------------------------------------- selftest — 원장 락 · 원자적 쓰기
def _selftest_lock_sandbox():
    """자기검증이 실제 락 자리(~/.cache/qa-batch/locks)에 쓰지 않게 이 프로세스의 락 자리를 임시 폴더로 돌린다.
    자식 프로세스(드라이버)도 환경변수를 물려받는다."""
    import atexit

    d = tempfile.mkdtemp(prefix="qa_case_locks_")
    os.environ["QA_CASE_LOCK_DIR"] = d
    atexit.register(shutil.rmtree, d, True)
    return d


# 다른 **프로세스**로 이 파일을 불러 main() 을 부른다. --hold 초를 주면 commit 의 validate 직후(락을 쥔 채,
#   아직 쓰기 전) 그만큼 멈추고 표지 파일에 한 줄을 남긴다 — 경쟁을 «운» 이 아니라 순서로 만든다.
#   표지가 안 생기면 멈춤이 안 걸린 것이라(구현이 validate 를 안 부르게 바뀌었다) 그 시험은 빨강이다.
_LOCK_DRIVER = r"""
import importlib.util, json, sys, time
path, ledger, hold, marker, plan = sys.argv[1], sys.argv[2], float(sys.argv[3]), sys.argv[4], json.loads(sys.argv[5])
spec = importlib.util.spec_from_file_location("qa_case_lock_driver", path)
qc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qc)
if hold > 0:
    real = qc.validate
    def slow(state):
        errs = real(state)
        with open(marker, "a", encoding="utf-8") as fh:
            fh.write("hold\n")
        time.sleep(hold)
        return errs
    qc.validate = slow
for one in plan:
    try:
        qc.main(["--file", ledger] + one)
    except SystemExit as ex:
        if ex.code not in (0, None):
            sys.exit(ex.code if isinstance(ex.code, int) else 1)
sys.exit(0)
"""


def _selftest_ledger_lock(check, fails, target=None):
    """원장 동시성·원자적 쓰기. 실제 원장이 아니라 임시 폴더의 합성 원장으로만 돈다.

    `target` = 드라이버가 불러올 qa_case.py(기본은 이 파일). 고치기 전 판을 넣어 같은 시험이 빨개지는지 볼 때 쓴다.
    """
    import fcntl

    me = os.path.abspath(target or __file__)
    # 자기검증이 실제 락 자리(~/.cache/qa-batch/locks)를 쓰지 않는가 — cmd_selftest 첫 줄의 격리가 지워지면 여기서 빨갛다.
    check("lock: 자기검증의 락 자리가 시험이 세운 임시 폴더가 아니다(실제 ~/.cache/qa-batch/locks 에 쓴다)",
          bool(os.environ.get("QA_CASE_LOCK_DIR")) and _under_tempdir(lock_dir()))
    sb = tempfile.mkdtemp(prefix="qa_case_lock_")
    try:
        led = os.path.join(sb, "cases.json")
        marker = os.path.join(sb, "hold.marker")

        def seed(ids=("lk-a", "lk-b"), pad=0):
            cases = []
            for cid in ids:
                c = copy.deepcopy(_ok_case())
                c["id"] = cid
                for p in ("B4", "B5", "B6"):
                    c["phases"][p] = {"state": "unknown", "at": None, "note": ""}
                cases.append(c)
            for i in range(pad):              # 쓰기 한 번이 길어지게(읽는 쪽이 중간을 볼 기회) 덩치를 키운다
                c = copy.deepcopy(_ok_case())
                c["id"] = f"lk-pad-{i}"
                cases.append(c)
            save({"schema_version": SCHEMA_VERSION, "cases": cases}, led)
            with contextlib.redirect_stdout(io.StringIO()):
                main(["--file", led, "render"])

        def blocks_of(cid):
            try:
                st = json.load(open(led, encoding="utf-8"))
            except (OSError, ValueError):
                return None
            return [b["q"] for c in st["cases"] if c["id"] == cid for b in c["blocks"]]

        def spawn(plan, hold=0.0, env=None):
            e = dict(os.environ)
            e.update(env or {})
            return subprocess.Popen([sys.executable, "-I", "-c", _LOCK_DRIVER, me, led, str(hold), marker,
                                     json.dumps(plan)],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=e, text=True)

        def finish(p, limit=60):
            try:
                out, err = p.communicate(timeout=limit)
            except subprocess.TimeoutExpired:
                p.kill()
                out, err = p.communicate()
                return -9, out + err
            return p.returncode, out + err

        def wait_marker(n=1, limit=10.0):
            end = time.monotonic() + limit
            while time.monotonic() < end:
                try:
                    if open(marker, encoding="utf-8").read().count("hold") >= n:
                        return True
                except OSError:
                    pass
                time.sleep(0.02)
            return False

        def reset_marker():
            with contextlib.suppress(OSError):
                os.remove(marker)

        def add(cid, q):
            return ["add-block", cid, "--q", q]

        # ① 결정적 경쟁 — A 가 읽고 쥔 채 멈춘 사이에 B 가 다른 케이스를 쓴다. 둘 다 남아야 하고 둘 다 0 이어야 한다.
        #    옛 판: B 가 먼저 쓰고 A 가 자기가 읽은 옛 사본으로 덮어 B 의 변경이 사라졌다(둘 다 «✓ 기록됨»).
        seed()
        reset_marker()
        pa = spawn([add("lk-a", "A 의 변경")], hold=0.5)
        held = wait_marker()
        pb = spawn([add("lk-b", "B 의 변경")])
        ra, oa = finish(pa)
        rb, ob = finish(pb)
        check("lock: 결정적 경쟁의 전제(A 가 쥔 채 멈췄다)가 안 섰다", held)
        check(f"lock: 겹친 쓰기 둘 중 하나가 실패했다(A rc={ra} · B rc={rb}): {(oa + ob).strip()[-160:]}",
              ra == 0 and rb == 0)
        check(f"lock: 겹친 쓰기에서 변경이 사라졌다(A={blocks_of('lk-a')} · B={blocks_of('lk-b')})",
              blocks_of("lk-a") == ["A 의 변경"] and blocks_of("lk-b") == ["B 의 변경"])

        # ② 빠른 경쟁 — 두 프로세스가 서로 다른 케이스에 각 N 번. 2N 건이 전부 남고 종료코드가 전부 0.
        seed()
        n = 10
        pa = spawn([add("lk-a", f"A{i}") for i in range(n)])
        pb = spawn([add("lk-b", f"B{i}") for i in range(n)])
        ra, oa = finish(pa)
        rb, ob = finish(pb)
        check(f"lock: 연속 쓰기 둘이 실패했다(A rc={ra} · B rc={rb}): {(oa + ob).strip()[-160:]}", ra == 0 and rb == 0)
        check(f"lock: 연속 쓰기 2×{n} 건 중 사라진 것이 있다(A {len(blocks_of('lk-a') or [])} · "
              f"B {len(blocks_of('lk-b') or [])})",
              blocks_of("lk-a") == [f"A{i}" for i in range(n)] and blocks_of("lk-b") == [f"B{i}" for i in range(n)])

        # ③ 락을 다른 쪽이 쥐고 있으면 시간 안에 못 잡고 75 로 멈춘다 — 파일은 그대로, 보유자 정보가 나온다.
        seed()
        before = open(led, "rb").read()
        lp = lock_path(led)
        os.makedirs(os.path.dirname(lp), exist_ok=True)
        hfd = os.open(lp, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(hfd, fcntl.LOCK_EX)
            os.ftruncate(hfd, 0)
            os.write(hfd, json.dumps({"pid": os.getpid(), "cmd": "selftest-holder", "at": now()}).encode())
            p = spawn([add("lk-a", "락을 못 잡았는데 쓴 변경")], env={"QA_CASE_LOCK_TIMEOUT": "0.3"})
            rc, out = finish(p)
            check(f"lock: 쥔 락을 무시하고 썼거나 75 가 아니다(rc={rc}): {out.strip()[-160:]}", rc == LOCK_EXIT)
            check("lock: 락 시간 초과인데 원장이 바뀌었다", open(led, "rb").read() == before)
            check("lock: 시간 초과 안내에 보유자가 없다: " + out.strip()[-160:], "selftest-holder" in out)
            # 읽기 명령은 락을 안 잡는다 — 쓰는 쪽이 오래 쥐어도 validate·route·show·render --check 는 돈다.
            ro = [["validate"], ["route"], ["show", "lk-a"], ["render", "--check"], ["metrics", "--json"],
                  ["batch-candidates", "--quiet", "--no-git"]]
            rc, out = finish(spawn(ro, env={"QA_CASE_LOCK_TIMEOUT": "0.3"}))
            check(f"lock: 읽기 명령이 락에 막혔다(rc={rc}): {out.strip()[-120:]}", rc == 0)
        finally:
            os.close(hfd)
        rc, out = finish(spawn([add("lk-a", "락이 풀린 뒤의 변경")], env={"QA_CASE_LOCK_TIMEOUT": "2"}))
        check(f"lock: 락이 풀렸는데도 못 썼다(양성 대조, rc={rc}): {out.strip()[-120:]}",
              rc == 0 and blocks_of("lk-a") == ["락이 풀린 뒤의 변경"])

        # ④ 락을 안 잡는 쪽(손 편집·git pull)이 읽은 뒤에 바꿨으면 바꿔 끼우기 직전에 알아채고 75 — 덮지 않는다.
        seed()
        reset_marker()
        p = spawn([add("lk-a", "읽은 뒤 바뀐 원장에 쓰려던 변경")], hold=0.5)
        held = wait_marker()
        ext = json.load(open(led, encoding="utf-8"))
        ext["cases"][1]["blocks"].append({"id": "BLK1", "q": "손 편집", "opened_at": now(),
                                          "resolved_at": None, "answer": None})
        with open(led, "w", encoding="utf-8") as fh:        # 락 없이 덮는다(손 편집 흉내)
            json.dump(ext, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        ext_bytes = open(led, "rb").read()
        rc, out = finish(p)
        check("lock: 외부 변경 시험의 전제(쥔 채 멈춤)가 안 섰다", held)
        check(f"lock: 읽은 뒤 바뀐 원장을 덮어썼거나 75 가 아니다(rc={rc}): {out.strip()[-160:]}", rc == LOCK_EXIT)
        check("lock: 외부 변경이 사라졌다", open(led, "rb").read() == ext_bytes)
        check("lock: 외부 변경 거부 문구가 무엇이 바뀌었는지 안 말한다", "읽은 뒤 바뀌었다" in out)

        # ⑤ 쓰는 도중 죽는다(임시 파일까지 쓰고 바꿔 끼우기 전). 원장은 한 바이트도 안 바뀌고 validate 가 성하다.
        #    다음 쓰기가 묵은 임시 파일은 지우고, 방금 생긴 것은 남긴다(10분 기준).
        seed()
        before = open(led, "rb").read()
        rc, out = finish(spawn([add("lk-a", "죽은 쓰기")], env={"QA_CASE_TEST_CRASH": "after_tmp"}))
        tmps = sorted(x for x in os.listdir(sb) if x.startswith(".cases.json.") and x.endswith(TMP_SUFFIX))
        check(f"lock: 충돌 훅이 안 걸렸다(rc={rc}) — 이 시험은 돌지 않았다", rc == TEST_CRASH_EXIT)
        check("lock: 쓰는 도중 죽었는데 원장이 바뀌었다", open(led, "rb").read() == before)
        check("lock: 죽은 쓰기가 임시 파일을 안 남겼다(바꿔 끼우기 전에 죽은 것이 아니다)", len(tmps) == 1)
        rc, out = finish(spawn([["validate"]]))
        check(f"lock: 죽은 쓰기 뒤 원장이 validate 를 못 지난다(rc={rc})", rc == 0)
        old_tmp = os.path.join(sb, tmps[0]) if tmps else os.path.join(sb, ".cases.json.none.tmp")
        if os.path.exists(old_tmp):
            t = time.time() - STALE_TMP_SECONDS - 60
            os.utime(old_tmp, (t, t))
        fresh_tmp = os.path.join(sb, ".cases.json.fresh-other-writer.tmp")
        open(fresh_tmp, "w").write("방금 생긴 임시 파일")
        rc, out = finish(spawn([add("lk-a", "다음 쓰기")]))
        check(f"lock: 죽은 쓰기 다음의 쓰기가 실패했다(rc={rc}): {out.strip()[-120:]}", rc == 0)
        check("lock: 묵은 임시 파일을 안 지웠다", tmps and not os.path.exists(old_tmp))
        check("lock: 방금 생긴 임시 파일까지 지웠다(10분 기준이 아니다)", os.path.exists(fresh_tmp))
        os.remove(fresh_tmp)

        # ⑥ 원장과 뷰 사이에서 죽으면 원장은 새것·뷰만 낡는다 — render --check 가 잡고 render 로 돌아온다.
        rc, out = finish(spawn([add("lk-b", "뷰 직전에 죽은 쓰기")], env={"QA_CASE_TEST_CRASH": "after_ledger"}))
        check(f"lock: 뷰 직전 충돌 훅이 안 걸렸다(rc={rc})", rc == TEST_CRASH_EXIT)
        check("lock: 뷰 직전에 죽었는데 원장 변경이 없다", blocks_of("lk-b") == ["뷰 직전에 죽은 쓰기"])
        rc_chk, _ = finish(spawn([["render", "--check"]]))
        rc_fix, _ = finish(spawn([["render"]]))
        rc_ok, _ = finish(spawn([["render", "--check"]]))
        check(f"lock: 낡은 뷰를 render --check 가 못 잡거나 render 가 못 고쳤다({rc_chk}/{rc_fix}/{rc_ok})",
              rc_chk != 0 and rc_fix == 0 and rc_ok == 0)

        # ⑦ 쓰는 동안 읽는 쪽은 깨진 JSON 을 한 번도 안 본다(덩치를 키워 쓰기 한 번을 길게 만든다).
        seed(pad=400)
        p = spawn([add("lk-a", f"R{i}") for i in range(6)])
        reads = bad = 0
        while p.poll() is None:
            try:
                json.loads(open(led, "rb").read().decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                bad += 1
            except OSError:
                pass
            reads += 1
        rc, out = finish(p)
        check(f"lock: 쓰는 동안 읽은 원장이 깨져 있었다({bad}/{reads}회)", bad == 0)
        check(f"lock: 읽기·쓰기 겹침 시험이 겹치지 않았다(읽기 {reads}회 · rc={rc})", reads >= 5 and rc == 0)

        # ⑧ 락 파일 자리 — 원장 실경로의 sha1 이고, 기본은 레포 밖 ~/.cache/qa-batch/locks 다.
        want = os.path.join(lock_dir(), hashlib.sha1(os.path.realpath(led).encode("utf-8")).hexdigest() + ".lock")
        check("lock: 락 파일이 원장 실경로 sha1 자리에 없다", lock_path(led) == want and os.path.exists(want))
        saved = os.environ.pop("QA_CASE_LOCK_DIR", None)      # 격리가 빠진 판에서도 예외로 죽지 않게(빨강으로 남긴다)
        try:
            check("lock: 기본 락 자리가 ~/.cache/qa-batch/locks 가 아니다",
                  lock_path(led).startswith(os.path.join(os.path.expanduser("~"), ".cache", "qa-batch", "locks") + os.sep))
        finally:
            if saved is not None:
                os.environ["QA_CASE_LOCK_DIR"] = saved
        check("lock: 충돌 훅이 임시 폴더 밖 원장에서도 켜진다", not _under_tempdir(STATE_PATH))
    finally:
        shutil.rmtree(sb, ignore_errors=True)


# ---------------------------------------------------------------- selftest — B5 MEDIUM·LOW 누적
def _findings_case(cid="fd-1", rounds=(("device", 0, 0, 0),), b5_done=False):
    """findings_rev 표지 케이스 — B4 까지 통과, rounds 만큼 B5 를 돈 상태.
    rounds = [(mode, high, medium, low)]. 표는 라운드마다 v1·v2·v3(핵심 판정 yes)."""
    c = _ok_new_case()
    c["id"] = cid
    c["findings_rev"] = FINDINGS_REV
    for p in ("B5", "B6"):
        c["phases"][p] = {"state": "unknown", "at": None, "note": ""}
    if rounds:
        c["phases"]["B5"] = {"state": "pass" if b5_done else "wip", "at": "2026-10-17T10:00:00+0900", "note": ""}
    hist = [_hist(i + 1, mode=m, high=h, medium=me, low=lo, found_by={"verifier": h} if h else None)
            for i, (m, h, me, lo) in enumerate(rounds)]
    last = rounds[-1] if rounds else ("device", 0, 0, 0)
    c["verify"] = {"rounds": len(rounds), "clean_streak": 0, "open_medium": last[2], "open_low": last[3],
                   "deferred": [], "rounds_b5": len(rounds), "history": hist}
    c["evidence"] = [e for e in c["evidence"] if e["kind"] != "verifier"] + [
        {"kind": "verifier", "at": "x", "note": "", "round": r, "verifier_id": f"v{i}", "core": "yes"}
        for r in range(1, len(rounds) + 1) for i in (1, 2, 3)]
    return c


def _defer(did, rnd, severity="medium", note=None, **kw):
    d = {"id": did, "round": rnd, "severity": severity, "note": note or f"{did} 라운드 {rnd} 의 지적 내용", "at": "x"}
    d.update(kw)
    return d


def _resolved(kind, rnd, ref="260101-other-case", why="다음 라운드 검증자가 다시 보니 재현되지 않았다는 판정", by=None):
    r = {"round": rnd, "kind": kind, "ref": ref, "why": why, "at": "2026-10-17T11:00:00+0900"}
    if by:
        r["by"] = by
    return r


def _selftest_findings(check, fails):
    """B5 MEDIUM·LOW 누적 — 표지(findings_rev) 케이스만. 옛 케이스는 I-11 옛 판 그대로."""
    other = _ok_case()
    other["id"] = "260101-other-case"

    def errs(c, *more):
        return validate({"schema_version": SCHEMA_VERSION, "cases": [c, other, *more]})

    def i11(c, *more):
        return [e for e in errs(c, *more) if "I-11" in e]

    # ── 순수 불변식: 라운드 r 의 MEDIUM·LOW 개수 == 그 라운드에 서 있던 기록 수 ────────────────
    a = _findings_case(rounds=(("device", 0, 2, 0),))
    check("findings: 개수만 적고 기록이 0건인 라운드를 받았다", bool(i11(a)))
    # 라운드 1 에 개수만 2, 라운드 2 에 0. 마지막 라운드끼리는 0 == 0 이라
    #   «마지막 라운드만 보는» 대조로는 안 잡힌다(옛 I-11 이 뚫린 자리). 앞 라운드를 보는 대조만 잡는다.
    a0 = _findings_case(rounds=(("device", 0, 2, 0), ("code_capture", 0, 0, 0)))
    check("findings: 앞 라운드 개수만 적고 다음 라운드 0 으로 사라진 지적을 받았다",
          any("라운드 1 의 MEDIUM" in e for e in i11(a0)))
    a2 = copy.deepcopy(a)
    a2["verify"]["deferred"] = [_defer("DEF1", 1), _defer("DEF2", 1)]
    check("findings: 개수와 기록이 맞는 라운드를 거부했다: " + "; ".join(i11(a2)), not i11(a2))
    b = _findings_case(rounds=(("device", 0, 2, 0), ("code_capture", 0, 0, 0)))
    b["verify"]["deferred"] = [_defer("DEF1", 1), _defer("DEF2", 1)]
    check("findings: 앞 라운드 MEDIUM 이 해소 기록 없이 다음 라운드에 0 으로 사라졌다(시나리오 B)", bool(i11(b)))
    b2 = copy.deepcopy(b)
    for d in b2["verify"]["deferred"]:
        d.update(status="fixed", resolved=_resolved("fixed", 2, ref="test/feature/x/x_test.dart",
                                                    why="라운드 2 에서 HIGH 를 고친 수정이 같이 고쳤다"))
    check("findings: 해소 근거가 있는 0 을 거부했다: " + "; ".join(i11(b2)), not i11(b2))
    b3 = copy.deepcopy(b)
    b3["verify"]["history"][1]["medium"] = 2
    b3["verify"]["open_medium"] = 2
    check("findings: 남은 지적을 마지막 라운드에도 센 정상 경로를 거부했다: " + "; ".join(i11(b3)), not i11(b3))
    b4 = copy.deepcopy(b3)
    b4["verify"]["open_medium"] = 0
    check("findings: 마지막 라운드 남은 개수(open_medium)를 0 으로 적어도 통과했다", bool(i11(b4)))
    # 해소 라운드는 발견 라운드보다 뒤여야 한다 — 개수까지 맞춰 둔 채 그 한 칸만 틀리게 만든다.
    b5 = _findings_case(rounds=(("device", 0, 0, 0), ("code_capture", 0, 0, 0)))
    b5["verify"]["deferred"] = [_defer("DEF1", 1, status="fixed", resolved=_resolved(
        "fixed", 1, ref="test/feature/x/x_test.dart", why="발견한 그 라운드에 고쳤다고 적었다"))]
    check("findings: 발견한 라운드에 해소된 것으로 적은 기록을 받았다", bool(i11(b5)))

    # ── 해소 기록의 모양 — 개수는 맞춰 두고 그 칸 하나만 틀리게 한다(다른 이유로 빨개지면 검사가 안 보인다) ──
    def one(rounds=(("device", 0, 1, 0), ("code_capture", 0, 0, 0)), **kw):
        c = _findings_case(rounds=rounds)
        c["verify"]["deferred"] = [_defer("DEF1", 1, **kw)]
        return c

    _single = (("device", 0, 1, 0),)
    check("findings: 대조군(열린 지적 하나·라운드 하나)이 성하지 않다: " + "; ".join(i11(one(rounds=_single))),
          not i11(one(rounds=_single)))

    check("findings: escalated 의 새 케이스가 원장에 없는데 받았다",
          bool(i11(one(status="escalated", resolved=_resolved("escalated", 2, ref="없는-케이스")))))
    check("findings: 원장에 있는 케이스로 올린 기록을 거부했다",
          not i11(one(status="escalated", resolved=_resolved("escalated", 2))))
    check("findings: withdrawn 에 철회를 판단한 검증자가 없는데 받았다",
          bool(i11(one(status="withdrawn", resolved=_resolved("withdrawn", 2)))))
    check("findings: withdrawn 사유가 20자 미만인데 받았다",
          bool(i11(one(status="withdrawn", resolved=_resolved("withdrawn", 2, why="오탐", by="v2")))))
    check("findings: 검증자와 사유가 있는 withdrawn 을 거부했다",
          not i11(one(status="withdrawn", resolved=_resolved("withdrawn", 2, by="v2"))))
    check("findings: 모르는 상태를 받았다", bool(i11(one(status="느낌", resolved=_resolved("fixed", 2)))))
    check("findings: 열린 지적에 해소 기록이 붙어 있는데 받았다",
          bool(i11(one(rounds=_single, status="open", resolved=_resolved("fixed", 2)))))
    check("findings: 상태와 해소 종류가 다른데 받았다",
          bool(i11(one(status="fixed", resolved=_resolved("withdrawn", 2, by="v2")))))
    check("findings: last_seen_round 가 발견 라운드보다 앞인데 받았다",
          bool(i11(one(rounds=_single, status="open", last_seen_round=0))))
    check("findings: last_seen_round 가 맞는 열린 지적을 거부했다",
          not i11(one(rounds=_single, status="open", last_seen_round=1)))

    # ── 옛 케이스(표지 없음)는 옛 판 그대로 — 개수만 적고 다음 라운드 0 도 지금처럼 지난다 ──────────
    old = copy.deepcopy(b)
    old.pop("findings_rev")
    check("findings: 표지 없는 옛 케이스에 새 불변식을 소급했다: " + "; ".join(i11(old)), not i11(old))
    old_a = copy.deepcopy(a)
    old_a.pop("findings_rev")
    check("findings: 표지 없는 옛 케이스(개수만)에 새 불변식을 소급했다", not i11(old_a))
    check("findings: 옛 모양 케이스(_ok_case)가 새 판에서 오류를 낸다: " + "; ".join(errs(_ok_case())),
          not errs(_ok_case()))

    # ── HIGH 0 · 검증자 정족수 · 수렴 판정은 표지와 무관하게 같다 ──────────────────────────────────
    for rounds in ((("device", 0, 0, 0), ("code_capture", 0, 0, 0)),
                   (("device", 1, 0, 0), ("code_capture", 0, 0, 0)),
                   (("device", 1, 0, 0), ("device", 0, 0, 0)),
                   (("device", 0, 0, 0),)):
        f = _findings_case(rounds=rounds)
        g = copy.deepcopy(f)
        g.pop("findings_rev")
        check(f"findings: 표지가 B5 통과 판정을 바꿨다({rounds})",
              b5_pass_problems(f) == b5_pass_problems(g) and b5_verifier_problems(f) == b5_verifier_problems(g)
              and route_case(f) == route_case(g))

    # ── CLI — set-verify 가 «그 자리에서» 막고(입력 단계), resolve-finding · --seen 이 정식 문이다 ────
    sb = tempfile.mkdtemp(prefix="qa_case_findings_")
    real_fixed_ref_kind = globals()["_fixed_ref_kind"]
    try:
        statef = os.path.join(sb, "cases.json")

        def run(*argv):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                try:
                    main(["--file", statef, *argv])
                    rc = 0
                except SystemExit as ex:
                    rc = ex.code if isinstance(ex.code, int) else 1
                except Exception as ex:          # 배선이 빠지면 여기로 온다 — 거부와 같은 칸에 담지 않는다
                    return -1, f"CRASH {ex!r}"
            return rc, buf.getvalue()

        def case(cid="fd-1"):
            return next(x for x in json.load(open(statef, encoding="utf-8"))["cases"] if x["id"] == cid)

        def seed(c, *more):
            save({"schema_version": SCHEMA_VERSION, "cases": [c, other, *more]}, statef)

        def votes(cid, rnd):
            for vid in ("v1", "v2", "v3"):
                run("add-evidence", cid, "--kind", "verifier", "--round", str(rnd), "--verifier-id", vid,
                    "--core", "yes", "--note", "핵심 현상 소멸 확인")

        r1 = _findings_case(rounds=(("device", 0, 1, 0),))
        r1["verify"]["deferred"] = [_defer("DEF1", 1, note="재시도 스낵바가 두 번 뜬다")]
        seed(r1)
        votes("fd-1", 2)
        rc, out = run("set-verify", "fd-1", "--round", "2", "--mode", "code_capture", "--high", "0", "--medium", "0")
        check(f"findings: 열린 MEDIUM 을 0 으로 적은 라운드를 받았다(rc={rc})", rc != 0)
        check("findings: 그 거부가 입력 단계의 안내(DEF1 · resolve-finding · --seen)가 아니다: " + out.strip()[-160:],
              "DEF1" in out and "resolve-finding" in out and "--seen" in out)
        check("findings: 거부된 set-verify 가 라운드를 늘렸다", case()["verify"]["rounds"] == 1)
        rc, out = run("set-verify", "fd-1", "--round", "2", "--mode", "code_capture", "--high", "0", "--medium", "1",
                      "--defer", "medium: 재시도 스낵바가 두 번 뜬다")
        check(f"findings: 옛 안내대로 앞 라운드 지적을 --defer 로 또 적은 라운드를 받았거나 --seen 을 안 알려 준다(rc={rc}): "
              + out.strip()[-140:], rc != 0 and "--seen DEF1" in out and case()["verify"]["rounds"] == 1)
        rc, out = run("set-verify", "fd-1", "--round", "2", "--mode", "code_capture", "--high", "0", "--medium", "3",
                      "--seen", "DEF1", "--defer", "medium: 새로 본 다른 지적이다")
        check(f"findings: 기록보다 많은 MEDIUM 을 개수만으로 받았다(rc={rc})",
              rc != 0 and "--defer" in out and case()["verify"]["rounds"] == 1)
        rc, out = run("set-verify", "fd-1", "--round", "2", "--mode", "code_capture", "--high", "0", "--medium", "2",
                      "--seen", "DEF1", "--defer", "medium: 새로 본 다른 지적이다")
        ds = case()["verify"]["deferred"]
        check(f"findings: 남은 1(--seen) + 새 1 = 2 를 거부했다(rc={rc}): {out.strip()[-120:]}", rc == 0)
        check("findings: --seen 이 기록을 새로 만들었거나 last_seen_round 를 안 바꿨다 / 새 지적이 새 라운드로 안 남았다: "
              + json.dumps([(d.get("id"), d.get("round"), d.get("last_seen_round")) for d in ds]),
              [(d.get("id"), d.get("round"), d.get("last_seen_round")) for d in ds] == [("DEF1", 1, 2), ("DEF2", 2, None)])

        # 해소 — 종류마다 근거를 실물로 확인한다.
        # «실재하는 커밋» 분기는 실행 트리의 .git 에 기대면 안 된다 — rcm tree 스냅샷에는 .git 이 없어 HEAD 가
        #   비고, 그러면 --ref 가 비었다고 거부돼 양성 대조가 거짓 빨강이 된다(옛 케이스 거부 검사도 빈 ref 로
        #   엉뚱한 이유로 통과한다). 임시 저장소의 커밋으로 대조할 저장소만 바꾼다 — 판정(`_fixed_ref_kind`)은 그대로 쓴다.
        fx_git = os.path.join(sb, "fixed_ref_repo")
        os.makedirs(fx_git)
        fx_env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}   # 러너가 물려준 GIT_DIR 등을 걷는다
        fx_env.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})

        def fx(*args):
            return subprocess.run(["git", "-C", fx_git, *args], capture_output=True, text=True, check=True,
                                  timeout=20, env=fx_env).stdout.strip()

        fx("init", "-q")
        fx("-c", "user.name=QA selftest", "-c", "user.email=qa-selftest@example.invalid",
           "-c", "core.hooksPath=/dev/null", "commit", "--allow-empty", "-qm", "fixed ref fixture")
        head = fx("rev-parse", "HEAD")
        globals()["_fixed_ref_kind"] = lambda ref, root=ROOT: real_fixed_ref_kind(ref, root=fx_git)
        why = "다음 라운드 검증자가 다시 봤을 때 같은 조작에서 안 나왔다"
        for argv, label in (
                (("DEF1", "--kind", "escalated", "--ref", "없는-케이스", "--why", why), "없는 케이스로 올렸다"),
                (("DEF1", "--kind", "escalated", "--ref", "fd-1", "--why", why), "자기 자신으로 올렸다"),
                (("DEF1", "--kind", "fixed", "--ref", "test/없는/파일_test.dart", "--why", why), "없는 테스트 경로"),
                (("DEF1", "--kind", "fixed", "--ref", "deadbeefdeadbeef", "--why", why), "없는 커밋"),
                (("DEF1", "--kind", "withdrawn", "--ref", "라운드 3 판정", "--why", "오탐", "--by", "v2"), "짧은 사유"),
                (("DEF1", "--kind", "withdrawn", "--ref", "라운드 3 판정", "--why", why), "검증자 없음"),
                (("DEF1", "--kind", "withdrawn", "--ref", "라운드 3 판정", "--why", why, "--by", "누군가"),
                 "원장에 없는 검증자"),
                (("DEF9", "--kind", "fixed", "--ref", head, "--why", why), "없는 지적"),
                (("DEF1", "--kind", "fixed", "--ref", head, "--why", "짧다"), "사유가 짧다")):
            rc, out = run("resolve-finding", "fd-1", *argv)
            check(f"findings: resolve-finding 이 {label} 를 받았다(rc={rc}): {out.strip()[-100:]}", rc != 0)
        check("findings: 거부된 resolve-finding 이 기록을 바꿨다",
              case()["verify"]["deferred"][0].get("status") in (None, "open"))
        rc, out = run("resolve-finding", "fd-1", "DEF1", "--kind", "fixed", "--ref", head, "--why", why)
        d1 = case()["verify"]["deferred"][0]
        check(f"findings: 실재하는 커밋으로 고친 기록을 거부했다(rc={rc}): {out.strip()[-120:]}", rc == 0)
        check("findings: 해소 기록의 모양이 틀렸다: " + json.dumps(d1, ensure_ascii=False)[:160],
              d1.get("status") == "fixed" and (d1.get("resolved") or {}).get("round") == 3
              and (d1.get("resolved") or {}).get("ref") == head)
        rc, out = run("resolve-finding", "fd-1", "DEF1", "--kind", "withdrawn", "--ref", "x", "--why", why, "--by", "v2")
        check("findings: 이미 해소된 지적을 다시 해소했다", rc != 0)
        rc, out = run("resolve-finding", "fd-1", "DEF2", "--kind", "withdrawn", "--ref", "라운드 2 표 v3",
                      "--why", "라운드 2 의 v3 가 같은 조작을 다시 해 보니 재현되지 않았다", "--by", "human:reviewer")
        check(f"findings: 사람이 철회한 기록(--by human:…)을 거부했다(rc={rc}): {out.strip()[-120:]}", rc == 0)
        votes("fd-1", 3)
        rc, out = run("set-verify", "fd-1", "--round", "3", "--mode", "device", "--high", "0", "--medium", "1",
                      "--seen", "DEF1")
        check(f"findings: 해소된 지적에 --seen 을 받았다(rc={rc})", rc != 0 and case()["verify"]["rounds"] == 2)
        rc, out = run("set-verify", "fd-1", "--round", "3", "--mode", "device", "--high", "0", "--medium", "0")
        check(f"findings: 둘 다 해소한 뒤의 0 을 거부했다(rc={rc}): {out.strip()[-120:]}", rc == 0)
        rc, out = run("validate")
        check(f"findings: 해소까지 거친 원장이 validate 를 못 지난다: {out.strip()[-160:]}", rc == 0)

        # 뒤늦게 적기(add-finding) — 표지 케이스는 그 라운드의 개수도 같이 올린다(기록과 개수가 늘 같다).
        rc, out = run("add-finding", "fd-1", "--severity", "low", "--note", "라운드 3 에서 빠뜨린 LOW 하나")
        c4 = case()
        check(f"findings: 표지 케이스의 add-finding 이 실패했다(rc={rc}): {out.strip()[-120:]}", rc == 0)
        check("findings: add-finding 이 마지막 라운드 개수·남은 개수를 안 올렸다",
              c4["verify"]["history"][-1]["low"] == 1 and c4["verify"]["open_low"] == 1
              and c4["verify"]["deferred"][-1].get("round") == 3)
        rc, out = run("validate")
        check(f"findings: add-finding 뒤 원장이 validate 를 못 지난다: {out.strip()[-160:]}", rc == 0)

        # --amend --promote — 앞 라운드에서 넘어온 지적도 HIGH 로 옮길 수 있다(표지 케이스는 서 있는 기록 전체).
        p = _findings_case(rounds=(("device", 0, 1, 0), ("code_capture", 0, 1, 0)))
        p["verify"]["deferred"] = [_defer("DEF1", 1, note="넘어온 MEDIUM 하나", last_seen_round=2)]
        seed(p)
        rc, out = run("set-verify", "fd-1", "--round", "2", "--amend", "--high", "1", "--found-by", "codex=1",
                      "--medium", "0", "--promote", "DEF1")
        check(f"findings: 앞 라운드에서 넘어온 지적의 --promote 를 거부했다(rc={rc}): {out.strip()[-140:]}", rc == 0)
        check("findings: --promote 가 넘어온 지적에 HIGH 표시를 안 남겼다",
              (case()["verify"]["deferred"][0].get("promoted") or {}).get("to") == "high")

        # --amend --promote 를 실제 CLI 가 만든 지적으로 — `--defer` 가 적은 기록은 status:"open" 을 갖는다.
        #   손으로 만든 픽스처(status 없음)로만 보면 «HIGH 로 옮겼는데 상태가 open» 모순을 못 본다.
        q = _findings_case(rounds=())
        seed(q)
        votes("fd-1", 1)
        rc0, out0 = run("set-verify", "fd-1", "--round", "1", "--mode", "device", "--high", "0", "--medium", "1",
                        "--defer", "medium: CLI 로 적은 MEDIUM 하나 — 나중에 HIGH 로 올린다")
        rc, out = run("set-verify", "fd-1", "--round", "1", "--amend", "--high", "1", "--found-by", "codex=1",
                      "--medium", "0", "--promote", "DEF1")
        dq = (case()["verify"].get("deferred") or [{}])[0]
        check(f"findings: CLI 로 적은 지적의 --amend --promote 가 거부됐다({rc0}/{rc}): {(out0 + out).strip()[-160:]}",
              rc0 == 0 and rc == 0)
        check("findings: HIGH 로 옮긴 기록의 상태가 promoted 가 아니다: " + json.dumps(dq, ensure_ascii=False)[:160],
              dq.get("status") == "promoted" and (dq.get("promoted") or {}).get("to") == "high")
        rc, out = run("validate")
        check(f"findings: --promote 뒤 원장이 validate 를 못 지난다: {out.strip()[-160:]}", rc == 0)

        # 표지 없는 옛 케이스 — --seen · resolve-finding 은 모른다(옛 I-11 이 해소 기록을 «남은 것» 으로 센다).
        o = _findings_case(rounds=(("device", 0, 1, 0),))
        o.pop("findings_rev")
        o["verify"]["deferred"] = [_defer("DEF1", 1)]
        seed(o)
        rc, _ = run("resolve-finding", "fd-1", "DEF1", "--kind", "fixed", "--ref", head, "--why", why)
        check("findings: 표지 없는 옛 케이스에 resolve-finding 을 받았다", rc != 0)
        votes("fd-1", 2)
        rc, out = run("set-verify", "fd-1", "--round", "2", "--mode", "code_capture", "--high", "0", "--medium", "0")
        check(f"findings: 표지 없는 옛 케이스의 옛 흐름(다음 라운드 0)을 막았다(rc={rc}): {out.strip()[-120:]}", rc == 0)

        rc, out = run("new", "fd-new", "--title", "t", "--feature", "f", "--raw", "신고 원문 그대로 적는다")
        check(f"findings: new 가 표지(findings_rev)를 안 붙였다(rc={rc})",
              rc == 0 and case("fd-new").get("findings_rev") == FINDINGS_REV)
    finally:
        globals()["_fixed_ref_kind"] = real_fixed_ref_kind
        shutil.rmtree(sb, ignore_errors=True)


# ---------------------------------------------------------------- selftest: B5 이어받기 · B5 1라운드 종료
def _selftest_b5_carry_one_round(check, fails):
    """B5 이어받기·B5 1라운드 종료를 받고 거부하는 결과로 잠근다.

    이어받기: 시험·로직 층만 바뀌면 이어받고(dev 머지가 섞여도), 화면 파일·assets·rois.json 이 하나라도 섞이면 거부한다. 판정 모듈을 못
    부르면 거부한다. 이어받기 기록이 있으면 옛 지문의 표로 B5 통과를 받고, 기록이 없거나 판정을 못 지나면 거부한다.
    1라운드 종료: MEDIUM 3건은 1라운드로 마치고, MEDIUM 4건 · HIGH 1건 · 검증자 한 명 · 한 모델만 있는 짝은 마치지 않는다.
    """
    # ── 이어받기 판정(모형 레포) ─────────────────────────────────────────────────────────────────────
    check("carry: 공용 판정 모듈(scripts/render_paths.py)을 못 불렀다", load_render_paths() is not None)
    sb = tempfile.mkdtemp(prefix="qa_case_carry_")
    try:
        def g(*args):
            return subprocess.run(["git", "-C", sb, "-c", "user.name=QA selftest",
                                   "-c", "user.email=qa-selftest@example.invalid", *args],
                                  capture_output=True, text=True)

        def w(rel, body):
            p = os.path.join(sb, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(body)

        def head():
            return g("rev-parse", "HEAD").stdout.strip()

        def fx(base):
            h = head()
            return {"patch_id": patch_id_of(sb, base, h), "patch_algo": PATCH_ALGO, "head": h, "base_sha": base}

        g("init", "-q")
        g("checkout", "-q", "-b", "dev")
        for rel in ("lib/feature/x/ui/x_page.dart", "lib/feature/x/cubit/x_cubit.dart", "test/x_test.dart",
                    "assets/a/README.md", "docs/project-guide/impl/settings/x.rois.json", "lib/feature/y/ui/y_page.dart"):
            w(rel, f"// {rel} 처음\n")
        g("add", "-A")
        g("commit", "-qm", "base")
        base = head()
        g("checkout", "-q", "-b", "fix/carry")
        w("lib/feature/x/ui/x_page.dart", "// 고친 화면\n")
        g("commit", "-qam", "fix")
        fa = fx(base)
        w("test/x_test.dart", "// 시험 문체만 고쳤다\n")
        g("commit", "-qam", "test only")
        fb = fx(base)
        paths, why = b5_carry_problem(fa, fb, root=sb)
        check(f"carry: 시험 파일만 바뀐 수정을 이어받지 않았다: {paths} {why}", why is None and paths == ["test/x_test.dart"])
        w("lib/feature/x/cubit/x_cubit.dart", "// 로직만 고쳤다\n")
        g("commit", "-qam", "cubit only")
        fc = fx(base)
        paths, why = b5_carry_problem(fb, fc, root=sb)
        check(f"carry: 로직 층(cubit)만 바뀐 수정을 이어받지 않았다(dlp --carry-p3 와 같은 판정): {paths} {why}",
              why is None and paths == ["lib/feature/x/cubit/x_cubit.dart"])
        # dev 에 다른 화면 파일이 들어오고 그것을 머지한 뒤 시험만 더 고쳤다. 수정 내용만 비교하므로 dev 의 화면 파일은 안 센다.
        g("checkout", "-q", "dev")
        w("lib/feature/y/ui/y_page.dart", "// dev 가 바꾼 다른 화면\n")
        g("commit", "-qam", "dev change")
        g("checkout", "-q", "fix/carry")
        g("merge", "-q", "--no-edit", "dev")
        w("test/x_test.dart", "// 머지 뒤 시험을 또 고쳤다\n")
        g("commit", "-qam", "test after merge")
        fm = fx(g("merge-base", "HEAD", "dev").stdout.strip())
        paths, why = b5_carry_problem(fc, fm, root=sb)
        check(f"carry: dev 머지가 섞인 시험 변경을 이어받지 않았다(dev 의 화면 파일을 셌다): {paths} {why}",
              why is None and paths == ["test/x_test.dart"])
        for rel, label in (("lib/feature/x/ui/x_page.dart", "화면 파일"), ("assets/a/README.md", "assets 안 마크다운"),
                           ("docs/project-guide/impl/settings/x.rois.json", "docs 아래 rois.json")):
            g("reset", "-q", "--hard", fm["head"])
            w(rel, f"// {label} 를 바꿨다\n")
            w("test/x_test.dart", f"// {label} 와 함께 시험도\n")
            g("commit", "-qam", label)
            fz = fx(fm["base_sha"])
            paths, why = b5_carry_problem(fm, fz, root=sb)
            check(f"carry: {label} 가 섞인 변경을 이어받았다: {paths}", bool(why) and rel in why)
        rp_path = os.path.join(ROOT, "scripts", "render_paths.py")
        saved = _RENDER_PATHS_CACHE.get(rp_path, "없음")
        _RENDER_PATHS_CACHE[rp_path] = None
        try:
            _p, why = b5_carry_problem(fb, fc, root=sb)
            check("carry: 판정 모듈을 못 불렀는데 이어받았다", bool(why) and "render_paths" in why)
        finally:
            if saved == "없음":
                _RENDER_PATHS_CACHE.pop(rp_path, None)
            else:
                _RENDER_PATHS_CACHE[rp_path] = saved
        _p, why = b5_carry_problem(dict(fb, patch_algo="옛 셈법"), fc, root=sb)
        check("carry: 셈법이 다른 지문으로 이어받았다", bool(why))
    finally:
        shutil.rmtree(sb, ignore_errors=True)

    # ── 이어받기 원장 대조(순수): 옛 지문의 표로 B5 통과 · 이어받기 기록 ─────────────────────────────────
    new_pid = "e" * 64

    def i13(c):
        return [x for x in validate({"schema_version": SCHEMA_VERSION, "cases": [c]}) if "I-13" in x]

    def carry_rec(paths, frm=_SELFTEST_PATCH, to=new_pid, epoch=0, where="B5 pass"):
        return {"at": "x", "epoch": epoch, "where": where, "patch_algo": PATCH_ALGO, "from_patch_id": frm,
                "to_patch_id": to, "from_head": "a" * 40, "to_head": "c" * 40, "paths": list(paths),
                "verdict": "non_render", "judge": "scripts/render_paths.py"}

    b5 = _fresh_case()
    b5["phases"]["B5"] = {"state": "pass", "at": "2026-12-09T10:00:00+0900", "note": ""}
    b5["verify"] = {"rounds": 2, "clean_streak": 2, "open_medium": 0, "open_low": 0, "deferred": [],
                    "history": [dict(_hist(1), epoch=0), dict(_hist(2, mode="code_capture"), epoch=0)]}
    for e in b5["evidence"]:
        if e["kind"] == "verifier":
            e["epoch"] = 0
    b5["b5_seal"] = {"tree_digest": "t" * 16, "head": "c" * 40, "base_sha": "b" * 40, "base_ref": "origin/dev",
                     "patch_id": new_pid, "patch_algo": PATCH_ALGO, "at": "x"}
    check("carry: 시험 전제: 표·캡처의 지문이 B5 봉인과 다른데 B5 통과를 받았다",
          any("B5 봉인" in x for x in i13(b5)))
    ok = copy.deepcopy(b5)
    ok["b5_carries"] = [carry_rec(["test/x_test.dart"])]
    check("carry: 화면과 무관한 변경을 이어받은 기록이 있는데 옛 지문의 표로 B5 통과를 거부했다: " + "; ".join(i13(ok)),
          not i13(ok))
    bad = copy.deepcopy(b5)
    bad["b5_carries"] = [carry_rec(["test/x_test.dart", "lib/feature/x/ui/x_page.dart"])]
    check("carry: 화면 파일이 섞인 이어받기 기록을 받았다",
          any("판정을 못 지난다" in x for x in i13(bad)) and any("B5 봉인" in x for x in i13(bad)))
    old = copy.deepcopy(ok)
    old["fix_epoch"] = 1
    old["b5_carries"][0]["epoch"] = 0
    check("carry: 지난 수정 회차의 이어받기 기록이 지금 회차의 표를 이어 주었다",
          not carried_to(old, _SELFTEST_PATCH, new_pid))
    legacy = _ok_case()
    legacy["b5_carries"] = [carry_rec(["test/x_test.dart"])]
    check("carry: 표지 없는 옛 케이스에 이어받기 기록을 받았다",
          any("b5_carries" in x for x in validate({"schema_version": SCHEMA_VERSION, "cases": [legacy]})))
    rs = copy.deepcopy(ok)
    rs["b5_seal"]["patch_id"] = _SELFTEST_PATCH
    rs["reseals"] = [{"at": "x", "head": "c" * 40, "patch_id": new_pid, "patch_algo": PATCH_ALGO, "carried": True}]
    check("carry: 이어받기 기록과 이어지는 재봉인을 거부했다: " + "; ".join(x for x in i13(rs) if "재봉인" in x),
          not any("재봉인" in x for x in i13(rs)))
    rs2 = copy.deepcopy(rs)
    rs2.pop("b5_carries")
    check("carry: 이어받기 기록 없이 지문이 다른 재봉인을 받았다", any("재봉인" in x for x in i13(rs2)))

    # ── 이어받기 배선: B5 통과 전 대조(_check_fix_current)가 판정을 불러 기록을 남기고, 막히면 거부한다 ─────────
    real_fp, real_cp = globals()["fix_fingerprint"], globals()["b5_carry_problem"]
    cur = {"patch_id": new_pid, "patch_algo": PATCH_ALGO, "head": "c" * 40, "base_sha": "b" * 40, "base_ref": "origin/dev"}
    globals()["fix_fingerprint"] = lambda *a_, **k_: dict(cur)
    try:
        for verdict, label in ((None, "화면 무관"), ("화면과 무관하다고 정한 경로 밖의 파일이 바뀌었다: lib/a.dart", "화면 섞임")):
            globals()["b5_carry_problem"] = (lambda v: lambda f, t, root=None: (["test/x_test.dart"], v))(verdict)
            c = copy.deepcopy(b5)
            c.pop("b5_seal")
            c["phases"]["B5"] = {"state": "unknown", "at": None, "note": ""}
            _AFTER_COMMIT.clear()
            try:
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    _check_fix_current(c, "B5")
                rc = 0
            except SystemExit:
                rc = 1
            recs = c.get("b5_carries") or []
            if verdict is None:
                check(f"carry: 화면과 무관한 변경인데 B5 통과 전 대조가 거부했거나 기록을 안 남겼다(rc={rc})",
                      rc == 0 and len(recs) == 1 and recs[0]["paths"] == ["test/x_test.dart"]
                      and recs[0]["from_patch_id"] == _SELFTEST_PATCH and recs[0]["to_patch_id"] == new_pid
                      and recs[0]["where"] == "B5 pass" and bool(_AFTER_COMMIT))
                check("carry: 남긴 이어받기 기록이 원장 대조를 못 지난다: " + "; ".join(_carry_errs(c, "t")),
                      not _carry_errs(c, "t"))
            else:
                check(f"carry: {label} 변경인데 B5 통과 전 대조가 받았다(rc={rc})", rc == 1 and not recs)
        _AFTER_COMMIT.clear()
    finally:
        globals()["fix_fingerprint"], globals()["b5_carry_problem"] = real_fp, real_cp

    # ── 1라운드 종료(순수) ────────────────────────────────────────────────────────────────
    def one(medium=0, high=0, lanes=(("device", "sonnet"), ("device", "opus"), ("read", "sonnet"), ("read", "opus")),
            cores=None, rounds=1):
        c = _rule_case("or-1")
        c["evidence"] = [e for e in c["evidence"] if e["kind"] != "verifier"]
        for r in range(1, rounds + 1):
            for i, (lane, model) in enumerate(lanes):
                v = {"kind": "verifier", "at": "x", "note": "", "round": r, "verifier_id": f"v{r}{i}",
                     "core": (cores or ["yes"] * len(lanes))[i], "fix": _selftest_fix(), "epoch": fix_epoch(c)}
                if lane:
                    v["lane"] = lane
                if model:
                    v["model"] = model
                c["evidence"].append(v)
            apply_verify_round(c, r, high if r == rounds else 0, medium, 0, mode="device" if r == 1 else "code_capture",
                               verifiers=len(lanes), found_by={"verifier": high} if (high and r == rounds) else None)
        return c

    c3 = one(medium=3)
    check(f"one: HIGH 0 · MEDIUM 3 인 첫 라운드로 마치지 않았다: {one_round_close_problems(c3)} {b5_pass_problems(c3)}",
          not one_round_close_problems(c3) and not b5_pass_problems(c3) and not b5_verifier_problems(c3))
    r3 = route_case(c3)
    check(f"one: 1라운드 종료를 B5 통과로 안내하지 않았다: {r3}",
          r3[0] == "ACTION" and "B5 pass" in r3[1][2] and "1라운드 종료" in r3[1][2])
    c4 = one(medium=4)
    check("one: MEDIUM 4건인 첫 라운드로 마쳤다",
          bool(one_round_close_problems(c4)) and any("MEDIUM 이 4건" in p for p in b5_pass_problems(c4)))
    check(f"one: MEDIUM 4건이면 다음 라운드로 안내하지 않았다: {route_case(c4)}",
          route_case(c4)[0] == "ACTION" and "B5 pass" not in route_case(c4)[1][2])
    h1 = one(high=1)
    check("one: HIGH 1건인 첫 라운드로 마쳤다", bool(one_round_close_problems(h1)) and bool(b5_pass_problems(h1)))
    solo = one(lanes=(("device", "sonnet"),))
    check("one: 검증자 한 명인 첫 라운드로 마쳤다", bool(one_round_close_problems(solo)) and bool(b5_pass_problems(solo)))
    mono = one(lanes=(("device", "sonnet"), ("device", "opus"), ("read", "sonnet"), ("read", "sonnet")))
    check("one: 정독 짝이 Sonnet 만인 첫 라운드로 마쳤다",
          any("정독 짝에 opus" in p for p in one_round_close_problems(mono)))
    mono_dev = one(lanes=(("device", "opus"), ("device", "opus"), ("read", "sonnet"), ("read", "opus")))
    check("one: 기기 판정 짝이 Opus 만인 첫 라운드로 마쳤다", bool(one_round_close_problems(mono_dev)) and bool(b5_pass_problems(mono_dev)))
    dev_only = one(lanes=(("device", "sonnet"), ("device", "opus")))
    check("one: 정독 짝 없이 기기 판정 짝만 돈 첫 라운드로 마쳤다(옛 흐름: 2라운드 규칙 그대로)",
          bool(one_round_close_problems(dev_only)) and bool(b5_pass_problems(dev_only)))
    unmarked = one(lanes=((None, None), (None, None)))
    check("one: 모델·갈래를 적지 않은 옛 표로 1라운드에 마쳤다", bool(one_round_close_problems(unmarked))
          and any("1라운드 종료 조건" not in p for p in b5_pass_problems(unmarked)))
    split = one(cores=["yes", "yes", "yes", "unsure"])
    check("one: 핵심 판정이 갈린 첫 라운드로 마쳤다", bool(one_round_close_problems(split)))
    two = one(rounds=2)
    check("one: 두 라운드를 돈 케이스를 1라운드 종료로 읽었다(옛 2라운드 통과는 그대로)",
          bool(one_round_close_problems(two)) and not b5_pass_problems(two))
    # ── 재라운드 인원(REROUND_RULE) ───────────────────────────────────────────────────────────
    def rr(lanes2, high1=1, stamp=True, need=None):
        c = _rule_case("rr-1")
        c["evidence"] = [e for e in c["evidence"] if e["kind"] != "verifier"]
        if stamp:
            c["reround_rule"] = REROUND_RULE
        if need:
            c["reround_device_min"] = need
        for r, lanes, hi in ((1, (("device", "sonnet"), ("device", "opus"), ("read", "sonnet"), ("read", "opus")), high1),
                             (2, lanes2, 0)):
            for i, (lane, model) in enumerate(lanes):
                c["evidence"].append({"kind": "verifier", "at": "x", "note": "", "round": r, "verifier_id": f"r{r}{i}",
                                      "core": "yes", "fix": _selftest_fix(), "epoch": fix_epoch(c),
                                      "lane": lane, "model": model})
            apply_verify_round(c, r, hi, 0, 0, mode="device", verifiers=len(lanes),
                               found_by={"verifier": hi} if hi else None)
        return c

    ok_rr = rr((("device", "sonnet"), ("read", "opus")))
    check(f"rr: 기기 Sonnet 1 + 정독 Opus 1 재라운드를 거부했다: {b5_verifier_problems(ok_rr)}",
          not reround_panel_problems(ok_rr, 2) and not b5_verifier_problems(ok_rr))
    two_dev = rr((("device", "sonnet"), ("device", "opus")))
    check("rr: 정독 Opus 없이 기기 두 명만 돈 재라운드를 받았다",
          any("opus 정독" in p for p in b5_verifier_problems(two_dev)))
    opus_dev = rr((("device", "opus"), ("read", "opus")))
    check("rr: 기기 판정이 Opus 뿐인 재라운드를 받았다", any("sonnet 이 없다" in p for p in b5_verifier_problems(opus_dev)))
    recur_one = rr((("device", "sonnet"), ("read", "opus")), need=REROUND_DEVICE_RECUR)
    check("rr: 재발 기능인데 기기 판정 1명인 재라운드를 받았다", any("기기 판정 2명으로 되돌렸다" in p for p in b5_verifier_problems(recur_one)))
    recur_ss = rr((("device", "sonnet"), ("device", "sonnet"), ("read", "opus")), need=REROUND_DEVICE_RECUR)
    check("rr: 재발 기능인데 기기 판정이 Sonnet 둘뿐인 재라운드를 받았다",
          any("Sonnet·Opus 짝" in p for p in b5_verifier_problems(recur_ss)))
    zero_dev = rr((("read", "opus"), ("read", "sonnet")))
    check("rr: 기기 판정 없이 정독만 돈 재라운드를 받았다(기본 하한 1명)",
          any("기기 판정 표가 0명" in p for p in reround_panel_problems(zero_dev, 2)))
    bad_min = rr((("device", "sonnet"), ("read", "opus")), need="2")
    check("rr: 문자열로 손편집한 기기 하한을 받았다",
          any("reround_device_min 값이" in p for p in reround_panel_problems(bad_min, 2)))
    recur_ok = rr((("device", "sonnet"), ("device", "opus"), ("read", "opus")), need=REROUND_DEVICE_RECUR)
    check(f"rr: 재발 기능의 기기 2 + 정독 Opus 재라운드를 거부했다: {b5_verifier_problems(recur_ok)}",
          not b5_verifier_problems(recur_ok))
    no_high = rr((("device", "sonnet"), ("device", "sonnet")), high1=0)
    check("rr: 앞 라운드에 HIGH 가 없던 2라운드에 재라운드 짝 조건을 걸었다", not reround_panel_problems(no_high, 2))
    unstamped = rr((("device", "sonnet"), ("device", "sonnet")), stamp=False)
    check("rr: 재라운드 표지 없는 옛 케이스에 새 짝 조건을 걸었다", not reround_panel_problems(unstamped, 2))
    unmarked_rr = rr(((None, None), ("read", "opus")))
    check("rr: 모델·갈래 없는 표가 든 재라운드를 받았다", any("모델·갈래" in p for p in reround_panel_problems(unmarked_rr, 2)))
    check("rr: new 가 재라운드 표지를 안 붙였다", _stamp_new_case({}).get("reround_rule") == REROUND_RULE)
    old_c = {"id": "old", "feature": "f", "status": "closed"}
    open_c = {"id": "op", "feature": "f", "status": "active", "reround_rule": REROUND_RULE}
    other_c = {"id": "ot", "feature": "g", "status": "active", "reround_rule": REROUND_RULE}
    new_c = {"id": "nw", "feature": "f", "status": "active", "reround_rule": REROUND_RULE}
    pool = [old_c, open_c, other_c, new_c]
    check("rr: 재발 표시가 거부됐다", mark_recur(pool, new_c, "old") is None and new_c.get("recur_of") == "old")
    check("rr: 재발 표시가 같은 기능의 열린 케이스를 기기 2명으로 안 올렸다",
          new_c.get("reround_device_min") == 2 and open_c.get("reround_device_min") == 2)
    check("rr: 재발 표시가 다른 기능까지 올렸다", "reround_device_min" not in other_c)
    check("rr: 다른 기능 케이스를 재발 원본으로 받았다", mark_recur(pool, other_c, "old") is not None)
    check("rr: 닫히지 않은 케이스를 재발 원본으로 받았다", mark_recur(pool, new_c, "op") is not None)
    check("rr: 없는 케이스를 재발 원본으로 받았다", mark_recur(pool, new_c, "nope") is not None)
    self_c = {"id": "sf", "feature": "f", "status": "closed", "reround_rule": REROUND_RULE}
    check("rr: 자기 자신을 재발 원본으로 받았다", "자기 자신" in (mark_recur(pool + [self_c], self_c, "sf") or ""))

    legacy_rule = copy.deepcopy(c3)
    legacy_rule.pop("verify_rule")
    check("one: 검증 정책 표지 없는 케이스를 1라운드로 마쳤다", bool(one_round_close_problems(legacy_rule)))
    # 마무리 정리: 1라운드 종료면 MEDIUM 은 등급과 상관없이 고치고, LOW 는 종합 등급 LOW 만 고친다.
    MMM = {"impact": "M", "difficulty": "M", "time": "M"}
    check("one: 1라운드 종료 기준이 MEDIUM(M,M,M)을 고칠 항목으로 안 본다",
          triage_must_fix(dict(MMM, severity="medium"), TRIAGE_ONE_ROUND_RULE) is True)
    check("one: 1라운드 종료 기준이 LOW(M,M,M)를 고칠 항목으로 봤다",
          triage_must_fix(dict(MMM, severity="low"), TRIAGE_ONE_ROUND_RULE) is False)
    check("one: 1라운드 종료 기준이 LOW(L,L,L)를 고칠 항목으로 안 본다",
          triage_must_fix({"impact": "L", "difficulty": "L", "time": "L", "severity": "low"}, TRIAGE_ONE_ROUND_RULE) is True)
    p3 = copy.deepcopy(c3)
    p3["phases"]["B5"] = {"state": "pass", "at": "2026-12-09T10:00:00+0900", "note": ""}
    p2 = copy.deepcopy(two)
    p2["phases"]["B5"] = {"state": "pass", "at": "2026-12-09T10:00:00+0900", "note": ""}
    check("one: 1라운드로 마친 케이스의 마무리 정리 기준이 MEDIUM 을 모두 고치는 기준이 아니다",
          triage_rule_of(p3) == TRIAGE_ONE_ROUND_RULE and triage_rule_of(p2) == TRIAGE_FIX_RULE)
    item = {"id": "TRI1", "finding": "DEF1", "round": 1, "severity": "medium", "detail": "상세 내용 여덟 글자",
            "how": "고치는 방법 여덟 글자", **MMM, "overall": "M", "fix_rule": TRIAGE_FIX_RULE, "must_fix": False,
            "status": "reported", "at": "2026-12-09T10:00:00+0900"}
    p3["triage"] = [dict(item)]
    check("one: 1라운드로 마친 케이스의 MEDIUM 을 다른 기준으로 남긴 항목을 받았다",
          any("B5 종료 방식과 맞지 않는다" in x for x in _rule_errs(p3, "t")))
    p2["verify"]["rounds"] = 2
    p2["triage"] = [dict(item, round=2, fix_rule=TRIAGE_ONE_ROUND_RULE, must_fix=True, status="fixed")]
    check("one: 2라운드를 돈 케이스에 1라운드 종료 기준을 붙인 항목을 받았다",
          any("B5 종료 방식과 맞지 않는다" in x for x in _rule_errs(p2, "t")))


# ---------------------------------------------------------------- selftest — 증거 신선도 · 봉인 · 게이트 결합
_SELFTEST_PATCH = "f" * 64          # 자기검증 픽스처의 수정 내용 지문(patch_id_of 가 내는 sha256 꼴)


def _selftest_fix(patch_id=_SELFTEST_PATCH):
    """증거에 붙는 수정 내용 지문 한 벌(selftest 용) — add-evidence 가 남기는 모양."""
    return {"patch_id": patch_id, "patch_algo": PATCH_ALGO, "head": "a" * 40, "base_sha": "b" * 40,
            "base_ref": "origin/dev", "source": "head"}


def _fresh_case(cid="fr-1", epoch=0, after_epoch=0, gate_epoch=0, bound=True, digest=True):
    """evidence_rev 표지 케이스 — B4 통과, B5·B6 미착수. 옛 모양(_ok_case)에 표지·회차·결합·수정 내용 지문만 더했다."""
    c = _ok_case()
    c["id"] = cid
    c["evidence_rev"], c["fix_epoch"] = EVIDENCE_REV, epoch
    for p in ("B5", "B6"):
        c["phases"][p] = {"state": "unknown", "at": None, "note": ""}
    for e in c["evidence"]:
        if e["kind"] in ("after_capture", "verifier"):
            e["fix"] = _selftest_fix()
        if e["kind"] == "after_capture":
            e["epoch"] = after_epoch
        if e["kind"] == "gate":
            e["epoch"] = gate_epoch
            if bound:
                e["bind"] = {"gate": {"job": "901", "sha": "a" * 40, "scope": "full", "source": "qa-batch-gate-job"}}
    if digest:
        c["scenarios"]["input_digest"] = "b" * 64
    return c


def _selftest_patch_ledger_paths(check, fails):
    """수정 내용 지문은 원장 폴더를 세지 않는다.

    묶음 브랜치에는 케이스 카드만 고친 커밋이 실제로 들어간다. 그 폴더를 세면
    B5 봉인 뒤 카드만 고쳐도 재봉인이 «수정 내용이 바뀌었다 — B4 부터 다시» 로 거부된다.
    """
    sb = tempfile.mkdtemp(prefix="qa_case_patch_")
    try:
        def g(*args):
            return subprocess.run(["git", "-C", sb, "-c", "user.name=QA selftest",
                                   "-c", "user.email=qa-selftest@example.invalid", *args],
                                  capture_output=True, text=True)

        def w(rel, body, mode="w"):
            p = os.path.join(sb, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, mode, encoding="utf-8") as fh:
                fh.write(body)

        def head():
            return g("rev-parse", "HEAD").stdout.strip()

        g("init", "-q")
        g("checkout", "-q", "-b", "dev")
        w("lib/fix.dart", "const label = '고치기 전';\n")
        w("docs/project-guide/qa-cases/c1/case.md", "# 진단 카드\n")
        w("docs/project-guide/qa-cases-archive/note.md", "이름만 비슷한 옆 폴더\n")
        g("add", "-A")
        g("commit", "-qm", "base")
        base = head()
        g("checkout", "-q", "-b", "fix/qa-patch")
        w("lib/fix.dart", "const label = '고친 뒤';\n")
        g("commit", "-qam", "fix")
        fixed = patch_id_of(sb, base, head())
        check("patch: 시험 전제 — 고친 커밋의 수정 내용 지문을 못 셌다", bool(fixed) and len(str(fixed)) == 64)
        w("docs/project-guide/qa-cases/c1/case.md", "## 수정 기록\n", "a")
        w("docs/project-guide/qa-cases/cases.json", "{}\n")
        g("add", "-A")
        g("commit", "-qm", "card")
        check("patch: 케이스 카드·원장만 고친 커밋이 수정 내용 지문을 바꿨다", patch_id_of(sb, base, head()) == fixed)
        w("docs/project-guide/qa-cases-archive/note.md", "옆 폴더를 고쳤다\n", "a")
        g("commit", "-qam", "sibling")
        sib = patch_id_of(sb, base, head())
        check("patch: 원장 폴더와 이름만 비슷한 옆 폴더의 변경까지 지문에서 뺐다", bool(sib) and sib != fixed)
        w("lib/fix.dart", "// 한 줄 더 고쳤다\n", "a")
        g("commit", "-qam", "more fix")
        more = patch_id_of(sb, base, head())
        check("patch: 코드를 더 고쳤는데 수정 내용 지문이 그대로다", bool(more) and more not in (fixed, sib))
    finally:
        shutil.rmtree(sb, ignore_errors=True)


def _selftest_freshness(check, fails, target=None):
    """증거 신선도·B5 봉인(재봉인 구멍)·게이트 결합·시나리오 입력·4.5 무대 기록.

    `target` = 모형 레포에 넣어 CLI 로 태울 qa_case.py(기본은 이 파일). 고치기 전 판을 넣으면 같은 시험이 빨개지는지 본다.
    """
    import importlib.util

    other = _ok_case()
    other["id"] = "fr-other"

    def i13(c, *more):
        return [e for e in validate({"schema_version": SCHEMA_VERSION, "cases": [c, other, *more]})
                if " I-13 " in e or " I-2 " in e]

    # ── 순수 불변식 ────────────────────────────────────────────────────────────────────────
    check("fresh: 지금 회차 증거만 있는 표지 케이스를 거부했다: " + "; ".join(i13(_fresh_case())), not i13(_fresh_case()))
    check("fresh: 과거 회차 after_capture 로 지금 회차의 B4 통과를 받았다(요청서 완료 조건)",
          any("수정 후 캡처" in e for e in i13(_fresh_case(epoch=1, gate_epoch=1))))
    c = _fresh_case(epoch=1, gate_epoch=1)
    for e in c["evidence"]:
        if e["kind"] == "after_capture":
            e["superseded_epoch"] = 1
    check("fresh: 같은 자리를 다시 찍어 교체로 적은 수정 후 캡처를 거부했다: " + "; ".join(i13(c)), not i13(c))
    check("fresh: 과거 회차 게이트로 지금 회차의 B4 통과를 받았다",
          any("게이트" in e for e in i13(_fresh_case(epoch=1, after_epoch=1, gate_epoch=0))))
    check("fresh: 게이트 기록에 안 묶이고 사유도 없는 초록으로 B4 통과를 받았다",
          any("게이트" in e for e in i13(_fresh_case(bound=False))))
    c = _fresh_case(bound=False)
    for e in c["evidence"]:
        if e["kind"] == "gate":
            e["unbound_why"] = "rcm 서버가 죽어 러너에서 직접 돌렸다"
    check("fresh: 사유가 남은 묶이지 않은 초록을 거부했다: " + "; ".join(i13(c)), not i13(c))
    check("fresh: 시나리오 입력 고정 기록 없이 B4 통과를 받았다",
          any("input_digest" in e for e in i13(_fresh_case(digest=False))))
    c = _fresh_case()
    c["evidence"][0]["epoch"] = 3
    check("fresh: 지금 회차보다 큰 회차의 증거를 받았다", any("수정 회차" in e for e in i13(c)))
    shared = _fresh_case(cid="fr-2")
    check("fresh: 한 빌드로 두 케이스를 검증하며 수정 후 캡처를 나눠 쓴 정상 경로를 거부했다: "
          + "; ".join(i13(_fresh_case(), shared)), not i13(_fresh_case(), shared))
    check("fresh: 옛 모양 케이스(_ok_case)에 새 요건을 소급했다: " + "; ".join(i13(_ok_case())), not i13(_ok_case()))
    b5 = _fresh_case(epoch=1, after_epoch=1, gate_epoch=1)
    b5["phases"]["B5"] = {"state": "pass", "at": "2026-10-17T10:00:00+0900", "note": ""}
    b5["verify"] = {"rounds": 2, "clean_streak": 2, "open_medium": 0, "open_low": 0, "deferred": [],
                    "history": [dict(_hist(1), epoch=0), dict(_hist(2, mode="code_capture"), epoch=0)]}
    for e in b5["evidence"]:
        if e["kind"] == "verifier":
            e["epoch"] = 0
    b5["b5_seal"] = {"tree_digest": "t" * 16, "head": "h" * 40, "base_sha": "s" * 40, "base_ref": "origin/dev",
                     "patch_id": _SELFTEST_PATCH, "patch_algo": PATCH_ALGO, "at": "x"}
    check("fresh: 고치기 전 회차의 라운드로 B5 통과를 받았다(B4 를 손으로 되돌려 고친 뒤)",
          any("마지막 라운드 2" in e for e in i13(b5)))
    hist_only = copy.deepcopy(b5)
    for e in hist_only["evidence"]:
        if e["kind"] == "verifier":
            e["epoch"] = 1
    check("fresh: 표는 지금 회차인데 라운드 이력이 지난 회차를 검증한 B5 통과를 받았다",
          any("수정 회차 0 를 검증했다" in e for e in i13(hist_only)))
    votes_only = copy.deepcopy(b5)
    for h in votes_only["verify"]["history"]:
        h["epoch"] = 1
    check("fresh: 라운드 이력은 지금 회차인데 표가 지난 회차인 B5 통과를 받았다",
          any("의 표" in e for e in i13(votes_only)))
    ok5 = copy.deepcopy(b5)
    for h in ok5["verify"]["history"]:
        h["epoch"] = 1
    for e in ok5["evidence"]:
        if e["kind"] == "verifier":
            e["epoch"] = 1
    check("fresh: 지금 회차 라운드의 B5 통과를 거부했다: " + "; ".join(i13(ok5)), not i13(ok5))
    hc = copy.deepcopy(b5)
    hc["verify_override"] = {"kind": HUMAN_CLOSE, "who": "가", "why": "R3 HIGH 1 고침 · 상한에서 사람 판단 종료",
                             "at": "2026-10-17T10:00:00+0900", "rounds_done": 2, "rounds_b5": 3,
                             "round_facts": [{"round": 1}, {"round": 2}]}
    check("fresh: 사람 판단 종료가 대신한 «고친 뒤 재검증» 을 막았다(승인 정책을 바꾼다): "
          + "; ".join(e for e in i13(hc) if "라운드" in e), not any("마지막 라운드" in e for e in i13(hc)))
    ns = copy.deepcopy(ok5)
    ns.pop("b5_seal")
    check("fresh: 봉인 없는 B5 통과를 받았다", any("b5_seal" in e for e in i13(ns)))
    rs = copy.deepcopy(ok5)
    rs["reseals"] = [{"patch_id": "q" * 40}]
    check("fresh: 수정 내용이 다른 재봉인 기록을 받았다", any("재봉인" in e for e in i13(rs)))

    # D1 — 표지 케이스의 수정 후 캡처·검증자 표는 등록 순간의 수정 내용 지문을 갖는다. B5 통과는 B5 봉인과
    #   같은 지문의 지금 회차 수정 후 캡처와 마지막 라운드 표를 요구한다(같은 묶음의 다른 케이스 재수정으로 코드가 바뀐 경우).
    def _set_fix(c, kind, patch_id, rnd=None, key="fix"):
        for x in c["evidence"]:
            if x["kind"] == kind and (rnd is None or x.get("round") == rnd):
                if patch_id is None:
                    x.pop(key, None)
                else:
                    x[key] = _selftest_fix(patch_id)
        return c

    for kind in ("after_capture", "verifier"):
        check(f"fresh: 수정 내용 지문(fix)이 없는 표지 케이스 {kind} 증거를 받았다",
              any("수정 내용 지문" in x for x in i13(_set_fix(_fresh_case(), kind, None))))
        check(f"fresh: 모양이 틀린 수정 내용 지문(64자 16진이 아니다)의 {kind} 증거를 받았다",
              any("수정 내용 지문" in x for x in i13(_set_fix(_fresh_case(), kind, "z" * 64))))
    other_fix = "e" * 64
    d1c = _set_fix(copy.deepcopy(ok5), "after_capture", other_fix)
    check("fresh: B5 봉인과 다른 수정 내용의 수정 후 캡처만으로 B5 통과를 받았다(같은 묶음의 다른 케이스 재수정)",
          any("수정 후 캡처" in x and "B5 봉인" in x for x in i13(d1c)))
    d1v = _set_fix(copy.deepcopy(ok5), "verifier", other_fix, rnd=2)
    check("fresh: B5 봉인과 다른 수정 내용을 검증한 마지막 라운드 표로 B5 통과를 받았다",
          any("마지막 라운드 2" in x and "B5 봉인" in x for x in i13(d1v)))
    d1o = copy.deepcopy(ok5)
    d1o["evidence"] += [{"kind": "verifier", "at": "x", "note": "", "round": 1, "verifier_id": f"v{i}", "core": "yes",
                         "epoch": 0, "fix": _selftest_fix(other_fix)} for i in (1, 2, 3)]
    check("fresh: 앞 라운드(고치기 전) 표의 옛 지문을 B5 통과에서 막았다 — 마지막 라운드만 본다: "
          + "; ".join(i13(d1o)), not i13(d1o))
    d1h = copy.deepcopy(d1v)
    d1h["verify_override"] = copy.deepcopy(hc["verify_override"])
    check("fresh: 사람 판단 종료가 대신한 마지막 라운드 표의 지문 대조를 막았다(승인 정책을 바꾼다): "
          + "; ".join(i13(d1h)), not any("B5 봉인" in x for x in i13(d1h)))
    check("fresh: 사람 판단 종료가 수정 후 캡처의 지문 대조까지 면제했다",
          any("수정 후 캡처" in x and "B5 봉인" in x
              for x in i13(_set_fix(copy.deepcopy(d1h), "after_capture", other_fix))))
    d1s = _set_fix(copy.deepcopy(d1c), "after_capture", _SELFTEST_PATCH, key="superseded_fix")
    for x in d1s["evidence"]:
        if x["kind"] == "after_capture":
            x.update(superseded_at="x", superseded_sha256="C2", superseded_why="같은 자리를 고친 코드로 다시 찍었다",
                     superseded_epoch=1)
    check("fresh: 교체로 다시 찍은 수정 후 캡처(교체한 때의 지문이 봉인과 같다)를 거부했다: " + "; ".join(i13(d1s)),
          not i13(d1s))
    d1r = _set_fix(copy.deepcopy(d1s), "after_capture", other_fix, key="superseded_fix")
    check("fresh: 교체한 때의 지문이 봉인과 다른데 처음 지문만 보고 받았다",
          any("수정 후 캡처" in x and "B5 봉인" in x for x in i13(d1r)))

    # ── 회차가 오르는 자리(순수 전이) ────────────────────────────────────────────────────────
    c = _fresh_case()
    c["verify"] = {"rounds": 0, "clean_streak": 0, "open_medium": 0, "open_low": 0, "deferred": [], "history": []}
    apply_verify_round(c, 1, 1, mode="device", verifiers=3, found_by={"verifier": 1})
    check("fresh: HIGH 라운드가 수정 회차를 안 올렸거나 이력에 검증한 회차를 안 남겼다",
          fix_epoch(c) == 1 and c["verify"]["history"][-1].get("epoch") == 0 and phase(c, "B4") == "wip")
    c = _fresh_case()
    _invalidate_after(c, "B3")
    check("fresh: B3 되돌림으로 B4 가 내려갔는데 회차가 안 올랐다", fix_epoch(c) == 1)
    o = _ok_case()
    apply_verify_round(o, o["verify"]["rounds"] + 1, 1)
    check("fresh: 표지 없는 옛 케이스에 회차 칸을 만들었다", "fix_epoch" not in o)

    # ── 모형 레포에서 CLI 그대로 — qa-batch 한 회차의 정상 경로와 그 사이의 거부 ───────────────────
    src = os.path.abspath(target or __file__)
    stage_sh = os.path.join(ROOT, ".claude", "skills", "qa-batch", "scripts", "verify_stage.sh")
    sb = tempfile.mkdtemp(prefix="qa_case_fresh_")
    try:
        repo = os.path.join(sb, "repo")
        os.makedirs(repo)

        def g(*args):
            return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)

        def w(rel, body, mode="w"):
            p = os.path.join(repo, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, mode) as fh:
                fh.write(body)
            return rel

        g("init", "-q", "-b", "dev")
        g("config", "user.email", "t@t")
        g("config", "user.name", "t")
        w(".gitignore", "build/\ndocs/designs/\n")
        fix_lines = [f"// 줄 {i}\n" for i in range(1, 13)]
        fix_lines[5] = 'const label = "고치기 전";\n'          # 6번째 줄이 수정 자리
        w("lib/fix.dart", "".join(fix_lines))
        w("lib/other.dart", "// 다른 기능\n")
        w("assets/x.bin", b"\x00\x01bin-v0", "wb")
        mod_rel = os.path.join(".claude", "skills", "qa-defect-loop", "scripts", "qa_case.py")
        os.makedirs(os.path.dirname(os.path.join(repo, mod_rel)))
        shutil.copyfile(src, os.path.join(repo, mod_rel))
        # 진짜 보고서 검증기 사본 — 표지 케이스가 B6 증거 게이트를 실제로 넘는지 본다(가짜 영수증은 필수 검사 누락을 가린다).
        vr_rel = os.path.join(".claude", "skills", "qa-defect-report", "scripts", "validate_report_evidence.py")
        vr_src = os.path.join(ROOT, vr_rel)
        if os.path.isfile(vr_src):
            os.makedirs(os.path.dirname(os.path.join(repo, vr_rel)))
            shutil.copyfile(vr_src, os.path.join(repo, vr_rel))
        # 기대 동작 대조기 사본 — 표지 케이스의 B4 통과가 실제 대조기를 부르는지 본다(AC_TRACE 주석).
        at_rel = os.path.join("scripts", "ac_trace.py")
        at_src = os.path.join(ROOT, at_rel)
        if os.path.isfile(at_src):
            os.makedirs(os.path.dirname(os.path.join(repo, at_rel)), exist_ok=True)
            shutil.copyfile(at_src, os.path.join(repo, at_rel))
        # 화면 무관 경로 판정 사본: B5 봉인 뒤 시험만 바뀐 재봉인을 이어받는지 본다(B5_CARRY_WHERE 주석).
        rp_rel = os.path.join("scripts", "render_paths.py")
        if os.path.isfile(os.path.join(ROOT, rp_rel)):
            os.makedirs(os.path.dirname(os.path.join(repo, rp_rel)), exist_ok=True)
            shutil.copyfile(os.path.join(ROOT, rp_rel), os.path.join(repo, rp_rel))
        g("add", "-A")
        g("commit", "-qm", "base")
        g("update-ref", "refs/remotes/origin/dev", "HEAD")
        g("checkout", "-q", "-b", "fix/qa-fresh")
        fix_lines[5] = 'const label = "고친 뒤";\n'
        w("lib/fix.dart", "".join(fix_lines))
        w("test/fix_test.dart", "@Tags(['regression'])\nvoid main() {}\n")
        g("add", "-A")
        g("commit", "-qm", "fix")
        spec = importlib.util.spec_from_file_location("qa_case_fresh_sbx", os.path.join(repo, mod_rel))
        sbx = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sbx)
        drift = getattr(sbx, "seal_drift_warning", lambda c: None)      # 고치기 전 판에는 없다(그 판도 끝까지 돌게)
        led = os.path.join(repo, "docs", "project-guide", "qa-cases", "cases.json")
        gitdir = g("rev-parse", "--absolute-git-dir").stdout.strip()

        def run(*argv):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                try:
                    sbx.main(["--file", led, *argv])
                    rc = 0
                except SystemExit as ex:
                    rc = ex.code if isinstance(ex.code, int) else 1
                except Exception as ex:
                    return -1, f"CRASH {ex!r}"
            return rc, buf.getvalue()

        def st():
            try:
                return json.load(open(led, encoding="utf-8"))
            except (OSError, ValueError):
                return {"cases": []}

        def case(cid):
            return next((x for x in st()["cases"] if x["id"] == cid), {})

        def head():
            return g("rev-parse", "HEAD").stdout.strip()

        def record(name="qa-batch-gate-job", job="901", sha=None, scope="full"):
            for n in GATE_RECORDS:
                with contextlib.suppress(OSError):
                    os.remove(os.path.join(gitdir, n))
            if name:
                with open(os.path.join(gitdir, name), "w") as fh:
                    fh.write(f"{job} fix/qa-fresh {sha or head()}" + (f" {scope}" if scope else "") + "\n")

        def png(rel, tag):
            return w(rel, b"\x89PNG\r\n\x1a\n" + tag.encode() * 900, "wb")

        def gate_log(rel="build/gate.log", sha=None, job="901", state="succeeded", line_sha=None, with_json=True):
            """remote_ci.sh(rcm run) 출력 꼴의 게이트 로그 — 결과 JSON 한 줄과 통과 줄."""
            sha = sha or head()
            body = f"#{job} {state} · ALL GREEN\n"
            if with_json:
                body += json.dumps({"id": int(job), "state": state, "exit_code": 0, "failed_step": None,
                                    "source": {"mode": "git_ref", "ref": "fix/qa-fresh", "sha": sha},
                                    "job_id": int(job)}) + "\n"
            body += f"━━━ [remote_ci] ✅ 게이트 통과 (원격 빌드 서버 · fix/qa-fresh @ {(line_sha or sha)[:8]} · scope=full)\n"
            return w(rel, body)

        def summary(status="green", sha=None, job="901", log_rel="build/gate.log", **kw):
            d = {"schema_version": 1, "kind": "qa", "status": status, "failure_type": None if status == "green" else "x",
                 "source_sha": sha or head(), "head_at_start": head(), "head_at_end": head(),
                 "job_id": int(job) if job else None, "scope": "full", "branch": "fix/qa-fresh",
                 "raw_log_path": os.path.join(repo, log_rel), "log_sha256": sha256(os.path.join(repo, log_rel))}
            d.update(kw)
            w("build/gate-summary.json", json.dumps(d))

        def gate_ok(job="901"):
            """정상 게이트 한 번 — gate_batch.py run 이 남기는 셋(로그 · qa-batch-gate-job · 초록 요약)을 지금 HEAD 로."""
            gate_log(job=job)
            record(job=job)
            summary(job=job)

        def seed(cid, branch="fix/qa-fresh", rule=False, ac=False, card="# 진단 카드\n"):
            rc, out = run("new", cid, "--title", "t", "--feature", "f", *(["--branch", branch] if branch else []),
                          "--raw", "신고 원문 그대로 적는다")
            s = st()
            c = next((x for x in s["cases"] if x["id"] == cid), None)
            if c is None:
                return f"new 실패: {out.strip()[-120:]}"
            if not ac:
                # 기대 동작 대조 표지(AC_TRACE 주석)는 ac=True 인 케이스만 남긴다 — 나머지 흐름은 그 표지 전 규칙을 본다.
                c.pop("ac_trace", None)
            if not rule:
                # 이 절의 흐름은 검증 정책 표지 전 규칙(표지 도입 전의 새 케이스)을 시험한다 — 표지를 떼어 그 규칙을
                #   그대로 태운다. 표지 케이스의 흐름(마무리 정리 봉인)은 rule=True 로 따로 본다.
                c.pop("verify_rule", None)
            for p in ("B1", "B2", "B3"):
                c["phases"][p] = {"state": "pass", "at": "2026-10-17T09:00:00+0900", "note": ""}
            c["expected"] = {"source": "figma", "ref": "123:456", "text": "검정 테두리"}
            c["repro"] = {"confirmed": True, "attempts": 2, "successes": 2, "recipe": "탭", "flaky": False}
            c["sim"] = {"udid": "UDID-1", "device": "iPhone 16 Pro"}
            c["cause_layer"] = "ui"
            hd = f"docs/designs/handoff/qa-cases/{cid}"
            for rel, kind in ((png(f"{hd}/01_now.png", cid + "now"), "capture"),
                              (png(f"{hd}/02_ok.png", cid + "ok"), "control_capture")):
                c["evidence"].append({"kind": kind, "at": "x", "note": "", "path": rel,
                                      "sha256": sha256(os.path.join(repo, rel)), "epoch": 0})
            ann = png(f"{hd}/01_now_annot.png", cid + "annot")
            plan = w(f"docs/project-guide/qa-cases/{cid}/case.md", card)
            c["evidence"] += [
                {"kind": "annotated", "at": "x", "note": "", "path": ann, "sha256": sha256(os.path.join(repo, ann)),
                 "src": f"{hd}/01_now.png", "epoch": 0},
                {"kind": "repro_run", "at": "x", "note": "", "result": "success", "epoch": 0},
                {"kind": "repro_run", "at": "x", "note": "", "result": "success", "epoch": 0},
                {"kind": "cause", "at": "x", "note": "lib/fix.dart:1 고정 색", "epoch": 0},
                {"kind": "plan", "at": "x", "note": "", "path": plan, "sha256": sha256(os.path.join(repo, plan)),
                 "epoch": 0}]
            with open(led, "w", encoding="utf-8") as fh:
                json.dump(s, fh, ensure_ascii=False, indent=2)
            return None

        def scenario_files(cid, base, *, digest_ok=True, mark_ok=True, cid_in=None, mark_recomputed=False):
            obj = {"schema_version": 1, "case_id": cid_in or cid, "base_sha": base, "files": [], "built_at": "x"}
            obj["input_digest"] = scenario_input_digest(obj) if digest_ok else "0" * 64
            inp = os.path.join(sb, "round", "scenario-input", cid, "input.json")
            os.makedirs(os.path.dirname(inp), exist_ok=True)
            with open(inp, "w", encoding="utf-8") as fh:
                json.dump(obj, fh, ensure_ascii=False)
            mark = (scenario_input_digest(obj) if mark_recomputed else obj["input_digest"]) if mark_ok else "1" * 64
            rel = w(f"docs/project-guide/qa-cases/{cid}/scenarios.md",
                    f"<!-- scenario-input sha256={mark} base={base} -->\n| # | 축 | 시나리오 | 기대 |\n|---|---|---|---|\n"
                    "| 1 | 핵심 | 펼친다 | 검정 |\n| 2 | 비회귀 | 닫는다 | 그대로 |\n")
            return rel, inp

        def stage4(cid, after_rel, test_rel="test/fix_test.dart"):
            """3단계 끝(시나리오·테스트·수정 후 캡처) → 4단계(게이트 기록 → set-gate → B4 pass)."""
            base = g("merge-base", "HEAD", "origin/dev").stdout.strip()
            rel, inp = scenario_files(cid, base)
            out = [run("set-scenarios", cid, "--path", rel, "--count", "2", "--input", inp),
                   run("add-evidence", cid, "--kind", "test", "--path", test_rel, "--note", "RED→GREEN"),
                   run("add-evidence", cid, "--kind", "after_capture", "--path", after_rel, "--note", "수정 후")]
            gate_ok()
            out.append(run("set-gate", cid, "GREEN", "--log", "build/gate.log"))
            out.append(run("set-phase", cid, "B4", "pass"))
            return out

        def votes(cid, rnd, *extra):
            return [run("add-evidence", cid, "--kind", "verifier", "--round", str(rnd), "--verifier-id", v,
                        "--core", "yes", "--note", "핵심 현상 소멸 확인", *extra) for v in ("v1", "v2", "v3")]

        problem = seed("fr-1")
        check("fresh: 모형 케이스를 세우지 못했다: " + str(problem), problem is None)
        c1 = case("fr-1")
        check("fresh: new 가 표지(evidence_rev·fix_epoch)를 안 붙였다",
              c1.get("evidence_rev") == EVIDENCE_REV and c1.get("fix_epoch") == 0)

        # 시나리오 입력 결합 — 표지 케이스는 --input 필수, 내용·표지·케이스가 맞아야 한다.
        base = g("merge-base", "HEAD", "origin/dev").stdout.strip()
        rel, inp = scenario_files("fr-1", base)
        rc, out = run("set-scenarios", "fr-1", "--path", rel, "--count", "2")
        check(f"fresh: 표지 케이스의 --input 없는 set-scenarios 를 받았다(rc={rc})", rc != 0 and "scenario_input.py" in out)
        for kw, label in (({"digest_ok": False}, "내용과 다른 input_digest"), ({"mark_ok": False}, "첫 줄 표지 불일치"),
                          ({"cid_in": "fr-other"}, "다른 케이스의 입력"),
                          ({"digest_ok": False, "mark_recomputed": True},
                           "표지는 맞는데 input.json 의 input_digest 칸이 내용과 다른 입력")):
            rel_x, inp_x = scenario_files("fr-1", base, **kw)
            rc, out = run("set-scenarios", "fr-1", "--path", rel_x, "--count", "2", "--input", inp_x)
            check(f"fresh: set-scenarios 가 {label} 를 받았다(rc={rc}): {out.strip()[-100:]}", rc != 0)

        png("docs/designs/handoff/qa-cases/fr-1/11_after.png", "after-1")
        outs = stage4("fr-1", "docs/designs/handoff/qa-cases/fr-1/11_after.png")
        labels = ("set-scenarios --input", "add-evidence test", "add-evidence after_capture", "set-gate GREEN", "B4 pass")
        for (rc, out), label in zip(outs, labels):
            check(f"fresh: 정상 경로의 {label} 가 거부됐다(rc={rc}): {out.strip()[-160:]}", rc == 0)
        c1 = case("fr-1")
        sc = c1.get("scenarios") or {}
        check("fresh: set-scenarios 가 입력 결합(input_digest·input_path·base_sha)을 안 남겼다",
              len(str(sc.get("input_digest") or "")) == 64 and sc.get("base_sha") == base and sc.get("input_path"))
        aft = next((e for e in c1.get("evidence", []) if e.get("kind") == "after_capture"), {})
        check("fresh: 수정 후 캡처에 출처 칸(epoch·captured_at·head_sha)이 없다: " + json.dumps(aft, ensure_ascii=False)[:160],
              aft.get("epoch") == 0 and str(aft.get("captured_at", "")).endswith("Z") and aft.get("head_sha") == head())
        gt = next((e for e in c1.get("evidence", []) if e.get("kind") == "gate"), {})
        check("fresh: 게이트 증거가 기록에 안 묶였다: " + json.dumps(gt.get("bind"), ensure_ascii=False)[:160],
              (gt.get("bind") or {}).get("gate", {}).get("job") == "901" and gt.get("gate_bound") is True)

        # 게이트 결합의 거부 — 사례마다 로그를 따로 두어 한 이유로만 거부되게 한다.
        smy = os.path.join(repo, "build", "gate-summary.json")

        def no_summary():
            with contextlib.suppress(OSError):
                os.remove(smy)

        w("build/gate-noscope.log", "━━━ [remote_ci] ✅ 게이트 통과\n::rcm::summary::ALL GREEN\n")
        for prep, log, label, needle in (
                (lambda: (record(None), no_summary()), "build/gate.log", "기록·요약 없는 초록", "gate_batch.py run"),
                (lambda: (record("rcm-last-job", scope=""), no_summary()), "build/gate-noscope.log",
                 "범위 모르는 rcm-last-job", "full"),
                (lambda: (gate_ok(), record(sha="0" * 40)), "build/gate.log", "다른 커밋의 기록", "HEAD")):
            prep()
            rc, out = run("set-gate", "fr-1", "GREEN", "--log", log)
            check(f"fresh: 표지 케이스가 {label} 를 받았다(rc={rc}): {out.strip()[-120:]}", rc != 0 and needle in out)

        # 같은 HEAD 의 빨간 full 게이트 기록 위에 다른 커밋의 옛 초록 로그를 건다. 요약이 정본이라 거부한다.
        old_sha = "1" * 40
        gate_log("build/gate-old.log", sha=old_sha, job="880")
        gate_log("build/gate.log", job="902", state="failed")
        record(job="902")
        summary(status="red", job="902")
        rc, out = run("set-gate", "fr-1", "GREEN", "--log", "build/gate-old.log")
        check(f"fresh: 빨간 게이트 요약 위에 옛 초록 로그를 받았다(rc={rc}): {out.strip()[-140:]}",
              rc != 0 and "초록이 아니다" in out)
        no_summary()
        rc, out = run("set-gate", "fr-1", "GREEN", "--log", "build/gate-old.log", "--unbound-why",
                      "요약을 지우고 사유로 밀어붙여 본다")
        check(f"fresh: 요약을 지운 뒤 다른 커밋의 결과 JSON 이 든 로그를 받았다(rc={rc}): {out.strip()[-140:]}",
              rc != 0 and "결과 JSON" in out)
        # qa-batch-gate-job 은 있는데 요약이 없다 — gate_batch.py run 이 남긴다(사유를 남기면 받는다).
        gate_ok()
        no_summary()
        rc, out = run("set-gate", "fr-1", "GREEN", "--log", "build/gate.log")
        check(f"fresh: qa-batch-gate-job 만 있고 요약이 없는데 받았다(rc={rc}): {out.strip()[-120:]}",
              rc != 0 and "gate-summary.json" in out and "gate_batch.py run" in out)
        # 요약은 초록인데 잡 번호가 다르다 · 요약이 말하는 로그가 아니다.
        gate_ok()
        summary(job="999")
        rc, out = run("set-gate", "fr-1", "GREEN", "--log", "build/gate.log")
        check(f"fresh: 요약의 잡 번호가 기록과 다른데 받았다(rc={rc}): {out.strip()[-120:]}", rc != 0 and "잡" in out)
        gate_ok()
        w("build/gate-other.log", open(os.path.join(repo, "build/gate.log"), encoding="utf-8").read() + "다른 실행의 꼬리\n")
        rc, out = run("set-gate", "fr-1", "GREEN", "--log", "build/gate-other.log")
        check(f"fresh: 요약이 말하는 로그가 아닌 로그를 받았다(rc={rc}): {out.strip()[-120:]}", rc != 0 and "로그" in out)
        # 요약의 상태만 어긋난다(로그·sha·잡은 다 맞다) — 상태 대조가 꺼져 있으면 여기서만 드러난다.
        for s_status, s_ftype in (("stale", "head_moved"), ("unknown", "running"), ("green", "running")):
            gate_ok()
            summary(status=s_status, failure_type=s_ftype)
            rc, out = run("set-gate", "fr-1", "GREEN", "--log", "build/gate.log")
            check(f"fresh: 로그·sha·잡은 맞고 상태만 {s_status}·{s_ftype} 인 요약을 받았다(rc={rc}): {out.strip()[-120:]}",
                  rc != 0 and "초록이 아니다" in out)
        # 요약이 stale(큐에서 기다리는 사이 브랜치 끝이 움직였다) — 세 칸 기록과 통과 줄은 로컬 sha 라도 거부한다.
        e_sha = "e" * 40
        record("rcm-last-job", job="903", scope="")
        gate_log("build/gate-stale.log", sha=e_sha, job="903", line_sha=head())
        summary(status="stale", sha=e_sha, job="903", log_rel="build/gate-stale.log")
        rc, out = run("set-gate", "fr-1", "GREEN", "--log", "build/gate-stale.log")
        check(f"fresh: stale 요약인데 세 칸 기록·통과 줄로 받았다(rc={rc}): {out.strip()[-120:]}",
              rc != 0 and "초록이 아니다" in out)

        gate_ok()
        w("lib/other.dart", "// 커밋하지 않은 변경\n")
        rc, out = run("set-gate", "fr-1", "GREEN", "--log", "build/gate.log")
        check(f"fresh: 커밋하지 않은 추적 파일 변경이 있는데 봉인했다(rc={rc})", rc != 0 and "커밋하지 않은 변경" in out)
        g("checkout", "--", "lib/other.dart")
        for status, sha, want in (("red", head(), False), ("green", "0" * 40, False), ("green", head(), True)):
            gate_ok()
            summary(status=status, sha=sha)
            rc, out = run("set-gate", "fr-1", "GREEN", "--log", "build/gate.log", "--summary", "build/gate-summary.json")
            check(f"fresh: --summary(status={status}) 판정이 틀렸다(rc={rc}): {out.strip()[-120:]}", (rc == 0) is want)
        rc, out = run("set-gate", "fr-1", "GREEN", "--log", "build/gate.log", "--unbound-why", "그냥 사유를 적었다")
        check("fresh: 결합이 되는데 --unbound-why 를 받았다", rc != 0)
        # 단건 루프(qa-defect-fix §3) — remote_ci.sh 가 세 칸 rcm-last-job 을 남기고 로그에 통과 줄을 찍는다(요약 없음).
        no_summary()
        record("rcm-last-job", job="777", scope="")
        gate_log("build/gate-single.log", job="777", with_json=False)
        rc, out = run("set-gate", "fr-1", "GREEN", "--log", "build/gate-single.log")
        lastg = [e for e in case("fr-1").get("evidence", []) if e.get("kind") == "gate"][-1:]
        check(f"fresh: remote_ci.sh 단건 경로(세 칸 기록 + 같은 sha 의 full 통과 줄)를 거부했다(rc={rc}): {out.strip()[-140:]}",
              rc == 0 and lastg and (lastg[0].get("bind") or {}).get("gate", {}).get("source") == "rcm-last-job+log")
        gate_log("build/gate-single.log", job="777")
        rc, out = run("set-gate", "fr-1", "GREEN", "--log", "build/gate-single.log")
        check(f"fresh: 단건 경로에서 결과 JSON 의 sha 가 HEAD 인 로그를 거부했다(rc={rc}): {out.strip()[-120:]}", rc == 0)
        gate_log("build/gate-single.log", sha=e_sha, job="777", line_sha=head())
        rc, out = run("set-gate", "fr-1", "GREEN", "--log", "build/gate-single.log")
        check(f"fresh: 단건 경로에서 결과 JSON 의 source.sha 가 HEAD 가 아닌데 받았다(rc={rc}): {out.strip()[-120:]}",
              rc != 0 and "결과 JSON" in out)
        w("build/gate-single.log", "━━━ [remote_ci] ✅ 게이트 통과 (원격 빌드 서버 · fix/qa-fresh @ 0000aaaa · scope=full)\n")
        rc, out = run("set-gate", "fr-1", "GREEN", "--log", "build/gate-single.log")
        check(f"fresh: 통과 줄의 sha 가 HEAD 가 아닌데 세 칸 기록을 결합으로 쳤다(rc={rc})", rc != 0)
        w("build/gate-single.log", "━━━ [remote_ci] ✅ test 통과 — 게이트 아님 (원격 빌드 서버 · 작업 트리 fix/qa-fresh @ "
          f"{head()[:8]} · scope=test)\n━━━ ✅ ALL GREEN\n")
        rc, out = run("set-gate", "fr-1", "GREEN", "--log", "build/gate-single.log")
        check(f"fresh: scope=test 로그로 세 칸 기록을 결합으로 쳤다(rc={rc})", rc != 0)
        gate_ok()

        # «전» 증거는 B4 뒤에 새로 못 건다 — 사유를 남기면 받는다.
        late = png("docs/designs/handoff/qa-cases/fr-1/03_late.png", "late")
        rc, out = run("add-evidence", "fr-1", "--kind", "capture", "--path", late)
        check(f"fresh: B4 통과 뒤 «전» 증거를 사유 없이 받았다(rc={rc})", rc != 0 and "--late-before-why" in out)
        rc, out = run("add-evidence", "fr-1", "--kind", "capture", "--path", late,
                      "--late-before-why", "base 커밋을 따로 빌드해 같은 조작으로 다시 찍었다")
        check(f"fresh: 사유를 남긴 늦은 «전» 증거를 거부했다(rc={rc}): {out.strip()[-120:]}",
              rc == 0 and (case("fr-1")["evidence"][-1].get("late_before_why") or "").startswith("base 커밋"))

        # 4.5 통합 무대 — verify_stage.sh 가 매니페스트를 남기고, --stage 가 그 값을 증거에 복사한다.
        env = dict(os.environ, QA_BATCH_ROOT=repo, QA_BATCH_REGISTRY_DIR=os.path.join(sb, "registry"),
                   QA_BATCH_SESSION="selftest")
        sp = subprocess.run(["bash", stage_sh, "create", "--branches", "fix/qa-fresh", "--base", "origin/dev",
                             "--name", "qa-batch/verify-fresh"], capture_output=True, text=True, env=env, timeout=120)
        stage = sp.stdout.strip()
        check(f"fresh: verify_stage.sh create 가 실패했거나 stdout 이 경로 한 줄이 아니다(rc={sp.returncode}): "
              f"{(sp.stdout + sp.stderr).strip()[-160:]}",
              sp.returncode == 0 and len(sp.stdout.splitlines()) == 1 and os.path.isdir(stage))
        mgd = subprocess.run(["git", "-C", stage or sb, "rev-parse", "--absolute-git-dir"],
                             capture_output=True, text=True).stdout.strip()
        try:
            man = json.load(open(os.path.join(mgd, STAGE_MANIFEST), encoding="utf-8"))
        except (OSError, ValueError):
            man = {}
        check("fresh: 무대 매니페스트가 브랜치 끝·base·무대 HEAD 를 안 적었다: " + json.dumps(man, ensure_ascii=False)[:200],
              man.get("schema_version") == 1 and (man.get("branch_tips") or {}).get("fix/qa-fresh") == head()
              and man.get("base_sha") == g("rev-parse", "origin/dev").stdout.strip()
              and man.get("stage_head") == subprocess.run(["git", "-C", stage or sb, "rev-parse", "HEAD"],
                                                          capture_output=True, text=True).stdout.strip()
              and man.get("stage_id") == "qa-batch/verify-fresh")
        for rnd, mode in ((1, "device"), (2, "code_capture")):
            vs = votes("fr-1", rnd, *(["--stage", stage] if rnd == 1 else []))
            check(f"fresh: 라운드 {rnd} 표를 못 걸었다: " + "; ".join(o.strip()[-80:] for r, o in vs if r != 0),
                  all(r == 0 for r, _ in vs))
            if rnd == 1:
                check("fresh: 무대가 지금 HEAD 로 구워졌는데 «그 뒤 커밋이 무대에 없다» 경고가 나왔다",
                      not any("무대에 없다" in o for _, o in vs))
            rc, out = run("set-verify", "fr-1", "--round", str(rnd), "--mode", mode, "--high", "0")
            check(f"fresh: 정상 B5 라운드 {rnd} 가 거부됐다(rc={rc}): {out.strip()[-140:]}", rc == 0)
        v1 = next((e for e in case("fr-1").get("evidence", []) if e.get("kind") == "verifier"), {})
        check("fresh: --stage 가 무대 값을 증거에 복사하지 않았다",
              (v1.get("stage") or {}).get("stage_id") == "qa-batch/verify-fresh"
              and (v1.get("stage") or {}).get("branch_tips", {}).get("fix/qa-fresh") == head()
              and len(str((v1.get("stage") or {}).get("manifest_sha256") or "")) == 64)
        rc, out = run("add-evidence", "fr-1", "--kind", "capture", "--path", late, "--stage", stage,
                      "--late-before-why", "무대 출처를 «전» 증거에 붙여 본다")
        check("fresh: --stage 를 verifier·after_capture 아닌 증거에 받았다", rc != 0)
        rc, out = run("set-phase", "fr-1", "B5", "pass")
        seal = case("fr-1").get("b5_seal") or {}
        check(f"fresh: 정상 B5 통과가 거부됐다(rc={rc}): {out.strip()[-160:]}", rc == 0)
        check("fresh: B5 통과가 봉인(head·base_sha·patch_id·tree_digest)을 안 남겼다: " + json.dumps(seal)[:160],
              seal.get("head") == head() and seal.get("base_sha") == base and len(str(seal.get("patch_id") or "")) == 64
              and seal.get("patch_algo") == PATCH_ALGO and seal.get("tree_digest"))

        # dev 에 무관한 변경(다른 파일 + 수정 줄에서 세 줄 떨어진 줄)이 들어오고 묶음 브랜치가 그걸 머지했다 → 수정 내용 지문이
        #   같아 재봉인을 받는다. 기본 맥락 3줄로 세던 옛 지문은 여기서 거짓으로 거부했다.
        g("checkout", "-q", "dev")
        w("lib/other.dart", "// 다른 기능 — dev 에 먼저 들어간 다른 묶음\n")
        dev_lines = list(fix_lines)
        dev_lines[5] = 'const label = "고치기 전";\n'
        dev_lines[8] = "// 줄 9 — dev 에 먼저 들어간 다른 묶음이 바꿨다\n"   # 수정 줄(6)과 세 줄 차이 · 충돌 없음
        w("lib/fix.dart", "".join(dev_lines))
        g("commit", "-qam", "dev change")
        g("update-ref", "refs/remotes/origin/dev", "HEAD")
        g("checkout", "-q", "fix/qa-fresh")
        g("merge", "-q", "--no-edit", "dev")
        gate_ok()
        rc, out = run("set-gate", "fr-1", "GREEN", "--log", "build/gate.log")
        rs = case("fr-1").get("reseals") or []
        mtxt = open(os.path.join(repo, "lib/fix.dart"), encoding="utf-8").read()
        check("fresh: 시험 전제 — dev 의 옆 줄 변경과 수정이 머지에서 둘 다 살아 있지 않다",
              '"고친 뒤"' in mtxt and "dev 에 먼저 들어간" in mtxt)
        check(f"fresh: dev 가 수정 옆 줄(맥락 안)만 바꾼 머지의 재봉인을 거부했다(rc={rc}): {out.strip()[-160:]}",
              rc == 0 and len(rs) == 1)
        check("fresh: 재봉인 기록이 새 HEAD·같은 수정 내용 지문을 안 남겼다",
              bool(rs) and rs[-1].get("head") == head() and rs[-1].get("patch_id") == seal.get("patch_id"))
        late_after = png("docs/designs/handoff/qa-cases/fr-1/12_after_merged.png", "after-merged")
        rc, out = run("add-evidence", "fr-1", "--kind", "after_capture", "--path", late_after, "--stage", stage)
        check(f"fresh: dev 머지 뒤 옛 무대 출처를 붙였는데 «그 뒤 커밋이 무대에 없다» 경고가 없다(rc={rc}): "
              + out.strip()[-120:], rc == 0 and "그 뒤 커밋은 무대에 없다" in out)
        merged = head()
        # 수정 내용이 바뀌었다(코드 · 이진 자산) → 재봉인 거부.
        ws = open(os.path.join(repo, "lib/fix.dart"), encoding="utf-8").read().replace('"고친 뒤"', '"고친  뒤"')
        for rel, body, label in (("lib/fix.dart", "// 고친 뒤 — 검증 뒤에 또 바꿨다\n", "코드"),
                                 ("lib/fix.dart", ws, "문자열 속 공백만"),
                                 ("assets/x.bin", b"\x00\x01bin-v9", "이진 자산")):
            w(rel, body, "wb" if isinstance(body, bytes) else "w")
            g("commit", "-qam", f"{label} 바꿈")
            gate_ok()
            before = open(led, "rb").read()
            rc, out = run("set-gate", "fr-1", "GREEN", "--log", "build/gate.log")
            check(f"fresh: B5 검증 뒤 {label} 가 바뀐 재봉인을 받았다(rc={rc}): {out.strip()[-160:]}",
                  rc != 0 and "수정 내용이 B5 검증 뒤에 바뀌었다. B4 부터 다시 해야 한다" in out
                  and "set-phase fr-1 B4 wip" in out and open(led, "rb").read() == before)
            check(f"fresh: {label} 를 바꾼 뒤 봉인 대조 경고가 안 나온다", bool(drift(case("fr-1"))))
            g("reset", "-q", "--hard", merged)
        # B5 이어받기(B5_CARRY_WHERE 주석): 봉인 뒤 시험 파일만 바뀌면 재봉인하며 판정을 이어받고, 화면 파일이 섞이면
        #   지금처럼 «B4 부터 다시» 로 거부한다. 원장과 브랜치는 시험 뒤 되돌린다(뒤 시험이 원래 봉인을 본다).
        before = open(led, "rb").read()
        w("test/fix_test.dart", "@Tags(['regression'])\nvoid main() {} // 시험 문체만\n")
        g("commit", "-qam", "시험만 바꿈")
        gate_ok()
        rc, out = run("set-gate", "fr-1", "GREEN", "--log", "build/gate.log")
        cr, rsc = case("fr-1").get("b5_carries") or [], case("fr-1").get("reseals") or []
        check(f"fresh: B5 봉인 뒤 시험만 바뀐 재봉인을 이어받지 않았다(rc={rc}): {out.strip()[-160:]}",
              rc == 0 and len(cr) == 1 and cr[0].get("paths") == ["test/fix_test.dart"] and cr[0].get("where") == "set-gate"
              and bool(rsc) and rsc[-1].get("carried") is True and rsc[-1].get("head") == head() and "이어받았다" in out)
        with open(led, "wb") as fh:
            fh.write(before)
        w("lib/fix.dart", "// 화면 코드도 같이 바꿨다\n", "a")
        g("commit", "-qam", "화면도 바꿈")
        gate_ok()
        rc, out = run("set-gate", "fr-1", "GREEN", "--log", "build/gate.log")
        check(f"fresh: B5 봉인 뒤 화면 파일이 섞인 변경에서 판정을 이어받았다(rc={rc}): {out.strip()[-160:]}",
              rc != 0 and "판정을 이어받지 않는다" in out and "lib/fix.dart" in out and open(led, "rb").read() == before)
        g("reset", "-q", "--hard", merged)
        with open(led, "wb") as fh:
            fh.write(before)
        check("fresh: 봉인 그대로인 HEAD 에서 대조 경고가 나온다",
              hasattr(sbx, "seal_drift_warning") and drift(case("fr-1")) is None)

        # B6 — 보고서·영수증 뒤 통과(봉인 그대로라 경고 없음) → 닫기.
        rep_rel = w("docs/designs/handoff/qa-cases/fr-1/REPORT.md",
                    "# fr-1 — 현상\n## 1. 현상\n![지금](01_now.png) ![표시](01_now_annot.png) ![정상](02_ok.png) "
                    "![늦게 찍은 전](03_late.png)\n## 2. 재현\n탭한다\n## 3. 원인\n`lib/fix.dart:6` 의 label 값이 틀렸다\n"
                    "## 4. 수정\nlabel 을 고쳤다\n## 5. 수정 전/후\n![후](11_after.png) ![머지 뒤](12_after_merged.png)\n"
                    "## 6. 검증\n격리 검증자 3명 두 라운드\n")
        run("add-evidence", "fr-1", "--kind", "report", "--path", rep_rel)
        vr = subprocess.run([sys.executable, os.path.join(repo, vr_rel), "--case", "fr-1", "--cases", led],
                            capture_output=True, text=True, timeout=120)
        try:
            receipt = json.load(open(os.path.join(repo, "docs/designs/handoff/qa-cases/fr-1/.report-receipt.json")))
        except (OSError, ValueError):
            receipt = {}
        check(f"fresh: 표지 케이스가 진짜 보고서 증거 게이트를 못 넘는다(rc={vr.returncode}): "
              + " / ".join(l.strip() for l in (vr.stdout + vr.stderr).splitlines() if "✗" in l or "FAIL" in l)[:300],
              vr.returncode == 0 and receipt.get("ok") is True)
        rc, out = run("set-phase", "fr-1", "B6", "pass")
        check(f"fresh: 정상 B6 통과가 거부됐거나 봉인 경고가 나왔다(rc={rc}): {out.strip()[-160:]}",
              rc == 0 and "B5 봉인" not in out)
        run("set-resolution", "fr-1", "fixed")
        rc, out = run("close", "fr-1")
        check(f"fresh: 정상 close 가 거부됐다(rc={rc}): {out.strip()[-120:]}", rc == 0 and case("fr-1").get("status") == "closed")
        rc, out = run("validate")
        check(f"fresh: 한 회차를 다 돈 원장이 validate 를 못 지난다: {out.strip()[-200:]}", rc == 0)

        # reopen — 회차가 오르고, 고친 케이스는 B4 부터 다시(지난 봉인은 이력으로).
        rc, out = run("reopen", "fr-1")
        c1 = case("fr-1")
        check(f"fresh: 표지 케이스 reopen 이 회차를 올리고 B4 부터 다시로 돌리지 않았다(rc={rc}): {out.strip()[-120:]}",
              rc == 0 and c1.get("fix_epoch") == 1 and phase(c1, "B4") == "wip" and phase(c1, "B5") == "unknown"
              and "b5_seal" not in c1 and len(c1.get("b5_seal_history") or []) == 1)

        rc, _ = run("park", "fr-1", "--why", "디자이너 답을 기다린다")
        rc2, out = run("reopen", "fr-1")
        check(f"fresh: park 를 깨우는 reopen 이 회차를 올렸다({rc}/{rc2}): {out.strip()[-100:]}",
              rc == 0 and rc2 == 0 and case("fr-1").get("fix_epoch") == 1 and case("fr-1").get("status") == "active")

        # HIGH 로 되돌린 케이스 — 과거 회차 수정 후 캡처로는 B4 를 못 지나고, 같은 자리를 다시 찍어 교체하면 지난다.
        problem = seed("fr-2")
        png("docs/designs/handoff/qa-cases/fr-2/11_after.png", "after-2-r1")
        outs = stage4("fr-2", "docs/designs/handoff/qa-cases/fr-2/11_after.png")
        check("fresh: 둘째 케이스의 정상 경로가 막혔다: " + "; ".join(o.strip()[-80:] for r, o in outs if r != 0),
              problem is None and all(r == 0 for r, _ in outs))
        votes("fr-2", 1)
        rc, out = run("set-verify", "fr-2", "--round", "1", "--mode", "device", "--high", "1", "--found-by", "verifier=1")
        c2 = case("fr-2")
        check(f"fresh: HIGH 라운드가 회차를 안 올렸다(rc={rc})", rc == 0 and c2.get("fix_epoch") == 1)
        w("lib/fix.dart", "// 고친 뒤 — 라운드 1 HIGH 를 다시 고침\n")
        g("commit", "-qam", "refix")
        gate_ok()
        rc, out = run("set-gate", "fr-2", "GREEN", "--log", "build/gate.log")
        check(f"fresh: 재수정 뒤 게이트를 못 받았다(rc={rc}): {out.strip()[-120:]}", rc == 0)
        rc, out = run("set-phase", "fr-2", "B4", "pass")
        check(f"fresh: 과거 회차 수정 후 캡처로 B4 통과를 받았다(rc={rc}) — 요청서 완료 조건",
              rc != 0 and "수정 후 캡처" in out)
        # 지난 회차 캡처를 «새로» 거는 길도 막는다 — 같은 파일을 그대로 다시 걸면 지금 회차 도장이 찍혀 B4 가 지났다.
        rc, out = run("add-evidence", "fr-2", "--kind", "after_capture",
                      "--path", "docs/designs/handoff/qa-cases/fr-2/11_after.png", "--note", "지난 회차 파일 그대로")
        check(f"fresh: 지난 회차 수정 후 캡처를 그대로 다시 걸었는데 받았다(rc={rc}): {out.strip()[-120:]}",
              rc != 0 and "같은 내용" in out)
        started = _dt.datetime.strptime(case("fr-2")["fix_epoch_log"][-1]["at"], TS_FORMAT).timestamp()
        pre = png("docs/designs/handoff/qa-cases/fr-2/10_before_refix.png", "before-refix")
        os.utime(os.path.join(repo, pre), (started - 120, started - 120))
        rc, out = run("add-evidence", "fr-2", "--kind", "after_capture", "--path", pre, "--note", "회차 시작 전 파일")
        check(f"fresh: 지금 회차가 시작되기 전에 찍힌 파일을 수정 후 캡처로 받았다(rc={rc}): {out.strip()[-120:]}",
              rc != 0 and "이르다" in out)
        rc, out = run("set-phase", "fr-2", "B4", "pass")
        check(f"fresh: 거부된 재등록 뒤에도 B4 가 막혀 있지 않다(rc={rc})", rc != 0)
        png("docs/designs/handoff/qa-cases/fr-2/11_after.png", "after-2-r2")
        rc, out = run("supersede-evidence", "fr-2", "--path", "docs/designs/handoff/qa-cases/fr-2/11_after.png",
                      "--why", "라운드 1 HIGH 재수정 뒤 같은 자리·같은 조작으로 다시 찍었다")
        rc2, out2 = run("set-phase", "fr-2", "B4", "pass")
        check(f"fresh: 같은 자리를 다시 찍어 교체로 적은 뒤의 B4 통과가 거부됐다({rc}/{rc2}): {(out + out2).strip()[-160:]}",
              rc == 0 and rc2 == 0)
        # 사유를 남기면 받는다(탈출구) — 그 사유가 원장에 남는다. 문제가 없는데 사유를 주면 거부한다.
        rc, out = run("add-evidence", "fr-2", "--kind", "after_capture", "--path", pre,
                      "--reuse-why", "같은 빌드가 HIGH 수정 커밋을 이미 담고 있어 그대로 쓴다")
        rec = case("fr-2")["evidence"][-1]
        check(f"fresh: 사유를 남긴 재사용을 거부했거나 사유가 원장에 안 남았다(rc={rc}): {out.strip()[-120:]}",
              rc == 0 and (rec.get("reuse_why") or "").startswith("같은 빌드가") and rec.get("reuse_problems"))
        fresh2 = png("docs/designs/handoff/qa-cases/fr-2/13_after_new.png", "after-2-new")
        rc, out = run("add-evidence", "fr-2", "--kind", "after_capture", "--path", fresh2, "--reuse-why", "필요 없는 사유를 적었다")
        check("fresh: 문제가 없는 새 캡처에 --reuse-why 를 받았다", rc != 0)
        rc, out = run("add-evidence", "fr-2", "--kind", "after_capture", "--path", fresh2)
        check(f"fresh: 지금 회차에 새로 찍은 캡처를 거부했다(rc={rc}): {out.strip()[-120:]}", rc == 0)
        # supersede-evidence 도 같은 규칙 — 앞 회차 캡처와 같은 내용, 회차 시작 전 시각으로 갈아 끼우면 거부한다.
        png(fresh2, "after-2-r1")                        # 회차 0 의 첫 수정 후 캡처와 같은 바이트
        rc, out = run("supersede-evidence", "fr-2", "--path", fresh2, "--why", "같은 자리를 다시 찍었다고 적는다")
        check(f"fresh: 앞 회차 캡처와 같은 내용으로 교체를 받았다(rc={rc}): {out.strip()[-120:]}",
              rc != 0 and "같은 내용" in out)
        png(fresh2, "after-2-older")
        os.utime(os.path.join(repo, fresh2), (started - 60, started - 60))
        rc, out = run("supersede-evidence", "fr-2", "--path", fresh2, "--why", "같은 자리를 다시 찍었다고 적는다")
        check(f"fresh: 회차 시작 전 시각의 파일로 교체를 받았다(rc={rc}): {out.strip()[-120:]}", rc != 0 and "이르다" in out)
        png(fresh2, "after-2-new2")
        rc, out = run("supersede-evidence", "fr-2", "--path", fresh2, "--why", "라운드 1 뒤 같은 자리·같은 조작으로 다시 찍었다")
        check(f"fresh: 지금 회차에 다시 찍은 정상 교체를 거부했다(rc={rc}): {out.strip()[-120:]}", rc == 0)

        # 한 빌드로 여러 케이스 — 셋째 케이스가 첫 케이스의 수정 후 캡처를 그대로 건다(정상 경로).
        problem = seed("fr-3")
        outs = stage4("fr-3", "docs/designs/handoff/qa-cases/fr-1/11_after.png")
        check("fresh: 수정 후 캡처를 다른 케이스와 나눠 쓴 정상 경로가 막혔다: "
              + "; ".join(o.strip()[-100:] for r, o in outs if r != 0),
              problem is None and all(r == 0 for r, _ in outs))
        # 회차가 오르는 다른 자리 — B4 를 pass 에서 내리기 · 게이트 RED.
        run("set-phase", "fr-3", "B4", "wip")
        e1 = case("fr-3").get("fix_epoch")
        run("set-gate", "fr-3", "RED")
        e2 = case("fr-3").get("fix_epoch")
        check(f"fresh: B4 pass→wip 와 set-gate RED 가 회차를 안 올렸다({e1} → {e2})", e1 == 1 and e2 == 2)

        # ── D1 — 같은 묶음(같은 브랜치)의 다른 케이스 재수정으로 코드가 바뀌었다 ─────────────────────────
        #   A(fr-4)·B(fr-5) 둘 다 B4 통과(회차 0) → A 는 B5 라운드 1·2 클린 → B 가 HIGH 로 B 의 회차만 오르고 묶음 브랜치에
        #   재수정 커밋 Y 가 생긴다 → A 의 게이트를 Y 로 다시 낸다(A 에는 b5_seal 이 없어 지문 대조가 없다) → A 의 B5 통과가
        #   Y 를 봉인하면 안 된다. A 의 수정 후 캡처와 표는 Y 이전 코드의 것이다.
        def fixes(cid, kind):
            return [e for e in case(cid).get("evidence", []) if e.get("kind") == kind]

        for cid in ("fr-4", "fr-5"):
            problem = seed(cid)
            png(f"docs/designs/handoff/qa-cases/{cid}/11_after.png", "after-" + cid)
            outs = stage4(cid, f"docs/designs/handoff/qa-cases/{cid}/11_after.png")
            check(f"fresh: D1 전제 — {cid} 의 정상 경로가 막혔다: " + "; ".join(o.strip()[-80:] for r, o in outs if r != 0),
                  problem is None and all(r == 0 for r, _ in outs))
        a4 = fixes("fr-4", "after_capture")[-1:]
        check("fresh: 표지 케이스 수정 후 캡처에 등록 순간의 수정 내용 지문·브랜치 대조가 안 남았다: "
              + json.dumps(a4, ensure_ascii=False)[:200],
              bool(a4) and len(str((a4[0].get("fix") or {}).get("patch_id") or "")) == 64
              and (a4[0].get("fix") or {}).get("head") == head() and (a4[0].get("fix") or {}).get("source") == "head"
              and (a4[0].get("branch_check") or {}).get("checked") is True)
        for rnd, mode in ((1, "device"), (2, "code_capture")):
            vs = votes("fr-4", rnd)
            rc, out = run("set-verify", "fr-4", "--round", str(rnd), "--mode", mode, "--high", "0")
            check(f"fresh: D1 전제 — fr-4 라운드 {rnd} 가 거부됐다(rc={rc}): {out.strip()[-120:]}",
                  rc == 0 and all(r == 0 for r, _ in vs))
        v4 = fixes("fr-4", "verifier")[-1:]
        pa4 = (a4[0].get("fix") or {}).get("patch_id") if a4 else None
        check("fresh: 검증자 표에 등록 순간의 수정 내용 지문이 안 남았다: " + json.dumps(v4, ensure_ascii=False)[:200],
              bool(v4) and bool(pa4) and (v4[0].get("fix") or {}).get("patch_id") == pa4
              and (v4[0].get("branch_check") or {}).get("checked") is True)
        votes("fr-5", 1)
        rc, out = run("set-verify", "fr-5", "--round", "1", "--mode", "device", "--high", "1", "--found-by", "verifier=1")
        check(f"fresh: D1 전제 — fr-5 의 HIGH 라운드가 fr-5 의 회차만 올리지 않았다(rc={rc})",
              rc == 0 and case("fr-5").get("fix_epoch") == 1 and case("fr-4").get("fix_epoch") == 0)
        w("lib/fix.dart", "// fr-5 의 HIGH 를 다시 고침 — 같은 묶음 브랜치의 커밋 Y\n")
        g("commit", "-qam", "fr-5 재수정(Y)")
        # 무대는 Y 전에 구웠다 — 그 무대로 본 증거는 무대의 브랜치 끝을 지문으로 적고, 지금과 다르다고 알린다.
        st5 = png("docs/designs/handoff/qa-cases/fr-5/12_after_stage.png", "after-fr-5-stage")
        rc, out = run("add-evidence", "fr-5", "--kind", "after_capture", "--path", st5, "--stage", stage)
        f5 = (fixes("fr-5", "after_capture")[-1:] or [{}])[0].get("fix") or {}
        check(f"fresh: --stage 증거의 수정 내용 지문이 무대가 구운 브랜치 끝의 것이 아니다(rc={rc}): {json.dumps(f5)[:160]}",
              rc == 0 and f5.get("source") == "stage" and f5.get("head") == man.get("branch_tips", {}).get("fix/qa-fresh")
              and f5.get("head") != head())
        check(f"fresh: 무대의 수정 내용 지문이 지금과 다른데 알리지 않았다: {out.strip()[-160:]}", "지문도 다르다" in out)
        gate_ok()
        rc, out = run("set-gate", "fr-4", "GREEN", "--log", "build/gate.log")
        check(f"fresh: D1 전제 — 묶음 브랜치가 움직인 뒤 A 의 새 게이트를 못 받았다(rc={rc}): {out.strip()[-120:]}", rc == 0)
        before = open(led, "rb").read()
        rc, out = run("set-phase", "fr-4", "B5", "pass")
        check(f"fresh: 같은 묶음의 다른 케이스 재수정으로 코드가 바뀌었는데 옛 수정 후 캡처·B5 표로 B5 통과를 받았다(rc={rc}): "
              + out.strip()[-160:],
              rc != 0 and "이 묶음의 코드가 검증 뒤에 바뀌었다" in out and open(led, "rb").read() == before)
        check("fresh: D1 거부가 칠 명령(새 수정 후 캡처 · 새 라운드 표 · set-verify)을 안 냈다: " + out.strip()[-200:],
              "add-evidence fr-4 --kind after_capture" in out and "--round 3" in out and "set-verify fr-4" in out)
        # 새 라운드 표만 걸고 수정 후 캡처를 다시 안 찍으면 아직 거부한다.
        vs = votes("fr-4", 3)
        rc, out = run("set-verify", "fr-4", "--round", "3", "--mode", "code_capture", "--high", "0")
        check(f"fresh: D1 — Y 로 돈 라운드 3 을 못 적었다(rc={rc}): {out.strip()[-120:]}",
              rc == 0 and all(r == 0 for r, _ in vs))
        rc, out = run("set-phase", "fr-4", "B5", "pass")
        check(f"fresh: 표만 새로 걸고 수정 후 캡처를 다시 안 찍었는데 B5 통과를 받았다(rc={rc}): {out.strip()[-140:]}",
              rc != 0 and "이 묶음의 코드가 검증 뒤에 바뀌었다" in out and "add-evidence fr-4 --kind after_capture" in out
              and "set-verify fr-4" not in out)
        # 옛 지문으로 건 수정 후 캡처를 그대로 다시 걸어 새 지문을 받는 길 — 같은 회차여도 사유 없이는 막는다.
        rc, out = run("add-evidence", "fr-4", "--kind", "after_capture",
                      "--path", "docs/designs/handoff/qa-cases/fr-4/11_after.png")
        check(f"fresh: 옛 수정 내용 지문으로 건 수정 후 캡처를 그대로 다시 걸어 새 지문을 받았다(rc={rc}): {out.strip()[-140:]}",
              rc != 0 and "수정 내용 지문" in out)
        rc, out = run("add-evidence", "fr-4", "--kind", "after_capture",
                      "--path", png("docs/designs/handoff/qa-cases/fr-4/14_after_y.png", "after-fr-4-y"))
        check(f"fresh: Y 로 다시 찍은 수정 후 캡처를 거부했다(rc={rc}): {out.strip()[-120:]}", rc == 0)
        rc, out = run("set-phase", "fr-4", "B5", "pass")
        check(f"fresh: 다시 찍고 새 라운드를 돈 뒤의 B5 통과가 거부됐다(rc={rc}): {out.strip()[-160:]}", rc == 0)

        # ── D1 의 B4 — 수정 후 캡처를 건 뒤 묶음 브랜치에 커밋이 생겼다 → 그 캡처로는 B4 를 못 지난다. dev 머지만 섞이면 지난다 ──
        problem = seed("fr-6")
        base6 = g("merge-base", "HEAD", "origin/dev").stdout.strip()
        rel6, inp6 = scenario_files("fr-6", base6)
        outs = [run("set-scenarios", "fr-6", "--path", rel6, "--count", "2", "--input", inp6),
                run("add-evidence", "fr-6", "--kind", "test", "--path", "test/fix_test.dart", "--note", "RED→GREEN"),
                run("add-evidence", "fr-6", "--kind", "after_capture",
                    "--path", png("docs/designs/handoff/qa-cases/fr-6/11_after.png", "after-fr-6"))]
        check("fresh: D1 전제 — fr-6 의 3단계 기록이 막혔다: " + "; ".join(o.strip()[-80:] for r, o in outs if r != 0),
              problem is None and all(r == 0 for r, _ in outs))
        w("lib/other.dart", "// 커밋하지 않은 변경 — 캡처를 걸 때\n")
        rc, out = run("add-evidence", "fr-6", "--kind", "after_capture",
                      "--path", png("docs/designs/handoff/qa-cases/fr-6/11b_dirty.png", "after-fr-6-dirty"))
        check(f"fresh: 커밋하지 않은 추적 파일 변경이 있는데 수정 후 캡처에 지문을 적었다(rc={rc}): {out.strip()[-120:]}",
              rc != 0 and "커밋하지 않은 변경" in out)
        g("checkout", "--", "lib/other.dart")
        w("lib/fix.dart", "// 다른 케이스 수정 — fr-6 의 수정 후 캡처 뒤의 커밋 Z\n")
        g("commit", "-qam", "다른 케이스 수정(Z)")
        gate_ok()
        rc, out = run("set-gate", "fr-6", "GREEN", "--log", "build/gate.log")
        check(f"fresh: D1 전제 — fr-6 의 게이트를 못 받았다(rc={rc}): {out.strip()[-120:]}", rc == 0)
        before = open(led, "rb").read()
        rc, out = run("set-phase", "fr-6", "B4", "pass")
        check(f"fresh: 수정 후 캡처 뒤에 묶음 코드가 바뀌었는데 그 캡처로 B4 통과를 받았다(rc={rc}): {out.strip()[-160:]}",
              rc != 0 and "이 묶음의 코드가 수정 후 캡처 뒤에 바뀌었다" in out and open(led, "rb").read() == before)
        rc, out = run("add-evidence", "fr-6", "--kind", "after_capture",
                      "--path", png("docs/designs/handoff/qa-cases/fr-6/12_after_z.png", "after-fr-6-z"))
        check(f"fresh: Z 로 다시 찍은 수정 후 캡처를 거부했다(rc={rc}): {out.strip()[-120:]}", rc == 0)
        # dev 머지만 섞였다(수정과 무관한 파일) — 수정 내용 지문이 같아 그대로 지난다.
        g("checkout", "-q", "dev")
        w("lib/dev_only.dart", "// dev 에 먼저 들어간 다른 묶음 — fr-6 과 무관\n")
        g("add", "lib/dev_only.dart")
        g("commit", "-qm", "dev 의 무관한 변경")
        g("update-ref", "refs/remotes/origin/dev", "HEAD")
        g("checkout", "-q", "fix/qa-fresh")
        g("merge", "-q", "--no-edit", "dev")
        check("fresh: 시험 전제 — dev 의 무관한 변경이 묶음 브랜치에 머지되지 않았다",
              os.path.isfile(os.path.join(repo, "lib", "dev_only.dart")))
        gate_ok()
        rc, out = run("set-gate", "fr-6", "GREEN", "--log", "build/gate.log")
        prev_base = os.environ.get("QA_CASE_SEAL_BASE")
        os.environ["QA_CASE_SEAL_BASE"] = head()           # base 가 HEAD 와 같다 = 지문을 셀 수 없는 트리
        try:
            rc0, out0 = run("set-phase", "fr-6", "B4", "pass")
        finally:
            if prev_base is None:
                os.environ.pop("QA_CASE_SEAL_BASE", None)
            else:
                os.environ["QA_CASE_SEAL_BASE"] = prev_base
        check(f"fresh: 수정 내용 지문을 셀 수 없는 트리에서 표지 케이스의 B4 통과를 받았다(rc={rc0}): {out0.strip()[-120:]}",
              rc0 != 0 and "수정 내용 지문을 세지 못했다" in out0)
        rc2, out2 = run("set-phase", "fr-6", "B4", "pass")
        check(f"fresh: dev 머지만 섞인 뒤의 B4 통과가 거부됐다({rc}/{rc2}): {(out + out2).strip()[-160:]}", rc == 0 and rc2 == 0)
        for rnd, mode in ((1, "device"), (2, "code_capture")):
            vs = votes("fr-6", rnd)
            rc, out = run("set-verify", "fr-6", "--round", str(rnd), "--mode", mode, "--high", "0")
            check(f"fresh: D1 전제 — fr-6 라운드 {rnd} 가 거부됐다(rc={rc}): {out.strip()[-120:]}",
                  rc == 0 and all(r == 0 for r, _ in vs))

        # ── D2 — 다른 묶음 워크트리의 스크립트로 부른다(셸 변수가 호출 사이에 사라져 `qcw "$WT2"` 로 갔다) ──
        wt2 = os.path.join(sb, "wt-other")
        g("worktree", "add", "-q", "-b", "fix/qa-other", wt2, "origin/dev")

        def g2(*args):
            return subprocess.run(["git", "-C", wt2, *args], capture_output=True, text=True)

        with open(os.path.join(wt2, "lib", "other_fix.dart"), "w") as fh:
            fh.write("// 다른 묶음의 수정\n")
        g2("add", "lib/other_fix.dart")
        g2("commit", "-qm", "다른 묶음의 수정")
        spec2 = importlib.util.spec_from_file_location("qa_case_fresh_wt2", os.path.join(wt2, mod_rel))
        sbx2 = importlib.util.module_from_spec(spec2)
        spec2.loader.exec_module(sbx2)

        def run2(*argv):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                try:
                    sbx2.main(["--file", led, *argv])
                    rc = 0
                except SystemExit as ex:
                    rc = ex.code if isinstance(ex.code, int) else 1
                except Exception as ex:
                    return -1, f"CRASH {ex!r}"
            return rc, buf.getvalue()

        hd2 = g2("rev-parse", "HEAD").stdout.strip()
        gd2 = g2("rev-parse", "--absolute-git-dir").stdout.strip()
        log2 = os.path.join(wt2, "build", "gate.log")
        os.makedirs(os.path.dirname(log2), exist_ok=True)
        with open(log2, "w") as fh:
            fh.write("#904 succeeded · ALL GREEN\n" + json.dumps(
                {"id": 904, "state": "succeeded", "exit_code": 0, "failed_step": None,
                 "source": {"mode": "git_ref", "ref": "fix/qa-other", "sha": hd2}, "job_id": 904}) + "\n"
                     + "━━━ [remote_ci] ✅ 게이트 통과 (원격 빌드 서버 · fix/qa-other @ " + hd2[:8] + " · scope=full)\n")
        for n in GATE_RECORDS:
            with contextlib.suppress(OSError):
                os.remove(os.path.join(gd2, n))
        with open(os.path.join(gd2, "qa-batch-gate-job"), "w") as fh:
            fh.write("904 fix/qa-other " + hd2 + " full\n")
        with open(os.path.join(wt2, "build", "gate-summary.json"), "w") as fh:
            json.dump({"schema_version": 1, "kind": "qa", "status": "green", "failure_type": None, "source_sha": hd2,
                       "head_at_start": hd2, "head_at_end": hd2, "job_id": 904, "scope": "full", "branch": "fix/qa-other",
                       "raw_log_path": log2, "log_sha256": sha256(log2)}, fh)
        before = open(led, "rb").read()
        rc, out = run2("set-gate", "fr-6", "GREEN", "--log", "build/gate.log")
        check(f"fresh: 다른 묶음 워크트리의 스크립트로 부른 set-gate GREEN 을 받았다(rc={rc}): {out.strip()[-160:]}",
              rc != 0 and "fix/qa-fresh" in out and "fix/qa-other" in out and open(led, "rb").read() == before)
        rc, out = run2("set-phase", "fr-6", "B5", "pass")
        check(f"fresh: 다른 묶음 워크트리의 스크립트로 부른 B5 통과를 받았다(rc={rc}): {out.strip()[-160:]}",
              rc != 0 and "fix/qa-other" in out and "브랜치" in out and open(led, "rb").read() == before)
        shot2 = os.path.join("docs", "designs", "handoff", "qa-cases", "fr-6", "15_after_wt2.png")
        os.makedirs(os.path.dirname(os.path.join(wt2, shot2)), exist_ok=True)
        with open(os.path.join(wt2, shot2), "wb") as fh:
            fh.write(b"\x89PNG\r\n\x1a\n" + b"wt2" * 900)
        for argv, label in ((("--kind", "after_capture", "--path", shot2), "수정 후 캡처"),
                            (("--kind", "verifier", "--round", "3", "--verifier-id", "v9", "--core", "yes",
                              "--note", "다른 트리에서 건 표"), "검증자 표")):
            rc, out = run2("add-evidence", "fr-6", *argv)
            check(f"fresh: 다른 묶음 워크트리의 스크립트로 {label}를 받았다(rc={rc}): {out.strip()[-140:]}",
                  rc != 0 and "fix/qa-other" in out and open(led, "rb").read() == before)
        sup2 = os.path.join("docs", "designs", "handoff", "qa-cases", "fr-6", "12_after_z.png")     # fr-6 이 건 자리
        with open(os.path.join(wt2, sup2), "wb") as fh:
            fh.write(b"\x89PNG\r\n\x1a\n" + b"wt2-sup" * 700)
        rc, out = run2("supersede-evidence", "fr-6", "--path", sup2, "--why", "다른 트리에서 같은 자리를 다시 찍었다고 적는다")
        check(f"fresh: 다른 묶음 워크트리의 스크립트로 수정 후 캡처 교체를 받았다(rc={rc}): {out.strip()[-140:]}",
              rc != 0 and "fix/qa-other" in out and open(led, "rb").read() == before)
        rc, out = run("set-phase", "fr-6", "B5", "pass")
        seal6 = case("fr-6").get("b5_seal") or {}
        check(f"fresh: 제 트리에서 부른 B5 통과가 거부됐다(rc={rc}): {out.strip()[-160:]}", rc == 0)
        check("fresh: B5 봉인에 브랜치 대조 기록이 없다: " + json.dumps(seal6.get("branch_check"), ensure_ascii=False)[:120],
              (seal6.get("branch_check") or {}).get("checked") is True
              and (seal6.get("branch_check") or {}).get("tree_branch") == "fix/qa-fresh")
        g6 = fixes("fr-6", "gate")[-1:]
        check("fresh: 게이트 증거에 브랜치 대조 기록이 없다: " + json.dumps(g6, ensure_ascii=False)[:160],
              bool(g6) and (g6[0].get("branch_check") or {}).get("checked") is True)

        # 케이스에 브랜치가 아직 없다(단건 루프 등) — 대조를 건너뛰되 그 사실을 기록에 남긴다. 자리표시자(dev)도 같다.
        problem = seed("fr-7", branch=None)
        png("docs/designs/handoff/qa-cases/fr-7/11_after.png", "after-fr-7")
        outs = stage4("fr-7", "docs/designs/handoff/qa-cases/fr-7/11_after.png")
        check("fresh: 브랜치 없는 표지 케이스의 정상 경로가 막혔다: " + "; ".join(o.strip()[-80:] for r, o in outs if r != 0),
              problem is None and all(r == 0 for r, _ in outs))
        skipped = fixes("fr-7", "after_capture")[-1:] + fixes("fr-7", "gate")[-1:]
        check("fresh: 브랜치 없는 케이스의 수정 후 캡처·게이트가 «대조하지 않았다» 를 안 남겼다: "
              + json.dumps([x.get("branch_check") for x in skipped], ensure_ascii=False)[:200],
              len(skipped) == 2 and all((x.get("branch_check") or {}).get("checked") is False
                                        and "브랜치가 없다" in str((x.get("branch_check") or {}).get("why"))
                                        for x in skipped))
        rc, out = run("add-evidence", "fr-7", "--kind", "after_capture", "--stage", stage,
                      "--path", png("docs/designs/handoff/qa-cases/fr-7/12_after_stage.png", "after-fr-7-stage"))
        check(f"fresh: 무대에서 이 케이스 브랜치를 못 찾는데 그 무대 출처로 수정 내용 지문을 적었다(rc={rc}): {out.strip()[-140:]}",
              rc != 0 and "끝을 못 찾았다" in out)
        run("set-branch", "fr-7", "--branch", "dev")
        rc, out = run("add-evidence", "fr-7", "--kind", "after_capture",
                      "--path", png("docs/designs/handoff/qa-cases/fr-7/13_after_dev.png", "after-fr-7-dev"))
        a7 = fixes("fr-7", "after_capture")[-1:]
        check(f"fresh: 자리표시자 브랜치(dev) 케이스의 수정 후 캡처를 막았거나 «대조하지 않았다» 를 안 남겼다(rc={rc}): "
              + out.strip()[-120:],
              rc == 0 and bool(a7) and (a7[0].get("branch_check") or {}).get("checked") is False
              and "자리표시자" in str((a7[0].get("branch_check") or {}).get("why")))

        # 사람 판단 종료(verify-close)가 대신한 «고친 뒤 다시 검증» — 라운드 3 의 HIGH 를 고친 뒤 상한에서 닫으면 마지막 라운드
        #   표는 고치기 전 지문이어도 B5 를 지난다(I-3 의 회차 대조와 같다). 수정 후 캡처는 고친 코드로 다시 찍어야 한다.
        problem = seed("fr-8")
        outs = stage4("fr-8", png("docs/designs/handoff/qa-cases/fr-8/11_after.png", "after-fr-8"))
        for rnd, mode, hi in ((1, "device", 0), (2, "code_capture", 0), (3, "device", 1)):
            outs += votes("fr-8", rnd)
            outs.append(run("set-verify", "fr-8", "--round", str(rnd), "--mode", mode, "--high", str(hi),
                            *(["--found-by", "verifier=1"] if hi else [])))
        check("fresh: 사람 판단 종료 전제 — fr-8 의 B4·세 라운드가 막혔다: "
              + "; ".join(o.strip()[-80:] for r, o in outs if r != 0),
              problem is None and all(r == 0 for r, _ in outs) and case("fr-8").get("fix_epoch") == 1)
        w("lib/fix.dart", "// fr-8 라운드 3 의 HIGH 를 다시 고침\n")
        g("commit", "-qam", "fr-8 재수정")
        steps = [run("add-evidence", "fr-8", "--kind", "after_capture",
                     "--path", png("docs/designs/handoff/qa-cases/fr-8/12_after_refix.png", "after-fr-8-refix"))]
        gate_ok()
        steps += [run("set-gate", "fr-8", "GREEN", "--log", "build/gate.log"), run("set-phase", "fr-8", "B4", "pass"),
                  run("verify-close", "fr-8", "--who", "사용자: 세 라운드 했으니 닫자",
                      "--why", "R1·R2 클린 · R3 HIGH 1 을 고쳤고 상한이라 사람이 닫는다"),
                  run("set-phase", "fr-8", "B5", "pass")]
        check("fresh: 사람 판단 종료가 대신한 B5 통과를 고치기 전 지문의 마지막 라운드 표로 막았다: "
              + "; ".join(o.strip()[-120:] for r, o in steps if r != 0), all(r == 0 for r, _ in steps))

        # 표지 없는 옛 케이스 — 기록 없이도 받되 gate_bound=false 를 남기고, B5 뒤 재봉인은 경고만.
        s = st()
        old = _ok_case()
        old["id"], old["branch"] = "fr-old", "fix/qa-fresh"
        s["cases"].append(old)
        with open(led, "w", encoding="utf-8") as fh:
            json.dump(s, fh, ensure_ascii=False, indent=2)
        record(None)
        rc, out = run("set-gate", "fr-old", "GREEN", "--log", "build/gate.log")
        og = [e for e in case("fr-old").get("evidence", []) if e.get("kind") == "gate"]
        check(f"fresh: 표지 없는 옛 케이스의 기록 없는 초록을 막았다(rc={rc}): {out.strip()[-120:]}",
              rc == 0 and og and og[-1].get("gate_bound") is False and "epoch" not in og[-1]
              and "branch_check" not in og[-1])
        check("fresh: 옛 케이스의 B5 뒤 재봉인에 경고가 없다", "B5 통과 뒤 봉인을 다시 찍는다" in out)
        rc, out = run("add-evidence", "fr-old", "--kind", "after_capture",
                      "--path", png("docs/designs/handoff/qa-cases/fr-old/11_after.png", "after-old"))
        oa = [e for e in case("fr-old").get("evidence", []) if e.get("kind") == "after_capture"][-1:]
        check(f"fresh: 표지 없는 옛 케이스의 수정 후 캡처에 수정 내용 지문·브랜치 대조를 소급했다(rc={rc}): {out.strip()[-100:]}",
              rc == 0 and bool(oa) and "fix" not in oa[0] and "branch_check" not in oa[0])
        # 회귀 태그 B4 연결: 다른 전제를 다 갖췄어도 증거로 단 시험 파일에 파일 단위 태그가 없으면
        #   B4 통과가 «태그» 사유로 거부된다. 판정 함수만 따로 시험하면 set-phase 의 호출을 지워도 초록이었다.
        w("test/untagged_test.dart", "void main() {}\n")
        g("add", "-A")
        g("commit", "-qm", "untagged regression test")
        problem = seed("fr-tag")
        png("docs/designs/handoff/qa-cases/fr-tag/11_after.png", "after-tag")
        outs = stage4("fr-tag", "docs/designs/handoff/qa-cases/fr-tag/11_after.png", "test/untagged_test.dart")
        last_rc, last_out = outs[-1]
        check("fresh: 태그 없는 회귀 시험을 단 케이스의 B4 통과가 태그 사유로 거부되지 않았다: " + last_out.strip()[-160:],
              problem is None and all(r == 0 for r, _ in outs[:-1]) and last_rc != 0 and "@Tags" in last_out)

        # 기대 동작 대조(AC_TRACE 주석) — 표지 케이스는 §4 항목마다 «원장에 건» 회귀 시험 안에 [ID] 가 있어야
        #   B4 를 통과한다. 대상을 못 찾음(접두어 선언 없음) · 등록 안 한 파일에만 태그 · 오타 태그는 거부하고, (기기) 항목은
        #   시험 없이 통과한다. 판정 함수만 시험하면 set-phase 의 호출을 지워도 초록이라 CLI 로 태운다(위 태그 시험과 같은 이유).
        w("test/ac_none_test.dart", "@Tags(['regression'])\nvoid main() { test('[FRAZ-01] 테두리', () {}); }\n")
        w("test/ac_reg_test.dart", "@Tags(['regression'])\nvoid main() { test('[FRAA-01] 테두리', () {}); }\n")
        w("test/ac_unreg_test.dart", "@Tags(['regression'])\nvoid main() { test('[FRAA-02] 닫힘', () {}); }\n")
        w("test/ac_typo_test.dart", "@Tags(['regression'])\nvoid main() { test('[FRAB-01] 테두리', () {}); "
                                    "test('[FRAB-07] 오타', () {}); }\n")
        w("test/ac_ok_test.dart", "@Tags(['regression'])\nvoid main() { test('[FRAC-01] 테두리', () {}); }\n")
        g("add", "-A")
        g("commit", "-qm", "ac regression tests")
        ac_card = ("# 진단 카드\n## 4. 기대 동작\n<!-- ac-prefix: {p} -->\n- {p}-01 · 펼치면 테두리가 검정\n"
                   "- {p}-02 · 닫으면 회색으로 돌아간다{d}\n")
        for cid, body, test_rel, needle in (
                ("fr-ac0", "# 진단 카드\n## 4. 기대 동작\n- 펼치면 테두리가 검정\n", "test/ac_none_test.dart", "ac-prefix"),
                ("fr-ac1", ac_card.format(p="FRAA", d=""), "test/ac_reg_test.dart", "FRAA-02"),
                ("fr-ac2", ac_card.format(p="FRAB", d=" (기기)"), "test/ac_typo_test.dart", "FRAB-07"),
                ("fr-ac3", ac_card.format(p="FRAC", d=" (기기)"), "test/ac_ok_test.dart", None)):
            problem = seed(cid, ac=True, card=body)
            outs = stage4(cid, png(f"docs/designs/handoff/qa-cases/{cid}/11_after.png", f"after-{cid}"), test_rel)
            last_rc, last_out = outs[-1]
            pre_ok = (problem is None and all(r == 0 for r, _ in outs[:-1]) and case(cid).get("ac_trace") == AC_TRACE)
            if needle:
                check(f"ac: {cid} 의 B4 통과가 «{needle}» 사유로 거부되지 않았다(rc={last_rc}): {last_out.strip()[-160:]}",
                      pre_ok and last_rc != 0 and needle in last_out and phase(case(cid), "B4") != "pass")
                if cid == "fr-ac1":     # 기계 대조가 막힌 케이스는 대조 검토도 받지 않는다
                    rv_rel = w(f"docs/designs/handoff/qa-cases/{cid}/ac-trace.review.txt", "| ID | 판정 |\nverdict: SOUND\n")
                    rc_r, out_r = run("add-evidence", cid, "--kind", "ac_review", "--path", rv_rel, "--result", "SOUND")
                    check(f"ac: 기계 대조가 실패한 케이스의 대조 검토를 받았다(rc={rc_r})", rc_r != 0 and "기계 대조가 먼저" in out_r)
                continue
            # 기계 대조는 통과했지만 대조 검토(구현 코드를 보지 않는 격리 1명)가 없으면 B4 를 통과시키지 않는다.
            #   검토는 검증자가 본 커밋(reviewed)과 §4 지문(ac-digest)에 묶인다(기록 시점에 묶으면 검토 뒤
            #   prove 가 고친 테스트로도 통과했다).
            check(f"ac: 대조 검토 없이 B4 를 통과시켰다(rc={last_rc}): {last_out.strip()[-160:]}",
                  pre_ok and last_rc != 0 and "대조 검토가 없다" in last_out)
            dg = sbx.load_ac_trace(repo).check(f"docs/project-guide/qa-cases/{cid}/case.md", repo, test_files=[test_rel])["digest"]
            hd = head()
            hdr = f"reviewed: {hd}\nac-digest: {dg}\n"
            good_rows = "| FRAC-01 | COVERED | test/ac_ok_test.dart:2 | 없음 |\n| FRAC-02 | DEVICE_OK | - | 기기 |\n"

            def review(n, body, result):
                rel_ = w(f"docs/designs/handoff/qa-cases/{cid}/ac-trace.review-r{n}.txt", body)
                return run("add-evidence", cid, "--kind", "ac_review", "--path", rel_, "--result", result)
            base_sha = g("merge-base", "HEAD", "origin/dev").stdout.strip()
            # 같은 경로·다른 내용의 회귀 테스트를 가진 커밋 — 작업 트리와 HEAD 는 그대로 두고 따로 만든다(검토 뒤 prove 가 단언을
            #   고친 경우와 같은 모양. 파일이 없는 커밋만 시험하면 내용이 아니라 있음·없음만 보는 지문도 통과한다 — 4라운드 검증)
            gdir = g("rev-parse", "--absolute-git-dir").stdout.strip()
            ienv = dict(os.environ, GIT_INDEX_FILE=os.path.join(gdir, "alt-index"))
            blob = subprocess.run(["git", "-C", repo, "hash-object", "-w", "--stdin"], input="void main() { test('[FRAC-01] 약화', () {}); }\n",
                                  capture_output=True, text=True).stdout.strip()
            subprocess.run(["git", "-C", repo, "read-tree", "HEAD"], env=ienv, capture_output=True)
            subprocess.run(["git", "-C", repo, "update-index", "--cacheinfo", f"100644,{blob},{test_rel}"], env=ienv, capture_output=True)
            alt_tree = subprocess.run(["git", "-C", repo, "write-tree"], env=ienv, capture_output=True, text=True).stdout.strip()
            alt_sha = g("commit-tree", alt_tree, "-p", "HEAD", "-m", "검토 뒤 단언을 고친 판").stdout.strip()
            check(f"ac: 시험 준비 — 내용만 다른 커밋을 만들지 못했다({alt_sha!r})", len(alt_sha) == 40 and head() == hd)
            for n, body, result, needle, label in (
                    (1, good_rows + "verdict: SOUND\n", "SOUND", "reviewed:", "머리줄(검토한 커밋·지문) 없는 원문"),
                    (2, hdr + "| FRAC-01 | WEAK |\nverdict: UNSOUND\n", "SOUND", "verdict", "원문 verdict 와 다른 --result"),
                    (3, f"reviewed: {hd}\nac-digest: {'0' * 64}\n" + good_rows + "verdict: SOUND\n", "SOUND", "ac-digest",
                     "다른 §4 지문의 원문(다른 케이스 원문 재사용)"),
                    (4, f"reviewed: {base_sha}\nac-digest: {dg}\n" + good_rows + "verdict: SOUND\n", "SOUND",
                     "회귀 테스트가 바뀌었다", "회귀 테스트가 지금과 다른 커밋을 본 검토(검토 뒤 테스트 수정)"),
                    (5, hdr + "| FRAC-01 | WEAK |\n| FRAC-02 | DEVICE_OK |\nverdict: SOUND\n", "SOUND", "표가 맞지 않는다",
                     "표에 WEAK 가 있는데 SOUND 인 원문"),
                    (8, f"reviewed: {alt_sha}\nac-digest: {dg}\n" + good_rows + "verdict: SOUND\n", "SOUND", "회귀 테스트가 바뀌었다",
                     "같은 경로의 회귀 테스트 내용이 지금과 다른 커밋을 본 검토"),
                    (9, hdr + "| FRAC-01 | COVERED |\nverdict: SOUND\n", "SOUND", "표가 맞지 않는다", "SOUND 인데 항목 행이 빠진 원문"),
                    (10, hdr + "| FRAC-01 | COVERED |\n| FRAC-02 | COVERED |\nverdict: SOUND\n", "SOUND", "표가 맞지 않는다",
                     "기기 항목을 COVERED 로 적은 SOUND 원문")):
                rc_r, out_r = review(n, body, result)
                check(f"ac: {label} 를 대조 검토로 받았다(rc={rc_r}): {out_r.strip()[-120:]}", rc_r != 0 and needle in out_r)
            rc_r, out_r = review(6, hdr + "| FRAC-01 | WEAK |\nverdict: UNSOUND\n", "UNSOUND")
            rc_b, out_b = run("set-phase", cid, "B4", "pass")
            check(f"ac: UNSOUND 대조 검토로 B4 를 통과시켰다(rc={rc_r}/{rc_b})", rc_r == 0 and rc_b != 0 and "SOUND 가 아니다" in out_b)
            # 사람이 마지막 UNSOUND 검토를 받아들인 기록(AC_ACCEPT) — 그 검토와 짝이 맞을 때만 B4 를 연다
            rv6 = f"docs/designs/handoff/qa-cases/{cid}/ac-trace.review-r6.txt"
            page_ = "https://claude.ai/artifact/x"
            for args_, needle_, label_ in (
                    (["--path", rv6, "--note", "짧다", "--page", page_], "사람 답 원문", "사람 답 원문이 없는 받아들임"),
                    (["--path", rv6, "--note", "지금 상태로 진행해 주세요", "--page", "x"], "결정 페이지", "결정 페이지 주소가 없는 받아들임"),
                    (["--path", w(f"docs/designs/handoff/qa-cases/{cid}/other.txt", "x\n"), "--note", "지금 상태로 진행해 주세요",
                      "--page", page_], "마지막 대조 검토 원문", "마지막 검토가 아닌 원문의 받아들임")):
                rc_a, out_a = run("add-evidence", cid, "--kind", "ac_accept", *args_)
                check(f"ac: {label_} 을 받았다(rc={rc_a}): {out_a.strip()[-120:]}", rc_a != 0 and needle_ in out_a)
            rc_a, out_a = run("add-evidence", cid, "--kind", "ac_accept", "--path", rv6, "--note", "지금 상태로 진행해 주세요",
                              "--page", page_)
            check(f"ac: 짝이 맞는 받아들임을 받지 않았다(rc={rc_a}): {out_a.strip()[-120:]}", rc_a == 0)
            rc_b, out_b = run("set-phase", cid, "B4", "pass")
            check(f"ac: 사람이 받아들인 UNSOUND 검토로 B4 가 열리지 않았다(rc={rc_b}): {out_b.strip()[-160:]}",
                  rc_b == 0 and phase(case(cid), "B4") == "pass")            # 검증자가 굵게·백틱으로 꾸며 답해도 받는다(답은 그대로 저장하므로 오케스트레이터가 고칠 수 없다)
            fancy = (f"**reviewed:** `{hd}`\n**ac-digest:** `{dg}`\n| `FRAC-01` | **COVERED** | test/ac_ok_test.dart:2 | 없음 |\n"
                     "| **FRAC-02** | `DEVICE_OK` | - | 기기 |\nverdict: **SOUND**\n")
            rc_r, out_r = review(7, fancy, "SOUND")
            check(f"ac: 굵게·백틱으로 꾸민 SOUND 검토를 받지 않았다(rc={rc_r}): {out_r.strip()[-120:]}", rc_r == 0)
            rc_r, out_r = review(11, hdr + good_rows + "verdict: SOUND\n", "SOUND")
            check(f"ac: 꾸밈 없는 SOUND 검토를 받지 않았다(rc={rc_r}): {out_r.strip()[-120:]}", rc_r == 0)
            card_abs = os.path.join(repo, f"docs/project-guide/qa-cases/{cid}/case.md")
            card0 = open(card_abs, encoding="utf-8").read()
            with open(card_abs, "w", encoding="utf-8") as fh:
                fh.write(card0.replace("펼치면 테두리가 검정", "펼치면 테두리가 진한 검정"))
            rc_b, out_b = run("set-phase", cid, "B4", "pass")
            check(f"ac: 대조 검토 뒤 §4 가 바뀌었는데 B4 를 통과시켰다(rc={rc_b}): {out_b.strip()[-120:]}",
                  rc_b != 0 and "§4 기대 동작이 바뀌었다" in out_b)
            with open(card_abs, "w", encoding="utf-8") as fh:
                fh.write(card0)
            s0 = json.load(open(led, encoding="utf-8"))
            kept = None
            for cc in s0["cases"]:
                if cc["id"] == cid:
                    last_rv = [e for e in cc["evidence"] if e.get("kind") == "ac_review"][-1]
                    kept, last_rv["tests_digest"] = last_rv["tests_digest"], "0" * 64
            json.dump(s0, open(led, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
            rc_b, out_b = run("set-phase", cid, "B4", "pass")
            check(f"ac: 검토가 본 회귀 테스트 지문이 지금과 다른데 B4 를 통과시켰다(rc={rc_b}): {out_b.strip()[-120:]}",
                  rc_b != 0 and "회귀 테스트가 바뀌었다" in out_b)
            for cc in s0["cases"]:
                if cc["id"] == cid:
                    [e for e in cc["evidence"] if e.get("kind") == "ac_review"][-1]["tests_digest"] = kept
            json.dump(s0, open(led, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
            rc_b, out_b = run("set-phase", cid, "B4", "pass")
            check(f"ac: 기계 대조와 SOUND 대조 검토를 갖춘 케이스의 B4 통과가 막혔다(rc={rc_b}): " + out_b.strip()[-160:],
                  rc_b == 0 and phase(case(cid), "B4") == "pass")
            # B3 에서 동결한 §4 지문과 다르면 대조 검토를 받지 않는다(테스트 약화 막기, 대조 검토 기록 배선)
            s0 = json.load(open(led, encoding="utf-8"))
            for cc in s0["cases"]:
                if cc["id"] == cid:
                    cc["ac_frozen"] = {"digest": "0" * 64, "prefix": "FRAC", "ids": ["FRAC-01", "FRAC-02"], "spec": "x", "at": "x"}
            json.dump(s0, open(led, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
            rc_r, out_r = review(12, hdr + good_rows + "verdict: SOUND\n", "SOUND")
            check(f"ac: B3 동결 지문과 다른 §4 로 대조 검토를 받았다(rc={rc_r}): {out_r.strip()[-120:]}",
                  rc_r != 0 and "B3 승인 뒤 §4 기대 동작이 바뀌었다" in out_r)
            for cc in s0["cases"]:
                if cc["id"] == cid:
                    cc["ac_frozen"]["digest"] = dg
            json.dump(s0, open(led, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
            rc_r, out_r = review(13, hdr + good_rows + "verdict: SOUND\n", "SOUND")
            check(f"ac: B3 동결 지문과 같은 §4 의 대조 검토를 받지 않았다(rc={rc_r}): {out_r.strip()[-120:]}", rc_r == 0)
        # B3 통과에서 먼저 본다 — 게이트를 돈 뒤 B4 에서 처음 막히지 않게
        for cid, body, ok_ in (("fr-acb", "# 진단 카드\n## 4. 기대 동작\n- 펼치면 테두리가 검정\n", False),
                               ("fr-acg", ac_card.format(p="FRAG", d=""), True)):
            problem = seed(cid, ac=True, card=body)
            r1 = run("set-phase", cid, "B3", "wip")
            rc3, out3 = run("set-phase", cid, "B3", "pass")
            if ok_:
                check(f"ac: 접두어와 ID 를 갖춘 카드의 B3 통과가 막혔다(rc={rc3}): {out3.strip()[-160:]}",
                      problem is None and r1[0] == 0 and rc3 == 0)
                # B3 통과가 §4 를 동결하고, B4·B5 통과는 지금 §4 와 비교한다
                fz = dict(case(cid).get("ac_frozen") or {})
                check(f"ac: B3 통과가 §4 지문을 동결하지 않았다: {fz}",
                      len(str(fz.get("digest") or "")) == 64 and fz.get("ids") == ["FRAG-01", "FRAG-02"])
                card_abs = os.path.join(repo, f"docs/project-guide/qa-cases/{cid}/case.md")
                card0 = open(card_abs, encoding="utf-8").read()

                def put_card(body):
                    with open(card_abs, "w", encoding="utf-8") as fh:
                        fh.write(body)
                put_card(card0 + "\n## 5. 수정 계획\n- 테두리 색 상수를 바꾼다\n")
                try:
                    _check_ac_frozen(case(cid), root=repo)
                    same_ok = True
                except SystemExit:
                    same_ok = False
                check("ac: §4 밖(수정 계획)만 바뀐 카드를 §4 변경으로 거부했다", same_ok)
                put_card(card0.replace("펼치면 테두리가 검정", "펼치면 테두리가 보인다"))
                for ph_ in ("B4", "B5"):
                    rc_f, out_f = run("set-phase", cid, ph_, "pass")
                    check(f"ac: B3 승인 뒤 §4 를 바꾼 카드로 {ph_} 를 통과시켰다(rc={rc_f}): {out_f.strip()[-160:]}",
                          rc_f != 0 and "B3 승인 뒤 §4 기대 동작이 바뀌었다" in out_f and "B3 결정 페이지" in out_f)
                r_w = run("set-phase", cid, "B3", "wip")
                rc_a, out_a = run("set-phase", cid, "B3", "pass")
                fz2 = case(cid).get("ac_frozen") or {}
                check(f"ac: B3 재승인이 바뀐 §4 를 다시 동결하지 않았다(rc={rc_a}): {out_a.strip()[-120:]}",
                      r_w[0] == 0 and rc_a == 0 and fz2.get("digest") not in (None, fz.get("digest"))
                      and (case(cid).get("ac_frozen_history") or [{}])[-1].get("digest") == fz.get("digest"))
                rc_f, out_f = run("set-phase", cid, "B4", "pass")
                check(f"ac: B3 재승인 뒤에도 §4 변경으로 B4 를 거부했다: {out_f.strip()[-120:]}",
                      "B3 승인 뒤 §4 기대 동작이 바뀌었다" not in out_f)
                put_card(card0)
            else:
                check(f"ac: 접두어 선언 없는 카드의 B3 통과를 받았다(rc={rc3}): {out3.strip()[-160:]}",
                      problem is None and r1[0] == 0 and rc3 != 0 and "기대 동작 ID 가 갖춰지지 않았다" in out3
                      and "접두어 선언" in out3)
        # 커밋 안 된 회귀 테스트 변경은 인정하지 않는다
        with open(os.path.join(repo, "test", "ac_ok_test.dart"), "a") as fh:
            fh.write("// 커밋 안 함\n")
        rc_d, out_d = run("set-phase", "fr-ac3", "B4", "wip")
        rc_d, out_d = run("set-phase", "fr-ac3", "B4", "pass")
        check(f"ac: 커밋 안 된 회귀 테스트 변경이 있는데 B4 를 통과시켰다(rc={rc_d}): {out_d.strip()[-120:]}",
              rc_d != 0 and "회귀 테스트에 커밋하지 않은 변경" in out_d)
        g("checkout", "-q", "--", "test/ac_ok_test.dart")
        # 대조기를 못 불러오면 통과가 아니라 거부(fail-closed)
        with tempfile.TemporaryDirectory() as nod:
            for fn, label in ((_check_ac_trace, "B4"), (_check_ac_spec, "B3")):
                try:
                    fn(case("fr-ac3"), root=nod)
                    check(f"ac: 대조기가 없는 트리에서 {label} 대조가 통과했다", False)
                except SystemExit:
                    pass

        # 검증 정책 표지 케이스 — 마무리 정리에서 고친 뒤 게이트를 다시 초록으로(정본 절 6). 표지 없는 케이스는
        #   B5 봉인 뒤 수정 내용이 바뀐 초록을 거부한다(위 «B5 검증 뒤 … 바뀐 재봉인» 시험). 표지 케이스는 마무리 정리에서
        #   고쳤다고 적은 항목이 있을 때만 그 초록을 마무리 정리 봉인(triage_seals)으로 받고, 덮을 새 항목이 없으면 거부한다.
        problem = seed("fr-rule", rule=True)
        outs = stage4("fr-rule", png("docs/designs/handoff/qa-cases/fr-rule/11_after.png", "after-rule"))
        for rnd_, mode in ((1, "device"), (2, "code_capture")):
            outs += [run("add-evidence", "fr-rule", "--kind", "verifier", "--round", str(rnd_), "--verifier-id", v,
                         "--core", "yes", "--note", "핵심 현상 소멸 확인") for v in ("v1", "v2")]
            extra = (["--defer", "medium: 저장 버튼이 반 박자 늦게 켜진다", "--defer", "low: 로그 태그가 다른 화면과 다르다",
                      "--defer", "low: 빈 목록 문구가 다른 화면과 다르다"]
                     if rnd_ == 1 else ["--seen", "DEF1", "--seen", "DEF2", "--seen", "DEF3"])
            outs.append(run("set-verify", "fr-rule", "--round", str(rnd_), "--mode", mode, "--high", "0",
                            "--medium", "1", "--low", "2", *extra))
        outs.append(run("set-phase", "fr-rule", "B5", "pass"))
        check("fresh: 표지 케이스 전제 — B4·두 라운드·B5 통과가 막혔다: "
              + "; ".join(o.strip()[-100:] for r, o in outs if r != 0),
              problem is None and all(r == 0 for r, _ in outs) and case("fr-rule").get("verify_rule") == VERIFY_RULE)
        b5seal = dict(case("fr-rule").get("b5_seal") or {})
        sealed_head = head()
        card_rel = w("docs/project-guide/qa-cases/fr-rule/notes.md", "## 마무리 정리 메모\n")   # 원장 폴더의 증거 아닌 파일
        g("add", "-A")
        g("commit", "-qm", "케이스 카드만")
        card_only = head()
        w("lib/fix.dart", "// 마무리 정리: 저장 버튼 활성화를 같은 프레임에서\n", "a")
        g("commit", "-qam", "마무리 정리 DEF1")
        tri_head = head()
        gate_ok()
        before = open(led, "rb").read()
        rc, out = run("set-gate", "fr-rule", "GREEN", "--log", "build/gate.log")
        check(f"fresh: 표지 케이스가 마무리 정리 항목 없이 B5 봉인 뒤 바뀐 수정 내용의 초록을 받았다(rc={rc}): "
              + out.strip()[-120:], rc != 0 and "B4 부터 다시" in out and open(led, "rb").read() == before)
        A1 = ("--detail", "저장 버튼 활성화가 입력 뒤 한 프레임 늦다", "--how", "cubit 의 상태 갱신을 같은 프레임에서 한다",
              "--impact", "L", "--difficulty", "L", "--time", "M", "--status", "fixed")
        for ref, label in ((sealed_head, "B5 봉인 시점의 커밋(구간 밖)"), (".gitignore", "레포에 있지만 구간에서 안 바뀐 파일"),
                           (card_only, "원장·케이스 카드만 바꾼 커밋"), (card_rel, "구간에서 바뀐 원장 폴더 파일")):
            rc, out = run("add-triage", "fr-rule", "DEF1", *A1, "--ref", ref)
            check(f"fresh: 마무리 정리가 {label} 를 고친 근거로 받았다(rc={rc}): {out.strip()[-100:]}",
                  rc != 0 and "구간에 없다" in out and not case("fr-rule").get("triage"))
        steps = [run("add-triage", "fr-rule", "DEF1", *A1, "--ref", tri_head),
                 run("add-triage", "fr-rule", "DEF2", "--detail", "로그 태그가 다른 화면과 달라 검색이 안 된다",
                     "--how", "태그 상수를 공용 파일로 옮긴다", "--impact", "L", "--difficulty", "L", "--time", "H",
                     "--status", "reported")]
        rc_b6, out_b6 = run("set-phase", "fr-rule", "B6", "pass")
        rc, out = run("set-gate", "fr-rule", "GREEN", "--log", "build/gate.log")
        cr = case("fr-rule")
        ts = cr.get("triage_seals") or []
        check("fresh: 표지 케이스의 마무리 정리 기록이 막혔다: " + "; ".join(o.strip()[-100:] for r, o in steps if r != 0),
              all(r == 0 for r, _ in steps))
        check(f"fresh: 마무리 정리에서 고친 뒤 게이트 재초록 전에 B6 통과를 받았다(rc={rc_b6})", rc_b6 != 0 and "set-gate" in out_b6)
        check(f"fresh: 마무리 정리에서 고친 뒤의 초록을 안 받았거나 봉인을 틀리게 남겼다(rc={rc}): {out.strip()[-120:]} "
              + json.dumps(ts, ensure_ascii=False)[:200],
              rc == 0 and len(ts) == 1 and ts[0].get("items") == ["TRI1"] and ts[0].get("head") == tri_head
              and ts[0].get("from_head") == sealed_head and "lib/fix.dart" in (ts[0].get("files") or [])
              and not any(f.startswith(LEDGER_PATHS) for f in ts[0].get("files") or [])
              and ts[0].get("unexplained_files") == []
              and ts[0].get("patch_id") not in (None, b5seal.get("patch_id"))
              and ts[0].get("from_patch_id") == b5seal.get("patch_id")
              and cr.get("b5_seal") == b5seal and not cr.get("reseals"))
        # 고쳤다고 적었는데 수정 내용 지문이 그대로면(고친 커밋을 되돌렸다) 봉인하지 않는다 — 원장과 코드를 되돌려 다음 시험으로.
        keep, back_head = open(led, "rb").read(), head()
        w("lib/tmp_fix.dart", "const tmp = 1;\n")
        g("add", "-A")
        g("commit", "-qm", "고쳤다가")
        undone = head()
        g("rm", "-q", "lib/tmp_fix.dart")
        g("commit", "-qm", "되돌렸다")
        rc_u, out_u = run("add-triage", "fr-rule", "DEF3", "--detail", "빈 목록 문구가 다른 화면과 달라 어색하다",
                          "--how", "빈 목록 문구를 공용 상수로 맞춘다", "--impact", "L", "--difficulty", "L", "--time", "L",
                          "--status", "fixed", "--ref", undone)
        gate_ok()
        before = open(led, "rb").read()
        rc, out = run("set-gate", "fr-rule", "GREEN", "--log", "build/gate.log")
        check(f"fresh: 고쳤다고 적었는데 수정 내용 지문이 그대로인 초록을 봉인했다({rc_u}/{rc}): {out.strip()[-120:]}",
              rc_u == 0 and rc != 0 and "지문이 앞 봉인과 같다" in out and open(led, "rb").read() == before)
        g("reset", "-q", "--hard", back_head)
        with open(led, "wb") as fh:
            fh.write(keep)

        # 고친 항목 하나 더(누적) · 같은 구간에 무관한 변경이 섞인 봉인 — 막지는 못하고 설명되지 않는 파일로 남기고 알린다.
        w("lib/tag.dart", "const emptyListLabel = '비어 있어요';\n")
        g("add", "-A")
        g("commit", "-qm", "마무리 정리 DEF3")
        fix3 = head()
        w("lib/other.dart", "// 마무리 정리와 무관한 변경\n", "a")
        g("commit", "-qam", "무관한 변경")
        mixed_head = head()
        rc3, out3 = run("add-triage", "fr-rule", "DEF3", "--detail", "빈 목록 문구가 다른 화면과 달라 어색하다",
                        "--how", "빈 목록 문구를 공용 상수로 맞춘다", "--impact", "L", "--difficulty", "L", "--time", "L",
                        "--status", "fixed", "--ref", fix3)
        gate_ok()
        # 봉인 때도 근거를 다시 본다 — 적은 뒤 근거가 구간 밖을 가리키게 바뀌었으면(손 편집 등) 봉인하지 않는다.
        keep = open(led, "rb").read()
        st_ = json.loads(keep)
        for t_ in next(x for x in st_["cases"] if x["id"] == "fr-rule").get("triage") or []:
            if t_.get("id") == "TRI3":
                t_["ref"] = sealed_head
        with open(led, "w", encoding="utf-8") as fh:
            json.dump(st_, fh, ensure_ascii=False, indent=2)
        rc_x, out_x = run("set-gate", "fr-rule", "GREEN", "--log", "build/gate.log")
        check(f"fresh: 근거가 봉인 구간 밖을 가리키는 고친 항목을 봉인했다(rc={rc_x}): {out_x.strip()[-120:]}",
              rc_x != 0 and "봉인 구간" in out_x)
        with open(led, "wb") as fh:
            fh.write(keep)
        rc, out = run("set-gate", "fr-rule", "GREEN", "--log", "build/gate.log")
        ts = case("fr-rule").get("triage_seals") or []
        check(f"fresh: 두 번째 고친 항목의 기록이 막혔다(rc={rc3}): {out3.strip()[-120:]}", rc3 == 0)
        check(f"fresh: 고친 항목이 쌓인 두 번째 봉인이 틀렸다(rc={rc}): {out.strip()[-120:]} " + json.dumps(ts[-1:], ensure_ascii=False)[:200],
              rc == 0 and len(ts) == 2 and ts[-1].get("items") == ["TRI1", "TRI3"] and ts[-1].get("new_items") == ["TRI3"]
              and ts[-1].get("from_head") == tri_head and ts[-1].get("head") == mixed_head
              and {"lib/tag.dart", "lib/other.dart"} <= set(ts[-1].get("files") or []))
        check(f"fresh: 무관한 변경이 섞인 봉인이 그 파일을 «설명되지 않는 변경» 으로 남기고 알리지 않는다: "
              f"{ts[-1].get('unexplained_files') if ts else None} / {out.strip()[-160:]}",
              bool(ts) and ts[-1].get("unexplained_files") == ["lib/other.dart"] and "설명되지 않는 변경" in out)
        check(f"fresh: 두 번 봉인한 뒤에도 마무리 정리에 남은 것이 있다: {triage_problems(case('fr-rule'))}",
              not triage_problems(case("fr-rule")))
        w("lib/fix.dart", "// 마무리 정리와 상관없는 변경\n", "a")
        g("commit", "-qam", "상관없는 변경")
        gate_ok()
        before = open(led, "rb").read()
        rc, out = run("set-gate", "fr-rule", "GREEN", "--log", "build/gate.log")
        check(f"fresh: 마무리 정리 봉인 뒤 덮을 항목 없이 바뀐 수정 내용의 초록을 받았다(rc={rc}): {out.strip()[-120:]}",
              rc != 0 and "마무리 정리 봉인 뒤 수정 내용이 바뀌었다" in out and open(led, "rb").read() == before)
        keep = open(led, "rb").read()            # 이 모형 레포는 원장도 추적한다(앞 절의 add -A) — 코드만 되돌린다
        g("reset", "-q", "--hard", mixed_head)
        with open(led, "wb") as fh:
            fh.write(keep)
        check("fresh: 마무리 정리 봉인 그대로인 HEAD 에서 봉인 대조 경고가 나온다", drift(case("fr-rule")) is None)
        rep_rel = w("docs/designs/handoff/qa-cases/fr-rule/REPORT.md",
                    "# fr-rule — 현상\n## 1. 현상\n![지금](01_now.png) ![표시](01_now_annot.png) ![정상](02_ok.png)\n"
                    "## 2. 재현\n탭한다\n## 3. 원인\n`lib/fix.dart:6` 의 label 값이 틀렸다\n## 4. 수정\nlabel 을 고쳤다\n"
                    "## 5. 수정 전/후\n![후](11_after.png)\n## 6. 검증\n격리 검증자 2명 두 라운드\n"
                    f"## 7. 마무리 정리\n고친 것: 저장 버튼이 반 박자 늦게 켜진다 — 커밋 {tri_head[:9]}\n"
                    f"고친 것: 빈 목록 문구가 다른 화면과 다르다 — 커밋 {fix3[:9]}\n"
                    "남긴 것: 로그 태그가 다른 화면과 다르다 — 상세 «로그 태그가 다른 화면과 달라 검색이 안 된다» · "
                    "고치는 방법 «태그 상수를 공용 파일로 옮긴다» · 영향 L · 난이도 L · 시간 H\n"
                    "봉인 구간에 섞인 무관한 변경: lib/other.dart\n")
        run("add-evidence", "fr-rule", "--kind", "report", "--path", rep_rel)
        vr = subprocess.run([sys.executable, os.path.join(repo, vr_rel), "--case", "fr-rule", "--cases", led],
                            capture_output=True, text=True, timeout=120)
        rc, out = run("set-phase", "fr-rule", "B6", "pass")
        check(f"fresh: 마무리 정리를 마친 표지 케이스가 보고서 게이트·B6 통과를 못 넘는다({vr.returncode}/{rc}): "
              + " / ".join(l.strip() for l in (vr.stdout + vr.stderr).splitlines() if "✗" in l or "FAIL" in l)[:200]
              + out.strip()[-120:], vr.returncode == 0 and rc == 0)

        # 케이스 카드 문서에 관한 지적(add-triage --doc-card) — 카드만 바꾼
        #   커밋은 표지를 준 항목에만 고친 근거로 받고(ref_kind=card), 코드가 안 바뀌니 게이트 재봉인 대상이 아니다. 표지 없는 항목은
        #   지금처럼 거부하고(코드 지적을 문서 편집으로 닫는 길), 표지를 줘도 코드 커밋·다른 케이스 카드·남기는 항목은 받지 않는다.
        problem = seed("fr-card", rule=True)
        outs = stage4("fr-card", png("docs/designs/handoff/qa-cases/fr-card/11_after.png", "after-card"))
        for rnd_, mode in ((1, "device"), (2, "code_capture")):
            outs += [run("add-evidence", "fr-card", "--kind", "verifier", "--round", str(rnd_), "--verifier-id", v,
                         "--core", "yes", "--note", "핵심 현상 소멸 확인") for v in ("v1", "v2")]
            extra = (["--defer", "low: 케이스 카드의 SDK 줄 인용이 원인 절과 다르다",
                      "--defer", "low: 케이스 카드 기획서 대조 표에 바뀐 동작 줄이 없다"]
                     if rnd_ == 1 else ["--seen", "DEF1", "--seen", "DEF2"])
            outs.append(run("set-verify", "fr-card", "--round", str(rnd_), "--mode", mode, "--high", "0",
                            "--medium", "0", "--low", "2", *extra))
        outs.append(run("set-phase", "fr-card", "B5", "pass"))
        check("card: 카드 지적 시험 전제 — B4·두 라운드·B5 통과가 막혔다: "
              + "; ".join(o.strip()[-100:] for r, o in outs if r != 0),
              problem is None and all(r == 0 for r, _ in outs))
        g("add", "-A")                    # 원장 작업이 남긴 미커밋 파일을 먼저 커밋한다 — 아래 «다른 케이스 카드» 커밋에 섞이지 않게
        g("commit", "-qm", "B5 뒤 원장 정리")
        w("docs/project-guide/qa-cases/fr-rule/other_card.md", "## 다른 케이스 카드\n")
        g("add", "-A")
        g("commit", "-qm", "다른 케이스 카드")
        other_card = head()
        card_rel3 = w("docs/project-guide/qa-cases/fr-card/card_fix.md", "## 원인\nrecognizer.dart:778\n")
        g("add", "-A")
        g("commit", "-qm", "이 케이스 카드 고침")
        card_head = head()
        w("lib/card_code.dart", "// 코드 변경\n")
        g("add", "-A")
        g("commit", "-qm", "코드 커밋")
        code_head = head()
        AC = ("--detail", "케이스 카드의 SDK 줄 인용이 원인 절과 다르다", "--how", "카드의 인용 줄 번호를 원인 절과 맞춘다",
              "--impact", "L", "--difficulty", "L", "--time", "L")
        before = open(led, "rb").read()
        rc, out = run("add-triage", "fr-card", "DEF1", *AC, "--status", "fixed", "--ref", card_head)
        check(f"card: --doc-card 없이 카드만 바꾼 커밋을 고친 근거로 받았거나 --doc-card 안내가 없다(rc={rc}): {out.strip()[-120:]}",
              rc != 0 and "구간에 없다" in out and "--doc-card" in out and open(led, "rb").read() == before)
        for ref, label in ((code_head, "코드 커밋"), (other_card, "다른 케이스 카드 커밋"), ("lib/card_code.dart", "코드 파일")):
            rc, out = run("add-triage", "fr-card", "DEF1", *AC, "--status", "fixed", "--doc-card", "--ref", ref)
            check(f"card: --doc-card 가 {label} 를 카드 근거로 받았다(rc={rc}): {out.strip()[-120:]}",
                  rc != 0 and "카드 폴더" in out and open(led, "rb").read() == before)
        rc, out = run("add-triage", "fr-card", "DEF2", "--detail", "케이스 카드 기획서 대조 표에 바뀐 동작 줄이 없다",
                      "--how", "기획서 대조 표에 바뀐 동작 한 줄을 더한다", "--impact", "L", "--difficulty", "L", "--time", "H",
                      "--status", "reported", "--doc-card")
        check(f"card: 남기는 항목에 --doc-card 를 받았다(rc={rc}): {out.strip()[-120:]}",
              rc != 0 and "--status fixed" in out and open(led, "rb").read() == before)
        steps = [run("add-triage", "fr-card", "DEF1", *AC, "--status", "fixed", "--doc-card", "--ref", card_head),
                 run("add-triage", "fr-card", "DEF2", "--detail", "케이스 카드 기획서 대조 표에 바뀐 동작 줄이 없다",
                     "--how", "기획서 대조 표에 바뀐 동작 한 줄을 더한다", "--impact", "L", "--difficulty", "L", "--time", "L",
                     "--status", "fixed", "--doc-card", "--ref", card_rel3)]
        cc = case("fr-card")
        ti = {t.get("finding"): t for t in cc.get("triage") or []}
        d1 = next((d for d in cc["verify"].get("deferred") or [] if d.get("id") == "DEF1"), {})
        check("card: --doc-card 카드 근거(커밋·카드 파일)를 받지 않았다: " + "; ".join(o.strip()[-100:] for r, o in steps if r != 0),
              all(r == 0 for r, _ in steps))
        check(f"card: 카드 근거 항목의 기록이 틀렸다: {json.dumps(ti, ensure_ascii=False)[:240]}",
              ti.get("DEF1", {}).get("ref_kind") == "card" and ti.get("DEF1", {}).get("doc_card") is True
              and (ti.get("DEF1", {}).get("range") or {}).get("match") == "card"
              and ti.get("DEF2", {}).get("ref_kind") == "card" and ti.get("DEF2", {}).get("ref") == card_rel3
              and finding_status(d1) == "fixed" and (d1.get("resolved") or {}).get("ref_kind") == "card")
        check(f"card: 카드 근거 항목만 고쳤는데 게이트 재봉인을 요구한다: {triage_problems(cc)}",
              not triage_problems(cc) and not triage_unsealed(cc))
        rc, out = run("validate")
        check(f"card: 카드 근거 항목이 있는 원장이 validate 를 못 넘는다(rc={rc}): {out.strip()[-160:]}", rc == 0)
        keep = open(led, "rb").read()
        st_ = json.loads(keep)
        for t_ in next(x for x in st_["cases"] if x["id"] == "fr-card").get("triage") or []:
            if t_.get("finding") == "DEF1":
                t_.pop("doc_card", None)
        with open(led, "w", encoding="utf-8") as fh:
            json.dump(st_, fh, ensure_ascii=False, indent=2)
        rc, out = run("validate")
        check(f"card: 표지 없이 근거 종류만 card 인 손 편집을 validate 가 받았다(rc={rc}): {out.strip()[-160:]}",
              rc != 0 and "doc_card" in out)
        with open(led, "wb") as fh:
            fh.write(keep)
    except Exception as exc:          # 모형 레포 시험이 터지면 뒤 검사가 안 돈다 — 빨강으로 남긴다
        fails.append(f"fresh: 모형 레포 시험이 예외로 멈췄다: {exc!r}")
    finally:
        shutil.rmtree(sb, ignore_errors=True)


# ---------------------------------------------------------------- selftest — 회귀 태그 검사 (@Tags(['regression']))
def _selftest_regression_tag(check, fails):
    # 단위 판정 함수 check_dart_regression_tag
    check("회귀 태그 통과: 기본 싱글쿼트", check_dart_regression_tag("@Tags(['regression'])\nvoid main() {}")[0])
    check("회귀 태그 통과: 더블쿼트", check_dart_regression_tag('@Tags(["regression"])\nvoid main() {}')[0])
    check("회귀 태그 통과: 줄바꿈·공백", check_dart_regression_tag("@Tags([\n  'regression'\n])\nvoid main() {}")[0])
    check("회귀 태그 통과: 여러 태그 중 포함", check_dart_regression_tag("@Tags(['smoke', 'regression'])\nvoid main() {}")[0])
    check("회귀 태그 통과: 뒤에 위치한 regression", check_dart_regression_tag("@Tags(['foo', 'bar', 'regression'])\nvoid main() {}")[0])
    check("회귀 태그 거부: 태그 없음", not check_dart_regression_tag("void main() {}")[0])
    check("회귀 태그 거부: 개별 test 에만 태그", not check_dart_regression_tag("void main() {\n  test('a', tags: ['regression'], () {});\n}")[0])
    check("회귀 태그 거부: 한 줄 주석 안", not check_dart_regression_tag("// @Tags(['regression'])\nvoid main() {}")[0])
    check("회귀 태그 거부: 블록 주석 안", not check_dart_regression_tag("/*\n@Tags(['regression'])\n*/\nvoid main() {}")[0])
    check("회귀 태그 거부: 함수 본문 안", not check_dart_regression_tag("void main() {\n  @Tags(['regression'])\n}")[0])
    check("회귀 태그 거부: regression 누락", not check_dart_regression_tag("@Tags(['smoke'])\nvoid main() {}")[0])
    check("회귀 태그 거부: not_regression 오탐 방지", not check_dart_regression_tag("@Tags(['not_regression'])\nvoid main() {}")[0])
    check("회귀 태그 거부: 최상위 문자열 상수 안", not check_dart_regression_tag("const note = \"@Tags(['regression'])\";\nvoid main() {}")[0])
    check("회귀 태그 거부: import 뒤 문자열 안", not check_dart_regression_tag("import 'package:x/x.dart';\nfinal s = '@Tags([\"regression\"])';\nvoid main() {}")[0])

    # _check_regression_tags 통합 검사 (임시 디렉토리에서)
    sb = tempfile.mkdtemp(prefix="qa_case_tag_")
    global ROOT
    orig_root = ROOT
    try:
        test_dir = os.path.join(sb, "test")
        os.makedirs(test_dir, exist_ok=True)
        t_good = os.path.join(test_dir, "good_test.dart")
        with open(t_good, "w", encoding="utf-8") as fh:
            fh.write("@Tags(['regression'])\nvoid main() {}\n")
        t_bad = os.path.join(test_dir, "bad_test.dart")
        with open(t_bad, "w", encoding="utf-8") as fh:
            fh.write("// no tag\nvoid main() {}\n")

        ROOT = sb

        def try_check(c):
            try:
                _check_regression_tags(c)
                return True, ""
            except SystemExit as exc:
                return False, f"exit {exc.code}"

        c_ok = {"evidence": [{"kind": "test", "path": "test/good_test.dart"}]}
        c_no_test = {"evidence": []}
        c_not_exist = {"evidence": [{"kind": "test", "path": "test/non_exist.dart"}]}
        c_bad_tag = {"evidence": [{"kind": "test", "path": "test/bad_test.dart"}]}
        c_multi_with_bad = {"evidence": [{"kind": "test", "path": "test/good_test.dart"}, {"kind": "test", "path": "test/bad_test.dart"}]}
        c_multi_all_good = {"evidence": [{"kind": "test", "path": "test/good_test.dart"}, {"kind": "test", "path": "test/good_test.dart"}]}

        check("통과: 올바른 @Tags(['regression'])", try_check(c_ok)[0])
        check("거부: test 증거 없음", not try_check(c_no_test)[0])
        check("거부: test 파일 실재하지 않음", not try_check(c_not_exist)[0])
        check("거부: test 파일에 태그 없음", not try_check(c_bad_tag)[0])
        check("거부: 여러 test 중 하나라도 태그 누락", not try_check(c_multi_with_bad)[0])
        check("통과: 여러 test 모두 태그 있음", try_check(c_multi_all_good)[0])
    finally:
        ROOT = orig_root
        shutil.rmtree(sb, ignore_errors=True)


# ---------------------------------------------------------------- selftest — 다시 받는 대조 검토의 바뀐 항목
def _selftest_ac_delta(check, fails):
    """재검토 기준 — 두 번째 대조 검토부터 검토자는 `ac_trace.py delta` 가
    고른 항목만 새로 판정하고 나머지는 이월한다(.claude/skills/_shared/ac-trace.md «다시 받는 검토»). 바뀐 시험을 «그대로» 로
    내면 약해진 단언이 이월돼 아무도 다시 보지 않으므로, 바뀌는 자리마다 고르는지와 바뀌지 않으면 고르지 않는지를 둘 다 잰다."""
    import subprocess as _sp
    ac = load_ac_trace(ROOT)
    check("delta: 대조기를 불러와야", ac is not None and hasattr(ac, "delta"))
    if ac is None or not hasattr(ac, "delta"):
        return
    sb = tempfile.mkdtemp(prefix="qa_case_acdelta_")
    spec = "docs/project-guide/qa-cases/c1/case.md"

    def g(*args):
        return _sp.run(["git", "-C", sb, *args], capture_output=True, text=True).stdout.strip()

    def put(rel, body):
        p = os.path.join(sb, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(body)

    def commit(msg):
        g("add", "-A")
        g("commit", "-qm", msg, "--allow-empty")
        return g("rev-parse", "HEAD")

    card = ("## 기대 동작\n<!-- ac-prefix: DLT -->\n- DLT-01 · 하나는 1 이다\n- DLT-02 · 둘은 2 다\n"
            "- DLT-03 · 셋은 3 이다\n- DLT-04 · 넷은 4 다\n- DLT-05 · 화면이 밝다 (기기)\n\n## 다음\n")
    a_test = ("import 'helper.dart';\nimport 'package:x/x.dart';\n\nvoid main() {\n  setUp(() {});\n  group('묶음', () {\n"
              "    test('[DLT-01] 하나', () {\n      expect(one(), 1);\n    });\n\n"
              "    testWidgets('[DLT-02] 둘', (t) async {\n      expect(find.text('(['), findsNothing);\n    });\n  });\n}\n")
    b_test = ("void main() {\n  test('셋', () {\n    // 넷과 같은 값이다 [DLT-03]\n    expect(3, 3);\n  });\n"
              "  blocTest<A, B>(\n    r'[DLT-04] 넷 ${raw}',\n    build: () => make(\"${1 + (2)}\", '''\n여러 줄 )]}\n'''),\n  );\n}\n")
    try:
        g("init", "-q")
        g("config", "user.email", "t@t")
        g("config", "user.name", "t")
        put("README.md", "x\n")
        c_pre = commit("스펙 전")
        put(spec, card)
        put("test/a_test.dart", a_test)
        put("test/helper.dart", "int one() => 1;\n")
        put("test/b_test.dart", b_test)
        c0 = commit("c0")

        def run(head):
            return ac.delta(spec, sb, c0, head)

        r = run(commit("빈 커밋"))
        check(f"delta: 아무것도 안 바뀌면 다섯 항목 모두 이월이어야: {r}",
              not r["problems"] and r["unchanged"] == ["DLT-01", "DLT-02", "DLT-03", "DLT-04", "DLT-05"]
              and not r["changed"] and not r["context"] and not r["added"])
        u, out, whole = ac._test_units(a_test, "DLT")
        check(f"delta: 시험 단위는 태그 단 시험 호출 하나씩이어야(괄호·대괄호가 든 문자열을 건너뛴다): {sorted(u)} · {whole}",
              sorted(u) == ["DLT-01", "DLT-02"] and not whole and u["DLT-01"][0].startswith("test(")
              and u["DLT-02"][0].startswith("testWidgets(") and "setUp" in out and "[DLT-" not in out)
        u, _out, whole = ac._test_units(b_test, "DLT")
        check(f"delta: 원시 문자열·보간·세 겹 따옴표를 지나 blocTest 를 단위로, 주석 태그는 감싼 시험을 단위로 잡아야: {sorted(u)} · {whole}",
              sorted(u) == ["DLT-03", "DLT-04"] and not whole and u["DLT-04"][0].startswith("blocTest<A, B>(")
              and u["DLT-03"][0].startswith("test('셋'"))
        check("delta: 해석하지 못하는 파일은 그 ID 를 파일 전체로 봐야",
              ac._test_units("void main() { test('[DLT-01] a', () {\n", "DLT")[2] == {"DLT-01"})

        g("reset", "-q", "--hard", c0)
        put("test/a_test.dart", a_test.replace("expect(one(), 1);", "expect(one(), isNotNull);"))
        r = run(commit("DLT-01 시험 본문"))
        check(f"delta: 한 시험의 본문이 바뀌면 그 항목만 새로 판정이어야: {r['changed']} · {r['unchanged']}",
              list(r["changed"]) == ["DLT-01"] and "DLT-02" in r["unchanged"] and r["changed_files"] == ["test/a_test.dart"])

        g("reset", "-q", "--hard", c0)
        put("test/helper.dart", "int one() => 2 - 1;\n")
        r = run(commit("도우미"))
        check(f"delta: 부르는 도우미가 바뀌면 그 파일의 항목은 주변만 바뀜이어야: {r['context']} · {r['changed']}",
              sorted(r["context"]) == ["DLT-01", "DLT-02"] and not r["changed"]
              and "DLT-03" in r["unchanged"] and r["changed_files"] == ["test/helper.dart"])

        g("reset", "-q", "--hard", c0)
        put("test/a_test.dart", a_test.replace("setUp(() {});", "setUp(() { seed = 9; });"))
        r = run(commit("시험 밖 본문"))
        check(f"delta: 같은 파일의 시험 밖 본문이 바뀌면 그 파일의 항목은 주변만 바뀜이어야: {r['context']}",
              sorted(r["context"]) == ["DLT-01", "DLT-02"] and not r["changed"])

        g("reset", "-q", "--hard", c0)
        put("test/a_test.dart", a_test.replace("  });\n}\n", "\n    test('[DLT-01] 하나 더', () {\n      expect(1, 1);\n"
                                                             "    });\n  });\n}\n"))
        r = run(commit("태그 단 시험 더함"))
        check(f"delta: 태그 단 시험을 더하면 그 항목만 바뀜이고 빈 줄 때문에 옆 항목을 건드리지 않아야: {r['changed']} · {r['context']}",
              list(r["changed"]) == ["DLT-01"] and not r["context"] and "DLT-02" in r["unchanged"])

        g("reset", "-q", "--hard", c0)
        put("test/a_test.dart", a_test.replace("    testWidgets('[DLT-02] 둘', (t) async {\n      expect(find.text('(['), "
                                               "findsNothing);\n    });\n", ""))
        r = run(commit("태그 단 시험 지움"))
        check(f"delta: 태그 단 시험을 지우면 그 항목은 바뀜이어야(검사 대상 삭제): {r['changed']}",
              "DLT-02" in r["changed"] and "DLT-02" not in r["unchanged"])

        g("reset", "-q", "--hard", c0)
        put("test/b_test.dart", b_test.replace("expect(3, 3);", "expect(3, isPositive);"))
        r = run(commit("주석 태그를 감싼 시험"))
        check(f"delta: 주석 태그를 감싼 시험이 바뀌면 그 항목은 바뀜이어야: {r['changed']}",
              list(r["changed"]) == ["DLT-03"] and "DLT-04" in r["unchanged"])

        g("reset", "-q", "--hard", c0)
        put(spec, card.replace("둘은 2 다", "둘은 2 이고 짝수다").replace("- DLT-05 · 화면이 밝다 (기기)", "- DLT-05 · 화면이 밝다"))
        r = run(commit("조건 문장"))
        check(f"delta: 조건 문장이나 (기기) 표시가 바뀌면 그 항목은 바뀜이어야: {r['changed']}",
              sorted(r["changed"]) == ["DLT-02", "DLT-05"] and r["changed"]["DLT-02"] == ["조건 문장"])

        g("reset", "-q", "--hard", c0)
        put(spec, card.replace("- DLT-04 · 넷은 4 다\n", "").replace("(기기)\n", "(기기)\n- DLT-06 · 여섯은 6 이다\n"))
        put("test/b_test.dart", b_test.replace("[DLT-04]", "[DLT-06]"))
        r = run(commit("항목 더하고 빼기"))
        check(f"delta: 새 항목과 지운 항목을 따로 내야: {r['added']} · {r['removed']}",
              r["added"] == ["DLT-06"] and r["removed"] == ["DLT-04"] and "DLT-04" not in r["unchanged"])

        r = ac.delta(spec, sb, "없는커밋", "HEAD")
        check("delta: 없는 커밋은 통과가 아니라 거부여야", bool(r["problems"]))
        r = ac.delta(spec, sb, c_pre, c0)
        check(f"delta: 앞 커밋에 스펙이 없으면 모두 새 항목이어야: {r}",
              not r["problems"] and r["added"] == ["DLT-01", "DLT-02", "DLT-03", "DLT-04", "DLT-05"]
              and not r["unchanged"] and r["notes"])
    finally:
        shutil.rmtree(sb, ignore_errors=True)


# ---------------------------------------------------------------- selftest — B5 라운드당 격리 검증자 2명
def _selftest_two_verifiers(check, fails):
    """검증자 2명 규칙을 원장의 승인·거부 동작으로 확인한다.

    상수 값을 직접 비교하지 않는다. 라운드마다 2명이 돈 케이스는 통과하고 1명뿐인 라운드는 거부되는지, 옛 원장처럼
    3명이 적힌 라운드는 그대로 지나는지를 순수 검사와 CLI 양쪽에서 본다. 그래서 REQUIRED_VERIFIERS 를 1 이나 3 으로
    바꾸면 여기가 빨개진다. 사람이 케이스 하나를 3명으로 더 엄하게 정하는 길(MAX_VERIFIERS)도 같이 본다.
    위쪽의 다른 정족수 검사는 인원을 상수에서 읽으므로 값이 바뀌어도 초록이다 — 값은 여기 한 곳에서만 잠근다.
    """
    def errs_of(c):
        return validate({"schema_version": SCHEMA_VERSION, "cases": [c]})

    def panel(c, by_round):
        """라운드마다 verifier 표를 주어진 id 로 바꾼다. 이력의 인원 칸도 격리 검증자 수로 맞춘다."""
        c["evidence"] = [e for e in c["evidence"] if e["kind"] != "verifier"] + [
            {"kind": "verifier", "at": "x", "note": "", "round": r, "verifier_id": vid, "core": "yes"}
            for r, ids in sorted(by_round.items()) for vid in ids]
        for h in verify_history(c):
            if h.get("round") in by_round:
                h["verifiers"] = len([v for v in by_round[h["round"]] if not is_codex_vote({"verifier_id": v})])
        return c

    # ── 새 케이스(표지) — B5 라운드마다 센다
    two = panel(_ok_new_case(), {1: ["v1", "v2"], 2: ["v1", "v2"]})
    check("2명: 라운드마다 격리 검증자 2명이 돈 새 케이스의 B5 통과를 거부했다: " + "; ".join(errs_of(two)),
          not errs_of(two))
    for rnd in (1, 2):
        by = {1: ["v1", "v2"], 2: ["v1", "v2"]}
        by[rnd] = ["v1"]
        check(f"2명: 라운드 {rnd} 에 격리 검증자 1명뿐인 새 케이스를 받았다",
              any(f"B5 라운드 {rnd} 의 격리 검증자 증거가 1명이다(≥2;" in e for e in errs_of(panel(_ok_new_case(), by))))
    cx = panel(_ok_new_case(), {1: ["v1", "v2"], 2: ["v1", "codex"]})
    check("2명: 둘째 자리를 Codex 표로 채운 새 케이스를 받았다",
          any("B5 라운드 2 의 격리 검증자 증거가 1명이다(≥2;" in e for e in errs_of(cx)))
    check("2명: 옛 원장처럼 라운드마다 3명이 적힌 새 케이스를 거부했다: " + "; ".join(errs_of(_ok_new_case())),
          not errs_of(_ok_new_case()))

    # ── 옛 케이스(표지 없음) — 마지막 라운드에서 센다. 인원은 새 케이스와 같은 상수다.
    old2 = panel(_ok_case(), {2: ["v1", "v2"]})
    check("2명: 마지막 라운드 검증자 2명인 옛 케이스의 B5 통과를 거부했다: " + "; ".join(errs_of(old2)),
          not errs_of(old2))
    check("2명: 마지막 라운드 검증자 1명인 옛 케이스를 받았다",
          any("마지막 라운드 서로 다른 검증자가 1명이다(≥2)" in e for e in errs_of(panel(_ok_case(), {2: ["v1"]}))))
    check("2명: 옛 원장처럼 마지막 라운드 3명인 옛 케이스를 거부했다: " + "; ".join(errs_of(_ok_case())),
          not errs_of(_ok_case()))

    # ── 라우터가 다음 B5 라운드에 몇 명을 띄우라고 안내하나
    nxt = panel(copy.deepcopy(_ok_new_case()), {1: ["v1", "v2"]})
    _touch(nxt, "B5", "wip")
    _touch(nxt, "B6", "unknown")
    nxt["verify"].update(rounds=1, rounds_b5=1, clean_streak=1)
    nxt["verify"]["history"] = nxt["verify"]["history"][:1]
    _r = route_case(nxt)
    check(f"2명: 라우터가 다음 B5 라운드를 «격리 검증자 증거 2명 이상» 으로 안내하지 않는다: {_r}",
          _r[0] == "ACTION" and _r[1][0] == "B5" and "격리 검증자 증거 2명 이상" in _r[1][2])

    # ── 승인 인원의 상한은 기본 인원(2)이 아니라 MAX_VERIFIERS(3)다 — 기록 모양 검사
    def pol(minimum):
        x = copy.deepcopy(_ok_new_case())
        x["verify_policy"] = {"minimum": minimum, "allow_codex": False, "from_round": 1,
                              "approval": "사용자: 이 케이스는 인원을 따로 정한다", "approved_at": now(), "rounds_done": 0}
        return verification_policy_errors(x)

    def ovr(minimum):
        return verification_override_errors({"verify_override": {"who": "사용자: 답 원문", "why": "더 엄하게 본다",
                                                                 "min_verifiers": minimum}})

    check("2명: 기본보다 엄한 3명 승인 기록을 모양 오류로 거부했다: " + "; ".join(pol(3)), not pol(3))
    check("2명: 상한을 넘는 4명 승인 기록을 받았다", any("정수 1..3" in e for e in pol(4)))
    check("2명: 기본보다 엄한 3명 override 기록을 모양 오류로 거부했다: " + "; ".join(ovr(3)), not ovr(3))
    check("2명: 상한을 넘는 4명 override 기록을 받았다", any("정수 1..3" in e for e in ovr(4)))

    # ── CLI 그대로 — 파서·명령·validate·저장이 같은 수를 쓰나
    sb = tempfile.mkdtemp(prefix="qa_case_two_verifiers_")
    try:
        statef = os.path.join(sb, "cases.json")

        def run(*argv):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                try:
                    main(["--file", statef, *argv])
                    rc = 0
                except SystemExit as ex:
                    rc = ex.code if isinstance(ex.code, int) else 1
                except Exception as ex:          # 배선이 빠지면 여기로 온다 — 거부와 같은 칸에 담지 않는다
                    return -1, f"CRASH {ex!r}"
            return rc, buf.getvalue()

        def seed():
            """B4 pass · B5 wip · 라운드 1(기기, 격리 검증자 A·B) 끝 — 라운드 2 를 적을 차례인 새 케이스."""
            c = panel(copy.deepcopy(_ok_new_case()), {1: ["A", "B"]})
            c["id"] = "two"
            _touch(c, "B5", "wip")
            _touch(c, "B6", "unknown")
            c["verify"].update(rounds=1, rounds_b5=1, clean_streak=1)
            c["verify"]["history"] = c["verify"]["history"][:1]
            save({"schema_version": SCHEMA_VERSION, "cases": [c]}, statef)

        def vote(*ids):
            for v in ids:
                run("add-evidence", "two", "--kind", "verifier", "--round", "2", "--verifier-id", v,
                    "--core", "yes", "--note", "핵심 현상 소멸 확인")

        def round2():
            return run("set-verify", "two", "--round", "2", "--mode", "code_capture", "--high", "0")

        def case():
            return json.load(open(statef, encoding="utf-8"))["cases"][0]

        seed()
        vote("A", "B")
        rc, out = round2()
        check(f"2명: CLI 가 격리 검증자 2명이 돈 B5 라운드를 거부했다(rc={rc}): {out.strip()[-160:]}", rc == 0)
        rc, out = run("set-phase", "two", "B5", "pass")
        check(f"2명: CLI 가 라운드마다 2명이 돈 케이스의 B5 통과를 거부했다(rc={rc}): {out.strip()[-160:]}", rc == 0)
        seed()
        vote("A")
        rc, out = round2()
        check(f"2명: CLI 가 격리 검증자 1명뿐인 B5 라운드를 그 이유로 거부하지 않는다(rc={rc}): {out.strip()[-160:]}",
              rc not in (0, -1) and "격리 검증자 증거 2명 이상이 먼저 걸려야" in out and "라운드 2 는 1명이다" in out)
        check("  거부된 set-verify 가 라운드를 늘렸다", case()["verify"]["rounds"] == 1)

        # 사람이 케이스 하나를 더 엄하게 — 3명 승인은 받고, 그 케이스의 2명 라운드는 거부한다
        seed()
        rc, out = run("verify-policy", "two", "--minimum", "3", "--from-round", "2",
                      "--approval", "사용자: 이 케이스는 3명으로 본다")
        check(f"2명: 기본보다 엄한 승인(--minimum 3)을 거부했다(rc={rc}): {out.strip()[-160:]}", rc == 0)
        vote("A", "B")
        rc, out = round2()
        check(f"2명: 3명 승인 케이스가 2명 라운드를 받았다(rc={rc})",
              rc not in (0, -1) and "격리 검증자 증거 3명 이상이 먼저 걸려야" in out)
        vote("C")
        rc, out = round2()
        check(f"2명: 3명 승인 케이스가 3명 라운드를 거부했다(rc={rc}): {out.strip()[-160:]}", rc == 0)
        seed()
        rc, out = run("verify-policy", "two", "--minimum", "4", "--from-round", "2", "--approval", "사용자: 4명")
        check(f"2명: 상한을 넘는 승인(--minimum 4)을 받았다(rc={rc})", rc not in (0, -1) and "verify_policy" not in case())
        seed()
        rc, out = run("verify-override", "two", "--who", "사용자: 이 케이스는 3명", "--why", "더 엄하게 본다",
                      "--min-verifiers", "3")
        check(f"2명: 기본보다 엄한 override(--min-verifiers 3)를 거부했다(rc={rc}): {out.strip()[-160:]}",
              rc == 0 and (case().get("verify_override") or {}).get("min_verifiers") == 3)
        seed()
        rc, out = run("verify-override", "two", "--who", "사용자: 4명", "--why", "더 엄하게 본다", "--min-verifiers", "4")
        check(f"2명: 상한을 넘는 override(--min-verifiers 4)를 받았다(rc={rc})",
              rc not in (0, -1) and "verify_override" not in case())
    except Exception as exc:          # CLI 시험이 터지면 뒤 검사가 안 돈다 — 빨강으로 남긴다
        fails.append(f"2명: CLI 시험이 예외로 멈췄다: {exc!r}")
    finally:
        shutil.rmtree(sb, ignore_errors=True)


# ---------------------------------------------------------------- selftest — 검증 정책 표지
def _rule_case(cid="vr-1"):
    """검증 정책 표지 케이스 — B4 통과 · B5·B6 미착수 · 라운드 0. `_fresh_case` 에 `new` 가 붙이는 나머지 표지를 더했다.
    봉인 지문(source_digest)은 비워 git 없이도 CLI 가 돌게 한다(git 이 필요한 갈래는 `_selftest_freshness` 의 모형 레포가 본다)."""
    c = _fresh_case(cid)
    c["metrics_rev"], c["cause_layer"], c["closed_at"] = METRICS_REV, "ui", None
    c["findings_rev"], c["verify_rule"] = FINDINGS_REV, VERIFY_RULE
    c["verify"] = {"rounds": 0, "clean_streak": 0, "open_medium": 0, "open_low": 0, "deferred": [], "history": []}
    c["evidence"] = [e for e in c["evidence"] if e["kind"] != "verifier"]
    c["source_digest"] = None
    return c


def _selftest_verify_rule(check, fails):
    """검증 정책(정본 `.claude/agents/isolated-adversarial-verifier.md` «라운드·종료·마무리 정리»)을 결과로 잠근다.

    표지 케이스: 2라운드 깨끗 → 통과 · 1라운드 HIGH 뒤 2라운드 깨끗 → 통과 · 2라운드 HIGH → 3라운드 · 3라운드 HIGH → STOP(원인
    분석) · 분석 기록 → 4라운드 · 4라운드 HIGH → STOP(사용자 보고) · 마무리 정리 개수·1:1·고쳐야 하는 항목·게이트 재초록.
    표지 없는 케이스: 같은 입력이 지금 규칙대로 간다(3라운드 STOP 은 verify-close 안내 · 정독 라운드 · 마무리 정리 없음).
    검사는 상수 값이 아니라 받고 거부하는 결과를 본다 — 규칙 줄을 지우거나 뒤집으면 양성·음성 가운데 하나가 빨개진다.
    """
    me = os.path.relpath(os.path.abspath(__file__), ROOT)      # 실재하는 파일:라인 근거 · 고친 근거(path)로 쓴다
    cause_ok = f"{me}:10 에서 같은 상태를 두 군데가 따로 들고 있어 매번 한쪽만 고쳐졌다"

    def errs(c, *more):
        return validate({"schema_version": SCHEMA_VERSION, "cases": [c, *more]})

    def i14(c, *more):
        return [e for e in errs(c, *more) if "I-14" in e]

    # ── 마무리 정리 판정(순수) — 종합 등급 LOW(합 3~4)만 고친다. 경계는 4(고침)와 5(보고)다 ─────────────────
    G = {"L": "L", "M": "M", "H": "H"}

    def tri(i, d, t):
        return {"impact": G[i], "difficulty": G[d], "time": G[t]}

    for g, want in ((("L", "L", "L"), True), (("L", "L", "M"), True), (("L", "M", "L"), True), (("M", "L", "L"), True),
                    (("L", "L", "H"), False), (("H", "L", "L"), False), (("L", "M", "M"), False),
                    (("M", "M", "M"), False), (("H", "H", "H"), False)):
        check(f"규칙: 마무리 정리 판정이 {g}(합 {sum(TRIAGE_SCORE[x] for x in g)}) 를 "
              f"{'고칠' if want else '보고할'} 항목으로 안 본다", triage_must_fix(tri(*g)) is want)
    check("규칙: 종합 등급 경계(합 4=L · 5=M · 6=M · 7=H)가 틀렸다",
          [triage_overall(tri(*g)) for g in (("L", "L", "M"), ("L", "L", "H"), ("M", "M", "M"), ("H", "M", "M"))]
          == ["L", "M", "M", "H"])
    check("규칙: 기준을 all_low 로 바꾸면 (L,L,M) 은 보고 · (L,L,L) 은 고침이어야 한다",
          triage_must_fix(tri("L", "L", "M"), "all_low") is False and triage_must_fix(tri("L", "L", "L"), "all_low") is True)
    check("규칙: 기준을 any_low 로 바꾸면 (L,H,H) 는 고침 · (M,M,M) 은 보고여야 한다",
          triage_must_fix(tri("L", "H", "H"), "any_low") is True and triage_must_fix(tri("M", "M", "M"), "any_low") is False)
    for bad, label in (({"impact": "L", "difficulty": "L", "time": "X"}, "모르는 등급"), (tri("L", "L", "L"), "모르는 기준")):
        try:
            triage_must_fix(bad, None if label == "모르는 등급" else "느낌")
            raised = False
        except ValueError:
            raised = True
        check(f"규칙: 마무리 정리 판정이 {label} 를 조용히 받았다(ValueError 여야 한다)", raised)

    # ── CLI(임시 원장) — git 없이 도는 쓰기 명령만 탄다 ──────────────────────────────────────────────
    sb = tempfile.mkdtemp(prefix="qa_case_verify_rule_")
    real_range = globals()["triage_range"]
    # 임시 원장 시험에는 git 구간이 없다 — 봉인 구간을 «이 파일 하나가 바뀐 구간» 으로 대신한다. 실제 git 구간 판정은
    #   `_selftest_freshness` 의 모형 레포가 본다(구간 밖 커밋 · 구간에서 안 바뀐 파일 · 누적 봉인 · 무관 변경).
    fake_range = [[me]]
    globals()["triage_range"] = lambda c, root=ROOT, to=None: ("a" * 40, "c" * 40, {"c" * 40}, list(fake_range[0]), None)
    try:
        statef = os.path.join(sb, "cases.json")

        def run(*argv):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                try:
                    main(["--file", statef, *argv])
                    rc = 0
                except SystemExit as ex:
                    rc = ex.code if isinstance(ex.code, int) else 1
                except Exception as ex:          # 배선이 빠지면 여기로 온다 — 거부와 같은 칸에 담지 않는다
                    return -1, f"CRASH {ex!r}"
            return rc, buf.getvalue()

        def seed(*cs):
            save({"schema_version": SCHEMA_VERSION, "cases": [copy.deepcopy(x) for x in cs]}, statef)

        def case(cid):
            return next(x for x in json.load(open(statef, encoding="utf-8"))["cases"] if x["id"] == cid)

        def edit(cid, fn):
            st = json.load(open(statef, encoding="utf-8"))
            fn(next(x for x in st["cases"] if x["id"] == cid))
            save(st, statef)

        def vote(cid, rnd, cores=("yes", "yes"), start=1):
            def f(c):
                for i, core in enumerate(cores, start):
                    c["evidence"].append({"kind": "verifier", "at": "x", "note": "", "round": rnd, "verifier_id": f"v{i}",
                                          "core": core, "fix": _selftest_fix(), "epoch": fix_epoch(c)})
            edit(cid, f)

        def refix(cid):
            """HIGH 를 고친 뒤 — 지금 회차의 수정 후 캡처·결합된 게이트를 걸고 B4 를 다시 통과시킨다."""
            def f(c):
                ep = fix_epoch(c)
                c["evidence"] += [
                    {"kind": "after_capture", "at": "x", "note": "", "path": f"c{ep}.png", "sha256": f"C{ep}",
                     "epoch": ep, "fix": _selftest_fix()},
                    {"kind": "gate", "at": "x", "note": "", "path": f"g{ep}.log", "sha256": f"G{ep}", "epoch": ep,
                     "bind": {"gate": {"job": "901", "sha": "a" * 40, "scope": "full", "source": "qa-batch-gate-job"}}}]
                c["gate"] = "GREEN"
                _touch(c, "B4", "pass")
            edit(cid, f)

        def rnd(cid, r, mode, high=0, *extra, cores=("yes", "yes")):
            vote(cid, r, cores)
            fb = ["--found-by", f"verifier={high}"] if high else []
            return run("set-verify", cid, "--round", str(r), "--mode", mode, "--high", str(high), *fb, *extra)

        def route_of(cid):
            return route_case(case(cid))

        def legacy(c):
            c = copy.deepcopy(c)
            c.pop("verify_rule")
            return c

        # ── 2라운드 깨끗 → 통과 ─────────────────────────────────────────────────────────────────
        seed(_rule_case("r1"))
        rc1, o1 = rnd("r1", 1, "device")
        r_mid = route_of("r1")
        rc2, o2 = rnd("r1", 2, "code_capture")
        c = case("r1")
        check(f"규칙: 2라운드 깨끗한 표지 케이스의 라운드 기록이 거부됐다({rc1}/{rc2}): {(o1 + o2).strip()[-160:]}",
              rc1 == 0 and rc2 == 0)
        check(f"규칙: 1라운드만 깨끗한데 통과로 안내했다: {r_mid}", r_mid[0] == "ACTION" and "B5 pass" not in str(r_mid))
        check(f"규칙: 2라운드 깨끗한 표지 케이스가 통과 조건을 못 채웠다: {b5_pass_problems(c) + b5_verifier_problems(c)}",
              not b5_pass_problems(c) and not b5_verifier_problems(c))
        check(f"규칙: 2라운드 깨끗한 표지 케이스를 B5 통과로 안내하지 않는다: {route_of('r1')}",
              route_of("r1")[0] == "ACTION" and "B5 pass" in route_of("r1")[1][2])
        r1_done = copy.deepcopy(c)
        p = copy.deepcopy(c)
        _touch(p, "B5", "pass")
        check("규칙: 2라운드 깨끗한 표지 케이스의 B5 통과를 I-3·I-14 가 거부했다: "
              + "; ".join(e for e in errs(p) if "I-3" in e or "I-14" in e),
              not [e for e in errs(p) if "I-3" in e or "I-14" in e])

        # ── 1라운드 HIGH · 2라운드 깨끗 → 통과(고친 뒤 라운드는 기기) ──────────────────────────────────
        seed(_rule_case("r2"), legacy(_rule_case("r2-old")))
        for cid in ("r2", "r2-old"):
            rnd(cid, 1, "device", 1)
            refix(cid)
        rc, out = rnd("r2", 2, "code_capture")
        check(f"규칙: 표지 케이스가 HIGH 를 고친 뒤 라운드를 정독으로 받았다(rc={rc})",
              rc not in (0, -1) and "실빌드 기기" in out and case("r2")["verify"]["rounds"] == 1)
        rc, out = rnd("r2-old", 2, "code_capture")
        check(f"규칙: 표지 없는 케이스의 고친 뒤 정독 라운드를 막았다 — 지금 규칙이 바뀌었다(rc={rc}): {out.strip()[-120:]}",
              rc == 0)
        edit("r2", lambda c: c.update(evidence=[e for e in c["evidence"]
                                                if not (e["kind"] == "verifier" and e.get("round") == 2)]))
        rc, out = rnd("r2", 2, "device")
        c = case("r2")
        check(f"규칙: 1라운드 HIGH · 2라운드 깨끗(기기) 표지 케이스가 통과 조건을 못 채웠다(rc={rc}): "
              f"{b5_pass_problems(c)} {out.strip()[-100:]}", rc == 0 and not b5_pass_problems(c) and not b5_verifier_problems(c))

        # ── 검증 시작 조건 — HIGH 뒤 고치고 게이트를 다시 초록으로 만들기 전에는 B5 라운드를 적지 않는다 ──
        seed(_rule_case("g0"), legacy(_rule_case("g0-old")))
        for cid in ("g0", "g0-old"):
            rnd(cid, 1, "device", 1)
        rc, out = rnd("g0", 2, "device")
        check(f"규칙: 게이트 초록·B4 통과 전에 B5 라운드를 받았다(rc={rc}): {out.strip()[-120:]}",
              rc not in (0, -1) and "검증 시작 조건" in out and case("g0")["verify"]["rounds"] == 1)
        edit("g0", lambda c: c.update(evidence=[e for e in c["evidence"]
                                                if not (e["kind"] == "verifier" and e.get("round") == 2)]))
        refix("g0")
        rc, out = rnd("g0", 2, "device")
        check(f"규칙: 고치고 게이트를 다시 초록으로 만든 뒤의 B5 라운드가 거부됐다(rc={rc}): {out.strip()[-120:]}", rc == 0)
        rc, out = rnd("g0-old", 2, "device")
        check(f"규칙: 표지 없는 케이스에 검증 시작 조건을 소급했다(rc={rc}): {out.strip()[-120:]}", rc == 0)

        # ── 라운드마다 격리 검증자 2명 ────────────────────────────────────────────────────────────
        seed(_rule_case("one"))
        rc, out = rnd("one", 1, "device", 0, cores=("yes",))
        check(f"규칙: 표지 케이스가 격리 검증자 1명뿐인 B5 라운드를 받았다(rc={rc})",
              rc not in (0, -1) and "2명 이상" in out and case("one")["verify"]["rounds"] == 0)
        vote("one", 1, ("yes",), start=2)
        rc, out = run("set-verify", "one", "--round", "1", "--mode", "device", "--high", "0")
        check(f"규칙: 표지 케이스가 두 번째 격리 검증자 표를 건 라운드를 거부했다(rc={rc}): {out.strip()[-120:]}", rc == 0)

        # ── 한 명만 결함이라고 해도 결함(동수=결함) ───────────────────────────────────────────────
        seed(_rule_case("sp"), legacy(_rule_case("sp-old")))
        rc, out = rnd("sp", 1, "device", 0, cores=("yes", "no"))
        # 입력 단계(set-verify)가 먼저 막고 «HIGH 로 적어라» 를 안내한다. validate(I-14)는 그 뒤의 안전망이다 — 아래에서 따로 본다.
        check(f"규칙: 표지 케이스가 한 명이 «남았다» 고 한 라운드를 HIGH 0 으로 받았거나 입력 단계에서 막지 않았다(rc={rc})",
              rc not in (0, -1) and "--high 를 1 이상으로" in out and case("sp")["verify"]["rounds"] == 0)
        rc, out = run("set-verify", "sp", "--round", "1", "--mode", "device", "--high", "1", "--found-by", "verifier=1")
        check(f"규칙: 그 라운드를 HIGH 1 로 적는 길이 막혔다(rc={rc}): {out.strip()[-120:]}", rc == 0)
        rc, out = rnd("sp-old", 1, "device", 0, cores=("yes", "no"))
        check(f"규칙: 표지 없는 케이스의 HIGH 0 · 핵심 판정 갈림 라운드를 막았다 — 지금 규칙이 바뀌었다(rc={rc})", rc == 0)
        bad = copy.deepcopy(r1_done)
        for e in bad["evidence"]:
            if e["kind"] == "verifier" and e.get("round") == 2 and e["verifier_id"] == "v2":
                e["core"] = "unsure"
        check("규칙: HIGH 0 으로 적힌 표지 케이스 라운드의 unsure 표를 validate 가 못 잡는다",
              any("동수=결함" in e for e in i14(bad)))
        check("규칙: 표지 없는 케이스에 동수=결함 검사를 소급했다", not i14(legacy(bad)))

        # ── 2라운드 HIGH → 3라운드 · 3라운드 깨끗 → 통과 ───────────────────────────────────────────
        seed(_rule_case("r3"))
        rnd("r3", 1, "device")
        rnd("r3", 2, "code_capture", 1)
        r_after2 = route_of("r3")
        refix("r3")
        r_need3 = route_of("r3")
        rc_an, out_an = run("ack-analysis", "r3", "--by", "iso-A", "--cause", cause_ok, "--policy-conflict", "no")
        rc, out = rnd("r3", 3, "device")
        c = case("r3")
        check(f"규칙: 2라운드 HIGH 뒤 STOP 했다(3라운드로 가야 한다): {r_after2}",
              r_after2[0] == "ACTION" and r_after2[1][0] == "B4")
        check(f"규칙: 2라운드 HIGH 를 고친 뒤 3라운드를 안내하지 않는다: {r_need3}",
              r_need3[0] == "ACTION" and r_need3[1][0] == "B5" and "B5 라운드 3" in r_need3[1][2])
        check(f"규칙: 3라운드 전에 원인 분석을 받았다(rc={rc_an})", rc_an not in (0, -1) and not c.get("b5_analyses"))
        check(f"규칙: 2라운드 HIGH 뒤 3라운드 깨끗한 표지 케이스가 통과하지 못했다(rc={rc}): {b5_pass_problems(c)} "
              f"{route_of('r3')}", rc == 0 and not b5_pass_problems(c) and "B5 pass" in str(route_of("r3")))

        # ── 3라운드 HIGH → STOP(원인 분석) · 분석 기록 → 4라운드 ─────────────────────────────────────
        def to_r3_high(cid, old=False):
            seed(legacy(_rule_case(cid)) if old else _rule_case(cid))
            rnd(cid, 1, "device")
            rnd(cid, 2, "code_capture", 1)
            refix(cid)
            rnd(cid, 3, "device", 1)

        to_r3_high("r4")
        snap3 = copy.deepcopy(case("r4"))          # 3라운드 HIGH 직후(B4 가 다시 wip) — 정책 충돌 갈래가 여기서 시작한다
        r_stop = route_of("r4")
        check(f"규칙: 3라운드에도 HIGH 인 표지 케이스가 원인 분석 STOP 이 아니다: {r_stop}",
              r_stop[0] == "STOP" and "ack-analysis" in r_stop[1] and "add-block" in r_stop[1]
              and "정책 충돌" in r_stop[1])
        refix("r4")
        check(f"규칙: 고쳐도 원인 분석 없이는 STOP 이 풀렸다: {route_of('r4')}", route_of("r4")[0] == "STOP")
        rc, out = rnd("r4", 4, "device")
        check(f"규칙: 원인 분석 없이 4라운드를 받았다(rc={rc})",
              rc not in (0, -1) and "ack-analysis" in out and case("r4")["verify"]["rounds"] == 3)
        edit("r4", lambda c: c.update(evidence=[e for e in c["evidence"]
                                                if not (e["kind"] == "verifier" and e.get("round") == 4)]))
        rc, out = run("verify-close", "r4", "--who", "사용자: 닫자", "--why", "R1 클린 · R2 HIGH 고침 · R3 HIGH 고침 · 상한")
        check(f"규칙: 원인 분석 없이 사람 판단 종료를 받았다(rc={rc})",
              rc not in (0, -1) and not case("r4").get("verify_override"))
        for argv, label in (
                (("--by", "iso-A", "--cause", "같은 상태를 두 군데가 따로 들고 있어서 그렇다는 분석", "--policy-conflict", "no"),
                 "파일:라인 없는 원인"),
                (("--by", "iso-A", "--cause", "a.py:1 이중 상태", "--policy-conflict", "no"), "짧은 원인"),
                (("--by", "iso-A", "--cause", f"lib/없는/파일.dart:3 에서 같은 상태를 둘이 들고 있다", "--policy-conflict", "no"),
                 "없는 파일"),
                (("--by", "iso-A", "--cause", cause_ok, "--policy-conflict", "yes"), "⛔ 없는 정책 충돌"),
                (("--by", "iso-A", "--cause", cause_ok, "--policy-conflict", "yes", "--block", "BLK9"), "없는 ⛔"),
                (("--by", "iso-A", "--cause", cause_ok, "--policy-conflict", "no", "--block", "BLK1"),
                 "정책 충돌 아닌데 ⛔"),
                (("--by", " ", "--cause", cause_ok, "--policy-conflict", "no"), "분석자 없음")):
            rc, out = run("ack-analysis", "r4", *argv)
            check(f"규칙: ack-analysis 가 {label} 를 받았다(rc={rc}): {out.strip()[-100:]}",
                  rc not in (0, -1) and not case("r4").get("b5_analyses"))
        rc, out = run("ack-analysis", "r4", "--by", "iso-A", "--cause", cause_ok, "--policy-conflict", "no")
        r_go = route_of("r4")
        check(f"규칙: 정상 원인 분석 기록이 거부됐다(rc={rc}): {out.strip()[-120:]}",
              rc == 0 and (case("r4").get("b5_analyses") or [{}])[0].get("b5_round") == RULE_ANALYSIS_ROUND)
        check(f"규칙: 원인 분석을 적었는데 4라운드를 안내하지 않는다: {r_go}",
              r_go[0] == "ACTION" and r_go[1][0] == "B5" and "B5 라운드 4" in r_go[1][2])
        rc, out = run("ack-analysis", "r4", "--by", "iso-B", "--cause", cause_ok, "--policy-conflict", "no")
        check(f"규칙: 원인 분석을 덮어썼다(rc={rc})", rc not in (0, -1) and len(case("r4").get("b5_analyses") or []) == 1)
        snap = copy.deepcopy(case("r4"))
        rc, out = rnd("r4", 4, "device")
        c = case("r4")
        check(f"규칙: 원인 분석 뒤 4라운드가 거부됐거나 깨끗한 4라운드가 통과하지 못했다(rc={rc}): {out.strip()[-120:]} "
              f"{b5_pass_problems(c)}", rc == 0 and not b5_pass_problems(c) and "B5 pass" in str(route_of("r4")))
        nolog = copy.deepcopy(c)
        nolog.pop("b5_analyses")
        check("규칙: 3라운드 HIGH 뒤 분석 없이 4라운드까지 간 원장을 validate 가 못 잡는다",
              any("넘어가는 조건" in e for e in i14(nolog)))

        # 정책 충돌 — ⛔ 를 묻고, 답을 받기 전에는 4라운드를 열지 않는다(고치기 전, B4 가 wip 일 때 묻는다 — I-5).
        seed(snap3)
        rc_b, out_b = run("add-block", "r4", "--q", "시안과 승인 스펙이 서로 다른 값을 말한다 — 어느 쪽을 따르나")
        rc, out = run("ack-analysis", "r4", "--by", "iso-A", "--cause", cause_ok, "--policy-conflict", "yes",
                      "--block", "BLK1")
        r_blk = route_of("r4")
        rc4, out4 = rnd("r4", 4, "device")
        check(f"규칙: 정책 충돌 원인 분석이 거부됐거나 ⛔ 미해소인데 멈추지 않았다({rc_b}/{rc}): {(out_b + out).strip()[-120:]} "
              f"{r_blk}", rc_b == 0 and rc == 0 and r_blk[0] == "STOP" and "BLOCK" in r_blk[1])
        check(f"규칙: ⛔ 답 전에 4라운드를 받았다(rc={rc4})",
              rc4 not in (0, -1) and "resolve-block" in out4 and case("r4")["verify"]["rounds"] == 3)
        edit("r4", lambda c: c.update(evidence=[e for e in c["evidence"]
                                                if not (e["kind"] == "verifier" and e.get("round") == 4)]))
        run("resolve-block", "r4", "BLK1", "--answer", "시안을 따른다")
        refix("r4")
        rc4, out4 = rnd("r4", 4, "device")
        check(f"규칙: ⛔ 답을 받은 뒤 4라운드가 거부됐다(rc={rc4}): {out4.strip()[-120:]}", rc4 == 0)
        c4_conflict = copy.deepcopy(case("r4"))
        check("규칙: 정책 충돌 갈래를 정상으로 거친 원장에 I-14 오류가 있다: " + "; ".join(i14(c4_conflict)), not i14(c4_conflict))

        # 이미 풀린 옛 ⛔(B1 에서 물은 것)로는 정책 충돌 갈래를 채우지 못한다 — 3라운드 HIGH 뒤에 연 ⛔ 여야 한다.
        old_blk = {"id": "BLK1", "q": "B1 에서 물은 기대값", "opened_at": "2026-09-01T10:00:00+0900",
                   "resolved_at": "2026-09-01T11:00:00+0900", "answer": "시안대로"}
        seed(snap3)
        edit("r4", lambda c: c["blocks"].append(dict(old_blk)))
        rc, out = run("ack-analysis", "r4", "--by", "iso-A", "--cause", cause_ok, "--policy-conflict", "yes",
                      "--block", "BLK1")
        check(f"규칙: B1 에서 풀린 옛 ⛔ 로 정책 충돌 원인 분석을 받았다(rc={rc})",
              rc not in (0, -1) and "먼저 열렸다" in out and not case("r4").get("b5_analyses"))
        forged = copy.deepcopy(c4_conflict)
        forged["blocks"][0].update(opened_at=old_blk["opened_at"])
        check("규칙: 옛 ⛔ 를 가리키도록 고친 정책 충돌 원장을 validate 가 못 잡는다",
              any("먼저 열렸다" in e for e in i14(forged)))

        # verify-override 는 원인 분석도, 2라운드 이상 조건도 대신하지 않는다(정본 «verify-override 도 분석을 대신하지 않는다»).
        seed(snap3)
        run("verify-override", "r4", "--who", "사용자: 한 번 더", "--why", "3라운드 HIGH 뒤 사용자가 더 돌기로 했다")
        refix("r4")
        rc, out = run("set-phase", "r4", "B5", "pass")
        check(f"규칙: verify-override 뒤 원인 분석 없이 set-phase B5 pass 를 받았다(rc={rc})",
              rc not in (0, -1) and "원인 분석 없이 B5 를" in out and phase(case("r4"), "B5") != "pass")
        p = copy.deepcopy(case("r4"))
        _touch(p, "B5", "pass")
        check("규칙: verify-override 뒤 원인 분석 없는 B5 통과 원장을 validate 가 못 잡는다",
              any("B5=pass 인데" in e and "원인 분석" in e for e in i14(p)))
        seed(_rule_case("ov1"), legacy(_rule_case("ov1-old")))
        for cid in ("ov1", "ov1-old"):
            rnd(cid, 1, "device")
            run("verify-override", cid, "--who", "사용자: 여기서 넘기자", "--why", "1라운드만 돌고 사람이 넘기기로 했다")
        r_ov = route_of("ov1")
        check(f"규칙: 표지 케이스가 verify-override 뒤 1라운드만으로 B5 통과를 안내한다: {r_ov}",
              r_ov[0] == "ACTION" and "B5 pass" not in r_ov[1][2] and "B5 라운드 2" in r_ov[1][2])
        p, q = copy.deepcopy(case("ov1")), copy.deepcopy(case("ov1-old"))
        _touch(p, "B5", "pass")
        _touch(q, "B5", "pass")
        check("규칙: 표지 케이스가 verify-override 로 «B5 2라운드 이상» 을 건너뛰었다",
              any("I-3" in e and "B5 라운드가 1개다" in e for e in errs(p)))
        check("규칙: 표지 없는 케이스의 verify-override 면제가 바뀌었다 — 지금 규칙이 바뀌었다: "
              + "; ".join(e for e in errs(q) if "B5 라운드가" in e), not [e for e in errs(q) if "B5 라운드가" in e])
        check("규칙: 표지 케이스의 verify-override 가 «고친 뒤 다시 검증» 을 대신한다", not human_covers_round(case("ov1"), 1))
        check("규칙: 표지 없는 케이스의 verify-override 가 «고친 뒤 다시 검증» 을 안 대신한다 — 지금 규칙이 바뀌었다",
              human_covers_round(case("ov1-old"), 1))

        # 3라운드는 깨끗했는데 그 뒤(B5 를 다시 도는 4라운드)에 HIGH 가 나와도 원인 분석이 먼저다 — «3라운드 이상에 HIGH».
        seed(_rule_case("r5"))
        rnd("r5", 1, "device")
        rnd("r5", 2, "code_capture", 1)
        refix("r5")
        rnd("r5", 3, "device")
        rc, out = rnd("r5", 4, "device", 1)
        r_late = route_of("r5")
        check(f"규칙: 3라운드가 깨끗하고 4라운드에 HIGH 인 표지 케이스가 원인 분석 STOP 이 아니다(rc={rc}): {r_late}",
              rc == 0 and r_late[0] == "STOP" and "B5 4라운드에도 HIGH" in r_late[1] and "ack-analysis" in r_late[1])
        p = copy.deepcopy(case("r5"))
        _touch(p, "B5", "pass")
        check("규칙: 4라운드 HIGH 뒤 원인 분석 없는 B5 통과 원장을 validate 가 못 잡는다",
              any("B5=pass 인데 B5 4라운드" in e for e in i14(p)))
        rc, out = run("ack-analysis", "r5", "--by", "iso-A", "--cause", cause_ok, "--policy-conflict", "no")
        check(f"규칙: 4라운드 결함 뒤의 원인 분석이 거부됐거나 그 라운드로 안 적혔다(rc={rc}): {out.strip()[-120:]}",
              rc == 0 and (case("r5").get("b5_analyses") or [{}])[0].get("b5_round") == 4)

        # ── 4라운드 HIGH → STOP(사용자 보고) · 그 뒤는 verify-close · park · verify-override ─────────────
        seed(snap)
        rc, out = rnd("r4", 4, "device", 1)
        r_rep = route_of("r4")
        check(f"규칙: 4라운드에도 HIGH 인 표지 케이스가 사용자 보고 STOP 이 아니다(rc={rc}): {r_rep}",
              rc == 0 and r_rep[0] == "STOP" and "사용자에게 보고" in r_rep[1] and "verify-close" in r_rep[1]
              and "park" in r_rep[1] and "verify-override" in r_rep[1])
        refix("r4")
        check(f"규칙: 4라운드 HIGH 를 고치자 보고 STOP 이 풀렸다: {route_of('r4')}", route_of("r4")[0] == "STOP")
        rc, out = rnd("r4", 5, "device")
        check(f"규칙: 사용자 보고 뒤 사람 결정 없이 5라운드를 받았다(rc={rc})",
              rc not in (0, -1) and case("r4")["verify"]["rounds"] == 4)
        edit("r4", lambda c: c.update(evidence=[e for e in c["evidence"]
                                                if not (e["kind"] == "verifier" and e.get("round") == 5)]))
        snap4 = copy.deepcopy(case("r4"))
        rc, out = run("verify-close", "r4", "--who", "사용자: 보고 봤다, 닫자",
                      "--why", "R1 클린 · R2 HIGH · R3 HIGH(분석: 상태 이중화) · R4 HIGH — 보고 뒤 사용자가 닫았다")
        check(f"규칙: 사용자 보고 뒤 verify-close 가 거부됐다(rc={rc}): {out.strip()[-120:]}",
              rc == 0 and (case("r4").get("verify_override") or {}).get("kind") == HUMAN_CLOSE)
        check(f"규칙: 사람 판단 종료 뒤에도 STOP 이다: {route_of('r4')}", route_of("r4")[0] != "STOP")
        seed(snap4)
        rc, out = run("verify-override", "r4", "--who", "사용자: 한 번만 더", "--why", "보고 뒤 사용자가 한 라운드 더 돌기로 했다")
        rc5, out5 = rnd("r4", 5, "device")
        check(f"규칙: 사용자 보고 뒤 verify-override 를 거친 5라운드가 거부됐다({rc}/{rc5}): {out5.strip()[-120:]}",
              rc == 0 and rc5 == 0)
        seed(snap4)
        rc, out = run("park", "r4", "--why", "사용자 보고 뒤 다음 회차로 미뤘다")
        check(f"규칙: 사용자 보고 뒤 park 가 거부됐다(rc={rc})", rc == 0 and case("r4")["status"] == "parked")

        # ── 표지 없는 케이스는 같은 입력이 지금 규칙대로 간다 ───────────────────────────────────────
        to_r3_high("r4-old", old=True)
        r_old = route_of("r4-old")
        check(f"규칙: 표지 없는 케이스의 3라운드 HIGH STOP 이 바뀌었다(verify-close 안내여야 한다): {r_old}",
              r_old[0] == "STOP" and "verify-close" in r_old[1] and "ack-analysis" not in r_old[1])
        rc, out = run("ack-analysis", "r4-old", "--by", "iso-A", "--cause", cause_ok, "--policy-conflict", "no")
        check(f"규칙: 표지 없는 케이스에 ack-analysis 를 받았다(rc={rc})", rc not in (0, -1))
        refix("r4-old")
        rc, out = run("verify-close", "r4-old", "--who", "사용자: 닫자", "--why", "R1 클린 · R2 HIGH 고침 · R3 HIGH 고침 · 상한")
        check(f"규칙: 표지 없는 케이스의 상한 verify-close 가 원인 분석을 요구했다(rc={rc}): {out.strip()[-120:]}", rc == 0)

        # ── 마무리 정리(트리아지) — B5 를 마친 뒤 마지막 라운드 MEDIUM·LOW 개수만큼, 1:1 로 ─────────────
        def to_b5_pass(cid, old=False):
            seed(legacy(_rule_case(cid)) if old else _rule_case(cid))
            rnd(cid, 1, "device", 0, "--medium", "1", "--low", "1", "--defer", "medium: 저장 버튼이 반 박자 늦게 켜진다",
                "--defer", "low: 로그 태그가 다른 화면과 다르다")
            rnd(cid, 2, "code_capture", 0, "--medium", "1", "--low", "1", "--seen", "DEF1", "--seen", "DEF2")

        def seal_b5(c):
            _touch(c, "B5", "pass")
            c["b5_seal"] = {"tree_digest": "t", "head": "a" * 40, "base_sha": "b" * 40, "base_ref": "origin/dev",
                            "patch_id": _SELFTEST_PATCH, "patch_algo": PATCH_ALGO, "at": now()}

        to_b5_pass("t1")
        pre = copy.deepcopy(case("t1"))
        rc, out = run("add-triage", "t1", "DEF1", "--detail", "저장 버튼 활성화가 입력 뒤 한 프레임 늦다",
                      "--how", "cubit 의 상태 갱신을 같은 프레임에서 한다", "--impact", "L", "--difficulty", "L",
                      "--time", "M", "--status", "fixed", "--ref", me)
        check(f"규칙: B5 통과 전에 마무리 정리를 받았다(rc={rc})", rc not in (0, -1) and not case("t1").get("triage"))
        edit("t1", seal_b5)
        r_tri = route_of("t1")
        check(f"규칙: B5 통과 뒤 마무리 정리가 남았는데 안내하지 않는다: {r_tri}",
              r_tri[0] == "ACTION" and r_tri[1][0] == "B5" and "마무리 정리" in r_tri[1][2])
        rc, out = run("set-phase", "t1", "B6", "pass")
        check(f"규칙: 마무리 정리 없이 B6 통과를 받았다(rc={rc})",
              rc not in (0, -1) and "마무리 정리" in out and phase(case("t1"), "B6") != "pass")
        A = ("--detail", "저장 버튼 활성화가 입력 뒤 한 프레임 늦다", "--how", "cubit 의 상태 갱신을 같은 프레임에서 한다")
        for argv, label, needle in (
                (("DEF9", *A, "--impact", "L", "--difficulty", "L", "--time", "L", "--status", "fixed", "--ref", me),
                 "서 있지 않은 지적", "서 있는 MEDIUM·LOW 가 아니다"),
                (("DEF1", *A, "--impact", "L", "--difficulty", "L", "--time", "M", "--status", "reported"),
                 "고쳐야 하는 항목(합 4)을 reported 로", "고쳐야 하는 항목이다"),
                (("DEF1", *A, "--impact", "L", "--difficulty", "L", "--time", "M", "--status", "fixed"),
                 "근거 없는 fixed", "--ref 가 필요하다"),
                (("DEF1", *A, "--impact", "L", "--difficulty", "L", "--time", "M", "--status", "fixed",
                  "--ref", "test/없는/파일_test.dart"), "없는 근거", "구간에 없다"),
                (("DEF2", *A, "--impact", "L", "--difficulty", "L", "--time", "H", "--status", "reported", "--ref", me),
                 "근거를 단 reported", "--ref 를 받지 않는다"),
                (("DEF2", *A, "--impact", "L", "--difficulty", "L", "--time", "H", "--status", "fixed", "--ref", me),
                 "고칠 대상이 아닌 항목(합 5)을 fixed 로", "고칠 대상이 아니다"),
                (("DEF1", "--detail", "짧다", "--how", "cubit 의 상태 갱신을 같은 프레임에서 한다", "--impact", "L",
                  "--difficulty", "L", "--time", "L", "--status", "fixed", "--ref", me), "짧은 상세", "자 이상 적는다")):
            rc, out = run("add-triage", "t1", *argv)
            # 거부 사유까지 본다 — 입력 단계의 거부가 빠지면 validate 가 다른 문장으로 막아 초록으로 남는다.
            check(f"규칙: add-triage 가 {label} 를 입력 단계에서 막지 않았다(rc={rc}): {out.strip()[-100:]}",
                  rc not in (0, -1) and needle in out and not case("t1").get("triage"))
        fake_range[0] = ["lib/other.dart"]
        rc, out = run("add-triage", "t1", "DEF1", *A, "--impact", "L", "--difficulty", "L", "--time", "M",
                      "--status", "fixed", "--ref", me)
        fake_range[0] = [me]
        check(f"규칙: 레포에 있기만 하고 봉인 구간에서 안 바뀐 파일을 고친 근거로 받았다(rc={rc})",
              rc not in (0, -1) and "구간에 없다" in out and not case("t1").get("triage"))
        rc, out = run("add-triage", "t1", "DEF1", *A, "--impact", "L", "--difficulty", "L", "--time", "M",
                      "--status", "fixed", "--ref", me)
        c = case("t1")
        t1 = (c.get("triage") or [{}])[0]
        d1 = next(d for d in c["verify"]["deferred"] if d["id"] == "DEF1")
        check(f"규칙: 고쳐야 하는 항목(합 4)의 fixed 기록이 거부됐다(rc={rc}): {out.strip()[-120:]}", rc == 0)
        check("규칙: 마무리 정리 항목의 모양이 틀렸다: " + json.dumps(t1, ensure_ascii=False)[:200],
              t1.get("id") == "TRI1" and t1.get("finding") == "DEF1" and t1.get("round") == 2 and t1.get("must_fix") is True
              and t1.get("overall") == "L" and t1.get("fix_rule") == TRIAGE_FIX_RULE and t1.get("ref_kind") == "path"
              and (t1.get("range") or {}).get("match") == "path")
        check("규칙: fixed 항목이 그 지적(DEF)을 다음 라운드부터 fixed 로 닫지 않았다: " + json.dumps(d1, ensure_ascii=False)[:160],
              d1.get("status") == "fixed" and (d1.get("resolved") or {}).get("round") == 3
              and (d1.get("resolved") or {}).get("triage") == "TRI1")
        rc, out = run("add-triage", "t1", "DEF1", *A, "--impact", "L", "--difficulty", "L", "--time", "L",
                      "--status", "fixed", "--ref", me)
        check(f"규칙: 같은 지적의 마무리 정리를 덮어썼다(rc={rc})", rc not in (0, -1) and len(case("t1")["triage"]) == 1)
        tp = triage_problems(case("t1"))
        check(f"규칙: 항목이 하나 모자라는데(2건 중 1건) 마무리 정리가 끝났다고 본다: {tp}", any("DEF2" in p for p in tp))
        rc, out = run("add-triage", "t1", "DEF2", "--detail", "로그 태그가 다른 화면과 달라 검색이 안 된다",
                      "--how", "태그 상수를 공용 파일로 옮긴다", "--impact", "L", "--difficulty", "L", "--time", "H",
                      "--status", "reported")
        t2 = (case("t1").get("triage") or [{}, {}])[-1]
        check(f"규칙: 보고 항목(합 5)의 reported 기록이 거부됐다(rc={rc}): {out.strip()[-120:]}",
              rc == 0 and t2.get("must_fix") is False and t2.get("overall") == "M")
        x = copy.deepcopy(case("t1"))
        x["triage"][1]["status"] = "fixed"
        check(f"규칙: 고칠 대상이 아닌 항목을 fixed 로 적었는데 마무리 정리가 끝났다고 본다: {triage_problems(x)}",
              any("고칠 대상이 아닌데" in p for p in triage_problems(x)))
        tp = triage_problems(case("t1"))
        check(f"규칙: 고친 항목 뒤 게이트를 다시 초록으로 안 만들었는데 마무리 정리가 끝났다고 본다: {tp}",
              len(tp) == 1 and "set-gate" in tp[0])
        rc, out = run("set-phase", "t1", "B6", "pass")
        check(f"규칙: 게이트 재초록 없이 B6 통과를 받았다(rc={rc})", rc not in (0, -1) and "set-gate" in out)
        edit("t1", lambda c: c.update(triage_seals=[{"at": now(), "head": "c" * 40, "base_sha": "b" * 40, "from_head": "a" * 40,
                                                     "patch_id": "e" * 64, "patch_algo": PATCH_ALGO, "items": ["TRI1"],
                                                     "files": [me], "unexplained_files": []}]))
        done = case("t1")
        check(f"규칙: 항목·게이트 재초록을 다 갖췄는데 마무리 정리가 남았다고 본다: {triage_problems(done)}",
              not triage_problems(done))
        check(f"규칙: 마무리 정리를 마쳤는데 route 가 아직 마무리 정리로 보낸다: {route_of('t1')}",
              route_of("t1")[0] == "ACTION" and route_of("t1")[1][0] == "B6")
        b6 = copy.deepcopy(done)
        _touch(b6, "B6", "pass")
        check("규칙: 마무리 정리를 마친 B6 통과를 I-14 가 거부했다: " + "; ".join(i14(b6)), not i14(b6))

        def b6_with(fn):
            x = copy.deepcopy(b6)
            fn(x)
            return i14(x)

        for fn, needle, label in (
                (lambda x: x.update(triage_seals=[]), "게이트를 다시 초록", "게이트 재초록이 빠졌다"),
                (lambda x: x["triage"].pop(), "항목이 없는 것", "항목 하나가 빠졌다(개수 불일치)"),
                (lambda x: x["triage"][0].update(status="reported"), "고쳐야 하는 항목", "고쳐야 하는 항목이 reported"),
                (lambda x: x["triage"][1].update(status="fixed", ref=me, ref_kind="path"), "고칠 대상이 아닌 항목",
                 "고칠 대상이 아닌 항목이 fixed"),
                (lambda x: x["triage"][1].update(must_fix=True), "must_fix", "must_fix 를 손으로 바꿨다"),
                (lambda x: x["triage"][1].update(fix_rule="느낌"), "판정 기준", "모르는 판정 기준"),
                (lambda x: x["triage"][1].update(overall="L"), "종합 등급", "종합 등급을 손으로 바꿨다"),
                (lambda x: x["triage"].append(dict(x["triage"][1], id="TRI3")), "둘 이상", "같은 지적에 항목 둘"),
                (lambda x: x["triage"][1].update(finding="DEF7"), "원장의 남은 발견에 없다", "없는 지적을 가리킨다"),
                (lambda x: x["triage"][0].update(ref=""), "고친 근거", "fixed 의 근거를 지웠다"),
                (lambda x: x["triage_seals"][0].update(items=["TRI2"]), "fixed 가 아닌 항목", "봉인이 reported 를 덮는다"),
                (lambda x: x["triage"][0].pop("range"), "봉인 구간 안에 있다는 기록", "fixed 의 구간 기록을 지웠다"),
                (lambda x: x["triage_seals"][0].pop("files"), "봉인 모양", "봉인의 바뀐 파일 목록을 지웠다"),
                (lambda x: (x["verify"]["deferred"].append(_defer("DEF3", 1, "low", status="fixed", resolved=_resolved(
                    "fixed", 2, ref=me, why="라운드 2 전에 고쳐 닫은 지적이다"))),
                            x["triage"].append(dict(x["triage"][1], id="TRI3", finding="DEF3"))),
                 "서 있지 않은 지적", "마지막 라운드에 서 있지 않은 지적을 가리킨다")):
            got = b6_with(fn)
            check(f"규칙: B6 통과 원장에서 {label} 를 I-14 가 못 잡는다({needle}): {got}", any(needle in e for e in got))
        lg = legacy(b6)
        check("규칙: 표지 없는 케이스에 마무리 정리 기록이 붙어도 받았다", any("verify_rule" in e for e in i14(lg)))
        lg2 = legacy(b6)
        for k in ("triage", "triage_seals"):
            lg2.pop(k)
        check("규칙: 표지 없는 케이스의 B6 통과에 마무리 정리를 소급했다: " + "; ".join(i14(lg2)), not i14(lg2))

        to_b5_pass("t1-old", old=True)
        edit("t1-old", seal_b5)
        r_old = route_of("t1-old")
        rc, out = run("add-triage", "t1-old", "DEF1", *A, "--impact", "L", "--difficulty", "L", "--time", "L",
                      "--status", "fixed", "--ref", me)
        check(f"규칙: 표지 없는 케이스를 B5 통과 뒤 마무리 정리로 보냈다(B6 여야 한다): {r_old}",
              r_old[0] == "ACTION" and r_old[1][0] == "B6")
        check(f"규칙: 표지 없는 케이스에 add-triage 를 받았다(rc={rc})", rc not in (0, -1))

        # ── 표지 모양 · new ──────────────────────────────────────────────────────────────────────
        x = _rule_case("m1")
        x["verify_rule"] = "느낌"
        check("규칙: 모르는 verify_rule 값을 받았다", any("verify_rule 불명" in e for e in i14(x)))
        x = _rule_case("m1a")
        x["ac_trace"] = "느낌"
        check("규칙: 모르는 ac_trace 값을 받았다(I-15)",
              any(" I-15 " in e for e in validate({"schema_version": SCHEMA_VERSION, "cases": [x]})))
        x = _rule_case("m2")
        x.pop("findings_rev")
        check("규칙: findings_rev 없는 표지 케이스를 받았다", any("findings_rev" in e for e in i14(x)))
        x = legacy(snap)
        check("규칙: 표지 없는 케이스에 원인 분석 기록이 붙어도 받았다", any("b5_analyses" in e for e in i14(x)))
        x = copy.deepcopy(snap)
        x["b5_analyses"][0]["b5_round"] = 2
        check("규칙: 3라운드가 아닌 라운드의 원인 분석을 받았다", any("에만 적는다" in e for e in i14(x)))
        check("규칙: 정상 표지 케이스(원인 분석까지)에 I-14 오류가 있다: " + "; ".join(i14(snap)), not i14(snap))
        save({"schema_version": SCHEMA_VERSION, "cases": []}, statef)
        rc, out = run("new", "vr-new", "--title", "t", "--feature", "f", "--raw", "신고 원문 그대로 적는다")
        check(f"규칙: new 가 검증 정책 표지를 안 붙였다(rc={rc})", rc == 0 and case("vr-new").get("verify_rule") == VERIFY_RULE)

        m = ledger_metrics([b6, snap, _ok_case()])
        check("규칙: 지표에 표지 케이스·원인 분석·마무리 정리 수가 안 나온다: "
              + json.dumps({k: m.get(k) for k in ("verify_rule_cases", "rule_analyses", "triage_items", "triage_fixed",
                                                   "triage_reported", "triage_must_fix")}),
              m.get("verify_rule_cases") == 2 and m.get("rule_analyses") == 1 and m.get("triage_items") == 2
              and m.get("triage_fixed") == 1 and m.get("triage_reported") == 1 and m.get("triage_must_fix") == 1)
    except Exception as exc:          # CLI 시험이 터지면 뒤 검사가 안 돈다 — 빨강으로 남긴다
        fails.append(f"규칙: 검증 정책 시험이 예외로 멈췄다: {exc!r}")
    finally:
        globals()["triage_range"] = real_range
        shutil.rmtree(sb, ignore_errors=True)


def cmd_selftest(a, state):
    _selftest_lock_sandbox()
    fails = []

    ran = [0]

    def check(name, cond):
        ran[0] += 1
        if not cond:
            fails.append(name)

    def errs_of(c):
        return validate({"schema_version": SCHEMA_VERSION, "cases": [c]})

    def bites(name, mutate, needle):
        c = copy.deepcopy(_ok_case())
        mutate(c)
        hit = [e for e in errs_of(c) if needle in e]
        check(f"{name} (검사가 «{needle}» 로 물어야 함)", bool(hit))

    check("정직한 케이스는 성해야 한다: " + "; ".join(errs_of(_ok_case())), not errs_of(_ok_case()))
    check("빈 케이스는 B1 으로", route_case(blank_case("t", "t", "f", "d", "raw"))[1][0] == "B1")

    # ── 스모크가 연 셋. 각 검사는 «고치기 전 상태» 에서 빨개지는 것을 짝으로 둔다.
    def _at(c, upto):
        """B1..upto 만 pass, 나머지는 unknown (그 다음 단계가 route 의 답이 되게)."""
        done = True
        for q in PHASES:
            c["phases"][q] = ({"state": "pass", "at": "2026-09-18T00:00:00+0900", "note": ""}
                              if done else {"state": "unknown", "at": None, "note": ""})
            if q == upto:
                done = False
        return c

    # 에스컬레이션은 B5 라운드만 센다
    c = _at(copy.deepcopy(_ok_case()), "B4")
    c["verify"] = {"rounds": 4, "clean_streak": 0, "open_medium": 0, "open_low": 0, "deferred": []}
    c["phases"]["B5"] = {"state": "unknown", "at": None, "note": ""}
    check("B4 안에서 돈 4라운드는 에스컬레이션이 아니다", route_case(c)[0] == "ACTION")
    check("  그때 세는 수는 0 이다", escalation_rounds(c) == 0)
    c2 = copy.deepcopy(c); c2["phases"]["B5"] = {"state": "wip", "at": "2026-09-18T00:00:00+0900", "note": ""}
    check("B5 를 건드린 뒤의 4라운드는 여전히 STOP", route_case(c2)[0] == "STOP")
    c3 = copy.deepcopy(c); c3["verify"]["rounds_b5"] = 4
    check("B5 스탬프 4 면 STOP", route_case(c3)[0] == "STOP")
    c4 = copy.deepcopy(c); c4["verify"]["rounds_b5"] = 0
    check("B5 스탬프 0 이면 통과(옛 데이터 추정보다 스탬프가 우선)", route_case(c4)[0] == "ACTION")
    # 스탬프를 찍는 쪽
    c5 = _at(copy.deepcopy(_ok_case()), "B4"); c5["verify"] = {
        "rounds": 0, "clean_streak": 0, "open_medium": 0, "open_low": 0, "deferred": []}
    apply_verify_round(c5, 1, 0, 0, 0)
    check("B4 pass 뒤의 라운드는 B5 로 스탬프된다", c5["verify"]["rounds_b5"] == 1)
    c6 = _at(copy.deepcopy(_ok_case()), "B3"); c6["phases"]["B4"] = {"state": "wip", "at": None, "note": ""}
    c6["verify"] = {"rounds": 0, "clean_streak": 0, "open_medium": 0, "open_low": 0, "deferred": []}
    apply_verify_round(c6, 1, 0, 0, 0)
    check("B4 가 아직 pass 가 아니면 B5 로 안 센다", c6["verify"]["rounds_b5"] == 0)
    # HIGH 가 반복되면 B4 가 wip 으로 내려간다. 그래도 세야 한다(안 그러면 에스컬레이션이 안 온다).
    c7 = _at(copy.deepcopy(_ok_case()), "B4"); c7["verify"] = {
        "rounds": 0, "clean_streak": 0, "open_medium": 0, "open_low": 0, "deferred": []}
    for r in range(1, 5):
        apply_verify_round(c7, r, 1, 0, 0)          # 매 라운드 HIGH 1건 → B4 가 wip 으로 내려간다
    check("HIGH 가 안 없어지는 루프에서 B5 라운드가 계속 세어진다", c7["verify"]["rounds_b5"] == 4)
    check("  그래서 에스컬레이션이 온다", route_case(c7)[0] == "STOP")

    # 사람이 넘기면 route 가 인정하고, 그 뒤 새 라운드가 돌면 다시 막는다
    c8 = copy.deepcopy(c7)
    c8["verify_override"] = {"who": "reviewer", "why": "하네스 문제로 판단",
                             "rounds_done": c8["verify"]["rounds"], "clean_streak": 0}
    check("verify-override 뒤에는 STOP 이 아니다", route_case(c8)[0] != "STOP")
    # ⚠️ 예전 판은 `[0] or "STOP" not in [1]` 이라, 첫 항이 거짓이어도 둘째가 **공짜로 참**이라
    #    이름이 주장하는 「적격이 된다」를 전혀 안 봤다. 축을 갈라 본다.
    check("  batch-candidates 가 더는 STOP 으로 막지 않는다", "STOP" not in batch_candidacy(c8)[1])
    c8b = copy.deepcopy(c8)
    for q in ("B4", "B5", "B6"):
        c8b["phases"][q] = {"state": "unknown", "at": None, "note": ""}
    check("  그리고 고칠 것이 남았으면 적격이 된다", batch_candidacy(c8b)[0])
    c9 = copy.deepcopy(c8)
    apply_verify_round(c9, c9["verify"]["rounds"] + 1, 1, 0, 0)
    check("예외 뒤에 새 라운드가 돌면 다시 막는다(영구 면제 아님)", route_case(c9)[0] == "STOP")
    c10 = copy.deepcopy(c7); c10["verify_override"] = {"who": "", "why": "", "rounds_done": 4}
    check("who·why 없는 예외는 안 통한다", route_case(c10)[0] == "STOP")

    # ── 사람 판단 종료(I-3b) — 상한에서만 열리고, 누가·왜·라운드별 사실이 다 있어야 한다.
    #    통과 조건(I-3)은 예전 override 와 같은 칸으로 읽는다: 핵심 판정 만장일치·검증자 정족수는 그대로다.
    def _at_cap(rounds_b5=3, streak=1):
        # ⚠️ `_at` 를 쓰지 않는다 — 아래 CLI 절에서도 부르는데 그때 `_at` 는 다른 헬퍼로 다시 묶여 있다.
        x = copy.deepcopy(_ok_case())
        x["phases"]["B5"] = {"state": "wip", "at": "2026-10-02T09:00:00+0900", "note": ""}
        x["phases"]["B6"] = {"state": "unknown", "at": None, "note": ""}
        x["verify"] = {"rounds": rounds_b5, "clean_streak": streak, "open_medium": 0, "open_low": 0,
                       "deferred": [], "rounds_b5": rounds_b5}
        for e in x["evidence"]:
            if e["kind"] == "verifier":
                e["round"] = rounds_b5
        return x

    def _closed_by_human(x, **over):
        rec = {"kind": HUMAN_CLOSE, "who": "사용자: 3라운드 했으니 여기서 닫자",
               "why": "R1 HIGH 1 고침 · R2 HIGH 1 고침 · R3 HIGH 0, LOW 2 는 다음 QA 로 넘긴다",
               "at": "2026-10-02T10:00:00+0900", "rounds_done": x["verify"]["rounds"],
               "rounds_b5": escalation_rounds(x), "clean_streak": x["verify"]["clean_streak"],
               "required_clean_streak": REQUIRED_CLEAN_STREAK, "round_facts": round_facts(x)}
        rec.update(over)
        x["verify_override"] = rec
        return x

    _hc = _closed_by_human(_at_cap())
    check("사람 판단 종료 기록이 성해야 한다: " + "; ".join(_human_close_errs(_hc, "[t]")),
          not _human_close_errs(_hc, "[t]"))
    check("  라운드별 사실이 라운드마다 붙는다",
          [f["round"] for f in _hc["verify_override"]["round_facts"]] == [1, 2, 3])
    check("  이력 없는 옛 라운드의 사실은 증거로 센다(지어내지 않는다)",
          (_hc["verify_override"]["round_facts"] + [{}] * 3)[2].get("verifiers") == 3
          and (_hc["verify_override"]["round_facts"] + [{}] * 3)[2].get("core") == {"yes": 3}
          and (_hc["verify_override"]["round_facts"] + [{"mode": "x"}])[0].get("mode") is None)
    for _lbl, _over, _needle in (
            ("상한 전(B5 2라운드)", {"rounds_b5": 2}, "상한"),
            ("누가 없음", {"who": " "}, "누가"),
            ("왜가 짧음", {"why": "닫자"}, "왜"),
            ("라운드별 사실 없음", {"round_facts": None}, "라운드별 사실"),
            ("라운드별 사실 빠짐", {"round_facts": [{"round": 1}]}, "라운드별 사실"),
            ("모르는 종류", {"kind": "느낌"}, "kind 불명")):
        check(f"사람 판단 종료 «{_lbl}» 을 받았다",
              any(_needle in e for e in errs_of(_closed_by_human(_at_cap(), **_over))))
    check("옛 override(종류 칸 없음)에는 I-3b 를 안 건다",
          not _human_close_errs({"verify_override": {"who": "reviewer", "why": "부하", "rounds_done": 4}}, "[t]"))
    _hr = route_case(_hc)
    check(f"사람 판단 종료 뒤 라우터가 B5 를 «더 돌려라» 로 안내한다: {_hr}",
          _hr[0] == "ACTION" and _hr[1][0] == "B5" and "사람 판단 종료" in _hr[1][2])
    _hp = copy.deepcopy(_hc)
    _touch(_hp, "B5", "pass")
    check("사람 판단 종료 뒤 B5 통과가 거부된다: " + "; ".join(errs_of(_hp)), not errs_of(_hp))
    _hn = copy.deepcopy(_closed_by_human(_at_cap(rounds_b5=4)))
    apply_verify_round(_hn, 5, 0)
    check("사람 판단 종료 뒤 새 라운드를 적으면 다시 STOP 이다", route_case(_hn)[0] == "STOP")
    _hu = copy.deepcopy(_hc)
    for e in _hu["evidence"]:
        if e["kind"] == "verifier" and e["verifier_id"] == "v1":
            e["core"] = "no"
    _touch(_hu, "B5", "pass")
    check("사람 판단 종료가 핵심 판정 만장일치까지 덮었다", any("만장일치" in e for e in errs_of(_hu)))
    check("Codex 안내: MEDIUM·LOW 합이 상수 이상이면 낸다",
          bool(codex_hint(2, CODEX_HIDDEN_HIGH_MIN - 3, 3)) and "Codex" in (codex_hint(2, 7, 3) or ""))
    check("Codex 안내: 상수 미만이면 안 낸다", codex_hint(2, CODEX_HIDDEN_HIGH_MIN - 4, 3) is None)
    check("Codex 안내: 이력 없는 라운드에 --amend 를 권한다",
          "--amend" not in (codex_hint(2, 7, 3, False) or "--amend") and "B4 wip" in (codex_hint(2, 7, 3, False) or ""))
    check("Codex 안내: 이력 있는 라운드에 --amend 를 안 권한다", "--amend" in (codex_hint(2, 7, 3, True) or ""))

    # ── fixed_elsewhere — «고쳐졌는데 증거가 없다». 면제와 무검사는 다르다.
    def _elsewhere(note=None, phases=("B1", "B2", "B3")):
        x = _at(copy.deepcopy(_ok_case()), "B3")
        x["resolution"] = x["closed_as"] = "fixed_elsewhere"
        x["status"] = "closed"
        for q in ("B3", "B4", "B5", "B6"):
            x["phases"][q] = {"state": "na", "at": "2026-09-20T00:00:00+0900", "note": "fe"}
        x["evidence"] = [e for e in x["evidence"] if e["kind"] != "log"]
        if note is not None:
            x["evidence"].append({"kind": "log", "note": note, "at": "2026-09-20T00:00:00+0900"})
        return x

    good = "PR #123(abc12345)에서 고쳐져 dev 에 있다 — 증거는 워크트리와 함께 사라졌다"
    check("fixed_elsewhere 는 커밋·PR 을 지목한 log 가 있으면 성한다: "
          + "; ".join(errs_of(_elsewhere(good))), not errs_of(_elsewhere(good)))
    check("  log 가 아예 없으면 막힌다",
          any("어디서 고쳐졌고" in e for e in errs_of(_elsewhere(None))))
    check("  긴 문장이어도 **지목이 없으면** 막힌다(길이만 보면 아무 말이나 통과한다)",
          any("어디서 고쳐졌고" in e
              for e in errs_of(_elsewhere("이건 아마 어딘가에서 고쳐졌을 것이고 증거는 없다"))))
    check("  cause 증거도 요구한다",
          any("cause" in e for e in errs_of(
              (lambda x: (x["evidence"].__setitem__(
                  slice(None), [e for e in x["evidence"] if e["kind"] != "cause"]), x)[1])(_elsewhere(good)))))
    # B6=na 는 이 결말에서만
    other = _elsewhere(good)
    other["resolution"] = other["closed_as"] = "wontfix"
    check("B6=na 는 fixed_elsewhere 에서만 — 다른 결말이면 막힌다",
          any("B6 는 건너뛸 수 없다" in e for e in errs_of(other)))
    # set-resolution 이 na 를 발급한다(손으로는 못 준다)
    fresh = _at(copy.deepcopy(_ok_case()), "B3")
    for q in ("B4", "B5", "B6"):
        fresh["phases"][q] = {"state": "unknown", "at": None, "note": ""}
    import tempfile as _tf
    with _tf.NamedTemporaryFile("w", suffix=".json", delete=False) as _fh:
        json.dump({"schema_version": SCHEMA_VERSION, "cases": [fresh]}, _fh)
        _tmp = _fh.name
    with contextlib.redirect_stdout(io.StringIO()):
        cmd_set_resolution(type("A", (), {"case": fresh["id"], "kind": "fixed_elsewhere",
                                          "file": _tmp})(),
                           {"schema_version": SCHEMA_VERSION, "cases": [fresh]})
    os.unlink(_tmp)
    for _x in (_tmp.replace(".json", "-status.md"), os.path.join(os.path.dirname(_tmp), "cases-status.md")):
        if os.path.exists(_x):
            os.unlink(_x)
    check("set-resolution fixed_elsewhere 가 B3~B6 를 na 로 만든다",
          all(phase(fresh, q) in ("pass", "na") for q in ("B3", "B4", "B5", "B6")))
    check("  B1·B2 는 건드리지 않는다",
          phase(fresh, "B1") == "pass" and phase(fresh, "B2") == "pass")
    # 레거시(스탬프 없음) 케이스가 라운드 한 번에 에스컬레이션을 잃지 않는다
    leg = _at(copy.deepcopy(_ok_case()), "B4")
    leg["phases"]["B5"] = {"state": "wip", "at": "2026-09-18T00:00:00+0900", "note": ""}
    leg["verify"] = {"rounds": 4, "clean_streak": 0, "open_medium": 0, "open_low": 0, "deferred": []}
    check("레거시 4라운드는 STOP", route_case(leg)[0] == "STOP" and escalation_rounds(leg) == 4)
    apply_verify_round(leg, 5, 1, 0, 0)
    check("  라운드를 하나 더 돌려도 STOP 이다(추정값을 승계한다)",
          route_case(leg)[0] == "STOP" and escalation_rounds(leg) == 5)
    check("  set-verify 로는 못 푼다 — 탈출로는 verify-override 뿐이다",
          escalation_rounds(leg) > MAX_VERIFY_ROUNDS)
    leg2 = copy.deepcopy(leg)
    leg2["verify_override"] = {"who": "reviewer", "why": "하네스 문제", "rounds_done": leg2["verify"]["rounds"]}
    check("  override 로는 풀린다", route_case(leg2)[0] != "STOP")

    # 일괄 수정 선정 문. 조건 넷만으로는 죽은 케이스가 통과했다.
    dead = _at(copy.deepcopy(_ok_case()), "B4")
    dead["resolution"] = "fixed"
    good, why = batch_candidacy(dead)
    check("이미 fixed 인 케이스는 일괄 수정 대상이 아니다", not good and "fixed" in why)
    check("  그런데 옛 조건 넷은 그대로 만족한다(이 검사가 필요한 이유)",
          dead["repro"]["confirmed"] and dead["repro"].get("recipe")
          and (dead.get("expected") or {}).get("source") and not open_blocks(dead))
    b5 = _at(copy.deepcopy(_ok_case()), "B4")
    check("B4 까지 끝난 케이스는 «고칠 것이 안 남았다» 로 제외",
          not batch_candidacy(b5)[0] and "B5" in batch_candidacy(b5)[1])
    live = _at(copy.deepcopy(_ok_case()), "B2")
    check("B3 가 남은 케이스는 적격", batch_candidacy(live)[0])
    nr = copy.deepcopy(live); nr["repro"]["confirmed"] = False
    check("재현 미확인은 제외", not batch_candidacy(nr)[0])
    ns = copy.deepcopy(live); ns["expected"] = dict(ns.get("expected") or {}, source="")
    check("기대값 출처 없으면 제외", not batch_candidacy(ns)[0])
    pk = copy.deepcopy(live); pk["status"] = "parked"
    check("parked 는 제외", not batch_candidacy(pk)[0])

    # ── 케이스의 «종류». 모든 신고가 결함인 것은 아니다.
    #    지키는 것 셋: ①옛 케이스(kind 키 없음)가 defect 와 **완전히 같게** 돈다
    #    ②change·asset 이 «재현 1회 + 시안·납품 파일 대조군» 으로 B2 를 지난다
    #    ③defect 는 그 완화를 **못 받는다**. 셋 중 하나라도 빠지면 이건 그냥 검사를 끈 것이다.
    def _kind_case(kind, successes=1, ctrl=True):
        """B1·B2 만 pass 인 케이스 — I-1 만 보게 만든다. `kind=None` 이면 **키 자체를 뺀다**."""
        c = _at(copy.deepcopy(_ok_case()), "B2")
        if kind is None:
            c.pop("kind", None)
        else:
            c["kind"] = kind
        c["repro"].update(successes=successes, attempts=max(successes, 1),
                          flaky=(successes < 2))
        c["evidence"] = [e for e in c["evidence"] if e["kind"] != "repro_run"]
        c["evidence"] += [{"kind": "repro_run", "at": "x", "note": "", "result": "success"}
                          for _ in range(successes)]
        if not ctrl:
            c["evidence"] = [e for e in c["evidence"] if e["kind"] != "control_capture"]
        return c

    # ① 옛 케이스 = defect. 「키가 없으면 defect」가 계약이라 마이그레이션이 0 이다.
    check("전제: kind 키가 없으면 defect 로 읽는다", case_kind(_kind_case(None)) == "defect")
    check("kind 없는 옛 케이스가 재현 2회를 그대로 요구받는다",
          any("재현 성공 1회" in e for e in errs_of(_kind_case(None, successes=1))))
    check("  2회면 통과한다: " + "; ".join(errs_of(_kind_case(None, successes=2))),
          not errs_of(_kind_case(None, successes=2)))
    # ⚠️ 「같은 결론」이 아니라 **같은 오류 목록**을 본다. 결론만 보면 다른 이유로 막혀도 초록이다.
    for _s in (1, 2):
        for _ctrl in (True, False):
            _a = errs_of(_kind_case(None, successes=_s, ctrl=_ctrl))
            _b = errs_of(_kind_case("defect", successes=_s, ctrl=_ctrl))
            check(f"kind 없음이 defect 와 다르게 굴었다(성공 {_s}회·대조군 {_ctrl}): {_a} vs {_b}",
                  _a == _b)

    # ② change·asset 은 1회로 지난다 — 「두 번 해 보면 두 번 다 나온다」가 성립할 현상이 없다.
    for _k in ("change", "asset"):
        check(f"{_k} 가 재현 1회로 B2 를 못 지난다: " + "; ".join(errs_of(_kind_case(_k, 1))),
              not errs_of(_kind_case(_k, 1)))
        # ⚠️ 그렇다고 대조군까지 면제되지는 않는다 — 면제하면 「무엇과 비교해 틀렸나」가 사라진다.
        check(f"{_k} 에서 대조군이 면제됐다",
              any("대조군" in e for e in errs_of(_kind_case(_k, 1, ctrl=False))))

    # ③ defect 는 완화를 못 받는다(이 줄이 빠지면 완화가 저장소 전체로 샌다).
    check("defect 가 재현 1회로 지나갔다",
          any("재현 성공 1회" in e for e in errs_of(_kind_case("defect", 1))))
    check("defect 는 대조군 없이도 못 지난다",
          any("대조군" in e for e in errs_of(_kind_case("defect", 2, ctrl=False))))
    # 대조군 면제는 예나 지금이나 «고치지 않는 결말» 하나뿐이다.
    _nf = _kind_case("defect", successes=1, ctrl=False)
    _nf["resolution"] = "server_side"
    check("고치지 않는 결말이 대조군 면제를 잃었다: " + "; ".join(errs_of(_nf)), not errs_of(_nf))

    # 모르는 값은 막히고, 막히는 동안에도 완화를 못 받는다(fail-closed).
    _bad = _kind_case("느낌", successes=1)
    check("모르는 kind 를 통과시켰다", any("kind 불명" in e for e in errs_of(_bad)))
    check("모르는 kind 가 완화를 받았다", any("재현 성공 1회" in e for e in errs_of(_bad)))

    # 순수 판정표 — 세 축이 **따로 논다**(횟수 · 대조군 요구 · 대조군 형식).
    for _k, _want in (("defect", 2), ("change", 1), ("asset", 1), ("느낌", 2)):
        check(f"required_repro_successes({_k}) != {_want}",
              required_repro_successes({"kind": _k}) == _want)
    check("required_repro_successes(키 없음) != 2", required_repro_successes({}) == 2)
    check("고치지 않는 결말이 1회가 아니다",
          required_repro_successes({"kind": "defect", "resolution": "wontfix"}) == 1)
    for _k in ("defect", "change", "asset"):
        check(f"needs_control_capture({_k}) 가 면제로 바뀌었다", needs_control_capture({"kind": _k}))
    check("고치지 않는 결말이 대조군을 요구받는다", not needs_control_capture({"resolution": "wontfix"}))
    for _k in ("change", "asset"):
        check(f"{_k} 의 대조군이 여전히 이미지여야 한다",
              not evidence_must_be_image({"kind": _k}, "control_capture"))
        for _ek in ("capture", "after_capture", "annotated"):
            check(f"{_k} 에서 {_ek} 까지 이미지 검사가 꺼졌다",
                  evidence_must_be_image({"kind": _k}, _ek))
    check("defect 의 대조군이 이미지가 아니어도 된다",
          evidence_must_be_image({"kind": "defect"}, "control_capture"))
    check("키 없는 옛 케이스의 대조군이 이미지가 아니어도 된다",
          evidence_must_be_image({}, "control_capture"))
    check("모르는 kind 의 대조군이 이미지가 아니어도 된다",
          evidence_must_be_image({"kind": "느낌"}, "control_capture"))
    check("blank_case 가 새 케이스에 kind 를 안 적는다",
          blank_case("x", "t", "f", "d", "raw").get("kind") == "defect")
    check("blank_case 가 넘긴 kind 를 안 쓴다",
          blank_case("x", "t", "f", "d", "raw", kind="asset").get("kind") == "asset")

    # 봉인을 «못 쟀다» 와 «그대로다» 는 다른 색이어야 한다(fail-closed).
    #      ⚠️ 죽었는지만 보면 안 된다 — None 은 `!=` 비교에서도 죽어서, 옛 fail-open 코드를
    #         되돌려도 «엉뚱한 사유로» 빨개져 검사가 통과해 버린다(첫 판이 실제로 그랬다).
    #         그래서 **사유 문구**까지 본다.
    _real = globals()["source_digest"]

    def _seal_verdict(val):
        """(죽었나, 사유문구) — source_digest() 가 val 을 돌려줄 때."""
        globals()["source_digest"] = lambda *a, **k: val
        buf = io.StringIO()
        try:
            with contextlib.redirect_stderr(buf):
                _preflight_pass(sealed, "B5")
            return False, ""
        except SystemExit:
            return True, buf.getvalue()
        finally:
            globals()["source_digest"] = _real

    sealed = _at(copy.deepcopy(_ok_case()), "B4")
    sealed["source_digest"] = "aaaaaaaaaaaaaaaa"
    died, why = _seal_verdict(None)
    check("봉인을 못 재면(git 죽음) B5 통과를 막는다", died)
    check("  그리고 «못 쟀다» 라고 말한다(«바뀌었다» 가 아니라)", "다시 잴 수 없다" in why)
    died, why = _seal_verdict("bbbbbbbbbbbbbbbb")
    check("봉인이 다르면 막는다", died and "코드가 바뀌었다" in why)
    check("봉인이 같으면 안 막는다", not _seal_verdict("aaaaaaaaaaaaaaaa")[0])

    bites("대조군 삭제", lambda c: c["evidence"].__setitem__(
        slice(None), [e for e in c["evidence"] if e["kind"] != "control_capture"]), "대조군")
    bites("재현 성공 1회", lambda c: c["repro"].update(successes=1), "우연")
    bites("시뮬 미지정", lambda c: c["sim"].update(udid=None), "UDID")
    bites("결함·대조군이 같은 이미지", lambda c: [e.update(sha256="A") for e in c["evidence"]
                                          if e["kind"] == "control_capture"], "같은 이미지")
    bites("주석 캡처 없음", lambda c: c["evidence"].__setitem__(
        slice(None), [e for e in c["evidence"] if e["kind"] != "annotated"]), "표시(주석)")
    bites("게이트 로그 없음", lambda c: c["evidence"].__setitem__(
        slice(None), [e for e in c["evidence"] if e["kind"] != "gate"]), "게이트 로그")
    bites("수정 후 캡처 없음", lambda c: c["evidence"].__setitem__(
        slice(None), [e for e in c["evidence"] if e["kind"] != "after_capture"]), "수정 후 캡처")
    bites("계획서 경로 없음", lambda c: [e.pop("path") for e in c["evidence"] if e["kind"] == "plan"],
          "path 가 없다")
    bites("교체 기록이 반쪽", lambda c: [e.update(superseded_at="x") for e in c["evidence"]
                                    if e["kind"] == "test"], "반쪽")
    bites("교체를 적으며 원래 해시를 지움",
          lambda c: [e.update(superseded_at="x", superseded_sha256="Z", superseded_why="다시 찍었다") or
                     e.pop("sha256") for e in c["evidence"] if e["kind"] == "test"], "감사 기준점")
    bites("증거 해시 제거", lambda c: [e.pop("sha256") for e in c["evidence"] if e["kind"] == "test"],
          "sha256 이 없다")
    bites("검증자 한 명이 3표", lambda c: [e.update(verifier_id="same") for e in c["evidence"]
                                    if e["kind"] == "verifier"], "두 표")
    bites("핵심 판정 불일치", lambda c: [e.update(core="unsure") for e in c["evidence"]
                                 if e["kind"] == "verifier"][0:1], "만장일치")
    bites("단발 통과", lambda c: c["verify"].update(clean_streak=1), "clean_streak")
    # ★ 사람 예외(verify_override)는 **드러나 있어야만** 유효하다 — 사유 없는 예외는
    #   «조용히 게이트를 끈 것» 과 같아서 기록이 아니다. 이 뮤테이션이 그걸 잠근다.
    bites("사유 없는 사람 예외", lambda c: (c["verify"].update(clean_streak=1),
                                     c.__setitem__("verify_override", {"who": "누군가"})),
          "who·why")
    # ⚠️ 이 검사는 «한 명이 3표» 검사에 가려져 있었다(그 뮤테이션이 두 검사를 동시에 물어서,
    #    정족수 검사를 꺼도 셀프테스트가 초록이었다). 검증자를 정족수보다 한 명 적게 남겨 이 검사만 물게 한다.
    #    인원은 상수를 따른다 — 2명이라는 결정 자체는 _selftest_two_verifiers 가 따로 잠근다.
    bites("검증자가 정족수보다 한 명 적다", lambda c: c["evidence"].__setitem__(
        slice(None), [e for e in c["evidence"] if e["kind"] != "verifier"]
        + [e for e in c["evidence"] if e["kind"] == "verifier"][:REQUIRED_VERIFIERS - 1]), "서로 다른")
    bites("결함 캡처 없음", lambda c: c["evidence"].__setitem__(
        slice(None), [e for e in c["evidence"] if e["kind"] != "capture"]), "결함 캡처 0건")
    bites("회귀 테스트 없음", lambda c: c["evidence"].__setitem__(
        slice(None), [e for e in c["evidence"] if e["kind"] != "test"]), "회귀 테스트 증거 0건")
    bites("원인 증거 없음", lambda c: c["evidence"].__setitem__(
        slice(None), [e for e in c["evidence"] if e["kind"] != "cause"]), "근본 원인 증거 0건")
    bites("계획서 없음", lambda c: c["evidence"].__setitem__(
        slice(None), [e for e in c["evidence"] if e["kind"] != "plan"]), "수정 계획서 증거 0건")
    bites("cause 에 파일:라인 없음", lambda c: [e.update(note="저기가 문제임")
                                          for e in c["evidence"] if e["kind"] == "cause"], "파일:라인")
    bites("주석본에 원본 없음", lambda c: [e.pop("src") for e in c["evidence"]
                                   if e["kind"] == "annotated"], "원본 캡처 src")
    bites("검증자 신원 없음", lambda c: [e.pop("verifier_id") for e in c["evidence"]
                                  if e["kind"] == "verifier"], "verifier_id 가 없다")
    bites("핵심 판정 필드 없음", lambda c: [e.pop("core") for e in c["evidence"]
                                    if e["kind"] == "verifier"], "core(핵심 현상 소멸)")
    bites("보고서 증거 없음", lambda c: c["evidence"].__setitem__(
        slice(None), [e for e in c["evidence"] if e["kind"] != "report"]), "보고서 증거 0건")
    bites("게이트가 초록이 아님", lambda c: c.update(gate="RED"), "gate=RED")
    bites("재현 미확정", lambda c: c["repro"].update(confirmed=False), "confirmed=false")
    bites("레시피 없음", lambda c: c["repro"].update(recipe=None), "재현 레시피 없음")
    bites("성공 시도 기록 없음", lambda c: c["evidence"].__setitem__(
        slice(None), [e for e in c["evidence"] if e["kind"] != "repro_run"]), "시도 기록(repro_run)")
    bites("기대동작 출처 없음", lambda c: c["expected"].update(ref=None), "출처(source·ref)")
    bites("기대동작 출처가 이상함", lambda c: c["expected"].update(source="느낌"), "source 불명")
    bites("증거 종류 이상함", lambda c: c["evidence"].append({"kind": "느낌", "at": "x"}), "kind 불명")
    bites("단계 상태 이상함", lambda c: c["phases"]["B1"].update(state="아마도"), "state 불명")
    bites("케이스 상태 이상함", lambda c: c.update(status="아마도"), "status 불명")
    bites("결말 이상함", lambda c: c.update(resolution="대충"), "resolution 불명")
    bites("닫혔는데 결말 없음", lambda c: c.update(status="closed"), "짝이어야")
    bites("결말을 몰래 바꿈", lambda c: c.update(status="closed", resolution="fixed",
                                          closed_as="wontfix"), "미리 정한 resolution")

    dup = copy.deepcopy(_ok_case())
    check("id 중복을 잡는다", any("id 중복" in e for e in validate(
        {"schema_version": SCHEMA_VERSION, "cases": [dup, copy.deepcopy(dup)]})))
    check("schema_version 을 잡는다", any("schema_version" in e for e in validate(
        {"schema_version": 99, "cases": []})))
    bites("시나리오 비었음", lambda c: c["scenarios"].update(path=None), "시나리오")
    bites("순서 역행", lambda c: _touch(c, "B2", "unknown"), "I-6")
    bites("⛔ 미해소", lambda c: c["blocks"].append(
        {"id": "B1", "q": "?", "opened_at": "x", "resolved_at": None, "answer": None}), "I-5")
    bites("na 남용(B2 건너뛰기)", lambda c: _touch(c, "B2", "na"), "건너뛸 수 없다")
    bites("na 인데 결말이 fixed", lambda c: (_touch(c, "B3", "na"),
                                  c.update(resolution="fixed")), "고치지 않는 결말")

    # 결말별 요구 증거
    def closed(c, kind):
        c["resolution"] = c["closed_as"] = kind
        c["status"] = "closed"

    bites("fixed 인데 단계 미완", lambda c: (closed(c, "fixed"), _touch(c, "B5", "unknown")),
          "B1~B6 전부 pass")
    bites("닫혔는데 단계 미완", lambda c: (closed(c, "server_side"),
                                 c["evidence"].append({"kind": "probe", "at": "x", "note": "p"}),
                                 _touch(c, "B5", "unknown")), "닫혔는데")
    c = copy.deepcopy(_ok_case())
    c["resolution"] = "server_side"
    for p in ("B3", "B4", "B5"):
        _touch(c, p, "na")
    closed(c, "server_side")
    check("server_side 는 프로브 증거를 요구", any("프로브" in e for e in errs_of(c)))
    c["evidence"].append({"kind": "probe", "at": "x", "note": "서버가 그 값을 준다"})
    check("프로브 붙이면 성함: " + "; ".join(errs_of(c)), not errs_of(c))
    c["evidence"] = [e for e in c["evidence"] if e["kind"] != "capture"]
    check("수정 없는 결말도 화면 캡처는 요구", any("화면 재현 캡처" in e for e in errs_of(c)))
    # ── 서버 탓 결말은 B2 를 «프로브로 재현» 으로 대신한다 ──
    #    기기 재현을 끝까지 요구하면, 오늘 서버가 그 화면에 도달하지 않는 케이스는 B6 까지
    #    통과하고도 영영 안 닫힌다(그런 케이스가 실제로 있었다). 면제가 아니라 **대체**라는 것을
    #    아래 음성 대조 넷이 지킨다 — 프로브가 없거나 결말이 다르면 그대로 막혀야 한다.
    def _ss(probe=True, capture=True, resolution="server_side"):
        x = _at(copy.deepcopy(_ok_case()), "B1")
        _touch(x, "B2", "na", "서버 응답 프로브로 재현 — probe.json")
        for q in ("B3", "B4", "B5"):
            _touch(x, q, "na", "server_side — 고치지 않는 결말")
        _touch(x, "B6", "pass")
        x["resolution"] = resolution
        if probe:
            x["evidence"].append({"kind": "probe", "at": "x",
                                  "note": "GET /sample/session — 응답 원문에 그 값이 있다"})
        if not capture:
            x["evidence"] = [e for e in x["evidence"] if e["kind"] != "capture"]
        return x

    _p = _ss()
    check("server_side 가 B2 를 프로브로 대신한다: " + "; ".join(errs_of(_p)), not errs_of(_p))
    _pc = _ss(); closed(_pc, "server_side")
    check("  그대로 닫힌다: " + "; ".join(errs_of(_pc)), not errs_of(_pc))
    _pr = _ss(); _touch(_pr, "B6", "unknown")
    check("  route 가 B2 로 되돌아가지 않고 B6 를 가리킨다", route_case(_pr)[1][0] == "B6")
    check("  render 가 na 칸을 그린다(생성물이 안 깨진다)",
          "—" in render({"schema_version": SCHEMA_VERSION, "cases": [_pr]}))
    check("  음성 — 프로브가 없으면 B2=na 가 막힌다",
          any("프로브 증거가 붙어 있을 때만" in e for e in errs_of(_ss(probe=False))))
    check("  음성 — 결말이 fixed 면 B2=na 가 막힌다",
          any("B2 는 건너뛸 수 없다" in e for e in errs_of(_ss(resolution="fixed"))))
    _nc = _ss(capture=False); closed(_nc, "server_side")
    check("  음성 — 신고 캡처가 없으면 닫히지 않는다",
          any("화면 재현 캡처" in e for e in errs_of(_nc)))
    _nb = _ss(); _touch(_nb, "B1", "na")
    check("  음성 — B1 은 여전히 못 건너뛴다",
          any("B1 는 건너뛸 수 없다" in e for e in errs_of(_nb)))

    # 발급처는 `set-resolution` 하나다 — 손으로 못 주는 규칙은 그대로 두고 여기만 연다.
    def _run_setres(case, kind="server_side"):
        st = {"schema_version": SCHEMA_VERSION, "cases": [case]}
        with _tf.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump(st, fh)
            tmp = fh.name
        try:
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                cmd_set_resolution(type("A", (), {"case": case["id"], "kind": kind,
                                                  "file": tmp})(), st)
            rc = 0
        except SystemExit as exc:
            rc = exc.code or 0
        finally:
            for x in (tmp, os.path.join(os.path.dirname(tmp) or ".", "cases-status.md")):
                if os.path.exists(x):
                    os.unlink(x)
        return rc

    def _pending(probe=True, capture=True):
        x = _at(copy.deepcopy(_ok_case()), "B1")
        if probe:
            x["evidence"].append({"kind": "probe", "at": "x", "note": "응답 원문",
                                  "path": "probe.json"})
        if not capture:
            x["evidence"] = [e for e in x["evidence"] if e["kind"] != "capture"]
        return x

    _c1 = _pending()
    check("set-resolution server_side 가 B2 를 na 로 발급한다",
          _run_setres(_c1) == 0 and phase(_c1, "B2") == "na")
    check("  그 note 가 어느 프로브인지 적는다", "probe.json" in _c1["phases"]["B2"]["note"])
    _c2 = _pending(probe=False)
    check("  음성 — 프로브가 없으면 거부하고 B2 를 안 건드린다",
          _run_setres(_c2) != 0 and phase(_c2, "B2") == "unknown")
    _c3 = _pending(capture=False)
    check("  음성 — 신고 캡처가 없어도 거부한다",
          _run_setres(_c3) != 0 and phase(_c3, "B2") == "unknown")
    _c4 = _pending()
    check("  음성 — 다른 «고치지 않는 결말» 은 B2 를 그대로 둔다",
          _run_setres(_c4, "wontfix") == 0 and phase(_c4, "B2") == "unknown")

    # 보고서 쪽도 같은 잠금을 둔다 — 캡처는 _closure_errs 가 한 번 더 보지만 보고서는
    # I-4 하나뿐이라, 그 줄에 `not is_no_fix(c)` 가 붙는 순간 «안 고친 케이스는 보고서 없이
    # 닫힌다» 가 되고 아무도 안 짖는다. 신고한 사람에게 답이 안 가는 자리다.
    c2 = copy.deepcopy(_ok_case())
    c2["resolution"] = "server_side"
    for _p in ("B3", "B4", "B5"):
        _touch(c2, _p, "na")
    c2["evidence"].append({"kind": "probe", "at": "x", "note": "서버가 그 값을 준다"})
    closed(c2, "server_side")
    check("전제: 그 케이스가 성해야", not errs_of(c2))
    c2["evidence"] = [e for e in c2["evidence"] if e["kind"] != "report"]
    check("수정 없는 결말도 보고서는 요구", any("보고서 증거" in e for e in errs_of(c2)))

    def no_fix_case(kind):
        c = copy.deepcopy(_ok_case())
        c["resolution"] = kind
        for p in ("B3", "B4", "B5"):
            _touch(c, p, "na")
        c["closed_as"], c["status"] = kind, "closed"
        return c

    check("not_a_defect 는 사용자 동의를 요구",
          any("사용자 동의" in e for e in errs_of(no_fix_case("not_a_defect"))))
    c = no_fix_case("not_a_defect")
    c["blocks"] = [{"id": "BLK1", "q": "의도된 동작으로 닫을까요?", "opened_at": "x",
                    "resolved_at": "y", "answer": "네 의도된 동작입니다"}]
    check("동의 붙이면 성함: " + "; ".join(errs_of(c)), not errs_of(c))
    check("cannot_reproduce 는 3회 시도를 요구",
          any("시도 3회" in e for e in errs_of(no_fix_case("cannot_reproduce"))))
    cr = no_fix_case("cannot_reproduce")
    cr["repro"].update(attempts=3)
    check("cannot_reproduce 는 사용자에게 물은 기록을 요구",
          any("조건을 물은" in e for e in errs_of(cr)))

    # 라운드·전이 — 수렴 기준은 **HIGH 0**. MEDIUM·LOW 는 streak 을 안 깬다.
    c = copy.deepcopy(_ok_case())
    c9 = apply_verify_round(copy.deepcopy(c), 3, high=1)
    check("HIGH 발견은 B4 로 되돌아감", route_case(c9)[1][0] == "B4")
    check("HIGH 발견은 게이트를 미확인으로", c9["gate"] == "UNKNOWN")
    check("HIGH 발견은 결박을 푼다", c9["source_digest"] is None)
    check("HIGH 발견은 연속을 끊는다", c9["verify"]["clean_streak"] == 0)
    c10 = apply_verify_round(copy.deepcopy(c), 3, high=0)
    check("HIGH 0 라운드는 B4 를 안 건드림", phase(c10, "B4") == "pass")
    check("HIGH 0 라운드는 연속을 올린다", c10["verify"]["clean_streak"] == 3)
    # ★ 완화의 본체 — MEDIUM·LOW 는 streak 을 안 깨되 **개수가 원장에 남는다.**
    #   둘 중 하나라도 빠지면 이 완화는 검사를 끈 것이 된다.
    c11 = apply_verify_round(copy.deepcopy(c), 3, high=0, medium=1, low=3)
    check("MEDIUM·LOW 가 연속을 깼다", c11["verify"]["clean_streak"] == 3)
    check("MEDIUM·LOW 가 B4 를 되돌렸다", phase(c11, "B4") == "pass")
    check("남은 MEDIUM·LOW 개수가 원장에 안 남았다", open_medium_low(c11) == (1, 3))
    c12 = apply_verify_round(copy.deepcopy(c), 3, high=2, medium=0, low=0)
    check("HIGH 가 있는데도 남은 개수를 안 지웠다", open_medium_low(c12) == (0, 0))
    try:
        apply_verify_round(copy.deepcopy(c), 2, 0)
        fails.append("같은 라운드 중복이 통과했다")
    except ValueError:
        pass
    # ⚠️ bool 은 int 의 하위형이라 옛 `clean=True` 가 조용히 «HIGH 1건» 으로 읽힌다(뜻이 뒤집힌다).
    for bad, label in ((True, "clean=True"), (False, "clean=False"), (-1, "음수"), ("0", "문자열")):
        try:
            apply_verify_round(copy.deepcopy(c), 3, bad)
            fails.append(f"{label} 을(를) HIGH 개수로 받았다")
        except ValueError:
            pass

    # HIGH 0 두 번이면 수렴이 **실제로 열려야** 한다(느슨하게만 하고 문은 안 열리면 소용없다).
    conv = copy.deepcopy(_ok_case())
    conv["verify"] = {"rounds": 0, "clean_streak": 0, "open_medium": 0, "open_low": 0, "deferred": []}
    apply_verify_round(conv, 1, 0)
    apply_verify_round(conv, 2, 0, low=2)          # LOW 가 섞여도 수렴은 열린다
    check("HIGH 0 두 번인데 연속이 2 가 아니다", conv["verify"]["clean_streak"] == 2)
    check("수렴했는데 B5=pass 가 거부된다: " + "; ".join(e for e in errs_of(conv) if "I-3" in e),
          not [e for e in errs_of(conv) if "I-3" in e])

    # ── I-11 남은 MEDIUM·LOW 가 증발하지 않는가 — 이 완화가 치르는 값 ─────────────
    #    HIGH 만 보고 넘어가는 대신, 남은 것을 «개수 + 무엇이» 로 들고 있어야 B6 가 열린다.
    #    이 검사가 없으면 위의 완화는 그냥 검사를 끈 것이다.
    def carried(medium=0, low=0, notes=()):
        cc = copy.deepcopy(_ok_case())             # B1~B6 전부 pass · 라운드 2
        cc["verify"].update(open_medium=medium, open_low=low, deferred=[dict(n) for n in notes])
        return cc

    three = [{"id": f"DEF{i}", "round": 2, "severity": "low",
              "note": f"스낵바가 반 박자 늦게 뜬다({i})", "at": "x"} for i in (1, 2, 3)]
    check("전제: 남은 것이 없으면 그대로 성해야: " + "; ".join(errs_of(carried())), not errs_of(carried()))
    check("남은 LOW 를 개수만 적고 B6=pass 로 닫았다", any("I-11" in e for e in errs_of(carried(low=3))))
    check("남은 것을 다 적었는데 거부한다(양성 대조): " + "; ".join(errs_of(carried(low=3, notes=three))),
          not errs_of(carried(low=3, notes=three)))
    check("3건 중 2건만 적었는데 통과했다", any("I-11" in e for e in errs_of(carried(low=3, notes=three[:2]))))
    check("옛 라운드 메모로 이번 라운드를 덮었다",
          any("I-11" in e for e in errs_of(carried(low=3, notes=[dict(d, round=1) for d in three]))))
    check("severity 를 섞어 개수만 맞췄는데 통과했다",
          any("I-11" in e for e in errs_of(carried(
              low=3, notes=[three[0], three[1], dict(three[2], severity="medium")]))))
    check("MEDIUM 이 남았는데 LOW 메모로 때웠다",
          any("I-11" in e for e in errs_of(carried(medium=1, notes=[three[0]]))))
    check("내용 없는 메모를 받았다",
          any("내용이 없다" in e for e in errs_of(carried(low=1, notes=[dict(three[0], note="LOW")]))))
    check("severity 불명을 받았다",
          any("severity 불명" in e for e in errs_of(carried(low=1, notes=[dict(three[0], severity="아마도")]))))
    check("라운드 없는 메모를 받았다", any("라운드가 없다" in e for e in errs_of(
        carried(low=1, notes=[{k: v for k, v in three[0].items() if k != "round"}]))))
    # ⚠️ 막는 자리는 **B6** 다. set-verify 시점에 막으면 「LOW 가 남은 라운드」를 아예 못 적어서
    #   사람이 개수를 0 으로 적는 쪽으로 도망간다 — 그게 증발의 원래 경로다.
    mid = carried(low=3)
    _touch(mid, "B5", "wip")
    _touch(mid, "B6", "unknown")
    check("B6 전인데 남은 LOW 때문에 거부했다", not any("I-11" in e for e in errs_of(mid)))
    # 대신 라우터가 미리 말해 준다 — 안 그러면 B6 에 가서야 막히고 이유가 안 보인다.
    _touch(mid, "B5", "pass")
    kind, payload = route_case(mid)
    check(f"라우터가 남은 LOW 를 안 알려준다: {payload}",
          kind == "ACTION" and payload[0] == "B6" and "LOW 3" in payload[2])
    zero = copy.deepcopy(mid)
    zero["verify"].update(open_medium=0, open_low=0)
    check("남은 게 없는데 라우터가 잔여를 말한다(양성 대조)", "남은" not in route_case(zero)[1][2])
    # 옛 원장(키 자체가 없는 케이스)은 그대로 성해야 한다 — 70건이 이미 그 모양이다.
    old = copy.deepcopy(_ok_case())
    old["verify"] = {"rounds": 2, "clean_streak": 2}
    check("옛 원장 모양을 거부한다: " + "; ".join(errs_of(old)), not errs_of(old))

    # ── I-12 측정 필드 — 빠진 필드는 **새 레코드만** 거부하고, 옛 레코드는 그대로 지난다.
    #    두 방향을 다 본다: 새 케이스에서 하나씩 빼면 빨개지고, 같은 것을 옛 케이스에서 빼면 초록이다.
    #    한쪽만 보면 «요건을 꺼 둔 것» 과 «요건이 옛 원장까지 덮친 것» 이 같은 색이 된다.
    def _i12(c):
        return [e for e in errs_of(c) if "I-12" in e]

    def _new(fn=None):
        c = _ok_new_case()
        if fn:
            fn(c)
        return c

    def _old(fn=None):
        c = copy.deepcopy(_ok_case())
        if fn:
            fn(c)
        return c

    check("새 케이스 모양이 성해야 한다: " + "; ".join(errs_of(_new())), not errs_of(_new()))
    check("전제: 옛 케이스에는 측정 필드가 하나도 없다",
          not any(k in _ok_case() for k in ("metrics_rev", "cause_layer", "closed_at"))
          and "history" not in _ok_case()["verify"])
    check("새 케이스가 B3=pass 인데 책임 층 없이 지나갔다",
          any("책임 층" in e for e in _i12(_new(lambda c: c.update(cause_layer=None)))))
    check("  옛 케이스는 책임 층 없이 지나야 한다: " + "; ".join(_i12(_old())), not _i12(_old()))

    def _before_b3(c):
        c["cause_layer"] = None
        for q in ("B3", "B4", "B5", "B6"):
            c["phases"][q] = {"state": "unknown", "at": None, "note": ""}
    check("새 케이스가 B3 전인데 책임 층을 벌써 요구한다", not _i12(_new(_before_b3)))
    check("모르는 책임 층을 받았다(옛 케이스도 값은 본다)",
          any("cause_layer 불명" in e for e in _i12(_old(lambda c: c.update(cause_layer="느낌")))))
    check("metrics_rev 가 이상한데 받았다",
          any("metrics_rev 불명" in e for e in _i12(_new(lambda c: c.update(metrics_rev="1")))))
    check("새 케이스 라운드 이력이 빠졌는데 지나갔다",
          any("라운드 이력이 빠졌다" in e for e in _i12(_new(lambda c: c["verify"]["history"].pop(0)))))
    check("새 케이스에 이력 키가 아예 없는데 지나갔다",
          any("history 가 없다" in e for e in _i12(_new(lambda c: c["verify"].pop("history")))))
    _partial = _old(lambda c: c["verify"].update(history=[_hist(2, mode="code_capture")]))
    check("옛 케이스는 이 변경 뒤 라운드만 이력이 있어도 지나야 한다: " + "; ".join(_i12(_partial)),
          not _i12(_partial))
    for _name, _mut, _needle in (
            ("방식 없음", lambda h: h.pop("mode"), "mode 불명"),
            ("모르는 방식", lambda h: h.update(mode="느낌"), "mode 불명"),
            ("검증자 수 음수", lambda h: h.update(verifiers=-1), "verifiers"),
            ("검증자 수 bool", lambda h: h.update(verifiers=True), "verifiers"),
            ("HIGH 없음", lambda h: h.pop("high"), "high"),
            ("시각 없음", lambda h: h.update(at="x"), "at 이 시각이 아니다"),
            ("b5 문자열", lambda h: h.update(b5="yes"), "b5"),
            ("모르는 발견 주체", lambda h: h.update(found_by={"느낌": 0}), "모르는 주체"),
            ("발견 주체 합이 HIGH 와 다름", lambda h: h.update(high=1), "발견 주체 합"),
            ("발견 주체 dict 아님", lambda h: h.update(found_by=[]), "found_by 는 dict"),
            ("라운드 번호가 rounds 보다 큼", lambda h: h.update(round=3), "보다 크다")):
        for _who, _mk in (("새", _new), ("옛", _old)):
            def _mut_case(c, _m=_mut):
                if "history" not in c["verify"]:
                    c["verify"]["history"] = [_hist(1), _hist(2, mode="code_capture")]
                _m(c["verify"]["history"][-1])
            check(f"{_who} 케이스 라운드 이력 «{_name}» 을 받았다",
                  any(_needle in e for e in _i12(_mk(_mut_case))))
    check("라운드 이력 순서 역행을 받았다",
          any("순서" in e for e in _i12(_new(lambda c: c["verify"]["history"].reverse()))))
    # 닫힌 시각 — 새 케이스만 «없다» 를 거부하고, 있으면 누구든 모양·짝을 본다.
    def _closed(c):
        c["resolution"] = c["closed_as"] = "fixed"
        c["status"] = "closed"
    check("새 케이스가 closed_at 없이 닫혔다", any("closed_at 이 없다" in e for e in _i12(_new(_closed))))
    _stamped = _new(lambda c: (_closed(c), c.update(closed_at="2026-10-02T12:00:00+0900")))
    check("closed_at 을 찍은 새 케이스를 거부했다: " + "; ".join(errs_of(_stamped)), not errs_of(_stamped))
    check("  옛 케이스는 closed_at 없이 닫혀도 지나야 한다", not _i12(_old(_closed)))
    check("열린 케이스에 closed_at 이 남았는데 받았다",
          any("닫힌 케이스가 아니다" in e for e in _i12(_old(lambda c: c.update(closed_at="2026-10-02T12:00:00+0900")))))
    check("closed_at 모양이 틀렸는데 받았다",
          any("closed_at 형식" in e for e in _i12(_old(lambda c: (_closed(c), c.update(closed_at="어제"))))))

    # 라운드 전이가 이력을 남기는가 — `mode` 를 주면 한 줄, 안 주면 0 줄(옛 라운드 흉내).
    _ap = _at(_new(), "B4")
    _ap["verify"] = {"rounds": 0, "clean_streak": 0, "open_medium": 0, "open_low": 0, "deferred": [],
                     "history": []}
    apply_verify_round(_ap, 1, 1, 2, 3, mode="device", verifiers=3, found_by={"verifier": 1})
    _h1 = verify_history(_ap)[-1] if verify_history(_ap) else {}
    check("mode 를 준 라운드가 이력을 안 남겼다", len(verify_history(_ap)) == 1)
    check("  이력이 그 라운드의 값을 안 담았다: " + repr(_h1),
          (_h1.get("round"), _h1.get("mode"), _h1.get("verifiers"), _h1.get("high"), _h1.get("medium"),
           _h1.get("low"), _h1.get("found_by"), _h1.get("b5")) == (1, "device", 3, 1, 2, 3, {"verifier": 1}, True))
    check("  이력에 시각이 없다", _is_ts(_h1.get("at")))
    _ap2 = copy.deepcopy(_ap)
    apply_verify_round(_ap2, 2, 0)
    check("mode 없이 적은 라운드가 이력을 남겼다", len(verify_history(_ap2)) == 1)
    check("  그 모양을 새 케이스는 거부해야 한다(이력 누락)",
          any("라운드 이력이 빠졌다" in e for e in _i12(_ap2)))
    for _lbl, _kw in (("모르는 방식", {"mode": "느낌", "verifiers": 3}),
                      ("검증자 수 없음", {"mode": "device", "verifiers": None}),
                      ("HIGH 1 인데 발견 주체 없음", {"mode": "device", "verifiers": 3, "found_by": {}}),
                      ("HIGH 0 인데 발견 주체 있음", {"mode": "device", "verifiers": 3, "found_by": {"codex": 1}}),
                      ("모르는 발견 주체", {"mode": "device", "verifiers": 3, "found_by": {"느낌": 1}})):
        _x = copy.deepcopy(_ap)
        _high = 0 if _lbl.startswith("HIGH 0") else 1
        try:
            apply_verify_round(_x, 2, _high, **_kw)
            fails.append(f"라운드 전이가 «{_lbl}» 을 받았다")
        except ValueError:
            pass
        check(f"  «{_lbl}» 거부가 상태를 바꿨다", _x["verify"]["rounds"] == 1 and len(verify_history(_x)) == 1)
    _fb = copy.deepcopy(_ap)
    apply_verify_round(_fb, 2, 3, mode="code_capture", verifiers=3,
                       found_by={"verifier": 1, "codex": 2, "gate": 0})
    check("발견 주체에서 0 칸을 안 걸렀다",
          (verify_history(_fb) or [{}])[-1].get("found_by") == {"verifier": 1, "codex": 2})

    # ── 고쳐 쓰기(--amend) — Codex 가 찾은 숨은 HIGH 로 가장 최근 라운드를 다시 계산한다.
    #    안내가 라운드를 적은 **뒤에** 나오므로, 이 길이 없으면 Codex 가 HIGH 를 찾아도 그 라운드가 클린으로 남는다.
    def _amendable(high=0, medium=6, low=4, found_by=None):
        x = _at(_new(), "B4")
        x["phases"]["B5"] = {"state": "wip", "at": "2026-10-02T09:00:00+0900", "note": ""}
        x["verify"] = {"rounds": 1, "clean_streak": 0 if high else 1, "open_medium": medium, "open_low": low,
                       "deferred": [], "rounds_b5": 1,
                       "history": [_hist(1, high=high, medium=medium, low=low, found_by=found_by)]}
        x["source_digest"] = "deadbeefdeadbeef"
        return x

    _am = _amendable()
    amend_verify_round(_am, 1, 1, 5, 4, {"codex": 1})
    _ah = (verify_history(_am) or [{}])[0]
    check("고쳐 쓴 라운드의 값이 안 바뀌었다: " + repr(_ah),
          (_ah.get("high"), _ah.get("medium"), _ah.get("low"), _ah.get("found_by")) == (1, 5, 4, {"codex": 1}))
    check("  고치기 전 값이 안 남았다",
          _ah.get("amended_from") == {"high": 0, "medium": 6, "low": 4, "found_by": {}} and _is_ts(_ah.get("amended_at")))
    check("  클린 판정을 다시 안 계산했다(연속 0 · B4 wip · 게이트·결박 해제)",
          _am["verify"]["clean_streak"] == 0 and phase(_am, "B4") == "wip"
          and _am["gate"] == "UNKNOWN" and _am["source_digest"] is None)
    check("  남은 MEDIUM·LOW 개수를 안 고쳤다", open_medium_low(_am) == (5, 4))
    check("  고쳐 쓴 케이스가 원장 검사를 깼다: " + "; ".join(errs_of(_am)), not errs_of(_am))
    _am2 = _amendable(high=1, found_by={"verifier": 1})
    amend_verify_round(_am2, 1, 2, 6, 4, {"verifier": 1, "codex": 1})
    check("원래 주체에 codex 를 더한 고쳐 쓰기를 못 받는다",
          (verify_history(_am2) or [{}])[0].get("found_by") == {"verifier": 1, "codex": 1})

    def _no_hist():
        x = _amendable()
        x["verify"]["history"] = []
        return x

    def _after_human():
        x = _amendable()
        x["verify_override"] = {"who": "reviewer", "why": "여기서 멈춘다", "rounds_done": 1}
        return x

    for _lbl, _args, _mk in (
            ("가장 최근이 아닌 라운드", (2, 1, 6, 4, {"codex": 1}), _amendable),
            ("HIGH 를 안 늘림", (1, 0, 6, 4, {}), _amendable),
            ("codex 가 아닌 주체로 늘림", (1, 1, 6, 4, {"verifier": 1}), _amendable),
            ("원래 주체를 바꿈", (1, 2, 6, 4, {"codex": 2}), lambda: _amendable(high=1, found_by={"verifier": 1})),
            ("이력 없는 라운드", (1, 1, 6, 4, {"codex": 1}), _no_hist),
            ("사람 판단 뒤", (1, 1, 6, 4, {"codex": 1}), _after_human)):
        _x = _mk()
        _before = copy.deepcopy(_x)
        try:
            amend_verify_round(_x, *_args)
            fails.append(f"고쳐 쓰기가 «{_lbl}» 를 받았다")
        except ValueError:
            pass
        check(f"  «{_lbl}» 거부가 상태를 바꿨다", _x == _before)

    # 지표 — 정의가 계획서 집계와 같은지 합성 원장으로 못박는다.
    _m_old = copy.deepcopy(_ok_case())
    _m_old["id"] = "m-old"
    _m_old["verify_override"] = {"who": "reviewer", "why": "부하로 멈춤", "rounds_done": 2}
    _m_new = _ok_new_case()
    _m_new["id"] = "m-new"
    _m_new["verify"]["history"] = [_hist(1, high=1, found_by={"codex": 1}), _hist(2), _hist(3, mode="code_capture")]
    _m_new["verify"].update(rounds=3, rounds_b5=3)
    _m_new["cause_layer"] = "cubit"
    _closed(_m_new)
    _m_new["reported"]["at"] = "2026-10-02T10:00:00+0900"
    _m_new["closed_at"] = "2026-10-02T13:00:00+0900"
    _m_old["reported"]["at"] = "2026-09-20T10:00:00+0900"      # 날짜 코호트가 오늘 날짜에 안 기대게
    _m_park = blank_case("m-park", "t", "f", None, "신고 원문 그대로")
    _m_park["reported"]["at"] = "2026-10-01T09:00:00+0900"
    _m_park["status"], _m_park["parked_reason"] = "parked", "디자이너 답 대기"
    _m_park["blocks"] = [{"id": "BLK1", "q": "?", "opened_at": "2026-10-02T10:00:00+0900",
                          "resolved_at": "2026-10-02T12:30:00+0900", "answer": "네"}]
    _rep = metrics_report({"schema_version": SCHEMA_VERSION, "cases": [_m_old, _m_new, _m_park]},
                          since="2026-10-01")
    _all = _rep["cohorts"]["all"]
    check("지표: 검증 라운드가 있는 케이스 수", _all["verify_reached"] == 2)
    check("지표: 라운드 중앙값·평균", _all["verify_rounds_median"] == 2.5 and _all["verify_rounds_mean"] == 2.5)
    check("지표: override 비율(검증 라운드가 있는 케이스 중)", _all["override"] == 1 and _all["override_ratio"] == 0.5)
    check("지표: park 비율(전체 중)", _all["parked"] == 1 and _all["parked_ratio"] == round(1 / 3, 3))
    check("지표: 발견 주체별 HIGH",
          _all["history_high_by_found_by"] == {"verifier": 0, "codex": 1, "gate": 0, "human": 0})
    check("지표: 마지막 HIGH 이후 라운드(이력이 다 있는 케이스만)",
          _all["history_complete_cases"] == 1 and _all["rounds_after_last_high_mean"] == 2)
    check("지표: 이력 방식 분포", _all["history_mode"] == {"code_capture": 1, "device": 2})
    check("지표: 책임 층 분포", _all["cause_layer"] == {"cubit": 1})
    check("지표: 닫힘까지 걸린 시간", _all["closed_with_closed_at"] == 1 and _all["hours_to_close_median"] == 3.0)
    check("지표: ⛔ 해소 시간", _all["blocks_resolved"] == 1 and _all["block_resolve_hours_median"] == 2.5)
    # 옛 케이스 라운드 2 하나 + 새 케이스 라운드 1·2(새 케이스는 B5 라운드마다 표를 건다) = 3명짜리 라운드 셋
    check("지표: 검증자 증거로 센 라운드별 인원", _all["verifiers_per_round_from_evidence"] == {3: 3})
    check("지표: 새 케이스 코호트가 표지로 갈린다", _rep["cohorts"]["metrics_rev"]["cases"] == 2)
    check("지표: 날짜 코호트(그 날짜 이후 접수만)", _rep["cohorts"]["reported_since_2026-10-01"]["cases"] == 2
          and _rep["cohorts"]["all"]["cases"] == 3)

    # ── B5 종료 조건·상한 — 새 케이스(표지)만 라운드 상한 규칙을 따르고, 옛 케이스는 예전 규칙(연속 2 · 상한을 넘어야 STOP)이다. 두 방향을 같이
    #    봐야 «새 규칙이 꺼졌다» 와 «옛 케이스까지 덮쳤다» 가 다른 색이 된다.
    def _era(rounds, streak=0, marked=True):
        """B4 pass · B5 wip · B5 라운드 `rounds` 개(rounds = [(방식, HIGH), …]).
        marked=True 면 새 케이스(표지·책임 층·라운드마다 이력), False 면 옛 케이스(표지·이력 없음)."""
        x = _at_cap(rounds_b5=len(rounds), streak=streak)
        if marked:
            x["metrics_rev"], x["cause_layer"], x["closed_at"] = METRICS_REV, "ui", None
            x["verify"]["history"] = [_hist(i + 1, mode=m, high=h, found_by={"verifier": h} if h else None)
                                      for i, (m, h) in enumerate(rounds)]
            # 새 케이스는 B5 라운드마다 정족수 이상의 격리 검증자 표가 있어야 한다 — 라운드마다 건다.
            #   여기서는 옛 원장처럼 3명씩 건다(정족수 2명보다 많은 기록도 그대로 지나야 한다).
            x["evidence"] = [e for e in x["evidence"] if e["kind"] != "verifier"] + [
                {"kind": "verifier", "at": "x", "note": "", "round": r, "verifier_id": f"v{i}", "core": "yes"}
                for r in range(1, len(rounds) + 1) for i in (1, 2, 3)]
        return x

    def _b5_pass_errs(x):
        y = copy.deepcopy(x)
        _touch(y, "B5", "pass")
        return errs_of(y)

    D, R = "device", "code_capture"
    for _name, _rounds, _ok in (
            ("기기 클린 → 정독 클린 = 2라운드 통과", [(D, 0), (R, 0)], True),
            ("기기 HIGH → 고침 → 기기 클린 = 2라운드 통과", [(D, 1), (D, 0)], True),
            ("기기 HIGH → 고침 → 정독 클린 = 아직(라운드 3 은 기기로)", [(D, 1), (R, 0)], False),
            ("기기 HIGH → 고침 → 정독 클린 → 기기 클린 = 3라운드 통과", [(D, 1), (R, 0), (D, 0)], True),
            ("기기 HIGH 두 번 → 라운드 3 기기 클린 = 3라운드 통과", [(D, 1), (D, 1), (D, 0)], True),
            ("기기 클린 한 라운드뿐 = 아직(2라운드 이상)", [(D, 0)], False),
            ("정독만 두 라운드 = 아직(기기 라운드 없음)", [(R, 0), (R, 0)], False)):
        _x = _era(_rounds)
        check(f"종료 조건 «{_name}» 판정이 틀렸다: {b5_pass_problems(_x)}", (not b5_pass_problems(_x)) is _ok)
        _e = _b5_pass_errs(_x)
        check(f"  «{_name}» 의 B5 통과를 원장이 다르게 받았다: " + "; ".join(_e), (not _e) is _ok)
    _r = route_case(_era([(D, 0), (R, 0)]))
    check(f"통과 조건을 채웠는데 라우터가 B5 pass 를 안내하지 않는다: {_r}",
          _r[0] == "ACTION" and _r[1][0] == "B5" and "통과 조건을 채웠다" in _r[1][2])
    _r = route_case(_era([(D, 0)]))
    check(f"기기 클린 뒤 라우터가 정독 라운드로 채워도 된다고 안내하지 않는다: {_r}",
          _r[0] == "ACTION" and "--mode code_capture" in _r[1][2])
    _r = route_case(_era([(D, 1), (R, 0)]))
    check(f"고친 뒤 정독만 돈 케이스에 라우터가 다음 라운드를 기기로 안내하지 않는다: {_r}",
          _r[0] == "ACTION" and "--mode device" in _r[1][2])
    _cap = [(D, 1), (R, 0), (R, 0)]
    _r = route_case(_era(_cap))
    check(f"3라운드째에도 못 채웠는데 4라운드로 보낸다: {_r}", _r[0] == "STOP" and "상한" in _r[1])
    check("  상한 STOP 이 사람 판단 종료를 안내하지 않는다", "verify-close" in str(_r[1]))
    _r = route_case(_era(_cap, streak=2, marked=False))
    check(f"옛 케이스(표지 없음)를 새 상한으로 멈췄다: {_r}", _r[0] == "ACTION" and _r[1][0] == "B5")
    _r = route_case(_closed_by_human(_era(_cap)))
    check(f"상한에서 사람 판단 종료를 적었는데 STOP 이다: {_r}", _r[0] == "ACTION" and "사람 판단 종료" in _r[1][2])
    _four = _era([(D, 1), (D, 1), (D, 1), (R, 0)])
    _four["verify_override"] = {"who": "reviewer", "why": "한 라운드 더 돌린다", "rounds_done": 3}
    check("override 로 4라운드를 돌고도 못 채웠는데 안 멈췄다", route_case(_four)[0] == "STOP")
    _four_ok = _era([(D, 1), (D, 1), (D, 1), (D, 0)])
    _four_ok["verify_override"] = {"who": "reviewer", "why": "한 라운드 더 돌린다", "rounds_done": 3}
    check("override 로 4라운드째에 채웠는데 멈췄다", route_case(_four_ok)[0] == "ACTION")
    # 라운드 가드 — 상한 뒤 4라운드째와 B5 첫 라운드 정독을 막는다(새 케이스만)
    check("상한 뒤 4라운드째를 가드가 막지 않는다", "상한" in (new_round_guard(_era(_cap), D) or ""))
    _cap_ov = _era(_cap)
    _cap_ov["verify_override"] = {"who": "reviewer", "why": "한 라운드 더 돌린다", "rounds_done": 3}
    check("override 를 거친 4라운드째를 가드가 막았다", new_round_guard(_cap_ov, D) is None)
    check("사람 판단 종료 뒤 4라운드째를 가드가 막지 않는다",
          "사람 판단으로 닫았다" in (new_round_guard(_closed_by_human(_era(_cap)), D) or ""))
    check("옛 케이스의 4라운드째를 가드가 막았다", new_round_guard(_era(_cap, marked=False), D) is None)
    check("B5 첫 라운드 정독을 가드가 막지 않는다", "첫 라운드" in (new_round_guard(_era([]), R) or ""))
    check("B5 첫 라운드 기기를 가드가 막았다", new_round_guard(_era([]), D) is None)
    # «고친 뒤 기기» 는 오케스트레이터 기본값(사용자 확인 대기) — 상수 하나로 바뀌어야 한다
    _flag = globals()["REQUIRE_DEVICE_AFTER_FIX"]
    globals()["REQUIRE_DEVICE_AFTER_FIX"] = False
    try:
        check("상수를 끄면 «기기 HIGH → 고침 → 정독 클린» 이 통과해야 한다",
              not b5_pass_problems(_era([(D, 1), (R, 0)])))
        check("  상수를 꺼도 기기 라운드가 하나도 없으면 막아야 한다", bool(b5_pass_problems(_era([(R, 0), (R, 0)]))))
        # ⚠️ 상수가 켜져 있으면 «마지막 HIGH 뒤 기기» 가 «마지막 라운드 클린» 까지 덮어서, 이 검사는 꺼진 쪽에서만 홀로 문다.
        check("  상수를 꺼도 마지막 라운드가 HIGH 면 막아야 한다",
              any("마지막 라운드" in p for p in b5_pass_problems(_era([(D, 0), (D, 1)]))))
    finally:
        globals()["REQUIRE_DEVICE_AFTER_FIX"] = _flag
    # 옛 케이스는 예전 규칙 — 연속 2 를 못 채우면 통과가 막히고, 기기 규칙은 보지 않는다
    _old2 = _era([(D, 1), (D, 0)], streak=1, marked=False)
    check("옛 케이스가 연속 1 로 B5 를 통과했다", any("clean_streak" in e for e in _b5_pass_errs(_old2)))
    _both_read = _new(lambda c: c["verify"]["history"][0].update(mode="code_capture"))
    check("새 케이스가 정독 라운드만으로 B5 를 통과했다", any("기기 검증" in e for e in errs_of(_both_read)))
    check("기기 라운드가 있는 새 케이스를 거부했다(양성 대조)", not any("기기 검증" in e for e in errs_of(_new())))
    check("이 변경 전 라운드가 섞인 옛 케이스를 기기 규칙으로 막았다",
          not any("기기 검증" in e for e in errs_of(_partial)))
    _ov_read = _new(lambda c: (c["verify"]["history"][0].update(mode="code_capture"),
                               c.update(verify_override={"who": "reviewer", "why": "사람이 넘김", "rounds_done": 2})))
    check("사람 예외가 있는데 새 종료 조건으로 막았다", not any("I-3" in e for e in errs_of(_ov_read)))

    # ── 검증자 정족수 — 새 케이스는 B5 라운드마다 격리 검증자 REQUIRED_VERIFIERS 명,
    #    Codex 표는 정족수 밖. 아래 검사는 인원을 상수에서 읽는다(2명이라는 값은 _selftest_two_verifiers 가 잠근다).
    def _votes(x, rnd, ids, core="yes"):
        x["evidence"] = [e for e in x["evidence"] if not (e["kind"] == "verifier" and e.get("round") == rnd)]
        x["evidence"] += [{"kind": "verifier", "at": "x", "note": "", "round": rnd, "verifier_id": i,
                           "core": core} for i in ids]
        return x

    _short = [f"v{i}" for i in range(1, REQUIRED_VERIFIERS)]     # 정족수보다 한 명 적은 격리 검증자

    check("새 케이스 라운드 1 검증자 1명으로 B5 를 통과했다",
          any("라운드 1 의 격리 검증자 증거가 1명" in e for e in _b5_pass_errs(_votes(_era([(D, 0), (R, 0)]), 1, ["v1"]))))
    check("새 케이스 라운드 1 증거 0건으로 B5 를 통과했다",
          any("라운드 1 의 격리 검증자 증거가 0명" in e for e in _b5_pass_errs(_votes(_era([(D, 0), (R, 0)]), 1, []))))
    check("새 케이스가 Codex 표로 정족수를 채웠다",
          any(f"라운드 2 의 격리 검증자 증거가 {len(_short)}명" in e
              for e in _b5_pass_errs(_votes(_era([(D, 0), (R, 0)]), 2, _short + ["Codex"]))))
    check("옛 케이스의 Codex 표 정족수를 바꿨다(옛 케이스는 예전처럼 센다)",
          not any("서로 다른" in e for e in errs_of(_votes(copy.deepcopy(_ok_case()), 2, _short + ["codex"]))))
    _qu = _votes(_era([(D, 0), (R, 0)]), 2, ["v1", "v2", "v3"])
    _qu["evidence"].append({"kind": "verifier", "at": "x", "note": "", "round": 2, "verifier_id": "codex", "core": "no"})
    check("새 케이스 만장일치에 Codex 표를 섞었다", not any("만장일치" in e for e in _b5_pass_errs(_qu)))
    check("  양성 대조: 격리 검증자 한 명이 no 면 만장일치가 깨져야 한다",
          any("만장일치" in e for e in _b5_pass_errs(_votes(_era([(D, 0), (R, 0)]), 2, ["v1", "v2", "v3"], core="no"))))
    _qo = _votes(_era([(D, 0), (R, 0)]), 1, ["v1"])
    _qo["verify_override"] = {"who": "reviewer", "why": "사람이 넘김", "rounds_done": 2}
    check("사람 예외가 검증자 정족수까지 덮었다", any("라운드 1 의 격리 검증자 증거가 1명" in e for e in _b5_pass_errs(_qo)))
    _r = route_case(_votes(_era([(D, 0), (R, 0)]), 1, ["v1"]))
    check(f"검증자 증거가 모자란데 라우터가 «통과 조건을 채웠다» 고 안내한다: {_r}",
          _r[0] == "ACTION" and "검증자 증거가 모자라다" in _r[1][2] and "채웠다(" not in _r[1][2])
    for _vid, _want in (("codex", True), ("Codex", True), ("CODEX-r2", True), ("v1", False), ("A", False)):
        check(f"Codex 표 판정이 틀렸다({_vid})", is_codex_vote({"verifier_id": _vid}) is _want)

    # ── 격리 시험이 찾은 HIGH 다섯 — 사람 예외·상한·미룬 기록이 서로 맞물리는가.
    # ① 사람 예외가 있어도 정족수를 채운 B5 라운드 하나는 있어야 한다. 라운드마다 세는 검사는 라운드가
    #    없으면 셀 것이 없어 조용히 통과했다 — 검증 0라운드로 B5 를 넘어 닫혔다.
    _z = _era([])
    _z["verify_override"] = {"who": "x", "why": "y", "rounds_done": 0}
    check("사람 예외로 검증 0라운드 B5 통과를 받았다",
          any("B5 라운드가 하나도 없다" in e for e in _b5_pass_errs(_z)))
    _zn = _era([])
    _zn["verify"]["rounds"] = 1
    _zn["verify"]["history"] = [_hist(1, b5=False, verifiers=1)]
    _zn["evidence"].append({"kind": "verifier", "at": "x", "note": "", "round": 1, "verifier_id": "v1", "core": "yes"})
    _zn["verify_override"] = {"who": "x", "why": "y", "rounds_done": 1}
    check("B5 아닌 라운드 한 표 + 사람 예외로 B5 통과를 받았다",
          any("B5 라운드가 하나도 없다" in e for e in _b5_pass_errs(_zn)))
    _z1 = _era([(D, 0)])
    _z1["verify_override"] = {"who": "x", "why": "y", "rounds_done": 1}
    check("양성 대조: 정족수를 채운 B5 라운드 하나 + 사람 예외는 통과해야 한다: "
          + "; ".join(_b5_pass_errs(_z1)), not _b5_pass_errs(_z1))
    # ② 결정 페이지 답은 «a»·«가»·«예» 처럼 한 글자인 경우가 흔하다 — 공백을 걷고 1자 이상이면 받는다.
    check("한 글자 답 원문(«가»)의 사람 판단 종료를 I-3b 가 거부했다",
          not any("누가" in e for e in _human_close_errs(_closed_by_human(_at_cap(), who="가"), "[t]")))
    # ③ Codex 가 짚은 숨은 HIGH 가 미룬 MEDIUM·LOW 가운데 있었으면 미룬 기록에서도 옮긴다. 안 옮기면 B6 의 I-11 이
    #    «개수와 미룬 기록이 다르다» 로 막는데 미룬 기록을 지울 길이 없어 막다른 길이 됐다.
    def _deferred_round(x, rnd, medium, low):
        x["verify"]["deferred"] = [
            {"id": f"DEF{i + 1}", "round": rnd, "severity": sev, "note": f"{sev} 지적 {i + 1}번 — 무엇이 남았나",
             "at": "2026-10-02T10:00:00+0900"} for i, sev in enumerate(["medium"] * medium + ["low"] * low)]
        return x

    _pm = _deferred_round(_amendable(medium=5, low=5), 1, 5, 5)
    try:
        amend_verify_round(_pm, 1, 1, 4, 5, {"codex": 1})
        fails.append("미룬 MEDIUM 을 안 옮긴 채 --medium 4 로 고쳐 쓰기를 받았다")
    except ValueError as exc:
        check(f"  그 거부가 --promote 와 미룬 기록 id 를 안내하지 않는다: {exc}", "--promote" in str(exc) and "DEF1" in str(exc))
    check("  거부된 고쳐 쓰기가 상태를 바꿨다",
          (verify_history(_pm) or [{}])[0].get("high") == 0 and not any(d.get("promoted") for d in _pm["verify"]["deferred"]))
    # ⚠️ 옮기는 쪽은 새 케이스로 본다 — 위 거부가 변이로 뚫리면 같은 케이스는 이미 HIGH 1 이라 아래가 «HIGH 를
    #    늘려야 한다» 로 터져서, 빨간 이유가 위 검사가 아니라 traceback 이 된다(변이로 확인했다).
    _pm = _deferred_round(_amendable(medium=5, low=5), 1, 5, 5)
    amend_verify_round(_pm, 1, 1, 4, 5, {"codex": 1}, promote=["DEF3"])
    _d3 = next(d for d in _pm["verify"]["deferred"] if d["id"] == "DEF3")
    check("--promote 가 그 미룬 기록을 HIGH 로 옮기지 않았다: " + repr(_d3),
          isinstance(_d3.get("promoted"), dict) and _d3["promoted"].get("to") == "high"
          and _is_ts(_d3["promoted"].get("at")))
    check("  옮긴 기록을 «남은 것» 으로 여전히 센다",
          len([d for d in deferred_of_round(_pm, 1) if d["severity"] == "medium"]) == 4)
    check("  옮긴 기록을 지웠다(무엇을 올렸는지가 감사 기록이다)", len(_pm["verify"]["deferred"]) == 10)
    check("  이력에 옮긴 id 를 안 남겼다", (verify_history(_pm) or [{}])[0].get("promoted") == ["DEF3"])
    _pm6 = copy.deepcopy(_pm)
    for _q in ("B4", "B5", "B6"):
        _touch(_pm6, _q, "pass")
    _pm6["gate"] = "GREEN"
    check("옮긴 뒤 B6 를 I-11 이 막는다: " + "; ".join(e for e in errs_of(_pm6) if "I-11" in e),
          not any("I-11" in e for e in errs_of(_pm6)))
    _rv = copy.deepcopy(_pm6)
    next(d for d in _rv["verify"]["deferred"] if d["id"] == "DEF3").pop("promoted", None)
    check("미룬 기록이 개수보다 많은데 I-11 안내가 거꾸로다(«4건 중 5건만»)",
          any("MEDIUM 는 4건인데 미룬 기록은 5건이다" in e and "--promote" in e for e in errs_of(_rv)))
    _sh11 = copy.deepcopy(_pm6)
    _sh11["verify"]["deferred"] = [d for d in _sh11["verify"]["deferred"] if d["id"] != "DEF1"]
    check("  양성 대조: 미룬 기록이 모자라면 예전 안내(add-finding)",
          any("MEDIUM 4건 중 3건만" in e for e in errs_of(_sh11)))
    _bd = copy.deepcopy(_pm6)
    next(d for d in _bd["verify"]["deferred"] if d["id"] == "DEF3")["promoted"] = "yes"
    check("옮긴 기록의 모양이 틀렸는데 받았다", any("HIGH 로 옮긴 기록" in e for e in errs_of(_bd)))
    for _lbl, _prom, _hi, _needle in (("없는 id", ["DEF99"], 1, "DEF99"),
                                      ("같은 id 두 번", ["DEF1", "DEF1"], 2, "두 번"),
                                      ("더한 HIGH 보다 많이", ["DEF1", "DEF2"], 1, "보다 많다")):
        _px = _deferred_round(_amendable(medium=5, low=5), 1, 5, 5)
        try:
            amend_verify_round(_px, 1, _hi, 3, 5, {"codex": _hi}, promote=_prom)
            fails.append(f"--promote «{_lbl}» 를 받았다")
        except ValueError as exc:
            check(f"  --promote «{_lbl}» 의 거부 사유가 다르다: {exc}", _needle in str(exc))
    # ⑤ 상한(3라운드)에서 검증자 조건(만장일치)만 못 채운 케이스 — 멈추고, verify-close 를 권하지 않는다.
    #    예전엔 멈추지 않고 «표를 add-evidence 로 건다» 를 되풀이했고, 닫아도 B5 통과가 I-3 으로 거부됐다.
    def _split(x, rnd, vid="v3", core="unsure"):
        for e in x["evidence"]:
            if e["kind"] == "verifier" and e.get("round") == rnd and e.get("verifier_id") == vid:
                e["core"] = core
        return x

    _un = _split(_era([(D, 1), (D, 1), (D, 0)]), 3)
    check("전제: 만장일치만 깨진 3라운드는 통과 조건을 채웠다", not b5_pass_problems(_un))
    _r = route_case(_un)
    check(f"상한에서 만장일치만 못 채웠는데 멈추지 않는다: {_r}", _r[0] == "STOP" and "검증자 조건" in str(_r[1]))
    check("  그 STOP 이 park·verify-override 를 안내하고 verify-close 로는 닫을 수 없다고 말하지 않는다",
          "park" in str(_r[1]) and "verify-override" in str(_r[1]) and "닫을 수 없다" in str(_r[1]))
    _un4 = copy.deepcopy(_un)
    _un4["evidence"].append({"kind": "verifier", "at": "x", "note": "", "round": 3, "verifier_id": "v4", "core": "yes"})
    check("  표를 더 걸어도 STOP 이어야 한다", route_case(_un4)[0] == "STOP")
    _r = route_case(_closed_by_human(_un))
    check(f"사람 판단 종료 뒤에도 만장일치가 깨졌는데 B5 통과를 안내한다: {_r}",
          _r[0] == "STOP" and "사람 판단으로 닫았지만" in str(_r[1]))
    _uno = copy.deepcopy(_un)
    _uno["verify_override"] = {"who": "reviewer", "why": "한 라운드 더 돌린다", "rounds_done": 3}
    _r = route_case(_uno)
    check(f"verify-override 뒤 다음 라운드를 안내하지 않는다(표 걸기 되풀이): {_r}",
          _r[0] == "ACTION" and _r[1][0] == "B5" and "다음 라운드" in _r[1][2] and "add-evidence" not in _r[1][2])
    check("  verify-override 뒤 4라운드째를 가드가 막았다", new_round_guard(_uno, D) is None)
    _r = route_case(_split(_era([(D, 0), (D, 0)]), 2, core="no"))
    check(f"상한 전 만장일치가 깨진 라운드에 «표를 더 걸어라» 를 안내한다: {_r}",
          _r[0] == "ACTION" and "다음 라운드" in _r[1][2] and "add-evidence" not in _r[1][2])
    check("verify-close 의 막을 거리: 만장일치가 깨졌으면 잡는다", any("만장일치" in q for q in verifier_blockers(_un)))
    check("  양성 대조: 안 깨졌으면 막을 거리가 없다", not verifier_blockers(_era([(D, 1), (D, 1), (D, 0)])))
    check("  옛 케이스도 마지막 라운드 만장일치를 본다",
          any("만장일치" in q for q in verifier_blockers(_votes(_at_cap(), 3, ["v1", "v2", "v3"], core="no"))))
    check("  옛 케이스도 마지막 라운드 검증자 수를 본다",
          any(f"검증자가 {len(_short)}명" in q for q in verifier_blockers(_votes(_at_cap(), 3, _short))))

    # I-8 은 **B1** 에서 문다. ⚠️ _ok_case() 로 보면 안 된다 — 거긴 B3 도 pass 라 검사가
    # B3 로 되돌아가도 똑같이 빨개져서 자리를 못 잠근다(실제로 그렇게 썼다가 뮤테이션이
    # 안 물었다). 「B1 만 pass」인 케이스라야 «어느 단계가 무는가» 가 관측된다.
    c_b1 = blank_case("i8", "t", "f", "d", "긴 신고 원문 " * 5)
    _touch(c_b1, "B1", "pass")
    check("B1 만 pass 인데 기대동작 출처가 비면 거부",
          any("기대동작 출처" in e for e in errs_of(c_b1)))
    c_b1["expected"] = {"source": "figma", "ref": "node 1:2", "text": "검정 테두리"}
    check("출처를 채우면 그 사유는 사라져야(양성 대조)",
          not any("기대동작 출처" in e for e in errs_of(c_b1)))
    c_b1["expected"]["source"] = "내_추측"
    check("출처가 목록 밖이면 거부", any("expected.source 불명" in e for e in errs_of(c_b1)))

    # park — route 가 STOP 을 내는 상태인데 거기로 가는 문이 있어야 한다(없으면 죽은 상태).
    cp = copy.deepcopy(_ok_case())
    cp["status"], cp["parked_reason"] = "parked", "디자이너 답 기다리는 중"
    check("parked 는 STOP", route_case(cp)[0] == "STOP")
    check("사유 있는 parked 는 성함: " + "; ".join(errs_of(cp)), not errs_of(cp))
    cp["parked_reason"] = "  "
    check("사유 없는 parked 는 거부", any("깨울 근거가 없다" in e for e in errs_of(cp)))

    c8 = blank_case("t", "t", "f", "d", "raw")
    _touch(c8, "B1", "pass")
    c8["repro"]["attempts"] = 3
    check("재현 3회 실패는 STOP", route_case(c8)[0] == "STOP")

    # ── commit() 배선 — «검사 → 쓰기» 순서를 잠근다 ──────────────────────────
    # 위 bites 들은 전부 validate() 를 직접 부르는 순수 검사라, commit() 안에서 순서를
    # 뒤집어(save 를 먼저 하고 나중에 validate) 놓아도 하나도 안 빨개진다. 그런데 이
    # 도구의 계약("위반이면 파일을 안 바꾼다")을 실제로 지키는 건 그 순서 한 줄이다.
    # 그래서 여기서만은 임시 파일에 대고 CLI 와 같은 경로를 끝까지 태운다.
    import shutil
    import tempfile

    tmpd = tempfile.mkdtemp(prefix="qa_case_selftest_")
    try:
        good = {"schema_version": SCHEMA_VERSION, "cases": [_ok_case()]}
        path = os.path.join(tmpd, "cases.json")
        save(good, path)
        before = open(path, encoding="utf-8").read()

        broken = copy.deepcopy(good)
        broken["cases"][0]["evidence"] = [
            e for e in broken["cases"][0]["evidence"] if e["kind"] != "control_capture"]
        check("전제: 대조군 없는 상태를 validate 가 잡아야", bool(validate(broken)))

        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            try:
                commit(broken, path)
                fails.append("commit 이 불변식 위반을 통과시켰다")
            except SystemExit as ex:
                check("commit 거부가 비0 으로 끝나야", ex.code not in (0, None))
        check("거부된 commit 이 디스크를 바꿨다 — 검사보다 쓰기가 먼저다",
              open(path, encoding="utf-8").read() == before)

        # 양성 대조 — 항상 거부하는 commit 이면 위 검사가 공짜로 통과한다.
        with contextlib.redirect_stdout(io.StringIO()):
            commit(good, path)
        check("성한 상태를 commit 이 쓰지 못했다",
              json.load(open(path, encoding="utf-8"))["cases"][0]["id"] == _ok_case()["id"])

        # set-phase 의 na 가드 — 이것도 validate 가 아니라 **커맨드**가 막는다.
        # I-10 은 B1/B2/B6 와 «결말이 no-fix 가 아닌 B3~B5» 만 본다. 이미 no-fix 로 닫는
        # 중인 케이스의 B3~B5 에 손으로 na 를 주는 길은 이 가드 한 줄이 유일한 문이라,
        # 지워도 validate 는 조용하다. 그래서 여기서 커맨드를 직접 태운다.
        nf = {"schema_version": SCHEMA_VERSION, "cases": [copy.deepcopy(_ok_case())]}
        nf["cases"][0]["resolution"] = "server_side"
        ns = argparse.Namespace(
            case=nf["cases"][0]["id"], phase="B3", state="na", note=None, file=path)
        with contextlib.redirect_stderr(io.StringIO()):
            try:
                cmd_set_phase(ns, nf)
                fails.append("set-phase 가 na 를 손으로 받았다 — 단계 건너뛰기가 열린다")
            except SystemExit as ex:
                check("set-phase na 거부가 비0 으로 끝나야", ex.code not in (0, None))
    finally:
        shutil.rmtree(tmpd, ignore_errors=True)

    # ── 봉인(source_digest) — 이 둘은 코드를 읽어선 안 보이고, 틀리면 루프가 통째로 막히거나
    #    반대로 조용히 새는 자리다. 임시 git 저장소를 세워 실제로 잰다.
    import subprocess as _sp
    import tempfile as _tf
    import shutil as _sh

    gd = _tf.mkdtemp(prefix="qa_case_digest_")
    try:
        def _g(*args):
            return _sp.run(["git", "-C", gd, *args], capture_output=True, text=True)
        _g("init", "-q")
        _g("config", "user.email", "t@t"); _g("config", "user.name", "t")
        led = os.path.join(gd, "docs", "project-guide", "qa-cases")
        os.makedirs(led, exist_ok=True)
        os.makedirs(os.path.join(gd, "lib"), exist_ok=True)
        open(os.path.join(led, "cases.json"), "w").write('{"schema_version": 2, "cases": []}')
        open(os.path.join(gd, "lib", "a.dart"), "w").write("// a\n")
        _g("add", "-A"); _g("commit", "-qm", "init")

        base = source_digest(gd)
        check("전제: 임시 저장소에서 지문이 계산돼야", base is not None)

        # ① 원장을 써도 지문은 그대로여야 한다. 아니면 set-gate 직후 B5 가 영영 막힌다.
        open(os.path.join(led, "cases.json"), "w").write('{"schema_version": 2, "cases": [ ]}')
        check("원장을 쓰면 지문이 바뀐다 — B5 가 영영 막힌다", source_digest(gd) == base)

        # ② 추적 파일 수정은 잡아야 한다(봉인의 본래 목적).
        open(os.path.join(gd, "lib", "a.dart"), "w").write("// changed\n")
        check("추적 파일을 고쳤는데 지문이 그대로다", source_digest(gd) != base)
        open(os.path.join(gd, "lib", "a.dart"), "w").write("// a\n")
        check("되돌리면 지문도 돌아와야", source_digest(gd) == base)

        # ③ 미추적 새 파일도 잡아야 한다. B4 의 회귀 테스트가 바로 새 파일이라,
        #    안 잡으면 «게이트 이후에 만든, 한 번도 안 돌아간 테스트» 가 증거로 통과한다.
        newf = os.path.join(gd, "lib", "late.dart")
        open(newf, "w").write("// late\n")
        check("게이트 이후 새로 만든 파일을 봉인이 못 본다(fail-open)", source_digest(gd) != base)
        os.remove(newf)
        check("새 파일을 지우면 지문이 돌아와야", source_digest(gd) == base)
    finally:
        _sh.rmtree(gd, ignore_errors=True)

    # ── set-gate 가 로그를 «읽는가» — 존재만 보면 RED 로그도 GREEN 이 된다.
    gl = _tf.mkdtemp(prefix="qa_case_gate_")
    # ⚠️ set-gate 는 이제 로그를 `build/evidence/<case>/` 로 **복사한다**. 그래서 셀프테스트도
    #    실제 트리에 사본을 남긴다 — 케이스 id 를 회차마다 다르게 두고 끝에 지운다(안 지우면
    #    돌릴 때마다 쌓인다).
    glcase = f"selftest-gatelog-{os.getpid()}"
    gldir = os.path.join(ROOT, "build", "evidence", glcase)
    try:
        _c = copy.deepcopy(_ok_case())
        _c["id"] = glcase
        st = {"schema_version": SCHEMA_VERSION, "cases": [_c]}
        cid = st["cases"][0]["id"]
        lp = os.path.join(gl, "gate.log")
        statef = os.path.join(gl, "cases.json")

        def _gate(body):
            open(lp, "w", encoding="utf-8").write(body)
            ns = argparse.Namespace(case=cid, value="GREEN", log=os.path.relpath(lp, ROOT),
                                    note=None, file=statef)
            with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                try:
                    cmd_set_gate(ns, copy.deepcopy(st))
                    return "ACCEPTED"
                except SystemExit:
                    return "REJECTED"

        check("빈 로그를 GREEN 으로 받았다", _gate("") == "REJECTED")
        check("실패 로그를 GREEN 으로 받았다",
              _gate("analyze...\nFAIL: 포맷 안 된 파일 있음\n") == "REJECTED")
        check("통과 표시 없는 로그를 GREEN 으로 받았다", _gate("그냥 로그\n") == "REJECTED")
        # 양성 대조 — 항상 거부하면 위 셋이 공짜로 통과한다.
        check("성한 로그를 GREEN 으로 못 받았다",
              _gate("━━━ [local_ci] ✅ ALL GREEN — PR 올릴 준비 완료\n") == "ACCEPTED" and
              # 원격 경로도 받아야 한다 — 안 받으면 정책대로 돌린 사람이 --force-local 로 떠밀린다.
              _gate("━━━ [remote_ci] ✅ 게이트 통과 (원격 빌드 서버 · feat/x @ abc12345 · scope=full)\n") == "ACCEPTED" and
              # 그렇다고 아무 출력이나 받으면 안 된다.
              _gate("━━━ [remote_ci] 원격 모드 — ci.yml 을 dispatch 한다\n") != "ACCEPTED")
        # 요약 줄이 있으면 그것이 정본 — 본문의 «일부러 찍은 실패»(하네스 자기검증)에 안 속고,
        # 반대로 본문에 «ALL GREEN» 이 있어도 요약이 빨간 로그는 거부한다.
        check("요약 초록 + 본문 가짜 FAIL 로그를 거부했다(orchestrator 자기검증 출력)",
              _gate("[orch] step 0 long_press FAIL: 가짜\n━━━ [local_ci] ✅ ALL GREEN\n"
                    "::rcm::summary::ALL GREEN\n") == "ACCEPTED")
        check("요약이 빨간데 본문 ALL GREEN 으로 초록 받았다",
              _gate("━━━ [local_ci] ✅ ALL GREEN\n::rcm::summary::FAILED (test)\n") == "REJECTED")
        # 요약 뒤에 mutation testing 모드·재사용 수가 붙은 초록 — 이걸 거부하면 rcm logs 원본을 붙인
        #   set-gate 가 전부 막힌다. 반대로 구분자 없이 이어 붙은 말은 초록이 아니다.
        check("mutation 모드가 붙은 초록 요약(ALL GREEN · mutation auto(…))을 거부했다",
              _gate("━━━ [local_ci] ✅ ALL GREEN\n::rcm::summary::ALL GREEN · mutation auto(재사용 9 · 실행 1)\n")
              == "ACCEPTED")
        check("구분자 없이 이어 붙은 요약(ALL GREENISH)을 초록으로 받았다",
              _gate("━━━ [local_ci] ✅ ALL GREEN\n::rcm::summary::ALL GREENISH\n") == "REJECTED")
    finally:
        _sh.rmtree(gl, ignore_errors=True)
        _sh.rmtree(gldir, ignore_errors=True)

    # ── set-gate 가 로그를 «고유한 자리로 복사하는가»
    #    계약: **같은 케이스에 게이트를 두 번 찍어도 두 증거가 서로 다른 경로를 갖고 둘 다 실재한다.**
    #    옛 판은 `--log` 를 그대로 박아서, 관례 경로(`build/gate.log`)를 두 번째 게이트가 덮어쓰면
    #    첫 증거가 «내용 바뀜» 으로 죽었다. 그래서 여기서 보는 것은
    #    「경로가 다르다」가 아니라 **「원본을 덮어써도 앞 증거 바이트가 그대로다」** 다 —
    #    경로만 보면 사본을 안 뜨고 이름만 바꿔도 초록이 된다.
    gc = _tf.mkdtemp(prefix="qa_case_gatecopy_")
    gcid = f"selftest-gate-{os.getpid()}"
    gcdir = os.path.join(ROOT, "build", "evidence", gcid)
    try:
        c0 = copy.deepcopy(_ok_case())
        c0["id"] = gcid
        c0["evidence"] = [e for e in c0["evidence"] if e["kind"] != "gate"]
        st = {"schema_version": SCHEMA_VERSION, "cases": [c0]}
        statef = os.path.join(gc, "cases.json")
        save(st, statef)
        lp = os.path.join(gc, "gate.log")
        logrel = os.path.relpath(lp, ROOT)

        def _green(body):
            open(lp, "w", encoding="utf-8").write(body)
            ns = argparse.Namespace(case=gcid, value="GREEN", log=logrel, note=None, file=statef)
            with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                try:
                    cmd_set_gate(ns, load(statef))
                    return "ACCEPTED"
                except SystemExit:
                    return "REJECTED"

        def _gates():
            return [e for e in load(statef)["cases"][0]["evidence"] if e["kind"] == "gate"]

        # ⚠️ 어느 검사도 **예외로 죽지 않게** 한다 — 죽으면 뒤 검사가 통째로 안 돌고 커버리지
        #    바닥(MIN_CHECKS)도 못 찍혀서, 「무엇이 왜 빨간가」가 traceback 에 묻힌다.
        def _at(lst, i):
            return lst[i] if len(lst) > i else {"path": "", "sha256": ""}

        def _body(e):
            f = os.path.join(ROOT, e.get("path") or "")
            try:
                return open(f, encoding="utf-8", errors="replace").read()
            except OSError:
                return ""

        r1 = _green("━━━ [local_ci] ✅ ALL GREEN — 1회차\n")
        check("첫 게이트를 못 받았다", r1 == "ACCEPTED")
        g1 = _gates()
        check("게이트 증거가 1건이 아니다", len(g1) == 1)
        check("원장이 --log 경로를 그대로 박았다(덮어쓰기에 무방비)",
              bool(_at(g1, 0)["path"]) and _at(g1, 0)["path"] != logrel)
        check("사본이 케이스 폴더 밑에 안 생겼다: " + repr(_at(g1, 0)["path"]),
              _at(g1, 0)["path"].replace(os.sep, "/").startswith(f"build/evidence/{gcid}/"))
        check("사본이 디스크에 없다",
              bool(_at(g1, 0)["path"]) and os.path.exists(os.path.join(ROOT, _at(g1, 0)["path"])))
        check("사본의 해시가 원장과 다르다",
              bool(_at(g1, 0)["sha256"]) and
              sha256(os.path.join(ROOT, _at(g1, 0)["path"])) == _at(g1, 0)["sha256"])

        # 핵심 — 원본을 **덮어쓰고** 두 번째 게이트를 찍는다(실전에서 매번 이렇게 된다).
        r2 = _green("━━━ [local_ci] ✅ ALL GREEN — 2회차(dev 머지 뒤 재게이트)\n")
        check("둘째 게이트를 못 받았다", r2 == "ACCEPTED")
        g2 = _gates()
        check("게이트 증거가 2건이 아니다", len(g2) == 2)
        check("두 증거가 같은 경로를 가리킨다 — 하나는 반드시 죽는다",
              bool(_at(g2, 0)["path"]) and _at(g2, 0)["path"] != _at(g2, 1)["path"])
        check("두 사본이 둘 다 실재하지 않는다",
              len(g2) == 2 and all(e.get("path") and
                                   os.path.exists(os.path.join(ROOT, e["path"])) for e in g2))
        check("두 사본의 해시가 원장과 안 맞는다(= R08 이 빨개진다)",
              len(g2) == 2 and all(e.get("sha256") and
                                   sha256(os.path.join(ROOT, e["path"])) == e["sha256"] for e in g2))
        check("첫 증거가 둘째 게이트에 덮어써졌다", "1회차" in _body(_at(g2, 0)))
        check("둘째 증거가 첫 로그를 담고 있다", "2회차" in _body(_at(g2, 1)))
        # 양성 대조 — 빨간 로그는 여전히 거부하고, 거부되면 사본도 안 남는다.
        before = sorted(os.listdir(gcdir)) if os.path.isdir(gcdir) else []
        check("빨간 로그를 이 경로에서 받았다",
              _green("analyze...\nFAIL: 포맷 안 된 파일 있음\n") == "REJECTED")
        check("거부된 게이트가 사본을 남겼다",
              (sorted(os.listdir(gcdir)) if os.path.isdir(gcdir) else []) == before)
    finally:
        _sh.rmtree(gc, ignore_errors=True)
        _sh.rmtree(gcdir, ignore_errors=True)

    # ── supersede-evidence 가 «기록된 교체» 의 문을 함부로 열지 않는가.
    #    ⚠️ 이게 없으면 새로 낸 우회로의 가드를 통째로 지워도 셀프테스트 둘이 전부 초록이다
    #       (set-gate·set-phase 는 커맨드를 직접 태워 잠가 뒀는데 여기만 빠져 있었다).
    sp = _tf.mkdtemp(prefix="qa_case_sup_")
    try:
        statef = os.path.join(sp, "cases.json")

        def _mk(kind, body, name=None):
            fp = os.path.join(sp, name or f"{kind}.txt")
            open(fp, "w", encoding="utf-8").write(body)
            rel = os.path.relpath(fp, ROOT)
            c = copy.deepcopy(_ok_case())
            c["evidence"].append({"kind": kind, "at": "x", "note": "", "path": rel,
                                  "sha256": sha256(fp)})
            return rel, fp, {"schema_version": SCHEMA_VERSION, "cases": [c]}

        def _sup(rel, st, why="라운드 3 재수정 뒤 같은 자리에서 다시 만들었다"):
            ns = argparse.Namespace(case=st["cases"][0]["id"], path=rel, why=why, file=statef)
            with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                try:
                    cmd_supersede_evidence(ns, copy.deepcopy(st))
                    return "ACCEPTED"
                except SystemExit:
                    return "REJECTED"

        rel, fp, st = _mk("plan", "첫 판\n")
        check("안 바뀐 파일에 미리 교체 표시를 해 뒀다", _sup(rel, st) == "REJECTED")
        open(fp, "w", encoding="utf-8").write("라운드 3 에서 자란 판\n")
        check("사유 없이(짧은 사유로) 교체를 기록했다", _sup(rel, st, why="ok") == "REJECTED")
        check("원장에 없는 경로를 교체로 받았다", _sup(os.path.relpath(statef, ROOT), st) == "REJECTED")
        # 양성 대조 — 늘 거부하면 위 셋이 공짜로 통과한다.
        check("정당한 교체를 거부했다", _sup(rel, st) == "ACCEPTED")

        relc, fpc, stc = _mk("capture", "첫 판", name="defect.png")
        open(fpc, "w", encoding="utf-8").write("다시 찍음")
        check("결함 캡처를 교체로 갈아끼웠다", _sup(relc, stc) == "REJECTED")

        relg, fpg, stg = _mk("gate", "━━━ [local_ci] ✅ ALL GREEN\n", name="gate.log")
        open(fpg, "w", encoding="utf-8").write("analyze...\nFAIL: 포맷 안 된 파일 있음\n")
        check("빨간 게이트 로그로 교체를 받았다", _sup(relg, stg) == "REJECTED")
        open(fpg, "w", encoding="utf-8").write("그냥 로그\n")
        check("통과 표시 없는 게이트 로그로 교체를 받았다", _sup(relg, stg) == "REJECTED")
        open(fpg, "w", encoding="utf-8").write("━━━ [local_ci] ✅ ALL GREEN — 재실행\n")
        check("성한 게이트 로그 교체를 거부했다", _sup(relg, stg) == "ACCEPTED")
    finally:
        _sh.rmtree(sp, ignore_errors=True)

    # ── set-branch · set-verify(HIGH) · add-finding 을 **CLI 그대로** 태운다.
    #    위 검사들은 순수 함수만 보므로 argparse 등록이나 dispatch 배선을 빼먹어도 전부 초록이다
    #    (set-gate·set-phase·supersede 에서 이미 같은 이유로 커맨드를 직접 태우고 있다).
    #    여기서는 한 걸음 더 가서 `main(argv)` 를 부른다 — 파서·dispatch·커맨드·validate·저장이
    #    한 줄에 꿰여 있는지까지 본다.
    cli = _tf.mkdtemp(prefix="qa_case_cli_")
    try:
        statef = os.path.join(cli, "cases.json")

        def _seed():
            """B4 까지 끝나고 B5 를 도는 중인 케이스 — 검증 라운드를 적을 수 있는 상태."""
            c = copy.deepcopy(_ok_case())
            _touch(c, "B5", "wip")
            _touch(c, "B6", "unknown")
            c["verify"] = {"rounds": 1, "clean_streak": 1, "open_medium": 0, "open_low": 0,
                           "deferred": []}
            c["evidence"] = [e for e in c["evidence"] if e["kind"] != "verifier"]
            c["source_digest"] = "deadbeefdeadbeef"      # 결박이 풀리는지 관측하려고 값을 둔다
            save({"schema_version": SCHEMA_VERSION, "cases": [c]}, statef)
            return c["id"]

        def _cli(*argv):
            with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                try:
                    main(["--file", statef, *argv])
                    return "ACCEPTED"
                except SystemExit as ex:
                    return "ACCEPTED" if ex.code in (0, None) else "REJECTED"
                except Exception as ex:      # 배선이 빠지면(dispatch 누락 등) 여기로 온다 —
                    return f"CRASH({ex!r})"  # «거부» 가 아니니 같은 칸에 담지 않는다

        def _case():
            return json.load(open(statef, encoding="utf-8"))["cases"][0]

        # set-verify 는 라운드 이력 칸(방식·검증자 수)을 늘 받는다. `_seed()` 는 검증자
        #   증거를 비워 두므로 수는 직접 준다 — 아래 검사들이 보는 축(개수·연속)과 무관하게 맞춰 둔다.
        _R2 = ("--mode", "device", "--verifiers", "3")

        def _cli_out(*argv):
            """(결과, stdout+stderr). 거부 사유 문구로 «어느 층이 막았나» 를 가른다 — 명령의 사전 검사와
            validate 가 같은 계약을 이중으로 막는 자리는 결과만 보면 한 층을 지워도 초록이다."""
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                try:
                    main(["--file", statef, *argv])
                    rc = "ACCEPTED"
                except SystemExit as ex:
                    rc = "ACCEPTED" if ex.code in (0, None) else "REJECTED"
            return rc, buf.getvalue()

        cid = _seed()
        # set-recur 배선 — 거부 문구가 mark_recur 의 것이어야 파서·디스패치·판정이 모두 이어진 것이다
        rc, out = _cli_out("set-recur", cid, "--of", cid)
        check(f"set-recur 가 자기 자신을 원본으로 받았거나 배선이 끊겼다: {rc} {out[-120:]!r}", rc == "REJECTED" and "자기 자신" in out)
        rc, out = _cli_out("set-recur", cid, "--of", "그런케이스없다")
        check(f"set-recur 가 없는 원본을 받았거나 배선이 끊겼다: {rc} {out[-120:]!r}", rc == "REJECTED" and "원장에 없다" in out)
        check("set-branch 가 CLI 에 없다", _cli("set-branch", cid, "--branch", "fix/qa-listing-z") == "ACCEPTED")
        check("set-branch 가 브랜치를 안 바꿨다", _case()["branch"] == "fix/qa-listing-z")
        before = open(statef, encoding="utf-8").read()
        check("없는 케이스에 set-branch 를 받았다",
              _cli("set-branch", "그런케이스없다", "--branch", "fix/x") == "REJECTED")
        check("없는 케이스 set-branch 가 파일을 바꿨다", open(statef, encoding="utf-8").read() == before)
        for bad in ("", "fix/ x", "fix/x..y", "-fix", "fix/x.lock", "fix/x/", "feat/a~1", "fix/x:y"):
            check(f"git 이 못 받는 브랜치명을 받았다({bad!r})",
                  _cli("set-branch", cid, "--branch", bad) == "REJECTED")
        check("거부된 set-branch 가 값을 바꿨다", _case()["branch"] == "fix/qa-listing-z")
        # ⚠️ 위 루프는 «거부되기만» 하면 초록이라, `-fix` 처럼 argparse 가 먼저 무는 것에 가려
        #   판정기 자체를 지워도 몇 줄은 그대로 통과한다. 순수 함수를 직접 태워 그 가림을 없앤다.
        for bad in ("", "  ", " fix/x", "fix/ x", "fix/x..y", "-fix", "/fix", "fix/x/", "fix/x.",
                    "fix/x.lock", "feat/a~1", "fix/x:y", "fix/x?", "fix/x*", "fix/x[1]",
                    "fix\\x", "fix//x", "fix/x@{1}", "@", "fix/x\ty", "fix/x\ny"):
            try:
                _check_branch_name(bad)
                fails.append(f"브랜치명 판정기가 {bad!r} 을(를) 받았다")
            except ValueError:
                pass
        for good in ("dev", "fix/qa-listing-z-order", "feat/example-3", "release/1.2.3"):
            try:
                check(f"멀쩡한 브랜치명을 거부했다({good})", _check_branch_name(good) == good)
            except ValueError as exc:
                fails.append(f"멀쩡한 브랜치명을 거부했다({good}): {exc}")

        # ── `new --branch` 는 **선택**이고, 자리표시자는 머지 검사를 못 탄다 ──────────
        #    왜: 접수 시점엔 브랜치가 없어서 `dev` 를 넣었는데, `dev` 는 늘 `origin/dev` 의
        #    조상이라 `batch_already_merged` 가 전 건에 ⚠️ 를 달아 진짜 신호가 묻혔다.
        os.remove(statef)
        _made = _cli("new", "260101-intake-nobranch", "--title", "t", "--feature", "f",
                     "--raw", "신고 원문 그대로다") == "ACCEPTED"
        # ⚠️ 아래는 **터지지 않게** 읽는다. `--branch` 를 다시 필수로 되돌리는 변이에서 이 자리가
        #    FileNotFoundError 로 죽으면 남은 검사가 통째로 안 돌고, 그건 빨강이 아니라 「못 봤다」다.
        _nb = _case() if _made else {}
        check("--branch 없이 `new` 를 못 받는다", _made)
        check("--branch 를 안 줬는데 값이 들어갔다", _made and _nb.get("branch") in (None, ""))
        check("  그 케이스가 원장 불변식을 깼다", _made and _cli("validate") == "ACCEPTED")
        check("  브랜치 없는 케이스를 머지 검사가 판정했다",
              branch_already_merged(_nb.get("branch")) is None)
        def _cases():
            """원장이 아직 없으면 빈 목록 — 앞 단계가 막힌 변이 주행에서 **터지지 않게**."""
            try:
                return json.load(open(statef, encoding="utf-8"))["cases"]
            except (OSError, ValueError, KeyError):
                return []

        check("`new --branch` 가 오타 난 이름을 받았다",
              _cli("new", "260101-intake-badbranch", "--title", "t", "--feature", "f",
                   "--raw", "신고 원문 그대로다", "--branch", "fix/x..y") == "REJECTED")
        check("  거부됐는데 케이스가 생겼다",
              not any(c["id"] == "260101-intake-badbranch" for c in _cases()))
        check("`new --branch` 로 준 멀쩡한 이름이 안 들어갔다",
              _cli("new", "260101-intake-okbranch", "--title", "t", "--feature", "f",
                   "--raw", "신고 원문 그대로다", "--branch", "fix/qa-intake") == "ACCEPTED")
        _ok = [c for c in _cases() if c["id"] == "260101-intake-okbranch"]
        check("  값이 다르게 들어갔다", bool(_ok) and _ok[0]["branch"] == "fix/qa-intake")
        for real in ("fix/qa-listing-z-order", "feat/example-3", "origin/fix/x"):
            check(f"진짜 브랜치명을 자리표시자로 읽었다({real})", not is_placeholder_branch(real))

        # ⚠️ **모형 레포가 없으면 아래가 통째로 공허하다.** 레포가 아닌 자리에서는 git 이
        #    128(그런 ref 없음)을 내서 «자리표시자라서 None» 과 «레포가 아니라서 None» 이
        #    같은 색이 된다 — 그 상태로 자리표시자 처리를 되돌려도 자기검증은 초록이었다.
        gitrepo = _tf.mkdtemp(prefix="qa_case_git_")
        try:
            def _g(*args):
                return subprocess.run(["git", "-C", gitrepo, *args], capture_output=True, text=True)

            _g("init", "-q", "-b", "dev")
            _g("config", "user.email", "t@t")
            _g("config", "user.name", "t")
            open(os.path.join(gitrepo, "seed.txt"), "w").write("seed\n")
            _g("add", "seed.txt")
            _g("commit", "-qm", "seed")
            _head = _g("rev-parse", "HEAD").stdout.strip()
            _g("update-ref", "refs/remotes/origin/dev", _head)
            _g("branch", "main", _head)               # 자리표시자인데 **실재**한다(안 그러면 공허)
            _g("update-ref", "refs/remotes/origin/main", _head)   # `origin/main` 도 실재해야 한다
            _g("branch", "fix/qa-merged", _head)      # 진짜 머지된 브랜치
            _g("checkout", "-q", "-b", "fix/qa-unmerged")
            open(os.path.join(gitrepo, "ahead.txt"), "w").write("ahead\n")
            _g("add", "ahead.txt")
            _g("commit", "-qm", "ahead")
            _g("checkout", "-q", "dev")

            check("전제: 모형 레포에서 git 이 dev 를 origin/dev 의 조상이라고 답해야 한다",
                  _g("merge-base", "--is-ancestor", "dev", "origin/dev").returncode == 0)
            check("양성 대조: 머지된 브랜치를 True 로 못 읽는다(검출기가 죽었다)",
                  branch_already_merged("fix/qa-merged", root=gitrepo) is True)
            check("양성 대조: 안 머지된 브랜치를 False 로 못 읽는다",
                  branch_already_merged("fix/qa-unmerged", root=gitrepo) is False)
            check("양성 대조: 없는 브랜치를 모른다(None)로 못 읽는다",
                  branch_already_merged("fix/qa-없다", root=gitrepo) is None)
            for ph in ("dev", "main", "origin/dev", "origin/main", "", "   ", None):
                check(f"⚠️ 자리표시자 브랜치를 머지 검사가 판정했다({ph!r})",
                      branch_already_merged(ph, root=gitrepo) is None)
                check(f"  자리표시자 판정기가 {ph!r} 을 놓쳤다", is_placeholder_branch(ph))
        finally:
            _sh.rmtree(gitrepo, ignore_errors=True)
        # ⚠️ 이 완화는 **조이는 쪽으로만** 흐른다 — `fixed_elsewhere` 는 「그 수정이 정말 base 에
        #    있나」를 `is True` 로 묻는데, 자리표시자는 이제 None 이라 그 길로 못 닫는다.
        #    (예전엔 `dev` 가 True 로 와서 아무 근거 없이 통과했다.)
        _fe = copy.deepcopy(_ok_case())
        _fe["branch"] = "dev"
        _fe["resolution"] = "fixed_elsewhere"
        _fe["evidence"].append({"kind": "log", "at": "x",
                                "note": "PR #123(abc12345)에서 고쳐져 dev 에 있다"})
        for q in ("B3", "B4", "B5", "B6"):
            _fe["phases"][q] = {"state": "na", "at": "2026-09-21T00:00:00+0900", "note": "fe"}
        save({"schema_version": SCHEMA_VERSION, "cases": [_fe]}, statef)
        check("⚠️ 자리표시자 `dev` 로 fixed_elsewhere 를 닫았다(근거 없는 「고쳐졌다」)",
              _cli("close", _fe["id"]) == "REJECTED")
        check("  거부됐는데 닫혔다", _case()["status"] != "closed")

        cid = _seed()
        check("--high 0 을 CLI 가 못 받는다", _cli("set-verify", cid, "--round", "2", *_R2, "--high", "0") == "ACCEPTED")
        check("--high 0 이 연속을 안 올렸다", _case()["verify"]["clean_streak"] == 2)
        cid = _seed()
        check("옛 호출 --clean true 가 깨졌다", _cli("set-verify", cid, "--round", "2", *_R2, "--clean", "true") == "ACCEPTED")
        check("--clean true 가 --high 0 과 다르게 굴었다", _case()["verify"]["clean_streak"] == 2)
        cid = _seed()
        check("옛 호출 --clean false 가 깨졌다", _cli("set-verify", cid, "--round", "2", *_R2, "--clean", "false",
                                                 "--found-by", "verifier=1") == "ACCEPTED")
        check("--clean false 가 --high 1 과 다르게 굴었다",
              _case()["verify"]["clean_streak"] == 0 and _case()["phases"]["B4"]["state"] == "wip"
              and _case()["gate"] == "UNKNOWN" and _case()["source_digest"] is None)
        cid = _seed()
        check("--high 도 --clean 도 없는 호출을 받았다", _cli("set-verify", cid, "--round", "2", *_R2) == "REJECTED")
        check("--high 와 --clean 을 같이 받았다",
              _cli("set-verify", cid, "--round", "2", *_R2, "--high", "0", "--clean", "true") == "REJECTED")
        check("음수 HIGH 를 받았다", _cli("set-verify", cid, "--round", "2", *_R2, "--high", "-1") == "REJECTED")
        check("거부된 set-verify 가 라운드를 올렸다", _case()["verify"]["rounds"] == 1)

        cid = _seed()
        check("--low 3 을 못 받는다",
              _cli("set-verify", cid, "--round", "2", *_R2, "--high", "0", "--low", "3") == "ACCEPTED")
        check("LOW 3 이 연속을 깼다", _case()["verify"]["clean_streak"] == 2)
        check("LOW 3 이 원장에 안 남았다", _case()["verify"]["open_low"] == 3)
        check("내용 없는 add-finding 을 받았다",
              _cli("add-finding", cid, "--severity", "low", "--note", "LOW") == "REJECTED")
        for i in (1, 2, 3):
            check(f"add-finding 을 못 받는다({i})",
                  _cli("add-finding", cid, "--severity", "low",
                       "--note", f"스낵바가 반 박자 늦게 뜬다({i})") == "ACCEPTED")
        check("남은 것이 세 줄로 안 남았다", len(_case()["verify"]["deferred"]) == 3)
        check("적힌 개수를 넘겨 적는 것을 받았다",
              _cli("add-finding", cid, "--severity", "low", "--note", "네 번째는 없는 발견이다") == "REJECTED")
        check("0 으로 적힌 MEDIUM 을 적는 것을 받았다",
              _cli("add-finding", cid, "--severity", "medium", "--note", "MEDIUM 은 0 으로 적혀 있다") == "REJECTED")

        cid = _seed()
        check("--defer 한 방을 못 받는다",
              _cli("set-verify", cid, "--round", "2", *_R2, "--high", "0", "--medium", "1",
                   "--defer", "medium: 토스트 문구가 두 줄로 접힌다") == "ACCEPTED")
        check("--defer 가 원장에 안 남았다",
              [d["severity"] for d in _case()["verify"]["deferred"]] == ["medium"])
        cid = _seed()
        check("severity 가 틀린 --defer 를 받았다",
              _cli("set-verify", cid, "--round", "2", *_R2, "--high", "0", "--low", "1",
                   "--defer", "critical: 이건 LOW 가 아니다") == "REJECTED")
        check("거부된 --defer 가 라운드를 올렸다", _case()["verify"]["rounds"] == 1)

        save({"schema_version": SCHEMA_VERSION,
              "cases": [blank_case("fresh", "t", "f", "dev", "신고 원문 그대로 적는다")]}, statef)
        check("라운드도 없는데 add-finding 을 받았다",
              _cli("add-finding", "fresh", "--severity", "low", "--note", "아직 라운드가 없다") == "REJECTED")

        # ── I-12 배선 — 측정 필드가 **CLI 로** 들어가고 빠진 것은 거부되는가.
        #    `--mode` 필수는 **새 케이스만**이다. 표지 없는 옛 케이스의 옛 형태는 옛 판과 같은 전이를 낸다.
        def _seed_new():
            """_seed() 와 같은 자리(B5 를 도는 중, 라운드 1 끝)의 **새** 케이스."""
            c = copy.deepcopy(_ok_new_case())
            _touch(c, "B5", "wip")
            _touch(c, "B6", "unknown")
            c["verify"] = {"rounds": 1, "clean_streak": 1, "open_medium": 0, "open_low": 0,
                           "deferred": [], "rounds_b5": 1, "history": [_hist(1)]}
            c["evidence"] = [e for e in c["evidence"] if e["kind"] != "verifier"]
            save({"schema_version": SCHEMA_VERSION, "cases": [c]}, statef)
            return c["id"]

        cid = _seed_new()
        _rc, _o = _cli_out("set-verify", cid, "--round", "2", "--high", "0", "--verifiers", "3")
        check("새 케이스의 --mode 없는 set-verify 를 그 이유로 거부하지 않는다",
              _rc == "REJECTED" and "새 케이스는 --mode" in _o)
        _rc, _o = _cli_out("set-verify", cid, "--round", "2", "--high", "0", "--mode", "device")
        check("검증자 증거도 --verifiers 도 없는 라운드를 그 이유로 거부하지 않는다",
              _rc == "REJECTED" and "검증자 증거가 없다" in _o)
        check("거부된 set-verify 가 이력을 늘렸다", len(verify_history(_case())) == 1)

        # 옛 케이스의 옛 형태 — 옛 판(이력 없음)과 **같은 전이**여야 한다. 순수 전이를 손으로 한 결과와 맞댄다.
        for _hi in (0, 1):
            cid = _seed()
            _want = copy.deepcopy(_case())
            apply_verify_round(_want, 2, _hi, 0, 2)
            _rc, _o = _cli_out("set-verify", cid, "--round", "2", "--high", str(_hi), "--low", "2")
            _got = _case()
            check(f"옛 케이스 옛 형태(--high {_hi})를 거부했다: {_o.strip()[-100:]}", _rc == "ACCEPTED")
            check(f"  옛 형태(--high {_hi})의 전이가 옛 판과 다르다",
                  _got["verify"] == _want["verify"]
                  and _got["phases"]["B4"]["state"] == _want["phases"]["B4"]["state"]
                  and _got["gate"] == _want["gate"] and _got["source_digest"] == _want["source_digest"])
            check(f"  옛 형태(--high {_hi})가 이력을 남겼다", not verify_history(_got))
        cid = _seed()
        _rc, _o = _cli_out("set-verify", cid, "--round", "2", "--high", "1", "--found-by", "verifier=1")
        check("옛 형태에 --found-by 만 준 것을 그 이유로 거부하지 않는다",
              _rc == "REJECTED" and "--found-by·--verifiers 는" in _o)
        for _v in ("A", "B", "C"):
            _cli("add-evidence", cid, "--kind", "verifier", "--round", "2", "--verifier-id", _v,
                 "--core", "yes", "--note", "핵심 현상 소멸 확인")
        check("걸린 검증자 증거 수보다 적게 적었는데 받았다",
              _cli("set-verify", cid, "--round", "2", "--high", "0", "--mode", "device",
                   "--verifiers", "2") == "REJECTED")
        check("검증자 증거로 수를 세는 set-verify 를 못 받는다",
              _cli("set-verify", cid, "--round", "2", "--high", "0", "--mode", "code_capture") == "ACCEPTED")
        _h = (verify_history(_case()) or [{}])[-1]
        check("CLI 가 라운드 이력을 안 남겼다: " + repr(_h),
              (_h.get("round"), _h.get("mode"), _h.get("verifiers"), _h.get("found_by"))
              == (2, "code_capture", 3, {}))
        for _bad_fb in ((), ("--found-by", "verifier=2"), ("--found-by", "느낌=1"),
                        ("--found-by", "verifier"), ("--found-by", "verifier=-1")):
            cid = _seed()
            check(f"HIGH 1 에 발견 주체 {_bad_fb} 를 받았다",
                  _cli("set-verify", cid, "--round", "2", *_R2, "--high", "1", *_bad_fb) == "REJECTED")
        cid = _seed()
        check("HIGH 0 에 발견 주체를 받았다",
              _cli("set-verify", cid, "--round", "2", *_R2, "--high", "0", "--found-by", "codex=1") == "REJECTED")
        cid = _seed()
        check("Codex·사람이 찾은 HIGH 를 못 적는다",
              _cli("set-verify", cid, "--round", "2", *_R2, "--high", "2",
                   "--found-by", "codex=1", "--found-by", "human=1") == "ACCEPTED")
        check("  발견 주체가 원장에 안 남았다",
              (verify_history(_case()) or [{}])[-1].get("found_by") == {"codex": 1, "human": 1})
        # 게이트 빨강은 HIGH 가 아니다(정본 «검증 시작 조건»). 새로 적을 때 gate 주체를 거부한다.
        cid = _seed()
        _rc_g, _o_g = _cli_out("set-verify", cid, "--round", "2", *_R2, "--high", "1", "--found-by", "gate=1")
        check("게이트가 찾은 HIGH 를 새로 받았다(게이트 빨강은 HIGH 가 아니다)",
              _rc_g == "REJECTED" and "gate= 는 받지 않는다" in _o_g and _case()["verify"]["rounds"] != 2)

        # 새 케이스 — `new` 가 표지를 붙이고, 책임 층·닫힌 시각이 CLI 로 들어간다.
        save({"schema_version": SCHEMA_VERSION, "cases": []}, statef)
        check("new 가 새 케이스를 못 만든다",
              _cli("new", "m-cli", "--title", "t", "--feature", "f", "--raw", "신고 원문 그대로다") == "ACCEPTED")
        _mc = _case() if _cases() else {}
        check("new 가 측정 필드 표지를 안 붙였다",
              _mc.get("metrics_rev") == METRICS_REV and "cause_layer" in _mc and "closed_at" in _mc
              and (_mc.get("verify") or {}).get("history") == [])
        check("원인 증거 없이 책임 층을 받았다", _cli("set-cause-layer", "m-cli", "ui") == "REJECTED")
        _nc = _ok_new_case()
        _nc["id"] = "m-cl"
        _nc["cause_layer"] = None
        for _q in ("B3", "B4", "B5", "B6"):
            _nc["phases"][_q] = {"state": "unknown", "at": None, "note": ""}
        save({"schema_version": SCHEMA_VERSION, "cases": [_nc]}, statef)
        check("모르는 책임 층을 받았다", _cli("set-cause-layer", "m-cl", "느낌") == "REJECTED")
        check("원인 증거가 있는데 책임 층을 못 받는다", _cli("set-cause-layer", "m-cl", "repository") == "ACCEPTED")
        check("  책임 층이 안 들어갔다", _case().get("cause_layer") == "repository")
        _cc = _ok_new_case()
        _cc["id"], _cc["resolution"] = "m-close", "fixed"
        save({"schema_version": SCHEMA_VERSION, "cases": [_cc]}, statef)
        check("close 를 못 한다", _cli("close", "m-close") == "ACCEPTED")
        check("  close 가 closed_at 을 안 찍었다", _is_ts(_case().get("closed_at")))
        check("reopen 을 못 한다", _cli("reopen", "m-close") == "ACCEPTED")
        check("  reopen 이 closed_at 을 안 지웠다", _case().get("closed_at") is None)
        _oc = copy.deepcopy(_ok_case())
        _oc["resolution"] = "fixed"
        save({"schema_version": SCHEMA_VERSION, "cases": [_oc]}, statef)
        _cli("close", _oc["id"])
        _cli("reopen", _oc["id"])
        check("옛 케이스를 닫았다 다시 열었는데 closed_at 이 남았다",
              _case().get("closed_at") is None and _case().get("status") == "active")
        _oc2 = copy.deepcopy(_ok_case())
        save({"schema_version": SCHEMA_VERSION, "cases": [_oc2]}, statef)
        _cli("reopen", _oc2["id"])
        check("  닫힌 적 없는 옛 케이스에 reopen 이 closed_at 키를 만들었다", "closed_at" not in _case())

        # 지표 명령 — JSON 이 나오고, 날짜 모양이 틀리면 거부한다.
        _out = io.StringIO()
        with contextlib.redirect_stdout(_out), contextlib.redirect_stderr(io.StringIO()):
            try:
                main(["--file", statef, "metrics", "--json", "--since", "2026-09-24"])
            except SystemExit:
                pass
        try:
            _mj = json.loads(_out.getvalue())
        except ValueError:
            _mj = {}
        check("metrics --json 이 코호트 셋을 안 낸다",
              set((_mj.get("cohorts") or {})) == {"all", "reported_since_2026-09-24", "metrics_rev"})
        check("metrics --since 가 날짜 아닌 값을 받았다", _cli("metrics", "--since", "어제") == "REJECTED")

        # ── 사람 판단 종료 배선(verify-close) · Codex 안내가 **CLI 출력에** 나오는가.

        _vc = _at_cap()
        save({"schema_version": SCHEMA_VERSION, "cases": [_vc]}, statef)
        _why_ok = "R1 HIGH 1 고침 · R2 HIGH 1 고침 · R3 HIGH 0 이고 상한이라 닫는다"
        check("verify-close 가 --why 없이 받았다",
              _cli("verify-close", _vc["id"], "--who", "사용자: 닫자") == "REJECTED")
        _rc, _o = _cli_out("verify-close", _vc["id"], "--who", "사용자: 닫자", "--why", "닫자")
        check("verify-close 가 짧은 --why 를 명령에서 거부하지 않는다",
              _rc == "REJECTED" and "--why 에 라운드별 사실을" in _o)
        _rc, _o = _cli_out("verify-close", _vc["id"], "--who", " ", "--why", _why_ok)
        check("verify-close 가 빈 --who 를 명령에서 거부하지 않는다",
              _rc == "REJECTED" and "--who 에 사용자 답 원문을" in _o)
        check("거부된 verify-close 가 기록을 남겼다", not _case().get("verify_override"))
        _rc, _o = _cli_out("verify-close", _vc["id"], "--who", "사용자: 3라운드 했으니 닫자", "--why", _why_ok)
        check("verify-close 를 상한에서 못 연다", _rc == "ACCEPTED")
        check("  다음 할 일(B5 pass)을 안 알려 준다", "B5 pass" in _o)
        _vr = _case().get("verify_override") or {}
        check("verify-close 가 종류·라운드별 사실을 안 남겼다",
              _vr.get("kind") == HUMAN_CLOSE and len(_vr.get("round_facts") or []) == 3
              and _vr.get("rounds_b5") == 3 and _vr.get("who") == "사용자: 3라운드 했으니 닫자")
        check("verify-close 뒤 B5 통과를 못 한다", _cli("set-phase", _vc["id"], "B5", "pass") == "ACCEPTED")
        check("B5 가 통과한 뒤 verify-close 를 또 받았다",
              _cli("verify-close", _vc["id"], "--who", "사용자: 닫자", "--why", _why_ok) == "REJECTED")
        _vc2 = _at_cap(rounds_b5=2)
        save({"schema_version": SCHEMA_VERSION, "cases": [_vc2]}, statef)
        _rc, _o = _cli_out("verify-close", _vc2["id"], "--who", "사용자: 닫자", "--why", _why_ok)
        check("상한 전(B5 2라운드)에 verify-close 를 명령에서 거부하지 않는다",
              _rc == "REJECTED" and "상한(3라운드)에 닿은 뒤에만" in _o)
        check("  거부됐는데 기록이 남았다", not _case().get("verify_override"))
        # 고쳐 쓰기 배선 — Codex 안내가 그 명령을 가리키고, 명령이 원장을 다시 계산한다.
        cid = _seed_new()
        for _v in ("A", "B", "C"):
            _cli("add-evidence", cid, "--kind", "verifier", "--round", "2", "--verifier-id", _v,
                 "--core", "yes", "--note", "핵심 현상 소멸 확인")
        _rc, _o = _cli_out("set-verify", cid, "--round", "2", "--mode", "code_capture", "--high", "0",
                           "--medium", "6", "--low", "4")
        check("Codex 안내가 고쳐 쓰기 명령을 안 가리킨다", _rc == "ACCEPTED" and "--amend" in _o)
        _rc, _o = _cli_out("set-verify", cid, "--round", "1", "--amend", "--high", "1", "--found-by", "codex=1")
        check("가장 최근이 아닌 라운드 고쳐 쓰기를 그 이유로 거부하지 않는다",
              _rc == "REJECTED" and "가장 최근 라운드" in _o)
        _rc, _o = _cli_out("set-verify", cid, "--round", "2", "--amend", "--high", "1", "--found-by", "codex=1",
                           "--mode", "device")
        check("고쳐 쓰기에 --mode 를 받았다", _rc == "REJECTED" and "방식·검증자 수를 고치지 않는다" in _o)
        _rc, _o = _cli_out("set-verify", cid, "--round", "2", "--amend", "--high", "1", "--found-by", "codex=1",
                           "--medium", "5")
        _h2 = (verify_history(_case()) or [{}])[-1]
        check("CLI 고쳐 쓰기를 못 한다: " + _o.strip()[-120:], _rc == "ACCEPTED")
        check("  CLI 고쳐 쓰기가 값을 안 바꿨다: " + repr(_h2),
              (_h2.get("high"), _h2.get("medium"), _h2.get("low"), _h2.get("found_by")) == (1, 5, 4, {"codex": 1}))
        check("  CLI 고쳐 쓰기 뒤에도 클린으로 남았다",
              _case()["verify"]["clean_streak"] == 0 and _case()["phases"]["B4"]["state"] == "wip")
        # 새 케이스 라운드 가드 배선 — 상한 뒤 4라운드째·B5 첫 라운드 정독을 CLI 가 막고, 옛 케이스는 그대로 받는다.
        def _save_era(cid, rounds, marked=True):
            x = _era(rounds, marked=marked)
            x["id"] = cid
            save({"schema_version": SCHEMA_VERSION, "cases": [x]}, statef)
            for _v in ("A", "B", "C"):
                _cli("add-evidence", cid, "--kind", "verifier", "--round", str(len(rounds) + 1),
                     "--verifier-id", _v, "--core", "yes", "--note", "핵심 현상 소멸 확인")

        # 회귀: 승인된 케이스 정책은 실제 CLI 전이와 validate 양쪽에서 작동한다.
        def _policy_seed(votes=("codex-isolated",), core="yes"):
            _save_era("policy", [])
            x = _case()
            x["evidence"] = [e for e in x["evidence"] if e["kind"] != "verifier"]
            save({"schema_version": SCHEMA_VERSION, "cases": [x]}, statef)
            for vid in votes:
                _cli("add-evidence", "policy", "--kind", "verifier", "--round", "1",
                     "--verifier-id", vid, "--core", core, "--note", "격리 검증 결과")

        def _policy_approve(*extra, who="사용자: Codex 격리 검증으로 대체", why="승인한 1명 검증을 이 케이스에 적용"):
            return _cli("verify-override", "policy", "--who", who, "--why", why, *extra)

        def _policy_round():
            return _cli("set-verify", "policy", "--round", "1", "--mode", "device", "--high", "0")

        _policy_seed()
        check("policy: 승인 1명+Codex 옵션 CLI 거부", _policy_approve("--min-verifiers", "1", "--allow-codex") == "ACCEPTED")
        check("policy: 승인 Codex 1명 B5 라운드 거부", _policy_round() == "ACCEPTED")
        # 수렴 예외는 검증 후 다시 남긴다(라운드 사실을 보존).
        _policy_approve("--min-verifiers", "1", "--allow-codex")
        check("policy: 승인 Codex 1명 B5 pass 거부", _cli("set-phase", "policy", "B5", "pass") == "ACCEPTED")
        check("policy: 원장 승인 옵션 소실", (_case().get("verify_override") or {}).get("min_verifiers") == 1
              and (_case().get("verify_override") or {}).get("allow_codex") is True)
        approved = _era([("device", 0)])
        approved["verify_override"] = {"who": "사용자: Codex 격리 검증으로 대체", "why": "승인한 1명 검증",
                                       "min_verifiers": 1, "allow_codex": True, "rounds_done": 1}
        approved["evidence"] = [e for e in approved["evidence"] if e["kind"] != "verifier"] + [
            {"kind": "verifier", "at": "x", "note": "격리 검증", "round": 1,
             "verifier_id": "codex-isolated", "core": "yes"}]
        approved["verify"]["history"][0]["verifiers"] = 1
        _touch(approved, "B5", "pass")
        check("policy: 승인 원장 정상 구현 거부", not errs_of(approved))
        check("policy: 승인 정책 render 비가시", "Codex 격리 검증으로 대체" in render(load(statef)))
        for key, bad in (("min_verifiers", 0), ("min_verifiers", True), ("min_verifiers", 4),
                         ("allow_codex", "true"), ("allow_codex", 1), ("who", " "), ("why", "")):
            x = copy.deepcopy(approved)
            x["verify_override"][key] = bad
            _touch(x, "B5", "wip")  # 인원/만장일치 검사에 가려 모양 검사가 꺼지지 않게
            check(f"policy: invalid override {key}={bad!r} 통과", bool(errs_of(x)))
        for bad in (None, [], "override"):
            x = copy.deepcopy(approved)
            x["verify_override"] = bad
            save({"schema_version": SCHEMA_VERSION, "cases": [x]}, statef)
            check(f"policy: invalid shape {bad!r} CLI validate 거부 누락/크래시", _cli("validate") == "REJECTED")
        save({"schema_version": SCHEMA_VERSION, "cases": [approved]}, statef)
        check("policy: route B6 승인 원문 소실", "Codex 격리 검증으로 대체" in _cli_out("route", "--case", approved["id"])[1])
        report_path = os.path.join(cli, "policy-report.md")
        with open(report_path, "w", encoding="utf-8") as fh:
            fh.write("사람 검증 예외: " + json.dumps(approved["verify_override"], ensure_ascii=False))
        check("policy: report 등록 실패", _cli("add-evidence", approved["id"], "--kind", "report", "--path", report_path) == "ACCEPTED")
        reported = _case()
        check("policy: report 승인 스냅샷 소실", ev(reported, "report")[-1].get("verify_override") == approved["verify_override"])
        _touch(reported, "B6", "pass")
        check("policy: B6 스냅샷 정상 거부", not errs_of(reported))
        ev(reported, "report")[-1].pop("verify_override", None)
        check("policy: B6 스냅샷 제거 통과", any("스냅샷" in e for e in errs_of(reported)))
        x = copy.deepcopy(approved)
        _touch(x, "B5", "wip")
        # 실행 트리에 .git 이 없어도(rcm tree 스냅샷) 같은 드리프트 계약을 실증한다.
        # 운영의 git 불능 거부는 위 봉인 검사(fail-closed)가 별도로 검사한다. git 불가 오류를 드리프트로
        # 인정하면 비교 검사를 지워도 초록이므로, 실제 임시 저장소의 지문으로
        # 동일 지문의 정상 전이와 봉인 뒤 코드 변경의 거부를 함께 확인한다.
        # 러너가 물려준 GIT_* 변수(GIT_DIR 등)가 임시 저장소를 가리지 않게 걷어 낸다.
        with _tf.TemporaryDirectory(prefix="qa_case_policy_digest_") as policy_git:
            def _pg(*args):
                env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
                env.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
                return _sp.run(["git", "-C", policy_git, *args], capture_output=True, text=True,
                               check=True, timeout=20, env=env)
            _pg("init", "-q")
            _pg("-c", "user.name=QA selftest", "-c", "user.email=qa-selftest@example.invalid",
                "-c", "core.hooksPath=/dev/null", "commit", "--allow-empty", "-qm", "digest fixture")
            real_digest = globals()["source_digest"]
            try:
                globals()["source_digest"] = lambda *args, **kwargs: real_digest(policy_git)
                x["source_digest"] = source_digest()
                check("policy: 임시 git 지문 양성 대조", x["source_digest"] is not None)
                save({"schema_version": SCHEMA_VERSION, "cases": [x]}, statef)
                check("policy: 승인 뒤 동일 digest 정상 거부",
                      _cli("set-phase", x["id"], "B5", "pass") == "ACCEPTED")
                with open(os.path.join(policy_git, "changed.dart"), "w", encoding="utf-8") as fh:
                    fh.write("// 봉인 뒤 추가된 코드\n")
                save({"schema_version": SCHEMA_VERSION, "cases": [x]}, statef)
                verdict, reason = _cli_out("set-phase", x["id"], "B5", "pass")
                check("policy: 승인 뒤 digest 드리프트 통과",
                      verdict == "REJECTED" and "코드가 바뀌었다" in reason)
            finally:
                globals()["source_digest"] = real_digest
        x["source_digest"] = None
        _touch(x, "B4", "wip")
        save({"schema_version": SCHEMA_VERSION, "cases": [x]}, statef)
        check("policy: 승인 뒤 B4 순서 생략 통과", _cli("set-phase", x["id"], "B5", "pass") == "REJECTED")
        capped = _era([("device", 0), ("code_capture", 0), ("code_capture", 0)])
        capped["verify_override"] = copy.deepcopy(approved["verify_override"])
        capped["verify_override"]["rounds_done"] = 3
        capped["evidence"] = [e for e in capped["evidence"] if e["kind"] != "verifier"] + [
            {"kind": "verifier", "at": "x", "note": "격리 검증", "round": r,
             "verifier_id": "codex-isolated", "core": "yes"} for r in (1, 2, 3)]
        for h in capped["verify"]["history"]:
            h["verifiers"] = 1
        save({"schema_version": SCHEMA_VERSION, "cases": [capped]}, statef)
        check("policy: verify-close 승인 정책 보존 실패", _cli("verify-close", capped["id"], "--who", "사용자: 여기서 종료",
              "--why", "R1 기기 클린 · R2·R3 정독 클린 · 승인한 1명씩 확인") == "ACCEPTED")
        closed_override = _case().get("verify_override") or {}
        check("policy: verify-close 승인 원문 소실", (closed_override.get("verifier_policy_approval") or {}).get("who")
              == approved["verify_override"]["who"] and closed_override.get("min_verifiers") == 1 and closed_override.get("allow_codex") is True)
        x = copy.deepcopy(approved)
        del x["verify_override"]
        check("policy: 정책 제거 통과", bool(errs_of(x)))
        x = copy.deepcopy(approved)
        x["evidence"] = [e for e in x["evidence"] if e["kind"] != "verifier"]
        check("policy: 검증자 제거 통과", bool(errs_of(x)))
        x = copy.deepcopy(approved)
        x["verify"].update(rounds=0, rounds_b5=0, history=[])
        check("policy: 0라운드 통과", bool(errs_of(x)))
        for core in ("no", "unsure"):
            x = copy.deepcopy(approved)
            for e in ev(x, "verifier"):
                e["core"] = core
            check(f"policy: 승인 {core} 통과", bool(errs_of(x)))
        for votes, opts, accepted in ((("A",), (), False), (("codex-isolated",), ("--min-verifiers", "1"), False),
                                     (("A",), ("--min-verifiers", "1"), True),
                                     (("codex-isolated",), ("--allow-codex",), False),
                                     ((), ("--min-verifiers", "1", "--allow-codex"), False)):
            _policy_seed(votes)
            _policy_approve(*opts)
            check(f"policy: votes={votes} opts={opts} 전이 오류", (_policy_round() == "ACCEPTED") is accepted)
        _policy_seed(("A",))
        _policy_approve()
        check("policy: legacy override 인원 자동 면제", _policy_round() == "REJECTED")
        for who, why in ((" ", "사유"), ("답 원문", " ")):
            _policy_seed()
            check("policy: 빈 답/사유 CLI 수용", _policy_approve("--min-verifiers", "1", "--allow-codex", who=who, why=why) == "REJECTED")
        _policy_seed(("A",))
        check("policy: 다른 케이스 기본 1명 통과", _policy_round() == "REJECTED")

        _save_era("g-cap", [("device", 1), ("code_capture", 0), ("code_capture", 0)])
        _rc, _o = _cli_out("set-verify", "g-cap", "--round", "4", "--mode", "device", "--high", "0")
        check("상한 뒤 4라운드째를 그 이유로 거부하지 않는다", _rc == "REJECTED" and "다음 라운드를 적지 않는다" in _o)
        check("  거부됐는데 라운드가 늘었다", _case()["verify"]["rounds"] == 3)
        _cli("verify-override", "g-cap", "--who", "reviewer", "--why", "사람이 한 라운드 더 돌리기로 했다")
        _rc, _o = _cli_out("set-verify", "g-cap", "--round", "4", "--mode", "device", "--high", "0")
        check("override 를 거친 4라운드째를 거부했다: " + _o.strip()[-100:], _rc == "ACCEPTED")
        _save_era("g-hc", [("device", 1), ("code_capture", 0), ("code_capture", 0)])
        _cli("verify-close", "g-hc", "--who", "사용자: 3라운드 했으니 닫자", "--why", "R1 HIGH 1 고침 · R2·R3 정독 클린 · 상한")
        _rc_b5 = _cli("set-phase", "g-hc", "B5", "pass")
        _rc, _o = _cli_out("set-verify", "g-hc", "--round", "4", "--mode", "device", "--high", "0")
        check("사람 판단 종료 → B5 pass 뒤 4라운드째를 그 이유로 거부하지 않는다(B5 pass " + _rc_b5 + ")",
              _rc_b5 == "ACCEPTED" and _rc == "REJECTED" and "사람 판단으로 닫았다" in _o)
        _save_era("g-old", [("device", 1), ("code_capture", 0), ("code_capture", 0)], marked=False)
        _rc, _o = _cli_out("set-verify", "g-old", "--round", "4", "--high", "0")
        check("옛 케이스의 4라운드째(옛 형태)를 새 가드로 막았다: " + _o.strip()[-100:], _rc == "ACCEPTED")
        _save_era("g-first", [])
        _rc, _o = _cli_out("set-verify", "g-first", "--round", "1", "--mode", "code_capture", "--high", "0")
        check("새 케이스 B5 첫 라운드 정독을 그 이유로 거부하지 않는다",
              _rc == "REJECTED" and "첫 라운드는 실빌드 기기" in _o)
        _rc, _o = _cli_out("set-verify", "g-first", "--round", "1", "--mode", "device", "--high", "0")
        check("새 케이스 B5 첫 라운드 기기를 거부했다: " + _o.strip()[-100:], _rc == "ACCEPTED")
        _rc, _o = _cli_out("route", "--case", "g-first")
        check("기기 클린 1라운드 뒤 라우터가 정독 라운드를 안내하지 않는다: " + _o.strip()[-120:],
              "--mode code_capture" in _o)
        cid = _seed_new()
        for _v in ["A", "B", "C"][:REQUIRED_VERIFIERS - 1] + ["codex"]:     # Codex 표가 정족수의 마지막 자리를 채운다
            _cli("add-evidence", cid, "--kind", "verifier", "--round", "2", "--verifier-id", _v,
                 "--core", "yes", "--note", "핵심 현상 소멸 확인")
        _rc, _o = _cli_out("set-verify", cid, "--round", "2", "--mode", "code_capture", "--high", "0")
        check("새 케이스 B5 라운드를 Codex 표로 정족수를 채워 받았다",
              _rc == "REJECTED" and f"격리 검증자 증거 {REQUIRED_VERIFIERS}명 이상이 먼저 걸려야" in _o)
        cid = _seed_new()
        _rc, _o = _cli_out("set-verify", cid, "--round", "2", "--mode", "code_capture", "--high", "0",
                           "--verifiers", "3")
        check("새 케이스가 증거 없는 --verifiers 3 을 받았다",
              _rc == "REJECTED" and "검증자 수를 걸린 증거로만 센다" in _o)
        cid = _seed()
        _rc, _o = _cli_out("set-verify", cid, "--round", "2", "--mode", "device", "--high", "0", "--verifiers", "3")
        check("옛 케이스의 --verifiers(증거 없음)를 새 규칙으로 막았다: " + _o.strip()[-80:], _rc == "ACCEPTED")

        cid = _seed()
        _rc, _o = _cli_out("set-verify", cid, "--round", "2", *_R2, "--high", "0", "--medium", "6", "--low", "4")
        check("MEDIUM·LOW 10건 라운드에 Codex 안내가 없다", _rc == "ACCEPTED" and "Codex" in _o)
        cid = _seed()
        _rc, _o = _cli_out("set-verify", cid, "--round", "2", *_R2, "--high", "0", "--medium", "5", "--low", "4")
        check("MEDIUM·LOW 9건 라운드에 Codex 안내가 나왔다", _rc == "ACCEPTED" and "Codex" not in _o)
        cid = _seed()
        _rc, _o = _cli_out("set-verify", cid, "--round", "2", "--high", "0", "--medium", "6", "--low", "4")
        check("옛 형태(이력 없음) 라운드의 Codex 안내가 거부될 --amend 를 권한다: " + _o.strip()[-120:],
              _rc == "ACCEPTED" and "Codex" in _o and "--amend" not in _o)

        # ── 격리 시험이 찾은 HIGH 다섯을 **CLI 그대로**. 명령의 사전 검사와 validate 가 같은 계약을
        #    이중으로 막는 자리가 있어 결과만 보면 한 층을 지워도 초록이다 — 거부 문구로 어느 층이 막았는지 본다.
        # ① 검증 0라운드 + verify-override → B5 pass 를 받으면 안 된다(옛 판은 «검증자 <3» 으로 막았다).
        _save_era("h-zero", [])
        _cli("verify-override", "h-zero", "--who", "x", "--why", "y")
        _rc, _o = _cli_out("set-phase", "h-zero", "B5", "pass")
        check("검증 0라운드 + verify-override 로 B5 통과를 받았다: " + _o.strip()[-100:],
              _rc == "REJECTED" and "B5 라운드가 하나도 없다" in _o)
        # ①-변형: B4 통과 전(B5 가 아닌) 라운드에 표 하나만 걸고 적은 뒤 override
        _vx = _era([])
        _vx["id"] = "h-nonb5"
        _vx["phases"]["B4"] = {"state": "wip", "at": "2026-10-02T08:00:00+0900", "note": ""}
        _vx["phases"]["B5"] = {"state": "unknown", "at": None, "note": ""}
        save({"schema_version": SCHEMA_VERSION, "cases": [_vx]}, statef)
        _cli("add-evidence", "h-nonb5", "--kind", "verifier", "--round", "1", "--verifier-id", "A",
             "--core", "yes", "--note", "핵심 현상 소멸 확인")
        _rc1 = _cli("set-verify", "h-nonb5", "--round", "1", "--mode", "device", "--high", "0")
        _rc2 = _cli("set-phase", "h-nonb5", "B4", "pass")
        _cli("verify-override", "h-nonb5", "--who", "x", "--why", "y")
        _rc, _o = _cli_out("set-phase", "h-nonb5", "B5", "pass")
        check(f"B5 아닌 라운드 한 표 + override 로 B5 통과를 받았다(라운드 {_rc1} · B4 {_rc2}): " + _o.strip()[-100:],
              _rc1 == "ACCEPTED" and _rc2 == "ACCEPTED" and _rc == "REJECTED" and "B5 라운드가 하나도 없다" in _o)
        # ② 한 글자 답 원문
        _save_era("h-who", [("device", 1), ("code_capture", 0), ("code_capture", 0)])
        _rc, _o = _cli_out("verify-close", "h-who", "--who", "가", "--why", "R1 HIGH 1 고침 · R2·R3 정독 클린 · 상한")
        check("한 글자 답 원문(«가»)의 verify-close 를 거부했다: " + _o.strip()[-100:], _rc == "ACCEPTED")
        _save_era("h-who0", [("device", 1), ("code_capture", 0), ("code_capture", 0)])
        _rc, _o = _cli_out("verify-close", "h-who0", "--who", "  ", "--why", "R1 HIGH 1 고침 · R2·R3 정독 클린 · 상한")
        check("빈 답 원문의 verify-close 를 그 이유로 거부하지 않는다", _rc == "REJECTED" and "--who 에 사용자 답 원문" in _o)
        # ③ 라운드 3 MED·LOW 10건 → Codex 숨은 HIGH → 고쳐 쓰기 → verify-close → B5 pass → B6 가 I-11 에 안 막힌다
        _save_era("h-prom", [("device", 1), ("device", 1)])
        _defs = [x for i in range(1, 6) for x in ("--defer", f"medium: 미룬 MEDIUM {i}번 — 무엇이 남았나")] + \
                [x for i in range(1, 6) for x in ("--defer", f"low: 미룬 LOW {i}번 — 무엇이 남았나")]
        _rc0 = _cli("set-verify", "h-prom", "--round", "3", "--mode", "device", "--high", "0",
                    "--medium", "5", "--low", "5", *_defs)
        _rc, _o = _cli_out("set-verify", "h-prom", "--round", "3", "--amend", "--high", "1",
                           "--found-by", "codex=1", "--medium", "4", "--low", "5")
        check(f"미룬 기록을 안 옮긴 고쳐 쓰기를 그 이유로 거부하지 않는다(라운드 3 {_rc0}): " + _o.strip()[-120:],
              _rc0 == "ACCEPTED" and _rc == "REJECTED" and "--promote" in _o and "DEF1" in _o)
        _rc, _o = _cli_out("set-verify", "h-prom", "--round", "3", "--amend", "--high", "1",
                           "--found-by", "codex=1", "--medium", "4", "--low", "5", "--promote", "DEF3")
        _d3 = next((d for d in _case()["verify"]["deferred"] if d.get("id") == "DEF3"), {})
        check("--promote 를 준 고쳐 쓰기를 거부했거나 옮기지 않았다: " + _o.strip()[-120:],
              _rc == "ACCEPTED" and (_d3.get("promoted") or {}).get("to") == "high")
        _x = _case()
        _touch(_x, "B4", "pass")
        _x["gate"] = "GREEN"
        save({"schema_version": SCHEMA_VERSION, "cases": [_x]}, statef)      # 다시 고치고 게이트를 초록으로 만든 모양
        _rc1 = _cli("verify-close", "h-prom", "--who", "가", "--why", "R1·R2 HIGH 1 고침 · R3 Codex 숨은 HIGH 1 고침")
        _rc2 = _cli("set-phase", "h-prom", "B5", "pass")
        _x = _case()
        _touch(_x, "B6", "pass")
        check(f"고쳐 쓰기 → verify-close({_rc1}) → B5 pass({_rc2}) 뒤 B6 를 I-11 이 막는다: "
              + "; ".join(e for e in errs_of(_x) if "I-11" in e),
              _rc1 == "ACCEPTED" and _rc2 == "ACCEPTED" and not any("I-11" in e for e in errs_of(_x)))
        _rc, _o = _cli_out("set-verify", "h-prom", "--round", "4", "--mode", "device", "--high", "0",
                           "--promote", "DEF1")
        check("--amend 없는 --promote 를 그 이유로 거부하지 않는다", _rc == "REJECTED" and "--amend 와 함께만" in _o)
        # ⑤ 상한에서 만장일치만 깨진 케이스 — route 가 STOP, verify-close 는 거부(닫아도 B5 통과가 막히므로)
        _save_era("h-split", [("device", 1), ("device", 1), ("device", 0)])
        _x = _case()
        for e in _x["evidence"]:
            if e["kind"] == "verifier" and e.get("round") == 3 and e.get("verifier_id") == "v3":
                e["core"] = "unsure"
        save({"schema_version": SCHEMA_VERSION, "cases": [_x]}, statef)
        _rc, _o = _cli_out("route", "--case", "h-split")
        check("상한에서 만장일치만 깨졌는데 route 가 STOP 이 아니다: " + _o.strip()[-120:],
              "STOP" in _o and "검증자 조건" in _o and "add-evidence" not in _o)
        _rc, _o = _cli_out("verify-close", "h-split", "--who", "가", "--why", "R1·R2 HIGH 1 고침 · R3 기기 HIGH 0, 한 명 unsure")
        check("만장일치가 깨졌는데 verify-close 를 그 이유로 거부하지 않는다: " + _o.strip()[-120:],
              _rc == "REJECTED" and "검증자 조건을 못 채웠다" in _o)
        _cli("verify-override", "h-split", "--who", "가", "--why", "한 라운드 더 돌린다")
        _rc, _o = _cli_out("route", "--case", "h-split")
        check("override 뒤 route 가 다음 라운드를 안내하지 않는다: " + _o.strip()[-120:],
              "ACTION" in _o and "다음 라운드" in _o and "add-evidence" not in _o)

        # ── 종류 배선 — `new --kind` · `set-kind` · 대조군 파일 검사가 **CLI 로** 도는가.
        #    위 순수 검사들은 argparse 등록이나 dispatch 를 통째로 빼먹어도 전부 초록이다.
        def _by(cid):
            return next(c for c in json.load(open(statef, encoding="utf-8"))["cases"]
                        if c["id"] == cid)

        save({"schema_version": SCHEMA_VERSION, "cases": []}, statef)
        check("new --kind asset 이 CLI 에 없다",
              _cli("new", "k-asset", "--title", "riv 교체", "--feature", "listing",
                   "--branch", "dev", "--kind", "asset",
                   "--raw", "목록 일러스트 riv 를 이 파일로 바꿔 주세요") == "ACCEPTED")
        check("new --kind 가 원장에 안 실렸다", _by("k-asset").get("kind") == "asset")
        check("--kind 없는 new 가 깨졌다",
              _cli("new", "k-plain", "--title", "t", "--feature", "f", "--branch", "dev",
                   "--raw", "신고 원문 그대로 적는다") == "ACCEPTED")
        check("--kind 없는 new 가 defect 로 안 적혔다", _by("k-plain").get("kind") == "defect")
        check("모르는 kind 로 new 를 받았다",
              _cli("new", "k-bad", "--title", "t", "--feature", "f", "--branch", "dev",
                   "--kind", "느낌", "--raw", "신고 원문 그대로 적는다") == "REJECTED")
        check("set-kind 가 CLI 에 없다", _cli("set-kind", "k-plain", "change") == "ACCEPTED")
        check("set-kind 가 종류를 안 바꿨다", _by("k-plain").get("kind") == "change")
        check("모르는 kind 로 set-kind 를 받았다", _cli("set-kind", "k-plain", "느낌") == "REJECTED")
        _before = open(statef, encoding="utf-8").read()
        check("없는 케이스에 set-kind 를 받았다", _cli("set-kind", "그런케이스없다", "asset") == "REJECTED")
        check("없는 케이스 set-kind 가 파일을 바꿨다", open(statef, encoding="utf-8").read() == _before)

        # 대조군 파일 검사 — asset 은 납품 파일(.riv)을 받고, defect 는 못 받는다.
        _png = os.path.join(cli, "shot.png")
        open(_png, "wb").write(b"\x89PNG\r\n\x1a\n" + b"x" * 4096)
        _riv = os.path.join(cli, "listing.riv")
        open(_riv, "wb").write(b"RIVE\x07\x00" + b"\x11" * 4096)
        _tiny = os.path.join(cli, "empty.riv")
        open(_tiny, "wb").write(b"RIVE")
        _rel = lambda p: os.path.relpath(p, ROOT)      # noqa: E731 — 셀프테스트 안의 한 줄

        def _addctrl(kind, path, ekind="control_capture"):
            """종류가 `kind` 인 빈 케이스 하나를 세우고 그 증거를 붙여 본다. kind=None 이면 **키 없음**."""
            c = blank_case("kc", "t", "f", "dev", "신고 원문 그대로 적는다",
                           kind=kind or DEFAULT_CASE_KIND)
            if kind is None:
                c.pop("kind", None)
            save({"schema_version": SCHEMA_VERSION, "cases": [c]}, statef)
            return _cli("add-evidence", "kc", "--kind", ekind, "--path", _rel(path), "--note", "n")

        check("asset 의 대조군으로 납품 파일(.riv)을 못 받는다", _addctrl("asset", _riv) == "ACCEPTED")
        check("change 의 대조군으로 납품 파일을 못 받는다", _addctrl("change", _riv) == "ACCEPTED")
        check("defect 의 대조군으로 이미지가 아닌 파일을 받았다", _addctrl("defect", _riv) == "REJECTED")
        check("kind 없는 옛 케이스가 이미지 아닌 대조군을 받았다", _addctrl(None, _riv) == "REJECTED")
        check("asset 이어도 «지금 화면» 은 이미지여야 한다", _addctrl("asset", _riv, "capture") == "REJECTED")
        check("asset 이어도 수정 후 캡처는 이미지여야 한다",
              _addctrl("asset", _riv, "after_capture") == "REJECTED")
        check("asset 의 빈 대조군 파일을 받았다", _addctrl("asset", _tiny) == "REJECTED")
        # 양성 대조 — 늘 거부하면 위가 공짜로 통과한다.
        check("asset 이 진짜 캡처를 대조군으로 못 받는다", _addctrl("asset", _png) == "ACCEPTED")
        check("defect 가 진짜 캡처를 대조군으로 못 받는다", _addctrl("defect", _png) == "ACCEPTED")

        # 조이는 방향은 validate 가 막는다 — asset(1회)으로 지난 B2 를 defect 로 되돌리지 못한다.
        # ⚠️ 이 자리의 `_at` 는 앞의 «단계까지 pass» 헬퍼가 아니라 증거 리스트 헬퍼다(같은 이름이
        #    나중에 다시 정의된다) — 단계는 손으로 세운다.
        _k2 = copy.deepcopy(_ok_case())
        for _q in ("B3", "B4", "B5", "B6"):
            _k2["phases"][_q] = {"state": "unknown", "at": None, "note": ""}
        _k2["kind"] = "asset"
        _k2["repro"].update(successes=1, attempts=1, flaky=True)
        _k2["evidence"] = [e for e in _k2["evidence"] if e["kind"] != "repro_run"]
        _k2["evidence"].append({"kind": "repro_run", "at": "x", "note": "", "result": "success"})
        save({"schema_version": SCHEMA_VERSION, "cases": [_k2]}, statef)
        check("전제: asset 1회 케이스가 원장에 성하게 앉는다", _cli("validate") == "ACCEPTED")
        check("asset→defect 되돌리기를 받았다(재현 1회인데)",
              _cli("set-kind", _k2["id"], "defect") == "REJECTED")
        check("거부된 set-kind 가 종류를 바꿨다", _by(_k2["id"]).get("kind") == "asset")
    finally:
        _sh.rmtree(cli, ignore_errors=True)

    # 새 검사는 함수로 모아 이 한 자리에서 부른다(다른 브랜치와 겹치지 않게).
    _selftest_ledger_lock(check, fails)
    _selftest_findings(check, fails)
    _selftest_freshness(check, fails)
    _selftest_patch_ledger_paths(check, fails)
    _selftest_two_verifiers(check, fails)
    _selftest_regression_tag(check, fails)
    _selftest_ac_delta(check, fails)
    _selftest_verify_rule(check, fails)
    _selftest_b5_carry_one_round(check, fails)

    for f in fails:
        print(f"   ✗ {f}")
    MIN_CHECKS = 1105     # +40 (B5 이어받기·1라운드 종료) +8 (테스트 약화 막기: §4 동결)
    #                     # +39 (B5 이어받기: 모형 레포의 시험·로직·dev 머지 양성과 화면·assets·rois 음성 · 원장 대조 · 배선 · set-gate 재봉인 · B5 1라운드 종료 경계 MED 3·4 · HIGH 1 · 한 명 · 한 모델 · 마무리 정리 기준)
    #                     # +8 (테스트 약화 막기: B3 통과의 §4 동결 · §4 밖 변경은 그대로 · B4·B5 거부 · 재승인 재동결 · 대조 검토 기록 배선 2)
    #                     # +15 (다시 받는 대조 검토의 바뀐 항목: ac_trace.py delta 의 시험 단위·도우미·시험 밖 본문·조건 문장·주석 태그·더함·지움)
    #                     # +143 (검증 정책 표지 — 라운드·원인 분석·사용자 보고·override 범위·옛 ⛔·마무리 정리 123 · 모형 레포의 구간·원장 제외·같은 지문 거부·누적·무관 변경 봉인·B6 18 · 옛 바닥 899 와 실제 901 의 차이 2)
    #                     # +1 (임시 git 지문의 동일 지문 정상 전이)
    #                     # +18 (회귀 태그 판정·B4 통과 전제) · +3 (문자열 안 태그 모양 거부 2 · B4 호출 연결 1)
    #                     # +23 (B5 라운드당 격리 검증자 2명 — 2명 통과 · 1명 거부 · 3명 기록 호환 · 승인 상한 3)
    #                     # +4 (수정 내용 지문이 원장 폴더를 세지 않는다 · 옆 폴더 · 코드 대조)
    #                     # +3 (다른 묶음 트리의 수정 후 캡처 교체 · 사람 판단 종료 뒤 B5 통과의 표 지문 면제)
    #                     # +50 (수정 내용 지문 · 케이스 브랜치 대조)
    #                     # +1 (git 없는 tree의 임시 git 지문 양성 대조)
    #                     # +27 (격리 검증 HIGH 고침과 끝단 보고서 게이트·요약 상태 시험)
    #                     # +169 (원장 락·원자적 쓰기 30 · B5 MEDIUM·LOW 누적 58 · 증거 신선도·B5 봉인·게이트 결합·시나리오 입력·무대 기록 81)
    #                     # +39 (케이스별 명시 인원/Codex 승인 · CLI · B6 스냅샷 · 음성 대조)
    #                     # +15 (상한에서 검증자 조건만 못 채워도 STOP · 그때 verify-close 거부 · 상한 전엔 다음 라운드 안내)
    #                     # +17 (미룬 MEDIUM·LOW 를 HIGH 로 옮기는 set-verify --amend --promote · I-11 안내 방향)
    #                     # +3 (verify-close 의 답 원문은 공백을 걷고 한 글자 이상이면 받는다)
    #                     # +5 (사람 예외가 있어도 격리 검증자 3명이 돈 B5 라운드 하나는 있어야 한다)
    #                     # +3 (이력 없는 라운드의 Codex 안내는 --amend 를 권하지 않는다)
    #                     # +2 (사람 판단 종료 뒤 4라운드째 거부)
    #                     # +16 (새 케이스 B5 라운드마다 격리 검증자 3명 · Codex 표는 정족수 밖)
    #                     # +30 (새 케이스 B5 종료 조건 · 상한 뒤 4라운드·첫 라운드 정독 가드)
    #                     # +18 (set-verify --amend — Codex 가 찾은 숨은 HIGH 로 최근 라운드 고쳐 쓰기)
    #                     # +7 (옛 케이스 옛 형태 set-verify 호환 · 새 케이스만 --mode 필수)
    #                     # +13 (B5 상한 3라운드 · 연속 클린 안의 기기 라운드)
    #                     # +29 (I-3b 사람 판단 종료 verify-close · Codex 안내)
    #                     # +90 (I-12 측정 필드 — 라운드 이력·책임 층·닫힌 시각·지표)
    #                     # +13 (server_side 가 B2 를 프로브로 대신한다)
    #                     # +31 (`new --branch` 선택 · 자리표시자 머지 검사 + 모형 레포 양성대조)
    # ⚠️ **커버리지 바닥.** 실패 수만 세면 «검사가 0건 돌았다» 와 «문제가 없다» 가 같은
    #    색이다 — 조기 return 하나로 `PASS (0 실패)` rc=0 이 나온다(실제로
    #    사본에 변이를 심어 실증했다). 형제 `selftest_worktree.sh` 는 이미 바닥이 있었고
    #    그것만 물었다. **현재 실제 건수로 못박는다** — 느슨한 floor 는 검사 여럿이
    #    사라져도 통과시킨다. 검사를 줄였으면 이 숫자도 같이 낮춰라.
    if ran[0] < MIN_CHECKS:
        fails.append(f"검사가 {ran[0]}건만 돌았다 — 최소 {MIN_CHECKS}건(앞에서 죽었거나 누가 지웠다)")
        print(f"   ✗ {fails[-1]}")
    print(f"[qa_case] selftest {'FAIL' if fails else 'PASS'} "
          f"({len(fails)} 실패 · {ran[0]}건 돎, 최소 {MIN_CHECKS})")
    sys.exit(1 if fails else 0)


# ---------------------------------------------------------------- main
def main(argv=None):
    # ⚠️ `--selftest` 를 `selftest` 로 접는다. `verify_selftest_registry.py` 의 스캐너가
    #    **`--selftest` 낱말**로 진입점을 찾으므로, 서브커맨드만 있으면 「진입점이 없다」로 읽혀
    #    선언 대상에서 빠진다 — 실제로 게이트가 이걸 부르는데 GATE·SELF·NOWHERE 어디에도 없었고
    #    그 호출 줄을 지워도 아무 데서도 안 빨개졌다.
    _a = list(sys.argv[1:] if argv is None else argv)
    if _a and _a[0] == "--selftest":
        argv = ["selftest"] + _a[1:]
    ap = argparse.ArgumentParser(prog="qa_case")
    ap.add_argument("--file", default=STATE_PATH, help="cases.json 경로")
    sub = ap.add_subparsers(dest="cmd", required=True)

    n = sub.add_parser("new"); n.add_argument("id"); n.add_argument("--title", required=True)
    n.add_argument("--feature", required=True)
    # ⚠️ **선택이다.** 접수 때는 비워 둔다 — 자리표시자 `dev` 를 넣으면 머지 검사가
    #    전 건에 ⚠️ 를 달아 진짜 신호가 묻힌다. 진짜 브랜치는 묶음이 정해질 때 `set-branch`.
    n.add_argument("--branch", help="(선택) 이미 정해졌으면. 접수 때는 비워 둔다 — 0b 가 set-branch 로 박는다")
    n.add_argument("--raw", required=True, help="QA 신고 원문 그대로(요약 금지)")
    n.add_argument("--recur-of", dest="recur_of",
                   help="(선택) 닫힌 같은 기능 케이스와 같은 증상이 다시 들어왔으면 그 케이스 id — 그 기능의 재라운드 기기 판정이 2명이 된다")
    n.add_argument("--kind", choices=sorted(CASE_KINDS),
                   help="defect(기본) · change(디자인 변경) · asset(자산 교체). "
                        "뒤 둘은 「정상」이 앱 화면이 아니라 시안·납품 파일이다")

    sb = sub.add_parser("set-branch", help="케이스가 고쳐질 브랜치를 바꿔 기록한다(접수 후에 정해진다)")
    sb.add_argument("case"); sb.add_argument("--branch", required=True)

    sr = sub.add_parser("set-recur", help="닫힌 같은 기능 케이스와 같은 증상이 다시 들어왔다고 적는다(그 기능의 재라운드 기기 판정 2명)")
    sr.add_argument("id"); sr.add_argument("--of", required=True, help="같은 증상이었던 닫힌 케이스 id")
    sk = sub.add_parser("set-kind", help="케이스 종류를 바꿔 기록한다(B1 이 「결함이 아니라 시안 변경」으로 판정)")
    sk.add_argument("case"); sk.add_argument("kind", choices=sorted(CASE_KINDS))

    vp = sub.add_parser("verify-policy", help="케이스별 사용자 승인 검증자 정책(다음 라운드부터; 수렴 면제 없음)")
    vp.add_argument("case")
    vp.add_argument("--minimum", type=int, required=True, choices=range(1, MAX_VERIFIERS + 1),
                    help=f"이 케이스의 라운드마다 받을 격리 검증자 수(기본 {REQUIRED_VERIFIERS}, 최대 {MAX_VERIFIERS})")
    vp.add_argument("--allow-codex", action="store_true")
    vp.add_argument("--from-round", type=int, required=True)
    vp.add_argument("--approval", required=True, help="사용자 답 원문 그대로")

    vo = sub.add_parser("verify-override"); vo.add_argument("case")
    vo.add_argument("--who", required=True, help="결정한 사람과 답 원문(요약 금지)"); vo.add_argument("--why", required=True)
    vo.add_argument("--min-verifiers", type=int, choices=range(1, MAX_VERIFIERS + 1),
                    help=f"이 케이스만 적용할 승인 인원(기본 {REQUIRED_VERIFIERS}, 최대 {MAX_VERIFIERS})")
    vo.add_argument("--allow-codex", action="store_true", help="이 케이스만 Codex 표를 정족수·판정에 포함")
    vc = sub.add_parser("verify-close", help="B5 상한(3라운드)에서 사람 판단으로 닫는다 — 정식 전이")
    vc.add_argument("case")
    vc.add_argument("--who", required=True, help="사람이 답한 문장 그대로(요약 금지)")
    vc.add_argument("--why", required=True, help="라운드마다 무엇이 나왔고 무엇을 고쳤나")

    sp = sub.add_parser("set-phase"); sp.add_argument("case"); sp.add_argument("phase", choices=PHASES)
    sp.add_argument("state", choices=sorted(PHASE_STATE)); sp.add_argument("--note")

    se = sub.add_parser("set-expected"); se.add_argument("case")
    se.add_argument("--source", required=True, choices=sorted(EXPECTED_SOURCES))
    se.add_argument("--ref", required=True); se.add_argument("--text", required=True)

    sr = sub.add_parser("set-repro"); sr.add_argument("case")
    sr.add_argument("--recipe"); sr.add_argument("--confirmed", choices=["true", "false"])

    ae = sub.add_parser("add-evidence"); ae.add_argument("case")
    ae.add_argument("--kind", required=True, choices=sorted(EVIDENCE_KINDS))
    ae.add_argument("--path"); ae.add_argument("--note"); ae.add_argument("--src")
    ae.add_argument("--page", help="(ac_accept) 사람이 마지막 UNSOUND 대조 검토를 받아들인 결정 페이지 주소")
    ae.add_argument("--round", type=int)
    ae.add_argument("--result", choices=["success", "fail", "SOUND", "UNSOUND"],
                    help="repro_run 은 success|fail, ac_review 는 SOUND|UNSOUND(검토 원문 마지막 줄 verdict 와 같아야 한다)")
    ae.add_argument("--verifier-id", dest="verifier_id"); ae.add_argument("--core", choices=["yes", "no", "unsure"])
    ae.add_argument("--model", choices=VERIFIER_MODELS,
                    help="(verifier) 실제 모델. Codex 모델은 verify-policy --allow-codex 승인 B5 라운드에서만 쓴다")
    ae.add_argument("--lane", choices=list(VERIFIER_LANES),
                    help="(verifier) device = 기기 판정 짝 · read = 코드·캡처 정독 짝(첫 라운드에 함께 적는다)")
    ae.add_argument("--stage", help="(verifier·after_capture) 4.5 통합 무대 경로나 그 매니페스트 — 무대가 어느 브랜치 끝으로 "
                                    "구워졌는지를 증거에 복사한다(기록만 한다)")
    ae.add_argument("--reuse-why", dest="reuse_why",
                    help="(표지 케이스 after_capture) 앞 회차 캡처와 같은 내용이거나 회차 시작 전에 찍힌 파일을 그래도 쓰는 사유 — 원장에 남는다")
    ae.add_argument("--late-before-why", dest="late_before_why",
                    help="(표지 케이스) B4 통과 뒤에 «전» 증거(capture·control_capture)를 걸어야 하는 사유 — 원장에 남는다")

    sup = sub.add_parser("supersede-evidence",
                         help="같은 경로의 증거를 다시 만들었을 때 사유와 함께 교체를 기록한다")
    sup.add_argument("case"); sup.add_argument("--path", required=True)
    sup.add_argument("--why", required=True, help="무엇을 왜 다시 만들었나(라운드·사유)")
    sup.add_argument("--reuse-why", dest="reuse_why",
                     help="(표지 케이스 after_capture) 앞 회차 캡처와 같은 내용이거나 회차 시작 전 파일로 교체하는 사유 — 원장에 남는다")

    ab = sub.add_parser("add-block"); ab.add_argument("case"); ab.add_argument("--q", required=True)
    rb = sub.add_parser("resolve-block"); rb.add_argument("case"); rb.add_argument("block")
    rb.add_argument("--answer", required=True)

    ac = sub.add_parser("add-cycle"); ac.add_argument("case"); ac.add_argument("--round", type=int, required=True)
    ac.add_argument("--found", type=int, required=True); ac.add_argument("--fixed", type=int, required=True)
    ac.add_argument("--open", type=int, required=True); ac.add_argument("--note")

    sv = sub.add_parser("set-verify"); sv.add_argument("case"); sv.add_argument("--round", type=int, required=True)
    sv.add_argument("--high", type=int, help="이 라운드의 HIGH 발견 수 — 0 이면 클린(수렴 기준)")
    sv.add_argument("--medium", type=int, help="남은 MEDIUM 수(수렴을 안 깬다)")
    sv.add_argument("--low", type=int, help="남은 LOW 수(수렴을 안 깬다)")
    # 라운드 이력(verify.history) — 라운드마다 덮어쓰지 않고 한 줄씩 남는다(측정 필드).
    sv.add_argument("--mode", choices=list(VERIFY_MODES),
                    help="device = 실빌드 기기 검증 · code_capture = 기기 없이 코드와 캡처 정독. "
                         "새 케이스는 필수, 표지 없는 옛 케이스는 빼면 옛 판과 같이 이력 없이 적는다")
    sv.add_argument("--verifiers", type=int,
                    help="검증자 수. 생략하면 이 라운드에 걸린 verifier 증거의 서로 다른 id 수")
    sv.add_argument("--found-by", dest="found_by", action="append", metavar="'verifier=2,codex=1'",
                    help="HIGH 를 누가 찾았나(verifier·codex·gate·human). 합이 --high 와 같아야 한다")
    sv.add_argument("--amend", action="store_true",
                    help="가장 최근 라운드를 Codex 가 찾은 숨은 HIGH 로 고쳐 쓴다(다음 라운드를 적기 전에만). "
                         "--high 는 고친 뒤 그 라운드의 HIGH 수, --found-by 는 원래 주체 + codex=<더한 수>")
    sv.add_argument("--defer", action="append", metavar="'low: 무엇이 남았나'",
                    help="남은 MEDIUM·LOW 를 한 줄씩(여러 번). 나중에 적으려면 `add-finding`")
    sv.add_argument("--promote", action="append", metavar="DEF<n>",
                    help="(--amend 와 함께) 미룬 MEDIUM·LOW 가운데 HIGH 로 올린 지적의 id(여러 번). "
                         "줄인 --medium/--low 만큼 옮긴다")
    # 하위호환 — 옛 호출(`--clean true|false`)이 그대로 돈다. qa-defect-verify/SKILL.md 가 이걸 쓴다.
    sv.add_argument("--clean", choices=["true", "false"], help="(옛) true=HIGH 0 · false=HIGH 1")

    sv.add_argument("--seen", action="append", metavar="DEF<n>",
                    help="(표지 케이스) 앞 라운드에서 넘어온 열린 지적을 이번 라운드에도 다시 봤다 — 기록을 새로 만들지 "
                         "않고 last_seen_round 만 갱신한다. 넘어온 열린 지적은 --seen 이 없어도 이 라운드 개수에 센다")

    rf = sub.add_parser("resolve-finding",
                        help="(표지 케이스) 남은 MEDIUM·LOW 하나를 근거와 함께 닫는다 — 다음 라운드부터 남은 지적에서 빠진다")
    rf.add_argument("case"); rf.add_argument("finding", metavar="DEF<n>")
    rf.add_argument("--kind", required=True, choices=list(RESOLVE_KINDS))
    rf.add_argument("--ref", required=True,
                    help="escalated = 원장의 새 케이스 id · fixed = 회귀 테스트 경로(레포 상대)나 커밋 sha · "
                         "withdrawn = 판단 근거(라운드·표)")
    rf.add_argument("--why", required=True, help=f"왜 닫나(withdrawn 은 {MIN_WITHDRAW_WHY}자 이상)")
    rf.add_argument("--by", help="withdrawn 이면 필수 — 철회를 판단한 검증자 id 또는 human:<누구>")

    aa = sub.add_parser("ack-analysis",
                        help="(검증 정책 표지 케이스) B5 3라운드에도 HIGH 일 때 원인 분석을 적는다 — 있어야 4라운드가 열린다")
    aa.add_argument("case")
    aa.add_argument("--by", required=True, help="원인을 분석한 격리 에이전트(고친 쪽이 아닌 에이전트)")
    aa.add_argument("--cause", required=True,
                    help=f"왜 같은 오류가 계속 나는가 — 파일:라인 근거 포함 {MIN_ANALYSIS_CAUSE}자 이상")
    aa.add_argument("--policy-conflict", dest="policy_conflict", required=True, choices=["yes", "no"],
                    help="원인이 정책 충돌(사용자 결정·시안·승인 스펙·계약끼리 부딪힘)인가")
    aa.add_argument("--block", help="정책 충돌이면 사용자에게 물은 ⛔ id(add-block 이 만든 BLK<n>)")

    at = sub.add_parser("add-triage",
                        help="(검증 정책 표지 케이스) B5 통과 뒤 마지막 라운드 MEDIUM·LOW 하나의 마무리 정리 항목을 적는다")
    at.add_argument("case"); at.add_argument("finding", metavar="DEF<n>")
    at.add_argument("--detail", required=True, help="상세 내용 — 무엇이 어디서 어떻게 남았나")
    at.add_argument("--how", required=True, help="고치는 방법")
    at.add_argument("--impact", required=True, choices=list(TRIAGE_GRADES), help="기능 코드에 주는 영향(H·M·L)")
    at.add_argument("--difficulty", required=True, choices=list(TRIAGE_GRADES), help="수정 난이도(H·M·L)")
    at.add_argument("--time", required=True, choices=list(TRIAGE_GRADES), help="걸리는 시간(H·M·L)")
    at.add_argument("--status", required=True, choices=list(TRIAGE_STATUSES),
                    help="판정과 같아야 한다 — fixed = 고쳐야 하는 항목을 고쳤다(--ref 필수) · reported = 고칠 대상이 아닌 항목을 보고서에 남긴다")
    at.add_argument("--ref", help="fixed 면 필수 — 고친 커밋 sha 나 그 지적을 잠근 회귀 테스트 경로(레포 상대)")
    at.add_argument("--doc-card", dest="doc_card", action="store_true",
                    help="(fixed 만) 지적이 그 케이스 카드 문서(docs/project-guide/qa-cases/<id>/)에 관한 것이고 그 문서로 고쳤다 — "
                         "봉인 뒤 그 카드 폴더를 바꾼 커밋이나 바뀐 카드 파일을 근거로 받는다(ref_kind=card, 게이트 재봉인 대상 아님)")

    af = sub.add_parser("add-finding", help="마지막 라운드에 남은 MEDIUM·LOW 를 뒤늦게 적는다")
    af.add_argument("case"); af.add_argument("--severity", required=True, choices=list(DEFER_SEVERITIES))
    af.add_argument("--note", required=True, help="무엇이 남았나(개수 말고 내용)")

    sg = sub.add_parser("set-gate"); sg.add_argument("case")
    sg.add_argument("value", choices=["GREEN", "RED", "UNKNOWN"])
    sg.add_argument("--log", help="게이트 출력 로그 파일(GREEN 이면 필수)"); sg.add_argument("--note")
    sg.add_argument("--summary", help="gate_batch.py 가 쓴 build/gate-summary.json — status=green · source_sha=HEAD 를 본다")
    sg.add_argument("--unbound-why", dest="unbound_why",
                    help="(표지 케이스) 그 트리의 게이트 기록(qa-batch-gate-job)에 묶지 못한 초록을 받아야 하는 사유 — 증거에 남는다")

    ss = sub.add_parser("set-scenarios"); ss.add_argument("case"); ss.add_argument("--path", required=True)
    ss.add_argument("--count", type=int, required=True)
    ss.add_argument("--input", help="scenario_input.py build 가 고정한 input.json — 표지 케이스는 필수. case_id·input_digest·"
                                    "scenarios.md 첫 줄 표지를 대조한다")
    sm = sub.add_parser("set-sim"); sm.add_argument("case"); sm.add_argument("udid"); sm.add_argument("--device")
    sres = sub.add_parser("set-resolution"); sres.add_argument("case")
    sres.add_argument("kind", choices=sorted(RESOLUTIONS))
    scl = sub.add_parser("set-cause-layer", help="결함 책임 층(원인 증거를 건 뒤, B3 통과 전에)")
    scl.add_argument("case"); scl.add_argument("layer", choices=list(CAUSE_LAYERS))

    sub.add_parser("close").add_argument("case")
    sub.add_parser("reopen").add_argument("case")
    sp = sub.add_parser("park"); sp.add_argument("case"); sp.add_argument("--why", required=True)
    sub.add_parser("validate")
    rt = sub.add_parser("route"); rt.add_argument("--case")
    bc = sub.add_parser("batch-candidates")
    bc.add_argument("--json", action="store_true")
    bc.add_argument("--quiet", action="store_true", help="제외 목록을 찍지 않는다")
    bc.add_argument("--all", action="store_true", help="닫힌 케이스도 판정한다")
    bc.add_argument("--no-git", action="store_true",
                    help="브랜치가 이미 머지됐는지 안 본다(git 이 없거나 느린 자리)")
    sub.add_parser("show").add_argument("case")
    rn = sub.add_parser("render"); rn.add_argument("--check", action="store_true")
    mt = sub.add_parser("metrics", help="원장 지표(읽기 전용) — 규칙을 바꾸기 전후 비교용")
    mt.add_argument("--json", action="store_true")
    mt.add_argument("--since", help="이 날짜(YYYY-MM-DD) 이후 접수된 케이스만 따로 센 코호트도 낸다")
    sub.add_parser("selftest")
    # ⚠️ `--selftest` 별칭. `verify_selftest_registry.py` 의 스캐너는 **`--selftest` 낱말**로
    #    진입점을 찾으므로, 서브커맨드만 있으면 「진입점이 없다」로 읽혀 선언 대상에서 빠진다 —
    #    실제로 게이트가 이걸 부르는데 GATE·SELF·NOWHERE 어디에도 없었고, 그 호출 줄을 지워도
    #    아무 데서도 안 빨개졌다.
    sub.add_parser("--selftest")

    a = ap.parse_args(argv)
    _CMDLINE[:] = ["qa_case.py", *(_a if _a else [])]
    handler = {
        "new": cmd_new, "set-branch": cmd_set_branch, "set-kind": cmd_set_kind, "set-recur": cmd_set_recur,
        "set-phase": cmd_set_phase, "set-expected": cmd_set_expected,
        "verify-policy": cmd_verify_policy, "verify-override": cmd_verify_override, "verify-close": cmd_verify_close,
        "add-finding": cmd_add_finding, "resolve-finding": cmd_resolve_finding,
        "ack-analysis": cmd_ack_analysis, "add-triage": cmd_add_triage,
        "set-repro": cmd_set_repro, "add-evidence": cmd_add_evidence,
        "supersede-evidence": cmd_supersede_evidence, "add-block": cmd_add_block,
        "resolve-block": cmd_resolve_block, "add-cycle": cmd_add_cycle, "set-verify": cmd_set_verify,
        "set-gate": cmd_set_gate, "set-scenarios": cmd_set_scenarios, "set-sim": cmd_set_sim,
        "set-resolution": cmd_set_resolution, "close": cmd_close, "reopen": cmd_reopen, "park": cmd_park,
        "set-cause-layer": cmd_set_cause_layer,
        "validate": cmd_validate, "route": cmd_route, "show": cmd_show, "render": cmd_render,
        "batch-candidates": cmd_batch_candidates, "metrics": cmd_metrics,
        "selftest": cmd_selftest,
    }[a.cmd]
    # 읽기 명령은 락을 안 잡는다 — 원장은 원자적으로만 바뀌므로 읽는 쪽은 늘 온전한 파일을 본다.
    #   쓰기 명령은 «락 → 읽기 → 바꾸기 → 검사 → 쓰기» 를 한 덩어리로 한다(ledger_txn 주석).
    if a.cmd in READ_ONLY_CMDS or (a.cmd == "render" and a.check):
        handler(a, load(a.file))
        return
    with ledger_txn(a.file) as state:
        handler(a, state)


if __name__ == "__main__":
    main()
