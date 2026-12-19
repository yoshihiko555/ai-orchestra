# API Delegation Rule

**API を呼ぶ手順（`orchex llm ask` と `orchex llm agent` の選び方・待機・partial の報告・根拠の確認・終了コード）は `api-system` スキルにある（ADR-20261219-081）。**

- `[Resolved Routing]` の tool が `api` のときは、`orchex llm` を呼ぶ前に `.claude/skills/api-system/SKILL.md` を Read して従う
- API キー・認証情報のファイルを読まない・書かない。キーを引数・設定・ログ・報告へ含めない
