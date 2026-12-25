#!/usr/bin/env python3
"""skill_smoke.py — 스킬을 외부 자료로 고친 기록을 남기고, 고친 뒤에 기대한 답이 나오는지 잰다.

## 무엇을 하나

- `add`    갱신 한 건을 장부(docs/skill-update-log.json)에 더한다.
- `run`    장부의 문항마다 «고치기 전 파일» 과 «고친 뒤 파일» 을 각각 새 헤드리스 세션(`claude -p`,
             허용 도구 목록을 비워서)에 문서로 주고 같은 질문을 던진다. 답에 `must_contain` 이 들어 있으면 O 다.
- `render` 장부를 사람이 읽는 표(docs/skill-update-log.md)로 다시 쓴다.

## 판정

    PASS   고치기 전 X → 고친 뒤 O. 더한 문장이 읽히고, 그 문장이 있어야만 답이 나온다.
    WEAK   고치기 전에도 O. 더한 문장은 읽히지만 이 문항으로는 개선을 가르지 못한다(문항을 바꾼다).
    FAIL   고친 뒤 X. 더한 문장이 안 읽히거나 뜻이 전달되지 않는다.
    ERROR  답을 받지 못했다(사용량 한도·시간초과·실행 실패·파일 없음). 판정이 아니므로 `run --only ERROR` 로 다시 돌린다.

종료코드: 0 = FAIL·ERROR 가 없다 · 1 = FAIL 이 있다 · 2 = 돌릴 문항이 없거나 --base 를 찾지 못했다 · 3 = FAIL 은 없지만 ERROR 가 있다(초록이 아니다).
새 파일(고치기 전 사본이 없는 파일)의 PASS 는 «고친 뒤 답한다» 까지만 뜻한다. 견줄 «고치기 전» 이 없기 때문이다.

## 한계 (정직하게 적어 둔다)

- 스킬이 실제 작업에서 더 잘 동작하는지를 재는 것이 아니다. «더한 지침이 그 문서를 읽은 모델에게
  도달하는가» 까지만 본다. 실제 동작은 그 스킬을 쓰는 다음 작업에서 드러난다.
- 모델 답은 흔들린다. FAIL 이 나오면 한 번 더 돌려 보고, 두 번 다 X 일 때만 문장을 고친다.
- 답에 낱말이 들어 있는지만 본다(공백·따옴표를 지운 부분 문자열 대조). 「허용」 은 「허용하지 않는다」 에도 맞으므로
  must_contain 은 부정문으로 답해도 뜻이 뒤집히지 않는 고유한 낱말(명령·파일 이름·숫자)로 고른다.
- 세션은 빈 임시 폴더에서 띄운다. 저장소의 상시 지침(CLAUDE.md·AGENTS.md)이 답을 대신 알려 주지 않게 하기 위해서다.

쓰기:
    skill_smoke.py add --skill pr --repo owner/name --stars 1234 --license MIT --url https://... \\
        --file flutter-dart/skills/pr/SKILL.md --summary "무엇을 더했나" --expect "무엇이 나아지나" \\
        --q "질문" --must "낱말"
    skill_smoke.py run --date 2026-01-01 [--base origin/main] [--only FAIL]
    skill_smoke.py render
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
LOG = HERE / "docs/skill-update-log.json"
MD = HERE / "docs/skill-update-log.md"

def claude_bin() -> str:
    """PATH 에 없을 때(훅·다른 셸에서 불릴 때)를 대비해 흔한 설치 자리도 본다."""
    found = shutil.which("claude")
    if found:
        return found
    for cand in ("/opt/homebrew/bin/claude", "/usr/local/bin/claude", os.path.expanduser("~/.local/bin/claude")):
        if os.path.exists(cand):
            return cand
    sys.exit("claude 실행 파일을 찾지 못했다 — PATH 를 확인한다.")


ASK = (
    "아래 <문서> 는 어떤 작업의 지침 문서다. 이 문서에 적힌 내용만 근거로 질문에 답해라. "
    "문서에 근거가 없으면 `모름` 이라고만 답해라. 도구를 쓰지 말고, 설명 없이 답만 한 줄로 출력해라.\n\n"
    "질문: {q}\n\n<문서>\n{doc}\n</문서>"
)


BROKEN = re.compile(r"hit your .{0,20}limit|usage limit|\(시간초과\)|\(빈답\)|\(실행 실패|\(파일 없음: ", re.I)


def load() -> dict:
    if LOG.exists():
        return json.loads(LOG.read_text(encoding="utf-8"))
    return {
        "_doc": "스킬을 외부 자료(GitHub 저장소 등)를 참고해 고친 기록. 정본은 이 파일이고 "
                "skill-update-log.md 는 render 가 만든다.",
        "_how": "scripts/skill_smoke.py add | run | render",
        "entries": [],
    }


def save(d: dict) -> None:
    LOG.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def norm(s: str) -> str:
    return re.sub(r"[`'\"\s*“”‘’«»「」]+", "", s).lower()


def ask(doc: str, q: str) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        try:
            r = subprocess.run(
                [claude_bin(), "-p", "--allowed-tools", ""],
                input=ASK.format(q=q, doc=doc), cwd=tmp,
                capture_output=True, text=True, timeout=300,
            )
        except subprocess.TimeoutExpired:
            return "(시간초과)"
    if r.returncode != 0:
        # 종료코드를 버리면 API 오류·로그인 만료가 «답» 으로 읽혀 FAIL 로 적힌다.
        return f"(실행 실패 rc={r.returncode}) " + ((r.stdout or r.stderr or "").strip()[-120:])
    lines = [ln.strip() for ln in (r.stdout or "").strip().split("\n") if ln.strip()]
    # 여러 줄로 답하면 낱말이 앞줄에 있을 수 있어 답 전체를 본다(끝 600자).
    return " ".join(lines)[-600:] if lines else "(빈답)"


def base_exists(base: str) -> bool:
    return subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}"],
                          cwd=HERE, capture_output=True).returncode == 0


def before_text(base: str, rel: str) -> str:
    """base 에 그 파일이 없을 때만 빈 문자열(새 파일). base 자체가 없는 것은 cmd_run 이 먼저 막는다."""
    r = subprocess.run(["git", "show", f"{base}:{rel}"], cwd=HERE, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""


def judge(entry: dict, base: str) -> dict:
    sm = entry["smoke"]
    rel = entry["file"]
    if not (HERE / rel).is_file():
        return {"verdict": "ERROR", "before": "", "after": f"(파일 없음: {rel})", "base": base,
                "ran_at": dt.date.today().isoformat()}
    after_doc = (HERE / rel).read_text(encoding="utf-8")
    before_doc = before_text(base, rel)
    must = norm(sm["must_contain"])
    a_after = ask(after_doc, sm["q"])
    a_before = ask(before_doc, sm["q"]) if before_doc.strip() else "(파일 없음)"
    o_after = must in norm(a_after)
    o_before = must in norm(a_before)
    verdict = "FAIL" if not o_after else ("WEAK" if o_before else "PASS")
    # 답을 못 받은 것(사용량 한도·시간초과·빈 답)은 판정이 아니다. FAIL 로 적으면 멀쩡한 문장을 고치게 된다.
    if any(BROKEN.search(x) for x in (a_before, a_after)):
        verdict = "ERROR"
    return {"verdict": verdict, "before": a_before, "after": a_after, "base": base,
            "ran_at": dt.date.today().isoformat()}


def cmd_add(a) -> int:
    d = load()
    if not (HERE / a.file).is_file():
        print(f"--file 이 없다: {a.file} (저장소 루트 기준 상대 경로로 준다)"); return 2
    d["entries"].append({
        "date": a.date or dt.date.today().isoformat(), "skill": a.skill,
        "source": {"repo": a.repo, "stars": a.stars, "license": a.license, "url": a.url},
        "file": a.file, "summary": a.summary, "expect": a.expect,
        "smoke": {"q": a.q, "must_contain": a.must},
    })
    save(d)
    print(f"added: {a.skill} ← {a.repo}")
    return 0


def cmd_run(a) -> int:
    d = load()
    todo = [e for e in d["entries"]
            if e.get("smoke", {}).get("q")
            and (not a.date or e["date"] == a.date)
            and (not a.only or e.get("smoke", {}).get("result", {}).get("verdict") == a.only)]
    if not todo:
        print("돌릴 문항이 없다 — 날짜나 --only 조건을 확인한다."); return 2
    if not base_exists(a.base):
        # 없는 base 를 그대로 두면 모든 파일이 «새 파일» 로 읽혀 WEAK 가 나올 수 없고 전부 PASS 가 된다.
        print(f"--base {a.base} 를 찾지 못했다 — git fetch 를 했는지, 이름이 맞는지 확인한다."); return 2
    with cf.ThreadPoolExecutor(max_workers=a.jobs) as ex:
        for e, res in zip(todo, ex.map(lambda e: judge(e, a.base), todo)):
            e["smoke"]["result"] = res
            save(d)  # 한 문항이 죽어도 앞 문항의 결과가 남게 문항마다 적는다
            print(f'{res["verdict"]:5} {e["skill"]:36} 전: {res["before"][:28]!r} 후: {res["after"][:40]!r}')
    save(d)
    cmd_render(a)
    bad = sum(1 for e in todo if e["smoke"]["result"]["verdict"] == "FAIL")
    err = sum(1 for e in todo if e["smoke"]["result"]["verdict"] == "ERROR")
    print(f"\n문항 {len(todo)}개 · FAIL {bad}개 · ERROR {err}개")
    if err:
        print("ERROR 는 답을 받지 못한 것이다 — run --only ERROR 로 다시 돌린다.")
    return 1 if bad else (3 if err else 0)


def cmd_render(_a) -> int:
    d = load()
    out = ["# 스킬 갱신 기록", "",
           "외부 자료를 참고해 스킬을 고친 기록이다. 이 파일은 손으로 고치지 않는다 — 정본은 "
           "`skill-update-log.json` 이고 `python3 scripts/skill_smoke.py render` 가 다시 쓴다.", "",
           "스모크 칸: PASS = 고치기 전에는 답하지 못하고 고친 뒤에는 답한다 · WEAK = 고치기 전에도 답한다 · "
           "FAIL = 고친 뒤에도 답하지 못한다 · ERROR = 답을 받지 못해 다시 돌려야 한다 · 빈칸 = 아직 안 돌렸다.", ""]
    by_date: dict[str, list] = {}
    for e in d["entries"]:
        by_date.setdefault(e["date"], []).append(e)
    for date in sorted(by_date, reverse=True):
        out += [f"## {date}", "", "| 스킬 | 참고한 곳 | 고친 자리와 내용 | 기대한 개선 | 스모크 |", "|---|---|---|---|---|"]
        for e in sorted(by_date[date], key=lambda e: e["skill"]):
            s = e["source"]
            stars = f' ★{s["stars"]:,}' if s.get("stars") else ""
            lic = f' · {s["license"]}' if s.get("license") else ""
            cell = lambda t: str(t).replace("|", "\\|").replace("\r", " ").replace("\n", " ")
            src = f'[{cell(s["repo"])}]({cell(s["url"])}){stars}{cell(lic)}'
            res = e.get("smoke", {}).get("result", {}).get("verdict", "")
            out.append(f'| {cell(e["skill"])} | {src} | `{cell(e["file"])}` — {cell(e["summary"])} | {cell(e["expect"])} | {res} |')
        out.append("")
    MD.write_text("\n".join(out), encoding="utf-8")
    print(f"rendered: {MD.relative_to(HERE)}")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    ad = sub.add_parser("add")
    for k in ("skill", "repo", "url", "file", "summary", "expect", "q", "must"):
        ad.add_argument(f"--{k}", required=True)
    ad.add_argument("--stars", type=int, default=0)
    ad.add_argument("--license", default="")
    ad.add_argument("--date", default="")
    rn = sub.add_parser("run")
    rn.add_argument("--date", default="")
    rn.add_argument("--base", default="origin/main")
    rn.add_argument("--only", default="", choices=["", "PASS", "WEAK", "FAIL", "ERROR"])
    rn.add_argument("--jobs", type=int, default=4)
    sub.add_parser("render")
    a = p.parse_args()
    return {"add": cmd_add, "run": cmd_run, "render": cmd_render}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())