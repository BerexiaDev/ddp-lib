"""token_required: token and role refusals stay 401/403; errors raised by the route keep their own code."""
from unittest.mock import patch

import pytest
from flask import Flask, abort
from flask_restx import Api, Resource

from ddp_lib.auth.decorator import token_required

AUTH = "ddp_lib.auth.decorator.AuthHelper.get_logged_in_user"
HEADERS = {"Authorization": "Bearer t"}
ADMIN = ({"data": {"id": "u1", "role": "ADMIN"}}, 200)


@pytest.fixture
def client():
    app = Flask(__name__)
    api = Api(app)

    @api.route("/ok")
    class Ok(Resource):
        @token_required(["ADMIN"])
        def get(self):
            return {"done": True}

    @api.route("/crash")
    class Crash(Resource):
        @token_required(["ADMIN"])
        def get(self):
            raise RuntimeError("connection refused to mongo:27017")

    @api.route("/missing")
    class Missing(Resource):
        @token_required()
        def get(self):
            abort(404, "Rule not found.")

    return app.test_client()


def test_route_runs_with_a_valid_token_and_role(client):
    with patch(AUTH, return_value=ADMIN):
        response = client.get("/ok", headers=HEADERS)
    assert response.status_code == 200 and response.get_json() == {"done": True}


def test_token_refusals_stay_401_and_403(client):
    assert client.get("/ok").status_code == 401  # no header
    with patch(AUTH, return_value=({"message": "expired"}, 401)):
        assert client.get("/ok", headers=HEADERS).status_code == 401
    with patch(AUTH, return_value=({"data": None}, 200)):
        assert client.get("/ok", headers=HEADERS).status_code == 401
    with patch(AUTH, return_value=({"data": {"role": "DATA_STEWARD"}}, 200)):
        assert client.get("/ok", headers=HEADERS).status_code == 403


def test_a_failing_token_check_is_401_without_details(client):
    with patch(AUTH, side_effect=ValueError("secret key mismatch at /etc/ddp")):
        response = client.get("/ok", headers=HEADERS)
    assert response.status_code == 401
    assert response.get_json() == {"message": "Authentication error"}


def test_an_error_in_the_route_is_500_not_401_and_hides_its_text(client):
    with patch(AUTH, return_value=ADMIN):
        response = client.get("/crash", headers=HEADERS)
    assert response.status_code == 500
    assert "mongo" not in response.get_data(as_text=True)


def test_abort_in_the_route_keeps_its_code(client):
    with patch(AUTH, return_value=ADMIN):
        response = client.get("/missing", headers=HEADERS)
    assert response.status_code == 404
    assert response.get_json()["message"].startswith("Rule not found.")  # flask-restx appends a URL hint


# --- ACAPSDK-55 LIB-SECURITY: S-2, S-3, S-5b -------------------------------------------

import hashlib
import json

from flask import Blueprint
from loguru import logger

from ddp_lib.enums import AppModuleEnum, UserActionEnum, UserRoleEnum
from ddp_lib.permission_utils import PERMISSION_MATRIX, get_allowed_roles_for

ROLES = [r.value for r in UserRoleEnum]


def _as(role):
    return patch(AUTH, return_value=({"data": {"id": "u1", "role": role}}, 200))


def _app_with(**routes):
    """One flask-restx Resource per path, each decorated as given."""
    app = Flask(__name__)
    api = Api(app)
    for path, decorator in routes.items():
        class R(Resource):
            @decorator
            def get(self):
                return {"done": True}
        api.add_resource(R, path, endpoint=path)
    return app.test_client()


@pytest.mark.parametrize("empty", [[], set(), ()], ids=["list", "set", "tuple"])
def test_empty_role_collection_denies_every_role_and_is_logged_at_decoration(empty):
    errors = []
    sink = logger.add(lambda m: errors.append(str(m)), level="ERROR")
    try:
        client = _app_with(**{"/closed": token_required(empty)})
    finally:
        logger.remove(sink)
    assert len(errors) == 1 and "empty role" in errors[0]
    assert client.get("/closed").status_code == 401
    for role in ROLES:
        with _as(role):
            assert client.get("/closed", headers=HEADERS).status_code == 403, role


@pytest.mark.parametrize("decorator", [token_required(), token_required(None)], ids=["no-arg", "None"])
def test_none_roles_means_any_authenticated_user(decorator):
    client = _app_with(**{"/open": decorator})
    assert client.get("/open").status_code == 401
    for role in ROLES:
        with _as(role):
            assert client.get("/open", headers=HEADERS).status_code == 200, role


@pytest.mark.parametrize("path", ["/x/swagger/y", "/swagger-thing", "/rules/executions/TESTswaggerEXEC"])
def test_a_protected_path_containing_swagger_is_not_skipped(path):
    client = _app_with(**{path: token_required(["ADMIN"])})
    assert client.get(path).status_code == 401
    with _as("ADMIN"):
        assert client.get(path, headers=HEADERS).status_code == 200
    with _as("DATA_STEWARD"):
        assert client.get(path, headers=HEADERS).status_code == 403


def test_swagger_docs_stay_public_on_a_blueprint_api():
    # Same shape as the services: one Api on a blueprint, no prefix, protected resources.
    app = Flask(__name__)
    bp = Blueprint("docs", __name__)
    api = Api(bp)

    @api.route("/thing")
    class Thing(Resource):
        @token_required(["ADMIN"])
        def get(self):
            return {"done": True}

    app.register_blueprint(bp)
    client = app.test_client()
    assert client.get("/swagger.json").status_code == 200
    assert client.get("/").status_code == 200
    assert client.get("/thing").status_code == 401


def test_options_and_routes_to_skip_are_still_skipped():
    client = _app_with(**{"/health": token_required(["ADMIN"]), "/ok2": token_required(["ADMIN"])})
    assert client.get("/health").status_code == 200
    assert client.options("/ok2").status_code == 200


def test_queue_is_admin_only():
    for action in (UserActionEnum.READ, UserActionEnum.WRITE):
        assert get_allowed_roles_for(AppModuleEnum.QUEUE, action) == ["ADMIN"]


def test_the_rest_of_the_matrix_is_unchanged():
    # sha256 of the matrix minus QUEUE at 0.0.5.2 (a6cdb1d).
    rest = {k: v for k, v in PERMISSION_MATRIX.items() if k != AppModuleEnum.QUEUE.value}
    digest = hashlib.sha256(json.dumps(rest, sort_keys=True).encode()).hexdigest()
    assert len(rest) == 13
    assert digest == "346a3e66ce219e481208bbf9fdbb3be6447ba5def49bf7569c9469f1ae53dfe2"
