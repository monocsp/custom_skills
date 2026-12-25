---
name: sim-scenario-batch
description: iOS 시뮬레이터로 시나리오 표를 돌린다(기기 최대 3대). "시뮬레이터로 시나리오 돌려", "엣지케이스 시뮬로 확인", "시뮬 테스트 병렬로". 몇 개뿐이고 기기 하나면 B5·P4 조작 레인. 시나리오 표(수십 개의 경우)를 iOS 시뮬레이터 여러 대(최대 3대)에 나눠 돌리는 일괄 주행. 시나리오 행을 chunk(조작 YAML)로 옮기고(에이전트 sim-chunk-author · Sonnet), 앱 변종을 한 번에 하나씩 굽고, 기기를 한 대씩 켠 뒤, 기기마다 따로 띄운 `claude -p` Sonnet 이 chunk 를 marionette 로 몰게 한다(scripts/qa/sim_drive_batch.py → sim_drive.py). 판정은 runtime-qa-verifier 가 증거 폴더로 한다. 트리거 — "시뮬레이터로 시나리오 돌려", "시뮬레이터 여러 대로 테스트", "목 데이터 시나리오 다시 다 돌려", "엣지케이스 시뮬로 확인", "회귀 시나리오 시뮬 주행", "chunk 로 바꿔서 sonnet 으로 돌려", "머지 뒤 시뮬 시험", "시뮬 테스트 병렬로". 경우가 몇 개뿐이고 기기 하나로 충분하면 qa-defect-verify(B5)·feature-runtime-qa(P4)의 조작 레인을 그대로 쓴다.---

# /sim-scenario-batch — 시나리오 묶음을 시뮬레이터 여러 대로 나눠 돈다

경우가 수십 개인 시나리오 표를 시뮬레이터에서 돌릴 때 쓴다. 손으로 빌드·설치·목 서버·앱 실행·조작을 이어 붙이면
규칙이 자주 깨졌다. 빌드 둘이 겹쳤고, Agent 서브에이전트 여럿이 같은 marionette 연결을 덮어썼고, 기기를 한꺼번에
켜서 기계가 무거워졌다. 그래서 이 스킬은 계획 파일 하나와 실행 도구 `scripts/qa/sim_drive_batch.py` 로 그 이음매를
결정적으로 돈다. 조작은 저렴한 모델(Sonnet)이 하고 판정은 따로 한다.

## 지킬 것 — 도구가 기계로 지키고, 손으로 할 때도 같다

| 규칙 | 왜 | 어디서 지키나 |
|---|---|---|
| 시뮬레이터는 **최대 3대**다. 레인 하나 = 기기 하나 = 목 서버 포트 하나 | 기계 부하. 시뮬레이터는 모두 맥의 127.0.0.1 로 서버를 불러서, 규칙이 다른 레인은 포트가 달라야 한다 | `check` 가 넷 이상·포트 겹침·포트를 안 박은 빌드 명령을 거부한다 |
| **빌드는 한 번에 하나**다. 다른 세션의 xcodebuild 가 돌면 끝날 때까지 기다린다 | 빌드 병렬 금지 규칙 | `build` |
| **기기는 한 대씩 켠다.** 앞 레인의 앱이 뜬 뒤에 다음 기기를 켜고, 빌드 중에는 켜지 않는다 | 기기 순차 부팅 규칙. 3대는 «동시에 쓸 수 있는 수» 이지 «한꺼번에 켜도 되는 수» 가 아니다 | `prepare` 는 만들기만, `run` 의 BootGate 가 차례로 켠다 |
| **조작은 기기마다 따로 띄운 `claude -p`(Sonnet)가 한다.** Agent 서브에이전트 여럿에게 시뮬레이터를 동시에 몰게 하지 않는다 | Agent 서브에이전트끼리는 marionette 연결을 덮어쓴다. sim_drive 는 chunk 마다 별도 프로세스와 별도 marionette MCP 를 띄운다 | `run` 이 레인마다 sim_drive 를 부른다 |
| 기기는 이 워크트리가 **소유 장부로 만든 것만** 쓴다. 다른 세션의 기기는 건드리지 않는다 | 같은 UDID 를 두 세션이 쓰면 서로의 설치를 덮어쓴다 | `prepare` 가 `worktree_teardown.py sim-create` 로 만든다 |
| OS 권한 창은 «허용» 을 누른다. «허용 안 함» 을 시험해야 하면 사용자에게 먼저 묻는다 | 운영 규칙 | chunk 의 `os_dialogs: allow`(지침 8절) |
| **사진 권한 창은 띄우지 않는다.** 계획의 `grant` 에 `photos` 를 넣으면 다시 깔 때마다 권한을 주고, 그 기록을 iOS 18+ 판(auth_version 2)으로 고친다 | `simctl privacy grant photos` 는 옛 판(1)으로 적어서 iOS 26 이 창을 띄우고, 그 창(«접근 제한… / 전체 접근 허용 / 허용 안 함»)은 idb·MCP 탭을 받지 않는다. 누를 수 없으니 뜨지 않게 한다 | `reinstall` op 이 grant 뒤에 `photos_grant_v2` 로 고치고 tccd 를 다시 띄운다. 고치지 못하면 그 op 을 실패로 적는다 |
| **앱 아이콘 변경 알림**(«‘<앱 이름>DEV’ 아이콘을 변경했습니다.» + «확인»)은 도구가 «확인» 을 누른다. 모델과 사람은 누르지 않는다 | 다시 깔 때마다 부팅 뒤에 떠서 캡처를 가린다. 감시 둘이 같은 기기를 누르면 두 번째 탭이 앱 화면에 떨어진다 | `run` 이 레인마다 감시 하나를 켜고(`os_alerts.jsonl`), chunk 에는 `--no-ack-watch` 를 넘긴다. sim_drive 를 혼자 부르면 sim_drive 가 지켜본다 |
| 끝나면 프록시·로그를 끄고 기기를 끈 뒤 임시 데이터까지 지운다 | 남은 기기가 디스크와 메모리를 먹는다 | `cleanup --erase` |

marionette MCP 가 없으면 아무것도 돌지 않는다. 처음 한 번 **앱의 `marionette_flutter` 와 같은 판**으로 깐다
(`pubspec.lock` 의 판 — 예: `fvm dart pub global activate marionette_mcp 0.6.0`). 판이 다르면 connect 가
«Version mismatch» 로 거부돼 모든 chunk 가 `BLOCKED_CONNECT` 가 된다(판이 다른 0.7.0 을 깔면 실제로 막힌다). `run` 은 시작
전에 이 판을 대조하고 다르면 맞출 명령을 알려 주고 멈춘다. 0.6.0 도 `enter_text`·`swipe` 를 준다.

Xcode 27 맥북에서 이 도구가 idb 로 누르는 곳(앱 아이콘 변경 알림 «확인» 감시 — `device_adapter.py`)은 idb_companion 1.7.8 을
그 기기의 기본 소켓에 띄운 뒤에야 입력이 먹고, 옛 1.1.8 이 붙어 있으면 rc 성공인데 입력이 버려진다. 글자 입력과 시스템 창 탭은 아직 시험하지 않았다. marionette 는 `QA_MODE=true` 빌드에서만 붙는다(아래 «흐름» 5단계 `build`). 준비와 실측 = `../_shared/sim-input-xcode27.md`.

## 흐름

1. **시나리오 표를 정한다.** 경우마다 «하는 법» 과 «기대 결과(통과 조건)» 가 있는 표다. 기대를 정할 수 없는 경우는
   «관찰» 로 둔다. 기기 저장 상태(기기에 대화가 없는 상태·많이 쌓인 상태)처럼 앱이 들고 있는 상태가 결과를 바꾸는
   기능이면 그 상태를 경우로 넣는다.
2. **행을 셋으로 나누고 chunk 로 옮긴다** — 에이전트 `sim-chunk-author`(Sonnet)에게 맡긴다. 판정이 없는 손일이다.
   - **chunk** — `qa_*` 키로 누르고·글을 넣고·끌고·기다리고·캡처해 관측할 수 있는 행. 형식은
     `docs/project-guide/impl/scripted-sim-verify/driving-guide.md`(9절에 `enter_text`·`swipe`·`wait_s`·`capture_burst`).
   - **기기 직접** — 서버를 끊고 붙이기, 앱 강제 종료·다시 실행, 내렸다 올리기, 다시 깔기, 초 단위 기다림. 계획 파일의
     레인에 op 로 넣는다(chunk 와 chunk 사이).
   - **테스트 대체** — 실기로 볼 수 없는 것(프레임 단위·자정 경계 계산 등). 위젯·cubit 시험 이름을 적어 둔다.
   키가 앱에 없어 옮길 수 없는 행은 «키 없음» 으로 남긴다. 추측한 키로 쓰지 않는다.
3. **계획 파일(plan.json)을 쓴다.** 레인마다 기기·앱 변종(포트)·항목 목록이다. 아래 «계획 파일».
4. **`check`** — 규칙 위반과 레인별 예상 시간표를 본다. 사용자에게 시간표를 보여 주고 진행한다.
5. **`build`** — 앱 변종을 한 번에 하나씩 굽는다(QA_MODE=true · debug · 포트를 API_BASE_URL 로 박는다).
6. **`prepare`** — 기기를 만들고 장부에 남긴다. 켜지 않는다.
7. **`run`** — 기기를 한 대씩 켜고, 레인은 병렬로, 레인 안은 차례로 돈다. 진행은 `[레인] n/N 항목 결과 초` 줄로 찍힌다.
   백그라운드로 걸고 끝 알림을 기다린다. 레인 하나가 실패해도 다른 레인은 계속 돈다.
8. **판정** — `runtime-qa-verifier` 둘에게 증거 폴더(`out/lanes/<레인>/<번호>_<chunk>/` 의 result.json·캡처, `app.log`,
   `proxy_*.log`)와 시나리오 표를 주고 경우마다 통과·실패·막힘·관찰을 받는다. 검증자는 기기를 만지지 않는다.
   교차 검증 짝에는 Opus 와 Sonnet 을 한 명 이상씩 둔다: 한 명은 정의대로 Sonnet, 다른 한 명은 Agent 호출에 `model: "opus"` 를 넘긴다.
   러너의 `ALL_STEPS_OK` 는 «단계를 다 밟았다» 일 뿐 판정이 아니다. 검증자 둘이 갈리거나 실패가 나오면 조정자가 그 경우만
   다시 돌려 확인한다(PLAUSIBLE 지적은 옮기기 전에 직접 재현).
   **한 레인에서 실패가 여러 개 나오면 결함 수를 세기 전에 연쇄인지부터 본다.** 레인 안의 chunk 는 앞 chunk 가 남긴 화면 상태를 이어받으므로,
   닫히지 않은 창 하나가 뒤 chunk 의 실패를 모두 만들 수 있다. 실패한 chunk 들의 캡처를 서로 비교해서 같은 창이나 같은 화면에 머물러 있으면,
   그 가운데 가장 먼저 돈 chunk 만 원인으로 세고 나머지는 실패가 아니라 «막힘(연쇄 · 원인 chunk 이름)» 으로 적는다. 맨 앞을 푼 뒤 막힌 chunk 만 다시 돈다. 다시 돌기 전에는 통과로도 결함으로도 세지 않는다.
9. **`summary`** 로 단계 결과·시간·조작 비용을 보고, 보고서를 쓴다.
10. **`cleanup --erase`** — 프록시·로그를 끄고 기기를 끄고 지운다. 기기 자체를 지우는 일은 `worktree-teardown` 이 한다.

```bash
B=scripts/qa/sim_drive_batch.py
python3 -I $B check   <plan.json>     # 위반 + 예상 시간표
python3 -I $B build   <plan.json>     # 한 번에 하나
python3 -I $B prepare <plan.json>     # 만들기만
python3 -I $B run     <plan.json>     # 한 대씩 켜고 병렬 주행 — run_in_background 로 건다
python3 -I $B summary <plan.json>
python3 -I $B cleanup <plan.json> --erase
```

## 계획 파일

```json
{
  "name": "free-chat-dev-regression",
  "repo": "<빌드할 워크트리 절대경로>",
  "out": "<증거 폴더 절대경로 — docs/designs/handoff/<회차>/out 처럼 gitignore 된 자리>",
  "bundle_id": "com.example.app.dev",
  "runner": "sonnet",
  "media": ["sample.png"],
  "apps": {
    "a8897": {"port": 8897, "build_cmd": ["fvm", "flutter", "build", "ios", "--simulator", "--debug", "--flavor", "dev",
      "--dart-define-from-file=config/dev.json", "--dart-define-from-file=config/dev.secrets.json",
      "--dart-define=QA_MODE=true", "--dart-define=CHAT_EXPLORE_SOURCE=be",
      "--dart-define=API_BASE_URL=http://127.0.0.1:8897/api/"]}
  },
  "sims": {"A": {"name": "<회차>-A-13mini", "device": "iPhone 13 mini", "app": "a8897", "grant": ["photos"]}},
  "lanes": {"A": [
    {"op": "reinstall"}, {"op": "proxy", "rules": "rules/RF1.json"}, {"op": "launch"},
    {"chunk": "chunks/RF1-a.yaml", "est_min": 4},
    {"op": "proxy_stop"}, {"chunk": "chunks/RF1-c-offline.yaml", "est_min": 2},
    {"op": "background", "seconds": 4}, {"op": "terminate"}, {"op": "launch"},
    {"op": "exec", "argv": ["python3", "-I", "tools/now_rules.py", "midnight"]}, {"op": "proxy", "rules": "rules/now.json", "generated": true}
  ]}
}
```

- `media` 는 사진 시나리오에 쓸 그림이다. 흰 바탕 «SAMPLE» 처럼 시연용 중립 그림을 쓴다(개인 사진 금지).
- `exec` 는 계획 폴더 안의 파이썬 스크립트만 부를 수 있다(그 순간의 서버 시각으로 규칙을 만들 때).
- `est_min` 은 chunk 하나의 예상 분이다. 없으면 3분으로 센다. 지난 주행의 `summary` 초를 보고 고친다.
- Codex로 조작할 때는 계획에 `"runner": "codex"`를 적는다. 단일 주행은
  `python3 scripts/qa/sim_drive.py --only codex --scenario <yaml> --udid <UDID> --vm-uri-stdin --out <새 폴더> --app-log <로그>`로
  시작하고 VM 서비스 주소를 표준 입력으로 한 줄 넘긴다. 코덱스 CLI는 `PATH`에서 찾고 저장된 Codex 로그인과
  앱과 같은 버전의 `~/.pub-cache/bin/marionette_mcp`를 사용한다. 기본 배치 러너는 Sonnet이다.
- Codex는 chunk마다 별도로 `codex exec`(gpt-6.2-sol, medium)를 띄운다. 캡처는 매 실행의 새 폴더에 두고
  `batch_result.json`의 각 chunk `out`으로 경로를 남긴다. 900초 초과, 실행 실패, 비정상 결과는
  `result.json`의 `attempts`에 남고 다음 chunk로 넘어간다. 다른 공급자로 넘기지 않는다.
  성공 결과에 적힌 캡처는 해당 chunk 폴더 안에 있는 비어 있지 않은 파일이어야 한다. 검사에 실패하면
  `invalid_evidence`로 집계하고 기존 캡처와 마스킹한 조작 기록을 보존한다.
- Codex는 지시서와 시나리오를 표준 입력으로 받는다. CLI 원문 출력과 세션 파일은 증거에 보관하지 않는다.
  Codex 배치가 보관하는 텍스트에서 VM 토큰과 알려진 토큰·이메일 패턴을 가린다. 시나리오에는 테스트 값만 쓰고
  캡처와 녹화는 개인 정보가 없는 화면에서 수집한다.
- 레인을 나눌 때는 같은 목 규칙을 쓰는 경우끼리 묶는다. 레인 사이에는 상태가 섞이지 않는다.
- `"record_video": true` 를 주면 chunk 마다 화면을 `screen.mp4` 로 녹화한다. 재시도 바·토스트·로딩 딤처럼 2~4초만
  뜨는 표면이 판정 대상이면 켠다. 모델이 다음 캡처 명령을 부르기까지 7~14초가 걸려 캡처로는 놓친다.
  판정할 때 `sim_drive_batch.py frames <chunk 폴더>` 로 앱 로그에 표면이 찍힌 시각(error_surface_show · toast.show 등)과
  그 뒤 0.5·1·2초의 프레임을 `frames/` 에 꺼낸다. 원하는 시각은 `--at HH:MM:SS.mmm` 로 더한다.
  녹화는 1분에 17MB 안팎이다. 그래서 증거 폴더(gitignore)에만 두고, 필요한 레인만 켠다.
  꺼낸 프레임에 스낵바가 보여도 «재시도» 를 누르는 단계는 여전히 놓칠 수 있다. 녹화는 «보였나» 만 메운다.
  목 응답이 수 ms 만에 오면 로딩 딤은 녹화에도 안 남는다. 그 규칙에 `"delay_ms": 1500` 처럼 지연을 주고 다시 돌린 뒤,
  요청 시각과 응답 시각 사이를 `--at` 으로 꺼낸다(응답이 수 ms 면 한 장도 안 남고, 1.5초 지연에선 딤이 여러 장에 남는다).

## 막혔을 때

| 증상 | 원인 | 할 일 |
|---|---|---|
| launch 가 «VM 서비스 주소를 못 받았다» | release·profile 빌드이거나 QA_MODE 를 안 줬다 | build_cmd 에 `--debug` 와 `--dart-define=QA_MODE=true` 가 있는지 본다 |
| 탭·스와이프가 rc 성공인데 화면이 안 바뀐다(Xcode 27 맥북) | 그 기기에 옛 idb_companion 1.1.8 이 붙어 있다 | 정본의 준비(새 companion 을 기본 소켓에 띄움, 대안 AXe)를 한 뒤 qa 키·스크린샷으로 확인한다. `../_shared/sim-input-xcode27.md` |
| chunk 가 바로 `BLOCKED_CONNECT` | marionette_mcp 가 없거나, 판이 앱과 다르거나(«Version mismatch»), 앱이 죽었다 | chunk 폴더 result.json 의 notes · `ls ~/.pub-cache/bin/marionette_mcp` · 레인의 app.log 끝 |
| 프록시가 «바로 죽었다» | 그 포트를 다른 프로세스가 쓴다 | `lsof -nP -iTCP:<포트> -sTCP:LISTEN` 으로 주인을 보고, 남의 것이면 포트를 바꾼다 |
| 빌드가 시작하지 않는다 | 다른 세션의 xcodebuild 를 기다리는 중이다 | 로그의 «기다린다» 줄. 끊지 말고 기다린다 |
| 짧은 토스트를 놓친다 | 2초짜리 표면은 목록을 다시 읽는 사이에 사라진다. `capture_burst` 도 모델이 부르기까지 7~14초 늦게 시작한다 | 계획에 `record_video: true` 를 주고 `frames` 로 그 시각의 프레임을 꺼낸다 |
| Sonnet 사용량 한도 | 러너가 결과를 못 냈다 | 한도가 풀린 뒤 그 레인만 `run --lanes <레인>` 으로 다시 돈다. 다른 모델로 바꾸지 않는다 |
| 사진 권한 창이 떠서 사진 고르는 화면에 사진이 나오지 않는다 | 계획의 `grant` 에 `photos` 가 없거나, 다시 깔기 없이 앱을 처음 띄웠다 | `grant: ["photos"]` 를 넣고 사진 시나리오 앞에 `reinstall` 을 둔다. 이미 뜬 창은 탭으로 안 닫히고 앱을 지워도 남는다. 그 기기의 SpringBoard 를 다시 띄워 치운다(`xcrun simctl spawn <UDID> launchctl list` 에서 SpringBoard pid 를 찾아 `kill`) |
| 계획이 서버를 끈 채 앱을 띄워 chunk 가 스플래시에서 멈춘다 | 앱이 시작할 때 서버가 있어야 첫 화면까지 가는 경우다(연결 오류 안내에서 멈춘다) | 서버가 없을 때의 화면 진입을 보려면 `launch` → `wait` → `proxy_stop` 순서로, 홈이 뜬 뒤에 서버를 끈다 |
| chunk 결과가 «결과 없음» 인데 캡처는 다 있다 | 모델의 마지막 JSON 이 어긋났다 | 그 chunk 폴더의 `raw_answer_sonnet.txt` 를 본다. 캡처가 다 있으면 판정은 캡처로 한다 |
| 아이콘 변경 알림이 캡처를 가린 채 남아 있다 | 감시가 못 찾았다(알림 크기·위치가 실측과 다른 기기) | 레인의 `os_alerts.jsonl` 을 본다. 알림은 `describe-all` 에 안 나오고 `idb ui describe-point` 로만 잡힌다. `device_adapter.py` 의 `ACK_BUTTON_FRACS`(sim_drive 와 시나리오 QA 실행기가 같이 쓴다)가 그 기기의 버튼 높이를 덮는지 확인한다 |

## 경계 — 다른 스킬과

- 경우가 몇 개뿐이고 기기 하나로 충분하면 `qa-defect-verify`(B5)·`feature-runtime-qa`(P4)의 조작 레인(sim_drive 를 직접 부름)이 맞다.
- 원격 빌드 서버에서 도는 결정적 chunk QA(`qa/chunks/*.chunk.yaml` · `scripts/qa/orchestrator.py` · 키 단언 판정)는 이 스킬의 범위가 아니다. 프로젝트에 그런 스킬이 있으면 그것을 쓴다.
  이 스킬의 chunk 는 그것과 다른 형식(sim_drive 조작 YAML)이고 판정을 사람·검증자가 한다.
- 픽셀 정합은 `visual-verify`, 영상은 `sim-video-record`, 생체인증은 `sim-biometric` 이다.
