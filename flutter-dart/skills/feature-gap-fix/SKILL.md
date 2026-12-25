---
name: feature-gap-fix
description: "Phase 6 — scenario-audit 가 찾은 GAP·NEEDS_SIM 을 고쳐 닫는다(찾기는 feature-scenario-audit). '이 기능 갭 고쳐줘', 'GAP 수정', 'Phase 6'. Phase 6 — Phase 5(scenario-audit)가 이미 찾아둔 시나리오 GAP·NEEDS_SIM 을 실제로 닫는 단계다(갭을 새로 찾는 게 아니라 고치는 쪽 — 찾기·판정은 feature-scenario-audit): 루트 원인으로 묶어 고치고, 버그마다 회귀 테스트로 경로를 잠그고, NEEDS_SIM 은 위젯/상태주입 테스트로 HANDLED·INTENDED·GAP 재분류한 뒤, 적대 재검증 다수결로 닫힘을 확인한다. 트리거 — '이 기능 갭 고쳐줘', 'GAP 수정', 'scenario-gaps 닫아줘', 'needs_sim 확정해 닫기', '회귀 테스트 붙여 갭 닫기', 'Phase 6' 라고만 해도(기능명 안 대도) 이 스킬을 쓴다."
---

# /feature-gap-fix — GAP 루트원인 수정 + 회귀 테스트 + 적대 재검증(닫힘 확인)

> 정책: 이 스킬이 도는 동안 git 상태 변경 금지 — checkout/switch/branch/commit/stash/push 안 한다. 작업 브랜치 유지. 예외는 둘이다. develop-batch 워커의 «배치 모드»(자기 브랜치에 커밋만 — ↓ «배치 모드»)와, 단독 실행의 커밋·게이트용 push(↓ «단계 담당», 누가 무엇을 커밋하나 = `_shared/stage-lead.md` «지킬 것» 4).
> 정책: 범위는 부탁받은 기능·이 Phase 만. 새 디바이스·도구·능동 확장 전 보고 후 멈춘다.
> 정책: 자기 작업을 자기가 "됐다" 판정하지 않는다(자평 금지). 검증은 격리 검증자 다수결이고, 검증자 수는 그 리비전의 정족수다(검증 정책 리비전은 2명, 옛 리비전은 3명). 개발 루프에서는 Codex 를 부르지 않는다(MED·LOW 가 많아도 숨은 HIGH 를 묻지 않는다). 심각도와 고치는 범위는 [검증 규칙 정본](../../agents/isolated-adversarial-verifier.md)의 «심각도와 고치는 범위의 정본» 절을 따른다.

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

## 단계 담당 — 단독 실행의 1~4 와 6 은 `build-lead` 가 한다

단독 실행에서 본 세션은 갭을 직접 고치지 않고 **P6 담당 [`build-lead`](../../agents/build-lead.md)(Sonnet high) 1명**을 새로 띄워 맡긴다.
P2 담당을 이어 쓰지 않는다. 넘기고 돌려받는 형식과 지킬 것의 정본은
[`_shared/stage-lead.md`](../_shared/stage-lead.md) 다.

- 본 세션이 하는 일: «선행 조건» 의 진행판(재진입이면 정본 «담당이 멈추거나 다시 필요할 때» 의 순서부터), 작업 트리를 깨끗하게 하고 in 파일 쓰기(확정
  GAP 과 NEEDS_SIM 표, **재설계 대상**, 원본 앱 읽기 경로), 담당 띄우기, 결과 JSON 받기, push 와 게이트(7단계), 5단계 적대 재검증, 8단계와
  `scenario-gaps.md`·fix-plan 갱신, 진행판 기록(`fixes`·`redesign` 에서 옮긴다. 재설계 증거와 `add-deferred` 도), 2·3단계에서 나온 질문의 결정 페이지.
- 담당이 하는 일: 절차 1~4 와 6. 재설계 대상은 1단계의 재설계 순서를 먼저 따른다. 회귀 테스트는 담당이 `regression-test-author` 에게 맡겨도 된다
  (기대 결과와 재현 조건이 고정된 `red`는 Agent 호출에 `model: "sonnet"`, `effort: "high"`; 그 밖의 red와 커밋 후 `prove`는 `model: "opus"`, `effort: "high"`). 지금 브랜치에 작게 커밋한다.
- 재검증에 남은 것이나 게이트 빨강은 새 in 파일에 적어 **새 담당**을 띄운다.
- 고장 넣기 검사(변이)는 커밋한 뒤 고친 GAP 의 네 결과만 한 바퀴 한다. P2 에서 넣어 본 고장은 다시 넣지 않고 그 기능의 시험 전체가 초록인 것으로 대신한다
  (정본 «고장 넣기 검사는 한 바퀴만»). 본 세션은 다시 돌리지 않는다.
- 배치 모드에서는 이 절을 쓰지 않는다. 묶음 워커가 담당이다.

RED 인계에는 부모가 이미 확인한 기존 테스트 경로·fixture 또는 fake 이름·그 테스트만 실행하는 명령을 포함한다. 기준 HEAD에서 존재하는 항목만 주고, 모르는 칸은 미확인으로 둔다. 인계문을 채우려고 부모가 별도 탐색을 되풀이하지 않는다. 작성자는 경로가 오래됐거나 기대 동작에 맞지 않으면 필요한 범위만 탐색한다. 독립 판정용 verify pack에는 이 인계를 넣지 않는다.

## 언제

- Phase 5(`/feature-scenario-audit`)가 `scenario-gaps.md` 에 이 기능의 GAP(실결함) **또는 NEEDS_SIM**(코드만으론 확정 못 한 잠재 결함)을 남겼고, 그걸 닫으라고 지시받았을 때.
- 입력 = 대상 기능 이름 + `scenario-gaps.md` 의 HIGH GAP 행 **+ NEEDS_SIM 목록**. INTENDED·HANDLED 는 대상 아님. **NEEDS_SIM 은 대상이다** — 위젯/상태주입 테스트로 실제 동작을 확정해 HANDLED(회귀 테스트로 잠금)/INTENDED/GAP 중 하나로 재분류한다(불확실을 그대로 두고 완료하지 않는다). P5 기기 레인이 먼저 확정한 행은 대상에서 빠진다(HANDLED · 기기 확인 · 증거 묶음). 기기 레인에서 막힌 행은 NEEDS_SIM 으로 넘어오므로 지금처럼 위젯·상태 주입 시험으로 닫는다. 기기 레인에서 실패해 GAP 이 된 행은 `scenario-gaps.md` «기기 레인» 절의 증거 묶음 경로를 함께 받고, 회귀 테스트는 그 조작을 위젯·cubit 시험으로 옮겨 잠근다. 고친 head 에서 P4 와 P5 기기 레인이 다시 돌며 기기로도 다시 본다.
- 마스터 프로세스 = `ref.process` §8(Phase 6). 실행 세부 = `<docs>/scenario-gaps-fix-plan.md`(없으면 이 파일의 절차만 따른다).

## 선행 조건 (들어오기 전)

진행판의 정본은 `<state>` 이고, 읽고 쓰는 것은 `python3 "$DLP"`(아래 `dlp`)뿐이다. `<status>` 는 `dlp render` 가 만드는 생성 뷰라 읽기만 하고 손으로 고치지 않는다. `dlp route` 로 이 기능 트랙을 읽는다.
- 직전 Phase(P5 = `feature-scenario-audit`)가 완료여야 진입. 아니면 멈추고 "P5 미완 — 먼저 /feature-scenario-audit" 로 알린다.
- **`open_gaps` 와 `needs_sim` 둘 다 0 이면** 닫을 게 없다 — 멈추고 P6 를 `dlp set-phase <t> <rev> P6 skip --skip-reason derived` 로 기록한다(실행 안 함, 건너뜀. pass 로 적지 않는다). 둘 중 하나라도 >0 이면 이 스킬이 그걸 닫고, 다 닫은 뒤에만 P6 pass.
- **직렬 preflight.** 한 브랜치에 active 트랙은 하나뿐이다(validate `I-B`). 같은 브랜치에 다른 active 트랙이 있으면 멈추고 그 기능을 먼저 끝내라고 보고한다.
- 트랙이 없으면 오케스트레이터 `/develop-looping-process` 가 아직 안 돈 것 — 멈추고 알린다(여기서 만들지 않는다).

## 배치 모드 — develop-batch 워커로 돌 때

`develop-batch` 가 이 스킬을 묶음 담당 워커([`develop-batch-worker.md`](../../agents/develop-batch-worker.md))에게 맡기면, 워커 spec 의
«단계 : P6(갭 수정 — 배치 모드)» 가 표지다. 이 절이 이 파일의 다른 절과 부딪히면 이 절이 이긴다. 나머지 절차(루트 원인으로
묶기·우선순위·회귀 테스트 RED→GREEN·메타 루프)는 그대로다.

| 단독 실행 | 배치 모드 |
|---|---|
| «선행 조건» 의 진행판 읽기와 route·counts 확인을 이 스킬이 한다 | 하지 않는다. 오케스트레이터가 회차 트리 진행판에서 P5 결과(리뷰 증거·counts)를 확인하고, 확정 GAP 을 고정(`round.py p6-gaps`)한 뒤 파동을 열었다. 워커 트리의 진행판은 낡은 사본이라 읽지도 쓰지도 않는다 |
| 입력은 scenario-gaps.md 의 GAP 행과 NEEDS_SIM 목록이다 | 입력은 spec 의 «확정 GAP» 표다. NEEDS_SIM 은 배치 P6 이 받지 않는다(오케스트레이터가 P4·P5 에서 먼저 확정한다) |
| git 상태를 바꾸지 않는다 | **자기 브랜치에 커밋한다.** GAP 마다 회귀 테스트 커밋과 수정 커밋을 두고, 한 커밋에 두 GAP 의 수정을 섞지 않는다. merge·rebase·cherry-pick·reset·checkout·switch·stash·push·`commit --amend` 는 금지다 |
| 2단계 parity 판정과 3단계의 큰 변경 승인을 결정 페이지로 올린다 | 결정 페이지를 내지 않는다. 사람 판단이 필요한 GAP 은 결과의 `questions` 에 ⛔ 로 담아 `blocked` 로 돌려준다. 승인 산출물(스펙·계획서·ROI 계약)은 고치지 않는다 |
| 5단계 적대 재검증(격리 검증자, 정족수만큼)을 이 스킬이 돌린다 | 하지 않는다. 오케스트레이터가 게이트 뒤 P5 재감사로 한다 |
| 7단계에서 게이트를 걸고 진행판에 counts·P6 을 적는다 | 하지 않는다. 테스트 파일 하나나 `flutter test <test_root>/feature/<f>/` 까지만 돌리고, 결과 JSON(워커 정의 «P6»)의 `fixes`·`red`·`tests` 에 남긴다 |
| 1단계 재설계를 마치면 `dlp add-evidence … --phase P6 --theme --redesign` 을 적는다 | 적지 않는다. spec 의 «재설계 대상» 을 원인부터 고치고 결과 notes 에 «재설계: <원인> — <무엇을 바꿨나>» 를 남긴다. 재설계 증거와 LOW 미룸(`add-deferred`)은 오케스트레이터가 진행판에 적는다 |
| scenario-gaps.md·scenario-gaps-fix-plan.md 를 고친다 | 고치지 않는다(여러 워커가 같은 공용 문서를 쓰게 된다). GAP 마다 어떻게 고쳤는지는 결과의 notes 에 적고, 오케스트레이터가 파동을 닫은 뒤 옮긴다 |

기획서 대조 줄도 배치 모드에서는 계획서에 쓰지 않고 결과 notes 에 남긴다(아래 «기획서 대조»).

쓸 수 있는 경로는 spec 의 «쓸 수 있는 경로»(owns·shared·영수증 자리)뿐이다. 오케스트레이터가 파동을 닫을 때 GAP 마다 커밋과
회귀 테스트(HEAD 에 있는 `<test_root>/…_test.dart`, `@Tags(['regression'])`, 그 GAP 의 커밋이 건드린 파일)를 기계로 본다.

## 절차 (순서 고정)

`ref.process` §8 + `scenario-gaps-fix-plan.md` §2~§3(있으면)을 그대로 따른다. 단 그 계획서의 검증 구성(«격리 에이전트 2~3 + codex»)은
옛 구성이다. 검증자 수와 고치는 범위는 아래 «적대 서브에이전트» 절과 [정본](../../agents/isolated-adversarial-verifier.md)을 따르고,
개발 루프라 Codex 는 부르지 않는다(정본 «정족수와 Codex»).

1. **묶기(루트 원인).** `scenario-gaps.md` 의 GAP 을 증상이 아니라 루트 원인으로 군집한다. 같은 원인이 여러 기능에 반복되면(예: 로딩 중 pop, resume 미갱신) 화면마다 고치지 말고 공용 헬퍼·믹스인 한 번으로 — `BusyPopGuard`/`ResumeRefreshMixin` 류(fix-plan §3 루트원인표). 이게 §12 메타 루프의 산물이다.
   **같은 원인이 두 번째 라운드에 다시 나오면(route 가 «같은 근본 원인» 을 안내한다) 국소 패치를 하지 않는다.** 원인을 문장으로 적고, 그 원인의 사건 순서를 섞어 도는 생성형 테스트(순서 섞기·속성 테스트)를 먼저 써서 빨간 것을 본 뒤, 원인 자리에서 고친다. 고친 뒤 `dlp add-evidence <t> <rev> note --phase P6 --theme <원인 이름> --redesign --note "<무엇을 바꿨나>"` 를 적는다. 그 뒤 같은 원인에서 새로 나온 LOW 는 `dlp add-deferred` 로 미루고 open_gaps 에서 뺀다. 같은 원인이라도 HIGH 는 그대로 고친다. P5 의 MED·LOW GAP 은 이 단계로 오지 않는다(검증 규칙 정본 «고치는 범위»). 같은 원인을 라운드마다 경우별로 막으면 그 국소 수정이 다른 경로에 HIGH 회귀를 만든다. 이런 실패가 실제로 있었다.
   **같은 모양 찾기.** 묶은 원인마다 고치기 전에 코드에서 같은 모양을 찾는다. 출발점은 지금 고치려는 자리 하나만 정확히 잡아내는 검색식이다. 이 검색식이 그 자리를 잡지 못하면 원인 진단부터 다시 한다.
   검색 범위는 처음부터 앱 코드 전체(기본 `lib/`)로 두고, 검색식의 조건을 조금씩 푼다. 조건은 식별자 이름, 리터럴 값, 그 코드를 감싼 문법 구조 순으로 풀되 한 번에 한 가지만 풀고, 풀 때마다 새로 걸린 자리를 모두 읽어서 같은 결함인지 가린다. 새로 걸린 자리의 과반이 이 결함과 관계없으면 그 검색식은 버리고 직전 검색식의 결과를 최종 목록으로 삼는다.
   이 기능 안에서 찾은 자리 가운데 검증 규칙 정본의 HIGH 에 드는 것은 같은 묶음으로 고치고 4번의 회귀 테스트를 붙인다. HIGH 가 아닌 자리와, `scenario-gaps.md` 에 GAP 으로 적히지 않은 다른 기능의 자리는
   고치지 않고 `파일:줄` 과 마지막 검색식을 보고(배치 모드는 결과 notes)에 적는다(범위는 사용자가 정한다). 이 기능 안에서 새로 찾은 MED·LOW 자리는 이 스킬의 `dlp add-deferred` 규칙대로 진행판에도 남긴다.
2. **parity 먼저.** 각 묶음에 대해 구버전 원본 앱(`dlp paths` 의 `parity_repo`. `(없음)` 이면 이 단계를 건너뛰고 판정을 «원본 없음» 으로 적는다)을 대조해 fix-plan §1 의 3판정 중 하나를 낸다 — 원본에 있음(=회귀, 이식·우선순위↑) / 원본에도 없음(=신규 강화, 사용자 합의) / 원본 다른 구조(=수단 확인, seam 이면 백엔드 의존 표기). **원본은 읽기만.** 되돌릴 수 없는 서버 동작(계정 삭제·결제 등)은 지시가 없으면 parity 확인만 하고 수정은 보류한다.
3. **우선순위 수정.** 데이터 손실·중복·오삭제·크래시가 위, 조용한 실패·정합이 아래. 레이어 경계·에러 계약(`ApiResult`/`AppError`)·DS-first 를 지키며 최소 변경으로. 큰 변경(전역 위젯·라우팅)은 승인 게이트(fix-plan §2 스테이지2) — 그 승인은 [결정 페이지](../_shared/decision-page.md) 로 올린다(영향받는 화면 캡처 위에 핀 + 선택지마다 결과 한 줄 + 추천안에 `기본`). 원본에도 없는 「신규 강화」(2단계 판정)처럼 사용자 합의가 필요한 것도 같은 페이지에 싣는다.
   (단독 실행의 P6 담당은 수정을 다시 나눠 맡기지 않는다.) 수정을 작업자 에이전트에게 나눠 맡길 때는 Agent 호출에 `model: "sonnet"`, `effort: "high"` 를 넘긴다(코드를 고치는 자리). 정의 없는
   `general-purpose` 는 값을 안 주면 부모를 물려받아 설정이 흔들린다(develop-looping-process «역할별 모델·effort»).
   재검증이 낸 작은 후속 수정(문서·주석·시험 보강)은 앞 작업자를 이어 쓰지 말고 필요한 파일과 지시만 준 새 작업자로 맡긴다.
4. **회귀 테스트(RED→GREEN).** 버그마다 실패부터 하는 테스트를 붙인다 — 파일 상단 `@Tags(['regression'])`, cubit/위젯 단위로 그 경로를 재현. 먼저 빨간지 확인하고(현 코드에서 fail) 고쳐서 초록. 초록 뒤에는 `ref.app_rules`(기본 `AGENTS.md`) 정의-완료의 네 결과(시험이 fail-open 이 아님을 보이는 실증. 정상 구현 초록이 첫째다)를 변이로 확인한다 — 동치 리팩터 초록, 그 형태에 넣은 결함 빨강, 검사 대상 삭제 빨강(`regression-test-author` 의 `prove` 단계가 이 셋을 돈다). 파괴적 경로(계정 삭제 제출 등)는 실행 대신 상태주입 테스트로.
   시험을 어느 파일에 둘지는 담당이 직접 쓰든 맡기든 [`regression-test-author`](../../agents/regression-test-author.md) 단계 `red` 의 0번을 따른다. 같은 계약(같은 cubit·화면·qa 키·스펙 ID)을 다루는 기존 시험 파일에 먼저 더하고, 새 파일을 만들었으면 기존 파일에 둘 수 없던 이유를 결과 JSON 의 `notes` 에 한 줄 적는다(배치 모드도 같다).
5. **적대 재검증(§1b).** Phase 5 동형(`/feature-scenario-audit`)을 이 기능에 재실행 — 아래 "적대 서브에이전트" 프롬프트로 격리 검증자를 정족수만큼 스폰해 각 GAP·NEEDS_SIM 을 재판정. 검증자 모델은 P5 와 같이 섞는다 — 한 명은 Agent 호출에 `effort: "xhigh"` 만 넘겨 정의대로 Sonnet 으로, 다른 한 명은 `model: "opus"`, `effort: "high"` 를 넘겨 Opus 로 띄운다(교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 둔다. 3명 이상인 옛 리비전도 같다). **닫힘 = 재판정이 GAP→HANDLED 로 뒤집히고 그 경로를 회귀 테스트가 잠근** 순간. 예외는 재설계를 마친 원인에서 새로 나온 LOW 다. 그 LOW 는 닫지 않고 미룬다(1단계 끝 문장). 재검증이 새로 찾은 결함은 HIGH 만 이 Phase 에서 고치고 MED·LOW 는 `add-deferred` 로 적는다. 이것은 검증 정책 표지와 상관없고, 근거는 [정본](../../agents/isolated-adversarial-verifier.md) «라운드·종료·마무리 정리» 의 P6 재검증 문장이다. P6 는 그 절의 라운드 대상(P3·P4·P5)이 아니고, HIGH 확정 GAP 을 P6 가 닫는 규칙도 그대로다. P6 의 수정으로 head 가 바뀌면 마친 P3·P4·P5 검증은 새 검증으로 다시 열린다(develop-looping-process «검증 정책 리비전»). P6 에는 연속 조건이 없다(`dlp.py` 는 P6 를 pass 와 `open_gaps`·`needs_sim` 0 으로만 본다). 잔존이면 3~4 로 되돌린다. **같은 갭이 3회 안 닫히면 자동반복 멈추고 사람에게**(스펙·하네스 문제일 수 있다) — 그때 물을 것도 결정 페이지로.
6. **메타 루프(§12).** 닫은 각 결함마다 묻는다 — *이걸 하네스(lint·템플릿·게이트·스킬)가 막을 수 있었나?* 가능하면 추가해 다음 기능엔 자동 차단(컨벤션→강제 승격; §12 표의 빈 칸이 백로그). 공용 믹스인/헬퍼도 여기 산물 — 만들었으면 재발까지 막을 lint 를 제안한다.
7. **게이트.** `dlp gates` 의 명령 전부 초록. ⚠️ `ci.remote` 가 있으면 전체 게이트는 그것으로 원격 러너에서 돌고, 원격은 **푸시된 커밋만** 검사한다. 없으면 `gates` 를 로컬에서 순서대로 돈다. 경계 규칙(프로젝트의 custom lint)은 analyze(`dart analyze`) 안에서 함께 나온다. 모델 변경 시 `dart run build_runner build --delete-conflicting-outputs`.
   호환 원격 게이트면 오케스트레이터가 `python3 .claude/skills/develop-looping-process/scripts/gate_cycle.py run --dlp <t> <rev> --phase P6 --brief` 로 병합·푸시·게이트·기록을 묶는다. P2 증거를 다시 적을 때는 `--phase P2 --carry-p3` 를 쓴다. 같은 head 의 나머지 증거는 앞서 실행한 게이트 결과로 기록한다. [스크립트 사용법](../develop-looping-process/references/workflow-scripts.md)
8. **한국어 산출물 규칙.** `scenario-gaps-fix-plan.md`·`scenario-gaps.md` 갱신 문구는 `korean-writing` 규칙으로 쓴다(번역투·상투구·과한 불릿 없이).

**기획서 대조**(표시 범위는 정본의 기본값). 갭을 고치며 화면·문구·동작을 Figma 와 다르게 정하거나 Figma 에
없는 것을 새로 만들면, 채팅에 한 줄로 알리고 계획서 «기획서 대조» 절에 줄을 더한다. 단계 담당은 결과 JSON 의 `spec_diff` 에 적는다(본 세션이 알리고 옮긴다). 배치 모드는 결과 notes 에 `기획서 대조: <기획서와 다름|기획서에 없음> · <무엇> · <원래(Figma)> → <바뀜> · <이유> · <정한 곳>` 한 줄로
남긴다(오케스트레이터가 회차 폴더에 모은다). 정본 = [`../_shared/spec-diff-marks.md`](../_shared/spec-diff-marks.md).

## 산출물 / 핸드오프

- 수정 코드 = `<feature_root>/<feature>/` (+ 공용화 시 `<core_root>/**` 믹스인/헬퍼).
- 회귀 테스트 = `<test_root>/feature/<feature>/**_test.dart` (`@Tags(['regression'])`).
- 갭 상태 갱신 = `<docs>/scenario-gaps.md`(해당 행 GAP→HANDLED + 재검증 근거 파일:라인) · 수정 기록 = `<docs>/scenario-gaps-fix-plan.md`.
- 메타 루프 산물(있으면) = 새 lint 규칙/템플릿 제안 또는 §12 표 갱신.

**진행판 기록** — `dlp` 뮤테이션으로 적는다(status.md 는 생성 뷰라 손으로 고치지 않는다):
- `dlp set-counts <t> <rev> --open-gaps <재검증 후 잔존 HIGH GAP 수> --needs-sim <재검증 후 잔존 NEEDS_SIM 수>`(테스트로 확정한 만큼 줄인다).
- 재검증 리뷰는 `dlp add-evidence <t> <rev> review --phase P6 --verdict SOUND --verifier-count <격리 검증자 수> --head-commit <sha>`, 회귀 테스트는 `dlp add-evidence <t> <rev> regression --phase P6 --test-ref <테스트 파일> --red-proven`.
- 호환 원격 게이트면 게이트는 `python3 .claude/skills/develop-looping-process/scripts/gate_cycle.py run --dlp <t> <rev> --phase P6` 로 돌리면 합치기·푸시·게이트·이 기록을 한 번에 한다(head 가 바뀌어 P2 게이트를 다시 적을 때는 `--phase P2 --carry-p3`). 손으로 적을 때:
- 게이트 결과는 `dlp add-evidence <t> <rev> gate --phase P6 --result GREEN --head-commit <sha>`(4단계 통과). ⚠️ **되먹임 통과**지 PR 게이트 통과가 아니다 — 권위는 P7(`/pr`)의
  전체 게이트(`ci.remote` 가 있으면 그 sha 의 원격 전체 게이트 성공, 없으면 로컬 `gates` 전부 초록)이다.
- P6 → **pass 는 `open_gaps`=0 그리고 `needs_sim`=0 일 때만** 적는다(GAP·NEEDS_SIM 이 남았는데 pass 로 적지 않는다 — 완료 판정이 오염된다). 재설계를 마친 원인의 새 LOW 는 `add-deferred` 로 미룬 만큼 open_gaps 에서 뺀 수다. 잔존이면 `dlp set-phase <t> <rev> P6 wip --round <n>` 로 두고 라운드를 센다.
- 다음 액션은 `dlp route` 가 정한다. 잔존이면 feature-gap-fix 로 재진입하고, P6 라운드가 `ESCALATE_ROUND`(3)를 넘으면 route 가 STOP 해 사람에게 올린다.
- **끝으로 head 를 묶는다.** P6 를 pass(또는 skip)로 적었으면 완료 판정을 위해 최종 코드 head 를 적는다. 지금 git HEAD 가 그 코드 커밋이고 작업 트리가 깨끗하면 `dlp capture-head <t> <rev>` 로 적는다(지금 HEAD 를 그대로 적는다). 원장 기록으로 트리가 더럽거나, 원장을 따로 커밋해 HEAD 가 코드 커밋에서 옮겨 갔으면 `dlp set-head <t> <rev> <코드 sha>` 로 적는다. 이 sha 는 P2 게이트와 P3~P5 리뷰의 `--head-commit` 에 적은 것과 글자까지 같아야 한다. 그래서 `--head-commit` 에는 늘 `git rev-parse HEAD` 의 전체 sha 를 쓴다.
- ⚠️ **이 Phase 에서 코드를 고쳐 head 가 바뀌었으면** 최종 head 로 P2 게이트를 다시 적어야 한다(`dlp add-evidence <t> <rev> gate --phase P2 --result GREEN --head-commit <최종 sha> --carry-p3`). 도구는 그 순간 P3~P6 의 pass 와 counts 를 되돌린다. 그러면 최종 head 에서 P3~P5(남은 갭이 있으면 P6 까지)를 다시 통과시켜야 트랙이 닫힌다(`dlp.py` R3 — 도구 동작이다). 예외는 P3 하나다. 바뀐 파일이 전부 화면과 무관한 경로(기능 로직 층·DI·시험·문서·하네스)면 `--carry-p3` 가 P3 통과를 이어받고, 아니면 이유를 출력한 뒤 평소처럼 되돌린다. P4·P5 는 이어받지 않는다. 수용조건 대조 표지 리비전은 그 head 로 `ac_check` 도 다시 적는다(조건이 그대로면 대조 리뷰는 다시 받지 않는다 — [`../_shared/ac-trace.md`](../_shared/ac-trace.md)). «다시 받지 않는다» 는 태그 단 시험과 그 `<test_root>/` 도우미도 그대로일 때만이다. 이 Phase 에서 태그 단 시험을 고쳤으면 진행판이 «대조 리뷰 뒤 태그 단 시험이나 그 test/ 도우미가 바뀌었다» 로 막으니, 정본 «다시 받는 검토» 대로 `ac_trace.py delta` 가 고른 바뀐 시험만 대조 리뷰를 다시 받는다. 절차는 develop-looping-process «완료 직전 — head 를 묶는다».

## 강제 / 금지 (가드)

- **회귀 테스트 없이 GAP 닫힘 선언 금지.** 그 경로를 잠그는 실패-우선 테스트(RED→GREEN)가 초록이고 네 결과(위 4)가 확인돼야 종료. 테스트 없이 "고쳤다"는 미종료.
- **자평으로 닫힘 판정 금지.** 닫힘은 오직 적대 재검증 다수결로(§1b 정족수). 자기 수정의 검증자에 자신 불포함.
- **승인 문장 재해석 금지.** GAP 을 닫으려고 승인 스펙의 인수조건을 자기 판단으로 다시 읽어 테스트 기대값을 바꾸지 않는다. 해석이 갈리면 결과 JSON 의 질문(`⛔ POLICY`)으로 올리고 그 GAP 은 멈춘다. 테스트 기대값을 바꾸는 커밋은 본문에 근거(승인 스펙 줄 또는 결정 페이지 답)를 적는다. 다른 스펙의 조건을 바꿔야 하면 정본 «대체된 조건» 표기를 쓴다. 정본 = [`../_shared/ac-trace.md`](../_shared/ac-trace.md) «승인 문장을 다시 해석하지 않는다».
- **게이트 초록 유지.** format·analyze(경계 규칙 포함)·test 전부 green. red 로 넘기지 않는다.
- **원본은 읽기만.** parity 대조 중 원본 앱(`parity_repo`)을 수정하지 않는다. 되돌릴 수 없는 서버 동작(계정 삭제·결제 등)은 parity 확인만·수정 보류.
- **파괴적 액션 실행 금지.** 계정 삭제·결제 최종 제출 등은 sim/MCP 로 누르지 않고 상태주입·위젯/cubit 테스트로 대체.
- **에스컬레이션.** 같은 갭 3회 안 닫히면 자동반복 멈추고 사람에게 — 스펙·하네스 결함 가능성. 갭 이름이 매번 달라도 검증-수정 반복(새 head 게이트)이 3회를 넘으면 `dlp route` 가 STOP 한다(head 가 바뀌어도 안 지워지는 `loops.verify`). 그때는 미완료 상태·재현·미해결 GAP·다음 조치를 결정 페이지로 올리고, 사람 답을 받은 뒤 `dlp ack-loops` 로 적는다.
- **git 상태·브랜치 불변**(블록쿼트 정책). 커밋/푸시는 요청 시에만이고, 예외는 `_shared/stage-lead.md` «지킬 것» 4 의 커밋과 게이트용 push 다.

## 적대 서브에이전트

메인 에이전트가 **Agent 툴**로 **선언형 공유 검증자 `isolated-adversarial-verifier`(subagent_type)를 정족수만큼** 병렬 스폰한다. 모델·effort 는 위 5단계대로다(교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 둔다: 한 명 이상은 정의대로 Sonnet xhigh, 한 명 이상은 `model: "opus"` 로 Opus high. 3명 이상인 옛 리비전도 같다). Codex 는 부르지 않는다(개발 루프 — 정본 «정족수와 Codex»). 그 에이전트 파일([`isolated-adversarial-verifier.md`](../../agents/isolated-adversarial-verifier.md))엔 **불변 행동만**(격리·자평금지·불확실=결함·file:line 근거·읽기전용) 담기고, **이 Phase 의 재판정 기준(HANDLED/GAP/INTENDED/NEEDS_SIM·회귀 테스트 잠금 확인)과 출력 표는 아래 task 프롬프트로** 넘긴다 — 그건 이 스킬이 소유한다. 정족수는 격리 에이전트만으로 센다(검증 정책 리비전 2명, 옛 리비전 3명. `dlp.py` 의 `review_min_of`). 각자 서로의 결과를 못 본다.

```
너는 <feature> 기능의 시나리오 갭 재검증자다. 방금 이 기능의 GAP 을 닫는 수정이 들어갔다.
자평이 아니다 — 너는 수정을 안 한 독립 검증자다. 관대하게 넘기지 마라.

입력:
- 대상 GAP 목록(파일:라인 + 원래 증상): <scenario-gaps.md 해당 기능 행 붙여넣기>
- 수정 diff / 관련 파일: <feature_root>/<feature>/**, 공용 <core_root>/** (있으면)
- 회귀 테스트: <test_root>/feature/<feature>/**_test.dart

할 일:
1. 각 GAP 마다 코드를 정독해 지금 상태를 재판정한다:
   HANDLED(가드가 실제로 그 경로를 막음) · GAP(아직 샘) · INTENDED(의도된 동작) · NEEDS_SIM(코드만으론 확정 불가).
   근거는 반드시 파일:라인. 추측 금지.
2. 각 HANDLED 에 대해 "회귀 테스트가 정말 그 경로를 재현하고 잠그나"를 확인한다.
   테스트가 다른 경로를 짚거나 assert 가 약하면 그 갭은 HANDLED 아님(GAP 로 되돌린다).
3. 이번 수정이 만든 새 결함(리그레션·레이어 경계 위반·DS 재발명·에러계약 깨짐)을 찾는다.
4. 강제종료 타이밍·백그라운드 전환·딥링크·재진입·동시성 엣지가 여전히 새는지 본다.

출력(구조화):
- 표: GAP id | 재판정 | 근거 파일:라인 | 회귀테스트가 잠갔나(Y/N) | 한줄 사유
- 새로 발견한 결함(있으면) 별도 목록. 항목마다 심각도(HIGH·MED·LOW)를 단다. 정의는
  isolated-adversarial-verifier 정의의 «심각도와 고치는 범위의 정본» 절이다.
동수·불확실은 GAP(결함)으로 기본값 처리하라. jsonl 원문 붙여넣기 금지 — 위 표/요약만.
```

**다수결(§1b).** 독립 격리 검증자 다수결이다(정족수는 위와 같고, 개발 루프라 Codex 는 부르지 않는다). 동수·불확실은 **결함(GAP 잔존)** 기본값 — 놓치는 쪽보다 과검출이 안전. 한 검증자만 짚은 항목은 재확인 대상(대개 진짜 결함). **닫힘 = 대상 GAP·NEEDS_SIM 전부 HANDLED + 회귀 테스트 잠금 확인 + 그 재검증 라운드에 새 HIGH 없음.** 그 순간만 종료, 아니면 절차 3~5 반복(`ESCALATE_ROUND`(3)회 상한 → 에스컬레이션). 새로 나온 MED·LOW 는 고치지 않고 `add-deferred` 로 적는다(검증 정책 표지와 상관없이 정본 «라운드·종료·마무리 정리» 의 P6 재검증 문장).
