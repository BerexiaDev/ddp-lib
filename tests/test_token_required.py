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
