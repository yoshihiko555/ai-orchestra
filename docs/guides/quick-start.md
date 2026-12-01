---
codd:
  node_id: "design:quick-start"
  kind: design
  status: active
  depends_on:
    - id: "design:architecture"
      relation: references
  owner: ai-orchestra
---

# クイックスタートガイド

**更新日**: 2026-04-09
AI Orchestra を初めて使うユーザー向けのセットアップ手順。

---

## 前提条件

| ツール | 必須 | 備考 |
|--------|------|------|
| Python 3.12+ | 必須 | `orchex` CLI の実行に必要 |
| Claude Code | 必須 | オーケストレーター本体 |
| Codex CLI | 任意 | 深い推論（設計判断・デバッグ）に使用。未インストールでも動作する |
| Antigravity CLI (agy) | 任意 | リサーチ（researcher）に使用。未インストールでも動作する |

Codex / Antigravity CLI が未インストールの場合、該当エージェントは自動的に Claude Code 自身（`claude-direct`）にフォールバックする。

---

## 1. インストール

```bash
# uv（推奨）
uv tool install orchex

# pip
pip install orchex

# pipx
pipx install orchex
```

インストール確認:

```bash
orchex --version
```

---

## 2. プロジェクトへのセットアップ

### プリセットで一括セットアップ（推奨）

```bash
# チームメンバー向け: 最低限のパッケージ（core, agent-routing, quality-gates）
orchex setup essential --project /path/to/project

# 全パッケージを一括インストール
orchex setup all --project /path/to/project

# 事前確認（dry-run）
orchex setup essential --project /path/to/project --dry-run
```

### 個別インストール

```bash
orchex install core --project /path/to/project
orchex install agent-routing --project /path/to/project
```

### セットアップ完了の確認

```bash
# 導入状況を確認
orchex status --project /path/to/project
```

以下が揃っていればセットアップ完了:

- `~/.claude/settings.json` に `env.AI_ORCHESTRA_DIR` が設定されている
- `.claude/settings.local.json` に AI Orchestra の hooks が登録されている
- `.claude/orchestra.json` が存在し、インストール済みパッケージが記録されている

次回 Claude Code を起動すると、SessionStart hook が走り `.claude/` 配下へ自動同期される。

---

## 3. 基本的な使い方

### エージェントの呼び出し

Claude Code の会話中に、タスクの種類に応じたキーワードを依頼の文（「〜して」「〜してください」等）で使うと、`agent-router` hook が自動的にエージェントを提案する。報告や過去の作業の説明（「〜しました」）には提案しない。

```
「この機能をタスク分解して」       → planner が提案される
「脆弱性を確認して」               → security-reviewer が提案される
「Python で API を実装して」       → backend-python-dev が提案される
「このライブラリについて調べて」   → researcher（Antigravity）が提案される
```

手動でエージェントを指定することもできる:

```
Task(subagent_type="planner", prompt="ユーザー認証機能のタスクを分解して")
Task(subagent_type="architect", prompt="マイクロサービス構成を設計して")
```

### スキルの実行

```bash
/review              # スマート選定レビュー（変更内容に応じて 2-3 名を自動選定）
/review all          # 全 7 レビュアー並列実行
/review code         # コードレビューのみ
/tdd                 # テスト駆動開発ワークフロー
/order               # 対話の結論を発注書（plan ファイル `.claude/plans/<slug>.md` / Issue）に書き出す（git-workflow パッケージ）
```

### レビュー

変更を加えた後、レビュースキルでチェックできる:

```
/review              # 変更内容に応じてレビュアーを自動選定
/review impl         # 実装系（code + security + performance + adversarial）
/review design       # 設計系（spec + architecture）
/release-readiness   # マージ前の最終チェック
```

---

## 4. 設定のカスタマイズ

AI Orchestra の設定はレイヤード構成で管理されている。ベース設定を `.local` ファイルで上書きできる。

### Codex / Antigravity のモデルを変更

```yaml
# .claude/config/agent-routing/cli-tools.local.yaml
codex:
  model: o3-pro
antigravity:
  model: gemini-4-neon-medium
```

### Codex / Antigravity を無効化

CLI が未インストールの環境や、`agy` を使わないプロジェクトでは、明示的に無効化できる:

```yaml
# .claude/config/agent-routing/cli-tools.local.yaml
codex:
  enabled: false
antigravity:
  enabled: false
```

### 特定エージェントのルーティングを変更

```yaml
# .claude/config/agent-routing/cli-tools.local.yaml
agents:
  researcher:
    tool: claude-direct    # Antigravity の代わりに Claude で処理
  debugger:
    tool: claude-direct    # Codex の代わりに Claude で処理
```

### エージェント提案を Jev で判定する（任意）

API キー（環境変数 `TYPESAFE_API_KEY` か `~/.config/typesafe/api-key`）を置いて、次のように書くと、提案を TypeSafe の Jev で判定する。入力は既知の秘密情報・URL・メールアドレス等を伏せてから送るが、それ以外の本文はそのまま TypeSafe に送られる。使えないときはキーワード判定に戻る。送る内容・費用・遅れは [packages.md の「提案の判定」](../reference/packages.md#提案の判定routerengine) を参照。

```yaml
# .claude/config/agent-routing/cli-tools.local.yaml
router:
  engine: jev
```

### サブエージェントのデフォルトモデルを変更

```yaml
# .claude/config/agent-routing/cli-tools.local.yaml
subagent:
  default_model: opus      # 全エージェントを opus にする
```

---

## 5. トラブルシューティング

### SessionStart hook が動かない

```bash
# orchestra.json の存在を確認
cat .claude/orchestra.json

# settings.local.json に hook が登録されているか確認
cat .claude/settings.local.json | grep sync-orchestra
```

### Codex / Antigravity CLI がエラーになる

1. CLI が正しくインストールされているか確認: `codex --version` / `agy --version`
2. `.local.yaml` で無効化して Claude にフォールバック:

```yaml
# .claude/config/agent-routing/cli-tools.local.yaml
codex:
  enabled: false
```

### パッケージの同期が反映されない

Claude Code を再起動して SessionStart hook を再実行する。パッケージ再導入も兼ねて再同期したい場合は、必要な `orchex install <package> --project .` か `orchex setup <preset> --project .` を再実行する。

### orchex コマンドが見つからない

```bash
# パスを確認
which orchex

# uv の場合、ツールパスが通っているか確認
uv tool list
```

---

## 次のステップ

- [パッケージリファレンス](../reference/packages.md) — 各パッケージの詳細
- [設定リファレンス](../reference/configuration.md) — 全設定オプションの解説
- [Facet システム](facet-system.md) — スキル・ルールの自動生成の仕組み
- [Hook リファレンス](../reference/hooks.md) — 各フックの動作と設定
