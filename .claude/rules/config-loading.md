# Config Loading Rule

**設定ファイルはレイヤード構成。ローカル上書きファイルがあればそちらを優先する。**

## 読み込み手順

CLI ツールの設定値（モデル名・フラグ等）を参照する際は、以下の順序で読み込む:

1. `.claude/config/{package_name}/{name}.yaml` または `.json` — ベース設定（ai-orchestra から自動同期）
2. `.claude/config/{package_name}/{name}.local.yaml` または `.local.json` — プロジェクト固有の上書き（存在する場合のみ。手動作成）

**ローカルファイルに定義されたキーはベースを上書きする。** 未定義のキーはベースの値がそのまま使われる。

例: ベースの `codex.model` を `.local.yaml` の `codex: {model: o3-pro}` が上書きしても、`codex.sandbox.analysis` などの未定義のキーはベースの値を継続使用する。

## 対象ファイル

| ファイル                 | パッケージ    | 用途                                                                                        |
| ------------------------ | ------------- | ------------------------------------------------------------------------------------------- |
| `cli-tools.yaml`         | agent-routing | CLI ツールのモデル名・サンドボックス・フラグ                                                |
| `delegation-policy.json` | audit         | キーワードベースのルーティング設定                                                          |
| `audit-flags.json`       | audit         | 機能フラグ（route_audit, kpi_scorecard 等）                                                 |
| `quality-gates.json`     | quality-gates | 機能フラグ（quality_gate, context_optimization, evaluation_set_check 等）・状態ディレクトリ |

YAML と JSON の両方をサポートする。ファイル形式はパッケージごとに異なる場合がある。

## 同期の仕組み

- ベースファイルは `sync-orchestra.py` により SessionStart 時に ai-orchestra から自動同期される
- `*.local.json`（および `*.local.yaml`）は同期・削除の対象外（プロジェクトに残り続ける）
- ai-orchestra 側で新しいキーが追加された場合、ベースファイル経由で全プロジェクトに反映される

## 重要

- 設定を参照する際は **必ず両ファイルを確認** してからコマンドを構築すること
- `.local.yaml` または `.local.json` が存在しない場合はベースのみを使用する（エラーにしない）
