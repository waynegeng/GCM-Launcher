from pathlib import Path
import struct

from gcm_launcher_backend.artwork import PNG_SIGNATURE
from gcm_launcher_backend.service import ARTWORK_DIR


def test_default_assets_resolve_and_have_steam_dimensions():
    dimensions = {
        "portrait": (600, 900),
        "landscape": (920, 430),
        "hero": (3840, 1240),
        "logo": (1280, 352),
        "icon": (256, 256),
        "promo": (1600, 900),
    }
    root = Path(__file__).resolve().parents[1]
    assert ARTWORK_DIR in {root / "artwork", root / "defaults" / "artwork"}
    for name, size in dimensions.items():
        header = (ARTWORK_DIR / f"{name}.png").read_bytes()[:26]
        assert header[:8] == PNG_SIGNATURE
        assert header[12:16] == b"IHDR"
        assert struct.unpack_from(">II", header, 16) == size
        if name in {"logo", "icon"}:
            assert header[25] == 6  # Truecolour with alpha.
