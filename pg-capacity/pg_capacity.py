# /// script
# requires-python = ">=3.12"
# dependencies = ["psycopg[binary]>=3.2"]
# ///
"""Little's Law capacity check for Postgres connections.

Three subcommands, one per amount of access you have:

  fanout   config only, no access: sum of pool slots against max_connections
  little   any two of L, rate, latency -> the third; all three -> a consistency check
  measure  read-only login: two reads of pg_stat_database (PG 14+) plus a light poll
           of pg_stat_activity, giving L, rate and W for queries AND for connections

Every figure carries a basis: config (read from settings), observed (counted),
derived (calculated from observed values) or assumed (a default nobody measured).

The connection string is never accepted on the command line, where `ps` shows it.
It comes from an environment variable (--dsn-env), a dotenv-style file
(--env-file), or libpq's own PG* variables.

The arithmetic is plain functions with no I/O, so tests run without psycopg.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

LINUX_DEFAULT_KEEPALIVE = (7200, 75, 9)  # tcp_keepalive_time, _intvl, _probes
SETTING_NAMES = (
    "max_connections",
    "superuser_reserved_connections",
    "reserved_connections",
    "tcp_keepalives_idle",
    "tcp_keepalives_interval",
    "tcp_keepalives_count",
    "client_connection_check_interval",
    "idle_in_transaction_session_timeout",
    "idle_session_timeout",
    "server_version_num",
    # Amazon RDS: slots for rds_superuser and for the internal rds_reserved role, both taken
    # out of max_connections. Absent on other platforms, where the query returns no row.
    "rds.rds_superuser_reserved_connections",
    "rds.rds_reserved_connections",
)


@dataclass
class Figure:
    name: str
    value: float | int | str | None
    unit: str
    basis: str  # config | observed | derived | assumed
    note: str = ""


@dataclass
class Finding:
    level: str  # high | warn | info
    text: str


@dataclass
class Report:
    figures: list[Figure] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)

    def add(self, *a, **k) -> None:
        self.figures.append(Figure(*a, **k))

    def to_json(self) -> str:
        return json.dumps(
            {"figures": [asdict(f) for f in self.figures], "findings": [asdict(f) for f in self.findings]},
            indent=2,
        )

    def to_text(self) -> str:
        out = []
        for f in self.figures:
            v = f.value
            if isinstance(v, float):
                v = f"{v:.4g}"
            line = f"  {f.name:<34} {v!s:>10} {f.unit:<8} [{f.basis}]"
            if f.note:
                line += f"  {f.note}"
            out.append(line)
        if self.findings:
            out.append("")
            for x in self.findings:
                out.append(f"  {x.level.upper():<5} {x.text}")
        return "\n".join(out)


# --------------------------------------------------------------------------- pure


def usable_slots(max_connections: int, superuser_reserved: int, reserved: int = 0) -> int:
    """Slots an ordinary role can take: max_connections minus both reserves."""
    return max(0, max_connections - superuser_reserved - reserved)


def keepalive_window(idle: int, interval: int, count: int) -> tuple[int, str]:
    """Seconds a silently vanished client can hold its backend before TCP gives up.

    A setting of 0 means "use the OS default"; the Linux defaults are assumed then.
    """
    basis = "config"
    d_idle, d_int, d_cnt = LINUX_DEFAULT_KEEPALIVE
    if idle == 0 or interval == 0 or count == 0:
        basis = "assumed"
    idle = idle or d_idle
    interval = interval or d_int
    count = count or d_cnt
    return idle + interval * count, basis


def parse_pool(spec: str) -> tuple[str, int, int]:
    """'name=5x3' -> ('name', 5, 3); 'name=5' -> ('name', 5, 1)."""
    if "=" not in spec:
        raise ValueError(f"pool spec needs NAME=SIZE[xCOUNT]: {spec!r}")
    name, rhs = spec.split("=", 1)
    size_s, _, count_s = rhs.lower().partition("x")
    size, count = int(size_s), int(count_s or 1)
    if not name or size < 0 or count < 1:
        raise ValueError(f"bad pool spec: {spec!r}")
    return name, size, count


def little(L: float | None = None, rate: float | None = None, latency_s: float | None = None) -> dict:
    """L = rate x W. Give two, get the third. Give three, get the ratio L / (rate x W)."""
    given = sum(v is not None for v in (L, rate, latency_s))
    if given < 2:
        raise ValueError("give at least two of L, rate, latency")
    if given == 3:
        assert L is not None and rate is not None and latency_s is not None
        predicted = rate * latency_s
        return {"L": L, "rate": rate, "latency_s": latency_s, "predicted_L": predicted,
                "ratio": (L / predicted) if predicted else math.inf}
    if L is None:
        assert rate is not None and latency_s is not None
        return {"L": rate * latency_s, "rate": rate, "latency_s": latency_s, "solved": "L"}
    if rate is None:
        assert latency_s is not None
        return {"L": L, "rate": (L / latency_s) if latency_s else math.inf, "latency_s": latency_s, "solved": "rate"}
    return {"L": L, "rate": rate, "latency_s": (L / rate) if rate else math.inf, "solved": "latency_s"}


def fanout_report(max_connections: int, superuser_reserved: int, reserved: int,
                  pools: list[tuple[str, int, int]], keepalive: tuple[int, int, int] | None,
                  extra_reserved: int = 0) -> Report:
    r = Report()
    usable = usable_slots(max_connections, superuser_reserved, reserved + extra_reserved)
    r.add("max_connections", max_connections, "", "config")
    r.add("usable slots", usable, "", "derived",
          "after superuser_reserved, reserved" + (" and --extra-reserved" if extra_reserved else ""))
    demand = 0
    for name, size, count in pools:
        r.add(f"pool {name}", size * count, "slots", "config", f"{size} x {count} processes")
        demand += size * count
    r.add("worst-case demand", demand, "slots", "derived", "every pool full at once")
    if demand > usable:
        r.findings.append(Finding("high", f"pools can ask for {demand} slots and only {usable} exist: "
                                  "a burst ends in 'too many clients', not in a wait"))
    elif usable - demand < 3:
        r.findings.append(Finding("warn", f"{usable - demand} slots spare when every pool is full"))
    if keepalive is not None:
        window, basis = keepalive_window(*keepalive)
        r.add("dead-client window", window, "s", basis, "how long a vanished client keeps its slot")
        if window > 900:
            r.findings.append(Finding("warn", f"a client lost to sleep or a network change holds its slots "
                                      f"for up to {window} s; lower tcp_keepalives_*"))
    return r


def measure_report(settings: dict[str, int], a: dict, b: dict, polls: list[dict],
                   own_xacts: int = 0, own_active_ms: float = 0.0, extra_reserved: int = 0) -> Report:
    """Turn two pg_stat_database snapshots and a list of pg_stat_activity polls into figures.

    `a` and `b` carry: t (epoch s), xacts, active_ms, session_ms, iit_ms, sessions,
    abandoned, fatal, killed. `own_*` is this tool's own traffic between the reads,
    subtracted so the probe does not measure itself.
    """
    r = Report()
    dt = b["t"] - a["t"]
    if dt <= 0:
        raise ValueError("second snapshot is not later than the first")
    dx = max(0, b["xacts"] - a["xacts"] - own_xacts)
    d_active = max(0.0, b["active_ms"] - a["active_ms"] - own_active_ms)
    d_iit = b["iit_ms"] - a["iit_ms"]
    d_sess = b["sessions"] - a["sessions"]

    provider_held = (settings.get("rds.rds_superuser_reserved_connections", 0)
                     + settings.get("rds.rds_reserved_connections", 0))
    usable = usable_slots(settings["max_connections"], settings["superuser_reserved_connections"],
                          settings.get("reserved_connections", 0) + provider_held + extra_reserved)
    r.add("window", dt, "s", "observed")
    note = f"max_connections {settings['max_connections']}"
    if provider_held:
        note += f", {provider_held} held by rds.* reserve settings"
    if extra_reserved:
        note += f", {extra_reserved} more held back by the provider (--extra-reserved)"
    r.add("usable slots", usable, "", "derived", note)

    lam = dx / dt
    L_db = d_active / 1000 / dt
    r.add("rate (transactions)", lam, "/s", "observed", f"{dx} in window, own probe traffic removed")
    r.add("L busy backends", L_db, "", "observed", "active_time / window: exact, not sampled")
    if dx:
        r.add("W per transaction", d_active / dx, "ms", "derived", "active_time / transactions")
    else:
        r.add("W per transaction", None, "ms", "derived", "no transactions in window")
    r.add("L idle in transaction", d_iit / 1000 / dt, "", "observed")

    r.add("new connections", d_sess / dt, "/s", "observed", f"{d_sess} in window")
    if b["sessions"]:
        mean_life = b["session_ms"] / 1000 / b["sessions"]
        r.add("mean connection life (floor)", mean_life, "s", "derived",
              "session_time misses idle time, so real lives are longer")
        share = b["abandoned"] / b["sessions"]
        r.add("abandoned share (all time)", share, "", "observed",
              f"{b['abandoned']} of {b['sessions']}: client vanished without closing")
    else:
        mean_life, share = None, 0.0

    peak_open = mean_open = None
    if polls:
        opens = [p["open"] for p in polls]
        mean_open, peak_open = sum(opens) / len(opens), max(opens)
        hidden = max(p.get("hidden", 0) for p in polls)
        if hidden:
            r.add("open connections mean", mean_open, "", "derived",
                  f"{len(polls)} polls; up to {hidden} rows of other roles counted without their type")
        else:
            r.add("open connections mean", mean_open, "", "observed", f"{len(polls)} polls, cluster-wide")
        r.add("open connections peak", peak_open, "", "derived" if hidden else "observed")
        if mean_life is not None and d_sess:
            r.add("open predicted (rate x life)", d_sess / dt * mean_life, "", "derived",
                  "below the observed mean means lives are longer than the floor")

    window, kbasis = keepalive_window(settings.get("tcp_keepalives_idle", 0),
                                      settings.get("tcp_keepalives_interval", 0),
                                      settings.get("tcp_keepalives_count", 0))
    r.add("dead-client window", window, "s", kbasis, "tcp_keepalives_*; 0 means the OS default")

    # ---- findings
    if peak_open is not None and usable - peak_open < 3:
        r.findings.append(Finding("high", f"peak {peak_open} open of {usable} usable slots"))
    if mean_open is not None and L_db < 1 and mean_open >= 3:
        busy = max(L_db, 0.001)
        r.findings.append(Finding("info", f"about {mean_open / busy:.0f} open connections per busy one: "
                                  "the count is set by how many processes hold pools, not by load"))
    if window > 900 and share > 0.05:
        r.findings.append(Finding("warn", f"{share:.0%} of sessions were abandoned and each can hold its "
                                  f"slot for up to {window} s; lower tcp_keepalives_*"))
    if settings.get("idle_in_transaction_session_timeout", 0) == 0:
        lvl = "warn" if b["iit_ms"] > 0 else "info"
        r.findings.append(Finding(lvl, "idle_in_transaction_session_timeout is off: a client that ran "
                                  "BEGIN and stalled keeps its slot and its locks"))
    return r


# Roles that make a login able to change data, roles or the server. pg-capacity needs none of
# them: pg_read_all_stats is enough. Provider admin roles are listed by name because they are
# ordinary roles to Postgres, not superusers, yet they can do most of what a superuser can.
REFUSED_ROLE_MEMBERSHIPS = (
    "rds_superuser", "azure_pg_admin", "cloudsqlsuperuser", "alloydbsuperuser",
    "pg_write_all_data", "pg_read_all_data", "pg_execute_server_program",
    "pg_write_server_files", "pg_read_server_files", "pg_signal_backend",
)


def assess_privileges(p: dict) -> tuple[bool, list[Finding], list[Figure]]:
    """Decide whether the login is narrow enough to run with. Pure: `p` comes from the server.

    Keys: rolsuper, rolcreaterole, rolbypassrls, rolreplication, rolcreatedb (bool),
    memberships (list of names from REFUSED_ROLE_MEMBERSHIPS that the login holds),
    read_all_stats (bool), read_only (str 'on'/'off').
    """
    reasons = []
    if p.get("rolsuper"):
        reasons.append("superuser")
    for attr in ("rolcreaterole", "rolbypassrls", "rolreplication"):
        if p.get(attr):
            reasons.append(attr.removeprefix("rol").upper())
    reasons += [f"member of {m}" for m in p.get("memberships", [])]
    findings: list[Finding] = []
    figures = [Figure("login privileges", ", ".join(reasons) or "none beyond login", "", "observed")]
    if p.get("rolcreatedb"):
        findings.append(Finding("info", "the login can create databases; a monitoring login does not need that"))
    if p.get("read_all_stats"):
        figures.append(Figure("can see other roles' sessions", "yes", "", "observed", "pg_read_all_stats"))
    else:
        figures.append(Figure("can see other roles' sessions", "no", "", "observed",
                              "open counts include them without their type; grant pg_read_all_stats"))
    if p.get("read_only") != "on":
        findings.append(Finding("high", "the session is not read-only; pg-capacity stops"))
        return False, findings, figures
    if reasons:
        findings.append(Finding("high", "this login is more privileged than pg-capacity needs ("
                                + ", ".join(reasons) + "). Use a login with only pg_read_all_stats"))
        return False, findings, figures
    return True, findings, figures


def read_env_file(path: Path, key: str) -> str | None:
    """Return KEY's value from a dotenv-style file. Never prints it."""
    found = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        k, sep, v = line.partition("=")
        if sep and k.strip() == key:
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            found = v
    return found


# --------------------------------------------------------------------------- I/O

COUNTERS_SQL = """
select extract(epoch from clock_timestamp())::float8,
       xact_commit + xact_rollback, active_time, session_time, idle_in_transaction_time,
       sessions, sessions_abandoned, sessions_fatal, sessions_killed
from pg_stat_database where datname = current_database()
"""
# Without pg_read_all_stats, Postgres hides `state` and `backend_type` of other roles'
# sessions (pgstatfuncs.c, pg_stat_get_activity). Their rows still appear, so they are counted
# separately as "hidden": a row with a role and a database but no visible type. Requiring a
# database leaves out background workers such as the logical replication launcher, which run
# under a role but connect to no database. Parallel workers of another role's query still
# count, which is why the figure is labelled derived, not observed.
POLL_SQL = """
select count(*) filter (where backend_type = 'client backend' and pid <> pg_backend_pid()),
       count(*) filter (where backend_type is null and usesysid is not null and datid is not null),
       count(*) filter (where backend_type = 'client backend' and state = 'active'
                        and pid <> pg_backend_pid()),
       extract(epoch from clock_timestamp() - statement_timestamp()) * 1000
from pg_stat_activity
"""
SETTINGS_SQL = "select name, setting from pg_settings where name = any(%s)"
PRIVILEGES_SQL = """
select r.rolsuper, r.rolcreaterole, r.rolbypassrls, r.rolreplication, r.rolcreatedb,
       array(select b.rolname from pg_roles b
             where b.rolname = any(%s) and pg_has_role(current_user, b.oid, 'USAGE')),
       pg_has_role(current_user, 'pg_read_all_stats', 'USAGE'),
       current_setting('transaction_read_only')
from pg_roles r where r.rolname = current_user
"""
ALL_SQL = (COUNTERS_SQL, POLL_SQL, SETTINGS_SQL, PRIVILEGES_SQL)


def _snapshot(cur) -> dict:
    cur.execute(COUNTERS_SQL)
    t, x, act, sess_ms, iit, s, ab, fa, ki = cur.fetchone()
    return {"t": t, "xacts": int(x), "active_ms": float(act), "session_ms": float(sess_ms),
            "iit_ms": float(iit), "sessions": int(s), "abandoned": int(ab), "fatal": int(fa), "killed": int(ki)}


SESSION_OPTIONS = ("-c default_transaction_read_only=on -c statement_timeout=5000 "
                   "-c lock_timeout=1000 -c idle_in_transaction_session_timeout=10000")


def run_measure(conninfo: str, interval: float, poll: float, extra_reserved: int = 0,
                allow_privileged: bool = False) -> Report:
    import psycopg  # imported here so the pure functions and their tests need no driver

    with psycopg.connect(conninfo, autocommit=True, options=SESSION_OPTIONS,
                         application_name="pg-capacity") as conn:
        cur = conn.cursor()
        cur.execute(PRIVILEGES_SQL, (list(REFUSED_ROLE_MEMBERSHIPS),))
        su, cr, byp, repl, cdb, members, ras, ro = cur.fetchone()
        ok, pfind, pfig = assess_privileges({
            "rolsuper": su, "rolcreaterole": cr, "rolbypassrls": byp, "rolreplication": repl,
            "rolcreatedb": cdb, "memberships": list(members), "read_all_stats": ras, "read_only": ro})
        if not ok and not (allow_privileged and ro == "on"):
            r = Report(figures=pfig, findings=pfind)
            print(r.to_text(), file=sys.stderr)
            raise SystemExit(2)
        cur.execute(SETTINGS_SQL, (list(SETTING_NAMES),))
        settings = {k: int(v) for k, v in cur.fetchall() if v not in (None, "")}
        if settings.get("server_version_num", 0) < 140000:
            raise SystemExit("measure needs PostgreSQL 14+ (session counters). Use fanout and little instead.")
        a = _snapshot(cur)
        polls, own, own_ms = [], 0, 0.0
        end = time.monotonic() + interval
        while time.monotonic() < end:
            if poll <= 0:
                time.sleep(max(0.0, end - time.monotonic()))
                break
            cur.execute(POLL_SQL)
            o, hidden, act, srv_ms = cur.fetchone()
            # Server-side time, not client round trip: over a VPN the round trip can be
            # larger than the whole workload being measured.
            own_ms += float(srv_ms)
            own += 1
            polls.append({"open": int(o) + int(hidden), "hidden": int(hidden), "active": int(act)})
            time.sleep(max(0.0, min(poll, end - time.monotonic())))
        own += 1  # snapshot `a` commits after it reads, so `b` counts it
        b = _snapshot(cur)
    r = measure_report(settings, a, b, polls, own_xacts=own, own_active_ms=own_ms,
                       extra_reserved=extra_reserved)
    r.figures[:0] = pfig
    r.findings[:0] = pfind
    return r


def resolve_conninfo(dsn_env: str, env_file: str | None) -> str:
    if env_file:
        v = read_env_file(Path(env_file).expanduser(), dsn_env)
        if v:
            return v
        raise SystemExit(f"{dsn_env} not found in {env_file}")
    return os.environ.get(dsn_env, "")  # empty: libpq falls back to PG* variables


def main(argv: list[str] | None = None) -> int:
    # allow_abbrev=False: otherwise `--dsn postgresql://...` is accepted as `--dsn-env`
    # and a connection string lands on argv, where `ps` shows it to every user.
    p = argparse.ArgumentParser(prog="pg_capacity", description=__doc__.split("\n\n")[0], allow_abbrev=False)
    sub = p.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("fanout", allow_abbrev=False, help="config only: pool slots against max_connections")
    f.add_argument("--max-connections", type=int, required=True)
    f.add_argument("--superuser-reserved", type=int, default=3)
    f.add_argument("--reserved", type=int, default=0, help="reserved_connections (PG 16+)")
    f.add_argument("--extra-reserved", type=int, default=0,
                   help="slots a managed service holds back for itself (see SKILL.md)")
    f.add_argument("--pool", action="append", default=[], metavar="NAME=SIZE[xCOUNT]")
    f.add_argument("--keepalive", metavar="IDLE,INTERVAL,COUNT", help="tcp_keepalives_* (0 = OS default)")

    lp = sub.add_parser("little", allow_abbrev=False, help="any two of L, rate, latency")
    lp.add_argument("--L", type=float, dest="L")
    lp.add_argument("--rate", type=float, help="per second")
    lp.add_argument("--latency-ms", type=float)

    m = sub.add_parser("measure", allow_abbrev=False, help="read-only login: L, rate, W from PG 14+ counters")
    m.add_argument("--dsn-env", default="DATABASE_URL", help="variable holding the connection string")
    m.add_argument("--env-file", help="dotenv-style file to read --dsn-env from")
    m.add_argument("--interval", type=float, default=60.0, help="seconds between the two reads")
    m.add_argument("--extra-reserved", type=int, default=0,
                   help="slots a managed service holds back for itself (see SKILL.md)")
    m.add_argument("--allow-privileged-role", action="store_true",
                   help="run even if the login is more privileged than needed (the session stays read-only)")
    m.add_argument("--poll", type=float, default=2.0,
                   help="seconds between pg_stat_activity polls; 0 = no polls, counters only")

    for sp in (f, lp, m):
        sp.add_argument("--json", action="store_true")
    args = p.parse_args(argv)

    if args.cmd == "fanout":
        ka: tuple[int, int, int] | None = None
        if args.keepalive:
            parts = [int(x) for x in args.keepalive.split(",")]
            if len(parts) != 3:
                p.error("--keepalive needs IDLE,INTERVAL,COUNT")
            ka = (parts[0], parts[1], parts[2])
        rep = fanout_report(args.max_connections, args.superuser_reserved, args.reserved,
                            [parse_pool(s) for s in args.pool], ka, args.extra_reserved)
    elif args.cmd == "little":
        lat = args.latency_ms / 1000 if args.latency_ms is not None else None
        res = little(args.L, args.rate, lat)
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            for k, v in res.items():
                print(f"  {k:<12} {v:.6g}" if isinstance(v, float) else f"  {k:<12} {v}")
        return 0
    else:
        if "://" in args.dsn_env or "@" in args.dsn_env or "=" in args.dsn_env:
            p.error("--dsn-env takes the NAME of a variable, not a connection string")
        rep = run_measure(resolve_conninfo(args.dsn_env, args.env_file), args.interval, args.poll,
                          args.extra_reserved, args.allow_privileged_role)

    print(rep.to_json() if args.json else rep.to_text())
    return 0


if __name__ == "__main__":
    sys.exit(main())
