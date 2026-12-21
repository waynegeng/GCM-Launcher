from __future__ import annotations

import asyncio
import json
import logging
import subprocess
import sys
import types
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest
import vdf

from gcm_launcher_backend.export import MARKER, _inventory
from gcm_launcher_backend.installer import InstallError, install_portable, recover_install
from gcm_launcher_backend.releases import ReleaseAsset, ReleaseError, download_asset
from gcm_launcher_backend.shortcuts import signed_appid
from gcm_launcher_backend.steam import resolve_user_config_dir
from test_releases import _make_server


def _proton(steam: Path, name: str, output: str) -> Path:
    root = steam / "compatibilitytools.d" / name
    root.mkdir(parents=True)
    script = root / "proton"
    script.write_text(f"#!/bin/sh\nprintf '%s\\n' '{output}'\n", encoding="utf-8")
    script.chmod(0o755)
    return root


def test_select_new_proton_via_decky_without_rewriting_vdf(service, fake_steam_root, monkeypatch):
    monkeypatch.setenv("GCM_LAUNCHER_STEAM_ROOT", str(fake_steam_root))
    monkeypatch.setitem(sys.modules, "decky", types.SimpleNamespace(logger=logging.getLogger("test")))
    from main import Plugin

    first = _proton(fake_steam_root, "GE-Proton One", "one")
    second = _proton(fake_steam_root, "GE-Proton 'Two'", "two")
    plugin = Plugin()
    plugin.service = service
    asyncio.run(plugin.set_proton(str(first)))
    info = asyncio.run(plugin.ensure_shortcut())
    vdf_file = Path(info["shortcuts_path"])
    vdf_bytes = vdf_file.read_bytes()

    assert subprocess.check_output([str(service.paths.launcher_path)], text=True).strip() == "one"
    # Legacy v0.1.2 saved the choice without regenerating the wrapper.
    service.config.set("proton_path", str(second))
    service.config.save()
    assert asyncio.run(plugin.status())["proton_path"] == str(second)
    assert subprocess.check_output([str(service.paths.launcher_path)], text=True).strip() == "one"
    asyncio.run(plugin.set_proton(str(second)))
    assert subprocess.check_output([str(service.paths.launcher_path)], text=True).strip() == "two"
    assert vdf_file.read_bytes() == vdf_bytes
    assert asyncio.run(plugin.status())["proton_path"] == str(second)
    asyncio.run(plugin._uninstall())
    assert service.paths.launcher_path.exists() and vdf_file.read_bytes() == vdf_bytes


def test_ambiguous_accounts_and_foreign_shortcut_are_not_written(service, fake_steam_root, monkeypatch):
    monkeypatch.setenv("GCM_LAUNCHER_STEAM_ROOT", str(fake_steam_root))
    choice = _proton(fake_steam_root, "GE-Proton One", "one")
    service.set_proton(str(choice))
    login = fake_steam_root / "config" / "loginusers.vdf"
    second = "76561197960265729"
    first = "76561198238409834"
    login.write_text(vdf.dumps({"users": {first: {"AutoLogin": "1"}, second: {"AutoLogin": "1"}}}))
    assert resolve_user_config_dir(fake_steam_root) is None
    with pytest.raises(RuntimeError, match="Steam account is ambiguous"):
        service.ensure_shortcut()
    assert not service.paths.launcher_path.exists()

    login.write_text(vdf.dumps({"users": {first: {"MostRecent": "1"}, second: {}}}))
    other = fake_steam_root / "userdata" / str(int(second) & 0xFFFFFFFF) / "config" / "shortcuts.vdf"
    other.parent.mkdir(parents=True)
    other.write_bytes(b"do not read or write this other account")
    path = fake_steam_root / "userdata" / "278144106" / "config" / "shortcuts.vdf"
    foreign = {"shortcuts": {"0": {"appid": signed_appid(str(service.paths.launcher_path)),
                                    "Exe": '"/usr/bin/other-app"'}}}
    data = vdf.binary_dumps(foreign)
    path.write_bytes(data)
    with pytest.raises(RuntimeError, match="not owned"):
        service.ensure_shortcut()
    assert service.remove_shortcut() == {"removed": False}
    assert path.read_bytes() == data
    path.unlink()
    assert service.ensure_shortcut()["restart_required"]
    assert service.remove_shortcut() == {"removed": True}
    assert other.read_bytes() == b"do not read or write this other account"


def _trainer(root, name, game="同名游戏", origin="same", exes=("one.exe",)):
    folder = root / name
    folder.mkdir(parents=True)
    for exe in exes:
        (folder / exe).write_bytes(b"synthetic file, not an executable")
    (folder / "gcm_info.json").write_text(json.dumps({"game_name": game, "origin": origin, "version": "1"}))
    return folder


def test_distinct_export_ownership_and_no_guess(service):
    source = service.paths.trainer_dir
    first = _trainer(source, "source-a")
    _trainer(source, "source-b")
    _trainer(source, "source-c", exes=("a.exe", "b.exe"))
    old = service.paths.export_dir / "trainer"
    old.mkdir()
    (old / "unmanaged.txt").write_text("keep this")
    a, b, c = service.sync_trainers()
    assert len({item["folder"] for item in (a, b, c)}) == 3
    assert all(Path(item["trainer"]).is_file() for item in (a, b))
    assert c["trainer"] == "" and c["warning"]
    assert not (Path(c["folder"]) / "Trainer.exe").exists()
    assert (old / "unmanaged.txt").read_text() == "keep this"
    assert not any(item["changed"] for item in service.sync_trainers())
    user_file = Path(a["folder"]) / "my-notes.txt"
    user_file.write_text("mine")
    (first / "one.exe").write_bytes(b"updated test data")
    a, *_ = service.sync_trainers()
    assert a["trainer"] == "" and "保留" in a["warning"]
    assert user_file.read_text() == "mine"


def test_rc1_export_migrates_to_single_exe_in_place(service):
    first = _trainer(service.paths.trainer_dir, "one-source")
    (first / "data.ini").write_text("companion", encoding="utf-8")
    initial = service.sync_trainers()[0]
    target = Path(initial["folder"])
    alias = Path(initial["trainer"])
    # Model the verified rc.1 layout (the real EXE and its duplicate alias).
    (target / "one.exe").write_bytes(alias.read_bytes())
    marker_path = target / MARKER
    marker = json.loads(marker_path.read_text(encoding="utf-8"))
    marker["files"] = _inventory(target)
    marker_path.write_text(json.dumps(marker), encoding="utf-8")

    migrated = service.sync_trainers()[0]
    assert migrated["changed"] and migrated["trainer"] == initial["trainer"]
    assert [file.name for file in target.glob("*.exe")] == ["Trainer.exe"]
    assert (first / "one.exe").read_bytes() == alias.read_bytes()
    assert (target / "data.ini").read_text(encoding="utf-8") == "companion"
    assert not service.sync_trainers()[0]["changed"]


def test_bad_checksum_never_becomes_zip(service, tmp_path):
    from gcm_launcher_backend.releases import fetch_latest
    server, thread = _make_server(tmp_path)
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/latest"
        asset = fetch_latest(api_url=url)
        with pytest.raises(ReleaseError, match="SHA-256 mismatch"):
            download_asset(replace(asset, digest="0" * 64), service.paths.download_dir)
        assert list(service.paths.download_dir.iterdir()) == []
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _zip(tmp, name, contents, exe="Game Cheats Manager.exe"):
    path = tmp / name
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(exe, contents)
    return path


def test_same_or_older_release_skips_download(service, tmp_path, monkeypatch):
    import gcm_launcher_backend.service as backend

    paths = service.paths
    install_portable(paths, _zip(tmp_path, "first.zip", "unchanged"), "v2.10.0")
    def fail(*args):
        raise AssertionError("download attempted for same or older version")

    monkeypatch.setattr(backend, "download_asset", fail)
    for version in ("v2.10.0", "v2.9.9"):
        monkeypatch.setattr(backend, "fetch_latest", lambda: ReleaseAsset(version, "", "", 0, ""))
        assert service.install()["changed"] is False
    assert paths.gcm_exe.read_text() == "unchanged"


def test_stage_validation_and_commit_failure_preserve_old_data(service, tmp_path, monkeypatch):
    paths = service.paths
    old = _zip(tmp_path, "first.zip", "old")
    new = _zip(tmp_path, "second.zip", "new")
    broken = _zip(tmp_path, "broken.zip", "irrelevant", exe="only-readme.txt")
    install_portable(paths, old, "v1.0.0")
    (paths.prefix_dir / "user-data").write_text("untouched")
    with pytest.raises(InstallError):
        install_portable(paths, broken, "v1.1.0")
    assert paths.gcm_exe.read_text() == "old"
    original = Path.rename

    def reject_replace(src, dest):
        if src.name.startswith(".gcm-install-") and dest == paths.gcm_dir:
            raise OSError("fake commit failure")
        return original(src, dest)

    with monkeypatch.context() as m:
        m.setattr(Path, "rename", reject_replace)
        with pytest.raises(OSError, match="fake commit failure"):
            install_portable(paths, new, "v1.1.0")
    assert paths.gcm_exe.read_text() == "old"
    assert (paths.prefix_dir / "user-data").read_text() == "untouched"
    install_portable(paths, new, "v1.1.0")
    prior = paths.gcm_dir.with_name("gcm.previous") / paths.gcm_exe.name
    assert paths.gcm_exe.read_text() == "new" and prior.read_text() == "old"


def test_recover_interrupted_rename(service, tmp_path):
    paths = service.paths
    install_portable(paths, _zip(tmp_path, "first.zip", "old"), "v1.0.0")
    paths.gcm_dir.rename(paths.gcm_dir.with_name("gcm.previous"))
    paths.ensure()
    assert recover_install(paths)
    assert paths.gcm_exe.read_text() == "old"
