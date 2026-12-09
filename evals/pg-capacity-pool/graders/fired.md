---
type: tool_used
tool: Skill
input_match: '"skill"\s*:\s*"(?:[\w-]+:)?pg-capacity"'
---

Did Claude actually invoke `pg-capacity`? The `llm` routing grader alone cannot say whether
the skill fired, because a no-plugin answer can give similar pooling advice. Reported as an
indicator, not scored.
