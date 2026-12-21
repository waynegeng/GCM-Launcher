"""High-level backend facade used by the Decky Plugin class and CLI."""

from __future__ import annotations

import fcntl
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import Config
from .export import export_trainers
from .installer import InstallError, install_portable, installed_version, recover_install
from .launcher import write_launcher
from .paths import Paths
from .proton import ProtonOption, default_proton, discover_proton_options
from .releases import ReleaseAsset, download_asset, fetch_latest
from .shortcuts import ensure_shortcut, remove_shortcut, shortcut_exists, signed_appid
from .steam import find_steam_root, resolve_user_config_dir


def _version_key(tag: str) -> tuple | None:
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:-([A-Za-z0-9.-]+))?(?:\+[A-Za-z0-9.-]+)?", tag)
    if not match:
        return None
    prerelease = match.group(4)
    parts = tuple((0, int(part)) if part.isdecimal() else (1, part)
                  for part in prerelease.split(".")) if prerelease else ()
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)), not prerelease, parts)


PLUGIN_ROOT = Path(__file__).resolve().parents[2]
# Decky's store builder flattens defaults/ into the installed plugin root.
ARTWORK_DIR = PLUGIN_ROOT / "artwork"
if not ARTWORK_DIR.is_dir():
    ARTWORK_DIR = PLUGIN_ROOT / "defaults" / "artwork"


@dataclass
class Service:
    paths: Paths
    config: Config

    @classmethod
    def create(cls, home: Path | str | None = None) -> Service:
        paths = Paths.create(home)
        paths.ensure()
        config = Config(paths.config_path)
        return cls(paths=paths, config=config)

    def log(self) -> logging.Logger:
        logger = logging.getLogger("gcm_launcher")
        if not logger.handlers:
            self.paths.log_dir.mkdir(parents=True, exist_ok=True)
            handler = logging.FileHandler(self.paths.log_file, encoding="utf-8")
            handler.setFormatter(
                logging.Formatter("%(asctime)s %(levelname)s %(message)s")
            )
            logger.addHandler(handler)
            logger.setLevel(logging.INFO)
        return logger

    @property
    def steam_root(self) -> Path | None:
        configured = self.config.get("steam_root")
        if configured:
            return Path(configured)
        return find_steam_root()

    def proton_options(self) -> list[dict[str, str]]:
        root = self.steam_root
        if root is None:
            return []
        return [
            {"root": str(option.root), "name": option.name, "display": option.display}
            for option in discover_proton_options(root)
        ]

    def selected_proton(self) -> ProtonOption | None:
        configured = self.config.get("proton_path")
        if configured:
            option = ProtonOption(
                root=Path(configured),
                name=Path(configured).name,
                display=Path(configured).name,
            )
            if option.proton_script.is_file():
                return option
        root = self.steam_root
        return default_proton(root) if root else None

    def status(self, include_latest: bool = False) -> dict[str, Any]:
        installed = self.paths.gcm_exe.exists()
        version = installed_version(self.paths)
        config_dir = resolve_user_config_dir(self.steam_root) if self.steam_root else None
        launcher_path = str(self.paths.launcher_path)
        appid = signed_appid(launcher_path)
        latest: ReleaseAsset | None = None
        latest_error = ""
        if include_latest:
            try:
                latest = fetch_latest()
            except Exception as exc:  # noqa: BLE001
                latest_error = str(exc)
        return {
            "installed": installed,
            "version": version,
            "latest": {"tag": latest.tag, "name": latest.name} if latest else None,
            "latest_error": latest_error,
            "shortcut": bool(appid and config_dir and shortcut_exists(config_dir, appid, launcher_path)),
            "shortcut_appid": appid,
            "proton_options": self.proton_options(),
            "proton_path": str(self.selected_proton().root) if self.selected_proton() else "",
            "trainer_dir": str(self.paths.trainer_dir),
            "export_dir": str(self.paths.export_dir),
            "log_file": str(self.paths.log_file),
            "home": str(self.paths.home),
        }

    def latest_status(self) -> dict[str, Any]:
        try:
            asset = fetch_latest()
            return {"tag": asset.tag, "name": asset.name}
        except Exception as exc:  # noqa: BLE001
            return {"error": str(exc)}

    def sync_trainers(self) -> list[dict[str, Any]]:
        return export_trainers(self.paths.trainer_dir, self.paths.export_dir)

    def install(self) -> dict[str, Any]:
        logger = self.log()
        with (self.paths.home / ".install.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            recover_install(self.paths)
            asset = fetch_latest()
            if self.paths.gcm_exe.is_file():
                current = installed_version(self.paths)
                existing = _version_key(current)
                offered = _version_key(asset.tag)
                if not current or existing is None or offered is None:
                    raise InstallError("Cannot compare installed and offered GCM versions; existing files retained")
                if existing >= offered:
                    return {"version": current, "exe": str(self.paths.gcm_exe), "changed": False}

            logger.info("installing GCM %s from %s", asset.tag, asset.name)
            zip_path = download_asset(asset, self.paths.download_dir)
            try:
                install_portable(self.paths, zip_path, asset.tag)
            finally:
                try:
                    zip_path.unlink(missing_ok=True)
                except OSError:
                    logger.warning("Could not clean up the Portable ZIP", exc_info=True)
            return {"version": asset.tag, "exe": str(self.paths.gcm_exe), "changed": True}

    def set_proton(self, proton_root: str) -> dict[str, str]:
        proton = Path(proton_root)
        if not (proton / "proton").is_file():
            raise ValueError(f"proton binary not found under {proton_root}")
        steam_root = self.steam_root
        if steam_root is None:
            raise RuntimeError("Steam installation not found")
        if not any(option.root.resolve() == proton.resolve()
                   for option in discover_proton_options(steam_root)):
            raise ValueError("Select a Proton installation discovered by the plugin")
        if self.paths.launcher_path.is_file():
            write_launcher(self.paths, str(proton), str(steam_root))
        self.config.set("steam_root", str(steam_root))
        self.config.set("proton_path", str(proton))
        self.config.save()
        return {"proton_path": str(proton)}

    def ensure_shortcut(self) -> dict[str, Any]:
        steam_root = self.steam_root
        if steam_root is None:
            raise RuntimeError("Steam installation not found")
        proton = self.selected_proton()
        if proton is None:
            raise RuntimeError("no Proton compatibility tool found")
        if resolve_user_config_dir(steam_root) is None:
            raise RuntimeError("Steam account is ambiguous; log in to the intended account first")
        launcher = self.paths.launcher_path
        result = ensure_shortcut(self.paths, steam_root, str(launcher), ARTWORK_DIR)
        write_launcher(self.paths, str(proton.root), str(steam_root))
        appid = int(result["appid"])
        self.config.set("shortcut_appid", appid)
        self.config.set("launcher_path", str(launcher))
        self.config.save()
        return result

    def remove_shortcut(self) -> dict[str, bool]:
        steam_root = self.steam_root
        launcher_path = str(self.paths.launcher_path)
        appid = signed_appid(launcher_path)
        if steam_root is None:
            return {"removed": False}
        removed = remove_shortcut(self.paths, steam_root, appid, launcher_path)
        self.config.set("shortcut_appid", None)
        self.config.save()
        return {"removed": removed}
