#!/usr/bin/env python3
"""Deny Everything: The Cat on the Keyboard.

A one-frame picture-book gag rendered with nothing but the standard
library: a tabby caught sitting on the keyboard, one paw still planted
on the keys, the other raised in flat denial, while the monitor behind
it glows with the gibberish it just typed -- and sent.
"""
import math
import os
import struct
import zlib

S = 2                      # supersample factor, downscaled at the end
W = H = 1024 * S


def C(hexstr):
    h = hexstr.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


class Canvas:
    def __init__(self):
        self.buf = bytearray(W * H * 3)

    def span(self, y, x0, x1, col):
        if y < 0 or y >= H:
            return
        x0 = max(0, int(x0)); x1 = min(W - 1, int(x1))
        if x1 < x0:
            return
        i = (y * W + x0) * 3
        n = x1 - x0 + 1
        self.buf[i:i + n * 3] = bytes(col) * n

    def blend_span(self, y, x0, x1, col, a):
        if y < 0 or y >= H:
            return
        x0 = max(0, int(x0)); x1 = min(W - 1, int(x1))
        b = self.buf
        ia = 1.0 - a
        for x in range(x0, x1 + 1):
            i = (y * W + x) * 3
            b[i] = int(b[i] * ia + col[0] * a)
            b[i + 1] = int(b[i + 1] * ia + col[1] * a)
            b[i + 2] = int(b[i + 2] * ia + col[2] * a)

    def rect(self, x, y, w, h, col):
        x, y, w, h = x * S, y * S, w * S, h * S
        for yy in range(int(y), int(y + h)):
            self.span(yy, x, x + w - 1, col)

    def blend_rect(self, x, y, w, h, col, a):
        x, y, w, h = x * S, y * S, w * S, h * S
        for yy in range(int(y), int(y + h)):
            self.blend_span(yy, x, x + w - 1, col, a)

    def ellipse(self, cx, cy, rx, ry, col, a=1.0):
        cx, cy, rx, ry = cx * S, cy * S, rx * S, ry * S
        for yy in range(int(cy - ry), int(cy + ry) + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            if a >= 1.0:
                self.span(yy, cx - dx, cx + dx, col)
            else:
                self.blend_span(yy, cx - dx, cx + dx, col, a)

    def ring(self, cx, cy, rx, ry, thick, col):
        """Ellipse outline: outer spans minus inner spans, per row."""
        cx, cy, rx, ry = cx * S, cy * S, rx * S, ry * S
        irx, iry = rx - thick * S, ry - thick * S
        for yy in range(int(cy - ry), int(cy + ry) + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            ti = (yy - cy) / iry if iry > 0 else 2
            if abs(ti) < 1:
                dxi = irx * math.sqrt(1 - ti * ti)
                self.span(yy, cx - dx, cx - dxi, col)
                self.span(yy, cx + dxi, cx + dx, col)
            else:
                self.span(yy, cx - dx, cx + dx, col)

    def rrect(self, x, y, w, h, r, col):
        self.rect(x + r, y, w - 2 * r, h, col)
        self.rect(x, y + r, w, h - 2 * r, col)
        for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                       (x + r, y + h - r), (x + w - r, y + h - r)):
            self.ellipse(cx, cy, r, r, col)

    def poly(self, pts, col, a=1.0):
        pts = [(x * S, y * S) for x, y in pts]
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys)), int(max(ys)) + 1):
            xs = []
            for i in range(len(pts)):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % len(pts)]
                if (y1 <= yy < y2) or (y2 <= yy < y1):
                    xs.append(x1 + (yy - y1) * (x2 - x1) / (y2 - y1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                if a >= 1.0:
                    self.span(yy, xs[i], xs[i + 1], col)
                else:
                    self.blend_span(yy, xs[i], xs[i + 1], col, a)

    def line(self, x1, y1, x2, y2, thick, col):
        """Thick round-capped segment."""
        x1, y1, x2, y2 = x1 * S, y1 * S, x2 * S, y2 * S
        r = thick * S / 2
        dx, dy = x2 - x1, y2 - y1
        ln2 = dx * dx + dy * dy or 1
        for yy in range(int(min(y1, y2) - r), int(max(y1, y2) + r) + 1):
            if yy < 0 or yy >= H:
                continue
            # x-extent of the capsule on this row, sampled coarsely then filled
            lo = hi = None
            xa, xb = int(min(x1, x2) - r), int(max(x1, x2) + r)
            for xx in range(xa, xb + 1, 2):
                t = max(0.0, min(1.0, ((xx - x1) * dx + (yy - y1) * dy) / ln2))
                px, py = x1 + t * dx, y1 + t * dy
                if (xx - px) ** 2 + (yy - py) ** 2 <= r * r:
                    if lo is None:
                        lo = xx
                    hi = xx
            if lo is not None:
                self.span(yy, lo - 1, hi + 1, col)

    def arc(self, cx, cy, rx, ry, a0, a1, thick, col):
        steps = 90
        prev = None
        for i in range(steps + 1):
            t = a0 + (a1 - a0) * i / steps
            p = (cx + rx * math.cos(t), cy + ry * math.sin(t))
            if prev:
                self.line(prev[0], prev[1], p[0], p[1], thick, col)
            prev = p


# 5x7 bitmap glyphs, only the characters the screen needs.
GLYPHS = {
    "a": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "s": [".####", "#....", "#....", ".###.", "....#", "....#", "####."],
    "d": ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
    "f": ["#####", "#....", "#....", "####.", "#....", "#....", "#...."],
    "g": [".####", "#....", "#....", "#.###", "#...#", "#...#", ".###."],
    "h": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "j": ["..###", "...#.", "...#.", "...#.", "...#.", "#..#.", ".##.."],
    "k": ["#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"],
    "l": ["#....", "#....", "#....", "#....", "#....", "#....", "#####"],
    ";": [".....", "..#..", "..#..", ".....", "..#..", "..#..", ".#..."],
    "q": [".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"],
    "w": ["#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"],
    "e": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "r": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "t": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "y": ["#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."],
    "u": ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "i": [".###.", "..#..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "o": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "p": ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."],
    "n": ["#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"],
    "m": ["#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"],
    "b": ["####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."],
    ":": [".....", "..#..", "..#..", ".....", "..#..", "..#..", "....."],
    " ": ["....."] * 7,
    "!": ["..#..", "..#..", "..#..", "..#..", "..#..", ".....", "..#.."],
    "?": [".###.", "#...#", "....#", "..##.", "..#..", ".....", "..#.."],
    "/": ["....#", "...#.", "...#.", "..#..", ".#...", ".#...", "#...."],
    ".": [".....", ".....", ".....", ".....", ".....", ".....", "..#.."],
    "x": ["#...#", ".#.#.", "..#..", "..#..", "..#..", ".#.#.", "#...#"],
    "c": [".####", "#....", "#....", "#....", "#....", "#....", ".####"],
    "v": ["#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."],
    "z": ["#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"],
}


def text(cv, x, y, s, scale, col):
    cx = x
    for ch in s.lower():
        g = GLYPHS.get(ch)
        if g:
            for row in range(7):
                for col_i in range(5):
                    if g[row][col_i] == "#":
                        cv.rect(cx + col_i * scale, y + row * scale,
                                scale, scale, col)
        cx += 6 * scale
    return cx - x


INK = C("#2b1c10")
ORANGE = C("#f39c3c")
ORANGE_D = C("#d97c22")
CREAM = C("#fff1d6")
PINK = C("#f49bb4")
CORAL = C("#ef5d60")


def draw_monitor(cv):
    # glow spilling from the screen
    cv.ellipse(745, 265, 330, 250, C("#bfe8d2"), a=0.20)
    # stand running down to the desk, base mostly behind the keyboard
    cv.rect(705, 440, 70, 300, C("#1d2733"))
    cv.ellipse(740, 738, 150, 24, C("#1d2733"))
    # frame and screen
    cv.rrect(492, 52, 500, 405, 30, INK)
    cv.rrect(500, 60, 484, 389, 24, C("#26313f"))
    for yy in range(84, 406):
        t = (yy - 84) / 322
        col = tuple(int(a + (b - a) * t)
                    for a, b in zip(C("#eafaf0"), C("#c9ecd8")))
        cv.rect(524, yy, 436, 1, col)
    # window bar
    cv.rect(524, 84, 436, 34, C("#2e7d6b"))
    for i, col in enumerate((CORAL, C("#f6c453"), C("#7bc47f"))):
        cv.ellipse(548 + i * 34, 101, 10, 10, col)
    text(cv, 660, 92, "mail", 2.6, C("#eafaf0"))
    # the gibberish itself, three proud lines of it
    text(cv, 548, 140, "asdfghjkl;;;;", 5.2, C("#20403a"))
    text(cv, 548, 212, "qwertyuiop;;;", 4.2, C("#2e6b5e"))
    text(cv, 548, 272, "zxcvbnm;;;;;;", 3.4, C("#4a8a7a"))
    # spell-check squiggle under the first line
    pts = [(548 + i * 14, 196 + (6 if i % 2 else -2)) for i in range(29)]
    for a, b in zip(pts, pts[1:]):
        cv.line(a[0], a[1], b[0], b[1], 4, CORAL)
    # and the twist: it already sent
    cv.rrect(540, 330, 408, 58, 16, CORAL)
    cv.rrect(560, 346, 44, 28, 5, C("#ffffff"))
    cv.poly([(560, 348), (582, 364), (604, 348)], C("#f2b8ba"))
    text(cv, 622, 346, "sent to: boss!", 3.4, C("#ffffff"))


def draw_keyboard(cv):
    # shadow, then the board in mild perspective
    cv.ellipse(540, 985, 470, 55, C("#000000"), a=0.25)
    cv.poly([(88, 1024), (168, 798), (902, 798), (992, 1024)], INK)
    cv.poly([(104, 1014), (182, 810), (888, 810), (976, 1014)], C("#33465c"))
    rows = [(828, 866), (876, 916), (926, 968)]
    for ri, (yt, yb) in enumerate(rows):
        n = 13
        for ki in range(n):
            def edge(y, f):
                lx = 182 + (104 - 182) * (y - 810) / 204
                rx = 888 + (976 - 888) * (y - 810) / 204
                return lx + (rx - lx) * f
            f0, f1 = ki / n, (ki + 1) / n
            pad = 0.006
            col = C("#e9e2d0")
            if (ri, ki) in ((0, 0), (0, 12), (2, 0)):
                col = C("#7fc8bc")
            if (ri, ki) in ((1, 5), (1, 6), (2, 5), (2, 6)):
                col = C("#ffd166")          # keys glowing under the paw
            cv.poly([(edge(yt, f0 + pad), yt), (edge(yt, f1 - pad), yt),
                     (edge(yb, f1 - pad), yb), (edge(yb, f0 + pad), yb)], col)
            # a key legend: one honest dot
            cxk = edge((yt + yb) / 2, (f0 + f1) / 2)
            cv.ellipse(cxk, (yt + yb) / 2, 4, 4, C("#8a8272"))
    # spacebar, sagging under the other haunch
    cv.poly([(330, 980), (760, 980), (772, 1012), (318, 1012)], C("#e9e2d0"))
    cv.poly([(330, 980), (760, 980), (763, 992), (327, 992)], C("#d8cfb8"))


def draw_cat(cv):
    # tail sweeping out to the right and curling up, tip twitching
    tail = [(560, 800), (690, 812), (800, 778), (866, 700), (878, 606)]
    for thick, col in ((64, INK), (50, ORANGE)):
        for a, b in zip(tail, tail[1:]):
            cv.line(a[0], a[1], b[0], b[1], thick, col)
    for x, y in ((796, 776), (856, 716), (876, 648)):
        cv.line(x - 22, y - 8, x + 20, y + 12, 13, ORANGE_D)
    cv.ellipse(878, 600, 27, 30, CREAM)
    cv.ring(878, 600, 27, 30, 6, INK)
    # body, mostly hidden behind the keyboard, as it should be
    cv.ellipse(352, 748, 262, 252, INK)
    cv.ellipse(352, 742, 250, 240, ORANGE)
    cv.ellipse(352, 782, 142, 168, CREAM)
    for sx in (-1, 1):                       # haunch stripes
        for i in range(3):
            cv.line(352 + sx * (196 - i * 8), 690 + i * 52,
                    352 + sx * (150 - i * 8), 706 + i * 52, 15, ORANGE_D)
    # ears
    for pts, inner in (
            ([(178, 318), (214, 104), (338, 210)],
             [(222, 282), (240, 168), (304, 224)]),
            ([(388, 204), (512, 96), (542, 312)],
             [(424, 218), (494, 158), (506, 278)])):
        cv.poly(pts, INK)
        cx = sum(p[0] for p in pts) / 3; cy = sum(p[1] for p in pts) / 3
        cv.poly([(cx + (x - cx) * 0.92, cy + (y - cy) * 0.92)
                 for x, y in pts], ORANGE)
        cv.poly(inner, PINK)
    # head: one big innocent circle
    cv.ellipse(360, 428, 252, 222, INK)
    cv.ellipse(360, 420, 240, 210, ORANGE)
    cv.ellipse(360, 528, 168, 108, CREAM)    # muzzle / cheeks
    for i, dx in enumerate((-64, 0, 64)):    # forehead stripes
        cv.line(360 + dx, 228, 360 + dx * 0.82, 292, 17, ORANGE_D)
    for sx in (-1, 1):
        for i in range(2):
            cv.line(360 + sx * 228, 430 + i * 56,
                    360 + sx * 178, 446 + i * 56, 14, ORANGE_D)
    cv.ellipse(196, 512, 42, 26, PINK, a=0.55)   # blush
    cv.ellipse(524, 512, 42, 26, PINK, a=0.55)
    # raised brows: the universal sign for "who, me?"
    cv.arc(268, 330, 62, 34, math.pi * 1.12, math.pi * 1.88, 11, INK)
    cv.arc(458, 330, 62, 34, math.pi * 1.12, math.pi * 1.88, 11, INK)
    # enormous eyes, pupils slid sideways toward the viewer
    for cx in (268, 458):
        cv.ellipse(cx, 416, 62, 76, INK)
        cv.ellipse(cx, 416, 55, 69, C("#ffffff"))
        cv.ellipse(cx - 16, 398, 27, 34, INK)
        cv.ellipse(cx - 26, 384, 10, 13, C("#ffffff"))
        cv.ellipse(cx - 4, 414, 5, 6, C("#ffffff"))
    # nose and a mouth doing its best to look casual
    cv.poly([(338, 494), (382, 494), (360, 518)], C("#e56b8c"))
    cv.line(360, 518, 360, 534, 7, INK)
    cv.arc(338, 532, 23, 15, 0.15, math.pi * 0.95, 7, INK)
    cv.arc(382, 532, 23, 15, 0.05, math.pi * 0.85, 7, INK)
    # whiskers, all of them pointing away from the scene of the crime
    for sx in (-1, 1):
        for i, dy in enumerate((-26, 2, 30)):
            cv.line(360 + sx * 118, 512 + dy * 0.4,
                    360 + sx * 292, 486 + dy * 1.5, 6, C("#fff6e3"))


def draw_paws(cv):
    # the denying paw: raised, palm out, absolutely not involved
    cv.line(548, 664, 664, 522, 104, INK)
    cv.line(548, 664, 664, 522, 88, ORANGE)
    for i in range(2):
        cv.line(596 + i * 26, 620 - i * 36, 632 + i * 26, 646 - i * 36,
                 13, ORANGE_D)
    cv.ellipse(684, 478, 84, 96, INK)
    cv.ellipse(684, 478, 76, 88, ORANGE)
    for dx, dy in ((-52, -60), (-18, -76), (18, -76), (52, -58)):
        cv.ellipse(684 + dx, 478 + dy, 17, 22, PINK)   # toe beans
    cv.ellipse(684, 504, 40, 34, PINK)                  # main pad
    # the other paw, still planted on the evidence
    cv.line(318, 716, 452, 862, 118, INK)
    cv.line(318, 716, 452, 862, 100, ORANGE)
    cv.ellipse(492, 892, 122, 68, INK)
    cv.ellipse(492, 886, 114, 60, ORANGE)
    for dx in (-64, -22, 22, 64):                       # toe separations
        cv.line(492 + dx, 848, 492 + dx * 1.12, 908, 8, ORANGE_D)
    for dx in (-84, -42, 0, 42, 84):                    # toe bumps
        cv.ellipse(492 + dx, 934, 24, 17, ORANGE)
        cv.ring(492 + dx, 934, 24, 17, 5, INK)


def draw():
    cv = Canvas()
    # wall, deep teal with a warm pool of lamplight
    for yy in range(1024):
        t = yy / 1024
        col = tuple(int(a + (b - a) * t)
                    for a, b in zip(C("#1d465e"), C("#10293a")))
        cv.rect(0, yy, 1024, 1, col)
    cv.ellipse(430, 430, 580, 500, C("#f7d9a0"), a=0.15)
    cv.ellipse(430, 430, 420, 360, C("#f7d9a0"), a=0.12)
    # a crooked picture frame, knocked that way by nobody
    cv.poly([(36, 196), (196, 176), (212, 330), (52, 350)], C("#0c1e2c"))
    cv.poly([(50, 208), (184, 192), (196, 318), (64, 334)], C("#f2e3c2"))
    cv.ellipse(124, 248, 28, 28, C("#f6c453"))
    cv.poly([(64, 334), (112, 282), (148, 314), (172, 292), (196, 318)],
            C("#7bc47f"))
    draw_monitor(cv)
    # desk
    for yy in range(742, 1024):
        t = (yy - 742) / 282
        col = tuple(int(a + (b - a) * t)
                    for a, b in zip(C("#a06a38"), C("#7c4f27")))
        cv.rect(0, yy, 1024, 1, col)
    cv.rect(0, 742, 1024, 10, C("#bd8547"))
    cv.ellipse(360, 800, 300, 42, C("#000000"), a=0.22)
    draw_cat(cv)
    draw_keyboard(cv)
    draw_paws(cv)
    # keycaps launched by the typing frenzy
    for (x, y, ang, ch) in ((648, 742, 0.4, "j"), (742, 806, -0.3, ";"),
                            (596, 812, 0.9, "k")):
        ca, sa = math.cos(ang), math.sin(ang)
        pts = [(x + (dx * ca - dy * sa), y + (dx * sa + dy * ca))
               for dx, dy in ((-30, -30), (30, -30), (30, 30), (-30, 30))]
        cv.poly(pts, INK)
        pts = [(x + (dx * ca - dy * sa), y + (dx * sa + dy * ca))
               for dx, dy in ((-25, -25), (25, -25), (25, 25), (-25, 25))]
        cv.poly(pts, C("#e9e2d0"))
        text(cv, x - 11, y - 15, ch, 4.4, C("#5a5344"))
    # head-shake motion arc and one guilty sweat drop
    cv.arc(360, 420, 292, 248, math.pi * 0.86, math.pi * 1.14, 9,
           C("#cfe8f2"))
    cv.poly([(96, 392), (120, 444), (72, 444)], C("#8fd0f2"))
    cv.ellipse(96, 446, 25, 25, C("#8fd0f2"))
    cv.ellipse(87, 438, 7, 10, C("#e6f6ff"))
    # the denial, said out loud
    cv.poly([(268, 138), (338, 196), (238, 168)], INK)
    cv.ellipse(196, 104, 168, 66, INK)
    cv.ellipse(196, 104, 159, 58, C("#ffffff"))
    cv.poly([(262, 140), (322, 190), (240, 162)], C("#ffffff"))
    text(cv, 104, 82, "not me!", 6.2, INK)
    return cv


def write_png(cv, path):
    # box-downscale the supersampled canvas to 1024x1024
    out = bytearray(1024 * 1024 * 3)
    b = cv.buf
    for y in range(1024):
        r0 = (2 * y) * W * 3
        r1 = r0 + W * 3
        o = y * 1024 * 3
        for x in range(1024):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            out[o] = (b[i0] + b[i0 + 3] + b[i1] + b[i1 + 3]) >> 2
            out[o + 1] = (b[i0 + 1] + b[i0 + 4] + b[i1 + 1] + b[i1 + 4]) >> 2
            out[o + 2] = (b[i0 + 2] + b[i0 + 5] + b[i1 + 2] + b[i1 + 5]) >> 2
            o += 3
    raw = b"".join(b"\x00" + bytes(out[y * 3072:(y + 1) * 3072])
                   for y in range(1024))

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", 1024, 1024, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    size = write_png(draw(), path)
    print(f"wrote {path} ({size} bytes, 1024x1024)")


if __name__ == "__main__":
    main()
