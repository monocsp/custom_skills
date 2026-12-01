# qa-batch 공용 이름 — **블록마다 맨 앞에서 source 한다.**
#
#   source .claude/skills/qa-batch/scripts/env.sh
#
# ⚠️ 왜 파일인가: 이 하네스는 **Bash 툴 호출 사이에 셸 상태를 안 남긴다.** 0단계에서 함수를
#    한 번 정의해 두고 3단계에서 쓰는 모양은 성립하지 않는다 — 다음 호출에서 `command not found`
#    다(2026-09-18 run C 실측: `type qc` → not found). 그래서 «한 번 정의» 가 아니라
#    «블록마다 한 줄 source» 로 간다. bash·zsh 양쪽에서 같게 돈다.
# ⚠️ 그리고 `QC="python3 …"` 뒤 `$QC …` 는 쓰지 마라 — zsh 는 unquoted 변수를 단어 분리하지
#    않아 `no such file or directory: python3 …`(rc 127) 로 죽는다. `&&` 는 단락되니 뒤에 붙인
#    확인 문장이 아예 안 찍힌다 — 「아무 말도 없다」를 성공으로 읽지 마라.

ORCH="${ORCH:-$(git rev-parse --show-toplevel)}"
# 이 회차의 이름 — 소유 장부가 「누가 만들었나」를 기억하는 값이다. **export 해야** 자식
# 프로세스(`worktree_registry.py`)가 본다. ⚠️ 한 워크트리에서 **동시에 두 회차**를 돌리면
# 값이 겹치므로, 그럴 땐 각자 `QA_BATCH_SESSION` 을 손으로 달리 준다(스모크 C·D 가 그 경우였다).
export QA_BATCH_SESSION="${QA_BATCH_SESSION:-$ORCH}"
# 원장 파일 — **회차마다 하나**다. ⚠️ 현재 트리로 폴백하지 마라.
#   이 스크립트는 워크트리 여러 곳에서 source 되는데, 폴백을 두면 «그 트리의» cases.json 이 열린다.
#   회차 원장이 다른 워크트리에 있으면 쓰기가 **엉뚱한 파일로 간다** — 케이스 id 가 양쪽에 다 있으면
#   죽지도 않고 조용히 갈라진다(2026-09-20 실전 1회차 G15. 그때는 id 가 한쪽에만 있어 살았다).
#   그래서 회차 시작에 `export QA_BATCH_LEDGER=<절대경로>` 를 한 번 박고, 여기선 그것만 쓴다.
if [ -n "${QA_BATCH_LEDGER:-}" ]; then
  LEDGER="$QA_BATCH_LEDGER"
elif [ -n "${LEDGER:-}" ]; then
  LEDGER="$LEDGER"
else
  LEDGER="$ORCH/docs/renew-guide/qa-cases/cases.json"
  # 폴백은 «오케스트레이터 트리가 곧 회차 트리» 일 때만 맞다. 그 트리에 회차 케이스가 없으면
  # 지금 열고 있는 것이 다른 원장이라는 뜻이라, 조용히 쓰지 말고 눈에 보이게 알린다.
  [ -r "$LEDGER" ] || echo "⚠️ [env.sh] 원장이 없다: $LEDGER — QA_BATCH_LEDGER 를 절대경로로 지정해라" >&2
fi
export QA_BATCH_LEDGER="$LEDGER"

# 원장 — 오케스트레이터 트리의 스크립트로
qc()  { python3 "$ORCH/.claude/skills/qa-defect-loop/scripts/qa_case.py" "$@"; }
# 원장 — **그 묶음 워크트리의** 스크립트로(경로 증거를 그 트리 기준으로 본다). 첫 인자가 워크트리.
qcw() { local w="$1"; shift; python3 "$w/.claude/skills/qa-defect-loop/scripts/qa_case.py" "$@"; }
# qa-batch 스크립트
qab()   { local f="$1"; shift; python3 "$ORCH/.claude/skills/qa-batch/scripts/$f" "$@"; }
qabsh() { local f="$1"; shift; bash    "$ORCH/.claude/skills/qa-batch/scripts/$f" "$@"; }

# 결정 기록 — **사용자가 답해서 일이 바뀐 결정만** 회차 폴더의 decisions.jsonl 한 곳에 적는다. 자동 압축 직후 SessionStart 훅
#   (.claude/settings.json → scripts/decisions.py hook)이 이 파일의 결정을 2,000자까지 다시 넣는다. 한 건은 «정한 것» 120자,
#   «사용자 원문» 200자까지고 길면 거부한다. 진행·검증 결과처럼 보이면 경고만 내고 받는다. 앞 결정이 바뀌면 --supersedes D1 로 대체됨을 표시한다.
#   회차 폴더는 회차 시작에 `export QA_BATCH_ROUND_DIR=<절대경로>` 로 한 번 박는다(run-manifest.json 이 있는 폴더).
#     decide "<정한 것>" "<사용자 원문>" [--bundle <브랜치>] [--supersedes D1]
decide() {
  local _d="${1:-}" _q="${2:-}"
  if [ "$#" -ge 2 ]; then shift 2; else shift "$#"; fi
  if [ -z "${QA_BATCH_ROUND_DIR:-}" ]; then
    echo "⛔ QA_BATCH_ROUND_DIR 가 비었다 — 회차 폴더(run-manifest.json 이 있는 곳) 절대경로를 export 한다." >&2
    return 1
  fi
  python3 "$ORCH/scripts/decisions.py" add --round-dir "$QA_BATCH_ROUND_DIR" --decided "$_d" --quote "$_q" "$@"
}

# 묶음 워크트리 경로를 **검증해서** 돌려준다. 비었거나 없으면 죽는다.
#
# ⚠️ 왜 함수인가: `$WT` 는 0b 에서 한 번 대입되는데 **셸 상태가 호출 사이에 안 남아** 그 뒤
#    블록에서는 빈 문자열이다. 그런데 빈 문자열이 조용히 통과한다 —
#      · `git -C "" status --porcelain` 은 **현재 트리**를 본다. 오케스트레이터 트리가 깨끗하면
#        출력이 비어서, 「묶음 워크트리가 깨끗하다」로 읽힌다(1단계 가드가 그냥 초록).
#      · `cd ""` 는 bash·zsh 모두 **성공하는 no-op** 이다. 4단계 게이트가 오케스트레이터 트리에서
#        18분 돌고, 그 로그로 `set-gate GREEN` 을 찍으면 **검사하지 않은 코드에 초록 봉인**이 박힌다.
#    (2026-09-20 적대 감사 H1·H2 — 둘 다 실측으로 재현했다.)
#    게이트는 이 함수로 cd 하지 말고 `qab gate_batch.py run --worktree <경로>` 로 낸다 — 셸에서 cd 하지
#    않고, 같은 검증(빈 값·워크트리 아님)에 오케스트레이터 트리·하위 폴더 거부까지 더한다.
wt() {
  local w="${1:-${WT:-}}"
  if [ -z "$w" ]; then
    echo "⛔ WT 가 비었다 — 묶음 워크트리 절대경로를 인자로 주거나 이 블록에서 다시 대입해라." >&2
    echo "   (셸 상태는 Bash 호출 사이에 안 남는다. 0b 에서 받은 경로를 블록마다 다시 준다.)" >&2
    return 1
  fi
  if [ ! -d "$w/.git" ] && [ ! -f "$w/.git" ]; then
    echo "⛔ 워크트리가 아니다: $w" >&2
    return 1
  fi
  printf '%s\n' "$w"
}

# ── 사후 검사 — 판정은 `orca_batch.py audit` 가 하고, 아래 셋은 이름·인자를 그대로 둔 얇은 호출이다(2026-10-17).
#    Orca worker 는 도구 제한이 없어(worker-start 에 권한·경로 옵션이 없다) «진단은 안 고친다»·«자기 트리만
#    고친다» 를 실행 수준에서 못 막는다. 끝난 뒤 이 대조로 잡는다. 옛 판(셸 grep + 해시 한 줄)의 사각은
#    분석 B §2-3 이 모형 레포로 재현했다: A 1단계 커밋 통과 · B 원장 수정 통과 · C 남의 트리 untracked 통과 ·
#    D 남의 트리 커밋 통과 · F 3단계 중 오케스트레이터의 원장 쓰기가 거짓 경보. 그리고 무엇이 바뀌었는지 안 보였다.
#    base 는 장부(`origin/dev@<sha>` — setup_worktree.sh 가 적는다)에서, 케이스는 원장에서 이 브랜치에 걸린 것
#    (0b 의 set-branch)으로 끌어온다. 직접 주려면 `qab orca_batch.py audit check … --base-sha --cases` 를 친다.
_qab_audit() { python3 "$ORCH/.claude/skills/qa-batch/scripts/orca_batch.py" audit "$@"; }

# **1단계 뒤** — HEAD 가 base 그대로인가 · 바뀐 것이 이 묶음 케이스 폴더
# (`docs/renew-guide/qa-cases/<case>/` · `docs/designs/handoff/qa-cases/<case>/`) 안뿐인가 · 원장(cases.json ·
# cases-status.md)이 base 그대로인가. 진단 산출물을 예외로 두는 이유는 M11(정상 산출물이 «코드를 고쳤다» 로
# 오판돼 1단계가 무한 반복)이고, 그 예외를 케이스 폴더로 좁힌 이유는 B(원장까지 면제됐다)다.
wt_clean() {
  local w; w="$(wt "${1:-}")" || return 1
  _qab_audit check --stage diagnose --worktree "$w" --orch "$ORCH" --ledger "$LEDGER"
}

# **3단계 전/후** — 고친 것이 «그 묶음 워크트리 안» 에만 있는지 본다. 3단계는 고치는 게 정상이라
# wt_clean 을 쓸 수 없고, 대신 **밖을 안 밟았는지**를 본다(2026-09-20 적대 감사 M10 — 1단계에만
# 그물을 치고 파괴적인 3단계는 비어 있었다).
#
# ⚠️ 「지금 남의 워크트리가 더러운가」로 보면 안 된다 — 다른 세션이 늘 일하고 있어서 **항상 울린다.**
#    늘 울리는 경고는 무시당하고, 그러면 검사가 없는 것과 같다. 그래서 **전/후 스냅샷을 대조**한다.
#    오케스트레이터 트리의 원장 쓰기(3단계 도중의 add-block·resolve-block)와, 같은 회차가 장부에 올린 다른 묶음
#    트리(그 묶음 워커의 정상 작업)는 «허용» 으로 보고하고 통과한다.
QA_BATCH_SNAP="${QA_BATCH_SNAP:-${TMPDIR:-/tmp}/qa-batch-outside.snap}"

# ⚠️ 그리고 스냅샷 파일은 **묶음 워크트리마다 따로** 둔다. 하나로 두면 묶음 둘에 차례로 부를 때
#    둘째가 첫째를 덮고, 첫 묶음의 `outside_unchanged` 가 「둘째 묶음의 스냅샷」과 대조된다.
#    그 스냅샷엔 첫 묶음 트리가 «바깥» 으로 들어 있어서, 첫 묶음이 **자기 트리를 고친 것**이
#    「밖을 밟았다」로 보인다(2026-09-22 실전 2회차 G38). 스냅샷 안에도 어느 묶음 것인지(for_worktree)를
#    적어 두고 audit check 가 짝을 다시 본다.
_snap_file() {   # 묶음 워크트리($1) 전용 스냅샷 경로(JSON)
  local base="${QA_BATCH_SNAP%.snap}"
  local w="${1:-}"
  w="${w%/}"
  if [ -z "$w" ]; then
    # 인자 없는 호출도 자기 자리를 갖는다 — 묶음별 파일과 섞이지 않게.
    printf '%s.none.json\n' "$base"
    return 0
  fi
  # 이름만으로는 부모가 다른 같은 이름이 겹치니 경로 해시를 같이 붙인다.
  printf '%s.%s.%s.json\n' "$base" "$(basename "$w")" \
    "$(printf '%s' "$w" | shasum -a 256 | cut -c1-12)"
}

outside_snapshot() {  # 3단계 **시작 전에** 한 번 — 레포의 모든 워크트리 {HEAD, 브랜치, status 항목·내용 지문}
  local w; w="$(wt "${1:-}")" || return 1
  local f; f="$(_snap_file "$w")"
  _qab_audit snapshot --repo "$ORCH" --for-worktree "$w" --out "$f"
}

outside_unchanged() { # 3단계 **끝난 뒤** — 안쪽(미커밋·원장·base 후손·선스캔 범위) + 바깥(전/후 대조)
  local w; w="$(wt "${1:-}")" || return 1
  local f; f="$(_snap_file "$w")"
  if [ ! -s "$f" ]; then
    echo "⛔ 스냅샷이 없다 — 3단계 시작 전에 outside_snapshot $w 를 부르지 않았다." >&2
    echo "   (찾은 자리: $f — 스냅샷과 대조는 **같은 묶음 워크트리 경로**로 불러야 짝이 맞는다.)" >&2
    return 1
  fi
  # 선스캔 범위 대조(벗어나면 경고)는 배치 계획이 있어야 한다 — 그 블록에서 QA_BATCH_PLAN=<계획 JSON> 을 앞에 붙인다.
  _qab_audit check --before "$f" --stage fix --worktree "$w" --orch "$ORCH" --ledger "$LEDGER" \
    --session "${QA_BATCH_SESSION:-}" --plan "${QA_BATCH_PLAN:-}"
}

# **4단계 직전** — 그 워크트리의 원장 스크립트가 오케스트레이터 것과 **같은 판인가.**
#
# ⚠️ 왜. 4단계의 원장 쓰기는 전부 **묶음 워크트리의** `qa_case.py` 로 간다(봉인이 그 트리를
#    찍어야 하기 때문). 그런데 그 워크트리는 계획 시점의 base 에서 잘려 있어서, 그 사이 원장
#    스크립트가 dev 에서 자랐으면 **구버전이 돈다.** 2026-09-20 실전 1회차에 셋 다 그랬고
#    `set-gate` 가 **엉뚱한 불변식 이름**으로 죽어 원인이 안 보였다 — 게이트를 6번 돌렸다.
#    `setup_worktree.sh` 가 이제 base 를 fetch 하지만(G13), 회차가 길어지면 다시 벌어진다.
#    그래서 게이트를 내기 전에 **해시 한 줄**로 본다.
qc_match() {
  local w; w="$(wt "${1:-}")" || return 1
  local rel=".claude/skills/qa-defect-loop/scripts/qa_case.py"
  local a b
  a="$(shasum -a 256 "$ORCH/$rel" 2>/dev/null | cut -d' ' -f1)"
  b="$(shasum -a 256 "$w/$rel"    2>/dev/null | cut -d' ' -f1)"
  if [ -z "$a" ] || [ -z "$b" ]; then
    echo "⛔ qa_case.py 를 한쪽에서 못 읽었다 — 오케스트레이터=$ORCH · 워크트리=$w" >&2
    return 1
  fi
  if [ "$a" != "$b" ]; then
    echo "⚠️ 이 워크트리의 원장 스크립트가 오케스트레이터 것과 다르다 — $w" >&2
    echo "   그대로 두면 set-gate·set-phase 가 **구버전 불변식**으로 죽고 원인이 안 보인다." >&2
    echo "   git -C \"$w\" merge --no-edit origin/dev   # 그 뒤 게이트를 다시 받는다" >&2
    return 1
  fi
  echo "✓ 원장 스크립트 같은 판 (${a:0:12})"
}

# 블록을 열 때 한 번 — 위험한 환경변수와 기기 배분을 같이 본다.
qa_batch_env_check() {
  local rc=0
  if [ -n "${QA_BATCH_REGISTRY_DIR:-}" ]; then
    echo "⚠️ QA_BATCH_REGISTRY_DIR=$QA_BATCH_REGISTRY_DIR — 워크트리가 장부 밖으로 나가 정리가 막힌다" >&2
    rc=1
  fi
  # orca_batch.py 의 시험용 손잡이. 켜진 채 회차를 돌면 워커를 «띄웠다» 는 답이 가짜 orca 에서 온다.
  #   (간접 확장 ${!k} 는 zsh 에서 안 돈다 — 이 파일은 bash·zsh 양쪽에서 source 된다. 그래서 하나씩 적는다.)
  if [ -n "${QA_BATCH_ORCA:-}" ]; then
    echo "⚠️ QA_BATCH_ORCA=$QA_BATCH_ORCA — orca_batch.py 가 진짜 Orca 대신 이것을 부른다(시험용 손잡이)" >&2
    rc=1
  fi
  if [ -n "${QA_BATCH_ORCA_STATE_DIR:-}" ]; then
    echo "⚠️ QA_BATCH_ORCA_STATE_DIR=$QA_BATCH_ORCA_STATE_DIR — Orca 상태 파일이 시험용 자리로 간다" >&2
    rc=1
  fi
  if [ -n "${QA_BATCH_WORKER_RESULT:-}" ]; then
    echo "⚠️ QA_BATCH_WORKER_RESULT=$QA_BATCH_WORKER_RESULT — collect 가 진짜 결과 검증기(worker_result.py) 대신 이것을 부른다(시험용 손잡이)" >&2
    rc=1
  fi
  if [ -n "${QA_BATCH_ROLES:-}" ]; then
    echo "⚠️ QA_BATCH_ROLES=$QA_BATCH_ROLES — worker-start --role 이 정본(roles.json) 대신 이 역할 표를 읽는다(시험용 손잡이)" >&2
    rc=1
  fi
  # qa_case.py 의 시험용 손잡이. 락 자리가 프로세스마다 갈리면 원장 쓰기의 직렬화가 깨진다.
  if [ -n "${QA_CASE_LOCK_DIR:-}" ]; then
    echo "⚠️ QA_CASE_LOCK_DIR=$QA_CASE_LOCK_DIR — 원장 락이 정본 자리(~/.cache/qa-batch/locks) 대신 여기 생겨 다른 쓰기와 안 겹친다(시험용 손잡이)" >&2
    rc=1
  fi
  if [ -n "${QA_CASE_TEST_CRASH:-}" ]; then
    echo "⚠️ QA_CASE_TEST_CRASH=$QA_CASE_TEST_CRASH — qa_case.py 가 쓰는 도중 일부러 죽는다(시험용 손잡이)" >&2
    rc=1
  fi
  if [ -n "${QA_CASE_SEAL_BASE:-}" ]; then
    echo "⚠️ QA_CASE_SEAL_BASE=$QA_CASE_SEAL_BASE — B5 봉인의 patch-id 기준이 origin/dev 가 아니다(시험용 손잡이)" >&2
    rc=1
  fi
  if [ -z "${QA_BATCH_UDID:-}" ]; then
    echo "⚠️ QA_BATCH_UDID 가 비었다 — 이 회차가 **소유한** 기기가 없다." >&2
    echo "   ⛔ 부팅된 기기를 세지 마라. 켜져 있는 것은 남의 세션 것일 수 있고," >&2
    echo "      그 위에 설치하면 «남의 설치 위에 찍은 가짜 캡처» 가 보고서까지 간다." >&2
    rc=1
  # ⚠️ **이름만 받고 끝내면 안 된다.** 오타·죽은 UDID 도 그대로 통과해서, 1단계 캡처 자리에서야
  #    깨진다(2026-09-20 run E: "완전히-없는-기기-1234" 가 rc=0 이었다). 실재·부팅을 여기서 본다.
  elif ! xcrun simctl list devices 2>/dev/null | grep -q "$QA_BATCH_UDID"; then
    echo "⛔ QA_BATCH_UDID=$QA_BATCH_UDID — 그런 시뮬레이터가 없다." >&2
    echo "   xcrun simctl list devices | grep Booted 로 확인하고 다시 줘라." >&2
    rc=1
  elif ! xcrun simctl list devices 2>/dev/null | grep "$QA_BATCH_UDID" | grep -q Booted; then
    echo "⚠️ QA_BATCH_UDID=$QA_BATCH_UDID 는 있는데 **부팅돼 있지 않다**." >&2
    echo "   xcrun simctl boot $QA_BATCH_UDID" >&2
    rc=1
  else
    echo "✓ 기기 $QA_BATCH_UDID — $(xcrun simctl list devices 2>/dev/null | grep "$QA_BATCH_UDID" | sed 's/^ *//;s/ (Booted)//')"
    echo "  ⚠️ 케이스의 repro.recipe 가 다른 기종을 지목하면 대조군이 어긋난다 — 재현 레시피를 먼저 봐라."
  fi
  return $rc
}
