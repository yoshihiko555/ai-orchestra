# Context Escalation Policy

**コンテキスト消費を最小化するツール選択のガイドライン。情報取得は「絞り込みファースト」で段階的に行う。**

- 探すときは Glob → Grep（`count` → `files_with_matches` → `content` に `head_limit`）の順で絞り、必要な範囲だけを Read（`offset` / `limit`）する
- 200 行を超えるファイルは部分読み込みを優先し、全文を読むのは構造の全体が要ると分かっているときだけにする
- 読むファイルが 10 個以上、または検索結果が数百行を超えそうなときは、サブエージェントに要約させる
- Read・Glob・Grep で済む操作を Bash の `cat`・`find`・`grep` で行わない（それらの道具が無い構成では `grep -c` → `grep -l` → `| head -n N` の順で絞る）
