---
name: feature-runtime-qa
description: "Phase 4 — 구현 끝난 기능을 실빌드 sim 에서 코드리뷰와 QA 시나리오로 격리 검증한다. 'QA 리뷰', '실빌드로 시나리오 돌려줘', 'Phase 4'. 픽셀은 visual-verify. Phase 4 — 구현 끝난 기능을 실빌드 sim(MCP)에 올려 코드리뷰(레이어·에러계약·DS·계측)+QA checklist+QA 시나리오 런타임을 한 단계에서 격리 다수결로 적대 검증한다. Figma 픽셀대조(visual-verify·Phase 3)도, 코드정독 엣지감사(feature-scenario-audit·Phase 5)도, 순수 diff 버그헌팅도 아닌 '실행 검증'이 이 스킬만의 지점이다. 트리거 — 'QA 리뷰', '코드리뷰+시뮬 검증', '실빌드로 체크리스트/시나리오 돌려줘', '구현 끝났으니 QA 검증 단계 진행', 'marionette 로 런타임 확인', 'Phase 4'. '리뷰'라는 말을 안 붙여도 구현 완료 기능을 sim 으로 실행 검증하려 하거나 develop-looping-process 가 P4 로 라우팅하면 이 스킬을 쓴다."
---

# /feature-runtime-qa — 코드·DS·계측 리뷰 + QA checklist/시나리오 런타임 적대 검증 (Phase 4)

시작할 때 [QA 루프 호출·인계 규칙](../_shared/qa-loop-cost.md)을 읽고 해당 단계에 적용한다.

> 정책: 이 스킬이 도는 동안 git 상태 변경 금지 — checkout/switch/branch/commit/stash/push 안 한다. 작업 브랜치 유지. 단독 실행의 커밋 예외는 `_shared/stage-lead.md` «지킬 것» 4 가 정한다.
> 정책: 범위는 부탁받은 기능·이 Phase 만. 새 디바이스·도구·능동 확장 전 보고 후 멈춘다.
> 정책: 자기 작업을 자기가 "됐다" 판정하지 않는다(자평 금지). 검증은 격리 검증자 다수결이고, 라운드마다 몇 명인지는 리비전의 검증 정책 표지가 정한다(아래 «수렴/정족수»). 개발 루프에서는 Codex 를 부르지 않는다(MED·LOW 가 많아도 숨은 HIGH 를 묻지 않는다). 심각도와 고치는 범위는 [검증 규칙 정본](../../agents/isolated-adversarial-verifier.md)의 «심각도와 고치는 범위의 정본» 절을 따른다.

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

- Phase 2(feature-implement) 로 구현이 끝난 기능을 실제로 빌드해 검증할 때.
- develop-looping-process 가 진행판을 읽어 P4 로 라우팅했을 때. 단독 호출도 가능하되 선행 조건을 먼저 본다.
- 입력: 대상 기능명. 근거 = `<specs>/<feature>.md`(승인된 State/Cubit API), 1.4 QA checklist/시나리오(feature-plan 산출), `<docs>/scenario-matrix.md`(시나리오 형식).

## 선행 조건 (들어오기 전)

1. 진행판의 정본은 `<state>` 이고, 읽고 쓰는 것은 `python3 "$DLP"`(아래 `dlp`)뿐이다. `<status>` 는 `dlp render` 가 만드는 생성 뷰라 읽기만 하고 손으로 고치지 않는다. `dlp route` 로 이 기능 트랙을 읽는다.
2. **P2 완료(두 절반 pass + 최신 P2 gate `GREEN@head`) 그리고 P3 완료여야** 들어온다. route 가 `feature-runtime-qa` 를 낼 때다. Phase 3(visual-verify)을 건너뛰고 오면 안 된다(§5→§6 순서). P2 진입 자체가 승인(Phase 1 스펙 승인) 전제였다.
2b. **직렬 preflight.** 한 브랜치에 active 트랙은 하나뿐이다(validate `I-B`). 같은 브랜치에 다른 active 트랙이 있으면 멈추고 그 기능을 먼저 끝내라고 보고한다.
3. **visual-verify 는 진행판을 모르는 스킬이라 스스로 기록하지 않는다** — Phase 3 를 태운 뒤 P3 결과를 기록하는 건 오케스트레이터 `develop-looping-process`(또는 visual-verify 를 돌린 사람)의 몫이다. 단독 호출인데 P3 가 기록돼 있지 않고 visual-verify 를 실제로 돌린 흔적(캡처·diff md·검증자 판정)이 있으면, 그 흔적으로 `dlp add-evidence … review --phase P3 --verdict SOUND --verifier-count <n> --head-commit <sha>` 와 `dlp set-phase … P3 pass --clean-streak <n>`(옛 리비전) 를 보정 기록하고 진행한다. 검증 정책 리비전은 `--clean-streak` 대신 라운드마다 `dlp add-cycle … --phase P3 … --verifier-count <n>` 을 보정 기록한다(develop-looping-process «검증 정책 리비전»). 정족수 리뷰 증거가 없으면 validate 가 P3 pass 를 거부한다(`I-Q`). 흔적이 없으면 멈추고 "visual-verify(Phase 3) 먼저" 라고 알린다.
4. 어느 조건이든 미충족이면 멈추고 알린다: "P4 는 P2 완료(gate GREEN@head) + P3 완료 뒤. 지금 route = <결과> — 빠진 Phase 먼저." 트랙이 없으면 develop-looping-process 로 올리라고 알린다.
5. 앞 단계에서 사용자가 허락한 기기는 다시 묻지 않고 쓴다(`ref.worktree_lifecycle` «사용자가 허락한 기기»).

## 절차 (순서 고정)

먼저 READ: `ref.process` §6(Phase 4) · `ref.app_rules`(기본 `AGENTS.md` — Architecture invariants · Error contract · Do NOT/DS-first) · [`../visual-verify/SKILL.md`](../visual-verify/SKILL.md)(적대·다수결·MCP 사용 패턴 템플릿). Skim: `<docs>/scenario-matrix.md` 상단(시나리오 형식) · `ref.sim_exclusions`(제외 기준. 없으면 아래 «제외 기준 분리» 의 세 가지로 가른다).

`ref.process` §6 대로 셋을 **한 단계에서** 적대 검증한다.

### 6.1 코드 리뷰 (격리 에이전트 적대)

대상 = 이 기능 diff. 아래 세 축을 **각 검증자가 모두** 본다(축을 쪼개 한 명에게 하나씩 나눠 주지 않는다 — 나눠 주면 항목별 검증자가 1명뿐이라 §1b 의 "항목별 다수결"이 성립하지 않는다).

- (a) **레이어 경계·에러 계약** — `ui` 가 cubit state 만 보는지(repository/provider/apimanager import 없음), 각 층이 한 단계 아래만 호출, `DioException→AppError` 가 ApiManager 에만, repository 가 `ApiResult<T>` 로 래핑, cubit 재진입 가드·실패 시 이전 데이터 보존.
- (b) **UI 의 design system 준수** — raw 색/타이포 없이 토큰만(`context.appColors`/`context.typography`), 프리미티브가 DS 컴포넌트로 구현되고 재발명 없음(`SnackBar`→DS 토스트/`Switch`→DS 토글/`AlertDialog`→DS 다이얼로그 등, `ref.design_system` 대조), 자산 `Assets.*`/`AppIcons.*`, `ui/` 치수는 `ref.app_rules` 의 두 갈래(padding·margin·위젯 사이 간격은 절대값, 그 밖의 크기·폰트·반경은 `.w`·`.sp`·`.r`, 화면 높이에 비례해야 하는 값만 `.h`).
- (c) **계측 격리·네이밍** — `firebase_analytics` import 가 `<core_root>/telemetry/` 밖에 없는지, cubit 이 `AnalyticsService.track` 만, `qa_<feature>_<action>` 키·i18n 키 규칙(`error.*`/`<feature>.*`/`common.*`), 새 `GoRoute` 에 `name:`.

### 6.2 QA checklist 실행

1.4 checklist(feature-plan 산출)를 **실제 빌드한 sim** 에서 한 줄씩 조작해 통과/실패를 기록한다. 항목마다 조작→관찰→판정을 남긴다. 통과/실패만 적고 추정 금지. 승인 스펙의 `(기기)` 조건(`ac_trace` 표지 리비전)은 테스트 대조에서 빠졌으니 여기서 ID 마다 판정한다. checklist 에 빠진 `(기기)` 조건이 있으면 그 자체를 결함으로 적는다([`../_shared/ac-trace.md`](../_shared/ac-trace.md)).

**저장·수정·삭제 항목은 두 번 본다.** 그 값을 보여 주는 다른 화면(홈·목록·상세·마이 등)을 코드에서 찾아 항목에 적는다.
① 조작 직후 당겨서 새로 고치지 않고 그 화면들로 가서 새 값인지 본다(화면끼리 상태가 안 맞는 결함). ② 앱을 완전히 껐다 켜고(`simctl terminate` 뒤 `launch`)
같은 화면들을 본다(화면에만 바뀌고 저장되지 않은 결함). 조작한 화면의 성공 토스트만으로 통과를 적지 않는다.
서버 응답을 고정 규칙(목 서버나 응답을 바꿔 끼우는 도구)으로 갈아끼운 항목은 다시 켜면 옛 값이 오는 것이 정상일 수 있다. ②는 값이 실제로 남는 곳(dev 서버·기기 저장)에서만 판정하고, 그럴 수 없으면 «② 해당 없음» 과 이유를 적는다. 되돌릴 수 없는 조작은 아래 «파괴적 시나리오» 규칙을 따른다.

### 6.3 QA 시나리오 런타임 (MCP 실빌드)

서버가 만드는 응답(채팅 응답 따위)을 그리는 화면이 대상이면 목 대본만으로 판정하지 않는다. 서버 실측 응답으로 한 번 더 돌린다
(프로젝트에 `server-response-mock` 스킬이 있으면 그 규칙으로, 없으면 실측 응답을 그대로 목 데이터로 넣는다). 목 대본과 실측 응답에서 화면이 갈리면 그 차이가 발견이다.

1.4 시나리오대로 실제 빌드해 동작을 확인한다. 검증 칸이 `기기 레인` 으로 시작하는 엣지 행은 여기서 돌리지 않는다. P5(`feature-scenario-audit` «기기 레인»)가 P4 바로 뒤에 같은 빌드·같은 기기로 이어서 돌린다. 같은 행을 두 번 몰지 않기 위해서다.

**조작 레인.** 6.2 checklist 와 6.3 시나리오의 조작은 검증자마다 반복하지 않고 라운드마다 한 번만
한다. 행을 `ref.scripted_sim_verify` 의 `driving-guide.md`
형식 YAML 로 옮기고(손일 — 조작 계획 담당 에이전트, `subagent_type: "sim-chunk-author"`, 정의 값 Sonnet medium), «YAML / 기기 직접 / 테스트 대체» 로 나눈 뒤
YAML 행을 `tool.sim_drive` 로 돌린다(없으면 오케스트레이터가 ios-simulator / marionette MCP 로 행을 직접 몰고 같은 꼴의 증거 묶음 — 행별 결과·캡처·로그 경고 — 을 남긴다).
증거 묶음은 `<docs>/<feature>-p4/r<N>/` 에 둔다. 아래 «적대 서브에이전트» 의 검증자는
이 묶음과 diff 를 판정하고, «기기 직접» 행만 직접 몬다. 직접 몰 때 도구는 성격에 맞게 고른다.

키와 조작 순서가 정해진 행은 `sim_steps.py` 로 한 번에 실행할 수 있다. 결과 JSON 과 실패 캡처를 증거 묶음에 넣고, 판정에 필요한 로그는 기기 도구로 채운다. [스크립트 사용법](../develop-looping-process/references/workflow-scripts.md)

- **ios-simulator MCP** — 좌표 탭·스와이프·스크린샷·요소조회 = 블랙박스 관찰. Xcode 27 맥북에서는 탭·스와이프가 idb_companion 1.7.8 을
  먼저 띄워야 되고(옛 1.1.8 이 붙어 있으면 rc 성공인데 입력이 버려진다), 탭 뒤에는 rc 가 아니라 qa 키·스크린샷으로 확인한다.
  준비와 실측 = [`sim-input-xcode27.md`](../_shared/sim-input-xcode27.md).
- **dart MCP** — `flutter run`/hot_reload/위젯트리·런타임에러·로그 = 내부 관찰·테스트 구동.
- **marionette MCP** — `ValueKey`(`qa_*`)로 탭·입력·스크롤·핫리로드 = 결정적 조작(가장 선호). `--dart-define=QA_MODE=true` 로 띄운
  빌드에서만 붙는다(디버그 빌드라도 QA_MODE 가 없으면 연결 실패).
  ⚠ **텍스트로 직접 탭은 렌더 문자열을 바꾸는 DS 텍스트 위젯 화면에서 깨진다** — 예를 들어 긴 문구에
  어절 joiner(U+2060)를 넣는 위젯이면 렌더 문자열이 원문과 다르다(`semanticsLabel` 은 원문이지만 텍스트 매칭은 렌더
  문자열을 본다). 긴 라벨은 `qa_*` key 나 좌표로 탭할 것.
- **강제종료·백그라운드 lifecycle** — `simctl`(terminate/launch, Device→Home). MCP 로 흉내내지 말 것. Xcode 27 에는 Simulator.app 이 없어
  Device→Home 메뉴가 없다 — 백그라운드로 보내기는 `axe button home --udid <UDID>`(`../_shared/sim-input-xcode27.md`).

### 6.4 리빌드 범위

시나리오의 핵심 조작 구간(끌기·키보드·애니메이션·스크롤)마다 앱의 리빌드 집계 확장(이름·호출법은 `ref.rebuild_measure`. 그 문서나 확장이 없으면 6.4 를 건너뛰고 보고에 «리빌드 측정 없음» 한 줄을 남긴다)으로 리빌드 수를 잰다. 한 구간의 다시 그려진 수(`rebuilt`, 새로 만들어진 엘리먼트 제외)가 문턱 300회(임시값) 이상이면 조사 대상이고, 같은 구간을 profile 빌드(실기)에서 다시 재서 프레임 끊김이 함께 보이면 HIGH 로 올린다(정본의 HIGH ② «정상 동작이 되지 않는다» 로 본다). 호출법·응답·문턱 = `ref.rebuild_measure`.

### 판정

격리 다수결(§1b, 정족수는 아래 «수렴/정족수»)로 가른다. Codex 는 부르지 않는다(개발 루프 — 정본 «정족수와 Codex»). 한쪽만 짚은 항목은 재확인 — 대개 진짜 결함이다. 검증 정책 리비전은 가장 최근 라운드의 HIGH 가 0 일 때 마치고(1라운드 종료 표지가 있으면 1라운드부터, 없으면 2라운드 이상), 마지막 라운드의 MED·LOW 만 마무리 정리로 다룬다(아래 «수렴/정족수»). 옛 리비전은 HIGH 가 0 이면 PASS 이고 Phase 5 로 가며, MED·LOW 는 고치지 않고 defer 로 적는다(정본 «옛 규칙»). HIGH 가 있으면 HIGH 만 고친 뒤 **6.1 부터 다시**(6.3 만 재실행 금지 — 코드가 바뀌었으니 경계 재검).

### 수렴/정족수 (`ref.process` §1b)

- **검증 정책 리비전(검증 정책 표지 `verify_rule` 이 붙은 리비전).** 라운드 수·종료·3라운드 원인 분석·4라운드 보고·마무리 정리는 [정본](../../agents/isolated-adversarial-verifier.md) «라운드·종료·마무리 정리» 절을 따른다. 라운드마다 격리 검증자 2명이고, `set-review-min` 기록이 있으면 그 값이다. 진행판에 적는 방법은 develop-looping-process «검증 정책 리비전» 에 있다. P4 도 P3·P5 와 같이 가장 최근 라운드 HIGH 0 이어야 마친다(1라운드 종료 표지가 있으면 1라운드부터, 없으면 2라운드 이상).
- **옛 리비전(표지 없음).** 아래 세 줄은 예전 그대로다.
  - 정족수 = 독립 검증자 **≥3 다수결**(`dlp.py` 의 `REVIEW_MIN`), 동수·불확실은 **"결함" 기본값**. 자기 작업 검증자에 자신 불포함.
  - 통과 = 정족수 라운드에서 **HIGH 가 0** 이다. P4 에는 연속 조건이 없다. `dlp.py` 의 P4 완료 판정은 pass 와 SOUND 리뷰 증거만 본다. 연속 조건 `STREAK_CONVERGE` 는 P3·P5 에만 걸린다.
  - 에스컬레이션 = 같은 결함이 **`ESCALATE_ROUND`(3)회** 안 닫히면 자동반복 멈추고 사람에게(스펙·하네스 문제일 수 있음).

**기획서 대조**. 실빌드 QA 중 사용자가 화면·문구·동작을 Figma 와 다르게 바꾸라고 하면 그 자리에서 채팅에
한 줄로 알리고 계획서 «기획서 대조» 절에 «기획서와 다름»(Figma 에 없으면 «기획서에 없음») 줄을 더한다. 검증자에게는 그 절을 함께 주고,
구현이 Figma 와 다른데 그 절에 줄이 없는 곳을 지적하게 한다. 사용자 결정 원문이 없는 차이는 결함이다. develop-batch 회차면 계획서 대신
회차 폴더의 `spec-diff-<묶음>.md` 에 더한다. 정본 = [`../_shared/spec-diff-marks.md`](../_shared/spec-diff-marks.md).

## 산출물 / 핸드오프

- QA 리뷰 결과(리뷰 지적·checklist 통과표·시나리오 판정)는 **대상 기능 문서의 고정 섹션 `<docs>/<feature>.md` §QA-P4 에 append** 한다(이게 §10 산출물 지도가 요구하는 "검증 기록 md" — 내구성 있는 위치). 새 독립 report 파일을 남발하지 않되, 기록은 반드시 이 섹션에 남긴다(채팅 보고만으로 끝내지 않는다).
- **메타 루프(§12) 기록.** 잡은 결함마다 `harness_feedback: none|lint|template|gate|skill` 한 줄을 §QA-P4 에 남긴다(하네스가 막을 수 있었나). 누락 시 handoff 하지 않는다.
- 한국어 산출물(문서 append·보고)은 `korean-writing` 규칙으로 쓴다.
- **진행판 기록**(`dlp` 뮤테이션 — status.md 는 생성 뷰라 손으로 고치지 않는다):
  - 같은 항목 ID 의 검증표 JSON 을 받으면 `python3 .claude/skills/develop-looping-process/scripts/ledger_apply.py tally <A.json> <B.json> --dlp <t> <rev> --phase P4 --out <계획.json>` 으로 센다(다수결로 HIGH·MED·LOW 를 세고 `add-cycle` 줄을 만든다). 한 표뿐인 지적을 재확인하고 리뷰 증거를 계획에 더한 뒤 `ledger_apply.py run <계획.json>` 으로 한 번에 기록한다. 옛 리비전에는 `tally --legacy` 를 붙인다. [스크립트 사용법](../develop-looping-process/references/workflow-scripts.md)
  - **검증 정책 리비전**이면 라운드마다 `dlp add-cycle <t> <rev> --phase P4 --high <n> --medium <n> --low <n> --verifier-count <격리 검증자 수>` 를 적는다. 최근 HIGH 0 으로 검증을 마치면(1라운드 종료 표지가 없으면 2라운드 이상) 리뷰 증거와 `set-phase P4 pass` 를 적는다. 마지막 라운드의 MED·LOW 는 P3~P5 를 모두 마친 뒤 마무리 정리(`dlp add-triage … --phase P4`)에서 다룬다. 3라운드 HIGH STOP 과 원인 분석(`ack-analysis`)은 develop-looping-process «검증 정책 리비전» 을 따른다. 아래 add-deferred 문장은 옛 리비전에만 해당한다.
  - (옛 리비전) P4 pass 는 **HIGH 가 0 일 때만** 적는다. MED·LOW 는 고치지 않고 `dlp add-deferred <t> <rev> --desc "medium: <무엇이 남았나>" --reason followup`(LOW 면 `low: …`) 으로 적는다(정본 — 전부 고치게 하면 고치는 동안 새 지적이 생겨 루프가 끝나지 않는다). 순서는 `dlp add-evidence <t> <rev> review --phase P4 --verdict SOUND --verifier-count <격리 검증자 수> --head-commit <sha>` 다음에 `dlp set-phase <t> <rev> P4 pass` 다. 리뷰 증거 없이 pass 를 적으면 validate 가 거부한다(`I-Q`). 정족수는 `--verifier-count` 로 적고, `--codex` 로 채우지 않는다.
  - HIGH 가 남으면 `dlp set-phase <t> <rev> P4 wip` 로 두고 HIGH 를 고친 뒤 6.1 부터 재검한다. 되돌리지 말고 상태 그대로 두고 보고. 고쳐서 코드가 바뀌면 리뷰 증거의 `--head-commit` 도 바뀐 head 로 적는다. 완료 판정은 P2 게이트와 P3~P5 리뷰가 같은 head 를 가리켜야 통과한다(`dlp.py` R3).
    ⚠️ 그래서 HIGH 를 고쳐 head 가 바뀌면, 끝에 최종 head 로 P2 게이트를 다시 적어야 한다(라우터가 «R3/R12» 로 알린다). 도구는 그 순간 P3~P6 의 pass 와 counts 를 되돌린다. 그러면 최종 head 에서 P3(시각 대조)부터 다시 통과시켜야 트랙이 닫힌다(도구 동작이다). 게이트는 늘 `--carry-p3` 로 적는다. 바뀐 파일이 전부 화면과 무관한 경로(기능의 cubit·repository·provider·model·analytics, `<f>_module.dart`, 시험, 문서, 하네스)면 P3 통과만 이어받고, 아니면 도구가 이유를 출력하고 평소처럼 되돌린다. P4 는 이어받지 않는다. 절차는 develop-looping-process «완료 직전 — head 를 묶는다».
  - 라운드마다 `dlp add-cycle <t> <rev> --phase P4 --high <n> --medium <n> --low <n> --resolved <n> --remaining <n>`(그 심각도 발견이 없으면 0 을 적는다. `--found` 는 생략하면 셋의 합), 게이트 결과는 `dlp add-evidence <t> <rev> gate --phase P4 --result GREEN|RED --head-commit <sha>`. 옛 리비전의 P4 브레이크는 `--round` 를 안 적어도 이 사이클 수로 3을 넘기면 STOP 한다(develop-looping-process «에스컬레이션»). 검증 정책 리비전은 `--verifier-count` 가 필수이고 STOP 은 정책의 3·4라운드 규칙이 낸다.
  - **`set-counts`(`open_gaps`·`needs_sim`)는 건드리지 않는다** — 이 둘은 Phase 5(feature-scenario-audit) 전용이다. P4 잔여를 여기 적으면 P5 가 덮어써 사라진다.
  - 다음 액션은 `dlp route` 가 정한다(P4 가 끝나면 **`feature-scenario-audit`**, Phase 5). 기기 레인 행이 있으면 P4 를 마친 빌드와 기기를 그대로 두고 넘긴다. P5 기기 레인이 그 빌드로 돈다.

## 강제 / 금지 (가드)

- **자평 금지** — 검증자에 자신을 넣지 않는다. 6.1/6.2/6.3 판정은 전부 격리 에이전트 다수결이다(개발 루프라 Codex 는 부르지 않는다).
- **파괴적 시나리오는 sim/MCP 에서 실행 금지** — 계정 삭제·결제 같은 되돌릴 수 없는 서버 동작의 최종 제출은 런타임으로 태우지 말고 **위젯/cubit 테스트로 대체** 검증. 최종 제출 직전까지만 sim 으로 확인.
- **webview 화면**(의견·문의 외부 링크 등)은 Figma 정합·DS 대조 **대상 아님** — 진입/이탈만 확인.
- **제외 기준 분리**(`ref.sim_exclusions`): 데이터 차이·환경 차이·의도된 staging 차이는 결함이 아니다. 결함(코드/DS/계약 위반)과 섞지 말고 별도로 표기. **단 사용자 명시 요청 미반영은 이 제외 버킷에 넣을 수 없다** — 결함(High)으로 남기고 ⛔BLOCK 으로 사용자에게 올린다(`ref.app_rules`(기본 `AGENTS.md`)의 명시 요청 계약 — 사용자가 콕 집어 지시한 값·동작은 에이전트 판단보다 우선하고, 어긋나 보이면 혼자 바꾸지 말고 ⛔BLOCK 으로 물어 답을 받은 뒤 진행한다). 현재 턴/기능의 명시 요청 목록(fix-requests 불릿)을 checklist 실행 전 만들어 각 항목을 실제 빌드에서 PASS/FAIL 판정하고, 하나라도 FAIL 이면 완료 금지. **그 ⛔ 는 [결정 페이지](../_shared/decision-page.md) 로 올린다** — FAIL 을 관측한 실빌드 캡처 위에 그 위젯 자리(`rois.json` 실측 bbox → 퍼센트)로 핀을 꽂고 선택지마다 결과 한 줄·추천안 하나에 `기본`. 답은 `db_list` 결과를 결정 페이지 §5 의 읽는 법(프로젝트에 `tool.decision_page` 가 있으면 그 `read` 로, 없으면 손으로)으로 읽고, 올 때까지 이 Phase 는 완료가 아니다.
- **보고는 검증과 제안을 가른다.** 6.x 판정 표에는 관측·근거·심각도·판정만 쓴다. 고치는 방법과 개선 의견(메타 루프의 하네스 제안 포함)은 «제안» 절에 따로 쓰고, 사용자가 하라고 답하기 전에는 수정·결정 목록에 넣지 않는다(`ref.app_rules` «검증 결과와 제안을 섞어 보고하지 않는다»(사람에게 내는 글에서 관측한 결과와 고치자는 의견을 다른 절로 가른다)).
- git 상태 불변(작업 브랜치 유지). 코드 수정은 6.x 실패 시 최소로만 하고, 커밋은 하지 않는다(커밋은 이후 Phase/`/pr`).
- 계측 신규/변경이 필요하면 직접 심지 말고 `/ga4-instrument` 로. Figma 실측이 필요하면 `/figma-sync`.
- **메타 루프(§12)**: 결함을 잡으면 코드만 고치고 끝내지 말고 "lint·템플릿·게이트·스킬이 막을 수 있었나" 묻는다. 가능하면 하네스에 추가해 다음 기능엔 자동 차단되게 하고, 그 제안을 보고에 남긴다.

## 적대 서브에이전트

메인 에이전트가 **Agent 툴로** **선언형 `runtime-qa-verifier`(subagent_type) 격리 검증자를 정족수만큼**(검증 정책 리비전 2명, 옛 리비전 3명 이상) **한 명씩 차례로** 스폰한다(각자 독립 컨텍스트, 서로 결과 안 봄 — 그래서 동시에 안 띄워도 독립성은 그대로다). 교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 둔다: 한 명은 정의대로 Sonnet high, 다른 한 명은 Agent 호출에 `model: "opus"` 를 넘겨 Opus high 로 띄운다. 3명 이상인 옛 리비전도 두 모델이 다 들어가게 한다.

> **⛔ 시뮬을 여러 대 띄워 병렬로 돌리지 마라.** 검증자마다 기기를 하나씩 주면
> 그 수만큼 CoreSimulator·앱 프로세스·Dart VM 이 동시에 뜬다 — 게이트가 겹쳐 돌 때와 **같은 종류의
> 마비**가 온다(실측: load average 186 · `flutter analyze` 한 번 30분). 반대로 셋이 **같은 기기 하나**를 동시에 조작하면
> 서로의 상태를 밟아 그 라운드가 통째로 무효다.
> 규칙은 하나다 — **기기 하나 · 한 번에 한 명 · 사이에 상태를 지운다.** 라운드 사이에 메인
> 에이전트가 직접:
> ```bash
> # <bundle_id> = dlp paths 의 bundle_id. 미설정이면 추측하지 말고 멈춘다
> xcrun simctl terminate <UDID> <bundle_id> 2>/dev/null || true
> xcrun simctl uninstall  <UDID> <bundle_id> 2>/dev/null || true   # 앱 데이터까지
> # 같은 빌드 산출물을 다시 설치하고 전제조건(로그인·시드)을 세운 뒤 다음 한 명을 스폰
> ```
> 지우는 건 **상태뿐이고 코드는 그대로**라 «같은 빌드를 봤다» 는 유지된다. 앞 검증자의 결과를
> 다음 검증자에게 **보여주지 마라** — 직렬이면 쉬워지는데, 그 순간 다수결이 아니라 복사본이 된다.
> ⚠️ `qa-*` 나 다른 워크트리 이름이 붙은 기기는 남의 것이다 — 건드리지 말고, 내가 만든 것만 정리한다.
 각 검증자는 세 축 a/b/c 를 **모두** 본다(축을 나눠 주지 않는다). 위 «기기 하나 · 한 번에 한 명» 규칙은 이제 «기기 직접» 행에만 걸린다 — YAML 행의 조작은 6.3 의 조작 레인이 이미 한 번 했다. 검증자가 증거로 판단할 수 없는 것을 찾으면 `extra_drive` 로 추가 조작을 한 번 요청하고, 오케스트레이터가 돌려 그 검증자에게만 결과를 준다(`runtime-qa-verifier` «추가 조작 요청»). 이 에이전트는 P5·P6 의 읽기전용 `isolated-adversarial-verifier` 와 달리 **sim/MCP 로 실빌드를 구동할 수 있다**(Edit/Write 차단 — 코드 안 고침, 드라이버 툴은 ToolSearch 로 로드). 그 에이전트 파일([`runtime-qa-verifier.md`](../../agents/runtime-qa-verifier.md))엔 **불변 행동 + 런타임 구동 능력만** 담기고, **세 축 기준·1.4 checklist·시나리오·출력 스키마는 아래 task 프롬프트로** 넘긴다 — 그건 이 스킬이 소유한다. Codex 는 부르지 않는다. 개발 루프라 MED·LOW 가 많아도 «숨은 HIGH» 를 묻지 않는다(정본 «정족수와 Codex»).

검증자 프롬프트(코드블록 그대로 채워서 스폰. 꺾쇠 자리는 `dlp paths` 값으로 채우고, `(없음)` 인 문서는 줄째 뺀다):

```
너는 이 프로젝트의 격리 QA 검증자다. 대상 기능 = <feature>, 브랜치 <작업 브랜치>.
자기 작업이 아니므로 봐주지 말고 결함을 찾는다. 판단 근거는 실제 파일·실제 빌드뿐, 추정 금지.

READ: <ref.app_rules>(Architecture invariants · Error contract · Do NOT/DS-first),
      <ref.process> §6,
      <specs>/<feature>.md, <ref.design_system>,
      대상 기능 diff(<feature_root>/<feature>/** + 관련 라우트/모듈).

검증 축 — a·b·c 를 전부 본다(나눠 받지 않는다):
  (a) 레이어 경계·에러계약: ui→cubit state 만, 한 단계 아래만 호출, DioException→AppError 는 ApiManager 만,
      repository=ApiResult<T> 래핑, cubit 재진입 가드·실패 시 이전 데이터 보존.
  (b) DS 준수: ui 에 raw 색/타이포 없음(토큰만), 프리미티브가 DS 컴포넌트(component_registry)로 구현·재발명 없음,
      자산 Assets.*/AppIcons.*, 치수는 ref.app_rules 두 갈래(padding·margin·간격은 절대값, 그 밖은 .w/.sp/.r, 화면 높이 비례만 .h).
  (c) 계측·네이밍: firebase_analytics 는 core/telemetry 만, cubit 은 AnalyticsService.track 만,
      qa_<feature>_<action>·i18n 키 규칙, 새 GoRoute 에 name:.

실행 검증도 한다. 조작은 조작 레인이 이미 했다 — 증거 묶음 <feature>-p4/r<N>/ 의 result.json·캡처·log_alerts 를 읽어라:
  1.4 QA checklist/시나리오를 한 줄씩 조작→관찰→판정. YAML 행은 그 증거로 판정하고(ALL_STEPS_OK 는 판정이 아니다 —
  캡처를 직접 열어 봐라), «기기 직접» 행만 네가 실제 빌드에서 몬다(marionette 우선 → ios-simulator → dart MCP).
  증거로 판단할 수 없는 것이 있으면 표 대신 `extra_drive:` 다음 줄부터 driving-guide 형식 YAML 을 내라(한 번).
  결과 경로를 받은 뒤 최종 표를 낸다. 파괴적 시나리오(계정 삭제·결제 최종 제출 등)는
  실행하지 말고 "위젯/cubit 테스트로 대체 검증 필요"로 표기. webview 화면은 정합 대상 아님.
  데이터/환경/의도된 staging 차이는 결함 아님 — 결함과 분리해 적어라.
  단 **사용자 명시 요청 미반영은 결함(High)** — staging 으로 강등 금지, 별도 필드로 보고(원 요청 목록을 입력으로 받아 항목별 반영 여부 판정).
  리빌드 범위: 핵심 조작 구간마다 marionette call_custom_extension 으로 리빌드 집계 확장(<ref.rebuild_measure> 의 이름, action=start → 조작 →
  action=stop)을 불러 rebuilt·created 를 표에 적는다. overThreshold=true(rebuilt 기준)면 조사 대상이고 profile 실기 끊김이 함께면 HIGH(②)
  (<ref.rebuild_measure>).
  알림·딥링크·표면 탭은 **도착한 뒤 그 화면의 결과**(상태·정산 로그)까지 본다 — 이동 로그만 보고 PASS 금지
  (이동은 됐는데 도착하자마자 그 화면의 진행 상태가 풀리는 결함은 이동만 봐서는 놓친다).

출력(표): [항목 | 위반규칙(파일:라인) | 재현/근거 | 심각도 HIGH/MED/LOW | PASS|FAIL].
심각도는 isolated-adversarial-verifier 정의의 «심각도와 고치는 범위의 정본» 의 정의대로 적는다(HIGH 는 넷뿐이다).
확실치 않으면 FAIL 기본값. 다른 검증자 결과는 보지 마라.
```

다수결 규칙:

- 항목별로 검증자 판정을 모아 **정족수 이상 가운데 다수** 를 채택한다. 동수·불확실은 **결함(FAIL)**. 검증자가 2명이면 한 명만 결함이라고 해도 결함이다.
- 한 검증자만 짚은 항목은 버리지 말고 **재확인** — 경험상 진짜 결함인 경우가 많다.
- 종료·MED·LOW 처리·에스컬레이션은 위 «수렴/정족수» 를 따른다. 검증 정책 리비전은 정본의 라운드 규칙과 마무리 정리이고, 옛 리비전은 HIGH 0 인 정족수 라운드에서 PASS, MED·LOW 는 defer, 같은 결함이 `ESCALATE_ROUND`(3)회 미해결이면 사람에게 에스컬레이션이다.

## gotchas — 시뮬 생체인증

- **시뮬 생체인증(Face ID/Touch ID)은 자동화된다 — 손으로 메뉴 누르지 마라.** 앱이 띄우는 생체인증 프롬프트가
  뜨면 세션이 거기서 멈추는데, 아래 한 줄로 통과·실패를 골라 보낼 수 있다.

  ```bash
  # 등록은 1회만 — Features > Face ID > Enrolled (AppleScript 로도 됨. Simulator.app 이 있는 Xcode 에서만 — Xcode 27 에는 없다)
  osascript -e 'tell application "System Events" to tell process "Simulator" \
    to click menu item "Enrolled" of menu 1 of menu item "Face ID" of menu 1 \
    of menu bar item "Features" of menu bar 1'

  xcrun simctl spawn <UDID> notifyutil -p com.apple.BiometricKit_Sim.pearl.match     # 얼굴 일치
  xcrun simctl spawn <UDID> notifyutil -p com.apple.BiometricKit_Sim.pearl.nomatch   # 불일치
  #   Touch ID 기기는 pearl → fingerTouch. 메뉴 단축키는 ⌥⌘M / ⌥⌘N.
  ```

  ⚠ **Enrolled 를 켜야 `getAvailableBiometrics()` 가 종류를 돌려준다** — 안 켜면 `BiometricKind.none`
  이라 생체 종류에 따라 달라지는 라벨과 아이콘이 기본값으로 뜬다(그게 결함처럼 보인다).
  생체 **없는** 기기 경로를 테스트하려면 반대로 Enrolled 를 꺼라.
