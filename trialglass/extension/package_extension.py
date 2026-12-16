"""Deterministic Cross-Browser (Chrome + Firefox) Manifest V3 v2.0.0 Release Packager (`extension/package_extension.py`).

1. Generates CWS-compliant padded PNG icons (`icons/icon16.png`, `icons/icon48.png`, `icons/icon128.png` with 96x96
   centered active artwork inside a 16px transparent margin per Chrome Web Store icon guidelines — `M3`).
2. Validates `manifest.json` (`manifest_version == 3`, `version == "2.0.0"`, `len(name) <= 45` Mozilla AMO limit,
   `len(description) <= 132` Chrome Web Store limit, background `service_worker` + `scripts`, `gecko` + `gecko_android`
   `data_collection_permissions: ["none"]`, zero wildcard `optional_host_permissions`).
3. Enforces `T5` statutory anti-SLAPP banned-word linting across 100% of packaged extension files.
4. Emits deterministic, byte-reproducible `trialglass/extension/trialglass-mv3-v2.0.0.zip` (normalizing `\r\n` -> `\n`
   on text entries inside the zip so SHA-256 is identical across Windows and Linux!).
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import struct
from typing import Dict, Tuple
import zipfile
import zlib

from trialglass.pipeline.consort_5element_differ import lint_defamation_banlist

EXTENSION_DIR = Path(__file__).resolve().parent
EXPECTED_EXTENSION_VERSION = "2.0.0"
ZIP_OUTPUT_PATH = EXTENSION_DIR / f"trialglass-mv3-v{EXPECTED_EXTENSION_VERSION}.zip"
UNPACKED_DIST_DIR = EXTENSION_DIR / "dist_unpacked"

PACKAGED_RELATIVE_FILES = (
    "manifest.json",
    "background.js",
    "content_badge.js",
    "options.html",
    "options.js",
    "icons/icon16.png",
    "icons/icon48.png",
    "icons/icon128.png",
)


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def render_brand_icon_png(size: int) -> bytes:
    """Render a CWS-compliant padded rounded-square navy/royal-blue TrialGlass badge PNG in pure Python.

    For `size == 128`, places a `96x96` rounded icon centered inside a `16px` (`12.5%`) transparent margin
    as recommended by Chrome Web Store artwork specifications (`M3`).
    """
    navy: Tuple[int, int, int, int] = (15, 41, 66, 255)
    accent: Tuple[int, int, int, int] = (23, 92, 211, 255)
    green_dot: Tuple[int, int, int, int] = (18, 183, 106, 255)
    white: Tuple[int, int, int, int] = (255, 255, 255, 255)
    transparent: Tuple[int, int, int, int] = (0, 0, 0, 0)

    margin = 16 if size == 128 else (6 if size == 48 else 0)
    inner = size - 2 * margin
    radius = max(2, inner // 5)
    rows = bytearray()

    for y in range(size):
        rows.append(0)
        for x in range(size):
            if x < margin or x >= size - margin or y < margin or y >= size - margin:
                rows.extend(transparent)
                continue

            ix = x - margin
            iy = y - margin
            dx = 0
            if ix < radius:
                dx = radius - ix
            elif ix >= inner - radius:
                dx = ix - (inner - radius - 1)
            dy = 0
            if iy < radius:
                dy = radius - iy
            elif iy >= inner - radius:
                dy = iy - (inner - radius - 1)

            if dx * dx + dy * dy > radius * radius:
                rgba = transparent
            else:
                nx = ix / max(1, inner - 1)
                ny = iy / max(1, inner - 1)
                dot_dist = (nx - 0.78) ** 2 + (ny - 0.22) ** 2
                in_t_top = 0.16 <= nx <= 0.48 and 0.24 <= ny <= 0.35
                in_t_stem = 0.27 <= nx <= 0.38 and 0.24 <= ny <= 0.76
                in_g_top = 0.50 <= nx <= 0.80 and 0.38 <= ny <= 0.47
                in_g_left = 0.48 <= nx <= 0.58 and 0.38 <= ny <= 0.76
                in_g_bottom = 0.50 <= nx <= 0.80 and 0.67 <= ny <= 0.76
                in_g_right_low = 0.71 <= nx <= 0.81 and 0.54 <= ny <= 0.76
                in_g_crossbar = 0.63 <= nx <= 0.81 and 0.54 <= ny <= 0.62
                in_tg = (
                    in_t_top
                    or in_t_stem
                    or in_g_top
                    or in_g_left
                    or in_g_bottom
                    or in_g_right_low
                    or in_g_crossbar
                )

                if dot_dist <= 0.016:
                    rgba = green_dot
                elif in_tg:
                    rgba = white
                elif ny < 0.52 and nx < 0.52:
                    rgba = accent
                else:
                    rgba = navy
            rows.extend(rgba)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(rows), level=9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )


def ensure_extension_icons(ext_dir: Path = EXTENSION_DIR) -> None:
    icons_dir = ext_dir / "icons"
    icons_dir.mkdir(parents=True, exist_ok=True)
    for sz in (16, 48, 128):
        icon_file = icons_dir / f"icon{sz}.png"
        icon_file.write_bytes(render_brand_icon_png(sz))


def package_mv3_release_zip(ext_dir: Path = EXTENSION_DIR, out_zip: Path = ZIP_OUTPUT_PATH) -> Dict[str, object]:
    """Validate MV3 v2.0.0 manifest & T5 compliance, generate icons, and emit deterministic cross-OS `.zip`."""
    ensure_extension_icons(ext_dir)

    manifest_path = ext_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("manifest_version") != 3:
        raise ValueError("Extension manifest_version must be 3")
    if manifest.get("version") != EXPECTED_EXTENSION_VERSION:
        raise ValueError(f"Expected extension version {EXPECTED_EXTENSION_VERSION}, got {manifest.get('version')!r}")
    name = manifest.get("name") or ""
    if not (4 <= len(name) <= 45):
        raise ValueError(f"Mozilla AMO requires manifest name <= 45 chars, got {len(name)} ({name!r})")
    desc = manifest.get("description") or ""
    if not (10 <= len(desc) <= 132):
        raise ValueError(f"Chrome Web Store requires manifest description <= 132 chars, got {len(desc)}")
    if "optional_host_permissions" in manifest:
        raise ValueError("Extension manifest must not declare unused wildcard optional_host_permissions")
    bg = manifest.get("background") or {}
    if bg.get("service_worker") != "background.js" or "background.js" not in (bg.get("scripts") or []):
        raise ValueError("Extension manifest must declare both MV3 background.service_worker and background.scripts")
    gecko = (manifest.get("browser_specific_settings") or {}).get("gecko") or {}
    if not gecko.get("id"):
        raise ValueError("Extension manifest missing Firefox MV3 browser_specific_settings.gecko.id")
    if (gecko.get("data_collection_permissions") or {}).get("required") != ["none"]:
        raise ValueError("Extension manifest missing Firefox AMO gecko.data_collection_permissions.required == ['none']")
    if not (manifest.get("browser_specific_settings") or {}).get("gecko_android"):
        raise ValueError("Extension manifest missing Firefox Android browser_specific_settings.gecko_android")

    if out_zip.resolve().parent == ext_dir.resolve():
        for stale_zip in ext_dir.glob("trialglass-mv3-v*.zip"):
            if stale_zip.resolve() != out_zip.resolve():
                stale_zip.unlink()

    for rel in PACKAGED_RELATIVE_FILES:
        fpath = ext_dir / rel
        if not fpath.is_file():
            raise FileNotFoundError(f"Required MV3 extension asset missing: {fpath}")
        if fpath.suffix.lower() in (".json", ".js", ".html", ".css"):
            lint_defamation_banlist(fpath.read_text(encoding="utf-8"), context_label=f"extension/{rel}")

    fixed_dt = (2026, 1, 1, 0, 0, 0)
    with zipfile.ZipFile(out_zip, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in PACKAGED_RELATIVE_FILES:
            fpath = ext_dir / rel
            if fpath.suffix.lower() in (".json", ".js", ".html", ".css"):
                # Normalize line endings to LF so zip SHA-256 is byte-identical on Windows and Linux!
                norm_txt = fpath.read_text(encoding="utf-8").replace("\r\n", "\n")
                data = norm_txt.encode("utf-8")
            else:
                data = fpath.read_bytes()
            zinfo = zipfile.ZipInfo(filename=rel, date_time=fixed_dt)
            zinfo.create_system = 3  # Fixed POSIX header byte so Windows & Linux CI produce identical SHA-256
            zinfo.compress_type = zipfile.ZIP_DEFLATED
            zinfo.external_attr = 0o644 << 16
            zf.writestr(zinfo, data)

    # Also emit a clean unpacked folder (`dist_unpacked/`) with ONLY the 8 WebExtension assets (zero `__init__.py` or `.ts` files)
    # so Chrome `chrome://extensions` -> `Load unpacked` never triggers the "_" reserved-filename error.
    unpacked_dir = ext_dir / "dist_unpacked"
    if unpacked_dir.exists():
        shutil.rmtree(unpacked_dir)
    unpacked_dir.mkdir(parents=True, exist_ok=True)
    for rel in PACKAGED_RELATIVE_FILES:
        src_path = ext_dir / rel
        dst_path = unpacked_dir / rel
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        if src_path.suffix.lower() in (".json", ".js", ".html", ".css"):
            dst_path.write_bytes(src_path.read_text(encoding="utf-8").replace("\r\n", "\n").encode("utf-8"))
        else:
            dst_path.write_bytes(src_path.read_bytes())

    return {
        "zip_path": str(out_zip),
        "zip_size_bytes": out_zip.stat().st_size,
        "unpacked_dir": str(unpacked_dir),
        "version": manifest["version"],
        "name_length": len(name),
        "description_length": len(desc),
        "packaged_files": list(PACKAGED_RELATIVE_FILES),
    }


if __name__ == "__main__":
    summary = package_mv3_release_zip()
    print(json.dumps(summary, indent=2))
