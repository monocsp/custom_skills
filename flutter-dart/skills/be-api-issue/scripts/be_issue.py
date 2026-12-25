#!/usr/bin/env python3
"""be_issue — 서버에 API 를 요청하는 이슈를 «계약 파일 하나» 에서 만들고 검사한다.

왜 있나. 이 도구 없이 쓴 서버 요청 이슈는 본문이 지나치게 길었고 API 계약, 구현 후보, 결정 이력이 한 본문에 섞였다.
사람이 읽는 본문은 요약으로 줄이고 규범은 contract.json 하나에 둔다. 이 도구는 그 계약이 안에서 어긋나지 않는지,
검사가 실제로 무엇을 보는지(변형을 넣으면 빨개지는지), 본문이 계약과 같은지를 기계로 확인한다.
형식의 정본은 ../references/contract-format.md 와 ../references/issue-template.md 다.

사용법
  be_issue.py init <id> --feature <f> --be-repo <서버 저장소> [--size small|full] [--be-ref ref]
                    (round.json 에 be_ref(기본 origin/dev)와 그 sha 를 be_commit 으로 적는다. ref 를 못 구하면
                     HEAD 를 쓰고 be_ref 를 "HEAD" 로 적는다. git 저장소가 아니면 둘 다 null)
  be_issue.py selfcheck <contract.json>
  be_issue.py lint <issue.md> --contract <contract.json> [--size small|full]     (기본 full)
  be_issue.py scan <파일…>
  be_issue.py mock <contract.json> [--port N]          (127.0.0.1, 0 이면 빈 포트)
  be_issue.py probe <contract.json> --base <주소> [--out result.json]
                    (주소에는 base_path 를 넣지 않는다. 토큰은 auth.token_env 환경변수)
  be_issue.py evidence <contract.json> <result.json>
  be_issue.py publish <round.json> [--apply] [--repo owner/name] [--gh 실행파일] [--assignee A] [--label L]
                    (gh 는 환경변수 BE_ISSUE_GH 로도 바꿀 수 있다. --apply 가 없으면 미리 보기)
  be_issue.py --selftest

폴더 (저장소 루트 기준. 환경변수로 바꾼다. init 은 고른 계약 폴더를 round.json 의 issue_dir 에 적고 publish 가 그것을 읽는다)
  BE_ISSUE_PRIVATE_DIR   깃에 올리지 않는 작업 폴더. 기본 docs/designs. 회차 기록은 <이 폴더>/handoff/be-issue-<id>/ 에 둔다.
                         scan 의 S-DESIGNS 도 이 폴더를 잡는다. 개발 루프(.dlp/config.json)의 private_dir 을 바꾼 프로젝트는 같은 값을 준다
  BE_ISSUE_DIR           커밋하는 계약 묶음의 부모 폴더. 기본 docs/be-handoff/issues. 계약은 <이 폴더>/<id>/ 에 둔다

종료코드: 0 통과 · 1 결함 · 2 사용법, 입력 파일, 환경(연결·git·gh) 오류.
모든 명령의 끝 줄은 «::be-issue:: {JSON}» 한 줄이다. 판정은 그 줄만 읽는다.
계약 검증에 실패하면 selfcheck 와 publish 는 결함(1)이고, lint·mock·probe·evidence 는 입력 오류(2)다.

판정에서 알아 둘 것
  - lint: 답 없는 질문은 «정해야 할 것» 에 있어야 한다. owner 가 app 이고 blocks 가 빈 질문은 없어도 된다.
  - selfcheck: x-source 가 없는 schemas 의 칸을 unsourced 로 알린다(경고, 종료코드에 안 든다).
  - probe: probe 조건이 0개면 확인한 것이 없으므로 결함(1, E-PROBE-NONE)이다.
  - evidence: 조건 밖 단계(probe 조건을 가리키지 않는 단계)가 통과하지 못했으면 초안에 그 목록과 전체 ok 를 적는다.
  - publish: contract.json, issue.md, appendix.md, 제목을 scan 한다. 같은 표지의 이슈는 GitHub 검색과
    최근 이슈 50건의 본문 두 곳에서 찾는다.

이 도구가 보지 못하는 것
  - 목 서버와 검사가 같은 계약을 읽는다. 계약이 앱의 요구를 맞게 담았는지는 보지 못한다.
  - selfcheck 의 변형은 응답 한 곳을 바꾼 것이다. 여러 단계에 걸친 상태 결함은 equals 로 이어 본 만큼만 잡힌다.
    «저장을 무시하는 서버» 변형은 equals 가 있는 조회를 다른 요청 뒤에 다시 보냈거나(메서드 무관),
    성공한 쓰기 뒤에 GET 단계가 있을 때만 만든다. 조회 단계가 아예 없으면 모른다.
    앞뒤 조회의 목 응답이 같으면 변형 대신 blind_readbacks 경고로 알린다(종료코드에 안 든다).
  - 시각 경계, 다른 계정, 동시 요청, 실제 기기는 probe 로 만들 수 없다.
  - lint 는 수용 조건의 번호만 대조한다. 조건 글과 예시 JSON 이 계약과 같은지는 보지 않는다.
  - scan 은 모양만 본다. 사람 이름, 40자 미만의 비밀값, 낱말처럼 생긴 비밀값은 놓친다.
    http(s) 주소 안의 토막은 질의에 token=, key=, secret=, signature=, sig= 가 없으면 비밀값으로 보지 않는다.
  - publish 는 본문에 건 고정 주소가 서버 쪽에서 열리는지(커밋을 푸시했는지) 보지 않는다.
    같은 표지의 이슈가 최근 50건 밖에 있고 GitHub 검색 색인에도 없으면 놓친다(round.json 의 issue_url 이 있으면 다시 만들지 않는다).
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import datetime
import functools
import http.client
import io
import json
import os
import re
import shutil
import signal
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TAG = "::be-issue:: "
BT = chr(96)                        # 백틱
FENCE_RE = re.compile(r"^ {0,3}(" + BT + r"{3,}|~{3,})[ \t]*(.*)$")

CHECKLIST_KEYS = (
    "path-method", "delivery", "field-shape", "null-missing", "missing-server-field", "enum", "flow-version",
    "list-order-page", "list-vs-detail", "save-unit", "idempotency", "error-response", "server-copy",
    "time-format", "request-strictness", "auth-header", "device-values",
)
CHECK_STATES = ("decided", "assumed", "question", "na")
VERIFY = ("probe", "server-test", "app", "manual")
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
TYPES = ("object", "array", "string", "integer", "number", "boolean", "null")
SCHEMA_WORDS = ("type", "properties", "required", "items", "enum", "const", "nullable", "format",
                "minItems", "minimum", "maximum", "additionalProperties", "$ref")
# x-source·x-owner 는 검사에 쓰지 않는 설명 칸이다. 값만 본다.
X_WORDS = {"x-source": ("plan", "design", "app", "guess"), "x-owner": ("server", "app", "device")}
TOP_KEYS = ("schema", "round", "feature", "title", "status", "version", "base_path", "auth", "envelope",
            "criteria", "schemas", "steps", "checklist", "open_questions")
STEP_KEYS = {"step": ("id", "title", "criteria", "request", "expect", "capture", "mock", "needs"),
             "request": ("method", "path", "auth", "query", "body", "headers"),
             "expect": ("status", "body_schema", "equals", "error"),
             "mock": ("status", "body")}
AC_RE = re.compile(r"^AC-\d{2,}$")
Q_RE = re.compile(r"^Q\d+$")
NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
VAR_RE = re.compile(r"\{\{(.*?)\}\}")

CONTRACT_CODES = {
    "E-TOP-MISSING": "최상위 칸이 없다",
    "E-TOP-VALUE": "최상위 칸의 값이 틀렸다",
    "E-TOP-STATUS": "status 가 proposed·agreed 가 아니다",
    "E-AUTH": "auth 가 {type: bearer, token_env} 모양이 아니다",
    "E-AC-SHAPE": "수용 조건의 모양이 틀렸거나 하나도 없다",
    "E-AC-ID": "수용 조건 번호 형식(AC-01)이 틀렸다",
    "E-AC-DUP": "수용 조건 번호가 겹친다",
    "E-AC-VERIFY": "verify 값이 틀렸다",
    "E-AC-HOW": "probe 가 아닌 조건에 how 가 없다",
    "E-AC-UNCOVERED": "probe 조건을 가리키는 단계가 없다",
    "E-SCHEMA-KEYWORD": "지원하지 않는 스키마 낱말이 있다",
    "E-SCHEMA-VALUE": "스키마 낱말의 값이 틀렸다",
    "E-SCHEMA-REF": "$ref 가 틀렸거나 없는 것을 가리키거나 자기를 돈다",
    "E-STEP-SHAPE": "단계의 모양이 틀렸거나 모르는 칸이 있다",
    "E-STEP-DUP": "단계 id 가 겹친다",
    "E-STEP-AC": "단계가 없는 수용 조건 번호를 가리킨다",
    "E-STEP-STATUS": "expect.status 가 숫자(또는 숫자 배열)가 아니다",
    "E-STEP-MOCK": "mock 의 status·body 가 없거나 틀렸다",
    "E-CAP-FORM": "capture 가 {이름: 경로} 모양이 아니다",
    "E-VAR-UNBOUND": "{{이름}} 이 앞 단계에서 잡히지 않았다",
    "E-CHK-MISSING": "checklist 에 빠진 키가 있다",
    "E-CHK-UNKNOWN": "checklist 에 모르는 키가 있다",
    "E-CHK-STATE": "checklist 의 state 가 틀렸다",
    "E-CHK-NOTE": "checklist 의 note 가 비었다",
    "E-CHK-QREF": "question 인 checklist 의 note 에 실재하는 질문 번호가 없다",
    "E-Q-SHAPE": "open_questions 의 모양이 틀렸다",
    "E-Q-ID": "질문 번호 형식(Q1)이 틀렸다",
    "E-Q-DUP": "질문 번호가 겹친다",
    "E-Q-OWNER": "질문의 owner 가 server·app·both 가 아니다",
    "E-Q-BLOCKS": "blocks 가 없는 수용 조건 번호를 가리킨다",
}

PROBE_CODES = {
    "E-PROBE-NONE": "probe 로 확인하는 조건이 0개다",
}

SECTIONS = ("요약", "만들 것", "화면과 값", "요청과 응답 예시", "범위 밖과 바뀌면 안 되는 것", "정해진 것",
            "정해야 할 것", "수용 조건", "확인하는 방법", "참고")
SMALL_SECTIONS = ("요약", "만들 것", "요청과 응답 예시", "범위 밖과 바뀌면 안 되는 것", "수용 조건", "확인하는 방법")
BODY_LIMIT = {"full": 8000, "small": 3000}
SUMMARY_LIMIT = 500
MARKER_RE = re.compile(r"^<!--\s*be-issue:(\S+)\s+contract:v(\d+)\s*-->\s*$")
INSERT_MARK = "← 여기에 넣어 주세요"

LINT_CODES = {
    "E-LINT-MARKER": "맨 위에 표지 주석이 없다",
    "E-LINT-MARKER-MATCH": "표지의 회차 id 나 판이 계약과 다르다",
    "E-LINT-SECTION-MISSING": "필수 절이 없다",
    "E-LINT-SECTION-ORDER": "절의 순서가 양식과 다르거나 같은 절이 두 번 있다",
    "E-LINT-LEN-BODY": "본문 글자 수가 상한을 넘었다",
    "E-LINT-LEN-SUMMARY": "요약 절이 500자를 넘었다",
    "E-LINT-AC-TABLE": "수용 조건 절에 «번호·확인 방법·기대 결과» 표가 없다",
    "E-LINT-AC-SET": "수용 조건 표의 번호가 계약과 다르다",
    "E-LINT-AC-CELL": "확인 방법이나 기대 결과 칸이 비었다",
    "E-LINT-Q": "«정해야 할 것» 절이 없거나 질문 번호가 빠졌다",
}
LINT_WARNINGS = {
    "W-LINT-ASSUMED": "계약에 가정·질문이 있는데 본문에 «추정» 이나 질문 번호가 없다",
    "W-LINT-MARK-OUTSIDE": "«← 여기에 넣어 주세요» 표시가 jsonc 블록 밖에 있다",
    "W-LINT-SECTION-UNKNOWN": "양식에 없는 절이 있다",
    "W-LINT-BLOCKED-NOTE": "답이 없으면 막히는 질문이 있는데 요약에 «협의가 먼저 필요» 로 시작하는 말이 없다",
}
SCAN_CODES = {
    "S-MENTION": "@멘션",
    "S-MAIL": "메일 주소",
    "S-JWT": "JWT 모양",
    "S-SECRET": "긴 비밀값 모양",
    "S-LOCALPATH": "로컬 경로",
    "S-DESIGNS": "깃에 올리지 않는 작업 폴더(기본 docs/designs) 경로",
    "S-FILEURL": "file 주소",
}
DIR_ENV = {"BE_ISSUE_PRIVATE_DIR": "docs/designs", "BE_ISSUE_DIR": "docs/be-handoff/issues"}


class InputError(Exception):
    """사용법이나 입력 파일 오류(종료 2)."""


class EnvError(Exception):
    """연결, git, gh 같은 환경 오류(종료 2). 검사 실패와 섞지 않는다."""


# ---------------------------------------------------------------- 공통
def rel_dir(value):
    """저장소 루트 기준 상대 폴더로 다듬는다. 절대경로나 .. 이 든 값은 None."""
    parts = [p for p in str(value).replace("\\", "/").split("/") if p and p != "."]
    if not parts or ".." in parts or str(value).startswith(("/", "~")):
        return None
    return "/".join(parts)


def env_dir(name):
    """DIR_ENV 의 폴더. 환경변수가 비었으면 기본값이다."""
    raw = os.environ.get(name) or DIR_ENV[name]
    value = rel_dir(raw)
    if not value:
        raise InputError(f"{name} 은 저장소 루트 기준 상대 폴더여야 한다: {raw}")
    return value


def emit(command, ok, **extra):
    print(TAG + json.dumps({"ok": ok, "command": command, **extra}, ensure_ascii=False), flush=True)


def read_text(path):
    try:
        return Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"파일을 읽지 못했다: {path} ({type(e).__name__})")


def read_json(path):
    try:
        return json.loads(read_text(path))
    except ValueError as e:
        raise InputError(f"JSON 이 아니다: {path} ({e})")


def write_json(path, data):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def short(value, limit=80):
    text = json.dumps(value, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + "…"


def json_equal(a, b):
    """JSON 값 비교. 참·거짓과 1·0 은 다른 값이다."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, dict):
        return isinstance(b, dict) and a.keys() == b.keys() and all(json_equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return isinstance(b, list) and len(a) == len(b) and all(json_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, (int, float)):
        return isinstance(b, (int, float)) and a == b
    return type(a) is type(b) and a == b


def get_path(obj, dotted):
    """data.payload.items.0.name 같은 경로. (있는가, 값)."""
    for part in dotted.split("."):
        if isinstance(obj, dict) and part in obj:
            obj = obj[part]
        elif isinstance(obj, list) and part.isdigit() and int(part) < len(obj):
            obj = obj[int(part)]
        else:
            return False, None
    return True, obj


def var_names(value):
    if isinstance(value, str):
        return [m.strip() for m in VAR_RE.findall(value)]
    if isinstance(value, dict):
        return [n for k, v in value.items() for n in var_names(k) + var_names(v)]
    if isinstance(value, list):
        return [n for v in value for n in var_names(v)]
    return []


def substitute(value, bound):
    if isinstance(value, str):
        whole = VAR_RE.fullmatch(value)
        if whole:                                   # 문자열 전체가 이름 하나면 형을 지킨다
            return bound[whole.group(1).strip()]
        return VAR_RE.sub(lambda m: str(bound[m.group(1).strip()]), value)
    if isinstance(value, dict):
        return {k: substitute(v, bound) for k, v in value.items()}
    if isinstance(value, list):
        return [substitute(v, bound) for v in value]
    return value


def expected_statuses(step):
    status = step["expect"]["status"]
    return status if isinstance(status, list) else [status]


# ---------------------------------------------------------------- 스키마
def ref_name(ref):
    prefix = "#/schemas/"
    return ref[len(prefix):] if isinstance(ref, str) and ref.startswith(prefix) else None


def schema_chain(schema, schemas):
    """자기와 $ref 로 이어지는 스키마들."""
    chain, seen = [schema], set()
    while "$ref" in schema:
        name = ref_name(schema["$ref"])
        if name in seen or name not in schemas:
            break
        seen.add(name)
        schema = schemas[name]
        chain.append(schema)
    return chain


def check_schema(schema, where, schemas, err):
    """계약에 적힌 스키마 자체의 검사."""
    if not isinstance(schema, dict):
        err("E-SCHEMA-VALUE", f"{where}: 스키마가 객체가 아니다")
        return
    for key, val in schema.items():
        at = f"{where}.{key}"
        if key in X_WORDS:
            if val not in X_WORDS[key]:
                err("E-SCHEMA-VALUE", f"{at}: {'·'.join(X_WORDS[key])} 가운데 하나여야 한다")
        elif key not in SCHEMA_WORDS:
            err("E-SCHEMA-KEYWORD", f"{at}: 지원하지 않는 낱말")
        elif key == "type":
            types = val if isinstance(val, list) else [val]
            if not types or any(t not in TYPES for t in types):
                err("E-SCHEMA-VALUE", f"{at}: 모르는 형")
        elif key == "properties":
            if not isinstance(val, dict):
                err("E-SCHEMA-VALUE", f"{at}: 객체여야 한다")
            else:
                for name, sub in val.items():
                    check_schema(sub, f"{at}.{name}", schemas, err)
        elif key == "required":
            if not isinstance(val, list) or any(not isinstance(x, str) for x in val):
                err("E-SCHEMA-VALUE", f"{at}: 문자열 배열이어야 한다")
        elif key == "items":
            check_schema(val, at, schemas, err)
        elif key == "enum":
            if not isinstance(val, list) or not val:
                err("E-SCHEMA-VALUE", f"{at}: 빈 배열이 아닌 배열이어야 한다")
        elif key == "nullable":
            if not isinstance(val, bool):
                err("E-SCHEMA-VALUE", f"{at}: true·false 여야 한다")
        elif key == "format":
            if val not in ("date-time", "date"):
                err("E-SCHEMA-VALUE", f"{at}: date-time·date 만 된다")
        elif key == "minItems":
            if not isinstance(val, int) or isinstance(val, bool) or val < 0:
                err("E-SCHEMA-VALUE", f"{at}: 0 이상 정수여야 한다")
        elif key in ("minimum", "maximum"):
            if not isinstance(val, (int, float)) or isinstance(val, bool):
                err("E-SCHEMA-VALUE", f"{at}: 숫자여야 한다")
        elif key == "additionalProperties":
            if not isinstance(val, bool):
                check_schema(val, at, schemas, err)
        elif key == "$ref":
            if ref_name(val) not in schemas:
                err("E-SCHEMA-REF", f"{at}: #/schemas/<있는 이름> 이어야 한다")


def null_allowed(schema, schemas):
    for s in schema_chain(schema, schemas):
        types = s.get("type")
        if (s.get("nullable") is True or types == "null" or (isinstance(types, list) and "null" in types)
                or ("const" in s and s["const"] is None) or ("enum" in s and None in s["enum"])):
            return True
    return False


def type_is(value, name):
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    if name == "string":
        return isinstance(value, str)
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if name == "boolean":
        return isinstance(value, bool)
    return value is None


def format_ok(value, fmt):
    try:
        if fmt == "date":
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                return False
            datetime.date.fromisoformat(value)
        else:
            m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})[Tt](\d{2}:\d{2}:\d{2})(\.\d+)?([Zz]|[+-]\d{2}:\d{2})", value)
            if not m:
                return False
            datetime.datetime.fromisoformat(m.group(1) + "T" + m.group(2))
    except ValueError:
        return False
    return True


def validate(schema, value, schemas, path="$", depth=0):
    """[(경로, 이유)]. 빈 목록이면 통과."""
    if depth > 64:
        return [(path, "너무 깊다")]
    if value is None:
        return [] if null_allowed(schema, schemas) else [(path, "널을 허용하지 않는다")]
    errs = []
    if "$ref" in schema:
        errs += validate(schemas[ref_name(schema["$ref"])], value, schemas, path, depth + 1)
    types = schema.get("type")
    if types is None:       # type 을 안 적어도 칸·항목 규칙이 있으면 그 모양이어야 한다(조용히 통과시키지 않는다)
        if "properties" in schema or "required" in schema:
            types = "object"
        elif "items" in schema or "minItems" in schema:
            types = "array"
    if types is not None:
        types = types if isinstance(types, list) else [types]
        if not any(type_is(value, t) for t in types):
            return errs + [(path, f"형이 {'·'.join(types)} 가 아니다: {short(value, 40)}")]
    if "enum" in schema and not any(json_equal(value, x) for x in schema["enum"]):
        errs.append((path, f"enum 밖의 값: {short(value, 40)}"))
    if "const" in schema and not json_equal(value, schema["const"]):
        errs.append((path, f"const 와 다르다: {short(value, 40)}"))
    if "format" in schema and isinstance(value, str) and not format_ok(value, schema["format"]):
        errs.append((path, f"{schema['format']} 형식이 아니다: {short(value, 40)}"))
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errs.append((f"{path}.{key}", "필수 칸이 없다"))
        for key, sub in value.items():
            if key in props:
                errs += validate(props[key], sub, schemas, f"{path}.{key}", depth + 1)
            elif schema.get("additionalProperties") is False:
                errs.append((f"{path}.{key}", "선언하지 않은 칸"))
            elif isinstance(schema.get("additionalProperties"), dict):
                errs += validate(schema["additionalProperties"], sub, schemas, f"{path}.{key}", depth + 1)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errs.append((path, f"{schema['minimum']} 보다 작다"))
        if "maximum" in schema and value > schema["maximum"]:
            errs.append((path, f"{schema['maximum']} 보다 크다"))
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errs.append((path, f"항목이 {schema['minItems']}개보다 적다"))
        if "items" in schema:
            for i, sub in enumerate(value):
                errs += validate(schema["items"], sub, schemas, f"{path}.{i}", depth + 1)
    return errs


# ---------------------------------------------------------------- 계약
def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def validate_contract(c):
    """[(코드, 설명)]. 빈 목록이면 통과."""
    errs = []

    def err(code, msg):
        errs.append((code, msg))

    if not isinstance(c, dict):
        return [("E-TOP-MISSING", "계약이 객체가 아니다")]
    missing = [k for k in TOP_KEYS if k not in c]
    if missing:
        return [("E-TOP-MISSING", "없는 칸: " + ", ".join(missing))]
    if c["schema"] != 1:
        err("E-TOP-VALUE", "schema 는 1 이다")
    for k in ("round", "feature", "title", "envelope"):      # 값이 비어도 아래 검사는 이어서 한다
        if not _text(c[k]):
            err("E-TOP-VALUE", f"{k} 가 비었다")
    if not _int(c["version"]) or c["version"] < 1:
        err("E-TOP-VALUE", "version 은 1 이상 정수다")
    if not isinstance(c["base_path"], str):
        err("E-TOP-VALUE", "base_path 의 형이 틀렸다")
    for k, kind in (("criteria", list), ("schemas", dict), ("steps", list), ("checklist", dict), ("open_questions", list)):
        if not isinstance(c[k], kind):
            err("E-TOP-VALUE", f"{k} 의 형이 틀렸다")
    if any(msg.endswith("의 형이 틀렸다") for _, msg in errs):
        return errs                                  # 칸의 형이 다르면 아래 검사를 할 수 없다
    if c["status"] not in ("proposed", "agreed"):
        err("E-TOP-STATUS", "status 는 proposed 나 agreed 다")
    auth = c["auth"]
    if not isinstance(auth, dict) or auth.get("type") != "bearer" or not _text(auth.get("token_env")):
        err("E-AUTH", "auth 는 {type: bearer, token_env: 이름} 이다")

    ac = {}
    if not c["criteria"]:
        err("E-AC-SHAPE", "수용 조건이 하나도 없다")
    for i, item in enumerate(c["criteria"]):
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not _text(item.get("text")):
            err("E-AC-SHAPE", f"criteria[{i}]: id 와 text 가 있어야 한다")
            continue
        cid = item["id"]
        if not AC_RE.match(cid):
            err("E-AC-ID", cid)
        if cid in ac:
            err("E-AC-DUP", cid)
        ac[cid] = item
        if item.get("verify") not in VERIFY:
            err("E-AC-VERIFY", f"{cid}: {short(item.get('verify'))}")
        elif item["verify"] != "probe" and not _text(item.get("how")):
            err("E-AC-HOW", f"{cid}: verify={item['verify']} 는 how 가 필수다")

    schemas = c["schemas"]
    for name, sch in schemas.items():
        check_schema(sch, f"schemas.{name}", schemas, err)
        seen, cur = {name}, sch
        while isinstance(cur, dict) and "$ref" in cur:
            nxt = ref_name(cur["$ref"])
            if nxt in seen:
                err("E-SCHEMA-REF", f"schemas.{name}: $ref 가 자기를 돈다")
                break
            seen.add(nxt)
            cur = schemas.get(nxt)

    step_ids, captured, covered = set(), set(), set()
    for i, st in enumerate(c["steps"]):
        where = f"steps[{i}]"
        if not isinstance(st, dict):
            err("E-STEP-SHAPE", f"{where}: 객체가 아니다")
            continue
        where = st["id"] if _text(st.get("id")) else where
        unknown = [k for k in st if k not in STEP_KEYS["step"]]
        for part in ("request", "expect", "mock"):
            if isinstance(st.get(part), dict):
                unknown += [f"{part}.{k}" for k in st[part] if k not in STEP_KEYS[part]]
        if unknown:
            err("E-STEP-SHAPE", f"{where}: 모르는 칸 {', '.join(unknown)}")
        if not _text(st.get("id")):
            err("E-STEP-SHAPE", f"{where}: id 가 없다")
        elif st["id"] in step_ids:
            err("E-STEP-DUP", st["id"])
        else:
            step_ids.add(st["id"])
        refs = st.get("criteria")
        if not isinstance(refs, list):
            err("E-STEP-SHAPE", f"{where}: criteria 는 배열이다")
            refs = []
        for ref in refs:
            if not isinstance(ref, str) or ref not in ac:
                err("E-STEP-AC", f"{where}: {short(ref)}")
            else:
                covered.add(ref)
        req = st.get("request")
        if (not isinstance(req, dict) or req.get("method") not in METHODS or not _text(req.get("path"))
                or not isinstance(req.get("auth"), bool) or not isinstance(req.get("query") or {}, dict)
                or not isinstance(req.get("headers") or {}, dict)):
            err("E-STEP-SHAPE", f"{where}: request 는 method, path, auth, query, body 다")
            req = {}
        exp = st.get("expect")
        if not isinstance(exp, dict):
            err("E-STEP-SHAPE", f"{where}: expect 가 없다")
            exp = {}
        else:
            status = exp.get("status")
            values = status if isinstance(status, list) else [status]
            if not values or not all(_int(v) and 100 <= v <= 599 for v in values):
                err("E-STEP-STATUS", f"{where}: {short(status)}")
            if exp.get("body_schema") is not None:
                check_schema(exp["body_schema"], f"{where}.body_schema", schemas, err)
            if not isinstance(exp.get("equals") or {}, dict):
                err("E-STEP-SHAPE", f"{where}: equals 는 {{경로: 값}} 이다")
                exp = dict(exp, equals=None)
            if exp.get("error") is not None and not _text(exp.get("error")):
                err("E-STEP-SHAPE", f"{where}: error 는 코드 문자열이다")
        mock = st.get("mock")
        if not isinstance(mock, dict) or not _int(mock.get("status")) or not 100 <= mock["status"] <= 599 or "body" not in mock:
            err("E-STEP-MOCK", where)
        for name in var_names([req.get("path"), req.get("query"), req.get("body"), exp.get("equals")]):
            if name not in captured:
                err("E-VAR-UNBOUND", f"{where}: {{{{{name}}}}}")
        cap = st.get("capture")
        if cap is not None:
            if not isinstance(cap, dict) or not all(NAME_RE.match(k) and _text(v) for k, v in cap.items()):
                err("E-CAP-FORM", where)
            else:
                captured.update(cap)
    for cid, item in ac.items():
        if item.get("verify") == "probe" and cid not in covered:
            err("E-AC-UNCOVERED", cid)

    qids = set()
    for i, q in enumerate(c["open_questions"]):
        if (not isinstance(q, dict) or not isinstance(q.get("id"), str) or not _text(q.get("question"))
                or not isinstance(q.get("blocks", []), list)):
            err("E-Q-SHAPE", f"open_questions[{i}]: id, question, owner, blocks 가 있어야 한다")
            continue
        qid = q["id"]
        if not Q_RE.match(qid):
            err("E-Q-ID", qid)
        if qid in qids:
            err("E-Q-DUP", qid)
        qids.add(qid)
        if q.get("owner") not in ("server", "app", "both"):
            err("E-Q-OWNER", f"{qid}: {short(q.get('owner'))}")
        for ref in q.get("blocks", []):
            if not isinstance(ref, str) or ref not in ac:
                err("E-Q-BLOCKS", f"{qid}: {short(ref)}")

    check = c["checklist"]
    for key in CHECKLIST_KEYS:
        if key not in check:
            err("E-CHK-MISSING", key)
    for key, row in check.items():
        if key not in CHECKLIST_KEYS:
            err("E-CHK-UNKNOWN", key)
            continue
        if not isinstance(row, dict) or row.get("state") not in CHECK_STATES:
            err("E-CHK-STATE", key)
            continue
        if not _text(row.get("note")):
            err("E-CHK-NOTE", key)
        elif row["state"] == "question" and not any(n in qids for n in re.findall(r"Q\d+", row["note"])):
            err("E-CHK-QREF", key)
    return errs


def load_contract(path):
    """(계약, 오류 목록). 파일을 못 읽거나 JSON 이 아니면 InputError."""
    contract = read_json(path)
    return contract, validate_contract(contract)


def require_contract(path):
    contract, errs = load_contract(path)
    if errs:
        for code, msg in errs:
            print(f"  {code} {CONTRACT_CODES[code]}: {msg}")
        raise InputError(f"계약 검증 실패 {len(errs)}건 ({', '.join(sorted({c for c, _ in errs}))})")
    return contract


def probe_ids(contract):
    return [x["id"] for x in contract["criteria"] if x["verify"] == "probe"]


# ---------------------------------------------------------------- 목 서버
def _segments(path):
    return [s for s in path.split("/") if s]


def _segment_match(template, actual):
    if "{{" not in template:
        return template == actual
    pattern = ".+".join(re.escape(p) for p in re.split(r"\{\{.*?\}\}", template))
    return re.fullmatch(pattern, actual) is not None


class MockServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, contract, port=0, verbose=False):
        self.lock = threading.Lock()
        self.verbose = verbose
        self.base = _segments(contract["base_path"])
        self.load(contract["steps"])
        super().__init__(("127.0.0.1", port), _MockHandler)

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)    # HTTPServer 의 이름 조회(getfqdn)를 건너뛴다
        self.server_name, self.server_port = self.server_address[:2]

    def load(self, steps):
        with self.lock:
            self.steps = steps
            self.served = set()

    def pick(self, method, raw_path, authorization):
        segs = [urllib.parse.unquote(s) for s in _segments(urllib.parse.urlsplit(raw_path).path)]
        with self.lock:
            found = []
            if segs[:len(self.base)] == self.base:
                rest = segs[len(self.base):]
                for i, st in enumerate(self.steps):
                    tmpl = _segments(st["request"]["path"])
                    if (st["request"]["method"] == method and len(tmpl) == len(rest)
                            and all(map(_segment_match, tmpl, rest))):
                        found.append((sum("{{" in t for t in tmpl), i))
            if not found:
                return 404, {"statusCode": 404, "error": "MOCK_NO_STEP", "message": "계약에 없는 요청"}
            fewest = min(n for n, _ in found)          # 글자 그대로인 경로가 이름 자리보다 앞선다
            same = [i for n, i in found if n == fewest]
            idx = next((i for i in same if i not in self.served), same[-1])   # 온 순서대로, 다 쓰면 마지막
            st = self.steps[idx]
            if st["request"]["auth"] and not authorization:
                return 401, {"statusCode": 401, "error": "MOCK_UNAUTHORIZED", "message": "Authorization 이 없다"}
            self.served.add(idx)
            return st["mock"]["status"], st["mock"]["body"]


class _MockHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        if self.server.verbose:
            sys.stderr.write("목 " + (fmt % args) + "\n")

    def _serve(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        status, body = self.server.pick(self.command, self.path, self.headers.get("Authorization"))
        data = b"" if body is None or status in (204, 304) else json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _serve


@contextlib.contextmanager
def running_mock(contract, port=0):
    server = MockServer(contract, port)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    try:
        yield server, f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()


# ---------------------------------------------------------------- probe
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None                                  # 3xx 를 그대로 본다. 토큰을 다른 주소로 넘기지 않는다


@functools.lru_cache(maxsize=None)
def _opener(loopback):
    handlers = [_NoRedirect()]
    if loopback:
        handlers.append(urllib.request.ProxyHandler({}))    # 내 기계의 목 서버는 프록시를 거치지 않는다
    return urllib.request.build_opener(*handlers)


def make_opener(base):
    # 한 번 만든 것을 다시 쓴다(만들 때마다 인증서 목록을 읽어 selfcheck 가 느려진다)
    return _opener(urllib.parse.urlsplit(base).hostname in ("127.0.0.1", "localhost", "::1"))


def send(opener, method, url, token, body, extra_headers=None):
    headers = {"Accept": "application/json"}
    for name, val in (extra_headers or {}).items():
        headers[str(name)] = str(val)
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with opener.open(req, timeout=20) as res:
                return res.status, res.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
    except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError) as e:
        # 토큰이 섞일 수 있는 예외 글은 싣지 않는다
        reason = getattr(e, "reason", None)
        raise EnvError(f"연결 실패: {method} {url} ({type(e).__name__}{f': {reason}' if reason else ''})")


def build_url(base, base_path, path, query):
    segs = _segments(base_path) + _segments(path)
    url = base.rstrip("/") + "/" + "/".join(urllib.parse.quote(s, safe=":@,;=") for s in segs)
    pairs = []
    for key, val in (query or {}).items():
        for v in (val if isinstance(val, list) else [val]):
            if v is not None:
                pairs.append((key, json.dumps(v) if isinstance(v, bool) else str(v)))
    return url + ("?" + urllib.parse.urlencode(pairs) if pairs else "")


def check_response(step, contract, status, raw, bound):
    """(실패 이유 목록, 파싱한 본문)."""
    exp, reasons = step["expect"], []
    if status not in expected_statuses(step):
        reasons.append(f"status: 기대 {'·'.join(map(str, expected_statuses(step)))}, 받음 {status}")
    try:
        body, parsed = json.loads(raw.decode("utf-8")), True
    except (ValueError, UnicodeDecodeError):
        body, parsed = None, False
    needs_body = exp.get("body_schema") is not None or exp.get("equals") or exp.get("error")
    if needs_body and not parsed:
        return reasons + ["본문이 JSON 이 아니다"], None
    if exp.get("body_schema") is not None:
        found = validate(exp["body_schema"], body, contract["schemas"])
        reasons += [f"schema {p}: {why}" for p, why in found[:10]]
        if len(found) > 10:
            reasons.append(f"schema: 그 밖에 {len(found) - 10}건")
    for path, want in (exp.get("equals") or {}).items():
        want = substitute(want, bound)
        there, got = get_path(body, path)
        if not there:
            reasons.append(f"equals {path}: 칸이 없다")
        elif not json_equal(want, got):
            reasons.append(f"equals {path}: 기대 {short(want)}, 받음 {short(got)}")
    if exp.get("error"):
        got = body.get("error") if isinstance(body, dict) else None
        if got != exp["error"]:
            reasons.append(f"error: 기대 {short(exp['error'])}, 받음 {short(got)}")
    return reasons, body


def run_steps(contract, base, token, steps=None):
    """단계를 위에서 아래로 한 번씩 보낸다. 단계 결과 목록."""
    opener, bound, results = make_opener(base), {}, []
    for st in contract["steps"] if steps is None else steps:
        req, exp = st["request"], st["expect"]
        row = {"id": st["id"], "title": st.get("title", ""), "criteria": st["criteria"],
               "result": "PASS", "reasons": [], "http_status": None}
        results.append(row)
        used = var_names([req["path"], req.get("query"), req.get("body"), exp.get("equals")])
        lack = sorted({n for n in used if n not in bound})
        if lack:
            row.update(result="SKIP", reasons=[f"앞 단계에서 값을 잡지 못했다: {', '.join(lack)}"])
            continue
        path = "/".join(str(substitute(s, bound)) for s in _segments(req["path"]))
        url = build_url(base, contract["base_path"], path, substitute(req.get("query") or {}, bound))
        status, raw = send(opener, req["method"], url, token if req["auth"] else None,
                           substitute(req.get("body"), bound), req.get("headers"))
        reasons, body = check_response(st, contract, status, raw, bound)
        for name, where in (st.get("capture") or {}).items():
            there, val = get_path(body, where)
            if there and val is not None:
                bound[name] = val
            else:
                bound.pop(name, None)
                reasons.append(f"capture {name}: {where} 에 값이 없다")
        row.update(http_status=status, reasons=reasons, result="FAIL" if reasons else "PASS")
    return results


def criteria_results(contract, step_results):
    out = []
    for item in contract["criteria"]:
        row = {"id": item["id"], "verify": item["verify"], "result": "NOT_PROBE",
               "reasons": [], "how": item.get("how", "")}
        out.append(row)
        if item["verify"] != "probe":
            continue
        mine = [s for s in step_results if item["id"] in s["criteria"]]
        states = {s["result"] for s in mine}
        row["result"] = "FAIL" if "FAIL" in states else "SKIP" if "SKIP" in states or not mine else "PASS"
        row["reasons"] = [f"{s['id']} {r}" for s in mine for r in s["reasons"]]
    return out


def status_banner(contract):
    line = f"계약 {contract['round']} v{contract['version']} · 상태 {contract['status']}"
    if contract["status"] == "proposed":
        line += " — 제안 상태의 계약이다. 완료 증거가 아니다"
    return line


def cmd_probe(a):
    contract = require_contract(a.contract)
    token = os.environ.get(contract["auth"]["token_env"], "")
    if not token and any(s["request"]["auth"] for s in contract["steps"]):
        raise InputError(f"토큰 환경변수 {contract['auth']['token_env']} 가 비었다")
    parts = urllib.parse.urlsplit(a.base)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise InputError(f"--base 는 http(s) 주소여야 한다: {a.base}")
    print(status_banner(contract))
    print(f"주소 {a.base.rstrip('/')} · base_path {contract['base_path']}")
    for st in contract["steps"]:
        if st.get("needs"):
            print(f"  시작 상태 {st['id']}: {st['needs']}")
    steps = run_steps(contract, a.base, token)
    rows = criteria_results(contract, steps)
    for row in rows:
        print(f"{row['id']} {row['result']}" + (f" — {row['verify']}: {row['how']}" if row["result"] == "NOT_PROBE" else ""))
        for reason in row["reasons"]:
            print(f"    {reason}")
    probes = set(probe_ids(contract))
    stray = [s for s in steps if s["result"] != "PASS" and not probes & set(s["criteria"])]
    for s in stray:
        print(f"단계 {s['id']} {s['result']}: {'; '.join(s['reasons'])}")
    count = {k: sum(r["result"] == k for r in rows) for k in ("PASS", "FAIL", "SKIP", "NOT_PROBE")}
    errors = [] if probes else ["E-PROBE-NONE"]          # 확인한 것이 없으면 통과가 아니다
    ok = not (count["FAIL"] or count["SKIP"] or stray or errors)
    for code in errors:
        print(f"  오류 {code} {PROBE_CODES[code]}")
    if a.out:
        try:
            write_json(a.out, {"round": contract["round"], "version": contract["version"],
                               "status": contract["status"], "base": a.base.rstrip("/"),
                               "checked_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                               "ok": ok, "criteria": rows, "steps": steps})
        except OSError as e:
            raise InputError(f"결과를 쓰지 못했다: {a.out} ({type(e).__name__})")
    emit("probe", ok, status=contract["status"], version=contract["version"], counts=count,
         step_failures=[s["id"] for s in stray], errors=errors)
    return 0 if ok else 1


# ---------------------------------------------------------------- selfcheck
_WRONG_TYPES = ("__mutant__", 12345, 1.5, True, {"__mutant__": 1}, ["__mutant__"])


def _edit(body, keys, value=None, delete=False):
    out = copy.deepcopy(body)
    cur = out
    for k in keys[:-1]:
        cur = cur[k]
    if delete:
        del cur[keys[-1]]
    else:
        cur[keys[-1]] = value
    return out


def different(value):
    if isinstance(value, bool):
        return not value
    if isinstance(value, (int, float)):
        return value + 1
    if isinstance(value, str):
        return value + "-mutant"
    if isinstance(value, list):
        return value + ["__mutant__"]
    if isinstance(value, dict):
        return dict(value, __mutant__=1)
    return "__mutant__"


def schema_mutants(schema, body, schemas):
    """mock 본문을 스키마 따라 훑어 (종류, 경로, 바뀐 본문) 을 만든다. 검사기가 빨개지는 변형만 만든다."""
    out, seen = [], set()

    def add(kind, keys, new):
        label = ".".join(map(str, keys))
        if (kind, label) not in seen:
            seen.add((kind, label))
            out.append((kind, label, new))

    def field(sub, value, keys):
        if value is not None:
            if validate(sub, None, schemas):
                add("null", keys, _edit(body, keys, None))
            for wrong in _WRONG_TYPES:
                if type(wrong) is not type(value) and any("형이 " in why for _, why in validate(sub, wrong, schemas)):
                    add("type", keys, _edit(body, keys, wrong))
                    break
            for s in schema_chain(sub, schemas):
                if "enum" in s or "const" in s:
                    other = different(value)
                    if validate(sub, other, schemas):
                        add("enum", keys, _edit(body, keys, other))
        walk(sub, value, keys)

    def walk(sch, value, keys):
        for s in schema_chain(sch, schemas):
            if isinstance(value, dict):
                for key in s.get("required", []):
                    if key in value:
                        add("required", keys + [key], _edit(body, keys + [key], delete=True))
                props = s.get("properties", {})
                extra = s.get("additionalProperties")
                for key, sub_value in value.items():
                    if key in props:
                        field(props[key], sub_value, keys + [key])
                    elif isinstance(extra, dict):
                        field(extra, sub_value, keys + [key])
            elif isinstance(value, list) and value and "items" in s:
                field(s["items"], value[0], keys + [0])

    walk(schema, body, [])
    return out


def _leaf_pairs(value):
    if isinstance(value, dict):
        for k, v in value.items():
            if isinstance(v, (dict, list)):
                yield from _leaf_pairs(v)
            else:
                yield k, v
    elif isinstance(value, list):
        for v in value:
            yield from _leaf_pairs(v)


def _enum_values(node):
    if isinstance(node, dict):
        yield from node.get("enum", []) if isinstance(node.get("enum"), list) else []
        for v in node.values():
            yield from _enum_values(v)
    elif isinstance(node, list):
        for v in node:
            yield from _enum_values(v)


def _positions(value, saved, keys=()):
    """조회 본문에서 이름과 값이 저장 요청과 같은 잎의 자리."""
    items = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
    for k, v in items:
        if isinstance(v, (dict, list)):
            yield from _positions(v, saved, keys + (k,))
        elif any(k == sk and json_equal(v, sv) for sk, sv in saved):
            yield keys + (k,), v


def _same_request(a, b):
    x, y = a["request"], b["request"]
    return (x["method"] == y["method"] and _segments(x["path"]) == _segments(y["path"])
            and json_equal(x.get("query") or {}, y.get("query") or {}))


def stale_readbacks(steps):
    """다른 요청을 사이에 두고 다시 보낸 조회(메서드·경로·질의가 같고 equals 가 있는 단계).
    ({단계 번호: 앞 조회의 mock}, {단계 번호: 목 응답이 같은 앞 조회의 번호}). 둘째는 변형을 만들 수 없는 단계다."""
    stale, blind = {}, {}
    for i, st in enumerate(steps):
        if not st["expect"].get("equals"):
            continue
        between = False
        for j in range(i - 1, -1, -1):
            if not _same_request(steps[j], st):
                between = True
            elif between:                    # 사이의 요청 바로 전 응답: 가장 가까운 것 하나만 본다
                if json_equal(steps[j]["mock"], st["mock"]):
                    blind[i] = j
                else:
                    stale[i] = steps[j]["mock"]
                break
    return stale, blind


def save_ignored_mutants(contract):
    """조회가 사이의 요청을 반영하지 않은 응답을 주는 변형. {단계 번호: 바뀐 mock}.
    앞에 같은 조회가 있으면 메서드와 상관없이 그때 응답을 다시 준다. 없으면 성공한 쓰기 뒤의 GET 만 저장 전 값을 만든다."""
    steps, schemas = contract["steps"], contract["schemas"]
    enums = list(_enum_values([schemas] + [s["expect"].get("body_schema") for s in steps]))
    out, blind = stale_readbacks(steps)
    last_write = None
    for i, st in enumerate(steps):
        req = st["request"]
        if req["method"] != "GET":
            if all(200 <= s < 300 for s in expected_statuses(st)):
                last_write = i
            continue
        if last_write is None or i in out or i in blind:
            continue
        body = st["mock"]["body"]
        before = [p for p in steps[:last_write] if _same_request(p, st)]
        if before:                                   # equals 가 없는 조회도 저장 전 응답으로 바꿔 본다
            old = before[-1]["mock"]["body"]
            if not json_equal(old, body):
                out[i] = {"status": st["mock"]["status"], "body": old}
            continue
        saved = [(k, v) for k, v in _leaf_pairs(steps[last_write]["request"].get("body")) if not var_names(v)]
        changed, schema = body, st["expect"].get("body_schema")
        for keys, value in list(_positions(body, saved)):
            # 저장 전 값은 모양이 맞아야 뜻이 있다. 스키마를 통과하는 다른 값(enum, 널)을 먼저 고른다
            others = [x for x in enums if type(x) is type(value) and not json_equal(x, value)]
            tries = [_edit(changed, keys, x) for x in others + [None, different(value)]]
            changed = next((t for t in tries if schema is None or not validate(schema, t, schemas)), tries[-1])
        if not json_equal(changed, body):
            out[i] = {"status": st["mock"]["status"], "body": changed}
    return out


def step_mutants(contract):
    """probe 단계마다 [(종류, 위치, mock)]."""
    probes, steps = set(probe_ids(contract)), contract["steps"]
    ignored = save_ignored_mutants(contract)
    out = {}
    for i, st in enumerate(steps):
        if not probes & set(st["criteria"]):
            continue
        exp, mock = st["expect"], st["mock"]
        body = mock["body"]
        bad = next(s for s in (500, 599, 598) if s not in expected_statuses(st))
        muts = [("status", str(bad), {"status": bad, "body": body})]

        def add(kind, where, new_body):
            muts.append((kind, where, {"status": mock["status"], "body": new_body}))

        if exp.get("body_schema") is not None:
            for kind, where, new in schema_mutants(exp["body_schema"], body, contract["schemas"]):
                add(kind, where, new)
        for path in exp.get("equals") or {}:
            there, val = get_path(body, path)
            if there:
                keys = []
                cur = body
                for part in path.split("."):
                    keys.append(int(part) if isinstance(cur, list) else part)
                    cur = cur[keys[-1]]
                add("equals", path, _edit(body, keys, different(val)))
        if exp.get("error") and isinstance(body, dict):
            add("error", "error", dict(body, error="__MUTANT_ERROR__"))
        if i in ignored:
            muts.append(("save-ignored", "저장 전 값", ignored[i]))
        out[i] = muts
    return out


def unsourced_fields(schema, where):
    """x-source 가 없는 properties 칸의 경로."""
    out = []
    for name, sub in schema.get("properties", {}).items():
        at = f"{where}.properties.{name}"
        if "x-source" not in sub:
            out.append(at)
        out += unsourced_fields(sub, at)
    for key in ("items", "additionalProperties"):
        if isinstance(schema.get(key), dict):
            out += unsourced_fields(schema[key], f"{where}.{key}")
    return out


def selfcheck(contract):
    steps = contract["steps"]
    unsourced = [p for name, sch in contract["schemas"].items() for p in unsourced_fields(sch, f"schemas.{name}")]
    mock_schema = []
    for st in steps:
        if st["expect"].get("body_schema") is not None:
            found = validate(st["expect"]["body_schema"], st["mock"]["body"], contract["schemas"])
            mock_schema += [f"{st['id']} {p}: {why}" for p, why in found]
    mutants = step_mutants(contract)
    empty = [steps[i]["id"] for i, muts in mutants.items() if not any(m[0] != "status" for m in muts)]
    survived, total, caught, covered = [], 0, 0, set()
    probes = set(probe_ids(contract))
    blind = [f"{steps[i]['id']} ({steps[j]['id']} 과 목 응답이 같다)"
             for i, j in stale_readbacks(steps)[1].items() if probes & set(steps[i]["criteria"])]
    with running_mock(contract) as (server, base):
        original = run_steps(contract, base, "selfcheck-token")
        original_fail = [f"{r['id']} {r['result']}: {'; '.join(r['reasons'])}" for r in original if r["result"] != "PASS"]
        for i, muts in mutants.items():
            if original[i]["result"] != "PASS":      # 원본부터 빨간 단계는 «잡았다» 를 셀 수 없다
                continue
            for kind, where, mock in muts:
                changed = steps[:i] + [dict(steps[i], mock=mock)]
                server.load(changed)
                result = run_steps(contract, base, "selfcheck-token", changed)[i]
                total += 1
                if result["result"] == "FAIL":
                    caught += 1
                    covered |= probes & set(steps[i]["criteria"])
                else:
                    survived.append(f"{steps[i]['id']} {kind} {where}")
    return {"original_fail": original_fail, "mock_schema": mock_schema, "empty_steps": empty,
            "mutants": total, "caught": caught, "survived": survived, "blind_readbacks": blind, "unsourced": unsourced,
            "coverage": {"probe": len(probes), "covered": len(covered), "missing": sorted(probes - covered)}}


def cmd_selfcheck(a):
    contract, errs = load_contract(a.contract)
    if errs:
        for code, msg in errs:
            print(f"  {code} {CONTRACT_CODES[code]}: {msg}")
        emit("selfcheck", False, errors=sorted({c for c, _ in errs}), error_count=len(errs))
        return 1
    print(status_banner(contract))
    r = selfcheck(contract)
    for title, key in (("원본 계약에서 통과하지 못한 단계", "original_fail"), ("스키마를 통과하지 못한 mock", "mock_schema"),
                       ("아무것도 보지 않는 단계(status 말고는 변형이 0개)", "empty_steps"), ("살아남은 변형", "survived"),
                       ("반영을 확인하지 못하는 조회(경고, 종료코드에 안 든다)", "blind_readbacks"),
                       ("x-source 가 없는 칸(경고, 종료코드에 안 든다)", "unsourced")):
        if r[key]:
            print(title)
            for line in r[key]:
                print(f"  {line}")
    print(f"변형 {r['mutants']}개 가운데 {r['caught']}개를 잡았다 · 조건 {r['coverage']['covered']}/{r['coverage']['probe']}")
    ok = not (r["original_fail"] or r["mock_schema"] or r["empty_steps"] or r["survived"] or r["coverage"]["missing"])
    emit("selfcheck", ok, **r)
    return 0 if ok else 1


# ---------------------------------------------------------------- lint
def md_lines(text):
    """[(줄, 코드 블록 안인가, 블록 언어)]. 울타리 줄도 안으로 친다."""
    out, fence, lang = [], None, ""
    for line in text.split("\n"):
        m = FENCE_RE.match(line)
        if fence is None:
            if m and not (m.group(1)[0] == BT and BT in m.group(2)):
                fence, lang = m.group(1), m.group(2).strip().lower()
                out.append((line, True, lang))
            else:
                out.append((line, False, ""))
        else:
            out.append((line, True, lang))
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) and not m.group(2).strip():
                fence = None
    return out


def table_cells(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|") and not line.endswith("\\|"):
        line = line[:-1]
    return [c.strip() for c in re.split(r"(?<!\\)\|", line)]


def split_sections(lines):
    """[(절 제목, [(줄, 코드 안인가, 언어)])] — ## 제목 기준."""
    out = []
    for line, code, lang in lines:
        m = None if code else re.match(r"^##[ \t]+(.+?)[ \t]*$", line)
        if m:
            out.append((m.group(1).rstrip("★ ").strip(), []))
        elif out:
            out[-1][1].append((line, code, lang))
    return out


def lint(text, contract, size="full"):
    """(오류 [(코드, 설명)], 경고 [(코드, 설명)], 글자 수)."""
    errs, warns = [], []
    text = text.replace("\r\n", "\n").rstrip()
    lines = md_lines(text)
    first = next((l for l, _, _ in lines if l.strip()), "")
    m = MARKER_RE.match(first.strip())
    if not m:
        errs.append(("E-LINT-MARKER", "첫 줄이 <!-- be-issue:<id> contract:v<판> --> 이 아니다"))
    elif (m.group(1), int(m.group(2))) != (contract["round"], contract["version"]):
        errs.append(("E-LINT-MARKER-MATCH", f"표지 {m.group(1)} v{m.group(2)}, 계약 {contract['round']} v{contract['version']}"))

    sections = split_sections(lines)
    names = [n for n, _ in sections]
    required = SECTIONS if size == "full" else SMALL_SECTIONS
    for name in required:
        if name not in names:
            errs.append(("E-LINT-SECTION-MISSING", name))
    order = [SECTIONS.index(n) for n in names if n in SECTIONS]
    if order != sorted(set(order)):
        errs.append(("E-LINT-SECTION-ORDER", " → ".join(n for n in names if n in SECTIONS)))
    for name in names:
        if name not in SECTIONS:
            warns.append(("W-LINT-SECTION-UNKNOWN", name))
    body = dict(sections)

    if len(text) > BODY_LIMIT[size]:
        errs.append(("E-LINT-LEN-BODY", f"{len(text)}자 > {BODY_LIMIT[size]}자({size})"))
    summary = "\n".join(l for l, code, _ in body.get("요약", []) if not code).strip()
    if len(summary) > SUMMARY_LIMIT:
        errs.append(("E-LINT-LEN-SUMMARY", f"{len(summary)}자 > {SUMMARY_LIMIT}자"))

    if "수용 조건" in body:
        rows = [table_cells(l) for l, code, _ in body["수용 조건"] if not code and l.strip().startswith("|")]
        head = rows[0] if rows else []
        if not all(c in head for c in ("번호", "확인 방법", "기대 결과")):
            errs.append(("E-LINT-AC-TABLE", "머리줄에 번호, 확인 방법, 기대 결과 칸이 있어야 한다"))
        else:
            col = {c: head.index(c) for c in ("번호", "확인 방법", "기대 결과")}
            seen = []
            for cells in rows[1:]:
                if all(re.fullmatch(r":?-+:?", c) for c in cells if c):
                    continue
                cid = (cells[col["번호"]] if col["번호"] < len(cells) else "").strip("* " + BT)
                seen.append(cid)
                for label in ("확인 방법", "기대 결과"):
                    value = cells[col[label]] if col[label] < len(cells) else ""
                    if value.strip(" -—" + BT) == "":
                        errs.append(("E-LINT-AC-CELL", f"{cid or '(번호 없음)'}: {label}"))
            want = [x["id"] for x in contract["criteria"]]
            lack = [x for x in want if x not in seen]
            extra = [x for x in seen if x not in want]
            dup = sorted({x for x in seen if seen.count(x) > 1})
            if lack or extra or dup:
                errs.append(("E-LINT-AC-SET", f"빠짐 {lack} · 계약에 없음 {extra} · 겹침 {dup}"))

    pending = [q for q in contract["open_questions"] if not q.get("answer")]   # 답한 질문은 «정해진 것» 으로 간다
    # 앱이 혼자 정하고 아무 조건도 막지 않는 질문은 서버에 보이지 않아도 된다
    listed = [q for q in pending if q["owner"] != "app" or q.get("blocks")]
    if listed:
        if "정해야 할 것" not in body:
            errs.append(("E-LINT-Q", "«정해야 할 것» 절이 없다"))
        else:
            sect = "\n".join(l for l, _, _ in body["정해야 할 것"])
            lack = [q["id"] for q in listed
                    if not re.search(r"(?<![A-Za-z0-9])" + q["id"] + r"(?![0-9])", sect)]
            if lack:
                errs.append(("E-LINT-Q", "빠진 질문 " + ", ".join(lack)))
    if any(q.get("blocks") for q in pending) and "협의가 먼저 필요" not in summary:
        warns.append(("W-LINT-BLOCKED-NOTE", "요약 끝에 적는다"))

    open_types = [k for k, v in contract["checklist"].items() if v["state"] in ("assumed", "question")]
    if open_types and "추정" not in text and not re.search(r"(?<![A-Za-z0-9])Q\d+", text):
        warns.append(("W-LINT-ASSUMED", ", ".join(open_types)))
    outside = [str(i) for i, (l, code, lang) in enumerate(lines, 1) if INSERT_MARK in l and not (code and lang == "jsonc")]
    if outside:
        warns.append(("W-LINT-MARK-OUTSIDE", "줄 " + ", ".join(outside)))
    return errs, warns, len(text)


def cmd_lint(a):
    contract = require_contract(a.contract)
    errs, warns, chars = lint(read_text(a.issue), contract, a.size)
    for code, msg in errs:
        print(f"  오류 {code} {LINT_CODES[code]}: {msg}")
    for code, msg in warns:
        print(f"  경고 {code} {LINT_WARNINGS[code]}: {msg}")
    ok = not errs
    emit("lint", ok, size=a.size, chars=chars, errors=sorted({c for c, _ in errs}),
         warnings=sorted({c for c, _ in warns}))
    return 0 if ok else 1


# ---------------------------------------------------------------- scan
MENTION_RE = re.compile(r"(?<![A-Za-z0-9_.+/@-])@[A-Za-z0-9][A-Za-z0-9-]*(?:/[A-Za-z0-9._-]+)?")
MAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@(?!\d+(?:\.\d+)?x\.(?:png|jpe?g|webp)\b)[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
JWT_RE = re.compile(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")
HEX_RE = re.compile(r"(?<![0-9A-Za-z])[0-9a-fA-F]{40,}(?![0-9A-Za-z])")
B64_RE = re.compile(r"[A-Za-z0-9+/_-]{40,}={0,2}")
LOCAL_RE = re.compile(r"(?<![A-Za-z0-9_.~/-])/(?:Users|home)/[^\s)\]'\"<>|" + BT + "]+")
HOME_DIRS = ("Documents", "Desktop", "Downloads", "projects", "workspace", "src", "repo", "git", "tmp")
URL_RE = re.compile(r"https?://[^\s<>\"'|)" + BT + "]+", re.IGNORECASE)
URL_SECRET_RE = re.compile(r"(?:token|key|secret|signature|sig)=", re.IGNORECASE)
INLINE_RE = re.compile("(?<!" + BT + ")(" + BT + r"+)(?!" + BT + r")(?:(?!\n[ \t]*\n).)*?(?<!" + BT + r")\1(?!" + BT + ")",
                       re.DOTALL)


def looks_random(token):
    """긴 토막이 낱말 묶음(경로, 식별자)이 아니라 비밀값처럼 생겼는가: 글자와 숫자가 섞이고 조각이 잘다."""
    if not (re.search(r"[A-Za-z]", token) and re.search(r"\d", token)):
        return False
    words = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", token)
    return bool(words) and sum(map(len, words)) / len(words) < 3.0


def is_local_path(path):
    """/Users/ 는 그대로 경로다. /home/ 은 앱 화면 주소(/home/me)와 겹쳐서 모양을 더 본다:
    home 을 쳐서 세 토막 이상이고, 끝 토막에 확장자가 있거나 폴더 낱말·점으로 시작하는 토막이 있다."""
    if path.startswith("/Users/"):
        return True
    parts = [p for p in re.split(r"[?#]", path)[0].split("/") if p]
    if len(parts) < 3:
        return False
    # 뒤에 붙은 조사, 줄 번호, 문장 부호는 뺀다
    parts[-1] = re.sub(r"(:\d+)*[.,:;]*$", "", re.sub(r"[^\x00-\x7f]+$", "", parts[-1]))
    if re.search(r".\.(?=\d*[A-Za-z])[A-Za-z0-9]{1,8}$", parts[-1]):
        return True
    return any(p in HOME_DIRS or (p.startswith(".") and p.strip(".")) for p in parts[1:])


def scan_text(text):
    """[(줄, 종류, 가린 발췌)]. 비밀값은 앞 네 글자만 남긴다."""
    text = text.replace("\r\n", "\n")
    lines = text.split("\n")
    prose = "\n".join("" if code else line for line, code, _ in md_lines(text))
    prose = INLINE_RE.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), prose).split("\n")
    out = []
    private = env_dir("BE_ISSUE_PRIVATE_DIR") + "/"
    for no, (line, plain) in enumerate(zip(lines, prose), 1):
        def add(kind, value, mask=False):
            out.append((no, kind, value[:4] + "…" if mask else value[:60]))

        for m in MENTION_RE.finditer(plain):
            add("S-MENTION", m.group(0))
        for m in MAIL_RE.finditer(line):
            add("S-MAIL", m.group(0))
        for m in JWT_RE.finditer(line):
            add("S-JWT", m.group(0), True)
        rest = JWT_RE.sub(" ", line)
        # 주소 안의 긴 토막(Figma 파일 키 등)은 비밀값으로 보지 않는다. 질의에 비밀값 이름이 있으면 잡는다
        for m in URL_RE.finditer(rest):
            named = URL_SECRET_RE.search(m.group(0).partition("?")[2])
            if named:
                add("S-SECRET", named.group(0))
        rest = URL_RE.sub(" ", rest)
        for m in HEX_RE.finditer(rest):
            before, after = rest[:m.start()], rest[m.end():]
            sha = len(m.group(0)) == 40 and ((before.endswith("/blob/") and after.startswith("/"))
                                             or "커밋" in before[-12:] or "커밋" in after[:12])
            if not sha:
                add("S-SECRET", m.group(0), True)
        for m in B64_RE.finditer(HEX_RE.sub(" ", rest)):
            if looks_random(m.group(0)):
                add("S-SECRET", m.group(0), True)
        for m in LOCAL_RE.finditer(line):
            if is_local_path(m.group(0)):
                add("S-LOCALPATH", m.group(0))
        if private in line:
            add("S-DESIGNS", private)
        if "file://" in line:
            add("S-FILEURL", "file://")
    return out


def scan_file(path):
    text = read_text(path)
    if str(path).endswith(".json"):
        # JSON 글의 \n·\t 는 뒤에 오는 경로·멘션 앞에 글자를 붙여 검사를 피하게 한다. 줄 번호는 그대로다
        text = re.sub(r"\\[nrt]", "  ", text)
    return scan_text(text)


def cmd_scan(a):
    found = []
    for path in a.files:
        for no, kind, value in scan_file(path):
            found.append({"file": path, "line": no, "kind": kind})
            print(f"  {path}:{no} {kind} {SCAN_CODES[kind]}: {value}")
    ok = not found
    emit("scan", ok, files=len(a.files), findings=found)
    return 0 if ok else 1


# ---------------------------------------------------------------- git · init
def git(cwd, *args):
    """(종료코드, 출력). 바깥의 GIT_DIR 같은 환경변수가 다른 저장소를 가리키지 않게 지운다."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    try:
        r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, env=env, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return 127, ""
    return r.returncode, r.stdout.strip()


def git_out(cwd, *args):
    rc, out = git(cwd, *args)
    return out if rc == 0 else None


def cmd_init(a):
    if not ID_RE.match(a.id):
        raise InputError(f"id 는 영문, 숫자, . _ - 만 쓴다: {a.id}")
    root = Path(git_out(Path.cwd(), "rev-parse", "--show-toplevel") or Path.cwd())
    be_repo = Path(a.be_repo).expanduser().resolve()
    issue_rel = f"{env_dir('BE_ISSUE_DIR')}/{a.id}"
    round_path = root / env_dir("BE_ISSUE_PRIVATE_DIR") / "handoff" / f"be-issue-{a.id}" / "round.json"
    issue_dir = root / issue_rel
    paths = [round_path, issue_dir / "contract.json", issue_dir / "issue.md"]
    exists = [str(p) for p in paths if p.exists()]
    if exists:
        raise InputError("이미 있어 덮지 않는다: " + ", ".join(exists))
    be_ref = a.be_ref
    be_commit = git_out(be_repo, "rev-parse", "--verify", "--quiet", "--end-of-options", be_ref + "^{commit}")
    if not be_commit:                                   # 사본, 원격 없음
        be_commit = git_out(be_repo, "rev-parse", "HEAD")
        be_ref = "HEAD" if be_commit else None
        if be_commit:
            print(f"{a.be_ref} 를 못 구해 HEAD 를 적는다")
    round_data = {"id": a.id, "feature": a.feature, "size": a.size, "be_repo": str(be_repo),
                  "be_commit": be_commit, "be_ref": be_ref, "app_commit": git_out(root, "rev-parse", "HEAD"),
                  "created_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                  "stage": "intake", "issue_url": None, "approved": None, "issue_dir": issue_rel}
    contract = {"schema": 1, "round": a.id, "feature": a.feature, "title": "", "status": "proposed", "version": 1,
                "base_path": "/api", "auth": {"type": "bearer", "token_env": "BE_ISSUE_TOKEN"},
                "envelope": "data.payload", "criteria": [], "schemas": {}, "steps": [],
                "checklist": {k: {"state": "", "note": ""} for k in CHECKLIST_KEYS}, "open_questions": []}
    heads = SECTIONS if a.size == "full" else SMALL_SECTIONS
    issue = f"<!-- be-issue:{a.id} contract:v1 -->\n" + "".join(f"## {h}\n\n" for h in heads)
    try:
        round_path.parent.mkdir(parents=True, exist_ok=True)
        issue_dir.mkdir(parents=True, exist_ok=True)
        write_json(round_path, round_data)
        write_json(paths[1], contract)
        paths[2].write_text(issue.rstrip() + "\n", encoding="utf-8")
    except OSError as e:
        raise InputError(f"파일을 만들지 못했다: {e}")
    for p in paths:
        print(f"만듦 {p}")
    emit("init", True, id=a.id, files=[str(p) for p in paths], be_commit=be_commit, be_ref=be_ref)
    return 0


# ---------------------------------------------------------------- mock · evidence
def cmd_mock(a):
    contract = require_contract(a.contract)
    try:
        server = MockServer(contract, a.port, verbose=True)
    except (OSError, OverflowError) as e:
        raise EnvError(f"포트 {a.port} 를 열지 못했다: {e}")
    base = f"http://127.0.0.1:{server.server_port}"

    def stop(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    print(status_banner(contract))
    print(f"목 서버 {base}{contract['base_path']} (끝내려면 Ctrl-C)")
    emit("mock", True, port=server.server_port, base=base, state="listening")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    emit("mock", True, port=server.server_port, state="stopped")
    return 0


def _cell(text):
    return str(text).replace("\n", " ").replace("|", "\\|")


def cmd_evidence(a):
    contract = require_contract(a.contract)
    result = read_json(a.result)
    try:
        if (result["round"], result["version"]) != (contract["round"], contract["version"]):
            raise InputError(f"결과는 {result['round']} v{result['version']}, 계약은 "
                             f"{contract['round']} v{contract['version']} 다. 다시 probe 한다")
        rows = {r["id"]: r for r in result["criteria"]}
        lines = []
        if "proposed" in (contract["status"], result["status"]):
            lines += ["> 합의 전 계약으로 돌린 결과", ""]
        lines += [f"## 수용 조건별 검사 결과 — {contract['title']}", "",
                  f"- 계약: {contract['round']} v{result['version']}, 상태 {result['status']}",
                  f"- 검사한 주소: {result['base']}", f"- 검사한 시각: {result['checked_at']}", "",
                  "| 번호 | 결과 | 확인 방법 | 실패 이유와 확인할 일 |", "|---|---|---|---|"]
        counts = {}
        for item in contract["criteria"]:
            row = rows.get(item["id"], {"result": "결과 없음", "reasons": []})
            counts[row["result"]] = counts.get(row["result"], 0) + 1
            # 서버가 준 값이 섞이므로 코드 표기로 감싼다(멘션이 울리지 않게)
            why = "<br>".join(BT + _cell(r).replace(BT, "'") + BT for r in row["reasons"])
            if item["verify"] != "probe":
                why = _cell(item.get("how", ""))
            lines.append(f"| {item['id']} | {row['result']} | {item['verify']} | {why or '-'} |")
        # 표의 어느 줄에도 안 나오는 실패: probe 조건을 가리키지 않는 단계
        probes = set(probe_ids(contract))
        stray = [s for s in result["steps"] if s["result"] != "PASS" and not probes & set(s["criteria"])]
        if stray:
            lines += ["", "### 조건 밖 단계 실패", "",
                      f"전체 ok: {'true' if result['ok'] else 'false'}", ""]
            for s in stray:
                why = "; ".join(s["reasons"]).replace("\n", " ").replace(BT, "'")
                lines.append(f"- {BT}{s['id']}{BT} {s['result']}: {BT}{why}{BT}")
        step_failures = [s["id"] for s in stray]
    except (KeyError, TypeError) as e:
        raise InputError(f"probe 결과 파일의 모양이 아니다: {a.result} ({type(e).__name__} {e})")
    print("\n".join(lines))
    print()
    emit("evidence", True, version=contract["version"], status=contract["status"], counts=counts,
         step_failures=step_failures)
    return 0


# ---------------------------------------------------------------- publish
def issue_title(text, contract):
    seen_marker = False
    for line, code, _ in md_lines(text.replace("\r\n", "\n")):
        if MARKER_RE.match(line.strip()):
            seen_marker = True
        elif seen_marker and not code and line.startswith("# ") and line[2:].strip():
            return line[2:].strip()
    return contract["title"]


def repo_from_remote(be_repo):
    url = git_out(be_repo, "remote", "get-url", "origin") if be_repo else None
    m = re.search(r"github[^/:]*[:/]([^/:]+)/([^/]+?)(?:\.git)?/?$", url or "")
    return f"{m.group(1)}/{m.group(2)}" if m else None


def run_gh(gh, *args):
    try:
        r = subprocess.run([gh, *args], capture_output=True, text=True, timeout=90)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise EnvError(f"gh 를 실행하지 못했다: {gh} ({type(e).__name__})")
    if r.returncode != 0:
        raise EnvError(f"gh {args[0]} {args[1]} 실패(종료 {r.returncode}): {r.stderr.strip()[:300]}")
    return r.stdout


def cmd_publish(a):
    rnd = read_json(a.round)
    if not isinstance(rnd, dict) or not isinstance(rnd.get("id"), str) or not ID_RE.match(rnd["id"]):
        raise InputError("round.json 에 id 가 없다")
    round_path = Path(a.round).resolve()
    root = git_out(round_path.parent, "rev-parse", "--show-toplevel")
    if not root:
        raise EnvError("round.json 이 git 저장소 안에 있지 않다")
    # init 이 적어 둔 계약 폴더가 먼저다. 없으면(옛 회차) 환경변수나 기본값으로 구한다
    recorded = rel_dir(rnd["issue_dir"]) if isinstance(rnd.get("issue_dir"), str) else None
    issue_dir = Path(root) / (recorded or f"{env_dir('BE_ISSUE_DIR')}/{rnd['id']}")
    contract_path, issue_path = issue_dir / "contract.json", issue_dir / "issue.md"
    contract, contract_errs = load_contract(contract_path)
    text = read_text(issue_path)
    repo = a.repo or repo_from_remote(rnd.get("be_repo"))
    if not repo or not re.fullmatch(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+", repo):
        raise InputError("대상 저장소를 모른다. --repo owner/name 을 준다")
    title = issue_title(text, contract if isinstance(contract, dict) and "title" in contract else {"title": ""})
    info = {"repo": repo, "title": title, "body_chars": len(text), "applied": bool(a.apply)}
    print(f"대상 저장소 {repo}\n제목 {title}\n본문 {len(text)}자 ({issue_path})")

    def refuse(reason, **extra):
        print(reason)
        emit("publish", False, reason=reason, **info, **extra)
        return 1

    if not a.apply:
        print("미리 보기다. 올리려면 --apply")
        emit("publish", True, approved=bool(rnd.get("approved")), url=rnd.get("issue_url"), **info)
        return 0
    if rnd.get("issue_url"):
        print(f"이미 올렸다: {rnd['issue_url']}")
        emit("publish", True, url=rnd["issue_url"], created=False, **info)
        return 0
    approved = rnd.get("approved")
    if not isinstance(approved, dict) or not all(_text(approved.get(k)) for k in ("by", "at", "quote")):
        return refuse("사용자가 올리라고 한 원문을 approved 에 적는다 ({by, at, quote})")
    if contract_errs:
        for code, msg in contract_errs:
            print(f"  {code} {CONTRACT_CODES[code]}: {msg}")
        return refuse("계약 검증 실패", errors=sorted({c for c, _ in contract_errs}))
    if contract["round"] != rnd["id"]:
        return refuse(f"계약의 round({contract['round']})가 round.json 의 id({rnd['id']})와 다르다")
    size = rnd.get("size") if rnd.get("size") in BODY_LIMIT else "full"
    errs, _, _ = lint(text, contract, size)
    if errs:
        for code, msg in errs:
            print(f"  {code} {LINT_CODES[code]}: {msg}")
        return refuse("lint 실패", errors=sorted({c for c, _ in errs}))
    appendix = issue_dir / "appendix.md"
    files = [contract_path, issue_path] + ([appendix] if appendix.exists() else [])
    found = [(p.name, no, kind) for p in files for no, kind, _ in scan_file(p)]
    found += [("제목", no, kind) for no, kind, _ in scan_text(title)]
    if found:
        for name, no, kind in found:
            print(f"  {name}:{no} {kind} {SCAN_CODES[kind]}")
        return refuse("scan 실패", errors=sorted({k for _, _, k in found}))
    dirty = []
    for p in files:
        rel = os.path.relpath(p.resolve(), Path(root).resolve())
        # 깃 무시 대상은 status 가 비어 보이므로 추적 여부를 따로 본다
        tracked = git(root, "ls-files", "--error-unmatch", "--", rel)[0] == 0
        rc, out = git(root, "status", "--porcelain", "--", rel)
        if rc != 0:
            raise EnvError("git status 실패")
        if not tracked or out:
            dirty.append(rel)
    if dirty:
        return refuse("커밋되지 않았거나 고친 파일이 있다: " + ", ".join(dirty))

    gh = a.gh or os.environ.get("BE_ISSUE_GH") or "gh"
    # 검색은 느슨하다. 본문의 표지가 정확히 같은 것만 같은 이슈로 친다
    marker = re.compile(r"<!--\s*be-issue:" + re.escape(rnd["id"]) + r"\s+contract:v\d+\s*-->")
    same = []
    # 검색 색인은 늦을 수 있어 최근 이슈 목록의 본문도 본다
    for how in (("--search", f'"be-issue:{rnd["id"]}" in:body'), ("--limit", "50")):
        listed = run_gh(gh, "issue", "list", "--repo", repo, *how, "--state", "all", "--json", "number,url,body")
        try:
            same = [x for x in json.loads(listed or "[]") if marker.search(x.get("body") or "")]
        except (ValueError, AttributeError, TypeError):
            raise EnvError("gh issue list 의 출력을 읽지 못했다")
        if same:
            break
    if same:
        url, created = same[0]["url"], False
        print(f"같은 표지의 이슈가 있다. 새로 만들지 않는다: {url}")
    else:
        args = ["issue", "create", "--repo", repo, "--title", title, "--body-file", str(issue_path)]
        for flag, values in (("--assignee", a.assignee), ("--label", a.label)):
            for v in values or []:
                args += [flag, v]
        urls = re.findall(r"https://\S+/issues/\d+", run_gh(gh, *args))
        if not urls:
            raise EnvError("만든 이슈의 주소를 읽지 못했다. 다시 실행하면 표지로 찾는다")
        url, created = urls[-1], True
        print(f"만들었다: {url}")
    rnd["issue_url"] = url
    write_json(round_path, rnd)
    emit("publish", True, url=url, created=created, **info)
    return 0


# ---------------------------------------------------------------- selftest
def _good_contract():
    payload = {"is_open": True, "ordered": False, "flavor": None, "ticket": "t-1",
               "opened_at": "2026-01-01T09:00:00+09:00", "day": "2026-01-01", "menu": ["alpha"]}

    def wrap(p, code=200):
        return {"statusCode": code, "data": {"payload": p}}

    def step(sid, ac, method, path, status, schema, body, req_body=None, **expect):
        return {"id": sid, "title": sid, "criteria": [ac],
                "request": {"method": method, "path": path, "auth": True, "query": {}, "body": req_body},
                "expect": dict({"status": status, "body_schema": {"$ref": "#/schemas/" + schema}}, **expect),
                "mock": {"status": status, "body": body}}

    def obj(**props):
        return {"type": "object", "required": list(props), "properties": props}

    num = {"type": "integer"}
    s1 = step("S01", "AC-01", "GET", "promo/status", 200, "Status", wrap(payload),
              equals={"data.payload.ordered": False})
    s1["capture"] = {"ticket": "data.payload.ticket"}
    s1["needs"] = "오늘 주문하지 않은 계정"
    after = dict(payload, ordered=True, flavor="alpha")
    return {
        "schema": 1, "round": "syn-1", "feature": "item", "title": "합성 계약", "status": "proposed", "version": 1,
        "base_path": "/api", "auth": {"type": "bearer", "token_env": "BE_ISSUE_SELFTEST_TOKEN"},
        "envelope": "data.payload",
        "criteria": [{"id": f"AC-0{i}", "text": f"조건 {i}", "verify": "probe", "how": ""} for i in range(1, 5)]
        + [{"id": "AC-05", "text": "동시 주문", "verify": "server-test", "how": "동시에 두 번 보내 하나만 201"}],
        "schemas": {
            "Status": obj(statusCode=num, data=obj(payload={"$ref": "#/schemas/Payload"})),
            "Payload": obj(is_open={"type": "boolean", "x-source": "plan", "x-owner": "server"},
                           ordered={"type": "boolean"},
                           flavor={"type": "string", "nullable": True, "enum": ["alpha", "beta"]},
                           ticket={"type": "string"}, opened_at={"type": "string", "format": "date-time"},
                           day={"type": "string", "format": "date"},
                           menu={"type": "array", "minItems": 1, "items": {"type": "string"}}),
            "Saved": obj(statusCode=num, data=obj(payload=obj(order_id=num))),
            "Error": obj(statusCode=num, error={"type": "string"}),
        },
        "steps": [
            s1,
            step("S02", "AC-02", "POST", "promo/orders", 201, "Saved", wrap({"order_id": 7}, 201),
                 {"ticket": "{{ticket}}", "flavor": "alpha"}),
            step("S03", "AC-03", "GET", "promo/status", 200, "Status", wrap(after),
                 equals={"data.payload.ordered": True, "data.payload.flavor": "alpha"}),
            step("S04", "AC-04", "POST", "promo/orders", 409, "Error",
                 {"statusCode": 409, "error": "ALREADY_ORDERED"}, {"ticket": "{{ticket}}", "flavor": "beta"},
                 error="ALREADY_ORDERED"),
        ],
        "checklist": {k: {"state": "decided", "note": "정함"} for k in CHECKLIST_KEYS},
        "open_questions": [{"id": "Q1", "question": "계정마다 한 번인가?", "owner": "server", "recommend": "그렇다",
                            "why": "중복", "changes": "409", "blocks": [], "answer": None}],
    }


def _good_issue():
    f = BT * 3
    rows = "".join(f"| AC-0{i} | 조건 {i} | 검사(probe) | 200 |\n" for i in range(1, 6))
    bodies = {
        "요약": "사용자가 상품을 주문한다. 서버에 조회와 주문 API 가 필요하다.",
        "만들 것": "| 메서드와 경로 | 하는 일 |\n|---|---|\n| GET promo/status | 상태 |",
        "화면과 값": "없음",
        "요청과 응답 예시": f + "jsonc\n{\"is_open\": true}  // " + INSERT_MARK + "\n" + f,
        "범위 밖과 바뀌면 안 되는 것": "결제는 요청하지 않는다.",
        "정해진 것": "계정마다 한 번.",
        "정해야 할 것": "| 번호 | 질문 |\n|---|---|\n| Q1 | 계정마다 한 번인가? |",
        "수용 조건": "| 번호 | 조건 | 확인 방법 | 기대 결과 |\n|---|---|---|---|\n" + rows.rstrip(),
        "확인하는 방법": "계약 파일로 probe 를 돌린다.",
        "참고": "없음",
    }
    return "<!-- be-issue:syn-1 contract:v1 -->\n# 상품 API 요청\n\n" + "".join(
        f"## {name}\n\n{bodies[name]}\n\n" for name in SECTIONS)


_FAKE_GH = """#!/usr/bin/env python3
import json, os, sys
with open(os.environ["FAKE_GH_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps(sys.argv[1:], ensure_ascii=False) + "\\n")
if sys.argv[1:3] == ["issue", "list"]:
    which = "FAKE_GH_LIST" if "--search" in sys.argv else "FAKE_GH_RECENT"
    print(open(os.environ[which], encoding="utf-8").read())
else:
    print("https://github.com/acme/server/issues/42")
"""


def selftest():
    total, fails = [0], []

    def ok(name, cond, detail=""):
        total[0] += 1
        if not cond:
            fails.append(name)
            print(f"  FAIL {name} {detail}")

    def cli(*argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            rc = main(list(argv))
        out = buf.getvalue().rstrip().split("\n")
        tail = json.loads(out[-1][len(TAG):]) if out[-1].startswith(TAG) else {}
        return rc, tail, buf.getvalue()

    good, issue = _good_contract(), _good_issue()

    def mutated(fn):
        c = copy.deepcopy(good)
        fn(c)
        return c

    # 계약 검증: 오류를 하나씩 넣는다
    ok("계약 양성 대조", validate_contract(good) == [], str(validate_contract(good)))
    step = lambda c, i=0: c["steps"][i]
    crit = lambda c, i=0: c["criteria"][i]
    payload = lambda c: c["schemas"]["Payload"]["properties"]
    muts = [
        ("E-TOP-MISSING", lambda c: c.pop("envelope")),
        ("E-TOP-VALUE", lambda c: c.update(version=0)),
        ("E-TOP-STATUS", lambda c: c.update(status="done")),
        ("E-AUTH", lambda c: c.update(auth={"type": "basic"})),
        ("E-AC-SHAPE", lambda c: crit(c).pop("text")),
        ("E-AC-ID", lambda c: c["criteria"].append({"id": "AC-9", "text": "x", "verify": "manual", "how": "y"})),
        ("E-AC-DUP", lambda c: c["criteria"].append(dict(crit(c)))),
        ("E-AC-VERIFY", lambda c: crit(c, 4).update(verify="eye")),
        ("E-AC-HOW", lambda c: crit(c, 4).update(how=" ")),
        ("E-AC-UNCOVERED", lambda c: step(c, 3).update(criteria=[])),
        ("E-SCHEMA-KEYWORD", lambda c: payload(c)["ticket"].update(maxLength=3)),
        ("E-SCHEMA-VALUE", lambda c: payload(c)["ticket"].update(type="text")),
        ("E-SCHEMA-REF", lambda c: c["schemas"].update(Loop={"$ref": "#/schemas/Loop"})),
        ("E-STEP-SHAPE", lambda c: step(c)["expect"].update(equal={})),
        ("E-STEP-DUP", lambda c: step(c, 1).update(id="S01")),
        ("E-STEP-AC", lambda c: step(c).update(criteria=["AC-01", "AC-77"])),
        ("E-STEP-STATUS", lambda c: step(c)["expect"].update(status="200")),
        ("E-STEP-MOCK", lambda c: step(c).pop("mock")),
        ("E-CAP-FORM", lambda c: step(c, 2).update(capture=["x"])),
        ("E-VAR-UNBOUND", lambda c: step(c)["request"].update(path="x/{{ticket}}")),
        ("E-CHK-MISSING", lambda c: c["checklist"].pop("enum")),
        ("E-CHK-UNKNOWN", lambda c: c["checklist"].update(pagination={"state": "na", "note": "x"})),
        ("E-CHK-STATE", lambda c: c["checklist"]["enum"].update(state="")),
        ("E-CHK-NOTE", lambda c: c["checklist"]["enum"].update(note="")),
        ("E-CHK-QREF", lambda c: c["checklist"]["enum"].update(state="question", note="Q9")),
        ("E-Q-SHAPE", lambda c: c["open_questions"][0].pop("question")),
        ("E-Q-ID", lambda c: c["open_questions"][0].update(id="질문1")),
        ("E-Q-DUP", lambda c: c["open_questions"].append(dict(c["open_questions"][0]))),
        ("E-Q-OWNER", lambda c: c["open_questions"][0].update(owner="me")),
        ("E-Q-BLOCKS", lambda c: c["open_questions"][0].update(blocks=["AC-77"])),
    ]
    hit = set()
    for code, fn in muts:
        codes = {x for x, _ in validate_contract(mutated(fn))}
        ok(f"계약 변형 {code}", code in codes, str(codes))
        hit |= codes
    ok("계약 코드 커버리지", set(CONTRACT_CODES) <= hit, str(set(CONTRACT_CODES) - hit))
    for junk in ([], None, mutated(lambda c: c.update(steps=[1, {"request": 3, "expect": 4}], criteria=[None]))):
        ok("망가진 계약도 죽지 않는다", bool(validate_contract(junk)))

    # 스키마 검사기
    sch = good["schemas"]
    pay = {"$ref": "#/schemas/Payload"}
    base_value = good["steps"][0]["mock"]["body"]["data"]["payload"]
    ok("스키마 양성", validate(pay, base_value, sch) == [])
    for label, change in (("날짜시각", {"opened_at": "2026-01-01T09:00:00"}), ("날짜", {"day": "2026-13-01"}),
                          ("minItems", {"menu": []}), ("참거짓은 1 이 아니다", {"is_open": 1})):
        ok(f"스키마 음성 {label}", bool(validate(pay, dict(base_value, **change), sch)))
    ok("additionalProperties 기본 허용", validate(pay, dict(base_value, more=1), sch) == [])
    ok("additionalProperties false", bool(validate({"type": "object", "additionalProperties": False}, {"a": 1}, sch)))
    score = {"type": "integer", "minimum": 75, "maximum": 100}
    ok("숫자 범위 양성", validate(score, 75, sch) == [] and validate(score, 100, sch) == [])
    ok("숫자 범위 음성", bool(validate(score, 74, sch)) and bool(validate(score, 101, sch)))
    seen = []
    check_schema({"type": "integer", "minimum": "75"}, "t", sch, lambda code, msg: seen.append(code))
    ok("숫자 범위의 값이 숫자가 아니면 E-SCHEMA-VALUE", seen == ["E-SCHEMA-VALUE"], str(seen))

    # 요청 헤더가 실제로 나가는지: 받은 헤더를 그대로 돌려주는 작은 서버로 본다
    import http.server as _hs

    class _Echo(_hs.BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"appversion": self.headers.get("appversion")}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    echo = _hs.HTTPServer(("127.0.0.1", 0), _Echo)
    threading.Thread(target=echo.serve_forever, daemon=True).start()
    try:
        eurl = f"http://127.0.0.1:{echo.server_address[1]}/x"
        got_h = json.loads(send(make_opener(eurl), "GET", eurl, None, None, {"appversion": "1.2.0"})[1])
        ok("요청 헤더가 나간다", got_h == {"appversion": "1.2.0"}, str(got_h))
        got_h = json.loads(send(make_opener(eurl), "GET", eurl, None, None)[1])
        ok("헤더를 안 적으면 안 나간다", got_h == {"appversion": None}, str(got_h))
    finally:
        echo.shutdown()
        echo.server_close()

    # lint
    def lint_codes(text, contract=good, size="full"):
        errs, warns, _ = lint(text, contract, size)
        return {c for c, _ in errs}, {c for c, _ in warns}

    ok("lint 양성 대조", lint_codes(issue) == (set(), set()), str(lint_codes(issue)))
    assumed = mutated(lambda c: c["checklist"]["enum"].update(state="assumed"))
    blocked = mutated(lambda c: c["open_questions"][0].update(blocks=["AC-02"]))
    rep = lambda old, new: issue.replace(old, new, 1)
    cases = [
        ("E-LINT-MARKER", rep("<!-- be-issue:syn-1 contract:v1 -->\n", ""), good),
        ("E-LINT-MARKER-MATCH", rep("contract:v1", "contract:v2"), good),
        ("E-LINT-SECTION-MISSING", rep("## 참고", "### 참고"), good),
        ("E-LINT-SECTION-ORDER", rep("## 화면과 값", "## 임시").replace("## 만들 것", "## 화면과 값").replace("## 임시", "## 만들 것"), good),
        ("E-LINT-LEN-BODY", issue + "가" * 8000, good),
        ("E-LINT-LEN-SUMMARY", rep("## 요약\n\n", "## 요약\n\n" + "가" * 500), good),
        ("E-LINT-AC-TABLE", rep("| 기대 결과 |", "| 기대 |"), good),
        ("E-LINT-AC-SET", rep("| AC-05 |", "| AC-06 |"), good),
        ("E-LINT-AC-CELL", rep("| 검사(probe) | 200 |", "| 검사(probe) |  |"), good),
        ("E-LINT-Q", rep("| Q1 |", "| Q10 |"), good),
        ("W-LINT-ASSUMED", rep("| Q1 |", "| 하나 |"), assumed),
        ("W-LINT-MARK-OUTSIDE", rep("결제는", INSERT_MARK + " 결제는"), good),
        ("W-LINT-SECTION-UNKNOWN", issue + "## 서버 구현 후보\n", good),
        ("W-LINT-BLOCKED-NOTE", issue, blocked),
        ("W-LINT-BLOCKED-NOTE", rep("필요하다.", "필요하다. 협의가 필요합니다."), blocked),
    ]
    hit = set()
    for code, text, contract in cases:
        errs, warns = lint_codes(text, contract)
        ok(f"lint 변형 {code}", code in errs | warns, str((errs, warns)))
        hit |= errs | warns
    ok("lint 코드 커버리지", set(LINT_CODES) | set(LINT_WARNINGS) <= hit, str((set(LINT_CODES) | set(LINT_WARNINGS)) - hit))
    for ending in ("필요하다", "필요합니다", "필요한 상태"):
        text = rep("필요하다.", f"필요하다. Q1 은 협의가 먼저 {ending}.")
        got_l = lint_codes(text, blocked)
        ok(f"막는 질문 안내의 어미 {ending}", got_l == (set(), set()), str(got_l))
    app_q = mutated(lambda c: c["open_questions"][0].update(owner="app"))
    app_no_key = mutated(lambda c: (c["open_questions"][0].update(owner="app"), c["open_questions"][0].pop("blocks")))
    no_q = rep("| Q1 |", "| 하나 |")
    for label, contract in (("blocks 빈 배열", app_q), ("blocks 없음", app_no_key)):
        got_l = lint_codes(no_q, contract)
        ok(f"앱이 정하고 막지 않는 질문은 본문에 없어도 된다 ({label})", got_l == (set(), set()), str(got_l))
    no_sect = re.sub(r"## 정해야 할 것\n\n.*?(?=\n## )", "", issue, flags=re.DOTALL)
    got_l = lint_codes(no_sect, app_q, "small")
    ok("그런 질문만 있으면 절이 없어도 E-LINT-Q 가 아니다", "## 정해야 할 것" not in no_sect and "E-LINT-Q" not in got_l[0],
       str(got_l))
    app_blocking = mutated(lambda c: c["open_questions"][0].update(owner="app", blocks=["AC-02"]))
    ok("app 이라도 blocks 가 있으면 E-LINT-Q", "E-LINT-Q" in lint_codes(no_q, app_blocking)[0])
    for owner in ("server", "both"):
        who = mutated(lambda c: c["open_questions"][0].update(owner=owner))
        ok(f"{owner} 질문이 없으면 E-LINT-Q", "E-LINT-Q" in lint_codes(no_q, who)[0])
    big_code = rep("## 요약\n\n", "## 요약\n\n" + BT * 3 + "\n" + "가" * 600 + "\n## 가짜 절\n" + BT * 3 + "\n\n")
    ok("요약 글자 수는 코드 블록을 뺀다", lint_codes(big_code) == (set(), set()), str(lint_codes(big_code)))
    small = issue
    for name in set(SECTIONS) - set(SMALL_SECTIONS) - {"정해야 할 것"}:
        small = re.sub(r"## " + name + r"\n\n.*?(?=\n## |\Z)", "", small, flags=re.DOTALL)
    ok("small 은 ★ 절만 필수", lint_codes(small, size="small")[0] == set(), str(lint_codes(small, size="small")))
    ok("small 상한 3000", "E-LINT-LEN-BODY" in lint_codes(small + "가" * 3000, size="small")[0])

    # scan: 종류마다 양성과 음성. 합성 값은 이어 붙여 만든다
    hexes = "0123456789abcdef" * 4
    sha = hexes[:40]
    pos = [("S-MENTION", "담당 @someone 확인"), ("S-MENTION", "(@acme/server)"), ("S-MAIL", "a.b@example.com"),
           ("S-MAIL", BT + "a@example.org" + BT), ("S-JWT", "eyJ" + "hbGciOi.eyJzdWIi.c2ln"),
           ("S-SECRET", hexes[:40]), ("S-SECRET", "커밋 " + hexes[:64]),
           ("S-SECRET", "key=" + "aB3dE5gH7jK9" * 4), ("S-LOCALPATH", "자리 /Users/x/a.md"),
           ("S-LOCALPATH", "(/home/runner/src/a)"), ("S-DESIGNS", "docs/designs/handoff/a.png"), ("S-FILEURL", "file:///tmp/a")]
    neg = [BT + "@types/node" + BT, BT * 3 + "\n@Injectable()\n" + BT * 3, "icon@2x.png 를 쓴다",
           "커밋 " + sha, sha + " 커밋", "https://github.com/acme/app/blob/" + sha + "/docs/be-handoff/issues/x/contract.json",
           "docs/be-handoff/issues/item-000001/contract.json", "shouldReturnThePromoStatusWhenUserLoggedInV2",
           "https://example.com/home/a", "docs/design_system/a.json"]
    figma = "https://www.figma.com/design/" + "aB3dE5gH7jK9mN2pQ4rS6t" + "/Item-v1?node-id=1-2"
    pos += [("S-LOCALPATH", t) for t in ("/home/user/projects/app/x.md", "/home/alice/.ssh/id",
                                         "자리는 /home/runner/notes.md:12에 있다", "/home/runner/build/src.")]
    pos += [("S-SECRET", figma + f"&{name}=abc123") for name in ("token", "key", "secret", "signature", "sig")]
    pos += [("S-SECRET", "https://s3.example.com/a?X-Amz-Signature=" + "0a" * 32),
            ("S-SECRET", figma + " 그리고 " + "aB3dE5gH7jK9" * 4)]
    neg += ["/home/me", '"/home/guide"', "/home/me/detail", "(/home/me/detail?from=a.b)", "/home/me/...",
            figma, "[시안](" + figma + ")", "https://example.com/files/" + "aB3dE5gH7jK9" * 4,
            "https://example.com/c/" + hexes, "https://example.com/keys/list?page=2"]
    hit = set()
    for kind, text in pos:
        got = {k for _, k, _ in scan_text(text)}
        ok(f"scan 양성 {kind}", kind in got, f"{got} {text[:20]}")
        hit |= got
    for text in neg:
        ok("scan 음성", scan_text(text) == [], f"{scan_text(text)} {text[:30]}")
    ok("scan 코드 커버리지", set(SCAN_CODES) <= hit, str(set(SCAN_CODES) - hit))
    ok("scan 줄 번호", scan_text("a\n\n@who")[0][0] == 3)
    ok("합성 이슈 scan 초록", scan_text(issue) == [], str(scan_text(issue)))

    # selfcheck
    r = selfcheck(good)
    ok("selfcheck 원본 전부 PASS", not r["original_fail"] and not r["mock_schema"], str(r))
    ok("selfcheck 변형을 전부 잡는다", r["mutants"] > 30 and r["caught"] == r["mutants"] and not r["survived"]
       and not r["empty_steps"] and r["coverage"]["covered"] == 4, str(r))
    kinds = {m[0] for muts_ in step_mutants(good).values() for m in muts_}
    ok("변형 종류 전부", kinds == {"status", "required", "type", "null", "enum", "equals", "error", "save-ignored"}, str(kinds))

    def ignore_save(c):
        step(c, 2)["mock"]["body"] = copy.deepcopy(step(c)["mock"]["body"])

    r = selfcheck(mutated(ignore_save))
    ok("저장을 무시하는 목을 equals 가 잡는다", any(x.startswith("S03 FAIL") and "equals" in x for x in r["original_fail"]), str(r))
    r = selfcheck(mutated(lambda c: step(c, 2)["expect"].pop("equals")))
    ok("equals 를 지우면 살아남은 변형", r["survived"] == ["S03 save-ignored 저장 전 값"], str(r["survived"]))

    def no_pre_read(c):
        del c["steps"][0]
        for s in c["steps"]:
            s["request"]["body"] = None if s["request"]["body"] is None else {"flavor": "alpha"}
        c["criteria"] = c["criteria"][1:]
        c["steps"][1]["expect"].pop("equals")

    r = selfcheck(mutated(no_pre_read))
    ok("저장 전 조회가 없어도 저장 무시를 만든다", r["survived"] == ["S03 save-ignored 저장 전 값"], str(r))
    # 조회가 POST 인 계약: 기준은 메서드가 아니라 «같은 조회 사이에 다른 요청» 이다
    def post_lookup(c):
        for i in (0, 2):
            step(c, i)["request"]["method"] = "POST"

    def weak(c):
        post_lookup(c)
        step(c, 2)["expect"]["equals"] = {"statusCode": 200}

    def same_mock(c):
        post_lookup(c)
        step(c, 2)["mock"]["body"] = copy.deepcopy(step(c)["mock"]["body"])
        step(c, 2)["expect"]["equals"] = {"data.payload.ordered": False}

    def ignored_at(c):
        return [i for i, muts_ in step_mutants(c).items() if any(m[0] == "save-ignored" for m in muts_)]

    looked = mutated(post_lookup)
    r = selfcheck(looked)
    ok("POST 조회에도 저장 무시를 만들고 잡는다", ignored_at(looked) == [2] and r["mutants"] == r["caught"]
       and r.get("blind_readbacks") == [], f"{ignored_at(looked)} {r}")
    r = selfcheck(mutated(weak))
    ok("POST 조회의 약한 equals 는 살아남은 변형", r["survived"] == ["S03 save-ignored 저장 전 값"], str(r))
    r = selfcheck(mutated(same_mock))
    ok("목 응답이 같으면 변형 대신 확인하지 못하는 조회", r.get("blind_readbacks") == ["S03 (S01 과 목 응답이 같다)"]
       and ignored_at(mutated(same_mock)) == [] and not r["survived"], str(r))

    def nothing_between(c):
        post_lookup(c)
        c["steps"].insert(1, dict(copy.deepcopy(step(c)), id="S00"))
        del c["steps"][2:]

    r = selfcheck(mutated(nothing_between))
    ok("사이에 다른 요청이 없으면 만들지도 알리지도 않는다",
       ignored_at(mutated(nothing_between)) == [] and r.get("blind_readbacks") == [], str(r))

    def no_equals(c):
        post_lookup(c)
        step(c, 2)["expect"].pop("equals")

    ok("equals 없는 POST 조회는 만들지 않는다", ignored_at(mutated(no_equals)) == [])

    def other_query(c):
        post_lookup(c)
        step(c, 2)["request"]["query"] = {"day": "2"}

    ok("질의가 다르면 같은 조회가 아니다", ignored_at(mutated(other_query)) == [])

    def twice(c):                            # 조회, 저장, 조회, 바로 한 번 더
        post_lookup(c)
        c["steps"].insert(3, dict(copy.deepcopy(step(c, 2)), id="S03b"))

    got_m = [m[2] for m in step_mutants(mutated(twice))[3] if m[0] == "save-ignored"]
    ok("바로 앞의 같은 조회는 건너뛰고 사이에 요청이 있는 앞 조회를 쓴다", got_m == [good["steps"][0]["mock"]], str(got_m))

    def read_again(c):                       # 조회, 저장, 조회, 다른 요청, 조회
        post_lookup(c)
        c["steps"].append(dict(copy.deepcopy(step(c, 2)), id="S05"))

    r = selfcheck(mutated(read_again))
    ok("가장 가까운 앞 조회만 본다", r.get("blind_readbacks") == ["S05 (S03 과 목 응답이 같다)"]
       and ignored_at(mutated(read_again)) == [2], f"{ignored_at(mutated(read_again))} {r}")
    r = selfcheck(mutated(lambda c: (step(c, 1)["expect"].pop("body_schema"))))
    ok("아무것도 보지 않는 단계", r["empty_steps"] == ["S02"], str(r["empty_steps"]))

    def sourced(c):                          # 모든 칸에 근거를 단다
        def mark(node):
            for sub in node.get("properties", {}).values():
                sub["x-source"] = "plan"
                mark(sub)
        for sch_ in c["schemas"].values():
            mark(sch_)

    def three_missing(c):                    # 근거를 다 단 뒤 세 자리에서만 뺀다
        sourced(c)
        del payload(c)["ticket"]["x-source"]
        payload(c)["menu"]["items"] = {"type": "string", "properties": {"name": {"type": "string"}}}
        c["schemas"]["Error"]["additionalProperties"] = {"type": "object", "properties": {"why": {"type": "string"}}}

    ok("근거를 다 단 계약은 unsourced 가 비었다", selfcheck(mutated(sourced)).get("unsourced") == [])
    got_u = selfcheck(mutated(three_missing)).get("unsourced")
    ok("x-source 없는 칸의 경로", sorted(got_u or []) == [
        "schemas.Error.additionalProperties.properties.why",
        "schemas.Payload.properties.menu.items.properties.name",
        "schemas.Payload.properties.ticket"], str(got_u))

    saved_env = dict(os.environ)
    try:
        os.environ["BE_ISSUE_SELFTEST_TOKEN"] = "selftest-token"
        with tempfile.TemporaryDirectory(prefix="be-issue-st-") as tmp:
            d = Path(tmp).resolve()

            def put(name, data):
                p = d / name
                p.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding="utf-8")
                return str(p)

            c_path, i_path = put("c.json", good), put("i.md", issue)
            rc, j, _ = cli("selfcheck", c_path)
            ok("CLI selfcheck 0", rc == 0 and j.get("ok") is True and j.get("command") == "selfcheck")
            rc, j, _ = cli("selfcheck", put("blind.json", mutated(same_mock)))
            ok("CLI 확인하지 못하는 조회는 경고다", rc == 0 and j.get("ok") is True and len(j.get("blind_readbacks", [])) == 1,
               f"{rc} {j}")
            rc, j, text = cli("selfcheck", put("unsourced.json", mutated(three_missing)))
            ok("CLI x-source 없는 칸은 경고다", rc == 0 and j.get("ok") is True and len(j.get("unsourced", [])) == 3
               and "schemas.Payload.properties.ticket" in text, f"{rc} {j}")
            rc, j, _ = cli("selfcheck", put("bad.json", mutated(lambda c: c.update(status="x"))))
            ok("CLI selfcheck 계약 오류 1", rc == 1 and "E-TOP-STATUS" in j.get("errors", []))
            rc, j, _ = cli("lint", i_path, "--contract", c_path)
            ok("CLI lint 0", rc == 0 and j.get("ok") is True)
            rc, j, _ = cli("lint", put("i2.md", issue.replace("AC-05", "AC-06")), "--contract", c_path)
            ok("CLI lint 1", rc == 1 and j.get("ok") is False)
            rc, j, _ = cli("scan", i_path)
            ok("CLI scan 0", rc == 0)
            rc, j, _ = cli("scan", put("s.md", "@who"))
            ok("CLI scan 1", rc == 1 and j["findings"][0]["kind"] == "S-MENTION")
            for argv in (("scan", str(d / "none.md")), ("lint", i_path), ("nope",),
                         ("selfcheck", put("broken.json", "{"))):
                rc, j, _ = cli(*argv)
                ok(f"CLI 입력 오류 2 ({argv[0]})", rc == 2 and j.get("ok") is False, f"{rc} {j}")

            # 목 서버와 probe
            with running_mock(good) as (server, base):
                opener = make_opener(base)
                url = base + "/api/promo/status"
                ok("목: Authorization 이 없으면 401", send(opener, "GET", url, None, None)[0] == 401)
                got = [json.loads(send(opener, "GET", url, "t", None)[1])["data"]["payload"]["ordered"] for _ in range(3)]
                ok("목: 같은 경로는 온 순서대로, 다 쓰면 마지막", got == [False, True, True], str(got))
                ok("목: base_path 밖은 404", send(opener, "GET", base + "/promo/status", "t", None)[0] == 404)
                server.load(good["steps"])
                out = str(d / "result.json")
                rc, j, text = cli("probe", c_path, "--base", base, "--out", out)
                ok("probe 0", rc == 0 and j["counts"] == {"PASS": 4, "FAIL": 0, "SKIP": 0, "NOT_PROBE": 1}, text)
                ok("probe 머리에 제안 상태", "제안 상태의 계약이다. 완료 증거가 아니다" in text.split("\n")[0])
                rc, j, text = cli("evidence", c_path, out)
                ok("evidence 맨 위 합의 전", rc == 0 and text.startswith("> 합의 전 계약으로 돌린 결과")
                   and "| AC-05 | NOT_PROBE |" in text, text[:100])
                ok("probe 조건이 있고 다 통과하면 조건 밖 목록이 없다", read_json(out)["ok"] is True
                   and "조건 밖 단계 실패" not in text)

                def add_stray(c):            # 목에 없는 경로라 실패하는 단계 둘: 조건 없음, probe 아닌 조건
                    for sid, refs in (("S98", ["AC-05"]), ("S99", [])):
                        extra = dict(copy.deepcopy(step(c)), id=sid, criteria=refs)
                        extra["request"]["path"] = "promo/none-" + sid
                        del extra["capture"]
                        c["steps"].append(extra)

                stray_path, stray_out = put("stray.json", mutated(add_stray)), str(d / "stray-result.json")
                server.load(good["steps"])
                rc, j, _ = cli("probe", stray_path, "--base", base, "--out", stray_out)
                ok("probe 조건 밖 단계 실패는 1", rc == 1 and j.get("step_failures") == ["S98", "S99"], str(j))
                rc, j, text = cli("evidence", stray_path, stray_out)
                ok("evidence 조건 밖 단계 실패와 전체 ok", rc == 0 and "### 조건 밖 단계 실패" in text
                   and "전체 ok: false" in text and BT + "S98" + BT + " FAIL" in text
                   and BT + "S99" + BT + " FAIL" in text and j.get("step_failures") == ["S98", "S99"], text[-400:])

                def no_probe(c):
                    for item in c["criteria"]:
                        item.update(verify="manual", how="사람이 확인")

                none_path, none_out = put("noprobe.json", mutated(no_probe)), str(d / "none-result.json")
                server.load(good["steps"])
                rc, j, _ = cli("probe", none_path, "--base", base, "--out", none_out)
                ok("probe 조건이 0개면 1 과 E-PROBE-NONE", rc == 1 and j.get("ok") is False
                   and j.get("errors") == ["E-PROBE-NONE"] and read_json(none_out)["ok"] is False, str(j))
                rc, j, text = cli("evidence", put("agreed.json", mutated(lambda c: c.update(version=2))), out)
                ok("evidence 판이 다르면 2", rc == 2)
                no_ticket = mutated(lambda c: step(c)["mock"]["body"]["data"]["payload"].pop("ticket"))
                server.load(no_ticket["steps"])
                rc, j, text = cli("probe", c_path, "--base", base, "--out", out)
                rows = {x["id"]: x["result"] for x in read_json(out)["criteria"]}
                ok("probe SKIP 은 통과가 아니다", rc == 1 and j.get("ok") is False and rows["AC-02"] == "SKIP"
                   and rows["AC-01"] == "FAIL", str(rows))
                del os.environ["BE_ISSUE_SELFTEST_TOKEN"]
                rc, j, _ = cli("probe", c_path, "--base", base)
                ok("probe 토큰 없음 2", rc == 2)
                os.environ["BE_ISSUE_SELFTEST_TOKEN"] = "selftest-token"
            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))              # 듣지 않는 포트: 쥔 채로 두면 연결이 거절된다
            rc, j, _ = cli("probe", c_path, "--base", f"http://127.0.0.1:{sock.getsockname()[1]}")
            sock.close()
            ok("probe 연결 실패 2", rc == 2 and "연결 실패" in j.get("error", ""), str(j))

            # init 과 publish
            repo = d / "app"
            repo.mkdir()
            git(repo, "init", "-q")

            def commit():
                git(repo, "add", "-A")
                return git(repo, "-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "commit.gpgsign=false",
                           "-c", "core.hooksPath=/dev/null", "commit", "-qm", "t")[0]

            put("app/.gitignore", "docs/designs/\n")
            cwd = os.getcwd()
            try:
                os.chdir(repo)
                rc, j, _ = cli("init", "syn-1", "--feature", "item", "--be-repo", str(d / "nowhere"))
                ok("init 0", rc == 0 and j.get("be_commit") is None, str(j))
                rc, _, _ = cli("init", "syn-1", "--feature", "item", "--be-repo", str(d / "nowhere"))
                ok("init 은 덮지 않는다", rc == 2)
                rc, _, _ = cli("init", "../x", "--feature", "f", "--be-repo", str(d))
                ok("init id 검사", rc == 2)
                os.environ.update(BE_ISSUE_PRIVATE_DIR="work/private", BE_ISSUE_DIR="handoff/be")
                try:
                    rc, j, _ = cli("init", "env-1", "--feature", "f", "--be-repo", str(d / "nowhere"))
                    env_round = repo / "work" / "private" / "handoff" / "be-issue-env-1" / "round.json"
                    ok("init: 환경변수로 받은 폴더", rc == 0 and (repo / "handoff" / "be" / "env-1" / "contract.json").exists()
                       and env_round.exists() and read_json(env_round).get("issue_dir") == "handoff/be/env-1", str(j))
                    ok("scan: 환경변수로 받은 작업 폴더", {k for _, k, _ in scan_text("work/private/a.png")} == {"S-DESIGNS"}
                       and not scan_text("docs/designs/a.png"))
                    os.environ["BE_ISSUE_DIR"] = "../out"
                    rc, _, _ = cli("init", "env-2", "--feature", "f", "--be-repo", str(d / "nowhere"))
                    ok("init: 루트 밖 폴더는 거절", rc == 2 and not (repo.parent / "out").exists())
                finally:
                    for name in DIR_ENV:
                        os.environ.pop(name, None)
                    shutil.rmtree(repo / "work", ignore_errors=True)
                    shutil.rmtree(repo / "handoff", ignore_errors=True)

                server_repo, plain = d / "server", d / "copy"
                server_repo.mkdir()
                plain.mkdir()
                git(server_repo, "init", "-q")

                def server_commit():
                    git(server_repo, "-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "commit.gpgsign=false",
                        "-c", "core.hooksPath=/dev/null", "commit", "--allow-empty", "-qm", "t")
                    return git_out(server_repo, "rev-parse", "HEAD")

                def init_ref(rid, be, *extra):
                    rc, j, _ = cli("init", rid, "--feature", "f", "--be-repo", str(be), *extra)
                    path = repo / "docs" / "designs" / "handoff" / f"be-issue-{rid}" / "round.json"
                    row = read_json(path) if path.exists() else {}
                    got = (row.get("be_commit"), row.get("be_ref"))
                    return rc == 0 and got == (j.get("be_commit"), j.get("be_ref")), got

                first = server_commit()
                second = server_commit()
                fine, got = init_ref("ref-none", server_repo)
                ok("init: origin/dev 가 없으면 HEAD", fine and got == (second, "HEAD"), str(got))
                git(server_repo, "update-ref", "refs/remotes/origin/dev", first)
                git(server_repo, "branch", "other", second)
                third = server_commit()
                fine, got = init_ref("ref-default", server_repo)
                ok("init: 기본은 origin/dev", fine and got == (first, "origin/dev") and first != third, str(got))
                fine, got = init_ref("ref-other", server_repo, "--be-ref", "other")
                ok("init: --be-ref", fine and got == (second, "other"), str(got))
                fine, got = init_ref("ref-missing", server_repo, "--be-ref", "nope")
                ok("init: 없는 ref 는 HEAD", fine and got == (third, "HEAD"), str(got))
                fine, got = init_ref("ref-copy", plain)
                ok("init: git 저장소가 아니면 null", fine and got == (None, None), str(got))
            finally:
                os.chdir(cwd)
            round_path = repo / "docs" / "designs" / "handoff" / "be-issue-syn-1" / "round.json"
            issue_dir = repo / "docs" / "be-handoff" / "issues" / "syn-1"
            skeleton = read_json(issue_dir / "contract.json")
            ok("init 뼈대", list(skeleton["checklist"]) == list(CHECKLIST_KEYS)
               and read_json(round_path)["stage"] == "intake")
            (issue_dir / "contract.json").write_text(json.dumps(good, ensure_ascii=False), encoding="utf-8")
            (issue_dir / "issue.md").write_text(issue, encoding="utf-8")
            log, listing = d / "gh.log", d / "list.json"
            gh = Path(put("gh", _FAKE_GH))
            gh.chmod(0o755)
            os.environ.update(FAKE_GH_LOG=str(log), FAKE_GH_LIST=str(listing))
            listing.write_text("[]", encoding="utf-8")
            recent = d / "recent.json"
            recent.write_text("[]", encoding="utf-8")
            os.environ["FAKE_GH_RECENT"] = str(recent)

            def calls(verb):
                rows = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
                return [x for x in rows if x[1] == verb]

            def publish(*extra):
                return cli("publish", str(round_path), "--repo", "acme/server", "--gh", str(gh), *extra)

            def set_round(**kw):
                write_json(round_path, dict(read_json(round_path), **kw))

            rc, j, _ = publish()
            ok("publish 미리 보기", rc == 0 and j.get("applied") is False and j.get("title") == "상품 API 요청"
               and not log.exists(), str(j))
            rc, j, _ = publish("--apply")
            ok("publish approved 없으면 거부", rc == 1 and "approved" in j.get("reason", "") and not log.exists(), str(j))
            set_round(approved={"by": "u", "at": "2026-01-01", "quote": "올려"})
            rc, j, _ = publish("--apply")
            ok("publish 미커밋 거부", rc == 1 and "커밋" in j.get("reason", "") and not log.exists(), str(j))
            ok("임시 커밋", commit() == 0)
            (issue_dir / "issue.md").write_text(issue + "덧붙임\n", encoding="utf-8")
            rc, j, _ = publish("--apply")
            ok("publish 고친 파일 거부", rc == 1 and not log.exists(), str(j))
            (issue_dir / "issue.md").write_text(issue + "@who\n", encoding="utf-8")
            rc, j, _ = publish("--apply")
            ok("publish scan 실패 거부", rc == 1 and "S-MENTION" in j.get("errors", []) and not log.exists(), str(j))
            (issue_dir / "issue.md").write_text(issue, encoding="utf-8")

            # 거부 경로: 깨진 상태를 커밋해 두어 그 거부가 없으면 gh 까지 가게 한다
            def put_issue(contract_, text_):
                (issue_dir / "contract.json").write_text(json.dumps(contract_, ensure_ascii=False), encoding="utf-8")
                (issue_dir / "issue.md").write_text(text_, encoding="utf-8")

            def refused(label, contract_, text_, expect):
                put_issue(contract_, text_)
                committed = commit() == 0
                rc_, j_, _ = publish("--apply")
                ok(f"publish 거부 {label}", committed and rc_ == 1 and expect(j_) and not log.exists(),
                   f"{committed} {rc_} {j_}")
                log.unlink(missing_ok=True)
                set_round(issue_url=None)

            refused("계약 검증 실패", mutated(lambda c: c.update(status="done")), issue,
                    lambda x: "E-TOP-STATUS" in x.get("errors", []))
            refused("lint 실패", good, issue.replace("AC-05", "AC-06"),
                    lambda x: "E-LINT-AC-SET" in x.get("errors", []))
            refused("round 불일치", mutated(lambda c: c.update(round="syn-2")),
                    issue.replace("be-issue:syn-1", "be-issue:syn-2"), lambda x: "syn-2" in x.get("reason", ""))
            for label, how, code in (("계약의 로컬 경로", "/Users/x/a.md 를 본다", "S-LOCALPATH"),
                                     ("계약의 줄바꿈 뒤 경로", "자리\n/Users/x/a.md", "S-LOCALPATH"),
                                     ("계약의 메일", "a.b@example.com 에게 묻는다", "S-MAIL")):
                refused(label, mutated(lambda c: crit(c, 4).update(how=how)), issue,
                        lambda x: code in x.get("errors", []))
            put_issue(good, issue)
            ok("거부 사례 뒤 원복 커밋", commit() == 0)
            for label, approval in (("quote 빈 글", {"by": "u", "at": "2026-01-01", "quote": " "}),
                                    ("quote 없음", {"by": "u", "at": "2026-01-01"})):
                set_round(approved=approval)
                rc, j, _ = publish("--apply")
                ok(f"publish 거부 approved 의 {label}", rc == 1 and "approved" in j.get("reason", "")
                   and not log.exists(), f"{rc} {j}")
                log.unlink(missing_ok=True)
                set_round(issue_url=None)
            set_round(approved={"by": "u", "at": "2026-01-01", "quote": "올려"})

            url7 = "https://github.com/acme/server/issues/7"
            listing.write_text(json.dumps([{"number": 7, "url": url7, "body": "<!-- be-issue:syn-1 contract:v1 -->"}]),
                               encoding="utf-8")
            rc, j, _ = publish("--apply")
            ok("publish 같은 표지가 있으면 만들지 않는다", rc == 0 and j.get("created") is False and not calls("create")
               and read_json(round_path)["issue_url"] == url7, str(j))
            set_round(issue_url=None)
            listing.write_text("[]", encoding="utf-8")
            recent.write_text(json.dumps([{"number": 7, "url": url7, "body": "<!-- be-issue:syn-1 contract:v1 -->"}]),
                              encoding="utf-8")
            log.unlink(missing_ok=True)
            rc, j, _ = publish("--apply")
            last = (calls("list") or [[]])[-1]
            ok("publish 검색은 비었지만 목록에는 있으면 만들지 않는다", rc == 0 and j.get("created") is False
               and not calls("create") and read_json(round_path)["issue_url"] == url7
               and last[-6:-2] == ["--limit", "50", "--state", "all"], f"{j} {last}")
            log.unlink(missing_ok=True)
            recent.write_text("[]", encoding="utf-8")
            set_round(issue_url=None)
            listing.write_text(json.dumps([{"number": 8, "url": url7, "body": "<!-- be-issue:syn-10 contract:v1 -->"}]),
                               encoding="utf-8")
            rc, j, _ = publish("--apply", "--assignee", "dev", "--label", "api")
            created = calls("create")
            ok("publish 없으면 create 한 번", rc == 0 and j.get("created") is True and len(created) == 1
               and read_json(round_path)["issue_url"].endswith("/42"), str(j))
            ok("publish 담당자·라벨 전달", bool(created) and created[0][-4:] == ["--assignee", "dev", "--label", "api"])
            rc, j, _ = publish("--apply")
            ok("publish 재실행은 다시 만들지 않는다", rc == 0 and len(calls("create")) == 1)
    finally:
        os.environ.clear()
        os.environ.update(saved_env)

    passed = total[0] - len(fails)
    print(f"selftest: {passed}/{total[0]} 통과")
    emit("selftest", not fails, passed=passed, total=total[0], failed=fails)
    return 1 if fails else 0


# ---------------------------------------------------------------- 진입점
class _Args(argparse.ArgumentParser):
    """인자 오류도 끝 줄을 남기고 종료 2 로 끝낸다."""
    def error(self, message):
        raise InputError(f"사용법: {message}")


def build_parser():
    ap = _Args(prog="be_issue", description="서버 요청 이슈의 계약 검사와 등록")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("id")
    p.add_argument("--feature", required=True)
    p.add_argument("--be-repo", required=True)
    p.add_argument("--size", choices=("small", "full"), default="full")
    p.add_argument("--be-ref", default="origin/dev")
    sub.add_parser("selfcheck").add_argument("contract")
    p = sub.add_parser("lint")
    p.add_argument("issue")
    p.add_argument("--contract", required=True)
    p.add_argument("--size", choices=("small", "full"), default="full")
    sub.add_parser("scan").add_argument("files", nargs="+")
    p = sub.add_parser("mock")
    p.add_argument("contract")
    p.add_argument("--port", type=int, default=0)
    p = sub.add_parser("probe")
    p.add_argument("contract")
    p.add_argument("--base", required=True)
    p.add_argument("--out")
    p = sub.add_parser("evidence")
    p.add_argument("contract")
    p.add_argument("result")
    p = sub.add_parser("publish")
    p.add_argument("round")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--repo")
    p.add_argument("--gh")
    p.add_argument("--assignee", action="append")
    p.add_argument("--label", action="append")
    return ap


def main(argv):
    if argv == ["--selftest"]:
        for name in DIR_ENV:                        # 시험은 기본 폴더로 돈다
            os.environ.pop(name, None)
        return selftest()
    command = argv[0] if argv else None
    try:
        a = build_parser().parse_args(argv)
        return {"init": cmd_init, "selfcheck": cmd_selfcheck, "lint": cmd_lint, "scan": cmd_scan, "mock": cmd_mock,
                "probe": cmd_probe, "evidence": cmd_evidence, "publish": cmd_publish}[a.cmd](a)
    except (InputError, EnvError) as e:
        kind = "환경" if isinstance(e, EnvError) else "입력"
        print(f"{kind} 오류: {e}")
        emit(command, False, error=str(e), error_kind="env" if isinstance(e, EnvError) else "input")
        return 2
    except Exception as e:                          # 도구 결함도 끝 줄은 남긴다
        import traceback
        traceback.print_exc()
        emit(command, False, error=f"{type(e).__name__}: {e}", error_kind="internal")
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
