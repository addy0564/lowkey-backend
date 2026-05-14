import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flask import Flask, jsonify, send_from_directory
from db.database import init_db, add_social_tables, add_trending_tables, add_collab_tables, add_notification_tables, add_collab_room_tables
from routes.auth          import auth_bp
from routes.profiles      import profiles_bp
from routes.tracks        import tracks_bp
from routes.comments      import comments_bp
from routes.friends       import friends_bp
from routes.messages      import messages_bp
from routes.trending      import trending_bp
from routes.collabs       import collabs_bp
from routes.notifications import notifs_bp
from routes.collab_rooms import rooms_bp

def create_app():
    app = Flask(__name__)
    app.root_path = os.path.dirname(os.path.abspath(__file__))
    app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024

    init_db()
    add_social_tables()
    add_trending_tables()
    add_collab_tables()
    add_notification_tables()
    add_collab_room_tables()

    app.register_blueprint(auth_bp)
    app.register_blueprint(profiles_bp)
    app.register_blueprint(tracks_bp)
    app.register_blueprint(comments_bp)
    app.register_blueprint(friends_bp)
    app.register_blueprint(messages_bp)
    app.register_blueprint(trending_bp)
    app.register_blueprint(collabs_bp)
    app.register_blueprint(notifs_bp)
    app.register_blueprint(rooms_bp)

    @app.route("/uploads/avatars/<filename>")
    def serve_avatar(filename):
        return send_from_directory(os.path.join(app.root_path,"uploads","avatars"), filename)

    @app.route("/uploads/covers/<filename>")
    def serve_cover(filename):
        return send_from_directory(os.path.join(app.root_path,"uploads","covers"), filename)

    @app.route("/uploads/tracks/<filename>")
    def serve_track(filename):
        return send_from_directory(os.path.join(app.root_path,"uploads","tracks"), filename)

    @app.route("/api/health")
    def health():
        return jsonify({"status":"ok","service":"lowkey-api"}), 200

    @app.after_request
    def add_cors(r):
        r.headers["Access-Control-Allow-Origin"]  = "*"
        r.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        r.headers["Access-Control-Allow-Methods"] = "GET, POST, PATCH, DELETE, OPTIONS"
        return r

    @app.before_request
    def handle_options():
        from flask import request
        if request.method == "OPTIONS": return jsonify({}), 200

    @app.errorhandler(404)
    def not_found(_):    return jsonify({"error":"Not found"}), 404
    @app.errorhandler(500)
    def server_error(e): return jsonify({"error":"Server error","detail":str(e)}), 500

    return app

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app  = create_app()
    print(f"\n🎵  LOWKEY API running on http://localhost:{port}\n")
    app.run(host="0.0.0.0", port=port, debug=False)
