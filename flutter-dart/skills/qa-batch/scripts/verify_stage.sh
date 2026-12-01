#!/usr/bin/env bash
# verify_stage.sh — 기기 검증용 «임시 통합 무대» 를 만들고, 다 쓰면 지운다.
#
# 왜 필요한가: 묶음이 M개면 브랜치도 M개다. 기기 검증을 브랜치마다 하면 빌드가 M번인데, 기기는
# 단일 레인이라 그게 곧 대기다(계획서 §2·§4.5). 그래서 **빌드 한 번만 받으려고** 브랜치들을 한
# 자리에 모은다.
#
#   scripts/verify_stage.sh create --branches <b1,b2,...> [--name qa-batch/verify-<날짜>]
#                                  [--base origin/dev] [--dry-run]
#   scripts/verify_stage.sh destroy --name <이름|경로> [--force] [--dry-run]
#   scripts/verify_stage.sh list
#   scripts/verify_stage.sh --selftest
#
# stdout: create 가 성공하면 **무대 워크트리 절대경로 한 줄뿐**(그 외는 stderr)
# exit:   0 성공 · 1 실패 · 2 사용법
#
# ⚠️ **이 무대는 머지 단위가 아니다.** 「한 번만 빌드하려고」 만드는 것이라
#    ① dev 로 머지하지 않고 ② 게이트를 받지 않고 ③ **원격에 push 하지 않는다.**
#    통과하면 버리고, 원래 기능별 브랜치들이 각자 PR 로 dev 에 간다.
#
# ⚠️ **지우는 것은 장부에 있는 것뿐이다.** 이 레포에는 같은 형제 경로·같은 접두로 남의 워크트리가
#    여럿 살아 있다(2026-09-17 기준 6개). 장부(`~/.cache/qa-batch/worktrees.json`)에 없는 자리는
#    남의 것으로 보고 손대지 않는다. 장부가 stale 할 수 있으니 지우기 전에 `git worktree list` 와
#    대조하고, 실재하지 않는 항목은 조용히 장부에서만 걷어낸다.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REGISTRY="${HERE}/worktree_registry.py"
ROOT="${QA_BATCH_ROOT:-$(cd "${HERE}/../../../.." && pwd)}"

NAMESPACE="qa-batch/"           # destroy 가 건드릴 수 있는 이름 공간(장부와 함께 이중 잠금)
BASE="origin/dev"
NAME=""
BRANCHES=""
DRY=false
FORCE=false

say() { printf '%s\n' "$*" >&2; }
die() { printf '%s\n' "$*" >&2; exit 1; }

# ─────────────────────────────────────────────────────────────────────────────
# 순수 판정 — git 도 파일도 안 본다.
# ─────────────────────────────────────────────────────────────────────────────

# 이 이름을 무대로 써도 되나. stdout: ok | reject:<사유>
name_ok() {
  local n="$1"
  case "$n" in
    "")            echo "reject:이름이 비었다"; return ;;
    *" "*)         echo "reject:이름에 공백이 들었다"; return ;;
    dev|main|master) echo "reject:보호 브랜치다($n)"; return ;;
  esac
  case "$n" in
    "${NAMESPACE}"*) ;;
    *) echo "reject:무대 이름은 ${NAMESPACE} 로 시작해야 한다($n) — 이 이름 공간 밖은 지우지 않는다"; return ;;
  esac
  echo "ok"
}

# 쉼표로 붙인 브랜치 목록 → 줄바꿈. 빈 조각은 버린다.
split_branches() { printf '%s' "$1" | tr ',' '\n' | sed '/^[[:space:]]*$/d' | sed 's/^[[:space:]]*//;s/[[:space:]]*$//'; }

# 그 목록을 전역 LIST 배열로. (bash 3.2 = macOS 기본에는 mapfile 이 없다.)
#
# ⚠️ `read` 는 **줄바꿈 없이 끝나는 마지막 줄**에서 비-0 을 돌려준다. `|| [ -n "$b" ]` 가 없으면
#    목록의 끝 항목이 조용히 사라진다 — 실측(2026-09-17): 브랜치 둘을 줬는데 하나만 합쳐진 채
#    "합침 1개 ✓" 로 초록이었다. 기기 검증이 **검증 안 한 코드로 통과**하는 자리라 조용한 실패 중
#    최악이다. 그래서 자기검증이 배열 길이까지 본다.
fill_list() {
  LIST=()
  local b
  while IFS= read -r b || [ -n "$b" ]; do
    [ -n "$b" ] && LIST+=("$b")
  done < <(split_branches "$1")
}

selftest_pure() {
  local rc=0
  chk() { local got; got="$(eval "$2")"; if [ "$got" != "$3" ]; then echo "SELFTEST FAIL: $1 — got '$got', want '$3'"; rc=1; fi; }
  chk "이름 공간 밖은 거부" "name_ok fix/qa-mypage" \
      "reject:무대 이름은 qa-batch/ 로 시작해야 한다(fix/qa-mypage) — 이 이름 공간 밖은 지우지 않는다"
  chk "dev 는 거부"        "name_ok dev"                    "reject:보호 브랜치다(dev)"
  chk "빈 이름은 거부"      "name_ok ''"                     "reject:이름이 비었다"
  chk "정상 이름은 통과"    "name_ok qa-batch/verify-260917" "ok"
  # ⚠️ $(...) 가 끝 줄바꿈을 먹으므로 마지막 | 는 안 남는다.
  chk "브랜치 목록 분해"    "split_branches 'a, b ,,c' | tr '\n' '|'" "a|b|c"
  chk "목록이 배열로 다 들어간다(끝 항목 유실 방지)" \
      "fill_list 'a, b ,,c'; printf '%s' \"\${#LIST[@]}:\${LIST[0]}:\${LIST[2]}\"" "3:a:c"
  chk "하나짜리 목록"       "fill_list 'only'; printf '%s' \"\${#LIST[@]}:\${LIST[0]}\"" "1:only"
  return $rc
}

# ─────────────────────────────────────────────────────────────────────────────
CMD="${1:-}"
[ $# -gt 0 ] && shift || true
case "$CMD" in
  create|destroy|list) ;;
  --selftest)      exec "${HERE}/selftest_worktree.sh" verify "$@" ;;
  --selftest-pure) selftest_pure; exit $? ;;
  -h|--help|"")    sed -n '9,14p' "${BASH_SOURCE[0]}" >&2; exit 2 ;;
  *) echo "알 수 없는 명령: $CMD (create|destroy|list)" >&2; exit 2 ;;
esac

while [ $# -gt 0 ]; do
  case "$1" in
    --branches) BRANCHES="${2:-}"; shift 2 ;;
    --name)     NAME="${2:-}"; shift 2 ;;
    --base)     BASE="${2:-}"; shift 2 ;;
    --dry-run)  DRY=true; shift ;;
    --force)    FORCE=true; shift ;;
    *) echo "알 수 없는 옵션: $1" >&2; exit 2 ;;
  esac
done

selftest_pure >/dev/null || { selftest_pure; die "FAIL: 판정기 자체가 고장났다."; }
git -C "$ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1 || die "❌ git 워크트리가 아니다: $ROOT"

MAIN_WT="$(git -C "$ROOT" worktree list --porcelain | awk '/^worktree /{print substr($0,10); exit}')"
PARENT="$(dirname "$MAIN_WT")"
REPO_NAME="$(basename "$MAIN_WT")"

# 워크트리를 지운 **뒤** 그 몫의 Xcode DerivedData 와 소유 장부 기기를 지우는 스크립트(scripts/worktree_teardown.py).
# 이 트리에 없으면(이 스킬을 쓰는 트리가 옛 base 에서 잘렸다) 메인 워크트리의 것을 쓰고, 둘 다 없으면 비운다.
# QA_BATCH_TEARDOWN 은 자기검증이 가짜를 꽂는 통로다.
teardown_script() {
  local c
  if [ -n "${QA_BATCH_TEARDOWN:-}" ]; then printf '%s\n' "$QA_BATCH_TEARDOWN"; return 0; fi
  for c in "${ROOT}/scripts/worktree_teardown.py" "${MAIN_WT}/scripts/worktree_teardown.py"; do
    if [ -f "$c" ]; then printf '%s\n' "$c"; return 0; fi
  done
  return 0
}
TEARDOWN="$(teardown_script)"

stage_path_for() {  # 무대 이름 → 워크트리 경로. qa-batch/verify-260917-1200 → …-verify-260917-1200
  local n="${1#${NAMESPACE}}"
  n="$(printf '%s' "$n" | tr '[:upper:]' '[:lower:]' | tr -c 'a-z0-9._-' '-')"
  printf '%s/%s-%s' "$PARENT" "$REPO_NAME" "$n"
}

# ── list ────────────────────────────────────────────────────────────────────
if [ "$CMD" = "list" ]; then
  python3 "$REGISTRY" prune --repo "$ROOT" >/dev/null || true
  python3 "$REGISTRY" list
  exit 0
fi

# ── create ──────────────────────────────────────────────────────────────────
if [ "$CMD" = "create" ]; then
  [ -n "$BRANCHES" ] || die "❌ --branches <b1,b2,...> 가 필요하다"
  [ -n "$NAME" ] || NAME="${NAMESPACE}verify-$(date +%Y%m%d-%H%M)"
  verdict="$(name_ok "$NAME")"; [ "$verdict" = "ok" ] || die "❌ ${verdict#reject:}"
  git check-ref-format --branch "$NAME" >/dev/null 2>&1 || die "❌ git 이 안 받는 이름이다: $NAME"

  fill_list "$BRANCHES"
  [ "${#LIST[@]}" -gt 0 ] || die "❌ 합칠 브랜치가 없다"
  for b in "${LIST[@]}"; do
    git -C "$ROOT" rev-parse --verify --quiet "${b}^{commit}" >/dev/null \
      || die "❌ 그런 브랜치가 없다: ${b}"
  done
  git -C "$ROOT" rev-parse --verify --quiet "${BASE}^{commit}" >/dev/null || die "❌ base 를 못 찾았다: ${BASE}"
  git -C "$ROOT" show-ref --verify --quiet "refs/heads/${NAME}" && die "❌ 이미 있는 이름이다: ${NAME}"

  WT="$(stage_path_for "$NAME")"
  [ -e "$WT" ] && die "❌ 그 자리에 이미 뭔가 있다: ${WT}"

  if $DRY; then
    say "[dry-run] 아무것도 만들지 않는다."
    say "[dry-run] 무대     : ${WT}"
    say "[dry-run] 브랜치   : ${NAME}  (base ${BASE})"
    for b in "${LIST[@]}"; do say "[dry-run]   merge --no-ff ${b}"; done
    say "[dry-run] 장부 등록 후, **push 하지 않고** 여기서 끝난다(게이트도 안 받는다)"
    printf '%s\n' "$WT"
    exit 0
  fi

  say "[verify-stage] 무대 생성: ${WT}  (${NAME} ← ${BASE})"
  git -C "$ROOT" worktree add -b "$NAME" "$WT" "$BASE" >&2
  # 실패해도 지울 수 있게 **먼저** 등록한다(등록 전에 죽으면 장부에 없어 정리가 막힌다).
  python3 "$REGISTRY" add --path "$WT" --branch "$NAME" --kind verify --base "$BASE" \
    --created-by "verify_stage.sh" --note "합친 것: ${BRANCHES}" >/dev/null

  # 실수로 원격에 나가지 않게 못을 하나 박는다. (그냥 `git push` 는 여기서 죽는다.)
  git -C "$WT" config "branch.${NAME}.pushRemote" "qa-batch-no-push"

  TIPS=()
  for b in "${LIST[@]}"; do
    say "[verify-stage]   merge --no-ff ${b}"
    if ! git -C "$WT" merge --no-ff --no-edit "$b" >&2; then
      git -C "$WT" merge --abort >/dev/null 2>&1 || true
      say "[verify-stage] ❌ 충돌: ${b} — 무대는 남겨 뒀다(무엇이 부딪혔는지 보라)."
      say "[verify-stage]    보고 나서: scripts/verify_stage.sh destroy --name ${NAME}"
      say "[verify-stage]    ⚠️ 충돌은 묶기가 틀렸다는 신호다 — 그 두 브랜치는 같은 묶음이어야 했다."
      exit 1
    fi
    # 방금 합친 그 브랜치의 끝 — 매니페스트가 «이 무대에 무엇이 들었나» 로 남긴다.
    TIPS+=("${b}=$(git -C "$WT" rev-parse "${b}^{commit}" 2>/dev/null || true)")
  done

  say "[verify-stage] 합침 ${#LIST[@]}개 ✓ · push 안 함 · 게이트 안 받음 · dev 로 머지 안 함"
  # 무대 매니페스트(2026-10-17 · P2-3) — 이 무대가 «어느 브랜치 끝·어느 base» 로 구워졌는지를 무대 git 디렉터리에 남긴다.
  #   `qa_case.py add-evidence --stage <무대 경로>` 가 그 값을 검증 표·수정 후 캡처 증거에 복사한다. 기록만 한다 —
  #   매니페스트를 못 써도 무대는 그대로 쓴다(거부로 올리는 것은 사용자 승인 대상이다).
  #   git 디렉터리에 두는 이유: 작업 트리에 두면 `git worktree remove`(강제 없음)가 «더럽다» 로 거부하고, build/ 에 두면
  #   `flutter clean` 이 지운다.
  STAGE_GITDIR="$(git -C "$WT" rev-parse --absolute-git-dir 2>/dev/null || true)"
  if [ -z "$STAGE_GITDIR" ] || ! python3 - "${STAGE_GITDIR}/qa-batch-stage.json" "$NAME" "$WT" "$BASE" \
       "$(git -C "$ROOT" rev-parse "${BASE}^{commit}" 2>/dev/null || true)" \
       "$(git -C "$WT" rev-parse HEAD 2>/dev/null || true)" "${TIPS[@]}" <<'PY' >&2
import datetime, json, os, re, sys, tempfile
path, name, wt, base_ref, base_sha, stage_head, *pairs = sys.argv[1:]
sha = re.compile(r"[0-9a-f]{40}")
tips = {}
for pair in pairs:
    b, _, tip = pair.rpartition("=")
    if not b or not sha.fullmatch(tip):
        sys.exit(f"[verify-stage] 매니페스트: 브랜치 끝을 못 읽었다({pair!r})")
    tips[b] = tip
if not tips or not sha.fullmatch(base_sha) or not sha.fullmatch(stage_head):
    sys.exit("[verify-stage] 매니페스트: 브랜치 끝·base·무대 HEAD 가운데 못 읽은 것이 있다")
m = {"schema_version": 1, "stage_id": name, "stage_path": wt, "stage_head": stage_head, "base_ref": base_ref,
     "base_sha": base_sha, "branch_tips": tips,
     "created_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".qa-batch-stage.", suffix=".tmp")
with os.fdopen(fd, "w", encoding="utf-8") as fh:
    json.dump(m, fh, ensure_ascii=False, indent=2)
    fh.write("\n")
os.replace(tmp, path)
print(f"[verify-stage] 무대 매니페스트: {path}")
PY
  then
    say "[verify-stage] ⚠️ 무대 매니페스트를 못 남겼다 — 무대는 그대로 쓴다(증거에 무대 출처가 안 붙는다)"
  fi
  say "[verify-stage] 다 쓰면: scripts/verify_stage.sh destroy --name ${NAME}"
  printf '%s\n' "$WT"
  exit 0
fi

# ── destroy ─────────────────────────────────────────────────────────────────
[ -n "$NAME" ] || die "❌ destroy 는 --name <이름|경로> 가 필요하다"

python3 "$REGISTRY" prune --repo "$ROOT" >/dev/null || true

if [ -d "$NAME" ]; then
  WT="$(cd "$NAME" && pwd)"
else
  WT="$(python3 "$REGISTRY" path --branch "$NAME" 2>/dev/null || true)"
  [ -n "$WT" ] || WT="$(stage_path_for "$NAME")"
fi

# ⚠️ 여기가 C12 다 — 장부에 없으면 **남의 것**이다. 지우지 않는다.
if ! python3 "$REGISTRY" owns --path "$WT" >/dev/null 2>&1; then
  die "❌ 장부에 없다 — 내가 만든 것이 아니라서 건드리지 않는다: ${WT}
   (살아 있는 남의 세션일 수 있다. 내 것 목록: scripts/verify_stage.sh list)"
fi

# 두 번째 잠금 — 위 판정을 누가 지워도 등록 내용을 못 읽으면 여기서 멈춘다(의도한 이중 잠금).
ENTRY="$(python3 "$REGISTRY" get --path "$WT" 2>/dev/null)" \
  || die "❌ 장부에서 등록 내용을 못 읽었다 — 내 것이라는 근거가 없어 지우지 않는다: ${WT}"
KIND="$(printf '%s' "$ENTRY" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("kind",""))')"
SESS="$(printf '%s' "$ENTRY" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("session",""))')"
# ⚠️ 세 번째 잠금 — 장부는 **여러 회차가 같이 쓴다.** 「장부에 있다」는 «qa-batch 가 만들었다» 일
#    뿐 «내가 만들었다» 가 아니다. 2026-09-18 스모크에서 두 주행이 같은 장부를 썼고, 한쪽의
#    `destroy --dry-run` 이 **다른 쪽의 살아 있는 워크트리를 지우겠다**고 답했다(run C 가 잡았다).
MY="${QA_BATCH_SESSION:-}"
# ⚠️ **한쪽이 비어도 꺼지면 안 된다.** 예전 판은 `[ -n "$SESS" ] && [ -n "$MY" ] && …` 라,
#    `source env.sh` 없이 부르면 `MY` 가 비어 검사가 통째로 꺼졌다 — 장부 권한만으로 남의 살아
#    있는 워크트리를 지울 수 있었다(2026-09-20 적대 감사 M3). 세 갈래로 가른다.
if ! $FORCE; then
  if [ -n "$SESS" ] && [ -z "$MY" ]; then
    # ⚠️ 백틱을 쓰지 마라 — 큰따옴표 안에서 명령치환으로 먹혀 문구가 사라진다(방금 한 번 밟았다).
    die "❌ 이 워크트리는 회차 «${SESS}» 가 만들었는데, 내 회차 이름을 모른다.
   먼저 source .claude/skills/qa-batch/scripts/env.sh (QA_BATCH_SESSION 을 세운다).
   정말 지워야 하면 --force. 내 것 목록: scripts/verify_stage.sh list"
  fi
  if [ -n "$SESS" ] && [ -n "$MY" ] && [ "$SESS" != "$MY" ]; then
    die "❌ 다른 회차가 만든 것이다 — 지우지 않는다: ${WT}
   등록 세션 : ${SESS}
   내 세션   : ${MY}
   (살아 있는 주행일 수 있다. 정말 지워야 하면 --force. 내 것 목록: scripts/verify_stage.sh list)"
  fi
  if [ -z "$SESS" ]; then
    say "⚠️ 이 등록에는 회차 이름이 없다(세션 스탬프 이전) — 소유를 장부만으로 판정한다: ${WT}"
  fi
fi
BR="$(printf '%s' "$ENTRY" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("branch",""))')"

if $DRY; then
  say "[dry-run] 지울 것: ${WT}  (브랜치 ${BR} · kind=${KIND})"
  if [ "$KIND" = "verify" ]; then say "[dry-run]   임시 통합 브랜치라 브랜치도 함께 지운다"; else
    say "[dry-run]   kind=fix 라 **브랜치는 남긴다**(PR 이 그 브랜치를 쓴다)"; fi
  say "[dry-run]   장부에서 제거"
  if [ -n "$TEARDOWN" ]; then
    say "[dry-run]   워크트리를 지운 뒤 DerivedData·소유 기기 정리(worktree_teardown.py) — 지금 보이는 대상:"
    python3 "$TEARDOWN" plan --worktree "$WT" --repo "$ROOT" >&2 || true
  else
    say "[dry-run]   (worktree_teardown.py 가 없어 DerivedData·기기 정리는 건너뛴다)"
  fi
  exit 0
fi

if [ -d "$WT" ]; then
  RM_ARGS=(worktree remove "$WT")
  $FORCE && RM_ARGS=(worktree remove --force "$WT")
  if ! git -C "$ROOT" "${RM_ARGS[@]}" >&2; then
    die "❌ 워크트리를 못 지웠다(미커밋 변경이 남았을 수 있다). 확인하고 정말 버릴 거면 --force"
  fi
  say "[verify-stage] 워크트리 제거 ✓ ${WT}"
else
  say "[verify-stage] (디렉토리는 이미 없다 — 장부만 정리한다)"
fi

if [ "$KIND" = "verify" ] && [ -n "$BR" ]; then
  if git -C "$ROOT" show-ref --verify --quiet "refs/remotes/origin/${BR}"; then
    say "[verify-stage] ⚠️ origin 에 같은 이름이 있다 — 브랜치는 안 지운다(${BR})"
  else
    git -C "$ROOT" branch -D "$BR" >/dev/null 2>&1 && say "[verify-stage] 임시 브랜치 제거 ✓ ${BR}" || true
  fi
else
  say "[verify-stage] 브랜치 ${BR} 는 남긴다(kind=${KIND} — PR 이 쓴다)"
fi

python3 "$REGISTRY" remove --path "$WT" >/dev/null
say "[verify-stage] 장부 정리 ✓"

# 워크트리를 지운 **뒤에만** 부른다(스크립트가 «사라졌나» 를 git·디스크로 다시 확인한다). 이 정리가 일부 실패해도
# 워크트리는 이미 지워졌으니 destroy 는 성공이다 — 실패를 destroy 의 실패로 올리면 재시도가 «없는 워크트리» 에서 막힌다.
if [ -n "$TEARDOWN" ]; then
  say "[verify-stage] DerivedData·소유 기기 정리 실행: ${TEARDOWN}"
  TD_RC=0
  python3 "$TEARDOWN" apply --worktree "$WT" --repo "$ROOT" >&2 || TD_RC=$?
  if [ "$TD_RC" -ne 0 ]; then
    say "[verify-stage] ⚠️ DerivedData·소유 기기 정리가 끝나지 않았다(종료코드 ${TD_RC}: 3=가드 거부 · 4=소유 장부 문제 · 5=일부 실패). 워크트리 제거는 끝났다. 확인: python3 ${TEARDOWN} plan --worktree ${WT}"
  fi
else
  say "[verify-stage] (worktree_teardown.py 가 없어 DerivedData·기기 정리는 건너뛴다 — 옛 base 트리다)"
fi
