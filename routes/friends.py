import uuid as uuid_lib
from flask import Blueprint, request, jsonify, g
from db.database import get_db
from middleware.guards import require_auth
from routes.notifications import create_notification

friends_bp = Blueprint("friends", __name__, url_prefix="/api/friends")

# ── POST /api/friends/request/:username — send friend request ────────────────
@friends_bp.route("/request/<username>", methods=["POST"])
@require_auth
def send_request(username):
    if g.user_role != "artist":
        return jsonify({"error": "Only artists can send friend requests"}), 403
    db   = get_db()
    user = db.execute("SELECT * FROM users WHERE username=? COLLATE NOCASE", (username,)).fetchone()
    if not user:
        db.close(); return jsonify({"error": "User not found"}), 404
    if user["id"] == g.user_id:
        db.close(); return jsonify({"error": "You cannot add yourself"}), 400
    if user["role"] != "artist":
        db.close(); return jsonify({"error": "You can only connect with other artists"}), 400

    # Check existing
    existing = db.execute("""
        SELECT * FROM friend_requests
        WHERE (sender_id=? AND receiver_id=?) OR (sender_id=? AND receiver_id=?)
    """, (g.user_id, user["id"], user["id"], g.user_id)).fetchone()

    if existing:
        if existing["status"] == "accepted":
            db.close(); return jsonify({"error": "Already connected"}), 409
        if existing["status"] == "pending":
            db.close(); return jsonify({"error": "Request already sent"}), 409
        # If declined, allow re-send
        db.execute("DELETE FROM friend_requests WHERE id=?", (existing["id"],))

    req_uuid = str(uuid_lib.uuid4())
    db.execute(
        "INSERT INTO friend_requests (uuid, sender_id, receiver_id) VALUES (?,?,?)",
        (req_uuid, g.user_id, user["id"])
    )
    me = db.execute("SELECT username FROM users WHERE id=?", (g.user_id,)).fetchone()
    create_notification(db, user["id"], "connect_request",
        f"@{me['username']} wants to connect with you!", g.user_id)
    db.commit(); db.close()
    return jsonify({"message": f"Friend request sent to @{username}"}), 201


# ── POST /api/friends/accept/:uuid — accept a request ────────────────────────
@friends_bp.route("/accept/<req_uuid>", methods=["POST"])
@require_auth
def accept_request(req_uuid):
    db  = get_db()
    req = db.execute(
        "SELECT * FROM friend_requests WHERE uuid=? AND receiver_id=? AND status='pending'",
        (req_uuid, g.user_id)
    ).fetchone()
    if not req:
        db.close(); return jsonify({"error": "Request not found"}), 404

    db.execute("UPDATE friend_requests SET status='accepted' WHERE uuid=?", (req_uuid,))
    # Notify the sender that request was accepted
    me = db.execute("SELECT username FROM users WHERE id=?", (g.user_id,)).fetchone()
    create_notification(db, req["sender_id"], "connect_accepted",
        f"@{me['username']} accepted your connection request!", g.user_id)
    db.commit(); db.close()
    return jsonify({"message": "Friend request accepted!"}), 200


# ── POST /api/friends/decline/:uuid — decline a request ──────────────────────
@friends_bp.route("/decline/<req_uuid>", methods=["POST"])
@require_auth
def decline_request(req_uuid):
    db  = get_db()
    req = db.execute(
        "SELECT * FROM friend_requests WHERE uuid=? AND receiver_id=? AND status='pending'",
        (req_uuid, g.user_id)
    ).fetchone()
    if not req:
        db.close(); return jsonify({"error": "Request not found"}), 404
    db.execute("UPDATE friend_requests SET status='declined' WHERE uuid=?", (req_uuid,))
    db.commit(); db.close()
    return jsonify({"message": "Request declined"}), 200


# ── DELETE /api/friends/:username — unfriend ─────────────────────────────────
@friends_bp.route("/<username>", methods=["DELETE"])
@require_auth
def unfriend(username):
    db   = get_db()
    user = db.execute("SELECT * FROM users WHERE username=? COLLATE NOCASE", (username,)).fetchone()
    if not user:
        db.close(); return jsonify({"error": "User not found"}), 404
    db.execute("""
        DELETE FROM friend_requests
        WHERE status='accepted'
        AND ((sender_id=? AND receiver_id=?) OR (sender_id=? AND receiver_id=?))
    """, (g.user_id, user["id"], user["id"], g.user_id))
    db.commit(); db.close()
    return jsonify({"message": f"Unfriended @{username}"}), 200


# ── GET /api/friends — list my friends ───────────────────────────────────────
@friends_bp.route("", methods=["GET"])
@require_auth
def list_friends():
    db   = get_db()
    rows = db.execute("""
        SELECT u.uuid, u.username, u.role,
               p.display_name, p.avatar_url, p.genre,
               fr.uuid as req_uuid
        FROM friend_requests fr
        JOIN users u ON u.id = CASE
            WHEN fr.sender_id=? THEN fr.receiver_id
            ELSE fr.sender_id END
        JOIN profiles p ON p.user_id = u.id
        WHERE (fr.sender_id=? OR fr.receiver_id=?) AND fr.status='accepted'
        ORDER BY u.username
    """, (g.user_id, g.user_id, g.user_id)).fetchall()
    db.close()
    return jsonify({"friends": [dict(r) for r in rows]}), 200


# ── GET /api/friends/requests — pending requests received ────────────────────
@friends_bp.route("/requests", methods=["GET"])
@require_auth
def pending_requests():
    db   = get_db()
    rows = db.execute("""
        SELECT fr.uuid, fr.created_at,
               u.uuid as user_uuid, u.username,
               p.display_name, p.avatar_url, p.genre
        FROM friend_requests fr
        JOIN users u ON u.id = fr.sender_id
        JOIN profiles p ON p.user_id = u.id
        WHERE fr.receiver_id=? AND fr.status='pending'
        ORDER BY fr.created_at DESC
    """, (g.user_id,)).fetchall()
    db.close()
    return jsonify({"requests": [dict(r) for r in rows]}), 200


# ── GET /api/friends/status/:username — check connection status ───────────────
@friends_bp.route("/status/<username>", methods=["GET"])
@require_auth
def friend_status(username):
    db   = get_db()
    user = db.execute("SELECT * FROM users WHERE username=? COLLATE NOCASE", (username,)).fetchone()
    if not user:
        db.close(); return jsonify({"status": "none"}), 200
    row = db.execute("""
        SELECT * FROM friend_requests
        WHERE (sender_id=? AND receiver_id=?) OR (sender_id=? AND receiver_id=?)
    """, (g.user_id, user["id"], user["id"], g.user_id)).fetchone()
    db.close()
    if not row:
        return jsonify({"status": "none"}), 200
    return jsonify({
        "status":   row["status"],
        "req_uuid": row["uuid"],
        "i_sent":   row["sender_id"] == g.user_id
    }), 200
