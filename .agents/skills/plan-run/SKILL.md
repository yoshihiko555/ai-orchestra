---
name: plan-run
description:
  "plan ファイル（.claude/plans/<slug>.md）を、タスクと受け入れ条件がすべて完了するまで回す。

  セッションの印を置き、担当のあるタスクを実装エージェントへ渡し、plan の状態を更新し、

  AC の verify を実行する。完了したかは Stop hook が plan ファイルを読んで判定する。

  「plan を回して」「plan を実行して」「このまま実行して」といった依頼や /plan-run で使用する。

  止めるときは /plan-run stop。

  "
argument-hint: "[slug|stop]"
metadata:
  short-description: plan ファイルを完了まで回す
---

# Dialog Rules Policy

**対話系スキルで守るべき共通ルール。**

## 対話進行の原則

### 1質問1ターンの原則

- AskUserQuestion で質問し、回答を受け取ってから次の質問に進む
- 1回の質問で聞く項目は **2〜3個まで**（多すぎると回答の質が下がる）
- 回答のエコーバック（要約して確認）→ 次の質問、の流れを維持する

### 推測禁止

- ユーザーの回答を勝手に推測して先に進めない
- AskUserQuestion の選択肢にAI側の推測を混ぜない
- 不明な点は「わかりません」と認め、質問で解消する

### スキップ時の扱い

- ユーザーが質問をスキップした場合は、合理的なデフォルト値を採用してよい
- ただしスキップされた旨と採用したデフォルト値を明示する
- 重要な判断（アーキテクチャ選定等）のスキップは確認を求める

## AskUserQuestion の使い方

- 対話は **必ず AskUserQuestion ツール** を使用する（テキスト出力での質問は不可）
- 選択肢は具体的で、ユーザーが判断しやすい形にする
- 「その他」は自動で追加されるため、選択肢に含めない

## 段階的確認

- 大きなフェーズ（要件定義 → 設計 → 実装等）の境界で、ここまでの内容を要約して確認を取る
- フェーズ遷移の条件を満たしていない場合は、不足項目を明示して追加質問する

---

# Plan Run — plan ファイルを完了まで回す

**plan ファイル `.claude/plans/<slug>.md` を、タスクと受け入れ条件（AC）がすべて完了するまで回す。完了したかは、Stop hook が plan ファイルを読んで判定する（ADR-20261218-079）。**

## 使い方

```bash
/plan-run            # 未完了の plan ファイルが 1 つならそれを回す
/plan-run my-feature # slug を指定して回す
/plan-run stop       # 止める（印を消す。plan ファイルは変えない）
```

`/order` の承認で「承認してこのまま実行」を選んだときは、`/order` がこの手順へ進む（コマンドやパスを貼らなくてよい）。

## しくみ

- `/plan-run` は、このセッションの印 `.claude/state/plan-run/<セッション ID>.json` を置く
- 印がある間、Claude が止まろうとするたびに Stop hook が plan ファイルを読む。未完了で、前回の催促より進んでいれば（done のタスクとチェック済みの AC が増えていれば）、残りを示して続行させる
- 完了したら hook が印を消して知らせる。残りが全部 `cc:blocked` のとき、進んでいないときは、続行させずに止まる（印は残る）
- hook は AC の verify を実行しない。plan ファイルも書き換えない。verify を回して `[x]` にするのは、この手順を実行する側の仕事

## Step 0: `stop` のとき

引数が `stop` なら、印を消して終える。

```bash
SID="${CLAUDE_CODE_SESSION_ID:-}"
case "$SID" in ''|*[!A-Za-z0-9_-]*) echo "no-session" ;; *) rm -f ".claude/state/plan-run/$SID.json" && echo "stopped" ;; esac
```

- 印が無くてもエラーにしない。plan ファイルは変えない
- 止めたことと、続きは `/plan-run <slug>` で始められることを 1 行で伝える

## Step 1: 対象の plan を決める

- slug が指定されていれば、`[a-z0-9][a-z0-9-]*` に完全一致することを確かめる
- 省略されていれば、`task-memory-usage` ルールの「対象ファイルの決め方」に従う（未完了が 1 つならそれ、2 つ以上なら AskUserQuestion で選ばせ、0 なら案内して終える）
- `.claude/plans/<slug>.md` が symlink でない通常ファイルであることを確かめる（`test -f` かつ `! test -L`）。満たさなければ始めずに報告する
- plan を読む。Open Questions が残っていれば、先に利用者へ解消を求める

## Step 2: 印を置く

セッション ID を確かめる。

```bash
SID="${CLAUDE_CODE_SESSION_ID:-}"
case "$SID" in ''|*[!A-Za-z0-9_-]*) echo "no-session" ;; *) echo "$SID" ;; esac
```

- ID が出たら、Write ツールで `.claude/state/plan-run/<ID>.json` に `{"slug": "<slug>"}` だけを書く（ディレクトリが無ければ作る）。既に印があっても同じ内容で置き直す（hook の進みの記録が消え、催促をやり直せる）
- `no-session` のとき（Stop hook が無い Codex CLI などを含む）は印を置かない。「Stop hook の後押しが無いので、止まったら `/plan-run <slug>` をもう一度実行してください」と伝えて、同じ手順で回す
- 印を置いたことと、止め方（`/plan-run stop`）を 1 行で伝える

## Step 3: plan を回す

Phase の順に、未完了のタスクを 1 つずつ進める。

1. 着手するタスクを `cc:WIP` にする
2. `担当` のあるタスクは、その担当に Agent（`subagent_type`）で渡す。メインはコードを自分で書かない（ADR-20261129-072。編集の直前の判定が担当を示したら、その担当に渡す）。`担当` の無いタスク（文書・設定）はメインが行う
3. 結果を自分で確かめる。タスクの「確認」（絞ったテスト・静的チェックなど）を回し、差分を読む
4. 確かめられたら `cc:done` にする。plan の状態は、変わったらすぐ書く（hook は plan ファイルだけを見る）
5. Phase のタスクが終わったら、AC を確かめる
   - `verify`: コマンドを実際に実行し、pass を確かめたものだけ `[x]` にする。失敗したら直すタスクに戻る
   - `judge`: 判定基準と照らし、満たしていれば `[x]` にする
6. 全タスクが `cc:done` で AC がすべて `[x]` になれば完了。Phase の見出しのマーカーも `cc:done` にする

タスクの範囲での決定は plan の `## Decisions`、気づきは `## Notes` に書く（`memory-layers` ルール）。

## 人の判断・確認が要るとき

- 進められないタスク（人の判断、承認、外部の作業待ち）は `cc:blocked` にして `— 理由: {理由}` を書く。ほかに進められるタスクがあれば、そちらを先に進める
- 残りが全部 `cc:blocked` になったら、何を待っているかを伝えて止まる。Stop hook は続行させない
- commit・push・PR の作成・マージは、利用者の承認なしに行わない。承認を待つときは、待っている内容を 1 行で伝えて止まる
- Stop hook に続行を求められても、人の確認が要る作業を確認なしに進めない。待っている内容を 1 行で返す（hook は進んでいなければ催促を繰り返さない）
- High 以上のレビュー指摘、設計の判断が要る点は、AskUserQuestion で利用者に確かめる

## 完了したとき

- hook が完了を知らせ、印を消す。完了の報告では、終えた Phase、回した verify の結果、残した判断を短くまとめる
- PR をまだ作っていなければ `/pr-create` → `/review-respond`、マージ前の確認は `/release-readiness`（`development-workflow` ルール）

## 注意事項

- 対話のセッションで使う。headless の `claude -p` は `.claude/` の下への編集を拒否し、plan ファイルを更新できない（無人で回すなら `/loop-issue`）
- 印はセッションごと。別のセッションで続けるときは、そのセッションで `/plan-run <slug>` を実行する
- 組み込みの `/goal .claude/plans/<slug>.md` でも同じ plan を回せる。同時に使う必要は無い
- plan ファイルは worktree ごとのローカルファイル。作業中の worktree の plan だけを読み書きする
- 説明・出力は日本語で行う
