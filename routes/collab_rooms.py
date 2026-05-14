import uuid as uuid_lib
from flask import Blueprint, request, jsonify, g
from db.database import get_db
from middleware.guards import require_auth

rooms_bp = Blueprint("collab_rooms", __name__, url_prefix="/api/collab-rooms")

# ── POST /api/collab-rooms — create or get room with another artist ───────────
@rooms_bp.route("", methods=["POST"])
@require_auth
def get_or_create_room():
    data     = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    title    = (data.get("title") or "Untitled Collab").strip()
    if not username:
        return jsonify({"error": "Username required"}), 422

    db   = get_db()
    user = db.execute("SELECT * FROM users WHERE username=? COLLATE NOCASE",
                      (username,)).fetchone()
    if not user:
        db.close(); return jsonify({"error": "Artist not found"}), 404
    if user["id"] == g.user_id:
        db.close(); return jsonify({"error": "Cannot collab with yourself"}), 400

    # Must be connected
    friendship = db.execute("""
        SELECT * FROM friend_requests
        WHERE status='accepted'
        AND ((sender_id=? AND receiver_id=?) OR (sender_id=? AND receiver_id=?))
    """, (g.user_id, user["id"], user["id"], g.user_id)).fetchone()
    if not friendship:
        db.close(); return jsonify({"error": "You must be connected to open a collab room"}), 403

    lo, hi = min(g.user_id, user["id"]), max(g.user_id, user["id"])
    room = db.execute("SELECT * FROM collab_rooms WHERE artist1_id=? AND artist2_id=?",
                      (lo, hi)).fetchone()
    if not room:
        db.execute("""INSERT INTO collab_rooms (uuid, artist1_id, artist2_id, title)
                      VALUES (?,?,?,?)""",
                   (str(uuid_lib.uuid4()), lo, hi, title))
        db.commit()
        room = db.execute("SELECT * FROM collab_rooms WHERE artist1_id=? AND artist2_id=?",
                          (lo, hi)).fetchone()

    db.close()
    return jsonify({"room": _rroom(room, db=get_db())}), 200


# ── GET /api/collab-rooms — list my rooms ────────────────────────────────────
@rooms_bp.route("", methods=["GET"])
@require_auth
def list_rooms():
    db   = get_db()
    rows = db.execute("""
        SELECT cr.*,
               u1.username as artist1_name, p1.avatar_url as artist1_av,
               u2.username as artist2_name, p2.avatar_url as artist2_av
        FROM collab_rooms cr
        JOIN users u1 ON u1.id=cr.artist1_id
        JOIN users u2 ON u2.id=cr.artist2_id
        JOIN profiles p1 ON p1.user_id=cr.artist1_id
        JOIN profiles p2 ON p2.user_id=cr.artist2_id
        WHERE cr.artist1_id=? OR cr.artist2_id=?
        ORDER BY cr.created_at DESC
    """, (g.user_id, g.user_id)).fetchall()
    db.close()
    return jsonify({"rooms": [_rroom_list(r, g.user_id) for r in rows]}), 200


# ── GET /api/collab-rooms/:uuid — full room data ──────────────────────────────
@rooms_bp.route("/<room_uuid>", methods=["GET"])
@require_auth
def get_room(room_uuid):
    db   = get_db()
    room = db.execute("SELECT * FROM collab_rooms WHERE uuid=?", (room_uuid,)).fetchone()
    if not room:
        db.close(); return jsonify({"error": "Room not found"}), 404
    if g.user_id not in (room["artist1_id"], room["artist2_id"]):
        db.close(); return jsonify({"error": "Not your room"}), 403

    notes = db.execute("""
        SELECT n.*, u.username FROM collab_room_notes n
        JOIN users u ON u.id=n.user_id
        WHERE n.room_id=? ORDER BY n.created_at ASC
    """, (room["id"],)).fetchall()

    checklist = db.execute("""
        SELECT c.*, u.username as created_by_name FROM collab_room_checklist c
        JOIN users u ON u.id=c.created_by
        WHERE c.room_id=? ORDER BY c.created_at ASC
    """, (room["id"],)).fetchall()

    files = db.execute("""
        SELECT f.*, u.username FROM collab_room_files f
        JOIN users u ON u.id=f.user_id
        WHERE f.room_id=? ORDER BY f.created_at ASC
    """, (room["id"],)).fetchall()

    # Get partner info
    partner_id = room["artist2_id"] if g.user_id == room["artist1_id"] else room["artist1_id"]
    partner    = db.execute("""
        SELECT u.username, p.display_name, p.avatar_url
        FROM users u JOIN profiles p ON p.user_id=u.id WHERE u.id=?
    """, (partner_id,)).fetchone()

    db.close()
    return jsonify({
        "room":      dict(room),
        "partner":   dict(partner),
        "notes":     [dict(n) for n in notes],
        "checklist": [dict(c) for c in checklist],
        "files":     [dict(f) for f in files],
    }), 200


# ── PATCH /api/collab-rooms/:uuid — update title ─────────────────────────────
@rooms_bp.route("/<room_uuid>", methods=["PATCH"])
@require_auth
def update_room(room_uuid):
    db   = get_db()
    room = db.execute("SELECT * FROM collab_rooms WHERE uuid=?", (room_uuid,)).fetchone()
    if not room or g.user_id not in (room["artist1_id"], room["artist2_id"]):
        db.close(); return jsonify({"error": "Not found"}), 404
    data  = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    if title:
        db.execute("UPDATE collab_rooms SET title=? WHERE uuid=?", (title, room_uuid))
        db.commit()
    db.close()
    return jsonify({"message": "Updated"}), 200


# ── POST /api/collab-rooms/:uuid/notes ───────────────────────────────────────
@rooms_bp.route("/<room_uuid>/notes", methods=["POST"])
@require_auth
def add_note(room_uuid):
    db   = get_db()
    room = db.execute("SELECT * FROM collab_rooms WHERE uuid=?", (room_uuid,)).fetchone()
    if not room or g.user_id not in (room["artist1_id"], room["artist2_id"]):
        db.close(); return jsonify({"error": "Not found"}), 404
    data = request.get_json(silent=True) or {}
    body = (data.get("body") or "").strip()
    if not body: db.close(); return jsonify({"error": "Body required"}), 422
    uid  = str(uuid_lib.uuid4())
    db.execute("INSERT INTO collab_room_notes (uuid,room_id,user_id,body) VALUES (?,?,?,?)",
               (uid, room["id"], g.user_id, body))
    db.commit()
    row = db.execute("""
        SELECT n.*, u.username FROM collab_room_notes n
        JOIN users u ON u.id=n.user_id WHERE n.uuid=?
    """, (uid,)).fetchone()
    db.close()
    return jsonify({"note": dict(row)}), 201


# ── DELETE /api/collab-rooms/:uuid/notes/:nid ────────────────────────────────
@rooms_bp.route("/<room_uuid>/notes/<note_uuid>", methods=["DELETE"])
@require_auth
def delete_note(room_uuid, note_uuid):
    db = get_db()
    db.execute("DELETE FROM collab_room_notes WHERE uuid=? AND user_id=?",
               (note_uuid, g.user_id))
    db.commit(); db.close()
    return jsonify({"message": "Deleted"}), 200


# ── POST /api/collab-rooms/:uuid/checklist ───────────────────────────────────
@rooms_bp.route("/<room_uuid>/checklist", methods=["POST"])
@require_auth
def add_checklist(room_uuid):
    db   = get_db()
    room = db.execute("SELECT * FROM collab_rooms WHERE uuid=?", (room_uuid,)).fetchone()
    if not room or g.user_id not in (room["artist1_id"], room["artist2_id"]):
        db.close(); return jsonify({"error": "Not found"}), 404
    data  = request.get_json(silent=True) or {}
    label = (data.get("label") or "").strip()
    if not label: db.close(); return jsonify({"error": "Label required"}), 422
    uid = str(uuid_lib.uuid4())
    db.execute("INSERT INTO collab_room_checklist (uuid,room_id,label,created_by) VALUES (?,?,?,?)",
               (uid, room["id"], label, g.user_id))
    db.commit()
    row = db.execute("""
        SELECT c.*, u.username as created_by_name FROM collab_room_checklist c
        JOIN users u ON u.id=c.created_by WHERE c.uuid=?
    """, (uid,)).fetchone()
    db.close()
    return jsonify({"item": dict(row)}), 201


# ── PATCH /api/collab-rooms/:uuid/checklist/:cid — toggle done ───────────────
@rooms_bp.route("/<room_uuid>/checklist/<item_uuid>", methods=["PATCH"])
@require_auth
def toggle_checklist(room_uuid, item_uuid):
    db   = get_db()
    item = db.execute("SELECT * FROM collab_room_checklist WHERE uuid=?",
                      (item_uuid,)).fetchone()
    if not item: db.close(); return jsonify({"error": "Not found"}), 404
    new_done = 0 if item["done"] else 1
    db.execute("UPDATE collab_room_checklist SET done=? WHERE uuid=?", (new_done, item_uuid))
    db.commit(); db.close()
    return jsonify({"done": bool(new_done)}), 200


# ── DELETE /api/collab-rooms/:uuid/checklist/:cid ────────────────────────────
@rooms_bp.route("/<room_uuid>/checklist/<item_uuid>", methods=["DELETE"])
@require_auth
def delete_checklist(room_uuid, item_uuid):
    db = get_db()
    db.execute("DELETE FROM collab_room_checklist WHERE uuid=?", (item_uuid,))
    db.commit(); db.close()
    return jsonify({"message": "Deleted"}), 200


# ── POST /api/collab-rooms/:uuid/files ───────────────────────────────────────
@rooms_bp.route("/<room_uuid>/files", methods=["POST"])
@require_auth
def add_file(room_uuid):
    db   = get_db()
    room = db.execute("SELECT * FROM collab_rooms WHERE uuid=?", (room_uuid,)).fetchone()
    if not room or g.user_id not in (room["artist1_id"], room["artist2_id"]):
        db.close(); return jsonify({"error": "Not found"}), 404
    data  = request.get_json(silent=True) or {}
    label = (data.get("label") or "").strip()
    url   = (data.get("url") or "").strip()
    if not label or not url:
        db.close(); return jsonify({"error": "Label and URL required"}), 422
    uid = str(uuid_lib.uuid4())
    db.execute("INSERT INTO collab_room_files (uuid,room_id,user_id,label,url) VALUES (?,?,?,?,?)",
               (uid, room["id"], g.user_id, label, url))
    db.commit()
    row = db.execute("""
        SELECT f.*, u.username FROM collab_room_files f
        JOIN users u ON u.id=f.user_id WHERE f.uuid=?
    """, (uid,)).fetchone()
    db.close()
    return jsonify({"file": dict(row)}), 201


# ── DELETE /api/collab-rooms/:uuid/files/:fid ────────────────────────────────
@rooms_bp.route("/<room_uuid>/files/<file_uuid>", methods=["DELETE"])
@require_auth
def delete_file(room_uuid, file_uuid):
    db = get_db()
    db.execute("DELETE FROM collab_room_files WHERE uuid=? AND user_id=?",
               (file_uuid, g.user_id))
    db.commit(); db.close()
    return jsonify({"message": "Deleted"}), 200


def _rroom(room, db=None):
    return {"id": room["uuid"], "title": room["title"],
            "status": room["status"], "created_at": room["created_at"]}

def _rroom_list(r, my_id):
    is_artist1 = r["artist1_id"] == my_id
    partner    = r["artist2_name"] if is_artist1 else r["artist1_name"]
    partner_av = r["artist2_av"]   if is_artist1 else r["artist1_av"]
    return {"id": r["uuid"], "title": r["title"], "status": r["status"],
            "created_at": r["created_at"], "partner": partner, "partner_av": partner_av}
