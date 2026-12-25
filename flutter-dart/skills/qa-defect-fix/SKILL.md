---
name: qa-defect-fix
description: "B4 — 승인된 진단대로 고치고 회귀 테스트로 잠가 게이트를 초록으로 만든다. 호출은 qa-defect-loop 라우터나 'B4' 지목뿐. 원인은 B3, 격리 검증은 B5. B4 — 승인된 진단·계획대로 실제로 고치고, 그 경로를 회귀 테스트로 잠그고(RED→GREEN + fail-open 반증), 게이트를 초록으로 만드는 단계. 고치기 전에 서브에이전트를 먼저 띄워 «성공하면 어떻게 보여야 하나 + 다른 케이스·엣지케이스를 어떻게 테스트할까» QA 시나리오를 쓰게 한다 — 수정 diff 가 아직 없을 때 써야 시나리오가 구현에 물들지 않는다. **호출 경로는 둘뿐이다** — qa-defect-loop 라우터가 B4 로 보낼 때, 또는 사람이 'B4'·'qa-defect-fix' 라고 단계를 콕 집을 때. 원인·계획은 qa-defect-diagnose(B3), 고친 뒤 격리 검증은 qa-defect-verify(B5). 수정 자체는 단계마다 새로 띄운 담당(qa-batch-fixer)이 한다."
---

# /qa-defect-fix — 수정 + 회귀 잠금 + (수정 전) QA 시나리오 저작 (B4)

> 정책: git 상태 변경 금지(커밋·푸시는 `/pr` 또는 사용자 요청 시). 예외는 담당을 띄우기 전에 본 세션이 자기가 바꾼 파일(원장·시나리오)을
> 커밋하는 것과, 담당이 지금 브랜치에 수정과 회귀 테스트를 커밋하는 것이다(↓ 0b). §3 게이트의 push 는 지금처럼 본 세션이 한다.
> 정책: 계획서에 없는 것을 곁들여 고치지 않는다 — 전/후 대조가 흐려지고 회귀 원인이 섞인다.
> 정책: 미해소 ⛔BLOCK 이 있으면 시작하지 않는다(라우터가 STOP).
> 이 문서에서 `qa_case.py` = `python3 .claude/skills/qa-defect-loop/scripts/qa_case.py` (긴 경로를 매번 쓰지 않는다).

## 0) 제일 먼저 — 시나리오 저자를 담당보다 먼저 띄운다 (수정 전에!)

수정에 손대기 **전에** `Agent` 툴 · **`subagent_type: qa-scenario-author`** 로 스폰한다(⚠️ `subagent_type` 을 빠뜨리면 general-purpose 가 뜨고 **Edit/Write 를 다 갖는다** — 그 실수로 소스가 되돌아간 일이 실제로 있었다). 이유는 타이밍이 계약이기 때문이다:
diff 가 아직 없어야 시나리오가 "구현이 이렇게 됐으니 이렇게 테스트하자"로 오염되지 않는다.
저자는 **기대 동작과 계획서만** 보고 "성공했다면 무엇이 보여야 하나"를 쓴다.

**저자를 띄우기 전에 입력을 고정한다**. `python3 .claude/skills/qa-batch/scripts/scenario_input.py build …` 로
입력을 고정하고 저자에게는 **그 출력 폴더만** 준다(수정 워크트리 경로는 주지 않는다). 저자에게 주는 범위는 아래
READ 와 같다 — case.md §2·§2b·§4, 기대 동작, 재현, 사람 결정 원문이고, **§3 원인과 §5 수정 계획은 여전히 주지
않는다.** 돌아온 표를 `scenarios.md` 로 옮길 때 **첫 줄에** 입력 표지 `<!-- scenario-input sha256=<input_digest>
base=<base_sha> -->` 를 적고, `set-scenarios` 에 `--input <그 input.json>` 을 넘긴다. 표지(`evidence_rev`) 케이스는
`--input` 이 없거나, input_digest 가 내용과 다르거나, 첫 줄 표지가 다르면 원장이 거부한다.

```
너는 QA 시나리오 저자다. 대상 케이스 = <case-id> (<한 줄 현상>).
아직 수정 코드는 없다. **코드 diff·git 상태를 보지 마라** — 지금 없는 게 정상이고, 있어도 보지 마라.

READ:
- docs/project-guide/qa-cases/<id>/case.md — **§2 어디·가설 · §2b 재현 · §4 기대 동작(출처까지 그대로)** 만.
  ⚠️ **§3 원인·§5 수정 계획은 주지 마라.** §5 는 «파일별 변경» 이라 diff 의 산문판이다. 그걸 읽히면 «diff 를 안 본다» 는 계약은 글자로만 지켜지고, 계약이 막으려던 피해(구현을 따라 쓴 시나리오)는 그대로 난다.
- lib/feature/<feature>/** 중 **현재(수정 전)** 동작 파악에 필요한 만큼만

돌려줄 것 — 아래 표(파일로 쓰지 않는다. **부모가** `docs/project-guide/qa-cases/<id>/scenarios.md` 로 옮겨 적는다):
1. **성공 판정(핵심)** — 고쳐졌다면 화면에서 무엇이 어떻게 보여야 하나. 관측 가능한 문장으로.
   ("테두리가 검정" O / "정상적으로 표시됨" X). 각 항목에 **어떻게 관측하나**(캡처·로그·qa_key)를 붙여라.
2. **원래 되던 것이 그대로인가(비회귀)** — 이 수정이 건드린 위젯·상태·공용 코드를 쓰는 **다른 화면·다른 경로**.
   같은 헬퍼를 쓰는 자리를 grep 으로 찾아 목록화해라. 여기가 실제 사고가 가장 많이 나는 자리다.
3. **엣지 케이스** — 아래 축을 **전부 훑되, 표에는 걸리는 것만 행으로 넣어라**:
   빈/로딩/에러(404·오프라인·5xx·타임아웃) · 재진입 · 백그라운드 복귀 · 강제종료 후 재시작 ·
   딥링크 직접 진입 · 연타/동시성 · 느린 네트워크 · 기기(SE 667 vs 16 Pro 874) · 접근성(긴 글자) ·
   낮/밤 테마 · 로그인 상태 차이 · 데이터 0건/1건/많음 · 한국어 긴 문구 줄바꿈.
   해당 없는 축은 표를 부풀리지 말고 **끝에 한 줄로 모아** 적어라 —
   `해당 없음: 딥링크·테마·오프라인 (이 결함은 정적 렌더라 무관)`. 훑은 사실은 남기되 표는 짧게.
   **드문 엣지는 표에 넣지 않는다.** 서로 무관한 조건이 둘 이상 겹쳐야 하거나(①), 사람 손으로 낼 수 없는 타이밍이
   필요하거나(②), 서버·OS 가 계약을 어겨야(③) 생기는 엣지는 드묾이다. 드물고 결과를 되돌릴 수 있으면 끝에
   `제외(드묾): <무엇> · <①②③ 중 무엇>` 한 줄로 남긴다. 결과를 되돌릴 수 없으면(데이터 손실·중복 저장, 탈퇴·인증·결제,
   개인정보 노출, 크래시) 넣는다. 애매하면 넣는다. 원장은 읽지 마라(같은 유형 신고 검색은 부모가 한다).
   정본 = .claude/skills/_shared/edge-scope.md
3b. **§4 의 `(기기)` 항목** — case.md §4 에 `(기기)` 가 붙은 항목 ID 가 있으면 그 ID 를 붙여 시나리오 행을 하나씩 넣어라.
   테스트로 잠그지 않는 항목이라 B5 가 이 행으로 판정한다.
4. **파괴적 시나리오 표시** — 실행하면 되돌릴 수 없는 것(탈퇴 제출·전체 삭제)은 `RUNTIME_FORBIDDEN`
   으로 표시하고 위젯/cubit 테스트 대체안을 적어라.

형식(표): | # | 축 | 시나리오 | 조작 | 기대 관측 | 관측 방법 | 위험도 |
정직하게 써라 — 통과할 것 같은 것만 고르면 이 표는 쓸모가 없다. 30개 넘기지 말고 위험도 순으로.
```

돌아오면 `제외(드묾)` 줄마다 `docs/project-guide/qa-cases/` 에서 같은 유형 신고를 찾는다. 있으면 그 줄과 찾은 케이스 id 를 저자에게
되돌려 표 행으로 쓰게 하고(직접 쓰지 않는다 — 수정 diff 를 본 쪽이 시나리오를 쓰지 않게), 없으면 줄 끝에 `· 원장 검색 0건` 을
붙인다(정본 `.claude/skills/_shared/edge-scope.md`). 그다음 원장에 건다:
```bash
python3 .claude/skills/qa-defect-loop/scripts/qa_case.py set-scenarios <id> --path docs/project-guide/qa-cases/<id>/scenarios.md --count <N> \
  --input <scenario_input.py build 의 출력 폴더>/input.json     # 표지 케이스는 필수
```

수정은 담당이 하므로(↓ 0b) 저자를 먼저 띄우고, `set-scenarios` 와 커밋까지
끝낸 뒤에 담당을 띄운다. 담당의 결과 검사가 커밋하지 않은 원장 변경을 거부하고, 준비 도구가 시나리오 등록을 요구하기 때문이다. 수정
diff 는 담당이 뜬 뒤에야 생기므로 «diff 가 없을 때 쓴다» 는 계약은 그대로 지켜진다.

## 0b) 수정은 단계 담당이 한다

B4 의 수정은 본 세션이 직접 하지 않는다. `qa-batch-fixer` 정의를 Agent 로 새로 띄워 qa-batch 3단계와 같은 수정을 맡긴다(이유는
`qa-defect-loop` «B3·B4 는 단계 담당이 한다»). 담당은 아래 1) 의 수정과 2) 의
1~3(RED 확인, 수정, 변이 실증)을 `regression-test-author` 와 함께 하고 지금 브랜치에 커밋한 뒤 결과 JSON 을 돌려준다. 회귀 테스트 증거
기록, 2) 의 기대 동작 대조 검토, 3) 의 게이트, 4) 의 수정 후 캡처와 B4 통과는 본 세션이 한다.

1. 0) 을 끝내고 `git status --porcelain` 이 비도록 본 세션이 바꾼 파일을 커밋한다. 케이스 브랜치에 서 있어야 한다.
2. 준비한다. 인계 폴더에 B3 진단 결과 사본이 있으면 그 원인과 계획이 pack 에 실린다. 마지막 줄이 spec 경로다.
   ```bash
   python3 .claude/skills/qa-defect-loop/scripts/stage_lead.py prepare --stage fix --case <id>
   ```
3. `Agent` 툴로 찍힌 값(`subagent_type: qa-batch-fixer`, `model: "sonnet"`, `effort: "high"`)으로 띄운다. 값은 roles.json 의 fix 다.
   프롬프트는 spec 파일 내용 그대로다. 담당이 일하는 동안 git 과 원장을 건드리지 않는다. 담당의 결과 검사가 원장 변경을 거부한다.
4. 돌아오면 2 가 찍은 `worker_result.py validate … --out <인계 폴더>` 를 돌린다. 거부되면 사유를 같은 담당에게 `SendMessage` 로 준다.
5. 이제 원장을 쓴다. 검사를 통과한 결과의 `test_files` 를 `add-evidence --kind test` 로 걸고 2) 의 검토부터 잇는다. `red_check`·
   `mutation_checks` 의 명령과 로그 경로를 test 증거의 note 에 옮긴다. 결과의 `notes` 에 «추천값으로 정한 것» 이나 기획서 대조 줄이 있으면
   `case.md` 와 보고에 옮긴다. `new_case_candidates` 는 `qa_case.py new` 로 새 케이스를 올린다.
6. `case.md` 가 B3 에서 plan 증거로 건 뒤에 바뀌었으면(담당이 «계획을 먼저 고치고» 규칙으로 카드를 고쳤거나, 5 에서 줄을 옮겼으면) 커밋한 뒤
   `qa_case.py supersede-evidence <id> --path docs/project-guide/qa-cases/<id>/case.md --why "<무엇을 고쳤나>"` 로 다시 건다. 안 걸면 B6 의
   증거 무결성 게이트(R08 «원장 증거 해시»)가 «내용 바뀜» 으로 거부한다.
7. 담당이 막혀 `status: blocked` 나 `blocking_decisions` 를 돌려주면 결과를 검사한 뒤 add-block 과 결정 페이지로 묻는다. 답을 resolve-block 으로
   적고 원장을 커밋한 다음 `prepare --stage fix` 로 **새 담당**을 띄운다. 원장을 쓴 뒤라 같은 담당을 `SendMessage` 로 이으면 그 담당의 결과
   검사가 원장 변경으로 거부한다. 게이트가 빨갛거나 검토가 UNSOUND 거나 B5 의 HIGH 로 되돌아왔을 때도 지적을 적어 새 담당을 띄운다.

`Agent` 도구가 없는 환경이면 아래 1)·2) 를 본 세션이 직접 한다.

## 1) 수정

담당이 한다(↓ 0b). `case.md` §5(수정 계획) 그대로. 담당이 쓴 카드 꼴이면 «코드 · 반영 계획» 행 그대로. 벗어나야 하면 계획서를 먼저 고치고(사유 한 줄) 진행한다.

지키는 것 — AGENTS.md 가 정본:
- 레이어 경계(`ui → cubit → repository → provider → apimanager`, 한 단계씩) · 순수 Dart 층에 flutter import 금지
- 에러 계약(`ApiResult`/`AppError`, 표면은 `ErrorPresenter` 만)
- DS-first(`component_registry.json` 조회 → 재발명 금지) · 피처 `ui/` 텍스트는 `AppText`
- 치수 단위(padding·gap 은 절대값 / 그 외 `.w`·`.sp`·`.r`, 세로는 원칙적으로 `.w`)
- 자산은 `Assets.*`/`AppIcons.*`

**최소 변경.** 리팩터링을 끼워 팔지 않는다 — 이 케이스의 전/후 보고서가 읽히지 않게 된다.

**기획서 대조.** 고치다가 사용자 요청으로 화면·문구·동작을 Figma 와 다르게 만들거나 Figma 에 없는 것을 만들면,
채팅에 한 줄로 알리고 `case.md` 의 «기획서 대조» 표에 줄을 더한다. 앱을 Figma 대로 되돌린 수정은 대상이 아니다. 정본 = `.claude/skills/_shared/spec-diff-marks.md`.

## 2) 회귀 테스트 — RED 부터, 그리고 **fail-open 이 아님을 실증**

```dart
@Tags(['regression'])   // 파일 상단
// 표지 케이스는 테스트 이름에 §4 기대 동작 ID 를 넣는다: testWidgets('[TOUCHDEAD-01] 복귀 뒤 탭이 먹는다', ...)
```

**§4 항목 ID 대조(`ac_trace` 표지 케이스).** `set-phase <id> B4 pass` 는 원장에 건 회귀 테스트(`add-evidence --kind
test`) 안에서 `(기기)` 가 아닌 §4 항목마다 `[ID]` 태그를 찾는다. 등록하지 않은 파일에만 태그가 있거나, case.md 에 없는 ID 를
단 테스트가 test/ 에 있으면 거부한다. 미리 보려면 `python3 scripts/ac_trace.py check --spec docs/project-guide/qa-cases/<id>/case.md --tests <회귀 테스트…>`.
주석이나 건너뛴(skip) 시험에 단 태그는 세지 않는다.

**§4 는 B3 에서 동결된다.** B3 통과가 §4 지문을 원장에 남기고, 대조 검토 기록·B4 통과·
B5 봉인이 지금 §4 와 비교해 다르면 거부한다. 수정 담당은 §4 를 고치지 않고, §4 문장을 자기 판단으로 다시 해석해 테스트 기대값을
바꾸지도 않는다. 해석이 갈리거나 §4 가 틀렸다고 보이면 결과 JSON 의 질문(`⛔ POLICY`, 기본값은 «추천(결정 아님)»)으로 올리고
그 항목을 멈춘다. 본 세션이 B3 결정 페이지로 다시 승인받는다(`set-phase <id> B3 wip` → 사람 답 → `set-phase <id> B3 pass` 가 새 §4 를
동결한다). 테스트 기대값을 바꾸는 커밋은 본문에 근거(`case.md:<줄>` 또는 결정 페이지 답)를 적는다. 정본 `_shared/ac-trace.md`
«QA 결함 루프»·«승인 문장을 다시 해석하지 않는다».

**대조 검토(`ac_trace` 표지 케이스).** 아래 1~4 의 회귀 테스트를 커밋하고 변이 실증까지 끝내
원장에 건(`add-evidence --kind test`) 뒤, 게이트를 걸기 전에 받는다. 구현 코드를 보지 않는 `isolated-adversarial-verifier` 1명에게
(Agent 호출에 `model: "opus"`, `effort: "high"`, 정본 `_shared/ac-trace.md` «대조 검증자 프롬프트»)
§4 항목마다 COVERED·WEAK·MISSING 을 판정받는다. 스냅숏에는 `ac_trace.py excerpt` 로 뽑은 §4 와 태그가 달린 회귀 테스트(import 하는
`test/` 도우미 포함)만 넣는다(§3·§5 는 주지 않는다). 답 첫 두 줄에 `reviewed: <검토 커밋>` 과 `ac-digest: <§4 지문>` 을 적게 하고,
답을 그대로 `docs/designs/handoff/qa-cases/<id>/ac-trace.review-r<N>.txt`(검토마다 새 번호)에 저장해
`qa_case.py add-evidence <id> --kind ac_review --path <그 파일> --result SOUND|UNSOUND` 로 건다. UNSOUND 는 테스트를 고치기 전에 걸고,
테스트를 고쳐 커밋한 뒤 새 번호로 다시 받는다. 두 번째부터는 정본 «다시 받는 검토» 대로 앞 검토 원문·`ac_trace.py delta` 결과·바뀐
시험 diff 를 스냅숏에 더해 «재검토 검증자 프롬프트» 로 받는다. 같은 항목이 «안 닫힘» 을
두 번 연달아 받았거나 다섯 번째도 UNSOUND 일 때만 멈추고 사람에게 올리고, 그 글은 정본 «사람에게 말할 때 쓰는 단어» 로 쓴다.
절차·명령 = `.claude/skills/_shared/ac-trace.md` «QA 결함 루프»·«다시 받는 검토».
정본 = `.claude/skills/_shared/ac-trace.md`.
1. **먼저 빨간지 확인한다**(수정 전 코드에서 fail). 빨갛지 않으면 그 테스트는 이 결함을 안 잡는다.
   **테스트가 결함과 같은 길을 태우는지도 본다.** 두 호출의 순서나 화면 사이 이동에서 난 결함을 함수 하나만 부르는 단위
   테스트로 잠그면 초록이어도 같은 증상이 다시 난다. B2 레시피의 조작이 테스트 안에 있는지 하나씩 맞춰 본다. 그 길을 태울
   자리가 없으면 얕은 테스트로 대신했다고 넘기지 말고, 태우지 못한 조작을 `case.md` 에 적고 B6 보고서의 «실행하지 못한 확인»(§6)에 옮긴다. 하네스를 고쳐야 태울 수 있는 일이면 §8 에도 적는다.
2. 고치고 초록.
3. **그 초록이 진짜인지 세 변이로 흔든다**(AGENTS.md Definition of done 의 네 결과 — 정상 구현의 초록은 2에서 봤다):
   - **형태만 바꾼 동치 리팩터**(tear-off·헬퍼 추출·개명·`AnimatedOpacity`/`Visibility(maintainSize:true)`)에서 **여전히 초록**인가 — 구현 세부를 잠갔으면 여기서 빨개진다(그건 나쁜 테스트다).
   - **그 리팩터한 형태에 결함을 넣으면 빨개지는가** — 1에서 빨갰던 결함을 위 동치 리팩터를 건 코드에 다시 넣는다. 원래 형태의 결함만 잡고 형태가 바뀐 결함을 놓치면 그 검사는 구현 모양에 기대고 있다.
   - **검사 대상을 삭제**(위젯·키·등록 제거)했을 때 **빨개지는가** — 대상을 못 찾은 상태와 문제 없는 상태가 같은 색이면 그 검사는 꺼져 있는 것이다.
   - 변이마다 테스트를 돌리기 전에 변이가 실제로 들어갔는지 본다. 수정을 커밋한 뒤 거는 변이면 `git diff --stat -- <변이한 파일>` 이
     **비어 있지 않아야** 하고(변이가 `lib/` 밖의 번역 파일이나 등록부를 건드리면 그 경로로 본다), 수정이 미커밋이면 변이를 걸기 전과 `git diff` 가 달라졌는지 본다. 치환이 빗나가 아무것도 안
     바뀌면 동치 리팩터는 늘 초록이라 통과로 잘못 적힌다. 빨강도 실패 메시지가 그 결함의 단언인지 본다. 컴파일 오류로
     빨개진 것은 변이를 잡은 것이 아니다.
4. 소스 텍스트로 배선을 잠글 땐 이름 검색·무제한 전방검색이 아니라 **등록 내용 스냅샷**으로.

```bash
python3 .claude/skills/qa-defect-loop/scripts/qa_case.py add-evidence <id> --kind test --path test/feature/<f>/<x>_test.dart \
  --note "RED 확인(수정 전 fail) → GREEN. 동치 리팩터 GREEN · 그 형태에 넣은 결함 RED · 대상 삭제 RED"
```

## 3) 게이트 — 초록은 **자기신고로 못 만든다**

호환 원격 게이트를 `ci.remote` 에 설정한 프로젝트에서는 오케스트레이터가 `python3 .claude/skills/develop-looping-process/scripts/gate_cycle.py run --qa <id> --log build/gate-<id>-r<N>.log --brief` 로 base 병합·푸시·전체 게이트·`set-gate` 를 묶는다. 라운드별 로그를 유지한다. 다른 게이트는 아래 절차를 따른다. [스크립트 사용법](../develop-looping-process/references/workflow-scripts.md)

출력을 파일로 남겨서 그 로그를 증거로 건다.

```bash
LOG=docs/designs/handoff/qa-cases/<id>/gate.log   # ⚠️ 재수정으로 다시 돌릴 땐 `gate-r2.log` 처럼
                                                 #   라운드별 이름으로 받아라(같은 이름에 덮으면
                                                 #   원장에 남은 옛 항목의 해시가 어긋나 B6 의 R08
                                                 #   이 문다 — 이미 덮었으면 `supersede-evidence`)
# 되먹임(빠름) — 고치는 중엔 이걸로 돌린다. 이건 원장에 GREEN 으로 못 박는 근거가 아니다.
scripts/remote_ci.sh --fast   # format·analyze(경계 규칙 포함), 작업 트리째. + 좁은 되먹임: flutter test test/feature/<f>/

# 원장에 GREEN 을 박는 건 **전체 게이트**다. 진입점은 언제나 remote_ci.sh(= 러너가 돈다).
#   ⚠️ `set -o pipefail` 없이 `| tee` 로 받으면 종료코드가 tee 것(0)이라 실패가 가려진다.
set -o pipefail
git push -u origin HEAD                    # 원격은 **푸시된 커밋만** 검사한다(인자 없는 push 는 upstream 이 base 면 거부된다)
( scripts/remote_ci.sh ) 2>&1 | tee $LOG   # 어디서 부르든 rcm 큐로 간다(로컬은 --local 을 명시해야 돈다)
```
경계 규칙(harness_lints)은 `analyze`(`dart analyze`) 안에서 함께 나온다. 모델을 건드렸으면 `build_runner` 먼저.
⚠️ 위 네 단계는 어디서나 돌지만 **게이트가 아니다**(test 를 그 피처로 좁혔고 gitleaks·web 이 빠졌다).
러너가 아닌 머신에서 `local_ci.sh` 를 인자 없이 부르면 호스트 가드가 거부한다(종료코드 3) —
언제 그 우회가 정당한지는 `AGENTS.md` 의 `local_ci.sh` 블록에 셋으로 적혀 있다.

```bash
# 한 번에: 합치기·푸시·전체 게이트·set-gate 까지. 로그는 build/gate.log, 끝 줄 ::gate-cycle:: 만 읽는다
python3 scripts/gate_cycle.py run --qa <id>
# 손으로 할 때:
python3 .claude/skills/qa-defect-loop/scripts/qa_case.py set-gate <id> GREEN --log docs/designs/handoff/qa-cases/<id>/gate.log
```
`--log` 없이는 GREEN 이 안 된다. 그리고 이 시점의 **작업 트리 지문**이 원장에 박혀서,
이후 코드가 바뀌면 B5·B6 통과가 거부된다(오래된 초록 재사용 차단).
표지(`evidence_rev`) 케이스는 이 초록이 **그 트리의 게이트 기록에 묶여야** 받는다. 기록은 git 디렉터리의
`qa-batch-gate-job`(`gate_batch.py run`) 이거나, 위처럼 `remote_ci.sh` 로 냈으면 `rcm-last-job` 과 로그의
`게이트 통과 (… @ <sha> · scope=full)` 줄이다. 어느 쪽이든 지금 HEAD 의 full 게이트여야 한다. 원장 폴더 밖 추적 파일에
커밋하지 않은 변경이 있어도 거부한다. 기록 없이 받아야 하는 사정이면 `--unbound-why '<사유>'` 를 주고, 그 사유가 증거에 남는다.
그 트리에 `build/gate-summary.json` 이 있으면 그것이 정본이다. 요약이 green 이고 검사한 sha 가 HEAD 이고 잡 번호와 원본 로그가
맞아야 받고, green 이 아니면 기록과 상관없이 거부한다. 로그 안 rcm 결과 JSON 이 HEAD 가 아닌 sha 를 말해도 거부한다.
표지 케이스는 그 트리가 케이스 브랜치(`set-branch` 로 정한 값)에 서 있지 않아도 거부한다. 케이스에 브랜치가 없으면 대조를
건너뛰고 그 사실을 증거에 남긴다.

검증 정책 표지(`verify_rule`) 케이스는 B5 를 통과한 뒤에도 이 단계의 방식으로 고치는 일이 한 번 있다. 마지막 라운드의
MEDIUM·LOW 가운데 판정 함수가 고치라고 한 항목을 마무리 정리에서 고칠 때다(`qa-defect-verify` §5). 그때도 고친 코드를
커밋하고, 회귀 테스트를 더했으면 파일 단위 `regression` 태그를 붙이고, 게이트를 다시 초록으로 만든 뒤 `set-gate GREEN` 을
부른다. B4 로 되돌리지 않는다. 원장은 `add-triage … --status fixed` 로 적힌 항목이 있을 때만 이 초록을 마무리 정리
봉인으로 받고, 그런 항목 없이 수정 내용 지문이 바뀌었으면 «B4 부터 다시» 로 거부한다.

## 4) 수정 후 캡처 → 그 다음에 B4 통과

**순서가 계약이다: 수정 → RED/GREEN → 게이트 → 수정 후 캡처 → `set-phase B4 pass`.**
캡처를 나중으로 미루면 «고쳤다고 기록된 뒤에 확인»이 되고, 그 사이 코드가 또 바뀌면 전/후가 어긋난다.
표지 케이스는 수정 후 캡처와 게이트 증거가 **지금 수정 회차**(`fix_epoch`)의 것이어야 B4 가 통과한다. B5 의 HIGH 로
되돌아왔으면 고친 뒤 다시 찍는다(같은 경로에 다시 찍었으면 `supersede-evidence`). 앞 회차 수정 후 캡처와 내용이 같거나
파일 시각이 지금 회차 시작보다 이른 파일은 받지 않는다. 정말 써야 하면 `--reuse-why '<사유>'` 를 주고 그 사유가 남는다. B4 가 통과한 뒤에 «전» 증거
(`capture`·`control_capture`)를 새로 걸려면 `--late-before-why '<사유>'` 가 필요하다.
표지 케이스의 수정 후 캡처에는 거는 순간의 수정 내용 지문이 남는다. 커밋하지 않은 추적 파일 변경이 있으면 거부되니 커밋한 뒤
건다. B4 통과 때 지금 지문과 같은 수정 후 캡처가 없으면 거부된다. 캡처 뒤에 코드가 바뀌었다는 뜻이니(다른 커밋, 같은 묶음의
다른 케이스 수정) 고친 코드로 다시 찍는다. 다른 지문으로 건 캡처와 같은 내용의 파일을 다시 걸려면 `--reuse-why` 가 필요하다.

**B2 와 같은 자리·같은 조작·같은 기기**로 찍어야 대조가 된다(다르게 찍으면 보고서가 거짓말이 된다).
수정이 화면 렌더 경로를 건드렸으면 같은 조작 구간의 `<qa-extension>.rebuildTally` 다시 그려진 수(`rebuilt`)도 수정 전후로 재서 `add-evidence` 노트에 적는다 (확장 이름과 사용법은 대상 앱의 QA 문서에서 확인한다).
```bash
python3 .claude/skills/qa-defect-loop/scripts/qa_case.py add-evidence <id> --kind after_capture \
  --path docs/designs/handoff/qa-cases/<id>/11_after_open.png --note "펼침 — 테두리 검정"
python3 .claude/skills/qa-defect-loop/scripts/qa_case.py set-phase <id> B4 pass --note "<변경 파일 요약>"
```

## 강제 / 금지

- **회귀 테스트 없이 B4 통과 금지**(원장이 거부 — I-2). 게이트 RED 도 거부.
- **시나리오를 수정 후에 쓰지 마라.** 그건 "내가 고친 것을 확인하는 목록"이지 QA 시나리오가 아니다.
- **곁가지 수정·리팩터 금지.** 발견한 다른 결함은 새 케이스로. 검증 정책 표지 케이스의 마무리 정리에서 고치는 것도
  판정 함수가 고치라고 한 항목뿐이다. 그 밖의 항목을 고쳐서 `fixed` 로 적으면 원장이 거부한다.
- **고치다 결정이 필요해지면 고치지 말고 물어라.** 계획대로 고치려니 다른 계약과 부딪히거나, 리터럴 값이 사용자 지시와 다르거나, 게이트 빨강의 원인이 «기존 테스트가 잠근 계약» 이면 — 테스트를 고쳐 통과시키지 말고 `add-block` 으로 올린다. 그 물음은 [결정 페이지](../_shared/decision-page.md) 로 내고(관련 캡처 위에 핀), 답이 올 때까지 멈춘다.
- **자기 수정을 자기가 통과 판정하지 않는다** — 판정은 B5 의 격리 검증자가 한다.
- 계측이 필요하면 `/ga4-instrument`, Figma 실측이 필요하면 `/figma-sync`.
