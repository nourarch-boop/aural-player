"""Specialized Window Modes (Plates 5 & 6):
- MiniPlayerWindow: Adaptive Audio & Video Mini Mode with Keep-on-top Red LED + KWin Wayland support
- FullscreenVideoOverlay: Edge-to-edge video with auto-hiding floating translucent pill (Play/Pause + Knob + 57%)
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .engine import PlaybackEngine
from .media_meta import ArtworkCache, Playlist
from .theme import (
    AMBER,
    CARD_BORDER,
    SHELL_BORDER,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    draw_brand_waveform,
    format_duration,
    tabular_font,
    ui_font,
)
from .visuals import draw_amber_wave
from .widgets import (
    LedPinToggle,
    MiniTimelineStrip,
    PlayPauseRingButton,
    PlaylistTimelineCard,
    VolumeKnob,
    _has_droppable_urls,
)


class _BrandMark(QWidget):
    def __init__(self, w: int = 24, h: int = 18, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(w, h)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        draw_brand_waveform(p, QRectF(self.rect()))


class _WinChromeBtn(QPushButton):
    """Crisp thin-stroke window control icon ('minimize', 'square', 'close')."""
    def __init__(self, kind: str, size: int = 28, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.kind = kind
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        if self.underMouse():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#c5285b") if self.kind == "close" else QColor(255, 255, 255, 28))
            p.drawRoundedRect(r.adjusted(2, 2, -2, -2), 6, 6)

        pen = QPen(QColor("#ffffff" if self.underMouse() else TEXT_SECONDARY), 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        cx, cy = r.center().x(), r.center().y()

        if self.kind == "minimize":
            p.drawLine(QPointF(cx - 5.5, cy), QPointF(cx + 5.5, cy))
        elif self.kind == "square":
            p.drawRoundedRect(QRectF(cx - 5.2, cy - 5.2, 10.4, 10.4), 1.8, 1.8)
        elif self.kind == "close":
            p.drawLine(QPointF(cx - 5.0, cy - 5.0), QPointF(cx + 5.0, cy + 5.0))
            p.drawLine(QPointF(cx + 5.0, cy - 5.0), QPointF(cx - 5.0, cy + 5.0))


class _MiniTrackButton(QPushButton):
    def __init__(self, direction: int) -> None:
        super().__init__()
        self.direction = direction
        name = "Previous track" if direction < 0 else "Next track"
        self.setToolTip(name)
        self.setAccessibleName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(36, 36)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(18.0, 18.0)
        painter.scale(self.direction, 1)
        painter.setOpacity(1.0 if self.isEnabled() else 0.34)
        painter.setPen(Qt.PenStyle.NoPen)
        if self.underMouse() or self.hasFocus():
            painter.setBrush(QColor(60, 23, 38, 178))
            painter.drawEllipse(QPointF(), 16, 16)
        painter.setPen(QPen(QColor(53, 21, 39, 220), 2))
        painter.setBrush(QColor("#fff1d5"))
        painter.drawPolygon(QPolygonF([QPointF(-8, -7), QPointF(-8, 7), QPointF(3, 0)]))
        painter.drawRoundedRect(QRectF(5, -7, 3, 14), 1.3, 1.3)


class _MiniAudioWaveRow(QWidget):
    trackStepRequested = Signal(int)

    def __init__(
        self, engine: PlaybackEngine, parent: QWidget | None = None, *, video_overlay: bool = False,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self.elapsed = 134.0
        self.duration = 336.0
        self.play_button: PlayPauseRingButton | None = None
        if video_overlay:
            self.setFixedHeight(92)
            self.play_button = PlayPauseRingButton(diameter=60, parent=self, audio_engine=engine)
            self.play_button.clicked.connect(engine.toggle_play_pause)
            layout = QHBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(2)
            self.previous_button = _MiniTrackButton(-1)
            self.next_button = _MiniTrackButton(1)
            self.previous_button.clicked.connect(lambda: self.trackStepRequested.emit(-1))
            self.next_button.clicked.connect(lambda: self.trackStepRequested.emit(1))
            layout.addStretch(1)
            for control in (self.previous_button, self.play_button, self.next_button):
                layout.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
            layout.addStretch(1)
        else:
            self.setFixedHeight(52)
        engine.metersUpdated.connect(self.update)

    def set_pos(self, el: float, du: float) -> None:
        self.elapsed = max(0.0, el)
        self.duration = max(0.0, du)
        if self.play_button is not None:
            self.play_button.set_progress(self.elapsed / self.duration if self.duration else 0.0)
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())

        if self.play_button is not None:
            wave_rect = QRectF(14.0, 10.0, max(1.0, w - 28.0), h - 20.0)
            left = QRectF(w / 2 - 124, h - 25, 74, 20)
            right = QRectF(w / 2 + 50, h - 25, 74, 20)
            gap = self.play_button.width() + self.previous_button.width() + self.next_button.width()
        else:
            wave_rect = QRectF(52.0, 2.0, max(40.0, w - 104.0), h - 10.0)
            left = QRectF(0.0, h - 24.0, 56.0, 22.0)
            right = QRectF(w - 56.0, h - 24.0, 56.0, 22.0)
            gap = 0.0

        draw_amber_wave(
            p, wave_rect, self.engine.frame.levels, self.engine.frame.time,
            split_center_gap=gap,
        )
        p.setFont(tabular_font(15, QFont.Weight.Medium))
        p.setPen(QColor(AMBER))
        p.drawText(left, Qt.AlignmentFlag.AlignRight if gap else Qt.AlignmentFlag.AlignLeft, format_duration(self.elapsed))
        p.drawText(right, Qt.AlignmentFlag.AlignLeft if gap else Qt.AlignmentFlag.AlignRight, format_duration(self.duration))


class _MiniCoverSquare(QWidget):
    def __init__(self, playlist_getter, art_cache: ArtworkCache, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._get_playlist = playlist_getter
        self.art_cache = art_cache
        self.setFixedSize(124, 124)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rc = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        clip = QPainterPath()
        clip.addRoundedRect(rc, 12, 12)
        p.save()
        p.setClipPath(clip)
        tr = self._get_playlist().current_track()
        pix = self.art_cache.track_pixmap(tr, square=True)
        if not pix.isNull():
            scaled = pix.scaled(
                rc.size().toSize(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            sx = rc.left() + (rc.width() - scaled.width()) / 2.0
            sy = rc.top() + (rc.height() - scaled.height()) / 2.0
            p.drawPixmap(QPointF(sx, sy), scaled)
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(246, 175, 102, 115), 1.2))
        p.drawRoundedRect(rc, 12, 12)


class _MiniVideoSurface(QWidget):
    doubleClicked = Signal()
    ZOOM = 2.0
    PAN_SPEED = 5.0
    PAN_RANGE = 24.0

    def __init__(
        self,
        playlist_getter,
        engine: PlaybackEngine,
        art_cache: ArtworkCache,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._get_playlist = playlist_getter
        self.engine = engine
        self.art_cache = art_cache
        self.setMinimumHeight(290)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        engine.videoFrameChanged.connect(lambda _img: self.update())
        self._pan_clock = QElapsedTimer()
        self._pan_timer = QTimer(self)
        self._pan_timer.setInterval(33)
        self._pan_timer.timeout.connect(self.update)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self.engine.demo_visuals:
            self._pan_clock.start()
            self._pan_timer.start()

    def hideEvent(self, event) -> None:
        self._pan_timer.stop()
        super().hideEvent(event)

    def _pan_offset(self, elapsed: float) -> float:
        # Travel at a constant speed in each direction, starting from the center.
        limit = self.PAN_RANGE
        phase = (limit + self.PAN_SPEED * elapsed) % (4 * limit)
        return limit - abs(phase - 2 * limit)

    def _zoomed_rect(self, viewport: QRectF, source_size) -> QRectF:
        scale = self.ZOOM * max(viewport.width() / source_size.width(), viewport.height() / source_size.height())
        width, height = source_size.width() * scale, source_size.height() * scale
        elapsed = self._pan_clock.elapsed() / 1000 if self._pan_clock.isValid() else 0.0
        offset = self._pan_offset(elapsed)
        return QRectF(viewport.center().x() - width / 2, viewport.center().y() - height / 2 + offset, width, height)

    def mouseDoubleClickEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self.doubleClicked.emit()
            return
        super().mouseDoubleClickEvent(e)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rc = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = QPainterPath()
        clip.addRoundedRect(rc, 12, 12)
        p.save()
        p.setClipPath(clip)
        p.fillRect(rc, QColor("#120912"))

        frame = self.engine.latest_video_image
        if not frame.isNull():
            p.drawImage(self._zoomed_rect(rc, frame.size()), frame, QRectF(frame.rect()))
        else:
            poster = self.art_cache.video_poster(self._get_playlist().current_track(), "mini")
            if not poster.isNull():
                p.drawPixmap(self._zoomed_rect(rc, poster.size()), poster, QRectF(poster.rect()))
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 32), 1.0))
        p.drawRoundedRect(rc, 12, 12)


# ===========================================================================
# MINI PLAYER WINDOW (Audio & Video Adaptive + Keep-on-top Red LED)
# ===========================================================================
class _MiniHaloOverlay(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.button: PlayPauseRingButton | None = None

    def paintEvent(self, _event) -> None:
        if self.button is None or not self.button.isVisible():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        center = self.button.mapTo(self.parentWidget(), self.button.rect().center())
        self.button.paint_surrounding_halo(painter, QPointF(center))


class MiniPlayerWindow(QWidget):
    HALO_SIDE_GUTTER = 34
    HALO_BOTTOM_GUTTER = 38

    restoreRequested = Signal()
    closeRequested = Signal()
    trackSeekRequested = Signal(int, float)
    trackStepRequested = Signal(int)
    filesDropped = Signal(list)
    filesDroppedAt = Signal(list, int)

    def __init__(
        self,
        playlist_getter,
        engine: PlaybackEngine,
        art_cache: ArtworkCache,
        always_on_top: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._get_playlist = playlist_getter
        self.engine = engine
        self.art_cache = art_cache
        self._drag_offset: QPoint | None = None
        self.setObjectName("miniPlayerWin")
        self.setWindowTitle("Aural Player · Mini")
        self.setAcceptDrops(True)

        flags = Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
        if always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(self.HALO_SIDE_GUTTER, 0, self.HALO_SIDE_GUTTER, self.HALO_BOTTOM_GUTTER)

        self.shell = QFrame()
        self.shell.setObjectName("miniShell")
        self.shell.setStyleSheet(
            f"QFrame#miniShell{{background:#261323;border:1px solid #5e3953;border-radius:16px;}}"
        )
        outer.addWidget(self.shell)

        root = QVBoxLayout(self.shell)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- Mini Title Bar ----
        self.header = QFrame()
        self.header.setFixedHeight(44)
        self.header.setStyleSheet("QFrame{background:transparent;border-bottom:1px solid #3f2438;}")
        h_lay = QHBoxLayout(self.header)
        h_lay.setContentsMargins(16, 0, 12, 0)
        h_lay.setSpacing(8)

        h_lay.addWidget(_BrandMark(22, 16))
        brand = QLabel("Aural Player")
        brand.setFont(ui_font(15, QFont.Weight.Medium))
        brand.setStyleSheet(f"color:{TEXT_PRIMARY};background:transparent;border:none;")
        h_lay.addWidget(brand)
        h_lay.addStretch(1)

        self.pin_btn = LedPinToggle(checked=always_on_top, size=24)
        self.pin_btn.toggled.connect(self.set_always_on_top)
        h_lay.addWidget(self.pin_btn)

        self.restore_btn = _WinChromeBtn("square", 28)
        self.restore_btn.setToolTip("Restore full window (Esc)")
        self.restore_btn.clicked.connect(self.restoreRequested)
        h_lay.addWidget(self.restore_btn)

        self.close_btn = _WinChromeBtn("close", 28)
        self.close_btn.setToolTip("Close")
        self.close_btn.clicked.connect(self.closeRequested)
        h_lay.addWidget(self.close_btn)
        root.addWidget(self.header)

        # ---- Adaptive Audio / Video Stack ----
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        # Page 0: Audio Mini Mode
        self.audio_page = QWidget()
        a_lay = QVBoxLayout(self.audio_page)
        a_lay.setContentsMargins(23, 24, 23, 16)
        a_lay.setSpacing(8)

        a_top = QHBoxLayout()
        a_top.setSpacing(18)
        self.a_cover = _MiniCoverSquare(playlist_getter, art_cache)
        a_top.addWidget(self.a_cover)

        meta_col = QVBoxLayout()
        meta_col.setSpacing(4)
        meta_col.addStretch(1)
        self.a_title = QLabel("Echoes in Amber")
        self.a_title.setFont(ui_font(27, QFont.Weight.Bold))
        self.a_title.setStyleSheet(f"color:{TEXT_PRIMARY};background:transparent;")
        self.a_artist = QLabel("Lumen Fields")
        self.a_artist.setFont(ui_font(18, QFont.Weight.Normal))
        self.a_artist.setStyleSheet(f"color:{TEXT_MUTED};background:transparent;")
        meta_col.addWidget(self.a_title)
        meta_col.addWidget(self.a_artist)
        meta_col.addStretch(1)
        a_top.addLayout(meta_col, 1)

        self.a_play = PlayPauseRingButton(diameter=84, full_ring_mode=True, audio_engine=engine)
        self.a_play.clicked.connect(engine.toggle_play_pause)
        a_top.addWidget(self.a_play, 0, Qt.AlignmentFlag.AlignVCenter)

        vsep1 = QFrame()
        vsep1.setFixedSize(1, 58)
        vsep1.setStyleSheet("background:#472b41;")
        a_top.addWidget(vsep1, 0, Qt.AlignmentFlag.AlignVCenter)

        self.a_knob = VolumeKnob(size=70)
        self.a_knob.changed.connect(lambda v, _d: engine.set_volume(v))
        self.a_knob.muteToggled.connect(engine.toggle_mute)
        a_top.addWidget(self.a_knob, 0, Qt.AlignmentFlag.AlignVCenter)
        a_lay.addLayout(a_top)
        a_lay.addSpacing(19)

        self.a_wave = _MiniAudioWaveRow(engine)
        a_lay.addWidget(self.a_wave)
        a_lay.addSpacing(20)

        self.a_strip = MiniTimelineStrip(playlist_getter, art_cache, show_playhead=False)
        self.a_strip.trackSeekRequested.connect(self.trackSeekRequested)
        self.a_strip.filesDroppedAt.connect(self.filesDroppedAt)
        a_lay.addWidget(self.a_strip)
        a_lay.addStretch(1)
        self.stack.addWidget(self.audio_page)

        # Page 1: Video Mini Mode
        self.video_page = QWidget()
        v_lay = QVBoxLayout(self.video_page)
        v_lay.setContentsMargins(16, 14, 16, 12)
        v_lay.setSpacing(10)

        self.v_surface = _MiniVideoSurface(playlist_getter, engine, art_cache)
        self.v_surface.doubleClicked.connect(self.restoreRequested)
        v_lay.addWidget(self.v_surface, 1)

        v_bot = QHBoxLayout()
        v_bot.setContentsMargins(0, 0, 0, 0)
        v_bot.setSpacing(12)

        self.v_wave = _MiniAudioWaveRow(engine, self.v_surface, video_overlay=True)
        self.v_play = self.v_wave.play_button
        self.v_wave.trackStepRequested.connect(self.trackStepRequested)
        video_controls = QVBoxLayout(self.v_surface)
        video_controls.setContentsMargins(12, 0, 12, 11)
        video_controls.addStretch(1)
        video_controls.addWidget(self.v_wave)

        self.v_knob = VolumeKnob(size=52)
        self.v_knob.changed.connect(lambda v, _d: engine.set_volume(v))
        self.v_knob.muteToggled.connect(engine.toggle_mute)
        v_bot.addWidget(self.v_knob, 0, Qt.AlignmentFlag.AlignVCenter)

        self.v_strip = MiniTimelineStrip(playlist_getter, art_cache, show_playhead=True)
        self.v_strip.trackSeekRequested.connect(self.trackSeekRequested)
        self.v_strip.filesDroppedAt.connect(self.filesDroppedAt)
        v_bot.addWidget(self.v_strip, 1, Qt.AlignmentFlag.AlignVCenter)
        v_lay.addLayout(v_bot)
        self.stack.addWidget(self.video_page)

        self.halo_overlay = _MiniHaloOverlay(self)
        self.a_play.audioGlowChanged.connect(self.halo_overlay.update)
        self.v_play.audioGlowChanged.connect(self.halo_overlay.update)
        self.halo_overlay.setGeometry(self.rect())
        self.halo_overlay.raise_()

        engine.stateChanged.connect(self._sync_play)
        engine.volumeChanged.connect(self._sync_vol)
        engine.positionChanged.connect(self._sync_pos)

        self._sync_play(engine.is_playing())
        self._sync_vol(engine.volume, engine.muted)
        self.sync_mode_and_meta()

    def sync_mode_and_meta(self, force_video: bool | None = None) -> None:
        pl = self._get_playlist()
        tr = pl.current_track()
        is_vid = force_video if force_video is not None else bool(tr and tr.is_video)
        self.stack.setCurrentWidget(self.video_page if is_vid else self.audio_page)
        width, height = (704, 479) if is_vid else (692, 373)
        self.setFixedSize(width + 2 * self.HALO_SIDE_GUTTER, height + self.HALO_BOTTOM_GUTTER)
        self.halo_overlay.button = self.v_play if is_vid else self.a_play
        can_step = len(pl.tracks) > 1
        self.v_wave.previous_button.setEnabled(can_step)
        self.v_wave.next_button.setEnabled(can_step)
        self.halo_overlay.update()

        self.a_title.setText(tr.display_title if tr else "Aural Player")
        self.a_artist.setText((tr.artist or "Local Media") if tr else "Drop files to play")
        self.a_cover.update()
        self.v_surface.update()
        self.a_strip.update()
        self.v_strip.update()

    def _sync_play(self, playing: bool) -> None:
        self.a_play.set_playing(playing)
        self.v_play.set_playing(playing)

    def _sync_vol(self, vol: float, muted: bool) -> None:
        self.a_knob.set_state(vol, muted)
        self.v_knob.set_state(vol, muted)

    def _sync_pos(self, el: float, du: float) -> None:
        self.a_wave.set_pos(el, du)
        self.v_wave.set_pos(el, du)
        self.a_strip.set_playback_pos(el, du)
        self.v_strip.set_playback_pos(el, du)

    def set_always_on_top(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if self.pin_btn.isChecked() != enabled:
            self.pin_btn.blockSignals(True)
            self.pin_btn.setChecked(enabled)
            self.pin_btn.blockSignals(False)
            self.pin_btn._on_toggled(enabled)
        was_vis = self.isVisible()
        pos = self.pos()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, enabled)
        if was_vis:
            self.show()
            self.move(pos)
            if enabled:
                self.raise_()
        QTimer.singleShot(60, lambda: self._apply_wayland_keep_above(enabled))

    def _apply_wayland_keep_above(self, enabled: bool) -> None:
        """KWin Wayland keepAbove script ported from Nour Multimedia's radio/mini.py."""
        if QGuiApplication.platformName() != "wayland":
            return
        try:
            from PySide6.QtDBus import QDBusConnection, QDBusInterface
            bus = QDBusConnection.sessionBus()
            if not bus.isConnected():
                return
            scripting = QDBusInterface("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", bus)
            if not scripting.isValid():
                return
            flag_js = "true" if enabled else "false"
            script = (
                "(function() {\n"
                '  var list = typeof workspace.windowList === "function" ? workspace.windowList() : (workspace.windows || []);\n'
                "  for (var i = 0; i < list.length; i++) {\n"
                '    var w = list[i]; if (w && String(w.caption).indexOf("Aural Player · Mini") !== -1) w.keepAbove = ' + flag_js + ";\n"
                "  }\n"
                "})();\n"
            )
            sp = Path(tempfile.gettempdir()) / "aural-mini-keep-above.js"
            sp.write_text(script, encoding="utf-8")
            scripting.call("unloadScript", "aural-mini-keep-above")
            scripting.call("loadScript", str(sp), "aural-mini-keep-above")
            scripting.call("start")
        except Exception:
            pass

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.halo_overlay.setGeometry(self.rect())

    # Window dragging & Escape restore & file drops
    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton and e.position().y() <= 48:
            wh = self.windowHandle()
            if wh is not None and wh.startSystemMove():
                return
            self._drag_offset = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e) -> None:
        if self._drag_offset is not None and (e.buttons() & Qt.MouseButton.LeftButton):
            self.move(e.globalPosition().toPoint() - self._drag_offset)
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton and e.position().y() <= 46:
            self.restoreRequested.emit()
            return
        super().mouseDoubleClickEvent(e)

    def keyPressEvent(self, e) -> None:
        if e.key() == Qt.Key.Key_Escape:
            self.restoreRequested.emit()
            return
        if e.key() == Qt.Key.Key_Space:
            self.engine.toggle_play_pause()
            return
        super().keyPressEvent(e)

    def dragEnterEvent(self, e) -> None:
        if _has_droppable_urls(e.mimeData()):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dropEvent(self, e) -> None:
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.filesDropped.emit(paths)
            e.acceptProposedAction()


# ===========================================================================
# FULLSCREEN VIDEO OVERLAY (Controls Visible Floating Pill vs Controls Hidden)
# ===========================================================================
class _FloatingFullscreenPill(QWidget):
    def __init__(self, engine: PlaybackEngine, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.setFixedSize(288, 92)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 8, 24, 8)
        lay.setSpacing(14)

        self.play_btn = PlayPauseRingButton(diameter=58, full_ring_mode=True)
        self.play_btn.clicked.connect(engine.toggle_play_pause)
        lay.addWidget(self.play_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self.knob = VolumeKnob(size=64)
        self.knob.changed.connect(lambda v, _d: engine.set_volume(v))
        self.knob.muteToggled.connect(engine.toggle_mute)
        lay.addWidget(self.knob, 0, Qt.AlignmentFlag.AlignVCenter)

        self.pct_lbl = QLabel("57%")
        self.pct_lbl.setFont(tabular_font(21, QFont.Weight.Normal))
        self.pct_lbl.setStyleSheet(f"color:{TEXT_PRIMARY};background:transparent;")
        lay.addWidget(self.pct_lbl, 0, Qt.AlignmentFlag.AlignVCenter)

        engine.stateChanged.connect(self.play_btn.set_playing)
        engine.volumeChanged.connect(self._sync_vol)
        self.play_btn.set_playing(engine.is_playing())
        self._sync_vol(engine.volume, engine.muted)

    def _sync_vol(self, vol: float, muted: bool) -> None:
        self.knob.set_state(vol, muted)
        self.pct_lbl.setText("0%" if muted else f"{int(round(vol * 100))}%")

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        bg = QLinearGradient(r.topLeft(), r.bottomRight())
        bg.setColorAt(0.0, QColor(44, 21, 38, 192))
        bg.setColorAt(1.0, QColor(52, 25, 42, 182))
        p.setBrush(QBrush(bg))
        p.setPen(QPen(QColor(239, 137, 181, 100), 1.2))
        p.drawRoundedRect(r, r.height() / 2.0, r.height() / 2.0)


class FullscreenVideoOverlay(QWidget):
    exitFullscreenRequested = Signal()
    trackSeekRequested = Signal(int, float)
    filesDroppedAt = Signal(list, int)

    def __init__(
        self,
        playlist_getter,
        engine: PlaybackEngine,
        art_cache: ArtworkCache,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._get_playlist = playlist_getter
        self.engine = engine
        self.art_cache = art_cache
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self.pill = _FloatingFullscreenPill(engine, self)
        self.pill.setMouseTracking(True)
        self.timeline = PlaylistTimelineCard(playlist_getter, art_cache, compact=True, parent=self, resizable=True)
        self.timeline.trackSeekRequested.connect(self.trackSeekRequested)
        self.timeline.filesDroppedAt.connect(self.filesDroppedAt)

        self._idle_timer = QTimer(self)
        self._idle_timer.setSingleShot(True)
        self._idle_timer.setInterval(2200)
        self._idle_timer.timeout.connect(self._hide_idle_controls)

        engine.videoFrameChanged.connect(lambda _img: self.update())

    def set_controls_visible(self, visible: bool) -> None:
        self.pill.setVisible(visible)
        self.timeline.setVisible(visible)
        self.setCursor(Qt.CursorShape.ArrowCursor if visible else Qt.CursorShape.BlankCursor)
        if visible:
            self._position_controls()
            self._idle_timer.start()
        else:
            self._idle_timer.stop()
        self.update()

    def _hide_idle_controls(self) -> None:
        if self.timeline.underMouse() or self.pill.underMouse():
            self._idle_timer.start()
        else:
            self.set_controls_visible(False)

    def _position_controls(self) -> None:
        margin = max(16, round(self.width() * 0.016))
        timeline_height = max(184, round(self.height() * 0.21))
        top = self.height() - margin - timeline_height
        self.timeline.setGeometry(margin, top, max(0, self.width() - 2 * margin), timeline_height)
        self.pill.move((self.width() - self.pill.width()) // 2, max(10, top - self.pill.height() - 10))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._position_controls()

    def mouseMoveEvent(self, e) -> None:
        self.set_controls_visible(True)
        super().mouseMoveEvent(e)

    def mouseDoubleClickEvent(self, e) -> None:
        if (e.button() == Qt.MouseButton.LeftButton and not self.pill.geometry().contains(e.position().toPoint())
                and not (self.timeline.isVisible() and self.timeline.geometry().contains(e.position().toPoint()))):
            self.exitFullscreenRequested.emit()
            return
        super().mouseDoubleClickEvent(e)

    def keyPressEvent(self, e) -> None:
        if e.key() in (Qt.Key.Key_Escape, Qt.Key.Key_F11):
            self.exitFullscreenRequested.emit()
            return
        if e.key() == Qt.Key.Key_Space:
            self.engine.toggle_play_pause()
            self.set_controls_visible(True)
            return
        super().keyPressEvent(e)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect())
        p.fillRect(r, QColor("#080408"))

        vimg: QImage = self.engine.latest_video_image
        if not vimg.isNull():
            scaled = vimg.scaled(
                r.size().toSize(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            p.drawImage(QPointF((r.width() - scaled.width()) / 2.0, (r.height() - scaled.height()) / 2.0), scaled)
        else:
            tr = self._get_playlist().current_track()
            pix = self.art_cache.video_poster(tr, "fullscreen")
            poster_aspect = (Qt.AspectRatioMode.IgnoreAspectRatio if tr and tr.scene_key == "echoes"
                             else Qt.AspectRatioMode.KeepAspectRatio)
            if not pix.isNull():
                scaled = pix.scaled(
                    r.size().toSize(),
                    poster_aspect,
                    Qt.TransformationMode.SmoothTransformation,
                )
                p.drawPixmap(QPointF((r.width() - scaled.width()) / 2.0, (r.height() - scaled.height()) / 2.0), scaled)
