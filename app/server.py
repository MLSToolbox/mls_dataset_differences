"""The Flask app of mls_dsdifferences.

    waitress-serve --host=0.0.0.0 --port=5070 --call app.server:create_app      (what the Docker image runs)
    python -m app.server                                                         (same, port from PORT)
"""
import logging

from flask import Flask, jsonify
from werkzeug.exceptions import HTTPException

from .config import Settings, load_core
from .routes import bp
from .sessions import SessionStore

log = logging.getLogger(__name__)


def create_app(settings=None):
    """Create the app. `settings`: a Settings (default: read from the environment)."""
    settings = settings or Settings.from_env()
    core = load_core(settings)
    preload(core)

    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = settings.upload_limit
    app.json.sort_keys = False                      # keep the order of the header and the 7 columns
    app.extensions["dsd_settings"] = settings
    app.extensions["dsd_core"] = core
    app.extensions["dsd_sessions"] = SessionStore(settings.sessions_dir, settings.session_ttl_hours)
    app.register_blueprint(bp)

    @app.errorhandler(HTTPException)
    def http_error(e):
        messages = {
            404: "Route not found.",
            405: "Method not allowed.",
            413: f"The upload is too large (the limit is {settings.upload_limit / 1024 ** 2:g} MB).",
        }
        return jsonify({"success": False, "error": messages.get(e.code, e.description)}), e.code

    @app.errorhandler(Exception)
    def internal_error(e):
        log.exception("unexpected error")
        return jsonify({"success": False, "error": "Internal server error."}), 500

    return app


def preload(core):
    """Import now what the first comparison would import (pandas, the table engine, the agent), so that it does not
    wait. A core without precargar() (older fork) is used as it is."""
    precargar = getattr(core, "precargar", None)
    if precargar is None:
        log.info("the core has no precargar(): the first comparison imports the engine")
        return
    log.info("core preloaded in %.1f s", precargar())


def main():
    from waitress import serve
    logging.basicConfig(level=logging.INFO)
    settings = Settings.from_env()
    app = create_app(settings)
    serve(app, host="0.0.0.0", port=settings.port, max_request_body_size=settings.upload_limit)


if __name__ == "__main__":
    main()
