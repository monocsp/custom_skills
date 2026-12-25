# QA 결함 루프 일반화 계획

## 현재 상태

원본 앱 레포의 QA 결함 루프 묶음을 이 저장소의 flutter-dart/ 로 옮겼고, 지금 판은 원본 프로젝트에서 옮긴 판이다. 스킬 13개와 에이전트 4개이고, 설치 목록은 bundles/qa-loop.txt 다. 이 묶음은 dev-loop 묶음 위에 얹는다.

스킬은 qa-batch, qa-defect-loop, qa-defect-triage, qa-defect-repro, qa-defect-diagnose, qa-defect-fix, qa-defect-verify, qa-defect-report, sim-scenario-batch, sim-biometric, sim-video-record, device-capture, worktree-teardown 이다. 에이전트는 qa-batch-fixer, qa-prescan, qa-scenario-author, qa-evidence-judge 다.

옮길 때는 구조를 바꾸지 않고 개인 정보와 제품 식별자만 지웠다. 지금도 식별자만 치환한 판이고, 원본 레포의 게이트·원장·경로 구조를 전제한다. 개인 홈 경로 하나는 자리표시자로, 앱 번들 ID 는 com.example.app.dev 로, 원본 레포 이름은 my-app 으로 바꿨다. 위젯과 클래스 이름에 붙은 제품 접두어는 `App` 으로 바꿨다. 제품 기능 이름은 chat-* 계열 중립 이름으로 바꿨다. 토큰이나 실제 이메일은 원본에도 없었다.

번들에 없는 원본 레포 전용 스킬 세 개는 옮기지 않았다. 하나는 B1 에서 서버 탓인지 가르는 API 프로브이고, 나머지는 화면 보고 스킬과 계약 드리프트 점검 스킬이다. server-response-mock 도 옮기지 않았다. 서버 응답을 목으로 바꿔 실기에서 화면을 보는 도구인데, 규칙 파일이 원본 프로젝트의 서버 환경을 전제하고 있어서 정리 없이는 옮길 수 없다.

`bash scripts/selftest_all.sh` 로 재면 이 묶음의 자기검증 20개(Python 18개, 셸 2개) 가운데 11개가 통과하고 9개는 «알려진 실패» 다. 9개는 gate_batch.py, intake.py, run_manifest.py, orca_batch.py, selftest_worktree.sh, verify_roles.py, verify_skill_rules.py, qa_case.py, stage_lead.py 다. 원본 레포에만 있는 파일(`.claude/` 배치, scripts/ac_trace.py, scripts/render_paths.py 등)을 찾지 못해서 실패한다. 기대 결과는 [scripts/selftest.expected](../../scripts/selftest.expected) 에 있다.

원본 레포에 묶인 지점은 다음과 같다. qa-loop 묶음의 폴더와 에이전트 파일에 아래 문자열이 여러 번 나온다.

| 묶인 지점 | 문자열 |
|---|---|
| 게이트 인프라 | rcm, remote_ci.sh, local_ci.sh, 원격 빌드 서버 이름 |
| 고정 경로 | .claude/skills/qa-batch, .claude/skills/qa-defect-loop |
| 원장과 문서 위치 | cases.json, AGENTS.md 인용 |

여기서 rcm 은 원격 지속적 통합 큐이고, 원장은 케이스를 한곳에 적어 두는 cases.json 을 가리킨다.

## 할 일

순서는 아래와 같다. 앞 단계가 뒤 단계의 전제가 된다.

1. **루트와 경로 해석.** 스크립트들은 ROOT 를 스크립트 위치에서 네 단계 위로 계산한다. <root>/.claude/skills/<스킬>/scripts 구조를 가정한 것이다. 프로젝트에 링크한 뒤 .claude/skills/... 경로로 부르면 abspath 라서 동작하지만, 저장소 안에서 직접 부르면 깨진다. 개발 루프 dlp.py 가 쓰는 루트 해석 순서인 환경 변수, .dlp/config.json, git 최상위를 QA 스크립트도 같이 쓴다. 문서에 고정된 스킬 경로는 자리표시자로 바꾼다. 목표는 자기검증이 저장소 밖에서도 도는 것이다.

2. **설정 스키마 확장.** .dlp/config.json 에 qa 절을 추가한다. 담을 값은 원장 경로, 회차 폴더, 게이트 명령, 게이트 결과 판정 방식이다. 환경 변수 QA_BATCH_UDID, QA_BATCH_LEDGER, QA_BATCH_ROUND_DIR, QA_BATCH_SESSION, QA_BATCH_REGISTRY_DIR, QA_BATCH_ORCA, QA_CASE_LOCK_DIR 은 이름을 유지하고 문서에 표로 정리한다. 이 일곱 개 밖의 환경 변수가 있는지는 재료에 없으므로 스크립트에서 모아 확인한다.

3. **게이트 어댑터.** gate_batch.py 와 qa_case.py 는 rcm 출력 형식을 직접 해석한다. 해석 대상은 ::rcm::summary:: 요약 줄, rcm-last-job 기록 파일, 결과 JSON 줄이다. 개발 루프는 .dlp/config.json 의 게이트 명령 목록으로 같은 문제를 풀었다. QA 도 같은 설정에서 게이트 명령을 읽고, 결과 판정은 종료 코드를 기본으로 한다. rcm 요약 줄을 읽는 코드는 선택 어댑터 파일로 뺀다. remote_ci.sh, local_ci.sh, 원격 빌드 서버 언급은 설정 예시와 어댑터 파일에만 남긴다.

4. **문서 위치와 앱 규칙.** 스크립트와 문서는 cases.json 이 docs/project-guide/qa-cases/ 에 있고 회차 폴더가 docs/designs/handoff/qa-round-<날짜>/ 라고 가정한다. AGENTS.md 를 인용하고 docs/project-guide/impl/ 아래 문서를 여럿 가리킨다. 개발 루프처럼 <docs> 같은 자리표시자와 설정 키로 바꾼다. 앱 규칙은 AppText 등 디자인 시스템 컴포넌트, QaRegion, ErrorPresenter, ApiResult, harness_lints, scripts/new_feature.sh, test/support 도우미를 전제로 한다. 개발 루프가 쓴 방식대로 ref.app_rules 설정을 읽고, 문서에는 «프로젝트에 있으면» 한 줄을 둔다.

5. **번들 밖 호출 정리.** 번들에 없는 스킬과 문서를 부르는 곳은 서버 API 프로브, 화면 보고 스킬, 계약 드리프트 점검 스킬, 원격 빌드 서버용 CI 와 QA 스킬, server-response-mock, 검증 에이전트 운영 기록 문서다. korean-writing 스킬과 korean-writer 에이전트는 전역에 있다. 각 호출을 «있으면 부르고, 없으면 무엇으로 대신한다» 꼴로 바꾼다. 호출마다 대신할 수단은 재료에 없으므로 이 단계에서 정한다.

6. **자기검증과 preflight.** preflight.sh 는 자기검증 일곱 개만 돌리고 나머지는 «게이트(local_ci.sh)가 돌린다» 로 면제한다. 원본 레포 밖에는 그 게이트가 없다. 그래서 20개 모두 임시 샌드박스 루트에서 초록이 되게 고치고, preflight 가 전부를 돌리게 한다. 지금 실패하는 9개를 1단계부터 3단계까지의 결과로 다시 돌려 보고, 남는 실패를 하나씩 해결한다.

7. **개발 루프 쪽 연결 복원.** 개발 루프를 옮길 때 QA 결함 루프와 배포 스킬을 부르는 절은 지우거나 «프로젝트에 있으면» 으로 바꿨다. QA 묶음이 들어왔으므로 QA 결함 루프로 넘기는 연결을 되살린다. 그 뒤의 동기화에서 _shared/ac-trace.md 와 _shared/stage-lead.md 의 QA 결함 루프 절은 되살렸고, 남은 곳을 마저 확인한다. 배포 스킬 쪽 연결을 되살릴지는 재료에 없다.

8. **남은 제품 문맥 정리.** references/incidents.md 와 셀프테스트 픽스처의 회차 날짜, 케이스 이름, 화면 이름은 중립 본보기로 바꿨다. 앞 단계에서 일반화하면서 새로 생기는 본보기도 같은 방식으로 쓴다.

9. **server-response-mock 편입 검토.** 규칙 파일에서 원본 프로젝트의 서버 환경에 묶인 값을 걷어낸 뒤 편입할지 정한다. 가장 뒤에 두는 이유는 앞 단계의 설정과 자리표시자 방식을 이 정리에도 써야 하기 때문이다.

구현에 들어가기 전에 정할 것이 셋 있다. qa 절의 키 이름, 어댑터 파일의 위치, 5단계에서 호출마다 정할 대체 수단이다. 셋 다 재료에 없다.

## 완료 기준

다음 둘을 모두 만족하면 끝난다.

- 빈 Flutter 프로젝트에 install.sh --project 로 dev-loop 와 qa-loop 를 링크한 뒤 preflight.sh --selftest 와 자기검증 20개가 모두 초록이다.
- 설정 예시와 어댑터 파일을 빼면 flutter-dart/ 안에서 rcm, remote_ci.sh, local_ci.sh, 원격 빌드 서버 이름 검색 결과가 0건이다.

둘이 충족되면 bundles/qa-loop.txt 머리의 경고 문단과 README 의 경고를 지운다.
