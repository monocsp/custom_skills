# 개발 루프 파이프라인 구현 도식

이 문서는 `bundles/dev-loop.txt` 가 묶는 개발 루프 스킬이 어떻게 구현돼 있는지를 도식으로 설명한다. 이 묶음은 Flutter(BLoC/Cubit 레이어드) 기능 하나를 계획, 구현, 시각 대조, 실기 QA, 시나리오 감사, 갭 수정, PR 의 7단계로 굴리는 개발 루프다. 다음에 할 일과 완료 여부는 순수 함수로 계산하는 도구 `dlp.py` 가 판정하고, 스킬과 에이전트는 그 판정대로 일한다. 원본은 한 사내 Flutter 앱이며 이 문서에서는 이름을 쓰지 않는다.

관련 문서는 모두 같은 저장소에 있다.

- [루프 개관](../skills/develop-looping-process/references/loop-overview.md)
- [개발과 QA 모델](../skills/develop-looping-process/references/dev-and-qa-model.md)
- [프로젝트 설정 스키마](../skills/develop-looping-process/references/project-config.md)
- [상태 머신 도구 레퍼런스](../skills/develop-looping-process/references/dlp-tool-reference.md)

## 1. 구성 지도

스킬 13개, 공용 문서 폴더 `_shared`, 에이전트 8개, 번들 스크립트가 한 벌로 움직인다. 그림에는 상태 판정과 회차 관리의 중심 스크립트 3개만 그렸다. 아래 그림은 누가 누구를 부르는지를 보여 준다. 실선은 호출이고 점선은 읽기나 조건부 전환이다.

문서 전체에서 쓰는 용어를 먼저 정해 둔다. 진행판은 상태 머신이 쓰는 JSON 원장과 거기서 생성한 `status.md` 를 가리킨다. 트랙은 기능 하나의 진행 단위이고, 리비전은 트랙 안의 판본이다. 새 검증 규칙 표지(`verify_rule`)가 붙은 리비전을 검증 정책 리비전, 표지가 없는 리비전을 옛 리비전이라 부른다. ROI 는 화면에서 따로 대조할 위젯 영역이며, 위젯 키(`qa_*`)와 Figma 좌표를 묶은 계약이 `rois.json` 이다.

```mermaid
flowchart LR
    subgraph MODE["진행 방식"]
        LITE["develop-lite"]
        DLP["develop-looping-process<br/>라우터"]
        BATCH["develop-batch<br/>오케스트레이터"]
    end

    subgraph STAGE["단계 스킬"]
        P1["P1 feature-plan"]
        P2["P2 feature-implement"]
        P3["P3 visual-verify"]
        P4["P4 feature-runtime-qa"]
        P5["P5 feature-scenario-audit"]
        P6["P6 feature-gap-fix"]
        P7["P7 pr"]
    end

    subgraph AUX["보조 스킬"]
        FIGMA["figma-sync"]
        HAND["designer-handoff-report"]
        GA4["ga4-instrument"]
    end

    subgraph AGENT["에이전트 8개"]
        PLEAD["plan-lead"]
        BLEAD["build-lead"]
        WORKER["develop-batch-worker"]
        ISO["isolated-adversarial-verifier"]
        RQA["runtime-qa-verifier"]
        ROI["roi-screen-author"]
        REG["regression-test-author"]
        SIM["sim-chunk-author"]
    end

    subgraph TOOL["번들 스크립트"]
        DLPPY["dlp.py"]
        ACPY["ac_trace.py"]
        ROUND["round.py"]
    end

    SHARED[["_shared 공용 문서"]]

    LITE --> P7
    LITE -.->|"판정표에 걸리면 전환"| DLP
    DLP -->|"route 가 고른 단계"| STAGE
    DLP -->|"실측, 계측, 종단 리포트"| AUX
    DLP -->|"원장 계산"| DLPPY
    DLPPY -->|"importlib"| ACPY

    BATCH --> ROUND
    ROUND -->|"ledger-write"| DLPPY
    BATCH -->|"파동"| WORKER
    BATCH -.-> P3
    BATCH -.-> P4
    BATCH -.-> P5
    BATCH -.-> P7
    WORKER -->|"배치 모드"| P1
    WORKER -->|"배치 모드"| P2
    WORKER -->|"배치 모드"| P6
    WORKER -->|"review-head"| ROUND
    WORKER -->|"check"| ACPY

    P1 --> PLEAD
    P1 --> ROI
    P1 --> ISO
    P1 --> FIGMA
    P1 --> ACPY
    P2 --> BLEAD
    P2 --> ISO
    P2 --> GA4
    P2 --> ACPY
    P3 --> ISO
    P3 --> FIGMA
    P4 --> RQA
    P4 --> SIM
    P5 --> ISO
    P5 --> RQA
    P5 --> SIM
    P6 --> BLEAD
    P6 --> REG
    P6 --> ISO
    P7 --> ISO
    HAND --> FIGMA

    STAGE -.->|"dlp paths, gates"| DLPPY
    STAGE -.->|"읽기"| SHARED
```

| 구성요소 | 종류 | 역할 |
|---|---|---|
| `develop-looping-process` | 진행 방식 | 기능 하나를 P1 에서 P7 까지 굴리는 라우터. 판정, 호출, 게이트, 기록만 맡고 단계 절차는 단계 스킬에 둔다. `dlp.py` 와 `ac_trace.py` 가 이 스킬 폴더에 들어 있다. |
| `develop-lite` | 진행 방식 | 작은 변경용 경량 절차. 진행판에 기록하지 않고 PR 본문의 «요청 카드» 절에 남긴다. |
| `develop-batch` | 진행 방식 | 개발 루프 여러 바퀴를 «회차» 하나로 묶는 라우터. 진행판, 게이트, 기기, 머지, 보고는 오케스트레이터 한 곳이 맡고, 계획과 구현과 갭 수정은 Orca 워커가 병렬로 한다. |
| `feature-plan` | P1 계획 | 코딩 전에 Figma 실측, 플로우, 계획서, QA 시나리오로 기능을 정하고, 사람 승인으로 State·Cubit 공개 API 와 ROI 계약을 동결한다. |
| `feature-implement` | P2 구현 | 승인된 계획을 TDD 로 구현해 게이트가 초록이 될 때까지 진행한다. |
| `visual-verify` | P3 시각 대조 | Figma 시안과 구현 화면을 위젯(ROI) 단위로 적대적으로 대조해 합격과 불합격을 낸다. |
| `feature-runtime-qa` | P4 실기 QA | 실제 빌드를 시뮬레이터에서 돌려 코드리뷰 세 축, QA 체크리스트, 시나리오를 격리 다수결로 검증한다. |
| `feature-scenario-audit` | P5 시나리오 감사 | 강제 종료, 딥링크, 동시성, 재진입 같은 엣지를 코드 정독으로 판정한다. 고치지는 않는다. 조건을 채운 엣지는 기기 레인으로 확인한다. |
| `feature-gap-fix` | P6 갭 수정 | P5 가 확정한 HIGH GAP 과 NEEDS_SIM 을 루트 원인 단위로 고치고, 회귀 시험으로 잠그고, 격리 재검증으로 닫힘을 확인한다. |
| `pr` | P7 PR | draft PR 을 열고 게이트가 초록인 sha 에서만 draft 를 풀어 머지한다. 체크리스트를 격리 에이전트로 검증한다. |
| `figma-sync` | 보조 | Figma 실측값을 스냅샷 JSON 과 Dart 상수로 고정하고, 화면 PNG 와 `tree.json` 을 추출하고, 아이콘을 동기화한다. |
| `designer-handoff-report` | 보조 | 루프 끝에 완성 화면을 작은 기기, 큰 기기, Figma 세 열로 붙인 디자이너용 리포트를 만든다. 판정은 하지 않는다. |
| `ga4-instrument` | 보조 | 지정한 지점에 GA4 이벤트를 심는다. 서브에이전트 네 개를 차례로 띄워 분석, 배치, 안전 점검, 검증을 하고 기기 로그로 확인한다. |
| `_shared` | 공용 문서 | `SKILL.md` 가 없어 스킬이 아니다. 문서 10개를 스킬이 상대경로로 읽는다. `ac-trace`(수용조건 대조), `decision-page`(결정 페이지), `edge-scope`(엣지 범위 판정), `spec-diff-marks`(기획서와 다름 표시), `stage-lead`(단계 담당 인수인계), `sim-input-xcode27`(시뮬레이터 입력), `chrome-fallback`(브라우저 대체 절차), `report-visual`(보고서 도식), `token-thrift`(토큰 절약), `qa-loop-cost`(QA 배치·개발 루프의 호출과 문맥 운영). |
| `plan-lead` | 에이전트 | P1 의 1.0 에서 1.4b 까지 대신 수행하는 단계 담당. Opus, effort high. 커밋하지 않는다. |
| `build-lead` | 에이전트 | P2 와 P6 의 구현을 맡는 단계 담당. Sonnet, effort high. 작은 커밋까지 한다. |
| `develop-batch-worker` | 에이전트 | 묶음 하나를 자기 워크트리에서 P1 계획, P2 구현, P6 갭 수정 가운데 하나로 수행하고 결과 JSON 을 파일로 남긴다. |
| `isolated-adversarial-verifier` | 에이전트 | 읽기 전용 격리 검증자. 서로의 표를 보지 않고 적대적으로 판정하며, 불확실하면 결함으로 본다. 다수결의 한 표를 던진다. |
| `runtime-qa-verifier` | 에이전트 | 시뮬레이터 실빌드의 조작 증거를 판정하는 검증자. Sonnet, effort high. 코드와 git 상태를 바꾸지 못한다. |
| `roi-screen-author` | 에이전트 | P1 에서 화면 하나를 Figma 실측으로 ROI 묶음으로 나눈다. Opus, effort low. 파일은 쓰지 않고 결과 JSON 하나를 돌려준다. |
| `regression-test-author` | 에이전트 | 결함을 잡는 회귀 시험을 먼저 쓰고(red), 수정 뒤에는 변이로 시험이 fail-open 이 아님을 실증한다(prove). Opus, effort high. |
| `sim-chunk-author` | 에이전트 | 시나리오 표를 시뮬레이터 조작 chunk(YAML)로 옮긴다. Sonnet, effort medium. |
| `dlp.py` | 번들 스크립트 | 상태 머신. 원장 JSON 을 단일 원본으로 두고 validate, route, render 를 순수 함수로 계산하는 CLI 이며 서브커맨드가 39개다. |
| `ac_trace.py` | 번들 스크립트 | 승인 스펙의 수용조건 ID 와 시험 이름의 `[XX-NN]` 태그를 대조한다. `dlp.py` 와 같은 폴더에 있다. |
| `round.py` | 번들 스크립트 | `develop-batch` 의 회차 명세를 세우고 검사한다. 파동 open·close, 넘김, push, 게이트 확인, 진행판 쓰기 관문을 맡는 순수 판정과 git 래퍼다. |

이 묶음 밖에서 부르는 것도 둘 있다. `pr` 은 커밋과 본문 관행을 `git-commit-pr` 스킬에 맡긴다. 한국어 산출물은 `korean-writing` 스킬과 `korean-writer` 에이전트로 쓴다. 둘 다 `bundles/dev-loop.txt` 목록에는 없고, `korean-writing` 과 `korean-writer` 는 이 저장소에도 없다. 설치돼 있지 않으면 본 세션이 직접 쓴다.

## 2. 프로젝트에 붙는 방식

묶음은 전역이 아니라 프로젝트 하나에 링크한다. `install.sh --project` 는 `bundles/dev-loop.txt` 의 목록을 그 프로젝트의 `.claude/skills` 와 `.claude/agents` 에 한 벌로 링크한다. 저장소에서는 `flutter-dart/skills/<이름>` 에 있어도 프로젝트에는 `.claude/skills/<이름>` 으로 평평하게 놓인다. 스킬끼리 `../_shared/`, `../develop-looping-process/scripts/dlp.py`, `../../agents/` 를 상대경로로 부르기 때문에 일부만 링크하면 깨진다.

```bash
bash scripts/install.sh --project ~/work/my-app --dry-run   # 계획만 출력
bash scripts/install.sh --project ~/work/my-app             # 링크
bash scripts/install.sh --project ~/work/my-app --uninstall # 이 저장소를 가리키는 링크만 제거
```

프로젝트에 같은 이름의 실체 폴더가 이미 있으면 건드리지 않고 건너뛴 뒤 종료 코드 `1` 을 낸다. 링크한 뒤에는 프로젝트 루트에서 `python3 .claude/skills/develop-looping-process/scripts/dlp.py paths` 로 경로를 확인한다.

스킬은 경로나 게이트 명령을 문서에 박아 두지 않고 `dlp.py` 에 묻는다. 아래 그림은 설치부터 스킬이 경로를 받아 일하기까지의 순서다.

```mermaid
sequenceDiagram
    actor Dev as 개발자
    participant Inst as install.sh
    participant Skill as 스킬
    participant Dlp as dlp.py
    participant Cfg as 설정 파일
    participant FS as 프로젝트 파일

    Dev->>Inst: install.sh --project 프로젝트 경로
    Inst->>FS: .claude/skills 와 .claude/agents 에 묶음을 한 벌로 링크

    Note over Skill,Dlp: 이후 스킬이 일할 때마다 반복
    Skill->>Dlp: dlp paths --feature 기능명
    Dlp->>Dlp: 루트 결정, DLP_ROOT, cwd 위로 올라가며 .dlp/config.json, git 최상위, cwd 순
    Dlp->>Cfg: load_config
    alt 설정 파일이 있음
        Cfg-->>Dlp: 설정 객체 (객체가 아니면 거부)
    else 설정 파일이 없음
        Cfg-->>Dlp: 빈 설정
    end
    Dlp->>Dlp: docs_dir, area, impl_dir 를 정하고 나머지 키를 기본값과 합침
    Dlp->>FS: 참조 문서가 있는지 확인
    FS-->>Dlp: 설정 경로, 번들 사본, 없음 순으로 해석
    Dlp-->>Skill: key=value 줄들, 값 뒤에 (없음) 이나 (번들) 표시

    Skill->>Dlp: dlp gates
    Dlp-->>Skill: 게이트 명령, 한 줄에 하나
    Skill->>FS: ci.remote 가 있으면 원격 게이트, 없으면 gates 를 로컬에서 순서대로
    Note over Skill,FS: 선택 도구가 없음으로 나오면 스킬은 «없으면» 절차로 간다
```

루트를 찾는 순서는 환경변수 `DLP_ROOT`, cwd 에서 위로 올라가며 처음 만나는 `.dlp/config.json` 의 폴더, `git rev-parse --show-toplevel`, cwd 다. 스크립트가 어디에 설치돼 있는지는 상관없고, 프로젝트 안에서 실행하기만 하면 된다. 원장은 `DLP_STATE`, 진행판은 `DLP_STATUS` 로 경로를 바꿀 수 있다.

설정 파일은 필수가 아니다. 없는 것이 생기면 세 갈래로 떨어진다.

| 없는 것 | 떨어지는 곳 | 예 |
|---|---|---|
| `.dlp/config.json` | 기본값으로 돈다. | `docs_dir` 는 옛 레이아웃 폴더가 있으면 그것을, 없으면 `.dlp` 를 쓴다. `gates` 는 `dart format`, `flutter analyze`, `flutter test`. 원장이 없으면 빈 원장으로 읽고, 첫 `add-track` 이 폴더와 파일을 만든다. |
| 참조 문서(`refs.*`) | 설정 경로가 레포 안에 있고 존재하면 그것을 쓴다. 아니면 번들 사본으로 가고, 사본도 없으면 `(없음)` 이다. | 번들 사본이 있는 것은 `process` 와 `understanding_format` 둘뿐이다. 나머지는 `(없음)` 이 되고 스킬은 그 단계를 건너뛴다. |
| 선택 도구(`tools.*`) | 스킬 문서의 «없으면 …» 대체 절차로 간다. | `pr_ready` 가 없으면 `gh pr ready` 와 `gh pr merge` 를 쓰되 초록 sha 확인을 사람이 한다. `sim_drive` 가 없으면 ios-simulator·marionette MCP 로 직접 구동한다. `new_feature` 가 없으면 레이어 폴더를 손으로 만든다. |

`bundle_id` 는 기본값이 없고 추측하지도 않는다. 남의 앱 번들을 지우거나 띄우면 안 되기 때문이다.

단계 스킬 몇 개는 경로 말고 규칙도 설정에서 읽는다. 전체 스키마는 [`project-config.md`](../skills/develop-looping-process/references/project-config.md) 에 있다.

| 키 | 뜻 | 없으면 |
|---|---|---|
| `pr.base` | PR 을 올릴 대상 브랜치 | 원격 기본 브랜치 |
| `pr.release_base` | 릴리스용 대상 브랜치 | `pr` 스킬이 릴리스 PR 을 열지 않고 사람에게 묻는다 |
| `pr.draft` | PR 을 draft 로 여는지 | `true` |
| `pr.merge_method` | 머지 방식. `tools.pr_ready` 가 없을 때 `gh pr merge --<값>` 으로 넘어간다 | 레포가 허용하는 방식. 여럿이면 사람에게 묻는다 |
| `qa_build_cmd` | 시각 검증과 디자이너 리포트가 QA 빌드를 설치하는 명령 | 프로젝트 문서의 QA 빌드 절차, 그것도 없으면 사람에게 묻는다 |
| `figma_config_dir` | `figma-sync` 의 role map 폴더 | 스킬의 `tool/config` |
| `tools.orca_batch` | `develop-batch` 의 워커 띄우기·기다리기 래퍼 | `orca orchestration` 명령을 직접 부른다 |

## 3. 세 가지 진행 방식

진행 방식은 사용자가 고른다. 아래 흐름은 스킬 문서가 정한 기준을 따라가는 순서다.

```mermaid
flowchart TD
    Q(["개발 요청"]) --> M{"여러 기능을 묶어<br/>한 회차로 병렬 진행하나"}
    M -->|"예, Orca 가 있음"| B["develop-batch"]
    M -->|"아니오"| J{"feature-plan 1.4b 판정표 다섯 줄에<br/>하나라도 걸리나<br/>또는 새 기능이나<br/>승인된 State·Cubit·ROI 를 바꾸나"}
    J -->|"걸림"| D["develop-looping-process"]
    J -->|"안 걸림"| S{"바뀌는 lib 파일이<br/>10개 안팎 이하인가"}
    S -->|"예"| L["develop-lite"]
    S -->|"아니오 또는 판단이 갈림"| D
    L -.->|"도중에 판정표에 걸리거나<br/>lib 파일이 10개를 넘음"| D

    D --> LANE{"진행 경로를 고름<br/>set-lane"}
    LANE -->|"full"| FULL["P1 에서 P7 전체"]
    LANE -->|"short, lib 파일 3개 이하면 추천"| SHORT["P1 간이, P2, P7"]
    FULL --> DELEG["단독 실행의 기본형은 단계 담당 위임<br/>P1 은 plan-lead, P2 와 P6 은 build-lead"]
    SHORT --> DELEG
    B --> BW["워커가 P1, P2, P6 을 담당<br/>단계 담당 위임은 쓰지 않음"]
```

| 항목 | develop-lite | develop-looping-process | develop-batch |
|---|---|---|---|
| 정체 | 작은 변경용 경량 절차 | 7단계 라우터. 본 세션이 단계 스킬을 직접 부르거나 단계 담당에게 맡긴다. | 루프 여러 바퀴를 회차 하나로 묶는 라우터 |
| 진행판 기록 | 하지 않는다. PR 본문 «요청 카드» 에 남긴다. | 한다. 본 세션만 쓰고 단계 담당은 쓰기가 금지다. | 한다. 오케스트레이터만 쓰고 워커는 쓰지 않는다. |
| 승인 게이트 | 결정이 다 나 있으면 승인이 없다. 미결만 묻는다. | P1 승인(`dlp approve`)이 있다. 진행 경로 답도 여기서 받는다. | 회차 계획 승인이 있고, P1 파동이 닫힌 뒤 묶음 전체의 질문을 결정 페이지 한 장으로 받아 승인한다. |
| 검증 인원 | 1명. 공용 코드를 바꾸면 2명 | 검증 정책 리비전은 2명, 옛 리비전은 3명 | 단계 스킬의 규칙을 따른다. P2 는 컴포넌트마다 격리 검토 1명이 붙는다. |
| 병렬 여부 | 변경 하나를 순서대로 진행한다. | 브랜치당 active 트랙은 1개이고, 브랜치가 다르면 병렬이다. | 묶음마다 워커가 병렬로 돈다. 회차마다 파동은 하나이고 기기는 한 번에 한 묶음만 쓴다. |
| 단계 | 0 판정, 1 요청 카드, 2 워크트리, 3 TDD 와 변이 1바퀴, 4 중간 확인, 5 캡처, 6 PR 과 검증, 7 머지, 8 보고 | P1 에서 P7 전체. short 경로면 P1 간이, P2, P7 | 0 준비, P1 파동, 승인, 넘김, P2 파동, 게이트, P3 에서 P5, P6 파동, P7, 8 정리 |
| 빠지는 것 | 진행판, P1 계획서·ROI 계약·이해도 문서, P4 실기 패널, P5 엣지 감사, 2라운드가 넘는 검증, MED·LOW 마무리 정리 | short 경로는 P3 에서 P6 을 생략한다. | 단계 담당 위임(워커가 그 자리를 맡는다) |
| 필요한 것 | 게이트 명령(`ci.remote` 또는 로컬 `gates`)과 PR 용 `gh` | git, 진행판 JSON(커밋 대상), P3·P4 의 시뮬레이터와 MCP. 설정 파일은 선택이다. | `orca` CLI, 원격과 push 권한, 통합 브랜치, gitignore 된 `<private>` 폴더, 형제 스킬 `develop-looping-process` |
| 도중 전환 | 판정표에 걸리거나 lib 파일이 10개를 넘으면 멈추고 `develop-looping-process` 로 옮긴다. 요청 카드와 커밋은 P1 재료가 되고 draft PR 은 그대로 이어진다. | short 에서 full 은 언제든 가능하다. full 에서 short 는 P2 시작 전까지만 가능하다. | 재계획, 일부 닫기, 재넘김 같은 곁가지 길이 있다. |

단계 담당 위임이 단독 실행의 기본이 된 이유는 본 세션의 문맥 비용이다. 본 세션에 문맥이 쌓이면 이미 읽은 내용을 다시 읽는 데 비용의 큰 몫이 쓰인다. `develop-batch` 에서는 워커가 그 자리를 맡으므로 위임을 따로 쓰지 않는다.

short 경로와 `develop-lite` 는 비슷해 보이지만 다르다. short 경로는 진행판 기록과 P1 승인 게이트를 거치고 바뀌는 lib 파일이 3개 이하일 때 추천한다. `develop-lite` 는 요청 카드 하나로 기록하며 lib 파일 상한이 10개 안팎이다.

## 4. 상태 머신

원장 `develop-looping-process-state.json` 이 상태의 단일 원본이다. `status.md` 는 원장에서 생성한 보기이므로 손으로 고치지 않는다. 라우터는 원장을 읽어 다음 행동을 계산하고, 결과를 다시 원장에 기록한다. 이 모든 계산은 `dlp.py` 한 곳에 있다.

### 상태 모델

```mermaid
erDiagram
    BRANCH ||--o{ TRACK : "직렬 단위, active 트랙은 하나"
    TRACK ||--|{ REVISION : "current_rev 가 하나를 가리킴"
    REVISION ||--o{ PHASE_RUN : "phases"
    REVISION ||--o{ EVIDENCE : "append-only"
    REVISION ||--o{ CYCLE : "append-only"
    REVISION ||--o{ BLOCK : "blocks"
    REVISION ||--o{ AWAIT : "awaiting"

    BRANCH {
        string name
        string worktree
        string sim_udid "시뮬레이터 기기 ID"
        string release_status "pending, parked, pr_open, merged"
        string needs_human "있으면 라우터가 STOP"
    }
    TRACK {
        string id
        string feature
        string status "active, parked, done"
        boolean visual_exempt
        string current_rev
    }
    REVISION {
        string exec_branch
        string head_commit
        boolean approved_logic
        boolean approved_ui
        string lane "full 또는 short"
        int review_min "검증자 정족수 2에서 3"
        int loops_verify "검증과 수정 반복 횟수"
        int loops_acked "사람이 확인한 반복 횟수"
        int open_gaps "null 이면 미확정"
        int needs_sim "null 이면 미확정"
    }
    PHASE_RUN {
        string phase "P1 에서 P6, P1 과 P2 는 logic 과 ui 두 절반"
        string status "unknown, wip, pass, skip"
        int clean_streak
        int round
    }
    EVIDENCE {
        string kind "gate, review, live_e2e, regression, merge, approval, harness_feedback, note, handoff, lane, ac_check"
        string phase
        string head_commit
    }
    CYCLE {
        int n
        string phase
        int high
        int medium
        int low
        int verifier_count
    }
    BLOCK {
        string id
        string status "open, resolved, superseded"
        string user_literal "사용자 원문"
    }
```

브랜치가 직렬 단위이므로 한 브랜치에서 active 트랙은 하나뿐이다. 트랙은 리비전을 여러 개 가질 수 있지만 `current_rev` 가 가리키는 것만 라우터와 완료 판정의 대상이다. 증거와 사이클은 지우지 않고 덧붙이기만 한다. BLOCK 은 사용자의 명시 요청과 판단이 충돌할 때 거는 정지 표시이며 사람이 `resolve-block` 으로 풀기 전에는 트랙을 끝낼 수 없다. AWAIT 는 외부 대기를 적어 두는 비차단 기록이다.

증거 종류마다 필수 필드가 있고, 새 기록은 `head_commit` 을 요구하는 것이 많다. 리뷰 증거는 격리 검증자가 정족수 이상이어야 인정된다. 어느 뮤테이션이든 원장을 읽고, 바꾸고, validate 를 통과해야 저장한다. validate 가 실패하면 파일은 그대로 두고 종료 코드 1 을 낸다.

검증자 신원도 원장에 남길 수 있다. `dlp add-evidence … review` 와 `dlp add-cycle`, 그리고 `ledger_apply.py tally` 가 `--author-id` 와 `--verifier-id` 를 받는다. ID 에는 `codex:`, `claude:`, `human:` 접두를 붙인다. 신원을 적으면 인원을 ID 에서 계산하고, 중복, 작업자의 자기검증, 정족수 미달은 거부한다. Codex 검증 결과는 `--author-id` 없이는 원장에 기록할 계획을 만들지 않는다. 명령의 자세한 형식은 [개발 루프 스킬](../skills/develop-looping-process/SKILL.md)의 «격리 Codex 검증 기록» 절에 있다.

### 라우터 한 바퀴

```mermaid
sequenceDiagram
    actor H as 사람
    participant R as 라우터 본 세션
    participant D as dlp.py
    participant S as 단계 스킬

    R->>D: preflight, validate 와 selftest 와 render --check
    alt preflight 실패
        D-->>R: 오류
        R-->>H: 멈추고 보고
    else 통과
        R->>D: route
        D-->>R: 브랜치마다 ACTION, STOP, DONE 중 하나
    end

    alt ACTION
        R->>S: Skill 툴로 해당 단계 스킬을 호출
        S-->>R: 산출물과 결과
        R->>D: 뮤테이션, add-evidence, add-cycle, set-phase 등
        D->>D: 원장을 읽고 변경한 뒤 validate
        alt validate 통과
            D->>D: 원장 저장, status.md 재생성
            D-->>R: 성공
        else validate 실패
            D-->>R: 파일은 그대로, 종료 코드 1
        end
    else STOP
        R->>H: 사유 보고, 승인 대기나 BLOCK 이나 에스컬레이션 등
        H-->>R: 결정
        R->>D: approve, set-lane, resolve-block 등 사람의 결정을 기록
    else DONE
        R->>D: capture-head 또는 set-head, 최종 head 의 P2 게이트
        R->>D: mark-track-done
    end
    Note over R,D: 정지점이 아니면 route 부터 다시 반복
```

ACTION 에는 호출할 스킬이 붙은 것과 붙지 않은 것이 있다. 스킬이 없는 ACTION 은 라우터가 직접 하는 일이다. 정족수 리뷰를 모아 `set-phase` 를 적는 일, 마무리 정리 항목을 `add-triage` 로 적는 일이 그렇다. P3 와 P7 과 종단 리포트는 진행판을 모르는 스킬이라서 상태 전이를 라우터가 대신 기록한다.

STOP 은 사람이 개입하는 지점이다. 승인 대기(P1 로직, 진행 경로 답, P1 화면), BLOCK, 검증과 수정 반복 상한, 정책 리비전의 3라운드 원인 분석과 4라운드 보고, 옛 리비전의 에스컬레이션, 시뮬레이터 기기 ID 미지정, `needs_human`, 직렬 위반, 트랙이 전부 parked 인 경우, PR 보류와 머지 대기가 여기에 든다. 사람의 결정은 `approve`, `set-lane`, `resolve-block`, `ack-loops`, `ack-analysis`, `set-review-min`, `set-close-rule`, `set-track-status`, `set-release`, `clear-needs-human` 으로 기록한다.

리비전 수준의 판정은 위에서부터 첫 번째로 해당하는 줄을 따른다. 순서는 미해소 BLOCK, 승인 상태, P2, 수용조건 대조가 낡았는지, 정책 리비전의 정지 조건, P5 가 확정한 HIGH GAP 먼저 수정, P3, P4, P5, 갭 수정, 마무리 정리, 완료 판정이다. 새로 확정된 HIGH GAP 이 있으면 P3 와 P4 에 앞서 `feature-gap-fix` 가 먼저 나온다.

### 완료 술어

`route` 의 DONE, validate 의 I-C 검사, `mark-track-done` 이 같은 함수 `completion_predicate` 를 쓴다. 아홉 조건이 순서대로 모두 참이어야 한다.

```mermaid
flowchart TD
    S(["completion_predicate"]) --> C1{"1 구조가 온전한가<br/>손상이면 완료로 보지 않음"}
    C1 -->|"예"| C2{"2 approved.logic 과 approved.ui 가<br/>둘 다 True 인가"}
    C2 -->|"예"| C3{"3 P1 의 logic 과 ui 가<br/>둘 다 pass 인가"}
    C3 -->|"예"| C4{"4 미해소 BLOCK 이 없는가"}
    C4 -->|"예"| C5{"5 full 경로면 open_gaps 와 needs_sim 이<br/>정수 0 인가"}
    C5 -->|"예"| C6{"6 필요한 단계가 모두 phase_done 인가<br/>full 은 P2 에서 P6, short 는 P2"}
    C6 -->|"예"| C7{"7 정책 리비전이면 마무리 정리가 모두 적혔고<br/>fixed 항목이 모두 봉인됐는가"}
    C7 -->|"예"| C8{"8 대조 표지 리비전이면 수용조건 대조가<br/>최신 P2 게이트 head 의 것인가"}
    C8 -->|"예"| C9{"9 head_commit 이 최신 P2 gate head 와 같고<br/>full 이면 skip 이 아닌 P3 P4 P5 의 최신 리뷰가<br/>같은 head 에서 정족수 SOUND 인가"}
    C9 -->|"예"| DONE(["DONE<br/>트랙을 done 으로 표시"])

    C1 -->|"아니오"| NOT
    C2 -->|"아니오"| NOT
    C3 -->|"아니오"| NOT
    C4 -->|"아니오"| NOT
    C5 -->|"아니오"| NOT
    C6 -->|"아니오"| NOT
    C7 -->|"아니오"| NOT
    C8 -->|"아니오"| NOT
    C9 -->|"아니오"| NOT
    NOT(["완료 아님<br/>route 가 다음 ACTION 이나 STOP 을 냄"])
```

6번의 `phase_done` 은 단계마다 기준이 다르다.

| 단계 | 정책 리비전 | 옛 리비전 |
|---|---|---|
| P2 | logic 과 ui 가 pass 이고 최신 P2 gate 가 GREEN 이다. 대조 표지가 있으면 `ac_check`, ac-trace 리뷰, RED 확인 기록이 더 필요하다. | 같다. |
| P3 | pass 이고 `policy_converged` 이며 정족수 리뷰가 있다. skip 이면 트랙의 `visual_exempt` 가 True 여야 한다. | pass 이고 수렴했으며 리뷰가 있다. 수렴은 clean_streak 가 2 이상이거나, 1라운드를 넘기고 최근 사이클의 high 가 0 인 경우다. |
| P4 | pass 이고 `policy_converged` 이며 리뷰가 있다. | pass 이고 리뷰가 있다. |
| P5 | P3 과 같은 꼴이다. | P3 과 같은 꼴이며 최소 2라운드가 필요하다. |
| P6 | skip 이면 counts 가 0 과 0 이고, 아니면 pass 다. | 같다. |

수용조건 대조에는 시험 지문(`tests_digest`)이 붙는다. 태그를 단 시험 파일과 그 파일이 상대경로로 부르는 시험 폴더 도우미의 지문이다. 대조 리뷰가 SOUND 를 낸 뒤 이 지문이 바뀌면 route 와 완료 판정이 P2 를 끝난 것으로 보지 않는다. 이때는 `ac_trace.py delta` 로 바뀐 항목을 골라 대조 리뷰를 다시 받는다. 정본은 [`ac-trace.md`](../skills/_shared/ac-trace.md) 다.

`policy_converged` 는 지금 진행 중인 검증의 라운드 수가 최소 라운드 이상이고 마지막 라운드가 깨끗하다는 뜻이다. 깨끗하다는 것은 HIGH 가 0 이고 검증자 수가 정족수 이상이라는 말이다. 최소 라운드는 1라운드 종료 표지(`close_rule`)가 있으면 1, 없으면 2다.

### 새 P2 게이트가 이전 통과를 지우는 규칙

새 head 에서 P2 gate 를 GREEN 으로 기록하면 P3 에서 P6 까지의 통과가 무효가 된다. P3 에서 P5 의 pass 는 unknown 으로 돌아가고 `clean_streak` 와 `round` 가 지워진다. P6 의 pass 와 skip 도 unknown 이 되고, counts 는 null 로 돌아간다. 정책 리비전에서는 이미 마친 단계의 `round_from` 이 지금의 사이클 수로 옮겨 간다. 도는 중인 검증은 라운드를 이어서 센다. 앞 head 에서 검증이 시작된 적이 있으면 `loops.verify` 가 1 늘고, 이 값이 사람이 마지막으로 확인한 값(`loops.acked`)보다 3을 넘게 앞서면 라우터가 STOP 한다. 새 head 게이트가 라운드를 지워도 수정과 검증의 반복이 끝없이 이어지지 않게 막는 브레이크다.

예외는 둘이다.

- `--carry-p3`: 앞 head 와 새 head 사이에 바뀐 파일이 모두 «화면과 무관한 경로» 허용 목록 안에 있고, 앞 head 의 P3 가 완료돼 정족수 리뷰가 있으면 P3 리뷰를 새 head 로 옮겨 적는다. 허용 목록은 `layout` 설정에서 만들고 파일 수 상한은 400개다. P4 와 P5 는 다시 돌려야 한다.
- `--triage-fix`: 정책 리비전의 마무리 정리에서 나온 수정 커밋에 쓴다. P3 에서 P6 의 통과를 유지하고 봉인 기록을 남긴다.

## 5. 검증 모델

P3, P4, P5 와 P6 의 재검증은 같은 방식으로 판정한다. 서로 격리된 검증자 여러 명이 각자 판정하고 다수결로 확정한다. 검증자는 남의 표를 보지 않고, 불확실하면 결함으로 본다. 근거는 `파일:라인` 이나 관측으로만 대고, 자기 평가는 하지 않는다. 제안은 판정표 밖의 «제안(검증 결과 아님)» 에만 적는다. 개발 루프에서는 Codex 에게 추가 자문을 구하지 않는다. 다만 Codex 로 개발 루프를 운영할 때는 정족수에 드는 검증자를 각각 격리 실행하고, 실제 검증자 ID 와 작업자 ID 를 진행판에 기록한다.

```mermaid
flowchart TD
    R["라운드 N 판정<br/>격리 검증자 2명이 각자 판정"] --> H{"HIGH 가 나왔나"}
    H -->|"없음"| MIN{"N 이 최소 라운드 이상인가<br/>1라운드 종료 표지가 있으면 1, 없으면 2"}
    MIN -->|"예"| FINISH["단계 종료"]
    MIN -->|"아니오"| NEXT["다음 라운드"]
    H -->|"있음, N 이 3 미만"| FIX["HIGH 만 고친다"]
    FIX --> NEXT
    NEXT --> R
    H -->|"있음, N 이 3"| STOP3(["STOP<br/>원인 분석 격리 에이전트 1명"])
    STOP3 --> POL{"정책 충돌인가"}
    POL -->|"예"| ASK["add-block 으로 사용자에게 질문<br/>resolve-block 으로 답 기록<br/>ack-analysis --policy-conflict yes"]
    POL -->|"아니오"| ACKN["ack-analysis --policy-conflict no"]
    ASK --> NEXT
    ACKN --> NEXT
    H -->|"있음, N 이 4"| STOP4(["STOP<br/>사용자에게 보고<br/>5라운드는 명령과 validate 가 거부"])

    FINISH --> ALL{"P3 P4 P5 를 모두 마쳤나"}
    ALL -->|"예"| TRI["마무리 정리<br/>마지막 라운드의 MED 와 LOW 항목마다<br/>영향, 난이도, 시간을 H M L 로 매김<br/>H 는 3, M 은 2, L 은 1 로 더함"]
    TRI -->|"합이 3 에서 4"| FIXED["고친다, fixed"]
    TRI -->|"합이 5 에서 9"| REPORTED["보고한다, reported<br/>완료 보고와 PR 본문에 실림"]
    FIXED --> SEAL["gate --triage-fix 로 봉인<br/>P3 에서 P5 는 다시 돌리지 않음"]
```

이 흐름은 검증 정책 리비전의 규칙이다. 옛 리비전은 HIGH 만 고치고 MED 와 LOW 는 `add-deferred` 로 미룬다. 무발견이 2라운드 연속이거나 라운드 상한(P3 는 1라운드, P5 는 2라운드 이상)에서 최근 HIGH 가 0 이면 수렴한 것으로 본다. 같은 루프가 3라운드를 넘으면 STOP 한다.

예외도 있다. P5 가 확정한 GAP 가운데 HIGH 만 P6 가 닫고, MED·LOW GAP 은 마무리 정리로 간다(옛 리비전은 `add-deferred`). 드물고 되돌릴 수 있다고 판정한 RARE 는 P6 대상이 아니다. P6 재검증이 새로 찾은 결함은 HIGH 만 고친다. 같은 근본 원인이 다시 나오면 재설계한 뒤 그 원인의 LOW 를 미룬다.

심각도는 HIGH, MED, LOW 셋이고 정본은 [검증자 정의](../agents/isolated-adversarial-verifier.md)다. HIGH 는 아래 둘 가운데 하나다. 조건이 하나의 경우에서만 생긴다는 이유로 등급을 내리지 않는다.

- 요구나 시안대로 되어 있지 않다. 사용자가 콕 집은 요청, 승인 스펙의 수용조건(모든 기능에 걸리는 공통 수용조건 포함), 신고에 적힌 기대 결과, 승인 시안 가운데 하나라도 지켜지지 않은 경우다.
- 기능을 정해진 순서대로 끝까지 진행할 때 그대로 동작하지 않는다. 앱이 꺼지거나, 누르거나 입력할 수 없거나, 저장과 복구가 안 되거나, 다음 단계로 넘어가지 못하는 경우가 여기에 든다.

그 밖은 MED 나 LOW 다. MED 는 정보의 뜻, 작업 상태, 조작, 저장, 복구 결과 가운데 하나가 잘못되는 결함이다. LOW 는 가벼운 표현·조작 결함과, 앱의 결과를 바꾸지 않는 주석·문서·진단 정보의 사실 불일치다. 실행 중 결함이 LOW 가 되려면 정의에 적힌 다섯 조건을 모두 채워야 한다. 컴파일, analyze, lint, 시험 실패는 심각도로 세지 않고 게이트 빨강으로 처리한다.

사용자가 콕 집어 요청한 것이 반영되지 않았다는 지적은 HIGH 이며, 본 세션이 ⛔BLOCK 으로 사용자에게 올린다.

`visual-verify` 는 blocker 와 major 를 HIGH, minor 를 MED, nit 를 LOW 로 옮긴다. P1 계획 검증에서는 계획대로 구현하면 깨지거나 결정과 다르게 동작하는 것, 없는 이름이나 경로를 가리키는 것이 HIGH 이고, 표기와 줄번호와 중복은 MED 나 LOW 다.

검증자 수는 진행 방식과 리비전 종류에 따라 다르다.

| 대상 | 인원 | 라운드 | 고치는 범위 |
|---|---|---|---|
| develop-lite | 1명. 공용 코드(`<core_root>`, `<design_system_root>`, `<app_root>`)나 두 기능 이상이 import 하는 파일이 바뀌면 2명 | 1라운드. HIGH 가 나오면 고친 뒤 한 번 더 보고, 그래도 HIGH 면 사용자에게 보고한다. | HIGH 만. MED 와 LOW 는 PR 요청 카드에 남기고, 마무리 정리는 없다. |
| 검증 정책 리비전 | 라운드마다 2명. 동수면 결함으로 보므로 한 명만 결함을 짚어도 결함이다. | 최대 4라운드. 3라운드 HIGH 는 원인 분석, 4라운드 HIGH 는 사용자 보고 | HIGH 는 라운드 중에, MED 와 LOW 는 마무리 정리에서 |
| 옛 리비전 | 3명 | 3라운드를 넘기면 STOP | HIGH 만. MED 와 LOW 는 `add-deferred` |

`set-review-min` 으로 리비전마다 정족수를 2나 3으로 바꿀 수 있다. 교차 검증은 Opus 와 Sonnet 을 한 명 이상씩 섞는다. 수용조건 대조 리뷰는 구현 코드를 보지 않는 격리 검증자 1명이 맡는다. `visual-verify` 에서는 격리 검증자의 과반 또는 동수가 같은 판정이면 확정(confirmed)으로 본다. 기계 비교표와 본 세션의 판단은 근거로만 쓰고 표로 세지 않는다.

검증자는 두 종류이고 쥔 권한이 다르다.

| 항목 | isolated-adversarial-verifier | runtime-qa-verifier |
|---|---|---|
| 하는 일 | 코드, 문서, 캡처를 적대적으로 독립 판정한다. | 시뮬레이터 실빌드의 조작 증거(`result.json`, 캡처, 로그 경고)를 읽어 판정한다. 스폰 프롬프트가 «기기 직접» 으로 표시한 행만 직접 구동한다. |
| 도구 | 읽기 전용(Read, Grep, Glob). Bash 가 없어서 경로는 스킬이 `dlp paths` 로 풀어 준다. | `disallowedTools` 로 Edit, Write, NotebookEdit, Skill 이 막혀 있다. Bash, Read, ToolSearch, MCP 는 열려 있다. |
| 모델 | 호출할 때 지정한다. 교차 짝은 Opus 와 Sonnet 이다. | Sonnet, effort high |
| 금지 | 남의 표 보기, 범위 확장, 자기 평가 | 코드와 git 상태 변경(Bash 로도), 다른 검증자의 결과 보기와 묻기, 범위 확장, 파괴적 시나리오 실행, 기기 상태를 «기본값» 으로 추측해 되돌리기 |
| 운용 | 정족수만큼 한 메시지에서 병렬로 띄운다. | 한 명씩 차례로 띄운다. 기기는 하나이고, 사이마다 메인이 앱을 지우고 다시 설치한다. |
| 기기 | 만지지 않는다. | marionette(`ValueKey` `qa_*`), ios-simulator, dart MCP 순으로 쓴다. 강제 종료와 백그라운드 전환은 `simctl` 이나 `axe` 로 한다. 시작할 때 글자 크기와 외관 모드를 읽어 두고, 바꿨다면 읽어 둔 값 그대로 되돌린다. |

파괴적 시나리오는 계정 삭제나 결제 최종 제출처럼 되돌릴 수 없는 서버 동작이다. 시뮬레이터에서는 그 직전까지만 가고 «위젯/cubit 테스트로 대체» 라고 표기한다.

## 6. 시각 검증 사슬

시각 검증은 Figma 시안을 위젯 단위의 계약으로 바꾸고, 그 계약을 기준으로 시뮬레이터 캡처를 비교하는 사슬이다. P1 에서 ROI 계약이 승인과 함께 동결되고, P3 가 그 계약대로 캡처를 대조한다.

```mermaid
flowchart TD
    FIG["Figma 파일"] -->|"figma-sync extract_doc"| EXT["private 폴더의 화면별<br/>png, tree.json, texts.json"]
    EXT -->|"tree_flatten.py"| FLAT["노드별 실측 표<br/>프레임 기준 좌표"]
    EXT --> P1["P1 feature-plan<br/>roi-screen-author 가 화면별로 분해"]
    FLAT --> P1
    P1 --> ROIS["rois.json ROI 계약<br/>커밋, P1 승인에서 지문과 함께 동결"]

    ROIS --> CAP["P3 시뮬레이터 캡처<br/>qa_build_cmd 로 설치, simctl launch,<br/>tool.sim_drive 또는 MCP 로 조작"]
    CAP -->|"screenshot 은 논리 좌표 곱하기 device.scale"| CMP
    CAP -->|"ui_describe_all, 논리 좌표 JSON"| CMP
    ROIS --> CMP["widget_roi_compare.py<br/>overview.png, roi 크롭, roi_compare.json"]
    EXT --> CMP
    CMP -->|"blocker 키가 화면에 안 보임<br/>exit 2, PREFLIGHT FAIL"| BACK["P2 로 반려"]
    CAP --> ALIGN["align_crop_diff.py<br/>정렬 후 잔차 핫스팟 크롭<br/>rois.json 에 없는 영역만 보충"]
    EXT --> ALIGN

    CMP --> VER["격리 검증자 정족수만큼 병렬<br/>위젯별 JSON 판정"]
    ALIGN --> VER
    VER --> MERGE["종합자가 ROI, kind, 대상 기준으로 병합<br/>격리 검증자 표만 세어 agree_count 계산<br/>과반 또는 동수면 confirmed"]
    MERGE --> FIX["박스 주석, diff 문서 작성<br/>confirmed HIGH 만 수정<br/>게이트 통과 후 재검증"]
    FIX --> PASS{"confirmed HIGH 가 0 인가"}
    PASS -->|"예"| OK["P3 통과"]
    PASS -->|"아니오"| CAP
```

도구마다 입력과 출력이 정해져 있다.

| 도구 | 입력 | 출력 |
|---|---|---|
| `figma_sync.dart --slug S` | `<figma_config_dir>/figma-snapshot-S.json`(role map), `FIGMA_TOKEN`, 파일 키 | 스냅샷 `S.json`, 해시 `S.tokens.fnv1a`, `<design_system_root>/generated/S_tokens.dart`. 노드를 못 풀면 fail-closed 로 종료 코드 2를 낸다. |
| `figma_sync.dart --regen-dart-only` | 저장된 스냅샷 `S.json` | generated Dart 와 해시 |
| `extract_doc.dart --url, --node, --page` | Figma 노드 | `<private>/<slug>/` 나 `--out` 아래의 `*.png`, `*.tree.json`, `*.md`, `README`, `.extraction-log.json`. 토큰이 없으면 종료 코드 1 |
| `sync_icons.dart --frame=<id>` | 아이콘 프레임, `--skip`, `--adopt`, `--multicolor-prefix` | `assets/icons/**`, `icons.manifest.json`, `<design_system_root>/app_icons.dart`. 충돌이나 export 실패는 종료 코드 2 |
| `export_supplemental_icon.py` | `--file`, `--node`, `--name`, `--multicolor` | SVG 하나, manifest 항목, `AppIcons` 항목. 기존 항목은 보존한다. |
| `figma_dump.py <node>` | Figma 노드 | cwd 에 `<prefix>.raw.json`, `.texts.txt`, 경우에 따라 `.tree.txt` |
| `tree_flatten.py <tree.json>` | `extract_doc` 의 `tree.json`, `--device-width`, `--min-w` | 노드별 프레임 기준 실측 표(stdout) |
| `widget_roi_compare.py` | `--figma-png`, `--sim-png`, `--map rois.json`, 선택으로 `--figma-tree`, `--sim-describe`, `--sim-width`, `--design-width`, `--out` | `overview.png`, `roi_<id>.png`, `roi_<id>_band.png`, `roi_compare.json`. blocker 키가 없으면 종료 코드 2 |
| `align_crop_diff.py <figma.png> <sim.png>` | 두 PNG, `--sim-width`, `--out` | 정렬 메타(NCC)와 잔차 핫스팟 크롭 |

`figma-sync` 의 도구는 루트를 `--root`, `DLP_ROOT`, cwd 위의 `.dlp/config.json`, cwd 위의 Flutter 앱(`pubspec.yaml` 과 `lib/`) 순으로 찾고, 못 찾으면 종료 코드 64 를 낸다. 토큰은 스킬의 `.env` 에서, 없으면 환경변수에서 읽는다. 토큰이 없으면 멈추고 사람에게 요청하며 손으로 값을 근사하지 않는다. 스냅샷의 `fetchedAt` 이 디자인 시스템 갱신일보다 낡았으면 재동기화가 먼저다. role map 초안은 사람이 검토하고, `--adopt` 는 사람이 정본을 정했을 때만 쓴다.

판정 규칙을 정리한다. 사용자가 명시한 요청이 구현에 반영되지 않았으면 PREFLIGHT FAIL 이고, 결정 페이지로 올려 답이 올 때까지 진행하지 않는다. 검증 정책 리비전은 최근 라운드의 confirmed HIGH 가 0 이면 P3 가 끝나고, 3라운드에도 남으면 멈추고 원인을 분석한다. 아이콘이 Figma 벡터로 있으면 해당 항목을 staging 으로 강등할 수 없고, 사용자가 명시 요청한 항목도 강등할 수 없다.

`designer-handoff-report` 는 같은 도구로 화면을 다시 캡처해 디자이너용 리포트를 만든다. 작은 기기와 큰 기기의 캡처, Figma 프레임을 같은 화면과 상태끼리 세 열 표로 붙이고 관찰 한 줄을 덧붙이며, 합격이나 불합격은 판정하지 않는다. Figma 프레임은 파일명이 아니라 화면의 내용으로 맞춘다. 맞추지 못하면 N/A 로 표시한다. 배너가 박힌 캡처는 쓰지 않고, 코드와 git 은 건드리지 않으며, 이미지와 리포트는 커밋하지 않는다. 리포트는 `<private>/handoff/<날짜>/handoff-report.md` 에 쓴다.

## 7. 묶음 실행(develop-batch)

`develop-batch` 는 루프 여러 바퀴를 회차 하나로 묶는다. 참여자는 셋이다. 오케스트레이터는 사람과 대화하며 진행판, 게이트, 기기, 머지, 보고를 맡는 메인 세션이다. 워커는 Orca 가 띄우는 에이전트이고 묶음 하나를 자기 워크트리에서 작업한다. 사람은 승인과 질문 답을 맡는다. 파동은 한 단계를 맡은 워커들을 한꺼번에 띄우는 단위이며, 회차마다 파동은 하나이고 단계도 하나다.

```mermaid
sequenceDiagram
    actor H as 사람
    participant O as 오케스트레이터
    participant W as 워커

    Note over H,W: 0 준비
    H->>O: 회차 계획 승인
    O->>O: round.json 작성, 형제 워크트리 생성, 진행판 트랙을 active 와 P1 wip 로, Orca Run 생성

    Note over H,W: P1 파동
    O->>W: wave open 뒤 worker-start, spec 파일을 건넴
    opt 워커가 질문함
        W-->>O: question, POLICY 이거나 진행을 막는 EXTERNAL
        O->>H: 질문을 올림
        H-->>O: 답
        O->>W: orca orchestration reply
    end
    W-->>O: 결과 JSON, 작업 트리에는 커밋 없이 계획 산출물만 남김
    O->>O: collect 후 wave close, check-p1 과 보호 영역 지문 대조

    Note over H,W: 승인
    O->>H: 결정 페이지 한 장, 묶음 전체의 BLOCK 과 진행 경로 질문
    H-->>O: 답
    O->>O: ac_trace spec 통과 확인, approve-p1, dlp approve

    Note over H,W: 넘김
    O->>O: handover, 계획 승인본 커밋과 base 병합과 push

    Note over H,W: P2 파동
    loop 컴포넌트 범위마다, 커서를 옮기며
        O->>W: wave open --stage P2
        W-->>O: 커밋, 컴포넌트마다 영수증과 검토 원문, 결과 JSON
        O->>O: wave close, 커밋 구간과 영수증 검사 후 커서 이동
    end

    Note over H,W: 게이트
    O->>O: push 후 ci.batch 또는 gate-run, 초록이면 진행판에 gate, set-head, ac_check, P2 pass 기록

    Note over H,W: P3 에서 P5
    O->>O: head 를 동결하고 git archive 스냅숏 위에서 격리 검증자 판정, P5 정독 1라운드를 먼저, 기기는 한 번에 한 묶음

    Note over H,W: P6 파동
    O->>O: p6-gaps 로 열린 GAP 차례 확인
    O->>W: wave open --stage P6
    W-->>O: GAP 마다 수정 커밋과 회귀 시험, 결과 JSON
    O->>O: wave close, push, 게이트, 진행판 기록, 이어서 P3 에서 P5 재통과

    Note over H,W: P7 과 정리
    O->>H: 묶음마다 PR 을 열고 머지 순서대로 머지, 머지마다 배포 여부 질문
    O->>O: 8 정리, 진행판 PR, 보고서, 워커 정산, 내가 만든 워크트리만 제거
```

파동을 열고 닫을 때 `round.py` 가 검사하는 내용을 여섯 줄로 줄이면 이렇다.

- open 은 회차 명세(경로 규칙, 겹침, 의존 순환, 보호 브랜치)와 하네스 판 해시가 맞는지 먼저 본다.
- open 은 단계별 선행 조건을 본다. P1 은 HEAD 가 기준 커밋과 같아야 한다. P2 와 P6 은 넘김이 끝났고, HEAD 가 커서와 같고, 작업 트리가 깨끗하고, 원격이 HEAD 와 같고, 의존하는 묶음의 머지 커밋이 HEAD 에 들어 있어야 한다.
- open 은 진행판이 `validate` 와 `render --check` 를 통과하는지, 트랙의 리비전과 브랜치와 기능이 명세와 같은지, `route` 가 그 브랜치에서 `feature-plan`, `feature-implement`, `feature-gap-fix` 중 맞는 스킬을 내는지 본다. 그리고 보호 영역(회차 트리, 메인 레포, 파동 묶음의 진행판 기록)의 지문을 뜬다.
- close 는 결과 JSON 이 약속한 계약을 지켰는지 본다. P2 에서는 모든 커밋의 경로가 자기 소유 경로, 공용 경로, 영수증 자리 안에 있어야 하고, 승인 산출물과 진행판은 바뀌지 않아야 하며, 영수증이 컴포넌트 목록과 일치해야 한다.
- close 는 P6 에서 GAP 마다 회귀 시험 커밋이 있는지, 결과의 GAP 목록이 열린 GAP 과 정확히 같은지 본다.
- close 는 마지막으로 열 때 뜬 지문이 끊김 없이 지금까지 이어지는지 대조한다. 통과하면 파동을 받아들인 것으로 기록하고 커서를 옮긴다.

오케스트레이터와 워커는 파일로 소통한다.

| 파일 | 쓰는 쪽 | 읽는 쪽 |
|---|---|---|
| `round.json` 회차 명세와 `guard.json` 보호 영역 지문 | `round.py` | `round.py`, `usage_report.py` |
| `spec-<묶음>-<단계>-<워커>.md` | 오케스트레이터 | `round.py` 의 dispatch 검사, 워커 |
| `result-<묶음>-<단계>-<워커>.json` | 워커. 묶음 트리의 `<private>/dev-batch-results/` 에 쓰고 `collect` 가 회차 폴더로 복사한다. | `round.py collect` |
| 공동 계약 사본 | `round.py deliver` 가 묶음 트리의 `<private>/dev-batch-inputs/` 에 놓는다. | 워커(읽기 전용), preflight 의 해시 대조 |
| 영수증과 검토 원문 | 워커. 묶음 브랜치에 커밋한다. | `wave close`(P2) |
| 진행판 `state.json` 과 `status.md` | 오케스트레이터만. `env.sh` 의 `dlp` 함수가 `round.py ledger-write` 를 거쳐 `dlp.py` 를 부른다. | `dlp.py`, `round.py` |
| `spec-diff-<묶음>.md` | 오케스트레이터 | `pr` 스킬(P7) |

사람이 개입하는 지점은 여섯 곳이다.

- 0단계의 회차 계획 승인
- P1 중 워커가 올린 질문과, P1 뒤 결정 페이지 한 장의 승인
- 넘김이나 재넘김 병합이 충돌하거나 승인본을 바꾸는 병합이 필요할 때
- 거둔 구현 파동의 남은 커밋을 쓸지 버릴지
- 검증과 수정 반복 브레이크(3회 초과 STOP)의 `ack-loops` 와, 같은 GAP 이 세 번 안 닫혔을 때의 에스컬레이션
- 워커가 유실됐을 때 재시작 여부, 그리고 P7 의 머지마다 묻는 배포 여부

곁가지 길도 있다. 같은 묶음으로 P1 파동을 다시 여는 재계획, 일부 묶음만 닫는 `wave close --bundles`, P2 도중에 base 를 다시 받는 `rehandover`, 거둔 파동의 커밋을 받는 `p2-adopt`, 유실된 워커의 작업을 보관하는 `interrupted-save` 가 있다.

## 8. 병렬로 돌리는 곳과 격리하는 곳

이 묶음에는 에이전트를 여러 명 동시에 띄우는 자리와, 일부러 한 번에 하나만 돌리는 자리가 있다. 동시에 띄우는 쪽은 화면, 검증 항목, 묶음처럼 나눠 맡길 수 있는 일이고, 한 번에 하나만 돌리는 쪽은 기기나 작업 트리처럼 하나뿐인 자원을 쓰는 일이다. 이 절은 두 쪽의 경계를 먼저 보이고, 각 에이전트를 무엇으로부터 떼어 놓았는지를 이어서 정리한다.

### 병렬 지도

```mermaid
flowchart LR
    subgraph PAR["한 메시지로 동시에 띄우는 곳"]
        A1["P1 화면 작업자 roi-screen-author<br/>논리 화면마다 1명<br/>묶음 워커 안에서는 셋까지"]
        A2["단계 검증자 isolated-adversarial-verifier<br/>정족수만큼, 검증 정책 리비전 2명<br/>P1 계획 검증, P3, P5 정독, P6 재검증"]
        A3["PR 체크리스트 검증<br/>항목 수만큼 격리 검증자"]
        A4["develop-batch 파동<br/>develop-batch-worker<br/>P1, P2, P6 워커 셋까지"]
        A5["서로 다른 브랜치의 기능<br/>브랜치마다 active 트랙 1개"]
    end
    subgraph SER["한 번에 하나씩 하는 곳"]
        B1["P4 runtime-qa-verifier<br/>한 명씩 차례로<br/>라운드 사이에 앱 상태를 지움"]
        B2["기기를 쓰는 단계<br/>P3, P4, P5 기기 레인 순서<br/>묶음 사이에서도 직렬"]
        B3["PR 변이 실증<br/>메인이 테스트 파일 하나씩"]
        B4["파동은 한 번에 하나<br/>P2 게이트는 ci.batch 큐, 없으면 직렬"]
        B5["P7 머지<br/>회차의 머지 순서대로"]
    end
    A2 -->|"판정표를 모아 다수결"| MERGE["본 세션이 병합"]
    A3 -->|"변이 제안"| B3
    A4 -->|"결과 파일"| B4
    B1 --> MERGE
```

«한 메시지로 동시에 띄우는 곳» 묶음은 Agent 호출 여러 개를 한 메시지에 넣어 한꺼번에 시작한다. «한 번에 하나씩 하는 곳» 묶음은 앞의 결과가 끝나야 다음이 시작된다. 화살표는 병렬로 나온 결과가 직렬 지점으로 모이는 길이다. 검증자의 판정표는 본 세션이 병합하고, PR 체크리스트의 변이 제안은 본 세션이 한 건씩 실증하며, 워커의 결과 파일은 파동 하나씩 받아 닫는다.

동시에 띄우는 쪽에는 도식에 담지 못한 사정이 몇 가지 있다.

- 화면 작업자(`roi-screen-author`)는 논리 화면이 셋 이상일 때 P1 담당인 `plan-lead` 가 화면마다 한 명씩 한 메시지로 띄운다. `plan-lead` 는 돌아온 조각을 합치며 판정해 `rois.json` 을 혼자 쓴다. `develop-batch` 에서는 워커가 같은 방법으로 띄우고, 화면 작업자는 워커마다 동시에 셋까지다.
- 단계 검증자는 P1 계획 검증, P3, P5 정독, P6 재검증에서 본 세션이 정족수만큼 한 메시지에 띄운다. 인원은 5절의 표를 따른다.
- PR 체크리스트는 게이트가 초록이 된 뒤에 읽기 전용 격리 검증자를 항목 수만큼 한 메시지에 넣어 돌린다. 한 번에 하나씩 부르면 직렬이 되어 느리다. 이 검증자는 변이를 직접 하지 않고 제안만 돌려준다.
- `develop-batch` 에서 구현 워커는 동시에 셋까지이고, 여러 묶음은 한 셸 명령에서 함께 띄운다. 검증자도 동시에 셋까지이며 Dart MCP 를 쓰지 않는다. 워크트리 여럿을 언어 서버가 동시에 분석하면 기계 부하가 크게 오르기 때문이다.
- 서로 다른 기능은 브랜치가 다르면 병렬로 돈다. 한 브랜치에는 active 트랙이 하나뿐이어서(`validate` 의 I-B 검사) 같은 브랜치의 기능은 직렬이다.
- 판정이 없는 일반 에이전트(P3 상태별 캡처, analyze 지적 수정, 자료 모으기)는 model `sonnet`, effort `medium` 으로 띄운다. 값을 주지 않으면 부모의 Opus high 를 물려받아, 캡처만 하는 에이전트가 필요 이상으로 오래 돈다.

직렬로 두는 곳은 이유가 저마다 다르다.

P4 검증자는 한 명씩 차례로 띄운다. 기기가 하나이기 때문이다. 검증자마다 기기를 하나씩 주면 그 수만큼 CoreSimulator, 앱 프로세스, Dart VM 이 동시에 떠서 기계가 멈춘다. 반대로 여럿이 기기 하나를 동시에 조작하면 서로의 앱 상태를 건드려서 그 라운드 전체가 무효가 된다. 그래서 규칙은 «기기 하나, 한 번에 한 명, 사이에 상태를 지운다» 이고, 라운드 사이에 앱 상태를 지우는 일은 본 세션이 한다. 시뮬레이터를 여러 대 띄워 병렬로 돌리지 않는다.

기기를 쓰는 단계(P3, P4, P5 기기 레인)는 `develop-batch` 에서 묶음 사이에서도 직렬이다. 한 묶음 안에서는 P3, P4, P5 기기 레인 순서로 가고, 그 묶음이 기기를 다 쓴 뒤에야 다음 묶음이 기기를 잡는다. 시뮬레이터를 여러 대 켜면 메모리가 모자라고 남의 설치를 덮어쓰기 때문이다. P5 의 기기 레인도 기기를 한 대만 쓴다.

PR 변이 실증은 본 세션이 직렬로 하며, 해당 테스트 파일 하나만 돌린다. 순서는 변이, 그 파일만 실행, RED 확인, 즉시 복원이다. 검증하는 동안에는 게이트를 병렬로 돌리지 않는다. 변이된 트리를 검사하게 되기 때문이다. 푸시된 커밋만 보는 원격 게이트는 안전하다. 전량 테스트를 돌리지 않는 이유는 한 건을 확인하는 데 시간이 너무 오래 걸리기 때문이다.

파동은 한 번에 하나만 연다. P2 게이트는 `ci.batch` 큐가 있으면 큐로 돌리고, 없으면 직렬로 돌린다. P7 머지는 회차의 머지 순서대로 한다.

### 검증 라운드 하나

```mermaid
sequenceDiagram
    participant M as 본 세션
    participant V1 as 검증자 1, Sonnet
    participant V2 as 검증자 2, Opus
    M->>M: dlp paths 로 경로를 풀어 프롬프트에 넣고 대상 head 를 고정
    par 한 메시지에 Agent 호출 두 개
        M->>V1: 대상, 판정 기준, 출력 스키마
    and
        M->>V2: 같은 프롬프트, model opus
    end
    Note over V1,V2: 서로의 결과를 모른다. 읽기 전용이고 자기 산출물은 판정하지 않는다
    V1-->>M: 판정표, 근거는 파일:라인 이나 관측
    V2-->>M: 판정표, 불확실하면 결함
    M->>M: ROI, 종류, 대상 기준으로 병합. 한 명만 결함이라 해도 동수라서 결함
    M->>M: confirmed HIGH 만 고치고 dlp add-cycle 에 심각도별 개수와 검증자 수를 적음
```

본 세션은 `dlp paths` 로 경로를 풀어 프롬프트에 넣고, 검증할 head 를 고정한 뒤에 호출을 띄운다. 검증자에게는 Bash 가 없어서 경로를 스스로 찾지 못하기 때문이다. 짝 중 한 명은 정의대로 Sonnet 이고, 다른 한 명은 Agent 호출에 `model: "opus"` 를 넘겨 띄운다. 교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 두고 모두 같은 모델로 띄우지 않는다.

P4 만 예외다. 도식의 두 호출을 한 메시지에 넣지 않고, `runtime-qa-verifier` 를 정족수만큼 한 명씩 차례로 띄우며 사이마다 앱 상태를 지운다. 기기가 하나이기 때문이다. 차례로 띄워도 독립성은 그대로다. 검증자마다 컨텍스트가 따로이고 서로의 결과를 보지 않으므로, 동시에 시작하는지는 독립성의 조건이 아니다.

### 격리 경계

```mermaid
flowchart TB
    subgraph MAIN["본 세션 또는 오케스트레이터"]
        LEDGER[("진행판<br/>회차 트리에서만 기록")]
        OPS["push, 게이트, 머지, 결정 페이지"]
    end
    subgraph HAND["private 폴더의 stage-handoff, gitignore"]
        IN["in 파일, 사용자 원문 그대로"]
        OUT["out 결과 JSON"]
    end
    subgraph LEADS["단계 담당, 단계마다 새로 띄움"]
        PL["plan-lead, P1"]
        BL["build-lead, P2 와 P6<br/>커밋까지만"]
    end
    subgraph WT["묶음 워크트리, 형제 경로, 회차 base sha 에서 자름"]
        WK["develop-batch-worker<br/>owns 경로에만 쓰고 커밋까지만"]
    end
    subgraph RO["읽기 전용 검증자"]
        IAV["isolated-adversarial-verifier<br/>Read, Grep, Glob 만"]
        RQA["runtime-qa-verifier<br/>Edit, Write 금지"]
    end
    SNAP[["git archive 스냅숏<br/>develop-batch 의 P3 에서 P5, 동결한 head"]]

    MAIN -->|"in 파일 경로"| IN
    IN --> LEADS
    LEADS -->|"결과"| OUT
    OUT --> MAIN
    MAIN -->|"spec 파일, 공동 계약 사본"| WK
    WK -->|"결과 파일, 파동 id 로 대조"| MAIN
    MAIN -->|"정족수만큼 스폰"| RO
    SNAP --> IAV
    RO -->|"판정표"| MAIN
    WK -.->|"env.sh 의 dlp 가 열린 파동 묶음의 기록을 거부"| LEDGER
```

도식에서 본 세션이나 오케스트레이터는 진행판을 쓰고 push, 게이트, 머지를 맡는다. 단계 담당은 본 세션이 쓴 `in` 파일을 읽고 `out` 결과 JSON 을 남기며, 본 세션은 그 결과를 읽어 다음으로 넘어간다. 묶음 워커는 본 세션에서 `spec` 파일과 공동 계약 사본을 받고 결과 파일을 돌려준다. 점선은 워커가 진행판에 쓰려 할 때 막는 경로다. 단계 담당은 기능 하나를 단독으로 돌릴 때만 쓰고, `develop-batch` 에서는 묶음 워커가 그 자리를 맡는다.

격리는 아홉 층으로 나뉜다. 층마다 쓰는 장치와 그 장치가 막는 일을 표로 묶었다.

| 층 | 장치 | 막는 일 |
|---|---|---|
| 문맥 | 단독 실행에서 P1 은 `plan-lead`(Opus, high)가, P2 와 P6 은 `build-lead`(Sonnet, high)가 맡고, 단계마다 새로 띄워 끝나면 닫는다. P6 담당은 P2 담당을 잇지 않는다. 넘기는 파일은 깃에 올라가지 않는 private 폴더의 `stage-handoff/<기능>/` 에 두고, 이름은 `<rev>-<단계>-<번호>-<종류>`(예 `v1-P2-1-in.md`)로 짓는다. 앞 번호는 덮어쓰지 않고, `in` 파일에는 사용자 원문을 요약하지 않고 그대로 옮긴다. | 본 세션의 문맥이 세 단계의 읽기로 커지면 뒤의 모든 호출이 그만큼을 다시 읽는다. 3절에서 든 실측이 그 비용이다. 담당 하나가 세 단계를 이어 맡으면 과부하가 그 담당으로 옮겨 갈 뿐이라 단계마다 새로 띄운다. 본 세션은 사용자와의 대화, 진행판, 검증자 띄우기, push 와 게이트, 머지를 맡는다. |
| 판정 | 검증자는 다른 검증자의 결과를 보지 않고 합의를 흉내 내지 않는다. 자기가 만든 산출물은 판정하지 않으며 대상은 항상 남의 작업이다. 불확실하면 결함이 기본값이다. 모든 판정에 파일:라인이나 관측 사실을 단다. task 프롬프트가 준 기능과 단계만 보고 범위를 스스로 넓히지 않는다. 검증 결과와 제안을 섞지 않는다. | 합의를 흉내 낸 판정, 자기 작업을 스스로 판정하는 일, 범위가 멋대로 넓어진 판정, 제안이 섞인 검증 결과를 막는다. 불확실한 것을 결함으로 보는 것은 놓치는 쪽보다 과검출이 안전하기 때문이다. 개발 루프에서는 Codex 에게 추가 자문을 구하지 않는다. Codex 로 루프를 운영할 때의 검증자는 격리 실행하고 실제 ID 를 남긴다. |
| 권한 | 검증자는 Read, Grep, Glob 만 가진다. Bash 도 없어서 본 세션이 `dlp paths` 로 경로를 풀어 프롬프트에 넣는다. | 작업이 linked worktree 에서 돌면 `isolation: 'worktree'` 가 깨져 변이가 메인 트리에 그대로 떨어진다. 반증을 맡은 에이전트 여럿이 동시에 돌면 서로의 변이를 원본으로 읽고 없는 결함을 신고한다. 이 문제는 실제로 여러 번 재발했다. 파일을 못 고치는 에이전트를 쓰면 이 문제가 구조적으로 사라진다. |
| 작업 공간 | `develop-batch` 의 묶음 하나는 실행 트랙, 리비전, 브랜치, 워크트리를 하나씩 쓴다. 묶음 워크트리는 회차 기준 sha 에서 자르고 형제 경로에 둔다. 워커는 남의 트리를 읽지 않으므로 공동 계약은 소유 묶음이 승인된 뒤 고정하고, `round.py deliver` 가 gitignore 사본으로 넣으며, preflight 가 사본 해시를 고정값과 대조한다. 하네스 판(워커 정의와 단계 스킬)이 같아야 워커를 띄우고, 파동을 열 때와 띄우기 직전에 해시로 확인한다. | 자를 때마다 fetch 하면 묶음마다 base 가 달라지므로 기준 sha 에서 자르고, `add-bundle` 이 HEAD 가 회차 base 와 같은지 확인한다. 레포 안에 워크트리를 중첩하면 메인의 `custom_lint` 가 죽어서 형제 경로에 둔다. 하네스 판이 다르면 워커가 다른 지시를 따르기 때문에 판이 같을 때만 띄운다. |
| 상태 | 진행판은 오케스트레이터만 쓰고, 회차 트리에서만 쓴다. 파동 동안 보호 영역(진행판, 메인 레포)을 동결하고 열 때와 닫을 때 지문을 비교한다. 열린 파동 묶음의 결과는 회차 폴더에만 모으고, 그 묶음을 닫은 뒤에 진행판에 쓴다. `env.sh` 의 `dlp` 는 열린 파동 묶음의 트랙과 브랜치 쓰기를 거부하고 나머지 쓰기는 전후 해시를 기록한다. P2 워커는 커밋까지만 하고, 파동을 닫을 때 원격 브랜치가 열 때 그대로인지 본다. 단독 실행의 `build-lead` 도 커밋까지만 하고 push 와 게이트는 본 세션이 한다. | 진행판은 단일 JSON 이라서 워커 트리마다 사본을 고치면 통합 브랜치에서 충돌하고 한쪽 기록이 조용히 사라진다. 워커가 push, 게이트, 진행판까지 하면 검사받기 전의 커밋이 원격과 진행판에 남는다. |
| 결과 전달 | P2 결과는 파일로 받는다. 디스패치, 결과, 승인은 파동 id 에 묶는다. 승인은 파동을 닫을 때 적은 산출물 지문과 지금 내용이 같을 때만 연결한다. | Orca 의 `worker-read` 가 긴 메시지를 자른다. 거둔 파동의 결과로 닫거나 승인을 연결하면 아무도 검사하지 않은 계획이 승인된다. |
| 시점 | `develop-batch` 의 P3 에서 P5 는 묶음 head 를 동결하고, 그 head 의 full 게이트가 초록이어야 들어간다. 마칠 때까지 그 묶음으로 구현 파동을 열지 않고, 고칠 것은 모아 두었다가 한 번에 붙인다. 검증자에게는 `git archive <HEAD>` 를 푼 고정 스냅숏을 준다. | 움직이는 워크트리를 읽히면 판이 섞인다. P4 가 도는 중에 수정을 붙이면 도는 중인 라운드들이 곧 낡을 head 를 검증하게 된다. |
| 기기 | 기기 하나, 한 번에 한 명, 라운드 사이에 상태를 지운다. 직렬로 두는 이유는 병렬 지도에서 적었다. | 여럿이 기기 하나를 동시에 조작해 서로의 상태를 건드리는 일과, 기기를 여럿 띄워 기계가 멈추는 일을 막는다. |
| 회귀 테스트 | `regression-test-author` 는 수정하는 쪽(`build-lead`, P6 워커 등)이 맡긴다. 결과로 남기는 파일은 테스트 루트 아래뿐이다. 수정 전 코드에서 그 파일 하나를 돌려 빨간 것을 확인하되(red), 컴파일 에러나 찾기 실패로 빨간 것은 RED 로 치지 않는다. `lib/` 는 변이 실증(prove) 때만 잠깐 바꾸고 끝나기 전에 반드시 되돌린다. 커밋, push, checkout, merge, reset, 진행판과 게이트 호출, 시뮬레이터 조작, 다른 워크트리 읽기는 하지 않는다. 첫 명령에서 `git rev-parse --show-toplevel` 로 작업 트리를 확인하고, 다르면 아무것도 하지 않는다. | 엉뚱한 레포에서 `git checkout -- lib/` 를 치면 남의 수정을 지운다. 결함을 고치는 것은 부모의 일이므로 이 에이전트는 결함을 고치지 않는다. |

### 에이전트별 권한

표의 모델, effort, 도구는 에이전트 정의 파일의 frontmatter 값이다.

| 에이전트 | 모델·effort | 쓸 수 있는 도구 | 쓰는 곳과 하지 않는 일 |
|---|---|---|---|
| `plan-lead` | Opus, high | Read, Grep, Glob, Edit, Write, Bash, Agent | P1 산출물을 쓰고 화면 작업자를 띄운다. 진행판, 게이트, push, 결정 페이지, 검증자 띄우기는 하지 않으며 이 일은 본 세션이 맡는다. |
| `build-lead` | Sonnet, high | Read, Grep, Glob, Edit, Write, Bash, Agent | P2 또는 P6 을 맡아 커밋까지만 한다. push 와 게이트는 하지 않는다. |
| `develop-batch-worker` | Opus, high | Read, Grep, Glob, Edit, Write, Bash, Agent | 자기 워크트리 안에서 spec 의 «쓸 수 있는 경로» 에만 쓴다. 그 경로는 P1 에서는 `p1.write`, P2 에서는 `owns`, shared, 영수증 자리다. P2 는 컴포넌트마다 격리 검토 영수증을 남기며 검토자는 Codex 가 아니라 격리 에이전트다. P6 은 확정 GAP 마다 회귀 테스트를 남긴다. 결과 JSON 은 파일로 남긴다. 회차에서는 띄울 때 P1 은 Opus high, P2·P6 은 Sonnet high 를 인자로 준다. |
| `isolated-adversarial-verifier` | Sonnet, xhigh | Read, Grep, Glob | 판정만 한다. 파일을 고치지 않고 Bash 도 없다. |
| `runtime-qa-verifier` | Sonnet, high | Edit, Write, NotebookEdit, Skill 이 막혀 있고 Bash, Read, ToolSearch, MCP 는 열려 있다. | 실빌드 시뮬레이터에서 코드 리뷰와 QA 시나리오를 한 표로 판정한다. P4 와 P5 의 기기 레인에서 쓰며 파일은 고치지 않는다. |
| `roi-screen-author` | Opus, low | Read, Grep, Glob | 논리 화면 하나를 위젯 묶음으로 나눈 조각을 돌려준다. `rois.json` 은 쓰지 않으며, P1 담당이나 워커가 조각을 합쳐 쓴다. |
| `regression-test-author` | Opus, high | Read, Grep, Glob, Edit, Write, Bash | 수정하는 쪽이 맡겨서 회귀 테스트를 쓴다. 쓰는 곳과 하지 않는 일은 격리 경계 표의 회귀 테스트 행에 적었다. |
| `sim-chunk-author` | Sonnet, medium | Read, Grep, Glob, Write | 시나리오 표를 시뮬레이터 조작 chunk(YAML)로 옮긴다. Bash 가 없어서 기기를 조작하지 않는다. |

Edit 와 Write 를 가진 에이전트는 도구만으로는 쓰는 범위가 좁아지지 않는다. 범위는 spec 의 쓸 수 있는 경로나 정의 파일의 금지 문구가 정한다.

### 격리가 막지 못하는 것

다음 다섯은 `develop-batch` 스킬의 «검사가 못 보는 것» 절이 스스로 적어 둔 한계다.

- `check-p1` 과 `check-scope` 는 경로만 보고 작성자를 모른다. 워커 A 가 워커 B 의 허용 경로에 쓰면 둘 다 통과한다.
- 보호 영역 지문은 파동을 열 때와 닫을 때 두 시점만 본다. 그 사이에 바꿨다가 되돌린 것은 잡지 못한다.
- 파동 중 진행판 쓰기는 쓴 사람을 모른다. 워커가 같은 셸 함수로 다른 묶음의 기록을 쓰면 오케스트레이터의 쓰기와 구별하지 못한다. 쓰기 기록인 `guard.json` 을 고쳐 사슬을 맞추는 것까지는 막지 못한다.
- Orca 워커의 셸이 배정된 워크트리에 선다는 사실이 다른 경로 접근을 기술적으로 막지는 않는다. 그 축은 워커 정의의 금지가 맡는다.
- P2 닫기는 커밋 구간의 경로, 영수증 메타데이터, 검토 원문 해시만 본다. 영수증의 내용이 타당한지와 테스트가 수용조건을 다 덮었는지는 사람과 검증자, 그리고 P3 에서 P5 가 본다. P6 닫기는 GAP 마다 커밋과 회귀 테스트 파일이 있는지만 본다. 고친 것이 옳은지는 P5 재감사의 격리 검증자가 본다.

## 9. PR 단계의 두 갈래

`pr` 은 기능 브랜치 PR 을 draft 로 열고, 게이트가 초록인 sha 에서만 draft 를 풀어 머지한다. 순서는 Conventional 커밋, `origin/<base>` 병합, push, `gh pr create --draft`, 게이트 실행, sha 대조, 체크리스트 검증, 본문 작성, draft 해제, 머지다. 체크리스트는 격리 에이전트가 병렬로 검증하고, 메인이 변이 세 가지(동치 리팩터는 GREEN, 그 형태의 결함은 RED, 검사 대상 삭제는 RED)를 직렬로 실증한다. 자동 체크로 표시되는 항목은 이 검증을 모두 통과한 것만이고, 사람이 확인할 항목은 자동 체크하지 않는다.

PR 설정은 `pr.base`, `pr.release_base`, `pr.draft`, `pr.merge_method` 가 정한다. `tools.pr_ready` 가 있으면 sha 확인과 머지를 그 도구가 하고, 없으면 `gh` 로 같은 일을 한다. 인정하는 기준은 둘 다 «이 sha 가 초록이다» 하나뿐이다. 초록이 된 뒤에 원장만 바뀐 경우는 재게이트를 면제하지만, 초록 1회는 필수다.

| 단계 | `tools.pr_ready` 있음 | 없음(기본 절차) |
|---|---|---|
| 3.5 sha 판정 | `<tool> ready <N> --dry-run` | `gh pr view` 의 `headRefOid` 를 커밋 status, `gh pr checks`, 로컬 게이트 sha 와 대조 |
| 7 draft 해제 | `<tool> ready <N>` 만 실행 | head, 초록 sha, 그 사이의 변경 세 줄을 사람에게 보이고 확인을 받는다. 그 뒤 `gh pr ready` 를 실행하고 head 를 다시 확인하며, 바뀌었으면 `--undo` 한다. |
| 머지 | `<tool> merge <N>`. merge 커밋, `expectedHeadOid` 확인, head 브랜치 삭제 | `gh pr merge --<pr.merge_method> --match-head-commit <sha>` 실행. MERGED 를 확인하고 보호 브랜치가 아니면 head 브랜치를 삭제한다. |

사람이 개입하는 지점은 판단 충돌, 라이선스 blocker, 도구가 없을 때의 7단계 sha 확인, 머지 방식이 여럿일 때, 릴리스 base 가 없을 때, 개발 배포 여부다.

## 10. 원본에서 무엇을 떼어 냈나

원본은 한 사내 Flutter 앱의 레포 안에 스킬이 살던 형태였다. 이 저장소로 옮기며 프로젝트에 묶여 있던 부분을 설정 키, 도구 키, 조건부 문장으로 바꿨다.

| 영역 | 원본에 묶였던 것 | 지금의 추상화 |
|---|---|---|
| 루트 | 스크립트 파일 위치를 프로젝트 루트로 삼았다. 스킬이 레포 안에 있어야만 맞았다. | `DLP_ROOT`, `.dlp/config.json` 위치, git 최상위, cwd 순으로 찾는다. |
| 문서 | 원본의 문서 폴더가 상수였다. | `docs_dir` 설정. 옛 레이아웃 폴더가 있으면 그것을 폴백으로 쓴다. |
| 경로 | 원본의 계획서, ROI 계약, 스펙, QA 케이스, 비공개 작업 폴더 경로가 문서에 박혀 있었다. | `dlp paths` 가 돌려주는 자리표시자(`<docs>`, `<specs>`, `<qa_cases>`, `<private>`)로 쓴다. |
| 코드 레이아웃 | 기능 코드, 코어, 앱 조립, 디자인 시스템, 테스트 폴더 경로 | `layout.*` 설정. P3 이어받기의 허용 목록도 여기서 만든다. |
| 게이트 | 원본의 원격 CI 스크립트와 전용 러너 큐 | `ci.remote`. 없으면 `gates` 를 로컬에서 순서대로 돌린다. |
| 보조 스크립트 | PR 준비, 새 기능 스캐폴드, 시뮬레이터 구동, 기기 래퍼, 결정 기록, 워크트리 셋업과 정리 같은 원본의 스크립트 | `tools.*` 선택 도구. 없으면 스킬 문서의 «없으면» 절차를 따른다. |
| 참조 문서 | 원본의 아키텍처 규칙 문서, 레이어 판정표, 의존성 목록, 디자인 시스템 레지스트리 | `refs.*`. 절차 원문과 이해도 문서 형식만 번들 사본을 둔다. |
| 이름 | 원본의 클래스 접두어(디자인 시스템 위젯과 에러 타입) | 역할 이름(«DS 토스트», «DS 토글»)과 `AppError`, `AppErrorKind`. 실제 매핑은 `refs.design_system` 이 맡는다. |
| 기기 | 번들 ID, 실행 플레이버, 기기 모델과 배율이 고정돼 있었다. | `bundle_id`, `qa_build_cmd`, `device.*` 설정 |
| 도메인 | 특정 기능 하나를 «되돌릴 수 없는 동작» 의 예로 삼았다. | «되돌릴 수 없는 서버 동작(계정 삭제, 결제 등)» 이라는 일반 문장 |
| 대조 | 구버전 앱의 절대경로 | `parity_repo`. 없으면 «원본 없음» 으로 판정한다. |
| 상태 머신 | 원장이 없으면 예외로 죽었다. 자체 시험은 레포 안 스크립트를 가정했다. | 빈 원장으로 읽고 첫 뮤테이션이 만든다. 시험은 스킬 폴더 기준이고, CLI 시험에는 임시 폴더를 `DLP_ROOT` 로 준다. |
| figma-sync | 루트를 `CLAUDE.md` 를 찾아 위로 5단계 올라가며 정했고, 제품의 role map 여러 개와 아이콘 프레임 상수가 박혀 있었다. | 루트는 `project_paths.dart` 가 찾는다. role map 은 `figma_config_dir` 로 받고 예시 하나만 둔다. 출력은 `figma_snapshot_dir` 와 `layout.design_system_root`, 아이콘 프레임은 `--frame` 이다. |
| 시각 검증 | 고정 번들 ID, 고정 해상도와 배율, 게이트 스크립트 | `bundle_id`, `device.name`, `device.scale`, `device.design_width`, `ci.remote` 또는 `dlp gates`. 비교 도구에는 `--design-width` 옵션이 생겼다. |
| PR | 대상 브랜치 고정, draft 필수, merge 커밋만 허용, 개인 계정 전환 | `pr.base`, `pr.release_base`, `pr.draft`, `pr.merge_method`. 계정은 `gh auth status` 로 확인만 한다. |
| 묶음 실행 | 진행판 경로 상수, 결과와 입력 폴더, 넓은 뿌리 목록의 제품 문서 폴더, 하네스 파일의 레포 안 위치, 원본의 Orca 래퍼와 게이트 일괄 스크립트 | `dlp paths` 의 값을 쓰고, 결과와 입력은 `<private>/dev-batch-*` 로 옮겼다. 하네스는 스킬 모음의 뿌리(`harness_base`) 기준이다. 기본은 `orca orchestration` 명령이고 선택으로 `tools.orca_batch` 를 쓴다. 게이트 일괄은 `ci.batch`, 없으면 `gate-run` 이다. |
| 기본 브랜치 | 통합 브랜치가 `origin/dev` 로 고정돼 있었다. | `init` 이 `origin/dev`, `origin/HEAD`, `origin/main` 순으로 찾고, 병합 기준의 기본은 회차 base 다. |
| 옮기지 않은 스킬 | 원본의 QA 결함 루프와 배포 보고 스킬을 부르는 문장 | 해당 절을 삭제하거나 «프로젝트에 있으면» 이라는 조건부 문장으로 바꿨다. QA 결함 루프는 뒤에 `qa-loop` 묶음으로 옮겼고, `ac-trace.md` 와 `stage-lead.md` 의 QA 결함 루프 절을 되살렸다. |
| 분석 | 원본의 이벤트 설계 문서와 검증 도구 경로 | `refs.analytics_plan`, `tools.analytics_plan`. 도구가 없으면 항목을 손으로 대조한다. |

## 11. 전제와 한계

붙이기 전에 확인할 전제를 적는다.

- **Flutter BLoC/Cubit 레이어드 구조.** 기능 폴더가 module, model, provider, repository, cubit 과 state, ui 로 나뉘는 구조를 전제로 한다. P1 승인이 State 와 Cubit 의 공개 API 를 동결하고, P2 는 한 층 아래만 채우며, 층 판정표와 예제를 `refs.*` 로 받는다. 시험은 `*_test.dart` 이고 회귀 시험은 `@Tags(['regression'])`, 수용조건 태그는 `[XX-01]` 꼴이다.
- **iOS 시뮬레이터.** 기기 절차는 `xcrun simctl` 과 `axe` 를 쓰는 iOS 시뮬레이터 기준이다. `bundle_id` 와 `device.*` 설정이 필요하고, 브랜치에 시뮬레이터 기기 ID 가 지정돼 있지 않으면 P3 와 P4 는 STOP 한다. Xcode 27 환경의 입력 준비와 함정은 `_shared/sim-input-xcode27.md` 에 있다.
- **P3 와 P4 의 MCP.** `tools.sim_drive` 가 없으면 ios-simulator MCP 와 marionette MCP 로 시뮬레이터를 직접 조작한다. marionette 는 위젯의 `ValueKey` 로 요소를 찾으므로 `qa_*` 키가 소스에 있어야 한다. 키가 없으면 «소스에 키 추가 필요» 로 보고한다.
- **Figma 와 토큰.** P1 은 Figma 링크나 node-id 를 입력으로 받는다. `figma-sync` 는 `FIGMA_TOKEN` 이 있어야 돌고, 없으면 멈춘다.
- **develop-batch 의 Orca.** 워커 파동 전부가 `orca` CLI 에 기대므로 Orca 가 없으면 `develop-batch` 를 쓰지 않는다. 그 밖에 git 원격과 push 권한, 통합 브랜치, gitignore 된 `<private>` 폴더, Claude Code 세션 기록 위치(`usage_report.py` 가 읽는다)가 필요하다.
- **Claude Code 기능.** Skill 툴로 단계 스킬을 호출하고, 에이전트마다 모델과 effort 가 정해져 있다. 결정 페이지는 Artifact 로 발행해 사람의 답을 읽는다. 스킬 본문과 산출물은 한국어 기준이다.

전역 설치는 일부러 막았다. 개발 루프 묶음은 «구현해줘», «QA 리뷰» 처럼 트리거가 넓어서 `~/.claude` 에 두면 Flutter 와 무관한 작업에서도 발동한다. 그래서 묶음을 저장소 루트가 아닌 `flutter-dart/` 아래에 두어 전역 설치기가 훑지 않게 했고, `install.sh --project` 가 쓰려는 프로젝트의 `.claude/` 에만 링크한다. 링크는 이 머신의 절대경로를 가리키므로 `.claude/skills` 를 프로젝트에 커밋할지는 프로젝트가 정한다.
