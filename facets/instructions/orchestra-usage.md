# AI Orchestra 使用ガイド

オーケストレーションシステムの使い方。

> **Note**: CLI の利用可否・モデル名・オプションは `.claude/config/agent-routing/cli-tools.yaml`（と `.local.yaml`。読み込み順は `config-loading` ルール）で一元管理する。

## 言語

外部 CLI（Codex / Antigravity）への質問と回答は英語、ユーザーへの報告は日本語で行う。

## 実行先の決め方

`agents.<name>.tool` の値で実行先が決まる。実行手順（呼び出し方・sandbox・リトライ）は各スキルに従う。

| `agents.<name>.tool` | 動作                                                                                                    |
| -------------------- | ------------------------------------------------------------------------------------------------------- |
| `codex`              | Codex CLI を使用（`codex-system` スキル）                                                               |
| `antigravity`        | Antigravity CLI（`agy`）を使用（`antigravity-system` スキル。旧値 `gemini` は読み替えず claude-direct） |
| `api`                | `api_profile` のプロファイルで `orchex llm` を呼ぶ（`api-system` スキル）。利用不可時は claude-direct   |
| `claude-direct`      | 外部 CLI を呼ばず Claude で処理                                                                         |
| `auto`               | タスク種別に応じて選択（深い推論 → Codex、調査 → Antigravity、単純作業 → Claude）                       |

- hook が注入した `[Resolved Routing]` があれば、それに従う（config を読み直して判断を変えない）
- 大きな出力が予想される CLI 呼び出しや複数の独立した分析は、サブエージェント経由で実行する
- 開発全体の進め方（対話で決める → `/order` で発注書 → 実行エンジン → PR）は `development-workflow` ルールに従う

## 実装の担当

- コードの実装は担当の実装エージェント（`backend-python-dev`・`frontend-dev`・`tester` など）が行い、メインは振り分けと結果の確認を行う（ADR-20261129-072）
- 担当は `cli-tools.yaml` の `implementation_routing`（拡張子の既定表と、プロジェクトのパスの上書き）で決まる。メインがコードを人の入力 1 回あたり `max_direct_lines`（既定 10 行）を超えて書こうとすると、PreToolUse hook が拒否して担当を示す。示された担当に Agent で渡す
- 拒否を Bash（リダイレクト・`sed -i`・heredoc など）での書き込みで迂回しない
- 計画やスキルで担当を前もって決めるときは、`"${AI_ORCHESTRA_PYTHON:-python3}" "$AI_ORCHESTRA_DIR/packages/agent-routing/scripts/resolve_impl_agent.py" --project "$PWD" <ファイル>...` を使う。hook と同じ関数で解き、ファイルごとに `path<TAB>agent<TAB>source<TAB>test` を出す（4 列目はテストのファイルなら `test`）
- TypeScript のバックエンド（`backend-ts-dev`）は既定の表に入っていない（`.ts`・`.js` は general-purpose）。使うプロジェクトは `.local.yaml` の `implementation_routing.paths` で選ぶ
- サブエージェントの中の編集は止めない。メインそのものが実装役になるヘッドレスの実行（loop-harness の LP-2 の Maker など）は、環境変数 `ORCHEX_IMPL_ROUTING=off` で止める。プロジェクトで止めるときは `.local.yaml` の `implementation_routing.enabled: false`
