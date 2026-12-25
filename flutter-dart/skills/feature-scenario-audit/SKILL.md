---
name: feature-scenario-audit
description: "Phase 5 — 코드 정독으로 엣지 견고성을 판정한다. '시나리오 갭 검증', '엣지 케이스 코드로 감사해줘'. 실행 검증은 feature-runtime-qa, 수정은 feature-gap-fix. Phase 5 — 코드 정독으로 엣지 견고성을 판정한다(HANDLED/GAP/INTENDED/NEEDS_SIM). 런타임으로 다 돌리기 어려운 엣지(강제종료 타이밍·딥링크·동시성·재진입·백그라운드 복귀 stale)를 기능별 격리 에이전트가 파일:라인 근거로 적대 판정'만' 하고(고치는 건 Phase 6 feature-gap-fix) scenario-gaps.md 에 집계한다. 드묾이 아니고 위험이 크며 레포 도구로 매번 같게 재현되는 엣지(기능마다 다섯까지)는 «기기 레인» 으로 P4 와 같은 빌드·기기에서 직접 조작해 판정한다. 엣지가 코드로 다 막혔는지 읽어서 확인·감사할 땐 기능명이나 Phase 를 안 적어도 이 스킬을 쓴다 — 시뮬 런타임 시나리오 검증(feature-runtime-qa)이나 갭 수정과 다르다. 트리거 — '시나리오 갭 검증', '엣지 견고성 코드정독', 'scenario audit', 'Phase 5 시나리오 적대검증', '이 기능 엣지 다 처리됐나 코드로 확인', '강제종료·딥링크 엣지 GAP 코드로 잡아줘', '엣지 케이스 코드로 감사해줘'."
---

# /feature-scenario-audit — 코드 정독으로 엣지 견고성 판정(Phase 5)

> 정책: 이 스킬이 도는 동안 git 상태 변경 금지 — checkout/switch/branch/commit/stash/push 안 한다. 작업 브랜치 유지. 단독 실행의 커밋 예외는 `_shared/stage-lead.md` «지킬 것» 4 가 정한다.
> 정책: 범위는 부탁받은 기능·이 Phase 만. 새 디바이스·도구·능동 확장 전 보고 후 멈춘다.
> 정책: 자기 작업을 자기가 "됐다" 판정하지 않는다(자평 금지). 검증은 격리 검증자 다수결이고, 라운드마다 몇 명인지는 리비전의 검증 정책 표지가 정한다(아래 3단계). 개발 루프에서는 Codex 를 부르지 않는다(MED·LOW 가 많아도 숨은 HIGH 를 묻지 않는다). 심각도와 고치는 범위는 [검증 규칙 정본](../../agents/isolated-adversarial-verifier.md)의 «심각도와 고치는 범위의 정본» 절을 따른다.

## 경로와 도구

이 스킬은 경로를 하드코딩하지 않는다. 처음 한 번 아래로 묻고, 이후 `<docs>` 같은 자리표시자는 그 출력 값이다.

```bash
DLP="<이 스킬 폴더>/../develop-looping-process/scripts/dlp.py"   # 스킬이 로드된 실제 경로 기준
python3 "$DLP" paths [--feature <feature>]   # key=value 줄. 없는 것은 "(없음)" 이 붙는다
python3 "$DLP" gates                         # 게이트 명령, 한 줄에 하나
```

`<docs>`=`docs` · `<state>`=`state` · `<status>`=`status` · `<specs>`=`specs` · `<impl>`=`impl` · `<qa_cases>`=`qa_cases` ·
`<private>`=`private` · `<feature_root>`=`layout.feature_root` · `<core_root>`=`layout.core_root` · `<test_root>`=`layout.test_root` 이다.
`tool.<이름>`·`ref.<이름>`·`ci.remote` 도 같은 출력에서 읽고, `(없음)` 이 붙은 도구는 그 자리에 적힌 대체 절차를 쓴다.
DS 컴포넌트는 «DS 토스트»·«DS 토글» 처럼 역할 이름으로 적는다. 실제 클래스 이름은 `ref.design_system`(컴포넌트 레지스트리)에서 찾는다.

## 언제

개발 루프에서 한 기능이 **Phase 4(코드리뷰 + 런타임 QA)를 PASS 한 직후**. 인자 = 기능명 하나(`<feature>`). 런타임으로 전수하기 어려운 엣지 — 강제종료 타이밍·딥링크·동시성·재진입·백그라운드 복귀 — 를 **코드 정독으로** 판정한다. 그 가운데 도구로 매번 같게 재현되고 위험이 큰 몇 개는 아래 기기 레인으로도 돌린다. Phase 4 런타임 검증과 상보다(런타임=고신뢰·일부, 정독=광범위·전수). 프로세스 단일 출처 = `ref.process` §7.

정독과 함께 **기기 레인**을 돈다. 엣지 가운데 드묾이 아니고, 처리하지 못했을 때의 결과가 크고, 레포 도구로 매번 같게 재현되는 것만 골라 P4 를 마친 그 빌드에서 실제로 조작해 본다. 아래 «기기 레인» 절이 절차이고, 행을 고르는 기준의 정본은 [`_shared/edge-scope.md`](../_shared/edge-scope.md) «기기 레인» 이다.

## 선행 조건 (들어오기 전)

진행판의 정본은 `<state>` 이고, 읽고 쓰는 것은 `python3 "$DLP"`(아래 `dlp`)뿐이다. `<status>` 는 `dlp render` 가 만드는 생성 뷰라 읽기만 하고 손으로 고치지 않는다. `dlp route` 로 이 기능 트랙을 읽는다.
- **P4 가 완료인지 확인**(route 가 feature-scenario-audit 를 낼 때). 아니면 멈추고 "P4(코드리뷰+런타임 QA) 미완 — feature-runtime-qa 먼저" 라고 알린다.
  예외 하나: 개발 일괄 진행(develop-batch)은 기기를 안 쓰는 정독 감사를 P3·P4 보다 먼저 1라운드 돌릴 수 있다. 그때는
  리뷰 증거·사이클·`set-counts` 만 적고 `set-phase P5 pass` 는 P3·P4 통과 뒤에 적는다(`I-M` 이 순서를 본다). 확정 GAP
  (open_gaps)이 0 보다 크면 route 가 P3·P4 전이라도 feature-gap-fix 를 가리킨다. NEEDS_SIM 만 있으면 P3·P4 가 먼저다.
  이 예외로 먼저 도는 1라운드에는 기기 레인이 들지 않는다. 기기 레인은 그 묶음의 P4 바로 뒤에 돈다(아래 «기기 레인» 2).
- **기기 레인을 돌릴 때는 P4 를 마친 그 head 의 빌드가 기기에 깔려 있어야 한다.** P4 가 쓴 기기와 빌드를 그대로 이어 쓴다. 빌드가 사라졌으면 같은 head 로 다시 굽는다. 다른 head 의 빌드로 돌린 기기 레인 판정은 쓰지 않는다.
- P4 이전(P1~P3)도 완료인지 확인. 순서를 건너뛴 흔적이 있으면 멈추고 보고한다(validate `I-M` 이 순서 역행을 거부한다). 위 예외로 P3·P4 보다 먼저 도는 감사는 P1·P2 완료만 확인한다.
- **직렬 preflight.** 한 브랜치에 active 트랙은 하나뿐이다(validate `I-B`). 같은 브랜치에 다른 active 트랙이 있으면 멈추고 그 기능을 먼저 끝내라고 보고한다.
- 이 기능의 엣지 시나리오 원천이 `<docs>/scenario-matrix.md` 에 있는지 확인. 없으면 Phase 1(1.4)이 빠진 것 — 멈추고 알린다.

조건 미충족이면 **자동 진행하지 말고** 어느 Phase 로 되돌아가야 하는지만 보고한다.

## 절차 (순서 고정)

`ref.process` §7 을 따른다.

1. **대상 엣지 컴파일.** `scenario-matrix.md` 에서 이 기능의 **HIGH-risk 시나리오 + 완전성 비평**(무엇이 빠졌나)을 추린다. 런타임으로 안정 재현 안 되는 것 위주 — 강제종료/콜드스타트·딥링크(`state.extra` null)·동시성·in-flight 이탈·백그라운드 복귀 stale·재인증 세션 정합. 도구로 매번 같게 재현되는 위험 큰 엣지도 빼지 않고 넣는다(그 행은 기기 레인으로도 돈다). Phase 4 에서 이미 런타임으로 확인된 항목은 상보 표시만 남기고 중복 판정하지 않는다. 검증 칸이 `기기 레인` 으로 시작하는 행은 정독 목록에도 넣고, 아래 «기기 레인» 으로도 돌린다(P4 는 이 행을 돌리지 않는다).

2. **적대 코드 정독(격리 에이전트를 정족수만큼, 병렬).** 아래 "## 적대 서브에이전트" 프롬프트로 메인이 Agent 툴로 **선언형 공유 검증자 `isolated-adversarial-verifier`**(subagent_type)를 **한 메시지에 정족수만큼 동시에** 스폰한다(검증 정책 리비전 2명, 옛 리비전 3명). **모델은 둘로 섞는다.** 한 명은 Agent 호출에 `effort: "xhigh"` 만 넘겨 정의대로 Sonnet 으로, 다른 한 명은 `model: "opus"`, `effort: "high"` 를 넘겨 Opus 로 띄운다. 교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 둔다 — 3명 이상인 옛 리비전도 두 모델이 다 들어가게 한다. 정의는 `sonnet`·`xhigh` 이고 호출 인자가 정의를 이긴다. 표 = develop-looping-process «역할별 모델·effort». 각자 같은 엣지 목록을 받아 파일을 정독하고 시나리오마다 판정한다:
   - **HANDLED** — 코드/테스트로 처리됨(근거 파일:라인).
   - **GAP** — 실결함(데이터 손실·중복·오삭제·크래시·조용한 실패).
   - **INTENDED** — 의도된 동작(원본 parity·명세대로).
   - **NEEDS_SIM** — 코드만으론 확정 불가 → 위젯테스트/안전한 sim 경로 필요.
   - **RARE** — 처리가 안 됐지만 도달 조건상 드물고 결과를 되돌릴 수 있는 엣지. 어느 조건(① 무관한 조건 둘 이상 겹침 · ② 사람 손으로 낼 수 없는 타이밍 · ③ 서버·OS 의 계약 위반)에 해당하는지와 QA 원장(`<qa_cases>`. 없으면 «기록 없음») 검색 결과를 근거로 적는다. 결과를 되돌릴 수 없거나(데이터 손실·중복 저장, 계정 삭제·인증·결제, 개인정보 노출, 크래시) 원장에 같은 유형 신고가 있으면 RARE 가 아니라 GAP 이다. 정본 = [`_shared/edge-scope.md`](../_shared/edge-scope.md).
   근거는 **반드시 파일:라인**. 추측·"아마" 금지.

3. **다수결·수렴(§1b).** 검증 정책 리비전(검증 정책 표지 `verify_rule` 이 붙은 리비전)의 라운드 수·종료·3라운드 원인 분석·4라운드 보고·마무리 정리는 [정본](../../agents/isolated-adversarial-verifier.md) «라운드·종료·마무리 정리» 절을 따르고, 진행판에 적는 방법은 develop-looping-process «검증 정책 리비전» 에 있다. 확정 GAP 가운데 HIGH 만 P6 가 닫고, MED·LOW GAP 은 마지막 라운드의 다른 MED·LOW 와 함께 마무리 정리로 다룬다(MED·LOW 엣지 GAP 은 정리 규칙으로). 앞 라운드에만 나온 MED·LOW GAP 은 따로 넘기지 않는다. 다음 라운드 감사가 같은 표를 다시 보므로, 남아 있으면 마지막 라운드에 다시 나온다. 두 리비전에 공통인 것: **동수·불확실은 GAP 기본값**(놓치는 쪽보다 과검출이 안전)이고, 자기 작업의 검증자에 자신을 넣지 않고, Codex 는 부르지 않는다(개발 루프 — 정본 «정족수와 Codex»). 이 단계의 나머지 문장은 옛 리비전(표지 없음)의 규칙이다. 옛 리비전은 독립 검증자 ≥3 다수결이다. **새 발견(새 confirmed GAP) 없는 라운드가 연속 2회**(`STREAK_CONVERGE`)면 수렴 종료 — **단발 1회로 "깨끗" 판정 금지**(꼬리를 놓친다). **라운드 상한 종료**(상시 규칙 «검증은 2~3라운드, HIGH 0 이면 완료»): 2라운드 이상 돌았고 가장 최근 라운드의 HIGH 가 0 이면 연속이 아니어도 닫는다(`ROUND_CLOSE_MIN`). 그 라운드의 MED·LOW 는 확정 GAP 이든 아니든 정본대로 add-deferred 로 넘기고, 확정 HIGH GAP 만 P6 가 닫는다(`open_gaps`). 같은 루프를 3회 돌아도 안 닫히면 자동 반복을 멈추고 사람에게 에스컬레이션(스펙·하네스 문제일 수 있음).

4. **집계(scenario-gaps.md).** confirmed 판정을 `<docs>/scenario-gaps.md` 형식대로 적는다 — §1 기능별 GAP/HANDLED/INTENDED/NEEDS_SIM/RARE 카운트(RARE 는 시나리오·해당 조건·원장 검색 결과를 한 줄씩), 그리고 GAP 은 기능·시나리오·verdict·file:line·근거로. HIGH 는 상세(§3)로 승격. 여러 기능에 반복되는 GAP 은 §2 루트 원인(교차 패턴, A~H)으로 묶어 다음 Phase 6 의 공용 헬퍼 후보로 남긴다. 기기 레인을 돌렸으면 «기기 레인» 절을 더한다. 행마다 `| 시나리오 | 만든 조건과 도구 | 기기 결과(기기 확인 통과 · GAP · 막힘) | 정독 판정 | 최종 판정 | 증거 묶음 |` 한 줄이고, 막힘은 까닭을, 상한으로 자른 행은 표 끝에 한 줄로 적는다. 고른 행이 없었으면 «기기 레인: 해당 없음» 한 줄을 남긴다. §1 카운트는 최종 판정으로 센다.

   검증자 JSON 을 받으면 `python3 .claude/skills/develop-looping-process/scripts/ledger_apply.py tally <A.json> <B.json> --dlp <t> <rev> --phase P5 --out <계획.json>` 으로 센다. `single_vote_defects` 는 근거를 열어 확인하고, 같은 지적의 별칭은 `--same <남길 ID>=<다른 ID>` 로 맞춘다. 기기 레인 결과를 반영해 카운트를 확정하고, `set-counts` 앞에 필요한 리뷰 증거를 넣은 뒤 `ledger_apply.py run <계획.json>` 으로 기록한다. 옛 리비전은 `tally --legacy` 를 쓴다. [스크립트 사용법](../develop-looping-process/references/workflow-scripts.md)

5. **메타 루프(§12).** GAP 을 잡을 때마다 *이 결함을 하네스(lint·템플릿·게이트·스킬)가 막을 수 있었나?* 를 묻는다. 막을 수 있었으면 백로그로 적어 다음 기능엔 자동 차단되게 한다(예: in-flight 이탈 가드 부재 → `BusyPopGuard` 믹스인 + lint). 코드만 고치고 끝내지 않는다.

**기획서 대조**(표시 범위는 정본의 기본값). 엣지 동작을 사용자 결정으로 INTENDED 판정했는데 그 동작이 Figma 에
없거나 Figma 와 다르면, 채팅에 한 줄로 알리고 계획서 «기획서 대조» 절에 줄을 더한다(develop-batch 회차면 회차 폴더의 `spec-diff-<묶음>.md`).
정본 = [`../_shared/spec-diff-marks.md`](../_shared/spec-diff-marks.md).

## 기기 레인

코드 정독은 넓게 보지만 실제로 돌려 보지는 않는다. 기기 레인은 위험이 큰 엣지 몇 개를 P4 와 같은 빌드에서 직접 조작해 그 빈자리를 메운다. 행을 고르는 기준의 정본은 [`_shared/edge-scope.md`](../_shared/edge-scope.md) «기기 레인» 이다. 새 스크립트를 만들지 않고 P4 조작 레인의 장치를 그대로 쓴다.

키와 조작 순서가 정해진 행은 `sim_steps.py` 로 한 번에 실행하고 결과 JSON 과 캡처를 기기 레인 증거로 남긴다. [스크립트 사용법](../develop-looping-process/references/workflow-scripts.md)

1. **행을 고른다.** 세 조건을 모두 만족하는 엣지만 넣는다. 첫째, 드묾이 아니다(edge-scope.md 의 ①②③ 에 걸리지 않음). 둘째, 위험이 크다. 처리하지 못한 결과가 edge-scope.md «드묾이라도 표에 넣는 경우» 첫 목록이나 검증 규칙 정본 HIGH ② 에 든다. 셋째, 레포 도구로 매번 같게 재현된다(edge-scope.md 도구 표). 출발점은 P1 계획서 §QA 와 `scenario-matrix.md` 에서 검증 칸이 `기기 레인` 으로 시작하는 행이다. 정독 라운드가 새로 찾은 엣지나 NEEDS_SIM 으로 판정한 엣지도 세 조건을 만족하면 더한다. 기능마다 다섯 개까지이고(더한 행 포함) 넘치면 위험이 큰 순서로 자른다. 표시가 없는 옛 계획이면 여기서 같은 조건으로 고른다. 이때 P4 가 같은 head 에서 이미 기기로 확인한 행(§QA-P4 의 시나리오 판정)은 고르지 않는다. 고를 행이 없으면 기기 레인을 건너뛴다.
2. **언제 도나.** 기기 레인은 head 마다 한 번 돈다.
   - 단독 실행(`develop-looping-process`): P4 를 마친 그 빌드·그 기기로 P4 바로 뒤에 돈다. 그다음 정독 1라운드를 띄운다. 정독 1라운드가 기기 레인 행을 더했으면 그 행만 같은 빌드로 한 번 더 돈다. P5 는 코드를 바꾸지 않으므로 빌드는 그대로다.
   - 일괄 진행(`develop-batch`): 정독 1라운드는 지금처럼 기기 없이 P3·P4 보다 먼저 돈다. 기기 레인은 `develop-batch` 단계 표의 «기기 직렬» 자리(P3·P4 와 같이 기기 한 대를 묶음마다 차례로 쓴다)에서 그 묶음의 P4 바로 뒤에 돌고, 1라운드가 더한 행도 이때 함께 돈다.
   - P6 로 head 가 바뀌면 그 head 에서 P4 를 다시 돈 뒤 기기 레인도 다시 돈다. 기기에서 실패해 GAP 이 된 행이 고쳐졌는지를 기기로 다시 보는 자리가 여기다. 같은 head 의 정독 2라운드 뒤에는 다시 돌지 않는다.
3. **조작은 P4 조작 레인과 같다.** `feature-runtime-qa` 6.3 «조작 레인» 의 절차를 그대로 따른다. `sim-chunk-author` 가 행을 driving-guide 형식 YAML 로 옮기며 나누고, 오케스트레이터가 YAML 행을 `tool.sim_drive` 로 한 번 돌린다(없으면 6.3 과 같이 MCP 로 직접 몬다). `sim-chunk-author` 가 «기기 직접» 으로 나누는 행(백그라운드·강제 종료·다시 켜기 같은 기기 조작)은 러너가 돌리지 않고, 판정하는 검증자가 `simctl`·`axe` 로 조건을 직접 만들어 몬다. 조건(백그라운드, 강제 종료 뒤 다시 켜기, 딥링크, 서버 오류·지연·빈 데이터, 권한, 생체 인증, 큰 글자)을 만드는 명령은 edge-scope.md 도구 표(프로젝트에 `dev-deploy-qa-report` 스킬이 있으면 그 `references/repro-toolbox.md` 도)에 있는 것만 쓰고, 시작 상태를 세우는 명령은 러너의 `--reset-cmd` 에 잇는다. 증거 묶음은 `<docs>/<feature>-p5/r<N>/` 에 둔다. 기기는 하나이고 한 번에 한 명이다(`feature-runtime-qa` «적대 서브에이전트» 의 ⛔).
4. **판정은 `runtime-qa-verifier` 가 한다.** 정족수만큼 한 명씩 차례로 띄운다. 정족수는 검증 정책 리비전 2명, 옛 리비전 3명이고, `set-review-min` 기록이 있으면 그 값이다. «기기 직접» 행이 있으면 한 명이 끝날 때마다 P4 와 같이 앱을 지우고 같은 빌드를 다시 깐다. effort 는 정의 값(high)이고 호출 인자로 덮지 않는다. 교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 둔다: 한 명은 정의대로 Sonnet, 다른 한 명은 Agent 호출에 `model: "opus"` 를 넘겨 Opus 로 띄운다. 프롬프트는 아래 «기기 레인 검증자» 다. 추가 조작 요청(`extra_drive`)은 `runtime-qa-verifier` «추가 조작 요청» 대로 요청한 검증자에게만 결과를 준다.
5. **판정을 합친다.**
   - 행의 기기 결과가 PASS 이려면 검증자 모두가 PASS 여야 한다. 하나라도 FAIL 이면 FAIL 이다(동수·불확실은 결함). 나머지(PASS 와 BLOCKED 가 섞이거나 모두 BLOCKED)는 막힘이다.
   - 한 행은 정독 판정과 기기 결과를 합친 최종 판정 하나로 한 번만 센다. §1 카운트, `add-cycle`, `set-counts` 모두 같다.
   - FAIL 은 확정 GAP 이다. 정독 판정이 HANDLED 나 INTENDED 였어도 GAP 으로 바꾼다. 기기에서 본 실패가 정독보다 앞선다. HIGH 면 P6(`feature-gap-fix`)가 다른 GAP 과 같이 닫고, MED·LOW 면 마무리 정리로 보낸다(아래 «고치는 범위»).
   - PASS 는 «기기 레인» 표에 «기기 확인 통과» 로 적고, 정독 판정은 그대로 둔다. 정독이 GAP 으로 확정한 행은 기기에서 통과해도 GAP 이다. 기기 조작이 그 실패 경로를 지나지 않았을 수 있기 때문이다.
   - 막힘은 결함으로 세지 않지만 HANDLED 로 올리지도 않는다. 정독이 GAP 으로 확정한 행은 GAP 그대로이고, 그 밖의 행은 NEEDS_SIM 으로 남겨 P6 가 위젯·상태 주입 시험으로 닫는다. «불확실은 결함 기본값» 원칙을 따르기 위해서다. 막힌 까닭(조건을 못 만듦, 키 없음, 기기 오류)은 표에 적는다.
   - 고른 행의 절반 이상이 막히면 P5 결과(`scenario-gaps.md` 기기 레인 절과 완료 보고)에 «기기 레인 막힘 n/m» 을 적는다. 오케스트레이터는 그 줄을 사용자 보고에 올린다.
6. **NEEDS_SIM 과의 관계.** NEEDS_SIM 은 «코드만으론 확정할 수 없어 위젯 시험이나 안전한 sim 경로가 필요하다» 는 판정이다. 세 조건을 만족하는 NEEDS_SIM 은 P6 로 넘기기 전에 기기 레인이 먼저 확정한다. 기기 결과가 PASS 면 HANDLED 로 바꾸고 근거에 «기기 확인» 과 증거 묶음 경로를 적는다. FAIL 이면 GAP 이고, 막힘이면 NEEDS_SIM 그대로다. 세 조건을 만족하지 않는 NEEDS_SIM(타이밍에 기대는 것, 파괴적 조작이 필요한 것)과 상한으로 잘린 NEEDS_SIM 은 지금처럼 P6 가 위젯·상태 주입 시험으로 확정한다. `set-counts --needs-sim` 에는 기기 레인을 거친 뒤 남은 수를 적는다.
7. **진행판에 적는 법.** 새 dlp 명령은 없다. 기기 레인 판정은 그 head 의 P5 집계에 합친다.
   - 아직 적지 않은 P5 라운드가 있으면(단독 실행의 정독 1라운드, 일괄 진행의 정독 2라운드) 그 라운드의 `add-cycle --phase P5` 에 함께 센다. 기기 레인의 FAIL 은 심각도대로 `--high`·`--medium`·`--low` 에 넣는다. 검증 정책 리비전이면 `--verifier-count` 에 정독 검증자 수를 적는다. `--gaps` 는 적지 않는다(MED·LOW GAP 도 마무리 정리 대상이라 정리에서 빼지 않는다). 옛 리비전은 `--gaps`·`--verifier-count` 를 받지 않는다. 그 뒤 `set-counts` 를 적는다.
   - P5 검증이 이미 끝나 라운드를 더 열 수 없으면(일괄 진행에서 1라운드로 마친 경우. dlp 가 새 라운드를 거부한다) 사이클은 적지 않는다. 기기 레인의 HIGH FAIL 수만큼 `set-counts --open-gaps` 를 늘린다. 라운드가 닫혀 마무리 정리에 넣을 수 없는 MED·LOW FAIL 은 `dlp add-deferred` 로 적고 완료 보고와 PR 본문의 «남은 것» 에 올린다(놓치지 않게). 그리고 기기 레인으로 확정한 NEEDS_SIM 만큼 `--needs-sim` 을 줄인다. FAIL 이 없고 바뀐 NEEDS_SIM 도 없으면 진행판에는 적지 않고 `scenario-gaps.md` 에만 남긴다.

**기기 레인 검증자** 프롬프트(코드블록 그대로 채워서 스폰. 꺾쇠 자리는 `dlp paths` 값으로 채운다):

```
너는 feature-scenario-audit 기기 레인의 격리 검증자다. 대상 기능 = <feature>, head = <sha>.
자기 작업이 아니므로 봐주지 말고 결함을 찾는다. 판단 근거는 실제 빌드의 관측(캡처·로그)과 파일:라인뿐, 추정 금지.

READ: <specs>/<feature>.md, <_shared/edge-scope.md 절대경로> «기기 레인»,
      증거 묶음 <docs>/<feature>-p5/r<N>/ 의 result.json·캡처·log_alerts.

행(엣지마다 id · 분류(YAML / 기기 직접, sim-chunk-author 의 rows.md 대로) · Given-When-Then · 만든 조건과 도구 · 기대 관측):
<기기 레인 행 N개, 다섯 이하>

YAML 행은 증거로 판정한다. ALL_STEPS_OK 는 판정이 아니다. 캡처를 직접 열어 보고,
조건(백그라운드·강제 종료·딥링크·서버 오류 등)이 실제로 걸렸는지부터 확인하라.
«기기 직접» 행만 네가 실제 빌드에서 몬다. 조건은 simctl·axe 로 직접 만들고,
화면 조작은 marionette 우선 → ios-simulator 다. 기기 상태를 바꿨으면 되돌린다.
증거로 판단할 수 없으면 표 대신 `extra_drive:` 다음 줄부터 driving-guide 형식 YAML 을 내라(한 번).
계정 삭제 최종 제출·결제처럼 되돌릴 수 없는 조작은 누르지 마라.

판정(행마다 하나):
- PASS    : 조건이 걸렸고 기대 관측대로다. 근거 = 캡처·로그 경로와 본 것.
- FAIL    : 조건이 걸렸는데 기대와 다르다(데이터 손실·중복·크래시·막힘·조용한 실패). 근거 + 조작→잘못된 결과.
- BLOCKED : 조건을 만들지 못해 판정할 수 없다(도구 실패·키 없음·기기 오류). 까닭.
확실하지 않으면 FAIL 이다. 다른 검증자 결과는 보지 마라.

출력은 JSON 배열만:
[{"scenario_id","result"(PASS|FAIL|BLOCKED),"evidence"("경로 · 본 것"),
  "failure_path"(FAIL 이면 조작→잘못된 결과),"severity"(high|med|low|null. PASS·BLOCKED 는 null)}]
severity 의 high 는 isolated-adversarial-verifier 정의의 «심각도와 고치는 범위의 정본» 의 HIGH 둘이다.
```

## 산출물 / 핸드오프

- **집계** → `<docs>/scenario-gaps.md`(기능별 카운트 + GAP 상세 + 루트 원인 + NEEDS_SIM 목록 + 기기 레인 절). GAP 판정 근거는 파일:라인, 기기 레인 판정 근거는 증거 묶음 경로다.
- **메타 루프(§12) 기록.** 잡은 GAP 마다 `harness_feedback: none|lint|template|gate|skill` 한 줄을 scenario-gaps.md 에 남긴다(하네스가 막을 수 있었나 — §12 표의 빈 칸이 백로그).
- **진행판 기록** → `dlp` 뮤테이션(status.md 는 생성 뷰라 손으로 고치지 않는다):
  - **검증 정책 리비전**은 라운드마다 `dlp add-cycle <t> <rev> --phase P5 --high <n> --medium <n> --low <n> --verifier-count <격리 검증자 수>` 를 적고(`--gaps` 는 적지 않는다)(`--root-theme` 는 아래와 같다), 리뷰 증거는 아래와 같이 적는다. 최근 HIGH 0 으로 검증을 마치면(1라운드 종료 표지가 없으면 2라운드 이상) `set-phase P5 pass` 를 적는다. 마지막 라운드의 MED·LOW 는 확정 GAP 이든 아니든 P3~P5 를 모두 마친 뒤 마무리 정리(`dlp add-triage … --phase P5`)에서 다룬다. `--clean-streak`·`--round` 는 이 리비전의 수렴 판정에 쓰이지 않는다.
  - (옛 리비전) 라운드마다 `dlp add-evidence <t> <rev> review --phase P5 --verdict SOUND --verifier-count <격리 검증자 수> --head-commit <sha>` 를 적고 `dlp set-phase <t> <rev> P5 wip|pass --clean-streak <n> --round <n>` 로 상태를 적는다. **P5 pass** 는 새 confirmed GAP 이 없는 라운드가 `STREAK_CONVERGE`(2) 연속일 때, 또는 `--round` 가 `ROUND_CLOSE_MIN`(2) 이상이고 그 라운드를 `dlp add-cycle <t> <rev> --phase P5 --high 0 --medium <n> --low <n>` 으로 적었을 때다(route 가 강제 — 가장 최근 P5 사이클의 high 가 정수 0 이어야 한다).
  - **근본 원인 이름.** confirmed GAP 이 있으면 그 라운드의 `add-cycle` 에 `--root-theme <원인 이름>` 을 붙인다(원인이 여럿이면 반복). 검증자 출력의 `root_cause_theme` 을 모아 짧은 이름 하나로 정하고, 같은 원인이면 라운드가 바뀌어도 같은 이름을 쓴다. 같은 이름이 두 라운드에 나오면 route 가 국소 패치 대신 재설계를 안내한다. 재설계(`--redesign` 증거)를 마친 원인에서 새로 나온 **LOW** GAP 은 `dlp add-deferred <t> <rev> --desc "low: <무엇>" --reason followup` 으로 미루고 `open_gaps` 에 넣지 않는다. HIGH 는 그대로 센다. MED·LOW GAP 은 처음부터 `open_gaps` 에 넣지 않는다(검증 규칙 정본 «고치는 범위»).
  - **`dlp set-counts <t> <rev> --open-gaps <confirmed HIGH GAP 개수> --needs-sim <NEEDS_SIM 개수>`.** `open_gaps` 에는 HIGH GAP 만 세고, 기기 레인의 HIGH FAIL 도 든다. MED·LOW GAP 은 넣지 않는다(아래 «고치는 범위»). INTENDED/HANDLED/RARE 와 위의 미룬 LOW 는 넣지 않는다. `needs_sim` 은 기기 레인을 거친 뒤 남은 수다. 이 카운트는 P5 전용이고, P5 리뷰 증거가 먼저 있어야 받아 준다.
  - **`needs_sim` 은 별도 병기가 아니라 완료를 막는 blocking count 다.** NEEDS_SIM 은 §1b "불확실은 결함 기본값"에 해당하니, 위젯/상태주입 테스트로 HANDLED/INTENDED/GAP 확정 전엔 이 기능을 완료로 넘기지 않는다. 기기 레인이 먼저 확정한 행은 여기서 빠진다(HANDLED · 기기 확인 · 증거 묶음, 위 «기기 레인» 6). 기기 레인에서 막힌 행은 NEEDS_SIM 으로 센다.
  - 다음 액션은 `dlp route` 가 정한다:
    - `open_gaps > 0` **또는** `needs_sim > 0` → **feature-gap-fix**(Phase 6). gap-fix 가 HIGH GAP 은 고치고 NEEDS_SIM 은 위젯/상태주입 테스트로 확정한다.
    - `open_gaps == 0` **그리고** `needs_sim == 0` → P6 는 필요 없다. `dlp set-phase <t> <rev> P6 skip --skip-reason derived` 로 기록한다(pass 로 적지 않는다. counts 가 0/0 이 아니면 validate 가 이 skip 을 거부한다 — `I-P6`). 그 뒤 완료는 route 가 판정한다.

## 강제 / 금지 (가드)

- **자평 금지.** 내가 짚은 판정은 표 한 칸일 뿐 — confirmed 는 독립 검증자 다수결로만. 자기 작업 검증자에 자신 불포함.
- **동수·불확실 = GAP.** 애매하면 HANDLED 로 올리지 말고 GAP 으로 내린다(과검출이 안전). RARE 도 같다 — 검증자 모두가 RARE 라고 해야 RARE 이고, 도달 조건이 애매하면 흔함으로 보아 GAP 이다.
- **에이전트 산출 jsonl 직접 tail 금지**(컨텍스트 폭주). 결과는 아래 구조화 스키마·요약으로만 받는다.
- **근거 없는 판정 금지.** 모든 verdict 는 파일:라인. 코드를 안 읽고 매트릭스만 보고 판정하지 않는다.
- **단발 수렴 금지.** "한 번 돌려 깨끗" 은 수렴 아님. 검증 정책 리비전은 정본대로 돈다 — 1라운드 종료 표지가 있으면 1라운드 HIGH 0 으로 마치고, 없으면 1·2라운드를 반드시 돈다. 옛 리비전은 새 발견 없는 라운드 2연속이거나, 2라운드 이상 돌고 가장 최근 라운드의 HIGH 가 0 이어야 한다(라운드 상한 종료 — 그 라운드를 `dlp add-cycle --high 0` 으로 적어야 인정된다).
- **git 무변경.** 이 Phase 는 읽기·문서 집계만. 기기 레인은 기기를 조작하지만 코드·git 은 그대로다. 코드 수정은 Phase 6(feature-gap-fix)의 일이다 — 여기서 고치지 않는다.
- **파괴적 시나리오는 실행하지 않는다**(계정 삭제 제출 등) — 코드 정독 + 위젯테스트(NEEDS_SIM)로만 본다. 기기 레인에서도 최종 제출 직전까지만 조작한다.
- **기기 레인은 고른 행만, 기능마다 다섯까지.** 타이밍에 기대는 엣지와 드문 엣지는 넣지 않는다. 기기는 한 대이고, 여러 대를 띄워 병렬로 돌리지 않는다.
- **없는 스킬·없는 경로 호출 금지.** 실재 스킬은 정의된 것만.

## 적대 서브에이전트

메인이 Agent 툴로 **선언형 공유 검증자 `isolated-adversarial-verifier`(subagent_type)를 정족수만큼(검증 정책 리비전 2명, 옛 리비전 3명 이상) 한 메시지에 병렬** 스폰한다(서로·내 결과 비공개). 모델·effort 는 위 2단계대로다(교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 둔다: 한 명 이상은 정의대로 Sonnet xhigh, 한 명 이상은 `model: "opus"` 로 Opus high. 3명 이상인 옛 리비전도 같다). 그 에이전트 파일([`isolated-adversarial-verifier.md`](../../agents/isolated-adversarial-verifier.md))엔 **불변 행동만**(격리·자평금지·불확실=결함·file:line 근거·읽기전용) 담겨 있고, **Phase 고유 판정기준은 아래 task 프롬프트로 넘긴다** — 시나리오 목록·HANDLED/GAP/INTENDED/NEEDS_SIM 스키마·출력 JSON 은 이 스킬이 소유한다(Codex 는 표로 세지 않는다). task 프롬프트의 규칙(근거 file:line·애매하면 GAP 등)은 에이전트 불변식과 겹쳐도 그대로 둬 강조한다.

```
너는 feature-scenario-audit 의 독립 시나리오 검증자다. 대상 기능 = <feature>.
아래 엣지 시나리오 목록(scenario-matrix.md 발췌)을 각각, 코드를 직접 정독해 판정하라.

읽을 코드: <feature_root>/<feature>/ 전체(cubit·state·repository·provider·ui·module) +
연관 core(세션/라이프사이클/라우팅) + <test_root>/feature/<feature>/. Read/Grep 만 쓴다. 코드·git 무변경.

엣지 목록:
<HIGH-risk + 완전성 비평 시나리오 N개 — 각 id·Given-When-Then>

판정(시나리오마다 하나):
- HANDLED   : 코드/테스트로 처리됨.        근거 file:line 필수.
- GAP       : 실결함(데이터 손실·중복·오삭제·크래시·조용한 실패). 근거 file:line + 실패 경로 서술.
- INTENDED  : 의도된 동작(원본 parity·명세대로). 근거 file:line.
- NEEDS_SIM : 코드만으론 확정 불가 → 위젯테스트/안전한 sim 필요. 왜 불가한지.
- RARE      : 처리 안 됐지만 드물고 결과를 되돌릴 수 있다. 근거 = 해당 조건(① 무관한 조건 둘 이상이 겹쳐야 한다 ·
              ② 사람 손으로 낼 수 없는 타이밍이 필요하다 · ③ 서버·OS 가 계약을 어겨야 한다) + <qa_cases>/ 에서(없으면 «기록 없음»)
              같은 유형 신고를 검색한 결과. 데이터 손실·중복 저장, 계정 삭제·인증·결제, 개인정보 노출, 크래시로 이어지면 RARE 가 아니라 GAP 이다.
              신고가 있으면 GAP 이다. 조건이 애매하면 GAP 이다.

규칙: 근거는 반드시 file:line. 추측·"아마"·매트릭스만 보고 판정 금지 — 실제 코드를 읽어라.
처리 코드가 없다는 이유로 GAP 을 내면 evidence 에 찾아본 검색식과 결과 수를 함께 적어라. «없다» 는 판정은 그 화면의 파일만 보고 내리지 마라.
이 프로젝트에서 같은 상태를 대신 처리할 수 있는 층(상위 위젯, 믹스인, 라우터, core)을 각각 검색한 결과까지 evidence 에 적은 경우에만 «없다» 고 적어라.
HANDLED 를 낼 때는 그 상태에 닿는 진입로(버튼·딥링크·푸시·복귀·재시도)를 검색해 evidence 에 모두 적어라. 그 처리를 거치지 않는 진입로가
하나라도 있으면 HANDLED 가 아니다(위 RARE·INTENDED 기준에 들면 그 판정, 아니면 GAP).
애매하면 HANDLED 로 올리지 말고 GAP 으로 내려라(과검출이 안전).
완전성 비평도 하라 — 목록에 없지만 이 코드가 빠뜨린 엣지가 보이면 GAP 으로 추가. 새로 찾은 엣지도 위 RARE 기준으로 먼저 거른다
(<_shared/edge-scope.md 절대경로>).

출력은 JSON 배열만:
[{"scenario_id","verdict"(HANDLED|GAP|INTENDED|NEEDS_SIM|RARE),
  "evidence"("file:line 요약"),"failure_path"(GAP 이면 입력→잘못된 결과),
  "root_cause_theme"(교차 패턴 A~H 에 해당하면 그 기호, 아니면 이 기능 안에서 원인을 가리키는 짧은 이름 — 예 "pager-ledger-order".
                     GAP 이 아니면 null),"severity"(high|med|low|null. RARE·HANDLED·INTENDED 는 null)}]
severity 의 high 는 isolated-adversarial-verifier 정의의 «심각도와 고치는 범위의 정본» 의 HIGH 둘이다.
같은 점·인사말·서술 산문 금지. JSON 배열 하나만.
```

**다수결 규칙** — 종합자가 검증자들의 JSON 을 시나리오별로 병합·`agree_count` 집계:
- 과반이 같은 verdict → **confirmed**. 검증자가 2명이면 한 명만 GAP 이라고 해도 동수라서 GAP 이다.
- RARE 는 검증자 모두가 RARE 일 때만 confirmed 다. 하나라도 GAP 이면 GAP 이다(드문 엣지로 진짜 결함이 빠져나가지 않게).
- **고치는 범위(MED·LOW 엣지 GAP 은 정리 규칙으로).** confirmed GAP 가운데 HIGH 만 `open_gaps` 에 세고 P6 가 닫는다. MED·LOW GAP 은 `scenario-gaps.md` 에 GAP 으로 남기되 `open_gaps` 에 세지 않는다. 검증 정책 리비전은 마무리 정리(`dlp add-triage … --phase P5`)에서 종합 등급 LOW 만 고치고 나머지는 보고서로 보내고, 옛 리비전은 `add-deferred` 로 미룬다.
- confirmed RARE 는 그 라운드 `add-cycle` 의 `--high`·`--medium`·`--low` 와 `--gaps` 에 세지 않는다. 그래서 마무리 정리 대상도 아니다.
- 판정이 갈리면(예: 2 GAP · 1 HANDLED) 다수결, **동수·불확실은 GAP**.
- GAP↔HANDLED 충돌은 보수적으로 GAP 쪽을 채택하고 file:line 을 재대조해 사실 확인.
- 한 명만 짚은 GAP 은 그 file:line 을 직접 열어 사실이면 채택, 아니면 기각(노이즈 한 줄 기록).
- **세기와 적기는 스크립트로.** 검증자 JSON 을 파일로 받아 `python3 .claude/skills/develop-looping-process/scripts/ledger_apply.py tally <A.json> <B.json> --dlp <t> <rev> --phase P5 --out <계획.json>` 로 센다. 위 다수결(동수=GAP·RARE 만장일치·심각도 최댓값)을 그대로 적용하고, HIGH·MED·LOW 수와 `add-cycle`·`set-counts`(HIGH GAP 만) 명령을 낸다. 결과의 `single_vote_defects` 는 위 줄대로 file:line 을 열어 확인하고, 검증자가 같은 새 엣지에 다른 이름을 붙였으면 `--same <남길 id>=<다른 id>` 로 합쳐 다시 센다. 계획 JSON 에 리뷰 증거 줄을 더한 뒤 `ledger_apply.py run <계획.json>` 으로 적는다(사본에서 먼저 돌려 하나라도 거부되면 진짜 진행판은 건드리지 않는다).
- **수렴** = 검증 정책 리비전은 위 3단계(정본 «라운드·종료·마무리 정리»)를 따른다. 옛 리비전은 confirmed 세트에 새 항목이 안 붙는 라운드 2연속, 또는 2라운드 이상 돌고 가장 최근 라운드의 HIGH 가 0(라운드 상한 종료. 이때 MED·LOW 는 `add-deferred` 로 넘긴다). 옛 리비전은 3회 안 닫히면, 검증 정책 리비전은 3라운드 HIGH(원인 분석)·4라운드 HIGH(사용자 보고)에서 사람에게 올린다 — 그때(그리고 INTENDED 냐 GAP 이냐를 사람이 정해야 할 때) 물음은 [결정 페이지](../_shared/decision-page.md) 로 올린다. 시나리오가 보이는 화면 캡처가 있으면 그 위에 핀으로, 코드에만 있는 엣지는 「화면에 자리가 없는 것」 묶음으로. 선택지마다 결과 한 줄, 추천안 하나에 `기본`, 답은 `db_list` 결과를 결정 페이지 §5 의 읽는 법(프로젝트에 `tool.decision_page` 가 있으면 그 `read` 로, 없으면 손으로)으로 읽어 `scenario-gaps.md` 에 판정 근거로 적는다.

한국어 집계 문서는 `korean-writing` 규칙으로 쓴다(길면 `korean-writer` 에이전트에 재료를 넘긴다).
