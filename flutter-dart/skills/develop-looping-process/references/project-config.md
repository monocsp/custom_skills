# 프로젝트 설정 — `.dlp/config.json`

이 루프는 **여러 Flutter 프로젝트에 설치된다.** 문서가 어디 있는지, 게이트를 무엇으로
돌리는지, 기능 코드가 어느 폴더에 있는지, 어떤 기기 기준으로 시각 대조를 하는지,
프로젝트가 어떤 보조 스크립트를 가졌는지는 프로젝트마다 다르다. 그 차이를 한 파일로
모은 것이 `.dlp/config.json` 이다(스키마 v2).

**아무것도 안 만들어도 된다.** 설정이 없으면 전부 기본값으로 돌아가고, 없는 도구·문서는
`dlp paths` 가 `(없음)` 으로 알려 준다. 스킬은 그 단계를 건너뛰거나 «없으면 …» 대체 절차를 따른다.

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
한다. 번들 `ac_trace.py` 도 `--root` 를 주지 않으면 같은 순서로 루트를 찾는다.

## 설정을 어떻게 읽는가

```mermaid
flowchart TD
    ROOT[("ROOT")] --> F{".dlp/config.json<br/>있나"}
    F -->|있음| P["읽는다<br/>(객체가 아니면 거부)"]
    F -->|없음| D0["빈 설정"]
    P --> DD{"docs_dir 있나"}
    D0 --> DD
    DD -->|있음| D1["그 값"]
    DD -->|없음| L{"옛 레이아웃 폴더<br/>(LEGACY_DOCS) 있나"}
    L -->|있음| D2["옛 폴더"]
    L -->|없음| D3[".dlp"]
    D1 --> I["impl_dir 없으면 docs_dir 의 부모<br/>area 없으면 docs_dir 마지막 조각"]
    D2 --> I
    D3 --> I
    I --> K["나머지 키는 키마다 기본값과 합친다<br/>refs 의 {docs}·{impl} 치환"]
```

`LEGACY_DOCS` 는 이 스킬의 원본 프로젝트가 쓰던 문서 폴더다(`dlp.py` 상단 상수). 그
폴더가 있는 프로젝트는 설정 파일이 없어도 예전 경로로 돈다. 다른 키(QA 케이스 폴더,
원격 게이트, 도구)는 폴백이 없으므로 원본 레이아웃 그대로 쓰려면 아래 «기존 프로젝트»
예시처럼 설정 파일을 둔다.

## 스키마

굵은 키가 v2 에서 새로 생겼다. 경로는 모두 루트 상대다.

| 키 | 뜻 | 기본값 |
| --- | --- | --- |
| `docs_dir` | 진행판·계획서·ROI 계약이 사는 디렉터리 | 옛 레이아웃 폴더가 있으면 그것, 없으면 `.dlp` |
| `area` | 영역 이름. 문서·트랙 ID 에서 기능 묶음을 부르는 말 | `docs_dir` 의 마지막 조각 (`.` 로 시작하면 미설정) |
| **`impl_dir`** | 영역별 문서 폴더들의 부모(`<impl>/<area>`, `<impl>/<area>-understanding`) | `docs_dir` 의 부모 |
| `spec_dir` | 승인 스펙(`<feature>.md`)이 사는 디렉터리 | `ai_specs` |
| **`qa_cases_dir`** | QA 케이스 문서 폴더. 수용조건 대조가 접두어 충돌을 함께 훑는다 | 없음 |
| **`private_dir`** | 깃에 안 올리는 작업 파일(인수인계·캡처·대조 결과) | `docs/designs` |
| **`figma_snapshot_dir`** | figma-sync 스냅샷 출력 | `docs/figma-snapshots` |
| **`layout.feature_root`** | 기능 코드 | `lib/feature` |
| **`layout.core_root`** | 공용 코어 | `lib/core` |
| **`layout.design_system_root`** | 디자인 시스템 | `lib/design_system` |
| **`layout.app_root`** | 앱 조립(라우터·DI) | `lib/app` |
| **`layout.test_root`** | 테스트 루트. 수용조건 대조가 `[ID]` 태그를 여기서 찾는다 | `test` |
| **`layout.tooling_dirs`** | 앱에 들어가지 않는 하네스·도구 폴더 목록. P3 이어받기가 «화면과 무관» 으로 본다 | `scripts` · `tool` · `.claude` · `.github` · `harness_lints` · `qa` |
| `gates` | P2 게이트 명령. **순서대로 전부 통과해야 GREEN** | `dart format --set-exit-if-changed .` · `flutter analyze` · `flutter test` |
| **`ci.remote`** | 원격 게이트 제출 명령. 있으면 게이트를 이걸로 돌린다 | 없음 → `gates` 를 로컬에서 순서대로 |
| **`ci.batch`** | 여러 브랜치 게이트 일괄 제출 명령 | 없음 |
| `device` | 시각 대조 기준 기기 | `name` = `iPhone 16 Pro` · `small` = `iPhone SE (3rd generation)` · `scale` = `3` · `design_width` = `375` |
| `bundle_id` | sim 설치·실행용 번들 ID (`xcrun simctl launch`) | 없음 — **추측하지 않는다** |
| `parity_repo` | 구버전 앱 대조용 레포 경로 (P6 parity 판정) | 없음 |
| **`qa_build_cmd`** | QA 빌드 명령(디버그 배너를 끈 시뮬레이터 빌드). visual-verify·designer-handoff-report 가 쓴다 | 없음 → `ref.app_rules`·README 의 QA 빌드 절차, 그것도 없으면 사람에게 묻는다 |
| **`figma_config_dir`** | figma-sync 의 role map(`figma-snapshot-<slug>.json`) 폴더 | 없음 → figma-sync 스킬의 `tool/config` (`--config-dir` 가 앞선다) |
| **`pr.*`** | PR 단계 규칙. 아래 표 | — |
| **`tools.<이름>`** | 프로젝트가 가진 선택 도구의 경로 | 전부 없음 |
| `refs.<이름>` | 스킬이 참조하는 프로젝트 문서 경로 | 아래 표 |

`bundle_id` 는 기본값을 두지 않는다. 남의 앱 번들을 지우거나 띄우면 안 되니 모르면
모른다고 말하는 편이 낫다. `ios/Runner.xcodeproj/project.pbxproj` 의
`PRODUCT_BUNDLE_IDENTIFIER` 에서 확인해 적는다.

`device.scale` 은 devicePixelRatio 다. 캡처 PNG 는 **논리 좌표 × scale** 이므로 Figma
박스를 캡처에 얹을 때 이 값을 곱한다. `device.design_width` 는 screenutil `designSize`
의 가로값이다.

### `layout` — 코드 레이아웃과 P3 이어받기

P3 이어받기(`add-evidence … gate --carry-p3`)는 앞 head 와 새 head 사이에 바뀐 파일이
전부 «화면과 무관한 경로» 안에 있을 때만 시각 대조 통과를 넘겨받는다. 그 허용 목록을
`layout` 과 문서 폴더에서 만든다.

| 허용 목록 항목 | 어디서 |
| --- | --- |
| `<feature_root>/<기능>/{cubit,repository,provider,model,analytics}/` | `layout.feature_root` |
| `<feature_root>/<기능>/<x>_module.dart` | `layout.feature_root` |
| `<test_root>/` · `integration_test/` | `layout.test_root` |
| `docs/` · `*.md` · `.dlp/` | 고정 |
| `spec_dir` · `docs_dir` · `impl_dir` · `qa_cases_dir` · `private_dir` · `figma_snapshot_dir` 가운데 `docs/` 밖에 둔 것 | 각 키 |
| `<tooling_dirs 각각>/` | `layout.tooling_dirs` |

`*.rois.json` 과 `assets/` 는 위 목록 안이어도 언제나 화면 쪽이다. 목록 밖의 파일이
하나라도 바뀌면 화면 쪽으로 친다(애매하면 화면 쪽). 기본 설정이면 원본 프로젝트의 목록과
같은 결과를 낸다. 레이아웃을 바꾼 프로젝트도 selftest 결과는 같다 — 함수 시험은
기본 레이아웃으로 돌고, CLI 시험의 자식 프로세스에는 `DLP_ROOT` 를 임시 폴더로 준다.

### `tools` — 선택 도구

원본 프로젝트에 있던 보조 스크립트를 이름으로 부른다. 없으면 스킬 문서의 «없으면» 칸을 따른다.
목록 밖의 이름도 적을 수 있고, 적은 이름은 `tool.<이름>=` 으로 그대로 출력된다.

| 키 | 하는 일 | 없으면 |
| --- | --- | --- |
| `pr_ready` | 게이트 초록 sha 확인 뒤 PR ready·merge | `gh pr ready`/`gh pr merge` 를 직접 쓰되 게이트 초록 sha 확인을 사람이 한다 |
| `decisions` | 결정 기록 | `<private>/decisions/` 마크다운으로 남긴다 |
| `chrome_cdp` | 웹 화면 캡처·조작 | `_shared/chrome-fallback.md` 의 대체 절차 |
| `sim_drive` | 시뮬레이터 스크립트 구동 | ios-simulator / marionette MCP 로 직접 구동 |
| `device` | 기기 부팅·설치 래퍼 | `xcrun simctl` 직접 |
| `local_ci` | 로컬 게이트 일괄 | `gates` 로컬 실행 |
| `worktree_setup` | 워크트리 셋업 | `git worktree add` + 프로젝트 README 의 셋업 |
| `worktree_teardown` | 워크트리 정리 | `git worktree remove` (자기가 만든 것만) |
| `worktree_include` | 워크트리에 비추적 파일 복사 | 생략 |
| `ask_question_guard` | 질문 형식 검사 | 생략 |
| `new_feature` | 기능 레이어 스캐폴드 | 레이어 폴더를 손으로 만든다 |
| `gate_block_local` | 러너가 아닌 머신의 로컬 게이트 차단 | 생략 |
| `verify_lints` | lint 규칙 자체 검사 | 생략 |
| `ci_report` | 게이트 결과 요약 | 생략 |
| `clean_qa_artifacts` | PR 전 캡처·QA 산물 정리 | `<private>`·캡처 산물이 스테이징에 없는지 `git status` 로 확인 |
| `annotate` | 이해도 문서의 위젯 번호 박스 주석 | PIL 로 같은 박스를 그린다 |
| `datamap` | 이해도 문서의 시안↔JSON↔Entity 그림 | 그림 대신 표로 적는다 |
| `verify_roles` | 에이전트 역할 정의와 스폰 인자 대조 | 사람이 눈으로 확인한다 |
| `sim_inject_error` | 시뮬레이터 앱의 네트워크 호출에 오류 주입(엣지 범위의 에러 경로) | marionette 확장으로 대신하고, 그것도 없으면 그 조건을 엣지 표에서 뺀다 |
| `collect_changes` | 변경 묶음 수집. PR 본문의 기획서 대조 표지(`spec_marks`)를 기계로 읽는다 | 기획서 대조 절을 사람이 읽는다 |
| `licenses` | PR 전 라이선스 고지 갱신 | 그 단계를 건너뛴다 |
| `app_map` | PR 전 앱 구조 지도 갱신 | 그 단계를 건너뛴다 |
| `analytics_plan` | GA4 기획 CSV 검증 도구 | ga4-instrument 가 행마다 손으로 대조한다 |
| `orca_batch` | develop-batch 의 워커 띄우기·기다리기 래퍼 | Orca CLI(`orca orchestration …`)를 직접 부른다 |
| `decision_page` | 결정 페이지 렌더러. 명세 JSON 을 검사해 페이지를 그리고 답을 읽는다(`check`·`render`·`read`) | `_shared/decision-page.md` 의 규칙대로 페이지를 손으로 짜고, 답은 `db_list` 결과를 그 문서 §5 대로 직접 읽는다 |
| `layout_compare` | 시안과 구현 캡처의 숫자 비교(위치·크기·간격·글자·색·모서리의 «어긋남» 판정) | 검증자가 시안과 캡처를 눈으로 대조한다 |
| `report_layout_check` | 보고서 화면 폭 검사기(폭 390px · 1200px 의 넘침·잘림) | `_shared/report-visual.md` 대로 두 폭으로 직접 캡처해 눈으로 본다 |

`decision_page`·`layout_compare`·`report_layout_check` 는 `dlp.py` 의 기본 목록 밖의 이름이다. 그래서 설정에 적었을 때만
`paths` 출력에 `tool.<이름>=` 줄이 나오고, 줄이 없으면 그 도구가 없는 것으로 본다.

`ac_trace.py`·`dlp.py` 는 스킬에 번들돼 있어 설정할 필요가 없다(`tool.ac_trace`·`tool.dlp`
줄이 `(번들)` 로 나온다).

### `refs` — 참조 문서

`{docs}` = `docs_dir`, `{impl}` = `impl_dir` 로 치환한다.

| 키 | 무엇 | 기본값 | 프로젝트에 없으면 |
| --- | --- | --- | --- |
| `process` | Phase 절차 원문 | `{docs}/development-process.md` | **스킬 번들 사본** [`development-process.md`](development-process.md) |
| `understanding_format` | 이해도 문서 형식 | `{impl}/understanding-doc-format.md` | **스킬 번들 사본** [`understanding-doc-format.md`](understanding-doc-format.md) |
| `app_rules` | 아키텍처 불변식·에러 계약 | `AGENTS.md` | `(없음)` |
| `dependencies` | 채택 의존성 목록 | `{impl}/../dependencies.md` | `(없음)` |
| `design_system` | raw 위젯 → DS 컴포넌트 매핑 레지스트리 | `docs/design_system/component_registry.json` | `(없음)` |
| `harness_example` | 레이어 구조 참고 예제 | `tool/harness_reference/example_auth` | `(없음)` |
| `layer_decision_table` | 레이어 판정표 | `{impl}/../layer-decision-table.md` | `(없음)` |
| `worktree_lifecycle` | 워크트리 수명 규칙 | `{impl}/../worktree-lifecycle.md` | `(없음)` |
| `rebuild_measure` | 재빌드 시간 측정 기록 | `{impl}/rebuild-measure.md` | `(없음)` |
| `scripted_sim_verify` | 스크립트 sim 검증 자료 폴더 | `{impl}/scripted-sim-verify` | `(없음)` |
| `ledger_baseline` | 진행판 실행 이력 기준선(`metrics` 비교용) | `docs/agent-contract/ledger-baseline.json` | 기준선 없이 지금 값만 본다 |
| `repro_toolbox` | 재현 도구 설명 문서 | `{impl}/repro-toolbox.md` | 각 도구의 도움말로 대신한다 |
| `sim_exclusions` | P4 에서 결함으로 치지 않는 차이의 기준 | `{impl}/sim-exclusions.md` | feature-runtime-qa 본문의 세 가지 기준 |
| `analytics_plan` | GA4 계획 문서 폴더 | `{impl}/../analytics-ga4` | ga4-instrument 본문의 결정 트리 |

### `pr` — PR 단계 규칙

`pr` 스킬이 읽는다. 값이 없으면 레포 기본을 따르거나 사람에게 묻는다.

| 키 | 뜻 | 없으면 |
| --- | --- | --- |
| `pr.base` | 기능 브랜치 PR 의 base | 원격 기본 브랜치 |
| `pr.release_base` | 지금 브랜치가 `pr.base` 일 때 올리는 릴리스 base | 릴리스 PR 은 열지 않고 사람에게 base 를 묻는다 |
| `pr.draft` | draft 로 먼저 열기 (`true`·`false`) | `true` |
| `pr.merge_method` | `merge`·`squash`·`rebase` | 레포가 허용하는 방식. 여럿이면 사람에게 묻는다 |

`process`·`understanding_format` 은 규칙 자체라서 스킬이 사본을 갖고 다닌다. 프로젝트에
자기 판이 있으면 그것이 먼저다. 레포 밖으로 벗어나는 경로(설정이 없어 `impl_dir` 가 루트일
때의 `{impl}/..`)는 우연히 있는 남의 파일을 읽지 않도록 없는 것으로 본다. 아무 키나 추가해도
되고, 추가한 키는 그대로 `ref.<키>=` 로 출력된다.

## 전체 예시

```json
{
  "docs_dir": "docs/loop/onboarding",
  "impl_dir": "docs/loop",
  "area": "onboarding",
  "spec_dir": "ai_specs",
  "qa_cases_dir": "docs/qa-cases",
  "private_dir": "docs/private",
  "layout": { "feature_root": "lib/features", "tooling_dirs": ["scripts", "tool", ".github"] },
  "bundle_id": "com.example.app.dev",
  "gates": [
    "fvm dart format --set-exit-if-changed .",
    "fvm flutter analyze",
    "fvm dart run custom_lint",
    "fvm flutter test"
  ],
  "ci": { "remote": "scripts/remote_ci.sh" },
  "tools": { "pr_ready": "scripts/pr_ready.py", "new_feature": "scripts/new_feature.sh" },
  "device": { "name": "iPhone 15", "scale": 3, "design_width": 393 },
  "refs": { "app_rules": "CONTRIBUTING.md" }
}
```

`custom_lint` 를 안 쓰는 프로젝트는 그 줄을 빼면 된다 — **게이트 목록은 프로젝트가
정한다.** 스킬 문서가 `flutter analyze` 를 못박지 않는다. `layout` 은 바꾼 키만 적으면
나머지는 기본값과 합쳐진다.

## 스킬은 경로를 하드코딩하지 않는다

경로를 아는 곳은 `dlp.py` 하나다. Phase 스킬은 물어본다(`$DLP` = 이 스킬의 `scripts/dlp.py`).

```bash
python3 "$DLP" paths --feature notification-setting
```

위 예시 설정에서의 출력(일부 — `device.*`, 설정하지 않은 `tool.*`, 나머지 `ref.*` 줄은 줄였다):

```text
root=/Users/…/my-app
config=/Users/…/my-app/.dlp/config.json
area=onboarding
docs=/Users/…/my-app/docs/loop/onboarding
state=/Users/…/my-app/docs/loop/onboarding/develop-looping-process-state.json
status=/Users/…/my-app/docs/loop/onboarding/develop-looping-process-status.md
notes=/Users/…/my-app/docs/loop/onboarding/dlp-notes
impl=/Users/…/my-app/docs/loop
specs=/Users/…/my-app/ai_specs
qa_cases=/Users/…/my-app/docs/qa-cases  (없음)
private=/Users/…/my-app/docs/private
figma_snapshots=/Users/…/my-app/docs/figma-snapshots  (없음)
understanding=/Users/…/my-app/docs/loop/onboarding-understanding
bundle_id=com.example.app.dev
parity_repo=(미설정)  (없음)
layout.feature_root=/Users/…/my-app/lib/features
layout.core_root=/Users/…/my-app/lib/core
layout.test_root=/Users/…/my-app/test
layout.tooling_dirs=scripts,tool,.github
ci.remote=scripts/remote_ci.sh
ci.batch=(미설정)  (없음)
tool.decisions=(미설정)  (없음)
tool.new_feature=/Users/…/my-app/scripts/new_feature.sh
tool.pr_ready=/Users/…/my-app/scripts/pr_ready.py
tool.ac_trace=/Users/…/skills/develop-looping-process/scripts/ac_trace.py  (번들)
tool.dlp=/Users/…/skills/develop-looping-process/scripts/dlp.py  (번들)
ref.app_rules=/Users/…/my-app/CONTRIBUTING.md
ref.process=/Users/…/skills/develop-looping-process/references/development-process.md  (번들)
ref.understanding_format=/Users/…/skills/develop-looping-process/references/understanding-doc-format.md  (번들)
feature_doc=/Users/…/my-app/docs/loop/onboarding/notification-setting.md
rois=/Users/…/my-app/docs/loop/onboarding/notification-setting.rois.json
scenario_matrix=/Users/…/my-app/docs/loop/onboarding/notification-setting.scenario_matrix.json
spec=/Users/…/my-app/ai_specs/notification-setting.md
feature_code=/Users/…/my-app/lib/features/notification-setting
```

읽는 법:

- 한 줄에 `key=value` 하나다. 값 뒤 `  (없음)` 은 그 파일·폴더가 없거나 설정하지 않았다는 뜻이고,
  스킬은 그 단계를 건너뛰거나 «없으면» 절차를 쓴다. `  (번들)` 은 스킬이 가진 사본을 쓴다는 뜻이다.
- `ci.*` 는 명령 문자열이라 파일이 있는지는 보지 않는다.
- `--feature` 를 주면 기능별 줄(`feature_doc`·`rois`·`scenario_matrix`·`spec`·`feature_code`)이 뒤에 붙는다.
- 원장이 아직 없으면(`state` 파일 없음) `validate`·`route` 는 빈 원장으로 읽고 그 경로를 표준 오류에 알린다.
  첫 `add-track` 이 파일과 폴더를 만든다.

게이트는 따로 묻는다. 한 줄에 명령 하나다.

```bash
python3 "$DLP" gates
```

```text
fvm dart format --set-exit-if-changed .
fvm flutter analyze
fvm dart run custom_lint
fvm flutter test
```

`ci.remote` 가 있으면 P2 는 그 명령으로 원격 게이트를 돌리고, 없으면 위 명령을 로컬에서
순서대로 돌린다.

## 기존 프로젝트

**설정 파일이 없어도 돈다.** 옛 레이아웃 폴더(`LEGACY_DOCS`)가 이미 있으면 진행판·원장·참조
문서는 예전 경로를 그대로 쓴다. `dlp paths` 로 확인만 하면 된다. 상태 파일 내용은 경로에
의존하지 않는다.

다만 폴백은 `docs_dir` 하나뿐이다. 원본 프로젝트가 쓰던 QA 케이스 폴더·원격 게이트·도구
스크립트까지 예전처럼 쓰려면 설정 파일 하나를 둔다. 원본 레이아웃을 그대로 옮기면 이런
모양이다(`docs/guide` 자리에 실제 문서 루트를 넣는다).

```json
{
  "docs_dir": "docs/guide/impl/settings",
  "impl_dir": "docs/guide/impl",
  "qa_cases_dir": "docs/guide/qa-cases",
  "private_dir": "docs/designs",
  "gates": [
    "fvm dart format --set-exit-if-changed .",
    "fvm flutter analyze",
    "fvm dart run custom_lint",
    "fvm flutter test"
  ],
  "ci": { "remote": "scripts/remote_ci.sh", "batch": "scripts/ci/gate_batch.py" },
  "tools": {
    "pr_ready": "scripts/pr_ready.py",
    "decisions": "scripts/decisions.py",
    "chrome_cdp": "scripts/chrome_cdp.mjs",
    "sim_drive": "scripts/qa/sim_drive.py",
    "device": "scripts/qa/device.sh",
    "local_ci": "scripts/local_ci.sh",
    "worktree_setup": "scripts/setup_worktree.sh",
    "worktree_teardown": "scripts/worktree_teardown.py",
    "worktree_include": "scripts/worktree_include.py",
    "ask_question_guard": "scripts/ask_question_guard.py",
    "new_feature": "scripts/new_feature.sh",
    "gate_block_local": "scripts/gate_block_local.py",
    "verify_lints": "scripts/verify_lints.sh",
    "ci_report": "scripts/ci_report.py",
    "clean_qa_artifacts": "scripts/clean_qa_artifacts.sh"
  },
  "refs": {
    "dependencies": "docs/guide/dependencies.md",
    "layer_decision_table": "docs/guide/layer-decision-table.md"
  }
}
```

`layout`·`spec_dir`·`figma_snapshot_dir`·`device` 는 기본값이 원본과 같아서 적지 않았다.
`area` 는 `docs_dir` 의 마지막 조각(`settings`)이 된다. 이 설정이면 P3 이어받기의 허용 목록과
수용조건 대조의 접두어 충돌 범위가 원본과 같다.

## 새 프로젝트

```bash
mkdir -p .dlp && cat > .dlp/config.json <<'JSON'
{ "docs_dir": "docs/loop/<영역명>", "area": "<영역명>" }
JSON
DLP=.claude/skills/develop-looping-process/scripts/dlp.py
python3 "$DLP" paths        # 경로가 의도대로 나오는지 확인
python3 "$DLP" gates        # 게이트가 이 프로젝트 것인지 확인
```

`gates`·`layout`·`device` 는 기본값이 안 맞을 때만 적는다. 문서 폴더와 상태 파일은 첫
`add-track` 이 만든다.
