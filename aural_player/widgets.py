"""Custom Nour Multimedia + Mood Board QPainter controllers:
- LedToggle (Keep on top hardware red LED)
- VolumeKnob (10-layer brushed silver + red backlit rings + red LED dome + amber arc)
- PlaybackVolumeCard (Playback volume + Mute + Knob + 57%)
- PlayPauseRingButton (Circular Play/Pause with glowing radial amber progress arc)
- WaveModePopup & TransportBar (selectable visualizer and audio-reactive playback glow)
- PlaylistTimelineCard & MiniTimelineStrip (Proportional filmstrip + 9:59 / 23:51 + white playhead + file drop)
"""
from __future__ import annotations

import math
import time
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPoint, QPointF, QRect, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
    QTransform,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .engine import PlaybackEngine
from .media_meta import ArtworkCache, MEDIA_EXTS, PLAYLIST_EXTS, Playlist
from .theme import (
    AMBER,
    AMBER_BRIGHT,
    AMBER_DEEP,
    BTN_BG,
    BTN_BORDER,
    BTN_HOVER,
    CARD_BG,
    CARD_BG_ALT,
    CARD_BORDER,
    NOW_PLAYING_WAVE_MODES,
    ON_BG,
    ON_BORDER,
    REST_TRACK,
    ROSE,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    UNDERLINE_LEFT,
    UNDERLINE_RIGHT,
    format_duration,
    tabular_font,
    ui_font,
    with_alpha,
)
from .nour_reference.widgets import Knob as NourKnob, draw_led
from .visuals import draw_amber_wave, draw_nour_visualizer


# ---------------------------------------------------------------------------
# Signature Gradient Section Underline
# ---------------------------------------------------------------------------
class AccentUnderline(QWidget):
    def __init__(self, width: int = 72, height: int = 4, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(width, height)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        g = QLinearGradient(0, 0, self.width(), 0)
        g.setColorAt(0.0, QColor(UNDERLINE_LEFT))
        g.setColorAt(1.0, QColor(UNDERLINE_RIGHT))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        r = self.height() / 2.0
        p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), r, r)


# ---------------------------------------------------------------------------
# Styled Nour Pill Button
# ---------------------------------------------------------------------------
class PillButton(QPushButton):
    def __init__(
        self,
        text: str,
        px: int = 13,
        pad: tuple[int, int] = (16, 6),
        radius: int = 10,
        active: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(text, parent)
        self._px = px
        self._pad = pad
        self._radius = radius
        self._active = active
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(ui_font(px, QFont.Weight.Medium))
        self._restyle()

    def set_active(self, active: bool) -> None:
        if self._active != bool(active):
            self._active = bool(active)
            self._restyle()

    def _restyle(self) -> None:
        if self._active:
            bg = (
                f"qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {ON_BG},stop:1 #7a2043)"
            )
            fg = "#ffffff"
            bd = ON_BORDER
            hv = "#b43363"
        else:
            bg = BTN_BG
            fg = TEXT_SECONDARY
            bd = BTN_BORDER
            hv = BTN_HOVER
        self.setStyleSheet(
            f"QPushButton{{background:{bg};color:{fg};border:1px solid {bd};"
            f"border-radius:{self._radius}px;padding:{self._pad[1]}px {self._pad[0]}px;}}"
            f"QPushButton:hover{{background:{hv};color:#ffffff;}}"
        )


# ---------------------------------------------------------------------------
# Nour Hardware Red LED Helper & Keep-on-Top Toggle
# ---------------------------------------------------------------------------
class LedPinToggle(QPushButton):
    """Mini Mode 'Keep on top' circular LED toggle: glowing red LED when On, hollow pink circle when Off."""
    def __init__(self, checked: bool = True, size: int = 26, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._level = 1.0 if checked else 0.0
        self._fade = QVariantAnimation(self)
        self._fade.setDuration(180)
        self._fade.valueChanged.connect(self._set_level)
        self.toggled.connect(self._on_toggled)
        self._sync_tip(checked)

    def _set_level(self, v) -> None:
        self._level = float(v)
        self.update()

    def _on_toggled(self, on: bool) -> None:
        self._sync_tip(on)
        self._fade.stop()
        self._fade.setStartValue(self._level)
        self._fade.setEndValue(1.0 if on else 0.0)
        self._fade.start()

    def _sync_tip(self, on: bool) -> None:
        self.setToolTip("Keep on top · On (click to unpin)" if on else "Keep on top · Off (click to pin above windows)")

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        c = r.center()
        rad = min(r.width(), r.height()) / 2.0

        border_col = QColor("#f58ab5") if self._level > 0.5 else QColor("#b8668b")
        fill_col = QColor(68, 28, 48, int(90 + 95 * self._level))
        p.setPen(QPen(border_col, 1.4))
        p.setBrush(fill_col)
        p.drawEllipse(c, rad, rad)

        if self._level > 0.02:
            clip = QPainterPath()
            clip.addEllipse(c, rad - 1.0, rad - 1.0)
            draw_led(p, c, max(3.2, rad * 0.34), rad * 0.92, self._level, clip)


# ---------------------------------------------------------------------------
# 10-Layer Backlit Rotary Volume Knob (Nour Multimedia Knob + Amber Halo)
# ---------------------------------------------------------------------------
class VolumeKnob(NourKnob):
    """Nour's backlit knob with Aural's amber palette and middle-click mute."""

    muteToggled = Signal()

    def __init__(self, size: int = 152) -> None:
        super().__init__(size)
        self.setAccessibleName("Playback volume")
        self.set_state(0.57, False)

    def set_state(self, value: float, muted: bool) -> None:
        super().set_state(value, muted, AMBER_DEEP, "#f19743", AMBER_BRIGHT)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            self.muteToggled.emit()
        elif event.button() == Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._drag is not None:
            super().mouseReleaseEvent(event)


class PlaybackVolumeCard(QFrame):
    def __init__(self, engine: PlaybackEngine, compact_height: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self._compact_height = compact_height
        self._ui_scale = 1.0
        self.setObjectName("volCard")
        self.setFixedWidth(372)
        self.setFixedHeight(222 if compact_height else 234)
        self.setStyleSheet(
            f"QFrame#volCard{{background:{CARD_BG_ALT};border:1px solid {CARD_BORDER};border-radius:16px;}}"
        )

        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(20, 14, 20, 14)
        self._lay.setSpacing(2 if compact_height else 6)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        self.title_lbl = QLabel("Playback volume")
        self.title_lbl.setFont(ui_font(15, QFont.Weight.Medium))
        self.title_lbl.setStyleSheet(f"color:{TEXT_PRIMARY};background:transparent;")
        top.addWidget(self.title_lbl)
        top.addStretch(1)

        self.output_btn: PillButton | None = None
        if not engine.supports_live_eq:
            self.output_btn = PillButton("Output", px=12, pad=(10, 4), radius=12)
            self.output_btn.clicked.connect(self._show_audio_outputs)
            engine.outputChanged.connect(self._sync_audio_output)
            top.addWidget(self.output_btn)
            self._sync_audio_output()

        self.mute_btn = PillButton("Mute", px=13, pad=(16, 4), radius=12)
        self.mute_btn.clicked.connect(engine.toggle_mute)
        top.addWidget(self.mute_btn)
        self._lay.addLayout(top)

        self._body = QHBoxLayout()
        self._body.setContentsMargins(4, 0, 4, 0)
        self._body.setSpacing(14)

        self._base_knob_sz = 148 if compact_height else 156
        self.knob = VolumeKnob(size=self._base_knob_sz)
        self.knob.changed.connect(lambda v, _d: engine.set_volume(v))
        self.knob.muteToggled.connect(engine.toggle_mute)
        self._body.addWidget(self.knob, 0, Qt.AlignmentFlag.AlignVCenter)
        self._body.addStretch(1)

        pct_row = QHBoxLayout()
        pct_row.setSpacing(2)
        self.num_lbl = QLabel("57")
        self.num_lbl.setFont(_volume_number_font())
        self.num_lbl.setStyleSheet(f"color:{TEXT_PRIMARY};background:transparent;")
        self.unit_lbl = QLabel("%")
        self.unit_lbl.setFont(ui_font(30, QFont.Weight.Light))
        self.unit_lbl.setStyleSheet(f"color:{TEXT_SECONDARY};background:transparent;padding-top:10px;")
        pct_row.addWidget(self.num_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        pct_row.addWidget(self.unit_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        self._body.addLayout(pct_row)
        self._lay.addLayout(self._body, 1)

        engine.volumeChanged.connect(self._sync)
        self._sync(engine.volume, engine.muted)

    def set_ui_scale(self, scale: float) -> None:
        s = max(0.45, min(2.4, float(scale)))
        self._ui_scale = s
        base_h = 222 if self._compact_height else 234
        self.setFixedWidth(max(190, round(372 * s)))
        self.setFixedHeight(max(115, round(base_h * s)))
        m_h = max(8, round(20 * s))
        m_v = max(6, round(14 * s))
        self._lay.setContentsMargins(m_h, m_v, m_h, m_v)
        self._lay.setSpacing(max(1, round((2 if self._compact_height else 6) * s)))
        self._body.setSpacing(max(6, round(14 * s)))
        self.title_lbl.setFont(ui_font(max(9, round(15 * s)), QFont.Weight.Medium))
        knob_sz = max(64, round(self._base_knob_sz * s))
        self.knob.setFixedSize(knob_sz, knob_sz)
        self.num_lbl.setFont(_volume_number_font(s))
        self.unit_lbl.setFont(ui_font(max(13, round(30 * s)), QFont.Weight.Light))
        self.unit_lbl.setStyleSheet(
            f"color:{TEXT_SECONDARY};background:transparent;padding-top:{max(3, round(10 * s))}px;"
        )
        self.mute_btn.setFont(ui_font(max(9, round(13 * s)), QFont.Weight.Medium))
        if self.output_btn is not None:
            self.output_btn.setFont(ui_font(max(8, round(12 * s)), QFont.Weight.Medium))

    def _show_audio_outputs(self) -> None:
        menu = QMenu(self)
        outputs = self.engine.available_audio_outputs()
        default = menu.addAction("Windows default")
        default.setCheckable(True)
        default.setChecked(not self.engine.output_id)
        default.triggered.connect(lambda: self.engine.select_audio_output(""))
        for output_id, name in outputs:
            action = menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(self.engine.output_id == output_id)
            action.triggered.connect(lambda _checked=False, key=output_id: self.engine.select_audio_output(key))
        if not outputs:
            menu.addAction("No playback device detected").setEnabled(False)
        menu.exec(self.output_btn.mapToGlobal(self.output_btn.rect().bottomLeft()))

    def _sync_audio_output(self) -> None:
        name = self.engine.audio.device().description()
        self.output_btn.setToolTip(name or "No Windows playback device detected")

    def _sync(self, vol: float, muted: bool) -> None:
        self.knob.set_state(vol, muted)
        pct = int(round(vol * 100))
        self.num_lbl.setText("0" if muted else str(pct))
        self.num_lbl.setStyleSheet(
            f"color:{TEXT_MUTED if muted else TEXT_PRIMARY};background:transparent;"
        )
        self.mute_btn.set_active(muted)


# ---------------------------------------------------------------------------
# Circular Play / Pause Ring Button with Radial Amber Track-Progress Halo
# ---------------------------------------------------------------------------
class PlayPauseRingButton(QAbstractButton):
    audioGlowChanged = Signal()

    def __init__(
        self, diameter: int = 74, full_ring_mode: bool = False,
        parent: QWidget | None = None, *, audio_engine: PlaybackEngine | None = None,
    ) -> None:
        super().__init__(parent)
        if audio_engine is not None:
            self.setFixedSize(diameter + 28, diameter + 28)
        else:
            self.setFixedSize(diameter + 24, diameter + 18)
        self._diam = diameter
        self._full_ring = full_ring_mode
        self._playing = True
        self._glow = 0.0
        self._progress = 0.40  # 2:14 / 5:36 default
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Play / Pause (Space)")

        self._audio_engine = audio_engine
        self._halo_phase = 0.0
        self._halo_time = time.monotonic()
        if audio_engine is not None:
            self._glow = 0.60 if audio_engine.demo_visuals else 0.0
            timer = QTimer(self)
            timer.setTimerType(Qt.TimerType.PreciseTimer)
            timer.timeout.connect(self._animate_button_halo)
            timer.start(16)

    def _animate_button_halo(self) -> None:
        now = time.monotonic()
        elapsed = now - self._halo_time
        self._halo_time = now
        if not self.isVisible() or self._audio_engine.demo_visuals:
            return
        target = self._audio_engine.audio_energy(now)
        tau = 0.045 if target > self._glow else 0.22
        level = target + (self._glow - target) * math.exp(-elapsed / tau)
        if level < 0.002 and target == 0:
            level = 0.0
        if level != self._glow or level > 0:
            self._halo_phase = (self._halo_phase + min(elapsed, 0.05) * (2.0 + level)) % math.tau
            self.set_audio_glow(level)

    def paint_surrounding_halo(self, painter: QPainter, center: QPointF) -> None:
        if self._glow <= 0.002:
            return
        radius = self._diam / 2.0
        fade_radius = 2.0 * radius + 17.0 * self._glow
        fade = QRadialGradient(center, fade_radius)
        for stop, alpha in ((0.0, 0), (radius / fade_radius, 0), (0.57, 118), (0.74, 44), (1.0, 0)):
            fade.setColorAt(stop, QColor(255, 147, 73, round(alpha * self._glow)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(fade))
        painter.drawEllipse(center, fade_radius, fade_radius)
        halo = QPainterPath()
        for step in range(64):
            theta = math.tau * step / 64
            ripple = 0.5 + 0.5 * math.sin(theta * 5 - self._halo_phase * 2)
            distance = radius * 1.34 + self._glow * (5.4 + 9.6 * ripple)
            point = center + QPointF(distance * math.cos(theta), distance * math.sin(theta))
            if step == 0:
                halo.moveTo(point)
            else:
                halo.lineTo(point)
        halo.closeSubpath()
        for width, opacity in ((17.0, 24), (10.0, 43), (4.0, 65)):
            color = QColor(255, 147, 73, round(opacity * self._glow))
            painter.strokePath(halo, QPen(color, width))

    def set_diameter(self, diameter: int) -> None:
        diam = max(32, int(diameter))
        self._diam = diam
        if self._audio_engine is not None:
            pad = max(12, round(28 * diam / 84.0))
            self.setFixedSize(diam + pad, diam + pad)
        else:
            pad_w = max(10, round(24 * diam / 100.0))
            pad_h = max(8, round(18 * diam / 100.0))
            self.setFixedSize(diam + pad_w, diam + pad_h)
        self.update()

    def set_playing(self, playing: bool) -> None:
        if self._playing != bool(playing):
            self._playing = bool(playing)
            self.update()

    def set_progress(self, frac: float) -> None:
        f = max(0.0, min(1.0, float(frac)))
        if abs(f - self._progress) > 0.002:
            self._progress = f
            self.update()

    def set_audio_glow(self, energy: float) -> None:
        self._glow = energy
        self.update()
        self.audioGlowChanged.emit()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QPointF(self.width() / 2.0, self.height() / 2.0)
        rad = self._diam / 2.0

        # Outer ambient warm bloom
        bloom = QRadialGradient(c, rad * 1.28)
        bloom.setColorAt(0.55, QColor(255, 136, 52, 0))
        bloom.setColorAt(0.78, QColor(255, 136, 52, round((85 if self.underMouse() else 62) + 125 * self._glow)))
        bloom.setColorAt(1.00, QColor(244, 70, 118, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(bloom))
        p.drawEllipse(c, rad * 1.28, rad * 1.28)

        # Dark concave circular face
        face = QRadialGradient(c + QPointF(-rad * 0.2, -rad * 0.2), rad * 1.25)
        face.setColorAt(0.0, QColor("#361d32" if self.underMouse() else "#2d182a"))
        face.setColorAt(0.75, QColor("#1f101e"))
        face.setColorAt(1.0, QColor("#160b16"))
        p.setBrush(QBrush(face))
        p.setPen(QPen(QColor(250, 95, 128, round(95 + 100 * self._glow)), 1.4))
        p.drawEllipse(c, rad, rad)

        # Glowing amber progress arc around circumference
        arc_rect = QRectF(c.x() - rad - 1.0, c.y() - rad - 1.0, (rad + 1.0) * 2.0, (rad + 1.0) * 2.0)
        sweep_frac = 1.0 if self._full_ring else max(0.08, self._progress)
        start_deg = 90.0

        glow_pen = QPen(QColor(255, 140, 48, round(95 + 105 * self._glow)), 6.5 + 3.5 * self._glow)
        glow_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(glow_pen)
        p.drawArc(arc_rect, int(start_deg * 16), int(-360.0 * sweep_frac * 16))

        ring_grad = QLinearGradient(arc_rect.topLeft(), arc_rect.bottomRight())
        ring_grad.setColorAt(0.0, QColor("#ffe082"))
        ring_grad.setColorAt(0.55, QColor("#ff9d3b"))
        ring_grad.setColorAt(1.0, QColor("#ff5277"))
        core_pen = QPen(QBrush(ring_grad), 2.7 + 1.0 * self._glow)
        core_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(core_pen)
        p.drawArc(arc_rect, int(start_deg * 16), int(-360.0 * sweep_frac * 16))

        # Crisp white Pause '||' or Play '▶' icon
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#f7edf6"))
        if self._playing:
            bar_w = max(3.6, rad * 0.145)
            bar_h = max(14.0, rad * 0.56)
            gap = max(5.0, rad * 0.20)
            p.drawRoundedRect(
                QRectF(c.x() - gap / 2.0 - bar_w, c.y() - bar_h / 2.0, bar_w, bar_h),
                bar_w / 2.0,
                bar_w / 2.0,
            )
            p.drawRoundedRect(
                QRectF(c.x() + gap / 2.0, c.y() - bar_h / 2.0, bar_w, bar_h),
                bar_w / 2.0,
                bar_w / 2.0,
            )
        else:
            tri_r = rad * 0.36
            poly = QPolygonF(
                [
                    QPointF(c.x() - tri_r * 0.62, c.y() - tri_r * 0.85),
                    QPointF(c.x() + tri_r * 0.95, c.y()),
                    QPointF(c.x() - tri_r * 0.62, c.y() + tri_r * 0.85),
                ]
            )
            p.drawPolygon(poly)


class TrackWingButton(QAbstractButton):
    """Curved wing Previous / Next track button hugging the central Play/Pause ring."""

    BASE_W = 64.0
    BASE_H = 82.0

    def __init__(self, direction: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.direction = -1 if direction < 0 else 1
        self._glow = 0.0
        self._ui_scale = 1.0
        self.setFixedSize(int(self.BASE_W), int(self.BASE_H))
        name = "Previous track" if self.direction < 0 else "Next track"
        self.setToolTip(name)
        self.setAccessibleName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_ui_scale(self, scale: float) -> None:
        s = max(0.25, min(2.4, float(scale)))
        self._ui_scale = s
        self.setFixedSize(max(16, round(self.BASE_W * s)), max(20, round(self.BASE_H * s)))
        self.update()

    def set_audio_glow(self, energy: float) -> None:
        if abs(energy - self._glow) > 0.002:
            self._glow = energy
            self.update()

    def _base_wing_path(self) -> QPainterPath:
        ox, oy = -42.0, self.BASE_H / 2.0
        r_in = 58.0
        arc_rect = QRectF(ox - r_in, oy - r_in, r_in * 2.0, r_in * 2.0)
        theta = math.radians(33.0)
        x_h = ox + r_in * math.cos(theta)
        y_t = oy - r_in * math.sin(theta)

        path = QPainterPath()
        path.arcMoveTo(arc_rect, 33.0)
        path.arcTo(arc_rect, 33.0, -66.0)
        path.quadTo(QPointF(26.5, oy + 11.0), QPointF(52.5, oy + 1.8))
        path.quadTo(QPointF(55.6, oy), QPointF(52.5, oy - 1.8))
        path.quadTo(QPointF(26.5, oy - 11.0), QPointF(x_h, y_t))
        path.closeSubpath()
        return path

    def _wing_path(self) -> QPainterPath:
        path = self._base_wing_path()
        tr = QTransform()
        sx = self.width() / self.BASE_W
        sy = self.height() / self.BASE_H
        if self.direction < 0:
            tr.translate(float(self.width()), 0.0)
            tr.scale(-sx, sy)
        else:
            tr.scale(sx, sy)
        return tr.map(path)

    def hitButton(self, pos: QPoint) -> bool:
        return self._wing_path().contains(QPointF(pos))

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.36)

        sx = self.width() / self.BASE_W
        sy = self.height() / self.BASE_H
        if self.direction < 0:
            p.translate(float(self.width()), 0.0)
            p.scale(-sx, sy)
        else:
            p.scale(sx, sy)

        path = self._base_wing_path()
        hovered = self.underMouse() and self.isEnabled()
        pressed = self.isDown() and self.isEnabled()
        cy = self.BASE_H / 2.0

        # Soft warm ambient bloom around the wing
        bloom_alpha = round((92 if hovered else 46) + 72 * self._glow)
        if pressed:
            bloom_alpha = min(220, bloom_alpha + 40)
        bloom = QRadialGradient(QPointF(28.0, cy), 34.0)
        bloom.setColorAt(0.0, QColor(255, 140, 52, bloom_alpha))
        bloom.setColorAt(0.65, QColor(244, 70, 118, round(bloom_alpha * 0.42)))
        bloom.setColorAt(1.0, QColor(244, 70, 118, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(bloom))
        p.drawEllipse(QPointF(28.0, cy), 34.0, 34.0)

        # Dark concave plum-to-obsidian face matching PlayPauseRingButton
        face = QLinearGradient(QPointF(10.0, cy - 26.0), QPointF(54.0, cy + 26.0))
        if pressed:
            face.setColorAt(0.0, QColor("#49253f"))
            face.setColorAt(0.7, QColor("#2a1527"))
            face.setColorAt(1.0, QColor("#1b0d1b"))
        elif hovered:
            face.setColorAt(0.0, QColor("#3e2038"))
            face.setColorAt(0.7, QColor("#241222"))
            face.setColorAt(1.0, QColor("#180c18"))
        else:
            face.setColorAt(0.0, QColor("#2f192c"))
            face.setColorAt(0.72, QColor("#1f101e"))
            face.setColorAt(1.0, QColor("#160b16"))
        p.setBrush(QBrush(face))

        # Outer subtle amber-rose glow stroke
        if hovered or pressed or self._glow > 0.05:
            glow_pen = QPen(
                QColor(255, 148, 60, round((110 if hovered or pressed else 48) + 65 * self._glow)),
                4.0,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
            p.setPen(glow_pen)
            p.drawPath(path)

        # Crisp luminous rim
        rim = QLinearGradient(QPointF(8.0, cy - 30.0), QPointF(54.0, cy + 30.0))
        rim_alpha = min(255, round((235 if hovered or pressed else 155) + 75 * self._glow))
        rim.setColorAt(0.0, QColor(255, 206, 120, rim_alpha))
        rim.setColorAt(0.55, QColor(255, 152, 64, rim_alpha))
        rim.setColorAt(1.0, QColor(250, 95, 128, rim_alpha))
        rim_pen = QPen(
            QBrush(rim),
            1.65 if hovered or pressed else 1.35,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        p.setPen(rim_pen)
        p.drawPath(path)


# ---------------------------------------------------------------------------
# Floating 4-Tile Visualizer Mode Picker (Stars | Bars | Ring | Amber Wave)
# ---------------------------------------------------------------------------
class _WaveModeTile(QPushButton):
    def __init__(self, key: str, title: str, active: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = key
        self.title = title
        self.active = active
        self.setFixedSize(88, 68)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        if self.active:
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0.0, QColor("#5d233d"))
            g.setColorAt(1.0, QColor("#38182a"))
            p.setBrush(QBrush(g))
            p.setPen(QPen(QColor("#ff6b8b"), 1.5))
            p.drawRoundedRect(r, 11, 11)
        elif self.underMouse():
            p.setBrush(QColor("#391e34"))
            p.setPen(QPen(QColor(BTN_BORDER), 1.0))
            p.drawRoundedRect(r, 11, 11)

        cx = r.center().x()
        iy = r.top() + 24.0
        icon_col = QColor("#ffb258") if self.key == "amber_wave" and self.active else QColor(TEXT_PRIMARY)

        if self.key == "stars":
            p.setPen(QPen(icon_col, 1.6))
            for ox, oy, rad in [(0, 0, 7.0), (-9, -6, 3.2), (9, 5, 2.8)]:
                p.drawLine(QPointF(cx + ox - rad, iy + oy), QPointF(cx + ox + rad, iy + oy))
                p.drawLine(QPointF(cx + ox, iy + oy - rad), QPointF(cx + ox, iy + oy + rad))
        elif self.key == "bars":
            p.setPen(QPen(icon_col, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for idx, bh in enumerate((8, 15, 11, 18, 9)):
                bx = cx - 10 + idx * 5
                p.drawLine(QPointF(bx, iy + 9), QPointF(bx, iy + 9 - bh))
        elif self.key == "ring":
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(icon_col, 1.8))
            p.drawEllipse(QPointF(cx, iy), 9.5, 9.5)
        else:  # amber_wave
            for idx, bh in enumerate((4, 8, 13, 18, 13, 8, 4)):
                bx = cx - 12 + idx * 4
                col = QColor("#ffb24d") if 2 <= idx <= 4 else QColor("#ff5b84")
                p.setPen(QPen(col, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(bx, iy - bh / 2.0), QPointF(bx, iy + bh / 2.0))

        p.setFont(ui_font(12, QFont.Weight.Medium))
        p.setPen(QColor(TEXT_PRIMARY if self.active else TEXT_SECONDARY))
        p.drawText(QRectF(r.left(), r.bottom() - 24, r.width(), 20), Qt.AlignmentFlag.AlignCenter, self.title)


class WaveModePopup(QWidget):
    modeSelected = Signal(str)

    def __init__(self, current_mode: str, anchor: QWidget, parent: QWidget | None = None) -> None:
        # Child overlay inside main window so both live X11/Wayland AND offscreen --snapshot capture it cleanly!
        host = parent or anchor.window()
        super().__init__(host)
        self.setObjectName("wavePopup")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._anchor = anchor

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)
        for key, name in NOW_PLAYING_WAVE_MODES:
            tile = _WaveModeTile(key, name, active=(key == current_mode))
            tile.clicked.connect(lambda _=False, k=key: self._pick(k))
            lay.addWidget(tile)

        self.adjustSize()
        self.reposition()

    def reposition(self) -> None:
        if self.parentWidget() is None:
            return
        anchor_tl = self._anchor.mapTo(self.parentWidget(), QPoint(0, 0))
        x = min(
            self.parentWidget().width() - self.width() - 18,
            max(18, anchor_tl.x() + self._anchor.width() - self.width()),
        )
        y = max(12, anchor_tl.y() - self.height() - 10)
        self.move(x, y)
        self.raise_()

    def _pick(self, key: str) -> None:
        self.modeSelected.emit(key)
        self.close()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        bg = QLinearGradient(r.topLeft(), r.bottomLeft())
        bg.setColorAt(0.0, QColor(48, 24, 45, 242))
        bg.setColorAt(1.0, QColor(34, 17, 33, 248))
        p.setBrush(QBrush(bg))
        p.setPen(QPen(QColor("#6e4160"), 1.3))
        p.drawRoundedRect(r, 14, 14)


# ---------------------------------------------------------------------------
# Bottom Transport & Waveform Bar (Adaptive: Now Playing vs Playlists/Sound)
# ---------------------------------------------------------------------------
class _HaloOverflow(QWidget):
    """Paint the part of the audio halo above the transport without intercepting clicks."""

    def __init__(self, transport, parent: QWidget) -> None:
        super().__init__(parent)
        self.transport = transport
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        center = QPointF(self.width() / 2.0, self.height() + self.transport.height() / 2.0)
        self.transport._paint_audio_halo(painter, center)


class TransportBar(QFrame):
    waveModeChanged = Signal(str)
    trackStepRequested = Signal(int)

    def __init__(self, engine: PlaybackEngine, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.setObjectName("transportCard")
        self.setFixedHeight(132)
        self._wave_style = "amber_wave"
        self._elapsed = 134.0
        self._duration = 336.0
        self.popup: WaveModePopup | None = None
        self._audio_glow = 0.60 if engine.demo_visuals else 0.0
        self._glow_time = time.monotonic()
        self._curtain_phase = 0.0
        self._halo_overflow: _HaloOverflow | None = None
        self._ui_scale = 1.0

        self.prev_btn = TrackWingButton(-1, parent=self)
        self.prev_btn.set_audio_glow(self._audio_glow)
        self.prev_btn.clicked.connect(lambda: self.trackStepRequested.emit(-1))

        self.next_btn = TrackWingButton(1, parent=self)
        self.next_btn.set_audio_glow(self._audio_glow)
        self.next_btn.clicked.connect(lambda: self.trackStepRequested.emit(1))

        self.play_btn = PlayPauseRingButton(diameter=100, full_ring_mode=False, parent=self)
        self.play_btn.set_audio_glow(self._audio_glow)
        self.play_btn.clicked.connect(engine.toggle_play_pause)
        self.play_btn.raise_()

        self.mode_btn = QPushButton("Amber Wave   ⌃", self)
        self.mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mode_btn.setFont(ui_font(13, QFont.Weight.Medium))
        self.mode_btn.setFixedHeight(36)
        self.mode_btn.setStyleSheet(
            f"QPushButton{{background:#311a2e;color:{TEXT_PRIMARY};border:1px solid #6b3f5e;"
            "border-radius:18px;padding:0 18px;}"
            "QPushButton:hover{background:#43233f;border-color:#ef89b5;}"
        )
        self.mode_btn.clicked.connect(lambda: self.toggle_mode_popup())

        engine.stateChanged.connect(self.play_btn.set_playing)
        engine.positionChanged.connect(self._on_pos)
        engine.metersUpdated.connect(self.update)
        self.play_btn.set_playing(engine.is_playing())

        self._glow_timer = QTimer(self)
        self._glow_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._glow_timer.setInterval(16)
        self._glow_timer.timeout.connect(self._animate_glow)
        self._glow_timer.start()

    def _animate_glow(self) -> None:
        now = time.monotonic()
        elapsed = now - self._glow_time
        self._glow_time = now
        if not self.isVisible():
            return
        target = 0.60 if self.engine.demo_visuals else self.engine.audio_energy(now)
        tau = 0.045 if target > self._audio_glow else 0.22
        glow = target + (self._audio_glow - target) * math.exp(-elapsed / tau)
        if abs(glow - target) < 0.002:
            glow = target
        fading = abs(glow - self._audio_glow) > 0.0001
        moving = glow > 0.002 and not self.engine.demo_visuals
        if moving:
            self._curtain_phase = (self._curtain_phase + min(elapsed, 0.05) * (1.7 + glow)) % math.tau
        if fading:
            self._audio_glow = glow
            self.play_btn.set_audio_glow(glow)
            self.prev_btn.set_audio_glow(glow)
            self.next_btn.set_audio_glow(glow)
        if fading or moving:
            self.update()
            if self._halo_overflow is not None:
                self._halo_overflow.update()

    def close_mode_popup(self) -> None:
        if self.popup is not None:
            self.popup.close()
            self.popup = None

    def set_wave_style(self, style: str) -> None:
        self._wave_style = style
        label_map = dict(NOW_PLAYING_WAVE_MODES)
        self.mode_btn.setText(f"{label_map.get(style, 'Amber Wave')}   ⌃")
        self._position_mode_button()
        self.waveModeChanged.emit(style)
        self.update()

    def toggle_mode_popup(self, force_open: bool = False) -> None:
        if self.popup is not None and self.popup.isVisible() and not force_open:
            self.close_mode_popup()
            return
        self.close_mode_popup()
        self.popup = WaveModePopup(self._wave_style, self.mode_btn, parent=self.window())
        self.popup.modeSelected.connect(self._select_wave_style)
        self.popup.show()
        self.popup.raise_()

    def _select_wave_style(self, style: str) -> None:
        self.popup = None
        self.set_wave_style(style)

    def _on_pos(self, elapsed: float, duration: float) -> None:
        self._elapsed = max(0.0, elapsed)
        self._duration = max(0.0, duration)
        frac = (self._elapsed / self._duration) if self._duration > 0.1 else 0.0
        self.play_btn.set_progress(frac)
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._halo_overflow is None and self.parentWidget() is not None:
            self._halo_overflow = _HaloOverflow(self, self.parentWidget())
        self._position_halo_overflow()
        if self._halo_overflow is not None:
            self._halo_overflow.show()
            self._halo_overflow.raise_()

    def hideEvent(self, event) -> None:
        if self._halo_overflow is not None:
            self._halo_overflow.hide()
        super().hideEvent(event)

    def moveEvent(self, event) -> None:
        super().moveEvent(event)
        self._position_halo_overflow()

    def _position_halo_overflow(self) -> None:
        if self._halo_overflow is not None:
            extent = min(118, max(0, self.y()))
            self._halo_overflow.setGeometry(self.x(), self.y() - extent, self.width(), extent)

    def set_track_step_enabled(self, enabled: bool) -> None:
        self.prev_btn.setEnabled(bool(enabled))
        self.next_btn.setEnabled(bool(enabled))

    def set_ui_scale(self, scale: float) -> None:
        s = max(0.45, min(2.4, float(scale)))
        self._ui_scale = s
        self.setFixedHeight(max(68, round(132 * s)))
        self.play_btn.set_diameter(round(100 * s))
        self.prev_btn.set_ui_scale(s)
        self.next_btn.set_ui_scale(s)
        btn_h = max(22, round(36 * s))
        btn_r = btn_h // 2
        pad_h = max(8, round(18 * s))
        self.mode_btn.setFont(ui_font(max(9, round(13 * s)), QFont.Weight.Medium))
        self.mode_btn.setFixedHeight(btn_h)
        self.mode_btn.setStyleSheet(
            f"QPushButton{{background:#311a2e;color:{TEXT_PRIMARY};border:1px solid #6b3f5e;"
            f"border-radius:{btn_r}px;padding:0 {pad_h}px;}}"
            "QPushButton:hover{background:#43233f;border-color:#ef89b5;}"
        )
        self._layout_controls()
        self.update()

    def _layout_controls(self) -> None:
        cx = self.width() // 2
        cy = self.height() // 2
        wing_off = round(42 * self._ui_scale)
        self.play_btn.move(cx - self.play_btn.width() // 2, cy - self.play_btn.height() // 2)
        self.prev_btn.move(cx - wing_off - self.prev_btn.width(), cy - self.prev_btn.height() // 2)
        self.next_btn.move(cx + wing_off, cy - self.next_btn.height() // 2)
        self.play_btn.raise_()
        self._position_mode_button()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._position_halo_overflow()
        self._layout_controls()

    def _position_mode_button(self) -> None:
        s = self._ui_scale
        self.mode_btn.setMinimumWidth(max(84, round(148 * s)))
        self.mode_btn.adjustSize()
        self.mode_btn.move(
            self.width() - self.mode_btn.width() - max(10, round(22 * s)),
            self.height() - self.mode_btn.height() - max(6, round(14 * s)),
        )
        if self.popup is not None and self.popup.isVisible():
            self.popup.reposition()

    def _paint_audio_curtain(self, painter: QPainter, center_x: float) -> None:
        energy = self._audio_glow
        if energy <= 0.002:
            return

        base = self.height() * 0.57
        height = 25.0 + 39.0 * energy
        half_width = min(self.width() * 0.22, 165.0)
        phase = self._curtain_phase
        amber = QColor("#ffae52")
        gradient = QLinearGradient(0.0, 0.0, 0.0, 1.0)
        for stop, alpha in ((0.0, 0), (0.26, 76), (0.63, 128), (1.0, 0)):
            amber.setAlpha(alpha)
            gradient.setColorAt(stop, amber)

        # Adjacent soft strands share a moving crest, like a continuous curtain of light.
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(gradient))
        strands = 88
        step = 2.0 * half_width / strands
        for index in range(strands):
            x = 2.0 * (index + 0.5) / strands - 1.0
            edge = math.cos(x * math.pi / 2)
            fold = 0.72 + 0.17 * math.sin(x * 5.2 - phase) + 0.10 * math.sin(x * 10.0 + phase)
            rise = height * edge ** 0.55 * fold
            shimmer = 0.84 + 0.16 * math.cos(x * 46.0 - phase)
            painter.save()
            painter.translate(center_x + x * half_width, base - rise)
            painter.scale(step, rise)
            painter.setOpacity(min(1.0, edge * shimmer * energy * 1.25))
            painter.drawRect(QRectF(-0.51, 0.0, 1.02, 1.0))
            painter.restore()
        painter.restore()

    def _paint_audio_halo(self, painter: QPainter, center: QPointF) -> None:
        energy = self._audio_glow
        if energy <= 0.002:
            return

        painter.save()
        painter.translate(center)
        phase = self._curtain_phase
        # Draw the two wings narrowing toward the center of the play button.
        painter.save()
        painter.scale(1.0 + energy, 1.0 + energy)
        light = QRadialGradient(QPointF(0, -30), 118.0)
        light.setColorAt(0.0, QColor(255, 145, 65, round(210 * energy)))
        light.setColorAt(0.40, QColor(255, 126, 60, round(113 * energy)))
        light.setColorAt(1.0, QColor(255, 126, 60, 0))
        wings = QPainterPath(QPointF(-200, -30))
        wings.cubicTo(-140, -48, -55, -27, 0, -21)
        wings.cubicTo(55, -27, 140, -48, 200, -30)
        wings.cubicTo(119, -30, 67, 9, 0, 10)
        wings.cubicTo(-67, 9, -119, -30, -200, -30)
        wings.closeSubpath()
        # Layer the silhouette with symmetric offsets so both edges fade gradually.
        brush = QBrush(light)
        for offset in range(-7, 8):
            painter.setOpacity((8 - abs(offset)) * 1.3 / 64)
            painter.fillPath(wings.translated(0.0, offset), brush)
        painter.restore()

        # The wave moves around the top of the ring, with greater lift on louder peaks.
        ripple = QPainterPath()
        for step in range(65):
            fraction = step / 64
            angle = math.pi * (1.05 * fraction - 0.025)
            taper = math.sin(math.pi * fraction)
            undulation = 0.60 + 0.40 * math.sin(angle * 5 - phase * 2.0)
            radius = 51.0 + taper * (8.0 + energy * 24.0 * undulation)
            point = QPointF(radius * math.cos(angle), -radius * math.sin(angle) * (1.0 + energy * 0.78))
            if step == 0:
                ripple.moveTo(point)
            else:
                ripple.lineTo(point)

        glow = QLinearGradient(0, -122, 0, 6)
        for width, alpha in ((26.0, 47), (14.0, 76), (4.0, 110)):
            glow.setColorAt(0, QColor(255, 157, 76, round(alpha * energy)))
            glow.setColorAt(1, QColor(255, 157, 76, 0))
            pen = QPen(QBrush(glow), width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.strokePath(ripple, pen)
        painter.restore()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)

        # Card surface + border
        p.setBrush(QColor(CARD_BG))
        p.setPen(QPen(QColor(CARD_BORDER), 1.0))
        p.drawRoundedRect(r, 16, 16)

        cx = self.width() / 2.0
        cy = self.height() / 2.0

        self._paint_audio_halo(p, QPointF(cx, cy))
        self._paint_audio_curtain(p, cx)

        el_str = format_duration(self._elapsed)
        du_str = format_duration(self._duration)

        # Draw Now Playing visualizer across the bar (leaving room for Play/Pause and right selector)
        s = self._ui_scale
        wave_left = 36.0 * s
        wave_right = self.mode_btn.x() - 14.0 * s
        # Symmetric span centered on cx
        half_span = min(cx - wave_left, wave_right - cx)
        if self._wave_style == "amber_wave":
            wave_rect = QRectF(cx - half_span, 10.0 * s, half_span * 2.0, self.height() - 20.0 * s)
            draw_amber_wave(
                p, wave_rect, self.engine.frame.levels, self.engine.frame.time, split_center_gap=108.0 * s,
            )
        else:
            # Render Stars, Bars, or Ring on both wings cleanly
            p.save()
            wing_gap = 58.0 * s
            left_w = half_span - wing_gap
            if left_w > 40 * s:
                p.translate(cx - half_span, 12.0 * s)
                draw_nour_visualizer(
                    p, self._wave_style, left_w, self.height() - 32.0 * s,
                    self.engine.frame, list(self.engine.history), theme_key="gold",
                )
                p.resetTransform()
                p.translate(cx + wing_gap, 12.0 * s)
                draw_nour_visualizer(
                    p, self._wave_style, left_w, self.height() - 32.0 * s,
                    self.engine.frame, list(self.engine.history), theme_key="gold",
                )
            p.restore()

        # Split Warm Amber Digital Timestamps flanking Play/Pause at bottom ('2:14' and '5:36')
        p.setFont(tabular_font(max(9, round(15 * s)), QFont.Weight.Medium))
        p.setPen(QColor(AMBER))
        p.drawText(
            QRectF(cx - 175.0 * s, self.height() - 28.0 * s, 95.0 * s, 22.0 * s),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            el_str,
        )
        p.drawText(
            QRectF(cx + 80.0 * s, self.height() - 28.0 * s, 95.0 * s, 22.0 * s),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            du_str,
        )


# ---------------------------------------------------------------------------
# Interactive Proportional Filmstrip: Playlist Timeline Card + Mini Strip
# ---------------------------------------------------------------------------
def _compute_card_rects(
    playlist: Playlist,
    area: QRectF,
    gap: float = 3.5,
    expanded_index: int = -1,
) -> list[QRectF]:
    count = len(playlist.tracks)
    if count == 0 or area.width() <= 10:
        return []
    gap = min(gap, area.width() / (count * 3))
    available = area.width() - gap * (count - 1)
    weights = [max(110.0, min(520.0, t.duration if t.duration > 1.0 else 210.0)) for t in playlist.tracks]
    total_weight = sum(weights)
    widths = [available * weight / total_weight for weight in weights]

    if count > 1 and 0 <= expanded_index < count:
        others = widths[:expanded_index] + widths[expanded_index + 1:]
        # Reserve room for the cover while keeping every other card on the strip.
        largest_share = max(others) / sum(others)
        greater_than_neighbors = available * (1.3 * largest_share) / (1.0 + 1.3 * largest_share)
        focused_width = min(available * 0.59, max(
            widths[expanded_index], min(250.0, available * 0.26), greater_than_neighbors,
        ))
        scale = (available - focused_width) / sum(others)
        widths = [width * scale for width in widths]
        widths[expanded_index] = focused_width

    rects: list[QRectF] = []
    x = area.left()
    for width in widths:
        rects.append(QRectF(x, area.top(), width, area.height()))
        x += width + gap
    return rects


def _has_droppable_urls(mime) -> bool:
    if not mime.hasUrls():
        return False
    for u in mime.urls():
        if u.isLocalFile():
            p = Path(u.toLocalFile())
            if p.is_dir() or p.suffix.lower() in (MEDIA_EXTS | PLAYLIST_EXTS):
                return True
    return False


def _volume_number_font(scale: float = 1.0) -> QFont:
    return tabular_font(max(22, round(52 * scale)), QFont.Weight.Light)


def _format_elapsed(seconds: float) -> str:
    total_centiseconds = round(max(0.0, seconds) * 1000) // 10
    minutes, remaining = divmod(total_centiseconds, 6000)
    whole_seconds, centiseconds = divmod(remaining, 100)
    return f"{minutes:02d}.{whole_seconds:02d}.{centiseconds:02d}"


class _FilmstripCanvas(QWidget):
    trackSeekRequested = Signal(int, float)    # track_index, target_seconds
    trackHovered = Signal(int)
    filesDroppedAt = Signal(list, int)         # list[str], insert_index

    def __init__(
        self,
        playlist_getter,
        art_cache: ArtworkCache,
        show_labels: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._get_playlist = playlist_getter
        self.art_cache = art_cache
        self.show_labels = show_labels
        self.elapsed = 134.0
        self.duration = 336.0
        self._scrubbing = False
        self._scrub_expanded_index = -1
        self._drop_insert_idx: int | None = None
        self._hovered_track = -1
        self._clock_font = _volume_number_font()
        self.setMouseTracking(show_labels)
        self._display_focus = -1.0
        self._focus_target = -1
        self._focus_animation = QVariantAnimation(self)
        self._focus_animation.setDuration(420)
        self._focus_animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._focus_animation.valueChanged.connect(self._show_focus_frame)
        self._artwork_motion = QVariantAnimation(self)
        self._artwork_motion.setDuration(20_000)
        self._artwork_motion.setStartValue(0.0)
        self._artwork_motion.setEndValue(1.0)
        self._artwork_motion.setLoopCount(-1)
        self._artwork_motion.valueChanged.connect(lambda _value: self.update())
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAcceptDrops(True)

    def set_playback_pos(self, elapsed: float, duration: float) -> None:
        self.elapsed = max(0.0, elapsed)
        self.duration = max(0.0, duration)
        self._sync_focus()
        self.update()

    def _show_focus_frame(self, value: float) -> None:
        self._display_focus = float(value)
        self.update()

    def set_artwork_playing(self, playing: bool) -> None:
        state = self._artwork_motion.state()
        if playing and state == QVariantAnimation.State.Stopped:
            self._artwork_motion.start()
        elif playing and state == QVariantAnimation.State.Paused:
            self._artwork_motion.resume()
        elif not playing and state == QVariantAnimation.State.Running:
            self._artwork_motion.pause()

    def _sync_focus(self) -> None:
        current = self._get_playlist().current_index
        if not self.show_labels or current == self._focus_target:
            return
        previous = self._display_focus
        self._focus_target = current
        self._focus_animation.stop()
        if previous < 0 or current < 0 or not self.isVisible():
            self._display_focus = float(current)
            return
        self._focus_animation.setStartValue(previous)
        self._focus_animation.setEndValue(float(current))
        self._focus_animation.start()

    def _rects(self) -> list[QRectF]:
        pl = self._get_playlist()
        pad_v = 4.0 if self.show_labels else 2.0
        area = QRectF(0.0, pad_v, self.width(), max(16.0, self.height() - pad_v * 2.0))
        focus = self._scrub_expanded_index if self._scrubbing else self._display_focus
        if focus < 0:
            focus = pl.current_index
        if self.show_labels and 0 <= focus < len(pl.tracks):
            # Expand the active artwork to a panoramic panel.
            # Neighboring prints show less of their face as they turn away.
            ratios = (3.12, 0.33, 0.22, 0.20)
            widths = []
            for idx in range(len(pl.tracks)):
                distance = min(abs(idx - focus), len(ratios) - 1)
                lower = int(distance)
                upper = min(lower + 1, len(ratios) - 1)
                fraction = distance - lower
                ratio = ratios[lower] * (1.0 - fraction) + ratios[upper] * fraction
                widths.append(area.height() * ratio)
            gap = min(3.0, area.width() / (len(widths) * 4))
            total = sum(widths) + gap * (len(widths) - 1)
            scale = min(1.0, area.width() / total)
            x = area.center().x() - total * scale / 2.0
            rects = []
            for width in widths:
                rects.append(QRectF(x, area.top(), width * scale, area.height()))
                x += (width + gap) * scale
            return rects
        return _compute_card_rects(
            pl,
            area,
            gap=4.0 if self.show_labels else 3.0,
            expanded_index=(self._scrub_expanded_index if self._scrubbing else pl.current_index)
            if self.show_labels else -1,
        )

    def _scrub_at(self, x: float) -> None:
        pl = self._get_playlist()
        rects = self._rects()
        if not rects or not pl.tracks:
            return
        for idx, rc in enumerate(rects):
            if x <= rc.right() or idx == len(rects) - 1:
                frac = max(0.0, min(1.0, (x - rc.left()) / max(1.0, rc.width())))
                dur = self.duration if idx == pl.current_index and self.duration > 0 else pl.tracks[idx].duration
                self.trackSeekRequested.emit(idx, frac * dur if dur > 0 else 0.0)
                return

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._scrub_expanded_index = (
                self._display_focus if self._display_focus >= 0 else self._get_playlist().current_index
            )
            self._scrubbing = True
            self._scrub_at(e.position().x())

    def mouseMoveEvent(self, e) -> None:
        if self._scrubbing and (e.buttons() & Qt.MouseButton.LeftButton):
            self._scrub_at(e.position().x())
        elif self.show_labels:
            index = next((idx for idx, rect in enumerate(self._rects()) if rect.contains(e.position())), -1)
            self._set_hovered_track(index)

    def _set_hovered_track(self, index: int) -> None:
        if index != self._hovered_track:
            self._hovered_track = index
            self.trackHovered.emit(index)

    def leaveEvent(self, e) -> None:
        self._set_hovered_track(-1)
        super().leaveEvent(e)

    def mouseReleaseEvent(self, _e) -> None:
        self._scrubbing = False
        self.update()

    # ---- Drag-and-Drop Music Files Directly onto Specific Timeline Slot ------
    def _drop_index_for_x(self, x: float) -> int:
        rects = self._rects()
        if not rects:
            return 0
        for idx, rc in enumerate(rects):
            if x < rc.center().x():
                return idx
        return len(rects)

    def dragEnterEvent(self, e) -> None:
        if _has_droppable_urls(e.mimeData()):
            self._drop_insert_idx = self._drop_index_for_x(e.position().x())
            e.acceptProposedAction()
            self.update()
        else:
            e.ignore()

    def dragMoveEvent(self, e) -> None:
        if _has_droppable_urls(e.mimeData()):
            self._drop_insert_idx = self._drop_index_for_x(e.position().x())
            e.acceptProposedAction()
            self.update()
        else:
            e.ignore()

    def dragLeaveEvent(self, _e) -> None:
        self._drop_insert_idx = None
        self.update()

    def dropEvent(self, e) -> None:
        idx = self._drop_index_for_x(e.position().x())
        self._drop_insert_idx = None
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.filesDroppedAt.emit(paths, idx)
            e.acceptProposedAction()
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        pl = self._get_playlist()
        rects = self._rects()
        if not rects:
            p.setPen(QPen(QColor(BTN_BORDER), 1.2, Qt.PenStyle.DashLine))
            p.setBrush(QColor(255, 255, 255, 8))
            box = QRectF(self.rect()).adjusted(2, 4, -2, -4)
            p.drawRoundedRect(box, 10, 10)
            p.setFont(ui_font(14))
            p.setPen(QColor(TEXT_MUTED))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, "Drop music or video files here to build your playlist")
            return

        radius = 10.0 if self.show_labels else 7.0
        active_idx = pl.current_index
        focus = self._scrub_expanded_index if self._scrubbing else self._display_focus
        if focus < 0:
            focus = active_idx

        for idx, (tr, rc) in enumerate(zip(pl.tracks, rects)):
            is_active = idx == active_idx
            p.save()
            distance = abs(focus - idx)
            fold = min(1.0, distance)
            if self.show_labels and focus >= 0 and fold > 0.001 and rc.width() >= 8.0:
                outer = rc.height() * min(0.09, 0.009 + 0.018 * max(0.0, distance - 1)) * fold
                inner = outer + rc.height() * max(0.033, 0.065 - 0.032 * max(0.0, distance - 1)) * fold
                left, right = (outer, inner) if idx < focus else (inner, outer)
                source = QPolygonF([rc.topLeft(), rc.topRight(), rc.bottomRight(), rc.bottomLeft()])
                face = QPolygonF([
                    rc.topLeft() + QPointF(fold, left),
                    rc.topRight() + QPointF(-fold, right),
                    rc.bottomRight() + QPointF(-fold, -right * 0.25),
                    rc.bottomLeft() + QPointF(fold, -left * 0.25),
                ])
                p.setWorldTransform(QTransform.quadToQuad(source, face), True)
            clip = QPainterPath()
            clip.addRoundedRect(rc, radius, radius)
            p.save()
            p.setClipPath(clip)

            pix = self.art_cache.track_pixmap(tr, square=False)
            if not pix.isNull():
                scale = max(rc.width() / pix.width(), rc.height() / pix.height())
                vertical_offset = 0.0
                if is_active and self.show_labels:
                    phase = float(self._artwork_motion.currentValue() or 0.0)
                    # Leave room to pan without cropping or changing the artwork scale.
                    scale = min(rc.width() / pix.width(), rc.height() * 0.88 / pix.height())
                    vertical_offset = rc.height() * 0.06 * math.cos(math.tau * phase)
                width = pix.width() * scale
                height = pix.height() * scale
                target = QRectF(rc.center().x() - width / 2, rc.center().y() - height / 2 + vertical_offset,
                                width, height)
                p.drawPixmap(target, pix, QRectF(pix.rect()))

            shade = round(58 * fold) if self.show_labels else (0 if is_active else 58)
            if shade:
                p.fillRect(rc, QColor(22, 11, 22, shade))

            if self.show_labels:
                vig = QLinearGradient(rc.left(), rc.top() + rc.height() * 0.35, rc.left(), rc.bottom())
                vig.setColorAt(0.0, QColor(18, 9, 18, 0))
                vig.setColorAt(1.0, QColor(18, 9, 18, 195))
                p.fillRect(rc, vig)

                pad_x = min(14.0, rc.width() * 0.14)
                avail_w = max(20.0, rc.width() - pad_x * 2.0)
                f_title = ui_font(min(19, max(10, round(rc.width() * 0.22))), QFont.Weight.Medium)
                p.setFont(f_title)
                p.setPen(QColor("#ffffff"))
                elided = p.fontMetrics().elidedText(tr.display_title, Qt.TextElideMode.ElideRight, int(avail_w))
                p.drawText(
                    QRectF(rc.left() + pad_x, rc.bottom() - 46.0, avail_w, 22.0),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    elided,
                )

                if not is_active:
                    p.setFont(tabular_font(min(17, max(8, round(rc.width() * 0.30))), QFont.Weight.Normal))
                    p.setPen(QColor(TEXT_SECONDARY))
                    p.drawText(
                        QRectF(rc.left() + pad_x, rc.bottom() - 25.0, avail_w, 18.0),
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                        format_duration(tr.duration),
                    )

            # Active card bottom glowing amber progress bar
            if is_active:
                dur = tr.duration if tr.duration > 0.1 else max(1.0, self.duration)
                frac = max(0.0, min(1.0, self.elapsed / dur))
                prog_w = rc.width() * frac
                bar_h = 6.5 if self.show_labels else 4.0
                if prog_w > 1.0:
                    ag = QLinearGradient(rc.left(), rc.bottom(), rc.left() + prog_w, rc.bottom())
                    ag.setColorAt(0.0, QColor("#ffb84d"))
                    ag.setColorAt(0.7, QColor("#ff9b38"))
                    ag.setColorAt(1.0, QColor("#ffe699"))
                    p.fillRect(QRectF(rc.left(), rc.bottom() - bar_h, prog_w, bar_h), ag)

            p.restore()

            # Card border
            if is_active:
                border_col = QColor("#ff9f5a") if not self.show_labels else QColor("#ef89b5")
                p.setPen(QPen(border_col, 1.6))
            else:
                p.setPen(QPen(QColor(255, 255, 255, 36), 1.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rc, radius, radius)

            if self.show_labels and rc.width() >= 15.0:
                edge = rc.left() + 2.0 if idx <= active_idx else rc.right() - 2.0
                p.setPen(QPen(QColor(255, 249, 230, 104 if is_active else 70), 2.0))
                p.drawLine(QPointF(edge, rc.top() + radius), QPointF(edge, rc.bottom() - radius))

            # Crisp vertical white playhead line across active card (on Full Timeline & Mini Video!)
            if is_active and (self.show_labels or self.property("showMiniPlayhead")):
                dur = tr.duration if tr.duration > 0.1 else max(1.0, self.duration)
                frac = max(0.0, min(1.0, self.elapsed / dur))
                px_x = rc.left() + rc.width() * frac
                p.setPen(QPen(QColor(255, 255, 255, 85), 6.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(px_x, rc.top() - 1.5), QPointF(px_x, rc.bottom() + 1.5))
                p.setPen(QPen(QColor("#ffffff"), 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                p.drawLine(QPointF(px_x, rc.top() - 2.0), QPointF(px_x, rc.bottom() + 2.0))
            if is_active and self.show_labels and rc.width() > 8.0:
                clock = QPainterPath()
                clock.addText(QPointF(), self._clock_font, _format_elapsed(self.elapsed))
                bounds = clock.boundingRect()
                scale = min(1.0, rc.width() * 0.88 / bounds.width(),
                            rc.height() * 0.74 / bounds.height())
                p.save()
                p.setClipPath(clip)
                p.translate(rc.center())
                p.scale(scale, scale)
                p.translate(-bounds.center())
                p.setOpacity(0.25)
                p.strokePath(clock, QPen(QColor(11, 7, 16, 220), 3.0, Qt.PenStyle.SolidLine,
                                         Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.fillPath(clock, QColor("#ffffff"))
                p.restore()
            p.restore()

        # Drag-and-drop insertion indicator beam
        if self._drop_insert_idx is not None and rects:
            idx = self._drop_insert_idx
            beam_x = rects[idx].left() - 2.0 if idx < len(rects) else rects[-1].right() + 1.0
            beam_x = max(2.0, min(self.width() - 2.0, beam_x))
            p.setPen(QPen(QColor(255, 75, 130, 110), 7.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(beam_x, 2.0), QPointF(beam_x, self.height() - 2.0))
            p.setPen(QPen(QColor("#ffd27d"), 2.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(beam_x, 2.0), QPointF(beam_x, self.height() - 2.0))


class PlaylistTimelineCard(QFrame):
    trackSeekRequested = Signal(int, float)
    filesDroppedAt = Signal(list, int)
    trackHovered = Signal(int)

    def __init__(
        self,
        playlist_getter,
        art_cache: ArtworkCache,
        compact: bool = False,
        parent: QWidget | None = None,
        *,
        resizable: bool = False,
    ) -> None:
        super().__init__(parent)
        self._get_playlist = playlist_getter
        self._compact = compact
        self._resizable = resizable
        self._ui_scale = 1.0
        self.setObjectName("timelineCard")
        self.setMinimumHeight(184 if compact else 224)
        self.setStyleSheet(
            f"QFrame#timelineCard{{background:{CARD_BG};border:1px solid {CARD_BORDER};border-radius:16px;}}"
        )

        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(20, 14 if compact else 18, 20, 14 if compact else 18)
        self._lay.setSpacing(10 if compact else 14)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)

        title_col = QVBoxLayout()
        title_col.setSpacing(5)
        self.title_lbl = QLabel("Playlist Timeline")
        self.title_lbl.setFont(ui_font(23 if compact else 26, QFont.Weight.DemiBold))
        self.title_lbl.setStyleSheet(f"color:{TEXT_PRIMARY};background:transparent;")
        title_col.addWidget(self.title_lbl)
        self.underline = AccentUnderline(width=68, height=4)
        title_col.addWidget(self.underline)
        head.addLayout(title_col)
        head.addStretch(1)

        self.total_time_lbl = QLabel("9:59 / 23:51")
        self.total_time_lbl.setFont(tabular_font(20, QFont.Weight.Normal))
        self.total_time_lbl.setStyleSheet(f"color:{TEXT_SECONDARY};background:transparent;")
        head.addWidget(self.total_time_lbl, 0, Qt.AlignmentFlag.AlignTop)
        self._lay.addLayout(head)

        self.strip = _FilmstripCanvas(playlist_getter, art_cache, show_labels=True)
        self.strip.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.strip.trackSeekRequested.connect(self.trackSeekRequested)
        self.strip.trackHovered.connect(self.trackHovered)
        self.strip.filesDroppedAt.connect(self.filesDroppedAt)
        if resizable:
            self.strip.setMinimumHeight(100)
            self._lay.addWidget(self.strip, 1)
        else:
            self.strip.setMinimumHeight(131 if compact else 156)
            self._lay.addWidget(self.strip, 1)

    def set_ui_scale(self, scale: float) -> None:
        s = max(0.45, min(2.4, float(scale)))
        self._ui_scale = s
        self.setMinimumHeight(max(96, round((184 if self._compact else 224) * s)))
        m_h = max(10, round(20 * s))
        m_v = max(7, round((14 if self._compact else 18) * s))
        self._lay.setContentsMargins(m_h, m_v, m_h, m_v)
        self._lay.setSpacing(max(5, round((10 if self._compact else 14) * s)))
        self.title_lbl.setFont(ui_font(max(12, round((23 if self._compact else 26) * s)), QFont.Weight.DemiBold))
        self.underline.setFixedSize(max(34, round(68 * s)), max(2, round(4 * s)))
        self.total_time_lbl.setFont(tabular_font(max(11, round(20 * s)), QFont.Weight.Normal))
        self.strip._clock_font = _volume_number_font(s)
        if self._resizable:
            self.strip.setMinimumHeight(max(56, round(100 * s)))
        else:
            self.strip.setMinimumHeight(max(64, round((131 if self._compact else 156) * s)))
        self.strip.update()

    def sync_time(self, track_elapsed: float, track_duration: float) -> None:
        pl = self._get_playlist()
        cum_el = pl.cumulative_elapsed(track_elapsed)
        tot_du = pl.total_duration()
        self.total_time_lbl.setText(f"{format_duration(cum_el)} / {format_duration(tot_du)}")
        self.strip.set_playback_pos(track_elapsed, track_duration)

    def refresh(self) -> None:
        self.sync_time(self.strip.elapsed, self.strip.duration)
        self.strip.update()


class MiniTimelineStrip(_FilmstripCanvas):
    """Compact text-free horizontal timeline strip for Mini Mode (Audio & Video)."""
    def __init__(
        self,
        playlist_getter,
        art_cache: ArtworkCache,
        show_playhead: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(playlist_getter, art_cache, show_labels=False, parent=parent)
        self._base_h = 44 if not show_playhead else 38
        self.setProperty("showMiniPlayhead", show_playhead)
        self.setFixedHeight(self._base_h)

    def set_ui_scale(self, scale: float) -> None:
        s = max(0.5, min(2.4, float(scale)))
        self.setFixedHeight(max(22, round(self._base_h * s)))
        self.update()


# ---------------------------------------------------------------------------
# Frameless Window Edge & Corner Resize Handles (Normal + Mini Mode)
# ---------------------------------------------------------------------------
class _ResizeGrip(QWidget):
    def __init__(
        self,
        window: QWidget,
        edges: Qt.Edge,
        cursor: Qt.CursorShape,
        *,
        draw_corner_hint: bool = False,
    ) -> None:
        super().__init__(window)
        self._win = window
        self._edges = edges
        self._draw_corner_hint = draw_corner_hint
        self._manual_drag: tuple[QPoint, QRect] | None = None
        self.setCursor(cursor)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        if self._draw_corner_hint:
            self.update()

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        if self._draw_corner_hint:
            self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            wh = self._win.windowHandle()
            if wh is not None and wh.startSystemResize(self._edges):
                event.accept()
                return
            self._manual_drag = (event.globalPosition().toPoint(), QRect(self._win.geometry()))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._manual_drag is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            origin, start = self._manual_drag
            delta = event.globalPosition().toPoint() - origin
            geom = QRect(start)
            min_w = max(120, self._win.minimumWidth())
            min_h = max(120, self._win.minimumHeight())
            if self._edges & Qt.Edge.LeftEdge:
                new_left = min(start.right() - min_w + 1, start.left() + delta.x())
                geom.setLeft(new_left)
            if self._edges & Qt.Edge.RightEdge:
                new_right = max(start.left() + min_w - 1, start.right() + delta.x())
                geom.setRight(new_right)
            if self._edges & Qt.Edge.TopEdge:
                new_top = min(start.bottom() - min_h + 1, start.top() + delta.y())
                geom.setTop(new_top)
            if self._edges & Qt.Edge.BottomEdge:
                new_bottom = max(start.top() + min_h - 1, start.bottom() + delta.y())
                geom.setBottom(new_bottom)
            self._win.setGeometry(geom)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._manual_drag = None
        super().mouseReleaseEvent(event)

    def paintEvent(self, _e) -> None:
        if not self._draw_corner_hint:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        alpha = 185 if self.underMouse() else 65
        pen = QPen(QColor(255, 196, 132, alpha), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        w, h = self.width(), self.height()
        p.drawLine(QPointF(w - 11, h - 4), QPointF(w - 4, h - 11))
        p.drawLine(QPointF(w - 7, h - 4), QPointF(w - 4, h - 7))


class FramelessResizeHandles:
    """Attach 8 invisible edge/corner resize grips to any frameless window."""

    def __init__(self, window: QWidget, *, edge: int = 8, corner: int = 14) -> None:
        self._win = window
        self._edge = edge
        self._corner = corner
        specs = (
            ("left", Qt.Edge.LeftEdge, Qt.CursorShape.SizeHorCursor, False),
            ("right", Qt.Edge.RightEdge, Qt.CursorShape.SizeHorCursor, False),
            ("top", Qt.Edge.TopEdge, Qt.CursorShape.SizeVerCursor, False),
            ("bottom", Qt.Edge.BottomEdge, Qt.CursorShape.SizeVerCursor, False),
            ("tl", Qt.Edge.TopEdge | Qt.Edge.LeftEdge, Qt.CursorShape.SizeFDiagCursor, False),
            ("tr", Qt.Edge.TopEdge | Qt.Edge.RightEdge, Qt.CursorShape.SizeBDiagCursor, False),
            ("bl", Qt.Edge.BottomEdge | Qt.Edge.LeftEdge, Qt.CursorShape.SizeBDiagCursor, False),
            ("br", Qt.Edge.BottomEdge | Qt.Edge.RightEdge, Qt.CursorShape.SizeFDiagCursor, True),
        )
        self.grips: dict[str, _ResizeGrip] = {
            name: _ResizeGrip(window, edges, cursor, draw_corner_hint=hint)
            for name, edges, cursor, hint in specs
        }

    def update(self, target_rect: QRect | None = None) -> None:
        hidden = self._win.isMaximized() or self._win.isFullScreen()
        for grip in self.grips.values():
            grip.setVisible(not hidden)
        if hidden:
            return

        r = target_rect if target_rect is not None else self._win.rect()
        e = self._edge
        c = self._corner
        tr_c = min(c, 8)  # Keep top-right close button unobstructed

        self.grips["left"].setGeometry(r.left(), r.top() + c, e, max(0, r.height() - 2 * c))
        self.grips["right"].setGeometry(r.right() - e + 1, r.top() + tr_c, e, max(0, r.height() - tr_c - c))
        self.grips["top"].setGeometry(r.left() + c, r.top(), max(0, r.width() - c - tr_c), e)
        self.grips["bottom"].setGeometry(r.left() + c, r.bottom() - e + 1, max(0, r.width() - 2 * c), e)
        self.grips["tl"].setGeometry(r.left(), r.top(), c, c)
        self.grips["tr"].setGeometry(r.right() - tr_c + 1, r.top(), tr_c, tr_c)
        self.grips["bl"].setGeometry(r.left(), r.bottom() - c + 1, c, c)
        self.grips["br"].setGeometry(r.right() - c + 1, r.bottom() - c + 1, c, c)
        for grip in self.grips.values():
            grip.raise_()
