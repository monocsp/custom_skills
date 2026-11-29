# 이해도 문서(visual spec) 형식 — 작성 가이드

기능에 착수하기 전, **내가 그 기능의 플로우와 위젯 구현을 어떻게 이해했는지** 사람이 한눈에 검수하도록 만드는 문서다.
Figma 화면 이미지 위에 위젯을 번호로 이어 붙이고, 플로우를 다이어그램으로 그리고, 끝에 QA 체크리스트를 둔다.

> 용도 구분 — 이 문서는 `<specs>/<feature>.md`(승인 게이트 스펙: 목적·GWT·State·Cubit 시그니처)와 다르다.
> 스펙이 "계약"이라면, 이 문서는 **"착수 전 이해도 검수"** 다. 둘 다 만들 수 있고 목적이 다르다.
> 상세 설계(치수·계약·코드 전체)는 `<impl>/<area>/<feature>.md` 가 원본이고, 이 문서는 그 위에 "그림"을 입힌 요약이다.

> 경로 자리표시자(`<specs>`·`<impl>`·`<area>`·`<docs>`·`<private>`, `tool.*`)는 `python3 "$DLP" paths` 의 키다(`$DLP` = develop-looping-process 스킬의 `scripts/dlp.py`).

**황금 예시(이 형식의 기준):** 원본 프로젝트에서는 설정 영역 이해도 문서 9종이 기준이었다(이 스킬에는 옮기지 않았다). 프로젝트의 `<impl>/<area>-understanding/` 에 이미 이 형식으로 쓴 문서가 있으면 그중 하나를 기준으로 삼는다.

---

## 언제 이 형식으로 쓰나

"기능 이해도 문서", "스펙 md", "화면+위젯 매핑 문서", "플로우를 Figma 이미지에 이어서 보여줘" 류 요청을 받으면
**기본값으로 이 형식**을 따른다. 출력 위치는 `<impl>/<area>-understanding/<feature>.md`,
이미지는 같은 폴더의 `img/`.

---

## 섹션 구조 (이 5개를 이 순서로)

```
# <기능명> — 플로우 & 위젯 구현 이해도

> 한 줄 용도(착수 전 리뷰용) + 상세 설계 원본 경로 링크.

## 1. 한눈에
  - 기능이 무엇이고 어디서 들어가는지 2~4줄.
  - "핵심 결정" 한 문단: cubit 분리 방식, port 직접주입, 미설계/대기 항목, 재사용/신규 여부 등.

## 2. 플로우 — 화면이 어떻게 연결되나
  - ```mermaid flowchart``` 1개: 진입 → 상태분기 → 화면전이 → 실패/취소 경로까지.
    미설계/대기 경로는 점선(stroke-dasharray)으로 구분.
  - 그 아래 각 화면을 순서대로: 화면 제목 + `![설명](img/<screen>.png)` + 1~2줄 설명.

## 3. 위젯 구현 매핑  ← 위젯 분해 = 키 부여 = ROI 정의 (plan-time key-first)
  - 메인 화면: `![widgets](img/<screen>.png)` — 번호 박스가 얹힌 주석 이미지(= ROI 키 위치 시각화).
  - 바로 아래 표: | 번호 | 위젯 | Figma 실측 | qa_key | importance | 구현 |
    · 번호 = 주석 이미지의 박스 번호와 1:1.
    · Figma 실측 = tree.json 실측값(치수 x/y/w/h, 색 hex, fontSize/weight/lineHeight). 추측 금지.
    · qa_key = `qa_<feature>_<object>[_<action|state>]`. **부여 기준 3질문** — ①사용자가 누르거나 입력하나
      ②시나리오에서 존재를 검증하나(빈/로딩/에러/성공) ③Figma 와 독립 비교할 ROI 박스인가 → 하나라도 yes 면 키,
      전부 no 면 `-`(키 없음). 기본 단위는 leaf 가 아니라 **group**(page/section/card/row/control/status) —
      카드 안 텍스트 각각엔 안 붙인다. 리스트 row 는 `qa_<f>_<collection>_item_<stable_id>`.
    · importance = `blocker`(visual-verify preflight 에서 노출 필수)/`normal`/`context`. '키 주지 마라' 부류라도
      AC 판정·화면 식별·브랜드/법적 고지·에러/빈상태 핵심 카피면 **여기서 승격**해 키를 준다(승인 때 사람이 확정).
    · 구현 = DS 컴포넌트명 / Cubit 메서드 / i18n 키 / screenutil 변환(.w/.h/.sp/.r). (qa 키는 전용 열로 — 여기 중복 금지.)
  - **rois.json (기계 계약, 이 표의 SSOT)**: 이 표·번호박스 이미지는 `<docs>/<feature>.rois.json` 의
    **뷰**다(md 표 파싱을 자동화 입력으로 쓰지 않는다). entry = `{screen, state, roi_id, label, qa_key?,
    importance, figma_bbox[x,y,w,h(375pt frame-relative 실측)]|figma_node}` — 기능당 1개 파일, **커밋 대상**,
    Phase 1 산출물(사람 승인 범위). 소비: 구현(P2)이 qa_key 를 계약대로 심고(그룹 ROI=`QaRegion`, 인터랙션
    위젯=기존 `ValueKey` — 같은 키 겹쳐 감싸기 금지), visual-verify(P3)가
    `widget_roi_compare.py --map <feature>.rois.json` 으로 위젯-ROI 대조. 황금 예시: 프로젝트에 이미 있는
    `<docs>/*.rois.json`(없으면 이 절의 entry 형식).
    annotate.py 의 boxes.json 도 rois.json 에서 파생(번호·bbox 이중 정의 금지).
  - 보조 화면이 있으면 "### 보조 화면 — <이름>" 으로 같은 패턴 반복.
  - 서브컴포넌트(뱃지/카드/토글 등 작은 프레임)는 번호박스 없이 클린 이미지 + 작은 표.
  - (기존 이해도 문서 9종은 구 4열 표 그대로 둔다 — 소급 안 함. 새 문서·그 기능 재터치부터 이 형식.)

## 3b. 데이터 매핑 그림  ← 시안↔JSON↔Entity 를 선으로 (datamap.py)

서버 응답을 그리는 화면이면 **반드시 넣는다.** 표만 주면 "이 필드가 화면 어디로 가는지"를
리뷰어가 머릿속에서 재조립해야 한다 — 그림으로 주면 즉시 붙는다(2026-08-19 실증).
사람에게 물을 것(`decide`)도 이 그림 위에 노랑 점선으로 얹어, 문의를 **글이 아니라 그림으로** 올린다.

## 4. Cubit & 데이터 흐름
  - 의존 트리(ASCII): Page → BlocProvider(들) → Cubit → Repository → Provider → ApiManager.
  - cubit별 State union(sealed+Equatable, base4+변형) · 공개 메서드 · 재진입/isClosed 가드 · previousData 보존.
  - 엔드포인트 표(있으면): | method | path | 응답 언랩 | 비고 |. 경로는 정확히.

## 5. QA 체크리스트  ← 항상 마지막
  - (a) 기능 동작  (b) Cubit 중첩/재진입/상태전이  (c) 코드/종속성
  - 각 항목 `- [ ]` 체크박스. 마지막은 게이트 green 한 줄.
```

---

## 툴체인 레시피

### 1) Figma 화면/위젯 추출 (figma-sync 의 extract_doc)

```bash
cd <스킬 폴더>/../figma-sync/tool
# 프레임 1개(또는 그 자식 프레임들) → PNG(2x) + tree.json + texts.json + typography.md
dart run bin/extract_doc.dart --url "https://www.figma.com/design/<FILE>/x?node-id=<1234-5678>" \
  --out <작업폴더>/<key> --out-direct --force-overwrite
```
- `tree.json` = 좌표/치수/색/effect/레이아웃 실측(SSOT). `node.bbox = {x,y,w,h}` (절대좌표).
  frame-relative 좌표 = `node.bbox - root.bbox`.
- `texts.json` = 모든 TEXT 노드 평탄화(실제 문구·폰트). 문구는 여기서 인용.
- PNG 는 2x(375 프레임 → 750px 폭). S3 다운로드가 가끔 끊기면 같은 명령 재실행(재시도).
- 토큰/파일키는 `<스킬 폴더>/../figma-sync/.env`(gitignored). 파일키는 `--url` 로 노드별 override 가능.

### 2) 위젯 번호 박스 주석 (annotate.py)

도구: `tool.annotate`(`dlp paths` — 원본은 이해도 폴더의 `annotate.py`, PIL, 표준만). 없으면 PIL 로 같은 번호 박스를 그린다.

```bash
# boxes.json = [{"n":1,"label":"뒤로","x":20,"y":50,"w":44,"h":44}, ...]  ← frame-relative 좌표
python3 <tool.annotate> <src.png> img/<out>.png <boxes.json> <frameWidth>
```
- 좌표는 §1 의 frame-relative(= `node.bbox - root.bbox`). `frameWidth` = `root.bbox.w`(풀스크린이면 375, 생략 시 375).
- 번호 박스는 §3 표의 번호와 1:1. 박스가 표보다 많거나 적으면 안 된다.
- boxes.json 은 `<feature>.rois.json`(기계 계약)에서 파생한다 — 번호·bbox 를 두 파일에 따로 쓰지 말 것(드리프트).
- 서브컴포넌트는 주석하지 말고 클린 PNG 그대로 임베드.

### 3) 데이터 매핑 그림 (datamap.py) — **JSON·Entity 연결은 표가 아니라 그림으로**

도구: `tool.datamap`(`dlp paths` — 원본은 이해도 폴더의 `datamap.py`, 표준 라이브러리만). 없으면 이 절을 건너뛰고 §4 표로 적는다.

annotate.py 가 "이 위젯이 몇 번인가"를 그린다면, 이건 **"그 위젯에 어떤 값이 들어오나"** 를 그린다.
시안 왼쪽 · 응답 JSON 오른쪽 · 그 사이를 **선으로 잇고**, 각 JSON 경로 밑에 앉을 **Entity 필드**를 적는다.

**repo root 에서** 실행한다(spec 의 `image` 는 repo-relative):

```bash
python3 <tool.datamap> <spec.json> <out.html>
python3 <tool.datamap>            # 인자 없이 = 전체 스키마 출력
```

`spec.json` 은 **최상위 래퍼 + rows 배열**이다(행 배열만 두면 안 된다).
⚠️ 아래 예시는 설명용 `jsonc`(주석 포함)다 — **`//` 주석을 지우고 엄격 JSON 으로 저장**해야 한다:

```jsonc
{
  "title": "탐색 일지 상세 — 시안과 응답 JSON 매핑",
  "subtitle": "한 줄 설명(선택)",
  "image": "<impl>/<feature>/img/<frame>.png",  // repo-relative · 커밋되는 자리
  "frameWidth": 375, "frameHeight": 1017,                       // tree.json root.bbox 의 w·h
  "source": "GET /api/chat-session/{id}",                       // 오른쪽 패널 머리말
  "rows": [
    {"n":5, "label":"♥ 글리프", "box":[28,802,18,23],   // frame-relative (annotate.py 와 같은 규약)
     "json":"…meta.action.icon", "sample":"\"♥︎\"",
     "entity":"JournalContent.actionIcon", "status":"missing"}
  ],
  "notes": ["그림 아래 주석(선택)"]
}
```

필수: `title` · `image` · `rows[].{n,label,box,json,status}` · `frameHeight`.
**`status` 에 기본값은 없다** — 빠뜨리면 실행이 거부된다(예전엔 조용히 `wired` 로 흘러
decide 항목이 결정 큐에서 사라졌다). 스펙이 틀리면 **행 번호와 함께** 이유를 찍고 멈춘다.

`status` 3종이 선 색·모양을 정한다:

| status | 선 | 뜻 |
|---|---|---|
| `wired` | 초록 실선 | 이미 배선돼 화면에 뜬다 |
| `missing` | 빨강 점선 | 서버는 주는데 앱이 안 읽는다 |
| `decide` | 노랑 점선 | **⛔ 사람이 정해야 한다** ← 문의 항목을 여기 싣는다 |

- **행 순서는 시안 y 순서대로** 적는다(패널 배치가 그 순서를 따라가 선이 안 꼬인다).
- 좌표는 `tree.json` 실측(`node.bbox - root.bbox`) — 눈대중 금지. 프레임 밖이면 실행이 거부된다.
- **`image` 는 커밋되는 자리를 가리킨다.** `<private>/**` 원본 추출물은 미커밋(.gitignore)이라
  거길 가리키면 다른 워크트리에서 재생성이 깨진다 → 아래 4)처럼 `impl/<feature>/img/` 로 `cp` 한 뒤 그 경로를 쓴다.
- `<feature>.rois.json` 이 있으면 `figma_bbox`→`box`, ROI 라벨→`label` 로 **손으로 옮긴다**
  (자동 파생 스크립트는 없다 — rois.json 엔 `n` 이 없어 번호는 이 spec 이 소유한다).
- 출력은 자체 완결 HTML(이미지 base64 인라인) — `Artifact` 로 바로 발행해 사람에게 링크로 준다.
- 검수: 헤드리스 크롬으로 한 번 렌더해 **눈으로 본다**(선 겹침·글자 잘림은 코드로 안 잡힌다).
  **창 높이는 도구가 실행 끝에 알려주는 값을 그대로 쓴다**(`검수: --window-size=1280,NNNN`) —
  고정값으로 찍으면 행이 많을 때 아래 표가 잘려 검수가 헛돈다.
  `"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless --disable-gpu --screenshot=/tmp/x.png --window-size=1280,<도구가 알려준 값> --hide-scrollbars file:///<out.html>`

### 4) 이미지 배치
- 추출 PNG 를 `img/` 로 의미있는 이름으로 `cp`(예: `notice-empty-state.png`).
- MD 에서 상대경로 `img/<이름>.png` 로 임베드. 임베드한 경로가 실제 존재하는지 `ls` 로 확인.
- `<impl>/**` 의 이미지는 커밋 대상(IDE 렌더용). `<private>/**` 원본 추출물은 미커밋(.gitignore).

---

## 톤 & 검수

- 한국어 **-다체 기술문서** 톤. 번역투("~을 통해"·"~할 수 있습니다" 남발), 상투적 마무리, 기계적 병렬, 과한 괄호 주석 금지.
- 구현↔Figma 차이는 **정직하게 명시**(예: "구현 6종 vs Figma 5종 — 서버 계약 우선"). 추측 수치 금지 — tree.json 실측만.
- 산문은 `korean-writing` 규칙으로 쓴다(이해도 문서는 길어 `korean-writer` 에이전트에 재료를 넘기는 편이 낫다). 다 쓴 글을 다시 윤문하지 않는다 — 과윤문 금지.
- 표/코드/mermaid/이미지/경로/키/치수는 정확히. §5 QA 가 항상 마지막.

---

## 빈 골격 (복사해서 채운다)

```markdown
# <기능명> — 플로우 & 위젯 구현 이해도

> 착수 전 리뷰용 문서다. 내가 "<기능명>"을 어떻게 이해했는지를 Figma 화면과 번호로 이어 보여준다.
> 상세 설계(치수·계약·코드 골격)는 `<impl>/<area>/<feature>.md` 가 원본이다.

## 1. 한눈에
<기능 2~4줄 + "핵심 결정" 한 문단>

## 2. 플로우 — 화면이 어떻게 연결되나
\`\`\`mermaid
flowchart TD
  A[진입] --> B[상태/분기]
\`\`\`
### <화면 이름>
![<설명>](img/<screen>.png)
<1~2줄 설명>

## 3. 위젯 구현 매핑 (<화면 이름>)
![widgets](img/<screen-annotated>.png)
| 번호 | 위젯 | Figma 실측 | qa_key | importance | 구현 |
|---|---|---|---|---|---|
| 1 | … | x?? y?? w?? h?? · #hex · ??sp | qa_<feature>_<object> (또는 `-`) | blocker/normal/context | <DS 컴포넌트> · <i18n키> |

(이 표와 번호박스는 `<feature>.rois.json` 의 뷰 — rois.json 이 기계 계약(커밋 대상), §3 형식 절 참조.)

## 4. Cubit & 데이터 흐름
\`\`\`
<Page> → BlocProvider → <Cubit> → <Repository> → <Provider> → ApiManager
\`\`\`
- <Cubit>: State union · 메서드 · 재진입/isClosed 가드 · previousData 보존.

| method | path | 응답 언랩 | 비고 |
|---|---|---|---|
| GET | … | … | … |

## 5. QA 체크리스트
**(a) 기능 동작**
- [ ] …
**(b) Cubit 중첩 / 재진입 / 상태전이**
- [ ] …
**(c) 코드 / 종속성**
- [ ] …
- [ ] 게이트 green: `dlp gates` 의 명령 전부(기본 `dart format`·`flutter analyze`·`flutter test`).
```
