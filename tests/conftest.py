"""Fixtures of the service tests. They need DSD_PATH (root of the fork): the synthetic zips are read from the fork,
mlevol/tests/fixtures/un_par/version_a.zip and version_b.zip, never copied here."""
import os
import sys
from pathlib import Path

import pytest

SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from app.config import Settings  # noqa: E402
from app.server import create_app  # noqa: E402


def _dsd_path():
    value = os.getenv("DSD_PATH", "").strip()
    if not value:
        pytest.exit("DSD_PATH is not set: point it to the root of the DSDifferences fork to run these tests.", 2)
    return Path(value).expanduser().resolve()


@pytest.fixture(scope="session")
def dsd_path():
    return _dsd_path()


@pytest.fixture(scope="session")
def fixtures_dir(dsd_path):
    folder = dsd_path / "mlevol" / "tests" / "fixtures" / "un_par"
    assert (folder / "version_a.zip").is_file(), f"synthetic zips not found in {folder}"
    return folder


def make_settings(sessions_dir, **changes):
    settings = Settings.from_env()
    settings.dsd_path = str(_dsd_path())
    settings.sessions_dir = str(sessions_dir)
    for key, value in changes.items():
        setattr(settings, key, value)
    return settings


@pytest.fixture
def make_client(tmp_path):
    """make_client(**settings changes) -> (Flask test client, sessions folder)."""
    def factory(**changes):
        sessions = tmp_path / "sessions"
        app = create_app(make_settings(sessions, **changes))
        app.testing = True
        return app.test_client(), sessions
    return factory


@pytest.fixture
def client(make_client):
    return make_client()[0]


def upload_pair(client, fixtures_dir, **form):
    """POST /api/dsd/upload with the synthetic pair."""
    with open(fixtures_dir / "version_a.zip", "rb") as fa, open(fixtures_dir / "version_b.zip", "rb") as fb:
        data = {"file_a": (fa, "version_a.zip"), "file_b": (fb, "version_b.zip"), **form}
        return client.post("/api/dsd/upload", data=data, content_type="multipart/form-data")


@pytest.fixture(scope="module")
def compared(tmp_path_factory, fixtures_dir):
    """One real comparison of the synthetic pair (about 2.5 s), shared by the module.
    Returns (client, session_id, compare response, sockets opened during the comparison)."""
    import socket
    from unittest import mock

    app = create_app(make_settings(tmp_path_factory.mktemp("sessions")))
    app.testing = True
    c = app.test_client()
    up = upload_pair(c, fixtures_dir)
    assert up.status_code == 201, up.get_json()
    session_id = up.get_json()["data"]["session_id"]
    attempts = []

    def forbidden(*args, **kwargs):
        attempts.append(args[1:] if len(args) > 1 else args)
        raise OSError("network access is not allowed in this test")

    with mock.patch.object(socket.socket, "connect", forbidden), \
            mock.patch.object(socket, "create_connection", forbidden):
        response = c.post(f"/api/dsd/compare/{session_id}")
    return c, session_id, response, attempts
