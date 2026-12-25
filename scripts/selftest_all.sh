#!/usr/bin/env bash
# flutter-dart/ 와 scripts/ 의 자기검증을 전부 돌리고 scripts/selftest.expected 와 대조한다.
#
#   scripts/selftest_all.sh            돌리고, 기대와 다르면 1 로 끝난다
#   scripts/selftest_all.sh --update   지금 결과를 기대 파일로 쓴다(왜 바뀌었는지 커밋에 적는다)
#   scripts/selftest_all.sh --tree DIR 다른 작업 트리를 돌린다(변경 전후를 비교할 때)
#
# 기대 파일의 줄은 "종료코드 경로" 다. 종료코드가 0 이 아닌 줄은 «원본 앱 레포 밖에서는 돌지 않는다» 고
# 알려진 검사다(flutter-dart/docs/QA-GENERALIZE.md). 그 줄이 0 으로 바뀌면 기대 파일을 갱신해 잠근다.
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
TREE="$REPO"; UPDATE=0
while [ "$#" -gt 0 ]; do
  case "$1" in
    --update) UPDATE=1 ;;
    --tree)   TREE="$(cd "$2" && pwd -P)"; shift ;;
    *) echo "알 수 없는 옵션: $1" >&2; exit 2 ;;
  esac
  shift
done
EXPECTED="$REPO/scripts/selftest.expected"
OUT="$(mktemp)"; trap 'rm -f "$OUT"' EXIT

run() {  # run <이름> <명령…> — 5분 안에 끝나지 않으면 실패로 센다
  local name="$1"; shift; local out rc
  out="$(cd "$TREE" && perl -e 'alarm 300; exec @ARGV' "$@" 2>&1)"; rc=$?
  printf '%s %s\t%s\n' "$rc" "$name" "$(printf '%s' "$out" | tail -1 | cut -c1-100)" >> "$OUT"
}

cd "$TREE" || exit 2
while IFS= read -r f; do
  if grep -qE "^[^#]*['\"]--selftest['\"]" "$f"; then run "$f" python3 "$f" --selftest &
  else run "$f" python3 "$f" selftest & fi
done < <(grep -rlE 'selftest' --include='*.py' flutter-dart scripts | sort)
for s in flutter-dart/skills/qa-batch/scripts/preflight.sh; do [ -f "$s" ] && run "$s" bash "$s" --selftest & done
[ -f flutter-dart/skills/qa-batch/scripts/selftest_worktree.sh ] && run flutter-dart/skills/qa-batch/scripts/selftest_worktree.sh bash flutter-dart/skills/qa-batch/scripts/selftest_worktree.sh all &
wait
find "$TREE/flutter-dart" "$TREE/scripts" -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null

sort -k2 "$OUT" -o "$OUT"
cat "$OUT"
if [ "$UPDATE" -eq 1 ]; then
  cut -f1 "$OUT" > "$EXPECTED"; echo "[selftest_all] 기대 파일을 썼다: ${EXPECTED#$REPO/}"; exit 0
fi
if diff <(cut -f1 "$OUT") "$EXPECTED" > /dev/null; then
  echo "[selftest_all] PASS ($(grep -c '^0 ' "$OUT") 통과 · $(grep -vc '^0 ' "$OUT") 알려진 실패)"
else
  echo "[selftest_all] FAIL — 기대와 다르다(< 지금 · > 기대)"; diff <(cut -f1 "$OUT") "$EXPECTED"; exit 1
fi
