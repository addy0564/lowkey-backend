import uuid as uuid_lib
from flask import Blueprint, request, jsonify, g
from db.database import get_db
from middleware.guards import require_auth

messages_bp = Blueprint("messages", __name__, url_prefix="/api/messages")

# ── GET /api/messages — list all conversations ───────────────────────────────
@messages_bp.route("", methods=["GET"])
@require_auth
def list_conversations():
    db   = get_db()
    rows = db.execute("""
        SELECT
            u.uuid as user_uuid, u.username,
            p.display_name, p.avatar_url,
            m.body as last_message,
            m.created_at as last_at,
            m.sender_id,
            (SELECT COUNT(*) FROM messages
             WHERE conversation_id = conv.id
             AND receiver_id = ? AND is_read = 0) as unread
        FROM conversations conv
        JOIN users u ON u.id = CASE
            WHEN conv.user1_id=? THEN conv.user2_id
            ELSE conv.user1_id END
        JOIN profiles p ON p.user_id = u.id
        LEFT JOIN messages m ON m.id = (
            SELECT id FROM messages
            WHERE conversation_id=conv.id
            ORDER BY created_at DESC LIMIT 1
        )
        WHERE conv.user1_id=? OR conv.user2_id=?
        ORDER BY last_at DESC
    """, (g.user_id, g.user_id, g.user_id, g.user_id)).fetchall()
    db.close()
    return jsonify({"conversations": [dict(r) for r in rows]}), 200


# ── GET /api/messages/:username — get chat with a user ───────────────────────
@messages_bp.route("/<username>", methods=["GET"])
@require_auth
def get_messages(username):
    page   = max(1, request.args.get("page", 1, type=int))
    limit  = min(50, request.args.get("limit", 30, type=int))
    offset = (page - 1) * limit

    db   = get_db()
    user = db.execute("SELECT * FROM users WHERE username=? COLLATE NOCASE", (username,)).fetchone()
    if not user:
        db.close(); return jsonify({"error": "User not found"}), 404

    # Get or create conversation
    conv = _get_or_create_conv(db, g.user_id, user["id"])

    # Mark as read
    db.execute("""
        UPDATE messages SET is_read=1
        WHERE conversation_id=? AND receiver_id=? AND is_read=0
    """, (conv["id"], g.user_id))
    db.commit()

    rows = db.execute("""
        SELECT m.uuid, m.body, m.created_at, m.is_read,
               u.username as sender_username,
               u.uuid as sender_uuid,
               p.avatar_url as sender_avatar
        FROM messages m
        JOIN users u ON u.id = m.sender_id
        JOIN profiles p ON p.user_id = u.id
        WHERE m.conversation_id=?
        ORDER BY m.created_at DESC
        LIMIT ? OFFSET ?
    """, (conv["id"], limit, offset)).fetchall()
    total = db.execute("SELECT COUNT(*) FROM messages WHERE conversation_id=?", (conv["id"],)).fetchone()[0]
    db.close()

    return jsonify({
        "messages": list(reversed([dict(r) for r in rows])),
        "total": total, "page": page
    }), 200


# ── POST /api/messages/:username — send a message ────────────────────────────
@messages_bp.route("/<username>", methods=["POST"])
@require_auth
def send_message(username):
    data = request.get_json(silent=True) or {}
    body = (data.get("body") or "").strip()
    if not body:
        return jsonify({"error": "Message cannot be empty"}), 422
    if len(body) > 1000:
        return jsonify({"error": "Message too long (max 1000 chars)"}), 422

    db   = get_db()
    user = db.execute("SELECT * FROM users WHERE username=? COLLATE NOCASE", (username,)).fetchone()
    if not user:
        db.close(); return jsonify({"error": "User not found"}), 404

    # Must be friends
    friendship = db.execute("""
        SELECT * FROM friend_requests
        WHERE status='accepted'
        AND ((sender_id=? AND receiver_id=?) OR (sender_id=? AND receiver_id=?))
    """, (g.user_id, user["id"], user["id"], g.user_id)).fetchone()
    if not friendship:
        db.close(); return jsonify({"error": "You can only message connected artists"}), 403

    conv = _get_or_create_conv(db, g.user_id, user["id"])
    msg_uuid = str(uuid_lib.uuid4())
    db.execute("""
        INSERT INTO messages (uuid, conversation_id, sender_id, receiver_id, body)
        VALUES (?,?,?,?,?)
    """, (msg_uuid, conv["id"], g.user_id, user["id"], body))
    db.commit()

    row = db.execute("""
        SELECT m.uuid, m.body, m.created_at, m.is_read,
               u.username as sender_username, u.uuid as sender_uuid,
               p.avatar_url as sender_avatar
        FROM messages m
        JOIN users u ON u.id = m.sender_id
        JOIN profiles p ON p.user_id = u.id
        WHERE m.uuid=?
    """, (msg_uuid,)).fetchone()
    db.close()
    return jsonify({"message": dict(row)}), 201


# ── GET /api/messages/unread/count — unread count ────────────────────────────
@messages_bp.route("/unread/count", methods=["GET"])
@require_auth
def unread_count():
    db    = get_db()
    count = db.execute(
        "SELECT COUNT(*) FROM messages WHERE receiver_id=? AND is_read=0",
        (g.user_id,)
    ).fetchone()[0]
    db.close()
    return jsonify({"unread": count}), 200


def _get_or_create_conv(db, user1_id, user2_id):
    lo, hi = min(user1_id, user2_id), max(user1_id, user2_id)
    conv = db.execute(
        "SELECT * FROM conversations WHERE user1_id=? AND user2_id=?", (lo, hi)
    ).fetchone()
    if not conv:
        db.execute("INSERT INTO conversations (user1_id, user2_id) VALUES (?,?)", (lo, hi))
        db.commit()
        conv = db.execute(
            "SELECT * FROM conversations WHERE user1_id=? AND user2_id=?", (lo, hi)
        ).fetchone()
    return conv
