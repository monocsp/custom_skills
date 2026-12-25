---
name: sim-biometric
description: iOS 시뮬레이터에서 Face ID/Touch ID 등록과 성공·실패를 GUI 없이 자동화한다. "Face ID 매칭/실패 시켜줘", "생체인증 테스트". 메뉴를 손으로 누르지 말고 먼저 연다. iOS 시뮬레이터에서 생체인증(Face ID/Touch ID)을 GUI 없이 자동화한다 — 등록/해제 + 인증 성공(match)·실패(nomatch)를 notifyutil 로 쏘고, 앱이 실제로 어떻게 반응하는지 캡처로 검증한다. 시뮬레이터 메뉴(Features > Face ID)는 **기기 창이 없으면 조용히 무시**되므로 이 스킬의 명령을 쓴다. 트리거 — "시뮬레이터에서 페이스아이디", "생체인증 테스트", "Face ID 매칭/실패 시켜줘", "지문 인증 시뮬", "Touch ID 등록", "생체 인증 켜고 확인", "biometric 시뮬레이터", "잠금 해제 생체로 테스트", 그리고 앱잠금·로그인 등 **생체인증이 걸린 화면을 시뮬로 검증**할 때. 생체 관련 화면을 시뮬에서 확인해야 하면 손으로 메뉴를 누르려 하지 말고 먼저 이 스킬을 열어라.
---

# /sim-biometric — 시뮬레이터 생체인증 자동화

시뮬레이터의 Face ID/Touch ID 를 **터미널만으로** 켜고, 인증 성공·실패를 원하는 타이밍에 쏜다.
`local_auth` 같은 실제 OS 프롬프트가 뜨는 경로를 그대로 태우므로, 가짜 port 를 주입하는 것과 달리
**앱이 실전에서 만나는 흐름**을 검증한다.

## 왜 메뉴를 쓰지 않나 (이 스킬이 존재하는 이유)

`Simulator.app` 의 `Features > Face ID > Enrolled` 는 **기기 창이 열려 있어야** 활성이다.
`xcrun simctl boot` 로만 띄우면 창이 없어 하위 항목이 전부 `enabled=false` 가 되는데, 이때
AppleScript `click` 은 **성공한 것처럼 메뉴 항목 참조를 돌려주고 실제로는 아무 일도 안 한다.**
"클릭은 됐다는데 왜 라벨이 안 바뀌지"로 한참 헤매게 되는 함정이다.

아래 `notifyutil` 경로는 창 없이도 동작하고, 결과를 `-g` 로 되읽어 확인할 수 있다.
출처는 wix/AppleSimulatorUtils 의 `setBiometricEnrollment`/`sendBiometricMatch` 구현이다.

## 명령 (정본)

```bash
U=<UDID>   # xcrun simctl list devices booted 로 확인. 여러 대면 반드시 콕 집을 것

# ── 등록 on/off ────────────────────────────────────────────────────────
#  ⚠️ 키는 `BiometricKit_Sim.pearl.enrolled` 가 **아니다**. 아래 키에 값을 -s 로 넣고
#     **-p 로 따로 발행**해야 앱이 알아챈다. -s 만 하면 아무 일도 안 일어난다.
xcrun simctl spawn $U notifyutil -s com.apple.BiometricKit.enrollmentChanged 1   # 0 = 해제
xcrun simctl spawn $U notifyutil -p com.apple.BiometricKit.enrollmentChanged
xcrun simctl spawn $U notifyutil -g com.apple.BiometricKit.enrollmentChanged     # 확인 → … 1

# ── 인증 결과 쏘기 (프롬프트가 떠 있는 동안) ──────────────────────────
xcrun simctl spawn $U notifyutil -p com.apple.BiometricKit_Sim.pearl.match       # Face ID 성공
xcrun simctl spawn $U notifyutil -p com.apple.BiometricKit_Sim.pearl.nomatch     # Face ID 실패
xcrun simctl spawn $U notifyutil -p com.apple.BiometricKit_Sim.fingerTouch.match    # Touch ID 성공
xcrun simctl spawn $U notifyutil -p com.apple.BiometricKit_Sim.fingerTouch.nomatch  # Touch ID 실패
```

`pearl` = Face ID 코드명, `fingerTouch` = Touch ID. 기기가 어느 쪽을 지원하는지는
`deviceTypeIdentifier` 로 갈린다(iPhone SE 계열 = Touch ID).

## 진행 순서

### 1) 대상 기기 고정

여러 시뮬이 동시에 떠 있으면 **남의 세션을 건드릴 수 있다.** 먼저 UDID 를 정하고 모든 명령에 박는다.

```bash
xcrun simctl list devices booted
```

### 2) 등록을 켜고 **앱을 콜드 재시작**

대부분의 앱은 생체 종류를 **부팅 시 한 번** 조회해 캐시한다. 등록만 바꾸고 앱을 그대로 두면
화면이 안 바뀌어 "안 먹었다"고 오판한다.

```bash
xcrun simctl terminate $U <bundle-id>
xcrun simctl launch    $U <bundle-id>
```

### 3) 등록이 실제로 먹었는지 **앱 화면으로** 확인

`notifyutil -g` 가 1이어도 앱이 못 볼 수 있으니 최종 확인은 화면에서 한다. 좋은 신호 두 가지:

- **라벨이 종류로 바뀐다** — "생체 인증"(=`BiometricKind.none` 폴백) → "Face ID"/"Touch ID"
- **생체 진입점이 나타난다** — 잠금 키패드의 생체 퀵키 등, 사용 가능할 때만 그리는 위젯

```bash
xcrun simctl io $U screenshot /tmp/state.png
```

라벨을 문자열로 확인하려면 앱이 debug 로 붙어 있을 때 시맨틱스 덤프가 정확하다
(`ext.flutter.debugDumpSemanticsTreeInTraversalOrder` 의 `label:` 수집). Flutter 앱이면
`visual-verify` 스킬의 `describe` 경로를 그대로 재사용하면 된다.

### 4) 프롬프트를 띄우고 결과를 쏜다

프롬프트는 **앱이 요청해야** 뜬다(진입 시 자동 1회, 또는 생체 버튼 탭). 프롬프트가 뜬 뒤에
`match`/`nomatch` 를 발행한다. 순서가 뒤집히면 아무 일도 안 일어난다.

```bash
# (앱에서 생체 인증을 트리거) …
sleep 1.5                                   # 프롬프트가 올라올 시간
xcrun simctl io $U screenshot /tmp/prompt.png   # 프롬프트가 실제로 떴는지 먼저 확인
xcrun simctl spawn $U notifyutil -p com.apple.BiometricKit_Sim.pearl.match
sleep 2.5
xcrun simctl io $U screenshot /tmp/after.png
```

### 5) 성공·실패를 **둘 다** 본다

한쪽만 보면 "실패해도 통과시키는" 결함을 못 잡는다. 최소 이 셋을 돌린다.

| 케이스 | 쏘는 것 | 기대 |
|---|---|---|
| 성공 | `…pearl.match` | 앱이 인증 성공 경로로 진행 |
| 실패 | `…pearl.nomatch` | **OS 다이얼로그**("얼굴이 인식되지 않음" + 재시도/취소) + 앱은 원래 화면 유지 |
| 실패 후 재시도 | `nomatch` → `match` | 재시도로 성공, 상태가 꼬이지 않음 |

`nomatch` 는 OS 가 재시도 UI 를 띄우므로 **앱이 즉시 실패로 떨어지지 않는 게 정상**이다.
앱 쪽 `failed`/`lockedOut` 분기까지 보려면 취소를 눌러 OS 흐름을 끝내야 한다.

여유가 있으면 취소·잠김(연속 실패)도 본다. 그 분기들은 OS 프롬프트로 재현이 번거로우니,
앱이 생체 port 를 추상화해 뒀다면 **결과 enum 전수는 port 를 주입한 테스트로** 잠그고
시뮬은 성공/실패 두 축만 확인하는 조합이 비용 대비 효과가 좋다.

## 함정

- **⚠️ `killall Simulator` 금지.** 부팅된 기기를 **전부** 내린다 — 다른 세션의 시뮬까지 죽는다.
  Simulator UI 상태가 꼬였으면 기기 단위로 `xcrun simctl shutdown $U` 후 다시 boot 한다.
- **⚠️ 메뉴 AppleScript 는 조용히 실패한다**(위 "왜 메뉴를 쓰지 않나"). 결과를 확인하지 않고
  "클릭 성공"만 보고 넘어가면 그 뒤 모든 판단이 오염된다.
- **⚠️ `-s` 만 하고 `-p` 를 빼먹으면** 값은 바뀌어도 앱은 모른다.
- **⚠️ 등록 후 앱을 재시작하지 않으면** 캐시된 종류가 그대로라 화면이 안 바뀐다.
- **⚠️ 스크린샷 지연**(`simctl io screenshot` 호출당 3~4초)이 짧은 연출을 놓친다. 프롬프트처럼
  오래 떠 있는 건 괜찮지만, 토스트 같은 1.5초짜리는 탭과 캡처를 **한 프로세스**에서 해야 잡힌다.
- **⚠️ 새로 깐 앱의 첫 Face ID 요청에는 인증 창보다 «Face ID 사용 허용» 권한 창이 먼저 뜬다.** `match`·`nomatch` 는
  이 창의 답이 아니다. `simctl privacy` 에는 Face ID 항목이 없어 그 명령으로는 미리 줄 수 없다. 4)의 `prompt.png` 로 어느 창인지
  확인하고, 권한 창이면 «허용» 을 누른 뒤 인증 창이 뜬 것을 보고 쏜다. 앱을 지웠다 깔면 다시 뜬다.
  누르는 도구의 준비는 `../_shared/sim-input-xcode27.md` 에 있다(그 문서는 시스템 창 탭을 아직 시험하지 않았다고 적으니 누른 뒤 캡처로 확인한다).
- 기기 창이 화면에 없어도 이 스킬은 동작한다. 창을 굳이 띄우려다 시간을 태우지 말 것.

## 앱이 생체 port 를 갖고 있다면

시뮬로는 OS 가 주는 결과만 재현할 수 있다(성공/실패/취소). `notAvailable`·`notEnrolled`·
`lockedOut`·플랫폼 오류까지 전수로 잠그려면 port 를 주입하는 단위 테스트가 맞다. 둘은 경쟁이 아니라
역할 분담이다 — **시뮬은 배선이 실제로 이어졌는지, 테스트는 분기가 빠짐없이 처리되는지**를 본다.

## 보고

무엇을 쐈고 화면이 어떻게 반응했는지 **캡처와 함께** 적는다. "성공했다"만 쓰면 다음 사람이 다시
의심하게 된다. 등록 확인(라벨/퀵키), 성공, 실패, 재시도 각각의 캡처를 남기는 게 기본이다.
