"""Routes of mls_dsdifferences with the Flask test client and the synthetic pair of the fork:
version_a -> version_b: license mit -> apache-2.0 (C000), `legacy_code` removed (C222), `city` renamed to `town`
(C223, with the old name in column_or_file), 6 new rows (C421, 30 -> 36 rows)."""
import csv
import io
import json
import os
import time
import uuid
import zipfile
from pathlib import Path

from conftest import upload_pair

COLUMNS = ["code", "difference", "perspective", "column_or_file", "value_a", "value_b", "detail"]
EXPECTED = [  # (code, difference, perspective, column_or_file, value_a, value_b)
    ("C000", "Context Information", "Related Information", "README.md", "mit", "apache-2.0"),
    ("C222", "Absent column", "Schema", "legacy_code", "legacy_code", ""),
    ("C223", "Renamed column", "Schema", "city", "city", "town"),
    ("C421", "Extra row", "Instances", "", "30", "36"),
]


def _error(response, status):
    assert response.status_code == status, response.get_data(as_text=True)
    body = response.get_json()
    assert body["success"] is False and isinstance(body["error"], str) and body["error"]
    return body["error"]


def _session_dirs(sessions):
    return sorted(p.name for p in Path(sessions).iterdir()) if Path(sessions).is_dir() else []


# -- health and dictionary ---------------------------------------------------------------------------------------
def test_health(client):
    r = client.get("/api/dsd/health")
    assert r.status_code == 200
    body = r.get_json()
    assert body["success"] is True
    assert body["data"]["status"] == "ok"
    assert body["data"]["llm"] is False
    assert isinstance(body["data"]["fork_version"], str) and body["data"]["fork_version"]


def test_health_uses_dsd_version(make_client, monkeypatch):
    monkeypatch.setenv("DSD_VERSION", "v-test")
    c, _ = make_client(dsd_version="v-test")
    assert c.get("/api/dsd/health").get_json()["data"]["fork_version"] == "v-test"


DICTIONARY_KEYS = {"_about", "header", "comparison_status_values", "comparison_status_labels", "comparison_status_sizes",
                   "differences", "perspective_values", "not_included", "codes", "taxonomy_tree"}


def test_dictionary_is_the_fork_dictionary(client, dsd_path):
    """The dictionary of the core as it is (diccionario()): the sections of dictionary_en.json of the fork, plus what
    the core computes from its taxonomy (definitions of the dimensions and codes, and the taxonomy tree)."""
    from mlevol.un_par import diccionario
    r = client.get("/api/dsd/dictionary")
    assert r.status_code == 200
    data = r.get_json()["data"]
    assert r.get_json() == {"success": True, "data": diccionario()}
    on_disk = json.loads((dsd_path / "mlevol" / "un_par" / "dictionary_en.json").read_text(encoding="utf-8"))
    assert set(on_disk) <= set(data)
    for section in ("header", "comparison_status_values", "comparison_status_labels", "comparison_status_sizes",
                    "differences", "not_included"):
        assert set(data[section]) == set(on_disk[section])


def test_dictionary_keeps_its_shape(client):
    """Same shape as before: the same sections (the tree is now `taxonomy_tree`), every section {key: text}."""
    data = client.get("/api/dsd/dictionary").get_json()["data"]
    assert set(data) == DICTIONARY_KEYS
    assert isinstance(data["_about"], str)
    for section in DICTIONARY_KEYS - {"_about", "taxonomy_tree"}:
        assert data[section] and all(isinstance(v, str) and v for v in data[section].values()), section
    assert set(data["header"]) >= {"version_a", "version_b", "comparison_status", "n_differences", "fork_version"}
    assert set(data["differences"]) - {"_about"} == set(COLUMNS)
    for entry in data["taxonomy_tree"].values():
        assert set(entry) == {"name", "parent", "dimension", "path"}


def test_dictionary_has_codes_and_taxonomy(client):
    data = client.get("/api/dsd/dictionary").get_json()["data"]
    codes = {k for k in data["codes"] if k != "_about"}
    assert len(data["taxonomy_tree"]) == 33
    # every code with a definition of its own (C220, C310, C320 and C420 are only in the diagram)
    assert set(data["taxonomy_tree"]) - codes == {"C220", "C310", "C320", "C420"}
    assert data["taxonomy_tree"]["C223"]["path"] == "Schema › Columns Set › Columns › Renamed column"
    assert data["taxonomy_tree"]["C000"]["name"] == "Context Information"
    assert data["codes"]["C421"] and data["codes"]["C223"]
    version = client.get("/api/dsd/taxonomy").get_json()["data"]["version"]
    assert version in data["_about"] and "{version}" not in json.dumps(data)


def test_dictionary_explains_every_status(client):
    """Every status has a label; every one without counts also has the text shown instead of rows x columns."""
    data = client.get("/api/dsd/dictionary").get_json()["data"]
    statuses = set(data["comparison_status_values"])
    assert set(data["comparison_status_labels"]) == statuses
    assert set(data["comparison_status_sizes"]) == statuses - {"ok"}


# -- taxonomy ----------------------------------------------------------------------------------------------------
def test_taxonomy_is_the_core_taxonomy(client):
    """GET /taxonomy is taxonomia() of the core as it is: the service writes no name."""
    from mlevol.un_par import taxonomia
    r = client.get("/api/dsd/taxonomy")
    assert r.status_code == 200
    assert r.get_json() == {"success": True, "data": taxonomia()}


def test_taxonomy_with_22_leaves(client):
    data = client.get("/api/dsd/taxonomy").get_json()["data"]
    assert isinstance(data["version"], str) and data["version"]
    assert data["about"] and data["document"]
    assert [d["name"] for d in data["dimensions"]] == ["Related Information", "Schema", "Instances", "Storage"]
    leaves = [n for n in data["nodes"] if n["is_leaf"]]
    assert len(data["nodes"]) == 33 and len(leaves) == 22
    for n in leaves:
        assert n["name"] and n["definition"] and n["detected_by"] in {"tables", "metadata", "both", "not_shown"}, n
        assert n["parent"] is None or n["parent"] in {x["code"] for x in data["nodes"]}
    by_code = {n["code"]: n for n in data["nodes"]}
    assert by_code["C221"]["path"] == "Schema › Columns Set › Columns › Extra column"
    assert by_code["C221"]["level"] == 3 and by_code["C720"]["detected_by"] == "not_shown"


def test_taxonomy_with_an_older_core(make_client, monkeypatch):
    """A core without taxonomia() answers 501 with a JSON error (the service still starts)."""
    import types
    import app.server as server
    real = server.load_core

    def fake_load_core(settings):
        core = real(settings)
        return types.SimpleNamespace(**{k: getattr(core, k) for k in ("comparar_par", "diccionario", "version_fork",
                                                                       "COLUMNAS", "__file__")})

    monkeypatch.setattr(server, "load_core", fake_load_core)
    client, _ = make_client()
    assert "does not provide the taxonomy" in _error(client.get("/api/dsd/taxonomy"), 501)
    assert client.get("/api/dsd/health").status_code == 200


# -- upload ------------------------------------------------------------------------------------------------------
def test_upload_ok(make_client, fixtures_dir):
    c, sessions = make_client()
    r = upload_pair(c, fixtures_dir)
    assert r.status_code == 201
    data = r.get_json()["data"]
    assert str(uuid.UUID(data["session_id"])) == data["session_id"]
    assert _session_dirs(sessions) == [data["session_id"]]
    for side in ("a", "b"):
        v = data[f"version_{side}"]
        assert v["name"] == f"version_{side}"              # zip name without .zip
        assert v["n_files"] == 2
        assert v["files"] == ["README.md", "data/people.csv"]  # relative to the single root folder of the zip
        assert v["truncated"] is False


def test_upload_with_names(client, fixtures_dir):
    r = upload_pair(client, fixtures_dir, name_a="  v1.0 ", name_b="v2.0")
    assert r.status_code == 201
    data = r.get_json()["data"]
    assert (data["version_a"]["name"], data["version_b"]["name"]) == ("v1.0", "v2.0")


def test_upload_without_file_b(make_client, fixtures_dir):
    c, sessions = make_client()
    with open(fixtures_dir / "version_a.zip", "rb") as fa:
        r = c.post("/api/dsd/upload", data={"file_a": (fa, "version_a.zip")}, content_type="multipart/form-data")
    assert "file_b" in _error(r, 400)
    assert _session_dirs(sessions) == []


def test_upload_not_a_zip(make_client, fixtures_dir):
    c, sessions = make_client()
    with open(fixtures_dir / "version_a.zip", "rb") as fa:
        r = c.post("/api/dsd/upload", content_type="multipart/form-data",
                   data={"file_a": (fa, "version_a.zip"), "file_b": (io.BytesIO(b"id,name\n1,x\n"), "data.zip")})
    assert _error(r, 400) == "'file_b' is not a zip file."
    assert _session_dirs(sessions) == []                    # the failed session is removed


def test_upload_zip_slip(make_client, fixtures_dir, tmp_path):
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("data/ok.csv", "id\n1\n")
        z.writestr("../outside.txt", "nope")
    c, sessions = make_client()
    with open(evil, "rb") as fa, open(fixtures_dir / "version_b.zip", "rb") as fb:
        r = c.post("/api/dsd/upload", content_type="multipart/form-data",
                   data={"file_a": (fa, "evil.zip"), "file_b": (fb, "version_b.zip")})
    message = _error(r, 400)
    assert message.startswith("'file_a': ") and "('..')" in message    # the message of extraer_zip
    assert _session_dirs(sessions) == []
    assert not (tmp_path / "outside.txt").exists() and not (sessions.parent / "outside.txt").exists()


def test_upload_too_many_files(make_client, fixtures_dir):
    c, _ = make_client(max_files=1)
    assert "more than 1 files" in _error(upload_pair(c, fixtures_dir), 400)


def test_upload_too_large(make_client, fixtures_dir):
    c, sessions = make_client(max_content_length=1024)
    assert "too large" in _error(upload_pair(c, fixtures_dir), 413)
    assert _session_dirs(sessions) == []


def test_upload_lists_at_most_200_files(client, tmp_path, fixtures_dir):
    many = tmp_path / "many.zip"
    with zipfile.ZipFile(many, "w") as z:
        for i in range(205):
            z.writestr(f"f{i:03d}.txt", "x")
    with open(many, "rb") as fa, open(fixtures_dir / "version_b.zip", "rb") as fb:
        r = client.post("/api/dsd/upload", content_type="multipart/form-data",
                        data={"file_a": (fa, "many.zip"), "file_b": (fb, "version_b.zip")})
    v = r.get_json()["data"]["version_a"]
    assert (v["name"], v["n_files"], len(v["files"]), v["truncated"]) == ("many", 205, 200, True)


# -- compare and report ------------------------------------------------------------------------------------------
def test_compare_synthetic_pair(compared):
    _, session_id, r, attempts = compared
    assert r.status_code == 200, r.get_data(as_text=True)
    body = r.get_json()
    assert body["success"] is True and set(body["data"]) == {"header", "differences"}
    header, rows = body["data"]["header"], body["data"]["differences"]
    assert (header["version_a"], header["version_b"]) == ("version_a", "version_b")
    assert header["comparison_status"] == "ok"
    assert (header["n_rows_a"], header["n_rows_b"]) == (30, 36)
    assert header["n_differences"] == 4
    for row in rows:
        assert list(row) == COLUMNS                           # exactly the 7 columns, in order
    assert [tuple(row[c] for c in COLUMNS[:6]) for row in rows] == EXPECTED
    assert attempts == []                                     # no network


def test_report_csv(compared):
    c, session_id, _, _ = compared
    r = c.get(f"/api/dsd/report/{session_id}")
    assert r.status_code == 200
    assert r.mimetype == "text/csv" and r.mimetype_params.get("charset") == "utf-8"
    assert r.headers["Content-Disposition"] == 'attachment; filename="differences_version_a_vs_version_b.csv"'
    assert int(r.headers["Content-Length"]) == len(r.data)   # complete response: the gateway copies it as is
    text = r.data.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0] == COLUMNS
    assert [tuple(row[:6]) for row in rows[1:]] == EXPECTED
    assert all(len(row) == 7 for row in rows)


def test_report_csv_has_bom(compared):
    """UTF-8 with BOM (Excel on Windows), the same 7 columns in the same order and CRLF line ends."""
    c, session_id, _, _ = compared
    data = c.get(f"/api/dsd/report/{session_id}").data
    assert data[:3] == b"\xef\xbb\xbf"
    assert data[3:].split(b"\r\n")[0] == ",".join(COLUMNS).encode("ascii")
    assert data.count(b"\xef\xbb\xbf") == 1
    assert data.endswith(b"\r\n") and b"\n" not in data.replace(b"\r\n", b"")


def test_report_filename_is_sanitized(make_client, fixtures_dir):
    c, _ = make_client()
    session_id = upload_pair(c, fixtures_dir, name_a='v1 "old"/../x', name_b="v2 ñ").get_json()["data"]["session_id"]
    assert c.post(f"/api/dsd/compare/{session_id}").status_code == 200
    r = c.get(f"/api/dsd/report/{session_id}")
    assert r.headers["Content-Disposition"] == 'attachment; filename="differences_v1_old_.._x_vs_v2.csv"'


def test_report_before_compare(client, fixtures_dir):
    session_id = upload_pair(client, fixtures_dir).get_json()["data"]["session_id"]
    assert "not been compared" in _error(client.get(f"/api/dsd/report/{session_id}"), 404)


# -- sessions ----------------------------------------------------------------------------------------------------
def test_unknown_session(client):
    missing = str(uuid.uuid4())
    _error(client.post(f"/api/dsd/compare/{missing}"), 404)
    _error(client.get(f"/api/dsd/report/{missing}"), 404)


def test_invalid_session_id(client):
    good = uuid.uuid4()
    for bad in ("not-a-uuid", good.hex, "{" + str(good) + "}", "..", "..%2F..%2Fetc", str(good) + "x"):
        r = client.post(f"/api/dsd/compare/{bad}")
        assert r.status_code in (400, 404), bad                # 404 only when Flask's router does not match
        assert r.get_json()["success"] is False
    assert _error(client.post("/api/dsd/compare/not-a-uuid"), 400) == "Invalid session id."
    assert _error(client.get(f"/api/dsd/report/{good.hex}"), 400) == "Invalid session id."


def test_expired_sessions_are_removed(make_client, fixtures_dir):
    c, sessions = make_client(session_ttl_hours=2)
    old = upload_pair(c, fixtures_dir).get_json()["data"]["session_id"]
    meta = sessions / old / "meta.json"
    content = json.loads(meta.read_text(encoding="utf-8"))
    content["created"] = time.time() - 3 * 3600               # 3 hours ago
    meta.write_text(json.dumps(content), encoding="utf-8")
    no_meta = sessions / str(uuid.uuid4())                    # a half-created session: its mtime counts
    no_meta.mkdir()
    old_time = time.time() - 3 * 3600
    os.utime(no_meta, (old_time, old_time))
    foreign = sessions / "not_a_session"                      # not a UUID: never touched
    foreign.mkdir()
    os.utime(foreign, (old_time, old_time))

    _error(c.post(f"/api/dsd/compare/{old}"), 404)            # expired: treated as missing (and removed)
    assert not (sessions / old).exists()

    old2 = upload_pair(c, fixtures_dir).get_json()["data"]["session_id"]
    meta2 = sessions / old2 / "meta.json"
    content = json.loads(meta2.read_text(encoding="utf-8"))
    content["created"] = time.time() - 3 * 3600
    meta2.write_text(json.dumps(content), encoding="utf-8")

    new = upload_pair(c, fixtures_dir).get_json()["data"]["session_id"]   # creating a session cleans up
    assert sorted(_session_dirs(sessions)) == sorted([new, "not_a_session"])


def test_json_errors_for_unknown_routes(client):
    assert _error(client.get("/api/dsd/nothing"), 404) == "Route not found."
    assert _error(client.get("/api/dsd/upload"), 405) == "Method not allowed."


# -- preload of the core ------------------------------------------------------------------------------------------
def test_create_app_preloads_the_core(make_client, monkeypatch):
    """create_app calls precargar() of the core, so that the first comparison does not import the engine."""
    import app.server as server
    calls = []
    real = server.load_core

    def fake_load_core(settings):
        core = real(settings)
        monkeypatch.setattr(core, "precargar", lambda: calls.append("precargar") or 0.0)
        return core

    monkeypatch.setattr(server, "load_core", fake_load_core)
    client, _ = make_client()
    assert calls == ["precargar"]
    assert client.get("/api/dsd/health").status_code == 200


def test_create_app_without_precargar(make_client, monkeypatch):
    """A core without precargar() (older fork) still starts."""
    import types
    import app.server as server
    real = server.load_core

    def fake_load_core(settings):
        core = real(settings)
        return types.SimpleNamespace(**{k: getattr(core, k) for k in ("comparar_par", "diccionario", "version_fork",
                                                                       "COLUMNAS", "__file__")})

    monkeypatch.setattr(server, "load_core", fake_load_core)
    client, _ = make_client()
    assert client.get("/api/dsd/health").status_code == 200
