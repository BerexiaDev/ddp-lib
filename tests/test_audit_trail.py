"""What the audit trail records, masks and who may read it."""
from unittest.mock import Mock, patch

from flask import g, request
from flask_restx import Api, Resource

from ddp_lib.audit_logger import AuditBlueprint
from ddp_lib.audit_logger.controller.audit_controller import api as audit_ns
from ddp_lib.audit_logger.models.audit_trail import AuditTrail
from ddp_lib.audit_logger.utils import REDACTED, redact_secrets
from ddp_lib.auth.decorator import token_required
from ddp_lib.auth.user import User
from ddp_lib.document import Document
from test_contracts import USER, AuthFixture


class Report(Document):
    __TABLE__ = "reports"


class AuditTrailTests(AuthFixture):
    def setUp(self):
        super().setUp()
        self.saved = []
        self.trails = Mock()
        self.trails.save.side_effect = lambda doc: self.saved.append(dict(doc)) or doc["_id"]
        self.enterContext(patch.object(AuditTrail, "db", return_value=self.trails))
        self.token = User.encode_auth_token("user-123")

        blueprint = AuditBlueprint("audit", __name__)
        api = Api(blueprint)

        @api.route("/rules/<rule_id>/executions")
        class Executions(Resource):
            @token_required()
            def post(self, rule_id):
                return {"content": []}

        @api.route("/reports")
        class Reports(Resource):
            @token_required()
            def post(self):
                Report(name="r")
                return {"status": "success"}

            @token_required()
            def put(self):
                g.table_name = "reports"
                g.old_data = {"_id": "r1", "name": "old", "password": "OLD-SECRET"}
                return {"status": "success"}

        @api.route("/revoke")
        class Revoke(Resource):
            @token_required()
            def put(self):
                # As a password change does: the token is dead before the entry is written.
                self_token = request.headers["Authorization"].split(" ")[1]
                blacklist.find_one.return_value = {"_id": "b", "token": self_token}
                g.table_name = "users"
                return {"status": "success"}

        @api.route("/open")
        class Open(Resource):
            def post(self):
                g.table_name = "reports"
                return {"status": "success"}

        blacklist = self.blacklist
        api.add_namespace(audit_ns, path="/api/audit-trails")
        self.app.register_blueprint(blueprint)

    def call(self, method, path, body=None, token=True):
        # Each request needs its own g, so leave the fixture's application context.
        headers = {"Authorization": f"Bearer {self.token}"} if token else {}
        with self.app.app_context():
            return self.app.test_client().open(path, method=method, json=body or {}, headers=headers)

    def as_admin(self):
        self.users.find_one.return_value = {**USER, "role": "ADMIN"}

    def test_a_route_that_names_no_table_is_not_logged(self):
        response = self.call("POST", "/rules/r1/executions", {"params": {"pageSize": 10}})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.saved, [])

    def test_a_document_still_names_its_table(self):
        self.call("POST", "/reports", {"name": "r"})
        self.assertEqual([entry["collection"] for entry in self.saved], ["reports"])

    def test_an_update_keeps_its_changes_and_masks_secrets(self):
        self.call("PUT", "/reports", {"name": "new", "password": "NEW-SECRET"})
        entry, = self.saved
        self.assertEqual(entry["action"], "UPDATE")
        self.assertEqual(entry["old_value"], {"name": "old", "password": REDACTED})
        self.assertEqual(entry["new_value"], {"_id": "r1", "name": "new", "password": REDACTED})
        self.assertEqual(entry["user"]["id"], "user-123")

    def test_the_actor_is_kept_when_the_request_revokes_its_token(self):
        body = {"old_password": "A-SECRET", "new_password": "B-SECRET", "confirm_password": "B-SECRET"}
        self.assertEqual(self.call("PUT", "/revoke", body).status_code, 200)
        entry, = self.saved
        self.assertEqual(entry["user"]["email"], "reader@example.test")
        self.assertNotIn("SECRET", str(entry))

    def test_a_missing_authorization_header_does_not_fail_the_request(self):
        self.users.find_one.return_value = None
        self.assertEqual(self.call("POST", "/open", token=False).status_code, 200)
        self.assertEqual(len(self.saved), 1)

    def test_search_requires_an_admin_token(self):
        self.assertEqual(self.call("POST", "/api/audit-trails/search", token=False).status_code, 401)
        self.assertEqual(self.call("POST", "/api/audit-trails/search").status_code, 403)
        self.trails.aggregate.assert_not_called()

    def test_invalid_search_returns_a_message_without_querying_audit_entries(self):
        self.as_admin()
        for filters in ([{"field": None}], "not json"):
            with self.subTest(filters=filters):
                response = self.call("POST", "/api/audit-trails/search?page=1&size=10", {"filters": filters})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json.get("status"), "fail")
                self.assertTrue(response.json.get("message"))
        self.trails.aggregate.assert_not_called()

    def test_search_masks_secrets_of_older_entries(self):
        self.as_admin()
        self.trails.aggregate.return_value = [{
            "_id": "a1", "collection": "users", "action": "UPDATE", "user": {"id": "u"},
            "old_value": None, "new_value": {"old_password": "A-SECRET", "new_password": "B-SECRET"},
        }]
        with patch.object(AuditTrail, "count", create=True, return_value=1):
            response = self.call("POST", "/api/audit-trails/search?page=1&size=10", {"filters": []})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["content"][0]["new_value"],
                         {"old_password": REDACTED, "new_password": REDACTED})

    def test_redaction_is_recursive_and_does_not_change_its_input(self):
        value = {"name": "n", "password_set": True, "password": None, "items": [{"sas_token": "t"}],
                 "secret": {"key": "k"}, "conn_string": "c", "tokens_count": 3}
        self.assertEqual(redact_secrets(value), {
            "name": "n", "password_set": True, "password": None, "items": [{"sas_token": REDACTED}],
            "secret": REDACTED, "conn_string": REDACTED, "tokens_count": 3})
        self.assertEqual(value["items"], [{"sas_token": "t"}])
