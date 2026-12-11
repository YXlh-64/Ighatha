# Deploying Ighatha with PostgreSQL

FastAPI serves the web application and the Android HTTPS gateway. Only the backend connects to PostgreSQL. The existing session cookie, Argon2id hashes, CSRF tokens and mesh trust directory are part of the application. Keep the signing, decryption and session secrets in the backend secret store. Retain the same mesh credentials across a database move so queued requests and replies remain usable.

## Connections and privileges

Use a direct database connection for the migration job, or the Supavisor **session** pooler when the host needs IPv4. This application uses a session-level advisory lock during startup migration. Psycopg can prepare statements automatically. Use direct or session-mode connections for this release. The local rehearsal exercises direct PostgreSQL. Hosted session-pooler behavior still needs a staging test. [Supabase connection modes](https://supabase.com/docs/guides/database/connecting-to-postgres)

Set `APP_MODE=staging` or `production`, `SECURE_COOKIES=true` and a randomly generated `SESSION_SECRET` of at least 32 characters. Supply `DATABASE_URL` to the API and `MIGRATION_DATABASE_URL` to the migration job. The SQLAlchemy scheme is `postgresql+psycopg`. Set `sslmode=verify-full` and install the provider CA using `sslrootcert` or `PGSSLROOTCERT`. Run the API with `MIGRATE_ON_START=false` after the migration job succeeds. For the locally bundled frontend, the API path is `/api/v1` on the same HTTPS origin. Terminate TLS at the backend or reverse proxy. Android uses its configured HTTPS origin. Keep the default same-origin deployment unless the frontend actually needs additional origins. The template documents exact allowed origins and the demo, runtime and migration settings. [Environment template](../track-a-web/.env.example)

Use a dedicated project and a migration login that owns the application objects in `public`. The release uses standard UUID, JSONB, timestamp with time zone, identity columns, views, foreign keys and row locks. The initial schema generates UUIDs in application code. The migration history does not require a custom extension, superuser, disabled triggers or ownership of provider schemas. Give the API login schema usage, table SELECT/INSERT/UPDATE/DELETE and sequence USAGE/SELECT on the application objects only. Grant SELECT on the Alembic version and the assessed-need view. Grant DDL only to the migration login. In shared schemas, enumerate application objects from the archive manifest or ORM metadata instead of granting on every table in the schema.

Before creating or restoring objects on Supabase, disable the Data API for the dedicated project or remove `public` from its exposed schemas. Review default privileges for the migration role, including inherited grants to `anon` and `authenticated`. Verify from the project settings and with anonymous and authenticated staging clients that the application tables are inaccessible. The API enforces association, case and warehouse permissions separately. [Supabase Data API security](https://supabase.com/docs/guides/api/securing-your-api)

## Rehearsal and final cutover

1. Inspect the source and destination using `SHOW server_version`, `SELECT extname FROM pg_extension` and `pg_dump --version`. Choose a dump client compatible with the source and target. A successful PostgreSQL 18 rehearsal does not establish compatibility with an older hosted major version. Rehearse with the actual staging major before cutover.
2. Configure private libpq services called `source` and `destination` using `PGSERVICEFILE`. Put host, database, login, port, TLS mode and CA path in each section of that file. Supply passwords using a mode-0600 `PGPASSFILE` or a secret manager. Use a clean target with no application relations and confirm default privileges. The source remains authoritative.
3. Pause API writes and gateway synchronization during the final copy. Offline devices can retain their queues. Include job workers and administrative sessions in the pause. Keep the source backup and the backend secrets separately protected.
4. From `track-a-web/backend`, run the commands below with the backend environment. Choose a new archive path on encrypted storage. Backup writes only application tables, the assessed-need view, Alembic version and application-owned outbox sequence. A single exported PostgreSQL snapshot covers the rows and verification manifest. Unrelated tables and provider schemas stay outside the archive.

```sh
../.venv/bin/python -m app.database_archive backup --service source --directory /secure/backup/ighatha-cutover
../.venv/bin/python -m app.database_archive restore --service destination --directory /secure/backup/ighatha-cutover
```

5. Restore creates the source schema and data in one PostgreSQL transaction. The tool refuses a target with pre-existing application objects. It compares every selected relation, row count, sorted row-content fingerprint, and the outbox sequence value and called flag. Restoring constraints validates foreign keys and uniqueness. Verify the archive's origin and protect it as sensitive data.
6. Configure the migration connection to the destination. For an existing source revision, apply the remaining Alembic revisions once. Fresh empty installations can run the same upgrade directly without restoring an archive.

```sh
../.venv/bin/alembic upgrade head
../.venv/bin/alembic current
```

7. Verify the runtime grants, check `/api/v1/health/ready`, sign in using a **staging** account and exercise scope rejection, a partial donation, a warehouse dispatch, a confirmed delivery and an encrypted mobile round trip. Check that allocated quantities, net delivery history, signed packet bytes and receipt bytes match the paused source. Verify the next outbox sequence is greater than the greatest committed sequence. Use a synthetic staging copy for write tests. The pytest harness recreates its disposable test database and must be run through the isolated test runner.
8. Point the backend at the validated destination and resume gateway polling and API writes. Keep a read-only source and archive for recovery. Before destination writes begin, rollback consists of restoring the source connection and resuming writes there. After destination writes, pause again, archive the destination, reconcile newer events and ledger postings, and validate balances before reopening either side.

## Executed evidence

The disposable PostgreSQL integration test creates records through FastAPI, archives only the application relations, restores into another database, compares contents, upgrades to head and signs in against the restored database. It also verifies a second restore is refused and an unrelated source table is excluded. An independent historical-upgrade test starts at revision 0001 with a populated household. [Populated rehearsal](../track-a-web/backend/tests/test_database_archive.py) · [Historical upgrade](../track-a-web/backend/tests/test_backup.py)

Actual Supabase deployment, hosted TLS and pooler connectivity, hosted Data API permissions and hosted mobile synchronization are **NOT VERIFIED**. No hosted credentials or staging authorization were supplied.

The Kotlin-backed rehearsal also resent the original encrypted SOS after restore and retrieved the signed return page from the migrated API. Both matched their pre-migration bytes, and the independent Kotlin client verified the restored status. The local project demo was backed up at revision 0010 and upgraded in place to 0017 on PostgreSQL 18.7. The private archive lives under the gitignored `track-a-web/.local-demo/before-contributions-0010/`. It contains application data and password hashes and must be handled as a database backup. [Rehearsal assertions](../track-a-web/backend/tests/test_database_archive.py)
