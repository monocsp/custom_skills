# 반복 작업 스크립트

대상 프로젝트 루트에서 실행한다. 아래 명령은 개발 루프를 프로젝트에 링크했을 때의 경로를 쓴다.

~~~bash
SCRIPTS=.claude/skills/develop-looping-process/scripts
~~~

## 경로를 지정해 커밋하기

~~~bash
python3 "$SCRIPTS/commit_push.py" --paths lib/feature/example test/feature/example -F /tmp/commit-message --dry-run
python3 "$SCRIPTS/commit_push.py" --paths lib/feature/example test/feature/example -F /tmp/commit-message
~~~

`--dry-run` 은 담길 파일을 보여 준다. 실제 실행은 지정 경로만 스테이징하고, 스테이징된 Dart 파일에 프로젝트 SDK 또는 PATH 의 Dart 로 포맷을 적용한 뒤 커밋한다. 원격의 같은 기능 브랜치로 푸시하고 SHA 를 대조한다. 커밋까지만 맡은 단계 담당은 `--no-push` 를 쓴다. 다른 작업의 스테이징이 있거나 비밀 설정·빌드·비공개 디자인 폴더의 캡처가 포함되면 멈춘다. 결과는 `::commit-push::` 줄을 읽는다.

## 원격 전체 게이트 실행과 기록

~~~bash
python3 "$SCRIPTS/gate_cycle.py" run --base dev --dlp feature/example v1 --phase P2 --ac-spec ai_specs/example.md --brief --dry-run
python3 "$SCRIPTS/gate_cycle.py" run --base dev --dlp feature/example v1 --phase P2 --ac-spec ai_specs/example.md --brief
~~~

base 는 `--base`, 프로젝트 설정 `pr.base`, `origin/HEAD` 순서로 찾는다. `ci.remote` 또는 `--gate-command` 에서 원격 전체 게이트 명령을 읽는다. 이 경로를 쓰려면 원격 도구가 실행이 끝날 때까지 기다리고, 잡 ID·서버 상태·검사한 전체 SHA(`source.sha`)가 든 마지막 결과 JSON 과 git 디렉터리의 `rcm-last-job`(잡 ID·브랜치·SHA)을 남겨야 한다. 로컬 게이트와 다른 원격 결과 형식은 호출한 스킬의 기존 절차를 따른다.

충돌이 나면 병합을 되돌리고 멈춘다. base 에서 갈라진 뒤 `lib/` 가 바뀌었고 `tools.app_map` 이 있으면 구조 지도를 갱신하고 스냅샷만 커밋한다. 스냅샷 위치 기본값은 `docs/architecture/graph` 이며 `--app-map-dir` 로 바꿀 수 있다. 이미 base 를 합쳤으면 `--no-merge`, 구조 지도를 처리했으면 `--no-app-map` 을 준다.

게이트는 백그라운드에서 결과까지 기다린다. `--brief` 는 원본 로그를 파일에 남기고 화면의 출력을 줄인다. `::gate-cycle::` 줄의 `status`, `failed_checks`, `records` 를 읽는다. `--dlp` 는 진행판에 게이트 증거를 남기고, `--ac-spec` 이 있으면 초록일 때 수용조건 기계 대조도 기록한다. QA 루프를 설치한 프로젝트는 `--qa <케이스 ID> --log build/gate-<케이스 ID>-r<N>.log` 로 QA 원장에 기록할 수 있다. 다른 원장 파일을 쓰면 `--qa-ledger` 를 준다. 종료 4는 게이트는 초록이고 증거 기록은 거부된 경우다.

## 검증표 집계와 원장 기록

검증자가 독립적으로 작성한 표를 파일 하나씩 받는다. 표는 JSON 배열이나 `verifier` 와 `items` 를 담은 객체다. 같은 항목은 같은 `id` 또는 `scenario_id` 를 쓴다. 전체 표에는 `verdict` 와 `severity` 를, 지적 목록만 받으면 항목 ID 와 `severity` 를 쓴다.

~~~json
{"verifier":"A","items":[{"id":"EDGE-01","verdict":"GAP","severity":"HIGH","evidence":"lib/example.dart:42"}]}
~~~

~~~bash
python3 "$SCRIPTS/ledger_apply.py" tally A.json B.json --dlp feature/example v1 --phase P5 --out /tmp/ledger-plan.json
python3 "$SCRIPTS/ledger_apply.py" run /tmp/ledger-plan.json --dry-run
python3 "$SCRIPTS/ledger_apply.py" run /tmp/ledger-plan.json
~~~

한 표뿐인 결함은 근거를 확인하고, 별칭은 `--same EDGE-01=OTHER-01` 로 맞춘다. P5 의 `open_gaps` 에는 HIGH GAP 만 센다. 기기 레인 결과는 계획에 반영한다. P5 의 `set-counts` 및 QA 의 `set-verify` 앞에는 필요한 리뷰 또는 검증자 증거를 둔다. QA 는 `tally --qa <ID> --round <N> --mode device|code_capture` 로 시작한다. 검증자 증거와 기존 지적의 `--seen` 은 케이스 규칙에 맞게 추가한다. 옛 DLP 리비전이면 `tally --legacy` 를 붙인다. 검증자 신원을 진행판에 남기려면 각 JSON 의 최상위 `verifier` 에 실제 ID(`codex:`·`claude:`·`human:` 접두)를 적고 `tally … --author-id <작업자 ID>` 를 붙인다(P3·P4·P5 라운드). 그러면 생성한 `add-cycle` 에 `--author-id` 와 검증자마다 `--verifier-id` 가 들어간다. Codex 검증 결과(`verifier` 가 `codex:` 로 시작하거나 `model` 이 `gpt-` 로 시작)는 `--author-id` 없이는 DLP 계획을 만들지 않는다.

`run` 은 계획 순서대로 원장 사본을 먼저 검사한다. 모두 통과하면 실제 원장에서도 순서대로 실행한다. 실제 적용 중 거부되면 `applied` 까지 기록된 상태이므로 마지막 성공 항목 다음부터 확인한다. 출력은 `::ledger-apply::` 로 시작한다.

## 시뮬레이터의 정해진 조작 실행

Marionette 가 활성화된 Flutter QA 빌드를 실행하고 그 기기의 VM 서비스 주소와 UDID 를 받는다. Dart 의 `marionette_mcp` 실행 파일 또는 `MARIONETTE_MCP_COMMAND` 로 지정한 명령이 필요하다.

~~~json
[{"tap":"qa_open"},{"wait_for":"qa_detail"},{"expect":["qa_title","qa_close"]},{"shot":"01-detail"}]
~~~

~~~bash
python3 "$SCRIPTS/sim_steps.py" --platform ios --vm-uri '<VM 서비스 주소>' --udid '<기기 ID>' --steps /tmp/steps.json --out build/qa-example
~~~

Android 는 `--platform android` 와 adb serial 을 쓴다. `::sim-steps::` 줄과 출력 폴더의 `result.json` 에서 성공 여부, 첫 실패와 캡처 위치를 확인한다. 결과 JSON 에 입력 단계가 그대로 남으므로 테스트용 데이터로 조작한다. 화면을 보며 다음 입력을 골라야 하는 행은 호출한 스킬의 기기 직접 조작 절차를 따른다.

Claude Code 의 조작 안내를 쓰려면 [훅 예제](marionette-hook.json)의 항목을 프로젝트 `.claude/settings.json` 의 기존 `hooks.PostToolUse` 목록에 추가한다. 같은 세션의 여섯 번째 Marionette 조작에서 한 번 안내한다.
