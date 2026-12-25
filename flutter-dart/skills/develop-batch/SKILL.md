---
name: develop-batch
description: "기능 개발 여러 바퀴를 한 회차로 묶어 워커들로 병렬 개발한다. '이 기능들 묶어서 병렬로 개발해', '개발 일괄로 돌려'. 기능 하나면 develop-looping-process. 기능 개발 여러 바퀴를 한 회차로 묶어 병렬로 굴리는 일괄 오케스트레이터(라우터). develop-batch 는 develop-looping-process 루프 여러 바퀴를 묶는다 — 묶음 하나가 실행 트랙·리비전 하나의 루프 한 바퀴(P1~P7)다. 워커(Orca worker)가 묶음마다 자기 워크트리에서 계획하고 구현하며, 진행판 기록·게이트·기기·머지·보고는 이 세션이 회차 트리에서 단일 레인으로 맡는다. 트리거 — '이 기능들 묶어서 병렬로 개발해'·'개발 일괄로 돌려'·'develop-batch'·'트랙 여러 개를 워커들로 동시에'·'멀티에이전트로 기능 개발 나눠서'. 워커는 Orca(orca CLI·orchestration 스킬)로 띄우므로 Orca 가 있어야 한다. ⚠️ 기능 하나면 develop-looping-process 가 맞다. 단계마다 할 일은 기존 단계 스킬(feature-plan·feature-implement·visual-verify·feature-runtime-qa·feature-scenario-audit·feature-gap-fix·pr)이 갖고 있고 이 스킬은 그것을 복사하지 않는다. 이 판(3판)은 계획(P1)·구현(P2)·갭 수정(P6) 파동을 연다. 파동은 묶음 일부만 먼저 닫을 수 있고, 구현 도중 dev 를 다시 받는 재넘김이 있다."
---

# /develop-batch — 개발 루프 여러 바퀴를 한 회차로 묶어 병렬로 굴리는 총괄(라우터)

> 정책: **진행판(dlp)에 쓰는 것은 오케스트레이터 하나다.** 회차 트리에서만 쓴다. 워커는 dlp.py 쓰기 명령을 부르지 않는다.
> 정책: **게이트를 부르는 것도 오케스트레이터 하나다.** 제출 주체가 하나일 뿐 실제 동시 실행은 게이트 도구(`ci.batch`)가 정한다. 그 도구가 없으면 묶음마다 직렬로 돈다.
> 정책: 남의 워크트리·남의 시뮬레이터를 건드리지 않는다. 내가 만든 것만 지운다(`tool.worktree_teardown`, 없으면 `git worktree remove`).
> 정책: 사용자가 콕 집어 말한 값·동작을 혼자 바꾸지 않는다 — ⛔ 로 올린다(`ref.app_rules`(기본 `AGENTS.md`)의 Explicit user request contract).
> 정책: **대화가 압축된 뒤에는 이 파일과 지금 단계의 절을 다시 연다.** 압축 뒤 다시 붙는 것은 이 파일의 앞부분(약 5,000토큰)뿐이라
> 단계 절차가 빠진다. 프로젝트의 결정 기록 도구(`tool.decisions`)에 압축 직후 훅이 있으면 그 훅도 같은 안내 한 줄을 붙인다
> (이 파일을 나누지 않고 «다시 연다» 안내만 넣는다). 훅이 없으면 압축 뒤 회차 폴더의
> `decisions.jsonl` 도 직접 다시 연다.
> 이 문서에서 `dbr` = `round.py`, `dbtool <이름>` = 프로젝트 선택 도구 `tool.<이름>`(없으면 rc 3), `dlp` = 회차 트리가 쓰는 `dlp.py`
> (파동이 열려 있으면 그 파동에 든 묶음의 트랙·브랜치 쓰기를 거부한다), `decide` = 결정 기록 — 전부 `scripts/env.sh` 의 함수다. 블록마다
> `DEV_BATCH_ROUND` 를 export 하고 env.sh 를 source 한다(셸 상태는 Bash 호출 사이에 안 남는다).

## 필요한 것

- **Orca.** 워커(P1·P2·P6 파동)는 Orca worker 로 띄운다. `orca` CLI 와 orchestration 스킬이 있어야 하고, 명령의 판은
  `orca skills get orchestration` 이 내는 안내를 따른다. Orca 가 없으면 이 스킬을 쓰지 않는다 — 기능을 하나씩 `develop-looping-process` 로 돈다.
- **함께 설치할 스킬과 에이전트.** 형제 스킬 `develop-looping-process`(진행판 도구 `dlp.py`)·`feature-plan`·`feature-implement`·
  `feature-gap-fix`·`visual-verify`·`feature-runtime-qa`·`feature-scenario-audit`·`pr`, 에이전트
  [`develop-batch-worker`](../../agents/develop-batch-worker.md)·`isolated-adversarial-verifier`·`runtime-qa-verifier`·`roi-screen-author`.
  이 파일들의 해시가 «하네스 판» 이다. 프로젝트가 스킬을 레포 안(`.claude/skills/`·`.claude/agents/`)에 들고 있으면 트리마다 그
  사본을 보고, 아니면 이 스킬이 설치된 모음을 본다(`dbr paths` 의 `harness_base`).
- **git 원격과 통합 브랜치.** 회차 base 는 `<원격>/<통합 브랜치>` 다(`dbr init --base-ref`, 기본 `origin/dev` · 없으면 원격 기본 브랜치).
  이 문서의 «dev» 는 그 통합 브랜치다. 묶음 브랜치를 push 할 권한이 있어야 한다.
- **gitignore 된 작업 폴더 `<private>`.** 회차 폴더(`<private>/handoff/<id>/`)·워커 결과(`<private>/dev-batch-results/`)·공동 계약
  사본(`<private>/dev-batch-inputs/`)이 여기 산다. gitignore 가 안 돼 있으면 P2 닫기의 «작업 트리가 깨끗하다» 가 늘 실패한다.
- **Flutter 레이아웃.** 회귀 테스트는 `<test_root>` 아래 `*_test.dart` 에 `@Tags(['regression'])` 로 단다(P6 닫기가 본다).

경로는 하드코딩하지 않는다. 처음 한 번 아래로 묻고, 이후 `<docs>` 같은 자리표시자는 그 출력 값이다.

```bash
DLP="<이 스킬 폴더>/../develop-looping-process/scripts/dlp.py"   # 스킬이 로드된 실제 경로 기준
python3 "$DLP" paths [--feature <feature>]   # key=value 줄. 없는 것은 "(없음)" 이 붙는다
python3 "$DLP" gates                         # 게이트 명령, 한 줄에 하나
```

`<docs>`=`docs` · `<state>`=`state` · `<status>`=`status` · `<specs>`=`specs` · `<impl>`=`impl` · `<private>`=`private` ·
`<feature_root>`=`layout.feature_root` · `<test_root>`=`layout.test_root` 다. `round.py` 도 같은 출력을 읽는다(`dbr paths` 로 무엇을 읽었는지 본다).
이 스킬이 쓰는 선택 도구와 없을 때의 길:

| 키 | 쓰는 자리 | 없으면 |
|---|---|---|
| `ci.batch` | P2·P6 게이트 — 여러 묶음을 한 큐로 제출 | `dbr gate-run --bundle <B>` 가 gate-check 뒤 그 묶음 트리에서 `ci.remote` 나 `gates` 를 직렬로 돌린다 |
| `ci.remote` | 게이트 한 번(그 묶음 트리에서) · `--fast` 빠른 되먹임 | `gates` 를 로컬에서 순서대로. `--fast` 는 시험(test) 명령을 뺀 나머지 |
| `tool.orca_batch` | 워커 띄우기·기다리기 래퍼(**새 키**) | `orca orchestration` 을 직접(아래 «P1) 계획 파동» 과 «기다리기·회수») |
| `tool.worktree_setup` | 회차 트리·묶음 워크트리 세우기 | `git worktree add` 로 형제 경로에 세우고 gitignore 파일(비밀 설정 등)은 프로젝트 README 대로 복사 |
| `tool.worktree_teardown` | 회차를 마친 뒤 정리 | `git worktree remove`(내가 만든 것만) |
| `tool.decisions` | 결정 기록과 압축 직후 재주입 훅 | `dbr decide` 가 회차 폴더 `decisions.jsonl` 에 적는다(훅은 없다) |

## 무엇 — 역할 한정

**라우터다.** 묶음 하나의 단계를 어떻게 하는지는 develop-looping-process 와 단계 스킬이 갖고 있다. 이 스킬은
루프 바깥만 맡는다 — **회차에 넣을 루프를 고르고 나누고, 루프마다 워커를 붙이고, 여러 루프가 함께 쓰는 단일
레인(진행판 기록·게이트 제출·기기 배분·머지·보고)을 맡는다.**

- 묶음 하나 = 실행 트랙·리비전 하나 = 브랜치 하나 = 워크트리 하나 = 루프 한 바퀴. «기능 하나» 가 아니다 — 같은
  기능 안에서도 로직 다음 판과 화면 통합은 서로 다른 묶음이다. 예외는 머지 전 묶음의 다음 판(이어 가는 묶음) 하나다.
  그 묶음은 앞 묶음의 브랜치·워크트리를 물려받고, 앞 묶음은 넘겨진 묶음이 되어 다시 띄우지 않는다.
- 루프 한 바퀴보다 작은 일(말단 위젯, 공용 어댑터)은 묶음을 따로 만들지 않고 그 묶음 P2 안의 컴포넌트 작업으로 둔다.
- 회차 명세(`round.json`)는 회차의 사실만 든다. 단계·승인 상태의 정본은 진행판이다 — 명세가 두 번째 상태 머신이
  되면 둘이 어긋난다.

## 단계

| 단계 | 누가 | 병렬 | 들어가는 조건 | 나오는 조건 |
|---|---|---|---|---|
| **0 회차 준비** | 오케스트레이터 | — | 사람이 승인한 회차 계획(묶음·의존·공동 계약) | 회차 트리 · `round.json` · 묶음 워크트리 · 진행판 트랙과 P1 시작 기록 |
| **P1 계획 파동** | `develop-batch-worker` × M — **Orca worker** | O(구현 워커 셋까지) | `dbr wave open`(preflight 통과) | 결과 JSON 회수 → `dbr wave close`(check-p1 · 보호 영역 지문) |
| **P1 승인** | 사람 | — | 파동이 닫혔다 | 결정 페이지 답 → 스펙 미리 보기(`ac_trace.py spec`) → `dbr approve-p1` → `dlp set-lane` → `dlp approve` |
| **P1→P2 넘김** | 오케스트레이터 | — | 계획 승인 · 회차 트리에 P2 판 dev | `dbr handover` — 승인본 커밋 · dev 병합 · push · 묶음별 하네스 판 |
| **P2 구현 파동** | `develop-batch-worker` × M — Orca worker | O(구현 워커 셋까지) | `dbr wave open --stage P2`(preflight) | 결과 파일 회수 → `dbr wave close [--bundles …]`(커밋 구간·영수증·등록부·원격) |
| **P2 게이트** | 오케스트레이터 | `ci.batch` 큐(없으면 직렬) | complete 결과로 닫힌 묶음 | `dbr push` → 게이트(`ci.batch`, 없으면 `dbr gate-run`) 초록 → 진행판 P2 기록 |
| **P3~P5 검증** | 오케스트레이터 · 검증자 | 정독 O · 기기 직렬(P3 → P4 → P5 기기 레인) | 묶음 head 동결 · 그 head 의 full 게이트 초록 | 단계 스킬을 묶음마다(아래 «P3~P5») |
| **P6 갭 수정 파동** | `develop-batch-worker` × M — Orca worker | O | P5 확정 HIGH GAP 을 `dbr p6-gaps` 로 고정 · `dbr wave open --stage P6` | 결과 회수 → `dbr wave close`(구간 · GAP 마다 수정 커밋과 회귀 테스트) → push → 게이트 → 진행판(«P6 닫은 뒤») |
| **P7 PR·머지** | 오케스트레이터(`pr` 스킬) | 머지 순서대로 | 묶음 DONE | 묶음마다 dev 머지 · 머지마다 배포 여부 질문(`pr` 스킬이 정한 대로) · 회차 폴더의 `spec-diff-<묶음>.md`(«P1 승인» 의 «기획서 대조 모음»)를 PR 본문 «기획서와 다른 점» 으로 옮긴다([`_shared/spec-diff-marks.md`](../_shared/spec-diff-marks.md)) |
| **8 진행판 PR·보고·정리** | 오케스트레이터 | — | 묶음 머지 | 진행판 PR(별도 게이트) · 보고서 Artifact · 워커 정산(`orca orchestration worker-list --run`) · 워크트리 정리 |

⚠️ **이 판(3판)이 여는 것은 P1·P2·P6 파동이다.** 구현 단계(P2·P6)의 배치 책임은 이렇게 나뉜다. 워커는 자기 브랜치에서
구현·테스트·커밋을 하고, P2 에서는 컴포넌트마다 격리 검토 영수증까지, P6 에서는 확정 GAP 마다 회귀 테스트까지 한다.
오케스트레이터는 넘김·재넘김·push·게이트·진행판 기록을 한다. 컴포넌트 검토자는 Codex 가 아니라 격리 에이전트다
(워커 정의 «P2» 6번).

## 불변식 — 깨면 무슨 일이 나나

| 규칙 | 깨면 |
|---|---|
| **진행판은 오케스트레이터만, 회차 트리에서만 쓴다** | 진행판은 단일 JSON 파일이다. 워커 트리마다 사본을 고치면 dev 에서 충돌하고, 한쪽 기록이 조용히 사라진다 |
| **회차 트리는 메인 레포가 아니다** | 메인 레포는 dev 다. 진행판을 거기 쓰면 dev 에 직접 커밋하게 된다. `dbr init` 이 거부한다 |
| **파동 동안 보호 영역을 동결한다** | 워커가 도는 동안 진행판이 아무 길로나 바뀌면, 전후 비교가 오케스트레이터의 정상 기록과 워커의 침범을 가르지 못한다. 그래서 열린 파동에 든 묶음의 결과는 회차 폴더에만 모으고, 그 묶음을 닫은 뒤에 진행판에 쓴다. 진행판은 env.sh 의 `dlp` 로만 쓴다. 그 `dlp` 는 열린 파동 묶음의 트랙·브랜치 쓰기를 거부하고, 나머지 쓰기는 전후 해시를 지문 옆 기록에 남긴다(아래 «파동 일부만 닫기»). 메인 레포도 보호 영역이라 파동 동안은 dev 를 받거나(pull) 파일을 고치지 않는다. 예외는 `dbr init --main-volatile` 로 적은 정확한 경로(원격 게이트 도구가 메인 레포에 남기는 회수 기록 같은 것)뿐이다 |
| **묶음 워크트리는 회차 기준 sha 에서 자른다** | 자를 때마다 fetch 하면 묶음마다 base 가 달라진다. `dbr add-bundle` 이 HEAD == 회차 base 를 확인한다. 예외는 머지 전 묶음의 다음 판 하나다(`--continues`, 아래 «머지 전 묶음의 다음 판») |
| **하네스 판이 같아야 띄운다** | 워커는 자기 워크트리의 워커 정의·단계 스킬을 읽는다. 판이 다르면 다른 지시를 따른다. 파동을 열 때와 띄우기 직전에 해시로 본다(파일이 없으면 다른 판으로 친다). 판은 묶음마다 적는다(`bundle.harness`) — P1 묶음은 회차를 세운 판, P2 묶음은 넘김이 dev 를 들인 판이다. 넘김은 회차 트리와 묶음 트리의 판이 같을 때만 끝난다 |
| **P2 워커는 커밋까지만 한다** | push·게이트·진행판을 워커가 하면 검사 전의 커밋이 원격과 진행판에 남는다. 파동을 닫을 때 원격 브랜치가 열 때 그대로인지 본다 |
| **P2 결과는 파일로 받는다** | Orca `worker-read` 는 긴 메시지를 자른다. 워커가 `<private>/dev-batch-results/result-<묶음>-<단계>-<파동>.json` 에 쓰고 `dbr collect --from-worktree` 가 회차 폴더로 옮겨 받는다 |
| **워커 spec 은 Write 로 파일에 쓴다** | heredoc 을 Bash 명령 안에 펼치면 명령 검사 훅이 그 산문을 명령으로 읽고 호출 전체를 거부한다. Orca 안내도 heredoc 을 금지한다(셸이 멈출 수 있다) |
| **워커는 정해진 한 길로 띄우고 기다린다** | `tool.orca_batch` 가 있으면 그것으로만, 없으면 아래 «띄우기» 의 `orca orchestration` 명령으로만 한다. 손으로 섞어 치면 run id·dispatch id 를 엉뚱한 칸에서 읽거나, 감시 루프가 메시지를 먼저 가져가 질문을 놓친다 |
| **공동 계약은 소유 묶음이 승인된 뒤 고정하고, 사본으로 전한다** | 계획 워커들이 서로 다른 판의 계약을 보고 계획을 세운다. 워커는 남의 트리를 읽지 않으므로 `dbr deliver` 가 읽는 묶음의 트리에 gitignore 사본(`<private>/dev-batch-inputs/…`)으로 넣는다. preflight 가 사본 해시를 고정값과 대조한다 |
| **워크트리는 형제 경로, gitignore 파일까지** | 레포 안 중첩 워크트리는 메인의 custom_lint 를 죽인다. `tool.worktree_setup` 이 있으면 그것이 형제 경로와 gitignore 비밀 파일을 챙긴다. 없으면 `git worktree add` 로 형제 경로에 세우고 gitignore 파일은 프로젝트 README 대로 복사한다 |
| **검증자는 읽기 전용, Dart MCP 금지, 동시에 셋까지** | 워크트리 여럿을 언어 서버가 동시에 분석해 기계 부하가 크게 오른다 |
| **시뮬레이터는 한 번에 하나** | 여러 대를 켜면 메모리가 모자라고 남의 설치를 덮는다 |
| **디스패치·결과·승인은 파동 id 에 묶인다** | 거둔(abort) 파동의 결과로 닫거나 승인을 연결하면, 아무도 검사하지 않은 계획이 승인된다. spec 의 «파동» 줄을 워커가 결과의 `wave` 로 되돌려 주고, collect 가 지금 파동과 대조한다(결과 파일 이름에도 파동을 넣는다). 거두려면 `--workers-stopped` 로 옛 워커가 끝난 것을 확인했다고 적는다 |
| **승인은 닫을 때 검사한 내용에만 연결한다** | 파동을 닫을 때 산출물 지문을 적고, 승인할 때 지금 내용이 그 지문과 같은지 본다. 그 묶음의 마지막 계획 시도를 거뒀으면 앞 파동의 결과로 승인하지 않는다 — 그 뒤에 하려던 수정(사람 답 반영 등)이 빠진 계획이 승인된다 |
| **머지된 묶음·넘겨진 묶음은 다시 띄우지 않는다** | 머지 기록(`dbr set --merged-pr … --merged-commit …`)이 있는 묶음의 쓰기 경로는 겹침 검사에서 빠진다. 뒤 묶음이 그 폴더를 owns 로 받을 수 있게 하려는 것이다. 그 묶음을 다시 띄우면 두 손이 같은 파일을 밟으므로 preflight·handover·rehandover·p6-gaps 가 거부한다. 후속 작업은 새 묶음으로 세운다. 다음 판으로 넘겨진 묶음(`superseded`)도 같다. 같은 브랜치를 이어 간 묶음이 쓰므로 push·p2-adopt·gate-check·approve-p1·set·deliver·interrupted-save 까지 거부한다 |

⚠️ **검사가 못 보는 것(정직하게).** P2 닫기는 커밋 구간의 경로·영수증 메타데이터·검토 원문 해시·등록부 키 보존을
본다. 영수증의 내용(검토 지적이 타당했나, 반영이 옳았나)과 테스트가 수용조건을 다 덮었는지는 사람·검증자와 P3~P5 몫이다.
P6 닫기는 GAP 마다 커밋과 회귀 테스트 파일이 있는지만 본다. 고친 것이 옳은지, 그 테스트가 결함 경로를 정말 잠그는지는
P5 재감사의 격리 검증자가 본다. 파동 중 진행판 쓰기는 쓴 사람을 모른다. env.sh 의 `dlp` 를 거친 쓰기는 열린 파동 묶음의
기록만 막을 뿐이라, 워커가 같은 셸 함수로 다른 묶음의 기록을 쓰면 오케스트레이터의 쓰기와 구별하지 못한다. 쓰기 기록은
회차 폴더의 guard.json 에 있어서, 그 파일을 고쳐 사슬을 맞추는 것까지는 막지 못한다.
`check-p1`·`check-scope` 는 경로만 보고 작성자를 모른다 — 워커 A 가 워커 B 의
허용 경로에 쓰면 둘 다 통과한다. 다른 워커의 작업 트리 내용도 보호 영역이 아니다(정상적으로 움직인다). P1 파동
동안은 묶음 브랜치 ref 가 움직이면 안 되므로 그것만 본다. 보호 영역 지문은 파동을 열 때와 닫을 때 두 시점만
보므로 그사이 바꿨다가 되돌린 것은 못 본다. 필수 산출물은 «있나» 만 본다 — 문서 내용·ROI 계약의 타당성·계획의
완성도는 사람과 검증자 몫이다. gitignore 작업물(p1.scratch)은 선언만 하고 검사하지 않는다. Orca worker 의 셸이 배정
워크트리에 선다는 것은 다른 경로 접근을 기술적으로 막지 않는다 — 그 축은 워커 정의의 금지가 맡는다.

## 한 번 도는 법

### 0) 회차 준비

```bash
# ① 회차 트리 — 진행판을 쓰고 그 브랜치로 진행판 PR 을 낸다(형제 워크트리). tool.worktree_setup 이 있으면 그것으로 세운다
git fetch origin && git worktree add -b docs/dev-round-<id> "<메인 레포>-dev-round-<id>" origin/dev
RT="<메인 레포>-dev-round-<id>"                    # 절대경로
# ② 회차 명세 — 이후 블록마다 이 두 줄로 시작한다(<스킬 폴더> = 이 스킬이 로드된 실제 경로. 스킬을 레포 안에 들고 있으면 "$RT/.claude/skills/develop-batch")
export DEV_BATCH_ROUND="$RT/<private>/handoff/<id>/round.json"
source "<스킬 폴더>/scripts/env.sh"
dev_batch_env_check
dbr init --id <id> [--base-ref origin/<통합 브랜치>] [--main-volatile <원격 게이트가 메인 레포에 쓰는 파일>]
                                                 # base 를 당겨 sha 를 고정하고 하네스 판을 적는다
dbr approve --what "회차 계획 승인(…)" --by <사람> --at <YYYY-MM-DD> --quote "<사용자 원문>"
# ③ 묶음마다 — 회차 base sha 에서 자른다(dbr show 의 base)
git -C "$RT" worktree add -b feat/<묶음 브랜치> "<메인 레포>-<묶음>" <base sha>   # tool.worktree_setup 이 있으면: dbtool worktree_setup feat/<…> --base <base sha> --no-fetch
B="<메인 레포>-<묶음>"
dbr add-bundle --id B0 --feature <f> --title "<제목>" --track <트랙 id> --rev v1 --track-mode new \
  [--parent-track <부모 트랙>] [--carries <요구를 이어받는 원래 트랙> …] --branch feat/<…> --worktree "$B" \
  --write <쓸 수 있는 경로> … --required <반드시 낼 산출물> … [--scratch <gitignore 작업물>] \
  --owns <구현 단계에서 쓸 경로> … [--shared <함께 쓰는 등록부> …] \
  [--plan-depends B… ] [--impl-depends B… ] --merge-order <n>
dbr contract --path <공동 계약 파일> --owner B0  # 공동 계약이 있으면
dbr validate
# ④ 진행판(회차 트리) — 트랙과 P1 시작을 파동 전에 적는다
dlp add-track <트랙 id> --feature <f> --title "<제목>" --branch feat/<…> [--parent <부모 트랙>]
dlp set-track-status <트랙 id> active
dlp set-phase <트랙 id> v1 P1 wip --side logic
# ⑤ Orca Run — 회차마다 하나(tool.orca_batch 가 있으면: dbtool orca_batch run-create --objective …)
orca orchestration run-create --environment local --objective "개발 일괄 — <회차 id>" --json   # 결과의 Run id(run_…)
dbr set --orca-run <run_…>
```

계획 산출 경로의 실제 예(로직 묶음 하나). feature-plan 이 내는 것 — 스펙, 이해도·계획 문서, 복사한 이미지와 datamap 산출,
ROI 계약 — 을 모두 덮어야 계획 단계가 거부되지 않는다.

```bash
  --write <specs>/settings_logic.md \
  --write <impl>/settings-logic/ \
  --write <docs>/settings-logic.rois.json \
  --required <specs>/settings_logic.md \
  --required <docs>/settings-logic.rois.json \
  --required <impl>/settings-logic/plan.md \
  --scratch <private>/settings-logic/
```

공용 `scenario-matrix.md` 는 묶음이 쓰지 않는다(여러 워커가 같은 파일을 쓰게 된다). 시나리오는 묶음 계획 문서의 §QA 에
쓰고, 오케스트레이터가 파동을 닫은 뒤 공용 matrix 로 옮긴다.

경로 규칙: 목록의 경로는 레포 상대경로이고, `/` 로 끝나면 그 아래 전부다(자리표시자는 실제 값으로 바꿔 적는다). glob 은 받지 않는다. `lib/`·`<feature_root>/`·
`<docs>`·`<impl>` 같은 넓은 뿌리를 통째로 주면 거부된다(`dbr paths` 의 `broad_roots`) — 그 묶음이 실제로 쓸 하위 경로를 적는다. 묶음끼리
`p1.write`·`owns` 가 겹치면 거부된다(같은 파일에 손 둘). 머지 기록이 있는 묶음의 쓰기 경로는 이 겹침 검사에서 빠진다.
그래서 앞 묶음이 머지된 뒤에는 뒤 묶음이 그 폴더를 `dbr set --add-owns` 로 받을 수 있다. 함께 쓰는 등록부(i18n·라우트·
이벤트 계약 등)는 `shared` 로 적는다. P2 를 닫을 때 shared 의 JSON 등록부는 시작점의 키·값이 그대로 남았는지 본다
(더하기만 된다). 객체 배열은 식별 키(`id`·`key`·`nodeId`·`name` 가운데 값이 모두 있고 겹치지 않는 첫 키)로 짝지어
비교한다. 그래서 정렬된 등록부 중간에 새 항목을 끼워 넣어도 받는다. 기존 항목의 값을 바꾸거나 지우거나 순서를 옮기면
거부한다. 다만 묶음이 등록부 원점(넘김 뒤 P2 시작점, 재넘김이 있었으면 마지막 병합 커밋) 뒤에 스스로 넣은 항목은 뒤
파동에서 옮기거나 값을 고칠 수 있다. 지우는 것은 그 항목이라도 거부하고, 문자열을 객체로 바꾸는 것도 그 잎을 지운 것으로
거부한다(아래 «8) 진행판 PR» 바로 앞 문단). 식별 키가 없는 배열은 지금처럼 번호로 비교하고, 번호는 위치일 뿐이라 그 아래
값은 묶음이 넣은 것이라도 고치지 못한다. 묶음이 등록부 파일을 새로 만들었으면 그 파일의 값은 전부 묶음 몫이다. 기존 항목에 설명을 덧붙이려면 기존 문자열을 고치지 않고 같은
항목에 새 키를 더한다(거부 문구가 이 길을 안내한다).

**여러 묶음의 파일에 걸친 이름·시그니처 변경은 세 단계로 나눈다.** 한 묶음에서 한꺼번에 바꾸면 다른 묶음의 호출부가 깨진다.
① 먼저 머지할 묶음(대개 B0)이 옛 모양을 그대로 둔 채 새 모양을 더한다. ② 각 묶음이 자기 소유 파일의 호출부를 새 모양으로 옮긴다.
③ 모두 머지된 뒤 마지막 묶음이 검색으로 호출부가 0 인 것을 확인하고 옛 모양을 지운다. ②의 묶음은 ①에, ③의 묶음은 ②의 모든 묶음에
`--impl-depends` 로 잇는다. 옛 모양을 지울 묶음을 회차 명세에 넣지 못하면 남은 일로 적는다(두 모양이 함께 남는 것을 막는다).
옛 모양이 든 파일은 ③의 묶음 명세에 처음부터 `owns` 로 적지 않는다(①의 묶음과 겹쳐 validate 가 거부한다). ①의 머지 기록을 적은 뒤
`dbr set --bundle <③의 묶음> --add-owns <파일>` 로 받는다.

기존 트랙에 리비전을 더하는 dlp 명령은 아직 없다. 다음 판을 만들 때는 부모 트랙을 잇는 새 트랙(`--parent`)으로 간다.
이미 진행판에 있는 트랙을 그대로 쓰는 `--track-mode existing` 은 그 트랙이 아직 승인 전(approved 없음)이고 진행판의
브랜치가 묶음 브랜치와 같을 때만 쓴다. preflight 가 둘 다 본다. 배치는 P1 두 절반을 함께 승인하므로, 로직만 승인된
리비전에서 미완 결과를 옮기면 진행판이 거부한다(I-A). 트랙의 브랜치를 바꾸는 dlp 명령도 없다(`add-handoff` 는
기록만 남긴다). 조건이 안 맞으면 새 트랙(`--parent`)으로 간다.

### P1) 계획 파동

```bash
export DEV_BATCH_ROUND=…; source "<스킬 폴더>/scripts/env.sh"
dbr ready                                        # 지금 계획을 띄워도 되는 묶음
dbr deliver --bundle B1                          # 계획 의존 묶음이 있으면 — 고정 공동 계약을 그 트리에 사본으로 넣는다
dbr wave open --bundles B0[,B1,…]                # 묶음마다 preflight + 보호 영역 지문. 실패하면 사유를 고친다
# 묶음마다 — spec 은 Write 툴로 회차 폴더에 쓴다(아래 본보기)
dbr dispatch-check --bundle B0 --spec-file "$(dirname "$DEV_BATCH_ROUND")/spec-B0-P1-W1.md"
orca orchestration worker-start --environment local --run <run_…> \
  --spec-file "$(dirname "$DEV_BATCH_ROUND")/spec-B0-P1-W1.md" --worktree path:<묶음 트리 절대경로> \
  --agent claude --model claude-opus-5-5 --effort high --task-title "B0 P1 계획" \
  --json > "$(dirname "$DEV_BATCH_ROUND")/orca-worker-B0-P1-W1.json"   # 영수증 — dispatch id(ctx_…)를 여기서 읽는다
#   tool.orca_batch 가 있으면 대신: dbtool orca_batch worker-start --kind dev --dev-stage P1 --orch "$ORCH" --run <run_…> --spec-file … --branch feat/<…> \
#     --title "B0 P1 계획" --model claude-opus-5-5 --effort high --save …   # stdout = ctx_…
dbr record-dispatch --bundle B0 --spec-file "$(dirname "$DEV_BATCH_ROUND")/spec-B0-P1-W1.md" --dispatch <ctx_…>
# 다 띄운 직후 — 떠 있는 워커 수가 띄운 수와 같은지 본다(0 이면 안 떴다)
orca orchestration worker-list --environment local --run <run_…> --json     # tool.orca_batch: dbtool orca_batch worker-count --run <run_…> --expect <띄운 수>
```

`orca orchestration` 을 직접 쓸 때는 래퍼가 하던 확인을 오케스트레이터가 한다. 영수증의 dispatch id 는 `ctx_…` 이고(최상위
요청 id 를 쓰지 않는다), 영수증의 워크트리가 spec 의 «워크트리» 와 realpath 로 같아야 하며, 실제로 뜬 모델·effort 가 준 값과 같아야
한다. worker-start 가 실패하면 다시 치지 않는다 — 영수증의 `failedStage` 를 보고 Orca 안내(`orca skills get orchestration --reference
references/recovery-and-cleanup.md`)를 따르거나 사람에게 올린다. 여러 묶음은 한 셸 명령에서 함께 띄운다(Orca 안내 «parallel-start»).

`dbr wave open` 의 preflight 가 보는 것: 회차 명세 검사, 시험용 손잡이(`DEV_BATCH_ANY_RUNNER`) 꺼짐, 워크트리
맨 위·브랜치, 하네스 판 해시, HEAD == 기준 커밋, 계획 산출 밖 변경 없음, 계획 의존 묶음의 승인과 공동 계약 사본의 해시,
진행판 validate·render --check, 진행판 트랙의 현재 리비전·브랜치·feature 가 명세와 같은지와 그 리비전이 아직 승인 전인지, route 가 그 브랜치에서
`feature-plan` 을 가리키는지. `dispatch-check` 는 spec 머리 일곱 줄을 명세·열린 파동과 대조하고, 본문 어디에도 `<…>` 자리표시자가
남지 않았는지, 하네스 판과 공동 계약 사본이 그대로인지를 띄우기 직전에 다시 본다. 한 파동에서 한 묶음은 한 번만 띄운다.

#### 워커 모델·effort: 단계마다 다르다

| 파동 | `worker-start` 인자 | 근거 |
|---|---|---|
| P1 계획 | `--model claude-opus-5-5 --effort high` | Opus xhigh 는 과하다고 보고, Opus high 를 개발 흐름 전체에서 가장 높은 값으로 둔다 |
| P2 구현 · P6 갭 수정 | `--model claude-sonnet-5-5 --effort high` | 개발은 Sonnet high 로 한다. 코드를 고치는 자리는 QA B4 수정과 함께 모두 Sonnet high 다 |

오케스트레이터 세션도 Opus high 로 연다.
`orca orchestration worker-start` 에도, `tool.orca_batch` 의 `worker-start --kind dev` 에도 기본값이 없다. `--role`(roles.json)은 QA 회차 전용이라 `--model`·`--effort` 를 둘 다 줘야 띄우고,
단계에 따라 값을 고르는 일은 스크립트가 하지 않는다. 그래서 단계별 값은 이 표가 정본이고, 파동을 열 때 이 표의 값을 그대로 적는다.
`tool.orca_batch` 를 쓰면 각 파동의 단계를 `--dev-stage P1|P2|P6`로 넘긴다. 그러면 spec의 단계와 대조 후 시작한다. 시작 영수증은 요청·실제 agent, 모델·effort,
워크트리를 대조한다. 시작이 확인되지 않으면 같은 Run의 그 워크트리와 단계는 중복 실행을 막는다. dispatch가 있으면
먼저 `worker-show`로 확인하고, 필요하면 기존 회수·해제 절차에 따른다.

**계획 검증 라운드는 결정 질문이 먼저다.** P1 계획 검증은 워커가 feature-plan 대로 돈다. 검증자 지적 가운데 결함이 아니라 사람 결정이
필요한 것(POLICY·제품 판단)이 나오면 워커는 다음 검증 라운드를 돌리지 않고 그 지적을 결과 JSON 의 `questions` 에 담아 `wip` 로 돌려준다.
오케스트레이터는 그 질문을 결정 페이지로 먼저 묻고, 답을 받은 뒤 «재계획» 대로 그 묶음의 파동을 다시 열어 답을 반영하고 검증을 한 번 다시 돌게 한다.
결정을 기다리는 동안에는 그 묶음의 검증 라운드를 돌리지 않는다. 라운드 수의 상한은 P3~P5 와 같다. 3라운드에도 HIGH 면 원인 분석,
4라운드에도 HIGH 면 더 돌지 않고 사람에게 보고한다(정본 `isolated-adversarial-verifier.md` «라운드·종료·마무리 정리» 의 1~4번 ·
«개발 루프 계획(P1) 검증의 HIGH»). 결정을 기다리지 않고 검증 라운드를 계속 돌리면 계획 단계 비용이 다른 묶음의 몇 배로 늘어난다.

spec 본보기(`<…>` 가 남으면 `dispatch-check` 가 거부한다):

```text
너는 개발 일괄 진행의 **묶음 담당**이다. 역할 정의는 `<develop-batch-worker.md 절대경로>`(스킬 모음의 agents/ —
레포 안에 들고 있으면 이 워크트리의 `.claude/agents/`)에 있다 — **먼저 그 파일을 읽고 그대로 따른다.**

워크트리 : <절대경로>
묶음     : <B0>
브랜치   : <feat/…>
트랙     : <트랙 id>
리비전   : <v1>
단계     : P1(계획 — 배치 모드)
파동     : <W1 — dbr wave status 의 id. 결과 JSON 의 wave 로 그대로 돌려준다>

쓸 수 있는 경로(p1.write)   : <…>
반드시 낼 산출물(p1.required) : <…>
작업물 경로(p1.scratch)     : <… 없으면 «없음»>
공동 계약(읽기 전용)        : <원래 경로 → 이 트리의 사본 <private>/dev-batch-inputs/<경로> · 고정 다이제스트 — 없으면 «없음»>
입력                        : <승인된 회차 계획 · 결정 기록 · Figma 노드 · 앞 판 스펙>
진행 경로 추천               : <full|short — 근거 한 줄>
도구                        : <round.py · ac_trace.py 절대경로 — dbr paths 의 harness_base 아래 skills/develop-batch/scripts/round.py · skills/develop-looping-process/scripts/ac_trace.py>
경로                        : <specs · docs · impl · private · feature_root · test_root 의 실제 값(dbr paths)>
```

#### 기다리기·회수

**기본(`tool.orca_batch` 없음) — Orca 가 깨운다.** 다 띄웠으면 턴을 끝낸다. 감시 스크립트를 돌리거나 `check` 를 되풀이하지 않는다
(스크립트의 `check` 가 메일을 먼저 가져가 Orca 가 깨울 것이 없어진다 — Orca orchestration 안내). 깨어나면 받은 메시지 종류대로 한다.

| 받은 것 | 할 일 |
|---|---|
| `question` | 사람에게 올릴 것이면 올리고, 답은 `orca orchestration reply --id <메시지 id> --body-file <답 파일>` 로 준다. 진행판 기록(`add-block`)은 파동을 닫은 뒤에 한다 |
| `worker_done` | 아래 «worker_done» 대로 결과를 회수한다. 실패로 보고한 것을 완료로 적지 않는다 |
| `escalation`(`stopReason`) | `lost` 면 `worker-show` 부터(원래 에이전트가 아직 돌 수 있다), `exited` 면 프로세스가 끝난 것이 확인됐다 — 회수해서 원인을 보고 같은 파동을 거둘지(`wave abort`) 사람에게 올린다. 재시작은 사람에게 올린다 |
| 길을 잃었을 때 | `orca orchestration inbox --terminal run:<run_…> --limit 50` 이 이미 처리한 메일까지 보인다 |

워커에게 말할 것이 있으면 `orca orchestration send --to dispatch:<ctx_…> --subject … --body-file …` 를 쓴다(터미널에 직접 치지 않는다).

**`tool.orca_batch` 가 있을 때.** 기다리기를 그 래퍼의 `wait` 로 한다.

```bash
dbtool orca_batch wait --run <run_…> --event-line   # Monitor 도구로 건다(아래). 사건마다 «사건 <종류> <묶음id> … 로그=<경로>» 한 줄
```

`wait` 는 **Monitor 도구**로 건다. 명령은 `source "<스킬 폴더>/scripts/env.sh"; dbtool orca_batch wait --run <run_…> --event-line`,
시간 제한은 `--max-minutes`(기본 25분)보다 길고 30분 이하로 준다. 사건 한 줄이 알림 본문으로 오므로 **출력 파일이나 로그를 따로 읽지 않는다.**
한 줄에 판단에 필요한 값(묶음·dispatch·메시지 id·배달 id·결과·HEAD)이 들어 있다. 줄 끝의 `로그=` 는 **세 경우에만** 연다: 질문 본문에 «잘림: 전체 N자» 가 붙었을 때, `사건 알수없음` 일 때,
`사건 오류` 의 사유가 모자랄 때.
사건을 처리하고 나면 같은 명령으로 Monitor 를 다시 건다(`wait` 는 한 번 보고하면 끝난다). **줄 없이 끝났거나 30분 만료로 끝난 Monitor 는 `status` 를 확인하고 다시 건다.**

**같은 사건이 다시 나올 때(중복 처리 표)** — 출력이 끊기면 다음 `wait` 이 같은 사건을 다시 낸다. 사건 종류마다 «같은 사건» 의 기준이 다르다:

| 사건 줄 | 같은 사건의 기준 | 같은 사건이면 |
|---|---|---|
| `질문`·`완료`·`실패`(메시지가 있는 것. 메시지가 든 `알수없음` 도 같다) | 같은 메시지 id(`메시지=`) | 다시 처리하지 않는다. 이미 사람에게 올린 질문은 다시 올리지 않는다. 같은 `d=` 라도 메시지 id 가 다르면 새 사건이다 |
| `상태`·`무응답`(상태 줄인 `알수없음`·`실패` 도 같다) | 같은 `d=` + 같은 `이전=`→`현재=` 상태 | 다시 처리하지 않는다. 같은 워커의 메시지 `실패` 줄을 이미 처리했으면 상태 `실패` 줄은 기록만 한다 |
| `커밋` | 같은 `d=` + 같은 `sha=` | 다시 처리하지 않는다 |
| `미확인배달`·`시간초과`·`오류`·`연락끊김` | 중복으로 보지 않는다 | 매번 그 종류의 행동을 한다: 미확인배달은 처리했으면 `ack`(아니면 먼저 처리), 시간초과는 같은 명령을 다시 걸기, 오류는 `status` 를 확인하고 다시 걸기(반복되면 사람에게), 연락끊김은 재시작하지 말고 사람에게 |


| 사건 줄 | 할 일 |
|---|---|
| `사건 질문` | 사람에게 올릴 것이면 올리고, 답은 `orca orchestration reply --id <메시지 id>` 로 준다. 질문 줄이 둘이면 둘 다 처리한다. 처리한 뒤 줄의 `배달=` 을 `ack` 한다 |
| `사건 완료` | `release` 전에 결과를 회수한다(아래 worker_done). 회수를 마치면 줄의 `배달=` 을 `ack` 한다 |
| `사건 실패` | 워커가 실패로 끝났다. 회수해서 원인을 보고 같은 파동을 거둘지(`wave abort`) 사람에게 올린다 |
| `사건 시간초과` | 실패가 아니라 체크포인트다. 같은 명령으로 다시 건다 |
| `사건 무응답` | 워커가 응답하지 않는다. exited 같은 적극적 증거가 있을 때만 움직이고, 재시작은 사람에게 올린다 |
| `사건 커밋`·`사건 상태` | `worker_done` 이 이미 왔거나 아직 일하는 중이면 기록만 한다. **`worker_done` 없이** 상태가 끝남으로 바뀌었거나 커밋만 왔으면 완료로 단정하지 말고 `dbr collect --bundle B0 --from-worktree` 와 그 워크트리 `git log` 로 판단한다 |
| `사건 미확인배달` | 처리했으면 `ack`, 아니면 먼저 처리한다(종료코드 4) |
| `사건 연락끊김` | Orca 연락이 끊겼다. 워커가 죽은 것이 아니니 재시작하지 말고 사람에게 알린다 |
| `사건 알수없음` | 처음 보는 상태·메시지 유형이다. 줄의 `로그=` 원문을 열어 판단하고, 판단이 서지 않으면 사람에게 올린다 |
| `사건 오류` | `wait` 가 줄 없이 끝날 뻔했다(종료코드·사유가 줄에 있다). `status` 를 확인하고 같은 명령으로 다시 건다. 같은 오류가 반복되면 사람에게 알린다 |

질문을 사람에게 올리고 답을 기다리는 동안(사람 판단을 기다리는 `실패`·`알수없음` 줄도 같다): 올린 직후 그 줄의 `배달=` 을 `ack` 하고 **바로 같은 `wait` 를 다시 건다**(안 하면 다음 `wait` 이 같은 배달을 `미확인배달` 로 되풀이해 곧바로 끝난다). 답은 사람에게서 받았을 때 `orca orchestration reply --id <메시지 id>` 로 따로 한다. 답을 기다리는 일이 다른 사건 처리를 막지 않는다.

- **question** — 사람에게 올릴 것이면 올리고, 답은 `orca orchestration reply` 로 준다. 진행판 기록(`add-block`)은
  파동을 닫은 뒤에 한다.
- **worker_done** — `release` 전에 결과를 회수한다(회수 전에 정리해 결과를 잃은 사고가 있었다). 워커가 자기 트리의
  `<private>/dev-batch-results/result-B0-P1-W1.json` 에 쓴 파일을 `dbr collect --bundle B0 --from-worktree` 로 받는다
  (회차 폴더에 같은 이름으로 복사한다 — 파동마다 새 이름이라 옛 결과를 덮거나 다시 받지 않는다). 결과 파일이 없으면
  (이 판 전 워커 정의로 띄운 워커) 그 워커 세션 기록(`~/.claude/projects/<워크트리 경로>/<세션>.jsonl`)의 마지막 응답에서
  JSON 덩어리를 꺼내 회차 폴더에 저장하고 `--result-file` 로 받는다. `worker-read` 출력은 잘려 있을 수 있어 쓰지 않는다.
  collect 는 결과가 워커 정의 «결과 JSON» 계약(묶음·트랙·리비전·단계·파동 일치, p1 은 pass·wip, 필수 산출물이 files·reused
  안에, 질문 꼬리표·기본값·근거, 사이클 심각도 정수, 진행 경로 추천)에 맞을 때만 받고 해시를 적는다. 그다음
  `dbr check-p1 --bundle B0` 로 곧바로 본다.
- 판정 규칙. 사건 없이 끝난 대기는 실패가 아니라 체크포인트다(다시 건다). 회수를 마친 워커는 정리(`worker-release`, 또는
  Orca 가 스스로 닫는다)하고, 회차를 닫을 때 `orca orchestration worker-list --run <run_…>` 에 정리되지 않은 워커가 남지 않았는지
  본다(정산). 워커 토큰은 `scripts/usage_report.py` 로 잰다.
- **Orca 가 터미널에 넣는 «You have N orchestration message» 알림에는 도구를 쓰지 않는다.** `wait` 가 돌고 있으면
  사건(질문·완료·커밋)은 Monitor 의 사건 줄로 온다. `wait` 는 생존 신호(heartbeat)만 든 배달을 스스로 확인 처리한다.
  알림마다 `orca orchestration check` 를 치면 생존 신호를 확인하려고 깨어나는 것이 된다. 깨어날 때마다
  오케스트레이터가 큰 문맥 전체를 다시 읽으므로 회차 캐시 읽기 비용의 큰 부분이 여기에 든다. 알림에는 «wait 가 본다»
  한 줄로 답하고 끝낸다. `wait` 가 돌고 있지 않으면 알림을 받은 김에 `wait` 를 다시 건다.
- **Code Mode 에서 오래 걸리는 명령(테스트·게이트·build_runner·`ci.remote`)은 한 스크립트 안에서 끝까지 await 한다.** 결과만 기다리려고
  Poll 을 따로 부르는 응답을 내지 않는다(그런 응답이 쌓이면 비용이 눈에 띄게 든다). 결과는 그대로이고 기다리는 응답만 줄인다.
  워커를 기다리는 `wait --event-line` 은 이 규칙과 상관없이 위처럼 Monitor 로 건다.

#### 파동 닫기

```bash
dbr wave close                 # 결과를 다 받았고 · 묶음마다 check-p1 통과 · 보호 영역 지문 그대로일 때만 닫힌다
dbr wave close --bundles B4    # 먼저 끝난 묶음만 닫는다 — 남은 묶음은 같은 파동에서 계속 일한다(아래 «파동 일부만 닫기»)
```

닫히지 않으면 사유를 고친다. 계획 산출 밖을 고친 묶음은 그 변경을 P1 산출로 받지 않는다 — 워커에게 되돌리게
하거나 사람에게 올린다. 받은 뒤 결과 파일이 바뀌어도 닫지 않는다. 결과를 받지 않고 끝내려면 옛 워커가 끝났거나
release 된 것을 `orca orchestration worker-show` 로 본 뒤 `dbr wave abort --why "<사유>" --workers-stopped`. 거둔 파동의
디스패치와 결과로는 닫을 수도 승인을 연결할 수도 없고, 다시 하려면 새 파동을 연다.

**결정 기록과 압축.** 사용자가 답해서 일이 바뀐 결정은 그 자리에서 `decide "<정한 것 120자 이내>" "<사용자 원문 200자 이내>" [--bundle B0] [--supersedes D1]`
(env.sh)로 회차 폴더에 적는다(`tool.decisions` 가 있으면 그 도구가, 없으면 `dbr decide` 가 `decisions.jsonl` 한 곳에). 진행·검증 결과처럼 보이는 글은 경고가 나오고(기록은 받는다), 새 답이 앞 결정을 바꾸면 `--supersedes` 로 «대체됨» 을 표시한다.
`ref.app_rules`·CLAUDE.md·MEMORY.md 에는 적지 않는다. `tool.decisions` 에 압축 직후 SessionStart 훅이 있으면 그 훅이 이 오케스트레이터 세션에만 결정·재개 지점·묶음
상태를 다시 넣는다. 세션을 회차에 묶는 것은 `dbr init|add-bundle|approve|approve-p1|wave open|handover|rehandover|p2-adopt|p6-gaps|record-dispatch`
처럼 오케스트레이터만 부르는 강한 명령이다(collect·push·ready·preflight 같은 약한 명령은 분석·검증 세션도 부르므로 묶지 않는다 — `round.py` `_BIND_CMDS`).
훅이 없으면 압축 뒤 이 파일과 회차 폴더의 `decisions.jsonl` 을 직접 다시 연다. 파동을 닫는 출력 끝에 «결정은 decide 로 적었는지 확인한 뒤 지금 /compact 를 치면 좋습니다» 한 줄이 나온다 — 적지 않은
결정이 있으면 먼저 적고 나서 `/compact` 를 친다. 압축 문턱(`/autocompact`)과 Compact instructions 는 건드리지 않는다.

닫은 뒤 진행판에 옮긴다. 진행판은 한 리비전에 wip 를 하나만 받고(I-W), 배치 승인은 두 절반을 함께 하므로 이렇게 옮긴다.

| 결과의 p1 | 진행판에 적을 것 |
|---|---|
| logic·ui 둘 다 pass | `dlp set-phase <t> v1 P1 pass --side logic` 와 `--side ui` 둘 다 |
| 하나라도 wip | `dlp set-phase <t> v1 P1 wip --side logic` 하나만(ui 는 적지 않는다). 승인 단계로 넘기지 않는다 — `dbr approve-p1` 이 거부한다 |

결과의 `cycles` 는 `dlp add-cycle <t> v1 --phase P1 --high <n> --medium <n> --low <n> [--note …]` 로 옮긴다. 질문은 꼬리표대로
적는다. `POLICY` 와 진행을 막는 `EXTERNAL` 은 `dlp add-block <t> v1 --id <Q…> --user-literal "<질문>"`, 막지 않는 `EXTERNAL` 은
`dlp add-await <t> v1 --desc "<기다리는 것>" --party be|designer|user`, `RESOLVED` 는 적지 않는다(질문이 아니다).

#### 재계획 — 같은 묶음으로 파동을 다시 열 때

미완 결과를 이어 가거나 사람 답을 계획에 반영하려면 그 묶음으로 새 파동을 연다. `wave open` 의 preflight 는 진행판
route 가 그 묶음의 `feature-plan` 을 가리켜야 통과하므로, 열기 전에 route 를 계획 단계로 돌려놓는다.

```bash
dlp resolve-block <t> v1 --id <Q…> --resolution "<사람 답 원문>"   # 답을 받은 ⛔ 마다
dlp set-phase <t> v1 P1 wip --side logic                           # P1 이 pass 로 적혀 있을 때만(사람 답 반영)
dlp route                                                          # 그 브랜치가 ACTION feature-plan 인지 본다
dbr wave open --bundles <묶음>
```

### P1 승인

모든 묶음의 ⛔ 와 진행 경로 질문을 [결정 페이지](../_shared/decision-page.md) **한 장**에 모은다(묶음 이름을 질문
앞에 붙인다). 답을 받으면 묶음마다:

```bash
dlp resolve-block <트랙> v1 --id <Q…> --resolution "<사람 답 원문>"   # 답을 받은 ⛔ 마다 — 남기면 승인 뒤에도 route 가 STOP 이다
python3 "<스킬 폴더>/../develop-looping-process/scripts/ac_trace.py" spec --root <묶음 트리 절대경로> --spec <specs>/<f>.md   # 수용조건 ID 선언·형식·충돌(dlp 와 같은 판). 거부되면 approve-p1 을
                                                                  #   부르지 말고 새 P1 파동에서 고친다(approve-p1 은 되돌릴 수 없다)
dbr approve-p1 --bundle B0 --by <사람> --at <YYYY-MM-DD>        # 받아들인 파동의 pass 결과만 · 닫을 때 지문 그대로 · 소유 공동 계약 고정
dlp set-lane <트랙> v1 <full|short> --by <사람> --at <날짜> --recommended <추천안> --page <결정 페이지 URL>
DLP_AC_ROOT=<묶음 트리 절대경로> dlp approve <트랙> v1 --logic --ui --rois-digest "$(dbr digest --bundle B0 --file <rois.json 경로>)" \
  --ac-spec <specs>/<f>.md --by <사람> --at <날짜>      # --ac-spec: 수용조건 대조 표지 리비전은 필수(조건 ID 동결 — ../_shared/ac-trace.md)
```

승인하기 전에 둘을 맞춘다.

- **컴포넌트 목록.** 결과의 `components` 가 계획서의 컴포넌트 표와 같은지 본다. 승인하면 이 목록이 P2 영수증의 대조
  기준으로 고정된다(묶어 적거나 빠뜨린 컴포넌트는 격리 검토 없이 지나간다). 이름은 소문자·숫자로 시작하고
  소문자·숫자·`.`·`-`·`_` 로 61자 이하다.
- **컴포넌트 이름 대응표.** 결과의 컴포넌트가 «L1 ListModel» 같은 설명형 이름(옛 형식)이면 계획 파동을 다시 돌리지
  않는다. 오케스트레이터가 회차 폴더에 대응표 JSON(`{"L1 ListModel": "l1-list-model", …}`)을 Write 툴로 쓰고,
  결과를 받을 때는 `dbr collect … --component-ids <대응표>`, 앞 판이 이미 받아 둔 결과면 `dbr approve-p1 …
  --component-ids <대응표>` 로 준다. 대응표는 결과의 이름 전부를 정확히 한 번씩 덮어야 하고, 새 id 는 위 형식이어야
  한다. 승인에는 새 id 목록과 «새 id → 계획서 이름» 이 함께 남는다(`p1_approval.component_names`). 계획서는 승인
  산출물이라 고치지 않으니, P2 spec 의 컴포넌트 목록에 이 대응을 같이 적어 워커가 계획서의 이름과 영수증 id 를 잇게 한다.
- **기획서 대조 모음.** 묶음마다 회차 폴더에 `spec-diff-<묶음>.md` 를 Write 툴로 만들고, 승인한 계획서의 «기획서 대조» 절을
  옮긴다. 결정 페이지 답이 Figma 와 다르거나(«기획서와 다름») Figma 에 없는 동작을 고르게 하면(«기획서에 없음») 그 줄도 더하고
  사용자에게 한 줄로 알린다. 계획서는 승인 산출물이라 고치지 않는다. 그 뒤 P2·P6 파동을 닫을 때 워커 결과 notes 의 `기획서 대조:`
  줄과 P3~P5 에서 정한 줄을 같은 파일에 더한다. P7 에서 이 파일을 PR 본문 «## 기획서와 다른 점» 으로 옮긴다(`pr` 6단계 ·
  [`_shared/spec-diff-marks.md`](../_shared/spec-diff-marks.md)).
- **쓰기 경로 보정.** 결과의 `scope_corrections.owns_add`·`shared_touch` 를 보고, 받아들이면 `dbr set --bundle B0
  --add-owns <경로> … --add-shared <경로> …` 로 명세에 옮긴다(파동 밖). 다른 묶음 소유와 겹치면 validate 가 거부하니
  그때는 묶음 판정을 다시 한다. `owns_remove` 를 받는 명령은 없다 — 사람과 정해 회차 명세를 다시 세운다. 안 옮기면
  P2 닫기가 «P2 범위 밖을 고쳤다» 로 거부한다(테스트 폴더·배선 파일을 빠뜨리기 쉽다).

사람 답 때문에 계획을 고쳐야 하면 위 «재계획» 대로 그 묶음으로 새 파동을 열어 워커가 고치게 하고, 닫은 뒤 승인한다. `approve-p1` 은
파동을 닫을 때 적은 산출물 지문과 지금 내용이 같아야 하고, 그 묶음의 마지막 계획 시도가 받아들인 결과일 때만 연결한다
(손으로 고친 계획이나 거둔 파동이 남긴 반쯤 고친 계획은 승인하지 않는다).

계획 의존이 있는 묶음(예: 공동 계약을 읽는 묶음)은 이 승인이 끝나야 `dbr ready` 에 나온다. `dbr deliver --bundle <그 묶음>` 으로
고정된 계약을 사본으로 넣고 다음 P1 파동을 연다. 소유 묶음 트리의 계약이 승인 뒤에 바뀌었으면 deliver 가 거부한다.

### P1 → P2 넘김

승인된 계획 산출물은 워커 트리에 커밋되지 않은 채 남아 있다. 파동 밖에서 묶음마다 넘긴다.

```bash
# ⓪ 회차 트리의 진행판 변경을 먼저 커밋한다 — 미커밋인 채 dev 가 진행판을 건드렸으면 git 이 병합을 시작하지도 않는다
git -C "$RT" commit -m "docs(dlp): 회차 <id> 진행판" -- <state> <status>   # dbr paths 의 ledger 두 파일
# ① 회차 트리에 P2 판 dev 를 먼저 들인다 — 스킬을 레포 안에 들고 있으면 오케스트레이터가 부르는 round.py·dlp.py 가 그 트리의 것이다.
#    진행판 충돌이 나면 «8) 진행판 PR» 의 트랙 단위 병합 규칙을 따른다(파일을 통째로 한쪽 것으로 고르지 않는다)
git -C "$RT" fetch origin && git -C "$RT" merge --no-edit origin/dev
export DEV_BATCH_ROUND=…; source "<스킬 폴더>/scripts/env.sh"
# ② 묶음마다(--merge-ref 를 안 주면 회차 base)
dbr handover --bundle B0 [--receipts <impl>/<계획 폴더>/review/]
```

`handover` 는 이 순서로 간다. 병합할 dev 커밋을 sha 로 고정한다. 승인 다이제스트와 같은 산출물만 «계획 승인본» 으로
커밋한다. 고정한 dev 를 `--no-ff` 로 병합하고, 충돌이면 되돌린 뒤 거부한다. 병합이 승인본을 바꾸지 않았는지, 묶음 트리의
하네스 판이 회차 트리와 같은지 본 뒤 push 한다. 도중에 거부되면 사유를 고치고 같은 명령을 다시 부른다(멈춘 자리부터
잇는다 — 고정한 dev 커밋도 그대로 쓴다). 영수증 자리는 필수 산출물의 `…/plan.md` 옆 `review/` 가 기본이다(3판부터.
앞 판에서 넘긴 묶음은 명세에 적힌 `codex/` 를 그대로 쓴다. 이어 가는 묶음은 `review-<묶음 id 소문자>/` 다). 넘김은 그 묶음이 든 파동만 막는다. 일부 닫기로 먼저 닫은
묶음은 다른 묶음이 일하는 동안에도 넘길 수 있다. 다만 dev 에 하네스 새 판이 들어 있으면 ⑤ 에서 거부되고, 회차
트리에 dev 를 들이는 일(①)은 파동이 다 닫힌 뒤에만 한다.

구현 의존(`impl_depends`)이 있는 묶음은 의존 묶음이 dev 에 머지된 뒤에 넘긴다. 넘김이 병합할 dev 를 처음 부를 때
고정하기 때문이다. 구현 도중에 다른 묶음의 코드가 필요해지면 아래 «P2 도중 dev 다시 받기(재넘김)» 로 받는다. 의존 묶음을 머지하면 `dbr set --bundle <의존 묶음> --merged-pr <N> --merged-commit <머지 커밋>` 을
적는다(원격에서 머지했으면 `git fetch origin` 부터). 그 커밋은 의존 묶음이 마지막으로 올린 HEAD 를 담고 회차 base 의 원격 브랜치(dev)에 들어 있어야 받는다(공통 조상
같은 아무 커밋이나 적는 실수를 막는다). P2 preflight 가 그 머지 커밋이 이 묶음 HEAD 에 들어 있는지 본다.

### P2) 구현 파동

```bash
dbr preflight --bundle B0 --stage P2             # 넘김 · HEAD == 커서 · 깨끗함 · 원격 == HEAD · 구현 의존 · 진행판
dbr wave open --stage P2 --bundles B0[,B5,…]
# spec 은 P1 본보기에서 단계·쓸 수 있는 경로를 바꾼다(아래). 띄우기·기다리기는 P1 과 같다(--title "B0 P2 구현")
# 모델만 다르다. P2 는 --model claude-sonnet-5-5 --effort high («워커 모델·effort»)
dbr collect --bundle B0 --from-worktree          # worker_done 마다
dbr wave close [--bundles B0]                    # 먼저 끝난 묶음만 닫을 수 있다(아래 «파동 일부만 닫기»)
```

P2 preflight 는 진행판에서 그 리비전이 승인(yes)됐고 route 가 그 브랜치에서 `feature-implement` 를 가리키는지도 본다.
spec 의 머리 일곱 줄은 P1 과 같고 `단계 : P2(구현 — 배치 모드)` 다. 본문에는 P1 의 «도구»·«경로» 줄과 함께 이것을 준다.

```text
쓸 수 있는 경로   : <owns …> · <shared …> · <영수증 자리 — dbr show 의 p2.receipts>
컴포넌트 목록     : <dbr show 의 p1_approval.components — 이 목록 전부에 영수증이 있어야 complete. 대응표로 승인했으면 «새 id ← 계획서 이름» 을 같이>
이번 파동 범위    : <컴포넌트 id 들(기본 8개 안팎) — 이 범위를 끝내면 wip 로 낸다. 남은 것이 없으면 «전부»>
파동 시작점       : <dbr show 의 p2.cursor — 결과의 commits 는 이 커밋 뒤 전부>
승인 산출물       : <스펙 · 계획서 · ROI 계약 — 이 브랜치의 «계획 승인본» 커밋에 있다. 고치지 않는다>
입력              : <결정 기록 · Figma 노드 · 공동 계약>
```

**파동 하나에 컴포넌트를 다 주지 않는다.** 워커 세션은 1M 문맥 한도 가까이 커진 뒤에야 압축되고, 턴마다 그
문맥 전체를 다시 읽는다. 컴포넌트를 다 받은 P2 워커는 문맥이 한도의 절반을 넘게 커지고 회차 비용의 큰 몫을 쓴다. 그래서
«이번 파동 범위» 에 8개 안팎만 주고, 워커가 그 범위를 끝내면 wip 로 닫은 뒤 새 워커로 다음 범위를 연다(«P2 닫은 뒤» 의
wip 줄 · 커서에서 이어진다). 크기는 측정으로 고친다(이 스킬의 `scripts/usage_report.py` 가 내는 문맥 중앙값·응답 수). 같은 기능의 구현과
테스트는 한 범위에 둔다 — 서로 기대는 컴포넌트를 범위 경계로 자르지 않는다. 남은 컴포넌트를 한 범위에 다 줄 때는 «전부» 라고
적고, 워커는 그때 complete 로 낸다.

파동은 회차에 하나만 열리고 단계(`--stage`)도 하나다(`dbr wave open` 이 거부한다). 같은 단계의 묶음은 한 파동에 함께
넣는다(`--bundles B0,B1`). 단계가 다른 묶음(예: 한 묶음은 P2 다음 범위, 다른 묶음은 P6 수정)은 앞 파동이 닫힌 뒤 따로
연다. 범위를 작게 주면 파동이 자주 닫혀 그 차례가 빨리 온다. 먼저 끝난 묶음은 «파동 일부만 닫기» 로 닫는다.

`wave close` 가 P2 에서 보는 것: 결과 계약(상태·head·커밋 목록·컴포넌트·테스트·RED 증거, complete 는 RED 증거와 테스트가
있어야 하고 blocked 는 질문이 있어야 한다), HEAD 가 결과의 head 이고 시작점의 자손이며 그 사이에 병합 커밋이 없는지,
작업 트리가 깨끗한지, 커밋마다 건드린 경로가 쓸 수 있는 경로 안인지(고쳤다가 되돌린 커밋도 본다), 승인 산출물·진행판을
건드리지 않았는지, 심볼릭 링크가 없는지, shared JSON 등록부(폴더로 적었으면 그 아래 JSON 전부)의 기존 키·값과 빈
객체·배열이 그대로인지(식별 키가 있는 객체 배열은 짝지어 값과 순서를 본다. 묶음이 등록부 원점 뒤에 스스로 넣은 값은 고칠 수
있다 — 위 «shared» 문단), 영수증(complete 면 컴포넌트 목록과 정확히
일치, 검토 커밋과 반영 커밋이 그 컴포넌트의 커밋이고 반영이 검토 뒤이고 검토 뒤 커밋은 반영 커밋뿐인지, 검토자에게 보인
파일이 그 컴포넌트 파일인지, 검토 원문의 자리(`<id>.review.txt`, 앞 회차의 옛 영수증은 `<id>.codex.txt`)·해시, 첫 줄의
컴포넌트 id·검토 커밋 표시, 원문의 마지막 변경이 검토 뒤인지, 컴포넌트끼리 같은 원문이 없는지, complete 면 영수증 자리
밖을 건드린 커밋이 모두 어느 컴포넌트에 속하는지), 파동 동안 원격 브랜치가 그대로인지, 보호 영역 지문. 범위는 파동을 연
자리(커서)부터 본다 — 워커가 `record-dispatch` 전에 커밋해도 빠지지 않는다. 영수증과 커버리지는 넘김 뒤 P2 구간 전체를
본다. 이때 재넘김으로 들어온 dev 쪽 커밋과 그 병합 커밋, 닫은 P6 차례의 커밋은 뺀다. 닫히면 다음 구현 파동의 시작점
(커서)을 검사한 HEAD 로 옮긴다.

#### P2 닫은 뒤(파동 밖)

| 결과 status | 할 일 |
|---|---|
| complete | `dbr push --bundle B0` → 게이트: `ci.batch` 가 있으면 그 도구로(Bash 툴 백그라운드), 없으면 `dbr gate-run --bundle B0`(gate-check → 그 묶음 트리에서 `ci.remote` 나 `gates` 직렬 → 같은 확인 다시) → 초록이면 아래 진행판 기록 |
| wip | `dbr push --bundle B0`(커밋이 있으면 — 다음 파동은 원격 == HEAD 에서 연다) → `dlp set-phase <t> v1 P2 wip --side logic`(아직이면) → 같은 묶음으로 다음 P2 파동. 커서에서 이어진다 |
| blocked | `dbr push`(커밋이 있으면) → 질문을 결정 페이지로 모으고 `dlp add-block`. 답을 받으면 `resolve-block` 뒤 다음 P2 파동 |

**complete 를 전체 게이트에 올리기 전에 빠른 범위를 먼저 돌린다.** `dbr gate-run --bundle B0 --fast`(`ci.remote` 가 있으면
그 도구의 `--fast`, 없으면 `gates` 가운데 시험 명령을 뺀 포맷·analyze)다. 포맷·analyze(경계 규칙 포함)만 보는 되먹임이라 몇 분이면 끝난다.
이 단계를 건너뛰면 analyze 지적 같은 작은 문제로 전체 게이트가 빨개져 긴 시간을 잃는다. `--fast` 가 빨가면 전체 게이트를 걸지 않고, 게이트가 빨갈 때와 같이(아래 게이트 문단)
같은 묶음으로 같은 단계의 다음 파동을 열어 워커에게 고치게 한다. P6 이면 «P6 닫은 뒤» 의 `p6-gaps --reopen` 을 먼저 부른다.
다른 묶음의 파동이 열려 있으면 그 파동이 닫히기를 기다린다. 묶음 트리에 손으로 커밋하지 않는다 — 게이트는 받아들인 결과의
head 에만 걸리므로, 파동 밖 커밋을 얹으면 게이트 앞의 gate-check 가 거부한다(받아들인 결과의 head 와 HEAD 가 달라진다). P6 complete 도 게이트 전에 같은
`--fast` 를 돌린다. 비밀 검사(gitleaks 등)가 게이트에 있고 `--fast` 에 없으면, 새 종류의 파일(ROI 계약처럼 긴 키가 든 JSON)을 더한 묶음이면 그 오탐도
미리 의심한다.

`push` 는 받아들인 결과면 상태와 상관없이 올린다(미완 커밋을 안 올리면 다음 파동·이어받기·push 가 서로를 가리키며 막힌다).
게이트는 complete 만 걸린다. complete 결과에 막지 않는 `EXTERNAL`(`"blocking": false`)이 있으면 `dlp add-await` 로 적는다.

```bash
dlp add-evidence <t> v1 note --phase P2 --result "RED: <결과의 red 요약>" --command "<red 명령>" --red-proven
dlp add-evidence <t> v1 gate --phase P2 --result GREEN --head-commit <HEAD> --command "<게이트 명령 (잡 번호, scope full)>" --carry-p3
dlp set-head <t> v1 <HEAD>
# 수용조건 대조 표지 리비전(dlp add-track 이 붙인다)만 — 정본 ../_shared/ac-trace.md
DLP_AC_ROOT=<묶음 트리 절대경로> dlp add-evidence <t> v1 ac_check --spec <specs>/<f>.md --head-commit <HEAD>
dlp add-evidence <t> v1 review --phase P2 --scope ac-trace --verdict SOUND --verifier-count 1 --head-commit <HEAD> \
  --note "워커 검토 원문 <영수증 자리>ac-trace.review.txt"
dlp set-phase <t> v1 P2 pass --side logic
dlp set-phase <t> v1 P2 pass --side ui           # 화면 없는 묶음도 — P1 과 같이 두 절반을 함께 닫는다
```

대조 리뷰는 워커가 받은 원문(결과 notes 의 `ac-trace:` 줄과 영수증 자리의 `ac-trace.review.txt`)을 읽어 그 verdict 대로 적는다.
UNSOUND 이거나 원문이 없으면 complete 를 받지 않고 같은 묶음으로 다음 P2 파동을 열어 테스트를 고치게 한다. 원문 없이
SOUND 를 적지 않는다(지어낸 검토로 진행판을 채우지 않는다).

테스트 약화를 막으려고 `ac_check` 는 태그 단 시험과 그 `<test_root>/` 도우미의 지문도 적고, 대조 리뷰는 그 지문에
묶인다. 워커가 검토를 받은 커밋 뒤에 태그 단 시험을 고쳤으면(P6·마무리 정리 포함) `ac_check` 가 «대조 리뷰를 다시 받아야» 를
출력하고 route 가 P2 를 끝내지 않는다. 그 묶음은 다음 파동에서 `ac_trace.py delta` 가 고른 바뀐 시험만 대조 리뷰를 다시 받게 한다
(정본 `_shared/ac-trace.md` «시험 지문»·«다시 받는 검토»). 워커가 승인 스펙 문장을 다시 해석해 기대값을 바꿨다는 notes·커밋이
보이면 받지 않고 그 해석을 결정 페이지의 질문으로 올린다(정본 «승인 문장을 다시 해석하지 않는다»).

게이트(`ci.batch` 도구든 `dbr gate-run` 이든)는 회차 트리의 `round.py gate-check` 가 «받아들인 complete 결과의 head == 로컬 HEAD == `dbr push`
가 올린 HEAD == 원격» 을 확인할 때만 걸고, 끝난 뒤 같은 확인과 검사한 sha 를 다시 본다. 어긋나면 진행판
기록을 안내하지 않는다. gate-check 는 둘째 줄에 그 HEAD 를 낸 단계(P2·P6)를 내고, 게이트는 그 단계에 맞는 기록
순서를 안내한다. 게이트가 빨가면 같은 묶음으로 같은 단계의 다음 파동을 열어 워커에게 고치게 한다. P6 은 complete 로
닫을 때 그 차례도 닫히므로, 먼저 `dbr p6-gaps --bundle B0 --reopen --why "<게이트 빨강 — 잡 번호>"` 으로 차례를 다시 연다
(«P6 닫은 뒤»).

#### 거둔 구현 파동이 커밋을 남겼을 때

P2·P6 워커는 커밋을 하므로 파동을 거두면(`wave abort --workers-stopped`) 커밋이 남을 수 있다. 그 상태로는 다음 구현
파동이 열리지 않는다(HEAD ≠ 커서). 남은 커밋을 쓸지 사람과 정한 뒤, 쓰면 `dbr p2-adopt --bundle B0 --why "<사유>"` 가
닫기와 같은 구간 검사를 하고 push 한 뒤 커서를 옮긴다. 버리면 사람이 그 브랜치를 커서로 되돌린다(이 스크립트는 되돌리지
않는다). 미커밋 작업이 남았으면 먼저 «워커를 잃었을 때» 의 보관 절차를 밟는다.

받은 커밋은 게이트로 바로 가지 않는다. 게이트는 받아들인 complete 결과가 있어야 걸린다. 결과만 내는 같은 단계의 파동을
하나 더 연다. 워커가 새 커밋 없이 그 HEAD 의 결과 JSON(commits 는 빈 목록, 컴포넌트·영수증 또는 GAP 마다의 수정·RED·
테스트는 앞 커밋의 것)을 내고, 닫은 뒤 push·게이트로 간다.

#### 승인 산출물을 바꿔야 할 때

P2 워커가 승인된 스펙·State·Cubit 공개 API 를 바꿔야 한다며 blocked 로 내면, 이 판에는 승인을 거두는 명령이 없다(P2 닫기는
승인 산출물 변경을 거부하고, 승인된 묶음은 P1 파동을 다시 열 수 없다). 사람 답이 «바꾼다» 면 부모 트랙을 잇는 새 트랙
(`dlp add-track … --parent <트랙>`)으로 새 묶음을 세워 P1 부터 간다. 그 묶음이 아직 머지 전이면 아래 «머지 전 묶음의 다음 판» 으로
같은 브랜치에서 잇는다. 머지했으면 회차 기준 커밋에서 새 묶음을 자른다.

#### 머지 전 묶음의 다음 판(이어 가는 묶음)

시안이 바뀌어 승인된 계획을 다시 세워야 하는데 그 묶음의 구현이 아직 dev 에 없으면, 새 묶음을 회차 기준 커밋에서 자를 수
없다. 앞 판의 코드가 그 브랜치에만 있기 때문이다. 그래서 머지 전 묶음의 다음 판을 먼저 만드는 길을 둔다. `add-bundle --continues` 는 같은 브랜치·워크트리의 지금 HEAD 를 기준 커밋으로
새 트랙의 묶음을 세운다. 이 절에서 «넘겨진 묶음» 은 다음 판으로 자리를 내준 앞 묶음(명세의 `superseded`)이고, «넘김» 은
P1→P2 넘김(handover)이다.

```bash
# ① 앞 묶음을 닫힌 자리에 둔다 — 파동 밖, HEAD == 커서 == 올린 HEAD == 원격, 깨끗한 트리
dbr p2-adopt --bundle B1 --why "<파동 밖 커밋의 사유>"          # 커서 밖 커밋이 있을 때만
#    회차 트리에 dev 를 먼저 들인 뒤(«P1 → P2 넘김» ⓪①), 묶음 트리의 하네스 판이 회차 트리와 다를 때만 재넘김한다
dbr rehandover --bundle B1
# ② 이어 가는 묶음 — owns·shared·의존·머지 순서는 주지 않으면 앞 묶음 것을 물려받는다
dbr add-bundle --id B1b --continues B1 --feature <f> --title "<제목>" --track <새 트랙> --rev v1 --track-mode new \
  --branch <같은 브랜치> --worktree <같은 워크트리> --write <계획 산출 경로> … --required <필수 산출물> …
# ③ ② 가 성공한 뒤에만 진행판 — 앞 트랙을 쉬게 하고 부모를 잇는 새 트랙을 같은 브랜치에 세운다(active 트랙은 브랜치에 하나)
dlp set-track-status <앞 트랙> parked
dlp add-track <새 트랙> --feature <f> --title "<제목>" --branch <같은 브랜치> --parent <앞 트랙>
dlp set-track-status <새 트랙> active
dlp set-phase <새 트랙> v1 P1 wip --side logic
```

진행판을 ② 보다 먼저 쓰지 않는다. ② 가 거부되면(하네스 판·경로 겹침·인자 실수) 진행판에는 지울 수 없는 새 트랙과 parked
앞 트랙만 남는다. 이어 가기를 되돌리는 명령도 없으니 ② 의 인자를 부르기 전에 확인한다.

`--continues` 가 보는 것은 앞 묶음이 머지·넘김 전인지, 그 묶음이 든 파동이 닫혔는지, 넘김(P2 시작) 뒤인지, 재넘김이 끝났는지,
브랜치·워크트리가 같은지, HEAD 가 커서·올린 HEAD·원격과 같은지, 트리가 깨끗한지, 하네스 판이 회차 트리와 같은지다. 커서 밖 커밋을
기준 커밋에 넣으면 아무도 검사하지 않은 구현이 다음 판의 출발점이 되므로 받지 않는다. 세우면 앞 묶음에 넘김 기록
(`superseded` — 이어 간 묶음·시각·넘긴 HEAD)을 적고, 다른 묶음의 계획·구현 의존과 앞 묶음이 소유한 공동 계약을 새 묶음으로 옮긴다.
넘겨진 묶음은 머지되지 않으므로 그 묶음을 기다리는 의존은 영영 풀리지 않는다. 그래서 명세 검사(validate)가 남은 의존과 계약 소유,
이어 간 묶음의 기준 커밋이 넘긴 HEAD 와 다른 쌍을 거부한다. 공동 계약은 새 묶음의 approve-p1 때 다시 고정한다. 계약이 바뀌면 그
계약을 읽는 묶음의 계획이 아직 맞는지 사람이 본다.

옮긴 계획 의존 때문에 의존 묶음은 새 묶음의 계획이 진행판에서 승인될 때까지 P2·P6 파동도 열리지 않는다(preflight 의 진행판
검사가 단계와 상관없이 계획 의존의 승인을 본다). 그리고 parked 로 둔 앞 트랙의 열린 ⛔·외부 대기·미룬 항목·open_gaps 는 진행판의
완료 판정에서 빠진다. 아직 유효한 것은 ③ 뒤에 새 트랙으로 옮겨 적는다(`dlp add-block`·`add-await`·`add-deferred`).

그다음은 보통 묶음과 같다. P1 파동은 그 HEAD 에서 연다. 계획 워커는 앞 판의 구현과 승인 산출물이 있는 트리에서 바뀌는 부분을
계획하고, 앞 판 스펙·계획서·ROI 계약을 p1.write 안에서 새 판으로 고친다. spec 의 «입력» 에 앞 묶음 id 와 바뀐 시안·결정 기록을
적는다. 넘김의 영수증 기본 자리는 `…/review-<묶음 id 소문자>/` 이고, 앞 판들의 영수증 자리와 겹치는 폴더는 거부한다.
P2 의 범위·영수증·커버리지 검사는 새 묶음의 넘김 뒤 구간만 센다. 그래서 앞 판 커밋은 다시 검토하지 않는다. 앞 판에서 검증하지
않은 코드는 이 판의 P3~P5 가 브랜치 전체를 보고 확인한다. shared 등록부(i18n 등)는 새 묶음의 넘김 시점이 기준선이라, 앞 판이 더한
키도 «기존 값» 이다. 시안이 바뀌어 문구를 바꿔야 하면 그 키를 고치지 말고 새 키를 더한다.

이 판이 아직 막지 못하는 것이 있다. 앞 판 영수증 폴더가 새 묶음의 p1.write 안에 있으면 계획 단계에서
고쳐도 check-p1 이 잡지 못한다(워커 정의 P1 규칙 7번이 금지한다). 필수 산출물이 앞 판에서 이미 있어서, 아무것도 고치지 않은 계획도
검사를 통과한다(사람 승인이 막는다). 앞 트랙의 열린 항목을 옮겼는지도 도구가 보지 않는다.

### 파동 일부만 닫기와 파동 중 진행판 쓰기

한 파동에 든 묶음이 같은 때에 끝나지는 않는다. 한 묶음이 먼저 끝났는데도 다른 묶음이 끝날
때까지 그 묶음의 게이트와 검증을 시작할 수 없으면 시간을 잃는다. 그래서 먼저 끝난 묶음만 닫는 길을 연다.

```bash
dbr collect --bundle B4 --from-worktree
dbr wave close --bundles B4          # B4 만 닫는다. 파동은 B23 으로 계속 열려 있다
dbr push --bundle B4                 # 그다음은 «P2 닫은 뒤» 와 같다(게이트·진행판 기록·P3~P5)
```

`wave close --bundles` 는 닫는 묶음에 전체 닫기와 똑같은 검사(결과 계약·커밋 구간·영수증·등록부·원격 그대로)를 한다. 보호
영역 지문은 언제나 전체를 대조한다. 통과하면 그 묶음의 디스패치에 «받아들임» 을 적고 커서를 옮긴 뒤, 남은 묶음 기준으로
지문을 다시 뜬다. 닫은 묶음의 브랜치 ref 와 진행판 기록은 그때부터 보호 영역이 아니다. 남은 묶음을 나중에 닫거나
거둬도(`wave abort`) 먼저 닫은 묶음의 결과는 받아들인 것으로 남는다. 남은 묶음을 하나씩 골라 거두는 길은 없다. 먼저 끝난
묶음을 닫은 뒤 나머지를 한꺼번에 거둔다. 파동은 한 번에 하나라서, 먼저 닫은 묶음의 다음 파동(게이트 빨강의 수정이나 P6)은
남은 묶음까지 닫혀 파동이 끝난 뒤에 연다.

파동 중에도 진행판을 쓸 수 있다. env.sh 의 `dlp` 는 쓰기 명령을 전부 `round.py ledger-write` 로 보내고, 그 명령이 아래처럼
가른다.

| 쓰기 | 파동이 열려 있을 때 |
|---|---|
| 열린 파동에 든 묶음의 트랙(`set-phase <t>` 등)·브랜치(`set-sim <b>` 등) | 거부한다 |
| 먼저 닫은 묶음과 파동 밖 묶음의 트랙·브랜치, `render`, `add-track`(열린 묶음의 브랜치가 아니면) | 받고 쓰기 전후 해시를 기록한다 |
| 트랙·브랜치를 명령 바로 뒤에 적지 않은 쓰기, `audit`, 분류하지 않은 dlp 명령 | 거부한다 |

이렇게 열어도 동결의 목적이 지켜지는 이유는 셋이다. 동결은 «워커가 진행판을 밟았나» 를 전후 비교로 가르려고 둔 것이다.

- 열린 묶음의 트랙·브랜치 기록은 파동을 열 때 따로 해시를 떠 둔다(지문의 «진행판 기록»). 쓰기마다 그 해시가 그대로인지
  보고, 바뀌었으면 쓰기 전 파일로 되돌리고 거부한다. 그래서 열린 묶음의 기록은 파동 동안 처음과 같다.
- 받은 쓰기는 지문 옆 기록(guard.json 의 journal)에 쓰기 전후의 진행판 해시를 남긴다. 파동을 닫을 때 «지문 → 기록 1 →
  기록 2 → … → 지금» 이 끊김 없이 이어져야 한다. env.sh 를 거치지 않고 진행판이 바뀌면 사슬이 끊겨 닫기가 거부되고, 그
  뒤의 쓰기도 거부된다. 진행판의 다른 변경은 모두 env.sh 를 거친 쓰기로 설명된다.
- 어느 트랙·브랜치를 건드리는지 정할 수 없는 쓰기는 받지 않는다. dlp.py 의 하위 명령은 모두 분류돼 있어야 하고,
  자기검증이 dlp.py 원문과 대조한다. 새 dlp 명령은 분류하기 전까지 파동 중에 거부된다.

회차 트리의 HEAD 와 메인 레포는 여전히 동결한다. 파동이 열려 있는 동안에는 회차 트리에 진행판을 커밋하거나 dev 를 들이지
않는다. 그 일은 파동이 다 닫힌 뒤에 한다. 이 판이 아직 막지 못하는 것은 위 «검사가 못 보는 것» 에 적었다.

### P2 도중 dev 다시 받기(재넘김)

넘김(handover)은 P1→P2 때 한 번 dev 를 들인다. 그런데 구현 도중에 다른 묶음의 코드가 필요해지기도 한다. 예를 들어
화면 묶음이 연결 컴포넌트를 만들려면 로직 묶음이 dev 에 머지된 뒤 그 코드를 받아야 한다. 워커가 병합하면 닫기가 «병합
커밋이 있다» 로 거부하므로, 오케스트레이터가 파동 밖에서 재넘김으로 받는다.

```bash
git -C "$RT" fetch origin
dbr set --bundle B4 --merged-pr <N> --merged-commit <머지 커밋>       # 의존 묶음의 머지를 먼저 적는다
dbr rehandover --bundle B23 --depends B4        # B23 이 든 파동이 닫혀 있을 때(--merge-ref 를 안 주면 회차 base)
```

재넘김의 조건은 넘김과 같은 축이다. 그 묶음이 든 파동이 닫혀 있고, HEAD 가 커서이고, 작업 트리가 깨끗하고, 원격이 HEAD 와
같아야 한다. 들일 커밋은 회차 base(origin/dev)에 들어 있어야 한다. 병합으로 들어온 쪽 커밋은 검사에서 빠지므로, 머지되지
않은 다른 묶음의 브랜치를 직접 들이는 일은 막는다. 구현 의존 묶음(`--depends` 로 더한 것 포함)의 머지 커밋은 들일 dev 에
들어 있어야 한다. 재넘김은 들일 dev 를
sha 로 고정하고 `--no-ff` 로 병합한다. 충돌이 나면 병합을 되돌리고 충돌 경로를 알려 주며 거부한다. 충돌은 자동으로 풀지
않고 사람과 정한다. 병합한 뒤에는 병합이 승인본을 바꾸지 않았는지, shared JSON 등록부가 여전히 JSON 인지, 묶음 트리의
하네스 판이 회차 트리와 같은지 본다. 모두 통과하면 push 하고, 병합 커밋을 커서로 삼고, 기록(앞 커서·들인 dev·병합 커밋·
시각)을 명세에 남긴다. `--depends` 로 준 묶음은 그때 구현 의존에 더한다.

뒤 검사는 이 기록으로 «이 묶음이 넘김 뒤에 쓴 커밋» 을 센다. 넘김 시작부터 재넘김 직전 커서까지, 그리고 병합 커밋부터
HEAD 까지가 그 범위다. 병합으로 들어온 dev 쪽 커밋과 병합 커밋 자신은 범위(check-scope)·영수증·complete 커버리지 검사에서
빠진다. 그 커밋을 컴포넌트 커밋으로 적으면 «P2 구간 밖» 으로 거부된다.

병합 뒤 검사가 거부하면 병합 커밋과 들일 dev 고정은 그대로 남는다. 원인을 고친 뒤 같은 명령을 다시 부르면 그 병합
커밋에서 잇는다. 예를 들어 들인 dev 에 하네스 새 판이 들어 있었으면, 파동이 다 닫혔을 때 회차 트리에 같은 dev 를 들인
뒤 다시 부른다. 거두려면 사람이 브랜치를 재넘김 전 커서로 되돌린 뒤 `dbr rehandover --bundle B23 --abandon` 을 부른다
(이 스크립트는 브랜치를 되돌리지 않는다). 재넘김이 끝나지 않은 동안에는 구현 파동이 열리지 않고 p2-adopt 도 받지 않는다.

재넘김 직후에는 게이트를 걸지 않는다. 게이트는 받아들인 complete 결과의 HEAD 에만 걸리므로, 그 자리에서 구현 파동을 하나
더 연다. 남은 컴포넌트를 이어 만들거나, 할 일이 없으면 결과만 내는 파동으로 닫은 뒤 push·게이트로 간다.

### P3~P5) 검증 — 묶음마다 단계 스킬로

배치 절차를 따로 두지 않는다. 오케스트레이터가 묶음마다 `visual-verify`·`feature-runtime-qa`·`feature-scenario-audit` 를
develop-looping-process 와 같은 규칙으로 돌린다. 배치에서 더 지킬 것은 일곱이다.

이 판의 `add-track` 으로 세운 트랙은 검증 정책 리비전이고 1라운드 종료 표지가 붙는다. P3·P4·P5 의
라운드마다 격리 검증자 2명, 가장 최근 라운드 HIGH 0 이면 1라운드에서도 마침(표지가 없는 검증 정책 리비전은 2라운드 이상), 3라운드 HIGH 의 원인 분석, 4라운드 HIGH 의 사용자 보고, 마무리 정리는 [정본](../../agents/isolated-adversarial-verifier.md)
«라운드·종료·마무리 정리» 절을 따르고, 진행판에 적는 방법은 develop-looping-process «검증 정책 리비전» 에 있다. 아래 일곱
가운데 «P3 는 1라운드가 HIGH 0 이면 닫힌다» 처럼 라운드 수를 말하는 문장은 표지가 없는 옛 리비전에만 해당한다.

- **head 를 동결한다.** `dbr gate-check --bundle B0` 가 낸 HEAD 에서 full 게이트가 초록이어야 들어가고, P3~P5 를 마칠 때까지
  그 묶음으로 구현 파동을 열지 않는다. 마친 뒤 같은 명령으로 HEAD 가 그대로인지 다시 본다. 파동 밖 수정(임시 워크트리의
  서브에이전트의 수정 포함)도 그 head 의 P3~P5 가 끝날 때까지 붙이지 않는다. 고칠 것은 모아 두었다가 한 번에 붙인다. P4 가
  도는 중에 수정을 붙이면 도는 중인 라운드들이 곧 낡을 head 를 검증하게 된다.
- **P5 1라운드를 먼저 돈다.** 코드 정독이라 기기를 안 쓰고 빨리 끝난다. 확정 GAP 이 나오면 진행판에 P5 리뷰
  증거·사이클(`--root-theme`)·`set-counts` 만 적는다. 확정 HIGH GAP(open_gaps)이 0 보다 크고 그 head 에서 P3·P4 를 아직 마치지
  않았으면 route 가 곧바로 `feature-gap-fix` 를 가리킨다(dlp). NEEDS_SIM 만 있으면 기기로 확정할 일이라 P3·P4 가 먼저다. P6 로 고친 head 에서 다시 P5 부터 돈다. 새 GAP 이 없으면 그 head
  에서 P3·P4 를 돌고, P4 바로 뒤에 P5 기기 레인을 돈다. 그다음 P3·P4 와 기기 레인의 검증자를 모두 거둔 뒤 P5 2라운드 정독
  검증자를 띄운다(검증자는 동시에 셋까지다. 교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 둔다: 한 명 이상은 `model: "opus"`).
  P5 기기 레인은 위험이 큰 엣지를 기기에서 직접 조작하는 자리라 «기기 없음» 인 1라운드에 들지 않는다. 그 묶음의 P4 를
  마친 빌드·기기로 이어서 돌고, 1라운드가 더한 행도 함께 돈다. 결과는 P5 2라운드 집계에 합치고, 1라운드로 P5 검증을 마쳤으면
  `set-counts` 만 고친다(`feature-scenario-audit` «기기 레인» 7). `set-phase P5 pass` 는 P3·P4
  통과를 적은 뒤에 적는다 — 단조성 검사(I-M)가 순서를 본다. P5 가 라운드마다 새 GAP 을 내면
  그때마다 같이 돌던 P3·P4 가 낡는다. 옛 리비전의 P3 는 1라운드가 HIGH 0 이면 닫힌다(dlp). 검증 정책 리비전의 P3 는 1라운드 종료 표지가 있으면 1라운드, 없으면 2라운드 이상이어야 마친다.
- **판정이 없는 일은 가벼운 설정으로 띄운다.** P3 상태별 캡처, analyze·린트 지적 수정, 자료 모으기처럼
  격리 판정이 아닌 일반 에이전트는 Agent 툴에 `model: "sonnet"` 과 `effort: "medium"` 을 준다. 안 주면 부모(오케스트레이터)의
  Opus high 를 물려받아 캡처만 하는 에이전트가 필요 이상으로 오래 돈다. 검증자는 정의 값으로 돌되 교차 검증 짝의 Opus 쪽은 호출 인자로 모델을 바꾼다 — `isolated-adversarial-verifier` 는
  Sonnet xhigh(이 회차에서 호출 인자로 값을 주는 자리는 P2 수용조건 대조 · P3 · P5 · P6 · P7 과 P1 계획 검증 · P4 판정 짝의 Opus 쪽, 그리고 Opus high 로 띄우는 P2 컴포넌트 검토 · 3라운드 원인 분석이다. P2 수용조건 대조 1명은 `model: "opus"`, `effort: "high"` 이고, P3 시각 판정은 정족수 가운데 한 명을 Sonnet xhigh, 한 명을 Opus high 로 띄운다(호출 값은 `visual-verify` 3절 (a)). P5 정독 감사·P6 재검증도 같은 식으로 섞는다(호출 값은 `feature-scenario-audit` 2단계). P7 PR 항목 검증자는 Sonnet high 다(호출 값은 `pr` 5단계)), `runtime-qa-verifier` 는 Sonnet high 이고 판정 짝에서 한 명은 `model: "opus"` 로 띄운다. 교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 둔다(3명 이상인 옛 리비전도 같다). 오케스트레이터는 Opus high, 워커는 P1 Opus high · P2·P6 Sonnet high 다(«워커 모델·effort»). P1 화면 작업자(`roi-screen-author`)는 정의대로 Opus low 다. 단계 담당(`plan-lead`·`build-lead`)은 기능 하나 루프의 것이라 여기서는 띄우지 않는다. 오케스트레이터를 Sonnet
  으로 내리지 않는다 — 비용의 큰 부분이 캐시 읽기이고 그 단가는 두 모델이 같아서 줄어드는 것이 작다. 코드를 고치는 P2·P6 워커는 이 이유와 별개로 Sonnet high 로 띄운다.
- **기기는 한 번에 하나.** 기기를 쓰는 단계(P3·P4·P5 기기 레인)는 묶음 사이에서도 직렬이다. 한 묶음 안에서는 P3 → P4 → P5 기기 레인
  순서로 돌고, 그 묶음이 기기를 다 쓴 뒤에 다음 묶음이 기기를 잡는다. 이번 회차에 허락받은 기기는 다시 묻지 않는다(`ref.worktree_lifecycle` «사용자가 허락한 기기»).
- **검증자에게는 고정 스냅숏을 준다.** `git archive <HEAD>` 를 풀어 준다 — 움직이는 워크트리를 읽히면 판이 섞인다.
- **P5 가 확정한 HIGH GAP 은 P6 파동으로 고친다**(아래 «P6»). P3·P4 가 낸 HIGH 는 이 판에도 배치로 고치는 길이 없다. 진행판
  route 가 구현을 가리키지 않아 P2 파동이 열리지 않기 때문이다. 그 묶음 워크트리에서
  단계 스킬로 고치고, 오케스트레이터가 `dbr check-scope` 로 범위를 본 뒤 게이트를 건다.
- **완료 판정이 다른 묶음을 기다리면 그 순서를 지킨다.** 예: 저장 묶음의 완료 판정이 화면 묶음과의 교차 검증 뒤라면,
  저장 묶음이 P2 complete 여도 화면 묶음이 P2 를 마칠 때까지 P5 를 닫지 않는다. 회차 계획의 의존 표에 적어 둔다.

### P6) 갭 수정 파동

P5(시나리오 감사)가 확정한 GAP 가운데 HIGH 는 P6 이 닫고, MED·LOW 는 마무리 정리로 간다(검증 규칙 정본 «고치는 범위»). 이 판은 P6 을 워커
파동으로 연다. 틀은 P2 와 같다. 커서, 커밋 구간 검사, push, 게이트를 그대로 쓴다. 다른 것은 결과다. 컴포넌트 영수증
대신, 파동을 열기 전에 고정한 확정 GAP 마다 고친 커밋과 회귀 테스트를 받는다.

```bash
# ① P5 를 진행판에 적는다(파동 밖) — 확정 GAP 이 있으면 route 가 그 묶음의 feature-gap-fix 를 가리킨다
dlp add-evidence <t> v1 review --phase P5 --verdict SOUND --verifier-count <격리 검증자 수> --head-commit <HEAD>
dlp add-cycle <t> v1 --phase P5 --high <n> --medium <n> --low <n> --root-theme <근본 원인> --note "<확정 GAP 요약>"   # 원인이 여럿이면 --root-theme 를 반복, GAP 이 없으면 빼고
#   검증 정책 리비전이면 add-cycle 에 --verifier-count <격리 검증자 수> 를 붙인다(옛 리비전은 받지 않는다. --gaps 는 적지 않는다)
dlp set-counts <t> v1 --open-gaps <확정 HIGH GAP 수> --needs-sim 0
dlp set-phase <t> v1 P5 pass --round <n>      # 그 head 에서 P3·P4 를 마쳤을 때만. P5 를 먼저 돌았으면 적지 않는다(I-M 이 거부한다)
# ② 확정 GAP 을 고정한다 — 감사 집계 파일은 회차 폴더에 둔다
dbr p6-gaps --bundle B0 --gap G1 --gap G2 --source "$(dirname "$DEV_BATCH_ROUND")/p5-B0-gaps.md"
dbr set --bundle B0 --add-owns <test_root>/feature/<f>/<…>/     # 회귀 테스트 자리가 owns 밖이면(파동 밖)
# ③ 파동 — 띄우기·기다리기·회수는 P2 와 같다(--title "B0 P6 갭 수정" · --model claude-sonnet-5-5 --effort high)
dbr wave open --stage P6 --bundles B0[,…]
dbr collect --bundle B0 --from-worktree
dbr wave close [--bundles B0]
```

`p6-gaps` 는 네 가지가 맞을 때만 적는다. 그 HEAD 가 게이트를 걸 수 있는 HEAD 여야 한다(gate-check 와 같은 확인). 진행판
route 가 그 묶음의 갭 수정을 가리켜야 한다. `counts.open_gaps` 가 목록의 수와 같아야 하고, `needs_sim` 은 0 이어야 한다.
NEEDS_SIM(코드만으로 확정하지 못한 잠재 결함)은 이 판의 P6 파동이 받지 않는다. 기기나 위젯 시험으로 확정해야 하는데 워커는
기기를 잡지 않기 때문이다. P4·P5 에서 먼저 확정해 counts 를 고친 뒤 연다. 기기 레인의 세 조건을 만족하는 NEEDS_SIM 은 P5 기기 레인이 확정한다. P6 preflight 는 P2 preflight(넘김·HEAD == 커서·
깨끗함·원격 == HEAD·구현 의존)에 더해 열린 GAP 차례, route = `feature-gap-fix`, counts 대조를 본다.

spec 의 머리 일곱 줄은 P2 와 같고 `단계 : P6(갭 수정 — 배치 모드)` 다. 본문에는 P1 의 «도구»·«경로» 줄과 함께 이것을 준다.

```text
쓸 수 있는 경로   : <owns …> · <shared …> · <영수증 자리>
확정 GAP          : <dbr show 의 p6_rounds 마지막 차례 gaps — GAP 마다 심각도·증상·근거 파일:줄·고칠 방향·증거 경로(기기 레인 GAP 이면 증거 묶음, 아니면 «없음»)를 표로>
재설계 대상       : <route 가 «같은 근본 원인» 으로 안내한 원인 이름과 그 원인의 GAP id — 없으면 «없음»>
파동 시작점       : <dbr show 의 p2.cursor — 결과의 commits 는 이 커밋 뒤 전부>
승인 산출물       : <스펙 · 계획서 · ROI 계약 — 고치지 않는다. 바꿔야만 고칠 수 있는 GAP 은 blocked 질문으로>
입력              : <P5 감사 집계 · 결정 기록>
```

`wave close` 가 P6 에서 보는 것은 P2 와 같은 구간 검사(결과 head·커밋 목록, 시작점의 자손, 병합 없음, 깨끗함, 쓸 수 있는
경로, 승인본·진행판, 심볼릭 링크, 등록부, 원격 그대로)와 결과 계약(complete 는 RED 증거와 테스트)이다. 그리고 GAP 마다
아래를 본다.

- complete 면 고친 GAP 이 확정 목록과 정확히 같다.
- 커밋은 이 차례(확정한 HEAD 뒤)의 이 묶음 커밋이다.
- 회귀 테스트는 HEAD 에 있는 `<test_root>/…_test.dart` 이고, `@Tags(['regression'])` 가 붙어 있으며, 그 GAP 의 커밋이 건드린 파일이다.
- complete 면 이 차례의 커밋이 모두 어느 GAP 에 속한다(영수증 자리만 건드린 커밋은 뺀다).

complete 로 닫으면 그 차례를 닫는다. 그 구간의 커밋은 뒤 P2 파동의 컴포넌트 커버리지에서 빠진다. P6 수정은 컴포넌트 검토
대신 P5 재감사로 확인하기 때문이다.

#### P6 닫은 뒤(파동 밖)

complete 면 P2 와 같이 `dbr push` 뒤 게이트(`ci.batch`, 없으면 `dbr gate-run --bundle B0`)를 건다. 초록이면 진행판에 아래 순서로
적는다. 게이트도 같은 순서를 안내한다.

```bash
dlp add-evidence <t> v1 regression --phase P6 --test-ref <회귀 테스트> --red-proven --note "<GAP: 명령·실패 요약>"   # 결과의 fixes 마다
dlp add-evidence <t> v1 note --phase P6 --theme <근본 원인> --redesign --note "<무엇을 어떻게 바꿨나>"          # 재설계로 고쳤으면
dlp add-evidence <t> v1 gate --phase P2 --result GREEN --head-commit <HEAD> --command "<게이트 명령 (잡 번호, scope full)>" --carry-p3
dlp set-head <t> v1 <HEAD>
# 수용조건 대조 표지 리비전만. 새 head 에서 대조를 다시 적는다(조건과 태그 단 시험·도우미가 같으면 대조 리뷰는 다시 받지 않는다.
#   시험이 바뀌었으면 ac_check 가 알리고, delta 로 바뀐 시험만 다시 받는다)
DLP_AC_ROOT=<묶음 트리 절대경로> dlp add-evidence <t> v1 ac_check --spec <specs>/<f>.md --head-commit <HEAD>
```

새 head 의 P2 게이트를 적는 순간 진행판이 P3~P6 의 pass 와 counts 를 되돌린다(dlp 의 R3 규칙이고, 단일 기능 루프와 같은
동작이다). 그래서 그 head 로 P3~P5 를 다시 통과시킨다. 두 가지 예외와 브레이크가 있다.

- **P3 이어받기.** 게이트를 `--carry-p3` 로 적으면, 앞 head(가장 최근 GREEN 게이트)와 새 head 사이에 바뀐 파일이 전부
  화면과 무관한 경로일 때만 P3 통과를 이어받는다. 화면과 무관한 경로는 기능의 cubit·repository·provider·model·analytics
  폴더, `<f>_module.dart`, 시험, 문서, 하네스다(dlp.py `NON_RENDER_PATTERNS`). 목록 밖 파일이 하나라도 바뀌면 화면 쪽으로
  본다. ROI 계약(`*.rois.json`)은 docs 아래에 있어도 화면 쪽이다. 출처 P3 리뷰는 그 리비전의 정족수(검증 정책 리비전 2명, 옛 리비전 3명) 이상이어야 한다(옛 Codex
  정족수 리뷰는 이어받지 않는다). 바뀐 파일 목록은 이어받은 증거에 남는다. 조건이 안 맞으면 이어받지 않고 이유를 출력한
  뒤 평소처럼 P3 를 되돌린다. 그래서 새 head 게이트는 늘 `--carry-p3` 를 붙여 적는다. P4·P5 는 이어받지 않는다 — 로직
  변경이 화면 내용(목록·빈 상태)을 바꾸는 축은 P4 가 본다.
- **검증-수정 반복 브레이크.** 앞 head 에서 검증을 했으면(P3~P6 통과나 그 head 의 리뷰가 있으면. 이어받은 P3 와 남은 wip
  은 치지 않는다) 새 head 게이트를 적을 때마다 dlp 가 한 번씩 센다. head 가 바뀌어도 이 수는 지우지 않는다. 3회를 넘으면
  route 가 STOP 한다. 미완료 상태·재현·미해결 GAP·다음 조치를 결정 페이지로 올리고, 사람 답을 받으면
  `dlp ack-loops <t> v1 --by <누가> --reason <답 요지>` 를 적는다(STOP 일 때만 받는다). 그 뒤 3회를 더 돌 수 있다. STOP 은
  PASS 도 머지 사유도 아니다.
- **근본 원인 이름.** P5 집계 때 GAP 마다 근본 원인 이름을 `dlp add-cycle … --phase P5 … --root-theme <이름>` 으로 적는다.
  같은 원인이면 라운드가 바뀌어도 같은 이름을 쓴다. 같은 원인이 두 번째로 나오면 route 가 국소 패치 대신 재설계를 안내한다.
  그때 P6 지시서의 «재설계 대상» 칸에 그 원인 이름을 적어 워커에게 넘긴다. 워커는 원인 진술과 순서 섞기 같은 생성형
  테스트를 먼저 쓰고 원인 자리에서 고친 뒤 결과 notes 에 «재설계: <원인> — …» 를 남긴다. 그 줄을 보고 위의 `--redesign`
  증거를 적는다. 이름은 60자 이하이고 `|` 와 줄바꿈을 쓸 수 없다(진행판 표에 들어간다).
  그 뒤 같은 원인에서 새로 나온 **LOW** 는 `dlp add-deferred … --reason followup` 으로 미루고 open_gaps 에서 뺀다.
  HIGH 는 그대로 고친다(MED·LOW GAP 은 마무리 정리로 간다). 한 원인에서 나온 LOW 변형을 국소 수정으로 계속 막으면
  그 수정이 HIGH 회귀를 만들 수 있다.

다시 도는 순서는 «P3~P5» 절의 «P5 1라운드를 먼저 돈다» 를 따른다. P5 를 먼저 한 라운드 돌고, 새 GAP 이 없을 때 P3·P4 를 돈다.

- P3: 화면이 있는 묶음은 고친 화면을 시각 대조로 다시 본다(이어받았으면 건너뛴다). 화면 없는 묶음의 구조 건너뜀(skip)은 그대로 남는다.
- P4: 그 head 의 리뷰 증거(`add-evidence review --phase P4 … --head-commit <HEAD>`)를 다시 적는다. 검증자는 P6 의 변경분을 본다.
- P5: 시나리오 감사를 한 라운드 더 돈다. 이 라운드가 GAP 재판정을 겸한다(feature-gap-fix «적대 재검증» 의 격리 검증자, 정족수만큼).
  기기 레인 행이 있으면 P4 바로 뒤에 기기 레인도 다시 돈다. 기기에서 실패해 GAP 이 된 행이 고쳐졌는지를 기기로 다시 본다.
  남은 GAP 이 없으면 `set-counts … --open-gaps 0 --needs-sim 0` 을 적는다. 검증 정책 리비전은 P6 의 새 head 게이트가 마친
  P3·P4·P5 검증을 닫고 새 검증을 연다(`phases.<P>.round_from`). 그래서 그 head 에서 P3·P4·P5 를 각각 다시 돌고(1라운드 종료 표지가 없으면 2라운드 이상),
  마지막 라운드의 MED·LOW 를 마무리 정리로 다시 적는다(이어받은 P3 는 제외). 마무리 정리에서 고친 커밋은 이와 달리
  게이트를 `--triage-fix` 로 적어 P3~P5 를 다시 돌지 않는다(develop-looping-process «검증 정책 리비전»).
- P6: `add-evidence review --phase P6 … --head-commit <HEAD>` 뒤 `set-phase <t> v1 P6 pass`.

재감사가 GAP 을 다시 확정하면 counts 를 적고 `dbr p6-gaps` 로 다음 차례를 고정해 P6 파동을 다시 연다. 같은 GAP 이 세 번
안 닫히면 사람에게 올린다(feature-gap-fix «에스컬레이션»). wip·blocked 결과는 P2 처럼 push 하고 다음 P6 파동으로 잇는다.

게이트가 빨가면 진행판에는 적지 않고 그 차례를 다시 연다.

```bash
dbr p6-gaps --bundle B0 --reopen --why "<게이트 빨강 — 잡 번호>"   # 마지막 구현 시도가 그 차례를 닫은 P6 결과이고 HEAD 가 그대로일 때만
dbr wave open --stage P6 --bundles B0                           # 같은 GAP·같은 시작(확정한 HEAD)
```

다시 연 차례의 P6 파동에서 워커는 게이트 지적만 고친다. 결과의 fixes 에는 앞 결과의 GAP 마다 commits·tests 를 그대로 다시
적고, 게이트 수정 커밋을 가장 가까운 GAP 의 commits 에 더한다. 그 GAP 의 회귀 테스트는 앞 커밋이 이미 건드렸으므로 닫기
검사를 그대로 통과한다. 닫히면 차례가 새 HEAD 로 다시 닫히고 push·게이트로 간다. spec 에는 «다시 연 차례(게이트 빨강)» 와
앞 결과 파일의 자리, 게이트 로그의 실패 검사를 적는다.

### 워커를 잃었을 때

운영체제가 Orca 의 폴더 접근을 막으면 도는 중인 워커가 멈춘다. Orca 를 다시 시작하면 워커가 abandoned
가 되고 세션 scratchpad 도 빈다. 회차 폴더와 워크트리의 커밋은 남는다. 그때의 복구 순서는 아래와 같다.

1. 워커에게 멈추라고 알린다(`orca orchestration send --to dispatch:<ctx_…>`). 권한 문제면 사람에게 시스템 설정을 고쳐 달라고 한다.
2. 묶음마다 미커밋 작업을 보관한다. `dbr interrupted-save --bundle B4` 가 그 트리의
   `<private>/dev-batch-results/interrupted-<파동>/` 에 HEAD, tracked.patch, 바뀐 파일과 새 파일의 사본, manifest.json
   (경로마다 상태와 해시)을 남기고 사본을 지금 파일과 대조한다. 구현 파동(P2·P6)이면 `--clean` 을 붙인다. 그러면 대조가
   끝난 경로만 HEAD 로 되돌리고 새 파일을 지운다. 계획 파동(P1)의 미커밋 산출물은 결과 자체라 지우지 않는다.
3. 워커를 정리한다(`orca orchestration worker-release`).
4. 파동을 거둔다(`dbr wave abort --why "<사유>" --workers-stopped`). 먼저 끝난 묶음이 있으면 `wave close --bundles` 로
   그 묶음을 닫은 뒤 거둔다.
5. 묶음마다 남은 커밋을 `dbr p2-adopt --bundle B4 --why "<사유>"` 로 검사해 받는다. 이 명령은 깨끗한 트리를 요구한다.
6. «이어 가기» 지시서로 새 파동을 연다. 지시서에는 끝난 컴포넌트(영수증까지 있는 것), 보관본의 자리, 구현만 되고 검토가
   안 된 컴포넌트를 적는다. 검토가 안 된 컴포넌트는 그 커밋으로 검토와 영수증부터 하게 한다.

scratchpad 는 재시작에 사라진다. 다시 쓸 스크립트와 결과는 회차 폴더(gitignore)에 둔다. 등록부에 새 항목을 넣는 묶음의
지시서에는 «등록부는 끼워 넣기만 하고 기존 항목을 옮기지 않는다» 를 적는다(이 판부터 식별 키가 있는 배열은 중간에 끼워도
받는다). 순서 검사는 묶음이 혼자 쓰기 시작한 커밋(넘김 뒤 P2 시작점, 재넘김이 있었으면 마지막 병합 커밋)에 이미 있던
항목끼리만 본다. 그래서 같은 묶음이 앞 파동에 넣은 항목을 뒤 파동에서 제자리로 옮기는 것은 받는다(앞 컴포넌트가
사전순 밖에 넣은 레지스트리 항목을 뒤 컴포넌트가 옮기는 경우다). 재넘김 전에 넣은 항목은 기준이 병합 커밋으로 옮겨 가서
재넘김 뒤에는 옮기지 못한다. 새 항목은 처음부터 등록부의 정렬 규칙에 맞는 자리에 넣게 지시서에 적는다.
값 검사도 같은 기준을 쓴다. 그 커밋에 없던 잎(묶음이 스스로 더한 값)은 뒤 파동에서 고쳐도 받는다(앞 파동이 더한
문구의 글자를 뒤 파동이 고치는 경우다). 그 커밋에 있던 값과, 번호로 짝짓는 배열 아래 값은 지금처럼 지키고,
지우는 것은 묶음이 넣은 항목이라도 거부한다. 원점을 읽지 못하면 두 검사 모두 예전처럼 전부 본다.

### 8) 진행판 PR·보고·정리

진행판 PR 은 회차 트리 브랜치(`orchestrator.branch`)에서 낸다. dev 에 다른 진행판 변경이 들어왔으면 **트랙 단위로
병합한 뒤 status.md 를 다시 그린다**(파일을 통째로 한쪽 것으로 고르지 않는다). 첫 진행판 병합 전에는 같은 트랙 충돌·
다른 트랙 변경·삭제·증거 append 보존을 확인한다. 워크트리 정리는 `tool.worktree_teardown` 으로, 없으면 `git worktree remove` 로
내가 만든 워크트리(회차 명세의 묶음·회차 트리)만 지운다. Orca 워커는 `orca orchestration worker-list --run <run_…>` 로 정리됐는지 본다.

사용자에게 건네는 회차 보고에는 묶음마다 «기획서에는 적혀 있지 않았는데 추가로 작업한 사항» 절을 둔다. 내용은 그 묶음의
`spec-diff-<묶음>.md` 이고, 줄이 없으면 «없음 — 기획서대로 만들었다» 한 줄이다.

### 조사 묶기 실험

실험은 하되 기록과 로그는 git 에 올라가지 않는 자리에 저장한다. 회차를 열 때 사람이 «이번 회차는 실험» 이라고 정했을 때만 켠다. 기본은 꺼져 있다.

- **켜는 법.** 묶음을 세운 뒤 `python3 "<스킬 폴더>/scripts/experiment.py" assign --round "$DEV_BATCH_ROUND" --label <라벨> --exp B1,B3 --ctl B2,B4`
  로 군을 나눈다. 크기·단계가 비슷한 묶음을 양쪽에 고르게 둔다. spec 을 쓴 뒤 `dbr dispatch-check` 전에 묶음마다
  `experiment.py apply-spec --round … --label <라벨> --bundle <Bn> --spec-file <spec>` 를 부른다. 실험군 spec 끝에만 조사 묶기
  지침(정해 둔 원문 그대로)이 붙고, 대조군 spec 에 지침이 섞여 있으면 거부한다. `tool.orca_batch` 의 `worker-start` 를 쓰면 `--experiment <라벨>:exp`
  (대조군은 `:ctl`)를 붙여 Orca dispatch 기록에도 군을 남긴다. 모델·effort 는 바꾸지 않는다.
- **기록 위치.** `<회차 트리>/<private>/dev-batch-experiments/<라벨>/<회차 id>/` 의 `assignment.json`(군·지침 원문·지침 지문)과
  `record.json`(묶음별 군 · 지표 · 수용조건 대조 · 게이트)이다. `<private>/`(설정 `private_dir`)는 .gitignore 에 두고, 스크립트가 쓰기 전에
  `git check-ignore` 로 확인해 git 안 자리면 쓰지 않는다. 회차 트리를 지우기 전에 이 폴더를 옮겨 둔다.
- **기록하는 법.** 회차가 끝나면 `usage_report.py --round "$DEV_BATCH_ROUND" --json <파일>` 을 낸 뒤
  `experiment.py record --round … --label <라벨> --usage <그 파일> --dlp-state <진행판 JSON>` 을 부른다. 묶음마다 응답 수·환산,
  Poll 만 부른 응답, 읽기만 한 스크립트가 연달아 이어진 응답(수·묶음 수·환산), 같은 Read 반복(`usage_report` 의 세션 줄), 수용조건
  대조(`ac_check`) 수, P2 게이트 결과 목록이 남는다. 셀 수 없던 지표는 0 이 아니라 `unavailable` 로 남는다.
- **비교 방법.** `experiment.py compare --round … --label <라벨>` 이 그 라벨의 회차 기록을 모두 모아 군별 묶음당 평균을 낸다.
  지침 판이 둘 이상 섞였으면 알린다. 묶음 수가 적으면 차이를 결론으로 쓰지 말고 회차를 더 모은다. 수용조건 대조와 게이트
  빨강 수가 실험군에서 늘었으면 호출 수가 줄었어도 지침이 조사를 줄인 것으로 보고 사람에게 올린다.

## 이 스킬인가, 다른 스킬인가

- 기능 하나 → `develop-looping-process`.
- 이미 케이스가 된 QA 결함 여러 건 → 프로젝트에 `qa-batch` 스킬이 있으면 그것, 없으면 결함마다 `feature-gap-fix`.
- 단계 하나만 콕 집으면(계획만·구현만) → 그 단계 스킬.

## 메타 루프

회차를 돌다 같은 사고가 두 번 나면 규칙을 이 문서에 늘리지 말고 검사(`round.py`)로 옮긴다. 검사를 더하면 그 검사가
꺼진 상태와 문제가 없는 상태가 다른 색인지(반증)를 자기검증에 같이 넣는다.
