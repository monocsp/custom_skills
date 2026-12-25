---
name: visual-verify
description: 화면 구현 뒤 Figma 시안과 구현 화면을 위젯 단위로 시각 대조 검증한다. "이 화면 Figma 랑 맞는지 비교해줘", "픽셀 비교", "visual verify". 개발 루프 P3. 화면 구현 후 "Figma 디자인 vs 실제 구현 화면"을 위젯 단위로 시각 대조 검증한다. ① Figma frame 을 extract_doc 으로 실측 추출(PNG+tree.json) 또는 비공개 작업 폴더(`private_dir`)의 기존 추출물 재사용 ② iPhone 시뮬레이터에 QA 토큰으로 띄워 해당 flow 의 모든 상태(빈/로딩/성공/에러/입력단계/시트/토스트)를 전수 캡처 ③ P1 산출 `<feature>.rois.json`(위젯 ROI 계약)의 중요 위젯을 Figma tree ↔ ui_describe_all(QaRegion 키=AXUniqueId 정확일치)로 이어 위젯별 크롭 페어 + 번호 오버뷰 생성(widget_roi_compare, blocker 키 미노출=preflight FAIL), 정렬 잔차 detector(align_crop_diff)로 누락영역 보충 ④ 위젯별 크롭을 격리 서브에이전트(수는 부르는 루프의 정족수)에게 1개씩 줘 적대 교차검증(자평 금지·다수결, Codex 는 QA 결함 루프가 부를 때만 숨은 HIGH 재분류에 조건부로 쓰고 개발 루프에서는 부르지 않는다) ⑤ 차이 박스 주석 → 위젯단위 diff MD → 수정 → 재검증 반복. 트리거 — "이 화면 Figma 랑 맞는지 비교해줘", "디자인 대조 검증", "visual verify", "구현 화면 vs 시안 검증", "픽셀 비교", "위젯 매핑 맞나 봐줘". 7단계 개발 루프의 P3(시각 대조) 담당.
---

# /visual-verify — Figma 시안 vs 구현 화면 위젯 단위 적대 대조

> 정책: **대화가 압축된 뒤에는 이 파일을 다시 연다.** 압축 뒤에는 이 파일의 앞부분(약 5,000토큰)만 다시 붙어서 «재검증»·«gotchas»·«산출물 취급» 같은 뒤쪽 절이 빠질 수 있다.
> 명령을 묶고 출력을 줄이는 방법은 [토큰을 아끼는 작업 방식](../_shared/token-thrift.md)을 따른다.

> **경로 규약.** 아래 `<docs>`·`<impl>`·`<area>`·`<private>`·`<feature_root>`·`<bundle_id>`·`device.*`·`tool.*`·`ref.*` 는
> 하드코딩된 값이 아니라 **조회 결과**다. 프로젝트마다 다르므로 시작할 때 한 번 묻는다.
>
> ```bash
> SK=<이 스킬 폴더>/..                                   # 스킬 루트(형제 스킬이 여기 있다)
> DLP="$SK/develop-looping-process/scripts/dlp.py"
> python3 "$DLP" paths --feature <feature>   # docs= impl= area= private= rois= bundle_id= device.* tool.* ref.* ci.remote=
> python3 "$DLP" gates                       # 이 프로젝트의 게이트 명령, 한 줄에 하나
> ```
>
> 설정은 프로젝트 루트 `.dlp/config.json` — 없으면 기본값으로 돈다. 없는 값(`(없음)`)은 추측하지 않는다.
> 기준 기기·배율·디자인 폭은 `device.name`·`device.scale`·`device.design_width`(기본 iPhone 16 Pro · 3 · 375)다.
> 아래 본문의 «375»·«402»·«×3» 은 이 기본값으로 든 예시다. 다른 값이면 그 값으로 바꿔 읽는다.
> DS 컴포넌트는 «DS 토글»·«DS 텍스트» 처럼 역할 이름으로 쓴다. 실제 클래스 이름은 `ref.design_system`(컴포넌트 레지스트리)에서 찾는다.

> 정책: **검증 단위 = 위젯(ROI)**. LLM 통짜 눈대중 대신 `widget_roi_compare.py` 로 위젯별 크롭 페어를 만들어 judge 에게
> 1개씩 준다(§3 1차 경로). 눈대중 금지 — "비슷해 보인다" 로 PASS 하지 않는다.
> Figma 측 실측 = `extract_doc` 의 `*.tree.json`(좌표·색·폰트) 또는 `<feature>.rois.json` 의 `figma_bbox`. 구현 측 =
> 시뮬레이터 `ui_describe_all`(**QaRegion 심은 키는 `AXUniqueId` 로 정확일치; raw ValueKey 만인 위젯은 null → 라벨 폴백**)
> + `screenshot`(픽셀).
> 색·radius·그림자·장식 카드는 a11y 에 안 뜨니 크롭 시각판정 + `align_crop_diff` 백스톱으로 본다(ui_describe_all 로 단정 금지).
>
> 정책: 검증은 **iPhone 시뮬레이터**로 한다(모델 고정 없음). 여러 sim 이 부팅돼 있으면 그중 하나를 골라 세션
> 내내 그 UDID 로 고정한다(다른 개발자의 flutter run 침범 금지). 비교는 절대 px 가 아니라 비율로 보니 어떤
> iPhone 이든 무방 — 단 좌표·스케일은 그 sim 의 실제 논리 해상도를 쓴다(아래 좌표 규약).
>
> 정책: 한 화면이 아니라 그 **flow 의 상태 전수**를 본다 — 빈·로딩·성공·에러·입력 각 단계·오버레이·시트·
> 토스트까지. 상태 하나라도 빠지면 그 상태의 드리프트를 못 잡는다.
>
> 정책: 자평 금지. ③의 후보는 격리 서브에이전트의 **다수결**로만 확정한다. 표결 수(`agree_count`)에는 격리 검증자 표만
> 넣는다. ③ 메인 에이전트의 판단과 기계 탐지(widget_roi_compare·align_crop_diff)는 근거로 붙이되 표결 수에 넣지 않는다.
> 격리 검증자 가운데 과반이나 동수가 같은 위젯을 짚으면 confirmed 다. 옛 리비전처럼 3명이면 2명 이상, 검증 정책 리비전처럼
> 2명이면 1명 이상이다(아래 «적대 비교»). ①~④ 는 읽기·실행 전용(코드·git 무변경), ⑥ 수정만 메인이 하고 ⑦로 재검증한다.
> Codex 는 표로 세지 않는다. 개발 루프(P3)로 돌 때는 Codex 를 부르지 않는다. QA 결함 루프가
> §1~5 대조로 부를 때만, 한 라운드의 MED·LOW(`minor`·`nit`)가 많으면 «숨은 HIGH» 를 묻는다
> (조건 = [정본](../../agents/isolated-adversarial-verifier.md) «정족수와 Codex», 아래 (b)).

## 언제 도나 — 입력

화면/flow 하나를 구현(또는 수정)한 직후, "시안대로 됐나"를 객관적으로 확인할 때. 인자로 셋을 받는다:

- **화면/기능명** — 예: `settings`, `notice`, `profile`. (구현 파일 `<feature_root>/<f>/ui/<f>_page.dart` 기준 — 기본 `lib/feature`.)
- **Figma node-id 또는 url** — 그 flow 의 frame(들). `?node-id=1234-5678` 또는 풀 url. 상태가 여럿이면 상태별 frame.
- **네비게이션 경로 + 상태 진입 방법** — 앱 실행 후 화면까지 가는 탭 순서, 그리고 각 상태를 어떻게 띄우는지
  (예: "토글 ON → 확인 입력 → 완료", "콜드스타트 → 첫 화면").

셋 중 모호한 게 있으면 **1줄만 되묻는다**(특히 네비 경로·상태 진입). 그다음 1)~7) 을 순서대로 돈다.

> ## ⛔ 기준 이미지는 **화면 프레임**이어야 한다
>
> Figma 는 **하위 프레임을 단독 렌더하면 반투명 요소를 불투명하게 그린다.** 그래서 오버레이·딤이
> 얽힌 화면에서 하위 프레임 export 를 기준으로 삼으면 **구현이 전부 "시안보다 흐리다"로 보인다.**
>
> 실측 예(같은 지점):
>
> | 기준 | 글로우 픽셀 | 판정 |
> |---|---|---|
> | 화면 프레임(`<화면 프레임 노드>`) | (100,97,97) | 앱과 **일치** |
> | 하위 프레임(카드만) | (221,139,255) | 앱이 7배 어두워 보임 → **오판** |
>
> 대조군(다른 화면의 본문 글, Figma fill = 흰 70%)도 동일: 화면 프레임 (209,208,207) = 앱,
> 하위 프레임 (255,255,255).
>
> **이 한 가지 실수로 한 라운드의 판정이 전부 오염된다** — 검증자 전원이 같은 잘못된
> 기준을 보면 다수결이 오히려 오판에 확신을 준다. **정족수는 관측의 독립성만 보장하고 기준의
> 정확성은 보장하지 않는다.**
>
> **규칙**
> 1. Figma 기준 이미지는 **화면 프레임 단위로**(디자인 폭 `device.design_width`, 기본 `375×812`) 뽑는다. 카드·오버레이만 따로 뽑지 마라.
>    화면 안 일부만 볼 거면 **화면 프레임을 뽑아서 crop** 한다.
> 2. **불투명도 판정은 이미지가 아니라 `tree.json` 의 `fills[].color`(8자리 hex)·`opacity` 로만.**
>    "시안보다 어둡다/밝다" 는 tree 값을 인용하지 않으면 소견으로도 올리지 마라.
> 3. 검증자 프롬프트에 위 둘을 그대로 넣는다(§3 (a) 템플릿에 포함돼 있다).
> 4. 판정이 "전부 같은 방향"(예: 6건 모두 "구현이 더 어둡다")이면 **기준 이미지를 먼저 의심**하라.
>    개별 결함이 한 방향으로만 몰리는 일은 드물다.

## 재료 — 단일 출처 (눈대중·기억 금지)

| 재료 | 경로 | 무엇을 |
|---|---|---|
| 기존 Figma 추출물 | `<private>/<area>/<state>.{png,tree.json,texts.json}` | **있으면 재추출 말고 그걸 쓴다**(375 프레임 2x export) |
| Figma 추출 도구 | [`../figma-sync/tool/bin/extract_doc.dart`](../figma-sync/tool/bin/extract_doc.dart) + 그 [`SKILL.md`](../figma-sync/SKILL.md) 모드2 | 없을 때만 frame → PNG(2x)+tree.json |
| tree 평탄화 헬퍼 | [`tool/tree_flatten.py`](tool/tree_flatten.py) | tree.json → 노드별 frame-relative 실측 표 |
| **위젯-ROI 대조**(1차) | [`tool/widget_roi_compare.py`](tool/widget_roi_compare.py) | `--map` 에 준 rois.json 의 ROI를 Figma tree/bbox ↔ ui_describe_all 위젯으로 이어 **라벨없는 크롭 페어 + 번호 오버뷰 + rough_metric** 생성(=judge 입력) |
| **크롭 detector 백스톱** | [`tool/align_crop_diff.py`](tool/align_crop_diff.py) | Figma↔sim 정렬 후 잔차 핫스팟 → rois.json 에 **없는** 의심영역만 보충. NCC 는 gate 아닌 정렬 메타데이터 |
| **ROI 계약(기계 SSOT)** | `<docs>/<feature>.rois.json`(`dlp paths --feature` 의 `rois=`) | `[{screen, state, roi_id, label, qa_key?, importance, figma_bbox(375pt)|figma_node}]`. **Phase 1(feature-plan) 산출물, 커밋 대상**(`<private>` 는 gitignored — 거기 두면 계약이 증발). §3 표·번호박스는 이것의 뷰. 황금 예시는 프로젝트가 이미 승인한 rois.json 하나 |
| 번호박스 주석 | `<impl>/<area>-understanding/annotate.py`(있으면) | 단일 캡처 위 번호박스(widget_roi_compare 가 overview 자동생성) |
| 위젯 매핑 형식 | `ref.understanding_format` §3 | §3 표·번호박스 = rois.json 의 **뷰**(표기 형식 참조용 — SSOT 는 rois.json) |
| QA 빌드 명령 | `qa_build_cmd`(`dlp paths`. 원본은 gitignored define 파일에 QA 토큰을 넣고 앱의 dev 자동 로그인이 읽었다) | dev 자동로그인 + 실데이터 |
| sim 구동 도구 | `tool.sim_drive`(있으면) · 없으면 ios-simulator / marionette MCP 직접 | 시나리오대로 누르기·캡처 |

좌표·스케일 규약(전 스테이지 공유):
- **frame-relative = `node.bbox − root.bbox`**(root = tree 최상위 frame). ③④의 박스 위치는 이걸 쓴다.
- 시뮬 **논리 좌표 = 부팅된 sim 의 논리 해상도**(`ui_describe_all` 이 보고하는 값 — 예 iPhone 16 Pro=402×874, SE=375×667). `ui_describe_all`·`ui_find_element`·`ui_tap` 전부 이 좌표계.
- 시뮬 **캡처 PNG = native = 논리 × 배율(devicePixelRatio — `device.scale`, Pro 계열 3x)**. 박스를 캡처 픽셀에 얹을 땐 논리 좌표에 그 배율을 곱한다(예 16 Pro=×3).
- Figma baseline = **`device.design_width`(기본 375pt)**, 구현 = **sim 논리 폭**(예 402pt). screenutil 이 `.w` 를 `deviceWidth/375` 로 비례 스케일하니
  절대 px 비교 금지 — **비율·상대위치·형태·색·굵기**로 본다(`tree_flatten --device-width <sim 논리 폭>` 로 환산값 인용).

---

## 1) 화면 상태 전수 캡처 (sim)

> 캡처·조작을 에이전트에게 맡길 때는 Agent 호출에 `model: "sonnet"`, `effort: "medium"` 을 넘긴다. 판정이 없는 일이라 이 값이면
> 되고, 안 넘기면 오케스트레이터의 Opus 를 물려받는다(develop-looping-process «역할별 모델·effort»). 판정은 ③의
> 격리 검증자가 한다.

먼저 그 flow 의 **상태 매트릭스**를 적는다(빈·로딩·성공·에러·입력 각 단계·오버레이·시트·토스트). 빠짐없이.

QA 토큰은 빌드에 박혀 앱의 dev 자동 로그인이 읽는다(원본: `--dart-define-from-file`). 그래서 **최초 1회만 `flutter run`
으로 설치**하면, 이후 상태 재진입은 `simctl launch` relaunch 만으로 자동로그인이 유지된다(재빌드 불필요).

```bash
# 부팅된 iPhone 시뮬레이터 UDID 확인 → 하나 골라 세션 내내 그 UDID 로 고정
xcrun simctl list devices booted | grep iPhone

# 최초 1회 — QA 토큰 박힌 dev 빌드 설치 (실데이터 자동로그인)
# 명령은 `dlp paths` 의 qa_build_cmd 를 쓴다. (없음) 이면 ref.app_rules·README 의 QA 빌드 절차를 따르고, 그것도 없으면 사람에게 묻는다.
# 원본 예: flutter run --flavor dev --dart-define-from-file=<dev 설정> --dart-define-from-file=<QA 토큰 파일> --dart-define=QA_MODE=true
<qa_build_cmd> -d <고른 sim UDID>
# 원본은 QA 플래그(QA_MODE=true)가 없으면 디버그 빌드라도 marionette 가 붙지 않았다(ios-simulator MCP 만 쓰면 없어도 된다)

# 이후 상태 재진입 — relaunch 만으로 로그인 유지 (토큰이 빌드에 박힘)
xcrun simctl launch    <고른 sim UDID> <bundle_id>
# 콜드스타트가 필요한 상태(예: 앱을 새로 띄울 때만 보이는 화면)는 terminate 후 launch
xcrun simctl terminate <고른 sim UDID> <bundle_id>
xcrun simctl launch    <고른 sim UDID> <bundle_id>
# bundle_id 가 (없음) 이면 추측하지 말고 사람에게 묻는다. tool.device 가 있으면 그 도구로 해도 된다.
```

네비게이션·캡처는 `tool.sim_drive` 가 있으면 그 도구로, 없으면 ios-simulator MCP 로 한다(전부 sim 논리 좌표). Xcode 27 맥북에서는 탭·스와이프 전에 입력 도구 준비가 필요하다([sim-input-xcode27.md](../_shared/sim-input-xcode27.md)):
- `mcp__ios-simulator__ui_describe_all` — 현재 화면 위젯 트리(논리 좌표·라벨·`qa_*` 키). **구현 측 실측 원천.**
- `mcp__ios-simulator__ui_find_element` — 라벨/키로 위젯 찾아 좌표 얻기.
- `mcp__ios-simulator__ui_tap` / `ui_swipe` — 인자의 네비 경로대로 진입(가능하면 `qa_*` 키, 없으면 좌표).
- `mcp__ios-simulator__screenshot` — 대상 상태 도달 후 캡처 → 스크래치패드 `sim_<state>.png`. 창 없이 `xcrun simctl io <UDID> screenshot <경로>` 로도 된다.

**상태가 로직상 잠기면 그 flow 를 실제로 태운다.** 예: 설정 화면의 한 토글을 켜야 보이는 화면이면 토글 ON → 필요한 입력 →
완료 토스트 → terminate/launch 로 콜드스타트 → 대상 화면. 매 상태 도달은 `ui_describe_all` 의 `qa_*` 키/타이틀로
검증한 뒤 캡처한다(엉뚱한 화면 캡처 방지).

키가 보여도 전환·페이드가 끝나지 않았을 수 있다. 잇따라 찍은 두 장이 상태 표시줄을 뺀 영역에서 같을 때 뒤의 장을 대조에 쓴다.
애니메이션이 계속 도는 화면은 끝내 같아지지 않으니 세 번까지만 찍고 마지막 장을 쓰되, 두 장 사이에서 달라진 요소의 이름을 보고에 남긴다.

> Figma 실측물이 `<private>/<area>/*.{png,tree.json,texts.json}` 에 이미 있으면 **재추출하지 말고** 그걸 쓴다.
> 없을 때만 추출하고, 추출 직후 `tree_flatten` 으로 기대값 표를 뽑는다:
>
> ```bash
> ROOT="$(git rev-parse --show-toplevel)"   # 프로젝트 루트 — 도구는 DLP_ROOT 로 받는다
> (cd "$SK/figma-sync/tool" && DLP_ROOT="$ROOT" dart run bin/extract_doc.dart \
>   --url "https://www.figma.com/design/<FILE>/x?node-id=<1-2>" \
>   --out <작업폴더 절대경로>/<state> --out-direct --force-overwrite)   # --out 상대경로는 tool 폴더 기준이 된다
> python3 "$SK/visual-verify/tool/tree_flatten.py" \
>   <작업폴더>/<state>/<state>.tree.json --device-width 402 --min-w 6
> ```

## 2) 좌 Figma · 우 구현 stitch (PIL)

상태마다 Figma PNG 와 sim 캡처를 **같은 높이로 리사이즈해 가로로 붙이고** 상단에 라벨을 박는다. 한 장에 두
시안이 나란히 있어야 사람·리뷰어 모두 1:1로 본다. 절대 px 가 아니라 **비율**로 비교한다는 걸 라벨에 명시.

```python
# scratch/stitch.py  — python3 scratch/stitch.py FIGMA.png SIM.png OUT.png
import sys
from PIL import Image, ImageDraw

H, PAD, LAB = 1400, 24, 44
def fit(p):
    im = Image.open(p).convert("RGB")
    return im.resize((int(im.width * H / im.height), H))

fig, impl = fit(sys.argv[1]), fit(sys.argv[2])
cv = Image.new("RGB", (fig.width + impl.width + PAD * 3, H + LAB + PAD), "white")
cv.paste(fig, (PAD, LAB)); cv.paste(impl, (fig.width + PAD * 2, LAB))
d = ImageDraw.Draw(cv)
d.text((PAD, 12), "FIGMA (375pt)", fill="black")
d.text((fig.width + PAD * 2, 12), "IMPL (sim, 비례비교)", fill="black")
cv.save(sys.argv[3])
```

```bash
python3 scratch/stitch.py <private>/<기능>/<state>.png scratch/sim_<state>.png scratch/stitch_<state>.png
```

## 3) 위젯-ROI 대조 입력 생성 → 적대 비교 (자평 금지 · 다수결)

> **1차 경로 = 위젯-ROI(권장). stitch 통짜 눈대중은 fallback 으로 강등**(rois.json 이 없고 즉석 ROI 작성조차 불가한 빠른확인·정렬 붕괴 시만).
> 근거: LLM 은 통짜 화면에서 정밀 공간 비교가 약하다. **검증 단위를 "명시된 중요 위젯(ROI)"으로 쪼개** judge 에게
> 라벨없는 크롭 페어를 1개씩 준다(에이전트가 "이 박스가 무슨 위젯인지" 알면 훨씬 정확). 정렬 스파이크 실증:
> Figma↔sim 은 "가로=폭비율 + 세로=단일 오프셋(자동)"으로 NCC 0.93~0.99 정합.

**(0) 입력 준비.** 상태별로 Figma `png`(+가능하면 `tree.json`), sim `screenshot`, `ui_describe_all` JSON 을 저장한다.
ROI 목록은 **P1 산출물 `<docs>/<feature>.rois.json`** 을 그대로 쓴다(기능당 1개, qa_key·importance·
figma_bbox 는 P1 승인으로 동결 — 여기서 새로 만들지 않는다). 없는 옛 화면만 즉석 작성하되(즉석본=스크래치, 미커밋·비동결 — P1 승인 계약 아님) **중요 위젯만 10~25개**(전체
a11y 노드 ROI화 금지 — Stack/리스트셀 폭증. 중첩은 parent/group 기본).

상태가 여럿이면 아래 두 도구를 상태마다 손으로 따로 부르지 않고 상태 목록을 반복문으로 돌린다. `--out` 은 상태마다 다른 폴더를 준다(같으면 앞 상태의
`roi_*.png`·`roi_compare.json` 을 덮어쓴다). 출력에는 상태별 종료코드, `machine_vote`·`outlier`·`alignment_outlier` 개수, `PREFLIGHT FAIL` 줄, 결과 폴더를 남긴다.
종료코드 2(`PREFLIGHT FAIL`)는 아래 ④대로 멈춘다. 판정자에게 주는 그림과 판정 단위(ROI)는 그대로다.

```bash
# 라이브 sim 주의: 여러 sim 이 부팅돼 있으면 반드시 --udid/-u 로 고른 sim 만 타겟(다른 개발자의 flutter run 침범 금지).
python3 "$SK/visual-verify/tool/widget_roi_compare.py" \
  --figma-png <figma.png> --sim-png <sim.png> \
  --map <docs>/<feature>.rois.json --screen <screen> --state <state> [--step <step>] \
  --sim-describe <ui_describe_all.json> [--figma-tree <tree.json>] \
  --sim-width <sim 논리 폭> [--design-width <device.design_width — 기본 375>] \
  --out <작업폴더>/roi
# --sim-width = 부팅 sim 논리 폭(ui_describe_all 루트 폭; 예 16 Pro 402·SE 375). 생략 시 402(16 Pro) 기본 — 다른 기기면 필수 지정(안 주면 조직적 오차).
# --step = 화면 하나에 단계가 cubit 상태로 바뀌는 기능(가입 온보딩 등)에서 같은 qa_key 가 단계마다 다른 bbox 를 가질 때만.
# → overview.png(번호박스), roi_<id>.png(좌Figma·우구현 크롭 페어), roi_compare.json(present·rough_metric)
# 백스톱: rois.json 에 없는 의심영역 보충 (align 도 같은 --sim-width)
python3 "$SK/visual-verify/tool/align_crop_diff.py" <figma.png> <sim.png> --sim-width <sim 논리 폭> --out <작업폴더>/backstop
```

> **라이브 sim 실측 규약(검증됨):** ① **`QaRegion` 으로 심은 키와 DS 인터랙션 컴포넌트의 qa 키는 `AXUniqueId` 로
> 노출**된다(`Semantics.identifier` → iOS accessibilityIdentifier; frame = 실제 bounds) — 도구가 `qa_key_exact` 로
> 정확일치 매칭한다(`QaRegion` = 키를 `Semantics.identifier` 로 노출하는 프로젝트 래퍼의 원본 이름). 원본 DS 는 인터랙션
> 컴포넌트(DS 토글·DS 하단 버튼·DS 대화상자 버튼·DS 아이콘 버튼)가 자기 `ValueKey('qa_...')` 를 **스스로 미러링**했다.
> **그 외 raw `ValueKey` 만 있는 위젯(구형 화면·미지원 컴포넌트)은 여전히 null** → 라벨(AXLabel)+위치 폴백.
> ⚠ DS 텍스트 위젯이 `semanticsLabel` 에 **원문**을 넣으면 AXLabel 폴백은 그대로 안전하지만, 렌더 문자열에 줄바꿈 제어용
> joiner(U+2060)를 넣는 위젯이면 **marionette 의 텍스트 기반 탭이 긴 문구(원본 실측 18 grapheme 초과)에서 깨진다** —
> 그런 위젯은 `qa_*` key 나 좌표로 탭해라. ② QaRegion 을
> 안 씌운 장식 카드 컨테이너는 a11y 트리에 안 뜬다 — 그 ROI 는 자식 union 근사가 되므로 rough_metric 크기차 **단독
> FAIL 금지**(a11y bounds ≠ paint). ③ `rough_metric` 은 **2-tier** — `outlier`(약한 플래그, 시각 확인 필요) /
> **`machine_vote`**(|dw|·|dcx| ≥ 0.06 = 근사 오차로 설명 안 되는 폭·위치 드리프트 → **다수결에 기계표 1로 합류**하는
> confirmed 후보). 통제 실험(버튼 ~11% 폭 결함) 실증: **타이트 크롭은 대칭 여백을 정규화로
> 지워** 격리 시각 검증자 다수가 놓쳤고, 이 기계표·overview·stitch 가 잡았다. 단 기계표는 자동 확정이 아니라 1표 — 라벨
> 폴백이 카드 내부 텍스트 노드에 붙으면 dw 오탐이 나므로(input_card 사례, **카드류 ROI 에 qa_key 필수인 이유**) judge 가
> 밴드 크롭으로 기각할 수 있다. ④ blocker ROI 의 qa_key 가 안 잡히면 **⛔ PREFLIGHT FAIL**(키 드리프트·미노출) — 대조를
> 진행하지 말고 P2 로 되돌린다. ⑤ 도구 자동 산출 2종: **`alignment_outlier`**(figma 에선 같은 좌x 정렬 그룹인데 impl 에서
> 혼자 어긋난 위젯 — "버튼만 홀로 inset" 류의 도구화)와 **풀-밴드 크롭 `roi_*_band.png`**(edge_sensitive 또는 machine_vote
> ROI 를 화면 좌우 끝까지 잘라 위 FIGMA/아래 IMPL — 빨간 틱 = figma 기대 경계. 폭/여백 판정은 타이트 크롭이 아니라 이걸로).

**(적대 비교)** 상태마다 **독립 검증자(격리 서브에이전트)**에게 **overview 1장 + ROI 크롭 페어(+백스톱 unmapped 크롭)**
를 주고 각자 **ROI(roi_id) 단위**로 불일치를 뽑게 한 뒤, 상태별 종합자가 병합·`agree_count` 집계 → **과반이 짚었거나 동수인 것을
confirmed** 로 본다. 검증자 수는 부르는 루프의 정족수다. 개발 루프의 검증 정책 리비전(검증 정책 표지 `verify_rule` 이 붙은 리비전)은 2명이라 한 명만
짚어도 confirmed 이고, 옛 리비전은 3명이라 2명 이상이 짚어야 confirmed 다([정본](../../agents/isolated-adversarial-verifier.md)
«라운드·종료·마무리 정리»·«정족수와 Codex»). 표결 수는 격리 검증자 표만 센다. 내 ③ 판단과 기계 탐지는 근거로 붙일 뿐 표결 수에 넣지 않고, 자력으로 PASS 하지 않는다. (rois.json 도 즉석 ROI 도 없는 빠른확인만 **fallback**: 아래 §2 stitch 를
격리 검증자(정족수만큼)에게.)

각자 같은 JSON 스키마로 뽑는다:
`[{widget, figma, impl, kind, severity, likely_intended_staging, fix_hint}]`
— `kind` = `layout`/`icon`/`color`/`typography`/`spacing`/`presence`,
`severity` = `blocker`/`major`/`minor`/`nit`(정본의 HIGH = `blocker`·`major`, MED = `minor`, LOW = `nit`),
`likely_intended_staging` = 의도적으로 뒤로 미룬 차이면 true(예: 다음 단계로 미룬 기능) → 차이로 **기록은 하되 별도 표시**, 결함 카운트엔 안 넣음.
> **⛔ staging 강등 게이트(오분류 방지).** `likely_intended_staging:true` 는 사유가 **①`no_figma_source`(Figma 원본 없음=디자이너 미작업) ②`explicitly_phase2`(명시적 2차 기능) ③`dpr_artifact`(DPR/환경)** 중 하나일 때만 — `fix_hint` 에 그 사유 토큰을 1줄로 남긴다(임의 사유 예: "figma-sync 등록 후"·"placeholder"·"추후 교체" 는 **무효** → confirmed 결함). **`kind=icon` 이고 그 위젯의 Figma 벡터 노드가 존재하면 staging 강등 절대 금지 = 기본 confirmed 결함**(Figma 에 있으면 SVG export 가 정답, CustomPaint 근사·미룸 아님. `ref.app_rules`(기본 `AGENTS.md`) DS-first). 종합자는 근거 토큰 없는 staging 을 confirmed 로 되돌린다.
**단, 사용자가 명시적으로 요청한 항목(fix-requests 불릿·rois.json 요청)에는 `likely_intended_staging`(결함 카운트 제외)을 적용 금지.** 명시 요청과 배치되는 차이는 "표준이 맞다·플레이스홀더다"로 강등할 수 없고, 미반영이면 confirmed 결함(blocker)으로 남겨 사용자에게 ⛔BLOCK 으로 올린다(`ref.app_rules` 의 Explicit user request contract). 아래 프리플라이트가 이를 강제한다.

> **⛔ 명시 요청 대조 프리플라이트(drift 판정 전 필수).** 이 화면의 원 요청 목록(`<docs>/fix-requests-*.md` 해당 화면 불릿 + `<feature>.rois.json`)을 로드해 적대 검증자에게 이미지와 **함께 입력**으로 준다. 검증자가 추가로 답하게: "원 요청 각 항목이 구현에 반영됐나? 미반영·다르게 구현된 항목은?" **한 건이라도 미반영/변경이면 PREFLIGHT FAIL** — 그 화면은 blocker 키 미노출과 동급으로 처리하고, 자의적 "결함 아님" 판정으로 진행하지 말고 사용자에게 ⛔BLOCK 으로 올린다.
>
> **그 ⛔ 는 [결정 페이지](../_shared/decision-page.md) 로 올린다** — 이 스킬은 이미 위젯별 크롭과 실측 ROI(`<feature>.rois.json` 의 `figma_bbox`)를 갖고 있으니, 그 bbox 로 핀 좌표를 계산해 시안·구현 캡처 위에 질문을 꽂는다(눈대중 좌표 금지). 선택지는 「시안대로 고친다 / 구현을 정본으로 한다 / 2차로 미룬다」처럼 **고르면 어떻게 되는지**를 한 줄씩 붙이고, 추천안 하나에 `기본` 을 단다. 답은 `db_list` 결과를 결정 페이지 §5 의 읽는 법(프로젝트에 `tool.decision_page` 가 있으면 그 `read` 로, 없으면 손으로)으로 읽는다. 페이지를 냈다고 PREFLIGHT 가 통과되는 것은 아니다 — 답이 와야 진행한다.

**(a) 격리 서브에이전트(정족수만큼) — 병렬, 서로·내 결과 비공개** (Agent 툴 `subagent_type: "isolated-adversarial-verifier"`, 한 메시지에 정족수만큼 동시에.
읽기 도구만 가진다. `general-purpose` 로 띄우면 부모의 모델·effort(오케스트레이터면 Opus high)를 물려받는다.
**교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 둔다.** **개발 루프 P3 로 돌 때는 모델을 둘로 섞는다(P5·P6 과 같다).**
한 명은 Agent 호출에 `effort: "xhigh"` 만 넘겨 정의대로 Sonnet 으로, 다른 한 명은 `model: "opus"`, `effort: "high"` 를 넘겨 Opus 로 띄운다(이 개발 흐름 전체에서 Opus high 가 가장 높은 값이다).
이 규칙에 따라 3명 이상인 옛 리비전과, QA 결함 루프가 §1~5 대조로 부르거나 단독으로 «픽셀 비교» 를 할 때도
두 명 이상이면 한 명 이상은 `model: "opus"` 로 띄운다. 값은 Sonnet xhigh 와 Opus high 다.
근거는 정답표가 있는 크롭 쌍을 설정마다 판정해 견준 실험이다.
표 = develop-looping-process «역할별 모델·effort»):

> 너는 visual-verify 의 독립 시각 검증자다. 첨부 이미지 `scratch/stitch_lock.png` 는 좌=Figma 시안(375pt),
> 우=Flutter 구현 캡처(iPhone 시뮬레이터)를 가로로 붙인 것이다. Read 로 직접 보고, 같은 화면이어야
> 한다는 전제로 **구현이 시안과 다른 점만** 위젯 단위로 뽑아라. 절대 px 가 아니라 비율·상대위치·형태·색·굵기로
> 비교한다(screenutil 375→sim폭 비례 스케일 — sim 이 375 폭이면 1:1). 보는 항목: layout·icon·color·typography·spacing·presence(누락/잉여).
> 출력은 JSON 배열 `[{widget, figma, impl, kind, severity, likely_intended_staging, fix_hint}]` 뿐.
> `severity` 의 `blocker`·`major` 는 HIGH 다. 시안과 다른 차이(필수 내용·버튼 누락, 시안과 다른 겹침·가려짐, 위치 차이,
> 숫자 비교 도구(프로젝트에 있으면. 원본 `layout_compare.py`)의 «어긋남»)와 정해진 흐름을 막는 차이에 쓴다. `minor`·`nit` 는
> 시안이 정하지 않은 부분에만 쓴다(정의 = 에이전트 `isolated-adversarial-verifier` «심각도와 고치는 범위의 정본»).
> 같은 점·추측은 적지 마라. 의도적으로 뒤로 미룬 듯한 차이는 `likely_intended_staging:true`. 코드는 안 본다,
> 이미지만. (실측 표가 있으면 `tree_flatten` 출력을 함께 붙여 수치 근거로 인용시킨다.)
> ⚠ **불투명도는 눈으로 판정하지 마라(검증자 전원이 오탐을 낸 적이 있다)**: 반투명 요소(딤 위
> 오버레이·70% 텍스트·80% 카드·radial glow)는 Figma export 와 앱 합성이 **구조적으로 다르게 보인다.**
> "시안보다 어둡다/흐리다/글로우가 죽었다" 류는 **`tree.json` 의 `fills[].color`(8자리 hex, 예 `#ffffffb2`
> = 70%)·`opacity` 를 인용하지 않으면 적지 마라.** 인용 없는 밝기 소견은 자동 기각된다.
> ⚠ **크롭 착시 경고(통제 실험에서 검증자 전원이 오탐을 낸 함정)**: ROI 크롭은 각자 bbox 로 정규화돼 있어
> ① 폭이 다르면 종횡비가 달라져 **모서리 반경·높이가 다르게 보인다** — radius/height 는 크롭 인상이 아니라
> **tree 수치로만** 판정하라. ② 크롭에선 "화면 가장자리에서 얼마나 안쪽인지"(대칭 여백)가 안 보인다 — 폭/마진은
> **overview·`roi_*_band.png`(빨간 틱=figma 기대 경계)** 로 판정하라. `machine_votes`/`alignment_outliers`
> (roi_compare.json)가 있으면 그 ROI 를 우선 재확인하라(기계표 기각은 밴드 크롭 근거로만).
> ③ **폭을 맞춰 붙인 두 패널에서 px 를 직접 빼지 마라 — 그 둘은 px/pt 가 다르다.** 폭 정규화는 «같은
> 폭으로 보이게» 한 것이지 «같은 배율» 이 아니다. 시안 375pt 와 402pt 기기를 같은 폭으로 늘리면
> 배율이 **402/375 = 1.072 배** 갈리므로, **pt 로 완전히 같은 값도 px 로는 7% 달라 보인다.**
> 그래서 「높이가 7% 납작하다」·「배지가 10pt 돌출됐다」 같은 소견은 px 가 아니라 **각 패널의 px/pt 로
> 나눈 pt** 로 말해야 한다(px ÷ 그 패널 폭px × 그 패널 폭pt). 같은 검증자가
> 이 함정으로 **두 라운드 연속** 오탐을 낸 적이 있고, 자기 숫자를 자기 배율로 되돌리니 양쪽 다 규격대로였다.

**(b) Codex — 숨은 HIGH 재분류만, 조건부** (stitch 1장씩, `< /dev/null` 로 비대화):

개발 루프(develop-looping-process·develop-batch 의 P3)로 돌 때는 (b) 를 건너뛴다. QA 결함 루프가 부를 때만 쓴다.
Codex 는 매 상태마다 붙이지 않는다. 한 라운드에서 다수결로 모은 `minor`·`nit`(MED·LOW)의 합이 정본의 문턱
이상일 때만 부른다. 묻는 것은 «이 `minor`·`nit` 가운데 실제로는 `blocker`·`major`(HIGH)인 것이 있나» 하나다.
Codex 의 답은 표로 세지 않는다. 숨은 HIGH 라고 짚은 위젯은 tree.json 실측으로 다시 대조해 사실일 때만
HIGH 로 올린다(한 명만 짚은 지적과 같다).

```bash
codex exec -s read-only -c approval_policy="never" --skip-git-repo-check \
  -i scratch/stitch_lock.png \
  -o scratch/codex_lock.md \
  "이 이미지는 좌=Figma 시안(375pt), 우=Flutter 구현 캡처(iPhone 시뮬레이터)를 가로로 붙인 것이다. \
같은 화면이어야 한다. 절대 px 가 아니라 비율·상대위치·형태·색·굵기로 비교하라(screenutil 375→sim폭 비례). \
아래 minor·nit 목록 가운데 실제로는 blocker·major(시안과 다르거나 정해진 흐름을 막는 차이)인 것만 골라 \
JSON 배열로: [{widget, 기존_severity, 제안_severity, 근거}]. 없으면 빈 배열. 새 지적은 만들지 마라. <목록>" < /dev/null
```

> **codex 대용량 이미지 hang (실전 gotcha):** 큰 stitch 6장을 `-i` 로 한 번에 주면 10분+ 멈춰 안 돌아온다.
> **상태별 1장씩** 호출하고, 그래도 안 끝나면 프로세스를 kill 한다. Codex 는 표가 아니어서 없어도 격리
> 서브에이전트의 합의는 그대로 성립한다.

**합의 규칙** — (a) 격리 서브에이전트들의 결과를 상태별로 종합한다. `agree_count` 는 격리 검증자 표만 센다. ③나의 판단과
기계 탐지는 근거 칸에 같이 적되 표결 수에 넣지 않는다. (b) Codex 를 불렀으면 그 답도 표로 세지 않고 재분류 후보로만 쓴다:
- 격리 검증자 가운데 과반이나 동수가 같은 위젯을 짚으면 → **confirmed**. 옛 리비전(3명)은 `agree_count≥2`, 검증 정책 리비전(2명)은 한 명만 짚어도 동수라서 confirmed 다.
- 격리 검증자 3명 가운데 한 명만 짚었으면(옛 리비전) → tree.json 실측을 다시 대조해 사실이면 채택, 아니면 기각(노이즈로 한 줄 기록).
- 심각도 충돌은 보수적으로(더 높은 쪽). `likely_intended_staging` 은 confirmed 표에 두되 결함 카운트 제외.

> **기획서 대조와의 관계**([spec-diff-marks.md](../_shared/spec-diff-marks.md)). Figma 와의 차이가 계획서 «기획서 대조» 절이나 명시 요청 목록에
> 원문이 있는 사용자 결정과 같으면, 결함이 아니라 그 결정의 결과다. 판정 표의 `fix_hint` 에 `decided:` 다음으로 **결정 원문 한 줄**
> (사용자 요청 원문이나 결정 페이지 답 원문)을 그대로 인용한다. 종합자는 원문 인용이 없는 «결정의 결과» 판정을 confirmed 결함으로
> 되돌린다(staging 토큰 규칙과 같은 방식). 그 절에 아직 줄이 없으면 더하고 채팅에 한 줄로 알린다. 결정 원문이 없는 차이를 이 절에
> 새로 적어 결함에서 빼지 않는다. 그것은 위 staging 강등 금지를 어기는 일이다.

## 4) 차이 박스 주석 (PIL)

confirmed 불일치마다 stitch 위에 **색 박스 + 번호 라벨**을 얹어 사람이 한눈에 보게 한다(①입력 칸 ②아이콘
③버튼 식). 박스 위치는 Figma tree.json bbox(frame-relative = `node.bbox − root.bbox`)와 sim `ui_describe`
좌표에서 계산하되, stitch 리사이즈 비율(`H/원본높이`)과 좌/우 패널 오프셋을 곱해 맞춘다.

```python
# scratch/annot.py  — boxes = [{n,label,side('fig'|'impl'),x,y,w,h}] 는 frame-relative
import json, sys
from PIL import Image, ImageDraw
cv = Image.open(sys.argv[1]).convert("RGB"); d = ImageDraw.Draw(cv)
boxes = json.load(open(sys.argv[2]))
H, PAD, LAB = 1400, 24, 44
fig_w = int(Image.open(sys.argv[3]).width * H / Image.open(sys.argv[3]).height)  # 좌 패널 폭
def scale(b):                      # frame(375/402) → stitch 픽셀
    base = 375 if b["side"] == "fig" else 402   # 402/874 = 부팅 sim 논리크기 예시(16 Pro) — 다른 기기면 교체
    k = H / (812 if b["side"] == "fig" else 874)   # 세로 기준 리사이즈 비율
    ox = PAD if b["side"] == "fig" else fig_w + PAD * 2
    return ox + b["x"] * k, LAB + b["y"] * k, b["w"] * k, b["h"] * k
for b in boxes:
    x, y, w, h = scale(b)
    d.rectangle([x, y, x + w, y + h], outline="red", width=3)
    d.text((x, max(LAB, y - 14)), f"{b['n']} {b['label']}", fill="red")
cv.save(sys.argv[4])
```

사용자 확인용 주석본은 **gitignore 영역**에 복사한다(커밋 금지 산물): `<private>/<area>/_vv-<feature>/`.

## 5) 위젯단위 diff MD (수정 지시서)

상태별 confirmed 표 + 한 줄 총평으로 정리한다. 이게 6) 수정의 지시서다.

```markdown
## visual-verify: <flow> — <state> (Figma <node-id> ↔ iPhone 시뮬레이터)
- 검증자: 격리 서브에이전트 <정족수> → 합의(agree_count 는 격리 검증자 표만). ③나·기계 탐지는 근거로만. Codex 를 불렀으면 재분류 결과를 따로 한 줄

| # | 위젯 | Figma 실측 | 구현 | kind | severity | agree | fix_hint |
|---|---|---|---|---|---|---|---|
| 1 | 목록 행 아이콘 | 72×72 · gap 12 | 64×64 · gap 8 | layout/spacing | major | 3 | `72.w` 정사각·`12.h` gap |
| 2 | 닫기 아이콘 | 라인 아이콘 | 채움 아이콘 | icon | major | 2 | 아이콘 카탈로그의 라인형 |
| 3 | 주 버튼 | fill #444444 r30 | r24 | color/layout | major | 2 | `30.r` |
| - | 보조 버튼 | 노출 | 없음 | presence | — | 3 | intended_staging(다음 단계로 미룸) — 결함 아님 |

총평: 목록 행 아이콘의 치수·gap 이 전반적으로 작음(HIGH). 색 토큰 1건. 보조 버튼은 의도적으로 미룬 항목.
```

## 6) 수정

diff MD 의 **HIGH(`blocker`·`major`)만** 고친다 — 레이아웃 앵커·아이콘 자산·색 토큰·누락 위젯. `minor`·`nit`
(MED·LOW)는 그 라운드에서 고치지 않고 diff MD 에 남긴다. 개발 루프의 검증 정책 리비전이면 P3~P5 를 모두 마친 뒤 P3 마지막 라운드의
MED·LOW 만 마무리 정리(`python3 "$DLP" add-triage`)로 다루고, 옛 리비전이면 `python3 "$DLP" add-deferred … --reason followup` 으로 적는다
(정본 «라운드·종료·마무리 정리»·«옛 규칙»). QA 결함 루프가 부를 때는 그 루프의 원장 규칙을 따른다. 치수는
`ref.app_rules` 의 규칙(원본: padding·margin·위젯 사이 간격은 절대값, 그 밖의 크기·폰트·반경은 `.w`·`.sp`·`.r`, 화면 높이에 비례해야 하는 값만 `.h`)·테마 색 확장(원본 `context.appColors`)·DS 컴포넌트 규칙을 지킨다(raw color 금지). 고친 뒤 게이트:

```bash
# ci.remote 가 있으면 그 명령으로 원격 게이트를 건다(원격은 보통 **푸시된 커밋만** 검사하니 커밋·푸시가 먼저다).
# 없으면 `dlp gates` 가 출력한 명령을 순서대로 전부 로컬에서 돌린다(실패 시 중단).
python3 "$DLP" gates | while IFS= read -r g; do eval "$g" || exit 1; done
```

⚠️ 원격 게이트의 호스트 가드·큐 같은 운영 규칙은 그 도구(`ci.remote`)의 문서를 따른다.

## 7) 재검증 (HIGH 0 될 때까지 루프)

수정 반영을 위해 재빌드/relaunch 한 뒤(`flutter run` 재실행 또는 hot restart), 2)~5) 를 다시 돈다. 새 stitch +
주석으로 **before/after 를 나란히** 대조해 그 결함이 사라졌는지·새 결함이 안 생겼는지 본다. confirmed HIGH 가
0이 될 때까지 반복한다. 개발 루프의 P3 로 돌 때 검증 정책 리비전은 가장 최근 라운드의 confirmed HIGH 가 0 이면 P3 검증을 마친다(1라운드 종료
표지가 있으면 1라운드부터, 없으면 2라운드 이상). 3라운드에도 HIGH 가 남으면 멈추고 원인 분석부터 한다(정본 «라운드·종료·마무리 정리». 라우터가 라운드마다
`add-cycle … --verifier-count` 로 기록한다). 옛 리비전은 confirmed HIGH 가 0 인 라운드가 `STREAK_CONVERGE`(2) 연속이거나, 1라운드
이상 돌고 가장 최근 라운드 사이클의 HIGH 가 0 이면 P3 완료다(`ROUND_CLOSE_MIN_BY_PHASE`)(`$DLP`, 라우터가 `--clean-streak`·`--round`·`add-cycle --high` 로 기록한다). OS 프롬프트가 끼는 동작(생체인증 등)은 시뮬에서 **실제로 띄워** 확인한다.

---

## gotchas

- **⚠️ 시뮬 생체(Face ID) 는 GUI 메뉴 말고 `notifyutil` 로 켜라.**
  `Features > Face ID > Enrolled` 는 **기기 창이 열려 있어야** 활성이다(Xcode 27 에는 Simulator.app 이 없어 이 메뉴 자체가 없다). `xcrun simctl boot` 로만
  띄우면 창이 없어 하위 항목이 `enabled=false` 가 되는데, AppleScript `click` 은 **성공한 것처럼
  참조를 돌려주고 실제로는 아무 일도 안 한다** — "클릭했는데 왜 안 되지"로 오래 헤맨다. 창 없이 되는
  정본 시퀀스(wix/AppleSimulatorUtils):
  ```bash
  xcrun simctl spawn <UDID> notifyutil -s com.apple.BiometricKit.enrollmentChanged 1
  xcrun simctl spawn <UDID> notifyutil -p com.apple.BiometricKit.enrollmentChanged   # -p 필수
  xcrun simctl spawn <UDID> notifyutil -p com.apple.BiometricKit_Sim.pearl.match     # 일치
  xcrun simctl spawn <UDID> notifyutil -p com.apple.BiometricKit_Sim.pearl.nomatch   # 불일치
  ```
  ⚠️ 등록 키는 `pearl.enrolled` 가 **아니다**. ⚠️ `killall Simulator` 는 부팅된 기기를 **전부** 내린다
  (다른 세션 시뮬까지 죽는다).


- **⚠️ 아이콘은 `size` 가 아니라 *잉크* 를 비교하라.**
  Figma tree 의 아이콘 bbox 는 **잉크(그려진 획의 외곽)** 인데, 우리 SVG 자산은 24 박스 안에 잉크가
  **박스보다 작게** 들어있는 경우가 많다. 그래서 Figma 잉크 치수를 DS 아이콘 위젯의 `size:` 에 그대로
  넣으면 화면엔 그보다 작게 그려진다 — `flutter analyze` 도 골든도 안 잡고, 육안으론 "조금 작은가?"
  수준이라 코드리뷰로도 안 잡힌다. 실측 사례:

  | 자산 | 잉크/박스 | `size:16` 이 그리는 실제 지름 |
  |---|---|---|
  | `info_circle.svg` | 20/24 | **13.3** (−17%) |
  | `backspace.svg` | 20.41/24(가로) · 15.20/24(세로) | 잉크 13.6×10.1 |

  판정법: 자산 SVG 의 path 를 stroke 포함해 bbox 계산 → `필요 size = 박스 × Figma잉크 / 자산잉크`.
  **두 축(가로·세로)이 같은 값으로 수렴하면 같은 글리프**이고, 갈리면 다른 노드를 쓰고 있다는 신호다.
  고칠 때 **레이아웃 슬롯은 Figma 값 그대로 두고 잉크만 맞춘다** — 슬롯을 건드리면 이웃 좌표가 따라
  움직인다(pill 폭 검산이 아이콘 슬롯 24 에 기대는 식). `SizedBox`(슬롯) + `Center`/`OverflowBox`(잉크)
  2층으로 나누고, **자산을 여백 없는 판으로 재export 하면 이 래퍼를 지운다**는 조건을 주석에 남겨라.
  ⚠ 검증자들은 절대 px 를 못 쓰니 **크롭 안에서 아이콘:글자 비율**로 이걸 잡는다 — 그 소견을 "크롭
  착시"로 기각하지 마라(비율은 정규화에 불변이다).

- **⚠️ 판정 병합을 `widget` 문자열 정확일치로 하지 마라 — 같은 결함이 흩어진다.**
  격리 검증자 3인은 같은 결함을 각자 다른 이름으로 적는다(실제: `info 아이콘 (ⓘ)` / `info 아이콘
  (안내문 좌측)` / `info 아이콘 (원형 i)`). 문자열로 묶으면 **3표짜리 confirmed 가 1표 single 3개로
  쪼개져** 그대로 버려진다. 문자열로 묶어 센 confirmed 수는 의미 단위로 다시 묶어 센 수보다 훨씬 적게 나온다. 병합은 **ROI + kind + 지목 대상**으로 하고, 종합자는 `single` 목록도
  반드시 읽어 같은 대상을 가리키는 항목을 손으로 합쳐라.

- **⚠️ 크롭에는 "화면 가장자리에서 얼마나 안쪽인지"가 안 보인다 — 그 축은 사람이 따로 봐라.**
  행 전체가 Figma 보다 4pt 오른쪽에 있어도(`Padding(left: 4)`) **크롭만 본 검증자는
  짚지 못한다.** 크롭이 각자 bbox 로 정규화되기 때문이다(구조적 사각 — 검증자 실력 문제가 아니다).
  `roi_*_band.png`(풀-밴드 크롭)와 tree 의 절대 x 를 종합자가 직접 대조해야 한다.


- **시뮬 생체인증(Face ID/Touch ID)은 자동화된다 — 손으로 메뉴 누르지 마라.** 앱이 띄우는 생체인증 프롬프트가
  뜨면 세션이 거기서 멈추는데, 아래 한 줄로 통과·실패를 골라 보낼 수 있다.

  ```bash
  # 등록은 1회만 — Features > Face ID > Enrolled (AppleScript 로도 됨)
  osascript -e 'tell application "System Events" to tell process "Simulator" \
    to click menu item "Enrolled" of menu 1 of menu item "Face ID" of menu 1 \
    of menu bar item "Features" of menu bar 1'

  xcrun simctl spawn <UDID> notifyutil -p com.apple.BiometricKit_Sim.pearl.match     # 얼굴 일치
  xcrun simctl spawn <UDID> notifyutil -p com.apple.BiometricKit_Sim.pearl.nomatch   # 불일치
  #   Touch ID 기기는 pearl → fingerTouch. 메뉴 단축키는 ⌥⌘M / ⌥⌘N.
  ```

  ⚠ **Enrolled 를 켜야 `getAvailableBiometrics()` 가 종류를 돌려준다** — 안 켜면 `BiometricKind.none`
  이라 생체 종류에 따라 달라지는 라벨과 아이콘이 기본값으로 뜬다(그게 결함처럼 보인다).
  생체 **없는** 기기 경로를 테스트하려면 반대로 Enrolled 를 꺼라.

- **다중 sim 부팅 시 udid 타겟 필수.** 여러 시뮬레이터가 동시에 부팅돼 있을 수 있고(다른 개발자가 SE 등에서 `flutter run`
  중일 수 있음), MCP/`simctl` 이 엉뚱한 sim 을 잡으면 남의 작업을 침범한다. **먼저 `xcrun simctl list devices booted` 로
  확인**하고, ios-simulator MCP 는 `udid` 파라미터로, `simctl` 은 UDID 인자로 **고른 sim 만** 콕 집는다. dart MCP
  `get_widget_tree` 는 실행중 flutter VM 에 붙으니(남의 run 일 수 있음) 이 스킬에선 쓰지 말 것 — 위젯 frame 은 `ui_describe_all`.
- **qa키 노출은 `QaRegion` 이 전제.** `Semantics.identifier` 를 심은 위젯만 `AXUniqueId` 로 잡힌다 — raw `ValueKey` 만 있는
  위젯(구형 화면·DS 내부)은 null 이라 라벨+위치 폴백. QaRegion 안 씌운 장식 카드는 트리에 없어 자식 union 근사 →
  rough_metric 크기차를 단독 결함으로 쓰지 말 것(a11y≠paint). blocker 키 미노출 = ⛔ preflight FAIL → P2 로 반려.
- **codex 대용량 이미지 hang.** 큰 stitch 여러 장을 한 번에 주면 10분+ 멈춘다. 상태별 1장씩 주고, 안 끝나면
  kill 한다. Codex 는 숨은 HIGH 재분류에만 조건부로 쓰는 도구라 표가 아니고 필수도 아니다.
- **Xcode 27 맥북은 입력 도구를 먼저 준비한다.** `ui_tap`·`ui_swipe` 는 idb_companion 1.7.8 을 그 기기의 기본 소켓
  (`/tmp/idb/<UDID>_companion.sock`)에 띄운 뒤에 된다. 옛 1.1.8 companion 이 붙어 있으면 rc 는 성공인데 입력이 버려진다.
  대안은 AXe(`axe tap -x <x> -y <y> --udid <UDID>`). Simulator.app 이 없어 `open -a Simulator` 는 실패하고, 캡처는 창 없이 된다.
  탭 뒤에는 rc 가 아니라 `ui_describe_all` 의 qa 키나 스크린샷으로 화면이 바뀌었는지 확인한다.
  글자 입력(`ui_type`)과 시스템 창 탭은 이 절차로 확인한 범위에 들어 있지 않다. 절차와 실측 = `../_shared/sim-input-xcode27.md`.
- **ui_tap 논리좌표 vs 캡처 native.** `ui_describe_all`/`ui_tap` 은 **sim 논리 좌표**, `screenshot` PNG 은
  **native = 논리 × 배율(예 16 Pro 3x)**. 캡처 픽셀에 박스를 얹을 땐 논리 좌표에 그 배율을 곱한다. 둘을 섞으면 박스가 어긋난다.
- **simctl relaunch 가 QA 로그인을 유지.** QA 토큰이 빌드에 박혀 있어(원본 `--dart-define-from-file`), 최초 1회만
  `flutter run` 으로 설치하면 이후 `simctl launch`/`terminate→launch` relaunch 만으로 자동로그인이 그대로다.
  매 상태마다 재빌드할 필요 없다(코드를 바꾼 6) 수정 뒤에만 재빌드).
- **Figma 375 vs 구현 402 비례.** 절대 px 비교 금지. screenutil 이 `.w` 를 `402/375` 로 비례 스케일하니
  비율·상대위치·형태·색·굵기로 본다. `tree_flatten --device-width 402` 의 환산값을 인용.
- **시뮬 키보드 IME 가 ASCII 를 깨뜨림.** `ui_type` 으로 PIN·영문 입력 시 한글 IME 가 물려 ASCII 가 깨질 수
  있다. 숫자패드 등은 화면의 키를 `ui_tap` 으로 직접 누르고, 입력 결과를 `ui_describe_all` 로 검증한 뒤 진행.
- **sim stale 설치.** 재빌드했는데 구 코드가 렌더되면 `xcrun simctl uninstall <고른 sim UDID> <bundle_id>` 후
  다시 `flutter run`.
- **빈/로그인 화면이 잡히면** QA 토큰(`qa_build_cmd` 가 읽는 비공개 define 파일) 누락 — 더미 토큰이면 401 빈 화면이라 시각 검증
  불가. 토큰 채워 재설치 후 검증.

## 출력 — 불일치 표 + 권고

상태별 diff MD(§5)를 모아 보고한다. 차이는 **정직하게** — 구현이 시안과 다른 게 서버 계약/의도된 staging 이면
그 사유를 fix_hint 에 밝히고 결함 카운트에서 뺀다(추측 수치로 결함을 만들지 말 것). **단 사용자 명시 요청과 배치되는 차이는 카운트 제외 대상이 아니다** — "표준이 맞다·플레이스홀더다"로 강등하지 말고 열린 ⛔BLOCK 으로 남겨 사용자에게 올린다(위 프리플라이트). confirmed HIGH 가 0이면
**PASS**. 한국어 보고는 `korean-writing` 규칙으로 쓴다.

## 산출물 취급

- `sim_*.png`·stitch·주석본 등 `<private>/**` 이미지는 **커밋 금지**(런타임 가치 0, bloat). 작업은
  스크래치패드, 사용자 확인용 주석본만 `<private>/<area>/_vv-<feature>/`(gitignored)에 둔다.
  `.gitignore` + [`pr`](../pr/SKILL.md) 스킬 0단계(`tool.clean_qa_artifacts`, 없으면 가드 grep)가 정리한다.
- 검증을 이해도 문서로 남기면 `<impl>/<area>-understanding/<feature>.md` 형식
  (understanding-doc-format §3 의 "번호·위젯·Figma 실측·구현" 표) — 그 폴더 `img/` 이미지만 커밋 대상.
- `tree.json`/`texts.json` 은 일회성 확인이면 미커밋, 스펙 근거로 쓰면 커밋(figma-sync 산출물 취급 표 참조).
