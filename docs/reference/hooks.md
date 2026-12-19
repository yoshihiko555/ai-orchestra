---
codd:
  node_id: "design:hooks"
  kind: design
  status: active
  depends_on:
    - id: "design:architecture"
      relation: references
  owner: ai-orchestra
---

# Hook リファレンス

**更新日**: 2026-10-28
AI Orchestra の全フックの動作と設定の詳細。

---

## 概要

Hook は Claude Code のライフサイクルイベントに応じて自動実行される Python スクリプト。`$AI_ORCHESTRA_DIR/packages/{pkg}/hooks/` に配置され、`.claude/settings.local.json` に登録される。

### フックイベント一覧

| イベント             | 発火タイミング                         |
| -------------------- | -------------------------------------- |
| `SessionStart`       | Claude Code セッション開始時           |
| `SessionEnd`         | Claude Code セッション終了時           |
| `UserPromptSubmit`   | ユーザーがプロンプトを送信した直後     |
| `InstructionsLoaded` | 指示書ファイルの読み込み完了時         |
| `PreToolUse`         | ツール実行前                           |
| `PostToolUse`        | ツール実行後                           |
| `PostToolUseFailure` | ツール実行が失敗した後                 |
| `PermissionDenied`   | auto mode がツール呼び出しを拒否した後 |
| `Stop`               | Claude Code が応答を返す直前           |
| `ExitPlanMode`       | プランモード終了時                     |
| `SubagentStart`      | サブエージェント起動時                 |
| `SubagentStop`       | サブエージェント停止時                 |

### フックの入出力

- **入力**: stdin から JSON を受け取る（イベントに応じた構造）
- **出力**: stdout に出力した文字列がセッションのコンテキストに注入される
- **終了コード**: 0 で正常終了。非ゼロでもセッションは継続する

---

## パッケージ別フック一覧

### core

| フック                       | イベント                   | 対象           | 説明                                                                                                                                                                                                                                                                                              |
| ---------------------------- | -------------------------- | -------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `load-task-state.py`         | SessionStart               | —              | plan ファイル（`.claude/plans/*.md`）からタスク状態を読み込みサマリーを出力                                                                                                                                                                                                                       |
| `set-plan-gate.py`           | PostToolUse                | Agent/Task     | プラン完了後にプランゲートを設定                                                                                                                                                                                                                                                                  |
| `check-plan-gate.py`         | PreToolUse                 | Agent/Task     | プランゲート確認（実装エージェントをブロック）                                                                                                                                                                                                                                                    |
| `clear-plan-gate.py`         | UserPromptSubmit           | —              | ユーザー入力時にプランゲートをクリア                                                                                                                                                                                                                                                              |
| `inject-shared-context.py`   | SubagentStart / PreToolUse | — / Agent/Task | SubagentStart で、解決済みルーティング（`[Resolved Routing]`）と共有コンテキストをサブエージェントに `additionalContext` で注入。PreToolUse（Agent/Task）は routing の値だけをオーケストレーターに表示のみ（共有コンテキストは見せず、入力は書き換えない。[ADR-064](../adr/ADR-20261104-064.md)） |
| `capture-task-result.py`     | PostToolUse                | Agent/Task     | サブエージェント結果を `.claude/context/session/entries/` に記録                                                                                                                                                                                                                                  |
| `update-working-context.py`  | PostToolUse                | Edit/Write     | 変更ファイルを `working-context.json` に追記                                                                                                                                                                                                                                                      |
| `cleanup-session-context.py` | SessionEnd                 | —              | `.claude/context/session/` をクリーンアップ                                                                                                                                                                                                                                                       |

### agent-routing

| フック            | イベント         | 対象 | 説明                                                        |
| ----------------- | ---------------- | ---- | ----------------------------------------------------------- |
| `agent-router.py` | UserPromptSubmit | —    | プロンプトからエージェントを検出し `[Agent Routing]` を出力 |
| `impl-routing-guard.py` | UserPromptSubmit / PreToolUse | — / Edit・Write・MultiEdit・NotebookEdit・Bash | メインのコード編集が人の入力 1 回あたりの上限（既定 10 行）を超えると拒否し、担当の実装エージェントを示す。UserPromptSubmit で合計を数え直す。Bash は書き込みと推定したものを記録するだけ（ADR-20261129-072） |

### quality-gates

| フック                          | イベント    | 対象            | 説明                                         |
| ------------------------------- | ----------- | --------------- | -------------------------------------------- |
| `check-context-optimization.py` | PreToolUse  | Read/Grep/Bash  | 大きすぎる読み込みや `cat` 利用を抑制（絞り込み済みの検索には出さず、Read と Bash の注意は同じ文脈で種類ごとに 1 回） |
| `post-implementation-review.py` | PostToolUse | Edit/Write      | 一定量の変更後にレビューを提案               |
| `post-test-analysis.py`         | PostToolUse | Bash            | テスト実行結果を分析し `quality_gate` を記録 |
| `lint-on-save.py`               | PostToolUse | Edit/Write      | ファイル種別ごとの自動 lint / format 実行    |
| `test-tampering-detector.py`    | PostToolUse | Edit/Write/Bash | skip/disable 追加やテスト削除を警告          |
| `test-gate-checker.py`          | PostToolUse | Edit/Write      | テスト品質ゲートチェック                     |
| `turn-end-summary.py`           | Stop        | —               | 次ターン向け `systemMessage` を生成          |
| `final-text-enforcer.py`        | Stop        | —               | 最後の assistant メッセージにテキストがなければ、固定 reason の `decision: block` で最後のテキスト出力を促す |

### audit

| フック                         | イベント           | 対象           | 説明                                                   |
| ------------------------------ | ------------------ | -------------- | ------------------------------------------------------ |
| `audit-bootstrap.py`           | SessionStart       | —              | セッションログ初期化 + `session_start` 記録            |
| `audit-session-end.py`         | SessionEnd         | —              | セッション集計 + `session_end` 記録                    |
| `audit-prompt.py`              | UserPromptSubmit   | —              | 期待ルートを予測し `prompt` を記録                     |
| `audit-route.py`               | PostToolUse        | 全 PostToolUse | 実ルート照合 + `route_decision` 記録                   |
| `audit-cli.py`                 | PostToolUse        | Bash           | Codex / Antigravity CLI（`agy -p`）呼び出しを `cli_call` として記録 |
| `audit-subagent-start.py`      | SubagentStart      | —              | サブエージェント開始を記録                             |
| `audit-subagent-end.py`        | SubagentStop       | —              | サブエージェント終了を記録                             |
| `audit-instructions-loaded.py` | InstructionsLoaded | —              | 読み込まれた指示書を記録                               |

### codex-suggestions

| フック                        | イベント    | 対象       | 説明                                             |
| ----------------------------- | ----------- | ---------- | ------------------------------------------------ |
| `check-codex-before-write.py` | PreToolUse  | Edit/Write | `[Codex Suggestion]` を出力して Codex 相談を促す |
| `check-codex-after-plan.py`   | PostToolUse | Agent/Task | プラン完了後に Codex レビューを提案              |

### codd

| フック                       | イベント    | 対象       | 説明                                                                                                                      |
| ---------------------------- | ----------- | ---------- | ------------------------------------------------------------------------------------------------------------------------- |
| `codd-scan-postedit.py`      | PostToolUse | Edit/Write | scope 内ファイル編集時に `codd scan` を実行し graph を再構築（常に非ブロック、`hooks.scan_on_edit` opt-in・既定 `false`） |
| `codd-validate-precommit.py` | PreToolUse  | Bash       | `git commit` 検出時に `codd validate` を実行し warn/block（`hooks.validate_on_commit` opt-in・既定 `warn`）               |

### fail-logs

| フック                      | イベント                                            | 対象 | 説明                                                                                                                                      |
| --------------------------- | --------------------------------------------------- | ---- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| `capture-failures.py`       | PostToolUse / PostToolUseFailure / PermissionDenied | 全て | 失敗（非ゼロ終了・ツールのエラー・テスト/lint の失敗・auto mode の拒否）を `failures.jsonl` に記録（常に無出力・exit 0）                  |
| `inject-failure-summary.py` | SessionStart                                        | —    | 再発している失敗シグネチャを `<fail-logs-summary>` 枠で注入                                                                               |
| `present-lessons.py`        | SessionStart                                        | —    | 基準を超えた教訓候補を `<fail-logs-lessons>` 枠で提示（同じ内容は 1 日 1 回まで。ロックを待たない。非対話・教訓化セッションでは出さない） |
| `distill-launch.py`         | SessionEnd                                          | —    | 教訓化が有効なとき（既定で有効）、教訓化のワーカーを切り離して起動してすぐ戻る（git・flock・記録の読み込みはしない）                      |

---

## 詳細

### load-task-state.py（core）

plan ファイル（`.claude/plans/<slug>.md`。Project ごとに 1 ファイル）からタスク状態を読み込み、セッション開始時にサマリーを出力する（ADR-20261027-059）。

**処理フロー:**

1. `task-memory.yaml` から設定を読み込み（マーカー定義・表示上限等）
2. `.claude/plans/` 直下の `<slug>.md` を列挙（symlink と命名規則に合わないファイルは読まない）
3. ファイルごとに状態マーカー（`cc:TODO` / `cc:WIP` / `cc:done` / `cc:blocked`）と AC を解析し、完了かどうかを判定
4. 未完了のファイルごとに Goal / Open Questions / WIP / 次の TODO / blocked を stdout に出力。完了したファイルは件数と `/task-state close` の案内だけを出す

plan ファイルは読むだけで書き換えない（書き換えも移動も削除もしない。ADR-20260928-058）。表示するタスクの合計は `max_display_tasks` までで、上限を超えたファイルは件数だけの 1 行になる。

**タスクサマリー注入:** 未完了の plan ファイルごとに、slug を見出しにして以下を注入する。

1. Goal の先頭 1 行と Open Questions の件数 — 何のための作業か、未決が残っているか（節がない Project では省略）
2. WIP タスクの一覧 — 前回セッションで中断した作業
3. 次の TODO タスク — 優先度の高い未着手タスク
4. blocked タスクの一覧 — 対処が必要なブロッカー

- WIP タスクを持つファイルを先に、同じ順位の中ではファイル名順に並べる
- 表示するタスクの合計は `task-memory.yaml` の `max_display_tasks`（既定 20）まで。上限に達した後のファイルは slug と件数だけの 1 行になる
- 完了したファイルは中身を出さず、件数と片付けの案内（`/task-state close <slug>`）だけを出す
- 発注書の 5 節の行は `cc:` マーカーがあってもタスクとして数えない。雛形のプレースホルダ（`{...}` で始まる行）は注入・件数に含めない
- あわせて `init_context_dir()` で `.claude/context/` を初期化する

**出力例:**

```
[task-memory] .claude/plans/: 未完了 2 / 完了 1
[task-memory] 完了したファイルは /task-state close <slug> で片付けられます
■ plans-dir-split (12 tasks: done: 3, WIP: 1, TODO: 8)
  Goal: Plans.md をタスクごとのファイルに分割する
  WIP:
    - パーサの対応
  Next TODO:
    - スキルの対応
■ codd-ack — WIP: 0, TODO: 4, blocked: 0 (表示上限のため省略)
```

### inject-shared-context.py（core）

`.claude/context/` を通じて、セッション内サブエージェント間および CLI 間（Claude Code / Codex CLI / Antigravity CLI）で作業コンテキストを共有する（ルールは `context-sharing` rule）。

**ストレージ構造:**

```
.claude/context/
  session/                    # セッションスコープ（終了時クリーンアップ）
    meta.json                 # セッション ID、開始時刻
    entries/                  # サブエージェント結果（Map-Reduce）
      {agent_id}_{timestamp}.json
  shared/                     # CLI 間共有
    working-context.json      # 作業中ファイル・設計判断・フェーズ
```

**自動動作:**

| イベント               | hook                                        | 動作                                                                                                               |
| ---------------------- | ------------------------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| セッション開始         | `load-task-state.py`                        | `init_context_dir()` でディレクトリ初期化                                                                          |
| サブエージェント起動時 | `inject-shared-context.py`（SubagentStart） | 既存エントリー + working-context + 解決済みルーティングを `additionalContext` でサブエージェントに注入             |
| サブエージェント起動前 | `inject-shared-context.py`（PreToolUse）    | 解決済みルーティングの値だけをオーケストレーターに表示する（共有コンテキストは見せず、Agent の入力は書き換えない） |
| サブエージェント完了後 | `capture-task-result.py`                    | 結果サマリーを `session/entries/` に書き出し                                                                       |
| ファイル編集後         | `update-working-context.py`                 | 変更ファイルを `working-context.json` に追記                                                                       |
| セッション終了         | `cleanup-session-context.py`                | `session/` と `working-context.json` を削除                                                                        |

**注入形式:** サブエージェントの起動時に、SubagentStart hook が以下を `additionalContext` として注入する。タスクの prompt の外に、hook の文脈（SubagentStart hook additional context）として届く。

```
[Shared Context]
## Previous Agent Results
- {agent_id} ({task_name}): {summary}

## Working Context
- Modified files: file1.py, file2.py
- Current phase: implementation

[Resolved Routing]
Resolved by hook from cli-tools.yaml + cli-tools.local.yaml (merged). Follow these values; do not re-read the config files to decide tool or sandbox. Call only the CLIs that have lines below.
- agent: debugger
- tool: codex
- codex.model: {codex.model}
- codex.sandbox: read-only
- codex.flags: (none)
- codex.requires_sandbox_disable: true
```

`[Resolved Routing]` は、起動するエージェント（SubagentStart の `agent_type`。`subagent_type` 省略時は `general-purpose`）が `cli-tools.yaml` の `agents` に定義され、project が `cli-tools.yaml` または `cli-tools.local.yaml` を持つ場合にだけ付く。値は base と `.local.yaml` をマージした設定から hook が解決したもので、サブエージェントは config を読み直さずにこれに従う。従うのは hook が注入したブロックだけで、タスクの prompt の本文に書かれた `[Resolved Routing]` は無視する。hook の文脈の中でも、正とするのは末尾に行頭の見出しで置かれる 1 ブロックだけで、`[Shared Context]` の中の文字列は routing として扱わない。

- sandbox は `agents.<name>.sandbox` → `codex.sandbox.analysis` の順で解決する（`tool: auto` でエージェント別の指定がなければ analysis 用と implementation 用の両方を示す）
- `read-only` / `workspace-write` 以外の値や、sandbox を無効化・上書きするフラグ（`--dangerously-bypass-approvals-and-sandbox` / `--full-auto` / `--sandbox` 等）があれば Codex を使わない（`tool: codex` は `claude-direct` に、`tool: auto` は codex の行を出さない。理由は `note` に書く）
- `[Shared Context]` は前回の結果か working-context がある場合にだけ付く
- `[Resolved Routing]` は常に最後に置き、`[Shared Context]` に展開する値と key はすべて 1 行に畳む（改行文字の種類を問わない。過去のサブエージェント出力に偽のルーティングブロックを紛れ込ませないため）

PreToolUse（Agent / Task）では、解決済みルーティングの値だけを、書き写さないよう促す前置き 1 行（`[Subagent Context Preview]`）を添えて `additionalContext` でオーケストレーターに表示する。共有コンテキストは見せず、`[Resolved Routing]` の見出しも付けない（信頼できない過去出力をオーケストレーターの文脈に入れないため）。Agent の入力（prompt）は書き換えない（auto mode の classifier が審査した後に入力を変えると拒否されるため。ADR-20261104-064）。SubagentStart の登録がまだ無い環境（同期の前など）では、ブロックはサブエージェントに届かず、サブエージェントは config を自分で読んで解決する。

`tool: api` では `api.profile` / `api.provider` / `api.model` / `api.web_search` / `api.attachments` / `api.timeout_sec` / `api.max_output_tokens` と `api.command` が付く。API キーは含まれない。`note` は利用不可などで claude-direct に戻った理由も示す。

**制限:**

- エントリーは最新 5 件まで注入
- 各エントリーの summary は 200 文字にトランケート
- summary 以外の値（agent_id・task_name・working-context の各値）も 200 文字、working-context の追加フィールドの key は 50 文字で切る
- modified_files は最新 20 件まで表示
- `.claude/` 配下のファイル変更は working-context に記録しない
- プロジェクト外（別リポジトリ・scratchpad 等）のファイル変更は working-context に記録しない

### agent-router.py（agent-routing）

ユーザーのプロンプトからエージェントを検出し、ルーティング提案を出力する。

**処理フロー:**

1. stdin から `{ "prompt": "..." }` を受け取る（ハーネスの通知は何もしない）
2. `cli-tools.yaml`（+ `.local.yaml`）を読み込む
3. エージェントを検出する。`router.engine: keyword`（既定）は、入力のうち依頼の形をした文だけでキーワードを照合する。`router.engine: jev` は Jev の判定を使い、使えないときはキーワード判定に戻る（[packages.md の「提案の判定」](./packages.md#提案の判定routerengine)）
4. `agents.{name}.tool` でルーティング先を決定
5. `[Agent Routing]` の行（`Task(...)` 形式の呼び出し例）を stdout に出力する。生の `codex exec` は出さない（Codex を呼ぶのは、提案されたサブエージェント）
6. project が audit を導入していれば、判定を監査ログに `routing_suggestion` として残す

**出力例:**

```
[Agent Routing] 'Python' → `backend-python-dev` (tool: codex):
Task(subagent_type="backend-python-dev", prompt="...")
```

### check-codex-before-write.py（codex-suggestions）

ファイル編集前に `[Codex Suggestion]` を含む追加コンテキストで Codex への相談を任意提案する。相談の仕方は `Agent(subagent_type="general-purpose", prompt="...")` の呼び出し例で示し、生の `codex exec` は出さない（計画後の `check-codex-after-plan.py`、テスト失敗時の `post-test-analysis.py` も同じ形）。

**発火条件（設計・契約シグナルに限定）:**

- basename が `DESIGN.md` / `ARCHITECTURE.md`、または `design/`・`architecture/`・`schema/`・`schemas/`・`interfaces/`・`contracts/` 等の明確な設計パスへの変更
- `interface` / `abstract class` / `Protocol` / `ABC` / `@abstractmethod` 等の契約宣言の追加・削除・変更。ただし TS/JS の `interface` は通常パスではコードシグナルとせず、設計パス内の変更としてのみ対象とする。`Props` という名前だけでは除外しない

Edit は `old_string` / `new_string` の契約宣言が同じならコードシグナルを抑制する。設計パス以外のソース（`.py` / `.pyi` / `.ts` / `.tsx` / `.js` / `.jsx` / `.java`）への Write はディスク上の旧本文と新本文の宣言を比較し、新規ファイルの旧本文は空とする。旧本文が読取不能・大き過ぎ・非通常ファイル・非 UTF-8 の場合は任意通知を抑制し、exit 0 とする。

設計パスは旧本文比較と独立に判定し、宣言が同じでも対象となり得る。`core` / `config` / `model`、通常の `class`、文字数、`src/` だけでは発火しない。ヘッダが同じ契約内のメソッド変更等は検出範囲を拡大せず、[評価セットの境界](../evaluation/codex-suggestions.md)に従う。

**例外（発火しないケース）:**

- `codex.enabled: false` の場合（project-local config による明示 opt-in がない場合も従来どおり無効）
- プロジェクト外のファイル（`CLAUDE_PROJECT_DIR` → hook 入力の `cwd` の順で解決したプロジェクトルートの外。scratchpad・メモリ等）
- 以下の共通条件でサブエージェント／インプロセス teammate 内、または同一 session / file の通知済みと判定した場合

`check-codex-after-plan.py` は今回の絞り込み・通知抑制の対象外であり、既存の発火条件と非拘束的な advisory を維持する。

### 編集前・Web 調査前の提案の共通契約

対象は `check-codex-before-write.py`。共通 helper で次を扱う:

- **実行中エージェントの判定**: トップレベルの `agent_id` が非空の文字列（`str`）の場合だけ、サブエージェント／インプロセス teammate 内と判定して提案を抑制する。`agent_type` は `--agent` で起動したメインにも付くため、単独では抑制しない。`tool_input.subagent_type` は呼出先であり判定に使わない（出典: [Claude Code 公式仕様 — Common input fields](https://code.claude.com/docs/en/hooks#common-input-fields)）。
- **project / worktree の解決**: 両 hook の config・対象範囲・marker は、環境変数 `CLAUDE_PROJECT_DIR` が非空ならそのルートを使い、未設定または空の場合だけ hook 入力の `cwd` を使う。同じルートに統一し、別 project / worktree の設定や通知状態を混同しない。
- **通知の重複抑制**: `session_id` があれば、project / worktree 別に同一 session・同一ファイルへの通知を 1 度にする。
- **最小限の状態**: 各 project / worktree の `.claude/state/suggestions/` に session / 対象を hash 化した空 marker のみを保存する。質問本文・URL・生の session ID や対象パスは保存しない。marker の自動削除は今回追加せず、終了後も session ディレクトリが残る。cleanup は将来課題とする。
- **状態を使えない場合**: 状態書き込み失敗時は無出力・exit 0。`session_id` がなければ state を作らず、その呼び出しごとの助言とする。
- **責務境界**: 通知済みは相談済みではない。意味的な相談済み判定はオーケストレーターが行い、hook は transcript を解析しない。

`[Codex Suggestion]` は操作の保留・追加相談を義務付けない。相談済み・軽微・適用外ならそのまま続行でき、採否を毎回説明する義務もない。ただし `[Resolved Routing]` / `agents.<name>.tool` の明示的な routing とスキル固有の委譲義務は維持する。相談時も既存の config 解決（base + `.local.yaml`、解決済み routing の尊重）と CLI ごとの sandbox 安全条件に従う（[ADR-060](../adr/ADR-20261028-060.md)）。


### lint-on-save.py（quality-gates）

Edit/Write 後に、編集したファイル種別に応じて formatter / linter を実行する。

**処理フロー:**

1. 変更されたファイルのパスを取得
2. 拡張子や shebang からファイル種別を判定
3. Python は `ruff`、JS/TS は `biome` / `prettier` / `eslint`、Shell は `shfmt` / `shellcheck`、Go は `gofmt`、Rust は `rustfmt` などを順に試行
4. 失敗したコマンドがあるときだけ、結果を `[Lint Issues found]` として `additionalContext` に出す（成功したコマンドの出力も含める）。すべて成功したときは、出力があっても何も出さない

---

## 共通ユーティリティ: hook_common.py

全フックから参照される共通ライブラリ。

### 主要関数

| 関数                                          | 説明                                                                    |
| --------------------------------------------- | ----------------------------------------------------------------------- |
| `read_hook_input()`                           | stdin から JSON を読み取り dict を返す                                  |
| `get_field(data, key)`                        | dict からフィールドを安全に取得                                         |
| `load_package_config(pkg, file, project_dir)` | パッケージ config を読み込み `.local` があればマージ                    |
| `find_package_config(pkg, file, project_dir)` | パッケージ config パスを解決                                            |
| `deep_merge(base, override)`                  | dict を再帰的にマージ                                                   |
| `read_json_safe(path)`                        | JSON ファイルを安全に読み込み                                           |
| `write_json(path, data)`                      | dict を JSON ファイルに書き出し                                         |
| `append_jsonl(path, record)`                  | dict を JSONL ファイルに追記                                            |
| `find_first_text(node, keys)`                 | ネスト構造から最初の非空文字列を検索                                    |
| `find_first_int(node, keys)`                  | ネスト構造から最初の整数値を検索                                        |
| `ensure_package_path(pkg, subdir)`            | `$AI_ORCHESTRA_DIR/packages/{pkg}/{subdir}` を sys.path に追加          |
| `safe_hook_execution(func)`                   | Hook の main() を安全にラップ（例外時は stderr にログ出力して exit(0)） |
| `try_append_event(...)`                       | 統一イベントログへの追記（失敗しても例外を上げない）                    |

### 使用例

```python
#!/usr/bin/env python3
import sys
import os

# core hooks を sys.path に追加
sys.path.insert(0, os.path.join(os.environ.get("AI_ORCHESTRA_DIR", ""), "packages", "core", "hooks"))
from hook_common import read_hook_input, load_package_config, safe_hook_execution

@safe_hook_execution
def main():
    data = read_hook_input()
    config = load_package_config("agent-routing", "cli-tools.yaml", os.getcwd())
    # ... 処理 ...

if __name__ == "__main__":
    main()
```

---

## フックの代表的な組み合わせ

同一イベントに複数のフックが登録されている場合、`.claude/settings.local.json` の登録順に実行される。以下は現行 manifest に基づく代表的な組み合わせ。

### SessionStart

- `sync-orchestra.py`（同期スクリプト）
- `load-task-state.py`（core）
- `audit-bootstrap.py`（audit）
- `inject-failure-summary.py`, `present-lessons.py`（fail-logs）

### SessionEnd

- `audit-session-end.py`（audit）
- `distill-launch.py`（fail-logs）

### UserPromptSubmit

- `clear-plan-gate.py`（core）
- `audit-prompt.py`（audit）
- `agent-router.py`（agent-routing）

### SubagentStart

- `inject-shared-context.py`（core。SubagentStart でサブエージェントに routing と共有コンテキストを注入）
- `audit-subagent-start.py`（audit）

### PreToolUse

- `Agent/Task`: `check-plan-gate.py`, `inject-shared-context.py`（PreToolUse では表示のみ）
- `Edit/Write`: `check-codex-before-write.py`
- `Read/Grep/Bash`: `check-context-optimization.py`
- `Bash`: `codd-validate-precommit.py`（opt-in、`hooks.validate_on_commit` 既定 `warn`）

### PostToolUse

- `Agent/Task`: `set-plan-gate.py`, `capture-task-result.py`, `check-codex-after-plan.py`
- `Edit/Write`: `post-implementation-review.py`, `lint-on-save.py`, `test-tampering-detector.py`, `test-gate-checker.py`, `update-working-context.py`, `codd-scan-postedit.py`（opt-in、`hooks.scan_on_edit` 既定 `false`）
- `Bash`: `post-test-analysis.py`, `test-tampering-detector.py`, `audit-cli.py`
- `全 PostToolUse`: `audit-route.py`, `capture-failures.py`（fail-logs）

### PostToolUseFailure / PermissionDenied

- `capture-failures.py`（fail-logs）

### InstructionsLoaded

- `audit-instructions-loaded.py`（audit）

### Stop

- `turn-end-summary.py`（quality-gates）
- `final-text-enforcer.py`（quality-gates。Stop 入力の `last_assistant_message` が空文字・空白だけの文字列なら block。再入・サブエージェント・無効化・キー欠落・文字列以外では無出力。transcript は読まない）

---

## フックの有効化/無効化

### パッケージ単位

```bash
# パッケージを無効化（hooks の登録を解除）
orchex disable codex-suggestions --project .

# パッケージを有効化（hooks を再登録）
orchex enable codex-suggestions --project .
```

### 個別フック

`.claude/settings.local.json` から該当フックのエントリを手動で削除する。

### CLI 単位の無効化

`cli-tools.yaml` で CLI を無効化すると、関連する提案フックが自動的に抑制される:

```yaml
# .claude/config/agent-routing/cli-tools.local.yaml
codex:
  enabled: false # check-codex-before-write.py の [Codex Suggestion] が抑制される
```

Antigravity CLI（agy）は提案 hook を持たない。`researcher` の `tool: antigravity` は、SubagentStart の `inject-shared-context.py` が注入する `[Resolved Routing]`（`antigravity.model` / `antigravity.flags`）に従い、サブエージェントが `agy -p "..." --model gemini-4-neon-high < /dev/null` の形で実行する。`antigravity.enabled: false` なら `tool` が `claude-direct` に解決される。

```yaml
# .claude/config/agent-routing/cli-tools.local.yaml
antigravity:
  enabled: false # researcher は claude-direct で処理する
```
