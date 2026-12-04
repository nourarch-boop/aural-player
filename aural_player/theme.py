"""Exact color tokens, typography, EQ presets, visualizer themes, and procedural scenic artwork."""
from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from typing import Iterable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)

# ---------------------------------------------------------------------------
# Exact Mood Board + Nour Multimedia Color Palette
# ---------------------------------------------------------------------------
SHELL_BG = "#231322"          # Deep warm charcoal-plum outer canvas
SHELL_MID = "#281626"         # Main window interior surface
SHELL_BORDER = "#53384d"      # 1px outer frameless window border
HEADER_BG = "#221221"         # Top 58px frameless header bar
HEADER_DIVIDER = "#3e273a"    # Subtle hairline under header / between nav items

CARD_BG = "#291727"           # Standard card surface (Hero, Playlists, Timeline, EQ, Transport)
CARD_BG_ALT = "#2c192a"       # Playback volume card surface
CARD_BORDER = "#493246"       # Crisp 1px plum hairline border on all 16px cards
WELL_BG = "#1d111c"           # Deep recessed inner surface

BTN_BG = "#331e31"            # Inactive pill / action button fill
BTN_HOVER = "#42273f"         # Hover plum fill
BTN_BORDER = "#583d55"        # Inactive pill border

ON_BG = "#9e2b56"             # Active tab / active preset / active style rose-berry fill
ON_BG_DARK = "#7d2245"        # Active gradient lower stop
ON_HOVER = "#b33262"          # Active hover
ON_BORDER = "#ef89b5"         # Signature Nour luminous pink-rose active rim

CTA_LEFT = "#e23d73"          # "Play playlist" left gradient stop
CTA_RIGHT = "#b42b58"         # "Play playlist" right gradient stop
CTA_BORDER = "#ff82ad"        # "Play playlist" border

ROW_ACTIVE_LEFT = "#7a2645"   # Active playlist row left gradient stop
ROW_ACTIVE_RIGHT = "#3a1b2e"  # Active playlist row right gradient stop
ROW_ACTIVE_BAR = "#ff4778"    # 5px vertical neon-rose bar on active track row

TEXT_PRIMARY = "#f7edf6"      # Crisp warm white
TEXT_SECONDARY = "#decfe2"    # Soft lavender-white
TEXT_MUTED = "#b8a5bc"        # Muted plum-grey
TEXT_DIM = "#8f7c95"          # Subtle labels / dividers

ROSE = "#f45a8f"              # Nour signature rose
PINK = "#ffc1d6"              # Nour light pink node core
CRIMSON = "#fa316e"           # Bright rose-red edge
AMBER = "#f6b549"             # Digital split timestamps & warm amber highlights
AMBER_BRIGHT = "#ffd678"      # Bright core of knob & timeline progress bar
AMBER_DEEP = "#ff7b39"        # Warm copper-orange outer glow
UNDERLINE_LEFT = "#f45a8f"    # Section underline gradient start
UNDERLINE_RIGHT = "#ff944d"   # Section underline gradient end
REST_TRACK = "#3c283a"        # Unlit slider / knob / meter track

UI_FAMILIES = ["Inter", "SF Pro Text", "Noto Sans", "Cantarell", "DejaVu Sans", "sans-serif"]
ARABIC_FAMILIES = ["Noto Naskh Arabic", "Noto Sans Arabic", "Amiri", "Geeza Pro", "DejaVu Sans", "sans-serif"]


def ui_font(px: int, weight: QFont.Weight | int = QFont.Weight.Normal, italic: bool = False) -> QFont:
    f = QFont()
    f.setFamilies(UI_FAMILIES)
    f.setPixelSize(max(8, int(px)))
    f.setWeight(weight)
    f.setItalic(italic)
    return f


def tabular_font(px: int, weight: QFont.Weight | int = QFont.Weight.Normal) -> QFont:
    """Fixed-width digits so playback clocks, track durations, and percentages never jitter."""
    f = ui_font(px, weight)
    try:
        f.setFeature(QFont.Tag("tnum"), 1)
    except Exception:
        pass
    return f


def arabic_font(px: int, weight: QFont.Weight | int = QFont.Weight.DemiBold) -> QFont:
    """Joined Arabic typography with zero letter-spacing so ligatures stay intact."""
    f = QFont()
    f.setFamilies(ARABIC_FAMILIES)
    f.setPixelSize(max(10, int(px)))
    f.setWeight(weight)
    f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.0)
    return f


def format_duration(seconds: float | int) -> str:
    seconds = max(0, int(round(float(seconds))))
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def signed_db(val: float) -> str:
    if abs(val) < 0.05:
        return "0"
    sign = "+" if val > 0 else "-"
    return f"{sign}{abs(val):.1f}"


def with_alpha(color: QColor | str, alpha: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, alpha * c.alphaF())))
    return c


# ---------------------------------------------------------------------------
# 24-Band Equalizer & Nour Sound Presets
# ---------------------------------------------------------------------------
EQ_BANDS = [
    25, 32, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315,
    400, 500, 630, 800, 1000, 1600, 2500, 4000, 6300, 10000, 14000, 18000,
]
EQ_LABELS = [
    "25", "32", "40", "50", "63", "80", "100", "125", "160", "200", "250", "315",
    "400", "500", "630", "800", "1k", "1.6k", "2.5k", "4k", "6.3k", "10k", "14k", "18k",
]

QUICK_PRESETS = ["Flat", "Standard", "Rock", "Cinema", "Gaming", "Custom"]


def _spread_10_to_24(g10: list[float]) -> list[float]:
    legacy = [math.log2(f) for f in (31, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)]
    out: list[float] = []
    for f in EQ_BANDS:
        x = math.log2(f)
        if x <= legacy[0]:
            out.append(float(g10[0]))
            continue
        if x >= legacy[-1]:
            out.append(float(g10[-1]))
            continue
        for i in range(9):
            if x <= legacy[i + 1]:
                u = (x - legacy[i]) / (legacy[i + 1] - legacy[i])
                out.append(round((g10[i] * (1.0 - u) + g10[i + 1] * u) * 2.0) / 2.0)
                break
    return out


# Exact mood board "Gaming" 24-band curve (+4.0, +4.0, +3.5 ... +5.0 ... +1.0) with Preamp -6.5 dB
GAMING_MOODBOARD_24 = [
    4.0, 4.0, 3.5, 3.5, 3.0, 2.0, 1.0, 0.0, -0.5, -1.5, -2.0, -1.5,
    -1.5, -1.0, -0.5, 0.5, 1.0, 3.0, 4.5, 5.0, 3.5, 2.5, 1.5, 1.0,
]

PRESET_CURVES: dict[str, tuple[float, list[float]]] = {
    "Flat": (0.0, [0.0] * 24),
    "Standard": (0.0, _spread_10_to_24([2.0, 1.5, 1.0, 0.0, -0.5, 0.0, 0.5, 1.0, 1.5, 1.0])),
    "Rock": (-2.5, _spread_10_to_24([5.0, 4.0, 2.0, -1.0, -2.0, 1.0, 3.0, 4.0, 5.0, 5.0])),
    "Cinema": (-3.0, _spread_10_to_24([6.0, 5.0, 3.0, 1.0, -1.0, 1.0, 3.0, 3.0, 2.0, 1.0])),
    "Gaming": (-6.5, list(GAMING_MOODBOARD_24)),
    "Acoustic": (-2.0, _spread_10_to_24([5.0, 4.9, 3.95, 1.05, 2.15, 1.75, 3.5, 4.1, 3.55, 2.15])),
    "Bass Booster": (-3.0, _spread_10_to_24([5.5, 4.35, 3.5, 2.5, 1.25, 0.0, 0.0, 0.0, 0.0, 0.0])),
    "Classical": (-2.0, _spread_10_to_24([4.75, 3.75, 3.0, 2.5, -1.5, -1.5, 0.0, 2.25, 3.25, 3.75])),
    "Electronic": (-2.0, _spread_10_to_24([4.25, 3.8, 1.2, 0.0, -2.15, 2.25, 0.85, 1.25, 3.95, 4.8])),
    "Jazz": (-1.5, _spread_10_to_24([4.0, 3.0, 1.5, 2.25, -1.5, -1.5, 0.0, 1.5, 3.0, 3.75])),
    "Pop": (-1.5, _spread_10_to_24([-1.5, -1.0, 0.0, 2.0, 4.0, 4.0, 2.0, 0.0, -1.0, -1.5])),
    "Vocal Booster": (-1.5, _spread_10_to_24([-1.5, -3.0, -3.0, 1.5, 3.75, 3.75, 3.0, 1.5, 0.0, -1.5])),
}

# ---------------------------------------------------------------------------
# Nour Sound Visualizer Styles & Colour Themes
# ---------------------------------------------------------------------------
SOUND_STYLES = [
    ("bars", "Bars"),
    ("dots", "Dots"),
    ("waves", "3D Waves"),
    ("stars", "Stars"),
    ("mirror", "Mirror"),
    ("ring", "Ring"),
    ("silk", "Silk"),
    ("neon", "Neon"),
    ("vu", "VU"),
]

NOW_PLAYING_WAVE_MODES = [
    ("stars", "Stars"),
    ("bars", "Bars"),
    ("ring", "Ring"),
    ("amber_wave", "Amber Wave"),
]

THEMES: dict[str, tuple[str, str, str, str, str]] = {
    "nour": ("Nour pink", "#ed87b1", "#f45a8f", "#fa316e", "#ffc1d6"),
    "sunset": ("Sunset", "#ffb36b", "#ff7a59", "#e8366f", "#ffe0c2"),
    "ocean": ("Ocean", "#5fd4e8", "#3a9bf0", "#6a5cf5", "#d4f3ff"),
    "aurora": ("Aurora", "#6ff0b4", "#41c9c9", "#a06bff", "#dcfff0"),
    "gold": ("Gold", "#f7d58b", "#e8b04a", "#d0812b", "#fff1cf"),
    "moon": ("Moonlight", "#8f8a9c", "#c9c3d6", "#ffffff", "#ffffff"),
    "ruby": ("Ruby", "#ff7b8a", "#e0334f", "#a8173a", "#ffd0d6"),
    "coral": ("Coral", "#ffb199", "#ff7a66", "#e84b5a", "#ffe3da"),
    "mint": ("Mint", "#a6f4d0", "#4fd6a5", "#1fa37f", "#e2fff3"),
    "lavender": ("Lavender", "#d7c2ff", "#a98bff", "#7a5cf0", "#efe6ff"),
    "ice": ("Ice", "#dff6ff", "#9fdcff", "#5aa9e6", "#ffffff"),
    "ember": ("Ember", "#ffd36b", "#ff8a3d", "#e2402b", "#fff0cc"),
}
QUICK_THEMES = ["nour", "sunset", "ocean", "aurora", "gold", "moon"]

LIGHTS = {
    "amber": ("Warm amber", ["#ffefc9", "#f5d394", "#d9a258", "#8a5522"], "#2a1d12"),
    "ivory": ("Ivory", ["#fffdf6", "#f2ecdc", "#d6ccb4", "#8f856f"], "#2b2723"),
    "rose": ("Nour rose", ["#ffe9f1", "#f6bfd3", "#d97fa3", "#7a3553"], "#3a1526"),
}


def hsv_to_argb_hex(h: float, s: float, v: float, a: float = 1.0) -> str:
    hh = (h % 360.0) / 60.0
    s = max(0.0, min(1.0, s))
    v = max(0.0, min(1.0, v))
    a = max(0.0, min(1.0, a))
    c = v * s
    x = c * (1.0 - abs(hh % 2.0 - 1.0))
    m = v - c
    r, g, b = [(c, x, 0.0), (x, c, 0.0), (0.0, c, x), (0.0, x, c), (x, 0.0, c), (c, 0.0, x)][int(hh) % 6]
    return "#%02x%02x%02x%02x" % (
        round(a * 255),
        round((r + m) * 255),
        round((g + m) * 255),
        round((b + m) * 255),
    )


def argb_hex_to_hsva(hexa: str) -> tuple[float, float, float, float]:
    t = (hexa or "#fff45a8f").lstrip("#")
    if len(t) == 6:
        t = "ff" + t
    if len(t) != 8:
        t = "fff45a8f"
    a, r, g, b = (int(t[i : i + 2], 16) / 255.0 for i in (0, 2, 4, 6))
    mx, mn = max(r, g, b), min(r, g, b)
    d = mx - mn
    if d == 0:
        h = 0.0
    elif mx == r:
        h = 60.0 * (((g - b) / d) % 6.0)
    elif mx == g:
        h = 60.0 * ((b - r) / d + 2.0)
    else:
        h = 60.0 * ((r - g) / d + 4.0)
    if h < 0:
        h += 360.0
    return h, (0.0 if mx == 0 else d / mx), mx, a


def set_custom_theme(hexa: str) -> None:
    h, s, v, a = argb_hex_to_hsva(hexa)
    THEMES["custom"] = (
        "My colour",
        hsv_to_argb_hex(h, s * 0.55, min(1.0, v * 1.08 + 0.10), a),
        hsv_to_argb_hex(h, s, v, a),
        hsv_to_argb_hex(h, min(1.0, s * 1.08 + 0.08), v * 0.80, a),
        hsv_to_argb_hex(h, s * 0.25, 1.0, min(1.0, a + 0.2)),
    )


set_custom_theme("#fff45a8f")


def theme_qcolors(key: str) -> tuple[QColor, QColor, QColor, QColor]:
    entry = THEMES.get(key) or THEMES["gold"]
    _, c1, c2, c3, cap = entry
    return QColor(c1), QColor(c2), QColor(c3), QColor(cap)


# ---------------------------------------------------------------------------
# Dominant Ambient Glow Color Extraction + Procedural Scenic Artwork
# ---------------------------------------------------------------------------
def extract_ambient_color(pixmap: QPixmap | None) -> QColor:
    """Sample a warm, rich ambient color from cover art for the Now Playing Hero glow."""
    if pixmap is None or pixmap.isNull():
        return QColor("#9e4436")
    img = pixmap.toImage().scaled(24, 24, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    r_sum = g_sum = b_sum = w_sum = 0.0
    for y in range(img.height()):
        for x in range(img.width()):
            c = img.pixelColor(x, y)
            sat = c.hsvSaturationF()
            val = c.valueF()
            weight = 0.25 + sat * 1.5 + (0.4 if 0.2 < val < 0.9 else 0.0)
            r_sum += c.red() * weight
            g_sum += c.green() * weight
            b_sum += c.blue() * weight
            w_sum += weight
    if w_sum <= 0:
        return QColor("#9e4436")
    col = QColor(int(r_sum / w_sum), int(g_sum / w_sum), int(b_sum / w_sum))
    h, s, v, _ = col.getHsvF()
    return QColor.fromHsvF(max(0.0, h), min(0.88, max(0.45, s * 1.15)), min(0.75, max(0.42, v * 0.95)))


def draw_brand_waveform(p: QPainter, rect: QRectF) -> None:
    """Paint the 5-peak glowing pink ECG/waveform glyph next to 'Aural Player'."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    cx, cy = rect.center().x(), rect.center().y()
    w, h = rect.width(), rect.height()

    glow = QRadialGradient(QPointF(cx, cy), w * 0.6)
    glow.setColorAt(0.0, QColor(250, 49, 110, 75))
    glow.setColorAt(1.0, QColor(250, 49, 110, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(glow))
    p.drawEllipse(QPointF(cx, cy), w * 0.6, h * 0.6)

    pts = [
        (0.04, 0.50),
        (0.16, 0.50),
        (0.24, 0.34),
        (0.33, 0.66),
        (0.44, 0.12),
        (0.54, 0.88),
        (0.65, 0.24),
        (0.75, 0.68),
        (0.84, 0.44),
        (0.96, 0.50),
    ]
    path = QPainterPath()
    for idx, (ux, uy) in enumerate(pts):
        pt = QPointF(rect.left() + ux * w, rect.top() + uy * h)
        if idx == 0:
            path.moveTo(pt)
        else:
            path.lineTo(pt)

    grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
    grad.setColorAt(0.0, QColor("#ff75a0"))
    grad.setColorAt(0.55, QColor("#fa316e"))
    grad.setColorAt(1.0, QColor("#ff4d79"))

    pen_glow = QPen(QColor(250, 49, 110, 85), max(3.2, w * 0.18))
    pen_glow.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen_glow.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(pen_glow)
    p.drawPath(path)

    pen = QPen(QBrush(grad), max(1.9, w * 0.095))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.drawPath(path)
    p.restore()


def generate_scenic_artwork(scene_key: str, width: int = 640, height: int = 400) -> QPixmap:
    """Render lush, atmospheric scenic cover art matching the mood board themes & fallback tracks."""
    img = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    w, h = float(width), float(height)
    key = (scene_key or "").lower()

    if "sunset" in key or "amber" in key or "echoes" in key:
        # Crimson-amber sunset over calm ocean waves with glowing sun reflection
        sky = QLinearGradient(0, 0, 0, h * 0.62)
        sky.setColorAt(0.0, QColor("#7c2852"))
        sky.setColorAt(0.38, QColor("#d9434e"))
        sky.setColorAt(0.75, QColor("#ff7b32"))
        sky.setColorAt(1.0, QColor("#ffb84d"))
        p.fillRect(QRectF(0, 0, w, h * 0.62), sky)

        # Soft clouds
        p.setPen(Qt.PenStyle.NoPen)
        for cx, cy, rw, rh, col in [
            (0.25, 0.20, 0.42, 0.08, QColor(255, 130, 110, 65)),
            (0.72, 0.26, 0.48, 0.09, QColor(255, 145, 95, 70)),
            (0.48, 0.12, 0.55, 0.07, QColor(180, 60, 95, 80)),
        ]:
            g = QRadialGradient(QPointF(cx * w, cy * h), rw * w)
            g.setColorAt(0.0, col)
            g.setColorAt(1.0, QColor(col.red(), col.green(), col.blue(), 0))
            p.setBrush(g)
            p.drawEllipse(QPointF(cx * w, cy * h), rw * w, rh * h)

        # Glowing sun disc
        sun_c = QPointF(w * 0.52, h * 0.47)
        sun_halo = QRadialGradient(sun_c, w * 0.22)
        sun_halo.setColorAt(0.0, QColor(255, 248, 175, 245))
        sun_halo.setColorAt(0.25, QColor(255, 195, 75, 180))
        sun_halo.setColorAt(1.0, QColor(255, 110, 40, 0))
        p.setBrush(sun_halo)
        p.drawEllipse(sun_c, w * 0.22, w * 0.22)
        p.setBrush(QColor("#fff3a8"))
        p.drawEllipse(sun_c, min(w, h) * 0.068, min(w, h) * 0.068)

        # Ocean + shimmering sun path
        sea = QLinearGradient(0, h * 0.56, 0, h)
        sea.setColorAt(0.0, QColor("#732c46"))
        sea.setColorAt(0.45, QColor("#3e1f3a"))
        sea.setColorAt(1.0, QColor("#1a1326"))
        p.fillRect(QRectF(0, h * 0.56, w, h * 0.44), sea)

        for i in range(26):
            t = i / 25.0
            yy = h * (0.57 + t * 0.41)
            spread = w * (0.04 + 0.14 * t) * (0.75 + 0.25 * math.sin(i * 1.9))
            shimmer = QLinearGradient(sun_c.x() - spread, yy, sun_c.x() + spread, yy)
            shimmer.setColorAt(0.0, QColor(255, 140, 50, 0))
            shimmer.setColorAt(0.5, QColor(255, 210, 95, int(210 * (1.0 - 0.55 * t))))
            shimmer.setColorAt(1.0, QColor(255, 140, 50, 0))
            p.setBrush(shimmer)
            p.drawRoundedRect(QRectF(sun_c.x() - spread, yy, spread * 2, 2.2 + t * 3.0), 1.5, 1.5)

    elif "highland" in key or "mountain" in key:
        # Violet-rose alpine twilight peaks
        sky = QLinearGradient(0, 0, 0, h)
        sky.setColorAt(0.0, QColor("#4d4a7d"))
        sky.setColorAt(0.45, QColor("#c86b85"))
        sky.setColorAt(1.0, QColor("#23243b"))
        p.fillRect(QRectF(0, 0, w, h), sky)
        for layer, pts_norm, col in [
            (0, [(0, 0.72), (0.22, 0.44), (0.45, 0.60), (0.68, 0.36), (0.90, 0.56), (1.0, 0.48)], QColor("#5d4f7c")),
            (1, [(0, 0.82), (0.18, 0.58), (0.42, 0.42), (0.65, 0.68), (0.85, 0.52), (1.0, 0.70)], QColor("#383556")),
            (2, [(0, 1.0), (0.12, 0.72), (0.36, 0.64), (0.62, 0.78), (0.88, 0.66), (1.0, 0.82)], QColor("#212036")),
        ]:
            mp = QPainterPath(QPointF(0, h))
            for ux, uy in pts_norm:
                mp.lineTo(QPointF(ux * w, uy * h))
            mp.lineTo(QPointF(w, h))
            mp.closeSubpath()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawPath(mp)

    elif "paper" in key or "window" in key:
        # Warm golden sunlit wall with wooden window & autumn leaf shadows
        wall = QLinearGradient(0, 0, w, h)
        wall.setColorAt(0.0, QColor("#e3904f"))
        wall.setColorAt(0.55, QColor("#a8552e"))
        wall.setColorAt(1.0, QColor("#4a251c"))
        p.fillRect(QRectF(0, 0, w, h), wall)
        p.setPen(QPen(QColor("#3b1c14"), max(3.0, w * 0.015)))
        p.setBrush(QColor("#2c1918"))
        win_r = QRectF(w * 0.62, h * 0.22, w * 0.22, h * 0.52)
        p.drawRoundedRect(win_r, 4, 4)
        pane_grad = QLinearGradient(win_r.topLeft(), win_r.bottomRight())
        pane_grad.setColorAt(0.0, QColor("#ffb870"))
        pane_grad.setColorAt(1.0, QColor("#4d2d2a"))
        p.setBrush(pane_grad)
        p.drawRect(win_r.adjusted(6, 6, -6, -6))
        p.drawLine(QPointF(win_r.center().x(), win_r.top()), QPointF(win_r.center().x(), win_r.bottom()))
        p.drawLine(QPointF(win_r.left(), win_r.center().y()), QPointF(win_r.right(), win_r.center().y()))
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(28):
            lx = (math.sin(i * 7.3) * 0.5 + 0.5) * w * 0.72
            ly = (math.cos(i * 5.1) * 0.5 + 0.5) * h * 0.65
            p.setBrush(QColor(68, 28, 16, 130))
            p.drawEllipse(QPointF(lx, ly), w * 0.035, h * 0.048)

    elif "tide" in key or "dune" in key:
        # Sweeping golden desert dunes at dusk
        sky = QLinearGradient(0, 0, 0, h * 0.5)
        sky.setColorAt(0.0, QColor("#b07b6b"))
        sky.setColorAt(1.0, QColor("#f5be86"))
        p.fillRect(QRectF(0, 0, w, h), sky)
        for y0, y1, y2, col in [
            (0.55, 0.34, 0.62, QColor("#d99a6c")),
            (0.74, 0.48, 0.52, QColor("#a86e4c")),
            (0.92, 0.64, 0.78, QColor("#694235")),
        ]:
            dp = QPainterPath(QPointF(0, h))
            dp.lineTo(QPointF(0, y0 * h))
            dp.cubicTo(QPointF(w * 0.35, y1 * h), QPointF(w * 0.68, y2 * h), QPointF(w, (y1 + 0.06) * h))
            dp.lineTo(QPointF(w, h))
            dp.closeSubpath()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawPath(dp)

    elif "night" in key or "journal" in key or "city" in key:
        # Twilight violet skyline with crescent moon & warm lit windows
        sky = QLinearGradient(0, 0, 0, h)
        sky.setColorAt(0.0, QColor("#3d2252"))
        sky.setColorAt(0.55, QColor("#8d3b68"))
        sky.setColorAt(1.0, QColor("#221833"))
        p.fillRect(QRectF(0, 0, w, h), sky)
        # Crescent moon
        mc = QPointF(w * 0.78, h * 0.25)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ffe6a3"))
        p.drawEllipse(mc, h * 0.09, h * 0.09)
        p.setBrush(QColor("#5b2c5c"))
        p.drawEllipse(mc + QPointF(-h * 0.035, -h * 0.015), h * 0.082, h * 0.082)
        # Skyline silhouette + glowing amber windows
        blds = [(0.0, 0.68, 0.14), (0.13, 0.56, 0.13), (0.25, 0.64, 0.16), (0.40, 0.50, 0.15),
                (0.54, 0.60, 0.16), (0.69, 0.54, 0.15), (0.83, 0.63, 0.18)]
        for bx, by, bw in blds:
            p.setBrush(QColor("#1e162e"))
            p.drawRect(QRectF(bx * w, by * h, bw * w, (1.0 - by) * h))
            p.setBrush(QColor("#ffb84d"))
            for wy in range(int(by * h + 12), int(h - 12), 18):
                for wx in range(int(bx * w + 10), int((bx + bw) * w - 12), 16):
                    if (wx * 7 + wy * 13) % 5 == 0:
                        p.drawRect(QRectF(wx, wy, 5, 7))

    elif "lantern" in key or "hours" in key or "playlist" in key:
        # Warm Arabian twilight terrace with glowing amber lantern, bougainvillea & crescent moon
        sky = QLinearGradient(0, 0, 0, h)
        sky.setColorAt(0.0, QColor("#59234e"))
        sky.setColorAt(0.55, QColor("#c84b6b"))
        sky.setColorAt(1.0, QColor("#2a172b"))
        p.fillRect(QRectF(0, 0, w, h), sky)
        # Crescent moon
        mc = QPointF(w * 0.78, h * 0.24)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#ffe49e"))
        p.drawEllipse(mc, h * 0.075, h * 0.075)
        p.setBrush(QColor("#783058"))
        p.drawEllipse(mc + QPointF(-h * 0.03, -h * 0.01), h * 0.07, h * 0.07)
        # Distant domes & minarets
        p.setBrush(QColor("#331a38"))
        p.drawRect(QRectF(0, h * 0.68, w, h * 0.32))
        p.drawEllipse(QPointF(w * 0.62, h * 0.68), w * 0.10, h * 0.09)
        p.drawRect(QRectF(w * 0.76, h * 0.48, w * 0.022, h * 0.22))
        # Stone ledge + glowing brass lantern
        p.setBrush(QColor("#472638"))
        p.drawRoundedRect(QRectF(0, h * 0.78, w * 0.62, h * 0.22), 6, 6)
        lc = QPointF(w * 0.28, h * 0.64)
        l_glow = QRadialGradient(lc, w * 0.28)
        l_glow.setColorAt(0.0, QColor(255, 220, 120, 230))
        l_glow.setColorAt(0.4, QColor(255, 130, 50, 120))
        l_glow.setColorAt(1.0, QColor(255, 80, 50, 0))
        p.setBrush(l_glow)
        p.drawEllipse(lc, w * 0.28, w * 0.28)
        p.setPen(QPen(QColor("#3a1b1e"), 3))
        p.setBrush(QColor("#ffcf6e"))
        p.drawRoundedRect(QRectF(lc.x() - w * 0.075, lc.y() - h * 0.11, w * 0.15, h * 0.22), 8, 8)
        # Pink blossoms top-left
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(22):
            bx = (i % 6) * w * 0.09 + (i * 11 % 17)
            by = (i // 6) * h * 0.08 + (i * 7 % 15)
            p.setBrush(QColor("#ff477e" if i % 2 == 0 else "#ff7aa8"))
            p.drawEllipse(QPointF(bx, by), w * 0.032, w * 0.026)

    else:
        # Deterministic rich plum-rose-amber artwork from title seed
        seed = sum(ord(ch) for ch in (scene_key or "Aural"))
        bg = QLinearGradient(0, 0, w, h)
        bg.setColorAt(0.0, QColor.fromHsv((seed * 17) % 360, 155, 165))
        bg.setColorAt(0.55, QColor("#5d2648"))
        bg.setColorAt(1.0, QColor("#241526"))
        p.fillRect(QRectF(0, 0, w, h), bg)
        glow = QRadialGradient(QPointF(w * 0.62, h * 0.42), w * 0.45)
        glow.setColorAt(0.0, QColor(255, 165, 90, 150))
        glow.setColorAt(1.0, QColor(244, 90, 143, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(w * 0.62, h * 0.42), w * 0.45, h * 0.45)

    p.end()
    return QPixmap.fromImage(img)
