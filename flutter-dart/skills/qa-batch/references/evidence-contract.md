# 증거 수집·보고서·정리

qa-batch 라우터(`SKILL.md`)에서 옮긴 절이다. 5.5 증거 수집을 시작하기 전에 읽는다. 6 보고서와 닫기, 사용량 측정, 워크트리 정리도 이 문서를 따른다.
문장은 나누기 전 SKILL.md 의 것을 그대로 옮겼다. 다른 문서로 간 절을 가리키는 자리에만 파일 경로를 붙였다.
이 문서의 «경위 G36» 같은 표지는 `references/incidents.md` 의 항목 이름이다. 규칙을 바꾸거나 지우기 전에 그 항목을 먼저 읽는다.
이 문서에서 `qa_case.py` 는 `python3 .claude/skills/qa-defect-loop/scripts/qa_case.py` 이고, `qab/` 는 `.claude/skills/qa-batch/scripts/` 다.

### 5.5) 증거 수집 — 보고서 담당을 띄우기 **전에** 오케스트레이터가 모은다

> 이 단계가 없으면 B6 은 **구조적으로 못 닫힌다.** 그리고 그때 보고서 담당이 「내 권한 밖이다」로
> 서는 것은 **정상 동작**이다 — 다그치지 마라. 오케스트레이터가 할 일을 안 한 것이다.

부딪히는 두 규칙이 있고 **둘 다 옳다**:

- 에이전트에게는 「내 워크트리 밖을 건드리지 마라」가 박혀 있다(형제 워크트리는 살아 있는 남의 세션).
- 그런데 B6 은 **회차 워크트리**에서 도는데, 원장이 가리키는 증거(회귀 테스트 · `case.md` ·
  게이트 로그 · 진단 이미지)는 **수정 워크트리**에 있다. 표지 케이스는 B6 를 그 수정 워크트리에서 닫으므로 방향이
  반대다. 그때는 0-pre 접수 캡처나 4.5 무대 캡처처럼 다른 트리에만 있는 증거를 그 워크트리로 모은다(6 «케이스를 닫는다»).

그래서 보고서 담당은 이 증거를 스스로 회수하지 못한다(경위 G23).

그 회수를 사람 손이 아니라 스크립트가 한다:

```bash
source .claude/skills/qa-batch/scripts/env.sh   # 블록마다 — 셸 상태는 호출 사이에 안 남는다
qab collect_evidence.py --ledger "$LEDGER" --case <case1> --case <case2> --dry-run   # 먼저 본다
qab collect_evidence.py --ledger "$LEDGER" --case <case1> --case <case2>
```

표지 케이스는 6 의 B6 를 그 묶음 워크트리에서 닫는다(아래 «케이스를 닫는다»). 그때 보고서 검증기는 그 워크트리 안에서
증거를 찾으므로 다른 트리에만 있는 증거는 `--into "<그 묶음 워크트리>"` 로 그 워크트리에 모은다. 위처럼 회차 트리로 모으는
것은 워크트리를 정리하기 전에 증거를 남기는 몫이라 그대로 한다.

찾는 순서는 싼 것부터 — ①회차 트리에 이미 있나 ②형제 워크트리들(`git worktree list`)
③git 안(`origin/dev`·`dev`·`HEAD`) ④못 찾으면 **목록에 낸다.** 규칙 셋:

| 규칙 | 왜 |
|---|---|
| **해시가 맞는 것만 옮긴다** | 같은 이름의 **다른** 파일을 옮기면 그게 증거 위조다 |
| **이미 있는 것은 절대 덮지 않는다** | 해시가 다르면 `conflict` 로 내고 선다 — 어느 쪽이 맞는지는 사람이 본다 |
| **원장을 쓰지 않는다** | 경로는 그대로 두고 파일만 실재하게 만든다. 원장 쓰기는 이 루프에서 오케스트레이터 단독이다 |

- ③ 이 **G24 도 같이 닫는다** — 회차 워크트리는 계획 시점에서 잘려 있어 그 뒤 dev 에 들어간
  회귀 테스트 파일이 **없고**, 그래서 R10(회귀 테스트 실재)이 막힌다.
- ⚠️ **게이트 로그는 gitignore 라 ③ 에서 안 나온다.** ② 가 유일한 길이라 **워크트리를 지우기 전에**
  돌려야 한다. 4단계의 고유 경로(`references/gate-and-verification.md` §4)는 그 로그가 **덮어써지지 않게** 할 뿐이지, 워크트리와 함께
  사라지는 것은 못 막는다.
- ⚠️ **`plan` 증거(`case.md`)의 `conflict` 는 정상 경로다 — 멈추지 마라**(경위 G46).
  진단 카드는 1단계 해시로 잠기는데 3단계가 **같은 파일**에 수정 기록·⛔ 정정을 덧쓴다(설계상
  의도다 — 카드 한 장에 누적한다). 그래서 회수 때마다 「원장 해시와 다른 파일이 이미 있다」가
  뜬다. 사람에게 묻지 말고 그 자리에서 닫는다:

  ```bash
  qc --file "$LEDGER" supersede-evidence <case> \
     --path docs/renew-guide/qa-cases/<case>/case.md \
     --why "3단계 수정 기록이 같은 진단 카드에 누적됐다(설계상 정상)"
  ```

  ⚠️ **표지 케이스는 여기서 교체하지 않는다.** `qc` 는 오케스트레이터 트리의 `case.md` 를 해시한다. 표지 케이스의 B6 는
  묶음 워크트리의 `case.md` 를 대조하므로, 두 파일이 다르면 여기서 적은 해시 때문에 6 의 ③ 이 R08 로 막힌다. 표지 케이스의
  `plan` 은 6 «케이스를 닫는다» 의 ①′ 에서 그 워크트리의 스크립트(`qcw "$WT"`)로 교체한다. 그 전에 여기서 `plan` 이
  `missing`·`conflict` 로 남는 것은 정상이다.

  다른 종류(`test`·`gate`·캡처)의 `conflict` 는 이 예외가 아니다 — 아래 규칙대로 사람이 본다.
- **`missing`·`conflict` 가 남으면 지어내지 마라.** 정말 사라진 증거는
  `supersede-evidence … --why "<경위>"` 로 기록으로 대체한다(⚠️ `capture`·`control_capture` 는
  교체가 막혀 있다 — 그 케이스의 전제라서다). 어느 쪽이 맞는지 모르겠으면 ⛔ 로 올린다.

### 6) 보고서 — B6, 그리고 **그 다음에** 정리

`qa-defect-report`(B6) 를 케이스마다. 증거 무결성 게이트를 통과한 것만 확정이고, 사람에게 건네는
한 장은 **Artifact 로 발행**한다(URL 은 장식 없이 한 줄로). B5 의 남은 MEDIUM·LOW 와
`verify_override` 를 썼다면 그 사실도 싣는다(`R13` 이 그걸 강제한다). 표지 케이스는 `resolve-finding` 으로 닫은
지적도 해소 근거와 함께 싣는다. 근거는 새 케이스 id, 테스트 파일 이름이나 커밋 앞 7자, 철회 사유다. B6 통과와
`close` 때 B5 봉인 뒤 수정 내용이 바뀌었으면 경고가 한 줄 나온다. 막지는 않으니 보고서에 «검증 이후 수정 내용
변경» 을 적는다.
수정 워커 결과의 `notes` 와 시나리오 저자가 «추천값으로 정한 것» 으로 남긴 줄(`references/worker-lifecycle.md` «3) 수정»)은 케이스 보고서의 «추천값으로 정한 것» 절에 모아 싣는다. 사람이 그 추천값을 확인하는 자리가 여기다. B6 담당 지시서에 그 줄들을 재료로 주고, 줄이 없으면 «없음 — 결정 뒤 새로 생긴 경계 질문이 없었다» 한 줄을 쓰게 한다.

#### 보고서 형식 — 전/후를 나란히 (사용자 지정 2026-09-17)

| 규칙 | 내용 |
|---|---|
| 제목 | **QA 가 보고한 원문 그대로.** 요약·재작성하지 않는다 — 보고한 사람이 자기 신고를 찾아야 한다 |
| 「전」 캡처 | **1단계 진단 카드의 그 캡처를 재활용한다.** 다시 찍지 않는다 — 다르게 찍은 두 장을 나란히 놓는 것이 오히려 거짓이다 |
| 「후」 캡처 | **무조건 찍는다.** 조건을 못 만들면 목 데이터를 넣어서라도. 「재현이 어려워서 못 찍었다」는 통과하지 않는다 |
| 예외 — 로직만 | 화면에 변화가 없는 순수 로직 수정이면 **코드블럭을 캡처**한다(diff 또는 전/후 코드). 대부분은 UI·UX 라 이 예외는 드물어야 한다 |
| **변경 표시** | 위젯 단위 변경이면 바뀐 자리를 **사각형으로 표시**하고 한 줄 설명을 단다. **전·후 같은 자리에 같은 번호**를 쓴다 |
| 전달 | 케이스 카드를 세로로 쌓고 맨 위에 0b 배치 계획 표를 「무엇이 어느 브랜치로 나갔나」 결과판으로 한 번 더 싣는다 |

캡처 표시는 `docs/renew-guide/impl/settings-understanding/annotate.py` 로 한다 — 손으로 그리지 않는다. ⚠️ **`qa-defect-diagnose` 번들에는 이 스크립트가 없다**(그 디렉토리엔 `SKILL.md` 뿐 · 경위 S0918-annotate) — `annotated` 는 I-8 이 B3=pass 에 요구하는 증거라 대체가 없다.

#### 케이스를 닫는다 — 이걸 빠뜨리면 다음 회차에 그대로 다시 올라온다

보고서가 증거 게이트를 통과했으면 B6 를 찍고 **결말을 봉인한다.** 표지 케이스의 B6 는 그 케이스의 묶음 워크트리에서
그 트리의 스크립트로 닫는다. 지금까지 여러 묶음 회차는 묶음을 다 머지한 뒤 마지막 묶음 트리 하나에서 전 케이스를 다시
봉인하고 B6 를 한꺼번에 닫았다. 표지 케이스는 그 방식이 막힌다. 다른 묶음 트리에서 부른 `set-gate GREEN` 은 브랜치 대조에
걸린다. 다시 봉인하지 못하니 그 트리의 `set-phase B6 pass` 도 «게이트 초록 이후 코드가 바뀌었다» 로 거부된다.

B6 통과는 브랜치를 다시 보지 않는다. 게이트 봉인 때의 트리 지문(`source_digest`)이 지금 그 트리와 같은지와 보고서 영수증만
본다. 영수증은 `validate_report_evidence.py` 를 돌린 트리의 `<handoff>/.report-receipt.json` 이다. B6 통과는 `qa_case.py` 가
놓인 트리에서 그 파일을 찾는다. 그래서 검증기와 원장 명령을 같은 묶음 워크트리의 스크립트로 부른다.

```bash
source .claude/skills/qa-batch/scripts/env.sh   # 블록마다 — 셸 상태는 호출 사이에 안 남는다
WT="<그 케이스의 묶음 워크트리 절대경로>"        # 블록마다 다시 넣는다(셸 변수는 호출을 건너면 빈다)
# ① 다른 트리에만 있는 증거(0-pre 접수 캡처·4.5 무대 캡처 등)를 이 워크트리로 모은다. 먼저 --dry-run 으로 자리를 본다
qab collect_evidence.py --ledger "$LEDGER" --case <case> --into "$WT" --dry-run
qab collect_evidence.py --ledger "$LEDGER" --case <case> --into "$WT"
# ①′ ① 이 plan(진단 카드)을 conflict 로 내면 이 워크트리의 스크립트로 교체를 적는다. 3단계가 같은 카드에 수정 기록을
#    덧쓴 것이라 정상이다. 5.5 처럼 qc 로 적으면 오케스트레이터 트리의 파일을 해시해 ③ 이 R08 로 막힌다
qcw "$WT" --file "$LEDGER" supersede-evidence <case> --path docs/renew-guide/qa-cases/<case>/case.md \
   --why "3단계 수정 기록이 같은 진단 카드에 누적됐다(설계상 정상)"
# ② 보고서를 이 워크트리의 docs/designs/handoff/qa-cases/<case>/REPORT.md 에 쓴다(qa-defect-report)
# ③ 증거 무결성 게이트. 이 워크트리의 검증기로 돌리고 원장은 오케스트레이터 것을 준다
python3 "$WT/.claude/skills/qa-defect-report/scripts/validate_report_evidence.py" --case <case> --cases "$LEDGER"
# ④ 원장 쓰기. 같은 워크트리의 스크립트로 부른다
qcw "$WT" --file "$LEDGER" add-evidence <case> --kind report --path docs/designs/handoff/qa-cases/<case>/REPORT.md
qcw "$WT" --file "$LEDGER" set-phase <case> B6 pass
qcw "$WT" --file "$LEDGER" set-resolution <case> fixed
qcw "$WT" --file "$LEDGER" close <case>
qcw "$WT" --file "$LEDGER" validate && qcw "$WT" --file "$LEDGER" render
# ⑤ 정리하기 전에 5.5 와 같은 명령으로 회차 트리에 한 번 더 모은다. 이 워크트리에서 만든 보고서도 남는다.
#    수집 스크립트는 원장에 처음 적힌 해시만 대조하므로, ①′ 에서 교체한 plan 은 여기서 missing·conflict 로 남을 수 있다(정상)
qab collect_evidence.py --ledger "$LEDGER" --case <case>
```

- **그 워크트리는 B6 를 닫기 전에 정리하지 않는다.** B6 통과가 그 트리의 지문과 영수증을 본다.
- **PR 이 머지된 뒤에도 그 워크트리를 pull 하지 않는다.** HEAD 가 바뀌면 봉인 지문이 달라져 B6 통과가 «B4 부터 다시» 로
  거부된다. PR 이 머지되면 브랜치 끝이 `origin/dev` 에 들어가 `merge-base` 가 끝과 같아지므로 수정 내용 지문을 셀 수 없다.
  그래서 다시 봉인하는 길도 없다.
- **머지한 뒤 그 묶음의 B6 를 닫을 때까지 메인 레포에서 `scripts/dev_sync.sh` 와 `git pull` 을 하지 않는다.** 둘 다 머지가
  끝난 워크트리를 지우는 `worktree_end.py --merged` 를 부른다(dev_sync 는 직접 부르고, pull 은 post-merge 훅이 부른다).
  그 정리는 `docs/designs/` 처럼 gitignore 된 QA 증거가 있는 워크트리를 건너뛰지만, 게이트 로그가 놓이는 `build/` 는
  보호하지 않는다. 받아야 하면 `(cd <메인 레포> && scripts/dev_sync.sh --dry-run)` 으로 그 워크트리가 지울 대상에 들었는지
  먼저 본다. 들었으면 `DOLO_SKIP_MERGED_CLEANUP=1 git -C <메인 레포> pull --ff-only origin dev` 로 받는다. 다른 세션이
  메인에서 pull 해도 같은 정리가 돌므로, 묶음 PR 을 머지하면 그 묶음의 B6 를 바로 닫는다. 워크트리가 이미 지워졌으면 손으로
  되살리지 말고 멈춰서 사람에게 알린다.
- ① 로 모은 파일 가운데 gitignore 밖에 생기는 것이 있으면 봉인 지문이 바뀌어 B6 통과가 거부된다. 이 브랜치에 없는 테스트
  파일이 그렇다. `--dry-run` 으로 자리를 먼저 본다.
- 표지 없는 옛 케이스는 예전 방식도 된다. `set-gate GREEN` 에 브랜치 대조가 없어 마지막 묶음 트리에서 다시 봉인하고 그
  트리에서 닫을 수 있다.

⚠️ **`close` 전에 `set-resolution` 이 필요하고, `fixed` 는 B1~B6 전부 pass 를 요구한다.**
이 네 줄이 없으면 한 바퀴를 다 돌고도 케이스가 `active` 로 남아 다음 회차 0단계의 「열린 케이스」에
다시 올라온다 — 일은 끝났는데 원장은 모른다.

⚠️ **증거 파일이 다시 바뀌면 `supersede-evidence` 로 사유를 남긴다.** 같은 파일을 두 번 등록하면
보고서 게이트(R08)가 해시 불일치로 B6 를 막는다. 회귀 테스트를 고쳐 다시
등록하는 경우가 실제로 자주 난다(경위 S0918-supersede):

```bash
qcw "$WT" --file "$LEDGER" supersede-evidence <case> --path <같은 경로> --why "<왜 다시 바뀌었나>"
```

표지 케이스는 수정 후 캡처를 교체할 때도 같은 규칙을 따른다. 같은 케이스의 앞 회차 수정 후 캡처와 내용이 같거나 파일
시각이 지금 수정 회차 시작보다 이른 파일로는 교체하지 않는다. 그 파일을 정말 써야 하면 `--reuse-why '<사유>'` 를 준다.
교체한 캡처는 교체한 때의 수정 내용 지문으로 묶이고 그 케이스 브랜치에 선 트리에서만 받는다.

⚠️ **보고서 담당은 원장에 등록된 경로에 쓰지 않는다**(경위 G25). 등록된 경로에 쓰는 순간 R08 이
«내용 바뀜» 으로 빨개진다. 새로 만든 그림은 케이스 폴더 안
**새 이름**으로 내고 `add-evidence` 로 따로 등록한다. 같은 자리를 정말 갈아야 하면
`supersede-evidence --why` 가 그 문이다 — 조용히 덮는 길은 없다. 이 문장을 B6 를 띄우는
프롬프트에 그대로 박아라.

⚠️ **증거는 워크트리와 함께 사라진다.** 캡처·게이트 로그는 gitignore 라 PR 머지로 안 따라온다.
원장은 상대경로 + sha256 으로 박아 두므로, 워크트리를 지우면 나중에 증거 게이트를 다시 돌릴 때
전부 FAIL 이다. **§5.5 가 그걸 막는 자리다** — 정리 전에 `collect_evidence.py` 로 회차 트리에
모아 두고, 사람에게 건네는 한 장에는 아티팩트에 data URI 로 박는다.

#### 사용량 — 정리 전에 잰다

회차 비용을 Claude Code 기록으로 재서 기준값과 나란히 본다. 기록과 Run 상태 파일(`~/.cache/qa-batch/orca/<run>.json`)은
정리 뒤에도 남지만, 결과 JSON 을 회차 폴더에 두려면 정리 전에 돈다. 회차 트리에서 부른다.

```bash
qab run_manifest.py close --round-dir <회차 폴더>
qab run_metrics.py --round-dir <회차 폴더> --baseline .claude/skills/qa-batch/references/usage-baseline-261010.json
qab run_metrics.py --round-dir <회차 폴더> --json > <회차 폴더>/usage.json
# 선스캔 비교 기록(2026-11-25 «Claude 설정 결정 3차» T2) — 묶음 PR 이 dev 에 머지된 뒤, origin/dev 를 받은 트리에서 부른다.
#   머지를 못 찾은 묶음이 있으면 경고하고, 하나도 못 찾으면 기록을 거부한다. 기록 파일(docs/renew-guide/qa-cases/prescan-audit.jsonl)은
#   원장 폴더라 회차 원장 정리 PR 에 함께 싣는다. 열린 회차를 기록했으면 남은 묶음이 머지된 뒤 같은 명령으로 그 줄을 다시 쓴다.
git fetch origin dev && qab prescan_audit.py round --dir <회차 폴더> --append
```

`metrics_catalog` 는 지표마다 measured·partial·unavailable 가운데 하나를 적는다. 묶음이 매니페스트에 없거나 워크트리를 모르는
묶음·기록을 못 찾은 세션이 있으면 경고에 그 이름이 나온다. 그 몫이 빠진 합계는 `partial` 에 오른다.
`files_read.result_bytes` 는 파일 크기가 아니라 Read 결과로 문맥에 들어온 바이트다. `defects` 에는 결함 수 대신
케이스 수가 들어간다. 게이트마다 `run_manifest.py gate --from-summary` 를 부르지 않으면 `ci_reruns` 가 partial 이 된다.

매니페스트(`run-manifest.json`)가 없는 옛 회차는 지금처럼 `usage_report.py --qa-run <run_…>` 으로 잰다:

```bash
python3 .claude/skills/develop-batch/scripts/usage_report.py --qa-run <run_…> \
  --since "$(cat docs/designs/handoff/qa-round-<날짜>/started_at)" --cases <케이스 수> \
  --baseline .claude/skills/qa-batch/references/usage-baseline-261010.json \
  --json docs/designs/handoff/qa-round-<날짜>/usage.json
```

- 기준값은 회차 261010(9건, 손일 위임 전)이다. `usd_per_case`·`orchestrator_share`·`orchestrator_ctx_median` 이
  줄었는지 보고, `general_agents_off_rule` 이 0 인지 본다(0 이 아니면 «Sonnet·medium 이 아닌 일반 에이전트» 목록을 본다).
- 오케스트레이터 세션이 같은 시간에 다른 일도 했으면 그 비용이 섞인다. 그럴 때는 `--until` 로 창을 회차에 맞게 좁힌다.
- 출력 끝의 «경고» 는 숫자가 덮지 못한 자리다. 결과를 사람에게 알릴 때 같이 알린다.

#### 정리 — 장부에 적힌 것만

정리는 **이 다음**이고, **장부에 적힌 것만** 건드린다.

⚠️ **`QA_BATCH_REGISTRY_DIR` 이 세션에 켜져 있으면 그 회차 워크트리가 통째로 장부 밖으로 나간다.**
`worktree_registry.py` 는 그 환경변수가 있으면 장부를 거기에 쓴다(자기검증이 실제 장부를 안
건드리게 하는 통로다). 그런데 정리(`verify_stage.sh destroy`)는 **실제 장부** 하나만 보므로,
등록은 성공했는데 정리는 「장부에 없다 = 남의 것」으로 **거부한다**(경위 S0918-registry).
0단계에서 한 번 확인한다. `preflight.sh` 의 10번 환경 검사가 이 변수를 다른 위험 변수 일곱과 같이 보고 멈추니,
손으로 볼 때는 아래 한 줄이다(위험 변수 목록은 `references/execution-contract.md` «0) preflight»):

```bash
[ -n "$QA_BATCH_REGISTRY_DIR" ] && echo "⚠️ 장부가 $QA_BATCH_REGISTRY_DIR 로 간다 — 정리가 막힌다"
```

소유 표시는 워크트리 **안**이 아니라 레포 밖 `~/.cache/qa-batch/worktrees.json` 에 있다
(안에 마커 파일을 두면 그게 미커밋 변경으로 잡혀 게이트 제출이 「작업 트리가 더럽다」로 멈춘다 —
`ci_lock.py` 가 락 파일을 레포 밖에 두는 것과 같은 이유다). 장부에 없는 자리는 **남의 것**이라
`destroy` 가 거부한다.

```bash
source .claude/skills/qa-batch/scripts/env.sh   # 블록마다 — 셸 상태는 호출 사이에 안 남는다
qabsh verify_stage.sh list        # ⚠️ **장부 전부**다 — 「내 것」이 아니다. `session` 열을 봐라
                                  #    (이 목록을 「내 것」으로 읽고 destroy 하면 남의 워크트리를 지운다 · 경위 run E)
qabsh verify_stage.sh destroy --name <이름|경로> [--dry-run]
```

`destroy` 는 장부의 `kind` 를 보고 갈린다:

| `kind` | 무엇 | 지우는 것 |
|---|---|---|
| `verify` | 4.5 의 임시 통합 무대 | 워크트리 **+ 브랜치**(origin 에 같은 이름이 있으면 브랜치는 남긴다) |
| `fix` | 묶음 워크트리 | **워크트리만. 브랜치는 남긴다** — PR 이 그 브랜치를 쓴다 |

그래서 5단계 PR 이 아직 열려 있어도 `fix` 워크트리는 지워도 된다(단, **6 이 끝난 뒤** — 봉인이
그 트리를 가리킨다). 사람이 손으로 지워 장부가 stale 해졌으면 `destroy` 가 먼저
`worktree_registry.py prune` 으로 디스크·git 과 대조해 걷어낸다.

**DerivedData 와 시뮬레이터는 손으로 지우지 않는다.** `destroy` 가 워크트리를 지운 **뒤** `scripts/worktree_teardown.py apply` 를
불러, 그 워크트리 몫의 `Runner-*` 폴더와 소유 장부에 «이 워크트리가 만들었다» 고 적힌 기기만 지운다(장부에 없는 기기는
부팅 여부와 무관하게 손대지 않는다). 그 정리가 일부 실패해도 `destroy` 는 성공이다 — 워크트리는 이미 지워졌고, 경고에 종료코드가
찍힌다. `--dry-run` 은 지울 대상을 `plan` 으로 보여 준다. 정리 스크립트는 이 트리, 메인 워크트리 순으로 찾고 둘 다 없을 때만 경고하고 넘어간다
(어느 것을 썼는지 로그에 찍는다. 환경변수 `QA_BATCH_TEARDOWN` 은 자체 검사가 가짜를 꽂는 통로라 평소에 세우지 않는다).
`destroy` 를 거치지 않고 지워진 워크트리(손으로 `git worktree remove`, 탭 종료)의 흔적은 `sweep`(보기만) → `sweep --apply` 로 걷는다.
최근 10분 안에 손댄 폴더는 빌드 중일 수 있어 건너뛴다. 방금 빌드한 무대를 바로 `destroy` 하면 이 때문에 폴더가 남으니, 10분 뒤
`sweep --apply` 를 한 번 부른다.

회차용 기기를 **새로 만들 때**는 `xcrun simctl create` 대신 `sim-create` 를 쓴다 — 그래야 «누가 만들었나» 가 장부에 남는다.
UDID 가 stdout 으로 나오고 기기는 부팅되지 않으니 `xcrun simctl boot` 는 따로 한다:

```bash
UDID="$(python3 scripts/worktree_teardown.py sim-create --worktree "$PWD" --name qa-batch-<회차> --device "iPhone SE (3rd generation)")"
```

이 기기는 `$PWD` 가 속한 워크트리(오케스트레이터 워크트리) 소유로 적힌다. `destroy` 는 묶음 워크트리(`verify`·`fix`)만 지우므로
이 기기는 그때 지워지지 않고, 오케스트레이터 워크트리를 지운 뒤 `apply --worktree <그 경로>` 나 `sweep --apply` 가 지운다.
그 전에 일찍 치우려면 `sim-delete --udid <UDID> --apply --allow-live-owner` 를 쓴다(꺼져 있어야 하고, 다른 세션이 쓰는 중이 아님을 확인한 뒤에만).
사람이 고른 기존 기기를 `QA_BATCH_UDID` 로 쓰면 장부에 없으니 자동으로 지워지지 않는다. 그 기기를 지우려면 사람이 UDID 를 지목해
`sim-delete --udid <UDID>`(보기만)를 본 뒤 `--apply` 를 붙인다. 꺼져 있는 기기만 지워지고, Xcode 기본 이름이면 `--allow-default` 도 필요하다.
