// qa-verify-readonly.workflow.js — /pr 3채널 검증의 isolate 2채널, **변조 없는(read-only) 판본**.
//
// **왜 이게 따로 있나.** 원본 `qa-verify.workflow.js` 는 machine 항목 반증자에게
//   `isolation: 'worktree'` 를 줘서 mutation testing 을 시킨다. 그런데 **이 저장소가 이미
//   linked worktree 일 때 그 격리가 깨져 변이가 메인 트리에 그대로 떨어진다**
//   (2026-08-08 실제 발생 — `router_location.dart` 의 수정이 옛 코드로 원복됐고,
//    `app.dart` 의 게이트 배선이 통째로 빈 스트림으로 바뀌었다. 둘 다 손으로 복원했다).
//   원본 프로젝트에서 같은 사고가 세 번 기록됐다.
//
// 그래서 이 판본은 **아무도 파일을 안 고친다.** 대신 반증자에게 "이 테스트가 무감각한지"를
//   코드로 추론하게 하고(어서션이 실제 값을 보는가, 상수끼리 비교하는 항등식인가,
//   가짜 값을 넣고 그대로 나오는지만 보는가), 그 판단 근거를 남기게 한다.
//   실제 mutation 실증은 메인 에이전트가 **직렬로 한 건씩** 수행하고 즉시 복원한다.
export const meta = {
  name: 'pr-qa-verify-readonly',
  description: 'PR 체크리스트 항목별 isolate 1차감사 + 적대적 반증 (파일 변조 없음)',
  phases: [{ title: '1차 감사' }, { title: '적대적 반증' }],
}

const VERDICT = {
  type: 'object',
  additionalProperties: false,
  properties: {
    item: { type: 'string' },
    verdict: { type: 'string', enum: ['pass', 'fail', 'uncertain'] },
    confidence: { type: 'string', enum: ['high', 'medium', 'low'] },
    evidence: { type: 'array', items: { type: 'string' } },
    sensitivityAnalysis: { type: 'string' },
    // ⚠️ **배열이다.** 앞 판본은 민감도를 문자열 하나로 받았고, 그래서 반증자가 값 변이 1건을
    //   적고 만족한 뒤 탐색을 끝냈다 — 검증 라운드마다 회피 축이 하나씩만 나와 다섯 번이 걸렸다
    //   (2026-08-22 앱잠금). 변이 1건으로 끝내는 습관은 프롬프트가 아니라 **데이터 형태**에
    //   박혀 있었다. machine 항목은 아래 세 kind 를 전부 채워야 하고, 스크립트가 그걸 검사한다.
    evasionProbes: {
      type: 'array',
      items: {
        type: 'object',
        additionalProperties: false,
        properties: {
          kind: {
            type: 'string',
            enum: ['value', 'equivalent-refactor', 'delete-target'],
          },
          probe: { type: 'string' },
          expected: { type: 'string' },
          leaks: { type: 'boolean' },
        },
        required: ['kind', 'probe', 'expected', 'leaks'],
      },
    },
    visualObservation: { type: 'string' },
    gap: { type: 'string' },
  },
  required: [
    'item',
    'verdict',
    'confidence',
    'evidence',
    'sensitivityAnalysis',
    'evasionProbes',
    'visualObservation',
    'gap',
  ],
}

let _args = args
if (typeof _args === 'string') {
  try {
    _args = JSON.parse(_args)
  } catch (_) {
    _args = null
  }
}
const items = (_args && _args.items) || []
// ⚠️ 빈 items 를 조용히 통과시키면 "검증했다"와 "검증할 게 없었다"가 같은 결과가 된다 —
//   이 스킬이 막으려는 fail-open 그 자체다. 던져서 호출부가 마주하게 한다.
if (!items.length) {
  throw new Error(
    'qa-verify: args.items 가 비었다 — 검증 대상이 0건이면 통과가 아니라 실패다. ' +
      '(args 를 JSON 문자열이 아니라 실제 배열/객체로 넘겼는지 확인하라)',
  )
}

const NO_EDIT = [
  ``,
  `⛔ 절대 금지: 저장소의 어떤 파일도 수정·생성·삭제하지 마라. Edit/Write/rm/git restore/git checkout 금지.`,
  `   이 저장소는 linked worktree 라 네 변경이 사람의 작업 트리를 직접 오염시킨다(실제 사고 발생).`,
  `   테스트를 돌려보고 싶어도 코드를 고치지 마라 — 읽어서 판단하라.`,
].join('\n')

function filesBlock(it) {
  const fs = (it.files || []).map((f) => `  - ${f}`).join('\n')
  const gs = (it.goldens || []).length
    ? `\n첨부 이미지(Read 로 직접 보고 관찰):\n${it.goldens.map((g) => `  - ${g}`).join('\n')}`
    : ''
  return `직접 Read 할 파일:\n${fs}${gs}`
}

function primaryPrompt(it) {
  return [
    `너는 Flutter 코드 감사관이다. 저장소 루트에서 아래 주장을 엄밀히 검증하라.`,
    `추측 금지 — 파일을 직접 Read 하고 claim 의 각 하위 주장을 코드 값·테스트 어서션과 대조하라.`,
    NO_EDIT,
    ``,
    `CLAIM: ${it.claim}`,
    ``,
    filesBlock(it),
    ``,
    it.kind === 'machine'
      ? `이 항목은 [기계검증] 대상이다. 회귀 테스트가 claim 의 핵심 동작을 진짜로 단언하는지(존재 확인이 아니라) 보라.`
      : `이 항목은 [사람판단] 대상이다. 관찰을 visualObservation 에 적되 최종 체크는 사람 몫이라는 전제로 의견만 낸다.`,
    `sensitivityAnalysis 에는 "이 테스트가 무감각하지 않은 근거"를 적어라 — 구현 값을 X 로 바꾸면`,
    `어느 어서션이 왜 깨지는지 코드로 추론해서. 상수끼리 비교하는 항등식이거나, 가짜 값을 넣고`,
    `그대로 나오는지만 보는 구조면 그 사실을 적고 verdict 를 낮춰라.`,
    `모든 하위 주장이 구체 근거로 충족될 때만 pass. 하나라도 미충족/불명이면 fail 또는 uncertain + gap.`,
    `evidence 는 file:line 형태. item 은 정확히 "${it.key}".`,
  ].join('\n')
}

function skepticPrompt(it, primary) {
  return [
    `너는 적대적 리뷰어다. 1차 감사관은 verdict="${primary && primary.verdict}" 로 결론냈다.`,
    `신뢰하지 말고 독립적으로 파일을 직접 Read 해 이 주장을 REFUTE(반증) 시도하라.`,
    NO_EDIT,
    ``,
    `CLAIM: ${it.claim}`,
    `1차 근거(검증 대상이지 신뢰 대상 아님): ${JSON.stringify((primary && primary.evidence) || [])}`,
    `1차 민감도 분석(역시 검증 대상): ${JSON.stringify((primary && primary.sensitivityAnalysis) || '')}`,
    ``,
    filesBlock(it),
    ``,
    it.kind === 'machine'
      ? [
          `[기계검증] **변이 3종을 각각 따져 보라 — 값 변이 하나로 끝내지 마라.**`,
          `evasionProbes 에 세 kind 를 전부 채운다(하나라도 비면 이 항목은 자동체크 대상에서 빠진다).`,
          `기대 결과는 앱 규칙 문서(ref.app_rules, 기본 AGENTS.md) 정의-완료의 네 결과다 — 정상 구현 초록 · 동치 리팩터 초록 ·`,
          `그 형태에 결함을 넣으면 빨강 · 검사 대상을 지우면 빨강.`,
          `  ① equivalent-refactor — **동작은 그대로 두고 형태만** 바꾼다: 호출을 tear-off 로 떼기(\`final f = o.m; … f();\`),`,
          `     본문을 헬퍼로 추출, provider 를 \`.value(...)\` 로 교체, 숨김을 \`AnimatedOpacity\`/\`Visibility(maintainSize:true)\``,
          `     로 교체, 식별자 개명·대소문자 변경, 실행만 \`unawaited\`/microtask 로 미루기(텍스트 순서 유지),`,
          `     선언을 앵커·고정폭 창(substring) **밖으로 이동**. **기대는 GREEN 이다.** 테스트가 빨개진다고`,
          `     읽히면(이름·위치·모양 같은 구현 세부를 잠갔으면) leaks=true.`,
          `  ② value — ①의 형태를 그대로 둔 채 **그 위에 결함을 넣는다**: 상수·가드를 망가뜨린다(폭 캡 160→400,`,
          `     duration 500→250, if 조건 제거). **기대는 RED 다.** 테스트가 여전히 통과한다고 읽히면(형태가 바뀐`,
          `     결함을 놓치면) leaks=true.`,
          `  ③ delete-target — 검사 대상 자체를 지운다: 그 등록/키/위젯을 통째로 제거, 양 로케일에서`,
          `     **동시에** 제거, 순회 대상을 빈 컬렉션으로. **기대는 RED 다.** 대상을 하나도 못 찾았을 때`,
          `     초록이라고 읽히면 그 검사는 꺼져 있는 것이다(fail-open) → leaks=true.`,
          `leaks=true 가 하나라도 있으면 verdict=fail. 파일은 고치지 말고 코드 경로를 읽어 판정하되,`,
          `expected 에 **예상 색(GREEN/RED)과 어느 줄이 그 판정을 만드는지**를 적어라.`,
          `그 밖에: claim 의 하위 주장이 테스트가 아니라 주석/문서에만 있는가, 테스트가 프로덕션이 아니라`,
          `테스트 안 헬퍼/상수만 검증하는가도 본다.`,
          `반증을 못 찾을 때만 pass. 애매하면 uncertain.`,
        ].join('\n')
      : [
          `[사람판단] 적대 리뷰하라. 설계가 과한지, 이름이 오해를 부르는지, 문서와 코드가 어긋나는지,`,
          `이미지가 claim 의 시각 의도와 다른지 본다. 어긋나면 fail + gap. visualObservation 필수.`,
          `이 항목은 자동 체크 대상이 아니다 — 네 verdict 는 사람 최종확인용 의견이다. evasionProbes=[].`,
        ].join('\n'),
  ].join('\n')
}

phase('1차 감사')
const results = await pipeline(
  items,
  (it) =>
    agent(primaryPrompt(it), {
      label: `audit:${it.key}`,
      phase: '1차 감사',
      schema: VERDICT,
      agentType: 'isolated-adversarial-verifier',
    }),
  (primary, it) =>
    agent(skepticPrompt(it, primary), {
      label: `refute:${it.key}`,
      phase: '적대적 반증',
      schema: VERDICT,
      agentType: 'isolated-adversarial-verifier',
    }).then((skeptic) => ({
      key: it.key,
      kind: it.kind,
      claim: it.claim,
      primary,
      skeptic,
      // 변이 3종을 실제로 다 봤는지는 **스크립트가 센다**. 프롬프트에만 맡기면 한 축만 보고
      //   "반증 못 찾음 → pass" 로 닫힌다(그게 앱잠금에서 다섯 라운드를 만든 구조다).
      probeCoverage: coverageOf(it, skeptic),
    })),
)

/** machine 항목이 변이 3종을 전부 따졌는지. 빠진 kind 가 있으면 자동체크 금지. */
function coverageOf(it, skeptic) {
  if (it.kind !== 'machine') return { complete: true, missing: [] }
  const seen = new Set(((skeptic && skeptic.evasionProbes) || []).map((p) => p.kind))
  const missing = ['value', 'equivalent-refactor', 'delete-target'].filter(
    (k) => !seen.has(k),
  )
  return { complete: missing.length === 0, missing }
}

// ⚠️ **경고만 남기면 강제가 아니다.** 로그 한 줄은 스크롤되면 사라지고, 그러면 "세 축을 다
//   봤다"가 다시 사람의 기억에 의존한다 — 이 저장소가 다섯 라운드를 태운 구조 그대로다.
//   그래서 판정을 **반환값에 박는다**: 변이 3종이 안 찬 항목은 `autoCheckEligible:false` 가
//   붙고, 최상위 `blockedFromAutoCheck` 에 이름이 실린다. PR 본문을 쓰는 쪽이 이걸 보고도
//   🤖 를 달면 그건 명시적 위반이지 실수가 아니다.
const scored = results.filter(Boolean).map((r) => ({
  ...r,
  autoCheckEligible: r.kind === 'machine' ? r.probeCoverage.complete : false,
}))
const blocked = scored.filter((r) => r.kind === 'machine' && !r.autoCheckEligible)
if (blocked.length) {
  log(
    `⚠️ 변이 3종 미완 → 🤖 자동체크 차단: ${blocked
      .map((r) => `${r.key}(빠짐: ${r.probeCoverage.missing.join(',')})`)
      .join(' · ')}`,
  )
}

return {
  items: scored,
  blockedFromAutoCheck: blocked.map((r) => ({
    key: r.key,
    missing: r.probeCoverage.missing,
  })),
}
