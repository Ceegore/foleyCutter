#!/usr/bin/env python3
"""Draw scripts/installer/icon.ico from the logo of the app.

The shapes, colours and stroke widths are those of `LogoMark` in
apps/desktop/renderer/components/Logo.tsx (a 40 x 40 drawing), placed on the
background colour of the app with rounded corners. If the logo changes, change
the constants below and run:

    .venv/Scripts/python.exe -B scripts/installer/make_icon.py [--preview <dir>]

The .ico is checked in, so a normal build does not need this script.
Needs numpy; PNG and ICO containers are written by hand.
"""

from __future__ import annotations

import argparse
import struct
import zlib
from pathlib import Path

import numpy as np

SIZES = (16, 24, 32, 48, 64, 128, 256)

APP_BACKGROUND = "#0d1211"  # --bg-app in studio.css
DISC = "#0f1916"
MINT = "#7ff0cd"
MINT_DARK = "#3aa896"
VIEW = 40.0
RING_RADIUS, RING_WIDTH, RING_OPACITY = 18.5, 1.4, 0.55
BAR_WIDTH = 2.6
# The seven strokes as (x0, y0, x1, y1), round caps.
BARS = (
    (8.5, 20.0, 10.5, 20.0),
    (12.6, 16.2, 12.6, 23.8),
    (16.2, 11.8, 16.2, 28.2),
    (20.0, 7.6, 20.0, 32.4),
    (23.8, 13.0, 23.8, 27.0),
    (27.4, 16.4, 27.4, 23.6),
    (31.5, 20.0, 29.5, 20.0),
)
# Size of the logo relative to the tile, and corner radius of the tile.
LOGO_SCALE = 0.94
CORNER = 0.22

# Below 32 px the thin strokes and the ring blur into each other. These sizes
# show only the bars, two pixels wide with a gap of one pixel, on whole pixels:
# size -> heights in pixels, in proportion to the drawing (16 px leaves out the
# two dots at the ends).
SMALL = {
    16: (4, 8, 12, 6, 4),
    24: (2, 6, 12, 18, 10, 6, 2),
}


def rgb(value: str) -> np.ndarray:
    return np.array([int(value[i:i + 2], 16) for i in (1, 3, 5)], dtype=np.float64)


def downsample(color: np.ndarray, tile: np.ndarray, size: int, factor: int) -> np.ndarray:
    alpha = tile.astype(np.float64)
    blocks = (size, factor, size, factor)
    coverage = alpha.reshape(blocks).mean(axis=(1, 3))
    summed = (color * alpha[..., None]).reshape(*blocks, 3).mean(axis=(1, 3))
    out = np.zeros((size, size, 4))
    out[..., :3] = summed / np.maximum(coverage, 1e-9)[..., None]
    out[..., 3] = coverage * 255
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


def draw(size: int) -> np.ndarray:
    """Return a size x size x 4 uint8 RGBA image, anti-aliased by supersampling."""
    factor = max(4, 1024 // size)
    n = size * factor
    axis = (np.arange(n) + 0.5) / n  # 0..1
    tx, ty = np.meshgrid(axis, axis)
    x = (tx - 0.5) * VIEW / LOGO_SCALE + VIEW / 2
    y = (ty - 0.5) * VIEW / LOGO_SCALE + VIEW / 2

    # Rounded tile.
    qx = np.abs(tx - 0.5) - (0.5 - CORNER)
    qy = np.abs(ty - 0.5) - (0.5 - CORNER)
    outside = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0)
    tile = outside <= CORNER

    color = np.empty((n, n, 3))
    color[:] = rgb(APP_BACKGROUND)
    if size in SMALL:
        heights = SMALL[size]
        left = (size - (3 * len(heights) - 1)) // 2
        for index, height in enumerate(heights):
            top = (size - height) // 2 * factor
            start = (left + 3 * index) * factor
            color[top:top + height * factor, start:start + 2 * factor] = rgb(MINT)
        return downsample(color, tile, size, factor)

    radius = np.hypot(x - 20, y - 20)
    color[radius <= RING_RADIUS] = rgb(DISC)

    # Ring: diagonal gradient over the bounding box of the circle.
    ring = np.abs(radius - RING_RADIUS) <= RING_WIDTH / 2
    low = 20 - RING_RADIUS
    t = np.clip(((x - low) + (y - low)) / (4 * RING_RADIUS), 0, 1)[ring][:, None]
    gradient = rgb(MINT) * (1 - t) + rgb(MINT_DARK) * t
    color[ring] = color[ring] * (1 - RING_OPACITY) + gradient * RING_OPACITY

    for x0, y0, x1, y1 in BARS:
        dx, dy = x1 - x0, y1 - y0
        s = np.clip(((x - x0) * dx + (y - y0) * dy) / (dx * dx + dy * dy), 0, 1)
        color[np.hypot(x - x0 - s * dx, y - y0 - s * dy) <= BAR_WIDTH / 2] = rgb(MINT)

    return downsample(color, tile, size, factor)


def png(image: np.ndarray) -> bytes:
    height, width = image.shape[:2]

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\0" + image[row].tobytes() for row in range(height))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9))
            + chunk(b"IEND", b""))


def dib(image: np.ndarray) -> bytes:
    """32-bit bitmap as stored in icons: BGRA bottom-up plus an (empty) AND mask."""
    size = image.shape[0]
    header = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    pixels = image[::-1][..., [2, 1, 0, 3]].tobytes()
    return header + pixels + bytes(((size + 31) // 32) * 4 * size)


def ico(images: list[np.ndarray]) -> bytes:
    # The 256 px image is stored as PNG, the others as bitmaps (older tools
    # only understand those).
    blobs = [png(im) if im.shape[0] >= 256 else dib(im) for im in images]
    offset = 6 + 16 * len(blobs)
    head = struct.pack("<HHH", 0, 1, len(blobs))
    for im, blob in zip(images, blobs):
        edge = im.shape[0] % 256
        head += struct.pack("<BBBBHHII", edge, edge, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
    return head + b"".join(blobs)


def main() -> int:
    parser = argparse.ArgumentParser(description="Draw the application icon.")
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("icon.ico"))
    parser.add_argument("--preview", type=Path, help="also write one PNG per size into this folder")
    args = parser.parse_args()
    images = [draw(size) for size in SIZES]
    args.output.write_bytes(ico(images))
    if args.preview:
        args.preview.mkdir(parents=True, exist_ok=True)
        for image in images:
            (args.preview / f"icon-{image.shape[0]}.png").write_bytes(png(image))
    print(f"{args.output.name}: {', '.join(str(s) for s in SIZES)} px, {args.output.stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
