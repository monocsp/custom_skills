#!/usr/bin/env python3
"""저장소에 개인이나 원본 제품을 식별할 수 있는 흔적이 남았는지 본다.

git 이 추적하는 텍스트 파일을 훑어 아래를 찾는다.
  home    실제 사용자 이름이 든 홈 경로(/Users/<이름>/, /home/<이름>/). 자리표시자 이름은 허용한다.
  email   예시 도메인이 아닌 이메일 주소.
  quote   사용자 발언을 그대로 옮겼다는 표지, 또는 «…» 안의 구어체 말투. 결정은 남기고 발언은 지운다.
  runid   실제 Orca 실행 ID. run_·msg_·task_·ctx_·delivery_ 뒤 16진수 12자리, term_ 뒤 UUID. 0 으로 채운
          자리표시자(run_000000000001, 00000000-0000-4000-8000-000000000001)는 허용한다. 접두어 없는 UUID 는
          fixtures 폴더 안에서만 본다.
  prnum   실제 PR 번호(PR # 뒤 2~5자리). 예시로 쓰는 #123 과 한 자리 번호는 허용한다.
  figma   Figma 노드 ID 로 보이는 값(4~5자리:5~6자리). 예시는 123:456 처럼 짧게 쓴다.
  deny    scripts/scrub/deny.local.txt 에 적은 정규식(한 줄에 하나). 원본 제품의 이름처럼 저장소에
          적어 둘 수 없는 금지어는 여기에 둔다. 파일이 없으면 이 검사는 건너뛰고 그렇다고 알린다.

  check_private.py              걸린 줄을 찍고, 하나라도 있으면 1 로 끝난다
  check_private.py --selftest
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DENY_FILE = os.path.join(HERE, "scrub", "deny.local.txt")
SELF = os.path.relpath(os.path.abspath(__file__), REPO)

HOME_OK = {"x", "me", "you", "name", "user", "username", "runner", "shared", "example", "alice", "bob", "…", "..."}
HOME_RX = re.compile(r"(?<![A-Za-z0-9_.-])/(?:Users|home)/([^/\s\"'`<>$(){}\[\]*\\]+)/")
EMAIL_OK = re.compile(r"@(?:[a-z0-9-]+\.)*(?:example\.(?:com|org|net)|[a-z0-9-]+\.(?:invalid|example|test)|users\.noreply\.github\.com|anthropic\.com|corp\.com|evil\.com)$", re.I)
EMAIL_RX = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
EMAIL_NOT_HOST = re.compile(r"\.(?:png|jpg|jpeg|webp|gif|svg|json|md|py|dart)$", re.I)
SPEECH_RX = re.compile("«[^»]*(?:하자|거같|같고|하도록 해|당연히|짓고있|햇을|빼버리|할게|같거든)[^»]*»|«[^»]*진행해[.!]?»")
QUOTE_RX = re.compile("원문은? «|사용자(?:가)? (?:(?:답은?|선택|지시|결정|요청|확인|승인)(?:했고)?(?: [A-Za-z0-9]{1,3})? ?)?\\(?«")
# 표지 없이 옮긴 구어체. 끝나는 말투는 «…» 의 끝에서만 보고(«구현해줘» 같은 호출 예시와 «…같아야 한다» 는 지나간다),
# 어디에 있든 발언으로밖에 읽히지 않는 말은 안쪽 어디서든 본다.
COLLOQ_RX = re.compile("«[^»]*(?:거든|볼래|말아봐|말아줘|해봐|같아|좋아보여|별로야|ㅇㅇ)[.?!~ ]*»"
                       "|«[^»]*(?:좋아보|진짜 진짜|줘볼래|거든,|같은데 |ㅇㅇ |생각이 ?드는데)[^»]*»")
# 발언을 옮겼다는 서술 뒤 60자 안에 «…» 가 온다. «사용자» 만으로는 절 이름과 선택지 인용까지 걸리고, «물었다» 만으로는
# «검사가 안 물었다» 같은 문장이 걸려서 서술어와 주어로 좁혔다.
SAID_RX = re.compile("(?:메모를 남겼|덧붙였|사용자(?:가|는)?[^«»]{0,30}물었다|사용자 (?:메모|발언|말))[^«»]{0,60}«")
RUNID_RX = re.compile(r"\b(?:run|msg|task|ctx|delivery)_(?!0{6})[0-9a-f]{12}\b")
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
TERM_RX = re.compile(r"\bterm_(?!0{8}-)" + UUID + r"(?![0-9a-f-])")
UUID_RX = re.compile(r"(?<![0-9a-f_-])(?!0{8}-)" + UUID + r"(?![0-9a-f-])")
PRNUM_RX = re.compile(r"PR ?#(?!123\b)[0-9]{2,5}\b")
FIGMA_RX = re.compile(r"(?<![0-9:.])[0-9]{4,5}:[0-9]{5,6}(?![0-9:])")


def findings_in(text, deny, path=""):
    out = []
    in_fixtures = "/fixtures/" in "/" + path
    for no, line in enumerate(text.splitlines(), 1):
        for m in HOME_RX.finditer(line):
            if m.group(1).lower() not in HOME_OK:
                out.append((no, "home", m.group(0)))
        for m in EMAIL_RX.finditer(line):
            if not EMAIL_OK.search(m.group(0)) and not EMAIL_NOT_HOST.search(m.group(0)):
                out.append((no, "email", m.group(0)))
        m = QUOTE_RX.search(line) or SPEECH_RX.search(line) or COLLOQ_RX.search(line) or SAID_RX.search(line)
        if m:
            out.append((no, "quote", line[max(0, m.start() - 20):m.end() + 40].strip()))
        for rx in (RUNID_RX, TERM_RX) + ((UUID_RX,) if in_fixtures else ()):
            for m in rx.finditer(line):
                out.append((no, "runid", m.group(0)))
        for m in PRNUM_RX.finditer(line):
            out.append((no, "prnum", m.group(0)))
        for m in FIGMA_RX.finditer(line):
            out.append((no, "figma", m.group(0)))
        for rx in deny:
            m = rx.search(line)
            if m:
                out.append((no, "deny", m.group(0)))
    return out


def load_deny(path=DENY_FILE):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return [re.compile(s.strip()) for s in f if s.strip() and not s.lstrip().startswith("#")]


def tracked():
    out = subprocess.run(["git", "-C", REPO, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                         capture_output=True, check=True).stdout.decode()
    return [p for p in out.split("\0") if p and p != SELF]


def selftest():
    fails = 0
    cases = [
        ("실제 홈 경로를 잡는다", "cd /Users/jdoe/work", [], ["home"]),
        ("리눅스 홈 경로를 잡는다", "/home/jdoe/x", [], ["home"]),
        ("home 이라는 폴더 이름은 지나간다", "lib/feature/home/ui/a.dart assets/home/x/", [], []),
        ("예약 최상위 도메인은 지나간다", "qa@example.invalid", [], []),
        ("자리표시자 홈 경로는 지나간다", "/Users/me/src /Users/…/app /Users/x/a.md /Users/Shared/y/", [], []),
        ("변수로 쓴 경로는 지나간다", "/Users/$USER/x /Users/<name>/x", [], []),
        ("실제 이메일을 잡는다", "mail jdoe@acme.io now", [], ["email"]),
        ("예시 이메일은 지나간다", "a@example.com b@users.noreply.github.com", [], []),
        ("파일 이름의 @2x 는 이메일이 아니다", "icon@2x.png", [], []),
        ("발언 인용 표지를 잡는다", "2026-01-01 사용자 결정 «이렇게 하자» 로 정했다", [], ["quote"]),
        ("괄호 안 인용 표지를 잡는다", "사용자 결정(«빼자»)으로", [], ["quote"]),
        ("원문 표지를 잡는다", "원문은 «…» 이다", [], ["quote"]),
        ("선택지 기호가 낀 인용 표지를 잡는다", "사용자 답 a «맡긴다» · 사용자 결정 T3 «맡긴다»", [], ["quote"]),
        ("표지 없이 옮긴 구어체 발언을 잡는다", "그때 «다음 PR 부터 적용하자» 고 했다", [], ["quote"]),
        ("트리거 문구 예시는 지나간다", "«구현해줘» · «정리해» 라고 하면 발동한다", [], []),
        ("용어 강조는 지나간다", "«옛 규칙» 절을 따른다. 사용자 결정으로 정했다. in 파일의 사용자 원문 절", [], []),
        ("끝이 구어체인 발언을 잡는다", "그때 «이건 의미없다고 보거든» 이라는 말이 있었다", [], ["quote"]),
        ("물음꼴 발언을 잡는다", "«따로 모아둘 수 있게 해줘볼래?» 에 따라 만들었다", [], ["quote"]),
        ("발언으로만 읽히는 말이 든 «» 를 잡는다", "«위험이 큰 것만 하는게 좋아보여 그렇게 가» 로 좁혔다", [], ["quote"]),
        ("«같아야 한다» 는 지나간다", "«바이트가 같아야 만든다» 규칙 · «진짜 잠갔나» 축", [], []),
        ("절 이름에 든 «…는데» 는 지나간다", "«기획서에는 적혀 있지 않았는데 추가로 작업한 사항» 절", [], []),
        ("물었다는 서술 뒤의 «» 를 잡는다", "2026-01-01 에 사용자가 물었다. «이 방법은 어떤가»", [], ["quote"]),
        ("메모를 남겼다는 서술 뒤의 «» 를 잡는다", "고르며 메모를 남겼다: «나중에 비교할 수 있게»", [], ["quote"]),
        ("사용자 메모 표지를 잡는다", "사용자 메모 «나중에 비교» 에 따라", [], ["quote"]),
        ("사용자가 고른 선택지 이름과 절 이름은 지나간다", "사용자가 고른 선택지 «xhigh 로 통일» · 사용자 결정, 정본 «검증 시작 조건»", [], []),
        ("60자 넘게 떨어진 «» 는 지나간다", "그렇게 덧붙였다. " + "가" * 61 + " «절 이름»", [], []),
        ("주어 없는 «물었다» 는 지나간다", "검사가 안 물었다). «어느 단계가 무는가» 가 관측된다", [], []),
        ("실제 실행 ID 를 잡는다", "run_1a2b3c4d5e6f ctx_deadbeef0001 msg_a1b2c3d4e5f6", [], ["runid", "runid", "runid"]),
        ("task·delivery ID 를 잡는다", "task_0123456789ab delivery_fedcba987654", [], ["runid", "runid"]),
        ("0 으로 채운 ID 는 지나간다", "run_000000000001 ctx_000000000005 task_00000000aaaa", [], []),
        ("짧은 예시 ID 와 변수 이름은 지나간다", "run_abc123 ctx_def456 run_manifest task_result_path", [], []),
        ("term_ 뒤 UUID 를 잡는다", "term_12345678-1234-4234-8234-123456789abc", [], ["runid"]),
        ("0 으로 채운 term_ 은 지나간다", "term_00000000-0000-4000-8000-000000000001", [], []),
        ("fixtures 안의 UUID 를 잡는다", '"id": "12345678-1234-4234-8234-123456789abc"', [], ["runid"], "a/fixtures/orca/x.json"),
        ("fixtures 안의 0 으로 채운 UUID 는 지나간다", '"id": "00000000-0000-4000-8000-000000000001"', [], [], "a/fixtures/orca/x.json"),
        ("fixtures 밖의 UUID 는 지나간다", 'sid = "11111111-2222-3333-4444-555555555555"', [], [], "a/scripts/x.py"),
        ("실제 PR 번호를 잡는다", "PR #987 머지 전 · PR#4321 격리 검증", [], ["prnum", "prnum"]),
        ("예시 PR 번호는 지나간다", "PR #123 · PR #3 · 색 #433b37 · 이슈 #987", [], []),
        ("PR #1234 는 예시가 아니다", "PR #1234", [], ["prnum"]),
        ("Figma 노드 ID 를 잡는다", '"ref": "9876:54321" · 시안 12345:678901', [], ["figma", "figma"]),
        ("짧은 예시 노드 ID 와 시각은 지나간다", "123:456 · 12:34:56 · 2026-01-01T01:40:12Z · 1080:1920 · 127.0.0.1:18080", [], []),
        ("금지어를 잡는다", "see acme-api", [re.compile("acme")], ["deny"]),
        ("금지어가 없으면 지나간다", "see my-app", [re.compile("acme")], []),
    ]
    for name, text, deny, want, *path in cases:
        got = [k for _, k, _ in findings_in(text, deny, *path)]
        if got != want:
            fails += 1
            print(f"  FAIL {name}: {got} != {want}")
    print(f"[check_private] selftest {'PASS' if not fails else 'FAIL'} ({fails} 실패 · {len(cases)}건 돎)")
    return 1 if fails else 0


def main():
    if "--selftest" in sys.argv:
        return selftest()
    deny = load_deny()
    if deny is None:
        print(f"[check_private] 금지어 파일이 없어 deny 검사를 건너뛴다: {os.path.relpath(DENY_FILE, REPO)}")
    hits = 0
    for p in tracked():
        try:
            with open(os.path.join(REPO, p), encoding="utf-8") as f:
                text = f.read()
        except (UnicodeDecodeError, FileNotFoundError, IsADirectoryError):
            continue
        for no, kind, what in findings_in(text, deny or [], p):
            hits += 1
            print(f"{p}:{no}: {kind}: {what}")
    print(f"[check_private] {'PASS' if not hits else 'FAIL'} ({hits}건)")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
