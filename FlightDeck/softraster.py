"""FlightDeck - tiny anti-aliased rasterizer (pure Python, no dependencies).

Tk's canvas draws lines and outlines without anti-aliasing on Windows, which makes
small icons and slanted edges look pixelated. This module renders a list of simple
drawing operations into an RGB pixel grid with smooth edges, which load.py turns into
a Tk PhotoImage.

Coverage is computed per pixel from the distance to the shape's edge; only pixels in
the one-pixel band around an edge are supersampled (4 x 4), so a small icon renders
in a few milliseconds.

Operations (all coordinates in pixels, origin top-left of the image):
    ("line", [x0, y0, x1, y1, ...], width, colour)        open polyline
    ("closed", [x0, y0, ...], width, colour)              closed polyline (polygon outline)
    ("fill", [x0, y0, ...], colour)                       filled polygon (even-odd)
    ("ellipse", cx, cy, rx, ry, width, colour)            ellipse outline
    ("disc", cx, cy, rx, ry, colour)                      filled ellipse
    ("arc", cx, cy, r, start_deg, extent_deg, width, colour)   circular arc (Tk angles:
                                                          0 = east, counter-clockwise positive)
"""
from __future__ import annotations

import math

SUB = 4                                   # supersampling per axis in the edge band
_OFFS = [(i + 0.5) / SUB - 0.5 for i in range(SUB)]


def hex_rgb(c: str) -> tuple:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def rgb_hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v)))) for v in rgb)


def smooth_closed(pts: list, steps: int = 8) -> list:
    """Approximate Tk's smooth=True for a closed polygon: quadratic Beziers through edge midpoints."""
    p = list(zip(pts[0::2], pts[1::2]))
    n = len(p)
    out = []
    for i in range(n):
        a, b, c = p[i - 1], p[i], p[(i + 1) % n]
        m0 = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        m1 = ((b[0] + c[0]) / 2, (b[1] + c[1]) / 2)
        for k in range(steps):
            t = k / steps
            x = (1 - t) ** 2 * m0[0] + 2 * (1 - t) * t * b[0] + t ** 2 * m1[0]
            y = (1 - t) ** 2 * m0[1] + 2 * (1 - t) * t * b[1] + t ** 2 * m1[1]
            out += [x, y]
    return out


def _segments(pts: list, closed: bool) -> list:
    p = list(zip(pts[0::2], pts[1::2]))
    segs = list(zip(p, p[1:]))
    if closed and len(p) > 2:
        segs.append((p[-1], p[0]))
    return segs


def _seg_dist(px, py, segs) -> float:
    best = 1e9
    for (ax, ay), (bx, by) in segs:
        dx, dy = bx - ax, by - ay
        ll = dx * dx + dy * dy
        t = 0.0 if ll == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / ll))
        qx, qy = ax + t * dx - px, ay + t * dy - py
        d = qx * qx + qy * qy
        if d < best:
            best = d
    return math.sqrt(best)


def _inside(px, py, poly) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > py) != (yj > py) and px < (xj - xi) * (py - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def _shape(op):
    """Return (signed distance function, bounding box). Negative distance = inside the shape."""
    kind = op[0]
    if kind in ("line", "closed"):
        pts, w = op[1], op[2]
        segs = _segments(pts, kind == "closed")
        hw = w / 2.0

        def sd(x, y):
            return _seg_dist(x, y, segs) - hw
        xs, ys = pts[0::2], pts[1::2]
        return sd, (min(xs) - hw, min(ys) - hw, max(xs) + hw, max(ys) + hw)
    if kind == "fill":
        pts = op[1]
        segs = _segments(pts, True)
        poly = list(zip(pts[0::2], pts[1::2]))

        def sd(x, y):
            d = _seg_dist(x, y, segs)
            return -d if _inside(x, y, poly) else d
        xs, ys = pts[0::2], pts[1::2]
        return sd, (min(xs), min(ys), max(xs), max(ys))
    if kind in ("ellipse", "disc"):
        cx, cy, rx, ry = op[1:5]
        rx, ry = max(rx, 0.01), max(ry, 0.01)
        rm = min(rx, ry)
        if kind == "ellipse":
            hw = op[5] / 2.0

            def sd(x, y):
                k = math.hypot((x - cx) / rx, (y - cy) / ry)
                return abs(k - 1) * rm - hw
            return sd, (cx - rx - hw, cy - ry - hw, cx + rx + hw, cy + ry + hw)

        def sd(x, y):
            return (math.hypot((x - cx) / rx, (y - cy) / ry) - 1) * rm
        return sd, (cx - rx, cy - ry, cx + rx, cy + ry)
    if kind == "arc":
        cx, cy, r, start, extent, w = op[1:7]
        hw = w / 2.0
        a0 = math.radians(start)
        a1 = math.radians(start + extent)
        lo, hi = min(a0, a1), max(a0, a1)
        e0 = (cx + r * math.cos(a0), cy - r * math.sin(a0))
        e1 = (cx + r * math.cos(a1), cy - r * math.sin(a1))

        def sd(x, y):
            ang = math.atan2(-(y - cy), x - cx)
            for k in (-2, -1, 0, 1, 2):     # bring the angle into [lo, hi] if possible
                a = ang + k * 2 * math.pi
                if lo <= a <= hi:
                    return abs(math.hypot(x - cx, y - cy) - r) - hw
            return min(math.hypot(x - e0[0], y - e0[1]), math.hypot(x - e1[0], y - e1[1])) - hw
        return sd, (cx - r - hw, cy - r - hw, cx + r + hw, cy + r + hw)
    raise ValueError(f"unknown op {kind}")


def glow_alpha(width: int, height: int) -> list:
    """Shape of a tile's backlight: 1 inside a rounded rectangle, fading out smoothly (feathered)
    towards the edges. Returns rows of floats 0..1."""
    feather = max(4.0, min(width, height) * 0.32)   # width of the soft edge
    radius = feather * 0.6                           # rounded corners of the lit core
    hx, hy = width / 2.0 - feather, height / 2.0 - feather   # half size of the lit core
    rows = []
    for yy in range(height):
        qy = abs(yy + 0.5 - height / 2.0) - (hy - radius)
        row = []
        for xx in range(width):
            qx = abs(xx + 0.5 - width / 2.0) - (hx - radius)
            # signed distance to a rounded rectangle (<= 0 inside the lit core)
            d = math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - radius
            t = 1.0 if d <= 0 else max(0.0, 1.0 - d / feather)
            row.append(t * t * (3 - 2 * t))
        rows.append(row)
    return rows


def glow_rows(alpha: list, bg: str, color: str, strength: float) -> list:
    """Colour a glow_alpha() shape: `color` mixed into `bg` by strength * alpha. Rows of (r, g, b)."""
    b, c = hex_rgb(bg), hex_rgb(color)
    d = (c[0] - b[0], c[1] - b[1], c[2] - b[2])
    return [[(b[0] + d[0] * a * strength, b[1] + d[1] * a * strength, b[2] + d[2] * a * strength) for a in row]
            for row in alpha]


def glow_field(width: int, height: int, bg: str, color: str, strength: float) -> list:
    """glow_alpha() coloured in one go. Rows of (r, g, b)."""
    return glow_rows(glow_alpha(width, height), bg, color, strength)


def render_layer(width: int, height: int, ops: list) -> list:
    """Render ops onto a transparent layer: rows of premultiplied (r, g, b, coverage).
    composite() puts it on any background, much faster than rendering again."""
    px = [[[0.0, 0.0, 0.0, 0.0] for _ in range(width)] for _ in range(height)]
    for op in ops:
        col = hex_rgb(op[-1])
        for yy, xx, a in _coverage(op, width, height):
            p = px[yy][xx]
            k = 1.0 - a
            p[0] = p[0] * k + col[0] * a
            p[1] = p[1] * k + col[1] * a
            p[2] = p[2] * k + col[2] * a
            p[3] = p[3] * k + a
    return px


def composite(layer: list, bg) -> list:
    """A render_layer() layer over a background colour or rows of (r, g, b). Rows of '#rrggbb'."""
    out = []
    solid = hex_rgb(bg) if isinstance(bg, str) else None
    for yy, row in enumerate(layer):
        brow = None if solid else bg[yy]
        line = []
        for xx, (r, g, b, a) in enumerate(row):
            base = solid or brow[xx]
            k = 1.0 - a
            line.append(rgb_hex((r + base[0] * k, g + base[1] * k, b + base[2] * k)))
        out.append(line)
    return out


def _coverage(op, width, height):
    """(y, x, coverage) of every pixel an op touches."""
    sd, (bx0, by0, bx1, by1) = _shape(op)
    x0, y0 = max(0, int(math.floor(bx0 - 1))), max(0, int(math.floor(by0 - 1)))
    x1, y1 = min(width - 1, int(math.ceil(bx1 + 1))), min(height - 1, int(math.ceil(by1 + 1)))
    for yy in range(y0, y1 + 1):
        cyp = yy + 0.5
        for xx in range(x0, x1 + 1):
            cxp = xx + 0.5
            d = sd(cxp, cyp)
            if d >= 0.75:
                continue
            if d <= -0.75:
                yield yy, xx, 1.0
                continue
            hits = 0
            for oy in _OFFS:
                for ox in _OFFS:
                    if sd(cxp + ox, cyp + oy) <= 0:
                        hits += 1
            if hits:
                yield yy, xx, hits / (SUB * SUB)


def render(width: int, height: int, ops: list, bg) -> list:
    """Render ops over a background: a colour ('#rrggbb') or rows of (r, g, b) of at least this size.
    Returns rows of '#rrggbb' strings."""
    if isinstance(bg, str):
        base = hex_rgb(bg)
        px = [[list(base) for _ in range(width)] for _ in range(height)]
    else:
        px = [[list(bg[yy][xx]) for xx in range(width)] for yy in range(height)]
    for op in ops:
        col = hex_rgb(op[-1])
        sd, (bx0, by0, bx1, by1) = _shape(op)
        x0, y0 = max(0, int(math.floor(bx0 - 1))), max(0, int(math.floor(by0 - 1)))
        x1, y1 = min(width - 1, int(math.ceil(bx1 + 1))), min(height - 1, int(math.ceil(by1 + 1)))
        for yy in range(y0, y1 + 1):
            row = px[yy]
            cyp = yy + 0.5
            for xx in range(x0, x1 + 1):
                cxp = xx + 0.5
                d = sd(cxp, cyp)
                if d >= 0.75:
                    continue
                if d <= -0.75:
                    a = 1.0
                else:
                    hits = 0
                    for oy in _OFFS:
                        for ox in _OFFS:
                            if sd(cxp + ox, cyp + oy) <= 0:
                                hits += 1
                    a = hits / (SUB * SUB)
                    if a == 0:
                        continue
                p = row[xx]
                p[0] += (col[0] - p[0]) * a
                p[1] += (col[1] - p[1]) * a
                p[2] += (col[2] - p[2]) * a
    return [[rgb_hex(p) for p in row] for row in px]


def photo_data(rows: list) -> str:
    """Pixel rows in the format Tk's PhotoImage.put() expects."""
    return " ".join("{" + " ".join(r) + "}" for r in rows)
