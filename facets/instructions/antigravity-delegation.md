# Antigravity Delegation Rule

**Antigravity CLI（`agy`）を呼ぶ手順は `antigravity-system` スキルにある（ADR-20261219-081）。**

- `[Resolved Routing]` の tool が `antigravity` のとき（`tool: auto` で antigravity の行があるときを含む）だけ agy を呼ぶ。呼ぶ前に、`antigravity-system` スキルが文脈に無ければ `.claude/skills/antigravity-system/SKILL.md` を Read して従う
- 改変していない `agy -p` をサブエージェントから呼ぶ形に限る。Antigravity の資格情報を読まない。`--dangerously-skip-permissions` を使わない（利用規約。ADR-20261201-074）
