from functools import wraps
from flask import request, jsonify, g
from middleware.auth_utils import decode_access_token

def require_auth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return jsonify({"error": "Missing or invalid Authorization header"}), 401
        token = auth[7:]
        payload = decode_access_token(token)
        if not payload:
            return jsonify({"error": "Token invalid or expired"}), 401
        g.user_id   = int(payload["sub"])
        g.user_uuid = payload["uuid"]
        g.user_role = payload["role"]
        return f(*args, **kwargs)
    return decorated

def require_role(*roles):
    def decorator(f):
        @wraps(f)
        @require_auth
        def decorated(*args, **kwargs):
            if g.user_role not in roles:
                return jsonify({"error": "Insufficient permissions"}), 403
            return f(*args, **kwargs)
        return decorated
    return decorator