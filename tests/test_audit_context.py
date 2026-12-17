"""F-3: audit values set on `g` by one request must never reach the audit record of a later one.

The services push one app context at import, so every request on that thread shares its `g`
(Flask 3.1). The app fixture reproduces that; LS-F0 is the control with one context per request.
"""
from unittest.mock import patch

import pytest
from flask import Flask, g, request

from ddp_lib.audit_logger import audit_logger_module
from ddp_lib.audit_logger.audit_logger_module import AuditBlueprint

AUDIT_KEYS = ("table_name", "old_data", "new_data")
HEADERS = {"Authorization": "Bearer TEST-token"}
OLD_A = {"_id": "TESTA", "name": "SYNTH-OLD-A"}
NEW_A = {"_id": "TESTA", "name": "SYNTH-NEW-A"}


class _User:
    """Stands in for ddp_lib's User in the audit hook: no token decoding, no database."""

    @staticmethod
    def decode_auth_token(token):
        return {"token": "TESTUSER"}

    def load(self, query):
        return self

    def to_dict(self):
        return {"id": "TESTUSER", "email": "admin@test.invalid", "full_name": "Admin"}


def _routes(bp, suffix=""):
    def put_a():
        g.table_name, g.old_data, g.new_data = "test_items", dict(OLD_A), dict(NEW_A)
        return "", 200

    def post_b():
        g.table_name = "test_items"
        return "", 201

    def delete_c():
        g.table_name = "test_items"
        return "", 204

    def put_d():  # update that only sets old_data: the diff path
        g.table_name, g.old_data = "test_items", {"_id": "TESTD", "name": "SYNTH-OLD-D", "keep": 1}
        return "", 200

    def delete_e():
        g.table_name, g.old_data = "test_items", {"_id": "TESTE", "name": "SYNTH-OLD-E"}
        return "", 204

    def seen():  # what a view finds on g before it sets anything
        g.table_name = "test_items"
        return {"trace": g.get("trace_id"), "stale": [k for k in ("old_data", "new_data") if k in g]}, 200

    for path, view, method in (("/a", put_a, "PUT"), ("/b", post_b, "POST"), ("/c", delete_c, "DELETE"),
                               ("/d", put_d, "PUT"), ("/e", delete_e, "DELETE"), ("/seen", seen, "PUT")):
        bp.add_url_rule(path + suffix, endpoint=view.__name__, view_func=view, methods=[method])


def _make_app(shared_context=True, trace=False):
    app = Flask(__name__)
    if trace:
        @app.before_request
        def set_trace():  # like the services' observability hook
            g.trace_id = request.headers.get("X-Trace")

    bp = AuditBlueprint("audit_one", __name__)
    _routes(bp)
    app.register_blueprint(bp)

    @app.route("/plain", methods=["PUT"])  # outside any AuditBlueprint
    def plain():
        g.table_name, g.old_data, g.new_data = "test_items", dict(OLD_A), dict(NEW_A)
        return "", 200

    @app.route("/plain-seen", methods=["GET"])
    def plain_seen():
        return {"stale": [k for k in AUDIT_KEYS if k in g]}, 200

    bp2 = AuditBlueprint("audit_two", __name__)
    _routes(bp2, suffix="2")
    app.register_blueprint(bp2)

    ctx = app.app_context()
    if shared_context:
        ctx.push()
    return app, ctx


@pytest.fixture
def records():
    seen = []

    def record(self, action, table_name, endpoint, new_value=None, old_value=None, user_info=None):
        seen.append({"action": action, "endpoint": endpoint, "new": new_value, "old": old_value})

    with patch.object(AuditBlueprint, "create_log", record), patch.object(audit_logger_module, "User", _User):
        yield seen


@pytest.fixture
def shared():
    app, ctx = _make_app(trace=True)
    yield app.test_client()
    ctx.pop()


def _send(client, method, path, **kw):
    response = client.open(path, method=method, headers={**HEADERS, **kw.pop("headers", {})}, **kw)
    assert response.status_code < 300, (path, response.status_code)
    return response


def _last(records, endpoint):
    return [r for r in records if r["endpoint"] == endpoint][-1]


def test_f1_create_after_update_records_nothing_from_the_update(records, shared):
    _send(shared, "PUT", "/a")
    _send(shared, "POST", "/b", json={"name": "TESTB"})
    rec = _last(records, "/b")
    assert rec["old"] is None
    assert rec["new"] == {"name": "TESTB"}
    assert "SYNTH" not in repr(rec)


def test_f2_delete_after_update_records_nothing_from_the_update(records, shared):
    _send(shared, "PUT", "/a")
    _send(shared, "DELETE", "/c")
    rec = _last(records, "/c")
    assert rec["old"] is None and rec["new"] is None


GOLDEN = {
    "/a": {"action": "UPDATE", "endpoint": "/a", "new": NEW_A, "old": OLD_A},
    "/d": {"action": "UPDATE", "endpoint": "/d", "new": {"name": "TEST-NEW-D", "_id": "TESTD"},
           "old": {"name": "SYNTH-OLD-D"}},
    "/e": {"action": "DELETE", "endpoint": "/e", "new": None, "old": {"_id": "TESTE", "name": "SYNTH-OLD-E"}},
}


def test_f3_legitimate_records_are_unchanged(records, shared):
    _send(shared, "PUT", "/a")
    _send(shared, "PUT", "/d", json={"_id": "TESTD", "name": "TEST-NEW-D", "keep": 1})
    _send(shared, "DELETE", "/e")
    assert records == [GOLDEN["/a"], GOLDEN["/d"], GOLDEN["/e"]]


def test_f4_trace_id_survives_and_each_view_starts_clean(records, shared):
    _send(shared, "PUT", "/a", headers={"X-Trace": "TEST-T1"})
    body = _send(shared, "PUT", "/seen", headers={"X-Trace": "TEST-T2"}).get_json()
    assert body == {"trace": "TEST-T2", "stale": []}


def test_f7_a_request_outside_the_blueprint_does_not_leak(records, shared):
    _send(shared, "PUT", "/plain")
    _send(shared, "POST", "/b", json={"name": "TESTB"})
    assert _last(records, "/b") == {"action": "CREATE", "endpoint": "/b", "new": {"name": "TESTB"}, "old": None}


def test_f7_the_reset_is_app_wide_not_blueprint_scoped(records, shared):
    # A blueprint-scoped before_request would leave these for views outside the blueprint.
    _send(shared, "PUT", "/a")
    assert _send(shared, "GET", "/plain-seen").get_json() == {"stale": []}


def test_f7_two_audit_blueprints_are_both_covered(records, shared):
    _send(shared, "PUT", "/a")
    _send(shared, "POST", "/b2", json={"name": "TESTB"})
    _send(shared, "PUT", "/a2")
    _send(shared, "DELETE", "/c")
    assert _last(records, "/b2")["new"] == {"name": "TESTB"} and _last(records, "/b2")["old"] is None
    assert _last(records, "/c")["old"] is None


def test_f0_control_one_context_per_request(records):
    app, _ = _make_app(shared_context=False)
    client = app.test_client()
    _send(client, "PUT", "/a")
    _send(client, "POST", "/b", json={"name": "TESTB"})
    assert _last(records, "/b") == {"action": "CREATE", "endpoint": "/b", "new": {"name": "TESTB"}, "old": None}


def test_f3_golden_control_one_context_per_request(records):
    # Pins GOLDEN to what the unpatched library records for each request on its own.
    app, _ = _make_app(shared_context=False)
    client = app.test_client()
    _send(client, "PUT", "/a")
    _send(client, "PUT", "/d", json={"_id": "TESTD", "name": "TEST-NEW-D", "keep": 1})
    _send(client, "DELETE", "/e")
    assert records == [GOLDEN["/a"], GOLDEN["/d"], GOLDEN["/e"]]
