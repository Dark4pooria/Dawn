"""Draw Dawn's icon, a sun coming up on the family's dark tile, to icon.ico."""
import math
import struct
import zlib
from pathlib import Path

TOP, BOTTOM = (92, 95, 99), (38, 40, 42)
SUN, WARM, LINE = (255, 214, 150), (255, 158, 122), (255, 255, 255)
RAYS = [((12, 3.4), (12, 5.7)), ((4.7, 6.9), (6.3, 8.5)), ((19.3, 6.9), (17.7, 8.5))]  # on the 24 × 24 grid of the page's own signs
GROUND = ((3.4, 18.4), (20.6, 18.4))


def inside_tile(x, y, r=0.22, edge=0.02):
    dx, dy = max(edge + r - x, x - 1 + edge + r, 0), max(edge + r - y, y - 1 + edge + r, 0)
    return edge <= x <= 1 - edge and edge <= y <= 1 - edge and dx * dx + dy * dy <= r * r


def near(x, y, a, b):
    """Distance from a point to a line between two others."""
    (ax, ay), (bx, by) = a, b
    t = max(0, min(1, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / ((bx - ax) ** 2 + (by - ay) ** 2)))
    return math.hypot(x - ax - t * (bx - ax), y - ay - t * (by - ay))


def colour(x, y, thick):
    """Colour at a point of the unit square, or None outside the tile."""
    if not inside_tile(x, y):
        return None
    gx, gy = 12 + (x - 0.5) * 24 / 0.8, 11.6 + (y - 0.5) * 24 / 0.8
    if near(gx, gy, *GROUND) <= thick or any(near(gx, gy, *ray) <= thick for ray in RAYS):
        return LINE
    if math.hypot(gx - 12, gy - 15.3) <= 5.2 and gy <= 15.3:
        t = (gy - 10.1) / 5.2
        return tuple(a + (b - a) * t for a, b in zip(SUN, WARM))
    return tuple(a + (b - a) * y for a, b in zip(TOP, BOTTOM))


def png(size):
    grid = 6 if size < 128 else 3  # samples per pixel side, for smooth edges
    thick = 1.25 if size <= 24 else 1.05
    rows = bytearray()
    for py in range(size):
        rows.append(0)
        for px in range(size):
            hits = [c for j in range(grid) for i in range(grid) if (c := colour((px + (i + 0.5) / grid) / size, (py + (j + 0.5) / grid) / size, thick))]
            rows += bytes(round(sum(c[k] for c in hits) / len(hits)) for k in range(3)) if hits else b"\0\0\0"
            rows.append(round(255 * len(hits) / grid ** 2))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))


if __name__ == "__main__":
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    images = [png(s) for s in sizes]
    offset, header = 6 + 16 * len(sizes), struct.pack("<HHH", 0, 1, len(sizes))
    for s, data in zip(sizes, images):
        header += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    Path(__file__).with_name("icon.ico").write_bytes(header + b"".join(images))
