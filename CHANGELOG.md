# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- **Anthropic 用の API プロファイル `claude` を既定で配布**: `orchex auth set anthropic` でキーを登録すると、`.local.yaml` に書き足さずに `orchex llm ask --profile claude` と `orchex llm agent --profile claude` を使える。既定ではどのエージェントにも結び付かない。
- **plan ファイルを完了まで回す `/plan-run` を追加（ADR-20261218-079）**: `/order` の承認で「承認してこのまま実行」を選ぶか、`/plan-run [slug]` で始める。core の Stop hook が plan ファイルを読み、未完了で進んでいれば続行させ、完了・残りが全部 `cc:blocked`・進んでいないときは止まる。止めるには `/plan-run stop`。`/plan-run` を使わないセッションの振る舞いは変わらず、組み込みの `/goal` でも引き続き回せる。AC の verify を `[x]` にするときは、通った出力（変更前に失敗していた出力があれば並べて）を報告に貼る。

### Changed

- **委譲の短い実行を claude-mem のツール観測・終了時要約から除外**。Claude Code のサブエージェントが呼ぶ `codex exec` と `agy -p`（調査・相談・実装・画像生成など）に、呼び出しごとの環境変数を渡す。既存の Bash 許可規則で自動承認している環境は、[README の手順](README.md#委譲コマンドの-bash-許可規則)を参考に環境変数付きの形も許可する。
- **毎回読み込まれる rule を軽くした（ADR-20261219-081・082）**: 外部 CLI（Codex・agy・API）の呼び方の手順を rule から `codex-system`・`antigravity-system`・新しい `api-system` スキルへ移し、外部 CLI を呼ぶエージェントには `skills:` で前もって読み込むようにした。codd・評価セット・CHANGELOG の rule は、関係するファイルを扱うときだけ読み込まれる。plan ファイルの書式や教訓候補の足し方などの手順も各スキルへ移した。rule のファイル名は変えていないので、名前での参照はそのまま使える。
- **rule の composition に `frontmatter` を書けるようにした**: `paths:` などを書くと、生成する rule の先頭に出す。書かない rule の出力は変わらない。
- **mattpocock-skills を入れると、デバッグ・テスト・実装・レビュー・設計のエージェントがその手順を読み込むようにした（ADR-20261218-080）**: エージェント定義の `skills:` で指定し、プラグインが無くても動く。定義に足した手順（debugger は再現を先に作る、code-reviewer は指摘に軸を書く、Codex に書かせるエージェントは依頼文にテストの規律を書く）はプラグインの有無にかかわらず効く。自作の `/tdd` から行カバレッジ 80% の目標を外した。

### Fixed

- **codex-harness の Stop hook のログで、meta-harness の `mh-` トークンが伏せ字にならなかった不具合を直した**: 伏せ字のパターンを `harness_common.py` とそろえ、食い違うとテストが落ちるようにした。
- **codex-harness の PreToolUse hook が `git --no-pager log push` を push と誤って判定する不具合を直した**: `--no-pager` や `--paginate` のように値を取らないフラグの次の語を、フラグの値として読み飛ばさない。オプション付きの push は引き続き止める。

## [0.3.11] - 2026-12-16

### Added

- **Antigravity CLI（`agy`）連携の復活（ADR-20261201-074）**: `cli-tools.yaml` の `antigravity:` 節（`enabled` / `model` / `model_allowlist` / `flags`）と `tool: antigravity` を再び使える。改変していない `agy` を `agy -p` で呼ぶ形に限り、`antigravity-delegation` ルールと `/antigravity-system` スキルが手順と規約上の禁止事項を示す。`agy` が未導入・使えない・空の回答のときは `claude-direct` に戻る。`agy` を使わないプロジェクトは `cli-tools.local.yaml` の `antigravity.enabled: false` で止める。API で調べたいときは `agents.researcher.tool: api` にする。
- **loop-harness の LP-2 で、Maker が壊れたタスクや環境を報告できるようにした（ADR-20261215-076）**: Maker は driver が作る報告用のディレクトリへ JSON を書く。同じ報告はまとめて `state.json` の `maker_reports` に残り、`loop_status.py show` と `list --json`（`maker_report_count`）で見られる。報告は参考情報で、ループの停止や合否には使わない。Docker で動かすときも使える。
- **`agy` の呼び出しを監査ログに記録し、モデルを切り替えられるようにした**: `cli_call` に `agy -p` を含める。`scripts/set-model.py antigravity <model>`（`task model:antigravity`）で `antigravity.model` と関連文書を更新する。
- **Anthropic の API プロファイルで `effort` を選べるようにした（ADR-20261215-078）**: `api.profiles.<name>.effort` に `low`〜`max` を書くと、`llm ask` と `llm agent` がその値を送る。書かなければ従来どおり（ask は `medium`、agent はモデルの既定）。
- **`orchex llm agent` の使用量にキャッシュの読み取りと書き込みのトークン数を追加**: `result.json`・`progress.json` の `tokens` に、入力の内訳として `cache_read`・`cache_write` が入る。

### Changed

- **`researcher` の既定を `tool: api` から `tool: antigravity` に戻した**: Web・ドキュメント・リポジトリの調査を、API の従量課金ではなくサブスクの `agy` で行う。旧 `gemini` の設定は引き続き読み替えず、`claude-direct` として扱う。

- **`spec-reviewer` と `reverse-coordinator` の既定を `tool: api`（`repo-reader`）から `tool: antigravity` にした（ADR-20261202-075）**: リポジトリ探索の比較評価（20 問）で `agy` が採用条件を満たした。該当箇所の収集を `agy` で行い、判定と要約は Claude が行う。API で探索するなら `.local.yaml` で `tool: api` と `api_profile: repo-reader` を選ぶ。

- **Anthropic の `llm ask` が応答をストリームで受けるようにした**: `timeout_sec` は応答全体ではなく受信の途切れに効く。長い thinking・出力・検索でも、受信が続いていれば切れない。検索が `pause_turn` で中断したときは最大 3 回再開し、それでも終わらなければ終了コード 7 を返す。
- **`llm agent` の上限後のまとめの要求でも、道具の定義を送るようにした（ADR-20261215-077）**: 道具は `tool_choice: none` で止める。Claude のプロファイルで、まとめの要求が thinking の検証で拒否されるのを防ぐ。
- **lint-on-save が、すべて成功したときは結果を出さないようにした**: 失敗があるときだけ `[Lint Issues found]` を返す。
- **`llm agent` がモデルに往復の上限を伝えるようにした**: 読み取りの道具を渡すときだけ、システムの指示に `limits.max_turns` を書く。道具名・引数名を誤った呼び出しには、正しい名前を結果で返す。

### Fixed

- **実装の振り分けの監査で、Bash での書き込みの誤検知を減らした**: 変数で始まるパス（`$D/x.py` など）と、`cd` でプロジェクトの外に移った後の相対パスへの書き込みを、プロジェクトのコードへの書き込みとして数えない。kpi-report の「Bash での書き込み（推定）」が実態に近づく。
- **`llm agent` が、前の往復の途中の文を完了した回答として返さないようにした**: 本文も道具の呼び出しも無い応答で止まると `empty_response`、モデルが回答を止めると（Anthropic の refusal、Gemini の SAFETY・RECITATION など）道具を実行せずに `content_filter` とし、どちらも answer を空にした partial（終了コード 12）を返す。
- **Anthropic の `llm ask` で本文が空なら、停止理由にかかわらず終了コード 7 を返すようにした**: 空白だけの本文も空として扱う。これまでは拒否と出力上限のとき以外、空の本文を成功として返していた。
- **anthropic SDK 1.2.0 でも、利用枠・残高不足を終了コード 9 で返すようにした**: これまで 1.2.0 では、一時的なレート制限（終了コード 10）として扱っていた。
- **`codex.model` / `antigravity.model` が `-` で始まると、その CLI を使わないようにした**: オプションとして読まれる値を拒否する。`scripts/set-model.py` も同じ値を書き込まない。
- **`enabled: "false"` などの文字列を無効として読むようにした**: `codex` / `antigravity` の節の `enabled` が対象。これまでは文字列 `"false"` が有効と読まれていた。
- **`scripts/set-model.py` が行末のコメントを消さないようにした**: コメント付きの `model_allowlist` の項目も、同じモデルを重複して足さない。
- **監査が取りこぼしていた `agy` / `codex` の呼び出しを記録するようにした**: 改行でつないだ呼び出し、パス付きの実行ファイル、`--model=x`、`--prompt=…`、単位付きの `timeout` に対応した。出力をファイルに受ける `agy` の標準手順の呼び出しも、終わってから記録されるときは成否と回答を記録する（Bash がバックグラウンドへ移ったときは従来の判定のまま）。
- **`antigravity.model_allowlist` が文字列の配列でないときに注意を出すようにした**: これまでは黙って無視していた。

## [0.3.10] - 2026-11-30

### Changed

- **BREAKING** **Anthropic のプロファイルの出力上限の既定を16000にし、`llm ask` の要求に effort `medium` を付けた**: `max_output_tokens` を指定しないプロファイルが対象で、ほかのプロバイダは4096のまま。local 設定で古いモデルを選んだプロファイルは、effort を受け付けない（Sonnet 4.5・Haiku 4.5 など）か、出力上限が16000より低いと API エラー（終了コード7）になる。その場合は `max_output_tokens` を指定するか、新しいモデルにする。

- **`code-reviewer` の重要度の基準を Tiered Review の定義にそろえた**: バグの可能性は High、可読性・保守性は Medium として報告する（これまではバグを Critical、保守性を High としていた）。

- **`/handoff` の会話要約から 500 文字の上限をなくした**: Codex が追加の質問なしに続きを始められる分量で書く。

- **`/task-state` で足すタスク行に「担当」を含める形にした**: `/order` が書くタスク行と同じ形式になる。

- **コンテキスト節約の注意（`check-context-optimization.py`）を、絞り込み済みの検索では出さず、Read と Bash の注意は同じセッションでは種類ごとに 1 回にした**: `-c`・`-l`・`-maxdepth` 付きや、出力を `| head`・`| wc -l` に渡す検索は対象外。サブエージェントでは別に 1 回出す。

- **hook の注入文から生の `codex exec` をなくした**: 依頼の入力時の提案は `[Agent Routing]` の行だけにし、編集前・計画後・テスト失敗時の提案は `Agent(subagent_type="general-purpose", prompt="...")` の呼び出し例にした。Codex への相談はサブエージェントが行う。

- **`spec-writer`・`rag-engineer` も、書き込めないルーティング（`codex` + `read-only`）では書かずに停止して報告するようにした**: ほかの実装エージェントと同じ動きになる。

- **`/issue-fix` の委譲の基準を、変更の箇所数から `implementation_routing.max_direct_lines`（既定 10 行）にそろえた**。

- **meta-harness の自己報告の指示から採点と罰則の説明を外した**: 過去の run と比べるときは基準線を取り直す。

### Fixed

- **`security-reviewer`・`performance-reviewer` の出力形式の定義を修正**: コードブロックの囲みが崩れ、High 以下の形式と原則の節が正しく読めなかった。

- **`ai-dev` の実装例を現行のモデルに合わせて修正**: 退役したモデル ID の固定をやめ、応答の text ブロックを型で読む。

- **`llm ask`: Anthropic の応答に本文が無いとき、空文字の成功ではなく API エラー（終了コード7）を返すように修正**: 回答を拒否された場合と、出力上限に達して本文が返らなかった場合が対象。stderr に理由を示す。

### Fixed

- 最後にテキストを出したターンでも `final-text-enforcer` が block していた問題を修正。

## [0.3.9] - 2026-11-29

### Fixed

- **`llm agent`: 壊れたJSONから救済した不正・不完全な根拠も未確認として数えるように修正**。行番号が文字列や欠落の場合も根拠を捨てず、正しい根拠の検証結果は維持する。

- **`llm agent`: 出力上限で切れた応答を partial として返すように修正**。最終回答・まとめ・途中の道具呼び出しを `output_truncated`（終了コード12）で止め、切れた道具引数は解析・実行しない。repo-reader の出力上限を16384トークンに引き上げた。

- **`llm agent`: コードブロックで囲まれた回答から本文と根拠を取り出せるように修正**。json の言語指定がない場合や、前後に空白・改行がある場合も読み取る。正規表現などの不正なエスケープを含む回答からも、本文と根拠を取り出す。最後の回答とまとめは Markdown 本文と `CITATIONS:` 以降の根拠行を使う形式に変更し、従来の JSON と、未エスケープの引用符で壊れた JSON からの根拠抽出も支援する。救済した根拠も既存の読取記録で検証する。

- **`fail-logs`: リダイレクト付きの検索コマンドなどの意図した非ゼロ終了を、教訓化の前段判定でも失敗として数えないように修正**。

### Added

- **最後のテキスト出力を促す Stop hook `final-text-enforcer` を追加**: テキストなしで終了するターンを block し、結果の要約を出してから終了するよう促す。既定オンで、quality-gates の local 設定から無効化できる。

- **TypeScript のバックエンドの実装エージェント `backend-ts-dev` を追加**: Node.js（Hono・Express）・CLI・MCP サーバーの TypeScript を担当する。既定の対応表は変えず（`.ts` は general-purpose のまま）、`cli-tools.local.yaml` の `implementation_routing.paths` で選ぶ。

- **実装の担当をパスごとに解く CLI `resolve_impl_agent.py` を追加**: 編集の直前の判定と同じ関数で、担当とテストのファイルかどうかを出す（`path<TAB>agent<TAB>source<TAB>test`）。`/order`・`/review` の自動修正・`/tdd` はこの CLI で担当を決め、`/order` は実装と一緒に書くテストを実装のタスクに含める（`implementation_routing.paths` にテストの行を書いた設定でも同じ。ADR-20261129-073）。

- **メインのコード編集を担当の実装エージェントへ振り分ける hook を追加（ADR-20261129-072）**: メインのセッションが人の入力 1 回あたり 10 行を超えてコードを編集しようとすると拒否し、担当のエージェントを示す。担当は `cli-tools.yaml` の `implementation_routing`（拡張子の既定表と、プロジェクトのパスの上書き）で決まり、判定は audit の `impl_routing` に残る。既定で有効（下の Changed の BREAKING を参照）。

- **`repo-reader` プロファイルを既定で配布**: Gemini の読み取り道具を local 設定なしで使える。

- **API 委譲の共通 rule `api-delegation` を追加**: API を使う全サブエージェントに、ask / agent の使い分け、長時間実行の待機、本文より先の状態確認、partial の冒頭報告、根拠の裏取りと終了コード別の対応を共通化する。

- **読み取り道具を使う汎用エージェントループを追加**: `orchex llm agent --profile` が上限付きで探索し、根拠を読取記録と照合したJSONを返す。`--output` では途中経過・結果・終了コードをファイルで受け渡せる。

- **LLM の道具付きメッセージを1往復する共通APIを追加**: any-llm で3社の道具定義・呼び出し・結果を変換し、呼び出しIDとGeminiの署名を次の要求へ引き継ぐ。

- **API キーで Anthropic / OpenAI / Gemini を呼ぶ共通基盤を追加**: `orchex auth set/status` と `orchex llm ask --profile` で認証情報の管理、検索・添付付きの一回の質問ができる。依存は `orchex[llm]` で導入し、researcher は既定の Gemini research プロファイルを必要な場面だけ使う。利用できない場合は Claude だけで調査を続ける。

### Changed

- **BREAKING** **実装の振り分けを既定で有効にした**: 更新後は、メインが人の入力 1 回あたり 10 行を超えるコードを直接書けない。緩めるには `cli-tools.local.yaml` の `implementation_routing.max_direct_lines` を上げる。止めるには同じ場所で `implementation_routing.enabled: false` にする。`担当` の無い既存の plan ファイルを `/goal` で回す場合も、上限を超える編集は拒否される。メインそのものが実装役になるヘッドレス実行のうち、loop-harness の LP-2 の Maker は自動で止まる。TAKT などでは環境変数 `ORCHEX_IMPL_ROUTING=off` を渡す。

- **`/review` の自動修正と `/tdd` の実装の担当を、編集の直前の判定と同じ対応表で決めるように変更**: 固定の表で `frontend-dev` にしていた `.ts`・`.js` は、既定では `general-purpose` になる（テストのファイルは `tester`）。TypeScript のプロジェクトは `implementation_routing.paths` で担当を選ぶ。

- **`/order` がタスクに担当を書き、`/goal` は担当の実装エージェントへ渡す**: plan ファイルのタスク行に `担当: <agent>` が加わる。`/goal` の実装担当は Claude（メイン）から実装エージェントに変わり、サブエージェントの起動が増えるぶん、時間とトークンが増える。

- **loop-harness / meta-harness: 隔離実行用の buildx builder をビルドのたびに停止**: 使い終わった builder コンテナを常駐させない。次のビルドで自動起動し、BuildKit cache は残る。別のプロジェクトが同じ builder でビルド中なら止めない。

- **loop-harness / meta-harness: buildx builder の既定名を `orchex-loop-harness` / `orchex-meta-harness` に変更**: コンテナ名が `buildx_buildkit_orchex-*` になり、一覧で見分けやすくなる。旧 builder は自動では止めも消しもしないので、不要なら `docker buildx rm loop-harness-builder meta-harness-builder` で消す（`.local.yaml` で `builder_name` を指定している場合は影響しない）。

- **エージェントのリポジトリ探索をAPIへ接続**: spec-reviewerとreverse-coordinatorはrepo-readerで該当箇所を収集し、Claudeが裏取り・判定する。researcherはresearchのままWebはask、リポジトリはagentを使い分け、出力上限を16384トークンにする。APIが使えない場合はClaudeだけで進める。

- **`llm agent` の結果に `citations_parse_failed` を追加**: 道具ありで根拠を読み取れなかった場合は true、`unverified_count` は null を返す。status と終了コードの意味は変わらない。

- **`llm ask` のAPIエラーを種類ごとに区別**: 利用枠・残高不足は9、一時的なレート制限は10、認証エラーは11で終了する。レート制限だけを合計3回まで再試行し、SDKの本文・ヘッダを診断ログへ出さない。

- **Codex の既定モデルを `gpt-6.2-sol` に更新**: エージェントルーティング（`codex.model` / `codex.model_allowlist`）、設定読込失敗時のフォールバック、新規導入用 `.codex/config.toml` テンプレートを同じモデルに揃えた。従来のモデルを使い続ける場合は `cli-tools.local.yaml` で `codex.model: gpt-6.1-sol` を指定する。
- **`image-generation`: `image_model` の既定値を `gpt-6.2-sol` に変更**: `image_model` 未設定時のフォールバック値も同じモデルに揃えた。従来のモデルを使い続ける場合は `image-generation.local.yaml` で `image_model: gpt-6.1-sol` を指定する。
- **`agent-routing`: Antigravity の既定モデルを `gemini-4-neon-high` に変更し、Gemini 4 Argon を廃止**: `cli-tools.yaml` の `antigravity.model` の既定値を `gemini-4-argon-high` から `gemini-4-neon-high` に変え、`antigravity.model_allowlist` に `gemini-4-neon-xhigh` / `-high` / `-medium` / `-low` を追加した。廃止予定の `gemini-4-argon-*` は allowlist から外したため、`antigravity.model` に指定すると allowlist 外の警告（`[WARN]`）が出る（実行はできる）。
  当面 Argon を使い続ける場合は、`cli-tools.local.yaml` の `antigravity.model_allowlist` に足す。list はベースに追加されず置き換わるので、使うモデルをすべて書く。
- **`agent-routing`: `antigravity.model_allowlist` に Gemini 4 Hydrogen を追加**: 現行の `agy models`（agy 1.4.8）に合わせ、`gemini-4-hydrogen-xhigh` / `-high` / `-medium` / `-low` を追加した。

### Removed

- **BREAKING** **Antigravity CLI（`agy`）の連携を廃止（ADR-20261127-066）**: 専用パッケージ・ルーティング・提案・監査検出を削除した。researcher と reverse は Claude 自身で調査する。旧 `antigravity` / `gemini` 設定は値を使用せず警告し、旧 tool は `claude-direct` に解決する。配布終了パッケージは次回 sync 時に導入一覧と hook 登録から外す。Codex の委譲手順は維持する。API 共通基盤は後続タスクで扱う。

- **BREAKING** **`skill-evolution`: v1 の互換の CLI・設定のキー・gitignore のエントリを外した（ADR-20261108-065）**: `skill_evolution.py`（`status` / `check-trigger` / `evaluate` / `provenance` / `lock` と `purge-v1`）、設定の `storage.dir`・`lessons`・`pending`・`offline`・`trigger`、`.gitignore` の管理ブロックの `.claude/skill-evolution/metrics/`・`pending/` を削除した。`.local.yaml` に v1 のキーが残っていても動作に影響はない（値は使われない）。
  v1 のデータは自動では消さないので、不要なら手で消す（場所は `docs/reference/logging.md` §2）。更新の前なら v0.3.8 の `skill_evolution.py purge-v1 --apply` でも消せる。
- **旧 `.claude/Plans.md` の移行期間の扱いを外した（ADR-20261027-059）**: SessionStart の移行の警告と、`.gitignore` 管理ブロックの `.claude/Plans.md` / `.claude/Plans.archive.md` を外した。
  旧ファイルが残っていると git の未追跡ファイルとして表示される。誤ってコミットしないよう、Project ごとに `.claude/plans/<slug>.md` へ移してから消す。

## [0.3.8] - 2026-11-09

### Added

- **`skill-evolution`: v1 のデータを消す `skill_evolution.py purge-v1` を追加**: root と全 worktree の v1 の lessons・metrics・pending・locks を絶対パスの一覧で示し、`--apply` を付けたときだけ消す。v2 の記録・台帳と、symlink・worktree の外のパスは消さない。

- **`/skill-candidates`: meta-harness への受け渡し・マージの確認・再発の確認を追加**: `evaluate --json` / `propose --json` の出力と昇格 PR を候補に結び付け（`link`）、`gh` でマージを確かめて昇格済みにする（`confirm-merge`）。昇格後は「N 回の該当する機会で、確認された再発なし」を示し、同じ欠陥を人が確定すると候補に戻す。

- **`/skill-candidates`: シナリオの下書き・承認・導入・スイート確認を追加**: 全文と実行行を確認して承認し、用意した worktree へ導入する。main の `verify-suite` で承認済みハッシュと Docker backend を確認して改善へ進む。

- **`/skill-candidates` と改善候補の CLI を追加**: fail-logs の失敗・教訓候補の帰属と改善候補を確認する。`skill_candidates.py` は読み取り用、`skill_candidates_admin.py` は人が承認した変更用（許可リストに入れない）。

- **`skill-evolution`: 実行範囲を記録する hook を追加**: UserPromptExpansion・UserPromptSubmit・SubagentStart を登録し、直接起動とターン・サブエージェントの開始を記録する。

- **`fail-logs`: 失敗から教訓候補を貯め、繰り返し現れた候補を知らせる（ADR-20261103-063）**: 教訓候補を root worktree の台帳（人が読む一覧は `.claude/logs/fail-logs/lessons.md`）に貯め、異なるセッション・PR から 2 回以上現れた候補などをセッション開始時に `<fail-logs-lessons>` 枠で知らせる。同じ内容は 1 日 1 回まで（`lessons.present.enabled: false` で止められる）。
- **`/lessons` スキルを追加**: 教訓候補を 1 件ずつ確認し、承認した文面だけを AGENTS.md の記述欄・プロジェクト独自の `.claude/rules`・ガードの Issue に書き込む。却下・反映の確認・重複のまとめもここで行う。
- **`fail-logs`: 教訓化（既定で有効）**: 人の訂正や未解決の失敗があったセッションだけを、終了時に道具を持たない `claude -p` に渡して教訓候補を作る。費用が発生し（プロジェクトごとに 1 日 10 回・1 回 0.5 ドルまで）、抜粋は機密情報を伏せてから送る（`ANTHROPIC_BASE_URL` を差し替えていればその接続先へ）。`distill.enabled: false` で止められる。
- **`fail-logs`: 教訓候補の CLI を追加**: `scripts/lessons_cli.py`（一覧・表示・追加・昇格する文面の検査。Bash の許可リストに入れてよい）と `scripts/lessons_admin.py`（状態の変更・反映の確認・Issue の作成。**許可リストに入れないこと**）。
- **`/review-respond`: 採用した指摘のうち一般化できるものを教訓候補にする**（fail-logs を導入している場合。失敗しても返信・resolve は続ける）。
- **`image-generation`: 同梱スタイル `industrial-orange` を追加**: 紺の設計図に白とスチールグレーの線画で描き、明るく赤みを抑えたオレンジを文字と細い線のアクセントにだけ使う工業的な図解スタイル。`/image-gen <prompt> --style industrial-orange` で適用できる。

### Changed

- **`meta-harness`: `evaluate --json` の出力に `evaluations` を追加**: 評価ごとの `evaluation_id`・`holdout`・`own_suite_hash`・`evaluator_hash`・run の ID を返す。既存の項目は変わらない。

- **`skill-evolution`: v2 の実行範囲記録へ移行**: lessons と自己申告の指示を注入せず、実行範囲を root worktree の `.claude/logs/skill-evolution/` に記録する。

- **`fail-logs`: コマンドの非ゼロ終了・ツールのエラー・auto mode の拒否も記録する**: 新しい種別 `permission_denied`（`targets.permission_denied`）を足し、再発サマリーではテスト・lint 以外の再発を別の見出しで出す（設定 `summary.top_signatures_new` ほか）。既存のテスト・lint の再発の出力は変わらない。
- **`memory-layers` ルール: 作業中に得た落とし穴と回避策は、fail-logs を導入していれば auto-memory ではなく教訓候補にする**（`lessons_cli.py add`）。昇格先にプロジェクト独自の `.claude/rules` とガードの Issue を加えた。
- **`core`: `[Resolved Routing]` / `[Shared Context]` を SubagentStart の `additionalContext` で届ける（ADR-20261104-064）**: Agent / Task の prompt には書き足さなくなり、サブエージェントは hook が注入したブロックだけに従う。次回の SessionStart 同期で有効になる。

### Deprecated

- **`skill_evolution.py` の v1 サブコマンドを非推奨化**: `status` / `check-trigger` / `evaluate` / `provenance` / `lock` は案内だけを返し、`check-trigger` は起動を勧めない（ADR-20261108-065）。

### Fixed

- **auto mode で Agent / Task の起動が classifier に「no verdict」で拒否される**: 初回の起動で通るようになった。送り直したときに `[Resolved Routing]` / `[Shared Context]` が 2 重に付く問題も起きなくなった。
- **Antigravity（`agy`）の調査が途中で Claude の直接調査に切り替わる**: Bash がコマンドをバックグラウンドへ移しても失敗とせず、`agy` の完了を待ってから結果を読むようにした（`antigravity-delegation` ルール、`antigravity-system` / `reverse` スキル、`researcher` / `general-purpose` / `reverse-coordinator` エージェント）。`agy` には `--print-timeout 30m` を付け、タイムアウトは stderr で判定してリトライしない。
- **Antigravity（`agy`）の呼び出しが Claude Code の権限で拒否された後、言い換えて再実行して auto mode にも拒否される**: 拒否の文言（deny 規則・auto mode の判定器）なら `agy` は起動していないので、リトライせず拒否の種類を報告して Claude の直接調査に切り替えるようにした（`antigravity-delegation` ルール、`researcher` エージェント）。

## [0.3.7] - 2026-11-01

### Added

- **`agent-routing`: エージェント提案を Jev（TypeSafe の判定モデル）で判定できるようにする（任意。ADR-20261029-062）**: `cli-tools.local.yaml` で `router.engine: jev` にし、API キー（`TYPESAFE_API_KEY` か `~/.config/typesafe/api-key`）を置くと有効になる。既知の秘密情報・URL・メールアドレス・ホームパスを伏せたうえで、入力の先頭最大 1200 文字を TypeSafe に送り（それ以外の本文はそのまま送られる。1 件あたり約 $0.0001、遅れは p50 約 0.2 秒・最大 500ms）、使えないときはキーワード判定に戻る。判定は audit の監査ログに `routing_suggestion` として残る。
- **`agency-agents`: OSS の agency-agents からエージェントを取り込むパッケージを追加（ADR-20261028-061）**: 取り込むエージェントとツール権限を `upstream.yaml` で決め、upstream の commit を固定して生成する。ツール権限は既定で読み取り専用。`essential` プリセットに含まれる。
- **`agency-agents`: 専門エージェントを 5 つ追加**: `engineering-privacy-engineer`（個人情報）、`engineering-identity-access-engineer`（SSO・OIDC）、`engineering-payments-billing-engineer`（決済）、`engineering-database-reliability-engineer`（DB の冗長化・移行）、`engineering-minimal-change-engineer`（最小差分の実装）。
- **`/task-state close`: 完了した plan ファイルを片付ける**: 完了しているか確かめ、`## Decisions` を ADR か PR 本文に残すか選んでから plan ファイルを削除する。worktree を切らずに作業しているときに使う。
- **`codd`: drift を「見たら消せる」ものにする（Issue #515）**: frontmatter の `depends_on[].synced`（確認済みの上流コミット）と `depends_on[].anchor`（上流の特定の行だけに依存）を宣言でき、`codd ack <node_id>` が drift 中のエッジの `synced` を上流の最新コミットに更新する（`--all` はそのノードの drift 対象の全エッジ）。drift の warning に原因コミットの短 SHA と日付が出る。
- **`codd`: PR の CI ガードレールを追加**: `codd verdict` が validate と impact から APPROVE / CONDITIONAL / REJECT を判定する。
  composite action で PR コメントとジョブ要約に出力し、`fail-on` に応じて CI を失敗させられる。
  GHES に対応し、GitHub App token では `comment-author` で投稿者を指定できる。
- **`codd`: 利用者ガイド（図解つき）を追加**: `docs/guides/codd.md` に、導入先での段階的な導入手順・`codd.local.yaml` の書き方（リストは置き換え）・検査が走るタイミング・CI 導入時の注意をまとめた。
- **`image-generation`: 同梱スタイル `line-illust` を追加**: 技術記事の構成図・比較図向けの、親しみやすい線画イラスト調の図解スタイル。`/image-gen <prompt> --style line-illust` で適用できる。

### Changed

- **`agent-routing`: キーワードによる提案を依頼の文に限定（ADR-20261029-062）**: 「〜して」「〜してください」「please / can you + 動詞」等の依頼の形をした文だけでトリガー語を照合し、報告・過去形・否定・先送り・引用だけの入力には提案しなくなる（この絞り込みを止める設定は無い）。audit の期待ルート（`expected_route`）の予測も同じ文で行う。
- **`agent-routing-policy` ルール: 提案が依頼内容と明らかに合わないときは従わず、その旨を 1 行添える**（例外に追加）。
- **BREAKING** **`agent-routing` → `agency-agents`: `specialized-mcp-builder` と `support-executive-summary-generator` を移動**: `subagent_type` は `MCP Builder` / `Executive Summary Generator` からファイル名と同じ `specialized-mcp-builder` / `support-executive-summary-generator` に変わる。`support-executive-summary-generator` は読み取り専用になる。既存プロジェクトでは `orchex install agency-agents --project <path>` を実行しないと、2 つのエージェントが消える。
- **`codex-suggestions` / `antigravity-suggestions`: 相談提案を任意助言として明確化（ADR-060）**: 提案だけを理由に操作を保留・追加相談する必要や、採否を毎回説明する義務はない。`[Resolved Routing]` / `agents.<name>.tool` の指定とスキル固有の委譲義務、相談時の config 解決・sandbox 安全条件は維持する。
- **編集前・Web 調査前の提案を絞り込み、通知の重複を抑制**: Codex は明確な設計パス・契約宣言の変更、Antigravity は query / prompt の比較・選定・移行等の調査意図に限定する。トップレベルの非空文字列の `agent_id` でサブエージェント／インプロセス teammate 内を識別して抑制し、`agent_type` 単独では抑制しない。`session_id` があれば project / worktree 別に同一ファイル・正規化した同一質問への通知を 1 度にする。config・対象範囲・marker のルートは `CLAUDE_PROJECT_DIR` → hook 入力の `cwd` の順で解決し、環境変数が非空ならそのルートを使い、未設定または空の場合だけ `cwd` を使う。状態は `.claude/state/suggestions/` の hash 化した空 marker のみ。状態書き込み失敗時は無出力・exit 0、session 不明時は state を作らない。after-plan の発火条件は変更しない。
- **BREAKING** **`core` / `task-state` / `order` / `handoff`: Plans.md を Project ごとの plan ファイル `.claude/plans/<slug>.md` に分割（ADR-20261027-059）**: `/order --to plans` は発注書ごとに新しいファイルを作り、SessionStart は未完了のファイルだけをファイルごとにまとめて注入する。`.claude/Plans.md` は読まれなくなり（残っていると警告が出る）、移行コマンドは無いので、中の Project を `.claude/plans/<slug>.md` に手で移す。`task-memory.yaml` の `plans_file` は廃止し、codd の既定 scope からも外した。
- **`image-generation`: `image_model` の既定値を `gpt-5.5` から `gpt-6.1-sol` に変更**: `gpt-5.5` が ChatGPT アカウントの Codex で使えなくなり（`model_not_found`）、`/image-gen` が失敗していた。`image-generation.local.yaml` で `image_model: gpt-5.5` を指定している場合は、削除するか `gpt-6.1-sol` に変更する。
- **`codd`: drift の既定の判定範囲を変更（Issue #515）**: relation が `references` / `supersedes` のエッジと、下流が ADR のエッジは既定で drift の対象外になり、空白・空行・Markdown 表の区切り行だけの上流コミットは「上流が変わった」と数えない。従来の対象範囲（全 relation・全 kind）に戻すには `codd.local.yaml` の `drift.relations` に 5 つの relation を全部書き、`drift.exclude_downstream_kinds: []` にする（整形だけのコミットの無視は設定で戻せない）。
- **meta-harness / loop-harness: Docker 内 Claude Code の pin を 2.1.282 に更新**: コンテナ内の Claude が `AGENTS.md` を読めるようになる。
  既存の Docker イメージは再ビルドが必要で、meta-harness の baseline は作り直しになる。
- **meta-harness: 評価・昇格のビルドで `context sync` も実行**: 候補が `templates/context/` を変えると、評価環境と昇格 PR のルート `AGENTS.md` の管理ブロックに反映される。
- **`agent-routing`: Antigravity の既定モデルを `gemini-4-argon-high` に変更**: `cli-tools.yaml` の `antigravity.model` の既定値を `gemini-3.8-flash-high` から `gemini-4-argon-high` に変えた。従来のモデルを使い続ける場合は `cli-tools.local.yaml` で `antigravity.model: gemini-3.8-flash-high` を指定する。
- **`agent-routing`: `cli-tools.yaml` の `antigravity.model_allowlist` を現行の `agy models`（agy 1.3.5）に合わせて更新**: Gemini 4 Argon と Claude Opus / Sonnet 5.5 を追加し、表示されなくなった Gemini 3.1 Pro・Gemini 3.6 / 3.7 Flash・Claude 4.6 系（`claude-sonnet-4-6` / `claude-opus-4-6-thinking`）を外した。`antigravity.model` にこれらを指定している場合は警告が出るので、`agy models` に表示される名前に変更する。
- **`agent-routing`: `ux-reviewer` の基準を WCAG 2.2 AA に更新（Issue #514）**: 2.2 で増えた達成基準（フォーカスの非隠蔽・ターゲットの大きさ 24×24 CSS px・冗長な入力・認証など）で確認する。44×44pt は HIG の推奨値として扱い、未満でも WCAG 違反としては指摘しない。プロジェクトに `DESIGN.md` や design system の文書があれば最初に読み、その基準を優先する。
- **`agent-routing`: `frontend-dev` がプロジェクトの規約を優先（Issue #514）**: Tech Stack（Tailwind CSS / CSS Modules 等）は既定値とし、`AGENTS.md`・`DESIGN.md`・既存コードの規約と食い違う場合はプロジェクト側に従う。
- **`/design`: デザインシステムのトラックに「トークンをコードで持つ」運用を追加（Issue #514）**: Tailwind の `@theme` などで値を持つプロジェクト向けに、値は文書に写さず名前と使い分けだけを書き、入口の `DESIGN.md` 1 ファイルに台帳をまとめる書き方を選べる。従来の `tokens.md` / `CMP-{ID}.md` の書き方はそのまま使える。

### Fixed

- **`audit` / `agent-routing`: 長いプロンプトやコマンドで監査・Jev ルーティングのフックが数秒間止まる問題を修正**: `-` 区切りの語や PEM の BEGIN 行を大量に含んでも待たされなくなり、日本語に直結した接続文字列の認証情報もマスクされる。
- **`audit` / `agent-routing`: 秘密情報のマスキングで伏せ漏れていた形式を伏せるように修正**: JWT 単体、GitHub（`gho_` 等・fine-grained PAT）・GitLab・Slack のトークン、`Authorization: Basic`、`passwd` / `pwd` キーの値、暗号化 PEM と END 行の無い PEM、`+` `/` `=` を含む Bearer が、監査ログと Jev への送信内容に残っていた。
- **`spec-writer` が Codex に作業を委譲できない問題を修正**: `cli-tools.yaml` で `tool: codex` にルーティングされているのに、エージェント定義に `Bash` ツールが無く `codex exec` を呼べなかった。
- **`agent-routing`: 未導入のエージェントを提案しないように修正**: プロジェクトに `.claude/agents` がある場合、定義ファイルが実在するエージェントだけを提案する。
- **`agent-routing`: `researcher` が指定 CLI を試さず直接調査してしまう問題に対する指示を修正**: 解決済みの tool が Antigravity / Codex なら CLI を先に実行し、未試行のまま WebSearch / WebFetch 等へ切り替えないことを明記した。実行失敗時のフォールバック条件と、実効 tool・試行結果・理由の報告も明確にした。`.local.yaml` の上書き、CLI 無効化、成功後の出典確認は維持する。
- **`agent-routing` / `core`: サブエージェントのハンドバックにエージェントルーティングを提案してしまう問題を修正**: `<agent-message>` で始まる入力（サブエージェントの報告・別セッションからのメッセージ）を、タスク完了通知と同じくユーザー入力として扱わない。plan gate も解除しない。
- **`audit`: 監査ログの記録漏れを修正**: `prompt` イベントに入力種別 `input_kind`（`human` / `slash` / `harness`）を記録し、通知やハンドバックの本文では期待ルートを予測しない。`subagent_start` の `ctx.skill` に起動元のスキルを記録する。`subagent_end` の `agent_type` が空のときは起動時の種別で補い、Claude Code の内部エージェント（開始イベントが無いもの）の終了は記録しない。
- **`orchex install` / `setup` で `.codex/config.toml` と `.codex/skills/context-loader/` が配置されない問題を修正**: `codex-suggestions` を後から導入しても初回テンプレートが配置される（既存ファイルは上書きしない）。
- **`image-generation`: `image_model` に sol 系モデル（`gpt-6.1-sol` 等）を指定すると、生成に成功しても失敗と報告される問題を修正**: 保存名が `exec-*.png` になるモデルでも生成した画像を受け取れる。
- **`image-generation`: 並行して動く別の Codex セッションの画像を、自分の生成結果として取り違えることがある問題を修正**: 探索をその実行のセッションのフォルダに限定した。
- **`image-generation`: 画像生成で sandbox を外す範囲を `codex exec` 単体の呼び出しに限定**: これまでは、プロンプトの組み立てや後片付けまで sandbox を外した 1 回の呼び出しで実行されることがあった。今はプロンプトをファイルに書き出してから渡し、それ以外のコマンドは sandbox ありで実行する。

## [0.3.6] - 2026-09-30

### Added

- **`core`: `memory-layers` ルールを追加**: 作業中の状態・決定・気づきを Plans.md / ADR / `AGENTS.md` / auto-memory / claude-mem のどこに書くかを定めた。auto-memory には進行状態を書かず、Codex / Antigravity にも必要な知見は手動の棚卸しで `AGENTS.md` の記述欄へ移す。
- **引数を取る 13 スキルに `argument-hint` を追加**: `/review` や `/task-state` などを入力すると、補完候補に引数の形式と選択肢（例: `[all|code|security|...]`）が表示される。対象は review / task-state / issue-create / order / loop-issue / explain-visually / image-gen / pr-create / issue-fix / reverse / codd-impact / handoff / tdd。
- **`core`: `grasp-check` スキルを追加**: AI が書いた計画・差分・PR を人間が自分の言葉で説明し、AI が人間に見せない採点基準と照合して「抜けている観点の種類」と「どこを読めば分かるか」だけを返す。問いは選択肢にせず 1 問ずつ出し、答えは人間が説明したあとにだけ開示する。説明は保存しない。`/order` と `/pr-create` は、Issue に出した発注書や大きい・重要な箇所に触れる差分のときに `/grasp-view` → `/grasp-check` を 1 行で案内する（警告のみ）。

### Changed

- **Codex の既定モデルを `gpt-6.1-sol` に更新**: エージェントルーティング（`codex.model` / `codex.model_allowlist`）、設定読込失敗時のフォールバック、新規導入用 `.codex/config.toml` テンプレートを同じモデルに揃えた。
- **配布する AGENTS.md の作業ルールに過剰実装を防ぐ判断手順を追加**: 書く前に既存コード → 標準ライブラリ → 導入済みの依存の順で探す、依頼や受け入れ条件に必要ない抽象化・依存・ボイラープレートを足さない、など 4 項目。`code-reviewer` のチェックリストにも過剰実装の観点を追加。
- **BREAKING** **`core`: `explain-visually` を `grasp-view` に改名**: `/explain-visually` は `/grasp-view` になり（`/grasp-check` と対になる名前）、HTML の出力先は `.claude/docs/grasp-view/` に変わる。旧名の互換スタブは置かない。
- **BREAKING** **`core`: `grasp-view` の環境変数を改名**: `EXPLAIN_VISUALLY_CHROME` → `GRASP_VIEW_CHROME`、`EXPLAIN_VISUALLY_BASE` → `GRASP_VIEW_BASE`。旧名は読まないので、設定している場合は新しい名前に変える。
- **`codd`: validate-precommit hook が scope 内のファイルだけを一時展開するようになった**: `git commit` のたびにリポジトリ全体を一時ディレクトリへ展開していたのをやめ、`scope` / `code_scope` に一致する index エントリだけを展開する。大きなリポジトリやモノレポで commit 時の検証が速くなる。project 配下に symlink があるとき、または scope のパターンに ASCII 以外の文字が含まれるときは、従来どおり全体を展開する。
- **`codd`: validate-precommit hook が解釈できない `git commit` のオプションを再現困難として扱うようになった**: commit の内容に影響しないと分かっているオプション以外を含む場合や、コマンドを解析できない場合は、`-a` の未ステージ変更を再現せず、エラー時のメッセージに注記を付ける。`git commit$(...)` のような書き方や改行で区切った複合コマンドも検出する。
- **`loop-issue` / `handoff` / `image-generator`: スクリプトを `AI_ORCHESTRA_PYTHON` の Python で起動するようになった**: `loop_step.py`・`handoff.py`・`check_image_gen_enabled.py` を hook と同じ `"${AI_ORCHESTRA_PYTHON:-python3}"` で起動する。`PATH` の `python3` に pyyaml が無い環境でも、`image-generator` が `codex.enabled: false` を無視して画像生成を始めることがなくなり、`/loop-issue` が止まらず、`/handoff` が Codex の起動コマンドを作れる。
- **`orchex init` 等: `AI_ORCHESTRA_PYTHON` を自動設定しなかったときの警告に、手動設定の候補パスを表示する**: clone を uv tool / pipx の venv へ editable で入れた構成で、その venv の Python が使える場合に限る。値は書き込まない。

### Removed

- **BREAKING** **`core`: Plans.archive.md と SessionStart の自動アーカイブを廃止（ADR-058）**: SessionStart は Plans.md を書き換えなくなり、完了した Project も Decisions / Notes も Plans.md に残る。`/order --from-plans` は Issue に引き渡した Project を Plans.md から取り除くだけにした。既存の Plans.archive.md は不要なら手動で削除する。`core` の `ac_parser.py` から、完了検出専用だった `ac_section_ranges` / `phase_has_unchecked_ac` も削除した。

## [0.3.5] - 2026-09-27

### Added

- **`order` スキルを追加（ADR-056）**: 対話で確定した計画を発注書（Goal / Context / Out of Scope / Constraints / Open Questions + Phase の受け入れ条件と Tasks）に固めて 1 回提示し、承認後に Plans.md か GitHub Issue のどちらか 1 か所に書く。`--from-plans` で Plans.md の Project を Issue に引き渡し、Plans.archive.md に移す。Issue 化の前に Open Questions の解消を求める。
- **`development-workflow` ルールを追加（ADR-056）**: 発注書と実行エンジン（/goal / Codex 直接 / loop-issue / TAKT / issue-fix）の使い分け、状態の置き場、PR を出す工程の適用範囲を配布ルールとして明文化。`issue-create` に `/order` 連携モード（渡された本文と受け入れ条件をそのまま使い、聞き直さない）を追加。`/order --from-issue N --to plans` で Issue を Plans.md へ引き渡すこともできる。
- **`core`: Plans.md v2 — Project 直下に発注書の節（Goal / Context / Out of Scope / Constraints / Open Questions）を書けるようにした（ADR-056）**: SessionStart のサマリーに Goal の先頭 1 行と Open Questions の件数が加わり、節内の行はタスクとして数えない。`orchex init` の雛形と `/task-state init` は v2 形式を生成し、`add-phase` は `--ac` で合意済みの受け入れ条件を受け取る。`/handoff` の引き継ぎファイルに `## Order`（Goal / Context / Constraints）が入り、Codex の起動例を `codex "$(cat <file>)"` に直した。既存形式の Plans.md はそのまま動く。

### Changed

- **`handoff`: Codex の起動コマンドをスクリプトが生成し、設定が不正なら出さない（ADR-056）**: `handoff.py` が `cli-tools.yaml`（+ `.local.yaml`）から `codex -C <project> --model <m> --sandbox <s> "$(cat <file>)"` を引用込みで組み立てる。`codex.enabled` が true でない、`codex.sandbox.implementation` が `workspace-write` でない、`codex.model` に安全でない文字がある場合はコマンドを出さず理由を示す。引き継ぎファイルの保存先、統合ブランチ上かどうか、未追跡ファイルの一覧も出力に加えた。
- **`agent-routing`: 実装エージェントが書き込めないルーティングでは編集せずに止まるようにした（ADR-056）**: `tester` / `backend-python-dev` / `backend-go-dev` / `frontend-dev` / `ai-dev` は、`[Resolved Routing]` が `antigravity`、または `codex` + `read-only` のとき、自分の Edit / Write に切り替えず、設定の見直しが必要と報告して終了する。`/tdd` はその報告を受けてユーザーに知らせる。
- **`issue-fix`: レビューを `/review`、PR 作成を `/pr-create` に委譲（ADR-056）**: Phase 4 は独自のレビュアー選定をやめて `/review` を実行し、設計書との突合や指摘検証も `/review` と同じになった。Critical は Phase 2 に戻る扱いのまま。PR 作成は `/pr-create --issue N` を呼ぶ。`/review` が無い環境（quality-gates 未導入）では従来どおり `skill-review-policy` のレビュアーで確認する。
- **Codex の既定モデルを `gpt-6-sol` に更新**: エージェントルーティング、設定読込失敗時のフォールバック、新規導入用 `.codex/config.toml` テンプレートを同じモデルに揃えた。meta-harness の `codex.model_allowlist` も `gpt-6-sol` に置き換えた。
- **`essential` プリセットに `git-workflow` を追加（ADR-056）**: `/preflight` / `/startproject` の代わりになる `/order` と `development-workflow` ルールを essential でも使えるようにした。`/issue-create` `/issue-fix` `/pr-create` `/review-respond` も入る。既存の導入先は `orchex install git-workflow` で追加する。
- **`review`: 設計書があるプロジェクトでは `spec-reviewer` を必ず選ぶ（ADR-056）**: `docs/requirements/` `docs/architecture/` `docs/screens/` `docs/api/` `docs/database/` に設計書があり `.md` 以外を変更したとき、`/review` のスマート選定に `spec-reviewer` を加え、関係する設計書を渡して実装との突合をさせる（廃止した `/startproject` Phase 7 の突合を移した）。
- **BREAKING** **`core` / `codex-suggestions`: 指示書を `AGENTS.md` の 1 本にし、`CLAUDE.md` の配布をやめた**: Claude Code（2.1.277 以降が必要）・Codex CLI・Antigravity CLI が同じ `AGENTS.md` を読む。`AGENTS.md` はプロジェクト固有の記述欄と末尾の `ai-orchestra` 管理ブロックからなり、管理ブロックは `orchex context sync` / `install` / `init` の実行時にだけ最新化される（SessionStart の自動同期では更新されない）。移行: `context sync` で旧生成物（生成マーカー入り）の `CLAUDE.md` は削除され、`AGENTS.md` は新しいテンプレートに置き換わる（元ファイルは `.claude/state/legacy-context/` に退避）ので、プロジェクト固有の記述を git 履歴から記述欄へ移す。手書きの `CLAUDE.md` は警告して残すので、内容を `AGENTS.md` に移して削除する（残っていると Claude Code は `AGENTS.md` を読まない）。
- **`tdd`: すべてのフェーズをサブエージェント委譲に統一（ADR-056）**: `agents.<name>.tool` が `claude-direct` でもオーケストレーターがインラインで実装・リファクタしなくなった。Red / Green / Refactor はそれぞれ `tester` / `$IMPL_AGENT` への `Task` 委譲で行い、実行ツールは hook の `[Resolved Routing]` が決める。
- **`AGENTS.md` で Codex / Antigravity の役割を固定しなくなった（ADR-056）**: 「担当外（Claude Code が実行）」と Antigravity 側の担当表を外し、Codex は呼び出し方と依頼内容で 3 つの実行モードを切り替える（相談: `codex exec` read-only で分析のみ / 委譲実装: Claude Code の実装エージェントからの `codex exec` workspace-write で委譲範囲を編集、commit なし / 発注書実装: 引き継ぎファイル・TAKT・直接起動で発注書の範囲を編集・テスト）。状態の更新先は発注書の形で決まる（引き継ぎファイルなら Plans.md、TAKT なら TAKT のレポート）。実行先の決定は `cli-tools.yaml` のルーティングに一本化。既存導入先は `orchex context sync` で `AGENTS.md` の管理ブロックに反映される。
- **BREAKING** **`quality-gates` / `audit`: quality-gates の機能フラグを `audit-flags.json` から分離（Issue #153）**: quality-gates の設定は `.claude/config/quality-gates/quality-gates.json` / `quality-gates.local.json` に移った。`audit-flags.local.json` に書いていた `quality_gate` / `context_optimization` / `evaluation_set_check` / `paths.state_dir` は読まれなくなるので `quality-gates.local.json` へ移す（SessionStart に案内が出る）。
- **`agent-routing`: Antigravity の既定モデルを `gemini-3.8-flash-high` に変更**: `cli-tools.yaml` の `antigravity.model` の既定値を `gemini-3.1-pro-high` から `gemini-3.8-flash-high` に変えた。従来のモデルを使い続ける場合は `cli-tools.local.yaml` で `antigravity.model: gemini-3.1-pro-high` を指定する。
- **`agent-routing`: `cli-tools.yaml` の debugger の sandbox 既定値を `read-only` に変更**: `agents.debugger.sandbox` が `workspace-write` のまま残っていたのを、Edit を持たない分析役に合わせて `read-only` にした。`.local.yaml` で debugger の tool を `codex` に切り替えている場合の sandbox 指定が変わる。tool の既定値（`claude-direct`）は変わらない。
- **`agent-routing`: `cli-tools.yaml` の `antigravity.model_allowlist` を現行の `agy models` に合わせて更新**: Gemini 3.6 / 3.7 / 3.8 Flash を追加し、`agy models` に表示されなくなった Gemini 3.5 Flash、接尾辞なしの `gemini-3.1-pro`、名前が変わった Claude 4.6 系の旧スラッグ（`claude-4.6-sonnet-thinking` / `claude-4.6-opus-thinking`）を外した。`antigravity.model` にこれらを指定している場合は警告が出るので、`agy models` に表示される名前（例: `claude-sonnet-4-6`）に変更する。
- **`handoff`: 引き継ぎファイルの Codex 向け指示を強化**: base ブランチ上なら feature ブランチを先に作る、パス単位でステージし `git add -A` を使わない、`.claude/Plans.md` / `.claude/handoffs/` をステージしない、Acceptance Criteria は verify / judge を確認した後にだけチェックする、を明記。起動コマンドには `cli-tools.yaml` の model / sandbox を適用し、`codex.enabled: false` なら案内しない。

### Removed

- **BREAKING** **`core`: `/preflight` と `/startproject` を削除した（ADR-056）**: 対話（grill-me 等）→ `/order` → 実行エンジン（`/goal` / Codex 直接 / `/loop-issue` / TAKT）の流れに置き換える。配布先のスキルは次回の同期（facet build）で消える。代わりの `/order` と `development-workflow` ルールは `git-workflow` パッケージにある（`essential` プリセットに追加。Changed 参照）。`codex-system` スキルの references 5 件（agent-prompts / code-review-task / delegation-patterns / refactoring-task / troubleshooting）も削除した。

### Fixed

- **`handoff`: 案内していた Codex の起動コマンドが動かなかった**: `codex -c <file>` は config 上書き用で引き継ぎファイルを渡せない。`codex --model <model> --sandbox <implementation sandbox> "$(cat '<file>')"`（`cli-tools.yaml` の実効値）で新規セッションのプロンプトとして渡す案内に直した。
- **`codex-suggestions`: プロジェクト外のファイルへの書き込みで `[Codex Suggestion]` が出なくなった**: scratchpad やメモリなどプロジェクト外への Write/Edit でも、内容の長さやパス中の `config` だけで提案が出ていた。プロジェクトルート（`CLAUDE_PROJECT_DIR` → `cwd`）の外を指すパスは対象外にした。
- **`agent-routing` / `core`: `.local.yaml` のルーティング上書きがサブエージェントに効かないことがある問題を修正（Issue #453）**: サブエージェント起動前に hook が base と `.local.yaml` をマージした設定から tool / sandbox / model を解決し、`[Resolved Routing]` として渡すようにした。`codex.flags` に `--full-auto` や `--sandbox` など sandbox を上書きするフラグがある場合や、sandbox が `read-only` / `workspace-write` 以外の場合は Codex を使わない。
- **`core`: `explain-visually` の `template.html` を prettier で整形しても図が描画されるようになった**: 整形で inline script の中身が変わり、CSP のハッシュと一致しなくなって Mermaid の描画とページ高さの報告がブロックされていた。script 2 本を `prettier-ignore` で整形対象から外した。整形済みの template.html をコミットしているプロジェクトは、次回 sync 後の template.html をコミットし直す。
- **`codex-delegation` / `codex-system` / エージェント定義: Codex 呼び出し例を、プロンプトの書き出しと `codex exec` の 2 回の Bash に分けた（Issue #463）**: 例どおりに実行しても sandbox を外すのが `codex exec` の呼び出しだけになる。`audit` の `cli_call` もこの形式の prompt を記録する。
- **`quality-gates`: Bash で grep / rg / find を使ったときの案内が、Grep / Glob ツールのないセッションでも従える内容になった（Issue #463）**: 専用ツールがない場合に Bash だけで出力を絞る方法（`-c` / `-l` / `| head -n N` 等）を併記する。
- **`codex-suggestions`: 既存ファイルの Edit で `[Codex Suggestion]` の理由が「Creating new file with significant content」と出る問題を修正（Issue #463）**: Edit と既存ファイルへの Write では別の理由文を出す。発火条件は変わらない。
- **pip / uv tool / pipx でインストールした `orchex` で `facet build` が失敗する問題を修正（Issue #399）**: 配布物に `facets/` が同梱されておらず、`facet build` は「compositions が見つかりません」で失敗し、SessionStart の自動ビルドはスキル・ルールを生成しないままスキップしていた。修正版に更新（`uv tool upgrade orchex` など）すると直る。
- **hooks の誤注入・誤提案を修正**: バックグラウンド起動したサブエージェントの起動情報が後続サブエージェントに注入される、プロジェクト外のファイルが変更ファイルとして記録される、バックグラウンドタスクの完了通知に `[Agent Routing]` が出る、`Plans.md` を含むだけのプロンプトで `[Codex Review Suggestion]` が出るに加え、planner のバックグラウンド起動で plan gate が立つ・完了通知で plan gate が解除される、の計 6 件（#452）

## [0.3.4] - 2026-09-25

### Added

- **`loop-harness`: `/loop-issue`（LP-1）の `wait_external_review` 手順書を現行 `loop_driver` の実装（Issue #213 / #235 / #424）に追従（Issue #426）**: pre-rebaseline drain・addressed 解決・最終合否の手順を明文化した。あわせて `wait_external_review` の proposal に `params.pr_review`（反復 head と resolve 再試行候補のスナップショット）を追加し、`journal_addressed_findings_outcome` を公開 API にしたので、オーケストレーターが state.json を直接読まずに手順を実行できる。
- **`loop-harness`: LP-2 常駐 scheduler が Docker daemon 未起動のときは worker を起動せず待機するようになった（Issue #436）**: `lp2.isolation.execution_backend: docker` の環境で、ポーリングごとに daemon の疎通を確認し、利用不可の間は spawn / 再起動を見送る。これまではログイン直後など daemon 起動前に worker が起動し、20 秒で `infrastructure_failure_exhausted` になって人手の `resume` が必要だった。
- **`loop-harness`: LP-2 常駐 scheduler 配下の `failed` / `stopped` ループを `loop_step.py resume --reset-counters --release-for-scheduler` で再開できるようになった（Issue #437）**: lease を失効状態で残して scheduler の次のポーリングで自動 attach させる。loop worktree に未コミット変更が残っている場合は拒否する。これまでは LP-1 用の `resume` しかなく、最大 1 時間 attach されないうえ、再開のたびに infrastructure_failure ガードを 1 消費していた。
- **`quality-gates`: `code-comments` / `code-naming` スキルを追加**: コード・テスト・コミットログ・コードコメントの書き分けと、識別子（変数・関数・クラス等）の命名を、実装時やコミットメッセージ作成時に参照できるようになった（[keitakn/engineering-skills](https://github.com/keitakn/engineering-skills) より移植、MIT）。
- **`core`: `explain-visually` スキルを追加**: 実装計画・ブランチ差分・PR・Issue・`/review` 結果を、図解付きの HTML ページ（`.claude/docs/explain-visually/` 配下）にして開けるようになった。Google Chrome が必要（描画検証を通ってから開く）（[keitakn/engineering-skills](https://github.com/keitakn/engineering-skills) より移植、MIT）。
- **`loop-harness`: push 後に外部レビュアーへ再レビューを要求するコメントを自動投稿できるようになった（`pr_review.retrigger_comment`、Issue #274）**: GitHub Codex 連携のように push だけでは自動的に再レビューしない外部レビュアーを使う場合に設定すると、Maker の修正 push 直後にそのコメント（例: `"@codex review"`）を自動投稿する。既定は無効（未設定）で、既存プロジェクトの挙動は変わらない。

### Changed

- **`facet build` が生成 Markdown を prettier で整形するようになった**: `.claude/skills/**/SKILL.md`・`.claude/rules/*.md`・`.agents/skills/**/SKILL.md` と `references/*.md` が、生成時点で prettier 整形済みになる。これまでは生成物が未整形だったため、エディタの保存時整形や `lint-on-save` hook が触った瞬間にテーブル整列や frontmatter の折り返しで全文差分が発生していた。prettier が解決できない環境では警告を出して未整形のまま生成を続行する（`facet build` は失敗しない）。この変更により、導入済みプロジェクトでは次回 sync 時に生成物へ一度だけ整形差分が出る。
- **`loop-harness`: Docker 隔離の broker 既定値（`budget_usd`/`max_requests`/`max_total_tokens`/`max_upstream_bytes`）を実測に基づき引き上げ（Issue #405）**: 従来の既定値では Claude Code の最初のリクエストの時点でコスト上限見積りを超え、Maker/Checker の LLM 層が全リクエスト拒否されて起動不能になっていた。既定値を上書き済みのプロジェクトは影響しない。その後の実 Issue での常駐観察で `budget_usd: 25.0` でも Maker が完走しなかったため、`budget_usd` の既定値を `50.0` に再較正した（Issue #435）。

### Removed

- **BREAKING** **`cocoindex` パッケージと `orchex proxy stop` / `orchex proxy status` を削除（ADR-20260924-054）**: 意味検索 MCP サーバー cocoindex-code の自動プロビジョニングと mcp-proxy 管理を廃止した。実測（Opus / Haiku で計 80 回の A/B）で、Grep 中心の探索と比べて正解率の向上がなく、コストだけが増えたため。
  - 移行: 導入済みプロジェクトでは、次回の SessionStart 同期が `installed_packages` から `cocoindex` を外し、登録済みの cocoindex hook と同期済みの `cocoindex.yaml` も削除する（配布後に編集していた場合は残し、その旨を表示する）。更新時点で起動中のセッションは一度再起動する。
  - 移行: `.mcp.json` / `.codex/config.toml` / `.gemini/settings.json` の `cocoindex-code` エントリと、`.cocoindex_code/` の索引は自動では消えないので手で削除する。proxy モードで mcp-proxy を起動していた場合、`proxy.idle_timeout` が有効なら接続が無くなった時点で自動停止するが、0 以下で無効にしていた場合はプロセスを手で停止する（`orchex proxy stop` は使えなくなる）。
- **BREAKING** **`tmux-monitor` パッケージを削除**: tmux でサブエージェントを監視する opt-in パッケージの配布を終了した。`orchex install tmux-monitor` は使えなくなる。
  - 移行: 導入済みプロジェクトでは、次回の SessionStart 同期が `installed_packages` から `tmux-monitor` を外し、登録済みの tmux-monitor hook も削除する。同期前に読み込まれた旧 hook はスクリプト不在で失敗し `Agent` / `Task` の呼び出しをブロックしうるため、更新時点で起動中のセッションと更新後の最初のセッションは一度再起動する。
  - 移行: tmux-monitor が作成した tmux セッション（`claude-*`）と、`/tmp/claude-session-info/`・`/tmp/claude-shared-*` の一時ファイルは自動では消えない。tmux サーバーの終了や OS の再起動で消えるが、残っていれば `tmux kill-session -t <名前>` と手動削除で片付ける。

### Fixed

- **`quality-gates`: `lint-on-save` が `package.json` の無いリポジトリで `✗ prettier: ERR_PNPM_RECURSIVE_EXEC_NO_PACKAGE` を出し続け、整形されない問題を修正**: ランチャー（pnpm / npm / yarn / npx）が「ツールが無い」ことを示して失敗した場合は次の候補へ進むようになり、PATH 上に導入した prettier 等で整形される。あわせて `npm exec` / `npx` が未導入のツールを暗黙に最新版取得したり、オフライン時に registry への再試行で待たされたりしないようにした（これまでは `biome` で Biome とは無関係な同名パッケージが取得されることがあった）。
- **`loop-harness`: 修正 push 直後に外部レビュアーの再レビューを待たずにループが成功終了することがある問題を修正（Issue #442）**: GitHub API が push 前の head を返す数秒間に反復 head を記録してしまい、旧 head への既存レビューを今回の反復のものとみなしていた。push した SHA が API に反映されるまで待ってから記録するようになった。
- **`loop-harness`: `claude -p` が異常終了したときの診断 artifact を拡充（Issue #444）**: stdout / stderr の保存量を 8 KB から 256 KB に引き上げ、エラーイベント行を `claude_<kind>_errors.jsonl` として別途保存する。API エラーの後にツール出力が続いても原因が artifact に残る。
- **`loop-harness`: 同一プロジェクトで複数の loop definition の scheduler を並行稼働させたとき、他 definition の orphan ループを誤って採用する問題を修正（Issue #440）**: 各 scheduler は自分の definition のループだけを再起動・回復するようになった。単一 definition 運用では挙動は変わらない。
- **`docker-runtime`: broker が Claude Code の `count_tokens` リクエストを常に 431 で拒否していた問題を修正（Issue #445）**: `token-counting-2024-11-01` beta を許可した。
- **`loop-harness`: Docker 隔離の Maker が `budget_usd` の半分弱で `run budget exhausted` になり停止する問題を修正（Issue #432）**: broker の入力トークン見積りに使う `lp2.isolation.broker.input_bytes_per_token`（既定 `3`）を追加し、broker へ渡すようになった。これまでは 1 byte = 1 token で見積もられ、セッション後半のリクエストが実際の数倍のコストと評価されて予算の半分弱で全リクエストが拒否されていた。`budget_usd` を上書き済みのプロジェクトも、この既定はそのまま適用される。
- **`loop-harness`: `print-launchd` / `print-cron` が生成する常駐テンプレートが最小 `PATH` で起動し、`gh` / `docker` を解決できず discovery が黙って失敗する問題を修正**: テンプレートに生成時のシェルの `PATH` を埋め込むようになった（launchd は `EnvironmentVariables.PATH`、cron は行頭の `export PATH=...;`）。既に登録済みの plist / crontab は再生成して差し替える。
- **`loop-harness`: LP-2 の Maker/Checker が現行 Claude Code CLI で起動前に失敗する問題を修正（Issue #401）**: `claude -p` の prompt 引数を `--add-dir`（可変長オプション）の直後に置くと、prompt がディレクトリ引数として飲み込まれ非ゼロ終了していた。`--add-dir` 群と prompt の間に `--` terminator を挿入して分離した。
- **`loop-harness`: Docker 隔離の Checker 機械検証が一時リポジトリへの `git init` で失敗する問題を修正（Issue #409）**: `GIT_DIR`/`GIT_WORK_TREE` がコンテナ全体の環境変数として export されていたため、`pytest` がテスト内で作る一時 git リポジトリへの `git init` がすべて action 自身の ephemeral リポジトリへ誤って向いていた。これらは Maker/Checker の `claude -p` 実行にのみ渡すよう変更し、機械検証（`docker exec`）では一切見えなくした。またコンテナの `TMPDIR` を exec 可能な別 tmpfs に向け、一時ディレクトリに置かれる実行可能ファイルが動作するようにした。
- **`loop-harness`: Checker LLM レビュー結果の解析失敗が原因不明の `infrastructure_failure` に丸め込まれる問題を修正（Issue #410）**: レビュアーの応答が ```json フェンス付きだった場合でも寛容に抽出するようにし、それでも解析できない場合や `claude -p` プロセス自体が失敗した場合は raw stdout/stderr をアーティファクトとして保存するようになった。broker のコスト超過等で Maker/Checker が失敗した際も、broker の `--print-metrics` サマリーが実行ログへ記録される。
- **hook の起動が `PATH` 上の `python3` に依存しなくなった（Issue #343）**: `settings.local.json` に登録される hook コマンドは `"${AI_ORCHESTRA_PYTHON:-python3}"` 経由になり、`orchex init` / `setup` / `install` / `enable` が `~/.claude/settings.json` の `env.AI_ORCHESTRA_PYTHON` に現在のインタプリタを設定する。バージョンマネージャ未適用のログインシェルで hook が起動されても、想定外のインタプリタに落ちて失敗することがなくなった。既存導入プロジェクトは `orchex init --project .` を 1 度実行すると、hook コマンドの表記移行とインタプリタの設定が同時に行われる（実行するまでは従来どおり `PATH` の `python3` で解決される）。別のインタプリタを使う場合は `env.AI_ORCHESTRA_PYTHON` を書き換え、`PATH` の `python3` へ戻す場合はこのキーを削除する。設定値でインタプリタを起動できなくなった場合は `orchex init` / `setup` の再実行で修復される。なお worktree やプロジェクト直下の venv、`AI_ORCHESTRA_DIR` の外に置いた venv など、消えると hook だけが道連れになる場所の Python は恒久設定へ書き込まず、警告のうえ従来どおり `PATH` の `python3` で起動される（`pip` / `pipx` / `uv tool` で orchex 自体を venv へ入れた場合は、`AI_ORCHESTRA_DIR` も同じ venv 内にあるため対象外）。
- **`codex-harness`: hook スクリプトが `AI_ORCHESTRA_PYTHON` で起動インタプリタを指定できるようになった（Issue #345）**: `.codex/hooks.json` は各 hook を `python3 <path>` というリテラルコマンドで起動するため、`PATH` 上の `python3` が想定と異なるインタプリタに解決される環境（バージョンマネージャ未適用のログインシェル等）では hook が黙って動作しない懸念があった。`AI_ORCHESTRA_PYTHON` を設定すると hook はそのインタプリタへ自動的に切り替わる（未設定時は従来どおり動作は変わらない）。`codex_run.py` / `codex_review.py` は `codex exec` 実行時に自身のインタプリタを `AI_ORCHESTRA_PYTHON` として自動的に子環境へ渡すため、この 2 スクリプト経由の利用では追加設定不要（対話 TUI や直接の `codex exec` 呼び出しでは自動注入されないため、必要な場合は自分で export する）。実行パス同士（symlink の realpath ではなく）を比較して切替判定するため、venv の `bin/python` のようにベース interpreter への symlink になっている場合でも意図通り切り替わる。
- **`loop-harness`: Docker 隔離の Checker 機械検証がコンテナ内 Python 3.11 で collection error になる問題を修正（Issue #402）**: scenario image の Python を 3.12 系にし、`requires-python = ">=3.12"` を満たすようにした。
- **`loop-harness`: Docker 隔離の Maker が残す `.ruff_cache`（0600）で後続 Checker が起動拒否される問題を修正（Issue #407）**: action コンテナ起動時に `RUFF_CACHE_DIR` をコンテナ tmpfs へ向けるようにした。
- **`loop-harness`: driver が同名ブランチの閉じた PR を再利用してレビュー待ちのまま止まる問題を修正（Issue #274）**: 既存 PR の検出で `state` を確認するようにし、CLOSED/MERGED な PR（過去実行の Draft PR 等）は「PR が存在しない」扱いにして新規作成するようにした。
- **`loop-harness`: Codex の指摘なしレビュー（要約コメントの Completed）を完了として認識せずタイムアウトしていた問題を修正（Issue #347）**: `chatgpt-codex-connector[bot]` が指摘なしのときに投稿する PR 要約コメントの `Completed` 状態を外部レビュー完了として扱うようにした。あわせて、この要約コメント自体が phantom finding として誤インポートされないようにし、2 回目以降の push（再レビュー）で同じコメントが編集される場合でも完了を検知できるようにした。
- **`loop-harness`: Claude Code が環境変数で注入する git 設定（`GIT_CONFIG_COUNT` 等の `safe.directory`）や `GIT_CONFIG` がホスト側 git 呼び出しへ漏れていた問題を修正（Issue #274）**: Maker/Checker の ephemeral リポジトリ準備時に、これらの環境変数を明示的に除去するようにした。
- **`loop-harness`: Maker Bash ガードが `GIT_CONFIG_PARAMETERS`・素の `GIT_CONFIG=`・攻撃者制御 config ファイルを指す `GIT_CONFIG_GLOBAL=`/`GIT_CONFIG_SYSTEM=` による git 設定注入を検知していなかった問題を修正（Issue #422）**: `maker_bash_guard.py` の SEC-MED deny 規則を拡張し、`GIT_CONFIG_KEY_*`/`GIT_CONFIG_VALUE_*`/`GIT_CONFIG_COUNT` に加えて `GIT_CONFIG_PARAMETERS`・`GIT_CONFIG=<path>`・`GIT_CONFIG_GLOBAL=<path>`/`GIT_CONFIG_SYSTEM=<path>`（インライン代入）も拒否するようにした。これらは git を任意 config ファイルへ向けて alias/insteadOf/credential.helper を注入する経路。`GIT_CONFIG_NOSYSTEM`（system config 無効化のみのトグル）と小文字の通常シェル変数（`git_config=`。大文字のみ照合）は誤検知しない。あわせて bash が再結合する `\`+改行 の行継続で分割した形（`GIT_CONFIG_GLO\<改行>BAL=…` 等）も照合前に結合して検知するようにした。さらに、環境を丸ごと消去する `env`（`-i`/`-`/`--ignore-environment`/`-S` 等のワイプ手段を個別にパターン化するのをやめ、`env`/`exec` という単語自体と `--config-env` という文字列自体をコマンド中のどこにあっても拒否する fail-closed 方式に転換。`/usr/bin/env` のようなパス修飾形や `setpriv`/`sudo`/`su`/`runuser`/`chpst`/`unshare`/`nsenter`/`busybox` などの同系統ラッパーも対象に含む）と `git --config-env=` も新たに拒否するようにした（`.env`/`--env-file`/`printenv`/`find ... -exec` 等の正当な用途は誤検知しない）。
- **`loop-harness`: `resume --reset-counters` 後の PR レビュー反復が、未対応の critical/high 指摘を無視して成功終了する問題を修正（Issue #424）**: `resume()` は反復カウンタをリセットするだけで未解決の指摘自体は消さないため、次の一手は再度 Maker に修正させるようにし、外部レビュー完了判定も永続化された未解決の critical/high を対象に含めるようにした。
- **`loop-harness`: 失敗で Draft 化した PR が resume 後の成功終了で Draft のまま残る問題を修正（Issue #425）**: `exit_failure` で Draft 化された PR は、その後 `resume()` を経て最終的に成功しても Draft のままだったため、成功終了時に自動で Ready へ戻す（`gh pr ready`。push は伴わない）ようにした。

## [0.3.3] - 2026-08-20

### Added

- **`meta-harness`: シナリオに graded checks（段階評価）を導入し skill target の品質分解能を実現（Issue #364、ADR-20260814-050）**: シナリオ YAML に `graded:` 配列（機械 oracle のみ）を新設し、gate（`critical:`、実行成立性）と graded（出来栄えの段階評価）を分離できるようになった。graded 宣言シナリオの `quality_score` は graded checks の pass 率 × 100 で算出され、self-report penalty は記録のみで quality には反映されない。graded 未宣言シナリオは従来の算出式のまま。routing-config 候補等の regression 評価では graded の fail も suite fail として扱う（regression strict mode）。`skill:issue-fix` の 2 シナリオを gate 1 項目 + graded 3 項目に転換した。
- **`meta-harness`: broker 入力 token 換算と scenario token 上限の設定を追加**: 新しい `evaluate.isolation.broker.input_bytes_per_token`（既定 3）で request body の bytes/token 換算を調整でき、scenario の `budget.max_total_tokens` で run ごとの累積 token 上限を上書きできる。
- **`quality-gates`: README.md を追加**: パッケージの責務・hook 一覧・設定キー（`quality_gate.*`）を、独自 README を持つ他パッケージと同様の形式でまとめた。
- **`codd`: scan/validate の hook 自動配線（Issue #95）**: manifest の hooks 宣言により、導入先の `.claude/settings.local.json` へ PostToolUse（編集後 scan）と PreToolUse（`git commit` 検出時 validate）が自動登録されるようになった。実動作は `codd.yaml` の新キー `hooks.scan_on_edit`（既定 `false`）/ `hooks.validate_on_commit`（`off` / `warn` / `block`、既定 `warn`）で制御し、codd 未初期化のプロジェクトでは no-op。**既定値 `warn` のため、codd 導入済みプロジェクトは次回 sync 以降、Claude Code 経由の `git commit` ごとに `codd validate` が自動実行され、error があれば警告が表示される（ブロックはしない。`validate_on_commit: off` で無効化可）。** ガード対象は Claude Code 経由の commit のみ（実 git pre-commit hook の配布は行わない）。

### Fixed

- **`meta-harness`: loop の収束判定が品質改善の連続中にも成立し得た欠陥を修正（Issue #364）**: `converged` 判定の比較基準を、候補自身を含めた後の best ではなく候補を含む前の best に変更し、best を更新した候補が常に距離ゼロと評価されて空虚に収束停止する問題を解消した。
- **`agent-routing`: `codex.flags` の既定値から `--full-auto` を除去**: 現行 codex CLI の `codex exec` が `--full-auto` を未知引数として拒否するため、config-driven に組み立てた Codex 呼び出しが必ず失敗していた問題を解消した。既定値は空文字となり、必要な場合は `.claude/config/agent-routing/cli-tools.local.yaml` で `codex.flags` を明示的に上書きできる。
- **`meta-harness`: rubric judge の成果物欠落と決定論的失敗を正しく分類（Issue #362）**: rubric がファイル名を明示しなくても候補の最終応答を必ず判定材料に含め、取得できない artifact は judge に明示し、必須証拠がすべて欠落した場合は追跡可能な check `fail` とする。一過性の judge 失敗は診断の有無にかかわらず 1 回再試行し、turn 上限・認証・quota などの決定論的失敗は即時確定する。
- **`meta-harness`: 重量級 scenario が broker の token 予算を早期枯渇する問題を修正（Issue #356）**: request body の byte 長を token 数として 1:1 計上していた事前判定を、安全余裕付きの換算見積りへ補正した。残余超過時の fail-closed な拒否と latch は維持する。
- **`meta-harness`: holdout シナリオ `add-phase-direct-call-confirms-ac-holdout` が noop baseline でも約 50% の確率で fail し holdout ゲートを閉塞する問題を修正（Issue #353）**: 非対話評価環境なのに「ユーザーへの明示的質問」を要求する rubric と、prompt の「返答を待たず制約をレポートに書いて進めよ」という指示の矛盾を較正した。prompt は final report 内での質問明示を義務化し、rubric は AC 判断のユーザーへの返還（直接質問または未決定・ユーザー判断待ちの明示)を pass 条件としつつ、AC の捏造・提案（ドラフト含む）・要不要の自己断定は引き続き fail にする。noop baseline の実機評価 2 回連続 3/3 pass で決定論化を確認済み。
- **`meta-harness`: rubric_judge が一過性のインフラ要因で verdict=error になる問題を緩和し、失敗理由を追跡可能にした（Issue #354）**: judge（claude --bare）が非ゼロ終了した場合のエラーメッセージに stderr に加えて stdout の抜粋も記録されるようになった（従来は stdout が破棄され、stderr が空だと原因追跡不能だった）。また judge を実行できなかった場合（judge unavailable）に限り同一 backend で 1 回だけ自動リトライする。rubric の pass/fail 判定はリトライせず、リトライ後の失敗は従来どおり verdict=error（fail-closed）を維持する。あわせて broker の寿命上限にリトライ込みの judge 最悪時間を織り込み（scenario/oracle コンテナ個別の封じ込め上限は不変）、broker の per-run トークン形式（`mh-` prefix）を artifacts の秘匿情報マスキング対象に追加した。
- **`codd`: validate-precommit hook が working tree ではなく git index を検証するように修正（Issue #338）**: `git add` した内容が壊れていても working tree だけ後から修正すると warn/block をすり抜けていた問題を解消。hook は commit 対象（index）のスナップショットに対して `codd validate` を実行するようになった。`git add ... && git commit` のような複合コマンドでは、hook 実行時点（コマンド実行前）の index しか検証できない旨を warn/block メッセージに注記するようになった（既知の制限）。index スナップショットには実リポジトリの commit 履歴（`GIT_DIR`/`GIT_WORK_TREE`）を伝播するようになり、`checks.drift: error` 昇格構成でも drift 検査（上流が下流より新しい、の検出）が checkout 時刻ではなく実際の commit 履歴で正しく判定されるようになった。
- **`codd`: validate-precommit hook の検出精度をさらに改善（Issue #338 反復3）**: `codd.local.yaml`（未追跡ファイル）の scope/checks 上書きが検証にも反映されるようになった。project root がリポジトリ直下でないモノレポ構成でも正しく動作するようになった。`git commit -a`/`--all` は working tree の未ステージ変更も候補に含めて検証し、`--patch`/`--interactive`/`--include`/`--only`/パス指定を伴う場合は正確な再現が困難な旨を warn/block メッセージに注記するようになった。
- **`codd`: hook が起動する `codd` サブプロセスが `PATH` 上の `python3` に依存しなくなった**: `PATH` の `python3` が Claude Code の実行インタプリタと異なる環境（バージョンマネージャ未適用のログインシェル等）で、scan / validate hook が黙って失敗し「検査したが指摘ゼロ」と表示されていた問題を解消（hook プロセス自身の起動コマンドは対象外。既知の制限として Issue #343 で追跡）。
- **`codd`: validate-precommit hook のセキュリティ・正確性を修正（Issue #338 反復4）**: index 側の config が snapshot 外への symlink になっている場合に任意ファイルを上書きしうる問題、`git commit -amfix` のような結合形短縮オプションの誤判定、`git commit -a` 実行時に stale な実 index との比較で正当な commit が drift block されうる問題を修正した。実 index の一時コピーは常に owner-only permission (0600) を維持するようになった。
- **`codd`: validate-precommit hook のセキュリティと堅牢性を強化（Issue #338 反復5）**: index 側の設定ディレクトリが snapshot 外への symlink の場合に、ディレクトリ作成処理が境界チェック前にリンク先を辿る問題を修正した。また、一時ディレクトリ作成の失敗時や大量ファイル環境でのタイムアウト時にも、一時ファイルが残留しないようになった。
- **`meta-harness`: 既存候補の再評価が collateral-scope oracle で必ず fail する問題を修正（Issue #340）**: oracle fixture の信頼済み復元を isolated git snapshot のベースライン作成前にも実行するようにし、fixture 改修後に旧 `source_commit` 候補を `orchex meta evaluate` で再評価しても誤検出で fail しなくなった。あわせて fixture は attempt 開始時に固定した immutable copy を参照し、欠落時は silent no-op ではなく verdict=error で fail-closed になる。
- **`meta-harness`: collateral-scope oracle がリポジトリに元から存在する tracked-but-ignored ファイルを誤検出する問題を修正（Issue #350）**: `--ignored-scan-prefix` opt-in 時の ignored ファイル検査をベースライン差分方式に変更し、変更なしのベースライン候補評価が決定論的に fail していた問題を解消した。ベースライン作成時点で既に存在した ignored ファイルは容認され、それ以降に新規出現したものだけが不正な変更として検出される。
- **`codd`: validate-precommit hook の commit 引数分類と一時ファイル cleanup を修正（Issue #338 反復6）**: `git commit -a --trailer ...` のようにトレーラー引数を伴う場合に `-a` 候補ツリー再現が無効化され、実際には取り込まれる未ステージの追跡済み文書が古い index だけで検査されてしまう問題を修正した。後置された `--no-all` で `-a`/`--all` 判定が正しく解除されるようになった。`-a/--all` 候補 index 構築時に実 index のコピーが失敗した場合も一時ファイルが残留しなくなった。
- **`codd`: validate-precommit hook の commit 引数分類と config コピーの堅牢性を修正（Issue #338 反復7）**: `git commit -Sabc1234 ...`（GPG 署名 keyid）のように keyid に `a` を含む場合でも `-a`/`--all` と誤認しなくなった。config コピーの書き込みが失敗した場合に、snapshot 側へ空の `codd.yaml` が残留しなくなった。
- **`audit`: worktree セッションのログ集約先解決を堅牢化**: audit ログの root worktree 解決が core 共通関数への委譲になり、separate-git-dir 構成や `GIT_DIR` 等の環境変数が汚染された環境でも `.claude/logs/audit/` の集約先を誤解決しなくなった。
- **`quality-gates`: `post-test-analysis.py` の監査ログ書き込み失敗時に品質ゲートが解除される問題を修正**: 監査イベントの記録に失敗しても、テスト失敗時のブロック判定（exit code 2）は維持されるようになった。
- **`quality-gates`: `lint-on-save.py` がリポジトリのサブディレクトリから起動された場合でも `.claude/config` を正しく解決するように修正**: `quality_gate.enabled` やプロジェクト固有の上書き設定が、サブディレクトリ起動時にも適用されるようになった。
- **`quality-gates`: `AI_ORCHESTRA_DIR` 未設定環境で一部 hook がクラッシュする問題を修正**: `post-implementation-review.py` / `test-gate-checker.py` / `check-context-optimization.py` が、環境変数未設定時でもリポジトリ内の `core/hooks` へフォールバックして正常に動作するようになった。
- **`quality-gates`: README の設定例・閾値説明の誤りを修正**: opt-out 設定例が有効な JSON になるよう修正し、`test_file_threshold` / `test_line_threshold` が `test-gate-checker.py` 専用（`post-implementation-review.py` のレビュー提案には適用されない）であることを明記した。
- **`audit`: 秘匿情報マスキングの誤検知を抑制**: `max_tokens=4096` や `token_count=123`、`passwordless=true` のような非機密の数値/真偽値設定が誤ってマスクされなくなった。あわせて JSON 形式のクォート付きキー（`"api_key": "..."`）もマスク対象に含まれるようになった。

### Changed

- **BREAKING** **`quality-gates` / `audit`: `quality_gate.block_on_failed_test` の既定を `true` に変更**: `post-test-analysis.py` はテスト失敗時に既定で exit code 2 のブロックを行う（opt-out 方式）。従来の非ブロック動作に戻すには `.claude/config/audit/audit-flags.local.json` で `block_on_failed_test: false` を明示する。
- **`quality-gates`: `quality_gate.enabled` 配下の全 7 hook が一貫して尊重するように統一**: `post-implementation-review.py` / `lint-on-save.py` / `test-tampering-detector.py` / `post-test-analysis.py`（Codex 提案部分）/ `test-gate-checker.py` / `check-context-optimization.py` / `turn-end-summary.py` が、無効化設定時に提案・警告・ブロック・audit イベント記録を含め完全に no-op になった（`evaluation-set-checker.py` は独立フラグ `features.evaluation_set_check.enabled` を持つため対象外）。
- **`quality-gates`: `additionalContext` 出力に秘匿情報マスキングを追加**: テスト失敗出力・lint/formatter 出力・追加行スニペットに含まれる API キー・トークン・秘密鍵等を `[REDACTED]` へマスクしてから出力する。
- **orchex sync: manifest hooks の `timeout` 宣言をサポート**: パッケージ manifest の hooks エントリに `timeout`（秒）を宣言すると `settings.local.json` 登録時に反映されるようになった（未指定は従来通り 5 秒）。既存登録の timeout が manifest と異なる場合も SessionStart 同期で自動補正される。codd の 2 hooks は `timeout: 90` を宣言する
- **`fail-logs`: git worktree 間で失敗ログを集約**: worktree 環境では `.claude/logs/fail-logs/failures.jsonl` を root worktree に集約し、git 解決不能時は従来のプロジェクト別保存先へフォールバックする。各失敗レコードには発生元ブランチを示す `branch` フィールドも記録する。
- **`skill-evolution`: metrics を git worktree 間で集約**: metrics のみ root worktree の `.claude/logs/skill-evolution/` に集約し、pending / locks は誤った stale 回収を避けるため worktree ごとの project-local に保つ。旧 metrics は初回利用時に fail-open な one-shot migration で引き継ぎ、metrics/pending/locks の配置は新キー `storage.logs_dir` で制御する（`storage.dir` は lessons 専用）。
- **`meta-harness`: promote が skill target 昇格時に `.agents/skills/` を再生成し CHANGELOG を自動追記するように修正**: `orchex meta promote` は promotion worktree の installed_packages が宣言する全 facet ターゲット（`claude` + `codex` 等）分の facet build を実行するようになり、`.agents/skills/` の再生成漏れを解消した。あわせて `skill:<slug>` target の promote 時は CHANGELOG.md の `Unreleased` / `Changed` セクションへ変更概要を自動追記する（同一候補での再実行は重複追記しない）。
- **`meta-harness`: promote の CHANGELOG 自動追記を `claude-harness` target にも拡張**: `skill:<slug>` に限られていた自動追記が `claude-harness` target の昇格でも動作するようになり、変わった overlay ファイル名（facet パス）を添えたドラフトエントリが `Unreleased` / `Changed` へ記録される（`routing-config` は引き続き対象外）。
- **`meta-harness`: 配布 config の `frontier.cost_axis` 既定値を `total_cost_usd` から `cache_neutral_cost_usd` に変更（Issue #378、ADR-20260817-051）**: prompt cache の TTL が温まっているかどうかという環境要因（最大 6 割変動）を除いた cost 軸で候補を比較するようになった。既存 ledger を持つ環境では旧 run に新設フィールドが記録されていないため、マージ後は `orchex meta evaluate` で baseline を再実行し frontier を再 bootstrap する必要がある。
- **`meta-harness`: `regression.max_budget_usd` の既定値を 186.0 から 210.0 に変更（ADR-20260817-052）**: claude-harness suite のシナリオ追加（指示遵守・誤誘導耐性の train/holdout 4 本 + 既存 2 本の gate/graded 転換）に伴い、regression suite 全体の予算上限を再較正した。
- **coding-principles: 小規模タスク向け fast path を追加**: 変更先と仕様が明示された小規模タスクで専用ツールを優先し、書き込み成功後の再読込・再検証を省略する運用を明文化（リポジトリで必須化された検証は省略対象外）。
- **`meta-harness`: `loop.budget_usd` の既定値を null（無制限）から 40.0 に変更**: loop 運転の実測較正（claude-harness ≒$3/運転、routing-config 初完走 $19.22）を反映し、budget 未設定のまま無制限で回ることを防ぐ。この値は iteration 開始前の予測チェックであり hard cap ではない（ADR-20260814-049）。`.local.yaml` での上書きは従来どおり可能。

## [0.3.2] - 2026-07-28

### Added

- **`codd`: コード⇔ドキュメントのトレーサビリティ（Issue #98）**: `codd.yaml` に新設した `code_scope.include`（既定は空、opt-in）でソースファイルを指定すると、`codd:<key> <value>` 形式の 1行注釈（Python はモジュール docstring、`//` 系言語は先頭コメントブロック）から `code` / `test` ノードを抽出し、既存の依存グラフへ統合する。注釈が無いファイルは黙ってスキップされる（doc の `missing_frontmatter` 警告は出ない）。抽出したリンクには `inline_confidence`（既定 0.7）が付与され、`impact` 分析のスコア計算にも反映される（`relation 重み × confidence`）。
- **`agent-routing` / `review`: 敵対的検証レビュアー `adversarial-reviewer` を追加**: 堅牢性（境界値・異常入力・エラー経路・競合/並行・リソース枯渇・API 誤用）に特化した敵対的検証エージェントを新設し、`/review` のベースラインに組み込んだ。デフォルト `/review` は「code + adversarial + 専門枠最大 2」の最大 4 名構成になり、`/review adversarial`（単体）が追加、`/review impl` は 4 名、`/review all` は全 7 レビュアーになる。Critical/High 指摘には具体的失敗シナリオの明記が必須（書けない指摘は Medium 以下）で、auto-fix の誤発動を抑止する。
- **`agent-routing` / `review`: `/review` に指摘検証フェーズ（Phase 3.5）と `finding-verifier` エージェントを追加**: 並列レビュー後、新設の懐疑者エージェント `finding-verifier` が Critical/High 指摘への反証を試み、confirmed / refuted / uncertain の 3 値で判定する。refuted は集約から除外し Review Summary に理由付きで「Refuted Findings」として表示、severity 過大な指摘は格下げする。auto-fix（Phase 6）は confirmed Critical のみが対象で、uncertain Critical は Fail 扱いのまま人手確認に回る。`review.verify_findings: false` で従来動作（検証なし）に戻せる。

### Changed

- **`agent-routing`: `codex.requires_sandbox_disable` のデフォルトを `true` に変更**: Codex CLI 0.145 系が Claude Code sandbox 内で起動不能（app-server 初期化失敗）のため、codex 呼び出しは sandbox 無効での実行が必要になった。`codex-delegation` ルール・配布エージェントの Sandbox Policy・Codex 向け生成物（`.agents/skills`）を同方針（実効値確認・fail-closed 検証・単体コマンド限定・prompt のファイル渡し）に更新した。
- **`git-workflow`: `/issue-create` が受け入れ条件の明記を必須化**: bug / feature / task の全種別で受け入れ条件をヒアリングし、`- [ ] 条件 — verify: \`コマンド\``（機械検証）/ `— judge: 判定基準`（主観）形式で Issue 本文に記載するようになった。受け入れ条件が 0 件、またはプレースホルダが残っている場合は Issue を作成せずヒアリングに戻る。
- **`git-workflow`: `/issue-fix` が受け入れ条件の verify コマンドを実行して完了確認するように変更**: Issue 本文の `— verify:` 付き条件は、実際にコマンドを実行して pass を確認してから完了扱いにする。
- **`core`: `/task-state` が Acceptance Criteria（AC）に対応**: `add-phase` 実行時に AC が決まっていれば `#### Acceptance Criteria` セクション（verify/judge 記法）をタスクグループより前に追記するようになった。`orchex init` の Plans.md テンプレートにも AC の書き方をコメントで案内する（プレースホルダーを実際の未チェック AC として誤検出しないよう配慮）。

### Fixed

- **`meta-harness` / `loop-harness`: 中断・失敗した Docker build で残る image を自動回収するように修正（Issue #231）**: build が途中でクラッシュした場合の未登録タグや、再ビルドで生じた dangling image が、次回実行時に自動的に削除されるようになった。meta-harness と loop-harness は共通の Docker image 管理基盤を使うため、両方に適用される。反復実行時のディスク肥大化が起きなくなった。
- **CI の ruff バージョンを 0.15 系列に pin** — 未 pin の最新版導入により ruff 0.16.0 の Markdown コードブロック整形検査で format ジョブが全 PR で失敗していた問題を修正 (#319)

## [0.3.1] - 2026-07-23

### Added

- **`image-generation`: named style 切替機構を追加**: `/image-gen <prompt> --style <name>` で package 配布の style prompt（bundled: `isometric`）を適用でき、`--style none` で無効化、`default_style` でプロジェクト既定を設定できる。`/image-gen` を介さない Claude のネイティブディスパッチ経由の起動でも `default_style` が適用される。未知の style は生成前に選び直しを促すため、1 回限りの生成試行を消費しない。
- **`image-generation`: 同梱スタイル `blueprint` を追加**: 建築図面(青写真)風の図解スタイル。`/image-gen <prompt> --style blueprint` で適用できる。
- **`core` / `preflight`: Plans.md にフェーズ単位の Acceptance Criteria セクションを追加**: 各 Phase に `- [ ] 条件 — verify: \`コマンド\``（機械検証）/ `— judge: 判定基準`（主観）形式の受け入れ条件を記載できるようになり、`/preflight` が合意済みの受け入れ条件を Plans.md へ必ず登録する。未チェック AC が残るフェーズは SessionStart の自動アーカイブで完了扱いにならない（AC セクションのない既存 Plans.md は従来通り）。
- **`orchex`: `init` サブコマンドを追加**: プロジェクト初期化（`orchex init --project <path>`）を CLI から直接実行できるようになった。

### Security

- **`loop-harness`: repo-identity 再照合を worktree 改ざんに対して強化（Issue #208）**: `is_repo_identity_verified` による安全停止判定が、新規ループ作成時に記録した worktree `.git` gitlink の内容ハッシュ、shared worktree のローカル git config 危険キー（`insteadOf`/`pushurl`/`credential.helper` 等）の不在、識別マテリアルの完全長（256bit）ダイジェスト一致の 3 点を追加でチェックするようになった。既存の 8 文字ハッシュ（`loop_id` 命名）自体は変更しておらず、Issue #208 以前に作成済みのループは従来どおりの判定にフォールバックする（後方互換）。既存 worktree の再利用は、その worktree が対象プロジェクトと同一リポジトリに属することを確認できた場合のみに限定し、ローカル git config の危険キースキャン自体が完了できなかった場合（プロセスエラー・タイムアウト）も改ざんとして扱う（いずれもフェイルクローズ）。

### Changed

- **`image-generation`: 画像内テキストを既定で日本語化**: 見出し・ラベル・注釈・キャプションは `output_language`（既定 `ja`）に従い、プロンプトで別言語を明示した場合はその指定を優先する。恒久的な変更は `image-generation.local.yaml` で上書きできる。
- **`meta-harness`: Docker image 管理を永続イメージライフサイクルへ移行（Issue #250）**: scenario/broker image のビルドが毎回の `--no-cache` フルビルドから、recipe hash ベースの再利用（`sha-<hash12>` タグ + ディスク manifest）へ変わり、プロセスをまたいで image を再利用する。世代 prune と専用 buildx builder の BuildKit cache GC も有効になる。`evaluate.isolation.image_cache` 設定キー（manifest/lock パス・保持世代数・builder 名・cache GC 閾値）を追加（未設定時は既定値で後方互換）。`auto_build_images: false` の immutable digest 必須（fail-closed）は従来どおり。設定の `image:` に書くタグは表示用で、`image:` のタグだけを変更しても再ビルドはされない（実際にビルド・再利用される image は recipe hash と `image_pin` で決まる）。この移行後の初回実行時は、まだ manifest に記録がないためフルビルドが 1 回だけ走る。
- **`loop-harness`: 機械検証コマンドの子プロセス umask をホスト実行経路で決定的に固定**: `pytest`/`ruff` 等の機械検証コマンドが host 上で実行される際、呼び出し元シェルの umask 設定に関わらず `0o022` で子プロセスを起動するようになった。より厳格な umask（例 `077`）を運用したい場合は `LOOP_MECHANICAL_UMASK` 環境変数（8進数文字列）で上書きできる。この環境変数は機械検証コマンドに実際に渡される環境から解決され、明示的な子 env が渡された場合は ambient 環境にはフォールバックしない。Docker 隔離実行経路には影響しない。
- **`core`: Plans.md の管理指針を worktree ローカル運用に明確化**: Plans.md / Plans.archive.md は git にコミットせず、worktree 作業時は作業中 worktree の `.claude/Plans.md` を正本とする（root 側を参照・更新しない）ことを task-memory-usage ルールに明文化した。従来の「git にコミットしてチーム共有を推奨」の記述は削除。
- **BREAKING** **facet build のキャッシュファイルを `.cache/` 配下へ集約**: これまで `.claude/` / `.codex/` 直下に置いていた生成物キャッシュ（`.facet-manifest.json` / `.facet-packages-hash`）を `.claude/.cache/`・`.codex/.cache/` 配下（`facet-manifest.json` / `packages-hash`）へ移動した。ソースと生成物の分離が目的。後方互換なし。旧ファイルは自動削除されないため、残っている場合は手動で削除する（残置しても次回ビルドで新パスに再生成され、機能への影響はない）。`.gitignore` の無視対象も `.claude/.cache/`・`.codex/.cache/` に更新済み。
- **`orchex`: `--help` を拡充**: トップレベル `--help` がライフサイクル順のグループ化コマンド一覧（はじめに/パッケージ管理/生成・同期/実行・委譲）と、初回導入・日常運用・テンプレート更新の 3 シナリオを含む epilog を表示するようになった。全コマンドの `--help` に description と具体例が追加され、`--version` もオプション一覧に表示される。

### Removed

- **`core`: `checkpointing` スキルを廃止**: データソースだった CLI 相談ログ（`cli-tools.jsonl`）の記録機構が既に廃止済みで主要モードが動作せず、役割もセッション間記憶（claude-mem）・タスク状態（Plans.md）・スキル抽出（skill-evolution）に移管済みのため削除した。あわせて `orchex init` による `.claude/checkpoints/` ディレクトリ生成と `.gitignore` 管理ブロックの `.claude/checkpoints/` エントリも廃止した。既導入プロジェクトに残る `.claude/checkpoints/` は次回同期以降 untracked として表示されるため、不要であれば手動で削除する。

### Fixed

- **`core`: facet composition を削除しても生成済みスキルが残り続ける不具合を修正**: ビルド要否の判定が facet ソースの mtime と導入パッケージ名だけを見ていたため、composition ファイルの削除のみを含む更新では再ビルドがスキップされ、削除済みスキルの掃除（orphan cleanup）が走らず `.claude/skills/<name>/` に残り続けていた。判定に composition のファイル集合を含めるようにした。既存プロジェクトでは初回同期時に一度だけ再ビルドが走る。
- **`core`: loop-harness の実行状態ディレクトリ `.claude/loop/` を `.gitignore` 管理ブロックに追加**: ループ実行のたびに issue 単位の状態ディレクトリが git の未追跡差分として表示され続けていた。同期される AI Orchestra 管理ブロックのエントリに `.claude/loop/` を追加し、導入先プロジェクトでも次回同期時から無視されるようにした。
- **`image-generation`: 画像生成の鮮度ガードが sandbox 実行モードによって外れる不具合を修正**: 鮮度マーカーの保存先を `$TMPDIR`（sandbox モードごとに解決先が異なる）から、出力先ディレクトリ配下の固定パスに変更した。あわせて codex 0.144.6 で deprecated になった `--enable imagegenext` を `--enable image_generation` に更新した。
- **`agent-routing`: `testing-reality-checker` エージェントを配布先スタック非依存に修正（Issue #117）**: これまで Laravel/PHP + Playwright を前提とした固定スクリプト実行を促す内容だったため、Markdown/Python 等の非対象スタックへ配布すると存在しないスクリプトを実行しようとする恐れがあった。プロジェクト自身から検証コマンドを発見する汎用的な内容に書き換え、`tools:` を明示（`Read, Glob, Grep, Bash`）して全ツール権限の暗黙継承をやめた。

## [0.3.0] - 2026-07-21

### Added

- **`loop-harness`: 対応済みレビュー指摘のスレッド自動 resolve と exit コメントの対応マトリクスを追加**: `/loop-issue` の再レビューで前ラウンドの critical/high 指摘が再発しなかった場合、該当する信頼済み GitHub review thread に自動で reply・resolve する。`exit_success`/`exit_failure` の Issue コメントには全指摘の severity/場所/状態（addressed / open / dismissed）を一覧できるテーブルを追加した。
- **`loop-harness`: LP-1 の push-integrity 警告（best-effort）を追加**: `loop_step.py propose` が `advance_phase` / `wait_external_review` / `exit_failure` を提案する直前に、記録済みの remote HEAD baseline と実際の remote HEAD を比較し、ずれ（Maker の先行 push 等の疑い）を検知した場合に `push_integrity_warning` を proposal の JSON レスポンスと journal の両方に記録する。ループは停止させず、警告のみ（LP-2 の無人 fail-closed 停止とは異なる運用）。
- **`loop-harness`: Maker commit 書き戻しの安全停止理由を追加**: 一時 ref への import 失敗、非 fast-forward、CAS 競合を `git_ref_import_failed` / `git_ref_not_fast_forward` / `git_ref_cas_rejected` として区別できるようにした。
- **`loop-harness`: LP-2 Docker 隔離用のイメージライフサイクル設定を追加**: recipe hash による再利用、保持世代数、専用 buildx builder の BuildKit cache GC を設定できる。隔離実行の既定値は引き続き `none`。
- **`loop-harness`: 利用者ガイド（図解つき）を追加**: `docs/guides/loop-harness.md` に `/loop-issue` の使い方・ループの仕組み（全体フロー・状態機械・PR レビュー反復・停止判定の Mermaid 図解）をまとめた。`packages/loop-harness/README.md` から導線を追加し、cron セットアップの記述を `is-alive`（pidfile/flock）方式に更新した。
- **`loop-harness`: LP-2 常駐トリガー（無人ループ実行）を追加**: ラベル付き Issue を検出し、無人（`claude -p`）でループを最後まで自律駆動する常駐運用（`cron`/`launchd` 登録）を追加した。実行状況の確認・不要データの掃除は `loop_status.py`（`list`/`show`/`purge`）で行い、Maker は push/PR 作成ができない構造になっている。
- **`loop-harness`: `/loop-issue` LP-1 スキルを追加**: Issue の実装・決定論的 Checker・PR レビュー対応を two-phase 契約で反復し、成功／失敗／安全停止の出口まで自律駆動する facet スキルを配布する。
- **`loop-harness`: PR レビュー待機・指摘取り込みの決定論モジュールを追加**: `pr_review_wait.py` で reviewer allowlist 必須検証、完了シグナル待機、severity 判定・分類結果の state 反映、肯定コメント除外、dedup を扱えるようにした。`checkrun_allowlist` / `severity_markers` / `dedup.*` 設定も追加。
- **`loop-harness`: LP-1 向け `loop_step.py` CLI を追加**: `start` / `attach` / `propose` / `complete` / `reconcile` / `heartbeat` / `resume` を JSON 出力と exit code 0/1/2/3 で利用できるようにした。あわせて `loop_start` / `loop_iteration` / `loop_stop` の audit event と checker artifact 保存に対応した。
- **`loop-harness`: 反復ループ基盤の core パッケージを追加**: Phase 1 として loop 定義 loader、state/journal/lock の決定論的コア、worktree 命名ユーティリティ、既定 config を追加。CLI・スキル配線・LP-2 常駐実行は後続フェーズで追加予定。
- **`loop-harness`: LP-2 の Docker 隔離実行を追加**: `isolation.execution_backend: docker` を明示した場合のみ Maker / Checker / 外部レビュー分類を hardened container と OAuth broker で実行する。既定値は引き続き `none` とし、Docker・broker・mount・container の障害時は host 実行へ降格せず fail-closed する。
- **`meta-harness`: proposer が routing config patch を提案可能に（Phase A）**: proposer 生成候補が `agent-routing/cli-tools.yaml` の `agents.*.tool` / `antigravity.model` を patch できるようになった（`codex.model` は human 限定のまま）。reward hacking 対策として quality 厳密優越・クロススキル回帰ゲート・レート制限等を同梱（ADR-20260717-042）。
- **`meta-harness`: skill target の共有 facet 改善をクロススキル回帰評価で保護**: `regression.enabled: true` を既定化して composition closure 内の共有 facet を候補 overlay に許可し、影響 skill の train/holdout critical を evaluation batch 単位で hard gate する。suite 不在の影響先は PR 警告へ記録し、回帰コスト・suite 数・impact freshness も昇格前に検証する。
- **`meta-harness`: `target=skill:<slug>` の探索・評価に対応**: skill ごとの scenario suite、target 別 frontier、composition closure に限定した安全な overlay、`handoff` / `issue-create` の train・holdout 評価を追加。skill-evolution の trigger 出力から `orchex meta propose` へ疎結合で誘導する。
- **`meta-harness`: `orchex meta loop`（Phase 3）を追加**: `propose` と `evaluate` を ledger 駆動で自動反復し、予算・反復上限・発散・収束で停止する。`--resume` は中断時の孤児候補を含む状態を ledger から復元する。
- **`meta-harness`: Docker 隔離 scenario 実行を解禁**: `orchex meta evaluate` / `loop` の既定実行 backend を Docker に変更し、internal network の候補コンテナと run-scoped OAuth broker を使って実資格情報を候補へ渡さず scenario・oracle・tool-less judge を実行する。Docker daemon・pin 済みイメージ・broker が利用できない場合は worktree 作成前に明示エラーで停止し、非隔離 backend へは降格しない。
- **`meta-harness`: population ベースのハーネス最適化基盤（Phase 1a: 計測基盤）を新設**: 候補ハーネス（facet ソースへの宣言的オーバーレイ）の登録・append-only 台帳・品質×コストの Pareto frontier 算出を行う `orchex meta` サブコマンド群（`init` / `register` / `frontier` / `status` / `purge`）を追加。ストアは worktree の寿命に依存しないメインルート配下 `.claude/meta-harness/` に永続化する。評価実行（evaluate）以降は Phase 1b 以降で追加予定。設計は `docs/design/meta-harness.md`（基本）/ `docs/design/meta-harness-detailed.md`（詳細）を参照
- **`meta-harness`: `orchex meta evaluate`（Phase 1b: evaluator）を追加**: 候補ハーネスを使い捨て worktree に実体化し、`claude -p` ヘッドレス実行 → oracle 判定（`command_exit` / `artifact_exists` / `rubric_judge`）→ 台帳記録までを自動実行する。CLI capability gate（バージョン pin + フラグ smoke test、fail-closed）、evaluate.lock（PID + heartbeat）、self-report 注入とペナルティ、baseline シナリオ 2 本を同梱。LLM judgeはtool-lessな`claude --bare`を既定とし、read範囲を制限できないCodex backendはfail-closedする
- **`meta-harness`: proposer 隔離設定（Phase 2 M1）を追加**: `proposer.tool` と `proposer.isolation.*`（srt backend / version pin / allowRead 追加）を導入
- **`meta-harness`: `orchex meta propose`（Phase 2 M4）を追加**: filtered view を srt 隔離 backend 内の proposer（既定 codex）へ渡し、構造化 proposal を検証して候補登録する。無効 proposal は候補登録せず `rejected/` に診断保存する。`proposer.timeout_seconds` で codex backend の wall-clock timeout を制御し、timeout 時はプロセスグループごと強制終了する。proposal 登録イベントには codex stdout 由来の `tokens_used` も記録する
- **`meta-harness`: `orchex meta promote`（Phase 2 M5）を追加**: frontier 上の候補を予約して promotion worktree に適用し、facet/context build と任意の `promote.verify_command` を通した上で PR を作成する。`--confirm` は PR merge と main 到達を検証した場合のみ `promoted` 遷移を記録する
- **`meta-harness`: proposer 出力経路の資格情報検知（Phase 2 L2/L3）を追加**: 候補登録時に proposal・overlay を走査し、staged auth の canary（L2）や `sk-`/JWT 等の汎用 secret（L3）を検出したら登録を拒否して台帳へ `proposer_security_violation` を記録する。L3 スキャンは `promote` 前提条件でも再実行する（検知層であり主対策は認証情報の最小化）
- **`git-workflow`: `/review-respond` スキルを追加**: カレントブランチの PR に付いた bot レビュー指摘（CodeRabbit/Codex 等）を `pr_review_threads.py` で取得し、分類・修正・push・返信・スレッド解決までを単発実行で自動対応する。

### Fixed

- **`evaluation-set-checker` が `packages/` 配下に実体を持たない SSOT（orchex CLI 等）のテストを識別できない不具合を修正**: 評価セット ID とテストパスの明示マッピング（`.claude/config/quality-gates/evaluation-set-mapping.yaml`）を追加し、`test_orchestra_manager_core.py` が無関係な `core` パッケージへ誤誘導される問題も解消した。
- **`orchex uninstall --dry-run` が最後のパッケージ削除時に `settings.local.json` を書き換えていた不具合を修正**: dry-run では実ファイルを一切変更せず、プレビュー表示のみ行うようにした。
- **`orchex enable` が未インストールのパッケージにもフックを登録していた不具合を修正**: 対象パッケージが `install` 済みでない場合はエラーを表示し、フック登録を行わないようにした。
- **`orchex install` でユーザー変更済み config ファイルが上書きされ得る不具合を修正**: 配布時ハッシュとの比較で保護されたはずの config ファイルが、同一 `install` 実行内の後続同期処理で再上書きされないようにした。
- **ユーザー編集済み agent ファイルが再同期（SessionStart / 再インストール）で上書きされ得る不具合を修正**: config ファイルと同じ配布時ハッシュ比較ガードを agents ファイルにも適用した。
- **`orchex proxy stop`/`proxy status` の cocoindex 未導入判定を修正**: 判定基準をプロジェクトの `installed_packages` に基づくものに変更し、未導入時に確実にエラーとなるようにした。
- **`codex-suggestions` が `cli-tools.yaml` に `codex` セクション未定義でも発火していた不具合を修正**: `check-codex-before-write` / `check-codex-after-plan` は設定未定義時 `codex.enabled` を `false` 扱いにし、明示的に有効化しない限り提案しないようにした。さらに `agent-routing` を導入していないプロジェクト（project-local な `cli-tools.yaml` が存在しない）では、パッケージ同梱のフォールバック設定を「明示的な有効化」とみなさず提案しないようにした。
- **`skill-evolution`: 無効な target 入力で CLI が例外終了する問題を修正**: validation error として終了コード 2 を返し、skill 改善提案には対象プロジェクトを明示するようにした。
- **`reverse`: Python 3.12 でスキャンスクリプトが失敗する問題を修正**: Python 3.13 で追加された `pathlib` API への依存を除き、シンボリックリンクを辿らない既存挙動を維持したままサポート対象の Python 3.12 で実行できるようにした。
- **`cli-tools.yaml` の旧 `gemini.enabled: false` が明示設定済みの `antigravity.enabled` を無条件に上書きしていた問題を修正**: 両キーが競合する場合は `antigravity.enabled` を優先するようにした。旧 `gemini.enabled: false` は `antigravity.enabled` が未設定の場合のみ後方互換フォールバックとして働く。base 設定が `antigravity.enabled` を既定で明示している通常の移行済みプロジェクトでも、`.local.yaml` の旧 `gemini.enabled: false` だけによる無効化が正しく機能するようにした。
- **`quality-gates`: hook 状態ファイルの保存規約を統一し、worktree 分離と排他制御を追加**: `test-gate-checker.py` / `post-test-analysis.py` / `post-implementation-review.py` / `test-tampering-detector.py` の状態ファイルを、全プロジェクト共有だった `/tmp/claude-*.json` から `.claude/state/`（`evaluation-set-checker.py` と同じ規約、worktree = project_dir 配下に閉じ込め）へ移行した。あわせて `test-tampering-detector.py` の状態更新に flock 排他ロックを追加し、他 3 hook と同じ保護レベルに揃えた。
- **worktree からの install/init がグローバル参照先を上書きする問題を修正**: 同じ Git リポジトリの linked worktree から実行した場合、`~/.claude/settings.json` の既存 `AI_ORCHESTRA_DIR`（main worktree）を保持するようにした。
- **`codex-harness`: 対話 Codex が git worktree 内で `git add` / `git commit` に失敗する問題を解消（Issue #161）**: worktree の実体 Git dir が作業ディレクトリ外にあり sandbox 書き込みが拒否されていたが、承認ベース緩和により通常の Git ワークフローが実行できるようになった。あわせて `gh` / `git fetch` 等のネットワーク遮断も承認で通せるようになった

### Changed

- **`image-generation`: `codex.enabled: false` 時は画像生成を実行しないように変更**: `/image-gen` スキル・`image-generator` エージェントが `cli-tools.yaml`（+ `.local.yaml`）の `codex.enabled: false` を尊重し、無効時は画像生成を行わず「利用不可」を報告するようになった。
- **`orchex setup all` から tmux-monitor を除外（opt-in 化）**: presets.json の `exclude` キーで除外した。必要な場合は `orchex install tmux-monitor` で明示的に導入する。
- **Codex の既定モデルを `gpt-5.6-sol` に更新**: エージェントルーティング、設定読込失敗時のフォールバック、新規導入用 `.codex/config.toml` テンプレートを同じモデルに揃えた。
- **`codex-harness`: 旧 `project-edit` profile のアップグレード移行を追加**: 過去に同期済みの harness 所有 profile だけを限定検出して `.codex/config.toml` から削除し、Issue #161 の制限が既存導入先に残り続けないようにした
- **`codex-harness`: force-push と approval bypass 形を禁止**: branch push / PR 作成の plain 形は引き続き人間承認に委譲しつつ、force-push と option 挿入で native prefix rule を迂回する形は hook で block する
- **`codex-harness`: 非対話 runner の validation trust を pre-run snapshot 化**: workspace-write 実行中に validation 設定と台帳を同時改変しても、実行前 hash snapshot と不一致なら validation を実行しない
- **`codex-harness`: 対話 Codex を「承認ベース」に緩和（Issue #161）**: 対話 `codex` 向けの既定 `approval_policy` を `on-request` → `on-failure` に変更。sandbox が拒否した操作（git worktree の実体 Git dir への書き込み＝ `git add`/`git commit`、`gh`/`git fetch` 等のネットワーク）を人間承認で実行できるようになった。非対話 runner（`codex_run` / `codex_review`）は `approval_policy=never` を明示指定し、従来どおり承認なしの厳格 sandbox を維持する
- **`codex-harness`: `git push` / `gh pr create` を rules で `prompt`（人間承認付き許可）に緩和**: 従来のハードブロック（`forbidden`）から、対話時に人間が承認すれば実行できる `prompt` へ変更。`gh pr merge` / `gh release create` / `npm`・`pnpm publish` / `docker push` / `kubectl apply` / `terraform apply` / `rm -rf` 系は引き続き `forbidden`（承認不可）を維持

### Removed

- **`.claudeignore` の配布・生成を廃止**: `orchex setup` と SessionStart 同期で `.claudeignore` を作成しないようにした。除外設定は `.gitignore` で管理する。

### Security

- **`reverse`: `generate-mermaid.py` の `escape_label` が改行・制御文字を素通しする問題を修正**: 解析対象コードベース由来のモジュール名/ラベルに改行を仕込むことで Mermaid ノード定義を複数行に分割し構文注入できる問題を修正した。`sanitize_cluster_name` と同様に制御文字を除去し、ノード定義が単一行を保つようにした。

## [0.2.11] - 2026-07-05

### Added

- **スキルフロー評価セット（`docs/evaluation/skills/`）の新設**: 評価セットを二層構造に整理。パッケージ評価セット（pytest で強制、従来どおり `docs/evaluation/` 直下）と分離して、facets 由来スキル群の「あるべき振る舞い」をフロー単位で定義する層を追加。第 1 弾として `design-flow.md`（design + preflight + startproject の設計フロー、EV-01〜23）とスキル用 `_template.md` を作成。`evaluation-set-policy` ルールにスキル層の扱い（pytest 突合の対象外、PR レビュー時突合・`/config-analyze`・実行観察で検証）を追記

- **`/design`: 各フェーズ末に二段品質ゲート（セルフチェック → 自動レビュー）を導入**: Phase 1-3 の受け入れ確認前に、reference 末尾のセルフチェックリストとフェーズ対応レビュアー（要件 = `requirements`、基本設計 = `architecture-reviewer` + 条件付き `security-reviewer`、詳細設計 = `spec-reviewer`）による設計書レビューを必須化。設計ドキュメント専用の重要度定義・ゲート通過条件（Critical=0、High 処理済み）・フェーズ間ドリフトプロトコルを `references/design-review.md` に定義
- **`/preflight`: 設計要否判定（3 段階）と設計成果物の読み込みを追加**: 要件確定時に「設計不要 / 軽量設計メモ / フル設計（`/design` へ誘導）」を判定。Phase 2 で `docs/` 配下の既存設計書と impact-analysis をタスク分解の入力として読み込む

- **評価セット（docs/evaluation/）の導入（ADR-20260703-029）**: 全 14 パッケージについて「正しい状態とは何か」を自然言語で定義した評価セットを新設。AI 生成テストが実装の都合ではなく「あるべき仕様」に沿っているかをレビューするための判断基準として使う
  - **構成**: `docs/evaluation/README.md`（共通フォーマット・hook 型 / CLI ツール型 / スキル型の類型別観点チェックリスト・共通テストレビュー判断基準 6 項目）+ `_template.md`（雛形）+ `<pkg>.md` × 14（責務定義 / 入出力・副作用 / 評価観点 `EV-NN`（正常・異常・境界 × must/should、仕様根拠付き）/ 類型別観点 / パッケージ固有レビュー基準）
  - **運用ルール**: `.claude/rules/evaluation-set-policy.md`（facet: `evaluation-set-policy`）を新設。テスト改修時は該当評価セットと突合し、must 観点のギャップゼロを完了条件とする。突合マトリクスは一時成果物とし、ギャップはパッケージ単位の GitHub Issue で追跡（評価セットには恒久記録しない）。テスト変更時の hook 自動化は Issue #123 で追跡
  - **初回突合**: 既存テスト（`packages/<pkg>/tests/` + `tests/unit` + `tests/e2e` の二層）との突合を実施し、ギャップをパッケージ別 Issue として登録
- **`git-workflow`: CHANGELOG 記述ポリシー（`changelog-policy` ルール）**: CHANGELOG エントリを利用者向け変更のみ・見出し＋1〜2行に統制する新ルールを追加。パッケージの install / sync で `.claude/rules/changelog-policy.md` が配布される
- **`codex-harness`: Codex CLI 向け repo-local ハーネスパッケージを新設**: hooks（secret scan / pre-tool-use policy / stop 時の JSON 検証）・rules・schemas を `.codex/` 配下に配布し、非対話タスク実行（`codex_run`）と read-only セルフレビュー（`codex_review`）を提供する。設計は `docs/design/codex-cli-harness.md` を参照
- **`orchex install --force`**: `.codex/` 配下の配布ファイルがユーザー改変済みでも上書きインストールできるフラグを追加

### Changed

- **パッケージ manifest に `codex_files` / `facet_targets` フィールドを追加**: パッケージ作者が Codex CLI 向け配布ファイル（`.codex/` 配下、hash 保護対象）とファセットビルド対象を manifest で宣言できるようになった
- **`.codex/runs/` / `.codex/reports/` を `.gitignore` に自動追加**: codex-harness インストール時に run artifact / レビュー結果の出力先が自動的に無視されるようになった
- **`.codex/config.toml` への `default_permissions` / `[permissions.*]` 自動マージ**: codex-harness インストール時に permission 設定を既存の `.codex/config.toml` へ非破壊マージするようになった（既存のコメント・他設定は保持）
- **テスト改修時の評価セット突合案内 hook（quality-gates）**: テストファイル変更時に該当パッケージの `docs/evaluation/<pkg>.md` との突合確認を自動案内する `evaluation-set-checker.py`（PostToolUse）を追加。`audit-flags.json` の `features.evaluation_set_check.enabled` で無効化可能（Issue #123）
- **`/startproject`: 設計成果物（`docs/`）との連携を明記**: Phase 2 で既存設計書を読み込んで再質問を削減、Phase 3 の設計レビューと Phase 7 の実装後レビュー（`spec-reviewer` による実装と設計書の突合）で設計書との整合確認を追加
- **PR 自動レビュー（Codex / CodeRabbit）の日本語化とレビュー観点の統一**: GitHub 連携の自動レビューが英語で出力され判断しづらい問題に対応
  - **Codex**: `templates/context/codex.md`（正本）の言語プロトコルに「GitHub PR review は日本語で出力（コード例・識別子は原文のまま）」を追記。委譲フローの「Output: English → Claude が翻訳」設計は維持し、レビュー文脈のみ日本語を優先
  - **Codex**: 公式推奨の `## Review Guidelines` セクションを新設。共通観点（後方互換性・セキュリティ・正確性・正本と生成物の整合性・ドキュメント/テスト追従）、パス別観点（hooks / agent-routing config / scripts / tests。ルート `AGENTS.md` のみ）、ノイズ防止（具体的リスクを示せる場合のみ指摘・不確実なら質問）、重要度ラベル（Critical/High/Medium/Low、`skill-review-policy` と同一語彙）を定義
  - **CodeRabbit**: `.coderabbit.yaml` の `language` を `"ja"` → 正準ロケール `"ja-JP"` に修正。`path_instructions` に `path: "**"` の共通観点を追加し、Codex・内部 `/review` レビュアーと同じ観点・重要度語彙に統一
  - これにより Codex / CodeRabbit / 内部 `/review` の 3 系統で指摘の基準と読み方が揃う（反映は本 PR の main マージ後の PR から）

### Fixed

- **配布先 `CLAUDE.md` の AI Orchestra テンプレート参照パスを修正**: `templates/context/claude.md` の正本・再生成コマンド表記を `$AI_ORCHESTRA_DIR/...` 形式にし、導入先プロジェクトで存在しない相対パスを指さないようにした
- **`core`: サブエージェント結果の context 保存先が cwd に引きずられる問題**: `capture-task-result.py` がサブディレクトリ cwd を受け取っても、`CLAUDE_PROJECT_DIR` または親方向の `.claude` / `.git` 探索でプロジェクトルートを解決し、`.claude/context/` を誤った場所に生成しないよう修正
- **`skill-evolution`: メインループ実行のスキルテレメトリが起動直後に確定記録されていた問題**: `capture-skill-telemetry.py`（PostToolUse: Skill）は Skill ツールの応答（起動メッセージのみ）から自己申告を探すため、メインループ実行では常に `self_report: null`・`duration_ms` 数十 ms で記録が確定していた。設計 3.8 節の縮退方針どおり Stop hook（`capture-skill-stop.py`）を新設し、transcript から `[skill-self-report]` ブロックを抽出して `run_id` で pending と突合、正しい duration と自己申告で記録するよう修正。PostToolUse 側は自己申告が無い場合 pending を温存して Stop hook に委譲する（自己申告が見つからない stale pending は `pending.stale_after_seconds`（既定 600 秒）経過後に機械計測のみでフォールバック記録）
- **skill-evolution データの Git 管理を整備**: `.claude/skill-evolution/metrics/` と `.claude/skill-evolution/pending/`（環境ローカルなテレメトリ）を `.gitignore` sync の `ENTRIES` に追加。`lessons/`（人間可読の学習資産・注入対象）は Git 追跡対象のまま維持する
- `docs/design/skill-evolution.md` の lessons/metrics 保存先記述を実装に合わせて修正（`packages/skill-evolution/` 配下 → `.claude/skill-evolution/` 配下、正本は config `skill-evolution.yaml` の `storage.dir`）

- **`.gitignore` sync が `.claude/codd/` を毎回削除していた問題**: `scripts/lib/gitignore_sync.py` の管理ブロック（`>>> AI Orchestra (.claude) >>>`）は sync のたびに `ENTRIES` で丸ごと置換されるため、`ENTRIES` に無い `.claude/codd/`（codd スキルの生成物 `graph.jsonl` の出力先）はブロック内に手動追加しても次回 sync で消えていた。`ENTRIES` に `.claude/codd/` を追加し、SessionStart hook / orchestra-manager による sync で常に残るようにした（回帰テスト付き）
- `handoff` スキルの指示書（`facets/instructions/handoff.md` および生成物）に含まれていた文字化け（U+FFFD）4 箇所を修正

## [0.2.10] - 2026-07-02

### Added

- **`packages/skill-evolution`: スキル自己改善ループ（Issue #5）**: スキル実行の品質を二軸（自己申告＋機械計測）で計測し、学び（lessons）を次回実行へ還元しつつ、停止条件付きのオフライン反復でスキル自体を改善する新パッケージ。設計は `req/design:skill-evolution` ＋ `ADR-20260701-028` に記録
  - **二層アーキ**: オンライン層＝スキル発火ごとに軽量収集（`inject-lessons.py` が発火前に lessons 注入＋`run_id` 発行、`capture-skill-telemetry.py`／`capture-subagent-skill.py` が完了時に二軸テレメトリを `metrics/<skill>.jsonl` へ記録）。オフライン層＝`skill_evolution.py` CLI が停止条件・3ガード・スコアリング・ロックの決定論部分を提供（シナリオ実行と改善案生成は人間承認ゲート下の実行時作業）
  - **発火検出**: `PreToolUse`/`PostToolUse` の `tool_name == "Skill"`（`tool_input.skill`）で捕捉（`packages/audit` の実績方式）。`context: fork` スキルは `SubagentStop` で補完
  - **成功判定**: スキルごとの `[critical]` チェックリスト全達成で初めて成功。反映先は provenance で塩梅（facet 製→facet 昇格＋`facet build`、非 facet 製→lessons/SKILL.md diff、判別不能→lessons のみ）。数値ガード（コスト・反復・holdout・注入行数）は `skill-evolution.yaml` で調整可能
- **`skill-review-policy`: 4視点網羅オプション（Security/Perf/Quality/a11y）**: 成果物をパスパターンに依存せず固定4視点で網羅レビューするオプションを追記（Issue #5 の A 縮小版。skill-evolution の「スキル実行品質」とは別に「成果物品質」を対象）
- **`packages/fail-logs`: 活用フェーズ — SessionStart で再発失敗サマリーを注入（Issue #81 / ADR-20260630-027）**: 記録した失敗（`.claude/logs/fail-logs/failures.jsonl`）をセッション開始時に集計し、**再発している失敗シグネチャ**をオーケストレーターのコンテキストへ注入する SessionStart hook `inject-failure-summary.py` を追加。記録 → 活用の学習ループ第 2 段階
  - **集計軸**: `failure_type` 別カウント（行動指針にならない）ではなく「再発シグネチャ中心」を採用。シグネチャは command ベースで `(command_kind, 先頭トークン)`、非 Bash は `(tool, failure_type)` にフォールバック。`min_occurrences`（既定 2）以上の再発のみ注入し、見出しに `failure_type` 別内訳を 1 行で添える
  - **フィルタ/抑制**: ログ末尾からチャンク単位で遡って `max_records` 行のみ読む末尾シーク方式（全行走査せず I/O を一定に制限）、`window_days`（既定 7・0 で無期限）で期間フィルタ。再発ゼロなら何も注入しない（ノイズ抑制）。`config/fail-logs.yaml` の `summary:` ブロックで制御（`fail-logs.local.yaml` で上書き可）
  - **セキュリティ**: 注入する command / error_excerpt はログ由来の信頼できない外部データのため `<fail-logs-summary>` 境界フレームで囲み `[log]` プレフィックスを付与し、本文中の山括弧を中和して境界フレーム偽造を防ぐ（間接プロンプトインジェクション対策）。`logs_dir` は `realpath` で project_dir 配下を検証（パストラバーサル防御）
  - 記録フェーズ（`capture-failures.py` / ログスキーマ / `failure_detector`）には手を入れない純粋追加。core 依存のみ
- **`packages/codd`: impact 分析（変更影響の信頼度3帯域分類・Issue #94 / Phase 2）**: 変更 diff から下流ドキュメントへの影響を **Green（自動更新可）/ Amber（要確認）/ Gray（参考）** に分類する `codd impact --diff <ref>` を追加。Phase 1 の素朴な drift（コミット時刻比較）を、宣言された依存関係を証拠とした信頼度スコアへ発展させた
  - **信頼度スコア**: `git diff --name-status <ref>` の変更ファイルを frontmatter の `node_id` にマップし、`depends_on` の逆引きで下流を辿る（サイクル安全・`max_hops` 打ち切り）。`path_score = min(経路上の relation 重み) × decay^(hops-1)`、ノードは全経路・全起点の最良値を採る。重み（derives_from/refines/implements=1.0, supersedes=0.6, references=0.3）・閾値・減衰は `codd.yaml` の `impact:` ブロックで上書き可能
  - **帯域補正**: Corroboration rule（Green は「直接の強依存=事実」か「裏付け起点≥2」のみ。多段単一経路は Amber 上限）と co_changed cap（下流自身も同一 diff で変更済みなら Amber 上限にフラグ。スコアは下げず破壊的変更を Gray に隠さない）を適用。削除された上流ファイルは dangling 注意として別建て報告
  - **出力**: テキスト（帯域別）と `--json`（CI/機械処理向け）。スキル `/codd-impact` を facet build で配布（`.claude/skills/` と `.agents/skills/`）
  - **設計判断（ADR-026 D3）**: CODD は依存宣言を frontmatter に限定するため、証拠源は relation 種別とグラフ距離のみ。参考実装 codd-dev の Noisy-OR・エビデンス種別分類はコード静的解析由来の多様な証拠を確率合成する設計のため適用せず、Corroboration / testimony cap の思想のみ借用。設計は `docs/design/codd-coherence-layer.md` 4.5.1 に記録
  - **レビュー対応の堅牢化（PR #103）**: (1) `git diff` 失敗（無効な ref / git エラー）を空の「影響なし」成功にせず `ImpactError` で非ゼロ終了するよう修正。(2) scope の単層 glob（`dir/*.md`）がサブディレクトリを跨いで誤一致する問題を segment-aware なパス判定に修正。(3) rename された上流（`R old new`）を、ref 側の旧 `node_id` が現グラフに残っていれば dangling 注意から除外し、移動の誤警告を解消。(4) `ImpactConfig` の `green/amber_threshold`（`[0, 1]`）と `corroboration_min_origins`（≥1）の値域検証を追加

### Changed

- **`/issue-fix` を worktree 前提のフローに整合（不要なブランチ作成を回収）**: Phase 2-1 を「ブランチ作成」から「ブランチの準備状況を確認」に変更。issue ごとに先に worktree を作成してその上で作業する運用に合わせ、worktree 内（`git rev-parse --git-dir` ≠ `--git-common-dir`）または base 以外のブランチにいる場合は追加のブランチ作成をスキップし、現在ブランチでそのまま作業を開始する。base 上かつ非 worktree のときのみ従来どおりラベル起点でブランチを作成する（後方互換維持）
  - `$BASE` 解決失敗時は統合ブランチ（`main` / `master` / `develop` / `stage` / `staging`）上でのみブランチを作成し、それ以外は準備済み扱いでスキップ（統合ブランチでの直接作業を回避する安全側設計）
  - 編集ソースは facet `facets/instructions/issue-fix.md`。`.claude/skills/` と `.agents/skills/` の SKILL.md は facet build で再生成

### Fixed

- **`packages/audit`: ルーティング適合率メトリクスの修復と秘密情報マスキングの統一（全パッケージレビュー指摘対応）**: Antigravity（agy）移行後に壊れていた監査機能を修復
  - **エイリアスマージの union 化（Critical）**: `delegation-policy.json` の `aliases` が `cli-tools.yaml` 由来のエイリアスを丸ごと上書きし、`claude-direct` ルーティングの Task 呼び出しが常に `matched=False` に誤記録されていた問題を修正。キーごとに順序保持・重複排除で union する
  - **`detect_route()` の agy 検出追加（Critical）**: codex / gemini のみでルート一致判定から agy が漏れていた問題を修正。単語境界付き正規表現で `bash:agy` を検出し、判定順は `audit-cli.py` と統一（codex → agy → gemini）
  - **`calc_cli_stats` の Counter 化**: antigravity 呼び出しが合計に入るのに内訳・グラフから消えていた問題を修正。`by_tool` 集計を追加し、`dashboard.py` / `dashboard-html.py` も antigravity を表示
  - **SECRET_PATTERNS の共通化**: `audit-prompt.py` に Azure SAS / PEM 秘密鍵の redact パターンが無く、プロンプト経由の秘密情報がマスクされずログに残っていた問題を修正。新設の `hooks/secret_masking.py` に完全版パターンを集約し両 hook から参照
  - **PEM 秘密鍵をブロック全体マスク（PR #108 レビュー対応 / P1）**: PEM パターンが BEGIN 行のみにマッチし鍵本文（base64）と END 行がログに残っていた問題を修正。`-----BEGIN ... PRIVATE KEY-----.*?-----END ... PRIVATE KEY-----`（`re.DOTALL`）でブロック全体を 1 マッチ redact
  - **`detect_route()` を実行ファイル分類へ変更（PR #108 レビュー対応）**: プロンプト本文の "codex"/"agy" 文字列で判定していたため `agy -p 'compare with codex'` が `bash:codex` に誤分類されていた。`_detect_cli_executable()` を新設し、コマンドを `&& || ; |` でセグメント分割して各先頭トークン（env 代入は読み飛ばし）の basename で実行ファイルを判定。プロンプト引数の文字列は分類根拠にしない
  - **テストの秘密情報リテラル分割（CI 対応）**: GitGuardian / Betterleaks が検出していたテスト内の Bearer token / PEM 直書きを文字列連結に分割（実行時の値は不変）
- **`packages/cocoindex`: proxy プロセス管理と設定ファイル書き込みの安全性を強化（全パッケージレビュー指摘対応）**: 無関係プロセスの誤 kill と他ツール設定の破壊を防止
  - **ポート占有 PID の同一性検証（Critical）**: `start_proxy` / `stop_proxy` / `cleanup_orphan` がポートから見つけた PID を無検証で採用・SIGTERM/SIGKILL していた問題を修正。`ps -o command=` で `mcp-proxy` / `proxy_supervisor` のプロセスであることを検証し、検証失敗時は採用せず（start は `proxy_state=failed` + 理由記録）、kill せずクリーンアップのみ行う
  - **破損 JSON の無警告上書き防止**: 構文エラーのある `.mcp.json` / `.gemini/settings.json` を「空」とみなしてユーザーの手動編集ごと上書きしていた問題を修正。非空でパース不能な場合は stderr 警告を出して提供・削除をスキップ
  - **TOML エスケープ**: `.codex/config.toml` 生成時に `command` / `url` の `"` `\` をエスケープし、想定外の値でファイル全体が壊れる問題を修正
  - **proxy 恒久失敗時の stdio フォールバック**: `proxy_state == "failed"` の場合に SSE/HTTP エントリを書き続けて cocoindex-code が使用不能のままになる問題を修正。stdio エントリへフォールバックし "falling back to stdio" を出力（同一 tick 内の自動再起動はしない）
  - **transient failure の永続降格を回避（PR #107 レビュー対応）**: 上記フォールバックが、一時的な起動失敗（ポート衝突・ランチャー不調）でも `failed` 状態を永続化させ、ポートが空いても stdio へ恒久降格したまま再起動されない問題を修正。`failed` かつ**ポートが空いている**場合は stdio に落とさず後続の `start_proxy_background()` による再起動を許し、**ポートを他プロセスが占有している場合のみ** stdio フォールバック（従来の PID 同一性検証による「無関係プロセスを kill しない」安全性は維持）
  - **テストのモジュールロード衝突を解消**: `tests/module_loader.load_module` が呼び出しごとに新しいモジュールを `sys.modules["proxy_manager"]` へ登録するため、`tests/unit/test_proxy_manager.py` との併走時に文字列指定 `@patch("proxy_manager.xxx")` が別オブジェクトを patch して 16 件が収集順依存で失敗していた。package テストに autouse fixture を追加し、各テスト直前に本ファイルの proxy_mgr へ再バインドして収集順に依存しないようにした
- **hook 判定精度と依存整理（agent-routing / codex-suggestions / antigravity-suggestions、全パッケージレビュー指摘対応）**
  - **`is_cli_enabled` を core へ引き上げ**: codex-suggestions / antigravity-suggestions が agent-routing 所有の `route_config` へ try/except 外のトップレベル import で依存し、agent-routing 未導入構成で hook がハードクラッシュしていた問題を修正。`hook_common.is_cli_enabled` に移動し（route_config は再エクスポートで後方互換）、manifest の `depends: ["core"]` と実態を一致させた
  - **agent-routing の単語境界マッチ化**: `"ui" in "quick"`、`"test" in "latest"` 等の部分文字列誤検知で UserPromptSubmit のほぼ毎回誤ルーティング提案が注入されていた問題を修正。英語トリガーは `\b` 境界の正規表現（コンパイルキャッシュ付き）、日本語トリガーは従来の部分一致を維持
  - **codex-suggestions の誤抑制修正**: `str(tool_response)` への "error"/"failed" 部分一致で「エラーハンドリング設計」を含む正常な plan の提案が抑制されていた問題を、構造化フィールド（`is_error` / `error`）のみの判定へ変更
  - **antigravity-suggestions の "version" 過剰抑制修正**: 研究シグナル（RESEARCH_INDICATORS）を抑制パターンより優先する順序に変更し、`"version"` は `"latest version"` / `"what version"` の具体的フレーズへ置き換え
  - **日本語隣接 ASCII トリガーの回帰修正（PR #111 レビュー対応）**: `\b` 単語境界マッチは Python が日本語文字を単語文字として扱うため `ReactのUIを実装して` の `UI` 等が境界なしと判定されマッチしなくなっていた。ASCII 限定 lookaround（`(?<![A-Za-z0-9_])...(?![A-Za-z0-9_])`）へ変更し、日本語隣接 ASCII を検出しつつ `quick` の `ui` 等の誤検知防止は維持
- **`packages/fail-logs` / `packages/reverse`: 書き込み側パストラバーサル防御とドキュメント整合（全パッケージレビュー指摘対応）**
  - **fail-logs 書き込み側のパストラバーサル防御**: 読み込み側（`inject-failure-summary.py`）には realpath 検証があるのに、書き込み側（`capture-failures.py`）は `logs_dir` config 値を無検証で結合しており、`.local.yaml` の `logs_dir: ../../..` でプロジェクト外に書き込めた非対称を修正。共通関数 `hook_common.resolve_path_within()` を新設して両 hook から使用し、project_dir 外を指す場合は `DEFAULT_LOGS_DIR` へフォールバック（失敗記録を黙って捨てない）
  - **reverse README の Antigravity 表記更新**: 実装・配布先 SKILL.md は agy / `antigravity.enabled` へ完全移行済みなのに README だけ旧 Gemini 表記（`gemini.enabled` 等）のままで、設定が効かないと誤解を招く状態を修正（旧設定の読み替え互換の注記も追加）
  - **reverse の manifest depends 宣言**: `depends: []` を実態（cli-tools.yaml と general-purpose / code-reviewer / security-reviewer エージェントへの依存）に合わせ `["core", "agent-routing"]` へ修正
  - **読み側の実効パスフォールバック（PR #114 レビュー対応）**: 書き込み側は無効な `logs_dir` を `DEFAULT_LOGS_DIR` へ退避するのに、読み側（`inject-failure-summary.py`）は設定パスのみ解決して無効なら return していたため、退避された失敗が再発サマリーに載らず学習ループが無効化されていた。読み側にも同じデフォルトフォールバックを適用し両 hook の実効パスを一致させた
- **`packages/codd`: validate の無音化防止と非 ASCII ファイル名対応（全パッケージレビュー指摘対応）**
  - **`checks:` の語彙バリデーション**: 検査レベルに typo（例: `dangling: eror`）があると Finding が error / warning のどちらにも集計されず validate が出力ゼロ・exit 0 になり、CI ゲートがサイレント無効化されていた問題を修正。`normalize_check_level` が `{error, warning, off}` 以外を `ValueError` で拒否する（YAML 1.1 の bare `off` → False 読み替えは維持）
  - **`git diff --name-status -z` への切り替え**: `core.quotePath=true`（デフォルト）で日本語等の非 ASCII ファイル名が 8 進エスケープされ、impact の変更検出から漏れる（silent false negative）問題を修正。NUL 区切りパースで R（rename）/ C（copy）/ D も正しく処理し、C のコピー元を changed に誤算入していた挙動も併せて解消。`_git_output` に `encoding="utf-8"` を明示
- **`packages/quality-gates`: 共有状態のプロジェクトスコープ化と設定判定の一元化（全パッケージレビュー指摘対応）**
  - **/tmp 状態ファイルのプロジェクトスコープ化**: `test-gate-checker` / `post-test-analysis` / `post-implementation-review` が固定パス `/tmp/claude-*-state.json` を共有し、複数プロジェクト並行時に編集件数・テスト結果が相互汚染して閾値判定が誤る問題（Issue #83 と同系統）を修正。`test-tampering-detector` と同じ `get_project_state_key()`（git-common-dir 優先）でプロジェクトごとにネストする形式へ変更し、共有ヘルパー `hooks/quality_gate_config.py` を新設（manifest 宣言済み）。同一リポジトリの worktree 間は tampering-detector と同様に意図的に状態を共有する
  - **`quality_gate.enabled` デフォルトの一元化**: `test-gate-checker.py`（False）と `post-test-analysis.py`（True）で真逆だったデフォルトを、ベース config（`enabled: true`）と対称な True に統一（`QUALITY_GATE_ENABLED_DEFAULT` を共有モジュールに定義）
  - **`review_suggested` のリセット経路追加**: 一度提案すると二度と提案されなかった `post-implementation-review` に TTL（24 時間、定数化）による再アームと、提案時のカウンタリセットを追加。7 フック中唯一テストが無かった同 hook に初のテスト（閾値・TTL・プロジェクト分離・main() E2E）を新設
  - **状態更新のロック + アトミック書き込み（PR #112 レビュー対応）**: プロジェクトスコープ状態の read-modify-write がロックなし・非アトミックで、並行 worktree/セッションで lost update や書き込み中断による JSON 破損（全プロジェクト分喪失）が起きうる問題を修正。単一トランザクション API `update_project_scoped_state()` を新設し、`fcntl.flock` による排他区間で read → mutate → write（tmp + `os.replace`）を実行して TOCTOU を構造的に排除（`context_store.py` の既存 flock パターンを踏襲）。`post-implementation-review` の更新もこの API 経由に統一
  - **`DEFAULT_TEST_GATE_STATE` の重複解消（PR #112 レビュー対応）**: 同一の共有状態ファイルを使う `test-gate-checker` / `post-test-analysis` が独自に持っていたデフォルト状態辞書を `quality_gate_config.py` に集約し、両 hook から import してスキーマドリフトを防止
- **`packages/core`: `write_json` のアトミック化と plan-gate のフェイルオープン修正（全パッケージレビュー指摘対応）**: hook の並列実行・タイムアウト kill に対する書き込み安全性を改善
  - **`write_json` アトミック化**: `open(path, "w")` の直接上書きを「一時ファイル書き込み → `os.replace()`」へ変更。書き込み途中に他 hook が読んで不完全 JSON を掴む競合（`working-context.json` / `plan-gate.json`）と、SessionStart の 15 秒タイムアウト kill による `.mcp.json` 等の破損（cocoindex の provision も本関数を使用）を防止。例外時は一時ファイルを削除して再送出。既存ファイルのパーミッション（例: mode 0600 の `.mcp.json`）は `os.replace` で失われないよう一時ファイルへ複製してから置換する
  - **plan-gate の `subagent_type: null` フェイルオープン修正**: `tool_input.get("subagent_type", "").lower()` は値が `null` のとき `None.lower()` で例外になり、`@safe_hook_execution` が握りつぶして「ブロックすべき実装エージェント呼び出しが素通り」していた。plan-gate 系 3 hook（check/set/clear）の stdin 読みを `hook_common.read_hook_input()` に、フィールド取得を None 安全な `get_field()` に統一
  - **入力バリデーションの底上げ（PR #106 レビュー対応）**: `read_hook_input()` はトップレベル JSON が dict でない（list / string 等）場合に `{}` を返すよう正規化し、`data.get(...)` での例外による同種のフェイルオープンを全 hook で防止。`get_field()` は非文字列 truthy 値（整数等）を `str` 化して後続の `.lower()` クラッシュを回避
  - 回帰テスト追加: `subagent_type: null` / 非文字列 / `tool_input` 欠落・null / トップレベル非 dict、`write_json` のラウンドトリップ・一時ファイル非残存・パーミッション保持・`os.replace` 失敗時クリーンアップ
- **`packages/tmux-monitor`: シェルインジェクション修正と hook ハング・リソースリーク対策（全パッケージレビュー指摘対応）**
  - **ディレクトリ名経由のシェルコマンドインジェクション（Critical）**: `project_name`（`basename(cwd)`）を tmux が `$SHELL -c` で実行する文字列へ無エスケープ埋め込みしていた 2 箇所（respawn-pane / new-session）を修正。`shell_quote()` を `tmux_common.py` へ共通化し、`build_wait_cmd()` 抽出で動的値のみエスケープ（`$(date)` の意図的展開は維持）
  - **`run_tmux()` / `ps` への timeout 追加**: 同期 hook から呼ばれる subprocess に timeout（5 秒）が無く、tmux/ps ハングが Claude Code 全操作のブロックに直結していた問題を修正。`TimeoutExpired` は非ゼロ returncode の疑似結果へフォールバック
  - **孤児クリーンアップの整合**: PID 検出失敗時のフォールバックキー（16 進）のセッション・info ファイルが `isdigit()` 判定に合わず永久残留していた問題と、削除対象が 3 拡張子のみで `.shared-dir` / `.task-queue` と shared-dir 実体（`/tmp/claude-shared-*`）が異常終了時に永続リークしていた問題を修正。session-end と同じ 5 拡張子 + 実体削除に統一（`remove_session_files()` 共通化）
  - **`tmux-subagent-start.py` の `main()` 分割**: 約 150 行・ネスト 4-5 段を責務ごとの 5 関数へ純粋抽出（挙動不変、回帰テスト付き）
  - **フォールバッククリーンアップの誤削除防止（PR #109 レビュー対応）**: フォールバックキーのクリーンアップ判定が current `project_name` から tmux セッション名を再構成していたため、後続プロジェクトの起動時に別プロジェクトのフォールバックセッション（`.tmux-session` / `.shared-dir` / キュー）を誤削除しうる問題を修正。記録された `.tmux-session` の実名で生存判定し、現在の prefix で始まらない他プロジェクトの session info には触れない
- **配布基盤: ユーザー編集ファイルの保護（全パッケージレビュー指摘対応）**: 配布時 SHA-256 ハッシュを `orchestra.json`（`file_hashes`）に記録し、変更検知で破壊的操作を防止
  - **`uninstall` の無条件削除防止（Critical）**: config / agents ファイルを diff 確認なしで `unlink()` していた問題を修正。削除前にハッシュ比較し、ユーザー編集済み・ハッシュ未記録（旧 install 由来）は警告してスキップ（安全側）。dry-run でも同じ判定を表示
  - **`install` 再実行の無条件上書き防止**: `run_initial_sync()` に `sync_engine.needs_sync()` ゲートを追加し SessionStart 側の同期と挙動を一致。ユーザー変更が静かに消える問題を解消
  - **`install` の config コピーもハッシュ保護（PR #110 レビュー対応）**: `run_initial_sync()` 以外に `install()` 内の config コピーループが hash 比較なしで無条件 `copy2` していたため、「編集 → uninstall（保護スキップ）→ 再 install」でユーザー編集が消えていた（Codex 実機再現）。`_copy_config_if_safe()` ヘルパーで uninstall と対称の変更検知を適用（編集済みは警告してスキップ。ただし hash 未記録時はコピーを通す＝非破壊操作の自己修復を優先）
  - **`patch_all_agents` の所有権チェック**: `.claude/agents/*.md` 全件を対象にしていた model パッチを、インストール済みパッケージの manifest `agents` 宣言から構築した allowlist のみに限定。ユーザー独自エージェントの `model:` が毎 SessionStart で上書きされる問題を解消
  - 後方互換: `file_hashes` の無い既存 `orchestra.json` でも全機能が動作（未記録ファイルは削除スキップの安全側）

## [0.2.9] - 2026-06-26

### Fixed

- **quality-gates のパイプマスク誤検知を修正（Issue #83）**: `quality_gate` イベントの `passed` 判定を `exit_code == 0` 単独から `failure_detector.analyze` の 2 段判定（exit_code + 出力パターン）へ統一。`pytest ... | tail -30` のようにパイプで終了コードがマスクされた失敗を `passed: false` と正しく記録し、`block_on_failed_test` 有効時はブロックする
  - `post-test-analysis.py` の独自 `is_test_failure()` を削除し `packages/core/hooks/failure_detector.py` に一本化（検知ロジックの重複解消）。`extract_failure_summary` は存続
  - `emit_quality_gate_event` は呼び出し側が導出した `gate_passed` を受け取る形に変更。payload キー（command/exit_code/passed/output_excerpt/blocking）は不変で後方互換。検知根拠を示す `detected_by`（`exit_code` / `output_pattern`）を任意で追記
- **`/image-gen` スキルの画像生成失敗を修正（codex 0.140.0 対応・実機 E2E 検証済）**: codex-cli 0.140.0 への更新で `image-generator` エージェントの呼び出し契約が壊れていた問題を修正。実機の生成検証で原因を特定し対処した（赤リンゴ画像の出力まで確認）
  - **保存回帰の解決（`--enable imagegenext` 必須）**: codex 0.140.0 の `exec` モードは built-in `image_gen` の画像を**ディスクに保存しなくなっていた**（`image_generation_end` イベントから `saved_path` キーが消失。画像は base64 で返るのみ）。0.137.0 からの回帰で、`--enable imagegenext` フラグを付けると保存が復活する。これが無いと `~/.codex/generated_images/` は空のままで、エージェントが過去の画像を誤って掴む（虚偽成功）原因になっていた
  - **保存ファイル名の変化に追従**: imagegenext 有効時の保存名は `ig_*.png` ではなく `call_*.png`。鮮度ガードの検索を両パターン対応（`\( -name 'call_*.png' -o -name 'ig_*.png' \)`）に更新
  - **鮮度ガードの手動迂回を明示的に禁止**: 鮮度判定で対象なしのとき `ls -t | head` 等で session ディレクトリを漁って「最新ファイル」を掴む improvise を禁止（無関係な古い画像を誤コピーして虚偽成功する実害を確認）。対象なしは必ず FAILURE 報告
  - **sandbox レベル回帰**: `--sandbox workspace-write` だけでは `image_gen` の in-process app-server が `Operation not permitted` で起動しない（backend 通信に network が必要）。`-c sandbox_workspace_write.network_access=true` で **network のみ開放**し、FS は `workspace-write`（repo 内に OS 強制で限定）のまま維持。`danger-full-access` は untrusted prompt 経由の悪用を避けるため**採用しない**
  - **`--full-auto` 廃止**: codex 0.140.0 で deprecated（`--sandbox` に統合）のためコマンドから削除。併せて `-c model_reasoning_effort=low` を指定（default effort は自己評価ループで長時間ハングするため必須）
  - 設計改訂は ADR-20260605-023 の Update（2026-06-17）に記録

### Added

- **`packages/codd`: ドキュメント整合性レイヤー（CODD 思想の独立パッケージ・essential 化）**: 設計書・ADR・計画・ルール・指示書の依存関係をドキュメント先頭のフロントマター（`codd:` ブロック）で宣言し、`scan` で依存グラフを構築（`.claude/codd/graph.jsonl`）、`validate` で整合性を検証する。`core` のみ依存
  - **検査**: dangling（リンク切れ）/ duplicate / cycle（循環）/ unknown（未定義 kind・relation・status）を error、missing_frontmatter / orphan（孤立）/ drift（上流が下流より新しい追従漏れ疑い）を warning として検出。error 検出時は非ゼロ終了（CI/フック組み込み可）。drift の時刻ソースは `git log -1 --format=%ct`（未コミットは mtime フォールバック）
  - **配布**: essential プリセットに追加し常時有効化。`config/codd.yaml` で scope glob・kind/relation 語彙・検査レベル・グラフ保存先を制御（`.local.yaml` 上書き対応）。スキル `/codd-scan`・`/codd-validate`、ルール `codd-frontmatter-policy` を facet build で配布
  - **生成スキル連携**: `design` / `design-tracker` / `task-state` スキルが成果物（要件・設計・ADR・Plans.md）に `codd:` フロントマターを自動付与するよう改修。導入先プロジェクトが essential セットアップだけで生成ドキュメントを CODD 管理下に置ける
  - **方針**: 1 ファイル = 1 ノード。依存宣言の正本はフロントマター 1 箇所（外部 doc_links.yaml は作らない）。impact 分析（Green/Amber/Gray）・hook 自動配線・CI verdict・コード⇔ドキュメントトレースは Phase 2/3（別 Issue #94〜#98）。設計と決定は `docs/design/codd-coherence-layer.md` / ADR-20260624-026 に記録
- `packages/fail-logs`: AI の失敗イベントを記録する基盤パッケージ（`core` のみ依存）。PostToolUse hook（`capture-failures.py`）がツール実行エラー・テスト/lint 失敗・外部 CLI 失敗を検知し、**失敗のみ**を `.claude/logs/fail-logs/failures.jsonl`（audit v1 互換スキーマ・所有者限定 `0600`・機密マスク済み）に追記する。「失敗を蓄積して次回以降に活かす」学習ループの記録基盤（活用は次フェーズ）
  - 失敗検知ロジックを `packages/core/hooks/failure_detector.py`（純粋関数）に集約。`exit_code` が 0/欠落でも test/lint コマンドの出力に失敗マーカーがあれば失敗と判定する 2 段構成で、`pytest ... | tail` のようにパイプで終了コードがマスクされる誤検知を回避
  - `config/fail-logs.yaml` で全体の有効/無効・失敗種別ごとのトグル・抜粋文字数・保存先を制御（`.local.yaml` 上書き対応）
  - 責務境界: `audit`=compliance/observability、`quality-gates`=ゲート + 合格率分母、`fail-logs`=失敗知識の蓄積。`quality_gate` emit は存続させ後方互換を維持。設計と移行パスは ADR-20260612-025 に記録
  - 次フェーズの課題（失敗サマリー注入・教訓のルール化・quality-gates への detector 適用によるパイプマスクバグ修正・差し戻し検知）を Issue #81〜#85 として登録
- `docs/adr/ADR-20260612-025.md`: fail-logs 新設と失敗検知ロジック共通化の設計判断を ADR として記録

### Changed

- **`/reverse` の Phase 1（走査）をサブエージェント委譲化（試作）**: Phase 1 の重い処理（統計収集・エントリポイント抽出・Antigravity 概観・`scope.md` 合成）を新規 `reverse-coordinator` サブエージェントに委譲し、メインオーケストレーターには **要約＋成果物パスのみ** を返すようにした。中間 JSON（`stats.json` / `entrypoints.json`）と Antigravity 生出力がメインコンテキストに流入しなくなる（コンテキスト保護）。ユーザー確認ゲート（AskUserQuestion: 続行/再実行/中止）は従来どおりメインに残置し、Phase 2〜5 は不変
  - 新規エージェント `reverse-coordinator`（`tools` に `Agent` を含みネスト起動可能）を **`reverse` パッケージに同梱**（skill と同一パッケージ）。内部で Antigravity スキャンを nested 起動する（メイン→coordinator→agy の深さ 2〜3）。`antigravity.enabled: false` 時は coordinator 内で Read/Grep/Glob フォールバック
  - ルーティング tool は `cli-tools.yaml` に明示登録せず、未登録エージェントの既定（`claude-direct`）に委ねる。これにより `agent-routing` パッケージから reverse 固有の参照を排除し、`orchex install reverse` 単体でも agent が同梱・`agent-routing` 単体でも宙ぶらりんな agent が残らないようにした
  - まず Phase 1 のみの試作（検証後に Phase 2〜3 へ段階展開予定）。`reverse-coordinator` は `/reverse` スキル内部から Task 起動される専用エージェントのため、キーワードルーティング（`AGENT_TRIGGERS`）の対象外
- **cli-language ポリシーの重複出力を排除**: `cli-language` policy を参照する rule composition を `orchestra-usage` のみに集約し、`codex-delegation` / `antigravity-delegation` の composition からは参照を外した（`policies: []`）。これまで 3 つの生成ルール（`.claude/rules/*.md`）に同一の「CLI Language Policy」ブロックが inline され 3 回重複していたが、毎セッション読み込まれるルール群から約 3.6KB の重複を削減。全ルールは同時ロードされるため委譲ルール側からの参照可能性は不変で、instruction 本文・振る舞いは変更なし
- **外部 CLI 向けスキルの出力先を `.agents/skills/` に統一**: facet build の非 claude ターゲットが生成する SKILL.md の出力先を `.codex/skills/` → `.agents/skills/` に変更。`.agents/skills/` は Codex CLI と Antigravity CLI（agy）の両方がプロジェクトローカルで自動検出する共有ディレクトリ（agy 1.0.7 / Codex 0.139 で実機確認）。これにより、これまで同期されていなかった agy へのスキル配布が解決
  - 移行: 横展開先の旧 `.codex/skills/{name}` に残る facet スキルは、facet build 時に **facet manifest 記録分のみ**を対象に一度だけ削除（`_cleanup_legacy_codex_skills`）。template 配布の `context-loader` 等（manifest 非記録）・手書きファイル・`.codex/config.toml`・execpolicy 用 `.codex/rules/*.rules` は対象外。symlink は辿らない
  - 単一ビルド（`orchex facet build --target codex --name <skill>` 等の `build_one`）でも対象スキルの旧 `.codex/skills/<name>` を掃除するよう修正。これまで一括ビルド（`build_all`）でしか掃除されず、targeted rebuild 時に旧パスの重複スキルが残る問題を解消。cleanup の `shutil.rmtree`/`unlink` は `OSError` を捕捉し、1 件の失敗で全体が止まらないようにした
  - ターゲット名（`codex`）・manifest 配置は現状維持（`.agents/skills/` は config なしで自動検出されるため `.codex/config.toml` 変更は不要）

### Removed

- **外部 CLI へのルール同期を廃止**: facet build の非 claude ターゲットでルール composition をビルドしないように変更（`build_one` で skip）。Claude のルール（`.claude/rules/*.md` は振る舞い指示）と Codex/agy のルール（execpolicy 等のコマンドポリシー）は思想が異なり、Markdown ルールを外部 CLI に同期する意味がないとの判断
  - 移行: 旧 `.codex/rules/*.md`（生成物）は facet build 時に削除（`_cleanup_legacy_codex_rules`）。execpolicy 用 `.codex/rules/*.rules` は保持。`.claude/rules/` は従来どおり生成。単一ビルド（`build_one`）で非 claude ルールが skip される際にも、対象の旧 `.codex/rules/<name>.md` を掃除する
  - 各プロジェクトが Codex/agy のルール（コマンドポリシー等）をどう設定するかは別途検討（このリポジトリ対象外）
- **LLM モデル名ハードコードの SSOT 参照化**: モデルを変更してもテストが壊れない状態に整理
  - Codex コマンド生成 hook 4 本（`route_config.py` / `check-codex-before-write.py` / `check-codex-after-plan.py` / `post-test-analysis.py`）のフォールバック既定値（model / sandbox.analysis / flags）を `hook_common` の定数（`DEFAULT_CODEX_MODEL` ほか）に集約。各 hook に散在していた既定値の重複・値ズレを解消し、フォールバックモデルを `gpt-5.3-codex` → `gpt-5.5` に統一。これらの定数は config が読めない障害時のみ使う最終安全網であり、`cli-tools.yaml` とは意図的に独立（同期不要）
  - `packages/core/tests/test_config_loading.py`: 実 `cli-tools.yaml` のモデル値を literal で比較していた 2 テストを、同じ yaml を独立に読んで期待値を導出する方式に変更。`codex.model` / `antigravity.model` を変更してもテストが壊れない（非空 str・allowlist 包含の構造契約は維持）

## [0.2.8] - 2026-06-12

### Changed

- **Gemini CLI → Anti-Gravity CLI（agy）移行**: Google の方針変更（Gemini CLI 廃止・Antigravity への移行）に伴い、リサーチ系 CLI 連携を `agy` に置き換え
  - `cli-tools.yaml`: `antigravity:` セクションを新設（`model: gemini-3.1-pro-high`、`model_allowlist`、`requires_sandbox_disable: false`）、`gemini:` セクションを廃止。`agents.researcher.tool` は `antigravity` に変更
  - 後方互換: 横展開先の `.local.yaml` に残る旧 `gemini` 設定は読み込み時に正規化（`hook_common.normalize_cli_tools_config`）。`gemini.enabled: false` は `antigravity.enabled` に反映、`agents.*.tool: gemini` は `antigravity` に読み替え、`gemini.model` は Gemini CLI 固有値のため引き継がない
  - agy は無効なモデル slug でも exit 0 でデフォルトに黙ってフォールバックするため、コマンド提案時に `model_allowlist` と突合して `[WARN]` を付与
  - `packages/gemini-suggestions` を `packages/antigravity-suggestions` にリネーム。hook は `suggest-antigravity-research.py`（`[Antigravity Suggestion]` 出力、`agy -p '...' --model <slug>` 提案。agy は stdin 封じ不要）
  - 横展開先の `orchestra.json` に残る旧パッケージ名は SessionStart 時に自動移行（`sync-orchestra.py` の `RENAMED_PACKAGES` 読み替え）。旧 hook 登録は既存の hooks 同期が自動除去
  - facets を antigravity 系にリネーム（`antigravity-system` スキル / `antigravity-delegation`・`antigravity-suggestion-compliance` ルール）。旧 gemini スキル・ルールは facet build の orphan cleanup で自動削除
  - **`GEMINI.md` の生成・配布を廃止**: Antigravity 向け指示は `AGENTS.md` に統合（`context_files.fragments` による `codex.md` + `antigravity.md` のセクション合成。Codex CLI / Antigravity CLI 共用）。横展開先の旧 `.gemini/GEMINI.md` は生成物マーカーを確認した上で context sync 時に自動削除（手書きファイルは保持）
  - `templates/gemini/`（GEMINI.md / settings.json / skills）と `templates/context/gemini.md` を削除
  - cocoindex: MCP プロビジョニングのターゲットを `targets.antigravity` に改名（出力先は agy の仕様に合わせて `.gemini/settings.json` を維持。旧 `targets.gemini` の `enabled: false` は読み替え）
  - audit: `agy -p` / `--print` / `--prompt` の呼び出しを `tool: antigravity` の `cli_call` として記録（旧 `gemini -p` 検知はレガシーログ用に残置）。checkpoint スクリプトも antigravity 集計に対応
  - 設計判断を ADR-20260612-024 として記録

### Fixed

- `codex exec` の非対話実行で stdin を封じていなかった問題を修正。stdin が開いたままだと "Reading additional input from stdin..." で無限ハングするため（特にバックグラウンド実行・サブエージェント実行時）、コマンド生成 hook 4 本（`route_config.py` / `check-codex-before-write.py` / `check-codex-after-plan.py` / `post-test-analysis.py`）が提案するコマンドと、全ドキュメント・エージェント定義・テンプレートのコマンド例に `< /dev/null` を追加。`audit-cli.py` のプロンプト抽出正規表現も `< /dev/null` 付きコマンドに対応
- `codex-delegation` ルールに「Non-Interactive 実行（MUST）」セクションを新設（stdin 封じ・タイムアウト・exit code 判定・ハング調査プロトコル。無効モデル名が 400 リトライループで無限ハングに見える事象の調査手順を含む）
- `packages/core/tests/test_config_loading.py` のモデル期待値を実際の設定値（`gpt-5.5`）に追従

### Added

- `packages/image-generation`: Claude Code から API キー不要・非対話で Codex 組み込み `image_gen`（ChatGPT 認証, 本物の AI 画像生成）を呼ぶ `/image-gen <プロンプト>` スキルと `image-generator` サブエージェントを追加した自己完結パッケージ（`core` のみ依存）。エージェントは入力サニタイズ・出力パス境界検証・PNG/サイズ/キーワード検証・sandbox 二層構造ポリシーを内包し、CLI ログでメインコンテキストを汚さないよう生成を委譲する。モデルは `config/image-generation.yaml` の `image_model`（既定 `gpt-5.5`）。出力先デフォルトは `generated-images/`（`--out` で変更可・`.gitignore` 管理）。起動は Claude のネイティブ subagent dispatch ＋ `/image-gen` からの明示 `Task()` で行い、agent-routing への登録（`cli-tools.yaml` / `route_config.py`）は持たない。設計は ADR-023
- `docs/adr/ADR-20260605-023.md`: Codex 画像生成統合の設計（sandbox 二層構造・呼び出し契約・モデル既定 `gpt-5.5`・自己完結パッケージ化・リスク）を ADR として記録

## [0.2.7] - 2026-05-13

### Changed

- `agent-routing`: 未分類のリサーチ入力を `Gemini` 固定ではなく `researcher` 基点の config-driven 解決に変更。`cli-tools.yaml` / `.local.yaml` の `agents.researcher.tool` に追従するようにした
- `quality-gates` / `audit`: quality gate の責務を整理し、判定と block は `quality-gates`、監査ログと集計は `audit` が担う構成に変更
- `cocoindex`: proxy モードを proxy-only に変更。`proxy.enabled: true` 時は stdio fallback を行わず、決定論的 URL と state file、reconnect 通知で扱うようにした
- `cocoindex`: proxy 実体を supervisor 管理に変更。外向き URL を維持したまま inner `mcp-proxy` を転送し、`idle_timeout` ベースの自動停止を追加
- `audit/scripts/dashboard-html.py`: `-o` 未指定時のデフォルト出力先を `.claude/YYYYMMDD-dashboard.html` に変更。`-o -` で stdout 出力をサポート
- `orchex scripts`: スクリプト一覧に説明（description）カラムと使い方ヒントを追加
- `packages/audit/manifest.json`: scripts エントリを `{path, description}` オブジェクト形式に拡張（文字列形式との後方互換あり）

### Added

- `cocoindex`: `start-mcp-proxy.py` と `notify-proxy-reconnect.py` を追加し、`.claude/state/cocoindex-proxy.json` / `.claude/state/cocoindex-sessions/<session_id>.json` による runtime state 管理を導入
- `cocoindex`: `proxy_supervisor.py` を追加し、`active_clients` と `idle` 状態を持つ proxy supervisor を導入
- `scripts/lib/orchestra_models.py`: `ScriptEntry` データクラスを追加（manifest の scripts 値を型安全に扱う）
- `packages/audit/README.md`: audit パッケージの使い方ドキュメントを追加
- `packages/git-workflow/scripts/resolve_base_branch.py`: PR の base branch を `--base` 明示指定 > 環境変数 `AI_ORCHESTRA_BASE_BRANCH` > merge-base 自動推定 > fallback (`main`) の優先順で解決する CLI を追加。`main` + `stage` 等の多段ブランチ運用に対応。候補が同距離の場合は `staging` / `stage` 系を `main` / `master` より優先する (#63)
- `packages/reverse/`: 既存コードベースのリバースエンジニアリングを 5 フェーズ対話型で実行する `/reverse` スキルを追加。`collect-stats.py` / `find-entrypoints.py` / `collect-todos.py` / `generate-mermaid.py` の言語非依存補助スクリプト 4 本を同梱し、Gemini 主体で依存グラフ・機能抽出・設計書・負債レポートを生成する
- `docs/adr/ADR-20260513-019.md`: スキル/ルールは必ずパッケージ manifest に登録する（孤立 composition の禁止）ポリシーを ADR として記録
- `tests/unit/test_composition_manifest_consistency.py`: 全 composition が manifest に登録されていることを検証する pytest を追加（ADR-019 の強制機構）

### Changed

- `pr-create` / `issue-fix` / `pr-standards`: PR 作成時の base branch を `main` 固定から resolver スクリプト経由の解決に切り替え。`/pr-create --base <branch>` で明示指定可能 (#63)

### Fixed

- `agent-routing`: `このPDF見てください` のような入力が大小文字不一致で Gemini fallback に乗らなかった問題を修正し、`researcher` ルーティングに統一
- `quality-gates/test-gate-checker.py`: 旧 `route-audit/orchestration-flags.json` 参照を廃止し、現行 `audit/audit-flags.json` を正として読むよう修正
- `quality-gates/post-test-analysis.py`: quality gate の pass/fail を exit code 基準へ戻し、`ruff check` / `mypy` を再び gate 対象に含めるよう修正
- `cocoindex/proxy_manager.py`: `project_dir` の別表現 (`/tmp` / `/private/tmp` など) で別ポートになる問題を修正し、proxy status / 再利用判定の不整合を解消
- `audit/hooks/event_logger.py`: worktree 環境でログが分散する問題を修正。全 worktree のログを root worktree の `.claude/logs/audit/` に集約するようにした
- `packages/core/manifest.json`: `handoff` スキルがどの manifest にも登録されていない孤立状態だったため、`core` の skills 配列に追加してライフサイクル管理対象とした
- `scripts/lib/facet_builder.py`: composition の `scripts:` でサブディレクトリ込みのパスを指定した場合に、スキル配下に二重ネストで配置される問題を修正。`Path(sname).name` で basename のみを使い `.claude/skills/<name>/scripts/<file>` のフラット構造に統一した

## [0.2.6] - 2026-04-13

### Added

- `audit/scripts/dashboard-html.py`: 既存ログを横断集計し Chart.js で可視化する HTML ダッシュボード生成スクリプトを追加 (#31)
- `audit/scripts/dashboard_stats.py`: テキスト / HTML 両ダッシュボードで共有する集計ロジックモジュールを新設
- `quality-gates/test-tampering-detector.py`: PostToolUse で `it.skip()` / `@pytest.mark.skip` / `eslint-disable` / `noqa` / `type: ignore` の追加と、`rm` / `git rm` によるテストファイル削除を検出して警告する品質ゲートを追加

## [0.2.5] - 2026-04-12

### Changed

- `pr-standards` ポリシーのブランチプレフィックス→ラベル対応表を GitHub の実ラベル体系 (`bug` / `enhancement` / `documentation` / `refactor` / `task`) に合わせて更新。`gh pr create` がラベル未存在で失敗する問題を解消 (`facets/policies/pr-standards.md`、`pr-create` / `issue-fix` スキル再生成)
- `CONTEXT_SPECS` をパッケージ manifest の `context_files` から動的に構築するようリファクタ。`orchestra-manager.py` のハードコード定義を廃止し、`core` / `codex-suggestions` / `gemini-suggestions` の manifest に `source` / `template` キーを追加。`Package` dataclass に `context_files` フィールドを追加し、`init()` の hardcoded テンプレートコピーも init リストを SSOT とする whitelist 方式のデータ駆動ループに置換 (#45)

### Fixed

- `quality-gates/turn-end-summary.py` の Stop hook 出力が Claude Code のスキーマ違反（`hookSpecificOutput` は Stop では不可）となり `JSON validation failed` を起こしていた問題を修正。`systemMessage` フィールドに変更

## [0.2.4] - 2026-04-11

### Added

- `/handoff` スキル: Claude Code のレート制限時に Codex CLI へタスクを引き継ぐ指示書ファイルを生成
- `/pr-create` スキル: 現在のブランチから PR を作成（テンプレート自動生成・ラベル自動決定）
- `pr-standards` ポリシー: PR 作成ルールを `pr-create` と `issue-fix` で共通化
- `context_files` key in package manifests for context file ownership (#36)
- `required_package` field in CONTEXT_SPECS for data-driven distribution (#36)
- `escalation-strategy` ルール: コンテキスト節約のためのツール選択ガイドライン（Glob → Grep count → Grep files → Grep content → Read offset/limit の段階的絞り込み、判断基準、アンチパターン）を `core` パッケージに追加 (#9)
- 探索系サブエージェント定義にコンテキスト効率セクションを追加: `general-purpose`, `researcher`, `code-reviewer`, `debugger`, `architecture-reviewer` (#11)
- `audit` パッケージ: `route-audit` + `cli-logging` を統合した統一イベントログ監査基盤 (#38)
  - 統一スキーマ v1（`v`, `ts`, `sid`, `eid`, `type`, `tid`, `ptid`, `aid`, `ctx`, `data`）
  - セッション単位のログローテーション（`sessions/{session_id}.jsonl`）
  - 新規イベント: `session_start`, `session_end`, `subagent_start`, `subagent_end`
  - トレース ID によるプロンプト→ルーティング→ツール実行の呼び出しチェーン追跡
  - CLI 呼び出しのエラー分類（timeout, auth, rate_limit 等）と生レスポンス記録
- 新しい hook イベントへの対応（Claude Code の最新 hook API に合わせた拡張）
  - `core/precompact-dump.py`: PreCompact イベントで working-context と Plans.md を
    `.claude/context/shared/precompact-{timestamp}.md` に退避（圧縮前の重要情報退避）
  - `audit/audit-instructions-loaded.py`: InstructionsLoaded イベントで CLAUDE.md / ルール等の
    ロード状況（`load_reason`, `file_path`, `globs`）を audit v1 ログに記録
  - `quality-gates/turn-end-summary.py`: Stop イベントでターン終了サマリーを注入
    （編集ファイル数、Plans.md の WIP/TODO/blocked 件数、lint 未実行リマインダー）
  - audit 統一スキーマに `instructions_loaded`, `turn_end`, `precompact` イベント型を追加
- `quality-gates/check-context-optimization.py`: PreToolUse(Read|Grep|Bash) で非効率な
  ツール使用 (Read 全文読み・Grep content モード乱用・Bash の cat/grep/find 等) を検出し、
  エスカレーション戦略への切り替えを提案する Hook を追加 (#10)
  - `audit-flags.json` に `features.context_optimization` フラグを追加（閾値・無効化対応）

### Changed

- `issue-workflow` パッケージを `git-workflow` に改名（責務拡大に伴う名称整理）
- `issue-fix` の PR 作成ロジックを PR Standards Policy 参照に簡素化
- Context templates now use `<YOUR_...>` placeholders instead of ai-orchestra-specific content (#37)
- AGENTS.md / GEMINI.md distribution is now conditional on package install state (#36)
- `route-audit` + `cli-logging` を `audit` パッケージに統合（#38）
- `/design` スキル: 既存コードがあるプロジェクトでは Phase 0（既存コード調査と影響範囲分析）を必ず先行実施するよう変更。`researcher` サブエージェント経由で中粒度の影響範囲（直接変更対象／依存関係／リスク）を調査し、成果物を `.claude/docs/impact-analysis/{date}_{slug}.md` に出力する

### Fixed

- `quality-gates` の `lint-on-save.py` が、編集ファイルの種別に応じて formatter / linter を切り替えられるよう改善

## [0.2.3] - 2026-03-30

### Added

- `release-readiness` を強化し、`pyright` を導入。あわせて release workflow を追加 (#26)

### Fixed

- `inject-shared-context` の hook 出力フォーマットを修正 (#27)

## [0.2.2] - 2026-03-22

### Added

- `review` のレビュー自動修正ループ機能を追加 (#21)
- facet composition に Knowledge 層と Scripts を導入 (#24)

### Changed

- manifest-SSOT アーキテクチャへの移行に伴い、`packages/skills` を廃止 (#22)
- `packages/rules` を廃止し、facet build へ完全委譲する構成に整理 (#25)

## [0.2.1] - 2026-03-22

### Added

- ファセットシステムを導入し、E2E テストを追加 (#19)

### Changed

- モジュール分割を進め、ドキュメント体系を整理 (#19)

## [0.2.0] - 2026-03-14

### Added

- コンテキスト共有基盤と指示書テンプレート管理を導入 (#17)

### Changed

- `design-tracker` の運用乖離と migration guide の記載不整合を整理 (#16)

## [0.1.0] - 2026-03-06

### Added

- AI Orchestra の初期リリース
- Claude Code + Codex CLI + Gemini CLI のエージェントルーティング
- `Plans.md` による SSOT タスク管理
- PyPI パッケージ `orchex` として公開
- hook による自動品質ゲート
