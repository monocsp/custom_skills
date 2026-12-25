# 계약 묶음 형식 (contract.json)

이슈 본문은 사람이 먼저 읽는 요약이고, 규범이 되는 요구는 이 파일 하나에 둔다. 목 서버, 검사, 자기검증, 이슈 본문 검사가 모두 이 파일을 읽는다.
본문의 표와 이 파일이 다르면 이 파일이 맞다. 그래서 본문 표는 이 파일에서 옮겨 적고, `be_issue.py lint` 가 수용 조건 번호를 서로 대조한다.

## 어디에 두나

| 파일 | 자리 | 깃 |
|---|---|---|
| `contract.json`, `issue.md`, `appendix.md` | `<issues>/<id>/`(`init` 에 준 회차 id. `<issues>` 의 기본은 `docs/be-handoff/issues`) | 커밋한다. 이슈에는 커밋 sha 로 고정한 주소를 건다 |
| `round.json`, 근거 수집 결과, 검토 결과 | `<private>/handoff/be-issue-<id>/`(`<private>` 의 기본은 `docs/designs`) | 깃 무시 대상이다. 서버 쪽에 이 경로를 건네지 않는다 |

`<private>` 는 깃 무시 대상이라 서버 개발자와 서버 쪽 에이전트가 읽을 수 없다. 로컬 절대경로와 움직이는 브랜치 주소도 같은 이유로 본문에 쓰지 않는다.
두 폴더를 바꾸려면 환경변수 `BE_ISSUE_DIR`(`<issues>`)와 `BE_ISSUE_PRIVATE_DIR`(`<private>`)에 저장소 루트 기준 상대 경로를 준다. 개발 루프의 `.dlp/config.json` 에서 `private_dir` 을 바꾼 프로젝트는 `BE_ISSUE_PRIVATE_DIR` 에 같은 값을 준다. `scan` 은 본문에 `<private>/` 경로가 있으면 막는다(`S-DESIGNS`).

## 최상위 칸

```json
{
  "schema": 1,
  "round": "coupon-000001",
  "feature": "coupon",
  "title": "쿠폰 조회와 발급 API",
  "status": "proposed",
  "version": 1,
  "base_path": "/api",
  "auth": {"type": "bearer", "token_env": "BE_ISSUE_TOKEN"},
  "envelope": "data.payload",
  "criteria": [],
  "schemas": {},
  "steps": [],
  "checklist": {},
  "open_questions": []
}
```

- `status` 는 `proposed`(앱의 제안) 아니면 `agreed`(서버와 합의)다. `proposed` 인 계약으로 돌린 검사 결과는 완료 증거가 아니다. `probe` 는 결과 머리에 상태를 찍는다.
- `version` 은 계약이 바뀔 때마다 1씩 올린다. 합의 뒤에 바뀌면 바뀐 수용 조건과 검사를 함께 고친다.
- `envelope` 는 응답에서 본문이 놓이는 자리다. 위 예시의 서버는 `{statusCode, data: {payload}, message, error}` 로 감싼다. `steps` 의 경로 표기는 감싼 응답 전체를 기준으로 적는다(`data.payload.is_open`).
- `init` 이 만드는 뼈대의 `base_path`(`/api`)와 `envelope`(`data.payload`)는 이 스킬을 처음 쓴 서버의 값이다. 서버가 다르면 뼈대를 만든 뒤 계약 파일에서 고친다.

## criteria — 수용 조건

```json
{"id": "AC-01", "text": "Given 로그인한 계정 When GET promo/status Then 200 과 is_open 을 준다",
 "verify": "probe", "how": ""}
```

- `id` 는 `AC-` 뒤 두 자리 이상 숫자이고 한번 붙인 번호는 바꾸지 않는다. 조건을 빼면 번호를 비워 둔다.
- 조건 하나에 동작 하나만 쓴다. 실패 경로는 따로 번호를 붙인다.
- `verify` 는 넷 가운데 하나다.

| 값 | 뜻 | `how` |
|---|---|---|
| `probe` | 이 파일의 `steps` 가 개발 서버에 요청을 보내 확인한다 | 비워도 된다 |
| `server-test` | 서버 저장소의 시험으로 확인한다(요청만으로 만들 수 없는 상태, 시각 경계, 동시 요청) | 필수: 어떤 시험이 무엇을 보여야 하는지 |
| `app` | 앱을 실제로 붙여 확인한다(기기 동작, 화면) | 필수: 어느 화면에서 무엇을 보는지 |
| `manual` | 사람이 확인한다(운영 설정, 배포 순서) | 필수: 누가 무엇을 확인하는지 |

`probe` 인 조건은 `steps` 가운데 하나 이상이 그 번호를 가리켜야 한다. 가리키는 단계가 없으면 «확인 방법이 있다» 고 적어 놓고 실제로는 아무것도 보지 않는 조건이 된다.

## schemas — 응답과 요청의 모양

JSON Schema 의 부분집합을 쓴다. OpenAPI 3.1 의 schema 객체와 같은 문법이라 서버의 Swagger DTO 와 나란히 놓고 볼 수 있다. 지원하는 낱말은 아래가 전부다.

`type`(object, array, string, integer, number, boolean, null. 배열로 여러 개), `properties`, `required`, `items`, `enum`, `const`, `nullable`, `format`(date-time, date), `minItems`, `minimum`, `maximum`, `additionalProperties`, `$ref`(`#/schemas/<이름>` 만), 그리고 아래의 `x-source` 와 `x-owner`.

- `body_schema` 는 감싼 응답 전체에 건다. `data.payload` 안의 모양만 적으면 `statusCode` 와 `data` 칸을 보지 않는다.
- `type` 없이 `properties` 나 `items` 를 적으면 객체나 배열로 본다.
- 단계, `request`, `expect`, `mock` 에 모르는 칸이 있으면 오류다. `equal` 같은 오타로 검사가 사라지지 않게 하기 위해서다.

- 칸마다 널을 허용하는지 적는다. `nullable` 을 적지 않으면 널은 실패다.
- 키가 아예 빠져도 되는 칸은 `required` 에서 뺀다. «널» 과 «키 없음» 은 다른 규칙이다.
- `additionalProperties` 는 기본이 허용이다. 앱은 선언한 칸만 읽으므로 서버가 칸을 더 보내도 실패가 아니다.
- 칸마다 `x-source` 로 근거를 단다: `plan`(기획서), `design`(Figma 시안), `app`(앱 구현이 이미 쓰는 값), `guess`(앱의 추정). `guess` 인 칸은 서버가 다른 이름과 모양으로 바꿔도 되는 칸이다.
- 칸마다 `x-owner` 로 그 값을 누가 정하는지 단다: `server`, `app`, `device`.

## steps — 요청 순서

```json
{"id": "S01", "title": "상태 조회", "criteria": ["AC-01"],
 "request": {"method": "GET", "path": "promo/status", "auth": true, "query": {}, "body": null},
 "expect": {"status": 200, "body_schema": {"$ref": "#/schemas/Status"},
            "equals": {"data.payload.is_open": true}, "error": null},
 "capture": {"ticket": "data.payload.ticket"},
 "mock": {"status": 200, "body": {"statusCode": 200, "data": {"payload": {"is_open": true, "ticket": "t-1"}}}}}
```

- 단계는 위에서 아래로 한 번씩 돈다. `capture` 로 잡은 값은 뒤 단계의 `path`, `query`, `body` 에서 `{{ticket}}` 으로 쓴다.
- `request.headers` 에 요청 헤더를 적는다(예: `{"app-version": "1.2.0"}`). 앱 버전으로 갈리는 응답은 같은 경로를 헤더만 바꾼 두 단계로 본다.
- `expect.status` 는 정확한 숫자다. 여러 값을 허용하려면 배열로 적는다. `expect.error` 는 오류 응답의 `error` 칸에 와야 하는 코드 문자열이다.
- `equals` 는 경로와 기대 값의 짝이다. 저장이 실제로 반영됐는지는 저장 단계 뒤에 조회 단계를 두고 `equals` 로 본다. 응답 모양만 맞고 저장하지 않는 구현을 잡으려면 이 뒤따르는 조회가 필요하다.
- 같은 저장을 두 번 보내도 결과가 같아야 하는 조건(멱등)은 «저장, 같은 저장 한 번 더, 조회» 세 단계로 쓰고 조회의 `equals` 로 본다. 다시 보낸 저장 뒤에 조회를 따로 두면 저장 전후의 값이 원래 같아서 `selfcheck` 가 그 단계를 «저장을 무시해도 통과한다» 고 보고한다.
- `selfcheck` 는 끝 줄의 `blind_readbacks` 에 «반영을 확인하지 못하는 조회» 를 적는다. 저장 앞뒤의 조회 응답이 같아서, 저장을 무시하는 서버도 통과하는 단계다. 값이 바뀌지 않아야 하는 조회면 그대로 두고, 저장이 반영됐는지 보려던 조회면 시작 값을 저장할 값과 다르게 잡는다. 경고이고 종료코드를 바꾸지 않는다.
- `mock` 은 목 서버가 그 단계에서 돌려줄 응답이다. 이슈 본문의 예시 JSON 은 이 값에서 옮긴다. `mock.body` 는 `body_schema` 를 통과해야 한다(`selfcheck` 가 본다).
- 앞 단계가 실패해 값을 잡지 못한 단계는 «건너뜀» 으로 적고 통과로 세지 않는다.
- 상태 코드만 보는 단계는 `selfcheck` 가 «아무것도 보지 않는 단계» 로 막는다. 오류 응답 단계에는 `expect.error` 로 코드 문자열을 적고, 성공 응답인데 본문이 `true` 하나뿐이면 `equals` 로 `data.payload` 를 본다. 볼 값이 없으면 그 저장 단계의 `criteria` 를 비우고, 뒤따르는 조회 단계가 그 조건 번호를 가리키게 한다. 조건 번호를 저장 단계에 남겨 두면 조회를 더해도 «아무것도 보지 않는 단계» 로 남는다.
- `needs` 에 그 단계가 요구하는 시작 상태를 한 줄로 적는다(예: «오늘 주문하지 않은 계정»). 검사 실행 전에 사람이 준비해야 하는 상태다.

## checklist — 어긋나기 쉬운 열일곱 가지

`references/contract-checklist.md` 의 열일곱 유형마다 한 줄씩 있어야 한다.

```json
"checklist": {"path-method": {"state": "decided", "note": "경로 셋, 2절"},
              "list-order-page": {"state": "na", "note": "목록이 없다"}}
```

`state` 는 `decided`(정했다), `assumed`(앱이 가정했다), `question`(서버에 묻는다), `na`(해당 없다) 가운데 하나이고 `note` 는 비우지 않는다. `question` 은 `open_questions` 의 번호를 `note` 에 적는다.
이슈 본문에 무엇을 옮기는지는 `contract-checklist.md` 머리말이 정한다(`assumed` 와 `question` 만).

## open_questions — 정해야 할 것

```json
{"id": "Q1", "question": "주문 횟수 제한을 서버가 지키나요?", "owner": "server",
 "recommend": "서버가 지킨다", "why": "앱만 막으면 기기를 바꿔 다시 주문할 수 있다",
 "changes": "앱이 409 를 받아 안내를 보이는 갈래가 생긴다", "blocks": ["AC-04"], "answer": null}
```

- `owner` 는 `server`, `app`, `both` 가운데 하나다. 서버가 정할 질문의 추천은 기본값이 아니다. 답이 올 때까지 미합의로 둔다.
- `blocks` 는 답이 없으면 확정할 수 없는 수용 조건이다. `blocks` 가 있는 질문이 남아 있으면 이슈는 «협의용» 이고 «바로 구현 가능» 이 아니다.
- 답을 받으면 `answer` 에 원문과 날짜를 적고 계약을 고친 뒤 `version` 을 올린다.

## round.json — 회차 기록

`init` 이 만들고 본 세션만 고친다. `stage` 는 지금 끝난 단계다: `intake`, `evidence`, `contract`, `decision`, `draft`, `review`, `published`, `agreed`, `verified`. 검토 두 라운드 뒤에도 HIGH 가 남아 닫으면 `not-ready` 다. `issue_dir` 은 `init` 이 고른 계약 폴더(저장소 루트 기준)이고 `publish` 가 이 값으로 계약과 본문을 찾는다.
`be_commit` 은 서버 저장소에서 읽은 커밋이고 `be_ref` 는 그 커밋을 구한 ref 다(`init --be-ref`, 기본 `origin/dev`. 서버의 통합 브랜치가 다르면 그 ref 를 준다. ref 가 없으면 `HEAD`). 서버 폴더가 git 저장소가 아니면(사본) `null` 로 남고, 그때는 본문의 «참고» 에 «커밋 정보가 없는 사본을 읽었다» 고 적는다.

## 도구

```bash
B=.claude/skills/be-api-issue/scripts/be_issue.py    # 스킬을 다른 곳에 설치했으면 그 경로
python3 $B init <id> --feature <f> --be-repo <서버 저장소 경로> [--size small|full] [--be-ref origin/<통합 브랜치>]
python3 $B selfcheck <contract.json>            # 목 서버로 전부 통과, 계약을 어긴 변형마다 빨강
python3 $B lint <issue.md> --contract <contract.json> [--size small|full]
python3 $B scan <issue.md> [<appendix.md> <contract.json> …]    # 멘션, 메일, 토큰, 로컬 경로. 사람 이름은 못 잡는다
python3 $B mock <contract.json> --port 8791     # 앱을 붙여 볼 목 서버
python3 $B probe <contract.json> --base <주소> [--out result.json]   # 주소에 base_path 는 넣지 않는다
python3 $B evidence <contract.json> <result.json>   # 수용 조건 번호별 증거 댓글 초안
python3 $B publish <round.json> [--apply] [--repo <소유자/저장소>] [--assignee <로그인>] [--label <라벨>]   # 기본은 미리 보기
```

각 명령의 끝 줄은 `::be-issue::` 로 시작하는 JSON 한 줄이다. 판정은 그 줄만 읽는다.

- `publish` 는 서버 저장소의 원격에서 `<소유자/저장소>` 를 구한다. 서버 폴더가 git 저장소가 아닌 사본이면 `--repo` 를 꼭 준다.
- `probe` 로 확인하는 조건이 하나도 없으면 `probe` 는 실패로 끝난다(`E-PROBE-NONE`). 확인한 것이 없는데 초록으로 읽히지 않게 하려는 것이다.
- `selfcheck` 는 `x-source` 가 없는 칸을 끝 줄의 `unsourced` 에 경고로 낸다.

## 이 도구가 보지 못하는 것

- 목 서버와 검사가 같은 계약을 읽으므로 둘이 함께 통과했다는 것은 계약이 안에서 어긋나지 않는다는 뜻이다. 계약이 앱의 요구를 맞게 담았는지는 보지 못한다. 그 확인은 앱의 실제 해석 코드에 `mock.body` 를 넣어 보는 시험으로 한다(`SKILL.md` 4단계).
- 요청만으로 만들 수 없는 상태(시각 경계, 다른 계정, 동시 요청, 실제 기기)는 `probe` 가 아니라 `server-test`, `app`, `manual` 로 적는다. 본문의 «확인하지 못하는 범위» 에 그대로 옮긴다.
- `selfcheck` 의 변형은 응답 한 곳을 바꾼 것이다. 여러 단계에 걸친 상태 결함은 `equals` 로 이어 본 만큼만 잡힌다.