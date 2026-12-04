"""The nine sound pictures, drawn with QPainter exactly like the Mac app draws them."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient, QBrush, QFont

from .settings import THEMES, LIGHTS

REST = QColor("#3a3143")


def theme_colors(key):
    _, c1, c2, c3, cap = THEMES[key]
    return QColor(c1), QColor(c2), QColor(c3), QColor(cap)


def vertical_gradient(key, h):
    c1, c2, c3, _ = theme_colors(key)
    g = QLinearGradient(0, h, 0, 0)
    g.setColorAt(0, c1); g.setColorAt(0.6, c2); g.setColorAt(1, c3)
    return QBrush(g)


def with_alpha(c, a):
    """The colour at `a` times its own opacity (so a see-through custom colour stays see-through)."""
    c = QColor(c); c.setAlphaF(max(0.0, min(1.0, a * c.alphaF()))); return c


def css(c):
    """A colour for Qt style sheets, keeping its transparency."""
    c = QColor(c); return f"rgba({c.red()},{c.green()},{c.blue()},{c.alpha()})"


def draw(p: QPainter, style, w, h, frame, history, theme, light, ring_scale=1.0):
    p.setRenderHint(QPainter.Antialiasing)
    big = w > 500
    lv, pk = frame.levels, frame.peaks
    c1, c2, c3, cap = theme_colors(theme)
    grad = vertical_gradient(theme, h)
    hist = history if history else [lv]
    p.setPen(Qt.NoPen)

    if style == "bars":
        gap = 3 if big else 1.2
        bw = (w - gap * 59) / 60
        top = h - 6
        for i in range(60):
            x = i * (bw + gap)
            p.setBrush(REST); p.drawRect(QRectF(x, h - 2, bw, 2))
            bh = lv[i] * top
            if bh >= 1:
                p.setBrush(grad); p.drawRoundedRect(QRectF(x, h - bh, bw, bh), 1.5, 1.5)
            if pk[i] > 0.02:
                p.setBrush(cap); p.drawRect(QRectF(x, h - pk[i] * top - 3, bw, 2 if big else 1.5))

    elif style == "dots":
        cols, rows = (48, 14) if big else (24, 9)
        sx, sy = w / cols, (h - 6) / rows
        d = min(sx, sy) * 0.62
        for c in range(cols):
            a = c * 60 // cols; e = max(a + 1, (c + 1) * 60 // cols)
            v, q = float(max(lv[a:e])), float(max(pk[a:e]))
            lit = round(v * rows); pr = min(rows - 1, round(q * rows) - 1)
            x = sx * (c + 0.5)
            for r in range(rows):
                y = h - 3 - sy * (r + 0.5)
                rect = QRectF(x - d / 2, y - d / 2, d, d)
                if r < lit: p.setBrush(grad)
                elif r == pr and q > 0.05: p.setBrush(cap)
                else: p.setBrush(REST)
                p.drawEllipse(rect)

    elif style == "waves":
        rows_n = 16 if big else 12
        lw = 1.8 if big else 1.2
        groups = [QPainterPath() for _ in range(4)]
        for r in range(min(rows_n, len(hist))):
            sp = hist[r]
            s = 1 - r * (0.04 if big else 0.05)
            y0 = h - 6 - r * h * (0.05 if big else 0.06)
            amp, wd = h * 0.5 * s, w * 0.96 * s
            path = groups[min(3, r * 4 // rows_n)]
            for k in range(30):
                v = max(sp[2 * k], sp[2 * k + 1])
                pt = QPointF(w / 2 + (k / 29 - 0.5) * wd, y0 - v * amp)
                if k == 0: path.moveTo(pt)
                else: path.lineTo(pt)
        p.setBrush(Qt.NoBrush)
        for g, op in zip((3, 2, 1, 0), (0.18, 0.35, 0.6, 1.0)):
            p.setOpacity(op)
            pen = QPen(grad, lw * (1.25 if g == 0 else 1)); pen.setCapStyle(Qt.RoundCap); pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen); p.drawPath(groups[g])
        p.setOpacity(1)

    elif style == "stars":
        K = 110 if big else 48
        t = frame.time
        k2 = 1.5 if big else 1
        stars = []
        for j in range(3):
            for k in range(K):
                x = (k + 0.5) / K * w
                band = lv[min(59, k * 60 // K)]
                ph = x / w * math.pi * 3 + t * (0.9 + 0.35 * j) + j * 2.1
                amp = h * 0.34 * (0.2 + band) * (-0.8 if j == 1 else 1)
                hs = math.sin(k * 12.9898 + j * 78.233) * 43758.5453
                nz = (hs - math.floor(hs)) - 0.5
                y = max(4, min(h - 4, h / 2 + math.sin(ph) * amp + nz * h * 0.12))
                tw = 0.5 + 0.5 * math.sin(t * 5 + k * 1.7 + j * 3.1)
                stars.append((x, y, band * 0.75 + tw * 0.4))
        for x, y, v in stars:
            if v > 0.78:
                g = QRadialGradient(QPointF(x, y), 7 * k2)
                g.setColorAt(0, with_alpha(c2, 0.55)); g.setColorAt(1, with_alpha(c2, 0))
                p.setBrush(QBrush(g)); p.drawEllipse(QPointF(x, y), 7 * k2, 7 * k2)
        for x, y, v in stars:
            if v > 0.78: p.setBrush(cap); r = 1.7 * k2
            elif v > 0.48: p.setBrush(c3); r = 1.15 * k2
            else: p.setBrush(with_alpha(c1, 0.75)); r = 0.65 * k2
            p.drawEllipse(QPointF(x, y), r, r)

    elif style == "mirror":
        gap = 3 if big else 1.2
        bw = (w - gap * 59) / 60
        mid = h * 0.62; up = mid - 4; dn = h - mid - 2
        for i in range(60):
            x = i * (bw + gap)
            bh = max(1, lv[i] * up); rh = max(0.5, lv[i] * dn * 0.9)
            p.setOpacity(1); p.setBrush(grad); p.drawRect(QRectF(x, mid - bh, bw, bh))
            p.setOpacity(0.28); p.drawRect(QRectF(x, mid + 1.5, bw, rh))
        p.setOpacity(0.5); p.setPen(QPen(cap, 0.8)); p.drawLine(QPointF(0, mid + 0.7), QPointF(w, mid + 0.7)); p.setOpacity(1)

    elif style == "ring":
        cx, cy = w / 2, h / 2
        r0, ml = h * 0.2 * ring_scale, h * 0.25 * ring_scale   # ring_scale: the Mini's ring fills its card
        bass = (lv[0] + lv[2] + lv[4]) / 3
        rr = r0 * (0.55 + bass * 0.35)
        p.setOpacity(0.22); p.setBrush(c2); p.drawEllipse(QPointF(cx, cy), rr, rr); p.setOpacity(1)
        p.setBrush(Qt.NoBrush); p.setPen(QPen(REST, 1.5)); p.drawEllipse(QPointF(cx, cy), r0, r0)
        spokes = QPainterPath()
        dots = []
        for i in range(60):
            a = i / 60 * 2 * math.pi - math.pi / 2
            ca, sa = math.cos(a), math.sin(a)
            r1 = r0 + 3; r2 = r1 + max(1, lv[i] * ml); rp = r1 + pk[i] * ml + 3
            spokes.moveTo(cx + ca * r1, cy + sa * r1); spokes.lineTo(cx + ca * r2, cy + sa * r2)
            if pk[i] > 0.02: dots.append((cx + ca * rp, cy + sa * rp))
        pen = QPen(grad, 3.6 if big else 2); pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen); p.drawPath(spokes)
        p.setPen(Qt.NoPen); p.setBrush(cap)
        for x, y in dots: p.drawEllipse(QPointF(x, y), 1.5 if big else 1, 1.5 if big else 1)

    elif style == "silk":
        def curve(sp, sc):
            pts = [QPointF(k / 29 * w, h - 4 - max(sp[2 * k], sp[2 * k + 1]) * h * 0.82 * sc) for k in range(30)]
            path = QPainterPath(pts[0])
            for i in range(1, len(pts) - 1):
                path.quadTo(pts[i], (pts[i] + pts[i + 1]) / 2)
            path.lineTo(pts[-1])
            return path
        c0 = curve(lv, 1)
        cA = curve(hist[5] if len(hist) > 5 else lv, 0.9)
        cB = curve(hist[10] if len(hist) > 10 else lv, 0.8)
        area = QPainterPath(c0); area.lineTo(w, h); area.lineTo(0, h); area.closeSubpath()
        p.setOpacity(0.38); p.setBrush(grad); p.drawPath(area); p.setOpacity(1)
        p.setBrush(Qt.NoBrush)
        p.setOpacity(0.35); p.setPen(QPen(c1, 1.4 if big else 1)); p.drawPath(cB)
        p.setOpacity(0.55); p.setPen(QPen(c2, 1.6 if big else 1.1)); p.drawPath(cA)
        p.setOpacity(1); p.setPen(QPen(cap, 2.4 if big else 1.6)); p.drawPath(c0)

    elif style == "neon":
        n = 260 if big else 110
        t = frame.time
        comps = ((3, 4), (9, 12), (17, 22), (29, 34), (47, 46))
        path = QPainterPath()
        for k in range(n + 1):
            x = k / n
            y = sum(math.sin(x * math.pi * 2 * c[0] + t * (2 + j * 1.3) + j) * lv[c[1]] / (1 + j * 0.35) for j, c in enumerate(comps))
            pt = QPointF(x * w, max(4, min(h - 4, h / 2 + y * h * 0.16)))
            if k == 0: path.moveTo(pt)
            else: path.lineTo(pt)
        p.setBrush(Qt.NoBrush)
        p.setOpacity(0.6); p.setPen(QPen(REST, 1)); p.drawLine(QPointF(0, h / 2), QPointF(w, h / 2))
        for width, col, op in (((14 if big else 9), c3, 0.10), ((8 if big else 6), c3, 0.18), ((4 if big else 3), c2, 0.4), ((1.8 if big else 1.3), cap, 1.0)):
            pen = QPen(col, width); pen.setCapStyle(Qt.RoundCap); pen.setJoinStyle(Qt.RoundJoin)
            p.setOpacity(op); p.setPen(pen); p.drawPath(path)
        p.setOpacity(1)

    elif style == "vu":
        gap = max(8, w * 0.03)
        face_w = min((w - gap) / 2, h * 500 / 230)
        face_h = face_w * 230 / 500
        x0, y0 = (w - face_w * 2 - gap) / 2, (h - face_h) / 2
        vu_face(p, QRectF(x0, y0, face_w, face_h), frame.vu_l, frame.vu_peak_l, light, "LEFT")
        vu_face(p, QRectF(x0 + face_w + gap, y0, face_w, face_h), frame.vu_r, frame.vu_peak_r, light, "RIGHT")


def _fr(db):
    return (10 ** (db / 20) - 0.1) / 1.31254


MAJORS = [-20, -10, -7, -5, -3, -2, -1, 0, 1, 2, 3]
MINORS = [-18, -16, -14, -12, -9, -8, -6, -4, -2.5, -1.5, -0.5, 0.5, 1.5, 2.5]


def vu_face(p, rect, needle, peak, light, name):
    _, stops, ink_hex = LIGHTS[light]
    ink, red = QColor(ink_hex), QColor("#c42a2a")
    p.save()
    p.translate(rect.x(), rect.y())
    s = rect.width() / 500
    p.scale(s, s)
    face = QPainterPath(); face.addRoundedRect(QRectF(0, 0, 500, 230), 6, 6)
    p.setClipPath(face)
    g = QRadialGradient(QPointF(250, 270), 330)
    for loc, c in zip((0, 0.42, 0.78, 1), stops):
        g.setColorAt(loc, QColor(c))
    p.fillPath(face, QBrush(g))
    piv, R = QPointF(250, 300), 226

    def ang(q): return math.radians(-50 + 100 * q)
    def pt(a, r): return QPointF(piv.x() + r * math.sin(a), piv.y() - r * math.cos(a))

    def arc(a1, a2, r, pen):
        path = QPainterPath()
        steps = 40
        for k in range(steps + 1):
            a = a1 + (a2 - a1) * k / steps
            q = pt(a, r)
            if k == 0: path.moveTo(q)
            else: path.lineTo(q)
        p.setPen(pen); p.setBrush(Qt.NoBrush); p.drawPath(path)

    zero = ang(_fr(0))
    p.setOpacity(0.55); arc(ang(0), ang(1), R - 34, QPen(ink, 1)); p.setOpacity(1)
    arc(ang(0), zero, R, QPen(ink, 1.6))
    arc(zero, ang(1), R + 4, QPen(red, 7))
    for db in MAJORS:
        a = ang(_fr(db)); p.setPen(QPen(red if db >= 0 else ink, 2.2 if db >= 0 else 2)); p.drawLine(pt(a, R), pt(a, R + 15))
    for db in MINORS:
        a = ang(_fr(db)); p.setPen(QPen(red if db > 0 else ink, 1.1)); p.drawLine(pt(a, R), pt(a, R + 8))
    p.setOpacity(0.6)
    for pc in range(10, 101, 10):
        q = (pc / 100 - 0.1) / 1.31254
        a = ang(q); p.setPen(QPen(ink, 1)); p.drawLine(pt(a, R - 34), pt(a, R - (24 if pc % 50 == 0 else 28)))
    p.setOpacity(1)
    f = QFont(); f.setPixelSize(13); f.setWeight(QFont.DemiBold); p.setFont(f)
    for db in MAJORS:
        q = pt(ang(_fr(db)), R + 30)
        label = f"+{db}" if db > 0 else ("0" if db == 0 else f"−{-db}")
        p.setPen(red if db >= 0 else ink)
        p.drawText(QRectF(q.x() - 20, q.y() - 10, 40, 20), Qt.AlignCenter, label)
    f.setPixelSize(22); f.setWeight(QFont.Bold); p.setFont(f); p.setPen(ink)
    p.drawText(QRectF(200, 138, 100, 28), Qt.AlignCenter, "VU")
    f.setPixelSize(11); f.setWeight(QFont.DemiBold); f.setLetterSpacing(QFont.AbsoluteSpacing, 2); p.setFont(f)
    p.setPen(with_alpha(ink, 0.8)); p.drawText(QRectF(18, 202, 140, 20), Qt.AlignLeft | Qt.AlignVCenter, name)
    f.setPixelSize(9); f.setLetterSpacing(QFont.AbsoluteSpacing, 1.4); p.setFont(f)
    p.setPen(with_alpha(ink, 0.75)); p.drawText(QRectF(428, 178, 60, 16), Qt.AlignCenter, "PEAK")
    a = ang(needle)
    p.setPen(QPen(QColor(0, 0, 0, 46), 3)); p.drawLine(piv, pt(a + 0.024, 240))
    p.setPen(QPen(QColor("#1d1712"), 1.8)); p.drawLine(piv, pt(a, 242))
    p.setPen(Qt.NoPen); p.setBrush(QColor("#14110f")); p.drawRoundedRect(QRectF(196, 199, 108, 40), 14, 14)
    lamp = QColor("#ff3b30") if peak else QColor("#6b3a2a")
    if peak:
        p.setOpacity(0.35); p.setBrush(lamp); p.drawEllipse(QPointF(458, 204), 13, 13); p.setOpacity(1)
    p.setBrush(lamp); p.drawEllipse(QPointF(458, 204), 5, 5)
    glass = QPainterPath(); glass.moveTo(0, 0); glass.lineTo(500, 0); glass.lineTo(500, 58); glass.quadTo(250, 30, 0, 96); glass.closeSubpath()
    p.fillPath(glass, QColor(255, 255, 255, 26))
    vg = QRadialGradient(QPointF(250, 140), 300)
    vg.setColorAt(0.55, QColor(0, 0, 0, 0)); vg.setColorAt(1, QColor(0, 0, 0, 140))
    p.fillPath(face, QBrush(vg))
    p.setClipping(False)
    p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor("#050404"), 2 / s)); p.drawRoundedRect(QRectF(-1, -1, 502, 232), 6, 6)
    p.restore()
