# Chrome 확장이 안 붙을 때 — chrome-devtools-mcp 로 이어 가기

Claude in Chrome 확장(`mcp__claude-in-chrome__*`)으로 사용자의 Chrome 을 다루는 스킬이 이 문서를 가리킨다(원본 프로젝트에서는
스토어 심사 대응 스킬이 썼다).

> **도구 규약.** ③의 CDP 스크립트는 프로젝트 도구다 — `.dlp/config.json` 의 `tools.chrome_cdp`(`python3 "$DLP" paths` 의 `tool.chrome_cdp`,
> `$DLP` = `<스킬 루트>/develop-looping-process/scripts/dlp.py`). 없으면 ③ 은 건너뛰고 ②까지로 끝낸다(②도 안 되면 사용자에게 세션
> 재시작을 요청하고 기다린다). 아래 `<private>` 는 `dlp paths` 의 `private=`(gitignored 작업 폴더)다.
 확장이 «연결 안 됨» 이면 한 번만 다시 시도하고, 또 같으면 더 되풀이하지 말고 다음 단계로 간다. 다음 단계는 이 문서 §1 의 순서를 따른다.
도구 판이나 동작이 바뀌면 여기만 고친다.

확인한 판(2026-11-26): Chrome 157 · Claude in Chrome 확장 1.0.104 · chrome-devtools-mcp 1.14.0 · Node 26.

## 1. 순서

### ① Claude in Chrome 을 먼저 시도한다

`list_connected_browsers` 와 `tabs_context_mcp` 로 붙었는지 본다.

| 응답 | 뜻 | 다음 |
|---|---|---|
| 연결된 확장 목록(deviceId · 이름 · isLocal) | 붙었다 | 그대로 쓴다 |
| `tabs_context_mcp` 의 `No tab group exists for this session` | 붙었다. 이 세션이 연 탭이 아직 없다는 뜻이다 | 그대로 쓴다. 되붙이려 들지 않는다 |
| `Browser extension is not connected. …` 오류 | 안 붙었다 | 한 번만 다시 시도하고, 또 같으면 더 되풀이하지 말고 다음 단계로 간다(②) |
| `list_connected_browsers` 가 `[]` | 안 붙었다 | 위와 같다 |

2026-11-26 에는 확장이 설치·활성 상태인데도 위 오류와 `[]` 가 나왔다. 원인은 Claude 설정 프로필(`CLAUDE_CONFIG_DIR`)이 바뀌어 확장이 로그인한
claude.ai 계정과 세션 계정이 달라진 것으로 추정한다(확인하지 못했다). 확장 쪽을 고치는 일(계정 맞추기, Chrome 다시 시작)은
사용자에게 알리기만 하고, 기다리는 동안 ②로 간다.

### ② chrome-devtools 도구가 세션에 있으면 그것으로 한다

ToolSearch 로 한 번에 몰아서 싣는다. 등록 이름이 `chrome-devtools` 일 때의 이름이다.

```
ToolSearch query:
select:mcp__chrome-devtools__list_pages,mcp__chrome-devtools__new_page,mcp__chrome-devtools__select_page,mcp__chrome-devtools__navigate_page,mcp__chrome-devtools__take_snapshot,mcp__chrome-devtools__take_screenshot,mcp__chrome-devtools__click,mcp__chrome-devtools__wait_for,mcp__chrome-devtools__evaluate_script,mcp__chrome-devtools__press_key,mcp__chrome-devtools__close_page
```

- 실리면 첫 호출은 `list_pages` 다. 이 호출이 Chrome 에 붙는 순간이므로, 부르기 전에 사용자에게 두 가지를 먼저 말한다.
  하나는 Chrome 에서 `chrome://inspect/#remote-debugging` 을 열어 «Allow remote debugging for this browser instance» 를
  켜 달라는 것이다(켜면 «Server running at: 127.0.0.1:9222» 가 보인다. Chrome 144 이상). 다른 하나는 Chrome 이 띄우는
  허용 창에서 «허용» 을 눌러 달라는 것이다.
- `list_pages` 가 `Could not find DevToolsActivePort` 로 실패하면 토글이 꺼져 있거나 Chrome 이 꺼져 있다. 사용자가 켰다고
  답하면 `list_pages` 만 다시 부른다(패키지 안 `skills/troubleshooting/SKILL.md` 가 정한 순서다).

ToolSearch 로 안 찾아지면 등록 여부부터 본다.

```bash
claude mcp get chrome-devtools
```

| 결과 | 다음 |
|---|---|
| 등록이 없다 | 사용자에게 등록해도 되는지 묻고, 답을 받은 뒤 아래 명령으로 등록한다. 등록은 설정을 계속 남기는 변경이라 묻지 않고 하지 않는다 |
| `✔ Connected` 인데 도구가 세션에 없다 | 이미 떠 있는 세션에는 새 MCP 도구가 실리지 않는다(2026-11-26 실측). 사용자에게 «세션을 다시 시작해 달라» 고 요청한다. 같은 대화를 이으려면 `claude --continue` 로 다시 연다 |
| 연결 실패 | `npx` 가 패키지를 받지 못했거나 Node 가 없다. 오류 원문을 사용자에게 보인다 |

```bash
claude mcp add -s user chrome-devtools -- npx -y chrome-devtools-mcp@latest --autoConnect --no-usage-statistics --no-performance-crux
```

- `-s user` 등록은 Claude 설정 프로필(`CLAUDE_CONFIG_DIR`)마다 따로 저장된다. 프로필을 바꾸면 그 프로필에서 다시 등록한다.
- `--no-usage-statistics` 는 Google 사용 통계 전송을, `--no-performance-crux` 는 성능 추적 주소를 CrUX API 로 보내는 것을 끈다.
- 좌표 클릭 `click_at` 은 `--experimentalVision` 을 줘야 생긴다. 위 명령에는 넣지 않았다. 요소 클릭(`click`)은 uid 로 한다.

#### 캡처 파일은 임시 폴더에 저장한 뒤 옮긴다

chrome-devtools-mcp 1.14.0 은 `take_screenshot`·`take_snapshot` 의 `filePath` 를 허용된 폴더 안으로 제한한다. MCP 클라이언트가
roots 를 알려 주지 않으면 허용되는 곳은 OS 임시 폴더(`os.tmpdir()`) 하나뿐이다. 그 밖의 경로, 예를 들어 레포의
`<private>/handoff/…` 를 주면 «Access denied: … is not within any of the configured workspace roots» 로 실패한다
(패키지의 `config/mcp-options.js` 의 `DEFAULT_FILESYSTEM_ROOT` · `McpContext.js` 의 `validatePath`).
Claude Code 가 roots 를 알려 주는지는 확인하지 못했다. 그래서 늘 아래 순서로 한다.

1. 임시 폴더 경로를 셸에서 얻는다: `node -p "require('os').tmpdir()"`. 이 기계에서는 `/var/folders/…/T` 다. Claude 의
   스크래치패드(`/private/tmp/claude-…`)는 이 폴더 밖이라 거기로도 바로 저장되지 않는다.
2. `take_screenshot {pageId, filePath:"<tmpdir>/chrome-devtools-shots/<이름>.png"}` 로 저장한다. 하위 폴더는 서버가 만든다.
3. 셸에서 스킬이 정한 자리로 복사한다: `cp "<tmpdir>/chrome-devtools-shots/<이름>.png" <private>/handoff/…/`.
4. 그래도 «Access denied» 가 나면 MCP 서버 프로세스의 임시 폴더가 셸과 다른 것이다(환경 변수 `TMPDIR` 차이). 오류에
   찍힌 canonical 경로를 사용자에게 보인다. 그 화면의 증빙 파일은 ③의 CDP 스크립트(`tools.chrome_cdp` 가 있을 때)로 남긴다:
   `node <tool.chrome_cdp> shot --id <targetId> --out <스킬이 정한 자리>/<이름>.png --any-tab`. 도구가 없으면 사용자에게 그 화면의 캡처를 부탁한다. 그 탭은 내가 `new_page` 로
   연 탭이지만 스크립트 기록 밖이라 `--any-tab` 이 필요하다. 아래 ③의 «`--any-tab` 은 사용자가 콕 집었을 때만» 규칙의
   예외는 이 경우 하나다. `list --any-tab` 에서 내가 연 탭과 주소·제목이 같은 탭 하나의 id 만 쓰고, 사용자 탭에는 쓰지 않는다.
   화면은 상태가 바뀌면 다시 못 찍으니 «filePath 없이 보기만» 으로 넘기지 않는다.

선택: 허용 폴더를 넓히는 정식 옵션은 `--filesystemRoot <폴더>`(별칭 `--workspace`, 여러 번 줄 수 있다)다. 이 문서의 등록
명령에는 넣지 않았다. 넣으려면 등록을 바꾸는 일이라 사용자에게 먼저 묻는다. `--allow-unrestricted-paths` 는 같은 패키지에서
폐기 예정으로 표시돼 있어 쓰지 않는다.

### ③ 세션을 다시 시작할 수 없거나 한두 동작만 필요하면 CDP 스크립트로 한다 (`tools.chrome_cdp` 가 있을 때)

`<tool.chrome_cdp>`(원본 `chrome_cdp.mjs`)가 Node 내장 WebSocket 으로 Chrome 에 직접 붙는다. 전제는 ②와 같다(원격 디버깅 토글).

`port` 는 DevToolsActivePort 파일만 읽는다. 이 파일은 Chrome 이 비정상 종료돼도 남을 수 있어서, `port` 가 성공했다고
붙을 수 있다는 뜻은 아니다. 붙을 수 있는지는 실제로 붙는 명령(`list` 등)의 결과로 판단한다. 종료코드 4 가 나오면 안 붙은 것이다.

⚠️ **명령 하나가 붙을 때마다 Chrome 이 허용 창을 띄운다.** 2026-11-26 실측으로 사용자가 누르기까지 10.3초와 19.0초가 걸렸다.
부르기 전에 «허용 창이 뜨면 눌러 달라» 고 먼저 말한다. 아무도 허용 창을 누르지 않으면 120초 뒤 종료코드 4 로 끝난다.
허용 창 수를 줄이려고 캡처와 본문 읽기는 `shot --text` 한 번으로 묶는다.

```bash
node <tool.chrome_cdp> port                                    # 포트 파일만 읽는다. 붙지 않아 허용 창이 안 뜬다
node <tool.chrome_cdp> open https://example.com/dashboard --wait 8 --shot <png>   # 새 탭. NEW_TAB id 가 기록된다
node <tool.chrome_cdp> list --match example.com               # 이 스크립트가 연 탭 목록
node <tool.chrome_cdp> shot --id <targetId> --out <png> --text # 화면 + 본문을 한 번에
node <tool.chrome_cdp> text --match <주소 일부> --max 20000    # 본문만
node <tool.chrome_cdp> eval --id <targetId> --expr '<JS 식>'   # 한 동작(예: 접힌 헤더 클릭)
node <tool.chrome_cdp> close --id <targetId>                   # 연 탭을 닫고 기록에서 지운다
node <tool.chrome_cdp> --selftest                              # 해석·대상 고르기·가짜 CDP 서버로 끝까지(Chrome 에 붙지 않는다)
```

- **기본으로는 이 스크립트가 `open` 으로 연 탭에만 손댄다.** `open` 이 탭 id 를 기록 파일(기본 `<os.tmpdir()>/chrome_cdp_tabs.json`,
  `--state-file` 로 바꾼다)에 적고, `list`·`shot`·`text`·`eval`·`close` 는 그 기록에 있는 탭만 고른다. 기록 밖 탭을 가리키면
  «이 스크립트가 연 탭이 아니다(기록 밖)» 로 종료코드 2 를 낸다. 이때도 Chrome 연결과 탭 목록 조회(`Target.getTargets`)는
  하지만, 그 탭에 붙거나 실행하거나 닫는 조작 호출은 보내지 않는다. 사용자가 닫은 탭은 `open` 이 아닌 명령(`list`·`shot`·
  `text`·`eval`·`close`)이 다음에 연결할 때 기록에서 빠진다. `open` 은 기록을 정리하지 않고 새 탭만 더한다.
- **기록은 연 뒤 12시간 동안만 유효하다.** 기본 기록 파일을 이 기계의 모든 세션이 같이 쓰기 때문에, 12시간이 지난 탭은
  기록에서 빠지고 기록 밖 탭처럼 거부된다. 다음 날 이어서 하려면 `open` 으로 새로 연다.
- **`--any-tab` 은 사용자가 «이 탭에서 해라» 라고 그 탭을 콕 집어 말했을 때만 붙인다.** 붙이면 기록 밖의 사용자 탭도 읽고
  실행하고 닫을 수 있고, `list --any-tab` 은 사용자 탭의 주소·제목까지 찍는다. 스스로 판단해 붙이지 않는다. 예외는 ②의
  캡처 저장이 거부됐을 때, 내가 `new_page` 로 연 탭을 `shot` 으로 저장하는 경우 하나다.
- `--match` 에 맞는 탭이 둘 이상이면 고르지 않고 후보를 보인 채 종료코드 2 로 끝난다. 그때는 `--id` 로 다시 부른다.
  `close` 는 `--match` 를 받지 않고 `--id` 만 받는다.
- 캡처나 읽기가 실패하면 같은 id 로 `shot --id`·`text --id` 를 다시 부른다. `open` 을 되풀이해 탭을 새로 열지 않는다.
  새 탭은 로딩을 처음부터 다시 하고 허용 창도 그만큼 더 뜬다.
- 뒤에 깔린 탭은 캡처가 시간 초과로 끝날 수 있다. 그러면 `shot --front` 로 그 탭을 앞으로 가져와 찍는다.
- `shot --out` 은 이 스크립트가 직접 파일을 쓰므로 ②의 폴더 제한이 없다. 스킬이 정한 자리에 바로 저장해도 된다.
- 종료코드: 0 정상 · 1 실행 중 오류 · 2 사용법 오류·탭을 못 고름·기록 밖 탭·기록 파일이 깨짐(지우고 `open` 부터 다시 한다) · 3 DevToolsActivePort 가 없거나 깨짐 · 4 연결이 안 열림.

## 2. 사용자만 하는 일

에이전트는 아래 일을 대신하지 않는다. 그 자리에 오면 멈추고 사용자에게 요청한 뒤 답을 기다린다.

- `chrome://inspect/#remote-debugging` 의 원격 디버깅 토글을 켜고 끄는 일.
- Chrome 이 띄우는 «허용» 창을 누르는 일.
- 로그인. 비밀번호와 2단계 인증 코드는 사용자가 넣는다. 에이전트는 비밀번호 칸에 `fill`·`type_text`·`eval` 로 아무것도 넣지 않는다.
- 약관·동의 창, 쿠키 배너의 동의.
- 전송·제출·게시처럼 되돌릴 수 없는 버튼. 이것은 각 스킬의 정책이 따로 정하고, 이 문서의 도구 대응이 그 정책을 바꾸지 않는다.

## 3. 도구 대응표

page 를 다루는 chrome-devtools 도구는 `pageId` 를 받는다(1.14.0 은 `--page-id-routing` 이 기본으로 켜져 있다).
`pageId` 는 `list_pages`·`new_page` 결과에서 읽는다. 요소는 `take_snapshot` 이 붙인 `uid` 로 가리키고, 화면이 바뀌면
스냅숏을 다시 뜬다.

| 하려는 일 | Claude in Chrome | chrome-devtools 도구 | `tools.chrome_cdp`(있으면) |
|---|---|---|---|
| 붙었나 확인 | `list_connected_browsers` · `tabs_context_mcp` | `list_pages` | `port` → `list` |
| 새 탭 열기 | `tabs_create_mcp` | `new_page {url}` | `open <url>` |
| 주소 이동 | `navigate {url, tabId}` | `navigate_page {pageId, type:"url", url}` (`back`·`forward`·`reload` 도 된다) | 없음. 새 탭을 연다 |
| 탭 고르기 | 도구마다 `tabId` | 도구마다 `pageId` · 앞으로 가져오기는 `select_page {pageId, bringToFront}` | `--id` · `--match` (기록 안의 탭만. 기록 밖은 `--any-tab`) |
| 화면 캡처 저장 | `computer {action:"screenshot", save_to_disk:true}` | `take_screenshot {pageId, filePath:"<tmpdir>/…png"}` 뒤 `cp` (§1② 끝, 임시 폴더 밖은 거부된다) · `fullPage` 로 전체 길이 | `shot --out` (아무 경로나 된다) |
| 일부만 크게 | `computer {action:"zoom", region}` | `take_screenshot {pageId, uid}` (그 요소만) | 없음 |
| 요소 구조 읽기 | `read_page` · `find` | `take_snapshot {pageId}` | 없음 |
| 본문 텍스트 | `get_page_text` | `evaluate_script {pageId, function:"() => document.body.innerText"}` | `text` |
| 요소 클릭 | `computer {action:"left_click", ref}` | `click {pageId, uid}` | `eval` 로 `.click()` |
| 좌표 클릭 | `computer {action:"left_click", coordinate}` | `click_at {pageId, x, y}` (`--experimentalVision` 을 줬을 때만) | 없음 |
| 글 입력 | `computer {action:"type"}` · `form_input` | `fill {pageId, uid, value}` · `type_text {pageId, text}` | 없음 |
| 키 누르기 | `computer {action:"key"}` | `press_key {pageId, key}` | 없음 |
| 스크롤 | `computer {action:"scroll"}` · `scroll_to` | 스크롤 도구가 없다. `click`·`hover` 는 요소를 화면 안으로 스크롤한 뒤 누른다. 그 밖에는 `press_key` 의 `PageDown` 이나 `evaluate_script` 의 `scrollIntoView()` | `eval` 로 `scrollIntoView()` |
| 기다리기 | `computer {action:"wait", duration}` | `wait_for {pageId, text:[…]}` (그 글자가 나올 때까지) | `open --wait` |
| JS 실행 | `javascript_tool` | `evaluate_script {pageId, function}` | `eval --expr` |
| 콘솔·네트워크 | `read_console_messages` · `read_network_requests` | `list_console_messages` · `list_network_requests` · `get_network_request` | 없음 |
| 창 크기 | `resize_window` | `resize_page {pageId, width, height}` | 없음 |
| 파일 올리기 | `file_upload` · `upload_image` | `upload_file {pageId, uid, filePaths}` | 없음 |
| 대화상자 | 없음 | `handle_dialog {pageId, action}` | 없음 |
| 탭 닫기 | `tabs_close_mcp` | `close_page {pageId}` | `close --id` |
| 여러 동작 한 번에 | `browser_batch` | 없음. 차례로 부른다 | `shot --text` 만 묶인다 |
| 녹화 | `gif_creator` | `screencast_start` · `screencast_stop` (원본 프로젝트에서 써 보지 않았다) | 없음 |

## 4. 보안

- 원격 디버깅이 켜져 있고 연결이 허용된 동안, 에이전트는 그 Chrome 프로필 전체에 닿는다. 열린 모든 탭, 쿠키,
  로컬 저장소, 로그인된 세션이 다 해당한다. 패키지 README 도 MCP 클라이언트가 브라우저의 모든 데이터를 보고 바꿀 수
  있다고 경고한다.
- 작업에 필요한 탭만 다룬다. 다른 탭의 본문을 읽거나 캡처하지 않는다.
- 작업이 끝나면 내가 연 탭을 닫는다(`close_page` 나 `close --id`). 사용자가 원래 열어 둔 탭은 닫지 않는다.
  CDP 스크립트는 기록 밖 탭을 기본으로 거부하지만, chrome-devtools 도구에는 그런 장치가 없다. `list_pages` 에 나온 사용자
  탭의 `pageId` 로는 읽지도 누르지도 닫지도 않는다. 내가 `new_page` 로 연 탭의 `pageId` 만 쓴다.
- 일이 끝나면 사용자에게 원격 디버깅 토글을 꺼도 된다고 알린다.

## 5. 출처

- 대체 경로 설정: Chrome 공식 문서 https://developer.chrome.com/docs/devtools/agents/use-cases/auto-connect
- 도구 이름과 인자: npm 패키지 `chrome-devtools-mcp` 1.14.0 의 `out/Default/gen/src/tools/*.js` 정의를 이 기계의 npx 캐시
  (`~/.npm/_npx/<해시>/node_modules/chrome-devtools-mcp/`)에서 읽었다. 조건부 도구는 같은 패키지의 `config/mcp-options.js`
  (`experimentalVision` 기본 꺼짐 · `javascriptEvaluation` 기본 켜짐 · `pageIdRouting` 기본 켜짐)로 확인했다.
  저장소는 https://github.com/ChromeDevTools/chrome-devtools-mcp 다. 판이 오르면 이 표를 다시 대조한다.
- CDP 스크립트가 쓰는 명령(`Target.createTarget` · `Target.getTargets` · `Target.attachToTarget {flatten:true}` ·
  `Runtime.evaluate` · `Page.captureScreenshot` · `Target.detachFromTarget`)은 2026-11-26 에 실제 Chrome 157 에서
  실제 사이트를 열고 캡처하며 동작을 확인했다(그때 쓴 스크립트가 캡처 뒤 `Target.detachFromTarget` 을 불렀다).
  `Target.closeTarget` 과 `Page.bringToFront` 는 실제 Chrome 에서 아직 돌려 보지 않았다.
