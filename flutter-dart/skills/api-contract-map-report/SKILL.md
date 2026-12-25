---
name: api-contract-map-report
description: BE 에게 받은 API 문서로 연동 스펙을 확정하는 개발 계획 보고서를 만든다. 화면 캡처에 번호 네모를 치고 응답 JSON 을 문서 원문 그대로 옆에 나열해 같은 색 선으로 잇는 그림, DTO↔Entity 변환 표, 결정 카드를 한 페이지에 담아 Artifact 로 발행한다. '이 API 문서로 개발 계획 짜줘', 'BE 에 API 받았어 연동 계획 세워줘', '화면이랑 json 어떻게 연동할지 보여줘', 'API 스펙 확정 보고서'. 계획 승인 뒤 개발은 프로젝트의 개발 루프(develop-looping-process 가 있으면 그것)가 맡는다. 이미 연동된 서버 응답이 바뀌었는지 보는 일은 이 스킬이 맡지 않는다.
---

# /api-contract-map-report — API 문서를 화면 위 선으로 잇는 연동 계획 보고서

## 왜 있나

서버가 준 API 문서로 연동 개발을 시작하기 전에 쓰는 보고서의 형식을 굳힌 스킬이다. 아래 넷이 이 형식의 뼈대다.

- 개발 계획은 API 를 어떻게 적용할지와, 화면 캡처를 찾아 각 API 의 JSON 이 화면 어디에 연동되는지를 함께 보인다.
- Entity 와 DTO 를 어떻게 변환할지의 계획을 반드시 넣는다(3절).
- JSON 의 데이터 항목은 요약하지 않고 캡처 옆에 날것으로 나열하고, 캡처에서 그 값이 그려지는 자리에 네모 테두리를 쳐서 해당 JSON 줄과 선으로 잇는다(2절).
- 서버 API 를 연결할 때마다 이 형식의 보고서로 스펙을 확정한 뒤 개발하고, 보고서는 여러 에이전트가 나눠 만든다.

그때 만든 보고서의 2절 그림이 이 스킬의 핵심이고, `scripts/screen_json_map.py` 가 그 모양을 그대로 그린다.
표로만 «이 칸은 이 화면에 쓰인다» 라고 적으면 읽는 사람이 화면 어디인지 머릿속에서 다시 맞춰야 한다. 캡처 위 네모와
원문 JSON 줄을 선으로 이으면 어느 값이 어디에 그려지는지, 어느 값이 화면에 안 쓰이는지, 서버에 없는 값이 무엇인지가 한눈에 보인다.

## 언제 쓰나

- BE 가 새 API 문서(초안이어도 된다)를 줬고, 그 API 로 화면을 붙이는 개발을 시작하기 전.
- 목으로 만든 화면을 실서버로 갈아 끼우기 전(목 데이터로 먼저 만든 기능).
- 이 보고서의 결정 답을 받은 뒤에 개발 계획 단계(`develop-looping-process` 가 있으면 그 P1)로 넘어간다. 이 스킬은 계획 단계를 대신하지 않고 그 재료를 만든다.

쓰지 않는 때: Figma 시안만 있고 화면이 아직 없으면 시안 ↔ JSON ↔ Entity 그림을 쓴다(`feature-plan` 이 있으면 1.3b, 도구는 `tool.datamap`).
이미 연동된 화면의 응답이 바뀌었는지 볼 때는 이 스킬을 쓰지 않는다. 프로젝트에 응답 변화를 대조하는 도구가 있으면 그것을 쓰고, 없으면 옛 문서와 새 문서를 `diff` 한다(아래 8단계의 끝).

## 경로 표기

`<private>`(깃에 올리지 않는 작업 폴더, 기본 `docs/designs`), `tool.<이름>`(프로젝트가 가진 선택 도구), `ref.app_rules`(앱 규칙 문서, 기본 `AGENTS.md`)는 개발 루프 묶음의 `.dlp/config.json` 표기다([`project-config.md`](../develop-looping-process/references/project-config.md)).
개발 루프가 설치된 프로젝트는 `dlp.py paths` 의 출력으로 확인한다. 설치되지 않은 프로젝트는 기본값으로 읽고 `tool.*` 은 없는 것으로 본다.
공용 문서 `_shared/*.md` 와 `isolated-adversarial-verifier` 에이전트는 개발 루프 묶음에 들어 있다. 이 스킬만 설치한 프로젝트는 아래 각 자리의 «없으면» 절차를 따른다.

## 보고서의 절 (순서 고정)

| 절 | 담는 것 | 형식 |
|---|---|---|
| 0. 한눈에 | 진입부터 마지막 요청까지 API 호출 순서 | 세로 흐름 SVG 한 장([`_shared/report-visual.md`](../_shared/report-visual.md) 가 있으면 그 규칙) |
| 1. 층별로 바뀌는 곳 | ui · cubit · repository · provider(DTO·변환기) · ApiManager 가운데 무엇이 바뀌나 | 층 도식 |
| 2. 화면마다 어느 JSON 칸을 쓰나 | 화면 캡처 ↔ 응답 JSON 원문 | **`scripts/screen_json_map.py` 그림**(이 스킬의 핵심) |
| 3. DTO ↔ Entity 변환 | 응답 → Entity, Entity → 요청 본문, 오류 응답 → AppError | 표 셋 이상 |
| 4. 만들 파일 | provider/dto · mapper · 원격 구현 · 목 · 시험 자료 | 표 |
| 5. 이미 답이 있는 것 | 코드·스펙에 답이 있어 묻지 않는 것(파일:줄) | 표 |
| 6. 정해 주셔야 할 것 | 사람 결정(Q1…) | 결정 카드(db 저장). [`_shared/decision-page.md`](../_shared/decision-page.md) 와 `tool.decision_page` 가 있으면 `render --fragment` 조각 |
| 7. 진행 순서 | 결정 뒤의 개발 단계 | 짧은 목록 |
| 8. 서버 쪽에서 아직 정해지지 않은 것 | 문서의 «미정»·초안 칸 | 표 |

3절은 빼지 않는다. 층 규칙은 `ref.app_rules` 가 정본이다. 그 문서가 없으면 이 스킬을 만든 프로젝트의 규칙을 기본으로 쓴다: DTO 와 변환기는 `provider/` 안에만 두고 cubit·ui 는
Entity 만 본다. 서버 계약이 초안이거나 읽기·쓰기 모양이 다르면 DTO 와 Entity 를 나눈다.

## 누가 무엇을 하나 (멀티 에이전트)

| 자리 | 누가 | 모델·effort | 하는 일 |
|---|---|---|---|
| 진행 | 본 세션 | 세션 설정 | 재료 모으기, 묶음 나누기, 합치기·검사·렌더, 3~8절 쓰기, 발행, 답 읽기 |
| 캡처 손일(캡처가 모자랄 때만) | `general-purpose` | Agent 호출 `model: "sonnet"`, `effort: "medium"` | 시뮬레이터에서 빠진 화면을 찍는다. 기기는 한 번에 한 명 |
| 화면 매핑 손일 | `general-purpose` | Agent 호출 `model: "sonnet"`, `effort: "medium"` | 화면 3~4장 묶음마다 한 명, 한 메시지에 동시에 띄운다. 네모 좌표와 JSON 줄 조각을 파일로 낸다 |
| 교차 검증 2명 | `isolated-adversarial-verifier`(없으면 `general-purpose` 에 읽기 전용이라고 적어 띄운다) | 한 명은 정의대로(Sonnet), 한 명은 `model: "opus"`, `effort: "high"` | 렌더한 그림이 맞는지 본다. 읽기 전용 |

본 세션이 캡처를 한 장씩 열어 좌표를 읽지 않는다. 그 이미지가 본 세션 문맥에 쌓이기 때문이다. 본 세션은 렌더 결과 한두 장과 검증자가 짚은 화면만 연다.
교차 검증 짝에는 Opus 와 Sonnet 을 한 명씩 둔다. 검증의 양은 경중에 맞춰 1라운드로 끝낸다(아래 5).

## 절차

### 1. 재료를 모은다

- **API 문서**: 경로를 받는다. 붙여 넣은 글이면 스크래치패드에 `api-doc.md` 로 저장한다(4단계 원문 대조가 이 파일을 읽는다).
- **지금 코드**: 그 기능의 `model/`·`provider/`·`repository/`·목 서버를 `git grep` 으로 찾는다. 3절의 «지금 Entity» 칸과 5절의 근거(파일:줄)가 여기서 나온다.
  원격 소스 머리 주석에 «서버 명세가 오면 …» 같은 전환 지시가 있으면 그것은 결정이 아니라 구현 지시다(`ref.app_rules` 에 결정 전 확인 절차가 있으면 그것을 따른다).
- **화면 캡처**를 이 순서로 찾는다. QA 회차 폴더 `<private>/handoff/qa-round-*`, 단계 인계 폴더 `<private>/stage-handoff/<feature>/`,
  그 밖의 `<private>/**` 시뮬 캡처, 그래도 없으면 Figma(`figma-sync` 가 있으면 그 `extract_doc`) 다. 응답이 그리는 화면마다 한 장이 있어야 한다.
  없으면 캡처 손일에게 맡긴다(목 데이터·표시용 임시 코드가 필요하면 빌드 뒤 되돌린다). «캡처 없음» 으로 두지 않는다.
- 캡처가 목 빌드 화면이면 그림 아래 캡션에 «dev 목 빌드 화면(실서버 화면 아님)» 이라고 적는다.

### 2. 격자본을 만든다

```bash
python3 .claude/skills/api-contract-map-report/scripts/screen_json_map.py grid <out.png> <캡처1> <캡처2> …   # Pillow 가 필요하다
```

캡처 위에 5% 간격 격자(진한 선 10%)와 눈금 숫자를 깐다. 매핑 손일이 이 격자로 네모의 퍼센트 좌표를 읽는다. 묶음마다 한 장(3~4장)씩 만든다.

### 3. 화면 매핑 손일을 동시에 띄운다

화면 3~4장을 한 묶음으로, 묶음마다 한 명이다. 아래 프롬프트를 채워 한 메시지에 모두 보낸다.

```
너는 api-contract-map-report 의 화면 매핑 손일이다. 판정하지 않고, 아래 형식의 조각 파일만 쓴다.
API 문서: <api-doc.md 절대경로>
기능 코드: <기능 코드 폴더 절대경로> (화면이 어느 값을 읽어 무엇을 보이고 숨기는지 확인할 때만 읽는다)
격자본: <grid.png 절대경로> (왼쪽부터 <화면 key 목록>. 격자는 5%, 진한 선이 10%)
원본 캡처: <key>=<절대경로> …
출력: <조각 파일 절대경로> — {"screens":[{key,title,source,image,boxes:[{label,box:[x,y,w,h],status?}],json:[…]}]}

규칙
1. 화면마다 서버 값으로 그려지는 요소(글자·선택지·점수·시각)와, 서버 값에 따라 보이거나 숨는 요소를 찾아 네모를 친다. 8개까지.
   글자가 앱에 고정된 문구여도 보일지 말지를 서버 칸이 정하면 네모를 치고 그 칸(예: 안내를 봤는지 기록하는 done 칸)에 잇는다.
   앱 고정 문구·아이콘이고 서버와 상관이 없으면 네모를 치지 않는다. 기능 코드에서 그 위젯이 무엇을 읽는지 보고 정한다.
   box 는 캡처 폭·높이에 대한 퍼센트다. 격자로 읽고, 요소를 2~3% 여유 있게 감싼다.
2. json 에는 그 화면을 정하는 응답(또는 그 화면이 보내는 요청 본문)을 API 문서의 예시에서 **글자 그대로** 옮긴다.
   요약하거나 값을 바꾸지 않는다. 필요 없는 줄은 "…" 로 접어도 되지만, 남긴 줄은 원문과 같아야 한다.
   한 줄이 74칸(한글은 2칸)을 넘으면 원문 줄을 두 줄로 나눈다.
3. 네모 n 과 이어질 줄 앞에 [n] 을 붙인다. 한 줄에 둘이면 [1][2]. 모든 네모는 한 줄 이상과 이어져야 한다.
4. 문서 예시에 없는 값을 써야 하면 지어내지 말고 // 주석 줄로 «문서 표 <절>: …» 처럼 출처를 적는다.
5. "status":"missing" 은 서버가 줘야 그릴 수 있는데 문서에 없는 값에만 단다(앱 고정 문구·아이콘은 해당하지 않는다).
   서버와 앱 가운데 어느 쪽이 정할지 사람이 골라야 하는 자리는 "status":"decide" 를 단다.
6. 코드·git 은 건드리지 않는다. 다 쓰면 조각 파일 경로와 «문서에 없어 주석으로 둔 것» 목록만 돌려준다.
```

### 4. 합치고, 검사하고, 그린다

조각을 `{"title":…, "screens":[…]}` 하나로 합친 뒤(화면 순서는 사용 흐름 순서):

```bash
S=.claude/skills/api-contract-map-report/scripts/screen_json_map.py
python3 $S check  <spec.json> --source <api-doc.md>   # 오류 0, 경고 0 이 될 때까지 고친다
python3 $S render <spec.json> <map.html>               # 혼자 볼 페이지
python3 $S render <spec.json> <frag.html> --fragment   # 보고서 2절에 넣을 조각
# 아래 Chrome 경로는 macOS 기준이다. 다른 환경은 그 환경의 Chrome 실행 파일을 쓴다
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --window-size=840,2400 \
  --screenshot=<map.png> file://<map.html>
```

- **경고도 0 으로 만든다.** «문서에 그대로 없다» 경고는 «날것» 이 깨진 것이다(줄의 값을 바꾸거나
  칸 하나를 빼면 원문과 달라진다). «패널을 넘는다» 경고는 글자가 잘린다는 뜻이다.
- 렌더한 PNG 를 본 세션이 직접 열어 네모가 요소를 감싸는지, 선이 겹치지 않는지 한 번 본다.

### 5. 교차 검증 — 1라운드

검증자 2명을 한 메시지에 띄운다(`isolated-adversarial-verifier`, 없으면 `general-purpose`. 한 명은 정의대로, 한 명은 `model: "opus"`, `effort: "high"`).
교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 둔다.

```
너는 api-contract-map-report 의 격리 검증자다. 렌더한 그림(<map.png>), 스펙(<spec.json>), 원본 캡처, API 문서(<api-doc.md>)를 Read 로 본다.
화면마다 확인한다:
 (1) 네모가 그 값이 실제로 그려진 요소를 감싸는가
 (2) 선이 그 요소를 정하는 JSON 줄로 가는가(엉뚱한 칸으로 가지 않는가)
 (3) JSON 줄이 문서 원문과 같은가, 문서에 없는 값을 문서 것처럼 적지 않았는가
 (4) 서버 값으로 그려지는데 네모가 빠진 요소가 있는가
지적마다 HIGH·MED·LOW 를 단다. HIGH 는 (2)(3) 의 잘못과 (4) 의 빠짐이다. 근거는 화면 key·네모 번호·json 줄 번호·문서 줄로 적는다.
출력은 JSON 배열 [{screen, box, line, kind, severity, evidence, fix}] 하나.
```

HIGH 만 고치고 다시 4단계 검사·렌더를 돈다. 둘 중 한 명만 짚은 HIGH 는 본 세션이 그 캡처와 문서 줄을 직접 열어 확인한 뒤 고친다.
MED·LOW 는 고치지 않고 보고에 남긴다. 2라운드는 돌지 않는다(검증의 양은 경중에 맞춘다).

### 6. 나머지 절을 쓴다

- **3절 DTO ↔ Entity.** 표마다 칸은 «서버 칸(타입·null) · DTO 필드 · Entity 필드(지금 / 새로) · 변환 규칙» 이다. 표 셋:
  상태·조회 응답 → Entity, Entity → 요청 본문(요청 id 대신 서버 토큰을 실어야 하는 식의 차이를 여기서 드러낸다),
  오류 응답(statusCode·error) → `AppError`(kind·backendCode·서버 문구를 실을지. `AppError` 는 앱의 단일 오류 타입이고 실제 이름은 `ref.app_rules` 에서 찾는다). 서버 값과 앱 값이 다른 이름이면(예: `in_progress` ↔ `ongoing`) 변환 줄을 따로 둔다.
- **5절.** 코드·스펙·결정 기록에서 답을 먼저 찾는다(`ref.app_rules` 에 결정 전 확인 절차가 있으면 그것을 따른다). 답이 있으면 파일:줄과 함께 여기 적고 묻지 않는다.
- **6절.** 남은 것만 결정 카드로 묻는다. `tool.decision_page` 가 있으면 카드를 손으로 쓰지 않고 결정 페이지 명세(`unplaced` 묶음, 화면 위 질문이면 `sections`)를 써서
  `python3 <tool.decision_page> render <dp-spec.json> <dp-frag.html> --fragment` 조각을 넣는다(`_shared/decision-page.md` §0). 렌더러가 없으면 같은 문서의 규칙대로 카드를 손으로 짜고, 그 문서도 없으면 질문마다 선택지·추천·고르면 달라지는 것을 적은 카드를 만든다.
  카드마다 추천안 하나에 `기본`, 시안에 없는 경우를 다루면 «기획서에 없음» 표시([`_shared/spec-diff-marks.md`](../_shared/spec-diff-marks.md) · 명세에서는 그 선택지에 `design_change: "기획서에 없음"`),
  BE 에 요청해야 하는 일은 EXTERNAL 로 표시한다.
- 2절 그림 앞에는 한 문장만 둔다: «네모와 같은 색 줄이 그 값이다. JSON 줄은 서버 문서 예시에서 글자 그대로 옮겼다.»
- 프로젝트에 `korean-writing` 스킬이 있으면 긴 글은 그 규칙으로 쓰고, 3~8절 산문이 길면 `korean-writer` 에이전트에 재료를 넘긴다. 없으면 본 세션이 직접 쓴다.

### 7. 발행한다

- `--fragment` 조각을 보고서 2절에 그대로 넣는다(스타일·다크 모드 색·`data-scroll-ok` 가 들어 있다).
- 화면 폭 검사기(`tool.report_layout_check`)가 있으면 레포 루트에서 `python3 <tool.report_layout_check> <report.html> --out <폴더>` 가 0 이어야 한다. 없으면 폭 390px 과 1200px 두 가지로 직접 캡처해 넘침과 잘림을 눈으로 본다(`_shared/report-visual.md`).
- `claude-artifacts` 의 `publish_files` 로 발행하고, 결정 카드가 있으면 `declare_capabilities` 로 db 를 선언한다(`_shared/decision-page.md` §4).
- URL 은 장식 없이 한 줄로 준다. 브라우저를 자동으로 열지 않는다.

### 8. 답을 읽고 넘긴다

- `db_list`(collection `decisions`) 결과를 파일로 저장하고, `tool.decision_page` 가 있으면 `python3 <tool.decision_page> read <dp-spec.json> <answers.json>` 으로 읽는다(없으면 결과를 직접 읽는다). 항목 의견(`note`)에 질문이 있으면 다음 답에서 답한다.
- 결정 내용을 프로젝트의 결정 기록(`tool.decisions`, 없으면 `<private>/decisions/` 의 마크다운)에 남긴다(결정만, 진행 기록은 남기지 않는다).
- 개발 루프를 시작하고(`develop-looping-process` 가 있으면 그것), 이 보고서 URL 과 spec.json 경로를 계획 단계(P1)의 입력으로 넘긴다. 계획서의 «기획서 대조»·ROI 계약은 계획 단계가 쓴다.
- BE 가 고친 문서를 다시 주면 새 파일로 저장해 옛 `api-doc.md` 와 `diff` 하고, 바뀐 칸마다 앱을 깨는 변경인지 먼저 가른다. 옛 파일이 남아 있지 않으면
  그 사실을 적고 발행한 보고서의 JSON 줄·3절 표와 대조한다. 깨는 변경의 예는 응답 칸이 없어지거나 선택 칸이 되거나 null 을 허용하게 된 것, 칸의 타입이 바뀐 것,
  응답 enum 에 값이 늘어난 것, 요청 enum 에서 값이 빠진 것, 요청에 필수 칸이 생기거나 null 을 못 보내게 된 것이다.
  요청 칸이 null 을 허용하게 되거나 응답 칸이 null 을 안 주게 된 것은 깨지 않는다. 서버가 «없어도 받아 준다» 고 해도 문서 기준으로 판정한다.
  깨는 칸은 2절 네모와 3절 변환 줄을 고치고 4단계 `check` 를 새 문서로 다시 돌린다. 늘어난 enum 값은 앱이 모르는 값을 받을 때 그릴 모습도 3절에 적는다.

## 함정

- 문서의 예시가 실측이 아니라 가상 예시인 칸이 있다(창이 열린 때·오류 응답 등). 그 화면의 캡션에 «문서의 가상 예시» 라고 적고, 실빌드 QA 단계(개발 루프의 P4)에서 실측하도록 8절에 남긴다.
- 네모는 8개까지다(색이 8개). 넘으면 화면을 두 그림으로 나눈다(같은 캡처, 다른 네모 묶음).
- 그림은 폭 800px 이라 휴대폰에서는 옆으로 밀어 본다. 그 안내를 캡션에 적는다. 페이지 전체가 옆으로 넘치면 안 된다(화면 폭 검사가 본다).
- 캡처 크기가 화면마다 달라도 된다. 스크립트가 캡처의 실제 비율을 읽어 네모를 놓는다.
- 시안(Figma)과 캡처가 다르면 이 그림은 캡처 기준이다. 시안과 다른 점은 6절 결정이나 `_shared/spec-diff-marks.md` 의 표시로 다룬다.