# Development Workflow — 発注書と実行エンジンの使い分け

**開発は「対話で決める → 発注書に書く → 実行エンジンが作る → 出す」の順で進める（ADR-20260926-056）。**

## 前半（決める）

1. grill-me 等の対話で要件と計画を詰める。正式な設計書（codd 付き `docs/`）が要るときだけ `/design` を使う
2. `/order` が対話の結論を発注書に固めて 1 回提示し、承認後にエンジンの発注書として 1 か所に書く
   （plan ファイル `.claude/plans/<slug>.md` か GitHub Issue）。AC は聞き直さない

## 実行エンジン

| 実行エンジン                  | 発注書                                      | 状態                        | 再開                                                                                                                                                                                                            | 向いている場面                                                                                                               |
| ----------------------------- | ------------------------------------------- | --------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| `/plan-run`（`/goal` でも可） | plan ファイル                               | plan ファイルの `cc:` と AC | SessionStart hook の注入。`/plan-run <slug>` で印を置き直す                                                                                                                                                     | セッション内で完結し AC が機械検証できる                                                                                     |
| Codex 直接（`/handoff`）      | plan ファイルから生成した引き継ぎファイル   | plan ファイル               | `codex -C <project> --model <codex.model> --sandbox <codex.sandbox.implementation> "$(cat <引き継ぎファイルの絶対パス>)"`（新規セッションにプロンプトとして渡す。model / sandbox は `cli-tools.yaml` の実効値） | Codex に実装を任せる、レート制限時の退避                                                                                     |
| `/loop-issue`                 | Issue 本文                                  | loop_step の state.json     | `--attach` / `--resume`                                                                                                                                                                                         | 無人で Maker / Checker を反復させる                                                                                          |
| TAKT                          | Issue 本文（`takt add '#N'`）またはタスク文 | `.takt/tasks/<id>/`         | `takt list`（対話メニューの retry / requeue）                                                                                                                                                                   | 別クローンで並列に回す、実装プロバイダを Codex にする。PR は TAKT が作る（`takt add` の `Auto-create PR?` で Yes。既定 Yes） |
| `/issue-fix`（補助）          | Issue 本文                                  | 会話と git のみ             | なし                                                                                                                                                                                                            | Issue 起点でセッション内に小さく直す                                                                                         |

### 判断軸

| 観点                  | plan ファイル系（/plan-run・Codex 直接）                                       | Issue 系（/loop-issue・TAKT）                 |
| --------------------- | ------------------------------------------------------------------------------ | --------------------------------------------- |
| AC が機械検証できるか | verify が中心なら /plan-run                                                    | verify が中心で無人にしたいなら /loop-issue   |
| 無人で回すか          | セッション内で見守る                                                           | 無人（loop-issue）/ 別クローンで並列（TAKT）  |
| 実装プロバイダ        | 実装エージェント（/plan-run・/goal。plan の `担当` に渡す）/ Codex（/handoff） | loop-harness の設定 / TAKT の設定（Codex 等） |
| 規模                  | 小〜中                                                                         | 中〜大、または複数を並列                      |

Issue 起点でセッション内に小さく直すだけなら `/issue-fix`（plan ファイルは作らない）。

plan ファイルは `/plan-run` で回す（既定。ADR-20261218-079）。`/order` の承認で「承認してこのまま実行」を選ぶと、
そのまま `/plan-run` へ進む。完了したかは、Stop hook が plan ファイルの `cc:` マーカーと AC を読んで判定する。
組み込みの `/goal .claude/plans/<slug>.md` でも回せる（完了は `/goal` の評価者が会話から判断する）。

`/plan-run`・`/goal` では、メインは plan ファイルの `担当` に従ってタスクを実装エージェントへ渡し、自分ではコードを書かない
（ADR-20261129-072。手順は task-memory-usage ルールの「自律ループ運用」）。

## 発注書と状態の分離

- 発注書は 1 エンジン 1 か所。plan ファイルと Issue の両方を正本にしない
- 状態はエンジンが持つ（表の「状態」列）。plan ファイルを Issue に出したら、その plan ファイルは
  `/order --from-plans` で削除する
- Open Questions が残る発注書は自律エンジン（/loop-issue・TAKT）へ出さない。`/order` が Issue 化の前に解消を求める

## 出す

- PR をまだ作っていないエンジン（/plan-run・/goal・Codex 直接・/issue-fix）だけ `/pr-create` → `/review-respond`
- `/loop-issue` は PR 作成と外部レビュー対応を内包する。TAKT は `takt add '#N'` の `Auto-create PR?` で
  Yes を選び PR 作成を TAKT に任せる。これらの後に共通手順を重ねない
- `/plan-run`（`/goal`）のループ完了後は、ユーザーが `/release-readiness` で AC 全チェック・テスト・レビューを確認する
- 複雑な処理や重要な仕様では、実装前（発注書）・実装後（差分・PR）のどちらでも、`/grasp-view` で読んでから
  `/grasp-check` で自分の言葉で説明し、把握できているかを確かめられる（任意。ゲートではない。`/order` と
  `/pr-create` が条件に当てはまるときに案内する）
