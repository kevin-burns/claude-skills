"""Offline tests for pg_capacity: the arithmetic only. No database, no psycopg."""

from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("pg_capacity", HERE.parent / "pg_capacity.py")
assert _spec and _spec.loader
pc = importlib.util.module_from_spec(_spec)
sys.modules["pg_capacity"] = pc
_spec.loader.exec_module(pc)

SETTINGS = {"max_connections": 20, "superuser_reserved_connections": 3, "reserved_connections": 0,
            "tcp_keepalives_idle": 60, "tcp_keepalives_interval": 10, "tcp_keepalives_count": 6,
            "idle_in_transaction_session_timeout": 60000}


def snap(t, xacts, active_ms, sessions=100, session_ms=10_000_000.0, iit_ms=0.0, abandoned=0):
    return {"t": t, "xacts": xacts, "active_ms": active_ms, "session_ms": session_ms, "iit_ms": iit_ms,
            "sessions": sessions, "abandoned": abandoned, "fatal": 0, "killed": 0}


def fig(rep, name):
    return next(f for f in rep.figures if f.name == name)


def levels(rep):
    return [f.level for f in rep.findings]


# ---- the module must import without the driver (CI installs only pytest)
def test_imports_without_psycopg():
    src = (HERE.parent / "pg_capacity.py").read_text()
    top = src.split("# --------------------------------------------------------------------------- I/O")[0]
    assert "import psycopg" not in top


# ---- Little's Law: the three forms, and the article's worked numbers
def test_little_solves_L():
    assert little_L(3000, 0.212) == pytest.approx(636)


def little_L(rate, w):
    return pc.little(rate=rate, latency_s=w)["L"]


def test_little_solves_rate():
    assert pc.little(L=20, latency_s=0.000093)["rate"] == pytest.approx(215_054, rel=1e-3)


def test_little_solves_latency():
    assert pc.little(L=50, rate=150)["latency_s"] == pytest.approx(1 / 3)


def test_little_consistency_ratio():
    assert pc.little(L=20, rate=215_538, latency_s=0.000093)["ratio"] == pytest.approx(1.0, abs=0.01)


def test_little_needs_two():
    with pytest.raises(ValueError):
        pc.little(L=5)


def test_little_zero_rate_is_infinite_latency():
    assert math.isinf(pc.little(L=5, rate=0)["latency_s"])


# ---- slots and keepalive
def test_usable_slots_subtracts_both_reserves():
    assert pc.usable_slots(20, 3) == 17
    assert pc.usable_slots(100, 3, 10) == 87
    assert pc.usable_slots(2, 3) == 0


def test_keepalive_window_configured():
    assert pc.keepalive_window(60, 10, 6) == (120, "config")


def test_keepalive_zero_means_os_default_and_is_labelled_assumed():
    assert pc.keepalive_window(0, 0, 0) == (7200 + 75 * 9, "assumed")


def test_keepalive_partial_zero_fills_only_that_field():
    window, basis = pc.keepalive_window(60, 0, 6)
    assert window == 60 + 75 * 6 and basis == "assumed"


# ---- pool specs and fan-out
@pytest.mark.parametrize("spec,want", [("serve=5x3", ("serve", 5, 3)), ("omcli=1", ("omcli", 1, 1)),
                                       ("a=2X4", ("a", 2, 4))])
def test_parse_pool(spec, want):
    assert pc.parse_pool(spec) == want


@pytest.mark.parametrize("spec", ["serve", "=5", "x=5x0", "x=-1"])
def test_parse_pool_rejects(spec):
    with pytest.raises(ValueError):
        pc.parse_pool(spec)


def test_fanout_over_capacity_is_high():
    rep = pc.fanout_report(20, 3, 0, [("serve", 5, 3), ("omcli", 1, 9)], None)
    assert fig(rep, "worst-case demand").value == 24
    assert "high" in levels(rep)


def test_fanout_within_capacity_has_no_high():
    rep = pc.fanout_report(20, 3, 0, [("serve", 2, 3)], None)
    assert "high" not in levels(rep)


def test_fanout_flags_long_keepalive():
    rep = pc.fanout_report(20, 3, 0, [], (0, 0, 0))
    assert fig(rep, "dead-client window").basis == "assumed"
    assert any("tcp_keepalives" in f.text for f in rep.findings)


# ---- measure: two snapshots -> figures
def test_measure_basic_figures():
    a, b = snap(0, 1000, 0.0), snap(50, 1150, 300.0)
    rep = pc.measure_report(SETTINGS, a, b, [])
    assert fig(rep, "rate (transactions)").value == pytest.approx(3.0)
    assert fig(rep, "L busy backends").value == pytest.approx(0.006)
    assert fig(rep, "W per transaction").value == pytest.approx(2.0)
    assert fig(rep, "usable slots").value == 17


def test_measure_subtracts_own_probe_traffic():
    # Discrimination: without the subtraction the probe's 25 polls read as 0.5/s of load.
    a, b = snap(0, 1000, 0.0), snap(50, 1025, 5.0)
    with_sub = pc.measure_report(SETTINGS, a, b, [], own_xacts=25, own_active_ms=5.0)
    without = pc.measure_report(SETTINGS, a, b, [])
    assert fig(with_sub, "rate (transactions)").value == 0
    assert fig(without, "rate (transactions)").value == pytest.approx(0.5)


def test_measure_never_negative_after_subtraction():
    rep = pc.measure_report(SETTINGS, snap(0, 10, 1.0), snap(10, 11, 1.5), [], own_xacts=5, own_active_ms=9.0)
    assert fig(rep, "rate (transactions)").value == 0
    assert fig(rep, "L busy backends").value == 0


def test_measure_rejects_backwards_window():
    with pytest.raises(ValueError):
        pc.measure_report(SETTINGS, snap(10, 0, 0.0), snap(10, 0, 0.0), [])


def test_measure_fanout_finding_when_open_far_exceeds_busy():
    polls = [{"open": 10, "active": 0}] * 5
    rep = pc.measure_report(SETTINGS, snap(0, 0, 0.0), snap(50, 25, 50.0), polls)
    assert any("not by load" in f.text for f in rep.findings)


def test_measure_high_when_peak_near_usable():
    polls = [{"open": 15, "active": 1}]
    rep = pc.measure_report(SETTINGS, snap(0, 0, 0.0), snap(10, 10, 10.0), polls)
    assert "high" in levels(rep)


def test_measure_abandoned_with_long_keepalive_warns():
    s = dict(SETTINGS, tcp_keepalives_idle=0, tcp_keepalives_interval=0, tcp_keepalives_count=0)
    rep = pc.measure_report(s, snap(0, 0, 0.0), snap(10, 1, 1.0, sessions=100, abandoned=15), [])
    assert any("abandoned" in f.text and f.level == "warn" for f in rep.findings)


def test_measure_abandoned_with_short_keepalive_is_quiet():
    rep = pc.measure_report(SETTINGS, snap(0, 0, 0.0), snap(10, 1, 1.0, sessions=100, abandoned=15), [])
    assert not any("abandoned" in f.text for f in rep.findings)


def test_measure_idle_in_tx_timeout_off_warns_only_with_history():
    s = dict(SETTINGS, idle_in_transaction_session_timeout=0)
    quiet = pc.measure_report(s, snap(0, 0, 0.0), snap(10, 1, 1.0), [])
    loud = pc.measure_report(s, snap(0, 0, 0.0), snap(10, 1, 1.0, iit_ms=500.0), [])
    assert [f.level for f in quiet.findings if "idle_in" in f.text] == ["info"]
    assert [f.level for f in loud.findings if "idle_in" in f.text] == ["warn"]


def test_every_figure_has_a_known_basis():
    rep = pc.measure_report(SETTINGS, snap(0, 0, 0.0), snap(10, 5, 5.0), [{"open": 3, "active": 0}])
    assert {f.basis for f in rep.figures} <= {"config", "observed", "derived", "assumed"}


# ---- connection string handling
def test_read_env_file_handles_export_and_quotes(tmp_path):
    p = tmp_path / "config.env"
    p.write_text("# c\nexport DATABASE_URL='postgresql://u:p@h/db'\nOTHER=1\n")
    assert pc.read_env_file(p, "DATABASE_URL") == "postgresql://u:p@h/db"
    assert pc.read_env_file(p, "MISSING") is None


def test_read_env_file_last_assignment_wins(tmp_path):
    p = tmp_path / "config.env"
    p.write_text('DATABASE_URL="first"\nDATABASE_URL="second"\n')
    assert pc.read_env_file(p, "DATABASE_URL") == "second"


def test_no_dsn_flag_on_the_command_line():
    # A connection string on argv is visible to every user through `ps`.
    with pytest.raises(SystemExit):
        pc.main(["measure", "--dsn", "postgresql://u:p@h/db"])


def test_dsn_env_refuses_a_connection_string():
    with pytest.raises(SystemExit):
        pc.main(["measure", "--dsn-env", "postgresql://u:p@h/db"])


def test_cli_fanout_json(capsys):
    assert pc.main(["fanout", "--max-connections", "20", "--pool", "serve=5x3", "--json"]) == 0
    assert '"worst-case demand"' in capsys.readouterr().out


def test_cli_little_text(capsys):
    assert pc.main(["little", "--rate", "3000", "--latency-ms", "212"]) == 0
    assert "636" in capsys.readouterr().out


# ---- least privilege
NARROW = {"rolsuper": False, "rolcreaterole": False, "rolbypassrls": False, "rolreplication": False,
          "rolcreatedb": False, "memberships": [], "read_all_stats": True, "read_only": "on"}


def test_narrow_login_is_accepted():
    ok, findings, _ = pc.assess_privileges(NARROW)
    assert ok and not [f for f in findings if f.level == "high"]


@pytest.mark.parametrize("change", [{"rolsuper": True}, {"rolcreaterole": True}, {"rolbypassrls": True},
                                    {"rolreplication": True}, {"memberships": ["rds_superuser"]},
                                    {"memberships": ["azure_pg_admin"]}, {"memberships": ["cloudsqlsuperuser"]},
                                    {"memberships": ["alloydbsuperuser"]}, {"memberships": ["pg_write_all_data"]}])
def test_privileged_login_is_refused(change):
    ok, findings, _ = pc.assess_privileges(dict(NARROW, **change))
    assert not ok and any(f.level == "high" for f in findings)


def test_session_that_is_not_read_only_is_refused():
    ok, findings, _ = pc.assess_privileges(dict(NARROW, read_only="off"))
    assert not ok and any("not read-only" in f.text for f in findings)


def test_without_read_all_stats_the_gap_is_stated():
    _, _, figures = pc.assess_privileges(dict(NARROW, read_all_stats=False))
    row = next(f for f in figures if f.name == "can see other roles' sessions")
    assert row.value == "no" and "pg_read_all_stats" in row.note


def test_every_statement_is_a_select():
    # The probe must never write, lock or change anything. Every SQL it runs is one of these.
    for sql in pc.ALL_SQL:
        body = sql.strip().lower()
        assert body.startswith("select"), sql
        for word in ("insert ", "update ", "delete ", "alter ", "create ", "drop ", "grant ",
                     "truncate ", "vacuum", "lock ", "set ", "pg_terminate", "pg_cancel", "pg_reload"):
            assert word not in body, (word, sql)


def test_no_other_execute_call_bypasses_the_constants():
    src = (HERE.parent / "pg_capacity.py").read_text()
    calls = [line.strip() for line in src.splitlines() if "cur.execute(" in line]
    assert calls and all(c.startswith(("cur.execute(COUNTERS_SQL", "cur.execute(POLL_SQL",
                                       "cur.execute(SETTINGS_SQL", "cur.execute(PRIVILEGES_SQL"))
                         for c in calls), calls


def test_session_options_pin_read_only_and_timeouts():
    for opt in ("default_transaction_read_only=on", "statement_timeout=", "lock_timeout="):
        assert opt in pc.SESSION_OPTIONS


# ---- reserved slots and hidden rows
def test_extra_reserved_reduces_usable_slots():
    # Discrimination: 90 slots demanded fit in 97 usable, but not once 10 are held back.
    held = pc.fanout_report(100, 3, 0, [("web", 10, 9)], None, extra_reserved=10)
    assert fig(held, "usable slots").value == 87 and "high" in levels(held)
    assert pc.fanout_report(100, 3, 0, [("web", 10, 9)], None).findings == []


def test_measure_extra_reserved():
    rep = pc.measure_report(SETTINGS, snap(0, 0, 0.0), snap(10, 1, 1.0), [], extra_reserved=2)
    assert fig(rep, "usable slots").value == 15


def test_hidden_rows_downgrade_open_count_to_derived():
    polls = [{"open": 6, "hidden": 4, "active": 0}]
    rep = pc.measure_report(SETTINGS, snap(0, 0, 0.0), snap(10, 1, 1.0), polls)
    row = fig(rep, "open connections mean")
    assert row.basis == "derived" and "other roles" in row.note


def test_rds_reserve_settings_are_subtracted():
    # AWS: usable = max_connections - superuser_reserved - rds.rds_superuser_reserved (100-3-2 = 95)
    s = dict(SETTINGS, max_connections=100, **{"rds.rds_superuser_reserved_connections": 2})
    rep = pc.measure_report(s, snap(0, 0, 0.0), snap(10, 1, 1.0), [])
    assert fig(rep, "usable slots").value == 95 and "rds" in fig(rep, "usable slots").note


def test_hidden_filter_requires_a_database():
    assert "datid is not null" in pc.POLL_SQL


# ---- the "W is high" diagnostics in SKILL.md stay read-only
def test_w_diagnostics_are_read_only_selects():
    import re

    text = (HERE.parent / "SKILL.md").read_text()
    section = text.split("## When W is high, the cause is usually elsewhere")[1].split("\n## ")[0]
    blocks = re.findall(r"```sql\n(.*?)```", section, re.S)
    assert blocks, "the diagnostics section lost its SQL"
    body = "\n".join(line for line in "\n".join(blocks).splitlines() if not line.strip().startswith("--"))
    statements = [s.strip() for s in body.split(";") if s.strip()]
    assert len(statements) == 5
    for stmt in statements:
        assert stmt.upper().startswith("SELECT"), stmt
        writes = r"\b(INSERT|UPDATE|DELETE|ALTER|DROP|CREATE|GRANT|SET|VACUUM|TRUNCATE)\b"
        assert not re.search(writes, stmt, re.I), stmt
