---
name: feature-implement
description: "Phase 2 — 승인된 계획서를 TDD 로 구현해 게이트 초록까지 간다. '이 기능 구현해줘', 'Phase 2 시작', 계획 승인 뒤 'cubit·provider 만들어줘'. 계획은 feature-plan. Phase 2 — 승인된 계획서·스펙을 TDD(RED→GREEN)로 실제 코드로 채워 게이트 초록까지 간다. 기능 구현·코드 작성을 요청하면 'Phase 2'·'TDD'·레이어명을 명시 안 해도 이 스킬을 쓴다 — model·provider·repository·cubit+state·ui 를 ui→cubit→repository→provider→apimanager 한 단계씩(DS-first·순수 Dart·screenutil) 만들고 module 을 app.dart 에 배선한다. 계획 수립(Phase 1)은 feature-plan, 시각대조는 visual-verify, QA 리뷰는 feature-runtime-qa, GA4 계측은 ga4-instrument. 트리거 — '이 기능 구현해줘', 'Phase 2 시작', '계획 승인됐으니 cubit·provider 만들어줘', 'bloc_test RED 부터 짜서 구현까지', '레이어 채우고 게이트 초록까지'."
---

# /feature-implement — 승인된 계획을 TDD 로 채워 게이트 초록까지

> 정책: 이 스킬이 도는 동안 git 상태 변경 금지 — checkout/switch/branch/commit/stash/push 안 한다. 작업 브랜치 유지. 예외는 둘이다. develop-batch 워커의 «배치 모드»(자기 브랜치에 커밋만 — ↓ «배치 모드»)와, 단독 실행의 커밋·게이트용 push(↓ «단계 담당», 누가 무엇을 커밋하나 = `_shared/stage-lead.md` «지킬 것» 4).
> 정책: 범위는 부탁받은 기능·이 Phase 만. 새 디바이스·도구·능동 확장 전 보고 후 멈춘다.
> 정책: 자기 작업을 자기가 "됐다" 판정하지 않는다(자평 금지). 검증은 격리 검증자 다수결이고, 검증자 수는 그 리비전의 정족수다(검증 정책 리비전은 2명, 옛 리비전은 3명. 정본 «정족수와 Codex»). 개발 루프에서는 Codex 를 부르지 않는다(MED·LOW 가 많아도 숨은 HIGH 를 묻지 않는다). 심각도와 고치는 범위는 [검증 규칙 정본](../../agents/isolated-adversarial-verifier.md)의 «심각도와 고치는 범위의 정본» 절을 따른다.

## 경로와 도구

이 스킬은 경로를 하드코딩하지 않는다. 처음 한 번 아래로 묻고, 이후 `<docs>` 같은 자리표시자는 그 출력 값이다.

```bash
DLP="<이 스킬 폴더>/../develop-looping-process/scripts/dlp.py"   # 스킬이 로드된 실제 경로 기준
AC_TRACE="<이 스킬 폴더>/../develop-looping-process/scripts/ac_trace.py"
python3 "$DLP" paths [--feature <feature>]   # key=value 줄. 없는 것은 "(없음)" 이 붙는다
python3 "$DLP" gates                         # 게이트 명령, 한 줄에 하나
```

`<docs>`=`docs` · `<state>`=`state` · `<status>`=`status` · `<specs>`=`specs` · `<impl>`=`impl` · `<private>`=`private` ·
`<feature_root>`=`layout.feature_root` · `<core_root>`=`layout.core_root` · `<design_system_root>`=`layout.design_system_root` ·
`<app_root>`=`layout.app_root` · `<test_root>`=`layout.test_root` 다. `tool.<이름>`·`ref.<이름>`·`ci.remote` 도 같은 출력에서 읽고,
`(없음)` 이 붙은 도구는 그 자리에 적힌 대체 절차를 쓴다.

이 스킬은 구현 스킬이다. 산출물의 옳고 그름은 다음 Phase(3·4·5)의 적대 검증이 가른다 — 여기서는 게이트 초록만 자기 판정한다.

## 단계 담당 — 단독 실행의 1~4·6, 6b 기계 대조, 배선은 `build-lead` 가 한다

단독 실행에서 본 세션은 코드를 직접 쓰지 않고 **P2 담당 [`build-lead`](../../agents/build-lead.md)(Sonnet high) 1명**을 새로 띄워 맡긴다.
P1 담당을 이어 쓰지 않는다. 넘기고 돌려받는 형식과 지킬 것의 정본은
[`_shared/stage-lead.md`](../_shared/stage-lead.md) 다.

- 본 세션이 하는 일: «선행 조건» 의 진행판(재진입이면 정본 «담당이 멈추거나 다시 필요할 때» 의 순서부터), 작업 트리를 깨끗하게 하고 in 파일 쓰기,
  담당 띄우기, 결과 JSON 받기, `spec_diff` 를 채팅 한 줄로 알리고 계획서에 옮기기, 5단계 계측(`ga4-instrument`), 6b 의 대조 검증자 1명 띄우기,
  push 와 게이트(7단계), 진행판 기록. RED 증거는 결과 JSON 의 `red` 에서 옮긴다.
- 담당이 하는 일: 절차 1~4·6, 6b 의 기계 대조(`ac_trace.py check`), 7단계의 배선(module 을 `<app_root>/app.dart` 나 route scope 에 꽂기)과 전수
  등록부, «층 대응 칸». 지금 브랜치에 작게 커밋한다.
- 대조 검증자가 UNSOUND 를 내거나 게이트가 빨가면 지적을 새 in 파일에 적어 **새 담당**을 띄운다. 앞 담당을 잇지 않는다.
- 고장 넣기 검사(변이)는 담당이 커밋한 뒤 한 바퀴만 한다(정본 «고장 넣기 검사는 한 바퀴만»). 본 세션은 다시 돌리지 않는다.
- 배치 모드에서는 이 절을 쓰지 않는다. 묶음 워커가 담당이다.

## 언제

- 한 기능의 **Phase 1(이해·계획)이 사람 승인**을 받아 State·Cubit 공개 API 가 동결된 뒤.
- 입력: `<specs>/<feature>.md`(승인 스펙) + `<docs>/<feature>.md`(§1.3 개발계획·연동·DS 매핑 / §1.4 QA 수용조건) + `<docs>/<feature>.rois.json`(위젯 ROI 계약 — qa_key·importance·figma_bbox, P1 승인으로 동결).
- 마스터 프로세스 = `ref.process` §4 Phase 2. 앱 규칙 = `ref.app_rules`(기본 `AGENTS.md`) (Feature generation · Architecture invariants · Error contract — 기능 생성 절차, 레이어 경계 불변식, 단일 에러 타입·결과 타입 계약). 구조 참고 = `ref.harness_example`.

## 선행 조건 (들어오기 전)

진행판의 정본은 `<state>` 이고, 읽고 쓰는 것은 `python3 "$DLP"`(아래 `dlp`)뿐이다. `<status>` 는 `dlp render` 가 만드는 생성 뷰라 읽기만 하고 손으로 고치지 않는다.

- **이 리비전이 `dlp approve` 로 승인돼 있어야** 들어온다(`dlp route` 가 feature-implement 를 낸다). logic 만 승인됐으면 로직 절반만 한다(route 가 «P2 로직 절반» 을 낸다). route 가 승인 대기 STOP 을 내면 멈추고 "Phase 1 미완/미승인 — /feature-plan 먼저" 로 알린다.
- **직렬 preflight.** 한 브랜치에 active 트랙은 하나뿐이다(validate `I-B`). 같은 브랜치에 다른 active 트랙이 있으면 멈추고 그 기능을 먼저 끝내라고 보고한다. 한 브랜치에 한 기능만(브랜치가 다르면 병렬로 된다. 여러 기능을 한 회차로 묶어 워커들에게 맡기는 것은 `develop-batch` 다).
- 스펙·계획서에 State 변형·Cubit 공개 메서드 시그니처·DS 매핑·`AppErrorKind`(앱 단일 에러 타입의 분류. 실제 이름은 `ref.app_rules` 의 에러 계약에서 찾는다)가 채워져 있는지 확인. 비어 있으면 구현하지 말고 Phase 1 로 되돌린다(승인 게이트를 건너뛰지 않는다 — `ref.process` §1).
- 진입 즉시 `dlp set-phase <t> <rev> P2 wip --side logic`(UI 절반이면 `--side ui`)을 기록한다.

## 배치 모드 — develop-batch 워커로 돌 때

`develop-batch` 가 이 스킬을 묶음 담당 워커([`develop-batch-worker`](../../agents/develop-batch-worker.md))에게 맡기면, 워커 spec 의
«단계 : P2(구현 — 배치 모드)» 가 표지다. 이 절이 이 파일의 다른 절과 부딪히면 이 절이 이긴다. 나머지 절차(스캐폴드·
테스트 먼저·레이어·DS·키 노출 preflight)는 그대로다.

| 단독 실행 | 배치 모드 |
|---|---|
| «선행 조건» 의 진행판 읽기와 P2 셀 🔄 기록을 이 스킬이 한다 | 하지 않는다. 오케스트레이터가 회차 트리 진행판에서 승인과 route 를 확인하고 파동을 열었다. 워커 트리의 진행판은 낡은 사본이라 읽지도 쓰지도 않는다 |
| git 상태를 바꾸지 않는다 | **자기 브랜치에 커밋한다.** 작게, Conventional 제목으로. merge·rebase·cherry-pick·reset·checkout·switch·stash·push·`commit --amend` 는 금지다 |
| 7단계에서 `ci.remote`(없으면 `gates`)로 게이트를 건다 | 부르지 않는다. 테스트 파일 하나나 `flutter test <test_root>/feature/<f>/`, 결과를 내기 전의 좁은 `dart analyze <feature_root>/<f>` 까지만 이 기계에서 돌리고, 게이트는 오케스트레이터가 파동을 닫고 push 한 뒤 건다 |
| RED 증거를 feature 문서나 진행판 notes 에 적는다 | 결과 JSON 의 `red` 에 적는다(명령·관찰). 없으면 complete 로 낼 수 없다 |
| 핸드오프에서 진행판 P2·gate·next 를 갱신한다 | 하지 않는다. 결과 JSON 을 워커 정의의 자리(`<private>/dev-batch-results/…`)와 최종 텍스트에 남긴다 |
| 승인된 State·Cubit 공개 API 를 바꿔야 하면 결정 페이지로 재승인을 묻는다 | 결정 페이지를 내지 않고 결과의 `questions` 에 ⛔ 로 담아 `blocked` 로 돌려준다. 승인 산출물(스펙·계획서·ROI 계약)은 고치지 않는다 |
| «층 대응 칸» 을 기능 문서 §구현에 남긴다 | 기능 문서는 승인 산출물이라 고치지 않는다. 같은 내용을 영수증 자리의 `layer-map.md` 에 쓰고 커밋한다(결과의 notes 에 그 경로를 적는다) |
| 검증은 격리 검증자 정족수로 본다(개발 루프는 Codex 를 부르지 않는다) | 계획서의 컴포넌트마다 격리 에이전트(`isolated-adversarial-verifier`, Agent 호출 `model: "opus"`, `effort: "high"`) 한 명에게 검토받고 영수증을 커밋한다. 격리 에이전트는 git 을 못 쓰고 작업 트리는 계속 바뀌므로, 검토 커밋의 파일을 `git archive` 로 gitignore 자리(`<private>/dev-batch-results/snap-<컴포넌트>/`)에 풀어 그 경로만 준다(절차는 워커 정의 «P2»). 격리 검증 정족수와는 별개다 |

기획서 대조 줄도 배치 모드에서는 계획서에 쓰지 않고 결과 notes 에 남긴다(아래 «기획서 대조»).

쓸 수 있는 경로는 spec 의 «쓸 수 있는 경로»(owns·shared·영수증 자리)뿐이다. 공유 등록부(`assets/i18n/*.json` 등)는 키를
더하기만 한다. 오케스트레이터가 파동을 닫을 때 커밋마다 경로·등록부 보존·영수증을 기계로 본다.

## 절차 (순서 고정)

`ref.process` §4 · `ref.app_rules` «Feature generation»(기능 생성 절차) 그대로.

1. **스캐폴드.** `tool.new_feature <feature>` — `ref.harness_example` 를 `<feature_root>/<feature>/`(+`<test_root>/feature/<feature>/`)로 결정적 복사·리네임. 그다음 채운다. 기본은 원격 전용이고, 스펙이 로컬 캐시가 필요한 데이터 정책을 골랐으면 `--cache local` 을 붙인다. `tool.new_feature` 가 `(없음)` 이면 `ref.harness_example` 의 레이어 폴더(module·model·provider·repository·cubit·ui)를 손으로 같은 구조로 만든다.
2. **테스트부터 (RED).** §1.4 수용조건을 `blocTest` act/expect 로 옮긴다. 테스트 이름(설명 문자열)에 그 조건의 ID 를 `[XX-01]` 처럼 넣는다(표지 리비전은 진행판이 대조한다 — [`_shared/ac-trace.md`](../_shared/ac-trace.md)). **성공 · 실패 · 재진입 가드(`if (state.isLoading) return;`)를 반드시 포함.** 구현 전에 돌려서 빨간지 확인 — GREEN 부터 짜지 않는다. **RED 증거를 남긴다** — 실행한 테스트 명령과 실패 출력 요약(`red_test_command`/`red_result`)을 feature 문서(`<docs>/<feature>.md` §구현)에 적고, 진행판에는 `dlp add-evidence <t> <rev> regression --phase P2 --test-ref <테스트 파일> --red-proven --note "<명령·실패 요약>"` 로 남긴다. RED 증거 없이는 P2 를 pass 로 기록하지 않는다(TDD 를 건너뛴 흔적이 남게). 버그를 고치며 붙이는 회귀 테스트(`@Tags(['regression'])`)는 RED→GREEN 에 더해 `ref.app_rules` 정의-완료(Definition of done)의 네 결과(동치 리팩터 초록, 그 형태에 넣은 결함 빨강, 검사 대상 삭제 빨강)까지 변이로 확인한다.
   - **시험을 어느 파일에 둘지.** 새 기능 폴더면 1번 스캐폴드가 만든 `<test_root>/feature/<feature>/` 아래에 새 파일을 만든다. 이미 있는 기능을 고치는 리비전이면, 새 시험 파일을 만들기 전에 같은 계약(같은 cubit·화면·qa 키·스펙 ID)을 다루는 기존 시험 파일을 먼저 찾아 거기에 더한다. 회귀 태그는 그 파일 머리의 `@Tags(['regression'])` 로 단다(검사기는 `@Tags` 표기만 세고 시험 하나에 붙인 `tags:` 는 세지 않는다. 머리에 다른 `@Tags` 가 이미 있으면 그 목록에 넣는다). 새 파일은 기존 파일에 둘 수 없을 때만 만들고(예: setUp·fake·화면 크기가 맞지 않는다), 그 이유를 feature 문서 §구현에 한 줄 적는다. 배치 모드에서는 기능 문서를 고치지 않으므로 결과 JSON 의 notes 에 적는다. 프로젝트에 테스트 실행 가드가 있으면(원본은 `ci_guard.py` 의 `SCAN_BUDGET` — 좁은 실행 한 번에 여는 파일 수 상한) 한 기능 폴더의 `_test` 파일 수가 그 상한을 넘을 때 게이트 자기검증이 빨개진다.
   - **기대값의 출처.** 기대값은 시험 대상 코드나 그 도우미(`fromJson`·계산 함수·계산에 쓰는 문턱·배수 상수)로 만들지 않는다. 같은 코드로 양쪽을 만들면 계산이 틀려도 초록이다.
     승인 스펙의 값, 손계산한 리터럴, 서버 실응답에서 가져와 글자로 적고, 스펙에서 온 값이면 옆에 인수조건 ID 를 적는다.
     가짜 응답은 이번 시험이 읽는 필드만 넣지 말고 실응답(아직 없으면 승인 스펙의 응답 모양)의 필드를 모두 넣는다. 그래야 필수 필드나 널 처리가 어긋난 모델이 시험에서 드러난다.
3. **레이어를 채운다 (한 단계 아래만 호출).** 층마다 무엇을 정하고 어느 테스트가 빨개져야 하는지는 층 판단표(`ref.layer_decision_table`)를 따른다. 파일·모델·에러 계약·순수 Dart 규칙은 `ref.app_rules` 가 정본이라 여기서 되풀이하지 않는다(«Feature generation» 3단계, «Models», «Error contract», «Architecture invariants» 절 — 기능 생성 절차, 모델 규칙, 단일 에러 타입·결과 타입 계약, 레이어 경계 불변식).
   - `provider/<f>_local_provider.dart` 는 스펙이 고른 데이터 정책이 원격 전용이 아닐 때만 만든다. 저장은 `KeyValueStore`·`SecureKeyValueStore` 로 하고 hive_ce 는 import 하지 않는다.
4. **UI 는 DS 우선.** §1.3 DS 매핑대로 구현한다. 지킬 규칙은 `ref.app_rules` 가 정본이다(«Do NOT» 의 DS-first, «Architecture invariants» 의 치수 단위와 상태 규칙, «에러 표면» 절). 치수는 두 갈래다. padding·margin 과 위젯 사이 간격은 raw 절대값이고, 그 밖의 크기·폰트·반경은 screenutil `.w`·`.sp`·`.r` 이다(프로젝트 lint `padding_and_gap_must_be_absolute` 같은 규칙이 있으면 그것이 강제). DS 매칭은 `ref.design_system`(컴포넌트 레지스트리)에서 찾는다. 아래 «DS 토글»·«DS 텍스트» 같은 역할 이름의 실제 클래스 이름도 거기서 찾는다.
   - **리빌드 범위 테스트.** P1 이 «자주 바뀌는 영역» 으로 표시한 자리마다 리빌드 카운터 도우미(기본 `<test_root>/support/rebuild_counter.dart`. 없으면 `ref.rebuild_measure` 대로 만든다)로 테스트를 하나 둔다. 값이 바뀌는 위젯을 `changed` 에, 같은 화면의 무거운 이웃을 `unchanged` 에 넣는다(도우미가 양성 대조를 강제한다 — `ref.rebuild_measure`).
   - **qa 키는 `<feature>.rois.json` 의 qa_key 를 그대로**(임의 발명 금지 — 계약과 한 글자라도 다르면 P3 preflight FAIL).
     그룹 ROI(카드/행/섹션/상태 표면)는 **`QaRegion`**(`<core_root>/qa/qa_region.dart` — 한 키를 ValueKey+`Semantics.identifier`
     둘 다에 미러링 → 테스트·visual-verify 양쪽 노출)으로 감싼다. 인터랙션 위젯(DS 토글/버튼 등)은 기존처럼
     `key: ValueKey('qa_...')` — DS 컴포넌트가 그 키를 **스스로 identifier 로 미러링**한다(`<design_system_root>/components/base/
     qa_key_id.dart`; DS 토글·하단 버튼·다이얼로그 버튼·아이콘 버튼 적용, 새 인터랙션 DS 도 같은 패턴 필수).
     **DS 위젯을 같은 키의 QaRegion 으로 겹쳐 감싸지 말 것**(ValueKey 중복 → find.byKey 2개).
5. **계측은 의미 있는 액션만.** cubit 성공/실패 분기에서 `unawaited(_analytics.track(XxxEvent(...)))`. 심을 지점이 있으면 **`/ga4-instrument` 스킬에 위임**(PII·민감한 자유 입력 텍스트 금지). 화면 진입은 observer 자동 — 새 `GoRoute` 엔 `name:`(screen_name) 필수(`require_goroute_name` 같은 lint 가 있으면 그것이 강제).
6. **키 노출 preflight (위젯테스트, 게이트에 포함).** `<feature>.rois.json` 의 qa_key 마다 해당 화면을 pump 하고
   확인하는 테스트를 `<test_root>/feature/<feature>/ui/` 에 둔다(`tester.ensureSemantics()` 필요 — 패턴: `<test_root>/core/qa/qa_region_test.dart`, 있으면).
   **범위는 importance 로 갈린다**: `blocker` 키 = `find.byKey` **와** `find.bySemanticsIdentifier` 둘 다 `findsOneWidget`
   필수(QaRegion 으로 심어야 성립). `normal` 키 = `find.byKey` 만 필수(identifier 는 권장 — raw ValueKey 만인 DS 위젯은
   P3 에서 라벨 폴백 경고로 허용). **blocker 키가 하나라도 안 잡히면(누락·중복·오타 = 키 드리프트) P2 미완** —
   P3 visual-verify 진입 금지. sim 불필요(순수 위젯테스트라 `flutter test` 에 포함).
   ⚠ **DS 텍스트 화면에서 텍스트로 위젯을 찾지 마라** — 18 grapheme 초과 문구는 어절 joiner(U+2060)가 들어가
   `find.text`/`find.textContaining`(원문)이 **0 매칭**이 된다(`semanticsLabel` 은 이 둘을 방어하지 못한다).
   `qa_*` key 로 찾거나 프로젝트의 텍스트 finder 헬퍼(`findKoText`/`findKoTextContaining` 같은 것)를 써라.
6b. **수용조건 대조(표지 리비전).** 테스트를 다 쓰고, 게이트를 걸 커밋을 만든 뒤 두 가지를 한다(7단계 게이트도 푸시된 커밋만 보므로 이 커밋은 어차피 만든다. 원장을 그 뒤에 따로 커밋해도 된다). 정본 = [`_shared/ac-trace.md`](../_shared/ac-trace.md).
   - 기계 대조: `python3 "$AC_TRACE" check --spec <specs>/<feature>.md` 가 0 으로 끝나야 한다. 테스트가 없는 조건·스펙에 없는 태그·접두어 충돌을 고친다.
   - 계획-테스트 대조 검증: 구현 코드를 뺀 스냅숏(승인 스펙 + 태그가 달린 테스트 파일 + 층 대응 칸)을 만들어 `isolated-adversarial-verifier` 1명에게 준다(Agent 호출에 `model: "opus"`, `effort: "high"`). 프롬프트는 정본의 «대조 검증자 프롬프트» 다. 조건마다 COVERED·WEAK·MISSING 을 받고, 전부 COVERED(기기 조건은 DEVICE_OK)일 때만 SOUND 다. UNSOUND 면 테스트를 고쳐 다시 받는다. 두 번째부터는 정본 «다시 받는 검토» 대로 받고(앞 검토 원문과 `"$AC_TRACE" delta` 결과를 함께 준다), 같은 조건이 «안 닫힘» 을 두 번 연달아 받았거나 다섯 번째도 UNSOUND 일 때만 멈추고 사람에게 올린다. 올리는 글은 정본 «사람에게 말할 때 쓰는 단어» 로 쓴다. WEAK·MISSING 은 HIGH 정의와 별개로 P2 의 완료 조건이다. 모델은 develop-looping-process «역할별 모델·effort» 표의 «P2 계획-테스트 대조» 행을 따른다.
   - 승인 문장을 다시 해석하지 않는다. 인수조건 문장이 두 가지로 읽히거나 구현 사정과 부딪치면 테스트 기대값을 자기 판단으로 정하지 않고 결과 JSON 의 질문(`⛔ POLICY`, 기본값은 «추천(결정 아님)»)으로 올린 뒤 그 조건을 멈춘다. 테스트 기대값을 바꾸는 커밋은 본문에 근거(승인 스펙 줄 `<specs>/<f>.md:<줄>` 또는 결정 페이지 답)를 적는다. 다른 스펙의 조건을 바꾸는 조건이면 두 스펙에 «대체된 조건» 표기를 남긴다(옛 스펙 줄의 `[대체됨 → 새 ID]` 가 없으면 승인·대조가 거부된다). 정본 «승인 문장을 다시 해석하지 않는다»·«대체된 조건».
7. **배선 후 게이트.** `<f>_module.dart` 를 `<app_root>/app.dart`(또는 route scope)에 꽂는다. 그다음 전체 게이트를 실행한다.
   호환 원격 게이트면 오케스트레이터가 `python3 .claude/skills/develop-looping-process/scripts/gate_cycle.py run --dlp <t> <rev> --phase P2 --ac-spec <스펙> --brief` 를 실행해 병합·푸시·전체 게이트·증거 기록을 묶는다. 끝 줄의 `status`·`failed_checks`·`records` 를 확인한다. 이 호출을 쓰면 아래 개별 게이트 실행과 게이트·기계 대조 증거의 중복 기록을 생략한다. 로컬 또는 다른 원격 게이트는 기존 절차를 따른다. [스크립트 사용법](../develop-looping-process/references/workflow-scripts.md)
   ```bash
   <ci.remote>    # (없음)이면 python3 "$DLP" gates 의 명령을 이 기계에서 순서대로 전부 돌린다
   ```
   **경계 규칙(custom lint)은 `dart analyze` 안에서 함께 나온다** — `flutter analyze` 는 그 진단을 안 낸다.
   ⚠️ `ci.remote` 가 있으면 **전체 게이트는 그 원격 실행기에서 돈다.** `gates` 를 포함한 상위집합일 수 있다.
   원격 게이트에 빠른 되먹임 모드(작업 트리째 올리는 모드)가 있으면 반복 중엔 그것을 쓴다. full 이
   **푸시된 커밋만** 검사하면 커밋·푸시가 먼저다.

**기획서 대조**(표시 범위는 정본의 기본값). 구현하다가 사용자 요청이나 구현 사정으로 화면·문구·동작을
Figma 기획서와 다르게 만들거나 Figma 에 없는 것을 만들게 되면, 그 자리에서 채팅에 한 줄로 알리고 계획서 «기획서 대조» 절에 줄을 더한
뒤 진행한다. 단계 담당은 계획서를 고치지 않고 결과 JSON 의 `spec_diff` 에 적는다(본 세션이 알리고 옮긴다). 구현 사정으로 에이전트가 정했으면 정한 곳에 «구현 판단(P2) — 사용자 확인 전» 이라고 적는다. 배치 모드는 계획서를
고치지 않으니 결과 JSON 의 notes 에 `기획서 대조: <기획서와 다름|기획서에 없음> · <무엇> · <원래(Figma)> → <바뀜> · <이유> · <정한 곳>` 한 줄로 남긴다(오케스트레이터가 회차 폴더에 모은다). 정본 = [`_shared/spec-diff-marks.md`](../_shared/spec-diff-marks.md).

## 산출물 / 핸드오프

- 코드: `<feature_root>/<feature>/`(module·model·provider·repository·cubit+state·ui).
- 테스트: `<test_root>/feature/<feature>/cubit/<f>_cubit_test.dart`(성공·실패·재진입 가드; 버그 고치면 `@Tags(['regression'])`) + `<test_root>/feature/<feature>/ui/` 키 노출 preflight 위젯테스트(6단계).
- codegen 결과: `<f>_model.g.dart`(json_serializable 변경 시).
- **층 대응 칸.** 기능 문서 `<docs>/<feature>.md` §구현에 한 칸을 남긴다. 고른 데이터 정책(층 판단표 `ref.layer_decision_table` «데이터 정책 고르기»의 넷 가운데 하나)과, 승인 조건(§1.4)마다 어느 층의 어느 테스트가 빨개지는지를 조건 ID 를 첫 칸으로 해 적는다(예: `<impl>/<feature>/review/layer-map.md`). 대응하는 테스트가 없는 승인 조건이 하나라도 있으면 P2 를 완료로 표시하지 않는다. 표지 리비전은 이 칸을 구현자가 적는 것으로 끝내지 않고 6b 의 대조 두 가지로 확인한다.

핸드오프 — 진행판에 `dlp` 뮤테이션으로 적는다(`<status>` 는 생성 뷰라 손으로 고치지 않는다).

- **호환 원격 게이트면 게이트는 `python3 .claude/skills/develop-looping-process/scripts/gate_cycle.py run --dlp <t> <rev> --phase P2 [--carry-p3] [--ac-spec <specs>/<f>.md]` 로 돌린다.** base 받아 합치기·푸시·전체 게이트·아래 gate 증거(+ ac_check) 기록을 한 번에 하고, 끝 줄 `::gate-cycle::` 의 status·failed_checks·records 만 읽는다. 20~40분 걸리니 백그라운드로 걸고 끝 알림을 기다린다. 손으로 적을 때의 규칙은 아래와 같다.
- **게이트 증거를 먼저 적는다**: `dlp add-evidence <t> <rev> gate --phase P2 --result GREEN --head-commit <sha> --command "<돌린 명령>"`(format/analyze/test 통과 — analyze 가 경계 규칙까지). 실패 상태면 `--result RED`. 값은 대문자 `GREEN`·`RED` 만 받는다. route 는 최신 P2 gate 가 `GREEN@head` 일 때만 P2 를 완료로 본다. 새 head 의 P2 GREEN 은 P3~P6 의 pass 를 자동으로 되돌린다. 검증을 거친 뒤 다시 들어온 구현이면 게이트를 `--carry-p3` 로 적는다. 바뀐 파일이 전부 화면과 무관한 경로면 P3 통과만 이어받고, 아니면 이유를 출력한 뒤 평소처럼 되돌린다.
- **수용조건 대조 기록(표지 리비전 — `dlp add-track` 이 `ac_trace` 표지를 붙인다)**: 6b 를 마치면 진행판에 RED 기록(`add-evidence … regression --phase P2 --red-proven`), 기계 대조(`add-evidence <t> <rev> ac_check --spec <specs>/<feature>.md --head-commit <sha>`), 대조 리뷰(`add-evidence <t> <rev> review --phase P2 --scope ac-trace --verdict SOUND|UNSOUND --verifier-count 1 --head-commit <sha>`)를 적는다. 셋 중 하나라도 없으면 아래 P2 pass 가 `I-AC` 로 거부된다. 새 head 에서 게이트를 다시 적었으면 `ac_check` 도 그 head 로 다시 적는다(route 가 «P2 수용조건 대조 미완» 으로 알려 준다). 조건이 바뀌지 않았으면 대조 리뷰는 다시 받지 않는다. 이 말은 태그 단 시험과 그 `<test_root>/` 도우미도 그대로일 때만이다. `ac_check` 가 시험 지문을 적고, 대조 리뷰가 본 지문과 다르면 route 가 «대조 리뷰 뒤 태그 단 시험이나 그 test/ 도우미가 바뀌었다» 로 막는다. 그때는 `"$AC_TRACE" delta` 가 고른 바뀐 시험만 정본 «다시 받는 검토» 대로 다시 받는다.
- **그다음 P2 pass**: `dlp set-phase <t> <rev> P2 pass --side logic`(UI 절반이면 `--side ui`). 게이트가 실제 초록이고 RED 증거가 기록됐고 **키 노출 preflight(6단계)까지 통과**했을 때만 적는다. 두 절반이 pass 인데 최신 P2 gate 가 GREEN 이 아니면 validate 가 거부한다(`I-M`).
  ⚠️ 이 `GREEN` 이 `ci.remote` 의 빠른 모드나 로컬 `gates` 결과라면 **되먹임 통과**지 PR 게이트 통과가 아니다 — 프로젝트의
  추가 검사(경계 가드·lint 검증·i18n·라이선스·gitleaks·web 빌드 등)가 빠져 있을 수 있다. 권위 있는 게이트는 P7(`/pr`)이
  `ci.remote` full(없으면 `gates` 전부)로 돌리고 **그 커밋 sha 의 CI 상태 = success** 로 확인한다. 둘을 같은 말로 쓰지 마라.
- 다음 액션은 `dlp route` 가 정한다(P2 가 끝나면 `visual-verify`, Phase 3 — 기존 스킬 호출).
- route 가 «완료 전 head-bound 게이트/리뷰 증거 보강 필요 (R3/R12)» 로 이 스킬을 부르면 코드를 고칠 일이 아니라 최종 head 를 묶을 일이다. 절차는 develop-looping-process «완료 직전 — head 를 묶는다».

> **주의 — P3 은 스스로 기록되지 않는다.** `visual-verify` 는 진행판을 모르는 스킬이다. Phase 3 를 태운 뒤 **P3 결과를 `dlp set-phase … P3 … --clean-streak <n>`·`dlp add-evidence … review --phase P3 …` 로 기록하는 건 오케스트레이터 `develop-looping-process` 의 몫**이다(visual-verify PASS 시 기록, FAIL 시 visual-verify 루프).

## 강제 / 금지 (가드)

- **게이트가 초록이 아니면 미완.** analyze(경계 규칙 포함)/test 중 하나라도 빨가면 Phase 3 진입 금지 — 되돌아가 고친다. **에스컬레이션(§1b): 같은 게이트 실패를 3회 고쳐도 안 초록이면 자동 반복을 멈추고 사람에게 올린다** — lint 규칙·템플릿·스펙 충돌일 수 있다(코드만 붙잡지 않는다).
- **한 단계 아래만 호출 · 순수 Dart · DS-first · 치수 두 갈래(padding·간격은 절대값, 그 밖은 screenutil)** 를 어겼으면(경계 규칙/코드리뷰가 잡든 안 잡든) 되돌아가 고친다. `// ignore:` 로 lint 우회하지 않는다(정당한 port 예외만 사유 주석과 함께).
- **버그를 고치면 실패부터 하는 회귀 테스트(`@Tags(['regression'])`)** 를 붙여 초록 확인하고 네 결과(2단계)까지 본다 — "고쳤다"만으로 넘어가지 않는다.
- **새 의존성은 채택셋 밖 추가 금지**(freezed 금지 포함). 필요하면 `ref.dependencies` 갱신 제안부터.
- **승인된 State·Cubit 공개 API 를 임의 변경 금지** — 바꿔야 하면 멈추고 Phase 1 재승인. 재승인 문의는 [결정 페이지](../_shared/decision-page.md) 로 올린다(무엇을 왜 바꿔야 하는지 + 그대로 두면 어떻게 되는지를 선택지로, 추천안 하나에 `기본`). 답이 오기 전엔 스펙을 고치지 않는다.
- **커밋·push·브랜치 전환 안 한다**(작업 브랜치 유지 — 배치 모드는 자기 브랜치 커밋만 허용, ↑ «배치 모드». 단독 실행은 `_shared/stage-lead.md` «지킬 것» 4 의 커밋과 게이트용 push 만 허용, ↑ «단계 담당»). Figma·QA 캡처 산물 커밋 금지.
- **메타 루프(§12).** 구현 중 결함을 잡으면 "코드만 고치고 끝"이 아니라 *하네스(lint·템플릿·게이트)가 막을 수 있었나?* 를 묻고, 가능하면 추가해 다음 기능엔 자동 차단되게 한다.
