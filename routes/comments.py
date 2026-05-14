import uuid as uuid_lib
from flask import Blueprint, request, jsonify, g
from db.database import get_db
from middleware.guards import require_auth
from routes.notifications import create_notification

comments_bp = Blueprint("comments", __name__, url_prefix="/api/comments")

# ── GET /api/comments/track/:uuid — get comments for a track ─────────────────
@comments_bp.route("/track/<track_uuid>", methods=["GET"])
def get_track_comments(track_uuid):
    page   = max(1, request.args.get("page", 1, type=int))
    limit  = min(50, request.args.get("limit", 20, type=int))
    offset = (page - 1) * limit

    db    = get_db()
    track = db.execute("SELECT id FROM tracks WHERE uuid=? AND is_active=1", (track_uuid,)).fetchone()
    if not track:
        db.close(); return jsonify({"error": "Track not found"}), 404

    rows = db.execute("""
        SELECT c.uuid, c.body, c.created_at,
               u.username, u.uuid as user_uuid,
               p.display_name, p.avatar_url
        FROM comments c
        JOIN users u ON u.id = c.user_id
        JOIN profiles p ON p.user_id = u.id
        WHERE c.track_id=? AND c.is_active=1
        ORDER BY c.created_at DESC
        LIMIT ? OFFSET ?
    """, (track["id"], limit, offset)).fetchall()

    total = db.execute(
        "SELECT COUNT(*) FROM comments WHERE track_id=? AND is_active=1", (track["id"],)
    ).fetchone()[0]
    db.close()

    return jsonify({
        "comments": [_comment_row(r) for r in rows],
        "total": total, "page": page, "limit": limit
    }), 200


# ── POST /api/comments/track/:uuid — post a comment ──────────────────────────
@comments_bp.route("/track/<track_uuid>", methods=["POST"])
@require_auth
def post_comment(track_uuid):
    data = request.get_json(silent=True) or {}
    body = (data.get("body") or "").strip()

    if not body:
        return jsonify({"error": "Comment cannot be empty"}), 422
    if len(body) > 500:
        return jsonify({"error": "Comment must be 500 characters or fewer"}), 422

    db    = get_db()
    track = db.execute("SELECT id FROM tracks WHERE uuid=? AND is_active=1", (track_uuid,)).fetchone()
    if not track:
        db.close(); return jsonify({"error": "Track not found"}), 404

    comment_uuid = str(uuid_lib.uuid4())
    db.execute(
        "INSERT INTO comments (uuid, track_id, user_id, body) VALUES (?,?,?,?)",
        (comment_uuid, track["id"], g.user_id, body)
    )
    # Bump comment count on track
    db.execute("UPDATE tracks SET comment_count = comment_count + 1 WHERE id=?", (track["id"],))
    db.commit()

    row = db.execute("""
        SELECT c.uuid, c.body, c.created_at,
               u.username, u.uuid as user_uuid,
               p.display_name, p.avatar_url
        FROM comments c
        JOIN users u ON u.id = c.user_id
        JOIN profiles p ON p.user_id = u.id
        WHERE c.uuid=?
    """, (comment_uuid,)).fetchone()
    db.close()

    return jsonify({"message": "Comment posted!", "comment": _comment_row(row)}), 201


# ── DELETE /api/comments/:uuid — delete own comment ──────────────────────────
@comments_bp.route("/<comment_uuid>", methods=["DELETE"])
@require_auth
def delete_comment(comment_uuid):
    db      = get_db()
    comment = db.execute(
        "SELECT * FROM comments WHERE uuid=? AND user_id=?", (comment_uuid, g.user_id)
    ).fetchone()
    if not comment:
        db.close(); return jsonify({"error": "Comment not found or not yours"}), 404

    db.execute("UPDATE comments SET is_active=0 WHERE uuid=?", (comment_uuid,))
    db.execute("UPDATE tracks SET comment_count = MAX(0, comment_count - 1) WHERE id=?", (comment["track_id"],))
    db.commit(); db.close()
    return jsonify({"message": "Comment deleted"}), 200


def _comment_row(r):
    return {
        "id":           r["uuid"],
        "body":         r["body"],
        "created_at":   r["created_at"],
        "username":     r["username"],
        "user_id":      r["user_uuid"],
        "display_name": r["display_name"],
        "avatar_url":   r["avatar_url"],
    }
