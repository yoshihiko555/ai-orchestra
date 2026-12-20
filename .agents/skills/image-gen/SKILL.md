---
name: image-gen
description:
  "Generate an image from a text prompt via Codex CLI's built-in image_gen
  skill

  (OpenAI gpt-image, ChatGPT auth, no API key required). Delegates to the

  image-generator subagent (keeps large CLI logs out of the main context).

  Saves to generated-images/ by default; accepts `--out <path>` and

  `--style <name>` (`--style none` disables styling for one run). Use for quick

  images without reaching for Adobe Firefly etc.

  Trigger: /image-gen <prompt>

  "
argument-hint: <prompt> [--out <path>] [--style <name>|none]
metadata:
  short-description: Codex image_gen による画像生成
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

| `agents.{name}.tool` | 動作                                                                                                             |
| -------------------- | ---------------------------------------------------------------------------------------------------------------- |
| `codex`              | Codex CLI を使用                                                                                                 |
| `antigravity`        | Antigravity CLI（`agy`）を使用（旧値 `gemini` は読み替えず claude-direct）                                       |
| `claude-direct`      | 外部 CLI を呼ばず Claude で処理                                                                                  |
| `auto`               | タスク種別に応じて選択（深い推論 → Codex、調査 → Antigravity、単純作業 → Claude）                                |
| `api`                | `api_profile` のプロファイルで `orchex llm` を呼ぶ。利用不可時は claude-direct（手順は `api-system` スキル参照） |

## サンドボックス実行

Antigravity CLI（`agy`）は sandbox 内で直接実行する（stdin は `< /dev/null` で封じる）。
Codex CLI は sandbox 内で動作しないため、base + `.local.yaml` マージ後の実効値で
`codex.requires_sandbox_disable` が `true`（既定値）の場合に限り、呼び出し側で sandbox を
無効化して実行する。`false` に上書きされた環境では sandbox 内で実行する
（安全条件の詳細は `codex-system` スキルの「Bash サンドボックス制約」参照）。
エラー時は `claude-direct` にフォールバックする。

---

# Image Gen

**テキストプロンプトから画像を生成するスキル。Codex CLI の組み込み `image_gen`（OpenAI gpt-image、ChatGPT 認証・API キー不要）を `image-generator` サブエージェント経由で呼び出す（CLI ログでメインコンテキストを汚さないため、生成は必ずサブエージェントに委譲する）。**

Adobe Firefly などを使うまでもない簡単な画像を、Claude Code のワークフロー内で手軽に生成するためのスキル。設計の背景は [ADR-023](../../docs/adr/ADR-20260605-023.md) を参照。

## トリガーと引数

```
/image-gen <プロンプト>                                      # generated-images/ に保存
/image-gen <プロンプト> --out <path>                         # 出力先を指定
/image-gen <プロンプト> --style <name> [--out <path>]        # style を適用
/image-gen <プロンプト> --style none [--out <path>]          # この実行だけ style を無効化
```

| 指定             | 解釈                                                                           |
| ---------------- | ------------------------------------------------------------------------------ |
| プロンプト       | 生成したい画像の説明（日本語/英語どちらでも可）                                |
| `--out <path>`   | 出力先パス。未指定なら `generated-images/<slug>.png`                           |
| `--style <name>` | 配布済みの named style を適用。予約値 `none` はこの実行だけ style を無効化する |

`<slug>` はプロンプトを短い kebab-case に要約したもの。

## ワークフロー

### Phase 1: 引数の解析

1. プロンプト本文と `--out` / `--style` を分離する。flag に値がない場合は
   AskUserQuestion で値を確認し、欠落した値をプロンプト本文として扱わない。
2. 出力先を決める:
   - `--out` 指定があればそれを使う。
   - なければ `generated-images/<slug>.png`（リポジトリルート基準）。
   - **絶対パス**に解決する（Codex の作業ディレクトリ差異を避けるため）。
3. プロンプトが空なら AskUserQuestion で「何の画像を生成するか」を確認する。
4. effective style を次の優先順位で解決する（`--style` > `default_style` > none）:
   - `--style` が指定されていれば、その値を使う。
   - 未指定なら `.claude/config/image-generation/image-generation.yaml` を読み、存在する
     `.claude/config/image-generation/image-generation.local.yaml` を上書きマージして
     `default_style` を使う。
   - `default_style` も未設定なら style なし（`none`）とする。
   - `none` は「この実行では style なし」を表す予約値であり、`default_style` より優先する。
     `none.md` は style 定義として認めない。
5. **委譲・画像生成より前に** effective style を検証する:
   - `.claude/config/image-generation/styles/*.md` を列挙し、拡張子を除いたファイル名を
     available styles とする（予約値 `none` は除外する）。
   - effective style が `none` なら検証済みとして続行する。
   - それ以外は available styles と完全一致することを確認する。未知の style なら、
     available styles と `none` を AskUserQuestion で提示して選び直してもらい、選択結果を
     同じ規則で再検証する。
   - 未知名を黙って無視したり style なしへ fallback したりしない。検証が完了するまで
     `image-generator` を起動せず、1 回限りの生成を消費しない。

### Phase 2: image-generator エージェントへ委譲

`image-generator` サブエージェントに委譲する（このエージェントは画像生成専用で、
独自のルーティング登録は持たない。description に基づく Claude のネイティブ
ディスパッチ、または下記の明示 `Task()` で起動する）。

委譲先のエージェントは、実際の生成処理に入る前に Step 0 として
`codex.enabled`（`cli-tools.yaml` の kill-switch）を確認する。`false` の場合は
プロンプト組み立てや `codex exec` を一切実行せず、「利用不可」として即座に
報告を返す（詳細は image-generator エージェント定義の Step 0 を参照）。

```
Task(subagent_type="image-generator", prompt="""
次の画像を生成してください:

プロンプト: {ユーザーのプロンプト}
出力先（絶対パス）: {解決した出力パス}
スタイル: {検証済みの effective style 名。style なしの場合は none}

モデル・sandbox の扱い・出力パス検証・フォールバック検知は image-generator
エージェント定義（Configuration / Sandbox Policy / Implementation Method）に従うこと
（スキル側からは config 値や sandbox を指示しない）。
1 回だけ生成を試みること（連打しない）。

結果（成功/失敗・出力パス・モデル・適用スタイル）を簡潔に返してください。
""")
```

> **Note**: 大きな出力（CLI ログ）でメインコンテキストを圧迫しないよう、必ずサブエージェント経由で実行する。

### Phase 3: 結果の確認と報告

1. サブエージェントの結果を受け取る。
2. **成功**: 出力パス・解像度・使用モデル・適用スタイル（または none）を日本語で報告し、画像を確認するよう促す。
3. **フォールバック検知（失敗）**: AI 生成ではなく Pillow 等の代替描画が疑われる場合、
   その旨と推定原因（直近の連打によるレートリミット）を報告し、少し時間を置いての
   再実行を提案する。代替画像ファイルのパスも示し、削除可能であることを伝える。
4. **利用不可**: Codex CLI が未インストール/未認証、または `codex.enabled: false`
   （kill-switch）等で使えない場合、その旨を報告する（Pillow 等での代替描画は行わない）。

## 注意事項

- **API キー不要**: 組み込み `image_gen` は Codex の ChatGPT 認証で動く。`OPENAI_API_KEY` は使わない。
- **モデル**: 既定 `gpt-6.2-sol`。これは `image_gen` を呼び出す Codex エージェントのモデルで、
  描画モデル（OpenAI の gpt-image）ではない。`codex.model` とは分けて、`image-generation`
  パッケージ config（`config/image-generation.yaml` の `image_model`）で指定する。
  `gpt-5.3-codex` 等のコーディングモデルは image_gen 非対応。
- **スタイル**: `--style <name>` で `.claude/config/image-generation/styles/<name>.md` を適用する。
  `--style none` はその実行だけ `default_style` を無効化する。style 定義の本文は翻訳しない。
- **sandbox**: 画像生成コマンドのみ Claude Code 側 Bash を `dangerouslyDisableSandbox: true` で実行する
  （Codex の app-server 起動が層1 sandbox に阻害されるため）。Codex 側（層2）は
  `workspace-write` のまま（FS は repo 内に OS 強制で限定）、`image_gen` の backend 通信のため
  `network_access=true` だけを開放する。`danger-full-access` は使わない（詳細は image-generator
  エージェント定義の Sandbox Policy）。
- **image-generation feature の有効化が必須**: フラグ名は codex のバージョンで異なる
  （0.140.x は `imagegenext`、0.144.6 以降は `image_generation` に改称）ため、Step 3 は
  `codex features list`（無ければ `codex --version` の minor 番号）で実行時に名前を解決し、
  `--enable "$IMG_FEATURE"` として渡す。固定名を使うと exec モードで生成画像がディスク保存
  されず（`saved_path` 未populate）、結果を取得できない。詳細は image-generator エージェント
  定義の Step 3。
- **レートリミット**: 連打で発生する。1 リクエストにつき 1 回だけ生成を試みる。
- **出力先**: デフォルト `generated-images/` は `.gitignore` 管理。成果物はユーザーが目視確認する前提。
