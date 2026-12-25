---
name: ga4-instrument
description: "특정 기능·지점에 GA4 이벤트를 코드로 심는다. 'X 기능의 Y 지점에 GA4 달아줘', '이 표/CSV 대로 GA4 심어줘'. 기획자용 문서는 (프로젝트에 있으면) ga4-planner-doc. 특정 기능의 특정 지점에 GA4 분석을 마찰0·실수0으로 심는다. 메인 에이전트가 Agent 툴로 4개 서브에이전트(flow-analyzer → placement-advisor → safety-checker → verifier)를 순차 스폰해 ① 플로우 분석 ② 어디에 무엇을 심을지 의견 ③ PII·레이어·네이밍·5중 가드 검증 ④ 구현 후 게이트·계약테스트·DebugView 확인까지 돈다. 프로젝트의 GA4 계획 문서(설정 refs.analytics_plan — architecture/implementation-plan/decisions/event-naming)가 있으면 그것을 단일 출처로 강제하고, 없으면 이 본문의 결정 트리·가드 목록이 최소 규칙이다. 트리거 — \"X 기능의 Y 지점에 GA4 달아줘\", \"여기에 분석 이벤트 심어줘\", \"이 화면/버튼 GA4 계측\", \"애널리틱스 붙여줘\". 또는 기획자 CSV(트래킹플랜)를 주며 \"이 표/CSV 대로 GA4 심어줘\"(모드 B — CSV 검증→코드생성→등록, 예외처리 포함). 또는 (프로젝트에 ga4-planner-doc 이 있으면) 그 스킬이 기획자용 화면 문서에서 뽑은 트래킹 플랜으로 \"기획 문서대로 GA4 심어줘\"(모드 C — 화면 흐름 분석은 그 문서의 다시 대조 결과로 대신한다). 심은 뒤에는 ⑤ 단계에서 dev 디버그 빌드의 ga4 디버그 로그로 «그 화면을 지날 때 그 값으로 한 번 나가는지» 를 확인한다(프로젝트에 ga4-log-verifier 에이전트가 있으면 그 에이전트가. GA4 로는 보내지 않는다)."
---

# /ga4-instrument — GA4 계측을 4스테이지 서브에이전트로 심기

> 정책: **대화가 압축된 뒤에는 이 파일을 다시 연다.** 압축 뒤에는 이 파일의 앞부분(약 5,000토큰)만 다시 붙어서 «완료 기준»·«주의» 같은 뒤쪽 절이 빠질 수 있다.
> 명령을 묶고 출력을 줄이는 방법은 [토큰을 아끼는 작업 방식](../_shared/token-thrift.md)을 따른다.

> **경로·도구 규약.** 아래 `<feature_root>`·`<core_root>`·`<app_root>`·`<test_root>`·`<private>`·`tool.*`·`ref.*` 는 하드코딩된
> 값이 아니라 **조회 결과**다. 프로젝트마다 다르므로 시작할 때 한 번 묻는다.
>
> ```bash
> SK=<이 스킬 폴더>/..                                   # 스킬 루트
> DLP="$SK/develop-looping-process/scripts/dlp.py"
> python3 "$DLP" paths    # layout.feature_root= layout.core_root= layout.app_root= layout.test_root= ref.analytics_plan= tool.analytics_plan= ci.remote= …
> python3 "$DLP" gates    # 게이트 명령
> ```
>
> | 키 | 뜻 | 없으면 |
> |---|---|---|
> | `refs.analytics_plan` | GA4 계획 문서 폴더(기본 `{impl}/../analytics-ga4`). 안에 `architecture.md`·`implementation-plan.md`·`decisions.md`·`event-naming.md`·화면 추적 계획·`event-catalog.md`·`planner-pipeline-plan.md` | 이 본문의 결정 트리·③ 체크리스트·GA4 공식 한도가 최소 규칙이다. 첫 계측이면 사람에게 `event-naming.md` 부터 만들지 묻는다 |
> | `tools.analytics_plan` | 기획자 CSV 검증 도구(원본 `dart run tool/analytics_plan/plan_tool.dart <csv>` — 종료코드 1 = 위반) | B1·C1 검증을 ③ safety-checker 의 1·3 항목으로 행마다 대조한다(서브에이전트 1, Read 전용) |
>
> `<analytics_plan>` 은 `ref.analytics_plan` 의 값이다. 재료 표의 `implementation-plan.md` 같은 이름은 그 폴더 안 문서다.
> 아래 «코드 seam» 의 클래스·파일 이름(`AnalyticsService`·`ScreenViewTracker`·`AnalyticsParams` 등)은 원본 프로젝트의 배치다. 스테이지 ① 이
> 이 프로젝트에서 실측한 이름이 다르면 실측한 것을 쓴다. 에러 타입은 `AppError`/`AppErrorKind` 로 적는다(실제 이름은 `ref.app_rules`·코드에서 찾는다).
> DS 컴포넌트 이름은 `ref.design_system`(컴포넌트 레지스트리)에서 찾는다.

> 정책: GA4 는 **재발명 금지**다. 이벤트 카탈로그·validator·5중 가드·네이밍·PII 규칙이
> 계획 문서에 굳어 있으면(아래 §재료) 이 스킬은 그 규칙을 **강제·적용**할 뿐, 새 패턴을 만들지 않는다.
>
> 정책: 이 4스테이지(flow-analyzer→placement-advisor→safety-checker→verifier)는 **비투표 순차 특화 파이프라인**이라
> 공유 `isolated-adversarial-verifier`(P5·P6 용 다수결 워커)를 쓰지 않는다 — **메인 에이전트가 Agent 툴로 서브에이전트를 직접 스폰**해
> 돌린다(각 스테이지 프롬프트는 이 본문에 내장). 별도 워크플로 파일은 없다.
> 스테이지 사이 산출물은 메인 에이전트가 받아 다음 스테이지 프롬프트에 끼워 넣는다.
>
> 정책: 이 스킬이 도는 동안 **git 상태 변경 금지** — `checkout`/`switch`/`branch`/`commit`/`stash` 안 한다.
> 분석 스테이지(①②③)는 **Read 전용**. 구현은 ③ 승인 후 메인 에이전트가 하고, ④ 가 검증한다.

## 언제 도나 — 세 입력 모드

- **모드 A (자유형식):** "X 기능의 Y 지점에 GA4 달아줘" · "이 화면/버튼 계측" · "분석 이벤트 심어줘". → 스테이지 ①(flow-analyzer)부터.
- **모드 B (CSV 트래킹플랜):** 기획자가 채운 CSV 를 주며 "이 표/CSV 대로 GA4 심어줘". → 아래 **§입력 모드 B** 절차(스테이지 ①을 CSV 파싱+검증으로 대체하고, 이벤트별로 ②③④).
- **모드 C (기획 문서의 트래킹 플랜 — 프로젝트에 `ga4-planner-doc` 스킬이 있을 때만):** `ga4-planner-doc` 이 기획자용 화면 문서(spec.json)에서 «새로 수집» 항목을 CSV 로 뽑았고
  그 문서를 코드와 다시 대조한 결과가 있을 때. → 아래 **§입력 모드 C**(① 대신 대조 결과, ②③ 은 기능마다 한 번).

어느 쪽이든 골격은 같다: **검증 → 배치(어디에 무엇을) → 구현 → 게이트 → 로그 확인(⑤).** 대상이 모호하면 1줄만 되묻는다.

## 입력 모드 B — CSV 트래킹플랜 (기획자 표 → 등록)

배경·포맷은 `ref.analytics_plan` 의 `planner-pipeline-plan.md`(있으면 — §2.2 포맷 · §2.4 lint · §2.5 흐름 · §2.10 교차검증).
없으면 아래 칸 이름이 최소 포맷이다. 기획자 칸(`무엇을`·`언제`·`왜 알고 싶나`·`같이 알고 싶은 것`)은
평문이고, 기술 칸(`기능`·`종류`·`이벤트명`·`파라미터`)은 개발자/AI가 채운다.

### 모드 B 절차

**B0. CSV 확보** — 경로/첨부 확인. 없으면 → '예외: CSV 없음'.

**B1. 검증(가드 사전판) — 통과해야 진행.**
```
<tool.analytics_plan> <csv>     # 원본: dart run tool/analytics_plan/plan_tool.dart <csv>. 없으면 위 표의 «없으면»
```
종료코드 1(위반)이면 **멈춘다.** 어느 행·무슨 위반(PII 키·자유텍스트·예약어·형식·40자 초과)인지 + 안전대안
(예: `comment_text`→`has_comment`, 민감 점수 원값→`score_bucket` 버킷)을 보고하고 **고친 CSV를 다시** 받는다.

**B2. 개발자 칸 채우기(비었으면).**
- `이벤트명` 비면 AI가 `기능_action`(snake·≤40·예약어 아님)으로 작명.
- `파라미터` 비면 `같이 알고 싶은 것`(평문)을 `키=후보1|후보2`로 번역 — **후보 필수**(자유텍스트 금지), 민감 점수=버킷, bool→`1`/`0`. 허용목록(`AnalyticsParams.all`) 밖 키는 도구가 «새 키 제안» 으로 알린다. 그 키를 쓰기 전에 장부 `<specs>/analytics/ga4_registry.json`(프로젝트에 있으면)에서 같은 뜻의 공용(shared) 키로 바꿀 수 있는지 보고, 안 될 때만 `AnalyticsParams`·장부 등록 대상으로 남긴다(event-naming §3.1).
- 채운 CSV로 **B1 재검증.**

**B3. 이벤트별 배치·안전 검증 — 스테이지 ②③ 재사용.**
CSV 각 행을 결정트리로 분류(행동/화면/탭)하고, 스테이지 ②(placement-advisor)·③(safety-checker) 프롬프트에
**그 행(무엇을·언제·기능·파라미터)**을 넣어 돌린다. ③ 가 BLOCK 이면 그 이벤트만 멈추고 보고(주로 PII·레이어).
**발화 위치(cubit·분기)가 `언제`로 안 잡히면 1줄 되묻는다.**

**B4. 구현 — 기존 §구현 절차.** 행동=클래스+(새 키→`AnalyticsParams`)+cubit `track()`(+미주입이면 module/app 배선)+`allEvents`+blocTest · 화면=GoRoute `name:` 만 · 탭=공유 `UiTapEvent`.

**B5. 검증 — 스테이지 ④ verifier.** 게이트 + 계약·완전성 + blocTest + grep. 끝나면 CSV `status`를 `implemented`로.

### 모드 B 예외 처리

| 상황 | 처리 |
|---|---|
| **CSV 없음** | "기획자 표(CSV) 주세요 — 양식은 `ref.analytics_plan` 의 planner-pipeline-plan §2.2(없으면 위 B2 칸 이름)". 단발 1개면 모드 A(자유형식) 전환 제안. |
| 필수 헤더 칸(`기능`·`종류`·`이벤트명`·`파라미터`) 빠짐 | 도구가 알려줌 → 칸 보완 요청. |
| 검증 위반(PII·자유텍스트·예약어·형식·한도) | **멈춤.** 행+위반+안전대안 보고 → 고친 CSV 재요청(B1). 절대 위반 채로 구현 안 함. |
| 개발자 칸 비어 있음(기획자만 채움) | AI가 B2로 채움. 발화위치 애매하면 1줄 되물음. |
| 이미 있는 이벤트(중복) | `allEvents`·`<f>_events.dart` 실측 → 중복이면 스킵하고 보고. |
| cubit 이 `AnalyticsService` 미주입 | `<f>_module.dart`+`app.dart` 배선까지(구현 절차). |
| 한 CSV에 이벤트 여러 개 | 이벤트별로 B3~B4 반복. |
| GA4 콘솔 설정(`key_event`·맞춤측정기준·user property) | 코드 아님 — 장부 `planned` 에 적고 "콘솔에서 사람이 켜야 함(소급 불가)"을 PR 본문 체크리스트로 남김. 등록은 dev 속성부터, 사용자에게 하나씩 묻는다. |

## 입력 모드 C — 기획 문서에서 나온 트래킹 플랜

> 이 모드는 프로젝트에 `ga4-planner-doc` 스킬(기획자용 화면 문서·`tracking_plan.py`)이 있을 때만 쓴다. 없으면 모드 B 로 받는다.

`ga4-planner-doc` 은 기획자용 화면 문서의 원본(spec.json)에 항목마다 개발자용 짝(dev 칸: 이벤트·파라미터·언제·보내는 곳)을 두고,
`tracking_plan.py` 로 «새로 수집» 항목을 CSV 로 낸다. 칸은 모드 B 와 같고, 비고에 항목 키(예 `s3-q1`)·표시·보내는 곳 후보가 붙는다.
그 문서를 코드와 다시 대조한 결과(원본은 `ga4-plan-auditor` 에이전트, 보통 `<private>/handoff/ga4-recheck-<날짜>/results/`)가
항목마다 지금 흐름과 «정한 것을 붙일 자리»(파일:줄)를 이미 적어 두었으므로 스테이지 ① 을 다시 돌리지 않는다.

**C0. 재료 확보.** CSV 와 대조 결과 둘 다 있어야 한다. 없으면 `ga4-planner-doc` 으로 돌려보낸다(dev 칸이 빈 «새로 수집» 항목이
남아 있으면 `tracking_plan.py` 가 종료코드 1 로 알려 준다).

**C1. 검증.** `<tool.analytics_plan> <CSV>` — B1 과 같다. 위반이면 멈춘다.

**C2. 스테이지 ① 생략.** 대조 결과가 ① 출력을 대신한다. 단 대조한 커밋 뒤에 그 기능 코드가 바뀌었으면
(`git log <대조 커밋>..origin/<base> -- <feature_root>/<f>/` 가 비지 않으면) 그 기능만 ① 을 다시 돌린다.

**C3. ②③ 은 기능마다 한 번.** 한 기능(feature)의 행을 모두 ② 프롬프트의 [대상] 에 넣고 그 기능의 대조 결과를 ① 출력 자리에 붙인다.
③ 은 ② 결과를 모두 받아 한 번에 본다. 행마다 네 단계를 따로 띄우지 않는다(15행이면 60명이 된다).

**C4. 구현.** §구현 절차와 같다. 새 파라미터 키는 `AnalyticsParams` 등록과 함께 «GA4 관리 화면의 맞춤 측정기준 등록» 을
PR 체크리스트에 적고 장부 `planned` 에 한 줄 더한다(등록 전에 쌓인 값은 소급되지 않는다). 새 키보다 장부의 공용 키를 먼저 찾는다. 정수 값은 맞춤 측정기준으로 잡히지 않으니 문자 값(구간 이름)을 쓴다.

**C5. 확인.** ④ verifier 다음에 ⑤ 로그 확인을 돈다. ⑤ 의 시나리오는 CSV 행의 «언제» 와 «파라미터» 로 만든다.

**C6. 문서 돌려 적기.** 머지한 뒤 spec.json 의 그 항목 표시를 «이미 수집» 으로 바꾸고 dev 칸에 이벤트 클래스를 적는다.
기획자용 문서는 `ga4-planner-doc` 의 «문서를 고친다» 로 다시 만든다.

## 완료 상태는 셋으로 나눈다

계측 PR 의 완료는 «코드 검증»(게이트·⑤ 로그 확인) · «콘솔 등록»(dev, prod 따로) · «보고서 확인» 셋으로 나눠 적는다.
prod 등록이 필요한 지표는 prod 등록을 확인하기 전까지 «계측 완료» 로 적지 않는다. 등록은 dev 에서 먼저 하고,
prod 는 사용자 지시가 있을 때 한다. 새 키를 고르는 판단 사례는 [references/key-decision-cases.md](references/key-decision-cases.md) 에 있다.

«보고서 확인» 에서 이벤트나 값이 안 보이면 보내는 쪽부터 한 층씩 확인하고, 앞 층이 맞기 전에는 다음 층을 의심하지 않는다.

- ① 앱 로그: ⑤ 의 `[APP_SEQ] ga4` 줄에 그 이벤트와 키가 있는지 본다. 없으면 코드 문제다.
- ② 수집: 수집을 켠 빌드에서 보낸 것인지(로컬 dev 는 꺼져 있다), dev·prod 가운데 맞는 속성을 보는지, 데이터 필터가 거르지 않는지 본다.
- ③ 등록: 이벤트는 있는데 파라미터가 `(not set)` 이거나 목록에 없으면 맞춤 정의가 등록됐는지, 등록 전에 쌓인 값인지 본다.
- ④ 처리 시간: 표준 보고서·탐색은 늦게 반영되므로, 보냈거나 등록한 지 48시간이 안 지났으면 결함으로 적지 않는다. «보고서 확인» 은 미확인으로 두고 다시 볼 날짜를 적는다.

## 하네스 재료 (단일 출처 — 스테이지가 참조할 정확한 섹션)

모든 스테이지는 아래를 ground truth 로 삼는다. 눈대중·기억 금지 — 규칙은 항상 이 문서들이 SSOT.

| 재료 | 경로 | 무엇을 |
|---|---|---|
| 결정 트리 · 5중 가드 · recipe | `<analytics_plan>/implementation-plan.md` **§3**(§3.0 결정트리, §3.4 5중 가드) | 어디에 무엇을 심나 / 어떤 가드가 어떤 실수를 잡나 |
| Q1~Q7 확정 결정 | `implementation-plan.md` **§1 표** + `decisions.md` | 카탈로그 위치·ui_tap 주체·동의·login_method·dwell 정책 |
| 새 이벤트 추가 워크플로(6스텝) + validator | `architecture.md` **§9** | 클래스 1개 추가 절차 + `_validate` 규칙 |
| 아키텍처(레이어·카탈로그·DI·user property) | `architecture.md` **§5·§7·§8·§12** | 발화 주체·체류시간 |
| **화면 추적(screen_view)** | 화면 추적 계획 문서(원본 `screen-view-plan-<날짜>.md`) **§2** + `<core_root>/telemetry/screen_view_tracker.dart` 머리말 | 라우트·가상 화면 두 길·판정 우선순위. ⚠️ `architecture.md §6`·`implementation-plan.md §3.1` 의 `navigatorObserver`/`FirebaseAnalyticsObserver` 설계는 **대체됐다** — 그쪽을 따르지 않는다 |
| 네이밍 · 파라미터 · PII · user property 단일출처 | `event-naming.md` **전문**(§1 이름·§3 파라미터·§4 한도·§5 예약어·§6 PII·§7 user property·§9 체크리스트) | 모든 이름/키/값 판정 |

코드 seam(원본 프로젝트의 배치 — 기본 경로 `lib/core`·`lib/feature`·`lib/app`·`test`. 스테이지 ①이 이 프로젝트에서 항상 재실측):

이미 깔린 것(재발명 금지 — grep 으로 실측 후 그대로 쓴다):
- `<core_root>/telemetry/analytics_service.dart` — `abstract interface class AnalyticsService`(`track`/`screenView`/`setEnabled`/`setConsent`/`setUserId`/`setUserProperty`). 순수 Dart. ⚠️ `screenView` 는 feature 가 부르지 않는다 — 부르는 자리는 `ScreenViewTracker` 하나.
- `<core_root>/telemetry/screen_view_tracker.dart` — **GA4 `screen_view` 의 유일한 발화 지점**. 라우터 observer 로 전환을 받아 «지금 보이는 화면» 하나만 보낸다(팝업·이름 없는 페이지·`go()` 중간 페이지 제외, 연속 중복 제거). 라우트가 아닌 전체 화면은 두 길로 받는다 — cubit 이 `ScreenLayers`(`screen_layers.dart`, 순수 Dart port · 상태에서 계산하면 `ScreenLayerSync`)로, 또는 그리는 위젯을 `AnalyticsScreenLayer`(`analytics_screen_layer.dart` — 그려진 라우트에 붙는다)로. 이름은 `analytics_screens.dart` 레지스트리(예: 설정 화면·상세 화면·온보딩 스텝 등).
- `<core_root>/telemetry/analytics_event.dart` — `abstract base class AnalyticsEvent`(`name`/`params`). 서브클래스는 공통 `events/ui_tap_event.dart`(`UiTapEvent`) 외에 feature 마다 `<feature_root>/<f>/analytics/<f>_events.dart` 에 있다 — 목록은 계약 테스트 `allEvents` 가 정본(grep 으로 실측).
- `<core_root>/telemetry/analytics_event_validator.dart` — **validator(가드 ⑤ 코어)**: name 형식/40자/예약접두사/**예약 이벤트명**(`reservedAnalyticsEventNames` — `notification_open` 같은 GA4 예약명을 쓰면 수집이 0건이 된다)/REPLACE_ME, params allowlist+PII 키 denylist+`String|num`.
- `<core_root>/telemetry/analytics_params.dart` — **키 allowlist**(`AnalyticsParams.all` — 정본은 그 파일). 새 키는 여기 + `all` 에 등록하고, 장부 `<specs>/analytics/ga4_registry.json` 의 `keys` 에도 한 줄 더한다(원본은 `ga4_registry_test.dart` 가 둘을 맞춘다).
- `<specs>/analytics/ga4_registry.json` — **GA4 장부**(원본 프로젝트의 배치. 없으면 `event-naming.md` 의 키 목록으로 대신한다): 키마다 뜻·`analysis`(dimension|metric|bigquery_only)·`reuse`(shared|dedicated), dev·prod 콘솔 등록 현황, 등록 예정(`planned`), 칸 한도. 새 키보다 여기서 공용 키를 먼저 찾는다.
- `<core_root>/telemetry/firebase_analytics_service.dart` — 실 SDK 구현. `track` 은 try/catch 자기흡수(throw 안 함) — `unawaited` 안전의 전제.
- `<core_root>/telemetry/noop_analytics_service.dart` — web/dry-run/테스트 무동작.
- `<app_root>/app.dart` — `RepositoryProvider<AnalyticsService>.value(value: analytics)` 노출(cubit 이 `context.read` 로 받음).
- `<app_root>/router/app_router.dart` — **`observers: [screenTracker.observer, appRouteObserver]`**(트래커는 `app.dart` 의 앱 전역 단일 인스턴스), GoRoute `name:` 전부 부여됨 → screen_view 작동 중. 새 라우트는 `name:` 만 채우면 됨(`require_goroute_name` lint 강제). 명령형 `MaterialPageRoute` 는 `RouteSettings(name:)` 필수(`<test_root>/app/screen_view_wiring_contract_test.dart`).
- 가드: 프로젝트 린트(원본 `harness_lints`)의 `no_firebase_analytics_outside_telemetry`·`require_goroute_name`, 게이트의 firebase 격리 grep(`dlp gates`·`tool.local_ci`), 린트 fixture 검사(`tool.verify_lints`), `<test_root>/core/telemetry/analytics_event_contract_test.dart`(계약테스트 `allEvents` + **완전성 검사**: 미등록 이벤트는 게이트가 막음).
- 카탈로그 문서(사람용 거울): `<analytics_plan>/event-catalog.md`.

아직 없는 것(필요할 때 신설):
- `<core_root>/telemetry/analytics_user_property.dart`(user property key enum — 인터페이스엔 `setUserId`/`setUserProperty` 있으나 typed wrapper 미생성).
- 계측 대상 feature 의 `<feature_root>/<f>/analytics/<f>_events.dart`(아직 없는 feature 만 — 그 feature 를 계측할 때 생성).

> **현 단계 주의:** 프로젝트의 GA4 도입 단계는 저마다 다르다. 스테이지 ①은 항상 위 seam 을 grep/Read 로
> **실측**해 "이미 있는 것 vs 신설할 것"을 그 시점 기준으로 다시 확인한다(문서의 GAP 표는 스냅샷이라 드리프트 가능).

## 결정 트리 (모든 스테이지가 공유하는 1장)

`implementation-plan.md §3.0` 의 트리. 대상 지점을 이 셋 중 하나로 분류하는 게 ①②의 핵심:

```
새 상호작용에 분석을 붙여야 하나?
├─ ① 화면에 "들어왔다" (라우트 진입/페이지 전환)
│     → 아무 이벤트도 안 짠다. ScreenViewTracker 자동 screen_view. GoRoute 에 name: 만.
│       라우트가 아닌 전체 화면(오버레이·카메라 줌·단계)이면 AnalyticsScreens 에 이름 선언 +
│       그 cubit 이 ScreenLayers.show/hide(예: 셸·포커스·온보딩 cubit).
│       다른 라우트 위에 그려지거나 위젯이 노출의 주인이면 그 위젯을 AnalyticsScreenLayer 로 감싼다
│       (예: 안내 레이어 위젯 — ⚠️ 페이드 아웃 중인 자식 안이 아니라 스위처 바깥에서).
├─ ② 의미 있는 액션 (저장 성공/실패·가입완료·에러 — result/error_kind 가 의미 있는 것)
│     → cubit 이 typed 이벤트 발화: 이벤트클래스 1개 + cubit 분기 unawaited(track) + 계약테스트 등록.
└─ ③ 평범한 탭 (설정 아이콘·닫기·메뉴 — 결과 없음)
      → 새 이벤트 안 만든다. 공유 UI 인프라(DS)가 ui_tap + params (500종 한도 보호).
```

## 절차 — 메인 에이전트가 Agent 툴로 4스테이지 순차 스폰

각 스테이지는 **별도 서브에이전트 1개**로 스폰한다(Agent 툴, `general-purpose` 류). 프롬프트는 아래 블록을
**그대로** 복사해 머리에 `[대상] feature=<…>, 지점=<…>` 를 채우고, **직전 스테이지의 출력을 통째로** 붙인다.
서브에이전트 결과(텍스트)를 메인이 받아 다음 스테이지로 넘긴다. ①②③ 은 Read 전용, ④ 만 실행을 검증한다.

스테이지 게이트: **③ safety-checker 가 BLOCK 을 내면 멈춘다.** 메인이 ② 안을 고쳐 ③ 을 다시 돌린다.
PASS 가 나야 구현 → ④.

---

### 스테이지 ① flow-analyzer (스폰: 서브에이전트 1)

목적: 대상 feature 의 플로우를 상세 분석해 ②가 판단할 재료를 만든다. **코드를 안 바꾼다(Read 전용).**

> 서브에이전트 프롬프트(이 블록째 복사):
>
> ```
> 너는 GA4 계측의 flow-analyzer 다. 대상: feature=<FEATURE>, 계측 지점=<지점 설명>.
> repo: 이 워킹디렉토리. git 상태 변경 금지(Read/Grep 전용, checkout/commit 금지).
>
> 할 일 — 아래를 실측(Read/Grep)해 보고하라:
> 1. 레이어 플로우: <feature_root>/<FEATURE>/ 의 ui_page → cubit(메서드·상태union) → repository(ApiResult<T>) →
>    provider 를 따라가며(경로는 layout.feature_root — 기본 lib/feature), 대상 지점이 흐름의 어디에 해당하는지 지목한다. (cubit 의 public 메서드 시그니처를
>    그대로 인용 — ②가 발화 자리를 정확히 찍게.)
> 2. 사용자 여정: 사용자가 이 지점에 "어디서 들어와(source) 무엇을 하고(action) 어디로 가나". 진입 경로
>    후보(home/push/deep_link/retry_button 등)를 적는다.
> 3. 상태·분기: cubit 의 성공/실패 분기를 나열한다. 실패는 AppError(프로젝트의 에러 타입) 의 kind/actionKind 가 무엇이 될 수 있는지
>    (error.kind.name / actionKind.name 후보)까지. 재진입 가드(if (state.isLoading) return) 위치도.
> 4. 의미 있는 액션 후보: 이 지점에서 "기록할 가치 있는 행동"을 결정트리 ①/②/③ 로 분류한다(화면진입/의미액션/평범탭).
>    각 후보에 대해: 분류 + 이유 + (②면) 성공/실패 양쪽 발화 필요 여부.
> 5. 데이터 민감도 스캔: 이 플로우가 다루는 값 중 PII·민감 자유텍스트(이메일·닉네임·토큰·memo·사용자가 직접 쓴 글·
>    건강 같은 민감 정보·raw backend msg)가 무엇인지 미리 식별한다(③ 안전검증의 입력).
> 6. 현 seam 실측: 이 feature 의 cubit 이 이미 AnalyticsService 를 주입받는지, 라우트에 name:/observers 가 있는지,
>    <feature_root>/<FEATURE>/analytics/ 가 있는지 grep 으로 확인해 "이미 있음/신설" 을 표로.
>
> 참조(읽고 따르라 — ref.analytics_plan 폴더, 없으면 이 스킬 본문의 결정 트리): implementation-plan.md §3.0(결정트리),
>   architecture.md §5(레이어)·§7(발화 주체), event-naming.md §6(PII).
>
> 출력: 위 1~6 을 간결한 구조로. 추측 금지 — 실측한 파일:라인 근거를 붙여라. 코드는 안 바꾼다.
> ```

메인은 ①의 출력을 그대로 보관해 ②에 넘긴다.

---

### 스테이지 ② placement-advisor (스폰: 서브에이전트 2)

목적: ①을 받아 **결정 트리대로** "어디에 무엇을(이벤트명·params·user property)" 심을지 구체안을 낸다.

> 서브에이전트 프롬프트(머리에 ①출력 전체를 붙여 복사):
>
> ```
> 너는 GA4 계측의 placement-advisor 다. 대상: feature=<FEATURE>, 지점=<지점 설명>.
> 아래는 flow-analyzer(①)의 출력이다:
> <① 출력 전체>
>
> 할 일 — 결정 트리(implementation-plan §3.0)로 각 후보를 닫고 구체 배치안을 내라:
> A. 분류 확정: 각 후보를 ①화면진입 / ②의미액션 / ③평범탭 중 하나로 못 박는다.
>    - ①화면진입 → 이벤트 0개. 라우트면 "GoRoute 에 name:'<page>_page' 추가" 만 적는다(트래커 observer 는
>      이미 배선). 라우트가 아닌 전체 화면이면 AnalyticsScreens 에 이름 선언 + cubit 상태가 곧 화면이면
>      ScreenLayers.show/hide, 그려지는 자리가 따로면 AnalyticsScreenLayer(라우트 자신의 다른 모습이면
>      .routeVariant) — 화면 추적 계획 문서 §2. cubit 이 ScreenOpened 류를 또 쏘지 말 것(중복 = 데이터 2배).
>    - ②의미액션 → 이벤트 클래스 1개를 설계한다(아래 형식). 성공/실패 양쪽 발화 여부 명시.
>    - ③평범탭 → 새 이벤트 금지. 공유 UI 인프라의 UiTapEvent(feature/location/element params)로. (Q2 동결:
>      feature page 가 FirebaseAnalytics 직접 호출 금지 — context.read<AnalyticsService>().track(UiTapEvent(...)) 만.)
> B. 이벤트 설계(②마다): 다음을 표로 제시.
>    - name: feature_action, snake_case, ≤40자 (event-naming §1). 화면진입이면 이 칸 없음.
>    - 발화 위치: 어느 cubit 의 어느 메서드, 성공/실패 어느 분기. unawaited(_analytics.track(...)).
>    - params: 키는 AnalyticsParams.* 상수만(리터럴 금지). 공통 어휘(feature/source/location/element/method/
>      result/error_kind/action_kind/origin) 우선(event-naming §3). 값은 String|num 만(bool→1/0). PII·사용자가 쓴 글
>      금지 — 민감 점수는 버킷(예 score_bucket=low|mid|high)만. error_kind/action_kind 는 AppError enum .name.
>      → 새 키가 필요하면 먼저 <specs>/analytics/ga4_registry.json 에서 같은 뜻의 reuse:shared 키를 찾아 쓴다.
>      없을 때만 "AnalyticsParams 에 등록할 키" 로 따로 표시하고(allowlist·장부 갱신 대상), 측정기준이면
>      속성마다 남은 칸(limits − 등록 − planned)을 함께 적는다(event-naming §3.1,
>      판단 사례 = 이 스킬의 references/key-decision-cases.md).
>    - 카탈로그 위치(Q1 동결): 공통이면 <core_root>/telemetry/events/, feature 고유면
>      <feature_root>/<FEATURE>/analytics/<FEATURE>_events.dart.
>    - 계약테스트 등록: <test_root>/core/telemetry/analytics_event_contract_test.dart 의 allEvents 리스트에 추가할 인스턴스.
> C. user property(해당 시): event-naming §7 의 키(원본 7개: auth_state/login_method/push_opt_in/app_flavor/
>    app_locale/notification_enabled/onboarding_done)만. 값은 문자열(bool 금지: push_opt_in='granted'|'denied').
>    소유 cubit·발화 시점 지목(Q4: login_method=마지막 성공, AuthCubit 소유).
> D. 한도 점검: 이벤트당 params ≤25, 새 이벤트가 500종 한도에 합당한지(버튼마다 새 이벤트 금지 → ui_tap 으로).
>
> 참조: implementation-plan §3.0/§3.3, architecture §9(새 이벤트 6스텝)·§5.4(카탈로그·AnalyticsParams), event-naming 전문.
> 출력: A~D 를 구현 가능한 구체안으로(파일경로·클래스명·params 표·발화 위치 라인 후보). 코드는 안 바꾼다.
> ```

메인은 ②의 출력(배치안)을 보관해 ③에 넘긴다.

---

### 스테이지 ③ safety-checker (스폰: 서브에이전트 3)

목적: ②안을 적대적으로 검증한다. **하나라도 걸리면 BLOCK** — 메인이 ②를 고쳐 재검증.

> 서브에이전트 프롬프트(②출력 전체를 붙여 복사):
>
> ```
> 너는 GA4 계측의 safety-checker 다. 아래는 placement-advisor(②)의 배치안이다:
> <② 출력 전체>
> (참고로 ①flow-analyzer 의 민감도 스캔: <①의 5번 출력>)
>
> 할 일 — 다음을 전수 검증하고 항목마다 PASS/BLOCK + 사유를 내라. 하나라도 BLOCK 이면 전체 결론 = BLOCK:
> 1. PII·민감정보 누출(event-naming §6): params/값/user property 어디에도 email·name·nickname·token·
>    memo·사용자가 직접 쓴 글·건강 같은 민감 정보·raw backend msg·자유입력이 없나. 민감 점수는 버킷(score_bucket 등)만인가. PII 키
>    denylist 에 걸리는 키 0인가 — **denylist 의 SSOT 는 `<core_root>/telemetry/analytics_event_validator.dart`
>    의 `_piiDenylist`**(목록을 여기 옮겨 적지 말 것 — 드리프트 방지, 그 파일을 Read 해 대조).
> 2. 레이어 위반(architecture §7·§5): UI 가 직접 발화하지 않나(의미액션은 cubit 발화, 평범탭만 공유 UI 의 ui_tap).
>    feature 코드가 firebase_analytics 를 직접 import 하지 않나(반드시 AnalyticsService.track 경유). cubit 이
>    repository 우회로 analytics 를 받되 그건 무상태 부수효과 port 예외로 허용되는 범위인가.
> 3. 네이밍·한도(event-naming §1·§4·§5): name 이 ^[a-z][a-z0-9_]*$, ≤40자, feature_action 인가. 예약 접두사
>    (_/firebase_/ga_/google_/gtag.) 회피했나. 예약 이벤트명(screen_view/session_start/first_open/error 등)
>    재정의 안 했나. GA4 추천 이벤트(login/share 등)에 이미 있는 걸 중복 정의하지 않았나. params ≤25, 키 ≤40자,
>    문자열 값 ≤100자. user property ≤25개·이름 ≤24자·값 ≤36자.
> 4. screen_view 중복(architecture §6.3): 화면진입을 cubit 이벤트로 또 쏘지 않나(ScreenViewTracker 전담). 라우트가
>    아닌 전체 화면은 `ScreenLayers.show/hide` 또는 `AnalyticsScreenLayer` 로만 알리나(`analytics.screenView` 직접 호출 금지). 바텀시트는 화면이 아니다.
> 5. 성능·안전: 발화가 unawaited fire-and-forget 인가(UI 전이 블록 금지). track 구현 자기흡수(throw 안 함)에
>    의존하는 게 맞나. dwell 을 넣었다면 프레임마다 일 안 하고 Clock 주입·<1000ms 컷·flutter 의존 0 인가(Q6).
> 6. 5중 가드 통과(implementation-plan §3.4): ① 키가 AnalyticsParams.* 상수인가(리터럴 0) ② feature 의
>    firebase_analytics import 0(custom_lint/grep 대상) ③ 값 String|num(bool 드롭 트랩 회피, hasNote?1:0)
>    ④ 계약테스트 allEvents 리스트 등록 예정인가 ⑤ blocTest 로 cubit 발화·PII-없음 검증 예정인가.
>    REPLACE_ME 잔존 이벤트명이 없나(scaffold 유래).
>
> 참조: implementation-plan §3.4(가드)·§6(리스크), architecture §9(validator)·§10(PII 강제), event-naming §4·§5·§6.
> 출력: 1~6 각 PASS/BLOCK + 사유. 마지막 줄에 "RESULT: PASS" 또는 "RESULT: BLOCK — <고칠 것 목록>".
> ```

③ 가 BLOCK 이면 메인은 ②를 수정(또는 ②서브에이전트 재스폰)해 ③을 다시 돌린다. **PASS 후에만** 구현.

---

### 구현 (메인 에이전트가 ②③ 승인안대로 — 서브에이전트 아님)

③ PASS 후 메인이 직접 구현한다(이때만 파일 쓰기 허용). architecture §9 의 6스텝을 따른다:

1. (②면) 이벤트 클래스 추가 — `<feature_root>/<f>/analytics/<f>_events.dart`(공통이면 `core/telemetry/events/`).
   params 키는 `AnalyticsParams.*` 상수만, 값 `String`/`num`(bool→`1`/`0`). 새 키는 `AnalyticsParams` + `all` 집합에 먼저 등록.
2. cubit 분기에서 `unawaited(_analytics.track(XxxEvent(...)))`. 성공/실패 분기에 `result`/`error_kind` 포함.
   cubit 이 `AnalyticsService` 미주입이면 `<f>_module.dart`의 `<f>Blocs({required AnalyticsService analytics})` +
   `app.dart` 호출처까지 배선(`HapticPort` 류 직접 주입, step-down 예외).
3. (①면) `GoRoute` 에 `name:'<page>_page'` 추가(트래커 observer 는 이미 배선돼 있다 — 새로 끼우지 않는다).
   라우트가 아닌 전체 화면이면 `AnalyticsScreens` 에 이름 선언 + `ScreenLayers.show/hide` 또는 `AnalyticsScreenLayer`
   (화면 추적 계획 문서 §2). 선언만 하고 안 쓰면 `analytics_screens_contract_test.dart` 가 막는다.
4. (③평범탭이면) 공유 UI 인프라가 `context.read<AnalyticsService>().track(UiTapEvent(...))`. feature page 직접 발화 금지.
5. 계약테스트 `<test_root>/core/telemetry/analytics_event_contract_test.dart` `allEvents` 에 인스턴스 등록.
6. cubit `blocTest` 에 `RecordingAnalytics` fake 로 발화·PII-없음 verify 추가.

---

### 스테이지 ④ verifier (스폰: 서브에이전트 4 — 구현 후)

목적: 구현이 실제로 동작하는지 독립 검증. **자기 구현 자평 금지 — 별도 서브에이전트로 적대 검증.**

> 서브에이전트 프롬프트(②안 + 구현 변경 요약을 붙여 복사):
>
> ```
> 너는 GA4 계측의 verifier 다. 메인이 아래 안대로 구현했다:
> <② 승인안 요약> / <변경된 파일 목록>
> repo: 이 워킹디렉토리. git 상태 변경 금지.
>
> 할 일 — 실제로 잘 됐는지 검증하고 PASS/FAIL 을 내라:
> 1. 게이트 green: 다음을 실행해 결과를 보고. (codegen 모델 변경 있었으면 build_runner 먼저.)
>      ci.remote 가 있으면 그 명령, 없으면 `python3 "$DLP" gates` 가 출력한 명령을 순서대로 전부
>    실패 줄을 그대로 인용. (전체가 무거우면 최소 flutter analyze + 해당 feature/telemetry 테스트.)
>    원격 게이트는 보통 푸시된 커밋만 검사하니 커밋·푸시가 먼저다. 운영 규칙은 그 도구의 문서를 따른다.
> 2. 계약테스트: <test_root>/core/telemetry/analytics_event_contract_test.dart 가 새 이벤트를 포함해 green 인지.
>    이벤트명 ≤40·정규식·예약접두사·allowlist·String|num·REPLACE_ME-reject 가 실제로 통과/차단되는지.
> 3. cubit blocTest: 해당 feature 의 cubit_test 가 RecordingAnalytics 로 "올바른 이벤트 발화 + PII 없음
>    (containsKey('memo') isFalse 류)"을 검증하는지.
> 4. 가드 grep 회귀: <feature_root>/ 에서 firebase_analytics import 0건인가
>      grep -rn "package:firebase_analytics" <feature_root>/   → 0건이어야
>    화면 계측이었으면 라우트에 name: 이, 라우트 아닌 화면이면 ScreenLayers/AnalyticsScreenLayer 선언이 실제로 들어갔는지 grep.
> 5. DebugView 체크리스트(런타임 — 실행 가능하면): **로컬** dev 빌드는 ENABLE_ANALYTICS=false 라 SDK 수집은 꺼지나
>    track 호출 자체는 흐른다(원본: 테스터에게 배포한 dev 빌드는 빌드 스크립트가 수집을 켰다 — 프로젝트 설정을 확인). 눈으로 흐름을 보려면 DevLoggingAnalytics(있으면)/로그로 확인. 실기 DebugView 는
>    prod 토글/디버그 플래그(adb setprop debug.firebase.analytics.app / -FIRDebugEnabled)로 확인하는 절차만 안내
>    (이 스킬에서 prod 빌드 강행하지 말 것 — 절차만 체크리스트로).
>
> 참조: architecture §11(테스트)·§13(토글 검증)·§3(DebugView), implementation-plan §3.4(가드)·Phase3 DoD.
> 출력: 1~5 각 PASS/FAIL + 근거(명령 출력 발췌). 마지막 줄 "RESULT: PASS" 또는 "RESULT: FAIL — <남은 것>".
> ```

④ 가 FAIL 이면 메인이 고치고 ④ 를 다시 돌린다. PASS 면 ⑤ 로 간다.

---

### 스테이지 ⑤ 로그 확인 (④ 뒤, 기기 — 프로젝트에 `ga4-log-verifier` 에이전트가 있으면 그 에이전트)

목적: 계약 테스트와 blocTest 는 «그 메서드를 부르면 그 이벤트가 나간다» 까지만 본다. 실제 화면을 지날 때 그 메서드가 불리는지,
한 번만 불리는지, 값이 맞는지는 실행해 봐야 안다. 원본 dev 디버그 빌드는 수집이 꺼진 채로(dev 설정 ENABLE_ANALYTICS=false)
이벤트마다 `[<앱>_SEQ] ga4 — <이름> {<파라미터>}` 를, 화면마다 `[<앱>_SEQ] ga4 — screen_view <화면>` 을 콘솔에 찍었다
(analytics 서비스 구현의 assert 안, 앱 로그 헬퍼). 이 줄로 판정하고 GA4 에는 아무것도 보내지 않는다. 이 프로젝트의 줄 형식은
analytics 서비스 구현에서 확인한다. 그런 줄이 없으면 ⑤ 는 «못 돌림» 으로 적고, 디버그 로그 한 줄을 더할지 사람에게 묻는다.
⚠️ 테스터 배포용 dev 빌드가 수집을 켜는 프로젝트면 그 빌드로 확인하지 않는다.

1. **시나리오 표를 만든다(메인).** 행마다 준비(로그인·DEV 메뉴 토글·목 서버·오류 주입), 손짓 순서(`qa_*` 키), 기대 줄
   (이벤트 이름 + 파라미터 부분 일치, 의미 있으면 횟수·순서), 나오면 안 되는 줄(중복 발화, 모으지 않는 값)을 적는다.
   실패 분기는 프로젝트에 `qa-defect-repro` 스킬이 있으면 그 오류 주입 레시피로, 없으면 목 서버·DEV 메뉴 토글로 만든다.
2. **기기를 정한다(메인).** 새로 만들면 `tool.worktree_teardown` 이 있으면 그 도구의 기기 만들기(원본 `sim-create --worktree <워크트리> --name <이름> --device "<기종>"`)로
   만든다(소유 장부에 남아야 정리된다). 없으면 `xcrun simctl create <이름> "<기종>"` 로 만들고 UDID 를 적어 둔다. 다른 세션이 쓰는 기기는 쓰지 않는다.
3. **프로젝트에 `ga4-log-verifier` 에이전트가 있으면 한 명 띄운다.** 프롬프트에는 워크트리 절대경로, UDID, 시나리오 표만 준다. 빌드가 겹치지 않게 하기,
   로그 자르기, 판정, 앱과 `flutter run` 정리는 그 에이전트 정의에 있다. 없으면 메인이 그 기기에 dev 디버그 빌드를 `flutter run` 으로 띄우고,
   시나리오 행마다 손짓 전후로 콘솔 줄을 잘라 기대 줄·나오면 안 되는 줄을 대조한다. 끝나면 `flutter run` 을 끝내고 앱을 내린다.
4. **FAIL 은 고치고 그 시나리오만 다시 돌린다.** «못 돌림» 은 이유를 PR 본문에 적는다. 기기를 다 쓰면 메인이 끄고 지운다.

## GA4 수집 목록 보고서 — 형식

계측을 심거나 바꾼 뒤 사용자가 GA4 보고서를 달라고 하면 아래 «GA4 수집 목록» 형식으로 쓴다. 완성 예시는
[`references/ga4-report-example.html`](references/ga4-report-example.html)(설정 화면 v1.0, 가상의 값으로 채운 예)이다. 스타일 블록과 클래스 이름을 그대로 가져다 쓴다.

절 순서는 바꾸지 않는다.

1. 머리: 제목 «<기능> GA4 수집 목록», 한 줄 소개, 색 범례(초록 추가 · 파랑 수정 · 빨강 삭제나 더는 보내지 않음 · 검은 글자 그대로), 비교 기준(변경 전·후 커밋이나 배포 태그).
2. 요약 숫자 카드: 추가 · 수정 · 삭제 · 그대로 둔 이벤트 수와 GA4 관리 화면에 새로 등록한 정의 수.
3. «흐름에서 어디서 보내나»: 사용자가 지나가는 단계마다 그 단계에서 보내는 이벤트 칩.
4. «알고 싶은 것별로 보는 법»: 기획 요청 항목마다 볼 이벤트와 값, 원래 있었는지 이번에 생겼는지. 기획 요청 목록이 없으면 그렇다고 밝히고 이벤트 값으로 답할 수 있는 질문을 적는다.
5. «화면별로 보면»: 화면마다 실제 캡처에 빨간 번호 핀을 찍고, «번호 · 알고 싶은 것 · 사용자가 하는 일 · 보내는 이벤트와 싣는 값» 표를 붙인다. 보내지 않는 조작(흐린 행, 바깥 눌러 닫기)도 번호를 주고 «보내지 않음» 으로 적는다.
6. «이번에 추가·수정한 이벤트»: 이벤트마다 카드 하나, «값 이름 · 값 · 이번 변경» 표.
7. 삭제했거나 더는 보내지 않는 이벤트, 그리고 «그대로 둔 이벤트» 표.
8. «실제 로그로 본 전후»: dev 디버그 빌드의 `[APP_SEQ] ga4` 줄을 전·후로 놓고 이번에 생긴 부분을 초록으로 칠한다. 이벤트별 기기 로그 건수 표를 붙인다.
9. «GA4 관리 화면에 등록한 것»: 맞춤 정의 표와 관리 화면 캡처. dev·prod 각각의 개수 변화와 교차 검증 결과를 적는다.
10. «알아 둘 점»: 세는 기준, 보내지 않는 경우, 서버 문제로 값이 치우칠 수 있는 곳, 확인하지 못한 것.

보고서 공통 규칙과 맞추려고 참고 보고서와 다르게 하는 것:

- 표는 옆으로 스크롤시키지 않는다. 참고 보고서의 열 최소 폭(`.scr .tw table td:nth-child(n)`)을 풀고 `overflow-wrap:anywhere` 로 접는다. 프로젝트에 보고서 화면 폭 검사기(`tool.report_layout_check`)가 있으면 완성본이 그 검사를 통과해야 한다([`../_shared/report-visual.md`](../_shared/report-visual.md)).
- 캡처는 WebP data URI 로 넣는다. GA4 관리 화면 캡처의 계정 이름·메일 표시는 가린다.
- 기기에서 만들 수 없는 화면은 위젯 시험으로 실제 화면 코드를 그려 넣고 캡션에 그렇다고 적는다. Figma 시안을 넣었으면 «Figma 시안(기기 캡처 아님)» 이라고 적는다.
- 변경 전 로그를 다시 돌리지 않았으면 «전» 줄은 «변경 전 코드가 싣던 값(실행 로그 아님)» 이라고 밝힌다. 기기 로그로 보지 못한 이벤트는 건수 0 과 함께 «시험으로만 확인» 이라고 적는다.
- 완성본은 Artifact 로 발행하고 URL 을 장식 없이 한 줄로 준다.

## 완료 기준 (DoD)

- [ ] ③ safety-checker RESULT: PASS (PII·레이어·네이밍·screen_view·5중 가드 전부 통과).
- [ ] ④ verifier RESULT: PASS (게이트 green + 계약테스트 + blocTest + grep 회귀).
- [ ] ⑤ 로그 확인 표에 FAIL 이 없다. «못 돌림» 이 남았으면 그 이유를 PR 본문에 적었다.
- [ ] 의미액션이면: 이벤트 클래스 1개 + cubit unawaited(track) + 계약테스트 등록 + blocTest. 화면이면: GoRoute `name:`(라우트) 또는 `AnalyticsScreens` + `ScreenLayers`/`AnalyticsScreenLayer`(라우트 아닌 전체 화면). 평범탭이면: 공유 UI `UiTapEvent`.
- [ ] `<feature_root>/` 에 `firebase_analytics` 직접 import 0. params 키 전부 `AnalyticsParams.*` 상수. 값 `String`/`num`.
- [ ] PII·민감 자유텍스트 0(민감 점수는 버킷만). 화면진입 중복 발화 0.

## 주의

- 분석 스테이지(①②③)는 **Read/Grep 전용**. 구현은 ③ PASS 후 메인만, ④ 가 검증.
- 규칙 충돌·모호 시 항상 재료 문서가 SSOT — 이 스킬 본문이 아니라 그 섹션을 인용해 판정한다.
  단 화면 추적은 화면 추적 계획 문서와 트래커 코드가 SSOT 다(원본에서 옛 observer 설계 문서는 대체됐다).
- 새 deps 금지(`firebase_analytics` 만). 멀티백엔드 fan-out 안 함(Q7 — 인터페이스 분리로 확장만 열려 있음).
- 한국어 보고/PR 본문은 `korean-writing` 규칙으로 쓴다. PR 은 [`pr`](../pr/SKILL.md) 스킬(게이트 초록 sha 강제).
