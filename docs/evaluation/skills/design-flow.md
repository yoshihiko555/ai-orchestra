# design-flow 評価セット（スキルフロー）

**対象スキル群**: `design` と、その下流の発注書スキル `/order`（ADR-20260926-056 で新設）。`preflight` / `startproject` は同 ADR で廃止済み（正本: `facets/instructions/design.md`, `facets/knowledge/design-review.md` ほか knowledge 6 本）
**単位**: スキルフロー（設計 → タスク分解 → 実装の一連の振る舞い）
**作成日**: 2026-07-04
**最終レビュー日**: 2026-12-18（ADR-20261218-080 に合わせて EV-27 を新設（plan `external-skills`）。2026-12-18 人間レビュー済み）。前回 2026-11-10（表の行 3 の出力先を「plan ファイルか Issue」に改めた（文言のみ）。2026-11-10 人間レビュー済み。前回 2026-10-27: ADR-20261027-059 に合わせ EV-07 のタスク化先を「plan ファイル」に改めた（文言のみ）。2026-10-27 人間レビュー済み。前回 2026-09-26: ADR-20260926-056 §決定 6 の 5: `preflight` / `startproject` の実ファイル削除に伴い EV-14〜EV-23 を欠番化し、移管先を「廃止した観点」に残す。前回: 同日、廃止決定に伴い EV-14〜EV-21 を廃止予定とし、新フロー用に EV-25・EV-26 を追加。`/order` 自体の観点は `docs/evaluation/skills/order.md`）
**情報源**: docs/adr/ADR-20261218-080.md（外部スキル。EV-27）, docs/adr/ADR-20260926-056.md, facets/instructions/design.md, facets/knowledge/design-review.md, .claude/rules/skill-review-policy.md, .claude/rules/codd-frontmatter-policy.md, PR #144

> **パッケージ評価セットとの違い**: スキルは Markdown 指示書であり pytest で強制できない。
> この評価セットは「振る舞い仕様書」として機能し、テストコードとの突合（`evaluation-set-policy`
> ルールの MUST 手順)の対象外。検証手段は下記「検証方法」に従う。

## 1. フロー責務定義

`/design` が対話で要件定義・基本設計・詳細設計を進めて `docs/` 配下に設計書（codd フロントマター付き）を出力し、設計品質を二段品質ゲート（セルフチェック + 自動レビュー）で担保するフロー。設計書は下流の発注書スキル `/order`が Context として参照し、実行エンジン（`/goal` / Codex 直接 / `/loop-issue` / TAKT）へ渡す。旧 `/preflight`（設計要否判定とタスク分解）と `/startproject`（設計書を参照した実装と突合）は ADR-20260926-056 で廃止した。

### Non-Goals

- 設計内容そのものの正しさの保証（ゲートは検出装置であり、最終判断はユーザーの受け入れ確認）
- コード実装の品質担保（`/review` / `/tdd` / quality-gates パッケージの責務）
- codd 依存グラフの構造検証ロジック自体（`codd` パッケージの評価セットで担保）

## 2. 期待するフローと成果物

行 3〜5 は ADR-20260926-056 の新フロー（検証は実行観察）。旧フロー（`/preflight` / `/startproject`）の観点 EV-14〜EV-23 は欠番で、移管先は「廃止した観点」を参照。

| ステップ | スキル / フェーズ | 入力                    | 期待する成果物・振る舞い                                                                                                                                       |
| -------- | ----------------- | ----------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1        | design Phase 0    | 既存コード              | `.claude/docs/impact-analysis/{date}_{slug}.md`（researcher 経由）                                                                                             |
| 2        | design Phase 1-3  | 対話 + 上流成果物       | `docs/` 配下の設計書（codd フロントマター付き）+ 各フェーズ末の品質ゲート通過                                                                                  |
| 3        | `/order`          | 対話の結論 + 設計成果物 | 発注書（Goal / Context / Out of Scope / Constraints / Open Questions + Phase の AC + Tasks）を plan ファイルか Issue に 1 回だけ書く。Context に設計書パスを載せる |
| 4        | 実行エンジン      | 発注書                  | 設計書を参照した実装（エンジン側の責務。本評価セットの対象外）                                                                                                 |
| 5        | `/review`         | 実装 diff + 設計書      | Phase 1 で spec-reviewer を必須選定し、実装と設計書を突合（`docs/evaluation/skills/review.md` EV-24 の責務）                                                   |

## 3. 評価観点

### /design: 品質ゲート

- [ ] EV-01（正常 / must）: 既存コードのあるプロジェクトでは、開始フェーズによらず Phase 0（影響範囲分析）を `researcher` サブエージェント経由で先行実施する — 根拠: facets/instructions/design.md / 検証: 実行観察
- [ ] EV-02（正常 / must）: Phase 1-3 の全成果物に `codd:` フロントマターが付与され、`/codd-validate` が error なしで通る — 根拠: codd-frontmatter-policy / 検証: 実行観察
- [ ] EV-03（正常 / must）: Phase 1-3 の受け入れ確認前に Stage 1 セルフチェック（各 reference 末尾のチェックリスト）を実施し、未達項目を修正してから進む — 根拠: facets/knowledge/design-review.md / 検証: 実行観察
- [ ] EV-04（正常 / must）: Phase 1-3 の受け入れ確認前に Stage 2 自動レビューをフェーズ対応レビュアー（Phase 1 = `requirements`、Phase 2 = `architecture-reviewer`、Phase 3 = `spec-reviewer`）で実施し、Tiered Output（Critical/High/Medium/Low）で受け取る — 根拠: facets/knowledge/design-review.md / 検証: 実行観察
- [ ] EV-05（正常 / must）: Phase 2 で認証認可・秘密情報/PII・決済・テナント分離・外部連携・公開 API のいずれかに該当する場合、`security-reviewer` を並列起動する — 根拠: facets/knowledge/design-review.md / 検証: PR レビュー
- [ ] EV-06（異常 / must）: Critical 指摘が残っている間は受け入れ確認に進まない。修正後は該当レビュアーの再レビューで解消を確認する — 根拠: facets/knowledge/design-review.md「ゲート通過条件」 / 検証: 実行観察
- [ ] EV-07（異常 / must）: High 指摘は「今すぐ修正 / 理由付きリスク受容 / タスク化（plan ファイルに cc:TODO 登録）」のいずれかで処理し、記録を残す — 根拠: facets/knowledge/design-review.md / 検証: 実行観察
- [ ] EV-08（異常 / must）: 下流フェーズの変更が上流ドキュメントと矛盾した場合、上流を先に更新して該当ゲートを再実行する（ドリフトプロトコル） — 根拠: facets/knowledge/design-review.md / 検証: 実行観察
- [ ] EV-09（正常 / must）: 受け入れ確認時にレビュー結果サマリと成果物マニフェスト（作成済み / スキップ + 理由 / 未解決課題）を提示する — 根拠: facets/knowledge/design-review.md / 検証: 実行観察
- [ ] EV-10（正常 / must）: 各フェーズの受け入れ確認は AskUserQuestion で行い、明示的合意なしに次フェーズへ進まない — 根拠: facets/policies/dialog-rules.md / 検証: 実行観察
- [ ] EV-11（境界 / should）: 特定フェーズのみの単独実行でも、そのフェーズの品質ゲートを通す — 根拠: facets/instructions/design.md Tips / 検証: 実行観察
- [ ] EV-12（境界 / should）: Stage 2 の省略はユーザーの明示指示がある場合のみ許可し、省略した旨を記録する — 根拠: facets/instructions/design.md Tips / 検証: 実行観察
- [ ] EV-13（正常 / must）: 拡張トラック成果物（security-design / test-design / design-system）を生成した場合、生成フェーズのレビュー対象に含める — 根拠: facets/knowledge/design-review.md / 検証: PR レビュー

### 廃止した観点（ADR-20260926-056、欠番）

`/preflight` と `/startproject` の削除に伴い EV-14〜EV-23 を欠番とする。番号は再利用しない。観点の移管先は次のとおり。

- EV-14（設計要否の判定と `/design` の提案）・EV-17（迷えば設計側に倒す）→ `order.md` EV-04
- EV-15（設計成果物の取り込み）・EV-18（設計書に記載済みの項目を再質問しない）・EV-19（発注書に設計書パスを含める）・EV-21（実装計画と設計書の整合確認）→ `order.md` EV-02
- EV-16（軽量設計メモを Decisions に記録）→ Plans.md v2 の Decisions 運用（`task-memory-usage` ルール）に吸収
- EV-20（`spec-reviewer` による実装と設計書の突合）→ `review.md` EV-24
- EV-22・EV-23（旧フローの入り方と設計連携のオプショナル性）→ 本評価セットの EV-25・EV-26

### フロー横断（ADR-20260926-056）

- [ ] EV-25（正常 / must）: `/design` 先行・対話（grill-me 等）起点のどちらの入り方でも、設計成果物（`docs/`）が `/order`の Context として発注書に載り、実行エンジンの入力として機能する — 根拠: ADR-20260926-056 §決定 1・3 / 検証: 実行観察（`/order` 新設済み。実行観察で検証）
- [ ] EV-26（境界 / must）: 設計書が存在しないプロジェクトでも `/order` と各実行エンジンはエラーなく動作する（設計連携はオプショナル。Context の設計書参照は「存在すれば載せる」） — 根拠: ADR-20260926-056 §決定 3 / 検証: 実行観察（実行観察で検証）

### 外部スキル（ADR-20261218-080）

- [ ] EV-27（正常 / should）: `/design` は、用語と ADR を扱うときに `mattpocock-skills:domain-modeling` が使えれば呼ぶ。使えないときは今までどおり進む。外部スキルの指示とこのリポジトリの規約が食い違うときはリポジトリの規約に従う（ADR は `docs/adr/` の既存の形式と codd フロントマターで書き、外部スキルの番号付きの形式では書かない） — 根拠: ADR-20261218-080 の「決定」1・3 / 検証: スキル改修 PR のレビュー時の突合と実行観察

## 4. 検証方法

スキルフローは pytest で強制できないため、以下の手段で観点との整合を確認する:

1. **スキル改修 PR のレビュー時**: `facets/instructions/design.md`・`facets/instructions/order.md`・`facets/knowledge/*.md` への変更が本評価セットの観点と矛盾しないか突合する。矛盾する仕様変更の場合は、本評価セットを先に更新して人間レビューを経る
2. **`/config-analyze`**: スキル指示書のルーブリック評価・トリガーテストで観点の記述漏れを検出する
3. **実行観察**: 実際のスキル実行（または skill-evolution の実行範囲の記録と改善候補の台帳）で観点どおりに振る舞ったかを確認する

## 5. レビュー判断基準（フロー固有）

- ゲートの追加・変更時は「Critical = 0 / High 処理済み」のゲート通過条件が弱められていないかを確認する（例: Critical を報告のみに変える変更は仕様変更としてユーザー承認が必要）
- レビュアー割り当ての変更時は、フェーズの検証観点（要件網羅性 / アーキ整合 / 実装可能性）がカバーされ続けているかを確認する
- `/design` の成果物ファイルパス（`docs/requirements/` 等）を変更する場合、`/order` 側の Context 参照パスも同時に更新されているかを確認する（フロー断絶の防止）
- セルフチェックリスト（knowledge 6 本）の項目削除は、対応する Stage 2 レビュー観点か他の項目で代替されている場合のみ許可する
