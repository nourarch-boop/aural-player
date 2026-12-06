"""Android document picker and packaged media tools."""
from __future__ import annotations

import hashlib
from pathlib import Path
from tempfile import NamedTemporaryFile

from PySide6.QtCore import QDir, QFile, QFileInfo, QIODevice, QUrl


def import_document(url: QUrl, library: Path) -> Path:
    """Copy a selected document into the persistent app library."""
    if url.isLocalFile():
        return Path(url.toLocalFile())

    address = url.toString()
    name = Path(QFileInfo(address).fileName() or url.fileName()).name
    if not name or name in {".", ".."}:
        raise OSError("The document provider did not return a valid filename.")
    key = hashlib.sha256(address.encode()).hexdigest()[:20]
    return _copy_document(address, library / key / name)


def import_folder(url: QUrl, library: Path, extensions: set[str]) -> Path:
    """Mirror a SAF tree, preserving relative paths used by playlists."""
    if url.isLocalFile():
        return Path(url.toLocalFile())
    address = url.toString()
    key = hashlib.sha256(address.encode()).hexdigest()[:20]
    destination = library / key

    def visit(directory: str, target: Path) -> None:
        flags = QDir.Filter.Files | QDir.Filter.Dirs | QDir.Filter.NoDotAndDotDot
        for item in QDir(directory).entryInfoList(flags):
            name = item.fileName()
            if name in {"", ".", ".."} or Path(name).name != name:
                continue
            if item.isDir():
                visit(item.absoluteFilePath(), target / name)
            elif Path(name).suffix.lower() in extensions:
                _copy_document(item.absoluteFilePath(), target / name)

    visit(address, destination)
    return destination


def _copy_document(address: str, destination: Path) -> Path:
    source = QFile(address)
    if not source.open(QIODevice.OpenModeFlag.ReadOnly):
        raise OSError(source.errorString())
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=destination.parent, delete=False) as temporary:
            try:
                while not source.atEnd():
                    data = bytes(source.read(1024 * 1024))
                    if not data:
                        raise OSError(source.errorString())
                    temporary.write(data)
                temporary.flush()
                Path(temporary.name).replace(destination)
            finally:
                Path(temporary.name).unlink(missing_ok=True)
        return destination
    finally:
        source.close()


def export_document(url: QUrl, payload: bytes) -> None:
    destination = QFile(url.toLocalFile() if url.isLocalFile() else url.toString())
    if not destination.open(QIODevice.OpenModeFlag.WriteOnly | QIODevice.OpenModeFlag.Truncate):
        raise OSError(destination.errorString())
    try:
        if destination.write(payload) != len(payload) or not destination.flush():
            raise OSError(destination.errorString())
    finally:
        destination.close()


def packaged_media_tool(name: str) -> Path:
    """Resolve an executable extracted into Android's native library directory."""
    with open("/proc/self/maps", encoding="utf-8") as mappings:
        for line in mappings:
            fields = line.split(maxsplit=5)
            if len(fields) != 6:
                continue
            library = Path(fields[-1].strip())
            if library.name.startswith("libQt6Core_") and library.is_absolute():
                executable = library.with_name(f"libaural_{name}.so")
                if executable.is_file():
                    return executable
    raise FileNotFoundError(f"Android media executable unavailable: {name}")
