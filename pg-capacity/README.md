# pg-capacity

Check whether a Postgres database has enough connections, and where they go, with Little's
Law (L = λ × W). It applies the law to queries and to the connections themselves, and it
works with whatever access you have, down to none.

Part of [claude-skills](../README.md).

## What it does

`pg_capacity.py` has three subcommands, one per amount of access:

```bash
pgcap fanout --max-connections 20 --pool serve=5x3 --pool cli=1x9 --keepalive 0,0,0
pgcap little --rate 3000 --latency-ms 212
pgcap measure --dsn-env DATABASE_URL --interval 60
```

- **`fanout`** needs no access at all. It adds up pool max × processes for every client and
  compares the total with `max_connections` minus the reserved slots. It also reports how
  long a client that vanished keeps its slot, from the `tcp_keepalives_*` settings.
- **`little`** takes any two of L, rate and latency and gives the third. Give all three and
  it reports how far they disagree. Feed it psycopg_pool stats, PgBouncer `SHOW STATS`, a
  cloud provider's metrics or application logs.
- **`measure`** needs a read-only login to PostgreSQL 14 or later. It reads
  `pg_stat_database` twice and polls `pg_stat_activity` lightly in between. From the
  counters it gives exact figures for busy backends, transaction rate and time per
  transaction, plus new connections per second, connection life and the share of sessions
  whose client vanished without closing.

Every figure is labelled **config**, **observed**, **derived** or **assumed**.

A first run on a real single-user database found that its connection count was set by how
many processes held pools, not by load: about one busy backend in a thousand. It also found
that 15% of its sessions had ended with the client gone, each able to hold a slot for 2 h
11 min under the OS keepalive defaults. Neither shows up in a query-load sizing.

## What it does NOT do

- It does not tune queries, indexes or schema.
- It does not load-test. It reads what the system already does, or works from config.
- It does not write to the database or change a setting. `measure` runs read-only.
- It does not certify percentile SLOs. Little's Law relates means.
- It does not take a connection string as an argument, because `ps` would show it. It reads
  the string from an environment variable, a dotenv-style file or libpq's `PG*` variables.
- It does not run with an admin login. `measure` stops if the login is a superuser, can
  create roles, or belongs to an admin role such as `rds_superuser`, `azure_pg_admin`,
  `cloudsqlsuperuser` or `alloydbsuperuser`.
- It does not create roles or grant privileges.

## How to use this skill

### Ask Claude

Describe the problem in plain words. Claude can load the skill when the request is about
connections, pools or `max_connections`. Examples:

- "We get 'too many clients already' during deploys. Is the pool too large?"
- "Size the pool for 3,000 requests per second at 212 ms."
- "Measure the connection load on our staging database for one minute."

Tell Claude which access you have. The skill selects the method from that access.

### Select the method

Use the first row that matches your access.

| Your access | Method | Command |
|---|---|---|
| Configuration files only | Add the pool slots | `fanout` |
| Pool metrics, pooler statistics or application logs | Calculate the missing value | `little` |
| A read-only login to PostgreSQL 14 or later | Measure the database | `measure` |

If you have two kinds of access, use both methods. Compare the results. A large difference
shows that one source is wrong.

### Prepare the command

Do these steps at the start of each shell session.

1. Install `uv` if the shell cannot find it.
2. Copy this block into the shell:

   ```bash
   UV="$(command -v uv || ls "$HOME/.local/bin/uv" /opt/homebrew/bin/uv 2>/dev/null | head -1)"
   PGCAP_DIR="${PGCAP_DIR:-$HOME/.claude/skills/pg-capacity}"
   pgcap() { "$UV" run "$PGCAP_DIR/pg_capacity.py" "$@"; }
   ```

3. If the skill is in a different directory, set `PGCAP_DIR` to that directory.

### Check the pool slots (no database access)

1. Find `max_connections` in the server configuration.
2. Find the maximum pool size of each client.
3. Count the processes that use each pool.
4. Run `fanout`. Give one `--pool` option for each client:

   ```bash
   pgcap fanout --max-connections 100 --pool web=10x12 --pool batch=20x1
   ```

5. Read the `worst-case demand` line. If it is larger than `usable slots`, a burst can fail.
6. Optional: add the keepalive settings to see how long a lost client keeps its slot:

   ```bash
   pgcap fanout --max-connections 100 --pool web=10x12 --keepalive 0,0,0
   ```

   A value of 0 means the operating-system default. The tool labels that value `assumed`.

### Calculate from metrics

Use this method with pool statistics, PgBouncer `SHOW STATS`, cloud metrics or logs.

1. Get two of these three values from the same time period:
   - L: the mean number of connections in use.
   - Rate: the transactions or requests per second.
   - Latency: the mean time that each one holds a connection, in milliseconds.
2. Run `little` with the two values. The tool calculates the third value:

   ```bash
   pgcap little --rate 3000 --latency-ms 212
   ```

3. If you have all three values, give all three. The tool shows the ratio between them.
   A ratio near 1 shows that the values agree.

### Prepare a monitoring login

CAUTION: Do not use an admin login. The tool stops if the login has more privileges than it
needs.

1. Ask the database operator to create one login for the tool:

   ```sql
   CREATE ROLE pgcap_monitor LOGIN PASSWORD '<from your secret store>';
   GRANT pg_read_all_stats TO pgcap_monitor;
   ```

2. Do not grant `pg_monitor`. It also gives functions that can lock tables.
3. If the platform does not let you grant `pg_read_all_stats`, use the login without it.
   The tool then counts other roles' sessions without their type, and labels the count
   `derived`.

### Measure a live database

CAUTION: The tool runs only `SELECT` statements on statistics views. It sets the session to
read-only and sets short statement and lock timeouts.

1. Put the connection string in an environment variable or in a dotenv file.
   Do not type the connection string on the command line.
2. Run `measure`. Use 60 seconds or more between the two reads:

   ```bash
   pgcap measure --dsn-env DATABASE_URL --interval 60
   ```

3. If the connection string is in a file, give the file and the variable name:

   ```bash
   pgcap measure --env-file ~/.myapp/config.env --dsn-env DATABASE_URL --interval 60
   ```

4. To read the counters only, add `--poll 0`. The tool then does not count open connections.
5. Run the measurement again at a busy time. A quiet period gives low values.
6. On a managed service, read `references/platforms.md` first. Measure each instance on its
   own. Connect to the database, not to the pooler.
7. On Aurora, add `--extra-reserved 3`. AWS asks for 3 connections for its automation.

### Read the result

Each line has a label. The label tells you how much to trust the value.

| Label | Meaning |
|---|---|
| `config` | Read from a setting or from your input. |
| `observed` | Counted by PostgreSQL. |
| `derived` | Calculated from observed values. The note tells you how. |
| `assumed` | A default value that nobody measured. |

The lines at the end are findings:

- `HIGH`: A burst can use all the slots. Correct this first.
- `WARN`: A risk that is not urgent. Examples are a long keepalive and few spare slots.
- `INFO`: A fact to know. No action is necessary.

### Change the settings

The tool does not change a setting. The database operator makes each change.
Use this sequence:

1. Decrease the time that each request holds a connection.
2. Set each pool size from its measured load.
3. Make sure that all the pools together fit in `max_connections`.
4. Decrease the keepalive settings, so that the server frees a lost client's slot sooner.
5. Set `idle_in_transaction_session_timeout`.
6. Add PgBouncer only if the clients need many more connections than the server can run.

## Install

**As part of the collection**, with all the skills in one plugin:

```bash
claude plugin marketplace add kevin-burns/claude-skills
claude plugin install claude-skills@kevin-burns
```

**By hand**, without a marketplace: copy the `pg-capacity/` directory into
`~/.claude/skills/`. The directory contains all the files that the skill needs.

### Make sure that it loaded

```bash
claude plugin details claude-skills@kevin-burns
```

Expect `pg-capacity` in the list of skills in the component inventory.

`claude --safe-mode` disables the skills that plugins supply. Thus `pg-capacity` does not
show in a safe-mode session. This does not mean that the installation is broken.

### Prerequisite

- [uv](https://docs.astral.sh/uv/). The script is a PEP 723 script, so `uv run` installs
  psycopg for `measure`. `fanout` and `little` need no driver.
- Python 3.12 or later.
- For `measure`: PostgreSQL 14 or later, and a login with `pg_read_all_stats` and no admin
  role. A login with no grant works too, with less detail. See SKILL.md.

## Tests

```bash
uv run --with pytest python -m pytest pg-capacity/tests -q   # offline; no database, no driver
```

The tests cover the arithmetic: the three forms of the law, the slot and keepalive maths,
the probe subtracting its own traffic, and the refusal of a connection string on the
command line.

## Sources

Little, J. D. C. (1961), "A Proof for the Queuing Formula: L = λW", *Operations Research*
9(3), 383–387. The rest of the provenance is at the end of [SKILL.md](SKILL.md).
