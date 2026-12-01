# STOP 과 사람으로 돌아가는 길

qa-batch 라우터(`SKILL.md`)에서 옮긴 절이다. `route` 가 STOP 을 냈을 때와, 3·4·4.5 에서 사람이 정할 것이 생겼을 때 읽는다.
문장은 나누기 전 SKILL.md 의 것을 그대로 옮겼다. 다른 문서로 간 절을 가리키는 자리에만 파일 경로를 붙였다.
이 문서의 «경위 G36» 같은 표지는 `references/incidents.md` 의 항목 이름이다. 규칙을 바꾸거나 지우기 전에 그 항목을 먼저 읽는다.
이 문서에서 `qa_case.py` 는 `python3 .claude/skills/qa-defect-loop/scripts/qa_case.py` 이고, `qab/` 는 `.claude/skills/qa-batch/scripts/` 다.
STOP 절에 있던 경위 이야기 하나(항목 S0918-escalation)는 `references/incidents.md` 로 옮겼다. 규칙 줄에는 표지만 남겼다.

#### `route` 가 `STOP` 을 내면 — 묶음에 넣지 않는다

```bash
qc --file "$LEDGER" route --case <case id>    # ⚠️ 위치인자가 아니라 `--case` 다
qc --file "$LEDGER" route                     # 인자 없으면 열린 케이스 전부
```


`batch-candidates` 가 이미 걸러 주지만, **왜 막혔는지는 사람이 알아야 한다.** 제외 목록의 사유를
§00 배치 계획 표의 «비고» 에 그대로 옮기고, STOP 케이스는 다음 중 하나로 처리한다 — 라우터가
혼자 뚫고 가지 마라(스모크에서 한 주행이 STOP 을 보고도 «기록만 하고» 진행했다).

| STOP 사유 | 무엇이 필요한가 |
|---|---|
| `⛔BLOCK 미해소` | 사람 결정 → `resolve-block`. 그 뒤 다시 `batch-candidates` |
| `재현 N회 실패` | 이 스킬이 아니다 — `qa-defect-loop` B2 로 보낸다 |
| `B5 검증 N라운드 — 에스컬레이션` · `— 상한(3)에 닿았고` | 스펙·하네스 문제일 수 있다. 사람이 보고, 닫기로 하면 `verify-close`(답 원문·라운드별 사실 필수), 계속하기로 하면 `verify-override`(who/why 필수) |
| `B5 3라운드 — B5 3라운드에도 HIGH 가 나왔다`(검증 정책 표지 케이스) | 고치기 전에 격리 에이전트 한 명(Agent 호출 `model: "opus"`, `effort: "high"` — 2026-11-27 스모크 테스트 결정)으로 원인을 분석한다. 정책 충돌이면 `add-block` 으로 새로 묻고 `ack-analysis --policy-conflict yes --block BLK<n>`, 아니면 `ack-analysis --policy-conflict no`. 분석 기록 없이는 4라운드 `set-verify`·`verify-close`·`set-phase B5 pass` 가 모두 거부된다(`qa-defect-verify` §4-a) |
| `B5 4라운드에도 통과하지 못했다`(검증 정책 표지 케이스) | 더 돌지 않고 사용자에게 보고한다. 답에 따라 닫기 `verify-close`, 미루기 `park`, 한 라운드 더 `verify-override`(who/why 필수). 검증자 조건을 못 채웠으면 `verify-close` 는 거부된다(`qa-defect-verify` §4-a) |
| `parked` | 사람이 다시 연다 |

⚠️ **에스컬레이션이 세는 것은 B5 라운드뿐이다**(경위 S0918-escalation). `verify.rounds` 는 B4 안에서
돌린 적대검증도 같이 올린다. 지금은 `escalation_rounds()` 가 B5 스탬프만 센다.

## 사람으로 돌아가는 길은 2단계 하나가 아니다

차단질문은 진단에서만 나오지 않는다. 원장을 세어 보면 **B3 를 통과한 뒤에 ⛔ 이 새로 열린 케이스가
7건**(⛔ 8건, 2026-09-17 기준)이다 — `phases.B3.at` 보다 `blocks[].opened_at` 이 늦은 것들.
아래 셋에서도 «답을 받아야 진행» 이 성립한다 — 혼자 판단해 지나가지 마라.

| 어디서 | 어떤 모양으로 오나 | 라우터가 하는 것 |
|---|---|---|
| **3 수정** | 계획대로 고치려니 다른 계약과 부딪힌다 / 리터럴 값이 사용자 지시와 다르다 / 고치면 다른 화면이 깨진다 | 에이전트는 **고치지 말고 질문을 반환**한다. `add-block` 으로 올리고 그 묶음만 2 로. 나머지는 계속 |
| **4 게이트** | 빨강의 원인이 «기존 테스트가 잠근 계약» 이다 — 코드가 아니라 결정이 바뀌어야 한다 | 테스트를 고쳐서 통과시키지 마라. `add-block` 으로 올린다 |
| **4.5 기기** | 증상은 사라졌는데 결과가 시안·사용자 기대와 다르다 / 다른 화면에 부작용이 보인다 | 캡처를 붙여 `add-block`. 「이미 정상 ✅」으로 조용히 닫지 않는다 |

AGENTS.md 의 **Explicit user request contract** 가 여기에도 그대로 걸린다 — 사용자가 콕 집은
요청은 이견이 있어도 혼자 override 하지 않고 ⛔ 로 올려 답을 받는다. 요청 원문의 모든 항목이
done · needs-decision · ⛔BLOCK 중 하나로 계정돼야 한다.
