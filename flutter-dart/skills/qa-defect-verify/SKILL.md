---
name: qa-defect-verify
description: "B5 — 고친 코드를 격리 서브에이전트들이 QA 시나리오·실빌드 시뮬로 직접 검증한다. 호출은 qa-defect-loop 라우터나 'B5' 지목뿐. 시나리오는 B4, 보고서는 B6. B5 — 고친 코드를 «내가 아닌» 격리 서브에이전트들에게 QA 시나리오·실빌드 시뮬과 함께 넘겨 직접 테스트시키고, 발견된 HIGH 를 다시 고쳐 재검증하는 루프. 자평 금지. 새 케이스는 B5 라운드마다 격리 검증자 2명 이상(Codex 는 정족수 밖)이 돌고, 마지막 라운드 HIGH 0·B5 2라운드 이상·고친 뒤 기기 라운드면 통과한다. 검증 정책 표지(2026-11-02) 케이스는 3라운드에도 HIGH 면 원인 분석(ack-analysis) 뒤 4라운드를 돌고, 4라운드에도 HIGH 면 사용자에게 보고하며, 통과한 뒤 마지막 라운드 MED·LOW 를 마무리 정리(add-triage)한다. 표지 없는 새 케이스는 최대 3라운드이고, 못 채우면 사람 판단 종료(verify-close)나 park 다. 옛 케이스는 마지막 라운드 검증자 2명과 HIGH 발견 없는 라운드 2연속으로 통과한다. **호출 경로는 둘뿐이다** — qa-defect-loop 라우터가 B5 로 보낼 때, 또는 사람이 'B5'·'qa-defect-verify' 라고 단계를 콕 집을 때. 시나리오 작성은 qa-defect-fix(B4)가 병렬로 이미 해 뒀고, 보고서는 qa-defect-report(B6)."
---

# /qa-defect-verify — 격리 에이전트가 시나리오를 실빌드에서 돌려 다수결 (B5)

> 정책: **자기 수정의 검증자에 자신을 넣지 않는다.** 내가 "잘 되네" 라고 본 것은 판정이 아니다.
> 정책: 불확실은 **결함** 기본값. 놓치는 쪽보다 과검출이 안전하다.
> 정책: 검증자는 코드를 고치지 않는다(`runtime-qa-verifier` 는 Edit/Write 차단). 수정은 내가 한다.
> 이 문서에서 `qa_case.py` = `python3 .claude/skills/qa-defect-loop/scripts/qa_case.py` (긴 경로를 매번 쓰지 않는다).

## 절차

### 1) 빌드를 검증 가능한 상태로 둔다 · **시뮬 하나로 직렬**이 기본이다

B4 의 수정이 들어간 빌드를 올려 둔다(`QA_MODE=true` 필수 — marionette 연결).
검증자들이 **같은 빌드**를 보게 해야 한다. 검증 중에 코드를 고치면 라운드가 무효다.

⚠️ **검증자 여럿이 같은 시뮬 하나를 동시에 조작하면 서로의 상태를 밟는다** — 탭이 남의 화면에
들어가고, 재진입이 남의 시나리오를 리셋하고, 캡처가 남의 프레임을 찍는다. 독립 검증이 아니라 경합이다.

**⛔ 그렇다고 기기를 여러 대 띄우지 마라(2026-09-05 결정).** 검증자마다 시뮬을 하나씩 주면
(`simctl clone` 등) 그 수만큼 CoreSimulator·앱 프로세스·Dart VM 이 동시에 뜬다 — 게이트가 겹쳐
돌 때와 **같은 종류의 마비**가 온다(실측: 게이트 셋에 load average 186, `flutter analyze` 한 번
30분 — `docs/renew-guide/ci-cd/32-local-load-guard.md`). 검증의 독립성은 **기기를 나눠서**가 아니라
**컨텍스트를 나눠서** 얻는다 — 격리 에이전트는 애초에 서로의 결과를 못 본다.

그래서 규칙은 하나다: **기기 하나 · 한 번에 한 명 · 사이에 상태를 지운다.**

```bash
# 라운드 사이마다 손일 에이전트(일반 에이전트 Sonnet medium)에게 맡긴다(검증자에게 시키지 않는다 — 검증자는 관측만 한다)
# 한 건 루프도 qa-batch 와 같다(2026-11-27 사용자 결정) — .claude/skills/qa-batch/references/delegation.md
xcrun simctl terminate <UDID> <bundle-id> 2>/dev/null || true
xcrun simctl uninstall  <UDID> <bundle-id> 2>/dev/null || true   # ← 앱 데이터까지 통째로
# 그리고 **그 라운드와 같은 빌드 산출물**을 다시 설치하고 전제조건(로그인·시드)을 세운다
```

- **왜 재설치인가**: 앞 검증자가 남긴 로그인·튜토리얼 진행·Hive 캐시가 다음 검증자의 «처음 본
  화면» 을 오염시킨다. 앱 안의 «초기화» 로는 secure storage·keychain 이 안 지워진다 — 재설치가
  확실하다. 지우는 건 **상태뿐이고 코드는 그대로**이므로 «같은 빌드를 봤다» 는 유지된다.
- **재설치 뒤 전제조건을 다시 세운다** — 그 케이스의 재현 레시피가 로그인·특정 진행도를 요구하면
  검증자를 스폰하기 전에 손일 에이전트에게 맡겨 만들어 둔다(QA 토큰 자동로그인·목 시드는 `qa-defect-repro` 의
  `references/repro-environment.md`).
- ⚠️ **다른 세션 기기는 건드리지 마라** — `qa-*` 나 다른 워크트리 이름이 붙은 기기는 남의 것이다.
  같은 UDID 를 공유해 서로 설치를 덮어써 **가짜 결함**을 관측한 이력이 있다.
- 검증이 끝나면 **내가 만든 기기만** 정리한다.

직렬이라 라운드가 길어지는 건 감수한다 — 이 단계의 목적은 속도가 아니라 «자평이 아닌 판정» 이고,
기계가 마비되면 그 판정 자체가 못 나온다.

키와 조작 순서가 정해진 행은 `sim_steps.py` 로 묶고, 결과 JSON 과 실패 캡처를 아래 증거 묶음에 넣는다. [스크립트 사용법](../develop-looping-process/references/workflow-scripts.md)

### 1-b) 조작 레인 — 조작은 저렴한 모델이 **한 번**, 판정은 검증자가 (2026-10-19)

검증자마다 같은 조작을 다시 하지 않는다. 조작은 라운드마다 한 번만 하고, 검증자는 그 증거를 판정한다.
왜 이렇게 바꿨는지와 시험 결과는 `docs/renew-guide/impl/scripted-sim-verify/skill-change-plan.md` 에 있다.

1. **조작 시나리오로 옮긴다.** `scenarios.md` 의 행을 `docs/renew-guide/impl/scripted-sim-verify/driving-guide.md`
   형식 YAML 로 옮긴다(`<케이스>/verify-drive/r<N>/<행 번호>.scenario.yaml`). 옮기는 일은 판정이 없는 손일이라
   조작 계획 담당 에이전트(`subagent_type: "sim-chunk-author"`, 정의 값 Sonnet medium)에게 맡긴다. 행마다 셋 가운데 하나로 분류한다.
   - **YAML** — `qa_*` 키로 누르고 키가 보이는지로 관측할 수 있는 행. 탭·대기·캡처·OS 권한 창 «허용».
   - **기기 직접** — 지시서에 아직 동작이 없는 행. 생체인증, 강제종료·백그라운드, 녹화, 글자 크기·외관 등
     기기 환경 변경, 프레임 단위 관측. 이 행은 §2 에서 검증자가 지금처럼 직접 몬다.
   - **테스트 대체** — `RUNTIME_FORBIDDEN` 행과 위젯·cubit 테스트로만 볼 수 있는 행.
   키가 앱에 없어서 YAML 로 못 옮기는 행은 추측한 키로 쓰지 말고 «키 없음» 으로 남긴다. 그 자체가 판정 재료다.
2. **한 번 돌린다.** 오케스트레이터가 YAML 마다 러너를 부른다. 같은 기기 하나에서 차례로 돈다.
   ```bash
   python3 scripts/qa/sim_drive.py --scenario <yaml> --udid <UDID> --vm-uri <ws://…/ws> \
     --out <케이스>/verify-drive/r<N>/<행 번호> --app-log <flutter run 출력 파일> \
     --reset-cmd "scripts/qa/sim_reset_home.sh <UDID>"
   ```
   러너는 Antigravity(`gemini-3.8-flash-high`)를 먼저 쓰고, 한도에 걸리거나 실패하면 앱을 되돌린 뒤
   Sonnet high(`claude -p`)로 넘긴다. 결과는 `<out>/result.json`(단계별 OK·FAIL·보인 키·넘긴 이유)과 캡처,
   러너가 `flutter run` 출력에서 잘라 낸 앱 로그 경고(`log_alerts`)다. 시나리오의 시작 상태가 홈이 아니면
   `--reset-cmd` 에 그 상태를 세우는 명령을 이어 붙인다(에러 주입은 `scripts/qa/sim_inject_error.py`).
3. **증거 묶음을 고정한다.** `verify-drive/r<N>/` 폴더 전체가 그 라운드의 조작 증거다. 검증자를 띄운 뒤에는
   이 폴더에 아무것도 더하지 않는다. 추가 조작(§2)의 결과는 요청한 검증자의 하위 폴더에 따로 둔다.

⚠️ 러너의 `result.json` 은 판정이 아니다. `ALL_STEPS_OK` 는 «적힌 단계를 다 밟았다» 일 뿐이고, 화면이 맞는지는
검증자가 캡처와 로그로 판단한다. 반대로 `STEP_FAILED` 도 결함이 아니라 «그 단계에서 멈췄다» 는 관측이다.

### 2) 격리 검증자 ≥2 을 **한 명씩 차례로** 스폰

`Agent` 툴 · `subagent_type: runtime-qa-verifier`. 교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 둔다(2026-11-27 사용자 결정): 한 명은 정의대로 Sonnet high, 다른 한 명은 `model: "opus"` 를 넘겨 Opus high 로 띄운다. 각자 독립 컨텍스트라 서로의 결과를 못 본다
— 그래서 **동시에 띄우지 않아도 독립성은 그대로다**.

검증자는 §1-b 의 증거 묶음을 판정한다. 기기를 모는 것은 «기기 직접» 행이 있을 때뿐이다. 그 행이 있으면
한 명이 끝날 때마다 → 위 §1 의 지우기·재설치를 손일 에이전트에게 맡기고 → 다음 한 명을 스폰한다. 한 메시지에 여럿을
넣지 마라(그 순간 여럿이 같은 기기를 동시에 밟는다). «기기 직접» 행이 없는 라운드도 직렬로 띄운다 —
검증자 여럿이 동시에 코드를 읽으면 Dart MCP 부하가 겹친 이력이 있다.

**추가 조작 요청.** 검증자가 증거 묶음으로 판단할 수 없는 것을 찾으면 답의 `extra_drive` 칸에 driving-guide
형식 YAML 을 적는다(검증자당 라운드에 한 번). 오케스트레이터는 그 YAML 을 `sim_drive.py` 로 돌려
`verify-drive/r<N>/extra-<검증자 id>/` 에 두고, **요청한 검증자에게만** `SendMessage` 로 결과 경로를 준다.
그 검증자가 최종 표를 낸다. 다른 검증자에게 보여주면 다수결이 깨진다.
Codex 는 검증자로 붙이지 않고 정족수로 세지도 않는다. 한 라운드의 MED·LOW 가 많을 때만 메인이 «숨은 HIGH» 를
묻는다(조건 = [정본](../../agents/isolated-adversarial-verifier.md) «심각도와 고치는 범위의 정본»).
⚠️ 앞 검증자의 결과를 다음 검증자에게 **절대 보여주지 마라** — 직렬이 되면 그게 쉬워지는데,
보여주는 순간 다수결이 아니라 한 사람 의견의 복사본이 된다.

```
너는 my-app 의 격리 QA 검증자다. 대상 = QA 케이스 <case-id>.
신고 현상: <원문 그대로>
방금 이 현상을 고치는 수정이 들어갔다. **너는 그 수정을 하지 않았다** — 봐주지 말고 결함을 찾아라.
확실하지 않으면 FAIL 이 기본값이다. 다른 검증자의 결과는 못 본다(보려 하지 마라).

READ:
- docs/renew-guide/qa-cases/<id>/scenarios.md   ← 네가 돌릴 시나리오 표
- docs/renew-guide/qa-cases/<id>/case.md        ← 기대 동작(§4)·원인(§3)·«기획서 대조» 표(B3 담당이 쓴 카드 꼴이면 `## 기대 동작` 절과 카드의 원인 행)
- 수정 diff: <파일 목록>
- AGENTS.md (Architecture invariants · Error contract · DS-first)
- .claude/agents/isolated-adversarial-verifier.md «심각도와 고치는 범위의 정본» 절 ← 심각도(HIGH·MED·LOW) 정의

할 일:
1. **핵심 판정** — 신고된 그 현상이 실제로 사라졌나. 조작 증거 묶음(<케이스>/verify-drive/r<N>/)의
   result.json·캡처·log_alerts 로 확인하라. "코드를 보니 고쳐졌다" 는 근거가 아니다. 러너의
   ALL_STEPS_OK 는 «단계를 다 밟았다» 일 뿐 판정이 아니다 — 캡처를 직접 열어 화면을 봐라.
2. **시나리오 표를 위에서부터 판정** — 각 행에 조작→관측→PASS/FAIL. 조작은 이미 됐다. YAML 행은 그 행의
   증거로, «키 없음» 행은 그 사실로 판정한다. «기기 직접» 행만 시뮬(UDID <udid>)에서 네가 직접 몬다.
   `RUNTIME_FORBIDDEN`·«테스트 대체» 행은 실행하지 말고 "테스트로 대체 필요"로 표시.
   증거로 판단할 수 없는 것이 있으면 출력의 extra_drive 에 driving-guide 형식 YAML 을 적어라(한 번).
   오케스트레이터가 돌려 결과 경로를 너에게만 보내 준다. 그걸 보고 최종 표를 내라.
3. **비회귀** — 이 수정이 건드린 공용 코드·위젯을 쓰는 다른 화면이 멀쩡한가. 수정이 화면 렌더 경로를
   건드렸으면 같은 조작 구간을 dolo.rebuildTally(action=start → 조작 → action=stop)로 재서 다시 그려진 수(rebuilt)를 적고
   B4 에 적힌 수정 전 값과 나란히 둔다(docs/renew-guide/impl/rebuild-measure.md).
4. **새 결함** — 레이어 경계 위반·에러 계약 깨짐·DS 재발명·raw 색·치수 단위 위반(AGENTS.md 두 갈래 — padding·간격은 절대값, 그 밖은 screenutil)·계측 누락.
5. **회귀 테스트가 진짜 잠갔나** — 그 테스트가 이 경로를 재현하는지 읽어라. 대상이 사라져도
   초록인 검사(fail-open)면 그건 잠근 게 아니다. 의심되면 FAIL. case.md 의 기대 동작 절(§4 나 카드의 `## 기대 동작`)에 항목 ID(`XX-01`)가 있으면 항목마다
   COVERED(태그 달린 테스트가 그 기대의 결과를 단언한다) · WEAK(태그는 있지만 결과를 단언하지 않는다) · MISSING 을
   파일:줄과 함께 적어라. `(기기)` 항목은 시나리오 표의 기기 판정으로 본다. WEAK·MISSING 은 FAIL 이다
   (.claude/skills/_shared/ac-trace.md).

관측 함정(이걸 모르면 오판한다):
- 토스트/스낵바는 1.5초라 스크린샷으로 못 잡는다 — 콘솔 로그나 녹화로.
- `simctl screenshot` 왕복 3~4초. 짧은 연출은 녹화 후 프레임 추출.
- 데이터 차이·환경 차이는 결함이 아니다. 단 **사용자 명시 요청 미반영은 결함(High)** 이다.

출력(표): | # | 시나리오/항목 | 조작 | 관측 | 근거(캡처·로그·파일:라인) | 심각도(HIGH·MED·LOW) | PASS/FAIL |
그리고 마지막 줄에 **핵심 판정 한 줄**: 신고 현상이 사라졌나 (YES/NO/불확실).
추가 조작이 필요하면 표 대신 `extra_drive:` 다음 줄부터 YAML 만 내라(결과를 받은 뒤 표를 낸다).
jsonl·로그 원문 붙여넣기 금지 — 표와 요약만.
```

### 3) 다수결 · 라운드 기록

- 항목별로 **≥2 중 다수** 채택. 동수·불확실은 **결함(FAIL)**. 검증자가 두 명이면 한 명만 FAIL 이어도
  동수라서 결함으로 친다. 검증 정책 표지 케이스는 한 명이라도 핵심 판정(`--core`)이 yes 가 아닌 라운드를 `--high 0` 으로
  적으면 원장이 거부한다. 그 라운드는 HIGH 로 적는다.
- **한 명만 짚은 항목도 버리지 마라** — 경험상 진짜 결함인 경우가 많다. 재확인 대상.
- 각 검증자의 표를 원장에 한 표씩 건다. **신원(`--verifier-id`)과 핵심 판정(`--core`)이 필수**다 —
  없으면 한 사람이 여러 표를 내는 것과 구분이 안 된다:
```bash
python3 .claude/skills/qa-defect-loop/scripts/qa_case.py add-evidence <id> --kind verifier --round 1 --verifier-id A --core yes \
  --note "핵심 현상 소멸 확인, 시나리오 18/18, 새 발견 0"
```
  같은 라운드에 같은 id 가 두 번 나오면 원장이 거부한다. 표지(`evidence_rev`) 케이스의 표에는 거는 순간의 수정 내용
  지문이 남는다. 수정을 커밋한 뒤, 그 케이스 브랜치에 선 트리의 스크립트로 건다(다른 브랜치의 트리면 거부한다).
- 같은 항목 ID 의 검증표 JSON 이 있으면 `python3 .claude/skills/develop-looping-process/scripts/ledger_apply.py tally <A.json> <B.json> --qa <id> --round 1 --mode device --out <계획.json>` 으로 `set-verify` 초안을 만든다. 각 검증자의 `add-evidence` 를 계획 앞에 넣고, 핵심 판정이 no·unsure 면 HIGH 와 `--found-by` 에 반영됐는지 본다. 정책에 따라 기존 지적의 `--seen` 과 필요한 `add-cycle` 을 반영한 뒤 `ledger_apply.py run <계획.json>` 으로 기록한다. [스크립트 사용법](../develop-looping-process/references/workflow-scripts.md)
- 라운드 결과:
```bash
python3 .claude/skills/qa-defect-loop/scripts/qa_case.py set-verify <id> --round 1 --mode device --high 0 --medium 1 --low 2 \
  --defer "medium: 재시도 스낵바가 두 번 뜬다" --defer "low: 테스트에 경계값 케이스 없음" --defer "low: 로그 태그 불일치"
python3 .claude/skills/qa-defect-loop/scripts/qa_case.py add-cycle <id> --round 1 --found 3 --fixed 0 --open 3
```
**라운드마다 원장이 이력 한 줄을 남긴다**(`verify.history`, 2026-10-02). `new` 로 만든 새 케이스는
`--mode` 가 필수다. 실빌드 기기에서 검증했으면 `device`, 기기 없이 코드와 캡처를 정독했으면 `code_capture`
다. 표지가 없는 옛 케이스는 `--mode` 를 빼도 되고, 그러면 이력 없이 예전과 같은 전이를 낸다. 검증자 수는
그 라운드에 건 verifier 증거의 서로 다른 id 수로 원장이 센다. 옛 케이스는 증거 없이 끝난 라운드만
`--verifiers <n>` 으로 적을 수 있다. 새 케이스는 걸린 증거로만 세고(codex 표 제외), B5 라운드는 격리
검증자 증거 2명이 먼저 걸려 있어야 적힌다.
HIGH 가 있으면 누가 찾았는지를 `--found-by verifier=<n>[,codex=<n>,gate=<n>,human=<n>]` 로 빠짐없이
적는다. 합이 `--high` 와 다르면 거부한다.

**새 케이스의 라운드 구성**(2026-09-23 사용자 결정 «연속2회말고 2~3회까지만 하고 이슈 하이만 안 나오게
되면 완료»). `route` 가 B5 안내에 다음 라운드 방식을 적어 준다.
- 라운드 1 은 실빌드 기기 검증자 2명(`--mode device`)이다. 다른 방식이면 원장이 거부한다.
- 라운드 1 이 HIGH 0 이면 라운드 2 는 **기기 없이 코드와 캡처를 정독하는 2명**으로 채운다
  (`--mode code_capture`). `isolated-adversarial-verifier`(읽기 전용) 2명을 한 메시지에 병렬로 띄운다. 교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 둔다: 한 명은 정의대로 Sonnet xhigh, 다른 한 명은 `model: "opus"` 를 넘겨 Opus xhigh 다(2026-11-27 사용자 결정).
  기기를 쓰지 않으니 직렬·재설치가 필요 없다. 각자에게 수정 diff·`case.md`·`scenarios.md`·수정 전후
  캡처를 주고, 신고 현상이 사라졌나(`--core`)와 새 결함을 코드와 캡처만으로 판정하게 한다. 표를 거는
  법(`add-evidence --kind verifier --round 2 …`)은 라운드 1 과 같다.
- HIGH 가 나오면 B4 로 돌아가 고치고, **고친 뒤 라운드는 기기**(`--mode device`)로 돌린다. 고친 뒤
  정독만 돌면 통과 조건이 안 채워진다. 검증 정책 표지 케이스는 고친 뒤 라운드를 정독으로 적으면 원장이 거부한다.
- 그 라운드의 MEDIUM·LOW 합이 10건 이상이면 `set-verify` 가 «Codex 에 숨은 HIGH 를 물어볼 라운드» 라고
  안내한다. Codex 가 짚은 숨은 HIGH 를 [정본](../../agents/isolated-adversarial-verifier.md) «정족수와 Codex» 대로
  파일:라인이나 관측으로 다시 확인해 HIGH 로 올렸으면 **다음 라운드를 적기 전에** 그 라운드를 고쳐 적는다. 그 라운드는
  클린이 아니게 되어 B4 로 돌아간다. 이력 없이(`--mode` 없이) 적은 옛 형태 라운드는 고쳐 쓸 수 없어서,
  안내도 `set-phase <id> B4 wip` 로 되돌리라고 한다. 올린 HIGH 가 `--defer` 로 미뤄 둔 MEDIUM·LOW 가운데
  하나였으면 그만큼 줄인 수를 적고, 그 미룬 기록을 `--promote <DEF id>` 로 옮긴다(id 는 `show <id>`).
  안 옮기면 원장이 거부한다. 옮긴 기록은 지워지지 않고 «HIGH 로 올림» 표시가 붙어 남은 지적에서 빠진다:
```bash
python3 .claude/skills/qa-defect-loop/scripts/qa_case.py set-verify <id> --round 2 --amend --high 1 \
  --found-by codex=1 --medium 4 --promote DEF3   # --high 는 고친 뒤 그 라운드의 HIGH 수, --found-by 는 원래 주체 + codex
```

**연속을 깨는 것은 HIGH 뿐이다**(2026-09-17 변경). 예전엔 `--clean` 이 boolean 이라 LOW 하나에도
연속이 0 으로 리셋돼 라운드가 평균 3.2, 최다 7까지 갔다. 지금은 `--high 0` 이면 MEDIUM·LOW 가
있어도 연속이 이어진다 — 대신 **그것들을 원장에 적어야 한다**(`--defer`, 개수만큼). 안 적으면
B6 에서 `I-11` 이 막는다. 라운드가 지난 뒤 생각나면 `add-finding <id> --severity low --note "…"`.

**표지(`findings_rev`) 케이스는 `set-verify` 가 호출 시점에 개수와 기록을 맞춘다**(2026-10-17). 그 라운드의
`--medium`·`--low` 는 «앞 라운드에서 넘어온 열린 지적 + 이번 `--defer`» 와 같아야 하고, 다르면 적기 전에 거부한다
(B6 까지 가서야 막히지 않는다). 앞 라운드 지적을 이번에도 봤으면 `--defer` 로 다시 적지 말고 `--seen DEF<n>` 을 준다
(기록은 그대로 두고 마지막 본 라운드만 갱신한다). 이번에 안 보인 지적은 개수에서 빼지 말고, **다음 라운드를 적기 전에**
근거와 함께 닫는다. 해소는 다음 라운드부터 반영되고 덮어쓰지 않는다:
```bash
qa_case.py resolve-finding <id> DEF<n> --kind fixed --ref <회귀 테스트 경로|커밋 sha> --why "<왜 고쳐졌나>"
qa_case.py resolve-finding <id> DEF<n> --kind withdrawn --ref "<라운드·표>" --why "<20자 이상 사유>" --by <검증자 id|human:<누구>>
qa_case.py resolve-finding <id> DEF<n> --kind escalated --ref <원장에 만든 새 케이스 id> --why "<왜 따로 올렸나>"
```
표지 케이스의 `add-finding` 은 기록과 함께 그 라운드의 개수도 올린다. 4.5 무대에서 본 표에는
`add-evidence … --stage <무대 경로>` 를 붙이면 무대가 어느 브랜치 끝으로 구워졌는지가 증거에 남는다(옛 케이스는 기록만
한다). 표지 케이스는 그 브랜치 끝으로 수정 내용 지문을 적고, 무대에 그 케이스 브랜치가 없으면 거부한다.

**라운드 중에 고치는 것은 HIGH 뿐이다**(2026-10-01 사용자 결정, [정본](../../agents/isolated-adversarial-verifier.md) «심각도와 고치는 범위의 정본»). MEDIUM·LOW 는 라운드 중에
고치지 않고 `--defer` 로만 남긴다. 표지가 없는 케이스는 B5 뒤에도 고치지 않고, 코드를 고쳐야 하는 것은 새 케이스로 올린다.
검증 정책 표지 케이스는 B5 를 통과한 뒤 §5 마무리 정리에서 마지막 라운드의 MEDIUM·LOW 가운데 판정 함수가 고치라고 한
항목만 고친다.

옛 `--clean true|false` 도 받는다(= `--high 0|1`). 둘을 같이 주면 거부한다.

`--high` 가 1 이상이면 원장이 **B4 를 wip 으로 되돌리고 게이트를 미확인으로 만든다** —
즉 다음 액션은 «재검증»이 아니라 **«다시 고치기»(B4)** 다. 고치고 → 테스트·게이트·수정후 캡처를
다시 하고 → 그 다음에 B5 로 온다. 이게 «오류 발견 시 수정하고 다시 격리검증» 루프의 실제 배선이다.

### 4) 통과 조건

- 마지막 라운드에 **서로 다른** 격리 검증자 **≥2**(`qa_case.py` 의 `REQUIRED_VERIFIERS`, 검증 정책 표지 케이스는
  `RULE_VERIFIERS`). 새 케이스는 **B5 라운드마다** 2명이어야 하고, verifier-id 가 codex 로 시작하는 표는 정족수와 만장일치에 세지 않는다(기록은 남는다).
  이 수는 2026-10-18 사용자 결정 «라운드마다 검증자수도 두명으로 줄여» 로 3명에서 2명이 됐다. 원장에 3명으로
  이미 적힌 라운드도 그대로 통과한다. 케이스 하나를 더 엄하게 보려면 `verify-policy --minimum 3` 으로 올린다.
- 옛 케이스는 **HIGH 발견 없는 라운드 2연속**(`clean_streak ≥ REQUIRED_CLEAN_STREAK`, 지금 2) — 단발 통과 금지.
  새 케이스는 아래 종료 조건이 이것을 대신한다. MEDIUM·LOW 는 연속을 깨지 않지만 `--defer` 로 남겨야 하고,
  B6 보고서가 그걸 그대로 싣는다(`R13`).
- 핵심 판정(`--core`)이 **만장일치 yes**. 한 명이라도 no/unsure 면 통과 아님.
- 게이트 초록 이후 **코드가 안 바뀌었을 것** — 바뀌었으면 원장이 B5 통과를 거부하고 B4 로 되돌린다.
  표지(`evidence_rev`) 케이스는 마지막 라운드와 그 표가 **지금 수정 회차**(`fix_epoch`)를 검증한 것이어야 한다.
  B4 를 되돌려 고쳤으면 라운드를 다시 돈다(그 라운드에 사람 판단 종료·예외가 적혀 있으면 그 판단이 대신한다).
  통과 순간 수정 내용 지문(`b5_seal`)이 남고, 그 뒤 dev 머지로 지문을 다시 찍을 때 수정 내용이 다르면 원장이 거부한다.
  B5 통과 때는 마지막 라운드 표 전부와 지금 회차 수정 후 캡처 하나 이상이 지금 수정 내용 지문과 같아야 한다. 같은 묶음의
  다른 케이스를 다시 고쳐 코드가 바뀌었으면 수정 후 캡처를 다시 찍고 새 라운드를 돈다(원장이 칠 명령을 낸다). 사람 판단
  종료·예외가 그 라운드에 적혀 있으면 표 대조만 그 판단이 대신한다.
- **새 케이스는** «HIGH 0 2연속» 대신 이 조건으로 통과한다(원장 I-3): 마지막 라운드가 HIGH 0 이고,
  B5 라운드가 2개 이상이고, 마지막 HIGH 라운드 뒤에 기기 라운드가 있다(HIGH 가 없었으면 기기 라운드
  하나). 기기 클린 → 정독 클린은 2라운드 통과, 기기 HIGH → 고침 → 기기 클린도 2라운드 통과다.
  기기 HIGH → 고침 → 정독 클린은 아직이라 라운드 3 을 기기로 돈다. 옛 케이스는 «HIGH 0 2연속» 그대로다.
  쉬운 말로 하면 2라운드에서 HIGH 가 안 나오면 거기서 끝낸다. 2라운드에도 HIGH 가 나오면 고친 뒤 3라운드까지
  돈다. 다만 1라운드의 HIGH 를 고쳤다면 2라운드를 기기로 돌아야 거기서 끝난다. 2026-10-18 사용자 문장
  «3회하지말고 2회차까지햇을때 하이가 없다면 그만하고 2회차에도 하이있으면 3회꺼지하도록 해» 가 이 규칙과 같아서
  원장 규칙은 바꾸지 않았다.

라운드 번호는 **직전 +1** 만 받는다(같은 라운드를 두 번 적어 streak 를 2로 만드는 길을 막았다).

```bash
python3 .claude/skills/qa-defect-loop/scripts/qa_case.py set-phase <id> B5 pass --note "R1 기기 HIGH 0 · R2 정독 HIGH 0, 라운드마다 격리 검증자 2"
```
**검증 정책 표지가 없는 새 케이스가 3라운드째에도 통과 조건을 못 채우면 라우터가 STOP** 하고, 4라운드째 `set-verify` 를
원장이 거부한다(`MAX_VERIFY_ROUNDS`, 지금 3). 자동으로 다시 돌리지 말고 사람에게 묻는다(스펙·하네스
문제일 수 있다). 2026-09-23 사용자 결정 «2~3회까지만» 과 같은 상한이고, 통과 조건을 채우려고 4라운드
이상 돌리지 않는다. 옛 케이스는 예전처럼 라운드가 3을 넘어야 멈춘다.
사람이 여기서 닫기로 하면 정식 전이로 닫는다. 답 원문과 라운드별 사실을 주면 원장이 라운드마다
방식·인원·HIGH·핵심 판정을 붙여 남긴다. 답 원문은 «가»·«예» 처럼 한 글자여도 된다. 통과 조건만 사람
판단이 대신하고, 라운드마다 격리 검증자 2명과 마지막 라운드 핵심 판정 만장일치는 그대로 요구한다.
그래서 상한에서 이 검증자 조건을 못 채웠으면(예: 마지막 라운드에 한 명이 unsure) 라우터는 STOP 하면서
`verify-close` 를 권하지 않고, `verify-close` 도 거부한다. 그 라운드의 판정은 표를 더 걸어도 안 바뀌므로
`park` 하거나 `verify-override` 를 적고 다음 라운드를 돈다. 검증자 조건을 채운 경우의 닫기:
```bash
python3 .claude/skills/qa-defect-loop/scripts/qa_case.py verify-close <id> --who "<사용자 답 원문>" \
  --why "R1 HIGH 1(고침) · R2 HIGH 1(고침) · R3 HIGH 0, LOW 2 는 다음 QA 로"
python3 .claude/skills/qa-defect-loop/scripts/qa_case.py set-phase <id> B5 pass --note "3라운드 상한 · 사람 판단 종료"
```
미루기로 하면 `park` 다. 닫은 뒤에도 4라운드째는 받지 않는다. 더 돌리기로 했을 때만
`verify-override --who … --why …` 를 먼저 적는다.
그때 물을 것(이 잔여를 받아들일까·범위를 줄일까·기대값이 틀린 건가)은 검증자들이 남긴 캡처 위에
핀을 꽂아 [결정 페이지](../_shared/decision-page.md) 로 올린다 — 라운드별 발견을 글로만 늘어놓으면
사람이 어느 화면 이야기인지 되짚어야 한다. `--defer` 로 남긴 MEDIUM·LOW 도 같은 페이지에 실어
«이번엔 넘어갈까» 를 고르게 한다.

### 4-a) 검증 정책 표지 케이스의 3·4라운드 (2026-11-02)

`new` 로 만든 케이스에는 검증 정책 표지(`verify_rule`)가 붙는다. 이 케이스의 라운드·종료 규칙은
[정본](../../agents/isolated-adversarial-verifier.md) «라운드·종료·마무리 정리» 절이고, 원장이 그 절을 강제한다.
여기에는 그 규칙을 원장 명령으로 옮기는 법만 적는다. 2라운드까지의 통과 조건은 §4 와 같다.

3라운드에도 HIGH 가 나오면 `route` 가 STOP 을 낸다. 고치기 전에 격리 에이전트 한 명(`isolated-adversarial-verifier`, Agent 호출 `model: "opus"`, `effort: "high"` — 2026-11-27 스모크 테스트 결정)을
띄워 같은 오류가 왜 계속 나는지를 파일:라인 근거로 분석하게 한다. 고친 쪽은 이 분석을 맡지 않는다. 원인이 정책
충돌이면(사용자 결정·시안·승인 스펙·계약끼리 부딪히면) `add-block` 으로 사용자에게 먼저 묻고, 그 ⛔ id 를 분석 기록에
붙인다. 정책 충돌이 아니면 분석만 적고 B4 로 돌아가 고친 뒤 4라운드를 기기로 돈다.

```bash
qa_case.py add-block <id> --q "<부딪히는 두 결정과 사용자에게 물을 것>"     # 정책 충돌일 때만
qa_case.py ack-analysis <id> --by <분석한 격리 에이전트> \
  --cause "<파일:라인> 에서 <무엇> 때문에 같은 오류가 다시 난다" --policy-conflict no
qa_case.py ack-analysis <id> --by <분석한 격리 에이전트> --cause "…" --policy-conflict yes --block BLK<n>
```

분석 기록이 없으면 4라운드 `set-verify`, 3라운드에서의 `verify-close`, `set-phase <id> B5 pass` 를 원장이 모두 거부한다.
`verify-override` 도 분석을 대신하지 않는다. 표지 케이스의 `verify-override` 는 다음 한 라운드를 받는다는 뜻뿐이라
«2라운드 이상 · 마지막 라운드 HIGH 0 · 고친 뒤 기기 라운드» 도 그대로 요구한다. 통과 조건을 대신하는 사람 기록은
`verify-close` 하나다. 정책 충돌로 적을 때 가리키는 ⛔ 는 그 결함 라운드를 적은 뒤에 새로 연 것이어야 한다. B1 처럼 앞에서
이미 풀린 ⛔ 는 받지 않는다. 그 ⛔ 의 답(`resolve-block`)이 들어온 뒤에야 4라운드를 적을 수 있다. 사용자가 그 답에서 닫자고
하면 `verify-close` 로 닫는다. 분석 기록은 덮어쓰지 않는다.

4라운드에도 HIGH 가 나오면 `route` 가 사용자 보고 STOP 을 낸다. 더 돌지 않고 사용자에게 보고한다. 보고에는 무엇이 왜
생겼고, 왜 문제였고, 무엇을 시도했는지를 이해하기 쉽게 쓴다. 라운드별 사실은 `show <id>` 의 `verify.history` 에 있고,
원인 분석은 `b5_analyses` 에 있다. 검증자가 남긴 캡처 위에 핀을 꽂아 [결정 페이지](../_shared/decision-page.md) 로 올린다.
사용자의 답에 따라 지금 있는 명령으로 잇는다.

- 닫자고 하면 `verify-close <id> --who "<답 원문>" --why "<라운드별 사실>"` 를 적고, B4 를 다시 통과시킨 뒤
  `set-phase <id> B5 pass` 다. 검증자 조건(라운드마다 2명, 마지막 라운드 만장일치)을 못 채웠으면 §4 와 같이 거부된다.
- 미루자고 하면 `park <id> --why "<사유>"` 다.
- 한 번 더 돌자고 하면 `verify-override <id> --who … --why …` 를 적고 다음 라운드 하나를 돈다. 그 라운드에도 통과하지
  못하면 다시 사용자 보고 STOP 이다.

### 5) 마무리 정리 (검증 정책 표지 케이스, B5 통과 뒤 한 번)

규칙은 [정본](../../agents/isolated-adversarial-verifier.md) «라운드·종료·마무리 정리» 5~7 이다. B5 를 통과한 뒤 `route` 가
«마무리 정리가 남았다» 를 내며 이 절로 보낸다. 대상은 마지막 라운드에 서 있는 MEDIUM·LOW 뿐이다. 앞 라운드에서 이미
닫힌 지적은 대상이 아니다. 지적(`--defer`·`--seen` 으로 적힌 DEF id) 하나에 항목 하나를 적고, 항목 수가 마지막 라운드의
MEDIUM·LOW 개수와 같아야 B6 를 통과한다.

항목에는 상세 내용, 고치는 방법, 기능 코드에 주는 영향, 수정 난이도, 걸리는 시간을 적는다. 영향·난이도·시간은 H·M·L 로
매긴다. 어떤 항목을 고칠지는 정본 절 6 이 정하고, 원장에서는 판정 함수 `triage_must_fix` 와 상수 `TRIAGE_FIX_RULE` 한 줄이
그 계산을 한다. 항목의 상태는 이 판정과 정확히 같아야 한다. 고쳐야 하는 항목은 `fixed` 만, 고칠 대상이 아닌 항목은 `reported` 만 받는다.

```bash
# 고쳐야 하는 항목: 고치고 커밋한 뒤 그 커밋이나 그 커밋이 바꾼 파일(회귀 테스트 등)을 근거로 단다
qa_case.py add-triage <id> DEF<n> --detail "<무엇이 어디서 어떻게 남았나>" --how "<고치는 방법>" \
  --impact L --difficulty L --time M --status fixed --ref <커밋 sha 또는 test/…_test.dart>
# 남기는 항목
qa_case.py add-triage <id> DEF<n> --detail "…" --how "…" --impact L --difficulty L --time H --status reported
```

- 고쳐야 하는 항목을 `reported` 로 적거나, 고칠 대상이 아닌 항목을 `fixed` 로 적으면 원장이 거부한다. 고칠 대상이 아닌
  항목을 이미 고쳤으면 그 변경을 되돌리고 `reported` 로 남긴다. 등급과 판정을 손으로 바꿔도 validate 가 거부한다. 항목은
  덮어쓰지 않는다.
- `fixed` 의 근거(`--ref`)는 지금 유효한 봉인(B5 봉인이나 앞 마무리 정리 봉인)의 HEAD 뒤에 들어온 커밋이거나, 그 구간에서
  바뀐 파일이어야 한다. 레포에 있기만 한 파일이나 봉인 전 커밋은 거부한다. 원장 폴더(`docs/renew-guide/qa-cases/`)만 바꾼
  커밋도 거부한다. 코드 지적을 문서 편집으로 닫는 길을 막기 위해서다.
- 지적 자체가 그 케이스의 카드 문서(문서 오기·표기·기획서 대조 줄)에 관한 것이고 그 문서로 고쳤으면 `--doc-card` 를 준다.
  그러면 봉인 뒤 그 케이스 카드 폴더(`docs/renew-guide/qa-cases/<id>/`)를 바꾼 커밋이나 그 폴더에서 바뀐 파일을 근거로 받고
  (`ref_kind=card`), 코드가 바뀌지 않으므로 게이트 재봉인 대상에서 뺀다. 코드 커밋·다른 케이스의 카드·`reported` 항목에는
  쓸 수 없다(회차 261125-sky 사용자 결정 D10).
- `fixed` 로 적으면 그 지적(DEF)도 fixed 로 닫힌다. 보고서는 그 근거를 R13 으로 확인한다.
- 고친 항목이 하나라도 있으면 그 뒤 게이트를 다시 초록으로 만든다. 고친 코드를 커밋·푸시하고 게이트를 낸 뒤
  `set-gate <id> GREEN --log <게이트 로그>` 를 부른다. 원장은 이 초록을 마무리 정리 봉인(`triage_seals`)으로 받는다.
  수정 내용 지문이 B5 봉인과 달라도 받지만, 덮을 새 fixed 항목 없이 지문이 바뀌었으면 지금처럼 «B4 부터 다시» 로
  거부한다. 수정 회차(`fix_epoch`)와 B5 봉인(`b5_seal`)은 그대로 두고, B5 라운드를 다시 돌지 않는다. 봉인에는 그 구간에서
  바뀐 파일(`files`)과 새로 덮은 항목의 근거가 다시 구간 안에 있는지가 남고, 근거로 설명되지 않는 파일은
  `unexplained_files` 로 남아 경고가 뜬다. 그 목록은 보고서에 싣는다.
- 한계가 하나 남는다. 원장은 근거 커밋 안에 무관한 변경이 섞였는지까지는 가르지 못하므로, 봉인의 `files` 를 보고서와
  리뷰에서 사람이 확인한다.
- 게이트 재초록이 고친 항목을 덮기 전에는 `set-phase <id> B6 pass` 를 원장이 거부한다.
- 고칠지 말지를 사용자에게 묻지 않는다. 판정 함수가 정한다. 남긴 항목은 B6 보고서가 상세와 고치는 방법까지 싣는다(R14).

## 기획서 대조 확인 (사용자 결정 2026-11-19)

검증자에게 주는 claim 에 «수정이 만든 화면·문구·동작 가운데 Figma 와 다르거나 Figma 에 없는 것은 모두 `case.md` 의 «기획서 대조» 표에
있다» 를 넣는다. 표에 없는 차이를 찾으면, 사용자 결정 원문이 있을 때는 그 원문을 인용해 표에 더하고 채팅에 한 줄로 알린다.
원문이 없으면 결함으로 보고한다(정본과 같다). 정본 = `.claude/skills/_shared/spec-diff-marks.md`.

## 강제 / 금지

- **종료 조건 미달(옛 케이스는 `clean_streak<2`, 새 케이스는 위 §4 조건) 또는 검증자 <2(새 케이스는 B5 라운드마다, codex 표 제외)이면 원장이 통과를 거부한다**(I-3).
- **검증 중 코드 수정 금지.** 고쳤으면 그 라운드는 버리고 새 라운드로 센다.
- **검증자에게 "이 부분만 봐 줘" 라고 축을 나눠 주지 마라** — 항목별 검증자가 1명이 되어 다수결이 깨진다.
- **파괴적 시나리오는 실행 금지.**
- 검증자 결과를 내가 요약해 서로에게 보여주지 않는다(독립성이 깨진다).
- **사용자 앞 보고는 검증과 제안을 가른다.** 집계 표(관측·근거·심각도)와 «제안(안 해도 됨)» 을 따로 쓴다. 검증자가 낸 제안은 사용자가 하라고 답하기 전에는 원장·수정 요청에 넣지 않는다. MED·LOW 는 defer 로 적고 사용자에게 «고칠까요» 로 올리지 않는다. 검증 정책 표지 케이스의 마무리 정리도 고칠지는 판정 함수가 정한다(AGENTS.md «검증 결과와 제안을 섞어 보고하지 않는다»).
