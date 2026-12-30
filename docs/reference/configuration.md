---
codd:
  node_id: "design:configuration"
  kind: design
  status: active
  depends_on:
    - id: "design:architecture"
      relation: references
  owner: ai-orchestra
---

# 設定リファレンス

**更新日**: 2026-04-09
AI Orchestra の全設定ファイルとオプションの詳細。

---

## レイヤード構成

AI Orchestra の設定はベースファイルとローカル上書きファイルの2層で管理される。

```
.claude/config/{package_name}/
  {name}.yaml          ← ベース設定（ai-orchestra から自動同期）
  {name}.local.yaml    ← プロジェクト固有の上書き（手動作成、同期対象外）
```

**動作原理:**

1. ベースファイル（`{name}.yaml`）を読み込む
2. ローカルファイル（`{name}.local.yaml`）が存在すれば、定義されたキーでベースを上書き（deep merge）
3. ローカルに未定義のキーはベースの値を継続使用

ローカルファイルは `sync-orchestra.py` の同期対象外のため、プロジェクト固有のカスタマイズが上書きされることはない。

---

## cli-tools.yaml

**パス:** `.claude/config/agent-routing/cli-tools.yaml`
**パッケージ:** agent-routing

エージェントルーティング・CLI ツール・モデル設定の中核ファイル。

### codex セクション

Codex CLI の全体設定。

```yaml
codex:
  # Codex CLI の有効/無効。false にすると全 codex エージェントが claude-direct にフォールバック
  enabled: true

  # codex exec --model <この値> で使用されるモデル名
  model: gpt-5.3-codex

  # サンドボックスモード
  sandbox:
    # 分析・レビュー用（ファイル変更不可）
    analysis: read-only
    # 実装・修正用（ワークスペース内のファイル変更可）
    implementation: workspace-write

  # codex exec に常に付与するフラグ（sandbox を無効化・上書きするフラグ
  # --full-auto / --sandbox / --dangerously-bypass-approvals-and-sandbox 等を書くと Codex は使われない）
  flags: ""

  # sandbox 外での実行が必要か（codex 0.145 系は sandbox 内で app-server 初期化に失敗する。Issue #85）
  requires_sandbox_disable: true
```

| キー                       | 型     | デフォルト        | 説明                                                                                    |
| -------------------------- | ------ | ----------------- | --------------------------------------------------------------------------------------- |
| `enabled`                  | bool   | `true`            | `false` で Codex 呼び出しを全停止                                                       |
| `model`                    | string | `gpt-5.3-codex`   | Codex CLI で使用するモデル                                                              |
| `sandbox.analysis`         | string | `read-only`       | 分析用サンドボックスモード                                                              |
| `sandbox.implementation`   | string | `workspace-write` | 実装用サンドボックスモード                                                              |
| `flags`                    | string | `""`              | Codex CLI に常時付与するフラグ（sandbox を上書きするフラグを含むと Codex は使われない） |
| `requires_sandbox_disable` | bool   | `true`            | sandbox 外での実行が必要か                                                              |

### antigravity セクション

Antigravity CLI（agy）の全体設定。改変していない `agy` を `agy -p` で呼ぶ形に限って使う（ADR-20261201-074）。旧 `gemini:` キー（`.local.yaml` 残存分）は読み替えず、使われない（警告のうえ `claude-direct` として扱う）。

```yaml
antigravity:
  # Antigravity CLI の有効/無効。false にすると tool: antigravity のエージェントは claude-direct に戻る
  enabled: true

  # agy -p "..." --model <この値> で使用されるモデル slug。空文字で CLI デフォルトを使用
  # 接尾辞付きの名前（-high 等）を使い、--effort とは併用しない（agy が exit 1 で止まる）
  model: gemini-4-neon-high

  # model の妥当性チェック用 allowlist（未掲載モデルは [WARN] を付ける。agy 1.5 は無効なモデル名を exit 1 で止める）
  model_allowlist:
    - gemini-4-neon-xhigh
    - gemini-4-neon-high
    # ...（`agy models` の出力。cli-tools.yaml 参照）

  # agy コマンドに常に付与するフラグ（--dangerously-skip-permissions を含むと agy は使われない）
  flags: ""
```

| キー                       | 型     | デフォルト           | 説明                                                                     |
| -------------------------- | ------ | -------------------- | ------------------------------------------------------------------------ |
| `enabled`                  | bool   | `true`               | `false` で Antigravity 呼び出しを全停止（`agy` を使わないプロジェクト向け） |
| `model`                    | string | `gemini-4-neon-high` | agy で使用するモデル slug                                                |
| `model_allowlist`          | list   | `agy models` の ID   | slug 妥当性チェック用（無効な slug は agy が exit 1 で止める）           |
| `flags`                    | string | `""`                 | agy に常時付与するフラグ                                                 |

agy は Claude Code の sandbox の中で実行する（`requires_sandbox_disable` は持たない。通信先の許可は `antigravity-system` スキルを参照）。
`agy` が未導入・使えない・空の回答のときも、エージェントは `claude-direct` に戻る。モデルは `scripts/set-model.py antigravity <model>`（`task model:antigravity`）で切り替えられる。

### subagent セクション

Claude Code サブエージェントの設定。

```yaml
subagent:
  # 全エージェント .md のフロントマター model に適用されるデフォルトモデル
  # sync-orchestra.py が SessionStart 時にこの値で .md を自動パッチする
  # 選択肢: sonnet, opus, haiku
  default_model: sonnet
```

| キー            | 型     | デフォルト | 説明                                                            |
| --------------- | ------ | ---------- | --------------------------------------------------------------- |
| `default_model` | string | `sonnet`   | 全エージェントのデフォルトモデル（`sonnet` / `opus` / `haiku`） |

### language セクション

言語プロトコル設定。

```yaml
language:
  cli_query: english # Codex/Antigravity への質問言語
  user_output: japanese # ユーザーへの出力言語
```

### review セクション

`/review` スキルの自動修正ループ設定。

```yaml
review:
  # 最大ループ回数（レビュー → 修正 → 再レビューのサイクル上限）
  max_loops: 3

  # 通過基準: critical_zero = Critical が 0 件で通過
  pass_threshold: critical_zero

  # true の場合、Critical 指摘を自動修正して再レビューする
  auto_fix: true

  # true の場合、Phase 3.5 で finding-verifier が Critical/High 指摘を反証検証する
  verify_findings: true
```

| キー              | 型     | デフォルト      | 説明                                                                                   |
| ----------------- | ------ | --------------- | -------------------------------------------------------------------------------------- |
| `max_loops`       | int    | `3`             | 自動修正ループの上限回数                                                               |
| `pass_threshold`  | string | `critical_zero` | `/review` の通過基準                                                                   |
| `auto_fix`        | bool   | `true`          | Critical 指摘の自動修正ループを有効化                                                  |
| `verify_findings` | bool   | `true`          | `finding-verifier` による指摘検証（Phase 3.5）を有効化。`false` で従来動作（検証なし） |

### agents セクション

各エージェントのルーティング設定。

```yaml
agents:
  { agent_name }:
    tool: codex | antigravity | claude-direct | auto | api
    api_profile: research # tool: api のときに使用するプロファイル
    sandbox: workspace-write # codex 使用時のサンドボックスモード（任意）
    model: null # エージェント固有のモデル上書き（任意）
```

| `tool` 値       | 動作                                                     |
| --------------- | -------------------------------------------------------- |
| `codex`         | Codex CLI を使用                                         |
| `antigravity`   | Antigravity CLI（agy）を使用。利用不可なら claude-direct  |
| `claude-direct` | 外部 CLI を呼ばず Claude で処理                          |
| `auto`          | タスク種別に応じて自動選択                               |
| `api`           | api_profile の API を使用。利用不可なら claude-direct     |

#### デフォルトのルーティング

| tool 値         | エージェント                                                                                                                                                                                                                                                                                                                                        |
| --------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `claude-direct` | architect, api-designer, code-reviewer, finding-verifier, security-reviewer, performance-reviewer, adversarial-reviewer, ux-reviewer, architecture-reviewer, auth-designer, data-modeler, docs-writer, planner, prompt-engineer, requirements, specialized-mcp-builder, support-executive-summary-generator, testing-reality-checker, engineering-privacy-engineer, engineering-identity-access-engineer, engineering-payments-billing-engineer, engineering-database-reliability-engineer, engineering-minimal-change-engineer |
| `codex`         | ai-dev, backend-go-dev, backend-python-dev, backend-ts-dev, debugger, frontend-dev, rag-engineer, spec-writer, tester                                                                                                                                                                                                                                               |
| `auto`          | ai-architect, general-purpose                                                                                                                                                                                                                                                                                                                       |
| `antigravity`   | researcher, spec-reviewer, reverse-coordinator（spec-reviewer・reverse-coordinator は該当箇所の収集に agy を使い、判定は Claude） |
| `api`           | 既定では無し（`.local.yaml` で researcher は `api_profile: research`、spec-reviewer・reverse-coordinator は `api_profile: repo-reader` を選べる） |

### implementation_routing セクション

メインのセッションがコードを直接書く量を制限し、担当の実装エージェントへ振り分ける（`impl-routing-guard.py`。ADR-20261129-072）。既定で有効。

```yaml
implementation_routing:
  enabled: true # false で止める
  max_direct_lines: 10 # 人の入力 1 回あたり、メインが直接書いてよい変更行数の合計
  default_agent: general-purpose # 表にないコード、担当が導入されていないとき
  test_agent: tester # test_patterns に当たるファイル
  code_extensions: [.py, .ts, .tsx, .go, ...] # 判定の対象にするコードの拡張子
  test_patterns: ["test_*.py", "*_test.py", "*.test.*", "*.spec.*", "tests/**", ...]
  extensions: # 拡張子 → 担当（既定の対応表）
    .py: backend-python-dev
    .go: backend-go-dev
    .tsx: frontend-dev
  paths: [] # プロジェクトの上書き。上から照合し、最初に一致したものを使う
```

- 担当は `paths` → `test_patterns` → `extensions` → `default_agent` の順で決まる。`/` を含まないパターンはファイル名、含むパターンはプロジェクトからの相対パスで照合する（`fnmatch`。`*` は `/` もまたぐ）
- 対象は、メインのセッション（サブエージェントの中ではない）がプロジェクト内のコードファイルを `Edit` / `Write` / `MultiEdit` / `NotebookEdit` で編集するときだけ。`.claude/` 配下、プロジェクトの外、コード以外のファイルは対象外
- 上限を超える編集は拒否され、担当のエージェントと、あと何行まで直接直せるかが示される。合計は人の入力のたびに数え直す
- Bash による書き込みは止めず、コードファイルへの書き込みと推定したものを audit の `impl_routing`（`decision: bash_write`）に記録する
- 既定の対応表で担当が決まるのは `.py`（backend-python-dev）、`.go`（backend-go-dev）、`.tsx`・`.jsx`・`.vue`・`.svelte`・`.css`・`.scss`（frontend-dev）と、テストファイル（tester）。`.ts`・`.js` など表にないコードは general-purpose になる。TypeScript が中心のプロジェクトは `paths` か `extensions` で上書きする。サーバー・CLI・MCP サーバーなどのバックエンドの TypeScript は `backend-ts-dev` を選べる（`.ts` はフロントにも使うため、既定の表には入れていない）
- `.local.yaml` との重ね方: `extensions` はキーごとに重なる。`paths`・`test_patterns`・`code_extensions` のような配列は、local に書くとベースの配列を置き換える（1 つ足すだけでも全件を書く）
- 不正な値は、その要素だけを捨てて stderr に 1 行警告を出す。`enabled` は `false`（`0`、文字列の `false` / `off` / `no` / `0` / `disabled` も可）で止まる。`implementation_routing: false` と書いても止まる
- 担当名は、英数字で始まり英数字と `_` `.` `:` `-` だけからなる 64 文字以内の名前にする（拒否の理由文に入るため、合わない名前は捨てる）。`paths` で指定した担当は、`.claude/agents` に無くても置き換えない
- 既知の制限:
  - 行数は編集の直前に数えるので、失敗した編集や権限の確認で断った編集の分も合計に入る（次の人の入力で 0 に戻る）
  - 共通の先頭と末尾を除いた残りが 300 行を超える編集は、比べずに多いほうの行数として数える。1 回の Write で離れた複数の場所を直すと、実際より多く数えて拒否されることがある。小さな修正は Edit で行う
  - 設定の YAML が読めない（構文エラーなど）と既定値で動き、`enabled: false` も効かない。確実に止めるには環境変数 `ORCHEX_IMPL_ROUTING=off` を使う
  - `.claude` が symlink だと合計を保存できず、1 回ごとの判定になる（stderr に警告が出る）
  - 同じセッションの合計のロックを 2 秒待っても取れないときも、その編集の行数だけで判定する（stderr に同じ警告が出る。その編集の行数は合計に足されない）
- 合計の状態は `.claude/state/impl-routing/` にセッションごとのファイルで持つ。人の入力のときに、7 日より古いファイル（現在のセッションの分を除く）を消す

プロジェクトで担当を変える例（`cli-tools.local.yaml`）:

```yaml
implementation_routing:
  paths:
    - pattern: "web/**/*.test.ts" # paths はテストの判定より先に効くので、テストを tester に残すときは先に書く
      agent: tester
    - pattern: "web/**"
      agent: frontend-dev
    - pattern: "server/**"
      agent: backend-ts-dev
```

計画やスキルで担当を前もって決めるときは、hook と同じ関数で解く CLI を使う。`/order`・`/review`（自動修正）・`/tdd` はこの CLI で担当を決める。

```bash
"${AI_ORCHESTRA_PYTHON:-python3}" "$AI_ORCHESTRA_DIR/packages/agent-routing/scripts/resolve_impl_agent.py" --project "$PWD" server/app.ts web/App.tsx web/lib/a.test.ts README.md
# server/app.ts	backend-ts-dev	paths	-
# web/App.tsx	frontend-dev	paths	-
# web/lib/a.test.ts	tester	paths	test
# README.md	-	not_code	-
```

- 出力はパスごとに `path<TAB>agent<TAB>source<TAB>test` の 1 行。`source` は担当の決まり方（`paths` / `test_patterns` / `extensions` / `default` / `not_installed`）か、対象にならない理由（`not_code` / `claude_dir` / `outside_project`。このとき `agent` は `-`）
- 4 列目は、パスが `test_patterns` に当たれば `test`、当たらなければ `-`（`agent` が `-` の行も `-`）。担当の決まり方によらず、`paths` で担当が決まったテストも `test` になる。`/order` はこの列でテストのファイルを見分け、実装と一緒に書くテストを実装のタスクに含める（ADR-20261129-073）
- `paths` に、`test_patterns` に当たらないパターンでテストの行を書くとき（例: `*.itest.ts`）は、そのパターンを `test_patterns` にも足す。足さないと `/order` がテストのファイルと見なさず、実装とテストのタスクが分かれる
- hook と同じ Python（`AI_ORCHESTRA_PYTHON`）で実行する。PyYAML の無い Python で実行すると設定を読めず、既定の担当が出る
- `--project` を省くと `CLAUDE_PROJECT_DIR`、それも無ければカレントディレクトリを使う。相対パスはプロジェクトのルートを基準に解く（カレントディレクトリではない）。パスは存在しなくてよい
- `enabled: false` や `ORCHEX_IMPL_ROUTING=off` でも担当を出す（止まるのは編集の直前の判定だけ）

止める方法:

- プロジェクト全体: `cli-tools.local.yaml` で `implementation_routing.enabled: false`
- 一時的に緩める: `max_direct_lines` を上げる
- メインそのものが実装役になるヘッドレス実行: loop-harness の LP-2 の Maker は自動で止まる（子プロセスの環境に `ORCHEX_IMPL_ROUTING=off` が入る）。TAKT など、ほかのヘッドレス実行では、起動する環境に `ORCHEX_IMPL_ROUTING=off`（`0` / `false` / `no` / `disabled` も可）を渡す

### api セクション

API 機能は `orchex[llm]` で導入する。キーは環境変数または `orchex auth set <provider>` で登録し、YAML には保存しない。
`api.providers` は anthropic / openai / gemini ごとの設定、`api.profiles` は用途に依存しない呼び出し設定を持つ。
既定のプロファイルは research（gemini、Web検索・添付・リポジトリの読み取り道具を許可、出力上限16384、timeout 120秒）、repo-reader（gemini、リポジトリの読み取り道具を許可、出力上限16384）、claude（anthropic、添付・リポジトリの読み取り道具を許可、上限と effort は省略時の値）。
claude は既定ではどのエージェントにも結び付かない。`.local.yaml` で `tool: api`（`api_profile: claude`）にしたエージェントと、`--profile claude` を指定した `orchex llm` だけが使う。
spec-reviewerとreverse-coordinatorは既定では `tool: antigravity` で（2026-12-02 の比較評価で採用）、`.local.yaml` で `tool: api`（`api_profile: repo-reader`）にするとrepo-readerに結び付く。researcherは既定では `tool: antigravity` で、`.local.yaml` で `tool: api`（`api_profile: research`）にするとresearchに結び付く。APIは該当箇所や資料を集め、裏取りと判定はClaude自身が行う。キー未設定・プロバイダ無効・SDK未導入の場合は理由付きでclaude-directに戻る。各社の既定モデルは配布する `cli-tools.yaml` を参照する。

```yaml
# .claude/config/agent-routing/cli-tools.local.yaml
api:
  profiles:
    review:
      provider: anthropic
      # model を省略すると api.providers.anthropic.model を使う
      features:
        web_search: false
        attachments: true
      limits:
        timeout_sec: 60
        max_output_tokens: 4096
```

`orchex llm ask --profile review "質問"` で呼び出せる。プロファイルの追加にコード変更は不要。
local は既存の deep_merge 規則に従い、mapping はキーごとに上書きし、配列は置き換える。

| 設定 | 意味 |
|------|------|
| `api.providers.<provider>.enabled` | 真偽値。省略時は true |
| `api.providers.<provider>.model` | プロファイルで model を省略した場合のモデル |
| `api.providers.<provider>.model_allowlist` | モデル候補の文字列配列。省略時・空配列は照合しない。範囲外は警告して実行する。配列以外や文字列以外の要素は不正 |
| `api.profiles.<name>.provider` | anthropic / openai / gemini のいずれか。対応する `api.providers.<provider>` の mapping が必須。プロファイルで model を指定する場合、その mapping は空でもよい |
| `api.profiles.<name>.model` | プロバイダの model より優先する任意の上書き。省略時は `api.providers.<provider>.model` を使い、両方に無い場合は不正。どちらから得た値にも下記のモデル名の文字制限を適用する。プロバイダの model で補完されるのはキーを省略したときだけで、`model: null` を明示すると補完されず、不正になる |
| `api.profiles.<name>.features.web_search` | 真偽値。省略時は false。許可時だけ各社の検索機能を付ける |
| `api.profiles.<name>.features.attachments` | 真偽値。省略時は false。`--attach` を許可する |
| `api.profiles.<name>.limits.timeout_sec` | 正の有限数の秒。省略時は120秒 |
| `api.profiles.<name>.limits.max_output_tokens` | 正の整数。省略時は provider が anthropic なら16000、それ以外は4096 |
| `api.profiles.<name>.effort` | 任意。`low`・`medium`・`high`・`xhigh`・`max` のいずれか（大文字小文字を区別）。provider が anthropic のプロファイルだけに書ける。ほかのプロバイダに書いた場合と、ほかの値（空文字・null を含む）は不正。省略時は ask が `medium`、agent はモデルの既定（ADR-20261215-078）。adaptive thinking を使うモデル（Claude 4.6 以降）向けで、モデルが受け付けない値は API エラーになる。古いモデル（Sonnet 4.5・Haiku 4.5 など）では、agent は any-llm が予算型の thinking（出力上限から 1024 を引いた量まで）に変換するため、回答が出力上限で切れやすい |

`features`・`limits` の未知のキーは検査されず、無視される。一方、`tools` は下記のagent用設定のとおり、`repo_read` 以外のキーがあると不正になる。

数値の設定に真偽値は指定できない。`max_output_tokens` と、agent用の `max_turns`・
`max_total_tokens`・`rate_limit_attempts` は整数だけを受け付け、`4096.0` のような小数も不正になる。

プロファイル名とモデルは英数字および `_ . : / @ + = -` の一行で指定する。
添付は PNG/JPEG/WebP/GIF/PDF を扱い、Gemini の GIF は拒否する。
`llm ask` は通常1回だけ呼び出す。一時的な `rate_limited` の場合だけ、2秒、4秒と待って
合計3回まで試行する。`quota_exhausted` と `auth_error` は再試行しない。
SDK 内部の自動再試行は無効にする。
Anthropic への `llm ask` は effort を、プロファイルの `effort` があればその値、無ければ `medium` にして送る。`llm agent` はプロファイルに `effort` があるときだけ、adaptive thinking とともにその値を送る。effort を受け付けないモデル（Sonnet 4.5・Haiku 4.5 など）を指定すると、API エラー（終了コード7）になる。出力上限が16000より低い古いモデルを使うプロファイルでは、`max_output_tokens` を指定する。

キーの解決順は `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` / `GEMINI_API_KEY` → `~/.config/orchex/credentials`。
空の環境変数は未設定として扱う。`GOOGLE_API_KEY` は orchex のキー解決には使わない。
`auth status` は設定有無だけを表示する。
プロバイダ無効 → キー未設定 → SDK 未導入の順で最初の理由を選び、routing は claude-direct に戻して note に示す。
プロファイルが不正・未定義の場合も direct に戻す。`[Resolved Routing]` にはキーを含めない。

| llm ask の終了コード | 意味 |
|---------------------|------|
| 0 | 成功 |
| 2 | 引数エラー |
| 3 | キー未設定（auth set の案内付き） |
| 4 | プロバイダ無効 |
| 5 | SDK 未導入 |
| 6 | タイムアウト |
| 7 | API エラー。Anthropic が回答を拒否した場合と、本文が返らなかった場合（出力上限に達した場合を含む）を含む |
| 8 | 設定・添付・ファイル入出力のエラー |
| 9 | 利用枠・残高不足（quota_exhausted） |
| 10 | 再試行後も続く一時的なレート制限（rate_limited） |
| 11 | API の認証・権限エラー（auth_error） |

エラー分類にはHTTPステータスと機械向けコードだけを使い、本文・ヘッダ・キーは出力しない。
OpenAI の429は `insufficient_quota` の場合に利用枠不足、それ以外は一時的な制限とする。
Anthropic は402、`billing_error`、支出上限コードを利用枠不足として扱う。
Gemini は `RESOURCE_EXHAUSTED` の `QuotaFailure.violations[].quotaId` に `PerDay` がある場合を
利用枠不足とし、分単位や詳細のない429は一時的な制限とする。401/403は認証エラー、
Gemini の400に含まれる `ErrorInfo.reason=API_KEY_INVALID` も認証エラーとする。

### 読み取り道具で探索するエージェント

API を呼ぶ全サブエージェントは [`api-system` スキル](../../facets/instructions/api-system.md) に従う（`api-delegation` rule はその案内。ADR-20261219-081）。
一回の検索・添付付きの問い合わせは ask、リポジトリの読取探索は agent を使う。
長時間の agent は毎回新しい出力先を作り、Bash がバックグラウンドへ移しても `exit` を条件に待ってから
`result.json` を読む。待機期限は `max_duration_sec + 2 × timeout_sec`（既定 1140 秒）。
期限までに exit がなければ失敗とする。partial の報告の冒頭には stop_reason と turns を必ず書き、
未確認根拠と重要な主張は Read で裏取りする。コマンド例と終了コード別の対応は上記スキルを参照。
開発者向けの [比較評価の手順](../evaluation/repo-understanding/README.md) は実 API 不要の check と集計テストも提供する。

`orchex llm agent --profile repo-reader [--project DIR] [--output DIR] "質問"` で、
API側のモデルがリポジトリを探索する。呼び出すサブエージェントの用途には依存しない。
researcherを `tool: api`（`api_profile: research`）にした場合は、Web・添付の調査にはask、リポジトリの調査にはagentを選ぶ。

repo-reader は既定で配布されるため、local 設定を追加せずに実行できる。出力上限は16384トークンで、
ほかの上限は既定の30往復・2,000,000トークン・900秒、要求ごとの120秒を使う。
拒否リストや上限を変える場合だけ、次のように任意の local 上書きを追加する。

```yaml
# .claude/config/agent-routing/cli-tools.local.yaml
api:
  profiles:
    repo-reader:
      deny:
        - "docs/internal/*"
      limits:
        max_output_tokens: 8192
```

| agent用設定 | 意味・省略時の値 |
|------------|----------------|
| `tools.repo_read` | 真偽値。省略時false。read_file / list_dir / glob / grepを許可する。`tools` に指定できるキーは `repo_read` だけで、ほかのキーは不正 |
| `deny` | 既定の拒否リストに追加する文字列配列。省略時は空。配列のlocal上書きは置換 |
| `limits.max_turns` | 正の整数。探索の上限、既定30往復 |
| `limits.max_total_tokens` | 正の整数。成功した往復の入力＋出力の累計、既定2,000,000 |
| `limits.max_duration_sec` | 正の有限数。探索の実行時間上限、既定900秒 |
| `limits.rate_limit_attempts` | 正の整数。429の初回を含む試行数、既定3 |
| `limits.rate_limit_initial_delay_sec` | 0以上の有限数。429の初回待ち時間、既定2秒。その後は2倍 |

`tools`・`deny`・上表のagent用 `limits` を検査して使うのは `llm agent` だけで、
`llm ask` はこれらを読み込まない。共通の `limits.timeout_sec`・`limits.max_output_tokens` は両方で検査して使う。

道具の不許可・拒否や、一覧取得後に対象が消えるなどの読取失敗は、短い理由を含む結果としてモデルへ返す。
grep は読めないファイルを飛ばして残りの結果を返し、ループは続行する。ファイルの中身や例外詳細は失敗結果・ログへ含めない。
出力先への書込失敗は従来どおり終了コード8とする。根拠はシステム指示で主張ごとに要求し、
最後の回答と上限到達時のまとめでは、Markdown 本文のあとに単独の `CITATIONS:` 行を置き、
根拠を1行1件 `path:開始行-終了行 | 主張` の形で書くよう求める。JSON での回答は求めない。

```text
## 調査結果
設定はプロファイルごとに解決される。

CITATIONS:
packages/core/hooks/api_profiles.py:75-88 | プロファイルの設定を解決する
```

この形式を最初に読み、コードフェンス（バッククォート・チルダ）の外にある最後の `CITATIONS:` 行で本文と根拠を分ける。
区切りの前後の空白と、根拠行の先頭の `-`・`*`、位置を囲むバッククォートも許容する。
区切りのない地の文の `path:開始行-終了行` からは根拠を抽出しない。
従来の `{"answer": "本文", "citations": [...]}` 形式も読む。
JSON 全体を包む1つの json または言語指定なしのコードフェンスも、内外の空白・改行を取り除いて受理する。
初回の JSON 読み取りに失敗した場合だけ、文字列内の不正なエスケープ（例: 正規表現の `\-`）のバックスラッシュを `\\` にして再読込する。
正しいエスケープ（`\"`、`\\`、`\/`、`\b`、`\f`、`\n`、`\r`、`\t`、`\uXXXX`）と文字列外のバックスラッシュは変更しない。
それでも JSON として読めない場合は、`"path"`・`"start_line"`・`"end_line"` と `"claim"` の組をパターンで拾い、
answer には元の文章をそのまま返す。citations 配列があるときは、その前にある本文内の path 例は拾わない。
claim がない根拠は未確認として残す。
読み取り道具が許可され、どの方法でも根拠を取り出せなかった場合は、原文と空の根拠一覧を返し、
`citations_parse_failed: true` と `unverified_count: null` で読み取り失敗を示す。
この印は status・stop_reason・終了コードを変更せず、complete なら終了コード0のままとする。
印が true の回答は未確認として扱い、自分で Read して裏取りする。
新形式や従来の JSON として認識できた場合（根拠が空の場合も含む）、パターンで根拠を拾えた場合、
または道具が許可されていない場合は印を false とし、
unverified_count は従来どおり未確認根拠の件数を返す。
すべての形式の根拠のverifiedは、ファイルの実在・行範囲・その実行での読取記録の3条件で決める。
不正な根拠要素も未確認として残す。verifiedは主張の意味的な正しさを保証するものではない。

探索上限では未実行の道具にエラー結果を渡し、道具を呼べないまとめを1回だけ要求する。まとめの要求でも道具の定義は変えず、`tool_choice` を `none` にする（途中で道具の定義を変えると Claude の thinking ブロックが無効になるため。ADR-20261215-077）。
rate_limitedだけを設定どおり再試行し、quota_exhausted / auth_errorは即時停止する。
再試行待ちも実行時間に含める。実行時間の判定はAPI要求の間で行い、
進行中の要求はtimeout_secに従う。上限後のまとめは探索の予算外で行う。
まとめがAPIエラーで失敗した場合は、そのエラーを停止理由にして直前の回答を保持する。
最終回答・まとめ・途中の道具呼び出しが出力上限で切れた場合は、partial / output_truncated で即時停止する。
切れた道具引数は解析・実行せず、再試行や追加のまとめは行わない。まとめが切れた場合も、
探索上限の停止理由を output_truncated に置き換える。空でない本文を保持し、空なら直前の回答を保持する。
上限に達する前に本文も道具の呼び出しも無い応答が返った場合は、partial / empty_response で停止し、直前の回答を返さずanswerを空にする。
モデルが回答を止めた応答（any-llm の finish_reason が content_filter。Anthropic の refusal、Gemini の SAFETY・RECITATION など）は、
道具を実行せず、まとめも求めずに partial / content_filter で停止し、answerを空にする。まとめの往復で起きた場合も停止理由を content_filter にする。

結果JSONは次の形式で、成功・部分結果とも同じフィールドを持つ。

```json
{
  "status": "complete",
  "stop_reason": null,
  "turns": 2,
  "tokens": {"input": 100, "output": 30, "total": 130},
  "answer": "回答本文",
  "citations": [
    {"path": "src/a.py", "start_line": 10, "end_line": 20, "claim": "主張", "verified": true}
  ],
  "files_read": ["src/a.py"],
  "unverified_count": 0,
  "citations_parse_failed": false
}
```

turnsとtokensは成功した往復だけを数え、まとめも含む。失敗した試行の使用量は含めない。
途中停止時にも最後の回答・読取一覧・使用量を保持する。SDKの生データは公開せず、キーのエコーは伏せる。

`--output` がなければ結果JSONをstdoutへ返す。指定時は、空の出力先を実行開始前に確認・占有し、
途中のturnsとtokensを `progress.json`、結果を `result.json`、最後に終了コードと改行を `exit` へ書く。
ファイルは一時ファイルから原子的に置き換える。APIエラーでも部分結果とexitを残す。
設定・利用可否のエラーでは結果がない場合もexitを残す。使用済み出力先には書き込まない。
入出力自体が失敗した場合は、ファイルの完備を保証できない。

| llm agentの終了コード | status / stop_reason または意味 |
|----------------------|--------------------------------|
| 0 | complete / null |
| 12 | partial / max_turns・token_limit・timeout（探索上限）、output_truncated（出力上限で切れた）、empty_response（本文も道具の呼び出しも無い応答）、content_filter（モデルが回答を止めた） |
| 9 | partial / quota_exhausted |
| 10 | partial / rate_limited（再試行後も回復しない） |
| 11 | partial / auth_error |
| 6 | partial / api_timeout（1要求のタイムアウト） |
| 7 | partial / api_error |
| 2 | 引数エラー |
| 3 / 4 / 5 | キー未設定 / プロバイダ無効 / SDK未導入 |
| 8 | 設定・ファイル入出力のエラー |
| 13 | 空でない出力先。実行を開始しない |

### 道具付きの1往復を呼ぶ部品

後続の実装からは `lib.llm.providers.call_tool_turn(provider, request, api_key)` を利用できる。
`lib.llm.tool_types` の `ToolSpec`、`UserMessage`、`ToolTurnRequest` で要求を作り、返された
`ToolTurnResponse.message` の `ToolCall`（ID・名前・JSON引数）を受け取る。
次の要求には、元のメッセージ列、返された `AssistantMessage`、
呼び出しIDに対応する `ToolResult` をまとめた `ToolResultsMessage` を渡す。
`AssistantMessage.provider_state` は署名などを保持する不透明な状態なので、同じプロバイダへそのまま戻す。
`ToolResult.is_error` は、失敗結果をJSONの `error` フィールドとしてモデルへ返す指定である。
`SystemMessage` はシステムの指示を表す。`ToolTurnResponse.usage` は
`TokenUsage(input_tokens, output_tokens)` で、使用量がない場合は0を返す。
`ToolTurnResponse.truncated` は出力上限で切れたことを示す真偽値で、既定は false。
any-llm の chat 形式の finish_reason が length の場合に true となる（Gemini の MAX_TOKENS、
Anthropic の max_tokens / model_context_window_exceeded、OpenAI chat の length）。
OpenAI Responses API の incomplete は、この道具付きの入口では使用しない。
truncated が true の場合は tool_calls を空にして返す。

この部品は `any-llm-sdk[gemini]==1.55.0` で3社の形式を変換する。SDKとライブラリは呼び出し時に
読み込むため、基本インストールでは認証・既存CLIの起動に影響しない。
道具の実行とエージェントループは `lib.llm.agent_loop.run_agent_loop` が担当し、この入口自身は再試行しない。
再試行が必要な利用側は `lib.llm.retry.call_with_rate_limit_retry` にoperation、
`max_attempts`（初回を含む回数）、`initial_delay_sec`、必要なら `backoff`（既定2）を渡す。
詳細な選定根拠は [ADR-068](../adr/ADR-20261127-068.md) を参照。

---

## orchestra.json

**パス:** `.claude/orchestra.json`

プロジェクトの AI Orchestra 状態を管理するファイル。`orchex install` 時に自動生成・更新される。

```json
{
  "orchestra_dir": "/path/to/ai-orchestra",
  "installed_packages": ["core", "agent-routing", "quality-gates"],
  "synced_files": [
    "agents/planner.md",
    "agents/code-reviewer.md",
    "config/agent-routing/cli-tools.yaml"
  ],
  "last_sync": "2026-03-21T11:37:04.904409+00:00"
}
```

| キー                 | 説明                                                                         |
| -------------------- | ---------------------------------------------------------------------------- |
| `orchestra_dir`      | ai-orchestra のインストールディレクトリ                                      |
| `installed_packages` | インストール済みパッケージ一覧                                               |
| `synced_files`       | 最後の同期で `.claude/agents/` と `.claude/config/` に配置されたファイル一覧 |
| `last_sync`          | 最終同期日時（ISO 8601）                                                     |

---

## delegation-policy.json

**パス:** `.claude/config/audit/delegation-policy.json`
**パッケージ:** audit

ルーティングルールとエイリアスの定義。

```json
{
  "version": 3,
  "default_route": "claude-direct",
  "helper_routes": ["task:Explore", "task:Plan"],
  "rules": [],
  "aliases": {
    "claude-direct": [
      "skill:commit",
      "skill:memory-tidy",
      "skill:issue-create",
      "skill:issue-fix"
    ]
  }
}
```

| キー            | 説明                                                           |
| --------------- | -------------------------------------------------------------- |
| `version`       | 設定バージョン                                                 |
| `default_route` | デフォルトのルーティング先                                     |
| `helper_routes` | ヘルパーとして許可されるルート                                 |
| `rules`         | カスタムルーティングルール（空の場合は cli-tools.yaml に委譲） |
| `aliases`       | ルートのエイリアス（スキルをルートに紐付け）                   |

---

## audit-flags.json

**パス:** `.claude/config/audit/audit-flags.json`
**パッケージ:** audit

機能フラグの管理。Issue #153 で `quality_gate` / `context_optimization` / `evaluation_set_check` の
機能フラグと `paths.state_dir` を `quality-gates.json`（次節）へ分離し、v3 では audit 固有のフラグ
（`route_audit` / `kpi_scorecard`）だけが残る。

```json
{
  "version": 3,
  "features": {
    "route_audit": {
      "enabled": true,
      "max_excerpt_chars": 160
    },
    "kpi_scorecard": {
      "enabled": true,
      "default_period_days": 7
    }
  },
  "paths": {
    "logs_dir": ".claude/logs/audit"
  }
}
```

| 機能            | 説明                   | デフォルト |
| --------------- | ---------------------- | ---------- |
| `route_audit`   | ルーティング実績の記録 | 有効       |
| `kpi_scorecard` | KPI スコアカード生成   | 有効       |

**移行**: 既存プロジェクトの `audit-flags.local.json` に旧 `quality_gate` / `context_optimization` /
`evaluation_set_check` / `paths.state_dir` が残っていても、`quality-gates` 側のローダーはこれを読まない。
SessionStart 時に `audit-bootstrap.py` が該当を検出すると移行案内を 1 行出力するので、
`.claude/config/quality-gates/quality-gates.local.json` へ移す。

---

## quality-gates.json

**パス:** `.claude/config/quality-gates/quality-gates.json`
**パッケージ:** quality-gates

quality-gates の機能フラグと状態ディレクトリの管理。Issue #153 で `audit-flags.json` から分離した。

```json
{
  "version": 1,
  "features": {
    "quality_gate": {
      "enabled": true,
      "block_on_failed_test": true,
      "test_file_threshold": 3,
      "test_line_threshold": 100
    },
    "context_optimization": {
      "enabled": true,
      "read_line_threshold": 200,
      "max_file_size_bytes": 5242880
    },
    "evaluation_set_check": {
      "enabled": true
    },
    "final_text_enforcer": {
      "enabled": true
    }
  },
  "paths": {
    "state_dir": ".claude/state"
  }
}
```

| 機能                   | 説明                                                     | デフォルト |
| ---------------------- | -------------------------------------------------------- | ---------- |
| `quality_gate`         | 品質ゲート（レビュー提案・テスト分析・ブロック等）の設定 | 有効       |
| `context_optimization` | 大きすぎる読み込みや `cat` 利用の抑制                    | 有効       |
| `evaluation_set_check` | 評価セット突合案内の有効/無効                            | 有効       |
| `final_text_enforcer`  | 最後のテキスト出力を促す Stop hook。`enabled=false` で無効（`quality_gate.enabled=false` でも無効） | 有効 |

`.claude/config/quality-gates/quality-gates.local.json`（opt-out 例）:

```json
{
  "features": {
    "quality_gate": {
      "block_on_failed_test": false
    }
  }
}
```

**旧 `audit-flags.local.json` からの移行**: 実効値の優先順位（後勝ち）は次のとおり。

1. `quality-gates.json`（base）
2. `quality-gates.local.json`（最優先）

`audit-flags.local.json` に残る旧キーは読まれない。詳細は `packages/quality-gates/README.md`
「設定キー」節を参照。

---

## task-memory.yaml

**パス:** `.claude/config/core/task-memory.yaml`
**パッケージ:** core

plan ファイル（`.claude/plans/<slug>.md`）によるタスク管理の設定。plan ファイルの置き場所は固定で、設定では変えられない
（旧キー `plans_file` は ADR-20261027-059 で廃止。残っていても読まれない）。

```yaml
# SessionStart 時にタスク状態サマリーを出力するか
show_summary_on_start: true

# サマリーで表示するタスク合計の最大数（0 = 無制限）
max_display_tasks: 20

# 状態マーカー定義（値は重複不可）
markers:
  todo: "cc:TODO"
  wip: "cc:WIP"
  done: "cc:done"
  blocked: "cc:blocked"
```

---

## sandbox-requirements.json

**パス:** `.claude/config/git-workflow/sandbox-requirements.json`
**パッケージ:** git-workflow

```json
{
  "description": "git-workflow パッケージが必要とする sandbox 設定",
  "sandbox": {
    "excludedCommands": ["gh"]
  },
  "note": "gh は macOS キーリングにアクセスするためサンドボックス外で実行する必要がある"
}
```

---

## ローカル上書きの例

### CLI 未インストール環境

```yaml
# .claude/config/agent-routing/cli-tools.local.yaml
codex:
  enabled: false
antigravity:
  enabled: false
```

### モデル変更のみ

```yaml
# .claude/config/agent-routing/cli-tools.local.yaml
codex:
  model: o3-pro
subagent:
  default_model: opus
```

### 特定エージェントのルーティング変更

```yaml
# .claude/config/agent-routing/cli-tools.local.yaml
agents:
  debugger:
    tool: claude-direct
  researcher:
    tool: claude-direct
```

---

## 設定の反映タイミング

| 変更対象             | 反映タイミング                                   |
| -------------------- | ------------------------------------------------ |
| cli-tools.yaml       | 次回のエージェント呼び出し時（即時）             |
| cli-tools.local.yaml | 次回のエージェント呼び出し時（即時）             |
| audit-flags.json     | 次回の hook 発火時（即時）                       |
| quality-gates.json   | 次回の hook 発火時（即時）                       |
| task-memory.yaml     | 次回セッション開始時（SessionStart hook）        |
| ベースファイル全般   | SessionStart 時に `sync-orchestra.py` で自動同期 |
