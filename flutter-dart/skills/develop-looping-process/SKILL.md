---
name: develop-looping-process
description: "기능 하나를 계획부터 PR 까지 7단계로 굴린다. '이거 개발할거야'(Figma 기획서), '다음 뭐 해야 해'. 여러 기능은 develop-batch. 기능 하나를 '계획→구현→시각검증→QA→시나리오점검→갭수정→PR' 7단계로 처음부터 끝까지 굴려주는 개발 진행 담당(오케스트레이터). 각 단계를 직접 하는 게 아니라, 진행판(develop-looping-process-state.json — dlp.py 도구가 읽음)을 근거로 '이 기능이 지금 몇 단계까지 왔는지' 를 판정한 뒤 다음 단계 스킬을 대신 불러주고, 순서·사람 승인·게이트 초록·수렴(새 리비전은 최근 HIGH 0 — 1라운드 종료 표지가 있으면 1라운드부터, 없으면 2라운드 이상, 옛 리비전은 무발견 2연속 또는 P3 1라운드·P5 2라운드 이상·최근 HIGH 0)만 지킨다. 한마디로 '이 기능 어디까지 됐고 다음에 뭘 하면 되지?' 를 대신 판단해 다음 작업으로 넘겨주는 스킬. 단계를 콕 집지 않고 '알아서 다음으로 진행해줘' 류면 이걸 쓴다. 트리거 — '[Figma 기획서/링크]를 주며 이거 개발할거야/이거 만들자/이 화면 개발'(**새 기능 킥오프** — 진행판에 올리고 P1 figma-sync 실측부터 시작), '다음 뭐 해야 해', '이 기능 다음 단계/스텝', '지금 어느 단계야', '개발 어디까지 됐어', '이 기능 프로세스대로 계속 진행', 'develop-looping-process 돌려'/'개발 루프 돌려', '진행판 보고 다음 알려줘'. 다만 '계획 짜줘'(feature-plan)·'구현해줘'(feature-implement)·'QA 리뷰'(feature-runtime-qa)·'갭 고쳐'(feature-gap-fix)처럼 특정 단계를 딱 지정하면 그 스킬로 바로 간다. 그리고 루프를 다 돌면(또는 '몇 사이클 돌았어'·'사이클 보고해줘'·'루프 요약' 요청 시) 기능마다 몇 바퀴를 돌았고 사이클마다 몇 개 발견·해결·잔여였는지 원장을 읽어 표로 최종 보고한다."
---

# /develop-looping-process — 기능 하나를 7단계 개발 루프로 끝까지 굴리는 진행 담당(라우터)

> 정책: 이 스킬이 도는 동안 git 상태 변경 금지 — checkout/switch/branch/commit/stash/push 안 한다. 작업 브랜치 유지. 예외는 [`_shared/stage-lead.md`](../_shared/stage-lead.md) «지킬 것» 4 의 커밋(담당은 코드, 본 세션은 자기가 바꾼 파일)과 게이트용 push 다.
> 정책: 범위는 부탁받은 기능·Phase 만. 새 디바이스·도구·능동 확장 전 보고 후 멈춘다.
> 정책: 자기 작업을 자기가 "됐다" 판정하지 않는다(자평 금지). 검증은 격리 검증자 다수결이다. 검증 정책 표지가 있는 새 리비전은 라운드마다 2명이고, 표지가 없는 옛 리비전은 3명이다([정본](../../agents/isolated-adversarial-verifier.md) «라운드·종료·마무리 정리»). 개발 루프에서는 Codex 를 부르지 않는다(MED·LOW 가 많아도 숨은 HIGH 를 묻지 않는다 — 2026-10-05 사용자 결정). 심각도와 고치는 범위는 [검증 규칙 정본](../../agents/isolated-adversarial-verifier.md)의 «심각도와 고치는 범위의 정본» 절을 따른다.

## 경로와 도구

이 스킬은 경로를 하드코딩하지 않는다. 처음 한 번 아래로 묻고, 이후 `<docs>` 같은 자리표시자는 그 출력 값이다.

```bash
DLP="<이 스킬 폴더>/scripts/dlp.py"   # 스킬이 로드된 실제 경로 기준. 다른 스킬에서는 ../develop-looping-process/scripts/dlp.py
python3 "$DLP" paths [--feature <feature>]   # key=value 줄. 없는 것은 "(없음)" 이 붙는다
python3 "$DLP" gates                         # 게이트 명령, 한 줄에 하나
```

`<docs>`=`docs` · `<state>`=`state` · `<status>`=`status` · `<specs>`=`specs` · `<impl>`=`impl` · `<private>`=`private` 이다.
`tool.<이름>`·`ref.<이름>`·`ci.remote` 도 같은 출력에서 읽고, `(없음)` 이 붙은 도구는 그 자리에 적힌 대체 절차를 쓴다.
설정 파일 `.dlp/config.json` 의 스키마는 [`references/project-config.md`](references/project-config.md) 다. 설정이 없으면 기본값으로 돈다.

## 무엇 — 역할 한정

이 스킬은 **라우터**다. 각 Phase 가 "무엇을 어떻게" 하는지는 아래 Phase 스킬이 이미 갖고 있다.
여기서는 **지금 어느 Phase 인지 판정 → 다음 스킬 호출 → 게이트·핸드오프·수렴만 강제**한다.
절대 각 Phase 절차를 이 파일에 복붙하지 않는다(재발명 금지). 프로세스 원문 = `ref.process`.

> **2026-07-24 — "검증 가능한 상태 머신"으로 승격.** 이 라우터는 이제 **손상 가능한 마크다운 표를 읽어 해석하지 않는다.** 상태는 기계가독 `develop-looping-process-state.json`(SSOT)에 있고, **`dlp.py`(`$DLP`) 가 순수 함수로 다음 액션을 계산**한다(`dlp route`). 불변식은 validator 가 강제하고(`dlp validate`), `status.md` 는 그 **생성 뷰**다(손편집 금지). 설계 정본 = [`dlp-state-machine-design.md`](references/dlp-state-machine-design.md) (v2·v3 절이 상위 규정 — v3 이 최신).

## 상태 머신 — SSOT · 도구 · 모델

- **SSOT = `<state>`** (커밋 대상, 기계가독). 사람 대면 표 `<status>` 는 `dlp render` 로 뽑는 **생성물** — 직접 고치지 말고 state 를 뮤테이션한다.
- **도구 = `python3 "$DLP"`** (stdlib only, 앱 dart 게이트와 격리 — `flutter analyze/test` 무관). 서브커맨드: `paths` · `gates` · `validate` · `route` · `render[ --check]` · `selftest` · `metrics[ --json]` · `audit[ --source --out]` + 뮤테이션(`add-track`·`set-phase`·`approve`·`add-evidence`·`set-counts`·`add-cycle`·`set-close-rule`·`set-track-status`·`mark-track-done`·`set-release`·`set-sim`·`set-head`·`add-block`/`resolve-block`·`add-await`/`resolve-await`·`add-deferred`·`add-handoff`·`add-cross-cutting`/`close-cross-cutting`·`set-needs-human`/`clear-needs-human`·`set-lane`·`set-review-min`·`ack-analysis`·`add-triage`). 모든 뮤테이션은 kind별 필수필드·불변식을 검증하고 실패 시 거부한다.
- **트랙 모델**: `BRANCH ⊃ TRACK ⊃ REVISION ⊃ {PHASE_RUN · EVIDENCE · CYCLE}`. **직렬 = 한 브랜치에 active 트랙 1개**(브랜치가 다르면 병렬 OK → 데드락 해소). in-flight 를 "pass 있고 미완" 으로 파생하지 않고 **명시 상태**로 둔다: `active`(지금 몲) / `parked`(멈춤) / `done`.
- **완료 = `completion_predicate`**(route·validator 가 공유하는 단일 술어): `승인(logic&ui)` ∧ `P2 GREEN@head` ∧ `P3(수렴 또는 skip)` ∧ `P4` ∧ `P5(수렴)` ∧ `counts 0/0` ∧ `P6` ∧ `미해소 ⛔BLOCK 없음`. **어느 것도 산출물로 추정하지 않는다** — 증거·카운트가 명시돼야 한다. 옛 리비전의 수렴은 무발견 2연속(`clean_streak≥2`)이거나 라운드 상한 종료(P3 는 `round≥1`, P5 는 `round≥2` ∧ 그 단계의 가장 최근 사이클 `high` 가 정수 0)다(아래 «수렴(옛 리비전)»). 검증 정책 리비전은 이 수렴 대신 라운드 기록으로 수렴을 판정한다(아래 «검증 정책 리비전»). 짧은 경로 리비전은 `승인` ∧ `P2 GREEN@head` ∧ `미해소 ⛔BLOCK 없음` 만 본다(아래 «진행 경로»). 검증 정책 리비전은 P3·P4·P5 마다 라운드 기록에 따른 수렴과 마무리 정리 기록이 더 붙는다(아래 «검증 정책 리비전»).

**반복 작업은 [번들 스크립트](references/workflow-scripts.md)로 묶는다.** 호환 원격 게이트는 `gate_cycle.py`, 지정 경로 커밋·푸시는 `commit_push.py`, 검증표 집계·원장 기록은 `ledger_apply.py`, 정해진 기기 조작은 `sim_steps.py` 를 쓴다. 단계 담당·검증자는 구현과 판단을 맡고, 푸시·게이트·원장 기록은 기존 담당자가 실행한다.

## 한 번 도는 법 (dlp 가 판정, 라우터는 실행·기록만)

1. **preflight** — 상태가 성한지 먼저 검사:
   ```bash
   python3 "$DLP" validate && python3 "$DLP" selftest && python3 "$DLP" render --check
   ```
   하나라도 실패하면 멈추고 사람에게 보고한다(상태 불변식 깨짐 / 라우팅 회귀 / 뷰 드리프트 — 뷰는 `dlp render` 로 복구).
2. **다음 액션 계산** — `python3 "$DLP" route`. 브랜치별로 `ACTION(→스킬)` · `STOP` · `DONE` 을 낸다(순수 계산, LLM 해석 아님).
3. **STOP 이면 멈추고 사람에게 보고.** 정지 사유(=사람 결정점) 그대로: 승인 대기 · ⛔BLOCK · 에스컬레이션(옛 리비전은 round>3, 검증 정책 리비전은 3라운드 HIGH 원인 분석·4라운드 HIGH 사용자 보고) · "active 트랙 미지정"(활성화 결정) · 직렬 위반 · sim UDID 미지정 · branch needs_human. **스스로 승인·강행 금지.** (게이트 RED·미검증 phase 는 STOP 이 아니라 `ACTION(→feature-implement/…)` 으로 루프백한다 — 사람 개입 불필요.)
   - **물을 것이 있으면 채팅 표가 아니라 결정 페이지로 올린다** — 증거 이미지(시안 프레임·시뮬 캡처) 위에 질문을 핀으로 꽂아 Artifact 로 발행하고, 답은 그 페이지의 `db` 에서 `ArtifactData` 로 읽어 온다. 형식·핀 좌표 계산·db 스키마 = [`_shared/decision-page.md`](../_shared/decision-page.md). 페이지를 냈다고 승인이 된 것은 아니다 — ⛔ 는 `dlp add-block` 으로 원장에 그대로 남기고, 답이 올 때까지 STOP 을 유지한다.
4. **ACTION 이면 그 스킬을 `Skill` 툴로 호출**한다(route 가 준 스킬·사유대로). P3=`visual-verify`·P7=`pr`·P2 계측=`ga4-instrument`·실측=`figma-sync` 는 기존 스킬 그대로.
5. **스킬이 끝나면 dlp 뮤테이션으로 결과를 기록**한다(`set-phase`·`add-evidence`·`add-cycle`·`set-counts`…). 모든 뮤테이션은 **끝에 자동으로 validate+render** 하니, 상태를 깨는 기록은 거부돼(파일 안 바뀜) 라우팅이 늘 성하다. **P3(`visual-verify`)·P7(`pr`)·종단(`designer-handoff-report`)은 진행판을 모르는(ledger-blind) 스킬이라, 그 전이는 라우터가 소유해 기록**한다(P3 `set-phase … --clean-streak`(옛 리비전. 검증 정책 리비전은 `add-cycle … --verifier-count` 와 `set-phase … P3 pass`)·preflight FAIL→P2 되돌림·`set-release`·트랙 브랜치 이관은 `add-handoff`).
6. **완료 직전 — head 를 묶는다.** P6 이 pass 나 skip 으로 끝났는데 route 가 «완료 전 head-bound 게이트/리뷰 증거 보강 필요 (R3/R12)» 를 내면, 코드를 고칠 일이 아니라 그 리비전의 최종 코드 head 를 적을 일이다. 지금 git HEAD 가 그 코드 커밋이고 작업 트리가 깨끗하면 `dlp capture-head <t> <rev>` 로 적는다(지금 HEAD 를 그대로 적는다). 원장 기록으로 트리가 더럽거나, 원장을 따로 커밋해 HEAD 가 코드 커밋에서 옮겨 갔으면 `dlp set-head <t> <rev> <코드 sha>` 로 적는다. 이 sha 는 P2 게이트와 P3~P5 리뷰의 `--head-commit` 에 적은 것과 글자까지 같아야 한다. 그래서 `--head-commit` 에는 늘 `git rev-parse HEAD` 의 전체 sha 를 쓴다. 최종 head 의 P2 게이트가 없으면(P3 뒤에 코드가 바뀌었으면) 최종 head 로 `dlp add-evidence <t> <rev> gate --phase P2 --result GREEN --head-commit <최종 sha>` 를 적는다. 도구는 그 순간 P3~P6 의 pass 와 counts 를 되돌린다. 그래서 route 가 다시 내는 visual-verify 부터 최종 head 에서 P3~P5(갭이 있으면 P6 까지)를 다시 통과시켜야 한다(`dlp.py` R3 — 도구 동작이다). 게이트를 `--carry-p3` 로 적으면, 앞 head(가장 최근 GREEN 게이트)와 최종 head 사이에 바뀐 파일이 전부 화면과 무관한 경로(기능의 cubit·repository·provider·model·analytics 폴더, `<f>_module.dart`, 시험, 문서, 하네스)일 때 P3 통과만 이어받는다(2026-10-13 사용자 결정). 목록 밖 파일이 하나라도 바뀌면 화면 쪽으로 보고, ROI 계약은 docs 아래여도 화면 쪽이다. 출처 P3 리뷰는 그 리비전의 리뷰 정족수 이상이어야 한다. P4·P5 는 이어받지 않는다. 바뀐 파일 목록이 증거에 남고, 조건이 안 맞으면 도구가 이유를 출력하고 평소처럼 되돌린다. 수용조건 대조 표지 리비전은 최종 head 게이트 뒤 `ac_check` 도 그 코드 커밋 sha 로 다시 적는다(원장 커밋이 뒤에 쌓여 있어도 된다). route 가 DONE 을 내면 `dlp mark-track-done <t>` 로 닫는다.
7. 막힘 없으면 2로 반복하고, 정지점(승인·에스컬레이션·전 기능 완료)에서 멈춘다.

## 강제 게이트 (route 가 STOP 으로 표면화 · validator 가 뮤테이션에서 거부)

- **승인 게이트.** `approved.logic&ui` + 승인 증거(`kind=approval`) 없이는 P2/P3 진입 불가(validator `I-A`). ui 승인은 rois 다이제스트도 요구. `logic_only` 는 P2 로직 절반만 열고 **P3 진입 금지**.
  - **승인 올릴 때 매핑 그림 동반**(서버 응답을 그리는 화면일 때). feature-plan 1.3b 의 매핑 그림(`tool.datamap` 산출. 도구가 없으면 feature-plan 1.3b 의 대체 절차)을 Artifact 로 함께 올린다 — 사람이 정할 것은 `status:"decide"` 로 **그림 위에** 표시돼야 한다. 그 `decide` 항목과 미결 질문은 [결정 페이지](../_shared/decision-page.md) 로 내서 사람이 **고르면 저장되게** 한다(글로만 나열하면 답이 채팅에 흩어져 재조립이 필요하다). 표·글머리표만으로 결정을 물으면 리뷰어가 화면 어느 자리 이야기인지 재조립해야 해서 승인이 늦어진다(2026-08-19 실증). ⚠️ 이 항목만은 **`dlp.py` 가 기계로 막지 않는다**(approval 증거 필수필드에 없음) — 라우터가 승인 올릴 때 눈으로 확인한다.
- **게이트 초록.** P2 pass = 양 절반 pass + 최신 P2 gate `GREEN@head`. **코드가 바뀌어 새 P2 gate 가 찍히면 하위 phase(P3~P6) pass 를 자동 무효화**(stale GREEN 차단).
- **수용조건 대조(2026-11-20 사용자 결정 «1,2 반영»).** `add-track` 이 만드는 새 리비전에는 `ac_trace` 표지가 붙는다. 그런 리비전의 P2 는 위 조건에 셋을 더 요구한다. RED 기록, 최신 P2 게이트 head 에서 통과한 `ac_check`(승인 스펙의 조건 ID 와 테스트 태그의 기계 대조), 구현 코드를 보지 않은 격리 검증자 1명의 SOUND 대조 리뷰(그 리뷰가 본 조건이 지금 조건과 같아야 한다)다. 빠지면 route 가 «P2 수용조건 대조 미완» 으로 feature-implement 를 낸다. 위 6. 처럼 최종 head 로 게이트를 다시 적었으면(`--carry-p3`·`--triage-fix` 포함) `ac_check` 도 그 head 로 다시 적는다. 승인은 `approve --ac-spec` 으로 조건 ID 를 동결한다. 정본 = [`_shared/ac-trace.md`](../_shared/ac-trace.md). 표지가 없는 기존 리비전은 예전대로다.
- **기능 단위 직렬 = 브랜치당 active 1개**(`I-B`). 같은 브랜치에서 둘째 트랙을 activate 하려는 뮤테이션은 거부된다. 여러 기능이라도 **브랜치가 다르면 병렬 OK**(예: `feat/a` 와 `feat/b`). 여러 기능을 한 회차로 묶어 워커들에게 나눠 맡기려면 `develop-batch` 를 쓴다 — 묶음 하나가 이 루프 한 바퀴이고, 진행판 기록·게이트·기기·머지·보고는 오케스트레이터 하나가 회차 트리에서 맡는다.
- **수렴(옛 리비전).** 검증 정책 표지가 없는 리비전의 P3·P5 는 깨끗한 라운드가 **clean_streak≥2**(`STREAK_CONVERGE`) 연속이거나, **정한 라운드 이상 돌았고 가장 최근 라운드 사이클의 HIGH 가 0** 이면(`ROUND_CLOSE_MIN_BY_PHASE` — 라운드 상한 종료, 2026-10-04 사용자 결정) 완료로 친다. 정한 라운드는 P3 가 1(2026-10-13 사용자 결정 «P3 1라운드 HIGH 0이면 닫기»), P5 가 2다. P5 의 1라운드 단발은 안 된다. route 가 강제한다. 깨끗한 라운드는 P3 에서 confirmed HIGH 가 0 인 라운드이고, P5 에서 confirmed GAP 이 새로 붙지 않은 라운드다. P4·P6 은 연속 조건이 없다. 심각도와 고치는 범위는 [정본](../../agents/isolated-adversarial-verifier.md)을 따른다.
- **검증 정책 리비전(2026-11-02).** 이 판의 `add-track` 은 새 리비전에 검증 정책 표지(`verify_rule`)를 붙인다. 표지가 있는 리비전의 P3·P4·P5 는 [정본](../../agents/isolated-adversarial-verifier.md) «라운드·종료·마무리 정리» 절을 따르고, 이 절의 «수렴(옛 리비전)»·«에스컬레이션» 문장은 표지가 없는 리비전에만 걸린다. 규칙은 정본에만 있고, 여기에는 도구가 기록으로 받는 방법만 적는다.
  - 라운드 한 건은 `dlp add-cycle <t> <rev> --phase <P> --high <n> --medium <n> --low <n> --verifier-count <격리 검증자 수>` 한 줄이다. 검증자 수가 그 리비전의 정족수보다 적으면 명령이 거부한다. P5 는 HIGH GAP 만 `open_gaps` 에 세고, MED·LOW GAP 은 마무리 정리로 보낸다. 옛 기록의 `--gaps` 값은 당시 P6 로 넘긴 MED·LOW 수이므로 마무리 정리에서 뺀다. 이 리비전의 수렴 판정은 `set-phase` 의 `--round`·`--clean-streak` 을 보지 않는다.
  - 1라운드 종료(2026-11-03 사용자 결정, 정본 «개발 루프 1라운드 종료»). 이 판의 `add-track` 은 새 리비전에 1라운드 종료 표지(`close_rule`)도 붙인다. 표지가 있으면 가장 최근 라운드 HIGH 가 0 일 때 1라운드에서도 그 단계 검증을 마친다. 표지 없이 도는 검증 정책 리비전에 새 규칙을 쓰려면 `dlp set-close-rule <t> <rev> --by <누가> --at <언제> --reason <사유> [--page <결정 페이지 URL>]` 로 붙인다. 1라운드가 깨끗했는데 라운드를 더 적은 리비전에는 붙지 않는다(validate `I-VP`). route 문구가 그 리비전이 따르는 종료 조건을 말한다.
  - 라운드는 새 head 를 넘어 이어 센다. 고친 뒤 도는 라운드가 같은 검증의 다음 라운드이기 때문이다. 검증을 마친 단계가 새 head 게이트로 무효가 되면 도구가 그 자리부터 새 검증을 연다(`phases.<P>.round_from`). 마친 검증에 라운드를 더 적으면 명령이 거부한다.
  - 3라운드에도 HIGH 가 남으면 route 가 STOP 을 낸다. 격리 에이전트 한 명(Agent 호출 `model: "opus"`, `effort: "high"` — 2026-11-27 스모크 테스트 결정)으로 원인을 분석해 정책 충돌이 아니면 `dlp ack-analysis <t> <rev> --phase <P> --by <누가> --cause <원인과 파일:라인> --policy-conflict no` 를 적고, 그래야 4라운드가 열린다. 정책 충돌이면 `add-block` 으로 사용자에게 묻고, 답을 `resolve-block` 으로 적은 뒤 `--policy-conflict yes --block <id>` 로 분석을 적는다. 4라운드에도 HIGH 가 남으면 route 는 사용자 보고 STOP 을 내고, 5라운드는 명령과 validate 가 거부한다.
  - 마무리 정리는 P3~P5 를 모두 마친 뒤 한 번 한다. 단계마다 마지막 라운드의 MED·LOW 개수만큼 `dlp add-triage <t> <rev> --phase <P> --severity medium|low --desc <상세 내용> --fix <고치는 방법> --impact H|M|L --difficulty H|M|L --time H|M|L --status fixed|reported [--ref <고친 커밋 sha 나 시험 경로>]` 를 적어야 트랙을 완료로 친다. 고쳐야 하는 항목인지는 `dlp.py` 의 판정 함수 `triage_must_fix` 와 상수 `TRIAGE_FIX_RULE` 한 곳이 정한다. 고쳐야 하는 항목은 고친 뒤 `fixed --ref` 로만, 나머지는 `reported` 로만 받고(`--ref` 없이) 어긋나면 명령과 validate(`I-TR`)가 거부한다. 항목 수가 마지막 라운드 기록과 다르면 완료로 치지 않는다. `reported` 로 남은 항목은 완료 보고와 PR 본문에 넣는다.
  - 마무리 정리에서 고친 커밋은 게이트만 다시 초록으로 만들고 P3~P5 를 다시 돌리지 않는다(2026-11-02 사용자 원문 «이후에 다 되면 그때 MED LOW 나온 걸 수정하고 보고서 작성»). 게이트를 `dlp add-evidence <t> <rev> gate --phase P2 --result GREEN --head-commit <고친 sha> --triage-fix` 로 적으면 도구가 P3~P6 통과와 counts 를 되돌리지 않고, 최신 P3~P5 리뷰를 새 head 로 옮겨 적은 뒤 고친 항목을 봉인한다(`triage_seals` 에 앞·새 head 와 바뀐 파일 목록). 검증-수정 반복(`loops.verify`)도 세지 않는다. P3~P5 를 마쳤고 정리가 다 적혔고 봉인되지 않은 fixed 항목이 있을 때만 받는다. 봉인되지 않은 fixed 항목이 있으면 완료로 치지 않는다. 그 뒤 `set-head` 로 새 head 를 적는다.
  - `add-deferred` 는 이 리비전에서도 쓴다. 재설계를 마친 원인에서 새로 나온 LOW GAP 을 미룰 때, 갭 수정(P6)의 재검증이 새로 찾은 MED·LOW 를 미룰 때(정본 «라운드·종료·마무리 정리» 의 P6 재검증 문장), 검증 라운드에서 나오지 않은 의도된 동작·외부 대기를 적을 때다. P3·P4·P5 검증 라운드의 MED·LOW 는 `add-deferred` 가 아니라 `add-triage` 로 적는다.
- **리비전별 리뷰 정족수.** 리뷰 정족수는 기본이 격리 검증자 3명(`REVIEW_MIN`)이다. 사람이 리비전마다 2명이나 3명으로 정하면 `dlp set-review-min <t> <rev> <n> --by <누가> --at <언제> --reason <사유> [--page <결정 페이지 URL>]` 로 적고, 그 리비전의 리뷰 정족수가 그 값이 된다(2026-10-30 사용자 결정 «라운드마다 검증자 2명»). add-evidence 의 review 검사, 완료 판정, validate 의 `I-EV`·`I-Q`·`I-CARRY`, P3 이어받기가 모두 같은 값을 쓴다. 2 아래나 3 위, 누가·언제·사유가 빠진 기록은 명령과 validate(`I-RM`)가 거부한다. 기록이 없으면 옛 리비전은 예전대로 3명이고, 검증 정책 리비전은 2명이다. 2명 리뷰를 적은 뒤에 3으로 올리면 그 리뷰가 `I-EV` 에 걸려 거부되므로, 올리려면 2명 리뷰를 적기 전에 올린다.
- **에스컬레이션.** 검증 정책 리비전의 P3·P4·P5 는 위 «검증 정책 리비전» 의 3·4라운드 STOP 이 round 브레이크를 대신한다. 검증-수정 반복 브레이크(`loops.verify`)와 P6 브레이크는 두 리비전 모두에 걸린다. 옛 리비전은 같은 루프 round>3 → route 가 `STOP`(사람에게 — 스펙·하네스 문제 가능). round 는 새 head 마다 지워지므로, head 를 넘어 세는 브레이크가 따로 있다(2026-10-13). 앞 head 에서 검증을 했으면(P3~P6 통과나 그 head 의 리뷰. 이어받은 P3 와 남은 wip 은 치지 않는다) 새 head 게이트를 적을 때마다 `loops.verify` 가 하나 는다. 마지막 사람 확인 뒤 3회를 넘으면 STOP 이고, 이 STOP 은 P2 게이트 확인보다 먼저 걸린다. 사람 답을 받으면 `dlp ack-loops <t> <rev> --by <누가> --reason <답 요지>`(STOP 일 때만 받는다). P5 사이클에 `--root-theme` 로 근본 원인을 적으면 같은 원인이 다시 나올 때 route 가 재설계를 안내한다. 재설계(`note --phase P6 --theme --redesign`)를 마친 원인에서 새로 나온 LOW 는 `add-deferred` 로 미루고 open_gaps 에서 뺀다. HIGH·MED 는 그대로 고친다. 그 head 에서 P3·P4 를 마치기 전에 P5 가 GAP 을 확정해 open_gaps 가 0 보다 크면 route 는 P3·P4 보다 갭 수정을 먼저 낸다(P5 먼저 — 개발 일괄 진행이 쓴다. NEEDS_SIM 만 있으면 P3·P4 가 먼저다). P3·P4·P5·P6 모두 같다(P4 는 2026-10-02 에 더했다). 브레이크는 `round` 를 세므로 라우터가 라운드마다 `dlp set-phase <t> <rev> <P> wip --round <n>` 으로 적는다. P4 는 round 를 안 적어도 같은 루프의 P4 사이클(`add-cycle`) 수로 센다. 이 판이 적은 사이클이면 심각도가 없는 옛 형태도 센다. 이 판 전에 적힌 옛 사이클은 어느 루프 것인지 가릴 수 없어 세지 않는다. 같은 루프는 마지막 P4 통과와 현재 head 의 P2 게이트 가운데 늦은 쪽 뒤다.
- **⛔BLOCK(명시 요청 이견).** 사용자 리터럴 요청과 판단이 충돌하면 `dlp add-block`(하드) → route `STOP`. `resolve-block` 전엔 그 트랙 done 불가(명시 요청을 "이미 정상" 으로 강등·은폐 금지 — `ref.app_rules`(기본 `AGENTS.md`)의 명시 요청 계약 — 사용자가 콕 집어 지시한 값·동작은 에이전트 판단보다 우선하고, 어긋나 보이면 혼자 바꾸지 말고 ⛔BLOCK 으로 물어 답을 받은 뒤 진행한다). 외부 대기(BE·디자이너)는 `add-await`(소프트, 비차단)로 구분한다.
- **진행 경로(전체 / 짧은).** 리비전의 `lane` 필드가 경로를 정한다. 필드가 없으면 전체(P1→P7)이고, 기존 트랙은 모두 전체로 읽힌다. 짧은 경로는 P1(간이 계획)→P2(TDD·게이트 초록)→P7 이고, P3~P6 은 status 를 건드리지 않은 채 «경로 선택으로 생략»으로 파생된다. 고르는 사람은 개발자이고 고르는 자리는 P1 승인 결정 페이지다(추천 기준·질문 형식 = `feature-plan` «진행 경로»). 답을 받으면 `approve` 보다 먼저 `dlp set-lane <t> <rev> full|short --by <누가> --at <언제> --recommended <추천안> [--page <결정 페이지 URL>]` 로 기록한다. 기록(누가·언제·추천안·lane 증거)이 없는 짧은 경로는 validate 가 거부한다(`I-L`). P2 중에 범위가 커지면 언제든 `set-lane … full --reason <이유>` 로 되돌리고, route 가 P3 부터 다시 낸다. 반대로 전체→짧은 은 P2 가 시작되기 전(P2 status 가 unknown 이고 P2 gate 증거가 없을 때)까지만 된다. `set-lane` 이 거부하고, P2 gate 뒤에 짧은 경로를 고른 기록은 validate 가 거부한다(`I-L4`). P3~P6 흔적이 남은 짧은 경로도 거부한다(`I-L2`). **무응답은 승인이 아니다.** `add-track` 이 만드는 새 리비전에는 `lane_required` 표지가 붙고, 그런 리비전은 경로 기록 없이 `approve` 가 거부되며 validate 도 거부한다(`I-L3`). 그래서 진행 경로 답이 없으면 route 는 «P1 승인 대기(진행 경로 답 포함)» STOP 에 머물고, 전체로도 짧은 경로로도 넘어가지 않는다. 표지가 없는 기존 리비전은 예전처럼 경로 기록 없이 승인되고 전체로 읽힌다.
- **파괴적 액션 금지.** 되돌릴 수 없는 서버 동작(계정 삭제·결제 등)의 최종 제출은 sim/MCP 에서 누르지 않는다 — 위젯/cubit 테스트로만.

## 새 기능 킥오프 — Figma 기획서로 시작

사용자가 Figma 기획서(링크/node-id)를 주며 "이거 개발할거야"·"이거 만들자" 라고 하면 새 기능 7-Phase 루프 시작 신호다. 바로 코드부터 짜지 않는다:

1. **기능 식별·명명**(모호하면 1줄 되묻기), snake_case feature 명 확정.
2. **트랙 추가** — `dlp add-track <id> --feature <f> --title <t> --branch <b>` (phases 전부 `unknown`·`status:parked` 골격을 만들고 자동 validate). 그다음 `dlp set-track-status <id> active`(그 브랜치에 다른 active 트랙 있으면 뮤테이션이 거부 → "먼저 그거 끝내라" 보고).
3. **P1 으로** — `dlp route` 가 `feature-plan` 을 낸다. 그 Figma URL/node-id 를 함께 넘겨 P1a(`figma-sync extract_doc` 실측)부터: **P1a figma-sync → P1b 스펙 → ⛔사람 승인(`dlp approve`) → P2 → …**. (P1b 4단계 팬아웃 전체는 설계·미배선 — `feature-plan` §1.1~1.4 순차 대행, ROI 후보만 화면이 셋 이상일 때 화면 작업자로 부분 배선. 상세 [`spec-orchestration.md`](references/spec-orchestration.md).)

## 사이클·증거·핸드오프 — 이제 커밋되는 state.json 안에 (구 gitignored 원장 폐기)

라운드마다 발견/해결/잔여는 `dlp add-cycle`, 게이트/리뷰/라이브E2E/회귀/승인/머지 증거는 `dlp add-evidence`(kind별 필수필드) 로 **커밋 대상 state.json** 에 append 된다(설계 §R12). `add-cycle` 은 2026-10-02 부터 심각도별 개수 `--high --medium --low`(그 심각도 발견이 없으면 0 을 적는다)를 받아 시각과 함께 남긴다. 이 판의 `add-track` 이 만든 새 리비전은 이 셋이 필수이고, 검증 정책 리비전의 P3·P4·P5 라운드에는 `--verifier-count` 도 필수다. 옛 리비전은 심각도 없는 옛 형태도 경고와 함께 받는다(그 사이클은 지표에는 안 잡히고 P4 브레이크에는 센다). `--found` 는 생략하면 셋의 합이고, 주면 합과 같아야 한다. 규칙을 바꾼 효과는 `dlp metrics` 로 재고, 비교 기준선은 `ref.ledger_baseline` 이다(없으면 기준선 없이 지금 값만 본다). gitignore 로 잃던 실행 이력이 감사·핸드오프 가능해졌다. 종단/요청 시 `dlp render` 가 사이클 롤업·라운드별 상세를 뷰로 뽑는다. 사람이 "몇 사이클 돌았어"·"루프 요약" 을 물으면 state.json 의 `cycles`/`evidence` 를 읽어 표로 보고한다.

## 단계 담당 — P1·P2·P6 은 단계마다 새 담당에게 맡긴다

본 세션은 전체 진행만 맡는다. 기능 하나를 돌 때 P1 은 `plan-lead`(Opus high), P2·P6 은 `build-lead`(Opus xhigh)를 **단계마다 새로** 띄운다
(2026-11-23 사용자 «본세션은 전체진행을 관장해야하는데», «다 바꾸자 함께 바꾸자»). 넘기는 파일은 깃에 올라가지 않는
`<private>/stage-handoff/<feature>/` 에 둔다(프로젝트의 `.gitignore` 에 `<private>` 를 넣는다). 형식과 지킬 것의 정본은 [`_shared/stage-lead.md`](../_shared/stage-lead.md) 다.

| 단계 | 일하는 쪽 | 본 세션 |
|---|---|---|
| P1 | `plan-lead` 1명(화면이 셋 이상이면 화면 작업자를 동시에) | 계획 검증(정족수만큼), 결정 페이지, 승인 기록 |
| P2 | `build-lead` 1명(커밋까지) | 계측, push·게이트, 수용조건 대조 1명 |
| P3·P4·P5 | 검증자(지금 그대로) | 검증자 띄우기, 집계, HIGH 수정과 마무리 정리(지금 그대로) |
| P6 | `build-lead` 1명(커밋까지. P2 담당을 잇지 않는다) | push·게이트, 재검증, 갭 문서 갱신 |
| P7 | 본 세션(`pr`, 지금 그대로) | 항목별 검증, 머지 |

P5 의 기기 레인(2026-11-26)은 위험이 큰 엣지 다섯 개까지를 시뮬레이터에서 직접 조작하는 자리다. 단독 실행에서는 P4 를 마친 그 빌드·그 기기로 P4 바로 뒤에 돌고, 그다음 P5 정독 라운드를 띄운다. 행을 고르는 기준과 절차는 `feature-scenario-audit` «기기 레인» 이다.

세션이 끊긴 뒤 다시 들어오면 `dlp route` 뒤에 그 단계의 인수인계 파일부터 본다(정본 «담당이 멈추거나 다시 필요할 때»).

작은 변경은 이 루프가 아니라 `develop-lite` 로 한다. 일괄 진행(`develop-batch`)은 묶음 워커가 이미 이 자리다.

## 재사용 스킬 로스터

- 새 Phase 스킬: `feature-plan`(P1) · `feature-implement`(P2) · `feature-runtime-qa`(P4) · `feature-scenario-audit`(P5) · `feature-gap-fix`(P6).
- 종단(전 기능 완료 후): `designer-handoff-report`(완성 화면 작은 기기·기준 기기·Figma 3열 리포트 — 판정 아님).
- 기존 스킬(그대로 호출): `visual-verify`(P3) · `pr`(P7) · `ga4-instrument`(P2 계측) · `figma-sync`(실측) · `korean-writing`(한국어 산출물 규칙 — 긴 산출물은 `korean-writer` 에이전트).
- **기획서 대조**(사용자 결정 2026-11-19): P1 계획서의 «기획서 대조» 절(Figma 와 다르게 만들거나 Figma 에 없는 것)은 결정 페이지 답과
  P2~P6 에서 새로 정한 것까지 더해 P7 PR 본문 «## 기획서와 다른 점» 으로 옮긴다. 판정하는 순간 채팅에 한 줄로 알리고 진행한다.
  트랙을 마치고 사용자에게 건네는 완료 보고에도 «기획서에는 적혀 있지 않았는데 추가로 작업한 사항» 절을 둔다(줄이 없으면 «없음 —
  기획서대로 만들었다»). 정본 = [`_shared/spec-diff-marks.md`](../_shared/spec-diff-marks.md).
- `agents/`(이 저장소 [`../../agents/`](../../agents/)) 선언형 검증자 둘: `isolated-adversarial-verifier`(읽기전용, P5·P6) · `runtime-qa-verifier`(조작 레인 증거 판정 · «기기 직접» 행만 sim/MCP 구동, Edit/Write 차단, P4 와 P5 기기 레인 — 조작은 `tool.sim_drive`, 없으면 ios-simulator / marionette MCP). 없는 스킬은 부르지 않는다.

## 역할별 모델·effort (2026-11-03)

서브에이전트는 정의 파일(`../../agents/*.md`) 머리말의 model·effort 로 돈다. Agent 호출에 effort 를 넘기면 정의보다 그 값이 이긴다(2026-11-22
실측). 개발 루프에서는 수용조건 대조 검증자(아래 «P2 계획-테스트 대조» 행)를 이렇게 `model: "opus"`, `effort: "high"` 로 띄우고, P1·P2 컴포넌트 검토·P3·P4·P5·P6·P7 검증자와 3라운드 원인 분석도 아래 표대로 호출 인자를 준다(P1·P2 컴포넌트 검토·P3·P4·P5·P6·P7·3라운드 원인 분석 자리는 이 표가 정본이다. 그 값 자체는 기계 대조가 없고, 교차 검증 짝에 두 모델이 다 있는지는 `tool.verify_roles` 가 있으면 그 mix 대조가 본다. 없으면 호출 인자를 사람이 눈으로 본다). 정의가 없는 `general-purpose` 를 model 없이 띄우면
부모(오케스트레이터)의 모델·effort 를 물려받는다. 그래서 정의가 없는 역할은 Agent 호출에 값을 넘긴다.
이 표는 2026-11-03 사용자 요청(«격리에이전트와 코덱스에게 개발루프별 모델 추천받고 그 근거까지 받아서 적용해»)에 따라
격리 에이전트와 Codex 두 상담이 같은 값을 낸 것만 옮겼다. 값을 바꾸려면 먼저 재고 사용자 승인을 받는다.
«P5 코드 정독 감사 · P6 갭 재검증» 행과 «P7 PR 항목별 검증» 행은 2026-11-25 «Claude 설정 결정» 에서, «P3 시각 판정» 행은 같은 날 «Claude 설정 결정 2차» 에서 사용자가 값을 직접 정했다. 셋 다 정의를 두고 호출 인자로 값을 준다.
2026-11-27 사용자 결정 «나머지 다 옮길 수 있도록 하자» 로 손일과 범위가 분명한 자리를 내렸고(P1 자료 모으기 · P3 캡처 · YAML 옮기기 → medium, P7 → high), 같은 날 사용자 결정 «opus 로만 하거나 소넷으로만 하게 하지않도록 해줘 opus sonnet 이 두가지 쓰도록 해줘 격리에이전트로 교차검증할때말이야» 로 교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 둔다(한 명 이상은 Agent 호출에 `model: "opus"`). 결함·엣지 케이스를 찾는 한 명 자리는 같은 날 스모크 테스트 뒤 2026-11-27 사용자 결정 D1(스모크 테스트 뒤 «D1~D4는 네 추천대로 해»)로 Opus high 로 옮겼다(P2 컴포넌트 검토 · P2 계획-테스트 대조 · 3라운드 원인 분석). D2 로 QA 시나리오 작성은 Sonnet xhigh 그대로, D4 로 P1 · P3 · P5 정독 · P6 교차 검증 짝의 Opus 쪽 effort 는 xhigh 그대로다(P4 · P5 기기 레인 판정 짝은 정의 값 high 를 함께 쓴다).

| 역할 | 모델·effort | 정하는 자리 | 근거 |
|---|---|---|---|
| 오케스트레이터 | Opus · xhigh | 세션 설정 | 비용의 큰 몫이 캐시 읽기라 모델을 내려도 절감이 작다(`../develop-batch/SKILL.md` «판정이 없는 일은 가벼운 설정») |
| P1 계획 책임 | Opus · high(일괄 진행은 xhigh) | `plan-lead`(일괄 진행은 `develop-batch-worker`) | 승인 뒤 State·Cubit·ROI 가 동결되어 틀리면 재승인으로 돌아간다. 2026-11-23 시험에서 high 와 xhigh 의 차이가 보이지 않았고(합치며 판정 72/72 대 72/72, 뒤집힌 결정 120/120 대 120/120) medium 은 6번 중 3번이 폐기된 기능을 놓쳤다. 사용자 «High해도 충분해보이긴하네». 묶음 워커는 P2·P6 도 맡아서 xhigh 그대로다 |
| P1 자료 모으기(Figma 실측 추출·표 정리) | Sonnet · medium | Agent 호출 `model: "sonnet"`, `effort: "medium"` | 판정이 없는 손일(2026-10-13 결정). 2026-11-27 사용자 결정으로 high 에서 medium |
| P1 화면별 ROI 초안(논리 화면 셋 이상일 때, 시험 적용) | Opus · low | `roi-screen-author` | 2026-11-23 사용자 «그렇게 고쳐줘», 같은 날 «그렇게 하는게 좋겠어» 로 xhigh 에서 low 로 내렸다(시험 88번에서 effort 차이가 우연과 구분되지 않았고 low 가 가장 빨랐다). 코덱스 상의를 반영해 P1 담당(일괄 진행은 묶음 워커)이 이름표를 먼저 정하고 조각을 합치며 판정하는 조건으로 정했다. rois.json 작성과 최종 판정은 «P1 계획 책임» 이 한다. Sonnet 으로 낮추려면 정답표로 먼저 잰다 |
| P1 계획 검증(2명) | 한 명 Sonnet · xhigh, 한 명 Opus · xhigh | `isolated-adversarial-verifier` + Agent 호출. 한 명은 정의대로, 다른 한 명은 `model: "opus"` | 2026-11-27 사용자 결정 — 교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 둔다. 그 전에는 Sonnet 만 썼다 |
| P2 컴포넌트 검토(1명) | Opus · high | `isolated-adversarial-verifier` + Agent 호출 `model: "opus"`, `effort: "high"` | 2026-11-27 사용자 결정 D1(스모크 테스트 뒤 «D1~D4는 네 추천대로 해»)로 옮겼다 — 스모크 테스트에서 결함을 찾는 수는 Sonnet xhigh 와 같고(7/12 대 8/12) 1명당 비용 약 23%·시간 약 42% 가 줄었다. 그 전: 2026-10-13 «검증자는 Sonnet max 그대로». 2026-11-25 «Claude 설정 결정 3차» T1 답 a 로 정의를 xhigh 로 내렸다(정답표로 잰 세 번 — 수용조건 판정 문제·P3 시각 판정·결함 찾기 — 에서 HIGH 판정이 max 와 같았다) |
| P2 계획-테스트 대조(1명, 구현 코드 없이) | Opus · high | `isolated-adversarial-verifier` + Agent 호출 `model: "opus"`, `effort: "high"` | 2026-11-20 «1,2 반영». 2026-11-22 사용자 결정 «A안» 으로 max 에서 xhigh 로 내렸다. 정답표가 있는 대조 문제 세 개에서 판정이 max 와 같았고 시간은 약 5분의 1이었다(`_shared/ac-trace.md`) 2026-11-27 스모크 테스트 결정(사용자 «D1~D4는 네 추천대로 해»)으로 Opus high 로 옮겼다 |
| P2 구현(TDD) | Opus · xhigh | `build-lead`(일괄 진행은 `develop-batch-worker`) | 게이트 빨강 한 번이 약 50분이라 경계 규칙·DS 위반을 처음에 막는 쪽이 싸다 |
| P3 상태별 캡처·조작 | Sonnet · medium | Agent 호출 값(`visual-verify` §1) | 한 회차의 캡처 에이전트가 Opus xhigh 를 물려받아 281분을 돌았다. 2026-11-27 사용자 결정으로 high 에서 medium |
| P3 시각 판정(2명) | 한 명 Sonnet · xhigh, 한 명 Opus · xhigh | `isolated-adversarial-verifier` + Agent 호출. 한 명은 `effort: "xhigh"`, 다른 한 명은 `model: "opus"`, `effort: "xhigh"`(`visual-verify` 3절 (a)) | 2026-11-25 «Claude 설정 결정 2차» R3 에서 사용자가 고른 선택지 «Sonnet xhigh 1명 + Opus xhigh 1명(P5·P6 과 같게)». 2026-10-13 에는 Sonnet max 로 두어 수정자(Opus)와 모델을 갈랐다. 같은 날 지난 P3 크롭 쌍 14개 실험에서 두 설정 모두 HIGH 12/12 였고, Opus 는 MED 를 HIGH 로 올리는 일이 더 잦았다(3/6, Sonnet xhigh 2/6). 3명 이상인 옛 리비전도 두 모델이 다 들어가게 한다(2026-11-27 사용자 결정) |
| P5 코드 정독 감사 · P6 갭 재검증(2명) | 한 명 Sonnet · xhigh, 한 명 Opus · xhigh | `isolated-adversarial-verifier` + Agent 호출. 한 명은 `effort: "xhigh"`, 다른 한 명은 `model: "opus"`, `effort: "xhigh"`(`feature-scenario-audit` 2단계 · `feature-gap-fix` 5단계) | 2026-11-25 사용자 결정 «sonnet xhigh, opus xhigh 로 하자». 2026-10-13 에는 P3 와 함께 Sonnet max 로 두어 수정자(Opus)와 모델을 갈랐고 정의 머리말 주석도 그 취지다. 2026-11-25 사용자 결정으로 한 명은 Opus 다. 3명 이상인 옛 리비전도 두 모델이 다 들어가게 한다(2026-11-27 사용자 결정) |
| P4 조작 레인 · P5 기기 레인(시나리오를 YAML 로 옮기기) | Sonnet · medium(2026-11-27 사용자 결정으로 high 에서) | `sim-chunk-author` | 실행은 `tool.sim_drive`(Gemini Flash, 막히면 Sonnet high. 없으면 ios-simulator / marionette MCP 로 직접 구동) |
| P4 런타임 판정 · P5 기기 레인 판정 | 한 명 Sonnet · high, 한 명 Opus · high | `runtime-qa-verifier` + Agent 호출. 한 명은 정의대로, 다른 한 명은 `model: "opus"` | 2026-11-27 사용자 결정 — 교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 둔다. effort 는 2026-10-19 결정. P5 기기 레인(2026-11-26)은 P4 와 같은 장치를 쓰므로 같은 값이다 |
| P6 갭 수정 | Opus · xhigh | `build-lead`(일괄 진행은 `develop-batch-worker`). 담당 밖에서 작업자에게 나눠 맡기면 Agent 호출 `model: "opus"`, `effort: "xhigh"`(`feature-gap-fix` 절차 3) | 원인 군집·재설계 판단이 들어간다. 2026-11-03 회차는 작업자가 Opus 를 물려받아 GAP 10건을 닫았고 검증자 2명이 닫힘을 확인했다 |
| P7 PR 항목별 검증 | Sonnet · high | `isolated-adversarial-verifier` + Agent 호출 `effort: "high"`(`pr` 5단계) | 2026-11-27 사용자 결정으로 xhigh 에서 high.  2026-11-25 «Claude 설정 결정» Q10 에서 사용자가 고른 선택지 «Sonnet xhigh 로 통일». 그 전에는 정의대로 Sonnet max 였다. 같은 날 «Claude 설정 결정 2차» R6 에서 사용자가 고른 선택지 «/pr 5단계는 어디서 부르든 xhigh» 에 따라 개발 루프 밖에서 `/pr` 을 쓸 때도 이 행과 같은 값(지금 high)을 쓴다 |
| 회귀 시험 작성·변이 실증 | Opus · xhigh | `regression-test-author` | 시험이 결함을 놓치는 문제를 다루는 자리라 Opus 다. effort 는 2026-11-25 사용자 «이거 opus xhigh 로 낮추고» · «max가 토큰사용량이 상당히 많고 시간도 되게 오래걸리더라고 근데 드라마틱한 성능은 잘 모르겠거든?» 로 max 에서 xhigh 로 내렸다 |
| 한국어 산출물(보고서·PR 본문) | Sonnet · high | `korean-writer` | 두 상담의 답이 갈렸고(Sonnet high / Opus high) 사용자가 «Sonnet high 로 바꾼다» 를 골랐다 |
| 3라운드 HIGH 원인 분석 | Opus · high | `isolated-adversarial-verifier` + Agent 호출 `model: "opus"`, `effort: "high"` | 2026-11-27 사용자 결정 D1(스모크 테스트 뒤 «D1~D4는 네 추천대로 해»)로 옮겼다. 그 전: Opus 로 올리자는 제안(격리 에이전트 한쪽)에 사용자가 «지금처럼 Sonnet max 로 둔다» 를 골랐다. effort 는 3차 T1 답 a 로 정의를 따라 xhigh 였다(원인 분석만 max 로 남기는 안은 고르지 않았다) |

- Haiku 는 어느 역할에도 쓰지 않는다. 원본 프로젝트에서 잰 적이 없고, QA 사전 훑기 역할도 사용자가 Haiku 에서 Sonnet 으로 올렸다.
- 판정이 아닌 조작(기기 스크립트, 녹화, 큰 캡처 읽기)을 오케스트레이터가 직접 하면 그 이미지와 로그가 오케스트레이터 문맥에 쌓인다.
  위 Sonnet medium 손일 자리로 넘긴다.
- 갭 수정 뒤의 작은 후속 수정(문서·주석·시험 보강)은 앞 작업자를 이어 쓰지 않고, 필요한 파일과 지시만 준 새 작업자(Opus · xhigh)로 맡긴다.
  긴 문맥의 작업자를 재개하면 문맥을 통째로 다시 써서 비용이 커진다(2026-11-03 사용자 선택 «작은 후속 수정은 새 작업자로»).

## 진행판 초기화 / 마이그레이션

state.json 이 없거나 구 마크다운 표에서 옮겨야 하면 **`python3 "$DLP" audit`** 로 구 `<status>` 의 모순(순서 역행·다중 wip·counts null·셀/프로즈 불일치·파손행)을 자동 검출한다 → 리포트는 `develop-looping-process-migration-report.md`. **추정 금지** — 모호·모순은 `unknown`/needs_human 으로 표면화하고, 사람이 state.json 을 저작(활성화·counts 확정·리비전 manifest 결정)한다. 어떤 트랙도 산출물만 보고 `done` 으로 자동확정하지 않는다. 거대/파손 셀 raw 는 `dlp-notes/` 에 보존된다.
