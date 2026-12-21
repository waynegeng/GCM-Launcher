"""Stage verified GCM Portable data and preserve a recoverable prior install."""

from __future__ import annotations

import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from .paths import Paths

MAX_UNPACKED_BYTES = 2 * 1024 * 1024 * 1024


class InstallError(RuntimeError):
    pass


def _checked_extract(archive: Path, staging: Path) -> None:
    with zipfile.ZipFile(archive) as zf:
        total = 0
        seen = set()
        for item in zf.infolist():
            path = PurePosixPath(item.filename)
            canonical = path.as_posix().casefold()
            mode = (item.external_attr >> 16) & 0o170000
            total += item.file_size
            if (path.is_absolute() or ".." in path.parts or "\\" in item.filename
                or ":" in item.filename or canonical in seen or canonical == "."
                or mode not in {0, stat.S_IFDIR, stat.S_IFREG}
                or total > MAX_UNPACKED_BYTES):
                raise InstallError("Portable ZIP contains unsafe, duplicate or oversized entries")
            seen.add(canonical)
        zf.extractall(staging)


def recover_install(paths: Paths) -> bool:
    previous = paths.gcm_dir.with_name("gcm.previous")
    if (not paths.gcm_exe.is_file() and previous.is_dir() and not previous.is_symlink()
        and (previous / paths.gcm_exe.name).is_file() and not paths.gcm_dir.is_symlink()):
        if paths.gcm_dir.is_dir():
            if any(paths.gcm_dir.iterdir()):
                return False
            paths.gcm_dir.rmdir()
        previous.rename(paths.gcm_dir)
        return True
    return False


def install_portable(paths: Paths, archive: Path, version: str) -> Path:
    """Validate staging before replacing gcm/, keeping the previous install."""
    paths.ensure()
    recover_install(paths)
    previous = paths.gcm_dir.with_name("gcm.previous")
    if paths.gcm_dir.is_symlink() or previous.is_symlink():
        raise InstallError("Refusing to replace a linked GCM installation directory")
    with tempfile.TemporaryDirectory(prefix=".gcm-install-", dir=paths.home) as raw:
        staging = Path(raw)
        try:
            _checked_extract(Path(archive), staging)
        except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
            raise InstallError(f"Portable ZIP extraction failed: {exc}") from exc
        matches = list(staging.rglob(paths.gcm_exe.name))
        if len(matches) != 1 or not matches[0].is_file():
            raise InstallError("Portable ZIP must contain exactly one Game Cheats Manager.exe")
        new = matches[0].parent
        (new / ".gcm_version").write_text(version, encoding="utf-8")

        if not paths.gcm_exe.is_file() and any(paths.gcm_dir.iterdir()):
            raise InstallError("Existing unrecognized GCM directory was left untouched")
        had_install = paths.gcm_exe.is_file()
        if had_install:
            if previous.exists():
                if not (previous / paths.gcm_exe.name).is_file():
                    raise InstallError("Unrecognized rollback directory was left untouched")
                shutil.rmtree(previous)
            paths.gcm_dir.rename(previous)
        else:
            paths.gcm_dir.rmdir()
        try:
            new.rename(paths.gcm_dir)
        except OSError:
            if had_install:
                previous.rename(paths.gcm_dir)
            raise
        return paths.gcm_exe


def installed_version(paths: Paths) -> str:
    try:
        return (paths.gcm_dir / ".gcm_version").read_text(encoding="utf-8").strip()
    except OSError:
        return ""
