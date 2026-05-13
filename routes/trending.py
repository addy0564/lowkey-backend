from flask import Blueprint, jsonify, request
from db.database import get_db

trending_bp = Blueprint("trending", __name__, url_prefix="/api/trending")

# ── GET /api/trending — most played track in last hour ───────────────────────
@trending_bp.route("", methods=["GET"])
def get_trending():
    db = get_db()

    # Most played in last 1 hour
    row = db.execute("""
        SELECT t.uuid, t.title, t.audio_url, t.genre, t.description,
               t.play_count, t.like_count, t.comment_count,
               u.username as artist,
               p.avatar_url, p.display_name,
               COUNT(ph.id) as recent_plays
        FROM play_history ph
        JOIN tracks t ON t.id = ph.track_id
        JOIN users u ON u.id = t.user_id
        JOIN profiles p ON p.user_id = u.id
        WHERE ph.played_at >= datetime('now', '-1 hour')
          AND t.is_active = 1
        GROUP BY t.id
        ORDER BY recent_plays DESC
        LIMIT 1
    """).fetchone()

    # Fallback — most played track of all time
    if not row:
        row = db.execute("""
            SELECT t.uuid, t.title, t.audio_url, t.genre, t.description,
                   t.play_count, t.like_count, t.comment_count,
                   u.username as artist,
                   p.avatar_url, p.display_name,
                   t.play_count as recent_plays
            FROM tracks t
            JOIN users u ON u.id = t.user_id
            JOIN profiles p ON p.user_id = u.id
            WHERE t.is_active = 1
            ORDER BY t.play_count DESC
            LIMIT 1
        """).fetchone()

    db.close()

    if not row:
        return jsonify({"trending": None}), 200

    return jsonify({"trending": dict(row)}), 200


# ── GET /api/trending/top — top 5 tracks last hour ───────────────────────────
@trending_bp.route("/top", methods=["GET"])
def get_top_trending():
    limit = min(10, request.args.get("limit", 5, type=int))
    db    = get_db()

    rows = db.execute("""
        SELECT t.uuid, t.title, t.audio_url, t.genre,
               t.play_count, t.like_count, t.comment_count,
               u.username as artist, p.avatar_url, p.display_name,
               COUNT(ph.id) as recent_plays
        FROM play_history ph
        JOIN tracks t ON t.id = ph.track_id
        JOIN users u ON u.id = t.user_id
        JOIN profiles p ON p.user_id = u.id
        WHERE ph.played_at >= datetime('now', '-1 hour')
          AND t.is_active = 1
        GROUP BY t.id
        ORDER BY recent_plays DESC
        LIMIT ?
    """, (limit,)).fetchall()

    # Fallback to all-time if no recent plays
    if not rows:
        rows = db.execute("""
            SELECT t.uuid, t.title, t.audio_url, t.genre,
                   t.play_count, t.like_count, t.comment_count,
                   u.username as artist, p.avatar_url, p.display_name,
                   t.play_count as recent_plays
            FROM tracks t
            JOIN users u ON u.id = t.user_id
            JOIN profiles p ON p.user_id = u.id
            WHERE t.is_active = 1
            ORDER BY t.play_count DESC
            LIMIT ?
        """, (limit,)).fetchall()

    db.close()
    return jsonify({"trending": [dict(r) for r in rows]}), 200


# ── GET /api/stats — real platform stats ──────────────────────────────────────
@trending_bp.route("/stats", methods=["GET"])
def get_stats():
    from flask import Blueprint, request, jsonify
    db = get_db()

    artists  = db.execute("SELECT COUNT(*) FROM users WHERE role='artist'").fetchone()[0]
    fans     = db.execute("SELECT COUNT(*) FROM users WHERE role='fan'").fetchone()[0]
    tracks   = db.execute("SELECT COUNT(*) FROM tracks WHERE is_active=1").fetchone()[0]
    total_plays = db.execute("SELECT SUM(play_count) FROM tracks WHERE is_active=1").fetchone()[0] or 0
    genres   = db.execute("SELECT COUNT(DISTINCT genre) FROM tracks WHERE is_active=1 AND genre IS NOT NULL AND genre != ''").fetchone()[0]
    comments = db.execute("SELECT COUNT(*) FROM comments WHERE is_active=1").fetchone()[0]
    likes    = db.execute("SELECT SUM(like_count) FROM tracks WHERE is_active=1").fetchone()[0] or 0

    db.close()
    return jsonify({
        "artists":     artists,
        "fans":        fans,
        "total_users": artists + fans,
        "tracks":      tracks,
        "total_plays": total_plays,
        "genres":      genres,
        "comments":    comments,
        "likes":       likes,
    }), 200


# ── GET /api/dashboard — artist's own stats ───────────────────────────────────
from middleware.guards import require_auth as _require_auth
from flask import g as _g

@trending_bp.route("/dashboard", methods=["GET"])
@_require_auth
def artist_dashboard():
    db = get_db()

    # Basic profile stats
    profile = db.execute("""
        SELECT p.follower_count, p.following_count, p.track_count,
               p.display_name, p.genre, p.avatar_url
        FROM profiles p WHERE p.user_id=?
    """, (_g.user_id,)).fetchone()

    # All tracks with stats
    tracks = db.execute("""
        SELECT uuid, title, genre, play_count, like_count, comment_count,
               cover_url, created_at, is_active
        FROM tracks WHERE user_id=? AND is_active=1
        ORDER BY play_count DESC
    """, (_g.user_id,)).fetchall()

    # Total stats
    total_plays    = sum(t["play_count"]    for t in tracks)
    total_likes    = sum(t["like_count"]    for t in tracks)
    total_comments = sum(t["comment_count"] for t in tracks)

    # Plays in last 24 hours
    plays_24h = db.execute("""
        SELECT COUNT(*) FROM play_history ph
        JOIN tracks t ON t.id = ph.track_id
        WHERE t.user_id=? AND ph.played_at >= datetime('now', '-24 hours')
    """, (_g.user_id,)).fetchone()[0]

    # Plays in last 7 days — per day for chart
    plays_7d = db.execute("""
        SELECT date(ph.played_at) as day, COUNT(*) as plays
        FROM play_history ph
        JOIN tracks t ON t.id = ph.track_id
        WHERE t.user_id=? AND ph.played_at >= datetime('now', '-7 days')
        GROUP BY day ORDER BY day ASC
    """, (_g.user_id,)).fetchall()

    # Recent followers
    recent_followers = db.execute("""
        SELECT u.username, p.display_name, p.avatar_url, f.created_at
        FROM follows f
        JOIN users u ON u.id = f.follower_id
        JOIN profiles p ON p.user_id = u.id
        WHERE f.followee_id=?
        ORDER BY f.created_at DESC LIMIT 5
    """, (_g.user_id,)).fetchall()

    # Recent comments on my tracks
    recent_comments = db.execute("""
        SELECT c.body, c.created_at,
               u.username as commenter,
               t.title as track_title, t.uuid as track_id
        FROM comments c
        JOIN users u ON u.id = c.user_id
        JOIN tracks t ON t.id = c.track_id
        WHERE t.user_id=? AND c.is_active=1
        ORDER BY c.created_at DESC LIMIT 8
    """, (_g.user_id,)).fetchall()

    db.close()

    return jsonify({
        "profile": dict(profile) if profile else {},
        "stats": {
            "total_plays":    total_plays,
            "total_likes":    total_likes,
            "total_comments": total_comments,
            "plays_24h":      plays_24h,
            "followers":      profile["follower_count"] if profile else 0,
            "following":      profile["following_count"] if profile else 0,
            "track_count":    profile["track_count"] if profile else 0,
        },
        "plays_7d":         [dict(r) for r in plays_7d],
        "tracks":           [dict(t) for t in tracks],
        "recent_followers": [dict(r) for r in recent_followers],
        "recent_comments":  [dict(r) for r in recent_comments],
    }), 200


# ── GET /api/leaderboard — top artists + tracks ───────────────────────────────
@trending_bp.route("/leaderboard", methods=["GET"])
def get_leaderboard():
    db = get_db()

    # Top 10 artists by followers
    top_artists = db.execute("""
        SELECT u.uuid, u.username, p.display_name, p.avatar_url,
               p.genre, p.follower_count, p.track_count,
               COALESCE(SUM(t.play_count), 0) as total_plays
        FROM users u
        JOIN profiles p ON p.user_id = u.id
        LEFT JOIN tracks t ON t.user_id = u.id AND t.is_active = 1
        WHERE u.role = 'artist'
        GROUP BY u.id
        ORDER BY p.follower_count DESC, total_plays DESC
        LIMIT 10
    """).fetchall()

    # Top 10 tracks by plays this week
    top_tracks_week = db.execute("""
        SELECT t.uuid, t.title, t.cover_url, t.play_count,
               t.like_count, t.comment_count, t.genre,
               u.username as artist,
               COUNT(ph.id) as week_plays
        FROM tracks t
        JOIN users u ON u.id = t.user_id
        LEFT JOIN play_history ph ON ph.track_id = t.id
            AND ph.played_at >= datetime('now', '-7 days')
        WHERE t.is_active = 1
        GROUP BY t.id
        ORDER BY week_plays DESC, t.play_count DESC
        LIMIT 10
    """).fetchall()

    # Top 10 tracks all time
    top_tracks_alltime = db.execute("""
        SELECT t.uuid, t.title, t.cover_url, t.play_count,
               t.like_count, t.comment_count, t.genre,
               u.username as artist
        FROM tracks t
        JOIN users u ON u.id = t.user_id
        WHERE t.is_active = 1
        ORDER BY t.play_count DESC
        LIMIT 10
    """).fetchall()

    db.close()
    return jsonify({
        "top_artists":       [dict(r) for r in top_artists],
        "top_tracks_week":   [dict(r) for r in top_tracks_week],
        "top_tracks_alltime":[dict(r) for r in top_tracks_alltime],
    }), 200
