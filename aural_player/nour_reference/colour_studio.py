"""Colour Studio: pick any colour for the sound pictures, with its transparency.

Ready-made colours, a saturation/brightness square, a hue strip, a transparency strip (over a
checkerboard, so you see what shows through), a hex field and your recent colours, with a live
preview of the bars in the colour you are building."""
import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QConicalGradient, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QDialog, QFrame, QGridLayout, QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout,
                               QWidget, QAbstractButton)

from . import settings as S
from .widgets import (BORDER, BUTTON_BORDER, CARD, CARD_BORDER, MUTED, PINK, SHELL, TEXT, TEXT2, Eyebrow,
                      NourButton, label, title, ui_font)


def checker(p, rect, size=6):
    p.save(); p.setClipRect(rect, Qt.IntersectClip)
    p.fillRect(rect, QColor("#d9d4de"))
    y = int(rect.top())
    while y < rect.bottom():
        x = int(rect.left()) + ((y - int(rect.top())) // size % 2) * size
        while x < rect.right():
            p.fillRect(QRectF(x, y, size, size), QColor("#a9a2b0")); x += size * 2
        y += size
    p.restore()


class _Picker(QWidget):
    moved = Signal()

    def __init__(self, studio):
        super().__init__(); self.st = studio; self.setCursor(Qt.CrossCursor)

    def mousePressEvent(self, e): self.pick(e.position()); self.moved.emit()
    def mouseMoveEvent(self, e): self.pick(e.position()); self.moved.emit()


class SVSquare(_Picker):
    def pick(self, pos):
        self.st.s = max(0.0, min(1.0, pos.x() / self.width()))
        self.st.v = max(0.0, min(1.0, 1 - pos.y() / self.height()))

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()); path = QPainterPath(); path.addRoundedRect(r, 10, 10); p.setClipPath(path)
        p.fillRect(r, QColor.fromHsvF(self.st.h / 360, 1, 1))
        g = QLinearGradient(0, 0, r.width(), 0); g.setColorAt(0, QColor(255, 255, 255)); g.setColorAt(1, QColor(255, 255, 255, 0))
        p.fillRect(r, QBrush(g))
        g = QLinearGradient(0, 0, 0, r.height()); g.setColorAt(0, QColor(0, 0, 0, 0)); g.setColorAt(1, QColor(0, 0, 0))
        p.fillRect(r, QBrush(g))
        c = QPointF(self.st.s * r.width(), (1 - self.st.v) * r.height())
        p.setClipping(False)
        p.setPen(QPen(QColor(0, 0, 0, 120), 3)); p.setBrush(Qt.NoBrush); p.drawEllipse(c, 8, 8)
        p.setPen(QPen(QColor("white"), 2)); p.drawEllipse(c, 8, 8)


class HueStrip(_Picker):
    def pick(self, pos):
        self.st.h = max(0.0, min(359.9, pos.y() / self.height() * 360))

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()); g = QLinearGradient(0, 0, 0, r.height())
        for i in range(7):
            g.setColorAt(i / 6, QColor.fromHsvF((i / 6) % 1.0, 1, 1))
        p.setPen(Qt.NoPen); p.setBrush(QBrush(g)); p.drawRoundedRect(r, 8, 8)
        y = self.st.h / 360 * r.height()
        p.setPen(QPen(QColor("white"), 2)); p.setBrush(Qt.NoBrush); p.drawRoundedRect(QRectF(1, y - 4, r.width() - 2, 8), 3, 3)


class AlphaStrip(_Picker):
    def pick(self, pos):
        self.st.a = max(0.0, min(1.0, 1 - pos.y() / self.height()))

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()); path = QPainterPath(); path.addRoundedRect(r, 8, 8); p.setClipPath(path)
        checker(p, r, 5)
        base = QColor.fromHsvF(self.st.h / 360, self.st.s, self.st.v)
        g = QLinearGradient(0, 0, 0, r.height()); g.setColorAt(0, base); c0 = QColor(base); c0.setAlpha(0); g.setColorAt(1, c0)
        p.fillRect(r, QBrush(g)); p.setClipping(False)
        y = (1 - self.st.a) * r.height()
        p.setPen(QPen(QColor("white"), 2)); p.setBrush(Qt.NoBrush); p.drawRoundedRect(QRectF(1, y - 4, r.width() - 2, 8), 3, 3)


class Preview(QWidget):
    """Bars in the colour being built, over the dark card and over a checkerboard strip."""
    def __init__(self, studio):
        super().__init__(); self.st = studio

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        path = QPainterPath(); path.addRoundedRect(r, 10, 10); p.setClipPath(path)
        p.fillRect(r, QColor("#1d1a26"))
        checker(p, QRectF(r.left(), r.bottom() - 26, r.width(), 26), 6)
        S.set_custom(self.st.hex()); _, c1, c2, c3, cap = S.THEMES["custom"]
        g = QLinearGradient(0, r.height(), 0, 0); g.setColorAt(0, QColor(c1)); g.setColorAt(0.6, QColor(c2)); g.setColorAt(1, QColor(c3))
        n, gap = 24, 3; bw = (r.width() - 16 - gap * (n - 1)) / n
        for i in range(n):
            h = (0.35 + 0.55 * abs(math.sin(i * 0.55 + 0.4)) * (1 - i / n * 0.4)) * (r.height() - 16)
            x = 8 + i * (bw + gap)
            p.setPen(Qt.NoPen); p.setBrush(QBrush(g)); p.drawRoundedRect(QRectF(x, r.height() - 6 - h, bw, h), 1.5, 1.5)
            p.setBrush(QColor(cap)); p.drawRect(QRectF(x, r.height() - 6 - h - 5, bw, 2))


class Swatch(QAbstractButton):
    def __init__(self, colour, name, size=26):
        super().__init__(); self.colour, self.on = QColor(colour), False
        self.setFixedSize(size, size); self.setCursor(Qt.PointingHandCursor); self.setToolTip(name); self.setAccessibleName(name)

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 1, self.width() - 2, self.height() - 2)
        path = QPainterPath(); path.addEllipse(r); p.setClipPath(path); checker(p, r, 4); p.setClipping(False)
        p.setBrush(self.colour); p.setPen(QPen(QColor("#ffffff" if self.on else BUTTON_BORDER), 2)); p.drawEllipse(r)


class ColourStudio(QDialog):
    """Returns `self.result_hex` (#AARRGGBB) when accepted."""

    def __init__(self, parent, start_hex, recent):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        self.h, self.s, self.v, self.a = S._hex_hsva(start_hex)
        self.result_hex = None
        self._drag = None
        shell = QFrame(self); shell.setObjectName("studio")
        shell.setStyleSheet(f"QFrame#studio{{background:{SHELL};border:1px solid {BORDER};border-radius:18px;}}")
        outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0); outer.addWidget(shell)
        v = QVBoxLayout(shell); v.setContentsMargins(24, 20, 24, 22); v.setSpacing(14)

        head = QHBoxLayout()
        words = QVBoxLayout(); words.setSpacing(2)
        words.addWidget(Eyebrow("Sound pictures colour")); words.addWidget(title("Colour Studio", 28))
        head.addLayout(words); head.addStretch(1)
        close = QPushButton("✕"); close.setCursor(Qt.PointingHandCursor); close.setFont(ui_font(14)); close.setAccessibleName("Close")
        close.setStyleSheet("QPushButton{background:transparent;border:none;color:#c8bacf;padding:4px 10px;border-radius:6px;}QPushButton:hover{background:#c5285b;color:white;}")
        close.clicked.connect(self.reject); head.addWidget(close, 0, Qt.AlignTop)
        v.addLayout(head)

        v.addWidget(Eyebrow("Ready-made"))
        grid = QGridLayout(); grid.setSpacing(10)
        for i, (key, (name, c1, c2, c3, cap)) in enumerate([(k, t) for k, t in S.THEMES.items() if k != "custom"]):
            sw = Swatch(c2, name, 28); sw.clicked.connect(lambda _=False, c=c2: self.set_hex(QColor(c).name(QColor.HexArgb)[:1] + "%02x" % round(self.a * 255) + QColor(c).name()[1:]))
            grid.addWidget(sw, i // 12, i % 12)
        v.addLayout(grid)

        body = QHBoxLayout(); body.setSpacing(14)
        self.square = SVSquare(self); self.square.setFixedSize(240, 200)
        self.hue = HueStrip(self); self.hue.setFixedSize(20, 200)
        self.alpha = AlphaStrip(self); self.alpha.setFixedSize(20, 200)
        for w in (self.square, self.hue, self.alpha):
            w.moved.connect(self.refresh); body.addWidget(w)
        side = QVBoxLayout(); side.setSpacing(10)
        self.preview = Preview(self); self.preview.setFixedSize(230, 120); side.addWidget(self.preview)
        self.hex_edit = QLineEdit(); self.hex_edit.setFont(ui_font(14)); self.hex_edit.setAccessibleName("Colour code")
        self.hex_edit.setStyleSheet(f"QLineEdit{{background:{CARD};color:{TEXT};border:1px solid {BUTTON_BORDER};border-radius:8px;padding:7px 10px;}}")
        self.hex_edit.editingFinished.connect(self._typed)
        side.addWidget(self.hex_edit)
        self.alpha_text = label("", 13, TEXT2); side.addWidget(self.alpha_text)
        side.addStretch(1)
        body.addLayout(side)
        v.addLayout(body)

        self.recent_title = Eyebrow("Your colours"); v.addWidget(self.recent_title)
        rec = QHBoxLayout(); rec.setSpacing(10)
        for c in recent[:8]:
            sw = Swatch(QColor(c), "Recent colour", 26); sw.clicked.connect(lambda _=False, x=c: self.set_hex(x)); rec.addWidget(sw)
        rec.addStretch(1); v.addLayout(rec)
        self.recent_title.setVisible(bool(recent))

        buttons = QHBoxLayout(); buttons.addStretch(1)
        cancel = NourButton("Cancel", 14, (18, 8)); cancel.clicked.connect(self.reject)
        use = NourButton("Use colour", 14, (18, 8)); use.set_on(True); use.clicked.connect(self._use)
        buttons.addWidget(cancel); buttons.addWidget(use); v.addLayout(buttons)
        self.refresh()

    # colour state
    def hex(self):
        return S._hsv_hex(self.h, self.s, self.v, self.a)

    def set_hex(self, hexa):
        self.h, self.s, self.v, self.a = S._hex_hsva(hexa)
        self.refresh()

    def _typed(self):
        t = self.hex_edit.text().strip().lstrip("#")
        if len(t) in (6, 8) and all(ch in "0123456789abcdefABCDEF" for ch in t):
            # Typed as RRGGBB or RRGGBBAA (the usual web order); stored as AARRGGBB.
            self.set_hex("#" + (t[6:8] if len(t) == 8 else "%02x" % round(self.a * 255)) + t[:6])
        else:
            self.refresh()

    def refresh(self):
        c = QColor(self.hex())
        self.hex_edit.setText(f"#{c.red():02X}{c.green():02X}{c.blue():02X}{c.alpha():02X}")
        self.alpha_text.setText(f"Opacity {round(self.a * 100)} %  ·  {round((1 - self.a) * 100)} % see-through")
        for w in (self.square, self.hue, self.alpha, self.preview):
            w.update()

    def _use(self):
        self.result_hex = self.hex(); self.accept()

    # move the frameless dialog by its top
    def mousePressEvent(self, e):
        if e.position().y() < 70 and self.windowHandle():
            self.windowHandle().startSystemMove()
