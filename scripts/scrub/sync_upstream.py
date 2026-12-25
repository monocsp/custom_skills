#!/usr/bin/env python3
"""원본 프로젝트의 스킬·에이전트 변경을 이 저장소의 flutter-dart/ 로 3방향 병합한다.

파일마다 세 판을 만든다.
  base    원본의 지난 동기화 시점 판에 치환 규칙을 적용한 것
  theirs  원본의 지금 판에 치환 규칙을 적용한 것
  ours    이 저장소의 지금 파일
그리고 git merge-file 로 합친다. 이 저장소에서 따로 고친 줄(경로를 설정 키로 바꾼 것 등)은 남고,
원본이 그 사이에 바꾼 줄만 들어온다. 양쪽이 같은 줄을 고쳤으면 충돌 표지를 남기고 그 수를 센다.

원본 경로는 기본으로 '.claude/' + (flutter-dart/ 뒤의 경로) 다. 다른 자리에 있는 파일과 파일별 기준 리비전은
대응표(--map, 기본 upstream-map.tsv)에 적는다:  이 저장소 경로<TAB>원본 경로<TAB>기준 리비전(비우면 --base)

  sync_upstream.py --upstream ~/work/app --base <rev> --bundle qa-loop            병합한다
  sync_upstream.py --upstream ~/work/app --base <rev> --bundle dev-loop --dry-run 무엇이 바뀔지만 본다
  sync_upstream.py --selftest

병합 뒤에는 충돌 표지(<<<<<<<)를 손으로 풀고, check_private.py 와 selftest_all.sh 를 돌린다.
"""
import argparse
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
import scrub  # noqa: E402


def git(repo, *args, text=True):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=text)


def show(repo, rev, path):
    r = git(repo, "show", f"{rev}:{path}", text=False)
    if r.returncode != 0:
        return None
    try:
        return r.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return None


def ls(repo, rev, prefix):
    r = git(repo, "ls-tree", "-r", "--name-only", rev, "--", prefix)
    return [p for p in r.stdout.splitlines() if p]


def load_map(path):
    m = {}
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.rstrip("\n")
                if not line.strip() or line.startswith("#"):
                    continue
                cols = line.split("\t")
                m[cols[0]] = (cols[1], cols[2] if len(cols) > 2 and cols[2] else None)
    return m


def bundle_items(name):
    items = []
    with open(os.path.join(REPO, "bundles", name + ".txt"), encoding="utf-8") as f:
        for line in f:
            line = line.split("#")[0].strip()
            if line:
                items.append(line)
    return items


def merge3(ours, base, theirs):
    """(합친 글, 충돌 수). git merge-file 의 종료 코드는 충돌 수다(음수·255 는 오류)."""
    with tempfile.TemporaryDirectory() as d:
        paths = []
        for name, text in (("ours", ours), ("base", base), ("theirs", theirs)):
            p = os.path.join(d, name)
            with open(p, "w", encoding="utf-8") as f:
                f.write(text)
            paths.append(p)
        r = subprocess.run(["git", "merge-file", "-p", "-L", "ours", "-L", "base", "-L", "upstream", *paths],
                           capture_output=True, text=True)
        if r.returncode < 0 or r.returncode >= 127:
            raise RuntimeError(r.stderr)
        return r.stdout, r.returncode


def plan(upstream, base, head, items, rules, fmap):
    """[(상태, 이 저장소 경로, 새 글 또는 None, 충돌 수)] 를 돌려준다."""
    out = []
    local_files = []
    for it in items:
        full = os.path.join(REPO, it)
        if os.path.isdir(full):
            local_files += [p for p in git(REPO, "ls-files", it).stdout.splitlines() if p]
        elif os.path.exists(full):
            local_files.append(it)
    seen_up = set()
    for lp in sorted(set(local_files)):
        up, fbase = fmap.get(lp, (".claude/" + lp[len("flutter-dart/"):], None))
        seen_up.add(up)
        a, b = show(upstream, fbase or base, up), show(upstream, head, up)
        if a is None and b is None:
            continue                                  # 이 저장소에만 있는 파일
        if b is None:
            out.append(("upstream-deleted", lp, None, 0))
            continue
        try:
            with open(os.path.join(REPO, lp), encoding="utf-8") as f:
                ours = f.read()
        except UnicodeDecodeError:
            continue
        b = scrub.apply(b, rules)
        if a is None:
            if ours != b:
                out.append(("no-base", lp, None, 0))
            continue
        a = scrub.apply(a, rules)
        if a == b or ours == b:
            continue
        merged, n = merge3(ours, a, b)
        if merged != ours:
            out.append(("conflict" if n else "merged", lp, merged, n))
    # 원본이 번들 스킬 폴더에 새로 더한 파일
    for it in items:
        if not os.path.isdir(os.path.join(REPO, it)):
            continue
        upd = ".claude/" + it[len("flutter-dart/"):]
        at_base = set(ls(upstream, base, upd))
        for up in ls(upstream, head, upd):
            lp = "flutter-dart/" + up[len(".claude/"):]
            if up in at_base or up in seen_up or os.path.exists(os.path.join(REPO, lp)):
                continue
            b = show(upstream, head, up)
            if b is not None:
                out.append(("added", lp, scrub.apply(b, rules), 0))
    return out


def selftest():
    fails = 0

    def check(name, ok):
        nonlocal fails
        if not ok:
            fails += 1
            print(f"  FAIL {name}")

    m, n = merge3("a\nLOCAL\nc\nd\n", "a\nb\nc\nd\n", "a\nb\nc\nD2\n")
    check("떨어진 두 변경은 충돌 없이 합친다", n == 0 and m == "a\nLOCAL\nc\nD2\n")
    m, n = merge3("a\nLOCAL\n", "a\nb\n", "a\nUP\n")
    check("같은 줄을 양쪽이 고치면 충돌을 센다", n == 1 and "<<<<<<< ours" in m and ">>>>>>> upstream" in m)
    m, n = merge3("a\nSAME\n", "a\nb\n", "a\nSAME\n")
    check("양쪽이 같게 고친 줄은 충돌이 아니다", n == 0 and m == "a\nSAME\n")
    with tempfile.TemporaryDirectory() as d:
        mp = os.path.join(d, "m.tsv")
        with open(mp, "w", encoding="utf-8") as f:
            f.write("# c\nflutter-dart/skills/x/scripts/t.py\tscripts/t.py\tabc123\nflutter-dart/a.md\tdocs/a.md\n")
        fm = load_map(mp)
        check("대응표의 원본 경로와 기준 리비전을 읽는다", fm["flutter-dart/skills/x/scripts/t.py"] == ("scripts/t.py", "abc123"))
        check("기준 리비전 칸이 없으면 None 이다", fm["flutter-dart/a.md"] == ("docs/a.md", None))
    check("묶음 목록을 읽는다", any(i.endswith("develop-looping-process") for i in bundle_items("dev-loop")))
    print(f"[sync_upstream] selftest {'PASS' if not fails else 'FAIL'} ({fails} 실패 · 6건 돎)")
    return 1 if fails else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--upstream")
    ap.add_argument("--base")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--bundle", action="append", default=[])
    ap.add_argument("--path", action="append", default=[], help="묶음 대신 저장소 경로를 직접 준다")
    ap.add_argument("--rules", default=scrub.DEFAULT_RULES)
    ap.add_argument("--map", default=os.path.join(HERE, "upstream-map.tsv"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if not (a.upstream and a.base and (a.bundle or a.path)):
        ap.error("--upstream, --base 와 --bundle 또는 --path 가 필요하다")
    items = list(a.path)
    for b in a.bundle:
        items += bundle_items(b)
    rules = scrub.load_rules(a.rules)
    res = plan(os.path.expanduser(a.upstream), a.base, a.head, items, rules, load_map(a.map))
    total = 0
    for state, lp, text, n in res:
        total += n
        print(f"{state:17s} {n or '':>3} {lp}")
        if text is not None and not a.dry_run:
            full = os.path.join(REPO, lp)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write(text)
    kinds = {}
    for state, *_ in res:
        kinds[state] = kinds.get(state, 0) + 1
    print(f"[sync_upstream] {'미리 보기' if a.dry_run else '적용'}: " + " · ".join(f"{k} {v}" for k, v in sorted(kinds.items())) + f" · 충돌 {total}곳")
    return 0


if __name__ == "__main__":
    sys.exit(main())
