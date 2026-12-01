#!/usr/bin/env bash
# preflight.sh — qa-batch 0단계 preflight 를 «첫 실패에서 멈추는» 한 명령으로 돈다(P1-7).
#
# 왜 스크립트인가: SKILL.md §0 의 블록은 자기검증 줄들이 `&&` 로 묶이지 않아서, 앞 검사가 실패해도 다음 줄로
# 넘어가고 블록의 종료코드는 마지막 줄(환경 검사)의 것이었다. 2026-10-17 가짜 트리로 zsh·bash 양쪽에서 재현했다 —
# intake·worktree_registry·gate_batch 자기검증이나 원장 selftest 를 실패시켜도 뒤 검사가 다 불리고 블록은 0 이었다.
# 화면에는 실패 줄이 있지만 «종료코드 0 · 마지막 줄 ✓ 기기» 를 보고 다음 단계로 가기 쉽다. 그리고 블록이 7KB 남짓을
# 화면에 쏟아서 오케스트레이터가 그것을 다 읽었다. 이 스크립트는 같은 검사를 같은 순서로 돌리되, 첫 실패에서 멈추고
# 비0 으로 끝나며, 성공한 검사는 한 줄씩만 찍는다.
#
#   bash .claude/skills/qa-batch/scripts/preflight.sh               # QA_BATCH_UDID·QA_BATCH_LEDGER 를 export 한 셸에서
#   bash .claude/skills/qa-batch/scripts/preflight.sh --print-orch  # 어느 트리를 검사할지만 찍는다
#   bash .claude/skills/qa-batch/scripts/preflight.sh --selftest
#
# 검사(순서 그대로 · 하나도 빼지 않는다 — 1~8 과 10 은 SKILL.md §0 블록, 11 은 그 아래 «대상은 이 문을 지나게» 블록):
#    1 원장 자기검증          qc --file "$LEDGER" selftest
#    2 원장 검증              qc --file "$LEDGER" validate
#    3 묶기 자기검증          qab plan_batches.py --selftest
#    4 워크트리·무대·env.sh   qabsh selftest_worktree.sh all
#    5 일괄 접수 자기검증     qab intake.py --selftest
#    6 소유 장부 자기검증     qab worktree_registry.py --selftest
#    7 Orca 래퍼 자기검증     qab orca_batch.py --selftest
#    8 게이트 래퍼 자기검증   qab gate_batch.py --selftest
#    9 증거 회수 자기검증     qab collect_evidence.py --selftest      ← 새로 더함(5.5 증거 수집이 이것에 기댄다)
#   10 환경 검사              qa_batch_env_check                    (위험 환경변수 · 이 회차 기기 UDID 실재·부팅)
#   11 대상 적격              qc --file "$LEDGER" batch-candidates --json   (건수·id 한 줄 + 그 아래 «이미 dev 에 있다» 전부와
#                             제외 사유 — 사유는 12줄까지, 넘치면 사유별로 묶는다)
#
# 기기와 원장 값은 지금처럼 환경변수(QA_BATCH_UDID · QA_BATCH_LEDGER)와 env.sh 로 받는다. env.sh 는 이 파일 옆의 것을
# source 하고, 검사할 트리(ORCH)는 env.sh 와 같은 규칙으로 정한다 — 이미 export 돼 있으면 그것, 아니면 이 파일이 든
# 트리(지금 셸의 cwd 와 상관없다). 첫 줄에 트리·원장·기기를 찍는다.
#
# ⚠️ 캐시는 하지 않는다 — 매번 다 돈다. 지금 preflight 는 약 45초이고 출력은 7KB 남짓이라 결과를 재사용해 얻는 것이
#    작다. 반대로 오래된 결과를 재사용할 위험은 크다 — 자기검증은 «지금 이 작업 트리» 를 보는 것이 목적이고(경위
#    S0918-selftest), 원장 validate · batch-candidates · 위험 환경변수 · UDID 는 회차마다 값이 바뀐다. 캐시를 맞게 하려면
#    스크립트·픽스처·SKILL.md·원장 스크립트의 내용 해시, python·bash·git 판, 환경변수를 다 키로 묶고 그 의존 집합이
#    빠짐없다는 것을 따로 증명해야 하는데(분석 C §5) 그 증명이 아직 없다.
#
# exit: 0 전부 통과 · 1 어느 검사가 실패했다(그 자리에서 멈춘다 · 뒤 검사는 안 돌린다) · 2 사용법
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
SELF="${HERE}/$(basename "${BASH_SOURCE[0]}")"
SELF_TREE="$(cd "${HERE}/../../../.." && pwd -P)"
TOTAL=11

# preflight 가 돌리는 qa-batch 자기검증과, 돌리지 않는 진입점의 사유. 자기검증(--selftest)이 이 디렉토리를 훑어
# «--selftest 진입점이 있는 파일은 전부 둘 중 하나에 있다» 를 본다 — 새 도구가 조용히 preflight 밖에 남지 않게.
PREFLIGHT_SELFTESTS="plan_batches.py selftest_worktree.sh intake.py worktree_registry.py orca_batch.py gate_batch.py collect_evidence.py"
PREFLIGHT_EXEMPT="preflight.sh:자기_자신 setup_worktree.sh:selftest_worktree.sh_all_이_돌린다 verify_stage.sh:selftest_worktree.sh_all_이_돌린다 run_manifest.py:게이트(local_ci.sh)가_돌린다 run_metrics.py:게이트(local_ci.sh)가_돌린다 prescan_audit.py:게이트(local_ci.sh)가_돌린다 worker_result.py:게이트(local_ci.sh)가_돌린다 context_pack.py:게이트(local_ci.sh)가_돌린다 brief.py:게이트(local_ci.sh)가_돌린다 scenario_input.py:게이트(local_ci.sh)가_돌린다 verify_roles.py:게이트(local_ci.sh)가_돌린다 verify_skill_rules.py:게이트(local_ci.sh)가_돌린다"

REJECT_LINES=12   # 11번의 제외 사유 줄 상한 — 넘치면 사유별로 묶는다. «이미 dev 에 있다» 줄은 상한 밖이라 하나도 안 뺀다

candidates() {   # 11 — 대상 적격. 첫 줄은 건수·id, 그 아래 «이미 dev 에 있다»(전부)와 제외 사유(상한 안에서 묶는다)
  # ⚠️ 옛 블록은 batch-candidates 를 사람이 읽는 꼴로 찍어서 «그 브랜치는 이미 dev 에 있다» 표시와 제외 사유가 화면에
  #    보였다. 이미 고쳐진 케이스가 묶음에 들어가는 사고(run D)를 막는 장치라, 한 줄 요약으로 접으면서 버리면 안 된다
  #    (2026-10-17 격리 검증 M2). 그래서 요약 줄 아래에 그 둘을 덧붙인다(step 이 ✓ 줄 바로 아래에 6칸 들여 찍는다).
  local js
  js="$(qc --file "$LEDGER" batch-candidates --json)" || return $?
  printf '%s' "$js" | python3 -c '
import json, sys
extra, limit, ledger = sys.argv[1], int(sys.argv[2]), sys.argv[3]
d = json.load(sys.stdin)
el, rj = d.get("eligible"), d.get("rejected")
if not isinstance(el, list) or not isinstance(rj, list):
    sys.exit("batch-candidates --json 에 eligible·rejected 배열이 없다")
ids = [str(e.get("id")) for e in el if isinstance(e, dict)]
merged = [str(e.get("id")) for e in el if isinstance(e, dict) and e.get("branch_merged") is True]
if ids:
    tail = " — " + ", ".join(ids[:20]) + (" …" if len(ids) > 20 else "")
else:
    tail = " — 0건이다. 이번 회차가 신고로 들어왔으면 §0-pre(intake.py)로 간다"
mtag = " · 이미 dev 에 있다 %d건" % len(merged) if merged else ""
print("✓ 적격 %d건 · 제외 %d건%s%s" % (len(el), len(rj), mtag, tail))
lines = []
for i in merged:      # 상한 없이 전부 낸다
    lines.append("⚠️ 이미 dev 에 있다: %s — 원장이 코드보다 뒤처졌는지 0a 선스캔 전에 코드를 보고, 이미 고쳐졌으면 묶음이 "
                 "아니라 B5·B6 로 보낸다(하드 필터가 아니라 경고다)" % i)
rows = [(str(r.get("id")), str(r.get("why") or "사유 없음")) for r in rj if isinstance(r, dict)]
if len(rows) <= limit:
    lines += ["· 제외 %s — %s" % (cid, why) for cid, why in rows]
else:
    groups = {}
    for cid, why in rows:
        groups.setdefault(why, []).append(cid)
    order = sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    head, rest = (order[:limit - 1], order[limit - 1:]) if len(order) > limit else (order, [])
    for why, cids in head:
        more = " 외 %d건" % (len(cids) - 5) if len(cids) > 5 else ""
        lines.append("· 제외 %d건 · %s — %s%s" % (len(cids), why, ", ".join(cids[:5]), more))
    if rest:
        lines.append("· 그 밖 사유 %d가지 · %d건 — 전체는 qc --file \"%s\" batch-candidates" % (
            len(rest), sum(len(c) for _w, c in rest), ledger))
with open(extra, "w", encoding="utf-8") as fh:
    fh.write("".join(x + "\n" for x in lines))
' "${tmp}/extra" "${REJECT_LINES}" "${LEDGER}"
}

run_preflight() {
  export ORCH="${ORCH:-$SELF_TREE}"
  # shellcheck source=/dev/null
  source "${HERE}/env.sh" || { echo "⛔ [preflight] env.sh 를 못 읽었다(${HERE}/env.sh)"; return 1; }
  export QA_BATCH_UDID="${QA_BATCH_UDID:-}"     # ← 사람이 정해서 넣는다. 비었으면 10 에서 멈춘다
  local tmp n=0 t0=$SECONDS
  tmp="$(mktemp -d "${TMPDIR:-/tmp}/qa-batch-preflight.XXXXXX")" || { echo "⛔ [preflight] 임시 폴더를 못 만들었다"; return 1; }
  echo "[preflight] 트리 ${ORCH} · 원장 ${LEDGER} · 기기 ${QA_BATCH_UDID:-(없음)}"

  step() {        # step <설명> <명령…> — 출력은 파일로 받고, 성공이면 한 줄, 실패면 꼬리 20줄을 보이고 멈춘다
    n=$((n + 1))
    local label="$1" s=$SECONDS rc detail
    shift
    : > "${tmp}/extra"            # 검사가 ✓ 줄 아래에 덧붙일 줄(11번의 «이미 dev»·제외 사유)
    "$@" > "${tmp}/out" 2>&1
    rc=$?
    if [ "${rc}" -ne 0 ]; then
      echo "  ✗ [${n}/${TOTAL}] ${label} — 종료코드 ${rc}"
      tail -20 "${tmp}/out" | sed 's/^/      /'
      echo "⛔ [preflight] 실패 — 사람에게 알리고 여기서 멈춘다(${n} 뒤의 검사는 돌리지 않았다). 다시 볼 명령: $*"
      return 1
    fi
    detail="$(grep -E 'PASS|✓' "${tmp}/out" | tail -1)"
    echo "  ✓ [${n}/${TOTAL}] ${label} ($((SECONDS - s))초)${detail:+ — ${detail}}"
    if [ -s "${tmp}/extra" ]; then sed 's/^/      /' "${tmp}/extra"; fi
    return 0
  }

  local rc=0
  step "원장 자기검증 (qa_case.py selftest)"                        qc --file "$LEDGER" selftest \
  && step "원장 검증 (qa_case.py validate)"                         qc --file "$LEDGER" validate \
  && step "묶기 자기검증 (plan_batches.py)"                         qab plan_batches.py --selftest \
  && step "워크트리·무대·env.sh 자기검증 (selftest_worktree.sh all)" qabsh selftest_worktree.sh all \
  && step "일괄 접수 자기검증 (intake.py)"                          qab intake.py --selftest \
  && step "소유 장부 자기검증 (worktree_registry.py)"               qab worktree_registry.py --selftest \
  && step "Orca 래퍼 자기검증 (orca_batch.py)"                      qab orca_batch.py --selftest \
  && step "게이트 래퍼 자기검증 (gate_batch.py)"                    qab gate_batch.py --selftest \
  && step "증거 회수 자기검증 (collect_evidence.py)"                qab collect_evidence.py --selftest \
  && step "환경 검사 (위험 환경변수 · 이 회차 기기)"                qa_batch_env_check \
  && step "대상 적격 (batch-candidates)"                            candidates \
  || rc=1
  rm -rf "${tmp}"
  [ "${rc}" -eq 0 ] || return 1
  if [ "${n}" -ne "${TOTAL}" ]; then      # 검사 줄이 빠지면 «다 통과» 로 끝나지 않게 — 돈 수를 센다
    echo "⛔ [preflight] 검사가 ${n}개만 돌았다(${TOTAL}개여야 한다) — preflight.sh 의 검사 줄이 빠졌다"
    return 1
  fi
  echo "✓ [preflight] 통과 (${n}/${TOTAL} · $((SECONDS - t0))초)"
}

# ──────────────────────────────────────────────────────────────── 자기검증
selftest() {
  local SB PASS=0 FAIL=0 MIN=70
  # ⚠️ mktemp 실패를 `cd` 로 감싸면 안 된다 — 빈 값이면 `cd ""` 가 제자리에서 성공해 SB 가 지금 폴더(레포)가
  #   되고, 아래 트랩이 그 폴더를 지운다. `mktemp -t 이름` 은 macOS 만 받고 GNU 는 거절해서 리눅스에서
  #   실제로 레포가 통째로 지워졌다(2026-10-22). 템플릿을 경로째 주고, 실패하면 아무것도 지우지 않고 멈춘다.
  SB="$(mktemp -d "${TMPDIR:-/tmp}/qa_batch_preflight_selftest.XXXXXX")" || { echo "[preflight] 임시 폴더를 못 만들었다" >&2; return 2; }
  SB="$(cd "${SB}" && pwd -P)" || return 2
  trap "rm -rf '${SB}'" EXIT      # 지금 값으로 박는다 — 함수가 끝난 뒤 트랩이 돌 때 지역 변수는 없다(set -u)
  ok() { PASS=$((PASS + 1)); }
  no() { FAIL=$((FAIL + 1)); printf '   ✗ %s\n' "$1"; }
  chk() { if eval "$2" >/dev/null 2>&1; then ok; else no "$1"; fi; }

  # 가짜 트리 — 원장 스크립트·qa-batch 자기검증·xcrun 을 가짜로 둔다. 불린 순서를 CALLS 에 적고, FAKE_FAIL 이 이름과
  #   맞으면 실패한다. 진짜 원장·~/.cache/qa-batch·기기·게이트를 안 건드린다(HOME 도 임시 폴더다).
  local O="${SB}/orch" PY
  PY="$(command -v python3)"
  mkdir -p "${O}/.claude/skills/qa-defect-loop/scripts" "${O}/.claude/skills/qa-batch/scripts" "${SB}/bin" "${SB}/home" "${SB}/tmp"
  git init -q "${O}"
  local f d
  for f in plan_batches.py intake.py worktree_registry.py orca_batch.py gate_batch.py collect_evidence.py qa_case.py; do
    case "${f}" in qa_case.py) d="${O}/.claude/skills/qa-defect-loop/scripts" ;; *) d="${O}/.claude/skills/qa-batch/scripts" ;; esac
    cat > "${d}/${f}" <<PYEOF
import json, os, sys
name = "${f}"
if name == "qa_case.py":
    name += ":" + (sys.argv[3] if len(sys.argv) > 3 else "?")
with open(os.environ["CALLS"], "a") as fh:
    fh.write(name + "\n")
if name == os.environ.get("FAKE_FAIL"):
    print("FAKE FAIL " + name)
    sys.exit(1)
if name == "qa_case.py:batch-candidates":
    mode = os.environ.get("FAKE_BC", "ok")
    if mode == "rc":
        sys.exit(3)
    if mode == "bad":
        print("{깨진 JSON")
        sys.exit(0)
    if mode == "many":       # 이미 dev 에 있는 적격 25 · 제외 45(사유 17가지) — 줄 수를 묶어도 «이미 dev» 는 다 보인다
        el = [{"id": f"m{i:02d}", "branch_merged": True} for i in range(1, 26)] + [{"id": "n1", "branch_merged": False},
                                                                                  {"id": "n2", "branch_merged": None}]
        rj = ([{"id": f"p{i:02d}", "why": "parked — 사람이 다시 열어야 한다"} for i in range(20)]
              + [{"id": f"f{i:02d}", "why": "이미 fixed — 남은 것은 검증·보고서다"} for i in range(10)]
              + [{"id": f"s{i:02d}", "why": f"STOP: 재현 {i + 2}회 실패"} for i in range(15)])
        print(json.dumps({"eligible": el, "rejected": rj}, ensure_ascii=False))
        sys.exit(0)
    print(json.dumps({"eligible": [{"id": "c1", "branch_merged": False}, {"id": "c2", "branch_merged": True},
                                   {"id": "c4", "branch_merged": None}],
                      "rejected": [{"id": "c3", "why": "parked — 사람이 다시 열어야 한다"},
                                   {"id": "c5", "why": "STOP: ⛔BLOCK 미해소 (B3-1)"}]}, ensure_ascii=False))
    sys.exit(0)
print("[fake] " + name + " selftest PASS")
PYEOF
  done
  cat > "${O}/.claude/skills/qa-batch/scripts/selftest_worktree.sh" <<'SHEOF'
echo "selftest_worktree.sh:$1" >> "${CALLS}"
[ "selftest_worktree.sh:$1" = "${FAKE_FAIL:-}" ] && { echo "FAKE FAIL selftest_worktree.sh:$1"; exit 1; }
echo "[fake] selftest_worktree PASS"
SHEOF
  cat > "${SB}/bin/xcrun" <<'SHEOF'
#!/usr/bin/env bash
case "${FAKE_SIM:-booted}" in
  booted)   echo "    iPhone 17 (SIM-UDID-1) (Booted)" ;;
  shutdown) echo "    iPhone 17 (SIM-UDID-1) (Shutdown)" ;;
  none)     echo "    iPhone 17 (SIM-OTHER) (Booted)" ;;
esac
SHEOF
  chmod +x "${SB}/bin/xcrun"
  echo '{"schema_version": 1, "cases": []}' > "${SB}/cases.json"

  run_pf() {   # run_pf <이름> [VAR=값 …] — 깨끗한 환경에서 preflight 를 돌려 출력·종료코드·불린 순서를 남긴다
    local name="$1"
    shift
    : > "${SB}/calls.${name}"
    ( cd "${SB}" && env -i PATH="${SB}/bin:$(dirname "${PY}"):/usr/bin:/bin" HOME="${SB}/home" TMPDIR="${SB}/tmp" \
        ORCH="${O}" QA_BATCH_LEDGER="${SB}/cases.json" QA_BATCH_UDID=SIM-UDID-1 CALLS="${SB}/calls.${name}" "$@" \
        bash "${SELF}" > "${SB}/out.${name}" 2>&1; echo "$?" > "${SB}/rc.${name}" )
  }
  calls_of() { tr '\n' ' ' < "${SB}/calls.$1" | sed 's/ $//'; }

  local ALL="qa_case.py:selftest qa_case.py:validate plan_batches.py selftest_worktree.sh:all intake.py worktree_registry.py orca_batch.py gate_batch.py collect_evidence.py qa_case.py:batch-candidates"

  # [P1] 전부 통과 — 0 · 이 순서 그대로 다 불린다 · 한 줄씩(머리 + 11 + 끝)
  run_pf all
  chk "[P1] 전부 통과인데 0 이 아니다" "[ \"\$(cat '${SB}/rc.all')\" = 0 ]"
  chk "[P1] 검사 순서가 원래 preflight 와 다르다(빠지거나 바뀌었다)" "[ \"\$(calls_of all)\" = '${ALL}' ]"
  chk "[P1] 성공한 검사가 한 줄씩이 아니다(덧붙인 줄을 빼고 13줄 넘게 찍었다)" "[ \"\$(grep -vc '^      ' '${SB}/out.all')\" -le 13 ]"
  chk "[P1] 열한 검사의 ✓ 줄이 다 없다" "[ \"\$(grep -c '^  ✓ \\[' '${SB}/out.all')\" = 11 ]"
  chk "[P1] 끝에 통과 줄이 없다" "grep -q '✓ \\[preflight\\] 통과 (11/11' '${SB}/out.all'"
  chk "[P1] 첫 줄에 트리·원장·기기가 없다" "head -1 '${SB}/out.all' | grep -q '트리 ${O} · 원장 ${SB}/cases.json · 기기 SIM-UDID-1'"
  chk "[P1] 대상 적격 줄에 건수·이미 dev 건수·id 가 없다" "grep -q '적격 3건 · 제외 2건 · 이미 dev 에 있다 1건 — c1, c2, c4' '${SB}/out.all'"
  # [P7] 11번은 batch-candidates 의 경고를 버리지 않는다 — «이미 dev 에 있다»(branch_merged 참)와 제외 사유(run D 경위)
  chk "[P7] branch_merged 가 참인 적격(c2)의 «이미 dev 에 있다» 줄이 없다" "grep -q '^      ⚠️ 이미 dev 에 있다: c2 ' '${SB}/out.all'"
  chk "[P7] branch_merged 가 거짓·모름(c1·c4)인데 «이미 dev» 라고 했다" "! grep -q '이미 dev 에 있다: c[14]' '${SB}/out.all'"
  chk "[P7] 제외 케이스마다 사유 한 줄이 없다" "grep -q '^      · 제외 c3 — parked — 사람이 다시 열어야 한다\$' '${SB}/out.all' && grep -q '^      · 제외 c5 — STOP: ⛔BLOCK 미해소 (B3-1)\$' '${SB}/out.all'"
  chk "[P7] 덧붙인 줄이 11번 ✓ 줄 바로 아래가 아니다(또는 세 줄이 아니다)" "[ \"\$(grep -A3 '✓ \\[11/11\\]' '${SB}/out.all' | grep -c '^      ')\" = 3 ]"
  run_pf many FAKE_BC=many
  chk "[P7] 적격이 많아도 «이미 dev 에 있다» 를 하나라도 뺐다(25건 다 나와야 한다)" "[ \"\$(grep -c '^      ⚠️ 이미 dev 에 있다: m' '${SB}/out.many')\" = 25 ]"
  chk "[P7] 제외가 많은데 사유 줄을 묶지 않았다(12줄 넘게 찍었다)" "[ \"\$(grep -c '^      · ' '${SB}/out.many')\" -le 12 ]"
  chk "[P7] 묶은 사유 줄에 건수와 사유가 없다" "grep -q '^      · 제외 20건 · parked — 사람이 다시 열어야 한다 — p00, p01, p02, p03, p04 외 15건\$' '${SB}/out.many' && grep -q '^      · 제외 10건 · 이미 fixed' '${SB}/out.many'"
  chk "[P7] 줄에 못 담은 사유를 말하지 않았다(나머지 수와 전체를 보는 명령)" "grep -q '^      · 그 밖 사유 .*가지 · .*건 — 전체는 qc --file' '${SB}/out.many'"
  chk "[P7] 많은 경우에도 통과가 아니다" "[ \"\$(cat '${SB}/rc.many')\" = 0 ] && grep -q '적격 27건 · 제외 45건 · 이미 dev 에 있다 25건' '${SB}/out.many'"
  chk "[P1] 성공한 자기검증의 PASS 줄을 안 붙였다" "grep -q '\\[8/11\\] 게이트 래퍼 자기검증 (gate_batch.py) .*— \\[fake\\] gate_batch.py selftest PASS' '${SB}/out.all'"

  # [P2] 자기검증·원장 검사 하나가 실패하면 그 자리에서 멈춘다 — 1 · 뒤 검사는 안 불린다 · 그 검사의 꼬리를 보인다
  local i=0 want="" nm
  for nm in ${ALL}; do
    i=$((i + 1))
    want="${want:+${want} }${nm}"
    [ "${nm}" = "qa_case.py:batch-candidates" ] && continue
    run_pf "f${i}" FAKE_FAIL="${nm}"
    chk "[P2] ${nm} 가 실패했는데 0 으로 끝났다" "[ \"\$(cat '${SB}/rc.f${i}')\" = 1 ]"
    chk "[P2] ${nm} 실패 뒤에도 다음 검사를 불렀다" "[ \"\$(calls_of f${i})\" = '${want}' ]"
    chk "[P2] ${nm} 실패가 [${i}/11] ✗ 와 꼬리로 안 보였다" "grep -q '✗ \\[${i}/11\\]' '${SB}/out.f${i}' && grep -q 'FAKE FAIL ${nm}' '${SB}/out.f${i}' && grep -q '⛔ \\[preflight\\] 실패' '${SB}/out.f${i}'"
    chk "[P2] ${nm} 실패인데 통과 줄을 찍었다" "! grep -q '통과 (11/11' '${SB}/out.f${i}'"
  done

  # [P3] 환경 검사(10) — 비었거나 위험 변수 · 없는 UDID · 안 켜진 기기면 10 에서 멈추고 대상 적격을 안 돈다
  local pre10="qa_case.py:selftest qa_case.py:validate plan_batches.py selftest_worktree.sh:all intake.py worktree_registry.py orca_batch.py gate_batch.py collect_evidence.py"
  run_pf e1 QA_BATCH_UDID=
  run_pf e2 QA_BATCH_ORCA=/nope
  run_pf e3 FAKE_SIM=none
  run_pf e4 FAKE_SIM=shutdown
  run_pf e5 QA_BATCH_REGISTRY_DIR="${SB}/reg"
  for nm in e1 e2 e3 e4 e5; do
    chk "[P3] 환경 검사(${nm}) 실패가 1 · [10/11] ✗ 가 아니다" "[ \"\$(cat '${SB}/rc.${nm}')\" = 1 ] && grep -q '✗ \\[10/11\\]' '${SB}/out.${nm}'"
    chk "[P3] 환경 검사(${nm}) 실패 뒤 대상 적격을 돌렸다" "[ \"\$(calls_of ${nm})\" = '${pre10}' ]"
  done
  chk "[P3] 위험 변수 이름을 안 보였다" "grep -q 'QA_BATCH_ORCA=/nope' '${SB}/out.e2'"

  # [P4] 대상 적격(11) — 깨진 JSON · 0 아닌 종료코드면 멈춘다
  run_pf b1 FAKE_BC=bad
  run_pf b2 FAKE_BC=rc
  chk "[P4] batch-candidates 가 깨진 JSON 을 냈는데 통과했다" "[ \"\$(cat '${SB}/rc.b1')\" = 1 ] && grep -q '✗ \\[11/11\\]' '${SB}/out.b1'"
  chk "[P4] batch-candidates 가 3 으로 끝났는데 통과했다" "[ \"\$(cat '${SB}/rc.b2')\" = 1 ] && grep -q '종료코드 3' '${SB}/out.b2'"

  # [P5] 트리 · 사용법
  chk "[P5] --print-orch 가 이 파일이 든 트리가 아니다(cwd 와 상관없어야 한다)" \
      "[ \"\$(cd / && env -u ORCH bash '${SELF}' --print-orch)\" = '${SELF_TREE}' ]"
  chk "[P5] --print-orch 가 export 된 ORCH 를 안 따랐다(env.sh 와 같은 규칙)" \
      "[ \"\$(ORCH=/x/y bash '${SELF}' --print-orch)\" = /x/y ]"
  bash "${SELF}" --nope > /dev/null 2>&1
  local usage_rc=$?
  chk "[P5] 모르는 인자에 2 가 아니다" "[ ${usage_rc} = 2 ]"

  # [P6] 커버리지 — 이 폴더의 --selftest 진입점은 전부 «preflight 가 돌린다» 또는 «사유 있는 면제» 다. 그리고 돌린다고
  #   적은 것은 실제로 step 줄에 있다(목록만 있고 호출이 없으면 빨갛다). 새 도구를 더하면 여기 한 줄을 정한다.
  python3 - "${HERE}" "${SELF}" "${PREFLIGHT_SELFTESTS}" "${PREFLIGHT_EXEMPT}" > "${SB}/cover.out" 2>&1 <<'PYEOF'
import os, re, sys
here, me, run, exempt = sys.argv[1], sys.argv[2], sys.argv[3].split(), [e.split(":")[0] for e in sys.argv[4].split()]
found = []
for f in sorted(os.listdir(here)):
    p = os.path.join(here, f)
    if not os.path.isfile(p) or not f.endswith((".py", ".sh")):
        continue
    body = open(p, encoding="utf-8", errors="replace").read()
    if (f.endswith(".py") and re.search(r"""["']--selftest["']""", body)) or (f.endswith(".sh") and re.search(r"--selftest\)", body)) \
            or f == "selftest_worktree.sh":
        found.append(f)
src = open(me, encoding="utf-8").read()
steps = src[src.index("run_preflight() {"):src.index("# ──────────────────────────────────────────────────────────────── 자기검증")]
miss = [f for f in found if f not in run and f not in exempt]
both = [f for f in run if f in exempt]
ghost = [f for f in run + exempt if f not in found]
uncalled = [f for f in run if not re.search(r"qabs?h? " + re.escape(f) + r" (--selftest|all)", steps)]
print("found", found, "miss", miss, "both", both, "ghost", ghost, "uncalled", uncalled)
sys.exit(1 if (miss or both or ghost or uncalled or len(found) < 9) else 0)
PYEOF
  local cover_rc=$?          # ⚠️ 바로 받는다 — 아래 chk 첫 인자의 $(…) 가 먼저 돌면 $? 가 그 명령의 것(0)이 된다
  chk "[P6] --selftest 진입점이 preflight 목록에도 면제에도 없다(또는 목록만 있고 호출이 없다) — $(tr -d '\n' < "${SB}/cover.out")" "[ ${cover_rc} = 0 ]"

  local RAN=$((PASS + FAIL))
  if [ "${RAN}" -lt "${MIN}" ]; then
    printf '   ✗ 검사가 %s건만 돌았다 — 최소 %s건\n' "${RAN}" "${MIN}"
    FAIL=$((FAIL + 1))
  fi
  echo "[preflight] selftest $([ "${FAIL}" -eq 0 ] && echo PASS || echo FAIL) (${FAIL} 실패 · ${RAN}건 돎, 최소 ${MIN})"
  [ "${FAIL}" -eq 0 ]
}

case "${1:-}" in
  --selftest)   selftest; exit $? ;;
  --print-orch) echo "${ORCH:-${SELF_TREE}}"; exit 0 ;;
  -h|--help)    sed -n '2,/^set -uo pipefail/p' "${SELF}" | sed '$d'; exit 0 ;;
  "")           ;;
  *)            echo "usage: preflight.sh [--selftest | --print-orch]" >&2; exit 2 ;;
esac
run_preflight
exit $?
