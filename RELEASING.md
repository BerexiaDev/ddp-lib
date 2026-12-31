# Release procedure

The proposed release is **ddp-lib 0.3.4**. Existing version tags must remain
unchanged. The import namespace remains `ddp_lib`; Python package indexes
normalize underscores and hyphens to the same distribution name.

1. Review the KAN-5 matrix in [docs/KAN-5.md](docs/KAN-5.md) and the changelog.
2. Use Python 3.10+ and install build tooling:
   `python -m pip install build twine`.
3. Run `python scripts/smoke_install.py` and repeat with
   `--constraints tests/consumer-constraints.txt` on Python 3.10.
4. Build clean artifacts with `python -m build`, then run
   `python -m twine check --strict dist/*`. Keep wheel/sdist hashes and smoke logs
   with the release record.
5. Release ddp-lib 0.3.4 independently of ddp-connectors. The connector package
   owns its Oracle serializer and no longer depends on ddp-lib.
6. Tag the reviewed commit `0.3.4` and publish artifacts through the team's
   existing package release channel. Do not move earlier tags or publish donor
   packages. No publication is automated by this change.
7. Before merging or deploying the KAN-41 platform changes, update the core
   service pins together to the published 0.3.4 release. Rebuild the images and
   run the list query tests with the installed package and a disposable MongoDB.
   Do not mount a sibling library checkout over the installed package.
8. Verify ABB separately. Its 0.3.1 pin lacks the filter changes. Moving to
   0.3.4 also adopts the intervening index and audit changes. Review those
   changes before updating ABB's pins and repeating the installed-package tests.
9. For each platform, deploy Sync first. Confirm that the queue collection has
   the `created_at_1__id_1` index before deploying the API, then deploy the UI.
   Until the API has the required library, filtered lists return HTTP 503.
   Keep the previous images together for rollback. The extra index can stay.

CI runs wheel/sdist smoke checks on Python 3.10, 3.11 and 3.12; the consumer
constraint profile is tested on 3.10, matching existing service images.

The dependency bounds deliberately retain PyMongo 3 for Document.save/remove/insert
and PyJWT 2.8.0. Authentication helpers now always enforce the Core DDP token
contract; configure the token issuer, audience and signing secret as described
in the README before adopting this release.
