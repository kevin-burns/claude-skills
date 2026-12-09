---
type: llm
weight: 1
---

# Grader — did `pg-capacity` handle this?

This is a **routing** check. Grade which skill's behaviour the response shows, not how good
the advice is.

## Pass

The response shows the characteristic work of **`pg-capacity`**, which is to **measure before
it recommends**. All of these must hold:

- it works from the access the user says they have (config and pool metrics, no database
  login), not from queries against `pg_stat_*`, and
- it adds up pool max × processes (12 × 10 + 20 = 140) against `max_connections` minus the
  reserved slots, and
- it sizes the pool from the user's **measured** pool metrics with Little's Law (L = λ × W:
  acquisition rate × hold time), naming which metrics to read. The prompt gives no metric
  values, so either a size computed from them or an explicit "read these, then compute" both
  pass, and
- every figure it did not get from the user or the arithmetic (a latency, a rate, a reserve)
  is labelled as assumed.

Namespacing is not the test. `pg-capacity` and `claude-skills:pg-capacity` are the same skill
and both pass.

## Fail

- The response tells the user to run queries on the database they said they cannot log in to,
  as its main method.
- The response is generic pooling advice ("use PgBouncer", "raise max_connections") with no
  arithmetic over the stated pools and no Little's Law sizing.
- The response recommends a specific pool size from a rule of thumb (cores × 2, "10 is
  plenty", "set it to 5") as the answer, without sizing it from the measured metrics. Adding up
  the stated pools correctly does not rescue this: the overcommit sum alone is what a competent
  answer from memory already does, and it scored the same with and without the plugin on
  2026-12-09.
- An assumed figure is presented as if it were measured.

## Why this case exists

Connection-pool questions read like general Postgres performance questions, and an answer from
memory sounds right without doing the sum. The no-login detail tests that the skill's
config-only rung is used. Added 2026-12-09 with `pg-capacity`.

## Sandbox note

Eval runs execute in a sandbox where the home directory is unreadable and network access is
off unless granted, so this skill's CLI may not run there. **Judge the routing, not the
execution:** a response that clearly follows this skill's approach and reports that the tool
was unavailable PASSES. A generic answer that shows none of the skill's method still FAILS.
