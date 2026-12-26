# Commit & PR/MR Message Style — claude-skills

How to write commits and PR descriptions in this repo. The `commit-pr` subagent reads this file
and follows it over its own defaults. It is a playbook, not an agent, so it has no frontmatter.

## Commit messages
- **Subject:** `<area>: <what is now true>`. The area is the skill or directory the change
  touches (`iac-diagram`, `c7search`, `evals`, `ci`, `CHANGELOG`); the rest says what the change
  makes true, in plain words. Not `feat:`/`fix:` prefixes. No trailing period, ≤ ~72 chars.
  Add a release in parentheses when the commit ships one: `(c7search v0.5.0)`. GitHub appends
  `(#NN)` on a squash merge; don't write it yourself.
- **Body** (when the change isn't trivial): wrap ~72 cols. Explain *why* and the impact, not a
  restatement of the diff. Name the bead or issue when there is one.

Example (951a75e):
```
Beads instructions: say the DB has no remote, drop bd dolt push

The beads DB is local-only by decision because this repository is public,
and bd dolt remote list reports no remotes. CLAUDE.md and AGENTS.md still
described syncing to refs/dolt/data and told agents to run bd dolt push.
```

## PR descriptions
Cover, in plain prose: what changed and why; testing done (the tests, evals and pre-commit
hooks that ran, with results); linked beads or issues.

## Hard rules
- **No** `Co-Authored-By`, AI or tool attribution, "Generated with Claude Code", or session-link
  trailer anywhere: subject, body, PR title or PR body. The repository is public.
- No secrets, tokens, hostnames, IPs or client names in any message.
- Don't push, open or merge. That is the caller's decision, and every push to this public repo
  is asked for first.
