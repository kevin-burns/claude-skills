# Managed PostgreSQL platforms

What changes for pg-capacity on Amazon RDS and Aurora, Azure Database for PostgreSQL flexible
server, Google AlloyDB and Cloud SQL. The driver does not change: all of them speak the
PostgreSQL protocol, and psycopg connects to each unchanged. What changes is who holds slots,
which settings you can tune, which pooler sits in front, and how to log in.

Read 2026-12-09 from each vendor's documentation. Each fact carries its source. **"Not stated"
means the vendor's docs do not say, not that the answer is no.** Re-check before relying on a
number: managed services change these between versions.

## What to do on every platform

1. **Use a narrow login.** The admin login of every service below is refused by `measure`:
   `rds_superuser`, `azure_pg_admin`, `cloudsqlsuperuser`, `alloydbsuperuser`. Create a
   monitoring role as in SKILL.md and grant it `pg_read_all_stats`. If the platform will not
   let you grant that, run without it: the open count is then labelled `derived`.
2. **Measure each instance on its own.** Read replicas, Aurora readers and AlloyDB read pool
   nodes each have their own `max_connections` and their own counters. A cluster or reader
   endpoint reaches one instance, not all of them.
3. **Connect to the database, not to the pooler,** when you run `measure`. Through RDS Proxy,
   PgBouncer or managed pooling you see the pooler's server connections only. Feed the
   pooler's own statistics to `little` instead.
4. **Generate a fresh token just before the run** if you log in with IAM or Entra: the token
   is the password, and it expires.

## Amazon RDS for PostgreSQL and Aurora PostgreSQL

| Topic | Fact | Source |
|---|---|---|
| Slots AWS holds | `rds.rds_superuser_reserved_connections`, default 2, subtracted from `max_connections`: "100 - 3 - 2 = 95". On Aurora "only available in versions 15 and earlier". | [re:Post](https://repost.aws/knowledge-center/rds-postgresql-error-connection-slots), [Aurora parameters](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/AuroraPostgreSQL.Reference.ParameterGroups.html) |
| | From RDS 17.1, 16.5, 15.9, 14.14, 13.17 and 12.21, `rds.rds_reserved_connections` holds slots for the internal `rds_reserved` role. Default not stated. | [release notes](https://docs.aws.amazon.com/AmazonRDS/latest/PostgreSQLReleaseNotes/postgresql-versions.html) |
| | Aurora: size for your clients "plus at least 3 more connections to support AWS automation". Pass `--extra-reserved 3`. | [Aurora managing](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/AuroraPostgreSQL.Managing.html) |
| `max_connections` | Default `LEAST({DBInstanceClassMemory/9531392}, 5000)` on both. Aurora Serverless v2 holds it constant, based on the maximum ACU. | [RDS limits](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/CHAP_Limits.html), [Serverless v2](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/aurora-serverless-v2.setting-capacity.html) |
| Monitoring role | `rds_superuser` is a member of `pg_monitor` with ADMIN option, and AWS shows `GRANT pg_read_all_stats TO <role>` run as `rds_superuser`. No page names a recommended monitoring role. | [roles](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/Appendix.PostgreSQL.CommonDBATasks.Roles.View.html), [Babelfish](https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/babelfish-postgres-aws-extensions.html) |
| Keepalive | Defaults `tcp_keepalives_idle` 300, `tcp_keepalives_interval` 30, `tcp_keepalives_count` 2, `client_connection_check_interval` 0, all tunable in the parameter group. Static or dynamic: not stated. | [dead connections](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Appendix.PostgreSQL.CommonDBATasks.DeadConnectionHandling.html) |
| Pooler | RDS Proxy reuses a connection after each transaction ("multiplexing"). `SET`, prepared statements, temporary tables, cursors, `LISTEN`, session advisory locks and statements over 16 KB pin the session. | [how it works](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-proxy.howitworks.html), [pinning](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-proxy-pinning.html) |
| Pooler metrics for `little` | `ClientConnections`, `DatabaseConnections`, `DatabaseConnectionsCurrentlyBorrowed`, `DatabaseConnectionsBorrowLatency` (microseconds). The proxy pings idle server connections, so the database reports more idle connections than the proxy does. | [monitoring](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-proxy.monitoring.html), [best practices](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-proxy-best-practices.configuration.html) |
| Instance metric | CloudWatch `DatabaseConnections` counts TCP connections on the port. It leaves out pg_cron workers, RDS's own connections and backends whose client is gone, so it differs from `pg_stat_activity`. | [re:Post](https://repost.aws/knowledge-center/rds-postgresql-error-connection-slots) |
| Login | IAM token "valid for 15 minutes", passed "as the password", over TLS. | [IAM auth](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.IAMDBAuth.Connecting.html) |

**What the tool does:** `measure` reads both `rds.*` reserve settings from `pg_settings` when
they exist and subtracts them. If your login cannot see them, pass the values with
`--extra-reserved`.

## Azure Database for PostgreSQL flexible server

| Topic | Fact | Source |
|---|---|---|
| Slots Azure holds | 15, made of `reserved_connections` (5) and `superuser_reserved_connections` (10): "max_connections - (reserved_connections + superuser_reserved_connections)". "Presently at 15, can change." | [limits](https://learn.microsoft.com/en-us/azure/postgresql/flexible-server/concepts-limits), [parameters](https://learn.microsoft.com/en-us/azure/postgresql/parameters/parameters-connections-authentication-connection-settings) |
| `max_connections` | Set from the compute size at provisioning, static, needs a restart. Azure advises against raising it and recommends PgBouncer in transaction mode. | [limits](https://learn.microsoft.com/en-us/azure/postgresql/flexible-server/concepts-limits) |
| Monitoring role | The admin is a member of `azure_pg_admin`, a "pseudo-superuser". Whether it can grant `pg_read_all_stats` or `pg_monitor`: not stated. Test it on a non-production server. | [access control](https://learn.microsoft.com/en-us/azure/postgresql/security/security-access-control) |
| Keepalive | `tcp_keepalives_idle` default 120 and `tcp_keepalives_count` default 9, dynamic. **`client_connection_check_interval` is read-only at 0**: it cannot be turned on. | [TCP settings](https://learn.microsoft.com/en-us/azure/postgresql/parameters/parameters-connections-authentication-tcp-settings) |
| Idle in transaction | `idle_in_transaction_session_timeout` default 0, dynamic. | [statement behaviour](https://learn.microsoft.com/en-us/azure/postgresql/parameters/parameters-client-connection-defaults-statement-behavior) |
| Pooler | Built-in PgBouncer on port 6432, `pgbouncer.pool_mode` default `transaction`. `SHOW STATS` for users listed in `pgBouncer.stats_users`. Not on the Burstable tier. | [PgBouncer](https://learn.microsoft.com/en-us/azure/postgresql/flexible-server/concepts-pgbouncer) |
| Pooler metrics for `little` | `client_connections_active`, `client_connections_waiting`, `server_connections_active`, `server_connections_idle`; off until `metrics.pgbouncer_diagnostics` is on. | [PgBouncer](https://learn.microsoft.com/en-us/azure/postgresql/flexible-server/concepts-pgbouncer) |
| Instance metrics | `active_connections` ("as seen in `pg_stat_activity`"), `connections_failed`, `max_connections`. | [monitoring](https://learn.microsoft.com/en-us/azure/postgresql/monitor/concepts-monitoring) |
| Login | Entra token as the password. User tokens "valid for up to 1 hour". | [Entra](https://learn.microsoft.com/en-us/azure/postgresql/security/security-entra-concepts) |

**What the tool does:** nothing extra. Azure's reserve is inside the two standard settings,
which `measure` already reads. Do not pass `--extra-reserved` for it.

## Google AlloyDB for PostgreSQL

| Topic | Fact | Source |
|---|---|---|
| Slots Google holds | Not stated. `reserved_connections` (PG 16+) defaults to 0. | [flags](https://cloud.google.com/alloydb/docs/reference/database-flags) |
| `max_connections` | Default 1000, a flag, restart required. Set read pool instances at least as high as the primary. AlloyDB Express fixes it at 200. | [flags](https://cloud.google.com/alloydb/docs/reference/database-flags) |
| Monitoring role | `alloydbsuperuser` holds `pg_monitor`, and Google documents `GRANT pg_monitor TO my_user`. `pg_read_all_stats` by name: not stated. | [users](https://cloud.google.com/alloydb/docs/database-users/overview) |
| Keepalive | Flags with no restart: `tcp_keepalives_count` 5, `tcp_keepalives_idle` 300, `tcp_keepalives_interval` 60. `client_connection_check_interval` is not in the flag list. | [flags](https://cloud.google.com/alloydb/docs/reference/database-flags) |
| Idle in transaction | PG 16+: default 86,400,000 ms (24 hours), no restart. | [flags](https://cloud.google.com/alloydb/docs/reference/database-flags) |
| Pooler | Managed connection pooling on port 6432, `transaction` by default. Breaks `SET/RESET`, `LISTEN`, `PREPARE`, session advisory locks. Not for public IP. | [pooling](https://cloud.google.com/alloydb/docs/configure-managed-connection-pooling) |
| Metrics | `instance/postgres/total_connections`, `instance/postgres/connections_limit` (per node), `instance/postgresql/backends_by_state`, `instance/postgresql/new_connections_count`; pooler `database/conn_pool/client_connections`, `database/conn_pool/client_connections_avg_wait_time`. | [metrics](https://cloud.google.com/monitoring/api/metrics_gcp_a_b) |
| Login | Access token as the password. Lifetime: not stated. The Auth Proxy listens on `localhost`, one instance connection per client connection. | [IAM](https://cloud.google.com/alloydb/docs/connect-iam), [Auth Proxy](https://cloud.google.com/alloydb/docs/auth-proxy/overview) |

## Google Cloud SQL for PostgreSQL

| Topic | Fact | Source |
|---|---|---|
| Slots Google holds | Not stated. Managed Connection Pooling draws its server connections from `max_connections`; Google recommends "reserving at least 15 server connections per CPU" for it. | [pooling](https://cloud.google.com/sql/docs/postgres/managed-connection-pooling) |
| `max_connections` | Default by memory of the largest instance in the chain, from 25 to 1,000. A flag, restart required. Replicas at least as high as the primary. | [flags](https://cloud.google.com/sql/docs/postgres/flags) |
| Monitoring role | `cloudsqlsuperuser` has no `SUPERUSER` attribute but wide rights. Granting `pg_read_all_stats`: not stated. Google advises against granting `cloudsqlsuperuser` to people or service accounts. | [users](https://cloud.google.com/sql/docs/postgres/users), [security](https://cloud.google.com/sql/docs/postgres/security-best-practices) |
| Keepalive and timeouts | `tcp_keepalives_*`, `client_connection_check_interval` and `idle_in_transaction_session_timeout` are flags with no restart. | [flags](https://cloud.google.com/sql/docs/postgres/flags) |
| Pooler | Managed Connection Pooling (Enterprise Plus), port 6432, `transaction` by default. Turning it on restarts the database. | [pooling](https://cloud.google.com/sql/docs/postgres/managed-connection-pooling) |
| Metrics | `database/postgresql/num_backends`, `database/postgresql/num_backends_by_state`, `database/postgresql/new_connection_count`. No `max_connections` metric found. | [metrics](https://cloud.google.com/monitoring/api/metrics_gcp_c) |
| Login | IAM access tokens "valid for only one hour", used as the password. The Auth Proxy listens on `localhost`. | [IAM auth](https://cloud.google.com/sql/docs/postgres/iam-authentication), [Auth Proxy](https://cloud.google.com/sql/docs/postgres/sql-proxy) |

**What the tool does on Google:** nothing automatic. If Managed Connection Pooling is on,
its server connections are ordinary backends and appear in the open count. Size them with
`fanout` as a pool.

## Not confirmed anywhere

- Whether `pg_read_all_stats` can be granted by the admin on Azure and Cloud SQL. Test on a
  non-production server before you rely on it.
- The default of `rds.rds_reserved_connections`.
- Whether the `rds.*` settings are visible to a non-admin login in `pg_settings`.
- That Aurora and AlloyDB keep `pg_stat_database` per instance. The evidence is indirect.
- Google-held connection slots on either Google product.
