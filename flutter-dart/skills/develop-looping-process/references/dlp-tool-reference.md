# `dlp.py` 도구 레퍼런스

이 문서는 이 스킬의 `dlp.py`(같은 폴더의 `ac_trace.py`를 수용조건 대조에 부른다) 실제 구현을 기준으로 작성했다. 명령 예시는 `python3 "$DLP" <cmd>`로 적는다. `$DLP`는 이 스킬 폴더의 `scripts` 아래 `dlp.py` 절대경로다. 표 안에서는 간단히 명령 이름만 쓴다. 문서 디렉터리는 `<docs>`로 적는다.

## 목차

1. [종료 코드와 공통 동작](#1-종료-코드와-공통-동작)
2. [서브커맨드 전체 표](#2-서브커맨드-전체-표)
3. [뮤테이션 커맨드의 필수 필드와 거부 조건](#3-뮤테이션-커맨드의-필수-필드와-거부-조건)
4. [불변식](#4-불변식)
5. [`route` 판정 로직](#5-route-판정-로직)
6. [`completion_predicate`](#6-completion_predicate)
7. [상태 데이터 모델](#7-상태-데이터-모델)
8. [다른 저장소에서 사용할 때의 주의점](#8-다른-저장소에서-사용할-때의-주의점)
9. [`SKILL.md` 설명과 구현의 불일치](#9-skillmd-설명과-구현의-불일치)

## 1. 종료 코드와 공통 동작

### 종료 코드 규칙

| 상황 | 종료 코드 | 코드상 근거 |
|---|---:|---|
| 정상 완료 | `0` | 각 읽기 명령 및 성공한 `_apply()`가 `0` 반환 |
| `validate` 실패 | `1` | `cmd_validate()` |
| `route` 실행 전 검증 실패 | `1` | `cmd_route()`. 오류는 앞 8개만 출력 |
| `render --check` 드리프트 | `1` | 현재 status 파일과 `render(state)` 결과가 다를 때. status 파일이 없으면 빈 문자열과 비교하므로 역시 `1` |
| `selftest` 실패 | `1` | 실패 목록이 하나라도 있을 때 |
| 뮤테이션 후 전역 검증 실패 | `1` | `_apply()`가 파일을 저장하지 않고 `1` 반환 |
| 핸들러가 `SystemExit("메시지")`로 거부 | `1` | 없는 track/revision, 명령별 선행조건 실패 등 |
| `.dlp/config.json` 파싱 실패 또는 최상위가 객체가 아님 | `1` | 모듈 로드 시 `load_config()`가 `SystemExit`. 파서보다 먼저 실행되므로 모든 명령이 같은 결과 |
| CLI 문법 오류 | `2` | `argparse`의 기본 동작: 필수 인자 누락, `choices` 밖 값, 알 수 없는 옵션 등 |
| 코드의 dispatch에 도달했으나 처리되지 않은 명령 | `2` | `main()` 마지막 `return 2`; 현재 파서에 등록된 명령은 모두 앞에서 처리됨 |
| state JSON 파싱 실패, 쓰기 실패 등 잡히지 않은 예외 | 코드에서 고정하지 않음 | 예외 처리기가 없다. Python 프로세스는 비정상 종료하지만 이 도구가 특정 값을 명시하지는 않음 |

### state 파일이 없을 때

`load_state()`는 state 파일이 없으면 오류를 내지 않고 빈 원장(`schema_version=1`, `branches={}`, `tracks=[]`, `cross_cutting=[]`)으로 읽는다. 이때 stderr에 `(원장 없음 — 빈 원장으로 본다: <경로>)`를 한 줄 출력한다. 종료 코드는 바뀌지 않는다. 읽기 명령(`validate`, `route`, `render`, `needs-human`, `metrics`)도 같은 방식으로 빈 원장을 본다. 빈 원장에서 `route`는 `(트랙 없음 — dlp add-track …로 시작)`을 출력하고 `0`이다.

첫 뮤테이션이 성공하면 `save_state()`가 state 파일의 부모 디렉터리를 만든 뒤 파일을 쓰고, `_apply()`와 `render`(`--check` 없음)도 status 파일의 부모 디렉터리를 만든다.

### 뮤테이션의 공통 트랜잭션

```mermaid
flowchart LR
    A["STATE_PATH JSON 읽기<br/>(없으면 빈 원장)"] --> B["메모리에서 명령별 변경"]
    B --> C["validate(state)"]
    C -->|오류 있음| D["종료 1<br/>state/status 파일 미변경"]
    C -->|오류 없음| E["부모 폴더 생성 후<br/>state JSON 저장"]
    E --> F["STATUS_MD에 render(state) 쓰기"]
    F --> G["종료 0"]
```

모든 뮤테이션은 `_apply()`를 통과한다. 명령별 변경 함수가 먼저 실행되고, 변경된 메모리 상태 전체에 `validate()`를 적용한다. 검증 오류가 있으면 `뮤테이션 거부 — validate FAIL (n) (파일 미변경):`과 오류 목록을 출력하고 `save_state()`를 호출하지 않는다. 성공하면 `OK (validate GREEN · status.md 재생성)`을 출력한다. `add-evidence`는 저장에 성공한 뒤에만 P3 이어받기·마무리 정리 봉인 안내 문구를 추가로 출력한다.

단, 상태 저장 뒤 status 파일을 쓰는 순서이므로 **state 저장은 성공하고 status 쓰기만 실패하는 부분 성공**은 가능하다. 이 쓰기 오류를 되돌리는 코드는 없다.

일부 명령은 `_apply()` 전에 인자만으로 거부한다(`add-evidence`, `add-cycle`, `ack-analysis`, `add-triage`, `set-review-min`, `set-close-rule`의 사전 검사). `add-evidence`의 review 정족수 사전 검사는 state를 한 번 더 읽어 그 리비전의 정족수를 구한다. 읽지 못하거나 track/revision이 없으면 가장 엄한 `REVIEW_MIN`을 쓴다.

또한 대부분의 track/revision 대상 명령은 다음을 공통으로 거부한다.

- `track` ID가 없으면 `track '<id>' 없음`
- 해당 track에 `rev` ID가 없으면 `track '<id>' 에 rev '<rev>' 없음`
- 변경 결과가 [불변식](#4-불변식)을 하나라도 깨면 `_apply()`가 종료 코드 `1`로 전체 변경을 거부

읽기 명령의 선행 검증은 서로 다르다. `route`만 명시적으로 `validate()`를 먼저 실행하고, `validate`는 검증 자체를 수행한다. `render`, `render --check`, `needs-human`, `audit`, `metrics`는 state 전체가 validator를 통과하는지 먼저 확인하지 않는다. `paths`, `gates`는 state를 읽지 않는다. `selftest`는 실제 운영 state 대신 함수 fixture와 임시 디렉터리의 state를 사용하며, CLI 시험의 자식 프로세스에는 `DLP_ROOT`·`DLP_STATE`·`DLP_STATUS`를 임시 경로로 준다.

## 2. 서브커맨드 전체 표

아래 표에는 `main()`의 `argparse`에 실제 등록된 39개 명령만 적었다. 대괄호는 선택 인자다.

| 이름 | 실제 파싱 인자 | 하는 일 | 정상/도구가 명시한 실패 종료 코드 |
|---|---|---|---|
| `validate` | 없음 | 현재 state 전체를 검증. `VALIDATE OK` 또는 `VALIDATE FAIL (n):`과 오류 목록 | `0` / 검증 실패 `1` |
| `route` | 없음 | 먼저 state를 검증한 뒤 브랜치별로 `<branch> [<track>]: <KIND> → <skill> — <사유>` 출력. skill이 null이면 `→` 부분 생략 | `0` / 선행 검증 실패 `1` |
| `selftest` | 없음 | 설정 해석·함수 회귀 테스트·검증 정책 시험과 임시 state를 사용한 CLI E2E 테스트 실행 | `0` / 테스트 실패 `1` |
| `paths` | `[--feature F]` | 프로젝트 루트·설정·문서·도구 경로를 한 줄에 `key=value`로 출력. 값 뒤에 없는 것은 `  (없음)`, 스킬 사본을 쓰는 것은 `  (번들)`이 붙는다. `--feature`를 주면 기능별 산출물 경로를 덧붙인다. 아래 별도 설명 | `0` |
| `gates` | 없음 | 설정의 P2 게이트 명령을 한 줄에 하나씩 출력. 설정에 없으면 기본 3개(`dart format --set-exit-if-changed .`, `flutter analyze`, `flutter test`) | `0` |
| `render` | `[--check]` | 기본: status Markdown 생성·덮어쓰기(부모 폴더가 없으면 만든다). `--check`: 파일을 쓰지 않고 생성 결과와 기존 status 비교 | `0` / `--check` 불일치 `1` |
| `audit` | `[--source SOURCE] [--out OUT]` | 구 Markdown 보드를 읽어 마이그레이션 모순 리포트 작성 | `0`; 읽기·쓰기 등 예외 코드는 코드에서 고정하지 않음 |
| `metrics` | `[--json]` | 원장 전체(과거 revision 포함)를 다시 세어 지표 출력. 기본은 `  key: value` 줄, `--json`이면 JSON | `0`; 예외 코드는 코드에서 고정하지 않음 |
| `needs-human` | 없음 | route의 모든 STOP과 track별 block·awaiting·미확정 counts·경로 기록 손상·미해결 질문·head 미포착을 Markdown으로 stdout에 출력 | `0`; 읽기 등 예외 코드는 코드에서 고정하지 않음 |
| `set-phase` | `track rev {P1..P6} {pass,skip,unknown,wip} [--side {logic,ui}] [--clean-streak N] [--round N] [--preflight-fail] [--skip-reason {derived,norev,structural}]` | phase 상태와 일부 phase 메타데이터 변경 | `0` / 명령·검증 거부 `1`; 문법 오류 `2` |
| `set-counts` | `track rev --open-gaps N --needs-sim N` | `counts.open_gaps`, `counts.needs_sim` 설정 | `0` / 명령·검증 거부 `1`; 문법 오류 `2` |
| `approve` | `track rev [--logic] [--ui] [--by TEXT] --at TEXT [--rois-digest TEXT] [--ac-spec PATH]` | logic/ui 승인 상태 및 approval evidence 기록. 수용조건 대조 표지 리비전의 logic 승인은 스펙 지문을 함께 동결 | `0` / 명령·검증 거부 `1`; 문법 오류 `2` |
| `add-evidence` | `track rev kind` + 아래 별도 표의 옵션 | evidence 한 건 추가. 새 head의 P2 GREEN gate이면 하위 수렴 상태 일부 무효화(예외 둘) | `0` / 명령·검증 거부 `1`; 문법 오류 `2` |
| `add-cycle` | `track rev --phase {P1..P6} [--found N] [--resolved N] [--remaining N] [--high N] [--medium N] [--low N] [--note TEXT] [--root-theme NAME]... [--verifier-count N] [--author-id ID] [--verifier-id ID]... [--gaps N]` | `cycles`에 순번을 붙여 한 건 append | `0` / 명령·검증 거부 `1`; 문법 오류 `2` |
| `ack-loops` | `track rev --by TEXT --reason TEXT` | 검증-수정 반복 STOP을 사람이 확인했다고 기록(`loops.acked`) | `0` / 명령·검증 거부 `1`; 문법 오류 `2` |
| `ack-analysis` | `track rev --phase {P3,P4,P5} --by TEXT --cause TEXT --policy-conflict {no,yes} [--block ID]` | 검증 정책 리비전의 3라운드 HIGH 원인 분석 기록(`analyses`) | `0` / 명령·검증 거부 `1`; 문법 오류 `2` |
| `add-triage` | `track rev --phase {P3,P4,P5} --severity {medium,low} --desc TEXT --fix TEXT --impact {H,M,L} --difficulty {H,M,L} --time {H,M,L} --status {fixed,reported} [--ref REF]` | 검증 정책 리비전의 마무리 정리 항목 한 건 추가(`triage`, id `T<n>`) | `0` / 명령·검증 거부 `1`; 문법 오류 `2` |
| `set-track-status` | `track {active,done,parked}` | track 상태 변경. `active`로 바꾸면 등록된 branch의 `needs_human`을 `null`로 설정 | `0` / 명령·검증 거부 `1`; 문법 오류 `2` |
| `mark-track-done` | `track` | 현재 revision이 완료 술어를 만족할 때만 track을 `done`으로 변경 | `0` / 완료 술어 미충족 등 `1` |
| `add-track` | `id --feature TEXT --title TEXT --branch TEXT [--rev TEXT] [--parent TEXT]` | `parked` 상태의 새 track과 기본 revision 골격(새 판 표지 포함) 생성. branch가 없으면 release=`pending`으로 생성 | `0` / 중복·검증 거부 `1`; 문법 오류 `2` |
| `set-release` | `branch {merged,parked,pending,pr_open} [--pr N]` | branch의 release 상태와 선택적 PR 번호 설정 | `0` / 검증 거부 `1`; 문법 오류 `2` |
| `set-sim` | `branch udid [--device TEXT]` | branch의 simulator UDID와 선택적 device 설정 | `0` / 검증 거부 `1`; 문법 오류 `2` |
| `set-head` | `track rev head_commit` | `revision.exec.head_commit`을 입력 문자열로 설정 | `0` / 검증 거부 `1` |
| `capture-head` | `track rev` | `git rev-parse HEAD` 결과를 `exec.head_commit`에 설정. 적기 전에 `capture-head → <sha>` 출력 | `0` / dirty worktree·HEAD 획득 실패·검증 거부 `1` |
| `add-unknown` | `track rev --desc TEXT [--shakes-state]` | `approved.unknowns`에 resolution=`pending`인 질문 추가 | `0` / 검증 거부 `1`; 문법 오류 `2` |
| `resolve-unknown` | `track rev --desc TEXT [--resolution TEXT]` | 설명이 정확히 일치하는 첫 unknown의 resolution 변경. 기본값 `answered` | `0` / 대상 없음·검증 거부 `1` |
| `add-block` | `track rev --id TEXT --user-literal TEXT [--actor TEXT]` | status=`open`인 block 추가. actor 기본값은 `사람`. 검증 정책 리비전이면 `cycles_at`(당시 사이클 수)도 기록 | `0` / 검증 거부 `1`; 문법 오류 `2` |
| `resolve-block` | `track rev --id TEXT --resolution TEXT [--actor TEXT]` | ID가 정확히 일치하는 첫 block을 `resolved`로 변경 | `0` / 대상 없음·검증 거부 `1` |
| `add-await` | `track rev --desc TEXT --party {be,designer,user}` | `awaiting` 항목 추가 | `0` / 검증 거부 `1`; 문법 오류 `2` |
| `resolve-await` | `track rev --desc TEXT` | 설명이 일치하는 **모든** awaiting 항목 제거 | `0` / 검증 거부 `1`; 문법 오류 `2` |
| `add-deferred` | `track rev --desc TEXT --reason {followup,harness,intended} [--gate {be,designer,touch}]` | status=`deferred`인 deferred 항목 추가. gate 기본값은 `touch` | `0` / 검증 거부 `1`; 문법 오류 `2` |
| `add-handoff` | `track rev --from-ctx TEXT --to-ctx TEXT --at TEXT [--reason TEXT]` | `handoffs` 배열에 handoff 추가 | `0` / 검증 거부 `1`; 문법 오류 `2` |
| `add-cross-cutting` | `id [--title TEXT]` | 루트 `cross_cutting`에 status=`open`인 항목 추가 | `0` / 검증 거부 `1` |
| `close-cross-cutting` | `id --at TEXT` | ID가 정확히 일치하는 첫 cross-cutting 항목을 닫고 `closed_at` 기록 | `0` / 대상 없음·검증 거부 `1` |
| `set-lane` | `track rev {full,short} --by TEXT --at TEXT [--recommended {full,short}] [--reason TEXT] [--page TEXT]` | 사람이 고른 진행 경로를 `revision.lane`에 기록하고 `lane` evidence 추가 | `0` / 명령·검증 거부 `1`; 문법 오류 `2` |
| `set-review-min` | `track rev n [--by TEXT] [--at TEXT] [--reason TEXT] [--page TEXT]` | 리비전별 리뷰 정족수(`review_min`)와 결정 기록(`review_min_set`) 설정. `n`은 문자열로 받아 핸들러가 정수 검사 | `0` / 명령·검증 거부 `1` |
| `set-close-rule` | `track rev [--by TEXT] [--at TEXT] [--reason TEXT] [--page TEXT]` | 검증 정책 리비전에 1라운드 종료 표지(`close_rule`)와 결정 기록(`close_rule_set`) 추가 | `0` / 명령·검증 거부 `1` |
| `set-needs-human` | `branch msg` | branch의 `needs_human` 문자열 설정. branch가 없으면 release=`pending`과 함께 생성 | `0` / 검증 거부 `1` |
| `clear-needs-human` | `branch` | branch의 `needs_human`을 `null`로 설정. branch가 없으면 release=`pending`과 함께 생성 | `0` / 검증 거부 `1` |

`set-review-min`과 `set-close-rule`의 `--by`·`--at`·`--reason`은 parser에서 필수가 아니다. 빠지면 핸들러가 종료 `1`로 거부한다. 그래서 이 두 명령은 이 세 옵션 누락이 문법 오류 `2`가 되지 않는다.

### `paths` 출력

`paths_rows()`가 경로를 계산하는 유일한 함수다. 출력 키는 다음 순서다.

| 키 | 값 | 접미어 |
|---|---|---|
| `root` | 해석된 프로젝트 루트 | 없음 |
| `config` | `.dlp/config.json` 절대경로. 없으면 값 자체가 `(없음 — 기본값 사용)` | 없음 |
| `area` | 설정의 영역명. 없으면 `(미설정)` | 없음 |
| `docs`, `impl`, `specs`, `private`, `figma_snapshots` | 해당 디렉터리 절대경로 | 실재하지 않으면 `(없음)` |
| `state`, `status` | `DLP_STATE`·`DLP_STATUS` 반영 경로 | 존재 여부를 표시하지 않음 |
| `notes` | `<docs>/dlp-notes` | 존재 여부를 표시하지 않음 |
| `qa_cases` | 설정값이 있으면 그 경로, 없으면 `(미설정)` | 없거나 미설정이면 `(없음)` |
| `understanding` | area가 있을 때만 `<impl>/<area>-understanding` | 실재하지 않으면 `(없음)` |
| `bundle_id`, `parity_repo` | 설정값 또는 `(미설정)` | 미설정이면 `(없음)` |
| `device.<k>` | 기기 설정값(기본값과 병합) | 없음 |
| `layout.<k>` | 레이아웃 폴더 절대경로 | 실재하지 않으면 `(없음)` |
| `layout.tooling_dirs` | 쉼표로 이은 목록 | 없음 |
| `ci.remote`, `ci.batch` | 명령 문자열 또는 `(미설정)` | 미설정이면 `(없음)`. 파일 존재는 보지 않음 |
| `tool.<k>` | 설정 도구 경로(이름순) 또는 `(미설정)` | 미설정이거나 파일이 없으면 `(없음)` |
| `tool.ac_trace`, `tool.dlp` | 스킬에 든 `ac_trace.py`·`dlp.py` | 항상 `(번들)` |
| `ref.<k>` | 참조 문서 경로(이름순) | 프로젝트 파일이면 없음, 스킬 사본으로 떨어지면 `(번들)`, 둘 다 없으면 `(없음)` |
| `feature_doc`, `rois`, `scenario_matrix`, `spec`, `feature_code` | `--feature`를 줄 때만 | `spec`, `feature_code`만 실재하지 않으면 `(없음)` |

`ref.*`가 루트 밖으로 벗어나는 경로(`{impl}/..`가 루트 위를 가리키는 경우)는 파일이 있어도 쓰지 않는다. 스킬 사본이 있는 키는 `process`와 `understanding_format` 둘뿐이다.

### `add-evidence`에서 파싱하는 전체 인자

`kind`는 다음 중 하나다.

`ac_check`, `approval`, `gate`, `handoff`, `harness_feedback`, `lane`, `live_e2e`, `merge`, `note`, `regression`, `review`

모든 kind에 공통으로 파싱되는 선택 옵션은 다음과 같다.

| 종류 | 옵션 |
|---|---|
| 문자열 | `--phase`, `--result`, `--commit`, `--head-commit`, `--command`, `--scope`, `--verdict`, `--device`, `--backend`, `--test-ref`, `--base`, `--mechanism`, `--note`, `--desc`, `--artifact-digest`, `--spec`, `--theme`, `--author-id` |
| 반복 문자열 | `--verifier-id`(검증자마다 한 번) |
| 정수 | `--count`, `--verifier-count` |
| 플래그 | `--codex`, `--red-proven`, `--carry-p3`, `--triage-fix`, `--redesign` |

파서는 옵션과 kind의 조합을 대부분 제한하지 않는다. 예를 들어 `note --phase P4`도 파싱되고, `--theme`는 `--redesign` 없이도 저장된다. 조합 제약은 핸들러 사전 검사(아래 3절)와 `validate()`가 검사하는 것뿐이다. `--carry-p3`·`--triage-fix`·`--redesign`·`--theme`만 핸들러가 조합을 막는다.

## 3. 뮤테이션 커맨드의 필수 필드와 거부 조건

### 명령별 조건

| 명령 | 명령 자체가 요구하는 필드·조건 | 구체적 거부 조건 및 특이 동작 |
|---|---|---|
| `set-phase` | 위치 인자 4개. P1/P2에는 `--side logic\|ui` 필수 | P1/P2에서 side가 없으면 종료 `1`. P1/P2의 `skip`은 파싱되지만 전역 검증의 `I1-enum`으로 거부. P3/P4/P5/P6에 준 `--side`는 무시. `clean_streak`, `round`, `preflight_fail`, `skip_reason`은 split이 아닌 phase에서만 기록된다. 음수 streak/round는 `I1-type`. P4/P5의 skip은 `I1-skip`. P3 `preflight_fail=true`와 pass/skip 조합은 `I-PF`. P6 skip과 counts≠0/0은 `I-P6`. P4를 pass로 설정하면 `P4.cycle_from`을 지금 사이클 수로 옮긴다. P2의 어느 side든 pass로 설정하면 P3의 `preflight_fail`을 삭제한다. 검증 정책 리비전의 수렴 판정은 `--clean-streak`·`--round`를 보지 않는다. |
| `set-counts` | 두 count 옵션 모두 필수. 최신 P5 review가 SOUND 정족수(아래 «리뷰 정족수»)여야 함 | P5 리뷰 조건이 없으면 명령 자체가 종료 `1`. 음수 값은 파싱되지만 `I1-counts`로 거부. bool은 CLI 정수로 입력할 수 없으며, state 수동 입력 시 거부. P5 review의 head가 현재 head와 같은지는 이 명령이 검사하지 않는다. |
| `approve` | `--at` 필수. `--by` 기본값 `사람` | 리비전에 `lane_required=true`인데 온전한 경로 기록이 없으면 `--logic`/`--ui`와 무관하게 거부. 수용조건 대조 표지 리비전의 `--logic`은 `--ac-spec` 필수이고, 대조 루트 환경 변수 검사(8절)와 `ac_trace.check_spec()`(접두어 선언·ID 형식·중복·전부 `(기기)`·접두어 충돌)를 통과해야 하며 `approved.ac_spec`·`ac_digest`를 기록한다. 표지 없는 리비전에 준 `--ac-spec`은 무시. `--logic`과 `--ui`가 모두 없어도 거부하지 않고 `approved.by/at`만 기록. logic 승인 시 P1.logic=pass와 미해결 shakes-state 없음이 필요하고, ui 승인 시 P1.ui=pass 및 `--rois-digest`가 필요하다. 이 조건은 변경 후 `I-A`가 거부한다. `--ui` 없이 준 digest는 저장하지 않는다. 날짜 형식은 검사하지 않는다. |
| `add-evidence` | kind별 필수 필드는 아래 표 참조 | 사전 검사 순서는 아래 «`add-evidence` 사전 검사». 새 head의 P2 GREEN gate는 아래 «새 P2 GREEN gate의 무효화 범위»대로 P3~P6과 counts를 되돌린다. |
| `add-cycle` | `--phase`(P1~P6) 필수. `--resolved`·`--remaining` 기본값 `0`, note 기본값 빈 문자열 | 아래 «`add-cycle` 두 형태» 참조. `resolved`·`remaining`의 값과 다른 숫자와의 관계는 검증하지 않는다. 기존 `cycles`가 리스트가 아니면 append 중 예외가 날 수 있다. |
| `ack-loops` | `--by`, `--reason` 필수 | `loops.verify`가 0이면 거부. 반복 브레이크가 걸린 상태(`verify - acked > 3`)가 아니면 거부. 공백뿐인 by/reason 거부. 통과하면 `loops.acked=verify`로 두고 `loops.acks`에 `{by, at(현재 시각), reason, verify}` 추가. |
| `ack-analysis` | `--phase`(P3~P5), `--by`, `--cause`, `--policy-conflict` 필수 | 사전 검사: by/cause 공백 거부. cause는 20자 이상이고 `파일:라인`(확장자 dart·py·json·yaml·sh·md)을 포함해야 하며, 그 파일이 `DLP_GIT_ROOT` 기준 레포 상대 경로로 실재하고 라인이 범위 안이어야 한다. `yes`면 `--block` 필수, `no`면 `--block` 금지. 변경 시: 검증 정책 리비전만. 지금 검증의 라운드가 정확히 3이고 수렴하지 않았어야 함. 같은 검증에 분석이 이미 있으면 거부. `yes`면 block이 존재하고 resolved이며, 그 block의 `cycles_at`이 3라운드 사이클 위치보다 뒤이고, 다른 분석이 가리키지 않아야 함. |
| `add-triage` | 모든 parser 옵션 필수, `--ref`만 선택 | 사전 검사: desc/fix 공백 거부. `triage_must_fix()`가 «고쳐야 함»이면 `reported` 거부, «아님»이면 `fixed` 거부. `reported`에 `--ref` 거부. `fixed`는 `--ref`가 레포 상대 실재 파일이거나 git이 아는 커밋이어야 함. 변경 시: 검증 정책 리비전만. 그 단계 검증을 마쳤어야 하며, 마지막 라운드의 MED·LOW 개수(P5는 확정 GAP을 뺀 합)를 넘겨 적을 수 없다. |
| `set-track-status` | status choice 필수 | `done`은 `completion_predicate`가 거짓이면 즉시 거부. `active`는 같은 branch의 다른 active track 때문에 `I-B`가 생기면 전체 거부. active 설정 시 해당 branch가 이미 `branches`에 있을 때만 `needs_human=null` 처리. |
| `mark-track-done` | track 필수 | 현재 revision이 없거나 완료 술어가 거짓이면 `완료 술어 미충족`으로 거부. |
| `add-track` | `id`, feature, title, branch 필수. rev 기본값 `v1` | 중복 track ID는 즉시 거부. parent가 truthy인데 기존 track ID가 아니면 `I-P`. 새 track은 항상 parked, visual_exempt=false, counts=null/null로 생성된다. 새 revision에는 표지 다섯 개가 붙는다: `lane_required=true`, `metrics_rev=1`, `verify_rule`, `close_rule`, `ac_trace`. 빈 문자열의 의미 검증은 없다. |
| `set-release` | branch와 release status 필수 | status는 parser choice로 제한. `--pr`은 정수이기만 하면 되며 음수도 코드상 허용. status와 PR 존재 여부의 조합은 검증하지 않는다. |
| `set-sim` | branch, udid 필수 | UDID/device의 빈 문자열 여부·형식·실재성은 검증하지 않는다. 서로 다른 active branch가 같은 truthy UDID를 쓰면 `I-S`. |
| `set-head` | track, rev, head_commit 필수 | 빈 문자열은 일반 CLI 위치 인자로 전달 가능하며 validator는 문자열 타입만 검사하므로 저장될 수 있다. 커밋 해시 형식과 Git 실재 여부는 검사하지 않는다. 완료 술어는 비어 있는 head를 거짓으로 본다. 기존 downstream 상태를 무효화하지 않는다. |
| `capture-head` | track, rev 필수 | 프로젝트 루트(`ROOT`)에서 `git status --porcelain` 출력이 하나라도 있으면 거부. `git rev-parse HEAD` stdout이 비면 거부. Git 명령의 return code를 직접 검사하지 않는다. 획득한 head를 기록할 뿐 downstream 상태를 무효화하지 않는다. |
| `add-unknown` | desc 필수 | 중복 desc를 막지 않는다. `--shakes-state`를 주면 `true`, 없으면 `false`; resolution은 `pending`. 이미 logic 승인 상태에 shaking unknown을 추가하면 `I-A`로 거부된다. |
| `resolve-unknown` | desc 필수. resolution 기본값 `answered` | desc가 같은 첫 항목만 변경. 없으면 거부. resolution enum은 검사하지 않는다. 다만 logic 승인 상태에서 shaking unknown을 해소하려면 정확히 문자열 `answered`여야 `I-A`를 피한다. |
| `add-block` | id, user-literal 필수. actor 기본값 `사람` | ID 중복, 빈 문자열, actor 값은 검증하지 않는다. 추가 즉시 route는 해당 revision에서 STOP한다. 검증 정책 리비전이면 `cycles_at`을 함께 적는다(원인 분석의 정책 충돌 판정에 쓰임). |
| `resolve-block` | id, resolution 필수. actor 기본값 `사람` | ID가 같은 첫 block만 변경. 없으면 거부. resolution/actor의 형식·빈 값은 별도로 검증하지 않는다. |
| `add-await` | desc와 party 필수 | party는 parser choice로 제한. 중복과 빈 desc를 별도로 막지 않는다. awaiting은 revision 완료를 직접 막지 않지만, 모든 non-parked track이 done이고 release=pending이면 branch의 자동 `pr` ACTION을 STOP시킨다. |
| `resolve-await` | desc 필수 | 일치 항목이 없어도 성공한다. 일치하는 항목은 하나가 아니라 모두 제거한다. |
| `add-deferred` | desc와 reason 필수. gate 기본값 `touch` | reason/gate는 parser choice로 제한. deferred는 route와 완료 술어를 막지 않는다. 항목 내용에 대한 validator는 없다. |
| `add-handoff` | from-ctx, to-ctx, at 필수. reason 기본값 빈 문자열 | `handoffs`의 타입·항목·값을 validator와 `_wellformed()`이 검사하지 않는다. 날짜와 context 값 형식도 검사하지 않는다. |
| `add-cross-cutting` | id 위치 인자 필수. title 기본값 빈 문자열 | 중복 ID나 빈 ID를 막지 않는다. 생성되는 중첩 배열은 빈 dict 리스트다. |
| `close-cross-cutting` | id와 at 필수 | ID가 같은 첫 항목만 닫는다. 없으면 거부. `at` 형식은 검사하지 않는다. 이미 closed인 항목을 다시 닫는 것도 막지 않는다. |
| `set-lane` | path, `--by`, `--at` 필수 | `short`: `--recommended` 필수. P2가 시작된 흔적(P2 side가 unknown이 아니거나 P2 gate evidence 존재)이 있으면 거부. P3~P6 흔적(status, preflight_fail, P3~P6 review·cycle, counts 값)이 있으면 거부. `short`→`full`: `--reason` 필수, done track은 거부. 기존 lane이 있으면 `from`에 이전 경로를 남긴다. `lane` evidence는 `{kind, actor, path, at, recommended?, reason?, page?, from?}`. by/at 형식은 검사하지 않는다. |
| `set-review-min` | `n`, 그리고 `--by`·`--at`·`--reason`(핸들러가 필수로 검사) | `n`이 정수 문자열이 아니면 거부. 2..3 밖이면 거부. `--page`를 주면 비어 있지 않아야 함. 기존 값이 있으면 `review_min_set.from`에 남긴다. 2명 리뷰를 적은 뒤 3으로 올리면 그 리뷰가 `I-EV`에 걸려 전체가 거부된다. |
| `set-close-rule` | `--by`·`--at`·`--reason`(핸들러가 필수로 검사) | 검증 정책 리비전만. 이미 표지가 있으면 거부. `--page`를 주면 비어 있지 않아야 함. 이미 1라운드에 수렴할 수 있었던 라운드 뒤에 라운드가 더 있으면 붙인 뒤 `I-VP`로 거부될 수 있다. |
| `set-needs-human` | branch와 msg 필수 | `msg`는 문자열이면 되며 빈 문자열도 저장 가능하다. route는 truthy 값일 때만 STOP하므로 빈 문자열은 STOP을 만들지 않는다. |
| `clear-needs-human` | branch 필수 | 없는 branch도 새로 만들고 release=pending, needs_human=null로 저장한다. |

### `add-evidence` 사전 검사

`_apply()` 전에 다음 순서로 검사하며, 하나라도 걸리면 종료 `1`이다.

1. `ac_check`: `--artifact-digest`를 손으로 주면 거부. `--spec`과 `--head-commit` 필수. `ac_root_problem()`(8절 «Git 저장소 전제») 통과 필요. `ac_trace.check()`가 문제(태그 없는 조건, 스펙에 없는 태그, 접두어 충돌, 시험 폴더 없음 등)를 내면 요약과 함께 거부. 통과하면 spec·digest를 명령이 채우고 `--phase`가 없으면 `P2`. 이어서 `ac_trace.tests_fingerprint()`로 시험 지문(태그 단 시험 파일과 그 파일이 상대경로로 부르는 시험 폴더 도우미)을 센다.
2. kind별 필수 필드(아래 표). 누락 시 `<kind> 증거 필수필드 --<field> 누락`.
3. gate/review/live_e2e는 `--head-commit` 필수.
4. `--scope ac-trace`인 review는 `--phase P2`만.
5. `--author-id`·`--verifier-id`(검증자 신원)는 review에만 쓴다. 하나라도 주면 `panel_problem()`을 통과해야 한다(아래 «검증자 신원»). 신원을 주면 `--verifier-count`는 `--verifier-id` 수로 채워지고, 따로 준 값이 그 수와 다르면 거부한다. review는 이렇게 정해진 검증자 수가 정족수 이상이어야 한다. 정족수는 계획-테스트 대조 리뷰(P2·`ac-trace`)면 1, 그 밖에는 그 리비전의 `review_min_of()`. `--codex`는 정족수를 대신하지 않는다.
6. `--carry-p3`는 `gate --phase P2 --result GREEN`에만.
7. `--triage-fix`는 `gate --phase P2 --result GREEN`에만, `--carry-p3`와 함께 쓰지 못함.
8. `--redesign`은 `--phase P6`와 비지 않은 `--theme`가 함께 있어야 함.
9. `--theme`는 60자 이하, 비지 않음, `|`·줄바꿈 없음.

변경 함수 안에서 추가로 거부하는 것:

- `ac_check`: 표지 리비전에 승인 지문이 있으면 스펙이 `approved.ac_spec`과 같고 지문이 `approved.ac_digest`와 같아야 한다. 통과하면 `prefix`, `ids`, `device_ids`, `at`(현재 시각), `ac_root`를 함께 저장한다. 시험 지문은 `tests_digest`·`tests_files`·`tests_helpers`로 저장한다. 앞의 SOUND 대조 리뷰가 본 `tests_digest`와 다르면 «대조 리뷰를 다시 받아야 P2 가 끝난다»는 안내와 `ac_trace.py delta --spec … --base <리뷰 head> --head <새 head>` 명령을 출력한다(거부는 아니다).
- 계획-테스트 대조 리뷰: 앞에 `ac_check`가 있어야 하고, `--head-commit`이 가장 최근 `ac_check`의 head와 같아야 한다. `--artifact-digest`를 주면 최근 대조의 지문과 같아야 하며, 주지 않으면 최근 대조의 지문을 적는다. 최근 대조에 `tests_digest`가 있으면 리뷰에도 그 값을 옮겨 적는다.
- `--triage-fix`: 아래 «새 P2 GREEN gate의 무효화 범위»의 거부 조건.

모든 review evidence에는 `quorum_rev=1` 표지가 붙는다. `--codex`를 주면 `codex=true`로 남지만 이 표지가 붙은 리뷰에서는 정족수로 세지 않는다.

### 검증자 신원

`add-evidence … review`와 `add-cycle`은 `--author-id <작업자 ID>`와 `--verifier-id <검증자 ID>`(검증자마다 반복)를 받는다. 둘 중 하나라도 주면 기록에 `panel_rev=1`(`PANEL_REV`)·`author_id`·`verifier_ids`가 들어가고 `verifier_count`는 `verifier_ids`의 수가 된다. `panel_problem()`이 거부하는 것은 다음과 같다.

- `panel_rev`가 정수 1이 아님(세 필드 가운데 일부만 있는 기록 포함)
- `author_id`나 `verifier_ids`의 값이 `codex:`·`claude:`·`human:` 접두와 실제 ID 꼴(`VERIFIER_ID_RE`)이 아님. 검증자가 한 명도 없어도 거부
- 같은 검증자 ID가 두 번 나옴(접두나 대소문자만 다른 것도 같은 ID로 본다)
- 작업자 ID가 검증자 ID에 들어 있음(자기검증)
- `verifier_count`가 `verifier_ids`의 수와 다름

신원 필드가 있는 기록은 `_isolated_quorum()`에서 `panel_problem()`이 없어야 정족수로 인정되고, 옛 Codex 경로(`codex is True`)로는 통과하지 못한다. 신원 필드가 없는 기록은 예전처럼 `verifier_count`만 본다.

### `add-cycle` 두 형태

| 형태 | 조건 | 저장 구조 / 거부 조건 |
|---|---|---|
| 옛 형태 | `--high`·`--medium`·`--low`를 모두 생략 | `metrics_rev`가 있는 리비전이면 거부. `--verifier-count`·`--gaps`를 주면 거부. 경고를 출력하고 `{n, phase, found(기본 0), resolved, remaining, note, logged_at, themes?}` 저장. 지표 집계에는 빠지지만 P4 브레이크(`p4_rounds`)는 센다. |
| 새 형태 | 셋을 모두 줌 | 일부만 주면 거부. 음수 거부. `--found` 생략 시 합, 주면 합과 같아야 함. `--verifier-count`·`--gaps`는 검증 정책 리비전의 P3~P5에만. 검증 정책 리비전의 P3~P5 라운드는 `--verifier-count ≥ review_min_of()` 필수(`--author-id`·`--verifier-id`를 주면 검증자 수는 ID 수이고 «검증자 신원» 검사를 통과해야 한다), `--gaps`는 P5에만 0..MED+LOW(MED·LOW GAP은 마무리 정리로 가므로 새 기록에는 적지 않는다. 옛 기록용). 이미 수렴한 검증에 라운드 추가 거부, 4라운드 초과 거부, 4라운드는 `ack-analysis` 기록 뒤에만. 저장: `{n, phase, found, resolved, remaining, high, medium, low, at, note, themes?, verifier_count?, panel_rev?, author_id?, verifier_ids?, gaps?}`. |

`--root-theme`는 반복 가능하며 각 값이 `--theme`와 같은 이름 규칙을 지켜야 한다. `n`은 append 직전 길이+1이다.

### evidence kind별 필수 필드

| kind | 핸들러/validator 필수 필드 | 추가 제약 |
|---|---|---|
| `gate` | `phase`, `result`, `head_commit` | result는 `GREEN` 또는 `RED`. phase 값 자체는 `P2`로 제한되지 않음. `triage_fix`는 봉인이 있는 P2 GREEN gate에만(`I-TF`) |
| `review` | `phase`, `verdict`, `head_commit` | verdict는 `SOUND` 또는 `UNSOUND`; 명령 추가 시 verifier_count가 정족수 이상이어야 함. 검증자 신원(`panel_rev`·`author_id`·`verifier_ids`)은 review에만 있을 수 있다(`I-EV`). 따라서 정족수를 충족한 UNSOUND도 유효한 evidence로 저장 가능. `scope=ac-trace`는 P2에만 |
| `live_e2e` | `device`, `head_commit` | device/head가 빈 값이면 거부 |
| `approval` | `scope`, `actor` | **CLI에 `--actor`가 없으므로 `add-evidence approval`은 항상 필수 필드 누락으로 거부된다.** approval은 `approve` 명령으로는 생성 가능 |
| `lane` | `path`, `actor`, `at` | **CLI에 `--path`·`--actor`·`--at`이 없으므로 `add-evidence lane`은 항상 거부된다.** `set-lane`만 생성. path는 `full`/`short`(`I-EV`) |
| `ac_check` | `spec`, `head_commit`, `artifact_digest` | digest는 명령이 대조 결과로 채운다. `ids`가 비지 않은 리스트여야 함(`I-EV`) |
| `regression` | `test_ref` | 내용 형식은 검사하지 않음. `--red-proven`과 함께 P2에 적으면 RED 기록으로 셈 |
| `merge` | `base` | 내용 형식은 검사하지 않음 |
| `harness_feedback` | `desc` | 내용 형식은 검사하지 않음 |
| `note` | 없음 | 제공된 공통 옵션만 선택적으로 저장. `--phase P2 --red-proven`이면 RED 기록으로 셈. `--phase P6 --theme --redesign`이면 재설계 기록 |
| `handoff` | 없음 | 제공된 공통 옵션만 선택적으로 저장. `add-handoff` 명령이 쓰는 `revision.handoffs`와는 별도 저장소 |

evidence validator의 공통 추가 제약은 다음과 같다.

- kind는 위 11종만 허용한다.
- `verifier_count`가 있으면 bool이 아닌 정수이면서 0 이상이어야 한다.
- `codex`가 있으면 bool이어야 한다.
- 검증자 신원 필드(`panel_rev`·`author_id`·`verifier_ids`)가 하나라도 있으면 review여야 하고 `panel_problem()`이 없어야 한다.
- `head_commit`이 있으면 문자열이어야 한다.
- `quorum_rev`가 있으면 1 이상 정수여야 하고, review면 격리 검증자 수가 정족수 이상이어야 한다.
- 검증 정책 리비전의 review는 `quorum_rev`가 있어야 한다.
- gate/review/live_e2e는 `head_commit`이 필요하다. 단, 수동 state의 evidence에 `source="board-migration"`이 있으면 validator만 통과할 수 있다. `add-evidence` CLI에는 `--source`가 없으므로 이 예외를 만들 수 없다.
- `board-migration` 예외 evidence는 `_head_ok()`의 완료용 head 증거로 사용할 수 없다.
- review 완료 판정은 해당 phase의 **마지막 review evidence 하나만** 본다. 옛 SOUND 뒤에 최신 UNSOUND가 있으면 완료되지 않는다.

### 리뷰 정족수

`_review_ok(e, rev)`는 `verdict == "SOUND"`이고 다음 중 하나일 때 참이다.

1. bool이 아닌 정수 `verifier_count`가 `quorum_need()` 이상이고, 검증자 신원 필드가 있으면 `panel_problem()`이 없음
2. 검증 정책 리비전이 **아니고**, 리뷰에 `quorum_rev`와 검증자 신원 필드가 **없으며**, `codex is True`(옛 기록 전용 경로)

`quorum_need()`의 값:

| 경우 | 정족수 | 상수 |
|---|---:|---|
| 계획-테스트 대조 리뷰(review·P2·`scope=ac-trace`) | 1 | `AC_REVIEW_MIN` |
| `review_min` 기록이 온전한 리비전 | 그 값(2 또는 3) | `REVIEW_MIN_FLOOR`..`REVIEW_MIN` |
| `review_min` 기록이 망가진 리비전 | 3 | `REVIEW_MIN` (fail-closed) |
| 기록 없는 검증 정책 리비전 | 2 | `POLICY_REVIEW_MIN` |
| 기록 없는 옛 리비전 | 3 | `REVIEW_MIN` |

`add-evidence`는 항상 `quorum_rev`를 붙이므로, CLI로 새로 적는 리뷰는 Codex 경로를 쓸 수 없다. 다수결(검증자별 판정 집계)은 계산하지 않는다. `verdict` 한 필드와 검증자 수만 본다.

### 새 P2 GREEN gate의 무효화 범위

`add-evidence ... gate --phase P2 --result GREEN --head-commit NEW`에서 **가장 최근 GREEN P2 gate**(`latest_green_gate`)의 head와 NEW가 다를 때만 동작한다. 앞에 GREEN gate가 하나도 없을 때(첫 GREEN)도 동작한다. RED gate는 «앞 head» 판정에 쓰지 않는다. 같은 head이면 아래 어느 것도 하지 않고 evidence만 추가한다.

#### 예외 1: `--triage-fix` (마무리 정리 봉인)

`triage_fix_problem()`이 문제를 내면 종료 `1`로 거부한다. 받는 조건은 다음을 모두 만족할 때다.

- 검증 정책 리비전
- 앞 GREEN gate가 있고 NEW가 그 head와 다름
- P3·P4·P5가 모두 `phase_done`이고, skip이 아닌 단계의 최신 리뷰가 정족수 SOUND이며 앞 head에 묶임
- 마무리 정리가 다 적힘(`triage_missing` 없음), 봉인되지 않은 fixed 항목이 있음
- `git diff`로 앞 head와 NEW 사이 바뀐 파일을 구했고 1..400개

통과하면 무효화도 반복 카운트도 하지 않는다. gate에 `triage_fix=true`를 붙여 추가하고, skip이 아닌 P3~P5의 최신 리뷰를 NEW head로 복사(`triage_from=<앞 head>`, `quorum_rev`)한 뒤, `triage_seals`에 `{from_head, to_head, paths, items, triage_n, at}`를 추가한다.

#### 일반 경로와 예외 2: `--carry-p3`

1. `--carry-p3`이면 `git diff`(`DLP_GIT_ROOT`)로 바뀐 파일을 구해 `p3_carry_problem()`을 본다. 거부 이유가 있으면 `P3 이어받지 않음 — …`을 출력하고 평소처럼 진행한다(명령 거부 아님). 이유가 없으면 최신 P3 리뷰를 NEW head로 복사(`carried_from`, `carry_paths`, `carried_at`, `quorum_rev`)할 준비를 한다.
   - 이어받기 조건: 앞 GREEN head가 있고 NEW와 다름, P3가 skip 아님, 앞 head에서 P3가 `phase_done`, 최신 P3 리뷰가 정족수 SOUND이고 앞 head에 묶임, 그 리뷰가 격리 검증자 수로 정족수를 채움(옛 Codex 리뷰 불가), diff 성공, 바뀐 파일 400개 이하, 모든 파일이 «화면과 무관한 경로»(`NON_RENDER_PATTERNS`) 안에 있고 `.rois.json`·`assets/` 아래(`RENDER_FORCE_PATTERNS`)가 아님.
2. 앞 head가 비지 않은 문자열이고 `verification_started(rev, 앞 head)`이면 `loops.verify`를 1 늘리고 `loops.acked` 기본값 0, `loops.log`에 `{at, from, to}`를 추가한다. 앞 head에서 검증이 시작됐다는 것은 P3(이어받은 것 제외)·P4·P5·P6 중 pass가 있거나 앞 head에 묶인 P3~P5 리뷰(이어받은 것 제외)가 있다는 뜻이다. wip은 보지 않는다. `loops`가 dict가 아니면 거부.
3. 아래 무효화를 적용한다. 검증 정책 리비전이면 무효화 전에 P3~P5 각각 `policy_converged()`였는지 기록해 둔다.
4. gate evidence를 추가하고, 이어받기를 했으면 그 뒤에 복사한 P3 리뷰를 추가한다.

| 대상 | 무효화 |
|---|---|
| P3 | 이어받기가 성립했으면 아무것도 바꾸지 않음(status·streak·round·round_from 유지) |
| P3, P4, P5 | 검증 정책 리비전에서 무효화 전에 수렴했던 단계는 `round_from`을 지금 사이클 수로 옮김(새 검증은 1라운드부터). 수렴하지 않았던 단계는 라운드를 이어 센다 |
| P3, P4, P5 | status가 `pass`일 때만 `unknown`으로 변경 |
| P3, P4, P5 | `clean_streak`, `round` 삭제 |
| P4 | `cycle_from`을 지금 사이클 수로 옮김(P4 브레이크를 새 루프부터 셈) |
| P6 | status가 `pass` 또는 `skip`이면 `unknown`으로 변경 |
| P6 | `skip_reason`, `round` 삭제 |
| counts | `open_gaps=null`, `needs_sim=null` |

P3가 `skip`이면 status는 유지된다. wip status, `preflight_fail`, 기존 evidence·cycles·`loops.acked`·`triage`·`analyses`는 삭제하지 않는다. 수용조건 대조(`ac_check`)는 지우지 않지만, head가 바뀌면 `ac_trace_stale()`이 route와 완료 판정에서 다시 요구한다.

## 4. 불변식

`validate()`가 실제로 출력하는 식별자를 그대로 사용했다. 출력 형식은 `[<코드>] <위치>: <메시지>`다. `I1-*`도 코드상 오류 식별자이므로 함께 싣는다. 일부 코드(`I-VP`, `I-TR`, `I-TF`, 일부 `I1-type`)는 `policy_problems()`가 만들어 `validate()`가 그대로 옮긴다. 아래 표의 36개가 전부다.

### 구조·타입·열거형

| 식별자 | 금지하는 상태 |
|---|---|
| `I1-type` | `tracks`가 리스트가 아님; branch 정보가 dict가 아님, `needs_human`·`sim.udid`가 null/문자열이 아님; track/phase/logic-ui/exec/counts/approved/blocks/awaiting/deferred/triage/analyses/evidence/cycles/cross_cutting 및 중첩 값의 잘못된 컨테이너 타입; `visual_exempt`·승인값의 잘못된 스칼라 타입; exec head/branch의 비문자열; block id 비문자열; streak/round의 음수·bool·비정수; `P4.cycle_from`·`P3~P5.round_from`이 사이클 수 이하 정수가 아님; `metrics_rev`가 1 이상 정수가 아님; `loops`가 dict가 아니거나 `loops.log`/`acks`가 dict 리스트가 아님; `lane`이 dict가 아님; `lane_required`가 bool이 아님; `ac_trace`·`verify_rule` 값이 정해진 날짜 문자열이 아님; `close_rule`이 검증 정책 리비전 밖에 있거나 값이 다름; `close_rule_set`만 있거나 by·at·reason이 비었거나 page가 빈 문자열; `triage_seals`가 dict 리스트가 아님 |
| `I1-dup` | 중복 track ID |
| `I1-enum` | track status, branch release status, phase status, skip_reason, block status, evidence kind 등이 허용 집합 밖인 상태. P1/P2 side의 `skip`도 이 코드로 금지 |
| `I1-skip` | P4 또는 P5를 `skip`으로 둔 상태. 상수에는 P1/P2도 포함되지만 split phase는 앞선 `I1-enum`으로 잡힘 |
| `I1-counts` | `open_gaps`·`needs_sim`이 `null` 또는 bool이 아닌 0 이상 정수가 아닌 상태 |
| `I1-branch` | 현재 revision의 `exec.branch`와 track의 `branch` 어느 쪽에도 branch가 없거나, 선택된 branch가 문자열이 아닌 상태 |
| `I1-rev` | `current_rev`와 같은 `rev` ID를 가진 revision이 없는 상태 |

### 상태 머신 불변식

| 식별자 | 금지하는 상태 |
|---|---|
| `I-PK` | current revision의 phase 키 집합이 정확히 `P1`~`P6`이 아님. 누락과 P7 등 여분 모두 금지 |
| `I-EV` | evidence kind별 필수 필드 누락; verifier_count/codex/head 타입 오류; review verdict 또는 gate result 오류; 신규 gate/review/live_e2e의 head 누락; 검증 정책 리비전 review에 `quorum_rev` 없음; `quorum_rev`가 1 이상 정수가 아님; `quorum_rev` 리뷰의 격리 검증자 수가 정족수 미만; 검증자 신원 필드가 review 밖에 있거나 `panel_problem()`에 걸림; `scope=ac-trace` 리뷰가 P2가 아님; `ac_check`의 `ids`가 비었음; `lane` evidence의 path가 full/short가 아님 |
| `I-M` | P1~P6 중 어떤 phase가 pass인데 앞 phase가 `phase_done()` 기준으로 미완인 순서 역행. P2 `phase_done`은 수용조건 대조 기록까지 포함하므로 표지 리비전에서는 대조 기록 없이 P3 이상을 pass로 둘 수 없다. P2 양 side pass인데 최신 P2 gate가 GREEN이 아닌 상태도 포함 |
| `I-AC` | 수용조건 대조 표지 리비전에서 P2 양 side가 pass인데 대조 기록·SOUND 대조 리뷰·RED 기록 중 하나가 없음(head 일치는 보지 않음); 표지 리비전이 logic 승인됐는데 `approved.ac_digest`가 없음 |
| `I-W` | 한 current revision 안에서 wip인 phase/side가 2개 이상 |
| `I-A` | 승인과 P1/증거의 모순: logic 승인인데 P1.logic 미통과 또는 logic approval evidence 없음 또는 미해결 shaking unknown 존재; ui 승인인데 P1.ui 미통과 또는 rois_digest 없음 또는 ui approval evidence 없음 |
| `I-A2` | P2.logic이 pass인데 logic 미승인, 또는 P2.ui가 pass인데 ui 미승인 |
| `I-Q` | P3/P4/P5가 pass인데 해당 phase의 최신 review가 SOUND 정족수(3절 «리뷰 정족수»)를 충족하지 않음 |
| `I-V` | P3가 skip인데 track의 `visual_exempt`가 정확히 bool `true`가 아님 |
| `I-PF` | P3 `preflight_fail`이 truthy인데 P3 status가 unknown/wip가 아님 |
| `I-P6` | P6가 skip인데 counts가 정확한 정수 `0/0`이 아님 |
| `I-C` | track status가 done인데 `completion_predicate`가 거짓 |
| `I-P` | truthy `parent_track`이 전체 track ID 목록에 없음 |
| `I-T` | `route_rev()`가 예외를 내거나 kind가 ACTION/STOP/DONE 중 하나가 아님 |
| `I-B` | 같은 branch에 active track이 2개 이상 |
| `I-S` | active track이 있는 서로 다른 branch들이 같은 truthy simulator UDID를 공유 |
| `I-X` | cross-cutting status가 open/closed가 아님 |

### 기록·진행 경로·검증 정책 불변식

| 식별자 | 금지하는 상태 |
|---|---|
| `I-CY` | `logged_at`이 시각 형식(`%Y-%m-%dT%H:%M:%S%z`)이 아님; `metrics_rev` 리비전에 `at` 없는 사이클; `at`이 있는 사이클의 at 형식 오류, phase가 P1~P6 밖, high·medium·low 중 0 이상 정수가 아닌 값, found가 세 값의 합과 다름 |
| `I-TH` | 사이클 `themes`가 비었거나 리스트가 아니거나 이름이 60자 초과·빈 값·`|`·줄바꿈 포함; `redesign` 필드가 있는 evidence가 `redesign=true`·`phase=P6`·유효한 `theme`를 함께 갖지 않음 |
| `I-LOOP` | `loops.verify`·`loops.acked`가 bool이 아닌 0 이상 정수가 아님; `acked > verify` |
| `I-CARRY` | `carried_from`이 P3 review가 아닌 evidence에 있음; `carry_paths`가 400개 이하 문자열 리스트가 아님; carry_paths에 화면 경로가 있음; 이어받은 리뷰의 격리 검증자 수가 정족수 미만; 앞에 출처 리뷰(P3·carried_from head·SOUND·격리 정족수)가 없음; 검증자 수·신원이 출처 리뷰와 다름 |
| `I-L` | `lane.path`가 full/short가 아님; by/at 없음; short인데 `recommended`가 full/short가 아님; 최신 `lane` evidence의 path가 `lane.path`와 다름 |
| `I-L2` | 짧은 경로인데 P3~P6 흔적(status, preflight_fail, review, cycle, counts 값)이 있음 |
| `I-L3` | `lane_required=true`인 리비전이 logic 이상 승인됐는데 온전한 경로 기록이 없음 |
| `I-L4` | 짧은 경로를 고른 마지막 `lane` evidence보다 앞에 P2 gate evidence가 있음 |
| `I-RM` | `review_min_set`만 있고 `review_min`이 없음; `review_min`이 2..3 정수가 아님; `review_min_set`이 없거나 by·at·reason이 비었음; page가 빈 문자열 |
| `I-VP` | 옛 리비전에 `triage`·`analyses`·`triage_seals`·`triage_fix`/`triage_from` evidence·P3~P5 `round_from`·사이클 `verifier_count`/`gaps`/검증자 신원 필드가 있음. 검증 정책 리비전에서: `metrics_rev` 없음; 사이클 `n`이 겹치지 않는 정수가 아님; 사이클의 검증자 신원이 `panel_problem()`에 걸림; P3~P5 라운드에 `verifier_count≥2` 없음; 다른 phase 사이클에 verifier_count나 검증자 신원 필드; gaps가 P5 밖이거나 MED+LOW 초과; 한 검증의 라운드가 4 초과; 수렴한 라운드(최소 라운드 이상이고 깨끗함) 뒤에 라운드가 더 있음; 4라운드가 원인 분석 없이 또는 분석보다 먼저 열림; 원인 분석의 phase가 P3~P5 밖, 같은 검증에 둘, seq_from·cycles_at 위치 오류, 3라운드 HIGH가 아닌 검증에 있거나 3라운드보다 먼저 적힘, by·cause·at 없음, cause가 20자 미만이거나 `파일:라인` 없음, policy_conflict가 bool이 아님, 정책 충돌인데 resolved block을 가리키지 않거나 그 block의 cycles_at이 3라운드 뒤·분석 앞이 아님, 같은 block을 두 분석이 가리킴, 충돌이 아닌데 block을 적음 |
| `I-TR` | 정리 항목 id 중복; 항목의 phase가 P3~P5 밖, cycle이 정수가 아님, severity가 medium/low 밖, desc/fix 빈 값, impact·difficulty·time이 H/M/L 밖, status가 fixed/reported 밖, id 없음, at이 시각이 아님, fixed인데 ref 없음, reported인데 ref 있음, 판정 불가(등급·규칙), `must_fix`가 기록된 규칙의 판정과 다름, 고쳐야 할 항목이 reported, 고칠 항목이 아닌데 fixed; 가리키는 사이클이 없음; 한 라운드의 항목이 그 라운드의 MED·LOW(P5는 확정 GAP 제외)보다 많음 |
| `I-TF` | 봉인의 from/to head가 서로 다른 문자열이 아니거나 at이 없음; paths가 1..400개 문자열 리스트가 아님; items 없음; triage_n이 항목 수 이하 정수가 아님; 봉인한 id가 봉인 앞에 적힌 fixed 항목이 아님; 같은 id를 두 번 봉인; 봉인에 맞는 P2 GREEN `triage_fix` gate가 없음; `triage_fix`가 봉인 없는 gate나 다른 evidence에 있음; `triage_from` 리뷰가 봉인과 맞지 않거나 출처 리뷰(앞 head·SOUND·정족수)가 앞에 없거나 검증자 수·판정·신원이 출처와 다름 |

### validator가 검사하지 않는 주요 항목

다음은 스키마처럼 보이지만 코드에서 검증하지 않거나 부분적으로만 검증한다.

- `schema_version`의 존재·타입·값
- 루트 `branches`가 dict인지 여부: 비-dict이면 `_d()`가 빈 dict로 취급하며 별도 오류를 내지 않는다. 각 branch 값이 dict인지는 검사한다.
- 루트 state 자체가 dict인지 여부: dict가 아니면 `state.get(...)`에서 예외가 날 수 있다.
- current revision이 아닌 과거 revisions의 구조와 불변식. `metrics`는 과거 revision도 읽지만 검증하지 않는다.
- track `id`의 존재·타입, `feature`, `title`, revision의 `rev` 타입·필수 여부·revision ID 중복. track ID 중복만 `I1-dup`으로 검사한다.
- branch가 `branches` 맵에 실제 등록되어 있는지 여부
- P3 skip의 `skip_reason` 필수 여부와 structural/norev 제한
- 사이클의 `resolved`·`remaining` 값과 다른 숫자와의 관계. `at`·`logged_at`이 둘 다 없는 옛 사이클의 phase·숫자(표지 없는 리비전)
- handoffs의 컨테이너와 항목 구조
- awaiting/deferred/unknown/cross-cutting의 대부분의 필드 존재·내용·중복
- block ID 중복, approval evidence의 scope enum
- evidence의 phase enum과 head의 Git 커밋 형식·실재성. 커밋 형식은 이어받기·봉인의 `git diff`(16진수 7~40자만 받음)에서만 본다.
- 원인 분석의 `파일:라인`이 지금도 실재하는지(적는 순간 `ack-analysis`만 본다)
- 마무리 정리 `ref`가 지금도 실재하는지(적는 순간 `add-triage`만 본다)
- release status와 PR 번호의 일관성

## 5. `route` 판정 로직

CLI `route`는 먼저 `validate(state)`를 실행한다. 오류가 하나라도 있으면 실제 routing을 출력하지 않고 종료 `1`이다. 아래 로직은 검증된 상태에 대해 `route(state)`가 계산하는 순서다.

### 5.1 브랜치 단위 선택

브랜치 이름은 `state.branches`의 키와 track에서 계산한 branch의 합집합이다. track branch는 current revision의 truthy `exec.branch`를 우선하고, 없으면 `track.branch`를 사용한다.

```mermaid
flowchart TD
    A["브랜치 하나 선택"] --> B{"branch 이름이 null?"}
    B -->|예| B1["STOP: 브랜치 미상"]
    B -->|아니오| C{"branch.needs_human이 truthy?"}
    C -->|예| C1["STOP: needs_human"]
    C -->|아니오| D{"active track 수"}
    D -->|2개 이상| D1["STOP: 브랜치 직렬 위반"]
    D -->|1개| E{"current revision 존재?"}
    E -->|아니오| E1["STOP: current_rev 부재"]
    E -->|예| F["route_rev(revision, track)"]
    F --> G{"결과가 visual-verify 또는<br/>feature-runtime-qa ACTION?"}
    G -->|예, sim.udid 없음| G1["STOP: sim UDID 미지정 (R7)"]
    G -->|아니오| G2["route_rev 결과 유지"]
    D -->|0개| H{"branch track 수"}
    H -->|0| H1["STOP: 빈 브랜치"]
    H -->|1 이상| I["eligible = status != parked"]
    I --> J{"eligible 수가 0?"}
    J -->|예| J1["STOP: 모든 track parked"]
    J -->|아니오| K{"eligible 전부 done?"}
    K -->|아니오| K1["STOP: active track 미지정"]
    K -->|예| L{"release=pending 이고<br/>done track에 awaiting 존재?"}
    L -->|예| L1["STOP: done_modulo_await"]
    L -->|아니오| M{"release.status"}
    M -->|pending| M1["ACTION → pr"]
    M -->|parked| M2["STOP: PR 보류"]
    M -->|pr_open| M3["STOP: PR 열림, 머지 대기"]
    M -->|merged| M4["DONE: 릴리스 완료"]
```

`release.status`가 없으면 `pending`으로 본다. `done_modulo_await` STOP 사유에는 awaiting이 남은 track ID와 `dlp set-release <branch> pr_open`으로 명시 승인하는 방법이 들어간다. `non_parked()`는 status가 parked가 아닌 모든 track을 반환한다. 즉 잘못된 status도 함수만 직접 호출하면 eligible이지만, CLI `route`에서는 validator가 먼저 막는다.

R7 sim 검사는 skill이 `visual-verify`·`feature-runtime-qa`인 ACTION에만 걸린다. 검증 정책 리비전에서 «검증을 마쳤고 기록만 남은» ACTION은 skill이 null이므로 UDID를 요구하지 않는다.

### 5.2 active revision의 `route_rev` 우선순위

다음 조건을 위에서부터 처음 만족하는 순간 하나의 결과를 반환한다. «정책»은 `verify_rule` 표지가 있는 검증 정책 리비전, «옛»은 표지가 없는 리비전이다.

| 순서 | 조건 | 결과 |
|---:|---|---|
| 1 | open block 존재 | STOP: 미해소 ⛔BLOCK |
| 2 | `approved.logic`이 정확히 true가 아님, P1.logic이 unknown/wip | ACTION → `feature-plan` (P1 로직) |
| 3 | 위와 같고, `lane_required`인데 경로 기록 없음 | STOP: P1-logic 승인 대기 + 진행 경로 답(set-lane 뒤 approve) |
| 4 | 위와 같고 그 밖 | STOP: P1-logic 승인 대기 |
| 5 | logic만 승인, P2.logic != pass | ACTION → `feature-implement` (logic-only P2) |
| 6 | logic만 승인, P1.ui가 unknown/wip | ACTION → `feature-plan` (P1-ui) |
| 7 | logic만 승인, 그 밖 | STOP: P1-ui 승인 대기 |
| 8 | 경로가 short가 아니고 `loops.verify - loops.acked > 3`이고 완료 술어 거짓 | STOP: 검증-수정 반복(상한 `LOOP_LIMIT=3`). `ack-loops` 안내 |
| 9 | P2 미완. 양 side pass·최신 gate GREEN인데 수용조건 대조 문제가 남음 | ACTION → `feature-implement` (P2 수용조건 대조 미완: 사유) |
| 10 | P2 미완, 그 밖 | ACTION → `feature-implement` (P2 미완/게이트 RED) |
| 11 | `ac_trace_stale()` 문제 있음(대조 head ≠ 최신 P2 gate head, 지문 불일치, 대조 리뷰 지문 불일치, 대조 리뷰 뒤 시험 지문(`tests_digest`) 변경 등) | ACTION → `feature-implement` (P2 수용조건 대조 미완) |
| 12 | 경로가 short | 완료 술어 참이면 DONE(짧은 경로 완료), 아니면 ACTION → `feature-implement` (head-bound P2 게이트 보강) |
| 13 | 정책: P3·P4·P5 순으로 미완 단계의 `policy_stop()` | STOP: 지금 검증의 라운드가 4 이상이고 수렴 안 함 → 사용자 보고(더 열지 않음). 라운드가 정확히 3이고 수렴 안 함, 원인 분석 없음 → 원인 분석 STOP(`ack-analysis` 안내) |
| 14 | `open_gaps > 0`이고 P3·P4가 둘 다 완료는 아님(P5 먼저 갈래) | P6 round > 3이면 STOP: P6 에스컬레이션, 아니면 ACTION → `feature-gap-fix` (P3·P4 전에 확정 GAP 수정). `needs_sim`만 있으면 이 갈래를 타지 않음 |
| 15 | P3 `preflight_fail` truthy | ACTION → `feature-implement` (P2로 되돌림) |
| 16 | P3 미완 | 정책: 수렴했으면 ACTION(skill null, 리뷰 증거와 `set-phase P3 pass`를 적으라는 사유), 아니면 ACTION → `visual-verify` (n+1라운드). 옛: round > 3이면 STOP: P3 에스컬레이션, 아니면 ACTION → `visual-verify` |
| 17 | P4 미완 | 정책: 16과 같은 방식으로 `feature-runtime-qa`. 옛: `p4_rounds() > 3`이면 STOP: P4 에스컬레이션, 아니면 ACTION → `feature-runtime-qa` |
| 18 | P5 미완 | 정책: 16과 같은 방식으로 `feature-scenario-audit`(+재설계 원인의 LOW 미룸 안내). 옛: round > 3이면 STOP: P5 에스컬레이션, 아니면 ACTION → `feature-scenario-audit` |
| 19 | counts 중 하나라도 유효한 0 이상 정수가 아님 | ACTION → `feature-scenario-audit` (카운트 미확정) |
| 20 | `open_gaps > 0` 또는 `needs_sim > 0` | P6 round > 3이면 STOP: P6 에스컬레이션, 아니면 ACTION → `feature-gap-fix` (+근본 원인 재설계 안내) |
| 21 | P6 미완 | P6 round > 3이면 STOP: P6 에스컬레이션, 아니면 ACTION → `feature-gap-fix` |
| 22 | 정책: 마무리 정리가 안 끝난 단계가 있음 | ACTION(skill null): 단계별 `적은 수/필요 수`와 `add-triage` 안내 |
| 23 | 정책: 봉인되지 않은 fixed 정리 항목이 있음 | ACTION(skill null): 고친 커밋으로 `gate … --triage-fix`를 적으라는 안내 |
| 24 | 완료 술어 참 | DONE: track done 마킹 대상 |
| 25 | 그 밖 | ACTION → `feature-implement` (head-bound 게이트/리뷰 증거 보강) |

세부적으로 다음 사항이 중요하다.

- open block은 다른 모든 revision 판정보다 우선한다.
- `approved_state()`는 승인값이 정확히 bool `true`인지 본다. 문자열 `"true"`는 승인으로 보지 않는다.
- logic-only 상태에서는 P2.logic pass까지 허용하지만 P2.ui로 직접 route하지 않는다. P2.logic이 pass이면 P1.ui 산출 또는 승인 대기로 간다.
- 검증-수정 반복 STOP(8)은 P2 확인보다 먼저 걸린다. `loops.verify`는 새 head gate가 P3~P6을 무효화해도 지워지지 않는다.
- 정책 STOP(13)은 P5 먼저 갈래(14)보다 먼저 걸린다. 순서는 `sorted(REVIEW_PHASES)`, 즉 P3 → P4 → P5이고 이미 `phase_done`인 단계는 건너뛴다.
- round는 bool이 아닌 0 이상 정수가 아니면 helper에서 `0`으로 취급한다. CLI route 전 validator가 잘못된 타입을 막는다.
- 옛 리비전의 에스컬레이션은 `round > 3`, 즉 4 이상일 때다. P4는 `round`와 «같은 루프의 이 판이 적은 P4 사이클 수»(`P4.cycle_from` 뒤에서 `at` 또는 `logged_at`이 있는 것) 중 큰 값을 센다.
- P6 브레이크(`round > 3`)는 옛·정책 리비전 모두에 걸린다.
- P6가 이미 완료이면 round가 4 이상이어도 DONE 경로가 우선한다. P6 미완일 때만 round 에스컬레이션을 검사한다.
- 정책 리비전의 «검증을 마쳤다»는 지금 검증(`round_from` 뒤)의 라운드 수가 최소 라운드 이상이고 마지막 라운드의 HIGH가 정수 0이며 그 라운드의 `verifier_count`가 정족수 이상(검증자 신원이 있으면 `panel_problem()` 없음)일 때다. 최소 라운드는 `close_rule` 표지가 있으면 1, 없으면 2다.
- `I-T`는 `route_rev()`만 감싼다. 예를 들어 track ID 누락처럼 validator가 별도로 막지 않는 shape는 바깥 `route()`의 `t["id"]` 접근에서 예외를 낼 수 있으므로, 식별자까지 포함한 임의 손상 state 전체에 대한 총함수성은 코드에서 보장되지 않는다.

### ACTION·STOP·DONE의 의미

| kind | `skill` | 의미 |
|---|---|---|
| `ACTION` | 다음 스킬 이름, 또는 `null` | 자동으로 다음 작업을 진행할 수 있는 판정. `null`은 스킬 호출 없이 원장 기록(정책 리비전의 수렴 뒤 리뷰·pass 기록, 마무리 정리, 봉인 gate)만 남은 경우 |
| `STOP` | 항상 `null` | 승인·사람 결정·block·에스컬레이션·검증-수정 반복·정책 3·4라운드·직렬/lease·release 대기 문제 등으로 정지 |
| `DONE` | `null` | active track revision이 완료 술어를 만족했거나, branch release가 merged |

`route_rev()`의 DONE은 track status를 직접 바꾸지 않는다. 별도로 `mark-track-done` 또는 `set-track-status ... done`을 실행해야 한다.

## 6. `completion_predicate`

완료는 다음 조건을 **모두** 만족할 때만 참이다.

```mermaid
flowchart LR
    W["완료 관련 구조 정상"] --> A["logic/ui 승인 true"]
    A --> P1["P1 양 side pass"]
    P1 --> B["open block 없음"]
    B --> C["counts = 정수 0/0<br/>(전체 경로만)"]
    C --> P2["필요 phase 전부 완료<br/>(짧은 경로는 P2만)"]
    P2 --> T["정책: 마무리 정리·봉인 끝"]
    T --> AC["수용조건 대조 최신"]
    AC --> H["head-bound 증거 일치"]
    H --> DONE["completion_predicate = true"]
```

정확한 조건은 다음과 같다.

1. `_wellformed(rev)`가 참이어야 한다.
   - `rev`, `phases`, 각 phase node와 P1/P2 side node가 요구 타입이어야 한다.
   - `exec`, `counts`, `approved`가 있으면 dict여야 한다.
   - `exec.branch/head_commit`이 있으면 null 또는 문자열이어야 한다.
   - count가 있으면 null 또는 bool이 아닌 정수여야 한다. `_wellformed()` 자체는 음수까지 막지는 않지만 뒤의 0/0 조건이 막는다.
   - approved logic/ui가 있으면 bool이어야 한다.
   - blocks, awaiting, deferred, evidence, cycles, triage, analyses, triage_seals가 있으면 dict 항목만 담은 리스트여야 한다.
   - `lane`이 있으면 dict여야 한다.
2. `approved.logic is True`이고 `approved.ui is True`여야 한다.
3. P1.logic과 P1.ui status가 모두 pass여야 한다.
4. open block이 없어야 한다. block status가 생략되면 open으로 취급한다.
5. 전체 경로이면 `open_gaps`와 `needs_sim`이 각각 bool이 아닌 정수 `0`이어야 한다. null, `false`, `0.0`, 문자열 `"0"`은 실패한다. 짧은 경로는 counts를 보지 않는다.
6. `required_phases()`가 모두 `phase_done()`이어야 한다. 짧은 경로는 P2만, 전체 경로는 P2~P6이다.
   - P2: logic/ui 모두 pass이고 마지막 P2 gate의 result가 GREEN. 수용조건 대조 표지 리비전은 대조 기록(지문 있는 `ac_check`)·SOUND 대조 리뷰·RED 기록이 **있어야** 한다(head 일치는 여기서 보지 않음)
   - P3: skip이면 track.visual_exempt가 정확히 true. 정책 리비전은 pass+`policy_converged`+최신 P3 review 정족수 SOUND. 옛 리비전은 pass+수렴+최신 P3 review 정족수 SOUND. 옛 수렴은 clean_streak≥2이거나, `round≥1`이고 가장 최근 P3 사이클의 high가 정수 0
   - P4: 정책 리비전은 pass+`policy_converged`+최신 P4 review 정족수 SOUND. 옛 리비전은 pass+최신 P4 review 정족수 SOUND(수렴 조건 없음)
   - P5: 정책 리비전은 pass+`policy_converged`+최신 P5 review. 옛 리비전은 pass+수렴+최신 P5 review. 옛 수렴은 clean_streak≥2이거나, `round≥2`이고 가장 최근 P5 사이클의 high가 정수 0
   - P6: pass, 또는 skip+counts가 정수 0/0
7. 정책 리비전이면 `triage_missing()`과 `triage_unsealed()`가 비어 있어야 한다. 즉 검증을 마친 P3~P5(skip 제외)마다 마지막 라운드의 MED·LOW 수만큼(P5는 확정 GAP 제외) 온전한 정리 항목이 있고, fixed 항목은 모두 `--triage-fix` 봉인에 들어 있어야 한다.
8. `ac_trace_stale(rev)`가 비어 있어야 한다. 표지 리비전에서 가장 최근 `ac_check`의 head가 최신 P2 gate head와 같고, 그 지문이 승인 지문과 같으며, 가장 최근 대조 리뷰가 SOUND이고 같은 지문을 봤어야 한다. 가장 최근 `ac_check`에 `tests_digest`가 있으면 그 리뷰의 `tests_digest`도 같아야 한다(리뷰 뒤 태그 단 시험이나 도우미가 바뀌면 다시 받는다. 지문이 없는 옛 리뷰 뒤에 새 대조를 적어도 한 번 다시 받는다).
9. `_head_ok(rev)`가 참이어야 한다.
   - `exec.head_commit`이 비어 있지 않은 문자열
   - 마지막 P2 gate의 `head_commit`이 위 head와 동일
   - 짧은 경로는 여기까지만 본다
   - 전체 경로는 P3/P4/P5 중 status가 skip이 아닌 각 phase의 **마지막 review**가 정족수 SOUND이며 그 `head_commit`도 동일

P3가 skip이면 `_head_ok()`에서 P3 review를 요구하지 않는다. P4/P5는 validator가 skip을 금지하므로 전체 경로의 정상 state에서는 항상 review와 head 일치가 필요하다.

`completion_predicate`가 직접 요구하지 않는 것은 다음과 같다.

- awaiting과 deferred가 비어 있을 것
- cycles가 하나 이상 있을 것(정책 리비전 P3~P5는 수렴 판정이 라운드를 요구하므로 실질적으로 필요)
- release가 특정 상태일 것
- track status가 active일 것
- `skip_reason`이 있을 것
- `loops`가 상한 안일 것(route만 STOP)
- approval evidence와 rois_digest가 있을 것

마지막 항목의 approval evidence와 rois_digest는 `completion_predicate` 자체가 아니라 validator의 `I-A`가 강제한다. 따라서 함수를 단독 호출한 결과와 검증된 state에서의 실질 완료 조건은 구분해야 한다.

## 7. 상태 데이터 모델

### 관계

```mermaid
erDiagram
    STATE ||--o{ BRANCH : "branches map"
    STATE ||--o{ TRACK : "tracks"
    STATE ||--o{ CROSS_CUTTING : "cross_cutting"
    BRANCH ||--o{ TRACK : "exec.branch 우선 연결"
    TRACK ||--|{ REVISION : "revisions"
    TRACK }o--o| TRACK : "parent_track"
    REVISION ||--|| APPROVED : "approved"
    REVISION ||--|| COUNTS : "counts"
    REVISION ||--|| EXEC : "exec"
    REVISION ||--o| LANE : "lane"
    REVISION ||--o| LOOPS : "loops"
    REVISION ||--|{ PHASE : "P1..P6 정확 집합"
    REVISION ||--o{ EVIDENCE : "evidence"
    REVISION ||--o{ CYCLE : "cycles"
    REVISION ||--o{ ANALYSIS : "analyses"
    REVISION ||--o{ TRIAGE : "triage"
    REVISION ||--o{ TRIAGE_SEAL : "triage_seals"
    REVISION ||--o{ BLOCK : "blocks"
    REVISION ||--o{ AWAITING : "awaiting"
    REVISION ||--o{ DEFERRED : "deferred"
    REVISION ||--o{ HANDOFF : "handoffs"
```

### 루트와 branch

| 경로 | 코드가 기대하거나 생성하는 값 |
|---|---|
| `schema_version` | 빈 원장·selftest 전제 state에서는 `1`; validator는 존재·값을 검사하지 않음 |
| `branches` | branch 이름을 키로 하는 object를 사실상 기대. 루트 타입 검사는 없음. 각 값은 dict여야 함 |
| `branches.<name>.release.status` | 필수로 검증됨: `pending`, `parked`, `pr_open`, `merged` |
| `branches.<name>.release.pr` | 선택 정수로 CLI가 생성; validator 제약 없음 |
| `branches.<name>.sim.udid` | 선택 null 또는 문자열. active branch끼리 truthy 값 중복 금지 |
| `branches.<name>.sim.device` | 선택 문자열로 CLI가 생성; validator 제약 없음 |
| `branches.<name>.needs_human` | 선택 null 또는 문자열. truthy 문자열이면 route STOP |
| `tracks` | track object의 리스트 |
| `cross_cutting` | 선택 리스트. 항목은 dict여야 함 |

### track과 revision

| 경로 | 코드가 기대하거나 생성하는 값 |
|---|---|
| `track.id` | track 식별자. validator는 중복만 금지하며 존재와 타입은 검사하지 않음 |
| `track.feature`, `track.title` | `add-track`이 문자열 인자에서 생성하나 validator는 검사하지 않음 |
| `track.branch` | fallback branch. current revision의 truthy `exec.branch`가 우선 |
| `track.parent_track` | 선택 ID. truthy이면 실제 track ID여야 함 |
| `track.status` | `active`, `parked`, `done` |
| `track.visual_exempt` | 선택 bool. P3 skip 완료에는 정확히 true 필요 |
| `track.current_rev` | `revisions[].rev` 중 현재 revision을 고르는 값 |
| `track.revisions` | revision 리스트로 사용하지만 리스트 타입 자체와 과거 revision은 validator가 완전 검사하지 않음 |
| `revision.rev` | revision ID. current_rev와 equality 비교 |
| `revision.exec.branch` | truthy이면 track.branch보다 우선 |
| `revision.exec.head_commit` | 선택 문자열. 완료에는 비어 있지 않은 값 필요 |
| `revision.approved.logic/ui` | bool 승인값 |
| `revision.approved.rois_digest` | ui 승인 시 validator가 truthy 값을 요구 |
| `revision.approved.ac_spec/ac_digest` | 수용조건 대조 표지 리비전의 logic 승인 시 `approve --ac-spec`이 기록. 표지 리비전의 logic 승인에는 ac_digest 필수(`I-AC`) |
| `revision.approved.by/at` | `approve`가 기록. validator 제약 없음 |
| `revision.approved.unknowns[]` | `{desc, shakes_state, resolution}` 형태로 명령이 생성. shaking 질문은 logic 승인 상태에서 resolution=`answered`가 아니면 금지 |
| `revision.counts.open_gaps/needs_sim` | 각각 null 또는 bool이 아닌 0 이상 정수 |

### revision 표지와 사람 결정 기록

`add-track`이 새 revision에 붙이는 표지와, 사람 결정을 적는 명령이 만드는 필드다. 표지가 없는 revision(이 판 전에 만든 것)은 옛 규칙으로 읽힌다.

| 경로 | 값 / 의미 |
|---|---|
| `lane_required` | bool. true면 승인 전에 `set-lane` 필요(`I-L3`) |
| `lane` | `{path, by, at, recommended?, reason?, page?, from?}`. 없으면 «전체». short는 기록이 온전할 때만 인정(`lane_of`) |
| `metrics_rev` | 1 이상 정수(`CYCLE_METRICS_REV=1`). 있으면 사이클에 심각도·시각 필수 |
| `verify_rule` | 정확히 `"2026-11-02"`(`VERIFY_RULE`)일 때만 검증 정책 리비전 |
| `close_rule` | 정확히 `"2026-11-03"`(`CLOSE_RULE`). 검증 정책 리비전에서만 유효, 최소 라운드를 2에서 1로 |
| `close_rule_set` | `{by, at, reason, page?}`. `set-close-rule`이 기록 |
| `ac_trace` | 정확히 `"2026-11-20"`(`AC_TRACE`)일 때만 수용조건 대조 표지 |
| `review_min` | 2..3 정수. 리비전 리뷰 정족수 |
| `review_min_set` | `{by, at, reason, page?, from?}`. `set-review-min`이 기록 |
| `loops` | `{verify, acked, log[{at, from, to}], acks[{by, at, reason, verify}]}`. 새 head gate가 verify를 늘리고 `ack-loops`가 acked를 맞춘다 |

### phase

current revision의 `phases` 키는 정확히 `P1`~`P6`이어야 한다.

| phase | 구조와 완료 조건 |
|---|---|
| `P1` | `{logic:{status}, ui:{status}}`; side status는 unknown/wip/pass만 허용 |
| `P2` | `{logic:{status}, ui:{status}}`; side status는 unknown/wip/pass만 허용. 완료에는 마지막 P2 gate GREEN 필요, 표지 리비전은 대조 기록 셋도 필요 |
| `P3` | `{status, clean_streak?, round?, preflight_fail?, skip_reason?, round_from?}`; 6절 조건 |
| `P4` | `{status, clean_streak?, round?, cycle_from?, round_from?}`; skip 금지. `clean_streak`은 완료 판정에 쓰지 않음 |
| `P5` | `{status, clean_streak?, round?, skip_reason?, round_from?}`; skip 금지 |
| `P6` | `{status, clean_streak?, round?, skip_reason?}`; pass 또는 counts 0/0에서 skip이면 완료 |

상태 집합은 unknown/wip/pass/skip이다. P1/P2는 skip 금지이며, P4/P5도 skip 금지다. P3/P6만 정상 검증 상태에서 skip이 가능하다. 짧은 경로의 P3~P6 생략은 status에 적지 않고 `lane`에서 파생한다. `round_from`은 검증 정책 리비전에만 있을 수 있다(`I-VP`).

### 반복·증거·미결 데이터

| 경로 | 명령이 만드는 구조 / 검증 범위 |
|---|---|
| `revision.evidence[]` | `{kind, ...typed payload}`. kind와 일부 필수 필드·타입·enum을 검증. 명령이 붙이는 추가 필드: review의 `quorum_rev`와 검증자 신원(`panel_rev`·`author_id`·`verifier_ids`), 대조 리뷰의 `tests_digest`; 이어받은 P3 리뷰의 `carried_from`·`carry_paths`·`carried_at`; 봉인 gate의 `triage_fix`와 옮긴 리뷰의 `triage_from`; `red_proven`; `theme`·`redesign`; ac_check의 `spec`·`artifact_digest`·`prefix`·`ids`·`device_ids`·`at`·`ac_root`·`tests_digest`·`tests_files`·`tests_helpers` |
| `revision.cycles[]` | 새 형태 `{n, phase, found, resolved, remaining, high, medium, low, at, note, themes?, verifier_count?, panel_rev?, author_id?, verifier_ids?, gaps?}`, 옛 형태 `{n, phase, found, resolved, remaining, note, logged_at, themes?}`. `n`은 append 직전 길이+1. `at` 있는 사이클은 `I-CY`, 정책 리비전은 `I-VP`로 검증 |
| `revision.analyses[]` | `{phase, seq_from, cycles_at, by, at, cause, policy_conflict, block?}`. `ack-analysis`만 생성. `I-VP`로 검증 |
| `revision.triage[]` | `{id:"T<n>", phase, cycle, severity, desc, fix, impact, difficulty, time, status, rule, must_fix, at, ref?}`. `add-triage`만 생성. `I-TR`로 검증 |
| `revision.triage_seals[]` | `{from_head, to_head, paths, items, triage_n, at}`. `--triage-fix` gate만 생성. `I-TF`로 검증 |
| `revision.blocks[]` | `{id, user_literal, status, actor, resolution?, cycles_at?}`. status는 open/resolved/superseded |
| `revision.awaiting[]` | `{desc, party}`. 컨테이너/항목 dict 여부 외 내용 검증 없음 |
| `revision.deferred[]` | `{desc, reason, gate, status:"deferred"}`. 컨테이너/항목 dict 여부 외 내용 검증 없음 |
| `revision.handoffs[]` | `{from_ctx, to_ctx, at, reason}`. validator 검사 없음 |
| `cross_cutting[]` | `{id, title, status, evidence, carry_items, deferred, closed_at?}`. status와 세 중첩 배열의 dict-list shape만 검증 |

마무리 정리의 «고쳐야 함» 판정은 `triage_must_fix()` 하나가 한다. 기본 규칙 `overall_low`는 H=3·M=2·L=1로 impact·difficulty·time을 더해 4 이하이면 고친다. 다른 규칙 이름 `all_low`·`any_low`도 코드에 있으며, 항목은 적을 때의 `rule`로 다시 판정된다.

## 8. 다른 저장소에서 사용할 때의 주의점

### 프로젝트 루트와 경로 해석

경로는 스크립트 위치가 아니라 **실행한 디렉터리** 기준으로 정한다. 모듈 로드 시 `find_root()`가 다음 순서로 루트를 정한다.

1. `DLP_ROOT` 환경 변수(있으면 `~` 확장 후 절대경로)
2. cwd부터 위로 올라가며 처음 만나는 `.dlp/config.json`이 있는 디렉터리
3. cwd에서 `git rev-parse --show-toplevel`이 성공하면 그 레포 루트
4. cwd

그 뒤 `load_config(ROOT)`가 `.dlp/config.json`을 읽어 기본값과 합친다. 설정 파일이 없으면 전부 기본값이다. 설정에 `docs_dir`가 없으면, 예전 레이아웃의 문서 폴더(코드의 `LEGACY_DOCS`)가 루트 아래에 있을 때 그 폴더를, 없으면 `.dlp`를 `<docs>`로 쓴다. 설정 스키마는 [`project-config.md`](project-config.md)에 있고 여기서는 반복하지 않는다. 같은 폴더의 `ac_trace.py`도 `--root`가 없으면 같은 순서로 루트를 찾는다.

| 목적 | 코드상 기본값 | 우회 가능 여부 |
|---|---|---|
| state | `<docs>/develop-looping-process-state.json` | `DLP_STATE` 환경 변수 |
| 생성 status | `<docs>/develop-looping-process-status.md` | `DLP_STATUS` 환경 변수 |
| audit report | `<docs>/develop-looping-process-migration-report.md` | `audit --out` |
| audit 보존 원본 | `<docs>/dlp-notes/` 아래 보존 원본 파일(코드의 `ORIG_PRESERVED`) | 직접 옵션 없음. 파일이 없으면 audit 기본 source가 `git:HEAD:<docs>/develop-looping-process-status.md`로 바뀜 |

### 환경 변수

| 변수 | 기본값 | 쓰는 곳 |
|---|---|---|
| `DLP_ROOT` | 없음(위 해석 순서) | 프로젝트 루트. 설정 파일 위치와 `<docs>`, `capture-head`·`audit`의 git 실행 위치, `paths`의 상대경로 기준 |
| `DLP_STATE` | `<docs>/develop-looping-process-state.json` | state 파일 경로 |
| `DLP_STATUS` | `<docs>/develop-looping-process-status.md` | 생성 status 파일 경로 |
| `DLP_GIT_ROOT` | `ROOT` | P3 이어받기·마무리 정리 봉인의 `git diff`, `add-triage --ref` 실재 확인, `ack-analysis` 원인 `파일:라인` 실재 확인 |
| `DLP_AC_ROOT` | `ROOT` | `approve --ac-spec`과 `ac_check`가 스펙과 시험 폴더를 읽는 루트. 시험 폴더는 그 루트의 설정 `layout.test_root`(기본 `test`). 빈 문자열이면 거부 |
| `DEV_BATCH_ROUND` | 없음 | 값이 있는데 `DLP_AC_ROOT`가 설정되지 않았으면 `approve --logic --ac-spec`과 `ac_check`를 거부(일괄 진행 회차에서 회차 트리의 옛 스펙을 읽지 않게) |

이어받기·봉인의 `git diff`와 `--ref` 커밋 확인은 부르는 쪽 환경의 `GIT_DIR`·`GIT_WORK_TREE`·`GIT_INDEX_FILE`을 지우고 실행한다. 보고서 경로와 보존 원본 경로는 환경 변수로 바꿀 수 없다.

### Git 저장소 전제

- `capture-head`는 `cwd=ROOT`에서 `git status --porcelain`과 `git rev-parse HEAD`를 실행한다. dirty 검사는 저장소 전체의 tracked/untracked 변경을 본다. 대상 앱과 무관한 변경도 capture를 막는다.
- 루트가 git 레포가 아니면 `git` 상위 탐색 결과에 따라 다른 저장소의 HEAD를 볼 수 있다. 루트 해석이 cwd 기준이므로 프로젝트 안에서 실행해야 한다.
- `audit`의 `git:<ref>:<path>` 입력도 `cwd=ROOT`에서 `git show`를 실행한다. `git show` 실패의 return code를 검사하지 않고 stdout만 사용한다. 실패하면 빈 텍스트가 audit에 들어가 «표 헤더 못 찾음» 리포트가 생성될 수 있다.
- P3 이어받기·봉인의 `changed_paths()`는 두 head가 16진수 7~40자일 때만 `git diff -z --name-only --no-renames`를 실행하고, 실패하면 `None`(«모름»)으로 돌려 이어받기·봉인을 하지 않는다.
- `ac_check`의 `ac_root_problem()`: 대조 루트가 git 작업 트리면 `--head-commit`이 그 트리에 있고 HEAD이거나 HEAD의 조상이어야 하며, 그 커밋과 HEAD 사이에 스펙·시험 폴더 변경이 없고, 작업 트리의 스펙·시험 폴더에 커밋 안 한 변경이 없어야 한다. git을 부르지 못하거나 위에 `.git`이 있는데 읽지 못하면 거부한다. 위 어디에도 `.git`이 없는 폴더만 git 검사 없이 통과한다.

### 원장 초기화

state 파일을 만드는 `init` 서브커맨드는 없다. 대신 state 파일이 없으면 빈 원장으로 읽고(1절), 첫 뮤테이션이 파일과 부모 디렉터리를 만든다. 빈 원장에서 바로 성공하는 뮤테이션은 track을 요구하지 않는 것들이다: `add-track`, `add-cross-cutting`, `set-release`, `set-sim`, `set-needs-human`, `clear-needs-human`. state 경로를 잘못 지정해도 같은 빈 원장 안내가 나오므로 stderr의 경로를 확인해야 한다.

### 실행 위치와 문서 문자열

- `render` 결과 머리말에는 `dlp render`와 스킬 이름이 고정 문구로 들어간다. `render --check` 실패 문구에는 실행 중인 `dlp.py`의 절대경로가 들어간다.
- `route`·`needs-human`의 안내 문구는 명령을 `dlp <cmd>`로 줄여 쓴다.
- `dlp.py` 상단 주석이 가리키는 설계 정본은 이 스킬의 `references/dlp-state-machine-design.md`이고, 설정 스키마는 `references/project-config.md`다.

### 기타 전제

- JSON 파일 인코딩은 UTF-8이다.
- 표준 라이브러리만 import한다. `ac_trace.py`는 `importlib`로 경로를 지정해 부르며 바이트코드를 남기지 않는다.
- 파일 잠금이나 동시 쓰기 방지는 없다.
- state 저장은 임시 파일+rename 방식이 아니라 대상 파일을 바로 `"w"`로 연다.
- revision 추가·전환 명령은 없다. `add-track`이 첫 revision 하나만 생성한다.
- head를 바꾸는 `set-head`/`capture-head`와 새 gate의 downstream 무효화는 결합되어 있지 않다. 무효화는 오직 `add-evidence`로 **가장 최근 GREEN과 다른 head의 P2 GREEN gate**를 추가할 때 일어난다.
- 검증 정책·1라운드 종료·수용조건 대조·사이클 심각도 규칙은 상수를 바꾸지 않고 revision 표지로 가른다. 표지 없는 revision은 이 판에서도 옛 규칙으로 읽힌다.

## 9. `SKILL.md` 설명과 구현의 불일치

아래는 같은 스킬의 `SKILL.md` 문구를 `dlp.py`와 대조해 확인한 차이다.

| 주제 | `SKILL.md` 설명 | `dlp.py` 실제 구현 |
|---|---|---|
| 서브커맨드 목록 | «상태 머신» 절의 서브커맨드 목록에 주요 명령을 열거 | `capture-head`, `needs-human`, `add-unknown`, `resolve-unknown`, `ack-loops`도 실제 파서에 있으나 해당 목록에서 빠져 있음(`capture-head`·`ack-loops`는 다른 문단에서 언급). 파서 등록 명령은 39개 |
| 검증 정족수 | 정책 문구는 «격리 검증자 다수결», 새 리비전 2명·옛 리비전 3명 | 정족수 수치는 일치. 다만 `_review_ok()`는 다수결을 계산하지 않고 `verdict` 한 필드와 `verifier_count`만 본다. 표지 없는 옛 리비전의 `quorum_rev` 없는 옛 기록은 `codex is True` 하나로도 통과 |
| P3 skip reason | 코드 주석과 SKILL의 설계 맥락은 structural/norev 면제를 시사 | validator는 P3 skip에서 `visual_exempt is True`만 강제. skip_reason은 없어도 되고, 있으면 공통 집합의 `derived`도 허용 |
| 새 P2 gate의 하위 무효화 | «게이트 초록» 항목: «새 P2 gate가 찍히면 하위 phase(P3~P6) pass를 자동 무효화» | **P2 GREEN이며 가장 최근 GREEN gate와 head가 다를 때만** 동작. P3~P5는 pass만 unknown으로 바꾸고 P3 skip은 유지. P6는 pass와 skip을 unknown으로 변경. `--carry-p3`(조건 충족 시 P3 유지)와 `--triage-fix`(무효화 없음)는 예외. 같은 SKILL의 «완료 직전» 단계 설명은 이 예외를 적고 있음 |
| 사이클 렌더링 | «사이클·증거·핸드오프» 절: `render`가 «사이클 롤업·라운드별 상세를 뷰로 뽑는다» | `render()`는 사이클 목록을 출력하지 않는다. 검증 정책 리비전의 P3~P5 칸에 지금 검증의 라운드 수(`·nR`)만 붙인다. `needs_human_report()`도 cycles를 출력하지 않는다. 사이클 집계는 `metrics`가 한다 |
| evidence 지원 | `add-evidence`가 승인 증거를 포함한 kind별 증거를 append한다고 설명 | parser가 `approval`·`lane` kind를 받지만 필수 `actor`(lane은 `path`·`at`도) 옵션을 파싱하지 않아 `add-evidence approval`·`add-evidence lane`은 항상 거부. `approve`·`set-lane`만 정상 생성 |
| 완료 조건 요약 | «상태 머신» 절의 완료 요약: 승인 ∧ P2 GREEN@head ∧ P3 ∧ P4 ∧ P5 ∧ counts 0/0 ∧ P6 ∧ 미해소 BLOCK 없음 | 요약에는 P1 양 side pass, 수용조건 대조 최신성(`ac_trace_stale`), P3~P5 최신 리뷰의 head 일치가 열거되지 않는다(뒤 문단들이 따로 설명). 짧은 경로는 counts를 보지 않는다 |

이 표에 적지 않은 설계 의도나 원래 프로젝트의 상태 파일 스키마는 `dlp.py`에서 확인되지 않으므로 이 문서에서 추정하지 않았다.
