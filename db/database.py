import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "lowkey.db")

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()

    c.execute("""CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        uuid TEXT UNIQUE NOT NULL,
        username TEXT UNIQUE NOT NULL COLLATE NOCASE,
        email TEXT UNIQUE NOT NULL COLLATE NOCASE,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'fan',
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    )""")

    c.execute("""CREATE TABLE IF NOT EXISTS profiles (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER UNIQUE NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        display_name TEXT, bio TEXT, location TEXT, website TEXT,
        avatar_url TEXT, genre TEXT,
        social_instagram TEXT, social_twitter TEXT, social_soundcloud TEXT,
        follower_count INTEGER NOT NULL DEFAULT 0,
        following_count INTEGER NOT NULL DEFAULT 0,
        track_count INTEGER NOT NULL DEFAULT 0,
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    )""")

    c.execute("""CREATE TABLE IF NOT EXISTS follows (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        follower_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        followee_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        UNIQUE(follower_id, followee_id)
    )""")

    c.execute("""CREATE TABLE IF NOT EXISTS refresh_tokens (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        token_hash TEXT NOT NULL UNIQUE,
        expires_at TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    )""")

    c.execute("""CREATE TABLE IF NOT EXISTS tracks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        uuid TEXT UNIQUE NOT NULL,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        title TEXT NOT NULL,
        genre TEXT,
        description TEXT,
        audio_url TEXT NOT NULL,
        duration INTEGER,
        play_count INTEGER NOT NULL DEFAULT 0,
        like_count INTEGER NOT NULL DEFAULT 0,
        comment_count INTEGER NOT NULL DEFAULT 0,
        file_size INTEGER NOT NULL DEFAULT 0,
        is_active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    )""")

    c.execute("""CREATE TABLE IF NOT EXISTS track_likes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        UNIQUE(user_id, track_id)
    )""")

    c.execute("""CREATE TABLE IF NOT EXISTS comments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        uuid TEXT UNIQUE NOT NULL,
        track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        body TEXT NOT NULL,
        is_active INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    )""")

    # Add comment_count column to tracks if it doesn't exist (for existing DBs)
    try:
        c.execute("ALTER TABLE tracks ADD COLUMN comment_count INTEGER NOT NULL DEFAULT 0")
    except:
        pass

    conn.commit()
    conn.close()
    print("[DB] Database ready!")

def add_social_tables():
    """Add friend requests, conversations and messages tables."""
    conn = get_db()
    c    = conn.cursor()

    c.execute("""CREATE TABLE IF NOT EXISTS friend_requests (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        uuid        TEXT UNIQUE NOT NULL,
        sender_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        receiver_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        status      TEXT NOT NULL DEFAULT 'pending',
        created_at  TEXT NOT NULL DEFAULT (datetime('now')),
        UNIQUE(sender_id, receiver_id)
    )""")

    c.execute("""CREATE TABLE IF NOT EXISTS conversations (
        id       INTEGER PRIMARY KEY AUTOINCREMENT,
        user1_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        user2_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        UNIQUE(user1_id, user2_id)
    )""")

    c.execute("""CREATE TABLE IF NOT EXISTS messages (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        uuid            TEXT UNIQUE NOT NULL,
        conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        sender_id       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        receiver_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        body            TEXT NOT NULL,
        is_read         INTEGER NOT NULL DEFAULT 0,
        created_at      TEXT NOT NULL DEFAULT (datetime('now'))
    )""")

    conn.commit()
    conn.close()
    print("[DB] Social tables ready!")

def add_trending_tables():
    """Add play_history table for trending calculations."""
    conn = get_db()
    c    = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS play_history (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        track_id   INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
        played_at  TEXT    NOT NULL DEFAULT (datetime('now'))
    )""")
    # Index for fast hourly queries
    c.execute("""CREATE INDEX IF NOT EXISTS idx_play_history_track_time
                 ON play_history(track_id, played_at)""")
    conn.commit()
    conn.close()
    print("[DB] Trending tables ready!")

def add_collab_tables():
    conn = get_db()
    c    = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS collabs (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        uuid         TEXT UNIQUE NOT NULL,
        user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        title        TEXT NOT NULL,
        role_needed  TEXT NOT NULL,
        genre        TEXT,
        description  TEXT,
        is_open      INTEGER NOT NULL DEFAULT 1,
        created_at   TEXT NOT NULL DEFAULT (datetime('now'))
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS collab_responses (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        collab_id  INTEGER NOT NULL REFERENCES collabs(id) ON DELETE CASCADE,
        user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        message    TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        UNIQUE(collab_id, user_id)
    )""")
    conn.commit(); conn.close()
    print("[DB] Collab tables ready!")

def add_collab_tables():
    conn = get_db()
    c    = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS collabs (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        uuid        TEXT UNIQUE NOT NULL,
        user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        title       TEXT NOT NULL,
        description TEXT NOT NULL,
        genre       TEXT,
        looking_for TEXT,
        status      TEXT NOT NULL DEFAULT 'open',
        created_at  TEXT NOT NULL DEFAULT (datetime('now'))
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS collab_responses (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        uuid         TEXT UNIQUE NOT NULL,
        collab_id    INTEGER NOT NULL REFERENCES collabs(id) ON DELETE CASCADE,
        user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        message      TEXT NOT NULL,
        role_offered TEXT,
        created_at   TEXT NOT NULL DEFAULT (datetime('now')),
        UNIQUE(collab_id, user_id)
    )""")
    conn.commit()
    conn.close()
    print("[DB] Collab tables ready!")

def add_notification_tables():
    conn = get_db()
    c    = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS notifications (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        uuid       TEXT UNIQUE NOT NULL,
        user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        type       TEXT NOT NULL,
        message    TEXT NOT NULL,
        link_id    TEXT,
        is_read    INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    )""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_notif_user ON notifications(user_id, is_read)")
    conn.commit()
    conn.close()
    print("[DB] Notification tables ready!")

def add_collab_room_tables():
    conn = get_db()
    c    = conn.cursor()
    c.execute("""CREATE TABLE IF NOT EXISTS collab_rooms (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        uuid       TEXT UNIQUE NOT NULL,
        artist1_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        artist2_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        title      TEXT NOT NULL DEFAULT 'Untitled Collab',
        status     TEXT NOT NULL DEFAULT 'active',
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        UNIQUE(artist1_id, artist2_id)
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS collab_room_notes (
        id       INTEGER PRIMARY KEY AUTOINCREMENT,
        uuid     TEXT UNIQUE NOT NULL,
        room_id  INTEGER NOT NULL REFERENCES collab_rooms(id) ON DELETE CASCADE,
        user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        body     TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS collab_room_checklist (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        uuid       TEXT UNIQUE NOT NULL,
        room_id    INTEGER NOT NULL REFERENCES collab_rooms(id) ON DELETE CASCADE,
        label      TEXT NOT NULL,
        done       INTEGER NOT NULL DEFAULT 0,
        created_by INTEGER NOT NULL REFERENCES users(id),
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    )""")
    c.execute("""CREATE TABLE IF NOT EXISTS collab_room_files (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        uuid       TEXT UNIQUE NOT NULL,
        room_id    INTEGER NOT NULL REFERENCES collab_rooms(id) ON DELETE CASCADE,
        user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        label      TEXT NOT NULL,
        url        TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    )""")
    conn.commit()
    conn.close()
    print("[DB] Collab room tables ready!")
