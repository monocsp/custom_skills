---
name: device-capture
description: iOS 실기기(iPhone) 화면을 캡처한다 — release·profile·TestFlight 배포본도 된다. '실기기 캡처', '아이폰 화면 찍어줘'. 시뮬레이터면 simctl io screenshot. iOS **실기기**(iPhone) 화면을 빌드 모드와 무관하게 캡처한다 — profile·release 배포본(Firebase App Distribution·TestFlight)도 된다. marionette 는 debug 전용이고 idb·flutter screenshot·devicectl 은 iOS 17+ 에서 전부 막혀서, pymobiledevice3 의 DVT 경로만 남는다. 트리거 — "실기기 캡처", "실기기 스크린샷", "아이폰 화면 찍어줘", "release 빌드 화면 캡처", "profile 빌드 캡처", "배포본 화면 확인", "TestFlight 앱 화면 캡처", "Firebase 배포본 스크린샷", 그리고 시뮬이 아닌 **실제 기기**에서 화면을 확인해야 할 때. 시뮬레이터면 이 스킬이 아니라 `simctl io screenshot` 을 쓴다.
---

# /device-capture — 실기기 화면 캡처 (빌드 모드 무관)

## 이 스킬이 존재하는 이유

실기기 캡처 경로가 iOS 17+ 에서 **줄줄이 막혔다**(iPhone 13 mini · iOS 18.5 에서 확인).

| 경로 | 결과 | 이유 |
|---|---|---|
| `marionette` `take_screenshots` | **debug 만** | profile 에선 `RenderObject.debugNeedsPaint` 가 `LateInitializationError` — debug 전용 필드다. 연결·탭은 profile 에서도 된다 |
| `flutter screenshot --type=device` | ❌ | *"Screenshot not supported for \<기기\>"* — Flutter 가 iOS 실기기 네이티브 캡처를 지원 안 함 |
| `flutter screenshot --type=skia` | ❌ | *"Cannot capture SKP screenshot with **Impeller** enabled"* — 이 앱은 Impeller 라 원천 봉쇄 |
| `idb screenshot` | ❌ | `com.apple.mobile.screenshotr` **service is invalid** — iOS 17+ 에서 이 서비스가 죽음 |
| `xcrun devicectl` | ❌ | 서브커맨드에 screenshot 이 **없다**(copy/info/install/…/uninstall 뿐) |
| **`pymobiledevice3 developer dvt screenshot`** | ✅ | DVT instrumentation 경로. **빌드 모드 무관** |

즉 **release·profile 배포본 화면을 보려면 이 경로뿐이다.** 릴리즈는 `AppLog.seq` 가
`kDebugMode` 가드로 통째로 지워져 로그가 0줄이라, 화면이 유일한 증거가 되는 경우가 많다.

## 쓰기

```bash
bash .claude/skills/device-capture/scripts/shot.sh <out.png>
```

끝이다. **`sudo` 불필요** — pymobiledevice3 10.11+ 는 iOS 17+ 개발자 명령에 대해
no-root 유저스페이스 터널을 자동으로 띄운다(경고 한 줄이 나오는데 정상이다).

여러 장을 시간 간격으로 찍으려면:

```bash
bash .claude/skills/device-capture/scripts/burst.sh <출력디렉토리> <장수> [간격초]
```

### 「버벅인다」를 재려면 — 스틸이 아니라 영상이 필요하다

⚠️ **스틸 연사로는 못 잡는다.** 장당 10~20초라 500ms 급 현상은 프레임 사이로 빠져나간다.
릴리즈/프로파일 빌드에서 프레임 단위로 봐야 하면 **기기에서 제어센터 화면 기록**을 찍게 하고
그 파일을 가져온다(USB 미연결이면 AVFoundation 에도 안 잡혀 이 경로가 유일하다).

```bash
bash .claude/skills/device-capture/scripts/pull_recording.sh [out.mp4]   # /DCIM 최신 영상 회수
python3 .claude/skills/device-capture/scripts/find_stalls.py <video> [최소정지초]
```

`find_stalls.py` 는 30fps 로 펴서 **직전 프레임과 픽셀이 완전히 동일한** 구간을 센다.
그래야 「대기 중이라 정적인 화면」과 「렌더가 아예 안 도는 프레임」이 갈린다 — 후자만 결함
후보다. ⚠️ 축소 폭을 너무 줄이면 미세 모션이 «정지»로 오검출된다(기본 180px 는 스크린
전환 판정용이고, 판정이 걸리면 폭을 키워 다시 재라).

⚠️ **영상 시각과 로그 시각을 «지속시간이 알려진 두 지점»으로 동기화하라.** 예: 홈 진입은
`프롭 노출` → `불 공개` 가 계약상 정확히 750ms 라(등장 페이드 250 + 요구③ 500) 그 간격을
영상에서 찾으면 오프셋이 ±30ms 로 잡힌다. 런치 이미지가 걷히는 프레임을 앵커로 쓰면 안 된다
— 네이티브 런치 구간 길이는 실행마다 1.5초씩 흔들린다.

## 준비 (한 번만)

```bash
pipx install pymobiledevice3     # brew 에는 없다
```

기기 쪽 요건 둘. 둘 다 이미 켜져 있으면 확인만 하고 넘어간다.

- **Developer Mode ON** — `pymobiledevice3 amfi developer-mode-status` 가 `true` 여야 한다
- **이 Mac 을 신뢰** — 잠금 해제 상태에서 케이블 연결 후 「신뢰」

## 함정

- **⚠️ 호출마다 터널을 새로 만들어 10~20초 걸린다.** 연속 캡처는 `burst.sh` 로 한 프로세스에서
  돌려라. 매번 스크립트를 새로 부르면 터널 비용을 장수만큼 낸다.
  (`pymobiledevice3 remote tunneld` 로 재사용하면 빨라지지만 **sudo 가 필요**하다.)
- **⚠️ `developer screenshot` 은 쓰지 마라 — "Deprecated API"** 다. iOS 17+ 에서 죽은 그
  `screenshotr` 경로라 실패한다. 반드시 `developer **dvt** screenshot` 이다.
- **⚠️ 번들ID 가 같으면 채널이 서로 덮어쓴다.** `flutter run --flavor dev` 와 Firebase App
  Distribution dev 배포본이 **둘 다 `com.example.app.dev`** 다. 로컬 실행을 한 번 올리면 배포본이
  사라진다(그 반대도). 어느 쪽이 설치돼 있는지는 서명자로 가른다 —
  `pymobiledevice3 apps list` 의 `SignerIdentity` 가 `Apple Distribution: …` 이면 배포본,
  `Apple Development: …` 이면 로컬 빌드다.
- **⚠️ 앱이 「멈춘」 것처럼 보이면 죽은 것과 구분해라.**
  `pymobiledevice3 developer dvt process-id-for-bundle-id <id>` 가 PID 를 주면 살아 있는 것이고,
  `pymobiledevice3 crash list` 로 크래시 여부를 본다.
  ⚠️ 10.11.0 에는 `crash list` 가 없다(종료코드 2). 목록은 `pymobiledevice3 crash ls`, 가장 최근 기록은
  `pymobiledevice3 crash parse-latest --match '^Runner'` 로 읽는다. 기록의 시각이 증상 시각과 맞는지 본다.
  옛 기록을 이번 크래시로 읽기 쉽다. 파일로 남기려면 `crash pull <빈 폴더>` 를 쓴다. `crash clear` 는 기기의 기록을 지우니 쓰지 않는다.
- **상태바가 없는 캡처 = Flutter 가 첫 프레임을 아직 못 그렸다**(네이티브 LaunchScreen). Dart
  로직 문제가 아니라 `runApp` 도달 전이라는 뜻이다 — 이 구분이 원인 추적을 크게 줄인다.

## 조작은 어떻게 하나

이 스킬은 **캡처만** 한다. 화면을 넘기려면:

- **debug** — `marionette` 로 탭·입력·핫리스타트까지 전부 된다(`QA_MODE=true` 필수)
- **profile** — `marionette` **연결·탭은 되고 캡처만 안 된다.** 조작은 marionette, 캡처는 이 스킬로 나눠 쓴다
- **release** — 인-엔진 드라이버가 봉인돼 조작 불가. 사람이 만지고 이 스킬로 찍는다

## 산출물

`.qa/` 아래에 두고 **커밋하지 마라**(용량 bloat — `no-commit-figma-qa-artifacts` 규칙).
