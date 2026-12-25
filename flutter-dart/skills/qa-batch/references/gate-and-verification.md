# 게이트·기기 검증·격리 검증·머지

qa-batch 라우터(`SKILL.md`)에서 옮긴 절이다. 4 게이트를 내기 전에 읽는다. 4.5 기기 검증, B5 격리 검증, 5 머지도 이 문서를 따른다.
문장은 나누기 전 SKILL.md 의 것을 그대로 옮겼다. 다른 문서로 간 절을 가리키는 자리에만 파일 경로를 붙였다.
이 문서의 «경위 G36» 같은 표지는 `references/incidents.md` 의 항목 이름이다. 규칙을 바꾸거나 지우기 전에 그 항목을 먼저 읽는다.
이 문서에서 `qa_case.py` 는 `python3 .claude/skills/qa-defect-loop/scripts/qa_case.py` 이고, `qab/` 는 `.claude/skills/qa-batch/scripts/` 다.
B5 절에 있던 경위 이야기 하나(항목 G44)는 `references/incidents.md` 로 옮겼다. 규칙 줄에는 표지만 남겼다.

### 4) 게이트 — 묶음마다 1회, 큐에 순차

rcm 을 쓰는 모든 길(범위 고르기 · test-narrow · mutation testing 모드 · 결과·종료코드 · 프리셋 · 막혔을 때)은 프로젝트에 원격 CI 안내 스킬이 있으면 그 스킬을 따른다.

**게이트는 `qab gate_batch.py run` 으로만 낸다** — 셸에서 `cd` 하지 않는다. 손으로 치던 세 줄(워크트리로
`cd` · `mkdir -p build` · `remote_ci.sh | tee`)과 잡 번호 읽기가 각각 사고 자리였다(경위 H2 · run C · S-jobs).

| 하위 명령 | 받는 것 | 내는 것 | 판정 |
|---|---|---|---|
| `run --worktree <절대경로> [--no-wait] [--log build/<파일>] [--brief]` | 묶음 워크트리 | 게이트 출력(화면 + `build/gate.log`) · 이번 잡 번호. `--brief` 면 화면에는 «요약 …» 한 줄만(초록이 아니면 실패 이름, 없으면 «사유: …»; 줄 끝 «다음:» 에 `--no-wait` 대기·봉인 안내) | 경로가 비었거나 상대경로·하위 폴더·**지금 셸의 트리(오케스트레이터 트리)**·dev/main 이면 게이트를 부르지 않는다(1). **그 트리의 `qa_case.py` 가 오케스트레이터 것과 다른 판이면 게이트를 부르지 않는다**(1 · 경위 G13). `--log` 는 `build/` 아래 일반 파일만 받고(디렉토리·링크·추적 파일 거부), 게이트를 부르기 **전에** 연다 — 못 열면 게이트를 부르지 않는다(1). `build/` 를 만들고 그 경로를 작업 디렉토리로 `remote_ci.sh` 를 부르며 **종료코드를 그대로** 돌려준다(0 통과 · 1 빨강 · 2 못 돌렸다). 그 트리에 `remote_ci.sh` 가 없으면 3. 이번 실행이 잡 기록을 갱신하지 않았으면 옛 번호를 이번 잡이라고 말하지 않는다. qa 갈래는 게이트를 부르기 **전에** 그 트리 git 디렉토리의 `qa-batch-gate-job` 을 `0 <브랜치> <시작 HEAD> running` 으로 덮어쓴다(못 덮어쓰면 게이트를 부르지 않는다 · 1). 검증된 초록일 때만 그 기록을 `<잡> <브랜치> <sha> full` 로 바꾸고 그 밖의 결과는 넷째 칸에 그 status 를 적는다. 끝날 때 화면 마지막 줄에 `::qa-batch::gate-summary::<json>` 을 내고 같은 내용을 `build/gate-summary.json` 에 쓴다. qa 갈래는 시작 HEAD, 끝 HEAD, 서버가 검사한 sha 가 다르거나 잡 기록이 이번 잡이 아니면 0 을 받아도 1 이고 full 게이트 기록을 남기지 않는다. 이때 기록의 넷째 칸에는 full 대신 그 status 가 들어간다. sha 가 어긋났으면 stale 이다 |
| `summary --worktree <절대경로>` | 묶음 워크트리 | 요약 한 줄 | `run` 이 남긴 `build/gate-summary.json` 을 원본 로그의 sha256·결과 JSON 과 대조하고, 초록이면 지금 HEAD 의 것인지까지 본 뒤 낸다. 어긋났거나 없으면 1 |
| `last-job --worktree <절대경로>` | 묶음 워크트리 | 잡 번호 한 줄 | `run` 이 남긴 `qa-batch-gate-job` 이 **그 브랜치 · 지금 HEAD · full** 일 때만 낸다. `rcm-last-job` 은 범위를 안 적어서(세 칸 · `--fast`·`--test` 도 같은 자리를 지금 HEAD 로 덮는다) 게이트 잡 번호로 믿지 않는다 — 세 칸 기록만 있으면 거부한다(경위 D1). HEAD 가 움직였으면 거부한다(`--allow-stale` 은 지난 잡의 로그를 회수할 때만, `--any-scope` 는 범위를 모르는 `rcm-last-job` 을 취소·로그 회수용으로 읽을 때만 — set-gate 증거가 아니다). 검증된 초록이 아닌 run 의 기록은 넷째 칸이 full 이 아니라서 거부한다. 그 잡 번호는 `build/gate-summary.json` 의 `job_id` 로 본다 |

```bash
source .claude/skills/qa-batch/scripts/env.sh   # 블록마다 — 셸 상태는 호출 사이에 안 남는다
git -C "<그 묶음 워크트리 절대경로>" push -u origin <브랜치>     # 0b 가 이미 했으면 no-op
# Bash 툴의 run_in_background 로 부른다(full 게이트는 20분 안팎 — 그 툴의 timeout 을 45분으로 준다).
# 원장 스크립트 판이 다르면 run 이 게이트를 부르지 않고 1 로 끝난다(아래 «판을 맞춘다»).
qab gate_batch.py run --worktree "<그 묶음 워크트리 절대경로>" --brief   # 화면에는 «요약 …» 한 줄(600자 이하)만 나온다. 원본은 build/gate.log
qab run_manifest.py gate --round-dir <회차 폴더> --from-summary "<그 묶음 워크트리 절대경로>/build/gate-summary.json" --brief
# --brief 를 빼면 게이트 출력 전문이 화면으로 흐르고 마지막 줄이 ::qa-batch::gate-summary::<json> 이다(예전 출력 · 문맥을 많이 쓴다).
# --brief 의 줄 형식: 요약 <초록|빨강|주의|알수없음> <대상> 종료코드=<n> [실패=<이름, …>] … 로그=<원본 경로>. 초록은 종료코드 0 이고 실패 이름이
# 없을 때만이다. 한도를 넘으면 «잘림(…)» 을 적고, 실패 이름을 모르면 «이름 없음» 을 적는다. 판정 근거(build/gate-summary.json)는 그대로 남는다.
# 잡 번호가 다시 필요하면(로그 회수·취소) 큐 화면이 아니라 그 트리의 기록에서 읽는다
qab gate_batch.py last-job --worktree "<그 묶음 워크트리 절대경로>"
```

`scripts/remote_ci.sh` 를 직접 낸 길(진행판·rcm 쪽)의 결과도 같은 형식으로 줄인다:
`scripts/remote_ci.sh > build/ci.log 2>&1; rc=$?; qab brief.py ci --log build/ci.log --rc $rc` — 로그 안 rcm 결과 JSON 으로 정하고 한 줄만 낸다
(종료코드 0 은 초록, 그 밖은 1).

#### mutation testing 모드 — 무엇을 고르나

mutation testing 은 자기검증이 정말 켜져 있는지 일부러 고장을 넣어 확인하는 게이트 단계다(doc 40). `gate_batch.py run`
은 `--mutation auto|force` 를 받는다. 기본 auto 는 `remote_ci.sh` 에 아무것도 붙이지 않고, force 만
`remote_ci.sh --mutation force` 로 넘긴다. 이 도구가 내는 것은 전체 게이트라 skip 은 없다(argparse 가 rc 2 로 거부하고
게이트를 부르지 않는다). develop-batch 도 P2·P6 게이트를 이 도구로 올리니 같은 기준을 따른다.

| 상황 | 모드 | 이유 |
|---|---|---|
| 보통의 PR 게이트(단일 PR · qa-batch · develop-batch P2·P6) | **auto** — 아무것도 안 줘도 된다 | 게이트가 변이 목록마다 입력 지문을 대조해 바뀐 목록만 다시 돌린다. `mutate_probe.py`·`ci_reuse.py` 를 고치면 모든 목록이 저절로 다시 돈다 |
| 자체 검사나 probe 를 고쳤는데 그 검사가 목록의 `inputs` 밖 파일을 읽는 것 같을 때 · 릴리스 직전 · 재사용 기록이 이상해 보일 때 | **force** | mutation testing 을 재사용 없이 전부 돌리고 통과 기록을 새로 쓴다(도구 자체 검사의 재사용은 남는다 · 둘 다 끄는 것은 `local_ci.sh --no-reuse`) |
| `--commit` 되먹임(게이트 아님)에서 지금 고친 것이 앱 코드뿐일 때 | **skip** | 되먹임이 빨라진다. 전체 게이트는 skip 을 받지 않으니 PR 전에 auto 이상으로 반드시 한 번 돈다 |
| 전체 게이트(인자 없는 `remote_ci.sh`, `gate_batch.py run`) | **auto 또는 force 만** | `local-ci/full` 초록은 «mutation testing 까지 통과» 를 뜻해야 한다. skip 은 제출 전에 거부된다 |

```bash
qab gate_batch.py run --worktree "<그 묶음 워크트리 절대경로>" --mutation force   # force 가 필요할 때만 붙인다
```

force 로 냈어도 기록(`qa-batch-gate-job` 넷째 칸 full)·요약 줄·`build/gate-summary.json` 형식은 같다. 무엇을 돌렸는지는
rcm 요약 줄과 커밋 status 설명에 `ALL GREEN · mutation force(실행 10)` 꼴로 남는다. `qa_case.py` 의 요약 판정은 정확히
`ALL GREEN` 이거나 `ALL GREEN · ` 로 시작하는 요약을 초록으로 본다.

⚠️ **`cd "$WT"` 를 손으로 치지 마라.** `$WT` 는 블록을 건너면 비어 있고 `cd ""` 는 bash·zsh 모두
**성공하는 no-op** 이다 — 게이트가 오케스트레이터 트리에서 돌고, 그 로그로 `set-gate GREEN` 을 찍으면
**검사하지 않은 코드에 초록 봉인**이 박힌다(경위 H2). `gate_batch.py run` 이 경로를 검증하고 그 트리에서 돈다.

⚠️ **큐 화면(`rcm jobs`)으로 「내 잡」을 알아보지 마라.** 요청자 라벨은 이 기계의 모든 세션이
공유해서 남의 잡과 구분이 안 된다(경위 S-jobs). 번호는 그 워크트리의 git
디렉토리에만 있다. `remote_ci.sh` 가 남기는 `rcm-last-job`(`<잡번호> <브랜치> <sha>`)은 범위를 안 적어서,
게이트 뒤에 `--test` 를 한 번 치면 그 번호가 게이트 잡 자리를 덮는다. 그래서 `gate_batch.py run` 이 게이트
번호를 `qa-batch-gate-job` 에 따로 적고 `last-job` 이 그것만 읽는다.
출력을 `grep` 으로 좁히면 `잡 #<번호> 이 큐에 있다` 줄이 사라진다.

⚠️ **로그는 `rcm logs <N>` 이 준 그대로 넘겨라 — 본문의 `FAIL:` 을 손으로 지우지 마라**
(경위 G42). 판정은 `::rcm::summary::` 요약 줄이 한다: 그 줄이 있으면 그 줄이 정본이고,
본문에 `ALL GREEN` 이 있어도 요약이 초록이 아니면 거부다. 요약 줄이 없는 옛 로그만 마크 스캔으로
간다. `gate_batch.py run` 의 스트림 로그에는 이 줄이 없다. 그 로그는 `qa_case.py` 가
«게이트 통과»·실패 표지로 판정한다. 결과 분류는 gate-summary 가 rcm 결과 JSON 으로 한다. `--no-wait` 로 냈으면 **그 자리에서** `rcm wait --job <N>` 을 백그라운드로 걸고(대기를 안 걸면 이미 죽은
잡을 «돌고 있다» 고 보고하게 된다), 끝나면 그 잡의 `rcm logs <N>` 출력을 그대로 `build/gate.log` 에 둔다.
`--no-wait` 로 낸 게이트는 기록이 full 이 되지 않고 요약도 unknown(not_waited)으로 남는다. 표지 케이스는 요약이 있으면
그것이 정본이라 `set-gate GREEN` 이 거부한다. 그래서 봉인할 게이트는 처음부터 기다리는 `gate_batch.py run` 으로 낸다.
⚠️ **옵션 없는 `gate_batch.py run` 도 rcm 결과의 state 가 `succeeded` 라는 말만 믿지 않는다.** `failures[]` 에 이름이 하나라도 있으면 요약 status 는 `unknown`(유형 `succeeded_with_failures`)이 되고, qa 갈래는 종료코드 0 으로 끝난 `remote_ci.sh` 라도 `gate_batch.py` 가 1 로 끝낸다. 게이트 기록(`qa-batch-gate-job`)도 full 이 아닌 표지로 남아 봉인에 못 쓴다. 그 이름의 실패를 고친 뒤 같은 sha 로 다시 낸다.
이미 `--no-wait` 로 냈으면 기다리는 run 으로 다시 낸다.

⚠️ **`rcm 배포 연결 자기검증 … FAIL` 로 빨간 게이트는 flake 다 — 같은 sha 로 한 번 재제출한다.**
`release_driver.sh selftest: all green` 바로 다음 줄에 이 문구가 찍히면 `pipefail`+`grep -q` 조합의
간헐 실패지 이 묶음의 수정 탓이 아니다(경위 G45).
두 번 연속 같은 자리에서 나면 그때는 사람에게 올린다.

⚠️ **로그 파일 없이 게이트를 돌리지 마라.** `set-gate GREEN --log` 는 그 파일이 **실재하는지** 보고 그 안에서
통과 표시(`ALL GREEN` · `게이트 통과`)를 찾는다 — 초록을 자기신고로 못 만들게 하는 장치다.
`remote_ci.sh` 는 자기 출력을 **레포 밖 mktemp** 에 넣고 통과 표시는 stdout 으로만 찍으므로,
그 출력을 파일로 받지 않으면 증거가 애초에 안 생긴다. `gate_batch.py run` 이 화면과 `build/gate.log` 에 같이
쓰고(`set -o pipefail` 처럼 게이트의 종료코드를 그대로 돌려준다), `build/` 는 gitignore 라 작업 트리를 안 더럽힌다.

요약 줄의 status 가 **green** 일 때만 §봉인 절(`references/execution-contract.md`)의 형태로
`set-gate GREEN --log build/gate.log --summary build/gate-summary.json` 을 부른다. 이어서 `set-phase <case> B4 pass` 를
찍는다(`references/worker-lifecycle.md` 3단계 끝에서 채운 셋이 여기서 검사된다). **red** 면 그 묶음만 3 으로 되돌리고
`failed_checks` 와 `fail_excerpt` 로 원인을 본다. 그 둘로 모자라면 로그는 손일 에이전트가 읽고(`references/delegation.md`) 오케스트레이터는 보고만
읽어 그 파일 경로를 3단계 지시서에 붙인다. 요약이 `failure_list_complete: false` 면 그 둘이 전부가 아니니 아래
«첫 실패에서 멈춘 빨강» 을 먼저 따른다. infra·submit_error·cancelled·timeout 은 원장을 건드리지 않고 같은 sha 로
다시 낸다. stale 이면 지금 HEAD 를 push 한 뒤 다시 낸다. unknown 이면 로그를 본다.
표지 케이스는 그 트리 git 디렉터리의 게이트 기록(`qa-batch-gate-job`, 없으면 `rcm-last-job` 과 로그의 «게이트 통과
(… @ <sha> · scope=full)» 줄)이 지금 HEAD 의 full 게이트일 때만 초록을 받는다. 기록에 묶지 못한 초록을 받아야 하는
사정이면 `--unbound-why '<사유>'` 가 필요하고 그 사유가 증거에 남는다. 원장 폴더 밖 추적 파일에 커밋하지 않은 변경이
있으면 거부한다. 표지 케이스는 그 트리에 `build/gate-summary.json` 이 있으면 `--summary` 를 안 줘도 그것을 정본으로 읽는다.
다음 넷이 다 맞을 때만 받는다: 요약이 green 이다 · 검사한 sha 가 HEAD 다 · 잡 번호가 그 트리 기록과 같다 · `--log` 가
요약이 말하는 원본 로그다. 요약의 status 가 green 이 아니면 기록과 상관없이 거부한다. 기록이 `qa-batch-gate-job` 인데
요약이 없으면 그 기록에 묶지 않는다. 그때도 위의 `--unbound-why` 가 필요하다. 로그 안 rcm 결과 JSON 이 다른 sha 나
다른 잡을 말하거나 state 가 succeeded 가 아니어도 거부한다. B4 통과에는 지금 수정 회차의 수정 후 캡처가 필요하다.
표지 케이스는 그 캡처 가운데 지금 수정 내용 지문과 같은 것이 있어야 한다. 캡처를 건 뒤 같은 묶음의 다른 케이스 수정으로
커밋이 생기면 지문이 바뀌니 다시 찍는다. dev 머지만 섞였으면 지문이 같다. 그 트리가 케이스 브랜치에 서 있지 않으면
`set-gate GREEN` 과 B4 통과를 거부한다.

⚠️ **원장에 박히는 로그 경로는 `--log` 가 아니다**(경위 G22). `set-gate` 가 그 로그를
**케이스마다 고유한 자리로 복사한 뒤** 그 사본을 기록한다:

```
build/evidence/<case-id>/gate-01.log   ← 첫 게이트
build/evidence/<case-id>/gate-02.log   ← dev 머지 뒤 재게이트 …
```

`--log` 는 「원본이 지금 어디 있나」로만 쓴다. 그래서 `build/gate.log` 를 계속 덮어써도,
묶음의 케이스 다섯이 같은 로그를 가리켜도 **증거는 서로 다른 파일**로 남는다.
⚠️ `rcm logs <N>` 으로 다시 받아도 복원이 안 된다(출력이 바이트 단위로 안 정해져 있다).
**기록하는 순간 사본을 뜨는 것**이 유일한 방어다.
⚠️ 그 사본도 `build/` 라 gitignore 다 — 워크트리를 지우기 전에 §5.5(`references/evidence-contract.md`)로 회수한다.

⚠️ **게이트를 내기 전에 원장 스크립트 판을 맞춘다**(경위 G13). 묶음 워크트리는
계획 시점의 base 에서 잘리므로, 그 사이 원장 스크립트가 자랐으면 `set-gate` 가 **엉뚱한 불변식 이름**으로
죽어 원인이 안 보인다. `setup_worktree.sh` 가 base 를 fetch 하고 자른 sha 를 찍지만, 회차가 길어지면
다시 벌어진다. 그래서 `gate_batch.py run` 이 게이트를 부르기 전에 그 트리의 `qa_case.py` 를 오케스트레이터
트리의 것과 대조하고, 다르면 게이트를 부르지 않고 1 로 끝난다. 그때는 `git -C <그 묶음 워크트리> merge --no-edit
origin/dev` 뒤 다시 낸다. 판정은 `qab`(오케스트레이터 트리의 래퍼)로 부를 때만 성립한다 — 묶음 워크트리 자신의
`gate_batch.py` 로 부르면 같은 트리끼리라 거부한다. 손으로 미리 볼 때는 `qc_match "<묶음 워크트리>"` 다.
`qc_match … || echo` 처럼 경고만 찍고 게이트를 이어 붙이지 마라 — 판이 달라도 게이트가 그대로 돈다.

⚠️ **빨강을 원장에 찍는 순서** — `set-gate RED` 는 B4=pass 인 상태에선 거부된다(`I-2`). `set-phase <case> B4 wip` 을 먼저 하고 찍어라. 그리고 RED 는 뒤 단계를
무효화한다(`_invalidate_after`) — **인프라 실패에 찍으면
멀쩡한 B5·B6 가 날아간다.** 표지 케이스는 `set-phase B4 wip` 과 `set-gate RED` 가 수정 회차를 올린다. 그래서 다시
B4 를 통과하려면 새 수정 후 캡처와 새 게이트가 필요하다. 인프라 실패에 RED 를 찍으면 그 비용까지 붙는다.

#### 인프라 실패는 게이트 빨강이 아니다

| 관측 | 무엇인가 | 처방 |
|---|---|---|
| tree 모드 스냅샷·blob 만료(큐에 오래 밀렸다) | **인프라** | 원장을 건드리지 마라. 커밋·푸시 후 **full** 로 다시 낸다(full 은 서버가 clone 해서 blob 과 무관하다) |
| `tool_missing`(fvm·gitleaks) · 큐 paused · 네트워크·토큰 | **인프라** | 재제출. 계속 나면 사람에게 보고 |
| 잡이 스텝 안에서 실패했고 로그에 실패한 검사가 찍혀 있다 | **게이트 빨강** | 3 으로 되돌린다 |

라우터가 이 둘을 섞으면 멀쩡한 수정을 다시 고치러 보낸다. **요약 줄의 status 를 먼저 본다**(red 는 실패한 스텝
이름이 있는 경우, infra 는 이름이 없거나 local_ci.sh 가 이름을 대지 않는 종료코드 3·5·129·130·131·141·143 인 경우이고,
잡을 잃은 경우도 infra 다). 어느 테스트가 빨간지 모르면 `scripts/remote_ci.sh --test`
(전체 실패 목록) — 로컬에서 디렉토리를 좁혀 가며 찾지 마라.

#### 첫 실패에서 멈춘 빨강 — 수정 파동 전에 `--test`

full 게이트의 flutter test 는 기본이 묶음 실행이라 멈추지 않는다(doc 40 PR-6). `--smoke` 나 묶음을 끈 full 은 첫 실패에서
멈춘다(doc 40 PR-5). 그런 판이면 게이트 요약에 `failure_list_complete: false` 와
`test_fail_fast: true` 가 실리고, `gate_batch.py run` 의 출력에 «실패 목록이 전체가 아니다» 안내가 붙는다(근거는 로그의
`::local_ci::test::partial` 줄이다). 이때 `failed_checks` 와 `fail_excerpt` 는 중단 전에 관측된 실패일 뿐이다. 동시 실행이라
어느 실패가 먼저 잡히는지는 판마다 다르고, flaky 테스트 하나가 진짜 실패를 가릴 수도 있다. 첫 실패는 표본으로 다룬다.

그래서 요약이 `failure_list_complete: false` 인 red 면, 그 묶음을 3 으로 되돌려 수정 파동을 열기 전에 그 묶음 워크트리에서
`scripts/remote_ci.sh --test` 를 한 번 내고 전체 실패 목록을 받는다(오케스트레이터가 내고 출력은 위 `brief.py ci` 꼴로 파일에 받는다. 목록이 길면 그
파일 경로를 로그 읽기 손일에게 준다 — `references/delegation.md`). 묶음 담당에게 넘기는 수정 지시는 그 목록으로 쓴다.
실패가 한 파일에 몰려 있고 이번 수정이 그 파일의 명백한 국소 회귀라면 예외로 두고 바로 3 으로 되돌린다. `--test` 잡은
`rcm-last-job` 만 덮고 `qa-batch-gate-job`(봉인에 쓰는 기록)은 건드리지 않는다. 다만 게이트가 아니므로 그 초록으로
봉인하지 않는다. 고친 뒤에는 다시 `gate_batch.py run` 으로 full 게이트를 낸다.

### 4.5) 기기 검증 — 임시 통합 브랜치로 **빌드 1회**

```bash
source .claude/skills/qa-batch/scripts/env.sh   # 블록마다 — 셸 상태는 호출 사이에 안 남는다
# ⚠️ **`--base` 를 0b 와 같은 값으로 주라.** 기본값이 `origin/dev` 라, 0b 를 다른 base 로 세운
#    회차는 무대만 조용히 `origin/dev` 위에 선다 — 빌드 1회가 엉뚱한 바탕을 검증한다(경위 run C).
qabsh verify_stage.sh create --branches <b1,b2,...> --base <0b 와 같은 base> \
      [--name qa-batch/verify-<날짜>]
# 성공하면 stdout 은 무대 워크트리 절대경로 한 줄뿐
```

무대 git 디렉터리에 `qa-batch-stage.json`(브랜치 끝·base·무대 HEAD)이 남는다. B5 표와 수정 후 캡처를 걸 때
`--stage <무대 경로>` 를 붙이면 그 값이 증거에 복사된다. 표지 없는 옛 케이스는 기록만 한다. 표지 케이스는 무대가 구운 그
케이스 브랜치 끝으로 수정 내용 지문을 적고 무대에 그 브랜치가 없으면 거부한다. 무대를 구운 뒤 브랜치가 움직여 지문이
달라졌으면 경고가 나오고 그 표와 캡처로는 B4·B5 를 통과하지 못한다. 무대 빌드로 본 표와 캡처에는 `--stage` 를 꼭
붙인다. 빼면 지문이 거는 순간의 그 트리 HEAD 로 적혀, 무대를 구운 뒤 생긴 커밋까지 검증자가 본 것으로 기록된다.

dev 로 머지하지도, 게이트를 받지도, 원격에 push 하지도 않는다. **빌드를 한 번만 굽기 위한
무대**다. 통과하면 버리고, 원래 묶음 브랜치들이 각자 PR 로 간다.

- **합치다 충돌이 나면 그건 묶기가 틀린 것이다.** 부딪힌 두 브랜치는 같은 묶음이어야 했다
  (`create` 가 그 자리에서 멈추고 무대를 남겨 둔다 — 무엇이 부딪혔는지 보고 0b 로 돌아간다).
- **시뮬은 하나만.** 검증 중에는 다른 시뮬을 꺼 둔다(켜 두기만 해도 load 를 먹는다 · 경위 S-load).
- **빌드·설치·캡처·측정은 일반 에이전트에 맡긴다**(`references/delegation.md`). 지시서에 무대 경로, UDID, 케이스별로
  찍을 장면과 잴 값, 출력 폴더를 적는다. 오케스트레이터는 돌려받은 요약과 케이스마다 전후 그림 한 장으로 통과를 정한다.
- 수정이 화면 렌더 경로(위젯 트리·구독·애니메이션)를 건드린 케이스는 수정 전후 같은 조작 구간의
  `<qa-extension>.rebuildTally` 다시 그려진 수(`rebuilt`)를 비교해 기록한다 (확장 이름과 사용법은 대상 앱의 QA 문서에서 확인한다).
- 각 케이스의 **전/후 캡처**를 여기서 모은다. 「전」은 1단계 진단 카드에서 이미 찍혔으니 재활용한다.
  표지 케이스는 B4 통과 뒤 «전» 증거를 새로 걸면 `--late-before-why '<사유>'` 가 필요하다.
- 통과 못 한 케이스는 **그 묶음만** 3 으로. 워크트리가 살아 있으니 브랜치를 새로 딸 일이 없다.

무대는 다 쓰면 지운다(`kind=verify` 라 브랜치까지 같이 간다 — `references/evidence-contract.md` 정리 절):

```bash
source .claude/skills/qa-batch/scripts/env.sh   # 블록마다 — 셸 상태는 호출 사이에 안 남는다
qabsh verify_stage.sh destroy --name <이름>
```

### B5) 격리 검증 — `qa-defect-verify` 를 그대로

절차는 `qa-defect-verify`(B5) 가 갖고 있다. 이 라우터가 챙기는 것은 셋뿐이다:

1. **검증자 ≥2 · 자평 금지.** 검증자를 **한 명씩 직렬로** 스폰한다.
   교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 둔다: 한 명은 정의대로 Sonnet, 다른 한 명은 Agent 호출에 `model: "opus"` 를 넘긴다.
   검증자 종류는 `qa-defect-verify` §2 를 따른다 — «기기 직접» 행이 없으면 `subagent_type: qa-evidence-judge`, 있으면 `runtime-qa-verifier` 다.
   새 케이스의 1라운드에는 첫 기기 검증자와 한 메시지에 2라운드 정독 검증자(`isolated-adversarial-verifier`) 2명도 띄운다(경위 S-parallel).
   함께 띄우지 않는 때와 원장에 적는 순서는 `qa-defect-verify` §3 «정독을 1라운드와 함께 시작한다» 를 따른다.
   앞 검증자의 결과를 다음 검증자에게 보여주지 마라.

   **검증 정책 표지 케이스의 1라운드 종료(HIGH 0건 · MEDIUM 3건 이하).** 함께 띄운 정독 짝의 표를
   2라운드가 아니라 1라운드에 건다. 표마다 `--lane device|read` 와 `--model sonnet|opus` 를 붙이고, 네 명의 결과를 합쳐
   `set-verify --round 1 --mode device` 를 한 번 적는다. HIGH 0 · MEDIUM 3건 이하 · 핵심 판정 만장일치면 그 라운드로 B5 를 마친다.
   마무리 정리에서 MEDIUM 은 모두 고치고 게이트만 다시 초록으로 만든다(검증은 다시 돌리지 않는다). HIGH 가 하나라도 있거나
   MEDIUM 이 4건 이상이면 지금처럼 다음 라운드로 간다. 짝 하나라도 한 모델로만 채워졌거나 모델·갈래를 적지 않은 표가 있으면
   1라운드로 마치지 않는다. 절차는 `qa-defect-verify` §3 «1라운드 종료», 정본은 `.claude/agents/isolated-adversarial-verifier.md`
   «QA 결함 루프 1라운드 종료» 다.

   **HIGH 를 고친 뒤의 재라운드.** 기기 판정 Sonnet 1명(앞 HIGH 가 닫혔나 · 같은 요구의 다른 입력 · 수정이 바꾼
   동작)과 수정 diff 만 읽는 Opus 정독 1명으로 돈다. 같은 기능의 같은 증상이 닫힌 뒤 다시 들어온 기능(`set-recur`)은 기기 판정을 2명으로
   되돌린다. 절차는 `qa-defect-verify` §3 «HIGH 를 고친 뒤의 재라운드», 정본은 같은 파일 «QA 결함 루프 재라운드» 다.

   **조작은 검증자보다 먼저, 한 번만 한다.** 그 빌드에 든 케이스 전부의 시나리오를
   `qa-defect-verify` §1-b 대로 YAML 로 옮기고 `scripts/qa/sim_drive.py` 로 한 번씩 돌린 뒤에 검증자를 띄운다.
   러너는 Antigravity(`gemini-3.8-flash-high`) → 한도·실패면 Sonnet high 순서다. 검증자는 그 증거 묶음을 판정하고,
   앱을 지웠다 다시 설치하는 일은 «기기 직접» 행이 있는 검증자 사이에서만 한다. 원장의 `--mode` 는 `device` 그대로다
   — 그 라운드의 실빌드 증거를 판정했기 때문이다. 추가 조작 요청은 `qa-defect-verify` §2 를 따른다.
   **조작 레인으로 돈 행은 검증자가 캡처·로그로 판정만 하고 다시 조작하지 않는다**.
   조작 레인이 이미 돈 행을 검증자가 다시 몰면 같은 조작에 비용을 두 번 쓴다.
   증거가 모자라거나 수정 전 빌드로 찍힌 것 같으면 직접 몰지 말고 `extra_drive` 로 요청한다.

   ⚠️ **기기 상태 스냅샷을 전/후로 찍게 한다**(경위 G44). 검증자는 시작 전에
   `xcrun simctl ui <UDID> content_size` 와 `appearance` 를 읽어 보고에 적고, 축을 건드렸으면
   끝에 **그 값 그대로** 되돌린 뒤 다시 읽어 적는다. **검증자 사이에는** 손일 에이전트가 앱을 다시 설치하고
   두 값을 읽어, 지시서에 적힌 기준값(라운드를 시작할 때 오케스트레이터가 읽어 둔 값)과 다르면 되돌린 뒤 다시 읽어 보고한다
   (`references/delegation.md`). 오케스트레이터는 두 값을 한 번 더 읽고 설치한 산출물의 커밋을 맞춰 본 뒤
   다음 검증자를 띄운다. 쓰는 명령:

   ```bash
   xcrun simctl ui <UDID> content_size; xcrun simctl ui <UDID> appearance
   ```

2. **한 라운드에 그 빌드에 든 케이스 전부를 돈다.** 케이스마다 라운드를 새로 굽지 않는다 —
   기기가 단일 레인이라 그렇게 하면 케이스 수만큼 시간이 곱해진다. 정독도 같다.
   **한꺼번에 도는 정독 검증자는 2명(짝 하나)까지**이고, 그 짝이 이번 빌드에 든 새 케이스 전부를 본다. 나눠 맡기려면 앞 짝이 끝난 뒤에 다음 짝을 띄운다. 어느 묶음에서 HIGH 가 나오면 그 짝이 돌아온 뒤에,
   HIGH 가 없는 묶음의 1·2라운드 표와 `set-verify` 를 먼저 다 적고 그 묶음을 3 으로 되돌린다. 되돌리는 묶음의 케이스는 HIGH 0 이어도
   1라운드만 적는다. 다시 고치면 수정 내용 지문이 바뀌어 2라운드 표가 무효가 되고 라운드 번호만 하나 쓴다. 그 케이스의 정독은 고친 코드로 다시 띄운다. 판정만 케이스별로 기록한다:
   ```bash
   qcw "$WT" --file "$LEDGER" add-evidence <case> --kind verifier --round N \
     --verifier-id <검증자 id> --core yes|no|unsure --note "<판정 요지>" [--stage <무대 경로>]
   # 표지 케이스의 표는 수정을 커밋한 뒤 그 묶음 워크트리의 스크립트로 건다. 다른 브랜치의 트리면 거부한다.
   qcw "$WT" --file "$LEDGER" set-verify <case> --round N --mode device|code_capture --high <n> \
     [--medium <n>] [--low <n>] [--found-by verifier=<n>,codex=<n>] \
     --defer "low: <무엇이 남았나>" --defer "low: <또 하나>"     # 개수와 1:1
   # 표지 케이스: 넘어온 열린 지적은 개수에 그대로 세고 `--seen DEF<n>`
   # 새 케이스: --mode 필수 · B5 라운드마다 격리 검증자 증거 2명(codex 제외)을 먼저 건다 · 라운드 1 은 device
   #   · 고친 뒤 라운드도 device · 표지(verify_rule) 없는 케이스만 3라운드에 못 채우면 verify-close 나 park.
   #   표지 케이스는 3라운드 HIGH 면 ack-analysis 뒤 4라운드, 4라운드 HIGH 면 사용자 보고(qa-defect-verify §4-a).
   #   Codex 가 숨은 HIGH 를 찾으면 다음 라운드 전에 `set-verify <case> --round N --amend --high <n> --found-by …,codex=<n>`
   #   (미뤄 둔 MEDIUM·LOW 가운데 하나를 올렸으면 줄인 수와 `--promote <DEF id>` 를 같이 준다).
   # 옛 케이스: --mode 를 빼면 예전 형태 그대로다(qa-defect-verify §3·§4).
   ```
3. **수렴은 HIGH 기준.** 옛 케이스는 HIGH 0 인 라운드가 2연속이면 통과다. 새 케이스는 라운드마다 격리 검증자
   2명(codex 표 제외)으로 마지막 라운드 HIGH 0 · B5 2라운드 이상 · 고친 뒤 기기 라운드면 통과하고, 표지가 없는 새 케이스는 3라운드에
   못 채우면 `verify-close` 나 `park` 다(`qa-defect-verify` §4). HIGH 의 정의와 표지가 없는 케이스의 «고치는 것은 HIGH 뿐» 은
   `.claude/agents/isolated-adversarial-verifier.md` «심각도와 고치는 범위의 정본» 을 따른다. 표지 케이스는 그 정본의
   «라운드·종료·마무리 정리» 절을 따른다. MEDIUM·LOW 는 streak 을 깨지 않되
   **원장에 남고 6 의 보고서가 그대로 싣는다** — 안 실으면 이 완화는 검사를 끈 것이다.
   HIGH 가 나오면 그 묶음만 3 으로 되돌린다. 그 묶음의 다른 케이스는 회차가 그대로여도 재수정 커밋 뒤에는 수정 후 캡처를
   다시 찍고 새 라운드를 돌아야 B5 를 통과한다. 원장이 칠 명령을 낸다. 사람이 verify-close·verify-override 로 판단한
   라운드면 표 대조만 그 판단이 대신한다.
   다만 재수정 커밋이 바꾼 파일이 모두 화면과 무관하면 `set-phase <case> B5 pass` 가 앞 판정을
   이어받고 원장 `b5_carries` 에 바뀐 경로와 판정(`non_render`)을 남긴다. 판정은 개발 루프의 `dlp.py --carry-p3` 와 같은
   `scripts/render_paths.py` 이고, 화면 파일·`assets/`·`*.rois.json` 이 하나라도 섞이면 지금처럼 새 라운드다(`qa-defect-verify` §4 «B5 이어받기»).
   이어받은 경로 목록은 6 의 보고서에 싣는다.

   검증 정책 표지(`verify_rule`, 2026-11-02) 케이스는 3라운드에 못 채웠을 때 `verify-close` 나 `park` 로 바로 가지 않는다.
   3라운드에도 HIGH 면 격리 에이전트(Opus high 한 명)의 원인 분석을 `ack-analysis` 로 적어야 4라운드가 열리고, 4라운드에도 HIGH 면
   사용자에게 보고한 뒤 답에 따라 `verify-close`·`park`·`verify-override` 로 잇는다. B5 를 통과한 뒤에는 머지 전에 마지막
   라운드의 MEDIUM·LOW 를 `add-triage` 로 마무리 정리하고, 고친 항목이 있으면 그 묶음의 게이트를 다시 초록으로 만든다.
   규칙의 정본은 `.claude/agents/isolated-adversarial-verifier.md` «라운드·종료·마무리 정리» 이고 절차는
   `qa-defect-verify` §4-a·§5 다.

   ⚠️ **개수만 적으면 안 된다.** `--medium/--low` 를 쓰면서 `--defer` 를 안 주면 `I-11` 이
   **6단계에서** B6 를 막는다(「LOW 3건 중 0건만 원장에 적혀 있다」). `--defer` 는 개수와
   severity 별로 **1:1** 이어야 하고, 라운드가 지난 뒤 생각나면
   `add-finding <case> --severity low --note "…"` 로 뒤늦게 적는다(라운드는 역행이 안 된다).
   표지 케이스는 `set-verify` 가 적는 그 자리에서 거부한다.

   ⚠️ **다음 라운드에 개수를 0 으로 적어 빠져나가지 마라.** 표지 케이스는 원장이 라운드마다 개수와
   «넘어온 열린 지적 + 새 `--defer`» 를 맞춰 이 문을 닫았다. 앞 라운드 지적이 남았으면 개수에 그대로 세고
   `--seen DEF<n>` 을 준다. 같은 메모를 `--defer` 로 다시 적으면 거부된다. 사라진 지적은 다음 라운드를 적기 전에
   `resolve-finding <case> DEF<n> --kind fixed|withdrawn|escalated --ref … --why …` 로 닫는다(withdrawn 은
   철회를 판단한 검증자 `--by` 도 준다).
   표지 없는 옛 케이스는 `I-11` 이 **마지막 라운드**만 보므로 그게 구조적으로 뚫린 문이다. 앞 라운드에서 본
   MEDIUM·LOW 가 아직 남아 있으면 **마지막 라운드에도 같은 개수와 같은 메모를 다시 적는다.** 고쳤으면 그때 0 이
   되는 것이고, 안 고쳤는데 0 으로 적는 것은 증발이다.

### 5) 머지 — 묶음마다 PR

`order` 순서대로. 앞 묶음이 dev 에 들어가면 뒤 묶음은 **dev 를 머지하고 게이트를 다시 받는다**
(`depends_on` 이 있는 것은 반드시). PR 은 `/pr` 스킬로 — draft 로 열고 초록인 sha 에서만 ready.

⚠️ **dev 를 머지했으면 봉인을 다시 찍어라.** HEAD 가 바뀌면 `source_digest` 가 달라지고,
6단계의 `set-phase B6 pass` 가 「게이트 초록 이후 코드가 바뀌었다 — B4 부터 다시」로 죽는다.
재게이트가 초록이면 그 자리에서 `set-gate <case> GREEN --log build/gate.log` 를 **다시** 부른다
(그게 새 지문을 박는 유일한 자리다).
표지 케이스가 B5 를 통과한 뒤면 이 재봉인은 수정 내용 지문이 B5 봉인과 같을 때만 받고 `reseals` 에 남긴다. 지문은
`merge-base HEAD origin/dev` 부터의 맥락 줄 없는 diff 본문을 sha256 한 값이다. 그래서 dev 가 수정 hunk 옆 줄만 바꾼
머지는 받는다. 머지하며 수정 줄 자체가 바뀌었거나 공백만이라도 달라졌으면 «수정 내용이 B5 검증 뒤에 바뀌었다. B4 부터
다시 해야 한다» 로 거부된다. 그때는 `set-phase <case> B4 wip` 뒤 B4·B5 를 다시 돈다. 봉인 뒤 바뀐 파일이 모두 화면과 무관하면
(시험·문서·로직 층만) 거부하지 않고 B5 판정을 이어받아 재봉인한다(`reseals` 의 `carried` 와 `b5_carries`).
검증 정책 표지 케이스가 마무리 정리에서 고쳤으면 비교 기준은 B5 봉인이 아니라 마지막 마무리 정리 봉인(`triage_seals`)이다.

**게이트가 초록이면 그 자리에서 `order` 순서대로 머지한다.** 라우터는 초록인 sha 에서 PR 을 ready 로 바꾸고
바로 머지한다 — 「머지하면 된다」를 적어 두고 기다리는 것은 진척이 아니다. 그리고 머지가 끝나면 AGENTS.md 의
«dev 머지 직후 규칙» 대로 **「Firebase App Distribution 으로 dev 배포할까요?」를 한 번 묻는다**
(임의로 생략하지도, 묻지 않고 실행하지도 않는다).
