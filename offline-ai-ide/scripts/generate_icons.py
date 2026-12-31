"""Generate real multi-resolution PNG and multi-frame ICO icons for Offline AI IDE.

Uses only Python stdlib (zlib + struct) so icon generation works completely offline
with zero extra dependencies.
"""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

ICONS_DIR = Path(__file__).resolve().parent.parent / "src-tauri" / "icons"


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def _encode_png(width: int, height: int, rgba: bytearray) -> bytes:
    raw_rows = bytearray()
    stride = width * 4
    for y in range(height):
        raw_rows.append(0)  # filter type 0 (None)
        raw_rows.extend(rgba[y * stride : (y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw_rows), level=9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", idat)
        + _png_chunk(b"IEND", b"")
    )


def _dist_to_segment(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx, dy = x2 - x1, y2 - y1
    if dx == 0 and dy == 0:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _render_icon(size: int) -> bytes:
    rgba = bytearray(size * size * 4)
    radius = size * 0.22
    pad = size * 0.04
    stroke = max(1.3, size * 0.072)

    # Geometric `</>` glyph coordinates normalized to [0, 1]
    segments_left = [(0.34, 0.34, 0.19, 0.50), (0.19, 0.50, 0.34, 0.66)]
    segments_right = [(0.66, 0.34, 0.81, 0.50), (0.81, 0.50, 0.66, 0.66)]
    segment_slash = [(0.55, 0.28, 0.45, 0.72)]

    for y in range(size):
        for x in range(size):
            px, py = x + 0.5, y + 0.5
            # Signed distance to rounded rectangle
            cx = max(pad + radius, min(size - pad - radius, px))
            cy = max(pad + radius, min(size - pad - radius, py))
            d_box = math.hypot(px - cx, py - cy) - radius

            if d_box > 1.0:
                continue  # transparent

            # Smooth outer edge alpha
            alpha = max(0.0, min(1.0, 0.5 - d_box))

            # Subtle dark indigo-slate gradient background
            nx, ny = px / size, py / size
            r = 14 + 14 * (1.0 - ny) + 8 * nx
            g = 18 + 18 * (1.0 - ny) + 12 * nx
            b = 30 + 34 * (1.0 - ny) + 26 * nx

            # Subtle radial cyan glow behind the glyph
            glow = math.exp(-((nx - 0.5) ** 2 + (ny - 0.5) ** 2) * 8.5)
            r += glow * 14
            g += glow * 52
            b += glow * 88

            # Crisp border highlight
            if -max(1.2, size * 0.03) <= d_box <= 0.0:
                r = r * 0.45 + 90 * 0.55
                g = g * 0.45 + 150 * 0.55
                b = b * 0.45 + 245 * 0.55

            # Render `<` and `>` in crisp sky blue and `/` in electric cyan
            d_angle = min(
                *(
                    _dist_to_segment(px, py, x1 * size, y1 * size, x2 * size, y2 * size)
                    for x1, y1, x2, y2 in (*segments_left, *segments_right)
                )
            )
            d_slash = _dist_to_segment(
                px,
                py,
                segment_slash[0][0] * size,
                segment_slash[0][1] * size,
                segment_slash[0][2] * size,
                segment_slash[0][3] * size,
            )

            a_angle = max(0.0, min(1.0, (stroke * 0.5 + 0.6 - d_angle)))
            a_slash = max(0.0, min(1.0, (stroke * 0.44 + 0.6 - d_slash)))

            if a_angle > 0.0:
                r = r * (1.0 - a_angle) + 228 * a_angle
                g = g * (1.0 - a_angle) + 238 * a_angle
                b = b * (1.0 - a_angle) + 255 * a_angle
            if a_slash > 0.0:
                r = r * (1.0 - a_slash) + 56 * a_slash
                g = g * (1.0 - a_slash) + 189 * a_slash
                b = b * (1.0 - a_slash) + 248 * a_slash

            idx = (y * size + x) * 4
            rgba[idx] = max(0, min(255, int(r)))
            rgba[idx + 1] = max(0, min(255, int(g)))
            rgba[idx + 2] = max(0, min(255, int(b)))
            rgba[idx + 3] = max(0, min(255, int(alpha * 255)))

    return _encode_png(size, size, rgba)


def _build_ico(png_frames: list[tuple[int, bytes]]) -> bytes:
    """Build a valid Windows ICO container embedding PNG frames (Vista+ compatible)."""
    header = struct.pack("<HHH", 0, 1, len(png_frames))
    offset = 6 + 16 * len(png_frames)
    entries = bytearray()
    payload = bytearray()
    for dim, data in png_frames:
        w_byte = 0 if dim >= 256 else dim
        h_byte = 0 if dim >= 256 else dim
        entries.extend(
            struct.pack(
                "<BBBBHHII",
                w_byte,
                h_byte,
                0,
                0,
                1,
                32,
                len(data),
                offset,
            )
        )
        payload.extend(data)
        offset += len(data)
    return header + bytes(entries) + bytes(payload)


def main() -> None:
    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    sizes = [16, 32, 48, 64, 128, 256, 512]
    rendered = {s: _render_icon(s) for s in sizes}

    (ICONS_DIR / "32x32.png").write_bytes(rendered[32])
    (ICONS_DIR / "128x128.png").write_bytes(rendered[128])
    (ICONS_DIR / "128x128@2x.png").write_bytes(rendered[256])
    (ICONS_DIR / "icon.png").write_bytes(rendered[512])

    ico_bytes = _build_ico([(s, rendered[s]) for s in (16, 32, 48, 64, 128, 256)])
    (ICONS_DIR / "icon.ico").write_bytes(ico_bytes)
    print(f"Generated icons in {ICONS_DIR}")


if __name__ == "__main__":
    main()
