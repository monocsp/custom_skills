# 프로젝트 설정 — `.dlp/config.json`

이 루프는 **여러 Flutter 프로젝트에 설치된다.** 문서가 어디 있는지, 게이트를 무엇으로
돌리는지, 어떤 기기 기준으로 시각 대조를 하는지는 프로젝트마다 다르다. 그 차이를
한 파일로 모은 것이 `.dlp/config.json` 이다.

**아무것도 안 만들어도 된다.** 설정이 없으면 전부 기본값으로 돌아간다.

## 루트를 어떻게 찾는가

예전에는 `dlp.py` 가 자기 파일 위치를 프로젝트 루트로 삼았다(`__file__` 기준).
스킬이 프로젝트 레포 안에 살 때만 우연히 맞는 방식이라, 전역 설치하거나 심볼릭
링크를 걸면 **남의 레포에서 git 을 돌렸다**(F-9). 지금은 **작업 중인 디렉터리**에서
찾는다.

```mermaid
flowchart TD
    S(["dlp 실행"]) --> E{"환경변수<br/>DLP_ROOT 있나"}
    E -->|있음| R1["그 경로"]
    E -->|없음| C{"cwd 부터 위로<br/>.dlp/config.json 있나"}
    C -->|찾음| R2["그 디렉터리"]
    C -->|없음| G{"git rev-parse<br/>--show-toplevel"}
    G -->|성공| R3["레포 루트"]
    G -->|실패| R4["cwd"]

    R1 --> ROOT[("ROOT")]
    R2 --> ROOT
    R3 --> ROOT
    R4 --> ROOT
```

**스크립트가 어디에 설치돼 있는지는 더 이상 상관없다.** `~/.claude/skills/` 로 링크해
써도, 프로젝트 안에 복사해 써도 같은 결과가 나온다 — 대신 **프로젝트 안에서 실행**해야
한다.

## 스키마

| 키 | 뜻 | 기본값 |
| --- | --- | --- |
| `docs_dir` | 진행판·계획서·ROI 계약이 사는 디렉터리 (루트 상대경로) | `docs/renew-guide/impl/settings` 가 있으면 그것, 없으면 `.dlp` |
| `area` | 영역 이름. 문서·트랙 ID 에서 기능 묶음을 부르는 말 | `docs_dir` 의 마지막 조각 (`.` 로 시작하면 미설정) |
| `gates` | P2 게이트 명령. **순서대로 전부 통과해야 GREEN** | `dart format --set-exit-if-changed .` · `flutter analyze` · `flutter test` |
| `device` | 시각 대조 기준 기기 | `name` = `iPhone 16 Pro` · `small` = `iPhone SE (3rd generation)` · `scale` = `3` · `design_width` = `375` |
| `spec_dir` | 승인 스펙이 사는 디렉터리 | `ai_specs` |
| `bundle_id` | sim 설치·실행용 번들 ID (`xcrun simctl launch`) | 없음 — **추측하지 않는다** |
| `parity_repo` | 구버전 앱 대조용 레포 경로 (P6 parity 판정) | 없음 |
| `refs` | 스킬이 참조하는 프로젝트 문서 경로 맵 | 아래 표 |

`bundle_id` 는 기본값을 두지 않는다. 남의 앱 번들을 지우거나 띄우면 안 되니 모르면
모른다고 말하는 편이 낫다. `ios/Runner.xcodeproj/project.pbxproj` 의
`PRODUCT_BUNDLE_IDENTIFIER` 에서 확인해 적는다.

### `refs` — 참조 문서

| 키 | 무엇 | 기본값 (`{docs}` = `docs_dir`) |
| --- | --- | --- |
| `process` | Phase 절차 원문 | `{docs}/development-process.md` |
| `understanding_format` | 이해도 문서 형식 | `{docs}/../understanding-doc-format.md` |
| `app_rules` | 아키텍처 불변식·에러 계약 | `AGENTS.md` |
| `dependencies` | 채택 의존성 목록 | `{docs}/../../dependencies.md` |
| `design_system` | raw 위젯 → DS 컴포넌트 매핑 레지스트리 | `docs/design_system/component_registry.json` |
| `harness_example` | 레이어 구조 참고 예제 | `tool/harness_reference/example_auth` |

**없어도 된다.** `dlp paths` 가 존재하지 않는 참조에 `(없음)` 을 붙여 출력하고, 스킬은
그 문서를 읽는 단계를 건너뛴다. 아무 키나 추가해도 되고, 추가한 키는 그대로
`ref.<키>=` 로 출력된다.

`device.scale` 은 devicePixelRatio 다. 캡처 PNG 는 **논리 좌표 × scale** 이므로 Figma
박스를 캡처에 얹을 때 이 값을 곱한다. `device.design_width` 는 screenutil `designSize`
의 가로값이다.

## 전체 예시

```json
{
  "docs_dir": "docs/loop",
  "area": "onboarding",
  "spec_dir": "ai_specs",
  "bundle_id": "com.example.app.dev",
  "gates": [
    "fvm dart format --set-exit-if-changed .",
    "fvm flutter analyze",
    "fvm dart run custom_lint",
    "fvm flutter test"
  ],
  "device": { "name": "iPhone 15", "scale": 3, "design_width": 393 },
  "refs": { "app_rules": "CONTRIBUTING.md" }
}
```

`custom_lint` 를 안 쓰는 프로젝트는 그 줄을 빼면 된다 — **게이트 목록은 프로젝트가
정한다.** 스킬 문서가 `flutter analyze` 를 못박지 않는다.

## 스킬은 경로를 하드코딩하지 않는다

경로를 아는 곳은 `dlp.py` 하나다. Phase 스킬은 물어본다.

```bash
python3 "$DLP" paths --feature notification-setting
```

```text
root=/Users/…/my-app
config=/Users/…/my-app/.dlp/config.json
area=onboarding
docs=/Users/…/my-app/docs/loop
state=/Users/…/my-app/docs/loop/develop-looping-process-state.json
status=/Users/…/my-app/docs/loop/develop-looping-process-status.md
notes=/Users/…/my-app/docs/loop/dlp-notes
feature_doc=/Users/…/my-app/docs/loop/notification-setting.md
rois=/Users/…/my-app/docs/loop/notification-setting.rois.json
scenario_matrix=/Users/…/my-app/docs/loop/notification-setting.scenario_matrix.json
```

`--feature` 없이 부르면 공통 경로 여섯 줄만 나온다. 게이트는 따로 묻는다.

```bash
python3 "$DLP" gates
```

## 기존 프로젝트

**할 일 없다.** `docs/renew-guide/impl/settings` 가 이미 있으면 설정 파일이 없어도 그
경로를 계속 쓴다. `dlp paths` 로 확인만 하면 된다.

옮기고 싶어지면 그때 `.dlp/config.json` 에 `docs_dir` 만 적고 디렉터리를 이동한다.
상태 파일 내용은 경로에 의존하지 않는다.

## 새 프로젝트

```bash
mkdir -p .dlp && cat > .dlp/config.json <<'JSON'
{ "docs_dir": "docs/loop", "area": "<영역명>" }
JSON
mkdir -p docs/loop
python3 "$DLP" paths        # 경로가 의도대로 나오는지 확인
```

`gates` 와 `device` 는 기본값이 안 맞을 때만 적는다. 상태 파일은 첫 `add-track` 이
만든다.
