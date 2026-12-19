---
name: task-state
description:
  "plan ファイル（.claude/plans/<slug>.md、Project ごとの SSOT）のタスク状態を管理する。

  plan ファイルの一覧・新規作成・タスクの状態更新・フェーズ追加・設計判断の記録・

  完了したファイルの片付け（close）が可能。

  "
argument-hint: "[new|update|add-phase|decision|close] [args...] [--plan <slug>]"
metadata:
  short-description: SSOT タスク管理（plan ファイルの作成・更新・片付け）
---

# Task State — plan ファイルによるタスク管理

**Project ごとの plan ファイル `.claude/plans/<slug>.md` を SSOT として、タスクの進捗・状態をファイルベースで管理します。**

## 使い方

```bash
# plan ファイルの一覧（未完了・完了）
/task-state

# 新しい plan ファイルを作る（通常は /order --to plans が作る）
/task-state new my-feature

# タスクの状態更新（--plan を省略したときの対象は下の「対象ファイルの決め方」）
/task-state update "タスク名" --status wip
/task-state update "タスク名" --status done --plan my-feature
/task-state update "タスク名" --status blocked --reason "API仕様が未確定"

# フェーズの追加（合意済みの AC があれば --ac で渡す。聞き直さない）
/task-state add-phase "Phase 2: 実装" --tasks "API実装" "テスト作成" "ドキュメント"
/task-state add-phase "Phase 2: 実装" --tasks "API実装" --ac "API が仕様通り — verify: \`pytest tests/test_api.py\`"

# 設計判断の記録
/task-state decision "REST API ではなく GraphQL を採用（理由: フロントエンドの柔軟性）"

# 完了した plan ファイルの片付け
/task-state close my-feature
```

## 対象ファイルの決め方

`update` / `add-phase` / `decision` は `--plan <slug>` で対象を指定する。省略したときは未完了の plan ファイルで決める（完了の定義は下の「完了判定」）。

| 未完了の plan ファイル | 対象                                                                |
| ---------------------- | ------------------------------------------------------------------- |
| 1 つ                   | そのファイル                                                        |
| 2 つ以上               | AskUserQuestion で選ばせる（選択肢は slug と Goal の先頭 1 行）     |
| 0                      | 対象が無いことを伝え、`/order --to plans` か `new` を案内して終える |

`close` の対象は、slug を省略したときは完了したファイルから同じ規則で決める。

slug は `[a-z0-9][a-z0-9-]*`（ASCII 小文字・数字・ハイフン）に完全一致する値だけを受け付ける。規則に合わない値やパス区切りを含む値は使わず、利用者に確認する。

## 処理内容

### 一覧モード（引数なし）

1. `.claude/plans/` 直下の `<slug>.md` を列挙する（symlink と命名規則に合わないファイルは読まない）
2. ファイルごとに状態マーカー別にタスクを集計し、完了かどうかを判定する
3. 未完了のファイルは WIP → TODO → blocked の優先度でサマリーを表示し、完了したファイルは slug の一覧と `close` の案内を表示する

### new モード

1. slug を確かめる（規則に合わない場合は Project 名から提案し直して承認を得る）
2. `.claude/plans/<slug>.md` が既にあれば上書きせず、使われていない slug を提案して確認する
3. `.claude/plans/` が無ければ作り、下の「plan ファイルのフォーマット」（発注書の 5 節 Goal / Context / Out of Scope / Constraints / Open Questions 付き）に従って作る
4. 5 節は対話で確定した内容で埋める。未確定の点は Open Questions に残す（節ごと空にしない）

対話で確定した計画を書き出すときは `/order --to plans` を使う（AC と Tasks までそろえて 1 回で書く）。

### update モード

1. 対象の plan ファイル内で指定タスクを検索する（見つからない、または複数に一致する場合は候補を示して確認する）
2. 状態マーカーを更新する
3. blocked の場合は理由を追記する

### add-phase モード

1. 対象の plan ファイルに新しいフェーズセクションを追加
2. タスクは `cc:TODO` で初期化
3. Acceptance Criteria が決まっている場合は、タスクグループより前に `#### Acceptance Criteria` セクションを追記する
   - 機械検証可能な条件は `— verify: \`コマンド\``、主観的条件は `— judge: 判定基準`を併記する（記法は下の「受け入れ条件（Acceptance Criteria）の記法」）
   - 登録時は全条件を未チェック `- [ ]` で記載する
   - `--ac` で渡された AC、または呼び出し元のコンテキストで既に合意済みの AC（`/order` 等）はそのまま反映し、聞き直さない。どちらも無い場合のみ AC の有無をユーザーに確認する
4. タスク行は `{何をするか} — 対象: \`{ファイル}\` / 担当: {agent} / 確認: {方法}` の形にする（担当はコードを変えるタスクだけ。確認は省略可）

### decision モード

1. 対象の plan ファイルの `## Decisions` セクションに日付付きで設計判断を追記する

### close モード

worktree で作業している場合は worktree ごと消えるので不要。worktree を切らずに作業しているときに使う。

1. 対象を決める（slug を省略したときは完了したファイルから「対象ファイルの決め方」の規則で決める）
2. 完了しているかを確かめる。未完了なら、残っているタスクと未チェックの AC を示し、AskUserQuestion で「やめる / 未完了のまま片付ける」を選ばせる。「やめる」なら何もせず終える
3. `## Decisions` に記録があれば一覧で示し、後から参照するものを残す先を AskUserQuestion で選ばせる（ADR に残す / PR 本文に残す / 残さない）
   - ADR に残す: `decision-log` スキル（または `docs/adr/` の既存形式）で書く
   - PR 本文に残す: 対象の PR を確かめ、追記する文面を見せて承認を得てから `gh pr edit` で書く
   - 書き込みに失敗した場合は、ファイルを削除せずに止めて報告する
4. 利用者が途中で取り消した場合は削除しない
5. 削除の前に、slug が `[a-z0-9][a-z0-9-]*` に完全一致し、`.claude/plans/<slug>.md` が symlink でない通常ファイルであることを確かめる（例: `test -f` かつ `! test -L`）。満たさなければ削除せずに止めて報告する
6. ファイルを削除する（archive には移さない）。削除したパスを報告する

## plan ファイルのフォーマット

> フォーマットの正本（SSOT）はこの節。置き場所・命名規則・状態マーカー・完了の定義・verify のチェック規則は `task-memory-usage` ルール（配布先 `.claude/rules/task-memory-usage.md`）。

### 雛形

新しい plan ファイルはこのフォーマットに従って作る（配布元の `templates/project/plan.md` も同じ構成だが、配布先には置かれない）。

```markdown
## Project: {プロジェクト名}

#### Goal

- {目的と背景。何のために、誰の何が変わるか。1〜3 行}

#### Context

- 設計書: {docs/... のパス。必要な節だけ}
- Issue / ADR: #{N} / ADR-{...}
- 確定事実: {調査で分かっている現状}

#### Out of Scope

- {やらないこと。誰が決めたか}

#### Constraints

- {規約、触らないファイル、使ってはいけない手段、互換性条件}

#### Open Questions

- {未決事項。決まったら Decisions へ移して消す}

### Phase {N}: {フェーズ名} `cc:WIP`

#### Acceptance Criteria

- [ ] {機械検証可能な条件} — verify: `{検証コマンド}`
- [ ] {主観的な条件} — judge: {判定基準}

#### Tasks

- `cc:done` {完了したタスク} — 対象: `{ファイル}` / 担当: {agent} / 確認: {方法}
- `cc:WIP` {作業中のタスク} — 対象: `{ファイル}` / 担当: {agent} / 確認: {方法}
- `cc:TODO` {未着手のタスク} — 対象: `{ファイル}` / 担当: {agent} / 確認: なし
- `cc:blocked` {ブロックされたタスク} — 理由: {ブロック理由}

### Phase {N+1}: {次のフェーズ名} `cc:TODO`

#### Tasks

- `cc:TODO` {タスク}

---

## Decisions

- {YYYY-MM-DD}: {設計判断の内容}

## Notes

- {補足情報}
```

`## Decisions` と `## Notes` はファイルごとに持ち、その Project の判断と気づきだけを書く。

### 発注書の節（Project 直下）

plan ファイルは「発注書（何をするか + 受け入れ条件）」と「状態（どこまで進んだか）」を 1 つの Project にまとめて持つ（ADR-20260926-056）。階層は Project → Phase → Task の 3 段で、AC は Phase の属性。Project 直下の 5 節が発注書にあたる。

| 節               | 内容                                                                              |
| ---------------- | --------------------------------------------------------------------------------- |
| `Goal`           | 目的と背景。SessionStart の注入に先頭 1 行が載る                                  |
| `Context`        | 参照する設計書・Issue・ADR のパスと、確定している事実。詳細仕様は書かず参照させる |
| `Out of Scope`   | やらないこと（誰が決めたか）                                                      |
| `Constraints`    | 規約、触らないファイル、使ってはいけない手段、互換性条件                          |
| `Open Questions` | 未決事項。決まったら `## Decisions` に移して消す。件数が注入に載る                |

- 5 節は任意。節内の行は `cc:` マーカーがあってもタスクとして扱われない。タスクは `#### Tasks` 等の Phase 配下だけに書く
- 雛形のプレースホルダ（`{...}` で始まる行）は注入・件数に含めない。埋めるまで残してよい
- 対話（grill-me 等）で確定した計画は、5 節と Phase の AC・Tasks をそろえて新しい plan ファイルに **1 回で** 書き出す（`/order --to plans`）。以後の修正はそのファイルへの差分編集で行い、対話に差し戻さない
- タスク行は `{何をするか} — 対象: \`{ファイル}\` / 担当: {agent} / 確認: {方法}`の形を標準とする。「担当」はコードを変えるタスクに付け、そのタスクを実装する実装エージェントを書く（`/order` が実装の対応表から決める。文書・設定だけのタスクには付けない）。「確認」は`cc:done` にしてよい根拠（絞ったテスト・静的チェック・grep で消えたことを見る・手動観察）。省略可（`確認: なし`）。Phase の AC verify はフェーズ全体の合格判定、Task の確認は実装者がその場で回す自己チェック
- plan ファイルは `/plan-run`（`/goal` でも回せる）と Codex 直接（`/handoff`）の発注書。`/loop-issue` と TAKT に渡す作業は Issue 本文を発注書にし、plan ファイルを持たない。plan ファイルの Project を Issue に出したら、そのファイルは削除し、二重に状態を持たない。Open Questions が残る Project は自律エンジン（`/loop-issue` / TAKT）へ出さない

### マーカーの書き方

- 各タスク行の先頭にマーカーを配置する: `- \`cc:WIP\` タスク名`
- フェーズ見出しにもマーカーを付与できる: `### Phase 1: 設計 \`cc:done\``
- `cc:blocked` には理由を添える: `- \`cc:blocked\` タスク名 — 理由: {理由}`

### 受け入れ条件（Acceptance Criteria）の記法

フェーズ単位で「完了」を定義する任意のセクション。AC セクションがないフェーズは `cc:` マーカーのみで完了判定される。

| 種別   | 記法                                    | 用途                             |
| ------ | --------------------------------------- | -------------------------------- |
| verify | `- [ ] {条件} — verify: \`{コマンド}\`` | 機械検証可能な条件（必須で付記） |
| judge  | `- [ ] {条件} — judge: {判定基準文}`    | 主観的な条件（必須で付記）       |

- 各 Phase 配下、タスクグループより前に `#### Acceptance Criteria` セクションとして配置する
- 機械検証可能な条件には必ず `verify` でコマンドを付記し、主観的な条件には必ず `judge` で判定基準を付記する
- 登録時は全条件を未チェック `- [ ]` で記載する
- AC チェックリスト行（`- [ ]` / `- [x]`）はタスクではない。`cc:` マーカー行のみがタスクであり、AC 行はタスクサマリー注入の対象にならない
- チェック済み表記は `- [x]` を標準とするが、`- [X]`（大文字）も許容される
- AC として扱われるのは `#### Acceptance Criteria` セクション配下のチェックボックス行のみで、それ以外の場所のチェックボックス行は AC と解釈されない

### 設計判断の記録

大きな設計判断は、その plan ファイルの `## Decisions` セクションに日付付きで記録する:

```markdown
## Decisions

- 2026-02-21: REST API ではなく GraphQL を採用（理由: フロントエンドの柔軟性）
- 2026-02-20: PostgreSQL を選定（理由: JSON サポートと拡張性）
```

plan ファイルの Decisions は、worktree と一緒に、または `/task-state close` で消える。タスクが終わった後も参照する判断は ADR にも残す（`memory-layers` ルール参照）。

### 完了したファイルの片付け

- 完了したファイルは自動では移動も削除もされない。worktree で作業している場合は worktree ごと消えるので片付けは要らない
- worktree を切らずに作業している場合は、`/task-state close <slug>` で片付ける（手順は上の close モード。archive には移さない）
- タスクが終わった後も参照する記録は、plan ファイルではなく PR 本文・Issue・ADR に書く（`memory-layers` ルール参照）

### 具体例

`.claude/plans/my-app.md` の例（AC を含む）。

```markdown
## Project: my-app

#### Goal

- 商品を注文できる MVP を出す（Phase 2 まで）

#### Context

- 設計書: docs/architecture/system-architecture.md、docs/api/API-001.md
- 確定事実: 認証 API は実装済み

#### Out of Scope

- 決済の本番接続（契約待ち、ユーザー確定）

#### Constraints

- 既存の `users` テーブルは変更しない

#### Open Questions

- 注文キャンセルの期限を設けるか

### Phase 1: 設計 `cc:done`

#### アーキテクチャ

- `cc:done` 技術スタック選定
- `cc:done` DB スキーマ設計

### Phase 2: 実装 `cc:WIP`

#### Acceptance Criteria

- [ ] API が仕様通りレスポンスを返す — verify: `pytest tests/test_api.py`
- [ ] エラーハンドリングが妥当 — judge: 想定される異常系が適切にハンドリングされている

#### API

- `cc:done` ユーザー認証 API
- `cc:WIP` 商品一覧 API
- `cc:TODO` 注文 API
- `cc:blocked` 決済 API — 理由: 外部決済サービスの契約待ち

---

## Decisions

- 2026-02-21: PostgreSQL を選定（理由: JSON サポートと拡張性）

## Notes

- MVP スコープは Phase 2 まで
```

## 状態マーカー

| マーカー     | 意味       |
| ------------ | ---------- |
| `cc:TODO`    | 未着手     |
| `cc:WIP`     | 作業中     |
| `cc:done`    | 完了       |
| `cc:blocked` | ブロック中 |

## Acceptance Criteria（受け入れ条件）と完了判定

- フェーズ単位の完了条件（任意）。記法は上の「受け入れ条件（Acceptance Criteria）の記法」
- フェーズ完了 = タスク全て `cc:done` **かつ** AC 全て `[x]`
- plan ファイルの完了 = タスクが 1 件以上あり、すべて `cc:done` で、ファイル内の AC がすべて `[x]`（タスク 0 件のファイルは未完了）
- `verify` 条件はコマンド実行で pass を確認した実行者のみがチェックできる。検証なしでのチェックは禁止

## 注意事項

- plan ファイルは `.claude/plans/<slug>.md` に置く。1 ファイルに `## Project:` は 1 つ
- 手動編集も可能（フォーマットに従うこと）
- plan ファイルはローカル管理（`.gitignore`）。共有が必要な作業は Issue を発注書にする（上の「発注書の節」参照）
- 発注書の 5 節（Goal / Context / Out of Scope / Constraints / Open Questions）には `cc:` マーカーを書かない。タスクは Phase 配下の `#### Tasks` にだけ書く
- 状態マーカーはバッククォートで囲む: `` `cc:WIP` ``
