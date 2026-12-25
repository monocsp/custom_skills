---
name: pr
description: 기능 브랜치 PR 을 draft 로 열고 게이트가 초록인 sha 에서만 draft 를 푼다. 'dev 브랜치에 PR 올리고 머지까지 해줘'. PR 생성(base 인자) — PR 전에 원격 base 를 fetch·merge 해 충돌 해소를 끝내고(정책·판단 충돌은 사람에게 블로킹 질문), **draft PR 을 먼저 열어 링크를 확보한 뒤** 게이트(프로젝트 설정 `ci.remote` 가 있으면 원격 게이트, 없으면 `dlp gates` 를 로컬에서)를 걸고, green 인 sha 에서만 draft 를 해제한다(branch protection 을 못 쓰는 레포에서는 draft 가 유일한 머지 차단 장치). draft 해제·머지는 프로젝트에 `tools.pr_ready` 가 있으면 그 도구로만, 없으면 gh CLI 로 하되 게이트 초록 sha 를 대조해 사람 확인을 받는다. 정형 체크리스트(.github/PULL_REQUEST_TEMPLATE.md 가 있으면) + [QA-POINT] 수집으로 본문 구성, 그리고 체크리스트를 읽기 전용 격리 에이전트 병렬 팬아웃으로 적대 검증해 기계검증 항목은 자동 체크한다. 커밋 본문·PR 산문은 korean-writing 규칙으로 쓰고 최대한 일상어로(내부 약어 AC/Phase/mutation 등은 풀어 씀), 👤 사람확인 항목은 근거를 풀어 써 읽기 쉽게 만든다. 커밋 메시지·PR 본문의 일반 관행은 git-commit-pr 스킬을 따른다.
---

# /pr — 게이트 초록 sha + 격리 에이전트 병렬 검증 기반 PR 생성

> 정책: **대화가 압축된 뒤에는 이 파일을 다시 연다.** 압축 뒤에는 이 파일의 앞부분(약 5,000토큰)만 다시 붙어서 «머지»·«주의» 같은 뒤쪽 절이 빠질 수 있다.
> 명령을 묶고 출력을 줄이는 방법은 [토큰을 아끼는 작업 방식](../_shared/token-thrift.md)을 따른다.

> **경로·도구 규약.** 아래 `<private>`·`<docs>`·`<qa_cases>`·`<test_root>`·`tool.*`·`ci.*`·`pr.*`·`ref.*` 는 하드코딩된 값이 아니라
> **조회 결과**다. 프로젝트마다 다르므로 시작할 때 한 번 묻는다.
>
> ```bash
> SK=<이 스킬 폴더>/..                                   # 스킬 루트(형제 스킬이 여기 있다)
> DLP="$SK/develop-looping-process/scripts/dlp.py"
> python3 "$DLP" paths    # private= docs= qa_cases= layout.test_root= ci.remote= tool.pr_ready= pr.base= … (없는 것은 «(없음)»)
> python3 "$DLP" gates    # 게이트 명령, 한 줄에 하나(순서대로 전부 통과 = GREEN)
> ```
>
> 설정은 프로젝트 루트 `.dlp/config.json`(스키마 = develop-looping-process 의 `references/project-config.md`). 이 스킬이 쓰는 키:
>
> | 키 | 뜻 | 없으면 |
> |---|---|---|
> | `pr.base` | 기능 브랜치 PR 의 base(원본 `dev`) | 원격 기본 브랜치(`gh repo view --json defaultBranchRef -q .defaultBranchRef.name`) |
> | `pr.release_base` | 지금 브랜치가 `pr.base` 일 때 올리는 릴리스 base(원본 `main`) | 릴리스 PR 은 이 스킬이 열지 않는다 — 사람에게 base 를 묻는다 |
> | `pr.draft` | draft 로 먼저 열기(원본 `true`) | `true` |
> | `pr.merge_method` | `merge`·`squash`·`rebase`(원본 `merge` 만 허용) | 레포 설정이 허용하는 방식. 여럿이면 사람에게 묻는다 |
> | `ci.remote` | 원격 게이트 제출 명령(원본은 사내 러너 큐에 제출하는 스크립트) | `dlp gates` 를 로컬에서 순서대로 |
> | `tools.pr_ready` | draft 해제·머지 도구(게이트 초록·gh 계정·머지 방식을 스스로 확인) | `gh pr ready`·`gh pr merge` 를 직접 쓰고, 게이트 초록 sha 대조를 사람에게 확인받는다 |
> | `tools.gate_block_local` | 바뀐 파일에 걸리는 게이트 블록만 로컬에서 고르는 도구 | 3단계 «하네스만 바꾼 PR» 줄을 건너뛴다 |
> | `tools.ci_report` | 게이트 결과를 커밋 status·PR 고정 코멘트로 남기는 도구 | 게이트 결과를 PR 본문 «검증» 절과 커밋 sha 로 남긴다 |
> | `tools.clean_qa_artifacts` | QA·Figma 이미지 정리 스크립트 | 0단계의 가드 grep 만 한다 |
> | `tools.licenses` | 오픈소스 고지 재생성 명령(원본 `make licenses`) | 0.5 단계를 건너뛴다 |
> | `tools.app_map` | 앱 구조 지도 스냅샷 재생성 명령(원본 `make app-map`) | 0.6 단계를 건너뛴다 |
>
> 커밋 메시지 형식·PR 본문의 일반 관행(Conventional Commits·«왜» 를 남기기)은 전역 [`git-commit-pr`](../git-commit-pr/SKILL.md) 스킬을 따른다.
> 이 스킬은 거기에 **게이트·draft·격리 검증** 절차를 더한다. 앱 규칙 문서는 `ref.app_rules`(기본 `AGENTS.md`)다.

> 정책: Actions 자동 실행을 끈 레포(ci.yml 이 workflow_dispatch 수동 전용)를 전제한다.
> **PR 의 품질 증거는 이 스킬이 만든다.** 레포에 필수 GitHub 체크가 있으면 그것도 게이트에 넣는다(`gh pr checks <N>`).
>
> 정책: **기능 브랜치 PR 의 base 는 `pr.base`**. 릴리스 base(`pr.release_base`) 직접 PR 금지. 두 브랜치 직접 push 도 금지다.
> 프로젝트에 push 가드 훅(Claude 세션 Bash 훅 · git pre-push 훅)이 있으면 그것이 막는다. 훅은 클론마다 켜야 하는 경우가 많다
> (`git config core.hooksPath` 로 확인). `pr.base`→`pr.release_base` 는 릴리스 시점 별도 PR.
>
> 정책: **draft 해제와 머지는 `tools.pr_ready` 가 있으면 `python3 <tool.pr_ready> ready|merge <N>` 로만 한다.** 그 도구가
> head 의 게이트 초록·gh 계정·머지 방식을 확인한다. `gh pr ready`·`gh pr merge` 를 직접 치면 초록 없이 머지되는 PR 이 생긴다.
> 프로젝트에 훅이 있으면 그 훅이 막고 대신 칠 줄을 알려 준다. 도구가 없으면 7단계·머지의 «기본 절차» 로 같은 확인을 사람과 함께 한다.
>
> 정책: **체크리스트는 게이트가 못 보는 것만** 남기고,
> 검증은 **읽기 전용 격리 에이전트를 한 번에 띄워 병렬로** 돌린다.
> **기계검증 항목만** 에이전트 pass + 뮤테이션 실증 시 자동 체크(🤖).
> **시각 정합·UX 등 사람판단 항목은 자동 체크 금지**(👤, 에이전트 관찰만 근거로 첨부).

## base 결정 (Git-Flow-lite)

`/pr [base]` 인자로 base. **기본 = `pr.base`**(`feat|fix/* → pr.base`). 릴리스는 `/pr <pr.release_base>`.
인자 없으면 `pr.base`. 현재 브랜치가 `pr.base` 면 base 는 `pr.release_base`(없으면 사람에게 묻는다). 아래 `<base>` = 이 값.

## 절차 (순서 고정)

0.5 와 0.6 은 중간에 고를 것이 없는 준비라서 한 번에 이어서 돌린다: `<tool.licenses> && <tool.app_map> && git status --short`(원본 `make licenses && make app-map`. 한쪽 도구만 있으면 있는 것만 돌린다).
하나라도 실패하면 그 자리에서 멈춘다. 경고와 바뀐 파일은 아래 각 절의 기준으로 판단한 뒤 1단계로 간다. 0 의 정리 스크립트는 파일을 지우므로 따로 돌리고 가드를 확인한다.

### 0. QA·Figma 산물 정리 (필수)
```bash
<tool.clean_qa_artifacts>     # 있으면. 없으면 아래 가드만 본다
```
- `<private>/` 하위 이미지(sim_*/figma_* 등)는 커밋 안 함. **보존**: `<private>/**/*.md` ·
  `figma_snapshot_dir` · `assets/` · `<design_system_root>/generated/`.
- **가드**: 정리 후 `git diff --cached --name-only | grep -E '^<private>/.*\.(png|jpe?g|webp)$'` 가 비어야 함.

### 0.5 라이선스 고지 재생성 (커밋 **전** · `tools.licenses` 가 있을 때 필수)
```bash
<tool.licenses>      # 원본 = flutter pub get && dart run tool/gen_license_assets.dart --fix
```
- 의존성·번들 폰트가 바뀌었으면 오픈소스 고지 산출물(원본: 라이선스 색인 JSON, 폰트 고지 텍스트, `pubspec.yaml` 의 관리 블록)을
  여기서 다시 만들어 **1단계 커밋에 함께 태운다.**
- **왜 커밋 전인가**: 커밋 뒤에 추적 파일을 다시 쓰면 5단계 반증자가 보는 HEAD 사본과 워킹트리가
  어긋난다(1단계 주석의 clobber 문제와 같은 계열).
- 도구가 변경 요약 파일(원본 `build/license-changes.fix.md`)을 내면 6단계에서 PR 본문에 옮겨 담는다.
- **경고가 뜨면 읽고 판단한다** — "Android 전용 의존성이 새로 보인다"는 iOS 대응이 없는 네이티브
  서드파티가 들어왔다는 뜻이다. 고지가 필요하면 이슈로 올린다(빌드를 막지는 않는다).
- **blocker 로 멈추면 자동으로 못 고치는 것이다**(예: 새 폰트인데 라이선스 원문이 없음).
  스스로 지어내지 말고 사람에게 올린다.

이번 변경의 경로가 정해졌으면 `commit_push.py --paths <파일…> -F <메시지 파일> --no-push` 로 커밋할 수 있다. 구조 지도 갱신이 필요한 경우 0.6 을 먼저 진행한다. 푸시는 기존 PR 순서를 따른다. [스크립트 사용법](../develop-looping-process/references/workflow-scripts.md)

### 0.6 앱 구조 지도 갱신 (커밋 **전** · `tools.app_map` 이 있을 때 필수)
```bash
<tool.app_map>       # 원본 = tool/app_graph 로 구조 지도 스냅샷 JSON 을 다시 만든다
```
- 화면·위젯 트리·상태 구독·내려 주기·이동·데이터 사슬이 바뀌었으면 스냅샷 JSON 이 바뀐다. 바뀐 파일을 **1단계 커밋에
  함께 태운다.** 안 바뀌었으면 할 일이 없다(글자·색·여백만 바꾼 수정은 구조 변경이 아니다).
- 왜 커밋 전인가: 원본 게이트의 «구조 지도 동기» 단계가 스냅샷이 지금 `lib/` 와 다르면 **막는다**.
  0.5 라이선스 고지와 같은 방식이다.
- 영역에 넣지 않은 기능 폴더·라우트 경고가 뜨면 그 도구의 영역 설정에 넣는다. dev 빌드에서만 열리는 것은 dev 전용 목록에,
  실험용은 제외 목록에 넣는다. 어느 영역인지 애매하면 사람에게 묻는다.
- 바뀐 곳을 PR 고정 댓글 하나로 남기는 도구면 따로 칠 것은 없다.

### 1. 작업 커밋 확정 (검증 전 필수)
- 변경이 미커밋이면 **논리적(thematic) Conventional 커밋**으로 묶어 커밋한다([`git-commit-pr`](../git-commit-pr/SKILL.md)). 버그 수정엔
  실패-먼저 회귀테스트(`@Tags(['regression'])`)를 동봉(DoD). 커밋 본문에 검증 포인트는 `[QA-POINT]` 줄로.
- **커밋 본문은 `korean-writing` 규칙으로 쓰고, 최대한 일상어로 쓴다** — 제목(Conventional prefix)은 그대로
  두고, 본문 한국어 설명만 AI 티(번역투·상투구·과한 불릿·이모지)를 걷어내 사람이 쓴 톤으로. **약어·내부용어
  (Phase 번호·ACnn·mutation·fanout 등)를 그대로 쓰지 말고, 처음 나올 때 한 번 풀어 쓴다**(예: "AC10" →
  "자정 자동 갱신 요구사항(AC10)"). `[QA-POINT]` 줄과 Co-Authored-By 트레일러는 형식 그대로 유지.
- **왜 검증 전에 커밋?** 5단계의 뮤테이션 실증이 파일을 변이했다가 `git checkout --` 로 되돌리는데,
  미커밋 상태면 그 복원이 **내 미커밋 수정까지 통째로 지운다**(실제 발생). 커밋해 두면 복원 지점이
  HEAD 로 확정돼 안전하고, 검증 대상도 명확해진다.
- 푸시는 1.5(=base 선동기화)를 마친 뒤에 한다: `git push -u origin <브랜치>`(기능 브랜치는 훅 통과).

### 1.5 base 선(先)동기화 — 충돌은 PR 전에 끝낸다 (필수)
> 정책: PR 은 **최신 원격 base 와 충돌이 이미 해소된 상태**로만 올린다. 리뷰·머지
> 시점에 충돌을 처음 발견하는 상황을 만들지 않는다 — 충돌 해소도 이 브랜치의 작업이다.
> 공유 브랜치 커밋은 다시 쓰지 않는다: **`git merge origin/<base>` 만 쓰고 rebase·강제 푸시 금지.**

```bash
git status --porcelain   # 병합 전 클린 확인(1단계 커밋을 끝냈으면 비어 있다)
git fetch origin <base>
git merge origin/<base>
```
- **충돌 없음** → 그대로 진행(머지 커밋이 생겼으면 PR 에 포함).
- **충돌 발생** → 두 부류로 가른다. **의미가 명백히 보존되는 기계적 충돌만 직접 해소**하고,
  나머지는 전부 사람 몫이다:
  - **기계적 충돌**(직접 해소): 서로 독립인 변경의 텍스트 겹침·import 정렬·포맷·공백. 생성물
    (`lib/gen/`·라이선스 고지 산출물·codegen 산출물)은 손머지하지 말고 **재생성**으로 해소.
    `pubspec.lock` 류도 재생성으로 끝나는 경우만 여기 해당.
  - **판단 충돌 — ⛔ `git merge --abort` 로 임의 해결을 남기지 말고 블로킹 질문으로 올린다.**
    다음 중 하나면 판단 충돌이다:
    - 양쪽이 같은 동작·정책·리터럴 값(상수·문구·스펙·에러계약·DS 규칙·i18n·버전 핀)을 서로
      다르게 확정
    - base 가 지운 파일·코드를 이 브랜치가 수정·참조(삭제 vs 수정)
    - 라우트·DI·상태/API 계약·자산 목록·DB/Hive 스키마·마이그레이션 순서 충돌
    - lock 파일이 재생성으로 안 끝나고 의존 버전 선택이 필요한 경우
    - 테스트 기대값·골든 충돌로 **어느 동작이 의도인지** 골라야 하는 경우
    - 상대 커밋의 의도를 diff 만으로 확신할 수 없거나, 어느 쪽을 골라도 누군가의 **명시적
      사용자 결정을 뒤집게 되는 경우**(`ref.app_rules` 의 Explicit user request contract 계열 —
      "표준이 옳다"로 혼자 덮지 않는다)
    질문에는 충돌 파일·양쪽 diff 요약·각 선택의 결과를 담고, **답을 받기 전에는 해소·PR 진행을
    멈춘다.** 충돌이 둘 이상이거나 화면에 보이는 차이(문구·DS 규칙·골든)면 채팅에 늘어놓지 말고
    [결정 페이지](../_shared/decision-page.md) 로 올린다 — 양쪽 결과 캡처가 있으면 그 위에 핀,
    없으면 「화면에 자리가 없는 것」 묶음. 선택지는 «이 브랜치 쪽 / base 쪽 / 제3안» 에 각각
    고르면 어떻게 되는지를 붙이고, 추천안 하나에 `기본`. 답은 `db_list` 결과를
    결정 페이지 §5 의 읽는 법(프로젝트에 `tool.decision_page` 가 있으면 그 `read` 로, 없으면 손으로)으로 읽는다 — 페이지를 낸 것으로 진행하지 않는다.
- ⚠️ **git 이 조용히 자동 머지한 의미 충돌**도 의심한다 — 텍스트 충돌이 없어도 매니페스트·
  fixture·계약 짝이 깨질 수 있다(실제로 있었던 실패다). 머지 후 3단계 게이트가 이 백스톱이다.
- 머지로 코드가 바뀌었으면 **3단계 게이트는 그 병합 결과 위에서** 돈다(이 단계가 앞인 이유).
  5단계 검증 뒤 base 가 또 움직였으면 이 단계를 반복하고 **게이트를 다시 건다** — base 를 다시
  머지하면 sha 가 바뀌어 앞선 초록이 무효가 되기 때문이다(delta 가 작아 금방 끝난다).

### 2. draft PR 먼저 연다 (링크 확보 · 머지 차단)

> 정책: **게이트 green 을 기다렸다가 PR 을 만들지 않는다.** 먼저 draft 로 열어 링크를
> 확보하고, 게이트는 비동기로 돌린다. 기다리는 동안 3·4단계를 진행할 수 있고, 결과가 PR(커밋 status·코멘트)에
> 남으면 세션이 끊겨도 사라지지 않는다.

```bash
gh auth status        # 활성 계정이 이 레포에 쓰기 권한이 있는지 먼저 본다
gh pr create --draft --base <base> --head <브랜치> --title "<대표 커밋 제목>" \
  --body "<요약 초안 — 본문은 6단계에서 채운다>"
```

> ⚠️ gh 계정이 여럿 로그인돼 있으면 활성 계정이 셸마다 되돌아가는 일이 있다. 권한 없는 계정이면 private 레포는
> 403 이 아니라 404 로 와서 「레포가 없다」로 읽힌다. `tools.pr_ready` 가 있으면 그 도구가 응답의 계정을 스스로 대조하고
> 다르면 멈춘다. 없으면 ready·merge 직전에 `gh auth status` 를 다시 본다.

- **`pr.draft` 가 `true`(기본)면 반드시 `--draft`.** branch protection 을 못 쓰는 레포에서는 이게 실제로 작동하는 유일한 머지 차단 장치다.
  - free 조직의 private 레포에서는 **branch protection·ruleset 이 403** 이다
    → required status check 로 머지를 막을 수 없다.
  - 반면 **draft PR 은 플랜과 무관하게 머지가 거부된다** — GitHub 이
    `Pull Request is still a draft` 로 거절한다. 그래서 draft 가 게이트 역할을 한다.
  - draft 해제는 7단계에서만 한다 — `tools.pr_ready` 가 있으면 초록이 아닐 때 그 도구가 거부하고, 없으면 7단계 기본 절차의 sha 대조가 막는다.
  - branch protection 의 required check 가 켜진 레포라 `pr.draft` 를 `false` 로 둔 경우에도 7단계의 sha 대조는 그대로 한다.
- 링크를 즉시 사용자에게 알린다. 여기서 세션이 막히지 않는다.

### 3. 게이트를 건다 (필수)

**하네스만 바꾼 PR 은 전체 게이트를 걸기 전에 바꾼 블록부터 로컬에서 돌린다.**
`tools.gate_block_local` 이 있으면, 파이썬·셸 도구나 스킬 문서만 바꿨을 때 아래 한 줄로 게이트의 재사용 블록 가운데 이 PR 이 건드린 것
(입력 경로에 걸리는 파일이 바뀌었거나 블록 본문이 바뀐 것)을 골라 그 블록의 검사 명령을 모두 돌린다. 바꾼 도구의 자기 시험만 손으로
골라 돌리면 같은 블록의 커버리지 검사를 놓친다(그러면 게이트가 다른 검사에서 빨개진다).

```bash
python3 <tool.gate_block_local> changed --base origin/<base>   # 1.5 에서 받은 base 이후 바뀐 파일(미커밋 포함)로 블록을 골라 돌린다
```

- 종료 0 은 «고른 재사용 블록이 모두 통과» 까지다. 종료코드의 나머지 뜻(고른 블록이 없음·로컬에서 돌리지 않는 블록이 있었음)과
  그때 할 일은 그 도구의 사용법을 따른다. 도구가 없으면 이 줄을 건너뛰고 아래 전체 게이트로 간다.

호환 원격 게이트이면 base 를 합치고 draft PR 을 연 뒤 `python3 .claude/skills/develop-looping-process/scripts/gate_cycle.py run --base <PR base> --no-merge --no-app-map --brief` 로 푸시·전체 게이트를 묶어서 기다린다. 0.6 에서 처리한 구조 지도는 이 호출에서 생략한다. 종료 0 과 현재 PR head 에 해당하는 초록을 확인한 뒤 3.5 단계로 간다. 다른 게이트는 아래 절차를 쓴다. [스크립트 사용법](../develop-looping-process/references/workflow-scripts.md)

**전체 게이트 — `ci.remote` 가 있으면 원격, 없으면 로컬:**

```bash
# (가-0) 호환 원격 게이트면 — (1단계에서 base 를 이미 합쳤으면) 푸시·전체 게이트를 기다려 끝 줄 ::gate-cycle:: 로 판정을 받는다. 백그라운드로 건다(인자는 위 문단)
python3 .claude/skills/develop-looping-process/scripts/gate_cycle.py run --no-merge

# (가) ci.remote 가 있으면 — 비동기 제출(원본 예: <ci.remote> --no-wait). 진행·결과를 보는 법은 그 도구의 문서를 따른다.
<ci.remote> [그 도구의 비동기 옵션]

# (나) 없으면 — dlp gates 가 출력한 명령을 순서대로 전부, 실패 시 중단. 끝나면 그 sha 를 적어 둔다.
python3 "$DLP" gates | while IFS= read -r g; do eval "$g" || exit 1; done && git rev-parse HEAD
```

- **게이트를 건너뛰고 ready 로 넘어가는 선택지는 없다.** 원격이든 로컬이든 green 이 필요하다.
- ⚠️ 원격 게이트는 보통 서버가 origin 에서 받은 **푸시된 커밋**을 검사한다(시크릿 스캔이 git 히스토리를 본다). 1.5 의 머지 결과까지
  **push 한 뒤**에 걸어야 "지금 PR 로 올릴 코드"를 검사한 것이 된다(도구가 미커밋·sha 불일치를 막더라도 순서는 사람이 지킨다).
- 로컬 게이트면 **미커밋 변경이 없는 상태**에서 돌린다. 그래야 «이 sha 가 초록» 이 성립한다.
- 원격 게이트의 운영 규칙(실행 기계 전용 가드·큐·합류·취소·고장 넣기 검사 모드·범위 프리셋)은 그 도구의 문서가 정본이다. 원본 프로젝트에서
  지켜야 했던 것: 전체 게이트는 실행 기계(러너)에서만 돌고 다른 기계에서 로컬 진입점을 인자 없이 부르면 거부됐다(세션 여럿이 겹쳐 부르면
  기계가 마비된다). 전체 게이트에는 «고장 넣기 검사 건너뛰기» 를 주지 않는다.
- 결과는 그 sha 에 묶여야 한다. `tools.ci_report` 가 있으면 두 자리에 남는다:
  - **커밋 status**(원본 `local-ci/<scope>`) — 권위. 결과가 브랜치가 아니라 **그 sha** 에 묶인다. 커밋이 바뀌면 옛 결과는 자동 무효.
  - **PR 고정 코멘트 1개** — 사람이 읽는 요약. append 가 아니라 **edit** 이고, 실패 로그는 접힘(`<details>`)으로 들어간다.
    본문에는 절대 누적하지 않는다(본문은 설명·체크리스트의 정본). ⚠️ 이 코멘트는 «대기» 에 머무는 일이 많다.
    초록인지는 코멘트가 아니라 커밋 status 로 판단한다.
  - 도구가 없으면 6단계 본문 «검증» 절에 게이트 명령·결과·**그 sha** 를 적는다. 레포의 GitHub 체크가 있으면 `gh pr checks <N>` 결과도 함께.
- 게이트가 도는 내용은 `dlp gates`(또는 `ci.remote` 도구)가 정한다. 원본은 codegen → format → asset/raw Text/한글 문구 찾기/SnackBar 가드 → **같이 고쳐야 할 파일 대조**(구조 지도 ·
  API 호출 인벤토리 · QA chunk) → analyze(경계 규칙 포함) → 경계/actionKind 가드 → 린트 fixture → i18n parity → **라이선스 고지 동기** → test → 시크릿 스캔 → web 릴리스 빌드였다.
- **시크릿 스캔은 `base..HEAD`(이 브랜치가 얹은 커밋)만으로 충분하다** — 전체 히스토리 재스캔은 몇 분이 걸리는데 새로 보는 건
  그 커밋들뿐이라 낭비다. base 를 못 구하면 조용히 넘어가지 말고 **전체 스캔으로 되돌린다**.
  릴리스 PR 은 전체 히스토리를 다시 본다.
- 라이선스 고지는 게이트에서 `--check`(검사만)로 돈다. 0.5 를 제대로 했으면 초록, 빼먹었으면 여기서 빨개진다(이중 안전망).
- **PIPESTATUS 주의**: `<게이트> | tee log` 는 tee 의 exit(0)을 반환해 실패를 가린다 →
  `set -o pipefail` 또는 리다이렉트 후 `echo $?` 로 **진짜 종료코드**를 확인하라.
- 빨강이면 고치고 **새 커밋을 push** 한다. 새 sha 라 옛 결과는 자동 무효고, 다시 걸면 된다.
  옛 결과를 지우려 애쓰지 말 것 — sha 가 다르면 이미 무효다.
- 첫 실패에서 멈추는 게이트 판이면 실패 목록이 전부가 아니다. 이 PR 이 광역 변경(여러 기능·공용 코드·하네스)이면 고치기 전에 전체 테스트를
  한 번 돌려 실패 목록을 다 받고 한 번에 고친다. 실패가 한 파일의 명백한 국소 회귀면 예외다.

### 3.5 게이트 결과 확인 — **sha 를 대조한다** (필수)

```bash
# tools.pr_ready 가 있으면 — 판정만, 아무것도 안 바꾼다(원본: GitHub 질의 1번)
python3 <tool.pr_ready> ready <N> --dry-run
# 없으면 — PR head sha 와 초록 sha 를 나란히 놓는다
gh pr view <N> --json headRefOid -q .headRefOid
gh api repos/{owner}/{repo}/commits/<head sha>/status -q '.statuses[] | "\(.context) \(.state)"'   # 커밋 status 가 있으면
gh pr checks <N>                                                                                 # GitHub 체크가 있으면
```

- **"브랜치가 초록"은 없다. "이 sha 가 초록"만 있다.** PR head sha 에 전체 게이트(원본 `local-ci/full`)의 `success` 가 있거나,
  로컬 게이트를 돌린 sha 가 PR head 와 같아야 한다. 원본 도구의 종료코드: 0 = 초록 · 1 = 아니다 · 2 = 판정 못 함(gh·네트워크).
- ⚠️ **머지 판단은 전체 게이트 하나다.** 배포·디바이스 QA·스토어 업로드·되먹임용 빠른 게이트의 status 는 게이트가 아니다.
  그것들이 pending·failure 라고 「이 PR 은 초록이 아니다」로 읽지 마라.
- 초록 **뒤에** 원장만 커밋했으면(QA 결함 원장 `<qa_cases>/**` · dlp 원장 `develop-looping-process-{state.json,status.md}`) 게이트를 다시 걸지
  않아도 된다 — `tools.pr_ready` 는 마지막 초록 뒤 바뀐 파일을 세어 원장뿐이면 통과시킨다. 도구가 없으면
  `git diff --name-only <초록 sha>..<head sha>` 로 직접 센다. 그 밖의 파일이 하나라도 바뀌었거나 base 를 merge 했으면 다시 건다.
  (게이트 면제가 아니다 — 초록이 한 번은 있어야 하고, 문서만 바뀐 PR 도 게이트를 돌린다.)

### 4. 체크리스트 구성 (정형 템플릿 + QA-POINT)
- **정형 체크리스트**: `.github/PULL_REQUEST_TEMPLATE.md` 가 있으면 그대로 싣는다. 원본은
  **게이트가 못 보는 것만** 남겼다 — 포맷·analyze(경계 규칙 포함)·경계 가드·
  DS/자산/i18n·라이선스·테스트 전량·시크릿·web 빌드는 전부 "게이트 ALL GREEN" 한 줄로 접혔다.
  **줄어든 항목을 본문에서 되살리지 마라** — 게이트가 이미 기계로 강제하는 것을 사람 체크박스로
  다시 묻는 건 체크 피로만 늘리고, 진짜 봐야 할 여섯 줄이 그 속에 묻힌다. 템플릿이 없으면 아래 표의 항목을 체크리스트로 쓴다.
- 해당 없는 "해당될 때만" 항목은 본문에서 **지운다**(화면 변경 없는 PR 에 스크린샷 줄을 남기지 않는다).
- **느슨해진 검사.** `git diff origin/<base>...HEAD -- <test_root>/ <하네스·도구 폴더…> dart_test.yaml`(하네스·도구 폴더는 `layout.tooling_dirs` 다. 원본은 `qa/ harness_lints/ scripts/`) 에서 지운 단언·시험, 새 `skip`, 넓힌 기대값(범위·횟수·허용 오차), 늘어난 허용 목록·면제·기준선 숫자를 찾는다.
  있으면 본문 «## 느슨해진 검사» 에 `파일:줄 · 무엇이 느슨해졌나 · 이유` 로 한 줄씩 적는다. 이유는 바뀐 계약이나 사용자 결정이어야 하고, «게이트가 빨개서» 는 이유가 아니다. `ref.app_rules` 가 «늘리는 것은 사람 결정» 이라고 한 목록은 사용자 결정만 이유가 된다.
  이유를 댈 수 없는 줄은 «이유 없음» 으로 적고 사용자에게 알린다. 옮기거나 이름만 바꾼 시험은 적지 않는다. 하나도 없으면 이 절을 만들지 않는다. 이 절은 6단계의 본문 목록에 없으므로 `## 체크리스트` 바로 앞에 넣는다.
- **QA-POINT(피처별)**: ```git log origin/<base>..HEAD --grep='\[QA-POINT\]' --format='- [ ] %s'``` 로 수집.
- 각 항목을 검증 spec 으로 변환: `{ key, claim(검증 가능한 한 문장), checks:[아래 표의 «확인할 것»], files:[diff 에서 관련 파일], goldens:[시각이면], kind:'machine'|'human' }`.
  - `kind='machine'` = 테스트/grep/스펙으로 자동 검증 가능(로직·계약·토큰 값·회귀 커버). `kind='human'` = 실기 시각 정합·UX·가독성.
- **항목마다 «확인할 것» 을 붙여 검증자에게 준다**.
  한 문장 주장만 주면 검증자마다 보는 것이 달라진다. 아래 표의 «확인할 것» 을 spec 의 `checks` 로 그대로 주고, 검증자는 하나씩
  통과·실패·확인 못 함과 근거(파일:줄 · 명령 출력)를 적는다. 하나라도 실패나 확인 못 함이면 그 항목은 체크하지 않고 무엇이 비었는지
  적는다(5단계 4). «해당될 때만» 항목을 본문에서 지웠으면 그 줄의 확인할 것도 주지 않는다.

  | 항목 | 확인할 것 |
  |---|---|
  | 게이트 ALL GREEN | PR head 와 초록 커밋이 같은가 · 초록 뒤 바뀐 파일이 원장뿐인가 · 고장 넣기 검사 모드가 건너뛰기(skip)가 아닌가(그런 모드가 있는 게이트면) · 게이트 뒤 base 가 움직였으면 겹치는 파일이 없는가 |
  | 테스트가 있다 | 바뀐 lib 파일마다 그 동작을 덮는 테스트가 있는가(파일:줄) · 버그 수정이면 회귀 태그 테스트가 있고 고치기 전에 빨갛던 기록이 있는가 · 인수조건 ID 마다 테스트가 있는가 |
  | 검사가 꺼져 있지 않다 | 정상 구현 초록 · 형태만 바꾼 판 초록 · 그 판에 결함을 넣으면 빨강 · 대상을 지우면 빨강 · 네 결과의 명령과 출력이 본문에 있는가 |
  | 실기·시뮬 확인 | 바뀐 화면마다 전후 캡처가 있는가 · 오류 상태를 한 번 이상 봤는가 · 해당 없으면 이유 한 줄이 있는가 |
  | 셀프리뷰 | 디버그 출력·임시 코드가 없는가(grep) · PR 목표 밖 파일이 없는가 · 생성물이 소스와 함께 바뀌었는가 |
  | 문서 | 바뀐 동작이 스펙·`ref.app_rules`·가이드 어디에 적혔고 함께 고쳤는가 · 사용자 결정 원문과 날짜가 남았는가 |
  | 해당될 때만 | 화면이 바뀌었으면 Figma 노드와 «기획서와 다른 점» 표 · 정책·버전 변경이면 영향과 되돌리는 법 · 라이선스 경고가 떴으면 판단 기록 |
  | QA-POINT | 관찰 가능한 결과 · 그 결과를 잠그는 테스트 이름 · 파일:줄 |

### 5. 격리 에이전트 병렬 검증 (기본 항상 실행 · **게이트 green 이후에만**)

> 여러 채널을 워크플로로 돌리면 항목당 토큰이 지나치게 든다.
> 그래서 **읽기 전용 격리 에이전트를 항목 수만큼 한 번에 띄운다** — 한 메시지에 Agent 호출을
> 전부 넣어야 병렬로 돈다(한 번에 하나씩 부르면 직렬이라 느리다).

1. **에이전트는 읽기 전용으로만 띄운다** — `subagent_type: 'isolated-adversarial-verifier'`
   ([정의](../../agents/isolated-adversarial-verifier.md), Read·Grep·Glob 만 가진다).
   - **Agent 호출마다 `effort: "high"` 를 넘긴다.** 개발 루프 P7 · develop-lite · 단독 `/pr` 등 어디서
     이 단계를 부르든 같다. 같은 항목을 두 명이 보면(develop-lite 의 공용 코드 검토) 교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 둔다: 한 명은 `model: "opus"` 를 함께 넘긴다. 두 명 짝의 Opus 쪽을 빼면 모델은 정의대로 Sonnet 이고, 정의의 effort 는 xhigh 지만 호출 인자로 high 를 넘긴다(정의가 바뀌어도 이 자리 값은 그대로다). 호출 인자가 정의를 이긴다.
     표 = develop-looping-process «역할별 모델·effort».
   - ⚠️ **왜 읽기 전용인가**: 작업이 linked worktree 에서 돌면 `isolation:'worktree'` 가 깨져 **변이가 메인 트리에 그대로 떨어진다**.
     반증자 여럿이 동시에 돌면 서로의 변이를 원본으로 읽고 **없는 결함을 신고**한다. 여러 번 재발한 실패다.
     파일을 못 고치는 에이전트를 쓰면 이 문제가 구조적으로 사라진다.
   - 그래서 에이전트는 변이를 **직접 하지 않고 제안만** 한다. 각 항목에 대해
     `{verdict: pass|fail|uncertain, evidence: [파일:라인], checks: [{check, result: pass|fail|unverified, evidence}],
     mutations: [{kind, file, line, 어떻게 바꾸면, 어느 테스트가 어떤 색이어야 하는가}]}` 를 돌려준다. `checks` 는 4단계에서
     받은 «확인할 것» 마다 한 줄이고, `unverified` 는 «확인 못 함» 이다. 테스트 항목이면 아래 2의 변이 셋을 모두 제안한다.
2. **뮤테이션 실증은 메인 에이전트가 직렬로**, 그리고 **해당 테스트 파일 하나만** 돌린다.
   ```bash
   # 변이 → 그 파일만 → RED 확인 → 즉시 복원. 파일 하나면 몇 초라 전량 재실행이 필요 없다.
   flutter test <test_root>/<경로>/<그_테스트>_test.dart     # 게이트가 fvm 을 쓰면 `fvm flutter`(dlp gates 첫 줄과 같은 접두)
   git checkout -- <변이한 파일>
   ```
   - 전량(`flutter test`)을 돌리지 마라 — 한 건 확인에 몇 분이 든다.
   - ⚠️ **검증 중에는 게이트를 병렬로 돌리지 마라.** 변이된 트리를 검사하게 된다(푸시된 커밋만 보는 원격 게이트는 안전하지만,
     로컬 게이트나 작업 트리째 올리는 되먹임은 변이가 그대로 들어간다).
   - ⚠️ 값 변이 하나로 끝내지 마라. `ref.app_rules` 정의-완료의 **네 결과를 모두** 봐야 "이 검사가 켜져 있다"가 실증된다.
     정상 구현은 초록, 형태만 바꾼 **동치 리팩터**(tear-off·헬퍼 추출)도 초록, **그 형태에 결함을 넣으면** 빨강,
     **검사 대상을 삭제**(키·위젯·등록 제거)하면 빨강이다. 그래서 테스트 항목마다 변이는 셋이다. 정상 구현의 초록은
     게이트가 본다. verdict 형식([`qa-verdict-schema.json`](qa-verdict-schema.json) 의 `mutationProof`)에는 동치 리팩터를 `equivalent-refactor`
     (결과 GREEN), 그 리팩터한 형태 위에 건 결함을 `value`(결과 RED), 대상 삭제를 `delete-target`(결과 RED)으로 적는다.
3. **claim 은 좁게 써라.** 예외·의도된 별개 동작을 문장에 안 적으면 검증자가 그걸 "주장이 거짓"으로
   판정해 fail 이 쏟아진다(그런 fail 의 대부분은 결함이 아니라 문구 과잉이다). 범위 밖은
   `(… 는 이 주장의 범위가 아니다)` 로 명시한다. 단, **결함을 숨기려고 좁히는 것은 금지** — 좁히는
   이유가 "의도된 동작"인지 "고치기 싫은 결함"인지 스스로 구분하라.
4. **체크 규칙**:
   - **🤖 자동 체크**: `kind='machine'` AND 에이전트 verdict `pass` AND `checks` 가 전부 `pass` AND (테스트 항목이면)
     위 변이 셋이 모두 기대대로다(동치 리팩터 GREEN · 그 형태에 넣은 결함 RED · 대상 삭제 RED) — 이 셋이 다 맞을
     때만 `[x]` + 근거(파일:라인 · 변이별 결과)를 단다. 변이 하나라도 빠지거나 기대와 다르면 `[ ]` 다.
   - **👤 사람 몫**: `kind='human'` 은 자동 체크 금지. `[ ]` 로 두고 에이전트 관찰을 근거로 붙인다.
   - **fail/uncertain 이 하나라도**, 또는 `checks` 가운데 `fail`·`unverified` 가 하나라도 있으면: `[ ]` 유지 + 무엇이 비었는지
     명시(👤 항목도 같다 — 확인할 것의 결과를 근거로 붙인다). 구현은 맞는데 테스트만
     없는 경우가 흔하다 — 그럼 회귀 테스트를 추가해 닫고 그 항목만 재검증한다.
   - 새 테스트가 가끔 실패하면 랜덤 순서로 10회+ 반복해 결정성을 확인한다(누수면 수정).

### 6. PR 본문 채우기 (`gh pr edit <N> --body-file` — PR 은 2단계에서 이미 열려 있다)
- 제목: 대표 커밋 Conventional 형식.
- **`## 기획서와 다른 점`**(`## 요약` 다음, develop-lite 의 `## 요청 카드` 가 있으면 그 다음). 기획서(Figma)와 다르게 만들었거나 기획서에 없는 것을
  만든 일을 «표시 · 무엇 · 원래(Figma) · 바뀜 · 이유 · 정한 곳» 표로 옮긴다. 출처는 develop-lite 요청 카드의 «기획서 대조» 칸,
  계획서(`<docs>/<feature>.md`)의 «기획서 대조» 절, QA 케이스(`<qa_cases>`) `case.md` 의 «기획서 대조» 표, 그리고
  develop-batch 회차 폴더의 `spec-diff-<묶음>.md` 다.
  다른 점이 없으면 `없음 — 기획서대로 만들었다`, 대조하지 못했으면 `대조 못 함 — <이유>` 한 줄. 표 줄이 있으면 정본이 정한 라벨을
  단다(`gh pr edit <N> --add-label <라벨>`). 다른 도구가 이 절을 기계로 읽을 수 있으니 제목·표시 글자·칸 순서를 바꾸지 않는다.
  정본(형식·라벨 만들기·판정 기준) = [spec-diff-marks.md](../_shared/spec-diff-marks.md).
- 본문: `## 요약` · `## 커밋 구성`(표) · `## 검증 — 게이트`(ALL GREEN + 실행 일시/툴체인 + **초록 sha** + 0.5 를 했으면
  `### 라이선스 고지 자동 갱신`) · `## 체크리스트`(정형 + QA-POINT, 각 `[x]`/`[ ]` 에 🤖/👤 + 근거) ·
  `## 검증 방식`(격리 에이전트 병렬 검증 결과) · 끝에 `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
- **`### 라이선스 고지 자동 갱신`** = 0.5 가 만든 변경 요약을 옮겨 담는다
  (`##` 제목을 `###` 로 한 단계 낮춰서). 표에 "변경 없음"만 있고 경고도 없으면 **"라이선스 고지: 변경 없음"
  한 줄**로 줄인다. Android 전용 경고가 있으면 **반드시 그대로 싣는다** — 이게 자동 갱신을 승인한 근거다.
- **본문 산문은 `korean-writing` 규칙으로 쓰고, 최대한 일상어로 쓴다** — 특히 `## 요약`, 그리고 각 체크 항목의
  근거/관찰 주석. 체크박스·표·라벨(🤖/👤)·파일:라인 근거·명령어 블록은 기계가 읽는 계약이라 형식 그대로 두고,
  **사람이 읽는 설명 문장만** 자연스러운 한국어로. 목표는 리뷰어가 "사람이 뭘 확인해야 하는지"를 한 번에
  읽어내는 것.
- **약어·내부용어 금지(풀어 쓰기).** `AC10`·`AC7`·`P5`·`GWT`·`mock echo`·`tautology`·`fanout`·`mutation` 처럼
  팀 내부에서만 통하는 말을 그대로 두지 않는다. 처음 나올 때 일상어로 풀어 쓴다 — 예: `AC10` → "자정이 지나면
  자동으로 갱신되는 요구사항", `GWT` → "이런 상황에서 이렇게 동작한다 형식의 요구사항", `tautology` →
  "가짜 값을 넣고 그 값이 그대로 나왔는지 보는 헛 테스트". 리뷰어가 스펙 문서를 안 열어도 문장만으로 이해되게.
- **👤 항목은 판단만 넘기지 말고 근거를 풀어 쓴다**: 무엇을·어디서(파일:라인/화면)·어떤 기준으로 봐야 하는지,
  격리 에이전트가 이미 뭘 확인했고 사람 몫으로 남은 건 정확히 무엇인지 한두 문장으로 명시. "사람 확인 필요"
  같은 빈 문구 금지.
- **정직성**: 🤖 자동 체크 항목은 "격리 에이전트가 근거를 확인함"임을, 👤 항목은 "사람 실기 확인 필요"임을
  본문이 분명히 구분.

### 7. draft 해제 (ready) — **green 을 확인한 뒤에만**

**(가) `tools.pr_ready` 가 있으면 — 그 도구로만 한다.**

```bash
python3 <tool.pr_ready> ready <N>     # gh 계정 → head 의 전체 게이트 초록 → draft 해제
```

- 손으로 `gh pr ready` 를 치지 않는다(원본은 훅이 막고 위 줄로 돌려보냈다).
- 원본 도구가 하는 일: 응답의 gh 계정이 맞는지 → **지금 PR head** 에 전체 게이트 success 가 있는지
  (없으면 마지막 초록 뒤 바뀐 것이 원장뿐인지, 3.5 단계) → draft 해제 → 해제된 head 가 판정한 head 와 같은지
  (그사이 누가 push 했으면 바로 draft 로 되돌린다). GitHub 호출은 2번이고 상태를 기다리며 다시 묻지 않는다.
- 원본 종료코드: 0 했다 · 1 거부(초록이 아니다·계정이 다르다 — 출력의 «할 일» 을 따른다) · 2 판정을 못 했다(gh·네트워크).

**(나) 없으면 — 기본 절차. sha 대조를 사람에게 확인받고 gh 로 푼다.**

1. `gh auth status` 로 활성 계정을 다시 본다.
2. 3.5 의 대조를 다시 한다: PR head sha · 초록 sha(커밋 status·`gh pr checks`·로컬 게이트를 돌린 sha) · 그 사이 바뀐 파일.
3. 그 세 줄을 사람에게 보이고 «이 sha 가 초록이니 draft 를 풀겠다» 고 확인을 받는다. 같지 않으면 풀지 않는다.
4. `gh pr ready <N>` → 직후 `gh pr view <N> --json headRefOid,isDraft` 로 head 가 그대로인지 본다. 그사이 바뀌었으면 `gh pr ready <N> --undo`.

공통:
- draft 해제는 "머지해도 된다"는 선언이고, branch protection 을 못 쓰는 레포에선 그게 유일한 차단 장치다(2단계 주석).
- 번호는 `42` 처럼 `#` 없이 쓴다. `#42` 로 치면 셸이 `#` 부터 줄 끝까지를 주석으로 버려서 번호와 그 뒤
  `--dry-run` 이 함께 사라진다. 원본 도구는 그래서 번호가 없으면 거부하고, 지금 브랜치의 PR 을 쓰려면 `--current` 를 명시하게 했다.
- 게이트가 빨간 채로 사람에게 넘겨야 할 상황이면 **draft 로 둔 채** 무엇이 막혔는지 적는다.
  ready 로 바꿔 놓고 "빨간 건 알아서 보세요"로 넘기지 않는다. 이미 ready 인 PR 이 초록을 잃었으면
  `gh pr ready <N> --undo`(draft 로 되돌리기).

### 8. (선택) 한 번 더 — 리뷰어가 원하면 같은 sha 로 3단계 게이트를 다시 건다. 결과는 같은 sha 에 남는다. 3단계를 이미 돌렸다면 중복이다.
GitHub Actions 워크플로(`gh workflow run`)로 게이트를 돌릴지는 이 레포의 `ci.remote` 정책을 따른다.

## 머지

**(가) `tools.pr_ready` 가 있으면** — `python3 <tool.pr_ready> merge <N>`. 원본 도구는 7단계와 같은 판정을 다시 한 뒤 **merge 커밋**으로
머지했다(squash·rebase 는 레포 설정에서 꺼져 있었다). 판정한 head 를 `expectedHeadOid` 로 실어 보내서, 판정과 머지 사이에 누가 push 하면
GitHub 이 거절한다. 머지 뒤에는 merged=true 를 확인하고 **head 브랜치를 원격에서 지운다.** 레포 설정의 «머지 뒤 head 브랜치 자동 삭제» 는
꺼 둔 것을 전제한다(켜 두면 릴리스 PR 을 머지할 때 `pr.base` 가 지워질 위험이 있다). 보호 브랜치(`pr.base`·`pr.release_base`·main·master·release/*)는
지우지 않고, 원격 끝이 머지한 head 와 다르면 남기고 알린다. 지우지 못하면 칠 줄을 출력하고, `--dry-run` 은 «지울 것» 만 알린다.

**(나) 없으면 — 기본 절차.**

```bash
HEAD_SHA=$(gh pr view <N> --json headRefOid -q .headRefOid)     # 7단계에서 확인받은 sha 와 같아야 한다
gh pr merge <N> --<pr.merge_method> --match-head-commit "$HEAD_SHA"   # 방식이 없으면 레포가 허용하는 방식 — 여럿이면 사람에게 묻는다
gh pr view <N> --json state,mergedAt                              # MERGED 확인
git push origin --delete <head 브랜치>                             # 보호 브랜치가 아니고, 원격 끝이 HEAD_SHA 와 같을 때만
```
- `--match-head-commit` 이 원본 도구의 `expectedHeadOid` 와 같은 역할이다 — 판정과 머지 사이에 push 가 끼면 GitHub 이 거절한다.
- 레포 설정이 «머지 뒤 head 브랜치 자동 삭제» 를 켜 두었으면 마지막 줄은 필요 없다. 릴리스 PR(head 가 `pr.base`)에서는 그 설정이 `pr.base` 를 지우니 조심한다.

공통:
- base 가 `pr.release_base` 인 PR·head 가 `pr.base` 인 PR 은 이 스킬이 머지하지 않는다 — 원본은 릴리스 담당 도구가 fast-forward 로 올렸다.
  프로젝트에 릴리스 스킬이 있으면 그것을, 없으면 사람에게 넘긴다.
- 머지 뒤 로컬: 메인 워크트리에서 base 를 받는다(`git -C <메인 워크트리> pull --ff-only`). 이 워크트리 정리는 `tools.worktree_teardown` 이 있으면
  그 도구로, 없으면 `git worktree remove`(자기가 만든 것만).
- **base 가 `pr.base` 였고 프로젝트에 개발 배포 스킬이 있으면 곧바로 묻는다: "개발 빌드를 배포할까요?"**
  - OK → 그 스킬을 바로 호출한다. 회귀 게이트·체크리스트·최종 사람 확인은 그 스킬이 갖는다.
  - 아니오 → "나중에 언제든 배포 가능"만 남기고 끝.
- 릴리스에 영향 주는 변경(버전 핀·정책)이면 메모리/공지 기록.

## 주의
- 작업은 전용 worktree/브랜치에서. 로컬 게이트 ↔ CI 정의가 둘 다 있으면 lockstep(한쪽 바꾸면 같이).
- 게이트 진입점은 `ci.remote` 가 있으면 그것 하나다. 원본처럼 실행 기계 전용 가드가 있으면 다른 기계에서 억지로 로컬 게이트를 돌리지 않는다.
- 자동 체크는 **기계검증 + 에이전트 pass + 뮤테이션 실증**일 때만 — 그 외엔 사람 몫(자화자찬 방지).
- 검증 에이전트는 **읽기 전용**(`isolated-adversarial-verifier`)으로만 띄운다. 파일을 고칠 수 있는
  검증자를 병렬로 돌리면 linked worktree 에서 서로의 변이를 원본으로 읽어 가짜 결함을 만든다(원본 3회 재발).
- 남은 헬퍼: [`qa-verdict-schema.json`](qa-verdict-schema.json)(verdict 형식). 워크플로 판본([`qa-verify.workflow.js`](qa-verify.workflow.js)·
  [`qa-verify-readonly.workflow.js`](qa-verify-readonly.workflow.js))과 [`codex-verify.sh`](codex-verify.sh) 는 더 이상 이 절차의 기본 경로가 아니다.
  Codex 를 부르는 조건은 에이전트 `isolated-adversarial-verifier` «심각도와 고치는 범위의 정본» 을 따른다.
