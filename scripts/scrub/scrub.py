#!/usr/bin/env python3
"""원본 프로젝트의 문서·스크립트·패치에서 제품 식별자를 중립 이름으로 바꾼다.

규칙 파일은 탭으로 나눈 세 칸이다:  종류<TAB>찾을 것<TAB>바꿀 것
  lit  글자 그대로 찾는다
  re   파이썬 정규식으로 찾는다(바꿀 것에 \\1 같은 그룹 참조를 쓸 수 있다)
'#' 로 시작하는 줄과 빈 줄은 건너뛴다. 규칙은 위에서부터 차례로 적용하므로 긴 이름을 먼저 적는다.

실제 규칙 파일(rules.local.tsv)에는 원본 제품의 이름이 들어가므로 저장소에 올리지 않는다(.gitignore).
형식은 rules.example.tsv 를 본다.

  scrub.py < in.patch > out.patch          표준 입력을 바꿔 표준 출력으로 낸다
  scrub.py --in-place a.md b.py            파일을 그 자리에서 바꾼다
  scrub.py --rules my.tsv --count a.md     바꾸지 않고 규칙마다 몇 번 걸리는지만 센다
  scrub.py --selftest
"""
import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_RULES = os.path.join(HERE, "rules.local.tsv")


def load_rules(path):
    rules = []
    with open(path, encoding="utf-8") as f:
        for no, line in enumerate(f, 1):
            line = line.rstrip("\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            cols = line.split("\t")
            if len(cols) != 3 or cols[0] not in ("lit", "re"):
                sys.exit(f"{path}:{no}: 규칙은 'lit|re<TAB>찾을 것<TAB>바꿀 것' 꼴이어야 한다")
            kind, pat, rep = cols
            rules.append((re.compile(re.escape(pat) if kind == "lit" else pat), rep if kind == "re" else rep.replace("\\", "\\\\"), line))
    return rules


def apply(text, rules, counts=None):
    for i, (rx, rep, _) in enumerate(rules):
        text, n = rx.subn(rep, text)
        if counts is not None:
            counts[i] = counts.get(i, 0) + n
    return text


def selftest():
    import tempfile
    fails = 0

    def check(name, ok):
        nonlocal fails
        if not ok:
            fails += 1
            print(f"  FAIL {name}")

    with tempfile.TemporaryDirectory() as d:
        rp = os.path.join(d, "r.tsv")
        with open(rp, "w", encoding="utf-8") as f:
            f.write("# 주석\n\nlit\tacme-app-renew\tmy-app\nlit\tacme\tmy-app\nre\t\\bAcme([A-Z][a-z]+)\tApp\\1\nlit\ta.b\tX\n")
        rules = load_rules(rp)
        check("규칙 네 개를 읽는다", len(rules) == 4)
        check("긴 이름이 먼저 걸린다", apply("acme-app-renew/acme", rules) == "my-app/my-app")
        check("정규식 그룹 참조", apply("AcmeText AcmeError Acme", rules) == "AppText AppError Acme")
        check("lit 의 점은 글자 그대로다", apply("a.b axb", rules) == "X axb")
        counts = {}
        apply("acme acme", rules, counts)
        check("규칙별로 센다", counts.get(1) == 2 and counts.get(0) == 0)
        fp = os.path.join(d, "f.md")
        with open(fp, "w", encoding="utf-8") as f:
            f.write("acme\n")
        main(["--rules", rp, "--in-place", fp])
        check("그 자리에서 바꾼다", open(fp, encoding="utf-8").read() == "my-app\n")
        bad = os.path.join(d, "bad.tsv")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("lit\tonly-two\n")
        try:
            load_rules(bad)
            check("칸 수가 틀린 규칙을 거부한다", False)
        except SystemExit:
            pass
    print(f"[scrub] selftest {'PASS' if not fails else 'FAIL'} ({fails} 실패 · 7건 돎)")
    return 1 if fails else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rules", default=DEFAULT_RULES)
    ap.add_argument("--in-place", action="store_true")
    ap.add_argument("--count", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("paths", nargs="*")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not os.path.exists(a.rules):
        sys.exit(f"규칙 파일이 없다: {a.rules}\nrules.example.tsv 를 rules.local.tsv 로 복사해 원본 제품의 이름을 채운다.")
    rules = load_rules(a.rules)
    counts = {}
    if not a.paths:
        sys.stdout.write(apply(sys.stdin.read(), rules, counts))
    for p in a.paths:
        with open(p, encoding="utf-8") as f:
            src = f.read()
        out = apply(src, rules, counts)
        if a.in_place and out != src and not a.count:
            with open(p, "w", encoding="utf-8") as f:
                f.write(out)
        elif not a.in_place and not a.count:
            sys.stdout.write(out)
    if a.count:
        for i, (_, _, line) in enumerate(rules):
            if counts.get(i):
                print(f"{counts[i]:6d}  {line}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
