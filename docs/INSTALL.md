# 설치 및 해제

이 저장소의 파일을 `~/.claude/`에 복사하지 않는다. `custom_skills`를 원본(source of truth)으로 두고 `scripts/install.sh`가 각 항목에 심볼릭 링크를 만든다. 따라서 수정은 항상 저장소에서 하고, `~/.claude/` 아래 링크 대상 파일을 별도 원본처럼 관리하지 않는다.

> 아래 명령과 동작은 `scripts/install.sh`의 설치 인터페이스 명세이자 현재 구현이다.
> 스크립트를 고칠 때 이 문서도 함께 갱신한다.

## 설치

저장소 루트에서 실행한다. 처음이라면 `--dry-run`으로 무엇을 바꿀지 먼저 확인한다.

```bash
cd ~/Documents/GitHub/custom_skills   # 저장소를 클론한 경로
bash scripts/install.sh --dry-run   # 계획만 출력하고 아무것도 바꾸지 않는다
bash scripts/install.sh             # 실제 링크 생성
```

설치 스크립트는 다음과 같이 동작한다.

1. 스크립트 파일 위치를 기준으로 저장소의 절대 경로를 계산한다. 호출한 현재 디렉터리에 의존하지 않는다.
2. `~/.claude/skills`, `~/.claude/agents`, `~/.claude/commands`가 없으면 생성한다.
3. `skills/<name>` 각각을 `~/.claude/skills/<name>`에 링크한다.
4. `agents/<name>.md` 각각을 `~/.claude/agents/<name>.md`에 링크한다.
5. `commands/<name>.md` 각각을 `~/.claude/commands/<name>.md`에 링크한다.
6. 링크 생성에는 `ln -sfn`을 사용해 같은 링크에 재실행해도 안전한 멱등성을 보장한다.
7. 대상 경로에 같은 이름의 **실체 파일이나 실체 디렉터리**가 있으면 덮어쓰거나 삭제하지 않고 오류와 마이그레이션 안내를 출력한다. `ln -sfn`만으로 실체 디렉터리를 안전하게 교체할 수 있다고 가정해서는 안 된다.
8. 이미 올바른 저장소 항목을 가리키는 링크는 성공으로 처리한다. 다른 위치를 가리키는 링크는 기존 대상과 새 대상을 표시한 뒤 교체 사실을 알린다.
9. 한 항목에서 충돌이 나더라도 데이터에 손대지 않는다. 최종 종료 코드는 충돌 또는 실패가 있었음을 나타내야 한다.
10. 저장소에서 사라진 항목에 대응하는 오래된 링크를 자동 삭제하지 않는다. 해제는 명시적인 `--uninstall`에서만 수행한다.
11. `.gitkeep` 같은 자리표시 파일은 링크 대상에서 제외한다.
12. 저장소 루트 `.installignore` 에 적힌 이름은 링크하지 않고, 제외했다는 사실을 출력한다.

### `.installignore` — 저장소에는 두되 설치는 안 할 때

특정 프로젝트에 결합된 스킬을 전역 설치하면 무관한 작업에서 발동한다. 그렇다고 저장소에서
빼면 버전 관리를 잃는다. 그 사이를 메우는 장치다.

```text
# 한 줄에 하나. # 은 주석. 스킬은 폴더명, 에이전트·커맨드는 파일명(.md 포함).
humanize-korean
humanize-monolith.md
korean-ai-tell-taxonomist.md
```

제외되면 설치 시 이렇게 표시된다.

```text
skills/ — .installignore 로 제외 1건: humanize-korean
agents/ — .installignore 로 제외 2건: humanize-monolith.md korean-ai-tell-taxonomist.md
```

**침묵하지 않는 것이 요점이다.** 제외 목록을 출력하지 않으면 "왜 이 스킬이 안 뜨지"를
디버깅하는 데 시간을 쓰게 된다. `--uninstall` 에서는 제외 목록을 표시하지 않는다 —
애초에 링크된 적이 없어 지울 것도 없기 때문이다.

충돌이 났을 때의 실제 출력은 다음과 같다. 이때 종료 코드는 `1`이고 기존 데이터는 그대로 남는다.

```text
  !  git-commit-pr — 실체 항목이 이미 있어 건너뜀
      경로: ~/.claude/skills/git-commit-pr
      docs/INSTALL.md 의 '같은 이름의 실체 폴더 마이그레이션' 절차를 따른 뒤 다시 실행하세요.

충돌 1 건 — 위 항목은 연결되지 않았습니다. 데이터는 그대로입니다.
```

상위 디렉터리인 `~/.claude/skills` 전체를 저장소의 `skills/`로 교체하지 않고, 그 아래 항목별로 링크한다. 이렇게 해야 이 저장소가 관리하지 않는 다른 로컬 스킬을 보존할 수 있다.

### `--project` — 묶음 하나를 특정 프로젝트에만 붙일 때

Flutter 묶음은 `flutter-dart/` 아래에 있어서 전역 설치가 링크하지 않는다. 트리거가 넓어서("구현해줘", "QA 리뷰")
전역에 두면 Flutter 와 무관한 작업에서도 발동하기 때문이다. 대신 쓰려는 프로젝트의 `.claude/` 에만 링크한다.

```bash
bash scripts/install.sh --project ~/work/my-app --dry-run   # 계획만 출력
bash scripts/install.sh --project ~/work/my-app             # my-app/.claude/skills·agents 에 링크
bash scripts/install.sh --project ~/work/my-app --uninstall # dev-loop 묶음의 링크만 제거
```

준비물은 Python 3.9 이상과 bash 다. `--bundle` 과 `--codex` 는 `--project` 와 함께만 쓴다. `--project` 없이 주면 설치기가 전역 설치로 넘어가지 않고 멈춘다.

- 링크할 목록은 `bundles/<이름>.txt` 가 정한다. 기본 묶음은 `dev-loop`([목록](../bundles/dev-loop.txt))이고 `--bundle` 로 바꾼다.
  QA 결함 루프는 `--bundle qa-loop`([목록](../bundles/qa-loop.txt))이고 dev-loop 위에 얹는다.
  서버 API 요청은 `--bundle be-api`(목록은 `bundles/be-api.txt`)이고 단독으로 설치할 수 있다.
  프로젝트 모드에서는 `.installignore` 를 보지 않는다.
- 묶음 항목은 저장소에서 `flutter-dart/skills/<이름>` 처럼 폴더 아래에 있어도, 프로젝트에는 `.claude/skills/<이름>`,
  `.claude/agents/<이름>.md` 로 평평하게 링크된다. 전역 설치는 루트의 `skills/`·`agents/` 만 훑으므로 `flutter-dart/` 는 전역에 링크되지 않는다.
- 묶음은 한 벌로 링크해야 한다. 스킬끼리 `../_shared/`, `../develop-looping-process/scripts/dlp.py`, `../../agents/` 를
  상대경로로 부르기 때문이다.
- 충돌 처리는 전역 모드와 같다. 프로젝트에 같은 이름의 실체 폴더가 있으면 건드리지 않고 건너뛴 뒤 종료 코드 `1` 을 낸다.
  원본 프로젝트처럼 자기 `.claude/skills` 에 스킬을 직접 두는 프로젝트는 그쪽이 계속 우선한다.
- 이 저장소 자신을 대상으로 주면 거부한다.
- 링크 뒤에는 프로젝트 루트에서 `python3 .claude/skills/develop-looping-process/scripts/dlp.py paths` 로 경로를 확인한다.
  설정 파일(`.dlp/config.json`)이 없어도 기본값으로 돈다. 이때 `config=(없음 — 기본값 사용)` 과 `(없음)` 으로 끝나는 줄이
  여러 개 나오는 것은 정상이다. 그 프로젝트에 아직 없는 문서와 도구를 뜻한다. 스키마는
  [`project-config.md`](../flutter-dart/skills/develop-looping-process/references/project-config.md).
  `be-api` 만 설치했으면 `dlp.py` 가 없으므로 `python3 .claude/skills/be-api-issue/scripts/be_issue.py --selftest` 로 확인한다.
- 해제는 묶음 단위다. 묶음을 여러 개 설치했으면 `--bundle <이름> --uninstall` 을 묶음마다 실행한다. 해제하면 그 묶음의
  Codex 래퍼도 함께 걷는다. 빈 `.claude/skills`, `.claude/agents` 폴더와 프로젝트의 `.dlp/` 는 남는다.
- QA 결함 루프 묶음은 오류 없이 설치되지만 원본 프로젝트의 게이트와 원장 구조를 전제하므로, 다른 프로젝트에서는 그대로 돌지 않는다
  ([현황](../flutter-dart/docs/QA-GENERALIZE.md)).
- 링크는 이 머신의 절대경로를 가리키므로, 그 프로젝트에서 `.claude/skills` 를 커밋할지는 프로젝트가 정한다.

### `--codex` — 같은 묶음을 Codex 에서도 부를 때

`--project` 에 `--codex` 를 붙이면 `.claude/` 링크를 건 뒤 Codex 가 읽는 자리에 얇은 래퍼를 만든다.
본문은 복사하지 않는다. 래퍼는 `.claude/` 의 정본을 읽으라고 가리킬 뿐이라, 스킬을 고칠 곳은 여전히 이 저장소 하나다.

```bash
bash scripts/install.sh --project ~/work/my-app --codex                    # dev-loop + Codex 래퍼
bash scripts/install.sh --project ~/work/my-app --bundle qa-loop --codex   # qa-loop 도 같은 방식으로 얹는다
bash scripts/install.sh --project ~/work/my-app --bundle be-api --codex    # be-api 도 같다
bash scripts/install.sh --project ~/work/my-app --codex --uninstall        # 링크와 래퍼를 함께 걷는다
```

| 만드는 파일 | 내용 |
| --- | --- |
| `.agents/skills/<스킬>/SKILL.md` | 이름과 설명(앞 300자)은 정본에서 옮기고, 본문은 정본 경로를 가리키는 두 줄이다. Codex 는 저장소의 `.agents/skills` 를 훑는다 |
| `.codex/agents/fd-<에이전트>.toml` | Claude 에이전트 정의 하나에 Codex 에이전트 하나. effort 는 정본 정의의 값을 옮긴다(`max` 는 `xhigh`) |
| `.codex/flutter-dart/dispatch.md` | Claude 전용 표현(Agent 호출, 모델 이름, 훅)을 Codex 에서 읽는 법과 에이전트 대응표 |

- 모델은 기본으로 적지 않아서 Codex 세션의 모델을 쓴다. 역할마다 모델을 정하려면 프로젝트에 `.dlp/codex-roles.tsv` 를
  두고, 설치한 묶음마다 `--codex` 로 다시 실행한다. 줄은 `에이전트<TAB>모델<TAB>effort` 이고 effort 를 비우면 정본 값을 쓴다.
  이 저장소에 없는 에이전트 이름을 적으면 경고가 나온다.
- 래퍼는 링크가 아니라 생성 파일이고 첫머리에 표지가 있다. 표지가 없는 같은 이름의 파일은 덮어쓰지도 지우지도 않고
  충돌로 보고한다. 이 저장소의 스킬 설명이나 에이전트 effort 를 바꿨으면 다시 실행해 래퍼를 갱신한다.
- 에이전트 이름의 접두어 `fd` 를 바꾸려면 어댑터를 직접 부른다:
  `python3 scripts/codex_adapter.py --project <경로> --bundle <이름> --prefix <말>`. 해제는 접두어와 상관없이
  `install.sh --project <경로> --bundle <이름> --uninstall` 로 한다.
- 래퍼에서 대응표를 거쳐 정본 문서와 그 참조 파일까지 읽히는 것은 `codex exec` 로 확인했다(codex-cli 0.179.0). 만든 에이전트가
  Codex 세션의 호출 목록에 나오는지는 확인하지 못했다. 나오지 않으면 Codex 쪽의 프로젝트 설정을 확인한다.
- Claude 훅은 Codex 에서 돌지 않는다. 훅이 막아 주던 금지를 Codex 는 문서의 지시로만 지키므로, 게이트와 원장 검사는
  본문의 명령을 그대로 돌려 확인한다.

## 설치 검증

먼저 링크 목록을 확인한다.

```bash
ls -la ~/.claude/skills
ls -la ~/.claude/agents
ls -la ~/.claude/commands
```

각 스킬은 다음 형태로 보여야 한다.

```text
<name> -> <저장소 경로>/skills/<name>
```

개별 링크와 필수 파일을 추가로 검증한다.

```bash
skill_name='your-skill-name'
test -L "$HOME/.claude/skills/$skill_name"
test -f "$HOME/.claude/skills/$skill_name/SKILL.md"
readlink "$HOME/.claude/skills/$skill_name"
```

`test` 명령이 출력 없이 종료 코드 0을 반환하고, `readlink` 결과가 이 저장소의 해당 경로이면 정상이다. 마지막으로 대표 트리거 문구로 스킬이 발동하는지 확인한다.

링크를 건 직후 **실행 중이던 세션에서 곧바로 스킬이 인식되는 것을 확인했다**(Claude Code / macOS). 재시작이 항상 필요하지는 않다. 다만 인식 시점이 버전과 상황에 따라 다를 수 있으므로, 발동하지 않을 때는 세션을 새로 시작해 한 번 더 확인한 뒤 다른 원인을 찾는다.

스킬에 `scripts/`가 있다면 링크 경로로도 실행되는지 확인한다. 저장소 원본이 아니라 `~/.claude/` 링크를 통해 실행해야 실제 사용 경로를 검증하는 것이다.

```bash
python3 ~/.claude/skills/<name>/scripts/<script>.py --help
```

## 같은 이름의 실체 폴더 마이그레이션

예를 들어 `~/.claude/skills/<name>`이 심볼릭 링크가 아닌 기존 실체 폴더라면 설치 스크립트를 먼저 실행하지 않는다. 아래 순서대로 **백업 → 저장소로 이관 → 검증 → 링크**를 진행한다.

### 1. 상태 확인

검사할 스킬 이름과 경로를 먼저 변수에 넣는다. `skill_name`은 실제 이름으로 바꾼다.
마이그레이션이 끝날 때까지 같은 셸 세션에서 아래 변수를 유지한다.

```bash
skill_name='your-skill-name'
repo_root="$HOME/Documents/GitHub/custom_skills"   # 저장소를 클론한 경로
source_path="$HOME/.claude/skills/$skill_name"
repo_path="$repo_root/skills/$skill_name"

test -n "$skill_name"
test -e "$source_path" && test ! -L "$source_path"
test ! -e "$repo_path"
```

두 번째 검사가 성공하면 대상은 실체 항목이다. 세 번째 검사가 실패해 저장소에도 같은 이름이 이미 있으면 어느 쪽도 덮어쓰지 말고 두 내용을 비교해 수동 병합한다.

### 2. 기존 폴더 백업

백업 경로를 만든 뒤 같은 이름의 백업이 없는지 검사하고 이동한다.

백업은 `~/.claude/skills/` 안에 이름을 바꿔 두지 않고 **전용 백업 디렉터리**로 옮긴다.
백업물이 스킬 디렉터리에 남아 있으면 목록을 읽을 때 계속 눈에 걸리고, 나중에
이게 백업인지 실제 스킬인지 헷갈리기 때문이다.

```bash
backup_stamp="$(date +%Y%m%d-%H%M%S)"
backup_root="$HOME/.claude/.custom_skills_backup/$backup_stamp"
backup_path="$backup_root/skills/$skill_name"

mkdir -p "$backup_root/skills"
test ! -e "$backup_path"
mv "$source_path" "$backup_path"
```

백업 폴더가 존재하고 `SKILL.md`를 포함하는지 확인한다.

```bash
test -d "$backup_path"
test -f "$backup_path/SKILL.md"
```

### 3. 저장소로 이관

백업을 그대로 남긴 채 저장소에 복제한다. 복제가 성공하기 전에는 백업을 삭제하지 않는다.

```bash
cp -a "$backup_path" "$repo_path"
```

양쪽 내용을 재귀 비교한다.

```bash
diff -qr "$backup_path" "$repo_path"
```

차이가 없을 때만 다음 단계로 간다. macOS 기본 `cp`(BSD)는 `-a`를 `-pPR`의 별칭으로 지원하며, 이 환경(Darwin 25.5)에서 하위 디렉터리를 포함해 정상 동작하는 것을 확인했다. 다른 환경으로 옮길 때는 `cp -a` 대신 메타데이터를 보존하는 동등한 방법을 쓰되 `diff -qr` 검증은 그대로 수행한다.

### 4. 링크 설치 및 확인

```bash
cd ~/Documents/GitHub/custom_skills   # 저장소를 클론한 경로
bash scripts/install.sh
ls -la ~/.claude/skills
test -L "$HOME/.claude/skills/$skill_name"
readlink "$HOME/.claude/skills/$skill_name"
```

링크가 저장소의 `skills/<name>`을 가리키고 Claude Code에서 정상 동작하는 것을 확인한 뒤에도 백업은 즉시 삭제하지 않는다. 충분히 사용해 데이터가 온전함을 확인한 후 사용자가 직접 보관 또는 삭제를 결정한다.

### 5. 여러 항목을 한꺼번에 옮길 때

`agents/*.md`처럼 파일이 여러 개면 같은 백업 디렉터리 아래에 모아 옮긴 뒤 한 번에 비교한다.
심볼릭 링크는 다른 곳이 관리하는 항목이므로 건너뛴다.

```bash
mkdir -p "$backup_root/agents"
for f in "$HOME"/.claude/agents/*.md; do
  [ -L "$f" ] && continue          # 다른 저장소가 관리하는 링크는 건드리지 않는다
  mv "$f" "$backup_root/agents/"
done

cp -a "$backup_root/agents/." "$repo_root/agents/"
diff -qr "$backup_root/agents" "$repo_root/agents" --exclude=.gitkeep
```

`humanize-korean` 스킬과 그 서브에이전트 12개를 이 절차로 이관했고, `diff -qr`에서
차이가 없음을 확인한 뒤 링크를 설치했다. 실제 사례는 `docs/CONVENTIONS.md`의
체크리스트와 함께 참고한다.

`commands/<name>.md`도 같은 원칙을 적용한다.

## 해제

전체 해제는 저장소 루트에서 다음 인터페이스를 사용한다.

```bash
cd ~/Documents/GitHub/custom_skills   # 저장소를 클론한 경로
bash scripts/install.sh --uninstall
```

`--uninstall`은 다음 안전 규칙을 따라야 한다.

- 이 저장소 내부를 가리키는 심볼릭 링크만 제거한다.
- `~/.claude/skills`, `~/.claude/agents`, `~/.claude/commands`의 실체 파일·실체 디렉터리는 삭제하지 않는다.
- 다른 저장소나 위치를 가리키는 링크도 삭제하지 않는다.
- 상위 디렉터리가 비어도 자동 삭제하지 않는다.
- 제거한 링크와 건너뛴 항목을 각각 출력한다.
- 저장소 원본과 마이그레이션 백업은 삭제하지 않는다.

해제 후 남은 항목을 확인한다.

```bash
ls -la ~/.claude/skills
ls -la ~/.claude/agents
ls -la ~/.claude/commands
```

개별 항목만 수동 해제해야 한다면 먼저 링크와 대상을 확인한 뒤 링크 경로만 제거한다.

```bash
skill_name='your-skill-name'
link_path="$HOME/.claude/skills/$skill_name"
test -L "$link_path"
readlink "$link_path"
unlink "$link_path"
```

`unlink`에는 저장소 원본 경로가 아니라 `~/.claude/` 아래의 확인된 심볼릭 링크 경로를 전달한다. 실체 폴더에는 실행하지 않는다.

## 유지보수 도구

이 저장소를 고치는 사람이 쓰는 도구다. 모두 저장소 루트에서 실행한다.

| 도구 | 하는 일 |
| --- | --- |
| `scripts/install.sh` | 링크 설치와 해제. 옵션은 `--project`, `--bundle`, `--codex`, `--dry-run`, `--uninstall` 이다 |
| `scripts/codex_adapter.py` | `install.sh --codex` 가 부르는 Codex 용 래퍼 생성기 |
| `scripts/check_private.py` | git 이 추적하는 텍스트에서 홈 경로, 이메일, 사용자 발언 인용, 비공개 금지어를 찾는다. 커밋 전에 돌린다 |
| `scripts/selftest_all.sh` | 자기검증을 모두 돌려 `scripts/selftest.expected` 와 대조한다. `--update` 는 기대 파일을 갱신한다 |
| `scripts/scrub/scrub.py`, `sync_upstream.py` | 원본 프로젝트에서 가져올 때 식별자를 치환하고 3방향으로 병합한다 |
| `scripts/skill_smoke.py` | 외부 자료를 참고해 고친 기록을 [`skill-update-log.md`](skill-update-log.md) 에 남기고 스모크 문항을 돌린다. 절차는 [`CONVENTIONS.md`](CONVENTIONS.md) 7절이다 |

치환 규칙 파일(`scripts/scrub/*.local.*`)은 원본 제품의 이름이 들어 있어 git 이 무시한다. 형식은
[`rules.example.tsv`](../scripts/scrub/rules.example.tsv) 를 본다. 금지어 파일(`deny.local.txt`)이 없으면 `check_private.py` 는
금지어 검사를 건너뛰고 그 사실을 알린다.
