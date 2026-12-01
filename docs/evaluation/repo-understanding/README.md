# リポジトリ把握の比較評価

`questions.yaml` は場所の特定・流れの追跡・設定の解決・ファイル横断の 4 種類各 5 問を持つ。
各問の `expected_points` が採点の要点、`evidence` が path・開始行・終了行・その範囲に含まれる文字列である。
根拠は作成時に実ファイルで照合する。コード変更後に check が失敗したら、根拠を読み直してから更新する。
行番号だけを機械的にずらし、正解の意味を未確認のまま維持しない。

## API 不要の確認

このリポジトリのルートで、Python 3.12 と開発依存を使う。

```bash
AI_ORCHESTRA_DIR="$PWD" uv run --no-project --python 3.12 --with-editable ".[dev]" python tests/experiments/repo_understanding_eval.py check
AI_ORCHESTRA_DIR="$PWD" uv run --no-project --python 3.12 --with-editable ".[dev]" python -m pytest -q tests/unit/test_repo_understanding_eval.py
```

YAML は `questions` 配列を持つ。各問は一意な `id`、`category`（location / flow / configuration / cross_file）、
`question`、1 件以上の `expected_points` と `evidence` を指定する。
ID は英数字・ハイフン・下線だけとし、出力先のパス要素へ安全に使える形にする。

## 実際の比較の前提

**このタスクでは実行しない。** 人がキーを設定し、外部呼び出しと費用を了承した後に実行する。
`--confirm-real-api` はその了承を表す。フラグなしでは実行しない。

- Claude CLI をインストールし、`claude -p` が使えるようにログインする。
- agy 方式では Antigravity CLI にログインし、Claude Code の sandbox の中で `agy -p` が動くようにする（認証・推論の通信先をネットワークの許可に入れる）。
- `orchex[llm]` を導入し、対象 provider のキーは `orchex auth set <provider>` で設定する。キーを問題・コマンド引数・報告へ書かない。
- `.claude/config/agent-routing/cli-tools.local.yaml` に、対象 provider と `tools.repo_read: true` を持つプロファイルを用意する。
  例として既存 research をもとに別名を作る場合は、次のようにする。base/local のマージ規則は設定リファレンスに従う。

```yaml
api:
  profiles:
    eval-reader:
      provider: gemini
      tools:
        repo_read: true
      deny:
        - docs/evaluation/repo-understanding/**
      limits:
        max_turns: 30
        max_duration_sec: 900
        timeout_sec: 120
```

評価用の正解と出力を探索に混ぜない。対象方式では上の deny で問題セットを除外し、
両方式の prompt でも評価資料を読まないように指示する。基準方式のパス単位の除外は強制していないため、
正解を参照した形跡は抜き取り時に確認し、比較の限界として記録する。実行出力はリポジトリ外に置く。

## 実行方式

- **baseline**: 対象リポジトリを cwd として `claude -p --tools Read,Grep,Glob --output-format stream-json --verbose` を実行する。
  hook を無効化し、MCP 設定を限定し、セッションを永続化しない。正解要点は探索 prompt へ渡さない。
- **agent**: 同じ問題を `llm agent --profile … --project … --output …` へ渡す。
  スクリプト内では worktree の取り違えを避けるため、この checkout の Python と `scripts/orchestra-manager.py` を使う。
  これは `orchex llm agent` と同じ CLI の入口である。実効プロファイルの許可・deny・上限を変更しない。
- **agy**: Antigravity CLI（`agy -p`）。評価スクリプトは起動せず、セッションが呼んだ記録を取り込む（下の「agy 方式の手順」）。
- **採点**: 道具なしの `claude -p` と JSON Schema を使い、問題・正解要点・回答を渡す。
  `correct` と短い `reason` を受け取る。採点失敗と結果欠落は不正答として理由を残す。partial も回答があれば採点する。

```bash
# OUT は毎回新しく作る。人の了承後にだけ実行する。
OUT=$(mktemp -d "${TMPDIR:-/tmp}/repo-eval.XXXXXX")
AI_ORCHESTRA_DIR="$PWD" uv run --no-project --python 3.12 --with-editable ".[dev,llm]" python tests/experiments/repo_understanding_eval.py run --profile eval-reader --out "$OUT" --confirm-real-api
```

`--project` と `--questions` で対象を明示できる。新規・空、または `prompts` が書いた `agy/` だけを含む `--out` を受け付け、
`agent/<問題ID>/` を問題ごとに作る。使用済みの結果を消さずに拒否する。
各探索・採点コマンドの時間上限は `--timeout-sec`（既定 1800 秒）。
実効プロファイルの `max_duration_sec + 2 × timeout_sec` より大きい値を設定する。
既定値を超える長時間プロファイルでは、この CLI オプションも増やす。
`--methods`（既定 `baseline,agent`）で流す方式を選ぶ。`--profile` は agent を含むときだけ必須。

## agy 方式の手順

Antigravity CLI（`agy`）は、利用規約（https://antigravity.google/terms §6）でスクリプトやバッチの推論部品にすることが禁じられている。
そのため評価スクリプトは agy を起動しない。スクリプトは依頼文の書き出しと記録の取り込みだけを行い、Claude Code のセッションが
1 問ずつ、改変していない `agy -p` をサブエージェントとして呼ぶ。`--dangerously-skip-permissions` は付けず、資格情報は読まない。

正解は、評価資料を消したコピーで隠す。`agy --settings` に `permissions` を渡すと利用者の既存の deny が置き換わる
（2026-12-01 の実測）ので、評価でも `--settings` は使わない。

1. `prepare --commit <SHA> --out <COPY>`: コミットを `git archive` で新規の空ディレクトリに書き出し、
   `docs/evaluation/repo-understanding/` を消す。
2. `prompts --out <OUT>`: 問題ごとに `<OUT>/agy/<問題ID>/prompt.txt` を書く。文面は baseline と同じ探索の依頼に、
   `antigravity-delegation` rule と同じ「組み込みの道具（grep_search / find_by_name / list_dir / view_file）だけを使い、
   run_command を使わない」を足したもの。正解要点は含めない。
3. 同じコピーで baseline を流す: `run --methods baseline --project <COPY> --out <OUT> --confirm-real-api`。
4. セッションが 1 問ずつ、Claude Code の sandbox の中で次を実行する。並列にしない。`<antigravity.model>` は実効の設定値。

```bash
# 1 問につき 1 回の Bash 呼び出し（timeout 600000）。ID と各パスは表示された値を文字列で書く。
(cd '<COPY>' || exit 1; START=$(date +%s); agy -p "$(cat '<OUT>/agy/<ID>/prompt.txt')" --model <antigravity.model> \
  --output-format stream-json --print-timeout 540s < /dev/null > '<OUT>/agy/<ID>/out.jsonl' 2> '<OUT>/agy/<ID>/err.log'; \
  echo $? > '<OUT>/agy/<ID>/exit'; echo $(( $(date +%s) - START )) > '<OUT>/agy/<ID>/elapsed_sec')
```

5. `ingest-agy --run <OUT> --project <COPY> --agy-model <モデル> --agy-version <版> --confirm-real-api`: 記録を取り込んで `claude -p` で採点し、
   `results.json` に加えて `report-draft.md` と `spot-check.md` を作り直す。agy の記録がすでにあれば拒否する。
6. `report` で報告書の下書きを作る。評価中は `agy update` しない。報告書に agy のバージョンとモデルを書く。

取り込みの規則:

- 回答は stream-json の `result` イベントの `response`。`parse_final_answer` で根拠を取り出す。
- 読取記録は `read_file` の完了イベント（`state: DONE`）から作る。Path をコピーからの相対パスにし、StartLine / EndLine があれば
  その範囲、無ければ先頭から 1 回の表示の上限（実測値。スクリプトの定数）までを、ファイルの総行数で切って `ReadLedger` に記録する。
- コピーの外のパス、`docs/evaluation/repo-understanding/` を含むパス、サブエージェントの起動（中の読み取りが記録に出ないおそれがある）は、
  問題ごとに要確認とし、理由を `results.json` と `spot-check.md` に出す。集計からは除かず、人が抜き取りで判断する。
- トークンは完了したステップ（`state: DONE`）の usage の合計。入力は input + cache_read（cache_creation があれば加える）、出力は output + thinking とする。
- 時間は `elapsed_sec`（agy の起動から終了までの壁時計）。採点の時間・トークンは含めない。
- `exit` が 0 で回答が空でなければ complete、3（`--print-timeout` 切れ）は partial、それ以外の終了コードと空の回答は失敗とする。

agy 方式の比較の限界:

- agy は範囲を指定せずにファイルを読むことが多く、読取記録はファイルの大部分を覆う。照合は `llm agent` より緩い。
- 検索・一覧の道具の結果は記録しない（baseline の Grep / Glob と同じ）。
- 端末コマンドは、依頼文で禁じ、Claude Code の sandbox が PTY を作らせないので実行されない。

## 集計と根拠の扱い

- 正答率は正答数 / 全問題数。実行・採点の失敗を分母から除かない。
- 未確認割合は verified が false の根拠数 / 根拠総数。問題ごとの割合の平均ではない。根拠ゼロは値なし。
- agent は `citations[].verified` を使う。baseline は成功した Read の tool_use と tool_result を対応付け、
  offset（既定 1）・limit（既定 2000）を実ファイルの総行数で切って `ReadLedger` に記録する。
  既存の `verify_citations` と `RepoReadTools.check_citation` で同じ 3 条件（実在・範囲・読取記録）を確認する。
  Grep・Glob の結果は記録しない。Read の実際の表示切詰めと完全に一致することまでは保証しない近似である。
- baseline の入力トークンは input + cache_creation + cache_read、出力は output。usage の欠落フィールドは 0 とする。
- 時間は探索開始から結果の読込み・根拠確認までの壁時計。採点時間・採点トークンを含めない。全体と種類別の数字を出す。
- 採用は「対象の正答率 ≥ 基準の正答率 × 0.9」かつ「対象の未確認割合 ≤ 0.1」。境界は整数比で比較する。
  対象の根拠がゼロなら採用しない。verified は主張の意味的な正しさを保証しない。
- 採用は対象の方式（agent・agy）ごとに基準と比べて判定する。記録が 1 件も無い方式は集計・判定に出さない。

## 出力と人による確認

`results.json` に問題・正解・各方式の回答・採点・status・stop_reason・終了コード・集計を保存する。
`spot-check.md` は抜き取り確認の一覧、`report-draft.md` は `report-template.md` から作る報告書の下書き。
モデル・プロファイル・ソースのコミット・実行条件を記入し、各種類と partial / 失敗を含めて抜き取り、採点との一致を確認する。

```bash
# 保存済み結果からの再生成。API は呼ばない。
AI_ORCHESTRA_DIR="$PWD" uv run --no-project --python 3.12 --with-editable ".[dev]" python tests/experiments/repo_understanding_eval.py report --results "$OUT/results.json" --out "$OUT/report"
```

実評価の報告書は `docs/evaluation/` の下に置く。未実行の数値を埋めたり、機械判定だけで人の採用判断を代替したりしない。
