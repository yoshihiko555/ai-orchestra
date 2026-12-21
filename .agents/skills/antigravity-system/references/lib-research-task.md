# Library Research Task for Antigravity

When delegating library research to Antigravity, use this prompt template.
Run it as described in the antigravity-system skill (stdin sealed with `< /dev/null`, `--print-timeout 30m`, output to a file, wait for completion).

## Prompt Template

```
Research the library "{library_name}" comprehensively.

Use Google Search to find:
- Official documentation
- GitHub README, Issues, Discussions
- PyPI / npm pages
- Latest blog posts, tutorials

---

Provide documentation in this structure:

## Basic Information
- Library name, current version, license
- Official documentation URL
- Installation method (pip, npm, etc.)
- Python/Node version requirements

## Core Features
- Main features and primary use cases
- Basic usage with code examples
- Key APIs and their purposes

## Important Constraints & Notes
- Known limitations
- Conflicts with other libraries
- Performance characteristics
- Breaking changes in recent versions
- Async/sync requirements
- Thread-safety considerations

## Common Patterns
- Recommended initialization patterns
- Error handling patterns
- Configuration best practices
- Testing approaches

## Troubleshooting
- Common errors and solutions
- Debugging methods
- Where to find help (Discord, GitHub Issues, etc.)

---

Output in markdown format suitable for saving to .claude/docs/libraries/{library_name}.md
Output documentation content in Japanese.
```

## Example Invocation

```bash
# Basic library research (fixed prompt, no untrusted text; otherwise pass via "$(cat '<dir>/prompt.txt')")
CLAUDE_MEM_DISABLE_TOOL_HOOKS=1 CLAUDE_MEM_DISABLE_SUMMARY=1 CLAUDE_MEM_DISABLE_OBSERVATION=1 agy -p "Research the library 'httpx' comprehensively.

Use Google Search to find:
- Official documentation
- GitHub README, Issues, Discussions
- PyPI pages
- Latest blog posts, tutorials

[Template structure as above...]

IMPORTANT: Do not ask any clarifying questions." --model <antigravity.model> --print-timeout 30m < /dev/null 2>/dev/null

# Research with specific focus
CLAUDE_MEM_DISABLE_TOOL_HOOKS=1 CLAUDE_MEM_DISABLE_SUMMARY=1 CLAUDE_MEM_DISABLE_OBSERVATION=1 agy -p "Research 'pydantic' v2 with focus on:
- Migration from v1 to v2
- Performance improvements
- New validation patterns
- Breaking changes

[Template structure as above...]

IMPORTANT: Do not ask any clarifying questions." --model <antigravity.model> --print-timeout 30m < /dev/null 2>/dev/null
```

## Workflow

1. **Run Antigravity research** (in a subagent; it can take 10-20 minutes)

   ```bash
   CLAUDE_MEM_DISABLE_TOOL_HOOKS=1 CLAUDE_MEM_DISABLE_SUMMARY=1 CLAUDE_MEM_DISABLE_OBSERVATION=1 agy -p "Research: {library}

   IMPORTANT: Do not ask any clarifying questions." --model <antigravity.model> --print-timeout 30m < /dev/null 2>/dev/null
   ```

2. **Check the result**
   - An empty answer is a failure even when the exit code is 0 (see the antigravity-system skill)

3. **Save output to docs**
   - Claude saves Antigravity's output to `.claude/docs/libraries/{library}.md`

4. **Update existing docs**
   - If documentation already exists, compare and update

## Output Location

All library documentation should be saved to:

```
.claude/docs/libraries/{library-name}.md
```

## When to Use

- Introducing a new library to the project
- Checking library specifications before implementation
- Updating outdated library documentation
- Investigating library conflicts or issues
- When user says "このライブラリについて調べて", "research this library"

## Integration with Codex

After Antigravity researches a library:

1. Documentation is saved to `.claude/docs/libraries/`
2. Codex can reference this when reviewing code or refactoring
3. Ensures library constraints are respected across all agents
