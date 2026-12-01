# audit 評価セット

**改訂**: 2026-11-27（旧 CLI の廃止に対応。人間レビュー待ち（本 PR））

**パッケージ**: `packages/audit`
**類型**: 主: hook 型、副: CLI ツール型（ダッシュボード/KPI scripts）
**作成日**: 2026-07-03
**最終レビュー日**: 2026-12-02（PR2 の /review を受けて EV-44 の読み取りの条件（場所に頼らず所有者・権限で絞る）と対象の形を改め、EV-05 にコメント行の扱いを足した（plan `agy-revival-pr2`）。2026-12-02 人間レビュー済み）。前回 2026-12-01（PR1 の /review で残した指摘の修正に合わせて EV-05 に検出する呼び方を足し、EV-44 を新設（plan `agy-revival-pr2`）。2026-12-01 人間レビュー済み）。前回 2026-12-01（ADR-20261201-074 の agy 連携の復活に合わせて EV-05 を戻し、EV-43 を新設。2026-12-01 人間レビュー済み）。前回 2026-11-29（EV-41・EV-42 と、EV-20 の型の語彙の `impl_routing`（ADR-20261129-072）を2026-11-29 人間レビュー済み。ほかの観点のレビューの状況は変えていない。前回 2026-07-04: EV-05 を 旧 CLI の検出統一に確定。README 構成誤り・未文書化キー文書化・gemini レガシー撤去は Issue #126 で追跡）
**情報源**: packages/audit/README.md, docs/reference/packages.md（audit セクション）, .claude/rules/config-loading.md（補助: packages/audit/manifest.json, hooks/scripts のファイル名と docstring 冒頭）

> Issue #153（config 分離。ADR-20260926-055）で `quality_gate` 系の機能フラグを `quality-gates.json` へ分離した。EV-25 は新規追加で人間レビュー未実施（最終レビュー日は更新していない）。
>
> 2026-10-28 のルーティング監査（routing-audit 一回目）で見つかった記録の欠落に対応して EV-26〜EV-28 を新設した。人間レビュー未実施（最終レビュー日は更新していない）。
>
> 2026-11-29 の実装の振り分け（ADR-20261129-072）で、`impl_routing` イベントの EV-41 と kpi-report の集計の EV-42 を新設し、EV-20 の型の語彙に `impl_routing` を足した。2026-11-29 人間レビュー済み。

> 2026-10-29 のルーター精度改善（ADR-20261029-062）で、ルーターの判定を記録する `routing_suggestion` イベントの EV-29 / EV-30 を新設した。EV-20 の型の語彙にも `routing_suggestion` を足した。人間レビュー待ち（本 PR。最終レビュー日は更新していない）。

## 1. 責務定義

audit パッケージは、Claude Code セッション中のルーティング・CLI 呼び出し・サブエージェント実行・指示書読み込みを、セッション単位の JSONL イベントログ（`.claude/logs/audit/sessions/{session_id}.jsonl`）へ設定不要で自動記録する統合監査基盤である。記録は `audit-flags.json` の機能フラグ単位で有効/無効を切り替えられ、ログにはプロンプトやコマンド文字列に含まれ得る機密情報をマスキングした上で書き込む。蓄積したログは `dashboard` / `dashboard-html` / `log-viewer` / `kpi-report` / `analyze-cli-usage` スクリプトで可視化・分析できる。

### Non-Goals

- 品質ゲートの合否判定・ブロックそのものは行わない（`quality_gate` イベントの記録元は `quality-gates` パッケージの `post-test-analysis.py` であり、判定に使う機能フラグも Issue #153 で `quality-gates` パッケージが所有する `quality-gates.json` に移った。audit は event 記録のみを担う）— 根拠: packages/audit/README.md
- エージェントのルーティング判断そのものは行わない（ルーティング決定は `agent-routing`、audit は予測ルートと実ルートの照合・記録のみを担う）— 根拠: docs/reference/packages.md（audit セクション）
- リアルタイム通知・アラートは提供しない（スクリプトはオンデマンド実行のレポート生成のみ）— 根拠: packages/audit/README.md（スクリプトはすべて手動実行のコマンドとして記載）

## 2. 期待する入出力・副作用

| 構成要素                                                       | 入力                             | 期待する出力                                                 | 副作用                                                   |
| -------------------------------------------------------------- | -------------------------------- | ------------------------------------------------------------ | -------------------------------------------------------- |
| `audit-bootstrap.py`（SessionStart）                           | hook 入力 JSON（session_id 等）  | `session_start` イベント記録                                 | セッションログディレクトリ初期化 + JSONL 新規作成        |
| `audit-session-end.py`（SessionEnd）                           | hook 入力 JSON                   | イベント数・エラー数等のサマリーを含む `session_end` 記録    | JSONL 追記                                               |
| `audit-prompt.py`（UserPromptSubmit）                          | hook 入力 JSON（プロンプト本文） | 期待ルート予測 + `prompt` イベント記録（マスク済み抜粋）     | JSONL 追記、トレース state 保存                          |
| `audit-route.py`（PostToolUse）                                | hook 入力 JSON（ツール呼び出し） | 実ルート検出 + `route_decision` イベント記録（予測との照合） | JSONL 追記                                               |
| `audit-cli.py`（PostToolUse:Bash）                             | hook 入力 JSON（Bash コマンド）  | `cli_call` イベント記録（マスク済みコマンド）                | JSONL 追記                                               |
| `audit-subagent-start.py`（SubagentStart）                     | hook 入力 JSON                   | `subagent_start` イベント記録                                | JSONL 追記、サブエージェントトレース保存                 |
| `audit-subagent-end.py`（SubagentStop）                        | hook 入力 JSON                   | `subagent_end` イベント記録                                  | JSONL 追記、サブエージェントトレースのクリーンアップ     |
| `audit-instructions-loaded.py`（InstructionsLoaded）           | hook 入力 JSON（読込指示書情報） | 観測専用（stdout への JSON 応答なし）                        | JSONL 追記のみ                                           |
| `event_logger.py`（共有モジュール）                            | 各 hook からの呼び出し           | `emit_event` 等のログ書き込み API                            | JSONL / トレース state ファイル I/O                      |
| `secret_masking.py`（共有モジュール）                          | ログ対象文字列                   | マスク済み文字列                                             | なし（純粋関数）                                         |
| `dashboard.py`（`orchex run audit dashboard`）                 | JSONL ログ + オプション          | テキスト集計をターミナル表示                                 | なし                                                     |
| `dashboard-html.py`（`orchex run audit dashboard-html`）       | JSONL ログ + オプション          | HTML（Chart.js）レポート                                     | `.claude/YYYYMMDD-dashboard.html` 書き込み（デフォルト） |
| `log-viewer.py`（`orchex run audit log-viewer`）               | JSONL ログ + フィルタ引数        | フィルタ済みイベント一覧（テキスト or raw JSONL）            | なし                                                     |
| `kpi-report.py`（`orchex run audit kpi-report`）               | JSONL ログ + オプション          | KPI スコアカード（markdown）                                 | `--output` 指定時ファイル書き込み                        |
| `analyze-cli-usage.py`（`orchex run audit analyze-cli-usage`） | JSONL ログ + オプション          | CLI 利用パターン分析（テキスト/JSON）                        | なし                                                     |

## 3. 評価観点

- [ ] EV-01（正常 / must）: SessionStart 時にセッションログ（`.claude/logs/audit/sessions/{session_id}.jsonl`）を初期化し `session_start` イベントを記録する — 根拠: packages/audit/README.md（フック一覧）
- [ ] EV-02（正常 / must）: SessionEnd 時にイベント数・エラー数等のサマリーを含む `session_end` イベントを記録する — 根拠: packages/audit/README.md（フック一覧）
- [ ] EV-03（正常 / must）: UserPromptSubmit 時に期待ルートを予測し `prompt` イベントとして記録する — 根拠: docs/reference/packages.md（audit セクション）
- [ ] EV-04（正常 / must）: PostToolUse 時に実際のルートを検出し、予測ルートとの照合結果を `route_decision` イベントとして記録する — 根拠: docs/reference/packages.md（audit セクション）
- [ ] EV-05（正常 / must）: Bash 実行時に CLI 呼び出し（`codex exec` / `agy -p`）を検出し `cli_call` イベントとして記録する。CLI 名称は **agy（Antigravity CLI）** で、旧「gemini」表記・レガシー検出は用いない（`gemini` の呼び出しは検出しない）。`agy` は `-p` / `--print` / `--prompt` を伴う呼び出しだけを対象にし（`agy models` 等は記録しない）、記録する `tool` はルーティングの tool 名・廃止前の記録と同じ `antigravity` とし、記録するコマンド・プロンプトは EV-14 のマスキングを通す。検出は、改行でつないだ複数行のコマンド、パスで書いた実行ファイル（`/usr/local/bin/agy -p`・`./codex exec` 等）、`--prompt=…`・`--model=x` の `=` の形と codex の `-m x`、`timeout 30m` のように単位の付いた時間の前置にも対応し、codex も同じ規則で検出する。引用符の外の語頭の `#` から行末まではコメントとして読み飛ばし、コメント中の `'` で後続の呼び出しを見落とさない。1 回の Bash に codex と agy が並ぶ場合は従来どおり 1 件（codex を優先）だけ記録する（両方の記録は見送り。plan `agy-revival-pr2`） — 根拠: ADR-20261201-074、旧版 EV-05（2026-07-04 人間レビュー裁定: 表記を agy に統一）— 自動テスト範囲: `packages/audit/tests/test_audit_hooks.py::TestAgyCliCall`、`tests/unit/test_cli_detection.py::test_agy_detected` / `test_agy_not_detected` / `test_codex_takes_priority_over_agy`、`packages/audit/tests/test_audit_hooks.py`（本 PR で追加する呼び方のケース）
- [ ] EV-06（正常 / should）: SubagentStart / SubagentStop でそれぞれ `subagent_start` / `subagent_end` を記録し、`log-viewer --trace` でイベント連鎖を追跡できる — 根拠: packages/audit/README.md（log-viewer の `--trace` オプション説明）
- [ ] EV-07（正常 / should）: InstructionsLoaded は読み込まれた指示書をログへ記録するが、stdout へ JSON 応答を出力しない観測専用フックである — 根拠: 実装挙動（audit-instructions-loaded.py モジュール docstring「stdout への JSON 出力は行わない（観測専用）」）
- [ ] EV-08（正常 / must）: `route_audit.enabled=false` の場合、`prompt` / `route_decision` の記録が抑制される — 根拠: packages/audit/README.md（audit-flags.json フラグ表）
- [ ] EV-09（正常 / must）: `quality_gate` イベント自体は audit 側の hook からは記録されず、`quality-gates` パッケージの `post-test-analysis.py` から記録される（判定に使う機能フラグも `quality-gates` 側の `quality-gates.json` が所有する。Issue #153） — 根拠: packages/audit/README.md（フック一覧の注記）
- [ ] EV-10（境界 / should）: `route_audit.max_excerpt_chars`（デフォルト 160）を超えるプロンプト抜粋は切り詰めて記録される — 根拠: packages/audit/README.md（audit-flags.json フラグ表）
- [ ] EV-11（境界 / should）: `--days` 未指定時、`kpi-report` は `kpi_scorecard.default_period_days`（デフォルト 7 日）を集計期間として使用する — 根拠: packages/audit/README.md（audit-flags.json フラグ表 + kpi-report 節）
- [ ] EV-12（異常 / must）: `.claude/config/audit/audit-flags.local.json` が存在する場合、ベース設定（`audit-flags.json`）より優先して適用される — 根拠: packages/audit/README.md（設定節）+ .claude/rules/config-loading.md
- [ ] EV-13（異常 / must）: hook 内部で例外が発生してもセッション進行を止めない（fail-open） — 根拠: 実装挙動（各 hook の `@safe_hook_execution` デコレータ）
- [ ] EV-14（異常 / must）: ログ（`prompt` / `cli_call` イベント等）に書き込まれるテキストから API キー・トークン・パスワード・クラウド認証情報・秘密鍵等の機密情報がマスキングされ、生の値が JSONL に残らない — 根拠: 実装挙動（secret_masking.py モジュール docstring「audit-prompt.py / audit-cli.py と agent-routing の jev_router.py（Jev への送信前）で共用する」+ 両 hook からの import）
- [ ] EV-15（正常 / should）: `dashboard-html -- -o -` 指定時は標準出力に HTML を出力し、ファイル書き込みを行わない — 根拠: packages/audit/README.md（dashboard-html 節）

## 4. 類型別観点

- [ ] EV-16（境界 / must）: hook 型 - stdin/stdout 契約: 各 hook は Claude Code の hook 入力 JSON（session_id / tool_name / prompt 等）を受け取り、`audit-instructions-loaded.py` を除きイベント記録のみを行い、additionalContext によるブロック等の応答を返さない — 根拠: docs/reference/packages.md（audit セクション）+ 実装挙動
- N/A: hook 型 - exit code 規約（block/warn 分岐） — audit の全 hook は記録専用でブロック判断を行わないため、Claude Code のブロック用 exit code は使用しない — 根拠: packages/audit/README.md（全フックが「記録」とのみ説明されている）
- [ ] EV-17（異常 / must）: hook 型 - fail-safe 方針: hook 内部エラー時にセッションを壊さない fail-open 方針を取る（EV-13 と同一観点を型チェックリスト項目として明示） — 根拠: 実装挙動（`safe_hook_execution` デコレータ）
- 冪等性: 明文化された仕様なし（情報源に明記なし。仕様確定・文書化はパッケージ別ギャップ Issue で追跡）。EV 化は見送る
- config 駆動: EV-08 / EV-12 参照（`*.enabled` フラグと `*.local.json` 上書きで担保）
- 秘匿情報: EV-14 参照（機密情報マスキングで担保）
- [ ] EV-18（境界 / should）: hook 型 - 性能: 各 hook は JSONL への追記処理が主処理であり、同期実行でもセッション開始・ツール実行を著しく遅延させない軽量な処理に留まる — 根拠: 実装挙動（各 hook の docstring・処理内容がいずれも「記録」に限定される）
- [ ] EV-19（正常 / must）: CLI ツール型 - コマンド契約: `orchex run audit dashboard / dashboard-html / log-viewer / kpi-report / analyze-cli-usage` の 5 コマンドが提供され、記載されたオプション（`--session` / `--type` / `--trace` / `--limit` / `--raw` / `--days` / `--output` / `-o` / `--format`）が文書通りに機能する — 根拠: packages/audit/README.md（スクリプト詳細節）
- 入力バリデーション: 存在しない session-id・破損した JSONL 行に対する期待挙動が未文書化（情報源に明記なし。仕様確定・文書化はパッケージ別ギャップ Issue で追跡）。EV 化は見送る
- N/A: CLI ツール型 - 破壊的操作の安全策 — audit のスクリプトはログ読み取り専用の分析・レポート生成ツールであり、JSONL ソースデータを変更・削除する操作を持たない（`-o` 指定時の出力ファイル上書きのみで、ログ自体への影響はない） — 根拠: packages/audit/README.md（各スクリプトの説明はすべて「表示」「生成」で、削除・変更系コマンドの記載がない）
- [ ] EV-20（境界 / should）: CLI ツール型 - 出力の安定性: JSONL の `type` フィールドは `session_start` / `session_end` / `prompt` / `route_decision` / `cli_call` / `subagent_start` / `subagent_end` / `routing_suggestion`（ADR-20261029-062）/ `impl_routing`（ADR-20261129-072）のいずれかで安定しており、`log-viewer --raw` や機械可読出力はこの語彙に依存する — 根拠: packages/audit/README.md（フック一覧の「記録内容」列）
- 設定レイヤリング: EV-11 / EV-12 参照（スクリプトのデフォルト値も `audit-flags.json` + `*.local.json` の階層に従う）
- [ ] EV-21（正常 / must）: ログ出力先の root worktree 集約とフォールバック — worktree セッションから書き込まれるイベントログ（`session_start` 等）は `_resolve_log_root`（core `hook_common.resolve_log_root` への委譲）により root worktree の `.claude/logs/audit/` に集約される。root worktree が解決できない場合、または root に `.claude/` が存在しない場合は、`_resolve_project_dir`（`.claude/` を持つ親の遡り探索）で解決した project_dir へフォールバックする — 根拠: docs/adr/ADR-20260728-046.md
- [ ] EV-22（異常 / must）: root 解決の堅牢性の core 委譲 — `_resolve_root_worktree` / `_resolve_log_root` は audit 固有の git 解決ロジックを持たず core（`hook_common.resolve_root_worktree` / `resolve_log_root`）へ委譲するため、`git init --separate-git-dir` 構成の誤検出、ambient な `GIT_DIR`/`GIT_WORK_TREE` 環境変数汚染、非 UTF-8 パスでの `UnicodeDecodeError` があっても誤ったログ出力先を解決しない（core 側の防御をそのまま享受する） — 根拠: docs/adr/ADR-20260728-046.md + 実装挙動（event_logger.py が hook_common から import）
- [ ] EV-23（境界 / should）: sys.path bootstrap フォールバック — `event_logger.py` は `AI_ORCHESTRA_DIR` 環境変数が未設定でも `__file__` 相対の `../../core/hooks` を候補として core の `hook_common` を解決でき、`packages/audit/scripts/` 配下のスクリプトが `event_logger` を単体 import しても解決に失敗しない — 根拠: 実装挙動
- [ ] EV-24（異常 / must）: `codex exec` の prompt 抽出は、同一 Bash 呼び出し内の heredoc + `"$(cat "$VAR")"` 形式に加え、書き出しと `codex exec` が別の Bash 呼び出しになる `"$(cat '<絶対パス>')"` 形式でもファイル内容を記録する。読み込みは basename `codex-prompt.*` の通常ファイル（symlink 不可・サイズ上限あり）に限り、読めない場合は prompt を記録しない（コマンド置換の文字列を prompt として記録しない） — 根拠: Issue #463 / PR #469 レビュー指摘 — 自動テスト: `packages/audit/tests/test_audit_hooks.py::TestExtractCodexPromptLiteralPathForm`, `packages/audit/tests/test_audit_hooks.py::TestMainCliCallPromptFile::test_literal_path_command_records_real_prompt_and_masks_secrets`
- [ ] EV-25（正常 / should）: `audit-bootstrap.py` は `.claude/config/audit/` の `audit-flags.local.json`（または未同期の `audit-flags.json`）に `quality-gates.json` へ移動済みのキー（`quality_gate` / `context_optimization` / `evaluation_set_check` / `paths.state_dir`）を検出した場合、SessionStart の出力に移行案内を 1 行だけ追加する。案内は 1 種類（読み込まれない旨と移行先）で、ファイル種別による文言の分岐はない。該当が無ければ既存の出力を変えない。JSON が壊れていても例外を出さない（fail-open） — 根拠: Issue #153 / ADR-20260926-055 — 自動テスト: `packages/audit/tests/test_audit_bootstrap.py`
- [ ] EV-26（境界 / must）: `prompt` イベントは `input_kind`（`human` / `slash` / `harness`）を持つ。`harness` は `<task-notification>` / `<agent-message>` で始まる非ユーザー入力（判定は `hook_common.is_harness_prompt`）で、本文のキーワードで期待ルートを予測せず（`matched_rule` は null）、同じセッションの直前のトレースの期待ルートとスキルを引き継ぐ（別セッションなら既定ルート） — 根拠: routing-audit 一回目の発見事項（audit が人以外の入力を人の入力として記録する）— 自動テスト: `packages/audit/tests/test_audit_hooks.py::TestClassifyPrompt`, `::TestPromptInputKind`
- [ ] EV-27（正常 / should）: `subagent_start` の `ctx.skill` に、同じセッションで起動中のスキル名を記録する。スキル名は `/name` で始まる入力と Skill ツールの実行でトレースに書かれ、`/` で始まらない人の入力で空に戻る。別セッションのトレースのスキルは使わない — 根拠: routing-audit 一回目の発見事項（サブエージェントの起動ログに起動元スキルがない）— 自動テスト: `packages/audit/tests/test_audit_hooks.py::TestRouteSkillUpdatesTrace`, `::TestSubagentStartCtxSkill`
- [ ] EV-28（境界 / must）: SubagentStop の入力の `agent_type` が空なら、`subagent_start` で保存した種別で補う。対応する `subagent_start` が無く `agent_type` も空の終了（SubagentStart を伴わない内部エージェント。prompt suggestion 等）は `subagent_end` として記録しない — 根拠: routing-audit 一回目の発見事項（終了イベントの種別が空になる）+ Claude Code 公式仕様（hooks の SubagentStop）— 自動テスト: `packages/audit/tests/test_audit_hooks.py::TestSubagentEndAgentType`
- [ ] EV-29（正常 / must）: `routing_suggestion` イベント — `EVENT_TYPES` に `routing_suggestion` を含む。記録するのは agent-routing の `agent-router.py`（UserPromptSubmit）で、ルーターの判定 1 件ごとに 1 件。`data` は `engine` / `status` / `decided_by` / `config_id` / `model` / `request_hash` / `probabilities` / `p_none` / `choice` / `suggested` / `installed` / `keyword` / `latency_ms` / `input_tokens` を持つ（意味は docs/evaluation/agent-routing.md EV-40）。入力の本文・API キー・Jev の応答本文・例外文は記録しない。`prompt` イベントとは同じ `sid` と `ts` の近さで突き合わせる（hook の実行順が決まっていないため `tid` は共有しない）。project が audit を導入していない（`audit-flags.json` も `.local.json` も無い）とき、`route_audit.enabled: false` のときは記録しない（EV-08 と揃える） — 根拠: ADR-20261029-062 — 自動テスト: `packages/agent-routing/tests/test_agent_router_e2e.py -k jev_record`、`packages/audit/tests/test_event_logger.py -k routing_suggestion`
- [ ] EV-30（異常 / must）: `routing_suggestion` の記録に失敗しても（audit の hook を読み込めない、書き込みに失敗する、古い audit で未知のイベント型として拒否される）、agent-router は提案を変えずに exit 0 で終わる。`routing_suggestion` を含むログでも `dashboard_stats.py` / `kpi-report.py` / `log-viewer.py` は例外を出さず、イベントの総数と型ごとの件数に 1 件として数える以外の既存の集計値は変わらない。`log-viewer.py` は 1 行に engine・status・提案・p_none・latency_ms を表示する — 根拠: ADR-20261029-062, EV-13 — 自動テスト: `packages/audit/tests/test_dashboard_stats.py -k routing_suggestion`、`packages/audit/tests/test_audit_scripts_routing_suggestion.py`
- [ ] EV-41（正常 / must）: `impl_routing` イベント — `EVENT_TYPES` に `impl_routing` を含む。記録するのは agent-routing の `impl-routing-guard.py`（PreToolUse）で、判定した編集 1 件ごと、および Bash でのコードの書き込みと推定したもの 1 件ごとに 1 件。`data` は `decision`（`allow` / `deny` / `bash_write`）・`tool`・`agent`・`source`・`lines`・`cumulative`・`limit`・`ext`・`path`（プロジェクトからの相対パス）で、ファイルの本文・編集内容・Bash のコマンド文字列は含めない。audit が無い、または `features.route_audit` が無効なら記録しない — 根拠: ADR-20261129-072「決定」8・9 — 自動テスト: `packages/agent-routing/tests/test_impl_routing_guard.py`、`packages/audit/tests/test_event_logger.py`
- [ ] EV-42（正常 / should）: `kpi-report` の実装の振り分け — スコアカードに `impl_routing` の集計（`allow` / `deny` / `bash_write` の件数、拒否された担当ごとの件数、拒否の後にその担当のサブエージェントが起動した件数）を出し、Markdown にも節として出す。拒否の後の起動は、同じセッションで拒否より後、次の人の入力（`routing_suggestion`、または `input_kind` が `human` / `slash` の `prompt`。5 文字未満の入力では `routing_suggestion` が記録されないため、`prompt` でも区切る。`input_kind` の無い古い `prompt` は、抜粋がハーネスの通知で始まらなければ区切りとする）より前の `subagent_start` で、`agent_type` が拒否の `agent` と一致するものを数える。`impl_routing` が 1 件も無い期間は件数 0 として出し、エラーにしない — 根拠: ADR-20261129-072「検証」 — 自動テスト: `packages/audit/tests/test_kpi_report_impl_routing.py`
- [ ] EV-43（正常 / should）: `agy -p` の集計 — `dashboard` / `dashboard-html` / `analyze-cli-usage` は `cli_call` の antigravity（agy）を、codex と並べて CLI 別に集計する（`gemini` の専用集計は持たない）。agy の呼び出しが無いログでも例外を出さない — 根拠: ADR-20261201-074、旧版 EV-05 — 自動テスト範囲: `packages/audit/tests/test_dashboard_stats.py::TestCalcCliStatsAgy` / `TestAgyInTextReports`、`packages/audit/tests/test_dashboard_html.py::TestAgyInDashboardHtml`
- [ ] EV-44（異常 / must）: 出力をファイルに受けた agy 呼び出しの成否 — rule の標準手順（`agy -p "$(cat '<dir>/prompt.txt')" … < /dev/null > '<dir>/out.md' 2> '<dir>/err.log'; echo $? > '<dir>/exit'`）で呼んだときは、Bash の出力の有無と終了コード（`echo` のもの）だけで成否を決めない。`<dir>/exit` が `0` で `<dir>/out.md` が空でなければ成功とし、`out.md` を回答として記録する（EV-14 のマスク → 切り詰め）。`prompt.txt`・`exit`・`out.md` を読むのは、親ディレクトリが `mktemp -d` の形（`agy.XXXXXX`）で、その所有者が hook を動かすユーザー・権限が 0700、ファイルも同じ所有者の通常ファイルで、symlink を辿らずに開けて大きさが上限以下のときだけにする。一時ディレクトリの場所（hook の `TMPDIR`）には頼らない（sandbox 内の Bash と hook で `TMPDIR` が違うことがあり、場所で絞ると記録が欠けるため）。対象は標準の形（stdout を `> '<dir>/out.md'`、stderr を `2> '<dir>/err.log'`）だけで、`2>&1` などほかの形と、`exit` が無い・読めない（バックグラウンドへ移った等）ときは従来どおり Bash の終了コードと出力で判定する。リダイレクトの無い呼び出しの判定は変えない — 根拠: PR1（#580）の /review で見つかった不具合（標準手順の呼び出しが常に「失敗・回答なし」と記録された）、PR2 の /review の指摘（`TMPDIR` で絞ると記録が欠ける退行、所有者を確かめていない）、.claude/rules/antigravity-delegation.md の手順 2 — 自動テスト範囲: `packages/audit/tests/test_audit_hooks.py`（本 PR で追加）

## 5. テストレビュー判断基準（パッケージ固有）

- EV-14（秘密情報マスキング）を検証するテストは、`sk-` 形式トークン・`Bearer` ヘッダー・`Authorization: Basic`・JWT 単体・GitHub / GitLab / Slack のトークン・AWS/Google 系キー・`passwd` / `pwd` 等のキーの値・PEM 秘密鍵ブロック（暗号化・END 行の無いものを含む）など、パターンごとに独立したケースを持つこと。誤検知の抑制（`max_tokens=4096`、`Authorization:` の付かない `Basic`、`xoxo-` 等の文章を伏せない）も独立したケースで確かめる。パターン同士の干渉（`secret: -----BEGIN …` のようにキーの値として PEM が続く場合に本文が残らない）と、長い入力で処理時間が伸びないことも確かめる。1 パターンの通過を全パターン担保の代わりにしない。
- EV-09（quality_gate イベントの記録元が audit ではない）を検証する際、audit 側のテストは「audit hook が quality_gate イベントを発生させないこと」の確認に留め、quality-gates 側の記録内容の正しさまでは audit の評価セットの範囲外とする。
- EV-06（トレース連鎖）のテストは、`subagent_start` の `ptid` が親イベントのトレース ID と一致することを、単一イベントの存在確認ではなく親子関係の突合で検証すること。
- EV-21/EV-22（root worktree 集約）のテストは、`hook_common.resolve_root_worktree` / `resolve_log_root` 側の既存テストが通ることのみで代替せず、audit の `_resolve_log_root` / `_resolve_project_dir` が委譲後も正しい解決先（root の `.claude/logs/audit/` またはフォールバック先の project_dir）へたどり着くことを audit 自身のテストとして検証しているか確認する。
- それ以外は README.md「テストレビュー判断基準（共通）」のみを適用する。
