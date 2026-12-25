---
name: worktree-teardown
description: 워크트리·세션 정리. "머지하고 워크트리 브랜치 삭제해", "워크트리 종료해", "세션 종료해" 가 오면 이 스킬을 먼저 연다. 손으로 rm -rf·--force 금지. 세션의 워크트리를 정리하고 Orca 탭을 닫는다. "머지하고 워크트리 브랜치 삭제해", "워크트리 종료해", "세션 종료해", "이 워크트리 정리해", "브랜치 지우고 끝내자" 같은 말이 오면 이 스킬을 열고 scripts/worktree_end.py 를 부른다. 탭 닫기 → orca worktree rm(안 되면 git worktree remove, 강제 없이) → 병합이 증명된 로컬 브랜치 삭제 → 그 워크트리의 DerivedData·소유 장부 시뮬레이터 삭제를 결정적으로 한다. 손으로 rm -rf, git worktree remove --force, orca worktree rm --force, xcrun simctl delete 를 치지 마라 — 그 사이에 남는 것(DerivedData 약 2GB, 시뮬레이터)이 디스크를 채운 적이 있다.
---

# /worktree-teardown — 워크트리·세션 종료

> 정책: 워크트리를 지우는 길은 이 스크립트 하나다. 무엇을 지우고 무엇을 거부할지는 코드가 정하고, AI 는 부르기만 한다.
> 사유·실측은 `docs/project-guide/worktree-lifecycle.md` «워크트리를 지운 뒤» 절과 `scripts/worktree_end.py`·`scripts/worktree_teardown.py` 머리 주석.

## 언제 쓰나

사용자가 **"머지하고 워크트리 브랜치 삭제해"**, **"워크트리(세션) 종료해"**, **"이 워크트리 정리해"** 같은 말을 했다.
정리하는 것은 **이 세션의 워크트리**다. 다른 워크트리는 사용자가 이름으로 올린 것만 `--worktree` 로 지목한다.

## 절차 (이 순서 그대로)

1. **머지가 끝났는지 본다.** PR 이 아직 열려 있으면 `pr` 스킬의 머지 절차(게이트가 초록인 sha 확인 → 머지)를 먼저 끝낸다.
   머지 전에 이 스킬을 부르면 병합이 증명되지 않아 워크트리만 지워지고 로컬 브랜치는 남는다(의도된 안전장치다).
2. **사전 점검을 본다.** 이 세션의 워크트리 안에서. 스크립트는 **메인 워크트리의 것**을 먼저 쓴다(옛 브랜치에 든 사본은 옛 안전 규칙이다).
   메인에 없을 때만 이 워크트리의 사본을 쓴다.

   ```bash
   MAIN="$(git worktree list --porcelain | sed -n '1s/^worktree //p')"
   END="$MAIN/scripts/worktree_end.py"; [ -f "$END" ] || END="$(git rev-parse --show-toplevel)/scripts/worktree_end.py"
   python3 "$END" --dry-run
   ```

   거부 사유가 나오면 원인을 고친다. 아래 표의 인자는 **사용자가 그 조건이라고 말한 뒤에만** 붙인다. 거부를 처음 만나자마자 붙이지 마라.
   `--force` 류(`git worktree remove --force`, `orca worktree rm --force`)로 우회하는 명령은 어떤 경우에도 치지 않는다.
   **물었는데 답이 없으면 남긴다.** «정리해»·«종료해» 는 커밋 안 된 파일이나 QA 증거를 버리라는 답이 아니다. 그 파일을 짚어 받은 답만 허락으로 친다.
   `git stash`·`git clean`·`git checkout -- <파일>` 로 치워 거부를 없애는 것도 지우는 것과 같다.
   답을 못 받았으면 워크트리를 그대로 두고, 파일 목록과 질문을 마지막 답에 적고 끝낸다.

   | 거부 사유 | 할 일 |
   |---|---|
   | 미커밋 변경 | 커밋·푸시할지 버릴지 **사용자에게 묻는다** |
   | gitignore 된 QA 증거(`docs/designs/` `docs/qa-reports/` 와 어느 깊이의 `.qa/`) | 워크트리와 함께 사라진다. 필요한 것이 있는지 **사용자에게 묻고**, 있으면 메인 레포 같은 곳으로 옮긴다. 버려도 된다고 하면 `--allow-ignored` |
   | 어느 원격에도 없는 커밋 | 푸시한다 |
   | 다른 터미널이 붙어 있다 | 그 터미널이 남의 세션일 수 있다. **사용자에게 묻는다.** 쓰지 않는 터미널뿐이라고 사용자가 말하면 `--allow-other-terminals` |
   | 이 세션의 탭이 다른 워크트리에 붙어 있다 | 환경변수가 낡았다. 다른 탭을 닫지 않도록 멈춘 것이니 **사용자에게 알린다** |
   | Orca 가 응답하지 않는다 | Orca 앱이 꺼져 있는지 본다. 앱이 떠 있는데 CLI 만 응답이 없으면 잠시 뒤 다시 한다(`--no-orca` 로 못 넘긴다). 앱이 꺼져 있고 사용자가 Orca 를 쓰지 않는 세션이라고 한 뒤에만 `--no-orca` |
   | Orca 가 응답했지만 출력이 예상과 다름 | Orca 가 바뀌어 이 스크립트가 낡은 것이다. `--no-orca` 로 못 넘긴다. **사용자에게 알린다** |
   | 안쪽에 다른 워크트리가 있다 | 안쪽 워크트리부터 정리한다 |
   | `--base` 가 원격추적 ref 가 아니다 | `origin/dev` 처럼 `<원격>/<브랜치>` 로 다시 준다 |
   | 메인 워크트리 · locked · `-devqa` | 지우지 않는다. 사용자에게 알린다 |
   | HEAD 가 브랜치가 아님(detached) | 사용자에게 알린다 |

3. **사용자에게 먼저 알린다.** "60초 뒤 이 탭이 닫히고 워크트리와 브랜치가 지워집니다." 마지막 답을 그 안에 내보낸다.
4. **실행한다.** 사전 점검에서 쓴 것과 **같은 스크립트**를 부른다(점검은 새 규칙으로 하고 실행은 옛 사본으로 하는 어긋남을 막는다).

   ```bash
   MAIN="$(git worktree list --porcelain | sed -n '1s/^worktree //p')"
   END="$MAIN/scripts/worktree_end.py"; [ -f "$END" ] || END="$(git rev-parse --show-toplevel)/scripts/worktree_end.py"
   python3 "$END"
   ```

   스크립트가 떨어져 나가 바로 돌아온다. 지연이 끝나면 **점검을 한 번 더 하고**(그 사이에 작업이 생기면 취소한다)
   ① 이 세션의 탭을 닫고(탭을 닫은 뒤에도 지우기 직전에 한 번 더 점검한다) ② `orca worktree rm`(안 지워지면 `git worktree remove`, 강제 없음)
   ③ 원격을 fetch 한 뒤 **base 에 병합이 증명된** 로컬 브랜치를 지우고 ④ `worktree_teardown.py apply` 로 그 워크트리의
   DerivedData 와 소유 장부 시뮬레이터를 지운다. 방금 빌드해 최근 10분 안에 손댄 폴더가 있으면 11분 뒤 한 번 더 정리한다.
   dev·main·master 와 `release/`·`hotfix/` 브랜치는 병합돼 있어도 지우지 않는다. `orca worktree rm` 은 체크아웃돼 있던 브랜치를 git 이 안전하게
   지울 수 있으면(업스트림에 들어 있기만 해도) 스스로 지우므로, 보호 브랜치이거나 병합이 증명되지 않은 브랜치가 지워졌으면 같은 끝점과 업스트림 설정으로 되살린다.
5. **결과는 로그에 있다.** `~/Library/Logs/claude-session-end/<날짜>-<브랜치>.log` 와 macOS 알림. 탭이 닫히므로 이 세션은 결과를 못 본다.
   필요하면 다음 세션에서 로그를 읽는다. 중간에 예외로 멈췄다면 로그에 traceback 이 남고 실패 알림이 뜬다.
   알림이 «탭은 이미 닫았지만 … 워크트리는 그대로 둔다» 면 탭만 사라지고 워크트리가 남은 것이다. 로그의 «재점검 거부» 사유를 해소한 뒤
   메인 워크트리에서 `worktree_end.py --worktree <경로>` 를 다시 부른다(같은 사유가 남아 있으면 또 거부된다).

## 머지가 끝난 워크트리 전부를 한꺼번에 정리할 때(`--merged`)

메인 워크트리에서 dev 를 받으면 머지가 끝난 다른 워크트리를 확인 없이 지운다. 이 세션의 워크트리 하나를 지우는 위 절차와는 따로 돈다.
진입점은 둘이다. 하나는 `scripts/git-hooks/post-merge` 훅이고, 메인 워크트리가 dev 에서 merge 했을 때만 백그라운드로 정리를 시작한다.
다른 하나는 훅을 켜지 않은 환경을 위한 `scripts/dev_sync.sh` 이고, fetch 와 `pull --ff-only` 를 한 뒤 정리를 부른다.
훅은 merge 가 일어날 때만 돌기 때문에 `git fetch` 만 하거나 `git pull --rebase` 를 하면 돌지 않는다. 그럴 때는 `dev_sync.sh` 를 쓴다.

```bash
scripts/dev_sync.sh --dry-run                     # 무엇을 지우고 무엇을 건너뛸지 판정만 본다
scripts/dev_sync.sh                               # 받고 정리한다(결과는 로그와 알림)
python3 scripts/worktree_end.py --merged --dry-run   # 받지 않고 판정만 본다
```

아래 조건을 모두 만족하는 워크트리만 지운다. 하나라도 판정하지 못하면 그 워크트리는 건너뛴다.

| 조건 | 왜 |
|---|---|
| 위 «사전 점검» 표의 거부 사유에 하나도 걸리지 않는다 | 미커밋 변경, QA 증거, 푸시 안 된 커밋, Orca 터미널을 기존 장치 그대로 막는다 |
| 보호 브랜치(dev·main·master·release/·hotfix/)가 아니다 | 릴리스 워크트리는 머지된 뒤에도 여러 세션이 쓴다 |
| GitHub 에 그 브랜치의 머지된 PR 이 있고, 그 PR 의 head 가 지금 브랜치 끝과 같다 | origin/dev 에서 막 딴 새 브랜치는 끝점이 dev 의 조상이라 git 만으로는 «병합됨» 으로 보인다 |
| 브랜치 끝이 origin/dev 의 조상이다 | 다른 브랜치로 머지된 PR 과 squash 머지는 지우지 않는다 |
| 그 워크트리나 안쪽 폴더를 현재 디렉터리로 쓰는 프로세스가 없다(`lsof`) | Orca 밖 세션(일반 터미널의 Claude, VS Code 터미널)을 알아본다 |

지우기 직전에 PR head 와 현재 디렉터리를 한 번 더 확인한다. 지우는 일은 워크트리마다 위 절차의 실행 경로(탭 닫기를 뺀 ②③④)를 그대로 타고, 끝에 `worktree_teardown.py sweep --apply` 를 한 번 부른다.
결과는 `~/Library/Logs/claude-session-end/<날짜>-merged-cleanup.log` 와 알림 한 번으로 남는다. 알림의 «확인 필요» 는 머지된 PR 이 있는데 지우지 못한 워크트리이고, 로그에 그 이유가 있다.
QA 증거가 아닌 gitignore 된 파일(`.env`, `info/exclude` 로 숨긴 문서 등)은 막지 않고 함께 지운다. 대신 지우기 직전에 그 경로를 로그에 남긴다(앞 50개와 총 개수). `--dry-run` 도 그 개수와 목록을 보여 준다.
`--merged` 에는 `--allow-*`·`--no-orca`·`--worktree` 를 줄 수 없다. 프로젝트의 post-merge 훅에서 병합 정리를 건너뛰는 환경변수 이름을 확인해 `skip_merged_cleanup_var` 에 넣는다. 한 번만 훅을 건너뛰려면 `env "$skip_merged_cleanup_var=1" git pull ...` 이다.
알려진 한계: 현재 디렉터리를 바꾸지 않고 그 폴더를 연 프로그램(터미널 없이 폴더만 연 VS Code 창)은 알아보지 못한다.

훅은 `bash scripts/setup_git_hooks.sh` 로 켠다(`core.hooksPath` 를 `scripts/git-hooks` 로 바꾼다). 그러면 dev·main 직접 push 를 막는 `pre-push` 도 같이 켜진다. 켤지는 사용자가 정한다.

## 인자

| 인자 | 뜻 |
|---|---|
| `--dry-run` | 아무것도 안 바꾸고 사전 점검과 계획만 낸다 |
| `--worktree <경로>` | 이 세션 것이 아닌 워크트리. 그 워크트리에 붙은 터미널이 없어야 하고, 내 탭은 닫지 않는다 |
| `--allow-other-terminals` | 쓰지 않는 다른 터미널이 붙어 있어도 함께 끊는다. **처음 점검에서 본 터미널에 대한 허용이다** — 지연 중이나 탭을 닫는 동안 새로 붙은 터미널은 이 인자가 있어도 취소한다 |
| `--allow-ignored` | gitignore 된 QA 증거가 함께 사라져도 진행한다. 필요한 것을 옮겼거나 버려도 될 때만. 처음 점검 뒤에 새로 생기거나 바뀐 증거는 이 인자가 있어도 취소한다 |
| `--no-orca` | **Orca 앱이 꺼져 있고 CLI 가 응답하지 않을 때만** Orca 없이 진행한다(터미널 점검, 탭 닫기, `orca worktree rm` 을 건너뛰고 git 으로만 지운다). 앱이 떠 있으면(CLI 가 시간 초과나 오류를 내도) 못 넘기고, Orca 가 응답하면 무시하고 평소대로 점검하고, 응답했는데 출력이 이상해도 못 넘긴다 |
| `--delay <초>` | 탭을 닫기 전에 기다리는 시간(기본 60) |
| `--base <ref>` | 병합 여부를 재는 기준. `<원격>/<브랜치>` 형태의 원격추적 ref 만 받는다(기본 `origin/dev`) |
| `--merged` | 이 저장소에서 머지가 끝난 워크트리 전부를 정리한다. 위 «머지가 끝난 워크트리 전부» 절의 조건을 모두 만족하는 것만 지운다 |
| `--foreground` | 떨어져 나가지 않고 그 자리에서 한다. **디버깅용** — 탭이 닫히면 이 세션도 죽는다. 예외로 끝나면 종료코드 1 |

닫는 탭은 이 세션의 것(`ORCA_TERMINAL_HANDLE`)뿐이다. 다른 탭을 지목하는 인자는 일부러 없다. 그런 인자가 있으면 다른 세션의 탭을 내 것이라고 지목해
「다른 터미널이 붙어 있다」 점검을 피할 수 있기 때문이다.

## 하지 않는 것

- 손으로 `rm -rf`, `git worktree remove --force`, `orca worktree rm --force`, `git branch -D`(병합이 증명되지 않은 브랜치), `xcrun simctl delete` 를 치지 않는다.
- 원격 브랜치를 지우지 않는다(원격추적 ref 만 정리한다. 보호 브랜치의 것은 다른 세션이 기준으로 쓰니 그것도 그대로 둔다). 머지한 PR 의 원격 head 브랜치는 `pr_ready.py merge` 가 지운다(레포 설정의 자동 삭제는 꺼 둔다).
- 다른 세션이 쓰는 워크트리를 정리하지 않는다. **Orca 가 아는 터미널이 붙어 있으면** 스크립트가 거부한다. Orca 밖(Terminal.app 등)에서 그 워크트리를 쓰는 프로세스는
  알아볼 수 없으니, 사용자가 다른 곳에서도 쓰는 워크트리라고 하면 지우기 전에 먼저 확인한다.
- 시험용 환경변수(Orca 실행 파일·앱·프로세스 및 teardown 훅을 바꾸는 변수)로 점검이나 정리 스크립트를 바꾸지 않는다. 켜져 있으면 스크립트가 화면과 로그에 알린다.
- QA 증거로 보고 거부하는 폴더는 세 곳(`docs/designs/`, `docs/qa-reports/`, 어느 깊이의 `.qa/`)뿐이다. 그 밖에 gitignore 된 파일·폴더(빌드 산출물, `_workspace/`,
  다른 캡처 폴더 등)는 개수와 예시만 알리고 함께 지운다. 사용자가 그런 것이 있다고 하면 지우기 전에 먼저 옮긴다.
- 메인 워크트리(`my-app`)에서 부르지 않는다. 거부된다.
- 이 스킬로 만들지 않은 시뮬레이터(장부에 없는 기기)는 지워지지 않는다. 사람이 UDID 로 지목해 `sim-delete` 로 지운다.
