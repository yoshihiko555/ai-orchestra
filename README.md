# AI Orchestra

Claude Code用のマルチエージェントオーケストレーションシステム

## 設計思想

AI Orchestra は AI コーディングの実行基盤を 3 つの層で組み立て、さらに「変更しても壊れない」ための整合性層を加えた 4 層で捉える。

| 層                    | 役割                     | AI Orchestra での実体                                                                                                                            |
| --------------------- | ------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Prompt**            | 何を指示するか           | facets（policies / instructions / output-contracts）から合成する Skill・Rule                                                                     |
| **Context**           | 何を踏まえるか           | `AGENTS.md` テンプレート（Claude Code / Codex 共通）、config の階層上書き、`.claude/context/` のセッション間共有                   |
| **Harness**           | どう実行するか           | hooks、agent-routing（30 エージェント）、packages 配布、外部 CLI（Codex / Antigravity）協調                                                      |
| **Coherence（CoDD）** | 変更が入っても整合を保つ | `packages/codd`：各ドキュメントの `codd:` フロントマターで依存を宣言し、`scan` で依存グラフ構築・`validate` で不整合検出・`ack` で追従確認の記録 |

最初の 3 層が「一度うまく動かす」ための基盤であるのに対し、**CoDD（Coherence-Driven Development / 整合性駆動開発）** は「要件や設計が変わったとき、波及先の成果物まで整合を保つ」ことを扱うレイヤー。AI Orchestra ではこれを独立パッケージ `packages/codd`（essential プリセット）として配布レールに載せ、導入先プロジェクトが生成するドキュメントまで整合性管理の対象にする。

CoDD の中核は次の 3 点:

- **依存グラフ構築** — ドキュメント先頭の `codd:` ブロックが依存を宣言し、`scan` がグラフ（`.claude/codd/graph.jsonl`）を組み立てる。
- **変更影響分析** — 上流を変更したとき、どの下流に波及するかをグラフから辿る（Phase 1 はドリフト検出として素朴に、信頼度スコアによる本格分析は Phase 2）。
- **整合性維持** — `validate` がリンク切れ・重複・循環・孤立・ドリフトを検出し、追従漏れをガードレールとして可視化する。ドリフトは追従すべき依存関係だけを上流の変更内容で判定し、中身を見て追従不要なら `ack` が `depends_on[].synced` に確認済みの上流コミットを記録して消す（[利用者ガイド](docs/guides/codd.md) 5 節）。

> 本節は [CoDD の提唱記事](https://zenn.dev/shio_shoppaize/articles/shogun-codd-coherence) の概念を、AI Orchestra の用語（facet / hook / `packages/codd`・scan/validate）に合わせて再構成したもので、原文の転載ではない。実装の詳細は [整合性レイヤー設計](docs/design/codd-coherence-layer.md) と [要件: 整合性ガードレール](docs/requirements/coherence-guardrail.md) を参照。

#### コード⇔ドキュメントのトレーサビリティ（opt-in）

既定では `scan` の対象はドキュメントのみだが、`.claude/config/codd/codd.yaml` の `code_scope.include`（既定: 空 = 無効）にソースファイルの glob を追加すると、ファイル先頭の 1 行注釈からも依存を宣言できる。

```yaml
# .claude/config/codd/codd.yaml
code_scope:
  include:
    - "packages/core/**/*.py"
```

```python
"""
codd:implements design:codd-coherence-layer
codd:node_id code:my-module
"""
```

`//` 系言語（TS/JS/Go/Java/Rust/C 系。`.mjs` / `.cjs` を含む）はファイル先頭の連続する行コメントに同じ記法で書ける。コード注釈由来のリンクは既定 `inline_confidence: 0.7`（doc frontmatter の既定 1.0 より低い信頼度）として扱われ、`codd impact` の下流影響スコアに比例して弱く反映される。詳細は [整合性レイヤー設計 §4.3.1](docs/design/codd-coherence-layer.md) を参照。

#### PR の CI ガードレール

`codd verdict --diff <ref> [--format markdown|json] [--fail-on reject|conditional|never]` は
validate と impact を統合し、`APPROVE` / `CONDITIONAL` / `REJECT` を返す。
既定は `--diff HEAD --format markdown --fail-on reject`。validate error があれば `REJECT`、
未追従の Green / Amber または上流ノードの消失があれば `CONDITIONAL`、それ以外は `APPROVE`。
warning と Gray は参考情報として表示する。

GitHub Actions では `yoshihiko555/ai-orchestra/packages/codd/action@<tag>` を利用できる。
呼び出し側の `actions/checkout@v4` に **`fetch-depth: 0`** を指定する。
action は merge-base から比較し、ジョブ要約と PR コメントに判定を出力する。
JSON 出力は Markdown 本文を含み、無効時は `{"verdict": null, "disabled": true}` を返す。
checkout は `persist-credentials: false` とし、private repo では読み取り権限を持つ
`github-token` を action に渡す。
GitHub App token を使う場合は `comment-author: "<app-slug>[bot]"` を指定する。
未指定時は `/user` の login（取得できなければ `github-actions[bot]`）で既存コメントを探す。GHES の API ホストと認証は自動で切り替える。
導入例・入力・fork PR の扱いは [設計 §4.8.2](docs/design/codd-coherence-layer.md#482-ci-ガードレールissue-97) を参照。

## アーキテクチャ

![アーキテクチャ図](docs/assets/architecture.png)

```
Claude Code (Orchestrator)
    │
    ├── Codex CLI            # `cli-tools.yaml` の設定に応じて利用（役割は config-driven）
    ├── Antigravity CLI (agy) # `cli-tools.yaml` の設定に応じて利用（役割は config-driven）
    │
    ├── $AI_ORCHESTRA_DIR/packages/
    │   ├── core/                     # 共通ユーティリティ
    │   ├── audit/                    # 監査ログ・KPI・ダッシュボード
    │   ├── codex-suggestions/        # Codex 相談提案
    │   ├── codex-harness/            # Codex CLI 向け repo-local ハーネス（hooks/rules/schemas + 非対話 run/review）
    │   ├── quality-gates/      # 品質ゲート
    │   ├── codd/              # ドキュメント整合性レイヤー（scan/validate/ack/impact/verdict）
    │   ├── docker-runtime/    # ハーネス共通 Docker/broker ライフサイクル
    │   ├── skill-evolution/   # スキル実行範囲の記録（v2、注入なし）
    │   └── git-workflow/     # Git/GitHub ワークフロー
    │
    └── 30 Specialized Agents
        ├── Planning: planner, researcher, requirements
        ├── Design: architect, api-designer, data-modeler, auth-designer, spec-writer
        ├── Implementation: frontend-dev, backend-*-dev, ai-*, debugger, tester
        └── Review: code-reviewer, security-reviewer, performance-reviewer, ...
```

### skill-evolution v2

スキル実行範囲を root worktree の `.claude/logs/skill-evolution/runs-YYYYMM.jsonl` に記録します。
lessons や自己申告の指示は注入せず、引数・プロンプト本文・transcript は読み取りません。
`/skill-candidates` で fail-logs の失敗・教訓候補を取り込み、帰属と改善候補を 1 件ずつ確認できます。
シナリオの下書き・全文確認による承認・作業用 worktree への導入・main での `verify-suite` に対応し、Docker backend と承認済みハッシュの一致を確認して改善へ進めます。
改善中の候補は、meta-harness の評価・提案の `--json` の出力と昇格 PR を `link` で結び付け、`confirm-merge` でマージを確かめて昇格済みにします。昇格後は同じスキルの実行の機会と、人が確定した再発を示します（率は出しません）。
一覧は `skill_candidates.py`、状態の変更は承認が必要な `skill_candidates_admin.py` を使います。
既存の Skill・Stop・SubagentStop hook に、UserPromptExpansion（直接起動）・UserPromptSubmit・SubagentStart の記録を追加します。
直接起動（`/<skill>`）の記録には UserPromptExpansion に対応した Claude Code が要ります。対応していない版ではその hook が動かないだけで、ほかの hook は動きます（2.1.319 で、settings にある未知の出来事の名前が無視されることを確認）。
v1 の CLI（`skill_evolution.py`。`purge-v1` を含む）と v1 の設定のキーは、非推奨期間を終えて外しました（ADR-20261108-065）。
v1 のデータ（lessons・metrics・pending・locks）は自動では消しません。不要なら手で消してください（場所は `docs/reference/logging.md` §2）。
`enabled: false` で記録を停止でき、`skill-evolution.local.yaml` の上書きも引き続き使えます。

### 仕組み

- **Hooks**: `$AI_ORCHESTRA_DIR` 環境変数で直接参照（シンボリックリンク不要）
- **Agents/Config**: SessionStart hook (`sync-orchestra.py`) で `$AI_ORCHESTRA_DIR` から `.claude/` に差分コピー
- **Skills/Rules**: `facets/` の composition 定義から `facet build` で SKILL.md / ルール .md を自動生成。rule はメインのセッションと全サブエージェントに毎回読み込まれるので、常に守る指示だけを置き、呼ぶときだけ要る手順はスキル、hook の仕組みの説明は `docs/reference/` に置く（ADR-20261219-081）。外部 CLI を呼ぶエージェントは、`codex-system`・`antigravity-system` を `skills:` で前もって読み込む（ADR-20261219-082）
- **CLI Scripts**: `$AI_ORCHESTRA_DIR/packages/{pkg}/scripts/` を直接実行

`$AI_ORCHESTRA_DIR` は「配布元リポジトリへのポインタ」であり、hook は起動のたびにこのパスを直接実行する。  
通常は `~/.claude/settings.json` の `env.AI_ORCHESTRA_DIR` がメインディレクトリ（安定版 main）を指す。

hook の起動に使う Python は `env.AI_ORCHESTRA_PYTHON` で決まる（`orchex init` / `setup` / `install` /
`enable` が現在のインタプリタを自動設定する）。hook コマンドは
`"${AI_ORCHESTRA_PYTHON:-python3}" "$AI_ORCHESTRA_DIR/..."` の形で登録されるため、hook 起動シェルの
`PATH` 解決に依存しない。別の Python を使いたい場合はこの環境変数を書き換える（削除すると従来どおり
`PATH` の `python3` にフォールバックする）。
スキル・エージェントが起動するスクリプトのうち pyyaml を使うもの（`/loop-issue` の `loop_step.py`、`/handoff` の
`handoff.py`、`image-generator` の `check_image_gen_enabled.py`）も同じ `"${AI_ORCHESTRA_PYTHON:-python3}"` で起動する。

設定値の妥当性は、`init` / `setup` / `install` / `enable` のたびに実際にそのインタプリタを起動して
確認する（起動でき、`requires-python` を満たし、`import yaml` できるか。pyyaml を見るのは、これを
top-level で import する hook があり、欠損時に hook が黙って素通り（fail-open）するため）。起動
できない値（venv の削除、消えたバージョン付きパス、`PATH` 解決はできるが古すぎる system python3、
pyyaml 未導入など）は、警告のうえ自動修復される。逆に、起動できる値は利用者の明示指定として
尊重し上書きしない。

この確認は、コマンドを実行したシェルの一時的な import 経路を引き継がない（`PYTHONPATH` /
`PYTHONHOME` と、`-c` 実行時に載る cwd を外して起動する）。`PYTHONPATH=... orchex init` のような
実行で成立した `import yaml` を根拠にしてしまうと、通常の環境から起動された hook では同じ import が
失敗し、上記の fail-open を呼び戻すためである。user site-packages は無効化しない（実際の hook 起動
時には有効なため）。

自動設定の対象は「消えても `AI_ORCHESTRA_DIR` は生き残る場所の Python」を除いたものに限る。
worktree やプロジェクト直下の venv、一時ディレクトリの Python、および `AI_ORCHESTRA_DIR` の外に
置いた venv（`~/.venvs/...` など）の Python は、その venv を消した時点で全プロジェクトの hook が
起動不能になる（同じ変数で起動する SessionStart 同期も止まるため自動修復も効かない）。そうした
Python から実行した場合は、venv の基底インタプリタ（起動でき、pyyaml を持つ場合のみ）を代わりに
設定し、それも使えなければ警告のみを出して `env.AI_ORCHESTRA_PYTHON` を設定しない。未設定なら
hook は従来どおり `PATH` の `python3` で起動される。固定したい場合は安定した Python のパスを手動で
設定する。
`AI_ORCHESTRA_DIR` の外に置いた venv（clone を uv tool / pipx の venv へ editable で入れた場合など）から
実行し、その venv の Python が起動確認を通るときは、警告に手動設定の候補としてそのパスを示す（書き込みは
しない。その venv を消すと全 hook が起動できなくなる点は変わらない）。

ただし `pip` / `pipx` / `uv tool` で orchex 自体を venv へ入れた場合は例外で、その venv の Python を
設定する。`AI_ORCHESTRA_DIR` も同じ venv の中を指すため、venv が消えればどちらにせよ hook は動かず、
固定をやめても失うものがない（むしろ pyyaml を確実に持つ唯一の Python を手放すことになる）。

> **既存導入プロジェクトへの適用**: `orchex init --project .` を 1 度実行すれば、hook コマンドの表記
> 移行（旧 `python3` 直参照 → 現行表記）と `env.AI_ORCHESTRA_PYTHON` の設定が同時に行われる。
> 表記移行は SessionStart 同期にも載っているが、そこには依存しない。移行前の hook は `PATH` の
> `python3` で起動されるため、その `python3` が壊れている環境では sync hook 自身が起動できず、
> 同期経由の移行が永久に走らないためである。`init` を単独の入口として成立させている。
>
> なお SessionStart 同期は `env.AI_ORCHESTRA_PYTHON` を書かない。sync hook 自身が `PATH` の
> `python3` で起動されうるため、そこで観測したインタプリタを固定すると誤った値を恒久化して
> しまうためである。

#### hook 起動の確認とロールバック

hook が動いていない疑いがあるときは次の順で確認する。

1. `~/.claude/settings.json` の `env.AI_ORCHESTRA_PYTHON` の値を控え、そのパスを直接実行して起動するか確かめる（`<控えた値> -V`。この変数は Claude Code の設定側にあり、対話シェルには export されていない）
2. Claude Code を新規セッションで起動し、SessionStart の `sync-orchestra` hook が実行されるか確認する
3. `PATH` の `python3` へのフォールバックを試す場合は、`~/.claude/settings.json` から `env.AI_ORCHESTRA_PYTHON` のキーごと削除して新規セッションを開く（シェル側での `unset` では変わらない）

**ロールバックの正規手順**は `~/.claude/settings.json` の `env.AI_ORCHESTRA_PYTHON` を削除するか、
正しいインタプリタのパスへ書き換えることである。hook コマンドは `"${AI_ORCHESTRA_PYTHON:-python3}"`
形式なので、キーを削除するだけで `PATH` の `python3` 起動に戻せる。`settings.local.json` を触る
必要はなく、同期で巻き戻されることもない（ただし削除しただけだと、次に `init` / `setup` /
`install` / `enable` を実行したときに未設定として再度自動設定される。`PATH` 解決を恒久的に
選ぶなら、キーを消さず値を `python3` と明示しておく）。

`${VAR:-default}` の展開自体が効かない環境に当たった場合に限り、次の応急処置で hook コマンドを
旧表記へ戻せる。`settings.local.json` は JSON なので、hook コマンド中の引用符は `\"` の形で保存
されている。置換パターンもそのエスケープ形に合わせる（合わせないと 1 件も一致せず、sed は黙って
成功する）。

```bash
# hook コマンドのインタプリタ参照を PATH の python3 直参照へ戻す
sed -i '' 's/\\"${AI_ORCHESTRA_PYTHON:-python3}\\" /python3 /g' .claude/settings.local.json

# JSON として壊れていないか確認する
python3 -m json.tool .claude/settings.local.json > /dev/null
```

ただしこれは恒久的なロールバックではない。旧表記へ戻すと sync hook が動くようになり、次の
SessionStart 同期（および `init` / `install` / `enable`）が表記を現行形式へ書き戻すため、状態が
セッションごとに揺れる。応急処置のあとは必ず上記の `env.AI_ORCHESTRA_PYTHON` 側で決着させること。

### 開発・検証フロー（メンテナ向け）

feature 開発は `git worktree add` で別ディレクトリに切り出す。メインディレクトリは **常に main 固定**で、ここではブランチを切り替えない。

```bash
# feature ブランチを worktree で作成
git worktree add ../ai-orchestra-feat-X -b feature/X origin/main
```

検証時は `AI_ORCHESTRA_DIR` と `OCHE_ROOT` の **2 変数を同時に**インライン上書きして起動する。  
この起動セッションだけ feature 版の hooks/skills/agents で動き、ウィンドウを閉じれば次回起動から安定版（main）に自動復帰する。

```bash
# 検証用プロジェクトのディレクトリで実行
OCHE_ROOT=~/ghq/.../ai-orchestra-feat-X \
AI_ORCHESTRA_DIR=~/ghq/.../ai-orchestra-feat-X claude
```

> **注意**: `AI_ORCHESTRA_DIR`（hooks/sync が参照）と `OCHE_ROOT`（手動 `orche` コマンド）は独立して解決される。片方だけ上書きすると `orche sync` 実行時に安定版から sync され検証環境が汚染される。2 変数は必ず同時に指定すること。  
> 2 変数の同時指定を 1 コマンドに集約する `orche-validate <worktree>` wrapper の追加を推奨する。

検証後、PR を main へ squash merge して worktree を削除する:

```bash
gh pr create --base main --title "feat: X"
# squash merge 後
git worktree remove ../ai-orchestra-feat-X
```

---

## セットアップ

### 1. インストール

```bash
# uv（推奨）
uv tool install orchex

# pip
pip install orchex

# pipx
pipx install orchex
```

インストールした `orchex` は、インストール先の `site-packages/ai_orchestra/` を AI Orchestra のルートとして使う。配布物（wheel / sdist）には `packages/`・`templates/`・`scripts/`・`facets/`・`presets.json` が `ai_orchestra/` 配下に同梱されるため、リポジトリを clone しなくても `facet build` などの全コマンドが動く。

### 2. プロジェクトへのセットアップ

```bash
# チームメンバー向け: 最低限のパッケージを一括インストール
orchex setup essential --project /path/to/project

# 管理者・開発者向け: 全パッケージを一括インストール
orchex setup all --project /path/to/project

# 事前確認（dry-run）
orchex setup essential --project /path/to/project --dry-run
```

プリセットは `presets.json` で定義されています:

- **essential** — core, agent-routing, audit, quality-gates, codd, git-workflow
- **all** — 全パッケージ

> **指示書（AGENTS.md）について**: 指示書は `AGENTS.md` の 1 本で、Claude Code・Codex CLI が共通で読みます（`CLAUDE.md` は配布しません）。Claude Code は **2.1.277 以降**が必要です（`CLAUDE.md` が無いときに `AGENTS.md` を読みます。`/config` の Project instructions を `claude-md` にしている場合や、プロジェクトまたは親ディレクトリに `CLAUDE.md` / `.claude/CLAUDE.md` / `CLAUDE.local.md` がある場合は読まれません）。
> `AGENTS.md` は、プロジェクト固有の記述欄（`<YOUR_PROJECT_NAME>` などの `<YOUR_...>` プレースホルダー。セットアップ後に書き換えてください）と、末尾の `ai-orchestra` 管理ブロック（AI Orchestra の使い方。`orchex context sync` のたびに最新化されるので手編集しない）で構成されます。
> Claude Code の `InstructionsLoaded` hook は直接読み込まれた `AGENTS.md` では発火しないため、audit パッケージの指示書読み込みログには `AGENTS.md` が記録されません。

### 2b. 個別インストール

```bash
# 個別にパッケージをインストールする場合
orchex install core --project /path/to/project
```

orchex が内部で以下を実行:

1. `~/.claude/settings.json` に `env.AI_ORCHESTRA_DIR` と `env.AI_ORCHESTRA_PYTHON`（hook 起動用インタプリタ）を設定（恒久設定に耐える Python が見つからない場合は `env.AI_ORCHESTRA_PYTHON` を設定せず、警告のうえ `PATH` の `python3` へフォールバックする）
2. `.claude/orchestra.json` にパッケージ情報を記録
3. `.claude/settings.local.json` に hooks を登録（`$AI_ORCHESTRA_DIR/packages/...` 参照）
4. `sync-orchestra.py` の SessionStart hook を登録（初回のみ）
5. agents/rules の初回同期を実行（skills は facet build で `.claude/skills/` に直接生成）

### セットアップ完了条件

以下をすべて満たしたらセットアップ完了です:

- `~/.claude/settings.json` に `env.AI_ORCHESTRA_DIR` が設定されている
- `env.AI_ORCHESTRA_PYTHON` が設定されている、**または** 適格な Python がない旨の警告が出たうえで未設定のまま（`PATH` の `python3` へのフォールバック）になっている
- `.claude/settings.local.json` に AI Orchestra の hooks が登録されている
- `.claude/orchestra.json` が存在し、インストール済みパッケージが記録されている
- Claude Code 次回起動時に SessionStart hook が走り `.claude/` 配下へ差分同期される

### 3. 管理コマンド

```bash
# バージョン確認
orchex --version
```

全ログの役割・参照先は `docs/reference/logging.md` を参照。

### 4. パッケージ管理コマンド

```bash
# プロジェクト初期化（setup/install は未初期化なら自動実行するが、明示的な実行も可能）
orchex init --project .

# プリセットで一括セットアップ
orchex setup essential --project .
orchex setup all --project .

# パッケージ一覧
orchex list

# プロジェクトでの導入状況
orchex status --project .

# インストール / アンインストール
orchex install <package> --project .
orchex uninstall <package> --project .

# 一時的な有効化 / 無効化（hooks の登録/解除のみ）
orchex enable <package> --project .
orchex disable <package> --project .

# パッケージ内スクリプトの一覧表示
orchex scripts
orchex scripts --package audit

# AGENTS.md テンプレート管理
orchex context build
orchex context check
orchex context sync --project /path/to/project
orchex context sync --project /path/to/project --force   # 記述欄も含めてファイル全体をひな形で上書き

# 注意: context sync は既存 AGENTS.md の ai-orchestra 管理ブロックだけを最新化し、ブロック外は保持します
#       （管理ブロックが無ければ末尾に追記）。重要度の定義は facets/output-contracts/tiered-review.md から生成されます
# 注意: 旧生成物の CLAUDE.md / .gemini/GEMINI.md は context sync 時に自動削除され、旧生成物の AGENTS.md
#       （Codex 向け）は新しいテンプレートで置き換えられます。手書きの CLAUDE.md は残して警告します

# パッケージ内スクリプトの実行（-- 以降はスクリプトにパススルー）
orchex run audit dashboard
orchex run audit log-viewer --project /path/to/project -- --last 10

# codex-harness: .codex/ へ hash 保護付き配布 + 非対話 run / read-only レビュー
orchex install codex-harness --project /path/to/project
orchex run codex-harness codex_run -- "<task>"
orchex run codex-harness codex_review -- --base main
# 設計資料: docs/design/codex-cli-harness.md
#
# AI_ORCHESTRA_PYTHON: codex-harness の hook を PATH 上の python3 に依存せず、
#   指定した interpreter で実行したい場合に設定する（値は python 実行ファイルの絶対パス。
#   例: venv の bin/python）。codex_run.py / codex_review.py 経由（`orchex run codex-harness ...`）
#   では自動で子プロセスの環境に注入される。対話 TUI や直接の `codex exec` 呼び出しでは
#   この自動注入が効かないため、必要なら自分で export する。未設定時は従来どおり
#   PATH 上の python3 が使われる（no-op、既存動作を変えない）。
export AI_ORCHESTRA_PYTHON=/path/to/venv/bin/python

# dry-run（変更内容を表示のみ）
orchex setup essential --project . --dry-run
orchex install <package> --project . --dry-run
```

### 5. ファセット管理コマンド

スキル・ルールをファセット（Policy / Output Contract / Instruction）から自動生成・管理する。配下ディレクトリの役割は [facets/README.md](facets/README.md)、仕組み全体は [Facet システム解説](docs/guides/facet-system.md) を参照。

![Facet 合成システム](docs/assets/facet.png)

```bash
# 全 composition をビルド（SKILL.md / ルール .md を生成）
orchex facet build --project .

# 単一 composition をビルド
orchex facet build --name review --project .

# 外部 CLI 向けに生成（.agents/skills/ に出力。Codex CLI 用）
orchex facet build --target codex --project .

# 生成済みファイルから instruction をソースに書き戻す（チューニング反映）
orchex facet extract --name review --project .

# 全件書き戻し
orchex facet extract --project .
```

**運用フロー:**

```
facets/policies/*.md         ← 共有ルール（1箇所修正 → 全スキル・ルールに反映）
facets/output-contracts/*.md ← 共有出力形式
facets/instructions/*.md     ← スキル・ルール固有の手順
facets/knowledge/*.md        ← スキルに同梱する参考資料
facets/scripts/*             ← スキルに同梱するスクリプト
facets/compositions/**/*.yaml ← 組み立て定義（skills/ と rules/ に分類）

    ↓ facet build

.claude/skills/{name}/SKILL.md       ← 生成物（Claude Code 用）
.claude/skills/{name}/references/    ← 知識ファイル（knowledge から配布）
.claude/skills/{name}/scripts/       ← スクリプト（scripts から配布）
.claude/rules/{name}.md              ← 生成物（Claude Code 用。composition の frontmatter に paths: を書くと、一致するファイルを扱うときだけ読み込まれる）
.agents/skills/{name}/SKILL.md       ← 生成物（Codex CLI 用）
```

**チューニング後の反映:**

```
/config-tune 等で SKILL.md を直接編集
    ↓
orchex facet extract --name {name}   ← instruction をソースに書き戻し
    ↓
次回 facet build で変更が保持される
```

SessionStart 時に `facet build` が自動実行されるため、通常は手動ビルド不要。

### 自動管理されるファイル

- `.gitignore` — `orchex install` 時に AI Orchestra 用ブロックを追加（`.claude/docs/`, `.claude/logs/`, `.claude/state/` 等）
- `AGENTS.md` — `orchex init` / `install` / `context sync` 時に作成し、以降は末尾の `ai-orchestra` 管理ブロックだけを最新化

### 開発者向け: ソースからのインストール

```bash
git clone https://github.com/yoshihiko555/ai-orchestra.git
cd ai-orchestra
uv tool install -e .
```

---

## 使い方

### エージェント一覧

| カテゴリ         | エージェント                                                                                                |
| ---------------- | ----------------------------------------------------------------------------------------------------------- |
| コア             | `planner` `researcher` `requirements`                                                                       |
| 設計             | `architect` `api-designer` `data-modeler` `auth-designer` `spec-writer`                                     |
| 実装             | `frontend-dev` `backend-python-dev` `backend-go-dev` `backend-ts-dev`                                       |
| AI/ML            | `ai-architect` `ai-dev` `prompt-engineer` `rag-engineer`                                                    |
| テスト・デバッグ | `debugger` `tester`                                                                                         |
| レビュー（実装） | `code-reviewer` `security-reviewer` `performance-reviewer` `adversarial-reviewer`                           |
| レビュー（設計） | `spec-reviewer` `architecture-reviewer` `ux-reviewer`                                                       |
| ドキュメント     | `docs-writer`                                                                                               |
| ユーティリティ   | `general-purpose` `specialized-mcp-builder` `support-executive-summary-generator` `testing-reality-checker` |
| 専門（agency-agents） | `engineering-privacy-engineer` `engineering-identity-access-engineer` `engineering-payments-billing-engineer` `engineering-database-reliability-engineer` `engineering-minimal-change-engineer` |

### エージェントの呼び出し

```
Task(subagent_type="planner", prompt="このタスクを分解して")
Task(subagent_type="code-reviewer", prompt="このコードをレビューして")
```

UserPromptSubmit のエージェント提案は、プロジェクトに `.claude/agents` ディレクトリがあれば、
そこに `<name>.md` が実在するエージェントだけを対象にする。ディレクトリが無い場合は従来の検出を維持する。

既定（`router.engine: keyword`）では、入力のうち依頼の形をした文（「〜して」「〜してください」「please / can you + 動詞」等）だけでトリガー語を照合し、報告・過去形・否定・引用だけの入力には提案しない。
`backend-ts-dev` は `Node.js`、`Hono`、「Express で」、`express server` などで提案する。
`cli-tools.local.yaml` で `router.engine: jev` にし、TypeSafe の API キーを置くと、TypeSafe の Jev で判定する（任意）。入力の先頭最大 1200 文字を、既知の秘密情報・URL 等を伏せたうえで外部（api.typesafe.ai）に送る。使えないときはキーワード判定に戻る。
手順・送る内容・費用・遅れは [提案の判定（`router.engine`）](docs/reference/packages.md#提案の判定routerengine) を参照。

コードの実装は、担当の実装エージェントが行う（ADR-20261129-072）。メインのセッションが人の入力 1 回あたり 10 行を超えてコードを編集しようとすると、`impl-routing-guard.py` が拒否して担当（`backend-python-dev`・`frontend-dev`・`tester` など）を示す。
`/order` は plan ファイルのタスクに、hook と同じ関数で解く CLI（`packages/agent-routing/scripts/resolve_impl_agent.py`）で決めた `担当: <agent>` を書き、`/plan-run`（`/goal`）はその担当に渡す。実装と一緒に書くテストは実装のタスクに含める（ADR-20261129-073）。既定で有効で、止めるには `cli-tools.local.yaml` で `implementation_routing.enabled: false` にする。担当の決め方と緩め方は [implementation_routing セクション](docs/reference/configuration.md#implementation_routing-セクション) を参照。
CLI はパス・担当・判定理由・テスト判定の 4 列を TSV で出す。担当があり、パスが `test_patterns` に当たる行の 4 列目は `test`、それ以外は `-`。ファイルパスと `--project` には、半角スペースを含む印字可能な文字を使える。

Claude Code のプラグイン mattpocock-skills を入れると、次のエージェントは起動時にその手順の本文を読み込む（エージェント定義の `skills:`。ADR-20261218-080）。`debugger` は `diagnosing-bugs`、`tester` と実装エージェント 6 つは `tdd`、`code-reviewer` は `code-review`、`architect`・`architecture-reviewer` は `codebase-design`、`data-modeler` は `domain-modeling`。`/design` も、用語と ADR を扱うときに `domain-modeling` を呼ぶ。ルーティングと `/review` の重要度の形は変わらない。プラグインが無くても、本文が入らないだけで動く。定義の本文に足した手順は、プラグインの有無にかかわらず効く（`debugger` は再現の手段を先に作る、`code-reviewer` は指摘に軸（Standards / Spec）を書く、Codex に書かせるエージェントはテストの規律（境界を先に書く、実装を追認するテストを書かない、1 つのテストずつ進める）を Codex への依頼文に書く）。

`spec-reviewer` と `/reverse` の `reverse-coordinator` は既定で Antigravity CLI（agy）を使い、実装・設計書やリポジトリの概観に必要な該当箇所を集めます（2026-12-02 の比較評価で採用）。裏取りと判定は Claude 自身が行います。`.local.yaml` で `tool: api` と `api_profile: repo-reader` を選ぶと、API の agent で集めます。
`spec-reviewer` と `reverse-coordinator` は、キー未設定・プロバイダ無効・SDK未導入の場合は理由付きで `claude-direct` に戻り、Claude だけで調査を完結させます。

`researcher` は既定で `tool: antigravity` とし、Antigravity CLI（`agy -p`）で Web・ドキュメント・リポジトリを調べます（ADR-20261201-074）。`agy` が未導入・使えない・空の回答のとき、または `antigravity.enabled: false`（`cli-tools.local.yaml`）のときは、理由付きで `claude-direct` に戻り、Claude 自身が Read / Grep / Glob / WebSearch / WebFetch で調査します。API で調べたいときは `cli-tools.local.yaml` で `agents.researcher.tool: api`（`api_profile: research`。Web・添付は `orchex llm ask`、リポジトリは `orchex llm agent`）にします。Antigravity の利用は、改変していない `agy` を `agy -p` で呼ぶ形に限ります（規約上の条件と手順は `antigravity-system` スキル）。

meta-harness の `routing-config` 候補でも `agents.*.tool: api` を指定できます。`api_profile` は既存の設定を引き継ぎ、プロファイルを解決できない場合は `claude-direct` に戻ります。

#### 委譲コマンドの Bash 許可規則

Claude Code のサブエージェントから委譲する `codex exec` と `agy -p` は、claude-mem のツール観測と終了時の要約を無効にする環境変数を、その呼び出しに限って渡します。手動で開く対話セッションや、`/handoff` から開く Codex セッションには、通常どおり利用者の claude-mem 設定が適用されます。 [claude-mem の設定資料](https://github.com/thedotmack/claude-mem/blob/main/docs/public/configuration.mdx#turning-off-the-tool-hooks)

Bash の許可規則で委譲を自動承認している環境では、環境変数付きの呼び出しにも一致する許可規則が必要です。たとえば、すでに `Bash(codex exec:*)` と `Bash(agy -p *)` を許可している場合は、対応する次の規則を `permissions.allow` に追加してください。引数まで限定した規則を使っている場合は、その限定を保ったまま先頭の3変数を追加します。 [Claude Code の権限仕様](https://code.claude.com/docs/en/permissions#wrappers)

```json
{
  "permissions": {
    "allow": [
      "Bash(CLAUDE_MEM_DISABLE_TOOL_HOOKS=1 CLAUDE_MEM_DISABLE_SUMMARY=1 CLAUDE_MEM_DISABLE_OBSERVATION=1 codex exec *)",
      "Bash(CLAUDE_MEM_DISABLE_TOOL_HOOKS=1 CLAUDE_MEM_DISABLE_SUMMARY=1 CLAUDE_MEM_DISABLE_OBSERVATION=1 agy -p *)"
    ]
  }
}
```

### API キーで LLM を一回呼ぶ

API 機能は optional extra です。基本インストールの依存は pyyaml のままです。

```bash
uv tool install --upgrade 'orchex[llm]'
orchex auth set gemini
orchex auth status
orchex llm ask --profile research "最近の変更について一次資料を調べて"
orchex llm ask --profile research --attach ./report.pdf --output ./answer.txt "資料を要約して"
```

キーは非表示のプロンプトで登録します。引数や YAML には書きません。
保存先は `~/.config/orchex/credentials`（ディレクトリ0700、ファイル0600）です。
`ANTHROPIC_API_KEY` / `OPENAI_API_KEY` / `GEMINI_API_KEY` が設定されていれば保存値より優先し、空なら保存値を使います。
`auth status` は設定の有無だけを表示します。

Anthropic は、`orchex auth set anthropic` でキーを登録すると、既定のプロファイル `claude` で呼べます（例: `orchex llm ask --profile claude "質問"`）。
OpenAI を呼ぶときや設定を変えるときは、`cli-tools.local.yaml` の `api.profiles` にプロファイルを追加してください。
既定では両社をエージェントへ結び付けません。モデル、検索・添付の許可、タイムアウト、出力上限と終了コードは
[設定リファレンス](docs/reference/configuration.md#api-セクション)を参照してください。
`--project` で設定を読むプロジェクトを指定できます。`--output` 指定時は回答をファイルに書きます。

`limits.max_output_tokens` の既定は Anthropic が 16000、ほかのプロバイダが 4096 です。プロファイルで指定した値が優先されます。
Anthropic のプロファイルには任意で `effort`（`low`・`medium`・`high`・`xhigh`・`max`）を書けます。`llm ask` はその値を、無ければ `medium` を送ります。`llm agent` は書いたときだけその値を送り、無ければモデルの既定を使います。ほかのプロバイダのプロファイルに書くと設定エラーです。`effort` は adaptive thinking を使うモデル（Claude 4.6 以降）向けです。古いモデル（Sonnet 4.5・Haiku 4.5 など）に書くと、`llm ask` は API エラー（終了コード 7）になり、`llm agent` は any-llm が予算型の thinking に変換して出力上限の大半を thinking に充てるため、回答が出力上限で切れやすくなります。
Anthropic の `llm ask` は応答をストリームで受信します。ストリームでは `timeout_sec` が応答全体ではなく受信の途切れに対して働くため、受信が続いていれば `timeout_sec` を超えても切れません。
検索が `pause_turn` で中断した場合は最大 3 回再開し、各応答の本文をつないで返します。
3 回再開したあとも `pause_turn` が返る場合、モデルが回答を拒否した場合、本文が空の場合（出力上限に達した場合を含む）は終了コード 7 を返します。
出力上限に達した時点で本文があれば、その本文を返します。

利用枠・残高不足、一時的なレート制限、認証エラーは終了コード9・10・11で区別します。
Anthropic のストリーム開始後に届くエラーは、イベントのエラー種別で分類します。
レート制限だけは2秒、4秒と待って合計3回まで試行します。本文・ヘッダ・キーはエラー出力へ含めません。
開発向けには、3社の道具付きメッセージを1往復する共通APIも用意しています。
`orchex llm agent --profile repo-reader "実装を調べて"` では、プロファイルで許可した
読み取り道具を使って探索し、根拠の検証結果を含むJSONを返します。設定例は上記の設定リファレンスを参照してください。
repo-reader は Gemini の読み取り用プロファイルとして既定で配布され、local 設定なしで使えます。spec-reviewer と reverse-coordinator が `.local.yaml` で `tool: api` を選んだときの接続先です（既定は agy）。
`--output ./out` を付けると、空の出力先へ `progress.json`・`result.json`・`exit` を書きます。
`progress.json` と `result.json` の `tokens` には `input`・`output`・`total` と、入力の内訳 `cache_read`・`cache_write`（プロバイダが報告しない場合は 0）が入ります。
往復・トークン・時間の上限では一度まとめて partial を返し（まとめの要求でも道具の定義は送り、`tool_choice: none` で道具を呼べなくします。Claude の thinking ブロックを無効にしないため）、利用枠不足・認証エラーでは即時停止します。
上限に達する前に本文も道具の呼び出しも無い応答で止まった場合は `empty_response`、モデルが安全や引用などの理由で回答を止めた場合（Anthropic の refusal、Gemini の SAFETY・RECITATION など）は道具を実行せずに `content_filter` とし、どちらも answer を空にした partial（終了コード 12）を返します。
Anthropic のプロファイルで `llm agent` を使う場合、変換に使う any-llm の制約で thinking ブロックの一部が次の往復へ渡りません（複数の thinking は 1 つにまとまり、`redacted_thinking` は捨てられます）。既定の repo-reader と research は Gemini のため影響しません。
読み取り道具を使う場合は、道具を呼べる応答の上限（`limits.max_turns`）、上限回の道具は実行されないこと、応答・トークン・時間の上限に達すると道具を使わずにまとめを求めることをモデルに伝えます。
research も読み取り道具を許可し、出力上限は16384トークンです。ask のWeb検索・添付の許可とtimeout 120秒は維持します。
最後の回答は Markdown 本文と `CITATIONS:` 以降の根拠行から読み取ります。従来の JSON（コードフェンスあり・なし、不正なエスケープの救済を含む）も受理し、JSON として読めなくても根拠のフィールドをパターンで拾います。救済時の answer は原文を保持します。道具ありでどの方法でも根拠を取り出せなかった場合は
`citations_parse_failed: true`・`unverified_count: null` を返すため、回答を未確認として裏取りしてください。

読み取り道具のライブラリは `scripts/lib/llm/tools/repo_read.py` にあります。
`RepoReadTools(root, extra_deny_patterns=(), limits=ReadLimits(), ledger=None)` は、
`read_file` / `list_dir` / `glob` / `grep` と `execute(name, arguments)` を提供します。
標準ライブラリと Git だけで動き、各呼出しは `ToolResult(ok, text)` を返します。
Git の許可一覧、既定・追加の拒否パターン、symlink 解決後のルート境界を確認し、拒否理由を結果に含めます。
これらの方針による拒否では、別の道具や書き方で同じ内容を読もうとしないよう結果に書きます。
道具名を先に検査し、誤っていれば使える道具名を返します。引数が誤っていれば、その道具の引数名と必須項目を返します。
読取には POSIX の no-follow 操作を使い、バイナリの内容は返しません。
追加拒否パターンは大文字小文字を区別せず、末尾の `/` を除いて照合します。
`/` が残らなければ各パス要素に当たり、`private/` はどの階層の `private` にも当たります。
`/` が残る場合は先頭の `/` を除き、ルートからのパスと親ディレクトリへ glob として照合します。
`*` は階層を越えず、`**` はゼロ個以上の階層に一致します。
例えば `docs/internal/*` は、その下のディレクトリ内も拒否しますが、
`other/docs/internal/a.md` には当たりません。
空・NUL・`..` 要素を含むパターンは構築時に `ValueError` になります。

`ReadLimits` の既定値は 2,000 行・本文 200 KiB・grep 200 件・列挙 1,000 件です。
切り詰め時は続きの読み方を通知します。行番号と改行を含む 1 行分の出力がバイト上限を超える場合はその行を返さず、
その行番号と返せない理由を通知して止まります。続きが指定範囲内にある場合は、
次の行を指す `start_line=N+1` を案内します。最終行や `end_line` で続きがなければ案内しません。
上限を超えた行は読取記録に含めず、案内された引数だけで先へ読み進められます。
`tools.check_citation("src/a.py:10-20")` で、安全境界を通して現在のファイルと行数を確認し、
実際に返した行範囲と根拠を照合できます。結果は `exists`・`in_bounds`・`within_read` と、
すべてが真のときだけ真になる `verified` を持ちます。拒否対象や読取不能のファイルは確認済みにしません。
根拠判定のための走査は読取記録を増やしません。
`TOOL_DEFINITIONS` はプロバイダ非依存の JSON Schema です。道具と各引数の説明に使い方を記載しています。
これらは `orchex llm agent` のエージェントループとプロファイルへ接続されています。
API を呼ぶサブエージェントは、
[`api-system`](facets/instructions/api-system.md) スキルの使い分け・待機・本文より先の状態確認・partial の報告・根拠の裏取りに従います（`api-delegation` rule が、呼ぶ前にこのスキルを読むよう案内します）。状態を確かめる前に結果を報告しません。
リポジトリ把握を Claude 自身の探索と比較する
[20 問の評価セットと手順](docs/evaluation/repo-understanding/README.md)も用意しています。
check と集計テストは API 不要です。実評価は人の了承後にだけ行います。

### 外部 CLI への任意助言

`[Codex Suggestion]` は、操作の保留や追加相談を求める必須指示ではありません。
相談済み・軽微・適用外ならそのまま続行でき、採否を毎回説明する必要もありません。
一方、`[Resolved Routing]` / `agents.<name>.tool` の指定とスキル固有の委譲義務は引き続き必須です。
相談する場合は、提案文の `Agent(subagent_type="general-purpose", prompt="...")` の例のとおりサブエージェントに渡し、メインから `codex exec` を直接呼びません。サブエージェントは既存の config 解決・sandbox 安全条件に従います。

- **Codex（編集前）**: `DESIGN.md` / `ARCHITECTURE.md` の basename、明確な設計パス（`design/`・`architecture/`・`schema/`・`schemas/`・`interfaces/`・`contracts/` 等）、契約宣言の変更に限定します。TS/JS の `interface` は通常パスではコードシグナルとせず、設計パス内の変更としてのみ対象にします。`Props` という名前だけでは除外しません。`core` / `config` / `model`・通常の class・文字数・`src/` だけでは提案しません。
- **宣言の差分**: Edit は old/new、設計パス以外のソース（`.py` / `.pyi` / `.ts` / `.tsx` / `.js` / `.jsx` / `.java`）への Write はディスク上の旧本文と新本文の宣言を比較し、同じならコードシグナルを抑制します。新規ファイルの旧本文は空とします。旧本文が読取不能・大き過ぎ・非通常ファイル・非 UTF-8 の場合は任意通知を抑制し、exit 0 にします。設計パスは旧本文比較と独立に判定します。
- **通知の抑制**: トップレベルの `agent_id` が非空の文字列（`str`）の場合だけ、サブエージェント／インプロセス teammate 内として提案を抑制します。`agent_type` は `--agent` で起動したメインにも付くため、単独では抑制しません。`tool_input.subagent_type` は呼出先なので判定に使いません。`session_id` があれば project / worktree 別に、同一 session・同一ファイルへの通知を 1 度に抑えます。

両 hook の config・対象範囲・marker に使う project / worktree は、環境変数 `CLAUDE_PROJECT_DIR` が非空ならそのルートを使い、未設定または空の場合だけ hook 入力の `cwd` で解決します。
状態は `.claude/state/suggestions/` の hash 化した session / 対象の空 marker だけで、質問本文等は保存しません。
状態書き込み失敗時は無出力・exit 0、`session_id` がなければ state を作らず呼び出しごとの助言になります。
marker の自動削除は今回追加しないため、終了後も session ディレクトリが残ります。cleanup は将来課題です。
**通知済みは相談済みではありません**。意味的な相談済み判定はオーケストレーターが担い、hook は transcript を解析しません。
after-plan hook の発火条件と既存の advisory は変更しません。詳細は [Hook リファレンス](docs/reference/hooks.md) と [ADR-060](docs/adr/ADR-20261028-060.md) を参照してください。

### スキル一覧

| スキル                | 用途                                                          |
| --------------------- | ------------------------------------------------------------- |
| `/review`             | コード・セキュリティ・設計レビュー（スマート選定 + 並列実行） |
| `/issue-create`       | GitHub Issue の作成と計画策定                                 |
| `/issue-fix`          | Issue ベースの計画→実装→テスト→レビューフロー                 |
| `/codex-system`       | `cli-tools.yaml` に基づく Codex 利用ガイド（config-driven）   |
| `/antigravity-system` | Antigravity CLI（agy）でのリサーチ・マルチモーダル処理        |
| `/api-system`         | `orchex llm`（API）を呼ぶ手順（`tool: api` のとき）            |
| `/order`              | 対話の結論を発注書（plan ファイル / Issue）に書き出す         |
| `/design`             | 設計テンプレート                                              |
| `/design-tracker`     | 設計記録                                                      |
| `/task-state`         | plan ファイル（`.claude/plans/<slug>.md`）の作成・更新・片付け |
| `/plan-run`           | plan ファイルを完了まで回す（`/plan-run stop` で止める）       |
| `/release-readiness`  | マージ前の最終チェック                                        |
| `/tdd`                | テスト駆動開発ワークフロー                                    |
| `/code-comments`      | コード・テスト・コミットログ・コードコメントの書き分け        |
| `/code-naming`        | 識別子（変数・関数・クラス等）の命名                          |
| `/grasp-view`         | 計画・差分・PR/Issue を図解 HTML にして説明                   |
| `/grasp-check`        | 計画・差分を自分の言葉で説明し、把握の抜けを確かめる          |

開発の進め方（対話で決める → `/order` で発注書 → 実行エンジン（`/plan-run` / Codex 直接 / `/loop-issue` / TAKT）→ PR）と
エンジンの使い分けは、git-workflow パッケージの `development-workflow` ルールにまとめている。

plan ファイルは `/plan-run` で回す（ADR-20261218-079）。

- **始める**: `/order` の承認で「承認してこのまま実行」を選ぶか、`/plan-run [slug]` を実行する
- **続く**: Claude が止まろうとするたびに、core の Stop hook が plan ファイルを読む。未完了で、前回の催促より進んでいれば（done のタスクとチェック済みの AC が増えていれば）、残りを示して続行させる
- **止まる**: タスクと AC がすべて完了したとき（hook が知らせる）、残りが全部 `cc:blocked` のとき、進んでいないとき（人の確認待ちなど）
- **止める**: `/plan-run stop`

hook は AC の verify を実行せず、plan ファイルも書き換えない。`/plan-run` を実行していないセッションでは何もしない。
組み込みの `/goal .claude/plans/<slug>.md` でも同じ plan を回せる。

### レビュースキル

```
/review              # スマート選定（変更内容に応じて 2-3 名を自動選定）
/review all          # 全 7 レビュアー並列実行
/review code         # コードレビューのみ
/review security     # セキュリティレビューのみ
/review impl         # 実装系（code + security + performance + adversarial）
/review design       # 設計系（spec + architecture）
```

---

## 構成

```
ai-orchestra/
├── facets/           # ファセットプロンプティング基盤（スキル・ルールの部品化）
│   ├── policies/          # 共有 Policy（dialog-rules, cli-language, code-quality, factual-writing）
│   ├── output-contracts/  # 共有 Output Contract（tiered-review, compare-report, deep-dive-report）
│   ├── instructions/      # スキル・ルール固有の instruction
│   ├── knowledge/         # スキルに同梱する参考資料（references/ に配布）
│   ├── scripts/           # スキルに同梱するユーティリティスクリプト（scripts/ に配布）
│   └── compositions/      # 組み立て定義 YAML（facet build で SKILL.md / ルール .md を生成）
│       ├── skills/        # スキル系 composition
│       └── rules/         # ルール系 composition
├── packages/         # パッケージ（hooks・scripts・agents・config）— 詳細は packages/README.md
│   ├── core/              # 共通基盤ライブラリ + hooks
│   ├── agent-routing/     # 30 エージェント定義 + ルーティング hooks
│   ├── audit/             # 監査ログ・KPI・ダッシュボード
│   ├── codex-suggestions/ # Codex 相談提案 hooks
│   ├── codex-harness/     # Codex CLI 向け repo-local ハーネス（hooks/rules/schemas + 非対話 run/review スクリプト）
│   ├── quality-gates/     # 品質ゲート hooks
│   ├── docker-runtime/    # ハーネス共通 Docker/broker ライフサイクル
│   ├── skill-evolution/  # スキル実行範囲の記録（v2、v1 CLI は非推奨）
│   └── git-workflow/    # Git/GitHub ワークフロー（Issue・PR・開発フロー）
├── scripts/          # 管理CLI（エントリポイント + lib/ 共有ライブラリ）
├── templates/        # テンプレート（エージェント・スキル・プロジェクト）
├── tests/            # Python 単体テスト
├── docs/             # 公開ドキュメント（guides / reference / design / adr）
├── taskfiles/        # Task CLI 用タスク定義
└── Taskfile.yml      # メインタスクファイル
```

---

## 更新フロー

```bash
# PyPI からの更新
uv tool upgrade orchex

# 開発版の更新（ソースインストール時）
cd ai-orchestra && git pull
```

| 変更内容                 | 操作                                                |
| ------------------------ | --------------------------------------------------- |
| 全般                     | `uv tool upgrade orchex`（PyPI 経由）               |
| Hook スクリプト修正      | アップグレード後、即反映                            |
| Skills/Agents/Rules 修正 | アップグレード後、次回 Claude Code 起動時に自動同期 |
| 新フックイベント追加     | アップグレード + `orchex install` 再実行            |
| AGENTS.md 管理ブロック   | アップグレード + `orchex context sync --project .`  |

### リリース手順（メンテナ向け）

ブランチは main 一本。stage を経由しない（ADR-022）。

```bash
# 1. リリース用 worktree を作成
git worktree add ../ai-orchestra-release -b release/vX.Y.Z origin/main

# 2. CHANGELOG.md の Unreleased を vX.Y.Z セクションへフラッシュしてコミット
#    （../ai-orchestra-release 内で編集）

# 3. リリース PR を作成して squash merge
task release VERSION=vX.Y.Z

# 4. マージ確認 → main を pull → タグ push → GitHub Actions が Release 生成
task release:complete VERSION=vX.Y.Z
```
