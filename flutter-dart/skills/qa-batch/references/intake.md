# 0-pre 일괄 접수

qa-batch 라우터(`SKILL.md`)에서 옮긴 절이다. 진입 B(새 신고 N건)로 들어온 회차에서 0-pre 에 들어가기 전에 읽는다.
문장은 나누기 전 SKILL.md 의 것을 그대로 옮겼다. 다른 문서로 간 절을 가리키는 자리에만 파일 경로를 붙였다.
이 문서의 «경위 G36» 같은 표지는 `references/incidents.md` 의 항목 이름이다. 규칙을 바꾸거나 지우기 전에 그 항목을 먼저 읽는다.
이 문서에서 `qa_case.py` 는 `python3 .claude/skills/qa-defect-loop/scripts/qa_case.py` 이고, `qab/` 는 `.claude/skills/qa-batch/scripts/` 다.

### 0-pre) 일괄 접수 — 신고 N건을 케이스 N건으로 (`qab intake.py`)

> **언제 들어오나**: 사람이 «이번 QA 회차 5건» 을 **신고 문장·스크린샷·시안**으로 건넬 때.
> `batch-candidates` 는 **케이스가 이미 있어야** 답을 낸다 — 신고만 있으면 그 문이 0건을 낸다.
> 그때 「대상이 없다」고 끝내지 마라. 여기가 입구다.

신고를 케이스로 만드는 B1·B2 를 **건마다 `qa-defect-loop` 로** 돌리면, 그게 이 스킬이 없애려던 왕복
그 자체다. **그 절차는 `intake.py` 가 대신 돌린다**(↓ 네 걸음의 1·4 · 경위 G1).

**들어오는 것**

| 무엇 | 어디에 |
|---|---|
| 신고 원문 N건 | 사람이 말한 **그대로**. 요약하면 `new --raw` 가 거부한다(5자 미만) |
| 첨부(시안 렌더 · `.riv` · 화면 녹화) | `docs/designs/handoff/qa-round-<날짜>/inputs/`(gitignore) |
| 기대값의 **출처** | Figma 노드 · 스펙 문단 · 사용자 발언 중 하나. 없으면 그 건은 ⛔ 다 |

**나오는 것** — 케이스마다 `route` 가 `B3` 를 가리키는 상태(= 0a 선스캔에 넣을 수 있는 상태).

**손으로 옮기지 마라 — `intake.py` 가 옮긴다.** 신고 N건을 **접수 명세**(JSON) 한 장에 담고
세 모드를 차례로 돈다. 명세 한 장이 곧 회차 기록이라 다시 돌리면 같은 답이 나온다(멱등).

```bash
source .claude/skills/qa-batch/scripts/env.sh   # 블록마다 — 셸 상태는 호출 사이에 안 남는다
qab intake.py --spec-template > qa-round-<날짜>.json   # 빈 명세(경로만 채운다)
qab intake.py --spec qa-round-<날짜>.json --validate --ledger "$LEDGER"   # ① 명세만 본다
qab intake.py --spec qa-round-<날짜>.json --plan     --ledger "$LEDGER"   # ② 접수 표 + 기기 순회 목록
qab intake.py --spec qa-round-<날짜>.json --apply    --ledger "$LEDGER"   # ④ 원장에 옮긴다
```

| 모드 | 하는 일 | 원장을 쓰나 |
|---|---|---|
| `--validate` | 명세만 검사 — id 형식 · `raw` 길이 · 기대출처 · **종류별 요구** · 파일 실재·형식 | **안 쓴다** |
| `--plan` | 접수 표(사람 승인용) + **기기 순회 목록**(한 빌드로 무엇을 어느 순서로 찍나). 아직 안 찍은 것을 표시한다 | **안 쓴다** |
| `--apply` | `new` → `set-kind`/`set-branch` → `set-expected` → `add-evidence` ×N → `set-sim` → `set-repro` → `set-phase B1/B2 pass` | 쓴다(`qa_case.py` 로만) |

종료코드: `0` 정상 · `1` 막힌 건이 있다 · `2` 명세를 못 읽는다(0건도 여기).

**네 걸음**

1. **접수 표를 먼저 사람과 맞춘다** — `--validate` → `--plan` 이 그 표를 그린다. 다섯 칸은
   id(`<YYMMDD>-<기능>-<증상>`) · 제목 · 기능 · **종류**(`defect`·`change`·`asset`) · 기대출처.
   여기서 사람이 «이건 케이스 아니다» 를 한 번에 걸러내고, 동시에 «이건 결함이 아니라 시안 변경»
   도 가른다(↓ 종류 표).
   접수 표 승인이 «이대로 접수해도 되나» 하나뿐이면 질문 창을 header «간단 확인» 으로 시작하는 한 문항(예/아니오)으로 물어도 된다. 접수 직후 선스캔까지 끝나 0b 배치 계획도 같이 보여 줄 수 있으면 한 문항으로 한꺼번에 묻는다. 건마다 갈리는 물음(이건 케이스 아니다 · 종류 판정 등)이 여럿이면 질문 창이 아니라 결정 페이지로 올린다(`.claude/skills/_shared/decision-page.md` — 질문 창은 훅이 세션의 두 번째 호출부터 막는다).
2. **분류는 병렬** — `qa-defect-triage`(B1) 를 신고 수만큼. 0a 선스캔과 같은 모양이고 **읽기만** 한다. 정의 없이 띄우되 Agent 호출의
   모델과 effort 를 opus·medium 으로 준다(2026-11-27 사용자 결정, `roles.json` 의 triage).
   서버 값이 쟁점이면 여기서 `server-api-smoke-probe` 로 넘겨 그 건을 닫는다.
3. **기기는 단일 레인** — **한 빌드**로 N 화면을 순회하며 캡처한다. 순회는 일반 에이전트(`sonnet`·`medium`)에
   맡기고 오케스트레이터는 지켜본 뒤 재현 여부를 판정한다(`references/delegation.md`). 무엇을 어느
   순서로 찍나는 `--plan` 의 «기기 순회 목록» 이 준다. 케이스마다 빌드를 새로 굽지 않는다
   (4.5·B5 와 같은 규칙 — 그렇게 하면 시간이 N배가 된다). **스크립트는 기기를 안 잡는다.**

   ⚠️ **빌드 define 이 갈리면 그건 한 빌드가 아니다**(경위 G28). 튜토리얼 단계·위젯북·
   프리뷰처럼 `--dart-define` 으로만 만들어지는 상태는 목록 빌드와 **같은 빌드에 못
   담는다**.
   명세의 `build_defines`(`evidence` 에 두면 그 건 전체, `evidence.capture[]` 항목 안에 두면 그 컷만 —
   `{"QA_TUTORIAL_STEP":"bag1"}` 꼴 또는 `["QA_TUTORIAL_STEP=bag1"]`, 표기·키 순서는 접어서 같은 빌드로
   본다)를 적으면 `--plan` 이 define 집합별로 순회 목록을 **그룹**으로 갈라 제목에 「빌드 N회」를
   세고(`#### 빌드 k — KEY=값` / `define 없음(실앱)` / `기기 밖 — 굽지 않는다`), 실앱 그룹을 맨 뒤로 보낸다.
   마지막 빌드가 프리뷰·위젯북이면 다음 담당(4.5·B5)이 **재설치부터** 해야 하니 그 상태도 적어 준다.
4. **원장에 옮긴다** — 찍은 경로를 명세에 적고 `--apply`. 아래가 그 스크립트가 대신 치는 명령이다
   (손으로 칠 일은 없지만 무엇이 일어나는지는 알고 있어야 한다):
   ```bash
   qc --file "$LEDGER" new <id> --title "<신고 요지>" --feature <f> \
      --kind defect|change|asset --raw "<원문 그대로>"
   qc --file "$LEDGER" set-expected <id> --source figma|spec|user --ref <노드·문단> --text "<원래 뭐가 맞나>"
   qc --file "$LEDGER" add-evidence <id> --kind capture         --path <지금 화면>
   qc --file "$LEDGER" add-evidence <id> --kind control_capture --path <정상 쪽>
   qc --file "$LEDGER" add-evidence <id> --kind repro_run --result success --note "<무엇을 했더니>"
   qc --file "$LEDGER" set-sim   <id> <UDID> --device "iPhone 16 Pro"
   qc --file "$LEDGER" set-repro <id> --confirmed true --recipe "<기기·계정·절차>"
   qc --file "$LEDGER" set-phase <id> B1 pass && qc --file "$LEDGER" set-phase <id> B2 pass
   ```
   ⚠️ **`--branch` 를 주지 마라**(경위 G8). 접수 시점엔 브랜치가 없다 — 진짜 브랜치는 0b 가
   `set-branch` 로 박는다. 자리표시자 `dev` 를 넣으면 명세 검사가 막는다.
   ⚠️ **`set-sim` 을 빠뜨리면 `set-phase B2 pass` 가 `I-1` 로 막힌다**(원장은 「시뮬을 켠 적이
   없다」로 읽는다). 그래서 명세의 `sim.udid` 가 필수다 — 최상위에 한 번 주면 전 건이 쓴다.
   ⚠️ `--kind` 를 빼면 `defect` 다 — 그러면 `repro_run` 성공 **2회**와 **실제 이미지** 대조군을
   요구받는다. 시안 변경·자산 교체를 그대로 접수하면 여기서 막힌다(경위 G2).
   B1 이 뒤늦게 종류를 가렸으면 명세의 `kind` 를 고치고 `--apply` 를 다시 돌린다(`set-kind` 가
   나간다). 원장을 손으로 열지 마라.

⚠️ **부분 실패는 정상 경로다.** 3건 중 2건이 막혀도 나머지 1건은 들어가고, 무엇이 왜 막혔는지
표 아래에 나온다. 막힌 건만 명세에서 고쳐 **같은 명세를 다시 돌려라** — 이미 들어간 건은 두 번
안 들어간다(경로가 있는 증거는 경로로, `repro_run` 은 note 에 박힌 `[intake:repro_run#N]`
마커로 가린다).

#### 종류 — 모든 신고가 결함인 것은 아니다 (`cases[].kind`, 사용자 결정 2026-09-21 · G2)

| 종류 | 언제 | 「정상」이 무엇인가 | B2 가 요구하는 것 |
|---|---|---|---|
| `defect`(기본) | 「눌렀더니 죽는다」·「값이 틀리다」 | **앱 화면** — 정상 상태를 만들어 찍을 수 있다 | `repro_run` 성공 **2회** · 대조군은 **실제 이미지** |
| `change` | 「시안이 바뀌었다」(획 두께·버튼 추가) | **Figma 시안** | `repro_run` 성공 **1회** · 대조군은 시안 렌더 |
| `asset` | 「이 파일로 바꿔 달라」(`.riv`·`.svg`) | **납품 파일** | `repro_run` 성공 **1회** · 대조군은 그 **파일 자체**(이미지 아니어도 된다) |

- **키가 없으면 `defect`** 다. 그래서 옛 케이스는 마이그레이션이 0 이고 전과 똑같이 돈다.
- **완화는 두 가지뿐이다** — 재현 횟수와 대조군의 **형식**. 대조군이 **면제되지는 않는다**(면제하면
  「무엇과 비교해 틀렸나」가 사라진다 — 그건 완화가 아니라 검사를 끈 것이다). 면제는 예나 지금이나
  «고치지 않는 결말»(`server_side` 등) 하나뿐이다.
- **「지금 화면」 캡처(`capture`)·수정 후 캡처·주석본은 종류와 무관하게 실제 캡처**다. 무엇이 지금
  이렇고 고치니 이렇게 됐는지는 어떤 종류의 케이스에서도 화면으로 본다.
- `change`·`asset` 이어도 B3~B6 는 그대로다 — 원인(파일:라인) · 회귀 테스트 · 게이트 초록 · 보고서.
- **서버 탓 판정은 기기 재현 대신 프로브다**(경위 G43). B1 이 서버 값임을 프로브 원문으로
  실증했으면 그 화면을 기기에서 여는 것이 **원리적으로 불가능**할 수 있다.
  그런 건은 `set-resolution <case> server_side` 가 B2 를 `na`(note = 프로브 경로)로 발급하고, 대신
  `probe` 증거를 요구한다(없으면 거부 · 신고 `capture` 가 없어도 거부). B6 보고서는 면제가 아니고,
  `validate` I-10 은 B2 `na` 를 «server_side 이면서 프로브가 붙어 있을 때만» 통과시킨다. 접수 명세는
  `reports[].resolution: server_side|not_a_defect`(+`resolution_why` — not_a_defect 는 필수) 로 이 레인을
  탄다: 대조군·재현 횟수·레시피·`sim.udid` 를 안 묻고, `--apply` 가 `new → set-expected → add-evidence
  (capture·probe·log) → set-phase B1 pass → set-resolution` 순으로 친다(B2 는 손으로 안 넘긴다).

  ```bash
  qc --file "$LEDGER" add-evidence    <case> --kind probe --path <응답 원문>
  qc --file "$LEDGER" set-resolution  <case> server_side
  ```

**브랜치 자리표시자를 원장에 넣지 않는다**(경위 G8).

- `new --branch` 는 **선택**이다. 주면 `set-branch` 와 **같은 이름 검사**를 받는다.
- `branch_already_merged` 는 `dev`·`main`·`origin/dev`·`origin/main`·빈값을 **「모른다」(None)로**
  접는다. 자리표시자는 「이미 고쳐졌나」에 아무 답도 못 하기 때문이다.
- ⚠️ **이 완화는 조이는 쪽으로만 흐른다** — `close` 의 `fixed_elsewhere` 는 「그 수정이 정말
  base 에 있나」를 `is True` 로 묻는다. 자리표시자로는 못 닫는다. 실재하는 브랜치·태그·커밋을 `set-branch` 로 적어라.

**종류(`kind`) 키가 없으면 `defect`** 라 기존 케이스는 마이그레이션이 0 이고, `defect` 의
요구는 한 칸도 안 느슨해졌다(경위 G2).
스키마 축이지만 위험이 더 작다(`EVIDENCE_KINDS` 에 한 낱말 추가).
