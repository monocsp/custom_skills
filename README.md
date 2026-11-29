# custom_skills

이 프로젝트는 개인적으로 사용하기 위해 만든 skills들의 모음집이다.

## 목차

### 범용 스킬 — 어디서나 쓴다

| 이름 | 하는 일 | 버전 |
| --- | --- | --- |
| [`custom-skills-guide`](skills/custom-skills-guide/SKILL.md) | 이 레포의 카탈로그·구조·규칙 안내 (메타) | v1.0.0 |
| [`git-commit-pr`](skills/git-commit-pr/SKILL.md) | 커밋 메시지·푸시·PR을 대형 OSS 관행에 맞춰 작성 | v1.0.0 |
| [`humanize-korean`](skills/humanize-korean/SKILL.md) | AI가 쓴 한글의 "AI 티"를 탐지·분류해 자연스럽게 윤문 | v1.5.0 |

### 개발 루프 파이프라인 — Flutter 프로젝트에 붙여 쓴다

기능 하나를 계획, 구현, 시각 검증, 실행 QA, 엣지 감사, 갭 수정, PR 의 7단계로 굴리는 오케스트레이터와
그 구성 스킬이다. 한 사내 Flutter 앱에서 쓰던 판(2026-11-29 기준)을 가져와 프로젝트에 묶인 부분을 설정으로 뺐다.
다음 단계는 LLM 이 추측하지 않고 상태 머신 도구 `dlp.py` 가 순수 함수로 계산한다.

경로, 게이트 명령, 기준 기기, 선택 도구는 프로젝트 루트의 `.dlp/config.json` 에서 읽는다
([스키마](skills/develop-looping-process/references/project-config.md)). 설정이 없으면 기본값으로 돈다.
다만 BLoC/Cubit 레이어드 아키텍처와 iOS 시뮬레이터를 전제로 하므로 Riverpod·GetX 프로젝트에는 맞지 않는다.

전역(`~/.claude`)에는 설치하지 않는다. "구현해줘", "QA 리뷰" 같은 넓은 트리거가 Flutter 와 무관한 작업에서도
발동하기 때문이다. 쓰려는 프로젝트에만 붙인다.

```bash
bash scripts/install.sh --project ~/work/my-app      # my-app/.claude/ 에 묶음 한 벌을 링크
cd ~/work/my-app && python3 .claude/skills/develop-looping-process/scripts/dlp.py paths
```

먼저 읽을 문서:

| 문서 | 내용 |
| --- | --- |
| [구현 도식](docs/DEV-PIPELINE.md) | 구성 지도, 프로젝트에 붙는 방식, 세 진행 방식, 상태 머신, 검증 모델, 묶음 실행 |
| [루프 개관](skills/develop-looping-process/references/loop-overview.md) | 7단계 흐름, STOP 조건, 루프백, 완료 판정 |
| [개발·QA 모델](skills/develop-looping-process/references/dev-and-qa-model.md) | 레이어 규칙, TDD, key-first, 4중 QA 검증, 적대 다수결 |
| [프로젝트 설정](skills/develop-looping-process/references/project-config.md) | `.dlp/config.json` 스키마, 루트 해석 순서, `dlp paths`·`dlp gates` |
| [도구 레퍼런스](skills/develop-looping-process/references/dlp-tool-reference.md) | `dlp.py` 서브커맨드 39개, 불변식, 종료 코드 |
| [7월 분석 기록](skills/develop-looping-process/references/findings-2026-07-30.md) | 옛 판을 계측한 결과와 결함 목록(역사 기록) |

진행 방식은 셋이다.

| 스킬 | 언제 |
| --- | --- |
| [`develop-lite`](skills/develop-lite/SKILL.md) | 결정이 다 나 있는 작은 변경. 진행판 없이 요청 카드 하나와 PR 로 끝낸다 |
| [`develop-looping-process`](skills/develop-looping-process/SKILL.md) | 기능 하나. 라우터가 진행판을 보고 다음 단계를 부른다. P1·P2·P6 은 단계마다 새 담당 에이전트에 맡긴다 |
| [`develop-batch`](skills/develop-batch/SKILL.md) | 기능 여러 개. 회차 하나로 묶어 Orca 워커가 병렬로 계획·구현한다 |

| 단계 | 스킬 | 하는 일 |
| --- | --- | --- |
| P1 | [`feature-plan`](skills/feature-plan/SKILL.md) | Figma 실측, 계획서, ROI 계약, 수용조건, 사람 승인 |
| P2 | [`feature-implement`](skills/feature-implement/SKILL.md) | TDD 로 레이어 구현, 게이트 초록과 수용조건 대조까지 |
| P3 | [`visual-verify`](skills/visual-verify/SKILL.md) | Figma 와 시뮬레이터 캡처를 위젯 단위로 대조 |
| P4 | [`feature-runtime-qa`](skills/feature-runtime-qa/SKILL.md) | 실빌드 시뮬레이터 실행 검증과 코드 리뷰 |
| P5 | [`feature-scenario-audit`](skills/feature-scenario-audit/SKILL.md) | 코드 정독 엣지 감사 |
| P6 | [`feature-gap-fix`](skills/feature-gap-fix/SKILL.md) | 갭 수정, 회귀 테스트, 재검증 |
| P7 | [`pr`](skills/pr/SKILL.md) | draft PR, 게이트 초록 sha 확인, 체크리스트 검증, 머지 |
| 종단 | [`designer-handoff-report`](skills/designer-handoff-report/SKILL.md) | 완성 화면을 작은 기기, 큰 기기, Figma 3열로 붙인 리포트 |
| 보조 | [`figma-sync`](skills/figma-sync/SKILL.md) · [`ga4-instrument`](skills/ga4-instrument/SKILL.md) | Figma 실측과 아이콘 동기화, GA4 계측 |
| 공용 | [`_shared/`](skills/_shared/) | 단계 담당 인수인계, 결정 페이지, 엣지 범위, 수용조건 대조 등 스킬이 함께 읽는 문서(스킬 아님) |

### 에이전트

아래 첫 표는 [`humanize-korean`](skills/humanize-korean/SKILL.md) 파이프라인 소속이다.
Claude Code가 `~/.claude/agents/*.md` 를 평평하게만 인식하므로 스킬 폴더가 아니라
[`agents/`](agents/) 에 둔다 ([이유](docs/CONVENTIONS.md)).

| 이름 | 역할 |
| --- | --- |
| [`ai-tell-detector`](agents/ai-tell-detector.md) | AI 티 구간 탐지 → JSON 리포트 |
| [`korean-style-rewriter`](agents/korean-style-rewriter.md) | 탐지 구간을 수술적으로 윤문 |
| [`naturalness-reviewer`](agents/naturalness-reviewer.md) | 잔존 AI 티 / 과윤문 판정 |
| [`content-fidelity-auditor`](agents/content-fidelity-auditor.md) | 원문 대비 의미 훼손 감사 |
| [`humanize-monolith`](agents/humanize-monolith.md) | 단일 호출 Fast Path 윤문 |
| [`korean-ai-tell-taxonomist`](agents/korean-ai-tell-taxonomist.md) | AI 티 분류 체계 관리 (SSOT) |
| [`taxonomy-gap-analyzer`](agents/taxonomy-gap-analyzer.md) | 본진 분류 ↔ 외부 연구 갭 분석 |
| [`translationese-research-distiller`](agents/translationese-research-distiller.md) | 번역투 학술 보고서 구조화 증류 |
| [`korean-translation-scholar`](agents/korean-translation-scholar.md) | 번역학 인용 계보 큐레이션 |
| [`post-editese-metric-engineer`](agents/post-editese-metric-engineer.md) | post-editese 정량 지표 엔지니어링 |
| [`quick-rules-integrator`](agents/quick-rules-integrator.md) | 슬림 룰북 통합·회귀 검증 |
| [`humanize-web-architect`](agents/humanize-web-architect.md) | 웹 서비스 확장 설계 |

개발 루프 파이프라인의 에이전트 여덟. 검증자 파일에는 바뀌지 않는 행동만 담는다(격리, 자평 금지,
불확실하면 결함, 근거 필수). 단계별 판정 기준은 호출하는 스킬이 소유한다.

| 이름 | 역할 | 권한 |
| --- | --- | --- |
| [`plan-lead`](agents/plan-lead.md) | P1 계획 담당. 단계마다 새로 띄운다 | 계획 산출물 작성. 진행판·push·게이트는 안 한다 |
| [`build-lead`](agents/build-lead.md) | P2 구현·P6 갭 수정 담당 | 자기 브랜치에 커밋까지. 진행판·push 는 안 한다 |
| [`develop-batch-worker`](agents/develop-batch-worker.md) | develop-batch 묶음 하나를 자기 워크트리에서 P1·P2·P6 | 진행판 쓰기 금지 |
| [`roi-screen-author`](agents/roi-screen-author.md) | 화면이 셋 이상일 때 화면 하나의 ROI 조각을 만든다 | 읽기 전용, 결과 JSON 만 돌려준다 |
| [`regression-test-author`](agents/regression-test-author.md) | P6 회귀 테스트 작성 | 테스트 파일만 |
| [`sim-chunk-author`](agents/sim-chunk-author.md) | 시나리오 표를 시뮬레이터 조작 YAML 로 옮긴다(P4·P5) | YAML 만 쓴다, 판정 안 함 |
| [`isolated-adversarial-verifier`](agents/isolated-adversarial-verifier.md) | 다수결 리뷰의 한 표. 판정 기준은 부른 스킬이 준다 | 읽기 전용 |
| [`runtime-qa-verifier`](agents/runtime-qa-verifier.md) | 실빌드 시뮬레이터 구동 검증(P4) | 시뮬레이터·MCP, Edit/Write 차단 |

## 구조

```
custom_skills/
├── docs/                   # 사람이 읽는 문서
│   ├── CONVENTIONS.md      # 작성·배치 규칙 (새 스킬 만들기 전 필독)
│   └── INSTALL.md          # 설치·마이그레이션
├── skills/<name>/SKILL.md  # 스킬 본체 (평평하게 — 카테고리 폴더 금지)
│   ├── references/         # 길어지는 상세 규칙
│   └── scripts/            # 결정론적 처리
├── agents/<name>.md        # 서브에이전트 (평평하게)
├── commands/<name>.md      # 슬래시 커맨드
├── bundles/<name>.txt      # install.sh --project 가 프로젝트에 링크할 묶음 목록
└── scripts/install.sh      # 레포 → ~/.claude 또는 프로젝트 .claude 심볼릭 링크
```

`skills/` 와 `agents/` 를 평평하게 두는 이유, 폴더를 중첩하면 왜 로드되지 않는지는
[`docs/CONVENTIONS.md`](docs/CONVENTIONS.md) 참조.

## 설치

```bash
./scripts/install.sh --dry-run   # 무엇을 할지 먼저 확인
./scripts/install.sh             # ~/.claude 로 심볼릭 링크
```

복사가 아니라 링크라서 이 레포가 항상 원본이다. 자세한 절차와 기존 스킬
마이그레이션은 [`docs/INSTALL.md`](docs/INSTALL.md).
