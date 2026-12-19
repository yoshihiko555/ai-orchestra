# Codex Delegation Rule

**Codex CLI を呼ぶ手順は `codex-system` スキルにある（ADR-20261219-081）。**

- `[Resolved Routing]` の tool が `codex` のとき（`tool: auto` で codex の行があるときを含む）だけ Codex CLI を呼ぶ。呼ぶ前に、`codex-system` スキルが文脈に無ければ `.claude/skills/codex-system/SKILL.md` を Read して従う
- sandbox を外して `codex exec` を実行するのは、スキルの「Bash サンドボックス制約」の条件をすべて満たすときだけにする。満たさなければ外さず、失敗したら claude-direct に戻る
