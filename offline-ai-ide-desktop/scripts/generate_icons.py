"""Generate custom multi-resolution PNG and multi-frame ICO icons for Offline AI IDE."""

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
    raw = bytearray()
    stride = width * 4
    for y in range(height):
        raw.append(0)
        raw.extend(rgba[y * stride : (y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=9)
    return b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")


def _dist_seg(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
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

    left_segs = [(0.34, 0.34, 0.19, 0.50), (0.19, 0.50, 0.34, 0.66)]
    right_segs = [(0.66, 0.34, 0.81, 0.50), (0.81, 0.50, 0.66, 0.66)]
    slash_seg = (0.55, 0.28, 0.45, 0.72)

    for y in range(size):
        for x in range(size):
            px, py = x + 0.5, y + 0.5
            cx = max(pad + radius, min(size - pad - radius, px))
            cy = max(pad + radius, min(size - pad - radius, py))
            d_box = math.hypot(px - cx, py - cy) - radius
            if d_box > 1.0:
                continue

            alpha = max(0.0, min(1.0, 0.5 - d_box))
            nx, ny = px / size, py / size

            r = 12 + 16 * (1.0 - ny) + 8 * nx
            g = 16 + 20 * (1.0 - ny) + 12 * nx
            b = 28 + 34 * (1.0 - ny) + 28 * nx

            glow = math.exp(-((nx - 0.5) ** 2 + (ny - 0.5) ** 2) * 8.0)
            r += glow * 16
            g += glow * 54
            b += glow * 92

            if -max(1.2, size * 0.03) <= d_box <= 0.0:
                r = r * 0.45 + 88 * 0.55
                g = g * 0.45 + 150 * 0.55
                b = b * 0.45 + 246 * 0.55

            d_ang = min(_dist_seg(px, py, a * size, b_ * size, c * size, d * size) for a, b_, c, d in (*left_segs, *right_segs))
            d_sl = _dist_seg(px, py, slash_seg[0] * size, slash_seg[1] * size, slash_seg[2] * size, slash_seg[3] * size)

            a_ang = max(0.0, min(1.0, stroke * 0.5 + 0.6 - d_ang))
            a_sl = max(0.0, min(1.0, stroke * 0.44 + 0.6 - d_sl))

            if a_ang > 0.0:
                r = r * (1.0 - a_ang) + 232 * a_ang
                g = g * (1.0 - a_ang) + 240 * a_ang
                b = b * (1.0 - a_ang) + 255 * a_ang
            if a_sl > 0.0:
                r = r * (1.0 - a_sl) + 56 * a_sl
                g = g * (1.0 - a_sl) + 189 * a_sl
                b = b * (1.0 - a_sl) + 248 * a_sl

            i = (y * size + x) * 4
            rgba[i] = max(0, min(255, int(r)))
            rgba[i + 1] = max(0, min(255, int(g)))
            rgba[i + 2] = max(0, min(255, int(b)))
            rgba[i + 3] = max(0, min(255, int(alpha * 255)))

    return _encode_png(size, size, rgba)


def _build_ico(frames: list[tuple[int, bytes]]) -> bytes:
    header = struct.pack("<HHH", 0, 1, len(frames))
    offset = 6 + 16 * len(frames)
    entries = bytearray()
    payload = bytearray()
    for dim, data in frames:
        b = 0 if dim >= 256 else dim
        entries.extend(struct.pack("<BBBBHHII", b, b, 0, 0, 1, 32, len(data), offset))
        payload.extend(data)
        offset += len(data)
    return header + bytes(entries) + bytes(payload)


def main() -> None:
    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    rendered = {s: _render_icon(s) for s in (16, 32, 48, 64, 128, 256, 512)}
    (ICONS_DIR / "32x32.png").write_bytes(rendered[32])
    (ICONS_DIR / "128x128.png").write_bytes(rendered[128])
    (ICONS_DIR / "128x128@2x.png").write_bytes(rendered[256])
    (ICONS_DIR / "icon.png").write_bytes(rendered[512])
    (ICONS_DIR / "icon.ico").write_bytes(_build_ico([(s, rendered[s]) for s in (16, 32, 48, 64, 128, 256)]))
    print(f"Generated icons in {ICONS_DIR}")


if __name__ == "__main__":
    main()
