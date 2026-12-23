# 0005. Lakekeeper REST catalog with remote signing on RustFS

- **Status:** Accepted
- **Date:** 2026-12-23
- **Phase:** 2

## Context
Iceberg needs a catalog that atomically points each table name at its current metadata file.
Both Spark (writes) and the Maintenance Copilot (PyIceberg, reads) must use it, locally and
later on Kubernetes. Clients also need some way to access object storage.

## Options considered (catalog)
1. **Iceberg JDBC catalog** (tables in Postgres) - no extra service, but every client needs
   direct DB *and* S3 credentials; no access control; no management API.
2. **Hive Metastore** - heavy (JVM + Thrift), legacy.
3. **Apache Polaris** - REST, strong governance; JVM service, heavier for a laptop.
4. **Lakekeeper** - REST, Rust (≈tens of MB RAM), Postgres-backed, management API + UI,
   remote signing, Helm chart for Kubernetes.
5. **RustFS built-in S3 Tables** - still "preview" in RustFS 1.0.x.

## Options considered (how Spark reaches storage)
| Mode | Spark holds | Works with RustFS? |
|---|---|---|
| Vended credentials (STS) | short-lived per-table credentials | RustFS STS unverified |
| **Remote signing** | nothing; Lakekeeper signs each S3 request | **verified** |
| Client-managed | static root S3 keys | works, but every engine holds root keys |

## Decision
- **Lakekeeper v0.15.3** as the Iceberg REST catalog (catalog `lakehouse`, warehouse
  `lakehouse`, bucket `s3://lakehouse/warehouse/`).
- Warehouse storage profile: `flavor: s3-compat`, `path-style-access: true`,
  `sts-enabled: false`, `remote-signing-enabled: true`.
- Spark requests remote signing explicitly
  (`header.X-Iceberg-Access-Delegation=remote-signing`) and **holds no storage credentials**.
- `rest-catalog-purge=true` (Iceberg ≥ 1.12): `DROP TABLE … PURGE` is executed by the
  catalog. Without it Spark drops the table and then deletes files itself, and the signer
  refuses because the table no longer exists. Observed in the spike, then confirmed by the
  Lakekeeper docs.
- Bootstrap (bucket, catalog bootstrap, warehouse) is an idempotent script run by Compose.

## Consequences
- Only Lakekeeper holds the RustFS credentials (encrypted in its DB with
  `LAKEKEEPER_ENCRYPTION_KEY`). Losing that key makes stored storage credentials unreadable.
- Lakekeeper's docs warn remote signing is only tamper-proof on stores that verify every
  signed request part; RustFS behaviour is unverified. Acceptable for a single-tenant local
  lab; revisit (STS or per-engine keys) before any multi-tenant use.
- The Maintenance Copilot (Phase 9) must use the REST catalog via PyIceberg and must
  account for catalog-side deletion: file removal is the catalog's job, not the client's.
- Lakekeeper runs `allow-all` authorization locally. Authentication (OIDC) is a Kubernetes-
  phase concern.
- Generated maintenance SQL must use fully qualified names (`lakehouse.ns.table`); a short
  `ns.table` makes Spark first try `ns` as a catalog (CatalogNotFoundException in logs).
