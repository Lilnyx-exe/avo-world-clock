"""Generate a neon-pink dark-plum PNG-in-ICO icon file for Avo."""

import math
import struct
import zlib
from pathlib import Path


def _make_png(size: int) -> bytes:
    pixels = bytearray()
    cx = (size - 1) / 2.0
    cy = (size - 1) / 2.0
    radius = size * 0.45

    for y in range(size):
        pixels.append(0)
        for x in range(size):
            dx = x - cx
            dy = y - cy
            dist = math.hypot(dx, dy)

            if dist > radius + 1.0:
                pixels.extend((0, 0, 0, 0))
                continue

            alpha = 255
            if dist > radius - 1.0:
                alpha = max(0, min(255, int((radius + 1.0 - dist) / 2.0 * 255)))

            # Dark plum background circle with neon pink ring and clock hands
            r, g, b = 20, 6, 20  # #140614

            if radius - size * 0.10 <= dist <= radius:
                r, g, b = 255, 79, 163  # #FF4FA3

            if dist <= size * 0.08:
                r, g, b = 255, 133, 194  # #FF85C2

            if 0 < dx < size * 0.24 and abs(dy + dx * 0.55) < size * 0.045:
                r, g, b = 255, 255, 255

            if -size * 0.30 < dy < 0 and abs(dx) < size * 0.04:
                r, g, b = 255, 255, 255

            pixels.extend((r, g, b, alpha))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(pixels), 9)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", idat)
        + chunk(b"IEND", b"")
    )


def create_ico(output_path: Path) -> None:
    sizes = [32, 64]
    images = [_make_png(s) for s in sizes]
    header = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    entries = []
    for size, img in zip(sizes, images):
        w = size if size < 256 else 0
        entries.append(struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32, len(img), offset))
        offset += len(img)
    output_path.write_bytes(header + b"".join(entries) + b"".join(images))


if __name__ == "__main__":
    create_ico(Path(__file__).with_name("avo.ico"))
