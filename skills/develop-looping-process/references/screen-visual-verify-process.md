# 설정화면 visual-verify 검증 프로세스 (화면당 9단계)

> app-lock 에서 검증된 루프를 나머지 화면(login-info · notification · notice · feedback · app-info · account-delete)에 그대로 적용하는 순서·체크·유의점. 한 화면을 끝까지 돌린 뒤 다음으로 넘어간다(병렬 수정은 파일 충돌 위험이라 화면 단위 직렬). 도구 레시피는 `../visual-verify` 와 동일.

## 재료 위치
- Figma 실측: `<private>/<area>/<screen>/*.{png,tree.json,texts.json}`(375 프레임, 2x export). `tree.json`=bbox(프레임상대=node-root), `texts.json`=색(#hex)/폰트크기.
- **위젯 ROI 계약**: `<docs>/<feature>.rois.json`(P1 산출, 커밋 대상) — 위젯-ROI 대조(`widget_roi_compare.py`)의 기계 입력. QaRegion 심은 qa_key 는 `ui_describe_all` 의 `AXUniqueId` 로 정확일치 매칭, blocker 키 미노출=preflight FAIL(P2 반려). 상세는 `../visual-verify/SKILL.md` §3.
- sim: `device.name`(기본 iPhone 16 Pro) 한 대, UDID 는 `dlp set-sim` 으로 브랜치에 점유 + QA 토큰(프로젝트의 dev 비밀 설정 파일, relaunch 유지).
- 산출물: gitignore 영역 `<private>/<area>/<screen>/_vv-<screen>/`(stitch·주석·diff MD 사본), 작업본은 scratchpad.

## 순서 (화면당)

**0. 스코프 — 플로우/상태 전수 목록**
- 화면의 모든 상태를 적는다: 기본 · 빈(empty) · 로딩 · 성공 · 에러 · 입력단계 · 시트/오버레이 · 토스트 · 서브화면 · 다단계 플로우(예: account-delete 1~6).
- 각 상태마다 대응 Figma 프레임 파일을 찾아 매핑(없으면 "Figma 부재—디자이너 대기"로 명시, 추정 금지).

**1. 캡처 (sim, 순차)**
- QA 토큰 빌드 relaunch → 각 상태를 **실제 flow 로 진입**해 캡처(빈/에러도 조건 만들어 띄운다). `ui_describe_all`/`ui_find_element` 로 내비, `screenshot` 로 저장. 좌표=논리 402×874(ui_tap), 캡처=native 1206×2622(3x).
- 잠금화면류는 **콜드스타트(앱 완전 종료 후 재실행) 경로**로도 캡처(설정 플로우 캡처만으로 끝내지 말 것).

**2. stitch + 위젯단위 diff MD**
- 좌Figma·우구현 같은 높이로 stitch(PIL). Figma `tree.json` 좌표 + `texts.json` 색/폰트로 **위젯 하나하나** 대조: 존재 · 위치앵커 · 아이콘형태 · 색(#hex 실측) · 폰트크기/굵기 · 간격.
- 차이를 **이미지에 색박스+번호 주석**(PIL). diff MD 표 작성: `위젯 | Figma(실측) | 구현 | kind | 심각도 | intended_staging | fix_hint`.

**3. 적대 다수결 검증 (자평 금지)**
- 상태마다 격리 에이전트가 **독립** 비교 → 합의(agree_count≥2=confirmed). 이 합의 기준은 검증자 3명을 쓰는 개발 루프의 옛 리비전 기준이다. 검증 정책 리비전(검증 정책 표지 `verify_rule` 이 붙은 리비전)은 라운드마다 2명이고 한 명만 짚어도 confirmed 다(정본 `../../agents/isolated-adversarial-verifier.md` «라운드·종료·마무리 정리»). Codex 는 표로 세지 않는다. 개발 루프(P3)로 돌 때는 부르지 않고(2026-10-05 사용자 결정), QA 결함 루프가 부를 때만 MED·LOW 가 많은 라운드에 «숨은 HIGH» 를 묻는다(조건 = `../../agents/isolated-adversarial-verifier.md` «정족수와 Codex»). 부를 때 대용량 stitch 6장+ 를 한 번에 주면 hang 하니 상태별 1장 또는 소수로 준다.
- 데이터/환경 차이는 결함 아님(아래 유의점). intended staging 은 차이로 기록하되 표시.

**4. 수정 핸드오프 (에이전트)**
- 확정 diff MD 를 수정 에이전트에 넘긴다. HIGH 만 고친다(MED·LOW 는 defer — 정본 `../../agents/isolated-adversarial-verifier.md`). 검증 정책 리비전은 MED·LOW 를 defer 하지 않고, P3~P5 를 모두 마친 뒤 마지막 라운드 것만 마무리 정리로 다룬다(정본 «라운드·종료·마무리 정리»). 제약: 치수는 `ref.app_rules`(기본 `AGENTS.md`) 두 갈래(padding·margin·간격은 절대값, 그 밖은 .w/.sp/.r, 화면 높이 비례만 .h)·`context.appColors` 토큰(raw hex 금지)·ui/ 만·DS-first·기존 qa_* 키 유지. 게이트(`dlp gates` 전부) green. 커밋은 오케스트레이터(나)가.

**5. 재평가**
- 수정 후 격리 에이전트가 before/after 를 재평가한다(고친 게 맞는지, 회귀 없는지).

**6. 재 visual verify**
- 재빌드·재캡처·2~3 반복. before/after stitch 로 대조. **HIGH 0 될 때까지** 루프. 검증 정책 리비전은 정본 «라운드·종료·마무리 정리» 의 라운드 규칙(최근 HIGH 0 이면 마침 — 1라운드 종료 표지가 있으면 1라운드부터, 없으면 2라운드 이상 · 3라운드 HIGH 원인 분석 · 4라운드 HIGH 사용자 보고)을 따른다.

**7. 기능 QA 체크리스트**
- 화면 기능 동작 체크리스트 작성 + sim 실행: 탭·입력·네비게이션·복사·토글·에러표면·재진입가드·뒤로가기. 각 항목 PASS/FAIL 캡처.

**8. 시나리오 검증 (계획 → 실행)**
- understanding 문서의 Given-When-Then 시나리오별로 **검증 방법**(sim 조작 / bloc_test / 위젯test)을 계획표로 적고 실제 검증. 빠진 시나리오·테스트 갭은 보강(app-lock dot 시나리오9 처럼).

**9. 커밋 + 기록**
- 수정·테스트 커밋. 검증 기록 MD(차이표·다수결결과·QA·시나리오) 남김. 산출이미지는 gitignore 영역.

## 유의점 (결함 아님 — 올리지 말 것)
- **데이터 의존**: 소셜 아이콘 종류(QA계정 구글만), 유저ID 값, 공지/문의 건수 → 실데이터라 다름. UI 버그 아님.
- **환경 산물**: 상태바 시계(9:41 vs 실시각)·DEBUG 리본·Dynamic Island·세이프에어리어 수직오프셋(375 vs 402). 비율 보존되면 결함 아님.
- **Figma 375 vs 구현 402**: 절대 px 금지, 비례/상대위치로 판단.
- **sim 한계**: 생체 라벨(`getEnrolledBiometrics` 빈값→"생체 인증", 실기기는 "Face ID"); 키보드 IME 가 ASCII 깨뜨림; codex 대용량 이미지 hang; "Matching Face" 메뉴는 Simulator 포커스 필요.
- **intended staging**: 2차로 미룬 요소(있으면)는 차이로 기록하되 별도 표시. 확정 전 사용자/설계서로 staging 여부 확인.

## 유의점 (꼭 잡을 것)
- **색은 texts.json 실측 #hex 로 픽셀 대조** — 토큰 오용(textSecondary #48403c vs textTertiary #827873) 같은 미묘한 차이를 눈대중 말고 샘플링으로.
- **muted vs 진한색** 구분(pill·footer·힌트). Figma 약한 회색이면 textTertiary.
- **아이콘 형태**(⌫ vs 🗑️, chevron 유무) — 자산 자체가 다른지 확인.
- **레이아웃 앵커**(하단 docking vs 중앙) — SPACE_BETWEEN 같은 프레임 구조 차이가 "전혀 다름"의 주원인.
- **잠금화면은 콜드스타트 경로 포함**, 다단계 플로우(account-delete)는 단계 전부.
- **치수 숫자만 보지 말고 실제 시각적 존재감(대비·명도·가독성)을 본다.** 예: 문의 삭제 X 버튼이 `22.w`(원본 20)로 숫자는 더 컸지만, 밝은 원+회색 X(저대비)라 사진 위에서 흐릿·작아 보였다 — 원본은 진회색 원+흰 X(고대비). "22 vs 20 미세차"로 넘긴 게 오판. 작은 아이콘/뱃지/버튼은 **배경 위 대비와 실제 크롭 확대**로 판정하고, 원본 대비 존재감이 약하면 결함으로 잡는다.

## 진행 순서(화면)
login-info → notification → notice → feedback → app-info → account-delete. (문의하기=webview 제외.)
