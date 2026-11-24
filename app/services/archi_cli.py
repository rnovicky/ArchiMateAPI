"""
Conversion between Archi's own .archimate files and the ArchiMate exchange
format, done by Archi's command line (BL-42). Archi does the mapping; this
module only runs it:

    Archi -application com.archimatetool.commandline.app -consoleLog -nosplash
          --loadModel model.archimate --xmlexchange.export model.xml --xmlexchange.exportFolders
    Archi … --xmlexchange.import model.xml --saveModel model.archimate

One conversion runs at a time. Archi is found at ARCHI_PATH, else at its
default place on Windows; without it, .archimate files are refused (503).
"""

from __future__ import annotations

import io
import subprocess
import tempfile
import threading
import zipfile
from pathlib import Path

from fastapi import HTTPException, status

from app.config import settings

_DEFAULT_EXECUTABLE = Path(r"C:\Program Files\Archi\Archi.exe")
_ARCHI_NAMESPACE = b"http://www.archimatetool.com/archimate"
_ONE_AT_A_TIME = threading.Lock()


class ArchiError(Exception):
    """Archi ran, but did not convert the file; the message says why, as Archi put it."""


def archi_executable() -> Path | None:
    """Archi's executable, or None when it is not installed where expected."""
    path = Path(settings.archi_path) if settings.archi_path else _DEFAULT_EXECUTABLE
    return path if path.is_file() else None


def require_archi() -> Path:
    exe = archi_executable()
    if exe is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Archi is not available on the server (see ARCHI_PATH), so .archimate files cannot be converted.",
        )
    return exe


def is_archimate(data: bytes) -> bool:
    """An .archimate file: Archi's XML, or the zip archive Archi writes for a model with images."""
    if data[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                return "model.xml" in archive.namelist()
        except zipfile.BadZipFile:
            return False
    head = data[:4000]
    return _ARCHI_NAMESPACE in head and b"model" in head and b"<archimate:model" in head


def _reason(output: str) -> str:
    """The line of Archi's output that says what went wrong."""
    lines = [
        line.strip() for line in output.splitlines()
        if line.strip() and not line.strip().startswith("at ") and not line.startswith("WARNING:")
    ]
    errors = [line for line in lines if "Exception" in line or "rror" in line]
    return (errors or lines or ["Archi gave no output."])[0][:500]


def _run(args: list[str], result: Path) -> bytes:
    exe = require_archi()
    command = [str(exe), "-application", "com.archimatetool.commandline.app", "-consoleLog", "-nosplash", *args]
    with _ONE_AT_A_TIME:
        try:
            done = subprocess.run(
                command, capture_output=True, stdin=subprocess.DEVNULL, timeout=settings.archi_timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise ArchiError(f"Archi did not finish within {settings.archi_timeout} s.") from exc
    if not result.is_file() or result.stat().st_size == 0:
        raise ArchiError(_reason((done.stdout + done.stderr).decode("utf-8", "replace")))
    return result.read_bytes()


def archimate_file_to_exchange(path: Path) -> bytes:
    """The exchange-format XML of an .archimate file, folders included."""
    with tempfile.TemporaryDirectory(prefix="archimate-") as tmp:
        out = Path(tmp) / "model.xml"
        return _run(["--loadModel", str(path), "--xmlexchange.export", str(out), "--xmlexchange.exportFolders"], out)


def archimate_bytes_to_exchange(data: bytes) -> bytes:
    """The exchange-format XML of an uploaded .archimate file."""
    with tempfile.TemporaryDirectory(prefix="archimate-") as tmp:
        source = Path(tmp) / "upload.archimate"
        source.write_bytes(data)
        return archimate_file_to_exchange(source)


def exchange_to_archimate(xml: bytes) -> bytes:
    """An .archimate file made by Archi from exchange-format XML."""
    with tempfile.TemporaryDirectory(prefix="archimate-") as tmp:
        source, out = Path(tmp) / "model.xml", Path(tmp) / "model.archimate"
        source.write_bytes(xml)
        return _run(["--xmlexchange.import", str(source), "--saveModel", str(out)], out)
