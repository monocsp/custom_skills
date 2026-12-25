---
name: sim-video-record
description: iOS 시뮬레이터 화면을 영상(mp4)으로 녹화해 데모/핸드오프 산출물을 만든다. "시뮬레이터 영상 찍어줘", "플로우 녹화해줘", "데모 영상 만들어". iOS 시뮬레이터 화면을 영상(mp4)으로 녹화해 데모/핸드오프 산출물을 만든다. marionette 로 시나리오를 드라이브하면서 simctl 로 녹화하되, 속도감은 후처리로 짜내지 않고 폴링 없는 클린 녹화로 죽은시간을 애초에 안 만든다(긴 대기만 캡). 트리거 — "시뮬레이터 영상 찍어줘", "플로우 녹화해줘", "동작하는거 영상으로", "데모 영상 만들어", "gif/mp4로 캡처", "속도감 있게 녹화".
---

# /sim-video-record — 시뮬레이터 플로우 영상 녹화

> 정책: 영상·중간 산출물은 **커밋 금지**(bloat — [[no-commit-figma-qa-artifacts]] 정책과 동일). 작업은 스크래치패드,
> 최종본만 `docs/designs/**`(gitignored)에 둔다.
> 정책: 여러 sim 부팅 시 **UDID 콕 집어** 녹화/조작(다른 세션 침범 금지).

## 핵심 교훈 — 속도감은 녹화 단계에서 만든다

죽은시간(정지 화면)은 **녹화 단계 산물**이다. 드라이브가 스텝마다 `get_interactive_elements`/스크린샷으로
다음 탭 대상을 찾고(폴링), 넉넉잡아 고정 sleep 을 걸면 그 시간이 그대로 정지 프레임으로 박힌다. 실제로 재 보면
원본 영상의 대부분이 정지였고, 그걸 후처리 `mpdecimate`(정지 프레임 제거)로 지웠더니 정지뿐 아니라 **터치 반응·전환·타이핑
애니까지 뭉텅 잘려** 점프컷투성이가 됐다. `setpts=N/(30*TB)` 가 원본 VFR 타임스탬프를 전부 버리고 살아남은 프레임을
30fps 로 촘촘히 재배치하기 때문이다 — "대기만 사라지고 애니는 원속도"라는 말은 틀렸다.

그래서 순서를 뒤집는다: **후처리로 짜내지 말고, 녹화에서 죽은시간을 애초에 안 만든다.**

## 표준 절차

1. **목적 선택** — 빠른 데모 = `mock`, 실서버 증빙 = `be`.
2. **리허설** — 폴링해가며 tap 키 시퀀스·분기·스텝별 settle 시간·postcondition 을 확정(녹화 안 함).
3. **앱 상태 reset** — 리허설과 같은 시작점으로.
4. **폴링 없는 클린 녹화** — 리허설에서 확정한 `qa_*` 키만 직접 연타. 녹화 루프 안에서
   스크린샷·`get_interactive_elements`·LLM 스텝 판단 **금지**.
5. **BE 만 readiness polling** — mock 은 폴링 0. be 는 AI 대기 구간에서만 저빈도로 필요한 키만 확인.
6. **모든 액션·AI wait 에 monotonic timestamp 기록** — 후처리에서 어디를 캡할지 정하는 정본.
7. **후처리는 시작/끝 trim 이 기본** — 긴 대기는 의미가 확인된 구간만 ≤1s 로 캡(제거 아님).

논리적으로 리허설·녹화 2패스지만, 사람이 두 번 명령할 필요는 없다. 하나의 시나리오 러너가
`rehearse → reset → record` 를 연속으로 돌리면 된다.

## 준비 (녹화 전 체크)

1. **QA_MODE 빌드** — 우상단 DEBUG 리본이 영상에 박히면 못 쓴다. 반드시:
   ```bash
   flutter run --flavor dev --dart-define-from-file=config/dev.json \
     --dart-define=QA_MODE=true [--dart-define=CHAT_SOURCE=be|mock] -d <UDID>
   ```
   첫 화면에서 리본 없음을 확인하고 시작한다(있으면 재빌드).
2. **소스 선택** — 데모 목적이면 **mock 이 최선**(즉시 전환·대기 0·실패 없음). 실서버 증빙이 목적일 때만 `be`
   (⚠️ dev AI 는 긴 턴에서 간헐 실패 → Failure 복원·재시도가 영상에 박힌다. 녹화 전 AI 턴 헬스 프로브 권장 —
   세션 생성→AI 턴 1회를 API 로 쏴 응답시간 확인).
3. **로그인** — BE 필요 시 앱의 QA 등록 코드에서 전체 확장 이름을 확인한 뒤 QA 토큰을 런타임에 주입(`<qa-extension>.setAuthToken`, 토큰 값 인쇄 금지·러너가
   gitignored secret 에서 직접 실음). mock 은 불필요.
4. marionette `connect`(VM ws URL) 확인 — 리허설·녹화를 한 프로세스에서 이어가려면 연결은 **한 번만**.
5. **데모면 상태바를 고정한다** — 구간을 잘라 붙이면 시각이 건너뛰어 편집한 자리가 보인다.
   `xcrun simctl status_bar <UDID> override --time 9:41 --batteryState charged --batteryLevel 100 --wifiBars 3 --cellularBars 4`
   로 켜고, 녹화가 끝나면 `xcrun simctl status_bar <UDID> clear` 로 되돌린다. 안 되돌리면 다음 세션이 9:41 을 실제
   시각으로 읽는다. 표시만 바뀌고 앱이 읽는 시각은 그대로라 시각에 따라 달라지는 화면은 이 명령으로 바뀌지 않는다.
   실서버 증빙(`be`)은 고정하지 않는다. 화면의 시각이 서버 로그와 맞춰 볼 근거이기 때문이다.

## 패스 A — 리허설 (녹화하지 않음)

marionette 를 한 번 연결하고 끝까지 같은 프로세스를 유지한 채, 각 스텝에서 필요한 만큼 폴링한다.

- `get_interactive_elements`(화면 무영향)·필요 시 스크린샷으로 **다음 탭 대상 키**를 확정한다.
- `tap(key:)` 후 다음 상태로 넘어가는 **실제 전환·애니 길이**를 재서 `settle_ms` 로 적는다.
- 이 결과를 시나리오 manifest 로 굳힌다:
  ```yaml
  steps:
    - tap: qa_step_start
      settle_ms: 500
    - tap: qa_step_a
      settle_ms: 350
    - tap: qa_step_send
      settle_ms: 700
    - tap: qa_step_mode
      settle_ms: 500
  ```
- 동적 분기는 manifest 를 분기별로 나눈다(`flow-a.mock.yaml` / `flow-a.be.yaml`).
- be 라면 여기서 AI 턴 응답시간 p95 를 재둔다 — 녹화 패스의 고정 대기값이 여기서 나온다.

## 패스 B — 클린 녹화 (폴링 없음)

1. 앱 상태를 리허설과 같은 시작점으로 초기화한다.
2. marionette 연결·토큰 등 런타임 주입은 **녹화 시작 전에** 끝낸다.
   - **터치 표시를 켠다(QA 빌드 + iOS 시뮬레이터).** marionette `call_custom_extension` 으로 `<qa-extension>.touchIndicator` 를
     `{"action": "on", "minutes": "<녹화 길이에 맞춰 1~15>"}` 로 부른다. 누른 자리에 반투명 원, 끈 길에 옅은 꼬리가 그려져
     영상에서 어디를 만졌는지 보인다. 녹화가 끝나면 `{"action": "off"}` 로 끈다. 끄지 않아도 유지 시간이
     지나면 앱이 스스로 끈다.
   - ⚠️ **사용자가 녹화·GIF·영상을 요청했을 때만 켠다.** 훅 `scripts/touch_indicator_guard.py` 가 사용자의 최근 메시지에 그런 요청이
     없으면 켜기를 막는다(명시적으로 요청받은 경우에만 녹화한다는 규칙). 검증·픽셀 대조 캡처에는 켜지 않는다.
   - 끄는 거리는 칸의 스크롤 길이에 맞춘다. 고정 거리로 빠르게 여러 번 끌면 바닥을 넘겨 당겨져 iOS 바운스가 «혼자 바닥으로 가려는»
     것처럼 보인다.
3. 시작 화면이 준비된 뒤 `recordVideo` 를 켠다:
   ```bash
   xcrun simctl io <UDID> recordVideo --codec h264 --force <scratch>/raw.mp4 &   # MCP: record_video
   ```
4. manifest 를 읽으며 **아래만** 수행한다:
   - `tap(key:)` / `enter_text(key:)` / `scroll_to(key:)`
   - 측정된 짧은 `settle_ms`
5. 녹화 루프 안에서 `get_interactive_elements`·`take_screenshots`·LLM 스텝 판단은 **호출하지 않는다.**
   `tap(key:)` 는 앱 내부에서 위젯 트리를 순회해 그 `ValueKey` 의 hittable element 를 직접 찾아 터치한다 —
   전체 트리 직렬화나 스크린샷 왕복이 없다(트리 탐색 한 번의 가벼운 비용만 든다).
6. **액션·AI wait 마다 monotonic timestamp 를 로그**로 남긴다(아래 후처리 캡의 정본):
   ```text
   12.420 tap_start qa_step_send
   12.467 tap_done  qa_step_send
   13.180 loading_animation_end
   38.710 next_state_ready qa_step_next
   ```
7. 종료:
   ```bash
   # MCP: stop_recording — 내부적으로 killall simctl 계열(stop 신호로 파일을 온전히 닫는다)
   ```

**mock vs be** — mock 은 폴링을 완전히 뺄 수 있다(전환 즉시). be 는 서버 응답이 가변이라 완전 무폴링이 어렵다:
리허설 p95 보다 약간 긴 고정 대기 후 다음 키를 탭하거나, 러너 안에서만 0.5~1s 간격으로 **필요한 키만** 확인한다
(전체 스크린샷 매번 금지). BE AI 응답 8~15s 는 녹화에서 물리적으로 못 없앤다 — 화면인식 죽은시간만 없애고,
실제 AI 대기는 후처리 캡으로 넘긴다.

**transient 상태(로딩 로티 등)를 스틸로도 원하면** 드라이브와 병행해 simctl 버스트 캡처:
```bash
for i in $(seq -w 1 40); do xcrun simctl io <UDID> screenshot burst/f$i.png; sleep 0.25; done &
```
(프레임 파일 크기가 서로 다른 구간 = 애니메이션 재생 중 — 그중 한 장을 증빙으로.)

## ⛔ 금지 규칙

> **최종 데모 영상에 blind `mpdecimate + setpts=N/(fps*TB)` 사용 금지.**
> 이 조합은 원본 VFR timestamp 를 폐기해 터치 반응·전환·저fps 애니메이션의 **실제 지속시간을 보존하지 않는다.**
> `mpdecimate` 는 최종 편집기가 아니라 **정지 후보 분석·썸네일용**으로만 쓴다.

## 후처리 (ffmpeg)

클린 raw 가 전제면 자를 게 거의 없다. 기본은 **시작/끝 여백 trim** 이고, be 의 긴 AI 대기만 캡한다.

**기본 — 시작/끝 trim:**
```bash
ffmpeg -y -i raw.mp4 -ss <START> -to <END> -an -c:v libx264 -crf 20 -preset fast \
  -movflags +faststart out.mp4
```

**긴 대기만 캡(cap) — 제거가 아니라 상한만 씌운다.** 정지를 통째로 지우면 리듬이 사라지고 이음매가 점프컷이 된다.
"앱이 잠깐 처리했다"는 텀은 남기되 긴 구간만 0.8~1s 로 줄인다. 46s 정지(원본 284s→330s) 한 구간을 캡하는 예:
```bash
ffmpeg -y -i raw.mp4 \
  -filter_complex "
    [0:v]fps=30,split=3[v0][v1][v2];
    [v0]trim=start=0:end=284,setpts=PTS-STARTPTS[s0];
    [v1]trim=start=284:end=285,setpts=PTS-STARTPTS[s1];
    [v2]trim=start=330,setpts=PTS-STARTPTS[s2];
    [s0][s1][s2]concat=n=3:v=1:a=0[out]
  " \
  -map "[out]" -an -c:v libx264 -crf 20 -preset fast -movflags +faststart out.mp4
```
- 핵심은 **`fps=30` 을 편집 앞단에 두는 것** — 원본 PTS 기준으로 정지 프레임을 복제해 CFR 로 만들기 때문에
  활성 애니의 실제 지속시간이 유지된다. 이후 각 segment 를 `setpts=PTS-STARTPTS` 로 리셋해 `concat` 한다.
  글로벌 `setpts=N/(30*TB)` 로 재타이밍하지 않는다(그게 점프컷의 원인).
- **캡 값**: 데모 0.8s / BE 증빙 축약본 1.0s / **0s(완전 제거)는 실패 재시도·명백한 오염 구간에만.**
- 캡할 구간(`[S,E]`)은 **드라이버 이벤트 로그 + VFR 프레임 간격**으로 정한다. `ai-message send` 시점부터 자르지 말고,
  터치 반응·로딩 애니가 끝난 뒤 마지막 프레임을 `S`, 응답 UI 가 등장하는 첫 프레임을 `E` 로 잡는다. 자동 후보는
  `E-S > 3s` 만 우선 잡고, 1~3s 는 자연스러운 리듬일 수 있어 기본 보존한다.
  ```bash
  ffprobe -v error -select_streams v:0 \
    -show_entries frame=best_effort_timestamp_time -of csv=p=0 raw.mp4 > frame_pts.txt
  ```
- **구간이 여러 개(예: 30개)면 filter_complex 를 손으로 쓰지 말고** frame_pts + 액션 로그에서
  `[활성 구간 0][정지 1s][활성 구간 1][정지 1s]…[활성 구간 N]` 형태로 **필터 스크립트를 생성**한다.
  실측 기준이면 활성 인터랙션 86.8s 그대로 + 긴 대기 28개×1s ≈ 28s → 최종 ~115~125s.

**품질 확인**은 타일 스틸로 빠르게:
```bash
ffmpeg -y -i out.mp4 -vf "select='eq(n\,100)+eq(n\,400)+eq(n\,800)',scale=300:-1,tile=3x1" -frames:v 1 check.png
```

## 후처리 검수 게이트 (컷 이음매마다 확인)

- [ ] 컷 **전** 터치 리플·버튼 상태 변화가 끝까지 남았는가
- [ ] 컷 **후** 응답 등장 애니메이션의 첫 프레임이 남았는가
- [ ] 활성 인터랙션 구간 길이가 **원본과 같은가**(짜부라뜨리지 않았는가)
- [ ] 이유 없는 1~3초 구간을 자르지 않았는가
- [ ] 모든 제거·캡 구간에 timestamp + 사유가 붙어 있는가
- [ ] raw 원본을 보존했는가

## 목적별 분기

**빠른 데모 = `mock`** — 대기 0·무후처리 우선. 리허설로 키·분기·settle 확정 → 상태 초기화 → 클린 녹화 →
시작/끝 여백만 trim → 시간축 후처리 없음. 실서버라는 사실을 보일 필요가 없다면, be 지연을 녹화해 잘라내는 것보다
mock 으로 처음부터 매끈한 플로우를 얻는 게 낫다. (단 mock 에 없는 소스별 차이 — 서버 응답에 따라서만 나오는 스텝 — 는 별도 시나리오로.)

**실서버 증빙 = `be`** — raw 원본 보관 + 3초 초과 대기만 1s 캡 + 편집 ledger 를 함께 남긴다:
```text
gap-07: raw 284.000–330.000, 46.000s
reason: BE AI response wait
output hold: 1.000s
interaction handles: preserved
```
응답 지연 자체가 증빙이면 raw 만 진짜 증빙이다. 기능 동작만 보이면 되면 raw + 축약본 조합이 좋다.
가장 설득력 있는 납품 = 30~60s mock 데모 + 필요한 BE 턴만 담은 짧은 무편집 클립 + (요청 시) 전체 BE raw.

> 더 결정적으로 가려면 `flutter drive`/`integration_test` 로 플로우를 몰고 그 위에서 recordVideo 하는 길도 있다
> (반복 데모가 제품 자산이 될 때 투자). 단 marionette binding 과 `IntegrationTestWidgetsFlutterBinding` 을
> 동시에 쓸 수 있다고 가정하지 말 것, `pumpAndSettle`/`pump(Duration)` 시간축이 실제와 다를 수 있음, **BE 토큰을
> `--dart-define` 에 넣지 말 것**(컴파일 산출물·로그에 남는다 — 런타임 seam 을 따로 둔다). 지금 용도엔 marionette
> 로컬 시나리오 러너가 더 가볍다.

## 산출물

- 최종본: `docs/designs/demo/<flow>_demo.mp4` (gitignored — 커밋 금지, 공유는 파일 전달로).
- 채팅 보고: 경로 + 길이 + 커버 구간(어떤 플로우가 담겼나) + 원본 대비 압축률. be 증빙이면 편집 ledger 동봉.

## gotchas / 함정 (실측)

- **죽은시간은 후처리가 아니라 녹화에서 줄인다.** 폴링 1회가 5~15초로 찍힌다 — 클린 녹화 패스로 애초에 안 만든다.
- **`recordVideo` VFR 의 긴 프레임 간격 = 파일에 같은 프레임이 수천 장이라는 뜻이 아니다.** 타임스탬프 사이에
  시간이 비어 있을 뿐이다. 프레임 번호만으로 재타이밍하면(`setpts=N/…`) 그 빈 시간이 통째로 사라진다.
- **`select='not(between(t,S,E))'` 뒤에 글로벌 `setpts=N/(30*TB)` 를 붙이지 마라** — 트림은 살려도 재타이밍이 다시
  전체 시간축을 파괴한다. 여러 구간은 `trim + setpts=PTS-STARTPTS + concat` 이 명시적이고 검증하기 쉽다.
- **AI send 시점부터 response 까지 통째로 자르면 로딩 애니도 잘린다.** 실제 freeze 시작점(로딩 애니가 끝난 프레임)을
  기준으로 캡한다. 자동 정지 탐지는 "사용자가 의도적으로 읽는 화면"과 "네트워크 대기"를 구분 못 하니, **드라이버 이벤트
  로그가 의미 판정의 정본**이다.
- **좌표 탭은 기기 크기·키보드·safe area 에 취약하다.** 키가 있는 Flutter UI 는 marionette 직접 키 탭을 유지한다.
- **`simctl recordVideo` 는 터치 손가락 자체를 표시하지 않는다.** 시뮬레이터 창의 «Show Single Touches» 도 영상에 안 담기고,
  marionette 가 넣는 터치는 그 창을 거치지도 않는다. 그래서 QA 빌드의 앱 안 터치 표시(`<qa-extension>.touchIndicator`, 위 패스 B 2)를 켠다.
- **증빙용 편집엔 dissolve 대신 1초 hold + hard cut.** dissolve 는 보기엔 부드럽지만 상태 전환을 숨겨 증빙을 흐린다.
- `simctl io recordVideo` 는 stop 신호(killall)로 끝내야 파일이 온전히 닫힌다 — MCP `stop_recording` 사용.
- 새 기기 첫 녹화 직후 파일 크기 0 이면 1초 기다렸다 다시 확인(비동기 flush).
- 서버 응답에 따라서만 나오는 스텝은 mock 에 없다 — 그 스텝의 실서버 증빙은 그 분기를 타는 BE 시나리오가 필요하다.
- 시뮬 스테일 설치 의심되면 `xcrun simctl uninstall <UDID> com.example.app.dev` 후 재설치.
