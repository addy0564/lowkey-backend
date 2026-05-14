import uuid as uuid_lib
from flask import Blueprint, request, jsonify, g
from db.database import get_db
from middleware.guards import require_auth

notifs_bp = Blueprint("notifications", __name__, url_prefix="/api/notifications")

# ── GET /api/notifications ───────────────────────────────────────────────────
@notifs_bp.route("", methods=["GET"])
@require_auth
def get_notifications():
    db   = get_db()
    rows = db.execute("""
        SELECT * FROM notifications
        WHERE user_id=?
        ORDER BY created_at DESC LIMIT 30
    """, (g.user_id,)).fetchall()
    unread = db.execute(
        "SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0",
        (g.user_id,)
    ).fetchone()[0]
    db.close()
    return jsonify({"notifications":[dict(r) for r in rows],"unread":unread}), 200

# ── POST /api/notifications/read — mark all read ─────────────────────────────
@notifs_bp.route("/read", methods=["POST"])
@require_auth
def mark_read():
    db = get_db()
    db.execute("UPDATE notifications SET is_read=1 WHERE user_id=?", (g.user_id,))
    db.commit(); db.close()
    return jsonify({"message":"All marked read"}), 200

# ── POST /api/notifications/read/:uuid — mark one read ───────────────────────
@notifs_bp.route("/read/<notif_uuid>", methods=["POST"])
@require_auth
def mark_one_read(notif_uuid):
    db = get_db()
    db.execute("UPDATE notifications SET is_read=1 WHERE uuid=? AND user_id=?",
               (notif_uuid, g.user_id))
    db.commit(); db.close()
    return jsonify({"message":"Marked read"}), 200

# ── DELETE /api/notifications/:uuid ──────────────────────────────────────────
@notifs_bp.route("/<notif_uuid>", methods=["DELETE"])
@require_auth
def delete_notif(notif_uuid):
    db = get_db()
    db.execute("DELETE FROM notifications WHERE uuid=? AND user_id=?",
               (notif_uuid, g.user_id))
    db.commit(); db.close()
    return jsonify({"message":"Deleted"}), 200

# ── GET /api/notifications/unread/count ──────────────────────────────────────
@notifs_bp.route("/unread/count", methods=["GET"])
@require_auth
def unread_count():
    db    = get_db()
    count = db.execute(
        "SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0",
        (g.user_id,)
    ).fetchone()[0]
    db.close()
    return jsonify({"unread": count}), 200


def create_notification(db, user_id, notif_type, message, link_id=None):
    """Helper to create a notification — call from other routes."""
    try:
        db.execute("""
            INSERT INTO notifications (uuid, user_id, type, message, link_id)
            VALUES (?,?,?,?,?)
        """, (str(uuid_lib.uuid4()), user_id, notif_type, message, link_id))
    except Exception:
        pass  # Never break the main action due to notification failure
