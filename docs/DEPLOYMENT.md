# PulseMex deployment, scaling and migration guide

## 1. Topologies
| | LAN / single node | Cloud / multi-instance |
|---|---|---|
| `DEPLOYMENT_MODE` | `lan` | `cloud` |
| Database | SQLite file (`DB_PATH`) | PostgreSQL (`DATABASE_URL`, pooled) |
| Lockouts / rate limits | database table (shared by workers) | Redis (`REDIS_URL`), DB fallback if Redis is down |
| Attachments / backups | local disk | S3-compatible bucket |
| Replicas / workers | 1-N workers | any number of containers x workers behind a load balancer |
| Compose file | `docker-compose.yml` | `docker-compose.cloud.yml` + `deploy/nginx.conf` |

What makes replicas safe: JWT sessions (no server session), shared lockout/rate-limit counters, ledger appends and patient numbering serialised by a row lock on the tenant (`SELECT ... FOR UPDATE`), stock dispensing locks the stock rows in sorted order (no oversell, no deadlock), schema migration under a PostgreSQL advisory lock, files in object storage.

Connection budget: `replicas x WEB_CONCURRENCY x DB_POOL_MAX` must stay below PostgreSQL `max_connections` (default 100). The API caps its request threads to `DB_POOL_MAX` per worker. Beyond ~100 connections put PgBouncer (transaction mode) in front.

## 2. Configuration reference (environment variables)
See `.env.example` (annotated). With `APP_ENV=production` the app refuses to start and lists **every** problem if:
`JWT_SECRET` is short/default/low-entropy; `CORS_ORIGINS` is `*`, empty, has wildcards (or is `http://` in cloud mode);
`LICENSE_REQUIRED=true` without a valid `LICENSE_PUBLIC_KEY` (or `LICENSE_REQUIRED=false` without `ALLOW_UNLICENSED_PRODUCTION=true`);
and, in cloud mode: `DATABASE_URL` is not PostgreSQL or lacks `sslmode=` (unless `DB_ALLOW_INSECURE_TRANSPORT=true`), `PII_ENCRYPTION_KEYS` is empty, `OBJECT_STORE` is not `s3`, or `STATE_BACKEND=memory`.

## 3. Migrations: exact commands
Schema changes are versioned (`app/migrations.py`, table `schema_migrations`); every command is safe to repeat. Version 1 = multi-tenant baseline, version 3 = Excel live-link keys, version 2 = the `diagnosis` column on patients (existing records keep their audit digests; the field only enters the digest once it has a value).

**A. Brand-new cloud install**
```bash
export DATABASE_URL='postgresql://user:pass@host:5432/pulsemex?sslmode=require'
python -m app.cli migrate                      # creates schema (JSONB / UUID / TIMESTAMPTZ)
python -m app.cli create-tenant --id city-care --name "City Care Hospital"   # prints 6 temporary passwords ONCE
python -m app.cli migrate --status
```
In containers run `migrate` as a one-shot deploy step and set `AUTO_MIGRATE=false` on the app (the compose file and `render.yaml` already do); replicas then refuse to start if the schema is behind.

**B. Upgrade an existing single-node SQLite install in place** (everything becomes tenant `default`; ids, passwords, licence, ledger chain and record digests are preserved)
```bash
docker compose stop pulsemex                         # or stop uvicorn
cp /data/pulsemex.db /data/pulsemex.db.bak-$(date +%F)   # ALWAYS back up first
python -m app.cli migrate                            # prints "[migrate] upgrading single-node SQLite database ..."
python -m app.cli migrate --status                   # {'applied': [1, 2, 3], 'latest': 3, 'pending': []}
# start the new version; GET /api/health should show ledger=true
```
Rollback = stop, restore the `.bak` file, start the OLD release.

**C. Move a LAN SQLite install to PostgreSQL** (source file is only read; a temporary copy is upgraded)
```bash
export DATABASE_URL='postgresql://...'               # EMPTY target database
python -m app.cli copy-data --from /data/pulsemex.db
# prints rows copied per table, "ledger valid = True" per tenant, and how many record digests were re-baselined
```
PostgreSQL's JSONB re-serialises JSON text, so a record's digest can differ from the one in the old ledger; `copy-data` appends a ledger entry "Record re-baselined after database migration" for each such record instead of rewriting history. Old and new ledger entries both stay in the chain.

## 4. Tests: exact commands
```bash
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v            # SQLite-based: core, scaling, tenancy, encryption, storage, config, migrations
# PostgreSQL integration (needs an EMPTY throw-away database):
docker run -d --name pgtest -e POSTGRES_PASSWORD=pw -e POSTGRES_DB=pm_test -p 5433:5432 postgres:16
TEST_DATABASE_URL=postgresql://postgres:pw@localhost:5433/pm_test python -m unittest tests.test_postgres -v
```
`tests/test_core.py` is unchanged from the previous release and must keep passing. `tests/test_api.py` (HTTP layer) runs automatically once `fastapi` and `httpx` are installed. Tests that need an unavailable library are skipped, not faked.

## 5. Multi-tenant operations
Set `MULTI_TENANT=true`. A login names its hospital in the body (`{"tenant": "city-care", ...}`) or the `X-Tenant-ID` header; the tenant is then fixed inside the signed token. With `MULTI_TENANT=false` everything lives in tenant `default`.
```bash
python -m app.cli create-tenant --id metro-hospital --name "Metro Hospital"
python -m app.cli list-tenants
python -m app.cli set-tenant-status --id metro-hospital --status suspended   # blocks all logins AND existing tokens
python -m app.cli set-tenant-status --id metro-hospital --status active
```
Note: the app always keeps a tenant named `default` (it is what single-hospital installs and old data use). On a pure multi-tenant cloud deployment it is unused; suspend it with `set-tenant-status --id default --status suspended` and ignore the temporary passwords printed for it on first start.

Each tenant has its own users, patients, stock, licence, numbering (PATIENT-101...) and an independent ledger chain.

## 6. Licensing: issue, bind, revoke
```bash
python tools/issue_license.py keygen                       # once; keep vendor_private.key secret + backed up
python tools/issue_license.py issue --hospital "City Care" --plan standard --months 12 --tenant city-care
python tools/issue_license.py revoke --id <licence-id-printed-on-stderr>      # cumulative signed list
```
`--tenant` binds a licence to one hospital. Old licences (no `tenant`/`id`) still work. States: `active` -> `grace` -> `expired`, and `revoked` (immediate, no grace). Clock rollback is detected per tenant.
Deliver a revocation list offline (`POST /api/license/revocations` as HOD) or host it and set `LICENSE_REVOCATION_URL`, then run `python -m app.cli refresh-revocations` from cron (offline = harmless no-op). Only a higher `seq` replaces the stored list.

## 7. PII/PHI encryption
```bash
python -m app.cli gen-key                          # put in PII_ENCRYPTION_KEYS (comma list, newest first)
python -m app.cli encrypt-pii                      # backfill existing rows + attachments (live system keeps working)
# rotation: PII_ENCRYPTION_KEYS="NEWKEY,OLDKEY"  ->  python -m app.cli rotate-pii-key  ->  later drop OLDKEY
```
Name/phone are encrypted; `ENCRYPT_PHI=true` also covers symptoms, notes, advice and report text. Ledger hashes and record digests use plaintext, so rotation never breaks integrity checks. **Losing every key = losing the data**: store keys in a secrets manager and back them up separately from database backups. Name search decrypts in the application (fine for hospital-sized tenants).

## 7b. Backups and restore
```bash
python -m app.cli backup --keep 14        # SQLite online snapshot (.sqlite.gz) or pg_dump (.pgdump) -> object store
# restore SQLite : gunzip -c backups/pulsemex-<ts>.sqlite.gz > /data/pulsemex.db
# restore Postgres: pg_restore --clean --if-exists --no-owner -d "$DATABASE_URL" pulsemex-<ts>.pgdump
```
Run it from cron / a scheduled job. Enable bucket versioning for attachments (the MinIO init in the compose file does). Test a restore regularly.

## 7c. Excel exports and live links
* Needs `openpyxl` (pure Python; in `requirements.txt`). Set `EXPORT_UTC_OFFSET_MINUTES` (330 for India) so Excel times are local.
* **Live links** work with any number of replicas (keys live in the database). Only a SHA-256 of each key is stored; a key is read-only, limited to one dataset, expires, and is checked against the owner's *current* role and account status on every request. Repeated bad keys from one address are throttled (20/min). Put the server behind HTTPS if the link will be used off the LAN: the key travels in a header.
* **`AUTO_EXPORT_DIR`** writes plain files to disk: names are masked unless `AUTO_EXPORT_FULL_PII=true`, and the combination `AUTO_EXPORT_FULL_PII=true` + `PII_ENCRYPTION_KEYS` is refused at startup because it would defeat the encryption. Single node only (use live links in the cloud). Run one worker.

## 8. Health probes
`GET /api/health/live` (process up, no dependencies) for liveness; `GET /api/health` for readiness/monitoring: database ping, ledger tail verification for each tenant, Redis/DB counters, object store. It returns 503 only when the database is unreachable; a failing ledger or auxiliary store returns 200 with `"status": "degraded"` so one tampered record cannot pull every replica out of the load balancer. Alert on `status != ok`.

## 9. Known limits
* PostgreSQL, Redis, S3 and HTTP code paths were written against the real library APIs but could not be executed in the build sandbox (no network): run `tests/test_postgres.py` and `tests/test_api.py` in CI before the first production rollout.
* Field encryption protects against database/backup/disk leaks, not against a compromised application server.
* The audit ledger is tamper-evident, not tamper-proof: someone with full database write access could rewrite a whole chain; keep off-site backups.
* The licence check stops casual misuse; someone with source access could patch it out. The contract is the real protection.
* `GET /api/patients` now pages (default 200, max 1000 per call; use `limit`/`offset`). CSV exports are not paged.
