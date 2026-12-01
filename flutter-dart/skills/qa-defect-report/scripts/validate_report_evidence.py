#!/usr/bin/env python3
"""QA 결함 보고서 증거 무결성 게이트 — 보고서를 사람에게 내기 전 반드시 통과.

  여기 있는 검사는 전부 "그럴듯한 보고서인데 근거가 없다"를 기계로 막으려는 것이다.
  가장 위험한 실패는 **아무것도 검사하지 않았는데 초록**이다(선례: chat-screen-report 는
  없는 폴더를 줘도 '캡처 0건 전부 인용됨'으로 통과했다). 그래서 0건은 통과가 아니다.

    python3 validate_report_evidence.py --case <case-id> [--cases <cases.json>] [--report <REPORT.md>]
                                        [--json out.json] [--allow R0x] [--selftest]

  통과하면 케이스 handoff 디렉터리에 **영수증**(.report-receipt.json)을 남긴다.
  `qa_case.py set-phase <id> B6 pass` 는 그 영수증(보고서 sha 일치 + ok)이 없으면 거부한다 —
  게이트를 안 돌리고 B6 를 통과시키는 길을 막는다.

  상태:  PASS 검사가 실제로 돌았고 통과 / WARN 기계가 판정 못 함(초록 아님) /
        SKIP 검사를 못 돌림(필수면 FAIL 취급) / FAIL 결함
  종료코드 0 = FAIL 0건 **그리고** 필수 검사가 전부 실제로 돌았음. 1 = 그 외. 2 = 입력 오류.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))

IMG_RE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)")
FILE_LINE_RE = re.compile(r"((?:[\w.-]+/)*[\w.-]+\.(?:dart|py|json|yaml|sh)):(\d+)")
REGRESSION_TAG_RE = re.compile(r"@Tags\(\s*\[[^\]]*['\"]regression['\"]")
IMG_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif")
SECRET_RE = re.compile(
    r"(?i)(bearer\s+[A-Za-z0-9._-]{20,}|eyJ[A-Za-z0-9._-]{30,}"
    r"|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
    r"|(?:api[_-]?key|secret|password|access[_-]?token)\s*[:=]\s*\S{8,})"
)
# 배율 접미사가 붙은 그림 파일 이름(`icon@2x.png`·`…-492711@3x.png`) — R11 이 이메일로 오인하지 않게 뺄 꼴.
SCALED_IMAGE_NAME_RE = re.compile(r"(?i)[A-Za-z0-9._%+-]+@\d+(?:\.\d+)?x\.(?:png|jpe?g|webp|gif)")
REQUIRED_SECTIONS = {
    "현상": ("현상", "증상", "무엇이 잘못"),
    "재현": ("재현", "repro"),
    "원인": ("원인", "why", "근본"),
    "수정": ("수정", "고친", "fix"),
    "검증": ("검증", "verify", "회귀"),
    "전후": ("전/후", "전후", "before", "수정 전"),
}
# 필수 = 안 돌면 FAIL 취급. --allow 로도 못 내린다.
REQUIRED = {"R01", "R02", "R03", "R04", "R05", "R06", "R07", "R08", "R09", "R10", "R11", "R12",
            "R13", "R14"}
NO_FIX = {"not_a_defect", "server_side", "cannot_reproduce", "wontfix"}
IMAGE_EVIDENCE = ("capture", "control_capture", "after_capture", "annotated")


# 표지 케이스(evidence_rev · findings_rev)의 «지금 수정 회차» 와 «지적 상태» 판정은 원장 도구가 정본이다.
#   여기 같은 규칙을 베끼면 두 곳이 갈라지므로 qa_case.py 의 함수를 그대로 불러 쓴다(그 파일이 없으면 표지
#   케이스의 R05·R13 은 FAIL — 판정을 못 한 것을 통과로 두지 않는다). 옛 케이스는 이 경로를 안 탄다.
_QC = []


def _qc():
    if not _QC:
        import importlib.util
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "qa-defect-loop", "scripts",
                         "qa_case.py")
        try:
            spec = importlib.util.spec_from_file_location("qa_case_for_report_gate", p)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
        except Exception:          # noqa: BLE001 — 못 읽은 사실 자체를 아래에서 FAIL 로 낸다
            m = None
        _QC.append(m)
    return _QC[0]


def _resolution_token(qc, d):
    """해소된 지적이 보고서에 «근거와 함께» 실렸는지 볼 표지 — 종류마다 근거의 한 조각."""
    res = d.get("resolved") if isinstance(d.get("resolved"), dict) else {}
    st, ref = qc.finding_status(d), str(res.get("ref") or "").strip()
    if st == "escalated":
        return ref
    if st == "fixed":
        return ref[:7] if re.fullmatch(r"[0-9a-f]{7,40}", ref) else os.path.basename(ref)
    if st == "withdrawn":
        return re.sub(r"\s+", "", str(res.get("why") or ""))[:15]
    return ""                      # promoted — HIGH 로 옮긴 것은 HIGH 절이 다룬다


class Report:
    def __init__(self):
        self.rows = []

    def add(self, cid, status, title, detail=""):
        self.rows.append({"id": cid, "status": status, "title": title, "detail": detail})


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def section_body(text, keys):
    """제목이 keys 중 하나를 포함하는 절의 본문만 잘라 온다(원인 근거를 아무 데서나 줍지 않으려고)."""
    lines = text.splitlines()
    out, grabbing, level = [], False, 0
    for l in lines:
        m = re.match(r"^(#+)\s*(.*)$", l)
        if m:
            if grabbing and len(m.group(1)) <= level:
                break
            if any(k.lower() in m.group(2).lower() for k in keys):
                grabbing, level = True, len(m.group(1))
                continue
        if grabbing:
            out.append(l)
    return "\n".join(out)


def run_checks(case, report_override=None, root=ROOT):
    handoff = os.path.join(root, case["artifacts"]["handoff"])
    report_path = report_override or os.path.join(handoff, "REPORT.md")
    rep = Report()
    no_fix = case.get("resolution") in NO_FIX

    # ---- R01 보고서 실재
    if not os.path.exists(report_path) or os.path.getsize(report_path) == 0:
        rep.add("R01", "FAIL", "보고서 파일", f"없거나 비어 있음: {report_path}")
        return rep
    text = open(report_path, encoding="utf-8").read()
    rep.add("R01", "PASS", "보고서 파일", f"{len(text)}자")
    base = os.path.dirname(report_path)

    # ---- 증거 색인 (path+sha 가 있는 것만 «있다»고 친다)
    kinds = {}
    for e in case["evidence"]:
        kinds.setdefault(e["kind"], []).append(e)

    def solid(kind):
        return [e for e in kinds.get(kind, [])
                if e.get("path") and e.get("sha256")
                and os.path.exists(os.path.join(root, e["path"]))]

    # ---- R02 필수 섹션
    heads = "\n".join(l for l in text.splitlines() if l.lstrip().startswith("#"))
    missing = [k for k, keys in REQUIRED_SECTIONS.items()
               if not any(w.lower() in heads.lower() for w in keys)]
    rep.add("R02", "FAIL" if missing else "PASS", "필수 섹션",
            f"빠짐: {missing}" if missing else "현상·재현·원인·수정·검증·전후 모두 있음")

    # ---- R03 인용 이미지 실재 (원격 URL 금지 — 무관한 외부 이미지로 머릿수를 채우지 못하게)
    refs = IMG_RE.findall(text)
    remote = [r for r in refs if r.startswith(("http://", "https://", "//"))]
    broken = [r for r in refs if r not in remote
              and not os.path.exists(os.path.normpath(os.path.join(base, r)))]
    if not refs:
        rep.add("R03", "FAIL", "인용 이미지 실재", "보고서에 이미지가 0건 — 캡처 없는 보고서는 증거가 없다")
    elif remote or broken:
        rep.add("R03", "FAIL", "인용 이미지 실재",
                f"원격 이미지 {remote} / 깨진 링크 {broken} — 증거 이미지는 handoff 안 상대경로만")
    else:
        rep.add("R03", "PASS", "인용 이미지 실재", f"{len(refs)}건 전부 실재(로컬)")

    # ---- R04 원장에 등록된 캡처가 전부 보고서에 실렸나
    #      (디렉터리 전량이 아니라 «원장 증거»만 본다 — 디버그 프레임까지 싣게 만들지 않으려고.
    #       대신 0건은 통과가 아니다.)
    #
    # ⚠️ 등록된 «캡처» 가 늘 이미지인 것은 아니다(2026-09-21 · G2). 케이스에 종류가 생기면서
    #   `change`·`asset` 의 대조군은 **디자이너가 준 시안 렌더이거나 납품 파일**(`.riv`·`.svg`)이
    #   될 수 있다 — 그런 건 `![](…)` 로 실을 수가 없다. 그렇다고 검사에서 빼면 «등록했는데
    #   보고서엔 없는 증거» 가 생기므로, **싣는 방식만** 가른다:
    #     이미지 → 인용(`![](…)`) · 그 밖 → 본문에 **경로가** 나와야 한다.
    #   판정을 케이스 `kind` 가 아니라 **확장자**로 하는 이유: 「어느 케이스가 이미지 아닌 대조군을
    #   등록할 수 있나」는 원장(`qa_case.evidence_must_be_image`)이 이미 정한다. 여기서 같은 정책을
    #   한 번 더 쓰면 둘이 갈라지고, 갈라지는 순간 한쪽은 반드시 틀린다.
    registered, artifacts = [], []
    for k in IMAGE_EVIDENCE:
        for e in solid(k):
            rel = os.path.relpath(os.path.join(root, e["path"]), base)
            (registered if rel.lower().endswith(IMG_EXT) else artifacts).append(rel)
    squeezed = re.sub(r"\s+", "", text)
    if not registered:
        rep.add("R04", "FAIL", "등록 캡처 전량 인용",
                "원장에 등록된 **이미지** 캡처가 0건 — 검사할 게 없다"
                + (f" (이미지 아닌 증거 {len(artifacts)}건은 그 자리를 대신하지 못한다)"
                   if artifacts else ""))
    else:
        norm = {os.path.normpath(r) for r in refs}
        orphan = [p for p in registered if os.path.normpath(p) not in norm]
        unnamed = [p for p in artifacts if os.path.basename(p) not in squeezed]
        bad = orphan or unnamed
        detail = f"{len(registered)}건 전부 인용됨"
        if artifacts:
            detail += f" · 이미지 아닌 증거 {len(artifacts)}건은 경로로 수록됨"
        if bad:
            detail = (f"보고서가 안 쓴 등록 캡처 {len(orphan)}건: {orphan[:5]}"
                      f" / 본문에 경로가 없는 비이미지 증거 {len(unnamed)}건: {unnamed[:5]}")
        rep.add("R04", "FAIL" if bad else "PASS", "등록 캡처 전량 인용", detail)

    # ---- R05 전/후 쌍 · R06 대조군 · R07 표시(주석)
    before, after, ctrl, annot = solid("capture"), solid("after_capture"), solid("control_capture"), solid("annotated")
    if no_fix:
        rep.add("R05", "PASS", "전/후 쌍", f"수정 없는 결말({case['resolution']}) — 쌍 요구 안 함")
        rep.add("R06", "PASS" if before else "FAIL", "대조군(정상) 캡처",
                "수정 없는 결말 — 화면 캡처만 요구" if before else "화면 캡처 0건")
    else:
        if case.get("evidence_rev") is not None:
            # 표지 케이스 — «후» 는 지금 수정 회차의 것이어야 한다(HIGH 로 되돌린 뒤의 옛 캡처는 지금 코드가 아니다).
            qc = _qc()
            if qc is None:
                rep.add("R05", "FAIL", "전/후 쌍", "표지 케이스인데 판정기(qa_case.py)를 못 읽었다 — 지금 회차를 못 가른다")
            else:
                ep = qc.fix_epoch(case)
                fresh = [e for e in after if qc.evidence_epoch(e) == ep]
                rep.add("R05", "PASS" if (before and fresh) else "FAIL", "전/후 쌍",
                        f"before {len(before)} · 지금 수정 회차({ep}) after {len(fresh)}/{len(after)}"
                        + ("" if before and fresh else
                           " — «전» ≥1 과 지금 회차의 «후» ≥1 이 있어야 한다. 지난 회차 캡처뿐이면 고친 코드로 새로 찍는다"))
        else:
            rep.add("R05", "PASS" if (before and after) else "FAIL", "전/후 쌍",
                    f"before {len(before)} · after {len(after)}"
                    + ("" if before and after else " — 둘 다 ≥1(경로·해시 있는 실파일) 이어야 한다"))
        # R06 은 표지 여부와 상관없이 같다. 표지 갈래가 R05 만 내고 R06 을 빠뜨리면 필수 검사가 안 돈 것이 되어
        #   영수증이 늘 ok:false 였다(2026-10-17 격리 검증 F1).
        rep.add("R06", "PASS" if ctrl else "FAIL", "대조군(정상) 캡처",
                f"{len(ctrl)}건" if ctrl else
                "0건 — '원래는 이렇다'를 보여줄 증거가 없다"
                " (change·asset 이면 시안 렌더·납품 파일도 대조군이 된다)")
    bad_annot = [e.get("path") for e in annot
                 if not e.get("src") or not os.path.exists(os.path.join(root, e["src"]))]
    if not annot:
        rep.add("R07", "FAIL", "표시(주석) 캡처",
                "0건 — «캡처에 문제 위젯·클릭영역·에러를 표시» 는 사용자가 명시 요구한 산출물이다")
    else:
        rep.add("R07", "FAIL" if bad_annot else "PASS", "표시(주석) 캡처",
                f"원본 없는 주석본 {bad_annot}" if bad_annot else f"{len(annot)}건, 원본 대응됨")

    # ---- R08 원장 증거 실재 + 해시 일치(사후 교체 탐지). 해시 누락 자체가 결함이다.
    #
    # ⚠️ «바뀌었다» 와 «몰래 바뀌었다» 는 다르다. 이 루프는 B5 가 새 발견을 내면 B4 로 되돌아가
    #   다시 고치고·다시 게이트를 돌리고·다시 찍게 되어 있고, 그때 `case.md` 와 회귀 테스트
    #   파일은 경로가 계약이라 같은 자리가 자란다. 그래서 «라운드가 돌면 무조건 결함» 으로 두면
    #   두 라운드 이상 돈 케이스는 구조적으로 봉인이 막힌다(2026-09-11 실측: 세 케이스 전부).
    #   대신 `qa_case.py supersede-evidence` 로 **사유와 함께 기록된 교체**만 통과시킨다 —
    #   기록이 없거나, 기록해 둔 뒤 파일이 또 바뀌었으면 그대로 결함이다.
    drift, gone, nosha, swapped = [], [], [], []
    checked = 0
    for e in case["evidence"]:
        p = e.get("path")
        if not p:
            continue
        full = os.path.join(root, p)
        if not os.path.exists(full):
            gone.append(p)
            continue
        if not e.get("sha256"):
            nosha.append(p)
            continue
        checked += 1
        cur = sha256(full)
        if e["sha256"] == cur:
            continue
        if e.get("superseded_sha256") == cur and (e.get("superseded_why") or "").strip():
            swapped.append(p)
            continue
        drift.append(p)
    if checked == 0:
        rep.add("R08", "FAIL", "원장 증거 해시", "해시가 붙은 증거가 0건 — 원장이 아무것도 결박하지 않았다")
    else:
        bad = bool(drift or gone or nosha)
        note = f"{checked - len(swapped)}건 일치" + (f" · 기록된 교체 {len(swapped)}건" if swapped else "")
        rep.add("R08", "FAIL" if bad else "PASS", "원장 증거 해시",
                f"사라짐 {gone} / 내용 바뀜 {drift} / 해시없음 {nosha}" if bad else note)

    # ---- R09 원인 절 안에 실재하는 파일:라인
    cause = section_body(text, REQUIRED_SECTIONS["원인"])
    hits = FILE_LINE_RE.findall(cause)
    unreal = [f"{f}:{n}" for f, n in hits if not os.path.exists(os.path.join(root, f))]
    if not hits:
        rep.add("R09", "FAIL", "원인 파일:라인", "원인 절에 파일:라인 근거가 없다(다른 절 것은 안 센다)")
    else:
        rep.add("R09", "FAIL" if unreal else "PASS", "원인 파일:라인",
                f"실재하지 않는 참조 {unreal}" if unreal else f"{len(hits)}건 실재")

    # ---- R10 회귀 테스트 — 문자열이 아니라 태그 구문으로 본다
    tests = [e for e in kinds.get("test", []) if e.get("path")]
    if no_fix:
        rep.add("R10", "PASS", "회귀 테스트", "수정 없는 결말 — 요구 안 함")
    elif not tests:
        rep.add("R10", "FAIL", "회귀 테스트", "경로가 붙은 test 증거 0건 — 그 경로를 잠근 테스트가 없다")
    else:
        bad = []
        for e in tests:
            full = os.path.join(root, e["path"])
            body = open(full, encoding="utf-8").read() if os.path.exists(full) else ""
            if not REGRESSION_TAG_RE.search(body):
                bad.append(e["path"])
        rep.add("R10", "FAIL" if bad else "PASS", "회귀 테스트",
                f"@Tags(['regression']) 구문 없음: {bad}" if bad else f"{len(tests)}건")

    # ---- R11 민감정보 · R12 미해소 ⛔
    #   이메일 모양 정규식은 배율 접미사가 붙은 그림 파일 이름(`…@3x.png`)도 잡는다. 그 꼴(`이름@<배율>x.<그림 확장자>`)과
    #   정확히 같은 것만 파일 이름으로 보고 민감정보에서 뺀다 — Figma 3배 내보내기 대조군을 그 이름 그대로 인용하면
    #   보고서가 늘 빨강이었다(케이스 261126-explore-journal-save-916). «이미지 확장자로 끝나면 뺀다» 로 넓게 걸면
    #   `password=….png`·`Bearer ….png` 같은 값도 빠지므로 그렇게 하지 않는다(PR #1054 격리 검증). 이메일·토큰은
    #   그대로 잡는다(selftest 양·음성).
    leaks = [m for m in SECRET_RE.findall(text) if not SCALED_IMAGE_NAME_RE.fullmatch(m)]
    rep.add("R11", "FAIL" if leaks else "PASS", "민감정보 스캔",
            f"{len(leaks)}건 의심 — 마스킹하고 다시" if leaks else "없음")
    ob = [b for b in case.get("blocks", []) if not b.get("resolved_at")]
    rep.add("R12", "FAIL" if ob else "PASS", "미해소 ⛔BLOCK",
            f"{[b['q'] for b in ob]}" if ob else "없음")

    # ---- R14 마무리 정리(검증 정책 표지 케이스 · 2026-11-02) — 남긴 항목이 본문에 실렸나
    # 정본 `.claude/agents/isolated-adversarial-verifier.md` «라운드·종료·마무리 정리» 7: 고치지 않고 남긴 항목은 보고서에
    # 넣는다. 원장 쪽 완결(항목 개수·1:1·고쳐야 하는 항목·게이트 재초록)은 qa_case 의 triage_problems 가 정본이라 그대로
    # 불러 쓰고, 여기서는 남긴(reported) 항목의 상세와 고치는 방법이 독자에게 보이는지를 본다. 고친 항목의 근거는 그 지적
    # (DEF)이 fixed 로 닫히므로 R13 이 해소 근거와 함께 본다. 표지 없는 케이스는 요구하지 않는다.
    if case.get("verify_rule") is None:
        rep.add("R14", "PASS", "마무리 정리 수록", "검증 정책 표지 없는 케이스 — 요구 안 함")
    else:
        qc = _qc()
        if qc is None or not hasattr(qc, "triage_problems"):
            rep.add("R14", "FAIL", "마무리 정리 수록", "표지 케이스인데 판정기(qa_case.py)의 마무리 정리 판정을 못 읽었다")
        else:
            flat14 = re.sub(r"\s+", "", text)
            probs = qc.triage_problems(case)
            items = qc.triage_items(case, (case.get("verify") or {}).get("rounds", 0))
            reported = [t for t in items if t.get("status") == "reported"]
            absent = [t.get("id") for t in reported
                      if any(re.sub(r"\s+", "", str(t.get(k) or ""))[:15] not in flat14 for k in ("detail", "how"))]
            bad = probs + ([f"상세·고치는 방법이 본문에 없는 남긴 항목 {absent}"] if absent else [])
            rep.add("R14", "FAIL" if bad else "PASS", "마무리 정리 수록",
                    "; ".join(bad) if bad else f"남긴 {len(reported)}건 · 고친 {len(items) - len(reported)}건 — 마무리 정리 완결")

    # ---- R13 남은 MEDIUM·LOW 가 본문에 실렸나
    # 수렴이 HIGH 기준으로 느슨해진 대가(2026-09-17). 원장 쪽 문은 qa_case 의 I-11 이 닫지만,
    # 그건 «적혀 있나» 까지다 — 보고서가 그걸 **독자에게 보여 주는가** 는 여기서 본다.
    # 둘 중 하나만 있으면 남은 결함이 원장에만 묻힌 채 케이스가 닫힌다.
    deferred = (case.get("verify") or {}).get("deferred") or []
    flat = re.sub(r"\s+", "", text)
    absent = [d for d in deferred
              if re.sub(r"\s+", "", (d.get("note") or ""))[:15] not in flat]
    if case.get("findings_rev") is not None and deferred:
        # 표지 케이스 — 열린 지적은 «남은 것» 으로, 해소된 지적은 해소 근거(새 케이스 id · 테스트/커밋 · 철회 사유)와 함께.
        qc = _qc()
        if qc is None:
            rep.add("R13", "FAIL", "남은 MEDIUM·LOW 수록", "표지 케이스인데 판정기(qa_case.py)를 못 읽었다")
            return rep
        unproven = [d for d in deferred if d not in absent and qc.finding_status(d) != "open"
                    and _resolution_token(qc, d) and re.sub(r"\s+", "", _resolution_token(qc, d)) not in flat]
        opened = sum(1 for d in deferred if qc.finding_status(d) == "open")
        bad = absent + unproven
        rep.add("R13", "FAIL" if bad else "PASS", "남은 MEDIUM·LOW 수록",
                (f"본문에 없는 지적 {len(absent)}건: {[d.get('note') for d in absent]} · 해소 근거가 본문에 없는 지적 "
                 f"{len(unproven)}건: {[(d.get('id'), qc.finding_status(d), _resolution_token(qc, d)) for d in unproven]}")
                if bad else f"열린 {opened}건 · 해소 {len(deferred) - opened}건 전부 근거와 함께 수록")
        return rep
    rep.add("R13", "FAIL" if absent else "PASS", "남은 MEDIUM·LOW 수록",
            f"{len(absent)}건이 본문에 없다: {[d.get('note') for d in absent]}"
            if absent else (f"{len(deferred)}건 전부 수록" if deferred else "남은 것 없음"))
    return rep


def finish(rep, allow, out_json=None, receipt_dir=None, report_path=None):
    for r in rep.rows:
        if r["status"] == "FAIL" and r["id"] in allow:
            if r["id"] in REQUIRED:
                r["detail"] += "  (--allow 무시 — 필수 검사는 내릴 수 없다)"
            else:
                r["status"] = "WARN"
                r["detail"] += "  (--allow 로 강등 — 사유를 보고서에 남길 것)"
    fails = [r for r in rep.rows if r["status"] == "FAIL"]
    ran = {r["id"] for r in rep.rows if r["status"] in ("PASS", "FAIL", "WARN")}
    not_run = sorted(REQUIRED - ran)
    icon = {"PASS": "✓", "FAIL": "✗", "WARN": "!", "SKIP": "-"}
    for r in rep.rows:
        print(f" {icon[r['status']]} {r['id']} {r['status']:<4} {r['title']} — {r['detail']}")
    if not_run:
        print(f" ✗ 필수 검사가 돌지 않았다: {not_run} (안 돈 검사는 초록이 아니다)")
    ok = not fails and not not_run
    print(f"[validate] {'PASS' if ok else 'FAIL'} — FAIL {len(fails)}건, 미실행 필수 {len(not_run)}건")

    if receipt_dir:
        os.makedirs(receipt_dir, exist_ok=True)
        with open(os.path.join(receipt_dir, ".report-receipt.json"), "w", encoding="utf-8") as fh:
            json.dump({"ok": ok, "report_sha256": sha256(report_path) if report_path
                       and os.path.exists(report_path) else None,
                       "fails": [r["id"] for r in fails], "rows": rep.rows},
                      fh, ensure_ascii=False, indent=2)
    if out_json:
        json.dump({"rows": rep.rows, "ok": ok}, open(out_json, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
    return ok


def load_case(cases_path, case_id):
    if not os.path.exists(cases_path):
        print(f"[validate] 입력 오류: cases.json 없음 — {cases_path}", file=sys.stderr)
        sys.exit(2)
    for c in json.load(open(cases_path, encoding="utf-8")).get("cases", []):
        if c["id"] == case_id:
            return c
    print(f"[validate] 입력 오류: 케이스 없음 — {case_id}", file=sys.stderr)
    sys.exit(2)


# ---------------------------------------------------------------- selftest
SELFTEST_REPORT = """# 셀프테스트 — 현상
## 한눈에
## 1. 현상
![전](01_defect_annot.png) ![대조](02_control.png) ![원본](01_defect.png)
## 2. 재현
마이페이지 약관목록 항목을 탭한다
## 3. 원인
`docs/renew-guide/qa-cases/README.md:1` 이 아니라 실제 소스를 가리켜야 한다 → tool/x.py:1
## 4. 수정
## 5. 수정 전/후
![후](11_after.png)
## 6. 검증
"""


def _fixture(root):
    h = os.path.join(root, "hf")
    os.makedirs(os.path.join(h, "t"), exist_ok=True)
    os.makedirs(os.path.join(root, "tool"), exist_ok=True)
    open(os.path.join(root, "tool", "x.py"), "w").write("# 원인이 가리키는 실제 파일\n")
    for n in ("01_defect.png", "02_control.png", "11_after.png", "01_defect_annot.png"):
        with open(os.path.join(h, n), "wb") as fh:
            fh.write(b"\x89PNG\r\n\x1a\n" + n.encode() * 300)
    with open(os.path.join(h, "t", "x_test.dart"), "w", encoding="utf-8") as fh:
        fh.write("@Tags(['regression'])\nvoid main(){}\n")
    with open(os.path.join(h, "REPORT.md"), "w", encoding="utf-8") as fh:
        fh.write(SELFTEST_REPORT)

    def e(kind, rel, **kw):
        p = os.path.join("hf", rel)
        return dict(kind=kind, at="x", note="n", path=p, sha256=sha256(os.path.join(root, p)), **kw)

    return {
        "id": "_fx", "artifacts": {"handoff": "hf"}, "blocks": [], "resolution": "fixed",
        "repro": {"recipe": "마이페이지 약관목록 항목을 탭한다"},
        "evidence": [
            e("capture", "01_defect.png"), e("control_capture", "02_control.png"),
            e("after_capture", "11_after.png"),
            e("annotated", "01_defect_annot.png", src="hf/01_defect.png"),
            e("test", "t/x_test.dart"),
        ],
    }


def selftest():
    import shutil
    import tempfile
    fails = []
    emitted = set()   # run_checks 가 실제로 낸 검사 id 전부
    mutated = set()   # 뮤테이션으로 «빨개지는지» 확인한 검사 id

    def expect(name, case, root, cid, want):
        rows = {r["id"]: r["status"] for r in run_checks(case, root=root).rows}
        emitted.update(rows)
        if want == "FAIL":
            mutated.add(cid)
        got = rows.get(cid, "MISSING")
        if got != want:
            fails.append(f"{name}: {cid} 가 {want} 여야 하는데 {got}")
        # 픽스처마다 «필수 검사가 전부 돌았다» — 합집합만 보면 한 갈래(예: 표지 케이스)에서 빠진 검사가 다른 픽스처에
        #   가려 영수증이 늘 ok:false 인 것을 못 본다(2026-10-17 격리 검증 F1: 표지 갈래가 R06 을 안 냈다).
        #   보고서가 없어 R01 에서 멈춘 픽스처만 예외다.
        if rows.get("R01") == "PASS" and REQUIRED - set(rows):
            fails.append(f"{name}: 필수 검사가 다 안 돌았다 — 빠진 것 {sorted(REQUIRED - set(rows))}")

    root = tempfile.mkdtemp(prefix="qa_report_selftest_")
    try:
        base = _fixture(root)
        _base_rows = run_checks(copy.deepcopy(base), root=root).rows
        emitted.update(r["id"] for r in _base_rows)
        bad = [r for r in _base_rows if r["status"] == "FAIL"]
        if bad:
            fails.append(f"기준 픽스처가 초록이 아니다: {[(r['id'], r['detail']) for r in bad]}")

        def drop(kind):
            c = copy.deepcopy(base)
            c["evidence"] = [x for x in c["evidence"] if x["kind"] != kind]
            return c

        expect("대조군 삭제", drop("control_capture"), root, "R06", "FAIL")
        expect("after 삭제", drop("after_capture"), root, "R05", "FAIL")
        expect("주석본 삭제", drop("annotated"), root, "R07", "FAIL")
        expect("회귀테스트 삭제", drop("test"), root, "R10", "FAIL")

        c = copy.deepcopy(base)
        for x in c["evidence"]:
            if x["kind"] == "annotated":
                x["src"] = "hf/없는파일.png"
        expect("주석본 원본 없음", c, root, "R07", "FAIL")

        c = copy.deepcopy(base)
        c["evidence"].append(dict(kind="capture", at="x", note="n",
                                  path="hf/02_control.png",
                                  sha256=sha256(os.path.join(root, "hf/02_control.png"))))
        # 보고서가 인용하지 않는 등록 캡처를 만든다
        c["evidence"].append(dict(kind="capture", at="x", note="n", path="hf/t/x_test.dart",
                                  sha256=sha256(os.path.join(root, "hf/t/x_test.dart"))))
        expect("등록됐는데 안 실린 캡처", c, root, "R04", "FAIL")

        c = copy.deepcopy(base)
        c["evidence"] = [x for x in c["evidence"] if x["kind"] not in IMAGE_EVIDENCE]
        expect("등록 캡처가 아예 0건(0건은 통과가 아니다)", c, root, "R04", "FAIL")

        # ── G2 — 이미지가 **아닌** 대조군(= change·asset 의 납품 파일). 싣는 방식만 갈린다.
        #    ⚠️ 양·음성을 같이 둔다. FAIL 만 보면 «비이미지 증거가 있으면 늘 빨강» 인 구현도 통과하고,
        #      PASS 만 보면 «비이미지는 아예 안 본다» 는 구현도 통과한다.
        with open(os.path.join(root, "hf", "mailbox.riv"), "wb") as fh:
            fh.write(b"RIVE\x07\x00" + b"\x11" * 4096)

        def _with_riv():
            c = copy.deepcopy(base)
            c["evidence"] = [x for x in c["evidence"] if x["kind"] != "control_capture"]
            c["evidence"].append(dict(kind="control_capture", at="x", note="n",
                                      path="hf/mailbox.riv",
                                      sha256=sha256(os.path.join(root, "hf/mailbox.riv"))))
            return c

        expect("납품 파일 대조군을 본문에 안 적었는데 통과", _with_riv(), root, "R04", "FAIL")
        expect("  그래도 대조군 자체는 서 있어야 한다", _with_riv(), root, "R06", "PASS")
        c = _with_riv()
        c["evidence"] = [x for x in c["evidence"]
                         if x["kind"] not in ("capture", "after_capture", "annotated")]
        expect("이미지 캡처 0건인데 납품 파일이 그 자리를 대신했다", c, root, "R04", "FAIL")
        with open(os.path.join(root, "hf", "REPORT.md"), "a", encoding="utf-8") as fh:
            fh.write("\n대조군 = 디자이너가 준 납품 파일 `mailbox.riv`\n")
        expect("납품 파일 경로를 본문에 적었는데 거부한다", _with_riv(), root, "R04", "PASS")
        _fixture(root)

        with open(os.path.join(root, "hf", "11_after.png"), "wb") as fh:
            fh.write(b"tampered")
        expect("해시 드리프트", copy.deepcopy(base), root, "R08", "FAIL")

        # 라운드가 돌아 같은 자리를 다시 만든 경우 — **사유와 함께 기록돼 있을 때만** 통과한다.
        def _swapped(why="라운드 3 재수정 후 같은 자리·같은 조작으로 다시 찍음", sha=None):
            c = copy.deepcopy(base)
            for x in c["evidence"]:
                if x["kind"] == "after_capture":
                    x["superseded_at"] = "x"
                    x["superseded_sha256"] = sha or sha256(os.path.join(root, "hf/11_after.png"))
                    x["superseded_why"] = why
            return c

        expect("기록된 교체는 통과", _swapped(), root, "R08", "PASS")
        expect("사유 없는 교체는 여전히 결함", _swapped(why="  "), root, "R08", "FAIL")
        expect("기록과 다른 바이트(=기록 뒤 또 바뀜)는 결함", _swapped(sha="0" * 64), root, "R08", "FAIL")
        _fixture(root)

        c = copy.deepcopy(base)
        for x in c["evidence"]:
            x.pop("sha256", None)
        expect("해시 누락", c, root, "R08", "FAIL")

        for name, body, cid in [
            ("섹션 누락", "# 제목만\n", "R02"),
            ("이미지 0건", SELFTEST_REPORT.replace("![", "[")[:200] + "\n## 원인\n## 수정\n## 검증\n## 전후\n## 재현\n## 현상\n", "R03"),
            ("원격 이미지", SELFTEST_REPORT + "\n![x](https://example.com/a.png)\n", "R03"),
            ("원인 절에 근거 없음", SELFTEST_REPORT.replace("tool/x.py:1", "그냥 저기"), "R09"),
            ("원인이 없는 파일 가리킴", SELFTEST_REPORT.replace("tool/x.py:1", "lib/없는파일.dart:9"), "R09"),
            ("토큰 유출", SELFTEST_REPORT + "\nBearer abcdefghijklmnopqrstuvwxyz0123456789\n", "R11"),
        ]:
            with open(os.path.join(root, "hf", "REPORT.md"), "w", encoding="utf-8") as fh:
                fh.write(body)
            expect(name, copy.deepcopy(base), root, cid, "FAIL")
        _fixture(root)

        # R11 — 배율 접미사가 붙은 그림 파일 이름은 이메일이 아니다. 이메일은 섞여 있어도 잡는다(양·음성 대조).
        for name, body, want in [
            ("그림 파일 이름의 @2x·@3x 는 민감정보가 아니다",
             SELFTEST_REPORT + "\n시안 렌더 control-figma-842-492711@3x.png · icon@2x.webp · a@1.5x.jpg · b@2x.jpeg"
             " · c@3x.gif · ICON@3X.PNG 를 함께 봤다.\n", "PASS"),
            ("이메일은 여전히 민감정보다", SELFTEST_REPORT + "\n문의처 someone@example.com\n", "FAIL"),
            ("그림 이름과 이메일이 섞여도 이메일은 잡는다",
             SELFTEST_REPORT + "\nicon@3x.png · someone@example.com\n", "FAIL"),
            ("끝이 .png 인 이메일 모양도 잡는다", SELFTEST_REPORT + "\nkim@corp.com.png\n", "FAIL"),
            ("중간에 .png 가 든 이메일도 잡는다", SELFTEST_REPORT + "\nme.png@example.com\n", "FAIL"),
            ("그림 이름으로 시작해 뒤가 이어지는 이메일 모양도 잡는다(꼴 전체가 같을 때만 뺀다)",
             SELFTEST_REPORT + "\na@2x.png.evil.com\n", "FAIL"),
            ("끝이 .png 인 비밀번호 값도 잡는다", SELFTEST_REPORT + "\npassword=abcd1234.png\n", "FAIL"),
            ("api_key 값을 잡는다", SELFTEST_REPORT + "\napi_key=sk_live_0123456789\n", "FAIL"),
            ("JWT 모양 토큰을 잡는다",
             SELFTEST_REPORT + "\neyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9abcdefghij\n", "FAIL"),
            ("끝이 .png 인 Bearer 토큰도 잡는다",
             SELFTEST_REPORT + "\nBearer abcdefghijklmnopqrstuvwxyz0123456789.png\n", "FAIL"),
        ]:
            with open(os.path.join(root, "hf", "REPORT.md"), "w", encoding="utf-8") as fh:
                fh.write(body)
            expect(name, copy.deepcopy(base), root, "R11", want)
        _fixture(root)

        with open(os.path.join(root, "hf", "t", "x_test.dart"), "w", encoding="utf-8") as fh:
            fh.write("// regression 이라고 주석만 썼다\nvoid main(){}\n")
        c = copy.deepcopy(base)
        for x in c["evidence"]:
            if x["kind"] == "test":
                x["sha256"] = sha256(os.path.join(root, "hf/t/x_test.dart"))
        expect("regression 은 주석이 아니라 태그", c, root, "R10", "FAIL")
        _fixture(root)

        c = copy.deepcopy(base)
        c["blocks"] = [{"q": "?", "resolved_at": None}]
        expect("미해소 블록", c, root, "R12", "FAIL")

        # R13 — 남은 MEDIUM·LOW. 본문에 없으면 빨강 · 실으면 초록(양·음성 대조).
        #   음성까지 두는 이유: FAIL 만 보면 «R13 이 늘 빨강» 인 구현도 통과한다.
        _DEF = {"severity": "low", "round": 2, "note": "테스트에 경계값 케이스가 없다"}
        c = copy.deepcopy(base)
        c.setdefault("verify", {})["deferred"] = [dict(_DEF)]
        expect("남은 LOW 를 본문에 안 실었다", c, root, "R13", "FAIL")

        with open(os.path.join(root, "hf", "REPORT.md"), "a", encoding="utf-8") as fh:
            fh.write("\n남은 것(수정 안 함): " + _DEF["note"] + "\n")
        c = copy.deepcopy(base)
        c.setdefault("verify", {})["deferred"] = [dict(_DEF)]
        expect("남은 LOW 를 본문에 실었다", c, root, "R13", "PASS")
        _fixture(root)

        # R05 표지 케이스 — «후» 는 지금 수정 회차의 것이어야 한다(양·음성).
        def _flagged(after_epoch, epoch=1, sup=None):
            c = copy.deepcopy(base)
            c["evidence_rev"], c["fix_epoch"] = 1, epoch
            for x in c["evidence"]:
                if x["kind"] == "after_capture":
                    x["epoch"] = after_epoch
                    if sup is not None:
                        x["superseded_epoch"] = sup
            return c

        expect("표지 케이스: 지난 회차 수정 후 캡처만 있다", _flagged(0), root, "R05", "FAIL")
        expect("표지 케이스: 지금 회차 수정 후 캡처가 있다", _flagged(1), root, "R05", "PASS")
        expect("표지 케이스: 같은 자리를 다시 찍어 교체로 적었다", _flagged(0, sup=1), root, "R05", "PASS")
        expect("표지 없는 옛 케이스는 회차를 안 본다", copy.deepcopy(base), root, "R05", "PASS")
        _no_ctrl = _flagged(1)
        _no_ctrl["evidence"] = [x for x in _no_ctrl["evidence"] if x["kind"] != "control_capture"]
        expect("표지 케이스: 대조군이 없다", _no_ctrl, root, "R06", "FAIL")
        expect("표지 케이스: 대조군이 있다", _flagged(1), root, "R06", "PASS")

        # R13 표지 케이스 — 해소된 지적은 해소 근거와 함께 실려야 한다(양·음성).
        _FIX = {"id": "DEF1", "severity": "medium", "round": 1, "note": "재시도 스낵바가 두 번 뜬다는 지적",
                "status": "fixed", "resolved": {"round": 2, "kind": "fixed", "ref": "test/feature/x/retry_snack_test.dart",
                                                "why": "라운드 2 의 HIGH 수정이 같이 고쳤다", "at": "x"}}
        _OPEN = {"id": "DEF2", "severity": "low", "round": 2, "note": "로그 태그가 다른 화면과 다르다는 지적"}

        def _findings(*ds):
            c = copy.deepcopy(base)
            c["findings_rev"] = 1
            c.setdefault("verify", {})["deferred"] = [dict(d) for d in ds]
            return c

        with open(os.path.join(root, "hf", "REPORT.md"), "a", encoding="utf-8") as fh:
            fh.write("\n남은 것: " + _OPEN["note"] + "\n해소: " + _FIX["note"] + "\n")
        expect("표지 케이스: 해소된 지적의 근거(테스트 경로)를 안 실었다", _findings(_FIX, _OPEN), root, "R13", "FAIL")
        with open(os.path.join(root, "hf", "REPORT.md"), "a", encoding="utf-8") as fh:
            fh.write("해소 근거: `test/feature/x/retry_snack_test.dart`\n")
        expect("표지 케이스: 해소 근거까지 실었다", _findings(_FIX, _OPEN), root, "R13", "PASS")
        expect("표지 케이스: 열린 지적을 안 실었다",
               _findings(_FIX, dict(_OPEN, note="본문 어디에도 없는 열린 지적 하나")), root, "R13", "FAIL")
        _fixture(root)

        # R14 검증 정책 표지 케이스 — 남긴 항목은 상세·고치는 방법과 함께 실려야 하고, 마무리 정리가 완결이어야 한다(양·음성).
        _TRI = {"id": "TRI1", "finding": "DEF1", "round": 2, "severity": "low", "detail": "로그 태그가 다른 화면과 달라 검색이 안 된다",
                "how": "태그 상수를 공용 파일로 옮긴다", "impact": "L", "difficulty": "L", "time": "H", "status": "reported",
                "fix_rule": "overall_low", "must_fix": False}

        def _rule(*items):
            c = copy.deepcopy(base)
            c["verify_rule"] = "2026-11-02"
            c["phases"] = {p: {"state": "pass" if p != "B6" else "unknown", "at": "x", "note": ""}
                           for p in ("B1", "B2", "B3", "B4", "B5", "B6")}
            c["verify"] = {"rounds": 2, "deferred": [{"id": "DEF1", "round": 2, "severity": "low",
                                                      "note": "로그 태그가 다른 화면과 다르다는 지적"}]}
            c["triage"] = [dict(x) for x in items]
            return c

        expect("표지 케이스: 남긴 항목의 상세·고치는 방법을 안 실었다", _rule(_TRI), root, "R14", "FAIL")
        expect("표지 케이스: 마지막 라운드 지적의 마무리 정리 항목이 없다", _rule(), root, "R14", "FAIL")
        with open(os.path.join(root, "hf", "REPORT.md"), "a", encoding="utf-8") as fh:
            fh.write("\n남긴 것: " + _TRI["detail"] + "\n")
        # 상세만 싣고 고치는 방법을 빼면 빨강이어야 한다 — 둘 다 보는 검사가 «하나만 있어도» 로 바뀌면 여기서 드러난다.
        expect("표지 케이스: 남긴 항목의 상세만 싣고 고치는 방법을 뺐다", _rule(_TRI), root, "R14", "FAIL")
        with open(os.path.join(root, "hf", "REPORT.md"), "a", encoding="utf-8") as fh:
            fh.write("고치는 방법: " + _TRI["how"] + "\n")
        expect("표지 케이스: 남긴 항목을 실었다", _rule(_TRI), root, "R14", "PASS")
        expect("표지 케이스: 실었어도 마무리 정리 항목이 없다", _rule(), root, "R14", "FAIL")
        expect("표지 없는 케이스는 마무리 정리를 요구하지 않는다", copy.deepcopy(base), root, "R14", "PASS")
        _fixture(root)

        c = copy.deepcopy(base)
        c["artifacts"]["handoff"] = "nope"
        expect("보고서가 없는 폴더", c, root, "R01", "FAIL")

        # --allow 로 필수 검사를 못 내린다
        r = run_checks(drop("control_capture"), root=root)
        emitted.update(row["id"] for row in r.rows)
        if finish(r, allow=["R06"]):
            fails.append("--allow 가 필수 검사(R06)를 내렸다")

        # ── SKILL.md 의 보고서 템플릿이 이 게이트를 통과하는가.
        # ⚠️ 이걸 안 보면 «스킬대로 썼는데 게이트가 거부» 가 조용히 성립한다. 실제로 그랬다 —
        # 템플릿 §6 «어떻게 확인했나» 에 검증 키(검증/verify/회귀)가 하나도 없어서 R02 가
        # 항상 FAIL 이었고, 픽스처가 손으로 쓴 별도 문서라 selftest 는 초록이었다.
        skill_md = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "SKILL.md")
        if os.path.exists(skill_md):
            heads = [ln for ln in open(skill_md, encoding="utf-8").read().splitlines()
                     if re.match(r"^## \d+\.", ln)]
            if not heads:
                fails.append("SKILL.md 에서 보고서 템플릿 절 제목을 못 찾았다(형식이 바뀌었나)")
            else:
                blob = "\n".join(heads)
                miss = [n for n, keys in REQUIRED_SECTIONS.items()
                        if not any(k in blob for k in keys)]
                if miss:
                    fails.append(
                        f"SKILL.md 의 보고서 템플릿이 자기 게이트 R02 를 통과 못 한다 — "
                        f"절 제목에 {miss} 키워드가 없다. 스킬대로 쓰면 보고서가 항상 거부된다")
        else:
            fails.append("SKILL.md 를 찾을 수 없다 — 템플릿↔게이트 대조를 못 했다")

        # ── 커버리지 단언 — REQUIRED 도 아래 expect 목록도 «손으로 적은 것»이다.
        # 새 검사를 추가하면서 둘 중 하나를 빠뜨리면, 그 검사는 --allow 로 내려지거나
        # (필수가 아니게 되므로) 아무도 «켜져 있는지» 안 보는 죽은 검사가 된다.
        # 그래도 selftest 는 초록이라 영영 안 들킨다. 그 자리를 여기서 막는다.
        if emitted - REQUIRED:
            fails.append(
                f"REQUIRED 에 없는 검사가 있다 — --allow 로 내려진다: {sorted(emitted - REQUIRED)}")
        if REQUIRED - emitted:
            fails.append(
                f"REQUIRED 가 없는 검사를 가리킨다(사라졌거나 이름이 바뀜): {sorted(REQUIRED - emitted)}")
        if REQUIRED - mutated:
            fails.append(
                "뮤테이션으로 «빨개지는지» 확인 안 된 필수 검사가 있다 — "
                f"켜져 있는지 아무도 모른다: {sorted(REQUIRED - mutated)}")
    finally:
        shutil.rmtree(root, ignore_errors=True)

    for f in fails:
        print(f"   ✗ {f}")
    print(f"[validate] selftest {'FAIL' if fails else 'PASS'} ({len(fails)} 실패)")
    sys.exit(1 if fails else 0)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--case")
    ap.add_argument("--cases", default=os.path.join(ROOT, "docs/renew-guide/qa-cases/cases.json"))
    ap.add_argument("--report", help="기본값 = 케이스 handoff 디렉터리의 REPORT.md")
    ap.add_argument("--json")
    ap.add_argument("--allow", action="append", default=[],
                    help="**필수 아닌** 검사의 FAIL 만 WARN 으로. 필수 검사는 내려가지 않는다")
    ap.add_argument("--selftest", action="store_true", help="합성 픽스처로 이 게이트가 실제로 빨개지는지 확인")
    a = ap.parse_args(argv)
    if a.selftest:
        selftest()
        return
    if not a.case:
        print("[validate] 입력 오류: --case 필요", file=sys.stderr)
        sys.exit(2)
    case = load_case(a.cases, a.case)
    handoff = os.path.join(ROOT, case["artifacts"]["handoff"])
    report_path = a.report or os.path.join(handoff, "REPORT.md")
    rep = run_checks(case, a.report, root=ROOT)
    ok = finish(rep, a.allow, a.json, receipt_dir=handoff, report_path=report_path)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
