import os, uuid as uuid_lib
from flask import Blueprint, request, jsonify, g, current_app, send_from_directory
from db.database import get_db
from middleware.guards import require_auth, require_role
from routes.notifications import create_notification

tracks_bp = Blueprint("tracks", __name__, url_prefix="/api/tracks")

ALLOWED_AUDIO = {
    "audio/mpeg","audio/mp3","audio/wav","audio/wave",
    "audio/ogg","audio/flac","audio/x-flac","audio/aac",
    "audio/mp4","audio/x-m4a"
}
ALLOWED_IMG  = {"image/jpeg","image/png","image/webp"}
MAX_TRACK    = 500 * 1024 * 1024   # 500 MB
MAX_COVER    = 5  * 1024 * 1024   # 5 MB

# ── POST /api/tracks ──────────────────────────────────────────────────────────
@tracks_bp.route("", methods=["POST"])
@require_auth
def upload_track():
    if g.user_role != "artist":
        return jsonify({"error": "Only artists can upload tracks"}), 403
    if "audio" not in request.files:
        return jsonify({"error": "No audio file (field: 'audio')"}), 400

    audio = request.files["audio"]
    title        = (request.form.get("title") or "").strip()
    genre        = (request.form.get("genre") or "").strip()
    desc         = (request.form.get("description") or "").strip()
    vibe         = (request.form.get("vibe") or "").strip()
    collab_with  = (request.form.get("collab_with") or "").strip()

    if not title:
        return jsonify({"error": "Track title is required"}), 422

    ct = audio.content_type or ""
    if not (ct.startswith("audio/") or ct in ALLOWED_AUDIO):
        return jsonify({"error": "Only audio files allowed"}), 415

    audio.seek(0,2); size = audio.tell(); audio.seek(0)
    if size > MAX_TRACK:
        return jsonify({"error": "File too large (max 500 MB)"}), 413

    # Save audio
    ext       = audio.filename.rsplit(".",1)[-1].lower() if "." in audio.filename else "mp3"
    fname     = f"{uuid_lib.uuid4().hex}.{ext}"
    audio_dir = os.path.join(current_app.root_path, "uploads", "tracks")
    os.makedirs(audio_dir, exist_ok=True)
    audio.save(os.path.join(audio_dir, fname))
    audio_url = f"/uploads/tracks/{fname}"

    # Save cover art (optional)
    cover_url = None
    if "cover" in request.files:
        cover = request.files["cover"]
        if cover and cover.content_type in ALLOWED_IMG:
            cover.seek(0,2); csz = cover.tell(); cover.seek(0)
            if csz <= MAX_COVER:
                cext     = cover.content_type.split("/")[-1].replace("jpeg","jpg")
                cfname   = f"{uuid_lib.uuid4().hex}.{cext}"
                cover_dir = os.path.join(current_app.root_path, "uploads", "covers")
                os.makedirs(cover_dir, exist_ok=True)
                cover.save(os.path.join(cover_dir, cfname))
                cover_url = f"/uploads/covers/{cfname}"

    db  = get_db()
    # Validate collab_with if provided
    collab_user_id = None
    if collab_with:
        cu = db.execute("SELECT id FROM users WHERE username=? COLLATE NOCASE",(collab_with,)).fetchone()
        if cu: collab_user_id = cu["id"]

    track_uuid = str(uuid_lib.uuid4())
    cur = db.execute(
        """INSERT INTO tracks (uuid,user_id,title,genre,description,audio_url,cover_url,file_size,vibe,collab_with)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (track_uuid, g.user_id, title, genre, desc, audio_url, cover_url, size, vibe, collab_with or None)
    )
    track_id = cur.lastrowid
    db.execute("UPDATE profiles SET track_count=track_count+1 WHERE user_id=?", (g.user_id,))
    db.commit()

    track = db.execute("SELECT * FROM tracks WHERE id=?", (track_id,)).fetchone()
    user  = db.execute("SELECT username FROM users WHERE id=?", (g.user_id,)).fetchone()
    db.close()
    return jsonify({"message":"Track uploaded!","track":_tr(track,user["username"])}), 201


# ── POST /api/tracks/:uuid/cover — update cover art only ─────────────────────
@tracks_bp.route("/<track_uuid>/cover", methods=["POST"])
@require_auth
def update_cover(track_uuid):
    if "cover" not in request.files:
        return jsonify({"error": "No cover file (field: 'cover')"}), 400
    db    = get_db()
    track = db.execute("SELECT * FROM tracks WHERE uuid=? AND user_id=?",
                       (track_uuid, g.user_id)).fetchone()
    if not track:
        db.close(); return jsonify({"error": "Track not found or not yours"}), 404

    cover = request.files["cover"]
    if cover.content_type not in ALLOWED_IMG:
        db.close(); return jsonify({"error": "Only JPEG, PNG or WebP allowed"}), 415
    cover.seek(0,2); sz = cover.tell(); cover.seek(0)
    if sz > MAX_COVER:
        db.close(); return jsonify({"error": "Cover too large (max 5 MB)"}), 413

    cext      = cover.content_type.split("/")[-1].replace("jpeg","jpg")
    cfname    = f"{uuid_lib.uuid4().hex}.{cext}"
    cover_dir = os.path.join(current_app.root_path,"uploads","covers")
    os.makedirs(cover_dir, exist_ok=True)
    cover.save(os.path.join(cover_dir, cfname))
    cover_url = f"/uploads/covers/{cfname}"

    db.execute("UPDATE tracks SET cover_url=? WHERE uuid=?", (cover_url, track_uuid))
    db.commit(); db.close()
    return jsonify({"message":"Cover updated","cover_url":cover_url}), 200


# ── GET /api/tracks ───────────────────────────────────────────────────────────
@tracks_bp.route("", methods=["GET"])
def list_tracks():
    page  = max(1, request.args.get("page",1,type=int))
    limit = min(50, request.args.get("limit",20,type=int))
    offset = (page-1)*limit
    genre = request.args.get("genre","").strip()
    q     = request.args.get("q","").strip()
    vibe  = request.args.get("vibe","").strip()

    cond   = ["t.is_active=1"]; params = []
    if genre: cond.append("t.genre=?"); params.append(genre)
    if vibe:  cond.append("t.vibe=?");  params.append(vibe)
    if q:     cond.append("(t.title LIKE ? OR u.username LIKE ?)"); params+=[f"%{q}%",f"%{q}%"]
    where = " AND ".join(cond)

    db   = get_db()
    rows = db.execute(f"""
        SELECT t.*,u.username FROM tracks t
        JOIN users u ON u.id=t.user_id
        WHERE {where} ORDER BY t.created_at DESC LIMIT ? OFFSET ?
    """, params+[limit,offset]).fetchall()
    total = db.execute(f"""
        SELECT COUNT(*) FROM tracks t JOIN users u ON u.id=t.user_id WHERE {where}
    """, params).fetchone()[0]
    db.close()
    return jsonify({"tracks":[_tr(r,r["username"]) for r in rows],"total":total,"page":page,"limit":limit}), 200


# ── GET /api/tracks/artist/:username ──────────────────────────────────────────
@tracks_bp.route("/artist/<username>", methods=["GET"])
def artist_tracks(username):
    page  = max(1, request.args.get("page",1,type=int))
    limit = min(50, request.args.get("limit",20,type=int))
    offset = (page-1)*limit
    db   = get_db()
    user = db.execute("SELECT * FROM users WHERE username=? COLLATE NOCASE",(username,)).fetchone()
    if not user:
        db.close(); return jsonify({"error":"Artist not found"}), 404
    rows  = db.execute("""
        SELECT t.*,u.username FROM tracks t JOIN users u ON u.id=t.user_id
        WHERE t.user_id=? AND t.is_active=1 ORDER BY t.created_at DESC LIMIT ? OFFSET ?
    """,(user["id"],limit,offset)).fetchall()
    total = db.execute("SELECT COUNT(*) FROM tracks WHERE user_id=? AND is_active=1",(user["id"],)).fetchone()[0]
    db.close()
    return jsonify({"tracks":[_tr(r,r["username"]) for r in rows],"total":total,"page":page,"limit":limit}), 200




# ── GET /api/tracks/collabs/:username — get collab tracks ────────────────────
@tracks_bp.route("/collabs/<username>", methods=["GET"])
def collab_tracks(username):
    db   = get_db()
    user = db.execute("SELECT * FROM users WHERE username=? COLLATE NOCASE",(username,)).fetchone()
    if not user:
        db.close(); return jsonify({"error":"Artist not found"}), 404
    # Tracks where this user is uploader OR collab partner
    rows = db.execute("""
        SELECT t.*,u.username FROM tracks t JOIN users u ON u.id=t.user_id
        WHERE t.is_active=1
        AND (
            (t.user_id=? AND t.collab_with IS NOT NULL)
            OR (t.collab_with=?)
        )
        ORDER BY t.created_at DESC
    """,(user["id"], username)).fetchall()
    db.close()
    return jsonify({"tracks":[_tr(r,r["username"]) for r in rows]}), 200

# ── GET /api/tracks/:uuid ──────────────────────────────────────────────────────
@tracks_bp.route("/<track_uuid>", methods=["GET"])
def get_track(track_uuid):
    db  = get_db()
    row = db.execute("""
        SELECT t.*,u.username FROM tracks t JOIN users u ON u.id=t.user_id
        WHERE t.uuid=? AND t.is_active=1
    """,(track_uuid,)).fetchone()
    db.close()
    if not row: return jsonify({"error":"Track not found"}), 404
    return jsonify(_tr(row,row["username"])), 200


# ── POST /api/tracks/:uuid/play ───────────────────────────────────────────────
@tracks_bp.route("/<track_uuid>/play", methods=["POST"])
def increment_plays(track_uuid):
    db    = get_db()
    track = db.execute("SELECT id FROM tracks WHERE uuid=?",(track_uuid,)).fetchone()
    if track:
        db.execute("UPDATE tracks SET play_count=play_count+1 WHERE uuid=?",(track_uuid,))
        db.execute("INSERT INTO play_history (track_id) VALUES (?)",(track["id"],))
        db.execute("DELETE FROM play_history WHERE played_at < datetime('now','-24 hours')")
        db.commit()
    db.close()
    return jsonify({"message":"Play recorded"}), 200


# ── POST /api/tracks/:uuid/like ───────────────────────────────────────────────
@tracks_bp.route("/<track_uuid>/like", methods=["POST"])
@require_auth
def like_track(track_uuid):
    db    = get_db()
    track = db.execute("SELECT * FROM tracks WHERE uuid=?",(track_uuid,)).fetchone()
    if not track:
        db.close(); return jsonify({"error":"Track not found"}), 404
    existing = db.execute("SELECT 1 FROM track_likes WHERE user_id=? AND track_id=?",
                          (g.user_id,track["id"])).fetchone()
    if existing:
        db.execute("DELETE FROM track_likes WHERE user_id=? AND track_id=?",(g.user_id,track["id"]))
        db.execute("UPDATE tracks SET like_count=MAX(0,like_count-1) WHERE id=?",(track["id"],))
        db.commit(); db.close()
        return jsonify({"message":"Unliked","liked":False}), 200
    db.execute("INSERT INTO track_likes (user_id,track_id) VALUES (?,?)",(g.user_id,track["id"]))
    db.execute("UPDATE tracks SET like_count=like_count+1 WHERE id=?",(track["id"],))
    # Notify track owner
    me = db.execute("SELECT username FROM users WHERE id=?", (g.user_id,)).fetchone()
    if track["user_id"] != g.user_id:
        msg = '@' + me['username'] + ' liked your track "' + track['title'] + '"'
        create_notification(db, track["user_id"], "like", msg, track["uuid"])
    db.commit(); db.close()
    return jsonify({"message":"Liked!","liked":True}), 200



# ── PATCH /api/tracks/:uuid — edit track details ─────────────────────────────
@tracks_bp.route("/<track_uuid>", methods=["PATCH"])
@require_auth
def edit_track(track_uuid):
    db    = get_db()
    track = db.execute("SELECT * FROM tracks WHERE uuid=? AND user_id=?",
                       (track_uuid, g.user_id)).fetchone()
    if not track:
        db.close(); return jsonify({"error": "Track not found or not yours"}), 404

    data  = request.get_json(silent=True) or {}
    allowed = {"title", "genre", "description", "vibe"}
    updates = {k: v for k, v in data.items() if k in allowed}

    if "title" in updates and not updates["title"].strip():
        db.close(); return jsonify({"error": "Title cannot be empty"}), 422
    if "description" in updates and len(updates["description"]) > 500:
        db.close(); return jsonify({"error": "Description max 500 chars"}), 422

    if not updates:
        db.close(); return jsonify({"error": "No valid fields provided"}), 400

    set_clause = ", ".join(f"{k}=?" for k in updates)
    values     = list(updates.values()) + [track_uuid]
    db.execute(f"UPDATE tracks SET {set_clause} WHERE uuid=?", values)
    db.commit()

    updated = db.execute("SELECT * FROM tracks WHERE uuid=?", (track_uuid,)).fetchone()
    user    = db.execute("SELECT username FROM users WHERE id=?", (g.user_id,)).fetchone()
    db.close()
    return jsonify({"message": "Track updated", "track": _tr(updated, user["username"])}), 200

# ── DELETE /api/tracks/:uuid ──────────────────────────────────────────────────
@tracks_bp.route("/<track_uuid>", methods=["DELETE"])
@require_auth
def delete_track(track_uuid):
    db    = get_db()
    track = db.execute("SELECT * FROM tracks WHERE uuid=? AND user_id=?",(track_uuid,g.user_id)).fetchone()
    if not track:
        db.close(); return jsonify({"error":"Track not found or not yours"}), 404
    db.execute("UPDATE tracks SET is_active=0 WHERE id=?",(track["id"],))
    db.execute("UPDATE profiles SET track_count=MAX(0,track_count-1) WHERE user_id=?",(g.user_id,))
    db.commit(); db.close()
    return jsonify({"message":"Track deleted"}), 200


# ── SERVE COVERS ──────────────────────────────────────────────────────────────
@tracks_bp.route("/cover/<filename>", methods=["GET"])
def serve_cover(filename):
    covers_dir = os.path.join(current_app.root_path,"uploads","covers")
    return send_from_directory(covers_dir, filename)


def _tr(t, username):
    return {
        "id":            t["uuid"],
        "title":         t["title"],
        "artist":        username,
        "genre":         t["genre"],
        "description":   t["description"],
        "audio_url":     t["audio_url"],
        "cover_url":     t["cover_url"] if t["cover_url"] else None,
        "vibe":          t["vibe"] if "vibe" in t.keys() else None,
        "collab_with":   t["collab_with"] if "collab_with" in t.keys() else None,
        "duration":      t["duration"]  if "duration"  in t.keys() else None,
        "play_count":    t["play_count"],
        "like_count":    t["like_count"],
        "comment_count": t["comment_count"] if "comment_count" in t.keys() else 0,
        "file_size":     t["file_size"],
        "created_at":    t["created_at"],
    }
