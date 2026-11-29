# Role map 디렉터리

`figma-snapshot-{slug}.json` — slug 1개당 1파일. `figma_sync.dart`의 입력.

role map 에는 그 프로젝트의 Figma 노드 ID 가 들어가므로 **프로젝트 데이터**다. 이 폴더에는 형식 예시
[`figma-snapshot-example.json`](figma-snapshot-example.json)(가짜 노드 ID) 하나만 둔다. 프로젝트의 role map 은
프로젝트 저장소 안 폴더에 두고 `.dlp/config.json` 의 `figma_config_dir` 로 가리키거나 실행할 때 `--config-dir` 로 준다.
둘 다 없으면 도구는 이 폴더(`tool/config`)를 본다 — 스킬을 프로젝트 안(`.claude/skills/figma-sync`)에 복사해 쓰는 경우다.

각 씬의 root 노드 ID + 이름 붙인 element 노드 ID를 사람이(또는 Claude가 Figma URL을 받아) 작성한다.
Node ID는 Figma에서 레이어 선택 → URL의 `node-id=1-2` → 콜론 형식 `1:2` 로 변환.

```json
{
  "slug": "design-system",
  "description": "디자인시스템 — 색/타이포/간격 기준 컴포넌트",
  "screens": {
    "buttons": {
      "rootNodeId": "1:2",
      "elements": {
        "primaryButton": "1:3",
        "primaryButtonLabel": "1:4"
      }
    }
  }
}
```

규칙 (fail-closed): `screens` 비어 있으면 exit 67, 노드 1개라도 못 찾으면 snapshot 미작성 + exit 2.

## `labelFills` — 견본 칠 대신 표 글자를 따르는 칸 (선택)

Figma 색 표에서 견본의 실제 칠과 옆에 적힌 글자가 다를 때, **글자를 앱 값으로 삼기로 정한 칸만** 여기에
선언한다. 생성기는 글자 노드를 함께 받아 «Neutral0, 18%» 를 같은 slug 의 원색 칸(`neutral0`) 칠과 18%
알파로 풀고, snapshot 의 그 칸에 `labelFill` 로 적는다. 원색 표(Primitive) 칸처럼 글자가 «#1A1816» 같은
색 값이면 그 값을 불투명 색으로 쓴다(가리킬 원색이 없어 `primitive` 를 적지 않는다).
견본 원값(`fillHex`·`fillArgb`)은 지우지 않는다.
generated dart 는 `labelFill` 값을 쓰고, 견본 원값과 사유를 주석으로 남긴다.

```json
"labelFills": {
  "stroke.stroke2Dark": {
    "labelNodeId": "1:14",
    "reason": "왜 견본이 아니라 글자를 따르나 — 한 줄, 누가 언제 정했나까지"
  }
}
```

- 키는 `<screen>.<element>` 이고 이 config 에 있는 칸이어야 한다.
- 글자는 «원색이름+단계» · «원색이름+단계, 퍼센트%» · «#RRGGBB» 만 읽는다. 앞의 두 꼴은 원색 칸이 이 slug 안에 정확히 하나여야 하고 불투명이어야 한다.
- 위 조건 가운데 하나라도 어긋나면 exit 67, 글자 노드를 못 받으면 exit 2 다.
- 견본과 글자가 같아지면(디자이너가 Figma 를 고친 경우) 동기화 로그가 «지워도 된다» 고 알린다. 그때 이 항목을 지운다.
- 선언한 칸은 프로젝트 문서에 «지금 선언» 목록으로 남긴다(무엇을·언제·누가 정했나). 원본 프로젝트의 예:
  `neutral.neutral900` 하나(2026-11-18 사용자 결정 — 표 글자 «#1A1816», 견본 사각형은 변수 없는 맨 칠 #25201E).
  앞서 있던 `stroke.stroke2Dark`(2026-09-30, «Neutral0, 18%»)는 견본과 글자가 같아져 2026-10-30 재동기화 때 지웠다.
  프로젝트에 drift 테스트(원본 `<test_root>/design_system/figma_snapshot_drift_test.dart`)가 있으면 그것이 선언과 snapshot·generated 가 일치하는지 본다.
