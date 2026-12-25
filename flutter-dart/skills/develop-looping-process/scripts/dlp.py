#!/usr/bin/env python3
# dlp.py — develop-looping-process 검증 가능한 상태 머신 도구.
#
# 무엇: 기능 개발 7-Phase 루프의 상태를 기계가독 JSON(SSOT)으로 두고,
#   불변식을 validator 로 강제하며 라우팅을 순수 함수 route(state) 로 계산한다.
#   status.md 는 이 파일에서 생성되는 뷰다. (구: LLM 이 손상된 마크다운을 해석 → 폐기)
#
# 왜: 결정적이어야 할 라우팅을 사람/LLM 이 마크다운을 읽어 해석하면 검증 불가능하다.
#   route·validator 가 단일 completion_predicate 를 공유하고, 불변식이 모순·미검증 상태를
#   거부하면 상태 머신이 검증 가능해진다(특히 검증증거 없는 완료=자평을 코드가 막는다).
#
# 설계 정본 = 스킬 references/dlp-state-machine-design.md (v2·v3 절이 상위 규정).
# 경로·게이트·기기·도구는 프로젝트 루트 `.dlp/config.json` 에서 읽는다(`dlp paths`·`dlp gates`, 스키마 = references/project-config.md).
# python3 stdlib only. 스킬 폴더에 있으므로 앱 dart 게이트(flutter analyze/test)와 무관하다.

import argparse
import collections
import datetime as _dt
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path
import json

# ── 프로젝트 루트·설정 해석 ─────────────────────────────────────────────────
# 이 스킬은 여러 Flutter 프로젝트에 설치된다(전역 ~/.claude/skills 심볼릭 링크 포함).
# 경로를 스크립트 파일 위치로 잡으면(구: Path(__file__).parent.parent) 설치 위치를
# 프로젝트 루트로 착각해 남의 레포에서 git 을 돌린다. 그래서 «지금 작업 중인
# 프로젝트» 를 cwd 에서 찾는다 — 스크립트가 어디에 설치돼 있든 무관하게.
SKILL_DIR = Path(__file__).resolve().parent.parent       # 번들 참조 문서(references/)가 있는 스킬 폴더
CONFIG_REL = ".dlp/config.json"
LEGACY_DOCS = "docs/project-guide/impl/settings"   # 설정 파일 없는 기존 프로젝트 폴백(이 원본 레이아웃을 쓰던 프로젝트)
DEFAULT_DOCS = ".dlp"
DEFAULT_GATES = ["dart format --set-exit-if-changed .", "flutter analyze", "flutter test"]
DEFAULT_DEVICE = {"name": "iPhone 16 Pro", "small": "iPhone SE (3rd generation)",
                  "scale": 3, "design_width": 375}
# 코드 레이아웃(BLoC/Cubit 레이어드 Flutter 기본). P3 이어받기의 «화면과 무관한 경로» 와 수용조건 대조의 시험 폴더가 여기서 나온다.
#   tooling_dirs = 앱에 들어가지 않는 하네스·도구 폴더(레포 상대). 기본값은 원본 프로젝트의 허용 목록과 같다.
DEFAULT_LAYOUT = {"feature_root": "lib/feature", "core_root": "lib/core", "design_system_root": "lib/design_system",
                  "app_root": "lib/app", "test_root": "test",
                  "tooling_dirs": ["scripts", "tool", ".claude", ".github", "harness_lints", "qa"]}
DEFAULT_DIRS = {"spec_dir": "ai_specs", "private_dir": "docs/designs", "figma_snapshot_dir": "docs/figma-snapshots"}
# 프로젝트가 가진 선택 도구(레포 상대 경로). 없으면 스킬 문서의 «없으면 …» 대체 절차를 따른다. 추측해서 채우지 않는다.
TOOL_KEYS = ("pr_ready", "decisions", "chrome_cdp", "sim_drive", "device", "local_ci", "worktree_setup",
             "worktree_teardown", "worktree_include", "ask_question_guard", "new_feature", "gate_block_local",
             "verify_lints", "ci_report", "clean_qa_artifacts", "annotate", "datamap",
             "verify_roles", "sim_inject_error", "collect_changes", "licenses", "app_map", "analytics_plan",
             "orca_batch")
CI_KEYS = ("remote", "batch")
# PR 단계(pr 스킬)의 레포 규칙. None 은 «레포 기본을 따르거나 사람에게 묻는다» 다(pr 스킬 «설정» 표).
DEFAULT_PR = {"base": None, "release_base": None, "draft": True, "merge_method": None}
# 문자열 하나짜리 선택 키. 없으면 None — 스킬이 «없으면 …» 절차로 간다.
#   qa_build_cmd = QA 빌드 명령(designer-handoff-report·visual-verify), figma_config_dir = figma-sync role map 폴더.
EXTRA_STR_KEYS = ("qa_build_cmd", "figma_config_dir")
# 스킬 문서가 가리키는 참조 문서들. 프로젝트마다 위치·존재 여부가 다르므로 설정으로 뺀다({docs}=docs_dir, {impl}=impl_dir).
# 없는 파일은 `dlp paths` 가 (없음) 으로 표시하고, 스킬은 그 단계를 건너뛴다. BUNDLED_REFS 는 스킬에 사본이 있어 그것으로 떨어진다.
DEFAULT_REFS = {
    "process": "{docs}/development-process.md",          # Phase 절차 원문
    "understanding_format": "{impl}/understanding-doc-format.md",
    "app_rules": "AGENTS.md",                            # 아키텍처 불변식·에러계약
    "dependencies": "{impl}/../dependencies.md",
    "design_system": "docs/design_system/component_registry.json",
    "harness_example": "tool/harness_reference/example_auth",
    "layer_decision_table": "{impl}/../layer-decision-table.md",
    "worktree_lifecycle": "{impl}/../worktree-lifecycle.md",
    "rebuild_measure": "{impl}/rebuild-measure.md",
    "scripted_sim_verify": "{impl}/scripted-sim-verify",
    "ledger_baseline": "docs/agent-contract/ledger-baseline.json",   # 진행판 실행 이력 기준선(metrics)
    "repro_toolbox": "{impl}/repro-toolbox.md",                    # 재현 도구 설명(edge-scope·develop-lite)
    "sim_exclusions": "{impl}/sim-exclusions.md",                  # P4 결함이 아닌 차이의 기준
    "analytics_plan": "{impl}/../analytics-ga4",                    # GA4 계획 문서 폴더(ga4-instrument)
}
BUNDLED_REFS = {"process": "references/development-process.md",
                "understanding_format": "references/understanding-doc-format.md"}


def find_root(start=None):
    """작업 대상 프로젝트의 루트. DLP_ROOT → .dlp/config.json 상향탐색 → git 최상위 → cwd."""
    env = os.environ.get("DLP_ROOT")
    if env:
        return Path(env).expanduser().resolve()
    start = Path(start or os.getcwd()).resolve()
    for d in (start, *start.parents):
        if (d / CONFIG_REL).is_file():
            return d
    try:
        r = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=start,
                           capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return Path(r.stdout.strip()).resolve()
    except OSError:
        pass
    return start


def _str(v):
    return v.strip().rstrip("/") if isinstance(v, str) and v.strip() else None


def load_config(root):
    """.dlp/config.json(v2) — 없으면 전부 기본값. 무설정 프로젝트도 그대로 돌아간다.

    반환값은 키가 다 채워진 dict 다: docs_dir·area·impl_dir·spec_dir·qa_cases_dir·private_dir·figma_snapshot_dir(레포 상대
    문자열, qa_cases_dir 만 None 가능) · layout(dict) · gates(list) · ci·tools(dict, 값 None = 미설정) · device · bundle_id·
    parity_repo(None 가능) · refs(치환을 마친 레포 상대 경로) · refs_bundled(스킬 사본으로 떨어질 수 있는 키)."""
    cfg = {}
    p = Path(root) / CONFIG_REL if root else None          # root=None → 기본값만(selftest 가 쓴다)
    if p and p.is_file():
        try:
            cfg = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise SystemExit(f"{p} 파싱 실패 — {e}")
        if not isinstance(cfg, dict):
            raise SystemExit(f"{p} 최상위는 객체여야 한다")
    out = {}
    docs = _str(cfg.get("docs_dir"))
    if not docs:
        # 설정을 안 만든 기존 프로젝트는 예전 위치를 그대로 쓴다.
        docs = LEGACY_DOCS if root and (Path(root) / LEGACY_DOCS).is_dir() else DEFAULT_DOCS
    out["docs_dir"] = docs
    area = _str(cfg.get("area"))
    if not area:
        # 관례상 문서 디렉터리 마지막 조각이 영역명이다(.dlp 같은 폴백은 영역이 아님).
        leaf = Path(docs).name
        area = "" if leaf.startswith(".") else leaf
    out["area"] = area
    out["impl_dir"] = _str(cfg.get("impl_dir")) or (Path(docs).parent.as_posix() or ".")
    for k, dv in DEFAULT_DIRS.items():
        out[k] = _str(cfg.get(k)) or dv
    out["qa_cases_dir"] = _str(cfg.get("qa_cases_dir"))
    lay = cfg.get("layout") if isinstance(cfg.get("layout"), dict) else {}
    layout = {k: (_str(lay.get(k)) or v) for k, v in DEFAULT_LAYOUT.items() if k != "tooling_dirs"}
    td = lay.get("tooling_dirs")
    layout["tooling_dirs"] = ([x.strip().rstrip("/") for x in td if isinstance(x, str) and x.strip()]
                              if isinstance(td, list) else list(DEFAULT_LAYOUT["tooling_dirs"]))
    out["layout"] = layout
    g = cfg.get("gates")
    out["gates"] = [str(x) for x in g] if isinstance(g, list) and g else list(DEFAULT_GATES)
    ci = cfg.get("ci") if isinstance(cfg.get("ci"), dict) else {}
    out["ci"] = {k: _str(ci.get(k)) for k in CI_KEYS}
    tools = cfg.get("tools") if isinstance(cfg.get("tools"), dict) else {}
    # 목록 밖의 이름도 받는다 — 프로젝트가 도구를 더 가질 수 있다(paths 가 그대로 보여 준다).
    out["tools"] = {**{k: None for k in TOOL_KEYS}, **{k: _str(v) for k, v in tools.items() if isinstance(k, str)}}
    d = cfg.get("device") if isinstance(cfg.get("device"), dict) else {}
    out["device"] = {**DEFAULT_DEVICE, **d}
    for k in ("bundle_id", "parity_repo", *EXTRA_STR_KEYS):   # 없으면 없는 대로 — 추측하지 않는다
        out[k] = _str(cfg.get(k))
    pr = cfg.get("pr") if isinstance(cfg.get("pr"), dict) else {}
    out["pr"] = dict(DEFAULT_PR)
    for k in ("base", "release_base", "merge_method"):
        out["pr"][k] = _str(pr.get(k))
    if isinstance(pr.get("draft"), bool):
        out["pr"]["draft"] = pr["draft"]
    r = cfg.get("refs") if isinstance(cfg.get("refs"), dict) else {}
    refs = {**DEFAULT_REFS, **{k: v for k, v in r.items() if isinstance(v, str) and v}}
    out["refs"] = {k: v.replace("{docs}", docs).replace("{impl}", out["impl_dir"]) for k, v in refs.items()}
    out["refs_bundled"] = dict(BUNDLED_REFS)
    return out


def _inside(root, p):
    try:
        Path(p).resolve().relative_to(Path(root).resolve())
        return True
    except ValueError:
        return False


def resolve_ref(root, cfg, key):
    """참조 문서 → (절대 경로, 상태). 상태 = "" (프로젝트 파일) · "번들" (스킬 사본) · "없음".

    레포 밖으로 벗어난 경로(기본 impl_dir 이 루트일 때의 `{impl}/..`)는 없는 것으로 본다 — 우연히 있는 남의 파일을 읽지 않게."""
    rel = cfg["refs"].get(key)
    if rel:
        p = (Path(root) / rel).resolve()
        if _inside(root, p) and p.exists():
            return p, ""
    b = cfg["refs_bundled"].get(key)
    if b and (SKILL_DIR / b).exists():
        return (SKILL_DIR / b).resolve(), "번들"
    return ((Path(root) / rel).resolve() if rel else None), "없음"


def non_render_patterns(cfg):
    """P3 이어받기의 «화면과 무관한 경로» 허용 목록 — 레이아웃 설정에서 만든다(NON_RENDER_PATTERNS 주석).

    기본 설정이면 원본 프로젝트의 목록과 같은 결과를 낸다. 문서·스펙·작업 폴더를 lib/ 밖 다른 곳에 두었으면 그 폴더도 넣는다."""
    lay = cfg["layout"]
    fr = re.escape(lay["feature_root"])
    pats = [rf"^{fr}/[^/]+/(?:cubit|repository|provider|model|analytics)/",   # 기능의 로직 층(ui 가 아니다)
            rf"^{fr}/[^/]+/[^/]+_module\.dart$",                            # DI 조립
            rf"^{re.escape(lay['test_root'])}/", r"^integration_test/",        # 시험
            r"^docs/", r"\.md$", r"^\.dlp/"]                                  # 문서·진행판
    for k in ("spec_dir", "docs_dir", "impl_dir", "qa_cases_dir", "private_dir", "figma_snapshot_dir"):
        v = cfg.get(k)
        if v and v not in (".", "") and not v.startswith("docs/"):
            pats.append(rf"^{re.escape(v)}/")
    pats += [rf"^{re.escape(t)}/" for t in lay["tooling_dirs"]]                # 하네스·도구
    return tuple(dict.fromkeys(pats))


ROOT = find_root()
CFG = load_config(ROOT)
_D = ROOT / CFG["docs_dir"]
STATE_PATH = Path(os.environ.get("DLP_STATE", _D / "develop-looping-process-state.json"))
STATUS_MD = Path(os.environ.get("DLP_STATUS", _D / "develop-looping-process-status.md"))
REPORT_MD = _D / "develop-looping-process-migration-report.md"
ORIG_PRESERVED = _D / "dlp-notes/_original-status-260724.md"

# ── 상수/스키마 ─────────────────────────────────────────────────────────────
PHASE_KEYS = {"P1", "P2", "P3", "P4", "P5", "P6"}      # 정확 집합(P7 등 여분 금지 — R2/R9)
MAIN_PHASES = ["P2", "P3", "P4", "P5", "P6"]           # 파이프라인 본체(P1=승인, 릴리스=branch.release)
MONO_PHASES = ["P1", "P2", "P3", "P4", "P5", "P6"]     # 단조성 체인(P1 포함 — codex/panel)
SPLIT_PHASES = {"P1", "P2"}                            # logic/ui 절반 (§1.5)
GATE_PHASES = {"P2"}
REVIEW_PHASES = {"P3", "P4", "P5"}                     # 정족수 리뷰증거 요구(I-Q, R12)
PHASE_SKILL = {"P1": "feature-plan", "P2": "feature-implement", "P3": "visual-verify",
               "P4": "feature-runtime-qa", "P5": "feature-scenario-audit", "P6": "feature-gap-fix"}
SIM_PHASES_SKILL = {"visual-verify", "feature-runtime-qa"}   # sim 점유 필요(R7 lease)
PHASE_STATUS = {"unknown", "wip", "pass", "skip"}
NO_SKIP_PHASES = {"P1", "P2", "P4", "P5"}
SKIP_REASONS = {"structural", "norev", "derived"}      # R11 skip 서브타입
TRACK_STATUS = {"active", "parked", "done"}
RELEASE_STATUS = {"pending", "parked", "pr_open", "merged"}
EVIDENCE_KINDS = {"gate", "review", "live_e2e", "regression", "merge", "approval",
                  "harness_feedback", "note", "handoff", "lane", "ac_check"}
# kind별 필수필드(head_commit 은 완료판정에서만 요구 — 마이그레이션 관용, R3)
EVIDENCE_REQUIRED = {   # 존재 필수 필드(review 정족수 = 격리 verifier_count≥3 또는 리비전 review_min, 옛 기록만 codex — 별도 검사)
    "gate": ["phase", "result"], "review": ["phase", "verdict"],
    "live_e2e": ["device"], "approval": ["scope", "actor"], "regression": ["test_ref"],
    "merge": ["base"], "harness_feedback": ["desc"], "note": [], "handoff": [],
    "lane": ["path", "actor", "at"],
    "ac_check": ["spec", "head_commit", "artifact_digest"],   # AC_TRACE 주석 — 명령이 대조를 통과시켜야 적힌다
}
BLOCK_STATUS = {"open", "resolved", "superseded"}
STREAK_CONVERGE = 2
ESCALATE_ROUND = 3
# 라운드 상한 종료(상시 규칙 «검증은 2~3라운드, HIGH 0 이면 완료» — 연속 2회 대신 2~3회까지).
#   P3·P5 는 무발견 2연속(STREAK_CONVERGE)이
#   아니어도 이 수 이상 라운드를 돌았고 가장 최근 라운드 기록의 HIGH 가 0 이면 수렴으로 친다. 이 규칙이 없으면
#   상시 규칙으로 닫은 트랙이 «완료 술어가 받지 않는다» 로 needs_human 에 멈춘다.
ROUND_CLOSE_MIN = 2
# P3 는 1라운드로 닫는다. 화면 코드가 그대로면 P3 1·2라운드가 같은 판정을 두 번 받기 때문이다.
#   P5 는 2라운드 그대로다 — P5 는 라운드마다 새 결함을 찾는 일이 잦다.
ROUND_CLOSE_MIN_BY_PHASE = {"P3": 1, "P5": ROUND_CLOSE_MIN}
# 검증-수정 반복 브레이크(development-process.md §1b «같은 루프를 N회 돌아도 안 닫히면 사람에게»).
#   R3 는 새 head 의 P2 게이트를 적을 때 P3~P6 의 round 를 지운다(옛 head 수렴 재사용 차단). 그래서 round 만 세면 라운드가 아무리 늘어도
#   «round>3» 브레이크가 걸리지 않는다. 이 수는 지우지 않는다 — 앞 head 에서 검증이
#   시작된 뒤 코드가 바뀌어 새 head 게이트를 적을 때마다 하나 센다(loops.verify). 사람이 ack-loops 로 확인하면 그 자리부터
#   다시 센다(loops.acked). 상한 도달은 STOP 이다 — PASS 도 자동 머지도 아니다.
LOOP_LIMIT = 3
# P3 이어받기(화면이 안 바뀐 수정은 P3 를 다시 돌지 않는다). 새 head 게이트를 --carry-p3 로 적을 때, 앞 head 와
#   새 head 사이에 바뀐 파일이 전부 아래 «화면과 무관한 경로» 안에 있으면 P3 통과를 이어받는다. 목록에 없는 파일이 하나라도
#   바뀌면 화면 경로로 친다 — 애매하면 화면 쪽이다. 화면 경로를 나열하는 방식은 ui/ 밖의 화면 파일(시트 호스트·
#   테마 토큰·애니메이션 자산·로케일 적용·설정 JSON)을 놓치므로 허용 목록으로 둔다.
#   목록은 레이아웃 설정(layout.feature_root·test_root·tooling_dirs, 문서·스펙 폴더)에서 만든다(non_render_patterns) — 기본 설정이면
#   원본 프로젝트의 목록과 같다.
#   로직(cubit·repository·provider·model)만 바꾼 수정은 화면에 보이는 내용(목록·빈 상태)을 바꿀 수 있다. 그 축은 새 head
#   에서 다시 도는 P4(기기 실행 검증)가 본다.
NON_RENDER_PATTERNS = non_render_patterns(CFG)
# 언제나 화면 쪽 — 위젯 ROI 계약은 docs/ 아래에 있어도 시각 대조의 기준이다. assets/ 는 앱에 들어가는 자리라 그 안의
#   마크다운(README 따위)도 화면 쪽으로 본다(«애매하면 화면 쪽»).
RENDER_FORCE_PATTERNS = (r"\.rois\.json$", r"^assets/")
CARRY_MAX_PATHS = 400   # 이보다 넓은 변경(대개 dev 병합)은 이어받지 않는다 — 화면 변경이 섞였을 가능성이 크고 원장이 부푼다
GIT_ROOT = Path(os.environ.get("DLP_GIT_ROOT", ROOT))   # 이어받기의 git diff 를 도는 저장소(시험만 바꾼다)
REVIEW_MIN = 3                                          # 정족수 = 격리 검증자 ≥3 (Codex 는 세지 않는다)
# 리비전별 리뷰 정족수(사람이 리비전마다 «라운드마다 검증자 2명» 처럼 정할 수 있다).
#   `set-review-min` 이 리비전에 `review_min`(정수)과 `review_min_set`(누가·언제·사유·결정 페이지)을 함께 적으면 그
#   리비전의 정족수가 그 값이 된다. 받는 범위는 REVIEW_MIN_FLOOR..REVIEW_MIN 이다 — 기본보다 낮추는 쪽만 리비전에
#   맡기고, 한 명 검증은 다수결이 아니라서 받지 않는다. 필드가 없는 리비전(기존 전부)은 예전대로 REVIEW_MIN 을 쓴다.
#   ⚠️ 기록이 망가진 review_min 은 REVIEW_MIN 으로 읽는다(review_min_of) — 범위 상한이 기본값이라 늘 더 엄한 쪽이다.
REVIEW_MIN_FLOOR = 2
# 리뷰 정족수 규칙의 판(격리 검증자 3명을 유지하고 Codex 는 정족수로 세지
#   않는다). 예전엔 `--codex` 표 하나로 정족수가 채워져서, 격리 검증자 0~2명 + Codex 로 통과한 리뷰가
#   옛 원장에 남아 있을 수 있다. 이 표지가 붙은 리뷰(이 변경 뒤 add-evidence)는 격리 검증자 수만 센다 — Codex 표는
#   `codex: true` 로 남지만 정족수를 채우지 않는다.
#   ⚠️ 표지가 없는 옛 리뷰는 예전 규칙대로 읽는다. 다시 쓰면 그 리뷰로 끝난 단계의 완료 판정이 뒤집힌다.
REVIEW_QUORUM_REV = 1
PANEL_REV = 1
PANEL_FIELDS = ("panel_rev", "author_id", "verifier_ids")
VERIFIER_ID_RE = re.compile(r"(?:codex|claude|human):/?[a-z0-9][a-z0-9._-]*(?:/[a-z0-9][a-z0-9._-]*)*", re.I | re.ASCII)
# 진행 경로(lane) — 리비전 필드 `lane`. 없으면 «전체»(기존 트랙 전부). «짧은» = P1→P2→P7.
#   P3~P6 생략은 phase status(skip)에 적지 않고 lane 에서 파생한다 — skip 은 webview(structural)·
#   gap0(derived) 같은 «그 phase 자체가 해당 없음» 의 뜻이고 I-V·I-P6·NO_SKIP 이 거기 묶여 있어서,
#   섞으면 그 불변식들을 경로마다 풀어야 한다. 파생으로 두면 «전체» 로 되돌릴 때 지울 것도 없다.
LANES = {"full", "short"}
LANE_OMITTED = ["P3", "P4", "P5", "P6"]
# 사이클 측정 필드. 옛 사이클에는 심각도를 적은 칸이 없었고
#   (자유문 note 에만 있었다) 시각도 없어서 «규칙을 바꾼 뒤 사이클이 줄었나» 를 잴 수 없었다.
#   ⚠️ 요건은 **시각(at)이 있는 사이클 = 이 변경 뒤에 add-cycle 로 적은 사이클**에만 건다.
#      옛 사이클은 한 줄도 안 바뀌고 심각도는 null 로 읽힌다.
CYCLE_SEVERITIES = ("high", "medium", "low")
# 심각도 요건은 **표지(metrics_rev)가 붙은 리비전**에만 건다 — 표지는 이 판의 add-track 이 새 리비전에 붙인다.
#   ⚠️ 날짜·시각으로 가르지 않는다. DLP 원장엔 리비전 생성 시각이 없고, 옛 도구가 만든 트랙도 이 판을 만나면
#      옛 형태(심각도 없는 add-cycle)로 계속 적을 수 있어야 한다(안 그러면 옛 형태가 전부 거부된다).
#      그래서 옛 리비전은 옛 형태를 경고와 함께 받고, 새 리비전부터 심각도를 필수로 받는다.
CYCLE_METRICS_REV = 1
# 검증 정책 표지(정본 agents/isolated-adversarial-verifier.md «라운드·종료·마무리 정리»).
#   이 판의 add-track 이 새 리비전에 `verify_rule` 를 붙이고, 표지가 있는 리비전의 P3·P4·P5 만 아래 규칙을 따른다. 표지가 없는
#   옛 리비전은 예전 규칙(REVIEW_MIN · STREAK_CONVERGE · ROUND_CLOSE_MIN_BY_PHASE · ESCALATE_ROUND · add-deferred) 그대로다.
#   진행판에는 다른 세션이 굴리는 트랙이 많아서, 도는 중인 회차의 규칙을 중간에 바꾸지 않으려고 표지로 가른다(metrics_rev 와 같은 방식).
#   ① 라운드 = 그 단계의 add-cycle 한 건이고, 라운드마다 격리 검증자 POLICY_REVIEW_MIN 명이다(set-review-min 기록이 있으면 그 값).
#   ② 2라운드 이상이고 가장 최근 라운드의 HIGH 가 0 이면 그 단계 검증을 마친다. 무발견 연속(clean_streak)과 round 필드는 보지 않는다.
#   ③ 3라운드에도 HIGH 면 STOP 이다. 원인 분석을 ack-analysis 로 적어야 4라운드가 열리고, 4라운드에도 HIGH 면 사용자 보고 STOP 이다.
#   ④ P3~P5 를 모두 마친 뒤 단계마다 마지막 라운드의 MED·LOW 개수만큼 마무리 정리 항목(add-triage)을 적어야 트랙 완료다.
#     고친 커밋은 게이트만 다시 초록으로 만든다 — add-evidence … gate --triage-fix 가 P3~P6 를 되돌리지 않고 봉인한다
#     (마무리 정리 규칙).
#   라운드는 새 head 를 넘어 이어 센다. 고친 뒤 도는 라운드가 같은 검증의 다음 라운드이기 때문이다. 검증을 마친 단계가 새 head
#   게이트로 무효가 되면 그 자리부터 새 검증(1라운드부터)이다 — 그 시작 위치가 phases.<P>.round_from 이다.
VERIFY_RULE = "2026-11-02"
POLICY_REVIEW_MIN = 2          # 라운드마다 격리 검증자 수(set-review-min 기록이 있으면 그 값)
POLICY_CLOSE_MIN = 2           # 1·2라운드는 반드시 돈다
POLICY_ANALYSIS_ROUND = 3      # 이 라운드에도 HIGH 면 원인 분석 STOP
POLICY_MAX_ROUND = 4           # 이 라운드에도 HIGH 면 사용자 보고 STOP — 더 열지 않는다
# 1라운드 종료 표지(«1라운드 HIGH 0이면 끝»). 단계마다 1라운드에서
#   HIGH 가 0 이면 그 단계를 마친다. HIGH 가 나오면 고친 뒤 다음 라운드를 돈다.
#   검증 정책 리비전 가운데 `close_rule` 표지가 붙은 것만 위 ② 의 «2라운드 이상» 이 «1라운드
#   이상» 이 된다. 라운드마다 검증자 수 · 3라운드 원인 분석 · 4라운드 보고 · 마무리 정리는 그대로다. add-track 이 새 리비전에 붙이고,
#   이미 도는 리비전은 set-close-rule 로 붙인다(누가·언제·사유를 함께 적는다).
#   ⚠️ 상수(POLICY_CLOSE_MIN)를 바꾸지 않고 표지로 가르는 까닭은 VERIFY_RULE 과 같다. 옛 규칙으로 1·2라운드를 다 돌고 닫은 트랙
#   을 새 규칙으로 다시 읽으면 «1라운드에서 검증을 마쳤는데 라운드가 더 있다» 로 validate 가 깨진다.
CLOSE_RULE = "2026-11-03"
CLOSE_RULE_MIN = 1             # 1라운드 종료 표지가 있으면 검증을 마칠 수 있는 최소 라운드
# 수용조건 대조 표지. 이 표지가 없던 때에는 «TDD 테스트가 승인 스펙의 수용조건을 다 옮겼나» 를
#   구현한 에이전트가 직접 쓰는 층 대응 칸에만 기댔고, 진행판은 그 칸을 읽지 않았다. add-track 이 새 리비전에 붙이고, 표지 리비전의
#   P2 완료에는 셋을 더 요구한다(ac_trace_problems).
#   ① ac_check 증거 — `add-evidence … ac_check --spec <스펙> --head-commit <sha>` 가 번들 ac_trace.py 로 스펙의 수용조건 ID 와
#      시험 폴더(layout.test_root)의 `[ID]` 태그를 대조해 통과했을 때만 적힌다. P2 pass 는 기록이 있는가만 보고(I-AC), 그 head 가 최신 P2 게이트
#      head 와 같은지는 route·완료 판정이 본다(ac_trace_stale). 지문은 승인(approve --ac-spec)의 지문과 같아야 한다.
#   ② 계획-테스트 대조 리뷰 — 구현 코드를 보지 않은 격리 검증자 1명(review --phase P2 --scope ac-trace, SOUND). 그 리뷰가 본
#      수용조건 지문(artifact_digest)이 ① 과 같아야 한다 — 스펙의 조건이 바뀌면 다시 받는다.
#   ③ RED 를 확인한 테스트 기록(regression --phase P2 --red-proven). feature-implement 가 이미 요구하던 것을 진행판이 센다.
#   ④ 시험 지문(테스트 약화 막기). ① 은 «태그 단 시험 파일 + 그 파일이 상대경로로
#      부르는 test/ 도우미» 의 지문(tests_digest, 번들 ac_trace.py «시험 지문» 주석)도 적고, ② 는 그때의 ① 지문을 옮겨 적는다.
#      route·완료 판정은 가장 최근 ① 의 지문이 SOUND ② 의 지문과 같아야 끝난다. 그전에는 ② 가 수용조건 지문에만 묶여서, 리뷰 뒤
#      P6·마무리 정리에서 단언을 약하게 고치고 ① 만 새 head 로 다시 적어도 통과했다. lib/ 만 바뀐 새 head 는 지문이 같아 ② 를
#      다시 받지 않는다. 다시 받을 때는 ac_trace.py delta 가 바뀐 시험만 고른다. 지문이 없는 옛 ② 뒤에 새 ① 을 적으면 한 번 다시 받는다.
#   표지 없는 옛 리비전은 그대로다(VERIFY_RULE 과 같은 이유). 정본 = 스킬 _shared/ac-trace.md.
AC_TRACE = "2026-11-20"
AC_TRACE_PY = Path(__file__).resolve().parent / "ac_trace.py"   # 안내 문구에 적는 번들 대조기 경로
AC_REVIEW_SCOPE = "ac-trace"
AC_REVIEW_MIN = 1              # 계획-테스트 대조 리뷰의 격리 검증자 수(검증 정책의 라운드 정족수와 다른 축이다)
# 스펙과 시험 폴더를 읽는 루트. 단독 실행은 프로젝트 루트(ROOT)다. develop-batch 는 진행판이 회차 트리에 있고 코드는 묶음 워크트리에 있으므로
#   오케스트레이터가 DLP_AC_ROOT=<묶음 워크트리 절대경로> 를 붙여 부른다. 시험은 임시 폴더를 준다. 대조 기록에 늘 남는다(ac_root).
AC_ROOT = Path(os.environ.get("DLP_AC_ROOT", ROOT))
TRIAGE_SEVERITIES = ("medium", "low")
TRIAGE_GRADES = ("H", "M", "L")
TRIAGE_STATUS = ("fixed", "reported")
# 마무리 정리에서 «고쳐야 하는 항목» 판정 규칙 — 판정은 triage_must_fix 하나가 하고, 바꿀 때는 이 한 줄만 바꾼다.
#   "overall_low" = 영향·난이도·시간을 H=3·M=2·L=1 로 더한 종합 점수가 3~4(종합 LOW)면 고친다. 5~6(MID)·7~9(HIGH)는 보고한다.
#   다른 값: "all_low"(셋 다 L) · "any_low"(하나라도 L).
#   항목에는 적을 때의 규칙 이름이 남는다(rule) — 나중에 규칙을 바꿔도 이미 적은 항목의 판정은 그때 규칙으로 읽는다.
TRIAGE_FIX_RULE = "overall_low"
# 3라운드 원인 분석의 근거(QA 결함 루프 도구와 같은 기준) — «왜 같은 오류가 계속
#   나는가» 를 파일:라인과 함께 이 길이 이상으로 적는다. validate 는 길이와 형식만 보고(순수 함수), 파일이 실제로 있고 라인이
#   범위 안인지는 ack-analysis 명령이 적는 순간 본다(나중에 파일이 옮겨져도 원장 전체가 막히지 않게).
MIN_ANALYSIS_CAUSE = 20
FILE_LINE_RE = re.compile(r"((?:[\w.-]+/)*[\w.-]+\.(?:dart|py|json|yaml|sh|md)):(\d+)")
TS_FORMAT = "%Y-%m-%dT%H:%M:%S%z"


def _now():
    return _dt.datetime.now().astimezone().strftime(TS_FORMAT)


def _is_ts(v):
    if not isinstance(v, str):
        return False
    try:
        _dt.datetime.strptime(v, TS_FORMAT)
        return True
    except ValueError:
        return False


# ── 상태 IO ─────────────────────────────────────────────────────────────────
EMPTY_STATE = {"schema_version": 1, "branches": {}, "tracks": [], "cross_cutting": []}


def load_state(path=STATE_PATH):
    # 새 프로젝트에는 원장이 아직 없다 — 빈 원장으로 읽고 첫 뮤테이션(add-track)이 파일을 만든다.
    #   조용히 넘기면 docs_dir 를 잘못 적은 것과 구별이 안 되므로 어느 경로를 찾았는지 알린다.
    if not Path(path).exists():
        print(f"(원장 없음 — 빈 원장으로 본다: {path})", file=sys.stderr)
        return json.loads(json.dumps(EMPTY_STATE))
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_state(state, path=STATE_PATH):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
        f.write("\n")


# ── 접근 헬퍼 ────────────────────────────────────────────────────────────────
def rev_of(track):
    if not isinstance(track, dict):
        return None
    cur = track.get("current_rev")
    revs = track.get("revisions", [])
    for r in (revs if isinstance(revs, list) else []):
        if isinstance(r, dict) and r.get("rev") == cur:
            return r
    return None


def _d(x):
    """dict 면 그대로, 아니면 빈 dict — 비-dict 값(str/list 등)에 .get 크래시 방지."""
    return x if isinstance(x, dict) else {}


def _len(x):
    """리스트면 길이, 아니면 0 — 스칼라 값에 len 크래시 방지(render 표시용)."""
    return len(x) if isinstance(x, list) else 0


def half(rev, phase, side):
    return _d(_d(_d(rev.get("phases")).get(phase)).get(side)).get("status", "unknown")


def pstat(rev, phase):
    return _d(_d(rev.get("phases")).get(phase)).get("status", "unknown")


def pfield(rev, phase, field, default=None):
    return _d(_d(rev.get("phases")).get(phase)).get(field, default)


def _nnint(v):
    """비-bool 음이 아닌 정수만 그 값, 아니면 None (float·bool·문자열은 무효)."""
    return v if (isinstance(v, int) and not isinstance(v, bool) and v >= 0) else None


def streak(rev, phase):
    return _nnint(pfield(rev, phase, "clean_streak", 0)) or 0


def rnd(rev, phase):
    return _nnint(pfield(rev, phase, "round", 0)) or 0


def latest_phase_cycle(rev, phase):
    """그 단계의 가장 최근 사이클 기록(없으면 None)."""
    cys = [c for c in _dicts(rev.get("cycles")) if c.get("phase") == phase]
    return cys[-1] if cys else None


def round_cap_closed(rev, phase):
    """사용자 상시 규칙(검증은 2~3라운드, HIGH 0 이면 완료)으로 닫혔나 — P3·P5 공용(ROUND_CLOSE_MIN 주석).

    `round` 가 그 단계의 최소 라운드(ROUND_CLOSE_MIN_BY_PHASE — P3 1 · P5 2) 이상이고 가장 최근 사이클의 high 가
    정수 0 일 때만 참이다. high 가 없거나 정수가 아니면(시각·심각도 없는 옛 형식) 인정하지 않는다. P5 는 1라운드
    단발로 닫지 않는다(꼬리를 놓친다). MED·LOW 는 정본대로 add-deferred 로 넘기고, P5 가 확정한 GAP 은
    counts.open_gaps 가 따로 막는다.
    """
    if rnd(rev, phase) < ROUND_CLOSE_MIN_BY_PHASE.get(phase, ROUND_CLOSE_MIN):
        return False
    cy = latest_phase_cycle(rev, phase)
    return cy is not None and _nnint(cy.get("high")) == 0


def converged(rev, phase):
    """P3·P5 수렴: 무발견 2연속이거나 라운드 상한 종료."""
    return streak(rev, phase) >= STREAK_CONVERGE or round_cap_closed(rev, phase)


def p4_rounds(rev):
    """P4 라운드 수 — `round` 필드와 **이 판이 적은** P4 사이클 수 가운데 큰 값.

    P4 브레이크가 `set-phase … --round` 를 손으로 적을 때만 걸리면, round 를 적지 않는 기록 습관(
    round 없음)에서는 한 번도 동작하지 않는다. 그래서 라운드마다 남는 사이클로도 센다.
    이 판이 적은 사이클 = 새 형식(`at`, 심각도 있음)이거나, 옛 리비전에 옛 형태로 적어 `logged_at` 만 붙은 것.
    ⚠️ 옛 형태도 센다. 심각도를 빠뜨렸다고 브레이크가 꺼지면 «--round 없이도 3회 초과 STOP»(R5)이 문서
       하나 때문에 기존 트랙에서 통째로 꺼진다(옛 리비전에 옛 형태를 여러 개 적어도 STOP 이
       안 난다). 표시가 없는 사이클(이 판 전에 적힌 것)은 세지 않는다 — 시각도 루프 시작 위치도 없어서
       어느 루프 것인지 가릴 수 없고, 합쳐 세면 기존 트랙이 거짓 STOP 에 걸린다.
    ⚠️ **같은 루프의 사이클만** 센다 — `phases.P4.cycle_from`(사이클 목록의 위치) 뒤의 것만이다. 그 위치는
       P4 를 통과시킬 때와 새 head 의 P2 게이트가 P3~P6 을 무효화할 때 지금 사이클 수로 옮겨진다. 안 그러면
       새 head 로 P4 를 다시 돌 때 앞 루프의 사이클과 합쳐져 첫 사이클에서 거짓 STOP 이 난다.
    """
    raw = rev.get("cycles")
    raw = raw if isinstance(raw, list) else []
    start = _nnint(pfield(rev, "P4", "cycle_from", 0)) or 0
    n = sum(1 for cy in raw[start:] if isinstance(cy, dict) and cy.get("phase") == "P4"
            and ("at" in cy or "logged_at" in cy))
    return max(rnd(rev, "P4"), n)


# ── 검증-수정 반복 · 근본 원인 · P3 이어받기(LOOP_LIMIT·NON_RENDER_PATTERNS 주석) ──────────
def verify_loops(rev):
    """(센 반복 수, 사람이 확인한 지점) — 기록이 없거나 망가졌으면 (0, 0)(validate 가 따로 잡는다)."""
    lp = rev.get("loops") if isinstance(rev.get("loops"), dict) else {}
    return (_nnint(lp.get("verify")) or 0), (_nnint(lp.get("acked")) or 0)


def loops_over(rev):
    """사람이 마지막으로 확인한 뒤 검증-수정 반복이 LOOP_LIMIT 을 넘었나."""
    v, ack = verify_loops(rev)
    return v - ack > LOOP_LIMIT


def verification_started(rev, head):
    """그 head 에서 P3~P6 검증이 있었나 — 통과한 단계가 있거나(R3 가 새 head 마다 pass 를 되돌리므로 pass 는 그 head 의
    것이다) 그 head 에 묶인 P3~P5 리뷰가 있다. wip 은 보지 않는다 — R3 가 wip 을 되돌리지 않아 옛 head 의 wip 이 남는다
    (격리 검증 지적). 이어받은 P3 도 보지 않는다 — 그 head 에서 한 검증이 아니다. 검증을 시작하기 전의 게이트
    수정(analyze 빨강 등)은 반복으로 세지 않는다."""
    lr3 = latest_review(rev, "P3")
    if pstat(rev, "P3") == "pass" and not (isinstance(lr3, dict) and lr3.get("carried_from")):
        return True
    if any(pstat(rev, p) == "pass" for p in ("P4", "P5", "P6")):
        return True
    return any(isinstance(e, dict) and e.get("kind") == "review" and e.get("phase") in REVIEW_PHASES
               and e.get("head_commit") == head and not e.get("carried_from") for e in _evlist(rev))


_THEME_BAD = re.compile(r"[|\r\n]")   # 근본 원인 이름은 route 사유를 거쳐 status.md 표에 들어간다 — 표를 깨는 문자는 받지 않는다


def _theme_ok(x):
    return isinstance(x, str) and bool(x.strip()) and not _THEME_BAD.search(x) and len(x.strip()) <= 60


def _themes(cy):
    th = cy.get("themes") if isinstance(cy, dict) else None
    return [x.strip() for x in th if isinstance(x, str) and x.strip()] if isinstance(th, list) else []


def repeated_themes(rev):
    """가장 최근 P5 사이클의 근본 원인 가운데 앞선 P5 사이클에도 나온 것(같은 원인의 새 변형)."""
    p5 = [c for c in _dicts(rev.get("cycles")) if c.get("phase") == "P5"]
    if not p5:
        return set()
    return set(_themes(p5[-1])) & {t for c in p5[:-1] for t in _themes(c)}


def redesigned_themes(rev):
    """재설계(국소 패치가 아니라 원인을 고친 수정)를 마친 근본 원인 — add-evidence … --theme --redesign."""
    return {e["theme"].strip() for e in _evlist(rev) if isinstance(e, dict) and e.get("redesign") is True
            and isinstance(e.get("theme"), str) and e["theme"].strip()}


def render_paths_hit(paths):
    """바뀐 파일 가운데 화면과 무관한 경로(NON_RENDER_PATTERNS) 밖에 있는 것 — 이것이 하나라도 있으면 이어받지 않는다."""
    pats = [re.compile(p) for p in NON_RENDER_PATTERNS]
    force = [re.compile(p) for p in RENDER_FORCE_PATTERNS]
    return [p for p in paths if not (isinstance(p, str) and any(rx.search(p) for rx in pats)
                                     and not any(rx.search(p) for rx in force))]

_SHA = re.compile(r"^[0-9a-fA-F]{7,40}$")


def changed_paths(prev_head, new_head, root=None):
    """두 커밋 사이 바뀐 파일(이름 바꿈은 양쪽 경로). git 이 실패하면 None — «모른다» 를 «변경 없음» 으로 읽지 않는다.

    -z 로 읽는다 — 그냥 읽으면 한글 같은 비-ASCII 경로가 따옴표와 8진수로 나와 경로 판정이 빗나간다. head 는 16진수 커밋
    표기만 받는다(«--output=…» 같은 값이 git 옵션으로 읽히지 않게). 부르는 쪽 환경의 GIT_DIR 류는 지운다."""
    if not (isinstance(prev_head, str) and _SHA.match(prev_head) and isinstance(new_head, str) and _SHA.match(new_head)):
        return None
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    try:
        out = subprocess.run(["git", "-C", str(root or GIT_ROOT), "diff", "-z", "--name-only", "--no-renames", prev_head, new_head],
                             capture_output=True, timeout=60, env=env)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    return [x for x in out.stdout.decode("utf-8", errors="replace").split("\0") if x.strip()]


def _ref_ok(ref, root=None):
    """마무리 정리 fixed 의 근거가 실물인가 — 레포 상대 경로의 있는 파일이거나 git 이 아는 커밋(QA 쪽 _fixed_ref_kind 와 같은 기준)."""
    root = Path(root or GIT_ROOT)
    if not (isinstance(ref, str) and ref.strip()):
        return False
    ref = ref.strip()
    if not os.path.isabs(ref) and ".." not in ref.split("/") and (root / ref).is_file():
        return True
    if not _SHA.match(ref):
        return False
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    try:
        out = subprocess.run(["git", "-C", str(root), "cat-file", "-e", f"{ref}^{{commit}}"], capture_output=True, timeout=20, env=env)
    except (OSError, subprocess.SubprocessError):
        return False
    return out.returncode == 0


def _cause_text_problem(cause):
    """원인 분석 문장의 길이·`파일:라인` 형식 — 문제 문구 또는 None(순수, validate 와 명령이 함께 쓴다)."""
    text = cause.strip() if isinstance(cause, str) else ""
    if len(text) < MIN_ANALYSIS_CAUSE:
        return f"원인(cause)이 {MIN_ANALYSIS_CAUSE}자 미만이다"
    if not FILE_LINE_RE.search(text):
        return "원인(cause)에 `파일:라인` 근거가 없다"
    return None


def _cause_file_problem(cause, root=None):
    """원인 분석의 `파일:라인` 이 실제로 있는가 — 문제 문구 또는 None(ack-analysis 가 적는 순간에만 본다)."""
    m = FILE_LINE_RE.search(cause or "")
    if not m:
        return "`파일:라인` 근거가 없다"
    rel = m.group(1)
    if os.path.isabs(rel) or ".." in rel.split("/"):
        return f"레포 상대 경로가 아니다: {rel}"
    f = Path(root or GIT_ROOT) / rel
    if not f.is_file():
        return f"가리키는 파일이 없다: {rel}"
    with open(f, encoding="utf-8", errors="replace") as fh:
        n = sum(1 for _ in fh)
    if int(m.group(2)) < 1 or int(m.group(2)) > n:
        return f"라인이 파일 범위를 벗어난다: {m.group(0)} (파일 {n}줄)"
    return None


def p3_carry_problem(rev, track, prev_head, new_head, paths):
    """P3 이어받기를 막는 이유(없으면 None) — 순수 함수다. paths 는 부르는 쪽이 git 으로 구한다(None = 못 구함)."""
    if not prev_head:
        return "앞 P2 GREEN 게이트가 없다(첫 게이트) — 이어받을 P3 가 없다"
    if not new_head or prev_head == new_head:
        return "새 head 가 앞 head 와 같다"
    if pstat(rev, "P3") == "skip":
        return "P3 가 skip 이다 — 이어받을 시각 대조가 없다"
    if not phase_done(rev, "P3", track):
        return "앞 head 에서 P3 가 끝나지 않았다(통과 · 수렴 · 정족수 리뷰)"
    lr = latest_review(rev, "P3")
    if not (_review_ok(lr, rev) and lr.get("head_commit") == prev_head):
        return f"최신 P3 리뷰가 앞 head({prev_head}) 에 묶여 있지 않다"
    if not _isolated_quorum(lr, rev):            # 옛 Codex 단독 리뷰를 새 head 증거로 되살리지 않는다
        return f"출처 P3 리뷰가 격리 검증자 {review_min_of(rev)}명 이상이 아니다(옛 Codex 정족수 리뷰는 이어받지 않는다)"
    if paths is None:
        return "바뀐 파일을 구하지 못했다(git diff 실패) — 모르면 이어받지 않는다"
    if len(paths) > CARRY_MAX_PATHS:
        return f"바뀐 파일이 {len(paths)}개로 너무 많다(> {CARRY_MAX_PATHS})"
    hit = render_paths_hit(paths)
    if hit:
        return "화면과 무관하다고 정한 경로 밖의 파일이 바뀌었다: " + ", ".join(hit[:8]) + (" …" if len(hit) > 8 else "")
    return None


def track_branch(track):
    rev = rev_of(track)
    ex = _d(rev.get("exec")) if rev else {}
    if ex.get("branch"):
        return ex["branch"]
    return track.get("branch")


def counts_of(rev):
    c = _d(rev.get("counts"))
    return c.get("open_gaps", None), c.get("needs_sim", None)


def _int_or_none(v):
    return v if (v is None or (isinstance(v, int) and not isinstance(v, bool))) else "BAD"   # bool 은 정수 아님


def _evlist(rev):
    ev = rev.get("evidence", [])
    return ev if isinstance(ev, list) else []


def _dicts(container):
    """리스트 안의 dict 항목만(손편집 손상 SSOT 에서 .get 크래시 방지). 비-리스트는 빈 리스트."""
    return [x for x in container if isinstance(x, dict)] if isinstance(container, list) else []


def open_blocks(rev):
    bs = rev.get("blocks", [])
    return [b for b in bs if isinstance(b, dict) and b.get("status", "open") == "open"] if isinstance(bs, list) else []


def open_awaiting(rev):
    aw = (rev or {}).get("awaiting", [])
    return [w for w in aw if isinstance(w, dict)] if isinstance(aw, list) else []


def approval_evidence(rev, scope):
    return [e for e in _evlist(rev) if isinstance(e, dict) and e.get("kind") == "approval" and e.get("scope") == scope]


def latest_gate(rev, phase):
    gates = [e for e in _evlist(rev) if isinstance(e, dict) and e.get("kind") == "gate" and e.get("phase") == phase]
    return gates[-1] if gates else None


def latest_green_gate(rev, phase):
    """가장 최근 GREEN 게이트 — R3 의 «새 head» 판정 기준. RED 게이트를 앞 head 로 읽으면 GREEN@A → RED@B → GREEN@B 에서
    B 를 새 head 로 못 알아봐 A 의 P3~P5 통과가 B 에 남는다(격리 검증 지적)."""
    gates = [e for e in _evlist(rev) if isinstance(e, dict) and e.get("kind") == "gate" and e.get("phase") == phase
             and e.get("result") == "GREEN"]
    return gates[-1] if gates else None


def latest_review(rev, phase):
    revs = [e for e in _evlist(rev) if isinstance(e, dict) and e.get("kind") == "review" and e.get("phase") == phase]
    return revs[-1] if revs else None


def review_min_problems(rev):
    """리비전별 리뷰 정족수 기록이 온전한가 — 문제 문구 목록(빈 목록 = 온전). 필드가 없으면 기본(REVIEW_MIN)이라 문제 없음.
    온전하다 = review_min 이 비-bool 정수 REVIEW_MIN_FLOOR..REVIEW_MIN 이고 review_min_set 에 누가·언제·사유가 있다."""
    if not isinstance(rev, dict):
        return []
    meta = rev.get("review_min_set")
    if "review_min" not in rev:
        return [] if meta is None else ["review_min_set 만 있고 review_min 이 없다(set-review-min 으로만 기록)"]
    n = rev.get("review_min")
    if not (isinstance(n, int) and not isinstance(n, bool) and REVIEW_MIN_FLOOR <= n <= REVIEW_MIN):
        return [f"review_min {n!r} 은 {REVIEW_MIN_FLOOR}..{REVIEW_MIN} 정수여야"]
    if not isinstance(meta, dict):
        return ["review_min 에 기록(review_min_set: by·at·reason)이 없다 — set-review-min 으로만 기록"]
    out = []
    miss = [k for k in ("by", "at", "reason") if not _nonempty_str(meta.get(k))]
    if miss:
        out.append(f"review_min_set 에 {'·'.join(miss)} 가 없다(누가·언제·사유)")
    if "page" in meta and not _nonempty_str(meta.get("page")):
        out.append("review_min_set.page 는 비지 않은 문자열이어야")
    return out


def review_min_of(rev):
    """이 리비전의 리뷰 정족수 — 온전한 review_min 이 있으면 그 값, 기록이 망가졌으면 REVIEW_MIN(fail-closed).
    기록이 없으면 검증 정책 리비전은 POLICY_REVIEW_MIN, 옛 리비전은 REVIEW_MIN 이다."""
    if review_min_problems(rev):
        return REVIEW_MIN
    if isinstance(rev, dict) and "review_min" in rev:
        return rev["review_min"]
    return POLICY_REVIEW_MIN if policy_on(rev) else REVIEW_MIN


# ── 검증 정책 리비전(VERIFY_RULE 주석) — 라운드 · 수렴 · STOP · 마무리 정리 ─────────────────────────────
def policy_on(rev):
    """이 리비전이 검증 정책을 따르는가 — add-track 이 붙인 표지가 정확히 있을 때만."""
    return isinstance(rev, dict) and rev.get("verify_rule") == VERIFY_RULE


def round_from(rev, phase):
    """지금 검증의 시작 위치(사이클 목록의 위치). 마친 검증이 새 head 로 무효가 될 때 옮겨진다."""
    return _nnint(pfield(rev, phase, "round_from", 0)) or 0


def policy_rounds(rev, phase):
    """지금 검증의 라운드 — [(사이클 목록 위치, 사이클)]. 라운드 = round_from 뒤의 그 단계 사이클 한 건."""
    raw = rev.get("cycles") if isinstance(rev, dict) else None
    raw = raw if isinstance(raw, list) else []
    start = round_from(rev, phase)
    return [(i, c) for i, c in enumerate(raw) if i >= start and isinstance(c, dict) and c.get("phase") == phase]


def round_clean(cy, rev):
    """HIGH 가 정수 0 이고 검증자 수가 정족수 이상인 라운드. 정족수가 모자란 라운드는 깨끗한 라운드로 치지 않는다(불확실=결함)."""
    return _nnint(cy.get("high")) == 0 and _isolated_quorum(cy, rev)


def close_rule_on(rev):
    """이 검증 정책 리비전이 1라운드 종료 표지(CLOSE_RULE 주석)를 정확히 달았나."""
    return policy_on(rev) and rev.get("close_rule") == CLOSE_RULE


def close_min_of(rev):
    """검증을 마칠 수 있는 최소 라운드 — 1라운드 종료 표지면 CLOSE_RULE_MIN, 아니면 POLICY_CLOSE_MIN."""
    return CLOSE_RULE_MIN if close_rule_on(rev) else POLICY_CLOSE_MIN


def close_text(rev):
    """route·거부 문구에 쓰는 종료 조건 — 그 리비전이 따르는 규칙의 말로."""
    if close_rule_on(rev):
        return "가장 최근 라운드 HIGH 0 이면 1라운드에서도 마친다(1라운드 종료 규칙)"
    return "2라운드 이상·가장 최근 라운드 HIGH 0 이면 마친다(검증 정책)"


def policy_converged(rev, phase):
    """그 단계 검증을 마쳤나 — 라운드가 close_min_of(rev) 이상이고 가장 최근 라운드가 깨끗하다."""
    rs = policy_rounds(rev, phase)
    return len(rs) >= close_min_of(rev) and round_clean(rs[-1][1], rev)


def analysis_for(rev, phase):
    """지금 검증의 3라운드 원인 분석 기록(ack-analysis) — 없으면 None."""
    seq = round_from(rev, phase)
    for a in _dicts(rev.get("analyses")):
        if a.get("phase") == phase and a.get("seq_from") == seq:
            return a
    return None


def _round_high_text(cy, rev):
    h = _nnint(cy.get("high"))
    vc = cy.get("verifier_count")
    short = not _isolated_quorum(cy, rev)
    return (f"HIGH {h}건" if h else "HIGH 0건") + (f" · 검증자 {vc!r}명(정족수 {review_min_of(rev)}명 미달)" if short else "")


def policy_stop(rev, phase):
    """검증 정책의 STOP 사유(없으면 None) — 3라운드 HIGH 는 원인 분석, 4라운드 HIGH 는 사용자 보고."""
    rs = policy_rounds(rev, phase)
    n = len(rs)
    if not rs or policy_converged(rev, phase):
        return None
    last = rs[-1][1]
    if n >= POLICY_MAX_ROUND:
        return (f"{phase} {n}라운드에도 {_round_high_text(last, rev)} — 더 열지 않는다. 사용자에게 보고한다: 무엇이 왜 생겼고, "
                "왜 문제였고, 무엇을 시도했는지를 이해하기 쉽고 자세하게(검증 정책)")
    if n == POLICY_ANALYSIS_ROUND and analysis_for(rev, phase) is None:
        return (f"{phase} {n}라운드에도 {_round_high_text(last, rev)} — 격리 에이전트로 원인 분석(파일:라인) → 정책 충돌이면 "
                f"`dlp add-block` 으로 사용자에게 묻고, 아니면 분석을 `dlp ack-analysis <t> <rev> --phase {phase} --by <누가> "
                "--cause <원인> --policy-conflict no` 로 적은 뒤 고쳐서 4라운드(검증 정책)")
    return None


def triage_must_fix(impact, difficulty, time, rule=None):
    """마무리 정리 항목을 고쳐야 하나 — 이 판정은 이 함수 하나가 한다(TRIAGE_FIX_RULE 주석).

    참이면 고친다(fixed 로만 적는다), 거짓이면 보고한다. 등급이 H·M·L 밖이거나 모르는 규칙이면 None 이다 — validate 가
    그 항목을 거부하고, 부르는 쪽은 None 을 «고쳐야 한다» 로 읽는다(fail-closed)."""
    g = (impact, difficulty, time)
    if not all(x in TRIAGE_GRADES for x in g):
        return None
    rule = TRIAGE_FIX_RULE if rule is None else rule
    if rule == "overall_low":               # 종합 등급: H=3·M=2·L=1 합 3~4 = LOW(고친다) · 5~6 MID · 7~9 HIGH
        return sum({"H": 3, "M": 2, "L": 1}[x] for x in g) <= 4
    if rule == "all_low":
        return all(x == "L" for x in g)
    if rule == "any_low":
        return any(x == "L" for x in g)
    return None


def triage_need(rev, phase):
    """마무리 정리가 맡을 마지막 라운드 — (사이클, MED 수, LOW 수, 적어야 할 항목 수). 검증을 마치지 않았으면 None.
    P5 는 그 라운드에서 P6 로 넘긴 확정 GAP(gaps)을 뺀다. MED·LOW GAP 은 정리로 가므로 새 기록은 gaps 가 없다(정본)."""
    if not policy_converged(rev, phase):
        return None
    last = policy_rounds(rev, phase)[-1][1]
    med, low = _nnint(last.get("medium")) or 0, _nnint(last.get("low")) or 0
    gaps = (_nnint(last.get("gaps")) or 0) if phase == "P5" else 0
    return last, med, low, max(med + low - gaps, 0)


def triage_items(rev, phase, cycle_n):
    return [x for x in _dicts(rev.get("triage")) if x.get("phase") == phase and x.get("cycle") == cycle_n]


def triage_item_problems(x):
    """마무리 정리 항목 한 건의 문제 문구 목록(빈 목록 = 온전)."""
    out = []
    if x.get("phase") not in REVIEW_PHASES:
        out.append(f"phase '{x.get('phase')}' 는 P3·P4·P5 여야")
    if not (isinstance(x.get("cycle"), int) and not isinstance(x.get("cycle"), bool)):
        out.append("cycle(마지막 라운드 사이클 번호)이 정수가 아니다")
    if x.get("severity") not in TRIAGE_SEVERITIES:
        out.append(f"severity '{x.get('severity')}' 는 medium·low 여야")
    for k, what in (("desc", "상세 내용"), ("fix", "고치는 방법")):
        if not _nonempty_str(x.get(k)):
            out.append(f"{k}({what})가 비었다")
    for k in ("impact", "difficulty", "time"):
        if x.get(k) not in TRIAGE_GRADES:
            out.append(f"{k} '{x.get(k)}' 는 H·M·L 이어야")
    if x.get("status") not in TRIAGE_STATUS:
        out.append(f"status '{x.get('status')}' 는 fixed·reported 여야")
    if not _nonempty_str(x.get("id")):
        out.append("id 가 없다(add-triage 가 T1·T2… 를 붙인다)")
    if not _is_ts(x.get("at")):
        out.append(f"at '{x.get('at')}' 이 시각이 아니다")
    if x.get("status") == "fixed" and not _nonempty_str(x.get("ref")):
        out.append("fixed 인데 근거(ref — 고친 커밋 sha 나 시험 경로)가 없다")
    if x.get("status") == "reported" and "ref" in x:
        out.append("reported 는 ref 를 갖지 않는다(고치지 않고 보고서에 남기는 항목이다)")
    must = triage_must_fix(x.get("impact"), x.get("difficulty"), x.get("time"), rule=x.get("rule"))
    if must is None:
        out.append(f"판정할 수 없다(등급 또는 규칙 '{x.get('rule')}')")
    elif x.get("must_fix") is not must:
        out.append(f"must_fix {x.get('must_fix')!r} 가 규칙 '{x.get('rule')}' 판정 {must} 과 다르다")
    if must is not False and x.get("status") == "reported":
        out.append("고쳐야 하는 항목(종합 LOW)이 reported 로 남았다 — 고친 뒤 fixed 로 적는다")
    if must is False and x.get("status") == "fixed":
        out.append("고칠 항목이 아닌데(종합 LOW 아님) fixed 로 적었다 — 남은 것은 reported 로 보고서에 싣는다")
    return out


def triage_complete(rev, phase):
    """마무리 정리가 끝났나 — 마지막 라운드의 MED·LOW 개수만큼(P5 는 확정 GAP 을 뺀 만큼) 온전한 항목이 있다."""
    nd = triage_need(rev, phase)
    if nd is None:
        return False
    last, med, low, total = nd
    items = triage_items(rev, phase, last.get("n"))
    m = sum(1 for x in items if x.get("severity") == "medium")
    lw = sum(1 for x in items if x.get("severity") == "low")
    return (len(items) == total and m + lw == len(items) and m <= med and lw <= low
            and not any(triage_item_problems(x) for x in items))


def _review_phases_of(rev, track=None):
    """마무리 정리를 보는 단계 — P3·P4·P5 가운데 skip(시각 대조 면제)이 아닌 것."""
    return [p for p in sorted(REVIEW_PHASES) if pstat(rev, p) != "skip"]


def triage_missing(rev):
    """마무리 정리가 끝나지 않은 단계 — 검증을 마친 단계만 본다(마치지 않은 단계는 단계 완료가 따로 막는다)."""
    return [p for p in _review_phases_of(rev) if policy_converged(rev, p) and not triage_complete(rev, p)]


def triage_current(rev):
    """지금 검증들의 마지막 라운드에 묶인 정리 항목 — 마친 검증이 새 head 로 다시 열리면 옛 항목은 여기서 빠진다."""
    out = []
    for p in _review_phases_of(rev):
        nd = triage_need(rev, p)
        if nd is not None:
            out += triage_items(rev, p, nd[0].get("n"))
    return out


def triage_unsealed(rev):
    """고쳤다고 적었는데 그 뒤 게이트를 다시 초록으로 만든 봉인(triage_seals)이 덮지 않은 정리 항목 id."""
    sealed = {i for sl in _dicts(rev.get("triage_seals")) for i in (sl.get("items") or []) if isinstance(i, str)}
    return [x.get("id") for x in triage_current(rev) if x.get("status") == "fixed" and x.get("id") not in sealed]


def triage_fix_problem(rev, track, prev_head, new_head, paths):
    """«마무리 정리에서 고친 코드» 게이트(--triage-fix)를 막는 이유(없으면 None) — 순수 함수다(paths 는 부르는 쪽이 git 으로).

    마무리 정리 규칙 — 고친 뒤에는 게이트만 다시 초록으로
    만들고 P3~P5 검증을 다시 돌리지 않는다. 그래서 받는 경우를 좁힌다: 표지 리비전이고, 앞 head 에서 P3~P5 를 마쳤고(통과 ·
    수렴 · 그 head 에 묶인 정족수 리뷰), 마무리 정리가 다 적혔고, 아직 봉인되지 않은 fixed 항목이 있다."""
    if not policy_on(rev):
        return "검증 정책 리비전이 아니다 — 옛 리비전은 새 head 게이트가 P3~P6 을 되돌린다(R3)"
    if not prev_head:
        return "앞 P2 GREEN 게이트가 없다"
    if not new_head or prev_head == new_head:
        return "새 head 가 앞 head 와 같다 — 고친 커밋의 head 로 적는다"
    for p in ("P3", "P4", "P5"):
        if not phase_done(rev, p, track):
            return f"{p} 를 아직 마치지 않았다 — 마무리 정리 수정은 P3~P5 를 모두 마친 뒤에만 받는다"
        if pstat(rev, p) == "skip":
            continue
        lr = latest_review(rev, p)
        if not (_review_ok(lr, rev) and lr.get("head_commit") == prev_head):
            return f"{p} 의 최신 리뷰가 앞 head({prev_head}) 에 묶여 있지 않다"
    miss = triage_missing(rev)
    if miss:
        return f"마무리 정리가 다 적히지 않았다({', '.join(miss)}) — add-triage 를 먼저 끝낸다"
    if not triage_unsealed(rev):
        return "봉인할 fixed 항목이 없다 — 고칠 항목이 없으면 이 표시를 쓰지 않는다"
    if paths is None:
        return "바뀐 파일을 구하지 못했다(git diff 실패) — 모르면 봉인하지 않는다"
    if not paths or len(paths) > CARRY_MAX_PATHS:
        return f"바뀐 파일이 {len(paths)}개다 — 고친 커밋이 없거나 너무 넓다(> {CARRY_MAX_PATHS}, 대개 dev 병합)"
    return None


def _triage_seal_problems(rev, tri):
    """I-TF 마무리 정리 봉인(--triage-fix) — 봉인 · 그 게이트 · 새 head 로 옮겨 적은 리뷰가 서로 맞는가. 순수 함수다(바뀐 파일은 봉인이 들고 있다)."""
    out = []
    evs = rev.get("evidence") if isinstance(rev.get("evidence"), list) else []
    seals = rev.get("triage_seals")
    if seals is not None and (not isinstance(seals, list) or not all(isinstance(x, dict) for x in seals)):
        return [("I1-type", "triage_seals 는 dict 리스트여야")]
    seals = seals or []
    by_id = {x.get("id"): (i, x) for i, x in enumerate(tri)}
    seen = set()
    for k, sl in enumerate(seals):
        where = f"triage_seal({k + 1} {sl.get('from_head')}→{sl.get('to_head')})"
        fh, th, tn = sl.get("from_head"), sl.get("to_head"), _nnint(sl.get("triage_n"))
        if not (_nonempty_str(fh) and _nonempty_str(th) and fh != th and _is_ts(sl.get("at"))):
            out.append(("I-TF", f"{where} 앞·새 head 가 다른 커밋 문자열이고 시각(at)이 있어야"))
        ps = sl.get("paths")
        if not (isinstance(ps, list) and ps and all(isinstance(x, str) for x in ps) and len(ps) <= CARRY_MAX_PATHS):
            out.append(("I-TF", f"{where} paths 는 1..{CARRY_MAX_PATHS}개 문자열 리스트여야(바뀐 파일 목록)"))
        its = sl.get("items")
        if not (isinstance(its, list) and its and all(isinstance(x, str) for x in its)):
            out.append(("I-TF", f"{where} items(봉인한 fixed 항목 id)가 없다"))
            its = []
        if tn is None or tn > len(tri):
            out.append(("I-TF", f"{where} triage_n {sl.get('triage_n')!r} 이 정리 항목 수 이하 정수가 아니다"))
        for i_ in its:
            pos, x = by_id.get(i_, (None, {}))
            if pos is None or x.get("status") != "fixed" or tn is None or pos >= tn:
                out.append(("I-TF", f"{where} 의 {i_} 는 봉인 앞에 적힌 fixed 항목이 아니다"))
            if i_ in seen:
                out.append(("I-TF", f"{where} 의 {i_} 를 두 번 봉인했다"))
            seen.add(i_)
        if not any(e.get("kind") == "gate" and e.get("phase") == "P2" and e.get("result") == "GREEN" and e.get("head_commit") == th
                   and e.get("triage_fix") is True for e in _dicts(evs)):
            out.append(("I-TF", f"{where} 에 맞는 P2 GREEN --triage-fix 게이트(head {th})가 없다"))
    to_heads = {sl.get("to_head"): sl.get("from_head") for sl in seals}
    for i, e in enumerate(evs):
        if not isinstance(e, dict):
            continue
        if "triage_fix" in e and not (e.get("triage_fix") is True and e.get("kind") == "gate" and e.get("phase") == "P2"
                                      and e.get("result") == "GREEN" and e.get("head_commit") in to_heads):
            out.append(("I-TF", f"evidence({e.get('kind')} {e.get('head_commit')}) 의 triage_fix 는 봉인이 있는 P2 GREEN 게이트에만 붙는다"))
        if "triage_from" in e:
            where = f"evidence(마무리 정리로 옮긴 {e.get('phase')} 리뷰 {e.get('head_commit')})"
            src_head = e.get("triage_from")
            if e.get("kind") != "review" or e.get("phase") not in REVIEW_PHASES or to_heads.get(e.get("head_commit")) != src_head:
                out.append(("I-TF", f"{where} 는 봉인(앞 head {src_head} → 새 head)에 맞는 P3·P4·P5 리뷰여야"))
                continue
            src = [x for x in evs[:i] if isinstance(x, dict) and x.get("kind") == "review" and x.get("phase") == e.get("phase")
                   and x.get("head_commit") == src_head and _review_ok(x, rev)]
            if not src:
                out.append(("I-TF", f"{where} 의 출처 리뷰(앞 head {src_head} · SOUND · 정족수)가 앞에 없다"))
            elif any(src[-1].get(k) != e.get(k) for k in ("verifier_count", "verdict", *PANEL_FIELDS)):
                out.append(("I-TF", f"{where} 의 검증자 수·판정이 출처 리뷰와 다르다"))
    return out


def policy_problems(rev):
    """검증 정책 기록의 문제 — [(코드, 문구)]. 옛 리비전은 정책 필드가 하나도 없어야 하고, 표지 리비전은 라운드·분석·정리가 온전해야 한다."""
    out = []
    if not isinstance(rev, dict):
        return out
    cyl = rev.get("cycles") if isinstance(rev.get("cycles"), list) else []
    on = policy_on(rev)
    if "verify_rule" in rev and not on:
        out.append(("I1-type", f"verify_rule {rev.get('verify_rule')!r} 는 '{VERIFY_RULE}' 여야(add-track 만 붙인다)"))
    if "close_rule" in rev and not close_rule_on(rev):          # CLOSE_RULE 주석
        out.append(("I1-type", f"close_rule {rev.get('close_rule')!r} 는 검증 정책 리비전에만 '{CLOSE_RULE}' 로 붙는다"
                               "(add-track · set-close-rule)"))
    meta = rev.get("close_rule_set")
    if meta is not None:
        if "close_rule" not in rev:
            out.append(("I1-type", "close_rule_set 만 있고 close_rule 이 없다(set-close-rule 로만 기록)"))
        elif not isinstance(meta, dict) or any(not _nonempty_str(meta.get(k)) for k in ("by", "at", "reason")):
            out.append(("I1-type", "close_rule_set 에 by·at·reason 이 다 있어야 한다(누가·언제·사유)"))
        elif "page" in meta and not _nonempty_str(meta.get("page")):
            out.append(("I1-type", "close_rule_set.page 는 비지 않은 문자열이어야"))
    if not on:
        for k in ("triage", "analyses", "triage_seals"):
            if rev.get(k):
                out.append(("I-VP", f"{k} 는 검증 정책 리비전에만 있다(옛 리비전의 MED·LOW 는 add-deferred)"))
        for e in _dicts(rev.get("evidence")):
            if "triage_fix" in e or "triage_from" in e:
                out.append(("I-VP", f"evidence({e.get('kind')}) 의 triage_fix·triage_from 은 검증 정책 리비전에만 있다"))
        for p in sorted(REVIEW_PHASES):
            if "round_from" in _d(_d(rev.get("phases")).get(p)):
                out.append(("I-VP", f"{p}.round_from 은 검증 정책 리비전에만 있다"))
        for cy in _dicts(cyl):
            if "verifier_count" in cy or "gaps" in cy or any(k in cy for k in PANEL_FIELDS):
                out.append(("I-VP", f"cycle({cy.get('n')}) 의 verifier_count·gaps 는 검증 정책 리비전에만 있다"))
        return out
    if rev.get("metrics_rev") is None:
        out.append(("I-VP", "검증 정책 리비전인데 metrics_rev 가 없다 — 라운드마다 심각도가 있어야 HIGH 를 센다"))
    ns = [cy.get("n") for cy in _dicts(cyl)]
    if any(not (isinstance(n, int) and not isinstance(n, bool)) for n in ns) or len(set(ns)) != len(ns):
        out.append(("I-VP", f"사이클 번호(n)가 겹치지 않는 정수가 아니다: {ns}"))
    for cy in _dicts(cyl):
        where = f"cycle({cy.get('n')})"
        vc = cy.get("verifier_count")
        if problem := panel_problem(cy):
            out.append(("I-VP", f"{where} {problem}"))
        if cy.get("phase") in REVIEW_PHASES:
            if not (isinstance(vc, int) and not isinstance(vc, bool) and vc >= REVIEW_MIN_FLOOR):
                out.append(("I-VP", f"{where} {cy.get('phase')} 라운드에 격리 검증자 수(verifier_count≥{REVIEW_MIN_FLOOR})가 없다"))
        elif "verifier_count" in cy or any(k in cy for k in PANEL_FIELDS):
            out.append(("I-VP", f"{where} verifier_count 는 P3·P4·P5 라운드에만 쓴다"))
        if "gaps" in cy:
            g, tot = _nnint(cy.get("gaps")), (_nnint(cy.get("medium")) or 0) + (_nnint(cy.get("low")) or 0)
            if cy.get("phase") != "P5" or g is None or g > tot:
                out.append(("I-VP", f"{where} gaps {cy.get('gaps')!r} 는 P5 라운드의 MED·LOW 합({tot}) 이하 정수여야"))
    for p in sorted(REVIEW_PHASES):
        rf = pfield(rev, p, "round_from")
        if rf is not None and (_nnint(rf) is None or rf > len(cyl)):
            out.append(("I1-type", f"{p}.round_from {rf!r} 는 사이클 수 이하의 비-bool 정수≥0 이어야"))
            continue
        rs = policy_rounds(rev, p)
        if len(rs) > POLICY_MAX_ROUND:
            out.append(("I-VP", f"{p} 라운드가 {len(rs)}개 — {POLICY_MAX_ROUND}라운드가 끝이다"))
        for k in range(close_min_of(rev) - 1, len(rs) - 1):
            if round_clean(rs[k][1], rev):
                out.append(("I-VP", f"{p} {k + 1}라운드에서 검증을 마쳤는데 라운드가 더 있다 — 마친 검증은 새 head 게이트 뒤에 새로 연다"))
                break
        if len(rs) >= POLICY_MAX_ROUND:
            a = analysis_for(rev, p)
            ca = _nnint(a.get("cycles_at")) if a else None
            if a is None or ca is None or rs[POLICY_MAX_ROUND - 1][0] < ca:
                out.append(("I-VP", f"{p} {POLICY_MAX_ROUND}라운드가 3라운드 원인 분석 기록(ack-analysis) 없이, 또는 그보다 먼저 열렸다"))
    seen = set()
    used_blocks = set()
    blocks = {b.get("id"): b for b in _dicts(rev.get("blocks"))}
    for a in _dicts(rev.get("analyses")):
        where = f"analysis({a.get('phase')}@{a.get('seq_from')})"
        if a.get("phase") not in REVIEW_PHASES:
            out.append(("I-VP", f"{where} phase 는 P3·P4·P5 여야"))
            continue
        key = (a.get("phase"), a.get("seq_from"))
        if key in seen:
            out.append(("I-VP", f"{where} 같은 검증의 원인 분석이 둘이다"))
        seen.add(key)
        sf, ca = _nnint(a.get("seq_from")), _nnint(a.get("cycles_at"))
        if sf is None or ca is None or ca > len(cyl) or sf > ca:
            out.append(("I-VP", f"{where} seq_from·cycles_at 이 사이클 위치가 아니다"))
            continue
        r3 = [(i, c) for i, c in enumerate(cyl) if i >= sf and isinstance(c, dict) and c.get("phase") == a["phase"]]
        if len(r3) < POLICY_ANALYSIS_ROUND or r3[POLICY_ANALYSIS_ROUND - 1][0] >= ca or round_clean(r3[POLICY_ANALYSIS_ROUND - 1][1], rev):
            out.append(("I-VP", f"{where} 3라운드에 HIGH 가 남은 검증에만, 3라운드 뒤에 적는다"))
        if not (_nonempty_str(a.get("by")) and _nonempty_str(a.get("cause")) and _is_ts(a.get("at"))):
            out.append(("I-VP", f"{where} 누가(by)·원인(cause)·시각(at)이 없다"))
        elif _cause_text_problem(a.get("cause")):
            out.append(("I-VP", f"{where} {_cause_text_problem(a.get('cause'))}"))
        if not isinstance(a.get("policy_conflict"), bool):
            out.append(("I-VP", f"{where} policy_conflict 는 bool 이어야"))
        elif a["policy_conflict"]:
            b = _d(blocks.get(a.get("block")))
            bca = _nnint(b.get("cycles_at"))
            if b.get("status") != "resolved":
                out.append(("I-VP", f"{where} 정책 충돌이면 사용자 답을 받은(resolved) ⛔BLOCK 을 block 으로 가리켜야"))
            elif (bca is None or len(r3) < POLICY_ANALYSIS_ROUND or bca <= r3[POLICY_ANALYSIS_ROUND - 1][0] or bca > ca):
                out.append(("I-VP", f"{where} 의 ⛔BLOCK 은 3라운드 뒤·분석 앞에 세운 블록이어야(cycles_at)"))
            if a.get("block") in used_blocks:
                out.append(("I-VP", f"{where} 의 ⛔BLOCK {a.get('block')} 을 다른 분석이 이미 가리킨다"))
            used_blocks.add(a.get("block"))
        elif a.get("block") is not None:
            out.append(("I-VP", f"{where} 정책 충돌이 아니면 block 을 적지 않는다"))
    tri = _dicts(rev.get("triage"))
    ids = [x.get("id") for x in tri]
    if len(set(ids)) != len(ids):
        out.append(("I-TR", f"정리 항목 id 가 겹친다: {ids}"))
    out += _triage_seal_problems(rev, tri)
    by_cycle = {}
    for x in _dicts(rev.get("triage")):
        where = f"triage({x.get('phase')}#{x.get('cycle')} {str(x.get('desc'))[:20]})"
        for prob in triage_item_problems(x):
            out.append(("I-TR", f"{where} {prob}"))
        by_cycle.setdefault((x.get("phase"), x.get("cycle")), []).append(x)
    cyc_by = {(c.get("phase"), c.get("n")): c for c in _dicts(cyl)}
    for (p, n), items in by_cycle.items():
        c = cyc_by.get((p, n))
        if c is None:
            out.append(("I-TR", f"triage({p}#{n}) 가 가리키는 {p} 라운드 사이클이 없다"))
            continue
        med, low = _nnint(c.get("medium")) or 0, _nnint(c.get("low")) or 0
        gaps = (_nnint(c.get("gaps")) or 0) if p == "P5" else 0
        m = sum(1 for x in items if x.get("severity") == "medium")
        lw = sum(1 for x in items if x.get("severity") == "low")
        if m > med or lw > low or m + lw > max(med + low - gaps, 0):
            out.append(("I-TR", f"triage({p}#{n}) 항목 MED {m}·LOW {lw} 가 그 라운드의 MED {med}·LOW {low}"
                                + (f"(확정 GAP {gaps} 제외)" if gaps else "") + " 보다 많다"))
    return out


def panel_problem(record):
    if not any(field in record for field in PANEL_FIELDS):
        return None
    author, voters = record.get("author_id"), record.get("verifier_ids")
    if type(record.get("panel_rev")) is not int or record["panel_rev"] != PANEL_REV:
        return "검증자 신원 기록에 panel_rev 가 없다"
    if not isinstance(author, str) or not VERIFIER_ID_RE.fullmatch(author):
        return "--author-id 는 codex:·claude:·human: 접두와 실제 작업자 ID를 함께 쓴다"
    if not isinstance(voters, list) or not voters or any(
        not isinstance(v, str) or not VERIFIER_ID_RE.fullmatch(v) for v in voters
    ):
        return "적어도 한 명의 실제 격리 검증자 --verifier-id 가 필요하다"
    # 같은 실제 ID에 실행기 접두나 대소문자만 바꿔 적어도 한 명이다.
    ids = {v.split(":", 1)[1].casefold().lstrip("/") for v in voters}
    if len(ids) != len(voters):
        return "같은 검증자 ID가 중복됐다"
    if author.split(":", 1)[1].casefold().lstrip("/") in ids:
        return "작업자와 검증자 ID가 같다 — 자기검증은 정족수에 포함하지 않는다"
    if _nnint(record.get("verifier_count")) != len(voters):
        return "--verifier-count 는 실제 --verifier-id 수와 같아야 한다"
    return None


def panel_fields(a):
    if a.author_id is None and a.verifier_id is None:
        return {}
    data = {"panel_rev": PANEL_REV, "author_id": a.author_id, "verifier_ids": a.verifier_id or [],
            "verifier_count": a.verifier_count if a.verifier_count is not None else len(a.verifier_id or [])}
    if problem := panel_problem(data):
        raise SystemExit(problem)
    return data


def _isolated_quorum(e, rev):
    """격리 검증자 수가 그 리비전의 정족수(review_min_of — 기본 REVIEW_MIN) 이상인가 — bool/int 타입 엄격.
    rev 를 기본값 없이 받는다 — 리비전 문맥 없이 부르면 리비전 정족수를 빠뜨린 채 REVIEW_MIN 으로 판정하게 된다."""
    vc = e.get("verifier_count")
    return _nnint(vc) is not None and vc >= quorum_need(e, rev) and panel_problem(e) is None


def is_ac_review(e):
    """계획-테스트 대조 리뷰인가(AC_TRACE 주석) — 라운드 정족수가 아니라 AC_REVIEW_MIN 을 쓴다."""
    return isinstance(e, dict) and e.get("kind") == "review" and e.get("phase") == "P2" and e.get("scope") == AC_REVIEW_SCOPE


def quorum_need(e, rev):
    return AC_REVIEW_MIN if is_ac_review(e) else review_min_of(rev)


def _review_ok(e, rev):
    """이 리뷰 증거가 정족수·SOUND 인가 — bool/int 타입 엄격(문자열 truthy·캐스팅 예외 방지).

    정족수는 격리 검증자 수만 센다(REVIEW_QUORUM_REV 주석). Codex 표 하나로 채우는 길은 표지가 없는
    옛 기록에만 남는다. 검증자 수의 기준은 그 리뷰가 든 리비전의 정족수다(REVIEW_MIN_FLOOR 주석).
    """
    if not e or e.get("verdict") != "SOUND":
        return False
    if _isolated_quorum(e, rev):
        return True
    if policy_on(rev) or any(field in e for field in PANEL_FIELDS):
        return False
    return e.get("quorum_rev") is None and e.get("codex") is True


def has_review(rev, phase):
    """**최신** 리뷰 증거가 정족수·SOUND 인가(I-Q, R12). 옛 SOUND + 최신 UNSOUND 합성 차단."""
    return _review_ok(latest_review(rev, phase), rev)


# ── 수용조건 대조(AC_TRACE 주석) ─────────────────────────────────────────────────
def ac_trace_on(rev):
    return isinstance(rev, dict) and rev.get("ac_trace") == AC_TRACE


def latest_ac_check(rev):
    xs = [e for e in _evlist(rev) if isinstance(e, dict) and e.get("kind") == "ac_check"]
    return xs[-1] if xs else None


def latest_ac_review(rev):
    xs = [e for e in _evlist(rev) if is_ac_review(e)]
    return xs[-1] if xs else None


def _red_proven(rev):
    """P2 의 RED 기록 — 단독 실행은 regression 증거로, develop-batch 는 note 증거로 적는다(develop-batch «P2 닫은 뒤»)."""
    return any(isinstance(e, dict) and e.get("kind") in ("regression", "note") and e.get("phase") == "P2"
               and e.get("red_proven") is True for e in _evlist(rev))


def ac_trace_problems(rev, head=None, bind=True):
    """표지 리비전의 P2 완료에 빠진 것 — 문구 목록(빈 목록 = 다 있다). 표지 없는 리비전은 늘 빈 목록이다.

    bind=False(validate): 기록이 있는가만 본다 — 대조 기록 하나 · SOUND 대조 리뷰 하나 · RED 기록. P2 를 통과시킨 뒤 조건이
      바뀌어 새 대조를 적거나 UNSOUND 재검토를 적는 순간 원장이 막히면 안 되기 때문이다.
    bind=True(phase_done·route): 가장 최근 대조가 head(최신 P2 게이트)의 것이고, 가장 최근 대조 리뷰가 SOUND 이며 그 리뷰가
      본 수용조건 지문이 최근 대조와 같아야 한다. 리뷰를 head 가 아니라 지문으로 묶는 까닭: 검증자는 스펙과 테스트만 보므로
      lib/ 만 바뀐 새 head 에서 같은 검증을 다시 받을 까닭이 없고, 테스트가 빠지거나 태그가 틀어진 것은 새 head 의 대조가 잡는다."""
    if not ac_trace_on(rev):
        return []
    out = []
    ck = latest_ac_check(rev)
    if not ck or not _nonempty_str(ck.get("artifact_digest")):
        out.append("수용조건 대조 기록이 없다 — `dlp add-evidence <t> <rev> ac_check --spec ai_specs/<f>.md --head-commit <sha>`")
    elif bind and head is not None and ck.get("head_commit") != head:
        out.append(f"수용조건 대조의 head({ck.get('head_commit')})가 최신 P2 게이트 head({head})와 다르다 — 게이트를 적은 커밋으로 "
                   "ac_check 를 다시 적거나, 대조한 커밋이 더 새것이면 그 커밋으로 게이트를 다시 적는다")
    elif bind and _nonempty_str(_d(rev.get("approved")).get("ac_digest")) and ck.get("artifact_digest") != rev["approved"]["ac_digest"]:
        out.append("수용조건 대조의 지문이 승인 지문과 다르다 — 재승인했으면 그 스펙으로 ac_check 를 다시 적고 대조 리뷰도 다시 받는다")
    rv = latest_ac_review(rev)
    sound = rv if bind else next((e for e in reversed(_evlist(rev)) if is_ac_review(e) and _review_ok(e, rev)), None)
    if not _review_ok(sound, rev):
        out.append("계획-테스트 대조 리뷰(격리 1명 · 구현 코드 없이)가 SOUND 로 적히지 않았다 — "
                   f"`add-evidence <t> <rev> review --phase P2 --scope {AC_REVIEW_SCOPE} --verdict SOUND --verifier-count 1 "
                   "--head-commit <sha>`")
    elif bind and ck and sound.get("artifact_digest") != ck.get("artifact_digest"):
        out.append("대조 리뷰가 본 수용조건 지문이 지금 대조 기록과 다르다 — 스펙의 수용조건이 바뀌었으니 대조 리뷰를 다시 받는다")
    elif bind and ck and _nonempty_str(ck.get("tests_digest")) and sound.get("tests_digest") != ck.get("tests_digest"):
        # ④ 리뷰 뒤 같은 워커가 단언을 약하게 고치고 ac_check 만 새 head 로 다시 적는 길을 막는다. 지문이 없는 옛 리뷰도 여기서 걸린다
        out.append(f"대조 리뷰(head {sound.get('head_commit')}) 뒤 태그 단 시험이나 그 test/ 도우미가 바뀌었다(지금 대조 head "
                   f"{ck.get('head_commit')}). 대조 리뷰를 다시 받는다. 바뀐 시험만 보게 `python3 {AC_TRACE_PY} delta --spec "
                   f"{ck.get('spec')} --base {sound.get('head_commit')} --head {ck.get('head_commit')}` 로 나눈다"
                   "(스킬 _shared/ac-trace.md «다시 받는 검토»)")
    if not _red_proven(rev):
        out.append("RED 를 확인한 테스트 기록이 없다 — `add-evidence <t> <rev> regression --phase P2 --test-ref <파일> --red-proven "
                   "--note \"<명령·실패 요약>\"`")
    return out


def _load_ac_trace():
    """번들 ac_trace.py(이 파일의 형제)를 경로로 부른다 — sys.path 를 건드리지 않고 바이트코드도 남기지 않는다."""
    import importlib.util
    spec_ = importlib.util.spec_from_file_location("dlp_ac_trace", Path(__file__).resolve().parent / "ac_trace.py")
    mod = importlib.util.module_from_spec(spec_)
    sys.dont_write_bytecode = True
    spec_.loader.exec_module(mod)
    return mod


def _git_marker_above(path):
    """path 나 그 위 폴더에 .git 이 있는가 — git 이 «저장소가 아니다» 라고 답할 때 정말 저장소 밖인지 가른다."""
    p = Path(path).resolve()
    for d in (p, *p.parents):
        if (d / ".git").exists():
            return True
    return False


def ac_root_env_problem():
    """대조 루트 환경 변수가 맞는가 — develop-batch 회차(DEV_BATCH_ROUND)는 DLP_AC_ROOT 필수, 빈 값은 거부(현재 폴더가 된다)."""
    raw = os.environ.get("DLP_AC_ROOT")
    if raw is not None and not raw.strip():
        return "DLP_AC_ROOT 가 비었다 — 묶음 워크트리 절대경로를 준다(빈 값은 현재 폴더를 읽는다)"
    if os.environ.get("DEV_BATCH_ROUND") and raw is None:
        return ("develop-batch 회차에서는 DLP_AC_ROOT=<묶음 워크트리 절대경로> 를 붙인다 — 없으면 회차 트리의 스펙·테스트를 읽는다"
                "(develop-batch «P2 닫은 뒤»)")
    return None


def ac_root_problem(head_commit, spec):
    """ac_check 가 읽을 트리가 맞는가(문제 문구 또는 None). 명령 시점에 git 을 본다(validate 는 순수하게 둔다).

    - develop-batch 회차(DEV_BATCH_ROUND)에서는 DLP_AC_ROOT 를 반드시 준다. 안 주면 회차 트리의 옛 스펙·테스트를 읽는다.
    - 빈 DLP_AC_ROOT 는 현재 폴더가 되므로 받지 않는다.
    - 대조 루트가 git 작업 트리면 --head-commit 이 HEAD 이거나 그 조상이고, 그 사이에 스펙·test/ 가 바뀌지 않았고, 작업 트리의
      스펙·test/ 에도 커밋 안 된 변경이 없어야 한다. 그러면 읽은 파일이 --head-commit 의 내용과 같다. 코드 커밋 뒤에 원장만
      따로 커밋해 HEAD 가 옮겨 간 경우(develop-looping-process «완료 직전»)도 그대로 받는다.
    - git 이 응답하지 못하면(실행 파일 없음, 위에 .git 이 있는데 rev-parse 실패) 통과가 아니라 거부다. 저장소 밖으로 보는 것은
      위 어디에도 .git 이 없는 폴더(자기검증의 임시 폴더)뿐이다."""
    env_why = ac_root_env_problem()
    if env_why:
        return env_why
    root = str(AC_ROOT)

    def git(*a_):
        return subprocess.run(["git", "-C", root, *a_], capture_output=True, text=True)
    try:
        inside = git("rev-parse", "--is-inside-work-tree")
    except OSError as exc:
        return f"git 을 부르지 못했다({exc}) — 대조한 트리가 --head-commit 의 것인지 확인할 수 없다"
    if inside.returncode != 0 or inside.stdout.strip() != "true":
        if _git_marker_above(root):
            return f"git 이 대조 루트({root})를 읽지 못했다: {(inside.stderr or inside.stdout).strip()[:160]}"
        return None
    want = git("rev-parse", "--verify", "--quiet", f"{head_commit}^{{commit}}").stdout.strip()
    if not want:
        return f"--head-commit {head_commit} 를 대조 루트({root})에서 찾지 못했다"
    if git("merge-base", "--is-ancestor", want, "HEAD").returncode != 0:
        return (f"--head-commit {head_commit} 가 대조 루트({root})의 HEAD 이거나 그 조상이 아니다 — 그 커밋을 담은 트리에서 대조한다"
                "(develop-batch 는 DLP_AC_ROOT 를 묶음 워크트리로)")
    tdir = _load_ac_trace().project_dirs(root)["test_dir"]
    moved = git("diff", "--name-only", want, "HEAD", "--", spec, tdir)
    if moved.returncode != 0 or moved.stdout.strip():
        return (f"--head-commit 뒤의 커밋이 스펙이나 {tdir}/ 를 바꿨다 — 그 커밋에서 대조한 것이 아니게 된다. 새 head 로 게이트와 대조를 "
                "다시 적는다: " + " ".join(moved.stdout.split()[:6]))
    dirty = git("status", "--porcelain", "--", spec, tdir)
    if dirty.returncode != 0 or dirty.stdout.strip():
        return (f"스펙이나 {tdir}/ 에 커밋하지 않은 변경이 있다 — 기록할 head 에 없는 태그로 통과하지 않게 커밋한 뒤 대조한다: "
                + " ".join(dirty.stdout.split()[:6]))
    return None


def ac_trace_stale(rev):
    """표지 리비전에서 대조가 최신 P2 게이트 head·지금 조건의 것이 아니면 그 문구(빈 목록 = 최신). route·완료 판정만 쓴다."""
    g = latest_gate(rev, "P2")
    if not ac_trace_on(rev) or not g:
        return []
    return ac_trace_problems(rev, g.get("head_commit"), bind=True)


# ── 진행 경로(lane) ─────────────────────────────────────────────────────────
def latest_lane_evidence(rev):
    ls = [e for e in _evlist(rev) if isinstance(e, dict) and e.get("kind") == "lane"]
    return ls[-1] if ls else None


def _nonempty_str(v):
    return isinstance(v, str) and bool(v.strip())


def lane_problems(rev):
    """lane 기록이 사람 선택으로 온전한가 — 문제 문구 목록(빈 목록 = 온전). 필드 없음은 «전체» 라 문제 없음."""
    lv = rev.get("lane")
    if lv is None:
        return []
    if not isinstance(lv, dict):
        return ["lane 은 dict 여야"]
    out = []
    path = lv.get("path")
    if path not in LANES:
        return [f"lane.path '{path}' 스키마 밖(full|short)"]
    if not (_nonempty_str(lv.get("by")) and _nonempty_str(lv.get("at"))):
        out.append("경로 기록에 누가(by)·언제(at) 가 없다")
    if path == "short" and lv.get("recommended") not in LANES:
        out.append("짧은 경로인데 추천안(recommended: full|short) 기록이 없다")
    le = latest_lane_evidence(rev)
    if not le or le.get("path") != path:
        out.append(f"lane.path={path} 인데 최신 lane 증거가 그와 같지 않다(사람 선택 이력 없음 — set-lane 으로만 기록)")
    return out


def lane_of(rev):
    """현재 경로. «짧은» 은 사람 선택 기록이 온전할 때만 — 기록이 망가졌으면 «전체»(fail-closed: 검증을 더 하는 쪽)."""
    lv = _d(rev.get("lane"))
    if lv.get("path") == "short" and not lane_problems(rev):
        return "short"
    return "full"


def lane_required(rev):
    """이 리비전이 승인 전에 진행 경로 답을 요구하는가 — add-track 이 새로 만든 리비전에만 표지가 붙는다.
    기존 리비전(표지 없음)은 예전대로 경로 기록 없이 승인되고 «전체» 로 읽힌다."""
    return rev.get("lane_required") is True


def lane_recorded(rev):
    """사람이 고른 경로 기록이 온전히 있는가(전체·짧은 무관)."""
    return isinstance(rev.get("lane"), dict) and not lane_problems(rev)


def p2_started_traces(rev):
    """P2 가 시작된 흔적 — 전체→짧은 은 이것이 없을 때만(«스펙을 쓸 때 고른다»)."""
    tr = [f"P2.{sd}={half(rev, 'P2', sd)}" for sd in ("logic", "ui") if half(rev, "P2", sd) != "unknown"]
    if any(isinstance(e, dict) and e.get("kind") == "gate" and e.get("phase") == "P2" for e in _evlist(rev)):
        tr.append("gate(P2)")
    return tr


def _short_chosen_after_p2_gate(rev):
    """현재 짧은 경로를 고른 lane 증거보다 앞에 P2 gate 증거가 있는가 — 증거 순서로 본 «P2 뒤 전환»."""
    ev = _evlist(rev)
    idx = [i for i, e in enumerate(ev) if isinstance(e, dict) and e.get("kind") == "lane"]
    if not idx:
        return False
    last = idx[-1]
    return any(isinstance(e, dict) and e.get("kind") == "gate" and e.get("phase") == "P2" for e in ev[:last])


def required_phases(rev):
    """완료에 필요한 본체 phase — 짧은 경로는 P2 하나, 전체는 P2~P6."""
    return ["P2"] if lane_of(rev) == "short" else MAIN_PHASES


def downstream_traces(rev):
    """P3~P6 이 한 번이라도 돌았던 흔적. 새 P2 gate 가 status 를 unknown 으로 되돌려도 증거·사이클은 남으므로 그것도 센다."""
    tr = []
    for p in LANE_OMITTED:
        s = pstat(rev, p)
        if s != "unknown":
            tr.append(f"{p}.status={s}")
    if pfield(rev, "P3", "preflight_fail", False):
        tr.append("P3.preflight_fail")
    for e in _evlist(rev):
        if isinstance(e, dict) and e.get("kind") == "review" and e.get("phase") in LANE_OMITTED:
            tr.append(f"review({e.get('phase')})")
    for c in _dicts(rev.get("cycles")):
        if c.get("phase") in LANE_OMITTED:
            tr.append(f"cycle({c.get('phase')})")
    og, ns = counts_of(rev)
    if og is not None or ns is not None:
        tr.append(f"counts={og}/{ns}")
    return sorted(set(tr))


# ── 완료 판정: phase_done → completion_predicate (route·validator 공유, R1) ───
def approved_state(rev):
    a = _d(rev.get("approved"))
    if a.get("logic") is not True:                # 문자열 truthy·비-bool 은 미승인
        return "no"
    if a.get("ui") is not True:
        return "logic_only"
    return "yes"


def phase_done(rev, phase, track=None):
    """한 phase '완전 통과' — route·validator·completion 공유. P3/P4/P5 pass 는 리뷰증거 필수(I-Q)."""
    if phase == "P1":
        return half(rev, "P1", "logic") == "pass" and half(rev, "P1", "ui") == "pass"
    if phase == "P2":
        g = latest_gate(rev, "P2")
        base = (half(rev, "P2", "logic") == "pass" and half(rev, "P2", "ui") == "pass"
                and bool(g) and g.get("result") == "GREEN")
        # AC_TRACE 주석 — P2 가 «끝났나» 는 기록이 있는가만 본다. 대조가 지금 head·지금 조건의 것인가(ac_trace_stale)는 route 와
        #   완료 판정이 따로 본다. 그 묶음을 여기 넣으면 P3 이상이 pass 인 채 새 head 게이트(--carry-p3·--triage-fix)를 적는 순간
        #   단조성 검사(I-M)가 «P3 pass 인데 P2 미완» 으로 막고, 대조를 먼저 적어도 같은 이유로 막혀 순서가 없다(격리 검증 지적).
        return base and not ac_trace_problems(rev, bind=False)   # 표지 없는 리비전은 빈 목록
    if phase == "P3":
        s = pstat(rev, "P3")
        if s == "skip":
            return bool(track) and track.get("visual_exempt") is True   # R11: webview 등만(문자열 truthy 차단)
        if policy_on(rev):                                              # VERIFY_RULE 주석 — 연속·round 필드 대신 라운드 기록
            return s == "pass" and policy_converged(rev, "P3") and has_review(rev, "P3")
        return s == "pass" and converged(rev, "P3") and has_review(rev, "P3")
    if phase == "P4":
        if policy_on(rev):                                              # 옛 리비전의 P4 에는 수렴 조건이 없다
            return pstat(rev, "P4") == "pass" and policy_converged(rev, "P4") and has_review(rev, "P4")
        return pstat(rev, "P4") == "pass" and has_review(rev, "P4")
    if phase == "P5":
        if policy_on(rev):
            return pstat(rev, "P5") == "pass" and policy_converged(rev, "P5") and has_review(rev, "P5")
        return pstat(rev, "P5") == "pass" and converged(rev, "P5") and has_review(rev, "P5")
    if phase == "P6":
        s = pstat(rev, "P6")
        og, ns = counts_of(rev)
        if s == "skip":
            return _nnint(og) == 0 and _nnint(ns) == 0
        return s == "pass"
    return False


def _head_ok(rev):
    """R3: 완료엔 실 head 바인딩 — P2 gate + P3/P4/P5 **최신** 리뷰(SOUND·정족수)가 exec.head_commit 과 단일 일치."""
    head = _d(rev.get("exec")).get("head_commit")
    if not isinstance(head, str) or not head:              # 실 커밋 문자열만(숫자 head 거부)
        return False
    g = latest_gate(rev, "P2")
    if not g or g.get("head_commit") != head:
        return False
    if lane_of(rev) == "short":                         # 짧은 경로는 P3~P5 리뷰가 없다 — P2 gate@head 만
        return True
    for p in REVIEW_PHASES:
        if pstat(rev, p) == "skip":
            continue
        lr = latest_review(rev, p)                      # has_review 와 동일 객체
        if not (_review_ok(lr, rev) and lr.get("head_commit") == head):
            return False
    return True


def _wellformed(rev):
    """완료판정 관련 컨테이너·스칼라가 전부 정상 shape 인가 — 손상 시 완료 fail-closed (위조/크래시 차단)."""
    if not isinstance(rev, dict) or not isinstance(rev.get("phases"), dict):
        return False
    for pk, pv in rev["phases"].items():
        if not isinstance(pv, dict):
            return False
        if pk in SPLIT_PHASES and any(s in pv and not isinstance(pv[s], dict) for s in ("logic", "ui")):
            return False
    for fld in ("exec", "counts", "approved"):
        if rev.get(fld) is not None and not isinstance(rev[fld], dict):
            return False
    ex = _d(rev.get("exec"))
    if any(k in ex and ex[k] is not None and not isinstance(ex[k], str) for k in ("branch", "head_commit")):
        return False
    c = _d(rev.get("counts"))
    if any(not (c.get(k) is None or (isinstance(c.get(k), int) and not isinstance(c.get(k), bool))) for k in ("open_gaps", "needs_sim")):
        return False
    a = _d(rev.get("approved"))
    if any(k in a and not isinstance(a[k], bool) for k in ("logic", "ui")):
        return False
    for cont in ("blocks", "awaiting", "deferred", "evidence", "cycles", "triage", "analyses", "triage_seals"):
        cv = rev.get(cont)
        if cv is not None and (not isinstance(cv, list) or not all(isinstance(x, dict) for x in cv)):
            return False
    if rev.get("lane") is not None and not isinstance(rev["lane"], dict):
        return False
    return True


def completion_predicate(rev, track):
    """리비전이 완료(track done 가능)인가 — route DONE·validator·mark-track-done 이 이 함수 하나만 본다."""
    if not _wellformed(rev):                                        # 손상 리비전은 완료 불가(fail-closed)
        return False
    if approved_state(rev) != "yes":
        return False
    if not phase_done(rev, "P1", track):
        return False
    if open_blocks(rev):
        return False
    if lane_of(rev) == "full":                                      # 짧은 경로는 P5/P6 이 없어 counts 를 안 본다
        og, ns = counts_of(rev)
        if _nnint(og) != 0 or _nnint(ns) != 0:                      # 실 정수 0 만(bool·float·null 거부)
            return False
    if not all(phase_done(rev, p, track) for p in required_phases(rev)):
        return False
    if policy_on(rev) and (triage_missing(rev) or triage_unsealed(rev)):   # 마무리 정리 · 고친 뒤 게이트 봉인(VERIFY_RULE 주석)
        return False
    if ac_trace_stale(rev):                                         # AC_TRACE 주석 — 최종 head·지금 조건의 대조여야 끝난다
        return False
    return _head_ok(rev)                                            # R3 실 head 바인딩


# ── 순수 route ──────────────────────────────────────────────────────────────
def _act(skill, reason, kind="ACTION"):
    return {"kind": kind, "skill": skill, "reason": reason}


def _stop(reason):
    return {"kind": "STOP", "skill": None, "reason": reason}


def _defer_note(rev):
    done_th = sorted(redesigned_themes(rev))
    return (f" — 재설계를 마친 원인 «{', '.join(done_th)}» 에서 새로 나온 LOW 는 add-deferred 로 미루고 open_gaps 에서 "
            "뺀다(HIGH·MED 는 고친다)") if done_th else ""


def _theme_notes(rev):
    """갭 수정 안내에 붙는 근본 원인 문장 — 같은 원인이 다시 나왔으면 재설계, 재설계를 마쳤으면 LOW 미룸."""
    again = sorted(repeated_themes(rev) - redesigned_themes(rev))
    redesign = (f" — 같은 근본 원인 «{', '.join(again)}» 이 다시 나왔다: 국소 패치 대신 재설계(원인 진술과 순서 섞기 "
                "테스트를 먼저) 뒤 `add-evidence … note --phase P6 --theme <원인> --redesign`") if again else ""
    return redesign + _defer_note(rev)


def _policy_act(rev, phase):
    """검증 정책 리비전에서 아직 끝나지 않은 P3·P4·P5 의 다음 일 — STOP 은 route_rev 가 먼저 거른다(policy_stop)."""
    q = review_min_of(rev)
    n = len(policy_rounds(rev, phase))
    if policy_converged(rev, phase):                 # 기록만 남았다 — 기기 점유(R7)를 요구하지 않게 스킬은 비운다
        return _act(None, f"{phase} 검증은 {n}라운드에서 마쳤다 — 정족수 리뷰 증거(격리 검증자 {q}명 이상, 최신 head)와 "
                          f"`set-phase {phase} pass` 를 적는다. 마지막 라운드의 MED·LOW 는 P3~P5 를 모두 마친 뒤 마무리 정리에서 다룬다")
    return _act(PHASE_SKILL[phase], f"{phase} {n + 1}라운드 — 라운드마다 격리 검증자 {q}명(add-cycle --verifier-count), "
                                    + close_text(rev))


def route_rev(rev, track=None):
    """리비전 상태 → 정확히 하나의 결과(총함수). 모든 phase 상태 처리 + 에스컬레이션=STOP."""
    if open_blocks(rev):
        return _stop("미해소 ⛔BLOCK: " + ", ".join(str(b.get("id", "?")) for b in open_blocks(rev)))
    a = approved_state(rev)
    if a == "no":
        if half(rev, "P1", "logic") in ("unknown", "wip"):
            return _act("feature-plan", "P1 로직 계획·승인 대상 산출")
        if lane_required(rev) and not lane_recorded(rev):
            return _stop("P1-logic 승인 대기 (State·Cubit API 동결 + 진행 경로 답 — set-lane 뒤 approve)")
        return _stop("P1-logic 승인 대기 (State·Cubit API 동결)")
    if a == "logic_only":
        if not (half(rev, "P2", "logic") == "pass"):
            return _act("feature-implement", "P2 로직 절반 (logic-only 승인)")
        if half(rev, "P1", "ui") in ("unknown", "wip"):
            return _act("feature-plan", "P1-ui 산출 (rois.json)")
        return _stop("P1-ui 승인 대기 (rois.json 동결)")
    # a == "yes"
    if lane_of(rev) != "short" and loops_over(rev) and not completion_predicate(rev, track):
        v, ack = verify_loops(rev)                               # LOOP_LIMIT 주석 — head 가 바뀌어도 안 지워지는 브레이크
        return _stop(f"검증-수정 반복 {v - ack}회(상한 {LOOP_LIMIT}) — 같은 원인이 이어지는지 보고 설계 재검토 또는 사람 결정. "
                     "미완료 상태·재현·미해결 GAP·다음 조치를 결정 페이지로 올린다. PASS·머지로 처리하지 않는다. "
                     "사람 답을 받으면 `dlp ack-loops <t> <rev> --by <누가> --reason <답 요지>`")
    if not phase_done(rev, "P2", track):
        g2 = latest_gate(rev, "P2")
        if (half(rev, "P2", "logic") == "pass" and half(rev, "P2", "ui") == "pass" and g2 and g2.get("result") == "GREEN"):
            why = ac_trace_problems(rev, g2.get("head_commit"))   # AC_TRACE 주석 — 남은 것이 수용조건 대조뿐이면 그것을 말한다
            if why:
                return _act("feature-implement", "P2 수용조건 대조 미완: " + " / ".join(why))
        return _act("feature-implement", "P2 미완/게이트 RED")
    stale = ac_trace_stale(rev)                                    # AC_TRACE 주석 — 새 head·바뀐 조건이면 대조부터 다시
    if stale:
        return _act("feature-implement", "P2 수용조건 대조 미완: " + " / ".join(stale))
    if lane_of(rev) == "short":                                    # 사람이 고른 짧은 경로: P1→P2→P7
        if completion_predicate(rev, track):
            return _act(None, "짧은 경로 완료(P3~P6 은 경로 선택으로 생략) → 트랙 done 마킹", kind="DONE")
        return _act("feature-implement", "짧은 경로: 완료 전 head-bound P2 게이트 보강 필요 (R3)")
    if policy_on(rev):                                             # 3·4라운드 HIGH 는 고치기(갭 수정 먼저 갈래 포함)보다 먼저 멈춘다
        for p in sorted(REVIEW_PHASES):
            if not phase_done(rev, p, track):
                why = policy_stop(rev, p)
                if why:
                    return _stop(why)
    og0, ns0 = _nnint(counts_of(rev)[0]), _nnint(counts_of(rev)[1])
    if (og0 or 0) > 0 and not (phase_done(rev, "P3", track) and phase_done(rev, "P4", track)):
        # P5 를 P3·P4 보다 먼저 돌려 이 head 에서 GAP 을 확정했다(«P5 1라운드 먼저»). counts 는 새 head 게이트가
        #   지우므로 0 보다 크면 지금 head 의 감사 결과다. P3·P4 를 곧 낡을 head 에 쓰지 않고 먼저 고친다. 확정 GAP 이 없고
        #   NEEDS_SIM 만 있으면 이 갈래를 타지 않는다 — 기기로 확정할 일이라 P3·P4 가 먼저다(P6 고정 p6-gaps 도 needs_sim 0 을
        #   요구한다). P3·P4 가 이미 끝난 트랙은 예전 순서(P5 수렴 → 갭 수정)를 따른다. 완료 술어는 그대로라 최종 head 에서
        #   P3~P5 를 모두 통과해야 닫힌다.
        if rnd(rev, "P6") > ESCALATE_ROUND:
            return _stop("P6 에스컬레이션 (3회 초과)")
        return _act("feature-gap-fix", f"갭 수정 (open_gaps={og0}, needs_sim={ns0 or 0}) — P3·P4 전에 확정한 GAP 을 먼저 고친다"
                    + _theme_notes(rev))
    if pfield(rev, "P3", "preflight_fail", False):
        return _act("feature-implement", "P3 preflight FAIL → P2 되돌림 (blocker 키 미노출)")
    if not phase_done(rev, "P3", track):
        if policy_on(rev):
            return _policy_act(rev, "P3")
        if rnd(rev, "P3") > ESCALATE_ROUND:
            return _stop("P3 에스컬레이션 (3회 초과 — 스펙/하네스 문제 가능)")
        return _act("visual-verify", "시각 대조/수렴 (무발견 2연속 또는 1라운드 이상·최근 HIGH 0 + 리뷰증거)")
    if not phase_done(rev, "P4", track):
        # P4 도 3라운드를 넘기면 사람에게. P3·P5·P6 에만 있던 브레이크라 P4 는 사이클이
        #   4~15번 쌓여도 멈추는 자리가 없었다. 세는 값은 `round`
        #   와, 같은 루프(마지막 P4 통과·현재 head 의 P2 게이트 뒤)의 새 형식 P4 사이클 수다(p4_rounds).
        #   고치는 범위는 HIGH 뿐이다(Q2 — MED·LOW 는 add-deferred). 전부 고치게 하면 고치는 동안 새
        #   지적이 생겨 루프가 끝나지 않았다.
        if policy_on(rev):                                         # 검증 정책 리비전은 라운드·STOP 을 정책이 센다
            return _policy_act(rev, "P4")
        if p4_rounds(rev) > ESCALATE_ROUND:
            return _stop("P4 에스컬레이션 (3회 초과 — 고치는 것은 HIGH 뿐, MED·LOW 는 add-deferred)")
        return _act("feature-runtime-qa", "런타임 QA (리뷰증거 필요)")
    defer_note = _defer_note(rev)
    if not phase_done(rev, "P5", track):
        if policy_on(rev):
            res = _policy_act(rev, "P5")
            return {**res, "reason": res["reason"] + defer_note}
        if rnd(rev, "P5") > ESCALATE_ROUND:
            return _stop("P5 에스컬레이션 (3회 초과)")
        return _act("feature-scenario-audit",
                    "시나리오 적대 감사 (무발견 2연속 또는 2라운드 이상·최근 HIGH 0 + 리뷰증거)" + defer_note)
    og, ns = _nnint(counts_of(rev)[0]), _nnint(counts_of(rev)[1])   # 손상/비정수 counts → None(재감사·크래시 방지)
    if og is None or ns is None:
        return _act("feature-scenario-audit", "카운트 미확정(null) → 재감사/set-counts" + defer_note)
    if og > 0 or ns > 0:                                           # 갭 남음 → gap-fix(미수렴 4회면 에스컬레이션)
        if rnd(rev, "P6") > ESCALATE_ROUND:
            return _stop("P6 에스컬레이션 (3회 초과)")
        return _act("feature-gap-fix", f"갭 수정 (open_gaps={og}, needs_sim={ns})" + _theme_notes(rev))
    if not phase_done(rev, "P6", track):                           # counts 0 이나 P6 미수렴
        if rnd(rev, "P6") > ESCALATE_ROUND:
            return _stop("P6 에스컬레이션 (3회 초과 — counts=0 이나 P6 미수렴)")
        return _act("feature-gap-fix", "P6 미완 (counts=0 이나 P6 pass/skip 아님)")
    if policy_on(rev):                                            # VERIFY_RULE 주석 — 검증을 다 마친 뒤 한 번 하는 마무리 정리
        miss = triage_missing(rev)
        if miss:
            need = []
            for p in miss:
                last, _m, _l, total = triage_need(rev, p)
                need.append(f"{p} {len(triage_items(rev, p, last.get('n')))}/{total}건")
            return _act(None, "마무리 정리: 마지막 라운드의 MED·LOW 를 항목마다 `dlp add-triage <t> <rev> --phase <P> …` 로 적는다("
                              + " · ".join(need) + "). 종합 LOW 는 고친 뒤 fixed --ref, 나머지는 reported 로 보고서에 싣는다")
        uns = triage_unsealed(rev)
        if uns:
            return _act(None, f"마무리 정리에서 고친 항목 {', '.join(uns)} — 고친 커밋으로 `dlp add-evidence <t> <rev> gate --phase P2 "
                              "--result GREEN --head-commit <sha> --triage-fix` 를 적어 게이트만 다시 초록으로(P3~P5 는 다시 돌지 않는다)")
    if completion_predicate(rev, track):                          # P6 완료(pass/skip) — round 무관 DONE
        return _act(None, "완료 술어 충족 → 트랙 done 마킹", kind="DONE")
    return _act("feature-implement", "완료 전 head-bound 게이트/리뷰 증거 보강 필요 (R3/R12)")


def non_parked(tracks):
    return [t for t in tracks if t.get("status") != "parked"]


def route(state):
    out = []
    branches = _d(state.get("branches"))
    tracks = state.get("tracks", [])
    by_branch = {}
    for t in (tracks if isinstance(tracks, list) else []):
        if isinstance(t, dict):
            by_branch.setdefault(track_branch(t), []).append(t)
    names = set(branches.keys()) | set(by_branch.keys())
    for bname in sorted(names, key=lambda x: "" if x is None else str(x)):   # 혼합 타입 정렬 크래시 방지
        binfo = _d(branches.get(bname))
        btracks = by_branch.get(bname, [])
        if bname is None:
            out.append({"branch": "(브랜치 미상)", **_stop("트랙에 branch 미지정 — exec.branch/track.branch 필요")})
            continue
        if binfo.get("needs_human"):
            out.append({"branch": bname, **_stop("branch needs_human: " + str(binfo["needs_human"]))})
            continue
        active = [t for t in btracks if t.get("status") == "active"]
        if len(active) > 1:
            out.append({"branch": bname, **_stop(
                "직렬 위반: active 트랙 2+ (" + ", ".join(t["id"] for t in active) + ")")})
            continue
        if len(active) == 1:
            t = active[0]
            r = rev_of(t)
            if r is None:
                out.append({"branch": bname, "track": t["id"], **_stop("current_rev 부재")})
                continue
            res = route_rev(r, t)
            # R7: sim 점유 필요 phase 인데 udid 미지정 → STOP(reinstall-gotcha 차단)
            if res["kind"] == "ACTION" and res["skill"] in SIM_PHASES_SKILL:
                if not (_d(binfo.get("sim")).get("udid")):
                    res = _stop(f"sim UDID 미지정 — {res['skill']} 전 `dlp set-sim {bname} <udid>` 필요 (R7 lease)")
            out.append({"branch": bname, "track": t["id"], **res})
            continue
        # active 0
        eligible = non_parked(btracks)
        if len(btracks) == 0:
            out.append({"branch": bname, **_stop("빈 브랜치 (트랙 0)")})
        elif len(eligible) == 0:
            out.append({"branch": bname, **_stop(
                "모든 트랙 parked — activate 결정 필요 (dlp set-track-status <t> active)")})
        elif all(t.get("status") == "done" for t in eligible):
            rel = _d(binfo.get("release")).get("status", "pending")
            awaiting_tracks = [t["id"] for t in eligible if open_awaiting(rev_of(t))]
            if rel == "pending" and awaiting_tracks:            # done_modulo_await — 외부대기 잔존 시 auto-pr 금지
                out.append({"branch": bname, **_stop(
                    f"done_modulo_await — awaiting 잔존({', '.join(awaiting_tracks)}) → 해소 후 pr, 또는 `dlp set-release {bname} pr_open` 로 명시 승인")})
            else:
                msg = {"pending": _act("pr", "non-parked 트랙 전부 done → P7 릴리스"),
                       "parked": _stop("PR 보류 (사용자)"), "pr_open": _stop("PR 열림 — 머지 대기"),
                       "merged": _act(None, "릴리스 완료", kind="DONE")}[rel]
                out.append({"branch": bname, **msg})
        else:
            out.append({"branch": bname, **_stop(
                "active 트랙 미지정 — parked 중 하나를 activate 결정 필요")})
    return out


# ── validator ───────────────────────────────────────────────────────────────
def validate(state):
    errs = []

    def err(code, where, msg):
        errs.append(f"[{code}] {where}: {msg}")

    branches = _d(state.get("branches"))
    tracks = state.get("tracks", [])
    if not isinstance(tracks, list):
        errs.append("[I1-type] tracks: 리스트여야")
        tracks = []
    tids = [t.get("id") for t in tracks if isinstance(t, dict)]

    for bname, b in branches.items():
        if not isinstance(b, dict):
            err("I1-type", f"branch {bname}", "브랜치 정보는 dict 여야")
            continue
        rel = _d(b.get("release")).get("status")
        if rel not in RELEASE_STATUS:
            err("I1-enum", f"branch {bname}", f"release.status '{rel}' 스키마 밖")
        nh = b.get("needs_human")
        if nh is not None and not isinstance(nh, str):
            err("I1-type", f"branch {bname}", "needs_human 은 null 또는 문자열이어야")
        udid = _d(b.get("sim")).get("udid")
        if udid is not None and not isinstance(udid, str):
            err("I1-type", f"branch {bname}", "sim.udid 는 null 또는 문자열이어야")

    seen = set()
    for t in tracks:
        if not isinstance(t, dict):
            err("I1-type", "track", f"트랙이 dict 아님: {t!r}")
            continue
        tid = t.get("id", "?")
        if tid in seen:
            err("I1-dup", f"track {tid}", "중복 track id")
        seen.add(tid)
        if t.get("status") not in TRACK_STATUS:
            err("I1-enum", f"track {tid}", f"status '{t.get('status')}' 스키마 밖")
        if "visual_exempt" in t and not isinstance(t["visual_exempt"], bool):
            err("I1-type", f"track {tid}", "visual_exempt 는 bool 이어야(문자열 truthy 금지)")
        tb = track_branch(t)
        if tb is None:
            err("I1-branch", f"track {tid}", "branch 미지정(exec.branch/track.branch 필요) — route 크래시 방지")
        elif not isinstance(tb, str):
            err("I1-branch", f"track {tid}", f"branch 는 문자열이어야(값 {tb!r})")
        rev = rev_of(t)
        if rev is None:
            err("I1-rev", f"track {tid}", f"current_rev '{t.get('current_rev')}' 실재 안 함")
            continue

        # 구조 pre-pass: 컨테이너 shape 검사(손편집 손상 SSOT 도 raw 스택트레이스 대신 클린 I1-type)
        if rev.get("phases") is not None and not isinstance(rev.get("phases"), dict):
            err("I1-type", f"{tid}.phases", "phases 는 dict 여야")
            continue
        for pk, pv in _d(rev.get("phases")).items():
            if not isinstance(pv, dict):
                err("I1-type", f"{tid}.{pk}", "phase 값은 dict 여야")
            elif pk in SPLIT_PHASES:
                for side in ("logic", "ui"):
                    if side in pv and not isinstance(pv[side], dict):
                        err("I1-type", f"{tid}.{pk}.{side}", "logic/ui 값은 dict 여야")
        for fld in ("exec", "counts", "approved"):
            fv = rev.get(fld)
            if fv is not None and not isinstance(fv, dict):
                err("I1-type", f"{tid}.{fld}", f"{fld} 는 dict 여야")
        ex0 = _d(rev.get("exec"))
        for k in ("branch", "head_commit"):
            if k in ex0 and ex0[k] is not None and not isinstance(ex0[k], str):
                err("I1-type", f"{tid}.exec.{k}", "문자열이어야")
        for cname in ("blocks", "awaiting", "deferred", "triage", "analyses"):
            cv = rev.get(cname)
            if cv is not None and not isinstance(cv, list):
                err("I1-type", f"{tid}.{cname}", "리스트여야")
            for it in (cv if isinstance(cv, list) else []):
                if not isinstance(it, dict):
                    err("I1-type", f"{tid}.{cname}", f"항목이 dict 아님: {it!r}")
        au = _d(rev.get("approved")).get("unknowns")
        if au is not None and not isinstance(au, list):
            err("I1-type", f"{tid}.approved.unknowns", "리스트여야")
        for it in (au if isinstance(au, list) else []):
            if not isinstance(it, dict):
                err("I1-type", f"{tid}.approved.unknowns", f"항목이 dict 아님: {it!r}")

        # I-PK 정확 phase 키 집합(여분 P7/P9 금지 + 누락 금지)
        pks = set((rev.get("phases") or {}).keys())
        if pks - PHASE_KEYS:
            err("I-PK", f"{tid}", f"여분 phase 키 {sorted(pks - PHASE_KEYS)} (P7=branch.release)")
        if PHASE_KEYS - pks:
            err("I-PK", f"{tid}", f"누락 phase 키 {sorted(PHASE_KEYS - pks)}")
        for p in ["P1", "P2"]:
            for side in ("logic", "ui"):
                s = half(rev, p, side)
                if s not in PHASE_STATUS or s == "skip":
                    err("I1-enum", f"{tid}.{p}.{side}", f"status '{s}' 불가(split·skip 금지)")
        for p in ["P3", "P4", "P5", "P6"]:
            s = pstat(rev, p)
            if s not in PHASE_STATUS:
                err("I1-enum", f"{tid}.{p}", f"status '{s}' 스키마 밖")
            if s == "skip" and p in NO_SKIP_PHASES:
                err("I1-skip", f"{tid}.{p}", "이 phase 는 skip 불가")
            sr = pfield(rev, p, "skip_reason")
            if s == "skip" and sr is not None and sr not in SKIP_REASONS:
                err("I1-enum", f"{tid}.{p}", f"skip_reason '{sr}' 스키마 밖")
        og, ns = counts_of(rev)
        for nm, v in (("open_gaps", og), ("needs_sim", ns)):
            if _int_or_none(v) == "BAD" or (isinstance(v, int) and not isinstance(v, bool) and v < 0):
                err("I1-counts", f"{tid}.{nm}", f"'{v}' 는 정수≥0 또는 null 이어야(bool 금지)")
        a0 = rev.get("approved") or {}
        for s in ("logic", "ui"):
            if s in a0 and not isinstance(a0[s], bool):
                err("I1-type", f"{tid}.approved.{s}", "bool 이어야(문자열 truthy 금지)")
        for p in ["P3", "P4", "P5", "P6"]:          # P4 도 round 로 에스컬레이션을 세므로 같은 타입 검사
            for fld in ("clean_streak", "round"):
                fv = pfield(rev, p, fld)
                if fv is not None and _nnint(fv) is None:
                    err("I1-type", f"{tid}.{p}.{fld}", f"'{fv}' 는 비-bool 정수≥0 이어야")
        cf = pfield(rev, "P4", "cycle_from")
        if cf is not None and (_nnint(cf) is None or cf > _len(rev.get("cycles"))):
            err("I1-type", f"{tid}.P4.cycle_from", f"'{cf}' 는 사이클 수 이하의 비-bool 정수≥0 이어야")
        for b in _dicts(rev.get("blocks")):
            if b.get("status", "open") not in BLOCK_STATUS:
                err("I1-enum", f"{tid}.block {b.get('id')}", "status 스키마 밖")
            if "id" in b and not isinstance(b["id"], str):
                err("I1-type", f"{tid}.block", f"block id 는 문자열이어야: {b.get('id')!r}")
        evlist = rev.get("evidence", [])
        if not isinstance(evlist, list):
            err("I1-type", f"{tid}.evidence", "evidence 는 리스트여야")
            evlist = []
        for e in evlist:
            if not isinstance(e, dict):
                err("I1-type", f"{tid}.evidence", f"항목이 dict 아님: {e!r}")
                continue
            k = e.get("kind")
            if k not in EVIDENCE_KINDS:
                err("I1-enum", f"{tid}.evidence", f"kind '{k}' 스키마 밖")
                continue
            for f in EVIDENCE_REQUIRED.get(k, []):        # I-EV 타입드 payload(필드 존재)
                if e.get(f) in (None, ""):
                    err("I-EV", f"{tid}.evidence({k})", f"필수필드 '{f}' 누락")
            # 타입/enum (문자열 truthy·잘못된 값 차단)
            if "verifier_count" in e and not (isinstance(e["verifier_count"], int) and not isinstance(e["verifier_count"], bool) and e["verifier_count"] >= 0):
                err("I-EV", f"{tid}.evidence({k})", "verifier_count 는 정수≥0")
            if "codex" in e and not isinstance(e["codex"], bool):
                err("I-EV", f"{tid}.evidence({k})", "codex 는 bool")
            if any(field in e for field in PANEL_FIELDS):
                problem = panel_problem(e) if k == "review" else "검증자 신원은 review 증거에만 쓴다"
                if problem:
                    err("I-EV", f"{tid}.evidence({k})", problem)
            if "head_commit" in e and not isinstance(e["head_commit"], str):
                err("I-EV", f"{tid}.evidence({k})", "head_commit 는 문자열이어야")
            if k == "review" and e.get("verdict") not in ("SOUND", "UNSOUND"):
                err("I-EV", f"{tid}.evidence(review)", f"verdict '{e.get('verdict')}' 스키마 밖")
            # 리뷰 정족수 표지 — 붙은 리뷰(이 변경 뒤)는 격리 검증자 수가 있어야 한다(REVIEW_QUORUM_REV 주석)
            if k == "review" and "quorum_rev" not in e and policy_on(rev):
                err("I-EV", f"{tid}.evidence(review)", "검증 정책 리비전의 리뷰는 quorum_rev 표지(add-evidence 가 붙인다)가 있어야 한다 "
                    "— 옛 Codex 정족수 리뷰는 받지 않는다")
            if "quorum_rev" in e:
                qr = e["quorum_rev"]
                if not (isinstance(qr, int) and not isinstance(qr, bool) and qr >= 1):
                    err("I-EV", f"{tid}.evidence({k})", f"quorum_rev '{qr}' 는 1 이상 정수여야")
                elif k == "review" and not _isolated_quorum(e, rev):
                    err("I-EV", f"{tid}.evidence(review)",
                        f"유효한 격리 검증자 verifier_count≥{quorum_need(e, rev)} 이 없다 — codex 플래그는 정족수로 세지 않는다")
            if k == "review" and e.get("scope") == AC_REVIEW_SCOPE and e.get("phase") != "P2":
                err("I-EV", f"{tid}.evidence(review)", f"scope {AC_REVIEW_SCOPE} 리뷰는 P2 에만 적는다(AC_TRACE 주석)")
            if k == "ac_check" and not (isinstance(e.get("ids"), list) and e["ids"]):
                err("I-EV", f"{tid}.evidence(ac_check)", "ids(대조한 수용조건 ID)가 비었다 — add-evidence ac_check 가 대조를 통과시켜야 적힌다")
            if k == "gate" and e.get("result") not in ("GREEN", "RED"):
                err("I-EV", f"{tid}.evidence(gate)", f"result '{e.get('result')}' 스키마 밖")
            # head 필수(gate/review/live_e2e) — board-migration 만 예외(완료엔 못 씀, _head_ok 가 실 head 요구)
            if k in ("gate", "review", "live_e2e") and not e.get("head_commit") and e.get("source") != "board-migration":
                err("I-EV", f"{tid}.evidence({k})", "head_commit 필수(신규 증거) — board-migration 만 예외")

        # I-CY 사이클 측정 필드 — 시각(at)이 있는 사이클(이 변경 뒤 add-cycle)만 본다(CYCLE_SEVERITIES 주석)
        cyl = rev.get("cycles")
        if cyl is not None and not isinstance(cyl, list):
            err("I1-type", f"{tid}.cycles", "리스트여야")
        mrev = rev.get("metrics_rev")
        if mrev is not None and _nnint(mrev) in (None, 0):
            err("I1-type", f"{tid}.metrics_rev", f"'{mrev}' 는 1 이상 정수여야")
        for cy in _dicts(cyl):
            if "logged_at" in cy and not _is_ts(cy.get("logged_at")):
                err("I-CY", f"{tid}.cycle({cy.get('n')})", f"logged_at '{cy.get('logged_at')}' 이 시각이 아니다")
            if "at" not in cy:
                if mrev is not None:          # 새 리비전은 옛 형식(시각·심각도 없음) 사이클을 못 갖는다
                    err("I-CY", f"{tid}.cycle({cy.get('n')})",
                        "표지 있는 리비전의 사이클에 시각·심각도가 없다 — add-cycle 에 --high --medium --low")
                continue
            where = f"{tid}.cycle({cy.get('n')})"
            if not _is_ts(cy.get("at")):
                err("I-CY", where, f"at '{cy.get('at')}' 이 시각이 아니다")
            if cy.get("phase") not in PHASE_KEYS:
                err("I-CY", where, f"phase '{cy.get('phase')}' 스키마 밖")
            sev = [cy.get(k) for k in CYCLE_SEVERITIES]
            if any(_nnint(v) is None for v in sev):
                err("I-CY", where, f"심각도별 개수(high·medium·low)가 빠졌거나 0 이상 정수가 아니다: {sev}")
            elif _nnint(cy.get("found")) is None or cy["found"] != sum(sev):
                err("I-CY", where, f"found '{cy.get('found')}' 가 심각도 합 {sum(sev)} 과 다르다")

        # I-TH 근본 원인 이름(사이클 themes)과 재설계 증거(redesign) — repeated_themes·redesigned_themes 의 입력
        for cy in _dicts(cyl):
            if "themes" in cy:
                th = cy["themes"]
                if not isinstance(th, list) or not th or not all(_theme_ok(x) for x in th):
                    err("I-TH", f"{tid}.cycle({cy.get('n')})", f"themes 는 60자 이하 이름의 리스트여야(| 와 줄바꿈 없이): {th!r}")
        evs = rev.get("evidence") if isinstance(rev.get("evidence"), list) else []
        for e in _dicts(evs):
            if "redesign" in e and not (e.get("redesign") is True and e.get("phase") == "P6" and _theme_ok(e.get("theme"))):
                err("I-TH", f"{tid}.evidence({e.get('kind')})", "재설계 증거는 redesign=true · phase P6 · theme 를 함께 갖는다")

        # I-LOOP 검증-수정 반복 기록(LOOP_LIMIT 주석)
        lp = rev.get("loops")
        if lp is not None:
            if not isinstance(lp, dict):
                err("I1-type", f"{tid}.loops", "loops 는 dict 여야")
            else:
                lv, la = lp.get("verify", 0), lp.get("acked", 0)
                if _nnint(lv) is None or _nnint(la) is None:
                    err("I-LOOP", f"{tid}.loops", f"verify·acked 는 비-bool 정수≥0 이어야: {lv!r}·{la!r}")
                elif la > lv:
                    err("I-LOOP", f"{tid}.loops", f"acked {la} 가 verify {lv} 보다 크다")
                for k in ("log", "acks"):
                    if k in lp and (not isinstance(lp[k], list) or not all(isinstance(x, dict) for x in lp[k])):
                        err("I1-type", f"{tid}.loops.{k}", "dict 리스트여야")

        # I-CARRY P3 이어받기 — 앞에 출처 리뷰(P3·SOUND·정족수·carried_from head)가 있고, 바뀐 파일에 화면 경로가 없다.
        #   증거가 바뀐 파일 목록을 들고 있어서 git 없이도 다시 판정할 수 있다(validate 는 순수 함수로 남는다).
        for i, e in enumerate(evs):
            if not isinstance(e, dict) or "carried_from" not in e:
                continue
            where = f"{tid}.evidence(P3 이어받기 {e.get('head_commit')})"
            if e.get("kind") != "review" or e.get("phase") != "P3":
                err("I-CARRY", where, "이어받기는 P3 리뷰에만 쓴다")
                continue
            cp = e.get("carry_paths")
            if not isinstance(cp, list) or not all(isinstance(x, str) for x in cp) or len(cp) > CARRY_MAX_PATHS:
                err("I-CARRY", where, f"carry_paths 는 {CARRY_MAX_PATHS}개 이하 문자열 리스트여야")
                continue
            hit = render_paths_hit(cp)
            if hit:
                err("I-CARRY", where, f"화면 경로가 바뀐 head 로 이어받았다: {hit[:5]}")
            if not _isolated_quorum(e, rev):
                err("I-CARRY", where, f"이어받은 리뷰는 격리 검증자 {review_min_of(rev)}명 이상이어야 한다(옛 Codex 정족수는 이어받지 않는다)")
            src = [x for x in evs[:i] if isinstance(x, dict) and x.get("kind") == "review" and x.get("phase") == "P3"
                   and x.get("head_commit") == e.get("carried_from") and _review_ok(x, rev) and _isolated_quorum(x, rev)]
            if not src:
                err("I-CARRY", where, f"출처 리뷰(P3 · head {e.get('carried_from')} · SOUND · 정족수)가 앞에 없다")
            elif any(src[-1].get(k) != e.get(k) for k in ("verifier_count", *PANEL_FIELDS)):
                err("I-CARRY", where, "검증자 수·신원이 출처 리뷰와 다르다")

        # I-M 단조성(P1 포함): phase pass ⇒ 선행 전부 done
        def _is_pass(pp):
            if pp in ("P1", "P2"):
                return half(rev, pp, "logic") == "pass" and half(rev, pp, "ui") == "pass"
            return pstat(rev, pp) == "pass"
        for i, p in enumerate(MONO_PHASES):
            if _is_pass(p):
                for q in MONO_PHASES[:i]:
                    if not phase_done(rev, q, t):
                        err("I-M", f"{tid}.{p}", f"pass 인데 선행 {q} 미완(단조성 — 순서역행/미승인/RED/무증거 위 pass)")
        # P2 양 절반 pass ⇒ 최신 P2 gate GREEN (게이트 없는 P2 pass 차단)
        if half(rev, "P2", "logic") == "pass" and half(rev, "P2", "ui") == "pass":
            g = latest_gate(rev, "P2")
            if not g or g.get("result") != "GREEN":
                err("I-M", f"{tid}.P2", "P2 양 절반 pass 인데 최신 P2 gate 가 GREEN 아님")
            # AC_TRACE 주석 — 표지 리비전은 대조 기록·대조 리뷰·RED 기록 없이 P2 를 pass 로 적지 못한다.
            #   head 일치는 여기서 보지 않는다(새 head 게이트를 적는 순간 원장이 막히면 안 된다) — phase_done·route 가 본다.
            for why in ac_trace_problems(rev, bind=False):
                err("I-AC", f"{tid}.P2", f"P2 양 절반 pass 인데 {why}")
        if ac_trace_on(rev) and _d(rev.get("approved")).get("logic") is True and not _nonempty_str(_d(rev.get("approved")).get("ac_digest")):
            err("I-AC", f"{tid}.approved", "수용조건 대조 표지 리비전인데 승인에 조건 지문(ac_digest)이 없다 — approve --ac-spec 으로 승인한다")
        if "ac_trace" in rev and not ac_trace_on(rev):
            err("I1-type", f"{tid}.ac_trace", f"ac_trace {rev.get('ac_trace')!r} 는 '{AC_TRACE}' 여야(add-track 만 붙인다)")

        # I-W 리비전내 직렬: wip ≤1
        wips = [p for p in ["P3", "P4", "P5", "P6"] if pstat(rev, p) == "wip"]
        wips += [f"{p}.{s}" for p in ["P1", "P2"] for s in ("logic", "ui") if half(rev, p, s) == "wip"]
        if len(wips) > 1:
            err("I-W", f"{tid}", f"동시 wip {len(wips)}개({', '.join(wips)}) — 리비전내 직렬 위반")

        # I-A 승인 ↔ P1/P2 양방향
        a = _d(rev.get("approved"))
        if a.get("logic"):
            if half(rev, "P1", "logic") != "pass":
                err("I-A", f"{tid}", "approved.logic=true 인데 P1.logic!=pass")
            if not approval_evidence(rev, "logic"):
                err("I-A", f"{tid}", "approved.logic=true 인데 approval(logic) 증거 없음")
            for u in _dicts(a.get("unknowns")):
                if u.get("shakes_state") and u.get("resolution") != "answered":
                    err("I-A", f"{tid}", f"미해결 shakes_state '{u.get('desc')}' 있는데 logic 승인")
        if a.get("ui"):
            if half(rev, "P1", "ui") != "pass":
                err("I-A", f"{tid}", "approved.ui=true 인데 P1.ui!=pass")
            if not a.get("rois_digest"):
                err("I-A", f"{tid}", "approved.ui=true 인데 rois_digest 없음")
            if not approval_evidence(rev, "ui"):
                err("I-A", f"{tid}", "approved.ui=true 인데 approval(ui) 증거 없음")
        if half(rev, "P2", "logic") == "pass" and not a.get("logic"):
            err("I-A2", f"{tid}", "P2.logic=pass 인데 approved.logic 아님(구현이 승인 앞섬)")
        if half(rev, "P2", "ui") == "pass" and not a.get("ui"):
            err("I-A2", f"{tid}", "P2.ui=pass 인데 approved.ui 아님")

        # I-Q 정족수: P3/P4/P5 pass ⇒ 리뷰증거(자평 금지의 코드 강제)
        for p in REVIEW_PHASES:
            if pstat(rev, p) == "pass" and not has_review(rev, p):
                err("I-Q", f"{tid}.{p}", f"pass 인데 SOUND 리뷰증거(격리 검증자≥{review_min_of(rev)} · Codex 는 옛 기록만 인정) 없음 — 검증 없는 완료 차단")

        # I-V P3 skip ⇒ visual_exempt · skip_reason structural/norev
        if pstat(rev, "P3") == "skip":
            if t.get("visual_exempt") is not True:
                err("I-V", f"{tid}.P3", "P3=skip 인데 visual_exempt 아님(시각검증 무단 우회)")
        # I-PF preflight_fail ⇒ P3∈{unknown,wip}
        if pfield(rev, "P3", "preflight_fail", False) and pstat(rev, "P3") not in ("unknown", "wip"):
            err("I-PF", f"{tid}.P3", "preflight_fail=true 인데 P3 가 pass/skip")
        # I-P6 P6 skip ⇒ counts 0/0
        if pstat(rev, "P6") == "skip" and not (_nnint(og) == 0 and _nnint(ns) == 0):
            err("I-P6", f"{tid}.P6", f"P6=skip(derived) 인데 counts={og}/{ns}≠(정수0) (모순)")

        # I-L 진행 경로: 짧은 경로는 사람 선택 기록(누가·언제·추천안 + lane 증거)이 있어야만 유효
        lv = rev.get("lane")
        if lv is not None and not isinstance(lv, dict):
            err("I1-type", f"{tid}.lane", "lane 은 dict 여야")
        elif isinstance(lv, dict):
            for prob in lane_problems(rev):
                err("I-L", f"{tid}.lane", prob)
            # I-L2 전체→짧은 은 P3 이 돌기 전까지만(이미 나온 발견을 경로 변경으로 덮지 못하게)
            if lv.get("path") == "short":
                tr = downstream_traces(rev)
                if tr:
                    err("I-L2", f"{tid}.lane", f"짧은 경로인데 P3~P6 흔적({', '.join(tr)}) — "
                        "P3 이후엔 짧은 경로로 못 바꾼다. 그 phase 를 돌리려면 먼저 `set-lane … full`")
        # I-L3 표지가 있는 리비전은 경로 기록 없이 승인될 수 없다(무응답은 승인이 아니다)
        lr = rev.get("lane_required")
        if lr is not None and not isinstance(lr, bool):
            err("I1-type", f"{tid}.lane_required", "bool 이어야")
        elif lane_required(rev) and approved_state(rev) != "no" and not lane_recorded(rev):
            err("I-L3", f"{tid}.lane", "승인됐는데 진행 경로 기록이 없다 — 이 리비전은 approve 전에 set-lane 이 필요하다")
        # I-L4 전체→짧은 은 P2 시작 전까지만 — 짧은 경로를 고른 기록보다 앞에 P2 gate 가 있으면 거부
        if isinstance(lv, dict) and lv.get("path") == "short" and _short_chosen_after_p2_gate(rev):
            err("I-L4", f"{tid}.lane", "P2 gate 뒤에 짧은 경로로 바꿨다 — 전체→짧은 은 P2 시작 전까지만")
        for e in _dicts(rev.get("evidence")):
            if e.get("kind") == "lane" and e.get("path") not in LANES:
                err("I-EV", f"{tid}.evidence(lane)", f"path '{e.get('path')}' 스키마 밖")

        # I-RM 리비전별 리뷰 정족수(REVIEW_MIN_FLOOR 주석) — 있으면 정수 2..REVIEW_MIN 이고 누가·언제·사유 기록이 있다
        for prob in review_min_problems(rev):
            err("I-RM", f"{tid}.review_min", prob)

        # I-VP·I-TR 검증 정책(VERIFY_RULE 주석) — 표지 · 라운드 · 3라운드 원인 분석 · 마무리 정리
        for code, prob in policy_problems(rev):
            err(code, f"{tid}", prob)

        # I-C fabricated done 금지
        if t.get("status") == "done" and not completion_predicate(rev, t):
            err("I-C", f"{tid}", "track.status=done 인데 completion_predicate 거짓 (fabricated done)")

        # I-P parent_track 참조
        pt = t.get("parent_track")
        if pt and pt not in tids:
            err("I-P", f"{tid}", f"parent_track '{pt}' 실재 안 함")

        # I-T route 총함수
        try:
            r = route_rev(rev, t)
            assert r.get("kind") in ("ACTION", "STOP", "DONE")
        except Exception as ex:  # noqa: BLE001
            err("I-T", f"{tid}", f"route_rev 예외: {ex}")

    # I-B 브랜치 직렬 · I-S sim 상호배타(null udid on active 도 결함)
    by_branch = {}
    for t in tracks:
        if isinstance(t, dict):
            by_branch.setdefault(track_branch(t), []).append(t)
    udid_owner = {}
    for bname, bt in by_branch.items():
        act = [t["id"] for t in bt if t.get("status") == "active"]
        if len(act) > 1:
            err("I-B", f"branch {bname}", f"active 트랙 {len(act)}개({', '.join(act)}) — 직렬 위반")
        if not act:
            continue
        # active 브랜치의 sim.udid 검사(중복만 — null 은 route 가 sim-phase 진입 시 STOP 하므로 여기선 경고성)
        udid = _d(_d(branches.get(bname)).get("sim")).get("udid")
        if udid:
            if udid in udid_owner:
                err("I-S", f"branch {bname}", f"sim udid {udid} 를 {udid_owner[udid]} 와 공유(active 병렬 오염)")
            udid_owner[udid] = bname

    xcc = state.get("cross_cutting")
    if xcc is not None and not isinstance(xcc, list):
        err("I1-type", "cross_cutting", "리스트여야")
    for it in (xcc if isinstance(xcc, list) else []):
        if not isinstance(it, dict):
            err("I1-type", "cross_cutting", f"항목이 dict 아님: {it!r}")
    for xc in _dicts(xcc):
        if xc.get("status") not in ("open", "closed"):
            err("I-X", f"cross_cutting {xc.get('id')}", f"status '{xc.get('status')}' 불가")
        for nested in ("carry_items", "deferred", "evidence"):
            nv = xc.get(nested)
            if nv is not None and (not isinstance(nv, list) or not all(isinstance(x, dict) for x in nv)):
                err("I1-type", f"cross_cutting {xc.get('id')}.{nested}", "dict 리스트여야")

    return errs


# ── render ───────────────────────────────────────────────────────────────────
SYM = {"pass": "✅", "wip": "🔄", "unknown": "⬜", "skip": "⤫"}


def _cs(rev, p):
    return SYM.get(half(rev, p, "logic"), "?") + "/" + SYM.get(half(rev, p, "ui"), "?")


def _c(rev, p):
    s = pstat(rev, p)
    base = SYM.get(s, "?")
    if policy_on(rev) and p in REVIEW_PHASES and s != "skip":   # 검증 정책 리비전은 지금 검증의 라운드 수(연속은 안 본다)
        n = len(policy_rounds(rev, p))
        return base + (f"·{n}R" if n else "")
    if p in ("P3", "P5") and s == "pass":
        base += f"·{streak(rev, p)}"
    return base


def render(state):
    L = ["# 개발 7-Phase 진행판 (생성물 — 손편집 금지)", "",
         "> ⚠ 이 파일은 `develop-looping-process-state.json` 에서 `dlp render`(develop-looping-process 스킬의 scripts/dlp.py) 로 생성됩니다. **직접 수정하지 마세요** — state.json 을 `dlp` 뮤테이션으로 고치면 자동 재생성됩니다.",
         "> phase 기호: ✅pass · 🔄wip · ⬜unknown · ⤫skip. P1/P2 는 L(logic)/U(ui) 절반. 완료 = `completion_predicate`(설계 §R1, 리뷰증거+head 바인딩). 직렬 = 브랜치당 active 1개.",
         "", "## 다음 액션 (route — 순수 함수 계산)", "",
         "| 브랜치 | 트랙 | 판정 | 다음 스킬 | 사유 |", "|---|---|---|---|---|"]
    for r in route(state):
        L.append(f"| {r['branch']} | {r.get('track', '—')} | {r['kind']} | {r.get('skill') or '—'} | {r['reason']} |")
    L.append("")
    by_branch = {}
    for t in (state.get("tracks", []) if isinstance(state.get("tracks"), list) else []):
        if isinstance(t, dict):
            by_branch.setdefault(track_branch(t), []).append(t)
    L.append("## 브랜치별 트랙")
    for bname in sorted(by_branch, key=lambda x: "" if x is None else str(x)):
        b = _d(_d(state.get("branches")).get(bname))
        sim, rel = _d(b.get("sim")), _d(b.get("release"))
        L += ["", f"### {bname}"]
        meta = []
        if sim.get("device"):
            meta.append(f"sim={sim['device']}" + (f"({sim['udid']})" if sim.get("udid") else "(udid 미지정)"))
        if rel.get("status"):
            meta.append(f"release={rel['status']}" + (f"(PR#{rel['pr']})" if rel.get("pr") else ""))
        if b.get("needs_human"):
            meta.append(f"⚠needs_human={b['needs_human']}")
        if meta:
            L.append("> " + " · ".join(meta))
        L += ["", "| 트랙 | 상태 | rev | P1 L/U | P2 L/U | P3 | P4 | P5 | P6 | gaps/sim | blk | awt | dfr |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for t in by_branch[bname]:
            rev = rev_of(t)
            if rev is None:
                L.append(f"| {t['id']} | {t.get('status')} | — | (rev 부재) | | | | | | | | | |")
                continue
            og, ns = counts_of(rev)
            cnt = f"{og if og is not None else '?'}/{ns if ns is not None else '?'}"
            short = lane_of(rev) == "short"                     # 짧은 경로만 표시가 달라진다(기존 트랙 뷰 불변)
            pc = {p: ("생략(경로)" if short else _c(rev, p)) for p in LANE_OMITTED}
            tname = f"{t['id']} ·짧은 경로" if short else t['id']
            if policy_on(rev):                                  # 표지 리비전만 표시가 달라진다(기존 트랙 뷰 불변)
                tname += " ·검증 정책 11-02"
            L.append(f"| {tname} | {t.get('status')} | {t.get('current_rev', '?')} | {_cs(rev, 'P1')} "
                     f"| {_cs(rev, 'P2')} | {pc['P3']} | {pc['P4']} | {pc['P5']} | {pc['P6']} "
                     f"| {cnt} | {_len(open_blocks(rev)) or '—'} | {_len(rev.get('awaiting')) or '—'} "
                     f"| {_len(rev.get('deferred')) or '—'} |")
    xcs = state.get("cross_cutting", [])
    if xcs:
        L += ["", "## 교차 항목 (cross_cutting)", "", "| id | status | carry | deferred |", "|---|---|---|---|"]
        for xc in _dicts(xcs):
            L.append(f"| {xc.get('id')} | {xc.get('status')} | {_len(xc.get('carry_items'))} | {_len(xc.get('deferred'))} |")
    L.append("")
    return "\n".join(L) + "\n"


# ── needs-human (미결 사람-결정 다이제스트 — route STOP + 트랙별 미결 한 화면) ──
def needs_human_report(state):
    L = ["# 미결 사람-결정 다이제스트 (dlp needs-human)", "",
         "> route STOP(브랜치 결정점) + 트랙별 미결을 한 화면에. 각 항목 옆이 해소 뮤테이션.", ""]
    stops = [r for r in route(state) if r["kind"] == "STOP"]
    if stops:
        L.append("## 브랜치 결정점 (route STOP)")
        for r in stops:
            tr = f" [{r['track']}]" if r.get("track") else ""
            L.append(f"- **{r['branch']}**{tr}: {r['reason']}")
        L.append("")
    L.append("## 트랙별 미결 항목")
    any_track = False
    for t in state.get("tracks", []):
        if not isinstance(t, dict):
            continue
        rev = rev_of(t)
        if rev is None:
            continue
        items = []
        ob = open_blocks(rev)
        if ob:
            items.append(f"⛔BLOCK {len(ob)}({', '.join(str(b.get('id')) for b in ob)}) → resolve-block")
        aw = open_awaiting(rev)
        if aw:
            items.append(f"awaiting {len(aw)}({', '.join(str(w.get('party')) for w in aw)}) → resolve-await")
        og, ns = counts_of(rev)
        if (og is None or ns is None) and lane_of(rev) == "full":
            items.append("counts 미확정 → set-counts(P5 리뷰 선행)")
        if lane_problems(rev):
            items.append("진행 경로 기록 손상 → set-lane 으로 다시 기록")
        unresolved = [u for u in _dicts(_d(rev.get("approved")).get("unknowns"))
                      if u.get("shakes_state") and u.get("resolution") != "answered"]
        if unresolved:
            items.append(f"미해결 shakes_state {len(unresolved)} → resolve-unknown")
        counts_ok = lane_of(rev) == "short" or (_nnint(og) == 0 and _nnint(ns) == 0)
        if (approved_state(rev) == "yes" and counts_ok
                and all(phase_done(rev, p, t) for p in required_phases(rev)) and not _head_ok(rev)):
            items.append("done 후보이나 head 미포착 → capture-head")
        if items:
            any_track = True
            L.append(f"- **{t.get('id')}** [{t.get('status')}]: " + " · ".join(items))
    if not any_track:
        L.append("- (트랙별 미결 없음)")
    L.append("")
    return "\n".join(L) + "\n"


# ── metrics (읽기 전용 — 규칙 효과 지표를 원장으로 다시 센다) ──────────────────
def _phase_passed(rev, p):
    """지표용 «그 단계를 통과했나» — P1·P2 는 두 절반 모두 pass, P3~P6 은 pass 또는 skip.

    완료 술어(phase_done)가 아니라 status 로 본다. 계획서의 «3라운드 넘겨 통과한 단계 11개» 가
    이 정의로 셌고, 같은 정의라야 기준선과 나란히 놓인다.
    """
    if p in SPLIT_PHASES:
        return half(rev, p, "logic") == "pass" and half(rev, p, "ui") == "pass"
    return pstat(rev, p) in ("pass", "skip")


def dlp_metrics(state):
    tracks = [t for t in (state.get("tracks") if isinstance(state.get("tracks"), list) else [])
              if isinstance(t, dict)]
    revs = [(t, r) for t in tracks for r in _dicts(t.get("revisions"))]
    cycles = [cy for _, r in revs for cy in _dicts(r.get("cycles"))]
    sev_known = [cy for cy in cycles if all(_nnint(cy.get(k)) is not None for k in CYCLE_SEVERITIES)]
    over_cycles, over_round, p4_stuck = [], [], []
    for t, r in revs:
        per = collections.Counter(cy.get("phase") for cy in _dicts(r.get("cycles")))
        for p, n in sorted(per.items(), key=lambda kv: str(kv[0])):
            if p in PHASE_KEYS and n > ESCALATE_ROUND and _phase_passed(r, p):
                over_cycles.append(f"{t.get('id')}@{r.get('rev')}:{p}={n}")
        for p in ("P3", "P4", "P5", "P6"):
            if pstat(r, p) == "pass" and rnd(r, p) > ESCALATE_ROUND:
                over_round.append(f"{t.get('id')}@{r.get('rev')}:{p}={rnd(r, p)}")
        if not phase_done(r, "P4", t) and p4_rounds(r) > ESCALATE_ROUND:
            p4_stuck.append(f"{t.get('id')}@{r.get('rev')}:P4={p4_rounds(r)}({t.get('status')})")
    return {
        "ledger": _rel(STATE_PATH),
        "tracks": len(tracks),
        "track_status": dict(sorted(collections.Counter(t.get("status") for t in tracks).items(),
                                    key=lambda kv: str(kv[0]))),
        "revisions": len(revs),
        "cycles": len(cycles),
        "cycles_by_phase": dict(sorted(collections.Counter(cy.get("phase") for cy in cycles).items(),
                                       key=lambda kv: str(kv[0]))),
        "cycles_with_at": sum(1 for cy in cycles if "at" in cy),
        "cycles_with_severity": len(sev_known),
        "cycles_severity_unrecorded_ratio": round(1 - len(sev_known) / len(cycles), 3) if cycles else None,
        "cycle_severity_totals": {k: sum(cy[k] for cy in sev_known) for k in CYCLE_SEVERITIES},
        "phases_passed_after_more_than_3_cycles": len(over_cycles),
        "phases_passed_after_more_than_3_cycles_list": over_cycles,
        "phases_passed_with_round_over_3": len(over_round),
        "phases_passed_with_round_over_3_list": over_round,
        "p4_unfinished_round_over_3": p4_stuck,
        "blocks": sum(len(_dicts(r.get("blocks"))) for _, r in revs),
        "gate_evidence": sum(1 for _, r in revs for e in _evlist(r) if isinstance(e, dict) and e.get("kind") == "gate"),
        # 검증-수정 반복·P3 이어받기·재설계(LOOP_LIMIT·NON_RENDER_PATTERNS 주석). 규칙 전후 비교용
        "verify_loops": sum(verify_loops(r)[0] for _, r in revs),
        "verify_loops_list": [f"{t.get('id')}@{r.get('rev')}={verify_loops(r)[0]}" for t, r in revs if verify_loops(r)[0]],
        "p3_carried": sum(1 for _, r in revs for e in _evlist(r) if isinstance(e, dict) and "carried_from" in e),
        "redesigns": sum(1 for _, r in revs for e in _evlist(r) if isinstance(e, dict) and e.get("redesign") is True),
    }


# ── audit (마이그레이션 모순 자동검출 — 원본보드 대상, 추정 금지) ────────────────
_SYM2ST = {"✅": "pass", "🔄": "wip", "⬜": "unknown", "N/A": "skip", "⏸": "hold", "": "unknown"}


def _read_source(source):
    """source 경로에서 원본 보드 텍스트. 'git:<ref>:<path>' 형식이면 git show."""
    if source and source.startswith("git:"):
        _, ref, path = source.split(":", 2)
        return subprocess.run(["git", "show", f"{ref}:{path}"], cwd=ROOT,
                              capture_output=True, text=True).stdout
    return Path(source).read_text(encoding="utf-8")


def audit(source):
    text = _read_source(source)
    lines = text.splitlines()
    hdr = next((i for i, l in enumerate(lines) if l.startswith("|") and "기능(feature)" in l), None)
    R = ["# develop-looping-process migration/audit 리포트", "",
         f"> 생성 = `dlp audit`. 원본 = {source}. **추정 금지** — 모순은 needs_human 으로 표면화, 자동 확정 금지.", ""]
    if hdr is None:
        R.append("**⛔ 표 헤더('기능(feature)') 못 찾음 → 전체 수동.** (원본 보드가 아닌 생성 뷰를 가리켰을 수 있음 — --source 확인)")
        return "\n".join(R) + "\n"
    header = [c.strip() for c in lines[hdr].strip().strip("|").split("|")]
    ncol = len(header)
    R += [f"헤더 {ncol}열. 위치: 0=feature,1..7=P1..P7,8=approved,9=gate,10=open_gaps,11=needs_sim,12=next,13=notes.", "", "## 행별 판정"]
    total = 0
    j = hdr + 2
    while j < len(lines):
        line = lines[j]
        if line.startswith("## "):
            break
        if not line.startswith("|") or set(line.strip()) <= set("-:| "):
            j += 1
            continue
        raw = line.rstrip()
        cells = [c.strip() for c in raw.strip().strip("|").split("|")]
        feat = cells[0] if cells else "?"
        if len(cells) != ncol:
            h = hashlib.sha1(raw.encode()).hexdigest()[:10]
            R += [f"\n### ⛔ `{feat[:44]}` — 파손행 {len(cells)}열≠{ncol}열 (pipe {raw.count('|')}, hash {h})",
                  "  - **needs_human**: 열 어긋남 → 부분파싱 위험. 프로즈 추정 금지, 수동 manifest 필요. raw 는 dlp-notes 보존."]
            total += 1
            j += 1
            continue
        ph = [_SYM2ST.get(cells[k], cells[k]) for k in range(1, 8)]
        approved = cells[8] if ncol > 8 else ""
        og_raw, ns_raw = (cells[10] if ncol > 10 else ""), (cells[11] if ncol > 11 else "")
        nxt = cells[12] if ncol > 12 else ""
        notes = cells[13] if ncol > 13 else ""

        def ac(x):
            x = x.strip()
            return None if x in ("?", "—", "-", "") else (int(x) if x.lstrip("-").isdigit() else None)
        og, ns = ac(og_raw), ac(ns_raw)
        flags = []
        for k in range(7):
            if ph[k] == "pass":
                for m in range(k):
                    if ph[m] not in ("pass", "skip"):
                        flags.append(f"(e)순서역행: P{k+1}=pass 인데 P{m+1}={ph[m]}")
                        break
        if sum(1 for s in ph if s == "wip") > 1:
            flags.append(f"(g)다중 wip {sum(1 for s in ph if s=='wip')}개(리비전내 직렬 위반)")
        if og is None or ns is None:
            if any(ph[k] == "pass" for k in range(3, 7)):
                flags.append(f"(i)완료판정 불가: counts={og_raw!r}/{ns_raw!r}(null) 인데 P4~ pass → done 확정 금지")
        elif ph[4] not in ("pass", "skip"):
            flags.append(f"(f)counts={og}/{ns} 정수인데 P5={ph[4]}(미완) — 갭 단정")
        m2 = {"feature-plan": 1, "feature-implement": 2, "visual-verify": 3, "feature-runtime-qa": 4,
              "feature-scenario-audit": 5, "feature-gap-fix": 6, "pr": 7}
        for sk, pn in m2.items():
            if sk != "pr" and ph[pn - 1] == "pass" and (nxt.strip() == sk or f"next={sk}" in notes.replace(" ", "")):
                flags.append(f"(h)next='{sk}'(P{pn}) 인데 P{pn} 셀=pass — 모순")
        if "hold" in ph:
            flags.append("(k)⏸ hold → branch.release=parked 로, phase 아님")
        if len(notes) > 1500:
            flags.append(f"(j)거대 notes {len(notes)}자 → 자동 분해 금지, raw 보존 + 수동 리비전 manifest")
        done_ok = (og == 0 and ns == 0 and all(ph[k] in ("pass", "skip") for k in range(6)))
        R += [f"\n### `{feat[:44]}`",
              f"  - phases P1..P7 = {ph} · approved={approved!r} · counts={og_raw!r}/{ns_raw!r} · next={nxt!r}",
              f"  - 초안 권고: **{'done(후보)' if done_ok else 'parked'}** (done 은 counts 0/0 + 전 phase pass/skip + 리뷰증거+head 일 때만)"]
        if flags:
            total += len(flags)
            R += [f"  - ⚠ {f} → **needs_human**" for f in flags]
        else:
            R.append("  - 모순 검출 없음(단, 프로즈 근거·검증증거는 사람 확인).")
        j += 1
    R += ["", f"## 요약: 검출 플래그 {total}건. 모두 사람이 state.json 저작 시 해소한다(추정 금지).",
          "> done 자동확정 금지 · P3~P6 provisional pass 는 리뷰증거 없으면 unknown 강등 · 거대셀 raw 보존 · 파손행 수동."]
    return "\n".join(R) + "\n"


# ── 뮤테이션 ──────────────────────────────────────────────────────────────────
def _find_track(state, tid):
    for t in state.get("tracks", []):
        if t.get("id") == tid:
            return t
    raise SystemExit(f"track '{tid}' 없음")


def _find_rev(track, rev_id):
    for r in track.get("revisions", []):
        if r.get("rev") == rev_id:
            return r
    raise SystemExit(f"track '{track.get('id')}' 에 rev '{rev_id}' 없음")


def _review_min_at(track_id, rev_id):
    """add-evidence 사전 검사용 — 원장에서 그 리비전의 리뷰 정족수를 읽는다. 원장을 못 읽거나 트랙·리비전이 없으면
    REVIEW_MIN 이다(가장 엄한 쪽). 없다는 거부와 원장 오류는 뒤의 _apply 가 예전 문구 그대로 낸다."""
    try:
        return review_min_of(_find_rev(_find_track(load_state(), track_id), rev_id))
    except (SystemExit, OSError, ValueError, AttributeError, TypeError):
        return REVIEW_MIN


def _has_review_min_at(track_id, rev_id):
    """그 리비전에 set-review-min 기록이 있나 — 거부 문구가 정족수의 출처(사람 기록 · 검증 정책)를 바르게 말하게."""
    try:
        return "review_min" in _find_rev(_find_track(load_state(), track_id), rev_id)
    except (SystemExit, OSError, ValueError, AttributeError, TypeError):
        return False


def _ensure_branch(s, name):
    """브랜치 항목을 release 기본값(pending)과 함께 보장 — 항목 신설이 release 누락으로 validate FAIL 나지 않게."""
    b = s.setdefault("branches", {}).setdefault(name, {})
    b.setdefault("release", {"status": "pending"})
    return b


def _apply(fn):
    state = load_state()
    fn(state)
    errs = validate(state)
    if errs:
        print(f"뮤테이션 거부 — validate FAIL ({len(errs)}) (파일 미변경):")
        for e in errs:
            print("  " + e)
        return 1
    save_state(state)
    STATUS_MD.parent.mkdir(parents=True, exist_ok=True)
    STATUS_MD.write_text(render(state), encoding="utf-8")
    print("OK (validate GREEN · status.md 재생성)")
    return 0


def cmd_validate(args):
    errs = validate(load_state())
    if errs:
        print(f"VALIDATE FAIL ({len(errs)}):")
        for e in errs:
            print("  " + e)
        return 1
    print("VALIDATE OK")
    return 0


def _rel(p):
    """프로젝트 루트 기준 상대 경로(밖이면 절대 경로) — 지표·안내 문구용."""
    try:
        return Path(p).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(p)


def paths_rows(root, cfg, feature=None):
    """`dlp paths` 의 (키, 값, 상태) 줄. 상태 = "" · "없음" · "번들". 경로를 아는 곳은 이 함수 하나다."""
    root = Path(root).resolve()
    docs = root / cfg["docs_dir"]
    unset = "(미설정)"

    def p(rel):                                   # 레포 상대 경로 → (절대, 상태)
        a = (root / rel).resolve()
        return a, ("" if a.exists() else "없음")
    cp = root / CONFIG_REL
    rows = [("root", root, ""), ("config", cp if cp.is_file() else "(없음 — 기본값 사용)", ""),
            ("area", cfg["area"] or unset, ""), ("docs", *p(cfg["docs_dir"])),
            ("state", STATE_PATH if root == ROOT else docs / "develop-looping-process-state.json", ""),
            ("status", STATUS_MD if root == ROOT else docs / "develop-looping-process-status.md", ""),
            ("notes", docs / "dlp-notes", ""), ("impl", *p(cfg["impl_dir"])), ("specs", *p(cfg["spec_dir"]))]
    rows.append(("qa_cases", *p(cfg["qa_cases_dir"])) if cfg["qa_cases_dir"] else ("qa_cases", unset, "없음"))
    rows += [("private", *p(cfg["private_dir"])), ("figma_snapshots", *p(cfg["figma_snapshot_dir"]))]
    if cfg["area"]:
        rows.append(("understanding", *p(f"{cfg['impl_dir']}/{cfg['area']}-understanding")))
    for k in ("bundle_id", "parity_repo", "qa_build_cmd"):     # 값 문자열·명령 — 파일 존재는 보지 않는다
        rows.append((k, cfg[k] or unset, "" if cfg[k] else "없음"))
    # role map 폴더. 미설정이면 figma-sync 가 자기 tool/config 를 쓴다(figma-sync SKILL.md).
    rows.append(("figma_config_dir", *p(cfg["figma_config_dir"])) if cfg["figma_config_dir"]
                else ("figma_config_dir", unset, "없음"))
    for k, v in cfg["pr"].items():                               # pr 스킬의 레포 규칙
        if isinstance(v, bool):
            rows.append((f"pr.{k}", "true" if v else "false", ""))
        else:
            rows.append((f"pr.{k}", v or unset, "" if v else "없음"))
    rows += [(f"device.{k}", v, "") for k, v in cfg["device"].items()]
    rows += [(f"layout.{k}", *p(v)) for k, v in cfg["layout"].items() if k != "tooling_dirs"]
    rows.append(("layout.tooling_dirs", ",".join(cfg["layout"]["tooling_dirs"]) or unset, ""))
    for k in CI_KEYS:                              # 명령 문자열이다 — 파일 존재는 보지 않는다
        v = cfg["ci"][k]
        rows.append((f"ci.{k}", v or unset, "" if v else "없음"))
    for k, v in sorted(cfg["tools"].items()):
        rows.append((f"tool.{k}", *p(v)) if v else (f"tool.{k}", unset, "없음"))
    rows.append(("tool.ac_trace", Path(__file__).resolve().parent / "ac_trace.py", "번들"))
    rows.append(("tool.dlp", Path(__file__).resolve(), "번들"))
    # 참조 문서는 존재 여부를 함께 알린다 — 없는 문서를 읽으려 시도하지 않도록. 번들 사본이 있으면 그리로 떨어진다.
    for k in sorted(cfg["refs"]):
        ap, st = resolve_ref(root, cfg, k)
        rows.append((f"ref.{k}", ap, st))
    if feature:
        rows += [("feature_doc", docs / f"{feature}.md", ""), ("rois", docs / f"{feature}.rois.json", ""),
                 ("scenario_matrix", docs / f"{feature}.scenario_matrix.json", ""),
                 ("spec", *p(f"{cfg['spec_dir']}/{feature}.md")),
                 ("feature_code", *p(f"{cfg['layout']['feature_root']}/{feature}"))]
    return rows


def cmd_paths(a):
    """스킬 문서는 경로를 하드코딩하지 않고 여기에 물어본다. 한 줄에 key=value, 없는 것은 «  (없음)», 스킬 사본은 «  (번들)»."""
    for k, v, st in paths_rows(ROOT, CFG, getattr(a, "feature", None)):
        print(f"{k}={v}" + (f"  ({st})" if st else ""))
    return 0


def cmd_route(args):
    state = load_state()
    errs = validate(state)
    if errs:                                    # route 는 성한 상태에서만(bad-type 크래시 방지)
        print(f"ROUTE 거부 — 먼저 validate 실패 ({len(errs)}). `dlp validate` 로 확인/복구.")
        for e in errs[:8]:
            print("  " + e)
        return 1
    rs = route(state)
    if not rs:
        print("(트랙 없음 — `dlp add-track <id> --feature <f> --title <제목> --branch <브랜치>` 로 시작)")
    for r in rs:
        extra = f" → {r['skill']}" if r.get("skill") else ""
        tr = f" [{r['track']}]" if r.get("track") else ""
        print(f"{r['branch']}{tr}: {r['kind']}{extra} — {r['reason']}")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="dlp", description="develop-looping-process 검증 가능 상태 머신")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate")
    sub.add_parser("route")
    sub.add_parser("selftest")
    pt = sub.add_parser("paths")     # 스킬이 경로를 하드코딩하지 않고 물어보는 창구
    pt.add_argument("--feature")     # 주면 기능별 산출물 경로까지 함께 출력
    sub.add_parser("gates")          # 이 프로젝트의 P2 게이트 명령(한 줄에 하나)
    rn = sub.add_parser("render")
    rn.add_argument("--check", action="store_true")
    au = sub.add_parser("audit")
    _src = str(ORIG_PRESERVED) if ORIG_PRESERVED.exists() else f"git:HEAD:{CFG['docs_dir']}/develop-looping-process-status.md"
    au.add_argument("--source", default=_src)   # 보존 원본 우선(생성 뷰 커밋 후에도 안전), 없으면 git HEAD
    au.add_argument("--out", default=str(REPORT_MD))

    sp = sub.add_parser("set-phase")
    sp.add_argument("track"); sp.add_argument("rev"); sp.add_argument("phase", choices=sorted(PHASE_KEYS))
    sp.add_argument("status", choices=sorted(PHASE_STATUS)); sp.add_argument("--side", choices=["logic", "ui"])
    sp.add_argument("--clean-streak", type=int); sp.add_argument("--round", type=int)
    sp.add_argument("--preflight-fail", dest="pf", action="store_true"); sp.add_argument("--skip-reason", choices=sorted(SKIP_REASONS))

    sc = sub.add_parser("set-counts"); sc.add_argument("track"); sc.add_argument("rev")
    sc.add_argument("--open-gaps", type=int, required=True); sc.add_argument("--needs-sim", type=int, required=True)

    ap = sub.add_parser("approve"); ap.add_argument("track"); ap.add_argument("rev")
    ap.add_argument("--logic", action="store_true"); ap.add_argument("--ui", action="store_true")
    ap.add_argument("--by", default="사람"); ap.add_argument("--at", required=True); ap.add_argument("--rois-digest")
    ap.add_argument("--ac-spec", help="수용조건 대조 표지 리비전의 --logic 승인: 조건 ID 를 적은 승인 스펙(레포 상대). 지문을 함께 동결한다")

    ae = sub.add_parser("add-evidence"); ae.add_argument("track"); ae.add_argument("rev")
    ae.add_argument("kind", choices=sorted(EVIDENCE_KINDS))
    for o in ["--phase", "--result", "--commit", "--head-commit", "--command", "--scope", "--verdict",
              "--device", "--backend", "--test-ref", "--base", "--mechanism", "--note", "--desc", "--artifact-digest"]:
        ae.add_argument(o)
    ae.add_argument("--spec", help="ac_check: 수용조건을 적은 승인 스펙(레포 상대). 명령이 번들 ac_trace.py 로 시험 폴더(layout.test_root)와 대조한다")
    ae.add_argument("--count", type=int); ae.add_argument("--verifier-count", type=int)
    ae.add_argument("--author-id", help="검토 대상 작업자의 실제 실행기:ID")
    ae.add_argument("--verifier-id", action="append", help="격리 검증자의 실제 실행기:ID. 검증자마다 반복")
    ae.add_argument("--codex", action="store_true"); ae.add_argument("--red-proven", action="store_true")
    ae.add_argument("--carry-p3", action="store_true",
                    help="새 head P2 게이트를 적을 때 바뀐 파일이 전부 화면과 무관한 경로(NON_RENDER_PATTERNS)면 P3 통과를 이어받는다. "
                         "조건이 안 맞으면 이유를 출력하고 평소처럼 되돌린다")
    ae.add_argument("--triage-fix", action="store_true",
                    help="검증 정책 리비전: 마무리 정리에서 고친 커밋의 P2 GREEN 게이트. P3~P6 통과를 되돌리지 않고 고친 항목을 봉인한다")
    ae.add_argument("--theme", help="근본 원인 이름(--redesign 과 함께)")
    ae.add_argument("--redesign", action="store_true", help="이 P6 수정은 그 근본 원인을 재설계로 고친 것이다")

    acy = sub.add_parser("add-cycle"); acy.add_argument("track"); acy.add_argument("rev")
    acy.add_argument("--phase", required=True, choices=sorted(PHASE_KEYS))
    acy.add_argument("--found", type=int, help="생략하면 --high --medium --low 의 합")
    acy.add_argument("--resolved", type=int, default=0); acy.add_argument("--remaining", type=int, default=0)
    for sv in CYCLE_SEVERITIES:   # 심각도별 개수 — 이 사이클에 나온 발견을 HIGH·MEDIUM·LOW 로(없으면 0)
        acy.add_argument(f"--{sv}", type=int)
    acy.add_argument("--note", default="")
    acy.add_argument("--root-theme", action="append", dest="root_themes",
                     help="이 사이클 GAP 의 근본 원인 이름(여럿이면 반복). 같은 원인은 라운드가 바뀌어도 같은 이름을 쓴다")
    acy.add_argument("--verifier-count", type=int,
                     help="검증 정책 리비전의 P3·P4·P5 라운드: 이 라운드의 격리 검증자 수(정족수 이상, 필수)")
    acy.add_argument("--author-id", help="검증 대상 작업자의 실제 실행기:ID")
    acy.add_argument("--verifier-id", action="append", help="격리 검증자의 실제 실행기:ID. 검증자마다 반복")
    acy.add_argument("--gaps", type=int,
                     help="검증 정책 리비전의 P5 라운드: 이 라운드의 MED·LOW 가운데 P6 로 넘긴 확정 GAP 수(마무리 정리에서 뺀다). 지금 규칙에서는 MED·LOW GAP 이 정리로 가므로 적지 않는다 — 옛 기록용")

    akl = sub.add_parser("ack-loops"); akl.add_argument("track"); akl.add_argument("rev")   # 검증-수정 반복 STOP 확인
    akl.add_argument("--by", required=True); akl.add_argument("--reason", required=True)
    aan = sub.add_parser("ack-analysis"); aan.add_argument("track"); aan.add_argument("rev")   # 3라운드 HIGH 원인 분석 기록(검증 정책)
    aan.add_argument("--phase", required=True, choices=sorted(REVIEW_PHASES))
    aan.add_argument("--by", required=True); aan.add_argument("--cause", required=True)
    aan.add_argument("--policy-conflict", required=True, choices=["no", "yes"])
    aan.add_argument("--block", help="정책 충돌이면 사용자 답을 받은(resolve-block) ⛔BLOCK id")
    atr = sub.add_parser("add-triage"); atr.add_argument("track"); atr.add_argument("rev")   # 마무리 정리 항목(검증 정책)
    atr.add_argument("--phase", required=True, choices=sorted(REVIEW_PHASES))
    atr.add_argument("--severity", required=True, choices=list(TRIAGE_SEVERITIES))
    atr.add_argument("--desc", required=True, help="상세 내용"); atr.add_argument("--fix", required=True, help="고치는 방법")
    for g_ in ("--impact", "--difficulty", "--time"):   # 영향 · 수정 난이도 · 걸리는 시간
        atr.add_argument(g_, required=True, choices=list(TRIAGE_GRADES))
    atr.add_argument("--status", required=True, choices=list(TRIAGE_STATUS))
    atr.add_argument("--ref", help="fixed 면 필수 — 고친 커밋 sha 나 그 지적을 잠근 시험 경로(레포 상대). reported 는 받지 않는다")

    ts = sub.add_parser("set-track-status"); ts.add_argument("track"); ts.add_argument("status", choices=sorted(TRACK_STATUS))
    sub.add_parser("mark-track-done").add_argument("track")

    at = sub.add_parser("add-track"); at.add_argument("id"); at.add_argument("--feature", required=True)
    at.add_argument("--title", required=True); at.add_argument("--branch", required=True)
    at.add_argument("--rev", default="v1"); at.add_argument("--parent")

    sr = sub.add_parser("set-release"); sr.add_argument("branch"); sr.add_argument("status", choices=sorted(RELEASE_STATUS)); sr.add_argument("--pr", type=int)
    ss = sub.add_parser("set-sim"); ss.add_argument("branch"); ss.add_argument("udid"); ss.add_argument("--device")
    sh = sub.add_parser("set-head"); sh.add_argument("track"); sh.add_argument("rev"); sh.add_argument("head_commit")
    cph = sub.add_parser("capture-head"); cph.add_argument("track"); cph.add_argument("rev")   # git rev-parse HEAD 자동
    sub.add_parser("needs-human")   # 미결 사람-결정 다이제스트(read-only)
    mt = sub.add_parser("metrics")   # 원장 지표(read-only) — 규칙을 바꾸기 전후 비교용
    mt.add_argument("--json", action="store_true")
    auk = sub.add_parser("add-unknown"); auk.add_argument("track"); auk.add_argument("rev")
    auk.add_argument("--desc", required=True); auk.add_argument("--shakes-state", action="store_true")
    ruk = sub.add_parser("resolve-unknown"); ruk.add_argument("track"); ruk.add_argument("rev")
    ruk.add_argument("--desc", required=True); ruk.add_argument("--resolution", default="answered")

    ab = sub.add_parser("add-block"); ab.add_argument("track"); ab.add_argument("rev")
    ab.add_argument("--id", required=True); ab.add_argument("--user-literal", required=True); ab.add_argument("--actor", default="사람")
    rb = sub.add_parser("resolve-block"); rb.add_argument("track"); rb.add_argument("rev")
    rb.add_argument("--id", required=True); rb.add_argument("--resolution", required=True); rb.add_argument("--actor", default="사람")

    aw = sub.add_parser("add-await"); aw.add_argument("track"); aw.add_argument("rev")
    aw.add_argument("--desc", required=True); aw.add_argument("--party", choices=["be", "designer", "user"], required=True)
    rw = sub.add_parser("resolve-await"); rw.add_argument("track"); rw.add_argument("rev"); rw.add_argument("--desc", required=True)

    ad = sub.add_parser("add-deferred"); ad.add_argument("track"); ad.add_argument("rev")
    ad.add_argument("--desc", required=True); ad.add_argument("--reason", choices=["intended", "followup", "harness"], required=True)
    ad.add_argument("--gate", choices=["designer", "be", "touch"], default="touch")

    ah = sub.add_parser("add-handoff"); ah.add_argument("track"); ah.add_argument("rev")
    ah.add_argument("--from-ctx", required=True); ah.add_argument("--to-ctx", required=True)
    ah.add_argument("--at", required=True); ah.add_argument("--reason", default="")

    ax = sub.add_parser("add-cross-cutting"); ax.add_argument("id"); ax.add_argument("--title", default="")
    cx = sub.add_parser("close-cross-cutting"); cx.add_argument("id"); cx.add_argument("--at", required=True)

    sl = sub.add_parser("set-lane"); sl.add_argument("track"); sl.add_argument("rev")   # 진행 경로(사람 선택 기록)
    sl.add_argument("path", choices=sorted(LANES)); sl.add_argument("--by", required=True); sl.add_argument("--at", required=True)
    sl.add_argument("--recommended", choices=sorted(LANES)); sl.add_argument("--reason"); sl.add_argument("--page")
    srm = sub.add_parser("set-review-min"); srm.add_argument("track"); srm.add_argument("rev")   # 리비전별 리뷰 정족수(사람 결정 기록)
    srm.add_argument("n", help=f"이 리비전의 격리 검증자 정족수({REVIEW_MIN_FLOOR}..{REVIEW_MIN})")
    srm.add_argument("--by"); srm.add_argument("--at"); srm.add_argument("--reason")   # 셋 다 필수 — 빠지면 명령이 직접 거부한다
    srm.add_argument("--page", help="결정 페이지 주소")
    scr = sub.add_parser("set-close-rule"); scr.add_argument("track"); scr.add_argument("rev")   # 1라운드 종료 표지(사람 결정 기록 — CLOSE_RULE 주석)
    scr.add_argument("--by"); scr.add_argument("--at"); scr.add_argument("--reason")   # 셋 다 필수 — 빠지면 명령이 직접 거부한다
    scr.add_argument("--page", help="결정 페이지 주소")

    nh = sub.add_parser("set-needs-human"); nh.add_argument("branch"); nh.add_argument("msg")
    ch = sub.add_parser("clear-needs-human"); ch.add_argument("branch")

    a = p.parse_args(argv)
    c = a.cmd
    if c == "validate":
        return cmd_validate(a)
    if c == "route":
        return cmd_route(a)
    if c == "selftest":
        return selftest()
    if c == "paths":
        return cmd_paths(a)
    if c == "gates":
        for g_ in CFG["gates"]:
            print(g_)
        return 0
    if c == "render":
        state = load_state(); out = render(state)
        if a.check:
            cur = STATUS_MD.read_text(encoding="utf-8") if STATUS_MD.exists() else ""
            if cur != out:
                print(f"RENDER --check FAIL: status.md ≠ 생성 뷰(손편집/드리프트). 복구: `python3 {Path(__file__).resolve()} render`")
                return 1
            print("RENDER --check OK"); return 0
        STATUS_MD.parent.mkdir(parents=True, exist_ok=True)
        STATUS_MD.write_text(out, encoding="utf-8"); print(f"RENDERED → {STATUS_MD}"); return 0
    if c == "audit":
        rep = audit(a.source)
        Path(a.out).write_text(rep, encoding="utf-8")
        print(f"AUDIT → {a.out}")
        return 0
    if c == "needs-human":
        print(needs_human_report(load_state()))
        return 0
    if c == "metrics":
        m = dlp_metrics(load_state())
        if a.json:
            print(json.dumps(m, ensure_ascii=False, indent=1))
        else:
            for k, v in m.items():
                print(f"  {k}: {v}")
        return 0
    # ── 뮤테이션 dispatch ──
    if c == "set-phase":
        def f(s):
            rev = _find_rev(_find_track(s, a.track), a.rev)
            ph = rev.setdefault("phases", {})
            if a.phase in SPLIT_PHASES:
                if a.side not in ("logic", "ui"):
                    raise SystemExit(f"{a.phase} 는 --side logic|ui 필요")
                ph.setdefault(a.phase, {}).setdefault(a.side, {})["status"] = a.status
            else:
                node = ph.setdefault(a.phase, {}); node["status"] = a.status
                if a.clean_streak is not None:
                    node["clean_streak"] = a.clean_streak
                if a.round is not None:
                    node["round"] = a.round
                if a.pf:
                    node["preflight_fail"] = True
                if a.skip_reason:
                    node["skip_reason"] = a.skip_reason
                if a.phase == "P4" and a.status == "pass":   # 통과한 루프의 사이클은 다음 P4 루프에 안 센다
                    node["cycle_from"] = _len(rev.get("cycles"))
            if a.phase == "P2" and a.status == "pass":
                ph.get("P3", {}).pop("preflight_fail", None)
        return _apply(f)
    if c == "set-counts":
        def f(s):
            r = _find_rev(_find_track(s, a.track), a.rev)
            if not has_review(r, "P5"):
                raise SystemExit("set-counts 전 P5 리뷰증거 필요(감사 실행 근거) — add-evidence review --phase P5 …")
            r.setdefault("counts", {}).update(open_gaps=a.open_gaps, needs_sim=a.needs_sim)
        return _apply(f)
    if c == "approve":
        def f(s):
            r = _find_rev(_find_track(s, a.track), a.rev); ap_ = r.setdefault("approved", {})
            if lane_required(r) and not lane_recorded(r):
                raise SystemExit("승인 거부: 진행 경로 답이 없다 — 결정 페이지 답을 받아 "
                                 "`set-lane <t> <rev> full|short --by --at --recommended` 를 먼저 기록한다(무응답은 승인이 아니다)")
            if a.logic and ac_trace_on(r):                # AC_TRACE 주석 — 승인이 조건 ID 를 동결한다
                if not a.ac_spec:
                    raise SystemExit("수용조건 대조 표지 리비전의 --logic 승인은 --ac-spec ai_specs/<f>.md 를 준다 — 조건 ID 를 "
                                     "승인과 함께 동결한다(스킬 _shared/ac-trace.md)")
                env_why = ac_root_env_problem()
                if env_why:
                    raise SystemExit("승인 거부: " + env_why)
                cs_ = _load_ac_trace().check_spec(a.ac_spec, str(AC_ROOT))
                if cs_["problems"]:
                    raise SystemExit("승인 거부: 승인 스펙의 수용조건 ID 가 갖춰지지 않았다 — " + " / ".join(cs_["problems"]))
                ap_["ac_spec"], ap_["ac_digest"] = cs_["spec"], cs_["digest"]
            if a.logic:
                ap_["logic"] = True
                r.setdefault("evidence", []).append({"kind": "approval", "scope": "logic", "actor": a.by, "at": a.at})
            if a.ui:
                ap_["ui"] = True
                if a.rois_digest:
                    ap_["rois_digest"] = a.rois_digest
                r.setdefault("evidence", []).append({"kind": "approval", "scope": "ui", "actor": a.by, "at": a.at})
            ap_["by"] = a.by; ap_["at"] = a.at
        return _apply(f)
    if c == "add-evidence":
        vals = {k: getattr(a, k) for k in ["phase", "result", "commit", "head_commit", "command",
                "scope", "verdict", "device", "backend", "test_ref", "base", "mechanism", "note", "desc", "artifact_digest", "spec"]}
        ac_res = ac_fp = None
        if a.kind == "ac_check":                 # AC_TRACE 주석 — 대조를 통과해야만 적힌다(지문은 명령이 센다)
            if a.artifact_digest:
                raise SystemExit("ac_check 의 --artifact-digest 는 명령이 대조 결과로 적는다 — 손으로 주지 않는다")
            if not a.spec or not a.head_commit:
                raise SystemExit("ac_check 는 --spec <승인 스펙> 과 --head-commit <대조한 커밋> 이 필요하다")
            why = ac_root_problem(a.head_commit, a.spec)
            if why:
                raise SystemExit("ac_check 거부 — " + why)
            ac_trace = _load_ac_trace()
            ac_res = ac_trace.check(a.spec, str(AC_ROOT))
            if ac_res["problems"]:
                raise SystemExit("ac_check 거부 — 수용조건과 테스트가 맞지 않는다:\n" + ac_trace.summary(ac_res))
            vals["spec"], vals["artifact_digest"] = ac_res["spec"], ac_res["digest"]
            # AC_TRACE 주석 ④: 대조 리뷰가 본 «태그 단 시험 + test/ 도우미» 지문. ac_root_problem 이 작업 트리의 test/ 가 head 와
            #   같음을 봤으므로 작업 트리에서 센다
            ac_fp = ac_trace.tests_fingerprint(str(AC_ROOT), ac_res["prefix"])
            if a.phase is None:
                vals["phase"] = "P2"
        ac_rv = a.kind == "review" and a.phase == "P2" and a.scope == AC_REVIEW_SCOPE
        panel = panel_fields(a)
        if panel and a.kind != "review":
            raise SystemExit("--author-id·--verifier-id 는 review 증거에만 쓴다")
        if panel:
            a.verifier_count = panel["verifier_count"]
        merged = {**vals, "verifier_count": a.verifier_count, "count": a.count}   # typed arg 도 필수검사 대상
        for rf in EVIDENCE_REQUIRED.get(a.kind, []):
            if merged.get(rf) in (None, ""):
                raise SystemExit(f"{a.kind} 증거 필수필드 --{rf.replace('_', '-')} 누락")
        if a.kind in ("gate", "review", "live_e2e") and not a.head_commit:
            raise SystemExit(f"{a.kind} 증거는 --head-commit 필수(R3 stale-gate 차단)")
        if a.kind == "review" and a.scope == AC_REVIEW_SCOPE and a.phase != "P2":
            raise SystemExit(f"scope {AC_REVIEW_SCOPE} 리뷰는 --phase P2 로 적는다(계획-테스트 대조)")
        need = (AC_REVIEW_MIN if ac_rv else _review_min_at(a.track, a.rev)) if a.kind == "review" else REVIEW_MIN
        if a.kind == "review" and not (a.verifier_count is not None and a.verifier_count >= need):
            own = "" if need == REVIEW_MIN else (f"(이 리비전은 set-review-min 으로 {need})" if _has_review_min_at(a.track, a.rev)
                                                 else f"(이 리비전은 검증 정책 {VERIFY_RULE} — 라운드마다 {need}명)")
            raise SystemExit(f"review 증거는 격리 검증자 --verifier-count≥{need} 가 정족수다{own} — "
                             "--codex 는 Codex 에게도 물었다는 기록일 뿐 정족수로 세지 않는다")
        if a.carry_p3 and not (a.kind == "gate" and a.phase == "P2" and a.result == "GREEN"):
            raise SystemExit("--carry-p3 는 새 head 의 P2 GREEN 게이트를 적을 때만 쓴다")
        if a.triage_fix and not (a.kind == "gate" and a.phase == "P2" and a.result == "GREEN") or (a.triage_fix and a.carry_p3):
            raise SystemExit("--triage-fix 는 마무리 정리에서 고친 커밋의 P2 GREEN 게이트에만 쓰고 --carry-p3 와 함께 쓰지 않는다")
        if a.redesign and not (a.phase == "P6" and a.theme and a.theme.strip()):
            raise SystemExit("--redesign 은 --phase P6 와 --theme <근본 원인> 을 함께 준다")
        if a.theme is not None and not _theme_ok(a.theme):
            raise SystemExit("--theme 는 60자 이하의 비지 않은 이름이어야 한다(| 와 줄바꿈은 못 쓴다)")

        def f(s):
            t_ = _find_track(s, a.track)
            r = _find_rev(t_, a.rev)
            e = {"kind": a.kind}
            for k, v in vals.items():
                if v is not None:
                    e[k] = v
            if a.count is not None:
                e["count"] = a.count
            if a.verifier_count is not None:
                e["verifier_count"] = a.verifier_count
            e.update(panel)
            if a.codex:
                e["codex"] = True
            if a.kind == "review":
                e["quorum_rev"] = REVIEW_QUORUM_REV   # 이 리뷰는 격리 검증자 수만 정족수로 센다
            apv = _d(r.get("approved"))
            if ac_res is not None and ac_trace_on(r) and apv.get("ac_digest"):
                if ac_res["spec"] != apv.get("ac_spec"):
                    raise SystemExit(f"ac_check 거부 — 승인한 스펙({apv.get('ac_spec')})이 아니다: {ac_res['spec']}")
                if ac_res["digest"] != apv.get("ac_digest"):
                    raise SystemExit("ac_check 거부 — 승인 뒤 수용조건이 바뀌었다(ID·(기기) 표시·조건 문장). 조건을 바꾸려면 재승인을 받고 "
                                     "`dlp approve <t> <rev> --logic --ac-spec <스펙> --at <날짜>` 로 다시 동결한다")
            if ac_res is not None:                    # 무엇을 대조했나 — 사람이 원장만 보고도 알 수 있게
                e.update(prefix=ac_res["prefix"], ids=ac_res["ids"], device_ids=ac_res["device_ids"], at=_now(),
                         ac_root=str(AC_ROOT))
            if ac_fp is not None:                     # AC_TRACE 주석 ④: 시험 지문과 그 지문이 덮은 파일
                e.update(tests_digest=ac_fp["digest"], tests_files=ac_fp["files"], tests_helpers=ac_fp["helpers"])
                last = next((x for x in reversed(_evlist(r)) if is_ac_review(x) and _review_ok(x, r)), None)
                if last and last.get("tests_digest") != ac_fp["digest"]:
                    notes.append(f"대조 리뷰(head {last.get('head_commit')}) 뒤 태그 단 시험이나 그 test/ 도우미가 바뀌었다. 대조 리뷰를 "
                                 f"다시 받아야 P2 가 끝난다. 바뀐 시험만 보게: python3 {AC_TRACE_PY} delta --spec {ac_res['spec']} "
                                 f"--base {last.get('head_commit')} --head {a.head_commit}")
            if ac_rv:
                ck = latest_ac_check(r)               # 리뷰가 본 수용조건 = 지금 대조 기록(조건이 바뀌면 다시 받게 묶는다)
                if not ck:
                    raise SystemExit("대조 리뷰를 적기 전에 ac_check 를 먼저 적는다 — 리뷰가 어느 수용조건을 봤는지 묶을 기준이 없다")
                if a.head_commit != ck.get("head_commit"):
                    raise SystemExit(f"대조 리뷰의 --head-commit {a.head_commit} 가 가장 최근 ac_check 의 head({ck.get('head_commit')})와 "
                                     "다르다 — 리뷰는 방금 대조한 커밋의 스펙·테스트를 본 것이어야 한다")
                if e.get("artifact_digest") and e["artifact_digest"] != ck.get("artifact_digest"):
                    raise SystemExit("대조 리뷰의 --artifact-digest 가 가장 최근 ac_check 와 다르다 — 지문은 손으로 주지 않는다"
                                     "(빼면 최근 대조의 지문을 적는다)")
                e["artifact_digest"] = ck.get("artifact_digest")
                if ck.get("tests_digest"):            # AC_TRACE 주석 ④: 리뷰가 본 시험 = 방금 대조한 커밋의 태그 단 시험·도우미
                    e["tests_digest"] = ck["tests_digest"]
            if a.red_proven:
                e["red_proven"] = True
            if a.theme:
                e["theme"] = a.theme.strip()
            if a.redesign:
                e["redesign"] = True
            carried = None
            # R3 downstream 무효화 — 새 head(코드변경) 일 때만(같은 head 재기록은 유지, M8).
            #   status 뿐 아니라 수렴 메타(streak·round·counts·P6 skip)도 폐기 — 옛 head 수렴 재사용 차단.
            #   «앞 head» 는 가장 최근 GREEN 게이트다(latest_green_gate 주석).
            if a.kind == "gate" and a.phase == "P2" and a.result == "GREEN" and a.triage_fix:
                # VERIFY_RULE 주석 — 마무리 정리에서 고친 코드는 게이트만 다시 초록으로 만든다(마무리 정리 규칙). R3 를 타지 않고, 검증-수정 반복(loops)도 세지 않는다.
                #   P3~P5 리뷰를 새 head 로 옮겨 적고(triage_from), 고친 항목을 봉인한다(triage_seals).
                prev = latest_green_gate(r, "P2")
                prev_head = prev.get("head_commit") if prev else None
                paths = changed_paths(prev_head, a.head_commit) if isinstance(prev_head, str) and prev_head else None
                why = triage_fix_problem(r, t_, prev_head, a.head_commit, paths)
                if why:
                    raise SystemExit(f"--triage-fix 거부: {why}")
                items = triage_unsealed(r)
                e["triage_fix"] = True
                r.setdefault("evidence", []).append(e)
                for dp in ("P3", "P4", "P5"):
                    if pstat(r, dp) == "skip":
                        continue
                    cp = {k: v for k, v in latest_review(r, dp).items()
                          if k not in ("carried_from", "carry_paths", "carried_at", "triage_from")}
                    cp.update(head_commit=a.head_commit, triage_from=prev_head, quorum_rev=REVIEW_QUORUM_REV)
                    r["evidence"].append(cp)
                r.setdefault("triage_seals", []).append({"from_head": prev_head, "to_head": a.head_commit, "paths": sorted(paths),
                                                         "items": items, "triage_n": _len(r.get("triage")), "at": _now()})
                notes.append(f"마무리 정리 봉인: {prev_head} → {a.head_commit} · 고친 항목 {', '.join(items)} · 바뀐 파일 {len(paths)}개 "
                             "(P3~P6 통과를 되돌리지 않았다 — 리뷰를 새 head 로 옮겨 적었다)")
                return
            if a.kind == "gate" and a.phase == "P2" and a.result == "GREEN":
                prev = latest_green_gate(r, "P2")
                if not (prev and prev.get("head_commit") == a.head_commit):
                    prev_head = prev.get("head_commit") if prev else None
                    if a.carry_p3:                                # NON_RENDER_PATTERNS 주석 — 출처 리뷰를 새 head 로 옮겨 적는다
                        paths = changed_paths(prev_head, a.head_commit) if isinstance(prev_head, str) and prev_head else None
                        why = p3_carry_problem(r, t_, prev_head, a.head_commit, paths)
                        if why:                                   # 못 이어받으면 평소처럼 되돌린다 — 다시 보는 쪽은 언제나 안전하다
                            notes.append(f"P3 이어받지 않음 — {why}. 새 head 에서 P3 를 다시 본다")
                        else:
                            carried = {k: v for k, v in latest_review(r, "P3").items()
                                       if k not in ("carried_from", "carry_paths", "carried_at")}
                            carried.update(head_commit=a.head_commit, carried_from=prev_head, carry_paths=sorted(paths),
                                           carried_at=_now(), quorum_rev=REVIEW_QUORUM_REV)
                            notes.append(f"P3 이어받음: {prev_head} → {a.head_commit} (바뀐 파일 {len(paths)}개가 전부 화면과 "
                                         "무관한 경로 — P4·P5 는 새 head 에서 다시 돈다)")
                    if isinstance(prev_head, str) and prev_head and verification_started(r, prev_head):
                        if r.get("loops") is not None and not isinstance(r.get("loops"), dict):
                            raise SystemExit("loops 가 dict 가 아니다 — 원장을 손으로 고쳤나 확인한다(I-LOOP)")
                        lp = r.setdefault("loops", {})          # LOOP_LIMIT 주석 — R3 와 달리 지우지 않는다
                        lp["verify"] = (_nnint(lp.get("verify")) or 0) + 1
                        lp.setdefault("acked", 0)
                        lp.setdefault("log", []).append({"at": _now(), "from": prev_head, "to": a.head_commit})
                    closed = {dp: policy_converged(r, dp) for dp in ("P3", "P4", "P5")} if policy_on(r) else {}
                    ph = r.setdefault("phases", {})
                    for dp in ["P3", "P4", "P5"]:                 # P3 skip(visual_exempt)=트랙속성이라 status 는 pass 만 되돌림
                        if dp == "P3" and carried is not None:    # 이어받는다 — status·clean_streak·round 그대로(검증 정책 라운드도)
                            continue
                        node = ph.setdefault(dp, {})
                        if closed.get(dp):                        # VERIFY_RULE 주석 — 마친 검증은 닫고 새 head 에서 1라운드부터.
                            node["round_from"] = _len(r.get("cycles"))   # 도는 중인 검증은 고친 뒤에도 라운드를 이어 센다
                        if node.get("status") == "pass":
                            node["status"] = "unknown"
                        node.pop("clean_streak", None)
                        node.pop("round", None)
                        if dp == "P4":                            # P4 사이클 브레이크도 새 루프부터 센다(p4_rounds)
                            node["cycle_from"] = _len(r.get("cycles"))
                    p6 = ph.setdefault("P6", {})
                    if p6.get("status") in ("pass", "skip"):      # P6 derived-skip 은 counts 의존 → 무효
                        p6["status"] = "unknown"
                    p6.pop("skip_reason", None)
                    p6.pop("round", None)
                    r.setdefault("counts", {}).update(open_gaps=None, needs_sim=None)
            r.setdefault("evidence", []).append(e)
            if carried is not None:                               # 게이트 뒤에 둔다 — 최신 P3 리뷰가 새 head 를 가리킨다(R3)
                r["evidence"].append(carried)
        notes = []
        rc_ = _apply(f)
        if rc_ == 0:                                              # 저장된 뒤에만 알린다 — 거부된 뮤테이션을 이어받은 것처럼 보이지 않게
            for n_ in notes:
                print(n_)
        return rc_
    if c == "ack-loops":
        def f(s):
            r = _find_rev(_find_track(s, a.track), a.rev)
            v, _ack = verify_loops(r)
            if v == 0:
                raise SystemExit("검증-수정 반복 기록이 없다 — 확인할 것이 없다")
            if not loops_over(r):
                raise SystemExit(f"반복 브레이크가 걸리지 않았다(반복 {v - _ack}회 · 상한 {LOOP_LIMIT}) — 사람 확인은 STOP 에서만 적는다")
            if not (a.by.strip() and a.reason.strip()):
                raise SystemExit("--by 와 --reason 은 비지 않아야 한다(누가 무엇을 정했나)")
            lp = r.setdefault("loops", {})
            lp["acked"] = v
            lp.setdefault("acks", []).append({"by": a.by, "at": _now(), "reason": a.reason, "verify": v})
        return _apply(f)
    if c == "add-cycle":
        panel = panel_fields(a)
        if panel:
            a.verifier_count = panel["verifier_count"]
        themes = [x.strip() for x in (a.root_themes or [])]
        if not all(_theme_ok(x) for x in (a.root_themes or [])):
            raise SystemExit("--root-theme 는 60자 이하의 비지 않은 이름이어야 한다(| 와 줄바꿈은 못 쓴다)")
        sev = {k: getattr(a, k) for k in CYCLE_SEVERITIES}
        missing = [f"--{k}" for k, v in sev.items() if v is None]
        if len(missing) == len(CYCLE_SEVERITIES):
            # 옛 형태 — 표지 없는 옛 리비전에서만 받는다(CYCLE_METRICS_REV 주석). 지표에는 안 잡히지만
            #   P4 브레이크는 센다 — 그래서 이 판이 적었다는 표시(logged_at)를 붙인다(p4_rounds 주석).
            def f_old(s):
                r = _find_rev(_find_track(s, a.track), a.rev)
                if a.verifier_count is not None or a.gaps is not None:
                    raise SystemExit("--verifier-count·--gaps 는 검증 정책 리비전의 P3·P4·P5 라운드에만 쓴다(옛 리비전은 받지 않는다)")
                if r.get("metrics_rev") is not None:
                    raise SystemExit("이 리비전은 사이클 심각도를 필수로 받는 새 리비전이다 — "
                                     "--high --medium --low 를 준다(없으면 0)")
                print("경고: 심각도 없이 옛 형식으로 적는다 — P4 브레이크는 이 사이클도 세지만 지표(dlp metrics)에는 "
                      "안 잡힌다. --high --medium --low 를 주면 심각도와 시각이 함께 남는다")
                cy = r.setdefault("cycles", [])
                cy.append({"n": len(cy) + 1, "phase": a.phase, "found": a.found if a.found is not None else 0,
                           "resolved": a.resolved, "remaining": a.remaining, "note": a.note,
                           "logged_at": _now(), **({"themes": themes} if themes else {})})
            return _apply(f_old)
        if missing:
            raise SystemExit(f"add-cycle 은 심각도별 개수 셋을 함께 준다({' '.join(missing)} 빠짐) — "
                             "이 사이클에 나온 발견을 HIGH·MEDIUM·LOW 로 센다(없으면 0)")
        if any(v < 0 for v in sev.values()):
            raise SystemExit("심각도 개수는 0 이상이어야 한다")
        found = sum(sev.values()) if a.found is None else a.found
        if found != sum(sev.values()):
            raise SystemExit(f"--found {a.found} 가 심각도 합 {sum(sev.values())} 과 다르다 — "
                             "found 는 이 사이클에 나온 발견 수다(생략하면 합으로 적는다)")

        def f(s):
            r = _find_rev(_find_track(s, a.track), a.rev)
            extra = {}
            if a.verifier_count is not None or a.gaps is not None:
                if not (policy_on(r) and a.phase in REVIEW_PHASES):
                    raise SystemExit("--verifier-count·--gaps 는 검증 정책 리비전의 P3·P4·P5 라운드에만 쓴다(옛 리비전은 받지 않는다)")
            if policy_on(r) and a.phase in REVIEW_PHASES:      # VERIFY_RULE 주석 — 라운드 한 건을 적는다
                q = review_min_of(r)
                if a.verifier_count is None or a.verifier_count < q:
                    raise SystemExit(f"검증 정책 리비전의 {a.phase} 라운드는 격리 검증자 --verifier-count≥{q} 를 함께 적는다"
                                     "(라운드마다 정족수)")
                if a.gaps is not None and (a.phase != "P5" or a.gaps < 0 or a.gaps > sev["medium"] + sev["low"]):
                    raise SystemExit("--gaps 는 P5 라운드에만 쓰고, 그 라운드의 MED·LOW 합 이하 정수다(확정 GAP 수)")
                done_n = len(policy_rounds(r, a.phase))
                if policy_converged(r, a.phase):
                    raise SystemExit(f"{a.phase} 검증은 {done_n}라운드에서 마쳤다 — 같은 검증에 라운드를 더 열지 않는다. 코드를 "
                                     "바꿨으면 새 head 의 P2 게이트를 먼저 적는다(그 자리부터 새 검증이다)")
                if done_n + 1 > POLICY_MAX_ROUND:
                    raise SystemExit(f"{a.phase} 는 {POLICY_MAX_ROUND}라운드가 끝이다 — 더 열지 않고 사용자에게 보고한다")
                if done_n + 1 == POLICY_MAX_ROUND and analysis_for(r, a.phase) is None:
                    raise SystemExit(f"{a.phase} 4라운드는 3라운드 HIGH 의 원인 분석을 `dlp ack-analysis` 로 적은 뒤에 연다")
                extra.update(panel, verifier_count=a.verifier_count)
                if a.gaps is not None:
                    extra["gaps"] = a.gaps
            cy = r.setdefault("cycles", [])
            cy.append({"n": len(cy) + 1, "phase": a.phase, "found": found, "resolved": a.resolved,
                       "remaining": a.remaining, **sev, "at": _now(), "note": a.note,
                       **({"themes": themes} if themes else {}), **extra})
        return _apply(f)
    if c == "ack-analysis":
        if not (a.by.strip() and a.cause.strip()):
            raise SystemExit("--by 와 --cause 는 비지 않아야 한다(누가 · 어떤 원인을 파일:라인으로 밝혔나)")
        why_c = _cause_text_problem(a.cause) or _cause_file_problem(a.cause)
        if why_c:
            raise SystemExit(f"--cause 에 «왜 같은 오류가 계속 나는가» 를 {MIN_ANALYSIS_CAUSE}자 이상, 레포에 있는 파일:라인 근거와 "
                             f"함께 적는다 — {why_c}")
        conflict = a.policy_conflict == "yes"
        if conflict and not (a.block or "").strip():
            raise SystemExit("정책 충돌이면 먼저 `dlp add-block` 으로 사용자에게 묻고, 답(`resolve-block`)을 받은 뒤 "
                             "--block <id> 로 그 결정을 가리켜 적는다")
        if not conflict and a.block is not None:
            raise SystemExit("--block 은 --policy-conflict yes 일 때만 쓴다")

        def f(s):
            r = _find_rev(_find_track(s, a.track), a.rev)
            if not policy_on(r):
                raise SystemExit("ack-analysis 는 검증 정책 리비전에만 쓴다(옛 리비전은 round>3 STOP 을 사람에게 올린다)")
            rs = policy_rounds(r, a.phase)
            if len(rs) != POLICY_ANALYSIS_ROUND or policy_converged(r, a.phase):
                raise SystemExit(f"{a.phase} 는 3라운드에 HIGH 가 남은 상태가 아니다(지금 {len(rs)}라운드) — 원인 분석은 그 STOP 에서만 적는다")
            if analysis_for(r, a.phase) is not None:
                raise SystemExit(f"{a.phase} 의 이 검증에는 원인 분석이 이미 있다")
            if conflict:
                b = next((x for x in _dicts(r.get("blocks")) if x.get("id") == a.block.strip()), None)
                if b is None or b.get("status") != "resolved":
                    raise SystemExit(f"⛔BLOCK '{a.block}' 이 없거나 아직 사용자 답을 받지 않았다(resolve-block 먼저)")
                ca = _nnint(b.get("cycles_at"))
                if ca is None or ca <= rs[POLICY_ANALYSIS_ROUND - 1][0]:
                    raise SystemExit(f"⛔BLOCK '{a.block}' 은 {a.phase} 3라운드(HIGH)를 적은 뒤에 세운 블록이 아니다 — 그 라운드의 정책 충돌을 "
                                     "add-block 으로 새로 묻는다")
                if any(x.get("block") == a.block.strip() for x in _dicts(r.get("analyses"))):
                    raise SystemExit(f"⛔BLOCK '{a.block}' 은 이미 다른 원인 분석이 가리킨다 — 분석마다 그 충돌을 따로 묻는다")
            rec = {"phase": a.phase, "seq_from": round_from(r, a.phase), "cycles_at": _len(r.get("cycles")),
                   "by": a.by.strip(), "at": _now(), "cause": a.cause.strip(), "policy_conflict": conflict}
            if conflict:
                rec["block"] = a.block.strip()
            r.setdefault("analyses", []).append(rec)
        return _apply(f)
    if c == "add-triage":
        for o_, v_ in (("--desc", a.desc), ("--fix", a.fix)):
            if not _nonempty_str(v_):
                raise SystemExit(f"add-triage {o_} 는 비지 않아야 한다(상세 내용 · 고치는 방법)")
        must = triage_must_fix(a.impact, a.difficulty, a.time)
        if must is not False and a.status == "reported":
            raise SystemExit(f"고쳐야 하는 항목이다(규칙 {TRIAGE_FIX_RULE} — 영향 {a.impact}·난이도 {a.difficulty}·시간 {a.time}) — "
                             "reported 로 남길 수 없다. 고친 뒤 --status fixed --ref <커밋 sha 나 시험 경로> 로 적는다")
        if must is False and a.status == "fixed":
            raise SystemExit(f"고칠 항목이 아니다(규칙 {TRIAGE_FIX_RULE} — 영향 {a.impact}·난이도 {a.difficulty}·시간 {a.time}, 종합 LOW 아님) — "
                             "남은 것은 --status reported 로 보고서에 싣는다(종합 LOW 인 항목은 모두 고치고, 나머지는 보고서에 남긴다)")
        if a.status == "reported" and a.ref is not None:
            raise SystemExit("reported 는 --ref 를 받지 않는다 — 고치지 않고 보고서에 남기는 항목이다")
        if a.status == "fixed" and not _ref_ok(a.ref):
            raise SystemExit(f"fixed 는 --ref 가 필요하다 — 고친 커밋 sha(git 이 아는 것)나 레포 상대 시험 경로(있는 파일). 받은 값: {a.ref!r}")

        def f(s):
            r = _find_rev(_find_track(s, a.track), a.rev)
            if not policy_on(r):
                raise SystemExit("add-triage 는 검증 정책 리비전에만 쓴다 — 옛 리비전의 MED·LOW 는 `add-deferred --reason followup`")
            nd = triage_need(r, a.phase)
            if nd is None:
                raise SystemExit(f"{a.phase} 검증을 아직 마치지 않았다 — 마무리 정리는 검증을 마친 뒤에 적는다({close_text(r)})")
            last, med, low, total = nd
            items = triage_items(r, a.phase, last.get("n"))
            same = sum(1 for x in items if x.get("severity") == a.severity)
            cap = med if a.severity == "medium" else low
            if same + 1 > cap or len(items) + 1 > total:
                raise SystemExit(f"{a.phase} 마지막 라운드(사이클 {last.get('n')})의 MED {med}·LOW {low}"
                                 + (f"(확정 GAP {med + low - total} 제외)" if med + low != total else "")
                                 + f" 만큼 이미 적었다({len(items)}건) — 개수는 그 라운드 기록과 같아야 한다")
            rec = {"id": f"T{_len(r.get('triage')) + 1}", "phase": a.phase, "cycle": last.get("n"), "severity": a.severity,
                   "desc": a.desc.strip(),
                   "fix": a.fix.strip(), "impact": a.impact, "difficulty": a.difficulty, "time": a.time,
                   "status": a.status, "rule": TRIAGE_FIX_RULE, "must_fix": bool(must), "at": _now()}
            if a.ref is not None:
                rec["ref"] = a.ref.strip()
            r.setdefault("triage", []).append(rec)
        return _apply(f)
    if c == "set-track-status":
        def f(s):
            t = _find_track(s, a.track)
            if a.status == "done" and not completion_predicate(rev_of(t), t):
                raise SystemExit("완료 술어 미충족 — done 불가")
            t["status"] = a.status
            if a.status == "active":
                bn = track_branch(t)
                if bn in s.get("branches", {}):
                    s["branches"][bn]["needs_human"] = None
        return _apply(f)
    if c == "mark-track-done":
        def f(s):
            t = _find_track(s, a.track)
            if not completion_predicate(rev_of(t), t):
                raise SystemExit("완료 술어 미충족 — done 불가")
            t["status"] = "done"
        return _apply(f)
    if c == "add-track":
        def f(s):
            if any(t.get("id") == a.id for t in s.get("tracks", [])):
                raise SystemExit(f"track '{a.id}' 이미 존재")
            s.setdefault("tracks", []).append({
                "id": a.id, "feature": a.feature, "title": a.title, "branch": a.branch,
                "parent_track": a.parent, "status": "parked", "visual_exempt": False, "current_rev": a.rev,
                "revisions": [{"rev": a.rev, "exec": {"branch": a.branch}, "approved": {"logic": False, "ui": False},
                               "lane_required": True,   # 새 리비전 표지 — approve 전에 set-lane 필요(V11)
                               "metrics_rev": CYCLE_METRICS_REV,   # 사이클 심각도 필수(CYCLE_METRICS_REV 주석)
                               "verify_rule": VERIFY_RULE,     # 검증 정책 표지(VERIFY_RULE 주석)
                               "close_rule": CLOSE_RULE,       # 1라운드 종료 표지(CLOSE_RULE 주석)
                               "ac_trace": AC_TRACE,           # 수용조건 대조 표지(AC_TRACE 주석)
                               "phases": {"P1": {"logic": {"status": "unknown"}, "ui": {"status": "unknown"}},
                                          "P2": {"logic": {"status": "unknown"}, "ui": {"status": "unknown"}},
                                          "P3": {"status": "unknown"}, "P4": {"status": "unknown"},
                                          "P5": {"status": "unknown"}, "P6": {"status": "unknown"}},
                               "counts": {"open_gaps": None, "needs_sim": None},
                               "blocks": [], "awaiting": [], "deferred": [], "evidence": [], "cycles": []}]})
            _ensure_branch(s, a.branch)   # 트랙의 브랜치를 release 기본값과 함께 등록
        return _apply(f)
    if c == "set-release":
        def f(s):
            b = _ensure_branch(s, a.branch); b["release"]["status"] = a.status
            if a.pr is not None:
                b["release"]["pr"] = a.pr
        return _apply(f)
    if c == "set-sim":
        def f(s):
            sm = _ensure_branch(s, a.branch).setdefault("sim", {})
            sm["udid"] = a.udid
            if a.device:
                sm["device"] = a.device
        return _apply(f)
    if c == "set-head":
        def f(s):
            r = _find_rev(_find_track(s, a.track), a.rev); r.setdefault("exec", {})["head_commit"] = a.head_commit
        return _apply(f)
    if c == "capture-head":
        if subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout.strip():
            raise SystemExit("워킹트리 dirty — 커밋 후 capture-head, 또는 set-head escape hatch 사용")
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        if not head:
            raise SystemExit("git rev-parse HEAD 실패")
        print(f"capture-head → {head}")
        return _apply(lambda s: _find_rev(_find_track(s, a.track), a.rev).setdefault("exec", {}).__setitem__("head_commit", head))
    if c == "add-unknown":
        return _apply(lambda s: _find_rev(_find_track(s, a.track), a.rev).setdefault("approved", {}).setdefault("unknowns", []).append(
            {"desc": a.desc, "shakes_state": bool(a.shakes_state), "resolution": "pending"}))
    if c == "resolve-unknown":
        def f(s):
            r = _find_rev(_find_track(s, a.track), a.rev)
            for u in _dicts(_d(r.get("approved")).get("unknowns")):
                if u.get("desc") == a.desc:
                    u["resolution"] = a.resolution
                    return
            raise SystemExit(f"unknown '{a.desc}' 없음")
        return _apply(f)
    if c == "add-block":
        def f(s):
            r = _find_rev(_find_track(s, a.track), a.rev)
            rec = {"id": a.id, "user_literal": a.user_literal, "status": "open", "actor": a.actor}
            if policy_on(r):                     # 검증 정책 리비전 — 3라운드 원인 분석의 정책 충돌 ⛔ 가 그 라운드 뒤에 섰는지 가린다
                rec["cycles_at"] = _len(r.get("cycles"))
            r.setdefault("blocks", []).append(rec)
        return _apply(f)
    if c == "resolve-block":
        def f(s):
            r = _find_rev(_find_track(s, a.track), a.rev)
            for b in r.get("blocks", []):
                if b.get("id") == a.id:
                    b.update(status="resolved", resolution=a.resolution, actor=a.actor)
                    return
            raise SystemExit(f"block '{a.id}' 없음")
        return _apply(f)
    if c == "add-await":
        return _apply(lambda s: _find_rev(_find_track(s, a.track), a.rev).setdefault("awaiting", []).append(
            {"desc": a.desc, "party": a.party}))
    if c == "resolve-await":
        def f(s):
            r = _find_rev(_find_track(s, a.track), a.rev)
            r["awaiting"] = [w for w in r.get("awaiting", []) if w.get("desc") != a.desc]
        return _apply(f)
    if c == "add-deferred":
        return _apply(lambda s: _find_rev(_find_track(s, a.track), a.rev).setdefault("deferred", []).append(
            {"desc": a.desc, "reason": a.reason, "gate": a.gate, "status": "deferred"}))
    if c == "add-handoff":
        return _apply(lambda s: _find_rev(_find_track(s, a.track), a.rev).setdefault("handoffs", []).append(
            {"from_ctx": a.from_ctx, "to_ctx": a.to_ctx, "at": a.at, "reason": a.reason}))
    if c == "add-cross-cutting":
        return _apply(lambda s: s.setdefault("cross_cutting", []).append(
            {"id": a.id, "title": a.title, "status": "open", "evidence": [], "carry_items": [], "deferred": []}))
    if c == "close-cross-cutting":
        def f(s):
            for xc in s.get("cross_cutting", []):
                if xc.get("id") == a.id:
                    xc["status"] = "closed"; xc["closed_at"] = a.at
                    return
            raise SystemExit(f"cross_cutting '{a.id}' 없음")
        return _apply(f)
    if c == "set-lane":
        def f(s):
            t = _find_track(s, a.track); r = _find_rev(t, a.rev)
            prev = lane_of(r)
            if a.path == "short":
                if not a.recommended:
                    raise SystemExit("짧은 경로는 --recommended full|short 필수(사람이 고를 때 띄운 추천안 기록)")
                p2 = p2_started_traces(r)
                if p2:                                  # 이미 짧은 경로여도 P2 뒤 재기록은 I-L4 가 막으므로 여기서도 막는다
                    raise SystemExit(f"전체→짧은 거부: P2 가 이미 시작됐다({', '.join(p2)}) — 경로는 스펙을 쓸 때(P2 전) 고른다")
                tr = downstream_traces(r)
                if tr:
                    raise SystemExit(f"전체→짧은 거부: P3 이후 흔적({', '.join(tr)}) — 이미 돈 검증의 발견을 경로 변경으로 덮지 못한다")
            if a.path == "full" and prev == "short":
                if not a.reason:
                    raise SystemExit("짧은→전체 되돌리기는 --reason 필수(예: P2 중 범위가 커짐)")
                if t.get("status") == "done":
                    raise SystemExit("done 트랙은 먼저 `set-track-status <t> active` 후 되돌린다")
            rec = {"path": a.path, "by": a.by, "at": a.at}
            for k in ("recommended", "reason", "page"):
                if getattr(a, k):
                    rec[k] = getattr(a, k)
            if r.get("lane") is not None:
                rec["from"] = prev
            r["lane"] = rec
            r.setdefault("evidence", []).append({"kind": "lane", "actor": a.by,
                                                 **{k: v for k, v in rec.items() if k != "by"}})
        return _apply(f)
    if c == "set-review-min":                   # REVIEW_MIN_FLOOR 주석 — 사람이 정한 리비전 정족수를 적는다
        if not re.fullmatch(r"-?[0-9]+", (a.n or "").strip()):
            raise SystemExit(f"set-review-min 의 정족수 '{a.n}' 은 정수여야 한다({REVIEW_MIN_FLOOR}..{REVIEW_MIN})")
        n = int(a.n.strip())
        if not (REVIEW_MIN_FLOOR <= n <= REVIEW_MIN):
            raise SystemExit(f"set-review-min 은 정족수 {REVIEW_MIN_FLOOR}..{REVIEW_MIN} 만 받는다(받은 값 {n}) — "
                             f"{REVIEW_MIN_FLOOR}명 아래는 다수결이 아니고, 기본({REVIEW_MIN})보다 높이는 것은 REVIEW_MIN 을 바꿀 일이다")
        miss = [o for o, v in (("--by", a.by), ("--at", a.at), ("--reason", a.reason)) if not _nonempty_str(v)]
        if miss:
            raise SystemExit(f"set-review-min 은 {' · '.join(miss)} 가 필요하다(사람 결정 기록 — 누가·언제·사유)")
        if a.page is not None and not _nonempty_str(a.page):
            raise SystemExit("set-review-min --page 는 비지 않은 결정 페이지 주소여야 한다")

        def f(s):
            r = _find_rev(_find_track(s, a.track), a.rev)
            rec = {"by": a.by.strip(), "at": a.at.strip(), "reason": a.reason.strip()}
            if a.page is not None:
                rec["page"] = a.page.strip()
            if "review_min" in r:
                rec["from"] = r["review_min"]
            r["review_min"] = n
            r["review_min_set"] = rec
        return _apply(f)
    if c == "set-close-rule":                   # CLOSE_RULE 주석 — 도는 검증 정책 리비전에 1라운드 종료 표지를 붙인다
        miss = [o for o, v in (("--by", a.by), ("--at", a.at), ("--reason", a.reason)) if not _nonempty_str(v)]
        if miss:
            raise SystemExit(f"set-close-rule 은 {' · '.join(miss)} 가 필요하다(사람 결정 기록 — 누가·언제·사유)")
        if a.page is not None and not _nonempty_str(a.page):
            raise SystemExit("set-close-rule --page 는 비지 않은 결정 페이지 주소여야 한다")

        def f(s):
            r = _find_rev(_find_track(s, a.track), a.rev)
            if not policy_on(r):
                raise SystemExit("set-close-rule 은 검증 정책 리비전(verify_rule)에만 쓴다 — 옛 리비전의 종료 규칙은 그대로다")
            if close_rule_on(r):
                raise SystemExit("이미 1라운드 종료 표지가 있다")
            rec = {"by": a.by.strip(), "at": a.at.strip(), "reason": a.reason.strip()}
            if a.page is not None:
                rec["page"] = a.page.strip()
            r["close_rule"] = CLOSE_RULE
            r["close_rule_set"] = rec
        return _apply(f)
    if c == "set-needs-human":
        return _apply(lambda s: _ensure_branch(s, a.branch).__setitem__("needs_human", a.msg))
    if c == "clear-needs-human":
        return _apply(lambda s: _ensure_branch(s, a.branch).__setitem__("needs_human", None))
    return 2


# ── CLI end-to-end (실제 커맨드 경로 — 함수-only selftest 가 놓친 mutation 버그 잡음) ──
def clitest():
    import tempfile
    fails = []
    seed = {"schema_version": 1, "branches": {"b": {"release": {"status": "pending"}, "sim": {"udid": "U"}}},
            "tracks": [{"id": "t/x", "feature": "x", "title": "x", "branch": "b", "parent_track": None,
                        "status": "active", "visual_exempt": False, "current_rev": "v1",
                        "revisions": [{"rev": "v1", "exec": {"branch": "b"}, "approved": {"logic": False, "ui": False},
                                       "phases": {"P1": {"logic": {"status": "unknown"}, "ui": {"status": "unknown"}},
                                                  "P2": {"logic": {"status": "unknown"}, "ui": {"status": "unknown"}},
                                                  "P3": {"status": "unknown"}, "P4": {"status": "unknown"},
                                                  "P5": {"status": "unknown"}, "P6": {"status": "unknown"}},
                                       "counts": {"open_gaps": None, "needs_sim": None},
                                       "blocks": [], "awaiting": [], "deferred": [], "evidence": [], "cycles": []}]}],
            "cross_cutting": []}
    with tempfile.TemporaryDirectory() as d:
        sp, stp = Path(d) / "state.json", Path(d) / "status.md"
        sp.write_text(json.dumps(seed, ensure_ascii=False), encoding="utf-8")
        # DLP_ROOT 도 임시 디렉터리로 못박는다 — 자식이 실제 레포의 .dlp/config.json 까지 거슬러 올라가면
        #   시험 결과가 실행 위치(레이아웃 설정)에 따라 달라진다. 아래 다른 CLI 시험도 같다.
        env = {**os.environ, "DLP_ROOT": d, "DLP_STATE": str(sp), "DLP_STATUS": str(stp)}

        # 옛 규칙을 보는 시험 트랙 — add-track 이 붙인 검증 정책 표지를 떼어 이 판 전에 만든 리비전을 흉내 낸다
        #   (VERIFY_RULE 주석). 표지 리비전의 규칙은 _clitest_policy 가 따로 본다.
        legacy_ids = {"cy/x", "p4/x", "p4/y", "p4/z", "p4/o"}

        def run(*args):
            r = subprocess.run([sys.executable, str(Path(__file__)), *args], env=env, capture_output=True, text=True)
            if r.returncode == 0 and args[:1] == ("add-track",) and len(args) > 1:
                # 수용조건 대조 표지는 모든 시험 트랙에서 뗀다 — 이 시험들은 그 표지 전의 P2 흐름을 본다. 표지 흐름은
                #   _clitest_ac 가 따로 본다(AC_TRACE 주석).
                st0 = json.loads(sp.read_text(encoding="utf-8"))
                for t0 in st0["tracks"]:
                    if t0["id"] == args[1]:
                        t0["revisions"][0].pop("ac_trace", None)
                        if args[1] in legacy_ids:
                            t0["revisions"][0].pop("verify_rule", None)
                            t0["revisions"][0].pop("close_rule", None)        # 표지 없는 리비전에 남으면 I1-type
                sp.write_text(json.dumps(st0, ensure_ascii=False, indent=2), encoding="utf-8")
            return r.returncode, (r.stdout + r.stderr)
        seq = [
            ["set-phase", "t/x", "v1", "P1", "pass", "--side", "logic"],
            ["set-phase", "t/x", "v1", "P1", "pass", "--side", "ui"],
            ["approve", "t/x", "v1", "--logic", "--ui", "--at", "2026-07", "--rois-digest", "d"],
            ["add-evidence", "t/x", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", "H"],
            ["set-phase", "t/x", "v1", "P2", "pass", "--side", "logic"],
            ["set-phase", "t/x", "v1", "P2", "pass", "--side", "ui"],
            ["add-evidence", "t/x", "v1", "review", "--phase", "P3", "--verifier-count", "3", "--verdict", "SOUND", "--head-commit", "H"],
            ["set-phase", "t/x", "v1", "P3", "pass", "--clean-streak", "2"],
            ["add-evidence", "t/x", "v1", "review", "--phase", "P4", "--verifier-count", "3", "--verdict", "SOUND", "--head-commit", "H"],
            ["set-phase", "t/x", "v1", "P4", "pass"],
            ["add-evidence", "t/x", "v1", "review", "--phase", "P5", "--verifier-count", "3", "--verdict", "SOUND", "--head-commit", "H"],
            ["set-phase", "t/x", "v1", "P5", "pass", "--clean-streak", "2"],
            ["set-counts", "t/x", "v1", "--open-gaps", "0", "--needs-sim", "0"],
            ["set-phase", "t/x", "v1", "P6", "skip", "--skip-reason", "derived"],
            ["set-head", "t/x", "v1", "H"],
        ]
        ok = True
        for args in seq:
            rc, out = run(*args)
            if rc != 0:
                fails.append(f"CLI 단계 실패: {' '.join(args)} → {out.strip()[:140]}")
                ok = False
                break
        if ok:
            rc, out = run("route")
            if "DONE" not in out:
                fails.append(f"CLI e2e route 가 DONE 아님: {out.strip()[:200]}")
            rc, out = run("mark-track-done", "t/x")
            if rc != 0:
                fails.append(f"CLI mark-track-done 실패: {out.strip()[:140]}")
            rc, out = run("validate")
            if "VALIDATE OK" not in out:
                fails.append(f"CLI 완료 후 validate 실패: {out.strip()[:140]}")
            # 새 head(코드변경) → 수렴 메타 폐기(옛 head 재사용 차단, R3)
            run("set-track-status", "t/x", "active")
            run("add-evidence", "t/x", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", "H2")
            rc, out = run("route")
            rev2 = json.loads(sp.read_text(encoding="utf-8"))["tracks"][0]["revisions"][0]
            if "DONE" in out or rev2["counts"]["open_gaps"] is not None or "clean_streak" in rev2["phases"].get("P5", {}):
                fails.append(f"CLI: 새 head 후 수렴 메타 stale 재사용 (route={out.strip()[:60]} counts={rev2['counts']})")
        # 음성: 정족수 미달 review 는 거부돼야
        rc, out = run("add-evidence", "t/x", "v1", "review", "--phase", "P3", "--verdict", "SOUND", "--head-commit", "H")
        if rc == 0:
            fails.append("CLI: 정족수 없는 review 가 통과됨(거부돼야)")
        # Codex 표 하나로는 정족수가 안 찬다 — 거부 이유까지 본다. validate(I-EV)도 같은
        #   리뷰를 막으므로, 명령의 사전 검사 문구(«물었다는 기록일 뿐»)로 봐야 그 검사를 지웠을 때 빨개진다.
        def _reviews():
            rv = json.loads(sp.read_text(encoding="utf-8"))["tracks"][0]["revisions"][0].get("evidence", [])
            return [e for e in rv if e.get("kind") == "review"]
        n_rv = len(_reviews())
        rc, out = run("add-evidence", "t/x", "v1", "review", "--phase", "P3", "--codex", "--verdict", "SOUND",
                      "--head-commit", "H")
        if rc == 0 or "물었다는 기록일 뿐" not in out or len(_reviews()) != n_rv:
            fails.append(f"CLI: Codex 단독 review 가 그 이유로 거부되지 않음: rc={rc} {out.strip()[-120:]}")
        rc, out = run("add-evidence", "t/x", "v1", "review", "--phase", "P3", "--codex", "--verifier-count", "3",
                      "--verdict", "SOUND", "--head-commit", "H")
        last = _reviews()[-1] if _reviews() else {}
        if rc != 0 or last.get("codex") is not True or last.get("quorum_rev") != REVIEW_QUORUM_REV \
                or last.get("verifier_count") != 3:
            fails.append(f"CLI: 격리 3 + Codex 기록 review 가 표지와 함께 안 남음: rc={rc} {last}")
        fails += _clitest_review_min(run, sp, _reviews)
        # 사이클 측정 필드: 새 리비전(add-track 이 표지를 붙인다)은 심각도를 필수로 받고,
        #   옛 리비전(표지 없음 — 이 시드의 t/x)은 옛 형태를 경고와 함께 받는다.
        def _cycles(tid="t/x"):
            st_ = json.loads(sp.read_text(encoding="utf-8"))
            return next(t for t in st_["tracks"] if t["id"] == tid)["revisions"][0].get("cycles", [])
        n_old = len(_cycles())
        rc, out = run("add-cycle", "t/x", "v1", "--phase", "P4", "--found", "2", "--resolved", "1",
                      "--remaining", "1", "--note", "옛 형태")
        oc = _cycles()[-1] if len(_cycles()) > n_old else {}
        if rc != 0 or "경고" not in out or "at" in oc or oc.get("found") != 2:
            fails.append(f"CLI: 옛 리비전의 옛 형태 add-cycle 을 경고와 함께 받지 않음: rc={rc} {oc} {out.strip()[-120:]}")
        if not _is_ts(oc.get("logged_at")):
            fails.append(f"CLI: 옛 형태 add-cycle 이 이 판이 적었다는 표시(logged_at)를 안 남김: {oc}")
        run("add-track", "cy/x", "--feature", "cy", "--title", "cy", "--branch", "cyb")
        n0 = len(_cycles("cy/x"))
        # ⚠️ 거부 «이유» 까지 본다 — 검사를 지우면 None 비교에서 터져도 rc 가 0 이 아니라서,
        #    rc 만 보면 «터진 것» 을 «거부한 것» 으로 세어 버린다. found 불일치·옛 형식은 validate(I-CY)도
        #    막으므로, 명령의 사전 검사 문구로 봐야 그 검사를 지웠을 때 빨개진다.
        for bad, why, needle in ((["--found", "2"], "새 리비전에 심각도 없음", "새 리비전이다"),
                                 (["--high", "1", "--medium", "0"], "--low 빠짐", "셋을 함께 준다"),
                                 (["--high", "1", "--medium", "0", "--low", "1", "--found", "3"],
                                  "found 와 합이 다름", "found 는 이 사이클에 나온 발견 수다"),
                                 (["--high", "-1", "--medium", "0", "--low", "0"], "음수", "0 이상")):
            rc, out = run("add-cycle", "cy/x", "v1", "--phase", "P4", *bad)
            if rc == 0 or needle not in out or "Traceback" in out:
                fails.append(f"CLI: add-cycle «{why}» 가 그 이유로 거부되지 않음: rc={rc} {out.strip()[-120:]}")
        rc, out = run("add-cycle", "cy/x", "v1", "--phase", "P9", "--high", "0", "--medium", "0", "--low", "0")
        if rc == 0:
            fails.append("CLI: add-cycle 스키마 밖 phase 가 통과됨(거부돼야)")
        if len(_cycles("cy/x")) != n0:
            fails.append("CLI: 거부된 add-cycle 이 사이클을 남겼다")
        rc, out = run("add-cycle", "cy/x", "v1", "--phase", "P4", "--high", "1", "--medium", "0", "--low", "1",
                      "--resolved", "1", "--remaining", "1", "--note", "r1")
        cy = _cycles("cy/x")[-1] if _cycles("cy/x") else {}
        if rc != 0 or (cy.get("found"), cy.get("high"), cy.get("medium"), cy.get("low")) != (2, 1, 0, 1) \
                or not _is_ts(cy.get("at")):
            fails.append(f"CLI: add-cycle 가 시각·심각도를 안 남김: rc={rc} {cy} {out.strip()[:100]}")
        rc, out = run("metrics", "--json")
        try:
            mj = json.loads(out) if rc == 0 else {}
        except ValueError:
            mj = {}
        if mj.get("cycles_with_severity") != 1 or mj.get("cycles_with_at") != 1:
            fails.append(f"CLI: metrics 가 새 사이클만 세지 않는다: rc={rc} {out.strip()[:120]}")
        # P4 브레이크 재현(격리 검증 지적): 사이클 3 → 리뷰 → P4 pass → 새 head 게이트 → P3 재통과 →
        #   P4 wip → 사이클 1 이면 계속이어야 한다(앞 루프와 합쳐 거짓 STOP 이 나던 자리). 새 루프 4개면 STOP.
        cyc = ["--high", "1", "--medium", "0", "--low", "0", "--resolved", "1", "--remaining", "0"]
        p4seq = [["add-track", "p4/x", "--feature", "p4", "--title", "p4", "--branch", "p4b"],
                 ["set-sim", "p4b", "UDID-P4"], ["set-track-status", "p4/x", "active"],
                 ["set-phase", "p4/x", "v1", "P1", "pass", "--side", "logic"],
                 ["set-phase", "p4/x", "v1", "P1", "pass", "--side", "ui"],
                 ["set-lane", "p4/x", "v1", "full", "--by", "개발자", "--at", "2026-10-03", "--recommended", "full"],
                 ["approve", "p4/x", "v1", "--logic", "--ui", "--at", "2026-10-03", "--rois-digest", "d"],
                 ["add-evidence", "p4/x", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", "P1H"],
                 ["set-phase", "p4/x", "v1", "P2", "pass", "--side", "logic"],
                 ["set-phase", "p4/x", "v1", "P2", "pass", "--side", "ui"],
                 ["add-evidence", "p4/x", "v1", "review", "--phase", "P3", "--verifier-count", "3", "--verdict", "SOUND", "--head-commit", "P1H"],
                 ["set-phase", "p4/x", "v1", "P3", "pass", "--clean-streak", "2"],
                 ["set-phase", "p4/x", "v1", "P4", "wip"]] + \
                [["add-cycle", "p4/x", "v1", "--phase", "P4", *cyc]] * 3 + \
                [["add-evidence", "p4/x", "v1", "review", "--phase", "P4", "--verifier-count", "3", "--verdict", "SOUND", "--head-commit", "P1H"],
                 ["set-phase", "p4/x", "v1", "P4", "pass"],
                 ["add-evidence", "p4/x", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", "P2H"],
                 ["add-evidence", "p4/x", "v1", "review", "--phase", "P3", "--verifier-count", "3", "--verdict", "SOUND", "--head-commit", "P2H"],
                 ["set-phase", "p4/x", "v1", "P3", "pass", "--clean-streak", "2"],
                 ["set-phase", "p4/x", "v1", "P4", "wip"],
                 ["add-cycle", "p4/x", "v1", "--phase", "P4", *cyc]]
        ok = True
        for args in p4seq:
            rc, out = run(*args)
            if rc != 0:
                fails.append(f"CLI P4 재현 단계 실패: {' '.join(args)} → {out.strip()[:140]}")
                ok = False
                break
        if ok:
            rc, out = run("route")
            line = [l for l in out.splitlines() if l.startswith("p4b")]
            if not line or "ACTION → feature-runtime-qa" not in line[0]:
                fails.append(f"CLI: 새 head 의 첫 P4 사이클에서 거짓 STOP: {line}")
            for _ in range(3):
                run("add-cycle", "p4/x", "v1", "--phase", "P4", *cyc)
            rc, out = run("route")
            line = [l for l in out.splitlines() if l.startswith("p4b")]
            if not line or "STOP" not in line[0] or "P4" not in line[0]:
                fails.append(f"CLI: 새 루프 안 P4 사이클 4개인데 STOP 이 아니다: {line}")
        # 시작 위치를 옮기는 두 자리를 따로 잠근다 — 위 재현은 둘이 같은 값을 적어서 한쪽만 지워도 초록이다.
        #   ① P4 를 통과 못 한 채 새 head 게이트 → 새 루프  ② 같은 head 에서 P4 통과 뒤 다시 열기 → 새 루프
        def _p4_track(tid, br):
            base = [["add-track", tid, "--feature", tid, "--title", tid, "--branch", br],
                    ["set-sim", br, "UDID-" + br], ["set-track-status", tid, "active"],
                    ["set-phase", tid, "v1", "P1", "pass", "--side", "logic"],
                    ["set-phase", tid, "v1", "P1", "pass", "--side", "ui"],
                    ["set-lane", tid, "v1", "full", "--by", "개발자", "--at", "2026-10-03", "--recommended", "full"],
                    ["approve", tid, "v1", "--logic", "--ui", "--at", "2026-10-03", "--rois-digest", "d"],
                    ["add-evidence", tid, "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", "Q1H"],
                    ["set-phase", tid, "v1", "P2", "pass", "--side", "logic"],
                    ["set-phase", tid, "v1", "P2", "pass", "--side", "ui"],
                    ["add-evidence", tid, "v1", "review", "--phase", "P3", "--verifier-count", "3", "--verdict", "SOUND", "--head-commit", "Q1H"],
                    ["set-phase", tid, "v1", "P3", "pass", "--clean-streak", "2"],
                    ["set-phase", tid, "v1", "P4", "wip"]] + [["add-cycle", tid, "v1", "--phase", "P4", *cyc]] * 3
            return base

        def _route_line(br):
            rc_, out_ = run("route")
            return [l for l in out_.splitlines() if l.startswith(br)]

        for tid, br, tail, why in (
                ("p4/y", "p4yb", [["add-evidence", "p4/y", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", "Q2H"],
                                  ["add-evidence", "p4/y", "v1", "review", "--phase", "P3", "--verifier-count", "3", "--verdict", "SOUND", "--head-commit", "Q2H"],
                                  ["set-phase", "p4/y", "v1", "P3", "pass", "--clean-streak", "2"],
                                  ["set-phase", "p4/y", "v1", "P4", "wip"]],
                 "P4 를 통과 못 한 채 새 head 게이트"),
                ("p4/z", "p4zb", [["add-evidence", "p4/z", "v1", "review", "--phase", "P4", "--verifier-count", "3", "--verdict", "SOUND", "--head-commit", "Q1H"],
                                  ["set-phase", "p4/z", "v1", "P4", "pass"],
                                  ["set-phase", "p4/z", "v1", "P4", "wip"]],
                 "같은 head 에서 P4 통과 뒤 다시 열기")):
            ok = True
            for args in _p4_track(tid, br) + tail + [["add-cycle", tid, "v1", "--phase", "P4", *cyc]]:
                rc, out = run(*args)
                if rc != 0:
                    fails.append(f"CLI P4 «{why}» 단계 실패: {' '.join(args)} → {out.strip()[:140]}")
                    ok = False
                    break
            if ok:
                line = _route_line(br)
                if not line or "ACTION → feature-runtime-qa" not in line[0]:
                    fails.append(f"CLI: «{why}» 뒤 첫 P4 사이클에서 거짓 STOP: {line}")
        # 옛 리비전(표지 없음)에서 **문서대로 옛 형태**(--found/--resolved/--remaining)로 적어도 P4 브레이크가 건다
        #   (안 세면 feature-runtime-qa 문서의 옛 형태로 여러 개를 적어도 STOP 이 안 난다 — R5 가 꺼진다).
        ok = True
        for args in _p4_track("p4/o", "p4ob")[:-3]:          # P4 wip 까지, 사이클 없이
            rc, out = run(*args)
            if rc != 0:
                fails.append(f"CLI P4 옛 리비전 단계 실패: {' '.join(args)} → {out.strip()[:140]}")
                ok = False
                break
        if ok:
            st_ = json.loads(sp.read_text(encoding="utf-8"))
            for t_ in st_["tracks"]:
                if t_["id"] == "p4/o":
                    t_["revisions"][0].pop("metrics_rev", None)      # 옛 도구가 만든 리비전 흉내
            sp.write_text(json.dumps(st_, ensure_ascii=False, indent=2), encoding="utf-8")
            oldf = ["--found", "1", "--resolved", "1", "--remaining", "0"]
            for _ in range(3):
                run("add-cycle", "p4/o", "v1", "--phase", "P4", *oldf)
            line = _route_line("p4ob")
            if not line or "ACTION → feature-runtime-qa" not in line[0]:
                fails.append(f"CLI: 옛 리비전 옛 형태 P4 사이클 3개인데 계속이 아니다: {line}")
            rc, out = run("add-cycle", "p4/o", "v1", "--phase", "P4", *oldf)
            line = _route_line("p4ob")
            if rc != 0 or not line or "STOP" not in line[0] or "P4" not in line[0]:
                fails.append(f"CLI: 옛 리비전 옛 형태 P4 사이클 4개인데 STOP 이 아니다: rc={rc} {line}")
        # DO-NOW: needs-human · add-unknown(비-shaking) CLI 무크래시
        rc, out = run("needs-human")
        if rc != 0:
            fails.append(f"CLI needs-human 실패: {out.strip()[:100]}")
        rc, out = run("add-unknown", "t/x", "v1", "--desc", "미결질문")
        if rc != 0:
            fails.append(f"CLI add-unknown(비-shaking) 실패: {out.strip()[:100]}")
        # dogfood 회귀: add-track 이 브랜치를 release 기본값과 함께 등록 → set-sim GREEN
        rc, out = run("add-track", "demo/x", "--feature", "dx", "--title", "dx", "--branch", "demo/bx")
        if rc != 0:
            fails.append(f"CLI add-track 실패: {out.strip()[:100]}")
        rc, out = run("set-sim", "demo/bx", "UDID-Z")
        if rc != 0:
            fails.append(f"CLI set-sim(신규 브랜치) 실패: {out.strip()[:100]}")
        # 짧은 경로 CLI: P1 승인과 같은 자리에서 set-lane short → P2 → DONE → pr
        sb = [["add-track", "s/y", "--feature", "y", "--title", "y", "--branch", "sb"],
              ["set-sim", "sb", "UDID-S"], ["set-track-status", "s/y", "active"],
              ["set-phase", "s/y", "v1", "P1", "pass", "--side", "logic"],
              ["set-phase", "s/y", "v1", "P1", "pass", "--side", "ui"],
              ["set-lane", "s/y", "v1", "short", "--by", "개발자", "--at", "2026-10-01", "--recommended", "short"],
              ["approve", "s/y", "v1", "--logic", "--ui", "--at", "2026-10", "--rois-digest", "d"],
              ["add-evidence", "s/y", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", "S1"],
              ["set-phase", "s/y", "v1", "P2", "pass", "--side", "logic"],
              ["set-phase", "s/y", "v1", "P2", "pass", "--side", "ui"],
              ["set-head", "s/y", "v1", "S1"]]
        ok = True
        for args in sb:
            rc, out = run(*args)
            if rc != 0:
                fails.append(f"CLI 짧은 경로 단계 실패: {' '.join(args)} → {out.strip()[:140]}")
                ok = False
                break
        if ok:
            rc, out = run("route")
            if "sb [s/y]: DONE" not in out:
                fails.append(f"CLI 짧은 경로 route 가 DONE 아님: {[l for l in out.splitlines() if l.startswith('sb')]}")
            rc, out = run("mark-track-done", "s/y")
            rc2, out2 = run("route")
            if rc != 0 or "sb: ACTION → pr" not in out2:
                fails.append(f"CLI 짧은 경로 done 후 pr 아님: {out.strip()[:80]} / {[l for l in out2.splitlines() if l.startswith('sb')]}")
            # done 상태에선 되돌리기 거부 → active 로 돌린 뒤 되돌리면 P3 부터
            rc, out = run("set-lane", "s/y", "v1", "full", "--by", "개발자", "--at", "2026-10-02", "--reason", "범위 커짐")
            if rc == 0:
                fails.append("CLI: done 트랙 짧은→전체 가 통과됨(거부돼야)")
            run("set-track-status", "s/y", "active")
            rc, out = run("set-lane", "s/y", "v1", "full", "--by", "개발자", "--at", "2026-10-02")
            if rc == 0:
                fails.append("CLI: --reason 없는 짧은→전체 가 통과됨(거부돼야)")
            rc, out = run("set-lane", "s/y", "v1", "full", "--by", "개발자", "--at", "2026-10-02", "--reason", "범위 커짐")
            rc2, out2 = run("route")
            if rc != 0 or "sb [s/y]: ACTION → visual-verify" not in out2:
                fails.append(f"CLI 짧은→전체 후 visual-verify 아님: {out.strip()[:80]} / {[l for l in out2.splitlines() if l.startswith('sb')]}")
            # P3 이 돈 뒤엔 전체→짧은 거부
            run("add-evidence", "s/y", "v1", "review", "--phase", "P3", "--verifier-count", "3", "--verdict", "UNSOUND", "--head-commit", "S1")
            rc, out = run("set-lane", "s/y", "v1", "short", "--by", "개발자", "--at", "2026-10-03", "--recommended", "short")
            if rc == 0:
                fails.append("CLI: P3 이후 전체→짧은 이 통과됨(거부돼야)")
            # 새 리비전은 경로 답 없이 approve 거부 → 전체 기록 뒤엔 통과 · P2 시작 뒤 전체→짧은 거부
            run("add-track", "s/w", "--feature", "w", "--title", "w", "--branch", "sw")
            run("set-phase", "s/w", "v1", "P1", "pass", "--side", "logic")
            run("set-phase", "s/w", "v1", "P1", "pass", "--side", "ui")
            rc, out = run("approve", "s/w", "v1", "--logic", "--ui", "--at", "2026-10", "--rois-digest", "d")
            if rc == 0:
                fails.append("CLI: 경로 답 없는 새 리비전 approve 가 통과됨(거부돼야)")
            elif "승인 거부" not in out or "set-lane" not in out:      # 검증기 거부가 아니라 approve 가 직접 안내해야
                fails.append(f"CLI: approve 가 경로 답 안내 없이 거부됨: {out.strip()[:100]}")
            rc, out = run("set-lane", "s/w", "v1", "full", "--by", "개발자", "--at", "2026-10-01", "--recommended", "short")
            rc2, out2 = run("approve", "s/w", "v1", "--logic", "--ui", "--at", "2026-10", "--rois-digest", "d")
            if rc != 0 or rc2 != 0:
                fails.append(f"CLI: 전체 기록 뒤 approve 실패: {out.strip()[:80]} / {out2.strip()[:80]}")
            run("set-phase", "s/w", "v1", "P2", "wip", "--side", "logic")
            rc, out = run("set-lane", "s/w", "v1", "short", "--by", "개발자", "--at", "2026-10-02", "--recommended", "short")
            if rc == 0 or "P2" not in out:
                fails.append(f"CLI: P2 시작 뒤 전체→짧은 이 통과됨(거부돼야): {out.strip()[:80]}")
            rc, out = run("set-lane", "s/w", "v1", "full", "--by", "개발자", "--at", "2026-10-02", "--reason", "재확인")
            if rc != 0:
                fails.append(f"CLI: 전체 재기록 실패: {out.strip()[:80]}")
            # 추천안 없는 짧은 경로 거부(새 트랙)
            run("add-track", "s/z", "--feature", "z", "--title", "z", "--branch", "sz")
            rc, out = run("set-lane", "s/z", "v1", "short", "--by", "개발자", "--at", "2026-10-01")
            if rc == 0:
                fails.append("CLI: --recommended 없는 짧은 경로가 통과됨(거부돼야)")
            st_ = json.loads(sp.read_text(encoding="utf-8"))
            ys = [t for t in st_["tracks"] if t["id"] == "s/y"][0]["revisions"][0]
            lanes = [e.get("path") for e in ys["evidence"] if e.get("kind") == "lane"]
            if lanes != ["short", "full"] or ys["lane"].get("from") != "short":
                fails.append(f"CLI: lane 이력이 append-only 로 안 남음: {lanes} {ys.get('lane')}")
    # 라운드 상한 종료의 CLI 배선. 상한은 `round` 필드와 심각도 사이클에 기대므로 그 둘을 적는
    #   경로까지 실제 명령으로 본다 — set-phase --round 가 저장되지 않거나, 새 head 게이트가 옛 head 의 round 를
    #   지우지 않으면 옛 상한 근거로 새 코드가 완료가 된다.
    with tempfile.TemporaryDirectory() as d:
        sp, stp = Path(d) / "state.json", Path(d) / "status.md"
        sp.write_text(json.dumps(seed, ensure_ascii=False), encoding="utf-8")
        env = {**os.environ, "DLP_ROOT": d, "DLP_STATE": str(sp), "DLP_STATUS": str(stp)}

        def run_cap(*args):
            r = subprocess.run([sys.executable, str(Path(__file__)), *args], env=env, capture_output=True, text=True)
            return r.returncode, (r.stdout + r.stderr)
        p5 = ["set-phase", "t/x", "v1", "P5", "pass", "--clean-streak", "2"]
        cap_seq = [a for a in seq if a != p5]
        at = cap_seq.index(["set-counts", "t/x", "v1", "--open-gaps", "0", "--needs-sim", "0"])
        cap_seq[at:at] = [["add-cycle", "t/x", "v1", "--phase", "P5", "--high", "0", "--medium", "1", "--low", "0",
                           "--resolved", "0", "--remaining", "1"],
                          ["set-phase", "t/x", "v1", "P5", "pass", "--clean-streak", "0", "--round", "2"]]
        ok = len(cap_seq) == len(seq) + 1
        if not ok:
            fails.append("CLI 상한: 시험 순서를 만들지 못했다(P5 단계가 seq 에 없다)")
        for args in cap_seq if ok else []:
            rc, out = run_cap(*args)
            if rc != 0:
                fails.append(f"CLI 상한 단계 실패: {' '.join(args)} → {out.strip()[:140]}")
                ok = False
                break
        if ok:
            p5n = json.loads(sp.read_text(encoding="utf-8"))["tracks"][0]["revisions"][0]["phases"]["P5"]
            if p5n.get("round") != 2:
                fails.append(f"CLI 상한: set-phase --round 2 가 저장되지 않았다: {p5n}")
            rc, out = run_cap("route")
            if "DONE" not in out:
                fails.append(f"CLI 상한: round 2·최근 HIGH 0 인데 route 가 DONE 이 아니다: {out.strip()[:160]}")
            run_cap("add-evidence", "t/x", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", "H2")
            rc, out = run_cap("route")
            p5n = json.loads(sp.read_text(encoding="utf-8"))["tracks"][0]["revisions"][0]["phases"]["P5"]
            if "DONE" in out or "round" in p5n:
                fails.append(f"CLI 상한: 새 head 뒤에도 옛 round 가 남아 상한 근거가 된다(route={out.strip()[:60]} P5={p5n})")
    fails += _clitest_loops_carry(seed, seq)
    fails += _clitest_policy(seed)
    fails += _clitest_ac(seed)
    return fails


def _clitest_ac(seed):
    """수용조건 대조(AC_TRACE 주석) — 실제 CLI 로 표지 리비전의 P2 를 끝까지 태운다.

    빨개져야 하는 것: 접두어 선언 없음(대상을 못 찾음) · 테스트 없는 조건 · 스펙에 없는 태그 · 대조 기록 없이 P2 pass ·
    RED 기록 없음 · 대조 리뷰 없음 · 리뷰 뒤 조건이 바뀜(지문 어긋남) · 새 head 게이트 뒤 옛 대조. 초록이어야 하는 것: 다 갖춘
    정상 흐름(DONE 까지), lib/ 만 바뀐 새 head 에서 대조만 다시 적으면 리뷰는 그대로 인정, 표지를 뗀 리비전은 예전대로."""
    import tempfile
    fails = []
    with tempfile.TemporaryDirectory() as d:
        root = Path(d) / "repo"
        (root / "ai_specs").mkdir(parents=True)
        tdir = root / "test" / "feature" / "acx"
        tdir.mkdir(parents=True)
        spec_rel = "ai_specs/acx.md"
        spec_ok = ("# acx\n## 수용조건\n<!-- ac-prefix: ACX -->\n- ACX-01 · 성공하면 목록을 보인다\n"
                   "- ACX-02 · 실패하면 이전 목록을 지킨다\n- ACX-03 · 카드 그림자가 시안과 같다 (기기)\n")

        def put_spec(body):
            (root / spec_rel).write_text(body, encoding="utf-8")

        def put_test(*tags):
            body = "void main() {\n" + "".join(f"  blocTest('[{t_}] 조건', build: () {{}});\n" for t_ in tags) + "}\n"
            (tdir / "acx_cubit_test.dart").write_text(body, encoding="utf-8")

        sp, stp = Path(d) / "state.json", Path(d) / "status.md"
        sp.write_text(json.dumps({**seed, "tracks": []}, ensure_ascii=False), encoding="utf-8")
        env = {**os.environ, "DLP_ROOT": d, "DLP_STATE": str(sp), "DLP_STATUS": str(stp), "DLP_AC_ROOT": str(root)}

        def run(*args):
            r = subprocess.run([sys.executable, str(Path(__file__)), *args], env=env, capture_output=True, text=True)
            return r.returncode, (r.stdout + r.stderr)

        def ok(args, why):
            rc_, out_ = run(*args)
            if rc_ != 0:
                fails.append(f"CLI 대조: {why} 실패: {' '.join(args)} → {out_.strip()[-200:]}")
            return rc_ == 0

        def refused(args, needle, why):
            rc_, out_ = run(*args)
            if rc_ == 0 or needle not in out_:
                fails.append(f"CLI 대조: {why} 를 받았다(rc={rc_}, 기대 문구 «{needle}»): {out_.strip()[-200:]}")

        def route_has(needle, why):
            _rc, out_ = run("route")
            if needle not in out_:
                fails.append(f"CLI 대조: {why} — route 에 «{needle}» 가 없다: {out_.strip()[-200:]}")

        def rv(tid="ac/x"):
            st_ = json.loads(sp.read_text(encoding="utf-8"))
            return next(t for t in st_["tracks"] if t["id"] == tid)["revisions"][0]

        T = ("ac/x", "v1")
        put_spec("# acx\n## 수용조건\n- ACX-01 · 선언이 없다\n")
        pre = [["add-track", "ac/x", "--feature", "acx", "--title", "acx", "--branch", "acb"],
               ["set-track-status", "ac/x", "active"],
               ["set-phase", *T, "P1", "pass", "--side", "logic"], ["set-phase", *T, "P1", "pass", "--side", "ui"],
               ["set-lane", *T, "short", "--by", "개발자", "--at", "2026-11-20", "--recommended", "short"]]
        if not all(ok(a_, "준비") for a_ in pre):
            return fails
        appr = ["approve", *T, "--logic", "--ui", "--at", "2026-11-20", "--rois-digest", "d"]
        refused(appr, "--ac-spec", "조건 스펙 없이 표지 리비전 승인")
        refused([*appr, "--ac-spec", spec_rel], "ac-prefix", "접두어 선언 없는 스펙으로 승인")
        put_spec(spec_ok)
        other = root / "ai_specs" / "other.md"
        other.write_text("<!-- ac-prefix: ACX -->\n- ACX-01 · 남의 조건\n", encoding="utf-8")
        refused([*appr, "--ac-spec", spec_rel], "다른 스펙", "다른 스펙과 같은 접두어로 승인")
        other.unlink()
        setup = [[*appr, "--ac-spec", spec_rel],
                 ["add-evidence", *T, "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", "AH1"],
                 ["set-phase", *T, "P2", "pass", "--side", "logic"]]
        if not all(ok(a_, "준비") for a_ in setup):
            return fails
        if rv().get("ac_trace") != AC_TRACE:
            fails.append(f"CLI 대조: add-track 이 새 리비전에 수용조건 대조 표지를 붙이지 않았다: {sorted(rv())}")
        p2ui = ["set-phase", *T, "P2", "pass", "--side", "ui"]
        refused(p2ui, "I-AC", "대조 기록·리뷰·RED 없이 P2 pass")
        # 대조 — 대상을 못 찾음 · 누락 · 오타 태그는 모두 거부(원장 미변경)
        chk_args = ["add-evidence", *T, "ac_check", "--spec", spec_rel, "--head-commit", "AH1"]
        put_spec("# acx\n- ACX-01 · 접두어 선언이 없다\n")
        put_test("ACX-01")
        refused(chk_args, "ac-prefix", "접두어 선언 없는 스펙(대상을 못 찾음)")
        put_spec(spec_ok)
        refused(chk_args, "ACX-02", "테스트 없는 조건")
        put_test("ACX-01", "ACX-02", "ACX-09")
        refused(chk_args, "ACX-09", "스펙에 없는 태그")
        refused(["add-evidence", *T, "ac_check", "--spec", spec_rel, "--head-commit", "AH1", "--artifact-digest", "x"],
                "손으로 주지 않는다", "손으로 준 대조 지문")
        if any(e.get("kind") == "ac_check" for e in rv().get("evidence", [])):
            fails.append("CLI 대조: 거부된 대조가 원장에 남았다")
        put_test("ACX-01", "ACX-02")                       # ACX-03 은 (기기) — 테스트가 없어도 된다
        ok(chk_args, "정상 대조")
        ck = next((e for e in reversed(rv().get("evidence", [])) if e.get("kind") == "ac_check"), {})
        if not (ck.get("ids") == ["ACX-01", "ACX-02", "ACX-03"] and ck.get("device_ids") == ["ACX-03"]
                and len(str(ck.get("artifact_digest") or "")) == 64 and ck.get("spec") == spec_rel):
            fails.append(f"CLI 대조: 대조 기록에 조건·지문·스펙이 제대로 안 남았다: {ck}")
        refused(p2ui, "RED", "RED 기록 없이 P2 pass")
        ok(["add-evidence", *T, "regression", "--phase", "P2", "--test-ref", "test/feature/acx/acx_cubit_test.dart",
            "--red-proven", "--note", "flutter test … → 2 failed"], "RED 기록")
        refused(p2ui, "대조 리뷰", "대조 리뷰 없이 P2 pass")
        refused(["add-evidence", *T, "review", "--phase", "P3", "--scope", AC_REVIEW_SCOPE, "--verdict", "SOUND",
                 "--verifier-count", "1", "--head-commit", "AH1"], "--phase P2", "P2 가 아닌 대조 리뷰")
        refused(["add-evidence", *T, "review", "--phase", "P2", "--scope", AC_REVIEW_SCOPE, "--verdict", "SOUND",
                 "--verifier-count", "0", "--head-commit", "AH1"], "verifier-count", "검증자 0명 대조 리뷰")
        ok(["add-evidence", *T, "review", "--phase", "P2", "--scope", AC_REVIEW_SCOPE, "--verdict", "UNSOUND",
            "--verifier-count", "1", "--head-commit", "AH1", "--note", "ACX-02 WEAK"], "UNSOUND 대조 리뷰 기록")
        refused(p2ui, "대조 리뷰", "UNSOUND 대조 리뷰로 P2 pass")
        ok(["add-evidence", *T, "review", "--phase", "P2", "--scope", AC_REVIEW_SCOPE, "--verdict", "SOUND",
            "--verifier-count", "1", "--head-commit", "AH1"], "SOUND 대조 리뷰")
        ok(p2ui, "다 갖춘 P2 pass")
        ok(["set-head", *T, "AH1"], "head 기록")
        route_has("DONE", "다 갖춘 짧은 경로")
        # 새 head 게이트 — 대조는 그 head 에서 다시 적어야 하고, 조건이 같으면 리뷰는 그대로 인정한다
        ok(["add-evidence", *T, "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", "AH2"], "새 head 게이트(원장은 막히지 않는다)")
        ok(["set-head", *T, "AH2"], "새 head 기록")
        route_has("게이트를 적은 커밋으로", "새 head 뒤 옛 대조")
        refused(["mark-track-done", "ac/x"], "완료 술어", "대조가 옛 head 의 것인데 트랙 완료 표시")   # 완료 판정도 대조 최신 여부를 본다
        ok(["add-evidence", *T, "ac_check", "--spec", spec_rel, "--head-commit", "AH2"], "새 head 대조")
        route_has("DONE", "새 head 대조 뒤(같은 조건이면 리뷰 그대로)")
        # 리뷰 뒤 조건이 바뀌면 리뷰를 다시 받는다
        put_spec(spec_ok + "- ACX-04 · 빈 목록이면 안내 문구를 보인다\n")
        put_test("ACX-01", "ACX-02", "ACX-04")
        refused(["add-evidence", *T, "ac_check", "--spec", spec_rel, "--head-commit", "AH2"], "승인 뒤 수용조건이 바뀌었다",
                "재승인 없이 조건을 바꾼 대조")
        ok([*appr, "--ac-spec", spec_rel], "조건을 바꾼 재승인")
        ok(["add-evidence", *T, "ac_check", "--spec", spec_rel, "--head-commit", "AH2"], "조건이 늘어난 대조")
        route_has("다시 받는다", "조건이 바뀐 뒤 옛 리뷰")
        refused(["add-evidence", *T, "review", "--phase", "P2", "--scope", AC_REVIEW_SCOPE, "--verdict", "SOUND",
                 "--verifier-count", "1", "--head-commit", "AH1"], "가장 최근 ac_check 의 head", "옛 head 로 다시 적은 대조 리뷰")
        ok(["add-evidence", *T, "review", "--phase", "P2", "--scope", AC_REVIEW_SCOPE, "--verdict", "SOUND",
            "--verifier-count", "1", "--head-commit", "AH2"], "새 조건 대조 리뷰")
        route_has("DONE", "새 조건 대조 리뷰 뒤")
        # 재승인으로 승인 지문이 바뀌면 대조를 다시 적기 전까지 끝나지 않는다(3라운드 격리 검증)
        put_spec(spec_ok + "- ACX-04 · 빈 목록이면 안내 문구를 보인다\n- ACX-05 · 새로고침하면 다시 불러온다\n")
        put_test("ACX-01", "ACX-02", "ACX-04", "ACX-05")
        ok([*appr, "--ac-spec", spec_rel], "조건을 더한 재승인")
        route_has("승인 지문과 다르다", "재승인 뒤 옛 대조")
        refused(["mark-track-done", "ac/x"], "완료 술어", "재승인 뒤 옛 대조로 트랙 완료 표시")
        # 승인하지 않은 스펙으로는 대조하지 않는다
        (root / "ai_specs" / "acy.md").write_text("<!-- ac-prefix: ACY -->\n- ACY-01 · 다른 기능\n", encoding="utf-8")
        (tdir / "acy_test.dart").write_text("void main() { test('[ACY-01] 다른', () {}); }\n", encoding="utf-8")
        refused(["add-evidence", *T, "ac_check", "--spec", "ai_specs/acy.md", "--head-commit", "AH2"], "승인한 스펙",
                "승인하지 않은 스펙으로 대조")
        (root / "ai_specs" / "acy.md").unlink()
        (tdir / "acy_test.dart").unlink()
        ok(["add-evidence", *T, "ac_check", "--spec", spec_rel, "--head-commit", "AH2"], "재승인 스펙으로 대조")
        ok(["add-evidence", *T, "review", "--phase", "P2", "--scope", AC_REVIEW_SCOPE, "--verdict", "SOUND",
            "--verifier-count", "1", "--head-commit", "AH2"], "재승인 스펙 대조 리뷰")
        route_has("DONE", "재승인 뒤 대조·리뷰를 다시 적은 뒤")
        # 표지를 뗀 리비전은 예전대로(대조 없이 P2 가 끝난다)
        for a_ in [["add-track", "ac/o", "--feature", "aco", "--title", "aco", "--branch", "acob"]]:
            ok(a_, "옛 리비전 준비")
        st0 = json.loads(sp.read_text(encoding="utf-8"))
        next(t for t in st0["tracks"] if t["id"] == "ac/o")["revisions"][0].pop("ac_trace", None)
        sp.write_text(json.dumps(st0, ensure_ascii=False, indent=2), encoding="utf-8")
        O = ("ac/o", "v1")
        old = [["set-phase", *O, "P1", "pass", "--side", "logic"], ["set-phase", *O, "P1", "pass", "--side", "ui"],
               ["set-lane", *O, "short", "--by", "개발자", "--at", "2026-11-20", "--recommended", "short"],
               ["approve", *O, "--logic", "--ui", "--at", "2026-11-20", "--rois-digest", "d"],
               ["add-evidence", *O, "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", "OH1"],
               ["set-phase", *O, "P2", "pass", "--side", "logic"], ["set-phase", *O, "P2", "pass", "--side", "ui"]]
        if not all(ok(a_, "표지 없는 리비전의 예전 P2") for a_ in old):
            return fails
        # 손으로 붙인 엉뚱한 표지 값은 거부
        st0 = json.loads(sp.read_text(encoding="utf-8"))
        next(t for t in st0["tracks"] if t["id"] == "ac/o")["revisions"][0]["ac_trace"] = "느낌"
        sp.write_text(json.dumps(st0, ensure_ascii=False, indent=2), encoding="utf-8")
        rc_, out_ = run("validate")
        if rc_ == 0 or "ac_trace" not in out_:
            fails.append(f"CLI 대조: 모르는 ac_trace 값을 validate 가 받았다: {out_.strip()[-160:]}")
        next(t for t in st0["tracks"] if t["id"] == "ac/o")["revisions"][0].pop("ac_trace", None)
        sp.write_text(json.dumps(st0, ensure_ascii=False, indent=2), encoding="utf-8")
        # 손으로 준 대조 리뷰 지문 · 회차 환경 변수
        refused(["add-evidence", *T, "review", "--phase", "P2", "--scope", AC_REVIEW_SCOPE, "--verdict", "SOUND",
                 "--verifier-count", "1", "--head-commit", "AH2", "--artifact-digest", "f" * 64], "손으로 주지 않는다",
                "최근 대조와 다른 손 지문의 대조 리뷰")
        # 시험 지문(AC_TRACE 주석 ④ · 테스트 약화 막기). 리뷰 뒤 같은 워커가 태그 단 시험의 단언을 고치고
        #   ac_check 만 새 head 로 다시 적으면 끝나지 않는다. lib/ 만 바뀐 head 와 주석·공백만 바꾼 시험(동치 리팩터)은 그대로 끝난다.
        tf = tdir / "acx_cubit_test.dart"
        base_t = tf.read_text(encoding="utf-8")
        ck_now = next((e for e in reversed(rv().get("evidence", [])) if e.get("kind") == "ac_check"), {})
        rv_now = next((e for e in reversed(rv().get("evidence", [])) if is_ac_review(e)), {})
        if not (len(str(ck_now.get("tests_digest") or "")) == 64 and ck_now.get("tests_files") == ["test/feature/acx/acx_cubit_test.dart"]
                and rv_now.get("tests_digest") == ck_now.get("tests_digest")):
            fails.append(f"CLI 대조: 대조·리뷰에 시험 지문이 안 남았다: {ck_now.get('tests_digest')} {rv_now.get('tests_digest')}")

        def new_head(h, why):
            ok(["add-evidence", *T, "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", h], why + " 게이트")
            ok(["set-head", *T, h], why + " head")
            return run("add-evidence", *T, "ac_check", "--spec", spec_rel, "--head-commit", h)
        (root / "lib").mkdir(exist_ok=True)
        (root / "lib" / "acx.dart").write_text("// 구현만 바뀜\n", encoding="utf-8")
        new_head("AH3", "lib/ 만 바뀐 새 head")
        route_has("DONE", "lib/ 만 바뀐 새 head(시험 지문이 같으면 리뷰 그대로)")
        tf.write_text("// 설명 주석만 더함\n" + base_t.replace("build: () {}", "build:  ()  {  }"), encoding="utf-8")
        new_head("AH4", "주석·공백만 바꾼 시험")
        route_has("DONE", "주석·공백만 바꾼 시험(동치 리팩터)")
        tf.write_text(base_t.replace("'[ACX-02] 조건', build: () {}", "'[ACX-02] 조건', build: () {}, verify: (_) {}"),
                      encoding="utf-8")
        rc_w, out_w = new_head("AH5", "리뷰 뒤 단언을 고친 시험")
        if rc_w != 0 or "다시 받아야" not in out_w:
            fails.append(f"CLI 대조: 리뷰 뒤 시험을 고친 대조가 다시 받으라고 알리지 않았다: {out_w.strip()[-160:]}")
        route_has("태그 단 시험이나 그 test/ 도우미가 바뀌었다", "리뷰 뒤 단언을 고친 시험")
        route_has("--base AH2 --head AH5", "다시 받을 때 delta 범위(앞 SOUND 리뷰의 head 부터)")
        refused(["mark-track-done", "ac/x"], "완료 술어", "리뷰 뒤 시험을 고치고 대조만 다시 적은 트랙 완료 표시")
        ok(["add-evidence", *T, "review", "--phase", "P2", "--scope", AC_REVIEW_SCOPE, "--verdict", "SOUND",
            "--verifier-count", "1", "--head-commit", "AH5"], "바뀐 시험으로 다시 받은 대조 리뷰")
        route_has("DONE", "바뀐 시험으로 다시 받은 대조 리뷰 뒤")
        tf.write_text(base_t, encoding="utf-8")

        def run_env(over, *args):
            e2 = {k: v for k, v in env.items() if k not in over or over[k] is not None}
            e2.update({k: v for k, v in over.items() if v is not None})
            r = subprocess.run([sys.executable, str(Path(__file__)), *args], env=e2, capture_output=True, text=True)
            return r.returncode, (r.stdout + r.stderr)
        e_tmp = dict(env)
        e_tmp.pop("DLP_AC_ROOT", None)
        e_tmp["DEV_BATCH_ROUND"] = "/x/round.json"
        r_ = subprocess.run([sys.executable, str(Path(__file__)), *chk_args[:-1], "AH2"], env=e_tmp, capture_output=True, text=True)
        if r_.returncode == 0 or "DLP_AC_ROOT" not in (r_.stdout + r_.stderr):
            fails.append("CLI 대조: develop-batch 회차(DEV_BATCH_ROUND)에서 DLP_AC_ROOT 없이 대조를 받았다")
        rc_, out_ = run_env({"DLP_AC_ROOT": " "}, *chk_args[:-1], "AH2")
        if rc_ == 0 or "비었다" not in out_:
            fails.append(f"CLI 대조: 빈 DLP_AC_ROOT 로 대조를 받았다: {out_.strip()[-120:]}")
        rc_, out_ = run_env({"DLP_AC_ROOT": " "}, *appr, "--ac-spec", spec_rel)
        if rc_ == 0 or "비었다" not in out_:
            fails.append(f"CLI 대조: 빈 DLP_AC_ROOT 로 승인을 받았다: {out_.strip()[-120:]}")

        # 전체 경로 + 실제 git 저장소 — P3 가 pass 인 채 새 head 게이트(--carry-p3)·UNSOUND 재검토를 적어도 원장이 막히지 않고,
        #   대조는 그 head 에 서 있는 커밋 트리에서만 받는다(격리 검증이 찾은 교착 재현).
        g_root = Path(d) / "grepo"
        (g_root / "ai_specs").mkdir(parents=True)
        (g_root / "test").mkdir()
        (g_root / "ai_specs" / "acf.md").write_text("# acf\n<!-- ac-prefix: ACF -->\n- ACF-01 · 성공하면 보인다\n", encoding="utf-8")
        (g_root / "test" / "acf_test.dart").write_text("void main() { test('[ACF-01] 보인다', () {}); }\n", encoding="utf-8")

        def gq(*a_):
            return subprocess.run(["git", "-C", str(g_root), "-c", "user.email=t@t", "-c", "user.name=t", *a_],
                                  capture_output=True, text=True)
        gq("init", "-q")
        gq("add", "-A")
        gq("commit", "-qm", "h1")
        h1 = gq("rev-parse", "HEAD").stdout.strip()
        (g_root / "test" / "acf_test.dart").write_text("// 주석만\nvoid main() { test('[ACF-01] 보인다', () {}); }\n",
                                                       encoding="utf-8")
        gq("commit", "-qam", "h2")
        h2 = gq("rev-parse", "HEAD").stdout.strip()
        gq("checkout", "-q", h1)
        genv = {"DLP_AC_ROOT": str(g_root), "DLP_GIT_ROOT": str(g_root)}
        F = ("ac/f", "v1")

        def gok(args, why):
            rc_, out_ = run_env(genv, *args)
            if rc_ != 0:
                fails.append(f"CLI 대조(전체 경로): {why} 실패: {' '.join(args)} → {out_.strip()[-200:]}")
            return rc_ == 0

        def grefused(args, needle, why):
            rc_, out_ = run_env(genv, *args)
            if rc_ == 0 or needle not in out_:
                fails.append(f"CLI 대조(전체 경로): {why} 를 받았다(rc={rc_}, 기대 «{needle}»): {out_.strip()[-200:]}")
        if not gok(["add-track", "ac/f", "--feature", "acf", "--title", "acf", "--branch", "acfb"], "트랙"):
            return fails
        st0 = json.loads(sp.read_text(encoding="utf-8"))
        r0 = next(t for t in st0["tracks"] if t["id"] == "ac/f")["revisions"][0]
        r0.pop("verify_rule", None)                       # 옛 검증 규칙으로 P3 를 한 번에 통과시킨다 — 이 시험의 축이 아니다
        r0.pop("close_rule", None)
        sp.write_text(json.dumps(st0, ensure_ascii=False, indent=2), encoding="utf-8")
        ck_f = ["add-evidence", *F, "ac_check", "--spec", "ai_specs/acf.md", "--head-commit"]
        grefused([*ck_f, h2], "HEAD", "대조 루트의 HEAD 와 다른 --head-commit")
        (g_root / "test" / "acf_test.dart").write_text("void main() { test('[ACF-01] 바뀜', () {}); }\n", encoding="utf-8")
        grefused([*ck_f, h1], "커밋하지 않은", "커밋 안 된 테스트 변경이 있는 트리")
        gq("checkout", "-q", "--", "test/acf_test.dart")
        flow = [["set-track-status", "ac/f", "active"],
                ["set-phase", *F, "P1", "pass", "--side", "logic"], ["set-phase", *F, "P1", "pass", "--side", "ui"],
                ["set-lane", *F, "full", "--by", "개발자", "--at", "2026-11-20", "--recommended", "full"],
                ["approve", *F, "--logic", "--ui", "--at", "2026-11-20", "--rois-digest", "d", "--ac-spec", "ai_specs/acf.md"],
                ["add-evidence", *F, "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", h1],
                [*ck_f, h1],
                ["add-evidence", *F, "regression", "--phase", "P2", "--test-ref", "test/acf_test.dart", "--red-proven", "--note", "RED"],
                ["add-evidence", *F, "review", "--phase", "P2", "--scope", AC_REVIEW_SCOPE, "--verdict", "SOUND",
                 "--verifier-count", "1", "--head-commit", h1],
                ["set-phase", *F, "P2", "pass", "--side", "logic"], ["set-phase", *F, "P2", "pass", "--side", "ui"],
                ["add-evidence", *F, "review", "--phase", "P3", "--verifier-count", "3", "--verdict", "SOUND", "--head-commit", h1],
                ["set-phase", *F, "P3", "pass", "--clean-streak", "2"]]
        if not all(gok(a_, "준비") for a_ in flow):
            return fails
        gok(["add-evidence", *F, "review", "--phase", "P2", "--scope", AC_REVIEW_SCOPE, "--verdict", "UNSOUND",
             "--verifier-count", "1", "--head-commit", h1, "--note", "다시 본 결과"], "P3 pass 뒤 UNSOUND 대조 재검토 기록")
        rc_, out_ = run_env(genv, "route")
        if "P2 수용조건 대조 미완" not in out_ or "SOUND 로 적히지 않았다" not in out_:
            fails.append(f"CLI 대조(전체 경로): UNSOUND 재검토 뒤 route 가 대조를 다시 가리키지 않는다: {out_.strip()[-160:]}")
        gok(["add-evidence", *F, "review", "--phase", "P2", "--scope", AC_REVIEW_SCOPE, "--verdict", "SOUND",
             "--verifier-count", "1", "--head-commit", h1], "다시 SOUND")
        gq("checkout", "-q", h2)
        if gok(["add-evidence", *F, "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", h2, "--carry-p3"],
               "P3 pass 인 채 새 head 게이트(--carry-p3)"):
            st_ = json.loads(sp.read_text(encoding="utf-8"))
            rf_ = next(t for t in st_["tracks"] if t["id"] == "ac/f")["revisions"][0]
            if rf_["phases"]["P3"].get("status") != "pass":
                fails.append(f"CLI 대조(전체 경로): 시험만 바뀐 새 head 에서 P3 를 이어받지 않았다: {rf_['phases']['P3']}")
        rc_, out_ = run_env(genv, "route")
        if "게이트를 적은 커밋으로" not in out_:
            fails.append(f"CLI 대조(전체 경로): 새 head 게이트 뒤 route 가 대조를 다시 가리키지 않는다: {out_.strip()[-160:]}")
        gok([*ck_f, h2], "새 head 대조")
        rc_, out_ = run_env(genv, "route")
        if "feature-runtime-qa" not in out_:
            fails.append(f"CLI 대조(전체 경로): 새 head 대조 뒤 route 가 P4 로 가지 않는다: {out_.strip()[-160:]}")
        # 코드 커밋 뒤에 원장만 따로 커밋해 HEAD 가 옮겨 가도 그 코드 커밋으로 대조한다(develop-looping-process «완료 직전»)
        (g_root / "docs").mkdir()
        (g_root / "docs" / "ledger.md").write_text("원장\n", encoding="utf-8")
        gq("add", "-A")
        gq("commit", "-qm", "ledger")
        gok([*ck_f, h2], "원장 커밋이 뒤에 쌓인 HEAD 에서 코드 커밋으로 대조")
        (g_root / "test" / "acf_test.dart").write_text("void main() { test('[ACF-01] 다시', () {}); }\n", encoding="utf-8")
        gq("commit", "-qam", "test changed after")
        grefused([*ck_f, h2], "뒤의 커밋이 스펙이나 test/", "대조한 커밋 뒤에 테스트가 바뀐 트리")
        broken = Path(d) / "brokengit"
        broken.mkdir()
        (broken / ".git").write_text("gitdir: /nonexistent-dlp-selftest\n", encoding="utf-8")
        rc_, out_ = run_env({"DLP_AC_ROOT": str(broken)}, *ck_f, h2)
        if rc_ == 0 or "git 이 대조 루트" not in out_:
            fails.append(f"CLI 대조: git 이 읽지 못하는 대조 루트를 받았다(fail-open): {out_.strip()[-140:]}")
    fails += _selftest_ac_trace()
    return fails


def _selftest_ac_trace():
    """scripts/ac_trace.py 의 거부 사유를 하나씩 — 대상을 못 찾음·형식 오류·충돌이 각각 빨개지고 정상은 초록인지(AC_TRACE 주석)."""
    import importlib.util
    import tempfile
    fails = []
    sp_ = importlib.util.spec_from_file_location("dlp_ac_trace_st", Path(__file__).resolve().parent / "ac_trace.py")
    at = importlib.util.module_from_spec(sp_)
    sys.dont_write_bytecode = True
    sp_.loader.exec_module(at)
    ok_spec = "# x\n<!-- ac-prefix: QZ -->\n- QZ-01 · 첫째\n1. QZ-02 · 둘째\n| QZ-03 | 화면 (기기) |\n## 6. 회귀 계획\n- 잠글 것: QZ-01\n"
    ok_test = "void main() { test('[QZ-01] a', () {}); test('[QZ-02] b', () {}); }\n"
    NORMAL = "정상(다음 제목 아래의 설명 줄은 세지 않는다)"
    cases = [
        (NORMAL, ok_spec, ok_test, None, []),
        ("체크박스형 조건 줄", "<!-- ac-prefix: QZ -->\n- [ ] QZ-01 · a\n- [x] QZ-02 · b\n", ok_test, None, []),
        ("표의 둘째 칸에 둔 ID", "<!-- ac-prefix: QZ -->\n- QZ-01 · a\n| 2 | QZ-02 | b |\n", ok_test, None, ["첫 칸"]),
        ("선언 블록 밖의 ID 줄", ok_spec + "- QZ-04 · 블록 밖\n", ok_test, None, ["블록 밖"]),
        ("블록 안의 목록 표지 없는 ID 줄", "<!-- ac-prefix: QZ -->\n- QZ-01 · a\nQZ-02 · 표지 없음\n", ok_test, None, ["목록 표지"]),
        ("인용 표지(>)로 시작한 ID 줄", "<!-- ac-prefix: QZ -->\n- QZ-01 · a\n> QZ-02 · 인용\n", ok_test, None, ["목록 표지"]),
        ("가운뎃점(•)으로 시작한 ID 줄", "<!-- ac-prefix: QZ -->\n- QZ-01 · a\n• QZ-02 · 점\n", ok_test, None, ["목록 표지"]),
        ("붙여 쓴 -QZ-02 줄", "<!-- ac-prefix: QZ -->\n- QZ-01 · a\n-QZ-02 · 붙임\n", ok_test, None, ["목록 표지"]),
        ("접두어 선언 없음", "- QZ-01 · 첫째\n", ok_test, None, ["ac-prefix"]),
        ("선언 둘", "<!-- ac-prefix: QZ -->\n<!-- ac-prefix: QY -->\n- QZ-01 · a\n", ok_test, None, ["여럿"]),
        ("조건 줄 없음", "<!-- ac-prefix: QZ -->\n본문만\n", ok_test, None, ["하나도 없다"]),
        ("전부 (기기)", "<!-- ac-prefix: QZ -->\n- QZ-01 · 화면 (기기)\n", "", None, ["전부 (기기)"]),
        ("같은 ID 두 번", "<!-- ac-prefix: QZ -->\n- QZ-01 · a\n- QZ-01 · b\n", ok_test, None, ["두 번"]),
        ("형식이 틀린 ID", "<!-- ac-prefix: QZ -->\n- QZ-01 · a\n- QZ-3 · b\n", ok_test, None, ["ID 형식"]),
        ("형식이 틀린 태그", "<!-- ac-prefix: QZ -->\n- QZ-01 · a\n", "test('[QZ-01] a'); test('[QZ-7] b');\n", None, ["형식이 틀린 태그"]),
        ("테스트 없는 조건", ok_spec, "test('[QZ-01] a');\n", None, ["QZ-02"]),
        ("스펙에 없는 태그", ok_spec, ok_test + "test('[QZ-09] x');\n", None, ["QZ-09"]),
        ("다른 스펙과 같은 접두어", ok_spec, ok_test, "<!-- ac-prefix: QZ -->\n- QZ-01 · 남의 것\n", ["다른 스펙"]),
    ]
    for label, spec, test, other, needles in cases:
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "ai_specs").mkdir()
            (root / "ai_specs" / "x.md").write_text(spec, encoding="utf-8")
            if other:
                (root / "ai_specs" / "y.md").write_text(other, encoding="utf-8")
            (root / "test").mkdir()
            (root / "test" / "x_test.dart").write_text(test, encoding="utf-8")
            res = at.check("ai_specs/x.md", str(root))
            joined = " / ".join(res["problems"])
            if not needles and res["problems"]:
                fails.append(f"ac_trace: {label} 를 거부했다: {joined}")
            for nd in needles:
                if nd not in joined:
                    fails.append(f"ac_trace: {label} 를 «{nd}» 로 거부하지 않았다: {joined or '통과'}")
            if label == NORMAL:
                if res["ids"] != ["QZ-01", "QZ-02", "QZ-03"] or res["device_ids"] != ["QZ-03"]:
                    fails.append(f"ac_trace: 정상 스펙의 조건을 잘못 셌다: {res['ids']} {res['device_ids']}")
                ab = at.check("ai_specs/x.md", str(root), test_files=[str(root / "test" / "x_test.dart")])
                if ab["problems"]:
                    fails.append(f"ac_trace: 절대경로로 준 등록 테스트를 인정하지 않았다: {ab['problems']}")
                no = at.check("ai_specs/x.md", str(root), test_files=["test/other_test.dart"])
                if "QZ-01" not in " ".join(no["problems"]):
                    fails.append("ac_trace: 등록하지 않은 파일의 태그를 인정했다")
                d0 = res["digest"]
                (root / "ai_specs" / "x.md").write_text(spec.replace("첫째", "첫째 바뀜"), encoding="utf-8")
                if at.check("ai_specs/x.md", str(root))["digest"] == d0:
                    fails.append("ac_trace: 조건 문장이 바뀌었는데 지문이 같다")
                # 조건 줄 아래에 들여 쓴 이어지는 줄(Then …)도 조건의 문장이다 — 승인 뒤 그 줄만 바꿔도 지문이 바뀐다
                multi = "<!-- ac-prefix: QZ -->\n- QZ-01 · Given 목록,\n  Then 첫 칸이 보인다\n- QZ-02 · 둘째\n\n  떨어진 설명\n"
                (root / "ai_specs" / "x.md").write_text(multi, encoding="utf-8")
                m0 = at.check("ai_specs/x.md", str(root))
                (root / "ai_specs" / "x.md").write_text(multi.replace("첫 칸이 보인다", "아무것도 안 보인다"), encoding="utf-8")
                m1 = at.check("ai_specs/x.md", str(root))
                (root / "ai_specs" / "x.md").write_text(multi.replace("떨어진 설명", "다른 설명"), encoding="utf-8")
                m2 = at.check("ai_specs/x.md", str(root))
                if m0["problems"] or m0["digest"] == m1["digest"] or m0["digest"] != m2["digest"]:
                    fails.append(f"ac_trace: 이어지는 줄을 조건 문장에 넣지 않았거나 빈 줄 뒤 설명까지 넣었다: {m0['problems']} "
                                 f"{at.parse_spec(multi)['texts']}")
                (root / "ai_specs" / "x.md").write_text(spec, encoding="utf-8")
                # 선언 블록 뽑기 명령은 --spec 을 --root 기준으로 읽는다(check·spec 과 같다)
                rc_x = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve().parent / "ac_trace.py"), "excerpt",
                                       "--root", str(root), "--spec", "ai_specs/x.md"], capture_output=True, text=True, cwd="/")
                if rc_x.returncode != 0 or not rc_x.stdout.startswith("<!-- ac-prefix: QZ -->"):
                    fails.append(f"ac_trace: excerpt --root 가 그 트리의 스펙을 읽지 못했다: {rc_x.stdout[-120:]}{rc_x.stderr[-120:]}")
                (root / "test" / "x_test.dart").unlink()
                (root / "test").rmdir()
                if "테스트 폴더" not in " ".join(at.check("ai_specs/x.md", str(root))["problems"]):
                    fails.append("ac_trace: 테스트 폴더가 없는데 거부하지 않았다")
                if "레포 밖" not in " ".join(at.check(str(Path(d).parent / "z.md"), str(root))["problems"]):
                    fails.append("ac_trace: 레포 밖 스펙을 거부하지 않았다")
                # 스펙만 보는 미리 보기(승인 전) — 테스트가 없어도 통과하고, 지문은 대조와 같다
                cs = at.check_spec("ai_specs/x.md", str(root))
                if cs["problems"] or cs["digest"] != at.check("ai_specs/x.md", str(root), test_files=[])["digest"]:
                    fails.append(f"ac_trace: 스펙 미리 보기가 정상 스펙을 거부했거나 지문이 대조와 다르다: {cs['problems']}")
                # 선언 블록만 뽑기 — 다른 절(원인·수정 계획)은 빠진다
                ex = at.excerpt(spec)
                if "QZ-02" not in ex or "회귀 계획" in ex or not ex.startswith("<!-- ac-prefix: QZ -->"):
                    fails.append(f"ac_trace: 선언 블록 뽑기가 블록만 내지 않았다: {ex!r}")
                if at.excerpt("# 제목\n본문\n"):
                    fails.append("ac_trace: 선언이 없는 글에서 무언가를 뽑았다")
    # QA 케이스 폴더 — 같은 폴더의 다른 문서가 선언을 옮겨 적은 것은 충돌이 아니고, 다른 케이스 폴더면 충돌이다
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        # QA 케이스 폴더는 설정(qa_cases_dir)으로만 안다 — 시험도 설정 파일로 지정한다
        (root / ".dlp").mkdir()
        (root / ".dlp" / "config.json").write_text('{"qa_cases_dir": "docs/qa-cases"}', encoding="utf-8")
        qa = root / "docs" / "qa-cases"
        (qa / "c1").mkdir(parents=True)
        (root / "test").mkdir()
        (root / "test" / "c1_test.dart").write_text("test('[QC-01] a');\n", encoding="utf-8")
        card = "## 4. 기대 동작\n<!-- ac-prefix: QC -->\n- QC-01 · 보인다\n"
        (qa / "c1" / "case.md").write_text(card, encoding="utf-8")
        (qa / "c1" / "plan.md").write_text(card, encoding="utf-8")
        if at.check("docs/qa-cases/c1/case.md", str(root))["problems"]:
            fails.append("ac_trace: 같은 케이스 폴더의 문서가 옮겨 적은 선언을 충돌로 셌다")
        (qa / "c2").mkdir()
        (qa / "c2" / "case.md").write_text(card, encoding="utf-8")
        if "다른 스펙" not in " ".join(at.check("docs/qa-cases/c1/case.md", str(root))["problems"]):
            fails.append("ac_trace: 다른 케이스 폴더의 같은 접두어를 충돌로 보지 않았다")
        if "다른 스펙" not in " ".join(at.check_spec("docs/qa-cases/c1/case.md", str(root))["problems"]):
            fails.append("ac_trace: 스펙 미리 보기가 접두어 충돌을 보지 않았다")
        bad_root = at.check_spec(str(root.parent / "z.md"), str(root))
        if "레포 밖" not in " ".join(bad_root["problems"]):
            fails.append("ac_trace: 스펙 미리 보기가 레포 밖 스펙을 거부하지 않았다")
    fails += _selftest_ac_trace_guard(at)
    return fails


def _selftest_ac_trace_guard(at):
    """테스트 약화 막기. 번들 ac_trace.py 의 세는 태그 · 대체된 조건 · 시험 지문.

    빨개져야 하는 것: 주석·건너뛴 시험·@Skip 파일에만 있는 태그, 대체 표기가 빠진 옛 스펙, 선언 없는 대체 표기, 대체된 ID 태그가
    남은 시험, 단언·도우미가 바뀐 시험의 지문. 초록이어야 하는 것: blocTest 의 정수 skip·skip: false·순회 목록에 둔 태그, 표기를
    갖춘 대체, 주석·공백만 바꾼 시험과 태그 없는 파일·lib/ 만 바뀐 경우의 지문."""
    import tempfile
    fails = []
    spec = "<!-- ac-prefix: QG -->\n- QG-01 · 첫째\n- QG-02 · 둘째\n"
    other = "void main() { test('[QG-01] a', () { expect(1, 1); }); }\n"
    cases = [
        ("주석에만 단 태그", "void main() {\n  // [QG-02] 나중에\n}\n", ["QG-02", "세지 않은 태그"]),
        ("블록 주석에만 단 태그", "void main() {\n  /* test('[QG-02] b', () {}); */\n}\n", ["QG-02", "세지 않은 태그"]),
        ("skip: true 시험", "void main() { test('[QG-02] b', () { expect(1, 2); }, skip: true); }\n", ["QG-02", "건너뛴"]),
        ("skip 사유 문자열", "void main() { testWidgets('[QG-02] b', (t) async {}, skip: '나중에'); }\n", ["QG-02", "건너뛴"]),
        ("group 이 건너뜀", "void main() { group('g', () { test('[QG-02] b', () {}); }, skip: true); }\n", ["QG-02", "건너뛴"]),
        ("파일 머리 @Skip", "@Skip('flaky')\nlibrary;\nvoid main() { test('[QG-02] b', () {}); }\n", ["QG-02", "@Skip"]),
        ("blocTest 의 정수 skip", "void main() { blocTest<A, B>('[QG-02] b', build: () => c, skip: 1, expect: () => []); }\n", []),
        ("skip: false", "void main() { test('[QG-02] b', () {}, skip: false); }\n", []),
        ("순회 목록에 둔 태그", "void main() {\n  for (final (tag, v) in [('[QG-02]', 1)]) {\n    test('$tag 값', () {});\n  }\n}\n", []),
    ]
    for label, body, needles in cases:
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "ai_specs").mkdir()
            (root / "test").mkdir()
            (root / "ai_specs" / "g.md").write_text(spec, encoding="utf-8")
            (root / "test" / "a_test.dart").write_text(other, encoding="utf-8")
            (root / "test" / "b_test.dart").write_text(body, encoding="utf-8")
            res = at.check("ai_specs/g.md", str(root))
            joined = " / ".join(res["problems"])
            if not needles and res["problems"]:
                fails.append(f"ac_trace 세는 태그: {label} 를 거부했다: {joined}")
            for nd in needles:
                if nd not in joined:
                    fails.append(f"ac_trace 세는 태그: {label} 를 «{nd}» 로 거부하지 않았다: {joined or '통과'}")
    # 대체된 조건: 새 스펙 선언 «대체: 옛 → 새» · 옛 스펙 줄 «[대체됨 → 새]» · 옛 태그가 남으면 실패
    old_ok = "<!-- ac-prefix: QO -->\n- QO-01 · 남는다\n- QO-02 · 2.5초 뒤 넘어간다 [대체됨 → QN-01]\n"
    old_bare = "<!-- ac-prefix: QO -->\n- QO-01 · 남는다\n- QO-02 · 2.5초 뒤 넘어간다\n"
    new_ok = "<!-- ac-prefix: QN -->\n- QN-01 · 눌러야 넘어간다\n  대체: QO-02 → QN-01\n"
    t_old = "void main() { test('[QO-01] a', () {}); test('[QO-02] 자동', () {}); test('[QN-01] 누름', () {}); }\n"
    t_new = "void main() { test('[QO-01] a', () {}); test('[QN-01] 누름', () {}); }\n"
    sup = [
        ("표기를 갖춘 대체(옛 태그는 새 ID 로 옮김)", old_ok, new_ok, t_new, None, []),
        ("옛 스펙 줄에 표기가 없다", old_bare, new_ok, t_new, "n", ["[대체됨 → QN-01]"]),
        ("대체된 옛 태그가 남은 시험(새 스펙)", old_ok, new_ok, t_old, "n", ["대체된 QO-02"]),
        ("대체된 옛 태그가 남은 시험(옛 스펙)", old_ok, new_ok, t_old, "o", ["대체된 QO-02"]),
        ("선언 없이 옛 스펙에만 표기", old_ok, "<!-- ac-prefix: QN -->\n- QN-01 · 눌러야 넘어간다\n", t_new, "o", ["선언한 스펙이 없다"]),
        ("선언의 새 ID 가 그 스펙에 없다", old_ok, "<!-- ac-prefix: QN -->\n- QN-01 · 누름\n  대체: QO-02 → QN-07\n", t_new, "n",
         ["QN-07"]),
        ("없는 옛 ID 를 대체", old_ok, "<!-- ac-prefix: QN -->\n- QN-01 · 누름\n  대체: QO-09 → QN-01\n", t_new, "n", ["QO-09"]),
    ]
    for label, o_md, n_md, tbody, which, needles in sup:
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "ai_specs").mkdir()
            (root / "test").mkdir()
            (root / "ai_specs" / "o.md").write_text(o_md, encoding="utf-8")
            (root / "ai_specs" / "n.md").write_text(n_md, encoding="utf-8")
            (root / "test" / "x_test.dart").write_text(tbody, encoding="utf-8")
            got = {k: at.check(f"ai_specs/{k}.md", str(root))["problems"] for k in ("o", "n")}
            if not needles:
                if got["o"] or got["n"]:
                    fails.append(f"ac_trace 대체: {label} 를 거부했다: {got}")
                elif at.check_spec("ai_specs/n.md", str(root))["problems"]:
                    fails.append(f"ac_trace 대체: {label} 를 스펙 미리 보기가 거부했다")
                continue
            joined = " / ".join(got[which])
            for nd in needles:
                if nd not in joined:
                    fails.append(f"ac_trace 대체: {label} 를 «{nd}» 로 거부하지 않았다: {joined or '통과'}")
            if label == "옛 스펙 줄에 표기가 없다" and "[대체됨" not in " ".join(at.check_spec("ai_specs/n.md", str(root))["problems"]):
                fails.append("ac_trace 대체: 스펙 미리 보기(승인 전)가 옛 스펙 표기 누락을 보지 않았다")
    # 시험 지문: 태그 단 시험 + 그 시험이 상대경로로 부르는 test/ 도우미
    helper = "String expected() => '값';\n"
    tagged = ("import '../support/h.dart';\nimport 'package:app/x.dart';\n"
              "void main() {\n  test('[QG-01] a', () { expect(f(), expected()); });\n}\n")
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root / "test" / "f").mkdir(parents=True)
        (root / "test" / "support").mkdir()
        (root / "lib").mkdir()

        (root / "test" / "f" / "a_test.dart").write_text(tagged, encoding="utf-8")
        (root / "test" / "support" / "h.dart").write_text(helper, encoding="utf-8")
        (root / "test" / "f" / "u_test.dart").write_text("void main() {}\n", encoding="utf-8")
        (root / "lib" / "x.dart").write_text("int f() => 1;\n", encoding="utf-8")
        base = at.tests_fingerprint(str(root), "QG")
        if base["files"] != ["test/f/a_test.dart"] or base["helpers"] != ["test/support/h.dart"]:
            fails.append(f"ac_trace 지문: 태그 단 시험·도우미를 못 모았다: {base}")

        def after(path, body, label, same):
            p = root / path
            keep = p.read_text(encoding="utf-8") if p.exists() else None
            p.write_text(body, encoding="utf-8")
            now = at.tests_fingerprint(str(root), "QG")["digest"]
            if (now == base["digest"]) != same:
                fails.append(f"ac_trace 지문: {label} 에서 지문이 {'바뀌었다' if same else '그대로다'}")
            if keep is None:
                p.unlink()
            else:
                p.write_text(keep, encoding="utf-8")
        after("test/f/a_test.dart", "// 설명\n" + tagged.replace("expect(f(), expected());", "expect( f( ),\n      expected( ) ) ;"),
              "주석·공백만 바꾼 시험(동치 리팩터)", True)
        after("lib/x.dart", "int f() => 2;\n", "lib/ 만 바뀜", True)
        after("test/f/u_test.dart", "void main() { test('x', () {}); }\n", "태그 없는 다른 시험만 바뀜", True)
        after("test/f/a_test.dart", tagged.replace("expect(f(), expected());", "expect(f(), isNotNull);"), "단언을 약하게 고친 시험", False)
        after("test/f/a_test.dart", tagged.replace("'[QG-01] a'", "'[QG-01]  a'"), "시험 이름 문자열 안의 공백", False)
        after("test/support/h.dart", "String expected() => anything;\n", "도우미를 고침", False)
        after("test/f/b_test.dart", "void main() { test('[QG-02] b', () {}); }\n", "태그 단 시험 파일이 늘어남", False)
    if len(cases) < 9 or len(sup) < 7:  # 지금 실제 건수. 목록을 비워도 초록이 되지 않게 한다
        fails.append(f"ac_trace 가드: 시험 목록이 줄었다(cases {len(cases)}/9 · sup {len(sup)}/7)")
    return fails


def _clitest_policy(seed):
    """검증 정책의 CLI 배선 — 표지 · 라운드 기록 · 새 head 에서 라운드 잇기와 닫기 · 3·4라운드 STOP · 원인 분석 ·
    마무리 정리. 거부는 명령이 내는 문구와 «파일 미변경» 으로 본다 — validate 도 같은 기록을 막으므로, 문구를 안 보면
    명령의 사전 검사를 지워도 초록으로 남는다."""
    import tempfile
    fails = []
    genv = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    with tempfile.TemporaryDirectory() as d:
        repo = Path(d) / "repo"
        repo.mkdir()

        def g(*args):                                     # 마무리 정리 봉인(--triage-fix)과 fixed 근거(--ref)는 진짜 git 으로 본다
            return subprocess.run(["git", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "-C", str(repo),
                                   *args], capture_output=True, text=True, env=genv)
        g("init", "-q"); g("config", "user.email", "t@t"); g("config", "user.name", "t")

        def commit(path, body):
            fp = repo / path
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(body, encoding="utf-8")
            g("add", "-A"); g("commit", "-q", "-m", body)
            return g("rev-parse", "HEAD").stdout.strip()
        k1 = commit("lib/feature/s/ui/s_page.dart", "base")
        k2 = commit("lib/feature/s/ui/s_page.dart", "triage fix")              # 마무리 정리에서 고친 커밋(화면 파일이어도 받는다)
        k3 = commit("test/feature/s/s_test.dart", "more")
        if not all(_SHA.match(h or "") for h in (k1, k2, k3)):
            return ["CLI 정책: 시험용 git 저장소를 만들지 못했다"]
        sp, stp = Path(d) / "state.json", Path(d) / "status.md"
        sp.write_text(json.dumps(seed, ensure_ascii=False), encoding="utf-8")
        env = {**genv, "DLP_ROOT": d, "DLP_STATE": str(sp), "DLP_STATUS": str(stp), "DLP_GIT_ROOT": str(repo)}

        close_ids = {"pol/c"}                             # 1라운드 종료 표지를 그대로 두는 트랙(CLOSE_RULE 주석)
        added_close = []                                  # add-track 이 붙인 표지 — 나머지 트랙은 떼어 2라운드 규칙을 본다

        def run(*args):
            r = subprocess.run([sys.executable, str(Path(__file__)), *args], env=env, capture_output=True, text=True)
            if r.returncode == 0 and args[:1] == ("add-track",) and len(args) > 1:
                st0 = json.loads(sp.read_text(encoding="utf-8"))
                for t0 in st0["tracks"]:
                    if t0["id"] == args[1]:
                        t0["revisions"][0].pop("ac_trace", None)          # 수용조건 대조 표지는 _clitest_ac 가 본다
                        if args[1] not in close_ids:
                            added_close.append(t0["revisions"][0].pop("close_rule", None))
                sp.write_text(json.dumps(st0, ensure_ascii=False, indent=2), encoding="utf-8")
            return r.returncode, (r.stdout + r.stderr)

        def rv(tid="pol/x"):
            st_ = json.loads(sp.read_text(encoding="utf-8"))
            return next(t for t in st_["tracks"] if t["id"] == tid)["revisions"][0]

        def line(br="polb"):
            return next((l_ for l_ in run("route")[1].splitlines() if l_.startswith(br)), "")

        def refused(args, needle, why):
            before = sp.read_bytes()
            rc_, out_ = run(*args)
            if rc_ == 0 or needle not in out_ or sp.read_bytes() != before or "Traceback" in out_:
                fails.append(f"CLI 정책: {why} 가 그 이유로 거부되지 않음: rc={rc_} {out_.strip()[-140:]}")

        def ok(args, why):
            rc_, out_ = run(*args)
            if rc_ != 0:
                fails.append(f"CLI 정책: {why} 실패: {' '.join(args)} → {out_.strip()[-160:]}")
            return rc_ == 0

        cy = ["--resolved", "0", "--remaining", "0"]
        cz = "lib/feature/s/ui/s_page.dart:1 재진입 가드가 같은 상태를 두 번 낸다"   # 원인 분석 근거 — 시험 저장소에 있는 파일:라인
        setup = [["add-track", "pol/x", "--feature", "pol", "--title", "pol", "--branch", "polb"],
                 ["set-sim", "polb", "UDID-POL"], ["set-track-status", "pol/x", "active"],
                 ["set-phase", "pol/x", "v1", "P1", "pass", "--side", "logic"],
                 ["set-phase", "pol/x", "v1", "P1", "pass", "--side", "ui"],
                 ["set-lane", "pol/x", "v1", "full", "--by", "개발자", "--at", "2026-11-02", "--recommended", "full"],
                 ["approve", "pol/x", "v1", "--logic", "--ui", "--at", "2026-11-02", "--rois-digest", "d"],
                 ["add-evidence", "pol/x", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", "PH1"],
                 ["set-phase", "pol/x", "v1", "P2", "pass", "--side", "logic"],
                 ["set-phase", "pol/x", "v1", "P2", "pass", "--side", "ui"]]
        if not all(ok(a_, "준비") for a_ in setup):
            return fails
        if rv().get("verify_rule") != VERIFY_RULE:
            fails.append(f"CLI 정책: add-track 이 새 리비전에 검증 정책 표지를 붙이지 않았다: {sorted(rv())}")
        # 라운드 기록 — 검증자 수가 없거나 모자라면 거부
        refused(["add-cycle", "pol/x", "v1", "--phase", "P3", "--high", "1", "--medium", "0", "--low", "0", *cy],
                "--verifier-count≥2", "검증자 수 없는 정책 라운드")
        refused(["add-cycle", "pol/x", "v1", "--phase", "P3", "--high", "1", "--medium", "0", "--low", "0", *cy,
                 "--verifier-count", "1"], "--verifier-count≥2", "검증자 1명 정책 라운드")
        refused(["add-cycle", "pol/x", "v1", "--phase", "P3", "--high", "0", "--medium", "1", "--low", "0", *cy,
                 "--verifier-count", "2", "--gaps", "1"], "--gaps 는 P5", "P3 라운드의 --gaps")
        ok(["add-cycle", "pol/x", "v1", "--phase", "P3", "--high", "1", "--medium", "0", "--low", "0", *cy,
            "--verifier-count", "2"], "P3 1라운드(HIGH 1)")
        if "ACTION → visual-verify" not in line() or "2라운드" not in line():
            fails.append(f"CLI 정책: 1라운드 HIGH 뒤 P3 2라운드가 아니다: {line()}")
        # 고친 뒤 새 head — 도는 중인 검증은 라운드를 이어 센다
        ok(["add-evidence", "pol/x", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", "PH2"], "새 head 게이트")
        if len(policy_rounds(rv(), "P3")) != 1 or "round_from" in rv()["phases"]["P3"]:
            fails.append(f"CLI 정책: 도는 중인 P3 검증을 새 head 에서 닫았다(라운드를 이어 세야): {rv()['phases']['P3']}")
        ok(["add-cycle", "pol/x", "v1", "--phase", "P3", "--high", "0", "--medium", "1", "--low", "1", *cy,
            "--verifier-count", "2"], "P3 2라운드(깨끗 · MED 1 · LOW 1)")
        refused(["add-cycle", "pol/x", "v1", "--phase", "P3", "--high", "0", "--medium", "0", "--low", "0", *cy,
                 "--verifier-count", "2"], "마쳤다", "마친 검증에 3라운드")
        refused(["add-evidence", "pol/x", "v1", "review", "--phase", "P3", "--verifier-count", "1", "--verdict", "SOUND",
                 "--head-commit", "PH2"], "검증 정책", "정책 리비전의 1명 리뷰")
        ok(["add-evidence", "pol/x", "v1", "review", "--phase", "P3", "--verifier-count", "2", "--verdict", "SOUND",
            "--head-commit", "PH2"], "정책 리비전의 2명 리뷰")
        ok(["set-phase", "pol/x", "v1", "P3", "pass"], "P3 pass")
        if "ACTION → feature-runtime-qa" not in line():          # 마무리 정리는 P3~P5 를 모두 마친 뒤 한 번 — P3 뒤에는 P4 다
            fails.append(f"CLI 정책: P3 를 마쳤는데 P4 로 가지 않는다: {line()}")
        tri = ["add-triage", "pol/x", "v1", "--phase", "P3", "--desc", "간격 2pt", "--fix", "padding 조정"]
        refused([*tri, "--severity", "low", "--impact", "L", "--difficulty", "L", "--time", "M", "--status", "reported"],
                "reported 로 남길 수 없다", "고쳐야 하는 항목(합 4)을 reported")
        refused(["add-triage", "pol/x", "v1", "--phase", "P4", "--severity", "low", "--desc", "x", "--fix", "y",
                 "--impact", "H", "--difficulty", "H", "--time", "H", "--status", "reported"], "마치지 않았다", "검증 전 정리")
        refused([*tri[:-4], "--desc", " ", "--fix", "y", "--severity", "low", "--impact", "H", "--difficulty", "H",
                 "--time", "H", "--status", "reported"], "비지 않아야", "빈 상세 내용")
        ok([*tri, "--severity", "medium", "--impact", "L", "--difficulty", "L", "--time", "H", "--status", "reported"],
           "MED 보고 항목(합 5)")
        refused([*tri, "--severity", "medium", "--impact", "H", "--difficulty", "H", "--time", "H", "--status", "reported"],
                "이미 적었다", "MED 개수 초과")
        refused([*tri, "--severity", "low", "--impact", "L", "--difficulty", "L", "--time", "H", "--status", "fixed",
                 "--ref", k2], "고칠 항목이 아니다", "고칠 항목이 아닌(합 5) fixed")
        refused([*tri, "--severity", "low", "--impact", "L", "--difficulty", "L", "--time", "M", "--status", "fixed"],
                "fixed 는 --ref 가 필요하다", "근거 없는 fixed")
        refused([*tri, "--severity", "low", "--impact", "L", "--difficulty", "L", "--time", "M", "--status", "fixed",
                 "--ref", "deadbeef1"], "fixed 는 --ref 가 필요하다", "git 이 모르는 커밋을 근거로 한 fixed")
        refused([*tri, "--severity", "low", "--impact", "H", "--difficulty", "H", "--time", "H", "--status", "reported",
                 "--ref", k2], "--ref 를 받지 않는다", "근거를 단 reported")
        ok([*tri, "--severity", "low", "--impact", "L", "--difficulty", "L", "--time", "M", "--status", "fixed",
            "--ref", "test/feature/s/s_test.dart"], "LOW 고친 항목(합 4, 시험 경로 근거)")
        last = (rv().get("triage") or [{}])[-1]
        if (last.get("rule"), last.get("must_fix"), last.get("cycle"), last.get("status"), last.get("id"), last.get("ref")) != \
                (TRIAGE_FIX_RULE, True, 2, "fixed", "T2", "test/feature/s/s_test.dart"):
            fails.append(f"CLI 정책: 정리 항목이 규칙·판정·라운드를 바르게 남기지 않았다: {last}")
        if "ACTION → feature-runtime-qa" not in line():
            fails.append(f"CLI 정책: P3 를 마치고 정리까지 했는데 P4 로 가지 않는다: {line()}")
        # P4 — 3라운드 HIGH STOP · 원인 분석 · 4라운드 HIGH 보고 STOP · 5라운드 거부
        for i in range(3):
            ok(["add-cycle", "pol/x", "v1", "--phase", "P4", "--high", "1", "--medium", "0", "--low", "0", *cy,
                "--verifier-count", "2"], f"P4 {i + 1}라운드 HIGH")
        if "STOP" not in line() or "원인 분석" not in line():
            fails.append(f"CLI 정책: P4 3라운드 HIGH 인데 원인 분석 STOP 이 아니다: {line()}")
        refused(["add-cycle", "pol/x", "v1", "--phase", "P4", "--high", "0", "--medium", "0", "--low", "0", *cy,
                 "--verifier-count", "2"], "적은 뒤에 연다", "원인 분석 없는 4라운드")
        refused(["ack-analysis", "pol/x", "v1", "--phase", "P4", "--by", "개발자", "--cause", cz, "--policy-conflict", "yes"],
                "add-block", "블록 없는 정책 충돌 분석")
        refused(["ack-analysis", "pol/x", "v1", "--phase", "P3", "--by", "개발자", "--cause", cz, "--policy-conflict", "no"],
                "3라운드에 HIGH 가 남은 상태가 아니다", "STOP 이 아닌 단계의 분석")
        refused(["ack-analysis", "pol/x", "v1", "--phase", "P4", "--by", " ", "--cause", cz, "--policy-conflict", "no"],
                "비지 않아야", "빈 분석자")
        for bad_c, why_c in (("재진입", "20자 미만"), ("재진입 가드가 같은 상태를 두 번 내서 화면이 두 번 그려진다", "파일:라인 없음"),
                             ("lib/feature/s/ui/none_page.dart:1 재진입 가드가 같은 상태를 두 번 낸다", "없는 파일"),
                             ("lib/feature/s/ui/s_page.dart:9 재진입 가드가 같은 상태를 두 번 낸다", "파일 범위 밖 라인")):
            refused(["ack-analysis", "pol/x", "v1", "--phase", "P4", "--by", "격리 분석", "--cause", bad_c, "--policy-conflict", "no"],
                    "--cause 에 «왜 같은 오류가 계속 나는가»", f"원인 분석 근거 {why_c}")
        ok(["ack-analysis", "pol/x", "v1", "--phase", "P4", "--by", "격리 분석", "--cause", cz,
            "--policy-conflict", "no"], "원인 분석 기록")
        if "ACTION → feature-runtime-qa" not in line() or "4라운드" not in line():
            fails.append(f"CLI 정책: 원인 분석 뒤 4라운드가 열리지 않았다: {line()}")
        refused(["ack-analysis", "pol/x", "v1", "--phase", "P4", "--by", "u", "--cause", cz, "--policy-conflict", "no"],
                "이미 있다", "같은 검증의 두 번째 분석")
        ok(["add-cycle", "pol/x", "v1", "--phase", "P4", "--high", "1", "--medium", "0", "--low", "0", *cy,
            "--verifier-count", "2"], "P4 4라운드 HIGH")
        if "STOP" not in line() or "사용자에게 보고" not in line():
            fails.append(f"CLI 정책: P4 4라운드 HIGH 인데 사용자 보고 STOP 이 아니다: {line()}")
        refused(["add-cycle", "pol/x", "v1", "--phase", "P4", "--high", "0", "--medium", "0", "--low", "0", *cy,
                 "--verifier-count", "2"], "더 열지 않고", "5라운드")
        # 새 head — 마친 P3 검증은 닫고(새 검증), 도는 중인 P4 검증은 이어 센다
        n_cy = len(rv().get("cycles", []))
        ok(["add-evidence", "pol/x", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", "PH3"], "새 head 게이트 2")
        r3 = rv()
        if r3["phases"]["P3"].get("round_from") != n_cy or policy_rounds(r3, "P3") != []:
            fails.append(f"CLI 정책: 마친 P3 검증을 새 head 에서 닫지 않았다: {r3['phases']['P3']}")
        if len(policy_rounds(r3, "P4")) != 4 or "round_from" in r3["phases"]["P4"] or "STOP" not in line():
            fails.append(f"CLI 정책: 도는 중인 P4 검증(4라운드 HIGH)을 새 head 가 풀었다: {r3['phases']['P4']} {line()}")
        # 정책 충돌 — 사용자 답(resolve-block)을 받은 ⛔BLOCK 을 가리켜야 4라운드가 열린다. 3라운드 앞에 세운 블록은 안 된다
        ok(["add-block", "pol/x", "v1", "--id", "VP0", "--user-literal", "앞서 물은 다른 질문"], "3라운드 앞 블록")
        ok(["resolve-block", "pol/x", "v1", "--id", "VP0", "--resolution", "답"], "3라운드 앞 블록 답")
        for i in range(3):
            ok(["add-cycle", "pol/x", "v1", "--phase", "P5", "--high", "1", "--medium", "0", "--low", "0", *cy,
                "--verifier-count", "2"], f"P5 {i + 1}라운드 HIGH")
        ok(["add-block", "pol/x", "v1", "--id", "VP1", "--user-literal", "시안과 승인 스펙이 다르다"], "정책 충돌 블록")
        refused(["ack-analysis", "pol/x", "v1", "--phase", "P5", "--by", "u", "--cause", cz, "--policy-conflict", "yes",
                 "--block", "VP1"], "아직 사용자 답을 받지 않았다", "답 없는 블록을 가리킨 분석")
        ok(["resolve-block", "pol/x", "v1", "--id", "VP1", "--resolution", "시안을 따른다"], "블록 답")
        refused(["ack-analysis", "pol/x", "v1", "--phase", "P5", "--by", "u", "--cause", cz, "--policy-conflict", "yes",
                 "--block", "VP0"], "적은 뒤에 세운 블록이 아니다", "3라운드 앞에 세운 블록을 가리킨 분석")
        ok(["ack-analysis", "pol/x", "v1", "--phase", "P5", "--by", "u", "--cause", cz, "--policy-conflict", "yes",
            "--block", "VP1"], "답 받은 블록을 가리킨 분석")
        an = (rv().get("analyses") or [{}])[-1]
        if (an.get("phase"), an.get("policy_conflict"), an.get("block")) != ("P5", True, "VP1"):
            fails.append(f"CLI 정책: 정책 충돌 분석이 블록과 함께 남지 않았다: {an}")
        # 마무리 정리 봉인(--triage-fix) — P3~P5 를 마치고 정리를 다 적은 뒤 고친 커밋은 게이트만 다시 초록으로
        two = ["--high", "0", "--medium", "0", "--low", "0", "--verifier-count", "2", *cy]
        sseq = [["add-track", "pol/s", "--feature", "s", "--title", "s", "--branch", "pols"],
                ["set-sim", "pols", "UDID-POLS"], ["set-track-status", "pol/s", "active"],
                ["set-phase", "pol/s", "v1", "P1", "pass", "--side", "logic"], ["set-phase", "pol/s", "v1", "P1", "pass", "--side", "ui"],
                ["set-lane", "pol/s", "v1", "full", "--by", "개발자", "--at", "2026-11-02", "--recommended", "full"],
                ["approve", "pol/s", "v1", "--logic", "--ui", "--at", "2026-11-02", "--rois-digest", "d"],
                ["add-evidence", "pol/s", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", k1],
                ["set-phase", "pol/s", "v1", "P2", "pass", "--side", "logic"], ["set-phase", "pol/s", "v1", "P2", "pass", "--side", "ui"],
                ["add-cycle", "pol/s", "v1", "--phase", "P3", *two],
                ["add-cycle", "pol/s", "v1", "--phase", "P3", "--high", "0", "--medium", "0", "--low", "1", "--verifier-count", "2", *cy],
                ["add-evidence", "pol/s", "v1", "review", "--phase", "P3", "--verifier-count", "2", "--verdict", "SOUND", "--head-commit", k1],
                ["set-phase", "pol/s", "v1", "P3", "pass"],
                ["add-cycle", "pol/s", "v1", "--phase", "P4", *two], ["add-cycle", "pol/s", "v1", "--phase", "P4", *two],
                ["add-evidence", "pol/s", "v1", "review", "--phase", "P4", "--verifier-count", "2", "--verdict", "SOUND", "--head-commit", k1],
                ["set-phase", "pol/s", "v1", "P4", "pass"],
                ["add-cycle", "pol/s", "v1", "--phase", "P5", *two], ["add-cycle", "pol/s", "v1", "--phase", "P5", *two],
                ["add-evidence", "pol/s", "v1", "review", "--phase", "P5", "--verifier-count", "2", "--verdict", "SOUND", "--head-commit", k1],
                ["set-phase", "pol/s", "v1", "P5", "pass"],
                ["set-counts", "pol/s", "v1", "--open-gaps", "0", "--needs-sim", "0"],
                ["set-phase", "pol/s", "v1", "P6", "skip", "--skip-reason", "derived"], ["set-head", "pol/s", "v1", k1]]
        if all(ok(a_, "봉인 준비") for a_ in sseq):
            gate2 = ["add-evidence", "pol/s", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", k2, "--triage-fix"]
            if "add-triage" not in line("pols") or "STOP" in line("pols"):
                fails.append(f"CLI 정책 봉인: P3~P6 를 마쳤는데 마무리 정리 안내가 아니다: {line('pols')}")
            refused(gate2, "마무리 정리가 다 적히지 않았다", "정리 전 --triage-fix")
            ok(["add-triage", "pol/s", "v1", "--phase", "P3", "--severity", "low", "--desc", "여백 1pt", "--fix", "padding 조정",
                "--impact", "L", "--difficulty", "L", "--time", "L", "--status", "fixed", "--ref", k2], "고친 정리 항목")
            if "--triage-fix" not in line("pols") or run("mark-track-done", "pol/s")[0] == 0:
                fails.append(f"CLI 정책 봉인: 봉인 전인데 완료로 쳤거나 --triage-fix 안내가 아니다: {line('pols')}")
            refused([*gate2, "--carry-p3"], "--carry-p3 와 함께 쓰지 않는다", "--carry-p3 와 같이 쓴 --triage-fix")
            refused(["add-evidence", "pol/s", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", k1, "--triage-fix"],
                    "새 head 가 앞 head 와 같다", "같은 head 의 --triage-fix")
            refused(["add-evidence", "pol/s", "v1", "gate", "--phase", "P2", "--result", "RED", "--head-commit", k2, "--triage-fix"],
                    "P2 GREEN 게이트에만", "RED 게이트의 --triage-fix")
            loops0 = rv("pol/s").get("loops")
            ok(gate2, "--triage-fix 게이트")
            rs = rv("pol/s")
            sl = (rs.get("triage_seals") or [{}])[-1]
            if any(rs["phases"][p_].get("status") != "pass" for p_ in ("P3", "P4", "P5")) or rs["phases"]["P6"].get("status") != "skip" \
                    or rs["counts"] != {"open_gaps": 0, "needs_sim": 0}:
                fails.append(f"CLI 정책 봉인: --triage-fix 가 P3~P6 통과나 counts 를 되돌렸다: {rs['phases']} {rs['counts']}")
            if (sl.get("from_head"), sl.get("to_head"), sl.get("paths"), sl.get("items")) != (k1, k2, ["lib/feature/s/ui/s_page.dart"], ["T1"]):
                fails.append(f"CLI 정책 봉인: 봉인이 앞·새 head · 바뀐 파일 · 항목을 바르게 남기지 않았다: {sl}")
            if rs.get("loops") != loops0:
                fails.append(f"CLI 정책 봉인: --triage-fix 가 검증-수정 반복을 셌다: {loops0} → {rs.get('loops')}")
            moved = [e for e in rs["evidence"] if e.get("triage_from") == k1 and e.get("head_commit") == k2]
            if sorted(e.get("phase") for e in moved) != ["P3", "P4", "P5"] or any(e.get("verifier_count") != 2 for e in moved):
                fails.append(f"CLI 정책 봉인: P3~P5 리뷰를 새 head 로 옮겨 적지 않았다: {moved}")
            if any(len(policy_rounds(rs, p_)) != 2 for p_ in ("P3", "P4", "P5")):
                fails.append("CLI 정책 봉인: --triage-fix 가 마친 검증을 닫았다(새 검증을 열면 안 된다)")
            ok(["set-head", "pol/s", "v1", k2], "봉인 head")
            if "pols [pol/s]: DONE" not in run("route")[1]:
                fails.append(f"CLI 정책 봉인: 봉인 뒤 DONE 이 아니다: {line('pols')}")
            refused(["add-evidence", "pol/s", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", k3, "--triage-fix"],
                    "봉인할 fixed 항목이 없다", "고친 항목 없이 --triage-fix")
            ok(["mark-track-done", "pol/s"], "봉인 뒤 완료")
        refused(["add-evidence", "t/x", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", k2, "--triage-fix"],
                "검증 정책 리비전이 아니다", "옛 리비전의 --triage-fix")
        # 한 ⛔ 로 두 분석을 닫지 않는다 — 분석마다 그 단계의 정책 충돌을 따로 묻는다
        hd = ["--high", "1", "--medium", "0", "--low", "0", "--verifier-count", "2", *cy]
        dseq = [["add-track", "pol/d", "--feature", "d", "--title", "d", "--branch", "pold"]] + \
               [["add-cycle", "pol/d", "v1", "--phase", p_, *hd] for p_ in ("P3", "P4") for _ in range(3)] + \
               [["add-block", "pol/d", "v1", "--id", "VD", "--user-literal", "시안과 스펙이 다르다"],
                ["resolve-block", "pol/d", "v1", "--id", "VD", "--resolution", "시안"],
                ["ack-analysis", "pol/d", "v1", "--phase", "P3", "--by", "u", "--cause", cz, "--policy-conflict", "yes", "--block", "VD"]]
        if all(ok(a_, "두 분석 준비") for a_ in dseq):
            refused(["ack-analysis", "pol/d", "v1", "--phase", "P4", "--by", "u", "--cause", cz, "--policy-conflict", "yes",
                     "--block", "VD"], "이미 다른 원인 분석이 가리킨다", "같은 ⛔ 로 두 번째 분석")
        # P5 --gaps — 확정 GAP 은 정리에서 빠진다(받은 뒤 그만큼 적으면 초과로 거부)
        g5 = ["add-cycle", "pol/g", "v1", "--phase", "P5", "--verifier-count", "2", *cy]
        if ok(["add-track", "pol/g", "--feature", "g", "--title", "g", "--branch", "polg"], "GAP 트랙") \
                and ok([*g5, "--high", "0", "--medium", "0", "--low", "0"], "P5 1라운드") \
                and ok([*g5, "--high", "0", "--medium", "1", "--low", "1", "--gaps", "1"], "P5 2라운드(확정 GAP 1)"):
            if rv("pol/g")["cycles"][-1].get("gaps") != 1:
                fails.append(f"CLI 정책: --gaps 가 사이클에 남지 않았다: {rv('pol/g')['cycles'][-1]}")
            gt = ["add-triage", "pol/g", "v1", "--phase", "P5", "--desc", "남은 지적", "--fix", "다음 회차", "--impact", "H",
                  "--difficulty", "H", "--time", "H", "--status", "reported"]
            ok([*gt, "--severity", "medium"], "GAP 을 뺀 정리 1건")
            refused([*gt, "--severity", "low"], "확정 GAP 1 제외", "확정 GAP 을 뺀 수를 넘는 정리 항목")
        # 옛 리비전(시드의 t/x — 표지 없음)은 새 명령·새 인자를 받지 않는다
        refused(["add-triage", "t/x", "v1", "--phase", "P3", "--severity", "low", "--desc", "x", "--fix", "y",
                 "--impact", "H", "--difficulty", "H", "--time", "H", "--status", "reported"], "add-deferred", "옛 리비전 정리")
        refused(["ack-analysis", "t/x", "v1", "--phase", "P3", "--by", "u", "--cause", cz, "--policy-conflict", "no"],
                "검증 정책 리비전에만", "옛 리비전 원인 분석")
        refused(["add-cycle", "t/x", "v1", "--phase", "P3", "--high", "0", "--medium", "0", "--low", "0", *cy,
                 "--verifier-count", "3"], "옛 리비전은 받지 않는다", "옛 리비전 라운드의 검증자 수")
        # 1라운드 종료 표지(CLOSE_RULE 주석) — add-track 이 붙이고, 1라운드 HIGH 0 이면 마친다
        if not added_close or any(v != CLOSE_RULE for v in added_close):
            fails.append(f"CLI 정책: add-track 이 새 리비전에 1라운드 종료 표지를 붙이지 않았다: {added_close}")
        c1 = ["add-cycle", "pol/c", "v1", "--verifier-count", "2", *cy, "--medium", "0", "--low", "0"]
        if ok(["add-track", "pol/c", "--feature", "c", "--title", "c", "--branch", "polc"], "1라운드 종료 트랙"):
            if not close_rule_on(rv("pol/c")):
                fails.append(f"CLI 정책: 1라운드 종료 트랙에 표지가 없다: {sorted(rv('pol/c'))}")
            ok([*c1, "--phase", "P3", "--high", "0"], "1라운드 종료 P3 1라운드(깨끗)")
            if not policy_converged(rv("pol/c"), "P3"):
                fails.append("CLI 정책: 1라운드 종료 트랙의 P3 가 1라운드 깨끗으로 마치지 않았다")
            refused([*c1, "--phase", "P3", "--high", "0"], "마쳤다", "1라운드로 마친 검증에 2라운드")
            ok([*c1, "--phase", "P4", "--high", "1"], "1라운드 종료 P4 1라운드(HIGH)")
            if policy_converged(rv("pol/c"), "P4"):
                fails.append("CLI 정책: 1라운드 종료 트랙의 P4 가 HIGH 라운드로 마쳤다")
        # set-close-rule — 도는 검증 정책 리비전에 표지를 붙인다(사람 결정 기록)
        sc_ = {"--by": "u", "--at": "2026-11-03", "--reason": "r"}
        for miss_ in sc_:
            args_ = [x for k_, v_ in sc_.items() if k_ != miss_ for x in (k_, v_)]
            refused(["set-close-rule", "pol/x", "v1", *args_], miss_, f"{miss_} 없는 set-close-rule")
        refused(["set-close-rule", "pol/x", "v1", "--by", " ", "--at", "2026-11-03", "--reason", "r"], "--by", "공백 --by set-close-rule")
        refused(["set-close-rule", "pol/x", "v1", "--by", "u", "--at", "2026-11-03", "--reason", "r", "--page", ""], "--page",
                "빈 --page set-close-rule")
        refused(["set-close-rule", "t/x", "v1", "--by", "u", "--at", "2026-11-03", "--reason", "r"], "검증 정책 리비전(verify_rule)에만",
                "옛 리비전 set-close-rule")
        refused(["set-close-rule", "pol/c", "v1", "--by", "u", "--at", "2026-11-03", "--reason", "r"], "이미", "두 번째 set-close-rule")
        refused(["set-close-rule", "pol/g", "v1", "--by", "u", "--at", "2026-11-03", "--reason", "r"],
                "P5 1라운드에서 검증을 마쳤는데", "1라운드 깨끗 뒤 라운드가 더 있는 리비전에 표지")
        e1 = ["add-cycle", "pol/e", "v1", "--phase", "P5", "--verifier-count", "2", *cy, "--high", "0", "--medium", "0", "--low", "0"]
        if ok(["add-track", "pol/e", "--feature", "e", "--title", "e", "--branch", "pole"], "표지를 뗀 트랙") and ok(e1, "P5 1라운드(깨끗)"):
            if policy_converged(rv("pol/e"), "P5"):
                fails.append("CLI 정책: 표지 없는 정책 리비전이 1라운드로 마쳤다")
            ok(["set-close-rule", "pol/e", "v1", "--by", "사용자", "--at", "2026-11-03", "--reason", "1라운드 HIGH 0이면 끝",
                "--page", "https://claude.ai/artifact/x"], "set-close-rule")
            if not policy_converged(rv("pol/e"), "P5") or rv("pol/e").get("close_rule_set", {}).get("by") != "사용자":
                fails.append(f"CLI 정책: set-close-rule 뒤 P5 가 1라운드로 마치지 않거나 기록이 없다: {rv('pol/e').get('close_rule_set')}")
        if ok(["add-track", "pol/panel", "--feature", "panel", "--title", "panel", "--branch", "panel"], "격리 패널 트랙"):
            review = ["add-evidence", "pol/panel", "v1", "review", "--phase", "P3", "--verdict", "SOUND", "--head-commit", "PANEL"]
            cycle = ["add-cycle", "pol/panel", "v1", "--phase", "P3", "--high", "0", "--medium", "0", "--low", "0"]
            author = ["--author-id", "codex:/root/author"]
            one = ["--verifier-id", "codex:/root/reviewer-a"]
            two = ["--verifier-id", "codex:/root/reviewer-b"]
            for cmd in (review, cycle):
                refused([*cmd, *author, *one], "≥2", "격리 검증자 한 명")
                refused([*cmd, *author, *one, *one], "중복", "같은 격리 검증자 두 표")
                refused([*cmd, *author, *one, "--verifier-id", "claude:/ROOT/AUTHOR"], "자기검증", "작업자 표")
                refused([*cmd, *author, *one, "--verifier-count", "2"], "실제 --verifier-id 수", "숫자로 검증자 수 늘리기")
                refused([*cmd, *one, *two], "--author-id", "작업자 신원 누락")
                ok([*cmd, *author, *one, *two], "격리 검증자 두 명 기록")
            r = rv("pol/panel")
            lr, cy_panel = latest_review(r, "P3"), r["cycles"][-1]
            ids = ["codex:/root/reviewer-a", "codex:/root/reviewer-b"]
            if (not has_review(r, "P3") or not round_clean(cy_panel, r)
                    or any(e.get("verifier_ids") != ids or e.get("verifier_count") != 2 for e in (lr, cy_panel))):
                fails.append("CLI 정책: 격리 패널의 실제 검증자 신원과 정족수가 보존되지 않았다")
            for item in (lr, cy_panel):
                broken = {k: v for k, v in item.items() if k != "verifier_ids"}
                if _isolated_quorum(broken, r):
                    fails.append("CLI 정책: 검증자 신원을 삭제한 격리 패널을 정족수로 인정했다")
            refused([*review, "--codex"], "verifier-count", "Codex 플래그만 쓴 리뷰")
        rc, out = run("validate")
        if "VALIDATE OK" not in out:
            fails.append(f"CLI 정책: 기록 뒤 validate 실패: {out.strip()[:200]}")
    return fails


def _clitest_review_min(run, sp, reviews_of_tx):
    """리비전별 리뷰 정족수의 CLI 배선. 거부는 명령이 내는 문구와 «파일 미변경» 으로 본다 — validate
    (I-RM · I-EV)도 같은 기록을 막으므로, 문구를 안 보면 명령의 사전 검사를 지워도 초록으로 남는다."""
    fails = []
    # (b) 필드 없는 리비전(t/x)은 2명 리뷰를 예전 문구 그대로 거부한다
    n_tx = len(reviews_of_tx())
    rc, out = run("add-evidence", "t/x", "v1", "review", "--phase", "P3", "--verifier-count", "2",
                  "--verdict", "SOUND", "--head-commit", "H")
    if rc == 0 or f"--verifier-count≥{REVIEW_MIN} 가 정족수다 —" not in out or len(reviews_of_tx()) != n_tx:
        fails.append(f"CLI review_min: 필드 없는 리비전이 2명 리뷰를 예전 문구로 거부하지 않음: rc={rc} {out.strip()[-120:]}")
    rc, out = run("add-track", "q/m", "--feature", "qm", "--title", "qm", "--branch", "qmb")
    if rc != 0:
        return fails + [f"CLI review_min: add-track 실패: {out.strip()[:100]}"]

    def _qm():
        st_ = json.loads(sp.read_text(encoding="utf-8"))
        return next(t for t in st_["tracks"] if t["id"] == "q/m")["revisions"][0]
    ok_meta = ["--by", "개발자", "--at", "2026-10-30", "--reason", "결정 페이지 답"]
    # (c)(d) 범위 밖 · 정수 아님 · 기록 누락은 명령이 직접 거부하고 파일을 안 바꾼다
    for why_, args, says in (("1", ["1", *ok_meta], "만 받는다"), ("0", ["0", *ok_meta], "만 받는다"),
                             ("-1", ["-1", *ok_meta], "만 받는다"), ("4", [str(REVIEW_MIN + 1), *ok_meta], "만 받는다"),
                             ("2.5", ["2.5", *ok_meta], "정수여야"), ("two", ["two", *ok_meta], "정수여야"),
                             ("by 없음", ["2", "--at", "2026-10-30", "--reason", "r"], "--by 가 필요하다"),
                             ("by 공백", ["2", "--by", " ", "--at", "2026-10-30", "--reason", "r"], "--by 가 필요하다"),
                             ("at 없음", ["2", "--by", "개발자", "--reason", "r"], "--at 가 필요하다"),
                             ("reason 없음", ["2", "--by", "개발자", "--at", "2026-10-30"], "--reason 가 필요하다"),
                             ("page 빈 문자열", ["2", *ok_meta, "--page", ""], "--page")):
        before = sp.read_bytes()
        rc, out = run("set-review-min", "q/m", "v1", *args)
        if rc == 0 or says not in out or sp.read_bytes() != before:
            fails.append(f"CLI review_min: set-review-min {why_} 가 그 이유로 거부되지 않음: rc={rc} {out.strip()[-120:]}")
    # 경계값 3 을 받고, 다시 적으면 앞 값을 from 으로 남긴다
    rc, out = run("set-review-min", "q/m", "v1", str(REVIEW_MIN), *ok_meta)
    rc2, out2 = run("set-review-min", "q/m", "v1", "2", *ok_meta, "--page", "https://claude.ai/code/artifact/x")
    rm = _qm()
    want = {"by": "개발자", "at": "2026-10-30", "reason": "결정 페이지 답", "page": "https://claude.ai/code/artifact/x",
            "from": REVIEW_MIN}
    if rc != 0 or rc2 != 0 or rm.get("review_min") != 2 or rm.get("review_min_set") != want:
        fails.append(f"CLI review_min: set-review-min 3→2 기록이 다르다: rc={rc}/{rc2} {rm.get('review_min')} "
                     f"{rm.get('review_min_set')} {out2.strip()[-80:]}")
        return fails

    def _qm_reviews():
        return [e for e in _qm().get("evidence", []) if e.get("kind") == "review"]
    # (a) 정족수 2 리비전은 2명 리뷰를 받는다(새 표지와 함께)
    rc, out = run("add-evidence", "q/m", "v1", "review", "--phase", "P3", "--verifier-count", "2",
                  "--verdict", "SOUND", "--head-commit", "M1")
    lq = _qm_reviews()
    if rc != 0 or not lq or lq[-1].get("verifier_count") != 2 or lq[-1].get("quorum_rev") != REVIEW_QUORUM_REV:
        fails.append(f"CLI review_min: 정족수 2 리비전이 2명 리뷰를 받지 않음: rc={rc} {lq[-1:]} {out.strip()[-100:]}")
    # (e) 정족수 2 리비전에서도 1명 리뷰는 거부한다
    n_q = len(_qm_reviews())
    rc, out = run("add-evidence", "q/m", "v1", "review", "--phase", "P3", "--verifier-count", "1",
                  "--verdict", "SOUND", "--head-commit", "M1")
    if rc == 0 or "--verifier-count≥2 가 정족수다(이 리비전은 set-review-min 으로 2)" not in out or len(_qm_reviews()) != n_q:
        fails.append(f"CLI review_min: 정족수 2 리비전이 1명 리뷰를 그 이유로 거부하지 않음: rc={rc} {out.strip()[-120:]}")
    rc, out = run("validate")
    if "VALIDATE OK" not in out:
        fails.append(f"CLI review_min: 기록 뒤 validate 실패: {out.strip()[:140]}")
    return fails


def _clitest_loops_carry(seed, seq):
    """P3 이어받기(진짜 git 저장소) · 검증-수정 반복 브레이크 · 근본 원인 기록을 실제 CLI 로 잠근다."""
    import tempfile
    fails = []
    genv = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    with tempfile.TemporaryDirectory() as d:
        repo = Path(d) / "repo"
        repo.mkdir()

        def g(*args):                                     # 부르는 쪽의 GIT_DIR 류·서명 설정이 시험 저장소에 새지 않게
            return subprocess.run(["git", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "-C", str(repo),
                                   *args], capture_output=True, text=True, env=genv)
        g("init", "-q"); g("config", "user.email", "t@t"); g("config", "user.name", "t")

        def commit(path, body, mv_from=None):
            if mv_from:
                (repo / path).parent.mkdir(parents=True, exist_ok=True)
                g("mv", mv_from, path)
            else:
                p = repo / path
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(body, encoding="utf-8")
            g("add", "-A"); g("commit", "-q", "-m", body)
            return g("rev-parse", "HEAD").stdout.strip()
        h1 = commit("lib/feature/x/x_module.dart", "base")
        h2 = commit("lib/feature/x/cubit/x_cubit.dart", "logic")              # 화면과 무관
        h3 = commit("lib/feature/x/ui/x_page.dart", "ui")                      # 화면 쪽
        h4 = commit("lib/feature/x/cubit/x_page.dart", "move", mv_from="lib/feature/x/ui/x_page.dart")   # ui 밖으로 옮김
        h5 = commit("lib/feature/x/ui/한글_page.dart", "korean")               # 비-ASCII 화면 파일
        if not all(_SHA.match(h or "") for h in (h1, h2, h3, h4, h5)):
            return ["CLI 이어받기: 시험용 git 저장소를 만들지 못했다"]
        # git 출력 해석 — 이름 바꿈은 양쪽 경로로, 한글 경로는 따옴표 없이 읽는다
        moved = changed_paths(h3, h4, root=repo) or []
        if not ("lib/feature/x/ui/x_page.dart" in moved and render_paths_hit(moved)):
            fails.append(f"이어받기: ui 밖으로 옮긴 커밋에서 옛 ui 경로를 못 봤다: {moved}")
        ko = changed_paths(h4, h5, root=repo)
        if ko != ["lib/feature/x/ui/한글_page.dart"]:
            fails.append(f"이어받기: 한글 경로를 그대로 읽지 못했다(따옴표·8진수): {ko}")
        if changed_paths("-R", h5, root=repo) is not None or changed_paths("HEAD~1", h5, root=repo) is not None:
            fails.append("이어받기: 커밋 표기(16진수)가 아닌 head 를 git 에 넘겼다(옵션으로 읽힐 수 있다)")
        sp, stp = Path(d) / "state.json", Path(d) / "status.md"
        sp.write_text(json.dumps(seed, ensure_ascii=False), encoding="utf-8")
        env = {**genv, "DLP_ROOT": d, "DLP_STATE": str(sp), "DLP_STATUS": str(stp), "DLP_GIT_ROOT": str(repo)}

        def run(*args):
            r = subprocess.run([sys.executable, str(Path(__file__)), *args], env=env, capture_output=True, text=True)
            return r.returncode, (r.stdout + r.stderr)

        def rv():
            return json.loads(sp.read_text(encoding="utf-8"))["tracks"][0]["revisions"][0]

        for args in [[h1 if x == "H" else x for x in s] for s in seq]:   # P1→P6 를 h1 에서 통과
            rc, out = run(*args)
            if rc != 0:
                return fails + [f"CLI 이어받기 준비 실패: {' '.join(args)} → {out.strip()[:140]}"]
        # ① 로직만 바뀐 h2 — P3 를 이어받고 P4·P5·P6·counts 는 되돌린다. 앞 head 에서 검증이 끝났으니 반복 1회
        rc, out = run("add-evidence", "t/x", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", h2, "--carry-p3")
        r = rv()
        lr = [e for e in r["evidence"] if e.get("kind") == "review" and e.get("phase") == "P3"][-1]
        if rc != 0 or r["phases"]["P3"].get("status") != "pass" or "P3 이어받음" not in out:
            fails.append(f"CLI 이어받기: 로직만 바뀐 head 에서 P3 를 못 이어받았다(rc={rc} {out.strip()[:120]})")
        if (r["phases"]["P4"].get("status") == "pass" or r["phases"]["P5"].get("status") == "pass"
                or r["phases"]["P6"].get("status") in ("pass", "skip") or r["counts"] != {"open_gaps": None, "needs_sim": None}):
            fails.append(f"CLI 이어받기: P4·P5·P6·counts 를 되돌리지 않았다({r['phases']} {r['counts']})")
        if not (lr.get("head_commit") == h2 and lr.get("carried_from") == h1 and lr.get("quorum_rev") == REVIEW_QUORUM_REV
                and lr.get("carry_paths") == ["lib/feature/x/cubit/x_cubit.dart"]):
            fails.append(f"CLI 이어받기: 이어받은 증거가 출처·바뀐 파일·정족수 표지를 바르게 들고 있지 않다: {lr}")
        if (r.get("loops") or {}).get("verify") != 1:
            fails.append(f"CLI 반복: 검증 뒤 새 head 를 1회로 세지 않았다: {r.get('loops')}")
        # ② 화면 파일이 바뀐 h3 — 이어받지 않고 평소처럼 P3 를 되돌린다(그 파일을 알린다). h2 에서는 이어받기만 했고
        #   검증을 하지 않았으니 반복은 그대로 1회다
        rc, out = run("add-evidence", "t/x", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", h3, "--carry-p3")
        r = rv()
        last_p3 = [e for e in r["evidence"] if e.get("kind") == "review" and e.get("phase") == "P3"][-1]
        if (rc != 0 or "lib/feature/x/ui/x_page.dart" not in out or r["phases"]["P3"].get("status") == "pass"
                or last_p3.get("head_commit") == h3):
            fails.append(f"CLI 이어받기: 화면 파일이 바뀐 head 에서 P3 를 이어받았다(rc={rc} {out.strip()[:120]} P3={r['phases']['P3']})")
        if (r.get("loops") or {}).get("verify") != 1:
            fails.append(f"CLI 반복: 이어받기만 한 head 를 반복으로 셌다: {r.get('loops')}")
        # ③ RED 게이트는 «앞 head» 가 아니다 — GREEN@h3(P5 리뷰·counts) → RED@NOPE → GREEN@NOPE 는 새 head 라 counts 를
        #   지우고 반복 2회. (P3~P5 가 pass 인 동안에는 RED 게이트 기록을 I-M 이 거부하므로 리뷰·counts 로 본다)
        run("add-evidence", "t/x", "v1", "review", "--phase", "P5", "--verifier-count", "3", "--verdict", "SOUND", "--head-commit", h3)
        rc, out = run("set-counts", "t/x", "v1", "--open-gaps", "1", "--needs-sim", "0")
        if rc != 0 or rv()["counts"].get("open_gaps") != 1:
            fails.append(f"CLI 반복 준비 실패: h3 에서 counts 를 적지 못했다(rc={rc} {out.strip()[:120]})")
        for side in ("logic", "ui"):                     # 실제 순서 — 수정을 다시 넘기면 P2 를 wip 로 되돌린 뒤 게이트를 적는다
            run("set-phase", "t/x", "v1", "P2", "wip", "--side", side)
        rc, out = run("add-evidence", "t/x", "v1", "gate", "--phase", "P2", "--result", "RED", "--head-commit", "NOPE")
        if rc != 0:
            fails.append(f"CLI 반복 준비 실패: RED 게이트를 적지 못했다({out.strip()[:120]})")
        rc, out = run("add-evidence", "t/x", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", "NOPE", "--carry-p3")
        for side in ("logic", "ui"):
            run("set-phase", "t/x", "v1", "P2", "pass", "--side", side)
        if (rc != 0 or "이어받지 않음" not in out or (rv().get("loops") or {}).get("verify") != 2
                or rv()["counts"].get("open_gaps") is not None):
            fails.append(f"CLI 반복: RED 다음 같은 head 의 GREEN 을 새 head 로 못 봤다(rc={rc} loops={rv().get('loops')} "
                         f"counts={rv()['counts']} {out.strip()[:100]})")
        # ④ 검증을 하지 않은 head 에서 다시 적으면 반복으로 세지 않는다(게이트 수정은 반복이 아니다)
        run("add-evidence", "t/x", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", "G1")
        if (rv().get("loops") or {}).get("verify") != 2:
            fails.append(f"CLI 반복: 검증 전 게이트 재기록을 반복으로 셌다: {rv().get('loops')}")
        # ⑤ 리뷰가 붙은 head 를 두 번 더 바꾸면 4회 — 상한(3)을 넘어 STOP
        for cur, nxt in (("G1", "F1"), ("F1", "E1")):
            run("add-evidence", "t/x", "v1", "review", "--phase", "P5", "--verifier-count", "3", "--verdict", "SOUND",
                "--head-commit", cur)
            run("add-evidence", "t/x", "v1", "gate", "--phase", "P2", "--result", "GREEN", "--head-commit", nxt)
        rc, out = run("route")
        if (rv().get("loops") or {}).get("verify") != 4 or "검증-수정 반복" not in out or "STOP" not in out:
            fails.append(f"CLI 반복: 4회인데 route 가 STOP 하지 않았다(loops={rv().get('loops')} route={out.strip()[:160]})")
        # ⑥ 사람 확인 — 빈 답은 거부, STOP 에서만 받고, 받은 뒤에는 STOP 이 풀리고 다시 확인할 것이 없다
        rc, out = run("ack-loops", "t/x", "v1", "--by", " ", "--reason", "설계 재검토 끝")
        if rc == 0:
            fails.append("CLI 반복: 빈 --by 로 사람 확인이 통과됐다(거부돼야)")
        rc, out = run("ack-loops", "t/x", "v1", "--by", "사람", "--reason", "설계 재검토 끝")
        rc2, out2 = run("route")
        if rc != 0 or "검증-수정 반복" in out2 or (rv().get("loops") or {}).get("acked") != 4:
            fails.append(f"CLI 반복: ack-loops 뒤에도 STOP 이거나 acked 가 verify 가 아니다(rc={rc} loops={rv().get('loops')})")
        rc, out = run("ack-loops", "t/x", "v1", "--by", "사람", "--reason", "또")
        if rc == 0:
            fails.append("CLI 반복: STOP 이 아닌데 사람 확인을 또 받았다(거부돼야)")
        # ⑦ 쓰임새를 벗어난 인자
        rc, out = run("add-evidence", "t/x", "v1", "review", "--phase", "P3", "--verifier-count", "3", "--verdict", "SOUND",
                      "--head-commit", "E1", "--carry-p3")
        if rc == 0:
            fails.append("CLI 이어받기: 리뷰 증거에 --carry-p3 가 통과됐다(거부돼야)")
        # ⑧ 근본 원인 이름 · 재설계 증거
        rc, out = run("add-cycle", "t/x", "v1", "--phase", "P5", "--high", "0", "--medium", "0", "--low", "1",
                      "--root-theme", "cart-ledger")
        if rc != 0 or rv()["cycles"][-1].get("themes") != ["cart-ledger"]:
            fails.append(f"CLI 원인: add-cycle --root-theme 가 저장되지 않았다(rc={rc} {out.strip()[:100]})")
        for bad in (" ", "a|b"):
            rc, out = run("add-cycle", "t/x", "v1", "--phase", "P5", "--high", "0", "--medium", "0", "--low", "1", "--root-theme", bad)
            if rc == 0:
                fails.append(f"CLI 원인: 원인 이름 {bad!r} 가 통과됐다(거부돼야)")
        rc, out = run("add-evidence", "t/x", "v1", "note", "--phase", "P6", "--redesign")
        if rc == 0:
            fails.append("CLI 원인: 원인 이름 없는 재설계 증거가 통과됐다(거부돼야)")
        rc, out = run("add-evidence", "t/x", "v1", "note", "--phase", "P6", "--theme", "cart-ledger", "--redesign")
        if rc != 0 or not any(e.get("redesign") is True and e.get("theme") == "cart-ledger" for e in rv()["evidence"]):
            fails.append(f"CLI 원인: 재설계 증거가 저장되지 않았다(rc={rc} {out.strip()[:100]})")
    return fails


# ── selftest (리뷰가 찾은 구멍 전부를 회귀로 잠금) ──────────────────────────────
def _rev(**over):
    rev = {"rev": "v1", "exec": {"branch": "b", "head_commit": "H"},
           "approved": {"logic": True, "ui": True, "rois_digest": "d"},
           "phases": {"P1": {"logic": {"status": "pass"}, "ui": {"status": "pass"}},
                      "P2": {"logic": {"status": "pass"}, "ui": {"status": "pass"}},
                      "P3": {"status": "pass", "clean_streak": 2, "round": 2, "preflight_fail": False},
                      "P4": {"status": "pass"}, "P5": {"status": "pass", "clean_streak": 2, "round": 2},
                      "P6": {"status": "skip", "skip_reason": "derived"}},
           "counts": {"open_gaps": 0, "needs_sim": 0}, "blocks": [], "awaiting": [], "deferred": [],
           "evidence": [{"kind": "gate", "phase": "P2", "result": "GREEN", "head_commit": "H"},
                        {"kind": "approval", "scope": "logic", "actor": "u", "at": "d"},
                        {"kind": "approval", "scope": "ui", "actor": "u", "at": "d"},
                        {"kind": "review", "phase": "P3", "verifier_count": 3, "verdict": "SOUND", "head_commit": "H"},
                        {"kind": "review", "phase": "P4", "verifier_count": 3, "verdict": "SOUND", "head_commit": "H"},
                        {"kind": "review", "phase": "P5", "verifier_count": 3, "verdict": "SOUND", "head_commit": "H"}],
           "cycles": []}
    for k, v in over.items():
        rev[k] = v
    return rev


def _trk(rev, **over):
    t = {"id": "t/x", "feature": "x", "title": "x", "branch": "b", "status": "active",
         "visual_exempt": False, "current_rev": "v1", "revisions": [rev]}
    for k, v in over.items():
        t[k] = v
    return t


def _st(tracks, branches=None):
    return {"schema_version": 1, "branches": branches or {"b": {"release": {"status": "pending"},
            "sim": {"udid": "U1"}}}, "tracks": tracks, "cross_cutting": []}


def _pc(phase, n, high=0, medium=0, low=0, vc=2, **over):
    """검증 정책 라운드 사이클 한 건(시험용)."""
    cy = {"n": n, "phase": phase, "found": high + medium + low, "resolved": 0, "remaining": 0, "high": high,
          "medium": medium, "low": low, "at": f"2026-11-02T10:{n:02d}:00+0900", "note": "", "verifier_count": vc}
    cy.update(over)
    return cy


def _prev(rounds=None, last_ml=None, **over):
    """검증 정책 리비전(시험용) — 기본은 P3·P4 가 [HIGH 1, HIGH 0], P5 가 [0, 0] 라운드로 마쳤고 MED·LOW 가 없어 완료다.
    rounds = {단계: [라운드별 HIGH]}, last_ml = {단계: (마지막 라운드 MED, LOW)}."""
    r = _rev()
    r["verify_rule"] = VERIFY_RULE
    r["metrics_rev"] = CYCLE_METRICS_REV
    r["phases"]["P3"] = {"status": "pass", "preflight_fail": False}
    r["phases"]["P5"] = {"status": "pass"}
    for e in r["evidence"]:
        if e.get("kind") == "review":
            e["verifier_count"] = 2
            e["quorum_rev"] = REVIEW_QUORUM_REV
    rounds = rounds or {"P3": [1, 0], "P4": [1, 0], "P5": [0, 0]}
    last_ml = last_ml or {}
    cys = []
    for p in ("P3", "P4", "P5"):
        hs = rounds.get(p, [])
        for i, h in enumerate(hs):
            m, l_ = last_ml.get(p, (0, 0)) if i == len(hs) - 1 else (0, 0)
            cys.append(_pc(p, len(cys) + 1, high=h, medium=m, low=l_))
    r["cycles"] = cys
    for k, v in over.items():
        r[k] = v
    return r


_PTRI_N = [0]
_PCAUSE = "lib/feature/x/x_cubit.dart:12 재진입 가드가 같은 상태를 두 번 낸다"   # 원인 분석 근거(시험용 — validate 는 형식만 본다)


def _ptri(phase, cycle, severity, grades, status, **over):
    """마무리 정리 항목 한 건(시험용) — grades = (영향, 난이도, 시간). id 는 겹치지 않게 늘리고, fixed 면 근거(ref)를 단다."""
    must = triage_must_fix(*grades)
    _PTRI_N[0] += 1
    x = {"id": f"T{_PTRI_N[0]}", "phase": phase, "cycle": cycle, "severity": severity, "desc": "d", "fix": "f",
         "impact": grades[0], "difficulty": grades[1], "time": grades[2], "status": status, "rule": TRIAGE_FIX_RULE,
         "must_fix": bool(must), "at": "2026-11-02T11:00:00+0900", **({"ref": "abc1234"} if status == "fixed" else {})}
    x.update(over)
    return x


def _pseal(r, frm="H", to="H2", paths=("lib/feature/x/ui/p.dart",)):
    """마무리 정리 봉인(시험용) — add-evidence … --triage-fix 가 남기는 것과 같은 기록: 게이트 · 새 head 로 옮긴 리뷰 · 봉인."""
    r = json.loads(json.dumps(r))
    r["evidence"].append({"kind": "gate", "phase": "P2", "result": "GREEN", "head_commit": to, "triage_fix": True})
    for p in ("P3", "P4", "P5"):
        cp = {k: v for k, v in latest_review(r, p).items() if k not in ("carried_from", "carry_paths", "carried_at", "triage_from")}
        cp.update(head_commit=to, triage_from=frm, quorum_rev=REVIEW_QUORUM_REV)
        r["evidence"].append(cp)
    r.setdefault("triage_seals", []).append({"from_head": frm, "to_head": to, "paths": list(paths), "items": triage_unsealed(r),
                                             "triage_n": len(r.get("triage", [])), "at": "2026-11-02T12:00:00+0900"})
    r["exec"]["head_commit"] = to
    return r


def _selftest_policy(chk):
    """검증 정책 리비전(VERIFY_RULE 주석). 각 경우는 규칙 코드를 지우거나 뒤집으면 빨개지도록 양쪽(통과·거부)을 함께 본다."""
    def route_of(r_):
        return route_rev(r_, _trk(r_))

    def down(r_, *ps):                         # 뒤 단계를 미완으로 — 앞 단계만 보는 경우(단조성 I-M 을 피한다)
        for p_ in ps:
            r_["phases"][p_] = {"status": "unknown"}
        if "P5" in ps:
            r_["counts"] = {"open_gaps": None, "needs_sim": None}
            r_["phases"]["P6"] = {"status": "unknown"}
        return r_

    def errs(r_, status="parked"):
        return validate(_st([_trk(r_, status=status)]))

    # ── 표지와 옛 리비전 ─────────────────────────────────────────────
    r = _prev()
    chk("정책: 1라운드 HIGH·2라운드 깨끗(P3·P4) + 2라운드 깨끗(P5) → 완료 · validate OK",
        route_of(r)["kind"] == "DONE" and completion_predicate(r, _trk(r)) and validate(_st([_trk(r)])) == [])
    chk("정책: 표지 리비전의 기본 정족수는 2명(set-review-min 없음)", review_min_of(r) == POLICY_REVIEW_MIN == 2)
    old = _prev(); old.pop("verify_rule")
    chk("정책: 표지를 떼면 같은 기록이 옛 규칙으로 읽힌다(2명 리뷰 → 정족수 3 미달, 완료 아님)",
        review_min_of(old) == REVIEW_MIN and completion_predicate(old, _trk(old)) is False)
    r = _rev(); r["verify_rule"] = VERIFY_RULE; r["metrics_rev"] = CYCLE_METRICS_REV
    chk("정책: 표지 리비전은 무발견 연속(clean_streak 2)만으로 마치지 않는다(라운드 기록이 없으면 P3 로)",
        route_of(r)["skill"] == "visual-verify" and completion_predicate(r, _trk(r)) is False)
    chk("옛 리비전: 같은 기록(표지 없음)은 예전대로 완료 — clean_streak 2 · round 필드 · 3명 리뷰",
        route_of(_rev())["kind"] == "DONE" and review_min_of(_rev()) == REVIEW_MIN)
    r = _rev(); r["phases"]["P3"] = {"status": "pass", "clean_streak": 0, "round": 1}; r["cycles"] = [_pc("P3", 1, vc=3)]
    r["cycles"][0].pop("verifier_count")
    chk("옛 리비전: P3 1라운드·HIGH 0 이면 예전대로 닫힌다(정책의 2라운드를 요구하지 않는다)", route_of(r)["kind"] == "DONE")
    r = _rev(); r["phases"]["P4"] = {"status": "wip", "round": 4}
    chk("옛 리비전: P4 round>3 브레이크는 예전 문구 그대로", "P4 에스컬레이션" in route_of(r)["reason"])
    for nm, mut in (("triage", lambda x: x.__setitem__("triage", [_ptri("P3", 1, "low", ("L", "L", "L"), "fixed")])),
                    ("analyses", lambda x: x.__setitem__("analyses", [{"phase": "P3"}])),
                    ("round_from", lambda x: x["phases"]["P3"].__setitem__("round_from", 0)),
                    ("cycle verifier_count", lambda x: x.__setitem__("cycles", [_pc("P3", 1)]))):
        r = _rev(); mut(r)
        chk(f"옛 리비전에 정책 필드({nm}) → I-VP", any("I-VP" in e for e in errs(r)))
    r = _prev(); r["verify_rule"] = "2026-11-03"
    chk("정책: 모르는 표지 값 → I1-type · 옛 규칙으로 읽는다", any("I1-type" in e and "verify_rule" in e for e in errs(r))
        and policy_on(r) is False)
    r = _prev(); r.pop("metrics_rev")
    chk("정책: metrics_rev 없는 표지 리비전 → I-VP", any("I-VP" in e and "metrics_rev" in e for e in errs(r)))

    # ── 1라운드 종료 표지(CLOSE_RULE 주석) ──────────────────────────────
    def close_p3(hs, **kw):                    # P3 만 도는 1라운드 종료 리비전
        r_ = down(_prev(rounds={"P3": hs}, close_rule=CLOSE_RULE, **kw), "P4", "P5")
        r_["phases"]["P3"]["status"] = "wip"
        return r_
    r = _prev(rounds={"P3": [0], "P4": [0], "P5": [0]}, close_rule=CLOSE_RULE)
    chk("1라운드 종료: 단계마다 1라운드 깨끗 → 완료 · validate OK",
        route_of(r)["kind"] == "DONE" and completion_predicate(r, _trk(r)) and validate(_st([_trk(r)])) == []
        and close_min_of(r) == CLOSE_RULE_MIN == 1)
    r = _prev(rounds={"P3": [0], "P4": [0], "P5": [0]})
    chk("1라운드 종료: 같은 기록이라도 표지가 없으면 2라운드 규칙(완료 아님 · P3 2라운드로)",
        route_of(r)["kind"] != "DONE" and not policy_converged(r, "P3") and "2라운드 이상" in route_of(r)["reason"]
        and close_min_of(r) == POLICY_CLOSE_MIN == 2)
    r = close_p3([1])
    res = route_of(r)
    chk("1라운드 종료: 1라운드 HIGH → 고친 뒤 2라운드(문구는 새 규칙)", not policy_converged(r, "P3")
        and res["skill"] == "visual-verify" and "P3 2라운드" in res["reason"] and "1라운드 종료 규칙" in res["reason"])
    chk("1라운드 종료: 1라운드 HIGH · 2라운드 깨끗 → 수렴", policy_converged(close_p3([1, 0]), "P3"))
    r = close_p3([1, 1, 1])
    chk("1라운드 종료: 3라운드 HIGH 원인 분석 STOP 은 그대로", policy_stop(r, "P3") is not None
        and route_of(r)["kind"] == "STOP")
    chk("1라운드 종료: 1라운드 검증자 1명 깨끗 → 수렴 아님(정족수)", not policy_converged(close_p3([0], cycles=[_pc("P3", 1, vc=1)]), "P3"))
    r = _prev(rounds={"P3": [0, 0], "P4": [1, 0], "P5": [0]}, close_rule=CLOSE_RULE)
    chk("1라운드 종료: 1라운드에서 마친 뒤 라운드가 더 있으면 I-VP",
        any("I-VP" in e and "P3 1라운드에서 검증을 마쳤는데" in e for e in errs(r)))
    r = _rev(); r["close_rule"] = CLOSE_RULE
    chk("1라운드 종료: 옛 리비전(검증 정책 표지 없음)에 표지 → I1-type · 옛 규칙",
        any("I1-type" in e and "close_rule" in e for e in errs(r)) and close_rule_on(r) is False)
    r = _prev(close_rule="2026-11-02")
    chk("1라운드 종료: 모르는 표지 값 → I1-type · 2라운드 규칙으로 읽는다",
        any("I1-type" in e and "close_rule" in e for e in errs(r)) and close_min_of(r) == POLICY_CLOSE_MIN)
    r = _prev(close_rule_set={"by": "u", "at": "2026-11-03", "reason": "r"})
    chk("1라운드 종료: 기록(close_rule_set)만 있고 표지가 없으면 I1-type", any("close_rule_set 만 있고" in e for e in errs(r)))
    for miss_ in ("by", "at", "reason"):
        rec_ = {k: "x" for k in ("by", "at", "reason") if k != miss_}
        r = _prev(rounds={"P3": [0], "P4": [0], "P5": [0]}, close_rule=CLOSE_RULE, close_rule_set=rec_)
        chk(f"1라운드 종료: 기록에 {miss_} 가 없으면 I1-type", any("by·at·reason" in e for e in errs(r)))
    r = _prev(rounds={"P3": [0], "P4": [0], "P5": [0]}, close_rule=CLOSE_RULE, close_rule_set="u")
    chk("1라운드 종료: 기록이 객체가 아니면 I1-type", any("by·at·reason" in e for e in errs(r)))
    r = _prev(rounds={"P3": [0], "P4": [0], "P5": [0]}, close_rule=CLOSE_RULE,
              close_rule_set={"by": "u", "at": "2026-11-03", "reason": "r", "page": " "})
    chk("1라운드 종료: 기록의 page 가 비면 I1-type", any("close_rule_set.page" in e for e in errs(r)))
    chk("1라운드 종료: 표지 값과 최소 라운드가 상수 정의와 같다", CLOSE_RULE == "2026-11-03" and CLOSE_RULE_MIN == 1)
    r = _prev(rounds={"P3": [0], "P4": [1, 0], "P5": [0]}, close_rule=CLOSE_RULE,
              close_rule_set={"by": "u", "at": "2026-11-03", "reason": "r", "page": "https://x"})
    chk("1라운드 종료: 온전한 기록은 받는다", validate(_st([_trk(r)])) == [])

    # ── 수렴 · 라운드 ────────────────────────────────────────────────
    def p3_only(hs, analysis=False, **kw):
        r_ = down(_prev(rounds={"P3": hs}, **kw), "P4", "P5")
        r_["phases"]["P3"]["status"] = "wip"
        if analysis:
            r_["analyses"] = [{"phase": "P3", "seq_from": 0, "cycles_at": 3, "by": "u", "at": "2026-11-02T12:00:00+0900",
                               "cause": _PCAUSE, "policy_conflict": False}]
        return r_
    r = p3_only([0])
    chk("정책: 1라운드 깨끗만으로는 안 마친다(1·2라운드는 반드시)", not policy_converged(r, "P3")
        and route_of(r)["skill"] == "visual-verify" and "2라운드" in route_of(r)["reason"])
    r = p3_only([1, 0])
    chk("정책: 1라운드 HIGH · 2라운드 깨끗 → 수렴", policy_converged(r, "P3"))
    r = p3_only([0, 0])
    chk("정책: 1·2라운드 깨끗 → 수렴", policy_converged(r, "P3"))
    r = p3_only([1, 1])
    res = route_of(r)
    chk("정책: 2라운드 HIGH → 3라운드로(STOP 아님)", not policy_converged(r, "P3") and res["kind"] == "ACTION"
        and res["skill"] == "visual-verify" and "3라운드" in res["reason"])
    r = p3_only([0, 1])
    chk("정책: 1라운드 깨끗 · 2라운드 HIGH → 3라운드로", route_of(r)["kind"] == "ACTION" and not policy_converged(r, "P3"))
    r = p3_only([1, 1, 1])
    res = route_of(r)
    chk("정책: 3라운드 HIGH → STOP(격리 원인 분석 → 정책 충돌이면 add-block, 아니면 ack-analysis 뒤 4라운드)",
        res["kind"] == "STOP" and all(w in res["reason"] for w in ("원인 분석", "add-block", "ack-analysis", "4라운드")))
    r = p3_only([1, 1, 0])
    chk("정책: 3라운드 깨끗 → 수렴(STOP 아님)", policy_converged(r, "P3") and route_of(r)["kind"] != "STOP")
    r = p3_only([1, 1, 1], analysis=True)
    res = route_of(r)
    chk("정책: 원인 분석을 적으면 4라운드가 열린다", res["kind"] == "ACTION" and "4라운드" in res["reason"]
        and validate(_st([_trk(r, status="parked")])) == [])
    for bad_c, why_c in (("a.py:1 재진입", "파일:라인은 있으나 20자 미만"),
                         ("재진입 가드가 같은 상태를 두 번 내서 화면이 두 번 그려진다", "파일:라인 없음")):
        rc_ = p3_only([1, 1, 1], analysis=True); rc_["analyses"][0]["cause"] = bad_c
        chk(f"정책: 원인 분석 근거 {why_c} → I-VP", any("I-VP" in e and "cause" in e for e in errs(rc_)))
    chk("정책: 원인 분석 근거 판정 — 레포 파일:라인은 실물로 본다(명령 몫)",
        _cause_file_problem("scripts/dlp.py:1 원인", root=SKILL_DIR) is None        # 시험 저장소 대신 이 스킬 폴더를 레포로 본다
        and _cause_file_problem("scripts/none.py:1 원인", root=SKILL_DIR) is not None
        and _cause_file_problem("scripts/dlp.py:9999999 원인", root=SKILL_DIR) is not None
        and _cause_file_problem("../scripts/dlp.py:1 원인", root=SKILL_DIR / "scripts") is not None)
    r = p3_only([1, 1, 1, 1], analysis=True)
    res = route_of(r)
    chk("정책: 4라운드 HIGH → 사용자 보고 STOP(더 열지 않는다)", res["kind"] == "STOP" and "사용자에게 보고" in res["reason"]
        and "ack-analysis" not in res["reason"])
    r = p3_only([1, 1, 1, 0], analysis=True)
    chk("정책: 4라운드 깨끗 → 수렴", policy_converged(r, "P3") and route_of(r)["kind"] != "STOP")
    r = p3_only([1, 1, 1, 1])
    chk("정책: 원인 분석 없이 4라운드 → I-VP", any("I-VP" in e and "원인 분석" in e for e in errs(r)))
    r = p3_only([1, 1, 1, 1, 0], analysis=True)
    chk("정책: 5라운드 → I-VP(4라운드가 끝이다)", any("I-VP" in e and "끝이다" in e for e in errs(r)))
    r = p3_only([1, 0, 0])
    chk("정책: 마친 뒤 같은 검증에 라운드 → I-VP", any("I-VP" in e and "마쳤는데" in e for e in errs(r)))
    r = p3_only([1, 1, 1, 0], analysis=True); r["analyses"][0]["cycles_at"] = 2
    chk("정책: 3라운드보다 먼저 적힌 원인 분석 → I-VP", any("I-VP" in e and "analysis" in e for e in errs(r)))
    r = p3_only([1, 1, 1, 0], analysis=True); r["analyses"][0]["cycles_at"] = 4
    chk("정책: 4라운드를 연 뒤에 적힌 원인 분석 → I-VP", any("I-VP" in e and "그보다 먼저 열렸다" in e for e in errs(r)))
    r = p3_only([1, 1, 1], analysis=True); r["analyses"][0]["policy_conflict"] = True; r["analyses"][0]["block"] = "B1"
    r["blocks"] = [{"id": "B1", "status": "open", "user_literal": "x", "cycles_at": 3}]
    chk("정책: 정책 충돌 분석이 답 안 받은 ⛔BLOCK 을 가리키면 I-VP", any("I-VP" in e and "BLOCK" in e for e in errs(r)))
    r["blocks"][0]["status"] = "resolved"
    chk("정책: 3라운드 뒤에 세우고 답 받은 ⛔BLOCK 을 가리키면 I-VP 없음", not any("I-VP" in e for e in errs(r)))
    for why_, ca_ in (("3라운드 앞에 세운", 2), ("세운 위치 기록 없음", None), ("분석 뒤에 세운", 4)):
        rb = json.loads(json.dumps(r))
        if ca_ is None:
            rb["blocks"][0].pop("cycles_at")
        else:
            rb["blocks"][0]["cycles_at"] = ca_
        chk(f"정책: {why_} ⛔BLOCK 으로 닫은 정책 충돌 분석 → I-VP", any("I-VP" in e and "BLOCK" in e for e in errs(rb)))
    rb = down(_prev(rounds={"P3": [1, 1, 1], "P4": [1, 1, 1]}), "P5")
    rb["phases"]["P3"]["status"] = "wip"; rb["phases"]["P4"]["status"] = "wip"
    rb["blocks"] = [{"id": "B1", "status": "resolved", "user_literal": "x", "cycles_at": 6}]
    rb["analyses"] = [{"phase": p_, "seq_from": 0, "cycles_at": 6, "by": "u", "at": "2026-11-02T12:00:00+0900", "cause": _PCAUSE,
                       "policy_conflict": True, "block": "B1"} for p_ in ("P3", "P4")]
    chk("정책: 한 ⛔BLOCK 으로 두 분석을 닫으면 I-VP", any("I-VP" in e and "이미 가리킨다" in e for e in errs(rb)))
    rb["blocks"].append({"id": "B2", "status": "resolved", "user_literal": "y", "cycles_at": 6}); rb["analyses"][1]["block"] = "B2"
    chk("정책: 분석마다 따로 세운 ⛔BLOCK 이면 I-VP 없음", not any("I-VP" in e for e in errs(rb)))
    # 라운드 정족수 — 마지막 라운드 검증자가 정족수 미달이면 깨끗한 라운드가 아니다(불확실=결함)
    r = p3_only([1, 0]); r["cycles"][-1]["verifier_count"] = 1
    chk("정책: 검증자 1명 라운드 → 수렴 아님 · I-VP", not policy_converged(r, "P3") and any("I-VP" in e for e in errs(r)))
    r = p3_only([1, 0]); r["review_min"] = 3
    r["review_min_set"] = {"by": "u", "at": "2026-11-02", "reason": "r"}
    chk("정책: set-review-min 3 이면 2명 라운드로는 안 마친다", review_min_of(r) == 3 and not policy_converged(r, "P3"))
    r = p3_only([1, 0]); r["cycles"][-1]["high"] = "0"
    chk("정책: HIGH 가 정수 0 이 아니면 깨끗한 라운드가 아니다", not policy_converged(r, "P3"))
    # 라운드는 지금 검증(round_from 뒤)만 센다
    r = p3_only([1, 0]); r["phases"]["P3"]["round_from"] = 2
    chk("정책: round_from 이 앞 검증을 닫으면 라운드 0 에서 다시", policy_rounds(r, "P3") == []
        and route_of(r)["skill"] == "visual-verify" and "1라운드" in route_of(r)["reason"])
    r = p3_only([1, 0]); r["phases"]["P3"]["round_from"] = 9
    chk("정책: round_from 이 사이클 수보다 크면 I1-type", any("I1-type" in e and "round_from" in e for e in errs(r)))
    # P4 도 같은 규칙(옛 리비전의 P4 에는 수렴 조건이 없다)
    r = down(_prev(rounds={"P3": [0, 0], "P4": [1]}), "P5"); r["phases"]["P4"]["status"] = "pass"
    chk("정책: P4 도 2라운드 미만이면 pass 여도 미완(옛 리비전과 다르다)", not phase_done(r, "P4", _trk(r))
        and route_of(r)["skill"] == "feature-runtime-qa")
    r = down(_prev(rounds={"P3": [0, 0], "P4": [1, 1, 1]}), "P5"); r["phases"]["P4"]["status"] = "wip"
    chk("정책: P4 3라운드 HIGH → STOP", route_of(r)["kind"] == "STOP" and "P4" in route_of(r)["reason"])
    # STOP 이 갭 수정 먼저 갈래보다 앞선다
    r = down(_prev(rounds={"P3": [1, 1, 1]}), "P4", "P5"); r["phases"]["P3"]["status"] = "wip"
    r["counts"] = {"open_gaps": 2, "needs_sim": 0}
    chk("정책: 3라운드 HIGH STOP 은 확정 GAP 의 갭 수정 갈래보다 먼저다", route_of(r)["kind"] == "STOP")

    # P5 도 같은 규칙 — 1라운드 pass 는 미수렴 · 3라운드 HIGH 는 STOP · 분석 뒤 4라운드(격리 검증 MED)
    def p5_only(hs, status="wip", analysis=False):
        r_ = _prev(rounds={"P3": [0, 0], "P4": [0, 0], "P5": hs})
        r_["phases"]["P5"]["status"] = status
        r_["counts"] = {"open_gaps": None, "needs_sim": None}; r_["phases"]["P6"] = {"status": "unknown"}
        if analysis:
            r_["analyses"] = [{"phase": "P5", "seq_from": 0, "cycles_at": len(r_["cycles"]), "by": "u",
                               "at": "2026-11-02T12:00:00+0900", "cause": _PCAUSE, "policy_conflict": False}]
        return r_
    r = p5_only([0], status="pass")
    chk("정책 P5: 1라운드만 돌고 pass 를 적어도 미수렴 · 미완 · 감사로", not phase_done(r, "P5", _trk(r))
        and route_of(r)["skill"] == "feature-scenario-audit" and "2라운드" in route_of(r)["reason"])
    r = p5_only([1, 0], status="pass")
    chk("정책 P5: 1라운드 HIGH · 2라운드 깨끗 → 마침", phase_done(r, "P5", _trk(r)))
    r = p5_only([1, 1, 1])
    res = route_of(r)
    chk("정책 P5: 3라운드 HIGH → route STOP(원인 분석)", res["kind"] == "STOP" and "P5" in res["reason"] and "원인 분석" in res["reason"])
    r = p5_only([1, 1, 1], analysis=True)
    res = route_of(r)
    chk("정책 P5: 분석 뒤 4라운드가 열린다", res["kind"] == "ACTION" and res["skill"] == "feature-scenario-audit"
        and "4라운드" in res["reason"])
    r = p5_only([1, 1, 1, 1], analysis=True)
    chk("정책 P5: 4라운드 HIGH → 사용자 보고 STOP", route_of(r)["kind"] == "STOP" and "사용자에게 보고" in route_of(r)["reason"])
    # 옛 리비전의 P5 에스컬레이션은 그대로(정책 갈래로 새면 안 된다)
    r = _rev(); r["phases"]["P5"] = {"status": "wip", "clean_streak": 0, "round": 4}
    res = route_of(r)
    chk("옛 리비전: P5 round>3 → «P5 에스컬레이션» STOP", res["kind"] == "STOP" and "P5 에스컬레이션" in res["reason"])
    r = _rev(); r["phases"]["P5"] = {"status": "wip", "clean_streak": 0, "round": 3}
    chk("옛 리비전: P5 round=3 → 계속 감사", route_of(r)["skill"] == "feature-scenario-audit")
    # 정책 리비전은 옛 Codex 정족수 리뷰(quorum_rev 없는 codex:true)를 세지 않는다
    r = _prev()
    for e in r["evidence"]:
        if e.get("kind") == "review" and e.get("phase") == "P4":
            e.pop("quorum_rev"); e.pop("verifier_count"); e["codex"] = True
    chk("정책: Codex 단독 옛 형식 리뷰 → 정족수 아님 · 미완 · I-EV", not has_review(r, "P4") and not completion_predicate(r, _trk(r))
        and any("I-EV" in e and "quorum_rev" in e for e in errs(r)))
    old = json.loads(json.dumps(r)); old.pop("verify_rule")
    chk("옛 리비전: 같은 Codex 단독 옛 리뷰는 예전처럼 정족수", has_review(old, "P4"))

    # ── 마무리 정리 ─────────────────────────────────────────────────
    for g, want in ((("L", "L", "L"), True), (("L", "L", "M"), True), (("M", "L", "L"), True), (("L", "M", "L"), True),
                    (("L", "L", "H"), False), (("M", "M", "L"), False), (("M", "M", "M"), False), (("H", "H", "H"), False),
                    (("H", "L", "L"), False)):
        chk(f"정리 판정(종합 등급): {g} 합 {sum({'H': 3, 'M': 2, 'L': 1}[x] for x in g)} → {'고친다' if want else '보고'}",
            triage_must_fix(*g) is want)
    chk("정리 판정: 기본 규칙은 종합 등급 LOW(overall_low)", TRIAGE_FIX_RULE == "overall_low")
    chk("정리 판정: 규칙 이름 한 줄로 바뀐다(all_low · any_low)",
        triage_must_fix("L", "L", "M", rule="all_low") is False and triage_must_fix("L", "L", "L", rule="all_low") is True
        and triage_must_fix("H", "H", "L", rule="any_low") is True and triage_must_fix("H", "H", "M", rule="any_low") is False)
    chk("정리 판정: 등급·규칙을 모르면 None(부르는 쪽은 고쳐야 한다로 읽는다)",
        triage_must_fix("X", "L", "L") is None and triage_must_fix("L", "L", "L", rule="?") is None)
    r = _prev(last_ml={"P3": (1, 1)})
    c3 = policy_rounds(r, "P3")[-1][1]["n"]
    res = route_of(r)
    chk("정리: 마지막 라운드 MED 1·LOW 1 인데 항목 0 → 트랙 미완(P3 단계 자체는 마쳤다) · route 가 add-triage 안내(기기 점유 없음)",
        phase_done(r, "P3", _trk(r)) and not completion_predicate(r, _trk(r)) and res["kind"] == "ACTION"
        and res["skill"] is None and "add-triage" in res["reason"])
    r["triage"] = [_ptri("P3", c3, "medium", ("L", "L", "H"), "reported")]
    chk("정리: 항목 수가 모자라면(1/2) 미완", not triage_complete(r, "P3") and route_of(r)["kind"] != "DONE")
    r["triage"].append(_ptri("P3", c3, "low", ("L", "L", "M"), "fixed"))
    res = route_of(r)
    chk("정리: MED 1(보고)·LOW 1(고침) 을 적었어도 고친 뒤 게이트 봉인 전에는 미완 · route 가 --triage-fix 안내 · validate OK",
        triage_complete(r, "P3") and not completion_predicate(r, _trk(r)) and "--triage-fix" in res["reason"]
        and validate(_st([_trk(r)])) == [])
    chk("봉인: 막는 이유 없음(P3~P5 마침 · 정리 다 적음 · 봉인 안 된 fixed 있음)",
        triage_fix_problem(r, _trk(r), "H", "H2", ["lib/feature/x/ui/p.dart"]) is None)
    rs = _pseal(r)
    chk("봉인: 고친 항목을 봉인하면 완료 · validate OK", route_of(rs)["kind"] == "DONE" and completion_predicate(rs, _trk(rs))
        and validate(_st([_trk(rs, status="done")])) == [])
    chk("봉인: 다 봉인했으면 다시 봉인할 것이 없다", "봉인할 fixed 항목이 없다" in (triage_fix_problem(rs, _trk(rs), "H2", "H3", ["a"]) or ""))
    for why_, args_ in (("옛 리비전", None), ("같은 head", ("H", "H", ["a"])), ("git 실패", ("H", "H2", None)),
                        ("바뀐 파일 0", ("H", "H2", [])), ("앞 게이트 없음", (None, "H2", ["a"])),
                        ("리뷰가 앞 head 에 안 묶임", ("OLD", "H2", ["a"]))):
        rr = json.loads(json.dumps(r))
        if args_ is None:
            rr.pop("verify_rule"); args_ = ("H", "H2", ["a"])
        chk(f"봉인 거부: {why_}", triage_fix_problem(rr, _trk(rr), *args_) is not None)
    rr = json.loads(json.dumps(r)); rr["phases"]["P4"]["status"] = "wip"
    chk("봉인 거부: P4 를 마치지 않았다", "P4" in (triage_fix_problem(rr, _trk(rr), "H", "H2", ["a"]) or ""))
    rr = json.loads(json.dumps(r)); rr["triage"].pop(0)
    chk("봉인 거부: 정리가 다 적히지 않았다", "다 적히지 않았다" in (triage_fix_problem(rr, _trk(rr), "H", "H2", ["a"]) or ""))
    for why_, mut in (("게이트 없음", lambda x: x.__setitem__("evidence", [e for e in x["evidence"] if not e.get("triage_fix")])),
                      ("옮긴 리뷰 검증자 수 다름", lambda x: next(e for e in x["evidence"] if e.get("triage_from")).__setitem__("verifier_count", 3)),
                      ("옮긴 리뷰의 출처 없음", lambda x: next(e for e in x["evidence"] if e.get("triage_from")).__setitem__("triage_from", "NOPE")),
                      ("reported 항목 봉인", lambda x: x["triage_seals"][0].__setitem__("items", [x["triage"][0]["id"]])),
                      ("봉인 뒤에 적힌 항목", lambda x: x["triage_seals"][0].__setitem__("triage_n", 1)),
                      ("바뀐 파일 없음", lambda x: x["triage_seals"][0].__setitem__("paths", [])),
                      ("같은 head", lambda x: x["triage_seals"][0].__setitem__("to_head", "H")),
                      ("P4 게이트에 triage_fix", lambda x: x["evidence"].append({"kind": "gate", "phase": "P4", "result": "GREEN",
                                                                               "head_commit": "H2", "triage_fix": True}))):
        rr = json.loads(json.dumps(rs)); mut(rr)
        chk(f"봉인 기록 {why_} → I-TF", any("I-TF" in e for e in errs(rr)))
    rr = json.loads(json.dumps(rs)); rr["triage_seals"] = []
    chk("봉인 기록을 지우면 완료 아님", not completion_predicate(rr, _trk(rr)))
    rr = _rev(); rr["triage_seals"] = rs["triage_seals"]
    chk("옛 리비전에 봉인 기록 → I-VP", any("I-VP" in e for e in errs(rr)))
    r2 = dict(r, triage=[r["triage"][0], _ptri("P3", c3, "medium", ("L", "L", "H"), "reported")])
    chk("정리: 심각도 개수가 다르면(MED 2·LOW 0) 미완 · I-TR", not triage_complete(r2, "P3")
        and any("I-TR" in e for e in errs(r2)))
    r2 = dict(r, triage=r["triage"] + [_ptri("P3", c3, "low", ("H", "H", "H"), "reported")])
    chk("정리: 라운드보다 많이 적으면 I-TR", any("I-TR" in e and "많다" in e for e in errs(r2)))
    r2 = dict(r, triage=[_ptri("P3", c3, "low", ("H", "H", "H"), "reported"), _ptri("P3", c3, "low", ("H", "H", "M"), "reported")])
    chk("정리: MED 1·LOW 1 인데 LOW 2건(합은 맞음) → 미완 · I-TR", not triage_complete(r2, "P3")
        and any("I-TR" in e and "많다" in e for e in errs(r2)))
    r4 = _prev(last_ml={"P4": (1, 0)})
    c4 = policy_rounds(r4, "P4")[-1][1]["n"]
    chk("정리 P4: MED 1 인데 항목 없음 → 미완", not triage_complete(r4, "P4") and not completion_predicate(r4, _trk(r4)))
    r4["triage"] = [_ptri("P4", c4, "medium", ("M", "M", "M"), "reported")]
    chk("정리 P4: MED 1 보고 → 완료", triage_complete(r4, "P4") and route_of(r4)["kind"] == "DONE")
    r4["triage"] = [_ptri("P4", c4, "low", ("M", "M", "M"), "reported")]
    chk("정리 P4: MED 자리에 LOW → 미완 · I-TR", not triage_complete(r4, "P4") and any("I-TR" in e for e in errs(r4)))
    r5 = _prev(last_ml={"P5": (1, 1)}); r5["cycles"][-1]["gaps"] = 1
    c5 = r5["cycles"][-1]["n"]
    r5["triage"] = [_ptri("P5", c5, "medium", ("H", "H", "H"), "reported")]
    chk("정리 P5: MED 1·LOW 1·확정 GAP 1 → 항목 1건으로 완료", triage_complete(r5, "P5") and validate(_st([_trk(r5)])) == [])
    r5["triage"].append(_ptri("P5", c5, "low", ("H", "H", "H"), "reported"))
    chk("정리 P5: 확정 GAP 을 빼면 1건인데 2건 → 미완 · I-TR", not triage_complete(r5, "P5")
        and any("I-TR" in e and "확정 GAP" in e for e in errs(r5)))
    r2 = dict(r, triage=[r["triage"][0], _ptri("P3", c3, "low", ("L", "L", "M"), "reported")])
    chk("정리: 고쳐야 하는 항목(합 4)을 reported 로 → I-TR · 미완",
        any("I-TR" in e and "reported" in e for e in errs(r2)) and not triage_complete(r2, "P3"))
    r2 = dict(r, triage=[r["triage"][0], _ptri("P3", c3, "low", ("L", "L", "H"), "fixed")])
    chk("정리: 고칠 항목이 아닌 것(합 5)을 fixed 로 → I-TR · 미완",
        any("I-TR" in e and "고칠 항목이 아닌데" in e for e in errs(r2)) and not triage_complete(r2, "P3"))
    r2 = dict(r, triage=[r["triage"][0], {k: v for k, v in r["triage"][1].items() if k != "ref"}])
    chk("정리: fixed 에 근거(ref)가 없으면 I-TR", any("I-TR" in e and "ref" in e for e in errs(r2)))
    r2 = dict(r, triage=[dict(r["triage"][0], ref="abc1234"), r["triage"][1]])
    chk("정리: reported 에 근거(ref)를 달면 I-TR", any("I-TR" in e and "reported 는 ref" in e for e in errs(r2)))
    r2 = dict(r, triage=[r["triage"][0], dict(r["triage"][1], id=r["triage"][0]["id"])])
    chk("정리: 항목 id 가 겹치면 I-TR", any("I-TR" in e and "겹친다" in e for e in errs(r2)))
    r2 = dict(r, triage=[r["triage"][0], dict(r["triage"][1], must_fix=False)])
    chk("정리: must_fix 기록이 판정과 다르면 I-TR", any("I-TR" in e and "must_fix" in e for e in errs(r2)))
    r2 = dict(r, triage=[r["triage"][0], dict(r["triage"][1], cycle=99)])
    chk("정리: 없는 라운드를 가리키면 I-TR · 미완", any("I-TR" in e for e in errs(r2)) and not triage_complete(r2, "P3"))
    for k in ("desc", "fix"):
        r2 = dict(r, triage=[r["triage"][0], dict(r["triage"][1], **{k: " "})])
        chk(f"정리: {k} 가 비면 I-TR", any("I-TR" in e and k in e for e in errs(r2)))
    old_rule = {k: v for k, v in dict(r["triage"][1], rule="all_low", must_fix=False, status="reported", impact="L",
                                       difficulty="L", time="M").items() if k != "ref"}
    r2 = dict(r, triage=[r["triage"][0], old_rule])
    chk("정리: 적을 때의 규칙(all_low)으로 읽는다 — 기본 규칙이 바뀌어도 이미 적은 항목은 깨지지 않는다",
        not any("I-TR" in e for e in errs(r2)) and triage_complete(r2, "P3"))
    # 앞 라운드의 MED·LOW 는 정리 대상이 아니다(가장 마지막 라운드 기준)
    r = _prev(); r["cycles"][0]["medium"] = 3; r["cycles"][0]["found"] = 4
    chk("정리: 앞 라운드의 MED 는 세지 않는다(마지막 라운드만)", triage_complete(r, "P3") and route_of(r)["kind"] == "DONE")
    # P5 — 확정 GAP 은 정리에서 빼고 P6 가 닫는다
    r = _prev(last_ml={"P5": (2, 1)})
    r["cycles"][-1]["gaps"] = 3
    chk("정리 P5: MED·LOW 가 전부 확정 GAP 이면 정리 항목 0 건으로 완료", triage_complete(r, "P5") and route_of(r)["kind"] == "DONE")
    r["cycles"][-1]["gaps"] = 2
    chk("정리 P5: 확정 GAP 2 를 빼고 1건이 남으면 미완", triage_need(r, "P5")[3] == 1 and not triage_complete(r, "P5"))
    r["cycles"][-1]["gaps"] = 4
    chk("정리 P5: gaps 가 MED·LOW 합보다 크면 I-VP", any("I-VP" in e and "gaps" in e for e in errs(r)))
    r = _prev(); r["cycles"][0]["gaps"] = 0
    chk("정리: gaps 는 P5 라운드에만(I-VP)", any("I-VP" in e and "gaps" in e for e in errs(r)))
    r = _prev(); r["counts"] = {"open_gaps": 1, "needs_sim": 0}; r["phases"]["P6"] = {"status": "unknown"}
    chk("정책 리비전도 확정 GAP 은 P6 가 닫는다(open_gaps 가 남으면 갭 수정)", route_of(r)["skill"] == "feature-gap-fix"
        and completion_predicate(r, _trk(r)) is False)
    # P3 이어받기는 정책 리비전에서도 그대로 — 2명 출처를 이어받는다
    r = _prev()
    chk("정책: 마친 P3(2명) 를 화면 무관 변경에서 이어받을 수 있다",
        p3_carry_problem(r, _trk(r), "H", "H2", ["lib/feature/x/cubit/c.dart"]) is None)
    r = _prev(last_ml={"P3": (0, 1)})
    chk("정책: 마무리 정리는 P3 단계 완료 조건이 아니라서, 정리 전이어도 마친 P3 는 이어받는다",
        p3_carry_problem(r, _trk(r), "H", "H2", []) is None and not completion_predicate(r, _trk(r)))
    # 표시 — 정책 리비전만 달라진다
    out = render(_st([_trk(_prev())]))
    chk("render: 정책 리비전은 표지와 라운드 수를 보인다", "·검증 정책 11-02" in out and "·2R" in out)
    chk("render: 옛 리비전은 그대로", "검증 정책" not in render(_st([_trk(_rev())])))


def _selftest_config(chk):
    """루트·설정 해석 — 무설정(.dlp 기본) · 옛 폴더만 있는 프로젝트 · v2 설정 · 참조 문서 번들 폴백 · 레이아웃이 이어받기 목록을 만든다."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        c0 = load_config(root)
        chk("설정: 무설정 → .dlp · 영역 없음 · impl=루트 · 기본 게이트",
            c0["docs_dir"] == DEFAULT_DOCS and c0["area"] == "" and c0["impl_dir"] == "." and c0["gates"] == DEFAULT_GATES
            and c0["qa_cases_dir"] is None and c0["layout"]["feature_root"] == "lib/feature" and c0["tools"]["pr_ready"] is None)
        p0, st0 = resolve_ref(root, c0, "process")
        chk("설정: 프로젝트에 절차 문서가 없으면 번들 사본", st0 == "번들" and p0 == (SKILL_DIR / BUNDLED_REFS["process"]).resolve())
        chk("설정: 레포 밖으로 벗어난 참조({impl}/..)는 없음", resolve_ref(root, c0, "dependencies")[1] == "없음")
        chk("설정: 기본 레이아웃의 이어받기 목록 = 원본 목록",
            set(non_render_patterns(c0)) >= {r"^lib/feature/[^/]+/(?:cubit|repository|provider|model|analytics)/",
                                             r"^lib/feature/[^/]+/[^/]+_module\.dart$", r"^test/", r"^integration_test/",
                                             r"^docs/", r"^ai_specs/", r"\.md$", r"^scripts/", r"^tool/", r"^\.claude/",
                                             r"^\.github/", r"^harness_lints/", r"^qa/"})
        (root / LEGACY_DOCS).mkdir(parents=True)
        c1 = load_config(root)
        chk("설정: 옛 폴더만 있으면 그 경로 · 영역=마지막 조각 · impl=부모",
            c1["docs_dir"] == LEGACY_DOCS and c1["area"] == Path(LEGACY_DOCS).name and c1["impl_dir"] == Path(LEGACY_DOCS).parent.as_posix())
        (root / LEGACY_DOCS / "development-process.md").write_text("x", encoding="utf-8")
        chk("설정: 프로젝트에 절차 문서가 있으면 그것", resolve_ref(root, c1, "process")[1] == "")
        (root / ".dlp").mkdir()
        (root / CONFIG_REL).write_text(json.dumps({
            "docs_dir": "plan/dev/home", "impl_dir": "plan/dev", "qa_cases_dir": "plan/qa", "private_dir": "local",
            "layout": {"feature_root": "lib/features", "test_root": "spec", "tooling_dirs": ["bin"]},
            "gates": ["make check"], "ci": {"remote": "bin/ci.sh"}, "tools": {"pr_ready": "bin/pr_ready.py", "extra": "bin/x"},
            "refs": {"process": "{impl}/proc.md"}}), encoding="utf-8")
        c2 = load_config(root)
        chk("설정: v2 키를 읽는다",
            c2["docs_dir"] == "plan/dev/home" and c2["area"] == "home" and c2["impl_dir"] == "plan/dev"
            and c2["qa_cases_dir"] == "plan/qa" and c2["private_dir"] == "local" and c2["gates"] == ["make check"]
            and c2["ci"] == {"remote": "bin/ci.sh", "batch": None} and c2["tools"]["pr_ready"] == "bin/pr_ready.py"
            and c2["tools"]["extra"] == "bin/x" and c2["refs"]["process"] == "plan/dev/proc.md"
            and c2["layout"]["core_root"] == "lib/core" and c2["layout"]["test_root"] == "spec")
        old = globals()["NON_RENDER_PATTERNS"]
        globals()["NON_RENDER_PATTERNS"] = non_render_patterns(c2)
        try:
            chk("설정: 레이아웃이 이어받기 목록을 바꾼다",
                render_paths_hit(["lib/features/a/cubit/c.dart", "spec/a_test.dart", "plan/qa/c1/x.json", "bin/t.sh",
                                  "local/cap.png"]) == []
                and render_paths_hit(["lib/feature/a/cubit/c.dart", "test/a_test.dart", "scripts/t.sh"])
                == ["lib/feature/a/cubit/c.dart", "test/a_test.dart", "scripts/t.sh"])
        finally:
            globals()["NON_RENDER_PATTERNS"] = old
        rows = {k: (v, st) for k, v, st in paths_rows(root, c2, "home")}
        chk("설정: paths 줄 — 없는 도구는 (없음), 번들 참조는 (번들)·설정 참조는 그 경로",
            rows["tool.pr_ready"][1] == "없음" and rows["tool.decisions"] == ("(미설정)", "없음")
            and rows["ref.understanding_format"][1] == "번들" and rows["ref.process"][1] == "번들"
            and rows["ci.remote"] == ("bin/ci.sh", "") and rows["tool.ac_trace"][1] == "번들"
            and str(rows["spec"][0]).endswith("ai_specs/home.md") and str(rows["layout.test_root"][0]).endswith("/spec"))
        (root / "plan/dev").mkdir(parents=True, exist_ok=True)
        (root / "plan/dev/proc.md").write_text("x", encoding="utf-8")
        chk("설정: 설정한 참조 파일이 생기면 번들보다 그것", resolve_ref(root, c2, "process") == ((root / "plan/dev/proc.md").resolve(), ""))
        (root / CONFIG_REL).write_text("[1]", encoding="utf-8")
        try:
            load_config(root)
            chk("설정: 최상위가 객체가 아니면 거부", False)
        except SystemExit:
            pass


def selftest():
    fails = []

    def chk(n, c):
        if not c:
            fails.append(n)

    # 함수 시험은 기본 레이아웃(lib/feature·test)을 전제로 한다 — 실행한 프로젝트의 설정이 판정을 바꾸지 않게 기본값으로 돌린다
    global NON_RENDER_PATTERNS
    NON_RENDER_PATTERNS = non_render_patterns(load_config(None))
    _selftest_config(chk)

    r = _rev(); t = _trk(r)
    chk("complete→DONE", route_rev(r, t)["kind"] == "DONE")
    chk("complete predicate", completion_predicate(r, t) is True)
    chk("valid complete → no errors", validate(_st([t])) == [])
    # I-Q: P4 pass 인데 리뷰증거 없음 → validate FAIL + route back
    r = _rev(); r["evidence"] = [e for e in r["evidence"] if not (e["kind"] == "review" and e["phase"] == "P4")]
    chk("P4 pass no-review → I-Q", any("I-Q" in e for e in validate(_st([_trk(r, status="parked")]))))
    chk("P4 no-review → route P4", route_rev(r, _trk(r))["skill"] == "feature-runtime-qa")
    # head 미상 → 완료 불가(R3)
    r = _rev(); r["exec"] = {"branch": "b"}
    chk("no head → not complete", completion_predicate(r, _trk(r)) is False)
    chk("no head → route 보강", route_rev(r, _trk(r))["skill"] == "feature-implement")
    # stale gate head
    r = _rev(); r["evidence"][0]["head_commit"] = "OLD"
    chk("stale gate head → not complete", completion_predicate(r, _trk(r)) is False)
    # P2 skip 불가
    r = _rev(); r["phases"]["P2"]["logic"]["status"] = "skip"
    chk("P2 skip → validate FAIL", any("I1-enum" in e for e in validate(_st([_trk(r, status="parked")]))))
    # 여분 phase 키 P7
    r = _rev(); r["phases"]["P7"] = {"status": "pass"}
    chk("extra P7 → I-PK", any("I-PK" in e for e in validate(_st([_trk(r, status="parked")]))))
    # mid 모순 P4 pass P2 wip
    r = _rev(); r["phases"]["P2"]["logic"]["status"] = "wip"
    chk("mono P4>P2 → I-M", any("I-M" in e for e in validate(_st([_trk(r, status="parked")]))))
    # P1→P2: P2 pass 인데 P1 unknown/미승인
    r = _rev(); r["phases"]["P1"]["logic"]["status"] = "unknown"; r["approved"]["logic"] = False
    chk("P2 over P1 → I-M/I-A2", any(("I-M" in e or "I-A2" in e) for e in validate(_st([_trk(r, status="parked")]))))
    # counts null → 재감사
    r = _rev(); r["counts"] = {"open_gaps": None, "needs_sim": None}
    chk("counts null → audit", route_rev(r, _trk(r))["skill"] == "feature-scenario-audit")
    # P5 streak<2
    r = _rev(); r["phases"]["P5"]["clean_streak"] = 1
    chk("P5 streak<2 → P5", route_rev(r, _trk(r))["skill"] == "feature-scenario-audit")
    # 라운드 상한 종료(ROUND_CLOSE_MIN): 무발견 2연속이 아니어도 2라운드 이상·최근 사이클 HIGH 0 이면 수렴
    #   (아래쪽에 다른 _cy 가 있어 이름을 _cyc 로 둔다. n 은 실데이터처럼 늘린다 — «가장 최근» 을 리스트 끝으로
    #    고르든 n 최대로 고르든 같은 답이 나와야 하고, 시험이 그 구현 차이를 잠그면 안 된다.)
    def _cyc(phase, high, n, medium=1, low=1):
        return {"n": n, "phase": phase, "found": high + medium + low, "resolved": 0, "remaining": 0,
                "high": high, "medium": medium, "low": low, "at": f"2026-10-04T00:{n:02d}:00+0900"}

    def _p5cap(round_=3, status="pass"):
        r_ = _rev(); r_["phases"]["P5"] = {"status": status, "clean_streak": 0, "round": round_}
        return r_
    r = _p5cap(); r["cycles"] = [_cyc("P5", 1, 1), _cyc("P5", 0, 2)]
    chk("P5 round3·최근 high0 → DONE", route_rev(r, _trk(r))["kind"] == "DONE")
    chk("P5 round3·최근 high0 → validate OK", validate(_st([_trk(r)])) == [])
    r["cycles"] = [_cyc("P5", 0, 1), _cyc("P5", 2, 2)]
    chk("P5 앞 high0·최근 high2 → P5", route_rev(r, _trk(r))["skill"] == "feature-scenario-audit")
    r["cycles"] = [_cyc("P5", 0, 1)]; r["cycles"][0].pop("high")
    chk("P5 최근 사이클 high 없음 → P5(옛 형식 불인정)", route_rev(r, _trk(r))["skill"] == "feature-scenario-audit")
    # high 는 «정수 0» 만 인정한다 — JSON false·0.0·null·음수·문자열은 0 이 아니다(_nnint 와 같은 축)
    for bad_high in ("0", False, 0.0, None, -1):
        r["cycles"] = [_cyc("P5", 0, 1)]; r["cycles"][0]["high"] = bad_high
        chk(f"P5 high {bad_high!r} → P5(정수 0 만 인정)", route_rev(r, _trk(r))["skill"] == "feature-scenario-audit")
    r["cycles"] = []
    chk("P5 round3·사이클 없음 → P5", route_rev(r, _trk(r))["skill"] == "feature-scenario-audit")
    r = _p5cap(round_=1); r["cycles"] = [_cyc("P5", 0, 1)]
    chk("P5 round1 단발 high0 → P5", route_rev(r, _trk(r))["skill"] == "feature-scenario-audit")
    r = _p5cap(round_=2); r["cycles"] = [_cyc("P3", 0, 1)]
    chk("P5 다른 단계(P3) 사이클만 high0 → P5", route_rev(r, _trk(r))["skill"] == "feature-scenario-audit")
    # 상한은 수렴만 대신한다 — pass 상태와 리뷰 증거는 그대로 요구한다
    r = _p5cap(status="wip"); r["cycles"] = [_cyc("P5", 0, 1)]
    chk("P5 wip 이면 상한 조건이 맞아도 P5", route_rev(r, _trk(r))["skill"] == "feature-scenario-audit")
    r = _p5cap(); r["cycles"] = [_cyc("P5", 0, 1)]
    r["evidence"] = [e for e in r["evidence"] if not (e.get("kind") == "review" and e.get("phase") == "P5")]
    chk("P5 리뷰 증거가 없으면 상한 조건이 맞아도 P5", route_rev(r, _trk(r))["skill"] == "feature-scenario-audit")
    # 옛 경로(무발견 2연속)는 사이클과 상관없이 그대로다 — 상한은 «또는» 으로만 붙는다
    r = _rev(); r["cycles"] = [_cyc("P5", 1, 1)]
    chk("P5 clean_streak2 면 최근 사이클 HIGH 가 있어도 DONE(옛 경로 유지)", route_rev(r, _trk(r))["kind"] == "DONE")

    def _p3cap(round_=2, status="pass"):
        r_ = _rev(); r_["phases"]["P3"] = {"status": status, "clean_streak": 1, "round": round_, "preflight_fail": False}
        return r_
    r = _p3cap(); r["cycles"] = [_cyc("P3", 0, 1)]
    chk("P3 round2·최근 high0 → DONE", route_rev(r, _trk(r))["kind"] == "DONE")
    r["cycles"] = [_cyc("P3", 1, 1)]
    chk("P3 round2·최근 high1 → visual-verify", route_rev(r, _trk(r))["skill"] == "visual-verify")
    # P3 는 1라운드로 닫힌다(ROUND_CLOSE_MIN_BY_PHASE) — P5 는 아래 «P5 round1 단발» 이 2라운드를 계속 요구한다
    r = _p3cap(round_=1); r["cycles"] = [_cyc("P3", 0, 1)]
    chk("P3 round1·최근 high0 → DONE(P3 는 1라운드로 닫는다)", route_rev(r, _trk(r))["kind"] == "DONE")
    r["cycles"] = [_cyc("P3", 1, 1)]
    chk("P3 round1·최근 high1 → visual-verify", route_rev(r, _trk(r))["skill"] == "visual-verify")
    # _rev 의 P5 는 round 2 다 — P3 의 round 를 P5 것으로 읽는 실수는 여기서만 드러난다
    r = _p3cap(round_=0); r["cycles"] = [_cyc("P3", 0, 1)]
    chk("P3 round0·high0 → visual-verify(P5 의 round 와 섞이지 않는다)", route_rev(r, _trk(r))["skill"] == "visual-verify")
    r = _p3cap(status="wip"); r["cycles"] = [_cyc("P3", 0, 1)]
    chk("P3 wip 이면 상한 조건이 맞아도 visual-verify", route_rev(r, _trk(r))["skill"] == "visual-verify")
    r = _p3cap(); r["cycles"] = [_cyc("P3", 0, 1)]
    r["evidence"] = [e for e in r["evidence"] if not (e.get("kind") == "review" and e.get("phase") == "P3")]
    chk("P3 리뷰 증거가 없으면 상한 조건이 맞아도 visual-verify", route_rev(r, _trk(r))["skill"] == "visual-verify")
    # 라운드 상한으로 닫힌 P5 위에서는 P6 pass 가 단조성(I-M)에 막히지 않는다(여기가 막히면 트랙을 닫을 수 없다)
    r = _p5cap(); r["phases"]["P6"] = {"status": "pass", "round": 1}; r["cycles"] = [_cyc("P5", 0, 1)]
    chk("라운드 상한 P5 위 P6 pass → I-M 없음", not any("I-M" in e for e in validate(_st([_trk(r)]))))
    r["cycles"] = [_cyc("P5", 1, 1)]
    chk("최근 high1 P5 위 P6 pass → I-M", any("I-M" in e for e in validate(_st([_trk(r)]))))
    # approve ui without P1.ui
    r = _rev(); r["phases"]["P1"]["ui"]["status"] = "unknown"
    chk("approve without P1.ui → I-A", any("I-A" in e for e in validate(_st([_trk(r, status="parked")]))))
    # two active same branch
    chk("two active → I-B", any("I-B" in e for e in validate(_st([_trk(_rev(), id="t/a"), _trk(_rev(), id="t/b")]))))
    # shared sim udid
    ra, rb = _rev(), _rev(); ra["exec"]["branch"] = "b1"; rb["exec"]["branch"] = "b2"
    chk("shared sim → I-S", any("I-S" in e for e in validate(_st(
        [_trk(ra, id="t/a", branch="b1"), _trk(rb, id="t/b", branch="b2")],
        {"b1": {"release": {"status": "pending"}, "sim": {"udid": "U"}},
         "b2": {"release": {"status": "pending"}, "sim": {"udid": "U"}}}))))
    # P3 skip non-exempt: validate FAIL + completion 도 거짓(track 봄)
    r = _rev(); r["phases"]["P3"] = {"status": "skip"}
    chk("P3 skip non-exempt → I-V", any("I-V" in e for e in validate(_st([_trk(r, status="parked")]))))
    chk("P3 skip non-exempt → not complete", completion_predicate(r, _trk(r)) is False)
    chk("P3 skip exempt → complete", completion_predicate(r, _trk(r, visual_exempt=True)) is True)
    # open block → STOP
    r = _rev(); r["blocks"] = [{"id": "B1", "status": "open", "user_literal": "…"}]
    chk("open block → STOP", route_rev(r, _trk(r))["kind"] == "STOP")
    # P3 round>3 → STOP
    r = _rev(); r["phases"]["P3"] = {"status": "wip", "clean_streak": 0, "round": 4}
    chk("P3 round>3 → STOP", route_rev(r, _trk(r))["kind"] == "STOP")
    # P6 escalation counts 0
    r = _rev(); r["phases"]["P6"] = {"status": "wip", "round": 4}
    chk("P6 round>3 counts0 → STOP", route_rev(r, _trk(r))["kind"] == "STOP")
    # P4 도 같은 브레이크 — 3을 넘기면 STOP, 3까지는 계속, 통과한 P4 는 round 와 무관
    r = _rev(); r["phases"]["P4"] = {"status": "wip", "round": 4}
    res = route_rev(r, _trk(r))
    chk("P4 round>3 → STOP", res["kind"] == "STOP" and "P4" in res["reason"])
    r = _rev(); r["phases"]["P4"] = {"status": "wip", "round": ESCALATE_ROUND}
    chk("P4 round=3 → 계속 feature-runtime-qa", route_rev(r, _trk(r))["skill"] == "feature-runtime-qa")
    r = _rev(); r["phases"]["P4"] = {"status": "pass", "round": 5}
    chk("P4 pass round5 → DONE(에스컬레이션은 미완 단계만)", route_rev(r, _trk(r))["kind"] == "DONE")
    r = _rev(); r["phases"]["P4"] = {"status": "wip", "round": "4"}
    chk("P4 round 문자열 → I1-type", any("I1-type" in e and ".P4." in e for e in validate(_st([_trk(r, status="parked")]))))
    # P4 브레이크는 새 형식 P4 사이클 수로도 걸린다(round 를 손으로 안 적는 습관에서도 걸려야 한다)
    def _p4cy(n, new=True, logged=False):
        out = []
        for i in range(1, n + 1):
            cy = {"n": i, "phase": "P4", "found": 1, "resolved": 1, "remaining": 0, "note": f"r{i}"}
            if new:
                cy.update(high=1, medium=0, low=0, at="2026-10-02T10:00:00+0900")
            if logged:
                cy["logged_at"] = "2026-10-03T10:00:00+0900"
            out.append(cy)
        return out
    r = _rev(); r["phases"]["P4"] = {"status": "wip"}; r["cycles"] = _p4cy(4)
    res = route_rev(r, _trk(r))
    chk("새 형식 P4 사이클 4개(round 없음) → STOP", res["kind"] == "STOP" and "P4" in res["reason"])
    r = _rev(); r["phases"]["P4"] = {"status": "wip"}; r["cycles"] = _p4cy(3)
    chk("새 형식 P4 사이클 3개 → 계속", route_rev(r, _trk(r))["skill"] == "feature-runtime-qa")
    r = _rev(); r["phases"]["P4"] = {"status": "wip"}; r["cycles"] = _p4cy(5, new=False)
    chk("이 판 전에 적힌 옛 형식 P4 사이클(표시 없음)은 브레이크에 안 센다",
        route_rev(r, _trk(r))["skill"] == "feature-runtime-qa")
    # 옛 리비전에 옛 형태로 **이 판이** 적은 사이클(logged_at)은 센다 — 심각도를 빠뜨렸다고 R5 가 꺼지면 안 된다
    #   (안 세면 문서대로 옛 형태를 여러 개 적어도 STOP 이 안 난다).
    r = _rev(); r["phases"]["P4"] = {"status": "wip"}; r["cycles"] = _p4cy(4, new=False, logged=True)
    res = route_rev(r, _trk(r))
    chk("이 판이 옛 형태로 적은 P4 사이클 4개 → STOP", res["kind"] == "STOP" and "P4" in res["reason"])
    r = _rev(); r["phases"]["P4"] = {"status": "wip"}; r["cycles"] = _p4cy(3, new=False, logged=True)
    chk("이 판이 옛 형태로 적은 P4 사이클 3개 → 계속", route_rev(r, _trk(r))["skill"] == "feature-runtime-qa")
    r = _rev(); r["phases"]["P4"] = {"status": "wip"}
    r["cycles"] = _p4cy(2, new=False) + _p4cy(2, new=False, logged=True) + _p4cy(1)
    chk("표시 없는 옛 사이클 2 + 옛 형태 표시 2 + 새 형식 1 → 3 으로 세어 계속",
        p4_rounds(r) == 3 and route_rev(r, _trk(r))["skill"] == "feature-runtime-qa")
    r = _rev(); r["cycles"] = _p4cy(1, new=False, logged=True)
    r["cycles"][0]["logged_at"] = "어제"
    chk("logged_at 이 시각이 아니면 I-CY", any("I-CY" in e and "logged_at" in e
                                             for e in validate(_st([_trk(r, status="parked")]))))
    r = _rev(); r["phases"]["P4"] = {"status": "wip"}
    r["cycles"] = [dict(cy, phase="P3") for cy in _p4cy(4)]
    chk("다른 단계의 새 형식 사이클은 P4 브레이크에 안 센다", route_rev(r, _trk(r))["skill"] == "feature-runtime-qa")
    # 같은 루프의 사이클만 센다 — 앞 루프(마지막 P4 통과·새 head 게이트 앞)의 사이클은 빼고(격리 검증 지적)
    r = _rev(); r["phases"]["P4"] = {"status": "wip", "cycle_from": 3}; r["cycles"] = _p4cy(4)
    chk("앞 루프 사이클 3 + 새 루프 1 → 계속(거짓 STOP 아님)", route_rev(r, _trk(r))["skill"] == "feature-runtime-qa")
    r = _rev(); r["phases"]["P4"] = {"status": "wip", "cycle_from": 3}; r["cycles"] = _p4cy(7)
    chk("새 루프 안에서 4개면 여전히 STOP", route_rev(r, _trk(r))["kind"] == "STOP")
    for bad in ("3", -1, 9, True):
        r = _rev(); r["phases"]["P4"] = {"status": "wip", "cycle_from": bad}; r["cycles"] = _p4cy(4)
        chk(f"cycle_from {bad!r} → I1-type", any("I1-type" in e and "cycle_from" in e
                                                 for e in validate(_st([_trk(r, status="parked")]))))
    r = _rev(); r["cycles"] = _p4cy(5)
    chk("통과한 P4 는 사이클 수와 무관하게 DONE", route_rev(r, _trk(r))["kind"] == "DONE")
    r = _rev(); r["phases"]["P4"] = {"status": "wip"}; r["cycles"] = _p4cy(4)
    chk("지표: 사이클로 센 P4 미완 목록", dlp_metrics(_st([_trk(r, status="parked")]))["p4_unfinished_round_over_3"]
        == ["t/x@v1:P4=4(parked)"])
    # P6 skip nonzero counts → I-P6
    r = _rev(); r["counts"] = {"open_gaps": 5, "needs_sim": 0}
    chk("P6 skip counts>0 → I-P6", any("I-P6" in e for e in validate(_st([_trk(r, status="parked")]))))
    # fake done
    r = _rev(); r["counts"] = {"open_gaps": None, "needs_sim": None}
    chk("fake done → I-C", any("I-C" in e for e in validate(_st([_trk(r, status="done")]))))
    # None branch → route STOP (크래시 아님)
    r = _rev(); r["exec"] = {}
    try:
        res = route(_st([_trk(r, branch=None)], {"b": {"release": {"status": "pending"}}}))
        chk("None branch → no crash", isinstance(res, list))
    except Exception:
        chk("None branch → no crash", False)
    # sim udid None + active P3 route → STOP(lease)
    r = _rev(); r["phases"]["P3"] = {"status": "wip", "round": 1}
    st = _st([_trk(r)], {"b": {"release": {"status": "pending"}, "sim": {}}})
    chk("sim udid None P3 → STOP", route(st)[0]["kind"] == "STOP")
    # ── 라운드2 회귀 ──
    # C2: 최신 review UNSOUND 이 옛 SOUND 를 덮음 → 완료 불가 + I-Q
    r = _rev(); r["evidence"].append({"kind": "review", "phase": "P4", "verifier_count": 1, "verdict": "UNSOUND", "head_commit": "H"})
    chk("latest UNSOUND → not complete", completion_predicate(r, _trk(r)) is False)
    chk("latest UNSOUND → I-Q", any("I-Q" in e for e in validate(_st([_trk(r, status="parked")]))))
    # H3: verifier_count 문자열 → 크래시 없이 I-EV + 완료 불가
    r = _rev()
    for e in r["evidence"]:
        if e.get("phase") == "P4" and e["kind"] == "review":
            e["verifier_count"] = "many"
    chk("string verifier_count → I-EV", any("I-EV" in e for e in validate(_st([_trk(r, status="parked")]))))
    chk("string verifier_count → no crash, not complete", completion_predicate(r, _trk(r)) is False)
    # codex 문자열 → I-EV
    r = _rev(); r["evidence"].append({"kind": "note", "codex": "false"})
    chk("string codex → I-EV", any("I-EV" in e for e in validate(_st([_trk(r, status="parked")]))))
    # visual_exempt 문자열 → 면제 아님
    r = _rev(); r["phases"]["P3"] = {"status": "skip"}
    chk("visual_exempt string → not exempt", completion_predicate(r, _trk(r, visual_exempt="true")) is False)
    chk("visual_exempt string → I1-type", any("I1-type" in e for e in validate(_st([_trk(r, status="parked", visual_exempt="true")]))))
    # M5: P6 pass round4 counts0 완료 → DONE (에스컬레이션 아님)
    r = _rev(); r["phases"]["P6"] = {"status": "pass", "round": 4}
    chk("P6 pass round4 → DONE", route_rev(r, _trk(r))["kind"] == "DONE")
    # P6 wip round4 counts0 → STOP(에스컬레이션 보존)
    r = _rev(); r["phases"]["P6"] = {"status": "wip", "round": 4}
    chk("P6 wip round4 → STOP", route_rev(r, _trk(r))["kind"] == "STOP")
    # M6: phase 키 누락(P4 삭제) → I-PK
    r = _rev(); del r["phases"]["P4"]
    chk("missing P4 key → I-PK", any("I-PK" in e for e in validate(_st([_trk(r, status="parked")]))))
    # M7: 신규 gate head 없음(비 migration) → I-EV / migration 예외 → OK
    r = _rev(); r["evidence"][0].pop("head_commit")
    chk("gate no head → I-EV", any("I-EV" in e for e in validate(_st([_trk(r, status="parked")]))))
    r = _rev(); r["evidence"][0].pop("head_commit"); r["evidence"][0]["source"] = "board-migration"
    chk("gate no head + migration → OK", not any("I-EV" in e for e in validate(_st([_trk(r, status="parked")]))))
    # int branch → I1-branch + route 무크래시
    r = _rev(); r["exec"]["branch"] = 123
    chk("int branch → I1-branch", any("I1-branch" in e for e in validate(_st([_trk(r)], {"b": {"release": {"status": "pending"}}}))))
    try:
        r2 = _rev(); r2["exec"]["branch"] = 123
        route(_st([_trk(r2)], {"b": {"release": {"status": "pending"}}}))
        chk("int branch route → no crash", True)
    except Exception:
        chk("int branch route → no crash", False)
    # P2 양절반 pass 인데 gate 없음 → I-M
    r = _rev(); r["evidence"] = [e for e in r["evidence"] if e["kind"] != "gate"]
    chk("P2 pass no gate → I-M", any("I-M" in e for e in validate(_st([_trk(r, status="parked")]))))
    # ── 라운드3 회귀 (malformed/manual state + 타입 혼동) ──
    r = _rev(); r["counts"] = {"open_gaps": False, "needs_sim": False}
    chk("counts bool → I1-counts", any("I1-counts" in e for e in validate(_st([_trk(r, status="parked")]))))
    chk("counts bool → not complete", completion_predicate(r, _trk(r)) is False)
    r = _rev(); r["approved"]["logic"] = "false"; r["approved"]["ui"] = "false"
    chk("approved string → not yes", approved_state(r) == "no")
    chk("approved string → I1-type", any("I1-type" in e for e in validate(_st([_trk(r, status="parked")]))))
    r = _rev(); r["phases"]["P5"]["clean_streak"] = 2.9
    chk("float streak → I1-type", any("I1-type" in e for e in validate(_st([_trk(r, status="parked")]))))
    chk("float streak → not complete", completion_predicate(r, _trk(r)) is False)
    r = _rev(); r["evidence"].append("oops")
    try:
        errs2 = validate(_st([_trk(r, status="parked")])); completion_predicate(r, _trk(r))
        chk("non-dict evidence → no crash", True)
        chk("non-dict evidence → I1-type", any("I1-type" in e for e in errs2))
    except Exception:
        chk("non-dict evidence → no crash", False)
    st = _st([_trk(_rev(), status="parked")], {"b": {"release": {"status": "pending"}, "sim": {"udid": "U"}, "needs_human": 7}})
    chk("needs_human int → I1-type", any("I1-type" in e for e in validate(st)))
    try:
        route(st); chk("needs_human int route → no crash", True)
    except Exception:
        chk("needs_human int route → no crash", False)

    # 형제 컨테이너 shape 손상(blocks/unknowns/phases/cross_cutting) → 크래시 없이 I1-type
    def _nct(name, mut):
        r = _rev(); mut(r)
        try:
            e3 = validate(_st([_trk(r, status="parked")]))
            chk(f"{name} no-crash", True)
            chk(f"{name} I1-type", any("I1-type" in x for x in e3))
        except Exception:
            chk(f"{name} no-crash", False)
    _nct("blocks non-dict item", lambda r: r.__setitem__("blocks", ["oops"]))
    _nct("blocks non-list", lambda r: r.__setitem__("blocks", "nope"))
    _nct("numeric block id", lambda r: r.__setitem__("blocks", [{"id": 5, "status": "open", "user_literal": "x"}]))
    _nct("unknowns non-dict", lambda r: r["approved"].__setitem__("unknowns", ["x"]))
    _nct("phases non-dict", lambda r: r.__setitem__("phases", "bad"))
    try:
        stx = _st([_trk(_rev(), status="parked")]); stx["cross_cutting"] = ["oops"]
        chk("cross_cutting non-dict no-crash", isinstance(validate(stx), list) and any("I1-type" in x for x in validate(stx)))
    except Exception:
        chk("cross_cutting non-dict no-crash", False)
    # 심층 malformed 퍼즈 — validate/route/render 크래시 0 (비-dict 값·스칼라 컨테이너 방어)
    _fuzz = [lambda r: r.__setitem__("phases", []), lambda r: r["phases"].__setitem__("P3", "x"),
             lambda r: r["phases"]["P1"].__setitem__("logic", "x"), lambda r: r.__setitem__("exec", "x"),
             lambda r: r.__setitem__("exec", [1]), lambda r: r.__setitem__("counts", [0]),
             lambda r: r["counts"].__setitem__("open_gaps", "x"), lambda r: r.__setitem__("approved", []),
             lambda r: r.__setitem__("approved", "yes"), lambda r: r["evidence"].append(None),
             lambda r: r["evidence"].append("x"), lambda r: r.__setitem__("blocks", "x"),
             lambda r: r.__setitem__("awaiting", 7), lambda r: r.__setitem__("cycles", 5),
             lambda r: r["exec"].__setitem__("head_commit", 123)]
    for i, mut in enumerate(_fuzz):
        rr = _rev()
        try:
            mut(rr)
            sfz = _st([_trk(rr, status="parked")]); validate(sfz); route(sfz); render(sfz)
            chk(f"fuzz{i} no-crash", True)
        except Exception:
            chk(f"fuzz{i} no-crash", False)
    for kind, ov in [("branch str", ("branches", {"b": "x"})), ("branch list", ("branches", {"b": [1]})),
                     ("track int", ("tracks", [5])), ("track None", ("tracks", [None])),
                     ("tracks notlist", ("tracks", "x"))]:
        sfz = _st([_trk(_rev(), status="parked")]); sfz[ov[0]] = ov[1]
        try:
            validate(sfz); route(sfz); render(sfz); chk(f"{kind} no-crash", True)
        except Exception:
            chk(f"{kind} no-crash", False)
    rc = _rev(); rc["blocks"] = [1, "x"]                          # 손상 blocks → completion fail-closed
    chk("malformed blocks → fail-closed", completion_predicate(rc, _trk(rc)) is False)
    rh = _rev(); rh["exec"]["head_commit"] = 123                  # 숫자 head → I1-type
    chk("numeric head → I1-type", any("I1-type" in e for e in validate(_st([_trk(rh, status="parked")]))))
    scc = _st([_trk(_rev(), status="parked")]); scc["cross_cutting"] = [{"id": "X", "status": "closed", "carry_items": 7}]
    try:
        chk("cross carry scalar → I1-type", any("I1-type" in e for e in validate(scc)))
        render(scc); chk("cross carry render no-crash", True)
    except Exception:
        chk("cross carry render no-crash", False)

    # ── DO-NOW 배치 회귀 (needs-human·add-unknown·done_modulo_await) ──
    rdone = _rev(); rdone["awaiting"] = [{"desc": "BE 대기", "party": "be"}]
    sda = route(_st([_trk(rdone, id="t/d", status="done")], {"b": {"release": {"status": "pending"}, "sim": {"udid": "U"}}}))
    chk("done+await → release STOP", sda[0]["kind"] == "STOP" and "await" in sda[0]["reason"].lower())
    rdone2 = _rev()   # await 없으면 pr
    sda2 = route(_st([_trk(rdone2, id="t/e", status="done")], {"b": {"release": {"status": "pending"}, "sim": {"udid": "U"}}}))
    chk("done no-await → pr", sda2[0]["kind"] == "ACTION" and sda2[0]["skill"] == "pr")
    ru = _rev(); ru["approved"]["unknowns"] = [{"desc": "x", "shakes_state": True, "resolution": "pending"}]
    chk("unresolved shakes+approved → I-A", any("I-A" in e for e in validate(_st([_trk(ru, status="parked")]))))
    ru2 = _rev(); ru2["approved"]["unknowns"] = [{"desc": "x", "shakes_state": True, "resolution": "answered"}]
    chk("resolved shakes → no shakes-I-A", not any("shakes" in e for e in validate(_st([_trk(ru2, status="parked")]))))
    chk("needs-human no-crash", isinstance(needs_human_report(_st([_trk(_rev(), status="parked")])), str))

    # ── 진행 경로(lane) 회귀 ──
    def _short(**over):
        """사람이 짧은 경로를 고른 리비전 — P1·P2 만 끝났고 P3~P6 은 손대지 않음."""
        r = _rev()
        for p_ in LANE_OMITTED:
            r["phases"][p_] = {"status": "unknown"}
        r["counts"] = {"open_gaps": None, "needs_sim": None}
        r["evidence"] = [e for e in r["evidence"] if e["kind"] != "review"]
        r["lane"] = {"path": "short", "by": "u", "at": "d", "recommended": "short"}
        r["evidence"].insert(0, {"kind": "lane", "path": "short", "actor": "u", "at": "d", "recommended": "short"})
        r["lane_required"] = True                       # 새 리비전(표지 있음) — 경로를 P2 전에 골랐다
        for k, v in over.items():
            r[k] = v
        return r
    # 기존 트랙(필드 없음) = 전체: 기본값·라우팅 불변
    chk("lane absent → full", lane_of(_rev()) == "full")
    r = _rev(); r["phases"]["P3"] = {"status": "unknown"}
    chk("lane absent P3 미완 → visual-verify(불변)", route_rev(r, _trk(r))["skill"] == "visual-verify")
    r = _short(); r.pop("lane"); r["evidence"] = [e for e in r["evidence"] if e["kind"] != "lane"]
    chk("lane absent P3~P6 미완 → not complete(불변)", completion_predicate(r, _trk(r)) is False)
    # 짧은 경로 route: P2 GREEN@head 면 DONE, P3~P6 안 감
    r = _short(); t_ = _trk(r)
    chk("short → DONE", route_rev(r, t_)["kind"] == "DONE")
    chk("short → complete", completion_predicate(r, t_) is True)
    chk("short valid → no errors", validate(_st([_trk(_short(), status="done")])) == [])
    r = _short(); r["phases"]["P2"]["ui"]["status"] = "wip"
    chk("short P2 미완 → feature-implement", route_rev(r, _trk(r))["skill"] == "feature-implement")
    r = _short(); r["exec"]["head_commit"] = "H2"
    chk("short stale head → not DONE", route_rev(r, _trk(r))["kind"] != "DONE")
    # 기록 없는 짧은 경로 거부(누가·언제·추천안·lane 증거)
    for nm, mut in [("no by", lambda r: r["lane"].pop("by")), ("no at", lambda r: r["lane"].pop("at")),
                    ("no recommended", lambda r: r["lane"].pop("recommended")),
                    ("no lane evidence", lambda r: r.__setitem__("evidence", [e for e in r["evidence"] if e["kind"] != "lane"]))]:
        r = _short(); mut(r)
        chk(f"short {nm} → I-L", any("I-L" in e for e in validate(_st([_trk(r, status="parked")]))))
        chk(f"short {nm} → not complete(fail-closed 전체)", completion_predicate(r, _trk(r)) is False
            and route_rev(r, _trk(r))["kind"] != "DONE")
    r = _short(); r["lane"]["path"] = "fast"
    chk("lane path 스키마 밖 → I-L", any("I-L" in e for e in validate(_st([_trk(r, status="parked")]))))
    r = _short(); r["lane"] = "short"
    chk("lane 문자열 → I1-type", any("I1-type" in e for e in validate(_st([_trk(r, status="parked")]))))
    chk("lane 문자열 → not complete", completion_predicate(r, _trk(r)) is False)
    # 전체→짧은 은 P3 이후 금지(흔적이 status 가 아니라 증거·사이클에만 남아도)
    for nm, mut in [("P3 wip", lambda r: r["phases"].__setitem__("P3", {"status": "wip", "round": 1})),
                    ("P3 review 증거", lambda r: r["evidence"].append(
                        {"kind": "review", "phase": "P3", "verifier_count": 3, "verdict": "UNSOUND", "head_commit": "H"})),
                    ("P5 cycle", lambda r: r["cycles"].append({"n": 1, "phase": "P5", "found": 1})),
                    ("counts", lambda r: r.__setitem__("counts", {"open_gaps": 0, "needs_sim": 0}))]:
        r = _short(); mut(r)
        chk(f"short + {nm} → I-L2", any("I-L2" in e for e in validate(_st([_trk(r, status="parked")]))))
    # 짧은 → 전체 되돌리면 P3 부터 다시
    r = _short(); r["lane"] = {"path": "full", "by": "u", "at": "d2", "reason": "범위 커짐", "from": "short"}
    r["evidence"].append({"kind": "lane", "path": "full", "actor": "u", "at": "d2", "reason": "범위 커짐", "from": "short"})
    chk("short→full → visual-verify", route_rev(r, _trk(r))["skill"] == "visual-verify")
    chk("short→full → valid", validate(_st([_trk(r)])) == [])
    chk("short→full done → I-C", any("I-C" in e for e in validate(_st([_trk(r, status="done")]))))
    chk("short render 표시", "생략(경로)" in render(_st([_trk(_short())])))
    chk("lane absent render 무표시", "생략(경로)" not in render(_st([_trk(_rev())])))
    # I-L3 새 리비전(표지)은 경로 기록 없이 승인 불가 · 기존 리비전(표지 없음)은 불변
    r = _rev(); r["lane_required"] = True
    chk("표지+승인+경로 없음 → I-L3", any("I-L3" in e for e in validate(_st([_trk(r, status="parked")]))))
    r = _rev(); r["approved"]["ui"] = False; r["phases"]["P2"]["ui"]["status"] = "unknown"; r["lane_required"] = True
    r["phases"]["P1"]["ui"]["status"] = "unknown"
    for p_ in LANE_OMITTED:
        r["phases"][p_] = {"status": "unknown"}
    r["evidence"] = [e for e in r["evidence"] if e["kind"] in ("approval",) and e["scope"] == "logic"]
    r["counts"] = {"open_gaps": None, "needs_sim": None}; r["phases"]["P2"]["logic"]["status"] = "unknown"
    chk("표지+logic 승인만+경로 없음 → I-L3", any("I-L3" in e for e in validate(_st([_trk(r, status="parked")]))))
    r = _rev(); r["lane_required"] = True
    r["lane"] = {"path": "full", "by": "u", "at": "d", "recommended": "full"}
    r["evidence"].insert(0, {"kind": "lane", "path": "full", "actor": "u", "at": "d", "recommended": "full"})
    chk("표지+전체 기록 → valid·DONE", validate(_st([_trk(r)])) == [] and route_rev(r, _trk(r))["kind"] == "DONE")
    chk("표지 없음+경로 없음 승인 → I-L3 아님(기존 불변)", not any("I-L3" in e for e in validate(_st([_trk(_rev())]))))
    r = _rev(); r["lane_required"] = "yes"
    chk("lane_required 문자열 → I1-type", any("I1-type" in e for e in validate(_st([_trk(r, status="parked")]))))
    r = _rev(); r["approved"] = {"logic": False, "ui": False}; r["evidence"] = []; r["lane_required"] = True
    for p_ in ("P2",):
        r["phases"][p_] = {"logic": {"status": "unknown"}, "ui": {"status": "unknown"}}
    for p_ in LANE_OMITTED:
        r["phases"][p_] = {"status": "unknown"}
    r["counts"] = {"open_gaps": None, "needs_sim": None}
    rr = route_rev(r, _trk(r))
    chk("표지+P1 끝+경로 없음 → 승인 대기 STOP(경로 답)", rr["kind"] == "STOP" and "진행 경로" in rr["reason"])
    # I-L4 전체→짧은 은 P2 시작 전까지만(짧은 경로 선택 증거가 P2 gate 뒤면 거부)
    r = _short(); le = r["evidence"].pop(0); r["evidence"].append(le)
    chk("short 선택이 P2 gate 뒤 → I-L4", any("I-L4" in e for e in validate(_st([_trk(r, status="parked")]))))
    chk("short 선택이 P2 gate 앞 → I-L4 없음", not any("I-L4" in e for e in validate(_st([_trk(_short(), status="parked")]))))

    # ── 리뷰 정족수 — 격리 검증자 수만 센다. Codex 표는 옛 기록(표지 없음)에서만 정족수 ──
    def _p4_review(**fields):
        r = _rev()
        r["evidence"] = [e for e in r["evidence"] if not (e["kind"] == "review" and e["phase"] == "P4")]
        r["evidence"].append({"kind": "review", "phase": "P4", "verdict": "SOUND", "head_commit": "H", **fields})
        return r
    r = _p4_review(codex=True, quorum_rev=REVIEW_QUORUM_REV)
    chk("새 Codex 단독 리뷰 → 정족수 미달(완료 아님)", completion_predicate(r, _trk(r)) is False)
    chk("  route 가 P4 로 되돌린다", route_rev(r, _trk(r))["skill"] == "feature-runtime-qa")
    chk("  validate 가 그 리뷰를 거부한다",
        any("I-EV" in e and "verifier_count≥" in e for e in validate(_st([_trk(r, status="parked")]))))
    r = _p4_review(codex=True, verifier_count=2, quorum_rev=REVIEW_QUORUM_REV)
    chk("새 리뷰 격리 2 + Codex → 정족수 미달", completion_predicate(r, _trk(r)) is False)
    r = _p4_review(codex=True, verifier_count=3, quorum_rev=REVIEW_QUORUM_REV)
    chk("새 리뷰 격리 3 + Codex 기록 → 정족수(Codex 기록은 막지 않는다)",
        completion_predicate(r, _trk(r)) is True and validate(_st([_trk(r)])) == [])
    r = _p4_review(codex=True)
    chk("옛 Codex 단독 리뷰(표지 없음) → 예전처럼 정족수, 원장 그대로 validate 통과",
        completion_predicate(r, _trk(r)) is True and validate(_st([_trk(r)])) == [])
    r = _p4_review(codex=True, verifier_count=1)
    chk("옛 리뷰 격리 1 + Codex → 예전처럼 정족수", completion_predicate(r, _trk(r)) is True)
    r = _p4_review(verifier_count=3, quorum_rev="1")
    chk("quorum_rev 문자열 → I-EV", any("I-EV" in e and "quorum_rev" in e for e in validate(_st([_trk(r, status="parked")]))))
    # 실제 원장의 옛 리뷰가 예전 판정 그대로인가 — «다시 쓰지 않는다» 계약을 실제 기록에 대고 본다
    try:
        real = load_state() if STATE_PATH.exists() else None   # 원장이 아직 없는 프로젝트는 이 대조를 건너뛴다
    except (OSError, ValueError):
        real = None
    if isinstance(real, dict):
        legacy = [(e, rv) for t in (real.get("tracks") or []) if isinstance(t, dict)
                  for rv in _dicts(t.get("revisions")) for e in _evlist(rv)
                  if isinstance(e, dict) and e.get("kind") == "review" and "quorum_rev" not in e]
        old_rule = [e.get("verdict") == "SOUND" and (e.get("codex") is True or _isolated_quorum(e, rv)) for e, rv in legacy]
        chk(f"실제 원장의 옛 리뷰 {len(legacy)}건이 예전 정족수 판정 그대로다",
            [_review_ok(e, rv) for e, rv in legacy] == old_rule)
        # 리비전별 정족수를 들이기 전 원장 — review_min 이 붙은 리비전 밖의 리뷰는 전부 기본 정족수로 읽힌다
        plain = [(e, rv) for t in (real.get("tracks") or []) if isinstance(t, dict)
                 for rv in _dicts(t.get("revisions")) if "review_min" not in rv and not policy_on(rv) for e in _evlist(rv)
                 if isinstance(e, dict) and e.get("kind") == "review"]
        # 검증 정책 리비전은 기록이 없으면 POLICY_REVIEW_MIN 이다 — 옛 리비전의 판정과 섞지 않는다
        pol = [rv for t in (real.get("tracks") or []) if isinstance(t, dict) for rv in _dicts(t.get("revisions")) if policy_on(rv)]
        chk(f"실제 원장의 검증 정책 리비전 {len(pol)}건은 set-review-min 기록이 없으면 정족수 {POLICY_REVIEW_MIN} 이다",
            all(review_min_of(rv) == (rv["review_min"] if "review_min" in rv and not review_min_problems(rv)
                                      else REVIEW_MIN if review_min_problems(rv) else POLICY_REVIEW_MIN) for rv in pol))
        chk(f"실제 원장에서 review_min 없는 리비전의 리뷰 {len(plain)}건은 기본 정족수({REVIEW_MIN})로 판정된다",
            all(review_min_of(rv) == REVIEW_MIN for _, rv in plain)
            and [_isolated_quorum(e, rv) for e, rv in plain]
            == [isinstance(e.get("verifier_count"), int) and not isinstance(e.get("verifier_count"), bool)
                and e["verifier_count"] >= REVIEW_MIN for e, _ in plain])

    # ── 리비전별 리뷰 정족수(«라운드마다 검증자 2명») ──
    def _rm(r_, n=2, **meta):
        r_["review_min"] = n
        r_["review_min_set"] = {"by": "개발자", "at": "2026-10-30", "reason": "결정 페이지 답", **meta}
        return r_

    def _vc_all(r_, vc, quorum=True):                       # 리뷰 셋 모두 검증자 vc 명 · 새 표지
        for e in r_["evidence"]:
            if e.get("kind") == "review":
                e["verifier_count"] = vc
                if quorum:
                    e["quorum_rev"] = REVIEW_QUORUM_REV
        return r_
    r = _rm(_vc_all(_rev(), 2))
    chk("정족수 2 리비전: 검증자 2명 리뷰가 정족수로 인정된다(완료 · validate OK)",
        review_min_of(r) == 2 and has_review(r, "P4") and completion_predicate(r, _trk(r)) is True
        and validate(_st([_trk(r)])) == [])
    r = _vc_all(_rev(), 2)
    chk("필드 없는 리비전: 검증자 2명 리뷰는 여전히 정족수 미달(완료 아님 · I-EV)",
        review_min_of(r) == REVIEW_MIN and completion_predicate(r, _trk(r)) is False
        and any("I-EV" in e and f"≥{REVIEW_MIN}" in e for e in validate(_st([_trk(r, status="parked")]))))
    r = _rm(_vc_all(_rev(), 1))
    chk("정족수 2 리비전: 검증자 1명 리뷰는 정족수 미달(완료 아님 · I-EV)",
        completion_predicate(r, _trk(r)) is False
        and any("I-EV" in e and "≥2" in e for e in validate(_st([_trk(r, status="parked")]))))
    r = _rm(_vc_all(_rev(), 3))
    chk("정족수 2 리비전: 검증자 3명 리뷰도 그대로 인정된다", completion_predicate(r, _trk(r)) is True)
    for why_, mut in (("1", lambda x: x.__setitem__("review_min", 1)),
                      ("4(기본보다 큼)", lambda x: x.__setitem__("review_min", REVIEW_MIN + 1)),
                      ("문자열 '2'", lambda x: x.__setitem__("review_min", "2")),
                      ("bool", lambda x: x.__setitem__("review_min", True)),
                      ("기록 없음", lambda x: x.pop("review_min_set")),
                      ("by 없음", lambda x: x["review_min_set"].pop("by")),
                      ("at 공백", lambda x: x["review_min_set"].__setitem__("at", " ")),
                      ("reason 없음", lambda x: x["review_min_set"].pop("reason")),
                      ("page 빈 문자열", lambda x: x["review_min_set"].__setitem__("page", "")),
                      ("기록만 있고 값 없음", lambda x: x.pop("review_min"))):
        r = _rm(_vc_all(_rev(), 2))
        mut(r)
        chk(f"review_min {why_} → I-RM · 기본 정족수로 읽어 2명 리뷰로는 완료 아님",
            any("I-RM" in e for e in validate(_st([_trk(r, status="parked")])))
            and review_min_of(r) == REVIEW_MIN and completion_predicate(r, _trk(r)) is False)
    r = _rm(_rev(), page="https://claude.ai/code/artifact/x")
    chk("review_min 온전한 기록(page 포함) → I-RM 없음", not any("I-RM" in e for e in validate(_st([_trk(r)]))))
    # P3 이어받기도 그 리비전의 정족수를 쓴다
    r = _rm(_vc_all(_rev(), 2))
    chk("정족수 2 리비전: 2명 P3 리뷰를 이어받을 수 있다", p3_carry_problem(r, _trk(r), "H", "H2", []) is None)
    r = _vc_all(_rev(), 2)
    chk("필드 없는 리비전: 2명 P3 리뷰는 이어받지 않는다", p3_carry_problem(r, _trk(r), "H", "H2", []) is not None)

    # ── 사이클 측정 필드(I-CY) — 시각(at)이 있는 사이클(이 변경 뒤)만 요건을 받는다 ──
    def _cy(**over):
        cy = {"n": 1, "phase": "P4", "found": 3, "resolved": 1, "remaining": 2, "high": 1, "medium": 1,
              "low": 1, "at": "2026-10-02T10:00:00+0900", "note": "r1"}
        for k, v in over.items():
            if v is None:
                cy.pop(k, None)
            else:
                cy[k] = v
        return cy
    r = _rev(); r["cycles"] = [_cy()]
    chk("new cycle → valid", validate(_st([_trk(r)])) == [])
    r = _rev(); r["cycles"] = [{"n": 1, "phase": "P3", "found": 8, "resolved": 5, "remaining": 3, "note": "옛"}]
    chk("old cycle(no at·severity) → valid(옛 레코드는 그대로)", validate(_st([_trk(r)])) == [])
    for nm, over in [("no high", {"high": None}), ("no low", {"low": None}), ("neg low", {"low": -1}),
                     ("bool medium", {"medium": True}), ("found≠합", {"found": 5}), ("found 없음", {"found": None}),
                     ("bad at", {"at": "어제"}), ("bad phase", {"phase": "P9"})]:
        r = _rev(); r["cycles"] = [_cy(**over)]
        chk(f"new cycle {nm} → I-CY", any("I-CY" in e for e in validate(_st([_trk(r, status="parked")]))))
    r = _rev(); r["cycles"] = 5
    chk("cycles non-list → I1-type", any("I1-type" in e and "cycles" in e for e in validate(_st([_trk(r, status="parked")]))))
    r = _rev(); r["metrics_rev"] = CYCLE_METRICS_REV
    r["cycles"] = [{"n": 1, "phase": "P3", "found": 1, "resolved": 1, "remaining": 0, "note": "옛 형식"}]
    chk("표지 있는 리비전의 옛 형식 사이클 → I-CY", any("I-CY" in e and "표지 있는 리비전" in e
                                                  for e in validate(_st([_trk(r, status="parked")]))))
    r = _rev(); r["metrics_rev"] = CYCLE_METRICS_REV; r["cycles"] = [_cy()]
    chk("표지 있는 리비전의 새 형식 사이클 → valid", validate(_st([_trk(r)])) == [])
    r = _rev(); r["metrics_rev"] = "1"
    chk("리비전 metrics_rev 문자열 → I1-type", any("I1-type" in e and "metrics_rev" in e
                                                for e in validate(_st([_trk(r, status="parked")]))))
    # 지표 — 계획서 §8 정의(통과한 단계 중 사이클이 3을 넘은 것 · 구조화된 심각도 비율)
    r = _rev(); r["cycles"] = [_cy(n=i) for i in (1, 2, 3, 4)] + [
        {"n": 5, "phase": "P3", "found": 1, "resolved": 1, "remaining": 0, "note": "옛"}]
    m = dlp_metrics(_st([_trk(r)]))
    chk("metrics cycles", m["cycles"] == 5 and m["cycles_with_at"] == 4 and m["cycles_with_severity"] == 4)
    chk("metrics unrecorded ratio", m["cycles_severity_unrecorded_ratio"] == 0.2)
    chk("metrics severity totals", m["cycle_severity_totals"] == {"high": 4, "medium": 4, "low": 4})
    chk("metrics >3 cycles passed", m["phases_passed_after_more_than_3_cycles"] == 1
        and m["phases_passed_after_more_than_3_cycles_list"] == ["t/x@v1:P4=4"])
    chk("metrics gate/blocks", m["gate_evidence"] == 1 and m["blocks"] == 0)
    r = _rev(); r["cycles"] = [_cy(n=i, phase="P5") for i in (1, 2, 3)]
    chk("metrics: 사이클 3개로 통과한 단계는 안 센다(3을 넘어야)",
        dlp_metrics(_st([_trk(r)]))["phases_passed_after_more_than_3_cycles"] == 0)
    r = _rev(); r["phases"]["P4"] = {"status": "wip", "round": 4}; r["cycles"] = [_cy(n=i) for i in (1, 2, 3, 4)]
    m = dlp_metrics(_st([_trk(r, status="parked")]))
    chk("metrics: 미통과 단계는 >3 사이클로 안 센다", m["phases_passed_after_more_than_3_cycles"] == 0)
    chk("metrics: P4 미완 round>3 목록", m["p4_unfinished_round_over_3"] == ["t/x@v1:P4=4(parked)"])
    r = _rev(); r["phases"]["P5"]["round"] = 4
    chk("metrics: round 필드 >3 통과", dlp_metrics(_st([_trk(r)]))["phases_passed_with_round_over_3_list"] == ["t/x@v1:P5=4"])

    # ── P3 이어받기 · 검증-수정 반복 · 근본 원인(LOOP_LIMIT·NON_RENDER_PATTERNS 주석) ──────────
    # 화면과 무관한 경로(허용 목록) 판정 — 목록 밖은 전부 화면 쪽이다(애매하면 화면)
    chk("화면 판정: 기능 ui 는 화면 쪽", render_paths_hit(["lib/feature/beta/ui/beta_page.dart"]) == ["lib/feature/beta/ui/beta_page.dart"])
    chk("화면 판정: 기능 로직·DI·시험·문서·하네스는 화면과 무관",
        render_paths_hit(["lib/feature/beta/cubit/beta_cubit.dart", "lib/feature/beta/repository/r.dart",
                          "lib/feature/beta/provider/p.dart", "lib/feature/beta/model/m.g.dart", "lib/feature/beta/beta_module.dart",
                          "test/feature/beta/ui/x_test.dart", "docs/a.md", "scripts/dlp.py", ".claude/skills/a/SKILL.md",
                          "README.md"]) == [])
    for pth in ("assets/i18n/ko.json", "lib/design_system/x.dart", "lib/core/qa/qa_region.dart", "lib/app/router/r.dart",
                "lib/feature/beta/beta_routes.dart", "pubspec.yaml", "pubspec.lock", "ios/Runner/Info.plist", "lib/main.dart",
                "lib/feature/alpha/alpha_sheet_host.dart", "lib/core/widgets/catalog/theme_tokens.dart",
                "lib/core/media/anim_asset.dart", "lib/core/l10n/locale_binder.dart", "config/dev.json",
                "docs/impl/settings/beta.rois.json", "lib/feature/x/ui/한글_page.dart",
                "assets/home/images/README.md"):
        chk(f"화면 판정: {pth} 는 화면 쪽", render_paths_hit([pth]) == [pth])
    r = _rev(); t = _trk(r)
    chk("이어받기: 로직만 바뀌면 허용", p3_carry_problem(r, t, "H", "H2", ["lib/feature/x/cubit/c.dart"]) is None)
    why = p3_carry_problem(r, t, "H", "H2", ["lib/feature/x/cubit/c.dart", "lib/feature/x/ui/p.dart"]) or ""
    chk("이어받기: 화면 쪽 파일이 하나라도 있으면 거부하고 그 파일을 알린다", "lib/feature/x/ui/p.dart" in why)
    chk("이어받기: git 실패면 거부", p3_carry_problem(r, t, "H", "H2", None) is not None)
    chk("이어받기: 너무 넓으면 거부",
        p3_carry_problem(r, t, "H", "H2", [f"test/x{i}_test.dart" for i in range(CARRY_MAX_PATHS + 1)]) is not None)
    chk("이어받기: 같은 head 면 거부", p3_carry_problem(r, t, "H", "H", []) is not None)
    chk("이어받기: 앞 게이트가 없으면 거부(첫 게이트)", "첫 게이트" in (p3_carry_problem(r, t, None, "H2", []) or ""))
    r2 = _rev(); r2["phases"]["P3"]["status"] = "wip"
    chk("이어받기: P3 미완이면 거부", p3_carry_problem(r2, _trk(r2), "H", "H2", []) is not None)
    r2 = _rev()
    for e in r2["evidence"]:
        if e.get("kind") == "review" and e.get("phase") == "P3":
            e["head_commit"] = "OLD"
    chk("이어받기: 최신 P3 리뷰가 앞 head 에 안 묶였으면 거부", p3_carry_problem(r2, _trk(r2), "H", "H2", []) is not None)
    r2 = _rev()
    for e in r2["evidence"]:
        if e.get("kind") == "review" and e.get("phase") == "P3":
            e.update(verifier_count=0, codex=True)          # 표지 없는 옛 Codex 정족수 리뷰
    chk("이어받기: 옛 Codex 정족수 리뷰는 이어받지 않는다",
        has_review(r2, "P3") and p3_carry_problem(r2, _trk(r2), "H", "H2", []) is not None)

    def _carry_rev(paths, src_head="H", vc=3, **over):
        r_ = _rev(); r_["exec"]["head_commit"] = "H2"
        carried = {"kind": "review", "phase": "P3", "verifier_count": vc, "verdict": "SOUND", "head_commit": "H2",
                   "carried_from": src_head, "carry_paths": paths, "carried_at": "2026-10-13T00:00:00+0900", "quorum_rev": 1}
        carried.update(over)
        r_["evidence"] += [{"kind": "gate", "phase": "P2", "result": "GREEN", "head_commit": "H2"}, carried,
                           {"kind": "review", "phase": "P4", "verifier_count": 3, "verdict": "SOUND", "head_commit": "H2"},
                           {"kind": "review", "phase": "P5", "verifier_count": 3, "verdict": "SOUND", "head_commit": "H2"}]
        return r_
    r = _carry_rev(["lib/feature/x/cubit/c.dart"])
    chk("이어받은 증거: validate OK · 새 head 에서 DONE",
        validate(_st([_trk(r)])) == [] and route_rev(r, _trk(r))["kind"] == "DONE")
    for why_, rr in (("화면 쪽 파일", _carry_rev(["lib/feature/x/ui/p.dart"])),
                     ("출처 리뷰 없음", _carry_rev(["lib/feature/x/cubit/c.dart"], src_head="NOPE")),
                     ("검증자 수 다름", _carry_rev(["lib/feature/x/cubit/c.dart"], vc=4)),
                     ("정족수 미달", _carry_rev(["lib/feature/x/cubit/c.dart"], vc=2)),
                     ("P3 가 아닌 단계", _carry_rev(["lib/feature/x/cubit/c.dart"], phase="P4")),
                     ("carry_paths 형식", _carry_rev("lib/feature/x/cubit/c.dart")),
                     ("carry_paths 개수 초과", _carry_rev([f"test/x{i}_test.dart" for i in range(CARRY_MAX_PATHS + 1)]))):
        chk(f"이어받은 증거: {why_} → I-CARRY", any("I-CARRY" in e for e in validate(_st([_trk(rr, status="parked")]))))
    r = _rm(_vc_all(_carry_rev(["lib/feature/x/cubit/c.dart"], vc=2), 2))
    chk("정족수 2 리비전: 2명 출처를 이어받은 증거 validate OK · 새 head 에서 DONE",
        validate(_st([_trk(r)])) == [] and route_rev(r, _trk(r))["kind"] == "DONE")
    r.pop("review_min"); r.pop("review_min_set")
    chk("필드 없는 리비전: 같은 2명 이어받기 → I-CARRY", any("I-CARRY" in e for e in validate(_st([_trk(r, status="parked")]))))
    # 검증-수정 반복 브레이크
    r = _rev(); r["loops"] = {"verify": 4, "acked": 0}; r["phases"]["P5"]["status"] = "wip"
    res = route_rev(r, _trk(r))
    chk("반복 4회·미완 → STOP", res["kind"] == "STOP" and "검증-수정 반복" in res["reason"])
    r["evidence"].append({"kind": "gate", "phase": "P2", "result": "RED", "head_commit": "H9"})
    chk("반복 4회·최신 게이트 RED 여도 STOP(브레이크가 먼저)", route_rev(r, _trk(r))["kind"] == "STOP")
    r = _rev(); r["loops"] = {"verify": 4, "acked": 1}; r["phases"]["P5"]["status"] = "wip"
    chk("사람 확인 뒤 3회 → STOP 아님", route_rev(r, _trk(r))["kind"] != "STOP")
    r["loops"]["verify"] = 5
    chk("사람 확인 뒤 4회 → 다시 STOP", route_rev(r, _trk(r))["kind"] == "STOP")
    r = _rev(); r["loops"] = {"verify": 5, "acked": 0}
    chk("반복이 넘어도 완료면 DONE", route_rev(r, _trk(r))["kind"] == "DONE")
    for bad in ({"verify": 1, "acked": 2}, {"verify": True}, {"verify": -1}):
        r = _rev(); r["loops"] = bad
        chk(f"반복 기록 {bad} → I-LOOP", any("I-LOOP" in e for e in validate(_st([_trk(r, status="parked")]))))
    chk("검증 시작 판정: 통과한 단계가 있으면 참", verification_started(_rev(), "X") is True)
    r = _rev()
    for p in ("P3", "P4", "P5", "P6"):
        r["phases"][p] = {"status": "unknown"}
    r["phases"]["P4"]["status"] = "wip"                     # 옛 head 에서 남은 wip 은 검증 시작으로 치지 않는다
    r["evidence"] = [e for e in r["evidence"] if e.get("kind") != "review"]
    chk("검증 시작 판정: 남은 wip 만 있으면 거짓", verification_started(r, "H") is False)
    r["evidence"].append({"kind": "review", "phase": "P5", "verifier_count": 3, "verdict": "SOUND", "head_commit": "H"})
    chk("검증 시작 판정: 그 head 의 리뷰가 있으면 참", verification_started(r, "H") is True)
    r["evidence"][-1]["carried_from"] = "OLD"
    r["phases"]["P3"]["status"] = "pass"
    r["evidence"].append({"kind": "review", "phase": "P3", "verifier_count": 3, "verdict": "SOUND", "head_commit": "H",
                          "carried_from": "OLD"})
    chk("검증 시작 판정: 이어받은 리뷰와 그 P3 통과만 있으면 거짓", verification_started(r, "H") is False)
    # P5 먼저 — 이 head 에서 GAP 을 확정했으면 P3·P4 전이라도 갭 수정
    r = _rev(); r["counts"] = {"open_gaps": 2, "needs_sim": 0}
    for p in ("P3", "P4", "P5", "P6"):
        r["phases"][p] = {"status": "unknown"}
    chk("P5 먼저: 확정 GAP 이 있으면 P3·P4 전이라도 갭 수정", route_rev(r, _trk(r))["skill"] == "feature-gap-fix")
    r["counts"] = {"open_gaps": None, "needs_sim": None}
    chk("P5 먼저: counts 가 비면 평소대로 P3", route_rev(r, _trk(r))["skill"] == "visual-verify")
    r["counts"] = {"open_gaps": 0, "needs_sim": 2}
    chk("P5 먼저: NEEDS_SIM 만 있으면 기기 검증(P3)이 먼저다", route_rev(r, _trk(r))["skill"] == "visual-verify")
    r = _rev(); r["counts"] = {"open_gaps": 2, "needs_sim": 0}; r["phases"]["P5"] = {"status": "wip", "round": 1}
    r["phases"]["P6"] = {"status": "unknown"}
    chk("P5 먼저: P3·P4 가 끝난 트랙은 예전 순서(P5 수렴 먼저)를 따른다",
        route_rev(r, _trk(r))["skill"] == "feature-scenario-audit")
    # 근본 원인 — 같은 원인 재발이면 재설계 안내, 재설계 뒤면 LOW 미룸 안내
    r = _rev(); r["counts"] = {"open_gaps": 2, "needs_sim": 0}; r["phases"]["P6"] = {"status": "unknown"}
    c1, c2 = _cyc("P5", 0, 1), _cyc("P5", 0, 2)
    c1["themes"] = ["cart-ledger"]; c2["themes"] = ["cart-ledger"]; r["cycles"] = [c1, c2]
    res = route_rev(r, _trk(r))
    chk("같은 원인 두 번째 → 재설계 안내", res["skill"] == "feature-gap-fix" and "같은 근본 원인 «cart-ledger»" in res["reason"])
    r["evidence"].append({"kind": "note", "phase": "P6", "theme": "cart-ledger", "redesign": True})
    res = route_rev(r, _trk(r))
    chk("재설계 뒤 → 미룸 안내만", "add-deferred" in res["reason"] and "같은 근본 원인" not in res["reason"])
    r["evidence"].pop()
    c3 = _cyc("P5", 0, 3); c3["themes"] = ["other"]
    r["cycles"] = [c1, c2, c3]
    chk("원인 A,A,B → 마지막이 B 면 재설계 안내 없음", "같은 근본 원인" not in route_rev(r, _trk(r))["reason"])
    c4 = _cyc("P5", 0, 4); c4["themes"] = ["cart-ledger"]
    r["cycles"] = [c1, c3, c4]
    chk("원인 A,B,A → 재설계 안내", "같은 근본 원인 «cart-ledger»" in route_rev(r, _trk(r))["reason"])
    cp3, cp5 = _cyc("P3", 0, 5), _cyc("P5", 0, 6)
    cp3["themes"] = ["x"]; cp5["themes"] = ["x"]; r["cycles"] = [cp3, cp5]
    chk("다른 단계 사이클의 원인 이름은 세지 않는다", "같은 근본 원인" not in route_rev(r, _trk(r))["reason"])
    for bad_th in ([""], ["a|b"], ["줄\n바꿈"]):
        r = _rev(); c1 = _cyc("P5", 0, 1); c1["themes"] = bad_th; r["cycles"] = [c1]
        chk(f"원인 이름 {bad_th!r} → I-TH", any("I-TH" in e for e in validate(_st([_trk(r, status="parked")]))))
    r = _rev(); r["evidence"].append({"kind": "note", "phase": "P5", "theme": "x", "redesign": True})
    chk("P6 밖의 재설계 증거 → I-TH", any("I-TH" in e for e in validate(_st([_trk(r, status="parked")]))))
    r = _rev(); r["loops"] = {"verify": 2, "acked": 0}
    m = dlp_metrics(_st([_trk(r)]))
    chk("metrics: 검증-수정 반복", m["verify_loops"] == 2 and m["verify_loops_list"] == ["t/x@v1=2"])

    _selftest_policy(chk)   # 검증 정책 리비전 — 라운드 · STOP · 원인 분석 · 마무리 정리 · 옛 리비전 불변
    fails += clitest()   # 실제 CLI 경로 P1→DONE + 새 head 수렴 메타 폐기

    if fails:
        print("SELFTEST FAIL:")
        for f in fails:
            print("  -", f)
        return 1
    print("SELFTEST OK (function 40+ cases + CLI e2e P1→DONE)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
