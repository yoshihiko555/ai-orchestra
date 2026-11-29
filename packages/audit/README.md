# audit パッケージ

AI Orchestra の統合イベントログ・監査基盤。Claude Code セッション中のルーティング、CLI 呼び出し、サブエージェント実行を JSONL 形式で記録し、ダッシュボードや KPI レポートで可視化します。

## 概要

- セッション単位でイベントを `.claude/logs/audit/` に蓄積
- フックが自動でイベントを記録（設定不要）
- テキスト・HTML のダッシュボードでセッションを横断分析
- KPI スコアカードで品質傾向を把握

## クイックスタート

```bash
# 利用可能なスクリプトの確認
orchex scripts --package audit

# テキストダッシュボード（ターミナル表示）
orchex run audit dashboard

# HTML ダッシュボード（.claude/YYYYMMDD-dashboard.html に自動保存）
orchex run audit dashboard-html

# ログビューア（最新イベントを表示）
orchex run audit log-viewer

# KPI レポート
orchex run audit kpi-report
```

## スクリプト詳細

### dashboard — テキストダッシュボード

ターミナル上でセッション統計をテキスト形式で表示します。

```bash
orchex run audit dashboard
```

### dashboard-html — HTML ダッシュボード

Chart.js グラフ付きの HTML レポートを生成します。デフォルトでは `.claude/YYYYMMDD-dashboard.html` に自動保存されます。

```bash
# 自動保存（.claude/YYYYMMDD-dashboard.html）
orchex run audit dashboard-html

# 特定セッションのみ表示
orchex run audit dashboard-html -- --session <SESSION_ID>

# 保存先を指定
orchex run audit dashboard-html -- -o custom-path.html

# 標準出力に出力（パイプ利用時）
orchex run audit dashboard-html -- -o -
```

| オプション       | 説明                                |
| ---------------- | ----------------------------------- |
| `--session <ID>` | 表示対象のセッション ID を絞り込む  |
| `-o <PATH>`      | 出力先ファイルパス（`-` で stdout） |

### log-viewer — 監査ログビューア

イベントの検索・フィルタリング・トレース追跡を行います。

```bash
# 最新ログを表示
orchex run audit log-viewer

# セッション絞り込み
orchex run audit log-viewer -- --session <SESSION_ID>

# イベント種別で絞り込み
orchex run audit log-viewer -- --type <EVENT_TYPE>

# トレース ID で追跡
orchex run audit log-viewer -- --trace <TRACE_ID>

# 表示件数を指定（デフォルト: 100）
orchex run audit log-viewer -- --limit 50

# JSONL 生ログ形式で出力
orchex run audit log-viewer -- --raw
```

| オプション       | 説明                                              |
| ---------------- | ------------------------------------------------- |
| `--session <ID>` | セッション ID でフィルタ                          |
| `--type <TYPE>`  | イベント種別でフィルタ（例: `route`, `cli_call`） |
| `--trace <ID>`   | トレース ID でイベント連鎖を追跡                  |
| `--limit <N>`    | 表示件数の上限（デフォルト: 100）                 |
| `--raw`          | JSONL 形式のまま出力                              |

### kpi-report — KPI スコアカードレポート

ルーティング精度・品質ゲート通過率などの KPI を集計します。

```bash
# 全期間（デフォルト）
orchex run audit kpi-report

# 集計期間を指定（日数）
orchex run audit kpi-report -- --days 7

# ファイルに保存
orchex run audit kpi-report -- --output report.txt
```

| オプション        | 説明                               |
| ----------------- | ---------------------------------- |
| `--days <N>`      | 集計対象の日数（未指定時は全期間） |
| `--output <PATH>` | レポートの保存先ファイルパス       |

### analyze-cli-usage — CLI 利用パターン分析

Codex CLI の呼び出し頻度・パターンを分析します。

```bash
# 全期間（デフォルト）
orchex run audit analyze-cli-usage

# 集計期間を指定
orchex run audit analyze-cli-usage -- --days 30
```

| オプション   | 説明                               |
| ------------ | ---------------------------------- |
| `--days <N>` | 集計対象の日数（未指定時は全期間） |

## フック一覧

パッケージインストール後、以下のフックが自動で有効になります。

| フック                         | タイミング          | 記録内容                                            |
| ------------------------------ | ------------------- | --------------------------------------------------- |
| `audit-bootstrap.py`           | SessionStart        | セッション開始・メタ情報（セッション ID、開始時刻） |
| `audit-session-end.py`         | SessionEnd          | セッション終了・サマリー統計                        |
| `audit-prompt.py`              | UserPromptSubmit    | ユーザープロンプトの受信イベント                    |
| `audit-route.py`               | PostToolUse         | 実ルートの照合結果（`route_decision`）              |
| `audit-cli.py`                 | PostToolUse（Bash） | CLI ツール（Codex）の呼び出し記録            |
| `audit-subagent-start.py`      | SubagentStart       | サブエージェントの起動                              |
| `audit-subagent-end.py`        | SubagentStop        | サブエージェントの終了・結果                        |
| `audit-instructions-loaded.py` | InstructionsLoaded  | 指示書の読み込み完了                                |

ログは `.claude/logs/audit/` 配下に JSONL 形式で保存されます。`quality_gate` イベント自体は `quality-gates` パッケージの `post-test-analysis.py` から記録されます。

- `routing_suggestion` イベントは agent-routing の `agent-router.py` が記録する、エージェント提案の判定（engine・status・提案したエージェント・Jev の確率・キーワード判定ならどう提案したか・latency_ms 等）。入力の本文は含まない。project が audit を導入していないとき、`route_audit.enabled: false` のときは記録しない
- `impl_routing` イベントは agent-routing の `impl-routing-guard.py` が記録する、実装の振り分けの判定（`decision`（`allow` / `deny` / `bash_write`）・`tool`・`agent`・`source`・`lines`・`cumulative`・`limit`・`ext`・プロジェクトからの相対パス）。ファイルの本文・編集内容・Bash のコマンド文字列は含まない。記録の条件は `routing_suggestion` と同じ（ADR-20261129-072）
- `prompt` イベントの `input_kind` は `human`（人の入力）/ `slash`（`/name` で始まる入力）/ `harness`（タスク完了通知やサブエージェントのハンドバックなど、ハーネスが流した入力）のいずれか。`harness` では本文から期待ルートを予測せず、同じセッションの直前のターンの値を引き継ぐ
- `subagent_start` の `ctx.skill` には、そのターンで起動中のスキル（`/name` の入力か Skill ツールの実行）が入る
- SubagentStart を伴わない Claude Code の内部エージェント（prompt suggestion 等）の終了は `subagent_end` として記録しない

## 設定

設定ファイルは `.claude/config/audit/` に配置されます。

### audit-flags.json — 機能フラグ

| フラグ                              | デフォルト | 説明                            |
| ----------------------------------- | ---------- | ------------------------------- |
| `route_audit.enabled`               | `true`     | ルーティング記録の有効/無効     |
| `route_audit.max_excerpt_chars`     | `160`      | プロンプト抜粋の最大文字数      |
| `kpi_scorecard.enabled`             | `true`     | KPI スコアカード集計の有効/無効 |
| `kpi_scorecard.default_period_days` | `7`        | KPI 集計のデフォルト期間（日）  |

`quality_gate` / `context_optimization` / `evaluation_set_check` の機能フラグと `paths.state_dir` は、Issue #153 で `quality-gates` パッケージが所有する `.claude/config/quality-gates/quality-gates.json` へ移りました（`audit` のコードはこれらを読みません）。プロジェクト固有の上書きは `.claude/config/quality-gates/quality-gates.local.json` で行います。既存プロジェクトの `.claude/config/audit/audit-flags.local.json` に残るこれらのキーは読まれない（SessionStart 時に移行案内が出る。詳細・優先順位は `packages/quality-gates/README.md` を参照）。

opt-out 例（`block_on_failed_test` を解除する場合）は `packages/quality-gates/README.md`「設定キー」節を参照してください。

### delegation-policy.json — ルーティングポリシー

キーワードベースのエージェントルーティングルールを定義します。`default_route` でフォールバック先を指定し、`rules` でキーワード→エージェントのマッピングを追加できます。
