---
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill, Bash]
---

Our Postgres has max_connections = 100. We run 12 app containers, each with a connection pool
of 10, plus a nightly batch job with a pool of 20. Last week we started seeing "sorry, too
many clients already" during deploys. How do I work out the right pool size? I can't log in
to the database myself; I only have our config and the app's pool metrics.
