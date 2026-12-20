# Issue Fix — Issue 起点の開発フロー

**GitHub Issue の内容を読み取り、計画→実装→テスト→レビューの 4 フェーズで開発を進めます。**

## Usage

```
/issue-fix #42
/issue-fix 42
/issue-fix           # AskUserQuestion で Issue 番号をヒアリング
```

## Context 収集

スキル実行時に以下の情報を収集する:

```bash
# ブランチ・ステータス・最近のコミット
git branch --show-current
git status --short
git log --oneline -5
```

## Workflow

### Phase 1: 計画

#### 1-1. Issue 内容の取得

`$ARGUMENTS` から Issue 番号を取得する。引数がなければ AskUserQuestion で確認する。

```bash
gh issue view {番号} --json number,title,body,labels,assignees
```

#### 1-2. 関連コードの調査

Issue の内容から関連するコードを Grep/Glob で調査する:

- エラーメッセージやキーワードで検索
- 関連ファイルの特定
- 影響範囲の把握

#### 1-3. 実装計画の提示

以下の形式で計画を提示する:

```markdown
## Issue #{番号}: {タイトル}

### 要約

{Issue の内容を 1-2 文で要約}

### 変更予定ファイル

- `path/to/file1.ts` — {変更内容}
- `path/to/file2.ts` — {変更内容}

### 実装手順

1. {ステップ 1}
2. {ステップ 2}
3. {ステップ 3}

### リスク・注意点

- {潜在的な問題と対策}

### 受け入れ条件

- [ ] {機械検証可能な条件} — verify: `{コマンド}`
- [ ] {主観的な条件} — judge: {判定基準}
```

Issue 本文に受け入れ条件（Acceptance Criteria）が記載されている場合はそのまま転記する。記載されていない場合は、Issue の内容から補完案を提示し、1-4 のユーザー承認と合わせて合意を得てから確定する。

#### 1-4. ユーザー承認

AskUserQuestion で計画の承認を求める:

- 「計画通り進める」
- 「計画を修正する」
- 「中止する」

承認されなければ修正または中止する。

---

### Phase 2: 実装

#### 2-1. ブランチの準備状況を確認

**issue ごとに先に worktree を作成し、その worktree 上で作業を進める。**
そのため Phase 2-1 ではまず「作業用ブランチが既に準備済みか」を判定し、**準備済みならブランチ作成をスキップ**して現在ブランチでそのまま作業を開始する。worktree 作成の責務とブランチ作成の責務を二重化させない。

##### 準備状況の判定

以下のいずれかを満たせば「準備済み」とみなす:

- **worktree 内で実行している**: `git rev-parse --git-dir` と `git rev-parse --git-common-dir` が異なる（最も確実なシグナル）
- **base 以外のブランチにいる**: 現在ブランチが解決済み base branch（`$BASE`）と異なる

```bash
GIT_DIR=$(git rev-parse --git-dir)
GIT_COMMON_DIR=$(git rev-parse --git-common-dir)
CURRENT_BRANCH=$(git branch --show-current)

# base branch 解決（PR Standards Policy の resolver を利用）
: "${AI_ORCHESTRA_DIR:?AI_ORCHESTRA_DIR is not set}"
BASE=$(python3 "$AI_ORCHESTRA_DIR/packages/git-workflow/scripts/resolve_base_branch.py" 2>/dev/null || echo "")

# 判定に使う比較（下記いずれかが真なら「準備済み」）:
#   worktree 内     : [ "$GIT_DIR" != "$GIT_COMMON_DIR" ]
#   base 以外にいる : [ -n "$BASE" ] && [ "$CURRENT_BRANCH" != "$BASE" ]
```

- **準備済み（`$GIT_DIR` ≠ `$GIT_COMMON_DIR`、または `$BASE` が非空かつ `$CURRENT_BRANCH` ≠ `$BASE`）の場合**:
  - 追加のブランチ作成は **行わない**
  - 現在のブランチをそのまま採用し、「作業ブランチ: `{現在ブランチ}`」と明示報告する
  - 以降のフェーズ（4-3 のコミット、4-4 の `/pr-create` による push）は、ここで採用した現在ブランチ（`$CURRENT_BRANCH`）上で行う
  - そのまま 2-2 へ進む
- **未準備（base 上 かつ 非 worktree）の場合のみ**: 下記フォールバックでブランチを作成する

> **安全側の判断**: `$BASE` の解決に失敗した（空になった）場合、現在ブランチが `main` / `master` / `develop` / `stage` / `staging`（resolver の候補と同じ統合ブランチ）なら未準備として扱いブランチを作成する。それ以外（既に feature ブランチ等）は準備済みとみなしスキップする。統合ブランチ上で直接作業しないことを優先する。

##### フォールバック: ブランチ作成（base 上・非 worktree のときのみ）

Issue のラベルからブランチプレフィックスを決定する:

| ラベル  | プレフィックス | 例                         |
| ------- | -------------- | -------------------------- |
| bug     | `fix/`         | `fix/issue-42-login-error` |
| feature | `feat/`        | `feat/issue-42-dark-mode`  |
| task    | `chore/`       | `chore/issue-42-ci-setup`  |
| その他  | `fix/`         | `fix/issue-42-slug`        |

```bash
git checkout -b {prefix}issue-{番号}-{slug}
```

- `{slug}` は Issue タイトルから英語 kebab-case で生成（最大 30 文字）
- 既にブランチが存在する場合は AskUserQuestion で確認

#### 2-2. コード変更

Phase 1 の計画に基づいてコードを変更する。

**コードの実装は担当の implementation agent に委譲する。** 担当は `cli-tools.yaml` の `implementation_routing` で決まる（`"${AI_ORCHESTRA_PYTHON:-python3}" "$AI_ORCHESTRA_DIR/packages/agent-routing/scripts/resolve_impl_agent.py" --project "$PWD" <ファイル>...` で解く）。prompt に実行ツール（Codex CLI 等）や sandbox は書かない。ルーティングは hook が注入する `[Resolved Routing]` とエージェント定義に任せる。

```
Task(subagent_type="{agent}", prompt="""
タスク: {計画に基づく変更内容}
対象ファイル: {files}
""")
```

**オーケストレーターが直接 Edit してよいのは**、人の入力 1 回あたり `implementation_routing.max_direct_lines`（既定 10 行）以内のコードの変更と、コード以外のファイル（`code_extensions` に当たらないもの）の変更だけ。変更の箇所数では決めない。行数を超えると編集の直前の判定（PreToolUse hook）が拒否して担当を示すので、その担当に渡す。Bash での書き込みで迂回しない。

- 既存のコードスタイルに合わせる
- 小さく安全なステップで修正する
- 変更後は差分の要点を報告する

---

### Phase 3: テスト

#### 3-1. テスト実行

プロジェクトにテストコマンドがある場合は実行する:

```bash
# package.json の scripts.test があれば
npm test

# pytest が使えれば
pytest

# テストコマンドが不明な場合はスキップし、理由を明示
```

#### 3-2. 完了条件チェック

以下をチェックする:

- [ ] Issue に記載された条件を満たしているか
- [ ] テストが通るか（テストがある場合）
- [ ] 既存の機能を壊していないか

Issue 本文の受け入れ条件は次の手順で検証する:

- `— verify: \`コマンド\`` 付きの条件は、**そのコマンドを実際に実行して pass を確認する**（未実行のままチェック済み扱いにしない）
- `— judge:` 付きの条件は、判定基準と照合して確認する
- 検証対象は Phase 1（1-3「受け入れ条件」）でユーザーと合意した受け入れ条件とする

NG の場合は Phase 2 に戻って修正する。

---

### Phase 4: レビュー

レビューは `/review` スキルに委ねる。レビュアーの選定、設計書との突合、指摘の検証は `/review` の手順に従う。

**委譲先スキルの呼び出し方**（4-1 の `/review`、4-4 の `/pr-create`）: Claude Code では Skill ツールで呼ぶ。Skill ツールの無い CLI（Codex CLI 等）では、このスキルと同じ skills ディレクトリにある委譲先の `SKILL.md`（例: `.agents/skills/review/SKILL.md`）を読み、その手順どおりに実行する。

#### 4-1. `/review` の実行

`/review`（引数なし。スマート選定）を実行する。`.md` のみの変更の扱い（原則スキップ、仕様書・API ドキュメントは `spec-reviewer`）も `/review` に従う。

`/review` が使えない環境（quality-gates パッケージ未導入）では、`code-reviewer` をサブエージェントで起動し、`git diff --stat` と `git diff` を渡して Tiered Output 形式（Critical / High / Medium / Low）で報告させる（次の「スキル内レビューのレビュアー選定」のパスパターンで専門レビュアーを 1 名まで足す）。

#### スキル内レビューのレビュアー選定

`/review` が使えない環境のフォールバックで使う、変更内容に応じたレビュアーの選び方（レビューフェーズを持つスキル共通の最低基準。`skill-review-policy` ルールの案内先）。レビューフェーズを持つスキルは、変更内容に応じた適切なレビュアーで実質的なレビューを実施すること。

原則として、スキルのレビューフェーズでは以下を必ず実行する:

1. **変更ファイルの分析**: `git diff --stat` で変更ファイル一覧を取得
2. **レビュアー選定**: 下記マッピングに基づき 1-2 個のレビュアーを選定
3. **サブエージェントレビュー実行**: 選定されたレビュアーをサブエージェントとして起動
4. **結果の確認**: Critical/High 指摘があればレビューフェーズ内で対応

##### パスパターンによる追加選定

パスパターンは**ベースライン（`code-reviewer`）に追加**する形で専門レビュアーを選定する。
ソースコード変更がある限り `code-reviewer` は必ず含まれる。

変更ファイルのパスに以下のパターンが含まれる場合、対応するレビュアーを**追加**する:

| パスパターン                                                            | 追加レビュアー            | 理由               |
| ----------------------------------------------------------------------- | ------------------------- | ------------------ |
| `packages/core/`, `packages/*/hooks/`                                   | + `architecture-reviewer` | インフラ・共通基盤 |
| `auth`, `login`, `session`, `token`, `password`, `secret`, `permission` | + `security-reviewer`     | 認証・認可関連     |
| `api/`, `routes/`, `endpoints/`, `graphql/`, `handler`                  | + `security-reviewer`     | API 変更           |
| `db/`, `migration`, `schema`, `model`, `prisma`, `drizzle`              | + `performance-reviewer`  | データベース変更   |
| `components/`, `pages/`, `views/`, `ui/`, `styles/`, `css`              | + `ux-reviewer`           | フロントエンド変更 |
| `config/`, `settings`, `.env`, `docker`, `infra/`, `terraform`          | + `security-reviewer`     | インフラ・設定変更 |
| `test`, `spec`, `__tests__`                                             | （追加なし）              | テストコード変更   |
| `docs/`, `*.md`（ドキュメントのみの変更）                               | レビュー不要              | ドキュメントのみ   |

##### 選定ルール

1. **ベースライン**: ソースコード変更がある限り `code-reviewer` を必ず含める
2. **最大 2 レビュアー**: パスマッピングの結果を統合し、最大 2 個に絞る
3. **優先順位**: `security-reviewer` > `code-reviewer` > `performance-reviewer` > `ux-reviewer`
4. **ドキュメントのみの例外**: `.md` ファイルのみの変更はレビューをスキップ可

##### レビュー実行パターン

```
# 1. 変更ファイル一覧を取得
git diff --stat

# 2. 上記ガイドに基づきレビュアーを選定（例: code-reviewer + security-reviewer）

# 3. サブエージェントでレビュー実行
Task(subagent_type="code-reviewer", prompt="""
以下の変更をレビューしてください:

変更ファイル:
{git diff --stat の結果}

変更内容:
{git diff の結果（対象ファイル）}

Tiered Output 形式（Critical/High/Medium/Low）で報告してください。
""")
```

複数レビュアーの場合は **並列実行** する（`run_in_background=true`）。

##### Critical/High 指摘への対応

レビュアーが Critical または High の指摘を返した場合:

| 重要度         | 対応                                    |
| -------------- | --------------------------------------- |
| **Critical**   | 必ず修正してから次のフェーズに進む      |
| **High**       | ユーザーに AskUserQuestion で対応を確認 |
| **Medium/Low** | 報告のみ。次のフェーズに進んでよい      |

このポリシーはレビューフェーズを持つ全スキルに適用される（`issue-fix` Phase 4 は通常 `/review` に委譲し、`/review` が使えない環境のフォールバックでこの選定に従う。その他、レビューフェーズを含むカスタムスキルも同様）。マージ前の最終確認は `/review` や `/release-readiness` で補完する。

##### `/review` スキルとの違い

|                | スキル内レビュー（この選定） | `/review`（スマート選定）                              | `/review all`              |
| -------------- | ---------------------------- | ------------------------------------------------------ | -------------------------- |
| レビュアー数   | 1-2（パスパターンのみ）      | 2-4（ベースライン 2 + パス + diff コンテンツスキャン） | 全 7 レビュアー            |
| 起動タイミング | スキル内レビューフェーズ     | ユーザー明示的実行、`issue-fix` Phase 4                | ユーザー明示的実行         |
| 目的           | 変更に応じた最低限の品質確認 | 効率的な包括レビュー                                   | リリース前の網羅的レビュー |
| 選定ロジック   | パスパターンのみ             | パス + diff コンテンツスキャン                         | 選定なし（全員）           |
| 指摘への対応   | Critical は必須修正          | ユーザー判断                                           | ユーザー判断               |

##### 4 視点網羅オプション（成果物セルフレビュー）

**用途**: スキルが生成した成果物を、パスパターンに依存せず 4 つの固定視点で網羅レビューしたい場合の
オプション。通常のパスパターン選定を置き換えるのではなく、明示的に
「網羅レビューしたい」ときに上乗せする。

| 視点         | 対応レビュアー         | 観点                                  |
| ------------ | ---------------------- | ------------------------------------- |
| **Security** | `security-reviewer`    | 脆弱性・認可・情報漏洩                |
| **Perf**     | `performance-reviewer` | 計算量・I/O・ボトルネック             |
| **Quality**  | `code-reviewer`        | 可読性・保守性・バグ                  |
| **a11y**     | `ux-reviewer`          | UX・アクセシビリティ（UI 成果物のみ） |

- a11y 視点は UI 成果物（`components/` `pages/` `views/` `ui/` 等）を含む場合のみ有効化する。
- 4 視点は並列実行し、結果は Tiered Output（Critical/High/Medium/Low）に集約する。
- skill-evolution（`packages/skill-evolution`。スキルの実行範囲の記録と改善候補の台帳）とは独立。こちらは「成果物の品質」を、
  skill-evolution は「実運用で起きた失敗のスキルの実行への帰属と、その改善の受け渡し」を対象とする（責務が異なる）。

#### 4-2. 指摘対応

`/review` が最後に出力した Review Summary（Phase 4 の Tiered Output。`review.auto_fix` が有効ならループ最終回のもの）で判断する。auto_fix 有効時の Final Report は件数の推移しか持たないため、High の内容は Review Summary から拾う:

- **Critical**: Phase 2 に戻り修正する（必須）。auto_fix 有効時は、自動修正の後も残った Critical（Final Report が FAILED）が対象。指摘検証で `uncertain` のまま残った Critical と `NEEDS_REVIEW` の指摘は、AskUserQuestion で修正するか受け入れるかを確認してから進む
- **High**: ユーザーに AskUserQuestion で対応を確認（Final Report が PASSED でも High が残っていれば確認する）
- **指摘なし / Medium 以下のみ**: 次のステップに進む（`.md` のみの変更で `/review` がレビューをスキップした場合も同じ）

`/review` の Auto-Fix がコードを変更した場合（Final Report に修正の記録がある場合）は、4-3 に進む前に Phase 3 に戻り、テストと受け入れ条件の verify をやり直す。

#### 4-3. コミット

コミットメッセージは日本語で、Issue 参照を含める:

```bash
git add {変更ファイル}
git commit -m "{prefix}: {変更内容の要約}

Closes #{番号}"
```

プレフィックスは Issue のラベルに応じて決定する:

- bug → `fix:`
- feature → `feat:`
- task → `chore:`

#### 4-4. 次アクション選択

AskUserQuestion で次のアクションを選択:

- **PR 作成**: `/pr-create` で Pull Request を作成
- **追加修正**: Phase 2 に戻る
- **完了**: 現在の状態で終了

##### PR 作成時

`/pr-create --issue {番号}` を実行する。base branch の解決、PR テンプレート、タイトルとラベル、`Closes #{番号}` の付与、push は `/pr-create` の手順に従う（`--issue` 付きの呼び出しでは作成前のプレビュー確認を省略する。同じブランチに既存 PR がある場合の確認は `/pr-create` 側で行う）。4-2 のレビュー結果を本文に残す場合は `--reviewers "{レビュアー}: {結果の要約}"` を付ける。

## 注意事項

- `gh` コマンドは認証済みであることを前提とする
- Phase 1 で必ずユーザーの承認を取ってから実装に進む
- コミットメッセージは日本語で記述する
- 既存の仕様や振る舞いを壊さないことを最優先する
- 大きな変更が必要な場合は、複数の小さなコミットに分割する
- 説明・出力は日本語で行う
