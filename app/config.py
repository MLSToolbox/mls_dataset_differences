"""Configuration of the service, read from environment variables (see .env.local.example).

The fork (MLEvol/DSDifferences) is not copied into the service: it is imported from DSD_PATH, which is appended to
the END of sys.path (the fork root has its own `tests/` folder, which must not hide the service's).
"""
import importlib
import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

MB = 1024 ** 2

# Placeholders: the comparison is offline (no Hugging Face, no language model). They must be set before the fork
# imports huggingface_hub. Real values are never needed.
OFFLINE_DEFAULTS = {"HF_TOKEN": "sin_conexion", "HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_PROGRESS_BARS": "1"}


def _int(name, default):
    value = os.getenv(name, "").strip()
    return int(value) if value else default


def _float(name, default):
    value = os.getenv(name, "").strip()
    return float(value) if value else default


@dataclass
class Settings:
    port: int = 5070
    dsd_path: str = ""
    dsd_version: str = ""
    max_zip_mb: float = 500
    max_files: int = 5000
    session_ttl_hours: float = 2
    sessions_dir: str = field(default_factory=lambda: str(Path(tempfile.gettempdir()) / "mls_dsdifferences_sessions"))
    max_content_length: int = 0          # 0: 2 x max_zip_mb

    @classmethod
    def from_env(cls):
        s = cls()
        s.port = _int("PORT", s.port)
        s.dsd_path = os.getenv("DSD_PATH", "").strip()
        s.dsd_version = os.getenv("DSD_VERSION", "").strip()
        s.max_zip_mb = _float("MAX_ZIP_MB", s.max_zip_mb)
        s.max_files = _int("MAX_FILES", s.max_files)
        s.session_ttl_hours = _float("SESSION_TTL_HOURS", s.session_ttl_hours)
        s.sessions_dir = os.getenv("DSD_SESSIONS_DIR", "").strip() or s.sessions_dir
        return s

    @property
    def max_zip_bytes(self):
        """Limit of a zip once uncompressed (passed to extraer_zip)."""
        return int(self.max_zip_mb * MB)

    @property
    def upload_limit(self):
        """Limit of a whole upload request (the two zips): MAX_CONTENT_LENGTH of Flask."""
        return self.max_content_length or 2 * self.max_zip_bytes


def prepare_environment(settings):
    """Offline placeholders and DSD_VERSION, before the fork is imported."""
    for name, value in OFFLINE_DEFAULTS.items():
        os.environ.setdefault(name, value)
    if settings.dsd_version:
        os.environ["DSD_VERSION"] = settings.dsd_version


def load_core(settings):
    """Import `mlevol.un_par` from DSD_PATH and return the module."""
    if not settings.dsd_path:
        raise RuntimeError("DSD_PATH is not set: it must point to the root of the DSDifferences fork.")
    root = Path(settings.dsd_path).expanduser().resolve()
    if not (root / "mlevol" / "un_par" / "__init__.py").is_file():
        raise RuntimeError(f"DSD_PATH does not contain mlevol/un_par: {root}")
    prepare_environment(settings)
    if str(root) not in sys.path:
        sys.path.append(str(root))
    return importlib.import_module("mlevol.un_par")
