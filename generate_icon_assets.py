from __future__ import annotations

import struct
import zlib
from pathlib import Path


ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"


def rgba(r: int, g: int, b: int, a: int = 255) -> tuple[int, int, int, int]:
    return (r, g, b, a)


def lerp(a: int, b: int, t: float) -> int:
    return int(a + (b - a) * t)


def blend(dst: tuple[int, int, int, int], src: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    sr, sg, sb, sa = src
    if sa <= 0:
        return dst
    dr, dg, db, da = dst
    alpha = sa / 255.0
    inv = 1.0 - alpha
    r = int(sr * alpha + dr * inv)
    g = int(sg * alpha + dg * inv)
    b = int(sb * alpha + db * inv)
    a = min(255, int(sa + da * inv))
    return (r, g, b, a)


def set_px(canvas: list[list[tuple[int, int, int, int]]], x: int, y: int, color: tuple[int, int, int, int]) -> None:
    if 0 <= y < len(canvas) and 0 <= x < len(canvas[0]):
        canvas[y][x] = blend(canvas[y][x], color)


def fill_rounded_rect(
    canvas: list[list[tuple[int, int, int, int]]],
    x: int,
    y: int,
    w: int,
    h: int,
    radius: int,
    color: tuple[int, int, int, int],
) -> None:
    radius_sq = radius * radius
    for py in range(y, y + h):
        for px in range(x, x + w):
            dx = 0
            dy = 0
            if px < x + radius:
                dx = x + radius - px
            elif px >= x + w - radius:
                dx = px - (x + w - radius - 1)
            if py < y + radius:
                dy = y + radius - py
            elif py >= y + h - radius:
                dy = py - (y + h - radius - 1)
            if dx == 0 or dy == 0 or dx * dx + dy * dy <= radius_sq:
                set_px(canvas, px, py, color)


def fill_circle(
    canvas: list[list[tuple[int, int, int, int]]],
    cx: int,
    cy: int,
    radius: int,
    color: tuple[int, int, int, int],
) -> None:
    r_sq = radius * radius
    for py in range(cy - radius, cy + radius + 1):
        for px in range(cx - radius, cx + radius + 1):
            if (px - cx) ** 2 + (py - cy) ** 2 <= r_sq:
                set_px(canvas, px, py, color)


def draw_line(
    canvas: list[list[tuple[int, int, int, int]]],
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    thickness: int,
    color: tuple[int, int, int, int],
) -> None:
    dx = x2 - x1
    dy = y2 - y1
    steps = max(abs(dx), abs(dy), 1)
    radius = max(1, thickness // 2)
    for i in range(steps + 1):
        t = i / steps
        x = round(x1 + dx * t)
        y = round(y1 + dy * t)
        fill_circle(canvas, x, y, radius, color)


def make_canvas(size: int) -> list[list[tuple[int, int, int, int]]]:
    return [[(0, 0, 0, 0) for _ in range(size)] for _ in range(size)]


def draw_icon(size: int) -> list[list[tuple[int, int, int, int]]]:
    s = size
    canvas = make_canvas(s)
    margin = round(s * 0.0625)
    radius = round(s * 0.203)
    sidebar_x = round(s * 0.164)
    sidebar_y = round(s * 0.18)
    sidebar_w = round(s * 0.21)
    sidebar_h = round(s * 0.64)

    for y in range(s):
        for x in range(s):
            t = min(1.0, ((x - s * 0.72) ** 2 + (y - s * 0.18) ** 2) ** 0.5 / (s * 0.9))
            base = rgba(16, 24, 30)
            glow = rgba(23, 53, 69)
            color = (
                lerp(glow[0], base[0], t),
                lerp(glow[1], base[1], t),
                lerp(glow[2], base[2], t),
                255,
            )
            set_px(canvas, x, y, color)

    fill_rounded_rect(canvas, margin, margin, s - margin * 2, s - margin * 2, radius, rgba(16, 24, 30))
    fill_rounded_rect(canvas, sidebar_x, sidebar_y, sidebar_w, sidebar_h, round(s * 0.086), rgba(22, 48, 59))
    fill_rounded_rect(
        canvas,
        round(s * 0.203),
        round(s * 0.234),
        round(s * 0.035),
        round(s * 0.195),
        round(s * 0.017),
        rgba(47, 230, 255),
    )
    fill_rounded_rect(canvas, round(s * 0.281), round(s * 0.25), round(s * 0.438), round(s * 0.102), round(s * 0.05), rgba(36, 54, 64))
    fill_rounded_rect(canvas, round(s * 0.281), round(s * 0.406), round(s * 0.555), round(s * 0.086), round(s * 0.043), rgba(30, 45, 54))
    fill_rounded_rect(canvas, round(s * 0.281), round(s * 0.547), round(s * 0.492), round(s * 0.086), round(s * 0.043), rgba(30, 45, 54))
    fill_rounded_rect(canvas, round(s * 0.281), round(s * 0.688), round(s * 0.375), round(s * 0.086), round(s * 0.043), rgba(30, 45, 54))

    card_x = round(s * 0.406)
    card_y = round(s * 0.328)
    card_w = round(s * 0.422)
    card_h = round(s * 0.344)
    fill_rounded_rect(canvas, card_x, card_y, card_w, card_h, round(s * 0.094), rgba(31, 51, 61))

    bubble_x = round(s * 0.484)
    bubble_y = round(s * 0.383)
    bubble_w = round(s * 0.289)
    bubble_h = round(s * 0.188)
    fill_rounded_rect(canvas, bubble_x, bubble_y, bubble_w, bubble_h, round(s * 0.055), rgba(47, 230, 255))
    fill_rounded_rect(canvas, round(s * 0.523), round(s * 0.438), round(s * 0.164), round(s * 0.031), round(s * 0.016), rgba(14, 34, 41))
    fill_rounded_rect(canvas, round(s * 0.523), round(s * 0.492), round(s * 0.117), round(s * 0.031), round(s * 0.016), rgba(14, 34, 41))

    tail = [
        (round(s * 0.563), round(s * 0.57)),
        (round(s * 0.602), round(s * 0.625)),
        (round(s * 0.602), round(s * 0.57)),
    ]
    for py in range(tail[0][1], tail[1][1] + 1):
        for px in range(tail[0][0], tail[1][0] + 1):
            x1, y1 = tail[0]
            x2, y2 = tail[1]
            x3, y3 = tail[2]
            denominator = ((y2 - y3)*(x1 - x3) + (x3 - x2)*(y1 - y3)) or 1
            a = ((y2 - y3)*(px - x3) + (x3 - x2)*(py - y3)) / denominator
            b = ((y3 - y1)*(px - x3) + (x1 - x3)*(py - y3)) / denominator
            c = 1 - a - b
            if 0 <= a <= 1 and 0 <= b <= 1 and 0 <= c <= 1:
                set_px(canvas, px, py, rgba(47, 230, 255))

    badge_cx = round(s * 0.75)
    badge_cy = round(s * 0.727)
    badge_r = round(s * 0.07)
    fill_circle(canvas, badge_cx, badge_cy, badge_r, rgba(143, 240, 183))
    draw_line(canvas, badge_cx - round(s * 0.031), badge_cy, badge_cx - round(s * 0.008), badge_cy + round(s * 0.023), round(s * 0.023), rgba(16, 48, 30))
    draw_line(canvas, badge_cx - round(s * 0.008), badge_cy + round(s * 0.023), badge_cx + round(s * 0.039), badge_cy - round(s * 0.023), round(s * 0.023), rgba(16, 48, 30))
    return canvas


def encode_png(canvas: list[list[tuple[int, int, int, int]]]) -> bytes:
    height = len(canvas)
    width = len(canvas[0])
    raw = bytearray()
    for row in canvas:
        raw.append(0)
        for r, g, b, a in row:
            raw.extend((r, g, b, a))
    compressed = zlib.compress(bytes(raw), 9)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", compressed) + chunk(b"IEND", b"")


def write_ico(path: Path, png_images: list[tuple[int, bytes]]) -> None:
    count = len(png_images)
    header = struct.pack("<HHH", 0, 1, count)
    entries = []
    offset = 6 + 16 * count
    blobs = bytearray()
    for size, png_data in png_images:
        width = 0 if size >= 256 else size
        height = 0 if size >= 256 else size
        entry = struct.pack(
            "<BBBBHHII",
            width,
            height,
            0,
            0,
            1,
            32,
            len(png_data),
            offset,
        )
        entries.append(entry)
        blobs.extend(png_data)
        offset += len(png_data)
    path.write_bytes(header + b"".join(entries) + bytes(blobs))


def main() -> None:
    ASSETS.mkdir(exist_ok=True)
    sizes = [16, 32, 48, 64, 128, 256]
    pngs: list[tuple[int, bytes]] = []
    for size in sizes:
        canvas = draw_icon(size)
        png_data = encode_png(canvas)
        (ASSETS / f"codex-viewer-{size}.png").write_bytes(png_data)
        pngs.append((size, png_data))
    write_ico(ASSETS / "codex-viewer.ico", pngs)
    print(f"Generated icon assets in {ASSETS}")


if __name__ == "__main__":
    main()
