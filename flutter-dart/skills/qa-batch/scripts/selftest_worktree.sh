#!/usr/bin/env bash
# selftest_worktree.sh — setup_worktree.sh · verify_stage.sh 를 **모형 레포**에서 끝까지 돌려 본다.
#
# 왜 모형인가: 이 둘은 워크트리를 만들고 지우고 origin 에 push 한다. 진짜 레포에서 시험하면
# ① 남의 워크트리 옆에 쓰레기가 쌓이고 ② origin 에 시험용 브랜치가 나가고 ③ 파괴 경로를 시험할
# 자리가 없다(지울 것이 남의 것뿐이다). 그래서 sandbox 에 bare origin 까지 갖춘 작은 git 레포를
# 세우고, `QA_BATCH_ROOT`/`QA_BATCH_REGISTRY_DIR` 로 그쪽을 보게 한다.
#
#   scripts/selftest_worktree.sh [setup|verify|env|all]  (기본 all)
#
# 이 파일이 C7~C17 의 증명이다. 각 검사 옆의 [Cn] 이 빌드 스펙 §2-C 의 번호다(C17 = 워크트리 뒷정리 연결, 2026-09-30).
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WHAT="${1:-all}"

PASS=0; FAIL=0
ok() { PASS=$((PASS + 1)); printf '   ✓ %s\n' "$1"; }
no() { FAIL=$((FAIL + 1)); printf '   ✗ %s\n' "$1"; }
chk() { if eval "$2" >/dev/null 2>&1; then ok "$1"; else no "$1"; fi; }
chk_not() { if eval "$2" >/dev/null 2>&1; then no "$1"; else ok "$1"; fi; }

# macOS 의 mktemp 는 /var/... 를 주는데 그건 /private/var 로 가는 심볼릭 링크다. 스크립트는
# `cd && pwd` 로 실경로를 쓰므로, 여기서 미리 접어 두지 않으면 경로 비교가 표기 차이로 어긋난다.
# ⚠️ mktemp 실패를 `cd` 로 감싸면 안 된다 — 빈 값이면 `cd ""` 가 제자리에서 성공해 SB 가 지금 폴더(레포)가
#   되고 cleanup 이 그 폴더를 지운다(preflight.sh 의 같은 자리에서 리눅스 레포가 통째로 지워졌다, 2026-10-22).
SB="$(mktemp -d "${TMPDIR:-/tmp}/qa_batch_wt_selftest.XXXXXX")" || { echo "임시 폴더를 못 만들었다" >&2; exit 2; }
SB="$(cd "$SB" && pwd -P)" || exit 2
cleanup() {
  # 모형 레포의 워크트리를 먼저 떼고 통째로 지운다(남은 worktree 메타가 있으면 rm 이 지저분해진다).
  if [ -d "$SB/repo" ]; then
    git -C "$SB/repo" worktree list --porcelain 2>/dev/null | awk '/^worktree /{print substr($0,10)}' |
      while IFS= read -r w; do
        [ "$w" = "$SB/repo" ] && continue
        git -C "$SB/repo" worktree remove --force "$w" >/dev/null 2>&1 || true
      done
  fi
  rm -rf "$SB"
}
trap cleanup EXIT

export QA_BATCH_ROOT="$SB/repo"
export QA_BATCH_REGISTRY_DIR="$SB/cache"
export QA_BATCH_SESSION="selftest"

# ── 모형 레포 세우기 ─────────────────────────────────────────────────────────
mk_repo() {
  mkdir -p "$SB/repo/config" "$SB/repo/scripts/qa" "$SB/repo/.claude/skills/figma-sync" "$SB/repo/lib/feature/mypage/ui"
  git init -q -b dev "$SB/repo"
  git -C "$SB/repo" config user.email "selftest@example.com"
  git -C "$SB/repo" config user.name "selftest"
  cat > "$SB/repo/.gitignore" <<'IGN'
config/dev.secrets.json
.claude/skills/figma-sync/.env
config/include_only.txt
scripts/qa/.venv/
IGN
  # 옮길 목록 — setup_worktree.sh 가 이 파일을 읽는다(2026-11-25 R4). include_only.txt 는 이름에 secrets·.env 가 없어
  #   동적 발견에 안 걸리므로, 이 파일이 복사되면 목록 파일을 실제로 읽었다는 뜻이다.
  printf 'config/dev.secrets.json\n.claude/skills/figma-sync/.env\nconfig/include_only.txt\n' > "$SB/repo/.worktreeinclude"
  echo "name: my_app" > "$SB/repo/pubspec.yaml"
  echo "class MypagePage {}" > "$SB/repo/lib/feature/mypage/ui/mypage_page.dart"
  # 진짜 venv 는 5초 걸린다. 모형에서는 「venv 자리를 만든다」만 흉내 낸다.
  cat > "$SB/repo/scripts/qa/setup.sh" <<'QASETUP'
#!/usr/bin/env bash
set -eu
d="$(cd "$(dirname "$0")" && pwd)/.venv/bin"
mkdir -p "$d"; : > "$d/python3"; chmod +x "$d/python3"
echo "[qa setup] (모형) venv OK"
QASETUP
  chmod +x "$SB/repo/scripts/qa/setup.sh"
  git -C "$SB/repo" add -A >/dev/null
  git -C "$SB/repo" commit -qm "모형 레포 초기 커밋"
  git init -q --bare "$SB/origin.git"
  git -C "$SB/repo" remote add origin "$SB/origin.git"
  git -C "$SB/repo" push -q -u origin dev
  # gitignore 된 것들 — worktree add 가 안 옮겨 주는 바로 그 셋
  echo '{"qa_token":"모형"}' > "$SB/repo/config/dev.secrets.json"
  printf 'FIGMA_TOKEN=모형\n' > "$SB/repo/.claude/skills/figma-sync/.env"
  printf '모형\n' > "$SB/repo/config/include_only.txt"
}

mk_repo
echo "[selftest] 모형 레포: $SB/repo (origin=$SB/origin.git)"

SETUP="$HERE/setup_worktree.sh"
STAGE="$HERE/verify_stage.sh"
REG="python3 $HERE/worktree_registry.py"

# ─────────────────────────────────────────────────────────────── setup_worktree
if [ "$WHAT" = "setup" ] || [ "$WHAT" = "all" ]; then
  echo "── setup_worktree.sh ─────────────────────────────────────────"

  bash "$SETUP" --selftest-pure >/dev/null 2>&1 && ok "순수 판정기(브랜치·접미사)" || no "순수 판정기(브랜치·접미사)"

  # [C8] --dry-run 은 아무것도 안 만든다
  DRY_OUT="$(bash "$SETUP" fix/qa-demo --dry-run 2>"$SB/dry.err")"
  chk "[C8] dry-run 이 경로를 낸다: $DRY_OUT"          "[ '$DRY_OUT' = '$SB/repo-qa-demo' ]"
  chk_not "[C8] dry-run 이 디렉토리를 안 만든다"        "[ -e '$SB/repo-qa-demo' ]"
  chk_not "[C8] dry-run 이 브랜치를 안 만든다"          "git -C '$SB/repo' show-ref --verify --quiet refs/heads/fix/qa-demo"
  chk "[C8] dry-run 이 할 일을 적는다(복사·push·장부)" \
      "grep -q 'push -u origin' '$SB/dry.err' && grep -q 'dev.secrets.json' '$SB/dry.err' && grep -q '장부' '$SB/dry.err'"
  chk_not "[C8] dry-run 이 장부를 안 건드린다"          "$REG owns --path '$SB/repo-qa-demo'"

  # [C9][C10] 진짜 생성
  WT="$(bash "$SETUP" fix/qa-demo --base origin/dev 2>"$SB/setup.err")"
  rc=$?
  chk "[C9] 생성 성공(exit 0)"                          "[ $rc -eq 0 ]"
  chk "[C9] 형제 경로에 만든다(레포 안 아님)"            "[ '$WT' = '$SB/repo-qa-demo' ] && [ -d '$WT' ]"
  chk "[C9] config/dev.secrets.json 복사됨"             "[ -f '$WT/config/dev.secrets.json' ]"
  chk "[C9] figma-sync/.env 복사됨"                     "[ -f '$WT/.claude/skills/figma-sync/.env' ]"
  chk "[C9] ★ .worktreeinclude 에만 적힌 파일도 복사됨(목록 파일을 읽는다)" "[ -f '$WT/config/include_only.txt' ]"
  # 목록이 비면(주석뿐) 아무것도 만들지 않고 멈춘다 — 토큰이 빠진 워크트리를 만들지 않는다
  cp "$SB/repo/.worktreeinclude" "$SB/wti.bak"
  printf '# 비었다\n' > "$SB/repo/.worktreeinclude"
  bash "$SETUP" fix/qa-empty --no-push >/dev/null 2>"$SB/empty.err"
  rc=$?
  cp "$SB/wti.bak" "$SB/repo/.worktreeinclude"
  chk "[C9] 목록이 비면 거부한다(exit 1 · 이유를 말한다)" "[ $rc -eq 1 ] && grep -q '하나도 없다' '$SB/empty.err'"
  chk_not "[C9] 목록이 비면 워크트리·브랜치를 안 만든다" \
      "[ -e '$SB/repo-qa-empty' ] || git -C '$SB/repo' show-ref --verify --quiet refs/heads/fix/qa-empty"
  chk "[C9] scripts/qa/.venv 만들어짐"                  "[ -x '$WT/scripts/qa/.venv/bin/python3' ]"
  UP="$(git -C "$WT" rev-parse --abbrev-ref --symbolic-full-name '@{upstream}' 2>/dev/null)"
  chk "[C9] upstream 이 자기 브랜치다(받은 것: ${UP:-없음})" "[ '$UP' = 'origin/fix/qa-demo' ]"
  chk_not "[C9] upstream 이 base(dev)가 아니다"          "[ '$UP' = 'origin/dev' ]"
  chk "[C9] origin 에 자기 브랜치가 올라갔다"            "git -C '$SB/origin.git' show-ref --verify --quiet refs/heads/fix/qa-demo"
  chk "[C10] 장부가 이 워크트리를 안다"                  "$REG owns --path '$WT'"

  # ── [C16] base 를 **최신으로 당긴 뒤** 자른다 (G13 · 2026-09-21) ────────────────
  #    `origin/dev` 는 마지막으로 fetch 한 시점의 그림자다. 계획을 짜는 동안 base 가 움직이면
  #    워크트리가 옛 커밋에서 잘리고, 그 트리의 `qa_case.py`·게이트 스크립트가 구버전이 된다
  #    (2026-09-20 실전: 셋 다 PR #448 머지 전에서 잘려 `set-gate` 가 엉뚱한 불변식 이름으로
  #    죽었고 게이트를 6번 돌렸다).
  #    ⚠️ 검사는 «fetch 를 불렀나» 가 아니라 **«새 커밋이 워크트리에 들어왔나»** 로 본다 —
  #       명령줄만 보면 호출만 하고 결과를 안 쓰는 변형에 초록이 된다. `--no-fetch` 음성 대조를
  #       같이 둔다(그게 없으면 이 검사는 늘 초록일 수 있다).
  #    ⚠️ `dev` 자체를 움직이지 않는다 — 뒤의 [C11]「dev 는 그대로다」가 애먼 이유로 빨개진다.
  #       축을 섞지 말고 전용 base 브랜치로 잰다.
  git clone -q -b dev "$SB/origin.git" "$SB/other" 2>/dev/null
  git -C "$SB/other" config user.email "other@example.com"
  git -C "$SB/other" config user.name "other"
  echo "계획 뒤에 base 로 들어온 변경" > "$SB/other/LATE.md"
  git -C "$SB/other" add -A >/dev/null; git -C "$SB/other" commit -qm "계획 뒤 커밋 1"
  git -C "$SB/other" push -q origin HEAD:qa-g13-base
  chk_not "[C16] 전제: 로컬이 아직 그 base 를 모른다" \
      "git -C '$SB/repo' rev-parse --verify --quiet origin/qa-g13-base"

  WTL="$(bash "$SETUP" fix/qa-late --base origin/qa-g13-base 2>"$SB/late.err")"
  chk "[C16] 새 워크트리가 **계획 뒤 커밋**을 안 받았다(구버전 트리)" "[ -f '$WTL/LATE.md' ]"
  chk "[C16] 어느 sha 에서 잘랐는지 안 찍는다"            "grep -q 'base origin/qa-g13-base = ' '$SB/late.err'"
  chk "[C16] 당긴다고 말하지 않는다"                      "grep -q 'git fetch origin qa-g13-base' '$SB/late.err'"

  # 음성 대조 — base 가 **또** 움직였는데 --no-fetch 면 옛 ref 그대로여야 한다.
  echo "그 다음에 또 들어온 변경" > "$SB/other/LATE2.md"
  git -C "$SB/other" add -A >/dev/null; git -C "$SB/other" commit -qm "계획 뒤 커밋 2"
  git -C "$SB/other" push -q origin HEAD:qa-g13-base
  WTN="$(bash "$SETUP" fix/qa-nofetch --base origin/qa-g13-base --no-fetch 2>"$SB/nofetch.err")"
  chk "[C16] --no-fetch 가 옛 ref 를 못 쓴다"             "[ -f '$WTN/LATE.md' ]"
  chk_not "[C16] --no-fetch 인데 새 커밋까지 당겼다"      "[ -f '$WTN/LATE2.md' ]"
  chk "[C16] --no-fetch 를 말하지 않는다"                 "grep -q -- '--no-fetch' '$SB/nofetch.err'"

  # ── [C13] push 를 못 해도 «마지막 줄 = 경로» 계약은 깨지지 않는다 (2026-09-18 스모크) ──
  #    옛 코드는 push 실패에 exit 1 로 빠져 경로를 안 찍었다 → 호출자 `WT=$(…)` 가 빈 문자열을
  #    받고, 워크트리는 디스크에 고아로 남았다. 두 주행 다 그래서 스크립트를 포기하고 손으로
  #    재현했고 한쪽은 장부 등록이 통째로 빠졌다.
  git -C "$SB/repo" remote set-url origin "$SB/nonexistent-origin.git"
  # ⚠️ 이 스크립트는 `set -e` 를 **안 쓴다**(12줄 `set -uo pipefail`. 59줄의 `set -eu` 는
  #    heredoc 안이라 모형 setup.sh 의 것이다). 여기에 `set -e` 를 넣으면 뒤따르는
  #    `cmd; rc=$?` 관용구가 전부 죽는다 — 실제로 한 번 그렇게 만들어 [C7] 이하가 통째로
  #    사라졌다. pipefail 이 있어 `$(… | tail -1)` 뒤의 `$?` 는 setup_worktree 의 것이다.
  WTF="$(bash "$SETUP" fix/qa-pushfail --base origin/dev 2>"$SB/pushfail.err" | tail -1)"
  rcf=$?
  git -C "$SB/repo" remote set-url origin "$SB/origin.git"
  chk "[C13] push 실패는 rc 4 다(rc 1 = 아무것도 안 만들었다 와 구분)" "[ $rcf -eq 4 ]"
  chk "[C13] 그래도 마지막 줄은 워크트리 경로다"          "[ -n '$WTF' ] && [ -d '$WTF' ]"
  chk "[C13] 그 경로가 장부에 올라가 있다(고아 아님)"     "$REG owns --path '$WTF'"
  chk "[C13] 실패를 stderr 로 말한다"                    "grep -q 'push -u 실패' '$SB/pushfail.err'"
  chk "[C13] upstream 이 base 로 남았다고 경고한다"       "grep -q '대상을 적은 push' '$SB/pushfail.err'"
  git -C "$SB/repo" worktree remove --force "$WTF" >/dev/null 2>&1 || true
  $REG remove --path "$WTF" >/dev/null 2>&1 || true
  git -C "$SB/repo" branch -D fix/qa-pushfail >/dev/null 2>&1 || true

  # ── [C14] --no-push — push 를 건너뛰되 upstream 위험을 말한다 ──
  WTN="$(bash "$SETUP" fix/qa-nopush --base origin/dev --no-push 2>"$SB/nopush.err" | tail -1)"
  rcn=$?
  chk "[C14] --no-push 는 성공한다(rc=0)"                "[ $rcn -eq 0 ]"
  chk "[C14] 경로를 찍는다"                              "[ -n '$WTN' ] && [ -d '$WTN' ]"
  chk_not "[C14] origin 에 안 올라갔다"                  "git -C '$SB/origin.git' show-ref --verify --quiet refs/heads/fix/qa-nopush"
  UPN="$(git -C "$WTN" rev-parse --abbrev-ref --symbolic-full-name '@{upstream}' 2>/dev/null)"
  chk "[C14] upstream 이 base 로 남는다(받은 것: ${UPN:-없음})" "[ '$UPN' = 'origin/dev' ]"
  chk "[C14] 그 위험을 stderr 로 경고한다"                "grep -q '대상을 적은 push' '$SB/nopush.err'"
  chk "[C14] 장부에는 올라간다"                          "$REG owns --path '$WTN'"
  git -C "$SB/repo" worktree remove --force "$WTN" >/dev/null 2>&1 || true
  $REG remove --path "$WTN" >/dev/null 2>&1 || true
  git -C "$SB/repo" branch -D fix/qa-nopush >/dev/null 2>&1 || true
  chk "[C10] 장부에 kind=fix 로 적혔다"                  "$REG get --path '$WT' | grep -q '\"kind\": \"fix\"'"
  # ⚠️ 코디네이터 실측(2026-09-17) — 마커를 워크트리 안에 두면 게이트 제출이 「미커밋 변경」으로 멈춘다
  chk "[C10] 워크트리가 깨끗하다(git status 비어 있음)" \
      "[ -z \"\$(git -C '$WT' status --porcelain)\" ]"
  chk_not "[C10] 워크트리 안에 마커 파일이 없다"          "[ -e '$WT/.qa-batch-owner' ]"

  # [C7] 이미 있는 브랜치 — 아무것도 건드리지 않고 거부
  echo "고쳐 둔 것" > "$WT/lib/feature/mypage/ui/mypage_page.dart"
  BEFORE="$(md5 -q "$WT/lib/feature/mypage/ui/mypage_page.dart" 2>/dev/null || md5sum "$WT/lib/feature/mypage/ui/mypage_page.dart" | cut -d' ' -f1)"
  bash "$SETUP" fix/qa-demo >"$SB/again.out" 2>"$SB/again.err"; rc=$?
  AFTER="$(md5 -q "$WT/lib/feature/mypage/ui/mypage_page.dart" 2>/dev/null || md5sum "$WT/lib/feature/mypage/ui/mypage_page.dart" | cut -d' ' -f1)"
  chk "[C7] 이미 있는 브랜치는 exit≠0"                   "[ $rc -ne 0 ]"
  chk "[C7] 기존 워크트리 내용이 그대로다"               "[ '$BEFORE' = '$AFTER' ]"
  chk "[C7] 왜 멈췄는지 말해 준다"                       "grep -q '이미 있는 브랜치' '$SB/again.err'"
  chk "[C7] 거부할 땐 stdout 에 경로를 안 흘린다"        "[ ! -s '$SB/again.out' ]"

  # [C7] origin 에만 있는 브랜치(남의 작업일 수 있다)도 거부
  git -C "$SB/repo" branch -q other-side dev
  git -C "$SB/repo" push -q origin other-side
  git -C "$SB/repo" branch -qD other-side
  bash "$SETUP" other-side >/dev/null 2>"$SB/remote.err"; rc=$?
  chk "[C7] origin 에만 있는 브랜치도 거부"              "[ $rc -ne 0 ] && grep -q 'origin 에 이미' '$SB/remote.err'"

  # 보호 브랜치
  bash "$SETUP" dev >/dev/null 2>&1; chk "[C7] dev 는 거부"  "[ $? -ne 0 ]"
fi

# ──────────────────────────────────────────────────────────────── verify_stage
if [ "$WHAT" = "verify" ] || [ "$WHAT" = "all" ]; then
  echo "── verify_stage.sh ───────────────────────────────────────────"

  bash "$STAGE" --selftest-pure >/dev/null 2>&1 && ok "순수 판정기(이름 공간·목록 분해)" || no "순수 판정기(이름 공간·목록 분해)"

  # 합칠 브랜치 둘을 만든다(서로 다른 파일 — 충돌 없음)
  for n in a b; do
    git -C "$SB/repo" branch -q "fix/qa-stage-$n" dev
    git -C "$SB/repo" worktree add -q "$SB/wt-$n" "fix/qa-stage-$n" >/dev/null 2>&1
    echo "$n" > "$SB/wt-$n/lib/feature/mypage/ui/$n.dart"
    git -C "$SB/wt-$n" add -A >/dev/null; git -C "$SB/wt-$n" commit -qm "$n 수정"
  done

  bash "$STAGE" create --branches "fix/qa-stage-a,fix/qa-stage-b" --name qa-batch/verify-t1 --dry-run \
    >"$SB/stage_dry.out" 2>"$SB/stage_dry.err"
  chk "[C11] create --dry-run 은 브랜치를 안 만든다" "! git -C '$SB/repo' show-ref --verify --quiet refs/heads/qa-batch/verify-t1"

  STG="$(bash "$STAGE" create --branches "fix/qa-stage-a,fix/qa-stage-b" --name qa-batch/verify-t1 2>"$SB/stage.err")"
  rc=$?
  chk "[C11] create 성공(exit 0)"                        "[ $rc -eq 0 ] && [ -d '$STG' ]"
  chk "[C11] 두 브랜치 내용이 한 자리에 모였다"          "[ -f '$STG/lib/feature/mypage/ui/a.dart' ] && [ -f '$STG/lib/feature/mypage/ui/b.dart' ]"
  chk "[C11] 임시 통합 브랜치가 생겼다"                  "git -C '$SB/repo' show-ref --verify --quiet refs/heads/qa-batch/verify-t1"
  chk_not "[C11] 원격에 push 되지 않았다"                "git -C '$SB/origin.git' show-ref --verify --quiet refs/heads/qa-batch/verify-t1"
  chk "[C11] dev 는 그대로다(머지 안 함)" \
      "[ \"\$(git -C '$SB/repo' rev-parse dev)\" = \"\$(git -C '$SB/origin.git' rev-parse dev)\" ]"
  chk_not "[C11] dev 에 a.dart 가 들어가지 않았다"        "git -C '$SB/repo' cat-file -e dev:lib/feature/mypage/ui/a.dart"
  chk "[C11] 게이트를 안 부른다(로그에 local_ci 없음)"    "! grep -qi 'local_ci\|remote_ci' '$SB/stage.err'"
  chk "[C11] 무대가 깨끗하다(미커밋 없음)"               "[ -z \"\$(git -C '$STG' status --porcelain)\" ]"
  chk "[C11] 장부에 kind=verify 로 적혔다"               "$REG get --path '$STG' | grep -q '\"kind\": \"verify\"'"
  chk "[C11] 합친 개수를 정직하게 센다(2개)"             "grep -q '합침 2개' '$SB/stage.err'"
  # 무대에서 무심코 `git push` 하면 죽게 못을 박아 뒀다(원격에 무대가 나가면 안 된다)
  chk_not "[C11] 무대에서 그냥 push 하면 실패한다"       "git -C '$STG' push"

  # [C12] 남의 워크트리 — 장부에 없으니 안 지운다
  git -C "$SB/repo" branch -q someone-else dev
  git -C "$SB/repo" worktree add -q "$SB/repo-남의것" someone-else >/dev/null 2>&1
  bash "$STAGE" destroy --name "$SB/repo-남의것" >/dev/null 2>"$SB/foreign.err"; rc=$?
  chk "[C12] 장부에 없는 워크트리는 거부(exit≠0)"        "[ $rc -ne 0 ]"
  chk "[C12] 남의 워크트리가 그대로 남아 있다"           "[ -d '$SB/repo-남의것' ]"
  chk "[C12] 남의 브랜치도 그대로다"                     "git -C '$SB/repo' show-ref --verify --quiet refs/heads/someone-else"
  # ⚠️ '장부에 없다' 만 보면 안 된다 — 레지스트리도 같은 말을 해서, 소유 판정을 통째로 지워도
  #    이 검사가 초록이었다(실측 M4). verify_stage 의 판정만 내는 문구로 고정한다.
  chk "[C12] 소유 판정이 실제로 돌아 거부한다"           "grep -q '내가 만든 것이 아니라서' '$SB/foreign.err'"

  # [C12] 내 것은 지운다 — 워크트리 + 임시 브랜치 + 장부
  bash "$STAGE" destroy --name qa-batch/verify-t1 >/dev/null 2>"$SB/destroy.err"; rc=$?
  chk "[C12] 내 무대는 지워진다(exit 0)"                 "[ $rc -eq 0 ]"
  chk_not "[C12] 무대 디렉토리가 사라졌다"               "[ -d '$STG' ]"
  chk_not "[C12] 임시 브랜치가 사라졌다"                 "git -C '$SB/repo' show-ref --verify --quiet refs/heads/qa-batch/verify-t1"
  chk_not "[C12] 장부에서도 빠졌다"                      "$REG owns --path '$STG'"

  # [C17] 워크트리를 지운 **뒤** 그 몫의 DerivedData·소유 기기를 지운다(worktree_teardown.py) — 2026-09-30
  #   가짜 정리 스크립트가 «어느 스크립트가 · 무슨 명령을 · 어떤 대상으로 · 그때 워크트리가 이미 없었나 · --repo 가 무엇이었나»
  #   를 적는다. 진짜 정리 스크립트는 scripts/worktree_teardown.py --selftest 가 따로 잰다(여기서는 부르는 쪽의 계약만 본다).
  mk_td_stub() {   # $1 = 만들 경로 · $2 = 표지(어느 스크립트가 불렸나)
    mkdir -p "$(dirname "$1")"
    cat > "$1" <<FAKETD
#!/usr/bin/env python3
import os, sys
a = sys.argv[1:]
def opt(k):
    return a[a.index(k) + 1] if k in a and a.index(k) + 1 < len(a) else ""
wt = opt("--worktree")
with open(os.environ["FAKE_TEARDOWN_LOG"], "a") as f:
    f.write("%s|%s|%s|exists=%s|repo=%s\n" % ("$2", a[0], wt, os.path.exists(wt), opt("--repo")))
print("STDOUT-NOISE")
sys.exit(int(os.environ.get("FAKE_TEARDOWN_RC", "0")))
FAKETD
  }
  export FAKE_TEARDOWN_LOG="$SB/teardown_calls.log"
  : > "$FAKE_TEARDOWN_LOG"
  mk_td_stub "$SB/fake_teardown.py" "OVERRIDE"
  export QA_BATCH_TEARDOWN="$SB/fake_teardown.py"
  STG3="$(bash "$STAGE" create --branches "fix/qa-stage-a,fix/qa-stage-b" --name qa-batch/verify-t3 2>/dev/null)"
  bash "$STAGE" destroy --name qa-batch/verify-t3 --dry-run >"$SB/td_dry.out" 2>"$SB/td_dry.err"
  chk "[C17] destroy --dry-run 은 정리 대상을 보여 주려 plan 을 부른다"        "grep -q '^OVERRIDE|plan|${STG3}|' '$FAKE_TEARDOWN_LOG'"
  chk "[C17]   그때 --repo 로 이 저장소를 넘긴다"                              "grep -q '^OVERRIDE|plan|${STG3}|exists=True|repo=${SB}/repo\$' '$FAKE_TEARDOWN_LOG'"
  chk_not "[C17] destroy --dry-run 은 apply 를 부르지 않는다"                  "grep -q '|apply|' '$FAKE_TEARDOWN_LOG'"
  chk "[C17] destroy --dry-run 은 워크트리를 그대로 둔다"                      "[ -d '$STG3' ]"
  bash "$STAGE" destroy --name qa-batch/verify-t3 >"$SB/td_real.out" 2>"$SB/td_real.err"; rc=$?
  chk "[C17] destroy 는 워크트리를 지운 **뒤** apply 를 부른다(그때 이미 없었다)" "grep -q '^OVERRIDE|apply|${STG3}|exists=False|' '$FAKE_TEARDOWN_LOG'"
  chk "[C17]   그때도 --repo 로 이 저장소를 넘긴다"                             "grep -q '^OVERRIDE|apply|${STG3}|exists=False|repo=${SB}/repo\$' '$FAKE_TEARDOWN_LOG'"
  chk "[C17] 그리고 destroy 는 성공한다(exit 0)"                               "[ $rc -eq 0 ] && [ ! -d '$STG3' ]"
  chk_not "[C17] 워크트리가 아직 있는 동안에는 apply 를 부르지 않는다"          "grep -q '|apply|${STG3}|exists=True' '$FAKE_TEARDOWN_LOG'"
  chk "[C17] apply 는 한 번만 불린다"                                          "[ \"\$(grep -c '|apply|${STG3}|' '$FAKE_TEARDOWN_LOG')\" = 1 ]"
  chk "[C17] 어느 정리 스크립트를 썼는지 로그에 찍는다(엉뚱한 스크립트가 끼어도 알아챌 수 있게)"  "grep -q '정리 실행: ${SB}/fake_teardown.py' '$SB/td_real.err'"
  chk_not "[C17] 정리가 성공하면 경고가 없다"                                  "grep -q '끝나지 않았다' '$SB/td_real.err'"
  # 정리 스크립트의 출력은 stderr 로 보낸다 — destroy 의 표준출력을 호출자가 받아 쓸 수 있게
  chk "[C17] 정리 스크립트의 출력이 destroy 의 표준출력으로 새지 않는다"        "! grep -q 'STDOUT-NOISE' '$SB/td_real.out' && grep -q 'STDOUT-NOISE' '$SB/td_real.err'"
  STG4="$(bash "$STAGE" create --branches "fix/qa-stage-a,fix/qa-stage-b" --name qa-batch/verify-t4 2>/dev/null)"
  FAKE_TEARDOWN_RC=5 bash "$STAGE" destroy --name qa-batch/verify-t4 >/dev/null 2>"$SB/td_fail.err"; rc=$?
  chk "[C17] 정리 스크립트가 실패해도 destroy 는 성공한다(워크트리는 이미 지워졌다)" "[ $rc -eq 0 ] && [ ! -d '$STG4' ]"
  chk "[C17]   그때 종료코드를 담은 경고를 남긴다"                             "grep -q '끝나지 않았다(종료코드 5' '$SB/td_fail.err'"
  chk "[C17]   확인 방법(plan)을 알려 준다"                                    "grep -q 'plan --worktree ${STG4}' '$SB/td_fail.err'"
  # 남의 워크트리는 거부하고 정리도 부르지 않는다(destroy 가 «내 것» 판정을 통과한 뒤에만 부른다)
  bash "$STAGE" destroy --name "$SB/repo-남의것" >/dev/null 2>&1
  chk_not "[C17] 거부된 destroy(남의 워크트리)는 정리 스크립트를 부르지 않는다" "grep -q 'repo-남의것' '$FAKE_TEARDOWN_LOG'"
  # ── 정리 스크립트를 «찾는» 경로 — QA_BATCH_TEARDOWN 우회 없이 진짜 탐색을 탄다 ──
  unset QA_BATCH_TEARDOWN
  STG5="$(bash "$STAGE" create --branches "fix/qa-stage-a,fix/qa-stage-b" --name qa-batch/verify-t5 2>/dev/null)"
  bash "$STAGE" destroy --name qa-batch/verify-t5 >/dev/null 2>"$SB/td_none.err"; rc=$?
  chk "[C17] 정리 스크립트가 어디에도 없으면(옛 base 트리) 건너뛰고 destroy 는 성공한다" "[ $rc -eq 0 ] && [ ! -d '$STG5' ] && grep -q 'worktree_teardown.py 가 없어' '$SB/td_none.err'"
  git -C "$SB/repo" worktree add -q -b orch-t "$SB/repo-orch" dev >/dev/null 2>&1
  printf 'scripts/worktree_teardown.py\n' >> "$SB/repo/.git/info/exclude"   # 메인의 임시 스크립트가 미커밋 변경으로 잡히지 않게
  STG6="$(bash "$STAGE" create --branches "fix/qa-stage-a,fix/qa-stage-b" --name qa-batch/verify-t6 2>/dev/null)"
  mk_td_stub "$SB/repo/scripts/worktree_teardown.py" "MAIN"
  QA_BATCH_ROOT="$SB/repo-orch" bash "$STAGE" destroy --name qa-batch/verify-t6 >/dev/null 2>"$SB/td_fb.err"; rc=$?
  chk "[C17] 이 트리에 없고 메인 워크트리에 있으면 메인 것으로 넘어간다(옛 base 에서 잘린 트리)" "grep -q '^MAIN|apply|${STG6}|exists=False|repo=${SB}/repo-orch\$' '$FAKE_TEARDOWN_LOG'"
  chk "[C17]   그리고 destroy 는 성공한다"                                     "[ $rc -eq 0 ] && [ ! -d '$STG6' ]"
  STG7="$(bash "$STAGE" create --branches "fix/qa-stage-a,fix/qa-stage-b" --name qa-batch/verify-t7 2>/dev/null)"
  mk_td_stub "$SB/repo-orch/scripts/worktree_teardown.py" "ROOT"
  QA_BATCH_ROOT="$SB/repo-orch" bash "$STAGE" destroy --name qa-batch/verify-t7 >/dev/null 2>"$SB/td_root.err"; rc=$?
  chk "[C17] 이 트리에 있으면 그것을 쓴다(메인 것보다 먼저)"                    "grep -q '^ROOT|apply|${STG7}|exists=False|repo=${SB}/repo-orch\$' '$FAKE_TEARDOWN_LOG'"
  chk_not "[C17]   메인의 스크립트는 불리지 않는다"                             "grep -q '^MAIN|apply|${STG7}|' '$FAKE_TEARDOWN_LOG'"
  chk "[C17]   그리고 destroy 는 성공한다"                                     "[ $rc -eq 0 ] && [ ! -d '$STG7' ]"
  rm -f "$SB/repo/scripts/worktree_teardown.py"
  git -C "$SB/repo" worktree remove --force "$SB/repo-orch" >/dev/null 2>&1
  git -C "$SB/repo" branch -D orch-t >/dev/null 2>&1
  unset QA_BATCH_TEARDOWN FAKE_TEARDOWN_LOG FAKE_TEARDOWN_RC

  # [C12] kind=fix 는 워크트리만 지우고 **브랜치는 남긴다**(PR 이 그 브랜치를 쓴다)
  # 앞 단계가 죽어 이 디렉토리가 없으면 «조용히 0건» 이 아니라 실패다(2026-09-18 감사 F9).
  # ⚠️ `all` 일 때만 단언한다 — `verify` 단독 주행에선 setup 블록이 안 돌아 원래 없다.
  if [ "$WHAT" = "all" ] && [ ! -d "$SB/repo-qa-demo" ]; then
    no "[C12] setup 단계가 죽어 kind 검사를 못 돌렸다"
  fi
  if [ -d "$SB/repo-qa-demo" ]; then
    git -C "$SB/repo-qa-demo" checkout -q -- . 2>/dev/null
    bash "$STAGE" destroy --name fix/qa-demo >/dev/null 2>"$SB/destroy_fix.err"; rc=$?
    chk "[C12] 내가 만든 fix 워크트리는 지워진다"         "[ $rc -eq 0 ] && [ ! -d '$SB/repo-qa-demo' ]"
    chk "[C12] 그 브랜치는 남는다(PR 이 쓴다)"            "git -C '$SB/repo' show-ref --verify --quiet refs/heads/fix/qa-demo"
  fi

  # 장부 stale 정리 — 사람이 손으로 지운 경우
  bash "$SETUP" fix/qa-stale >/dev/null 2>&1
  rm -rf "$SB/repo-qa-stale"
  git -C "$SB/repo" worktree prune
  bash "$STAGE" list >/dev/null 2>&1
  chk_not "[C12] 사라진 워크트리는 장부에서 조용히 걷힌다" "$REG owns --path '$SB/repo-qa-stale'"

  # ── [C15] 장부는 여러 회차가 같이 쓴다 — «내가 만든 것» 만 지운다 (2026-09-18 run C) ──
  #    장부에 있다 == qa-batch 가 만들었다 일 뿐, 내가 만들었다가 아니다. 한쪽 주행의
  #    `destroy` 가 다른 쪽의 살아 있는 워크트리를 지우겠다고 답했다.
  OTHER="$(QA_BATCH_SESSION=other-run bash "$SETUP" fix/qa-otherrun --base origin/dev --no-push 2>/dev/null | tail -1)"
  chk "[C15] 다른 회차가 워크트리를 만들었다"            "[ -n '$OTHER' ] && [ -d '$OTHER' ]"
  # ⚠️ 회차 이름을 **안 준** 경우에도 등록에 소유자가 실려야 한다. 비어 있으면 정리 쪽 잠금이
  #    「모른다」로 넘겨 **아무나 지울 수 있다**(2026-09-20 run E 가 실물에서 그 상태를 찾았다).
  NOSESS="$( ( unset QA_BATCH_SESSION; bash "$SETUP" fix/qa-nosess --base origin/dev --no-push ) 2>/dev/null | tail -1)"
  chk "[C15] QA_BATCH_SESSION 을 안 줘도 등록에 소유자가 실린다" \
      "$REG get --path '$NOSESS' | python3 -c 'import json,sys; sys.exit(0 if json.load(sys.stdin).get(\"session\") else 1)'"
  git -C "$SB/repo" worktree remove --force "$NOSESS" >/dev/null 2>&1 || true
  $REG remove --path "$NOSESS" >/dev/null 2>&1 || true
  git -C "$SB/repo" branch -D fix/qa-nosess >/dev/null 2>&1 || true

  chk "[C15] 장부가 그 세션을 기억한다" \
      "$REG get --path '$OTHER' | grep -q '\"session\": \"other-run\"'"
  QA_BATCH_SESSION=me bash "$STAGE" destroy --name fix/qa-otherrun --dry-run >/dev/null 2>"$SB/other.err"; rc=$?
  chk "[C15] 다른 회차 것은 거부한다"                    "[ $rc -ne 0 ] && grep -q '다른 회차' '$SB/other.err'"
  chk "[C15] 그래도 안 지웠다"                           "[ -d '$OTHER' ]"
  # 회차 이름을 모르는 호출(= env.sh 를 source 안 했다)도 거부해야 한다. 예전 판은
  #   `[ -n "$SESS" ] && [ -n "$MY" ] && …` 라 **한쪽만 비어도 검사가 통째로 꺼졌다**
  #   (2026-09-20 적대 감사 M3 — 장부 권한만으로 남의 살아 있는 워크트리를 지울 수 있었다).
  ( unset QA_BATCH_SESSION; bash "$STAGE" destroy --name fix/qa-otherrun --dry-run ) >"$SB/nosess.out" 2>&1
  rcn=$?
  chk "[C15] 내 회차 이름을 모르면(env.sh 미source) 거부한다" "[ $rcn -ne 0 ]"
  chk "[C15]   그때 사유를 말한다"        "grep -q '회차 이름을 모른다' '$SB/nosess.out'"
  chk "[C15]   그리고 안 지웠다"          "[ -d '$OTHER' ]"
  QA_BATCH_SESSION=me bash "$STAGE" destroy --name fix/qa-otherrun --force >/dev/null 2>&1; rc=$?
  chk "[C15] --force 면 지운다(사람이 뜻을 밝혔다)"      "[ $rc -eq 0 ] && [ ! -d '$OTHER' ]"
  $REG remove --path "$OTHER" >/dev/null 2>&1 || true
  git -C "$SB/repo" branch -D fix/qa-otherrun >/dev/null 2>&1 || true
fi

# ───────────────────────────────────────────────────────────────────── env.sh
# 묶음 워크트리마다 «바깥 스냅샷» 파일이 갈리는지 본다(G38). 하나로 쓰던 판에서는 묶음 둘에
# 차례로 스냅샷을 찍으면 둘째가 첫째를 덮어, 첫 묶음의 대조가 남의 스냅샷을 보고 빨개졌다.
if [ "$WHAT" = "env" ] || [ "$WHAT" = "all" ]; then
  echo "── env.sh (바깥 스냅샷) ───────────────────────────────────────"

  # 오케스트레이터 트리의 원장은 추적 파일이다(실제 레포와 같게) — 그래야 3단계 도중의 원장 쓰기(F)가
  #   «바깥이 바뀌었다» 로 읽히는 옛 거짓 경보를 그대로 재현한다.
  mkdir -p "$SB/repo/docs/renew-guide/qa-cases"
  echo '{"schema_version": 1, "cases": []}' > "$SB/repo/docs/renew-guide/qa-cases/cases.json"
  git -C "$SB/repo" add docs >/dev/null 2>&1
  git -C "$SB/repo" commit -qm "모형 원장" >/dev/null 2>&1
  # env.sh 의 래퍼는 qab 처럼 «오케스트레이터 트리의» 스크립트를 부른다($ORCH/.claude/skills/qa-batch/scripts).
  #   모형 레포엔 그게 없으니 이 판의 스크립트 폴더를 링크로 건다(추적 안 되는 링크 하나라 대조엔 안 걸린다).
  mkdir -p "$SB/repo/.claude/skills/qa-batch"
  ln -s "$HERE" "$SB/repo/.claude/skills/qa-batch/scripts"
  # 묶음 둘(ea·eb)과 둘 다와 무관한 셋째 트리(ex) — ex 가 «바깥» 역할을 한다.
  for n in ea eb ex; do
    git -C "$SB/repo" branch -q "fix/qa-env-$n" dev 2>/dev/null
    git -C "$SB/repo" worktree add -q "$SB/wt-env-$n" "fix/qa-env-$n" >/dev/null 2>&1
  done
  mkdir -p "$SB/snap"
  # 사후 검사(audit)는 base 를 장부(`origin/dev@<sha>` 꼴)에서, 케이스를 원장(branch)에서 끌어온다 —
  #   setup_worktree.sh 가 만든 트리와 0b 의 set-branch 가 남기는 것과 같은 모양을 손으로 깐다.
  #   ex 는 장부에 안 올린다(이 회차 것이 아니다 — 같은 세션으로 올리면 «같은 회차 묶음» 으로 허용된다).
  ENV_BASE="$(git -C "$SB/repo" rev-parse dev)"
  for n in ea eb; do
    $REG add --path "$SB/wt-env-$n" --branch "fix/qa-env-$n" --kind fix --base "origin/dev@$ENV_BASE" \
      --session selftest >/dev/null 2>&1
  done
  printf '%s\n' '{"schema_version": 1, "cases": [{"id": "260001-env-a", "branch": "fix/qa-env-ea"},' \
    '{"id": "260001-env-b", "branch": "fix/qa-env-eb"}]}' > "$SB/repo/cases.json"

  # env.sh 는 블록마다 source 하는 물건이라, 시험도 한 셸 안에서 차례로 부른다.
  cat > "$SB/envdrv.sh" <<ENVDRV
#!/usr/bin/env bash
set -uo pipefail
export ORCH="$SB/repo"
export TMPDIR="$SB/snap"
export QA_BATCH_LEDGER="$SB/repo/cases.json"
source "$HERE/env.sh" >/dev/null 2>&1
A="$SB/wt-env-ea"; B="$SB/wt-env-eb"; X="$SB/wt-env-ex"
_snap_file "\$A" > "$SB/env.pathA"
_snap_file "\$B" > "$SB/env.pathB"
outside_snapshot "\$A" > "$SB/env.snapA.out" 2>&1
outside_snapshot "\$B" > "$SB/env.snapB.out" 2>&1
outside_unchanged "\$A" > "$SB/env.unchA.out" 2>&1; echo \$? > "$SB/env.unchA.rc"
outside_unchanged "\$B" > "$SB/env.unchB.out" 2>&1; echo \$? > "$SB/env.unchB.rc"
# 음성 대조 — 진짜로 바깥을 밟으면 빨개져야 한다(안 그러면 이 검사는 꺼진 것이다).
echo "남의 트리를 밟았다" > "\$X/lib/feature/mypage/ui/mypage_page.dart"
outside_unchanged "\$A" > "$SB/env.dirtyA.out" 2>&1; echo \$? > "$SB/env.dirtyA.rc"
git -C "\$X" checkout -q -- . 2>/dev/null
# 스냅샷을 안 찍은 묶음으로 대조하면 «없다» 로 멈춰야 한다(남의 파일을 대신 보지 않는다).
outside_unchanged "\$X" > "$SB/env.miss.out" 2>&1; echo \$? > "$SB/env.miss.rc"
# Orca 시험용 손잡이 — 켜져 있으면 preflight 가 멈춘다. UDID 가 비어 rc 는 어차피 1 이라 문구로 가른다.
( export QA_BATCH_ORCA=/nope; QA_BATCH_UDID=; qa_batch_env_check ) > "$SB/env.knob.out" 2>&1; echo \$? > "$SB/env.knob.rc"
( unset QA_BATCH_ORCA QA_BATCH_ORCA_STATE_DIR QA_BATCH_WORKER_RESULT QA_BATCH_ROLES QA_CASE_LOCK_DIR QA_CASE_TEST_CRASH QA_CASE_SEAL_BASE; QA_BATCH_UDID=; qa_batch_env_check ) > "$SB/env.noknob.out" 2>&1
# collect 의 결과 검증기 손잡이 — 켜진 채 회차를 돌면 가짜 검증기가 결과 JSON 을 통과시킨다
( export QA_BATCH_WORKER_RESULT=/nope-validator; QA_BATCH_UDID=; qa_batch_env_check ) > "$SB/env.knob2.out" 2>&1; echo \$? > "$SB/env.knob2.rc"
# 역할 표 손잡이 — 켜진 채 회차를 돌면 정본이 아닌 모델·effort 로 워커가 뜬다
( export QA_BATCH_ROLES=/nope-roles.json; QA_BATCH_UDID=; qa_batch_env_check ) > "$SB/env.knob3.out" 2>&1; echo \$? > "$SB/env.knob3.rc"
# 원장(qa_case.py) 시험용 손잡이 셋 — 켜진 채 회차를 돌면 락이 갈리거나, 쓰다 죽거나, 봉인 기준이 바뀐다
( export QA_CASE_LOCK_DIR=/nope-locks; QA_BATCH_UDID=; qa_batch_env_check ) > "$SB/env.knob4.out" 2>&1; echo \$? > "$SB/env.knob4.rc"
( export QA_CASE_TEST_CRASH=after_tmp; QA_BATCH_UDID=; qa_batch_env_check ) > "$SB/env.knob5.out" 2>&1; echo \$? > "$SB/env.knob5.rc"
( export QA_CASE_SEAL_BASE=origin/nope; QA_BATCH_UDID=; qa_batch_env_check ) > "$SB/env.knob6.out" 2>&1; echo \$? > "$SB/env.knob6.rc"
# ── 사후 검사가 audit 로 옮겨 간 뒤 — 래퍼 이름·인자는 그대로고, 분석 B §2-3 의 사각이 닫혔나
BASE="$ENV_BASE"; XHEAD="\$(git -C "\$X" rev-parse HEAD)"; BHEAD="\$(git -C "\$B" rev-parse HEAD)"
# 사각 A — 1단계 워커가 코드를 고치고 커밋했다(옛 wt_clean 은 status 만 봐서 통과했다)
echo "1단계 커밋" >> "\$A/lib/feature/mypage/ui/mypage_page.dart"; git -C "\$A" commit -qam "1단계에서 고쳤다"
wt_clean "\$A" > "$SB/env.A.out" 2>&1; echo \$? > "$SB/env.A.rc"
git -C "\$A" reset -q --hard "\$BASE"
# 사각 B — 1단계 워커가 원장을 고쳤다(옛 면제 접두가 qa-cases/ 전체라 원장도 면제됐다)
echo '{"hack": 1}' > "\$A/docs/renew-guide/qa-cases/cases.json"
wt_clean "\$A" > "$SB/env.B.out" 2>&1; echo \$? > "$SB/env.B.rc"
git -C "\$A" checkout -q -- docs
# 정상 진단 — 이 묶음 케이스 폴더에만 썼다(M11 거짓 경보가 돌아오면 안 된다)
mkdir -p "\$A/docs/renew-guide/qa-cases/260001-env-a"; echo "# 진단" > "\$A/docs/renew-guide/qa-cases/260001-env-a/case.md"
wt_clean "\$A" > "$SB/env.Aok.out" 2>&1; echo \$? > "$SB/env.Aok.rc"
rm -rf "\$A/docs/renew-guide/qa-cases/260001-env-a"
# 빈 경로 — 셋 다 거부한다(셸 상태는 호출 사이에 안 남아 \$WT 가 비어 온다 · H1)
wt_clean "" > "$SB/env.e1.out" 2>&1; echo \$? > "$SB/env.e1.rc"
outside_snapshot "" > "$SB/env.e2.out" 2>&1; echo \$? > "$SB/env.e2.rc"
outside_unchanged "" > "$SB/env.e3.out" 2>&1; echo \$? > "$SB/env.e3.rc"
# 사각 C — 남의 트리에 새(untracked) 파일(옛 대조는 --untracked-files=no 였다)
outside_snapshot "\$A" >/dev/null 2>&1; echo "새 파일" > "\$X/new_untracked.dart"
outside_unchanged "\$A" > "$SB/env.C.out" 2>&1; echo \$? > "$SB/env.C.rc"
rm -f "\$X/new_untracked.dart"
# 사각 D — 남의 트리에 커밋(옛 지문은 status 뿐이라 HEAD 이동을 못 봤다)
outside_snapshot "\$A" >/dev/null 2>&1; echo "남의 커밋" >> "\$X/pubspec.yaml"; git -C "\$X" commit -qam "남의 트리 커밋"
outside_unchanged "\$A" > "$SB/env.D.out" 2>&1; echo \$? > "$SB/env.D.rc"
git -C "\$X" reset -q --hard "\$XHEAD"
# 거짓 경보 F — 3단계 도중 오케스트레이터가 원장을 쓴다(add-block·resolve-block 은 정상 행위다)
outside_snapshot "\$A" >/dev/null 2>&1
echo '{"cases": [1]}' > "$SB/repo/docs/renew-guide/qa-cases/cases.json"
echo "# 갱신" > "$SB/repo/docs/renew-guide/qa-cases/cases-status.md"
outside_unchanged "\$A" > "$SB/env.F.out" 2>&1; echo \$? > "$SB/env.F.rc"
git -C "$SB/repo" checkout -q -- docs; rm -f "$SB/repo/docs/renew-guide/qa-cases/cases-status.md"
# 같은 회차 묶음 — eb 워커의 정상 커밋이 ea 의 대조를 울리면 안 된다(장부 세션이 같다)
outside_snapshot "\$A" >/dev/null 2>&1; echo "eb 수정" >> "\$B/pubspec.yaml"; git -C "\$B" commit -qam "eb 고침"
outside_unchanged "\$A" > "$SB/env.S.out" 2>&1; echo \$? > "$SB/env.S.rc"
git -C "\$B" reset -q --hard "\$BHEAD"
ENVDRV
  bash "$SB/envdrv.sh" >/dev/null 2>&1

  chk "[G38] 묶음마다 스냅샷 파일이 다르다" \
      "[ -s '$SB/env.pathA' ] && [ -s '$SB/env.pathB' ] && [ \"\$(cat '$SB/env.pathA')\" != \"\$(cat '$SB/env.pathB')\" ]"
  chk "[G38] 두 파일이 실제로 따로 쓰였다" \
      "[ -s \"\$(cat '$SB/env.pathA')\" ] && [ -s \"\$(cat '$SB/env.pathB')\" ]"
  chk "[G38] 첫 묶음이 자기 스냅샷을 본다(둘째가 덮지 않았다)" "[ \"\$(cat '$SB/env.unchA.rc')\" = '0' ]"
  chk "[G38] 둘째 묶음도 자기 스냅샷을 본다"                   "[ \"\$(cat '$SB/env.unchB.rc')\" = '0' ]"
  chk "[G38] 음성 대조 — 바깥이 진짜 바뀌면 거부한다"          "[ \"\$(cat '$SB/env.dirtyA.rc')\" != '0' ]"
  chk "[G38] 스냅샷 없는 묶음은 «없다» 로 멈춘다"              "[ \"\$(cat '$SB/env.miss.rc')\" != '0' ]"
  chk "[G38]   그때 어느 자리를 찾았는지 말한다"               "grep -q '찾은 자리' '$SB/env.miss.out'"
  chk "[ORCA] 시험용 손잡이(QA_BATCH_ORCA)가 켜져 있으면 preflight 가 멈추고 이름을 댄다" \
      "[ \"\$(cat '$SB/env.knob.rc')\" != '0' ] && grep -q 'QA_BATCH_ORCA=/nope' '$SB/env.knob.out'"
  chk_not "[ORCA]   꺼져 있으면 그 경고를 안 낸다(음성 대조)"   "grep -q 'QA_BATCH_ORCA' '$SB/env.noknob.out'"
  chk "[ORCA] 결과 검증기 손잡이(QA_BATCH_WORKER_RESULT)가 켜져 있으면 preflight 가 멈추고 이름을 댄다" \
      "[ \"\$(cat '$SB/env.knob2.rc')\" != '0' ] && grep -q 'QA_BATCH_WORKER_RESULT=/nope-validator' '$SB/env.knob2.out'"
  chk_not "[ORCA]   꺼져 있으면 그 경고를 안 낸다(음성 대조)"   "grep -q 'QA_BATCH_WORKER_RESULT' '$SB/env.noknob.out'"
  chk "[ORCA] 역할 표 손잡이(QA_BATCH_ROLES)가 켜져 있으면 preflight 가 멈추고 이름을 댄다" \
      "[ \"\$(cat '$SB/env.knob3.rc')\" != '0' ] && grep -q 'QA_BATCH_ROLES=/nope-roles.json' '$SB/env.knob3.out'"
  chk_not "[ORCA]   꺼져 있으면 그 경고를 안 낸다(음성 대조)"   "grep -q 'QA_BATCH_ROLES' '$SB/env.noknob.out'"
  chk "[LEDGER] 원장 락 자리 손잡이(QA_CASE_LOCK_DIR)가 켜져 있으면 preflight 가 멈추고 이름을 댄다" \
      "[ \"\$(cat '$SB/env.knob4.rc')\" != '0' ] && grep -q 'QA_CASE_LOCK_DIR=/nope-locks' '$SB/env.knob4.out'"
  chk_not "[LEDGER]   꺼져 있으면 그 경고를 안 낸다(음성 대조)" "grep -q 'QA_CASE_LOCK_DIR' '$SB/env.noknob.out'"
  chk "[LEDGER] 쓰다 죽는 손잡이(QA_CASE_TEST_CRASH)가 켜져 있으면 preflight 가 멈추고 이름을 댄다" \
      "[ \"\$(cat '$SB/env.knob5.rc')\" != '0' ] && grep -q 'QA_CASE_TEST_CRASH=after_tmp' '$SB/env.knob5.out'"
  chk_not "[LEDGER]   꺼져 있으면 그 경고를 안 낸다(음성 대조)" "grep -q 'QA_CASE_TEST_CRASH' '$SB/env.noknob.out'"
  chk "[LEDGER] 봉인 기준 손잡이(QA_CASE_SEAL_BASE)가 켜져 있으면 preflight 가 멈추고 이름을 댄다" \
      "[ \"\$(cat '$SB/env.knob6.rc')\" != '0' ] && grep -q 'QA_CASE_SEAL_BASE=origin/nope' '$SB/env.knob6.out'"
  chk_not "[LEDGER]   꺼져 있으면 그 경고를 안 낸다(음성 대조)" "grep -q 'QA_CASE_SEAL_BASE' '$SB/env.noknob.out'"
  # 사후 검사(audit) — 사각 A·B·C·D 는 잡고, 정상 진단·오케스트레이터 원장(F)·같은 회차 묶음은 통과
  chk "[AUDIT] 사각 A — 1단계에서 커밋한 코드를 wt_clean 이 잡는다"       "[ \"\$(cat '$SB/env.A.rc')\" = '1' ] && grep -q 'mypage_page.dart' '$SB/env.A.out'"
  chk "[AUDIT] 사각 B — 1단계에서 고친 원장을 wt_clean 이 잡는다"         "[ \"\$(cat '$SB/env.B.rc')\" = '1' ] && grep -q 'cases.json' '$SB/env.B.out'"
  chk "[AUDIT] 이 묶음 케이스 폴더에만 쓴 진단은 통과한다(M11)"            "[ \"\$(cat '$SB/env.Aok.rc')\" = '0' ]"
  chk "[AUDIT] 빈 경로 — wt_clean 이 거부한다(H1)"                        "[ \"\$(cat '$SB/env.e1.rc')\" != '0' ] && grep -q 'WT 가 비었다' '$SB/env.e1.out'"
  chk "[AUDIT] 빈 경로 — outside_snapshot 이 거부한다"                    "[ \"\$(cat '$SB/env.e2.rc')\" != '0' ] && grep -q 'WT 가 비었다' '$SB/env.e2.out'"
  chk "[AUDIT] 빈 경로 — outside_unchanged 가 거부한다"                   "[ \"\$(cat '$SB/env.e3.rc')\" != '0' ] && grep -q 'WT 가 비었다' '$SB/env.e3.out'"
  chk "[AUDIT] 사각 C — 남의 트리의 새 파일을 잡고 파일 이름을 댄다"        "[ \"\$(cat '$SB/env.C.rc')\" = '1' ] && grep -q 'new_untracked.dart' '$SB/env.C.out'"
  chk "[AUDIT] 사각 D — 남의 트리의 커밋(HEAD 이동)을 잡는다"              "[ \"\$(cat '$SB/env.D.rc')\" = '1' ] && grep -q 'HEAD' '$SB/env.D.out'"
  chk "[AUDIT] 거짓 경보 F — 오케스트레이터의 원장 쓰기는 통과한다"        "[ \"\$(cat '$SB/env.F.rc')\" = '0' ] && grep -q '허용' '$SB/env.F.out'"
  chk "[AUDIT] 같은 회차 묶음(장부 세션)의 커밋은 통과한다"                "[ \"\$(cat '$SB/env.S.rc')\" = '0' ]"
fi

# ⚠️ **커버리지 단언.** 이게 없으면 `selftest_worktree.sh setup-all`(오타) 같은 인자에 두 블록이
#    다 안 돌고 «PASS — 통과 0 · 실패 0» 이 초록으로 나간다 — 검사가 대상을 못 찾은 상태와 문제가
#    없는 상태가 같은 색이 된다(AGENTS.md · 2026-09-18 감사가 실제로 잡았다).
case "$WHAT" in
  # ⚠️ **현재 실제 건수.** 느슨하게 두면 검사 여럿이 사라져도 통과한다 —
  #    2026-09-20 감사: 24 라면 C13(5건)+C14(6건)을 통째로 지워도 setup 이 초록이었다.
  setup)  MIN=45 ;;   # 2026-11-25 .worktreeinclude 목록 +1 · 빈 목록 거부 +2
  verify) MIN=53 ;;
  env)    MIN=29 ;;   # 2026-10-17 사후 검사(audit) +10 · 결과 검증기·역할 표 손잡이 +4 · 원장 손잡이 셋 +6
  all)    MIN=129 ;;
  *) echo "[selftest_worktree] ✗ 모르는 인자: ${WHAT} — setup | verify | env | all" >&2; exit 2 ;;
esac
RAN=$((PASS + FAIL))
if [ "$RAN" -lt "$MIN" ]; then
  echo "[selftest_worktree] ✗ ${WHAT} 는 최소 ${MIN}건이 돌아야 하는데 ${RAN}건만 돌았다 —" \
       "앞 단계가 죽어 검사가 통째로 건너뛰었을 수 있다" >&2
  FAIL=$((FAIL + 1))
fi

echo "[selftest_worktree] $( [ $FAIL -eq 0 ] && echo PASS || echo FAIL ) — 통과 $PASS · 실패 $FAIL (최소 $MIN)"
[ $FAIL -eq 0 ]
