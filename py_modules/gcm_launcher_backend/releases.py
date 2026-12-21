"""Fetch GCM Portable release metadata/downloads from GitHub Releases."""

from __future__ import annotations

import hashlib
import json
import os
import re
import ssl
import tempfile
import urllib.request
from dataclasses import dataclass
from html import unescape
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

RELEASES_API = "https://api.github.com/repos/dyang886/Game-Cheats-Manager/releases/latest"
GITHUB_RELEASES_PAGE = "https://github.com/dyang886/Game-Cheats-Manager/releases/latest"
UPSTREAM_PATH = "/dyang886/Game-Cheats-Manager/releases/download/"
MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024
GITHUB_HEADERS = {"User-Agent": "gcm-launcher-decky/0.1"}


def _ssl_context() -> ssl.SSLContext:
    """Use system trust and supplement it with the bundled CA list."""
    context = ssl.create_default_context()
    try:
        import certifi

        context.load_verify_locations(cafile=certifi.where())
    except (ImportError, OSError):
        pass
    return context


class ReleaseError(RuntimeError):
    """Raised when the latest release cannot be resolved or downloaded."""


@dataclass(frozen=True)
class ReleaseAsset:
    tag: str
    name: str
    url: str
    size: int
    digest: str


def _latest_from_release_page(timeout: int = 30) -> ReleaseAsset:
    request = urllib.request.Request(GITHUB_RELEASES_PAGE, headers=GITHUB_HEADERS)
    try:
        with urllib.request.urlopen(
            request, timeout=timeout, context=_ssl_context()
        ) as response:
            final_url = response.geturl()
    except Exception as exc:  # noqa: BLE001
        raise ReleaseError(f"could not fetch latest release page: {exc}") from exc
    tag_match = re.search(r"/releases/tag/([^/?\"']+)", final_url)
    tag = unquote(tag_match.group(1)) if tag_match else "unknown"
    expanded_url = (
        "https://github.com/dyang886/Game-Cheats-Manager/releases/expanded_assets/"
        + quote(tag, safe="")
    )
    expanded_request = urllib.request.Request(expanded_url, headers=GITHUB_HEADERS)
    try:
        with urllib.request.urlopen(
            expanded_request, timeout=timeout, context=_ssl_context()
        ) as response:
            fragment = response.read().decode("utf-8", errors="replace")
    except Exception as exc:  # noqa: BLE001
        raise ReleaseError(f"could not load release assets for {tag}: {exc}") from exc
    for row in re.findall(r"<li\b[^>]*>(.*?)</li>", fragment, flags=re.S):
        link = re.search(r'href="([^"]*?/releases/download/[^"]+)"', row)
        if not link:
            continue
        href = unescape(link.group(1))
        url = href if href.startswith("https://") else f"https://github.com{href}"
        name = unquote(Path(urlsplit(url).path).name)
        digest = re.search(r"sha256:([a-fA-F0-9]{64})\b", row)
        if "Portable" in name and name.lower().endswith(".zip") and digest:
            candidate = ReleaseAsset(tag=tag, name=name, url=url, size=0, digest=digest.group(1))
            _validate_upstream(candidate)
            return candidate
    raise ReleaseError(f"no checksummed Portable zip asset found on release page {tag}")


def _validate_upstream(asset: ReleaseAsset) -> None:
    url = urlsplit(asset.url)
    path = unquote(url.path)
    if (url.scheme != "https" or url.netloc != "github.com" or url.query or url.fragment
        or path != UPSTREAM_PATH + asset.tag + "/" + asset.name):
        raise ReleaseError("Portable ZIP download URL is not an official GCM release asset")


def fetch_latest(
    api_url: str = RELEASES_API,
    timeout: int = 30,
    allow_page_fallback: bool = True,
) -> ReleaseAsset:
    request = urllib.request.Request(api_url, headers=GITHUB_HEADERS)
    try:
        with urllib.request.urlopen(
            request, timeout=timeout, context=_ssl_context()
        ) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        if not allow_page_fallback or api_url != RELEASES_API:
            raise ReleaseError(f"could not fetch latest release: {exc}") from exc
        return _latest_from_release_page(timeout=timeout)

    tag = str(payload.get("tag_name") or "unknown")
    assets = payload.get("assets") or []
    for asset in assets:
        name = str(asset.get("name") or "")
        if "Portable" in name and name.lower().endswith(".zip"):
            match = re.fullmatch(r"sha256:([a-fA-F0-9]{64})", str(asset.get("digest") or ""))
            if not match:
                continue
            candidate = ReleaseAsset(
                tag=tag, name=name, url=str(asset.get("browser_download_url") or ""),
                size=int(asset.get("size") or 0), digest=match.group(1),
            )
            if api_url == RELEASES_API:
                _validate_upstream(candidate)
            return candidate
    if not allow_page_fallback or api_url != RELEASES_API:
        raise ReleaseError(f"no Portable zip asset with a SHA-256 digest found in release {tag}")
    return _latest_from_release_page(timeout=timeout)


def download_asset(asset: ReleaseAsset, destination: Path, chunk_size: int = 128 * 1024) -> Path:
    if (not re.fullmatch(r"[A-Za-z0-9._-]+\.zip", asset.name, re.I)
        or not re.fullmatch(r"[a-fA-F0-9]{64}", asset.digest)
        or not 0 <= asset.size <= MAX_DOWNLOAD_BYTES):
        raise ReleaseError("invalid Portable ZIP metadata")
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / asset.name
    request = urllib.request.Request(asset.url, headers=GITHUB_HEADERS)
    fd, raw_temp = tempfile.mkstemp(prefix=f".{asset.name}.", suffix=".part", dir=destination)
    os.close(fd)
    temp_path = Path(raw_temp)
    digest = hashlib.sha256()
    count = 0
    try:
        with urllib.request.urlopen(
            request, timeout=120, context=_ssl_context()
        ) as response, temp_path.open("wb") as out:
            if urlsplit(asset.url).netloc == "github.com":
                final = urlsplit(response.geturl())
                if final.scheme != "https" or final.netloc not in {
                    "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com",
                }:
                    raise ReleaseError("Unexpected Portable ZIP redirect")
            for chunk in iter(lambda: response.read(chunk_size), b""):
                count += len(chunk)
                if count > (asset.size or MAX_DOWNLOAD_BYTES):
                    raise ReleaseError("Portable ZIP exceeds expected size")
                digest.update(chunk)
                out.write(chunk)
        if asset.size and count != asset.size:
            raise ReleaseError("Portable ZIP size mismatch")
        if digest.hexdigest() != asset.digest.lower():
            raise ReleaseError("Portable ZIP SHA-256 mismatch")
        temp_path.replace(target)
        return target
    except Exception as exc:  # noqa: BLE001
        raise ReleaseError(f"download failed for {asset.name}: {exc}") from exc
    finally:
        temp_path.unlink(missing_ok=True)
