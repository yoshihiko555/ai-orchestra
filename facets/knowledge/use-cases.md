# Antigravity CLI Use Cases

All examples assume the rules in the antigravity-system skill: seal stdin with `< /dev/null`, add `--print-timeout 30m`,
omit `--model` when `antigravity.model` is `(CLI default)`, and run long jobs with output redirected to a file.
For repository reads, tell agy to use only the built-in tools (grep_search, find_by_name, list_dir, view_file) and not run_command.
An empty answer is a failure even when the exit code is 0.

## Use Case Categories

### 1. Pre-Implementation Research

Before implementing a new feature, use Antigravity when route resolution (`agents.<target>.tool`) points to `antigravity`, or when `tool: auto` selects research.

```bash
# General research
CLAUDE_MEM_DISABLE_TOOL_HOOKS=1 CLAUDE_MEM_DISABLE_SUMMARY=1 CLAUDE_MEM_DISABLE_OBSERVATION=1 agy -p "Research best practices for implementing OAuth2 in Python.
Include:
- Recommended libraries (compare authlib vs python-oauth2 vs others)
- Security considerations
- Common pitfalls to avoid
- Example implementations

IMPORTANT: Do not ask any clarifying questions." --model <antigravity.model> --print-timeout 30m < /dev/null 2>/dev/null

# Framework-specific research
CLAUDE_MEM_DISABLE_TOOL_HOOKS=1 CLAUDE_MEM_DISABLE_SUMMARY=1 CLAUDE_MEM_DISABLE_OBSERVATION=1 agy -p "Research the latest FastAPI authentication patterns.
Focus on:
- JWT vs session-based auth
- Dependency injection patterns
- Testing strategies

IMPORTANT: Do not ask any clarifying questions." --model <antigravity.model> --print-timeout 30m < /dev/null 2>/dev/null
```

### 2. Repository-Wide Understanding

Pass the repository with `--add-dir` for comprehensive codebase analysis.

```bash
# Full repository analysis
CLAUDE_MEM_DISABLE_TOOL_HOOKS=1 CLAUDE_MEM_DISABLE_SUMMARY=1 CLAUDE_MEM_DISABLE_OBSERVATION=1 agy -p "Analyze this entire codebase and provide:
1. Architecture diagram (describe in text)
2. Module dependency graph
3. Key abstractions and their purposes
4. Suggested areas for improvement

Use only the built-in tools (grep_search, find_by_name, list_dir, view_file). Do not use run_command.
IMPORTANT: Do not ask any clarifying questions." --model <antigravity.model> --add-dir . --print-timeout 30m < /dev/null 2>/dev/null

# Specific aspect analysis
CLAUDE_MEM_DISABLE_TOOL_HOOKS=1 CLAUDE_MEM_DISABLE_SUMMARY=1 CLAUDE_MEM_DISABLE_OBSERVATION=1 agy -p "Trace the data flow for user authentication:
- Entry points (API endpoints)
- Middleware processing
- Database interactions
- Response formatting

Use only the built-in tools (grep_search, find_by_name, list_dir, view_file). Do not use run_command.
IMPORTANT: Do not ask any clarifying questions." --model <antigravity.model> --add-dir . --print-timeout 30m < /dev/null 2>/dev/null
```

### 3. Documentation & Web Research

```bash
# Latest documentation
CLAUDE_MEM_DISABLE_TOOL_HOOKS=1 CLAUDE_MEM_DISABLE_SUMMARY=1 CLAUDE_MEM_DISABLE_OBSERVATION=1 agy -p "Find and summarize the latest React 19 features and migration guide from official docs

IMPORTANT: Do not ask any clarifying questions." --model <antigravity.model> --print-timeout 30m < /dev/null 2>/dev/null

# Compare libraries
CLAUDE_MEM_DISABLE_TOOL_HOOKS=1 CLAUDE_MEM_DISABLE_SUMMARY=1 CLAUDE_MEM_DISABLE_OBSERVATION=1 agy -p "Compare these Python HTTP clients:
- httpx vs aiohttp vs requests
- Performance benchmarks
- Feature comparison
- Community activity

IMPORTANT: Do not ask any clarifying questions." --model <antigravity.model> --print-timeout 30m < /dev/null 2>/dev/null

# Troubleshooting
CLAUDE_MEM_DISABLE_TOOL_HOOKS=1 CLAUDE_MEM_DISABLE_SUMMARY=1 CLAUDE_MEM_DISABLE_OBSERVATION=1 agy -p "Research common causes and solutions for: {error message}
Search Stack Overflow, GitHub Issues, and official docs

IMPORTANT: Do not ask any clarifying questions." --model <antigravity.model> --print-timeout 30m < /dev/null 2>/dev/null
```

When the prompt includes untrusted text (error logs, issue bodies, web content), write it to a temporary file and pass it as `"$(cat '<absolute path>')"` instead of embedding it in the shell string.

### 4. Code Migration Analysis

```bash
# Framework migration
CLAUDE_MEM_DISABLE_TOOL_HOOKS=1 CLAUDE_MEM_DISABLE_SUMMARY=1 CLAUDE_MEM_DISABLE_OBSERVATION=1 agy -p "Analyze our codebase for Django to FastAPI migration:
- Identify all Django-specific patterns used
- Map to FastAPI equivalents
- Estimate migration complexity per module
- Suggest migration order

Use only the built-in tools (grep_search, find_by_name, list_dir, view_file). Do not use run_command.
IMPORTANT: Do not ask any clarifying questions." --model <antigravity.model> --add-dir . --print-timeout 30m < /dev/null 2>/dev/null

# Version upgrade
CLAUDE_MEM_DISABLE_TOOL_HOOKS=1 CLAUDE_MEM_DISABLE_SUMMARY=1 CLAUDE_MEM_DISABLE_OBSERVATION=1 agy -p "Research breaking changes from Python 3.11 to 3.13.
Cross-reference with our codebase to identify:
- Deprecated features we use
- New features we could adopt
- Required changes

Use only the built-in tools (grep_search, find_by_name, list_dir, view_file). Do not use run_command.
IMPORTANT: Do not ask any clarifying questions." --model <antigravity.model> --add-dir . --print-timeout 30m < /dev/null 2>/dev/null
```

## When NOT to Use Antigravity

| Task                     | Reason                                     | Use Instead                  |
| ------------------------ | ------------------------------------------ | ---------------------------- |
| Design decisions         | Route should follow `agents.<target>.tool` | Resolve via `cli-tools.yaml` |
| Code implementation      | Route should follow `agents.<target>.tool` | Resolve via `cli-tools.yaml` |
| Debugging                | Route should follow `agents.<target>.tool` | Resolve via `cli-tools.yaml` |
| Simple file edits        | Overkill                                   | Claude Code directly         |
| Running tests            | Execution task                             | Claude Code directly         |
| Script / batch LLM calls | Not allowed by the terms of use            | `orchex llm`                 |

## Output Handling

### Saving to Files

Redirect stdout to a file inside a fresh output directory (see the "long-running execution" procedure in the antigravity-system skill), then check that the file is not empty before using it.

```bash
CLAUDE_MEM_DISABLE_TOOL_HOOKS=1 CLAUDE_MEM_DISABLE_SUMMARY=1 CLAUDE_MEM_DISABLE_OBSERVATION=1 agy -p "Generate comprehensive documentation for src/auth/

Use only the built-in tools (grep_search, find_by_name, list_dir, view_file). Do not use run_command.
IMPORTANT: Do not ask any clarifying questions." --model <antigravity.model> --add-dir src/auth --print-timeout 30m < /dev/null > '<dir>/out.md' 2> '<dir>/err.log'; echo $? > '<dir>/exit'
```

Copy `out.md` to the destination (for example `docs/auth-module.md`) only after the exit code and the content are checked.

## Rate Limits

Usage is counted against the subscription quota of the signed-in account. Plan accordingly for large research tasks, and do not rerun an expensive job without a reason (a timeout is not retried).
