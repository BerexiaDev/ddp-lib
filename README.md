# DeepKube shared application library

Canonical distribution: **ddp-lib**. Python imports remain `ddp_lib`.
Contains authentication helpers, permissions, audit logging, MongoDB documents,
pagination, filters, request parsing, DTOs, enums and serialization utilities.

Python 3.10+ is required. Install the reviewed release using your configured
package channel. Runtime dependencies are declared in `pyproject.toml`;
Flask 2 and PyMongo 3 remain supported for existing consumers.

## Authentication

`AuthHelper.get_logged_in_user(request)` and `@token_required(roles=...)` always
validate the Core DDP token contract. Configure `SECRET_KEY` (at least 32 bytes),
`DDP_TOKEN_ISSUER` and `DDP_TOKEN_AUDIENCE` in Flask's application configuration.
Token helpers require an application context and read this configuration.

Signature, expiry, issuer, audience, token type and required claims are validated.
Missing/malformed bearer headers, invalid tokens, missing or disabled users and
Keycloak users without a mapped role fail authentication. `roles=None` allows any
authenticated user; `roles=[]` denies access. Existing route exclusions remain in
effect. Invalid credentials return 401, denied roles return 403 and authentication
service failures return 503.

There is no legacy validation mode. Shared token encoders issue the same required
claims, normalize subjects to strings and raise configuration errors. Core Auth
controls its issuance lifetimes through its service configuration.

Audit logging accepts actor identifiers in either `id` or `_id`, preferring
an explicitly supplied `id`; output remains `user.id`.

`AuditBlueprint` logs a successful write only when the request sets `g.table_name`,
directly or by creating a `Document`. Authentication does not set it. Values stored
under a secret key (password, token, key...) are masked. Reading the trail requires
a role allowed to read `AUDIT_LOG`.

## Validation and release

```sh
python -m pip install build twine
python scripts/smoke_install.py
python scripts/smoke_install.py --constraints tests/consumer-constraints.txt
```

The second command installs both a wheel and an sdist into separate empty
environments, checks dependencies, imports every shipped module and runs the
contract/regression tests against the installed package. The constraint profile
targets existing Python 3.10 consumers.

See [the consolidation audit](docs/KAN-5.md), [changes](CHANGELOG.md) and
[release procedure](RELEASING.md).

## Cleaning I/O

`ddp_lib.cleaning` provides lossless PostgreSQL input/COPY and transactional
staging/publication helpers shared by Core API and Sync. Install the optional
runtime dependencies with `pip install '.[cleaning]'`. The module itself imports
without pandas or psycopg2, so other library consumers remain lightweight.

Run `python -m unittest discover -s tests -p test_cleaning.py -v`; set
`CLEANING_TEST_POSTGRES_DSN` to include real database round trips and publication
failure tests. Each database test owns a unique schema.

## Population indexes

Core API and Sync use `ddp_lib.dataset_indexes`, `secondary_indexes`,
`index_metadata` and `index_hooks` to save and restore dataset indexes.
PostgreSQL catalog and session helpers live in `ddp_lib.postgres_indexes`.
`population_indexes` is only for older identity helpers.

Import `IndexCreationMode` from `ddp_lib.enums`. Pass the string value,
not the enum member:

`DatasetIndexes.reconcile(target, mode=IndexCreationMode.ONLINE.value)`

This is the default. Ordinary tables and materialized views use
`CREATE INDEX CONCURRENTLY`.

After the data job commits, call
`reconcile(target, mode=IndexCreationMode.POST_LOAD.value)`.
That uses a normal `CREATE INDEX` and can block writes on the table.
Use it only in a maintenance window. Post-load does not create a
checkpoint; it fails if none exists.

`repair(target)` uses post-load only when a committed checkpoint is
already there. Manual repair without one stays online. An unfinished
data job must finish first. Online CREATE still uses `CONCURRENTLY`
even if an older checkpoint exists.

Partitioned parent tables always use ordinary DDL. Their child indexes
must be valid and ready. DROP and ownership rules are the same in both
modes.

Each connection, including one you pass in, sets `INDEX_LOCK_TIMEOUT`
(default `5s`) and `INDEX_STATEMENT_TIMEOUT` (default `30min`) before
DDL. Use PostgreSQL duration syntax. A timeout keeps the saved request
and does not mark the data job as successful.

Run `python -m unittest discover -s tests -p test_population_indexes.py -v` for
the identity contracts. Core's `ddp-sync/tests/test_population_indexes.py` covers
the database lifecycle through both API and Sync.
Run `python -m unittest discover -s tests -p test_index_creation_modes.py -v`
with `QUEUE_TEST_POSTGRES_DSN` and `QUEUE_TEST_MONGO_URI` pointing to disposable
databases for I04 old-snapshot, invalid-owned-index, mode and timeout acceptance.

`ddp_lib.dataset_indexes.DatasetIndexes` is the canonical dataset-owned registry.
Its dependency enumeration ignores only legacy null and exact `"None"` entries,
deduplicates by dataset type/ID, and keeps the population's own target first.
Missing real IDs raise `LookupError` with the dataset type and ID; callers must
repair the dependency rather than silently discard it. Enumeration does not
rewrite stored arrays. Run `python -m unittest discover -s tests -p
test_population_dependencies.py -v` for the I05 contracts without databases.
