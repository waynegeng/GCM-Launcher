"""Place bundled defaults in Steam's per-account artwork directory."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
SLOT_SUFFIX = {
    "portrait": "p",
    "landscape": "",
    "hero": "_hero",
    "logo": "_logo",
    "icon": "_icon",
}
MAX_ART_BYTES = 16 * 1024 * 1024


def install_defaults(config_dir: Path, artwork_dir: Path, appid: int, *, custom_icon: bool
                     ) -> tuple[list[str], Path | None, list[str]]:
    """Fill empty slots; never overwrite or delete an existing grid file."""
    grid = config_dir / "grid"
    added: list[str] = []
    warnings: list[str] = []
    icon: Path | None = None
    if not artwork_dir.is_dir():
        return added, icon, ["Bundled Steam artwork is missing"]
    try:
        if grid.is_symlink():
            raise OSError("Steam artwork grid is linked")
        grid.mkdir(parents=True, exist_ok=True)
        present: dict[str, list[Path]] = {}
        for item in grid.iterdir():
            present.setdefault(item.stem.casefold(), []).append(item)
    except OSError as exc:
        return added, icon, [f"Could not open Steam artwork grid: {exc}"]

    unsigned_id = appid & 0xFFFFFFFF
    for slot, suffix in SLOT_SUFFIX.items():
        stem = f"{unsigned_id}{suffix}"
        source = artwork_dir / f"{slot}.png"
        dest = grid / f"{stem}.png"
        if slot == "icon" and custom_icon:
            continue
        if stem in present:
            # If exactly the bundled icon was installed previously, its stable
            # absolute path can also fill an old shortcut's blank icon field.
            if (slot == "icon" and present[stem] == [dest]
                and not dest.is_symlink() and not source.is_symlink()):
                try:
                    if (source.is_file() and dest.is_file()
                        and 8 < source.stat().st_size == dest.stat().st_size <= MAX_ART_BYTES
                        and dest.read_bytes() == source.read_bytes()):
                        icon = dest.resolve()
                except OSError:
                    pass
            continue
        try:
            if source.is_symlink() or not source.is_file() or not 8 < source.stat().st_size <= MAX_ART_BYTES:
                raise OSError("Bundled file is missing or invalid")
            payload = source.read_bytes()
            if not payload.startswith(PNG_SIGNATURE):
                raise OSError("Bundled file is not a PNG")
            # Link a complete temporary file without ever replacing an existing
            # destination, including one created between the listing and write.
            fd, filename = tempfile.mkstemp(prefix=".gcm-artwork-", suffix=".tmp", dir=grid)
            temp = Path(filename)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(payload)
                    os.fchmod(stream.fileno(), 0o644)
                os.link(temp, dest)
            finally:
                temp.unlink(missing_ok=True)
        except FileExistsError:
            continue
        except OSError as exc:
            warnings.append(f"{slot}: {exc}")
        else:
            added.append(slot)
            if slot == "icon":
                icon = dest.resolve()
    return added, icon, warnings
