---
name: pg-capacity
description: >-
  Check whether a Postgres database has enough connections, and where they go, with Little's Law (L = λ × W) applied to queries and to the connections themselves: pool sizing, max_connections, PgBouncer default_pool_size, "too many clients already", connection storms, idle-in-transaction sessions, dead clients kept alive by TCP keepalive. Works with whatever access you have: config only (pool sizes × processes against max_connections), client or pooler metrics (psycopg_pool stats, PgBouncer SHOW STATS, cloud connection metrics), or a read-only login (two reads of pg_stat_database, PostgreSQL 14+) that holds only pg_read_all_stats; admin logins are refused. Covers self-hosted Postgres, Amazon RDS and Aurora, Azure Database for PostgreSQL, AlloyDB and Cloud SQL. Every figure is labelled config, observed, derived or assumed. Use for capacity planning, sizing a pool, or load-test numbers that do not add up. Query tuning and schema design are not this skill.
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

`measure` subtracts its own polls from the counts, using the server's own timing so a slow
network does not erase the workload being measured. `--poll 0` skips the polls.

## Least privilege: the login `measure` needs, and what it refuses

The probe must not be able to damage the database it measures, even by mistake. So the
login is narrow, the session is read-only, and the tool checks both before it reads anything.

**The login to create.** One role with one grant. Ask the database operator to create it.
Do not create it yourself unless the user asks you to, and never with an admin login you were
not given for that purpose.

```sql
CREATE ROLE pgcap_monitor LOGIN PASSWORD '<from your secret store>';
GRANT pg_read_all_stats TO pgcap_monitor;
-- CONNECT on the database is granted to PUBLIC by default; grant it if yours revoked that.
```

- **`pg_read_all_stats`, not `pg_monitor`.** `pg_monitor` also includes
  `pg_stat_scan_tables`, which "allows executing monitoring functions that may take
  `ACCESS SHARE` locks on tables, potentially for a long time" (PostgreSQL docs, predefined
  roles). pg-capacity needs no lock and no table.
- **Without any grant it still works**, with less detail. `pg_stat_database` and
  `pg_settings` are readable by every role. In `pg_stat_activity` an ordinary role sees other
  roles' sessions with `state` and `backend_type` set to null (`pgstatfuncs.c`,
  `pg_stat_get_activity`). The tool then counts those rows separately and labels the open
  count `derived`, not `observed`.
- **No data access.** The tool reads no table, so the role needs no `SELECT` on anything.

**What the tool refuses.** Before it reads anything, `measure` checks the login and stops
(exit 2) if it finds any of these:

| It stops on | Why |
|---|---|
| a session that is not read-only | every statement must run read-only |
| `SUPERUSER`, `CREATEROLE`, `BYPASSRLS`, `REPLICATION` | none is needed to read statistics |
| membership of `rds_superuser`, `azure_pg_admin`, `cloudsqlsuperuser`, `alloydbsuperuser` | the managed admin roles: not superusers to Postgres, but able to do most of what one can |
| membership of `pg_write_all_data`, `pg_read_all_data`, `pg_signal_backend`, `pg_execute_server_program`, `pg_read_server_files`, `pg_write_server_files` | data access, ending sessions, or running code on the server |

`--allow-privileged-role` overrides the refusal for a person who has decided to accept it.
The session stays read-only either way. **Do not pass it on your own initiative.** Tell the
user which privilege the login has, and recommend the narrow role above.

**What the session can do.** Every connection sets `default_transaction_read_only=on`,
`statement_timeout=5000`, `lock_timeout=1000` and `idle_in_transaction_session_timeout=10000`.
It runs four fixed `SELECT` statements on `pg_settings`, `pg_roles`, `pg_stat_database` and
`pg_stat_activity`, and nothing else. A test fails the build if any other statement appears.
The load it adds is one small query per poll (default every 2 s) and two counter reads.

## Managed platforms

The driver is the same on Amazon RDS and Aurora, Azure flexible server, AlloyDB and Cloud SQL.
What differs is covered in [references/platforms.md](references/platforms.md), with the
vendor source for each fact. Read it before `measure` on a managed service. The short form:

- Their admin logins (`rds_superuser`, `azure_pg_admin`, `cloudsqlsuperuser`,
  `alloydbsuperuser`) are refused. Use a monitoring role.
- Amazon RDS holds extra slots in `rds.*` settings; `measure` subtracts them when it can read
  them. Aurora asks for 3 more: pass `--extra-reserved 3`. Azure's 15 are already inside the
  standard settings.
- Measure each instance, and connect past the pooler.
- Some settings cannot be changed: on Azure `client_connection_check_interval` is fixed at 0.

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

## When W is high, the cause is usually elsewhere

A hold time well above what the queries themselves need means something else is keeping the
connection: an open transaction, bloat the reader has to step over, or a write that does more
work than it should. Fixing those lowers W without touching a pool size. Each check below is
one read-only query that the `pg_read_all_stats` login from the least-privilege section can run.

```sql
-- Open transactions: an idle one holds its slot, its locks and the vacuum horizon
SELECT pid, usename, state, now() - xact_start AS xact_age
  FROM pg_stat_activity
 WHERE xact_start IS NOT NULL
 ORDER BY xact_start
 LIMIT 10;

-- Dead rows, bulk deletes, and how many updates were HOT (heap-only, no index writes)
SELECT relname, n_live_tup, n_dead_tup, n_tup_upd, n_tup_hot_upd, n_tup_del, last_autovacuum
  FROM pg_stat_user_tables
 ORDER BY n_dead_tup DESC
 LIMIT 10;

-- Indexes never scanned since the last stats reset; every write still pays for them
SELECT relname, indexrelname, idx_scan, pg_relation_size(indexrelid) AS bytes
  FROM pg_stat_user_indexes
 WHERE idx_scan = 0
 ORDER BY bytes DESC
 LIMIT 10;
```

How to read them:

- **An `idle in transaction` row with a large `xact_age`** is the cheapest find: fix the code
  path that keeps the transaction open (often an external API call inside it), and set the
  timeout in step 5 above.
- **A table where `n_tup_hot_upd` is a small share of `n_tup_upd`** rewrites its index entries
  on every update. Either an index covers a column that every update changes, or the page has
  no free space (default `fillfactor` 100). A table where the same rows are updated over and
  over (counters, appended JSONB) also bloats; facts that accumulate belong in their own table.
- **High `n_tup_del` with high `n_dead_tup`** points at bulk `DELETE` for retention.
  Partitioning and dropping a partition avoids the dead rows.
- **An unused index** is a candidate, not a verdict: the count starts at the last stats reset,
  and a unique or primary-key index enforces a constraint even when no query scans it.

The fixes are schema and query work, which this skill does not do. Hand them to a Postgres
best-practices skill if one is installed:

- **supabase-postgres-best-practices** ([supabase/agent-skills](https://github.com/supabase/agent-skills), MIT): rules for
  vacuum, partitioning, short transactions, index choice and JSONB, for Postgres anywhere.
- **postgres-best-practices** ([neondatabase/postgres-skills](https://github.com/neondatabase/postgres-skills), Apache-2.0):
  schema design, indexing, query optimisation and performance diagnostics.

These checks follow the argument of Neon's
[Postgres mistakes we all still make](https://neon.com/blog/postgres-mistakes-we-all-still-make):
each mistake ends as a connection held for longer.

## What this skill does not do

- It does not tune queries, indexes or schema. It tells you whether W is the problem, points
  at the likely cause, and hands the fix to a best-practices skill.
- It does not load-test. It reads what a system is already doing, or works from config.
- It does not write to the database. `measure` runs read-only and changes no setting.
- It does not certify percentile SLOs. Little's Law relates means; a p99 needs its own data.
- It does not take a connection string as an argument.
- It does not run with an admin or superuser login unless a person passes `--allow-privileged-role`, and the session stays read-only even then.
- It does not create roles or grant privileges. It tells the operator which single grant to make.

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
