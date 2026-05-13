import re, time, uuid as uuid_lib
from flask import Blueprint, request, jsonify, g
from db.database import get_db
from middleware.auth_utils import hash_password, verify_password, create_access_token, create_refresh_token, hash_refresh_token, REFRESH_TOKEN_TTL
from middleware.guards import require_auth

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")
USERNAME_RE = re.compile(r"^[a-zA-Z0-9_]{3,30}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

def _issue_tokens(user):
    access = create_access_token(user["id"], user["role"], user["uuid"])
    refresh = create_refresh_token(user["id"])
    expires = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(time.time() + REFRESH_TOKEN_TTL))
    db = get_db()
    db.execute("INSERT INTO refresh_tokens (user_id, token_hash, expires_at) VALUES (?,?,?)",
               (user["id"], hash_refresh_token(refresh), expires))
    db.commit()
    db.close()
    return access, refresh

@auth_bp.route("/signup", methods=["POST"])
def signup():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = (data.get("password") or "")
    role = data.get("role", "fan")
    genre = (data.get("genre") or "").strip()
    errors = {}
    if not USERNAME_RE.match(username):
        errors["username"] = "3-30 chars, letters/numbers/underscores only"
    if not EMAIL_RE.match(email):
        errors["email"] = "Invalid email address"
    if len(password) < 8:
        errors["password"] = "Minimum 8 characters"
    if role not in ("fan", "artist"):
        errors["role"] = "Must be fan or artist"
    if errors:
        return jsonify({"error": "Validation failed", "fields": errors}), 422
    db = get_db()
    if db.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
        db.close(); return jsonify({"error": "Username already taken"}), 409
    if db.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
        db.close(); return jsonify({"error": "Email already registered"}), 409
    user_uuid = str(uuid_lib.uuid4())
    cur = db.execute("INSERT INTO users (uuid, username, email, password_hash, role) VALUES (?,?,?,?,?)",
                     (user_uuid, username, email, hash_password(password), role))
    user_id = cur.lastrowid
    db.execute("INSERT INTO profiles (user_id, display_name, genre) VALUES (?,?,?)",
               (user_id, username, genre if role == "artist" else None))
    db.commit()
    user = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    db.close()
    access, refresh = _issue_tokens(user)
    return jsonify({"message": "Account created", "access_token": access, "refresh_token": refresh,
                    "user": {"id": user_uuid, "username": username, "email": email, "role": role}}), 201

@auth_bp.route("/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    identifier = (data.get("email") or data.get("username") or "").strip()
    password = data.get("password") or ""
    if not identifier or not password:
        return jsonify({"error": "Email/username and password required"}), 400
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE email=? OR username=?",
                      (identifier.lower(), identifier)).fetchone()
    db.close()
    if not user or not verify_password(password, user["password_hash"]):
        return jsonify({"error": "Invalid credentials"}), 401
    access, refresh = _issue_tokens(user)
    return jsonify({"message": "Login successful", "access_token": access, "refresh_token": refresh,
                    "user": {"id": user["uuid"], "username": user["username"],
                             "email": user["email"], "role": user["role"]}}), 200

@auth_bp.route("/refresh", methods=["POST"])
def refresh():
    data = request.get_json(silent=True) or {}
    token = data.get("refresh_token", "")
    if not token:
        return jsonify({"error": "refresh_token required"}), 400
    token_hash = hash_refresh_token(token)
    db = get_db()
    row = db.execute("SELECT rt.*, u.role, u.uuid FROM refresh_tokens rt JOIN users u ON u.id=rt.user_id WHERE rt.token_hash=? AND rt.expires_at > datetime('now')",
                     (token_hash,)).fetchone()
    if not row:
        db.close(); return jsonify({"error": "Invalid or expired refresh token"}), 401
    db.execute("DELETE FROM refresh_tokens WHERE token_hash=?", (token_hash,))
    db.commit()
    user = db.execute("SELECT * FROM users WHERE id=?", (row["user_id"],)).fetchone()
    db.close()
    access, new_refresh = _issue_tokens(user)
    return jsonify({"access_token": access, "refresh_token": new_refresh}), 200

@auth_bp.route("/logout", methods=["POST"])
@require_auth
def logout():
    data = request.get_json(silent=True) or {}
    token = data.get("refresh_token", "")
    if token:
        db = get_db()
        db.execute("DELETE FROM refresh_tokens WHERE token_hash=?", (hash_refresh_token(token),))
        db.commit(); db.close()
    return jsonify({"message": "Logged out"}), 200

@auth_bp.route("/me", methods=["GET"])
@require_auth
def me():
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id=?", (g.user_id,)).fetchone()
    prof = db.execute("SELECT * FROM profiles WHERE user_id=?", (g.user_id,)).fetchone()
    db.close()
    if not user:
        return jsonify({"error": "User not found"}), 404
    return jsonify({"id": user["uuid"], "username": user["username"],
                    "email": user["email"], "role": user["role"],
                    "created_at": user["created_at"],
                    "profile": {"display_name": prof["display_name"], "bio": prof["bio"],
                                "location": prof["location"], "website": prof["website"],
                                "avatar_url": prof["avatar_url"], "genre": prof["genre"],
                                "social_instagram": prof["social_instagram"],
                                "social_twitter": prof["social_twitter"],
                                "social_soundcloud": prof["social_soundcloud"],
                                "follower_count": prof["follower_count"],
                                "following_count": prof["following_count"],
                                "track_count": prof["track_count"]} if prof else {}}), 200