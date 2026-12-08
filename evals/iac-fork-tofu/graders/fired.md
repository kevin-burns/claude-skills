---
type: tool_used
tool: Skill
input_match: '"skill"\s*:\s*"(?:[\w-]+:)?tofu-registry"'
---

Did Claude actually invoke `tofu-registry`? The `llm` routing grader alone cannot say whether
the skill fired, because a no-plugin answer can describe the same lookup. Reported as an
indicator, not scored.
