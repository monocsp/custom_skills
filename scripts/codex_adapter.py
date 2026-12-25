#!/usr/bin/env python3
"""flutter-dart 묶음을 Codex 에서도 부를 수 있게 프로젝트에 얇은 래퍼를 만든다.

본문은 복사하지 않는다. 프로젝트의 .claude/ 에 링크된 스킬·에이전트 정의가 정본이고, 여기서 만드는 것은
그 정본을 가리키는 파일뿐이다(먼저 install.sh --project 로 .claude/ 쪽을 링크한다).

  <프로젝트>/.agents/skills/<스킬>/SKILL.md        이름·설명은 정본에서 옮기고, 본문은 정본을 읽으라는 두 줄
  <프로젝트>/.codex/agents/<접두어>-<에이전트>.toml  effort 는 정본 정의에서, 모델은 역할표에서
  <프로젝트>/.codex/flutter-dart/dispatch.md       Claude 전용 표현을 읽는 법과 에이전트 대응표

모델은 기본으로 적지 않는다(세션의 모델을 쓴다). 역할마다 모델을 정하려면 프로젝트에
.dlp/codex-roles.tsv 를 두거나 --roles 로 준다:  에이전트<TAB>모델<TAB>effort(비우면 정본 값)

  codex_adapter.py --project ~/work/my-app --bundle dev-loop [--bundle qa-loop]
  codex_adapter.py --project ~/work/my-app --bundle dev-loop --dry-run
  codex_adapter.py --project ~/work/my-app --bundle dev-loop --uninstall
  codex_adapter.py --selftest

이 도구가 만든 파일에는 표지가 있고, 표지가 없는 같은 이름의 파일은 덮어쓰지도 지우지도 않는다.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
MARK = "generated-by: custom_skills codex_adapter"
EFFORT = {"low": "low", "medium": "medium", "high": "high", "xhigh": "xhigh", "max": "xhigh"}
TEMPLATE = os.path.join(REPO, "flutter-dart", "codex", "dispatch.md")
DESC_LIMIT = 300   # 래퍼 설명 상한. 정본 설명은 앞머리에 하는 일과 대표 트리거를 두므로 앞 300자면 발동에 충분하다


def frontmatter(path):
    """SKILL.md·에이전트 정의의 머리말에서 name, description, model, effort 만 읽는다."""
    out, key = {}, None
    with open(path, encoding="utf-8") as f:
        lines = f.read().split("\n")
    if not lines or lines[0].strip() != "---":
        return out
    for line in lines[1:]:
        if line.strip() == "---":
            break
        m = re.match(r"^([A-Za-z_-]+):\s*(.*)$", line)
        if m and not line.startswith((" ", "\t", "#")):
            key, val = m.group(1), m.group(2).strip()
            if val in (">", ">-", "|", "|-", ">+", "|+"):
                val = ""
            elif len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                val = val[1:-1].replace('\\"', '"') if val[0] == '"' else val[1:-1].replace("''", "'")
            out[key] = val
        elif key and line.startswith((" ", "\t")) and line.strip():
            out[key] = (out[key] + " " + line.strip()).strip()
        elif line.startswith("#"):
            key = None
    return out


def bundle_entries(names):
    skills, agents = [], []
    for name in names:
        with open(os.path.join(REPO, "bundles", name + ".txt"), encoding="utf-8") as f:
            for line in f:
                line = line.split("#")[0].strip()
                if not line:
                    continue
                src = os.path.join(REPO, line)
                if "/skills/" in line and os.path.isfile(os.path.join(src, "SKILL.md")):
                    if src not in skills:
                        skills.append(src)
                elif "/agents/" in line and line.endswith(".md") and os.path.isfile(src):
                    if src not in agents:
                        agents.append(src)
    return skills, agents


def load_roles(path):
    roles = {}
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.rstrip("\n")
                if not line.strip() or line.startswith("#"):
                    continue
                cols = line.split("\t") + ["", ""]
                roles[cols[0].strip()] = (cols[1].strip(), cols[2].strip())
    return roles


def one_line(s, limit):
    s = re.sub(r"\s+", " ", s or "").strip()
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def build(skills, agents, roles, prefix):
    """{프로젝트 기준 경로: 내용} 을 만든다."""
    files, rows = {}, []
    for src in skills:
        fm = frontmatter(os.path.join(src, "SKILL.md"))
        name = fm.get("name") or os.path.basename(src)
        desc = one_line(fm.get("description", ""), DESC_LIMIT)
        files[f".agents/skills/{name}/SKILL.md"] = (
            f"---\nname: {name}\ndescription: {json.dumps(desc, ensure_ascii=False)}\n---\n"
            f"<!-- {MARK} -->\n\n"
            f"먼저 `.codex/flutter-dart/dispatch.md` 를 읽는다. 이 스킬의 본문은 `.claude/skills/{name}/SKILL.md` 이고, "
            f"그 문서를 읽어 그대로 적용한다.\n본문 안의 상대 경로는 `.claude/skills/{name}/` 기준이다.\n")
    for src in agents:
        fm = frontmatter(src)
        name = fm.get("name") or os.path.basename(src)[:-3]
        model, effort = roles.get(name, ("", ""))
        effort = EFFORT.get(effort or fm.get("effort", ""), "")
        cname = f"{prefix}-{name}"
        instr = (f"먼저 .codex/flutter-dart/dispatch.md 를 읽고, 작업 트리의 .claude/agents/{name}.md 에서 역할을 읽는다. "
                 "배정된 일만 수행하고, 역할 정의가 지시한 위임 외에는 다시 위임하지 않는다. 검증 역할이면 구현을 고치지 않고, 직접 확인한 증거와 "
                 "확인하지 못한 것을 나눠 보고한다.")
        body = [f"# {MARK}", f"name = {json.dumps(cname)}",
                f"description = {json.dumps(one_line(fm.get('description', name), 200), ensure_ascii=False)}"]
        if model:
            body.append(f"model = {json.dumps(model)}")
        if effort:
            body.append(f"model_reasoning_effort = {json.dumps(effort)}")
        body.append(f"developer_instructions = {json.dumps(instr, ensure_ascii=False)}")
        files[f".codex/agents/{cname}.toml"] = "\n".join(body) + "\n"
    return files


DISPATCH = ".codex/flutter-dart/dispatch.md"


def dispatch_text(tomls, prefix):
    """에이전트 toml 글들(이번에 만든 것 + 프로젝트에 이미 있는 것)로 대응표를 채운 공통 문서를 만든다.

    묶음을 하나씩 따로 설치해도 표에는 설치된 에이전트가 전부 남아야 하므로, 표는 «지금 프로젝트에 있는
    이 도구의 toml 전부» 에서 만든다."""
    rows = []
    for text in tomls:
        got = dict(re.findall(r'^(name|model|model_reasoning_effort) = "([^"]*)"$', text, re.M))
        cname = got.get("name", "")
        if not cname.startswith(prefix + "-"):
            continue
        rows.append(f"| `{cname[len(prefix) + 1:]}` | `{cname}` | {got.get('model') or '(세션 모델)'} "
                    f"| {got.get('model_reasoning_effort') or '(기본)'} |")
    table = "| Claude 에이전트 | Codex 에이전트 | 모델 | effort |\n| --- | --- | --- | --- |\n" + "\n".join(sorted(set(rows)))
    with open(TEMPLATE, encoding="utf-8") as f:
        tpl = f.read()
    return f"<!-- {MARK} -->\n" + tpl.replace("{{PREFIX}}", prefix).replace("{{ROLES_TABLE}}", table)


def installed_tomls(project):
    d = os.path.join(project, ".codex", "agents")
    out = []
    if os.path.isdir(d):
        for n in sorted(os.listdir(d)):
            p = os.path.join(d, n)
            if n.endswith(".toml") and is_ours(p):
                with open(p, encoding="utf-8") as f:
                    out.append(f.read())
    return out


def sync(project, files, prefix, dry, uninstall, say=print):
    """파일을 쓰거나 지운 뒤, 공통 문서를 프로젝트에 남은 에이전트에 맞춰 다시 만든다. 충돌 수를 돌려준다."""
    conflicts = apply(project, files, dry, uninstall, say)
    left = installed_tomls(project)
    if dry:                                  # 쓰지 않았으니 «쓴 뒤» 를 셈으로 만든다
        mine = [t for k, t in files.items() if k.endswith(".toml")]
        left = [t for t in left if t not in mine] + ([] if uninstall else mine)
    if left:
        conflicts += apply(project, {DISPATCH: dispatch_text(left, prefix)}, dry, False, say)
    else:
        conflicts += apply(project, {DISPATCH: ""}, dry, True, say)
    return conflicts


def agent_names(paths):
    return [frontmatter(p).get("name") or os.path.basename(p)[:-3] for p in paths]


def unknown_roles(roles, agents_dir=None):
    """역할표에 적혔지만 이 저장소의 어느 에이전트 정의와도 맞지 않는 이름."""
    d = agents_dir or os.path.join(REPO, "flutter-dart", "agents")
    known = set(agent_names([os.path.join(d, n) for n in sorted(os.listdir(d)) if n.endswith(".md")])) if os.path.isdir(d) else set()
    return sorted(n for n in roles if n not in known)


def other_prefix_tomls(project, agents, files):
    """해제할 때, 다른 접두어로 만든 같은 에이전트의 toml 도 찾는다(--prefix 를 바꿔 설치한 경우)."""
    d = os.path.join(project, ".codex", "agents")
    out = {}
    if not os.path.isdir(d):
        return out
    names = agent_names(agents)
    for n in sorted(os.listdir(d)):
        rel = f".codex/agents/{n}"
        if rel in files or not n.endswith(".toml") or not is_ours(os.path.join(d, n)):
            continue
        if any(n.endswith(f"-{name}.toml") for name in names):
            out[rel] = ""
    return out


def is_ours(path):
    try:
        with open(path, encoding="utf-8") as f:
            return MARK in f.read(4096)
    except (OSError, UnicodeDecodeError):
        return False


def apply(project, files, dry, uninstall, say=print):
    conflicts = 0
    for rel, text in sorted(files.items()):
        dest = os.path.join(project, rel)
        exists = os.path.lexists(dest)
        if exists and not is_ours(dest):
            say(f"  !  {rel} — 이 도구가 만들지 않은 파일이 있어 건너뜀")
            conflicts += 1
            continue
        if uninstall:
            if exists:
                say(f"  -  {rel}")
                if not dry:
                    os.remove(dest)
                    d = os.path.dirname(dest)
                    while d != project and os.path.isdir(d) and not os.listdir(d):
                        os.rmdir(d)
                        d = os.path.dirname(d)
            continue
        if exists:
            with open(dest, encoding="utf-8") as f:
                if f.read() == text:
                    say(f"  =  {rel}")
                    continue
        say(f"  {'~' if exists else '+'}  {rel}")
        if not dry:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "w", encoding="utf-8") as f:
                f.write(text)
    return conflicts


def missing_sources(project, skills, agents):
    miss = []
    for s in skills:
        if not os.path.exists(os.path.join(project, ".claude", "skills", os.path.basename(s), "SKILL.md")):
            miss.append(".claude/skills/" + os.path.basename(s))
    for a in agents:
        if not os.path.exists(os.path.join(project, ".claude", "agents", os.path.basename(a))):
            miss.append(".claude/agents/" + os.path.basename(a))
    return miss


def selftest():
    import tempfile
    fails, ran = 0, 0

    def check(name, ok):
        nonlocal fails, ran
        ran += 1
        if not ok:
            fails += 1
            print(f"  FAIL {name}")

    quiet = lambda *_: None  # noqa: E731
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "fm.md")
        with open(p, "w", encoding="utf-8") as f:
            f.write('---\nname: x-y\ndescription: >\n  첫 줄\n  둘째 "줄"\nmodel: opus\neffort: max\n# 주석: 값 아님\ncolor: red\n---\n본문 name: no\n')
        fm = frontmatter(p)
        check("접힌 설명을 한 줄로 읽는다", fm.get("description") == '첫 줄 둘째 "줄"')
        check("name·model·effort 를 읽는다", (fm.get("name"), fm.get("model"), fm.get("effort")) == ("x-y", "opus", "max"))
        check("본문의 name: 은 읽지 않는다", fm.get("name") == "x-y")
        with open(p, "w", encoding="utf-8") as f:
            f.write('---\nname: q\ndescription: "따옴표 \\"안\\" 설명"\n---\n')
        check("따옴표로 감싼 설명을 푼다", frontmatter(p).get("description") == '따옴표 "안" 설명')

        skills, agents = bundle_entries(["dev-loop"])
        check("묶음에서 스킬과 에이전트를 가른다", len(skills) >= 10 and len(agents) >= 5 and not any(s.endswith("_shared") for s in skills))
        s2, a2 = bundle_entries(["dev-loop", "qa-loop"])
        check("묶음 둘을 합쳐도 겹치지 않는다", len(set(s2)) == len(s2) and len(s2) > len(skills) and len(a2) > len(agents))

        rp = os.path.join(d, "roles.tsv")
        with open(rp, "w", encoding="utf-8") as f:
            f.write("# c\nplan-lead\tmodel-a\thigh\nbuild-lead\tmodel-b\n")
        roles = load_roles(rp)
        files = build(skills, agents, roles, "fd")
        plan_toml = files[".codex/agents/fd-plan-lead.toml"]
        check("역할표의 모델과 effort 를 쓴다", 'model = "model-a"' in plan_toml and 'model_reasoning_effort = "high"' in plan_toml)
        check("역할표에 effort 가 없으면 정본 값을 옮긴다", 'model = "model-b"' in files[".codex/agents/fd-build-lead.toml"]
              and "model_reasoning_effort" in files[".codex/agents/fd-build-lead.toml"])
        other = files[".codex/agents/fd-isolated-adversarial-verifier.toml"]
        check("역할표에 없는 에이전트는 모델을 적지 않는다", "\nmodel = " not in other and "model_reasoning_effort" in other)
        try:
            import tomllib
            ok = all(tomllib.loads(t).get("developer_instructions") for k, t in files.items() if k.endswith(".toml"))
        except ImportError:
            ok = True
        check("만든 toml 이 전부 읽힌다", ok)
        w = files[".agents/skills/feature-plan/SKILL.md"]
        check("래퍼가 정본 경로를 가리키고 표지가 있다", ".claude/skills/feature-plan/SKILL.md" in w and MARK in w and w.startswith("---\nname: feature-plan\n"))
        check("래퍼 설명은 상한을 넘지 않는다", all(0 < len(frontmatter_text(t)) <= DESC_LIMIT for k, t in files.items() if k.endswith("SKILL.md")))
        disp = dispatch_text([t for k, t in files.items() if k.endswith(".toml")], "fd")
        check("대응표에 에이전트가 다 들어간다", "{{" not in disp and all(f"fd-{os.path.basename(a)[:-3]}" in disp for a in agents))
        check("대응표가 역할표의 모델을 보여 준다", "| `plan-lead` | `fd-plan-lead` | model-a | high |" in disp)

        check("역할표의 모르는 이름을 알린다", unknown_roles({"plan-lead": ("m", ""), "nosuch": ("m", "")}) == ["nosuch"])
        check("역할 정의가 지시한 위임은 막지 않는다", "역할 정의가 지시한 위임 외에는" in plan_toml)
        pz = os.path.join(d, "pz")
        os.makedirs(pz)
        apply(pz, build(skills, agents, {}, "zz"), False, False, quiet)
        extra = other_prefix_tomls(pz, agents, build(skills, agents, {}, "fd"))
        check("다른 접두어로 만든 toml 도 해제 대상에 넣는다", ".codex/agents/zz-plan-lead.toml" in extra and len(extra) == len(agents))
        with open(os.path.join(pz, ".codex", "agents", "zz-mine.toml"), "w", encoding="utf-8") as f:
            f.write('name = "zz-mine"\n')
        check("표지 없는 toml 은 해제 대상이 아니다", ".codex/agents/zz-mine.toml" not in other_prefix_tomls(pz, agents, {}))

        proj = os.path.join(d, "proj")
        os.makedirs(proj)
        dpath = os.path.join(proj, DISPATCH)
        check("새 프로젝트에 충돌 없이 쓴다", sync(proj, files, "fd", False, False, quiet) == 0
              and os.path.isfile(os.path.join(proj, ".agents/skills/pr/SKILL.md")) and os.path.isfile(dpath))
        log = []
        sync(proj, files, "fd", False, False, log.append)
        check("두 번째 실행은 아무것도 바꾸지 않는다", all(l.startswith("  =") for l in log))
        qs, qa = bundle_entries(["qa-loop"])
        qfiles = build(qs, qa, {}, "fd")
        sync(proj, qfiles, "fd", False, False, quiet)
        both = open(dpath, encoding="utf-8").read()
        check("묶음을 따로 더해도 대응표에 앞 묶음이 남는다", "fd-plan-lead" in both and "fd-qa-prescan" in both)
        sync(proj, qfiles, "fd", False, True, quiet)
        one = open(dpath, encoding="utf-8").read()
        check("한 묶음을 해제하면 표에서 그 묶음만 빠진다", "fd-plan-lead" in one and "fd-qa-prescan" not in one)
        mine = os.path.join(proj, ".agents/skills/pr/SKILL.md")
        with open(mine, "w", encoding="utf-8") as f:
            f.write("---\nname: pr\ndescription: 손으로 쓴 것\n---\n")
        check("표지 없는 파일은 덮어쓰지 않고 충돌로 센다", sync(proj, files, "fd", False, False, quiet) == 1
              and "손으로 쓴 것" in open(mine, encoding="utf-8").read())
        check("해제는 표지 없는 파일을 남기고 공통 문서까지 지운다", sync(proj, files, "fd", False, True, quiet) == 1
              and os.path.isfile(mine) and not os.path.exists(os.path.join(proj, ".codex")))
        check("dry-run 은 쓰지 않는다", sync(os.path.join(d, "none"), files, "fd", True, False, quiet) == 0 and not os.path.exists(os.path.join(d, "none")))
        check("정본이 링크되지 않았으면 알린다", len(missing_sources(proj, skills, agents)) == len(skills) + len(agents))
    print(f"[codex_adapter] selftest {'PASS' if not fails else 'FAIL'} ({fails} 실패 · {ran}건 돎)")
    return 1 if fails else 0


def frontmatter_text(text):
    m = re.search(r'^description: (".*")$', text, re.M)
    return json.loads(m.group(1)) if m else ""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project")
    ap.add_argument("--bundle", action="append", default=[])
    ap.add_argument("--roles")
    ap.add_argument("--prefix", default="fd", help="Codex 에이전트 이름 앞에 붙일 말(기본 fd)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if not a.project or not a.bundle:
        ap.error("--project 와 --bundle 이 필요하다")
    project = os.path.abspath(os.path.expanduser(a.project))
    if not os.path.isdir(project):
        sys.exit(f"프로젝트 경로가 없다: {project}")
    if project == REPO:
        sys.exit("이 저장소 자신에는 만들지 않는다 — 스킬을 쓸 프로젝트 경로를 준다")
    skills, agents = bundle_entries(a.bundle)
    roles = load_roles(a.roles or os.path.join(project, ".dlp", "codex-roles.tsv"))
    files = build(skills, agents, roles, a.prefix)
    print(f"대상: {project}  (스킬 {len(skills)} · 에이전트 {len(agents)} · 역할표 {len(roles)}줄)")
    for w in unknown_roles(roles):
        print(f"  ⚠ 역할표의 {w!r} 는 이 저장소에 없는 에이전트 이름이다 — 오타인지 확인한다.")
    if a.uninstall:
        files.update(other_prefix_tomls(project, agents, files))
    conflicts = sync(project, files, a.prefix, a.dry_run, a.uninstall)
    if not a.uninstall:
        miss = missing_sources(project, skills, agents)
        if miss:
            print(f"\n⚠ 정본이 프로젝트에 링크되지 않았다({len(miss)}개, 예: {miss[0]}). 먼저 실행한다:")
            print(f"  bash {os.path.relpath(os.path.join(HERE, 'install.sh'))} --project {project}" + "".join(f" --bundle {b}" for b in a.bundle[:1]))
    if conflicts:
        print(f"\n충돌 {conflicts}건 — 위 파일은 그대로 두었다.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
