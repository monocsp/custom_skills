# 시뮬레이터에 입력 넣기 — Xcode 27 맥북 정본

시뮬레이터 화면을 탭·스와이프해야 하는 스킬(visual-verify, feature-runtime-qa, feature-scenario-audit, designer-handoff-report 등)과
에이전트(sim-chunk-author 가 만든 chunk 를 모는 쪽)가 이 문서를 가리킨다. 도구 판과 동작이 바뀌면 여기만 고친다.

## 1. 무엇이 바뀌었나

Xcode 27 에서 Simulator.app 이 없어지고 Device Hub 로 바뀌었다(`open -a Simulator` 는 실패한다). Device Hub 는 부팅된 기기마다
입력 데몬 `dtuhidd` 를 붙이고(`xcrun simctl spawn <UDID> notifyutil -g com.apple.coredevice.dtuhidd.active` 가 1), 그 뒤로
옛 입력 방식(Indigo HID)은 버려진다. 2022년판 idb(idb_companion 1.1.8, fb-idb 1.1.x)는 이 방식만 알아서, 탭이 rc=0 으로
끝나도 화면이 바뀌지 않는다. SimulatorKit 도 `Contents/SharedFrameworks/` 로 옮겨져 1.1.8 은 아예 못 뜨기도 한다.
2026-11-05 에 쓰던 «경로를 맞춘 DEVELOPER_DIR 폴더» 우회는 경로 문제만 풀고 입력 문제는 못 푼다(2026-11-13 무효 실측).

## 2. 지금 맥북에서 되는 것 (2026-11-13 실측, iPhone 17 · iOS 27.2 · Xcode 27.2 · macOS 27.2)

| 도구 | 판 | 탭 | 스와이프 | 쓰는 법 |
|---|---|---|---|---|
| `ios-simulator` MCP(`ui_tap`·`ui_swipe`) | idb_companion 1.7.8 + fb-idb 1.7.7 | 된다 | 된다 | 아래 3절의 companion 을 먼저 띄운다 |
| idb CLI | 같음 | 된다 | 된다 | `idb ui tap <x> <y> --udid <UDID>` |
| AXe | 2.0.4 | 된다 | 된다 | `axe tap -x <x> -y <y> --udid <UDID>` · `axe swipe --start-x … --end-y … --udid <UDID>` · `axe describe-ui --udid <UDID>` |
| AXe 홈 버튼 | 2.0.4 | — | — | `axe button home --udid <UDID>` 로 앱을 백그라운드로 보낸다(Simulator.app 의 Device→Home 대신). 누른 직후 몇 초는 describe-ui 가 이전 화면을 보일 수 있다 |
| marionette | QA 빌드(원본 `--dart-define=QA_MODE=true`) | 된다 | 된다 | 앱 안(Flutter 위젯)만 누른다. 원본 앱은 QA 플래그가 있을 때만 앱 부트스트랩에서 바인딩을 켜서, 디버그 빌드라도 플래그가 없으면 연결이 실패했다 |

좌표는 모두 기기 논리 좌표(pt)다(iPhone 17 = 402×874). 스크린샷 픽셀이 아니다.

아직 시험하지 않은 것: 글자 입력(`axe type`·`idb ui text` — 옛 idb 에서는 rc=0 인데 안 들어갔다), 시스템 창(알림 권한·OS 시트) 탭.
알림 권한 창은 coresim 으로 미리 허용하는 길이 원본 프로젝트에서 실측됐다(그 스크립트는 이 저장소에 옮기지 않았다).
`xcrun simctl privacy` 에는 notifications 가 없다.

## 3. 쓰기 전 준비

**판 확인.** `idb_companion --version` 의 build_date 가 2026 이어야 한다(2022 면 옛 판이다). `command -v idb_companion` 이
`~/.local/bin/idb_companion` 을 가리켜야 한다 — brew 의 `/opt/homebrew/bin/idb_companion` 은 1.1.8 이다.

**MCP 용 companion.** `ios-simulator` MCP 는 companion 을 스스로 띄우지 않고 `/tmp/idb/<UDID>_companion.sock` 에 붙는다.
그 기기에 옛 companion 이 붙어 있으면 그것부터 끄고(내 기기 것만), 새 판을 그 소켓 자리에 띄운다.

```bash
U=<내 기기 UDID>
pgrep -fl "idb_companion.*$U"                 # 이 기기에 붙은 companion 만 본다
kill <그 pid>                                  # 남의 기기 companion 은 건드리지 않는다
rm -f /tmp/idb/${U}_companion.sock            # 죽은 소켓이 남으면 Connection refused
nohup idb_companion --udid $U --grpc-domain-sock /tmp/idb/${U}_companion.sock --only simulator >/tmp/idb-$U.log 2>&1 &
```

`idb kill` 은 모든 기기의 companion 을 내리므로 다른 세션이 쓰는 기기가 있으면 쓰지 않는다.

**설치(이미 깔린 맥북은 건너뛴다).** brew 는 Command Line Tools 가 낡으면(2026-11 기준 16.4) 설치를 거부하므로 GitHub 릴리스를 직접 받았다.
- AXe: `AXe-macOS-v2.0.4-universal.tar.gz`(Developer ID 서명판)를 `~/.local/opt/axe/2.0.4` 에 풀고 `~/.local/bin/axe` 로 건다.
  homebrew 용 묶음(`AXe-macOS-homebrew-*.tar.gz`)은 서명이 없어 macOS 가 실행 즉시 죽인다(exit 137).
- idb_companion: `meta/idb` 릴리스 `idb-companion.macos-arm64.tar.gz`(sha256 은 같은 릴리스의 `.sha256`·homebrew formula 와 대조)를
  `~/.local/opt/idb-companion/<판>` 에 풀고, `~/.local/bin/idb_companion` 은 그 바이너리를 `exec` 하는 작은 스크립트로 둔다
  (심볼릭 링크로 걸면 옆의 리소스를 못 찾을 수 있다).
- fb-idb: `pipx upgrade fb-idb`.

## 4. 함정

- **rc 를 믿지 마라.** 도구가 성공을 돌려줘도 입력이 버려진 사례가 여럿이다. 탭 뒤에는 `axe describe-ui`·`ui_describe_all` 의 qa 키나
  스크린샷으로 화면이 바뀌었는지 확인한다. 2026-11-13 에는 옛 1.1.8 companion 이 붙어 있던 동안 AXe 첫 탭이 «completed successfully» 인데 안 먹었다.
- **여러 기기가 켜져 있으면 늘 `--udid`(MCP 는 `udid`)를 준다.** 빼면 다른 세션의 기기를 누른다.
- **옛 HID 도구를 꼭 써야 하면** 그 기기의 입력을 되살리는 두 줄이 있다(커뮤니티 보고, 앱이 죽는다):
  `notifyutil -s com.apple.coredevice.dtuhidd.active 0` → `launchctl kickstart -k system/com.apple.backboardd`(둘 다 `xcrun simctl spawn <UDID>` 로). 새 판 도구에서는 필요 없었다.
- **원격 실행 기계는 다를 수 있다.** 원본 프로젝트의 CI 러너는 Xcode 26.5 와 idb 1.1.8 조합이라 그대로 동작했다. 이 문서의 판 교체는 Xcode 27 맥북 이야기다.

## 5. 출처

조사 2026-11-13(웹 4갈래): https://github.com/cameroncooke/AXe (v2.0.4 노트의 Xcode 27.2 DTUHID 수정) · https://github.com/meta/idb ·
https://github.com/Haindy/haindy/pull/133 (idb 1.6.2 가 Xcode 27 에서 입력 동작) · https://github.com/bitomule/mav/pull/132 ·
https://github.com/quern-dev/quern/pull/234 · https://github.com/tddworks/baguette/issues/77
