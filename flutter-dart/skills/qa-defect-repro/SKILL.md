---
name: qa-defect-repro
description: "B2 — QA 현상이 나오는 조건을 시뮬레이터에 만들어 결함·대조군 캡처를 남긴다. 호출은 qa-defect-loop 라우터나 'B2' 지목뿐. 일반 재현 요청은 qa-defect-loop. B2 — QA 가 말한 현상이 나오는 조건을 시뮬레이터에 직접 만들어 «내 눈으로» 재현하고, 결함 캡처와 대조군(정상) 캡처를 같이 남기는 단계. 재현이 안 되면 다음으로 못 넘어간다(추측 수정 차단). 에러 표면·목 데이터·계정 상태·시계·생체인증처럼 «그 조건을 어떻게 만드나» 의 검증된 레시피를 references/repro-environment.md 로 갖고 있다. **호출 경로는 둘뿐이다** — qa-defect-loop 라우터가 B2 로 보낼 때, 또는 사람이 'B2'·'qa-defect-repro' 라고 단계를 콕 집을 때. 'QA 신고 재현해줘' 같은 일반 문장은 **qa-defect-loop** 가 받는다. 어느 기능인지 찾는 건 qa-defect-triage(B1), 원인·계획은 qa-defect-diagnose(B3)."
---

# /qa-defect-repro — 조건을 만들어 재현하고, 결함 + 대조군을 캡처한다 (B2)

> 정책: git 상태 변경 금지. 이 단계에서 **코드를 고치지 않는다** — 고치면 재현이 오염된다.
> 정책: 파괴적 액션(회원탈퇴 최종 제출 등)은 sim 에서 누르지 않는다. 위젯/cubit 테스트로 대체.
> 정책: 다른 세션이 쓰는 시뮬을 뺏지 않는다. UDID 를 하나 골라 케이스에 고정한다(`set-sim`). 사용자가 허락한 기기는 케이스를 닫을 때까지 다시 묻지 않는다(`docs/project-guide/worktree-lifecycle.md` «사용자가 허락한 기기»).
> 이 문서에서 `qa_case.py` = `python3 .claude/skills/qa-defect-loop/scripts/qa_case.py` (긴 경로를 매번 쓰지 않는다).

## 이 단계의 계약

**재현 = 같은 절차로 두 번 나온다.** 1회만 나오면 `flaky` 로 기록하고 그 사실 자체를 결과로 남긴다
(우연·타이밍일 수 있다 — "한 번 봤다"로 원인을 단정하면 엉뚱한 곳을 고친다).

**대조군 없이는 결함이 아니다.** "정상은 이렇다"를 같은 빌드·같은 화면에서 찍어야 한다.
정상 상태를 만들 수 없으면(그 화면이 늘 그 모양이면) **정상의 정의는 B1 의 `expected` 출처**로 대신하고,
그 사실을 노트에 남긴다 — 하지만 그때도 Figma 정본 렌더를 대조군으로 뽑아 둔다.

### ⚠️ 케이스 종류가 이 계약의 «양» 을 가른다 (`cases[].kind`)

| 종류 | 「정상」이 무엇인가 | 재현 | 대조군(`control_capture`) |
|---|---|---|---|
| `defect`(기본·키 없으면 이것) | 앱 화면 | 성공 **2회** | **실제 이미지**(PNG·JPG…) |
| `change` 디자인 변경 | Figma 시안 | 성공 **1회** | 시안 렌더(이미지가 아니어도 된다) |
| `asset` 자산 교체 | 디자이너가 준 **납품 파일** | 성공 **1회** | 그 **파일 자체**(`.riv`·`.svg`) |

왜 가르나: 「획을 2px→1.5px 로」·「이 riv 로 바꿔 달라」 같은 신고는 **정상 화면이 존재하지 않는다.**
정상이 파일이거나 시안이라 대조군을 찍을 수가 없고, 「두 번 해 보면 두 번 다 나온다」가 성립할
현상도 없다(지금 화면은 늘 그 모양이다). 이 구분이 없으면 그런 신고는 접수에서
탈락한다.

**느슨해지는 것은 둘뿐이다.** ①재현 횟수 ②대조군의 **형식**.
- 대조군 **자체는 면제되지 않는다** — 면제는 «고치지 않는 결말»(`server_side` 등) 하나뿐이다.
- **「지금 화면」 캡처(`capture`)·수정 후 캡처·주석본은 종류와 무관하게 실제 캡처**다.
- `defect` 의 요구는 한 칸도 안 바뀌었다.

기획서 대조 표시(`.claude/skills/_shared/spec-diff-marks.md`)는 하지 않는다. 이 단계는 아무것도 바꾸지 않는다.

## 절차 (순서 고정)

### 0) 준비 — 도구 preflight · 시뮬 고정 · 빌드 define

```bash
python3 -c "import PIL; print('Pillow', PIL.__version__)"   # 주석·대조 이미지 도구가 쓴다
```
여기서 없으면 **지금 알린다** — 보고서(B6) 마지막에 처음 터지면 캡처를 다 찍고 나서 막힌다.
이 확인과 아래 부팅 기기 조회는 서로 기다릴 이유가 없으니 한 스크립트에서 함께 돌린다. 기기를 고른 뒤 `set-sim` 만 따로 친다.

```bash
xcrun simctl list devices | grep Booted           # 부팅된 기기
python3 .claude/skills/qa-defect-loop/scripts/qa_case.py set-sim <id> <UDID> --device "iPhone 16 Pro"
```
빌드는 **QA_MODE 를 반드시 넣는다**(없으면 marionette 가 안 붙어 재빌드 3분을 또 태운다):
```bash
flutter run --flavor dev \
  --dart-define-from-file=config/dev.json \
  --dart-define-from-file=config/dev.secrets.json \
  --dart-define=QA_MODE=true -d <UDID>
```
`config/dev.secrets.json` 이 없으면 설정·계정이 401 로 빈 화면이 된다(가짜 결함).

### 1) B1 가설을 위에서부터 태운다

가설 1개 = 시도 1회. **시도마다 기록한다**(성공이든 실패든 — 이게 재현 횟수의 유일한 출처다):
```bash
python3 .claude/skills/qa-defect-loop/scripts/qa_case.py add-evidence <id> --kind repro_run --result fail  --note "가설1: 캐시 — 재진입해도 안 나옴"
python3 .claude/skills/qa-defect-loop/scripts/qa_case.py add-evidence <id> --kind repro_run --result success --note "가설2: 펼침 상태 — 재현"
```
성공 기록이 2건 미만이면 `--confirmed true` 자체가 거부된다(플래그만 켜서 넘어가는 길을 막았다).
`change`·`asset` 케이스는 그 문턱이 **1건**이다(↑ 종류 표) — 거부 메시지가 `kind=` 를 같이 찍는다.
3회 실패하면 라우터가 STOP 한다 — 추측 수정으로 넘어가지 말고 **사용자에게 조건을 묻는다**
(어느 계정 / 어느 기기 / 어느 빌드 / 그 직전에 뭘 했는지 / 매번인지 가끔인지).

⚠️ **캡처를 찍기 전에 디렉터리를 만들어라** — `simctl io … screenshot` 은 상위 디렉터리를
만들어 주지 않고, `qa_case.py new` 도 경로 문자열만 기록한다. 안 만들면 첫 캡처가 죽고
그다음 `add-evidence` 가 «증거 파일이 실재하지 않는다» 로 또 막힌다.

```bash
mkdir -p docs/designs/handoff/qa-cases/<id>
```

조건을 만드는 법은 → **`references/repro-environment.md`** (에러 표면 주입·목 데이터·계정 게이트·
시계·생체인증·딥링크·강제종료·오프라인). 거기 있는 걸 즉흥으로 다시 발명하지 마라.

### 2) 관측 도구를 현상에 맞게 고른다 ← 여기서 가장 많이 속는다

| 현상 | 쓸 것 | 스크린샷을 쓰면 안 되는 이유 |
|---|---|---|
| 정적인 화면·레이아웃·색 | `simctl io <UDID> screenshot` | — |
| **토스트·스낵바(1.5초)** | 콘솔 로그 + `recordVideo` → ffmpeg 프레임 추출 | 스크린샷 왕복이 3~4초라 대부분 놓친다 |
| **화면 전환·애니메이션** | 녹화 + `timeDilation` 으로 늦춰 찍기 | 1× 는 250ms 전환이 실프레임 3장으로 접힌다 |
| 탭이 먹었나/안 먹었나 | `flutter run` 콘솔 `debugPrint` 로그 | 화면만 봐선 «안 닿음»과 «무시됨»이 같다 |
| 위젯 위치·크기 | `ui_describe_all`(a11y bounds) | 눈대중 금지. 단 a11y ≠ paint 경계 |
| 실기에서만 나는 현상 | `/device-capture` | 시뮬은 release/profile 을 못 돈다 |
| 버벅임·발열·«느리다»처럼 렌더 비용이 의심될 때 | QA 확장 `<qa-extension>.rebuildTally` 로 그 조작 구간의 다시 그려진 수(`rebuilt`)를 재서 `add-evidence --kind log --note "rebuildTally rebuilt=<수> · 구간: <조작>"` 로 적는다 — B4·B5 가 비교할 «수정 전 값»이 된다. ⚠️ `repro_run` 으로 적지 마라 — 재현 시도 횟수에 섞여 «재현 2회»·«3회 실패 STOP» 판정이 틀어진다. 절차 = `docs/project-guide/impl/rebuild-measure.md` | 리빌드 수는 화면에 안 보인다 |

⚠️ `dart:developer log()` 는 이 환경의 콘솔에 **안 잡힌다** — 진단 로그는 `debugPrint`.

### 3) 캡처 — 결함 · 대조군 · 문맥 셋

`docs/designs/handoff/qa-cases/<id>/` 에 **뜻이 보이는 이름**으로 저장한다:
`01_defect_<상태>.png` · `02_control_<정상상태>.png` · `03_context_<진입경로>.png`.

```bash
python3 .claude/skills/qa-defect-loop/scripts/qa_case.py add-evidence <id> --kind capture \
  --path docs/designs/handoff/qa-cases/<id>/01_defect_open.png --note "펼침 상태 — 테두리 옅음"
python3 .claude/skills/qa-defect-loop/scripts/qa_case.py add-evidence <id> --kind control_capture --path ...02_control_closed.png --note "닫힘(정상)"
```
경로가 실재하지 않으면 원장이 거부한다(없는 파일을 증거로 적는 사고 차단).

`change`·`asset` 이면 대조군 자리에 **디자이너가 준 것 그대로**를 넣는다 — 시안 렌더 PNG 든
납품 `.riv`/`.svg` 든 된다(`docs/designs/handoff/qa-round-<날짜>/inputs/` 에 두고 가리킨다).
⚠️ 그래도 **빈 파일은 거부된다** — 형식을 못 정할 뿐 「증거가 아니다」는 정할 수 있다.
⚠️ `defect` 케이스에 이미지가 아닌 파일을 넣으면 그대로 막힌다(`실제 이미지여야 한다`).
그 신고가 정말 결함이 아니면 `set-kind` 로 종류를 고쳐라 — 파일을 이미지로 바꿔 우회하지 마라.

### 4) 재현 확정

두 번 나왔으면:
```bash
python3 .claude/skills/qa-defect-loop/scripts/qa_case.py set-repro <id> --confirmed true --recipe "dev+QA_MODE 빌드 → 설정 > 약관 > 항목 탭 → 펼침 상태에서 select 테두리 관찰"
python3 .claude/skills/qa-defect-loop/scripts/qa_case.py set-phase <id> B2 pass --note "2/2 재현, 대조군 확보"
```

그리고 **`docs/project-guide/qa-cases/<id>/case.md` 에 `## 2b. 재현` 절을 이어 쓴다**
(원장의 `--recipe` 와 같은 내용 — B3 도식·B4 시나리오 저자가 읽는 것은 이쪽이다.
저자는 `qa_case.py` 를 못 돌리므로 원장만 채우면 그에게는 빈손이다).

**결말이 이미 «고치지 않는 쪽»으로 정해진 케이스**(B1 에서 `set-resolution server_side` 등)는
성공 1회 + 캡처 1장이면 된다(대조군 **면제**). 그래도 **화면을 한 번은 본다** — 서버 응답만 보고 닫지 않는다.
**`change`·`asset` 은 이것과 다르다** — 횟수만 1회로 줄고 대조군은 그대로 요구된다(형식만 넓어진다).
레시피는 **다른 사람이 그대로 따라 할 수 있게** 쓴다(내가 아는 맥락을 생략하지 마라).

## 강제 / 금지

- **재현 못 했으면 B2 통과 금지.** 원장이 거부한다(I-1). 재현 없이 고치면 증상이 안 사라지고,
  더 나쁘게는 **다른 걸 고쳐 놓고 고쳤다고 보고**하게 된다.
- **대조군 없이 통과 금지.** 면제는 «고치지 않는 결말» 하나뿐이다 — `change`·`asset` 은 면제가
  아니라 **형태가 바뀌는 것**이다(시안 렌더·납품 파일).
- **코드 수정 금지** — 로그 한 줄을 임시로 넣어야 하면 그 사실을 노트에 남기고 B2 끝에 되돌린다.
- **파괴적 액션 실행 금지**(탈퇴 최종 제출·전체 삭제). 직전까지만.
- **다른 세션의 시뮬 침범 금지.** 같은 UDID 를 두 세션이 쓰면 설치가 서로 덮여 **가짜 결함**이 관측된다.
- **재빌드 전에 `flutter clean` 이 필요한 경우가 있다** — 기기↔시뮬을 번갈아 빌드했으면
  native_assets 슬라이스가 섞여 스플래시에서 죽는다(로그는 Firebase 오류만 남아 원인을 가린다).
