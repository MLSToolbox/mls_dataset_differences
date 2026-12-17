"""The routes of the service, all under /api/dsd (the gateway forwards the same path).

Every JSON answer is {"success": true, "data": ...} or {"success": false, "error": "..."}. Responses are always
complete (never streamed, never compressed): the gateway copies the headers and the body as they are.
"""
import csv
import io
import logging
import os
import re
import zipfile
from functools import lru_cache
from pathlib import Path

from flask import Blueprint, Response, current_app, jsonify, request

from .sessions import InvalidSessionId, SessionNotFound

log = logging.getLogger(__name__)

bp = Blueprint("dsd", __name__, url_prefix="/api/dsd")

MAX_LISTED_FILES = 200
MAX_NAME_LENGTH = 100
IGNORED_FOLDERS = (".git", "__MACOSX")      # as mlevol.un_par.carpeta.IGNORADAS
SIDES = (("a", "file_a", "name_a"), ("b", "file_b", "name_b"))


def ok(data, status=200):
    return jsonify({"success": True, "data": data}), status


def fail(message, status):
    return jsonify({"success": False, "error": message}), status


def _core():
    return current_app.extensions["dsd_core"]


def _store():
    return current_app.extensions["dsd_sessions"]


def _settings():
    return current_app.extensions["dsd_settings"]


@lru_cache(maxsize=4)
def _dictionary(core):
    """The dictionary of the core (dictionary_en.json plus the taxonomy tree), read once per core module."""
    return core.diccionario()


@lru_cache(maxsize=4)
def _taxonomy(core):
    """The taxonomy of the core (version, about, dimensions and tree), read once per core module."""
    return core.taxonomia()


def _list_files(root):
    """(number of files, sorted relative POSIX paths) of an extracted version, as carpeta.archivos sees it."""
    root = Path(root)
    paths = []
    for current, folders, names in os.walk(root, followlinks=False):
        folders[:] = [f for f in folders if f not in IGNORED_FOLDERS and not os.path.islink(os.path.join(current, f))]
        for name in names:
            p = Path(current) / name
            if p.is_file() and not p.is_symlink():
                paths.append(p.relative_to(root).as_posix())
    paths.sort()
    return len(paths), paths


def _version_name(given, filename, side):
    name = (given or "").strip()
    if not name:
        base = re.split(r"[\\/]", filename or "")[-1]
        name = base[:-4] if base.lower().endswith(".zip") else base
        name = name.strip() or f"version_{side}"
    return name[:MAX_NAME_LENGTH]


def _safe_for_filename(name, default):
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", name or "").strip("._")[:60]
    return clean or default


def _session_folder(session_id):
    """(folder, None) or (None, error response)."""
    try:
        return _store().folder(session_id), None
    except InvalidSessionId as e:
        return None, fail(str(e), 400)
    except SessionNotFound as e:
        return None, fail(str(e), 404)


# ----------------------------------------------------------------------------------------------------------------
@bp.get("/health")
def health():
    return ok({"status": "ok", "fork_version": _core().version_fork(), "llm": False})


@bp.get("/dictionary")
def dictionary():
    return ok(_dictionary(_core()))


@bp.get("/taxonomy")
def taxonomy():
    """The taxonomy exactly as the core gives it: this service writes no name of it."""
    core = _core()
    if not callable(getattr(core, "taxonomia", None)):      # an older core
        return fail("This version of the comparison core does not provide the taxonomy.", 501)
    return ok(_taxonomy(core))


@bp.post("/upload")
def upload():
    from mlevol.un_par.zip_seguro import UnsafeZipError, extraer_zip

    files = {}
    for side, field, _ in SIDES:
        f = request.files.get(field)
        if f is None or not f.filename:
            return fail(f"Missing file '{field}': upload the two versions as 'file_a' and 'file_b'.", 400)
        files[side] = f

    settings, store = _settings(), _store()
    session_id, folder = store.new()
    try:
        data = {"session_id": session_id}
        meta = {}
        for side, field, name_field in SIDES:
            f = files[side]
            zip_path = folder / f"{side}.zip"
            f.save(zip_path)
            if not zipfile.is_zipfile(zip_path):
                raise UnsafeZipError(f"'{field}' is not a zip file.")
            try:
                root = extraer_zip(zip_path, folder / side, max_bytes=settings.max_zip_bytes,
                                   max_archivos=settings.max_files)
            except UnsafeZipError as e:
                raise UnsafeZipError(f"'{field}': {e}") from e
            name = _version_name(request.form.get(name_field), f.filename, side)
            n_files, paths = _list_files(root)
            meta[f"version_{side}"] = {"name": name, "root": root.relative_to(folder).as_posix()}
            data[f"version_{side}"] = {"name": name, "n_files": n_files, "files": paths[:MAX_LISTED_FILES],
                                       "truncated": n_files > MAX_LISTED_FILES}
        store.save_meta(folder, meta)
    except UnsafeZipError as e:
        store.remove(session_id)
        return fail(str(e), 400)
    except Exception:
        store.remove(session_id)
        raise
    return ok(data, 201)


@bp.post("/compare/<uuid>")
def compare(uuid):
    folder, error = _session_folder(uuid)
    if error:
        return error
    store = _store()
    meta = store.meta(folder)
    va, vb = meta["version_a"], meta["version_b"]
    try:
        result = _core().comparar_par(folder / va["root"], folder / vb["root"], va["name"], vb["name"])
    except Exception as e:
        log.exception("comparison failed for session %s", folder.name)
        return fail(f"The comparison failed: {e}", 500)
    store.save_result(folder, result)
    return ok(result)


@bp.get("/report/<uuid>")
def report(uuid):
    folder, error = _session_folder(uuid)
    if error:
        return error
    result = _store().result(folder)
    if result is None:
        return fail("This session has not been compared yet: call /api/dsd/compare/<session_id> first.", 404)
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=_core().COLUMNAS, extrasaction="ignore", lineterminator="\r\n")
    writer.writeheader()
    writer.writerows(result["differences"])
    header = result.get("header", {})
    filename = (f"differences_{_safe_for_filename(header.get('version_a'), 'version_a')}"
                f"_vs_{_safe_for_filename(header.get('version_b'), 'version_b')}.csv")
    # UTF-8 with BOM, so that Excel on Windows shows accents and ñ correctly
    return Response(out.getvalue().encode("utf-8-sig"), status=200, mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
