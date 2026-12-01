#!/usr/bin/env bash
# setup_worktree.sh — 묶음 하나가 살 워크트리를 «형제 경로» 에 만들고, git 이 안 옮겨 주는 것까지 채운다.
#
# 왜 스크립트인가: `git worktree add` 는 **tracked 파일만** 체크아웃한다. 그래서 손으로 만들면
# 매번 같은 셋이 빠지고, 빠진 증상이 조용하다 —
#   · `config/dev.secrets.json` 없음 → `auth/myinfo` 401 → 마이·계정 화면이 빈 채로 뜬다
#   · `.claude/skills/figma-sync/.env` 없음 → figma-sync 가 실행 시점에 멈춘다
#   · `scripts/qa/.venv` 없음 → qa 툴킷이 rc=2 로 죽어 「검사가 깨진 것처럼」 보인다(실은 환경)
# 그리고 upstream 이 base(dev)로 잡혀 있으면 대상을 적은 push(`git push origin HEAD:dev`)가 **dev 로 바로
# 간다**(인자 없는 `git push` 는 push.default=simple 이라 git 이 거부한다). upstream 을 자기 브랜치로 잡아 닫는다.
#
#   scripts/setup_worktree.sh <브랜치> [--base origin/dev] [--dry-run] [--no-push] [--no-fetch]
#   scripts/setup_worktree.sh --selftest
#
# stdout: 성공하면 **워크트리 절대경로 한 줄뿐**(다른 말은 전부 stderr — 호출부가 그대로 받아쓴다)
# exit:   0 만들었다 · 1 못 만들었다(기존 워크트리·브랜치는 건드리지 않았다) · 2 사용법 ·
#         **4 만들었는데 push 만 실패했다** — 워크트리·브랜치·장부 엔트리가 **디스크에 남아 있다.**
#         (rc 4 는 rc 1 과 뜻이 정반대라 따로 둔다. 하나로 접으면 호출부가 「아무것도 안 만들었다」로
#          읽고 그냥 지나가 고아 워크트리가 생긴다 — 2026-09-18 감사.)
#         stdout 의 마지막 줄은 **0·4 어느 쪽이든** 워크트리 절대경로다.
#
# ⚠️ **워크트리 안에는 소유 표시를 남기지 않는다.** 남기면 그게 미커밋 변경으로 잡혀 게이트 제출이
#    「작업 트리가 더럽다」로 멈춘다(실측 2026-09-17). 소유는 레포 밖 장부가 기억한다 —
#    `worktree_registry.py`(자리 `~/.cache/qa-batch/worktrees.json`, `ci_lock.py` 와 같은 발상).
#
# ⚠️ **레포 안에 만들지 마라.** 중첩 워크트리의 pubspec 이 `harness_lints` 를 두 번 선언해
#    메인 워크트리의 `dart run custom_lint` 가 PLUGIN_ERROR 로 죽는다(게이트가 통째로 막힌다).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REGISTRY="${HERE}/worktree_registry.py"

# 테스트 통로: 자기검증이 진짜 레포 대신 모형 레포에서 돌게 한다.
ROOT="${QA_BATCH_ROOT:-$(cd "${HERE}/../../../.." && pwd)}"

BASE="origin/dev"
DRY=false
NOPUSH=false
NOFETCH=false
BRANCH=""

say() { printf '%s\n' "$*" >&2; }
die() { printf '%s\n' "$*" >&2; exit 1; }

# ─────────────────────────────────────────────────────────────────────────────
# 순수 판정 — git 도 파일도 안 본다. --selftest 가 여기부터 문다.
# ─────────────────────────────────────────────────────────────────────────────

# 브랜치 이름 → 워크트리 디렉토리 접미사. `fix/qa-mypage-typo` → `qa-mypage-typo`
suffix_of() {
  local b="${1##*/}"                       # 마지막 조각만
  b="$(printf '%s' "$b" | tr '[:upper:]' '[:lower:]' | tr -c 'a-z0-9._-' '-')"
  # ⚠️ **연달아 붙은 `-` 를 하나로 접고 양끝을 전부 뗀다.** `${b##-}`/`${b%%-}` 는 **한 글자씩만**
  #    떼서, ASCII 아닌 글자가 브랜치에 있으면(`…-외` = 3바이트 → `---`) 디렉토리가 `…-` 로 끝났다
  #    (2026-09-18 run D 실측 `my-app-qad-notification-auth-`). 계획 쪽도 ASCII 만 내게
  #    고쳤지만, 사람이 손으로 만든 브랜치도 있으니 여기서도 막는다.
  b="$(printf '%s' "$b" | sed -e 's/--*/-/g' -e 's/^-*//' -e 's/-*$//')"
  printf '%s' "$b"
}

# 이 브랜치로 작업해도 되나. stdout: ok | reject:<사유>
branch_ok() {
  local b="$1"
  case "$b" in
    ""|*" "*)              echo "reject:브랜치 이름이 비었거나 공백이 들었다"; return ;;
    dev|main|master|HEAD)  echo "reject:보호 브랜치에는 워크트리를 만들지 않는다($b)"; return ;;
    -*)                    echo "reject:브랜치 이름이 -로 시작한다($b)"; return ;;
  esac
  echo "ok"
}

selftest_pure() {
  local rc=0
  chk() { local got; got="$(eval "$2")"; if [ "$got" != "$3" ]; then echo "SELFTEST FAIL: $1 — got '$got', want '$3'"; rc=1; fi; }
  chk "접미사는 마지막 조각"        "suffix_of fix/qa-mypage-typo"  "qa-mypage-typo"
  chk "접미사 소문자화·치환"        "suffix_of Feat/QA_Home#1"      "qa_home-1"
  # ⚠️ 2026-09-18 run D — 한글이 섞이면 바이트 수만큼 `-` 가 생겨 디렉토리가 `-` 로 끝났다.
  chk "비ASCII 는 먹되 끝에 - 를 안 남긴다" "suffix_of 'fix/qad-notification-auth-외'" "qad-notification-auth"
  chk "연달은 - 를 하나로 접는다"    "suffix_of 'fix/a###b'"         "a-b"
  chk "앞뒤 - 를 전부 뗀다"          "suffix_of 'fix/##a##'"         "a"
  chk "dev 는 거부"                 "branch_ok dev"                 "reject:보호 브랜치에는 워크트리를 만들지 않는다(dev)"
  chk "main 은 거부"                "branch_ok main"                "reject:보호 브랜치에는 워크트리를 만들지 않는다(main)"
  chk "빈 이름은 거부"              "branch_ok ''"                  "reject:브랜치 이름이 비었거나 공백이 들었다"
  chk "공백 든 이름은 거부"         "branch_ok 'fix/a b'"           "reject:브랜치 이름이 비었거나 공백이 들었다"
  chk "정상 이름은 통과"            "branch_ok fix/qa-mypage"       "ok"
  return $rc
}

# ─────────────────────────────────────────────────────────────────────────────
while [ $# -gt 0 ]; do
  case "$1" in
    --base)      BASE="${2:-}"; shift 2 ;;
    --no-fetch)  NOFETCH=true; shift ;;
    --dry-run)   DRY=true; shift ;;
    --no-push)   NOPUSH=true; shift ;;
    --selftest)  shift; exec "${HERE}/selftest_worktree.sh" setup "$@" ;;
    --selftest-pure) selftest_pure; exit $? ;;
    -h|--help)   sed -n '2,20p' "${BASH_SOURCE[0]}" >&2; exit 2 ;;
    -*)          echo "알 수 없는 옵션: $1" >&2; exit 2 ;;
    *)           [ -z "$BRANCH" ] || { echo "브랜치는 하나만: '$BRANCH' 와 '$1'" >&2; exit 2; }
                 BRANCH="$1"; shift ;;
  esac
done

[ -n "$BRANCH" ] || { sed -n '12,16p' "${BASH_SOURCE[0]}" >&2; exit 2; }

# 판정기 자체가 고장 나면 그 뒤 판정은 전부 의미가 없다(게이트 스크립트들과 같은 배선).
selftest_pure >/dev/null || { selftest_pure; die "FAIL: 판정기 자체가 고장났다."; }

verdict="$(branch_ok "$BRANCH")"
[ "$verdict" = "ok" ] || die "❌ ${verdict#reject:}"
git check-ref-format --branch "$BRANCH" >/dev/null 2>&1 || die "❌ git 이 안 받는 브랜치 이름이다: $BRANCH"

# ── 자리 잡기 ────────────────────────────────────────────────────────────────
git -C "$ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1 || die "❌ git 워크트리가 아니다: $ROOT"

# 형제 경로의 기준은 **메인 워크트리**다. 지금 내가 이미 `…-qab-scripts` 같은 워크트리 안에서
# 불렸을 수 있는데, 그걸 기준으로 삼으면 `…-qab-scripts-qa-mypage` 처럼 접미사가 겹쳐 붙는다.
MAIN_WT="$(git -C "$ROOT" worktree list --porcelain | awk '/^worktree /{print substr($0,10); exit}')"
[ -n "$MAIN_WT" ] || die "❌ 메인 워크트리를 못 찾았다"
PARENT="$(dirname "$MAIN_WT")"
REPO_NAME="$(basename "$MAIN_WT")"
SUFFIX="$(suffix_of "$BRANCH")"
[ -n "$SUFFIX" ] || die "❌ 브랜치에서 디렉토리 접미사를 못 만들었다: $BRANCH"
WT="${PARENT}/${REPO_NAME}-${SUFFIX}"

# ── 막는 자리 (여기서 걸리면 아무것도 안 만든 상태다) ──────────────────────────
if git -C "$ROOT" show-ref --verify --quiet "refs/heads/${BRANCH}"; then
  die "❌ 이미 있는 브랜치다: ${BRANCH} — 기존 워크트리·브랜치를 건드리지 않고 멈춘다
   (이어서 쓰려면 그 워크트리로 직접 가라: git worktree list | grep '${BRANCH}')"
fi
if git -C "$ROOT" show-ref --verify --quiet "refs/remotes/origin/${BRANCH}"; then
  die "❌ origin 에 이미 있는 브랜치다: ${BRANCH} — 남의 작업일 수 있어 멈춘다"
fi
if [ -e "$WT" ]; then
  die "❌ 그 자리에 이미 뭔가 있다: ${WT} — 지우지 않고 멈춘다"
fi
# ── base 를 **최신으로 당긴 뒤** 자른다 (G13 · 2026-09-21) ────────────────────
#
# ⚠️ 왜. `origin/dev` 는 **마지막으로 fetch 한 시점의 그림자**다. 계획을 짜는 동안 dev 가
#   움직였으면 워크트리가 옛 커밋에서 잘리고, 그 트리의 `qa_case.py`·게이트 스크립트가 **구버전**이
#   된다. 2026-09-20 실전 1회차에서 셋 다 PR #448(`fixed_elsewhere` 추가) 머지 **전**에서 잘려
#   `set-gate` 가 **엉뚱한 불변식 이름**으로 죽었다 — 원인이 안 보여서 게이트를 6번 돌렸고,
#   셋 다 dev 를 머지하고 다시 돌려서야 풀렸다.
# ⚠️ fetch 실패는 **치명이 아니다**(네트워크가 없어도 옛 ref 로 일은 할 수 있다). 대신 조용히
#   지나가지 않는다 — 경고를 찍고, 아래에서 **어느 sha 에서 잘랐는지**를 반드시 남긴다.
#   그 한 줄이 「왜 이 트리엔 그 검사가 없나」를 나중에 3초에 답한다.
if [ "$NOFETCH" = true ]; then
  say "[setup] --no-fetch — base 를 당기지 않는다(로컬 ref 그대로)"
elif [ "${BASE#*/}" != "$BASE" ]; then
  # `origin/dev` → remote=origin · ref=dev. 원격 이름이 있는 base 만 당긴다.
  _rmt="${BASE%%/*}"; _ref="${BASE#*/}"
  if git -C "$ROOT" remote 2>/dev/null | grep -qxF "$_rmt"; then
    say "[setup] base 를 당긴다: git fetch ${_rmt} ${_ref}"
    git -C "$ROOT" fetch --quiet "$_rmt" "$_ref" 2>/dev/null \
      || say "[setup] ⚠️ fetch 실패 — 마지막으로 받아 둔 ${BASE} 로 간다(오래됐을 수 있다)"
  else
    say "[setup] ⚠️ 원격 '${_rmt}' 가 없다 — fetch 없이 로컬 ref 로 간다"
  fi
fi

git -C "$ROOT" rev-parse --verify --quiet "${BASE}^{commit}" >/dev/null \
  || die "❌ base 를 못 찾았다: ${BASE} (origin 을 fetch 했나?)"

# **어느 sha 에서 잘랐나** — 이 한 줄이 없으면 「구버전 트리」를 나중에 증명할 방법이 없다.
BASE_SHA="$(git -C "$ROOT" rev-parse "${BASE}^{commit}")"
BASE_DESC="$(git -C "$ROOT" log -1 --format='%h %ad %s' --date=short "$BASE_SHA" 2>/dev/null || echo "$BASE_SHA")"
say "[setup] base ${BASE} = ${BASE_DESC}"

# 옮겨야 하는데 git 이 안 옮겨 주는 것들 — 레포 루트 `.worktreeinclude` 의 목록과 동적 발견분.
# 목록은 `.worktreeinclude` 한 곳이다(2026-11-25 «Claude 설정 결정 2차» R4 답 a). Claude Code 가 자기 워크트리에 복사할 때와
#   손으로 만든 워크트리에 `scripts/worktree_include.py copy` 로 복사할 때도 같은 파일을 읽는다. 여기 따로 적으면 셋이 어긋난다.
INCLUDE_PY="$(cd "${HERE}/../../../.." && pwd)/scripts/worktree_include.py"
_include="$(python3 "$INCLUDE_PY" list --root "$ROOT")" \
  || die "❌ ${ROOT}/.worktreeinclude 를 못 읽었다 — 옮길 비밀 파일 목록이 없으면 워크트리를 만들지 않는다"
FIXED_SECRETS=()
while IFS= read -r line; do
  [ -n "$line" ] && FIXED_SECRETS+=("$line")
done <<< "$_include"
# 목록이 아무 파일도 고르지 않으면(빈 파일·주석뿐) 만들지 않는다 — 토큰이 빠진 워크트리는 증상이 조용하다(위 머리 주석).
[ "${#FIXED_SECRETS[@]}" -gt 0 ] \
  || die "❌ ${ROOT}/.worktreeinclude 가 고른 파일이 하나도 없다 — 옮길 목록이 비었으면 워크트리를 만들지 않는다"
EXTRA_SECRETS=()
while IFS= read -r line; do
  [ -n "$line" ] && EXTRA_SECRETS+=("$line")
done < <(
  git -C "$ROOT" ls-files --others --ignored --exclude-standard 2>/dev/null \
    | grep -iE '(^|/)\.env([.-]|$)|secrets' \
    | grep -vE '^(build|\.dart_tool|ios/Pods|android/\.gradle|node_modules|scripts/qa/\.venv|\.git)/' \
    | grep -vxF -f <(printf '%s\n' ${FIXED_SECRETS+"${FIXED_SECRETS[@]}"}) || true
)

if $DRY; then
  say "[dry-run] 아무것도 만들지 않는다. 할 일만 적는다."
  say "[dry-run] 워크트리   : ${WT}"
  say "[dry-run] 브랜치     : ${BRANCH}  (base ${BASE} = ${BASE_DESC})"
  say "[dry-run] 1) git -C ${ROOT} worktree add -b ${BRANCH} ${WT} ${BASE}"
  for f in "${FIXED_SECRETS[@]}" ${EXTRA_SECRETS+"${EXTRA_SECRETS[@]}"}; do
    if [ -f "${ROOT}/${f}" ]; then say "[dry-run] 2) cp ${f}"; else say "[dry-run] 2) ⚠️ 원본에 없다: ${f}"; fi
  done
  say "[dry-run] 3) bash ${WT}/scripts/qa/setup.sh      (qa 툴킷 venv · 약 5초)"
  say "[dry-run] 4) 장부 등록 — worktree_registry.py add (워크트리 안엔 아무것도 안 남긴다)"
  [ "$NOPUSH" = true ] && say "[dry-run] 5) (--no-push — 건너뜀)" || say "[dry-run] 5) git -C ${WT} push -u origin ${BRANCH}   ← upstream 을 자기 브랜치로"
  printf '%s\n' "$WT"
  exit 0
fi

# ── 만든다 ──────────────────────────────────────────────────────────────────
say "[setup] 워크트리 생성: ${WT}  (${BRANCH} ← ${BASE} @ ${BASE_SHA})"
git -C "$ROOT" worktree add -b "$BRANCH" "$WT" "$BASE" >&2

# 소유는 **레포 밖** 장부가 기억한다. 워크트리 안에는 파일 한 개도 남기지 않는다.
# ⚠️ 등록은 **worktree add 바로 다음**이다. 시크릿 복사·venv(약 5초) 뒤로 미루면 그 창에서 죽었을 때
#   워크트리는 남고 장부엔 없어, 이후 destroy 가 「장부에 없다 = 남의 것」으로 거부한다 — 자동 정리가
#   영영 막히고 사람이 손으로 지우게 된다(그 손이 남의 워크트리를 지운 사고가 이 레포 이력이다).
#   아래 ERR trap 은 명령 실패만 잡고 SIGINT·타임아웃·강제종료는 못 잡는다. 형제 verify_stage.sh 도
#   같은 이유로 «실패해도 지울 수 있게 먼저 등록한다». add 는 되찾기로 멱등이라 순서만 앞이면 된다.
# ⚠️ **회차 이름을 비운 채 등록하지 마라.** 빈 세션 항목은 정리 쪽 세 번째 잠금이 「모른다」로
#    넘겨서 **아무나 지울 수 있다**(2026-09-20 run E 실측: env.sh 를 source 안 하고 만든 워크트리가
#    그 상태였고, 남의 세션이 `destroy --dry-run` 에서 「지우겠다」고 답했다). env.sh 와 같은
#    기본값($ORCH = 레포 루트)을 여기서도 쓴다 — 한 워크트리에서 회차를 둘 돌리면 사람이
#    QA_BATCH_SESSION 을 달리 준다.
SESSION="${QA_BATCH_SESSION:-$ROOT}"
python3 "$REGISTRY" add --path "$WT" --branch "$BRANCH" --kind fix --base "${BASE}@${BASE_SHA}" \
  --session "$SESSION" --created-by "setup_worktree.sh" >/dev/null
say "[setup] 장부 등록 ✓ (정리 단계는 장부에 있는 것만 지운다)"

# 실패해도 반쯤 만든 워크트리를 남기지 않는다 — 다음 실행이 「이미 있다」로 막히면 사람이 손으로
# 치워야 하고, 그 치우는 손이 남의 워크트리를 지운 사고가 이 레포에 있었다.
cleanup_partial() {
  say "[setup] ⚠️ 실패 — 방금 만든 것만 되돌린다: ${WT}"
  git -C "$ROOT" worktree remove --force "$WT" >/dev/null 2>&1 || rm -rf "$WT"
  git -C "$ROOT" branch -D "$BRANCH" >/dev/null 2>&1 || true
  python3 "$REGISTRY" remove --path "$WT" >/dev/null 2>&1 || true
}
trap cleanup_partial ERR

copied=0; missing=0
for f in "${FIXED_SECRETS[@]}" ${EXTRA_SECRETS+"${EXTRA_SECRETS[@]}"}; do
  if [ -f "${ROOT}/${f}" ]; then
    mkdir -p "$(dirname "${WT}/${f}")"
    cp -p "${ROOT}/${f}" "${WT}/${f}"
    copied=$((copied + 1))
    say "[setup]   복사 ✓ ${f}"
  else
    missing=$((missing + 1))
    say "[setup]   ⚠️ 원본에 없어 못 옮겼다: ${f} — 이게 없으면 증상이 조용하다(AGENTS.md 워크트리 절)"
  fi
done

if [ -x "${WT}/scripts/qa/setup.sh" ] || [ -f "${WT}/scripts/qa/setup.sh" ]; then
  say "[setup] qa 툴킷 venv 부트스트랩 (scripts/qa/setup.sh)"
  if ! ( cd "$WT" && bash scripts/qa/setup.sh >&2 ); then
    say "[setup]   ⚠️ venv 부트스트랩 실패 — qa 프로브가 rc=2 로 죽는다. 나중에 손으로: (cd ${WT} && bash scripts/qa/setup.sh)"
  fi
else
  say "[setup]   (scripts/qa/setup.sh 없음 — 건너뜀)"
fi

# upstream 을 자기 브랜치로. 이걸 빼면 upstream 이 base(origin/dev)로 남아 대상을 적은 push 가 dev 로 바로 간다.
trap - ERR
# ⚠️ **마지막 줄 = 워크트리 절대경로** 는 호출자와의 계약이다(`WT=$(bash setup_worktree.sh …)`).
#    예전엔 push 가 실패하면 `exit 1` 로 그 줄에 도달하지 못해 **호출자가 빈 문자열을 받았다** —
#    워크트리는 디스크에 멀쩡히 남아 있는데(고아) 라우터는 그걸 모른다. 2026-09-18 스모크에서
#    두 주행 다 이 분기를 만나 스크립트 본체를 포기하고 손으로 재현했고, 그 바람에 한쪽은
#    장부 등록이 통째로 빠졌다. 그래서 **성공·실패·건너뜀 어느 쪽이든 경로를 찍는다.**
push_rc=0
if [ "$NOPUSH" = true ]; then
  say "[setup] ⚠️ --no-push — upstream 이 **${BASE}** 로 남는다. 인자 없는 \`git push\` 는 git 이 거부하지만,"
  say "[setup]    대상을 적은 push 는 ${BASE} 로 바로 간다. 올릴 때는 반드시: git -C ${WT} push -u origin ${BRANCH}"
elif git -C "$WT" push -u origin "$BRANCH" >&2; then
  say "[setup] upstream ✓ $(git -C "$WT" rev-parse --abbrev-ref --symbolic-full-name '@{upstream}')"
else
  push_rc=4          # ← 1 이 아니다. 헤더의 exit 표 참조(만든 것이 남아 있다)
  say "[setup] ❌ push -u 실패 — upstream 이 base 로 남아 있다. 대상을 적은 push 는 **${BASE} 로 바로 간다**."
  say "[setup]    워크트리는 남겨 뒀고 장부에도 올라가 있다(exit 4 = 만들었다+push 실패): ${WT}"
  say "[setup]    네트워크가 돌아오면: git -C ${WT} push -u origin ${BRANCH}"
fi

say "[setup] 완료 — 복사 ${copied}건 · 누락 ${missing}건"
printf '%s\n' "$WT"
exit $push_rc
