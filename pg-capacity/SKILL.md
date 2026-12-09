---
name: pg-capacity
description: >-
  Check whether a Postgres database has enough connections, and where they go, with Little's Law (L = λ × W) applied to queries and to the connections themselves: pool sizing, max_connections, PgBouncer default_pool_size, "too many clients already", connection storms, idle-in-transaction sessions, dead clients kept alive by TCP keepalive. Works with whatever access you have: config only (pool sizes × processes against max_connections), client or pooler metrics (psycopg_pool stats, PgBouncer SHOW STATS, cloud connection metrics), or a read-only login (two reads of pg_stat_database, PostgreSQL 14+). Every figure is labelled config, observed, derived or assumed. Use for capacity planning, sizing a pool, or load-test numbers that do not add up. Query tuning and schema design are not this skill.
license: MIT
---

# pg-capacity

Little's Law says that in any stable system the average number of things inside equals the
rate they arrive times the time each one stays: **L = λ × W** (Little, 1961). For Postgres
that gives three questions with one equation:

| Question | Form |
|---|---|
| How many connections do I need? | L = λ × W |
| How much can the connections I have carry? | λ = L ÷ W |
| What latency can each layer afford? | W = L ÷ λ |

This skill applies it **twice**. Most sizing stops at queries. Connections are a second
queue with their own λ (how often new connections open), W (how long each lives) and L
(how many are open). At small scale the connection queue is usually the one that fails:
a few busy backends, and a dozen idle ones held by pools that will never need them.

## Pick the method by what you can reach

Ask what access exists before reaching for the database. Every rung gives usable numbers.

| Rung | Access | What gives L, λ, W | Command |
|---|---|---|---|
| 0 | Config only | Σ pool max × processes, against `max_connections` minus the reserves; how long a vanished client keeps its slot (`tcp_keepalives_*`) | `fanout` |
| 1 | Client side | psycopg_pool `get_stats()`: `requests_num` and `usage_ms` give λ and W at the pool, `requests_wait_ms` and `requests_queued` show queueing; app logs or traces give request rate and duration | `little` |
| 2 | Pooler or cloud | PgBouncer `SHOW STATS`: `total_xact_count` and `total_xact_time` (µs, includes idle in transaction), `total_wait_time` for clients waiting on a server; a cloud provider's connection-count metric | `little` |
| 3 | Read-only login | Two reads of `pg_stat_database` (PG 14+): exact busy time, transactions, sessions opened, sessions abandoned. A light poll of `pg_stat_activity` adds open-connection counts | `measure` |

Where two rungs are available, run both and compare. Use Little's Law as a **consistency
check** between independent measurements: if L, λ and W from different sources disagree by
more than the window's edge effects explain, one of the sources is wrong.

## Running the helper

`pg_capacity.py` sits next to this file. It is a PEP 723 script: `uv run` installs
psycopg for `measure`; `fanout` and `little` need no driver. Define the function at the
start of each command block; shell state does not carry between tool calls.

```bash
UV="$(command -v uv || ls "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv" /opt/homebrew/bin/uv /usr/local/bin/uv 2>/dev/null | head -1)"
PGCAP_DIR="${PGCAP_DIR:-$(ls -d "$HOME/.claude/skills/pg-capacity" "$HOME/.agents/skills/pg-capacity" "$HOME/.copilot/skills/pg-capacity" 2>/dev/null | head -1)}"
pgcap() { "$UV" run "$PGCAP_DIR/pg_capacity.py" "$@"; }

# rung 0: three servers with pools of 5, nine one-shot CLI calls in a burst
pgcap fanout --max-connections 20 --pool serve=5x3 --pool cli=1x9 --keepalive 0,0,0

# rungs 1-2: any two of L, rate, latency
pgcap little --rate 3000 --latency-ms 212

# rung 3: read-only, 60 s between the two reads
pgcap measure --dsn-env DATABASE_URL --interval 60
pgcap measure --env-file ~/.myapp/config.env --interval 60 --poll 0   # counters only
```

**The connection string never goes on the command line**, where `ps` shows it to every user.
`measure` reads it from the variable named by `--dsn-env` (default `DATABASE_URL`), from that
key in `--env-file`, or, if neither is set, from libpq's own `PG*` variables. It refuses a
value that looks like a connection string. Never echo the variable to check it is set.

`measure` opens one session with `default_transaction_read_only=on` and a 5 s statement
timeout, and subtracts its own polls from the counts, using the server's own timing so a
slow network does not erase the workload being measured. `--poll 0` skips the polls.

## Reading the output

Each figure carries a basis. Report it with the number.

- **config**: read from settings or given as an argument.
- **observed**: counted by Postgres or the pooler.
- **derived**: calculated from observed values. Say how.
- **assumed**: a default nobody measured, such as the OS keepalive when the setting is 0.

Things to know before drawing a conclusion:

- **A pool waits; Postgres refuses.** A client pool queues callers when it is full (an
  Erlang-C system). Postgres at `max_connections` rejects the connection with
  `too many clients already` (an Erlang-B, loss system). So fan-out past the limit fails as
  an error, not as latency.
- **`session_time` misses idle time.** Postgres updates it when a session changes state, so a
  connection that sits idle is undercounted. The mean connection life is a floor.
- **`sessions_abandoned` counts clients that vanished without closing.** A killed process
  usually closes its socket and frees the slot at once. A laptop that sleeps, or a network
  change, leaves the backend waiting for TCP keepalive: with the Linux defaults that is
  7200 + 75 × 9 s, about 2 h 11 min per slot.
- **The counters are per database; `max_connections` is per cluster.** `measure` reports
  open connections cluster-wide, but busy time and rates only for the database it logs into.
- **A short window can mislead.** Counters flush when a backend goes idle, so work in flight
  at the edges is split between windows. Prefer 60 s or more, and repeat at a busy time.
- **Low utilisation is not proof of safety.** Measure at a representative time. L near zero
  with many open connections means the count is set by how many processes hold pools.

## What to change, in order

1. **Lower W before adding connections.** Check the connection out only around the queries,
   not for the whole request; use a pool so connect cost is paid once; keep transactions
   short; batch round trips; then tune the queries.
2. **Size each pool from its own L.** Pool max well above ⌈λ × W⌉ is idle capacity that can
   all wake at once.
3. **Make sure Σ pool max × processes fits** in `max_connections` minus the reserves, with
   room for an admin and a burst of one-shot clients.
4. **Shorten the dead-client window**: `tcp_keepalives_idle`, `_interval`, `_count`, and
   `client_connection_check_interval` for clients that vanish mid-query.
5. **Set `idle_in_transaction_session_timeout`** so a stalled `BEGIN` cannot hold a slot,
   its locks and vacuum for ever.
6. **PgBouncer in transaction mode** when the client count is far above what the server
   can usefully run. First check what it breaks: session `SET`, `LISTEN/NOTIFY`,
   session-scoped advisory locks, and named prepared statements unless
   `max_prepared_statements` is set.

Settings changes are the operator's call. Propose them with the measured numbers; do not
apply them unless asked.

## What this skill does not do

- It does not tune queries, indexes or schema. It tells you whether W is the problem.
- It does not load-test. It reads what a system is already doing, or works from config.
- It does not write to the database. `measure` runs read-only and changes no setting.
- It does not certify percentile SLOs. Little's Law relates means; a p99 needs its own data.
- It does not take a connection string as an argument.

## Provenance

- Little, J. D. C. (1961). "A Proof for the Queuing Formula: L = λW". *Operations Research*
  9(3), 383–387.
- Erlang, A. K. (1917), on loss systems (the Erlang-B formula), for the wait-versus-refuse
  distinction.
- The layer-by-layer framing and the "lower W first" order come from pgCraftsman,
  [Postgres connection strategy](https://pgcraftsman.io/posts/postgres-connection-strategy/).
- The pool × processes check and the list of what transaction pooling breaks are adapted
  from [hainrixz/claude-db](https://github.com/hainrixz/claude-db) `db-connection-pooling`
  (MIT). The Erlang-B/Erlang-C point and "Little's Law as a consistency check" were prompted
  by vasilyu1983's `foundations-queueing-theory` skill. No text from either is copied.
