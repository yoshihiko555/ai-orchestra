---
name: antigravity-system
description:
  'Use Antigravity CLI (`agy -p`, headless, unmodified) for research and
  large codebase comprehension,

  with config-driven routing. Resolve behavior from the hook-injected `[Resolved Routing]`

  or `.claude/config/agent-routing/cli-tools.yaml` (`antigravity.enabled`, `agents.<name>.tool`,
  model/flags).

  Antigravity excels at: Google Search grounding and repository-wide understanding.

  Explicit triggers: "research", "investigate", "agy", "antigravity", "understand
  codebase".

  '
metadata:
  short-description: Claude Code ↔ Antigravity CLI collaboration (research)
---

# CLI Language Policy

**外部 CLI（Codex CLI / Antigravity CLI）と連携するスキルで守るべき共通ルール。**

## 言語プロトコル

| 対象                           | 言語       |
| ------------------------------ | ---------- |
| Codex / Antigravity への質問   | **英語**   |
| Codex / Antigravity からの回答 | **英語**   |
| ユーザーへの報告               | **日本語** |

## Config-Driven ルーティング

CLI ツールの利用可否と設定は `cli-tools.yaml` で一元管理する。

### 読み込み手順

1. `.claude/config/agent-routing/cli-tools.yaml` を読み込む
2. `.claude/config/agent-routing/cli-tools.local.yaml` があれば上書きを適用する
3. Codex は `codex.enabled` を確認する（`false` なら `claude-direct` にフォールバック）。API はプロファイルの provider の有効化・キー・SDK の利用可否を共通解決し、利用不可なら `claude-direct` に戻す
4. `agents.{name}.tool` で実行先を決定する

### ルーティング規則

| `agents.{name}.tool` | 動作                                                                                                         |
| -------------------- | ------------------------------------------------------------------------------------------------------------ |
| `codex`              | Codex CLI を使用                                                                                             |
| `antigravity`        | Antigravity CLI（`agy`）を使用（旧値 `gemini` は読み替えず claude-direct）                                   |
| `claude-direct`      | 外部 CLI を呼ばず Claude で処理                                                                              |
| `auto`               | タスク種別に応じて選択（深い推論 → Codex、調査 → Antigravity、単純作業 → Claude）                            |
| `api`                | `api_profile` のプロファイルで `orchex llm` を呼ぶ。利用不可時は claude-direct（手順は api-delegation 参照） |

## サンドボックス実行

Antigravity CLI（`agy`）は sandbox 内で直接実行する（stdin は `< /dev/null` で封じる）。
Codex CLI は sandbox 内で動作しないため、base + `.local.yaml` マージ後の実効値で
`codex.requires_sandbox_disable` が `true`（既定値）の場合に限り、呼び出し側で sandbox を
無効化して実行する。`false` に上書きされた環境では sandbox 内で実行する
（安全条件の詳細は `codex-delegation.md` 参照）。
エラー時は `claude-direct` にフォールバックする。

---

# Antigravity System — Research Specialist

**Antigravity CLI (`agy`) is your research specialist.** 改変していない `agy -p` をサブエージェントから呼ぶ形に限って使う。

> **詳細ルール**: `.claude/rules/antigravity-delegation.md`（規約上の禁止事項・待機・空の回答の扱いを含む）

## Context Management

**サブエージェント経由を推奨。** Antigravity 出力は大きくなりがちなため。

| 状況                 | 方法                         |
| -------------------- | ---------------------------- |
| コードベース分析     | サブエージェント経由（推奨） |
| ライブラリ調査       | サブエージェント経由（推奨） |
| 短い質問 (1-2文回答) | 直接呼び出しOK               |

## Tool Selection (Config-Aware)

**固定マッピングではなく、hook が注入した `[Resolved Routing]`（なければ `cli-tools.yaml` の解決結果）を優先する。**

| ケース                             | 推奨                                           |
| ---------------------------------- | ---------------------------------------------- |
| 外部調査、最新ドキュメント         | Antigravity 候補                               |
| 設計判断、デバッグ、実装           | `agents.<target>.tool` で解決                  |
| `tool: auto` の場合                | 深い推論は Codex 候補、調査は Antigravity 候補 |
| `tool: claude-direct` に戻っている | agy を呼ばず Claude 自身で処理                 |

## When to Consult

| Situation             | Trigger Examples                                  |
| --------------------- | ------------------------------------------------- |
| **Research**          | 「調べて」「リサーチ」 / "Research" "Investigate" |
| **Library docs**      | 「ライブラリ」「ドキュメント」 / "Library" "Docs" |
| **Codebase analysis** | 「コードベース全体」 / "Entire codebase"          |

## When NOT to Consult

- 解決結果が `tool: antigravity` でない場合（`antigravity.enabled: false` や利用不可、model・flags が許可されず hook が外した場合で `claude-direct` に戻ったときを含む）
- 実装作業で `tool: codex` / `tool: claude-direct` が指定されている場合
- 単純なファイル操作（直接処理で十分）
- テスト・lint 実行のみの作業
- スクリプトやバッチの LLM 判定（規約で禁止。`orchex llm` を使う）

## How to Consult

### Recommended: Subagent Pattern

**Use Task tool with `subagent_type='general-purpose'` to preserve main context.**

```
Task tool parameters:
- subagent_type: "general-purpose"
- run_in_background: true (optional, for parallel work)
- prompt: |
    Research: {topic}

    hook が注入した [Resolved Routing] があればそれに従う（config を読み直さない）。
    sandbox 内で agy を実行する。エラー・空の回答時は claude-direct にフォールバック。

    依頼文は一時ファイルに書き、"$(cat '<dir>/prompt.txt')" で渡す（信頼できない文字列を
    シェル文字列へ直接埋め込まない）。stdin は < /dev/null で封じる:

    agy -p "$(cat '<dir>/prompt.txt')" --model <antigravity.model> --print-timeout 30m < /dev/null

    prompt.txt には「IMPORTANT: Do not ask any clarifying questions. Provide your best answer
    based on the available information.」を含める。
    リポジトリを読ませる場合は依頼文に「組み込みの道具（grep_search / find_by_name / list_dir / view_file）だけを
    使い、run_command を使わない」と書く（headless では端末コマンドが自動拒否され、空の回答のまま exit 0 になる）。

    実行と待機: .claude/rules/antigravity-delegation.md の「長時間実行と待機」の手順に従う
    （出力はファイルに受ける）。Bash がバックグラウンドへ移しても失敗ではない。完了を待って出力を読み、
    agy の結果を判定するまで報告を返さない。回答が空なら exit 0 でも失敗。
    リトライ: エラー終了・空の回答・質問検出時は antigravity-delegation.md のリトライプロトコルに従う。
    資格情報を読まない。--dangerously-skip-permissions を使わない。

    Save full output to: .claude/docs/research/{topic}.md
    Return a concise summary.
```

### Direct Call (Short Questions Only)

For quick questions expecting brief answers, with a fixed prompt that contains no untrusted text:

```bash
agy -p "Brief question

IMPORTANT: Do not ask any clarifying questions." --model <antigravity.model> --print-timeout 30m < /dev/null 2>/dev/null
```

### CLI Options Reference

> **Note**: `< /dev/null` は必須（agy 1.5.13 は stdin がパイプのとき EOF まで待つ）。詳細は `antigravity-delegation.md` の「Non-Interactive 実行」参照。
> 調査は 10〜20 分かかることがある。Bash がバックグラウンドへ移した場合の待ち方は同ルールの「長時間実行と待機」参照。

```bash
# Codebase analysis（組み込みの道具だけを指示する）
agy -p "{question}

Use only the built-in tools (grep_search, find_by_name, list_dir, view_file). Do not use run_command.
IMPORTANT: Do not ask any clarifying questions." --model <antigravity.model> --add-dir . --print-timeout 30m < /dev/null 2>/dev/null
```

- `antigravity.model` が `antigravity.model_allowlist` に含まれず `[Resolved Routing]` に `WARN:` の行があるときは `[WARN]` を出力してから実行する（agy 1.5 は無効なモデル名を exit 1 で止める）。`(CLI default)` なら `--model` を省略する
- モデルは接尾辞付きの名前（例: `gemini-4-neon-high`）で指定し、`--effort` は併用しない（exit 1）
- `--mode plan` と `--disable-slash-commands` は併用しない（plan が効かない）
- `--print-timeout` 超過は exit 3（部分出力）。リトライしない

### Workflow (Subagent)

1. **Spawn subagent** with Antigravity research prompt
2. **Continue your work** → Subagent runs in parallel
3. **Receive summary** → Subagent returns key findings
4. **Full output saved** → `.claude/docs/research/{topic}.md`

## Output Location

Save Antigravity research results to:

```
.claude/docs/research/{topic}.md
```

This allows Claude and Codex to reference the research later.

## Task Templates

以下はプロンプトの例。調査は 10〜20 分かかることがあるため、実行は `--print-timeout 30m` を付けて出力をファイルに受け、
`antigravity-delegation.md` の「長時間実行と待機」に従う。リポジトリを読ませる依頼には、組み込みの道具だけを使う指示を足す。

### Pre-Implementation Research

```bash
agy -p "Research the latest best practices for {feature} in Python.
Include:
- Common patterns and anti-patterns
- Library recommendations (with comparison)
- Performance considerations
- Security concerns
- Code examples

IMPORTANT: Do not ask any clarifying questions. Provide your best answer
based on the available information." --model <antigravity.model> --print-timeout 30m < /dev/null 2>/dev/null
```

### Repository Analysis

```bash
agy -p "Analyze this repository:
1. Architecture overview
2. Key modules and responsibilities
3. Data flow between components
4. Entry points and extension points
5. Existing patterns to follow

Use only the built-in tools (grep_search, find_by_name, list_dir, view_file). Do not use run_command.
IMPORTANT: Do not ask any clarifying questions." --model <antigravity.model> --add-dir . --print-timeout 30m < /dev/null 2>/dev/null
```

### Library Research

See: `references/lib-research-task.md`

## Integration with Codex

| Workflow              | Steps                                                                  |
| --------------------- | ---------------------------------------------------------------------- |
| **New feature**       | Antigravity research → (`agents.<target>.tool` に応じて) 設計レビュー  |
| **Library choice**    | Antigravity comparison → (`tool: auto` なら) Codex 候補で意思決定      |
| **Bug investigation** | Antigravity codebase search → (`tool: auto` なら) Codex 候補でデバッグ |

## Why Antigravity?

- **Google Search grounding**: Latest information and docs
- **Multiple models**: Switch among the models in `antigravity.model_allowlist`
- **Fast exploration**: Quick overview before deep work
- **Shared context**: Results saved for Claude/Codex
- **Subscription quota**: API の従量課金ではなく、サブスクリプションの枠内で調査できる

---

## Additional resources

- For lib-research-task details, see [references/lib-research-task.md](references/lib-research-task.md)
- For use-cases details, see [references/use-cases.md](references/use-cases.md)
