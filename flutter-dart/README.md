# flutter-dart — Flutter 프로젝트에 붙여 쓰는 스킬 묶음

Flutter 앱을 만들 때 쓰는 개발 루프, QA 결함 루프, 서버 API 요청 스킬을 모은 폴더다. 한 사내 Flutter 앱(이하 원본 앱)에서 쓰던 판을 가져와
개인 정보와 제품 식별자를 지웠다. BLoC/Cubit 레이어드 아키텍처와 iOS 시뮬레이터를 전제로 하므로 Riverpod·GetX 프로젝트에는 맞지 않는다.

폴더 안은 프로젝트의 `.claude/` 와 같은 꼴(`skills/<이름>/`, `agents/<이름>.md`)로 두었다. 그래서 스킬끼리 부르는 상대경로
(`../_shared/`, `../../agents/`)가 이 저장소에서도, 링크한 프로젝트에서도 맞는다. 전역 설치기(`scripts/install.sh` 인자 없이)는
이 폴더를 훑지 않는다. "구현해줘", "이거 왜 이래" 같은 넓은 트리거가 Flutter 와 무관한 작업에서 발동하면 안 되기 때문이다.

## 설치

```bash
bash scripts/install.sh --project ~/work/my-app --dry-run           # 무엇을 링크할지 먼저 본다
bash scripts/install.sh --project ~/work/my-app                     # 개발 루프 (bundles/dev-loop.txt)
bash scripts/install.sh --project ~/work/my-app --bundle qa-loop    # QA 결함 루프 (bundles/qa-loop.txt, 개발 루프 위에 얹는다)
bash scripts/install.sh --project ~/work/my-app --bundle be-api     # 서버 API 요청 (bundles/be-api.txt, 단독 설치 가능)
bash scripts/install.sh --project ~/work/my-app --codex             # Codex CLI 용 래퍼도 함께 만든다 (--bundle 과 함께 쓸 수 있다)
cd ~/work/my-app && python3 .claude/skills/develop-looping-process/scripts/dlp.py paths
```

프로젝트에는 `.claude/skills/<이름>`, `.claude/agents/<이름>.md` 로 평평하게 링크된다. 경로, 게이트 명령, 기준 기기는 프로젝트 루트의
`.dlp/config.json` 에서 읽는다([스키마](skills/develop-looping-process/references/project-config.md)). 설정이 없으면 기본값으로 돈다.
`--codex` 가 만드는 파일과 모델 배정 방법은 [`INSTALL.md`](../docs/INSTALL.md) 에 있다.

QA 결함 루프는 아직 원본 앱 레포의 구조(원격 CI 큐, 원장 위치, 문서 경로)를 전제한다. 다른 프로젝트에서 그대로 돌지 않는다.
일반화할 작업 목록은 [`docs/QA-GENERALIZE.md`](docs/QA-GENERALIZE.md) 에 있다.

## 개발 구조 도식

전체 개발 루프는 P1에서 수용조건을 먼저 정하고, P2와 P6에서 테스트를 먼저 실패시킨 뒤 구현하거나 수정한다.
시각 대조·실행 QA·엣지 감사는 서로 다른 증거를 본다. 진행판은 게이트와 검증 결과를 커밋 SHA에 묶어 다음 단계를 정한다.

~~~mermaid
flowchart LR
  P1["P1 계획 · 수용조건 승인"] --> P2["P2 구현 · TDD"]
  P2 --> G["전체 게이트<br/>형식 · 분석 · 테스트"]
  G --> P3["P3 시각 대조"]
  P3 --> P4["P4 실행 QA"]
  P4 --> P5["P5 엣지 감사"]
  P5 -->|HIGH GAP 또는 NEEDS_SIM| P6["P6 갭 수정 · TDD"]
  P6 -->|새 커밋 검증| G
  P5 -->|마무리 정리 후| P7["P7 PR · 머지"]
~~~

P5의 HIGH GAP은 P6에서 고친다. 남은 NEEDS_SIM은 기기 또는 테스트로 판정을 확정한다. MED·LOW GAP은 마지막 라운드의 다른 MED·LOW와 함께 마무리 정리에서 본다.
짧은 경로를 승인받은 변경은 P1 → P2 → P7로 진행하고, 결정이 끝난 작은 변경은 `develop-lite`에서 요청 카드와 PR로 진행한다.

| 검증 층 | 확인하는 내용 |
| --- | --- |
| TDD | P2·P6·QA B4에서 실패하는 테스트를 먼저 만들어 재현 경로를 고정한다 |
| 수용조건 중심 개발(ATDD) | P1에서 기대 동작을 합의하고 P2에서 수용조건 ID와 테스트를 대조한다 |
| 결정적 검사 | 전체 게이트, 골든 테스트, 변이 실증으로 같은 조건을 반복 검사한다 |
| 독립 검증 | 계획, Figma, 기기 동작, 예외 경로를 해당 작업을 맡지 않은 검증자가 본다 |
| 단계 관문과 원장 | 승인과 통과 증거를 기록하고, 커밋이 바뀌면 이전 검증의 재사용 가능 여부를 판단한다 |

~~~mermaid
flowchart LR
  B1["B1 분류"] --> B2["B2 재현 · 결함과 정상 캡처"]
  B2 --> B3["B3 원인 · 수정 계획"]
  B3 --> B4["B4 수정 · 회귀 TDD"]
  B4 --> G["전체 게이트"]
  G --> B5["B5 격리 검증"]
  B5 -->|수정 필요| B4
  B5 -->|검증 통과| B6["B6 전후 보고"]
~~~

### 스크립트로 옮긴 작업

원본 앱의 사용량 진단에서는 환산 비용의 큰 부분이 캐시 읽기였고, 역할별로는 지휘 세션, 검증자, 묶음 워커 순으로 비용이 컸다. 보고서는 이 결과를 바탕으로 반복 호출을 줄일 자리를 골랐다.

개발 루프와 QA 결함 루프 묶음은 원본 프로젝트에서 옮긴 판이다. 동기화는
[`sync_upstream.py`](../scripts/scrub/sync_upstream.py) 가 원본의 옛 판과 새 판에 식별자 치환을 적용한 뒤 이 저장소의 손질과 3방향으로 병합한다.
그에 앞서 원본의 스크립트화 변경으로 스크립트 다섯 개를 따로 옮겼고, P5의 심각도별 처리 변경도 가져왔다. 범위 결정, 원인 분석, 코드 수정과 독립 검증은 기존 역할이 맡는다.

~~~mermaid
flowchart LR
  A["정해진 변경 경로"] --> CP["commit_push.py<br/>스테이징 · 포맷 · 커밋 · 푸시"]
  CP --> G["gate_cycle.py<br/>base 병합 · 푸시 · 원격 전체 게이트"]
  G --> L["진행판 또는 QA 원장"]
  V["독립 검증자별 판정표"] --> T["ledger_apply.py<br/>다수결 · 사본 검증 · 기록"]
  T --> L
  S["확정된 화면 조작 순서"] --> R["sim_steps.py<br/>조작 · 확인 · 캡처"]
  R --> E["검증자가 읽는 증거"]
~~~

게이트는 호환되는 원격 결과 형식에서 실행한다. 프로젝트에 그 명령이 없으면 각 스킬의 로컬 또는 기존 원격 절차를 따른다.
실행 명령과 선택형 Marionette 안내 훅은 [반복 작업 스크립트](skills/develop-looping-process/references/workflow-scripts.md)에 있다.

### 진단 보고서가 제안한 위험도별 경로

첨부 진단의 제안은 변경 범위에 검증 깊이를 맞추는 방식이다. 아래 경로와 기능별 토큰 예산은 제안 상태다. 현재 번들의 경로 선택은 `develop-lite`와 P1의 전체·짧은 경로를 따른다.

~~~mermaid
flowchart TD
  R{"변경 위험도"} -->|낮음 · 문구나 상수| L["간이 계획 → 테스트·구현<br/>게이트와 수용조건 대조 → PR"]
  R -->|보통 · 화면 하나| M["계획 교차 검증과 승인 → TDD<br/>게이트·골든 → 화면 변경 시 시각 대조 → PR"]
  R -->|높음 · 인증이나 복수 화면| H["계획 교차 검증과 승인 → TDD·구현 검토<br/>게이트·골든·변이 실증 → 시각·실행 QA·엣지 감사<br/>회귀 테스트와 게이트로 갭 확인 → PR"]
~~~

보고서는 계획 검증과 화면 변경의 시각 대조를 두고, 구현 컴포넌트별 리뷰와 반복 검증을 위험도에 맞춰 줄이는 안을 제시했다.
기능별 예산을 넘기면 범위나 예산을 다시 정하고, 시범 운영 전후의 비용과 놓친 결함을 같은 기준으로 비교하는 것도 제안에 포함된다.

## 테스트를 쌓는 순서

이 파이프라인은 테스트를 먼저 정의하고, 작은 테스트부터 큰 검증 순서로 쌓고, 마지막에 전부를 한꺼번에 확인한다. 정의는 사람이 한다. 사람이 정하는 것은 수용조건과 하네스다. 하네스는 규칙을 사람 대신 코드가 지키게 하는 장치를 뜻한다.

### 먼저 정의한다

첫 단계인 P1 계획에서 계획서에 수용조건을 적고, 조건마다 [XX-01] 같은 ID 를 붙인다. 화면은 위젯 단위로 나누면서 qa_key 와 ROI 를 먼저 정한다. ROI 는 비교할 화면 영역이다. 이 정의는 `<feature>.rois.json` 으로 남고, 사람이 계획을 승인해야 구현에 들어간다.

구현을 시작하는 P2 에서는 스캐폴드 스크립트 `scripts/new_feature.sh` 가 참조 예제를 복사해 기능 폴더와 테스트 폴더를 만든다. 그다음 수용조건을 cubit 의 bloc_test 로 옮긴다. 테스트 이름에 조건 ID 를 넣고, 성공과 실패와 재진입 가드를 반드시 넣는다. 이 테스트를 구현하기 전에 돌려서 실패하는 상태, 곧 RED 를 확인한다. 실행한 명령과 실패 요약은 RED 증거로 진행판에 남긴다. 증거가 없으면 진행판은 P2 완료 기록을 거부한다.

사람이 정한 규칙은 하네스가 지킨다.

- harness_lints 는 층 경계와 치수 단위 같은 규칙을 lint 로 막는다. dart analyze 안에서 나오고 flutter analyze 에는 나오지 않는다.
- 층 판단표 대조 테스트는 문서에 적은 층별 선언을 실제 코드와 대조한다.
- ac_trace.py 는 수용조건 ID 와 테스트 이름의 태그를 기계로 대조한다. 테스트가 없는 조건이 있으면 실패한다.
- 스캐폴드 스크립트와 참조 예제는 새 기능의 폴더와 테스트 폴더를 참조 예제대로 만든다.
- dlp.py 진행판은 RED 증거, 게이트가 초록이라는 기록, 수용조건 대조 기록이 없으면 단계 완료 기록을 거부한다.
- 메타 루프는 어느 단계에서든 결함을 찾으면 "하네스가 막을 수 있었나" 를 묻는다. 막을 수 있었으면 lint, 템플릿, 게이트를 더해 다음 기능에서는 자동으로 막는다.

### 작은 층부터 쌓는다

층은 model, provider, repository, cubit 과 state, ui, module 순서로 아래에서 위로 채운다. 각 층은 바로 아래 층만 부른다. 테스트도 이 경계를 따라서, 층마다 바로 아래 층을 가짜로 바꿔 그 층의 일만 잠근다.

| 층 | 잠그는 것 | 테스트 방식 |
|---|---|---|
| provider | 원격은 파싱과 오류 종류, 로컬은 왕복과 손상과 계정 불일치 | 원격은 가짜 ApiManager 응답, 로컬은 메모리 저장소 |
| repository | 데이터 정책 분기. 원격이 실패하면 폴백하는지, 캐시를 쓰고 지우는 시점, 예외가 Failure 로 흡수되는지 | 아래 provider 를 fake 로 교체 |
| cubit | 상태 순서. 성공, 실패, 재진입 가드, 세 번째 실패에서 재시도가 소진되는 것 | bloc_test, repository 는 mocktail 로 대체 |
| ui | 사용자에게 보이는 결과. 성공 값이 보이는지, 실패하면 직전 화면이 남는지, 로딩 중에 버튼이 막히는지 | 위젯 테스트 |

테스트를 가장 많이 두는 층은 ui 다. QA 결함의 책임 층을 추정해 보면 ui 가 가장 많고 repository 는 거의 없기 때문이다. 그래서 ui 에는 위젯 테스트 셋이 더 붙는다.

- 키 노출 preflight 는 rois.json 의 키가 실제로 화면에 있는지 확인한다. blocker 키는 ValueKey 와 Semantics identifier 를 둘 다 보고, normal 키는 ValueKey 만 본다. blocker 키가 하나라도 없으면 다음 단계에 들어가지 못한다.
- 리빌드 범위 테스트는 자주 바뀌는 영역만 다시 그려지는지 확인한다.
- 골든 테스트는 픽셀을 비교하고, 맥에서만 판정한다.

테스트 태그는 dart_test.yaml 에 둔다.

- regression 은 고친 버그의 재현 테스트다.
- golden 은 픽셀 비교 테스트다.
- flaky 는 격리한 테스트이고 기본 게이트에서 건너뛴다.
- live 는 실서버 스모크 테스트이고 기본으로 건너뛴다.
- tz-sensitive 는 시간대를 바꿔 다시 시험한다.
- macos-host 는 맥에서만 뜻이 있는 시험이다.

### 마지막에 전부 확인한다

테스트가 다 쌓이면 아래 순서로 한꺼번에 확인한다.

1. `ac_trace.py check` 가 0 으로 끝나는지 본다.
2. 계획-테스트 대조 검증을 한다. 구현 코드를 뺀 스냅숏을 격리 검증자 1명에게 준다. 스냅숏에는 승인된 스펙, 태그가 달린 테스트, 층 대응 칸이 들어 있다. 검증자는 조건마다 COVERED, WEAK, MISSING 을 판정하고, 전부 COVERED 여야 통과다.
3. 전체 게이트인 format, analyze, test 가 초록인지 본다.
4. P3 시각 대조에서 Figma 와 시뮬레이터 캡처를 위젯 단위로 비교한다.
5. P4 런타임 QA 에서 실제 빌드를 시뮬레이터에 올려 시나리오를 돌리고 코드를 리뷰한다.
6. P5 엣지 감사에서 코드를 정독해 엣지 케이스를 처리했는지 판정한다.
7. P6 갭 수정에서 HIGH GAP을 고치고 회귀 테스트로 잠근다. 회귀 테스트는 네 결과를 확인한다. 정상 구현에서 초록이고, 형태만 바꾼 동치 리팩터에서도 초록이다. 그 형태에 결함을 넣으면 빨강이고, 검사 대상을 지워도 빨강이다.
8. P7 PR 을 열기 전에 그 커밋 sha 로 전체 게이트가 초록인지 확인한다.

2, 4, 5, 6번 검증은 자기 작업을 자기가 판정하지 않고, 격리된 검증자가 한다.

QA 결함 루프인 qa-defect-loop 와 qa-batch 도 같은 순서를 따른다. 고치기 전에 qa-scenario-author 에이전트가 수정 diff 를 보지 않은 상태로 "고쳐졌다면 무엇이 보여야 하나" 시나리오를 먼저 쓴다. 그다음 회귀 테스트를 RED 에서 GREEN 으로 만든다.

오해하기 쉬운 곳이 둘 있다. 처음 빨갛게 만드는 테스트는 가장 작은 provider 단위 테스트가 아니라, 수용조건을 옮긴 cubit 의 bloc_test 다. "작은 것부터" 는 층을 쌓는 순서와 확인 순서를 말한다. 또 기능 테스트는 integration_test 가 아니라 P4 시뮬레이터 실행이 맡는다. 원본 앱에도 integration_test 파일은 몇 개뿐이다.

정본 문서는 아래에 있다.

- [skills/develop-looping-process/references/dev-and-qa-model.md](skills/develop-looping-process/references/dev-and-qa-model.md)
- [skills/feature-implement/SKILL.md](skills/feature-implement/SKILL.md)
- [skills/_shared/ac-trace.md](skills/_shared/ac-trace.md)

## 개발 루프

기능 하나를 7단계로 굴리는 오케스트레이터와 그 구성 스킬이다. 다음 단계는 LLM 이 추측하지 않고 상태 머신 도구 `dlp.py` 가 순수 함수로 계산한다.

| 문서 | 내용 |
| --- | --- |
| [구현 도식](docs/DEV-PIPELINE.md) | 구성 지도, 프로젝트에 붙는 방식, 세 진행 방식, 상태 머신, 검증 모델, 묶음 실행 |
| [루프 개관](skills/develop-looping-process/references/loop-overview.md) | 7단계 흐름, STOP 조건, 루프백, 완료 판정 |
| [개발·QA 모델](skills/develop-looping-process/references/dev-and-qa-model.md) | 레이어 규칙, TDD, key-first, 4중 QA 검증, 적대 다수결 |
| [프로젝트 설정](skills/develop-looping-process/references/project-config.md) | `.dlp/config.json` 스키마, 루트 해석 순서, `dlp paths`·`dlp gates` |
| [도구 레퍼런스](skills/develop-looping-process/references/dlp-tool-reference.md) | `dlp.py` 서브커맨드 39개, 불변식, 종료 코드 |

진행 방식은 셋이다.

| 스킬 | 언제 |
| --- | --- |
| [`develop-lite`](skills/develop-lite/SKILL.md) | 결정이 다 나 있는 작은 변경. 진행판 없이 요청 카드 하나와 PR 로 끝낸다 |
| [`develop-looping-process`](skills/develop-looping-process/SKILL.md) | 기능 하나. 라우터가 진행판을 보고 다음 단계를 부른다. P1·P2·P6 은 단계마다 새 담당 에이전트에 맡긴다(P1 은 Opus high, P2·P6 은 Sonnet high) |
| [`develop-batch`](skills/develop-batch/SKILL.md) | 기능 여러 개. 회차 하나로 묶어 Orca 워커가 병렬로 계획·구현한다 |

| 단계 | 스킬 | 하는 일 |
| --- | --- | --- |
| P1 | [`feature-plan`](skills/feature-plan/SKILL.md) | Figma 실측, 계획서, ROI 계약, 수용조건, 사람 승인 |
| P2 | [`feature-implement`](skills/feature-implement/SKILL.md) | TDD 로 레이어 구현, 게이트 초록과 수용조건 대조까지 |
| P3 | [`visual-verify`](skills/visual-verify/SKILL.md) | Figma 와 시뮬레이터 캡처를 위젯 단위로 대조 |
| P4 | [`feature-runtime-qa`](skills/feature-runtime-qa/SKILL.md) | 실빌드 시뮬레이터 실행 검증과 코드 리뷰 |
| P5 | [`feature-scenario-audit`](skills/feature-scenario-audit/SKILL.md) | 코드 정독 엣지 감사. HIGH GAP 만 P6 로 보낸다 |
| P6 | [`feature-gap-fix`](skills/feature-gap-fix/SKILL.md) | HIGH GAP 과 NEEDS_SIM 처리, 회귀 테스트, 재검증 |
| P7 | [`pr`](skills/pr/SKILL.md) | draft PR, 게이트 초록 sha 확인, 체크리스트 검증, 머지 |
| 종단 | [`designer-handoff-report`](skills/designer-handoff-report/SKILL.md) | 완성 화면을 작은 기기, 큰 기기, Figma 3열로 붙인 리포트 |
| 보조 | [`figma-sync`](skills/figma-sync/SKILL.md) · [`ga4-instrument`](skills/ga4-instrument/SKILL.md) | Figma 실측과 아이콘 동기화, GA4 계측 |
| 공용 | [`_shared/`](skills/_shared/) | 단계 담당 인수인계, 결정 페이지, 엣지 범위, 수용조건 대조, 보고서 도식, 토큰 절약, QA 비용 운영 등 스킬이 함께 읽는 문서(스킬 아님) |

심각도(HIGH·MED·LOW)와 라운드 규칙의 정본은 [`isolated-adversarial-verifier`](agents/isolated-adversarial-verifier.md) 다. 진행판에는 작업자와 검증자의 실제 ID
(`--author-id`, `--verifier-id`)를 남길 수 있다. 수용조건 대조 검토 뒤 시험이 바뀌면 바뀐 시험만 다시 검토받는다(`ac_trace.py delta`).

## QA 결함 루프

QA 가 말한 현상을 재현, 원인, 수정, 격리 검증, 전후 보고서까지 굴린다. 케이스는 원장(`cases.json`)에 적고, 다음 단계는
원장 도구 `qa_case.py` 가 판정한다. 한 건이면 `qa-defect-loop`, 여러 건이면 `qa-batch` 가 입구다.

| 단계 | 스킬 | 하는 일 |
| --- | --- | --- |
| 입구(여러 건) | [`qa-batch`](skills/qa-batch/SKILL.md) | 케이스 여러 건을 충돌 없는 묶음으로 나눠 워크트리별로 병렬 진단·수정하고, 게이트·기기 검증·머지는 한 줄로 맡는다 |
| 입구(한 건) | [`qa-defect-loop`](skills/qa-defect-loop/SKILL.md) | 신고 한 줄을 원장에 올리고 B1~B6 을 차례로 부르는 라우터 |
| B1 | [`qa-defect-triage`](skills/qa-defect-triage/SKILL.md) | 어느 기능·화면·위젯인지, 앱 탓인지 서버 탓인지 코드만 읽고 가른다 |
| B2 | [`qa-defect-repro`](skills/qa-defect-repro/SKILL.md) | 시뮬레이터에서 재현하고 결함 캡처와 정상 대조 캡처를 남긴다 |
| B3 | [`qa-defect-diagnose`](skills/qa-defect-diagnose/SKILL.md) | 근본 원인을 파일:라인으로 지목하고 수정 계획을 쓴다. 진단 카드의 기대 동작 절을 동결한다 |
| B4 | [`qa-defect-fix`](skills/qa-defect-fix/SKILL.md) | 시나리오를 먼저 받고, 고치고, 회귀 테스트로 잠가 게이트를 초록으로 만든다 |
| B5 | [`qa-defect-verify`](skills/qa-defect-verify/SKILL.md) | 격리 검증자들이 실빌드 시뮬레이터의 조작 증거를 판정하고, 코드 정독 라운드를 함께 돌린다 |
| B6 | [`qa-defect-report`](skills/qa-defect-report/SKILL.md) | 전후 캡처가 나란한 보고서로 케이스를 닫는다 |
| 보조 | [`sim-scenario-batch`](skills/sim-scenario-batch/SKILL.md) | 시나리오 표를 시뮬레이터 여러 대에 나눠 돌린다 |
| 보조 | [`sim-biometric`](skills/sim-biometric/SKILL.md) | 시뮬레이터 Face ID/Touch ID 등록과 성공·실패를 자동화한다 |
| 보조 | [`sim-video-record`](skills/sim-video-record/SKILL.md) | 시뮬레이터 화면을 mp4 로 녹화한다 |
| 보조 | [`device-capture`](skills/device-capture/SKILL.md) | iOS 실기기 화면을 빌드 모드와 상관없이 캡처한다 |
| 보조 | [`worktree-teardown`](skills/worktree-teardown/SKILL.md) | 머지가 끝난 워크트리와 브랜치를 강제 없이 정리한다 |

B4 와 B5 에는 아래 규칙이 있다.

- 기대 동작 대조 검토의 마지막 판정이 UNSOUND 여도, 사람이 그 검토를 받아들인 기록(`ac_accept`)이 있으면 B4 를 열 수 있다.
- B5 의 기기 검증자는 «기기 직접» 행이 없으면 `qa-evidence-judge`, 있으면 `runtime-qa-verifier` 다.
- 정독 라운드는 1라운드 기기 검증과 함께 시작한다. 함께 띄우지 않는 예외는 `qa-defect-verify` 에 적혀 있다.
- B5 는 세션 사이에서 이어받을 수 있다.
- Codex 검증자는 케이스가 승인을 기록한 경우(`verify-policy --allow-codex`)에만 정족수에 센다.
- 수정 담당(`qa-batch-fixer`)은 Sonnet high 로, 회귀 테스트를 쓰는 `regression-test-author` 는 Opus high 로 돈다.

## 서버 API 요청

앱이 목 데이터로 먼저 만든 기능을 서버 API 와 맞추는 묶음이다. `bundles/be-api.txt` 로 설치하며 다른 묶음이 없어도 된다.

| 스킬 | 하는 일 |
| --- | --- |
| [`be-api-issue`](skills/be-api-issue/SKILL.md) | 앱 구현을 근거로 서버 API 요청 이슈를 만든다. 서버 개발자 관점의 격리 검토와 계약 검사 도구로 확인한 뒤 등록한다 |
| [`api-contract-map-report`](skills/api-contract-map-report/SKILL.md) | 서버가 준 API 문서를 화면과 대조한다 |

## 에이전트

검증자 정의 파일에는 바뀌지 않는 행동(격리, 자평 금지, 불확실하면 결함, 근거 필수)을 담는다. 단계별 판정 기준은 호출하는 스킬이 주고,
심각도와 고치는 범위의 정본만 `isolated-adversarial-verifier` 정의에 함께 둔다.

| 이름 | 소속 | 역할 | 권한 |
| --- | --- | --- | --- |
| [`plan-lead`](agents/plan-lead.md) | 개발 | P1 계획 담당. 단계마다 새로 띄운다 | 계획 산출물 작성. 진행판·push·게이트는 안 한다 |
| [`build-lead`](agents/build-lead.md) | 개발 | P2 구현·P6 갭 수정 담당 | 자기 브랜치에 커밋까지. 진행판·push 는 안 한다 |
| [`develop-batch-worker`](agents/develop-batch-worker.md) | 개발 | develop-batch 묶음 하나를 자기 워크트리에서 P1·P2·P6 | 진행판 쓰기 금지 |
| [`roi-screen-author`](agents/roi-screen-author.md) | 개발 | 화면이 셋 이상일 때 화면 하나의 ROI 조각을 만든다 | 읽기 전용, 결과 JSON 만 돌려준다 |
| [`regression-test-author`](agents/regression-test-author.md) | 공용 | 회귀 테스트 작성 | 테스트 파일만 |
| [`sim-chunk-author`](agents/sim-chunk-author.md) | 공용 | 시나리오 표를 시뮬레이터 조작 YAML 로 옮긴다 | YAML 만 쓴다, 판정 안 함 |
| [`isolated-adversarial-verifier`](agents/isolated-adversarial-verifier.md) | 공용 | 다수결 리뷰의 한 표. 판정 기준은 부른 스킬이 준다 | 읽기 전용 |
| [`runtime-qa-verifier`](agents/runtime-qa-verifier.md) | 공용 | 실빌드 시뮬레이터 구동 검증 | 시뮬레이터·MCP, Edit/Write 차단 |
| [`qa-batch-fixer`](agents/qa-batch-fixer.md) | QA | 케이스 묶음 하나를 자기 워크트리에서 진단하고, 사람 결정 뒤 고친다 | 원장·게이트는 부르지 않는다 |
| [`qa-prescan`](agents/qa-prescan.md) | QA | 케이스 하나가 건드릴 파일과 닫는 방법(테스트/기기)을 추정한다 | 읽기 전용 |
| [`qa-scenario-author`](agents/qa-scenario-author.md) | QA | 고치기 전에 "고쳐졌다면 보여야 할 것" 시나리오를 쓴다 | 수정 diff 를 보지 않는다 |
| [`qa-evidence-judge`](agents/qa-evidence-judge.md) | QA | 조작 레인이 만든 증거 묶음만 읽고 시나리오를 판정한다 | 기기를 몰지 않는다 |
| [`be-issue-author`](agents/be-issue-author.md) | API | 근거 문서와 계약 파일 초안을 쓴다 | 이슈 등록·커밋·push 는 안 한다 |
| [`be-dev-reviewer`](agents/be-dev-reviewer.md) | API | 서버 개발자의 눈으로 이슈 본문과 계약 파일을 검토한다 | 읽기 전용 |

묶음 밖에서 부르는 것도 있다. `pr` 은 커밋 관행을 전역 스킬 `git-commit-pr` 에 맡기고, 한국어 산출물은 `korean-writing` 스킬과
`korean-writer` 에이전트가 설치돼 있으면 그것으로 쓴다. 이 둘은 이 저장소에 없으므로, 없으면 본 세션이 직접 쓴다.
