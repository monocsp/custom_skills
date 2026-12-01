# 재현 환경 만들기 — 검증된 레시피

> B2(`qa-defect-repro`)가 "그 조건을 어떻게 만드나" 를 물을 때 여는 표. 전부 이 레포에서 **실측된** 것이다.
> 여기 없는 조건이 필요하면 즉흥으로 만들지 말고 사용자에게 묻거나, 만든 뒤 이 파일에 추가한다.

## 0. 첫 실행을 막는 팝업 둘 — 화면을 보기 전에 먼저 지나간다

새로 깐 앱을 띄우면 **①iOS 알림 권한 → ②앱 안 「새로워졌어요」 공지** 순으로 두 번 막힌다. 이걸
모르고 들어가면 스플래시에서 멈춘 것처럼 보이고, 담당마다 같은 자리를 다시 발견한다(1회차 G6 ·
2회차 G29 — 두 회차 연속).

**막을 수 있는 쪽은 미리 막는다.** 알림 권한은 `simctl privacy` 가 지원하지 않는다(그 목록엔
calendar·contacts·location·photos·media-library·microphone·motion·reminders·siri 뿐). 대신 설치
직후·첫 실행 **전에**:

```bash
idb approve <bundle-id> notification --udid <UDID>     # 2026-09-23 SE 실측 — 창이 아예 안 뜬다
```

권한 UX 자체가 검증 대상일 때만 창을 띄워서 누른다.

**떠 버렸으면 순서대로 지나간다.**

| 순서 | 무엇 | 어떻게 |
|---|---|---|
| ① | iOS 알림 권한(시스템 창) | marionette 로는 **안 보인다** — Flutter 표면만 찍기 때문이다. `idb ui describe-all --udid <UDID> --json` 으로 「허용」·「허용 안 함」 라벨을 찾아 중심을 탭한다(정수 좌표만 받는다) |
| ② | 앱 공지 「새로워졌어요」 | Flutter 표면이라 marionette 로 닫는다. ⚠️ 같은 이름(「닫기」)이 뒤 배경에도 붙으니 좌표로 누를 땐 `type==Button` 우선 · **가장 작은 frame** 을 골라라 |

- 탭한 뒤 **사라졌는지 후조건을 확인**한다 — 좌표 탭은 엉뚱한 곳을 눌러도 조용히 성공한다.
- 상세 레시피·companion 소켓 함정은 메모리 `sim-tap-system-ui-idb-recipe`.
- **Xcode 27 맥북에서는 위 idb 명령 앞에 준비가 필요하다.** 옛 idb_companion 1.1.8 은 탭이 rc=0 으로 끝나도 입력이 버려진다. 새 판(1.7.8)을 그 기기 소켓에 띄운 뒤에 탭·스와이프가 된다. 준비·시험 범위는 [sim-input-xcode27.md](../../_shared/sim-input-xcode27.md). 이 문서는 시스템 창(알림 권한) 탭과 `idb approve` 를 새 판에서 시험했다고 적지 않았다.
- **미검증**: ②를 실행 인자로 미리 끄는 define 은 확인하지 못했다. 필요해지면 찾아서 여기 적는다.

## 1. 에러 표면(404 · 오프라인 · 5xx · 타임아웃) — 프록시 필요 없다

`QA_MODE=true` 로 띄우면 marionette 커스텀 익스텐션 4종이 붙는다(`lib/bootstrap.dart` 3중 가드):

| 확장 | 쓰임 |
|---|---|
| `dolo.injectApiError(pathPattern, dioType, statusCode?, method?, once?)` | 실 ApiManager 매핑 경로를 그대로 태운다 |
| `dolo.clearApiError` | **시나리오 사이마다 반드시** (once=false 는 계속 샌다) |
| `dolo.setAuthToken` | 세션 교체 |
| `dolo.setVersionVerdict` | 강제업데이트 표면 |

- `badResponse+404 → notFound` · `connectionError → offline|serverUnreachable` · `badResponse+500 → server`.
- ⚠️ `pathPattern` 을 느슨히 주면 **다른 요청이 once 를 먼저 먹는다**. `inquiry` 말고 `^inquiry/` 로 좁혀라.
- ⚠️ **주입할 path 는 화면 동작이 아니라 실제 호출로 확인해라.** 감정대화 답 제출은
  `POST chat-message` 이고 `…/ai-message` 는 그 뒤 홉이라, ai-message 에 주입하면
  제출이 그냥 성공해 다음 스텝으로 넘어간다(한 사이클 날린 실사고).
- **"캐시가 그린 건가 서버가 그린 건가"** 도 이걸로 가른다 — GET 을 막아 두고 진입해서 뭔가 보이면 그건 캐시다.

## 2. 목(mock) 데이터 시드

- `NOTIFICATION_MOCK=<fixture>` — 알림 목 provider. ⚠️ 진입 시 all-read 가 **자기 시드를 갱신**하므로
  나갔다 다시 들어오면 dot 이 전부 회색이다. 미읽음을 다시 보려면 **핫리스타트**(시드 재생성).
- ⚠️ **문의(inquiry) API 는 목 스위치가 없다** — 항상 dev 실서버다(그래서 `/inquiry/q1` 은 항상 404).
- QA 씸으로 들어오는 define 은 릴리즈 봉인 레지스트리(`scripts/verify_release_seal.py`)에 등록돼 있다.
  새 define 을 만들면 거기에도 분류해 넣어야 게이트가 통과한다.

### 2-1. 자유대화·감정탐색 — 서버 실측 응답(v6)

목 대본(`CHAT_EXPLORE_SOURCE` 기본 mock)은 시안 시나리오라 서버 값의 모양·개수·문구를 대신하지 못한다. 서버가 실제로 준
응답으로 재현하려면 백엔드 연동 문서 v6 의 dev 실측 응답을 쓴다 — 시뮬레이터는 server-response-mock 규칙
`chat-v6-explore-flow.json`·`chat-v6-free-chat.json`(앱은 `CHAT_EXPLORE_SOURCE=be`), Dart 회귀 시험은
`test/core/chat/chat/fixtures/v6/` 와 재생 어댑터. 자세히 `docs/renew-guide/impl/chat-v6-test-data.md`.

## 3. 계정·진행 상태 게이트 (신규 시뮬이 막히는 자리)

- **새 계정은 홈 튜토리얼이 보따리를 막는다.** `qa_home_tutorial_bag_intro_card` 가 전면을 덮고
  아무 데나 탭해도 안 닫힌다 — `qa_home_tutorial_intro_back` 을 눌러야 진행. **감정대화를 한 번 완주**해야
  Step4 코치 3장으로 넘어가고 그 3장을 넘겨야 돌 더미가 보인다.
  카드 문구("돌을 충분히 발견하지 못했어요")는 고정 i18n 이라 **데이터 0건이라는 뜻이 아니다.**
- **모닥불 튜토리얼은 기기당 1회**만 테스트된다(완료 레코드가 별 키에 남아 시드를 무효화).
- **DEV 토글**(마이 > 설정 > DEV 모드)은 켤 때마다 사본 버킷을 비우고 재시드한다 —
  모닥불 **익일 게이트를 우회**하므로 "완료 당일에 ?-통나무" 신고가 오면 **토글 상태를 먼저 물어라.**
- 로그인 전 화면(인트로 등)을 보려면 `DEV_AUTOLOGIN=false` — 아니면 자동로그인이 홈으로 데려간다.

## 4. 시계 · 날짜 경계

- KST 자정 갱신은 `home_page.dart` 의 `_scheduleKstMidnightRefresh()` 한 트리거에 얹혀 있다.
- **자정 재현은 `SystemClock` 과 `ServerTime.sync` 를 둘 다 밀어야** 한다(하나만 밀면 상쇄돼 아무 일도 안 난다).
- ⚠️ BE `created_key` 는 **UTC** 기준이라 KST 0~9시 세션이 전날 버킷으로 접힌다. 날짜 판정은 `created_at`.

## 5. 생체인증 · 권한

- Face ID/Touch ID 는 `/sim-biometric` 스킬로. **메뉴 클릭은 기기 창이 없으면 조용히 무시된다**
  (AppleScript `click` 이 성공한 것처럼 반환해서 몇 시간을 태운 적이 있다).
- 등록 없이는 `getAvailableBiometrics()` 가 `none` 이라 라벨이 "생체 인증"으로 뜬다 — 그게 결함처럼 보인다.
- **iOS 설정 딥링크는 «권한을 한 번 물어본 앱»에만 도착한다** — 안 물어봤으면 설정 **루트**로 떨어진다.
- 알림 권한 프롬프트가 뜨는 유일한 자리는 모닥불 튜토리얼 3/3 인데, 돌이 있는 계정은 그게 스킵된다.

## 6. 강제종료 · 백그라운드 · 딥링크

- `xcrun simctl terminate <UDID> <bundle>` / `launch` — **MCP 로 흉내내지 마라**(lifecycle 이 다르다).
- 딥링크·푸시는 `xcrun simctl push <UDID> <bundle> payload.json` 으로 3상태(포그라운드/백그라운드/종료) 전부.
- 백그라운드 복귀 stale 은 홈 복귀 훅이 갱신하는 피처가 있어 "재진입"과 "홈 복귀"가 다르다.

## 7. 기기 차이

- **SE(667) vs 16 Pro(874)** — 세로 압축(`.h` 오용)·세이프에어리어·다이내믹 아일랜드 침범은 SE 나
  16 Pro **둘 중 하나에서만** 난다. 신고 기기를 모르면 둘 다 찍는다.
- SE 는 2x 라 스크린샷 좌표를 **2로 나눠** 탭해야 한다.
- **iOS 시뮬은 release/profile 을 원천 차단**한다 — AOT 에서만 나는 현상은 `/device-capture`(실기).
- iOS 시뮬 회전은 가속도계를 안 만든다(기울기 현상은 Android 에뮬 `adb emu sensor set acceleration`).

## 8. 관측 함정

- `simctl screenshot` 왕복 3~4초 → **짧은 연출은 못 잡는다**(녹화 후 프레임 추출).
- VFR 녹화는 `frames/fps` 로 시간을 재면 틀린다 — `pts` 를 봐라.
- 녹화본은 색이 틀어져 흰색 세그멘테이션이 죽는다(색 판정은 **정지 캡처**에서).
- `flutter_test` 는 그림자를 끄고 기본 폰트가 박스 글리프다 — 위젯테스트 픽셀 스캔으로 시각 결함을 재지 마라.
