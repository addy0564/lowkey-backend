import os
import uuid as uuid_lib
from flask import Blueprint, request, jsonify, g, current_app
from db.database import get_db
from middleware.guards import require_auth
from routes.notifications import create_notification

profiles_bp = Blueprint("profiles", __name__, url_prefix="/api/profiles")

ALLOWED_IMG = {"image/jpeg", "image/png", "image/webp", "image/gif"}
MAX_AVATAR_SIZE = 5 * 1024 * 1024  # 5 MB

def _profile_response(user, prof):
    return {
        "id":            user["uuid"],
        "username":      user["username"],
        "role":          user["role"],
        "created_at":    user["created_at"],
        "display_name":      prof["display_name"],
        "bio":               prof["bio"],
        "location":          prof["location"],
        "website":           prof["website"],
        "avatar_url":        prof["avatar_url"],
        "genre":             prof["genre"],
        "social_instagram":  prof["social_instagram"],
        "social_twitter":    prof["social_twitter"],
        "social_soundcloud": prof["social_soundcloud"],
        "follower_count":    prof["follower_count"],
        "following_count":   prof["following_count"],
        "track_count":       prof["track_count"],
    }

# ── GET /api/profiles/:username ───────────────────────────────────────────────
@profiles_bp.route("/<username>", methods=["GET"])
def get_profile(username):
    db   = get_db()
    user = db.execute(
        "SELECT * FROM users WHERE username=? COLLATE NOCASE", (username,)
    ).fetchone()
    if not user:
        db.close()
        return jsonify({"error": "User not found"}), 404
    prof = db.execute("SELECT * FROM profiles WHERE user_id=?", (user["id"],)).fetchone()
    db.close()
    return jsonify(_profile_response(user, prof)), 200

# ── PATCH /api/profiles/me ────────────────────────────────────────────────────
@profiles_bp.route("/me", methods=["PATCH"])
@require_auth
def update_profile():
    data = request.get_json(silent=True) or {}

    allowed = {
        "display_name", "bio", "location", "website",
        "genre", "social_instagram", "social_twitter", "social_soundcloud"
    }
    updates = {k: v for k, v in data.items() if k in allowed}

    if not updates:
        return jsonify({"error": "No valid fields provided"}), 400

    # Validate lengths
    if "bio" in updates and len(updates["bio"]) > 500:
        return jsonify({"error": "Bio must be 500 characters or fewer"}), 422
    if "display_name" in updates and len(updates["display_name"]) > 60:
        return jsonify({"error": "Display name must be 60 characters or fewer"}), 422

    set_clause = ", ".join(f"{k}=?" for k in updates)
    values     = list(updates.values()) + [g.user_id]

    db = get_db()
    db.execute(
        f"UPDATE profiles SET {set_clause}, updated_at=datetime('now') WHERE user_id=?",
        values
    )
    db.commit()
    user = db.execute("SELECT * FROM users WHERE id=?", (g.user_id,)).fetchone()
    prof = db.execute("SELECT * FROM profiles WHERE user_id=?", (g.user_id,)).fetchone()
    db.close()
    return jsonify({"message": "Profile updated", "profile": _profile_response(user, prof)}), 200

# ── POST /api/profiles/me/avatar ──────────────────────────────────────────────
@profiles_bp.route("/me/avatar", methods=["POST"])
@require_auth
def upload_avatar():
    if "avatar" not in request.files:
        return jsonify({"error": "No file uploaded (field: 'avatar')"}), 400

    file = request.files["avatar"]
    if file.content_type not in ALLOWED_IMG:
        return jsonify({"error": "Only JPEG, PNG, WebP, or GIF allowed"}), 415

    file.seek(0, 2)
    size = file.tell()
    file.seek(0)
    if size > MAX_AVATAR_SIZE:
        return jsonify({"error": "File too large (max 5 MB)"}), 413

    ext      = file.content_type.split("/")[-1].replace("jpeg", "jpg")
    filename = f"{uuid_lib.uuid4().hex}.{ext}"
    save_dir = os.path.join(current_app.root_path, "uploads", "avatars")
    os.makedirs(save_dir, exist_ok=True)
    file.save(os.path.join(save_dir, filename))

    avatar_url = f"/uploads/avatars/{filename}"
    db = get_db()
    db.execute(
        "UPDATE profiles SET avatar_url=?, updated_at=datetime('now') WHERE user_id=?",
        (avatar_url, g.user_id)
    )
    db.commit()
    db.close()
    return jsonify({"message": "Avatar updated", "avatar_url": avatar_url}), 200

# ── POST /api/profiles/:username/follow ───────────────────────────────────────
@profiles_bp.route("/<username>/follow", methods=["POST"])
@require_auth
def follow_user(username):
    db       = get_db()
    followee = db.execute(
        "SELECT * FROM users WHERE username=? COLLATE NOCASE", (username,)
    ).fetchone()
    if not followee:
        db.close()
        return jsonify({"error": "User not found"}), 404
    if followee["id"] == g.user_id:
        db.close()
        return jsonify({"error": "You cannot follow yourself"}), 400

    existing = db.execute(
        "SELECT 1 FROM follows WHERE follower_id=? AND followee_id=?",
        (g.user_id, followee["id"])
    ).fetchone()
    if existing:
        db.close()
        return jsonify({"error": "Already following"}), 409

    db.execute(
        "INSERT INTO follows (follower_id, followee_id) VALUES (?,?)",
        (g.user_id, followee["id"])
    )
    db.execute(
        "UPDATE profiles SET follower_count = follower_count + 1 WHERE user_id=?",
        (followee["id"],)
    )
    db.execute(
        "UPDATE profiles SET following_count = following_count + 1 WHERE user_id=?",
        (g.user_id,)
    )
    db.commit()
    db.close()
    return jsonify({"message": f"Now following @{username}"}), 200

# ── DELETE /api/profiles/:username/follow ─────────────────────────────────────
@profiles_bp.route("/<username>/follow", methods=["DELETE"])
@require_auth
def unfollow_user(username):
    db       = get_db()
    followee = db.execute(
        "SELECT * FROM users WHERE username=? COLLATE NOCASE", (username,)
    ).fetchone()
    if not followee:
        db.close()
        return jsonify({"error": "User not found"}), 404

    deleted = db.execute(
        "DELETE FROM follows WHERE follower_id=? AND followee_id=?",
        (g.user_id, followee["id"])
    ).rowcount
    if not deleted:
        db.close()
        return jsonify({"error": "Not following this user"}), 404

    db.execute(
        "UPDATE profiles SET follower_count = MAX(0, follower_count - 1) WHERE user_id=?",
        (followee["id"],)
    )
    db.execute(
        "UPDATE profiles SET following_count = MAX(0, following_count - 1) WHERE user_id=?",
        (g.user_id,)
    )
    db.commit()
    db.close()
    return jsonify({"message": f"Unfollowed @{username}"}), 200

# ── GET /api/profiles/:username/followers ─────────────────────────────────────
@profiles_bp.route("/<username>/followers", methods=["GET"])
def get_followers(username):
    page  = max(1, request.args.get("page", 1, type=int))
    limit = min(50, request.args.get("limit", 20, type=int))
    offset = (page - 1) * limit

    db   = get_db()
    user = db.execute("SELECT * FROM users WHERE username=? COLLATE NOCASE", (username,)).fetchone()
    if not user:
        db.close()
        return jsonify({"error": "User not found"}), 404

    rows = db.execute("""
        SELECT u.uuid, u.username, u.role, p.display_name, p.avatar_url
        FROM follows f
        JOIN users u   ON u.id = f.follower_id
        JOIN profiles p ON p.user_id = u.id
        WHERE f.followee_id=?
        ORDER BY f.created_at DESC
        LIMIT ? OFFSET ?
    """, (user["id"], limit, offset)).fetchall()
    total = db.execute("SELECT COUNT(*) FROM follows WHERE followee_id=?", (user["id"],)).fetchone()[0]
    db.close()

    return jsonify({
        "followers": [dict(r) for r in rows],
        "total": total, "page": page, "limit": limit
    }), 200

# ── GET /api/profiles/:username/following ─────────────────────────────────────
@profiles_bp.route("/<username>/following", methods=["GET"])
def get_following(username):
    page  = max(1, request.args.get("page", 1, type=int))
    limit = min(50, request.args.get("limit", 20, type=int))
    offset = (page - 1) * limit

    db   = get_db()
    user = db.execute("SELECT * FROM users WHERE username=? COLLATE NOCASE", (username,)).fetchone()
    if not user:
        db.close()
        return jsonify({"error": "User not found"}), 404

    rows = db.execute("""
        SELECT u.uuid, u.username, u.role, p.display_name, p.avatar_url
        FROM follows f
        JOIN users u   ON u.id = f.followee_id
        JOIN profiles p ON p.user_id = u.id
        WHERE f.follower_id=?
        ORDER BY f.created_at DESC
        LIMIT ? OFFSET ?
    """, (user["id"], limit, offset)).fetchall()
    total = db.execute("SELECT COUNT(*) FROM follows WHERE follower_id=?", (user["id"],)).fetchone()[0]
    db.close()

    return jsonify({
        "following": [dict(r) for r in rows],
        "total": total, "page": page, "limit": limit
    }), 200

# ── GET /api/profiles (search/browse artists) ─────────────────────────────────
@profiles_bp.route("", methods=["GET"])
def browse_profiles():
    role  = request.args.get("role", "artist")   # default browse artists
    genre = request.args.get("genre")
    q     = request.args.get("q", "").strip()
    page  = max(1, request.args.get("page", 1, type=int))
    limit = min(50, request.args.get("limit", 20, type=int))
    offset = (page - 1) * limit

    conditions = ["u.role=?"]
    params     = [role]
    if genre:
        conditions.append("p.genre=?")
        params.append(genre)
    if q:
        conditions.append("(u.username LIKE ? OR p.display_name LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]

    where = " AND ".join(conditions)
    db    = get_db()
    rows  = db.execute(f"""
        SELECT u.uuid, u.username, u.role,
               p.display_name, p.avatar_url, p.genre,
               p.follower_count, p.track_count, p.bio
        FROM users u JOIN profiles p ON p.user_id = u.id
        WHERE {where}
        ORDER BY p.follower_count DESC
        LIMIT ? OFFSET ?
    """, params + [limit, offset]).fetchall()
    total = db.execute(f"SELECT COUNT(*) FROM users u JOIN profiles p ON p.user_id=u.id WHERE {where}", params).fetchone()[0]
    db.close()

    return jsonify({
        "profiles": [dict(r) for r in rows],
        "total": total, "page": page, "limit": limit
    }), 200
