---
name: qa-batch
description: "QA 케이스 여러 건을 한 세션에서 한꺼번에 진단·수정·검증·머지한다. '열린 QA 케이스 한꺼번에 고쳐줘', '이 5건 일괄로 처리해'. 한 건이면 qa-defect-loop. QA 케이스 **여러 건을 한 세션에서 한꺼번에** 진단·수정·검증·머지까지 굴리는 일괄 오케스트레이터(라우터). 대상은 원장에 이미 열려 있는 케이스 여러 건이고, 아직 케이스가 아닌 신고 여러 건도 0-pre 단계에서 `intake.py` 로 한꺼번에 케이스로 접수한 뒤 같은 흐름에 태운다. 없애려는 것은 브랜치 분리가 아니라 «사람이 워크트리와 세션 사이를 M번 왕복하는 것» 이다 — 케이스를 충돌 없는 묶음 M개로 갈라 브랜치·워크트리를 세우고, 진단·수정은 서브에이전트 M개가 병렬로, 게이트·기기 검증·머지는 오케스트레이터가 단일 레인으로 맡는다. 트리거 — '열린 QA 케이스 한꺼번에 고쳐줘'·'이 5건 일괄로 처리해'·'QA 이슈 묶어서 병렬로'·'배치로 돌려'·'착수 가능한 케이스 전부 진행'·'이번 QA 회차 신고 N건 접수해서 같이 고쳐줘'. ⚠️ **한 건이면 `qa-defect-loop` 가 맞다** — 새 신고 한 줄('이거 왜 이래')·스크린샷 한 장은 전부 거기가 입구고, 이쪽은 **여러 건**(이미 케이스가 된 것이든 0-pre 로 한꺼번에 접수할 신고든)을 대상으로 한다. 각 케이스의 B1~B6 절차 자체도 이 스킬이 갖고 있지 않다 — qa-defect-* 를 그대로 부른다."
---

# /qa-batch — QA 케이스 N건을 묶음 M개로 갈라 병렬로 굴리는 총괄(라우터)

시작할 때 [QA 루프 호출·인계 규칙](../_shared/qa-loop-cost.md)을 읽고 해당 단계에 적용한다.

> 정책: **원장에 쓰는 것은 오케스트레이터 하나다.** 서브에이전트는 `qa_case.py` 를 부르지 않는다.
> 정책: **게이트를 부르는 것도 오케스트레이터 하나다.** 에이전트가 제출하면 큐가 묶음 수만큼 막힌다.
> 정책: 남의 워크트리·남의 시뮬레이터를 건드리지 않는다. 내가 만든 것만 지운다.
> 정책: 사용자가 콕 집어 말한 현상·기대값을 혼자 "정상이다" 로 닫지 않는다 — ⛔BLOCK 으로 올린다.
> 정책: 프로젝트에 검증 에이전트 운용 문서가 있으면 시작 전에 읽는다.
> 이 문서에서 `qa_case.py` = `python3 .claude/skills/qa-defect-loop/scripts/qa_case.py`,
> `qab/` = `.claude/skills/qa-batch/scripts/` (긴 경로를 매번 쓰지 않는다).
> «회차 폴더» 는 오케스트레이터 트리의 gitignore 된 `docs/designs/handoff/qa-round-<날짜>/` 다. 명령에는 절대경로로 주고
> 묶음 워크트리 안에 두지 않는다. «표지 케이스» 는 지금 판 `qa_case.py new` 로 만든 케이스이고 `evidence_rev`·`findings_rev`
> 표지로 가린다. 둘 다 `references/execution-contract.md` «0) preflight» 가 정본이다.
> 본문의 «경위 G36» 같은 표지는 `references/incidents.md` 의 항목 이름이다. 규칙이 왜 생겼는지(무엇이
> 깨지는가)는 그 항목에 있으니, 규칙을 바꾸거나 지우기 전에 먼저 읽는다.

> ⚠️ **이 파일은 라우터다. 단계의 정본 절차는 `references/` 에 있다.** 단계에 들어가기 전에 아래 단계 표의
> «먼저 읽는다» 칸에 적힌 문서를 Read 로 연다. 이 파일에는 단계마다 필요한 명령과 금지가 다 들어 있지 않다.
> 읽지 않고 진행하면 그 단계의 사고 방지 규칙을 모른 채 지나가게 된다. 이미 읽은 단계 문서는 다시 읽지 않는다.
> 문맥이 압축된 뒤에는 지금 단계의 문서만 다시 연다.

## 진입 A 와 진입 B

| 진입 | 들어온 말 | 도는 순서 |
|---|---|---|
| **A. 열린 케이스를 고친다** | "열린 것 다 고쳐줘" · "이 5건 일괄로 처리해" | 0 preflight → `batch-candidates` → 0a → 0b → 1 … |
| **B. 새 신고를 접수한다** | "이번 QA 회차 신고 N건 접수해서 같이 고쳐줘" | 0 preflight → 0-pre 접수(`references/intake.md`) → 0a → 0b → 1 … |

진입 B 는 케이스가 아직 없어서 `batch-candidates` 가 0건을 낸다. 그 0건은 할 일이 없다는 뜻이 아니므로 0-pre 로 간다.
어느 진입이든 한 건이면 이 스킬보다 `qa-defect-loop` 가 맞는 입구다(↓ «이 스킬인가, 다른 스킬인가»).

## 무엇 — 역할 한정

**라우터다.** 케이스 하나를 어떻게 진단하고 어떻게 고치는지는 `qa-defect-*` 가 갖고 있다.
여기서 하는 것은 넷뿐이다 — **묶음을 짜고 · 병렬을 띄우고 · 단일 레인(게이트·기기)을 직렬로 태우고 ·
원장에 기록한다.** 절차를 여기 복붙하지 않는다.

케이스 하나씩의 단계는 그대로 `B1~B6` 이고(그 이름을 바꾸지 않는다), 이 스킬의 단계 번호는
그 위에 얹히는 **일괄 진행 순서**다.

## 단계 — 0-pre · 0a · 0b · 1 · 2 · 3 · 4 · 4.5 · B5 · 5 · 5.5 · 6

본 세션(오케스트레이터)은 Opus high 로 연다(개발 루프와 같다). Opus 를 쓰는 자리는 개발·QA 루프 모두 effort 상한이 high 다(xhigh·max 를 쓰지 않는다). 이 값은 세션 설정이 정하고 표의 대조 대상이 아니다.
모델·effort 의 정본은 `roles.json` 이고 `qab verify_roles.py` 가 이 표와 대조한다. 값이 적힌 줄에는 역할 이름이나 에이전트
이름이나 «일반 에이전트» 가 같은 줄에 있어야 한다.

<!-- roles:begin -->

| 단계 | 누가 | 병렬 | 모델·effort | 들어가는 조건 | 나오는 조건 | 먼저 읽는다 |
|---|---|---|---|---|---|---|
| **0 preflight** | 오케스트레이터 | — | — | 회차 시작(진입 A·B 모두) | 회차 매니페스트(`run_manifest.py init`) · `preflight.sh` 11/11 통과 · 대상 목록(`batch-candidates`) | `references/execution-contract.md` · STOP 이 보이면 `references/failure-recovery.md` |
| **0-pre 접수** | 오케스트레이터(`qab intake.py`) + `qa-defect-triage` × N, 기기 순회는 일반 에이전트 | 읽기 O · **기기 직렬** | 분류 `opus`·`medium`, 기기 순회 `sonnet`·`medium`(`references/delegation.md`) | **신고 N건**(케이스가 아직 없다) + 접수 명세 JSON | 케이스 N건 · B1·B2 pass · `route` 가 **B3** | `references/intake.md` · 기기 순회를 맡기면 `references/delegation.md` |
| **0a 선스캔** | `qa-prescan` × N | O | **`sonnet`·`high`** | 대상 케이스 id 목록 | 케이스마다 §1-1 JSON 1건(`files`·`oracle`) | `references/batching.md` §9 |
| **0b 묶음** | 오케스트레이터 | — | — | 0a JSON 전부 | 배치 계획 + **사람 승인** + 원장 `set-branch` | `references/batching.md` |
| **1 진단** | `qa-batch-fixer` × M — **Orca worker** | 읽기 O · **기기 직렬** | **`claude-opus-5-5`·`high`** | 승인된 계획 | 원인 파일:라인 · 수정계획 · ⛔ 목록. **코드는 안 고친다** | `references/worker-lifecycle.md` |
| **2 결정** | 사람(+ 시나리오 저자 — 진단 회수 직후에 띄워 그 질문을 같은 페이지에 싣는다) | — | — | ⛔ 모음 + 저자 질문 | 답변 원문 → `reply` + `resolve-block` · 저자 표 확정 | `references/worker-lifecycle.md` «2) 결정» |
| **3 수정** | `qa-batch-fixer` × M — **Orca worker** | O | **`claude-sonnet-5-5`·`high`**, 회귀 테스트는 `regression-test-author`(`opus`·`high`) | 그 묶음의 ⛔ 0건 · 그 묶음 케이스의 시나리오 표 확정 | 수정 + 회귀 테스트(RED→GREEN) + 커밋 | `references/worker-lifecycle.md` «3) 수정» |
| **4 게이트** | 오케스트레이터, 빨갈 때 로그 읽기는 일반 에이전트 | 큐 직렬 | 로그 읽기 `sonnet`·`medium`(`references/delegation.md`) | 3 끝 · 푸시됨 | 묶음마다 초록 → **그 워크트리에서** `set-gate GREEN` | `references/gate-and-verification.md` |
| **4.5 기기** | 오케스트레이터(판정) + 일반 에이전트(빌드·캡처·측정) | 단일 레인 | 일반 에이전트 `sonnet`·`medium`(`references/delegation.md`) | 전 묶음 초록 | 임시 통합 브랜치 빌드 **1회** · 전/후 캡처 | `references/gate-and-verification.md` «4.5» · `references/delegation.md` |
| **B5 격리검증** | 조작 `scripts/qa/sim_drive.py`(Antigravity → Sonnet high) 1회 + 판정 `runtime-qa-verifier` ≥2(«기기 직접» 행이 없으면 `qa-evidence-judge` — `qa-defect-verify` §2)(짝은 두 모델을 섞는다 — `qa-defect-verify` §2) + 2라운드 정독 `isolated-adversarial-verifier` 2명, 라운드 사이 재설치·전제조건은 일반 에이전트(`sonnet`·`medium`) | **기기 직렬** · 2라운드 정독 2명은 1라운드와 동시 | `sonnet`·`high`(정의) | 4.5 통과 | 옛 케이스는 HIGH 0 인 라운드 **2연속**, 새 케이스는 마지막 라운드 HIGH 0 · B5 2라운드 이상 · 고친 뒤 기기 라운드(`qa-defect-verify` §4) → `set-verify` → `set-phase B5 pass`. 검증 정책 표지 케이스는 3라운드 HIGH 면 원인 분석, 4라운드 HIGH 면 사용자 보고, 통과 뒤 머지 전에 마무리 정리(`qa-defect-verify` §4-a·§5). 첫 라운드에 기기·정독 짝(짝마다 Sonnet·Opus)을 함께 적어 HIGH 0 · MED 3건 이하면 그 라운드로 마친다(`qa-defect-verify` §3 «1라운드 종료») | `references/gate-and-verification.md` «B5» · `qa-defect-verify` |
| **5 머지** | 오케스트레이터 | — | — | B5 pass | 묶음마다 PR → `dev` | `references/gate-and-verification.md` «5) 머지» |
| **5.5 증거수집** | 오케스트레이터 | — | — | 머지 · **워크트리 살아 있을 때** | 원장이 가리키는 증거가 **회차 트리에** 해시까지 맞게 모임 | `references/evidence-contract.md` |
| **6 보고서** | 오케스트레이터 + 일반 에이전트(전후 그림·B6 재료) | — | 일반 에이전트 `sonnet`·`medium`(`references/delegation.md`) | 5.5 초록 | B6 + 아티팩트 발행 + 사용량 측정 → **그 다음에** 워크트리 정리 | `references/evidence-contract.md` · `references/delegation.md` |

<!-- roles:end -->

단계를 시작할 때마다 `qab run_manifest.py stage --round-dir <회차 폴더> --name <단계>` 를 부른다. 단계 이름은 이 표의
이름(0 · 0-pre · 0a · 0b · 1 · 2 · 3 · 4 · 4.5 · B5 · 5 · 5.5 · 6) 그대로다. 0b 에서 워크트리를 세운 뒤에는
`batches --plan <배치 계획 JSON>` 을 부른다. 6 의 사용량 측정이 이 경계로 단계별 비용을 가른다.

⚠️ **B5 를 빼면 케이스가 영영 안 닫힌다.** 원장이 `fixed` 를 B1~B6 전부 pass 일 때만 받고
(`_closure_errs` — fixed 는 B1~B6 전부 pass), B5=pass 에는 마지막 라운드 **서로 다른** 검증자 ≥2 과 핵심 현상 소멸
만장일치를 요구한다(`I-3`). I-6 이 선행 단계 pass 도 본다(`I-6`).
(줄번호는 `qa_case.py` 를 고치면 밀린다. 검사 이름 `I-2`·`I-3`·`I-6` 가 정본이다.)
4.5 를 «검증» 으로 착각해 건너뛰면 5·6 을 다 해 놓고 close 에서 막힌다.

## 불변식 — 깨면 무슨 일이 나나

| 규칙 | 깨면 |
|---|---|
| **원장은 오케스트레이터만 쓴다** | `cases.json` 은 3.3MB 단일 파일이다. 같은 기계 안의 동시 쓰기는 `qa_case.py` 가 원장별 락과 원자적 교체로 막지만, 워크트리마다 다른 사본을 커밋해 오면 dev 머지 충돌은 못 막는다. 에이전트 프롬프트에 **금지**로 박는다 |
| **게이트는 에이전트가 못 부른다** | full 게이트 프리셋 `gate` 는 동시성 그룹이 없다(`scripts/rcm/presets.my-app.toml:47`) — 레인 둘에서 겹쳐 돌 수 있지만 무거운 구간은 머신 락(`scripts/ci_lock.py`)이 하나씩 돌린다. M개가 각자 제출하면 그 락 앞에 묶음 수만큼 줄이 서고, 그 줄은 다른 세션과 같이 선다. rcm 을 쓰는 길 전반은 프로젝트에 원격 CI 안내 스킬이 있으면 그 스킬을 따른다 |
| **`set-gate GREEN` 은 수정이 든 워크트리에서** | ↓ 아래 «봉인의 형태» · `references/execution-contract.md` |
| **워크트리는 4.5 통과 전까지 안 지운다** | 기기에서 터지면 그 묶음으로 **되돌아가야** 한다. 지웠으면 브랜치를 새로 따야 하고, 그게 이 설계가 없애려던 왕복이다. (실제로는 **6 까지** 살려 둔다 — ↓ 봉인의 형태) |
| **남의 워크트리는 건드리지 않는다** | 같은 형제 경로·같은 접두로 다른 세션의 워크트리가 여럿 살아 있을 수 있다. 정리는 **레포 밖 장부**(`~/.cache/qa-batch/worktrees.json`)에 적힌 것만 건드린다 — `references/evidence-contract.md` 정리 절 |
| **워크트리는 레포의 형제 경로에** | 중첩 워크트리의 pubspec 이 `harness_lints` 를 두 번 선언해 메인의 `dart run custom_lint` 가 `PLUGIN_ERROR` 로 죽는다 |
| **gitignore 된 것을 같이 복사한다** | `config/dev.secrets.json` 없으면 `auth/myinfo` 401 로 마이·계정이 빈 화면, figma `.env` 없으면 figma-sync 가 멈추고, `scripts/qa/.venv` 없으면 probe 가 rc=2 |
| **슬롯·동시성은 rcm 소관** | 스킬이 «몇 개까지 동시에» 를 정하면 특정 기계 사양에 묶인다. 잡을 내는 쪽은 큐가 어떻게 도는지 몰라야 한다 |

⚠️ 원장 명령이 종료코드 75 로 끝나면 BLOCK 이다. 아무것도 덮지 않았으니 다른 쓰기가 끝난 뒤 같은 명령을 다시 친다. 재시도 루프로 감싸지 않는다.

### 봉인의 형태

`source_digest()` 는 스크립트가 놓인 트리를 찍는다. 그래서 경로를 받는 원장 명령(`add-evidence --path`, `set-scenarios`,
`set-gate --log`, `set-phase B5|B6 pass`, B6 영수증)은 **그 묶음 워크트리의 스크립트로 부른다.** 원장은 `--file` 로
오케스트레이터 것을 준다. 3·4·B5·6 의 원장 쓰기가 전부 이 형태다. 그래서 워크트리는 6 이 끝날 때까지 살려 둔다.
같은 축을 자리마다 손으로 판정하지 않는다. 묶음마다 워크트리 경로를 한 번 정해 두고 그 값으로 `qcw` 를 부른다.
표지 케이스는 그 트리의 브랜치가 케이스 브랜치와 다르면 `set-gate GREEN`·`set-phase B4|B5 pass`·수정 후 캡처·검증자 표 등록을 거부한다.
이유와 명령별 표는 `references/execution-contract.md` 의 «`set-gate GREEN` 은 수정이 든 워크트리에서 부른다» 절이 정본이다.

```bash
source .claude/skills/qa-batch/scripts/env.sh   # 블록마다 — 셸 상태는 호출 사이에 안 남는다
# --file 은 서브커맨드 앞에 둔다(뒤에 쓰면 unrecognized arguments 로 죽는다)
qcw "$WT" --file "$LEDGER" set-gate <case> GREEN --log <워크트리 안 상대경로>/gate.log
```

## 정본 명령 진입점

명령은 블록마다 `source .claude/skills/qa-batch/scripts/env.sh` 를 먼저 치고 부른다. 셸 상태가 Bash 호출 사이에 남지 않기 때문이다.

| 무엇 | 정본 명령 | 자세히 |
|---|---|---|
| 자기검증·환경·기기 | `qabsh preflight.sh`(11개 검사 · 첫 실패에서 멈추고 1) | `references/execution-contract.md` |
| 회차 기록 | `qab run_manifest.py init\|run-id\|stage\|batches\|gate\|close --round-dir <회차 폴더> …` | `references/execution-contract.md` · ↑ 단계 표 |
| 대상 고르기 | `qc --file "$LEDGER" batch-candidates [--json]` · `qc --file "$LEDGER" route --case <id>` | `references/execution-contract.md` |
| 신고 접수 | `qab intake.py --spec <명세> --validate\|--plan\|--apply --ledger "$LEDGER"` | `references/intake.md` |
| 묶음 계획 | `qab plan_batches.py --in <선스캔> --out <계획> [--exclude …] [--depends …] [--isolate …]` | `references/batching.md` §9 |
| 워크트리 | `qabsh setup_worktree.sh <브랜치> --base origin/dev` · `qc --file "$LEDGER" set-branch <case> --branch <브랜치>` | `references/batching.md` §9 |
| Orca 워커 | `qab orca_batch.py run-create\|worker-start\|worker-count\|wait\|ack\|json\|status\|collect\|release\|settle\|audit` | `references/worker-lifecycle.md` |
| 기다리기 | **Monitor 도구**로 `qab orca_batch.py wait --run <run_…> --event-line` 을 건다(시간 제한은 `--max-minutes` 25분보다 길고 30분 이하). 사건마다 «사건 <종류> <묶음id> …» 한 줄이 알림으로 온다. 사건 종류별 처리와 `로그=` 를 여는 세 경우는 표로 `references/worker-lifecycle.md` 에 있다. 같은 사건이 다시 나올 때는 `references/worker-lifecycle.md` «같은 사건이 다시 나올 때(중복 처리 표)» 를 따른다(질문·완료·실패는 메시지 id, 상태·무응답은 `d=` 와 이전→현재, 커밋은 `d=` 와 sha 가 같을 때만 같은 사건이고, 미확인배달·시간초과·오류·연락끊김은 매번 그 행동을 한다). 질문을 사람에게 올린 뒤에는 `ack` 하고 바로 `wait` 를 다시 건다. **줄 없이 끝났거나 30분 만료로 끝난 Monitor 는 `status` 를 확인하고 다시 건다** | `references/worker-lifecycle.md` |
| 워커 입력 | `qab context_pack.py pack --stage diagnose\|fix …` · `qab context_pack.py spec --stage diagnose\|fix …` | `references/worker-lifecycle.md` |
| 시나리오 저자 입력 | `qab scenario_input.py build …` · `qab scenario_input.py check --input <폴더> --scenarios <scenarios.md>` | `references/worker-lifecycle.md` «2) 결정»·«3) 수정» |
| 1·3단계 뒤 대조 | `wt_clean "<워크트리>"` · `outside_snapshot "<워크트리>"` · `outside_unchanged "<워크트리>"` | `references/worker-lifecycle.md` |
| 경로를 받는 원장 명령 | `qcw "$WT" --file "$LEDGER" <명령>` | ↑ «봉인의 형태» |
| 게이트 | `qab gate_batch.py run --worktree "<절대경로>" --brief [--mutation force]` · `qab gate_batch.py summary --worktree "<절대경로>"` · `qab gate_batch.py last-job --worktree "<절대경로>"` | `references/gate-and-verification.md` «mutation testing 모드» |
| 기기 무대 | `qabsh verify_stage.sh create --branches <b1,b2> --base <0b 와 같은 base>` · `qabsh verify_stage.sh destroy --name <이름>` | `references/gate-and-verification.md` |
| 증거 수집 | `qab collect_evidence.py --ledger "$LEDGER" --case <id> [--dry-run]` | `references/evidence-contract.md` |
| 선스캔 비교 기록 | 6단계에서 머지가 끝난 뒤 `qab prescan_audit.py round --dir <회차 폴더> --append` · 비교 표는 `qab prescan_audit.py report` | 선스캔의 effort 를 내린 뒤 묶음 경계가 더 자주 빗나가는지 `docs/project-guide/qa-cases/prescan-audit.jsonl` 에 회차마다 모은다(기준선은 effort 를 내리기 전 회차들이다). 부르는 순서는 `references/evidence-contract.md` «사용량» |
| 사용량 | `qab run_metrics.py --round-dir <회차 폴더> [--baseline …] [--json]` · 매니페스트가 없는 옛 회차는 `usage_report.py --qa-run <run_…> …` | `references/evidence-contract.md` |
| 정리 | `qabsh verify_stage.sh list` · `qabsh verify_stage.sh destroy --name <이름\|경로> [--dry-run]` | `references/evidence-contract.md` |
| 역할 정본 대조 | `qab verify_roles.py` | `roles.json` |
| 문서 규칙 대조 | `python3 .claude/skills/qa-batch/scripts/verify_skill_rules.py` | `rule-anchors.json` |

스크립트가 막는 규칙은 단계 문서에 두었다. 경로 검증, id 접두 검사, 판 맞추기, 로그 판정, 장부 대조, 원장 락, 영수증 트리 대조,
collect 전 release 거부, 결과 JSON 검증이 그렇다.

## 약속으로만 지키는 규칙

아래 규칙은 코드가 막지 않는다. 그래서 단계 문서를 아직 열지 않았어도 이 목록은 늘 지킨다. 자세한 사정은 괄호 안의 문서에 있다.

- 회차를 시작할 때 `run_manifest.py init` 으로 매니페스트를 연다. 단계마다 `stage`, 0b 뒤 `batches`, 게이트마다 `gate --from-summary` 를 부른다. 6 의 사용량 측정(`run_metrics.py`)이 이 기록을 쓴다(`references/execution-contract.md`).
- 0-pre 접수 표와 0b 배치 계획은 사람이 승인하기 전에 다음 단계로 넘기지 않는다. 계획 JSON 은 손으로 고치지 않는다(`references/intake.md`, `references/batching.md`).
- 0-pre 기기 순회, 4.5 기기 검증, B5 라운드는 한 빌드로 그 빌드에 든 케이스 전부를 돈다. 케이스마다 빌드를 새로 굽지 않는다(`references/intake.md`, `references/gate-and-verification.md`).
- 0a 선스캔은 `subagent_type: qa-prescan` 으로만 띄운다. 빠뜨리면 쓰기 도구를 가진 일반 에이전트가 뜬다(`references/batching.md` §9).
- 스크립트가 낸 묶음은 가르지 않는다. 합쳐야 하면 선스캔 입력을 고쳐 다시 돌린다(`references/batching.md` §3).
- 묶음의 테스트 경로 예산은 `plan_batches.py` 가 세지 않는다. `scripts/ci_guard.py classify` 로 직접 세서 0b 표 비고에 적는다. `setup_worktree.sh` 가 찍은 base sha 줄도 그 비고에 옮긴다(`references/batching.md` §9).
- 워크트리는 `setup_worktree.sh` 로만 만들고 Orca 의 `--worktree new-top-level` 을 쓰지 않는다(`references/worker-lifecycle.md`).
- 1·3단계 묶음 담당은 인프로세스 `Agent` 가 아니라 Orca worker 로 띄운다. `run-create` 가 낸 run id 를 적어 두고 `run_manifest.py run-id` 로 매니페스트에 붙인다. 정산이 그 값을 쓴다(`references/worker-lifecycle.md`).
- 1·3단계 spec 은 손으로 쓰지 않는다. `context_pack.py pack` 과 `spec` 이 파일로 만든다. 워커는 `--role diagnose|fix` 로 띄운다(`references/worker-lifecycle.md`).
- 사용자가 답해서 일이 바뀐 결정은 그 자리에서 `decide "<정한 것 120자 이내>" "<사용자 원문 200자 이내>" [--bundle <브랜치>] [--supersedes D1]`(env.sh · 회차 시작에 `export QA_BATCH_ROUND_DIR=<회차 폴더>`)로 회차 폴더의 `decisions.jsonl` 한 곳에 적는다. 진행·검증 결과처럼 보이는 글은 경고가 나온다(기록은 받는다). 자동 압축 직후 SessionStart 훅이 이 오케스트레이터 세션에만 결정·마지막 단계·게이트 상태를 2,000자까지 다시 넣는다(`decide`·`run_manifest.py init|stage…`·`orca_batch.py worker-start` 같은 오케스트레이터만 부르는 강한 명령이 `CLAUDE_CODE_SESSION_ID` 로 세션을 회차에 묶어 두고 훅이 그 묶음 파일을 먼저 본다. `collect`·`wait`·`run_manifest.py gate` 같은 약한 명령은 분석·검증 세션도 부르므로 묶지 않는다). `run_manifest.py stage` 출력 끝의 «결정은 decide 로 적었는지 확인한 뒤 지금 /compact 를 치면 좋습니다» 가 나오면 적지 않은 결정부터 적고 `/compact` 를 친다.
- 1단계 워커는 로컬에서 테스트·분석·빌드를 돌리지 않는다. 실행이 필요하면 `ask` 로 오고, 오케스트레이터가 rcm `test-narrow` 로 돌려 답한다(`references/worker-lifecycle.md`).
- 1단계 뒤에는 `wt_clean` 을, 3단계 전후에는 `outside_snapshot` 과 `outside_unchanged` 를 오케스트레이터가 직접 부른다. `wt_clean` 이 위반(1)으로 끝나면 그 묶음은 1단계를 다시 한다(`references/worker-lifecycle.md`).
- 기기는 오케스트레이터가 한 번에 한 묶음에만 배분한다. 기기 검증 중에는 시뮬레이터를 하나만 켜 둔다. 진단 카드의 «결정» 행이 곧 2단계 ⛔ 다(`references/worker-lifecycle.md`).
- 1단계 원장 기록의 인자(원인 파일:라인·책임 층·진단 카드·표시본)는 collect 가 검사를 통과시킨 결과 JSON 에서 옮긴다(`references/worker-lifecycle.md` «1) 진단»).
- ⛔ 를 세우기 전에 AGENTS.md 의 Decision preflight 를 돌려 EXTERNAL·POLICY·RESOLVED 로 태깅한다. ⛔ 는 한 번에 모아 결정 페이지 하나로 올린다. 답은 원문 그대로 `resolve-block` 한다. `ask`·`reply` 로 끝낸 답도 원장에 남긴다. ⛔ 가 남은 묶음만 멈추고 나머지는 계속 간다(`references/worker-lifecycle.md` «2) 결정»).
- 표지 케이스의 §4 기대 동작은 B3 통과 때 원장에 동결된다. 대조 검토 기록·B4 통과·B5 봉인이 지금 §4 와 비교해 다르면 거부하고 «B3 결정 페이지로 다시 승인받는다» 를 안내한다. 수정 워커(`qa-batch-fixer` 3단계)가 §4 를 고쳤거나 §4 문장을 다시 해석해 기대값을 바꿨으면 받지 않고, 그 해석을 다음 결정 페이지의 질문으로 올린다. 사람이 §4 변경을 승인하면 `set-phase <id> B3 wip` → `set-phase <id> B3 pass` 로 새 §4 를 동결한다(정본 `.claude/skills/_shared/ac-trace.md` «QA 결함 루프»·«승인 문장을 다시 해석하지 않는다»).
- 시나리오 저자 `qa-scenario-author` 는 수정 워커보다 먼저, 진단(1단계) 회수 직후에 케이스마다 띄운다. 저자에게는 그보다 먼저 `scenario_input.py build` 가 만든 입력 폴더를 준다. build 는 미해소 ⛔ 가 있으면 거부하므로 진단 ⛔ 를 `add-block` 하기 전에 만든다. 저자에게 수정이 든 워크트리를 읽히지 않는다. 저자의 `POLICY` 질문은 진단 ⛔ 와 같은 결정 페이지에 올리고, 답이 오면 저자에게 전달해 표를 확정한 뒤 3단계를 시작한다. 사람 결정이 워커 기본값과 반대로 났으면 그 사실을 저자에게 적어 준다(`references/worker-lifecycle.md` «2) 결정»·«3) 수정»).
- 질문 창(AskUserQuestion)으로 사람 결정을 나눠 묻지 않는다. 사람 결정은 결정 페이지 하나로 모은다. 질문 창은 훅(`scripts/ask_question_guard.py`)이 세션의 두 번째 호출부터 막고, header 가 «간단 확인» 으로 시작하는 한 문항 확인만 예외다(`references/worker-lifecycle.md` «2) 결정»).
- 2단계 사람 답이 난 뒤 수정 워커·시나리오 저자가 새로 낸 `POLICY` 경계 질문은 사람에게 다시 올리지 않고 추천값으로 진행한다. 워커 결과 notes 와 B6 보고서의 «추천값으로 정한 것» 절에 모아 확인받는다. 워커에게는 pack 의 `--override` 로 그 회차에만 지시한다. 사용자가 콕 집어 말한 요청과 부딪히는 경우만 예외이고 그건 ⛔ 로 올린다(`references/worker-lifecycle.md` «3) 수정»).
- 0-pre 접수 표 승인과 0b 배치 계획 승인은 예/아니오 한 문항이면 질문 창을 header «간단 확인» 으로 열어 물어도 된다. 둘을 한 번에 물을 수 있으면(접수 직후 선스캔까지 끝났을 때) 한 문항으로 한꺼번에 묻는다. 물을 것이 여럿이면 결정 페이지로 올린다(`references/intake.md`, `references/batching.md`).
- 오케스트레이터 세션이 바뀌면 `orca orchestration run-use --id <run_…>` 으로 코디네이터를 다시 붙인다. 같은 일(세션 전환 때 수정 워커가 끊김)이 두 번 나면 앞의 «Orca worker 로 띄운다» 규칙의 예외로 같은 역할 정의(`qa-batch-fixer`)를 인프로세스 `Agent` 로 띄운다. 워크트리 절대경로만 쓰게 지시하고 단계마다 작게 커밋하게 한다(`references/worker-lifecycle.md` «Orca 수명»).
- 커밋은 워커가 한다. push 와 게이트 제출은 오케스트레이터가 한다(`references/worker-lifecycle.md`).
- 받은 `worker_done` 마다 `collect` 로 회수하고 재사용·retain·release 가운데 하나를 정한다. 회차를 닫기 전에는 `settle` 이 0 으로 끝나야 한다. release 는 collect 뒤에만 된다(스크립트가 막는다 · `references/worker-lifecycle.md`).
- Code Mode 에서 오래 걸리는 명령(테스트·게이트·build_runner·rcm)은 한 스크립트 안에서 끝까지 await 한다. 결과만 기다리려고 Poll 을 따로 부르는 응답을 내지 않는다(그런 응답이 쌓이면 결과는 같은데 비용만 는다). 결과는 그대로이고 기다리는 응답만 줄이는 규칙이다. 워커를 기다리는 `wait --event-line` 은 지금처럼 Monitor 로 건다(`references/worker-lifecycle.md` «기다리기»).
- 게이트를 `--no-wait` 로 냈으면 그 자리에서 `rcm wait --job <N>` 을 백그라운드로 건다. `--no-wait` 게이트는 기록이 full 이 되지 않아 봉인에 쓰지 못하니 봉인할 게이트는 기다리는 run 으로 낸다. 빨간 게이트는 그 묶음만 3 으로 되돌린다(`references/gate-and-verification.md`).
- 빨간 게이트의 요약이 `failure_list_complete: false` 면 실패 목록이 전부가 아니다(첫 실패에서 멈춘 판). 수정 파동을 열기 전에 그 워크트리에서 `scripts/remote_ci.sh --test` 를 한 번 내서 전체 실패 목록을 받고, 묶음 담당에게는 그 목록으로 지시한다. 한 파일의 명백한 국소 회귀면 예외다(`references/gate-and-verification.md` «첫 실패에서 멈춘 빨강»).
- 게이트의 mutation testing 모드는 기본 auto 로 둔다(아무것도 안 준다). force 는 숨은 입력이 의심되거나 재사용 기록이 이상할 때만 고르고, 전체 게이트라 skip 은 없다(`references/gate-and-verification.md` «mutation testing 모드»).
- **같은 묶음이 3 으로 되돌아가는 일이 3회를 넘으면 멈추고 사람에게 보고한다**. 게이트 빨강으로 그 묶음을 3 으로 되돌린 횟수와, B5 HIGH·`set-gate` 거부로 케이스를 `B4 wip` 로 되돌린 횟수를 묶음마다 합쳐 센다. 넷째 되돌림을 하기 전에 수정 파동을 열지 않고, 무엇이 왜 되풀이되는지와 시도한 것을 결정 페이지로 올린다. 답이 오기 전에는 그 묶음만 멈추고 다른 묶음은 계속 간다. develop-batch 의 `loops`·`ack-loops` 와 같은 생각이고, 지금은 스크립트가 세지 않으니 오케스트레이터가 `decide` 기록과 원장 이력으로 센다.
- `rcm 배포 연결 자기검증 … FAIL` 로 빨간 게이트는 같은 sha 로 한 번만 다시 낸다. 두 번 연속 같은 자리에서 나면 사람에게 올린다(`references/gate-and-verification.md`).
- 렌더 경로(위젯 트리·구독·애니메이션)를 건드린 케이스는 4.5 에서 수정 전후 `rebuildTally` 를 비교해 기록한다(`references/gate-and-verification.md` «4.5»).
- B5 에서 고친 쪽은 자기 작업을 판정하지 않는다(자평 금지). 기기 검증자는 한 명씩 직렬로 띄우고 앞 검증자의 결과를 다음 검증자에게 보여주지 않는다. 2라운드 정독 검증자 2명은 1라운드 첫 기기 검증자와 함께 띄우고 한꺼번에 2명을 넘기지 않는다. 2라운드 표는 1라운드를 HIGH 0 으로 적은 뒤에만 건다(`references/gate-and-verification.md` «B5»).
- B5 검증자는 시작 전과 끝에 기기의 `content_size`·`appearance` 를 읽어 적는다. 검증자 사이에는 손일 에이전트가 두 값을 읽어 보고하고, 오케스트레이터가 다음 검증자를 띄우기 전에 다시 읽어 맞춰 본다(`references/gate-and-verification.md` «B5»).
- B5 에서 본 MEDIUM·LOW 는 `--defer` 로 개수와 1:1 로 적는다. 고치지 않았으면 다음 라운드에도 같은 개수로 적고 0 으로 적어 빠져나가지 않는다. 표지 케이스는 원장이 그 자리에서 막는다. 넘어온 지적에는 `--seen DEF<n>` 을 주고 사라진 지적은 `resolve-finding` 으로 닫는다(`references/gate-and-verification.md` «B5»).
- **B5 검증자 지적 가운데 결함이 아니라 사람 결정이 필요한 것(POLICY·제품 판단)은 다음 검증 라운드를 돌리기 전에 결정 페이지로 먼저 묻고, 답을 받은 뒤 한 번 다시 검증한다. 결정 대기 중에는 그 케이스의 검증 라운드를 돌리지 않는다**(`qa-defect-verify` §3 끝).
- 검증 정책 표지 케이스는 첫 B5 라운드에 기기 판정 짝과 정독 짝(짝마다 Sonnet·Opus)의 표를 함께 `--round 1` 로 걸고 `--model`·`--lane` 을 붙인다. 합친 결과가 HIGH 0 · MEDIUM 3건 이하면 그 라운드로 B5 를 마치고, 마무리 정리에서 MEDIUM 을 모두 고친 뒤 게이트만 다시 초록으로 만든다. HIGH 가 있거나 MEDIUM 이 4건 이상이면 다음 라운드다(`qa-defect-verify` §3 «1라운드 종료»).
- B5 판정 뒤 바뀐 파일이 모두 화면과 무관하면(개발 루프 `--carry-p3` 와 같은 판정, `scripts/render_paths.py`) 원장이 B5 판정을 이어받고 `b5_carries` 에 바뀐 경로와 판정을 남긴다. 화면 파일·`assets/`·`*.rois.json` 이 하나라도 섞이면 지금처럼 새 라운드다(`qa-defect-verify` §4 «B5 이어받기»).
- 검증 정책 표지(`verify_rule`) 케이스는 B5 를 통과한 뒤 머지 전에 마지막 라운드의 MEDIUM·LOW 마다 마무리 정리 항목(`add-triage`)을 적는다. 판정 함수가 고치라고 한 항목은 모두 고치고 나머지는 고치지 않고 보고서에 남긴다. 고친 항목이 있으면 그 묶음의 게이트를 다시 초록으로 만들고 `set-gate GREEN` 을 다시 부른다. 규칙의 정본은 `.claude/agents/isolated-adversarial-verifier.md` «라운드·종료·마무리 정리» 이고 절차는 `qa-defect-verify` §4-a·§5 다.
- 머지는 계획의 `order` 순서로 한다. 앞 묶음이 dev 에 들어가면 뒤 묶음은 dev 를 머지하고 게이트를 다시 받은 뒤 봉인을 다시 찍는다(`references/gate-and-verification.md` «5) 머지»).
- 게이트가 초록이면 그 자리에서 머지한다. 머지가 끝나면 dev 배포 여부를 한 번 묻는다(`references/gate-and-verification.md` «5) 머지»).
- 판정 없는 손일은 일반 에이전트에 `model: "sonnet"`, `effort: "medium"` 로 맡긴다. 지시서에는 «하지 말 것» 목록을 글자 그대로 옮긴다. 에이전트가 돌아오면 지시서에 적은 트리의 `git status` 가 비었는지와 기기 상태가 그대로인지를 다시 본다(`references/delegation.md`).
- 기획서 대조 모음: 묶음마다 회차 폴더에 `spec-diff-<묶음>.md` 를 Write 툴로 만든다. 1단계 진단 카드 «코드 · 반영 계획» 행의
  `기획서 대조:` 줄, 2단계 사람 답이 Figma 와 다르거나 Figma 에 없는 동작을 고르게 한 줄(사용자에게 한 줄로 알린다), 3단계 결과 notes 의
  `기획서 대조:` 줄, 케이스 `case.md` 의 «기획서 대조» 표를 모은다. 이 파일을 묶음 PR 본문 «## 기획서와 다른 점» 과 일괄 보고서의
  «기획서에는 적혀 있지 않았는데 추가로 작업한 사항» 절로 옮긴다. 줄이 없으면 «없음 — 기획서대로 만들었다» 한 줄(`.claude/skills/_shared/spec-diff-marks.md`).
- B6 보고서 담당을 띄우는 지시서에는 «보고서 담당은 원장에 등록된 경로에 쓰지 않는다» 를 글자 그대로 넣는다. 새 그림은 케이스 폴더 안 새 이름으로 내고 `add-evidence` 로 따로 건다(`references/evidence-contract.md`).
- 6 의 «전» 캡처는 1단계 진단 카드 것을 다시 쓰고 «후» 는 무조건 찍는다. 캡처 표시는 `annotate.py` 로 한다. 사람에게 건네는 보고서는 Artifact 로 발행하고 URL 은 장식 없이 한 줄로 준다(`references/evidence-contract.md`).
- 표지 케이스의 B6 는 그 케이스의 묶음 워크트리에서 그 트리의 검증기와 원장 스크립트로 닫는다. B6 를 닫기 전에는 그 워크트리를 정리하지 않는다. PR 머지 뒤에도 그 워크트리를 pull 하지 않는다(`references/evidence-contract.md` «6»).
- 증거 수집(5.5)과 사용량 측정은 워크트리를 정리하기 전에 한다. 증거가 워크트리와 함께 사라지기 때문이다. 5.5 를 건너뛰면 B6 가 닫히지 않는다(`references/evidence-contract.md`).
- 3·4·4.5 에서 사람이 정할 것이 생기면 혼자 지나가지 않고 `add-block` 으로 올린다(`references/failure-recovery.md`).
- 사용자 앞 보고(회차 요약·⛔ 결정 페이지·채팅)는 검증, 제안, 결정을 가른다. 워커와 검증자가 낸 제안은 사용자가 하라고 답하기 전에는 수정 지시·원장·진행판에 넣지 않는다. «추천대로» 일괄 답은 시안·동작·범위를 바꾸는 항목을 승인하지 못하므로, 그런 항목은 바뀌는 모습을 보여 주고 항목마다 다시 확인한다(AGENTS.md «검증 결과와 제안을 섞어 보고하지 않는다»).

## STOP 과 복구

| 무엇이 났나 | 하는 일 | 정본 |
|---|---|---|
| `preflight.sh` 가 1 로 끝났다(자기검증·원장·환경·기기·대상 적격 가운데 하나) | 멈추고 사람에게 알린다. 기기 없이 진단만 도는 모드는 없다 | `references/execution-contract.md` |
| 원장 명령이 75 로 끝났다 | BLOCK 이다. 덮은 것이 없으니 다른 쓰기가 끝난 뒤 같은 명령을 다시 친다 | ↑ 불변식 |
| `route` 가 STOP 을 냈다(⛔ 미해소, 재현 실패, B5 에스컬레이션, parked) | 그 케이스를 묶음에 넣지 않고 사유를 0b 표 비고에 옮긴다. 라우터가 혼자 뚫고 가지 않는다 | `references/failure-recovery.md` |
| `worker-start` 가 실패했다 | 같은 명령을 다시 치지 않는다. 스크립트는 한 번의 호출 안에서 다시 띄우지 않을 뿐이고 같은 명령을 다시 치는 것은 막지 않는다. dispatch id 가 찍혔으면 워커가 떴을 수 있으니 `orca orchestration worker-show --dispatch <ctx_…> --json` 으로 먼저 본다. 그 결과와 영수증의 `failedStage`·`residualResources` 를 사람에게 올린다 | `references/worker-lifecycle.md` |
| `collect` 가 1 로 끝났다(결과 JSON 검증 거부) | release 하지 않는다. 거부 사유를 `reply` 로 그 워커에게 돌려준다 | `references/worker-lifecycle.md` |
| `collect` 가 `transcript_incomplete` 로 1 이다(transcript 를 끝까지 못 읽었다) | release 하지 않는다. collect 의 «다음» 줄대로 다시 회수한다. 전사본이면 `--max-pages` 를 올린다. 한 쪽이 50행이라 `--limit` 은 소용없다. 그래도 못 읽으면 사람이 확인한 사유로 `release --accept-incomplete --why '<사유>'` 를 쓴다 | `references/worker-lifecycle.md` |
| `release` 가 `not_collected` 로 거부했다 | 워커가 끝난 뒤 collect 를 다시 하고 release 한다. 마지막 회수가 transcript 를 끝까지 못 읽었으면 바로 위 행대로 한다 | `references/worker-lifecycle.md` |
| `settle` 이 1 로 끝났다 | 남은 dispatch 를 collect·release 한 뒤 다시 settle 한다. 대상이 0건이면 run id 를 확인한다 | `references/worker-lifecycle.md` |
| `wt_clean`·`outside_unchanged` 가 2 로 끝났다 | 원장에서 그 브랜치의 케이스를 못 끌어왔다. 0b 의 `set-branch` 를 먼저 한다 | `references/worker-lifecycle.md` |
| `wait` 가 3 으로 끝났다 | 실패가 아니라 체크포인트이므로 같은 명령을 다시 부른다 | `references/worker-lifecycle.md` |
| `wait` 가 1 로 끝났다 | 워커가 죽은 것이 아니므로 재시작하지 않고 사람에게 알린다 | `references/worker-lifecycle.md` |
| `사건 오류` 줄이 왔거나 Monitor 가 줄 없이 끝났다(30분 만료 포함) | `qab orca_batch.py status --run <run_…>` 를 확인하고 같은 `wait --event-line` 을 다시 건다. 반복되면 사람에게 알린다 | `references/worker-lifecycle.md` |
| 세션을 바꾼 뒤 `wait`·`check` 가 «no coordinator» 로 실패했다 · 세션 전환 때마다 수정 워커가 끊긴다 | `orca orchestration run-use --id <run_…>` 으로 코디네이터를 다시 붙이고 `wait` 를 다시 건다. 같은 일이 두 번 나면 같은 역할 정의(`qa-batch-fixer`)를 인프로세스 `Agent` 로 띄운다(워크트리 절대경로만 쓰게 지시하고 단계마다 작게 커밋하게 한다 · `SendMessage` 로 이어 간다) | `references/worker-lifecycle.md` «Orca 수명» |
| 게이트 요약이 green 이 아니다(`--brief` 면 «요약 빨강\|주의\|알수없음» 줄, 아니면 `::qa-batch::gate-summary::` 줄) | red 면 그 묶음만 3 으로 되돌린다. red 인데 `failure_list_complete` 가 false 면(첫 실패에서 멈춘 판) 되돌리기 전에 그 워크트리에서 `scripts/remote_ci.sh --test` 를 한 번 내서 전체 실패 목록을 받는다. 한 파일의 명백한 국소 회귀면 예외다. red 의 로그를 더 봐야 하면 손일 에이전트가 읽는다(`references/delegation.md`). infra·submit_error·cancelled·timeout 은 원장을 건드리지 않고 같은 sha 로 다시 낸다. stale 이면 지금 HEAD 를 push 한 뒤 다시 낸다. unknown 이면 로그를 본다 | `references/gate-and-verification.md` |
| `set-gate GREEN` 이 «수정 내용이 B5 검증 뒤에 바뀌었다» 로 거부했다 | `set-phase <case> B4 wip` 뒤 B4·B5 를 다시 돈다. 바뀐 파일이 모두 화면과 무관했으면 거부하지 않고 이어받는다. 거부 문구 끝의 «이어받지 않는다» 이유에 화면 쪽 파일이 적혀 있다 | `references/gate-and-verification.md` «5) 머지» |
| 4.5 를 통과하지 못했거나 B5 에서 HIGH 가 나왔다 | 그 묶음만 3 으로 되돌린다. 워크트리가 살아 있어서 브랜치를 새로 따지 않는다 | `references/gate-and-verification.md` |
| 같은 묶음을 3 으로 되돌린 횟수(게이트 빨강 · `B4 wip` 되돌림)가 3회를 넘으려 한다 | 넷째 되돌림을 하지 않고 멈춘다. 무엇이 왜 되풀이되는지와 시도한 것을 결정 페이지로 사람에게 보고한다. 그 묶음만 멈추고 다른 묶음은 계속 간다(스크립트 카운터는 아직 없다) | ↑ «약속으로만 지키는 규칙» |
| 3·4·4.5 에서 사람이 정할 것이 생겼다 | 고치지 않고 `add-block` 으로 올린 뒤 그 묶음만 2 로 보낸다. 다른 묶음은 계속 간다 | `references/failure-recovery.md` |
| 5.5 에서 `missing`·`conflict` 가 남았다 | 지어내지 않는다. `plan` 증거의 conflict 는 그 자리에서 supersede 한다(표지 케이스는 6 의 ①′ 에서 묶음 워크트리의 스크립트로). 다른 종류는 사람이 본다 | `references/evidence-contract.md` |

## 이 스킬인가, 다른 스킬인가

| 들어온 말 | 가는 곳 |
|---|---|
| **여러 건**을 한꺼번에("열린 것 다 고쳐줘"·"이 5건 일괄로") | **이 스킬** |
| 새 신고 **한 건**("이거 왜 이래"·스크린샷 한 장·"재현해서 고쳐줘") | `qa-defect-loop` |
| 재현 레시피가 아직 없는 케이스 | `qa-defect-loop` 의 B2 (이 스킬의 대상이 아니다) |
| 새 Figma 시안·새 화면·새 API 를 "이거 개발할거야" | `develop-looping-process` |
| "시뮬 켜지 말고 **API 로만** 서버가 뭘 주는지" | 프로젝트에 서버 API 를 직접 불러 보는 스킬이 있으면 그 스킬 |
| "Figma 랑 **픽셀** 맞는지" | `visual-verify` |

경계는 **건수**다 — 한 건이면 defect 루프, 여러 건을 묶어 돌리면 이 스킬.
**신고 N건으로 들어와도 이 스킬이 맞다** — 케이스로 만드는 자리가 §0-pre(`references/intake.md`)다(이 자리가
없으면 건마다 `qa-defect-loop` 를 돌게 되고, 그것이 없애려던 왕복이다). 한 건이면
여전히 `qa-defect-loop` 가 입구다.

## 메타 루프

묶음을 다 닫고 묻는다 — *이 N건이 애초에 안 나게 할 수 있었나?* 같은 파일이 여러 케이스에
걸렸다면 그건 그 파일의 설계 문제고, 같은 묶음이 두 번 게이트에서 빨개졌다면 그건 하네스 문제다.
제안을 각 `case.md` §8 에 남기고 보고서에 모아 싣는다.

## reference 지도

`references/` 아래 파일 전부다. 나누기 전 SKILL.md 의 절이 지금 어디에 있는지도 이 표로 찾는다. 다른 문서가
«qa-batch SKILL.md §Orca 수명» 처럼 옛 절 이름으로 가리키면 둘째 칸에서 그 이름을 찾는다.
`scripts/verify_skill_rules.py` 가 이 목록과 폴더를 대조한다. `rule-anchors.json` 의 규칙이 선언한 문서에 있는지도 본다.
라우터와 references 의 상대 링크가 그 문서 자리에서 실제 파일을 가리키는지도 본다.

<!-- refmap:begin -->

| 문서 | 담은 절(나누기 전 SKILL.md 의 절 이름) | 언제 연다 |
|---|---|---|
| `references/execution-contract.md` | «`set-gate GREEN` 은 수정이 든 워크트리에서 부른다» · «0) preflight» | 0 preflight 전, 경로를 받는 원장 명령이 헷갈릴 때 |
| `references/failure-recovery.md` | «`route` 가 `STOP` 을 내면» · «사람으로 돌아가는 길은 2단계 하나가 아니다» | STOP 을 봤을 때, 3·4·4.5 에서 결정이 생겼을 때 |
| `references/intake.md` | «0-pre) 일괄 접수» · «종류» | 진입 B 의 0-pre 전 |
| `references/batching.md` | §1~§8 묶음 판정 규칙 · §9 «0a) 선스캔» · «0b) 묶음» | 0a 전(§9), 0b 계획을 올리기 전(전체) |
| `references/worker-lifecycle.md` | «Orca 수명» · «기다리기» · «1) 진단» · «2) 결정» · «3) 수정» | 1 진단 전 |
| `references/gate-and-verification.md` | «4) 게이트» · «인프라 실패는 게이트 빨강이 아니다» · «4.5) 기기 검증» · «B5) 격리 검증» · «5) 머지» | 4 게이트 전 |
| `references/evidence-contract.md` | «5.5) 증거 수집» · «6) 보고서» · «케이스를 닫는다» · «사용량» · «정리» | 5.5 전 |
| `references/delegation.md` | «손일은 일반 에이전트(Sonnet medium)에 맡긴다» | 일반 에이전트에 손일을 맡기기 전 |
| `references/incidents.md` | 규칙마다 생긴 사고 경위(«경위 G36» 같은 표지의 항목) | 규칙을 바꾸거나 지우기 전 |
| `references/usage-baseline-example.json` | 사용량 비교용 예시 JSON | 6 의 사용량 측정 때 |

<!-- refmap:end -->
