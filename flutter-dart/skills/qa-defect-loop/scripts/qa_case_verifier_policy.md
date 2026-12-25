# 케이스별 사람 승인 검증 정책

`qa_case.py verify-override`는 수렴 예외와 함께 이 케이스에 한정한 검증 인원·표 자격을 기록한다. 기본은 새 케이스의 라운드마다 서로 다른 격리 검증자 2명이며 Codex 표를 제외한다. 이 기본값은 예전 규칙의 3명에서 2명으로 줄었다. 값은 `qa_case.py` 의 `REQUIRED_VERIFIERS` 가 갖고, 검증 정책 표지(`verify_rule`) 케이스는 따로 `RULE_VERIFIERS`(지금 2)가 갖는다. 표지 없는 legacy 케이스의 기존 표 계산은 유지한다. 기존 override에 who/why만 있다고 인원이 자동 면제되지 않는다.

```sh
python3 .claude/skills/qa-defect-loop/scripts/qa_case.py verify-override CASE_ID \
  --who '결정한 사람: 답 원문 그대로' \
  --why '이 케이스에 승인 정책을 적용하는 사유' \
  --min-verifiers 1 --allow-codex
```

`--min-verifiers`는 정수 1..3, `--allow-codex`는 Codex 표를 정족수와 만장일치 판정에 포함하는 선택 옵션이다. 상한 3은 기본 인원과 따로 `MAX_VERIFIERS` 가 정한다. 그래서 사람이 케이스 하나를 기본보다 엄하게 3명으로 정할 수도 있다. 입력한 옵션만 `verify_override` 안에 저장한다. 옵션을 생략한 새 `verify-override`는 기본 정책을 사용한다. 누가 결정했는지와 답 원문은 `--who`, 사유는 `--why`에 반드시 적으며 공백만 있는 값은 거부한다. 검증자 ID를 바꾸거나 전역 상수를 낮추지 않는다.

`verifier_policy()`가 CLI 인원 검사, B5 검증자 검사, 실제 표 선별과 route 안내의 공통 출처다. 실제 증거 없이 `--verifiers` 숫자만 적는 길은 열리지 않는다. 승인해도 0라운드·0표, 마지막 라운드 no/unsure, 단계 생략, B4 게이트 후 코드 지문 변화는 통과할 수 없다. 첫 기기 라운드와 HIGH 후 기기 라운드 등 기존 순서 규칙도 유지한다. `device`는 실제 기기 검증만 뜻하며 코드·캡처 검증을 기기로 위장하지 않는다. 이번 옵션은 검증 방식 면제를 추가하지 않는다.

승인 원문·사유·옵션은 원장과 생성 진행판에 표시하고 B6 route가 보고서에도 그대로 실으라고 안내한다. 명시 정책이 있는 케이스의 `add-evidence --kind report`는 승인 전체를 report 증거의 `verify_override` 스냅샷으로 보존한다. B6 pass는 현재 승인과 일치하는 스냅샷이 없으면 거부한다. 따라서 정책을 변경한 뒤에는 보고서를 갱신하고 report 증거를 다시 등록한다. `verify-close`도 승인 인원·Codex 자격 및 최초 승인 원문(`verifier_policy_approval`)을 보존한다. 보고서의 기존 무결성 영수증 절차는 그대로 필요하다.

파일 단위 검증은 `python3 .claude/skills/qa-defect-loop/scripts/qa_case.py selftest`이다. 승인 1명+Codex의 CLI round/B5 pass 양성 대조, 기본 정책 음성 대조, 잘못된 승인 스키마, 검사 대상 제거, B6 승인 보존을 포함한다. 기본값대로 2명이 돈 라운드는 통과하고 1명뿐인 라운드는 거부되는지, 3명 승인은 받고 4명 승인은 거부하는지는 `_selftest_two_verifiers` 가 본다. 자기검증의 실행 건수 바닥도 함께 올려 검사 자체가 사라지면 실패한다.

## 정족수만 바꾸고 수렴 조건은 유지할 때

사용자가 격리 Codex 검증자 두 명을 승인한 경우 `verify-policy <case> --minimum 2 --allow-codex --from-round <완료 라운드+1> --approval '<사용자 답 원문>'`을 쓴다. 기존 `verify-override`의 수렴 면제와 분리되며, 완료 라운드는 소급 변경하지 않는다. `--minimum` 도 정수 1..3 이라서 기본값 2명보다 엄한 3명 승인을 같은 명령으로 적는다. 최소 라운드·HIGH 이후 기기 확인·마지막 만장일치·게이트·보고서 조건은 유지된다. B6 보고 증거에는 승인 정책 스냅샷도 기록된다.

승인이 적용되는 다음 B5 라운드에서 실제 Codex 검증자의 ID를 `--verifier-id codex-<실제 ID>`로,
모델을 `--model gpt-6.2-sol` 또는 `--model gpt-6.3-astra`로 기록한다. `--lane device|read`는 실제 검증
방식에 맞춘다. 원장은 모델명을 그대로 보존한다. 승인 범위의 첫 라운드 종료 및 HIGH 이후 재라운드의 교차검증
짝을 셀 때 Sol은 Sonnet 역할, Astra는 Opus 역할을 채운다. 완료 라운드에 모델을 소급 등록할 수 없고,
기존 모델 미기재 표에는 교차검증 역할을 부여하지 않는다.
