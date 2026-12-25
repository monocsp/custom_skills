# custom_skills

이 프로젝트는 개인적으로 사용하기 위해 만든 skills들의 모음집이다.

## 목차

### 범용 스킬 — 어디서나 쓴다

| 이름 | 하는 일 | 버전 |
| --- | --- | --- |
| [`custom-skills-guide`](skills/custom-skills-guide/SKILL.md) | 이 레포의 카탈로그·구조·규칙 안내 (메타) | v1.1.0 |
| [`git-commit-pr`](skills/git-commit-pr/SKILL.md) | 커밋 메시지·푸시·PR을 대형 OSS 관행에 맞춰 작성 | v1.0.0 |
| [`humanize-korean`](skills/humanize-korean/SKILL.md) | AI가 쓴 한글의 "AI 티"를 탐지·분류해 자연스럽게 윤문 | v1.5.0 |

### Flutter·Dart 묶음 — 프로젝트에만 붙인다

[`flutter-dart/`](flutter-dart/README.md) 에 Flutter 앱 개발용 스킬과 에이전트를 모았다. 한 사내 Flutter 앱에서 쓰던 판을
가져와 개인 정보와 제품 식별자를 지운 것이다. BLoC/Cubit 레이어드 아키텍처와 iOS 시뮬레이터를 전제로 한다.

| 묶음 | 하는 일 | 상태 |
| --- | --- | --- |
| 개발 루프 (`bundles/dev-loop.txt`) | 기능 하나를 계획, 구현, 시각 검증, 실행 QA, 엣지 감사, 갭 수정, PR 의 7단계로 굴린다 | 프로젝트 설정(`.dlp/config.json`)으로 일반화했다 |
| QA 결함 루프 (`bundles/qa-loop.txt`) | QA 신고 한 건이나 여러 건을 재현, 진단, 수정, 격리 검증, 보고서까지 굴린다 | 원본 레포 구조를 아직 전제한다. [일반화 계획](flutter-dart/docs/QA-GENERALIZE.md) |
| 서버 API 요청 (`bundles/be-api.txt`) | 앱이 목 데이터로 먼저 만든 기능으로 서버에 API 요청 이슈를 만들고, 서버가 준 API 문서를 화면과 대조한다 | 다른 묶음 없이 단독으로 설치할 수 있다 |

전역(`~/.claude`)에는 설치하지 않는다. "구현해줘", "이거 왜 이래" 같은 넓은 트리거가 Flutter 와 무관한 작업에서도
발동하기 때문이다. 쓰려는 프로젝트에만 붙인다.

```bash
bash scripts/install.sh --project ~/work/my-app                    # 개발 루프
bash scripts/install.sh --project ~/work/my-app --bundle qa-loop   # QA 결함 루프(개발 루프 위에 얹는다)
bash scripts/install.sh --project ~/work/my-app --bundle be-api    # 서버 API 요청(단독 설치 가능)
bash scripts/install.sh --project ~/work/my-app --codex            # OpenAI Codex CLI 용 래퍼도 만든다
```

`--codex` 는 `.claude/` 링크를 건 뒤 Codex 가 읽는 자리에 정본을 가리키는 얇은 래퍼를 만든다. 만드는 파일과 한계는
[`docs/INSTALL.md`](docs/INSTALL.md) 에 있다.

개발·QA 흐름과 자동화 위치는 [Flutter·Dart 개발 구조 도식](flutter-dart/README.md#개발-구조-도식)에서 볼 수 있다.
스크립트 실행 예시는 [반복 작업 스크립트](flutter-dart/skills/develop-looping-process/references/workflow-scripts.md)에 있다.

### 에이전트

아래 표는 [`humanize-korean`](skills/humanize-korean/SKILL.md) 파이프라인 소속이다.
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

아래 둘은 특정 스킬에 속하지 않는다.

| 이름 | 역할 |
| --- | --- |
| [`doc-claim-verifier`](agents/doc-claim-verifier.md) | 다 쓴 문서의 사실 문장을 코드와 대조 |
| [`skill-reference-researcher`](agents/skill-reference-researcher.md) | 외부 자료를 찾아 읽고 스킬 개선 제안만 돌려줌 (읽기 전용) |

Flutter 묶음의 에이전트는 [`flutter-dart/README.md`](flutter-dart/README.md#에이전트) 에 있다.

## 구조

```
custom_skills/
├── docs/                   # 사람이 읽는 문서
│   ├── CONVENTIONS.md      # 작성·배치 규칙 (새 스킬 만들기 전 필독)
│   ├── INSTALL.md          # 설치·마이그레이션
│   ├── skill-update-log.*  # 외부 자료를 참고해 고친 기록(.json 원본, .md 표)
│   └── THIRD-PARTY-NOTICES.md  # 참고한 외부 자료의 출처와 라이선스 고지
├── skills/<name>/SKILL.md  # 스킬 본체 (평평하게 — 카테고리 폴더 금지)
│   ├── references/         # 길어지는 상세 규칙
│   └── scripts/            # 결정론적 처리
├── agents/<name>.md        # 서브에이전트 (평평하게)
├── commands/<name>.md      # 슬래시 커맨드
├── flutter-dart/           # Flutter 프로젝트 전용 묶음 (안은 .claude/ 와 같은 꼴, 전역 설치 안 함)
├── bundles/<name>.txt      # install.sh --project 가 프로젝트에 링크할 묶음 목록
└── scripts/                # 설치기와 유지보수 도구
    ├── install.sh          # 레포 → ~/.claude 또는 프로젝트 .claude 심볼릭 링크
    ├── codex_adapter.py    # Codex 용 래퍼 생성 (install.sh --codex 가 부른다)
    ├── check_private.py    # 홈 경로·이메일·발언 인용·비공개 금지어 검사
    ├── selftest_all.sh     # 자기검증 전체 실행과 기대 결과 대조
    ├── skill_smoke.py      # 고친 기록 남기기와 스모크 문항 실행
    └── scrub/              # 원본에서 가져올 때 식별자 치환과 3방향 병합
```

커밋하기 전에는 `python3 scripts/check_private.py` 를 돌린다. 도구별 쓰는 법은 [`docs/INSTALL.md`](docs/INSTALL.md#유지보수-도구) 에 있다.

`skills/` 와 `agents/` 를 평평하게 두는 이유, 폴더를 중첩하면 왜 로드되지 않는지, `flutter-dart/` 만 예외인 이유는
[`docs/CONVENTIONS.md`](docs/CONVENTIONS.md) 참조.

## 설치

```bash
./scripts/install.sh --dry-run   # 무엇을 할지 먼저 확인
./scripts/install.sh             # ~/.claude 로 심볼릭 링크
```

저장소 루트의 [`.installignore`](.installignore) 에 적힌 항목(`humanize-korean` 스킬과 에이전트 두 개)은 전역에 링크하지 않는다.
복사가 아니라 링크라서 이 레포가 항상 원본이다. 자세한 절차와 기존 스킬
마이그레이션은 [`docs/INSTALL.md`](docs/INSTALL.md).
