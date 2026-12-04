"""Nour Music look for Qt: cards, buttons, switches, sliders, the backlit knob and the logo."""
import math
import os

from PySide6.QtCore import QPointF, QRectF, Qt, Signal, QSize
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QLinearGradient, QPainter, QPainterPath, QPen,
                           QRadialGradient, QBrush)
from PySide6.QtWidgets import (QApplication, QFrame, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QHBoxLayout, QWidget,
                               QAbstractButton)

from . import visuals

SHELL, HEADER, BORDER = "#24222e", "#17141f", "#554052"
CARD, CARD_BORDER, WELL, PILL = "#2b2734", "#3d3346", "#1d1a26", "#211e2a"
BUTTON, BUTTON_BORDER, ON, ON_BORDER = "#302737", "#57445f", "#61334f", "#ef89b5"
TEXT, TEXT2, MUTED, LABEL = "#f2edf3", "#d9c9df", "#bdb0c4", "#c8bacf"
REST, PINK, ROSE, GREEN, OFF, GRAPH, GRID = "#3a3143", "#ffc1d6", "#f45a8f", "#7ed6a7", "#8f7f97", "#a597ad", "#2f2a38"
AMBER = "#f0b860"

TITLE_FAMILIES = ["Didot", "Bodoni Moda", "Noto Serif Display", "Playfair Display", "DejaVu Serif", "serif"]
UI_FAMILIES = ["SF Pro Text", "Inter", "Noto Sans", "Cantarell", "DejaVu Sans", "sans-serif"]


def load_fonts():
    here = os.path.join(os.path.dirname(__file__), "fonts")
    if os.path.isdir(here):
        for f in os.listdir(here):
            if f.lower().endswith((".ttf", ".otf")):
                QFontDatabase.addApplicationFont(os.path.join(here, f))


def ui_font(px, weight=QFont.Normal):
    f = QFont(); f.setFamilies(UI_FAMILIES); f.setPixelSize(px); f.setWeight(weight)
    return f


def title_font(px):
    f = QFont(); f.setFamilies(TITLE_FAMILIES); f.setPixelSize(px)
    return f


def label(text, px=13, color=TEXT2, weight=QFont.Normal, wrap=False):
    l = QLabel(text)
    l.setFont(ui_font(px, weight))
    l.setStyleSheet(f"color:{color};background:transparent;")
    l.setWordWrap(wrap)
    return l


def title(text, px=25, color=TEXT):
    l = QLabel(text)
    l.setFont(title_font(px))
    l.setStyleSheet(f"color:{color};background:transparent;")
    return l


class Eyebrow(QLabel):
    def __init__(self, text):
        super().__init__(text.upper())
        f = ui_font(11, QFont.DemiBold); f.setLetterSpacing(QFont.AbsoluteSpacing, 1.7)
        self.setFont(f)
        self.setStyleSheet(f"color:{MUTED};background:transparent;")


class Card(QFrame):
    def __init__(self, spacing=12, margins=(20, 16, 20, 16)):
        super().__init__()
        self.setObjectName("card")
        self.setStyleSheet(f"QFrame#card{{background:{CARD};border:1px solid {CARD_BORDER};border-radius:16px;}}")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(*margins)
        self.lay.setSpacing(spacing)

    def add(self, w, stretch=0):
        if isinstance(w, QWidget): self.lay.addWidget(w, stretch)
        else: self.lay.addLayout(w, stretch)
        return w


def row(*items, spacing=8, stretch_at=None):
    h = QHBoxLayout(); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(spacing)
    for i, it in enumerate(items):
        if it == "stretch": h.addStretch(1)
        elif isinstance(it, QWidget): h.addWidget(it)
        else: h.addLayout(it)
    return h


class NourButton(QPushButton):
    """Plum button; rose outline when chosen."""
    def __init__(self, text, px=14, pad=(18, 8), radius=8, fill=False):
        super().__init__(text)
        self.px, self.pad, self.radius = px, pad, radius
        self.setCursor(Qt.PointingHandCursor)
        self.setFont(ui_font(px))
        self.setCheckable(False)
        self._on = False
        if fill: self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.restyle()

    def set_on(self, on):
        if on != self._on:
            self._on = on; self.restyle()

    def restyle(self):
        bg, fg, bd = (ON, "#ffffff", ON_BORDER) if self._on else (BUTTON, TEXT2, BUTTON_BORDER)
        self.setStyleSheet(f"QPushButton{{background:{bg};color:{fg};border:1px solid {bd};border-radius:{self.radius}px;"
                           f"padding:{self.pad[1]}px {self.pad[0]}px;}} QPushButton:hover{{background:{'#6b3a58' if self._on else '#3a2f42'};}}"
                           f"QPushButton:disabled{{color:{OFF};}}")


class NourSwitch(QAbstractButton):
    def __init__(self, on=False, name=""):
        super().__init__()
        self.setCheckable(True); self.setChecked(on)
        self.setFixedSize(44, 24)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(name)

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        p.setPen(QPen(QColor(ON_BORDER if on else BUTTON_BORDER), 1))
        p.setBrush(QColor(ON if on else BUTTON))
        p.drawRoundedRect(QRectF(0.5, 0.5, 43, 23), 11.5, 11.5)
        p.setPen(Qt.NoPen); p.setBrush(QColor(PINK if on else OFF))
        p.drawEllipse(QRectF(23 if on else 3, 3, 18, 18))


class NourSlider(QWidget):
    changed = Signal(float)
    released = Signal()

    def __init__(self, lo, hi, value=0.0, step=1.0, name=""):
        super().__init__()
        self.lo, self.hi, self.step, self.value = lo, hi, step, value
        self.setFixedHeight(20)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(name)

    def set_value(self, v):
        if abs(v - self.value) > 1e-9:
            self.value = v; self.update()

    def _set(self, v):
        v = round(v / self.step) * self.step
        v = max(self.lo, min(self.hi, v))
        if v != self.value:
            self.value = v; self.update(); self.changed.emit(v)

    def _from_x(self, x):
        w = self.width() - 16
        self._set(self.lo + max(0, min(1, (x - 8) / max(1, w))) * (self.hi - self.lo))

    def mousePressEvent(self, e): self._from_x(e.position().x())
    def mouseMoveEvent(self, e): self._from_x(e.position().x())
    def mouseReleaseEvent(self, e): self.released.emit()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Right, Qt.Key_Up): self._set(self.value + self.step)
        elif e.key() in (Qt.Key_Left, Qt.Key_Down): self._set(self.value - self.step)
        else: super().keyPressEvent(e)

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        w = self.width() - 16
        f = (self.value - self.lo) / (self.hi - self.lo)
        p.setPen(Qt.NoPen); p.setBrush(QColor(REST)); p.drawRoundedRect(QRectF(8, 8, w, 4), 2, 2)
        p.setBrush(QColor(PINK)); p.setPen(QPen(QColor("#fa316e"), 2))
        p.drawEllipse(QRectF(f * w + 1, 3, 14, 14))


class VSlider(QWidget):
    """Vertical slider for the equaliser; double-click returns it to 0."""
    changed = Signal(float)

    def __init__(self, lo=-12.0, hi=12.0, value=0.0, step=0.5, name=""):
        super().__init__()
        self.lo, self.hi, self.step, self.value = lo, hi, step, value
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(name)

    def set_value(self, v):
        if abs(v - self.value) > 1e-9:
            self.value = v; self.update()

    def _set(self, v):
        v = round(v / self.step) * self.step
        v = max(self.lo, min(self.hi, v))
        if v != self.value:
            self.value = v; self.update(); self.changed.emit(v)

    def _from_y(self, y):
        h = self.height() - 16
        self._set(self.lo + max(0, min(1, 1 - (y - 8) / max(1, h))) * (self.hi - self.lo))

    def mousePressEvent(self, e): self._from_y(e.position().y())
    def mouseMoveEvent(self, e): self._from_y(e.position().y())
    def mouseDoubleClickEvent(self, e): self._set(0.0)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Up: self._set(self.value + self.step)
        elif e.key() == Qt.Key_Down: self._set(self.value - self.step)
        else: super().keyPressEvent(e)

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        h = self.height() - 16
        cx = self.width() / 2
        f = (self.value - self.lo) / (self.hi - self.lo)
        p.setPen(Qt.NoPen); p.setBrush(QColor(REST)); p.drawRoundedRect(QRectF(cx - 2, 8, 4, h), 2, 2)
        p.setBrush(QColor(PINK)); p.setPen(QPen(QColor("#fa316e"), 2))
        y = 8 + (1 - f) * h
        p.drawEllipse(QPointF(cx, y), 7, 7)


def draw_led(p, centre, core, glow, level, clip=None):
    """A small LED: a sharp red light with a soft glow around it. level 0 = off (dark, no glow), 1 = fully on.
    The light itself always stays a crisp tiny dot; only the glow fades in and out."""
    level = max(0.0, min(1.0, level))
    p.save(); p.setPen(Qt.NoPen)
    if level > 0.01:
        if clip is not None:
            p.setClipPath(clip)
        halo = QRadialGradient(centre, glow)
        halo.setColorAt(0.0, QColor(255, 40, 70, int(215 * level))); halo.setColorAt(0.22, QColor(255, 40, 70, int(135 * level)))
        halo.setColorAt(0.5, QColor(255, 40, 70, int(55 * level))); halo.setColorAt(1.0, QColor(255, 40, 70, 0))
        p.setBrush(QBrush(halo)); p.drawEllipse(centre, glow, glow)
        p.setClipping(False)
    off_hi, off_mid, off_lo = QColor("#6a4a55"), QColor("#4a2c36"), QColor("#2a1a20")
    on_hi, on_mid, on_lo = QColor("#ff8a9a"), QColor("#ff2d4a"), QColor("#b3001e")
    mix = lambda a, b: QColor(int(a.red() + (b.red() - a.red()) * level), int(a.green() + (b.green() - a.green()) * level),
                              int(a.blue() + (b.blue() - a.blue()) * level))
    light = QRadialGradient(centre + QPointF(-core * 0.3, -core * 0.3), core * 1.2)
    light.setColorAt(0, mix(off_hi, on_hi)); light.setColorAt(0.45, mix(off_mid, on_mid)); light.setColorAt(1, mix(off_lo, on_lo))
    p.setBrush(QBrush(light)); p.drawEllipse(centre, core, core)
    p.restore()


class LedToggle(QPushButton):
    """A round on/off button whose state is a small LED: lit red with a soft glow when on, dark when off.
    The change fades in about a fifth of a second."""

    def __init__(self, on=False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(on)
        self._level = 1.0 if on else 0.0
        from PySide6.QtCore import QVariantAnimation
        self._fade = QVariantAnimation(self); self._fade.setDuration(180)
        self._fade.valueChanged.connect(self._set_level)
        self.toggled.connect(self._toggled)

    def _set_level(self, v):
        self._level = float(v); self.update()

    def _toggled(self, on):
        self._fade.stop(); self._fade.setStartValue(self._level); self._fade.setEndValue(1.0 if on else 0.0); self._fade.start()

    def paintEvent(self, e):
        super().paintEvent(e)                      # the round button itself (its style sheet)
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        c = r.center(); size = min(r.width(), r.height())
        clip = QPainterPath(); clip.addEllipse(c, size / 2 - 1.5, size / 2 - 1.5)
        draw_led(p, c, max(2.6, size * 0.115), size * 0.42, self._level, clip)
        p.end()


class Knob(QWidget):
    """The backlit volume knob: dark face, brushed silver ring, light from the circle around it."""
    changed = Signal(float, bool)   # value, still dragging

    def __init__(self, size=150):
        super().__init__()
        self.setFixedSize(size, size)
        self.value, self.muted = 0.5, False
        self.glow, self.edge, self.arc = QColor(ROSE), QColor("#fa316e"), QColor(PINK)
        self._drag = None
        self.setCursor(Qt.SizeVerCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Volume")

    def set_state(self, value, muted, glow, edge, arc):
        self.value, self.muted = value, muted
        self.glow, self.edge, self.arc = QColor(glow), QColor(edge), QColor(arc)
        self.update()

    def mousePressEvent(self, e): self._drag = (e.position(), self.value)
    def mouseMoveEvent(self, e):
        if self._drag:
            d = (-(e.position().y() - self._drag[0].y()) + (e.position().x() - self._drag[0].x())) / 250
            self.changed.emit(max(0.0, min(1.0, self._drag[1] + d)), True)
    def mouseReleaseEvent(self, e):
        self._drag = None; self.changed.emit(self.value, False)
    def wheelEvent(self, e):
        self.changed.emit(max(0.0, min(1.0, self.value + (0.02 if e.angleDelta().y() > 0 else -0.02))), False)
    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Up, Qt.Key_Right): self.changed.emit(min(1.0, self.value + 0.02), False)
        elif e.key() in (Qt.Key_Down, Qt.Key_Left): self.changed.emit(max(0.0, self.value - 0.02), False)
        else: super().keyPressEvent(e)

    def _arc(self, p, f, pen):
        f = max(0.001, min(1.0, f))
        r = QRectF(75 - 69, 75 - 69, 138, 138)
        p.setPen(pen); p.setBrush(Qt.NoBrush)
        # Qt angles: 0 = 3 o'clock, counter-clockwise; ours start at 225° (lower left) and run clockwise.
        p.drawArc(r, int(225 * 16), int(-270 * f * 16))

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        s = self.width() / 150
        p.scale(s, s)
        c = QPointF(75, 75)
        p.setOpacity(0.35 * 0.35 if self.muted else 0.35 + 0.65 * self.value)
        g = QRadialGradient(c, 75)
        g.setColorAt(0.70, visuals.with_alpha(self.glow, 0)); g.setColorAt(0.80, visuals.with_alpha(self.glow, 0.95))
        g.setColorAt(0.90, visuals.with_alpha(self.edge, 0.35)); g.setColorAt(1, visuals.with_alpha(self.edge, 0))
        p.setPen(Qt.NoPen); p.setBrush(QBrush(g)); p.drawEllipse(c, 75, 75)
        p.setOpacity(1)
        pen = QPen(QColor(REST), 3); pen.setCapStyle(Qt.RoundCap); self._arc(p, 1, pen)
        if not self.muted and self.value > 0.001:
            p.setOpacity(0.22); pen = QPen(self.glow, 9); pen.setCapStyle(Qt.RoundCap); self._arc(p, self.value, pen)
            p.setOpacity(1); pen = QPen(self.arc, 3); pen.setCapStyle(Qt.RoundCap); self._arc(p, self.value, pen)
        p.setPen(Qt.NoPen); p.setBrush(QColor("#070608")); p.drawEllipse(c, 57, 57)
        ring = QLinearGradient(25, 25, 125, 125)
        for loc, col in ((0, "#f4f4f6"), (0.35, "#bcbcc2"), (0.68, "#626268"), (1, "#d4d4da")):
            ring.setColorAt(loc, QColor(col))
        p.setBrush(Qt.NoBrush); p.setPen(QPen(QBrush(ring), 8)); p.drawEllipse(c, 50, 50)
        p.setPen(QPen(QColor(0, 0, 0, 140), 1)); p.drawEllipse(c, 54.2, 54.2)
        face = QRadialGradient(QPointF(67, 62), 70)
        face.setColorAt(0, QColor("#2f2d33")); face.setColorAt(0.7, QColor("#17161a")); face.setColorAt(1, QColor("#0b0a0c"))
        p.setPen(QPen(QColor(0, 0, 0, 153), 1.5)); p.setBrush(QBrush(face)); p.drawEllipse(c, 46, 46)
        sheen = QPen(QColor(255, 255, 255, 18), 6); sheen.setCapStyle(Qt.RoundCap)
        p.setPen(sheen); p.setBrush(Qt.NoBrush); p.drawArc(QRectF(37, 37, 76, 76), int(155 * 16), int(-85 * 16))
        # The pointer: a small red light on the face, turned to the volume like a real amplifier knob.
        angle = math.radians(225 - 270 * max(0.0, min(1.0, self.value)))
        dot = QPointF(75 + 35 * math.cos(angle), 75 - 35 * math.sin(angle))
        # Two thin red light rings, like a backlit edge: one round the face (15% glow), a softer one round
        # the outside of the silver ring (5% glow). Lit with the LED, dark when muted.
        if not self.muted:
            red = QColor(255, 40, 70)
            for radius, line_alpha, glow_alpha in ((46.0, 175, 38), (54.0, 105, 13)):
                p.setBrush(Qt.NoBrush)
                red.setAlpha(glow_alpha); p.setPen(QPen(red, 4.0)); p.drawEllipse(c, radius, radius)
                red.setAlpha(line_alpha); p.setPen(QPen(red, 0.9)); p.drawEllipse(c, radius, radius)
        # A soft red bloom spills onto the dark face around it, brighter as the volume rises; dark when muted.
        face_clip = QPainterPath(); face_clip.addEllipse(c, 46, 46)
        draw_led(p, dot, 4.2, 22, 0.0 if self.muted else 0.75 + 0.25 * self.value, face_clip)


class LogoMark(QWidget):
    """The Ring of Light logo without its tile."""
    def __init__(self, size=30):
        super().__init__()
        self.setFixedSize(size, size)

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        r = self.width() / 2; k = r / 86
        rays = 28 if self.width() < 40 else 48
        path = QPainterPath()
        for i in range(rays):
            a = i / rays * 2 * math.pi - math.pi / 2
            j = i * 48 / rays
            ln = 12 + 24 * abs(math.sin(j * 0.55)) + 9 * abs(math.sin(j * 1.9 + 0.7))
            path.moveTo(r + 40 * k * math.cos(a), r + 40 * k * math.sin(a))
            path.lineTo(r + (40 + ln) * k * math.cos(a), r + (40 + ln) * k * math.sin(a))
        g = QLinearGradient(0, self.height(), 0, 0)
        g.setColorAt(0, QColor("#ed87b1")); g.setColorAt(0.6, QColor("#f45a8f")); g.setColorAt(1, QColor("#fa316e"))
        pen = QPen(QBrush(g), max(1.2, 4.2 * k * (1.5 if self.width() < 40 else 1))); pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen); p.drawPath(path)
        cr = 36 * k
        core = QRadialGradient(QPointF(r, r), cr)
        core.setColorAt(0, QColor("#ffe1ec")); core.setColorAt(0.45, visuals.with_alpha(QColor("#f45a8f"), 0.85)); core.setColorAt(1, visuals.with_alpha(QColor("#f45a8f"), 0))
        p.setPen(Qt.NoPen); p.setBrush(QBrush(core)); p.drawEllipse(QPointF(r, r), cr, cr)


class SpeakerIcon(QWidget):
    def __init__(self, size=52):
        super().__init__(); self.setFixedSize(size, size)

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(BUTTON_BORDER), 1)); p.setBrush(QColor(BUTTON))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 12, 12)
        s = self.width() / 52; p.scale(s, s)
        p.setPen(QPen(QColor(PINK), 1.5)); p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(8, 16, 36, 9), 4.5, 4.5); p.drawRoundedRect(QRectF(19, 29, 14, 10), 2.5, 2.5)
        p.setPen(Qt.NoPen); p.setBrush(QColor(PINK)); p.drawEllipse(QPointF(15, 20.5), 1, 1); p.drawEllipse(QPointF(37, 20.5), 1, 1)


class Dot(QWidget):
    def __init__(self, color=GREEN, size=8):
        super().__init__(); self.setFixedSize(size, size); self.color = color

    def set_color(self, c):
        if c != self.color: self.color = c; self.update()

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen); p.setBrush(QColor(self.color)); p.drawEllipse(QRectF(0, 0, self.width(), self.height()))


class ColourDot(QAbstractButton):
    def __init__(self, key, size=22):
        super().__init__()
        self.key, self.on = key, False
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(visuals.THEMES.get(key, ("My",))[0] + " colour")

    def set_on(self, on):
        if on != self.on: self.on = on; self.update()

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        c1, _, c3, _ = visuals.theme_colors(self.key)
        g = QLinearGradient(0, 0, self.width(), self.height()); g.setColorAt(0, c1); g.setColorAt(1, c3)
        p.setBrush(QBrush(g)); p.setPen(QPen(QColor("#ffffff" if self.on else BUTTON_BORDER), 2))
        p.drawEllipse(QRectF(1, 1, self.width() - 2, self.height() - 2))


def signed(v, digits=1):
    if abs(v) < 0.05:
        return "0" if digits == 0 else f"{0:.{digits}f}"
    return ("+" if v > 0 else "−") + f"{abs(v):.{digits}f}"


def balance_text(b):
    return "Centre" if b == 0 else (f"Left {int(-b)}" if b < 0 else f"Right {int(b)}")


class PresetPopup(QWidget):
    """Every sound preset in one list, a tick on the one in use (opened by "More ▾")."""

    def __init__(self, model, anchor):
        super().__init__(None, Qt.Popup | Qt.FramelessWindowHint)
        from PySide6.QtWidgets import QScrollArea
        from .settings import PRESETS
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.m = model
        frame = QFrame(self); frame.setObjectName("presetPopup")
        frame.setStyleSheet(f"QFrame#presetPopup{{background:{SHELL};border:1px solid {BORDER};border-radius:12px;}}")
        outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0); outer.addWidget(frame)
        v = QVBoxLayout(frame); v.setContentsMargins(8, 10, 8, 10); v.setSpacing(0)
        head = label("Presets", 13, OFF); head.setContentsMargins(34, 0, 0, 6); v.addWidget(head)
        rows = QWidget(); rows.setStyleSheet("background:transparent;")
        rl = QVBoxLayout(rows); rl.setContentsMargins(0, 0, 0, 0); rl.setSpacing(1)
        for name in PRESETS:
            if name == "Custom":
                line = QFrame(); line.setFixedHeight(1); line.setStyleSheet(f"background:{CARD_BORDER};margin:4px 10px;"); rl.addWidget(line)
            current = model.s.preset == name
            b = QPushButton(("✓" if current else "") + "\t" + ("Custom (your own)" if name == "Custom" else name.replace("&", "&&")))
            b.setCursor(Qt.PointingHandCursor); b.setFont(ui_font(14, QFont.DemiBold if current else QFont.Normal))
            b.setStyleSheet(f"QPushButton{{text-align:left;background:transparent;border:none;border-radius:7px;color:{TEXT};padding:5px 22px 5px 12px;}}"
                            f"QPushButton:hover{{background:{ON};color:white;}}")
            b.clicked.connect(lambda _=False, n=name: (model.pick(n), self.close()))
            rl.addWidget(b)
        screen = (anchor.screen() or QApplication.primaryScreen()).availableGeometry()
        need = rows.sizeHint().height()
        if need > screen.height() - 120:
            area = QScrollArea(); area.setWidget(rows); area.setWidgetResizable(True); area.setFrameShape(QFrame.NoFrame)
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            area.setStyleSheet("QScrollArea{background:transparent;}"
                               "QScrollBar:vertical{background:transparent;width:8px;margin:2px 0;}"
                               f"QScrollBar::handle:vertical{{background:{CARD_BORDER};border-radius:4px;min-height:40px;}}"
                               f"QScrollBar::handle:vertical:hover{{background:{OFF};}}"
                               "QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}"
                               "QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:transparent;}")
            area.viewport().setStyleSheet("background:transparent;")
            area.setFixedHeight(screen.height() - 160); v.addWidget(area)
        else:
            v.addWidget(rows)
        self.adjustSize()
        g = anchor.mapToGlobal(anchor.rect().bottomLeft())
        x = min(max(screen.left() + 8, g.x()), screen.right() - self.width() - 8)
        y = g.y() + 6 if g.y() + 6 + self.height() < screen.bottom() else anchor.mapToGlobal(anchor.rect().topLeft()).y() - self.height() - 6
        self.move(x, max(screen.top() + 8, y))


class PresetMore(NourButton):
    """The "More ▾" button beside the quick presets. It shows the preset's name when one from the
    longer list is in use."""

    def __init__(self, model, px=13, pad=(14, 6), radius=8, fill=False):
        super().__init__("More  ▾", px, pad, radius, fill)
        self.m = model
        self.setToolTip("All presets")
        self.setAccessibleName("All presets")
        self.clicked.connect(lambda: PresetPopup(self.m, self).show())

    def sync(self):
        from .settings import QUICK_PRESETS
        other = self.m.s.preset not in QUICK_PRESETS
        self.setText(f"{self.m.s.preset.replace('&', '&&')}  ▾" if other else "More  ▾")
        self.set_on(other)
