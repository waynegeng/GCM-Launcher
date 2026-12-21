"""Locate the active Steam user's configuration directories."""

from __future__ import annotations

import os
from pathlib import Path


def find_steam_root() -> Path | None:
    configured = os.environ.get("GCM_LAUNCHER_STEAM_ROOT")
    if configured:
        root = Path(configured)
        return root if root.is_dir() else None
    candidates = [
        Path.home() / ".local" / "share" / "Steam",
        Path.home() / ".steam" / "steam",
    ]
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return None


def _active_account_id(steam_root: Path) -> int | None:
    login_users = steam_root / "config" / "loginusers.vdf"
    if login_users.exists():
        try:
            import vdf

            data = vdf.load(login_users.open(encoding="utf-8", errors="replace"))
        except Exception:  # noqa: BLE001
            return None
        users = data.get("users", {}) if isinstance(data, dict) else {}
        if isinstance(users, dict) and users:
            valid = [(sid, info) for sid, info in users.items()
                     if isinstance(sid, str) and sid.isdecimal() and isinstance(info, dict)]
            recent = [(sid, info) for sid, info in valid if str(info.get("MostRecent")) == "1"]
            if len(recent) == 1:
                return int(recent[0][0]) & 0xFFFFFFFF
            if len(valid) == 1 and len(users) == 1:
                return int(valid[0][0]) & 0xFFFFFFFF
            # AutoLogin and mtime are guesses, not confirmation of the desired account.
            return None

    userdata = steam_root / "userdata"
    if userdata.is_dir():
        account_dirs = [item for item in userdata.iterdir()
                        if item.is_dir() and item.name.isascii() and item.name.isdecimal()
                        and int(item.name) != 0]
        if len(account_dirs) == 1:
            return int(account_dirs[0].name)
    return None


def resolve_user_config_dir(steam_root: Path | str | None = None) -> Path | None:
    root = Path(steam_root) if steam_root else find_steam_root()
    if root is None:
        return None
    account_id = _active_account_id(root)
    if account_id is None:
        return None
    return root / "userdata" / str(account_id) / "config"
