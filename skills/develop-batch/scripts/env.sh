# develop-batch 공용 이름 — **블록마다 맨 앞에서 source 한다.**
#
#   export DEV_BATCH_ROUND=<회차 트리>/<private>/handoff/<회차 id>/round.json   # 블록마다(폴백 없음)
#   source "<develop-batch 스킬 폴더>/scripts/env.sh"
#
# ⚠️ 왜 블록마다인가: 이 하네스는 Bash 툴 호출 사이에 셸 상태를 안 남긴다. 앞 블록에서 정의한 함수와
#    변수는 다음 블록에서 없다. bash·zsh 양쪽에서 같게 돈다.
# ⚠️ 회차 명세 경로는 현재 트리로 폴백하지 않는다. 이 파일은 여러 워크트리에서 source 되는데, 폴백을 두면
#    «그 트리의» 명세나 진행판이 열린다(원장 쓰기가 엉뚱한 파일로 간 사고가 있었다).
# ⚠️ 명령을 변수에 담지 마라(`X="python3 …"; $X …`). zsh 는 unquoted 변수를 단어로 나누지 않아 rc 127 로
#    죽고, `&&` 뒤의 확인 문장이 아예 안 찍힌다. 아래 함수를 쓴다.
#
# 회차 트리(ORCH)는 회차 명세가 사는 git 트리다. 진행판(dlp)은 거기서만 쓰고, 그 브랜치로 진행판 PR 을 낸다.
# 메인 레포는 회차 트리가 아니다 — 통합 브랜치에 직접 커밋하게 된다(round.py init 이 거부한다).
# 프로젝트 경로(진행판·작업 폴더·레이아웃)는 develop-looping-process 의 `dlp.py paths` 가 정본이다. 여기서 경로를 적지 않는다.

if [ -n "${BASH_SOURCE:-}" ]; then _db_src="${BASH_SOURCE[0]}"; else _db_src="$0"; fi
DEV_BATCH_SCRIPTS="$(cd "$(dirname "$_db_src")" && pwd)"
unset _db_src

ORCH=""
if [ -n "${DEV_BATCH_ROUND:-}" ]; then
  _db_d="$(dirname "$DEV_BATCH_ROUND")"
  while [ ! -d "$_db_d" ] && [ "$_db_d" != "/" ]; do _db_d="$(dirname "$_db_d")"; done
  ORCH="$(git -C "$_db_d" rev-parse --show-toplevel 2>/dev/null || true)"
  # 워크트리 소유 기록(프로젝트 워크트리 도구가 «누가 만들었나» 로 기억하는 값) — 회차마다 하나.
  DEV_BATCH_SESSION="$(basename "$(dirname "$DEV_BATCH_ROUND")")"
  export DEV_BATCH_SESSION
  unset _db_d
fi

# 회차 명세·범위 검사·파동·게이트(ci.batch 가 없을 때)
dbr()   { python3 "$DEV_BATCH_SCRIPTS/round.py" "$@"; }

# 프로젝트 선택 도구(tools.<이름>, .dlp/config.json) — 있으면 그대로 부르고, 없으면 rc 3 으로 알린다.
#   dbtool orca_batch run-create …   ·   dbtool worktree_setup feat/<브랜치> --base <sha>
#   .py 는 python3, 그 밖은 bash 로 부른다. 없을 때의 대체 절차는 SKILL.md 의 그 단계에 있다.
dbtool() {
  local _n="${1:-}" _p
  if [ -z "$_n" ]; then
    echo "⛔ dbtool <이름> [인자 …] — 이름은 .dlp/config.json 의 tools.<이름> 이다." >&2
    return 2
  fi
  shift
  _p="$(dbr tool-path "$_n" 2>/dev/null)" || {
    echo "⛔ tools.$_n 이 설정에 없다 — SKILL.md 의 «없으면» 절차로 간다." >&2
    return 3
  }
  case "$_p" in
    *.py) python3 "$_p" "$@" ;;
    *) bash "$_p" "$@" ;;
  esac
}

# 결정 기록 — **사용자가 답해서 일이 바뀐 결정만** 회차 폴더에 적는다. 프로젝트에 tools.decisions 가 있으면 그 도구로
#   (그 도구가 압축 직후 훅으로 결정을 다시 넣는다면 그것까지), 없으면 round.py decide 가 회차 폴더의 decisions.jsonl 에 더한다.
#   한 건은 «정한 것» 120자, «사용자 원문» 200자까지고 길면 거부한다. 앞 결정이 바뀌면 --supersedes D1 로 대체됨을 표시한다.
#     decide "<정한 것>" "<사용자 원문>" [--bundle B0] [--supersedes D1]
decide() {
  local _d="${1:-}" _q="${2:-}" _t
  if [ "$#" -ge 2 ]; then shift 2; else shift "$#"; fi
  if [ -z "${DEV_BATCH_ROUND:-}" ]; then
    echo "⛔ DEV_BATCH_ROUND 가 비었다 — 회차 명세 절대경로를 export 한다." >&2
    return 1
  fi
  if _t="$(dbr tool-path decisions 2>/dev/null)"; then
    python3 "$_t" add --round-dir "$(dirname "$DEV_BATCH_ROUND")" --decided "$_d" --quote "$_q" "$@"
  else
    dbr decide --decided "$_d" --quote "$_q" "$@"
  fi
}

# 묶음 워크트리 경로를 **검증해서** 돌려준다. 빈 값을 조용히 통과시키면 `git -C ""` 가 현재 트리를 본다.
wt() {
  local w="${1:-}"
  if [ -z "$w" ]; then
    echo "⛔ 워크트리 절대경로를 인자로 준다(셸 상태는 호출 사이에 안 남는다)." >&2
    return 1
  fi
  if [ ! -e "$w/.git" ]; then
    echo "⛔ 워크트리가 아니다: $w" >&2
    return 1
  fi
  printf '%s\n' "$w"
}

# 진행판 — 회차 트리가 쓰는 dlp.py 로, 회차 명세가 고정한 원장에(round.py 가 DLP_ROOT·DLP_STATE·DLP_STATUS 를 준다).
#   dlp.py 는 프로젝트가 스킬을 레포 안(.claude/skills)에 들고 있으면 그 사본, 아니면 형제 스킬 develop-looping-process 의 것이다.
#   읽기(validate·route·selftest·metrics·needs-human·paths·gates·render --check)는 round.py ledger-read 로 바로 부른다.
#   쓰기는 전부 round.py ledger-write 를 거친다. 파동이 닫혀 있으면 그대로 쓴다. 열려 있으면 그 파동에 든 묶음의 트랙·
#   브랜치를 건드리는 쓰기를 거부하고, 나머지 쓰기(먼저 닫은 묶음·파동 밖 묶음의 기록)는 보호 영역 지문 옆 기록
#   (guard.json 의 journal)에 쓰기 전후 해시를 남긴다. 파동을 닫을 때 «지문 → 기록 → 지금» 이 이어지지 않으면 env.sh
#   밖에서 진행판이 바뀐 것이라 닫지 않는다(round.py 머리 주석). 회차 명세를 못 읽으면 round.py 가 rc 2 로 거부하고
#   dlp.py 는 돌지 않는다 — «모른다» 를 «닫힘» 으로 읽지 않는다.
_dlp_read() {
  dbr ledger-read -- "$@"
}
dlp() {
  if [ -z "${ORCH:-}" ]; then
    echo "⛔ 회차 트리를 모른다 — DEV_BATCH_ROUND 를 export 한 뒤 env.sh 를 다시 source 한다." >&2
    return 2
  fi
  case "${1:-}" in
    validate|route|selftest|metrics|needs-human|paths|gates) _dlp_read "$@" ;;
    render) if [ "${2:-}" = "--check" ]; then _dlp_read "$@"; else dbr ledger-write -- "$@"; fi ;;
    *) dbr ledger-write -- "$@" ;;
  esac
}

# 블록을 열 때 한 번 — 회차 명세와 시험용 손잡이를 본다. 기기 배분은 요구하지 않는다
#   (P1 은 기기를 안 쓴다. 기기는 P3·P4 직전에 따로 배분한다).
dev_batch_env_check() {
  local rc=0 k
  if [ -z "${DEV_BATCH_ROUND:-}" ]; then
    echo "⛔ DEV_BATCH_ROUND 가 비었다 — 회차 명세 절대경로를 export 한다." >&2
    rc=1
  elif [ ! -f "$DEV_BATCH_ROUND" ]; then
    echo "⚠️ 회차 명세가 아직 없다: $DEV_BATCH_ROUND — dbr init 부터." >&2
    rc=1
  fi
  # 간접 확장(${!k})은 zsh 에서 안 돈다 — printenv 로 본다.
  for k in DEV_BATCH_ANY_RUNNER DEV_BATCH_PATHS; do
    if [ -n "$(printenv "$k" 2>/dev/null)" ]; then
      echo "⚠️ $k 가 켜져 있다 — 시험용 손잡이다. 실제 회차에서는 끈다." >&2
      rc=1
    fi
  done
  if ! command -v orca >/dev/null 2>&1 && [ -z "${ORCA_CLI_COMMAND:-}" ]; then
    echo "⚠️ orca CLI 가 없다 — 워커 파동(P1·P2·P6)은 Orca 가 있어야 연다(SKILL.md «필요한 것»)." >&2
  fi
  if [ "$rc" -eq 0 ]; then
    echo "✓ develop-batch — 회차 ${DEV_BATCH_SESSION:-?} · 회차 트리 ${ORCH:-?}"
  fi
  return $rc
}
