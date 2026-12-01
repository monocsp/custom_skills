---
name: qa-defect-loop
description: "QA 가 말한 현상 한 줄을 재현→원인→수정→격리검증→전후 보고서까지 굴린다. '이거 왜 이래', '이 현상 고쳐줘', '재현해서 고쳐줘'. 여러 건이면 qa-batch. QA 가 말한 «이런 현상이 나요» 한 줄을 «재현 → 원인 → 수정 → 격리검증 → 사람이 읽는 전후 보고서» 까지 끝까지 굴려주는 결함 처리 총괄(라우터). 각 단계를 직접 하지 않고 케이스 원장(docs/renew-guide/qa-cases/cases.json — scripts/qa_case.py 가 읽음)을 근거로 «이 신고가 지금 어디까지 왔나» 를 판정해 다음 단계 스킬을 대신 부르고, 재현 증거·대조군·사람 결정(⛔)·게이트 초록·B5 종료 조건(라운드마다 격리 검증자 2명·최대 3라운드, 검증 정책 표지 케이스는 3라운드에도 HIGH 면 원인 분석 뒤 4라운드)·마무리 정리만 강제한다. 트리거 — QA 신고 현상을 말하며 '이거 수정하자'·'이거 왜 이래'·'이 현상 고쳐줘'·'QA에서 이렇게 나왔어'·'재현해서 고쳐줘', 그리고 '그 케이스 다음 뭐 해'·'지금 어느 단계야'·'열린 QA 케이스 보여줘'. 스크린샷 한 장만 주고 '이거 왜 이래?' 라고 해도 여기서 시작한다(그 판정이 서버 값 문제로 끝나면 server-api-smoke-probe 로 넘긴다). 새 기능을 계획부터 만드는 develop-looping-process 와 다르다 — 이쪽은 이미 나온 화면에서 관측된 증상이 입구다."
---

# /qa-defect-loop — QA 신고 1건을 재현·수정·검증·보고까지 굴리는 총괄(라우터)

> 정책: 이 스킬이 도는 동안 git 상태 변경 금지 — checkout/switch/branch/commit/stash/push 안 한다. 예외는 B3·B4 담당을 띄우기 전에
> 본 세션이 자기가 바꾼 파일(원장 등)을 커밋하는 것과, B4 담당이 지금 브랜치에 코드를 커밋하는 것이다(↓ «B3·B4 는 단계 담당이 한다»).
> 정책: 범위는 신고된 그 현상만. 곁가지 결함을 발견하면 **새 케이스로 올리고** 이 케이스를 부풀리지 않는다.
> 정책: 자기 수정을 자기가 "됐다" 판정 금지 — B5 검증은 격리 에이전트 ≥2 다수결(자평 금지).
> 정책: 사용자가 콕 집어 말한 현상·기대값을 혼자 "정상이다"로 닫지 않는다. 이견이면 ⛔BLOCK 으로 올린다(AGENTS.md Explicit user request contract).
> 정책: 시작 전에 기억 허브 hub-verification-agents.md 를 읽는다.

## 무엇 — 역할 한정

**라우터다.** 각 단계가 "무엇을 어떻게" 하는지는 아래 단계 스킬이 갖고 있다. 여기서는
**지금 어느 단계인지 판정 → 그 스킬 호출 → 게이트·증거·수렴 기록**만 한다. 절차를 여기 복붙하지 않는다.

| 단계 | 스킬 | 한 줄 | 이 단계가 못 하면 생기는 사고 |
|---|---|---|---|
| **B1** | `qa-defect-triage` | 어느 기능·어느 위젯인가, **원래는 뭐가 맞나(출처 포함)**, 앱 탓인가 서버 탓인가, 재현 가설 | 엉뚱한 화면을 고친다 / 지어낸 "정상"으로 고친다 |
| **B2** | `qa-defect-repro` | 시뮬에 그 조건을 만들어 **내 눈으로 재현**하고 캡처 + **대조군(정상) 캡처** | 재현 못 한 채 추측 수정 → 증상이 안 사라짐 |
| **B3** | `qa-defect-diagnose` | 캡처에 **표시**, 현상 도식화, 근본 원인(파일:라인), 수정 상세계획, 사람 결정 ⛔. **진단은 단계 담당이 한다** | 증상을 원인으로 오인해 표면만 고침 |
| **B4** | `qa-defect-fix` | 수정 + 회귀 테스트(RED→GREEN) + 게이트. 서브에이전트가 QA 시나리오를 **수정 전에** 저작. **수정은 단계 담당이 한다** | 회귀가 fail-open · 시나리오가 구현에 물듦 |
| **B5** | `qa-defect-verify` | 격리 에이전트가 시나리오·엣지를 실빌드에서 돌려 다수결 판정. **시뮬 하나로 한 명씩 직렬**(사이에 재설치) | 자평으로 닫음 · 단발 통과 · 시뮬 여러 대로 기계 마비 |
| **B6** | `qa-defect-report` | 전/후 캡처·도식·원인·수정으로 **사람이 읽는** 종합 보고서 + 증거 무결성 게이트 | 근거 없는 보고서 |

재사용(그대로 호출): `server-api-smoke-probe`(B1 서버/앱 판정) · `figma-sync`(기대값 실측) ·
`visual-verify`(픽셀 정합이 쟁점일 때 — **§1~5 대조까지만**, §6 수정은 부르지 않는다: 고치는 건 B4 소유) ·
`sim-biometric` · `device-capture`(실기 전용 현상) ·
`sim-video-record`(짧은 연출) · `korean-writing`(산출 문구 — B6 보고서 본문은 `korean-writer` 에이전트) · `macmini-local-ci`(게이트) · `pr`(머지).

기획서(Figma)와 다르게 고치거나 기획서에 없는 동작을 만들면 B1·B3·B4 에서 `case.md` 의 «기획서 대조» 표에 적고, B5 가 빠진 줄을
지적하고, PR 본문과 B6 보고서에 옮긴다. B2 재현은 아무것도 바꾸지 않아 표시하지 않는다(`.claude/skills/_shared/spec-diff-marks.md`, 사용자 결정 2026-11-19).

## B3·B4 는 단계 담당이 한다

B3 원인 찾기와 B4 수정은 본 세션이 직접 하지 않는다. 단계마다 `qa-batch-fixer` 정의를 Agent 로 새로 띄워 맡기고, 담당은 결과 파일만
돌려준다(2026-11-25 «Claude 설정 결정 3차» T3, 사용자 답 a «B3·B4 를 맡긴다»). 값은 qa-batch 1·3단계와 같다. B3 진단은 `model: "opus"`·
`effort: "high"`, B4 수정은 `model: "opus"`·`effort: "xhigh"` 다. 본 세션은 사람과의 대화와 ⛔, 원장 기록, 게이트, 검증자 띄우기,
B1·B2·B5·B6 을 그대로 한다.

왜 맡기나. 같은 날 한 건 루프 세션 9개를 쟀더니 B3·B4 에서 본 세션이 쓴 160.5달러 가운데 116.0달러(72%)가 다시 읽기였다. 본 세션의
문맥이 원인 추적과 수정의 읽기로 커지면 뒤의 모든 호출이 그만큼을 다시 읽는다. 맡기면 루프마다 7~10달러쯤 줄 것으로 어림했고, 다음
실제 케이스에서 다시 잰다. 무엇을 어디에 남기나는 [`_shared/stage-lead.md`](../_shared/stage-lead.md) «첫 적용 때 남길 것»(QA 절)에 있다.

담당에게 줄 계획·pack·spec 은 `scripts/stage_lead.py prepare --stage diagnose|fix --case <id>` 한 줄로 만든다. 절차와 거부 조건,
멈췄을 때의 길은 [`_shared/stage-lead.md`](../_shared/stage-lead.md) «QA 결함 루프의 B3·B4» 가 정본이고, 단계별 차례는 `qa-defect-diagnose`·
`qa-defect-fix` 의 첫 절에 있다. `Agent` 도구가 없는 환경이면 본 세션이 두 스킬의 절차를 직접 한다.

## 상태 머신 — SSOT · 도구

- **SSOT = `docs/renew-guide/qa-cases/cases.json`** (커밋 대상, 기계가독). 사람 대면 표
  `cases-status.md` 는 `render` 산출 — **손편집 금지**.
- **도구 = `python3 .claude/skills/qa-defect-loop/scripts/qa_case.py`** (stdlib only, flutter 무관).
  읽기 `validate·route·render·show·selftest·metrics` / 쓰기 `new·set-phase·set-expected·set-repro·
  add-evidence·supersede-evidence·add-block·resolve-block·add-cycle·set-gate·set-scenarios·set-verify·add-finding·
  resolve-finding·set-sim·set-cause-layer·verify-close·set-resolution·close·reopen·park`(park 은 «지금은 안 본다» —
  `--why` 필수, reopen 으로 깨운다).
  **모든 쓰기는 끝에 validate 를 돌리고 깨지면 파일을 안 바꾼다**(거부).
- **쓰기는 원장마다 락 하나를 잡고 «읽기 → 검사 → 쓰기» 를 한 번에 한다**(2026-10-17). 락 자리는
  `~/.cache/qa-batch/locks/<원장 실경로 sha1>.lock`(`QA_CASE_LOCK_DIR` 로 바꾼다)이고, 원장과 `cases-status.md` 는
  임시 파일을 거쳐 원자적으로 바뀐다. 읽기 명령은 락을 안 잡는다. **종료코드 75 = BLOCK, 아무것도 안 덮었다** —
  다른 qa_case 가 쓰는 중이라 30초(`QA_CASE_LOCK_TIMEOUT`) 안에 락을 못 잡았거나, 읽은 뒤 원장이 바뀌었다(손 편집·
  `git pull`·락이 없는 옛 판). 출력이 보유자와 무엇이 바뀌었는지를 말하니, 확인한 뒤 같은 명령을 다시 친다.
- **증거 신선도와 남은 지적 누적(2026-10-17).** `new` 로 만든 케이스는 표지 `findings_rev`·`evidence_rev` 와
  수정 회차 `fix_epoch` 를 받는다. 그 케이스의 B4 통과에는 지금 회차의 수정 후 캡처, 게이트 기록에 묶인 게이트
  증거, 시나리오 입력 고정 기록(`set-scenarios --input`)이 필요하다. B5 통과에는 지금 회차를 검증한 마지막
  라운드가 필요하고, 통과 순간 수정 내용 지문(`b5_seal`)이 남는다. 그 뒤 지문을 바꾸는 `set-gate GREEN` 은
  수정 내용 지문이 같을 때만(= dev 머지만 섞였을 때) 받는다. 지문은 맥락 줄 없는 diff(`-U0 --binary`) 본문에서 hunk 머리와 index 줄을 뺀 sha256 이라, dev 가 수정 옆 줄만 바꾼 머지는 같고 공백만 바꾼 수정은 다르다.
  수정 후 캡처와 검증자 표에는 거는 순간의 지문이 남고, B4·B5 통과는 그 지문이 지금 지문과 같을 때만 받는다(같은 묶음의
  다른 케이스를 다시 고쳐 코드가 바뀌었으면 다시 찍고 B5 를 다시 돈다). 게이트·B4·B5 통과와 이 두 증거는 그 케이스 브랜치에
  선 트리의 스크립트로 불러야 받는다. 남은 MEDIUM·LOW 는 라운드마다 개수와 기록이
  맞아야 하고 `resolve-finding` 으로만 닫힌다(절차는 `qa-defect-verify` §3, 시나리오 입력은 `qa-defect-fix` §0,
  보고서 쪽은 `qa-defect-report` §3). 이 변경 전 케이스에는 요건을 걸지 않는다.
- **측정 필드(2026-10-02).** `new` 로 만든 케이스는 B3 통과 전에 책임 층(`set-cause-layer <id> <층>`)을
  적어야 하고, `close` 가 닫힌 시각을 찍는다. `set-verify` 는 라운드마다 방식(`--mode device|code_capture`)·
  검증자 수·HIGH 를 찾은 주체를 이력으로 남긴다. 이 변경 전에 만든 케이스와 라운드에는 요건을 걸지 않는다.
  규칙을 바꾼 효과는 `metrics` 로 재고, 비교 기준선은 `docs/agent-contract/ledger-baseline.json` 이다.
  검증 정책 표지가 없는 새 케이스의 B5 는 «마지막 라운드 HIGH 0 · B5 2라운드 이상 · 고친 뒤 기기 라운드» 로 끝나고, 3라운드째에도
  못 채우면 STOP 해 `verify-close` 로 닫는다(검증자 조건을 못 채웠으면 `park`·`verify-override`). Codex 가
  숨은 HIGH 를 찾으면 `set-verify --amend` 로 최근 라운드를 고쳐 적고, 미룬 지적을 올렸으면 `--promote` 로
  옮긴다. 옛 케이스는 옛 형태 명령(`--mode` 없이)과 «HIGH 0 2연속» 을 그대로 쓴다
  (절차는 `qa-defect-verify` §3·§4).
- **검증 정책 표지(2026-11-02).** `new` 로 만든 케이스에는 표지 `verify_rule` 이 붙는다. 이 표지가 있는 케이스의
  B5 라운드·종료·마무리 정리 규칙은 [정본](../../agents/isolated-adversarial-verifier.md) «라운드·종료·마무리 정리» 절이고,
  원장이 그 절을 강제한다. 3라운드에도 HIGH 가 나오면 라우터가 STOP 하고, 격리 에이전트(Opus high 한 명)의 원인 분석을 `ack-analysis` 로
  적어야 4라운드가 열린다. 4라운드에도 HIGH 가 나오면 사용자에게 보고하라는 STOP 이다. B5 를 통과한 뒤에는 마지막 라운드의
  MEDIUM·LOW 마다 `add-triage` 로 마무리 정리 항목을 적고, 고친 항목이 있으면 게이트를 다시 초록으로 만들어야 B6 가 통과한다.
  표지가 없는 케이스는 위 규칙 그대로 간다. 절차는 `qa-defect-verify` §4-a·§5 다.
- **산출물 두 곳** — 글은 커밋, 그림은 안 커밋(레포 정책):
  - `docs/renew-guide/qa-cases/<case-id>/` — `case.md`(조사→재현→진단→계획 누적)·`scenarios.md`(커밋).
  - `docs/designs/handoff/qa-cases/<case-id>/` — 캡처·주석본·`REPORT.md`(**gitignored**,
    `clean_qa_artifacts.sh` 가 handoff 는 안 지운다). 보고서가 이미지를 상대경로로 물기 때문에 같이 둔다.

## 한 번 도는 법

1. **preflight** — 상태가 성한지 먼저:
   ```bash
   python3 .claude/skills/qa-defect-loop/scripts/qa_case.py selftest && \
   python3 .claude/skills/qa-defect-loop/scripts/qa_case.py validate
   ```
   실패하면 멈추고 사람에게 보고한다(원장이 깨졌거나 라우팅 회귀).
2. **신고 접수(새 케이스)** — 사용자가 현상을 말하면 **원문을 요약하지 말고 그대로** 넣는다:
   ```bash
   python3 .claude/skills/qa-defect-loop/scripts/qa_case.py new 260901-bag-bookmark --title "북마크 색이 안 바뀜" \
     --feature bag --branch fix/qa-bag-bookmark --raw "<QA 가 말한 문장 그대로>"
   ```
   id 는 `YYMMDD-<기능>-<증상슬러그>`. 기능이 모호하면 **한 줄로 되묻고** 진행한다.
   `--branch` 는 고칠 케이스 브랜치다. B3·B4 담당이 그 브랜치에 커밋하므로 준비 도구가 dev·main 과 다른 브랜치를 거부한다.
   스크린샷·영상을 받았으면 handoff 디렉터리에 넣고 `add-evidence --kind log` 로 건다.

   **⚠️ 신고가 «결함» 이 아니면 `--kind` 를 붙인다**(2026-09-21). 「시안이 바뀌었다」는
   `--kind change`, 「이 파일로 바꿔 달라」는 `--kind asset` 이다 — 이런 건 **「정상 화면」이
   존재하지 않아서**(정상이 Figma 시안이거나 납품 파일이다) B2 요구가 다르게 걸린다:
   재현 성공 **1회**로 충분하고 대조군이 **이미지가 아니어도 된다**(`.riv`·`.svg`).
   안 붙이면 `defect` 라 2회·실제 이미지를 요구받고 거기서 막힌다.
   대조군 **자체는 면제되지 않는다** — 면제는 «고치지 않는 결말» 하나뿐이다.
   접수 뒤에 갈렸으면 `set-kind <id> change|asset`(원장을 손으로 열지 마라).
3. **다음 액션 계산** — `qa_case.py route`. `ACTION(→스킬)` · `STOP` · `DONE` 을 낸다(순수 계산).
4. **STOP 이면 멈추고 사람에게.** 정지 사유 그대로: ⛔BLOCK 미해소 · 재현 3회 실패 · B5 3라운드 상한(검증 정책 표지가 없는
   케이스만) · 표지 케이스의 원인 분석·사용자 보고 · parked.
   표지 없는 케이스가 B5 상한에서 사람이 닫기로 하면 `verify-close <id> --who "<답 원문>" --why "<라운드별 사실>"` 뒤에
   `set-phase <id> B5 pass` 다. 검증자 조건(라운드마다 격리 검증자 2명 · 마지막 라운드 만장일치)을 못 채운
   STOP 이면 `verify-close` 는 거부되고 `park` 나 `verify-override` 뒤 다음 라운드다(절차는 `qa-defect-verify` §4).
   검증 정책 표지 케이스의 B5 STOP 은 둘이다. 3라운드에도 HIGH 가 나오면 고치기 전에 격리 에이전트 한 명(Agent 호출 `model: "opus"`, `effort: "high"`)으로 원인을 분석해
   `ack-analysis` 로 적는다. 원인이 정책 충돌이면 `add-block` 으로 사용자에게 먼저 묻는다. 4라운드에도 HIGH 가 나오면 더 돌지
   않고 사용자에게 보고하고, 답에 따라 `verify-close`·`park`·`verify-override` 로 잇는다(절차는 `qa-defect-verify` §4-a).
   표지 케이스의 `verify-override` 는 다음 한 라운드를 받는다는 뜻뿐이다. 통과 조건과 원인 분석을 대신하지 않는다.
5. **ACTION 이면 그 스킬을 `Skill` 툴로 호출**한다(케이스 id 를 인자로 넘긴다).
6. **끝나면 결과를 원장에 기록**한다(`set-phase`·`add-evidence`·`set-repro`·`set-verify`…).
   기록이 거부되면 그 단계는 **안 끝난 것**이다 — 우회하지 말고 빠진 증거를 채워라.
7. **STOP 이 ⛔ 때문이면** — **⛔ 를 채팅에 표로 늘어놓지 말고 [결정 페이지](../_shared/decision-page.md) 로 올린다.** B2·B3 가 남긴 캡처(annotate.py 표시본이면 그걸로) 위에 질문을 핀으로 꽂고, 선택지마다 고르면 어떻게 되는지를 붙이고, 추천안 하나에 `기본` 을 단다. 원장 블록 id(`BLK1`…)를 그대로 QID 로 쓴다. URL 은 장식 없이 한 줄로 주고, 브라우저는 열지 않는다.
   답이 오면 `ArtifactData`(action `list`, collection `decisions`)로 읽어 원장에 넣고 3 으로 돌아간다. 답을 요약하지 마라:
   ```bash
   python3 .claude/skills/qa-defect-loop/scripts/qa_case.py show <id>          # BLK 번호 확인
   python3 .claude/skills/qa-defect-loop/scripts/qa_case.py resolve-block <id> BLK1 --answer "<사용자 답변 원문>"
   ```
8. **고쳐서 다 끝났으면 결말을 박고 닫는다.** `close` 는 결말이 없으면 거부한다:
   ```bash
   python3 .claude/skills/qa-defect-loop/scripts/qa_case.py set-resolution <id> fixed
   python3 .claude/skills/qa-defect-loop/scripts/qa_case.py close <id>
   ```
   (고치지 않는 결말 넷은 ↓ 아래 절. `fixed` 는 B1~B6 이 전부 pass 여야 통과한다.)
9. 3 으로 반복. 정지점(⛔·에스컬레이션·DONE)에서 멈춘다.

### 이 루프인가, 다른 스킬인가 (겹치는 트리거 정리)

| 들어온 말 | 가는 곳 |
|---|---|
| **관측된 증상**이 있다(캡처·재현 절차·"이렇게 나와요") | **이 스킬** |
| 새 Figma 시안·새 화면·새 API 를 "이거 개발할거야" | `develop-looping-process` |
| "시뮬 켜지 말고 **API 로만** 서버가 뭘 주는지" | `server-api-smoke-probe` (이 루프의 B1 도 그걸 호출한다) |
| "Figma 랑 **픽셀** 맞는지" | `visual-verify` (defect 루프가 부를 땐 §1~5 대조까지 — 수정은 B4) |
| P5 시나리오 감사가 만든 GAP 을 닫기 | `feature-gap-fix` |

경계는 **입구**다 — 사람이 본 증상이 있으면 defect 루프, 만들 것이 있으면 develop 루프.

## 강제 게이트 (route 가 STOP · validator 가 거부)

- **I-1 재현 없이 진단 없다.** B2 통과는 `repro.confirmed` + **«지금 화면» 캡처 ≥1** +
  **대조군(정상) ≥1** + 재현 레시피가 다 있어야 한다. 대조군이 없으면 "이게 결함인지" 자체가 미판정이다.
  ⚠️ 요구의 **양**은 케이스 종류가 가른다(`kind`) — `defect` 는 재현 성공 **2회** + 실제 이미지
  대조군, `change`·`asset` 은 **1회** + 시안 렌더·납품 파일 대조군. 「지금 화면」 캡처는 셋 다 같다.
- **I-8 기대동작엔 출처가 붙는다.** `set-expected --source user|figma|spec|code|origin_app --ref <근거>`.
  근거가 없으면 지어낸 정상으로 고치는 것이다 → ⛔ 로 사람에게 물어라.
- **보고는 검증·제안·결정을 가른다.** 사용자 앞에서 케이스 결과를 말할 때 검증자가 관측한 사실과 에이전트의 제안을 한 표에 섞지 않는다. 제안은 사용자가 항목마다 하라고 답하기 전에는 원장·수정 지시에 넣지 않는다. 고칠 항목은 출처(요청·시정·제안)를 단다(AGENTS.md «검증 결과와 제안을 섞어 보고하지 않는다»).
- **I-2 수정은 게이트 초록 + 회귀 테스트 + (수정 전에 저작된) 시나리오** 없이 통과 못 한다.
- **I-3 검증은 단발 금지.** 새 케이스는 B5 라운드마다 격리 검증자 ≥2(`REQUIRED_VERIFIERS`, codex 표는 세지
  않는다. 검증 정책 표지 케이스의 인원은 `RULE_VERIFIERS`)이고, 마지막 라운드 HIGH 0 · B5 2라운드 이상 · 마지막 HIGH 뒤 기기 라운드면 통과한다. 검증 정책 표지가 없는
  새 케이스는 3라운드째에도 못 채우면 STOP 해 `verify-close`(사람 판단 종료)나 `park` 로 가고(최대 3라운드),
  4라운드째는 `verify-override` 를 먼저 적지 않으면 원장이 거부한다. 표지 케이스의 3·4라운드는 위 «검증 정책 표지» 와
  `qa-defect-verify` §4-a 를 따른다. 인원은 2026-10-18 사용자 결정 «라운드마다 검증자수도 두명으로 줄여» 로 3명에서 2명이
  됐다. 옛 케이스는 마지막 라운드 격리 검증자 ≥2 과 **HIGH 발견 없는** 라운드
  **2연속**(`REQUIRED_CLEAN_STREAK`)이다. 라운드 중에 고치는 것은 HIGH 뿐이고 MED·LOW 는 defer 로 적는다
  (정본 = `.claude/agents/isolated-adversarial-verifier.md` «심각도와 고치는 범위의 정본»). 검증 정책 표지 케이스는
  B5 를 마친 뒤 마지막 라운드의 MED·LOW 를 마무리 정리한다. 판정 함수가 고치라고 한 항목은 모두 고치고, 나머지는 고치지
  않고 보고서에 남긴다(`qa-defect-verify` §5).
- **I-14 검증 정책 표지 케이스는 원인 분석과 마무리 정리 없이 넘어가지 못한다.** 3라운드 HIGH 뒤 분석 기록 없는
  4라운드, HIGH 0 으로 적었는데 한 명이라도 핵심 판정이 yes 가 아닌 라운드, 상태가 판정과 다른 마무리 정리 항목(고칠
  항목인데 reported, 고칠 대상이 아닌데 fixed), 마무리 정리가 덜 끝난 B6 통과를 원장이 거부한다. 표지가 없는 케이스에 이 기록을 붙여도 거부한다.
- **I-4 보고서는 증거 무결성 게이트 통과분만**(`validate_report_evidence.py`).
- **I-5 미해소 ⛔BLOCK 이 있으면 B4 이후 어떤 단계도 통과 못 한다.** 결정 페이지를 발행한 것은 해소가 아니다 — 답이 도착해 `resolve-block --answer "<원문>"` 이 들어가야 해소다.
- **I-6 되돌리면 뒤가 무효화된다.** 그리고 **게이트 초록 시점의 작업 트리 지문이 원장에 박힌다** —
  그 뒤 코드가 바뀌면 B5·B6 통과가 거부된다(오래된 초록 재사용 차단).
- **I-10 단계를 건너뛸 수 없다.** `na` 는 손으로 못 주고 `set-resolution` 이 «고치지 않는 결말»에서만
  B3~B5 에 붙인다. B1·B6 는 어떤 결말에서도 건너뛰지 못하고, B2 를 넘길 수 있는 결말은
  `server_side` 하나다(프로브 증거가 붙어 있을 때만 — 아래 절).
- **자기신고를 안 믿는다.** 재현은 성공 시도 2건(`change`·`asset` 은 1건), 초록은 게이트 로그 파일,
  검증자 2명은 서로 다른 id, 대조군은 «지금 화면» 캡처와 다른 해시의 실제 파일이어야 한다
  (`defect` 면 실제 **이미지** · `change`·`asset` 이면 **빈 파일이 아닌** 납품물).
  플래그만 켜는 길은 전부 막혀 있다.

## 케이스가 수정 없이 닫히는 길 (흔하다 — B3~B5 를 건너뛴다)

B1 에서 아래로 판정되면 `set-resolution <id> <kind>` 를 건다. 그러면 **B3·B4·B5 가 `na` 로 열리고**
루프는 `B1 → B2(화면 캡처 1장) → B6(보고서)` 로 짧아진다.

⚠️ **여기서 바로 닫지 않는다.** 두 가지는 결말과 무관하게 그대로 요구된다 —
**① 화면을 한 번은 보고 캡처한다**("서버가 그 값을 줬다"와 "화면이 그렇게 보인다"는 다른 사실이다),
**② 보고서를 쓴다**(신고한 사람에게 "왜 안 고치나"는 "어떻게 고쳤나"만큼 중요한 답이다).
원장이 둘 다 강제한다.

| closed_as | 뜻 | 근거로 요구되는 것 |
|---|---|---|
| `server_side` | 서버가 보낸 값 자체가 그렇다 | `server-api-smoke-probe` 프로브 증거(`--kind probe`) + 신고 화면 캡처. **그 프로브가 B2 를 대신한다**(↓) |
| `not_a_defect` | 의도된 동작(계약·주석·스펙에 명시) | 파일:라인 또는 스펙 인용 + **사용자 동의** |
| `cannot_reproduce` | 3회 시도해도 안 나옴 | 시도 3건 기록 + 사람에게 조건 질문(계정·기기·빌드·데이터·타이밍) |
| `fixed_elsewhere` | **고쳐진 건 맞는데 그 증거가 없다** — 다른 PR 이 이미 고쳤고 캡처·검증 기록은 사라졌다 | ①`cause` 증거 ②`log` 증거 note 에 **커밋 sha 나 PR 번호를 지목** + 왜 증거가 없는지 ③닫는 순간 git 이 그 브랜치가 정말 base 의 조상인지 확인한다(아니면 거부) |

⚠️ **`server_side` 는 B2 까지 `na` 로 넘긴다 — 기기 재현 대신 프로브다**(2026-09-22). 서버가 그
값을 준다는 것을 응답 원문이 보여 주면 그게 재현이고, 기기 재현은 애초에 불가능할 수 있다:
오늘 서버가 그 화면에 도달하지 않거나, 서버가 고치고 나면 다시는 안 나온다. 그 자리에서
`set-resolution <id> server_side` 가 B2 를 `na`(note = 프로브 경로)로 발급한다.
**면제가 아니라 대체다** — 프로브 증거와 신고 캡처가 둘 다 있어야 받아 주고, 하나라도 없으면
`set-resolution` 이 무엇이 빠졌는지 말하며 거부한다. 그 뒤 루프는 `B1 → B6` 이고 `route` 도 B6 를
가리킨다. 다른 결말에서 B2 를 `na` 로 만들면 원장이 막는다.
(왜 생겼나: 긍정신호 2건이 프로브로 서버 필드임을 실증하고 B6 보고서까지 게이트를 통과했는데,
`close` 가 「B2=unknown」으로 거부해 «B6 통과 · 미닫힘» 으로 굳었다. 오늘 dev 가 그 단계에
도달하지 않아 기기 재현은 4회 다 실패했다.)

⚠️ **`fixed_elsewhere` 는 B3~B6 를 `na` 로 넘긴다** — `set-resolution` 이 그걸 발급한다(손으로 `na`
를 주는 길은 여전히 없다). 보고(B6)가 면제되는 유일한 결말인데, **면제가 아니라 형태가 바뀌는
것**이다: 보고서 대신 위 `log` note 가 「어디서 고쳐졌나」를 지목하고, git 이 그 주장을 검증한다.

왜 생겼나: 이 어휘가 없는 동안 그런 케이스는 **어느 결말로도 못 닫혔다.** `fixed` 는 B1~B6 pass 를
요구하는데 캡처가 워크트리와 함께 사라졌고(실측 생존 2/25 · 1/9), 나머지 넷은 전부 「안 고쳤다」는
뜻이라 거짓이다. 그래서 장부가 코드보다 뒤처진 채 굳었고 `/qa-batch` 가 그걸 일감으로 읽어
**매 회차 «고칠 코드가 없다»** 를 냈다(스모크 4회 전부). 2026-09-20 에 4건을 이 결말로 닫아
`batch-candidates` 적격이 4 → 0 이 됐다.
| `wontfix` | 고칠 수 있지만 안 고치기로 사람이 결정 | 해소된 ⛔(사용자 답변 원문) |

다 끝나면 `close <id>` — 결말은 `set-resolution` 으로 이미 정해져 있고, close 는 봉인만 한다.

⚠️ `not_a_defect` 는 **사용자 명시 요청을 덮는 데 쓰지 마라.** 사용자가 "이건 이래야 한다"고 말한 것에
이견이 있으면 그건 not_a_defect 가 아니라 **⛔BLOCK** 이다(AGENTS.md Explicit request contract ·
`docs/renew-guide/impl/settings/rootcause-explicit-request-override-2026-07-03.md`).

## 곁가지 결함을 만났을 때

재현·검증 중에 신고와 **다른** 결함이 보이면: ① 이 케이스에 끼워 넣지 말고 `qa_case.py new` 로 새 케이스,
② 사용자에게 한 줄 보고("이건 별건으로 올려 뒀습니다"), ③ 현재 케이스는 원래 현상만 계속.
한 케이스가 여러 증상을 물면 전/후 대조도 회귀 테스트도 흐려진다.

## 메타 루프

닫은 결함마다 묻는다 — *이걸 lint·템플릿·게이트·스킬이 막을 수 있었나?* 가능하면 그 제안을
`case.md` §8(하네스 제안)에 남기고 보고에 포함한다. 같은 증상이 두 번째 오면 그건 코드가 아니라 하네스 결함이다.
