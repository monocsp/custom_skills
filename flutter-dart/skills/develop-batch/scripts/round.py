#!/usr/bin/env python3
"""round — develop-batch 회차 명세(round.json)를 세우고 검사하고, 워커가 자기 범위를 지켰는지 본다.

develop-batch 는 develop-looping-process 루프 여러 바퀴를 한 회차로 묶는다. 묶음 하나가 실행 트랙·리비전
하나의 루프 한 바퀴(P1~P7)이고, 워커가 묶음마다 자기 워크트리에서 일한다. 진행판(dlp)·게이트·기기·머지·
보고는 오케스트레이터 하나가 회차 트리에서 맡는다. 같은 일을 QA 일괄 진행이 먼저 했고 사고는 늘 같은 자리에서
났다:
  · 계획 단계 워커가 코드를 고쳤다 — 사람 결정을 건너뛴 수정이다.
  · 워커가 자기 트리 밖을 밟았다. 그런데 «밖» 을 전후 스냅샷 하나로 보면 다른 워커와 오케스트레이터의 정상
    쓰기까지 침범으로 읽혀 늘 울리거나(그래서 무시되거나), 커밋돼 깨끗해진 변경을 놓친다(M10·G38).
  · 셸 상태가 Bash 호출 사이에 안 남아, 어느 묶음이 어느 브랜치·워크트리·기준 커밋인지를 손으로 다시 맞추다
    틀렸다(G15).
그래서 회차의 사실을 파일 하나에 적고, 판정은 그 파일과 git 이 준 목록만 받는 순수 함수가 한다.

회차 명세가 갖는 것과 갖지 않는 것:
  · 갖는다 — 기준 커밋, 하네스 판(파일 해시), 묶음↔트랙·리비전·브랜치·워크트리, 쓸 수 있는 경로, 의존, 머지 순서,
    공동 계약과 그 고정 다이제스트, 파동(id)과 디스패치 기록(시작 sha·입력·결과 해시), 계획 승인 연결.
  · 갖지 않는다 — 단계·승인 상태. 그것은 진행판(dlp)이 정본이다. 명세가 두 번째 상태 머신이 되면 둘이
    어긋난다.

P2(구현)는 넘김(handover)에서 시작한다. 승인본만 «계획 승인본» 으로 커밋하고, 고정한 dev 를 병합하고, 묶음 트리와
회차 트리의 하네스 판이 같은지 본 뒤 push 한다. P2 워커는 자기 브랜치에 커밋까지만 하고, 결과 JSON 을 묶음 트리의
gitignore 자리(<private>/dev-batch-results/)에 쓴다. push·게이트·진행판은 오케스트레이터가 파동을 닫은 뒤 한다.
P2 파동 동안 묶음 브랜치 ref 는 움직여도 되므로(워커가 커밋한다) 보호 영역에서 빼고, 닫을 때 커밋 구간을 본다.

보호 영역은 «파동 동안 동결» 한다. 오케스트레이터는 트랙 생성·P1 시작 기록을 먼저 끝내고 `wave open` 으로
보호 영역(회차 트리·메인 레포·이 파동 묶음들의 브랜치)의 지문을 뜬다. 워커가 도는 동안 결과는 회차 폴더로만
모은다. 메인 레포에서 dev 를 받거나 동기화하는 일도 파동 동안은 하지 않는다. `wave close` 가 묶음마다 결과·
check-p1·보호 영역 지문을 대조한 뒤에야 그 묶음이 닫힌다. 디스패치와 결과는 그 파동의 id 에 묶인다 — 거둔(abort)
파동의 결과로는 닫을 수도 승인을 연결할 수도 없다. 워커는 spec 의 «파동» 줄을 결과의 wave 로 되돌려 주고, collect 가
지금 파동과 대조한다(같은 묶음·리비전의 옛 결과를 새 파동의 결과로 받지 않는다). 승인은 파동을 닫을 때 적은 산출물
지문과 지금 내용이 같고, 그 묶음의 마지막 계획 시도가 받아들인 결과일 때만 연결한다.

파동은 일부만 닫을 수 있다(`wave close --bundles B4`). 닫은 묶음은 결과를 받아들여 push·게이트·검증으로 가고, 남은
묶음은 같은 파동에서 계속 일한다. 닫을 때 보호 영역 지문 전체를 대조한 뒤, 남은 묶음 기준으로 지문을 다시 뜬다.
진행판은 파동 동안에도 env.sh 의 dlp 로 쓸 수 있는데, 열린 파동에 든 묶음의 트랙·브랜치를 건드리는 쓰기만 거부한다
(`ledger-write`). 받은 쓰기는 지문 옆 기록(guard.json 의 journal)에 쓰기 전후 해시를 남기고, 닫을 때 «지문 → 기록 →
지금» 이 끊김 없이 이어지는지 본다. 이어지지 않으면 env.sh 밖에서 진행판이 바뀐 것이라 닫지 않는다. 파동 묶음의
트랙·브랜치 기록은 따로 해시를 떠 두고 그대로인지 본다.

P6(갭 수정)은 P2 와 같은 틀(커서·커밋 구간·push·게이트)을 쓴다. 다른 것은 결과다 — 컴포넌트 영수증 대신, 파동을 열기
전에 고정한 «확정 GAP 목록»(`p6-gaps`, 진행판 counts 와 대조)마다 고친 커밋과 회귀 테스트를 받는다. P2 도중 dev 를
다시 받는 길은 `rehandover` 다. 그 병합 커밋을 커서로 삼고, 병합으로 들어온 dev 쪽 커밋은 범위·영수증·커버리지
검사에서 뺀다(넘김 뒤 P2 구간을 «재넘김 병합으로 나눈 조각» 으로 센다).

공동 계약(묶음 하나가 쓰고 다른 묶음이 읽는 파일)은 소유 묶음의 계획 승인 때 다이제스트를 고정하고,
`deliver` 가 읽는 묶음의 워크트리에 gitignore 사본(<private>/dev-batch-inputs/…)으로 넣는다. 워커는 남의
트리를 읽지 않으므로 이 사본이 유일한 입력이다. preflight 가 사본의 해시를 고정값과 대조한다.

검사가 보는 것과 못 보는 것(정직하게):
  · check-p1   — 계획 단계 워커의 트리. HEAD 가 기준 커밋 그대로이고, 작업 트리 변경(추적·미추적·삭제·
                 이름 바꿈의 양쪽)이 p1.write 안이고, p1.required 가 있고, 바뀐 경로에 심볼릭 링크가 없다.
                 필수 산출물은 «있나» 만 본다 — 문서 내용·ROI 계약의 타당성·계획의 완성도는 사람과 검증자 몫이다.
  · check-scope— 구현 단계 워커의 트리. 넘김 뒤 P2 시작점부터의 커밋 구간(커밋마다 건드린 경로의 합집합)과 작업
                 트리 변경이 owns ∪ shared ∪ 영수증 폴더 안이고 진행판 두 파일을 건드리지 않았다. 계획 산출(p1.write)은
                 승인본이라 넣지 않는다.
  · P2 닫기    — check-scope 에 더해 HEAD 가 시작점의 자손이고 병합이 없음, 작업 트리 깨끗함, 승인본·심볼릭 링크,
                 shared JSON 등록부의 기존 키·값 보존(객체 배열은 식별 키로 짝지어 순서·값을 본다. 묶음이 등록부
                 원점 뒤에 스스로 넣은 항목은 옮기거나 값을 고칠 수 있고, 지우는 것은 거부한다), 영수증(승인
                 컴포넌트 목록·메타데이터·검토 원문 해시), 파동 동안 원격 브랜치 그대로. 영수증 내용의 타당성과
                 테스트가 수용조건을 덮었는지는 사람·검증자 몫이다.
  · P6 닫기    — P2 와 같은 구간 검사에, 확정 GAP 마다 그 차례(확정 뒤)의 커밋과 회귀 테스트(@Tags regression,
                 그 GAP 커밋이 건드린 test/…_test.dart)가 있는가. 고친 것이 옳은지는 P5 재감사(격리 검증자) 몫이다.
  · guard      — 파동을 열 때와 닫을 때 보호 영역의 HEAD·로컬 dev/main·파동 묶음 브랜치·작업 트리 상태(경로·
                 상태·내용 해시)가 같고, 진행판 두 파일은 지문 → 쓰기 기록 → 지금이 이어지며, 파동 묶음의 트랙·
                 브랜치 기록이 그대로인가. 메인 레포는 init --main-volatile 로 적은 정확한 경로(원격 게이트 도구의
                 산출물 회수 기록 같은 것)만 예외다.
  · 못 보는 것 — ①작성자. check-p1·check-scope 는 경로만 보므로 워커 A 가 워커 B 의 허용 경로에 쓰면 둘 다
                 통과한다. ②다른 워커의 작업 트리 내용. 그 트리는 정상적으로 움직이므로 전후 비교로는 침범과
                 정상 쓰기를 가를 수 없다(브랜치 ref 는 P1 파동 동안 움직이면 안 되므로 그것은 본다).
                 ③중간에 바꿨다가 되돌린 것. 지문은 열 때와 닫을 때 두 시점만 본다. ④p1.scratch(gitignore
                 작업물). 선언만 하고 검사했다고 주장하지 않는다. ⑤Orca worker 의 셸이 배정 워크트리에 선다는
                 것은 다른 경로 접근을 기술적으로 막지 않는다. «외부 쓰기를 다 막았다» 고 말하지 않는다.
                 ⑥파동 중 진행판 쓰기를 누가 했는지. env.sh 의 dlp 를 거친 쓰기는 열린 묶음의 기록만 막으므로,
                 같은 함수로 다른 묶음의 기록을 쓰면 오케스트레이터의 쓰기와 구별하지 못한다. 쓰기 기록(guard.json)을
                 고쳐 사슬을 맞추는 것도 막지 못한다.

  사용(회차 명세 경로는 --round 또는 환경변수 DEV_BATCH_ROUND — 현재 트리로 폴백하지 않는다):
    round.py init         --id <회차 id> [--base-ref <원격>/<통합 브랜치>] [--main-volatile <메인 레포 상대경로> …]
                          # base-ref 를 안 주면 origin/dev, 없으면 origin 의 기본 브랜치
    round.py add-bundle   --id B0 --feature <f> --title <t> --track <트랙> --rev <리비전> --track-mode new|existing
                          [--parent-track <트랙>] [--carries <트랙> …] --branch <b> --worktree <절대경로>
                          --write <경로> … --required <경로> … [--scratch <경로> …] [--owns <경로> …]
                          [--shared <경로> …] [--plan-depends B0 …] [--impl-depends B0 …] --merge-order <n>
                          [--continues B0]   # 머지 전 묶음의 다음 판 — 같은 브랜치·워크트리의 지금 HEAD 에서 새 트랙으로
    round.py contract     --path <경로> --owner B0
    round.py set          [--bundle B0 --add-owns 경로 … --add-shared 경로 …] [--orca-run run_…] [--resume "<한 줄>"]
    round.py approve      --what "<무엇>" --by <사람> --at <YYYY-MM-DD> --quote "<사용자 원문>"
    round.py validate | show [--bundle B0] [--json] | ready
    round.py deliver      --bundle B1          # 계획 의존 묶음의 고정 공동 계약을 B1 트리에 사본으로 넣는다
    round.py preflight    --bundle B0 [--stage P1|P2|P6]
    round.py wave         open --bundles B0,B1 [--stage P1|P2|P6] | close [--bundles B4] | abort --why "<사유>" --workers-stopped
                          | status | is-open
    round.py dispatch-check  --bundle B0 --spec-file <spec.md>
    round.py record-dispatch --bundle B0 --spec-file <spec.md> --dispatch ctx_…
    round.py collect      --bundle B0 (--result-file <result.json> | --from-worktree) [--component-ids <대응표.json>]
    round.py handover     --bundle B0 [--merge-ref <base.ref>] [--receipts <impl>/…/review/]  # P1 승인본 커밋 → 통합 브랜치 병합 → push
    round.py rehandover   --bundle B0 [--merge-ref <base.ref>] [--depends B4 …] | --abandon   # P2 도중 통합 브랜치를 다시 받는다
    round.py p2-adopt     --bundle B0 --why "<사유>"   # 거둔 P2·P6 파동이 남긴 커밋을 검사해 다음 파동의 시작점으로 받는다
    round.py p6-gaps      --bundle B0 --gap G1 [--gap G2 …] --source <P5 집계 파일>   # P6 파동이 닫을 확정 GAP 을 고정한다
                          | --bundle B0 --reopen --why "<게이트 빨강 — 잡 번호 등>"     # complete 로 닫은 차례를 다시 연다
    round.py push         --bundle B0                  # 받아들인 P2·P6 결과의 HEAD 를 원격에 올린다
    round.py gate-check   --bundle B0                  # 게이트를 걸어도 되는가(결과·로컬·원격 HEAD 일치) — HEAD 와 단계를 낸다
    round.py gate-run     --bundle B0 [--fast]         # ci.batch 가 없을 때 — gate-check 뒤 ci.remote 또는 gates 를 묶음 트리에서 직렬로
    round.py decide       --decided "<정한 것>" --quote "<사용자 원문>" [--bundle B0] [--supersedes D1]   # tools.decisions 가 없을 때
    round.py paths        [--json]                     # 이 스크립트가 쓰는 프로젝트 경로(dlp paths 에서 읽은 값)
    round.py tool-path    <이름>                        # tools.<이름> 의 절대경로(env.sh 의 dbtool·decide 가 부른다) — 없으면 1
    round.py ledger-read  -- <dlp 읽기 명령 …>          # env.sh 의 dlp 가 부른다 — 회차 명세가 고정한 진행판으로 읽기만
    round.py ledger-write -- <dlp 쓰기 명령 …>         # env.sh 의 dlp 가 부른다 — 파동 묶음의 트랙 쓰기 거부·쓰기 기록
    round.py interrupted-save --bundle B0 [--clean]    # 워커를 잃었을 때 미커밋 작업을 gitignore 자리에 보관·대조(·정리)
    round.py review-head  --file <검토 원문> --component <id> --reviewed <40자 sha>   # 워커가 원문을 저장한 직후 첫 줄 확인(명세 불필요)
    round.py check-p1     --bundle B0
    round.py approve-p1   --bundle B0 --by <사람> --at <YYYY-MM-DD> [--component-ids <대응표.json>]
    round.py check-scope  --bundle B0
    round.py digest       --bundle B0 --file <레포 상대경로>     # sha256 앞 16자(ROI 계약 다이제스트)
    round.py guard        check
    round.py --selftest [--fail-fast]

  exit: 0 정상(is-open 은 «열려 있다») · 10 is-open 의 «닫혀 있다» · 1 검사가 거부했다(무엇이 왜인지 stderr) ·
        2 사용법·명세·git 문제. is-open 의 «닫힘» 을 1 과 나눈 이유: 예외로 죽은 파이썬도 1 을 내서, 1 을 «닫힘» 으로
        읽으면 회차 명세가 깨졌을 때 env.sh 가 진행판 쓰기를 통과시킨다(검증 지적 C6a).
  경로 규칙: 목록의 경로는 레포 상대경로다. «/» 로 끝나면 그 아래 전부(구성요소 경계로 비교), 아니면 그 파일
             하나다. glob(* ? [ ] { })은 받지 않는다. write·required·owns 에는 lib/·
             <core_root>/·<docs> 같은 넓은 뿌리를 통째로 줄 수 없다.
  프로젝트 경로: 진행판·문서·작업 폴더·코드 레이아웃은 develop-looping-process 의 `dlp.py paths` 에 묻는다
             (`.dlp/config.json`). 이 스크립트는 설정을 직접 읽지 않는다. 시험에서는 DEV_BATCH_PATHS 에 그 출력과 같은
             꼴(key=value)의 파일을 줘서 대신한다.

⚠️ 진행판(develop-looping-process-state.json)은 이 스크립트가 쓰지 않는다. 진행판은 오케스트레이터가
   회차 트리에서 dlp.py 로만 쓴다. 이 스크립트가 쓰는 것은 회차 명세·보호 영역 지문(guard.json)·묶음 트리의
   gitignore 입력 사본뿐이다.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

SCHEMA = 1
COMPACT_HINT = "결정은 decide 로 적었는지 확인한 뒤 지금 /compact 를 치면 좋습니다"   # 파동을 닫을 때 한 줄 — 압축 직전에 결정을 안 적었으면 잃는다
DISPATCH_STAGES = ("P1", "P2", "P6")          # 워커가 맡는 단계. P3·P4·P5·P7 은 오케스트레이터·검증자 몫이다
OPEN_STAGES = ("P1", "P2", "P6")               # 이 판(3판)이 여는 단계
IMPL_STAGES = ("P2", "P6")                     # 워커가 자기 브랜치에 커밋하는 단계 — 커서·구간 검사·push·게이트를 같이 쓴다
# 진행판 두 파일(레포 상대경로) — configure() 가 `dlp.py paths` 의 state·status 로 바꾼다. 아래는 설정이 없을 때의 기본값이다.
LEDGER_FILES = (
    ".dlp/develop-looping-process-state.json",
    ".dlp/develop-looping-process-status.md",
)
# 하네스 — 워커와 오케스트레이터가 같은 판의 지시를 읽어야 하는 파일. 경로는 «스킬 모음 뿌리» 기준이다(skills/…·agents/…).
#   스킬 모음 뿌리는 프로젝트가 스킬을 레포 안(.claude/)에 들고 있으면 그 트리의 .claude, 아니면 이 스크립트가 설치된
#   모음(전역 설치)이다 — harness_base() 참고. 레포 안에 들고 있을 때만 통합 브랜치가 하네스 새 판을 들여올 수 있다.
HARNESS_FILES_V1 = (                           # 첫 판의 하네스 — 그 판으로 세운 회차 명세(r.harness)를 계속 읽는다
    "skills/develop-looping-process/scripts/dlp.py",
    "skills/develop-batch/SKILL.md",
    "skills/develop-batch/scripts/round.py",
    "skills/develop-batch/scripts/env.sh",
    "agents/develop-batch-worker.md",
    "skills/feature-plan/SKILL.md",
)
HARNESS_FILES_V2 = HARNESS_FILES_V1 + (         # 둘째 판
    "skills/feature-implement/SKILL.md",          # P2 워커가 따르는 단계 스킬(배치 모드 절)
)
HARNESS_FILES = HARNESS_FILES_V2 + (            # 워커와 오케스트레이터가 같은 판의 지시를 읽어야 하는 파일
    "skills/feature-gap-fix/SKILL.md",            # P6 워커가 따르는 단계 스킬(배치 모드 절)
)
DLP_REL = HARNESS_FILES_V1[0]                   # 진행판 도구 — 회차 트리 판(harness_file(tree, DLP_REL))을 부른다
HARNESS_SETS = (frozenset(HARNESS_FILES), frozenset(HARNESS_FILES_V2), frozenset(HARNESS_FILES_V1))
RESULT_DIR = "docs/designs/dev-batch-results/"  # 묶음 트리 안 gitignore 결과 자리(<private>/dev-batch-results/) — configure() 가 고친다
WAVE_CLOSED_RC = 10                             # wave is-open 의 «닫혀 있다»
P2_STATUS = ("complete", "wip", "blocked")      # P2·P6 결과 상태 — complete 만 게이트로 넘어간다
RECEIPTS_SUBDIR = "review/"                     # 계획 폴더 아래 컴포넌트 검토 영수증 자리(넘김 기본값 — 옛 묶음은 명세의 자리 그대로)
# 검토 원문 파일 이름. 검토자가 Codex 가 아니라 격리
#   에이전트라서 새 원문은 .review.txt 로 쓴다. 그 전 회차의 영수증은 옛 이름(.codex.txt)이라 둘 다 받는다 — 커밋을
#   고쳐 쓸 수 없어서(amend 금지) 옛 이름을 거부하면 그 회차의 complete 를 영영 낼 수 없다.
RESPONSE_SUFFIXES = (".review.txt", ".codex.txt")
# 진행판(dlp) 명령의 종류 — 파동 중 쓰기를 트랙 단위로 허락하려고 나눈다(ledger-write). dlp.py 의 하위 명령은 전부 이 넷과
#   읽기 가운데 하나에 들어야 한다(자기검증이 dlp.py 원문과 대조한다 — 새 명령을 분류하지 않으면 빨개진다).
DLP_READS = ("validate", "route", "selftest", "metrics", "needs-human", "paths", "gates")   # env.sh 가 바로 부른다(render --check 도)
DLP_TRACK_CMDS = ("set-phase", "set-counts", "approve", "add-evidence", "add-cycle", "set-track-status", "mark-track-done",
                  "set-head", "capture-head", "add-unknown", "resolve-unknown", "add-block", "resolve-block",
                  "add-await", "resolve-await", "add-deferred", "add-handoff", "set-lane", "ack-loops",
                  "set-review-min", "set-close-rule", "ack-analysis", "add-triage")   # 명령 바로 뒤가 트랙
DLP_BRANCH_CMDS = ("set-release", "set-sim", "set-needs-human", "clear-needs-human")             # 명령 바로 뒤가 브랜치
DLP_FREE_CMDS = ("render", "add-track", "add-cross-cutting", "close-cross-cutting")              # add-track 은 --branch 로 본다
DLP_WAVE_REFUSED = ("audit",)                  # 회차 트리에 보고서 파일을 쓴다 — 파동 중에는 보호 영역 변경이다
LEDGER_SCOPE = "진행판 기록"                     # 지문에서 파동 묶음의 트랙·브랜치 기록 해시를 담는 칸
_GAP_ID = re.compile(r"^[A-Za-z][A-Za-z0-9._-]{0,30}$")
_REGRESSION_TAG = re.compile(r"@Tags\(\s*\[[^\]]*['\"]regression['\"]")
JSON_ID_KEYS = ("id", "key", "nodeId", "name")  # 객체 배열을 짝지을 식별 키 후보(앞에서부터, 값이 모두 스칼라이고 겹치지 않을 때)
_IN_SELFTEST = False                            # 자기검증은 이 파일을 모형 회차 트리 밖에서 부른다(실행 위치 검사 끔)
DELETED = "deleted"                              # 산출물 지문에서 «지운 파일» 표시
INPUT_DIR = "docs/designs/dev-batch-inputs/"   # 묶음 트리 안 gitignore 입력 자리(<private>/dev-batch-inputs/, 공동 계약 사본) — configure() 가 고친다
MAIN_VOLATILE = ()                              # 메인 레포 지문에서 빼는 정확한 경로 — 회차 명세의 main_volatile(init --main-volatile)이 정한다
BROAD_ROOTS_BASE = frozenset({                 # write·required·owns 에 통째로 줄 수 없는 넓은 뿌리(레이아웃과 상관없는 것)
    "lib/", "test/", "docs/", "assets/", "scripts/", "tool/", ".claude/", "ai_specs/", "ios/", "android/",
    "lib/core/", "lib/app/", "lib/feature/", "lib/design_system/", "lib/gen/",
    "test/feature/", "test/core/", "test/app/", "test/support/", "assets/i18n/",
})
BROAD_ROOTS = set(BROAD_ROOTS_BASE)             # configure() 가 프로젝트의 layout·docs·impl·spec 뿌리를 더한다
TOP_ROOTS = {"lib/", "test/", "docs/", "assets/", "scripts/", "tool/", ".claude/", "ios/", "android/"}
TEST_ROOT = "test/"                             # layout.test_root — P6 회귀 테스트가 사는 곳(configure() 가 고친다)
TEST_KNOBS = ("DEV_BATCH_ANY_RUNNER",)          # 회차 트리 밖 round.py 를 허용(자기검증의 셸 시험 전용)
# 프로젝트 경로 — configure() 가 `dlp.py paths`(또는 DEV_BATCH_PATHS 파일)에서 읽어 채운다. 키는 dlp paths 의 키 그대로다.
CONFIG = {}
PROTECTED_BRANCHES = ("dev", "main", "master", "HEAD")
PROTECTED_PREFIXES = ("release/", "hotfix/")
GUARD_REFS = ("refs/heads/dev", "refs/heads/main")
SPEC_FIELDS = ("워크트리", "묶음", "브랜치", "트랙", "리비전", "단계", "파동")
QUESTION_TAGS = ("EXTERNAL", "POLICY", "RESOLVED")
_SPEC_LINE = re.compile(r"^\s*(워크트리|묶음|브랜치|트랙|리비전|단계|파동|케이스|기기)\s*[:：]\s*(.*?)\s*$")
_SPEC_NOTE = re.compile(r"\s+(?:←|※)")
_PLACEHOLDER = re.compile(r"<[^<>\n]{1,40}>")
_STAGE_TOKEN = re.compile(r"^(P[0-9]+)(?![0-9A-Za-z])")
_SHA = re.compile(r"^[0-9a-f]{40}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_DIGEST16 = re.compile(r"^[0-9a-f]{16}$")
_GLOB = re.compile(r"[*?\[\]{}]")
_ROUND_ID = re.compile(r"^[a-z0-9][a-z0-9-]{2,60}$")
_BUNDLE_ID = re.compile(r"^B[0-9A-Za-z_-]{1,20}$")
_WAVE_ID = re.compile(r"^W[1-9][0-9]{0,3}$")
_BASE_REF = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._/-]+$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SKILL_DIR = os.path.dirname(os.path.dirname(os.path.realpath(os.path.abspath(__file__))))   # <모음>/skills/develop-batch
COLLECTION_ROOT = os.path.dirname(os.path.dirname(SKILL_DIR))   # skills/ 와 agents/ 의 부모(.claude 나 스킬 모음 레포)
VENDORED_MARK = os.path.join(".claude", "skills", "develop-batch", "SKILL.md")   # 프로젝트가 스킬을 레포 안에 들고 있다는 표시


class Refused(Exception):
    """검사가 거부했다(exit 1)."""


class Broken(Exception):
    """사용법·명세 파일·git 문제(exit 2)."""


def eprint(*a):
    print(*a, file=sys.stderr)


def now_iso():
    return _dt.datetime.now(_dt.timezone.utc).astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------- 순수 판정 — 경로
def path_problem(p):
    """레포 상대경로 규칙을 어기면 사유, 아니면 None."""
    if not isinstance(p, str) or not p:
        return "빈 경로"
    if p != p.strip():
        return "앞뒤 공백"
    if p.startswith("/"):
        return "절대경로다 — 레포 상대경로여야 한다"
    if "\\" in p:
        return "역슬래시가 있다"
    if _GLOB.search(p):
        return "glob 문자가 있다 — 실제 경로만 받는다"
    if any(x in ("", ".", "..") for x in p.rstrip("/").split("/")):
        return "빈 조각이나 ./.. 가 있다"
    return None


def broad_problem(p, kind):
    """넓은 뿌리를 통째로 주면 사유. shared·scratch 는 등록부·작업물이라 맨 위 뿌리만 막는다."""
    if not p.endswith("/"):
        return None
    if kind == "shared":
        return "레포 맨 위 뿌리를 통째로 줄 수 없다" if p in TOP_ROOTS else None
    return "넓은 뿌리를 통째로 줄 수 없다 — 그 묶음이 실제로 쓸 하위 경로를 적는다" if p in BROAD_ROOTS else None


def covers(rule, path):
    """규칙 하나가 실제 파일 경로 하나를 덮나. 규칙이 «/» 로 끝나면 디렉토리 접두다(구성요소 경계)."""
    return path.startswith(rule) if rule.endswith("/") else path == rule


def overlaps(a, b):
    """두 규칙이 덮는 파일이 하나라도 겹치나."""
    ad, bd = a.endswith("/"), b.endswith("/")
    if ad and bd:
        return a.startswith(b) or b.startswith(a)
    if ad:
        return b.startswith(a)
    if bd:
        return a.startswith(b)
    return a == b


def within(rule, rules):
    """규칙 하나(파일이나 디렉토리)가 다른 규칙들 안에 통째로 들어가나."""
    if rule.endswith("/"):
        return any(r == rule or (r.endswith("/") and rule.startswith(r)) for r in rules)
    return any(covers(r, rule) for r in rules)


def outside(paths, rules):
    """규칙 어느 것에도 덮이지 않는 경로(입력 순서, 중복 없이)."""
    return [p for p in dict.fromkeys(paths) if not any(covers(r, p) for r in rules)]


def touches_ledger(paths):
    return [p for p in dict.fromkeys(paths) if p in LEDGER_FILES]


# ---------------------------------------------------------------- 순수 판정 — 명세
def _protected_branch(b):
    return b in PROTECTED_BRANCHES or any(b.startswith(x) for x in PROTECTED_PREFIXES)


def _cycle(edges):
    """{id: [선행 id]} 에서 순환 하나를 찾으면 그 경로, 없으면 None."""
    state, stack = {}, []

    def visit(n):
        state[n] = 1
        stack.append(n)
        for m in edges.get(n, []):
            if state.get(m) == 1:
                return stack[stack.index(m):] + [m]
            if state.get(m) is None and m in edges:
                r = visit(m)
                if r:
                    return r
        stack.pop()
        state[n] = 2
        return None

    for n in edges:
        if state.get(n) is None:
            r = visit(n)
            if r:
                return r
    return None


def _lst(b, k):
    v = b.get(k)
    return v if isinstance(v, list) else []


def _p1(b, k):
    p1 = b.get("p1") if isinstance(b.get("p1"), dict) else {}
    v = p1.get(k)
    return v if isinstance(v, list) else []


def _nonempty(v):
    return isinstance(v, str) and v.strip() != ""


def validate(r):
    """회차 명세의 문제 목록(비면 정상). 파일 시스템을 보지 않는다."""
    P = []
    if not isinstance(r, dict):
        return ["명세가 JSON 객체가 아니다"]
    if r.get("schema") != SCHEMA:
        P.append(f"schema 가 {SCHEMA} 이 아니다: {r.get('schema')!r}")
    if not _ROUND_ID.match(str(r.get("id") or "")):
        P.append(f"회차 id 가 소문자·숫자·- 3~61자가 아니다: {r.get('id')!r}")
    if not _nonempty(r.get("session")):
        P.append("session 이 비었다 — 워크트리 소유 기록(DEV_BATCH_SESSION)에 이 회차 이름을 남긴다")
    base = r.get("base") if isinstance(r.get("base"), dict) else {}
    if not _BASE_REF.match(str(base.get("ref") or "")):
        P.append(f"base.ref 는 <원격>/<브랜치> 다: {base.get('ref')!r}")
    if not _SHA.match(str(base.get("sha") or "")):
        P.append(f"base.sha 는 40자 sha 다: {base.get('sha')!r}")
    h = r.get("harness")
    if not isinstance(h, dict) or frozenset(h) not in HARNESS_SETS:
        P.append("harness 는 하네스 파일 전부(HARNESS_FILES, 앞 판 회차면 HARNESS_FILES_V2·V1)의 해시여야 한다 — 빠지거나 더해진 칸이 있다")
    elif not all(_SHA256.match(str(v or "")) for v in h.values()):
        P.append("harness 의 값은 전부 sha256 이다 — 회차 트리에 없는 하네스 파일이 있다")
    orch = r.get("orchestrator") if isinstance(r.get("orchestrator"), dict) else {}
    tree, main = orch.get("tree"), orch.get("main_repo")
    for k, v in (("tree", tree), ("main_repo", main)):
        if not (isinstance(v, str) and os.path.isabs(v)):
            P.append(f"orchestrator.{k} 는 절대경로다: {v!r}")
    if isinstance(tree, str) and isinstance(main, str) and os.path.normpath(tree) == os.path.normpath(main):
        P.append("회차 트리가 메인 레포다 — 진행판을 dev 에 직접 쓰게 된다. 회차 트리는 따로 세운다")
    br = orch.get("branch")
    if not _nonempty(br) or _protected_branch(str(br)):
        P.append(f"orchestrator.branch(진행판 PR 브랜치)가 비었거나 보호 브랜치다: {br!r}")
    for k, rel in (("dlp_state", LEDGER_FILES[0]), ("dlp_status", LEDGER_FILES[1])):
        v = orch.get(k)
        if isinstance(tree, str) and v != os.path.join(tree, rel):
            P.append(f"orchestrator.{k} 는 회차 트리의 {rel} 이어야 한다: {v!r}")
    mv = r.get("main_volatile", [])
    if not isinstance(mv, list) or any(not isinstance(x, str) or path_problem(x) or x.endswith("/") for x in mv):
        P.append(f"main_volatile 은 메인 레포 상대 파일 경로 목록이다: {mv!r}")
    run = r.get("orca_run")
    if run is not None and not re.match(r"^run_[A-Za-z0-9]+$", str(run)):
        P.append(f"orca_run 은 run_… 이다: {run!r}")

    waves = r.get("waves")
    wave_ids = {}
    if not isinstance(waves, list):
        P.append("waves(지난 파동)가 목록이 아니다")
        waves = []
    for i, w in enumerate(waves):
        if not isinstance(w, dict) or not _WAVE_ID.match(str(w.get("id") or "")) or w.get("result") not in ("accepted", "aborted"):
            P.append(f"waves[{i}] 는 id(W<n>)와 result(accepted·aborted)가 있어야 한다")
            continue
        if w["id"] in wave_ids:
            P.append(f"파동 id {w['id']} 가 두 번 나온다")
        wave_ids[w["id"]] = w["result"]

    bundles = r.get("bundles")
    if not isinstance(bundles, list):
        P.append("bundles 가 목록이 아니다")
        bundles = []
    ids, seen = {}, {"branch": {}, "worktree": {}, "track": {}, "merge_order": {}}
    for i, b in enumerate(bundles):
        where = f"bundles[{i}]"
        if not isinstance(b, dict):
            P.append(f"{where} 가 객체가 아니다")
            continue
        bid = b.get("id")
        if not _BUNDLE_ID.match(str(bid or "")):
            P.append(f"{where}.id 는 B 로 시작한다: {bid!r}")
            continue
        if bid in ids:
            P.append(f"묶음 id {bid} 가 두 번 나온다")
            continue
        ids[bid] = b
        where = bid
        for k in ("feature", "title", "track", "rev"):
            if not _nonempty(b.get(k)):
                P.append(f"{where}.{k} 가 비었다")
        if b.get("track_mode") not in ("new", "existing"):
            P.append(f"{where}.track_mode 는 new·existing 중 하나다(기존 트랙에 리비전을 더하는 dlp 명령은 아직 없다): "
                     f"{b.get('track_mode')!r}")
        pt = b.get("parent_track")
        if pt is not None and not _nonempty(pt):
            P.append(f"{where}.parent_track 은 트랙 id 나 null 이다")
        if not isinstance(b.get("carries"), list) or not all(_nonempty(x) for x in _lst(b, "carries")):
            P.append(f"{where}.carries 는 트랙 id 목록이다(이 묶음이 요구를 이어받는 원래 트랙)")
        brn = b.get("branch")
        if not _nonempty(brn) or _protected_branch(brn):
            P.append(f"{where}.branch 가 비었거나 보호 브랜치다: {brn!r}")
        wt = b.get("worktree")
        if not (isinstance(wt, str) and os.path.isabs(wt)):
            P.append(f"{where}.worktree 는 절대경로다: {wt!r}")
        else:
            n = os.path.normpath(wt)
            for k, v in (("회차 트리", tree), ("메인 레포", main)):
                if isinstance(v, str) and n == os.path.normpath(v):
                    P.append(f"{where}.worktree 가 {k}다 — 워커는 자기 워크트리에서만 일한다")
            if isinstance(main, str) and os.path.dirname(n) != os.path.dirname(os.path.normpath(main)):
                P.append(f"{where}.worktree 가 메인 레포의 형제 경로가 아니다: {wt} "
                         "(레포 안 중첩 워크트리는 메인의 custom_lint 를 죽인다)")
        for k, v in (("branch", brn), ("worktree", os.path.normpath(wt) if isinstance(wt, str) else None),
                     ("track", b.get("track")), ("merge_order", b.get("merge_order"))):
            if v is None or isinstance(v, (dict, list)):
                continue
            if successor_of(b) and k in ("branch", "worktree", "merge_order"):
                continue        # 넘겨진 묶음의 것은 이어 간 묶음이 물려받는다 — 둘이 같은지는 아래 쌍 검사가 본다
            if v in seen[k]:
                P.append(f"{k} {v} 를 {seen[k][v]} 와 {where} 가 같이 쓴다 — 묶음마다 하나")
            else:
                seen[k][v] = where
        if not _SHA.match(str(b.get("base_sha") or "")):
            P.append(f"{where}.base_sha 는 40자 sha 다: {b.get('base_sha')!r}")
        mo = b.get("merge_order")
        if not (isinstance(mo, int) and not isinstance(mo, bool) and mo >= 1):
            P.append(f"{where}.merge_order 는 1 이상의 정수다: {mo!r}")
        if not isinstance(b.get("p1"), dict):
            P.append(f"{where}.p1 이 객체가 아니다(write·required·scratch)")
        else:
            for k in ("write", "required", "scratch"):
                if not isinstance(b["p1"].get(k), list):
                    P.append(f"{where}.p1.{k} 가 목록이 아니다")
        if not _p1(b, "write"):
            P.append(f"{where}.p1.write 가 비었다 — 계획 단계에서 무엇을 써도 되는지 모르면 check-p1 이 판정하지 못한다")
        if not _p1(b, "required"):
            P.append(f"{where}.p1.required 가 비었다 — 아무것도 안 낸 계획 단계를 통과시키게 된다")
        for k in ("owns", "shared", "plan_depends", "impl_depends", "dispatches"):
            if not isinstance(b.get(k), list):
                P.append(f"{where}.{k} 가 목록이 아니다")
        lists = [("p1.write", _p1(b, "write"), "write"), ("p1.required", _p1(b, "required"), "write"),
                 ("p1.scratch", _p1(b, "scratch"), "shared"), ("owns", _lst(b, "owns"), "write"),
                 ("shared", _lst(b, "shared"), "shared")]
        for name, items, kind in lists:
            for p in items:
                why = path_problem(p) or broad_problem(p, kind)
                if why:
                    P.append(f"{where}.{name} 의 {p!r}: {why}")
                elif any(overlaps(p, lf) for lf in LEDGER_FILES):
                    P.append(f"{where}.{name} 가 진행판 파일을 덮는다({p}) — 진행판은 오케스트레이터만 쓴다")
                elif name != "p1.scratch" and overlaps(p, INPUT_DIR):
                    P.append(f"{where}.{name} 가 입력 사본 자리({INPUT_DIR})를 덮는다 — 그 자리는 deliver 만 쓴다")
        for p in _p1(b, "required"):
            if isinstance(p, str) and not within(p, _p1(b, "write")):
                P.append(f"{where}.p1.required 의 {p} 가 p1.write 밖이다 — 낼 수 없는 산출물을 요구한다")
        for j, d in enumerate(_lst(b, "dispatches")):
            dw = f"{where}.dispatches[{j}]"
            if not isinstance(d, dict):
                P.append(f"{dw} 가 객체가 아니다")
                continue
            if not re.match(r"^ctx_[A-Za-z0-9]+$", str(d.get("id") or "")):
                P.append(f"{dw}.id 는 ctx_… 이다")
            if not _WAVE_ID.match(str(d.get("wave") or "")):
                P.append(f"{dw}.wave 는 파동 id(W<n>)다")
            if d.get("stage") not in DISPATCH_STAGES:
                P.append(f"{dw}.stage 는 {'/'.join(DISPATCH_STAGES)} 중 하나다")
            if not _SHA.match(str(d.get("start_sha") or "")):
                P.append(f"{dw}.start_sha 는 40자 sha 다")
            ins = d.get("inputs")
            if not isinstance(ins, dict) or not all(isinstance(v, dict) and _DIGEST16.match(str(v.get("digest") or ""))
                                                    and str(v.get("at") or "").startswith(INPUT_DIR) for v in ins.values()):
                P.append(f"{dw}.inputs 는 공동 계약 경로 → {{digest, at}} 이다")
            rd = d.get("result_digest")
            if rd is not None and not _SHA256.match(str(rd)):
                P.append(f"{dw}.result_digest 는 sha256 이다")
            if d.get("result_file") and rd is None:
                P.append(f"{dw} 에 결과 파일은 있는데 result_digest 가 없다 — 받은 뒤 바뀌었는지 볼 수 없다")
            cd = d.get("closed_digests")
            if cd is not None and not (isinstance(cd, dict) and all(isinstance(k, str) and _digest_value_ok(v) for k, v in cd.items())):
                P.append(f"{dw}.closed_digests 는 산출물 경로 → sha256(지운 파일은 {DELETED!r})이다")
            if d.get("accepted") is not None and d.get("accepted") is not True:
                P.append(f"{dw}.accepted 는 true 나 없음이다(받아들인 결과 표시)")
            if d.get("accepted") and d.get("aborted"):
                P.append(f"{dw} 가 받아들인 결과이면서 거둔 결과다")
            if d.get("closed_head") is not None and not _SHA.match(str(d["closed_head"])):
                P.append(f"{dw}.closed_head 는 40자 sha 다")
            cm = d.get("component_ids")
            if cm is not None and not (isinstance(cm, dict) and cm and all(_nonempty(k) for k in cm)
                                       and _components_ok(list(cm.values()))):
                P.append(f"{dw}.component_ids 는 {{결과의 컴포넌트 이름: 새 id}} 이고 새 id 는 겹치지 않는 컴포넌트 이름이다")
        ap = b.get("p1_approval")
        if ap is not None:
            if not (isinstance(ap, dict) and all(_nonempty(ap.get(k)) for k in ("by", "at", "wave", "dispatch"))
                    and _SHA256.match(str(ap.get("result_digest") or ""))
                    and isinstance(ap.get("digests"), dict) and ap.get("digests")
                    and all(_digest_value_ok(v) for v in ap["digests"].values())):
                P.append(f"{where}.p1_approval 은 by·at·wave·dispatch·result_digest·digests(산출물 → sha256)가 있어야 한다")
            elif not _approval_accepted(r, b, ap, wave_ids):
                P.append(f"{where}.p1_approval 이 받아들인(accepted) 결과가 아닌 {ap['wave']} 에 묶여 있다")
            elif ap.get("components") is not None and not _components_ok(ap["components"]):
                P.append(f"{where}.p1_approval.components 는 겹치지 않는 컴포넌트 이름 목록이다")
        bh = b.get("harness")
        if bh is not None and not _harness_ok(bh):
            P.append(f"{where}.harness 는 하네스 파일 전부의 sha256 이다(묶음별 하네스 판)")
        p2 = b.get("p2")
        if p2 is not None:
            if not isinstance(p2, dict) or not _SHA.match(str(p2.get("merge_sha") or "")):
                P.append(f"{where}.p2 는 merge_sha(40자 sha)를 가진 객체다")
            else:
                for k in ("approved_commit", "start_sha", "cursor", "pushed_head"):
                    v = p2.get(k)
                    if v is not None and not _SHA.match(str(v)):
                        P.append(f"{where}.p2.{k} 는 40자 sha 다")
                rd = p2.get("receipts")
                if p2.get("start_sha") and not (isinstance(rd, str) and rd.endswith("/") and not path_problem(rd)):
                    P.append(f"{where}.p2.receipts 는 «/» 로 끝나는 레포 상대 폴더다")
                if p2.get("start_sha") and not b.get("harness"):
                    P.append(f"{where} 는 P2 로 넘겼는데 묶음별 하네스 판(harness)이 없다")
                rhs = p2.get("rehandovers")
                if rhs is not None and not (isinstance(rhs, list) and all(
                        isinstance(x, dict) and all(_SHA.match(str(x.get(k) or "")) for k in ("from", "merge_sha", "merge_commit"))
                        for x in rhs)):
                    P.append(f"{where}.p2.rehandovers 는 {{from, merge_sha, merge_commit}}(40자 sha) 목록이다")
                pend = p2.get("rehandover_pending")
                if pend is not None and not (isinstance(pend, dict)
                                             and all(_SHA.match(str(pend.get(k) or "")) for k in ("from", "merge_sha"))):
                    P.append(f"{where}.p2.rehandover_pending 은 {{from, merge_sha}}(40자 sha)다")
        for j, rd6 in enumerate(_lst(b, "p6_rounds")):
            if not (isinstance(rd6, dict) and _SHA.match(str(rd6.get("from") or ""))
                    and isinstance(rd6.get("gaps"), list) and rd6["gaps"]
                    and all(isinstance(x, str) and _GAP_ID.match(x) for x in rd6["gaps"])
                    and len(set(rd6["gaps"])) == len(rd6["gaps"])
                    and (rd6.get("closed") is None or _SHA.match(str(rd6["closed"])))):
                P.append(f"{where}.p6_rounds[{j}] 는 from(40자 sha)·gaps(겹치지 않는 GAP id)·closed(sha 나 null)가 있어야 한다")
        if b.get("p6_rounds") is not None and not isinstance(b.get("p6_rounds"), list):
            P.append(f"{where}.p6_rounds 가 목록이 아니다")
        mg = b.get("merged")
        if mg is not None and not (isinstance(mg, dict) and isinstance(mg.get("pr"), int)
                                   and _SHA.match(str(mg.get("merge_commit") or ""))):
            P.append(f"{where}.merged 는 {{pr, merge_commit}} 이다")
        sp = b.get("superseded")
        if sp is not None and not (isinstance(sp, dict) and _BUNDLE_ID.match(str(sp.get("by") or ""))
                                   and _nonempty(sp.get("at")) and _SHA.match(str(sp.get("head") or ""))):
            P.append(f"{where}.superseded 는 {{by(이어 간 묶음), at, head(넘긴 HEAD — 40자 sha)}} 이다")
        if sp is not None and mg is not None:
            P.append(f"{where} 가 머지됐으면서 다른 묶음으로 넘겨졌다 — 둘 중 하나다")
        ct = b.get("continues")
        if ct is not None and not _BUNDLE_ID.match(str(ct)):
            P.append(f"{where}.continues 는 이어 받은 앞 묶음 id 다: {ct!r}")

    blist = list(ids.values())
    for b in blist:
        # 이어 가기 쌍 — 앞 묶음의 superseded.by 와 뒤 묶음의 continues 가 서로를 가리키고, 브랜치·워크트리가 같다
        by = successor_of(b)
        if isinstance(by, str) and _BUNDLE_ID.match(by):
            nb = ids.get(by)
            if nb is None:
                P.append(f"{b['id']}.superseded.by 의 {by} 는 없는 묶음이다")
            elif nb.get("continues") != b["id"]:
                P.append(f"{b['id']} 를 {by} 가 이어 갔다고 적혔는데 {by}.continues 가 {b['id']} 가 아니다")
            elif nb.get("branch") != b.get("branch") or not (
                    isinstance(nb.get("worktree"), str) and isinstance(b.get("worktree"), str)
                    and os.path.normpath(nb["worktree"]) == os.path.normpath(b["worktree"])):
                P.append(f"{b['id']} 와 이어 간 {by} 의 브랜치·워크트리가 다르다 — 이어 가기는 같은 브랜치에서만 한다")
            elif nb.get("base_sha") != (b.get("superseded") or {}).get("head"):
                P.append(f"{by} 의 기준 커밋이 {b['id']} 가 넘긴 HEAD 가 아니다 — 이어 가기의 출발점은 넘긴 그 HEAD 다")
        ct = b.get("continues")
        if isinstance(ct, str) and _BUNDLE_ID.match(ct):
            pb = ids.get(ct)
            if pb is None:
                P.append(f"{b['id']}.continues 의 {ct} 는 없는 묶음이다")
            elif successor_of(pb) != b["id"]:
                P.append(f"{b['id']} 가 {ct} 를 이어 받았다고 적혔는데 {ct}.superseded.by 가 {b['id']} 가 아니다")
    for i, a in enumerate(blist):
        for b in blist[i + 1:]:
            # 머지된 묶음의 쓰기 경로는 겹침 검사에서 뺀다 — 그 파일은 이미 dev 에 있고, 머지된 묶음은 다시 띄우지 않는다
            #   (preflight 가 거부한다). 빼지 않으면 뒤 묶음이 그 폴더의 파일을 shared 로 돌려 적어야 한다.
            #   넘겨진 묶음도 같다 — 그 경로는 이어 간 묶음이 물려받고, 넘겨진 묶음은 다시 띄우지 않는다.
            if a.get("merged") or b.get("merged") or successor_of(a) or successor_of(b):
                continue
            for ka, la in (("p1.write", _p1(a, "write")), ("owns", _lst(a, "owns"))):
                for kb, lb in (("p1.write", _p1(b, "write")), ("owns", _lst(b, "owns"))):
                    for pa in la:
                        for pb in lb:
                            if isinstance(pa, str) and isinstance(pb, str) and overlaps(pa, pb):
                                P.append(f"{a['id']}.{ka} {pa} 와 {b['id']}.{kb} {pb} 가 겹친다 — "
                                         "같은 파일을 두 워커가 쓰게 된다(함께 쓰는 등록부면 shared 로)")
    for k in ("plan_depends", "impl_depends"):
        edges = {}
        for b in blist:
            deps = _lst(b, k)
            for x in deps:
                if x == b["id"]:
                    P.append(f"{b['id']}.{k} 에 자기 자신이 있다")
                elif x not in ids:
                    P.append(f"{b['id']}.{k} 의 {x!r} 는 없는 묶음이다")
                elif successor_of(ids[x]) and not successor_of(b):
                    # 넘겨진 묶음은 머지되지 않는다 — 그 묶음을 기다리는 의존은 영영 풀리지 않는다
                    P.append(f"{b['id']}.{k} 의 {x} 는 {successor_of(ids[x])} 로 넘긴 묶음이다 — 의존을 이어 간 묶음으로 옮긴다")
            edges[b["id"]] = [x for x in deps if x in ids and x != b["id"]]
        c = _cycle(edges)
        if c:
            P.append(f"{k} 에 순환이 있다: {' → '.join(c)}")

    contracts = r.get("contracts")
    if not isinstance(contracts, list):
        P.append("contracts 가 목록이 아니다")
        contracts = []
    cpaths = set()
    for i, c in enumerate(contracts):
        cw = f"contracts[{i}]"
        if not isinstance(c, dict):
            P.append(f"{cw} 가 객체가 아니다")
            continue
        p, owner = c.get("path"), c.get("owner")
        why = path_problem(p) if isinstance(p, str) else "경로가 없다"
        if why or (isinstance(p, str) and p.endswith("/")):
            P.append(f"{cw}.path {p!r}: {why or '공동 계약은 파일 하나다'}")
            continue
        if p in cpaths:
            P.append(f"공동 계약 {p} 가 두 번 나온다")
        cpaths.add(p)
        if owner not in ids:
            P.append(f"{cw}.owner {owner!r} 는 없는 묶음이다")
        elif successor_of(ids[owner]):
            P.append(f"{cw}.owner {owner} 는 {successor_of(ids[owner])} 로 넘긴 묶음이다 — 계약 소유를 이어 간 묶음으로 옮긴다")
        elif not any(covers(w, p) for w in _p1(ids[owner], "write")):
            P.append(f"{cw} 의 {p} 가 소유 묶음 {owner} 의 p1.write 밖이다 — 소유자가 쓸 수 없는 계약이다")
        d = c.get("digest")
        if d is not None and not _DIGEST16.match(str(d)):
            P.append(f"{cw}.digest 는 16자 다이제스트나 null 이다")

    wave = r.get("wave")
    if wave is not None:
        if not isinstance(wave, dict):
            P.append("wave 가 객체도 null 도 아니다")
        else:
            wb = wave.get("bundles")
            if not (isinstance(wb, list) and wb and len(set(wb)) == len(wb) and all(x in ids for x in wb)):
                P.append(f"wave.bundles 는 겹치지 않는 묶음 id 목록이다: {wb!r}")
            if wave.get("stage") not in DISPATCH_STAGES:
                P.append(f"wave.stage 는 {'/'.join(DISPATCH_STAGES)} 중 하나다: {wave.get('stage')!r}")
            if not _WAVE_ID.match(str(wave.get("id") or "")) or wave.get("id") in wave_ids:
                P.append(f"wave.id 는 아직 안 쓴 파동 id(W<n>)다: {wave.get('id')!r}")
            cl = wave.get("closed")
            if cl is not None and not (isinstance(cl, list) and all(
                    isinstance(x, dict) and isinstance(x.get("bundles"), list) and x["bundles"]
                    and all(y in ids and y not in (wb or []) for y in x["bundles"]) for x in cl)):
                P.append("wave.closed 는 먼저 닫은 묶음 목록({bundles, at})이고, 그 묶음은 남은 묶음(wave.bundles)에 없다")
    for i, ap in enumerate(r.get("approvals") or []):
        if not isinstance(ap, dict) or not all(_nonempty(ap.get(k)) for k in ("what", "by", "at", "quote")):
            P.append(f"approvals[{i}] 는 what·by·at·quote 가 다 있어야 한다")
        elif not _DATE.match(ap["at"]):
            P.append(f"approvals[{i}].at 은 YYYY-MM-DD 다: {ap['at']!r}")
    return P


def _harness_ok(h):
    return (isinstance(h, dict) and frozenset(h) in HARNESS_SETS
            and all(_SHA256.match(str(v or "")) for v in h.values()))


def _components_ok(c):
    return (isinstance(c, list) and all(isinstance(x, str) and re.match(r"^[a-z0-9][a-z0-9._-]{0,60}$", x) for x in c)
            and len(set(c)) == len(c))


def wave_dispatch(b, wave_id):
    """그 파동에서 이 묶음에 띄운 디스패치(없으면 None)."""
    for d in _lst(b, "dispatches"):
        if isinstance(d, dict) and d.get("wave") == wave_id:
            return d
    return None


def dispatch_accepted(r, d):
    """이 디스패치의 결과를 받아들였나. 파동을 일부만 닫으면 그 파동이 아직 열려 있거나(남은 묶음), 나중에 거둬져도
    먼저 닫은 묶음의 결과는 받아들인 것이다 — 그래서 디스패치마다 표시(accepted)를 두고 그것을 먼저 본다. 표시가 없는
    옛 기록(이 판 전에 닫은 파동)은 파동의 결과(waves[].result)로 본다."""
    if not isinstance(d, dict) or d.get("aborted"):
        return False
    if d.get("accepted") is True:
        return True
    return any(isinstance(w, dict) and w.get("id") == d.get("wave") and w.get("result") == "accepted"
               for w in r.get("waves") or [])


def _approval_accepted(r, b, ap, wave_ids):
    """계획 승인이 받아들인 결과에 묶였나 — 그 디스패치 기록이 있으면 디스패치로, 없으면(손으로 만든 명세) 파동으로 본다."""
    d = next((x for x in _lst(b, "dispatches") if isinstance(x, dict) and x.get("id") == ap.get("dispatch")
              and x.get("wave") == ap.get("wave")), None)
    return dispatch_accepted(r, d) if d else wave_ids.get(ap.get("wave")) == "accepted"


def accepted_p1_dispatch(r, b):
    """받아들인(accepted) 가장 최근 P1 디스패치 — 승인을 연결할 수 있는 유일한 결과."""
    ds = [d for d in _lst(b, "dispatches") if d.get("stage") == "P1" and dispatch_accepted(r, d)]
    return ds[-1] if ds else None


def ready_bundles(r):
    """P1 을 지금 띄워도 되는 묶음 — 아직 계획 승인이 없고, 열린 파동에 없고, plan_depends 가 다 승인됐다."""
    by = {b["id"]: b for b in r.get("bundles") or []}
    in_wave = set((r.get("wave") or {}).get("bundles") or [])
    return [b["id"] for b in r.get("bundles") or []
            if not b.get("p1_approval") and b["id"] not in in_wave and not successor_of(b)
            and all(d in by and by[d].get("p1_approval") for d in _lst(b, "plan_depends"))]


def dep_contracts(r, b):
    """이 묶음이 읽는 공동 계약 — 계획 의존 묶음이 소유한 것."""
    deps = set(_lst(b, "plan_depends"))
    return [c for c in r.get("contracts") or [] if c.get("owner") in deps]


def spec_fields(text):
    fields = {}
    for line in (text or "").splitlines():
        m = _SPEC_LINE.match(line)
        if m and m.group(1) not in fields:
            fields[m.group(1)] = _SPEC_NOTE.split(m.group(2), 1)[0].strip()
    return fields


def spec_problems(text, bundle, stage, wave_id):
    """워커 spec — 머리 일곱 줄이 회차 명세·열린 파동과 맞고, 본문 어디에도 자리표시자가 남지 않았는가.
    파동 줄은 워커가 결과 JSON 의 wave 로 되돌려 준다. 회수할 때 그 값으로 «이 파동의 결과인가» 를 본다."""
    P = []
    fields = spec_fields(text)
    for k in SPEC_FIELDS:
        if not fields.get(k):
            P.append(f"spec 에 «{k} : …» 줄이 없다")
    left = sorted(set(_PLACEHOLDER.findall(text or "")))
    if left:
        P.append(f"spec 에 채우지 않은 자리표시자가 남았다: {', '.join(left[:5])}")
    if fields.get("워크트리") and os.path.normpath(fields["워크트리"]) != os.path.normpath(bundle["worktree"]):
        P.append(f"spec 의 워크트리({fields['워크트리']})가 명세({bundle['worktree']})와 다르다")
    want = {"묶음": bundle["id"], "브랜치": bundle["branch"], "트랙": bundle["track"], "리비전": bundle["rev"]}
    for k, v in want.items():
        if fields.get(k) and fields[k] != v:
            P.append(f"spec 의 {k}({fields[k]})가 명세({v})와 다르다")
    m = _STAGE_TOKEN.match(fields.get("단계") or "")
    if fields.get("단계") and (not m or m.group(1) != stage):
        P.append(f"spec 의 단계({fields['단계']})가 열린 파동의 단계({stage})가 아니다")
    if fields.get("파동") and fields["파동"] != wave_id:
        P.append(f"spec 의 파동({fields['파동']})이 열린 파동({wave_id})이 아니다")
    return P


def p2_result_problems(res):
    """P2 결과의 모양(신원 칸은 result_problems 가 본다) — 공통 칸과 컴포넌트 영수증 목록."""
    P = impl_result_problems(res)
    comps = res.get("components")
    if not isinstance(comps, list) or not all(isinstance(c, dict) and _components_ok([c.get("id")])
                                               and isinstance(c.get("commits"), list)
                                               and all(_SHA.match(str(x)) for x in c["commits"])
                                               and isinstance(c.get("receipt"), str) for c in comps):
        P.append("결과의 components 는 {id, commits[sha], receipt(경로)} 목록이다")
    elif len({c["id"] for c in comps}) != len(comps):
        P.append("결과의 components 에 같은 id 가 두 번 나온다")
    return P


def p6_result_problems(res):
    """P6 결과의 모양 — 공통 칸과 확정 GAP 마다의 수정(fixes: {id, commits[sha], tests[test/…_test.dart(:줄)]})."""
    P = impl_result_problems(res)
    fixes = res.get("fixes")
    if not isinstance(fixes, list) or not all(
            isinstance(f, dict) and isinstance(f.get("id"), str) and _GAP_ID.match(f["id"])
            and isinstance(f.get("commits"), list) and all(_SHA.match(str(x)) for x in f["commits"])
            and isinstance(f.get("tests"), list) and all(_nonempty(t) for t in f["tests"]) for f in fixes):
        P.append("결과의 fixes 는 {id(GAP id), commits[40자 sha], tests[회귀 테스트 경로]} 목록이다")
    elif len({f["id"] for f in fixes}) != len(fixes):
        P.append("결과의 fixes 에 같은 GAP id 가 두 번 나온다")
    elif res.get("status") == "complete" and not fixes:
        P.append("complete 인데 고친 GAP(fixes)이 없다")
    return P


def impl_result_problems(res):
    """P2·P6 결과의 공통 칸 — status·head·commits·tests·red·questions."""
    P = []
    if res.get("status") not in P2_STATUS:
        P.append(f"결과의 status 는 {'·'.join(P2_STATUS)} 중 하나다")
    if not _SHA.match(str(res.get("head") or "")):
        P.append("결과의 head 는 40자 sha 다")
    cm = res.get("commits")
    if not isinstance(cm, list) or not all(_SHA.match(str(x)) for x in cm):
        P.append("결과의 commits 는 40자 sha 목록이다(파동 시작점 뒤 커밋 전부, 오래된 것부터)")
    tests = res.get("tests")
    if not isinstance(tests, list) or not all(isinstance(t, dict) and _nonempty(t.get("cmd")) and _nonempty(t.get("result"))
                                              for t in tests):
        P.append("결과의 tests 는 {cmd, result} 목록이다(돌린 테스트 명령과 결과)")
    red = res.get("red")
    if not isinstance(red, list) or not all(isinstance(x, dict) and _nonempty(x.get("test")) and _nonempty(x.get("cmd"))
                                            and _nonempty(x.get("observed")) for x in red):
        P.append("결과의 red 는 {test, cmd, observed} 목록이다(구현 전에 빨간 것을 본 증거)")
    elif res.get("status") == "complete" and not red:
        P.append("complete 인데 RED 증거(red)가 없다 — 테스트를 먼저 쓰는 순서를 건너뛴 흔적이다")
    if res.get("status") == "complete" and not tests:
        P.append("complete 인데 돌린 테스트(tests)가 없다")
    if res.get("status") == "blocked" and not res.get("questions"):
        P.append("blocked 인데 질문(questions)이 없다 — 무엇에 막혔는지 적는다")
    qs = res.get("questions")
    if res.get("status") == "complete" and isinstance(qs, list):
        open_q = [str(q.get("id")) for q in qs if isinstance(q, dict)
                  and (q.get("tag") == "POLICY" or (q.get("tag") == "EXTERNAL" and q.get("blocking") is not False))]
        if open_q:
            P.append(f"complete 인데 사람 답이 필요한 질문이 있다({', '.join(open_q[:5])}) — POLICY 나 막는 EXTERNAL 이 "
                     "남았으면 blocked 로 낸다(막지 않는 EXTERNAL 은 \"blocking\": false 로 적는다)")
    if not isinstance(res.get("scope_corrections", {}), dict):
        P.append("결과의 scope_corrections 는 객체다")
    return P


def result_problems(res, b, stage, wave_id, component_ids=None):
    """워커 결과 JSON 이 계약(워커 정의 «결과 JSON»)과 이 묶음·이 파동에 맞는가. wave 를 보지 않으면
    거둔 파동의 옛 결과를 새 파동의 결과로 받는다(같은 묶음·리비전이면 나머지가 다 맞는다).
    component_ids 는 P1 결과의 컴포넌트가 옛 형식(설명형 이름)일 때 오케스트레이터가 준 {이름: 새 id} 대응표다."""
    if not isinstance(res, dict):
        return ["결과가 JSON 객체가 아니다"]
    P = []
    for k, want in (("bundle", b["id"]), ("track", b["track"]), ("rev", b["rev"]), ("stage", stage), ("wave", wave_id)):
        if res.get(k) != want:
            P.append(f"결과의 {k}({res.get(k)!r})가 {want!r} 가 아니다")
    if stage in IMPL_STAGES:
        P += p2_result_problems(res) if stage == "P2" else p6_result_problems(res)
        P += _question_problems(res.get("questions"))
        return P
    p1 = res.get("p1")
    if not isinstance(p1, dict) or p1.get("logic") not in ("pass", "wip") or p1.get("ui") not in ("pass", "wip"):
        P.append("결과의 p1 은 {logic, ui} 가 각각 pass·wip 중 하나다")
    lists = {}
    for k in ("files", "reused"):
        v = res.get(k)
        if not isinstance(v, list) or not all(isinstance(x, str) and not path_problem(x) and not x.endswith("/") for x in v):
            P.append(f"결과의 {k} 는 레포 상대 파일 경로 목록이다")
            v = []
        lists[k] = [x for x in v if isinstance(x, str)]
    for x in outside(lists["files"], _p1(b, "write")):
        P.append(f"결과의 files 에 쓸 수 있는 경로(p1.write) 밖이 있다: {x}")
    have = set(lists["files"]) | set(lists["reused"])
    for req in _p1(b, "required"):
        if req.endswith("/"):
            if not any(h.startswith(req) for h in have):
                P.append(f"필수 산출물 {req} 아래 파일이 결과(files·reused)에 없다")
        elif req not in have:
            P.append(f"필수 산출물 {req} 가 결과(files·reused)에 없다")
    P += _question_problems(res.get("questions"))
    cys = res.get("cycles")
    if not isinstance(cys, list):
        P.append("결과의 cycles 는 목록이다")
        cys = []
    for i, c in enumerate(cys):
        if not isinstance(c, dict) or not all(isinstance(c.get(k), int) and not isinstance(c.get(k), bool) and c.get(k) >= 0
                                              for k in ("high", "medium", "low")):
            P.append(f"cycles[{i}] 는 high·medium·low 가 0 이상의 정수다")
    lane = res.get("lane")
    if not isinstance(lane, dict) or lane.get("recommended") not in ("full", "short"):
        P.append("결과의 lane.recommended 는 full·short 중 하나다")
    if component_ids is not None:
        P += [f"결과의 components: {p}" for p in component_map_problems(res.get("components"), component_ids)]
    elif not _components_ok(res.get("components")):
        P.append("결과의 components 는 겹치지 않는 컴포넌트 이름 목록이다(소문자·숫자로 시작하고 소문자·숫자·.-_ 로 "
                 "61자 이하) — P2 영수증의 대조 기준이다. 옛 형식(설명형 이름)이면 계획 파동을 다시 돌리지 말고 "
                 "--component-ids <대응표.json> 으로 받는다(SKILL.md «컴포넌트 이름 대응표»)")
    return P


def component_map_problems(names, mapping):
    """옛 형식 컴포넌트 이름 → 새 id 대응표가 그 결과의 이름 전부를 정확히 한 번씩 덮고, 새 id 가 형식에 맞는가."""
    if not (isinstance(names, list) and names and all(_nonempty(x) for x in names) and len(set(names)) == len(names)):
        return ["대응표를 쓰려면 결과의 components 가 겹치지 않는 비어 있지 않은 이름 목록이어야 한다"]
    if not isinstance(mapping, dict):
        return ["대응표(--component-ids)는 {결과의 이름: 새 id} JSON 객체다"]
    P = []
    if set(mapping) != set(names):
        P.append(f"대응표가 결과의 이름과 다르다 — 빠짐 {sorted(set(names) - set(mapping))[:3]} · "
                 f"더함 {sorted(set(mapping) - set(names))[:3]}")
    if not _components_ok(list(mapping.values())):
        P.append("대응표의 새 id 는 소문자·숫자로 시작하고 소문자·숫자·.-_ 로 61자 이하이며 겹치지 않는다")
    return P


def mapped_components(names, mapping):
    """결과의 컴포넌트 목록 — 대응표가 있으면 새 id 로(결과 순서 그대로)."""
    return [mapping[x] for x in names] if mapping else list(names or [])


def _question_problems(qs):
    P = []
    if not isinstance(qs, list):
        return ["결과의 questions 는 목록이다"]
    for i, q in enumerate(qs):
        if not isinstance(q, dict) or not all(_nonempty(q.get(k)) for k in ("id", "tag", "text")):
            P.append(f"questions[{i}] 는 id·tag·text 가 있어야 한다")
            continue
        if q["tag"] not in QUESTION_TAGS:
            P.append(f"questions[{i}].tag 는 {'·'.join(QUESTION_TAGS)} 중 하나다: {q['tag']}")
        if q["tag"] == "POLICY" and not _nonempty(q.get("default")):
            P.append(f"questions[{i}] 는 POLICY 라 기본값(default)이 있어야 한다")
        if q["tag"] == "RESOLVED" and not _nonempty(q.get("evidence")):
            P.append(f"questions[{i}] 는 RESOLVED 라 근거(evidence 파일:줄)가 있어야 한다")
    return P


def p1_violations(bundle, branch_now, head_now, changed, symlinks, missing_required):
    """계획 단계 검사(순수). changed = 작업 트리 변경 경로, symlinks = 그 가운데 심볼릭 링크인 것,
    missing_required = 없는 필수 산출물. 계획 단계는 커밋하지 않으므로 HEAD 는 기준 커밋 그대로여야 한다
    (커밋 수만 보면 되감기·병합처럼 수로 안 드러나는 이동을 놓친다)."""
    V = []
    if branch_now != bundle["branch"]:
        V.append(f"워크트리가 {branch_now!r} 브랜치에 서 있다 — 명세는 {bundle['branch']}")
    if head_now != bundle["base_sha"]:
        V.append(f"HEAD 가 기준 커밋({bundle['base_sha'][:9]})이 아니다: {str(head_now)[:9]} — 계획 단계는 커밋·되감기·병합을 하지 않는다")
    for p in touches_ledger(changed):
        V.append(f"진행판을 건드렸다: {p} — 진행판은 오케스트레이터만 쓴다")
    for p in outside(changed, _p1(bundle, "write")):
        if p not in LEDGER_FILES:
            V.append(f"계획 산출 밖이 바뀌었다: {p}")
    for p in symlinks:
        V.append(f"바뀐 경로가 심볼릭 링크다: {p} — 레포 밖으로 쓰는 길이 된다")
    for p in missing_required:
        V.append(f"필수 산출물이 없다: {p}")
    return V


def scope_violations(bundle, branch_now, pr_paths, changed):
    """구현 단계 검사(순수). pr_paths = P2 시작점 뒤 구간 경로, changed = 작업 트리 변경 경로.
    허용 = owns ∪ shared ∪ 영수증 폴더. 계획 산출(p1.write)은 승인본이라 허용하지 않는다(PR-B Codex 검토)."""
    V = []
    if branch_now != bundle["branch"]:
        V.append(f"워크트리가 {branch_now!r} 브랜치에 서 있다 — 명세는 {bundle['branch']}")
    rules = p2_allowed(bundle)
    allp = list(pr_paths) + list(changed)
    for p in touches_ledger(allp):
        V.append(f"진행판을 건드렸다: {p} — 진행판은 오케스트레이터만 쓴다")
    for p in outside(allp, rules):
        if p not in LEDGER_FILES:
            V.append(f"묶음 범위 밖이 바뀌었다: {p}")
    return V


def guard_diff(expected, current, journal=()):
    """보호 영역 지문 차이(비면 같다). 회차 트리의 진행판 두 파일은 «같은가» 가 아니라 «지문 → 쓰기 기록(journal) →
    지금» 이 끊김 없이 이어지는가로 본다 — 파동 중에도 env.sh 의 dlp(ledger-write)로 쓴 기록은 받고, 그 밖의 변경은
    잡는다. 기록이 비면 «같은가» 와 같다. 파동 묶음의 트랙·브랜치 기록(LEDGER_SCOPE)은 따로 같아야 한다."""
    D = []
    for name in sorted(set(expected) | set(current)):
        e, c = expected.get(name) or {}, current.get(name) or {}
        if name == LEDGER_SCOPE:
            if name not in expected:              # 이 칸이 없던 판이 뜬 지문 — 비교하지 않는다(진행판 사슬은 아래에서 본다)
                continue
            for k in sorted(set(e) | set(c)):
                if e.get(k) != c.get(k):
                    D.append(f"{name}: {k} 기록이 바뀌었다 — 열린 파동 묶음의 진행판 기록은 파동을 닫은 뒤에 쓴다")
            continue
        for k in ("head", "refs"):
            if e.get(k) != c.get(k):
                D.append(f"{name}: {k} {e.get(k)} → {c.get(k)}")
        chained = set(LEDGER_FILES) if name == "회차 트리" else set()
        es, cs = e.get("status") or {}, c.get("status") or {}
        for p in sorted(set(es) | set(cs)):
            if p not in chained and es.get(p) != cs.get(p):
                D.append(f"{name}: {p} {es.get(p) or '(없음)'} → {cs.get(p) or '(없음)'}")
        ef, cf = e.get("files") or {}, c.get("files") or {}
        for k in sorted(set(ef) | set(cf)):
            if k not in chained and ef.get(k) != cf.get(k):
                D.append(f"{name}: {k} 내용이 바뀌었다")
        if chained:
            D += ledger_chain_problems({k: ef.get(k) for k in LEDGER_FILES}, journal,
                                       {k: cf.get(k) for k in LEDGER_FILES}, name)
    return D


def ledger_chain_problems(start, journal, end, name="회차 트리"):
    """진행판 두 파일의 해시가 지문(start) → 쓰기 기록마다 before==앞의 after → 지금(end) 으로 이어지는가."""
    D, cur = [], dict(start)
    for i, j in enumerate(journal or []):
        before = dict((j or {}).get("before") or {}) if isinstance(j, dict) else {}
        if before != cur:
            D.append(f"{name}: 진행판이 env.sh 밖에서 바뀌었다(쓰기 기록 {i + 1} 앞) — 파동 동안 진행판은 env.sh 의 dlp 로만 쓴다")
        cur = dict((j or {}).get("after") or {}) if isinstance(j, dict) else {}
    if dict(end) != cur:
        D.append(f"{name}: 진행판 내용이 바뀌었다 — env.sh 의 dlp 쓰기 기록으로 설명되지 않는다")
    return D


# ---------------------------------------------------------------- git (얇게)
def git(cwd, *args):
    try:
        p = subprocess.run(["git", "-C", cwd, *args], capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Broken(f"git {' '.join(args)} 를 못 돌렸다({cwd}): {exc}")
    if p.returncode != 0:
        raise Broken(f"git {' '.join(args)} 실패({cwd}): {p.stderr.decode(errors='replace').strip()[:300]}")
    return p.stdout


def git_ok(cwd, *args):
    try:
        return git(cwd, *args).decode().strip()
    except Broken:
        return None


def status_entries(wt):
    """작업 트리 변경 항목 — (XY, 경로). 추적(staged·unstaged)·미추적·삭제와 이름 바꿈의 양쪽 경로를 다 낸다.
    git 이 실패하면 빈 목록이 아니라 Broken 이다(«변경 없음» 으로 읽히면 검사가 꺼진다)."""
    raw = git(wt, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    items, out, i = raw.split(b"\0"), [], 0
    while i < len(items):
        e = items[i]
        i += 1
        if not e:
            continue
        xy, path = e[:2].decode(), e[3:].decode()
        out.append((xy, path))
        if "R" in xy or "C" in xy:       # -z 에서는 이름 바꿈의 옛 경로가 다음 항목으로 따로 온다
            if i < len(items) and items[i]:
                out.append((xy, items[i].decode()))
            i += 1
    return out


def changed_paths(wt):
    return [p for _, p in status_entries(wt)]


def ls_remote(wt, branch):
    """원격(origin)의 그 브랜치 sha. 조회 실패는 None(«같다» 로 읽지 않는다), 브랜치가 없으면 ""."""
    try:
        out = git(wt, "ls-remote", "origin", f"refs/heads/{branch}").decode().strip()
    except Broken:
        return None
    return out.split()[0] if out else ""


def is_ancestor(wt, a, b):
    try:
        p = subprocess.run(["git", "-C", wt, "merge-base", "--is-ancestor", a, b], capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        raise Broken(f"git merge-base 를 못 돌렸다({wt}): {exc}")
    if p.returncode not in (0, 1):
        raise Broken(f"git merge-base --is-ancestor 실패({wt}): {p.stderr.decode(errors='replace').strip()[:200]}")
    return p.returncode == 0


def range_commits(wt, start, head):
    return [x for x in git(wt, "rev-list", "--reverse", f"{start}..{head}").decode().split() if x]


def range_paths(wt, start, head):
    """구간에서 건드린 경로 — 커밋마다 건드린 파일의 합집합과 최종 diff(이름 바꾸기 감지는 끈다: 옮긴 파일의
    옛 경로가 숨지 않게). 범위 밖을 고쳤다가 되돌린 커밋도 잡힌다."""
    per = git(wt, "log", "--no-renames", "--name-only", "--format=", f"{start}..{head}").decode().splitlines()
    fin = git(wt, "diff", "--no-renames", "--name-only", start, head).decode().splitlines()
    return sorted({x for x in per + fin if x})


def branch_of(wt):
    return git(wt, "rev-parse", "--abbrev-ref", "HEAD").decode().strip()


def head_of(wt):
    return git(wt, "rev-parse", "HEAD").decode().strip()


def toplevel(path):
    return git(path, "rev-parse", "--show-toplevel").decode().strip()


def sha256_file(path):
    if os.path.islink(path) or not os.path.isfile(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def protected_state(tree, with_files=(), refs=(), skip=()):
    """보호 영역 하나(트리)의 지문 — HEAD · 지정 ref · 작업 트리 변경마다 상태와 내용 해시 · 지정 파일 내용.
    skip 은 정확한 경로만 받는다(디렉토리·패턴 아님)."""
    status = {}
    for xy, p in status_entries(tree):
        if p in skip:
            continue
        full = os.path.join(tree, p)
        status[p] = f"{xy}:{'link' if os.path.islink(full) else (sha256_file(full) or 'gone')}"
    return {"head": head_of(tree),
            "refs": {ref: git_ok(tree, "rev-parse", "--verify", "-q", ref) for ref in refs},
            "status": status,
            "files": {rel: sha256_file(os.path.join(tree, rel)) for rel in with_files}}


# ---------------------------------------------------------------- 프로젝트 경로(dlp paths) · 하네스 위치
# 경로 설정은 develop-looping-process 의 dlp.py 가 정본이다(.dlp/config.json). 이 스크립트는 그 출력(`dlp.py paths`, key=value)
#   만 읽고 설정 파일을 직접 해석하지 않는다 — 두 곳이 같은 설정을 따로 읽으면 기본값이 어긋난다.
PATH_DEFAULTS = {                               # dlp paths 가 그 키를 내지 않을 때(옛 판 dlp.py)의 기본값 — 계약서 §1 의 기본값과 같다
    "docs": ".dlp", "specs": "ai_specs", "private": "docs/designs", "figma_snapshots": "docs/figma-snapshots",
    "layout.feature_root": "lib/feature", "layout.core_root": "lib/core", "layout.design_system_root": "lib/design_system",
    "layout.app_root": "lib/app", "layout.test_root": "test",
}
_MISSING = "  (없음)"
_NOTE = re.compile(r"^(.*?\S)\s{2,}\([^()]*\)$")   # 값 뒤 «  (없음)»·«  (번들)» 같은 꼬리 표시


def parse_paths(text):
    """`dlp.py paths` 출력 → {키: 값}. 값 뒤 «  (없음)» 은 «경로는 정했지만 파일이 없다» 라 값은 남긴다.
    «(미설정 …)»·«(없음 …)» 처럼 괄호로만 된 값은 «정하지 않았다» 라 None 이다."""
    out = {}
    for ln in (text or "").splitlines():
        if "=" not in ln or ln.lstrip().startswith("#"):
            continue
        k, _, v = ln.partition("=")
        k, v = k.strip(), v.strip()
        m = _NOTE.match(v)
        if m:
            v = m.group(1).strip()
        out[k] = None if (not v or (v.startswith("(") and v.endswith(")"))) else v
    return out


def _rel(v, root, is_dir):
    """dlp paths 의 값(절대경로나 레포 상대경로)을 레포 상대경로로. 레포 밖이면 None."""
    if not v:
        return None
    if os.path.isabs(v):
        rel = os.path.relpath(os.path.realpath(v), os.path.realpath(root)) if root else None
        if not rel or rel == "." or rel.startswith(".."):
            return None
        v = rel
    v = v.replace(os.sep, "/").strip("/")
    if not v or path_problem(v):
        return None
    return v + "/" if is_dir else v


def harness_base(tree):
    """그 트리가 따르는 스킬 모음 뿌리 — 레포 안에 스킬을 들고 있으면 <트리>/.claude, 아니면 이 스크립트가 설치된 모음."""
    if tree and os.path.isfile(os.path.join(tree, VENDORED_MARK)):
        return os.path.join(tree, ".claude")
    return COLLECTION_ROOT


def harness_file(tree, rel):
    return os.path.join(harness_base(tree), rel)


def harness_hashes(tree, files=None):
    return {rel: sha256_file(harness_file(tree, rel)) for rel in (files or HARNESS_FILES)}


def dlp_py(tree):
    """그 트리가 쓰는 진행판 도구(dlp.py) — 레포 안 스킬이면 그 사본, 아니면 형제 스킬 develop-looping-process 의 것."""
    return harness_file(tree, DLP_REL)


def dlp_env(o):
    return {**os.environ, "DLP_ROOT": o["tree"], "DLP_STATE": o["dlp_state"], "DLP_STATUS": o["dlp_status"]}


def read_paths(tree):
    """그 트리의 프로젝트 경로 — DEV_BATCH_PATHS(같은 꼴의 파일)가 있으면 그것, 아니면 `dlp.py paths`. 못 읽으면 None."""
    fx = os.environ.get("DEV_BATCH_PATHS")
    if fx:
        try:
            with open(fx, encoding="utf-8") as fh:
                return parse_paths(fh.read())
        except OSError as exc:
            raise Broken(f"DEV_BATCH_PATHS 를 못 읽었다: {fx} ({exc})")
    py = dlp_py(tree)
    if not os.path.isfile(py):
        return None
    try:
        p = subprocess.run([sys.executable, py, "paths"], cwd=tree, capture_output=True, text=True, timeout=60,
                           env={**os.environ, "DLP_ROOT": tree})
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_paths(p.stdout) if p.returncode == 0 else None


def configure(tree=None, kv=None):
    """프로젝트 경로를 모듈 상수(LEDGER_FILES·RESULT_DIR·INPUT_DIR·TEST_ROOT·BROAD_ROOTS)에 옮긴다. kv 를 주면 그 값(시험)."""
    global LEDGER_FILES, RESULT_DIR, INPUT_DIR, TEST_ROOT, BROAD_ROOTS, CONFIG
    if kv is None:
        # DEV_BATCH_PATHS 는 트리 없이도 읽는다 — git 트리 밖(시험 임시 폴더 등)에서 부르면 설정이 통째로 빠졌다.
        kv = read_paths(tree) if (tree or os.environ.get("DEV_BATCH_PATHS")) else None
        if kv is None:
            if tree:
                eprint(f"⚠️ [round] 프로젝트 경로를 dlp.py paths 로 읽지 못했다({dlp_py(tree)}) — 기본값으로 간다")
            kv = {}
    root = kv.get("root") or tree
    cfg = dict(kv)
    cfg["root"] = root
    for k, dflt in PATH_DEFAULTS.items():
        if not cfg.get(k):
            cfg[k] = dflt
    docs = _rel(cfg.get("docs"), root, True) or ".dlp/"
    cfg.setdefault("impl", None)
    impl = _rel(cfg.get("impl"), root, True) or (docs.rstrip("/").rpartition("/")[0] + "/" if "/" in docs.rstrip("/") else None)
    state = _rel(cfg.get("state"), root, False) or docs + "develop-looping-process-state.json"
    status = _rel(cfg.get("status"), root, False) or docs + "develop-looping-process-status.md"
    private = _rel(cfg.get("private"), root, True) or "docs/designs/"
    LEDGER_FILES = (state, status)
    RESULT_DIR = private + "dev-batch-results/"
    INPUT_DIR = private + "dev-batch-inputs/"
    TEST_ROOT = _rel(cfg.get("layout.test_root"), root, True) or "test/"
    broad = set(BROAD_ROOTS_BASE)
    for k in ("layout.feature_root", "layout.core_root", "layout.design_system_root", "layout.app_root",
              "layout.test_root", "specs", "qa_cases", "figma_snapshots"):
        v = _rel(cfg.get(k), root, True)
        if v:
            broad.add(v)
    for v in (docs, impl):
        while v:                                # docs_dir 와 그 위 조상 전부(docs/a/b/ → docs/a/ · docs/)
            broad.add(v)
            v = v.rstrip("/").rpartition("/")[0] + "/" if "/" in v.rstrip("/") else None
    tests = TEST_ROOT
    feat = _rel(cfg.get("layout.feature_root"), root, True)
    if feat:
        broad.add(tests + feat.rstrip("/").rpartition("/")[2] + "/")   # test/feature/ 처럼 기능 시험 뿌리
    BROAD_ROOTS = broad
    CONFIG = {**cfg, "_rel": {"docs": docs, "impl": impl, "state": state, "status": status, "private": private,
                              "test_root": TEST_ROOT, "feature_root": feat}}
    return CONFIG


def tool_path(name):
    """tools.<name> 의 절대경로(dlp paths 의 tool.<name> 또는 tools.<name>). 없거나 파일이 없으면 None."""
    for k in (f"tool.{name}", f"tools.{name}"):
        v = CONFIG.get(k)
        if v:
            p = v if os.path.isabs(v) else os.path.join(CONFIG.get("root") or os.getcwd(), v)
            return p if os.path.isfile(p) else None
    return None


def _config_tree(a):
    """설정을 읽을 트리 — 회차 명세가 사는 트리(없으면 아직 없는 경로의 가장 가까운 조상), 그것도 없으면 지금 트리."""
    p = getattr(a, "round", None) or os.environ.get("DEV_BATCH_ROUND")
    d = os.path.dirname(p) if p and os.path.isabs(p) else os.getcwd()
    while d and not os.path.isdir(d) and d != os.path.dirname(d):
        d = os.path.dirname(d)
    top = git_ok(d, "rev-parse", "--show-toplevel") if d else None
    return os.path.realpath(top) if top else None


def default_base_ref(tree):
    """--base-ref 를 안 줬을 때 — origin/dev 가 있으면 그것, 없으면 origin 의 기본 브랜치(origin/HEAD), 그것도 없으면 origin/main."""
    if git_ok(tree, "rev-parse", "--verify", "-q", "refs/remotes/origin/dev"):
        return "origin/dev"
    head = git_ok(tree, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD")
    return head if head and _BASE_REF.match(head) else "origin/main"


def cmd_paths(a):
    rel = dict(CONFIG.get("_rel") or {})
    out = {"ledger": list(LEDGER_FILES), "result_dir": RESULT_DIR, "input_dir": INPUT_DIR, "test_root": TEST_ROOT,
           "dlp": dlp_py(_config_tree(a)), "harness_base": harness_base(_config_tree(a)),
           "ci.remote": CONFIG.get("ci.remote"), "ci.batch": CONFIG.get("ci.batch"),
           "tool.decisions": tool_path("decisions"), "docs": rel.get("docs"), "impl": rel.get("impl"),
           "private": rel.get("private"), "broad_roots": sorted(BROAD_ROOTS)}
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        for k, v in out.items():
            print(f"{k}={' '.join(v) if isinstance(v, list) else ('' if v is None else v)}")
    return 0


# ---------------------------------------------------------------- 게이트(ci.batch 가 없을 때) · 결정 기록(tools.decisions 가 없을 때)
def _gate_commands(tree, fast):
    """그 트리의 게이트 — ci.remote 가 있으면 그 명령 하나, 없으면 `dlp.py gates`. --fast 는 시험(test) 명령을 뺀다."""
    remote = CONFIG.get("ci.remote")
    if remote:
        root = CONFIG.get("root") or ""
        if root and remote.startswith(root.rstrip("/") + "/"):   # dlp paths 는 회차 트리 기준 절대경로로 낸다 — 묶음 트리의 것을 쓴다
            remote = remote[len(root.rstrip("/")) + 1:]
        return [remote + (" --fast" if fast else "")], "ci.remote"
    p = subprocess.run([sys.executable, dlp_py(tree), "gates"], cwd=tree, capture_output=True, text=True,
                       env={**os.environ, "DLP_ROOT": tree})
    if p.returncode != 0:
        raise Broken(f"dlp gates 실패: {(p.stdout + p.stderr).strip()[-200:]}")
    cmds = [ln.strip() for ln in p.stdout.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    if fast:
        cmds = [c for c in cmds if not re.search(r"(^|\s)test(\s|$)", c)]
    if not cmds:
        raise Broken("돌릴 게이트 명령이 없다(dlp gates 가 비었다)")
    return cmds, "gates"


def cmd_gate_run(a):
    """프로젝트에 일괄 게이트 도구(ci.batch)가 없을 때의 게이트 — gate-check 가 통과한 HEAD 에서 묶음 트리에 ci.remote(있으면)나
    gates 를 순서대로 돌리고, 끝난 뒤 같은 확인과 HEAD 를 다시 본다. 묶음 사이는 직렬이다(이 명령을 한 번에 하나만 부른다)."""
    r = load(round_path(a))
    b = bundle_of(r, a.bundle)
    P = gate_check_problems(r, b)
    if P:
        raise Refused(f"⛔ {b['id']} 에 게이트를 걸지 않는다\n   · " + "\n   · ".join(P))
    wt = b["worktree"]
    head = head_of(wt)
    d, _res = latest_p2(r, b)
    cmds, src = _gate_commands(wt, a.fast)
    eprint(f"[round] {b['id']} {head[:9]} 게이트({src}{' · 빠른 범위' if a.fast else ''}) — {len(cmds)}개를 순서대로")
    failed = None
    for c in cmds:
        eprint(f"  $ {c}")
        p = subprocess.run(c, shell=True, cwd=wt)
        if p.returncode != 0:
            failed = (c, p.returncode)
            break
    after = gate_check_problems(r, b) + ([] if head_of(wt) == head else [f"게이트 도중 HEAD 가 움직였다({head[:9]} → {head_of(wt)[:9]})"])
    if after:
        raise Refused(f"⛔ 게이트 뒤 확인이 어긋났다 — 진행판에 적지 않는다\n   · " + "\n   · ".join(after))
    if failed:
        print(f"RED {head}")
        raise Refused(f"⛔ {b['id']} 게이트 빨강 — {failed[0]} (rc {failed[1]}). 같은 묶음으로 같은 단계의 다음 파동을 연다"
                      + (f"(P6 이면 먼저 dbr p6-gaps --bundle {b['id']} --reopen)" if d.get("stage") == "P6" else ""))
    print(f"GREEN {head}")
    print(d.get("stage") or "P2")
    if a.fast:
        eprint(f"✓ [round] {b['id']} 빠른 범위 초록 — 전체 게이트는 --fast 없이 다시 부른다")
    else:
        eprint(f"✓ [round] {b['id']} 게이트 초록({src}) — 진행판 기록은 SKILL.md «{d.get('stage') or 'P2'} 닫은 뒤» 순서대로"
               f"(add-evidence gate … --head-commit {head} --command \"{src}: {' && '.join(cmds)[:120]}\" --carry-p3)")
    return 0


def cmd_tool_path(a):
    """tools.<이름> 의 절대경로를 낸다(env.sh 의 dbtool·decide 가 부른다). 없으면 rc 1."""
    p = tool_path(a.name)
    if not p:
        raise Refused(f"tools.{a.name} 이 설정에 없거나 그 파일이 없다")
    print(p)
    return 0


def cmd_ledger_read(a):
    """진행판 읽기(env.sh 의 dlp 가 부른다) — 회차 명세가 고정한 진행판 두 파일로 회차 트리의 dlp.py 를 부른다."""
    argv = list(a.dlp_args or [])
    if argv and argv[0] == "--":
        argv = argv[1:]
    if not argv or not (argv[0] in DLP_READS or argv[:2] == ["render", "--check"]):
        raise Broken(f"읽기 명령이 아니다: {' '.join(argv) or '(없음)'} — 쓰기는 ledger-write 로")
    r = load(round_path(a))
    return _run_dlp(r["orchestrator"], argv)


DECIDED_MAX, QUOTE_MAX = 120, 200


def cmd_decide(a):
    """결정 기록 — 프로젝트에 tools.decisions 가 없을 때 회차 폴더의 decisions.jsonl 에 한 줄씩 더한다(D1, D2 …).
    사용자가 답해서 일이 바뀐 결정만 적는다. 「정한 것」 120자, 「사용자 원문」 200자까지다."""
    rdir = os.path.dirname(os.path.abspath(round_path(a)))
    if not os.path.isdir(rdir):
        raise Broken(f"회차 폴더가 없다: {rdir}")
    dec, quote = " ".join(a.decided.split()), " ".join(a.quote.split())
    if not dec or not quote:
        raise Broken("정한 것과 사용자 원문을 둘 다 준다")
    if len(dec) > DECIDED_MAX or len(quote) > QUOTE_MAX:
        raise Refused(f"⛔ 너무 길다 — 정한 것 {len(dec)}/{DECIDED_MAX}자 · 원문 {len(quote)}/{QUOTE_MAX}자")
    path = os.path.join(rdir, "decisions.jsonl")
    rows = []
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            rows = [json.loads(ln) for ln in fh if ln.strip()]
    ids = {x.get("id") for x in rows}
    sup = [x for x in (a.supersedes or "").split(",") if x]
    stray = [x for x in sup if x not in ids]
    if stray:
        raise Refused(f"⛔ 대체할 결정이 없다: {', '.join(stray)}")
    did = f"D{len(rows) + 1}"
    if re.search(r"(통과|초록|GREEN|PASS|완료|머지했|닫았)", dec):
        eprint("⚠️ [round] 진행·검증 결과처럼 보인다 — 결정 기록은 «사용자가 답해서 바뀐 것» 만 적는다(기록은 받는다)")
    row = {"id": did, "at": now_iso(), "decided": dec, "quote": quote, "bundle": a.bundle, "supersedes": sup}
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(did)
    eprint(f"✓ [round] {did} 를 적었다 — {path}")
    return 0


# ---------------------------------------------------------------- 명세 파일
def round_path(a):
    p = getattr(a, "round", None) or os.environ.get("DEV_BATCH_ROUND")
    if not p:
        raise Broken("회차 명세 경로가 없다 — --round 나 DEV_BATCH_ROUND 를 절대경로로 준다(현재 트리로 폴백하지 않는다)")
    if not os.path.isabs(p):
        raise Broken(f"회차 명세 경로가 절대경로가 아니다: {p}")
    return p


def load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            r = json.load(fh)
    except FileNotFoundError:
        raise Broken(f"회차 명세가 없다: {path} — round.py init 부터")
    except (OSError, ValueError) as exc:          # UnicodeDecodeError·JSONDecodeError 는 ValueError 다
        raise Broken(f"회차 명세를 못 읽었다: {path} ({exc})")
    if not isinstance(r, dict):
        raise Broken(f"회차 명세가 JSON 객체가 아니다: {path}")
    tree = (r.get("orchestrator") or {}).get("tree") if isinstance(r.get("orchestrator"), dict) else None
    if isinstance(tree, str):
        top = git_ok(os.path.dirname(path), "rev-parse", "--show-toplevel")
        if not top or os.path.realpath(top) != os.path.realpath(tree):
            raise Broken(f"회차 명세가 회차 트리({tree}) 밖에 있다: {path} — 복사본을 쓰면 진행판과 보호 영역이 "
                         "서로 다른 트리를 본다. 회차 트리의 원본을 DEV_BATCH_ROUND 로 준다")
        here = os.path.realpath(os.path.abspath(__file__))
        want = os.path.realpath(harness_file(tree, "skills/develop-batch/scripts/round.py"))
        if not (_IN_SELFTEST or os.environ.get("DEV_BATCH_ANY_RUNNER")) and here != want:
            raise Broken(f"이 round.py({here})는 회차 트리가 쓰는 판({want})이 아니다 — 회차 트리가 쓰는 env.sh 를 source 해서 부른다")
    return r


def _write_json(p, obj):
    d = os.path.dirname(p)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".round.", dir=d)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, p)


def _read_json(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return None


def save(path, r):
    probs = validate(r)
    if probs:
        raise Refused("명세를 쓰지 않는다 — 검사 실패:\n   · " + "\n   · ".join(probs))
    _write_json(path, r)


def bundle_of(r, bid):
    for b in r.get("bundles") or []:
        if b.get("id") == bid:
            return b
    raise Broken(f"묶음 {bid} 가 명세에 없다")


def successor_of(b):
    """이 묶음을 이어 간 묶음 id — add-bundle --continues 가 앞 묶음에 적는다. 없으면 None."""
    sp = b.get("superseded")
    return sp.get("by") if isinstance(sp, dict) else None


def superseded_problem(b):
    """넘겨진 묶음은 다시 띄우지도, 그 브랜치를 움직이지도 않는다 — 같은 브랜치·워크트리를 이어 간 묶음이 쓴다.
    두 묶음이 한 브랜치를 함께 움직이면 커서·영수증·게이트 기록이 서로를 가리킨다(머지된 묶음을 막는 이유와 같다)."""
    by = successor_of(b)
    if by:
        return (f"{b['id']} 는 이어 가는 묶음 {by} 로 넘겼다 — 같은 브랜치·워크트리를 이제 {by} 가 쓴다"
                "(넘겨진 묶음은 다시 띄우지도 브랜치를 움직이지도 않는다)")
    if b.get("superseded") is not None:
        # 모양이 틀린 넘김 기록(손으로 고친 명세)도 넘겨진 것으로 본다 — 모양만 보고 가드를 열면 push·게이트가 먼저 일한다
        return f"{b['id']} 의 넘김 기록(superseded)이 모양이 틀렸다 — 명세를 바로잡기 전에는 이 묶음을 움직이지 않는다"
    return None


def _refuse_superseded(b):
    why = superseded_problem(b)
    if why:
        raise Refused(why)


def guard_path(round_file):
    return os.path.join(os.path.dirname(round_file), "guard.json")


def guard_now(r, wave_bundles, stage="P1"):
    """보호 영역 — 회차 트리(진행판 두 파일 내용 + P1 이면 파동 묶음 브랜치 ref)와 메인 레포(정확한 예외 경로 하나),
    그리고 파동 묶음의 진행판 트랙·브랜치 기록 해시. P2·P6 은 워커가 커밋하므로 묶음 브랜치 ref 를 지문에서 빼고, 닫을 때
    «시작점의 자손·병합 없음·원격 그대로» 로 본다."""
    o = r["orchestrator"]
    bs = [bundle_of(r, b) for b in wave_bundles]
    branch_refs = () if stage in IMPL_STAGES else tuple(f"refs/heads/{b['branch']}" for b in bs)
    return {"회차 트리": protected_state(o["tree"], LEDGER_FILES, GUARD_REFS + branch_refs),
            "메인 레포": protected_state(o["main_repo"], (), (), tuple(r.get("main_volatile") or MAIN_VOLATILE)),
            LEDGER_SCOPE: ledger_scope_digests(o["dlp_state"], [b["track"] for b in bs], [b["branch"] for b in bs])}


def _canon(v):
    return hashlib.sha256(json.dumps(v, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def ledger_scope_digests(state_path, tracks, branches):
    """진행판에서 그 트랙들과 브랜치들의 기록 해시 — {"트랙 t/x": sha256, "브랜치 feat/x": sha256}. 없으면 "absent".
    진행판을 못 읽으면 "unreadable" 로 적는다(«같다» 로 읽히지 않게 — 다음에 읽히면 달라진다)."""
    try:
        with open(state_path, encoding="utf-8") as fh:
            st = json.load(fh)
    except (OSError, ValueError):
        return {**{f"트랙 {t}": "unreadable" for t in tracks}, **{f"브랜치 {x}": "unreadable" for x in branches}}
    tr = {t.get("id"): t for t in (st.get("tracks") or []) if isinstance(t, dict)}
    br = st.get("branches") if isinstance(st.get("branches"), dict) else {}
    out = {f"트랙 {t}": (_canon(tr[t]) if t in tr else "absent") for t in tracks}
    out.update({f"브랜치 {x}": (_canon(br[x]) if x in br else "absent") for x in branches})
    return out


def ledger_hashes(tree):
    return {rel: sha256_file(os.path.join(tree, rel)) for rel in LEDGER_FILES}


def _load_dlp(tree):
    path = dlp_py(tree)
    if not os.path.isfile(path):
        raise Broken(f"회차 트리에 dlp.py 가 없다: {path}")
    spec = importlib.util.spec_from_file_location(f"dlp_{abs(hash(path))}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _ledger_track(state, tid):
    return next((t for t in state.get("tracks", []) if t.get("id") == tid), None)


def dlp_problems(r, bundle, stage="P1"):
    """진행판 쪽 준비 — 회차 트리 진행판이 성하고, 이 묶음의 트랙·리비전·브랜치가 명세와 같고, route 가 그
    브랜치에서 이 단계(P1 = feature-plan, P2 = feature-implement)를 가리키는가. 계획 의존 묶음은 그 리비전이 승인됐는가."""
    o = r["orchestrator"]
    P = []
    env = dlp_env(o)
    for args in (["validate"], ["render", "--check"]):
        p = subprocess.run([sys.executable, dlp_py(o["tree"]), *args], env=env, capture_output=True, text=True)
        if p.returncode != 0:
            P.append(f"dlp {' '.join(args)} 실패: {(p.stdout + p.stderr).strip()[-200:]}")
    mod = _load_dlp(o["tree"])
    state = mod.load_state(o["dlp_state"])
    t = _ledger_track(state, bundle["track"])
    if t is None:
        P.append(f"진행판에 트랙 {bundle['track']} 이 없다 — dlp add-track 부터")
    else:
        for k, want in (("current_rev", bundle["rev"]), ("branch", bundle["branch"]), ("feature", bundle["feature"])):
            if t.get(k) != want:
                P.append(f"진행판 트랙 {bundle['track']} 의 {k}({t.get(k)!r})가 명세({want!r})와 다르다")
        trev = mod.rev_of(t)
        if stage in IMPL_STAGES:
            if trev is None or mod.approved_state(trev) != "yes":
                P.append(f"진행판 트랙 {bundle['track']} {bundle['rev']} 이 승인(yes)되지 않았다 — {stage} 는 두 절반 승인 뒤에 연다")
            elif stage == "P6":
                P += p6_counts_problems(bundle, *mod.counts_of(trev))
        elif trev is not None and mod.approved_state(trev) != "no":
            # 배치는 P1 두 절반을 함께 승인한다. 로직만 승인된 리비전에서 미완 결과를 옮기거나 재계획하면
            # P1.logic 을 wip 로 적게 되는데, 진행판이 «승인됐는데 P1.logic 이 pass 가 아니다»(I-A)로 거부한다.
            P.append(f"진행판 트랙 {bundle['track']} {bundle['rev']} 은 이미 승인됐다({mod.approved_state(trev)}) — 이 판은 "
                     "승인 전 리비전만 받는다. 로직만 승인된 트랙은 develop-looping-process 로 P1-ui 를 마치거나, "
                     "부모 트랙을 잇는 새 트랙(--parent)으로 간다")
    hits = [x for x in mod.route(state) if x.get("branch") == bundle["branch"]]
    if not hits:
        P.append(f"진행판 route 에 {bundle['branch']} 브랜치가 없다 — set-track-status active 부터")
    else:
        h = hits[0]
        if stage in IMPL_STAGES:
            want = "feature-implement" if stage == "P2" else "feature-gap-fix"
            if h.get("track") != bundle["track"] or h.get("kind") != "ACTION" or h.get("skill") != want:
                P.append(f"route 가 이 묶음의 {'구현(P2)' if stage == 'P2' else '갭 수정(P6)'}을 가리키지 않는다: "
                         f"{h.get('track')} {h.get('kind')} {h.get('skill')} — {str(h.get('reason'))[:120]}")
        elif h.get("track") != bundle["track"] or h.get("kind") != "ACTION" or h.get("skill") != "feature-plan":
            P.append(f"route 가 이 묶음의 P1 을 가리키지 않는다: {h.get('track')} {h.get('kind')} "
                     f"{h.get('skill')} — {str(h.get('reason'))[:120]}. 재계획이면 답을 받은 ⛔ 를 "
                     f"dlp resolve-block 으로 닫고, P1 이 pass 로 적혀 있으면 dlp set-phase {bundle['track']} "
                     f"{bundle['rev']} P1 wip --side logic 으로 되돌린 뒤 연다(SKILL.md «재계획»)")
    for dep in _lst(bundle, "plan_depends"):
        db = bundle_of(r, dep)
        dt = _ledger_track(state, db["track"])
        rev = mod.rev_of(dt) if dt else None
        if dt is None or dt.get("current_rev") != db["rev"] or rev is None:
            P.append(f"계획 의존 {dep} 의 트랙·리비전({db['track']} {db['rev']})이 진행판에 없다")
        elif mod.approved_state(rev) not in ("yes", "logic_only"):
            P.append(f"계획 의존 {dep}({db['track']} {db['rev']})가 진행판에서 승인되지 않았다")
    return P


def open_p6_round(b):
    """지금 P6 파동이 닫을 확정 GAP 차례 — 마지막 차례가 닫히지도 밀려나지도 않았으면 그것, 아니면 None."""
    rounds = _lst(b, "p6_rounds")
    cur = rounds[-1] if rounds else None
    return cur if isinstance(cur, dict) and not cur.get("closed") and not cur.get("superseded") else None


def p6_counts_problems(b, og, ns):
    """진행판 counts 가 고정한 확정 GAP 목록과 맞는가. NEEDS_SIM 은 이 판의 P6 파동이 받지 않는다 — 기기·위젯 시험으로
    확정할 몫이라 워커가 기기를 잡지 않는 배치에서는 P4·P5 에서 먼저 확정해 counts 를 고친다."""
    cur = open_p6_round(b)
    if not cur:
        return [f"확정 GAP 목록이 없다 — P5 감사가 확정한 GAP 을 dbr p6-gaps --bundle {b['id']} --gap … 로 고정한 뒤 연다"]
    P = []

    def _int(v):
        return isinstance(v, int) and not isinstance(v, bool)
    if not (_int(ns) and ns == 0):
        P.append(f"진행판 counts.needs_sim 이 0 이 아니다({ns!r}) — 이 판의 P6 파동은 확정 GAP 만 받는다. NEEDS_SIM 은 "
                 "P4·P5 에서 위젯 시험이나 기기로 확정해 counts 를 고친 뒤 연다")
    if not (_int(og) and og == len(cur["gaps"])):
        P.append(f"진행판 counts.open_gaps({og!r})가 고정한 확정 GAP 목록({len(cur['gaps'])}개)과 다르다 — P5 감사를 다시 "
                 "집계하거나 dbr p6-gaps 로 목록을 다시 적는다")
    return P


def harness_want(r, b):
    """그 묶음이 따라야 하는 하네스 판 — 묶음별 판(add-bundle·handover 가 적는다), 없으면 회차 판(첫 판 회차)."""
    return (b or {}).get("harness") or r.get("harness") or {}


def harness_problems(r, b, wt):
    P = []
    want_all = harness_want(r, b)
    if not want_all:
        return ["하네스 판이 명세에 없다"]
    for rel in sorted(want_all):
        want = want_all[rel]
        got = sha256_file(harness_file(wt, rel))
        if got is None:
            P.append(f"하네스 파일이 {'워크트리' if harness_base(wt) != COLLECTION_ROOT else '스킬 모음'}에 없다: {rel}"
                     f"({harness_base(wt)})")
        elif got != want:
            P.append(f"하네스 판이 다르다: {rel} — 워커가 다른 판의 지시를 읽는다(묶음 트리에 dev 를 들이거나 회차를 다시 세운다)")
    return P


def contract_input_problems(r, b):
    P = []
    for c in dep_contracts(r, b):
        if not c.get("digest"):
            P.append(f"공동 계약 {c['path']}({c['owner']} 소유)이 아직 고정되지 않았다")
            continue
        got = sha256_file(os.path.join(b["worktree"], INPUT_DIR + c["path"]))
        if got is None:
            P.append(f"공동 계약 사본이 없다: {INPUT_DIR + c['path']} — dbr deliver --bundle {b['id']}")
        elif got[:16] != c["digest"]:
            P.append(f"공동 계약 사본이 고정본과 다르다: {INPUT_DIR + c['path']} — dbr deliver --bundle {b['id']}")
    return P


# ---------------------------------------------------------------- 명령
def cmd_init(a):
    path = round_path(a)
    if os.path.exists(path):
        raise Refused(f"이미 있다: {path} — 회차를 새로 세우려면 새 id 로")
    rdir = os.path.dirname(path)
    os.makedirs(rdir, exist_ok=True)
    tree = os.path.realpath(toplevel(rdir))
    lines = git(tree, "worktree", "list", "--porcelain").decode().splitlines()
    main = next((os.path.realpath(ln[len("worktree "):]) for ln in lines if ln.startswith("worktree ")), None)
    if main == tree:
        raise Refused("회차 명세 자리가 메인 레포 안이다 — 회차 트리(형제 워크트리)를 따로 세우고 그 안에 둔다")
    missing = [rel for rel in HARNESS_FILES if sha256_file(harness_file(tree, rel)) is None]
    if missing:
        raise Refused(f"하네스 파일이 없다({harness_base(tree)}): {missing} — 스킬 모음(develop-batch·develop-looping-process·"
                      "feature-plan·feature-implement·feature-gap-fix·develop-batch-worker 에이전트)을 함께 설치한다")
    if not a.base_ref:
        a.base_ref = default_base_ref(tree)
    if not _BASE_REF.match(a.base_ref):
        raise Broken(f"--base-ref 는 <원격>/<브랜치> 다: {a.base_ref!r}")
    volatile = list(dict.fromkeys(a.main_volatile or []))
    for v in volatile:
        why = path_problem(v)
        if why or v.endswith("/"):
            raise Broken(f"--main-volatile 은 메인 레포 상대 파일 경로 하나다: {v!r} ({why or '폴더는 받지 않는다'})")
    remote, _, branch = a.base_ref.partition("/")
    try:
        git(tree, "fetch", remote, branch)
    except Broken as exc:
        eprint(f"⚠️ [round] base 를 못 당겼다 — 옛 {a.base_ref} 로 간다: {exc}")
    sha = git(tree, "rev-parse", a.base_ref).decode().strip()
    r = {"schema": SCHEMA, "id": a.id, "session": a.id, "created_at": now_iso(),
         "base": {"ref": a.base_ref, "sha": sha},
         "harness": harness_hashes(tree),
         "orchestrator": {"tree": tree, "main_repo": main, "branch": branch_of(tree),
                          "dlp_state": os.path.join(tree, LEDGER_FILES[0]),
                          "dlp_status": os.path.join(tree, LEDGER_FILES[1])},
         "orca_run": None, "contracts": [], "bundles": [], "wave": None, "waves": [], "approvals": [],
         "main_volatile": volatile, "resume": "묶음을 add-bundle 로 올린다"}
    save(path, r)
    eprint(f"✓ [round] 회차 {a.id} — base {a.base_ref}@{sha[:9]} · 회차 트리 {tree}")
    eprint(f"  묶음 워크트리는 이 sha 에서 형제 경로로 자른다: tools.worktree_setup 이 있으면 그것으로, 없으면 "
           f"git worktree add -b <브랜치> <형제 경로> {sha}")
    print(path)
    return 0


def cmd_add_bundle(a):
    path = round_path(a)
    r = load(path)
    if any(x.get("id") == a.id for x in r.get("bundles") or []):
        raise Refused(f"묶음 {a.id} 는 이미 있다 — owns·shared 경로를 더할 것은 dbr set --bundle {a.id} --add-owns/--add-shared, "
                      "그 밖(쓰기 경로·필수 산출물·브랜치·트랙)은 바꾸는 명령이 없다 — 사람과 정해 회차 명세를 다시 세운다")
    if not os.path.isdir(a.worktree):
        raise Refused(f"워크트리가 없다: {a.worktree} — tools.worktree_setup(없으면 git worktree add)으로 먼저 세운다")
    wt = os.path.realpath(a.worktree)
    if os.path.realpath(toplevel(wt)) != wt:
        raise Refused(f"워크트리 맨 위가 아니다: {a.worktree}")
    br = branch_of(wt)
    if br != a.branch:
        raise Refused(f"그 워크트리는 {br!r} 브랜치에 서 있다 — --branch 는 {a.branch}")
    head = head_of(wt)
    prev = bundle_of(r, a.continues) if a.continues else None
    if prev is not None:
        P = continue_problems(r, prev, a, wt, head)
        if P:
            raise Refused(f"⛔ {a.continues} 를 {a.id} 로 이어 가지 않는다\n   · " + "\n   · ".join(P))
    elif head != r["base"]["sha"]:
        raise Refused(f"워크트리 HEAD({head[:9]})가 회차 기준 커밋({r['base']['sha'][:9]})이 아니다 — "
                      f"git worktree add -b {a.branch} <형제 경로> {r['base']['sha']} 로 자른다"
                      "(머지 전 묶음의 다음 판이면 --continues <앞 묶음>)")
    elif a.merge_order is None:
        raise Broken("--merge-order 를 준다(이어 가는 묶음만 앞 묶음의 것을 물려받는다)")
    orch_tree = r["orchestrator"]["tree"]
    harness = harness_hashes(orch_tree)
    if not _harness_ok(harness):
        raise Refused("회차 트리에 없는 하네스 파일이 있다 — 회차 트리가 이 판의 하네스를 들였는지 본다")
    diff = [rel for rel in HARNESS_FILES if sha256_file(harness_file(wt, rel)) != harness[rel]]
    if diff:
        if prev is not None:
            raise Refused(f"묶음 트리의 하네스 판이 회차 트리와 다르다: {diff[:3]} — 앞 묶음으로 회차 트리와 같은 dev 를 먼저 "
                          f"들인다(dbr rehandover --bundle {prev['id']} --merge-ref {r['base']['ref']})")
        raise Refused(f"묶음 트리의 하네스 판이 회차 트리와 다르다: {diff[:3]} — 회차 트리가 기준 커밋 뒤 dev 를 들였으면 "
                      "새 묶음은 새 회차에서 세운다")
    inherit = (lambda k, given: list(given) if given is not None else list(_lst(prev, k))) if prev is not None \
        else (lambda k, given: list(given or []))
    carries = list(a.carries or [])
    if prev is not None and a.carries is None:
        carries = [x for x in [prev["track"], *_lst(prev, "carries")] if x != a.track]
    b = {"id": a.id, "feature": a.feature, "title": a.title, "track": a.track, "rev": a.rev,
         "track_mode": a.track_mode,
         "parent_track": a.parent_track or (prev["track"] if prev is not None else None), "carries": carries,
         "branch": a.branch, "worktree": wt, "base_sha": head,
         "p1": {"write": list(a.write or []), "required": list(a.required or []), "scratch": list(a.scratch or [])},
         "owns": inherit("owns", a.owns), "shared": inherit("shared", a.shared),
         "plan_depends": inherit("plan_depends", a.plan_depends), "impl_depends": inherit("impl_depends", a.impl_depends),
         "merge_order": a.merge_order if a.merge_order is not None else prev["merge_order"],
         "dispatches": [], "p1_approval": None, "harness": harness}
    moved = []
    if prev is not None:
        b["continues"] = prev["id"]
        prev["superseded"] = {"by": a.id, "at": now_iso(), "head": head}
        # 앞 묶음을 기다리던 의존·앞 묶음이 소유한 공동 계약은 이어 간 묶음으로 옮긴다 — 넘겨진 묶음은 머지되지 않는다
        for x in r.get("bundles") or []:
            if x is prev:
                continue
            for k in ("plan_depends", "impl_depends"):
                if prev["id"] in _lst(x, k):
                    x[k] = [a.id if y == prev["id"] else y for y in x[k]]
                    moved.append(f"{x['id']}.{k}")
        for c in r.get("contracts") or []:
            if c.get("owner") == prev["id"]:
                c["owner"] = a.id
                moved.append(f"공동 계약 {c['path']}")
    r.setdefault("bundles", []).append(b)
    save(path, r)
    if prev is not None:
        eprint(f"✓ [round] {a.id} — {prev['id']} 를 이어 간다 · {a.track} {a.rev} · {a.branch} @ {head[:9]}"
               + (f" · 옮긴 것: {', '.join(moved)}" if moved else ""))
        eprint(f"  {prev['id']} 는 이제 넘겨진 묶음이다(다시 띄우지 않는다). 진행판: 앞 트랙 {prev['track']} 을 parked 로, "
               f"{a.track} 을 add-track --parent {b['parent_track']} --branch {a.branch} 로 세워 active·P1 wip 를 적는다")
    else:
        eprint(f"✓ [round] {a.id} — {a.track} {a.rev}({a.track_mode}) · {a.branch} @ {head[:9]}")
    return 0


def continue_problems(r, prev, a, wt, head):
    """머지 전 묶음의 다음 판을 세울 수 있는가 — 앞 묶음이 머지·넘김 전이고, 그 묶음이 든 파동이 닫혔고, 넘긴(P2 시작) 뒤이며,
    재넘김이 끝났고, 같은 브랜치·워크트리이고, HEAD == 커서 == 올린 HEAD == 원격이고, 트리가 깨끗하다. 새 묶음은 그
    HEAD 를 기준 커밋으로 삼는다 — 커서 밖 커밋을 기준에 넣으면 아무도 검사하지 않은 구현이 다음 판의 출발점이 된다."""
    P = []
    if prev.get("merged"):
        P.append(f"{prev['id']} 는 이미 dev 에 머지됐다 — 다음 판은 회차 기준 커밋에서 새 묶음으로 세운다")
    if successor_of(prev):
        P.append(f"{prev['id']} 는 이미 {successor_of(prev)} 로 넘겼다 — 다음 판은 {successor_of(prev)} 를 이어 간다")
    if any(x.get("id") == a.id for x in r.get("bundles") or []):
        P.append(f"묶음 {a.id} 는 이미 있다")
    w = r.get("wave")
    if w and prev["id"] in w["bundles"]:
        P.append(f"{prev['id']} 가 든 파동 {w['id']} 이 열려 있다 — 그 묶음을 닫거나 거둔 뒤에 잇는다")
    if a.track_mode != "new":
        P.append("이어 가는 묶음은 새 트랙(--track-mode new)이다 — 앞 트랙은 승인돼 있어 계획을 다시 열 수 없다")
    if a.track == prev["track"]:
        P.append(f"트랙이 앞 묶음과 같다({a.track}) — 다음 판은 앞 트랙을 부모로 하는 새 트랙으로 간다")
    if a.branch != prev["branch"] or os.path.normpath(wt) != os.path.normpath(prev["worktree"]):
        P.append(f"이어 가기는 앞 묶음의 브랜치·워크트리({prev['branch']} · {prev['worktree']})에서 한다")
    p2 = prev.get("p2") or {}
    if not p2.get("start_sha"):
        P.append(f"{prev['id']} 는 아직 넘기지(P2 시작) 않았다 — 승인 전 계획이면 그 묶음의 계획 파동을 다시 열고, 승인된 "
                 f"계획이면 dbr handover --bundle {prev['id']} 로 넘긴 뒤 잇는다")
        return P
    if p2.get("rehandover_pending"):
        P.append(f"{prev['id']} 의 재넘김이 끝나지 않았다 — dbr rehandover 로 마치거나 --abandon 으로 거둔다")
    cursor = p2_cursor(prev)
    if head != cursor:
        P.append(f"HEAD({head[:9]})가 {prev['id']} 의 커서({cursor[:9]})가 아니다 — 받지 않은 커밋은 파동을 닫거나 "
                 f"dbr p2-adopt --bundle {prev['id']} 로 받은 뒤 잇는다")
    if p2.get("pushed_head") != head:
        P.append(f"{prev['id']} 가 올린 HEAD({str(p2.get('pushed_head'))[:9]})가 지금 HEAD 가 아니다 — dbr push 부터")
    remote = ls_remote(wt, prev["branch"])
    if remote is None:
        P.append("원격 브랜치를 조회하지 못했다 — 네트워크·인증을 본다(«같다» 로 치지 않는다)")
    elif remote != head:
        P.append(f"원격 브랜치({remote[:9]})가 HEAD({head[:9]})와 다르다")
    if status_entries(wt):
        P.append("작업 트리가 깨끗하지 않다")
    return P


def cmd_contract(a):
    path = round_path(a)
    r = load(path)
    if any(c.get("path") == a.path for c in r.get("contracts") or []):
        raise Refused(f"공동 계약 {a.path} 는 이미 있다")
    r.setdefault("contracts", []).append({"path": a.path, "owner": a.owner, "digest": None})
    save(path, r)
    eprint(f"✓ [round] 공동 계약 {a.path} — 작성 묶음 {a.owner}(계획 승인 때 다이제스트를 고정한다)")
    return 0


def cmd_set(a):
    path = round_path(a)
    r = load(path)
    if a.bundle:
        b = bundle_of(r, a.bundle)
        if a.add_owns or a.add_shared or a.merged_pr is not None or a.merged_commit:
            _refuse_superseded(b)       # 넘겨진 묶음은 쓰지도 머지되지도 않는다 — 경로·머지는 이어 간 묶음에 적는다
        for k, vals in (("owns", a.add_owns), ("shared", a.add_shared)):
            for p in vals or []:
                if p not in b[k]:
                    b[k].append(p)
        if a.merged_pr is not None or a.merged_commit:
            tree = r["orchestrator"]["tree"]
            mc = git_ok(tree, "rev-parse", "--verify", "-q", f"{a.merged_commit}^{{commit}}") if a.merged_commit else None
            if a.merged_pr is None or not mc:
                raise Refused("--merged-pr 와 --merged-commit(이 레포에 있는 커밋)을 같이 준다 — 원격에서 머지했으면 "
                              "git fetch origin 부터")
            # 아무 공통 조상이나 적으면 구현 의존이 «머지됨» 으로 통과한다. 그 묶음이 마지막으로
            # 올린 HEAD 를 담고 회차 base 의 원격 브랜치(dev)에 들어간 커밋만 받는다.
            ph = (b.get("p2") or {}).get("pushed_head")
            if not ph:
                raise Refused(f"{b['id']} 는 P2 를 원격에 올린 적이 없다 — 머지 기록은 구현을 올린 묶음에만 적는다")
            if not is_ancestor(tree, ph, mc):
                raise Refused(f"{b['id']} 가 마지막으로 올린 HEAD({ph[:9]})가 그 커밋에 없다 — 이 묶음 PR 의 머지 커밋을 적는다")
            base_ref = r["base"]["ref"]
            if not is_ancestor(tree, mc, base_ref):
                raise Refused(f"그 커밋이 {base_ref} 에 없다 — git fetch 뒤 dev 에 들어간 머지 커밋을 적는다")
            b["merged"] = {"pr": a.merged_pr, "merge_commit": mc}
    elif a.merged_pr is not None or a.merged_commit:
        raise Broken("--merged-pr 는 --bundle 과 같이 준다")
    if a.orca_run:
        r["orca_run"] = a.orca_run
    if a.resume:
        r["resume"] = a.resume
    save(path, r)
    eprint("✓ [round] 명세를 고쳤다")
    return 0


def cmd_approve(a):
    path = round_path(a)
    r = load(path)
    r.setdefault("approvals", []).append({"what": a.what, "by": a.by, "at": a.at, "quote": a.quote})
    save(path, r)
    eprint(f"✓ [round] 승인 기록 — {a.what}")
    return 0


def cmd_validate(a):
    r = load(round_path(a))
    probs = validate(r)
    if probs:
        raise Refused("회차 명세 검사 실패:\n   · " + "\n   · ".join(probs))
    eprint(f"✓ [round] 회차 {r['id']} — 묶음 {len(r['bundles'])}개 · 검사 통과")
    return 0


def cmd_show(a):
    r = load(round_path(a))
    if a.bundle:
        r = bundle_of(r, a.bundle)
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0
    if a.bundle:
        for k, v in r.items():
            print(f"{k:13} {v}")
        return 0
    w = r.get("wave")
    print(f"회차 {r['id']} · base {r['base']['ref']}@{r['base']['sha'][:9]} · 회차 트리 {r['orchestrator']['tree']}")
    print(f"열린 파동: {(w['id'] + ' ' + w['stage'] + ' ' + ','.join(w['bundles'])) if w else '없음'} · 재개: {r.get('resume')}")
    for b in sorted(r["bundles"], key=lambda x: x["merge_order"]):
        d = accepted_p1_dispatch(r, b)
        print(f"  {b['id']:5} 머지 {b['merge_order']} · {b['track']} {b['rev']}({b['track_mode']}) · {b['branch']} · "
              f"계획 의존 {b['plan_depends'] or '-'} · 구현 의존 {b['impl_depends'] or '-'} · "
              f"받아들인 P1 {d['id'] + '@' + d['wave'] if d else '-'} · 계획 승인 {'있음' if b.get('p1_approval') else '-'}"
              + (f" · {successor_of(b)} 로 넘김" if successor_of(b) else "")
              + (f" · {b['continues']} 를 이어 받음" if b.get("continues") else ""))
    return 0


def cmd_ready(a):
    for bid in ready_bundles(load(round_path(a))):
        print(bid)
    return 0


def cmd_deliver(a):
    r = load(round_path(a))
    b = bundle_of(r, a.bundle)
    _refuse_superseded(b)
    cs = dep_contracts(r, b)
    if not cs:
        eprint(f"✓ [round] {a.bundle} 가 읽는 공동 계약이 없다")
        return 0
    for c in cs:
        if not c.get("digest"):
            raise Refused(f"공동 계약 {c['path']} 이 아직 고정되지 않았다 — {c['owner']} 의 approve-p1 부터")
        src = os.path.join(bundle_of(r, c["owner"])["worktree"], c["path"])
        h = sha256_file(src)
        if h is None or h[:16] != c["digest"]:
            raise Refused(f"소유 묶음 {c['owner']} 트리의 {c['path']} 가 고정본과 다르다 — 승인 뒤에 바뀌었다")
        dst = os.path.join(b["worktree"], INPUT_DIR + c["path"])
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst)
        if (sha256_file(dst) or "")[:16] != c["digest"]:
            raise Broken(f"사본을 못 만들었다: {dst}")
        eprint(f"✓ [round] {a.bundle} ← {c['path']}({c['owner']}) · {INPUT_DIR + c['path']}")
    return 0


def p2_cursor(b):
    """다음 P2 파동의 시작점 — 넘김 직후 start_sha, 받아들인 P2 결과가 있으면 그 head, p2-adopt 가 받은 커밋이면 그것."""
    p2 = b.get("p2") or {}
    return p2.get("cursor") or p2.get("start_sha")


def receipts_dir(b):
    return (b.get("p2") or {}).get("receipts")


def receipts_default(b):
    """넘김이 정하는 영수증 자리 — 필수 산출물의 …/plan.md 옆 review/. 이어 가는 묶음은 review-<묶음 id>/ 로 앞 판과
    가른다(앞 판 영수증과 섞이면 어느 판의 검토인지 갈리지 않는다). 계획서가 하나가 아니면 None."""
    plans = [x for x in _p1(b, "required") if x.endswith("/plan.md")]
    if len(plans) != 1:
        return None
    sub = f"review-{b['id'].lower()}/" if b.get("continues") else RECEIPTS_SUBDIR
    return plans[0][: -len("plan.md")] + sub


def receipts_conflict(r, b, rd):
    """그 영수증 자리가 앞 판(continues 사슬)의 영수증 자리와 겹치면 (앞 묶음 id, 그 폴더), 아니면 None."""
    for pid, prd in predecessor_receipts(r, b):
        if overlaps(rd, prd):
            return pid, prd
    return None


def predecessor_receipts(r, b):
    """이어 간 앞 판들(continues 사슬)의 영수증 자리 — [(묶음 id, 폴더)]. 사슬이 끊기거나 돌면 거기서 멈춘다."""
    out, seen, cur = [], {b["id"]}, b.get("continues")
    by = {x.get("id"): x for x in r.get("bundles") or []}
    while isinstance(cur, str) and cur in by and cur not in seen:
        seen.add(cur)
        rd = receipts_dir(by[cur])
        if rd:
            out.append((cur, rd))
        cur = by[cur].get("continues")
    return out


def p2_allowed(b):
    """P2 에서 쓸 수 있는 경로 — owns ∪ shared ∪ 영수증 폴더. 계획 산출(p1.write)은 승인본이라 고치지 않는다."""
    rd = receipts_dir(b)
    return _lst(b, "owns") + _lst(b, "shared") + ([rd] if rd else [])


def preflight_p2_problems(r, b, stage="P2"):
    """구현 단계(P2·P6) 파동을 열 준비 — 넘김 · HEAD == 커서 · 깨끗함 · 원격 == HEAD · 구현 의존 · (P6) 확정 GAP 차례."""
    P = []
    wt = b["worktree"]
    p2 = b.get("p2") or {}
    if not p2.get("start_sha"):
        return [f"P1→P2 넘김이 아직 없다 — dbr handover --bundle {b['id']}"]
    if not b.get("p1_approval"):
        P.append("계획 승인이 없다")
    if p2.get("rehandover_pending"):
        P.append(f"재넘김이 끝나지 않았다(dev {p2['rehandover_pending']['merge_sha'][:9]} 병합 중) — dbr rehandover --bundle "
                 f"{b['id']} 를 다시 불러 마치거나, 브랜치를 커서로 되돌린 뒤 --abandon 으로 거둔다")
    if stage == "P6" and not open_p6_round(b):
        P.append(f"확정 GAP 목록이 없다 — dbr p6-gaps --bundle {b['id']} --gap … 부터")
    start = p2_cursor(b)
    head = head_of(wt)
    if head != start:
        P.append(f"HEAD({head[:9]})가 이번 {stage} 파동의 시작점({start[:9]})이 아니다 — 거둔 파동이 남긴 커밋이면 "
                 f"dbr p2-adopt --bundle {b['id']} --why … 로 검사해 받거나 사람과 정한다")
    if status_entries(wt):
        P.append("작업 트리가 깨끗하지 않다 — P2 워커는 깨끗한 트리에서 시작한다")
    remote = ls_remote(wt, b["branch"])
    if remote is None:
        P.append("원격 브랜치를 조회하지 못했다 — 네트워크·인증을 본다(«같다» 로 치지 않는다)")
    elif remote != head:
        P.append(f"원격 브랜치({(remote or '없음')[:9]})가 로컬 HEAD({head[:9]})와 다르다 — 넘김·push 뒤에 연다")
    for dep in _lst(b, "impl_depends"):
        mg = bundle_of(r, dep).get("merged")
        if not mg:
            P.append(f"구현 의존 {dep} 가 아직 dev 에 머지되지 않았다(dbr set --merged 기록 없음)")
        elif not is_ancestor(wt, mg["merge_commit"], head):
            P.append(f"구현 의존 {dep} 의 머지 커밋({mg['merge_commit'][:9]})이 이 묶음에 없다 — 그 dev 로 넘김을 다시 한다")
    return P


def preflight_problems(r, b, check_dlp=True, stage="P1"):
    P = list(validate(r))
    knobs = [k for k in TEST_KNOBS if os.environ.get(k)]
    if knobs:
        P.append(f"시험용 손잡이가 켜져 있다: {', '.join(knobs)} — 실제 회차에서는 끈다")
    if b.get("merged"):
        # 머지된 묶음의 쓰기 경로는 겹침 검사에서 풀린다(validate) — 다시 띄우면 두 손이 같은 파일을 밟는다
        P.append(f"이미 dev 에 머지된 묶음이다(PR #{b['merged'].get('pr')}) — 후속 작업은 새 묶음으로 세운다")
    sp = superseded_problem(b)
    if sp:
        P.append(sp)
    wt = b["worktree"]
    if not os.path.isdir(wt):
        return P + [f"워크트리가 없다: {wt}"]
    if os.path.realpath(toplevel(wt)) != os.path.realpath(wt):
        P.append(f"워크트리 맨 위가 아니다: {wt}")
    if branch_of(wt) != b["branch"]:
        P.append(f"워크트리가 {branch_of(wt)!r} 브랜치에 서 있다 — 명세는 {b['branch']}")
    P += harness_problems(r, b, wt)
    if stage in IMPL_STAGES:
        P += preflight_p2_problems(r, b, stage)
        if check_dlp:
            P += dlp_problems(r, b, stage)
        return P
    if head_of(wt) != b["base_sha"]:
        P.append(f"워크트리 HEAD 가 기준 커밋({b['base_sha'][:9]})이 아니다")
    out = outside(changed_paths(wt), _p1(b, "write"))
    if out:
        P.append(f"계획 산출 밖이 이미 바뀌어 있다: {out[:5]}")
    by = {x["id"]: x for x in r["bundles"]}
    for dep in _lst(b, "plan_depends"):
        if not by[dep].get("p1_approval"):
            P.append(f"계획 의존 {dep} 의 계획 승인이 아직 없다(round approve-p1)")
    P += contract_input_problems(r, b)
    if check_dlp:
        P += dlp_problems(r, b)
    return P


def cmd_preflight(a):
    r = load(round_path(a))
    b = bundle_of(r, a.bundle)
    if a.stage not in OPEN_STAGES:
        raise Broken(f"--stage 는 {'·'.join(OPEN_STAGES)} 중 하나다")
    P = preflight_problems(r, b, stage=a.stage)
    if P:
        raise Refused(f"⛔ {a.bundle} 를 {a.stage} 로 띄울 준비가 안 됐다\n   · " + "\n   · ".join(P))
    eprint(f"✓ [round] {a.bundle} {STAGE_NAME.get(a.stage, a.stage)} 단계({a.stage})로 띄울 준비가 됐다")
    return 0


STAGE_NAME = {"P1": "계획", "P2": "구현", "P6": "갭 수정"}


def _next_wave_id(r):
    used = {w.get("id") for w in r.get("waves") or []}
    n = len(used) + 1
    while f"W{n}" in used:
        n += 1
    return f"W{n}"


def _result_file_problems(r, b, d, stage):
    """받은 결과가 아직 그대로인가 — 파일이 있고, 해시가 받을 때와 같고, 계약에 맞는가."""
    rf = d.get("result_file")
    if not rf:
        return ["워커 결과를 아직 받지 않았다(collect)"]
    if sha256_file(rf) != d.get("result_digest"):
        return [f"받은 결과 파일이 없거나 받은 뒤 바뀌었다: {rf}"]
    res = _read_json(rf)
    return [f"결과: {p}" for p in result_problems(res, b, stage, d.get("wave"), d.get("component_ids"))]


def close_bundle_problems(r, g, w, bid):
    """파동의 한 묶음을 닫을 수 있는가 — (문제 목록, 검사한 HEAD). 전체 닫기와 일부 닫기가 같은 검사를 쓴다."""
    b = bundle_of(r, bid)
    d = wave_dispatch(b, w["id"])
    if not d:
        return [f"{bid}: 이 파동({w['id']})에 띄운 워커가 없다"], None
    P = [f"{bid}: {p}" for p in _result_file_problems(r, b, d, w["stage"])]
    if w["stage"] not in IMPL_STAGES:
        P += [f"{bid}: {v}" for v in check_p1_violations(b)]
        P += [f"{bid}: {v}" for v in contract_input_problems(r, b)]
        return P, None
    head = head_of(b["worktree"])
    res = _read_json(d["result_file"]) if d.get("result_file") else None
    P += [f"{bid}: {v}" for v in check_p2_violations(r, b, d, res, head, w["stage"])]
    got = ls_remote(b["worktree"], b["branch"])
    if got is None:
        P.append(f"{bid}: 원격 브랜치를 조회하지 못했다 — «그대로» 로 치지 않는다")
    elif got != (g.get("remote") or {}).get(bid):
        P.append(f"{bid}: 파동 동안 원격 브랜치가 움직였다 — 워커는 push 하지 않는다")
    return P, head


def _wave_selection(arg, w):
    """wave close 가 닫을 묶음 — 없으면 남은 묶음 전부, 있으면 그 가운데 일부(겹침·남은 묶음 밖은 거부)."""
    if not arg:
        return list(w["bundles"])
    sel = [x for x in arg.split(",") if x]
    if not sel or len(set(sel)) != len(sel):
        raise Broken("--bundles 는 겹치지 않는 묶음 id 를 쉼표로 준다")
    stray = [x for x in sel if x not in w["bundles"]]
    if stray:
        raise Refused(f"⛔ {', '.join(stray)} 는 열린 파동 {w['id']} 의 남은 묶음({', '.join(w['bundles'])})이 아니다")
    return sel


def _closed_resume(stage):
    if stage == "P2":
        return ("P2 파동을 닫았다 — complete 묶음은 dbr push → 게이트(ci.batch, 없으면 dbr gate-run) → 진행판(add-evidence gate … "
                "--carry-p3 · set-head · 표지 리비전은 ac_check·대조 리뷰 · set-phase P2), wip·blocked 는 질문을 결정 페이지로 모으고 다음 P2 파동(SKILL.md «P2 닫은 뒤»)")
    if stage == "P6":
        return ("P6 파동을 닫았다 — complete 묶음은 dbr push → 게이트(ci.batch, 없으면 dbr gate-run) → 진행판(P6 회귀 증거 · 재설계면 "
                "note --theme --redesign → 새 head 의 P2 게이트를 --carry-p3 로 재기록(표지 리비전은 ac_check 도. ac_check 가 «태그 단 시험이 바뀌었다» 를 "
                "알리면 ac_trace.py delta 로 바뀐 시험만 대조 리뷰를 다시 받는다) → P3(이어받지 못했으면)·P4·P5 재통과 → "
                "counts → P6 pass, SKILL.md «P6 닫은 뒤»), wip·blocked 는 다음 P6 파동")
    return ("파동을 닫았다 — 결과의 p1 을 SKILL.md «파동 닫기» 표대로 진행판에 옮기고(둘 다 pass 면 둘 다, "
            "하나라도 wip 면 logic 만 wip) ⛔ 를 결정 페이지 한 장으로 모은다")


def cmd_wave(a):
    path = round_path(a)
    r = load(path)
    gp = guard_path(path)
    w = r.get("wave")
    if a.wave_cmd == "is-open":
        return 0 if w else WAVE_CLOSED_RC
    if a.wave_cmd == "status":
        print(json.dumps(w, ensure_ascii=False) if w else "열린 파동 없음")
        return 0
    if a.wave_cmd == "open":
        if w:
            raise Refused(f"파동 {w['id']} 이 이미 열려 있다 — 닫거나(close) 거두고(abort) 연다")
        if a.stage not in OPEN_STAGES:
            raise Refused(f"{a.stage} 파동은 열 수 없다 — 워커가 맡는 단계는 {'·'.join(OPEN_STAGES)} 뿐이다"
                          "(P3~P5 는 오케스트레이터가 검증자와 단계 스킬로 한다)")
        ids = [x for x in (a.bundles or "").split(",") if x]
        if not ids or len(set(ids)) != len(ids):
            raise Broken("--bundles 는 겹치지 않는 묶음 id 를 쉼표로 준다")
        P = []
        for bid in ids:
            b = bundle_of(r, bid)
            if a.stage == "P1" and b.get("p1_approval"):
                P.append(f"{bid}: 계획 승인이 이미 있다 — 계획 단계를 다시 열려면 승인을 거두는 일부터 사람과 정한다")
            P += [f"{bid}: {p}" for p in preflight_problems(r, b, stage=a.stage)]
        if P:
            raise Refused("⛔ 파동을 열지 않는다\n   · " + "\n   · ".join(P))
        wid = _next_wave_id(r)
        remote = {bid: ls_remote(bundle_of(r, bid)["worktree"], bundle_of(r, bid)["branch"]) for bid in ids} \
            if a.stage in IMPL_STAGES else {}
        _write_json(gp, {"wave": wid, "opened_at": now_iso(), "bundles": ids, "stage": a.stage,
                         "snapshot": guard_now(r, ids, a.stage), "remote": remote, "journal": []})
        r["wave"] = {"id": wid, "bundles": ids, "stage": a.stage, "opened_at": now_iso()}
        r["resume"] = f"{wid} {a.stage} 파동 {','.join(ids)} — 워커 결과를 collect 로 받고 wave close"
        save(path, r)
        eprint(f"✓ [round] {wid} {a.stage} 파동을 열었다 — {', '.join(ids)}. 닫을 때까지 이 묶음들의 진행판 기록은 쓰지 않고"
               "(env.sh 의 dlp 가 막는다) 메인 레포에서 dev 를 받지 않는다")
        return 0
    if not w:
        raise Refused("열린 파동이 없다")
    g = _read_json(gp)
    if not g or g.get("wave") != w["id"]:
        raise Broken(f"열린 파동 {w['id']} 의 지문이 없다: {gp}")
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    if a.wave_cmd == "abort":
        if a.bundles:
            raise Broken("wave abort 는 남은 묶음 전부를 거둔다 — 먼저 끝난 묶음은 wave close --bundles 로 닫은 뒤 거둔다")
        if not (a.why or "").strip():
            raise Broken("wave abort 는 --why 가 필요하다")
        if not a.workers_stopped:
            raise Refused("wave abort 는 --workers-stopped 가 필요하다 — 이 파동에 띄운 워커가 끝났거나 release 된 것을 "
                          "orca orchestration worker-show 로 본 뒤에 거둔다(살아 있는 워커가 다음 파동의 트리를 고치게 된다)")
        for bid in w["bundles"]:
            d = wave_dispatch(bundle_of(r, bid), w["id"])
            if d:
                d["aborted"] = True
        r.setdefault("waves", []).append({**w, "closed_at": now_iso(), "result": "aborted", "why": a.why,
                                          "guard": guard_diff(g["snapshot"], guard_now(r, w["bundles"], w["stage"]),
                                                              g.get("journal"))[:20]})
        r["wave"] = None
        save(path, r)
        os.replace(gp, gp + f".{w['id']}-aborted-{stamp}")
        eprint(f"✓ [round] {w['id']} 파동을 거뒀다({a.why}) — 남은 묶음 {', '.join(w['bundles'])} 의 결과를 받지 않았다")
        return 0
    # close — 전부 또는 일부(--bundles). 닫는 묶음의 검사는 둘이 같고, 보호 영역 지문은 언제나 전체를 대조한다
    sel = _wave_selection(a.bundles, w)
    P, heads = [], {}
    for bid in sel:
        ps, h = close_bundle_problems(r, g, w, bid)
        P += ps
        heads[bid] = h
    D = guard_diff(g["snapshot"], guard_now(r, w["bundles"], w["stage"]), g.get("journal"))
    P += [f"보호 영역: {x}" for x in D]
    if P:
        raise Refused("⛔ 파동을 닫지 않는다 — 고칠 것을 고치거나 사람에게 올린 뒤 다시 닫는다(받지 않으려면 wave abort)\n   · "
                      + "\n   · ".join(P))
    # 검사한 HEAD 를 커서로 쓴다 — 검사와 기록 사이에 HEAD 가 움직였으면 닫지 않는다(미룬 것 V1-6)
    moved = [bid for bid, h in heads.items() if h and head_of(bundle_of(r, bid)["worktree"]) != h]
    if moved:
        raise Refused(f"⛔ 검사하는 동안 HEAD 가 움직였다: {', '.join(moved)} — 워커가 멈췄는지 보고 다시 닫는다")
    for bid in sel:
        b = bundle_of(r, bid)
        d = wave_dispatch(b, w["id"])
        d["accepted"] = True                                              # 일부 닫기 뒤 파동이 거둬져도 이 결과는 받은 것이다
        d["closed_at"] = now_iso()
        if w["stage"] in IMPL_STAGES:
            d["closed_head"] = heads[bid]
            b["p2"]["cursor"] = heads[bid]                                # 다음 구현 파동은 여기서 연다
            if w["stage"] == "P6" and (_read_json(d["result_file"]) or {}).get("status") == "complete":
                open_p6_round(b)["closed"] = heads[bid]                   # 이 차례의 GAP 을 다 고쳤다 — 그 구간은 P6 커밋이다
        else:
            d["closed_digests"] = plan_output_digests(b)                  # 승인할 때 «검사한 그 내용» 인지 본다
    rest = [x for x in w["bundles"] if x not in sel]
    if rest:
        # 일부 닫기 — 남은 묶음은 같은 파동에서 계속 일한다. 지문을 남은 묶음 기준으로 다시 뜬다(방금 전체를 대조했으니
        #   여기까지의 변경은 설명됐다). 닫은 묶음의 브랜치 ref·진행판 기록은 이제 보호 영역이 아니다 — push·게이트·기록으로 간다
        w["bundles"] = rest
        w.setdefault("closed", []).append({"bundles": sel, "at": now_iso()})
        r["resume"] = (f"{w['id']} 에서 {', '.join(sel)} 를 먼저 닫았다(남은 묶음 {', '.join(rest)} 는 계속 일한다) — 닫은 묶음은 "
                       + _closed_resume(w["stage"]).split(" — ", 1)[-1])
        probs = validate(r)
        if probs:
            raise Refused("명세를 쓰지 않는다 — 검사 실패:\n   · " + "\n   · ".join(probs))
        shutil.copyfile(gp, gp + f".{w['id']}-partial-{stamp}")
        _write_json(gp, {"wave": w["id"], "opened_at": g.get("opened_at"), "bundles": rest, "stage": w["stage"],
                         "snapshot": guard_now(r, rest, w["stage"]),
                         "remote": {x: (g.get("remote") or {}).get(x) for x in rest} if w["stage"] in IMPL_STAGES else {},
                         "journal": [], "rebased_at": now_iso(), "rebased_after": sel})
        save(path, r)
        eprint(f"✓ [round] {w['id']} 에서 {', '.join(sel)} 를 닫았다 — 남은 묶음 {', '.join(rest)} 기준으로 보호 영역 지문을 다시 "
               "떴다. 닫은 묶음의 진행판 기록은 지금 쓸 수 있다(남은 묶음의 기록은 그 묶음을 닫은 뒤)")
        eprint(f"  {COMPACT_HINT}")
        return 0
    r.setdefault("waves", []).append({**w, "closed_at": now_iso(), "result": "accepted"})
    r["wave"] = None
    r["resume"] = _closed_resume(w["stage"])
    save(path, r)
    os.replace(gp, gp + f".{w['id']}-closed-{stamp}")
    eprint(f"✓ [round] {w['id']} 파동을 닫았다 — {', '.join(w['bundles'])}. 이제 진행판에 쓴다")
    eprint(f"  {COMPACT_HINT}")
    return 0


def _spec_text(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise Broken(f"spec 파일을 못 읽었다: {path} ({exc})")


def dispatch_problems(r, b, spec_file):
    w = r.get("wave")
    if not w or b["id"] not in w["bundles"]:
        return [f"{b['id']} 가 열린 파동에 없다 — wave open 부터"]
    P = spec_problems(_spec_text(spec_file), b, w["stage"], w["id"])
    if wave_dispatch(b, w["id"]):
        P.append(f"이 파동({w['id']})에서 이미 워커를 띄웠다 — 다시 띄우려면 wave abort --workers-stopped 뒤 새 파동을 연다")
    P += harness_problems(r, b, b["worktree"])
    if w["stage"] == "P1":
        P += contract_input_problems(r, b)
    return P


def cmd_dispatch_check(a):
    r = load(round_path(a))
    b = bundle_of(r, a.bundle)
    P = dispatch_problems(r, b, a.spec_file)
    if P:
        raise Refused(f"⛔ {a.bundle} spec 을 넘기지 않는다 — {a.spec_file}\n   · " + "\n   · ".join(P))
    eprint(f"✓ [round] {a.bundle} spec 이 명세와 맞는다")
    return 0


def cmd_record_dispatch(a):
    path = round_path(a)
    r = load(path)
    b = bundle_of(r, a.bundle)
    P = dispatch_problems(r, b, a.spec_file)
    if not re.match(r"^ctx_[A-Za-z0-9]+$", a.dispatch or ""):
        P.append(f"--dispatch 는 ctx_… 이다: {a.dispatch!r}")
    if P:
        raise Refused(f"⛔ {a.bundle} 디스패치를 적지 않는다\n   · " + "\n   · ".join(P))
    w = r["wave"]
    # P2 의 시작점은 지금 HEAD 가 아니라 파동을 연 자리(커서)다. 워커는 띄운 직후부터 커밋하므로, 지금 HEAD 를 적으면
    # record-dispatch 전에 생긴 커밋이 닫기 검사에서 빠진다. 커서는 파동 동안 움직이지 않는다.
    start = p2_cursor(b) if w["stage"] in IMPL_STAGES else head_of(b["worktree"])
    b["dispatches"].append({"id": a.dispatch, "wave": w["id"], "stage": w["stage"], "start_sha": start,
                            "inputs": {c["path"]: {"digest": c["digest"], "at": INPUT_DIR + c["path"]}
                                       for c in dep_contracts(r, b)},
                            "spec_file": os.path.abspath(a.spec_file),
                            "spec_digest": hashlib.sha256(_spec_text(a.spec_file).encode()).hexdigest(),
                            "result_file": None, "result_digest": None, "at": now_iso()})
    save(path, r)
    eprint(f"✓ [round] {a.bundle} ← {a.dispatch}({w['id']})")
    return 0


def result_file_name(bid, stage, wave_id):
    return f"result-{bid}-{stage}-{wave_id}.json"


def cmd_collect(a):
    path = round_path(a)
    r = load(path)
    b = bundle_of(r, a.bundle)
    w = r.get("wave")
    d = wave_dispatch(b, w["id"]) if w and b["id"] in w["bundles"] else None
    if not d:
        raise Refused(f"{a.bundle} 의 열린 파동 디스패치가 없다")
    if bool(a.result_file) == bool(a.from_worktree):
        raise Broken("--result-file 과 --from-worktree 중 하나만 준다")
    cmap = None
    if a.component_ids:
        if w["stage"] != "P1":
            raise Broken("--component-ids 는 P1 결과(계획의 컴포넌트 목록)에만 준다")
        cmap = _read_component_map(a.component_ids)
    if a.from_worktree:
        src = os.path.join(b["worktree"], RESULT_DIR, result_file_name(b["id"], w["stage"], w["id"]))
        if not os.path.isfile(src) or os.path.islink(src):
            raise Refused(f"워커 결과 파일이 없다: {src} — 워커 정의 «결과 JSON» 대로 이 자리에 쓴다")
        dst = os.path.join(os.path.dirname(path), result_file_name(b["id"], w["stage"], w["id"]))
        shutil.copyfile(src, dst)
        a.result_file = dst
    res = _read_json(a.result_file) if os.path.isfile(a.result_file) else None
    if res is None:
        raise Refused(f"결과 파일을 못 읽었다: {a.result_file}")
    P = result_problems(res, b, w["stage"], w["id"], cmap)
    if w["stage"] in IMPL_STAGES and isinstance(res, dict) and res.get("head") != head_of(b["worktree"]):
        P.append(f"결과의 head 가 그 워크트리의 지금 HEAD({head_of(b['worktree'])[:9]})가 아니다")
    if P:
        raise Refused(f"⛔ {a.bundle} 결과를 받지 않는다 — {a.result_file}\n   · " + "\n   · ".join(P))
    d["result_file"] = os.path.abspath(a.result_file)
    d["result_digest"] = sha256_file(a.result_file)
    d["collected_at"] = now_iso()
    if cmap is not None:
        d["component_ids"] = cmap
    save(path, r)
    if w["stage"] == "P2":
        eprint(f"✓ [round] {a.bundle} 결과를 받았다({w['id']} P2) — {res['status']} · 커밋 {len(res['commits'])}개")
    elif w["stage"] == "P6":
        eprint(f"✓ [round] {a.bundle} 결과를 받았다({w['id']} P6) — {res['status']} · 고친 GAP {len(res['fixes'])}개 · "
               f"커밋 {len(res['commits'])}개")
    else:
        eprint(f"✓ [round] {a.bundle} 결과를 받았다({w['id']}) — logic {res['p1']['logic']} · ui {res['p1']['ui']}"
               + (f" · 컴포넌트 이름 대응표 {len(cmap)}개" if cmap else ""))
    return 0


def _read_component_map(p):
    """--component-ids 파일 — {결과의 컴포넌트 이름: 새 id} JSON 객체."""
    try:
        m = _read_json(p) if os.path.isfile(p) else None
    except ValueError:
        m = None
    if not isinstance(m, dict):
        raise Broken(f"--component-ids 는 {{결과의 컴포넌트 이름: 새 id}} JSON 객체 파일이다: {p}")
    return m


def plan_output_digests(b):
    """계획 산출물의 내용 지문 — 작업 트리의 변경 전부 + 기존 문서를 그대로 쓴 필수 산출물.
    지운 파일도 «지움» 으로 적는다. 빼면 닫은 뒤에 지운 파일이 지문에 안 드러난다."""
    wt = b["worktree"]
    digests = {}
    for p in changed_paths(wt):
        digests[p] = sha256_file(os.path.join(wt, p)) or DELETED
    for req in _p1(b, "required"):
        if not req.endswith("/") and req not in digests:
            h = sha256_file(os.path.join(wt, req))
            if h:
                digests[req] = h
    return digests


def _digest_value_ok(v):
    return v == DELETED or bool(_SHA256.match(str(v)))


def check_p1_violations(b):
    wt = b["worktree"]
    changed = changed_paths(wt)
    links = [p for p in changed if os.path.islink(os.path.join(wt, p))]
    missing = []
    for req in _p1(b, "required"):
        full = os.path.join(wt, req)
        if req.endswith("/"):
            if not (os.path.isdir(full) and any(files for _, _, files in os.walk(full))):
                missing.append(req)
        elif not os.path.isfile(full):
            missing.append(req)
    return p1_violations(b, branch_of(wt), head_of(wt), changed, links, missing)


def cmd_check_p1(a):
    r = load(round_path(a))
    b = bundle_of(r, a.bundle)
    V = check_p1_violations(b)
    if V:
        raise Refused(f"⛔ {a.bundle} 계획 단계 범위를 벗어났다 — {b['worktree']}\n   · " + "\n   · ".join(V)
                      + "\n   (계획 단계는 커밋하지 않고 p1.write 안에만 쓰고 p1.required 를 다 낸다)")
    eprint(f"✓ [round] {a.bundle} 계획 산출 안이다(변경 {len(changed_paths(b['worktree']))}건)")
    return 0


def cmd_approve_p1(a):
    path = round_path(a)
    r = load(path)
    b = bundle_of(r, a.bundle)
    w = r.get("wave")
    if w and b["id"] in w["bundles"]:
        raise Refused("파동이 아직 열려 있다 — wave close 뒤에 승인을 연결한다")
    _refuse_superseded(b)
    if b.get("p1_approval"):
        raise Refused("계획 승인이 이미 연결돼 있다")
    d = accepted_p1_dispatch(r, b)
    if not d:
        raise Refused("받아들인(accepted) 파동의 계획 결과가 없다 — 거둔 파동의 결과로는 승인을 연결하지 않는다")
    tries = [x for x in _lst(b, "dispatches") if isinstance(x, dict) and x.get("stage") == "P1"]
    if tries[-1] is not d:
        raise Refused(f"이 묶음의 마지막 계획 시도({tries[-1].get('wave')})가 받아들인 결과가 아니다 — 앞 파동({d['wave']})의 "
                      "결과로 승인하면 그 뒤에 하려던 수정(사람 답 반영 등)이 빠진다. 새 파동에서 계획을 이어 가고 닫은 뒤 승인한다")
    if a.component_ids:
        # 옛 형식 결과(설명형 컴포넌트 이름)를 계획 파동을 다시 돌리지 않고 승인하는 길 — 대응표가 결과의 이름 전부를 덮는지
        #   result_problems 가 본다. 회수 때 이미 대응표를 받았으면 같은 것만 받는다(승인 기준이 두 개가 되지 않게)
        cmap = _read_component_map(a.component_ids)
        if d.get("component_ids") is not None and d["component_ids"] != cmap:
            raise Refused("이 결과는 회수할 때 다른 컴포넌트 이름 대응표로 받았다 — 같은 대응표를 주거나 빼고 부른다")
        d = dict(d, component_ids=cmap)
    P = _result_file_problems(r, b, d, "P1")
    res = _read_json(d["result_file"]) if not P else None
    if res is not None and (res["p1"]["logic"] != "pass" or res["p1"]["ui"] != "pass"):
        P.append(f"결과가 아직 미완이다(logic {res['p1']['logic']} · ui {res['p1']['ui']}) — 미완 계획은 승인 단계로 넘기지 않는다")
    P += check_p1_violations(b)
    P += contract_input_problems(r, b)
    digests = plan_output_digests(b)
    closed = d.get("closed_digests")
    if not isinstance(closed, dict):
        P.append(f"{d['wave']} 를 닫을 때 적은 산출물 지문이 없다 — 이 판 전에 닫은 파동이면 새 파동에서 다시 닫는다")
    elif digests != closed:
        diff = sorted(k for k in set(digests) | set(closed) if digests.get(k) != closed.get(k))
        P.append(f"파동을 닫은 뒤 산출물이 바뀌었다({', '.join(diff[:5])}) — 승인은 닫을 때 검사한 내용에만 연결한다. "
                 "고칠 것이 있으면 새 파동에서 고치고 닫는다")
    if P:
        raise Refused("⛔ 계획 승인을 연결하지 않는다\n   · " + "\n   · ".join(P))
    wt = b["worktree"]
    for c in r.get("contracts") or []:
        if c.get("owner") == b["id"]:
            h = sha256_file(os.path.join(wt, c["path"]))
            if not h:
                raise Refused(f"공동 계약 {c['path']} 가 {b['id']} 트리에 없다 — 고정할 수 없다")
            c["digest"] = h[:16]
    cmap = d.get("component_ids")
    names = list(res.get("components") or [])
    b["p1_approval"] = {"by": a.by, "at": a.at, "wave": d["wave"], "dispatch": d["id"],
                        "result_digest": d["result_digest"], "digests": digests,
                        "components": mapped_components(names, cmap)}
    if cmap:
        b["p1_approval"]["component_names"] = {cmap[x]: x for x in names}   # 새 id → 계획서의 이름(사람이 대조할 때)
        live = wave_dispatch(b, d["wave"])
        if live is not None and live.get("component_ids") is None:
            live["component_ids"] = cmap                                    # 받은 결과에도 남긴다(다시 읽을 때 같은 기준)
    save(path, r)
    eprint(f"✓ [round] {a.bundle} 계획 승인을 {d['wave']} 결과·산출물 {len(digests)}개 다이제스트에 연결했다")
    return 0


def cmd_check_scope(a):
    r = load(round_path(a))
    b = bundle_of(r, a.bundle)
    wt = b["worktree"]
    start = (b.get("p2") or {}).get("start_sha")
    if not start:
        raise Refused(f"{a.bundle} 는 아직 P2 로 넘기지 않았다 — check-scope 는 P2 구간을 본다")
    pr = own_paths(wt, b, head_of(wt))          # 재넘김으로 들어온 dev 쪽 변경은 빼고 센다
    V = scope_violations(b, branch_of(wt), pr, changed_paths(wt))
    if V:
        raise Refused(f"⛔ {a.bundle} 묶음 범위를 벗어났다 — {wt}\n   · " + "\n   · ".join(V))
    eprint(f"✓ [round] {a.bundle} 범위 안(PR diff {len(pr)}건)")
    return 0


def cmd_digest(a):
    r = load(round_path(a))
    b = bundle_of(r, a.bundle)
    why = path_problem(a.file)
    if why:
        raise Broken(f"--file {a.file!r}: {why}")
    d = sha256_file(os.path.join(b["worktree"], a.file))
    if d is None:
        raise Refused(f"그 워크트리에 파일이 없다: {a.file}")
    print(d[:16])
    return 0


def cmd_guard(a):
    path = round_path(a)
    r = load(path)
    w = r.get("wave")
    if not w:
        raise Refused("열린 파동이 없다 — 보호 영역 지문은 파동 동안만 있다")
    g = _read_json(guard_path(path))
    if not g or g.get("wave") != w["id"]:
        raise Broken("열린 파동의 지문이 없다")
    D = guard_diff(g["snapshot"], guard_now(r, w["bundles"], w["stage"]), g.get("journal"))
    if D:
        raise Refused("⛔ 보호 영역이 파동을 연 뒤로 바뀌었다\n   · " + "\n   · ".join(D))
    eprint("✓ [round] 보호 영역 그대로")
    return 0



# ---------------------------------------------------------------- P2 검사(구간·영수증·등록부)
def git_show_bytes(wt, rev, path):
    try:
        return git(wt, "show", f"{rev}:{path}")
    except Broken:
        return None


def p2_segments(b, head):
    """넘김 뒤 P2 구간을 재넘김 병합으로 나눈 조각 [(시작, 끝)]. 재넘김 병합 커밋 M 의 첫 부모는 병합 직전 커서(from)라,
    조각 [앞 시작, from] · [M, 다음 from] · … · [마지막 M, head] 의 커밋이 이 묶음이 쓴 커밋 전부다. 병합으로 들어온 dev 쪽
    커밋과 M 자신은 어느 조각에도 없다 — 범위·영수증·커버리지 검사는 이 조각으로 센다(재넘김, 지시서 9)."""
    p2 = b.get("p2") or {}
    start, segs = p2.get("start_sha"), []
    for rh in p2.get("rehandovers") or []:
        segs.append((start, rh["from"]))
        start = rh["merge_commit"]
    segs.append((start, head))
    return [(s, e) for s, e in segs if s and e and s != e]


def own_commit_paths(wt, b, head):
    """이 묶음이 넘김 뒤에 쓴 커밋과 그 커밋이 건드린 경로 — [(sha, {경로})], 오래된 것부터. 조각마다 git log 한 번이다."""
    out = []
    for s, e in p2_segments(b, head):
        raw = git(wt, "log", "--reverse", "--no-renames", "--name-only", "--format=%x01%H", f"{s}..{e}").decode()
        for chunk in raw.split("\x01")[1:]:
            lines = [x for x in chunk.splitlines() if x]
            if lines:
                out.append((lines[0], set(lines[1:])))
    seen, uniq = set(), []
    for sha, ps in out:
        if sha not in seen:
            seen.add(sha)
            uniq.append((sha, ps))
    return uniq


def own_commits(wt, b, head):
    return [sha for sha, _ in own_commit_paths(wt, b, head)]


def own_paths(wt, b, head):
    """이 묶음이 넘김 뒤에 건드린 경로 — 조각마다 range_paths(커밋마다 + 최종 diff)의 합."""
    out = set()
    for s, e in p2_segments(b, head):
        out |= set(range_paths(wt, s, e))
    return sorted(out)


def _last_own_change(own, rel):
    """own(오래된 것부터 [(sha, 경로들)]) 가운데 rel 을 마지막으로 건드린 커밋."""
    for sha, ps in reversed(own):
        if rel in ps:
            return sha
    return None


def array_key(arr):
    """객체 배열의 식별 키 — 원소가 모두 객체이고, 후보 키(JSON_ID_KEYS) 가운데 값이 모두 스칼라(문자열·정수)이며 서로
    겹치지 않는 첫 키. 없으면 None(그 배열은 번호로 본다). 어느 키로 짝지어도 «기존 항목의 값이 그대로인가» 는 그대로
    본다 — 키를 잘못 골라도 바꾼 항목은 «지웠다» 로 드러나니 느슨해지는 쪽은 위치뿐이다."""
    if not arr or not all(isinstance(x, dict) for x in arr):
        return None
    for k in JSON_ID_KEYS:
        vals = [x.get(k) for x in arr]
        if all(isinstance(v, (str, int)) and not isinstance(v, bool) for v in vals) and len(set(vals)) == len(vals):
            return k
    return None


def json_leaves(obj, prefix=()):
    """JSON 의 잎 경로 → (타입, 값). 경로는 (종류, 키) 튜플이다. 문자열로 이어 붙이면 {"a":{"b":…}} 와 {"a/b":…},
    배열 0번과 키 "0" 이 같은 경로가 된다. 빈 객체·빈 배열도 잎으로 세어 지우면 드러나게 하고,
    값에는 타입 이름을 같이 둬 1 과 true 를 같은 값으로 보지 않는다. 식별 키가 있는 객체 배열(array_key)은 번호 대신
    (m, (키, 값)) 으로 짝짓는다 — 등록부 중간에 새 항목을 끼워도 기존 항목의 경로가 그대로다."""
    out = {}
    if isinstance(obj, dict):
        if not obj:
            out[prefix] = ("dict", None)
        for k, v in obj.items():
            out.update(json_leaves(v, prefix + (("k", k),)))
    elif isinstance(obj, list):
        if not obj:
            out[prefix] = ("list", None)
        key = array_key(obj)
        for i, v in enumerate(obj):
            out.update(json_leaves(v, prefix + ((("m", (key, v[key])) if key else ("i", i)),)))
    else:
        out[prefix] = (type(obj).__name__, obj)
    return out


def keyed_order_problems(before, after, path=(), origin=None):
    """식별 키로 짝지은 배열에서 기존 항목끼리의 순서가 그대로인가 — 끼워 넣기는 받고 옮기기는 거부한다(«더하기만»).
    origin(묶음이 혼자 쓰기 전의 같은 자리 값)을 주면 그때도 있던 항목끼리만 순서를 본다. None 이면 기존 항목 전부를,
    _NEW 면(그때는 없던 자리) 순서를 보지 않는다. origin 에서 null 이던 키·빈 배열 아래도 묶음이 채운 자리로 본다.
    식별 키가 없는 배열(번호로 짝짓는 배열) 아래는 origin 을 넘기지 않고 예전처럼 전부 본다."""
    P = []
    if origin is _NEW:
        return P
    if isinstance(before, dict) and isinstance(after, dict):
        for k, v in before.items():
            if k in after:
                if origin is None:
                    sub = None
                elif isinstance(origin, dict) and k in origin and origin[k] is not None:
                    sub = origin[k]
                else:
                    sub = _NEW   # origin 에 그 키가 없거나 값이 null 이었다 — 그 아래는 묶음이 채운 자리다
                P += keyed_order_problems(v, after[k], path + (("k", k),), origin=sub)
    elif isinstance(before, list) and isinstance(after, list):
        kb = array_key(before)
        if kb and array_key(after) == kb:
            amap = {x[kb]: x for x in after}
            bkeys = {x[kb] for x in before}
            omap = None
            if isinstance(origin, list) and not origin:
                omap = {}   # origin 에서 빈 배열이었다 — 지금 항목은 모두 묶음이 넣은 것이다
            elif isinstance(origin, list) and array_key(origin) == kb:
                omap = {x[kb]: x for x in origin}
            keep = (lambda key: key in bkeys) if omap is None else (lambda key: key in bkeys and key in omap)
            if [x[kb] for x in before if x[kb] in amap and keep(x[kb])] != [x[kb] for x in after if keep(x[kb])]:
                P.append(f"{_leaf_name(path)} 의 기존 항목 순서를 바꿨다")
            for x in before:
                if x[kb] in amap:
                    sub = None if omap is None else omap.get(x[kb], _NEW)
                    P += keyed_order_problems(x, amap[x[kb]], path + (("m", (kb, x[kb])),), origin=sub)
        elif not kb:
            for i, (x, y) in enumerate(zip(before, after)):
                P += keyed_order_problems(x, y, path + (("i", i),))
    return P


def _container_kept(path, kind, leaves):
    """시작점의 빈 컨테이너(kind = dict·list)가 HEAD 에서 같은 종류로 남았나 — 비어 있든 채워졌든."""
    if leaves.get(path, (None,))[0] == kind:
        return True
    tags, n = (("k",) if kind == "dict" else ("i", "m")), len(path)
    return any(len(p) > n and p[:n] == path and p[n][0] in tags for p in leaves)


def _leaf_name(path):
    def seg(t, k):
        if t == "k":
            return f"/{k}"
        if t == "m":
            return f"[{k[0]}={k[1]}]"
        return f"[{k}]"
    return "".join(seg(t, k) for t, k in path) or "/"


def registry_files(b, wt, start):
    """shared 가운데 JSON 등록부 — 파일로 적은 .json 과, 폴더로 적었으면 시작점에서 그 폴더 아래 .json 전부
    (폴더로 적은 등록부를 건너뛰면 보존 검사가 통째로 빠진다)."""
    out = []
    for rel in _lst(b, "shared"):
        if rel.endswith("/"):
            names = git(wt, "ls-tree", "-r", "--name-only", "-z", start, "--", rel).decode().split("\0")
            out += [x for x in names if x.lower().endswith(".json")]
        elif rel.lower().endswith(".json"):
            out.append(rel)
    return list(dict.fromkeys(out))


def git_path_exists(wt, rev, path):
    """rev 에 path 가 있나 — True·False, git 이 실패하면 None(판정 불가). 읽기 실패를 «없던 파일» 로 읽으면 검사가 꺼진다."""
    try:
        return bool(git(wt, "ls-tree", "--name-only", rev, "--", path).decode().strip())
    except Broken:
        return None


def registry_origin(b):
    """그 묶음이 혼자 쓰기 시작한 커밋 — 마지막 재넘김의 병합 커밋, 없으면 넘김 뒤 P2 시작점. 넘김 전이면 None.
    이 커밋 뒤로는 그 묶음의 커밋만 쌓이므로, 이 커밋의 등록부에 없던 항목은 그 묶음이 이번 회차에 넣은 것이다."""
    p2 = b.get("p2") or {}
    rhs = p2.get("rehandovers") or []
    return (rhs[-1].get("merge_commit") if rhs else None) or p2.get("start_sha")


def registry_violations(b, wt, start, head):
    """shared 의 JSON 등록부(예: assets/i18n/*.json) — 시작점의 잎이 HEAD 에 모두 남아 있고, 묶음이 혼자 쓰기 전
    (registry_origin)부터 있던 잎은 같은 값인가. 순서 검사도 그때부터 있던 항목끼리만 본다. 같은 묶음이 앞 파동에 넣은 항목을
    뒤 파동에서 제자리(예: id 사전순)로 옮기거나 값을 고치는 것은 받는다. 지우는 것은 거부한다."""
    V = []
    origin = registry_origin(b)
    for rel in registry_files(b, wt, start):
        before = git_show_bytes(wt, start, rel)
        if before is None:
            continue
        after = git_show_bytes(wt, head, rel)
        try:
            jb = json.loads(before.decode("utf-8"))
            ja = json.loads(after.decode("utf-8")) if after is not None else _GONE
        except ValueError:
            V.append(f"등록부를 JSON 으로 못 읽었다: {rel}")
            continue
        jo = None
        if origin and origin != start:
            exists = git_path_exists(wt, origin, rel)
            ob = git_show_bytes(wt, origin, rel) if exists else None
            if exists is False:
                jo = _NEW                       # 묶음이 그 등록부를 새로 만들었다
            elif ob is None:
                jo = None                       # 읽지 못했다 — 예전처럼 전부 본다(검사를 끄지 않는다)
            else:
                try:
                    jo = json.loads(ob.decode("utf-8"))
                except ValueError:
                    jo = None
        V += json_registry_problems(rel, jb, ja, origin=jo)
    return V


_GONE = object()   # 등록부 파일이 HEAD 에 없다
_NEW = object()    # 묶음이 혼자 쓰기 전에는 없던 값 — 그 안의 순서는 묶음 몫이라 보지 않는다


def _bundle_own_leaves(lb, origin):
    """시작점의 잎(lb) 가운데 묶음이 혼자 쓰기 시작한 뒤(origin 뒤)에 스스로 더한 잎 — 그 값은 묶음 몫이라 뒤 파동에서 고쳐도
    받는다(앞 파동이 더한 문구의 글자를 뒤 파동이 고치는 경우다). origin 이 None(읽지 못했다)이면
    하나도 묶음 몫으로 치지 않는다(검사를 끄지 않는다). _NEW(그때 파일이 없었다)면 번호 배열 아래까지 전부 묶음 몫이다. 그 밖에는
    번호로 짝짓는 배열(("i", n))이 낀 경로를 묶음 몫으로 치지 않는다 — 번호는 위치일 뿐이라 «원점에 없던 번호» 가 묶음이 넣은
    항목인지 원점 항목이 밀린 자리인지 가리지 못한다. 잎을 객체로 바꾸면 그 잎이 사라지므로 값 고침이 아니라 지우기로 거부된다."""
    if origin is None:
        return set()
    if origin is _NEW:
        return set(lb)
    lo = json_leaves(origin)
    return {k for k in lb if k not in lo and not any(seg[0] == "i" for seg in k)}


def json_registry_problems(rel, jb, ja, origin=None):
    """등록부 하나의 보존 판정(순수) — 시작점(jb)의 잎이 HEAD(ja)에 같은 값으로 모두 남았고, 식별 키로 짝지은 배열의 기존
    항목 순서가 그대로인가. ja 가 _GONE 이면 파일을 지운 것이다. origin 은 묶음이 혼자 쓰기 전의 등록부다(없으면 None —
    모든 기존 항목의 순서를 본다, _NEW 면 그때 파일이 없었다). 순서 검사는 origin 에도 있던 항목끼리만 본다. 값 검사는
    origin 에 없던 잎(묶음이 스스로 더한 값 — _bundle_own_leaves)을 빼고 본다. 지우기 검사는 origin 과 상관없이 전부 본다."""
    V = []
    lb = json_leaves(jb)
    la = json_leaves(ja) if ja is not _GONE else {}
    moved = keyed_order_problems(jb, ja, origin=origin) if ja is not _GONE else []
    if moved:
        V.append(f"등록부 {rel} 의 {moved[0]} — 새 항목은 끼워 넣기만 하고 기존 항목은 옮기지 않는다")
    # 빈 컨테이너는 같은 종류로 남아 있으면 보존이다 — 그 안을 채우는 것은 더하기라 받는다(R2V-2)
    empties = {k for k, v in lb.items() if v[0] in ("dict", "list") and v[1] is None}
    lost = sorted(_leaf_name(k) for k in lb if (not _container_kept(k, lb[k][0], la) if k in empties else k not in la))
    own = _bundle_own_leaves(lb, origin)
    changed = sorted(_leaf_name(k) for k in lb if k not in empties and k not in own and k in la and la[k] != lb[k])
    if lost:
        V.append(f"등록부 {rel} 의 기존 항목을 지웠다: {lost[:3]}")
    if changed:
        V.append(f"등록부 {rel} 의 기존 값을 바꿨다: {changed[:3]} — 기존 값은 그대로 두고, 덧붙일 설명은 같은 항목에 새 키로 "
                 "더한다(예: 설명 끝에 문장을 붙이지 말고 \"notes_<묶음>\" 같은 키를 더한다)")
    return V


def range_violations(b, wt, start, head):
    """P2 구간(start..head) 검사 — 자손·병합 없음·깨끗한 트리·범위·승인본·심볼릭 링크·등록부. 닫기와 이어받기가 같이 쓴다."""
    V = []
    if branch_of(wt) != b["branch"]:
        V.append(f"워크트리가 {branch_of(wt)!r} 브랜치에 서 있다 — 명세는 {b['branch']}")
    if not is_ancestor(wt, start, head):
        return V + ["HEAD 가 이 구간 시작점의 자손이 아니다(되감기·다른 브랜치·강제 이동)"]
    if git(wt, "rev-list", "--merges", f"{start}..{head}").decode().strip():
        V.append("병합 커밋이 있다 — 워커는 병합하지 않는다(dev 를 들이는 일은 오케스트레이터의 넘김이 한다)")
    if status_entries(wt):
        V.append("작업 트리가 깨끗하지 않다 — 커밋하지 않은 변경이 있다")
    paths = range_paths(wt, start, head)
    for x in touches_ledger(paths):
        V.append(f"진행판을 건드렸다: {x} — 진행판은 오케스트레이터만 쓴다")
    for x in outside(paths, p2_allowed(b)):
        if x not in LEDGER_FILES:
            V.append(f"P2 범위(owns·shared·영수증 폴더) 밖을 고쳤다: {x}")
    approved = set(((b.get("p1_approval") or {}).get("digests") or {}))
    for x in paths:
        if x in approved:
            V.append(f"승인 산출물을 고쳤다: {x} — 바꿔야 하면 ⛔ 로 올려 재승인을 받는다")
    if paths:
        for entry in git(wt, "ls-tree", "-r", "-z", head, "--", *paths).decode().split("\0"):
            if entry.startswith("120000 "):
                V.append(f"심볼릭 링크를 커밋했다: {entry.split(chr(9), 1)[-1]}")
    V += registry_violations(b, wt, start, head)
    return V


def approved_components(b):
    """승인된 컴포넌트 목록 — p1_approval.components, 없으면(첫 판에서 승인한 묶음) 승인 결과 파일에서 해시를 맞춰 읽는다."""
    ap = b.get("p1_approval") or {}
    if ap.get("components") is not None:
        return list(ap["components"])
    d = next((x for x in _lst(b, "dispatches") if x.get("id") == ap.get("dispatch")), None)
    if not d or not d.get("result_file") or sha256_file(d["result_file"]) != ap.get("result_digest"):
        return None
    c = (_read_json(d["result_file"]) or {}).get("components")
    cm = d.get("component_ids")
    if cm:
        c = mapped_components(c, cm) if not component_map_problems(c, cm) else None
    return list(c) if _components_ok(c) else None


def receipt_meta(text):
    """영수증 머리의 첫 ```json 블록."""
    m = re.search(r"```json\s*(\{.*?\})\s*```", text or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except ValueError:
        return None


_ECHO = re.compile(r"component:\s*([a-z0-9][a-z0-9._-]{0,60})\s*[·,;|]?\s*reviewed:\s*([0-9a-f]{12,40})")


def response_echo(text):
    """Codex 원문 첫머리(빈 줄을 뺀 처음 세 줄)의 «component: <id> · reviewed: <sha>» → (id, sha) 또는 (None, None)."""
    for line in [x for x in (text or "").splitlines() if x.strip()][:3]:
        m = _ECHO.search(line)
        if m:
            return m.group(1), m.group(2)
    return None, None


def _commit_paths(wt, sha):
    return {x for x in git(wt, "show", "--no-renames", "--name-only", "--format=", sha).decode().splitlines() if x}


def _receipts_only(paths, rd):
    """그 커밋이 영수증 자리 파일만 바꿨나(빈 커밋 포함) — 구현 변경이 아니다."""
    return bool(rd) and all(p.startswith(rd) for p in paths)


def p6_closed_commits(wt, b, mine):
    """닫은 P6 차례(확정한 HEAD 뒤 ~ complete 로 닫은 HEAD)에 들어온 이 묶음의 커밋. GAP 마다 회귀 테스트로 받았으니 P2 의
    컴포넌트 커버리지에서 뺀다 — P6 수정은 컴포넌트 검토 대신 P5 재감사(격리 검증자)로 확인한다."""
    allc = {sha for sha, _ in mine}
    out = set()
    for rd6 in _lst(b, "p6_rounds"):
        if isinstance(rd6, dict) and rd6.get("closed") and rd6.get("from") != rd6.get("closed"):
            out |= set(range_commits(wt, rd6["from"], rd6["closed"])) & allc
    return out


def receipt_violations(b, res, head):
    """컴포넌트 검토 영수증 — 컴포넌트마다 «구현 커밋 → 격리 검토(옛 영수증은 Codex) → 반영 커밋 → 원문·영수증 커밋» 이 그
    컴포넌트의 커밋에 묶여 있는가. 승인 컴포넌트 집합과 결과 집합, 영수증 메타데이터, 검토 원문 파일(자리·해시·커밋 시점·
    컴포넌트끼리 같은 원문)을 본다. 검토 커밋이 그 컴포넌트의 커밋이 아니면 «구현 전 시작점을 검토했다» 는 빈 영수증이
    통과한다. 영수증 내용의 타당성(지적이 맞았나, 반영이 옳았나)은 검사 밖이다(검증자 몫).
    커밋은 «이 묶음이 넘김 뒤에 쓴 커밋»(p2_segments)으로 센다 — 재넘김으로 들어온 dev 쪽 커밋은 빠진다."""
    V = []
    want = approved_components(b)
    if want is None:
        return ["승인된 컴포넌트 목록을 찾지 못했다(p1_approval.components 나 승인 결과 파일)"]
    comps = res.get("components") or []
    got = [c.get("id") for c in comps]
    if res.get("status") == "complete" and set(got) != set(want):
        V.append(f"complete 인데 컴포넌트 영수증이 승인 목록과 다르다 — 빠짐 {sorted(set(want) - set(got))[:5]} · "
                 f"더함 {sorted(set(got) - set(want))[:5]}")
    elif set(got) - set(want):
        V.append(f"승인 목록에 없는 컴포넌트다: {sorted(set(got) - set(want))[:5]}")
    wt = b["worktree"]
    rd = receipts_dir(b)
    mine = own_commit_paths(wt, b, head)          # [(sha, 경로들)] 오래된 것부터 — 재넘김으로 들어온 dev 쪽 커밋은 없다
    allc = {sha for sha, _ in mine}
    paths_of = dict(mine)
    seen_resp = {}
    for c in comps:
        cid = c.get("id")
        own = [x for x in c.get("commits") or [] if isinstance(x, str)]
        if not own:
            V.append(f"{cid}: 결과의 컴포넌트 커밋(components[].commits)이 비었다 — 구현 커밋과 반영 커밋을 적는다")
        if any(x not in allc for x in own):
            V.append(f"{cid}: 결과의 커밋이 P2 구간 밖이다(이 묶음이 넘김 뒤에 쓴 커밋이 아니다)")
        own = [x for x in own if x in allc]
        rel = c.get("receipt")
        if rel != f"{rd}{cid}.md":
            V.append(f"{cid}: 영수증 자리가 {rd}{cid}.md 가 아니다: {rel}")
            continue
        raw = git_show_bytes(wt, head, rel)
        if raw is None:
            V.append(f"{cid}: 영수증이 커밋돼 있지 않다: {rel}")
            continue
        meta = receipt_meta(raw.decode("utf-8", errors="replace"))
        if not isinstance(meta, dict):
            V.append(f"{cid}: 영수증 머리에 ```json 메타데이터가 없다")
            continue
        if meta.get("component_id") != cid:
            V.append(f"{cid}: 영수증의 component_id({meta.get('component_id')!r})가 다르다")
        rv = meta.get("reviewed_sha")
        if not (isinstance(rv, str) and rv in own):
            V.append(f"{cid}: reviewed_sha 가 그 컴포넌트의 커밋(components[].commits)이 아니다 — 그 컴포넌트를 구현한 "
                     "커밋을 검토자에게 보인다")
            rv = None
        files = meta.get("files")
        if not isinstance(files, list) or not files or not all(isinstance(f, str) for f in files):
            V.append(f"{cid}: 영수증의 files(검토자에게 보인 파일)가 비었거나 경로 문자열 목록이 아니다")
        elif rv:
            touched = set()
            for x in own:
                if is_ancestor(wt, x, rv):
                    touched |= paths_of.get(x, set())
            stray = [f for f in files if f not in touched]
            if stray:
                V.append(f"{cid}: files 의 {stray[0]} 는 그 컴포넌트가 검토 커밋까지 건드린 파일이 아니다 — 그 파일을 "
                         "건드린 커밋(RED 테스트 커밋 등)을 components[].commits 에 더한다")
        applied = meta.get("applied_commits")
        if not isinstance(applied, list) or not all(isinstance(x, str) and x in own for x in applied):
            V.append(f"{cid}: applied_commits 가 그 컴포넌트의 커밋(components[].commits)이 아니다")
            applied = []
        elif rv and any(x == rv or not is_ancestor(wt, rv, x) for x in applied):
            V.append(f"{cid}: 반영 커밋이 검토 커밋 뒤가 아니다 — 피드백을 받은 뒤에 반영한다")
        if rv:
            # 영수증 자리만 바꾼 커밋(원문·영수증 커밋)은 구현이 아니라 «검토 뒤 다른 변경» 으로 세지 않는다. 커버리지 검사도
            #   같은 커밋을 빼고 센다 — 둘이 어긋나 워커가 영수증 커밋을 commits 에 넣으면 컴포넌트마다 거부된다
            late = [x for x in own if x != rv and is_ancestor(wt, rv, x) and x not in applied
                    and not _receipts_only(paths_of.get(x, set()), rd)]
            if late:
                V.append(f"{cid}: 검토 커밋 뒤의 커밋 {late[0][:9]} 가 반영 커밋(applied_commits)이 아니다 — 검토 뒤에 "
                         "다른 변경을 했으면 그 구현을 다시 검토받는다(영수증 자리만 바꾼 커밋은 세지 않는다)")
        if not isinstance(meta.get("unapplied"), list):
            V.append(f"{cid}: unapplied(반영하지 않은 지적과 이유) 목록이 없다 — 없으면 빈 목록으로 적는다")
        # «영수증이 검토·반영 커밋 뒤에 커밋됐나» 는 따로 보지 않는다. 영수증이 그 커밋들의 sha 를 담고 구간에 병합이
        # 없으니(range_violations), 그보다 먼저 만든 영수증은 그 sha 를 알 수 없다. 검토 원문은 sha 를 담지 않으므로
        # 검토 커밋 뒤에 들어왔는지를 아래에서 따로 본다.
        if not _last_own_change(mine, rel):
            V.append(f"{cid}: 영수증을 넣은 커밋을 P2 구간에서 찾지 못했다 — 계획 단계에 있던 파일은 P2 영수증이 아니다")
        resp, rsha = meta.get("response_path"), meta.get("response_sha256")
        names = [f"{rd}{cid}{sfx}" for sfx in RESPONSE_SUFFIXES]
        if resp not in names:
            V.append(f"{cid}: 검토 원문 자리가 {names[0]}(옛 형식의 영수증은 {names[1]})가 아니다: {resp}")
            continue
        body = git_show_bytes(wt, head, resp)
        if body is None:
            V.append(f"{cid}: 검토 원문 파일이 커밋돼 있지 않다: {resp}")
            continue
        if not (isinstance(rsha, str) and _SHA256.match(rsha)):
            V.append(f"{cid}: response_sha256 은 64자 sha256 문자열이다")
        elif hashlib.sha256(body).hexdigest() != rsha:
            V.append(f"{cid}: 검토 원문 파일의 해시가 영수증과 다르다: {resp}")
        elif rsha in seen_resp:
            V.append(f"{cid}: 검토 원문이 {seen_resp[rsha]} 의 원문과 같다 — 컴포넌트마다 따로 받는다")
        else:
            seen_resp[rsha] = cid
        # 원문이 그 검토의 답인지 — 프롬프트가 답 첫 줄에 컴포넌트 id 와 검토 커밋 앞 12자를 그대로 적게 한다.
        # 내용이 같은 정상 답(«지적 없음»)도 이 줄 때문에 서로 다르고, 복사한 원문은 이 줄에서 드러난다.
        ec, es = response_echo(body.decode("utf-8", errors="replace"))
        if rv and not (ec == cid and es and rv.startswith(es)):
            V.append(f"{cid}: 검토 원문에 컴포넌트 id 와 검토 커밋(앞 12자)이 없다 — 프롬프트에서 답 첫 줄에 "
                     "«component: <id> · reviewed: <sha 앞 12자>» 를 그대로 적게 한다")
        # 원문의 **마지막 변경** 이 검토 뒤인가 — 다음 파동에서 다시 검토받으면 원문을 고쳐 다시 커밋한다
        lastc = _last_own_change(mine, resp)
        if not lastc:
            V.append(f"{cid}: 검토 원문을 P2 구간에서 커밋하지 않았다")
        elif rv and (lastc == rv or not is_ancestor(wt, rv, lastc)):
            V.append(f"{cid}: 검토 원문을 검토 커밋 뒤에 커밋하지 않았다 — 구현을 먼저 커밋하고 그 커밋을 검토자에게 보인다")
    # complete 면 영수증 자리 밖을 건드린 커밋은 모두 어느 컴포넌트의 커밋이어야 한다(검토 없이 들어간 구현이 없게).
    # 승인 컴포넌트가 없는 묶음(화면 없는 로직 묶음 등)은 영수증 대상이 없으니 이 규칙도 없다 — 두면 complete 를 영영
    # 못 낸다(R3V-2). 빈 목록 승인 자체는 P1 승인 때 사람이 본다. 닫은 P6 차례의 커밋은 GAP 마다 회귀 테스트로
    # 받았으니 뺀다(p6_closed_commits)
    if res.get("status") == "complete" and want:
        covered = {x for c in comps for x in (c.get("commits") or []) if isinstance(x, str)}
        p6done = p6_closed_commits(wt, b, mine)
        # 이번 파동만 보면 앞 파동(wip·blocked·이어받기)에 검토 없이 들어간 구현이 결과 전용 파동으로 빠진다
        for x, ps in mine:
            if x not in covered and x not in p6done:
                outside_rd = [p for p in sorted(ps) if not (rd and p.startswith(rd))]
                if outside_rd:
                    V.append(f"complete 인데 어느 컴포넌트에도 속하지 않은 커밋 {x[:9]} 가 영수증 자리 밖({outside_rd[0]})을 "
                             "고쳤다 — 그 커밋을 컴포넌트의 commits 에 넣고 검토받는다")
                    break
    return V


def fix_violations(b, res, head):
    """P6 결과 — 확정 GAP 마다 이 차례(확정한 HEAD 뒤)의 커밋과 회귀 테스트가 있는가. 회귀 테스트는 HEAD 에 있는
    test/…_test.dart 이고 @Tags(['regression']) 가 붙어 있으며 그 GAP 의 커밋이 건드린 파일이어야 한다(실패 먼저 쓴 흔적).
    고친 것이 옳은지·테스트가 그 경로를 정말 잠그는지는 검사 밖이다(P5 재감사의 격리 검증자 몫)."""
    cur = open_p6_round(b)
    if not cur:
        return ["열린 P6 차례(확정 GAP 목록)가 없다 — dbr p6-gaps 로 적은 뒤 연다"]
    V = []
    gaps = list(cur.get("gaps") or [])
    fixes = [f for f in (res.get("fixes") or []) if isinstance(f, dict)]
    ids = [f.get("id") for f in fixes]
    if res.get("status") == "complete" and set(ids) != set(gaps):
        V.append(f"complete 인데 고친 GAP 이 확정 목록과 다르다 — 빠짐 {sorted(set(gaps) - set(ids))[:5]} · "
                 f"더함 {sorted(set(map(str, ids)) - set(gaps))[:5]}")
    elif set(map(str, ids)) - set(gaps):
        V.append(f"확정 목록에 없는 GAP 이다: {sorted(set(map(str, ids)) - set(gaps))[:5]}")
    wt = b["worktree"]
    mine = own_commit_paths(wt, b, head)
    paths_of = dict(mine)
    window = [sha for sha, _ in mine if sha != cur["from"] and is_ancestor(wt, cur["from"], sha)]
    wset = set(window)
    for f in fixes:
        fid = f.get("id")
        cs = [x for x in f.get("commits") or [] if isinstance(x, str)]
        if not cs:
            V.append(f"{fid}: 고친 커밋(commits)이 비었다")
        stray = [x for x in cs if x not in wset]
        if stray:
            V.append(f"{fid}: 커밋 {stray[0][:9]} 가 이 P6 차례(확정한 HEAD {cur['from'][:9]} 뒤)의 이 묶음 커밋이 아니다")
        touched = set()
        for x in cs:
            touched |= paths_of.get(x, set())
        tests = [t for t in f.get("tests") or [] if isinstance(t, str) and t.strip()]
        if not tests:
            V.append(f"{fid}: 회귀 테스트(tests)가 없다 — GAP 마다 실패 먼저 쓴 회귀 테스트로 잠근다")
        for t in tests:
            p = t.strip().split(":", 1)[0]             # «파일:줄» 도 받는다
            if not (p.startswith(TEST_ROOT) and p.endswith("_test.dart")) or path_problem(p):
                V.append(f"{fid}: {t} 는 테스트 파일({TEST_ROOT}…_test.dart)이 아니다")
                continue
            body = git_show_bytes(wt, head, p)
            if body is None:
                V.append(f"{fid}: 회귀 테스트 {p} 가 HEAD 에 없다")
                continue
            if not _REGRESSION_TAG.search(body.decode("utf-8", errors="replace")):
                V.append(f"{fid}: {p} 에 @Tags(['regression']) 가 없다 — 회귀 테스트로 표시한다")
            if p not in touched:
                V.append(f"{fid}: {p} 를 그 GAP 의 커밋이 건드리지 않았다 — 회귀 테스트를 더하거나 고친 커밋을 commits 에 넣는다")
    # complete 면 이 차례의 커밋이 모두 어느 GAP 에 속해야 한다 — 확정 목록 밖 수정이 섞이지 않게(영수증 자리만 건드린 커밋은 뺀다)
    if res.get("status") == "complete":
        covered = {x for f in fixes for x in (f.get("commits") or []) if isinstance(x, str)}
        rd = receipts_dir(b)
        for x in window:
            if x not in covered:
                outside_rd = [p for p in sorted(paths_of.get(x, set())) if not (rd and p.startswith(rd))]
                if outside_rd:
                    V.append(f"complete 인데 어느 GAP 에도 속하지 않은 커밋 {x[:9]} 가 {outside_rd[0]} 를 고쳤다 — 그 커밋을 "
                             "고친 GAP 의 commits 에 넣거나, 확정 목록 밖 수정이면 빼고 notes 에 새 작업 후보로 적는다")
                    break
    return V


def check_p2_violations(r, b, d, res, head=None, stage="P2"):
    """구현 단계(P2·P6) 닫기 — 구간 검사(range_violations)·결과의 head·commits 에 더해 P2 는 컴포넌트 영수증, P6 은 확정
    GAP 마다의 수정·회귀 테스트. head 는 닫기가 한 번 읽어 넘긴다(검사한 HEAD 를 커서로 쓴다)."""
    wt = b["worktree"]
    start = d.get("start_sha")
    head = head or head_of(wt)
    if not start:
        return ["디스패치에 시작점(start_sha)이 없다"]
    V = range_violations(b, wt, start, head)
    if any("자손이 아니다" in v for v in V):
        return V
    commits = range_commits(wt, start, head)
    if isinstance(res, dict):
        if res.get("head") != head:
            V.append(f"결과의 head 가 지금 HEAD({head[:9]})가 아니다")
        if res.get("commits") != commits:
            V.append(f"결과의 commits 가 실제 커밋 목록({len(commits)}개, 오래된 것부터)과 다르다")
    if stage == "P6":
        return V + (fix_violations(b, res, head) if isinstance(res, dict) else [])
    if isinstance(res, dict):
        if isinstance(res.get("components"), list):
            V += receipt_violations(b, res, head)
    return V


def latest_p2(r, b):
    """이 묶음의 마지막 구현 시도(P2·P6)와, 그것을 받아들였으면 그 결과(해시 확인). 파동을 일부만 닫았으면 그 파동이 아직
    열려 있어도 이 묶음의 결과는 받아들인 것이다(dispatch_accepted)."""
    tries = [x for x in _lst(b, "dispatches") if isinstance(x, dict) and x.get("stage") in IMPL_STAGES]
    if not tries:
        return None, None
    d = tries[-1]
    if not dispatch_accepted(r, d) or not d.get("result_file"):
        return d, None
    if sha256_file(d["result_file"]) != d.get("result_digest"):
        return d, None
    return d, _read_json(d["result_file"])


def _no_open_wave_for(r, b):
    w = r.get("wave")
    if w and b["id"] in w["bundles"]:
        raise Refused(f"{b['id']} 가 든 파동 {w['id']} 이 열려 있다 — 파동 밖에서 한다")


def _push(wt, branch, head):
    pr = subprocess.run(["git", "-C", wt, "push", "-q", "origin", f"HEAD:refs/heads/{branch}"], capture_output=True)
    if pr.returncode != 0:
        raise Refused(f"push 실패: {pr.stderr.decode(errors='replace').strip()[:200]} — 원인을 고친 뒤 다시 부른다")
    if ls_remote(wt, branch) != head:
        raise Refused("push 뒤 원격 브랜치가 HEAD 와 다르다")


def cmd_handover(a):
    path = round_path(a)
    r = load(path)
    a.merge_ref = a.merge_ref or r["base"]["ref"]   # 안 주면 회차 base(통합 브랜치)
    b = bundle_of(r, a.bundle)
    w = r.get("wave")
    if w and b["id"] in w["bundles"]:
        # 이 묶음이 든 파동만 막는다 — 일부 닫기로 먼저 닫은 묶음은 남은 묶음이 일하는 동안에도 넘길 수 있다. 넘김은 회차
        #   트리를 바꾸지 않는다(하네스 판이 다르면 ⑤ 에서 거부되고, 회차 트리에 dev 를 들이는 일은 파동이 다 닫힌 뒤에 한다)
        raise Refused(f"{b['id']} 가 든 파동 {w['id']} 이 열려 있다 — 넘김은 파동 밖에서 한다(묶음 브랜치가 움직인다)")
    if b.get("merged"):
        raise Refused(f"{b['id']} 는 이미 dev 에 머지됐다 — 후속 작업은 새 묶음으로 세운다")
    _refuse_superseded(b)
    ap = b.get("p1_approval")
    if not ap:
        raise Refused(f"{b['id']} 의 계획 승인이 없다 — approve-p1 부터")
    o = r["orchestrator"]
    mod = _load_dlp(o["tree"])
    t = _ledger_track(mod.load_state(o["dlp_state"]), b["track"])
    rev = mod.rev_of(t) if t else None
    if rev is None or mod.approved_state(rev) != "yes":
        raise Refused(f"진행판에서 {b['track']} {b['rev']} 이 승인(yes)되지 않았다 — dlp approve 부터")
    wt = b["worktree"]
    if branch_of(wt) != b["branch"]:
        raise Refused(f"워크트리가 {branch_of(wt)!r} 브랜치에 서 있다 — 명세는 {b['branch']}")
    p2 = b.get("p2") or {}
    if p2.get("start_sha"):
        raise Refused(f"{b['id']} 는 이미 넘겼다(P2 시작 {p2['start_sha'][:9]}) — P2 파동을 연다")
    rd = a.receipts or p2.get("receipts") or receipts_default(b)
    if not rd:
        raise Refused("영수증 자리를 정할 계획서(…/plan.md)가 필수 산출물에 하나가 아니다 — --receipts 로 준다")
    if path_problem(rd) or not rd.endswith("/"):
        raise Broken(f"--receipts 는 «/» 로 끝나는 레포 상대 폴더다: {rd}")
    if not within(rd, _p1(b, "write")):
        raise Refused(f"영수증 자리 {rd} 가 이 묶음 계획 산출 경로(p1.write) 밖이다")
    clash = receipts_conflict(r, b, rd)
    if clash:
        raise Refused(f"영수증 자리 {rd} 가 앞 판 {clash[0]} 의 영수증 자리({clash[1]})와 겹친다 — 이어 가는 묶음은 다른 폴더를 "
                      "쓴다(--receipts 로 준다)")
    # ① 병합할 커밋을 sha 로 고정한다(재개면 그대로 쓴다 — 그사이 ref 가 움직여도 같은 판을 들인다)
    if not p2.get("merge_sha"):
        sha = git_ok(wt, "rev-parse", "--verify", "-q", f"{a.merge_ref}^{{commit}}")
        if not sha:
            raise Refused(f"{a.merge_ref} 를 못 찾았다 — git fetch 부터")
        # 병합할 dev 는 여기서 한 번 고정되고 넘긴 뒤에는 다시 들일 길이 없다. 구현 의존 묶음의 머지가 그 dev 에
        # 없으면 이 묶음은 영영 의존 코드 없이 P2 를 열 수 없다(검증 V2-3·V3-4) — 고정하기 전에 막는다.
        for dep in _lst(b, "impl_depends"):
            mg = bundle_of(r, dep).get("merged")
            if not mg:
                raise Refused(f"구현 의존 {dep} 가 아직 dev 에 머지되지 않았다 — 넘김은 병합할 dev 를 처음 부를 때 고정한다. "
                              f"{dep} 를 머지하고 dbr set --bundle {dep} --merged-pr … --merged-commit … 을 적은 뒤 넘긴다")
            if not is_ancestor(wt, mg["merge_commit"], sha):
                raise Refused(f"{a.merge_ref}({sha[:9]})에 구현 의존 {dep} 의 머지 커밋이 없다 — git fetch 뒤 넘긴다")
        p2 = {"merge_ref": a.merge_ref, "merge_sha": sha, "receipts": rd, "at": now_iso()}
        b["p2"] = p2
        save(path, r)
        eprint(f"  병합 대상 고정: {a.merge_ref} @ {sha[:9]}")
    # ② 승인본만 커밋한다(재개면 건너뛴다)
    if not p2.get("approved_commit"):
        if head_of(wt) != b["base_sha"]:
            raise Refused("HEAD 가 기준 커밋이 아니다 — 승인본 커밋을 시작할 수 없다(사람과 정한다)")
        if plan_output_digests(b) != ap["digests"]:
            raise Refused("승인 뒤 계획 산출물이 바뀌었다 — 승인본만 커밋한다(새 파동에서 고치고 다시 승인받는다)")
        changed = changed_paths(wt)
        extra = [x for x in changed if x not in ap["digests"]]
        if extra:
            raise Refused(f"승인 밖 변경이 있다: {extra[:3]}")
        if changed:
            git(wt, "add", "-A", "--", *changed)
            git(wt, "commit", "-q", "-m", f"docs({b['feature']}): {b['track']} {b['rev']} 계획 승인본(P1 {ap['wave']})\n\n"
                f"승인 {ap['by']} {ap['at']} · 결과 다이제스트 {ap['result_digest'][:16]} · develop-batch handover")
        if status_entries(wt):
            raise Broken("승인본 커밋 뒤에도 작업 트리가 깨끗하지 않다")
        ac = head_of(wt)
        got = {x for x in git(wt, "diff", "--no-renames", "--name-only", "-z", b["base_sha"], ac).decode().split("\0") if x}
        if got != set(changed):
            raise Broken(f"승인본 커밋의 변경 경로가 승인 산출물과 다르다: {sorted(got ^ set(changed))[:3]}")
        p2["approved_commit"] = ac
        save(path, r)
        eprint(f"  승인본 커밋: {ac[:9]}")
    # ③ 고정한 커밋을 병합한다(이미 들어 있으면 건너뛴다). 재개면 HEAD 가 그 병합 커밋이어야 한다
    ac, ms = p2["approved_commit"], p2["merge_sha"]
    head = head_of(wt)
    if head == ac:
        if not is_ancestor(wt, ms, ac):
            mp = subprocess.run(["git", "-C", wt, "merge", "--no-ff", "--no-edit", "-m",
                                 f"Merge {p2['merge_ref']}@{ms[:9]} into {b['branch']} (develop-batch handover)", ms],
                                capture_output=True)
            if mp.returncode != 0:
                subprocess.run(["git", "-C", wt, "merge", "--abort"], capture_output=True)
                raise Refused(f"병합 충돌 — {p2['merge_ref']}@{ms[:9]} 을 들이지 못해 되돌렸다. 사람과 정한다")
    elif git(wt, "rev-list", "--parents", "-n", "1", head).decode().split()[1:] != [ac, ms]:
        raise Refused("HEAD 가 승인본 커밋도, 그 병합 커밋도 아니다 — 넘김을 이어 갈 수 없다(사람과 정한다)")
    head = head_of(wt)
    if status_entries(wt):
        raise Broken("병합 뒤 작업 트리가 깨끗하지 않다")
    # ④ 병합이 승인본을 바꾸지 않았는가(충돌 없는 병합도 바꿀 수 있다)
    for rel, dg in ap["digests"].items():
        if (sha256_file(os.path.join(wt, rel)) or DELETED) != dg:
            raise Refused(f"병합이 승인본을 바꿨다: {rel} — 승인 계약이 dev 와 부딪힌다(사람과 정한다)")
    # ⑤ 묶음 트리의 하네스 판이 회차 트리와 같은가(오케스트레이터가 같은 dev 를 회차 트리에 먼저 들였는가)
    harness = harness_hashes(wt)
    orch = harness_hashes(o["tree"])
    if not _harness_ok(harness) or harness != orch:
        raise Refused("묶음 트리의 하네스 판이 회차 트리와 다르다 — 회차 트리에도 같은 dev 를 들인 뒤 넘긴다")
    # ⑥ 원격에 올린다(다음 파동은 «원격 == 로컬» 에서 연다)
    _push(wt, b["branch"], head)
    p2.update({"start_sha": head, "cursor": head, "pushed_head": head, "handed_at": now_iso()})
    b["harness"] = harness
    save(path, r)
    eprint(f"✓ [round] {b['id']} 넘김 — 승인본 {ac[:9]} · {p2['merge_ref']}@{ms[:9]} 병합 · P2 시작 {head[:9]} · 영수증 {rd}")
    return 0


def cmd_p2_adopt(a):
    path = round_path(a)
    r = load(path)
    b = bundle_of(r, a.bundle)
    _no_open_wave_for(r, b)
    _refuse_superseded(b)
    if not (a.why or "").strip():
        raise Broken("p2-adopt 는 --why 가 필요하다")
    p2 = b.get("p2") or {}
    if not p2.get("start_sha"):
        raise Refused("넘김 전이다")
    if p2.get("rehandover_pending"):
        raise Refused("재넘김이 끝나지 않았다 — 병합 커밋은 p2-adopt 가 아니라 dbr rehandover 로 마치거나 --abandon 으로 거둔다")
    wt = b["worktree"]
    start, head = p2_cursor(b), head_of(wt)
    if head == start:
        raise Refused("받을 커밋이 없다 — HEAD 가 이미 시작점이다")
    V = range_violations(b, wt, start, head)
    if V:
        raise Refused("⛔ 남은 커밋을 받지 않는다\n   · " + "\n   · ".join(V))
    _push(wt, b["branch"], head)
    p2.setdefault("adopted", []).append({"from": start, "to": head, "why": a.why, "at": now_iso()})
    p2["cursor"] = head
    p2["pushed_head"] = head
    save(path, r)
    eprint(f"✓ [round] {b['id']} 남은 커밋 {len(range_commits(wt, start, head))}개를 받았다 — 다음 구현 파동(P2·P6)은 {head[:9]} 에서 연다")
    return 0


def cmd_push(a):
    path = round_path(a)
    r = load(path)
    b = bundle_of(r, a.bundle)
    _no_open_wave_for(r, b)
    _refuse_superseded(b)
    d, res = latest_p2(r, b)
    if not res:
        raise Refused("마지막 구현 시도(P2·P6)가 받아들인(accepted) 결과가 아니다 — 거둔 파동이나 받지 않은 결과의 커밋은 "
                      "올리지 않는다(남은 커밋은 p2-adopt 로 검사해 받는다)")
    wt = b["worktree"]
    head = head_of(wt)
    if head != d.get("closed_head") or head != res.get("head") or head != p2_cursor(b):
        raise Refused("HEAD 가 받아들인 결과의 head 가 아니다 — 파동을 닫은 뒤 트리가 움직였다")
    if status_entries(wt) or branch_of(wt) != b["branch"]:
        raise Refused("작업 트리가 깨끗하지 않거나 브랜치가 다르다")
    _push(wt, b["branch"], head)
    b["p2"]["pushed_head"] = head
    save(path, r)
    if res.get("status") == "complete":
        eprint(f"✓ [round] {b['id']} {head[:9]} 를 원격에 올렸다 — 게이트: ci.batch 가 있으면 그것으로, 없으면 dbr gate-run --bundle {b['id']}")
    else:
        eprint(f"✓ [round] {b['id']} {head[:9]} 를 원격에 올렸다 — {res.get('status')} 라 게이트로 넘기지 않는다. 다음 "
               f"{d.get('stage')} 파동을 이 자리에서 연다(미완 결과의 커밋을 안 올리면 다음 파동·이어받기·push 가 모두 막힌다 — "
               "Codex 검토 지적)")
    return 0


def gate_check_problems(r, b):
    P = []
    sp = superseded_problem(b)
    if sp:
        return [sp]
    w = r.get("wave")
    if w and b["id"] in w["bundles"]:
        return [f"{b['id']} 가 든 파동 {w['id']} 이 열려 있다"]
    d, res = latest_p2(r, b)
    if not res or res.get("status") != "complete":
        return ["마지막 구현 시도(P2·P6)가 받아들인 complete 결과가 아니다"]
    wt = b["worktree"]
    head = head_of(wt)
    want = {"결과 head": res.get("head"), "닫을 때 HEAD": d.get("closed_head"), "올린 HEAD": (b.get("p2") or {}).get("pushed_head")}
    for k, v in want.items():
        if v != head:
            P.append(f"{k}({str(v)[:9]})가 지금 HEAD({head[:9]})와 다르다")
    remote = ls_remote(wt, b["branch"])
    if remote is None:
        P.append("원격 브랜치를 조회하지 못했다")
    elif remote != head:
        P.append(f"원격 브랜치({(remote or '없음')[:9]})가 HEAD 와 다르다 — dbr push 부터")
    if status_entries(wt):
        P.append("작업 트리가 깨끗하지 않다")
    if branch_of(wt) != b["branch"]:
        P.append("브랜치가 다르다")
    return P


def cmd_gate_check(a):
    r = load(round_path(a))
    b = bundle_of(r, a.bundle)
    P = gate_check_problems(r, b)
    if P:
        raise Refused(f"⛔ {b['id']} 에 게이트를 걸지 않는다\n   · " + "\n   · ".join(P))
    d, _res = latest_p2(r, b)
    print(head_of(b["worktree"]))
    print(d.get("stage") or "P2")          # 둘째 줄 = 그 HEAD 를 낸 단계(게이트 도구가 진행판 기록 안내를 고른다)
    eprint(f"✓ [round] {b['id']} 게이트를 걸어도 된다(결과·로컬·원격 HEAD 일치 — {d.get('stage')} 결과)")
    return 0


# ---------------------------------------------------------------- 3판 명령 — 재넘김 · P6 확정 GAP · 진행판 쓰기 · 워커 유실 보관
def cmd_rehandover(a):
    """P2 도중 dev 를 다시 받는다(재넘김). 넘김과 같은 축으로 조건을 본다 — 이 묶음이 든 파동이 닫혀 있고, HEAD == 커서,
    깨끗한 트리, 원격 == HEAD, 구현 의존 묶음의 머지 커밋이 들일 dev 에 들어 있다. 들일 dev 를 sha 로 고정하고(재개해도
    같은 판을 들인다) --no-ff 로 병합한다. 충돌이면 되돌리고 사람에게 올린다(자동으로 풀지 않는다). 병합이 승인본을
    바꾸지 않았는지, 병합 뒤 등록부가 JSON 인지, 묶음 트리의 하네스 판이 회차 트리와 같은지 본 뒤 push 하고, 병합 커밋을
    커서로 삼아 기록을 남긴다. 그 병합으로 들어온 dev 쪽 커밋은 범위·영수증·커버리지 검사가 빼고 센다(p2_segments)."""
    path = round_path(a)
    r = load(path)
    a.merge_ref = a.merge_ref or r["base"]["ref"]   # 안 주면 회차 base(통합 브랜치)
    b = bundle_of(r, a.bundle)
    w = r.get("wave")
    if w and b["id"] in w["bundles"]:
        raise Refused(f"{b['id']} 가 든 파동 {w['id']} 이 열려 있다 — 재넘김은 그 묶음을 닫은 뒤에 한다(워커가 커밋하는 중이다)")
    if b.get("merged"):
        raise Refused(f"{b['id']} 는 이미 dev 에 머지됐다 — 재넘김할 일이 없다")
    _refuse_superseded(b)
    p2 = b.get("p2") or {}
    if not p2.get("start_sha"):
        raise Refused(f"{b['id']} 는 아직 넘기지 않았다 — 처음에는 dbr handover 로 넘긴다")
    wt = b["worktree"]
    if branch_of(wt) != b["branch"]:
        raise Refused(f"워크트리가 {branch_of(wt)!r} 브랜치에 서 있다 — 명세는 {b['branch']}")
    pend = p2.get("rehandover_pending")
    if a.abandon:
        if not pend:
            raise Refused("거둘 재넘김이 없다")
        if head_of(wt) != pend["from"] or status_entries(wt):
            raise Refused(f"HEAD 가 재넘김 전 커서({pend['from'][:9]})가 아니거나 작업 트리가 깨끗하지 않다 — 브랜치를 그 커서로 "
                          "되돌린 뒤(사람이 한다 — 이 스크립트는 브랜치를 되돌리지 않는다) 다시 부른다")
        p2.pop("rehandover_pending")
        save(path, r)
        eprint(f"✓ [round] {b['id']} 재넘김을 거뒀다 — 커서 {pend['from'][:9]} 그대로")
        return 0
    if pend is None:
        cursor, head = p2_cursor(b), head_of(wt)
        P = []
        if head != cursor:
            P.append(f"HEAD({head[:9]})가 커서({cursor[:9]})가 아니다 — 받지 않은 커밋이 있다(파동을 닫거나 p2-adopt 로 받은 뒤)")
        if status_entries(wt):
            P.append("작업 트리가 깨끗하지 않다")
        remote = ls_remote(wt, b["branch"])
        if remote is None:
            P.append("원격 브랜치를 조회하지 못했다 — «같다» 로 치지 않는다")
        elif remote != head:
            P.append(f"원격 브랜치({(remote or '없음')[:9]})가 HEAD 와 다르다 — dbr push 부터")
        sha = git_ok(wt, "rev-parse", "--verify", "-q", f"{a.merge_ref}^{{commit}}")
        base_ref = r["base"]["ref"]
        if not sha:
            P.append(f"{a.merge_ref} 를 못 찾았다 — git fetch 부터")
        elif is_ancestor(wt, sha, head):
            P.append(f"{a.merge_ref}({sha[:9]})가 이미 이 묶음에 들어 있다 — 받을 dev 가 없다")
        elif not is_ancestor(wt, sha, base_ref):
            # 병합으로 들어온 쪽 커밋은 범위·영수증·커버리지 검사에서 빠진다. 회차 base(dev) 밖 커밋을 들이면 검토 안 된
            #   커밋이 검사 없이 이 묶음에 섞인다 — dev 에 들어간 커밋만 받는다
            P.append(f"{a.merge_ref}({sha[:9]})가 회차 base({base_ref})에 없다 — 재넘김은 dev 에 머지된 커밋만 들인다"
                     "(git fetch 뒤 dev 를 준다)")
        ids = {x.get("id") for x in r.get("bundles") or []}
        for dep in dict.fromkeys(_lst(b, "impl_depends") + list(a.depends or [])):
            if dep == b["id"] or dep not in ids:
                P.append(f"구현 의존 {dep} 는 이 회차의 다른 묶음이 아니다")
                continue
            mg = bundle_of(r, dep).get("merged")
            if not mg:
                P.append(f"구현 의존 {dep} 가 아직 dev 에 머지되지 않았다 — 머지하고 dbr set --bundle {dep} --merged-pr … "
                         "--merged-commit … 을 적은 뒤 부른다")
            elif sha and not is_ancestor(wt, mg["merge_commit"], sha):
                P.append(f"{a.merge_ref}({sha[:9]})에 구현 의존 {dep} 의 머지 커밋이 없다 — git fetch 뒤 부른다")
        if P:
            raise Refused(f"⛔ {b['id']} 재넘김을 하지 않는다\n   · " + "\n   · ".join(P))
        pend = {"from": head, "merge_ref": a.merge_ref, "merge_sha": sha,
                "depends": [x for x in dict.fromkeys(a.depends or []) if x not in _lst(b, "impl_depends")], "at": now_iso()}
        p2["rehandover_pending"] = pend
        save(path, r)                                  # 들일 dev 를 먼저 고정한다 — 도중에 끊겨도 같은 판으로 잇는다
        eprint(f"  들일 dev 고정: {a.merge_ref} @ {sha[:9]}")
    elif a.depends and set(a.depends) - set(pend.get("depends") or []) - set(_lst(b, "impl_depends")):
        raise Refused("재넘김을 잇는 중이다 — 처음 부를 때 준 --depends 를 바꾸지 않는다(바꾸려면 --abandon 뒤 다시)")
    ms, frm = pend["merge_sha"], pend["from"]
    head = head_of(wt)
    if head == frm:
        if status_entries(wt):
            raise Refused("작업 트리가 깨끗하지 않다 — 병합을 시작하지 않는다")
        mp = subprocess.run(["git", "-C", wt, "merge", "--no-ff", "--no-edit", "-m",
                             f"Merge {pend['merge_ref']}@{ms[:9]} into {b['branch']} (develop-batch rehandover)", ms],
                            capture_output=True)
        if mp.returncode != 0:
            conflicts = [x for x in (git_ok(wt, "diff", "--name-only", "--diff-filter=U") or "").splitlines() if x]
            subprocess.run(["git", "-C", wt, "merge", "--abort"], capture_output=True)
            p2.pop("rehandover_pending", None)
            save(path, r)
            raise Refused(f"⛔ 병합 충돌 — {pend['merge_ref']}@{ms[:9]} 을 들이지 못해 되돌렸다(자동으로 풀지 않는다). 사람과 정한다 "
                          f"— 충돌 경로 {conflicts[:5] or '(git 이 알려 주지 않았다)'}")
        head = head_of(wt)
    elif git(wt, "rev-list", "--parents", "-n", "1", head).decode().split()[1:] != [frm, ms]:
        raise Refused("HEAD 가 재넘김 전 커서도 그 병합 커밋도 아니다 — 사람과 정한다(거두려면 브랜치를 커서로 되돌린 뒤 --abandon)")
    if status_entries(wt):
        raise Broken("병합 뒤 작업 트리가 깨끗하지 않다")
    P = []
    for rel, dg in ((b.get("p1_approval") or {}).get("digests") or {}).items():
        if (sha256_file(os.path.join(wt, rel)) or DELETED) != dg:
            P.append(f"병합이 승인본을 바꿨다: {rel} — 승인 계약이 dev 와 부딪힌다(사람과 정한다)")
    for rel in registry_files(b, wt, head):
        body = git_show_bytes(wt, head, rel)
        try:
            if body is not None:
                json.loads(body.decode("utf-8"))
        except ValueError:
            P.append(f"병합 뒤 등록부가 JSON 이 아니다: {rel} — 글자 단위 병합이 등록부를 깨뜨렸다(사람과 정한다)")
    harness = harness_hashes(wt)
    orch = harness_hashes(r["orchestrator"]["tree"])
    if not _harness_ok(harness) or harness != orch:
        P.append("묶음 트리의 하네스 판이 회차 트리와 다르다 — 회차 트리에도 같은 dev 를 들인 뒤(파동이 다 닫혔을 때) 다시 부른다")
    if P:
        raise Refused("⛔ 재넘김을 마치지 않는다(병합은 그대로 두었다 — 원인을 고친 뒤 같은 명령으로 잇거나, 브랜치를 커서로 "
                      "되돌린 뒤 --abandon)\n   · " + "\n   · ".join(P))
    _push(wt, b["branch"], head)
    p2.setdefault("rehandovers", []).append({"from": frm, "merge_ref": pend["merge_ref"], "merge_sha": ms,
                                             "merge_commit": head, "at": now_iso()})
    p2["cursor"] = head
    p2["pushed_head"] = head
    p2.pop("rehandover_pending", None)
    b["harness"] = harness
    for dep in pend.get("depends") or []:
        if dep not in b["impl_depends"]:
            b["impl_depends"].append(dep)
    save(path, r)
    eprint(f"✓ [round] {b['id']} 재넘김 — {pend['merge_ref']}@{ms[:9]} 병합 {head[:9]} · 다음 구현 파동은 여기서 연다. 이 병합으로 "
           "들어온 dev 쪽 커밋은 범위·영수증·커버리지 검사에서 빠진다. 게이트는 다음 파동의 complete 결과로 건다")
    return 0


def cmd_p6_gaps(a):
    """P5 감사가 확정한 GAP 을 P6 파동이 닫을 목록으로 고정한다. 그 HEAD 가 게이트를 걸 수 있는 HEAD(gate-check — 받아들인
    complete 결과·로컬·올린 HEAD·원격 일치)이고, 진행판 route 가 그 묶음의 갭 수정(feature-gap-fix)을 가리키고,
    counts.open_gaps 가 목록의 수와 같고 needs_sim 이 0 일 때만 적는다."""
    path = round_path(a)
    r = load(path)
    b = bundle_of(r, a.bundle)
    if b.get("merged"):
        raise Refused(f"{b['id']} 는 이미 dev 에 머지됐다")
    _refuse_superseded(b)
    if a.reopen:
        return _p6_reopen(path, r, b, a)
    gaps = list(a.gap or [])
    if not gaps or len(set(gaps)) != len(gaps) or not all(_GAP_ID.match(x) for x in gaps):
        raise Broken("--gap 은 겹치지 않는 GAP id(영문자로 시작, 예: G1)를 하나 이상 준다")
    src = os.path.abspath(a.source or "")
    if not a.source or not os.path.isfile(src):
        raise Broken(f"--source 는 P5 감사 집계 파일이다(확정 GAP 의 근거): {a.source!r}")
    P = gate_check_problems(r, b) + _p6_ledger_problems(r, b, gaps)
    if P:
        raise Refused(f"⛔ {b['id']} 확정 GAP 을 고정하지 않는다\n   · " + "\n   · ".join(P))
    head = head_of(b["worktree"])
    rounds = b.setdefault("p6_rounds", [])
    if rounds and not rounds[-1].get("closed") and not rounds[-1].get("superseded"):
        # 열린 차례를 새 목록으로 바꾼다 — gate-check 가 통과했으니 마지막 구현 시도는 complete 이고, 그 차례에는 P6 커밋이 없다
        rounds[-1]["superseded"] = now_iso()
    rounds.append({"n": len(rounds) + 1, "gaps": gaps, "from": head, "source": src,
                   "source_digest": sha256_file(src), "at": now_iso()})
    save(path, r)
    eprint(f"✓ [round] {b['id']} P6 {len(rounds)}차 — 확정 GAP {len(gaps)}개({', '.join(gaps[:8])}) · 시작 {head[:9]}. "
           "dbr wave open --stage P6 --bundles " + b["id"])
    return 0


def _p6_ledger_problems(r, b, gaps):
    """진행판 쪽 P6 조건 — route 가 그 묶음의 갭 수정을 가리키고, counts 가 그 GAP 목록과 맞는가."""
    o = r["orchestrator"]
    mod = _load_dlp(o["tree"])
    state = mod.load_state(o["dlp_state"])
    t = _ledger_track(state, b["track"])
    trev = mod.rev_of(t) if t else None
    P = []
    if trev is None:
        P.append(f"진행판에 트랙 {b['track']} 의 리비전이 없다")
    else:
        P += p6_counts_problems({"id": b["id"], "p6_rounds": [{"gaps": list(gaps)}]}, *mod.counts_of(trev))
    hits = [x for x in mod.route(state) if x.get("branch") == b["branch"]]
    if not hits or hits[0].get("track") != b["track"] or hits[0].get("kind") != "ACTION" \
            or hits[0].get("skill") != "feature-gap-fix":
        h = hits[0] if hits else {}
        P.append(f"route 가 이 묶음의 갭 수정(P6)을 가리키지 않는다: {h.get('track')} {h.get('kind')} {h.get('skill')} — P5 "
                 "감사를 진행판에 적고(add-evidence review --phase P5 · add-cycle … --root-theme · set-counts. P3·P4 를 마친 head "
                 "면 set-phase P5 pass 도) 다시 부른다")
    return P


def _p6_reopen(path, r, b, a):
    """complete 로 닫은 P6 차례를 다시 연다 — 그 HEAD 에 건 게이트가 빨갰을 때. 같은 GAP·같은 시작(from)으로 다음 P6 파동을
    열어 게이트 지적을 고치게 한다. 워커는 앞 결과의 GAP 마다 수정(commits·tests)을 그대로 다시 적고, 게이트 수정 커밋을
    가장 가까운 GAP 의 commits 에 더한다 — 그 GAP 의 회귀 테스트는 앞 커밋이 이미 건드렸으므로 닫기 검사가 그대로 선다.
    마지막 구현 시도가 그 차례를 닫은 P6 결과이고 HEAD 가 그 자리에 그대로일 때만 연다(gate-check 와 같은 확인)."""
    if a.gap or a.source:
        raise Broken("--reopen 은 --gap·--source 와 같이 주지 않는다 — 다시 연 차례는 앞 GAP 목록을 그대로 쓴다")
    if not (a.why or "").strip():
        raise Broken("--reopen 은 --why(게이트 빨강 — 잡 번호 등)가 필요하다")
    rounds = _lst(b, "p6_rounds")
    last = rounds[-1] if rounds else None
    if not (isinstance(last, dict) and last.get("closed") and not last.get("superseded")):
        raise Refused(f"⛔ {b['id']} 에 다시 열 닫힌 P6 차례가 없다 — 차례가 아직 열려 있거나 고정한 적이 없다")
    P = gate_check_problems(r, b)
    d, _res = latest_p2(r, b)
    if not P and not (d and d.get("stage") == "P6" and d.get("closed_head") == last["closed"]):
        P.append("마지막 구현 시도가 그 차례를 닫은 P6 결과가 아니다 — 차례를 닫은 뒤 다른 파동이나 재넘김이 있었다")
    P += _p6_ledger_problems(r, b, last["gaps"])
    if P:
        raise Refused(f"⛔ {b['id']} P6 차례를 다시 열지 않는다\n   · " + "\n   · ".join(P))
    last.setdefault("reopened", []).append({"at": now_iso(), "why": a.why, "closed_was": last["closed"]})
    last["closed"] = None
    save(path, r)
    eprint(f"✓ [round] {b['id']} P6 {last.get('n', len(rounds))}차를 다시 열었다({a.why}) — 같은 GAP {len(last['gaps'])}개 · 시작 "
           f"{last['from'][:9]}. dbr wave open --stage P6 --bundles {b['id']}")
    return 0


def _opt_value(argv, name):
    """argv 에서 --이름 값(«--이름 값» 이나 «--이름=값»)."""
    for i, x in enumerate(argv):
        if x == name and i + 1 < len(argv):
            return argv[i + 1]
        if x.startswith(name + "="):
            return x[len(name) + 1:]
    return None


def dlp_scope(argv):
    """dlp 쓰기 명령이 건드리는 자리 — ("track", 트랙) · ("branch", 브랜치) · ("free", None) · ("refuse", 사유).
    명령 바로 뒤의 위치 인자가 트랙·브랜치다(그 앞에 옵션이 오면 argparse 와 다르게 읽을 수 있어 거부한다).
    모르는 명령은 거부한다(새 dlp 명령은 분류한 뒤에 받는다 — 자기검증이 dlp.py 원문과 대조한다)."""
    if not argv:
        return "refuse", "dlp 명령이 없다"
    cmd, first = argv[0], (argv[1] if len(argv) > 1 else "")
    if cmd in DLP_TRACK_CMDS or cmd in DLP_BRANCH_CMDS:
        if not first or first.startswith("-"):
            return "refuse", f"{cmd} 는 {'트랙' if cmd in DLP_TRACK_CMDS else '브랜치'}을 명령 바로 뒤에 적는다"
        return ("track" if cmd in DLP_TRACK_CMDS else "branch"), first
    if cmd == "add-track":
        br = _opt_value(argv, "--branch")
        return ("branch", br) if br else ("refuse", "add-track 의 --branch 를 «--branch 값» 으로 적는다")
    if cmd in DLP_FREE_CMDS:
        return "free", None
    if cmd in DLP_WAVE_REFUSED:
        return "refuse", f"{cmd} 는 회차 트리에 파일을 쓴다 — 파동 중에는 보호 영역 변경이다"
    return "refuse", f"분류하지 않은 dlp 명령이다: {cmd}"


def _run_dlp(o, argv):
    p = subprocess.run([sys.executable, dlp_py(o["tree"]), *argv], env=dlp_env(o))
    return p.returncode


def _read_bytes(p):
    try:
        with open(p, "rb") as fh:
            return fh.read()
    except FileNotFoundError:
        return None


def _restore_bytes(p, data):
    if data is None:
        if os.path.exists(p):
            os.remove(p)
        return
    with open(p, "wb") as fh:
        fh.write(data)


def cmd_ledger_write(a):
    """env.sh 의 dlp 가 부르는 진행판 쓰기. 파동이 닫혀 있으면 그대로 쓴다. 열려 있으면 ① 진행판이 지문과 쓰기 기록의
    끝에 그대로인지(env.sh 밖 변경이 없었는지) 보고 ② 열린 파동 묶음의 트랙·브랜치를 건드리는 쓰기를 거부하고 ③ 쓴 뒤
    그 묶음들의 기록이 그대로인지 보고(아니면 되돌린다) ④ 전후 해시를 지문 옆 기록(journal)에 남긴다."""
    path = round_path(a)
    r = load(path)
    argv = list(a.dlp_args or [])
    if argv and argv[0] == "--":
        argv = argv[1:]
    if not argv:
        raise Broken("dlp 명령이 없다 — round.py ledger-write -- <dlp 명령 …>")
    o = r["orchestrator"]
    w = r.get("wave")
    if not w:
        return _run_dlp(o, argv)
    gp = guard_path(path)
    g = _read_json(gp)
    if not g or g.get("wave") != w["id"]:
        raise Broken(f"열린 파동 {w['id']} 의 지문이 없다: {gp}")
    journal = g.setdefault("journal", [])
    tail = dict(journal[-1]["after"]) if journal else {k: ((g["snapshot"].get("회차 트리") or {}).get("files") or {}).get(k)
                                                       for k in LEDGER_FILES}
    now = ledger_hashes(o["tree"])
    if now != tail:
        raise Refused(f"⛔ 파동 {w['id']} 동안 진행판이 env.sh 밖에서 바뀌었다 — 쓰지 않는다. 원인을 본 뒤 파동을 닫거나(close 가 "
                      "거부한다) 거둔다")
    kind, val = dlp_scope(argv)
    bs = [bundle_of(r, x) for x in w["bundles"]]
    tracks = {b["track"]: b["id"] for b in bs}
    branches = {b["branch"]: b["id"] for b in bs}
    if kind == "refuse":
        raise Refused(f"⛔ 파동 {w['id']} 이 열려 있다 — {val}. 파동을 닫은 뒤 쓴다")
    if kind == "track" and val in tracks:
        raise Refused(f"⛔ 파동이 열려 있다 — 트랙 {val} 은 열린 파동 {w['id']} 의 묶음 {tracks[val]} 것이다. 그 묶음을 닫은 뒤 "
                      "쓴다(워커 결과는 회차 폴더에 모은다)")
    if kind == "branch" and val in branches:
        raise Refused(f"⛔ 파동이 열려 있다 — 브랜치 {val} 은 열린 파동 {w['id']} 의 묶음 {branches[val]} 것이다. 그 묶음을 닫은 "
                      "뒤 쓴다")
    before = {rel: _read_bytes(os.path.join(o["tree"], rel)) for rel in LEDGER_FILES}
    scope0 = ledger_scope_digests(o["dlp_state"], list(tracks), list(branches))
    rc = _run_dlp(o, argv)
    if ledger_scope_digests(o["dlp_state"], list(tracks), list(branches)) != scope0:
        for rel, data in before.items():
            _restore_bytes(os.path.join(o["tree"], rel), data)
        raise Refused(f"⛔ 이 쓰기가 열린 파동 {w['id']} 묶음의 진행판 기록을 바꿨다 — 쓰기 전으로 되돌렸다")
    journal.append({"at": now_iso(), "argv": argv, "rc": rc, "before": now, "after": ledger_hashes(o["tree"])})
    _write_json(gp, g)
    return rc


def cmd_review_head(a):
    """검토 원문을 저장한 직후 첫 줄을 확인한다 — 닫기 검사(영수증 대조)와 같은 정규식·같은 판정이다. 회차 명세 없이 돈다.

    왜: 닫기 검사는 파동을 닫을 때만 원문 첫 줄을 본다. 검토 프롬프트가 커밋을 짧게 적게 하면
    원문이 닫기 검사에서 한꺼번에 걸리고, 원문을 손으로 고칠 수 없어 모두 다시 검토받아야 한다. 첫 컴포넌트에서
    바로 알면 한 번으로 끝난다."""
    try:
        with open(a.file, encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise Refused(f"⛔ 검토 원문을 못 읽었다: {a.file} ({exc})")
    rv = (a.reviewed or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{40}", rv):
        raise Refused("⛔ --reviewed 는 검토 커밋의 40자 sha 다")
    want = f"component: {a.component} · reviewed: {rv[:12]}"
    ec, es = response_echo(text)
    if ec == a.component and es and rv.startswith(es):
        print(f"✓ [round] 검토 원문 첫 줄 확인: {want}")
        return 0
    raise Refused(f"⛔ 검토 원문의 처음 세 줄에 «{want}» 가 없다(찾은 것: component={ec} · reviewed={es}). 원문을 손으로 "
                  "고치지 않는다 — 같은 검토자에게 첫 줄을 이대로 적어 답 전체를 다시 달라고 하거나, 검토를 다시 받는다")


def cmd_interrupted_save(a):
    """워커를 잃었을 때 그 묶음 트리의 미커밋 작업을 gitignore 자리(<private>/dev-batch-results/interrupted-<파동>/)에
    보관하고 대조한다 — HEAD, tracked.patch(git diff --binary HEAD), files/<경로>(바뀐 파일과 새 파일의 지금 내용),
    manifest.json(경로마다 상태·sha256 · 지운 파일은 deleted). 대조는 보관본의 해시가 지금 파일과 같은지다. --clean 은
    대조가 끝난 뒤 그 경로만 HEAD 로 되돌리고 새 파일을 지운다(구현 단계 P2·P6 만 — 계획 단계의 미커밋 산출물은 결과
    자체라 지우지 않는다). 브랜치·커밋은 건드리지 않는다."""
    path = round_path(a)
    r = load(path)
    b = bundle_of(r, a.bundle)
    _refuse_superseded(b)      # 같은 워크트리의 미커밋 작업은 이어 간 묶음의 것이다 — 앞 묶음 id 로 --clean 하면 그것을 지운다
    w = r.get("wave")
    if w and b["id"] in w["bundles"]:
        wave_id, stage = w["id"], w["stage"]
    else:
        last = next((d for d in reversed(_lst(b, "dispatches")) if isinstance(d, dict)), None)
        if not last:
            raise Refused(f"{b['id']} 에 띄운 워커가 없다 — 보관할 파동을 모른다")
        wave_id, stage = last["wave"], last["stage"]
    wt = b["worktree"]
    entries = status_entries(wt)
    if not entries:
        raise Refused(f"{b['id']} 트리에 미커밋 작업이 없다 — 보관할 것이 없다")
    if a.clean and stage not in IMPL_STAGES:
        raise Refused("계획 단계(P1)의 미커밋 산출물은 결과 자체라 지우지 않는다 — 보관만 하고 --clean 없이 부른다")
    dst = os.path.join(wt, RESULT_DIR, f"interrupted-{wave_id}")
    if os.path.exists(dst):
        raise Refused(f"보관 자리가 이미 있다: {dst} — 앞 보관본을 덮지 않는다(옮기거나 이름을 바꾼 뒤 부른다)")
    head = head_of(wt)
    in_head = {x for x in git(wt, "ls-tree", "-r", "--name-only", "-z", head).decode().split("\0") if x}
    man, links = {}, []
    for xy, p in entries:
        full = os.path.join(wt, p)
        if os.path.islink(full):
            links.append(p)
        h = sha256_file(full)
        man[p] = {"status": xy, "sha256": h or DELETED, "in_head": p in in_head}
    if a.clean and links:
        raise Refused(f"심볼릭 링크가 있다: {links[:3]} — 손으로 정리한다(--clean 없이 보관만)")
    os.makedirs(os.path.join(dst, "files"))
    with open(os.path.join(dst, "HEAD"), "w", encoding="utf-8") as fh:
        fh.write(f"{head}\n{b['branch']}\n")
    with open(os.path.join(dst, "tracked.patch"), "wb") as fh:
        fh.write(git(wt, "diff", "--binary", "HEAD"))
    for p, m in man.items():
        if m["sha256"] != DELETED:
            cp = os.path.join(dst, "files", p)
            os.makedirs(os.path.dirname(cp), exist_ok=True)
            shutil.copyfile(os.path.join(wt, p), cp)
    _write_json(os.path.join(dst, "manifest.json"), {"bundle": b["id"], "wave": wave_id, "stage": stage, "head": head,
                                                     "at": now_iso(), "paths": man})
    bad = [p for p, m in man.items() if m["sha256"] != DELETED
           and (sha256_file(os.path.join(dst, "files", p)) != m["sha256"] or sha256_file(os.path.join(wt, p)) != m["sha256"])]
    if bad:
        raise Broken(f"보관본이 지금 파일과 다르다: {bad[:3]} — 지우지 않는다")
    eprint(f"✓ [round] {b['id']} 미커밋 {len(man)}건을 보관하고 대조했다 — {dst}")
    if not a.clean:
        return 0
    restore = [p for p, m in man.items() if m["in_head"]]
    if restore:
        git(wt, "checkout", "-q", head, "--", *restore)
    for p, m in man.items():
        if not m["in_head"]:
            git_ok(wt, "rm", "-q", "--cached", "-f", "--", p)
            if os.path.lexists(os.path.join(wt, p)):
                os.remove(os.path.join(wt, p))
    left = status_entries(wt)
    if left:
        raise Broken(f"정리한 뒤에도 미커밋 변경이 남았다: {[x for _, x in left][:3]}")
    eprint(f"✓ [round] {b['id']} 트리를 HEAD {head[:9]} 로 깨끗하게 했다 — 보관본은 {dst}")
    return 0


# ---------------------------------------------------------------- 자기검증
EXPECTED_CHECKS = 534   # 확인 수 — 블록 하나를 지우면 이 수와 달라져 빨개진다(확인을 더하면 이 수도 올린다)


# 자기검증이 쓰는 프로젝트 경로 — `dlp.py paths` 출력과 같은 꼴. 원본 프로젝트가 아니라 중립 레이아웃이다
#   (진행판은 docs/dev/settings, 영역 문서는 docs/dev/<영역>, 작업 폴더는 docs/designs).
SELFTEST_PATHS = """docs=docs/dev/settings
impl=docs/dev
state=docs/dev/settings/develop-looping-process-state.json  (없음)
status=docs/dev/settings/develop-looping-process-status.md  (없음)
specs=ai_specs
private=docs/designs
layout.feature_root=lib/feature
layout.core_root=lib/core
layout.test_root=test
ci.remote=(없음)
"""
SELFTEST_VOLATILE = ".ci-artifacts.json"       # 메인 레포에서 원격 게이트 도구가 고쳐 쓰는 기록 — init --main-volatile 로 준다
SELFTEST_DECISIONS = """import json, os


def bind_session(round_dir, session_id=None):
    sid = session_id or os.environ.get("CLAUDE_CODE_SESSION_ID")
    d = os.environ.get("DECISIONS_SESSION_DIR")
    if not sid or not d:
        return
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, sid + ".json")
    try:
        rounds = json.load(open(p, encoding="utf-8"))["rounds"]
    except (OSError, ValueError, KeyError):
        rounds = []
    if not any(x.get("round_dir") == round_dir for x in rounds):
        rounds.append({"round_dir": round_dir})
    json.dump({"rounds": rounds}, open(p, "w", encoding="utf-8"))
"""


class _SelftestStop(BaseException):
    """--fail-fast 에서 첫 실패 확인이 던진다. BaseException 이라 시험 안의 `except Exception`(run_out 등)에 먹히지 않고,
    _selftest_git 의 finally(임시 폴더·환경 복원)는 그대로 지난다."""


def selftest(fail_fast=False):
    """fail_fast — 첫 실패 확인에서 멈추고 1 을 돌려준다. mutation testing(프로젝트에 변이 시험 목록이 있으면 그것)이 쓴다:
    변이마다 «빨개지나» 만 보면 되는데 전부 돌면 한 번에 40초라, 실패가 확정된 뒤의 나머지를 건너뛴다. 통과 판정은 그대로다 —
    실패가 없으면 끝까지 돌고 확인 수(EXPECTED_CHECKS)·이름 겹침까지 본다."""
    global _IN_SELFTEST
    _IN_SELFTEST = True
    configure(kv=parse_paths(SELFTEST_PATHS))
    try:
        return _selftest_body(fail_fast)
    except _SelftestStop as stop:
        print(f"[round] selftest FAIL — 첫 실패에서 멈췄다(--fail-fast) · {stop.args[1]}건 돎")
        print("   ·", stop.args[0])
        return 1
    finally:
        _IN_SELFTEST = False


def _selftest_body(fail_fast=False):
    ran, fails = [], []

    def check(name, cond):
        ran.append(name)
        print(("  ok  " if cond else "  FAIL ") + name)
        if not cond:
            fails.append(name)
            if fail_fast:
                raise _SelftestStop(name, len(ran))

    sha = "a" * 40
    main = "/w/app"
    tree = "/w/app-dev-round-x"
    harness = {rel: "f" * 64 for rel in HARNESS_FILES}

    def bundle(bid, **kw):
        low = bid.lower()
        b = {"id": bid, "feature": low, "title": low, "track": f"t/{low}", "rev": "v1", "track_mode": "new",
             "parent_track": None, "carries": [], "branch": f"feat/{low}", "worktree": f"/w/app-{low}",
             "base_sha": sha,
             "p1": {"write": [f"ai_specs/{low}.md", f"docs/dev/{low}/"],
                    "required": [f"ai_specs/{low}.md"], "scratch": [f"docs/designs/{low}/"]},
             "owns": [f"lib/feature/{low}/"], "shared": ["assets/i18n/ko.json"],
             "plan_depends": [], "impl_depends": [], "merge_order": int(bid[1:]) + 1, "dispatches": [],
             "p1_approval": None}
        b.update(kw)
        return b

    def spec(*bs, **kw):
        s = {"schema": 1, "id": "dev-test", "session": "dev-test", "base": {"ref": "origin/dev", "sha": sha},
             "harness": dict(harness),
             "orchestrator": {"tree": tree, "main_repo": main, "branch": "docs/dev-round-test",
                              "dlp_state": os.path.join(tree, LEDGER_FILES[0]),
                              "dlp_status": os.path.join(tree, LEDGER_FILES[1])},
             "orca_run": None, "contracts": [], "bundles": list(bs), "wave": None, "waves": [], "approvals": [],
             "resume": ""}
        s.update(kw)
        return s

    def has(probs, needle):
        return any(needle in p for p in probs)

    print("[round] 경로 규칙")
    check("파일 규칙은 그 파일만 덮는다", covers("a/b.dart", "a/b.dart") and not covers("a/b.dart", "a/b.dart.bak"))
    check("디렉토리 규칙은 구성요소 경계로 덮는다(이름이 비슷한 형제는 안 덮는다)",
          covers("lib/x/", "lib/x/y.dart") and not covers("lib/x/", "lib/xy/y.dart"))
    check("겹침 — 디렉토리와 그 아래 파일", overlaps("lib/x/", "lib/x/a.dart") and overlaps("lib/x/a.dart", "lib/x/"))
    check("겹침 — 상하위 디렉토리", overlaps("lib/", "lib/x/") and not overlaps("lib/x/", "lib/y/"))
    check("glob 을 거부한다", path_problem("lib/**/*.dart") is not None and path_problem("lib/[ab].dart") is not None)
    check("절대경로·..·빈 조각을 거부한다", all(path_problem(p) for p in ("/abs", "a/../b", " a", "a//b", "")))
    check("넓은 뿌리를 write 에 통째로 줄 수 없다", bool(broad_problem("lib/core/", "write") and broad_problem("docs/dev/", "write")))
    check("shared 는 맨 위 뿌리만 막는다", broad_problem("assets/i18n/", "shared") is None and bool(broad_problem("lib/", "shared")))

    print("[round] 명세 검사")
    check("정상 명세는 통과한다", validate(spec(bundle("B0"), bundle("B1", plan_depends=["B0"]))) == [])
    check("owns 가 겹치면 거부한다", has(validate(spec(bundle("B0"), bundle("B1", owns=["lib/feature/b0/x.dart"]))), "겹친다"))
    check("p1.write 가 겹쳐도 거부한다(같은 산출물을 두 워커가 쓴다)", has(validate(spec(
        bundle("B0"), bundle("B1", p1={"write": ["ai_specs/b0.md"], "required": ["ai_specs/b0.md"], "scratch": []})))
        , "겹친다"))
    check("한 묶음의 owns 와 다른 묶음의 p1.write 가 겹쳐도 거부한다", has(validate(spec(
        bundle("B0"), bundle("B1", owns=["docs/dev/b0/x.md"]))), "겹친다"))
    check("shared 가 겹치는 것은 받는다", validate(spec(bundle("B0"), bundle("B1"))) == [])
    check("plan_depends 순환을 거부한다", has(validate(spec(
        bundle("B0", plan_depends=["B1"]), bundle("B1", plan_depends=["B0"]))), "순환"))
    check("impl_depends 의 없는 묶음을 거부한다", has(validate(spec(bundle("B0", impl_depends=["B9"]))), "없는 묶음"))
    check("상대경로 워크트리를 거부한다", has(validate(spec(bundle("B0", worktree="rel/wt"))), "worktree"))
    check("형제 경로가 아닌 워크트리를 거부한다", has(validate(spec(bundle("B0", worktree="/w/app/nested"))), "형제"))
    check("p1.write 빈 목록을 거부한다", has(validate(spec(bundle("B0", p1={"write": [], "required": [], "scratch": []}))), "p1.write 가 비었다"))
    check("p1.required 빈 목록을 거부한다(아무것도 안 낸 계획을 통과시키지 않는다)", has(validate(spec(
        bundle("B0", p1={"write": ["ai_specs/b0.md"], "required": [], "scratch": []}))), "p1.required 가 비었다"))
    check("p1.required 가 write 밖이면 거부한다", has(validate(spec(
        bundle("B0", p1={"write": ["ai_specs/b0.md"], "required": ["ai_specs/other.md"], "scratch": []}))), "write 밖"))
    check("p1.required 가 write 디렉토리 안이면 받는다", validate(spec(
        bundle("B0", p1={"write": ["docs/dev/b0/"], "required": ["docs/dev/b0/plan.md"], "scratch": []}))) == [])
    check("넓은 뿌리 owns 를 거부한다", has(validate(spec(bundle("B0", owns=["lib/core/"]))), "넓은 뿌리"))
    check("진행판을 owns 에 넣으면 거부한다", has(validate(spec(bundle("B0", owns=[LEDGER_FILES[0]]))), "진행판"))
    check("입력 사본 자리를 write 에 넣으면 거부한다", has(validate(spec(bundle("B0", p1={
        "write": ["ai_specs/b0.md", INPUT_DIR + "x.md"], "required": ["ai_specs/b0.md"], "scratch": []}))), "입력 사본"))
    check("보호 브랜치·release/ 를 거부한다", has(validate(spec(bundle("B0", branch="dev"))), "보호")
          and has(validate(spec(bundle("B0", branch="release/1.0.2"))), "보호"))
    check("같은 브랜치·트랙을 두 묶음이 쓰면 거부한다",
          has(validate(spec(bundle("B0"), bundle("B1", branch="feat/b0"))), "같이 쓴다")
          and has(validate(spec(bundle("B0"), bundle("B1", track="t/b0"))), "같이 쓴다"))
    check("merge_order 중복을 거부한다", has(validate(spec(bundle("B0"), bundle("B1", merge_order=1))), "merge_order"))
    check("track_mode 는 new·existing 만 받는다(리비전 추가 명령은 아직 없다)",
          has(validate(spec(bundle("B0", track_mode="new_revision"))), "track_mode"))
    s = spec(bundle("B0"))
    s["orchestrator"].update(tree=main, dlp_state=os.path.join(main, LEDGER_FILES[0]), dlp_status=os.path.join(main, LEDGER_FILES[1]))
    check("회차 트리가 메인 레포면 거부한다", has(validate(s), "메인 레포"))
    s = spec(bundle("B0"))
    s["orchestrator"]["branch"] = "dev"
    check("진행판 PR 브랜치가 보호 브랜치면 거부한다", has(validate(s), "orchestrator.branch"))
    s = spec(bundle("B0"))
    s.pop("harness")
    check("하네스 해시 칸이 통째로 빠지면 거부한다(검사 대상이 사라져도 꺼지지 않는다)", has(validate(s), "harness"))
    s = spec(bundle("B0"))
    s["harness"].pop(HARNESS_FILES[4])
    check("하네스 파일 하나가 빠져도 거부한다", has(validate(s), "harness"))
    s = spec(bundle("B0"))
    s["harness"][HARNESS_FILES[0]] = None
    check("하네스 해시가 비어 있으면 거부한다(파일 없음을 일치로 치지 않는다)", has(validate(s), "harness"))
    check("공동 계약은 소유 묶음의 p1.write 안이어야 한다", has(validate(spec(bundle("B0"), contracts=[
        {"path": "lib/x.dart", "owner": "B0", "digest": None}])), "p1.write 밖"))
    check("공동 계약 소유자가 없는 묶음이면 거부한다", has(validate(spec(bundle("B0"), contracts=[
        {"path": "ai_specs/b0.md", "owner": "B7", "digest": None}])), "없는 묶음"))
    check("정상 공동 계약은 받는다", validate(spec(bundle("B0"), contracts=[
        {"path": "ai_specs/b0.md", "owner": "B0", "digest": None}])) == [])
    check("파동의 묶음은 있는 id 여야 한다", has(validate(spec(bundle("B0"), wave={"id": "W1", "bundles": ["B9"], "stage": "P1"})), "wave.bundles"))
    check("이미 쓴 파동 id 로 다시 열 수 없다", has(validate(spec(bundle("B0"), wave={"id": "W1", "bundles": ["B0"], "stage": "P1"},
                                                          waves=[{"id": "W1", "result": "aborted"}])), "wave.id"))
    ap = {"by": "u", "at": "2026-10-05", "wave": "W1", "dispatch": "ctx_a", "result_digest": "e" * 64,
          "digests": {"ai_specs/b0.md": "f" * 64}}
    check("거둔 파동에 묶인 계획 승인은 거부한다", has(validate(spec(bundle("B0", p1_approval=ap),
                                                             waves=[{"id": "W1", "result": "aborted"}])), "accepted"))
    check("받아들인 파동에 묶인 계획 승인은 받는다", validate(spec(bundle("B0", p1_approval=ap),
                                                         waves=[{"id": "W1", "result": "accepted"}])) == [])
    check("승인 기록은 네 칸이 다 있어야 한다", has(validate(spec(bundle("B0"), approvals=[{"what": "x"}])), "approvals"))

    print("[round] 시작 순서·spec·결과")
    r = spec(bundle("B0"), bundle("B1", plan_depends=["B0"]), bundle("B2"))
    check("계획 의존이 승인 전이면 그 묶음은 아직이다", ready_bundles(r) == ["B0", "B2"])
    r["bundles"][0]["p1_approval"] = ap
    check("선행 묶음 계획이 승인되면 열린다", ready_bundles(r) == ["B1", "B2"])
    b0 = bundle("B0")
    good = ("워크트리 : /w/app-b0\n묶음     : B0\n브랜치   : feat/b0\n트랙     : t/b0\n리비전   : v1\n"
            "단계     : P1(계획 — 배치 모드)\n파동     : W1\n쓸 수 있는 경로 : ai_specs/b0.md\n")
    check("명세와 맞는 spec 은 통과", spec_problems(good, b0, "P1", "W1") == [])
    check("파동 줄이 열린 파동과 다르면 거부", has(spec_problems(good, b0, "P1", "W2"), "파동"))
    check("파동 줄이 없으면 거부", has(spec_problems(good.replace("파동     : W1\n", ""), b0, "P1", "W1"), "파동"))
    check("단계 P10 은 P1 이 아니다", has(spec_problems(good.replace("P1(계획", "P10(계획"), b0, "P1", "W1"), "단계"))
    check("단계가 파동과 다르면 거부", has(spec_problems(good.replace("P1(계획", "P2(계획"), b0, "P1", "W1"), "단계"))
    check("묶음 id 가 다르면 거부", has(spec_problems(good.replace("묶음     : B0", "묶음     : feat/b0"), b0, "P1", "W1"), "묶음"))
    check("리비전이 다르면 거부", has(spec_problems(good.replace("리비전   : v1", "리비전   : v2"), b0, "P1", "W1"), "리비전"))
    check("트랙 줄이 없으면 거부", has(spec_problems(good.replace("트랙     : t/b0\n", ""), b0, "P1", "W1"), "트랙"))
    check("머리 밖 본문에 자리표시자가 남아도 거부", has(spec_problems(good + "입력 : <승인된 계획>\n", b0, "P1", "W1"), "자리표시자"))
    check("spec 머리를 줄에서 읽는다(안내 꼬리는 뗀다)",
          spec_fields("워크트리 : /w/x   ← 필수\n단계     : P1(계획)\n")["워크트리"] == "/w/x")
    res = {"bundle": "B0", "track": "t/b0", "rev": "v1", "stage": "P1", "wave": "W1", "p1": {"logic": "pass", "ui": "pass"},
           "files": ["ai_specs/b0.md"], "reused": [], "components": ["c1", "c2"],
           "cycles": [{"n": 1, "high": 0, "medium": 1, "low": 0}],
           "questions": [{"id": "Q1", "tag": "POLICY", "text": "t", "default": "d"}],
           "lane": {"recommended": "full", "why": "w"}}
    check("계약에 맞는 결과는 받는다", result_problems(res, b0, "P1", "W1") == [])
    check("리비전이 다른 결과는 거부", has(result_problems(dict(res, rev="v2"), b0, "P1", "W1"), "rev"))
    check("다른 파동의 결과는 거부(거둔 파동의 옛 결과)", has(result_problems(res, b0, "P1", "W2"), "wave"))
    check("p1 이 pass·wip 가 아니면 거부", has(result_problems(dict(res, p1={"logic": "done", "ui": "pass"}), b0, "P1", "W1"), "p1"))
    check("필수 산출물이 files·reused 에 없으면 거부", has(result_problems(dict(res, files=[]), b0, "P1", "W1"), "필수"))
    check("기존 산출물을 재사용(reused)으로 덮은 것은 받는다", result_problems(dict(res, files=[], reused=["ai_specs/b0.md"]), b0, "P1", "W1") == [])
    check("files 에 쓸 수 있는 경로 밖이 있으면 거부", has(result_problems(dict(res, files=["ai_specs/b0.md", "lib/x.dart"]), b0, "P1", "W1"), "밖"))
    check("POLICY 질문에 기본값이 없으면 거부", has(result_problems(dict(res, questions=[{"id": "Q1", "tag": "POLICY", "text": "t"}]), b0, "P1", "W1"), "기본값"))
    check("RESOLVED 질문에 근거가 없으면 거부", has(result_problems(dict(res, questions=[{"id": "Q1", "tag": "RESOLVED", "text": "t"}]), b0, "P1", "W1"), "근거"))
    check("사이클 심각도가 정수가 아니면 거부", has(result_problems(dict(res, cycles=[{"high": "0", "medium": 0, "low": 0}]), b0, "P1", "W1"), "cycles"))
    check("진행 경로 추천이 없으면 거부", has(result_problems(dict(res, lane={}), b0, "P1", "W1"), "lane"))

    print("[round] 계획 단계 판정(순수)")
    check("계획 산출만 바뀌면 통과", p1_violations(b0, "feat/b0", sha, ["ai_specs/b0.md", "docs/dev/b0/img/a.png"], [], []) == [])
    check("lib 변경은 거부", p1_violations(b0, "feat/b0", sha, ["lib/feature/b0/a.dart"], [], []) != [])
    check("HEAD 가 기준 커밋이 아니면 거부(커밋·되감기·병합)", p1_violations(b0, "feat/b0", "c" * 40, [], [], []) != [])
    check("진행판 변경은 거부", has(p1_violations(b0, "feat/b0", sha, [LEDGER_FILES[0]], [], []), "진행판"))
    check("다른 브랜치면 거부", p1_violations(b0, "feat/other", sha, [], [], []) != [])
    check("심볼릭 링크를 거부", has(p1_violations(b0, "feat/b0", sha, ["ai_specs/b0.md"], ["ai_specs/b0.md"], []), "심볼릭"))
    check("필수 산출물이 없으면 거부(아무것도 안 낸 계획)", has(p1_violations(b0, "feat/b0", sha, [], [], ["ai_specs/b0.md"]), "필수"))
    check("p1.write 를 비운 묶음에서는 무엇을 바꿔도 거부(검사 대상이 사라져도 꺼지지 않는다)",
          p1_violations(dict(b0, p1={"write": [], "required": [], "scratch": []}), "feat/b0", sha, ["ai_specs/b0.md"], [], []) != [])

    print("[round] 구현 단계 판정(순수)")
    check("owns·shared 안이면 통과", scope_violations(b0, "feat/b0", ["lib/feature/b0/a.dart", "assets/i18n/ko.json"], []) == [])
    check("owns 밖 커밋은 거부", scope_violations(b0, "feat/b0", ["lib/core/x.dart"], []) != [])
    check("owns 밖 작업 트리 변경도 거부", scope_violations(b0, "feat/b0", [], ["lib/app/app.dart"]) != [])
    check("진행판은 owns 와 상관없이 거부", has(scope_violations(b0, "feat/b0", [LEDGER_FILES[1]], []), "진행판"))

    print("[round] 보호 영역 판정(순수)")
    e = {"회차 트리": {"head": sha, "refs": {"refs/heads/dev": sha}, "status": {"a.md": " M:x"}, "files": {LEDGER_FILES[0]: "x"}}}
    check("같으면 차이 없음", guard_diff(e, json.loads(json.dumps(e))) == [])
    c = json.loads(json.dumps(e)); c["회차 트리"]["files"][LEDGER_FILES[0]] = "y"
    check("진행판 내용이 바뀌면 잡는다", guard_diff(e, c) != [])
    c = json.loads(json.dumps(e)); c["회차 트리"]["head"] = "b" * 40
    check("HEAD 가 움직이면 잡는다(커밋해서 깨끗해진 변경)", guard_diff(e, c) != [])
    c = json.loads(json.dumps(e)); c["회차 트리"]["status"]["a.md"] = " M:z"
    check("같은 M 파일의 내용 변경을 잡는다", guard_diff(e, c) != [])
    c = json.loads(json.dumps(e)); c["회차 트리"]["refs"]["refs/heads/dev"] = "b" * 40
    check("ref 가 움직이면 잡는다", guard_diff(e, c) != [])

    print("[round] 3판 판정(순수) — 머지된 묶음 · 등록부 짝짓기 · 컴포넌트 대응표 · P6 결과 · 진행판 사슬 · dlp 분류 · 재넘김 조각")
    mg = {"pr": 7, "merge_commit": sha}
    check("머지된 묶음의 owns 와 겹치는 owns 는 받는다(머지된 쓰기 경로를 풀어 준다)",
          validate(spec(bundle("B0", merged=mg), bundle("B1", owns=["lib/feature/b0/x.dart"]))) == [])
    check("  머지 전이면 같은 겹침을 거부한다(대조군)",
          has(validate(spec(bundle("B0"), bundle("B1", owns=["lib/feature/b0/x.dart"]))), "겹친다"))
    reg = {"_meta": {"n": 1}, "components": [{"id": "a", "v": 1}, {"id": "c", "v": 3}]}

    def rp(after):
        return json_registry_problems("reg.json", reg, after)
    check("등록부: 식별 키(id) 배열 중간에 새 항목을 끼우면 더하기로 받는다",
          rp({"_meta": {"n": 1}, "components": [{"id": "a", "v": 1}, {"id": "b", "v": 2}, {"id": "c", "v": 3}]}) == [])
    check("등록부: 짝지은 기존 항목의 값을 바꾸면 잡는다",
          has(rp({"_meta": {"n": 1}, "components": [{"id": "a", "v": 9}, {"id": "c", "v": 3}]}), "기존 값을 바꿨다"))
    check("등록부: 기존 값을 바꾸면 거부 문구가 «새 키로 더한다» 는 길을 안내한다(설명 끝에 문장을 덧붙인 경우)",
          has(json_registry_problems("r", {"l": [{"id": "a", "description": "안내 문구"}]},
                                     {"l": [{"id": "a", "description": "안내 문구. 넓혔다"}]}), "새 키로"))
    check("등록부: 짝지은 기존 항목을 지우면 잡는다",
          has(rp({"_meta": {"n": 1}, "components": [{"id": "a", "v": 1}]}), "기존 항목을 지웠다"))
    check("등록부: 짝지은 기존 항목의 순서를 바꾸면 잡는다(끼워 넣기만 받는다)",
          has(rp({"_meta": {"n": 1}, "components": [{"id": "c", "v": 3}, {"id": "a", "v": 1}]}), "순서"))
    # 앞 파동이 사전순 밖에 넣은 항목을 뒤 파동이 제자리로 옮기는 경우다.
    #   묶음이 혼자 쓰기 전(origin)부터 있던 항목끼리만 순서를 본다.
    o_reg = {"components": [{"id": "a", "v": 1}, {"id": "d", "v": 4}]}
    w_start = {"components": [{"id": "a", "v": 1}, {"id": "z", "v": 9}, {"id": "d", "v": 4}]}   # 앞 파동이 z 를 잘못 끼움
    w_head = {"components": [{"id": "a", "v": 1}, {"id": "d", "v": 4}, {"id": "z", "v": 9}]}    # 뒤 파동이 z 를 제자리로
    check("등록부: 같은 묶음이 앞 파동에 넣은 항목을 뒤 파동이 옮기는 것은 받는다(origin 에 없던 항목)",
          json_registry_problems("r", w_start, w_head, origin=o_reg) == [])
    check("등록부: origin 이 없으면(None) 예전처럼 그 이동도 잡는다",
          has(json_registry_problems("r", w_start, w_head), "순서"))
    check("등록부: origin 부터 있던 항목끼리 순서를 바꾸면 origin 을 줘도 잡는다(dev·다른 묶음 항목은 그대로 지킨다)",
          has(json_registry_problems("r", w_start, {"components": [{"id": "d", "v": 4}, {"id": "a", "v": 1},
                                                                  {"id": "z", "v": 9}]}, origin=o_reg), "순서"))
    check("등록부: origin 을 줘도 앞 파동이 넣은 항목을 지우면 잡는다(순서만 풀고 보존 검사는 그대로다)",
          has(json_registry_problems("r", w_start, {"components": [{"id": "a", "v": 1}, {"id": "d", "v": 4}]},
                                     origin=o_reg), "기존 항목을 지웠다"))
    check("등록부: origin 에 없던 자리(_NEW)는 순서를 보지 않는다 — 묶음이 그 파일을 새로 만든 경우",
          json_registry_problems("r", w_start, w_head, origin=_NEW) == [])
    # 앞 파동이 더한 문구(dev_mode.hint_v12)의 글자를 뒤 파동이 고치는 경우다. 묶음이 origin 뒤에 스스로 더한 잎의 값은 뒤 파동에서 고칠 수 있다(순서 검사와 같은 축).
    o_i18n = {"dev_mode": {"hint": "옛 안내"}}
    s_i18n = {"dev_mode": {"hint": "옛 안내", "hint_v12": "Mar–Nov"}}
    check("등록부: 같은 묶음이 앞 파동에 더한 값을 뒤 파동이 고치는 것은 받는다(origin 에 없던 잎)",
          json_registry_problems("r", s_i18n, {"dev_mode": {"hint": "옛 안내", "hint_v12": "Mar-Nov"}},
                                 origin=o_i18n) == [])
    check("등록부: origin 부터 있던 값을 고치면 origin 을 줘도 잡는다(dev·다른 묶음 값은 그대로 지킨다)",
          has(json_registry_problems("r", s_i18n, {"dev_mode": {"hint": "새 안내", "hint_v12": "Mar–Nov"}},
                                     origin=o_i18n), "기존 값을 바꿨다"))
    check("등록부: origin 이 없으면(None) 앞 파동에 더한 값을 고쳐도 예전처럼 잡는다",
          has(json_registry_problems("r", s_i18n, {"dev_mode": {"hint": "옛 안내", "hint_v12": "Mar-Nov"}}),
              "기존 값을 바꿨다"))
    check("등록부: origin 을 줘도 앞 파동에 더한 값을 지우면 잡는다(값만 풀고 지우기 검사는 그대로다)",
          has(json_registry_problems("r", s_i18n, {"dev_mode": {"hint": "옛 안내"}}, origin=o_i18n), "기존 항목을 지웠다"))
    check("등록부: 번호로 짝짓는 배열은 origin 에 없던 번호라도 값 변경을 잡는다(번호는 위치라 묶음이 넣은 항목인지 가리지 못한다)",
          has(json_registry_problems("r", {"l": ["a", "x", "b"]}, {"l": ["a", "x", "z"]}, origin={"l": ["a", "b"]}),
              "기존 값을 바꿨다"))
    check("등록부: 식별 키 배열에서 묶음이 넣은 항목 안의 값은 뒤 파동이 고칠 수 있다",
          json_registry_problems("r", {"l": [{"id": "a", "v": 1}, {"id": "q", "v": 2}]},
                                 {"l": [{"id": "a", "v": 1}, {"id": "q", "v": 3}]},
                                 origin={"l": [{"id": "a", "v": 1}]}) == [])
    check("등록부: 식별 키 배열에서 origin 부터 있던 항목 안의 값을 고치면 잡는다",
          has(json_registry_problems("r", {"l": [{"id": "a", "v": 1}, {"id": "q", "v": 2}]},
                                     {"l": [{"id": "a", "v": 9}, {"id": "q", "v": 2}]},
                                     origin={"l": [{"id": "a", "v": 1}]}), "기존 값을 바꿨다"))
    check("등록부: 묶음이 새로 만든 등록부(_NEW)는 앞 파동 값을 뒤 파동이 고쳐도 받는다",
          json_registry_problems("r", s_i18n, {"dev_mode": {"hint": "고침", "hint_v12": "Mar-Nov"}}, origin=_NEW) == [])
    check("등록부: 묶음이 새로 만든 등록부(_NEW)는 번호 배열 아래 값도 묶음 몫이라 고쳐도 받는다",
          json_registry_problems("r", {"l": ["a", "b"]}, {"l": ["a", "z"]}, origin=_NEW) == [])
    check("등록부: origin 에 없던 중첩 키 아래 배열도 순서를 보지 않는다",
          json_registry_problems("r", {"x": {"l": [{"id": "b"}, {"id": "a"}]}}, {"x": {"l": [{"id": "a"}, {"id": "b"}]}},
                                 origin={"y": 1}) == [])
    check("등록부: 위 중첩 입력은 origin 없이는 순서 이동으로 잡힌다(대조군 — 입력이 이동을 담고 있다)",
          has(json_registry_problems("r", {"x": {"l": [{"id": "b"}, {"id": "a"}]}}, {"x": {"l": [{"id": "a"}, {"id": "b"}]}}),
              "순서"))
    check("등록부: origin 에서 빈 배열이던 자리는 지금 항목이 모두 묶음 것이라 순서를 보지 않는다",
          json_registry_problems("r", {"items": [{"id": "z"}, {"id": "a"}]}, {"items": [{"id": "a"}, {"id": "z"}]},
                                 origin={"items": []}) == [])
    check("등록부: origin 에서 null 이던 키 아래도 묶음이 채운 자리라 순서를 보지 않는다",
          json_registry_problems("r", {"items": [{"id": "z"}, {"id": "a"}]}, {"items": [{"id": "a"}, {"id": "z"}]},
                                 origin={"items": None}) == [])
    # 배선 — registry_origin 이 고르는 기준 커밋과 registry_violations 가 그 등록부를 넘기는지(가짜 git 저장소로)
    check("등록부 원점: 넘김 뒤 P2 시작점", registry_origin({"p2": {"start_sha": "S"}}) == "S")
    check("등록부 원점: 재넘김이 있으면 마지막 재넘김의 병합 커밋",
          registry_origin({"p2": {"start_sha": "S", "rehandovers": [{"merge_commit": "M1"}, {"merge_commit": "M2"}]}}) == "M2")
    check("등록부 원점: 넘김 전이면 None", registry_origin({}) is None)
    _g = globals()
    _saved = (_g["git_show_bytes"], _g["git_path_exists"])
    _store = {}

    def _fake_show(wt_, rev, path):
        v = _store.get((rev, path))
        return None if v is None or v == "ERR" else json.dumps(v).encode()

    def _fake_exists(wt_, rev, path):
        v = _store.get((rev, path))
        return None if v == "ERR" else v is not None

    _g["git_show_bytes"], _g["git_path_exists"] = _fake_show, _fake_exists
    try:
        F = "reg.json"
        _store.update({("S", F): o_reg, ("W", F): w_start, ("H", F): w_head, ("M", F): w_start})
        bs = {"shared": [F], "p2": {"start_sha": "S"}}
        check("등록부 배선: 넘김 시작점(S)에 없던 항목을 뒤 파동이 옮기면 받는다",
              registry_violations(bs, "wt", "W", "H") == [])
        check("등록부 배선: 넘김 전(p2 없음)이면 같은 이동을 잡는다",
              has(registry_violations({"shared": [F]}, "wt", "W", "H"), "순서"))
        check("등록부 배선: 재넘김 병합 커밋(M)이 이미 그 항목을 담았으면 재넘김 뒤의 이동은 잡는다",
              has(registry_violations({"shared": [F], "p2": {"start_sha": "S", "rehandovers": [{"merge_commit": "M"}]}},
                                      "wt", "W", "H"), "순서"))
        FI = "i18n.json"
        _store.update({("S", FI): o_i18n, ("W", FI): s_i18n,
                       ("H", FI): {"dev_mode": {"hint": "옛 안내", "hint_v12": "Mar-Nov"}}})
        check("등록부 배선: 넘김 시작점(S)에 없던 값을 뒤 파동이 고치면 받는다",
              registry_violations({"shared": [FI], "p2": {"start_sha": "S"}}, "wt", "W", "H") == [])
        check("등록부 배선: 넘김 전(p2 없음)이면 같은 고침을 잡는다",
              has(registry_violations({"shared": [FI]}, "wt", "W", "H"), "기존 값을 바꿨다"))
        _store[("S", FI)] = "ERR"
        check("등록부 배선: 원점을 읽지 못하면 그 고침도 예전처럼 잡는다",
              has(registry_violations({"shared": [FI], "p2": {"start_sha": "S"}}, "wt", "W", "H"), "기존 값을 바꿨다"))
        _store.pop(("S", F))
        check("등록부 배선: 원점에 등록부 파일이 없었으면(묶음이 새로 만듦) 순서를 보지 않는다",
              registry_violations(bs, "wt", "W", "H") == [])
        _store[("S", F)] = "ERR"
        check("등록부 배선: 원점을 읽지 못하면 검사를 끄지 않고 예전처럼 잡는다",
              has(registry_violations(bs, "wt", "W", "H"), "순서"))
    finally:
        _g["git_show_bytes"], _g["git_path_exists"] = _saved
    check("등록부: 원점에도 있던 항목 안쪽 배열의 순서를 바꾸면 origin 을 줘도 잡는다(항목 안쪽으로 원점을 넘긴다)",
          has(json_registry_problems("r", {"l": [{"id": "a", "s": [{"id": "x"}, {"id": "y"}]}]},
                                     {"l": [{"id": "a", "s": [{"id": "y"}, {"id": "x"}]}]},
                                     origin={"l": [{"id": "a", "s": [{"id": "x"}, {"id": "y"}]}]}), "순서"))
    check("등록부: 원점에 있던 항목이라도 그 안쪽 배열에 묶음이 넣은 하위 항목은 옮길 수 있다",
          json_registry_problems("r", {"l": [{"id": "a", "s": [{"id": "x"}, {"id": "q"}, {"id": "y"}]}]},
                                 {"l": [{"id": "a", "s": [{"id": "x"}, {"id": "y"}, {"id": "q"}]}]},
                                 origin={"l": [{"id": "a", "s": [{"id": "x"}, {"id": "y"}]}]}) == [])
    with tempfile.TemporaryDirectory() as gtd:              # git_path_exists 는 실제 git 으로(배선 시험은 가짜로 바꿨다)
        subprocess.run(["git", "init", "-q", gtd], check=True)
        with open(os.path.join(gtd, "reg.json"), "w", encoding="utf-8") as fh:
            fh.write("{}")
        subprocess.run(["git", "-C", gtd, "add", "reg.json"], check=True)
        subprocess.run(["git", "-C", gtd, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "x"], check=True)
        check("git_path_exists: 커밋에 있는 파일은 True", git_path_exists(gtd, "HEAD", "reg.json") is True)
        check("git_path_exists: 커밋에 없는 파일은 False(없던 파일)", git_path_exists(gtd, "HEAD", "none.json") is False)
        check("git_path_exists: 없는 커밋이면 None(판정 불가 — 검사를 끄지 않는다)",
              git_path_exists(gtd, "0" * 40, "reg.json") is None)
    check("등록부: 새 항목에 식별 키가 없으면(짝짓기가 깨진다) 기존 항목을 지운 것으로 본다",
          has(rp({"_meta": {"n": 1}, "components": [{"id": "a", "v": 1}, {"v": 2}, {"id": "c", "v": 3}]}), "기존 항목을 지웠다"))
    check("등록부: 식별 키가 겹치는 배열은 번호로 본다(중간 삽입을 지금처럼 잡는다)",
          has(json_registry_problems("r", {"l": [{"id": "a"}, {"id": "a", "x": 1}]},
                                     {"l": [{"id": "z"}, {"id": "a"}, {"id": "a", "x": 1}]}), "기존"))
    check("등록부: id 가 없으면 nodeId 로 짝짓는다(아이콘 목록처럼 이름 순 정렬 등록부)",
          json_registry_problems("r", {"icons": [{"nodeId": "1:1", "name": "a"}, {"nodeId": "1:3", "name": "c"}]},
                                 {"icons": [{"nodeId": "1:1", "name": "a"}, {"nodeId": "1:2", "name": "b"},
                                            {"nodeId": "1:3", "name": "c"}]}) == [])
    check("등록부: 짝지은 항목 안의 값도 바꾸면 잡는다(중첩)",
          has(json_registry_problems("r", {"d": {"l": [{"id": "a", "s": {"k": 1}}]}}, {"d": {"l": [{"id": "a", "s": {"k": 2}}]}}),
              "기존 값을 바꿨다"))
    check("대응표: 결과의 이름을 다 덮고 새 id 가 형식에 맞으면 받는다",
          component_map_problems(["L1 X", "C2 Y"], {"L1 X": "l1-x", "C2 Y": "c2-y"}) == [])
    check("대응표: 이름 하나를 빠뜨리면 거부한다", has(component_map_problems(["L1 X", "C2 Y"], {"L1 X": "l1-x"}), "빠짐"))
    check("대응표: 새 id 가 형식에 안 맞거나 겹치면 거부한다",
          has(component_map_problems(["A", "B"], {"A": "x", "B": "x"}), "새 id")
          and has(component_map_problems(["A"], {"A": "L1 X"}), "새 id"))
    b0p = bundle("B0")
    res_old = {"bundle": "B0", "track": "t/b0", "rev": "v1", "stage": "P1", "wave": "W1", "p1": {"logic": "pass", "ui": "pass"},
               "files": ["ai_specs/b0.md"], "reused": [], "components": ["L1 ListModel"], "cycles": [], "questions": [],
               "lane": {"recommended": "full", "why": "w"}}
    check("옛 형식(설명형) 컴포넌트는 대응표 없이 거부하고 고칠 길(--component-ids)을 알려 준다",
          has(result_problems(res_old, b0p, "P1", "W1"), "--component-ids"))
    check("  대응표를 주면 같은 결과를 받는다", result_problems(res_old, b0p, "P1", "W1", {"L1 ListModel": "l1-list-model"}) == [])
    p6r = {"bundle": "B0", "track": "t/b0", "rev": "v1", "stage": "P6", "wave": "W1", "status": "complete", "head": sha,
           "commits": [sha], "fixes": [{"id": "G1", "commits": [sha], "tests": ["test/feature/b0/g1_test.dart:3"]}],
           "tests": [{"cmd": "flutter test", "result": "pass"}], "red": [{"test": "g1", "cmd": "c", "observed": "o"}],
           "questions": [], "scope_corrections": {}}
    check("P6 결과: 계약에 맞으면 받는다", result_problems(p6r, b0p, "P6", "W1") == [])
    check("P6 결과: fixes 칸이 없으면 거부한다", has(result_problems(dict(p6r, fixes=None), b0p, "P6", "W1"), "fixes 는"))
    check("P6 결과: complete 인데 고친 GAP 이 없으면 거부한다",
          has(result_problems(dict(p6r, fixes=[]), b0p, "P6", "W1"), "고친 GAP(fixes)이 없다"))
    check("P6 결과: 같은 GAP 을 두 번 적으면 거부한다",
          has(result_problems(dict(p6r, fixes=p6r["fixes"] * 2), b0p, "P6", "W1"), "두 번"))
    check("P6 결과: GAP 마다 회귀 테스트 칸(tests)이 없으면 거부한다",
          has(result_problems(dict(p6r, fixes=[{"id": "G1", "commits": [sha]}]), b0p, "P6", "W1"), "fixes 는"))
    h0, h1, h2 = ({LEDGER_FILES[0]: x, LEDGER_FILES[1]: x} for x in ("s0", "s1", "s2"))
    jr = [{"before": h0, "after": h1}, {"before": h1, "after": h2}]
    check("진행판 사슬: 지문 → 쓰기 기록 → 지금이 이어지면 차이 없음", ledger_chain_problems(h0, jr, h2) == [])
    check("진행판 사슬: 기록 사이가 끊기면(env.sh 밖 변경) 잡는다",
          has(ledger_chain_problems(h0, [jr[0], {"before": h0, "after": h2}], h2), "env.sh 밖"))
    check("진행판 사슬: 마지막 기록 뒤에 바뀌면 잡는다", has(ledger_chain_problems(h0, jr, h1), "설명되지 않는다"))
    e2 = {"회차 트리": {"head": sha, "refs": {}, "status": {}, "files": h0}, LEDGER_SCOPE: {"트랙 t/b4": "x"}}
    c2 = json.loads(json.dumps(e2)); c2["회차 트리"]["files"] = h2
    check("보호 영역: 진행판 변경이 쓰기 기록으로 설명되면 차이 없음", guard_diff(e2, c2, jr) == [])
    c3 = json.loads(json.dumps(c2)); c3[LEDGER_SCOPE]["트랙 t/b4"] = "y"
    check("보호 영역: 열린 파동 묶음의 트랙 기록이 바뀌면 잡는다", has(guard_diff(e2, c3, jr), "트랙 t/b4"))
    check("dlp 분류: 트랙 명령은 명령 바로 뒤가 트랙이다", dlp_scope(["set-phase", "t/x", "v1", "P1", "pass"]) == ("track", "t/x"))
    check("dlp 분류: 옵션이 트랙보다 앞이면 거부한다(argparse 와 다르게 읽을 수 있다)",
          dlp_scope(["set-phase", "--side", "logic", "t/x"])[0] == "refuse")
    check("dlp 분류: add-track 은 --branch 로 본다",
          dlp_scope(["add-track", "t/y", "--feature", "f", "--branch", "feat/y"]) == ("branch", "feat/y")
          and dlp_scope(["add-track", "t/y", "--branch=feat/z"]) == ("branch", "feat/z"))
    check("dlp 분류: 모르는 명령과 audit 은 파동 중에 거부한다", dlp_scope(["frobnicate"])[0] == "refuse"
          and dlp_scope(["audit"])[0] == "refuse")
    src_ = _dlp_source()
    names = set(re.findall(r'add_parser\("([a-z-]+)"\)', open(src_, encoding="utf-8").read())) if src_ else set()
    classified = set(DLP_READS) | set(DLP_TRACK_CMDS) | set(DLP_BRANCH_CMDS) | set(DLP_FREE_CMDS) | set(DLP_WAVE_REFUSED)
    check("dlp 분류: dlp.py 의 하위 명령은 전부 분류돼 있고 분류에만 있는 이름은 없다(새 명령은 분류한 뒤 받는다)",
          bool(names) and names == classified)
    s1, f1, m1, h9 = "1" * 40, "3" * 40, "2" * 40, "5" * 40
    bb = {"p2": {"start_sha": s1, "rehandovers": [{"from": f1, "merge_sha": "4" * 40, "merge_commit": m1}]}}
    check("재넘김 조각: 넘김 시작 ~ 병합 직전 커서, 병합 커밋 ~ HEAD 로 나눈다(dev 쪽 커밋과 병합 커밋은 빠진다)",
          p2_segments(bb, h9) == [(s1, f1), (m1, h9)])
    with tempfile.TemporaryDirectory() as td_:            # review-head — 닫기 검사와 같은 판정을 검토 직후에(cmd_review_head)
        rvs = "b" * 40
        good, short = os.path.join(td_, "c1.review.txt"), os.path.join(td_, "c2.review.txt")
        with open(good, "w", encoding="utf-8") as fh:
            fh.write(f"component: c1-x · reviewed: {rvs[:12]}\n지적 없음\n")
        with open(short, "w", encoding="utf-8") as fh:
            fh.write(f"component: c2-y · reviewed: {rvs[:9]}\n지적 없음\n")
        check("review-head: 첫 줄에 컴포넌트와 검토 커밋 앞 12자가 있으면 통과한다",
              main_(["review-head", "--file", good, "--component", "c1-x", "--reviewed", rvs]) == 0)
        check("review-head: 검토 커밋을 9자로 적으면 거부한다",
              main_(["review-head", "--file", short, "--component", "c2-y", "--reviewed", rvs]) == 1)
        check("review-head: 다른 컴포넌트의 원문이면 거부한다",
              main_(["review-head", "--file", good, "--component", "c9-z", "--reviewed", rvs]) == 1)
        check("review-head: 12자를 적었어도 검토 커밋과 다른 sha 면 거부한다(다른 커밋의 원문)",
              main_(["review-head", "--file", good, "--component", "c1-x", "--reviewed", "c" * 40]) == 1)

    print("[round] 프로젝트 경로(dlp paths)와 하네스 위치")
    kv_ = parse_paths("root=/r\ndocs=/r/docs/a/b\nstate=/r/docs/a/b/s.json  (없음)\nbundle_id=(미설정 — x)\n"
                      "layout.feature_root=src/features\ntool.dlp=/s/dlp.py  (번들)\nqa_cases=(미설정)  (없음)\n")
    check("paths: «  (없음)»·«  (번들)» 꼬리는 떼고 값을 남기며, 괄호만 된 값은 미설정(None)이다",
          kv_["state"] == "/r/docs/a/b/s.json" and kv_["bundle_id"] is None and kv_["tool.dlp"] == "/s/dlp.py"
          and kv_["qa_cases"] is None)
    configure(kv=kv_)
    check("paths: 절대경로를 레포 상대로 바꾸고 docs 와 그 조상·기능 뿌리·기능 시험 뿌리를 넓은 뿌리로 막는다",
          LEDGER_FILES[0] == "docs/a/b/s.json" and {"docs/a/b/", "docs/a/", "src/features/", "test/features/"} <= BROAD_ROOTS
          and RESULT_DIR == "docs/designs/dev-batch-results/" and bool(broad_problem("docs/a/", "write")))
    configure(kv=parse_paths(SELFTEST_PATHS))
    check("paths: 시험 레이아웃으로 되돌리면 진행판이 docs/dev/settings 아래다",
          LEDGER_FILES[0] == "docs/dev/settings/develop-looping-process-state.json" and TEST_ROOT == "test/")
    check("하네스: 스킬을 레포 안에 안 든 트리는 이 스크립트가 설치된 모음을 본다",
          harness_base(tempfile.gettempdir()) == COLLECTION_ROOT
          and dlp_py(tempfile.gettempdir()) == os.path.join(COLLECTION_ROOT, "skills", "develop-looping-process", "scripts", "dlp.py"))

    print("[round] 실제 git 으로(모형 저장소)")
    if shutil.which("git") is None:
        check("git 이 있다", False)
    else:
        _selftest_git(check)
    print("[round] env.sh(bash·zsh 로 source)")
    _selftest_env(check)

    if len(set(ran)) != len(ran):
        dup = sorted({n for n in ran if ran.count(n) > 1})
        fails.append(f"확인 이름이 겹친다: {dup[:3]}")
    if len(ran) != EXPECTED_CHECKS:
        fails.append(f"확인이 {len(ran)}건 돌았다 — 정확히 {EXPECTED_CHECKS}건이어야 한다(블록이 빠졌거나 더했으면 수를 맞춘다)")
    if fails:
        print(f"[round] selftest FAIL — {len(fails)}건 · {len(ran)}건 돎")
        for f in fails[-3:]:
            print("   ·", f)
        return 1
    print(f"[round] selftest PASS ({len(ran)}건 돎, 기대 {EXPECTED_CHECKS})")
    return 0


def _dlp_source():
    for p in (os.environ.get("DEV_BATCH_SELFTEST_DLP") or "", os.path.join(COLLECTION_ROOT, DLP_REL)):
        if p and os.path.isfile(p):
            return p
    return None


def _selftest_git(check):
    import contextlib
    import io
    tmp = tempfile.mkdtemp(prefix="round-selftest.")
    ident = ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL")
    keep = {k: os.environ.get(k) for k in ("DEV_BATCH_ROUND", "DEV_BATCH_PATHS") + TEST_KNOBS + ident}
    for k in TEST_KNOBS:
        os.environ.pop(k, None)
    # 프로젝트 경로 — 이 프로세스는 configure(kv=…) 로, env.sh 가 띄우는 round.py 는 DEV_BATCH_PATHS 파일로 같은 값을 읽는다.
    #   결정 기록 도구(tools.decisions)는 세션 묶기만 흉내 낸다(묶는 명령 목록을 시험한다).
    dec_stub = os.path.join(tmp, "tools", "decisions.py")
    os.makedirs(os.path.dirname(dec_stub), exist_ok=True)
    with open(dec_stub, "w", encoding="utf-8") as fh:
        fh.write(SELFTEST_DECISIONS)
    paths_txt = SELFTEST_PATHS + f"tool.decisions={dec_stub}\n"
    paths_file = os.path.join(tmp, "dlp-paths.txt")
    with open(paths_file, "w", encoding="utf-8") as fh:
        fh.write(paths_txt)
    os.environ["DEV_BATCH_PATHS"] = paths_file
    configure(kv=parse_paths(paths_txt))
    # handover 는 그 안에서 commit·merge 를 한다 — 이 기계의 git 신원 설정에 기대지 않는다
    os.environ.update({"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})
    try:
        def sh(cwd, *args):
            subprocess.run(args, cwd=cwd, check=True, capture_output=True)

        def put(path, txt):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as fh:
                fh.write(txt)

        G = ("git", "-c", "user.email=t@t", "-c", "user.name=t")
        origin = os.path.join(tmp, "origin.git")
        sh(tmp, "git", "init", "-q", "--bare", "-b", "dev", origin)
        main = os.path.join(tmp, "app")
        sh(tmp, "git", "clone", "-q", origin, main)
        sh(main, "git", "checkout", "-q", "-b", "dev")
        src = _dlp_source()
        check("selftest 가 쓸 dlp.py 를 찾았다", src is not None)
        if not src:
            return
        for rel in HARNESS_FILES:                     # 레포 안 스킬 모드 — 하네스가 .claude/ 아래에 있어 dev 가 새 판을 들일 수 있다
            if rel == DLP_REL:
                os.makedirs(os.path.dirname(os.path.join(main, ".claude", rel)), exist_ok=True)
                shutil.copy(src, os.path.join(main, ".claude", rel))
                act = os.path.join(os.path.dirname(src), "ac_trace.py")   # dlp.py 의 ac_check 가 부르는 대조기(AC_TRACE 주석)
                if os.path.isfile(act):
                    shutil.copy(act, os.path.join(os.path.dirname(os.path.join(main, ".claude", rel)), "ac_trace.py"))
            else:
                put(os.path.join(main, ".claude", rel), f"harness {rel}\n")
        put(os.path.join(main, LEDGER_FILES[0]), json.dumps({"schema_version": 1, "branches": {}, "tracks": [], "cross_cutting": []}))
        for rel, txt in (("lib/feature/b0/a.dart", "a\n"), ("lib/core/c.dart", "c\n"),
                         ("assets/i18n/ko.json", json.dumps({"a": {"b": "x"}, "c": "y", "e": {}, "k": 1, "l": [], "m": ["x"]})),
                         ("assets/i18n/en.json", json.dumps({"a": {"b": "x"}})),
                         ("ai_specs/old.md", "old\n"), ("docs/dev/b1/old.md", "b1 old\n"),
                         (".gitignore", f"docs/designs/\n{SELFTEST_VOLATILE}.lock\n")):
            put(os.path.join(main, rel), txt)
        menv = {**os.environ, "DLP_STATE": os.path.join(main, LEDGER_FILES[0]),
                "DLP_STATUS": os.path.join(main, LEDGER_FILES[1])}
        subprocess.run([sys.executable, dlp_py(main), "render"], env=menv, capture_output=True)
        sh(main, "git", "add", "-A")
        sh(main, *G, "commit", "-q", "-m", "base")
        sh(main, "git", "push", "-q", "-u", "origin", "dev")
        put(os.path.join(main, SELFTEST_VOLATILE), "{}\n")
        rt = os.path.join(tmp, "app-dev-round-x")
        sh(main, "git", "worktree", "add", "-q", "-b", "docs/dev-round-x", rt, "origin/dev")
        wt = os.path.join(tmp, "app-b0")
        sh(main, "git", "worktree", "add", "-q", "-b", "feat/b0", wt, "origin/dev")
        wt1 = os.path.join(tmp, "app-b1")
        sh(main, "git", "worktree", "add", "-q", "-b", "feat/b1", wt1, "origin/dev")
        rf = os.path.join(rt, "docs/designs/handoff/dev-round-x/round.json")
        rdir = os.path.dirname(rf)
        os.environ["DEV_BATCH_ROUND"] = rf
        rdlp = [sys.executable, dlp_py(rt)]
        # 수용조건 대조(dlp.py AC_TRACE)가 읽는 스펙·테스트 — 보호 영역 밖 임시 폴더에 둔다(트리 지문에 안 걸리게)
        acroot = os.path.join(tmp, "acroot")
        put(os.path.join(acroot, "ai_specs", "b0.md"), "# b0\n<!-- ac-prefix: BZ -->\n- BZ-01 · 성공하면 목록을 보인다\n")
        put(os.path.join(acroot, "test", "b0_test.dart"), "void main() { test('[BZ-01] 목록', () {}); }\n")
        renv = {**os.environ, "DLP_STATE": os.path.join(rt, LEDGER_FILES[0]),
                "DLP_STATUS": os.path.join(rt, LEDGER_FILES[1]), "DLP_AC_ROOT": acroot}

        def run_out(*argv):
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                try:
                    rc = main_(list(argv))
                except SystemExit as exc:
                    rc = exc.code
                except Exception as exc:          # 결함·변이로 터진 명령은 그 확인만 빨갛게 — 시험 전체가 죽지 않게
                    rc = 99
                    err.write(f"[예외] {exc!r}")
            return rc, err.getvalue()

        def run(*argv):
            return run_out(*argv)[0]

        def run_stdout(*argv):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                try:
                    rc = main_(list(argv))
                except SystemExit as exc:
                    rc = exc.code
                except Exception:                 # run_out 과 같은 이유
                    rc = 99
            return rc, out.getvalue()

        def refused_for(needle, *argv):
            """거부했고, 그 사유가 needle 이다 — 다른 이유로 빨개진 것을 통과로 세지 않는다."""
            rc, err = run_out(*argv)
            return rc == 1 and needle in err

        def broken_for(needle, *argv):
            rc, err = run_out(*argv)
            return rc == 2 and needle in err

        def dlp(*args):
            return subprocess.run(rdlp + list(args), env=renv, capture_output=True, text=True).returncode

        def spec_file(name, bid, branch, track, wtp, wave, extra="", stage="P1(계획)"):
            p = os.path.join(rdir, name)
            put(p, f"워크트리 : {os.path.realpath(wtp)}\n묶음     : {bid}\n브랜치   : {branch}\n트랙     : {track}\n"
                   f"리비전   : v1\n단계     : {stage}\n파동     : {wave}\n{extra}")
            return p

        def result_file(name, bid, track, wave, **over):
            p = os.path.join(rdir, name)
            res = {"bundle": bid, "track": track, "rev": "v1", "stage": "P1", "wave": wave, "p1": {"logic": "pass", "ui": "pass"},
                   "files": [f"ai_specs/{bid.lower()}.md"], "reused": [], "components": ["c1"], "cycles": [], "questions": [],
                   "lane": {"recommended": "full", "why": "w"}}
            res.update(over)
            put(p, json.dumps(res, ensure_ascii=False))
            return p

        check("메인 레포 안에서는 init 을 거부한다", run("--round", os.path.join(main, "docs/designs/r/round.json"),
                                                   "init", "--id", "dev-round-x") == 1)
        check("init 이 돈다", run("init", "--id", "dev-round-x", "--main-volatile", SELFTEST_VOLATILE) == 0)
        r = load(rf)
        check("회차 트리·진행판 PR 브랜치·하네스 해시 전부를 적는다", r["orchestrator"]["tree"] == os.path.realpath(rt)
              and r["orchestrator"]["branch"] == "docs/dev-round-x" and set(r["harness"]) == set(HARNESS_FILES))
        add0 = ("add-bundle", "--id", "B0", "--feature", "b0", "--title", "b0", "--track", "t/b0", "--rev", "v1",
                "--track-mode", "new", "--branch", "feat/b0", "--worktree", wt,
                "--write", "ai_specs/b0.md", "--write", "docs/dev/b0/", "--required", "ai_specs/b0.md",
                "--scratch", "docs/designs/b0/", "--owns", "lib/feature/b0/", "--shared", "assets/i18n/ko.json",
                "--merge-order", "1")
        check("add-bundle 이 돈다", run(*add0) == 0)
        check("같은 id 를 다시 올리면 거부한다", run(*add0) == 1)
        add1 = ("add-bundle", "--id", "B1", "--feature", "b1", "--title", "b1", "--track", "t/b1", "--rev", "v1",
                "--track-mode", "new", "--branch", "feat/b1", "--worktree", wt1, "--write", "ai_specs/b1.md",
                "--write", "docs/dev/b1/", "--required", "ai_specs/b1.md", "--merge-order", "2")
        check("다른 묶음이 겹치는 owns 를 쓰면 거부한다", run(*add1, "--owns", "lib/feature/b0/x/") == 1)
        check("계획 의존을 둔 둘째 묶음을 올린다", run(*add1, "--owns", "lib/feature/b1/", "--plan-depends", "B0") == 0)
        check("공동 계약을 소유 묶음에 건다", run("contract", "--path", "ai_specs/b0.md", "--owner", "B0") == 0)
        check("진행판에 트랙이 없으면 파동을 열지 않는다", run("wave", "open", "--bundles", "B0") == 1)
        dlp("add-track", "t/b0", "--feature", "b0", "--title", "b0", "--branch", "feat/b0")
        dlp("set-track-status", "t/b0", "active")
        check("진행판이 B0 의 P1 을 가리키면 preflight 통과", run("preflight", "--bundle", "B0") == 0)
        with open(os.path.join(wt, ".claude", HARNESS_FILES[4]), "a") as fh:
            fh.write("x\n")
        check("워커 트리의 하네스 파일 내용이 다르면 preflight 거부(사유: 하네스 판)",
              refused_for("하네스 판이 다르다", "preflight", "--bundle", "B0"))
        sh(wt, "git", "checkout", "-q", "--", ".claude/" + HARNESS_FILES[4])
        os.remove(os.path.join(wt, ".claude", HARNESS_FILES[5]))
        check("워커 트리에 하네스 파일이 없으면 preflight 거부(없음을 일치로 치지 않는다)",
              refused_for("하네스 파일이 워크트리에 없다", "preflight", "--bundle", "B0"))
        sh(wt, "git", "checkout", "-q", "--", ".claude/" + HARNESS_FILES[5])
        check("계획 의존이 승인 전이면 B1 은 preflight 에서 막힌다", run("preflight", "--bundle", "B1") == 1)
        check("넘김 전에는 P2 파동을 열지 않는다(사유: 넘김)",
              refused_for("넘김이 아직 없다", "wave", "open", "--bundles", "B0", "--stage", "P2"))
        check("워커 몫이 아닌 P3 파동은 열 수 없다(사유: 단계)", refused_for("P3 파동은 열 수 없다", "wave", "open", "--bundles", "B0", "--stage", "P3"))
        check("B0 로 P1 파동(W1)을 연다", run("wave", "open", "--bundles", "B0") == 0 and load(rf)["wave"]["id"] == "W1")
        env_sh = os.path.join(os.path.dirname(os.path.abspath(__file__)), "env.sh")

        def benv(script):
            e = {k: v for k, v in os.environ.items() if k not in TEST_KNOBS}
            e["DEV_BATCH_ROUND"] = rf
            e["DEV_BATCH_ANY_RUNNER"] = "1"          # 이 셸이 부르는 round.py 는 모형 회차 트리 밖 원본이다
            p = subprocess.run(["bash", "-c", f'source "{env_sh}"; {script}'], env=e, capture_output=True, text=True)
            return p.returncode, p.stdout + p.stderr
        rc, out = benv("dlp set-track-status t/b0 parked")
        check("파동이 열려 있으면 env.sh 의 dlp 가 진행판 쓰기를 거부한다", rc != 0 and "파동이 열려 있다" in out)
        rc, out = benv("dlp render")
        check("파동 중 render(뷰 다시 쓰기)는 쓰기 기록(journal)을 남기고 받는다(진행판이 그대로면 전후 해시가 같다)",
              rc == 0 and len(_read_json(guard_path(rf)).get("journal") or []) == 1
              and _read_json(guard_path(rf))["journal"][0]["before"] == _read_json(guard_path(rf))["journal"][0]["after"])
        rc, out = benv("dlp route >/dev/null && dlp render --check >/dev/null && dlp needs-human >/dev/null")
        check("파동 중에도 진행판 읽기(route·render --check·needs-human)는 된다", rc == 0)
        # ── F1: 회차를 쓰는 명령은 이 세션(CLAUDE_CODE_SESSION_ID)을 그 회차에 묶고, 읽기 전용은 묶지 않는다
        snap_bind = open(rf, "rb").read()   # preflight 가 회차 명세를 바꿔도 아래 검사에 번지지 않게 되돌린다
        sdir_ = os.path.join(tmp, "bind-sessions")
        sid_ = "99999999-aaaa-bbbb-cccc-000000000009"
        saved_b = {k: os.environ.get(k) for k in ("CLAUDE_CODE_SESSION_ID", "DECISIONS_SESSION_DIR")}
        os.environ.update({"CLAUDE_CODE_SESSION_ID": sid_, "DECISIONS_SESSION_DIR": sdir_})
        try:
            bound_path = os.path.join(sdir_, f"{sid_}.json")
            run_stdout("wave", "status")
            run_stdout("wave", "is-open")
            check("묶음: ★ 읽기 전용 `wave status`·`wave is-open` 은 세션을 묶지 않는다(읽기만 하는 세션이 오케스트레이터가 되지 않는다)",
                  not os.path.exists(bound_path))
            run_stdout("preflight", "--bundle", "B0")
            check("묶음: ★ 약한 명령 `preflight` 는 세션을 묶지 않는다(분석·검증 세션도 부르는 명령이다 — 약한 명령 전체는 아래 목록 대조가 잠근다)",
                  not os.path.exists(bound_path))
            check("묶음: ★ 묶는 명령 목록이 전부 실제 하위 명령이고, 읽기 전용·약한 명령(show·ready·preflight·collect·push·gate-check)은 없다",
                  _BIND_CMDS <= set(COMMANDS) and not _BIND_CMDS & {"show", "ready", "preflight", "collect", "push", "gate-check",
                                                                    "validate", "paths", "tool-path", "ledger-read"})
            rcb_, _ob = run_stdout("wave", "open", "--bundles", "B0")      # 열린 파동이 있어 거부되지만 회차를 쓰려던 시도다
            try:
                got_b = [x["round_dir"] for x in json.load(open(bound_path, encoding="utf-8"))["rounds"]]
            except (OSError, ValueError, KeyError):
                got_b = []
            check("묶음: ★ 강한 명령 `wave open` 을 치면 이 세션이 그 회차 폴더에 묶인다", got_b == [os.path.abspath(rdir)])
            os.remove(bound_path)
            rc9_, _o9 = run_stdout("record-dispatch", "--bundle", "B9", "--dispatch", "ctx_b9x1", "--spec-file", "/nonexistent")   # 거부
            check("묶음:   강한 명령이 거부돼도 회차를 쓰려던 시도면 묶는다", rc9_ != 0 and os.path.exists(bound_path))
            os.environ.pop("CLAUDE_CODE_SESSION_ID")
            os.remove(bound_path)
            rcn_, _on = run_stdout("wave", "open", "--bundles", "B0")
            check("묶음:   세션 id 가 없으면 아무것도 안 쓰고 명령은 그대로 돈다", not os.path.exists(bound_path) and rcn_ == rcb_)
        finally:
            for k_, v_ in saved_b.items():
                if v_ is None:
                    os.environ.pop(k_, None)
                else:
                    os.environ[k_] = v_
        with open(rf, "wb") as fh:
            fh.write(snap_bind)
        spec_ok = spec_file("spec-B0.md", "B0", "feat/b0", "t/b0", wt, "W1")
        spec_bad = spec_file("spec-bad.md", "B0", "feat/b1", "t/b0", wt, "W1")
        check("브랜치가 다른 spec 은 거부", run("dispatch-check", "--bundle", "B0", "--spec-file", spec_bad) == 1)
        check("맞는 spec 은 통과", run("dispatch-check", "--bundle", "B0", "--spec-file", spec_ok) == 0)
        check("디스패치를 적는다", run("record-dispatch", "--bundle", "B0", "--spec-file", spec_ok, "--dispatch", "ctx_abc123") == 0)
        check("같은 파동에서 다시 띄우지 않는다", run("dispatch-check", "--bundle", "B0", "--spec-file", spec_ok) == 1)
        put(os.path.join(wt, "ai_specs/b0.md"), "spec\n")
        put(os.path.join(wt, "docs/dev/b0/img/a.png"), "png\n")
        check("계획 산출만 있으면 check-p1 통과", run("check-p1", "--bundle", "B0") == 0)
        with open(os.path.join(wt, "lib/feature/b0/a.dart"), "a") as fh:
            fh.write("x\n")
        check("lib 를 고치면 check-p1 거부", run("check-p1", "--bundle", "B0") == 1)
        sh(wt, "git", "checkout", "-q", "--", "lib/feature/b0/a.dart")
        os.remove(os.path.join(wt, "ai_specs/old.md"))
        check("산출 밖 파일을 지우면 거부", run("check-p1", "--bundle", "B0") == 1)
        sh(wt, "git", "checkout", "-q", "--", "ai_specs/old.md")
        os.symlink("/etc/hosts", os.path.join(wt, "docs/dev/b0/link.md"))
        check("허용 경로 안이라도 심볼릭 링크면 거부", run("check-p1", "--bundle", "B0") == 1)
        os.remove(os.path.join(wt, "docs/dev/b0/link.md"))
        os.rename(os.path.join(wt, "ai_specs/b0.md"), os.path.join(wt, "ai_specs/b0.tmp"))
        check("필수 산출물이 없으면 거부", run("check-p1", "--bundle", "B0") == 1)
        os.rename(os.path.join(wt, "ai_specs/b0.tmp"), os.path.join(wt, "ai_specs/b0.md"))
        check("결과를 받기 전에는 파동을 닫지 않는다", run("wave", "close") == 1)
        bad_rev = result_file("result-B0-badrev.json", "B0", "t/b0", "W1", rev="v2")
        check("리비전이 다른 결과는 받지 않는다", run("collect", "--bundle", "B0", "--result-file", bad_rev) == 1)
        res0 = result_file("result-B0.json", "B0", "t/b0", "W1")
        check("계약에 맞는 결과를 받는다", run("collect", "--bundle", "B0", "--result-file", res0) == 0)
        with open(res0, "a") as fh:
            fh.write(" ")
        check("받은 뒤 결과 파일이 바뀌면 닫지 않는다", run("wave", "close") == 1)
        result_file("result-B0.json", "B0", "t/b0", "W1")
        with open(os.path.join(wt1, "lib/core/c.dart"), "a") as fh:
            fh.write("z\n")
        check("다른 워커 트리의 내용 변경은 보호 영역이 아니다(정직한 한계 — 잡지 않는다)", run("guard", "check") == 0)
        sh(wt1, "git", "checkout", "-q", "--", "lib/core/c.dart")
        put(os.path.join(main, SELFTEST_VOLATILE), '{"changed": true}\n')
        check("메인 레포의 main_volatile 경로(원격 게이트 기록) 갱신은 정확한 예외라 통과", run("guard", "check") == 0)
        ledger = os.path.join(rt, LEDGER_FILES[0])
        with open(ledger, "rb") as fh:
            ledger_before = fh.read()
        with open(ledger, "ab") as fh:
            fh.write(b" ")
        check("파동 중 회차 트리 진행판을 밟으면 guard 가 잡는다", run("guard", "check") == 1)
        check("파동 중 진행판 침범이 있으면 닫지 않는다", run("wave", "close") == 1)
        with open(ledger, "wb") as fh:
            fh.write(ledger_before)
        sh(wt, *G, "add", "ai_specs/b0.md")
        sh(wt, *G, "commit", "-q", "-m", "spec")
        check("계획 산출이라도 커밋하면 check-p1 거부", run("check-p1", "--bundle", "B0") == 1)
        check("파동 중 묶음 브랜치가 움직이면 guard 가 잡는다", run("guard", "check") == 1)
        sh(wt, "git", "reset", "-q", "--soft", "HEAD~1")
        sh(wt, "git", "reset", "-q")
        put(os.path.join(main, "stray.txt"), "x\n")
        check("메인 레포에 다른 새 파일이 생기면 잡는다", run("guard", "check") == 1)
        os.remove(os.path.join(main, "stray.txt"))
        rcw, errw = run_out("wave", "close")
        check("다 되돌리면 W1 을 닫는다(is-open 은 «닫힘» 전용 값)", rcw == 0 and run("wave", "is-open") == WAVE_CLOSED_RC)
        check("파동을 다 닫으면 출력에 /compact 안내가 정확히 한 줄 있다(문구 고정)",
              errw.count(COMPACT_HINT) == 1 and COMPACT_HINT == "결정은 decide 로 적었는지 확인한 뒤 지금 /compact 를 치면 좋습니다")
        rcw2, errw2 = run_out("wave", "close")
        check("파동이 이미 닫혀 있으면 안내도 없다(닫지 않았는데 /compact 를 권하지 않는다)", rcw2 == 1 and COMPACT_HINT not in errw2)
        rc, out = benv("dlp render")
        check("파동을 닫으면 env.sh 의 dlp 가 진행판 쓰기를 받는다(닫힘 rc 를 «모른다» 로 읽지 않는다)", rc == 0)
        check("계획 승인을 W1 결과와 산출물 다이제스트에 연결한다", run("approve-p1", "--bundle", "B0", "--by", "u", "--at", "2026-10-05") == 0)
        r = load(rf)
        check("공동 계약 다이제스트가 고정된다", bool(r["contracts"][0]["digest"]) and len(r["contracts"][0]["digest"]) == 16)
        check("승인은 한 번만 연결한다", run("approve-p1", "--bundle", "B0", "--by", "u", "--at", "2026-10-05") == 1)
        for args in (("set-phase", "t/b0", "v1", "P1", "pass", "--side", "logic"),
                     ("set-phase", "t/b0", "v1", "P1", "pass", "--side", "ui"),
                     ("set-lane", "t/b0", "v1", "full", "--by", "u", "--at", "2026-10-05", "--recommended", "full"),
                     ("approve", "t/b0", "v1", "--logic", "--ui", "--at", "2026-10-05", "--rois-digest", "d",
                      "--ac-spec", "ai_specs/b0.md"),   # 수용조건 대조 표지 리비전(dlp.py AC_TRACE)은 승인이 조건 ID 를 동결한다
                     ("add-track", "t/b1", "--feature", "b1", "--title", "b1", "--branch", "feat/b1"),
                     ("set-track-status", "t/b1", "active")):
            dlp(*args)
        check("진행판에서 이미 승인된 리비전은 이 판이 받지 않는다(사유: 승인 전 리비전만 — 로직만 승인된 트랙의 I-A 막힘을 피한다)",
              refused_for("승인 전 리비전만", "preflight", "--bundle", "B0"))
        check("공동 계약 사본을 넣기 전에는 B1 preflight 가 막힌다", run("preflight", "--bundle", "B1") == 1)
        check("deliver 가 고정본을 B1 트리의 입력 자리에 넣는다", run("deliver", "--bundle", "B1") == 0
              and os.path.isfile(os.path.join(wt1, INPUT_DIR + "ai_specs/b0.md")))
        check("사본이 들어간 B1 은 preflight 통과(gitignore 자리라 계획 산출 검사에 안 걸린다)", run("preflight", "--bundle", "B1") == 0)
        with open(os.path.join(wt1, INPUT_DIR + "ai_specs/b0.md"), "a") as fh:
            fh.write("tamper\n")
        check("사본이 고정본과 다르면 preflight 거부", run("preflight", "--bundle", "B1") == 1)
        check("deliver 로 다시 맞춘다", run("deliver", "--bundle", "B1") == 0 and run("preflight", "--bundle", "B1") == 0)
        with open(os.path.join(wt, "ai_specs/b0.md"), "a") as fh:
            fh.write("after approval\n")
        check("소유 묶음 트리의 계약이 승인 뒤 바뀌면 deliver 거부", run("deliver", "--bundle", "B1") == 1)
        put(os.path.join(wt, "ai_specs/b0.md"), "spec\n")
        check("B1 로 W2 파동을 연다", run("wave", "open", "--bundles", "B1") == 0 and load(rf)["wave"]["id"] == "W2")
        spec1 = spec_file("spec-B1.md", "B1", "feat/b1", "t/b1", wt1, "W2")
        check("B1 디스패치를 적는다(입력 사본이 기록된다)", run("record-dispatch", "--bundle", "B1", "--spec-file", spec1, "--dispatch", "ctx_b1a") == 0
              and "ai_specs/b0.md" in load(rf)["bundles"][1]["dispatches"][0]["inputs"])
        res1 = result_file("result-B1-W2.json", "B1", "t/b1", "W2")
        put(os.path.join(wt1, "ai_specs/b1.md"), "b1 spec\n")
        check("B1 결과를 받는다", run("collect", "--bundle", "B1", "--result-file", res1) == 0)
        check("워커 종료 확인 없이는 파동을 거두지 않는다", run("wave", "abort", "--why", "test") == 1)
        check("워커 종료를 확인하고 W2 를 거둔다", run("wave", "abort", "--why", "test", "--workers-stopped") == 0)
        check("거둔 파동의 결과로는 승인을 연결하지 않는다(사유: 받아들인 파동이 아님)",
              refused_for("받아들인(accepted) 파동의 계획 결과가 없다", "approve-p1", "--bundle", "B1", "--by", "u", "--at", "2026-10-05"))
        check("다시 W3 를 연다", run("wave", "open", "--bundles", "B1") == 0 and load(rf)["wave"]["id"] == "W3")
        check("거둔 파동의 옛 결과로는 W3 를 닫지 않는다", run("wave", "close") == 1)
        check("W3 에서 옛 파동(W2) spec 은 넘기지 않는다(사유: 파동)",
              refused_for("spec 의 파동(W2)", "dispatch-check", "--bundle", "B1", "--spec-file", spec1))
        spec1_w3 = spec_file("spec-B1-W3.md", "B1", "feat/b1", "t/b1", wt1, "W3")
        check("W3 에서는 다시 띄울 수 있다", run("record-dispatch", "--bundle", "B1", "--spec-file", spec1_w3, "--dispatch", "ctx_b1b") == 0)
        check("거둔 파동(W2)의 옛 결과는 W3 결과로 받지 않는다(사유: 파동)",
              refused_for("결과의 wave('W2')", "collect", "--bundle", "B1", "--result-file", res1))
        res1_w3 = result_file("result-B1-W3.json", "B1", "t/b1", "W3")
        check("W3 결과를 받고 W3 를 닫는다", run("collect", "--bundle", "B1", "--result-file", res1_w3) == 0
              and run("wave", "close") == 0)
        with open(os.path.join(wt1, "ai_specs/b1.md"), "a") as fh:
            fh.write("edited after close\n")
        check("파동을 닫은 뒤 산출물이 바뀌면 승인을 연결하지 않는다(사유: 닫은 뒤 변경)",
              refused_for("파동을 닫은 뒤 산출물이 바뀌었다", "approve-p1", "--bundle", "B1", "--by", "u", "--at", "2026-10-05"))
        put(os.path.join(wt1, "ai_specs/b1.md"), "b1 spec\n")
        os.remove(os.path.join(wt1, "docs/dev/b1/old.md"))
        check("파동을 닫은 뒤 쓰기 경로 안 추적 파일을 지워도 승인을 연결하지 않는다(사유: 닫은 뒤 변경)",
              refused_for("파동을 닫은 뒤 산출물이 바뀌었다", "approve-p1", "--bundle", "B1", "--by", "u", "--at", "2026-10-05"))
        sh(wt1, "git", "checkout", "-q", "--", "docs/dev/b1/old.md")
        check("SKILL.md 대로 pass·pass 결과와 질문을 진행판에 옮긴다",
              all(dlp(*x) == 0 for x in (("set-phase", "t/b1", "v1", "P1", "pass", "--side", "logic"),
                                         ("set-phase", "t/b1", "v1", "P1", "pass", "--side", "ui"),
                                         ("add-block", "t/b1", "v1", "--id", "Q1", "--user-literal", "q"))))
        check("옮긴 뒤 route 가 STOP 이면 재계획 파동을 열지 않는다(사유: route — 복구법을 알려 준다)",
              refused_for("resolve-block", "wave", "open", "--bundles", "B1"))
        check("SKILL.md «재계획» 대로 답을 받은 ⛔ 를 닫고 P1 을 wip 로 되돌린다",
              dlp("resolve-block", "t/b1", "v1", "--id", "Q1", "--resolution", "a") == 0
              and dlp("set-phase", "t/b1", "v1", "P1", "wip", "--side", "logic") == 0)
        check("B1 로 W4 를 열고 띄운다", run("wave", "open", "--bundles", "B1") == 0
              and run("record-dispatch", "--bundle", "B1", "--dispatch", "ctx_b1c",
                      "--spec-file", spec_file("spec-B1-W4.md", "B1", "feat/b1", "t/b1", wt1, "W4")) == 0)
        check("W4 를 거둔다", run("wave", "abort", "--why", "test", "--workers-stopped") == 0)
        check("마지막 계획 시도(W4)를 거뒀으면 앞서 받아들인 W3 결과로 승인하지 않는다(사유: 마지막 시도)",
              refused_for("마지막 계획 시도", "approve-p1", "--bundle", "B1", "--by", "u", "--at", "2026-10-05"))
        check("B1 로 W5 를 열고 띄운다", run("wave", "open", "--bundles", "B1") == 0
              and run("record-dispatch", "--bundle", "B1", "--dispatch", "ctx_b1d",
                      "--spec-file", spec_file("spec-B1-W5.md", "B1", "feat/b1", "t/b1", wt1, "W5")) == 0)
        wip = result_file("result-B1-W5.json", "B1", "t/b1", "W5", p1={"logic": "wip", "ui": "pass"})
        check("미완(wip) 결과도 받는다", run("collect", "--bundle", "B1", "--result-file", wip) == 0)
        check("W5 를 닫는다", run("wave", "close") == 0)
        check("진행판은 한 리비전에 wip 를 하나만 받는다(그래서 미완 결과는 logic 만 wip 로 옮긴다)",
              dlp("set-phase", "t/b1", "v1", "P1", "wip", "--side", "ui") != 0)
        check("미완 결과로는 승인을 연결하지 않는다(사유: 미완)",
              refused_for("미완", "approve-p1", "--bundle", "B1", "--by", "u", "--at", "2026-10-05"))
        check("넘김 전에는 check-scope 가 P2 구간을 모른다(사유: 넘김)",
              refused_for("아직 P2 로 넘기지 않았다", "check-scope", "--bundle", "B0"))
        check("digest 는 16자를 낸다", run("digest", "--bundle", "B0", "--file", "ai_specs/b0.md") == 0)
        wt2 = os.path.join(tmp, "app-b2")
        sh(main, "git", "worktree", "add", "-q", "-b", "feat/b2", wt2, "origin/dev")
        check("리비전 v2 묶음을 올린다", run("add-bundle", "--id", "B2", "--feature", "b2", "--title", "b2", "--track", "t/b2",
                                            "--rev", "v2", "--track-mode", "new", "--branch", "feat/b2", "--worktree", wt2,
                                            "--write", "ai_specs/b2.md", "--required", "ai_specs/b2.md", "--merge-order", "3") == 0)
        dlp("add-track", "t/b2", "--feature", "b2", "--title", "b2", "--branch", "feat/b2")
        dlp("set-track-status", "t/b2", "active")
        check("진행판 트랙의 현재 리비전(v1)이 명세(v2)와 다르면 preflight 거부",
              refused_for("current_rev", "preflight", "--bundle", "B2"))
        os.environ["DEV_BATCH_ANY_RUNNER"] = "1"
        check("시험용 손잡이(DEV_BATCH_ANY_RUNNER)가 켜져 있으면 preflight 거부", run("preflight", "--bundle", "B1") == 1)
        os.environ.pop("DEV_BATCH_ANY_RUNNER", None)
        _selftest_partial(check, locals())
        _selftest_p2(check, locals())
    finally:
        for k, v in keep.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(tmp, ignore_errors=True)


def _selftest_partial(check, c):
    """파동 일부 닫기 · 파동 중 진행판 쓰기(트랙 단위 허용·쓰기 기록) · 옛 형식 컴포넌트 대응표 · 워커 유실 보관(P1).
    _selftest_git 의 모형 회차를 이어 쓴다 — 회차 트리가 dev 를 들이기 전이라 기준 커밋에서 새 묶음(B3·B4·B5)을 세울 수 있다."""
    sh, put, run, refused_for = c["sh"], c["put"], c["run"], c["refused_for"]
    spec_file, result_file, dlp, benv = c["spec_file"], c["result_file"], c["dlp"], c["benv"]
    main, rt, rf, rdir, tmp = c["main"], c["rt"], c["rf"], c["rdir"], c["tmp"]
    wts, oks = {}, []
    for order, bid in ((4, "B3"), (5, "B4"), (6, "B5")):
        low = bid.lower()
        w_ = os.path.join(tmp, f"app-{low}")
        sh(main, "git", "worktree", "add", "-q", "-b", f"feat/{low}", w_, "origin/dev")
        wts[bid] = w_
        oks.append(run("add-bundle", "--id", bid, "--feature", low, "--title", low, "--track", f"t/{low}", "--rev", "v1",
                       "--track-mode", "new", "--branch", f"feat/{low}", "--worktree", w_,
                       "--write", f"ai_specs/{low}.md", "--write", f"docs/dev/{low}/",
                       "--required", f"ai_specs/{low}.md", "--owns", f"lib/feature/{low}/", "--merge-order", str(order)) == 0)
        oks.append(dlp("add-track", f"t/{low}", "--feature", low, "--title", low, "--branch", f"feat/{low}") == 0)
        oks.append(dlp("set-track-status", f"t/{low}", "active") == 0)
        put(os.path.join(w_, f"ai_specs/{low}.md"), f"{low} spec\n")
    check("일부 닫기 시험용 묶음 셋(B3·B4·B5)과 진행판 트랙을 올린다", all(oks))

    def dispatch(bid, wid, n):
        return run("record-dispatch", "--bundle", bid, "--dispatch", f"ctx_{bid.lower()}x{n}", "--spec-file",
                   spec_file(f"spec-{bid}-{wid}.md", bid, f"feat/{bid.lower()}", f"t/{bid.lower()}", wts[bid], wid)) == 0

    check("B3·B4 로 P1 파동을 연다", run("wave", "open", "--bundles", "B3,B4") == 0)
    wid = (load(rf).get("wave") or {}).get("id") or "W0"
    check("  두 묶음에 워커를 띄운 것으로 적는다", dispatch("B3", wid, 1) and dispatch("B4", wid, 1))
    r3 = result_file(f"result-{wid}-B3.json", "B3", "t/b3", wid)
    check("B3 결과를 받는다", run("collect", "--bundle", "B3", "--result-file", r3) == 0)
    r4 = result_file(f"result-{wid}-B4.json", "B4", "t/b4", wid, components=["L1 ListModel", "C2 오버레이"])
    check("옛 형식 컴포넌트 이름(설명형)은 대응표 없이 받지 않는다(사유: --component-ids 로 받는 길을 알려 준다)",
          refused_for("--component-ids", "collect", "--bundle", "B4", "--result-file", r4))
    bad_map, good_map = os.path.join(rdir, "map-bad.json"), os.path.join(rdir, "map-good.json")
    put(bad_map, json.dumps({"L1 ListModel": "l1-list-model"}, ensure_ascii=False))
    put(good_map, json.dumps({"L1 ListModel": "l1-list-model", "C2 오버레이": "c2-overlay"}, ensure_ascii=False))
    check("대응표가 결과의 이름을 다 덮지 않으면 받지 않는다(사유: 대응표가 결과의 이름과 다르다)",
          refused_for("대응표가 결과의 이름과 다르다", "collect", "--bundle", "B4", "--result-file", r4, "--component-ids", bad_map))
    check("대응표를 주면 옛 형식 결과를 받고 그 대응표를 디스패치에 남긴다",
          run("collect", "--bundle", "B4", "--result-file", r4, "--component-ids", good_map) == 0
          and (wave_dispatch(bundle_of(load(rf), "B4"), wid) or {}).get("component_ids", {}).get("C2 오버레이") == "c2-overlay")
    check("워커 유실 보관: 계획 단계의 미커밋 산출물은 지우지 않는다(사유: 결과 자체)",
          refused_for("계획 단계(P1)의 미커밋 산출물은 결과 자체", "interrupted-save", "--bundle", "B4", "--clean"))
    keep = os.path.join(wts["B4"], RESULT_DIR, f"interrupted-{wid}")
    man = _read_json(os.path.join(keep, "manifest.json")) if run("interrupted-save", "--bundle", "B4") == 0 else None
    check("워커 유실 보관: 계획 단계는 보관·대조만 한다(산출물은 트리에 그대로)",
          isinstance(man, dict) and "ai_specs/b4.md" in man.get("paths", {})
          and os.path.isfile(os.path.join(keep, "files", "ai_specs/b4.md"))
          and os.path.isfile(os.path.join(wts["B4"], "ai_specs/b4.md")) and run("check-p1", "--bundle", "B4") == 0)
    check("워커 유실 보관: 같은 파동의 보관본을 덮지 않는다(사유: 보관 자리가 이미 있다)",
          refused_for("보관 자리가 이미 있다", "interrupted-save", "--bundle", "B4"))
    # ── 일부 닫기
    check("남은 묶음이 아닌 묶음은 닫지 않는다(사유: 남은 묶음이 아니다)",
          refused_for("남은 묶음", "wave", "close", "--bundles", "B9"))
    check("wave abort 는 묶음을 골라 거두지 않는다(사유: close --bundles 로 닫은 뒤 거둔다)",
          c["broken_for"]("남은 묶음 전부를 거둔다", "wave", "abort", "--bundles", "B3", "--why", "x", "--workers-stopped"))
    rcp, errp = c["run_out"]("wave", "close", "--bundles", "B3")
    check("B3 만 먼저 닫는다 — 파동은 B4 로 계속 열려 있다",
          rcp == 0 and (load(rf).get("wave") or {}).get("bundles") == ["B4"])
    check("일부만 닫아도 출력에 /compact 안내가 정확히 한 줄 있다", errp.count(COMPACT_HINT) == 1)
    r_ = load(rf)
    d3 = wave_dispatch(bundle_of(r_, "B3"), wid) or {}
    g_ = _read_json(guard_path(rf)) or {}
    check("  먼저 닫은 B3 의 결과는 받아들인 것이고 닫을 때 산출물 지문이 남는다",
          d3.get("accepted") is True and isinstance(d3.get("closed_digests"), dict)
          and [x.get("bundles") for x in (r_.get("wave") or {}).get("closed") or []] == [["B3"]])
    snap = g_.get("snapshot") or {}
    check("  보호 영역 지문을 남은 묶음(B4) 기준으로 다시 뜬다(B3 의 브랜치 ref·진행판 기록은 빠진다)",
          g_.get("bundles") == ["B4"] and set(snap.get(LEDGER_SCOPE) or {}) == {"트랙 t/b4", "브랜치 feat/b4"}
          and "refs/heads/feat/b4" in (snap.get("회차 트리") or {}).get("refs", {})
          and "refs/heads/feat/b3" not in (snap.get("회차 트리") or {}).get("refs", {}) and g_.get("journal") == [])
    # ── 파동 중 진행판 쓰기 — 열린 묶음은 막고, 먼저 닫은 묶음·파동 밖 묶음은 받아 기록한다
    rc, out = benv("dlp set-phase t/b4 v1 P1 pass --side logic")
    check("파동 중 열린 묶음(B4)의 트랙 쓰기는 거부한다(사유: 트랙 t/b4 은 열린 파동)", rc != 0 and "트랙 t/b4 은 열린 파동" in out)
    rc, out = benv("dlp set-sim feat/b4 UDID-X")
    check("파동 중 열린 묶음(B4)의 브랜치 쓰기도 거부한다(사유: 브랜치 feat/b4 은 열린 파동)",
          rc != 0 and "브랜치 feat/b4 은 열린 파동" in out)
    rc, out = benv("dlp set-phase --side logic t/b3 v1 P1 pass")
    check("트랙을 명령 바로 뒤에 적지 않은 쓰기는 파동 중에 거부한다(사유: 명령 바로 뒤)", rc != 0 and "명령 바로 뒤" in out)
    rc, out = benv("dlp audit")
    check("파동 중 audit(회차 트리에 보고서를 쓴다)는 거부한다(사유: 보호 영역)", rc != 0 and "보호 영역" in out)
    rc, out = benv("dlp set-phase t/b3 v1 P1 pass --side logic && dlp set-phase t/b3 v1 P1 pass --side ui")
    jr = (_read_json(guard_path(rf)) or {}).get("journal") or []
    check("먼저 닫은 B3 의 트랙은 파동 중에도 쓰고, 쓰기 전후 해시를 기록으로 남긴다",
          rc == 0 and len(jr) == 2 and jr[0]["after"] == jr[1]["before"] and jr[0]["before"] != jr[1]["after"])
    check("  그 기록으로 설명되는 진행판 변경은 보호 영역 대조를 통과한다", run("guard", "check") == 0)
    check("먼저 닫은 B3 은 파동이 열린 채로 계획 승인을 연결한다",
          run("approve-p1", "--bundle", "B3", "--by", "u", "--at", "2026-10-05") == 0)
    ledger = os.path.join(rt, LEDGER_FILES[0])
    with open(ledger, "rb") as fh:
        raw = fh.read()
    with open(ledger, "ab") as fh:
        fh.write(b" ")
    check("파동 중 env.sh 를 거치지 않고 진행판을 고치면 보호 영역 대조가 잡는다(사유: 쓰기 기록으로 설명되지 않는다)",
          refused_for("설명되지 않는다", "guard", "check"))
    rc, out = benv("dlp set-phase t/b5 v1 P1 wip --side logic")
    check("  그 뒤에는 파동 밖 트랙 쓰기도 받지 않는다(사유: env.sh 밖에서 바뀌었다)", rc != 0 and "env.sh 밖에서 바뀌었다" in out)
    check("  그 상태로는 남은 묶음도 닫지 않는다(사유: 보호 영역)", refused_for("보호 영역", "wave", "close"))
    with open(ledger, "wb") as fh:
        fh.write(raw)
    check("남은 B4 를 닫으면 파동이 닫힌다(다시 뜬 지문과 쓰기 기록을 대조한다)",
          run("wave", "close") == 0 and run("wave", "is-open") == WAVE_CLOSED_RC)
    check("B4 는 대응표의 새 id 로 계획 승인을 연결하고 계획서 이름을 같이 남긴다",
          run("approve-p1", "--bundle", "B4", "--by", "u", "--at", "2026-10-05") == 0
          and bundle_of(load(rf), "B4")["p1_approval"]["components"] == ["l1-list-model", "c2-overlay"]
          and bundle_of(load(rf), "B4")["p1_approval"].get("component_names", {}).get("c2-overlay") == "C2 오버레이")
    # ── 일부 닫기 뒤 남은 묶음을 거둬도 먼저 닫은 묶음의 결과는 받은 것이다(디스패치마다 표시)
    check("B5·B1 로 P1 파동을 연다", run("wave", "open", "--bundles", "B5,B1") == 0)
    wid2 = (load(rf).get("wave") or {}).get("id") or "W0"
    wts["B1"] = c["wt1"]
    ok_d = dispatch("B5", wid2, 2) and run("record-dispatch", "--bundle", "B1", "--dispatch", "ctx_b1x2", "--spec-file",
                                            spec_file(f"spec-B1-{wid2}.md", "B1", "feat/b1", "t/b1", c["wt1"], wid2)) == 0
    r5 = result_file(f"result-{wid2}-B5.json", "B5", "t/b5", wid2)
    check("B5 결과를 받고 B5 만 먼저 닫는다", ok_d and run("collect", "--bundle", "B5", "--result-file", r5) == 0
          and run("wave", "close", "--bundles", "B5") == 0)
    check("남은 B1 을 거둔다(워커 종료 확인)", run("wave", "abort", "--why", "test", "--workers-stopped") == 0
          and [w["result"] for w in load(rf)["waves"] if w["id"] == wid2] == ["aborted"])
    rr_ = load(rf)
    check("  거둔 파동이어도 먼저 닫은 B5 의 결과는 받아들인 것이고, 남은 B1 의 결과는 거둔 것이다",
          dispatch_accepted(rr_, wave_dispatch(bundle_of(rr_, "B5"), wid2))
          and not dispatch_accepted(rr_, wave_dispatch(bundle_of(rr_, "B1"), wid2)))
    check("  그래서 B5 는 계획 승인을 연결하고 명세 검사도 통과한다",
          run("approve-p1", "--bundle", "B5", "--by", "u", "--at", "2026-10-05") == 0 and run("validate") == 0)
    # ── 첫 판·둘째 판 회차가 옛 형식 결과를 이미 받아 둔 경우 — 승인 때 대응표를 준다
    r_ = load(rf)
    b5 = bundle_of(r_, "B5")
    old_res = result_file(f"result-{wid2}-B5-old.json", "B5", "t/b5", wid2, components=["화면 A", "화면 B"])
    d5 = wave_dispatch(b5, wid2)
    d5.update(result_file=old_res, result_digest=sha256_file(old_res), closed_digests=plan_output_digests(b5))
    b5["p1_approval"] = None
    save(rf, r_)
    check("옛 판이 대응표 없이 받아 둔 설명형 결과는 승인을 연결하지 않는다(사유: --component-ids 안내)",
          refused_for("--component-ids", "approve-p1", "--bundle", "B5", "--by", "u", "--at", "2026-10-05"))
    m5 = os.path.join(rdir, "map-b5.json")
    put(m5, json.dumps({"화면 A": "screen-a", "화면 B": "screen-b"}, ensure_ascii=False))
    check("  승인 때 대응표를 주면 계획 파동을 다시 돌리지 않고 새 id 로 연결한다",
          run("approve-p1", "--bundle", "B5", "--by", "u", "--at", "2026-10-05", "--component-ids", m5) == 0
          and bundle_of(load(rf), "B5")["p1_approval"]["components"] == ["screen-a", "screen-b"])


def _selftest_p6_rehandover(check, c):
    """P6 파동(확정 GAP 고정 → 열기 → 수정·회귀 테스트 검사 → 닫기 → push·gate-check)과 재넘김(dev 다시 받기 → 조각으로
    센 범위·영수증·커버리지 → 충돌·재개·거두기). _selftest_p2 가 게이트까지 보낸 B0(HEAD = rr)를 이어 쓴다."""
    sh, put, run, run_stdout = c["sh"], c["put"], c["run"], c["run_stdout"]
    refused_for, broken_for, spec_file, dlp = c["refused_for"], c["broken_for"], c["spec_file"], c["dlp"]
    wt, rf, rdir, rt, main, RD = c["wt"], c["rf"], c["rdir"], c["rt"], c["main"], c["RD"]
    wc, reset, receipt_files, result, cur = c["wc"], c["reset"], c["receipt_files"], c["result"], c["cur"]
    b0, open_wave_id, dev_commit, close_refused = c["b0"], c["open_wave_id"], c["dev_commit"], c["close_refused"]
    rr, nc1, nc2, c4, c5, c6 = c["rr"], c["nc1"], c["nc2"], c["c4"], c["c5"], c["c6"]
    TAG = "@Tags(['regression'])\nlibrary;\n"
    ledger_paths = [os.path.join(rt, rel) for rel in LEDGER_FILES]
    ledger_keep = []
    for lp in ledger_paths:
        with open(lp, "rb") as fh:
            ledger_keep.append(fh.read())

    def route_skill():
        mod = _load_dlp(rt)
        hits = [x for x in mod.route(mod.load_state(ledger_paths[0])) if x.get("branch") == "feat/b0"]
        return hits[0].get("skill") if hits else None

    def p6result(head, commits, fixes, **over):
        res = {"bundle": "B0", "track": "t/b0", "rev": "v1", "stage": "P6", "wave": cur["wave"], "status": "complete",
               "head": head, "commits": commits, "fixes": fixes,
               "tests": [{"cmd": "flutter test test/feature/b0/", "result": "pass"}],
               "red": [{"test": "G1·G2 회귀", "cmd": "flutter test test/feature/b0/g1_test.dart", "observed": "2 failed"}],
               "questions": [], "scope_corrections": {}}
        res.update(over)
        if res.get("fixes") is None:
            res.pop("fixes")
        put(os.path.join(wt, RESULT_DIR, result_file_name("B0", "P6", cur["wave"])), json.dumps(res, ensure_ascii=False))

    last6 = {}

    def p6work(tag_ok=True, fixes_over=None, extra=(), **over):
        """정상 갭 수정 — G1(회귀 테스트 → 수정), G2(회귀 테스트 → 수정). extra 는 그 뒤 커밋들."""
        reset(cur["S"])
        t1 = wc({"test/feature/b0/g1_test.dart": TAG + "g1\n"}, "G1 회귀 테스트")
        f1 = wc({"lib/feature/b0/x.dart": "x-g1\n"}, "G1 수정")
        t2 = wc({"test/feature/b0/g2_test.dart": (TAG if tag_ok else "library;\n") + "g2\n"}, "G2 회귀 테스트")
        f2 = wc({"lib/feature/b0/y.dart": "y-g2\n"}, "G2 수정")
        last6["c"] = (t1, f1, t2, f2)
        for files in extra:
            wc(files, "더 커밋")
        head = head_of(wt)
        fixes = [{"id": "G1", "commits": [t1, f1], "tests": ["test/feature/b0/g1_test.dart:3"]},
                 {"id": "G2", "commits": [t2, f2], "tests": ["test/feature/b0/g2_test.dart"]}]
        if fixes_over:
            fixes = fixes_over(fixes, (t1, f1, t2, f2))
        if "fixes" in over:
            fixes = over.pop("fixes")
        p6result(head, range_commits(wt, cur["S"], head), fixes, **over)
        return head

    def close6(needle):
        return run("collect", "--bundle", "B0", "--from-worktree") == 0 and refused_for(needle, "wave", "close")

    # ── P6 — 확정 GAP 고정
    src = os.path.join(rdir, "p5-gaps.md")
    put(src, "G1 · G2 — 시나리오 감사 1라운드 확정\n")
    check("P6: 진행판 route 가 갭 수정을 가리키기 전에는 확정 GAP 을 고정하지 않는다(사유: route)",
          refused_for("갭 수정(P6)을 가리키지 않는다", "p6-gaps", "--bundle", "B0", "--gap", "G1", "--gap", "G2", "--source", src))
    # add-track 이 만든 리비전은 검증 정책(dlp.py VERIFY_RULE)과 1라운드 종료(dlp.py CLOSE_RULE) 표지가
    #   붙는다 — P3~P5 는 라운드(add-cycle --verifier-count)를 적고 가장 최근 라운드 HIGH 가 0 이면 1라운드에서도 마친다.
    #   P5 마지막 라운드의 MED 2 는 확정 GAP 이라(--gaps 2) 마무리 정리 대상이 아니고 P6 가 닫는다.
    rnd0 = ("--high", "0", "--medium", "0", "--low", "0", "--verifier-count", "3")
    oks = [dlp(*x) == 0 for x in (
        ("add-evidence", "t/b0", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", rr, "--command", "ci"),
        ("set-head", "t/b0", "v1", rr),
        ("set-phase", "t/b0", "v1", "P2", "pass", "--side", "logic"),
        # add-track 이 만든 리비전에는 수용조건 대조 표지(dlp.py AC_TRACE)도 붙는다 — P2 를 닫기 전에 대조 기록 ·
        #   RED 기록 · 계획-테스트 대조 리뷰(격리 1명)를 적는다.
        ("add-evidence", "t/b0", "v1", "ac_check", "--spec", "ai_specs/b0.md", "--head-commit", rr),
        ("add-evidence", "t/b0", "v1", "regression", "--phase", "P2", "--test-ref", "test/b0_test.dart", "--red-proven",
         "--note", "RED 확인"),
        ("add-evidence", "t/b0", "v1", "review", "--phase", "P2", "--scope", "ac-trace", "--verdict", "SOUND",
         "--verifier-count", "1", "--head-commit", rr),
        ("set-phase", "t/b0", "v1", "P2", "pass", "--side", "ui"),
        ("add-cycle", "t/b0", "v1", "--phase", "P3", *rnd0),
        ("add-evidence", "t/b0", "v1", "review", "--phase", "P3", "--verdict", "SOUND", "--verifier-count", "3", "--head-commit", rr),
        ("set-phase", "t/b0", "v1", "P3", "pass", "--clean-streak", "2"),
        ("add-cycle", "t/b0", "v1", "--phase", "P4", *rnd0),
        ("add-evidence", "t/b0", "v1", "review", "--phase", "P4", "--verdict", "SOUND", "--verifier-count", "3", "--head-commit", rr),
        ("set-phase", "t/b0", "v1", "P4", "pass"),
        ("add-cycle", "t/b0", "v1", "--phase", "P5", "--high", "0", "--medium", "2", "--low", "0", "--verifier-count", "3",
         "--gaps", "2"),
        ("add-evidence", "t/b0", "v1", "review", "--phase", "P5", "--verdict", "SOUND", "--verifier-count", "3", "--head-commit", rr),
        ("set-phase", "t/b0", "v1", "P5", "pass", "--clean-streak", "2"),
        ("set-counts", "t/b0", "v1", "--open-gaps", "2", "--needs-sim", "0"))]
    check("P6: 진행판에 P2~P5 통과와 확정 GAP 둘을 적으면 route 가 갭 수정을 가리킨다",
          all(oks) and route_skill() == "feature-gap-fix")
    check("P6: NEEDS_SIM 이 남아 있으면 확정 GAP 을 고정하지 않는다(사유: needs_sim — 이 판의 P6 파동은 GAP 만 받는다)",
          dlp("set-counts", "t/b0", "v1", "--open-gaps", "2", "--needs-sim", "1") == 0
          and refused_for("needs_sim 이 0 이 아니다", "p6-gaps", "--bundle", "B0", "--gap", "G1", "--gap", "G2", "--source", src)
          and dlp("set-counts", "t/b0", "v1", "--open-gaps", "2", "--needs-sim", "0") == 0)
    check("P6: counts 와 다른 수의 GAP 은 고정하지 않는다(사유: counts.open_gaps 가 목록과 다르다)",
          refused_for("고정한 확정 GAP 목록(1개)과 다르다", "p6-gaps", "--bundle", "B0", "--gap", "G1", "--source", src))
    check("P6: 겹치는 GAP id 는 받지 않는다(사유: 겹치지 않는 GAP id)",
          broken_for("겹치지 않는 GAP id", "p6-gaps", "--bundle", "B0", "--gap", "G1", "--gap", "G1", "--source", src))
    check("P6: 확정 GAP 둘을 고정한다 — 시작은 게이트를 걸 수 있는 HEAD 다",
          run("p6-gaps", "--bundle", "B0", "--gap", "G1", "--gap", "G2", "--source", src) == 0
          and (b0().get("p6_rounds") or [{}])[-1].get("gaps") == ["G1", "G2"] and b0()["p6_rounds"][-1].get("from") == rr)
    check("P6: 회귀 테스트 폴더를 쓸 수 있는 경로에 더한다(파동 밖)", run("set", "--bundle", "B0", "--add-owns", "test/feature/b0/") == 0)
    check("P6 파동을 연다(preflight — route 갭 수정·counts 대조)", run("wave", "open", "--bundles", "B0", "--stage", "P6") == 0)
    cur.update(S=rr, wave=open_wave_id())
    check("  P6 디스패치를 적는다(시작점 = 커서)",
          run("record-dispatch", "--bundle", "B0", "--dispatch", "ctx_p6a", "--spec-file",
              spec_file(f"spec-B0-P6-{cur['wave']}.md", "B0", "feat/b0", "t/b0", wt, cur["wave"], stage="P6(갭 수정)")) == 0
          and [x for x in b0()["dispatches"] if x.get("id") == "ctx_p6a"][0].get("start_sha") == rr)
    # ── P6 닫기 — 거부 사유별
    p6work(fixes_over=lambda f, cs: f[:1])
    check("P6 닫기: complete 인데 확정 GAP 하나를 빠뜨렸다 — 닫지 않는다", close6("고친 GAP 이 확정 목록과 다르다"))
    p6work(status="wip", fixes_over=lambda f, cs: f + [{"id": "G9", "commits": [cs[0]], "tests": ["test/feature/b0/g1_test.dart"]}])
    check("P6 닫기: 확정 목록에 없는 GAP 을 적었다 — 닫지 않는다", close6("확정 목록에 없는 GAP 이다"))
    p6work(tag_ok=False)
    check("P6 닫기: 회귀 테스트에 @Tags(['regression']) 가 없다 — 닫지 않는다", close6("@Tags(['regression']) 가 없다"))
    p6work(fixes_over=lambda f, cs: [f[0], dict(f[1], commits=[cs[3]])])
    check("P6 닫기: 그 GAP 의 커밋이 건드리지 않은 파일을 회귀 테스트로 적었다 — 닫지 않는다", close6("그 GAP 의 커밋이 건드리지 않았다"))
    p6work(fixes_over=lambda f, cs: [dict(f[0], tests=["lib/feature/b0/x.dart"]), f[1]])
    check("P6 닫기: 회귀 테스트 자리에 테스트가 아닌 파일을 적었다 — 닫지 않는다", close6("테스트 파일(test/…_test.dart)이 아니다"))
    p6work(fixes_over=lambda f, cs: [dict(f[0], commits=f[0]["commits"] + [c6]), f[1]])
    check("P6 닫기: 확정 전(앞 구현)의 커밋을 GAP 커밋으로 적었다 — 닫지 않는다", close6("이 P6 차례"))
    p6work(extra=[{"lib/feature/b0/z.dart": "z\n"}])
    check("P6 닫기: 어느 GAP 에도 속하지 않은 수정이 섞였다 — 닫지 않는다", close6("어느 GAP 에도 속하지 않은 커밋"))
    p6work(fixes=None)
    check("P6 결과: fixes 칸이 없으면 받지 않는다(사유: 결과의 fixes)",
          refused_for("결과의 fixes 는", "collect", "--bundle", "B0", "--from-worktree"))
    # ── 정상 닫기 → push → gate-check
    H6 = p6work()
    check("P6 결과를 받고 닫는다 — 그 차례가 닫히고(closed = HEAD) 다음 할 일은 P6 안내다",
          run("collect", "--bundle", "B0", "--from-worktree") == 0 and run("wave", "close") == 0
          and (b0().get("p6_rounds") or [{}])[-1].get("closed") == H6 and "P6 파동을 닫았다" in (load(rf).get("resume") or ""))
    check("  닫힌 P6 차례로는 P6 파동을 다시 열지 않는다(사유: 확정 GAP 목록이 없다)",
          refused_for("확정 GAP 목록이 없다", "preflight", "--bundle", "B0", "--stage", "P6"))
    check("P6 결과의 HEAD 를 올리면 gate-check 가 그 HEAD 와 단계(P6)를 낸다",
          run("push", "--bundle", "B0") == 0 and run_stdout("gate-check", "--bundle", "B0") == (0, H6 + "\nP6\n"))
    # ── P6 게이트 빨강 — complete 로 닫은 차례를 다시 열어 같은 GAP 으로 게이트 지적을 고친다
    check("P6 게이트 빨강: --reopen 은 사유가 있어야 한다(사유: --why)", broken_for("--why", "p6-gaps", "--bundle", "B0", "--reopen"))
    check("P6 게이트 빨강: --reopen 은 --gap 과 같이 주지 않는다(사유: 앞 GAP 목록을 그대로 쓴다)",
          broken_for("--gap·--source 와 같이 주지 않는다", "p6-gaps", "--bundle", "B0", "--reopen", "--why", "x", "--gap", "G1"))
    check("P6 게이트 빨강: 닫은 차례를 같은 GAP·같은 시작으로 다시 연다(닫았던 HEAD 를 기록한다)",
          run("p6-gaps", "--bundle", "B0", "--reopen", "--why", "게이트 빨강 잡 9") == 0
          and (open_p6_round(b0()) or {}).get("gaps") == ["G1", "G2"] and (open_p6_round(b0()) or {}).get("from") == rr
          and ((open_p6_round(b0()) or {}).get("reopened") or [{}])[-1].get("closed_was") == H6)
    check("  다시 연 차례는 또 다시 열지 않는다(사유: 다시 열 닫힌 P6 차례가 없다)",
          refused_for("다시 열 닫힌 P6 차례가 없다", "p6-gaps", "--bundle", "B0", "--reopen", "--why", "x"))
    check("  다시 연 차례로 P6 파동을 연다", run("wave", "open", "--bundles", "B0", "--stage", "P6") == 0)
    cur.update(S=H6, wave=open_wave_id())
    run("record-dispatch", "--bundle", "B0", "--dispatch", "ctx_p6b", "--spec-file",
        spec_file(f"spec-B0-P6-{cur['wave']}.md", "B0", "feat/b0", "t/b0", wt, cur["wave"], stage="P6(갭 수정)"))
    gfix = wc({"lib/feature/b0/x.dart": "x-g1 게이트 지적 고침\n"}, "게이트 지적 고침")
    t1, f1, t2, f2 = last6.get("c") or (gfix,) * 4
    p6result(gfix, [gfix], [{"id": "G1", "commits": [t1, f1, gfix], "tests": ["test/feature/b0/g1_test.dart"]},
                            {"id": "G2", "commits": [t2, f2], "tests": ["test/feature/b0/g2_test.dart"]}])
    check("게이트 수정 P6 파동: 앞 수정을 다시 적고 게이트 수정 커밋을 GAP 에 더하면 닫고, 차례를 새 HEAD 로 다시 닫는다",
          run("collect", "--bundle", "B0", "--from-worktree") == 0 and run("wave", "close") == 0
          and (b0().get("p6_rounds") or [{}])[-1].get("closed") == gfix)
    check("  올리면 gate-check 가 새 HEAD 와 단계(P6)를 낸다",
          run("push", "--bundle", "B0") == 0 and run_stdout("gate-check", "--bundle", "B0") == (0, gfix + "\nP6\n"))
    H6 = gfix
    lastres = {"status": "complete", "components": [{"id": "c1", "commits": [nc1, nc2, c4, c5, c6], "receipt": RD + "c1.md"}]}
    bb = json.loads(json.dumps(b0()))
    bb["p6_rounds"][-1]["closed"] = None
    check("P2 커버리지는 닫은 P6 차례의 커밋을 빼고 센다(대조군: 차례가 닫히지 않았으면 그 커밋을 잡는다)",
          receipt_violations(b0(), lastres, H6) == []
          and any("어느 컴포넌트에도 속하지 않은 커밋" in v for v in receipt_violations(bb, lastres, H6)))
    # 진행판을 P6 앞 상태로 되돌린다(시험 정리) — 아래 재넘김 뒤 P2 파동은 route 가 구현을 가리켜야 열린다
    for lp, data in zip(ledger_paths, ledger_keep):
        with open(lp, "wb") as fh:
            fh.write(data)

    # ── 재넘김 — P2 도중 dev 다시 받기
    check("재넘김: 받을 dev 가 없으면 하지 않는다(사유: 이미 이 묶음에 들어 있다)",
          refused_for("이미 이 묶음에 들어 있다", "rehandover", "--bundle", "B0"))
    off_dev = git(main, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "dev 에 들어가지 않은 커밋").decode().strip()
    check("재넘김: 회차 base(dev) 밖 커밋은 들이지 않는다(사유: 회차 base — 들인 쪽 커밋은 검사에서 빠지므로)",
          refused_for("회차 base", "rehandover", "--bundle", "B0", "--merge-ref", off_dev))
    dev_commit({"lib/core/from_dev.dart": "다른 묶음이 dev 에 머지한 코드\n"}, "dev 에 다른 묶음이 들어온다")
    devsha = head_of(main)
    check("재넘김: 구현 의존 묶음이 머지 전이면 하지 않는다(사유: 아직 dev 에 머지되지 않았다)",
          refused_for("구현 의존 B1 가 아직 dev 에 머지되지 않았다", "rehandover", "--bundle", "B0", "--depends", "B1"))
    check("  그 거부는 들일 dev 를 고정하지 않는다", not b0()["p2"].get("rehandover_pending"))
    check("재넘김: dev 를 받아 병합 커밋을 커서로 삼고 원격에 올린다", run("rehandover", "--bundle", "B0") == 0)
    M1, p2_ = head_of(wt), b0()["p2"]
    rh = (p2_.get("rehandovers") or [{}])[-1]
    check("  병합 커밋의 두 부모는 앞 커서와 고정한 dev 이고, 기록에 from·dev·병합 커밋이 남는다",
          git(wt, "rev-list", "--parents", "-n", "1", M1).decode().split()[1:] == [H6, devsha]
          and p2_["cursor"] == p2_["pushed_head"] == M1 == ls_remote(wt, "feat/b0")
          and (rh.get("from"), rh.get("merge_sha"), rh.get("merge_commit")) == (H6, devsha, M1)
          and not p2_.get("rehandover_pending"))
    check("재넘김 뒤 check-scope 는 dev 쪽 변경을 빼고 센다(대조군: 조각 없이 세면 범위 밖 경로가 들어온다)",
          run("check-scope", "--bundle", "B0") == 0 and "lib/core/from_dev.dart" in range_paths(wt, p2_["start_sha"], M1))
    check("재넘김 뒤 그 자리에서 P2 파동을 연다", run("wave", "open", "--bundles", "B0", "--stage", "P2") == 0)
    cur.update(S=M1, wave=open_wave_id())
    run("record-dispatch", "--bundle", "B0", "--dispatch", "ctx_p2r", "--spec-file",
        spec_file(f"spec-B0-P2-{cur['wave']}.md", "B0", "feat/b0", "t/b0", wt, cur["wave"], stage="P2(구현)"))
    c7 = wc({"lib/feature/b0/x.dart": "x7\n"}, "재넘김 뒤 구현")
    rv7 = wc(receipt_files("c1", c7, [], body=f"component: c1 · reviewed: {c7[:12]}\n격리 검토: 지적 없음\n",
                           suffix=".review.txt"), "c1 격리 검토 영수증")
    comps7 = [{"id": "c1", "commits": [nc1, nc2, c4, c5, c6, c7], "receipt": RD + "c1.md"}]
    result(rv7, [c7, rv7], [dict(comps7[0], commits=comps7[0]["commits"] + [devsha])])
    check("재넘김으로 들어온 dev 쪽 커밋을 컴포넌트 커밋으로 적으면 닫지 않는다(사유: P2 구간 밖)", close_refused("P2 구간 밖이다"))
    result(rv7, [c7, rv7], comps7)
    check("재넘김 뒤 complete 를 닫는다 — dev 쪽 커밋·병합 커밋·닫은 P6 차례 커밋은 커버리지에서 빠지고 새 이름(.review.txt) 검토 원문을 받는다",
          run("collect", "--bundle", "B0", "--from-worktree") == 0 and run("wave", "close") == 0)
    check("  올리면 gate-check 가 그 HEAD 와 단계(P2)를 낸다",
          run("push", "--bundle", "B0") == 0 and run_stdout("gate-check", "--bundle", "B0") == (0, rv7 + "\nP2\n"))
    # 충돌 — 자동으로 풀지 않는다
    dev_commit({"lib/feature/b0/x.dart": "dev 가 같은 파일을 고친다\n"}, "dev 가 B0 파일을 고친다(충돌)")
    check("재넘김: 병합이 충돌하면 되돌리고 사람에게 올린다(사유: 병합 충돌 — 자동으로 풀지 않는다)",
          refused_for("병합 충돌", "rehandover", "--bundle", "B0"))
    check("  충돌 뒤 트리는 커서에 깨끗하게 남고 들일 dev 고정도 풀린다",
          head_of(wt) == rv7 and status_entries(wt) == [] and not b0()["p2"].get("rehandover_pending"))
    dev_commit({"lib/feature/b0/x.dart": None}, "dev 가 충돌 파일을 거둔다")
    # 하네스 판이 달라 멈춤 → 회차 트리가 같은 dev 를 들인 뒤 같은 명령으로 잇는다
    dev_commit({".claude/" + HARNESS_FILES[-1]: "harness v3\n"}, "dev 가 하네스 새 판을 들인다(3)")
    check("재넘김: 회차 트리가 그 dev 를 안 들였으면 마치지 않는다(사유: 하네스 판 — 병합은 두고 들일 dev 를 고정한다)",
          refused_for("하네스 판이 회차 트리와 다르다", "rehandover", "--bundle", "B0"))
    pend, M2 = b0()["p2"].get("rehandover_pending") or {}, head_of(wt)
    check("  그 뒤 HEAD 는 앞 커서와 고정한 dev 의 병합이고, 커서·원격은 그대로다(재개 자리)",
          git(wt, "rev-list", "--parents", "-n", "1", M2).decode().split()[1:] == [pend.get("from"), pend.get("merge_sha")]
          and b0()["p2"]["cursor"] == rv7 == ls_remote(wt, "feat/b0"))
    check("  재넘김이 끝나지 않으면 구현 파동을 열지 않는다(사유: 재넘김이 끝나지 않았다)",
          refused_for("재넘김이 끝나지 않았다", "preflight", "--bundle", "B0", "--stage", "P2"))
    check("  남은 병합 커밋을 p2-adopt 로 받지 않는다(사유: 재넘김이 끝나지 않았다)",
          refused_for("재넘김이 끝나지 않았다", "p2-adopt", "--bundle", "B0", "--why", "x"))
    check("  병합 커밋에 선 채로는 거두지 않는다(사유: 재넘김 전 커서가 아니다)",
          refused_for("재넘김 전 커서", "rehandover", "--bundle", "B0", "--abandon"))
    sh(rt, "git", "merge", "-q", "--no-edit", "origin/dev")
    check("회차 트리에 같은 dev 를 들이면 같은 명령이 그 병합 커밋에서 재넘김을 마친다(묶음 하네스 판도 새 판)",
          run("rehandover", "--bundle", "B0") == 0 and b0()["p2"]["cursor"] == M2 and len(b0()["p2"].get("rehandovers") or []) == 2
          and b0()["harness"][HARNESS_FILES[-1]] == sha256_file(os.path.join(rt, ".claude", HARNESS_FILES[-1])))
    # 병합이 승인본을 바꾸면 멈춤 → 사람이 커서로 되돌린 뒤 --abandon
    r = load(rf)
    bundle_of(r, "B0")["p1_approval"]["digests"]["lib/core/c.dart"] = sha256_file(os.path.join(wt, "lib/core/c.dart"))
    save(rf, r)
    dev_commit({"lib/core/c.dart": "c dev2\n"}, "dev 가 승인본(으로 둔 파일)을 고친다")
    check("재넘김: 병합이 승인본을 바꾸면 마치지 않는다(사유: 병합이 승인본을 바꿨다)",
          refused_for("병합이 승인본을 바꿨다: lib/core/c.dart", "rehandover", "--bundle", "B0"))
    pend = b0()["p2"].get("rehandover_pending") or {}
    sh(wt, "git", "reset", "-q", "--hard", pend.get("from") or M2)
    check("  브랜치를 재넘김 전 커서로 되돌리면 --abandon 이 들일 dev 고정을 푼다",
          run("rehandover", "--bundle", "B0", "--abandon") == 0 and not b0()["p2"].get("rehandover_pending")
          and head_of(wt) == b0()["p2"]["cursor"] == M2)
    r = load(rf)
    bundle_of(r, "B0")["p1_approval"]["digests"].pop("lib/core/c.dart", None)
    save(rf, r)


def _selftest_continue(check, c):
    """이어 가는 묶음(add-bundle --continues) — 머지 전 묶음의 다음 판. 앞 묶음이 닫힌 상태(HEAD == 커서 == 올린 HEAD ==
    원격, 깨끗함, 파동 밖, 같은 하네스)일 때만 세우고, 앞 묶음은 다시 띄우지 못하게 막고, 의존·공동 계약을 옮긴다.
    끝나면 명세와 진행판을 되돌린다 — 뒤 시험이 B0 를 그대로 쓴다."""
    run, run_out, refused_for, put = c["run"], c["run_out"], c["refused_for"], c["put"]
    wt, wt1, rf, rt, dlp = c["wt"], c["wt1"], c["rf"], c["rt"], c["dlp"]

    def b(bid):
        return bundle_of(load(rf), bid)

    snap_r = load(rf)
    snap_ledger = {}
    for rel in LEDGER_FILES:
        with open(os.path.join(rt, rel), "rb") as fh:
            snap_ledger[rel] = fh.read()
    h0 = head_of(wt)
    p2 = b("B0")["p2"]
    check("이어 가기 전제: B0 는 HEAD == 커서 == 올린 HEAD == 원격이고 깨끗하다",
          h0 == p2["cursor"] == p2["pushed_head"] == ls_remote(wt, "feat/b0") and status_entries(wt) == [])
    common = ["--feature", "b0", "--title", "b0 다음 판", "--rev", "v1", "--branch", "feat/b0", "--worktree", wt,
              "--write", "ai_specs/b0.md", "--write", "docs/dev/b0/", "--required", "ai_specs/b0.md",
              "--required", "docs/dev/b0/plan.md"]
    cont = ["add-bundle", "--id", "B9", "--continues", "B0", "--track", "t/b0-next", "--track-mode", "new", *common]
    check("이어 가지 않는 새 묶음은 지금도 회차 기준 커밋에서만 세운다(사유: 기준 커밋 — --continues 를 안내한다)",
          refused_for("--continues", "add-bundle", "--id", "B9", "--track", "t/b0-next", "--track-mode", "new",
                      "--merge-order", "9", *common))
    check("이어 가는 묶음의 트랙은 앞 묶음과 다르다(사유: 트랙이 앞 묶음과 같다)",
          refused_for("트랙이 앞 묶음과 같다", "add-bundle", "--id", "B9", "--continues", "B0", "--track", "t/b0",
                      "--track-mode", "new", *common))
    check("이어 가는 묶음은 새 트랙이다(사유: --track-mode new)",
          refused_for("새 트랙", "add-bundle", "--id", "B9", "--continues", "B0", "--track", "t/b0-next",
                      "--track-mode", "existing", *common))
    other = [x if x not in ("feat/b0", wt) else ("feat/b1" if x == "feat/b0" else wt1) for x in cont]
    check("이어 가기는 앞 묶음의 브랜치·워크트리에서만 한다(사유: 브랜치·워크트리)",
          refused_for("브랜치·워크트리", *other))
    put(os.path.join(wt, "stray.txt"), "x\n")
    check("앞 묶음 트리가 깨끗하지 않으면 잇지 않는다(사유: 깨끗하지 않다)", refused_for("깨끗하지 않다", *cont))
    os.remove(os.path.join(wt, "stray.txt"))
    put(os.path.join(wt, "lib/feature/b0/late.dart"), "late\n")
    sh_ = c["sh"]
    sh_(wt, *c["G"], "add", "-A")
    sh_(wt, *c["G"], "commit", "-q", "-m", "커서 밖 커밋")
    check("커서 밖 커밋이 있으면 잇지 않는다(사유: 커서 — 검사 안 된 구현을 다음 판의 출발점으로 삼지 않는다)",
          refused_for("커서", *cont))
    sh_(wt, "git", "reset", "-q", "--hard", h0)
    r = load(rf)
    r["wave"] = {"id": "W99", "bundles": ["B0"], "stage": "P2"}
    _write_json(rf, r)
    check("앞 묶음이 든 파동이 열려 있으면 잇지 않는다(사유: 파동)", refused_for("파동 W99 이 열려 있다", *cont))
    r["wave"] = snap_r.get("wave")
    _write_json(rf, r)
    r = load(rf)
    bundle_of(r, "B0")["merged"] = {"pr": 1, "merge_commit": h0}
    _write_json(rf, r)
    check("머지된 묶음은 잇지 않는다(사유: 이미 dev 에 머지됐다 — 새 묶음으로)", refused_for("이미 dev 에 머지됐다", *cont))
    _write_json(rf, snap_r)
    # 한 번에 한 조건만 어긋나게 — 사유 문구가 그 가드의 것이어야 한다(다른 가드가 대신 잡아 초록이 되지 않게)
    for what, mutate, needle in (
            ("올린 HEAD 만 옛것", lambda x: bundle_of(x, "B0")["p2"].update(pushed_head=x["base"]["sha"]), "올린 HEAD("),
            ("재넘김이 끝나지 않음", lambda x: bundle_of(x, "B0")["p2"].update(rehandover_pending={"from": h0, "merge_sha": h0}),
             "재넘김이 끝나지 않았다"),
            ("넘기기 전", lambda x: bundle_of(x, "B0")["p2"].pop("start_sha"), "아직 넘기지")):
        x = load(rf)
        mutate(x)
        _write_json(rf, x)
        check(f"이어 가지 않는다 — {what}(사유 문구로 확인)", refused_for(needle, *cont))
        _write_json(rf, snap_r)
    ahead = git(wt, "commit-tree", f"{h0}^{{tree}}", "-p", h0, "-m", "원격에만 있는 커밋").decode().strip()
    sh_(wt, "git", "push", "-q", "origin", f"{ahead}:refs/heads/feat/b0")
    check("이어 가지 않는다 — 원격만 앞섬(사유: 원격 브랜치)", refused_for("원격 브랜치(", *cont))
    sh_(wt, "git", "push", "-q", "-f", "origin", f"{h0}:refs/heads/feat/b0")
    x = load(rf)
    bundle_of(x, "B1")["impl_depends"] = ["B0"]
    _write_json(rf, x)
    hp = os.path.join(rt, ".claude", HARNESS_FILES[-1])
    with open(hp, "rb") as fh:
        hb = fh.read()
    with open(hp, "ab") as fh:
        fh.write(b"\n# other harness\n")
    check("앞 묶음 트리의 하네스 판이 회차 트리와 다르면 잇지 않는다(사유: 하네스 판 — 앞 묶음으로 재넘김을 안내한다)",
          refused_for("dbr rehandover --bundle B0", *cont))
    with open(hp, "wb") as fh:
        fh.write(hb)
    check("조건이 맞으면 이어 가는 묶음을 세운다", run(*cont) == 0)
    r = load(rf)
    if not any(x.get("id") == "B9" for x in r["bundles"]):
        _write_json(rf, snap_r)          # 세우지 못했으면 뒤 확인은 돌 수 없다 — 확인 수가 모자라 빨개진다
        return
    b0_, b9 = bundle_of(r, "B0"), bundle_of(r, "B9")
    check("  앞 묶음에 넘김(by·at·head)을, 새 묶음에 continues 를 적고 기준 커밋은 지금 HEAD 다",
          (b0_.get("superseded") or {}).get("by") == "B9" and b0_["superseded"].get("head") == h0
          and b9.get("continues") == "B0" and b9["base_sha"] == h0)
    check("  owns·shared·머지 순서·의존을 물려받고(겹침·유일성 검사는 넘겨진 묶음을 뺀다), 부모 트랙은 앞 트랙이다",
          b9["owns"] == b0_["owns"] and b9["shared"] == b0_["shared"] and b9["merge_order"] == b0_["merge_order"]
          and b9["parent_track"] == "t/b0" and "t/b0" in b9["carries"])
    check("  앞 묶음을 기다리던 의존(계획·구현)과 앞 묶음이 소유한 공동 계약을 새 묶음으로 옮긴다",
          bundle_of(r, "B1")["plan_depends"] == ["B9"] and bundle_of(r, "B1")["impl_depends"] == ["B9"]
          and [x["owner"] for x in r["contracts"] if x["path"] == "ai_specs/b0.md"] == ["B9"])
    check("한 묶음은 한 번만 넘긴다(사유: 이미 B9 로 넘겼다)",
          refused_for("이미 B9 로 넘겼다", "add-bundle", "--id", "B8", "--continues", "B0", "--track", "t/b0-next2",
                      "--track-mode", "new", *common))
    for argv in (("preflight", "--bundle", "B0", "--stage", "P2"), ("preflight", "--bundle", "B0"),
                 ("push", "--bundle", "B0"), ("gate-check", "--bundle", "B0"), ("rehandover", "--bundle", "B0"),
                 ("p2-adopt", "--bundle", "B0", "--why", "x"), ("handover", "--bundle", "B0"),
                 ("p6-gaps", "--bundle", "B0", "--gap", "G1", "--source", rf),
                 ("approve-p1", "--bundle", "B0", "--by", "x", "--at", "2026-01-01"),
                 ("set", "--bundle", "B0", "--add-owns", "lib/feature/b0/more/"), ("deliver", "--bundle", "B0"),
                 ("set", "--bundle", "B0", "--merged-pr", "3", "--merged-commit", h0),
                 ("interrupted-save", "--bundle", "B0", "--clean")):
        label = argv[0] + (f" {argv[3]}" if argv[0] == "set" else "") + (f" {argv[4]}" if argv[3:4] == ("--stage",) else "")
        check(f"넘겨진 묶음은 다시 띄우지도 브랜치를 움직이지도 않는다: {label}(사유: 이어 가는 묶음 B9 로 넘겼다)",
              refused_for("이어 가는 묶음 B9 로 넘겼다", *argv))
    rc_ready, out_ready = c["run_stdout"]("ready")
    check("ready 는 넘겨진 묶음을 내지 않고 이어 간 묶음을 낸다", rc_ready == 0 and "B9" in out_ready.split()
          and "B0" not in out_ready.split())
    rr = load(rf)
    check("이어 가는 묶음의 영수증 기본 자리는 review-<묶음>/ 이고, 앞 판 자리와 겹치면 잡는다",
          receipts_default(bundle_of(rr, "B9")) == "docs/dev/b0/review-b9/"
          and receipts_conflict(rr, bundle_of(rr, "B9"), "docs/dev/b0/review-b9/") is None
          and receipts_conflict(rr, bundle_of(rr, "B9"), receipts_dir(bundle_of(rr, "B0"))) is not None)
    # 쌍이 어긋나거나 넘겨진 묶음에 의존·계약이 남으면 명세 검사가 잡는다(검사가 꺼졌을 때와 색이 달라야 한다)
    for what, mutate, needle in (
            ("continues 가 지워짐", lambda x: bundle_of(x, "B9").pop("continues"), "continues 가 B0 가 아니다"),
            ("다른 브랜치", lambda x: bundle_of(x, "B9").update(branch="feat/zz"), "브랜치·워크트리가 다르다"),
            ("넘겨진 묶음에 남은 의존", lambda x: bundle_of(x, "B1").update(plan_depends=["B0"]), "B9 로 넘긴 묶음이다"),
            ("넘겨진 묶음이 소유한 계약", lambda x: [y.update(owner="B0") for y in x["contracts"]], "계약 소유를 이어 간 묶음으로"),
            ("넘김 표시가 없는데 같은 브랜치", lambda x: bundle_of(x, "B0").pop("superseded"), "묶음마다 하나"),
            ("기준 커밋이 넘긴 HEAD 가 아님", lambda x: bundle_of(x, "B9").update(base_sha=x["base"]["sha"]), "넘긴 HEAD 가 아니다")):
        x = load(rf)
        mutate(x)
        P = validate(x)
        check(f"명세 검사가 잡는다 — {what}", any(needle in q for q in P))
    check("명세 검사: 지금 명세는 깨끗하다(위 변형의 양성 대조)", validate(load(rf)) == [])
    x = load(rf)
    bundle_of(x, "B0")["superseded"] = "B9"
    _write_json(rf, x)
    check("모양이 틀린 넘김 기록도 넘겨진 것으로 본다 — push 를 막는다(사유: 모양이 틀렸다)",
          refused_for("모양이 틀렸다", "push", "--bundle", "B0"))
    x = load(rf)
    bundle_of(x, "B0")["superseded"] = {"by": "B9", "at": "t", "head": h0}
    _write_json(rf, x)
    check("진행판: 앞 트랙을 parked 로 두고 새 트랙을 부모와 함께 세운다",
          dlp("set-track-status", "t/b0", "parked") == 0
          and dlp("add-track", "t/b0-next", "--feature", "b0", "--title", "b0 다음 판", "--branch", "feat/b0",
                  "--parent", "t/b0") == 0
          and dlp("set-track-status", "t/b0-next", "active") == 0
          and dlp("set-phase", "t/b0-next", "v1", "P1", "wip", "--side", "logic") == 0)
    check("이어 가는 묶음은 지금 HEAD 를 기준 커밋으로 계획 단계(P1) preflight 를 통과한다",
          run("preflight", "--bundle", "B9") == 0)
    # 계획 → 승인 → 넘김 — 앞 판 승인 산출물을 고쳐 새 판으로 내고, 넘김이 영수증 자리를 가르고 앞 판 커밋을 빼는지 본다
    digest0 = [x["digest"] for x in load(rf)["contracts"] if x["path"] == "ai_specs/b0.md"][0]
    ok_open = run("wave", "open", "--bundles", "B9") == 0
    wid = (load(rf).get("wave") or {}).get("id") or "W0"
    run("record-dispatch", "--bundle", "B9", "--dispatch", "ctx_cont1", "--spec-file",
        c["spec_file"](f"spec-B9-P1-{wid}.md", "B9", "feat/b0", "t/b0-next", wt, wid))
    put(os.path.join(wt, "ai_specs/b0.md"), "b0 다음 판 스펙\n")
    put(os.path.join(wt, "docs/dev/b0/plan.md"), "b0 다음 판 계획\n")
    res9 = c["result_file"](f"result-B9-P1-{wid}.json", "B9", "t/b0-next", wid,
                            files=["ai_specs/b0.md", "docs/dev/b0/plan.md"], components=["d1"])
    check("이어 가는 묶음의 계획 파동을 열고, 앞 판 승인 산출물을 고친 결과를 받아 닫는다",
          ok_open and run("collect", "--bundle", "B9", "--result-file", res9) == 0 and run("wave", "close") == 0)
    check("  계획 승인을 연결하면 옮겨 온 공동 계약을 새 내용으로 다시 고정한다",
          run("approve-p1", "--bundle", "B9", "--by", "u", "--at", "2026-10-14") == 0
          and [x["digest"] for x in load(rf)["contracts"] if x["path"] == "ai_specs/b0.md"][0] != digest0)
    for args in (("set-phase", "t/b0-next", "v1", "P1", "pass", "--side", "logic"),
                 ("set-phase", "t/b0-next", "v1", "P1", "pass", "--side", "ui"),
                 ("set-lane", "t/b0-next", "v1", "full", "--by", "u", "--at", "2026-10-14", "--recommended", "full"),
                 ("approve", "t/b0-next", "v1", "--logic", "--ui", "--at", "2026-10-14", "--rois-digest", "d",
                  "--ac-spec", "ai_specs/b0.md")):
        dlp(*args)
    check("넘김: 앞 판 영수증 자리를 주면 거부한다(사유: 앞 판 B0 의 영수증 자리와 겹친다)",
          refused_for("앞 판 B0 의 영수증 자리", "handover", "--bundle", "B9", "--receipts", receipts_dir(b("B0"))))
    check("넘김: 인자 없이 넘기면 영수증 자리가 review-b9/ 이고 P2 시작이 정해진다",
          run("handover", "--bundle", "B9") == 0 and b("B9")["p2"]["receipts"] == "docs/dev/b0/review-b9/"
          and bool(b("B9")["p2"].get("start_sha")))
    put(os.path.join(wt, "lib/feature/b0/next.dart"), "next\n")
    sh_(wt, *c["G"], "add", "-A")
    sh_(wt, *c["G"], "commit", "-q", "-m", "다음 판 첫 구현")
    nh = head_of(wt)
    check("  새 묶음의 P2 구간은 넘김 뒤 커밋만 센다(앞 판 B0 커밋은 빠진다)", own_commits(wt, b("B9"), nh) == [nh])
    sh_(wt, "git", "reset", "-q", "--hard", h0)
    sh_(wt, "git", "push", "-q", "-f", "origin", f"{h0}:refs/heads/feat/b0")
    _write_json(rf, snap_r)
    for rel, data in snap_ledger.items():
        with open(os.path.join(rt, rel), "wb") as fh:
            fh.write(data)
    check("  (시험 정리) 명세·진행판을 되돌렸다", "superseded" not in b("B0") and head_of(wt) == h0)


_DROP = object()   # 자기검증의 등록부 변형에서 «이 키를 지운다» 표시


def _selftest_p2(check, c):
    """P2(구현) 흐름 — 넘김 → P2 파동 → 범위·등록부·영수증 검사 → 닫기 → push → gate-check → 재진입·이어받기.
    _selftest_git 의 모형 회차(B0 계획 승인·진행판 승인 끝)를 그대로 이어 쓴다."""
    sh, put, G = c["sh"], c["put"], c["G"]
    run, run_out, run_stdout = c["run"], c["run_out"], c["run_stdout"]
    refused_for, broken_for, spec_file = c["refused_for"], c["broken_for"], c["spec_file"]
    main, rt, wt, rf, tmp, rdir = c["main"], c["rt"], c["wt"], c["rf"], c["tmp"], c["rdir"]
    env_sh = os.path.join(os.path.dirname(os.path.abspath(__file__)), "env.sh")
    RD = "docs/dev/b0/codex/"

    def b0():
        return bundle_of(load(rf), "B0")

    def open_wave_id():
        return (load(rf).get("wave") or {}).get("id") or "W0"   # 앞 확인이 실패해 파동이 닫혔어도 뒤 확인은 돈다

    def benv(script, round_file=rf):
        e = {k: v for k, v in os.environ.items() if k not in TEST_KNOBS}
        e["DEV_BATCH_ROUND"] = round_file
        e["DEV_BATCH_ANY_RUNNER"] = "1"
        p = subprocess.run(["bash", "-c", f'source "{env_sh}"; {script}'], env=e, capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def dev_commit(files, msg):
        """메인 레포 dev 에 커밋하고 origin 에 올린다(파동 밖에서만)."""
        for rel, txt in files.items():
            if txt is None:
                sh(main, "git", "rm", "-q", rel)
            else:
                put(os.path.join(main, rel), txt)
                sh(main, "git", "add", rel)
        sh(main, *G, "commit", "-q", "-m", msg)
        sh(main, "git", "push", "-q", "origin", "dev")

    # ── 넘김(handover) — 거부 사유별
    check("P2 preflight 는 넘김 전이면 거부한다(사유: 넘김)",
          refused_for("넘김이 아직 없다", "preflight", "--bundle", "B0", "--stage", "P2"))
    check("계획 승인이 없는 묶음은 넘기지 않는다", refused_for("계획 승인이 없다", "handover", "--bundle", "B1"))
    check("영수증 자리를 모르면 넘기지 않는다(필수 산출물에 plan.md 가 없다)",
          refused_for("영수증 자리를 정할 계획서", "handover", "--bundle", "B0"))
    check("계획 산출 경로 밖 영수증 자리는 받지 않는다",
          refused_for("계획 산출 경로(p1.write) 밖", "handover", "--bundle", "B0", "--receipts", "docs/dev/zz/codex/"))
    check("앞의 거부들은 명세에 넘김 상태를 남기지 않는다", b0().get("p2") is None)
    base_sha = b0()["base_sha"]
    # 구현 의존 — 의존 묶음 머지 전에 넘기면 고정한 dev 에 그 코드가 영영 없다. 고정하기 전에 거부한다
    r = load(rf)
    bundle_of(r, "B0")["impl_depends"] = ["B1"]
    save(rf, r)
    check("구현 의존 묶음이 머지 전이면 넘기지 않는다",
          refused_for("구현 의존 B1 가 아직 dev 에 머지되지 않았다", "handover", "--bundle", "B0", "--receipts", RD))
    stray0 = git(main, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "dev 밖 머지 흉내").decode().strip()
    r = load(rf)
    bundle_of(r, "B1")["merged"] = {"pr": 9, "merge_commit": stray0}
    save(rf, r)
    check("고정할 dev 에 구현 의존 묶음의 머지 커밋이 없으면 넘기지 않는다",
          refused_for("의 머지 커밋이 없다", "handover", "--bundle", "B0", "--receipts", RD))
    check("  두 거부 모두 병합할 dev 를 고정하지 않는다", b0().get("p2") is None)
    r = load(rf)
    bundle_of(r, "B0")["impl_depends"] = []
    bundle_of(r, "B1").pop("merged", None)
    save(rf, r)
    # 병합 충돌 — dev 가 승인 산출물과 같은 경로에 다른 내용을 더했다
    dev_commit({"ai_specs/b0.md": "dev 판\n"}, "dev 가 같은 파일을 더한다")
    check("dev 와 충돌하면 병합을 되돌리고 거부한다",
          refused_for("병합 충돌", "handover", "--bundle", "B0", "--receipts", RD))
    ac0 = (b0().get("p2") or {}).get("approved_commit")
    check("  충돌 뒤 트리는 승인본 커밋에 깨끗하게 남는다", bool(ac0) and head_of(wt) == ac0 and status_entries(wt) == [])
    # 충돌 시험의 흔적을 걷는다 — 승인본을 미커밋으로 되돌리고 넘김 상태를 지운다(고정된 병합 대상을 풀려고)
    sh(wt, "git", "reset", "-q", "--soft", base_sha)
    sh(wt, "git", "reset", "-q")
    r = load(rf)
    bundle_of(r, "B0").pop("p2", None)
    save(rf, r)
    dev_commit({"ai_specs/b0.md": None, ".claude/" + HARNESS_FILES[-1]: "harness v2\n", "lib/core/c.dart": "c dev\n"},
               "dev 가 하네스 새 판을 들인다")
    with open(os.path.join(wt, "ai_specs/b0.md"), "a") as fh:
        fh.write("after approval\n")
    check("승인 뒤 계획 산출물이 바뀌었으면 넘기지 않는다",
          refused_for("승인 뒤 계획 산출물이 바뀌었다", "handover", "--bundle", "B0", "--receipts", RD))
    put(os.path.join(wt, "ai_specs/b0.md"), "spec\n")
    check("회차 트리가 새 dev 를 안 들였으면 하네스 판이 달라 넘기지 않는다",
          refused_for("하네스 판이 회차 트리와 다르다", "handover", "--bundle", "B0", "--receipts", RD))
    p2 = b0()["p2"]
    parents = git(wt, "rev-list", "--parents", "-n", "1", "HEAD").decode().split()[1:]
    check("  그 거부 뒤 HEAD 는 승인본 커밋과 고정한 dev 의 병합이다(재개 자리)",
          parents == [p2["approved_commit"], p2["merge_sha"]] and not p2.get("start_sha"))
    check("  승인본 커밋은 승인 산출물만 담는다",
          set(git(wt, "diff", "--name-only", base_sha, p2["approved_commit"]).decode().split())
          == set(b0()["p1_approval"]["digests"]))
    sh(rt, "git", "merge", "-q", "--no-edit", "origin/dev")
    check("회차 트리에 같은 dev 를 들이면 넘김을 이어서 끝낸다", run("handover", "--bundle", "B0") == 0)
    S = head_of(wt)
    p2 = b0()["p2"]
    check("  P2 시작점·커서·올린 HEAD 가 병합 뒤 HEAD 이고 원격도 같다",
          p2["start_sha"] == p2["cursor"] == p2["pushed_head"] == S and ls_remote(wt, "feat/b0") == S)
    check("  묶음별 하네스 판이 새 판으로 바뀐다(회차 판은 그대로)",
          b0()["harness"][HARNESS_FILES[-1]] == sha256_file(os.path.join(rt, ".claude", HARNESS_FILES[-1]))
          and load(rf)["harness"][HARNESS_FILES[-1]] != b0()["harness"][HARNESS_FILES[-1]])
    check("이미 넘긴 묶음은 다시 넘기지 않는다", refused_for("이미 넘겼다", "handover", "--bundle", "B0"))
    check("shared 에 등록부 폴더를 더한다(파동 밖)", run("set", "--bundle", "B0", "--add-shared", "assets/i18n/") == 0)

    # ── P2 파동 열기
    check("넘김 뒤 P2 preflight 통과(진행판 승인·route feature-implement)", run("preflight", "--bundle", "B0", "--stage", "P2") == 0)
    put(os.path.join(wt, "lib/feature/b0/tmp.dart"), "t\n")
    check("작업 트리가 더러우면 P2 preflight 거부", refused_for("P2 워커는 깨끗한 트리에서", "preflight", "--bundle", "B0", "--stage", "P2"))
    os.remove(os.path.join(wt, "lib/feature/b0/tmp.dart"))
    check("B0 로 P2 파동을 연다", run("wave", "open", "--bundles", "B0", "--stage", "P2") == 0)
    wid = open_wave_id()
    check("파동에 든 묶음은 넘기지 않는다(사유: 넘김은 파동 밖)", refused_for("넘김은 파동 밖에서", "handover", "--bundle", "B0"))
    check("파동 중에는 push·이어받기·gate-check 를 하지 않는다",
          refused_for("파동 밖에서 한다", "push", "--bundle", "B0")
          and refused_for("파동 밖에서 한다", "p2-adopt", "--bundle", "B0", "--why", "x")
          and refused_for("이 열려 있다", "gate-check", "--bundle", "B0"))
    check("P1 spec 은 P2 파동에 넘기지 않는다(사유: 단계)",
          refused_for("열린 파동의 단계(P2)가 아니다", "dispatch-check", "--bundle", "B0",
                      "--spec-file", spec_file(f"spec-B0-P1-{wid}.md", "B0", "feat/b0", "t/b0", wt, wid)))
    spec2 = spec_file(f"spec-B0-P2-{wid}.md", "B0", "feat/b0", "t/b0", wt, wid, stage="P2(구현)")
    check("P2 디스패치를 적는다", run("record-dispatch", "--bundle", "B0", "--spec-file", spec2, "--dispatch", "ctx_p2a") == 0)

    # ── 워커 흉내
    cur = {"S": S, "wave": wid}
    c_orig = open(os.path.join(wt, "lib/core/c.dart"), encoding="utf-8").read()
    ko_base = {"a": {"b": "x"}, "c": "y", "e": {}, "k": 1, "l": [], "m": ["x"]}   # 모형 base 의 ko.json 과 같다

    def ko(**over):
        d = {**ko_base, "n": "새 키"}
        for k, v in over.items():
            if v is _DROP:
                d.pop(k, None)
            else:
                d[k] = v
        return json.dumps(d, ensure_ascii=False)
    ko_ok = ko()

    def wc(files, msg):
        for rel, txt in files.items():
            full = os.path.join(wt, rel)
            if txt is None:
                os.remove(full)
            elif isinstance(txt, tuple):                        # ("LINK", 대상) — 심볼릭 링크
                os.makedirs(os.path.dirname(full), exist_ok=True)
                os.symlink(txt[1], full)
            else:
                put(full, txt)
        sh(wt, "git", "add", "-A")
        sh(wt, *G, "commit", "-q", "-m", msg)
        return head_of(wt)

    def reset(to=None):
        sh(wt, "git", "reset", "-q", "--hard", to or cur["S"])
        sh(wt, "git", "clean", "-fdq")

    def receipt_files(cid, reviewed, applied, over=None, nojson=False, body=None, suffix=".codex.txt"):
        if body is None:      # 워커 정의대로 — 답 첫 줄에 컴포넌트 id 와 검토 커밋 앞 12자
            body = f"component: {cid} · reviewed: {reviewed[:12]}\nCodex: 경계값 처리를 고쳐라\n"
        resp = RD + f"{cid}{suffix}"
        meta = {"component_id": cid, "files": ["lib/feature/b0/x.dart"], "reviewed_sha": reviewed,
                "applied_commits": list(applied), "unapplied": [], "response_path": resp,
                "response_sha256": hashlib.sha256(body.encode()).hexdigest()}
        meta.update(over or {})
        head = f"# {cid} 영수증\n\n" + ("메타 없음\n" if nojson else f"```json\n{json.dumps(meta)}\n```\n")
        return {resp: body, RD + f"{cid}.md": head}

    def result(head, commits, comps, **over):
        res = {"bundle": "B0", "track": "t/b0", "rev": "v1", "stage": "P2", "wave": cur["wave"], "status": "complete",
               "head": head, "commits": commits, "components": comps,
               "tests": [{"cmd": "flutter test test/feature/b0/", "result": "pass"}],
               "red": [{"test": "x 를 만든다", "cmd": "flutter test test/feature/b0/x_test.dart", "observed": "1 failed"}],
               "questions": [], "scope_corrections": {}}
        res.update(over)
        put(os.path.join(wt, RESULT_DIR, result_file_name("B0", "P2", cur["wave"])), json.dumps(res, ensure_ascii=False))

    def work(extra=(), meta=None, comps=None, nojson=False, receipt=True, resp_in_c1=False, body=None, no_resp=False, **over):
        """정상 작업 — c1(구현, Codex 검토 대상) → c2(Codex 반영) → c3(원문·영수증). extra 는 c3 뒤 커밋들.
        resp_in_c1 은 Codex 원문을 구현 커밋에 같이 넣는다(검토 전에 받은 원문 흉내)."""
        reset()
        early_body = "Codex: 경계값 처리를 고쳐라\n"
        early = {RD + "c1.codex.txt": early_body} if resp_in_c1 else {}
        c1 = wc({"lib/feature/b0/x.dart": "x1\n", "assets/i18n/ko.json": ko_ok, **early}, "c1 구현")
        c2 = wc({"lib/feature/b0/x.dart": "x2\n"}, "Codex 지적 반영")
        if receipt:
            rfiles = receipt_files("c1", c1, [c2], meta(c1, c2) if meta else None, nojson,
                                   body=early_body if resp_in_c1 else (body(c1) if callable(body) else body))
            if no_resp:
                rfiles.pop(RD + "c1.codex.txt")
            wc(rfiles, "c1 영수증")
        for files in extra:
            wc(files, "더 커밋")
        head = head_of(wt)
        cs = comps(c1, c2) if comps else [{"id": "c1", "commits": [c1, c2], "receipt": RD + "c1.md"}]
        result(head, range_commits(wt, cur["S"], head), cs, **over)
        return c1, c2

    def close_refused(needle):
        return run("collect", "--bundle", "B0", "--from-worktree") == 0 and refused_for(needle, "wave", "close")

    # 결과 회수 계약
    reset()
    check("결과 파일이 없으면 --from-worktree 로 받지 않는다", refused_for("워커 결과 파일이 없다", "collect", "--bundle", "B0", "--from-worktree"))
    work()
    result(cur["S"], [], [])
    check("결과의 head 가 지금 HEAD 가 아니면 받지 않는다",
          refused_for("결과의 head 가 그 워크트리의 지금 HEAD", "collect", "--bundle", "B0", "--from-worktree"))
    for name, over, needle in (("RED 증거 없는 complete", {"red": []}, "complete 인데 RED 증거"),
                               ("돌린 테스트 없는 complete", {"tests": []}, "complete 인데 돌린 테스트"),
                               ("POLICY 질문이 남은 complete",
                                {"questions": [{"id": "Q8", "tag": "POLICY", "text": "경계값", "default": "그대로"}]},
                                "사람 답이 필요한 질문"),
                               ("막는지 안 적은 EXTERNAL 질문이 남은 complete",
                                {"questions": [{"id": "Q7", "tag": "EXTERNAL", "text": "서버 응답"}]}, "사람 답이 필요한 질문"),
                               ("질문 없는 blocked", {"status": "blocked"}, "blocked 인데 질문"),
                               ("모르는 status", {"status": "done"}, "결과의 status 는"),
                               ("questions 가 목록이 아닌 complete", {"questions": 7}, "questions 는 목록이다")):
        work(**over)
        check(f"{name} 결과는 받지 않는다", refused_for(needle, "collect", "--bundle", "B0", "--from-worktree"))

    # 닫기 — 범위·구간
    check("범위 밖 커밋이 있으면 닫지 않는다",
          (work(extra=[{"lib/core/c.dart": "밖\n"}]) and close_refused("P2 범위(owns·shared·영수증 폴더) 밖을 고쳤다: lib/core/c.dart")))
    check("범위 밖을 고쳤다가 되돌린 커밋도 잡는다(커밋마다 본다)",
          (work(extra=[{"lib/core/c.dart": "밖\n"}, {"lib/core/c.dart": c_orig}])
           and close_refused("P2 범위(owns·shared·영수증 폴더) 밖을 고쳤다: lib/core/c.dart")))
    work()
    side = git(wt, "commit-tree", f"{cur['S']}^{{tree}}", "-p", cur["S"], "-m", "side").decode().strip()
    sh(wt, *G, "merge", "-q", "--no-ff", "--no-edit", side)
    result(head_of(wt), range_commits(wt, cur["S"], head_of(wt)),
           [{"id": "c1", "commits": range_commits(wt, cur["S"], head_of(wt))[:2], "receipt": RD + "c1.md"}])
    check("병합 커밋이 있으면 닫지 않는다", close_refused("병합 커밋이 있다"))
    work()
    put(os.path.join(wt, "lib/feature/b0/x.dart"), "미커밋\n")
    check("미커밋 변경이 남아 있으면 닫지 않는다", close_refused("작업 트리가 깨끗하지 않다"))
    check("승인 산출물을 고친 커밋이 있으면 닫지 않는다",
          (work(extra=[{"ai_specs/b0.md": "몰래 고침\n"}]) and close_refused("승인 산출물을 고쳤다: ai_specs/b0.md")))
    check("등록부의 기존 항목을 지우면 닫지 않는다",
          (work(extra=[{"assets/i18n/ko.json": ko(a={})}]) and close_refused("기존 항목을 지웠다")))
    check("등록부의 기존 값을 바꾸면 닫지 않는다",
          (work(extra=[{"assets/i18n/ko.json": ko(a={"b": "바뀜"})}]) and close_refused("기존 값을 바꿨다")))
    check("등록부 키를 «a/b» 처럼 이어 붙인 이름으로 바꿔도 지운 것으로 본다(경로 충돌)",
          (work(extra=[{"assets/i18n/ko.json": ko(a=_DROP, **{"a/b": "x"})}]) and close_refused("기존 항목을 지웠다")))
    check("등록부의 빈 객체를 지워도 잡는다",
          (work(extra=[{"assets/i18n/ko.json": ko(e=_DROP)}]) and close_refused("기존 항목을 지웠다")))
    work(extra=[{"assets/i18n/ko.json": ko(l=["채움"], e={"새": "키"})}])
    check("등록부의 빈 배열·빈 객체 자리에 값을 채우는 것은 더하기라 받는다",
          registry_violations(b0(), wt, cur["S"], head_of(wt)) == [])
    check("등록부의 빈 배열을 빈 객체로 바꿔도(종류가 다르다) 잡는다",
          (work(extra=[{"assets/i18n/ko.json": ko(l={})}]) and close_refused("기존 항목을 지웠다")))
    check("등록부의 빈 배열을 지워도 잡는다",
          (work(extra=[{"assets/i18n/ko.json": ko(l=_DROP)}]) and close_refused("기존 항목을 지웠다")))
    check("등록부 값의 타입만 바꿔도(1 → true) 잡는다",
          (work(extra=[{"assets/i18n/ko.json": ko(k=True)}]) and close_refused("기존 값을 바꿨다")))
    check("등록부 배열을 같은 내용의 객체로 바꿔도(인덱스 0 ≠ 키 \"0\") 잡는다",
          (work(extra=[{"assets/i18n/ko.json": ko(m={"0": "x"})}]) and close_refused("기존 항목을 지웠다")))
    check("shared 를 폴더로 적어도 그 아래 JSON 등록부의 기존 항목 삭제를 잡는다",
          (work(extra=[{"assets/i18n/en.json": json.dumps({"a": {}})}])
           and close_refused("등록부 assets/i18n/en.json 의 기존 항목을 지웠다")))
    check("심볼릭 링크를 커밋하면 닫지 않는다",
          (work(extra=[{"lib/feature/b0/link.dart": ("LINK", "../../core/c.dart")}]) and close_refused("심볼릭 링크를 커밋했다")))
    check("진행판 파일을 커밋하면 닫지 않는다",
          (work(extra=[{LEDGER_FILES[0]: "{}\n"}]) and close_refused("진행판을 건드렸다")))
    reset(git(wt, "rev-parse", f"{cur['S']}^1").decode().strip())
    result(head_of(wt), [], [])
    check("HEAD 가 시작점의 자손이 아니면 닫지 않는다", close_refused("자손이 아니다"))
    c1, c2 = work()
    result(head_of(wt), [c1, head_of(wt)], [{"id": "c1", "commits": [c1, c2], "receipt": RD + "c1.md"}])
    check("결과의 commits 가 실제 커밋 목록과 다르면 닫지 않는다", close_refused("commits 가 실제 커밋 목록"))
    work()
    run("collect", "--bundle", "B0", "--from-worktree")
    wc({"lib/feature/b0/z.dart": "z\n"}, "결과를 낸 뒤 커밋")
    check("결과를 받은 뒤 HEAD 가 움직였으면 닫지 않는다", refused_for("결과의 head 가 지금 HEAD", "wave", "close"))

    # 닫기 — 컴포넌트 검토 영수증
    for name, kw, needle in (
            ("영수증을 커밋하지 않았다", {"receipt": False}, "영수증이 커밋돼 있지 않다"),
            ("영수증에 json 메타데이터가 없다", {"nojson": True}, "```json 메타데이터가 없다"),
            ("영수증의 component_id 가 다르다", {"meta": lambda a, b: {"component_id": "zz"}}, "component_id"),
            ("검토자에게 보인 파일이 비었다", {"meta": lambda a, b: {"files": []}}, "files(검토자에게 보인 파일)가 비었거나"),
            ("검토자에게 보인 파일 칸에 경로 대신 객체가 왔다", {"meta": lambda a, b: {"files": [{"path": "lib/feature/b0/x.dart"}]}},
             "files(검토자에게 보인 파일)가 비었거나"),
            ("검토 커밋이 P2 구간 밖이다", {"meta": lambda a, b: {"reviewed_sha": base_sha}}, "reviewed_sha 가 그 컴포넌트의 커밋"),
            ("검토 커밋이 구현 전 시작점이다", {"meta": lambda a, b: {"reviewed_sha": cur["S"]}}, "reviewed_sha 가 그 컴포넌트의 커밋"),
            ("반영 커밋이 P2 구간 밖이다", {"meta": lambda a, b: {"applied_commits": [base_sha]}}, "applied_commits 가 그 컴포넌트의 커밋"),
            ("반영 커밋이 그 컴포넌트 커밋 목록에 없다",
             {"comps": lambda a, b: [{"id": "c1", "commits": [a], "receipt": RD + "c1.md"}]}, "applied_commits 가 그 컴포넌트의 커밋"),
            ("반영 커밋이 검토 커밋보다 먼저다", {"meta": lambda a, b: {"reviewed_sha": b, "applied_commits": [a]}},
             "반영 커밋이 검토 커밋 뒤가 아니다"),
            ("반영 커밋이 검토 커밋과 같다", {"meta": lambda a, b: {"applied_commits": [a]}}, "반영 커밋이 검토 커밋 뒤가 아니다"),
            ("컴포넌트 커밋이 비었다", {"comps": lambda a, b: [{"id": "c1", "commits": [], "receipt": RD + "c1.md"}]},
             "컴포넌트 커밋(components[].commits)이 비었다"),
            ("검토자에게 보인 파일이 그 컴포넌트 파일이 아니다", {"meta": lambda a, b: {"files": ["lib/feature/b0/other.dart"]}},
             "검토 커밋까지 건드린 파일이 아니다"),
            ("검토 원문을 구현과 같은 커밋에 넣었다", {"resp_in_c1": True}, "검토 원문을 검토 커밋 뒤에 커밋하지 않았다"),
            ("반영하지 않은 지적 목록이 없다", {"meta": lambda a, b: {"unapplied": None}}, "unapplied"),
            ("검토 원문이 영수증 폴더 밖이다", {"meta": lambda a, b: {"response_path": "lib/feature/b0/x.dart"}},
             "검토 원문 자리가"),
            ("검토 원문 이름이 새 이름(.review.txt)도 옛 이름(.codex.txt)도 아니다",
             {"meta": lambda a, b: {"response_path": RD + "c1.txt"}}, "검토 원문 자리가"),
            ("검토 원문 해시가 다르다", {"meta": lambda a, b: {"response_sha256": "0" * 64}}, "해시가 영수증과 다르다"),
            ("검토 원문 해시 칸에 객체가 왔다", {"meta": lambda a, b: {"response_sha256": {"sha256": "x"}}},
             "response_sha256 은 64자"),
            ("검토 원문에 컴포넌트·검토 커밋 표시가 없다", {"body": "검토: 표시 없는 답\n"}, "컴포넌트 id 와 검토 커밋"),
            ("검토 원문이 빈 파일이다", {"body": ""}, "컴포넌트 id 와 검토 커밋"),
            ("검토 원문 첫 줄이 이름이 겹치는 다른 컴포넌트 것이다(c1 ⊂ c1-x)",
             {"body": lambda rv: f"component: c1-x · reviewed: {rv[:12]}\n검토\n"}, "컴포넌트 id 와 검토 커밋"),
            ("검토 원문 파일을 커밋하지 않았다", {"no_resp": True}, "검토 원문 파일이 커밋돼 있지 않다"),
            ("검토 뒤 어느 컴포넌트에도 안 묶인 구현 커밋이 있다", {"extra": [{"lib/feature/b0/x.dart": "x3\n"}]},
             "어느 컴포넌트에도 속하지 않은 커밋"),
            ("complete 인데 승인 컴포넌트 영수증이 빠졌다", {"comps": lambda a, b: []}, "승인 목록과 다르다"),
            ("영수증 자리가 규칙과 다르다", {"comps": lambda a, b: [{"id": "c1", "commits": [a, b], "receipt": RD + "x.md"}]},
             "영수증 자리가"),
            ("결과의 컴포넌트 커밋이 P2 구간 밖이다", {"comps": lambda a, b: [{"id": "c1", "commits": [base_sha], "receipt": RD + "c1.md"}]},
             "결과의 커밋이 P2 구간 밖이다"),
            ("미완 결과에 승인되지 않은 컴포넌트가 있다",
             {"status": "wip", "comps": lambda a, b: [{"id": "zz", "commits": [a], "receipt": RD + "zz.md"}]},
             "승인 목록에 없는 컴포넌트다")):
        work(**kw)
        check(f"영수증: {name} — 닫지 않는다", close_refused(needle))
    # 영수증 자리만 바꾼 커밋(원문·영수증 커밋)을 컴포넌트 commits 에 넣어도 «검토 뒤 다른 변경» 으로 세지 않는다
    rc1, rc2 = work()
    rcpt = head_of(wt)
    check("영수증: 영수증 자리만 바꾼 커밋을 컴포넌트 commits 에 넣어도 «검토 뒤 다른 변경» 으로 세지 않는다",
          receipt_violations(b0(), {"status": "complete", "components": [
              {"id": "c1", "commits": [rc1, rc2, rcpt], "receipt": RD + "c1.md"}]}, rcpt) == [])
    # 검토 뒤 구현을 더 바꾼 커밋을 그 컴포넌트에 넣었는데 반영 커밋이 아니다 — 다시 검토받아야 한다
    reset()
    j1 = wc({"lib/feature/b0/x.dart": "x1\n"}, "c1 구현")
    j2 = wc({"lib/feature/b0/x.dart": "x2\n"}, "c1 반영")
    wc(receipt_files("c1", j1, [j2]), "c1 영수증")
    j3 = wc({"lib/feature/b0/x.dart": "x3\n"}, "검토 뒤 다른 변경")
    result(head_of(wt), range_commits(wt, cur["S"], head_of(wt)), [{"id": "c1", "commits": [j1, j2, j3], "receipt": RD + "c1.md"}])
    check("영수증: 검토 뒤 반영이 아닌 변경을 그 컴포넌트에 넣었다 — 닫지 않는다", close_refused("검토 커밋 뒤의 커밋"))
    # 같은 컴포넌트를 다시 검토받는다 — 원문과 영수증을 고쳐 다시 커밋하면 통과한다(원문의 마지막 변경이 새 검토 뒤)
    reset()
    q1 = wc({"lib/feature/b0/x.dart": "x1\n"}, "c1 구현")
    wc(receipt_files("c1", q1, [], body=f"component: c1 · reviewed: {q1[:12]}\nNo findings\n"), "c1 첫 영수증")
    q2 = wc({"lib/feature/b0/x.dart": "x1b\n"}, "c1 다시 구현")
    wc(receipt_files("c1", q2, [], body=f"component: c1 · reviewed: {q2[:12]}\n다시 봤다\n"), "c1 둘째 영수증")
    rres = {"status": "complete", "commits": range_commits(wt, cur["S"], head_of(wt)),
            "components": [{"id": "c1", "commits": [q1, q2], "receipt": RD + "c1.md"}]}
    check("영수증: 같은 컴포넌트를 다시 검토받아 원문을 고쳐 커밋하면 받는다", receipt_violations(b0(), rres, head_of(wt)) == [])
    # 승인 컴포넌트가 빈 목록인 묶음 — 영수증 없이 구현 커밋만으로 complete 를 낼 수 있어야 한다
    r = load(rf)
    bundle_of(r, "B0")["p1_approval"]["components"] = []
    save(rf, r)
    eres = {"status": "complete", "commits": range_commits(wt, cur["S"], head_of(wt)), "components": []}
    check("영수증: 승인 컴포넌트가 없는 묶음은 영수증 없이 구현 커밋만으로 complete 를 받는다",
          receipt_violations(b0(), eres, head_of(wt)) == [])
    r = load(rf)
    bundle_of(r, "B0")["p1_approval"]["components"] = ["c1"]
    save(rf, r)
    # 같은 Codex 원문을 두 컴포넌트가 나눠 쓴다(복사) — 컴포넌트마다 따로 받아야 한다
    r = load(rf)
    bundle_of(r, "B0")["p1_approval"]["components"] = ["c1", "c2"]
    save(rf, r)
    reset()
    n1 = wc({"lib/feature/b0/x.dart": "x1\n"}, "c1 구현")
    n2 = wc({"lib/feature/b0/y.dart": "y1\n"}, "c2 구현")
    wc({**receipt_files("c1", n1, [], body=f"component: c1 · reviewed: {n1[:12]}\nNo findings\n"),
        **receipt_files("c2", n2, [], {"files": ["lib/feature/b0/y.dart"]},
                        body=f"component: c2 · reviewed: {n2[:12]}\nNo findings\n")}, "영수증 둘")
    nres = {"status": "complete", "commits": range_commits(wt, cur["S"], head_of(wt)),
            "components": [{"id": "c1", "commits": [n1], "receipt": RD + "c1.md"},
                           {"id": "c2", "commits": [n2], "receipt": RD + "c2.md"}]}
    check("영수증: 두 컴포넌트가 따로 받은 같은 «지적 없음» 답은 받는다(첫 줄이 다르다)",
          receipt_violations(b0(), nres, head_of(wt)) == [])
    reset()
    k1 = wc({"lib/feature/b0/x.dart": "x1\n"}, "c1 구현")
    k2 = wc({"lib/feature/b0/y.dart": "y1\n"}, "c2 구현")
    a1 = wc({"lib/feature/b0/x.dart": "x2\n"}, "c1 반영")
    a2 = wc({"lib/feature/b0/y.dart": "y2\n"}, "c2 반영")
    same = "Codex: 같은 답\n"
    wc({**receipt_files("c1", k1, [a1], body=same),
        **receipt_files("c2", k2, [a2], {"files": ["lib/feature/b0/y.dart"]}, body=same)}, "영수증 둘")
    result(head_of(wt), range_commits(wt, cur["S"], head_of(wt)),
           [{"id": "c1", "commits": [k1, a1], "receipt": RD + "c1.md"},
            {"id": "c2", "commits": [k2, a2], "receipt": RD + "c2.md"}])
    check("영수증: 두 컴포넌트가 같은 검토 원문을 쓴다 — 닫지 않는다", close_refused("의 원문과 같다"))
    r = load(rf)
    bundle_of(r, "B0")["p1_approval"]["components"] = ["c1"]
    save(rf, r)

    # 닫기 — 원격
    work()
    sh(wt, "git", "push", "-q", "origin", "HEAD:refs/heads/feat/b0")
    check("파동 동안 원격 브랜치가 움직였으면 닫지 않는다", close_refused("파동 동안 원격 브랜치가 움직였다"))
    sh(wt, "git", "push", "-q", "-f", "origin", f"{cur['S']}:refs/heads/feat/b0")

    # 정상 닫기 — 막지 않는 EXTERNAL 질문은 complete 와 함께 낼 수 있다
    nc1, nc2 = work(questions=[{"id": "Q9", "tag": "EXTERNAL", "text": "서버 응답 확인", "blocking": False}])
    H = head_of(wt)
    check("계약에 맞는 P2 결과를 받고 파동을 닫는다",
          run("collect", "--bundle", "B0", "--from-worktree") == 0 and run("wave", "close") == 0
          and run("wave", "is-open") == WAVE_CLOSED_RC)
    d = [x for x in b0()["dispatches"] if x.get("stage") == "P2"][-1]
    check("  닫을 때 HEAD 를 적고 다음 P2 파동의 시작점(커서)을 옮긴다", d.get("closed_head") == H and b0()["p2"]["cursor"] == H)
    check("  다음 할 일은 P2 안내다", "P2 파동을 닫았다" in (load(rf).get("resume") or ""))
    check("닫은 뒤 check-scope 는 P2 구간을 범위 안으로 본다", run("check-scope", "--bundle", "B0") == 0)
    check("push 전에는 게이트를 걸지 않는다(사유: 원격)", refused_for("dbr push 부터", "gate-check", "--bundle", "B0"))
    check("push 전에는 다음 P2 파동을 열지 않는다(사유: 원격)",
          refused_for("넘김·push 뒤에 연다", "wave", "open", "--bundles", "B0", "--stage", "P2"))
    sh(wt, "git", "push", "-q", "origin", "HEAD:refs/heads/feat/b0")
    check("dbr push 를 거치지 않고 올린 HEAD 에는 게이트를 걸지 않는다", refused_for("올린 HEAD(", "gate-check", "--bundle", "B0"))
    check("받아들인 complete 결과의 HEAD 를 올린다", run("push", "--bundle", "B0") == 0 and ls_remote(wt, "feat/b0") == H)
    rc, out = run_stdout("gate-check", "--bundle", "B0")
    check("결과·로컬·원격 HEAD 가 같으면 gate-check 가 HEAD 와 그 결과의 단계(P2)를 낸다", rc == 0 and out.split() == [H, "P2"])
    kv0 = parse_paths(c["paths_txt"])
    configure(kv={**kv0, "ci.remote": "true"})
    rc, out = run_stdout("gate-run", "--bundle", "B0")
    check("gate-run: ci.batch 가 없을 때 묶음 트리에서 게이트(ci.remote)가 초록이면 GREEN·HEAD·단계를 낸다",
          rc == 0 and out.split() == ["GREEN", H, "P2"])
    configure(kv={**kv0, "ci.remote": "false"})
    check("gate-run: 게이트가 빨가면 거부하고 진행판 기록을 안내하지 않는다", refused_for("게이트 빨강", "gate-run", "--bundle", "B0"))
    configure(kv=kv0)
    rc, out = run_stdout("tool-path", "decisions")
    check("tool-path: 설정의 tool.decisions 경로를 낸다", rc == 0 and out.strip() == c["dec_stub"])
    check("tool-path: 설정에 없는 도구는 거부한다(env.sh 의 dbtool 이 rc 3 으로 바꾼다)", run("tool-path", "nope") == 1)
    rc, out = run_stdout("decide", "--decided", "설정 화면 문구는 시안대로 둔다", "--quote", "시안대로 해")
    dec_rows = [json.loads(x) for x in open(os.path.join(os.path.dirname(rf), "decisions.jsonl"), encoding="utf-8")] \
        if os.path.isfile(os.path.join(os.path.dirname(rf), "decisions.jsonl")) else []
    check("decide: 결정 기록 도구 없이도 회차 폴더 decisions.jsonl 에 D1 부터 적는다",
          rc == 0 and out.strip() == f"D{len(dec_rows)}" and dec_rows[-1]["quote"] == "시안대로 해")
    check("decide: 정한 것이 120자를 넘으면 거부한다", refused_for("너무 길다", "decide", "--decided", "가" * 121, "--quote", "q"))
    put(os.path.join(wt, "lib/feature/b0/x.dart"), "미커밋\n")
    check("미커밋 변경이 있으면 gate-check·push 가 거부한다",
          refused_for("작업 트리가 깨끗하지 않다", "gate-check", "--bundle", "B0")
          and refused_for("작업 트리가 깨끗하지 않거나", "push", "--bundle", "B0"))
    reset(H)
    wc({"lib/core/c.dart": "밖\n"}, "닫은 뒤 범위 밖")
    check("닫은 뒤 범위 밖 커밋은 check-scope 가 거부한다", refused_for("묶음 범위를 벗어났다", "check-scope", "--bundle", "B0"))
    check("닫은 뒤 HEAD 가 움직이면 gate-check·push 가 거부한다",
          refused_for("결과 head(", "gate-check", "--bundle", "B0")
          and refused_for("파동을 닫은 뒤 트리가 움직였다", "push", "--bundle", "B0"))
    reset(H)

    # ── 재진입: 거둔 파동이 남긴 커밋은 p2-adopt 로 검사해 받는다
    check("다음 P2 파동을 커서에서 연다", run("wave", "open", "--bundles", "B0", "--stage", "P2") == 0)
    cur.update(S=H, wave=open_wave_id())
    check("다음 P2 디스패치를 적는다", run("record-dispatch", "--bundle", "B0", "--dispatch", "ctx_p2b", "--spec-file",
                                       spec_file(f"spec-B0-P2-{cur['wave']}.md", "B0", "feat/b0", "t/b0", wt, cur["wave"],
                                                 stage="P2(구현)")) == 0)
    c4 = wc({"lib/feature/b0/y.dart": "y\n"}, "거둘 파동의 커밋")
    # 워커 유실 — 미커밋 작업을 보관하고(대조) 그 경로만 HEAD 로 되돌린 뒤 거둔다(SKILL.md «워커를 잃었을 때»)
    put(os.path.join(wt, "lib/feature/b0/y.dart"), "y 미커밋\n")
    put(os.path.join(wt, "lib/feature/b0/new.dart"), "새 파일\n")
    os.remove(os.path.join(wt, "lib/feature/b0/x.dart"))
    keep = os.path.join(wt, RESULT_DIR, f"interrupted-{cur['wave']}")
    ok_save = run("interrupted-save", "--bundle", "B0", "--clean") == 0
    man = (_read_json(os.path.join(keep, "manifest.json")) or {}).get("paths", {})
    check("워커 유실 보관: 미커밋 작업(고침·새 파일·지움)을 보관·대조한 뒤 그 경로만 HEAD 로 되돌린다",
          ok_save and status_entries(wt) == [] and head_of(wt) == c4
          and set(man) == {"lib/feature/b0/y.dart", "lib/feature/b0/new.dart", "lib/feature/b0/x.dart"}
          and man["lib/feature/b0/x.dart"]["sha256"] == DELETED and not man["lib/feature/b0/new.dart"]["in_head"]
          and open(os.path.join(keep, "files", "lib/feature/b0/new.dart"), encoding="utf-8").read() == "새 파일\n"
          and os.path.getsize(os.path.join(keep, "tracked.patch")) > 0)
    check("워커 유실 보관: 깨끗한 트리에는 보관할 것이 없다(사유: 미커밋 작업이 없다)",
          refused_for("미커밋 작업이 없다", "interrupted-save", "--bundle", "B0"))
    check("워커를 멈추고 그 파동을 거둔다", run("wave", "abort", "--why", "test", "--workers-stopped") == 0)
    check("거둔 파동의 커밋은 올리지 않는다(사유: 받아들인 결과가 아니다)",
          refused_for("받아들인(accepted) 결과가 아니다", "push", "--bundle", "B0"))
    check("남은 커밋이 있으면 다음 P2 파동을 열지 않는다(사유: p2-adopt 안내)",
          refused_for("p2-adopt", "wave", "open", "--bundles", "B0", "--stage", "P2"))
    check("p2-adopt 는 사유가 비면 거부한다", broken_for("--why", "p2-adopt", "--bundle", "B0", "--why", " "))
    wc({"lib/core/c.dart": "밖\n"}, "범위 밖")
    check("남은 커밋에 범위 밖이 있으면 받지 않는다",
          refused_for("P2 범위(owns·shared·영수증 폴더) 밖", "p2-adopt", "--bundle", "B0", "--why", "남은 커밋"))
    reset(c4)
    check("검사를 통과한 남은 커밋을 받고 올린다", run("p2-adopt", "--bundle", "B0", "--why", "남은 커밋") == 0
          and b0()["p2"]["cursor"] == c4 and ls_remote(wt, "feat/b0") == c4)
    check("받은 뒤에는 그 자리에서 P2 파동을 연다", run("wave", "open", "--bundles", "B0", "--stage", "P2") == 0)
    cur.update(S=c4, wave=open_wave_id())
    c5 = wc({"lib/feature/b0/early.dart": "e\n"}, "디스패치를 적기 전에 생긴 워커 커밋")
    run("record-dispatch", "--bundle", "B0", "--dispatch", "ctx_p2c", "--spec-file",
        spec_file(f"spec-B0-P2-{cur['wave']}.md", "B0", "feat/b0", "t/b0", wt, cur["wave"], stage="P2(구현)"))
    check("워커가 디스패치 기록 전에 커밋했어도 시작점은 파동을 연 자리(커서)다",
          [x for x in b0()["dispatches"] if x.get("id") == "ctx_p2c"][0].get("start_sha") == c4)
    result(c5, [c5], [], status="wip")
    check("커밋이 있는 wip 결과를 받고 닫는다", run("collect", "--bundle", "B0", "--from-worktree") == 0
          and run("wave", "close") == 0 and b0()["p2"]["cursor"] == c5)
    check("wip 커밋을 올리기 전에는 다음 P2 파동을 열지 않는다(사유: 원격)",
          refused_for("넘김·push 뒤에 연다", "wave", "open", "--bundles", "B0", "--stage", "P2"))
    check("받아들인 wip 결과의 커밋도 올린다(다음 파동을 열 수 있게)",
          run("push", "--bundle", "B0") == 0 and ls_remote(wt, "feat/b0") == c5)
    check("wip 결과에는 게이트를 걸지 않는다", refused_for("complete 결과가 아니다", "gate-check", "--bundle", "B0"))
    check("올린 뒤에는 다음 P2 파동을 연다", run("wave", "open", "--bundles", "B0", "--stage", "P2") == 0)
    cur.update(S=c5, wave=open_wave_id())
    run("record-dispatch", "--bundle", "B0", "--dispatch", "ctx_p2d", "--spec-file",
        spec_file(f"spec-B0-P2-{cur['wave']}.md", "B0", "feat/b0", "t/b0", wt, cur["wave"], stage="P2(구현)"))
    c6 = wc({"lib/feature/b0/blocked.dart": "b\n"}, "막히기 전까지의 커밋")
    result(c6, [c6], [], status="blocked", questions=[{"id": "Q1", "tag": "POLICY", "text": "경계값", "default": "그대로"}])
    check("커밋이 있는 blocked 결과를 받고 닫는다",
          run("collect", "--bundle", "B0", "--from-worktree") == 0 and run("wave", "close") == 0)
    check("blocked 결과에는 게이트를 걸지 않는다", refused_for("complete 결과가 아니다", "gate-check", "--bundle", "B0"))
    check("받아들인 blocked 결과의 커밋도 올리고, 그 뒤 다음 P2 파동을 열 수 있다",
          run("push", "--bundle", "B0") == 0 and ls_remote(wt, "feat/b0") == c6
          and run("preflight", "--bundle", "B0", "--stage", "P2") == 0)
    # 결과 전용 파동 — 새 커밋 없이 앞 파동들의 컴포넌트·영수증으로 complete 를 낸다(여러 파동에 걸친 complete)
    check("결과 전용 P2 파동을 연다", run("wave", "open", "--bundles", "B0", "--stage", "P2") == 0)
    cur.update(S=c6, wave=open_wave_id())
    run("record-dispatch", "--bundle", "B0", "--dispatch", "ctx_p2e", "--spec-file",
        spec_file(f"spec-B0-P2-{cur['wave']}.md", "B0", "feat/b0", "t/b0", wt, cur["wave"], stage="P2(구현)"))
    result(c6, [], [{"id": "c1", "commits": [nc1, nc2], "receipt": RD + "c1.md"}])
    check("앞 파동들의 검토 안 된 구현 커밋이 남았으면 결과 전용 complete 를 닫지 않는다(P2 구간 전체를 본다)",
          close_refused("어느 컴포넌트에도 속하지 않은 커밋"))
    rr = wc(receipt_files("c1", c6, [], body=f"component: c1 · reviewed: {c6[:12]}\n다시 봤다\n"), "c1 다시 검토")
    result(rr, [rr], [{"id": "c1", "commits": [nc1, nc2, c4, c5, c6], "receipt": RD + "c1.md"}])
    check("다시 검토받아 그 커밋들을 컴포넌트에 넣으면 앞 파동들에 걸친 complete 를 받고 닫는다",
          run("collect", "--bundle", "B0", "--from-worktree") == 0 and run("wave", "close") == 0)
    check("  그 뒤 push 하면 게이트를 걸 수 있다", run("push", "--bundle", "B0") == 0
          and run_stdout("gate-check", "--bundle", "B0") == (0, rr + "\nP2\n"))
    _selftest_p6_rehandover(check, {**c, **locals()})

    # ── 머지 기록(set --merged-*) — 그 묶음이 올린 HEAD 를 담고 dev 에 들어간 커밋만 받는다
    ph = b0()["p2"]["pushed_head"]
    check("P2 를 올린 적 없는 묶음에는 머지 기록을 적지 않는다",
          refused_for("P2 를 원격에 올린 적이 없다", "set", "--bundle", "B1", "--merged-pr", "7", "--merged-commit", base_sha))
    check("그 묶음이 올린 HEAD 를 담지 않은 커밋(공통 조상)은 머지 커밋으로 받지 않는다",
          refused_for("올린 HEAD(", "set", "--bundle", "B0", "--merged-pr", "7", "--merged-commit", base_sha))
    off_dev = git(main, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-p", ph, "-m", "dev 밖 병합").decode().strip()
    check("dev 에 들어가지 않은 병합 커밋은 받지 않는다",
          refused_for("에 없다", "set", "--bundle", "B0", "--merged-pr", "7", "--merged-commit", off_dev))
    sh(main, *G, "merge", "-q", "--no-ff", "--no-edit", ph)
    sh(main, "git", "push", "-q", "origin", "dev")
    check("머지 전에는 다른 묶음이 그 묶음의 owns 와 겹치는 경로를 더할 수 없다(사유: 겹친다)",
          refused_for("겹친다", "set", "--bundle", "B1", "--add-owns", "lib/feature/b0/after-merge/"))
    check("그 묶음이 올린 HEAD 를 담고 dev 에 들어간 머지 커밋은 받는다",
          run("set", "--bundle", "B0", "--merged-pr", "7", "--merged-commit", head_of(main)) == 0
          and b0()["merged"]["merge_commit"] == head_of(main))
    check("머지된 묶음의 owns 는 겹침 검사에서 빠진다 — 뒤 묶음이 그 폴더를 owns 로 더할 수 있다",
          run("set", "--bundle", "B1", "--add-owns", "lib/feature/b0/after-merge/") == 0
          and "lib/feature/b0/after-merge/" in bundle_of(load(rf), "B1")["owns"])
    check("머지된 묶음은 다시 띄우지 않는다(사유: 머지된 묶음 — owns 가 풀려 두 손이 같은 파일을 밟는다)",
          refused_for("이미 dev 에 머지된 묶음이다", "preflight", "--bundle", "B0", "--stage", "P2"))
    # 아래 구현 의존 시험은 B0 를 다시 띄우므로 머지 기록과 방금 더한 owns 를 걷는다(시험 정리)
    r = load(rf)
    bundle_of(r, "B0").pop("merged", None)
    bundle_of(r, "B1")["owns"].remove("lib/feature/b0/after-merge/")
    save(rf, r)
    # ── 구현 의존(impl_depends) — 의존 묶음의 머지 커밋이 이 묶음에 들어 있어야 연다.
    #    이 모형에서 B1 은 구현까지 가지 않으므로 머지 기록을 명세에 직접 넣는다(set 검사는 바로 위에서 본다)
    r = load(rf)
    bundle_of(r, "B0")["impl_depends"] = ["B1"]
    save(rf, r)
    check("구현 의존 묶음이 머지 전이면 P2 를 열지 않는다",
          refused_for("아직 dev 에 머지되지 않았다", "preflight", "--bundle", "B0", "--stage", "P2"))
    stray = git(main, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "다른 데 머지된 커밋").decode().strip()
    r = load(rf)
    bundle_of(r, "B1")["merged"] = {"pr": 8, "merge_commit": stray}
    save(rf, r)
    check("그 머지 커밋이 이 묶음 HEAD 에 없으면 P2 를 열지 않는다",
          refused_for("이 묶음에 없다", "preflight", "--bundle", "B0", "--stage", "P2"))
    r = load(rf)
    bundle_of(r, "B1")["merged"] = {"pr": 8, "merge_commit": base_sha}
    save(rf, r)
    check("그 머지 커밋이 이 묶음에 들어 있으면 P2 preflight 통과", run("preflight", "--bundle", "B0", "--stage", "P2") == 0)
    r = load(rf)
    bundle_of(r, "B0")["impl_depends"] = []
    bundle_of(r, "B1").pop("merged", None)
    save(rf, r)

    _selftest_continue(check, {**c, **locals()})

    # ── 회차 명세 읽기 — 모양·자리·실행 위치
    arr = os.path.join(rdir, "arr.json")
    put(arr, "[]\n")
    check("JSON 객체가 아닌 회차 명세는 읽지 않는다", broken_for("JSON 객체가 아니다", "--round", arr, "show"))
    with open(os.path.join(rt, LEDGER_FILES[1]), "rb") as fh:
        st_before = fh.read()
    with open(os.path.join(rt, LEDGER_FILES[1]), "wb") as fh:
        fh.write(st_before + b"\n<!-- stale -->\n")             # render 가 돌면 이 줄이 사라진다 — 안 돌았는지 본다
    rc, out = benv("dlp render", round_file=arr)
    with open(os.path.join(rt, LEDGER_FILES[1]), "rb") as fh:
        st_after = fh.read()
    with open(os.path.join(rt, LEDGER_FILES[1]), "wb") as fh:
        fh.write(st_before)
    check("회차 명세를 못 읽으면 env.sh 가 진행판 쓰기를 거부하고 dlp 를 부르지 않는다(«닫힘» 으로 읽지 않는다)",
          rc == 2 and "회차 명세가 JSON 객체가 아니다" in out and st_after == st_before + b"\n<!-- stale -->\n")
    for where, cp in (("git 트리 밖", os.path.join(tmp, "elsewhere-round.json")),
                      ("다른 워크트리", os.path.join(wt, "docs/designs/copy/round.json"))):
        os.makedirs(os.path.dirname(cp), exist_ok=True)
        shutil.copyfile(rf, cp)
        check(f"회차 트리 밖({where})의 명세 사본은 읽지 않는다", broken_for("밖에 있다", "--round", cp, "show"))
    e = {k: v for k, v in os.environ.items() if k not in TEST_KNOBS}
    p = subprocess.run([sys.executable, os.path.abspath(__file__), "--round", rf, "show"], env=e, capture_output=True, text=True)
    check("회차 트리가 쓰는 판이 아닌 round.py 로는 명세를 읽지 않는다", p.returncode == 2 and "회차 트리가 쓰는 판" in p.stderr)
    p = subprocess.run([sys.executable, os.path.abspath(__file__), "--round", rf, "show"], env={**e, "DEV_BATCH_ANY_RUNNER": "1"},
                       capture_output=True, text=True)
    check("  시험용 손잡이(DEV_BATCH_ANY_RUNNER)를 켜면 읽는다", p.returncode == 0)


def _selftest_env(check):
    env_sh = os.path.join(os.path.dirname(os.path.abspath(__file__)), "env.sh")
    check("env.sh 가 round.py 옆에 있다", os.path.isfile(env_sh))
    base = {k: v for k, v in os.environ.items() if k not in ("DEV_BATCH_ROUND", "DEV_BATCH_PATHS") + TEST_KNOBS}
    tdir = tempfile.mkdtemp(prefix="round-selftest-env.")
    fake = os.path.join(tdir, "fake.py")
    with open(fake, "w", encoding="utf-8") as fh:
        fh.write("import sys\nsys.exit(0 if sys.argv[1:] == ['a1'] else 5)\n")
    tool_paths = os.path.join(tdir, "paths.txt")
    with open(tool_paths, "w", encoding="utf-8") as fh:
        fh.write(SELFTEST_PATHS + f"tool.fake={fake}\n")

    def shell(sh_, script, extra=None):
        p = subprocess.run([sh_, "-c", script], env={**base, **(extra or {})}, capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    for sh_ in ("bash", "zsh"):
        if not shutil.which(sh_):
            check(f"{sh_} 가 있다", False)
            continue
        rc, out = shell(sh_, f'source "{env_sh}"; dbr validate')
        check(f"{sh_}: DEV_BATCH_ROUND 없이는 회차 명령을 거부한다(폴백 없음)", rc != 0 and "DEV_BATCH_ROUND" in out)
        rc, out = shell(sh_, f'source "{env_sh}"; dev_batch_env_check',
                        {"DEV_BATCH_ROUND": "/nonexistent/round.json", "DEV_BATCH_ANY_RUNNER": "1"})
        check(f"{sh_}: env 점검이 시험용 손잡이를 잡고 기기 배분은 요구하지 않는다",
              rc != 0 and "DEV_BATCH_ANY_RUNNER" in out and "UDID" not in out)
        rc, out = shell(sh_, f'source "{env_sh}"; dbtool fake a1 >/dev/null && echo FAKE_OK; '
                             f'dbtool nope >/dev/null 2>&1; echo "NOPE_RC=$?"', {"DEV_BATCH_PATHS": tool_paths})
        check(f"{sh_}: dbtool 이 tools.<이름> 을 부르고, 설정에 없는 도구는 rc 3 으로 알린다", "FAKE_OK" in out and "NOPE_RC=3" in out)


# ---------------------------------------------------------------- 진입
def build_parser():
    ap = argparse.ArgumentParser(prog="round.py", description="develop-batch 회차 명세와 범위 검사")
    ap.add_argument("--round", help="회차 명세 절대경로(없으면 DEV_BATCH_ROUND)")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--fail-fast", action="store_true", help="--selftest 와 함께 — 첫 실패 확인에서 멈춘다(mutation testing 용)")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("init"); p.add_argument("--id", required=True); p.add_argument("--base-ref")
    p.add_argument("--main-volatile", action="append")
    p = sub.add_parser("add-bundle")
    for k in ("--id", "--feature", "--title", "--track", "--rev", "--branch", "--worktree"):
        p.add_argument(k, required=True)
    p.add_argument("--track-mode", required=True, choices=("new", "existing"))
    p.add_argument("--parent-track")
    for k in ("--carries", "--write", "--required", "--scratch", "--owns", "--shared", "--plan-depends", "--impl-depends"):
        p.add_argument(k, action="append")
    p.add_argument("--merge-order", type=int)        # 새 묶음은 필수 — 이어 가는 묶음(--continues)만 앞 묶음 것을 물려받는다
    p.add_argument("--continues")
    p = sub.add_parser("contract"); p.add_argument("--path", required=True); p.add_argument("--owner", required=True)
    p = sub.add_parser("set")
    p.add_argument("--bundle"); p.add_argument("--add-owns", action="append"); p.add_argument("--add-shared", action="append")
    p.add_argument("--orca-run"); p.add_argument("--resume")
    p.add_argument("--merged-pr", type=int); p.add_argument("--merged-commit")
    p = sub.add_parser("approve")
    for k in ("--what", "--by", "--at", "--quote"):
        p.add_argument(k, required=True)
    sub.add_parser("validate")
    p = sub.add_parser("show"); p.add_argument("--bundle"); p.add_argument("--json", action="store_true")
    sub.add_parser("ready")
    p = sub.add_parser("deliver"); p.add_argument("--bundle", required=True)
    p = sub.add_parser("preflight"); p.add_argument("--bundle", required=True); p.add_argument("--stage", default="P1")
    p = sub.add_parser("wave"); p.add_argument("wave_cmd", choices=("open", "close", "abort", "status", "is-open"))
    p.add_argument("--bundles"); p.add_argument("--stage", default="P1"); p.add_argument("--why")
    p.add_argument("--workers-stopped", action="store_true")
    for name in ("dispatch-check", "record-dispatch"):
        p = sub.add_parser(name); p.add_argument("--bundle", required=True); p.add_argument("--spec-file", required=True)
        if name == "record-dispatch":
            p.add_argument("--dispatch", required=True)
    p = sub.add_parser("collect"); p.add_argument("--bundle", required=True); p.add_argument("--result-file")
    p.add_argument("--from-worktree", action="store_true"); p.add_argument("--component-ids")
    p = sub.add_parser("handover"); p.add_argument("--bundle", required=True)
    p.add_argument("--merge-ref"); p.add_argument("--receipts")
    p = sub.add_parser("rehandover"); p.add_argument("--bundle", required=True)
    p.add_argument("--merge-ref"); p.add_argument("--depends", action="append")
    p.add_argument("--abandon", action="store_true")
    p = sub.add_parser("p2-adopt"); p.add_argument("--bundle", required=True); p.add_argument("--why", required=True)
    p = sub.add_parser("p6-gaps"); p.add_argument("--bundle", required=True); p.add_argument("--gap", action="append")
    p.add_argument("--source"); p.add_argument("--reopen", action="store_true"); p.add_argument("--why")
    p = sub.add_parser("push"); p.add_argument("--bundle", required=True)
    p = sub.add_parser("gate-check"); p.add_argument("--bundle", required=True)
    p = sub.add_parser("gate-run"); p.add_argument("--bundle", required=True); p.add_argument("--fast", action="store_true")
    p = sub.add_parser("decide"); p.add_argument("--decided", required=True); p.add_argument("--quote", required=True)
    p.add_argument("--bundle"); p.add_argument("--supersedes", default="")
    p = sub.add_parser("paths"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("tool-path"); p.add_argument("name")
    p = sub.add_parser("ledger-read"); p.add_argument("dlp_args", nargs=argparse.REMAINDER)
    p = sub.add_parser("ledger-write"); p.add_argument("dlp_args", nargs=argparse.REMAINDER)
    p = sub.add_parser("interrupted-save"); p.add_argument("--bundle", required=True)
    p.add_argument("--clean", action="store_true")
    p = sub.add_parser("review-head"); p.add_argument("--file", required=True)     # 워커가 검토 직후 부른다(회차 명세 불필요)
    p.add_argument("--component", required=True); p.add_argument("--reviewed", required=True)
    p = sub.add_parser("check-p1"); p.add_argument("--bundle", required=True)
    p = sub.add_parser("approve-p1"); p.add_argument("--bundle", required=True)
    p.add_argument("--by", required=True); p.add_argument("--at", required=True); p.add_argument("--component-ids")
    p = sub.add_parser("check-scope"); p.add_argument("--bundle", required=True)
    p = sub.add_parser("digest"); p.add_argument("--bundle", required=True); p.add_argument("--file", required=True)
    p = sub.add_parser("guard"); p.add_argument("guard_cmd", choices=("check",))
    return ap


COMMANDS = {"init": cmd_init, "add-bundle": cmd_add_bundle, "contract": cmd_contract, "set": cmd_set,
            "approve": cmd_approve, "validate": cmd_validate, "show": cmd_show, "ready": cmd_ready,
            "deliver": cmd_deliver, "preflight": cmd_preflight, "wave": cmd_wave,
            "dispatch-check": cmd_dispatch_check, "record-dispatch": cmd_record_dispatch, "collect": cmd_collect,
            "check-p1": cmd_check_p1, "approve-p1": cmd_approve_p1, "check-scope": cmd_check_scope,
            "digest": cmd_digest, "guard": cmd_guard, "handover": cmd_handover, "p2-adopt": cmd_p2_adopt,
            "push": cmd_push, "gate-check": cmd_gate_check, "rehandover": cmd_rehandover, "p6-gaps": cmd_p6_gaps,
            "ledger-write": cmd_ledger_write, "interrupted-save": cmd_interrupted_save, "review-head": cmd_review_head,
            "gate-run": cmd_gate_run, "decide": cmd_decide, "paths": cmd_paths, "tool-path": cmd_tool_path,
            "ledger-read": cmd_ledger_read}


def _decisions_mod():
    """프로젝트의 결정 기록 도구(tools.decisions) — 세션을 회차 폴더에 묶는 데 쓴다. 없으면 None(묶지 않는다)."""
    p = tool_path("decisions")
    if not p:
        return None
    spec = importlib.util.spec_from_file_location("decisions_for_round", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# 세션을 회차에 묶는 명령 — 오케스트레이터만 부르는 «강한» 명령(회차를 만들거나 파동을 열고 닫거나 디스패치를 기록한다)뿐이다.
# collect·push·ready·preflight·set·gate-check 같은 약한 명령은 분석·검증 세션도 부르므로 묶지 않는다(묶으면 그 세션이 압축될 때
# 남의 회차 결정이 들어간다). 프로젝트가 결정 기록 도구(tools.decisions)를 갖고 있을 때만 쓴다.
_BIND_CMDS = {"init", "add-bundle", "approve", "approve-p1", "handover", "rehandover", "p2-adopt", "p6-gaps", "wave", "record-dispatch"}


def _bind_session(a):
    """세션을 회차 폴더에 묶는다. 강한 명령만 묶는다(약한 명령·읽기 전용 wave status·is-open 은 안 묶는다). 묶을 수 없는 경우는 조용히
    넘기고, 어떤 오류도 부른 명령을 막지 않는다."""
    try:
        if a.cmd not in _BIND_CMDS or (a.cmd == "wave" and a.wave_cmd in ("status", "is-open")):
            return
        mod = _decisions_mod()
        if mod is not None:
            mod.bind_session(os.path.dirname(os.path.abspath(round_path(a))))
    except BaseException:                       # noqa: BLE001
        pass


def main_(argv):
    a = build_parser().parse_args(argv)
    if a.selftest:
        return selftest(fail_fast=a.fail_fast)
    if a.fail_fast:
        eprint("⛔ [round] --fail-fast 는 --selftest 와 함께만 쓴다")
        return 2
    if not a.cmd:
        build_parser().print_help(sys.stderr)
        return 2
    try:
        if not _IN_SELFTEST and a.cmd != "review-head":   # review-head 는 워커가 명세 없이 부른다 — 프로젝트 경로가 필요 없다
            configure(_config_tree(a))
        return COMMANDS[a.cmd](a)
    except Refused as exc:
        eprint(str(exc))
        return 1
    except Broken as exc:
        eprint(f"⛔ [round] {exc}")
        return 2
    finally:
        _bind_session(a)


if __name__ == "__main__":
    sys.exit(main_(sys.argv[1:]))
