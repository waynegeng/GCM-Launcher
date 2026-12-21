from __future__ import annotations

import asyncio
import logging
import sys
import types
from pathlib import Path

import pytest
import vdf

import gcm_launcher_backend.service as backend
from gcm_launcher_backend.artwork import PNG_SIGNATURE
from gcm_launcher_backend.shortcuts import build_entry, signed_appid


@pytest.fixture
def artwork_setup(service, fake_steam_root, monkeypatch, tmp_path):
    monkeypatch.setenv("GCM_LAUNCHER_STEAM_ROOT", str(fake_steam_root))
    source = tmp_path / "bundled-art"
    source.mkdir()
    for name in ("portrait", "landscape", "hero", "logo", "icon", "promo"):
        (source / f"{name}.png").write_bytes(PNG_SIGNATURE + bytes(name, "ascii"))
    monkeypatch.setattr(backend, "ARTWORK_DIR", source)
    proton = fake_steam_root / "compatibilitytools.d" / "test-Proton"
    proton.mkdir(parents=True)
    (proton / "proton").write_bytes(b"not an executable")
    cfg = fake_steam_root / "userdata" / "278144106" / "config"
    other = fake_steam_root / "userdata" / "1" / "config"
    other.mkdir(parents=True)
    appid = signed_appid(str(service.paths.launcher_path))
    return cfg, other, appid


def test_decky_shortcut_installs_all_slots_and_repairs_older_install(service, artwork_setup, monkeypatch):
    cfg, other, appid = artwork_setup
    monkeypatch.setitem(sys.modules, "decky", types.SimpleNamespace(logger=logging.getLogger("test")))
    from main import Plugin

    plugin = Plugin()
    plugin.service = service
    result = asyncio.run(plugin.ensure_shortcut())
    assert result["restart_required"]
    assert sorted(result["artwork_added"]) == ["hero", "icon", "landscape", "logo", "portrait"]
    assert result["appid"] == appid
    assert not (other / "grid").exists()
    assert not result["artwork_warnings"]
    grid = cfg / "grid"
    number = appid & 0xFFFFFFFF
    assert sorted(p.name for p in grid.iterdir()) == sorted(
        [f"{number}{suffix}.png" for suffix in ("p", "", "_hero", "_logo", "_icon")]
    )
    file = cfg / "shortcuts.vdf"
    raw = file.read_bytes()
    old = vdf.binary_loads(raw)
    icon = old["shortcuts"]["0"]["icon"]
    assert icon == str((grid / f"{number}_icon.png").resolve())
    assert all(p.stat().st_mode & 0o777 == 0o644 for p in grid.iterdir())

    # No repeated mutation when no missing slots or fields remain.
    assert not asyncio.run(plugin.ensure_shortcut())["restart_required"]
    assert file.read_bytes() == raw

    # An older VDF entry without an icon, but with custom art and metadata;
    # refilling must preserve its ID and custom data.
    legacy = old["shortcuts"]["0"]
    legacy["icon"] = ""
    legacy["LastPlayTime"] = 1234
    file.write_bytes(vdf.binary_dumps(old))
    (grid / f"{number}_hero.png").unlink()
    (grid / f"{number}_hero.JPEG").write_bytes(b"personal background")
    (grid / f"{number}p.png").unlink()
    patch = asyncio.run(plugin.ensure_shortcut())
    assert patch["artwork_added"] == ["portrait"]
    assert not (grid / f"{number}_hero.png").exists()
    assert (grid / f"{number}_hero.JPEG").read_bytes() == b"personal background"
    repaired = vdf.binary_loads(file.read_bytes())["shortcuts"]["0"]
    assert repaired["icon"] == icon
    assert repaired["appid"] == appid
    assert repaired["LastPlayTime"] == 1234


def test_customer_icon_and_linked_grid_are_not_modified(service, artwork_setup, tmp_path):
    cfg, _, appid = artwork_setup
    first = service.ensure_shortcut()
    file = cfg / "shortcuts.vdf"
    data = vdf.binary_loads(file.read_bytes())
    assert first["appid"] == appid
    entry = data["shortcuts"]["0"]
    entry["icon"] = "/custom/icon.png"
    file.write_bytes(vdf.binary_dumps(data))
    raw = file.read_bytes()

    grid = cfg / "grid"
    preserved = tmp_path / "original-grid"
    grid.rename(preserved)
    other = tmp_path / "unrelated"
    other.mkdir()
    grid.symlink_to(other, target_is_directory=True)
    result = service.ensure_shortcut()
    assert result["artwork_warnings"] and not list(other.iterdir())
    assert file.read_bytes() == raw

    grid.unlink()
    preserved.rename(grid)
    icon = grid / f"{appid & 0xFFFFFFFF}_icon.png"
    icon.unlink()
    result = service.ensure_shortcut()
    assert not icon.exists() and result["artwork_added"] == []
    assert file.read_bytes() == raw


def test_unowned_collision_does_not_add_artwork(service, artwork_setup):
    cfg, _, appid = artwork_setup
    data = {"shortcuts": {"0": {"appid": appid, "Exe": '"/usr/bin/unowned"'}}}
    raw = vdf.binary_dumps(data)
    file = cfg / "shortcuts.vdf"
    file.write_bytes(raw)
    with pytest.raises(RuntimeError, match="not owned"):
        service.ensure_shortcut()
    assert file.read_bytes() == raw
    assert not (cfg / "grid").exists()

def test_duplicate_owned_shortcut_ids_fail_closed(service, artwork_setup):
    cfg, _, appid = artwork_setup
    entry = build_entry(str(service.paths.launcher_path), appid)
    data = {"shortcuts": {"0": entry, "1": entry}}
    raw = vdf.binary_dumps(data)
    file = cfg / "shortcuts.vdf"
    file.write_bytes(raw)
    with pytest.raises(RuntimeError, match="multiple matching"):
        service.ensure_shortcut()
    assert file.read_bytes() == raw
    assert not (cfg / "grid").exists()
