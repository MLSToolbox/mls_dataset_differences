"""Sessions: one folder per upload, named by its uuid4, under DSD_SESSIONS_DIR.

    <sessions_dir>/<uuid>/a.zip, b.zip      the uploaded zips
                          a/, b/            where they are extracted (extraer_zip)
                          meta.json         names, roots of the versions (relative to the session) and creation time
                          result.json       result of comparar_par, once compared

Session ids coming from a URL are only accepted in the canonical form of a UUID (lowercase hex with hyphens) and the
path is built from the parsed UUID, never from the received text, so nobody can leave the sessions folder.
Sessions older than SESSION_TTL_HOURS are removed when a new one is created (and are treated as missing before that).
Only folders whose name is a UUID are ever removed.
"""
import json
import os
import shutil
import time
import uuid
from pathlib import Path

META = "meta.json"
RESULT = "result.json"


class InvalidSessionId(ValueError):
    pass


class SessionNotFound(LookupError):
    pass


def parse_session_id(text):
    """The canonical string of a UUID, or InvalidSessionId."""
    try:
        parsed = uuid.UUID(text)
    except (ValueError, TypeError, AttributeError):
        raise InvalidSessionId("Invalid session id.") from None
    canonical = str(parsed)
    if text.lower() != canonical:           # no braces, no "urn:uuid:", no hex without hyphens
        raise InvalidSessionId("Invalid session id.")
    return canonical


def _write_json(path, data):
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


class SessionStore:
    def __init__(self, base, ttl_hours):
        self.base = Path(base)
        self.ttl_seconds = float(ttl_hours) * 3600

    # -- lifecycle ---------------------------------------------------------------------------------------------
    def new(self):
        """Remove the expired sessions and create a new empty one. Returns (session_id, folder)."""
        self.base.mkdir(parents=True, exist_ok=True)
        self.cleanup()
        session_id = str(uuid.uuid4())
        folder = self.base / session_id
        folder.mkdir()
        return session_id, folder

    def remove(self, session_id):
        shutil.rmtree(self.base / parse_session_id(session_id), ignore_errors=True)

    def _created(self, folder):
        """Creation time of a session: `created` in meta.json, otherwise the folder's modification time."""
        try:
            return float(json.loads((folder / META).read_text(encoding="utf-8"))["created"])
        except (OSError, ValueError, KeyError, TypeError):
            try:
                return folder.stat().st_mtime
            except OSError:
                return None

    def _expired(self, folder, now=None):
        created = self._created(folder)
        return created is not None and (now or time.time()) - created > self.ttl_seconds

    def cleanup(self):
        """Remove every session folder older than the TTL. Returns the ids removed."""
        removed, now = [], time.time()
        if not self.base.is_dir():
            return removed
        for folder in self.base.iterdir():
            try:
                parse_session_id(folder.name)
            except InvalidSessionId:
                continue                    # not ours: never touched
            if folder.is_dir() and not folder.is_symlink() and self._expired(folder, now):
                shutil.rmtree(folder, ignore_errors=True)
                removed.append(folder.name)
        return removed

    # -- access ------------------------------------------------------------------------------------------------
    def folder(self, session_id):
        """Folder of an existing, not expired session (InvalidSessionId / SessionNotFound otherwise)."""
        folder = self.base / parse_session_id(session_id)
        if not (folder / META).is_file():
            raise SessionNotFound("Session not found or expired.")
        if self._expired(folder):
            shutil.rmtree(folder, ignore_errors=True)
            raise SessionNotFound("Session not found or expired.")
        return folder

    def save_meta(self, folder, meta):
        _write_json(Path(folder) / META, {**meta, "created": time.time()})

    def meta(self, folder):
        return json.loads((Path(folder) / META).read_text(encoding="utf-8"))

    def save_result(self, folder, result):
        _write_json(Path(folder) / RESULT, result)

    def result(self, folder):
        """The stored result, or None if the session has not been compared yet."""
        path = Path(folder) / RESULT
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
