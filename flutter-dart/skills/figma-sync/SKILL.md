---
name: figma-sync
description: Figma 실측값을 디자인 시스템 상수·snapshot 으로 동기화한다. 'figma 토큰 만료된거같은데 새로 받아서 동기화해줘'. Figma 실측값을 snapshot JSON + design_system Dart 상수로 동기화 (+ 화면 PNG/tree.json 추출). 도구는 이 skill 폴더 안에 내장 — 앱 코드/게이트에 안 잡힘.
---

Figma 가 디자인 SSOT. 이 skill 은 Figma API 에서 실측값을 기계 판독해
**snapshot JSON(git-tracked) → `<design_system_root>/generated/{slug}_tokens.dart` 상수**로 고정한다.
눈대중 금지 — 수치는 항상 snapshot/tree.json 이 ground truth.

도구는 이 스킬 폴더의 `tool/` 에 내장 (기존 사내 `figma_extractor` 도구 이식,
외부 의존성 0개). 자체 pubspec 으로 격리되어 있어 앱 빌드·`flutter analyze`·custom_lint 에 잡히지 않는다.
**생성/삭제 댄스 불필요** — 도구는 여기 상주하고, 산출물만 리포에 남는다.

> **경로 규약.** 도구는 `tool/` 에서 `dart run` 으로 돌기 때문에 cwd 로는 프로젝트를 모른다. 프로젝트 루트는
> `--root <프로젝트>` → 환경변수 `DLP_ROOT` → cwd 위로 `.dlp/config.json` → cwd 위로 Flutter 앱(`pubspec.yaml`+`lib/`)
> 순서로 찾고(`tool/bin/project_paths.dart`), 못 찾으면 exit 64 다. 스킬을 전역(`~/.claude/skills`)에 두고 쓰면 cwd 가
> 프로젝트 밖이라 **늘 `DLP_ROOT` 를 준다.** 아래 `<figma_snapshots>`·`<design_system_root>`·`<private>`·`<figma_config_dir>` 는
> 프로젝트 `.dlp/config.json` 의 값이고(`dlp paths` 로 본다), 없으면 기본값이다.
>
> | 자리표시자 | 설정 키 | 기본값 |
> |---|---|---|
> | `<figma_snapshots>` | `figma_snapshot_dir` | `docs/figma-snapshots` |
> | `<design_system_root>` | `layout.design_system_root` | `lib/design_system` |
> | `<private>` | `private_dir` | `docs/designs`(gitignored) |
> | `<figma_config_dir>` | `figma_config_dir` (`--config-dir` 가 앞선다) | 이 스킬의 `tool/config`(형식 예시 하나만 있다) |
>
> ```bash
> ROOT="$(git rev-parse --show-toplevel)"     # 작업 중인 프로젝트
> FS=<이 스킬 폴더>                            # 예 ~/.claude/skills/figma-sync
> cd "$FS/tool" && export DLP_ROOT="$ROOT"     # 아래 명령은 전부 이 셸에서
> ```

## 사전 조건

- 이 스킬 폴더의 `.env` 에 `FIGMA_TOKEN`(PAT) + `FIGMA_FILE_KEY`(환경변수로 줘도 된다 — `.env` 값이 앞선다). 같은 폴더의 `.gitignore` 가
  이 `.env`(및 `tool/.env`)를 추적에서 빼므로 토큰은 커밋되지 않는다. 세 모드(figma_sync·extract_doc·sync_icons)
  모두 실행 위치에서 위로 `.env` 를 탐색하므로 **스킬 폴더 `.env` 가 우선, 리포 루트 `/.env` 는 fallback** 이다.
  (`tool/` 에서 실행할 때 `tool/.env` 가 있으면 그게 더 우선 — 평소엔 스킬 폴더 `.env` 하나만 둔다.)
- 최초 1회: `cd "$FS/tool" && dart pub get`(생기는 `tool/.dart_tool/`·`tool/pubspec.lock` 은 스킬 `.gitignore` 가 뺀다)
- fvm 환경이면 `fvm dart` 로 실행

### .env 설정 (없거나 키 누락 시)

도구가 토큰 누락 오류 — extract_doc 는 `오류: FIGMA_TOKEN 필요 (.env 또는 환경변수)`(exit 1); figma_sync·sync_icons 는
`FIGMA_TOKEN / FIGMA_FILE_KEY 필요 (.env 또는 환경변수)`(exit 65) — 를 내면 **아래 순서**로 해결한다.

**0. 먼저 메인 워크트리 `.env` 를 복사한다(손 근사 금지).** 스킬을 전역에 두었으면 `.env` 도 한 곳이라 이 단계가 없다.
   스킬을 프로젝트 안(`.claude/skills/figma-sync`)에 두었고 이 워크트리에 `.env`/토큰이 없으면, 메인 워크트리의 스킬 `.env` 를
   그대로 가져온다 — git 이 아니라 **파일 복사**다:
   ```bash
   # tool.worktree_include 가 있으면(dlp paths) — .worktreeinclude 목록(이 .env 포함)을 지금 워크트리로 옮긴다
   python3 <tool.worktree_include> copy            # 메인이 아닌 곳에서: copy --from <그 워크트리 경로>
   # 없으면 직접 복사한다
   MAIN="$(git worktree list --porcelain | head -1 | cut -d' ' -f2)"
   cp "$MAIN/.claude/skills/figma-sync/.env" .claude/skills/figma-sync/.env
   ```
   (스킬 `.gitignore` 로 보호되니 복사해도 커밋 안 됨. 프로젝트 `.claude/settings.json` 이 이 `.env` 를 Read deny 로 막아 두었으면
   Claude 세션에서 `cp` 로 직접 옮기는 것도 막힌다 — 그때는 사람에게 복사를 부탁한다.)
**0b. 그래도 토큰이 없으면 즉시 멈추고 사용자에게 알린다.** "FIGMA_TOKEN 이 이 워크트리·메인 어디에도 없다 — `.env` 에 넣어달라"고 요청하고 **대기**한다. ⛔ **토큰이 없다고 Figma 값을 손으로 추정·근사(hand-authored SVG·CustomPaint·tree.json bbox 눈대중)하지 말 것** — `ref.app_rules`(기본 `AGENTS.md`)의 "Figma 벡터는 SVG export만" 위반이다(도구가 막힌 것 ≠ 사람이 막힌 것; 물으면 대개 즉시 받는다).

**최초 발급(메인에도 없을 때)** 은 아래대로:

1. 이 스킬 폴더에 `.env` 파일을 만들고 두 줄을 넣는다(아이콘 동기화를 쓰면 `FIGMA_ICON_FRAME` 도):
   ```
   FIGMA_TOKEN=figd_여기에_본인_PAT
   FIGMA_FILE_KEY=<디자인 파일 키>
   # FIGMA_ICON_FRAME=<아이콘 프레임 노드 id>   # 모드 3. 예 1:2
   # FIGMA_ICON_SKIP=<렌더 불가 노드 id,...>    # 모드 3. 선택
   ```
   - `FIGMA_FILE_KEY` 는 Figma URL 의 `/design/<이 구간>/...`. (extract_doc 는 `--url` 로 주면 생략 가능.)
2. **PAT(Personal Access Token) 발급**: Figma 로그인 → 좌상단 계정 → **Settings → Security →
   Personal access tokens → Generate new token**. 스코프는 **File content = Read-only** 면 충분(나머지 No access).
   생성 직후 `figd_...` 가 **한 번만** 보이니 즉시 복사해 위 `FIGMA_TOKEN` 에 붙인다.
3. 토큰은 비밀이다 — `.env` 는 위 `.gitignore` 로 보호되지만, 값 자체를 채팅·커밋·로그에 노출하지 말 것.

## 모드 1: 토큰 동기화 (디자인시스템 적용의 본명)

```
/figma-sync {slug}
```

⚠️ **판정에 쓰기 전에 스냅샷이 낡았는지 먼저 본다.** `<figma_snapshots>/{slug}.json` 첫머리의
`fetchedAt` 이 디자이너가 말한 DS 갱신일보다 오래됐으면 그 값은 **지금 시안이 아니다** — QA 분류가
그걸 정본으로 믿고 「이미 맞다」로 접는 일이 실제로 있었다. 오래됐으면 분류·수정보다
**재동기화가 먼저**고, 그 첫 커밋은 코드가 아니라 스냅샷 diff 다.

⚠️ **같은 값이 Figma 안에서도 두 자리에 있다.** 파운데이션 스와치(이 도구가 동기화하는
자리)와 컴포넌트 카탈로그가 **서로 다른 값**을 들 수 있다. 예: stroke-2 가 카탈로그엔
`rgba(0,0,0,0.2)`, 스와치엔 `#DDDDDD` 솔리드이고 앱 토큰·화면 시안은 스와치 쪽인 경우다. 인용할 땐
어느 자리에서 읽었는지 노드 id 와 함께 적어라.

⚠️ **스와치의 칠과 바로 옆 표 글자가 다를 수 있다.** 이 도구는 칠만 읽는다. stroke-2 다크 칸은 글자가
«Neutral0, 20%» 인데 칠은 stroke-2 변수에 연결된 `#F0F0F0` 20% 다. 디자이너가 가독성
때문에 일부러 그렇게 둔 칸이면 Figma 는 그대로 두고, 앱은 글자를 따른다.
이렇게 **글자를 따르기로 정한 칸만** config `labelFills` 로 선언한다(형식·거부 조건: `tool/config/README.md`).
생성 파일이나 snapshot 을 손으로 고치면 drift 테스트가 막는다.
반대 방향도 있다. 원색 칸(예: Neutral900)의 변수와 표 글자(«#111111»)는 고쳐졌는데 견본 사각형만
변수 없는 맨 칠 `#222222` 로 남는 경우다. 원색 칸이 변수에 안 묶여 있으면 재동기화해도 값이 안 바뀌니, 미리보기에서
원색 칸이 그대로인지 따로 본다.

1. **Role map 확인**: `<figma_config_dir>/figma-snapshot-{slug}.json` 존재 확인.
   없으면 사용자에게 Figma URL(또는 node ID들)을 받아 role map 초안 작성 → 사용자 검토 후 진행.
   (작성법: [`tool/config/README.md`](tool/config/README.md) · 예시 [`figma-snapshot-example.json`](tool/config/figma-snapshot-example.json))
2. **실행**:
   - 실제로 쓰기 전에 차이부터 본다. `--dry-run` 은 차이가 아니라 새 스냅샷 전체를 표준 출력에 찍으니, 스크래치패드 파일로 받아
     지금 `<figma_snapshots>/{slug}.json` 과 `diff` 한다. `fetchedAt` 줄은 늘 다르니 뺀다.
   - 차이는 더함·값 바뀜·이름 바뀜·삭제로 갈라 보고한다. config 의 화면·요소 이름을 바꾸거나 빼면 생성 상수도 이름이 바뀌거나
     사라지므로, 쓰기 전에 그 상수의 사용처를 `rg` 로 앱 코드(`lib/`)와 테스트 루트(기본 `test/`)에서 찾아 파일 목록을 함께 적는다.
   ```bash
   cd "$FS/tool" && export DLP_ROOT="$ROOT"
   dart run bin/figma_sync.dart --slug {slug} --dry-run   # 미리보기
   dart run bin/figma_sync.dart --slug {slug}             # 실제 생성
   ```
3. **산출물**:
   - `<figma_snapshots>/{slug}.json` — 기계 SSOT (git-tracked, PR 리뷰는 이 diff 로)
   - `<design_system_root>/generated/{slug}_tokens.dart` — `abstract final class {Slug}Tokens` 상수
4. **변경 요약**: `git -C "$ROOT" diff <figma_snapshots>/{slug}.json` 으로 Figma 변경점 보고.
5. **적용 원칙**: 위젯/테마 코드는 raw 숫자 하드코딩 대신 생성된 토큰 상수 참조.
   생성 파일은 "DO NOT EDIT" — 값 바꾸려면 Figma 수정 후 재실행. Figma 는 두고 표 글자를
   따르기로 정한 칸만 config `labelFills` 로 돌린다(위 ⚠️).
   기존 `tokens.dart`(ThemeExtension 등)와의 연결은 사람이 작성하는
   design_system 코드에서 토큰 상수를 참조하는 방식으로.

Exit codes: 0 성공 · 2 노드 미해석(fail-closed, snapshot 미작성) · 64 사용법·프로젝트 루트 못 찾음 · 65 토큰·파일 키 누락 · 66 Figma API 에러 · 67 config 결함.

## 모드 2: 화면/문서 추출 (PNG + tree.json + md)

시각 레퍼런스가 필요할 때 (구현 전 화면 확인, 디자인 비교):

```bash
cd "$FS/tool" && export DLP_ROOT="$ROOT"
dart run bin/extract_doc.dart --url "https://www.figma.com/file/...?node-id=..." --dry-run
dart run bin/extract_doc.dart --url "..."        # 실제 추출
# 또는 --page "페이지명" / --node "1:2"
# --out 을 주면 거기로(상대 경로는 tool/ 기준이니 절대 경로로 준다)
```

- 출력: `<private>/{slug}/` 에 frame 당 `*.png + *.tree.json + *.md (+ texts.json, typography.md)`
- `--dry-run` 으로 frame 개수/크기 먼저 확인. 8000px 초과 대형 frame 은 sub-frame 분해
  (`--node` 로 개별 추출) 권장.
- **`--url`/`--node` 는 SECTION 을 주는 게 기본이다.** FRAME 을 직접 주면 도구가 그 프레임의 *하위* 프레임들을
  추출 대상으로 잡아 정작 그 프레임에 붙은 어노테이션·정책을 놓친다.
- **📌 Dev Mode 어노테이션은 md 맨 위 `## 📌 Figma Dev Mode 어노테이션` 섹션 + tree.json `annotations` 에 나온다.
  기획 정책이 여기에만 적힌 경우가 많으니 구현 전 반드시 읽어라.** 어노 host 는 TEXT 가 아닌 게 대부분이라
  (host 의 다수가 VECTOR/FRAME/INSTANCE 다) `texts.json` 을 아무리 grep 해도 안 나온다 —
  **"texts.json 에 없음 ≠ Figma 에 없음"**(기존 Do NOT 의 "`AppIcons` 에 없음 ≠ 자산 없음"과 동형).
  옛 도구로 뽑은 추출물엔 이 섹션이 없다(도구가 버렸음) → 그때 산출물은 **재추출해야 정책이 온전하다**.
- tree.json 의 TEXT 노드에 `fakeBold` 필드가 있으면 일반 Text 대신 stroke 로 굵기를 흉내낸
  디자인이므로 구현 시 주의.

## 모드 3: 아이콘 동기화 (DS 아이콘 프레임 → 에셋 + manifest + AppIcons)

DS 아이콘 프레임(원본: ② Theme > Icon `icons/normal`)의 COMPONENT_SET 변형들을 단색은 SVG, 멀티컬러는 PNG 1x/2x/3x 로
추출해 기계 동기화 체인에 넣는다 (codex 평가 M9 해소). 프레임 노드는 `--frame=<nodeId>` 나 `.env` 의 `FIGMA_ICON_FRAME` 으로
준다(없으면 exit 64). 렌더 불가로 뺄 노드는 `--skip=<id,...>`/`FIGMA_ICON_SKIP`, 멀티컬러 접두는 `--multicolor-prefix=`(기본 `sns_`).

```bash
cd "$FS/tool" && export DLP_ROOT="$ROOT"
dart run bin/sync_icons.dart --dry-run   # 디스크 대비 추가/삭제/이름변경/보존 예상만 출력
dart run bin/sync_icons.dart             # 실제 동기화
dart run bin/sync_icons.dart --adopt=<이름,...>   # 같은 이름의 수기 아이콘을 DS 쪽이 넘겨받게 한다
# DS 프레임 밖 아이콘 하나만 보충(다른 Figma 파일 등) — manifest·AppIcons 의 기존 항목은 그대로 둔다
python3 bin/export_supplemental_icon.py --file <파일 키> --node <id> --name <snake_이름> [--multicolor]
```

- **DS 프레임 밖 수기 아이콘은 지우지 않는다**. 기존 manifest 에 있고 nodeId 도 이름도
  프레임에 없는 항목은 파일·manifest 항목(note 포함)·`AppIcons` 주석을 그대로 옮겨 적는다. dry-run 의
  «보존(DS 밖)» 목록이 그 대상이다. 수기 아이콘과 같은 이름이 DS 프레임에 새로 생기면 도구가 exit 2 로
  멈춘다. 두 모양을 대조해 DS 쪽을 정본으로 삼기로 정했을 때만 `--adopt=<이름>` 을 준다.

- **산출물**:
  - `assets/icons/{,2.0x/,3.0x/}{name}.{svg,png}` — 단색 SVG 1장 · 멀티컬러 PNG scale 1/2/3 (고아 파일은 자동 삭제)
  - `<figma_snapshots>/icons.manifest.json` — SSOT (nodeId·세트·변형·크기·FNV-1a64)
  - `<design_system_root>/app_icons.dart` — `AppIcons` 카탈로그 (DO NOT EDIT, dart format 적용)
- **이름 정규화 규칙**: `bin/sync_icons.dart` 헤더가 SSOT (app_icons.dart 헤더에도 동일 문서화) —
  세트 kebab→snake, `Property 1=Default` 무접미사, 변형 `_<값>` 접미사, 세트명==변형값 축약,
  동명 충돌 `_<가로px>` 접미사, `_blank`/문서 프레임/렌더 불가 노드(`--skip`) 제외.
- **무결성**: 프로젝트에 무결성 테스트(원본 `<test_root>/design_system/app_icons_test.dart`)가 있으면 manifest ↔ 카탈로그 ↔ 디스크
  (FNV-1a 전수)를 대조한다 — 아이콘을 수기로 바꾸면 테스트가 깨진다. 재동기화로 해결. 없으면 첫 동기화 때 만들자고 제안한다.
- Figma images API 가 null 을 반환하는 노드는 스킵 + stderr 기록 (50개 배치, 실패 1회 재시도).

## 산출물 취급

| 경로 | git | 비고 |
|---|---|---|
| `<figma_snapshots>/*.json` | ✅ 커밋 | 기계 SSOT — PR diff 리뷰 대상 |
| `<design_system_root>/generated/*_tokens.dart` | ✅ 커밋 | 생성물이지만 빌드 입력이므로 커밋 |
| `<figma_snapshots>/icons.manifest.json` | ✅ 커밋 | 아이콘 SSOT — 무결성 테스트가 해시 대조 |
| `assets/icons/**`, `<design_system_root>/app_icons.dart` | ✅ 커밋 | sync_icons.dart 생성물 (빌드 입력) |
| `<figma_config_dir>/figma-snapshot-*.json` | ✅ 커밋(프로젝트 저장소) | role map — 노드 ID 가 든 프로젝트 데이터. 스킬 저장소에는 예시만 |
| `<private>/**` (PNG/tree.json) | 상황별 | 스펙 근거로 쓰면 커밋, 일회성 확인이면 미커밋 |
| `.env` | ❌ 금지 | gitignored |
| `tool/.dart_tool/`, `tool/pubspec.lock` | ❌ | 스킬 `.gitignore` / 로컬 전용 |

## 주의

- 게이트(`dlp gates`)는 이 도구를 건드리지 않는다 — 프로젝트 안에 두면 analyzer 가 숨김 폴더(`.claude/`)를 스캔하지 않고, 전역에 두면 프로젝트 밖이다. 자체 pubspec 으로 패키지도 분리됨.
- 토큰을 생성했으면 게이트 실행 전 `dart format <design_system_root>/generated/` 1회 (생성기 출력이 포맷과 다를 수 있음).
- Figma file key 가 디자인시스템 파일과 다른 파일이면 `.env` 의 `FIGMA_FILE_KEY` 교체 후 실행.
