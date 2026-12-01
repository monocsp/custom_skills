# 묶음 담당 워커와 1·2·3단계

qa-batch 라우터(`SKILL.md`)에서 옮긴 절이다. 1 진단을 시작하기 전에 읽는다. 2 결정과 3 수정도 이 문서를 따른다.
문장은 나누기 전 SKILL.md 의 것을 그대로 옮겼다. 다른 문서로 간 절을 가리키는 자리에만 파일 경로를 붙였다.
이 문서의 «경위 G36» 같은 표지는 `references/incidents.md` 의 항목 이름이다. 규칙을 바꾸거나 지우기 전에 그 항목을 먼저 읽는다.
이 문서에서 `qa_case.py` 는 `python3 .claude/skills/qa-defect-loop/scripts/qa_case.py` 이고, `qab/` 는 `.claude/skills/qa-batch/scripts/` 다.

### Orca 수명 — 묶음 담당(1·3단계)은 **Orca worker** 다

인프로세스 `Agent` 가 아니라 Orca worker 로 띄운다. **인프로세스 에이전트는 워크트리를 배정받고도 셸이
메인 레포에 선다** — 3단계는 **파일을 고치는** 단계라 상대경로 하나로 남의 트리를 밟는다(2026-09-19 두
방식 실측 · 경위 S0919-orca). Orca worker 는 셸이 배정 워크트리에 서고, `ask`/`reply` 차단 대기와
Task/Dispatch 수명 회계(`outcome` · release · `reclaimable`)를 갖는다. 대신 토큰을 알려 주지 않는다(↓).

**워크트리는 여전히 `setup_worktree.sh` 가 만든다.** Orca 의 `--worktree new-top-level` 을 쓰지
마라 — gitignore 된 `config/dev.secrets.json`·`figma-sync/.env`·`scripts/qa/.venv` 와 소유 장부를
그 스크립트가 챙긴다. Orca 에는 **이미 있는 그 워크트리**를 `branch:` 로 가리킨다(실측 확인).

**Run 만들기·워커 띄우기·기다리기·ack·회수(collect)·정리(release)·정산(settle)은 `qab orca_batch.py` 로만 한다.**
앞의 넷을 손으로 치던 동안 회차마다
같은 자리에서 사고가 났다(경위 G36 · G37 · G40 · S1001-inbox). 래퍼는 id 의 접두(`run_`·`ctx_`·`delivery_`)를
보고, 아니면 orca 를 부르지 않고 1 로 끝난다.

| 하위 명령 | 받는 것 | 내는 것(stdout) | 판정 |
|---|---|---|---|
| `run-create --objective "<목표>"` | 회차 목표 | run id 한 줄(`run_…`) | 응답의 `result.run.id`(옛 판은 `result.runId`)만 읽는다. 최상위 `id` 는 요청 UUID 라 대신 쓰지 않는다 |
| `worker-start --run --spec-file --branch --title` + `--role diagnose\|fix` 또는 `--model --effort` | spec **파일** · 묶음 브랜치 · 역할 | dispatch id 한 줄(`ctx_…`) | spec 머리(워크트리·묶음·케이스·단계)에 자리표시자 `<…>` 가 남았거나, 워크트리가 절대경로·그 브랜치의 맨 위가 아니거나, 오케스트레이터 트리면 넘기지 않는다. 응답의 `result.dispatchId`(`ctx_` — 최상위 `id` 를 dispatch id 로 읽지 않는다)·같은 Run·**실제로 뜬 모델·effort** 를 대조한다. 실패해도 이 호출 안에서는 **다시 띄우지 않는다**. 같은 명령을 다시 치는 것까지 막지는 않으니 오케스트레이터가 다시 치지 않는다. dispatch id 가 찍혔으면 `worker-show` 로 워커가 떴는지 먼저 보고 영수증의 `failedStage`·`residualResources` 와 함께 사람에게 올린다. 영수증의 worktree 효과가 spec 의 워크트리와 realpath 로 다르면 거부한다. roles.json 과 다른 값은 `--experiment <라벨>` 이 있어야 한다. 역할과 spec 의 «단계» 가 갈리면 띄우지 않는다 |
| `worker-count --run --expect <묶음 수>` | 묶음 수 | 떠 있는 워커 수 | `terminalState=active` 인 행이 묶음 수와 다르면 1. 0 이면 «하나도 안 떴다» |
| `wait --run [--interval 60] [--max-minutes 25] [--event-line]` | Run | 새 사건 목록 · `--event-line` 이면 사건마다 한 줄 | ↓ «기다리기» |
| `ack --run --delivery <delivery_…>` | 처리한 배달 | 그 배달 id | 지금 걸린 배달이 아니거나 그 안에 아직 안 본 메시지가 있으면 거부한다 |
| `json` | orca 출력(stdin) | 응답 JSON 하나 | keepalive 줄을 걷는다. 래퍼 밖에서 손으로 친 `worker-show` 등을 읽을 때 |
| `status --run [--json]` | Run | dispatch 별 한 줄(단계·상태·heartbeat·HEAD·수집·release) | 상태 파일과 worker-list 를 합쳐 보인다 |
| `collect --run --dispatch --out <회차 폴더> [--pack <pack>] [--stage diagnose\|fix] [--limit <행>] [--max-pages <쪽>]` | 끝난 dispatch | 요약(검증 판정·settled·다음 명령) | worker-show·transcript(커서 끝까지)·worker_done·결과 JSON 을 가려서 `<회차>/orca-collect/<dispatch>/<번호>/` 에 남긴다(덮지 않는다). transcript 는 먼저 `--source transcript` 로 `--max-pages` 쪽까지 읽고 못 얻으면(`transcript_required` 등) `--source auto` 로 처음부터 한 번 더 읽는다. 한 쪽은 Orca 가 50행으로 자르므로 `--limit` 을 50 위로 올려도 더 읽히지 않는다. 끝까지 못 읽었으면(쪽 상한에서 멈춤·커서 반복·다음 쪽 표시 없이 꽉 찬 쪽·둘 다 못 읽음 등) 그 사유를 회수 기록에 남기고 1(`transcript_incomplete`)이다. worker-show 가 실패해도 사유만 남기고 이어 간다. 결과 JSON 이 있으면 `worker_result.py validate` 를 부르고, 거부되면 1 이다. 회수 자리가 묶음 워크트리 안이면 거부한다 |
| `release --run --dispatch [--accept-incomplete --why '<사유>']` | collect 한 dispatch | release 결과 | collect 기록이 없거나 마지막 collect 가 워커가 끝나기 전이었으면 `not_collected` 로 1. 마지막 collect 가 transcript 를 끝까지 못 읽었으면 `--accept-incomplete --why '<사유>'` 없이는 `not_collected` 로 1 이다. 그 탈출구에 사유가 없거나 비었으면 2. `already_released`·`retained`·`release_pending` 은 0 이고 `release_unknown` 만 실패(1)다 |
| `settle --run [--json]` | Run | 미정산 목록 | active·reclaimable·release_pending·release_unknown·미수집이 남았거나 대상이 0건이면 1 |
| `audit snapshot\|check …` | 묶음 워크트리 | 위반·경고 목록 | 1단계 뒤 `wt_clean`, 3단계 전후 `outside_snapshot`·`outside_unchanged` 가 부른다(↓). 위반이거나, 스냅샷이 없어 «밖이 그대로다» 를 증명하지 못하면 1 |

래퍼는 Run 마다 상태 파일(`~/.cache/qa-batch/orca/<run_id>.json`)에 그 Run 에 띄운 dispatch → 브랜치·
워크트리와 이미 본 메시지 id 를 남긴다 — 셸 상태가 Bash 호출 사이에 안 남아서다. 원장이 아니라서 지워도
회차 기록은 안 잃는다(지우면 다음 `wait` 가 지난 메시지까지 한 번 더 낸다). Monitor 로 건 wait 와 포그라운드
worker-start·ack·collect 가 같이 써도 `<run>.json.lock` 락 안에서 최신 파일을 다시 읽어 병합 저장한다. collect 의
회수 기록(경로·sha256)과 release 결과도 여기 남는다. 지우면 release 가 collect 를 다시 요구한다.

```bash
source .claude/skills/qa-batch/scripts/env.sh   # 블록마다 — 셸 상태는 호출 사이에 안 남는다

# ① 회차마다 Run 하나. 이 Run 이 코디네이터(=이 세션)의 받은편지함이다.
#    ⚠️ stdout 의 run id 를 적어 둬라 — 뒤의 모든 --run 과 정산(`qab orca_batch.py settle --run …`)이
#       그걸 쓴다. settle 은 대상이 0건이면 1 로 멈춘다. 회차 매니페스트에도
#       `qab run_manifest.py run-id --round-dir <회차> --run-id <run_…>` 로 붙인다.
qab orca_batch.py run-create --objective "QA 일괄 수정 — <오늘> <묶음 M개>"

# ② 묶음마다 하나씩, **기다리기 전에 전부** 띄운다(독립 파동).
#    ⚠️ spec 은 손으로 쓰지 않는다. 묶음마다 pack 과 spec 을 context_pack.py 가 파일로 만든다 — heredoc 을
#       Bash 명령 안에 펼치면 ci_guard 가 그 산문의 테스트 실행 문장을 «명령» 으로 읽고 **Bash 호출 전체**를
#       거부하는데(경위 G37), 둘 다 파일로 쓰므로 그 일이 없다.
qab context_pack.py pack --stage diagnose --batch <브랜치> --round-dir <회차> --ledger "$LEDGER" \
  --plan <배치 계획 JSON> --manifest <회차>/run-manifest.json --out <회차>/packs/<묶음>-diagnose.json
#    pack 은 회차 기록인 --out 과 워커가 읽는 사본인 묶음 워크트리의 build/qa-batch/pack-<stage>.json 에 같은 바이트로 쓰인다.
#    워커가 그 사본을 읽는 동안에는 pack 을 다시 만들지 않는다. 바꿔야 하면 --replace-copy 를 준다.
qab context_pack.py spec --stage diagnose --batch <브랜치> --pack <그 pack> --worktree <워크트리> \
  --cases <id,…> --device <UDID|없음> --out <회차>/spec-<묶음>.md
qab orca_batch.py worker-start --run <run_…> \
  --spec-file <회차>/spec-<묶음>.md --branch <그 묶음 브랜치> \
  --title "<묶음> 1단계 진단" --role diagnose \
  --save <회차>/orca-worker-<묶음>.json        # 영수증 원문(선택) · --role diagnose = roles.json 의 diagnose 값

# ②-확인. 묶음을 다 띄운 **직후**, 떠 있는 워커 수가 묶음 수와 같은지 본다(0 이면 안 떴다).
qab orca_batch.py worker-count --run <run_…> --expect <묶음 수>
```

spec 본보기(`context_pack.py spec` 이 내는 꼴). 머리 다섯 줄(워크트리·묶음·케이스·단계·기기)에 `<…>` 가 하나라도
남으면 `worker-start` 가 거부한다:

```text
너는 QA 일괄 수정의 묶음 담당이다. 역할 정의 <절대경로>/.claude/agents/qa-batch-fixer.md 를 먼저 읽고 그대로 따른다.
워크트리 : <절대경로>
묶음     : <브랜치>
케이스   : <case id 목록>
단계     : 1(진단만 — 코드를 고치지 않고, 로컬에서 flutter test·analyze·custom_lint·빌드도 돌리지 않는다. 실행이 필요하면 ask 로 요청한다)
기기     : <UDID · 이 순번에만 쓴다>
읽을 것: <절대경로>/build/qa-batch/pack-diagnose.json
끝낼 때: <절대경로>/build/qa-batch/result-diagnose.json, 스키마 v1
```

spec 에 SKILL.md 를 읽으라는 말을 넣지 않는다. 워커는 정의와 pack 만 읽는다. spec 이 가리키는 pack 은 워크트리 안 사본이다.
pack 의 `abs_path` 와 `result.schema_file` 이 가리키는 회차 폴더의 신고 캡처 같은 입력은 워크트리 밖이어도 읽기만 한다.
이것이 qa-batch-fixer 불변 행동의 유일한 예외다. 워크트리 줄은 필수다 — 에이전트 정의의
1번 불변행동이 이 값을 요구하고, `--worktree branch:…` 는 orca 에만 가고 **worker 는 못 본다**(빼면 worker 가 첫 줄에서
`ask` 로 서거나, 안 물으면 상대경로를 쓴다). 3단계는 `--stage fix` 가 단계 줄을 «3(수정 …)» 으로 쓰고, 기기를 배분 못
받았으면 `--device 없음` 이 기기 줄을 «기기 미배분 — 못 찍음» 으로 쓴다.

#### 기다리기 — `wait --event-line` 하나를 Monitor 로

```bash
source .claude/skills/qa-batch/scripts/env.sh
# Monitor 도구로 건다(시간 제한은 --max-minutes 보다 길고 30분 이하 — 기본 25분 < 30분).
# 사건마다 «사건 <종류> <묶음id> <키=값 …> 로그=<경로>» 한 줄이 나오고, 그 한 줄이 알림 본문으로 온다.
# 출력 파일이나 로그를 따로 읽지 않는다 — 판단에 필요한 값(묶음·dispatch·메시지 id·배달 id)이 줄에 있다.
qab orca_batch.py wait --run <run_…> --event-line
```

사건 줄의 종류: `질문` · `완료` · `실패` · `시간초과` · `무응답` · `커밋` · `상태` · `미확인배달` · `연락끊김` · `알수없음` · `오류`.
질문이 둘 겹치면 줄도 둘이다. 처음 보는 워커 상태 어휘나 메시지 유형은 조용히 넘기지 않고 `알수없음` 으로 나온다.
줄 끝의 `로그=` 는 사건 원문을 덧붙이는 파일(`<상태 자리>/<run>.events.log`)이다. **로그는 다음 셋일 때만 연다**: ① 질문 본문에 «잘림: 전체 N자» 가
붙었을 때 ② `사건 알수없음` 이라 줄만으로 판단이 서지 않을 때(원문으로 판단하고, 그래도 서지 않으면 사람에게 올린다) ③ `사건 오류` 의 사유가 한 줄로 모자랄 때.
그 밖의 사건은 줄에 든 값(묶음·dispatch·메시지 id·배달 id·결과·HEAD)만으로 처리한다.
처리한 뒤에는 같은 명령으로 Monitor 를 다시 건다(`wait` 는 한 번 보고하면 끝난다).
**줄 없이 끝났거나 30분 만료로 끝난 Monitor 는 `status` 를 확인하고 다시 건다**(`qab orca_batch.py status --run <run_…>`). 사건은 줄을 낸 뒤에 «봤다» 고 저장하므로
출력이 끊긴 사건은 다음 `wait` 이 같은 사건을 다시 낸다 — 두 번 나오는 쪽이 사라지는 쪽보다 낫다. 어떤 길로 끝나도(잘못된 run id · 옵션 거부 · 상태 락 · orca 호출 실패)
`사건 오류 - 종료코드=N 사유=…` 한 줄이 나온다.

**같은 사건이 다시 나올 때(중복 처리 표)** — 출력이 끊기면 다음 `wait` 이 같은 사건을 다시 낸다. 사건 종류마다 «같은 사건» 의 기준이 다르다:

| 사건 줄 | 같은 사건의 기준 | 같은 사건이면 |
|---|---|---|
| `질문`·`완료`·`실패`(메시지가 있는 것. 메시지가 든 `알수없음` 도 같다) | 같은 메시지 id(`메시지=`) | 다시 처리하지 않는다. 이미 사람에게 올린 질문은 다시 올리지 않는다. 같은 `d=` 라도 메시지 id 가 다르면 새 사건이다 |
| `상태`·`무응답`(상태 줄인 `알수없음`·`실패` 도 같다) | 같은 `d=` + 같은 `이전=`→`현재=` 상태 | 다시 처리하지 않는다. 같은 워커의 메시지 `실패` 줄을 이미 처리했으면 상태 `실패` 줄은 기록만 한다 |
| `커밋` | 같은 `d=` + 같은 `sha=` | 다시 처리하지 않는다 |
| `미확인배달`·`시간초과`·`오류`·`연락끊김` | 중복으로 보지 않는다 | 매번 그 종류의 행동을 한다: 미확인배달은 처리했으면 `ack`(아니면 먼저 처리), 시간초과는 같은 명령을 다시 걸기, 오류는 `status` 를 확인하고 다시 걸기(반복되면 사람에게), 연락끊김은 재시작하지 말고 사람에게 |


| 사건 줄 | 할 일 |
|---|---|
| `사건 질문` | 사람에게 올릴 것이면 올리고, 답은 `orca orchestration reply --id <메시지 id>` 로 준다. 질문 줄이 둘이면 둘 다 처리한다. 답한 것은 원장에 `add-block` + `resolve-block` 으로도 남긴다. 처리한 뒤 줄의 `배달=` 을 `ack` 한다 |
| `사건 완료` | `release` 전에 결과를 회수한다(아래 worker_done) — `collect` 출력의 settled·결과 status·차단 건수를 읽고 확인한 뒤에만 `release` 한다. 회수를 마치면 줄의 `배달=` 을 `ack` 한다 |
| `사건 실패` | 워커가 실패로 끝났다. 회수해서 원인을 보고 이어 갈지 사람에게 올린다. 같은 워커의 실패가 메시지 줄과 상태 줄로 함께 오면 한 번만 회수·보고한다 |
| `사건 시간초과` | 실패가 아니라 체크포인트다. 같은 명령으로 다시 건다. 세 번째부터는 줄의 `다음(nextAction)=` 을 그대로 따른다 |
| `사건 무응답` | 워커가 응답하지 않는다. exited 같은 적극적 증거가 있을 때만 움직이고, 재시작은 사람에게 올린다. 일이 끝난 워커의 exited 는 무응답이 아니다 |
| `사건 커밋`·`사건 상태` | `worker_done` 이 이미 왔거나 아직 일하는 중이면 기록만 한다. **`worker_done` 없이** 상태가 끝남으로 바뀌었거나 커밋만 왔으면 완료로 단정하지 말고 `collect` 의 settled 사유와 그 워크트리 `git log` 로 판단한다 |
| `사건 미확인배달` | 처리했으면 `ack`, 아니면 먼저 처리한다(종료코드 4) |
| `사건 연락끊김` | Orca 연락이 끊겼다. 워커가 죽은 것이 아니니 재시작하지 말고 사람에게 알린다 |
| `사건 알수없음` | 처음 보는 상태·메시지 유형이다. 줄의 `로그=` 원문을 열어 판단하고, 판단이 서지 않으면 사람에게 올린다 |
| `사건 오류` | `wait` 가 줄 없이 끝날 뻔했다(종료코드·사유가 줄에 있다). `status` 를 확인하고 같은 명령으로 다시 건다. 같은 오류가 반복되면 사람에게 알린다 |

질문을 사람에게 올리고 답을 기다리는 동안(사람 판단을 기다리는 `실패`·`알수없음` 줄도 같다): 올린 직후 그 줄의 `배달=` 을 `ack` 하고 **바로 같은 `wait` 를 다시 건다**(안 하면 다음 `wait` 이 같은 배달을 `미확인배달` 로 되풀이해 곧바로 끝난다). 답은 사람에게서 받았을 때 `orca orchestration reply --id <메시지 id>` 로 따로 한다. 답을 기다리는 일이 다른 사건 처리를 막지 않는다.

`wait` 는 60초마다 넷을 같이 본다. **check** 로 배달을 받되 heartbeat 만 든 배달은 스스로 ack 하고,
**inbox** 에서 이 Run 앞으로 온 질문·완료를 따로 찾는다(check 가 질문을 한 번도 안 보여 준 회차가 있다 · 경위 S1001-inbox).
**worker-list** 로 상태 변화를, **그 묶음 워크트리의 HEAD** 로 새 커밋을 본다.
⚠️ **`check --wait` 를 손으로 루프에 넣지 마라** — keepalive 줄이 섞이고, heartbeat 가 대기를 깨우고,
ack 전까지 같은 배달이 재생돼 순식간에 수십 바퀴가 돈다(경위 G36).
`--event-line` 이 없는 `wait` 도 같은 판정을 쓴다. **처음 보는 worker-list 행**이 실패·무응답·모르는 상태이면(정상 상태의 첫 행은 기준만 잡는다) 그 행도 사건으로 나오고, 일이 끝난 워커의 liveness `exited` 는 무응답이 아니다. 또 `wait` 는 **사건을 출력하고 flush 한 뒤에** «봤다» 고 저장한다(예전에는 저장이 먼저였다). 출력이 끊기면 저장하지 않으므로 다음 `wait` 이 같은 사건을 다시 낸다 — 위 «같은 사건이 다시 나올 때» 표대로 거른다.

| 종료코드 | 뜻 | 다음 |
|---|---|---|
| 0 | 새 사건(질문·완료·상태 변화·커밋)을 냈다 | 처리한다. 사건이 든 배달(줄의 `배달=`)은 처리한 뒤 `ack` |
| 3 | `--max-minutes` 동안 새 사건 없음 | **실패가 아니라 체크포인트다.** 같은 명령을 다시 부른다. 세 번 이어지면 `wait` 가 `worker-list --include-remote` 의 `projection.nextAction` 을 같이 낸다(`--event-line` 이면 시간초과 줄의 `다음(nextAction)="…"` — 줄바꿈만 이스케이프하고 공백은 그대로, 한 칸 300자를 넘으면 «잘림: 전체 N자» 와 함께 자르며 전문은 `로그=`) |
| 4 | 이미 보고한 배달이 아직 ack 안 됐다 | 처리했으면 `ack` 부터. 안 하면 다음 `wait` 도 바로 4 로 끝난다 |
| 1 | orca 호출이 연달아 실패했다 | 연락이 끊긴 것은 워커가 죽은 것이 아니다 — 재시작하지 말고 사람에게 알린다 |

사건마다:

- **question** — `orca orchestration reply --id <msg_…> --body "<답>" --json` 으로 답한다(`--event-line` 이면 사건 줄의
  `메시지=` 가 `--id` 다). 답한 것도 원장에 `add-block` + `resolve-block` 으로 남긴다(↓ 2단계).
- **worker_done** — ⚠️ **끝났는지는 `check` 하나로 판단하지 마라**(경위 G40). `wait` 가 그 dispatch 의
  worker-list 상태와 그 워크트리 HEAD 를 같이 찍는다 — 약속한 커밋이 실제로 있는지 본다. 그다음
  `qab orca_batch.py collect --run <run_…> --dispatch <ctx_…> --out <회차 폴더>` 로 회수한다. collect 는 transcript 를
  가려 저장하고 요약(검증 판정·settled·다음 명령)만 낸다. transcript 전문을 문맥에 읽지 않는다.
- **상태 변화·커밋만 있고 worker_done 이 없다** — 위 표의 `사건 커밋`·`사건 상태` 규칙과 같다: 완료로 단정하지 않고 collect 의 settled 사유와 그 워크트리 `git log` 로 판단한다. `worker_done` 이 이미 왔으면 그 사건 하나로 처리하고 상태·커밋 줄은 기록만 한다.

⚠️ **release 는 collect 뒤에만 된다. 스크립트가 강제한다**(collect 기록이 없거나 마지막 collect 가 워커가 끝나기
전이었거나 transcript 를 끝까지 못 읽었으면 `not_collected` · 경위 S0923-harvest). release 하면 터미널이 닫혀 워커의 최종 보고(무엇을 고쳤나 · 뮤테이션
결과 · 돌린 테스트)를 **영영 못 본다.** 회수의 첫 자리는 결과 JSON 이다. 그 워크트리에
`build/qa-batch/result-<stage>.json` 이 있으면 collect 가 `worker_result.py validate` 를 부르고, 통과한 사본을 회수 폴더의
`validated/` 에 남긴다. 검증이 거부하면 collect 가 1 로 끝난다. 그때는 release 하지 말고 거부 사유를 `reply` 로 그 워커에게
돌려준다. transcript 는 결과 JSON 과 어긋나 보일 때만 읽는다.

collect 는 먼저 `--source transcript` 로 읽고 못 얻으면(`transcript_required` 등) `--source auto` 로 처음부터 한 번 더 읽는다.
회수 기록에 요청한 source·받은 source·transcript 오류가 남는다. 전사본 한 쪽은 Orca 가 50행으로 자른다. 그래서 더 읽으려면
`--limit` 이 아니라 `--max-pages` 를 올린다. auto 로 받은 살아 있는 터미널 출력은 예외다. 한 번에 최대 2000줄까지 오므로
그때는 `--limit` 을 올린다. collect 의 «다음» 줄이 어느 쪽을 올릴지 알려 준다.

collect 가 `transcript_incomplete` 로 1 이면 transcript 끝에 있는 최종 보고가 빠졌을 수 있다. 회수 기록은 남지만 release 가
막힌다. 먼저 쪽 수를 올려 다시 회수한다:

```bash
qab orca_batch.py collect --run <run_…> --dispatch <ctx_…> --out <회차 폴더> --max-pages <더 큰 수>
```

그래도 못 읽으면 사람이 확인하고 사유를 적어 release 한다. 워커가 일찍 죽어 세션이 없을 때, 살아 있는 터미널 출력이 최근
줄만 올 때, transcript·auto 둘 다 실패할 때가 그렇다. 사유는 release 기록에 남는다:

```bash
qab orca_batch.py release --run <run_…> --dispatch <ctx_…> --accept-incomplete --why '<무엇을 확인했고 왜 이대로 정리하나>'
```

탈출구는 워커가 끝난 뒤의 collect 시도 기록이 있어야 쓸 수 있다. 사유가 없거나 비었으면 2 로 거부한다.

```bash
qab orca_batch.py collect --run <run_…> --dispatch <ctx_…> --out <회차 폴더> --pack <그 묶음의 pack>   # 가려 저장 · 요약만
qab orca_batch.py release --run <run_…> --dispatch <ctx_…>                 # collect 뒤에만
qab orca_batch.py ack --run <run_…> --delivery <delivery_…>                # 그 배달을 다 처리한 뒤에
```

`--pack` 에는 회차 원본과 워커 사본 가운데 어느 쪽을 줘도 된다. 두 파일은 바이트가 같다.

손으로 터미널을 읽어야 할 때만: `orca terminal read --handle …` 은 **없는 플래그**다(경위 G41). 맞는 형태는
`orca terminal read --terminal <handle> --limit 400 --json` 이고 핸들은 `terminal list` 가 준다.

⚠️ **워커는 `--role diagnose|fix` 로 띄운다.** 모델·effort 정본은 roles.json 이다(지금 진단 `claude-opus-5-5`·`high`, 수정 `claude-opus-5-5`·`xhigh`).
다른 값으로 띄우려면 `--experiment <라벨>` 이 있어야 하고 dispatch 기록에 원래 값(override_of)이 남는다.
2026-09-20 에 사용자가 `claude-opus-5`·`max` 로 정했고, 2026-09-23 에 사용자 결정으로 `claude-opus-5-5`·`xhigh` 로 바꿨다.
2026-11-23 사용자 «Dev process와 동일하게 effort 맞춰» 로 진단(1)만 개발 루프의 계획 담당과 같은 `high` 로 내렸다. 진단은 원인과 수정
계획을 내는 판단 일이고 코드를 고치지 않는다. 수정(3)은 구현 담당과 같은 `xhigh` 그대로다.
회귀 테스트 작성은 두 루프가 같은 에이전트(`xhigh`, 2026-11-25 사용자 결정으로 `max` 에서 내림)를 써서 이미 같다. 오케스트레이터도 2026-11-23 사용자 «내리자» 로 `max` 에서 개발 루프와 같은 `xhigh` 가 됐다(세션 설정이 정한다). 정의 파일은 하나라 frontmatter 는 인프로세스로 뜰 때를
위해 수정 값에 맞추고(roles.json `inprocess_fallback`), Orca 워커는 `--role` 이 roles.json 값으로 띄운다. 진단을 인프로세스로 띄워야 하면
Agent 호출에 `effort: "high"` 를 준다(호출 인자가 정의를 이긴다).
수정 단계의 묶음 담당이 하는 일은 **실제 수정**이다 — 여기서 아끼면 3단계 diff 가 틀리고, 그 값은
게이트 M회와 B5 검증 라운드로 몇 배가 되어 돌아온다. 그래도 max 는 아니다. effort 문서
(https://platform.claude.com/docs/en/build-with-claude/effort)가 xhigh 를 「30분 넘게 도는 에이전트·코딩
작업」용으로, max 를 「토큰 지출에 제약이 없는 최대 성능」으로 나누고, Claude Code 문서는 max 가 수익이
체감하고 과하게 생각하는 경향이 있다고 적는다. xhigh 에서 파일을 건너뛰거나 재확인을 빼먹는 게 보이면
그때 max 로 올린다. 모델을 버전 id 로 박아 두면 opus 별칭이 새 모델로 넘어가도 워커는 옛 모델에 남는다 —
2026-09-23 에 opus 별칭은 이미 5.5 를 가리키는데 이 플래그만 5 에 박혀 있었다(캐시 읽기 단가가 5.5 는
100만 토큰당 $0.20, 5 는 $0.50). 값의 정본은 `roles.json` 이다. 바꿀 때는 roles.json, 에이전트 frontmatter, 단계 표를 같이 고치고(호출 인자로 effort 를 주는 역할은 `call_sites` 에 적은 호출 자리까지) `qab verify_roles.py` 로
맞는지 본다. 값 변경은 측정과 사용자 승인 뒤의 일이다.
0a 선스캔은 2026-09-20 에 `sonnet`·`high` 로 올렸고 2026-10-01 사용자 결정으로 `max` 가 됐다 — 선스캔이 내는 `files` 가 **묶음 경계를
정하므로** 거기서 빗나가면 서로를 밟는 묶음이 짜인다. 2026-11-25 «Claude 설정 결정 3차» T2 로 `xhigh` 로 내렸고, 내린 뒤 빗나감이
늘었는지는 `qab prescan_audit.py report` 로 max 시절 기준선과 비교한다. 2026-11-27 사용자 결정 «나머지 다 옮길 수 있도록 하자» 로 `high` 로
한 번 더 내렸고, 비교는 같은 도구로 한다.

⚠️ **두 자리가 서로를 안 덮는다는 걸 알아 둬라.**
- `.claude/agents/qa-batch-fixer.md` 의 `model`·`effort` 는 **인프로세스 `Agent` 로 뜰 때만** 걸린다.
- Orca worker 는 평범한 Claude 터미널이라 그 frontmatter 를 **안 본다** — `--role`(roles.json) 또는 위 두 플래그가 전부다.
- `--effort` 는 `--model` 없이 못 쓴다(빼면 조용히 기본값으로 돈다).
- Orca worker 가 그 안에서 인프로세스 `Agent` 로 띄우는 `regression-test-author` 는 **정의의 값**(`opus`·`xhigh`)으로
  돈다 — 서브에이전트는 세 단계 아래까지 다시 서브에이전트를 띄울 수 있다(Claude Code 서브에이전트 문서).
- ⚠️ **인프로세스 서브에이전트의 effort 는 이렇게 정해진다.** `Agent` 툴 호출에 `effort` 인자를 주면 그 값으로 돈다.
  정의에 `effort:` 가 있어도 호출 인자가 이긴다(2026-11-22 실측: 정의가 `max` 인 `isolated-adversarial-verifier` 를
  호출 인자 low·medium·high·xhigh·max 로 40회 띄웠고, transcript 의 effort 가 40회 모두 호출 인자와 같았다. model 도
  호출 인자가 우선이라고 `isolated-adversarial-verifier.md` 가 적는다). 호출 인자가 없으면 정의의 값으로 돌고(기준값
  261010: 정의가 high 인 korean-writer 가 max 세션 아래에서 high 로 돌았다), 둘 다 없으면 띄운 세션의 effort 를
  그대로 물려받는다.
  `~/.claude/settings.json` 의 `effortLevel`·`modelSettings` 는 **메인 세션** 값을 정할 뿐 서브에이전트에 직접 걸리지
  않는다(2026-09-23 transcript 실측: 정의에 effort 가 없는 92건이 전부 부모 값과 같았고, 모델을 바꿔 띄워도
  마찬가지였다). 호출 인자는 2026-10-14 에 따로 쟀다. Opus max 세션에서 `model: "sonnet"`·`effort: "high"` 로 띄운
  general-purpose 의 기록 effort 가 high 였다. 예전에 이 자리에 「settings 가 서브에이전트 effort 를 덮는다」고
  적었는데, 그때 `model: opus` 만 준 서브에이전트가 medium 으로 돈 건 Fable·medium 부모에게서 물려받은 것이었다.
  그래서 이 스킬은 정의가 있는 에이전트는 값을 **정의에 박아** 띄우는 세션이 무엇이든 안 흔들리게 하고, 정의가 없는
  일반 에이전트는 호출 인자로 준다(`references/delegation.md`). 예외는 정의가 있어도 자리에 따라 값을 달리 써야 할 때다.
  지금은 넷이다. 하나는 수용조건 대조 검증자(3단계 «3b. 대조 검토»)이고, 호출 인자 `model: "opus"`, `effort: "high"` 로 띄운다(2026-11-22 사용자 결정 «A안» 으로 effort 를 정했고 2026-11-27 스모크 테스트 결정으로 Opus high).
  이 값의 정본은 `roles.json` 의 `ac_verifier`(`effort_via: call`)이고, `verify_roles.py` 의 calls 대조가 스킬·에이전트 문서에서
  호출 자리를 찾아 값이 같은지, 파일마다 자리 수가 `call_sites` 에 적은 수와 같은지 본다.
  다른 하나는 서버 탓 반증 검증자다(2026-11-25 사용자 결정). 0-pre 접수의 B1 분류가 서버 값이 쟁점이라 `server-api-smoke-probe` 로
  서버 탓을 가를 때 그 스킬의 «6. 반증받는다» 가 렌즈마다 1명씩 띄우고, 같은 방식으로 호출 인자 effort 를 준다. 값과 호출 자리는
  `roles.json` 의 `server_refute_verifier` 가 정본이라 여기에는 적지 않고, 같은 calls 대조가 그 자리를 본다.
  넷째는 B5 3라운드 원인 분석 한 명이다. 정의 모델 대신 Opus high 로 띄운다(2026-11-27 스모크 테스트 결정, 정본 `isolated-adversarial-verifier.md` «라운드·종료»).
  셋째는 교차 검증 짝(같은 대상을 격리 검증자 두 명 이상이 보는 자리)의 Opus 쪽이다. 교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 둔다: 한 명 이상을 호출 인자 `model: "opus"` 로
  띄운다(2026-11-27 사용자 결정, 정본 `isolated-adversarial-verifier.md` «정족수와 Codex», 기계 대조는 `verify_roles.py` mix).
  수용조건 대조 검증자는 2026-11-27 D1 로 모델까지 호출 인자로 덮는다(Opus high · roles.json `model_via: call`).

⚠️ **정산을 빠뜨리지 마라.** 받은 `worker_done` 마다 **재사용·`worker-retain`·`worker-release`
중 하나**를 ack 전에 정하고, 회차를 닫기 전에 다음이 0 으로 끝나야 한다:

```bash
qab orca_batch.py settle --run <run_…>   # 0 이어야 닫는다(active·reclaimable·release_pending·release_unknown·미수집이면 1)
```

⚠️ **빈 결과·타임아웃은 실패가 아니라 체크포인트다.** 세 번 연속 비면 `worker-list
--include-remote` 로 훑고 각 행의 `projection.nextAction` 그대로 따른다(`wait` 가 세 번째 빈 대기에 같이
낸다 — `--event-line` 이면 시간초과 줄의 `다음(nextAction)="…"`, 300자를 넘으면 잘림 표시와 함께 로그에 전문). 「멈춘 것 같다」로 `worker-stop`·재시작 하지 마라 — `exited` 같은 **적극적 증거**가 있을 때만 움직인다.

⚠️ **세션이 바뀌면 Orca 수정 워커가 끊긴 회차가 있다**(경위 S1125-session). 2026-11-25 회차 261124 에서 계정 프로필이 바뀌는 세션 전환마다 Orca 수정 워커가 끊겼다 — 세 번 연속이었다(사용량 한도로 종료 1회 · 코디네이터 세션 전환과 같은 시각 종료 1회 · 시작 직후 «Enter to confirm» 확인 창에서 멈춘 뒤 종료 1회). 오케스트레이터 세션이 바뀌면 `orca orchestration run-use --id <run_…>` 으로 코디네이터를 다시 붙여야 `wait` 가 산다(안 붙이면 `check` 가 «no coordinator» 로 실패한다). 같은 일이 두 번 나면 같은 역할 정의(`qa-batch-fixer`)를 인프로세스 `Agent` 로 띄운다. 워크트리 절대경로만 쓰게 지시하고 단계마다 작게 커밋하게 한다(인프로세스 에이전트는 셸이 메인 레포에 서므로 상대경로가 남의 트리를 밟는다 — 이 절 첫머리와 경위 S0919-orca). 인프로세스 에이전트는 세션이 바뀌어도 `SendMessage` 로 이어진다.

⚠️ **토큰은 Orca 가 안 알려준다.** 회차 비용은 Claude Code 기록(`~/.claude/projects`)으로 잰다(`references/evidence-contract.md` «사용량»).

⚠️⚠️ **`subagent_type` 의 도구 제한이 여기엔 안 걸린다.** 인프로세스일 땐
`.claude/agents/qa-batch-fixer.md` 의 `tools:` 줄이 도구를 깎아 줬지만, Orca worker 는 **평범한
Claude 터미널이라 전부 갖는다.** 그래서 1단계의 「코드를 고치지 않는다」가 **프롬프트 약속으로만**
남는다 — spec 에 금지를 글자로 박고, 1단계가 끝나면 **오케스트레이터가 실제로 확인한다**:

```bash
source .claude/skills/qa-batch/scripts/env.sh
wt_clean "<그 묶음 워크트리 절대경로>"     # 1단계 뒤 — HEAD 는 base 그대로, 바뀐 것은 이 묶음 케이스 폴더 안뿐, 원장은 base 그대로
```

⚠️ **`git -C "$WT" status --porcelain` 을 손으로 치지 마라.** `$WT` 는 **블록을 건너면 비어 있고**
(셸 상태가 안 남는다), `git -C ""` 는 오류가 아니라 **현재 트리**를 본다 — 오케스트레이터 트리가
깨끗하면 그대로 초록이라 가드가 통째로 꺼진다(경위 H1). `wt_clean` 은 빈 값을 거부하고 이 묶음 케이스 폴더
(`docs/renew-guide/qa-cases/<case>/`, `docs/designs/handoff/qa-cases/<case>/`)만 예외로 둔다 — 진단 산출물을 안 빼면
**정상 산출물이 「코드를 고쳤다」로 오판**돼 1단계가 무한 반복된다(경위 M11). `qa-cases/` 전체를 빼면 원장 수정까지
통과한다. base 는 장부에서, 케이스는 원장의 set-branch 에서 끌어오므로 0b 의 set-branch 를 빠뜨리면 2 로 멈춘다.

위반(1)이면 그 묶음은 1단계를 다시 한다(그 변경을 3단계 산출로 인정하지 마라 — 사람 결정을
건너뛴 수정이다). 이건 규칙이 아니라 **잃어버린 강제**를 메우는 자리다.

### 1) 진단 — `qa-batch-fixer` 를 묶음 수만큼 병렬로

**묶음 담당은 Orca worker 로 띄운다**(인프로세스 `Agent` 가 아니다 — 위 §Orca 수명 참조).
⚠️ **1단계 워커는 로컬에서 테스트·분석·빌드를 돌리지 않는다**(2026-10-18 사용자 지시 «진단단계에서 그렇게 하지
않도록 스킬까지 수정해서 머지해놔»). 파일 하나짜리 `flutter test`·Dart MCP 의 테스트·분석 도구·`flutter build`·`flutter run`
이 다 든다. 그 회차에 워커 7개가 원인을 실증한다며 각자 위젯 테스트 탐침을 돌려 기계 부하가 30 까지 올랐다. 지시서의
단계 줄(`context_pack.py` 의 `STAGE_LINE`)과 `qa-batch-fixer.md` 의 불변 행동이 같은 금지를 적는다. 실행해 봐야 가려지는
원인은 워커가 테스트 파일 경로와 기대 결과를 «rcm 으로 확인 필요» 로 적거나 `ask` 로 요청하고, 오케스트레이터가
`rcm run test-narrow -f paths='<테스트 파일>'` 로 돌려 그 결과를 `reply` 로 돌려준다. 실증은 3단계의 RED 확인에서 한 번
더 된다. 이 금지는 약속이라 코드가 막지 않는다 — 1단계 회수 때 결과 JSON 과 보고에 로컬 실행이 적혀 있으면 사람에게 알린다.
이 단계는 **코드를 고치지 않는다.** 돌려받는 것은
원인(파일:라인) · 수정 계획 · ⛔ 목록 · 그리고 선스캔이 틀렸으면 §1-1 형식의 정정이다.
정정이 오면 `plan_batches.py` 를 다시 돌려 묶음이 갈라지는지 본다 — 파일이 겹치는데 다른 묶음에
있으면 3단계에서 서로를 밟는다.

#### 진단 산출은 «카드 한 장» 이다 (사용자 지정 형식 2026-09-17)

케이스마다 아래 모양으로 낸다. **왼쪽은 시뮬·에뮬에서 직접 재현한 캡처**이고, 설명이 필요한 자리에
번호 상자를 얹는다. 오른쪽은 그 번호를 받아 「서버가 뭘 주고 앱이 뭘 정하는가」를 가른다.

| 행 | 담는 것 |
|---|---|
| 고장 난 사용자 결과 | 사용자가 무엇을 했을 때 무엇이 보여야 하는데 무엇이 보였나. 코드 이름이 아니라 화면에 보이는 말로 한 줄 |
| 서버가 주는 것 | 계약상 서버 책임인 값·문구·플래그. 없으면 「앱이 전부 정한다」 |
| 앱이 정하는 것 | 앱이 가공·제한·판정하는 부분. 캡처의 번호 상자와 ①② 로 잇는다 |
| 실측 | 서버 이슈면 **응답 JSON 원문**, 화면 이슈면 **잰 값**(폭·높이·좌표·색). 표본 수를 같이 적는다 |
| 재현 | 기기·빌드·계정·절차. **여기서 찍은 것이 6단계의 「전」이 된다** — 다시 안 찍는다 |
| 왜 이렇게 됐나 | 커밋·계약 이력. 「그때는 맞았는데 지금은 아니다」를 근거로 |
| **결정** | 사람이 골라야 하는 것. **기본값을 병기한다.** 답이 이미 코드·스펙에 있으면 여기 올리지 않는다 |
| 코드 | `파일:라인` |
| 반영 계획 | 무엇을 어떻게 바꾸고 **어떤 회귀 테스트로 잠그는지**까지 |
| 책임 층 | [층 판단표](../../../../docs/renew-guide/layer-decision-table.md)의 층 이름 하나(ui · cubit · repository · provider · core). 서버 탓이면 «서버». 그 층을 고른 근거 `파일:라인` |
| 그 층에서 빨개질 테스트 | 판단표 «테스트에서 빨개질 것» 열에 맞춘 테스트 파일과 단언 한 줄. ui 면 사용자에게 보이는 결과를 보는 위젯 테스트다 |
| 다른 화면 영향 | 같은 cubit·repository·위젯을 쓰는 다른 화면. 없으면 «없음» 과 그 근거(grep 결과) |

⚠️ **「결정」 행이 곧 2단계의 ⛔ 다.** 여기 안 적은 것은 3단계에서 에이전트가 혼자 정하게 되고,
그건 Explicit user request contract 위반이다.

⚠️ **이 카드 때문에 1단계가 기기를 쓴다** — 완전 병렬이 아니다. 대신 전/후 쌍의 「전」이 여기서
생겨서, 「고친 빌드 하나로는 전을 못 찍는다」가 해소된다.

#### 기기는 에이전트가 못 잡는다 — 오케스트레이터가 배분한다

1단계가 기기를 쓰므로 **이 단계는 완전 병렬이 아니다.** 에이전트 M개가 각자 시뮬을 띄우면
①동시 빌드로 기계가 마비되거나 ②같은 UDID 를 밟아 **남의 설치 위에 찍은 가짜 캡처**가 나온다.
그 캡처는 6단계의 「전」으로 그대로 재활용되므로 거짓이 보고서까지 간다.

그래서 이렇게 나눈다 — **읽기(코드 정독·원인 추적)는 병렬, 기기(빌드·설치·캡처)는 직렬.**
오케스트레이터가 UDID 하나를 정해 **한 번에 한 묶음에만** 넘기고, 넘길 때 그 사실을 프롬프트에
적는다(`기기: <UDID> · 이 순번에만 쓴다`). 배분받지 않은 에이전트는 기기 명령을 쓰지 않는다.
`qa-batch-fixer` 의 금지 목록이 이걸 받는다.

기기가 없으면 여기까지 오기 전에 0단계에서 멈춘다(`references/execution-contract.md` §0 preflight). 배분은 **한 번에 한 묶음**이고,
묶음 수보다 기기가 적어도 된다 — 줄을 세운다.

#### 브랜치 이름의 대소문자 — `plan_batches.py` 가 낸 것을 그대로 쓴다

⚠️ **손으로 고치지 마라.** `setup_worktree.sh` 의 `suffix_of()` 는 접미사를 **소문자화**하므로,
브랜치에 대문자를 넣으면 브랜치(`fix/qa-runB`)와 디렉토리(`…-runb`)가 갈린다(경위 S0918-case).
규약은 `references/batching.md` §5 의 `fix/qa-<주제>`(소문자 kebab) 하나다.
이름이 틀려 보이면 **고치지 말고 ⛔로 올려라** — 계획 JSON 을 손으로 고치는 것은 §3 위반이다.

#### 원장에 옮기는 것 — 셋이다

인자는 collect 가 검사를 통과시킨 결과 JSON 에서 옮긴다. 검사 요약의 cause(파일:라인)·cause_layer·card_path 와, 회수 폴더
`validated/` 사본의 capture_refs 가운데 annotated 의 path·src 가 아래 명령의 인자다. blocking_decisions 가운데 RESOLVED 가
아닌 것은 태그를 질문 앞에 붙여 add-block 으로 올린다.

```bash
source .claude/skills/qa-batch/scripts/env.sh   # 블록마다 — 셸 상태는 호출 사이에 안 남는다
WT="<그 묶음 워크트리 절대경로>"                # 블록마다 다시 넣는다(셸 변수는 호출을 건너면 빈다)
qcw "$WT" --file "$LEDGER" add-evidence <case> --kind cause     --note "<원인 요지>"
qcw "$WT" --file "$LEDGER" set-cause-layer <case> <층>          # 2026-10-02 뒤 new 로 만든 케이스는 필수(qa-defect-diagnose §7)
qcw "$WT" --file "$LEDGER" add-evidence <case> --kind plan      --path <case.md>
qcw "$WT" --file "$LEDGER" add-evidence <case> --kind annotated --path <표시본> --src <원본>
qcw "$WT" --file "$LEDGER" set-phase <case> B3 pass
```

⚠️ **표지 케이스(2026-11-20 뒤 접수, 원장의 `ac_trace`)는 B3 통과가 카드의 `## 기대 동작` 절을 본다.** 접두어 선언과 항목 ID 가
없거나, 형식이 틀리거나, 다른 케이스와 접두어가 겹치면 거부한다. 게이트를 돈 뒤 B4 에서 처음 막히지 않게 여기서 먼저 본다
(`.claude/skills/_shared/ac-trace.md`).

⚠️ **`annotated` 를 빠뜨리지 마라.** `I-8` 이 B3=pass 에 cause·plan·**annotated** 셋을 요구한다
— 사용자가 명시 요구한 산출물이라 원장이 직접 막는다. 진단 카드의 번호 상자가 바로 그것이고,
`annotate.py` 가 낸 표시본 경로와 **원본**(`--src`)을 같이 준다.

⚠️ **이 명령들은 «그 묶음 워크트리의» 스크립트로 부른다.** `add-evidence --path` 는
`qa_case.py` 가 **있는 트리** 기준으로 파일 실재를 본다. 오케스트레이터 트리에서 부르면
워크트리 안의 `case.md`·캡처가 «실재하지 않는다» 로 죽는다. §봉인 절(`references/execution-contract.md`)의 형태를 그대로 쓴다.

⚠️ **시나리오 저자 입력(`scenario_input.py build`)은 진단 ⛔ 를 `add-block` 하기 전에 만든다.** build 는 그 케이스에 미해소 ⛔ 가 있으면 거부한다(사람 결정이 나야 기대 결과가 정해진다는 뜻이다). 저자를 진단 회수 직후에 띄우므로(↓ «2) 결정») 순서는 위 기록(`set-phase B3 pass` 까지) → build → 저자 띄움 → 진단 ⛔ `add-block` 이다.

### 2) 결정 — 사람

⛔ 를 **한 번에 모아** 올린다. 묶음마다 따로 물으면 왕복이 도로 M번이 된다.

**모아서 올리는 자리가 [결정 페이지](../../_shared/decision-page.md) 다** — 케이스마다 그 캡처
(있으면 `annotate.py` 표시본)를 한 장씩 깔고 그 위에 질문을 핀으로 꽂아 한 페이지로 발행한다.
묶음이 여러 개라도 페이지는 **하나**다(사람이 한 번만 들어오면 되게). QID 는 `<case>-BLK1` 처럼
케이스 id 를 접두로 붙여 원장 블록과 1:1 로 맞춘다. 화면 자리가 없는 물음(우선순위·이번에 뺄까)은
둘째 묶음으로 내린다. URL 은 장식 없이 한 줄로 주고, 브라우저는 열지 않는다.
답은 `ArtifactData`(action `list`, collection `decisions`)로 읽는다 — 페이지를 낸 것은 해소가
아니고, 아래 `resolve-block` 에 원문이 들어가야 그 묶음이 3단계로 간다.

⚠️ **질문 창(AskUserQuestion)으로 나눠 묻지 않는다**(경위 S1125-ask). 사람 결정은 위 결정 페이지 하나로 모아 한 번에 올린다. 질문 창은 이 규칙을 지나칠 수 있어서 훅(`scripts/ask_question_guard.py`)이 세션의 두 번째 호출부터 막는다. 예외는 header 가 «간단 확인» 으로 시작하는 한 문항 확인(원인·수정이 이미 분명한 짧은 확인)이다. 문항이 둘 이상이면 접두가 있어도 일반 호출로 센다. 사용자 원문(2026-11-25): «스펙확정하면 아티펙트로 이미지 캡쳐해서 그걸로 나한테 한 번에 물어보는거 아니야? …» · «질문때문네 진행이 하나도 안 됐는데? 더 질문할게있어?»

⚠️ **시나리오 저자는 진단(1단계) 회수 직후에 띄워 그 `POLICY` 질문도 같은 결정 페이지에 싣는다.** 저자의 «사람에게 올릴 질문» 이 수정 단계에서 따로 나오면 사람에게 한 번 더 가야 한다. 저자 입력(`scenario_input.py build`)은 진단 카드가 원장에 걸린 뒤(B3 pass 뒤)에야 만들 수 있으므로 순서는 이렇다.

1. B3 를 원장에 기록한다(위 «원장에 옮기는 것» — `set-phase B3 pass` 까지).
2. 케이스마다 `qab scenario_input.py build …` 로 저자 입력을 만든다(명령은 «3) 수정»). build 는 미해소 ⛔ 가 있으면 거부하므로 **진단 ⛔ 를 `add-block` 하기 전에** 만든다.
3. 저자를 띄운다(`Agent(qa-scenario-author)` × 케이스 — 읽기 전용, 수정 워크트리 경로는 주지 않는다).
4. 진단 ⛔ 를 `add-block` 하고, 저자가 돌려준 «사람에게 올릴 질문» 도 `POLICY` 로 태깅(저자의 «추천(결정 아님)» 을 기본값으로 병기)해 `add-block` 한 뒤 둘을 결정 페이지 하나에 함께 올린다.
5. 답이 오면 `resolve-block` 에 원문 그대로 남기고, 저자에게 답 원문을 전달해 표를 확정하게 한다(`SendMessage` — 기본값과 반대인 답은 그 사실을 적는다). 답을 받기 전에 저자가 «기대 미정(사람 결정 대기)» 으로 둔 행이 이때 채워진다.
6. 확정한 표를 `docs/renew-guide/qa-cases/<case>/scenarios.md` 로 저장하고 `scenario_input.py check` 를 통과시킨 뒤 3단계 수정 워커를 시작한다(↓ «3) 수정»).

수정 diff 는 3단계에서야 생기므로 «시나리오는 수정 diff 를 보기 전에 쓴다» 는 계약은 그대로 지켜진다. 진단 ⛔ 도 저자의 질문도 없는 케이스는 4·5 가 없다.

⚠️ **묶음 담당이 Orca worker 라 ⛔ 는 두 길로 온다.** ①작업 도중 막히면 worker 가 `ask` 로
**차단 질문**을 던지고 답이 올 때까지 선다(실측: 도착→답→해제 11초). 그 질문은 `wait` 가
`question` 사건으로 내고(check 가 놓치면 inbox 에서 찾는다) `reply --id <msg_…>` 로 답한다. ②막히진 않지만
사람이 정해야 하는 것은 평소대로 보고에 ⛔ 로 실려 온다.

**둘 다 원장에 남긴다** — `ask` 로 끝낸 답도 `add-block` + `resolve-block` 으로 적어라.
`reply` 는 그 worker 에게만 가고 **원장에는 흔적이 없다.** 다음 회차·다음 사람이 「왜 그렇게
정했나」를 물을 자리는 원장뿐이다.
⛔ 를 세우기 전에 AGENTS.md 의 **Decision preflight** 를 돌린다 — 답이 이미 코드 주석·승인 스펙·
계약 원문에 있으면 그건 사람 결정이 아니라 구현 지시다. 각 ⛔ 에 `EXTERNAL`·`POLICY`·`RESOLVED`
를 태깅하고, `POLICY` 에는 기본값을 병기한다.

답이 오면 원문 그대로:

```bash
source .claude/skills/qa-batch/scripts/env.sh   # 블록마다 — 셸 상태는 호출 사이에 안 남는다
qc --file "$LEDGER" resolve-block <case> BLK1 --answer "<사용자 답변 원문>"
```

⛔ 이 남은 묶음만 멈춘다. **나머지는 계속 간다** — 하나 때문에 전부 서면 일괄의 뜻이 없다.

### 3) 수정 — `qa-batch-fixer` 를 다시 병렬로

#### ⚠️ 시나리오 저자는 수정 워커보다 **먼저** 띄운다 — 진단 회수 직후(2단계)에 케이스마다 `qa-scenario-author` 를 띄워 표를 확정해 둔다

`qa-defect-fix`(B4)의 규약이다 — 시나리오는 **diff 가 없을 때** 써야 구현에 안 물든다. 수정이 끝난 뒤에
띄우면 `set-phase B4` 가 `I-2`(시나리오 비었음)로 막을 때 **이미 diff 가 존재**해 계약을 지킬 수 없다(경위 G16).
이 스킬은 저자를 3단계 **시작 전에**, 진단을 회수한 직후에 띄운다(순서는 위 «2) 결정»). 그래서 3단계에 들어갈 때 저자의 표는 이미 확정돼 있고 수정 diff 는 아직 없다. 예전에는 수정 워커를 띄우는 같은 메시지에서 저자도 띄웠다. 저자의 `POLICY` 질문을 진단 ⛔ 와 같은 결정 페이지에 한 번에 싣기 위해 바꿨다(경위 S1125-ask).

- 저자에게 주는 것은 `qab scenario_input.py build --case <id> --ledger "$LEDGER" --base-sha <그 묶음 워크트리의 지금 HEAD>
  --repo <묶음 워크트리> --out <회차>/scenario-input/<id>` 가 만든 입력 폴더 하나다. 수정 워커를 띄우기 전에 만든다. 진단 ⛔ 를 `add-block` 하기 전에 만들어야 한다(미해소 ⛔ 가 있으면 build 가 거부한다 — 위 «2) 결정»).
  진단 카드가 원장 해시와 같을 때만 만들어진다. 저자 지시에는 그 폴더 경로를 주고 수정 워크트리 경로는 주지 않는다.
  수정이 든 워크트리는 금지다.
- 사람 결정이 **워커 기본값과 반대**로 났으면 그 사실을 저자에게 적어 줘라 — 안 그러면
  저자가 기본값 쪽을 「정상」으로 적어 검증이 거꾸로 선다.
- **저자는 쓰기 도구가 없다**(`.claude/agents/qa-scenario-author.md` 가 `Read, Grep, Glob` 뿐 —
  읽기 전용 계약은 옳다). 출력 경로를 줘도 파일은 안 생기고 표만 돌아온다. **라우터가 그 텍스트를
  `docs/renew-guide/qa-cases/<case>/scenarios.md` 로 저장**한 뒤 원장에 건다(경위 G39). 저장할 때 첫 줄은 build 가
  마지막 줄로 낸 표지(`<!-- scenario-input sha256=<input_digest> base=<base_sha> -->`)다. `set-scenarios` 전에
  `qab scenario_input.py check --input <폴더> --scenarios <scenarios.md>` 가 0 이어야 한다.
- **드문 엣지 제외 줄은 라우터가 원장에서 확인한다(2026-11-20 사용자 결정).** 저자는 원장을 읽지 못하므로 `제외(드묾): …` 줄을
  조건까지만 적는다. 라우터는 저장하기 전에 줄마다 `docs/renew-guide/qa-cases/` 에서 같은 유형 신고를 찾는다. 있으면 그 줄과
  찾은 케이스 id 를 저자에게 되돌려 표 행으로 쓰게 한다(라우터가 행을 직접 쓰지 않는다 — 수정 diff 를 본 쪽이 시나리오를
  쓰지 않게). 없으면 줄 끝에 `· 원장 검색 0건` 을 붙인다. 정본 = `.claude/skills/_shared/edge-scope.md`.
- 돌아온 표는 `set-scenarios --path … --input <scenario_input.py build 출력의 input.json>` 으로 원장에 건다(그 묶음
  워크트리 안 상대경로). 표지 케이스는 `--input` 이 없으면 거부된다.

```bash
# 시나리오 저자 → 수정 워커 — 순서가 계약이다(저자 표가 확정된 뒤에 수정 워커를 띄운다)
#   ⓪ B3 를 원장에 기록한다(set-phase B3 pass 까지)
#   ① qab scenario_input.py build × 케이스 N개   (저자 입력을 수정 이전 base 에 고정 — 진단 ⛔ 를 add-block 하기 전에)
#   ② Agent(qa-scenario-author) × 케이스 N개 (시나리오 — 읽기 전용, diff 안 봄)
#   ③ add-block + 결정 페이지(진단 ⛔ + 저자 질문) → 답 → resolve-block, 저자에게 답을 전달해 표 확정·저장·check
#   ④ qab orca_batch.py worker-start × 묶음 M개   (수정 — spec 의 «단계 : 3» · `--role fix`)
```


**여기도 Orca worker 다**(§Orca 수명). 각자 **자기 워크트리 안에서만** 고친다. 3단계 pack 과 spec 도 `--stage fix` 로
만든다. 묶음에 미해소 ⛔ 가 있으면 pack 이 만들어지지 않는다. 3단계 사본은 `build/qa-batch/pack-fix.json` 이라 1단계 사본과
겹치지 않는다. 1단계 collect 가 회수 폴더
(`<회차>/orca-collect/<dispatch>/<번호>/validated/`)에 남긴 `result-diagnose-<묶음>.json`(묶음 이름의 `/` 는 `-` 로
바뀐다)을 `--diagnosis-result` 로 주면 원인과 계획이 pack 에 구조로 실린다.

⚠️ **3단계는 1단계와 달리 «고치는 게 정상» 이라 `wt_clean` 을 쓸 수 없다.** 대신 **밖을 안
밟았는지**를 본다 — worker 가 전 도구를 가진 채 파일을 고치는 단계라서다(경위 M10).
시작 **전에** 스냅샷을 뜨고 끝난 뒤 대조한다:

```bash
source .claude/skills/qa-batch/scripts/env.sh
outside_snapshot "<그 묶음 워크트리 절대경로>"     # ← 3단계 **시작 전**
#   … worker 들이 돈다 …
outside_unchanged "<그 묶음 워크트리 절대경로>"    # ← 끝난 뒤. 다르면 남의 트리를 밟았다
```

`outside_unchanged` 는 안쪽도 본다. 케이스 폴더 밖의 미커밋 변경, 원장 변경, base 의 후손이 아닌 HEAD 는 위반이다. 커밋
범위가 선스캔을 벗어나면 경고만 한다. 이 대조는 그 블록에서 `QA_BATCH_PLAN=<배치 계획 JSON> outside_unchanged …` 로
부를 때만 돈다. 바깥은 남의 트리의 HEAD 이동·트리 생성과 삭제·파일 변화를 파일 이름으로 낸다. 오케스트레이터의 원장
쓰기와 같은 회차가 장부에 올린 다른 묶음 트리는 «허용» 으로 보고하고 통과한다.

⚠️ 「지금 남의 워크트리가 더러운가」로 보면 안 된다 — 다른 세션이 늘 일하고 있어 **항상 울리고**,
늘 울리는 경고는 무시당한다. 그래서 **전/후 대조**다. 다른 워크트리·메인 레포 경로는 프롬프트에서 금지한다.
회귀 테스트는 RED→GREEN + fail-open 반증까지(AGENTS.md Definition of done).

**테스트를 어디서 돌리나** — 이 기계에서 도는 것은 **파일 하나짜리** `flutter test <파일>` 뿐이다
(RED→GREEN 확인용, 약 15초). 피처 단위 이상은 오케스트레이터가 rcm 의 `test-narrow` 로 낸다
(그룹이 없어 묶음끼리 겹쳐 돈다). 워크트리 M개가 로컬에서 동시에 스위트를 돌리면 스왑으로 죽는다.

에이전트는 **커밋까지** 한다. **푸시와 게이트 제출은 오케스트레이터** — 형제 워크트리는 upstream 이
base 로 잡혀 있을 수 있어서, 손이 여럿이면 대상을 적은 push 가 base 로 바로 가는 사고가 난다(인자 없는
push 는 git 이 거부한다).

#### 결정 뒤에 새로 생긴 경계 질문은 사람에게 다시 올리지 않는다 — 추천값으로 진행하고 보고서에서 확인받는다

2단계에서 사람이 답한 **뒤에** 수정 워커나 시나리오 저자가 새로 만난 `POLICY` 경계 질문(기본값을 정할 수 있는 작은 선택)은 사람에게 다시 올리지 않는다. `ask`·질문 창·새 ⛔ 로 묻지 않고 추천값으로 진행한 뒤 아래에 모은다.

- 수정 워커: 결과 JSON 의 `notes` 에 한 줄씩 `추천값으로 정한 것: <질문> → <값> (이유 한 줄)` 로 적는다.
- 시나리오 저자: 답을 받은 뒤 새로 생긴 질문은 «사람에게 올릴 질문» 으로 다시 내지 않는다. 표의 그 행에 «추천값» 이라고 적어 확정하고 같은 줄을 표 끝에 돌려준다.
- 오케스트레이터는 이 줄들을 모아 B6 보고서의 «추천값으로 정한 것» 절에 싣는다(`references/evidence-contract.md` «6) 보고서»). 사람은 그 보고서에서 확인하고, 다르게 정하면 그 케이스를 3단계로 되돌린다.

워커에게는 pack 을 만들 때 `--override` 로 그 회차에만 지시한다. 문장 예:

```bash
qab context_pack.py pack --stage fix --batch <브랜치> --round-dir <회차> --ledger "$LEDGER" --plan <배치 계획 JSON> … \
  --override "이번 회차만: 결정 단계 뒤에 새로 생긴 POLICY 경계 질문은 ask 로 올리지 않는다. 추천값으로 진행하고 결과 JSON 의 notes 에 \
«추천값으로 정한 것: <질문> → <값> (이유)» 로 한 줄씩 적는다. 사용자가 콕 집어 한 요청과 부딪히는 경우만 ask 로 올린다."
```

저자에게는 답을 전달하는 메시지에 같은 뜻을 적는다: «이 답 뒤에 새로 생긴 경계 질문은 다시 올리지 말고 추천값으로 확정해 표 끝에 「추천값으로 정한 것」 줄로 돌려줘.»

예외는 사용자가 콕 집어 말한 요청·리터럴 값과 부딪히는 경우뿐이다(AGENTS.md «명시적 사용자 요청을 조용히 뒤집지 않는다»). 그건 추천값으로 밀지 않고 지금처럼 `add-block` 으로 올려 그 묶음만 2 로 보낸다(`references/failure-recovery.md`).

#### 3단계가 끝나면 원장에 넷을 남긴다 — 이게 B4 의 전제다

`set-phase B4 pass` 는 다섯을 요구한다(`I-2`): `gate=GREEN` · 게이트 증거 · **테스트 증거** ·
**수정후 캡처 증거** · **QA 시나리오**. 게이트 둘은 4단계가 채우고, **나머지 셋은 여기서** 채운다.
표지 케이스는 여섯째와 일곱째가 있다. 일곱째는 대조 검토 기록이다(2026-11-21 사용자 결정): 수정 담당이 받아 저장한
`ac-trace.review-r<N>.txt` 를 회귀 테스트(`--kind test`)를 건 뒤에 `qcw "$WT" --file "$LEDGER" add-evidence <case> --kind ac_review --path <그 파일> --result SOUND|UNSOUND`
로 건다. 수정 담당이 결과에 적은 검토 파일을 회차 순서대로 건다. 앞의 UNSOUND 는 그 뒤 테스트를 고쳐 «회귀 테스트가 바뀌었다» 로
거부되는 것이 정상이니, 그 파일 경로를 결과 노트에 남기고 마지막 것만 건다. 가장 최근 것이 SOUND 이고 그 뒤 §4·회귀 테스트가
바뀌지 않아야 B4 를 통과한다(`.claude/skills/_shared/ac-trace.md`).
여섯째는 `(기기)` 가 아닌 `## 기대 동작` 항목마다, 여기서 건 회귀 테스트(커밋된 것) 안에 `[ID]` 태그가
있어야 한다. 태그는 `regression-test-author` 가 테스트 이름에 넣는다. 4단계 게이트를 걸기 전에
`python3 "$WT/scripts/ac_trace.py" check --root "$WT" --spec docs/renew-guide/qa-cases/<case>/case.md --tests <회귀 테스트…>` 로
미리 본다(묶음 워크트리의 파일을 본다 — 오케스트레이터 트리에는 그 케이스의 카드·테스트가 없다). 게이트를
돈 뒤 B4 에서 처음 알면 테스트를 고쳐 게이트를 다시 돌아야 한다.

```bash
source .claude/skills/qa-batch/scripts/env.sh   # 블록마다 — 셸 상태는 호출 사이에 안 남는다
# 그 묶음 워크트리의 스크립트로 (경로 실재를 그 트리에서 본다)
qcw "$WT" --file "$LEDGER" set-scenarios <case> --path <시나리오.md> --count <건수> --input <input.json>
qcw "$WT" --file "$LEDGER" add-evidence  <case> --kind test          --path <회귀테스트 파일>
qcw "$WT" --file "$LEDGER" add-evidence  <case> --kind after_capture --path <수정후 캡처>
```

표지 케이스는 같은 케이스의 앞 회차 수정 후 캡처와 내용이 같거나 파일 시각이 지금 수정 회차 시작보다 이른 파일을 수정 후
캡처로 받지 않는다. B5 의 HIGH 로 3단계에 되돌아왔으면 수정 후 캡처를 새로 찍는다. 그 파일을 정말 써야 하면
`--reuse-why '<사유>'` 를 준다.
표지 케이스의 수정 후 캡처는 그 묶음 워크트리에서 수정을 커밋한 뒤 건다. 커밋하지 않은 추적 파일 변경이 있거나 트리
브랜치가 케이스 브랜치와 다르면 거부한다. 다른 지문으로 건 캡처와 같은 내용의 파일을 다시 걸 때도 `--reuse-why` 가 필요하다.

⚠️ **시나리오는 수정 diff 를 보기 «전»에 쓴다.** `qa-defect-fix`(B4) 가 그러듯
`qa-scenario-author` 를 3단계 **시작 전에**(진단 회수 직후, 2단계 안에서) 띄워 표를 확정해 둔다. (`qa-defect-fix` 한 건짜리도 2026-11-25 부터 B4 담당보다 먼저 띄운다.) 나중에 쓰면 구현을 따라 쓰게 되어
시나리오가 무력해진다.

⚠️ 이 셋을 빠뜨리면 **여기서 안 막히고** B5 기록 시점에서 막힌다 — 게이트 M번과 기기 검증,
격리검증 3라운드를 다 태운 뒤다. 4단계 초록 직후 `set-phase <case> B4 pass` 를 찍어
**그 자리에서** 걸리게 하라.
