"""Export user-downloaded files without overwriting unmanaged content."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

MARKER = ".gcm-export.json"
OWNER = "gcm-launcher-export-v2"
NON_ENTRY = {"uninstall.exe", "unins000.exe", "setup.exe", "install.exe"}


def _digest(file: Path) -> str:
    digest = hashlib.sha256()
    with file.open("rb") as stream:
        for chunk in iter(lambda: stream.read(128 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _inventory(path: Path) -> dict[str, str]:
    files: dict[str, str] = {}
    for item in sorted(path.rglob("*")):
        if item.is_symlink() or not (item.is_file() or item.is_dir()):
            raise ValueError(f"Unsupported file or link: {item.name}")
        if item != path / MARKER:
            files[item.relative_to(path).as_posix()] = _digest(item) if item.is_file() else "directory"
    return files


def _sync_one(source: Path, export_root: Path, info: dict[str, Any]) -> dict[str, Any]:
    game = str(info.get("game_name") or source.name)
    origin = str(info.get("origin") or "gcm")
    slug = re.sub(r"[^A-Za-z0-9]+", "-", game.replace("'", "").replace("’", "")).strip("-")[:60]
    source_id = hashlib.sha256(json.dumps([origin, source.name], ensure_ascii=False).encode()).hexdigest()
    target = export_root / f"{slug or 'trainer'}-{source_id[:16]}"
    result = dict(game=game, origin=origin, version=str(info.get("version") or ""),
                  folder=str(target), trainer="", changed=False, warning="")
    if source.is_symlink() or (source / MARKER).exists() or (source / MARKER).is_symlink():
        return dict(result, warning="来源目录包含不支持的链接或保留文件，未同步。")

    # Copy only normal files; ignore files injected as symlinks or special files.
    source_files = _inventory(source)
    with tempfile.TemporaryDirectory(prefix=".gcm-export-", dir=export_root) as raw:
        stage = Path(raw) / "new"
        stage.mkdir()
        for name, signature in source_files.items():
            dest = stage / name
            if signature == "directory":
                dest.mkdir(parents=True, exist_ok=True)
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source / name, dest, follow_symlinks=False)

        # A uniquely identifiable EXE is the only automatic entry point. Keep the
        # canonical name in the same folder preserves companion-file lookup while
        # avoiding a second executable. The source tree is never renamed.
        exes = [stage / name for name, signature in source_files.items()
                if signature != "directory" and Path(name).suffix.lower() == ".exe"]
        if len(exes) == 1 and exes[0].name.lower() not in NON_ENTRY:
            entry = exes[0]
            if entry.name != "Trainer.exe":
                alias = entry.with_name("Trainer.exe")
                entry.rename(alias)
                entry = alias
            result["trainer"] = str(target / entry.relative_to(stage))
        else:
            result["warning"] = "未能唯一确定 EXE 入口，未创建 Trainer.exe 别名。"

        stage_files = _inventory(stage)
        marker = {"owner": OWNER, "source_id": source_id, "files": stage_files}
        (stage / MARKER).write_text(json.dumps(marker, indent=2, sort_keys=True), encoding="utf-8")

        backup_root = None
        previous = None
        if target.exists() or target.is_symlink():
            try:
                marker_path = target / MARKER
                if target.is_symlink() or marker_path.is_symlink():
                    raise ValueError()
                old = json.loads(marker_path.read_text(encoding="utf-8"))
                if (not isinstance(old, dict) or old.get("owner") != OWNER
                    or old.get("source_id") != source_id or _inventory(target) != old.get("files")):
                    raise ValueError()
            except (OSError, ValueError):
                return dict(result, trainer="", warning="导出目录不归插件管理或已被修改，保留现有文件。")
            if old == marker:
                return result
            backup_root = Path(tempfile.mkdtemp(prefix=".gcm-export-backup-", dir=export_root))
            previous = backup_root / "previous"
            try:
                target.rename(previous)
            except OSError:
                backup_root.rmdir()
                raise
        try:
            stage.rename(target)
        except OSError:
            if previous is not None and backup_root is not None:
                # If restoration itself fails, keep the backup on disk.
                previous.rename(target)
                backup_root.rmdir()
            raise
        if backup_root is not None:
            shutil.rmtree(backup_root, ignore_errors=True)
        return dict(result, changed=True)


def export_trainers(source_root: Path, export_root: Path) -> list[dict[str, Any]]:
    if not source_root.is_dir():
        return []
    export_root.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    for source in sorted(source_root.iterdir()):
        if source.is_symlink() or not source.is_dir():
            continue
        info_path = source / "gcm_info.json"
        if not info_path.is_file() or info_path.is_symlink():
            continue
        try:
            info = json.loads(info_path.read_text(encoding="utf-8"))
            if not isinstance(info, dict):
                raise ValueError("Invalid GCM metadata")
            results.append(_sync_one(source, export_root, info))
        except (OSError, ValueError) as exc:
            results.append(dict(game=source.name, trainer="", changed=False,
                                warning=f"同步失败：{exc}"))
    # Existing legacy exports and data for missing source folders are not removed.
    return results
