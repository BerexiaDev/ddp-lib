# Changelog

## 0.3.4 - unreleased

List filter fixes (KAN-41). No new dependencies.

- `build_filters` keeps every filter: two filters on one field (a date range) are
  combined, where the second one used to replace the first.
- "Contains" looks for the text as typed. It used to be read as a regular
  expression, so `a(b` failed and `.` matched anything.
- "In" on text matches any of the given values, whole and whatever the case. A
  single text used to be split into letters.
- An unknown operator, a field name with `$` or a value of the wrong kind raises
  `InvalidFilterError` (a `ValueError`), for the caller to answer 400.
- Malformed JSON, blank text and empty items in a list are invalid. Audit
  searches return HTTP 400 with an error message for invalid filters. Backup
  comparisons require a boolean value.

## 0.3.3 - 2026-12-22

Audit trail fixes. No new dependencies.

- Security: secrets (passwords, tokens, keys) are masked before an audit entry is
  stored, and when older entries are read. A password change used to store the old
  and the new password in clear text.
- Security: `POST /audit-trails/search` now requires a token with a role allowed to
  read `AUDIT_LOG` (ADMIN). It used to answer anonymous requests.
- Authenticating a request no longer sets `g.table_name` to `users`. Routes that did
  not set it, including reads sent as POST, were logged as an update of a user. They
  are no longer logged; a route that must be audited sets `g.table_name` itself.
- The actor is the user authenticated for the request, so an entry keeps it when the
  request revokes its own token. A missing `Authorization` header no longer raises.

## 0.3.2 - 2026-12-09

Upgrades from installs older than KAN-20. No new dependencies.

- The I06 inventory can now adopt legacy source indexes. Before KAN-20 the sync
  created source indexes without a DDP ownership stamp, so the first full sync
  after an upgrade failed with "Unmanaged index requires explicit adoption".
  Prepare approves an index (`selected_source_adoption`) only when it is valid
  and ready, has no stamp, has one owner, and has exactly the name and
  definition the reference's source policy binds. Apply records it in
  `references.source_index_adoptions`, still with no DDL.
- `source_entries` marks such a recorded, still-identical index for adoption;
  the next reconcile or full reload checks the definition again and stamps it.
  Without a record, behaviour is unchanged.
- `ImportResult` reports `adopted`. `source_index_adoptions` is protected from
  API edits.

## 0.3.1 - 2026-12-07

Fixes from the KAN-20 end-to-end tests. No new dependencies.

- Validate an index definition before saving any intent: an unknown column or
  other invalid definition raises `ValueError("Invalid index definition: ...")`
  and leaves nothing behind.
- Withdraw a create that fails permanently while building (SQLSTATE classes 22,
  23 and 42, e.g. `UNIQUE` on duplicate values): the intent becomes a deletion,
  no invalid index is left, and the dataset is no longer stuck in repair.
- Clear the `index_reload` snapshot once a reconcile is verified, and let the
  inventory import accept datasets whose finished reload was left by 0.3.0.
- Deleting an imported index that was never stamped as owned now releases it:
  the physical index stays, unmanaged, and later reconciles ignore it.
- Index repair errors now record the PostgreSQL error code.

## 0.3.0 - 2026-11-27

Dataset index lifecycle for the KAN-20 epic (KAN-21 to KAN-27). New runtime
dependencies: `pglast>=7.23,<8` and `psycopg2-binary>=2.9.9,<3`.

- Persist dataset-owned secondary index intent in Mongo (revision, desired
  state, status, origin, parsed signature) before any DDL, protect it from
  ordinary metadata writes and keep deletion tombstones (KAN-21).
- Parse and render index SQL with pglast in `ddp_lib.index_sql`; move PostgreSQL
  index handling into `ddp_lib.postgres_indexes`, so ddp-lib no longer depends
  on ddp-connectors.
- Reconcile saved source-index policies without runtime rediscovery (KAN-22).
- Ignore legacy null population dependency placeholders and report missing
  dataset IDs (KAN-23).
- Add online and post-load index creation modes for committed-data
  restoration (KAN-24).
- Prepare indexes transactionally around bulk reloads, with attempt-bound
  tokens for crash recovery (KAN-25).
- Separate index-repair queue identities and fence repair tokens so repairs run
  safely alongside refresh jobs (KAN-26).
- Add a reviewed index inventory and metadata-only migration, and retire the
  legacy replay path (KAN-27).
- `DatasetIndexes.listing()` takes no advisory lock, so listing stays available
  during a refresh; `list_indexes` skips an index dropped mid-read and retries
  catalog races on autocommit connections.
- `token_required` keeps its 503 response but now logs the exception.

## 0.2.3 - 2026-11-02

- Release the consolidated library from `main` with updated package metadata.
- Carry forward the functionality from 0.2.1 without runtime changes.

## 0.2.1 - 2026-10-29

- Require the Core DDP token contract for all authentication helpers. Remove the
  legacy validation mode and the `strict` keyword argument; this version targets
  new Core applications.
- Validate signature, expiry, issuer, audience, token type and required claims
  using Flask configuration. Shared encoders issue the same claims.
- Always enforce active users and Keycloak role assignments, deny empty role
  lists and return 503 for authentication service failures.
- Share population index identity, restoration and ANALYZE helpers between Core
  API and Sync in `ddp_lib.population_indexes`, with lazy PostgreSQL imports.
- Add shared lossless cleaning input/COPY serialization and transactional staging
  and publication helpers for Core API/Sync.
- Preserve exact numerics, nullable values, JSON scalars, bytes, dates and text.
- Bound COPY buffering and add real PostgreSQL round-trip/failure regressions.
- Keep cleaning dependencies optional through the `cleaning` extra.

## 0.2.0

- Restore header, decoder-result and user checks through the additive
  `AuthHelper.get_logged_in_user(request, strict=True)` option.
- Add `token_required(roles=None, *, strict=False)`. In strict mode, `None`
  allows authenticated users and `[]` denies access. Legacy defaults, route
  exclusions and token encoding/decoding contracts remain unchanged.
- Restore audit actor IDs when supplied through a document's `_id`.
- Declare missing Flask, Flask-PyMongo and legacy PyMongo runtime dependencies.
  Keep existing exact dependency pins, including PyJWT 2.8.0.
- Correct Python metadata to >=3.10, matching the source and current consumers.
- Add contract, regression and isolated wheel/sdist installation tests.

This is a release candidate in source until tagged and published through the
normal release process. Consumer adoption is tracked separately in KAN-8.
