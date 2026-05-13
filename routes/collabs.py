import uuid as uuid_lib
from flask import Blueprint, request, jsonify, g
from db.database import get_db
from middleware.guards import require_auth

collabs_bp = Blueprint("collabs", __name__, url_prefix="/api/collabs")

@collabs_bp.route("", methods=["POST"])
@require_auth
def create_collab():
    if g.user_role != "artist":
        return jsonify({"error": "Only artists can post collab requests"}), 403
    data          = request.get_json(silent=True) or {}
    title         = (data.get("title") or "").strip()
    desc          = (data.get("description") or "").strip()
    genre         = (data.get("genre") or "").strip()
    roles         = (data.get("looking_for") or "").strip()
    budget        = (data.get("budget") or "Free").strip()
    budget_amount = int(data.get("budget_amount") or 0)

    if not title: return jsonify({"error": "Title required"}), 422
    if not desc:  return jsonify({"error": "Description required"}), 422

    db  = get_db()
    cur = db.execute("""
        INSERT INTO collabs (uuid, user_id, title, description, genre, looking_for, status, budget, budget_amount)
        VALUES (?,?,?,?,?,?,'open',?,?)
    """, (str(uuid_lib.uuid4()), g.user_id, title, desc, genre, roles, budget, budget_amount))
    collab_id = cur.lastrowid
    db.commit()
    row = db.execute("""
        SELECT c.*, u.username, p.display_name, p.avatar_url, p.genre as artist_genre,
               (SELECT COUNT(*) FROM collab_responses cr WHERE cr.collab_id=c.id) as response_count
        FROM collabs c JOIN users u ON u.id=c.user_id JOIN profiles p ON p.user_id=u.id
        WHERE c.id=?
    """, (collab_id,)).fetchone()
    db.close()
    return jsonify({"message": "Collab posted!", "collab": _crow(row)}), 201


@collabs_bp.route("", methods=["GET"])
def list_collabs():
    genre  = request.args.get("genre","").strip()
    page   = max(1, request.args.get("page", 1, type=int))
    limit  = min(50, request.args.get("limit", 20, type=int))
    offset = (page-1)*limit

    cond = ["c.status='open'"]; params = []
    if genre: cond.append("c.genre=?"); params.append(genre)
    where = " AND ".join(cond)

    db   = get_db()
    rows = db.execute(f"""
        SELECT c.*, u.username, p.display_name, p.avatar_url, p.genre as artist_genre,
               (SELECT COUNT(*) FROM collab_responses cr WHERE cr.collab_id=c.id) as response_count
        FROM collabs c JOIN users u ON u.id=c.user_id JOIN profiles p ON p.user_id=u.id
        WHERE {where} ORDER BY c.created_at DESC LIMIT ? OFFSET ?
    """, params+[limit,offset]).fetchall()
    total = db.execute(f"SELECT COUNT(*) FROM collabs c WHERE {where}", params).fetchone()[0]
    db.close()
    return jsonify({"collabs":[_crow(r) for r in rows],"total":total,"page":page}), 200


@collabs_bp.route("/<collab_uuid>", methods=["GET"])
def get_collab(collab_uuid):
    db  = get_db()
    row = db.execute("""
        SELECT c.*, u.username, p.display_name, p.avatar_url, p.genre as artist_genre,
               (SELECT COUNT(*) FROM collab_responses cr WHERE cr.collab_id=c.id) as response_count
        FROM collabs c JOIN users u ON u.id=c.user_id JOIN profiles p ON p.user_id=u.id
        WHERE c.uuid=?
    """, (collab_uuid,)).fetchone()
    if not row: db.close(); return jsonify({"error":"Not found"}), 404

    responses = db.execute("""
        SELECT cr.*, u.username, p.display_name, p.avatar_url, p.genre as artist_genre
        FROM collab_responses cr
        JOIN users u ON u.id=cr.user_id JOIN profiles p ON p.user_id=u.id
        WHERE cr.collab_id=?
        ORDER BY cr.created_at DESC
    """, (row["id"],)).fetchall()
    db.close()
    return jsonify({"collab":_crow(row), "responses":[_rrow(r) for r in responses]}), 200


@collabs_bp.route("/<collab_uuid>/respond", methods=["POST"])
@require_auth
def respond_collab(collab_uuid):
    if g.user_role != "artist":
        return jsonify({"error": "Only artists can respond"}), 403
    data    = request.get_json(silent=True) or {}
    message = (data.get("message") or "").strip()
    role    = (data.get("role") or "").strip()
    if not message: return jsonify({"error": "Message required"}), 422

    db     = get_db()
    collab = db.execute("SELECT * FROM collabs WHERE uuid=?", (collab_uuid,)).fetchone()
    if not collab: db.close(); return jsonify({"error":"Not found"}), 404
    if collab["user_id"] == g.user_id:
        db.close(); return jsonify({"error":"Cannot respond to your own collab"}), 400
    if db.execute("SELECT 1 FROM collab_responses WHERE collab_id=? AND user_id=?",
                  (collab["id"], g.user_id)).fetchone():
        db.close(); return jsonify({"error":"Already responded"}), 409

    cur = db.execute("""
        INSERT INTO collab_responses (uuid, collab_id, user_id, message, role_offered)
        VALUES (?,?,?,?,?)
    """, (str(uuid_lib.uuid4()), collab["id"], g.user_id, message, role))
    resp_id = cur.lastrowid
    db.commit()
    row = db.execute("""
        SELECT cr.*, u.username, p.display_name, p.avatar_url, p.genre as artist_genre
        FROM collab_responses cr
        JOIN users u ON u.id=cr.user_id JOIN profiles p ON p.user_id=u.id
        WHERE cr.id=?
    """, (resp_id,)).fetchone()
    db.close()
    return jsonify({"message":"Response sent!","response":_rrow(row)}), 201


@collabs_bp.route("/<collab_uuid>", methods=["PATCH"])
@require_auth
def update_collab(collab_uuid):
    db     = get_db()
    collab = db.execute("SELECT * FROM collabs WHERE uuid=? AND user_id=?",
                        (collab_uuid, g.user_id)).fetchone()
    if not collab: db.close(); return jsonify({"error":"Not found"}), 404
    data   = request.get_json(silent=True) or {}
    status = data.get("status", "open")
    db.execute("UPDATE collabs SET status=? WHERE uuid=?", (status, collab_uuid))
    db.commit(); db.close()
    return jsonify({"message": f"Collab {status}"}), 200


@collabs_bp.route("/<collab_uuid>", methods=["DELETE"])
@require_auth
def delete_collab(collab_uuid):
    db = get_db()
    db.execute("DELETE FROM collabs WHERE uuid=? AND user_id=?", (collab_uuid, g.user_id))
    db.commit(); db.close()
    return jsonify({"message":"Deleted"}), 200


def _crow(r):
    keys = r.keys()
    return {
        "id":            r["uuid"],
        "title":         r["title"],
        "description":   r["description"],
        "genre":         r["genre"],
        "looking_for":   r["looking_for"] if "looking_for" in keys else "",
        "budget":        r["budget"] if "budget" in keys else "Free",
        "budget_amount": r["budget_amount"] if "budget_amount" in keys else 0,
        "status":        r["status"] if "status" in keys else "open",
        "created_at":    r["created_at"],
        "artist":        r["username"],
        "display_name":  r["display_name"],
        "avatar_url":    r["avatar_url"],
        "artist_genre":  r["artist_genre"],
        "response_count":r["response_count"] if "response_count" in keys else 0,
    }

def _rrow(r):
    keys = r.keys()
    return {
        "id":           r["uuid"] if "uuid" in keys else str(r["id"]),
        "message":      r["message"],
        "role_offered": r["role_offered"] if "role_offered" in keys else "",
        "created_at":   r["created_at"],
        "artist":       r["username"],
        "display_name": r["display_name"],
        "avatar_url":   r["avatar_url"],
        "artist_genre": r["artist_genre"],
    }
