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
- For `measure`: PostgreSQL 14 or later and a login that can read `pg_stat_database`,
  `pg_stat_activity` and `pg_settings`. Any role can; no superuser is needed.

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
