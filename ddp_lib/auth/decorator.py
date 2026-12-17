from functools import wraps
from flask import request
from loguru import logger
from ddp_lib.auth.auth_helper import AuthHelper

ROUTES_TO_SKIP = [
    "/auth/login",
    "/auth/register",
    "/auth/logout",
    "/auth/refresh",
    "/auth/forgot_password",
    "/auth/reset-password",
    
    # health check
    "/auth/health",
    "/health",
    "health",
    "/api/health",
    "/sync/health",
    "/api/sync",
]


def token_required(roles=None):
    """roles=None admits any authenticated user; any collection, even an empty one, requires the role to be in it."""
    def decorator(f):
        if roles is not None and not roles:
            logger.error(f"token_required: empty role list on {f.__qualname__}, every caller will get 403")

        @wraps(f)
        def decorated_function(*args, **kwargs):
            # Skip authentication for exact listed routes and OPTIONS. The Swagger docs are flask-restx views
            # that never use this decorator, so no substring match on the path.
            if request.path in ROUTES_TO_SKIP or request.method == "OPTIONS":
                return f(*args, **kwargs)

            # Only the token check is guarded: an error raised by the route itself must
            # reach Flask (500, or the code of an abort), not become a 401.
            try:
                if 'Authorization' not in request.headers:
                    return {"message": "Token is missing"}, 401

                data, status = AuthHelper.get_logged_in_user(request)
                if status != 200:
                    return {"message": "Invalid token"}, 401

                token = data.get('data')
                if token is None:
                    return {"message": "Token is missing"}, 401

                if roles is not None and token.get('role') not in roles:
                    return {"message": "Permission denied"}, 403
            except Exception:
                # The details go to the log only: they can name internal hosts or queries.
                logger.exception("Token check failed")
                return {"message": "Authentication error"}, 401

            return f(*args, **kwargs)
        return decorated_function
    return decorator
