# 원장 쓰기의 형태와 preflight

qa-batch 라우터(`SKILL.md`)에서 옮긴 절이다. 회차를 시작하는 0 preflight 에 들어가기 전에 읽는다. 3·4·B5·6 에서 경로를 넘기는 원장 명령의 형태가 헷갈릴 때도 첫 절을 본다.
문장은 나누기 전 SKILL.md 의 것을 그대로 옮겼다. 다른 문서로 간 절을 가리키는 자리에만 파일 경로를 붙였다.
이 문서의 «경위 G36» 같은 표지는 `references/incidents.md` 의 항목 이름이다. 규칙을 바꾸거나 지우기 전에 그 항목을 먼저 읽는다.
이 문서에서 `qa_case.py` 는 `python3 .claude/skills/qa-defect-loop/scripts/qa_case.py` 이고, `qab/` 는 `.claude/skills/qa-batch/scripts/` 다.

### `set-gate GREEN` 은 **수정이 든 워크트리에서** 부른다

`source_digest()` 는 «이 스크립트가 있는 트리» 를 찍는다 — `ROOT` 가 `__file__` 기준이다
(`ROOT` 정의 · `source_digest()`). 그래서 오케스트레이터 트리의 `qa_case.py` 로
`set-gate GREEN` 을 부르면 **봉인이 dev 트리를 잠근다.** 수정은 다른 트리에 있으니 그 뒤로
아무리 코드가 바뀌어도 봉인이 못 잡는다(fail-open).

원장은 하나여야 하고 지문은 워크트리 것이어야 한다 — 둘 다 만족하는 형태는 하나다:

```bash
source .claude/skills/qa-batch/scripts/env.sh   # 블록마다 — 셸 상태는 호출 사이에 안 남는다
# 스크립트는 **워크트리 것**, 원장은 **--file 로 오케스트레이터 것**.
# ⚠️ --file 은 전역 옵션이라 서브커맨드 **앞**에 온다(뒤에 쓰면 unrecognized arguments 로 죽는다).
python3 "$WT/.claude/skills/qa-defect-loop/scripts/qa_case.py" \
  --file "$ORCH/docs/project-guide/qa-cases/cases.json" \
  set-gate <case> GREEN --log <워크트리 안 상대경로>/gate.log
```

`--log` 도 그 워크트리 ROOT 기준 상대경로여야 한다(`cmd_set_gate` 가 거기서 존재를 본다).

**이건 `set-gate` 만의 규칙이 아니다 — 경로를 받는 원장 명령은 전부 그렇다.** `ROOT` 는 스크립트
위치 하나로 정해지므로, 오케스트레이터 트리에서 부르면 워크트리 안의 파일이 「실재하지 않는다」로
죽는다. 아래가 전부 같은 축이다:

| 명령 | 무엇을 그 트리에서 찾나 |
|---|---|
| `add-evidence --path` (`cause` 빼고 전부) | 증거 파일 실재 + sha256 |
| `add-evidence --kind annotated --src` | 표시 **원본** 도 같이 |
| `set-scenarios --path` | 시나리오 문서 |
| `set-gate --log` | 게이트 로그 + 그 안의 통과 표시 |
| `set-phase B5\|B6 pass` | `source_digest` 재계산(통과 직전) |
| B6 영수증 | 보고서 경로 |

그래서 **3·4·B5·6 의 원장 쓰기는 전부 그 묶음 워크트리의 스크립트로** 부른다. 위 `qcw` 형태가
그것이고, 워크트리는 **6 이 끝날 때까지** 살려 둔다.

⚠️ 같은 축을 자리마다 손으로 판정하지 마라 — 하나는 반드시 갈린다. 라우터가 묶음마다 `qcw` 를
한 번 정해 두고 그 변수만 쓴다.

### 0) preflight

회차 폴더는 오케스트레이터 트리의 `docs/designs/handoff/qa-round-<날짜>/` 다. `docs/designs/` 가 gitignore 라 커밋되지 않는다.
회차 매니페스트와 배치 계획, pack·spec, 회수 기록(`orca-collect/`), 시나리오 저자 입력이 여기에 쌓인다. 명령에는 늘
절대경로로 준다. `run_manifest.py` 는 상대경로 `--round-dir` 를 거부한다. `orca_batch.py collect` 는 상대경로 `--out` 과
묶음 워크트리 안 자리를 거부한다. `context_pack.py pack` 은 `--out` 이 회차 폴더 밖이면 거부한다. 회차 폴더를 묶음
워크트리 안에 두지 않는다. 워크트리를 정리할 때 회차 기록이 같이 사라진다.

표지 케이스는 지금 판 `qa_case.py new` 로 만든 케이스다. `intake.py` 의 접수도 이 명령을 부른다. `new` 가 `evidence_rev`·
`findings_rev` 표지를 붙인다. 원장은 `is_evidence_case`·`is_findings_case` 로 그 표지를 보고 증거 신선도·게이트 결합·B5
지적 누적 요건을 이 케이스에만 건다. 표지가 없는 옛 케이스는 예전 동작 그대로다. B5 종료 조건이 말하는 «새 케이스» 는
`metrics_rev` 표지로 가리고 범위가 이보다 넓다.

```bash
source .claude/skills/qa-batch/scripts/env.sh   # 블록마다 — 셸 상태는 호출 사이에 안 남는다
# ⚠️ 이 하네스의 셸은 **zsh** 다. `QC="python3 …"` 뒤 `$QC …` 로 쓰지 마라 — zsh 는 unquoted
#    변수를 단어 분리하지 않아 `zsh: no such file or directory: python3 …` 로 죽는다(경위 S-zsh).
#    종료코드는 127 이고 `&&` 는 단락되니
#    **뒤에 붙인 확인 문장이 아예 안 찍힌다** — 「아무 말도 없다」를 성공으로 읽지 마라.
#    셸 함수는 bash·zsh 양쪽에서 같게 돈다.
export QA_BATCH_UDID=<이 회차가 쓸 UDID>         # 사람이 정한다. 비었으면 10번 검사에서 멈춘다
qabsh preflight.sh                              # 11개 검사를 원래 순서로 · 첫 실패에서 멈추고 1 · 성공은 한 줄씩
```

`preflight.sh` 는 원장 자기검증·원장 검증, 묶기·워크트리·접수·장부·Orca·게이트·증거 회수 자기검증, 환경 검사, 대상
적격을 이 순서로 돌린다. 10번 환경 검사(`qa_batch_env_check`)는 **위험한 환경변수와 이 회차가 소유한 기기를 같이 본다.**
위험 변수 여덟(`QA_BATCH_REGISTRY_DIR` · `QA_BATCH_ORCA` · `QA_BATCH_ORCA_STATE_DIR` · `QA_BATCH_WORKER_RESULT` ·
`QA_BATCH_ROLES` · `QA_CASE_LOCK_DIR` · `QA_CASE_TEST_CRASH` · `QA_CASE_SEAL_BASE`) 가운데 하나라도 켜져 있으면 멈춘다.
`QA_BATCH_UDID` 가 비었거나 그런 기기가 없거나 켜져 있지 않아도 멈춘다. 새로 더한 자기검증 여덟(run_manifest·run_metrics·
worker_result·context_pack·scenario_input·verify_roles·verify_skill_rules·preflight)은 게이트(`local_ci.sh`)가 돌린다.
preflight 자신을 뺀 일곱은 `preflight.sh` 의 면제 목록에 «게이트가 돌린다» 사유로 올라 있다.

preflight 전에 `qab run_manifest.py init --round-dir <회차 폴더 절대경로> --orch-tree "$ORCH" --ledger "$LEDGER" --base-ref origin/dev --udid "$QA_BATCH_UDID"` 로 매니페스트를 연다. 시작 시각과 오케스트레이터 세션 id 가 거기에 적힌다.
Orca Run 은 1단계에서 생기므로 그때 `run-id` 로 붙인다. 이 기록이 없으면 0-pre·0a·0b 비용이 측정에서 빠진다.

⚠️ **기기는 「부팅됐나」가 아니라 「내 것인가」로 센다.** `xcrun simctl list devices | grep Booted` 로
세면 남의 세션 시뮬도 통과한다. 그런데 이 스킬의 첫 정책은 「남의 시뮬레이터를 건드리지 않는다」이고,
그 위에 설치하면 **「남의 설치 위에 찍은 가짜 캡처」**가 나와 6단계 「전」으로 그대로 재활용된다.
그래서 개수를 세지 말고 **사람이 UDID 를 지정**한다(경위 S-udid):

```bash
xcrun simctl list devices | grep Booted     # 후보를 **보기만** 한다(세지 않는다)
export QA_BATCH_UDID=<이 회차가 쓸 UDID>     # 사람이 고른다. 없으면 `sim-create`(`references/evidence-contract.md` 정리 절 끝)로 만들어 부팅한다
```

- **비었으면 멈춘다.** 「기기 없이 진단만」은 이 스킬의 모드가 아니다 — 그건 `/qa-defect-triage` 다.
- ⚠️ ⛔`EXTERNAL` 로 올리고 계속 가는 것은 **답이 아니다.** 원장은 기기 없는 회차를 일찍 막지 않는다 —
  이전 회차의 캡처를 이미 든 케이스는 `after_capture` 요구를 그대로 통과하고(표지 없는 옛 케이스의 증거에는
  신선도 개념이 없다. 표지 케이스도 B4 에 가서야 막힌다),
  게이트는 `remote_ci.sh` 라 **기기가 필요 없다.** 그래서 기기 없이 밀고 가면 워크트리 M개·
  브랜치·게이트 M회를 다 태우고 **4.5/B5 에 가서야** 선다. **이 preflight 가 유일하게 이른 문이다**(경위 run F).
  코드에 그 검사가 있다는 것과 그 검사가 이 상황을 막는다는 것은 다르다.
- 사용자가 이번 회차에 허락한 기기는 끝날 때까지 다시 묻지 않는다(`docs/project-guide/worktree-lifecycle.md` «사용자가 허락한 기기»).
- **1대 이상이면** 배분은 한 번에 한 묶음. 묶음 수보다 기기가 적어도 된다 — 줄을 세운다.

⚠️ **preflight.sh 의 검사 줄을 지우지 마라.** 이 진입점들은 **게이트도 부른다**
(`local_ci.sh` 의 «QA 일괄 수정 하네스 자기검증» 단계 · `verify_selftest_registry.py` 의 GATE).
그래도 여기서 한 번 더 부르는 이유는, 게이트는 **푸시된 커밋**을 보고 이 자리는 **지금 이 작업 트리**를
보기 때문이다(경위 S-selftest). 검사 순서와 «이 폴더의 `--selftest` 진입점은 preflight 가 돌리거나 사유 있는
면제다» 는 preflight.sh 자기검증의 [P1]·[P6] 이 잠근다. 새 도구를 더하면 `PREFLIGHT_SELFTESTS` 나 `PREFLIGHT_EXEMPT` 에
한 줄을 정한다.

깨져 있으면 멈추고 사람에게 보고한다. 그리고 **대상은 손으로 고르지 말고 이 문을 지나게 한다**.
preflight.sh 의 11번 검사는 적격·제외 건수와 적격 id 를 한 줄로 낸다. 그 아래에 «이미 dev 에 있다» 케이스를 전부 덧붙인다.
제외 사유는 12건까지 케이스마다 한 줄씩 내고 넘치면 사유별로 묶는다. 묶여서 안 보인 사유는 아래 명령으로 본다:

```bash
source .claude/skills/qa-batch/scripts/env.sh   # 블록마다 — 셸 상태는 호출 사이에 안 남는다
qc --file "$LEDGER" batch-candidates          # 적격 목록 + 제외 사유 + ⚠️머지됨 표시
qc --file "$LEDGER" batch-candidates --json   # 스크립트로 넘길 때
```

⚠️ **`batch-candidates` 가 0건을 내면 「할 일이 없다」가 아닐 수 있다.** 이번 회차가 **신고**로
들어왔으면 케이스가 아직 없어서 당연히 0건이다 — 그때는 §0-pre(`references/intake.md` · 일괄 접수 · `qab intake.py`)로
간다. 「대상이 없다」로 끝내 버리면 사람이 다시 건마다 `qa-defect-loop` 를 돌게 된다.

⚠️ **조건을 손으로 훑으면 「이미 고친 케이스」가 그대로 통과한다.** 예전 문구가 적어 둔 넷
(`repro.confirmed` · `repro.recipe` · `expected.source` · 미해소 ⛔ 0건)은 **죽은 케이스도 전부
만족한다**(경위 S-candidates). `batch-candidates` 는 그 넷 위에 **①닫힘·parked ②`resolution: fixed`
③`route` 가 STOP ④다음 단계가 B3·B4 가 아님**을 더 본다.

⚠️ **키가 있는지가 아니라 내용이 있는지로 센다.** `repro` 는 `{confirmed: false, recipe: null}` 로도
존재해서, 키 존재로 세면 대상이 두 배로 부풀어 보인다(경위 S-count).
숫자는 그때그때 다시 센다 — `batch-candidates` 가 이미 그렇게 센다.
조건을 못 채운 것은 재현부터라 이 스킬이 아니라 `qa-defect-loop` 의 B2 로 간다.

`route` 가 STOP 을 낸 케이스를 어떻게 다루는지는 `references/failure-recovery.md` 의 첫 절이 정본이다.
