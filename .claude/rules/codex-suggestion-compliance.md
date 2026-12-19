# Codex Suggestion Compliance

**`[Codex Suggestion]` は任意の助言であり、編集の保留や追加相談を義務付けない。**

## 必須 routing との区別

- `[Resolved Routing]` と `cli-tools.yaml` の `agents.<name>.tool` による明示的な routing は必須のまま。助言が任意であることを理由に、指定 CLI を省略したり、実行先を直接編集へ切り替えたりしない。
- スキル固有の implementation subagent への委譲義務も維持する。助言の採否と、実装を誰が担当するかは別の判断である。

## 助言を受けたとき

- 相談済み・軽微・適用外の場合は、そのまま編集を続行してよい。それ以外でも追加相談は任意であり、採否やスキップ理由を毎回説明する義務はない。
- 設計上の不確実性があり相談が有用なら、相談内容を絞ってサブエージェント等へ依頼する。
- 相談する場合は、提案文の呼び出し例（`Agent(subagent_type="general-purpose", prompt="...")`）のとおりサブエージェントに渡し、メインから `codex exec` を直接呼ばない。サブエージェントは `codex-system` スキルに従う。
- **通知済みは相談済みを意味しない。** 意味的に同じ変更について相談済みかどうかはオーケストレーターが判断し、hook は transcript を解析しない。

## 実装委譲との境界

変更箇所の累積数（「3 箇所以上」等）だけを根拠に、この助言から一律の委譲義務は発生させない。実装の委譲は、この助言とは別に、編集の直前の判定（`implementation_routing`。orchestra-usage ルールの「実装の担当」、ADR-20261129-072）が決める。`issue-fix` / `tdd` / `review-respond` 等のスキルが定める実装委譲は、それぞれの手順に従う。

助言が出る条件（設計・契約シグナル）と通知の抑制の細部は ai-orchestra リポジトリの `docs/reference/hooks.md` の「check-codex-before-write.py」を参照。
