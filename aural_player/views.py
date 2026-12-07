"""Full Desktop Window Views (1672 × 941 Reference Grid):
- NowPlayingView (Audio Cover + Ambient Glow OR 16:9 Rounded Video + Fullscreen Expand)
- PlaylistsView (Cover + Play/Add/Edit Actions + Rose-Bar Tracklist + External Drop & Internal Drag Reorder)
- SoundView (Scenic Track Backdrop + Bilingual English/Arabic + 9 Visualizers + Colour Studio + 24-Band Spline EQ)
"""
from __future__ import annotations

import sys

import math
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QBoxLayout,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QScroller,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .engine import PlaybackEngine
from .media_meta import ArtworkCache, MEDIA_EXTS, PLAYLIST_EXTS, Playlist, Track, has_arabic
from .theme import (
    BTN_BG,
    BTN_BORDER,
    BTN_HOVER,
    CARD_BG,
    CARD_BORDER,
    CRIMSON,
    CTA_BORDER,
    CTA_LEFT,
    CTA_RIGHT,
    ON_BG,
    ON_BORDER,
    PINK,
    PRESET_CURVES,
    QUICK_PRESETS,
    QUICK_THEMES,
    REST_TRACK,
    ROSE,
    ROW_ACTIVE_BAR,
    ROW_ACTIVE_LEFT,
    ROW_ACTIVE_RIGHT,
    SOUND_STYLES,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    arabic_font,
    extract_ambient_color,
    format_duration,
    signed_db,
    tabular_font,
    theme_qcolors,
    ui_font,
    with_alpha,
)
from .nour_reference.colour_studio import ColourStudio
from .visuals import draw_nour_visualizer
from .widgets import (
    AccentUnderline,
    PillButton,
    PlaybackVolumeCard,
    PlaylistTimelineCard,
    _has_droppable_urls,
)


# ===========================================================================
# 1. NOW PLAYING VIEW
# ===========================================================================
class _FullscreenExpandBtn(QAbstractButton):
    """Crisp 4-corner fullscreen icon button shown bottom-right on Now Playing Video."""
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(36, 36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Fullscreen video (F11 or double-click)")

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.underMouse():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 38))
            p.drawRoundedRect(QRectF(self.rect()), 8, 8)
        pen = QPen(QColor("#ffffff"), 2.0)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        p.setPen(pen)
        m, ln = 9.0, 6.0
        w, h = float(self.width()), float(self.height())
        # 4 L-corners
        for sx, sy, dx, dy in [
            (m, m, 1, 1), (w - m, m, -1, 1),
            (m, h - m, 1, -1), (w - m, h - m, -1, -1),
        ]:
            p.drawLine(QPointF(sx, sy), QPointF(sx + dx * ln, sy))
            p.drawLine(QPointF(sx, sy), QPointF(sx, sy + dy * ln))


class NowPlayingHeroCard(QFrame):
    fullscreenRequested = Signal()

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
        self.setObjectName("heroCard")
        self.is_video = False
        self._ui_scale = 1.0
        self.setFixedHeight(374)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self.expand_btn = _FullscreenExpandBtn(self)
        self.expand_btn.clicked.connect(self.fullscreenRequested)
        self.expand_btn.hide()

        engine.videoFrameChanged.connect(lambda _img: self.update())

    def set_ui_scale(self, scale: float) -> None:
        self._ui_scale = max(0.45, min(2.4, float(scale)))
        if self.is_video:
            self.setMinimumHeight(max(120, round(230 * self._ui_scale)))
            self.setMaximumHeight(16777215)
        else:
            self.setFixedHeight(max(170, round(374 * self._ui_scale)))
        btn_sz = max(22, round(36 * self._ui_scale))
        self.expand_btn.setFixedSize(btn_sz, btn_sz)
        self._place_expand()
        self.update()

    def sync(self) -> None:
        pl = self._get_playlist()
        tr = pl.current_track()
        is_vid = bool(tr and tr.is_video)
        if is_vid != self.is_video:
            self.is_video = is_vid
            self.expand_btn.setVisible(is_vid)
            if is_vid:
                self.setMinimumHeight(max(120, round(230 * self._ui_scale)))
                self.setMaximumHeight(16777215)
                self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            else:
                self.setFixedHeight(max(170, round(374 * self._ui_scale)))
                self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._place_expand()
        self.update()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._place_expand()

    def _place_expand(self) -> None:
        self.expand_btn.move(self.width() - self.expand_btn.width() - 26, self.height() - self.expand_btn.height() - 22)

    def mouseDoubleClickEvent(self, e) -> None:
        pl = self._get_playlist()
        tr = pl.current_track()
        if e.button() == Qt.MouseButton.LeftButton and tr and tr.is_video:
            self.fullscreenRequested.emit()
            return
        super().mouseDoubleClickEvent(e)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = QPainterPath()
        clip.addRoundedRect(r, 16, 16)
        p.save()
        p.setClipPath(clip)
        p.fillRect(r, QColor(CARD_BG))

        pl = self._get_playlist()
        tr = pl.current_track()

        if tr and tr.is_video:
            # 16:9 Rounded Video Canvas inside Hero Card
            vid_rc = r.adjusted(10.0, 10.0, -10.0, -10.0)
            vclip = QPainterPath()
            vclip.addRoundedRect(vid_rc, 12, 12)
            p.save()
            p.setClipPath(vclip)
            p.fillRect(vid_rc, QColor("#120912"))

            vimg: QImage = self.engine.latest_video_image
            if not vimg.isNull():
                scaled = vimg.scaled(
                    vid_rc.size().toSize(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                vx = vid_rc.left() + (vid_rc.width() - scaled.width()) / 2.0
                vy = vid_rc.top() + (vid_rc.height() - scaled.height()) / 2.0
                p.drawImage(QPointF(vx, vy), scaled)
            else:
                pix = self.art_cache.track_pixmap(tr, square=False)
                scaled = pix.scaled(
                    vid_rc.size().toSize(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                vx = vid_rc.left() + (vid_rc.width() - scaled.width()) / 2.0
                vy = vid_rc.top() + (vid_rc.height() - scaled.height()) / 2.0
                p.drawPixmap(QPointF(vx, vy), scaled)

            vig = QLinearGradient(vid_rc.left(), vid_rc.bottom() - 90.0, vid_rc.left(), vid_rc.bottom())
            vig.setColorAt(0.0, QColor(12, 6, 12, 0))
            vig.setColorAt(1.0, QColor(12, 6, 12, 185))
            p.fillRect(vid_rc, vig)

            p.setFont(ui_font(19, QFont.Weight.Medium))
            p.setPen(QColor("#ffffff"))
            p.drawText(
                QRectF(vid_rc.left() + 22.0, vid_rc.bottom() - 48.0, vid_rc.width() - 100.0, 32.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                tr.display_title,
            )
            p.restore()
        else:
            # Audio Hero Mode: Ambient Cover Glow + Rounded Square Cover + Typography Stack
            pix = self.art_cache.track_pixmap(tr, square=True)
            amb = extract_ambient_color(pix)

            # Warm ambient radial bloom behind text (matching board_now_playing.png x ~ 650..1050)
            bloom_c = QPointF(r.width() * 0.69, r.height() * 0.39)
            bloom = QRadialGradient(QPointF(), 1.0)
            bloom.setColorAt(0.0, with_alpha(amb.lighter(150), 0.72))
            bloom.setColorAt(0.35, with_alpha(amb, 0.46))
            bloom.setColorAt(1.0, with_alpha(amb, 0.0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(bloom))
            p.save()
            p.translate(bloom_c)
            p.scale(r.width() * 0.40, r.height() * 0.70)
            p.drawEllipse(QPointF(), 1.0, 1.0)
            p.restore()

            # Left square cover art
            cov_sz = min(340.0, r.height() - 58.0)
            cov_rc = QRectF(58.0, (r.height() - cov_sz) / 2.0, cov_sz * 1.09, cov_sz)

            # Soft warm glow around album cover
            c_glow = QRadialGradient(cov_rc.center(), cov_sz * 0.65)
            c_glow.setColorAt(0.7, with_alpha(amb, 0.28))
            c_glow.setColorAt(1.0, with_alpha(amb, 0.0))
            p.setBrush(QBrush(c_glow))
            p.drawRoundedRect(cov_rc.adjusted(-10, -10, 10, 10), 22, 22)

            c_clip = QPainterPath()
            c_clip.addRoundedRect(cov_rc, 14, 14)
            p.save()
            p.setClipPath(c_clip)
            if not pix.isNull():
                scaled = pix.scaled(
                    cov_rc.size().toSize(),
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                sx = cov_rc.left() + (cov_rc.width() - scaled.width()) / 2.0
                sy = cov_rc.top() + (cov_rc.height() - scaled.height()) / 2.0
                p.drawPixmap(QPointF(sx, sy), scaled)
            p.restore()

            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(246, 175, 102, 135), 1.4))
            p.drawRoundedRect(cov_rc, 14, 14)

            # Typography Stack
            s = self._ui_scale
            tx = cov_rc.right() + 38.0 * s
            avail_w = max(80.0, r.width() - tx - 40.0 * s)
            title_txt = tr.display_title if tr else "Drop Music to Play"
            artist_txt = (tr.artist if tr and tr.artist else "Unknown Artist") if tr else "Drag files into playlist"
            album_txt = (tr.album if tr and tr.album else pl.name) if tr else pl.name

            ty = r.height() * 0.13
            f_title = ui_font(max(18, round(53 * s)), QFont.Weight.Bold)
            p.setFont(f_title)
            p.setPen(QColor(TEXT_PRIMARY))
            p.drawText(
                QRectF(tx, ty, avail_w, 56.0 * s),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                p.fontMetrics().elidedText(title_txt, Qt.TextElideMode.ElideRight, int(avail_w)),
            )

            p.setFont(ui_font(max(13, round(31 * s)), QFont.Weight.Light))
            p.setPen(QColor(TEXT_SECONDARY))
            p.drawText(
                QRectF(tx, ty + 58.0 * s, avail_w, 36.0 * s),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                p.fontMetrics().elidedText(artist_txt, Qt.TextElideMode.ElideRight, int(avail_w)),
            )

            p.setFont(ui_font(max(11, round(24 * s)), QFont.Weight.Light))
            p.setPen(QColor(TEXT_MUTED))
            p.drawText(
                QRectF(tx, ty + 100.0 * s, avail_w, 30.0 * s),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                p.fontMetrics().elidedText(album_txt, Qt.TextElideMode.ElideRight, int(avail_w)),
            )

            # Signature Rose-to-Amber Gradient Underline Bar
            ul_rc = QRectF(tx + 2.0 * s, ty + 172.0 * s, 96.0 * s, max(2.5, 4.5 * s))
            ul_g = QLinearGradient(ul_rc.topLeft(), ul_rc.topRight())
            ul_g.setColorAt(0.0, QColor("#f45a8f"))
            ul_g.setColorAt(1.0, QColor("#ff944d"))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(ul_g))
            p.drawRoundedRect(ul_rc, 2.25, 2.25)

        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(CARD_BORDER), 1.0))
        p.drawRoundedRect(r, 16, 16)


class NowPlayingView(QWidget):
    trackSeekRequested = Signal(int, float)
    filesDroppedAt = Signal(list, int)
    fullscreenRequested = Signal()

    def __init__(
        self,
        playlist_getter,
        engine: PlaybackEngine,
        art_cache: ArtworkCache,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        self._layout = lay
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(15)

        self._top_lay = top
        self.hero = NowPlayingHeroCard(playlist_getter, engine, art_cache)
        self.hero.fullscreenRequested.connect(self.fullscreenRequested)
        top.addWidget(self.hero, 1)

        self.vol_card = PlaybackVolumeCard(engine, compact_height=False)
        top.addWidget(self.vol_card, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(top)

        self.timeline = PlaylistTimelineCard(playlist_getter, art_cache, resizable=True)
        self.timeline.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.timeline.setMinimumHeight(230)
        self.timeline.trackSeekRequested.connect(self.trackSeekRequested)
        self.timeline.filesDroppedAt.connect(self.filesDroppedAt)
        lay.addWidget(self.timeline, 1)

    def set_portrait(self, portrait: bool) -> None:
        direction = QBoxLayout.Direction.TopToBottom if portrait else QBoxLayout.Direction.LeftToRight
        self._top_lay.setDirection(direction)
        self._top_lay.setAlignment(self.vol_card, Qt.AlignmentFlag.AlignHCenter if portrait else Qt.AlignmentFlag.AlignTop)

    def set_ui_scale(self, scale: float) -> None:
        s = max(0.45, min(2.4, float(scale)))
        self._layout.setSpacing(max(6, round(16 * s)))
        self._top_lay.setSpacing(max(6, round(15 * s)))
        self.hero.set_ui_scale(s)
        self.vol_card.set_ui_scale(s)
        self.timeline.set_ui_scale(s)
        self.timeline.setMinimumHeight(max(104, round(230 * s)))

    def sync_all(self, elapsed: float, duration: float) -> None:
        was_video = self.hero.is_video
        self.hero.sync()
        if self.hero.is_video != was_video:
            self._layout.setStretch(0, 3 if self.hero.is_video else 0)
        self.timeline.sync_time(elapsed, duration)


# ===========================================================================
# 2. PLAYLISTS VIEW (with Full External File Drag & Drop + Internal Reorder)
# ===========================================================================
class _ActionIconButton(QPushButton):
    """Playlist action button ('Play playlist' primary rose CTA, 'Add files', 'Edit playlist')."""
    def __init__(self, text: str, kind: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.kind = kind
        self.setFixedHeight(48 if kind == "play" else 46)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hover = False

    def enterEvent(self, e) -> None:
        self._hover = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e) -> None:
        self._hover = False
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)

        if self.kind == "play":
            g = QLinearGradient(r.topLeft(), r.topRight())
            g.setColorAt(0.0, QColor("#eb457c" if self._hover else CTA_LEFT))
            g.setColorAt(1.0, QColor("#c43162" if self._hover else CTA_RIGHT))
            p.setBrush(QBrush(g))
            p.setPen(QPen(QColor(CTA_BORDER), 1.2))
            p.drawRoundedRect(r, 12, 12)

            # White play triangle + centered text
            p.setFont(ui_font(15, QFont.Weight.DemiBold))
            tw = p.fontMetrics().horizontalAdvance(self.text())
            start_x = (r.width() - (tw + 24.0)) / 2.0
            cy = r.center().y()
            tri = QPolygonF(
                [
                    QPointF(start_x, cy - 7.5),
                    QPointF(start_x + 13.0, cy),
                    QPointF(start_x, cy + 7.5),
                ]
            )
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#ffffff"))
            p.drawPolygon(tri)
            p.setPen(QColor("#ffffff"))
            p.drawText(
                QRectF(start_x + 22.0, r.top(), tw + 10.0, r.height()),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                self.text(),
            )
        else:
            p.setBrush(QColor(BTN_HOVER if self._hover else "#2e1a2c"))
            p.setPen(QPen(QColor(ON_BORDER if self._hover else BTN_BORDER), 1.1))
            p.drawRoundedRect(r, 12, 12)

            p.setFont(ui_font(15, QFont.Weight.Normal))
            tw = p.fontMetrics().horizontalAdvance(self.text())
            start_x = (r.width() - (tw + 28.0)) / 2.0
            cy = r.center().y()
            ic_pen = QPen(QColor(TEXT_SECONDARY), 1.6)
            ic_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            ic_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(ic_pen)
            p.setBrush(Qt.BrushStyle.NoBrush)

            if self.kind == "add":
                # Folder + plus icon matching board_playlists.png
                fx, fy = start_x, cy - 7.0
                folder = QPainterPath()
                folder.moveTo(fx, fy + 3.0)
                folder.lineTo(fx, fy + 14.0)
                folder.lineTo(fx + 17.0, fy + 14.0)
                folder.lineTo(fx + 17.0, fy + 4.0)
                folder.lineTo(fx + 8.5, fy + 4.0)
                folder.lineTo(fx + 6.5, fy + 1.5)
                folder.lineTo(fx + 1.5, fy + 1.5)
                folder.closeSubpath()
                p.drawPath(folder)
                p.drawLine(QPointF(fx + 10.5, fy + 9.0), QPointF(fx + 15.5, fy + 9.0))
                p.drawLine(QPointF(fx + 13.0, fy + 6.5), QPointF(fx + 13.0, fy + 11.5))
            elif self.kind == "edit":
                # Pencil outline icon matching board_playlists.png
                px_x, py_y = start_x + 1.0, cy + 7.0
                pen_path = QPainterPath()
                pen_path.moveTo(px_x, py_y)
                pen_path.lineTo(px_x + 4.5, py_y - 1.2)
                pen_path.lineTo(px_x + 14.5, py_y - 11.2)
                pen_path.lineTo(px_x + 11.2, py_y - 14.5)
                pen_path.lineTo(px_x + 1.2, py_y - 4.5)
                pen_path.closeSubpath()
                p.drawPath(pen_path)

            p.setPen(QColor(TEXT_PRIMARY if self._hover else TEXT_SECONDARY))
            p.drawText(
                QRectF(start_x + 27.0, r.top(), tw + 12.0, r.height()),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                self.text(),
            )


class _TrackListCanvas(QWidget):
    """Scrollable custom-painted track rows supporting:
    1) Click / Double-click / Enter to play
    2) External Drag-and-Drop of music/video/folder/M3U8 files at exact hovered row slot
    3) Internal Drag-and-Drop row reordering without interrupting playback
    4) Right-click context menu & Delete key removal
    """
    ROW_H = 68

    trackActivated = Signal(int)
    trackMoved = Signal(int, int)
    trackRemoved = Signal(int)
    trackDetailsRequested = Signal(int)
    filesDroppedAt = Signal(list, int)

    def __init__(self, playlist_getter, art_cache: ArtworkCache, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._get_playlist = playlist_getter
        self.art_cache = art_cache
        self.selected_row = -1
        self._hover_row = -1
        self._drag_src_row: int | None = None
        self._drag_start_pos: QPointF | None = None
        self._dragging_internal = False
        self._drop_slot: int | None = None

        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sync_height(self) -> None:
        pl = self._get_playlist()
        h = max(320, len(pl.tracks) * self.ROW_H + 8)
        self.setMinimumHeight(h)
        self.update()

    def _row_at_y(self, y: float) -> int:
        pl = self._get_playlist()
        if not pl.tracks:
            return -1
        idx = int(y // self.ROW_H)
        return max(0, min(len(pl.tracks) - 1, idx))

    def _slot_at_y(self, y: float) -> int:
        pl = self._get_playlist()
        if not pl.tracks:
            return 0
        slot = int((y + self.ROW_H * 0.5) // self.ROW_H)
        return max(0, min(len(pl.tracks), slot))

    def mousePressEvent(self, e) -> None:
        pl = self._get_playlist()
        if not pl.tracks:
            return
        row = self._row_at_y(e.position().y())
        self.selected_row = row
        if e.button() == Qt.MouseButton.LeftButton and row >= 0:
            self._drag_src_row = row
            self._drag_start_pos = e.position()
            self._dragging_internal = False
        self.update()

    def mouseMoveEvent(self, e) -> None:
        if self._drag_src_row is not None and (e.buttons() & Qt.MouseButton.LeftButton) and self._drag_start_pos is not None:
            if (e.position() - self._drag_start_pos).manhattanLength() > 10:
                self._dragging_internal = True
                self._drop_slot = self._slot_at_y(e.position().y())
                self.update()
                return
        hr = self._row_at_y(e.position().y())
        if hr != self._hover_row:
            self._hover_row = hr
            self.update()

    def mouseReleaseEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            if self._dragging_internal and self._drag_src_row is not None and self._drop_slot is not None:
                src = self._drag_src_row
                dst = self._drop_slot
                if dst > src:
                    dst -= 1
                pl = self._get_playlist()
                if pl.tracks and 0 <= dst < len(pl.tracks) and dst != src:
                    self.trackMoved.emit(src, dst)
            elif self._drag_src_row is not None and self._drag_src_row >= 0:
                self.trackActivated.emit(self._drag_src_row)
        self._drag_src_row = None
        self._drag_start_pos = None
        self._dragging_internal = False
        self._drop_slot = None
        self.update()

    def leaveEvent(self, _e) -> None:
        self._hover_row = -1
        if not self._dragging_internal:
            self._drop_slot = None
        self.update()

    def contextMenuEvent(self, e) -> None:
        pl = self._get_playlist()
        if not pl.tracks:
            return
        row = self._row_at_y(e.pos().y())
        if row < 0:
            return
        self.selected_row = row
        menu = QMenu(self)
        menu.setStyleSheet(
            f"QMenu{{background:#2b1829;color:{TEXT_PRIMARY};border:1px solid {ON_BORDER};border-radius:10px;padding:6px;}}"
            f"QMenu::item{{padding:6px 18px;border-radius:6px;}}"
            f"QMenu::item:selected{{background:{ON_BG};color:white;}}"
        )
        act_play = menu.addAction("▶  Play track")
        act_details = menu.addAction("Edit song details…")
        act_up = menu.addAction("↑  Move up")
        act_dn = menu.addAction("↓  Move down")
        menu.addSeparator()
        act_rm = menu.addAction("✕  Remove from playlist")
        act_up.setEnabled(row > 0)
        act_dn.setEnabled(row < len(pl.tracks) - 1)
        chosen = menu.exec(e.globalPos())
        if chosen is act_play:
            self.trackActivated.emit(row)
        elif chosen is act_details:
            self.trackDetailsRequested.emit(row)
        elif chosen is act_up:
            self.trackMoved.emit(row, row - 1)
        elif chosen is act_dn:
            self.trackMoved.emit(row, row + 1)
        elif chosen is act_rm:
            self.trackRemoved.emit(row)

    def keyPressEvent(self, e) -> None:
        pl = self._get_playlist()
        if e.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and 0 <= self.selected_row < len(pl.tracks):
            self.trackRemoved.emit(self.selected_row)
            return
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and 0 <= self.selected_row < len(pl.tracks):
            self.trackActivated.emit(self.selected_row)
            return
        super().keyPressEvent(e)

    # ---- External File / Folder / M3U8 Drag-and-Drop -------------------------
    def dragEnterEvent(self, e) -> None:
        if _has_droppable_urls(e.mimeData()):
            self._drop_slot = self._slot_at_y(e.position().y())
            e.acceptProposedAction()
            self.update()
        else:
            e.ignore()

    def dragMoveEvent(self, e) -> None:
        if _has_droppable_urls(e.mimeData()):
            self._drop_slot = self._slot_at_y(e.position().y())
            e.acceptProposedAction()
            self.update()
        else:
            e.ignore()

    def dragLeaveEvent(self, _e) -> None:
        self._drop_slot = None
        self.update()

    def dropEvent(self, e) -> None:
        slot = self._slot_at_y(e.position().y())
        self._drop_slot = None
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.filesDroppedAt.emit(paths, slot)
            e.acceptProposedAction()
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        pl = self._get_playlist()
        w = float(self.width())
        if not pl.tracks:
            box = QRectF(8.0, 12.0, w - 16.0, self.height() - 24.0)
            p.setPen(QPen(QColor(ON_BORDER if self._drop_slot is not None else BTN_BORDER), 1.4, Qt.PenStyle.DashLine))
            p.setBrush(QColor(255, 110, 160, 18 if self._drop_slot is not None else 6))
            p.drawRoundedRect(box, 12, 12)
            p.setFont(ui_font(15, QFont.Weight.Medium))
            p.setPen(QColor(TEXT_SECONDARY))
            p.drawText(
                box,
                Qt.AlignmentFlag.AlignCenter,
                "Drag & drop music files, folders, or .m3u8 playlists here\nor click 'Add files'",
            )
            return

        for idx, tr in enumerate(pl.tracks):
            y = idx * self.ROW_H + 2.0
            row_rc = QRectF(4.0, y, w - 10.0, self.ROW_H - 4.0)
            is_active = idx == pl.current_index
            is_hover = idx == self._hover_row
            is_timeline_hover = idx == self.property("timelineHoveredRow")

            if is_active:
                rg = QLinearGradient(row_rc.topLeft(), row_rc.topRight())
                rg.setColorAt(0.0, QColor(ROW_ACTIVE_LEFT))
                rg.setColorAt(0.65, QColor("#521e38"))
                rg.setColorAt(1.0, QColor(ROW_ACTIVE_RIGHT))
                p.setBrush(QBrush(rg))
                p.setPen(QPen(QColor(239, 137, 181, 95), 1.1))
                p.drawRoundedRect(row_rc, 12, 12)

                # Left 5px vertical neon-rose bar (matching board_playlists.png!)
                bar_rc = QRectF(row_rc.left() + 8.0, row_rc.top() + 11.0, 4.8, row_rc.height() - 22.0)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(255, 71, 120, 90))
                p.drawRoundedRect(bar_rc.adjusted(-2, -2, 2, 2), 4, 4)
                p.setBrush(QColor(ROW_ACTIVE_BAR))
                p.drawRoundedRect(bar_rc, 2.4, 2.4)
            else:
                if is_hover or is_timeline_hover:
                    p.setPen(QPen(QColor(239, 137, 181, 145), 1.2) if is_timeline_hover else Qt.PenStyle.NoPen)
                    p.setBrush(QColor(239, 137, 181, 42) if is_timeline_hover else QColor(255, 255, 255, 14))
                    p.drawRoundedRect(row_rc, 10, 10)
                if idx < len(pl.tracks) - 1 and (idx + 1) != pl.current_index:
                    p.setPen(QPen(QColor(255, 255, 255, 16), 1.0))
                    p.drawLine(
                        QPointF(row_rc.left() + 22.0, row_rc.bottom() + 2.0),
                        QPointF(row_rc.right() - 10.0, row_rc.bottom() + 2.0),
                    )

            # Landscape rounded thumbnail (78 × 48 px)
            th_rc = QRectF(row_rc.left() + 24.0, row_rc.center().y() - 24.0, 78.0, 48.0)
            th_clip = QPainterPath()
            th_clip.addRoundedRect(th_rc, 8, 8)
            p.save()
            p.setClipPath(th_clip)
            pix = self.art_cache.track_pixmap(tr, square=False)
            if not pix.isNull():
                scaled = pix.scaled(
                    th_rc.size().toSize(),
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                sx = th_rc.left() + (th_rc.width() - scaled.width()) / 2.0
                sy = th_rc.top() + (th_rc.height() - scaled.height()) / 2.0
                p.drawPixmap(QPointF(sx, sy), scaled)
            p.restore()
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255, 34), 1.0))
            p.drawRoundedRect(th_rc, 8, 8)

            # Title & Artist
            tx = th_rc.right() + 20.0
            dur_w = 72.0
            avail_w = max(80.0, row_rc.right() - tx - dur_w - 16.0)
            p.setFont(ui_font(16, QFont.Weight.DemiBold))
            p.setPen(QColor("#ffffff" if is_active else TEXT_PRIMARY))
            p.drawText(
                QRectF(tx, row_rc.top() + 9.0, avail_w, 24.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                p.fontMetrics().elidedText(tr.display_title, Qt.TextElideMode.ElideRight, int(avail_w)),
            )

            p.setFont(ui_font(13, QFont.Weight.Normal))
            p.setPen(QColor(TEXT_SECONDARY if is_active else TEXT_MUTED))
            artist_disp = tr.artist or ("Video" if tr.is_video else "Local Audio")
            p.drawText(
                QRectF(tx, row_rc.top() + 33.0, avail_w, 20.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                p.fontMetrics().elidedText(artist_disp, Qt.TextElideMode.ElideRight, int(avail_w)),
            )

            # Right-aligned tabular duration
            p.setFont(tabular_font(17, QFont.Weight.Normal))
            p.setPen(QColor("#ffffff" if is_active else TEXT_SECONDARY))
            p.drawText(
                QRectF(row_rc.right() - dur_w - 14.0, row_rc.top(), dur_w, row_rc.height()),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                format_duration(tr.duration),
            )

        # Glowing insertion beam during external file drop OR internal drag reorder
        if self._drop_slot is not None:
            line_y = max(3.0, min(float(len(pl.tracks) * self.ROW_H), self._drop_slot * self.ROW_H + 1.0))
            p.setPen(QPen(QColor(255, 71, 120, 110), 6.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(14.0, line_y), QPointF(w - 14.0, line_y))
            p.setPen(QPen(QColor("#ffd678"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(14.0, line_y), QPointF(w - 14.0, line_y))


class _PlaylistCoverWidget(QWidget):
    def __init__(self, playlist_getter, art_cache: ArtworkCache, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._get_playlist = playlist_getter
        self.art_cache = art_cache
        self.setFixedSize(276, 286)

    def sync(self) -> None:
        track = self._get_playlist().current_track()
        if track is None:
            self.setToolTip("")
        else:
            self.setToolTip("\n".join(dict.fromkeys(filter(None, (
                track.display_title, track.artist, track.arabic_title, track.arabic_artist,
                Path(track.path).name,
            )))))
        self.update()

    def _paint_details(self, painter: QPainter, rect: QRectF, track: Track) -> None:
        english = tuple(text for text in (track.display_title, track.artist) if text and not has_arabic(text))
        arabic = tuple(filter(None, (
            track.arabic_title or (track.display_title if has_arabic(track.display_title) else ""),
            track.arabic_artist or (track.artist if has_arabic(track.artist) else ""),
        )))
        rows = len(english) + len(arabic)
        if not rows:
            return
        start = rect.bottom() - 12 - rows * 25
        shade = QLinearGradient(rect.left(), start - 27, rect.left(), rect.bottom())
        shade.setColorAt(0, QColor(15, 7, 16, 0))
        shade.setColorAt(0.42, QColor(15, 7, 16, 224))
        shade.setColorAt(1, QColor(15, 7, 16, 248))
        painter.fillRect(QRectF(rect.left(), start - 27, rect.width(), rect.bottom() - start + 27), shade)
        for texts, right_to_left in ((english, False), (arabic, True)):
            for index, text in enumerate(texts):
                size = 20 if index == 0 else 16
                weight = QFont.Weight.DemiBold if index == 0 else QFont.Weight.Normal
                painter.setFont(arabic_font(size, weight) if right_to_left else ui_font(size, weight))
                painter.setPen(QColor(TEXT_PRIMARY if index == 0 else TEXT_SECONDARY))
                width = rect.width() - 28
                value = painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(width))
                alignment = Qt.AlignmentFlag.AlignRight if right_to_left else Qt.AlignmentFlag.AlignLeft
                painter.drawText(QRectF(rect.left() + 14, start, width, 25),
                                 alignment | Qt.AlignmentFlag.AlignVCenter, value)
                start += 25

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rc = QRectF(self.rect()).adjusted(2.0, 2.0, -2.0, -2.0)
        clip = QPainterPath()
        clip.addRoundedRect(rc, 14, 14)
        p.save()
        p.setClipPath(clip)
        playlist = self._get_playlist()
        track = playlist.current_track()
        pix = self.art_cache.track_pixmap(track) if track else self.art_cache.playlist_pixmap(playlist)
        p.fillRect(rc, QColor("#1b101b"))
        image_rect = QRectF(rc)
        if track and track.is_video:
            image_rect.setHeight(rc.height() - 90.0)
        if not pix.isNull():
            scaled = pix.scaled(
                image_rect.size().toSize(),
                Qt.AspectRatioMode.KeepAspectRatio if track and track.is_video
                else Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            sx = image_rect.left() + (image_rect.width() - scaled.width()) / 2.0
            sy = image_rect.top() + (image_rect.height() - scaled.height()) / 2.0
            p.drawPixmap(QPointF(sx, sy), scaled)
        if track:
            self._paint_details(p, rc, track)
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(246, 165, 110, 130), 1.4))
        p.drawRoundedRect(rc, 14, 14)


class PlaylistsView(QWidget):
    playPlaylistRequested = Signal()
    addFilesRequested = Signal()
    trackActivated = Signal(int)
    trackMoved = Signal(int, int)
    trackRemoved = Signal(int)
    trackDetailsRequested = Signal(int)
    filesDroppedAt = Signal(list, int)
    trackSeekRequested = Signal(int, float)
    playlistActionRequested = Signal(str)  # "rename", "new", "open_m3u", "save_m3u", "clear", "cover"

    def __init__(
        self,
        playlist_getter,
        engine: PlaybackEngine,
        art_cache: ArtworkCache,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._get_playlist = playlist_getter

        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(16)

        self._top_lay = QHBoxLayout()
        self._top_lay.setContentsMargins(0, 0, 0, 0)
        self._top_lay.setSpacing(15)

        # Top-left Playlists Card
        self.card = QFrame()
        self.card.setObjectName("playlistsCard")
        self.card.setFixedHeight(374)
        self.card.setStyleSheet(
            f"QFrame#playlistsCard{{background:{CARD_BG};border:1px solid {CARD_BORDER};border-radius:16px;}}"
        )
        self._card_lay = QHBoxLayout(self.card)
        self._card_lay.setContentsMargins(24, 19, 20, 19)
        self._card_lay.setSpacing(24)

        # Left column: Playlist Cover
        self.cover_w = _PlaylistCoverWidget(playlist_getter, art_cache)
        self._portrait = False
        heading = QHBoxLayout()
        heading.setSpacing(12)
        self._card_lay.addLayout(heading)
        heading.addWidget(self.cover_w, 0, Qt.AlignmentFlag.AlignVCenter)

        # Middle column: Title + Underline + Play playlist / Add files / Edit playlist
        self._mid_lay = QVBoxLayout()
        self._mid_lay.setContentsMargins(0, 25, 0, 14)
        self._mid_lay.setSpacing(14)
        self.pl_title = QLabel("Amber Hours")
        self.pl_title.setFont(ui_font(35, QFont.Weight.Bold))
        self.pl_title.setStyleSheet(f"color:{TEXT_PRIMARY};background:transparent;")
        self._mid_lay.addWidget(self.pl_title)
        self.pl_underline = AccentUnderline(width=86, height=4)
        self._mid_lay.addWidget(self.pl_underline)
        self._mid_lay.addSpacing(12)

        self.btn_play = _ActionIconButton("Play playlist", "play")
        self.btn_play.setFixedWidth(252)
        self.btn_play.clicked.connect(self.playPlaylistRequested)
        self._mid_lay.addWidget(self.btn_play)

        self.btn_add = _ActionIconButton("Add files", "add")
        self.btn_add.setFixedWidth(252)
        self.btn_add.clicked.connect(self.addFilesRequested)
        self._mid_lay.addWidget(self.btn_add)

        self.btn_edit = _ActionIconButton("Edit playlist", "edit")
        self.btn_edit.setFixedWidth(252)
        self.btn_edit.clicked.connect(self._open_edit_menu)
        self._mid_lay.addWidget(self.btn_edit)
        self._mid_lay.addStretch(1)
        heading.addLayout(self._mid_lay, 1)

        # Right column: Scrollable Tracklist with Drag & Drop
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet(
            "QScrollArea{background:transparent;border:none;}"
            "QScrollBar:vertical{background:transparent;width:6px;margin:4px 0;}"
            f"QScrollBar::handle:vertical{{background:#5a3b55;border-radius:3px;min-height:30px;}}"
            "QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}"
            "QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:transparent;}"
        )
        self.scroll.viewport().setStyleSheet("background:transparent;")

        self.track_list = _TrackListCanvas(playlist_getter, art_cache)
        self.track_list.trackActivated.connect(self.trackActivated)
        self.track_list.trackMoved.connect(self.trackMoved)
        self.track_list.trackRemoved.connect(self.trackRemoved)
        self.track_list.trackDetailsRequested.connect(self.trackDetailsRequested)
        self.track_list.filesDroppedAt.connect(self.filesDroppedAt)
        self.scroll.setWidget(self.track_list)
        self._card_lay.addWidget(self.scroll, 1)

        self._top_lay.addWidget(self.card, 1)

        self.vol_card = PlaybackVolumeCard(engine, compact_height=False)
        self._top_lay.addWidget(self.vol_card, 0, Qt.AlignmentFlag.AlignTop)
        self._lay.addLayout(self._top_lay)

        self.timeline = PlaylistTimelineCard(playlist_getter, art_cache, compact=False)
        self.timeline.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.timeline.setMinimumHeight(230)
        self.timeline.setMaximumHeight(340)
        self.timeline.trackSeekRequested.connect(self.trackSeekRequested)
        self.timeline.trackHovered.connect(self._reveal_timeline_track)
        self.timeline.filesDroppedAt.connect(self.filesDroppedAt)
        self._lay.addWidget(self.timeline, 1)

    def _reveal_timeline_track(self, index: int) -> None:
        self.track_list.setProperty("timelineHoveredRow", index)
        self.track_list.update()
        if 0 <= index < len(self._get_playlist().tracks):
            height = self.track_list.ROW_H
            self.scroll.ensureVisible(0, round((index + 0.5) * height), 0, round(height / 2))

    def set_portrait(self, portrait: bool) -> None:
        direction = QBoxLayout.Direction.TopToBottom if portrait else QBoxLayout.Direction.LeftToRight
        self._top_lay.setDirection(direction)
        self._top_lay.setAlignment(self.vol_card, Qt.AlignmentFlag.AlignHCenter if portrait else Qt.AlignmentFlag.AlignTop)
        self._card_lay.setDirection(direction)
        self._portrait = portrait

    def set_ui_scale(self, scale: float) -> None:
        s = max(0.45, min(2.4, float(scale)))
        self._lay.setSpacing(max(6, round(16 * s)))
        self._top_lay.setSpacing(max(6, round(15 * s)))
        if self._portrait:
            self.card.setMinimumHeight(260)
            self.card.setMaximumHeight(16777215)
            self.scroll.setMinimumHeight(110)
        else:
            self.scroll.setMinimumHeight(0)
            self.card.setFixedHeight(max(170, round(374 * s)))
        self._card_lay.setContentsMargins(
            max(10, round(24 * s)), max(8, round(19 * s)), max(10, round(20 * s)), max(8, round(19 * s))
        )
        self._card_lay.setSpacing(max(8, round(24 * s)))
        self.cover_w.setFixedSize(max(110, round(276 * s)), max(114, round(286 * s)))
        self._mid_lay.setContentsMargins(0, max(8, round(25 * s)), 0, max(6, round(14 * s)))
        self._mid_lay.setSpacing(max(5, round(14 * s)))
        self.pl_title.setFont(ui_font(max(14, round(35 * s)), QFont.Weight.Bold))
        self.pl_underline.setFixedSize(max(40, round(86 * s)), max(2, round(4 * s)))
        btn_w = max(120, round(252 * s))
        self.btn_play.setFixedSize(btn_w, max(24, round(48 * s)))
        self.btn_add.setFixedSize(btn_w, max(23, round(46 * s)))
        self.btn_edit.setFixedSize(btn_w, max(23, round(46 * s)))
        self.vol_card.set_ui_scale(s)
        self.timeline.set_ui_scale(s)
        self.timeline.setMinimumHeight(max(104, round(230 * s)))
        self.timeline.setMaximumHeight(max(180, round(340 * max(1.0, s))))

    def _open_edit_menu(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(
            f"QMenu{{background:#2b1829;color:{TEXT_PRIMARY};border:1px solid {ON_BORDER};border-radius:12px;padding:8px;}}"
            "QMenu::item{padding:7px 20px;border-radius:7px;font-size:13px;}"
            f"QMenu::item:selected{{background:{ON_BG};color:white;}}"
        )
        actions = [
            ("Rename playlist…", "rename"),
            ("Choose playlist cover…", "cover"),
            ("sep", ""),
            ("Open M3U / M3U8 playlist…", "open_m3u"),
            ("Save playlist as M3U8…", "save_m3u"),
            ("sep", ""),
            ("New empty playlist", "new"),
            ("Clear all tracks", "clear"),
        ]
        mapping = {}
        for label_txt, code in actions:
            if label_txt == "sep":
                menu.addSeparator()
            else:
                mapping[menu.addAction(label_txt)] = code
        chosen = menu.exec(self.btn_edit.mapToGlobal(QPoint(0, self.btn_edit.height() + 4)))
        if chosen in mapping:
            self.playlistActionRequested.emit(mapping[chosen])

    def reveal_track(self, index: int) -> None:
        row_height = self.track_list.ROW_H
        self.scroll.ensureVisible(0, index * row_height + row_height // 2, 0, row_height // 2)

    def sync_all(self, elapsed: float, duration: float) -> None:
        pl = self._get_playlist()
        self.pl_title.setText(pl.name)
        self.cover_w.sync()
        self.track_list.sync_height()
        self.timeline.sync_time(elapsed, duration)


# ===========================================================================
# 3. SOUND VIEW (Scenic Track Backdrop + Bilingual + 9 Styles + 24-Band EQ)
# ===========================================================================
class SoundBannerCard(QFrame):
    """Top-left Sound visualizer banner with darkened track backdrop + English left & Arabic right."""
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
        self.style_key = "stars"
        self.theme_key = "gold"
        self.light_key = "amber"
        self.setFixedHeight(207)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        engine.metersUpdated.connect(self.update)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        clip = QPainterPath()
        clip.addRoundedRect(r, 16, 16)
        p.save()
        p.setClipPath(clip)
        p.fillRect(r, QColor("#241423"))

        pl = self._get_playlist()
        tr = pl.current_track()

        # Scenic track cover backdrop at ~28% opacity with warm center horizon
        pix = self.art_cache.track_pixmap(tr, square=False)
        if not pix.isNull():
            p.save()
            p.setOpacity(0.17)
            scaled = pix.scaled(
                r.size().toSize(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            sx = r.left() + (r.width() - scaled.width()) / 2.0
            sy = r.top() + (r.height() - scaled.height()) / 2.0
            p.drawPixmap(QPointF(sx, sy), scaled)
            p.restore()

        # Soft edge vignette so left/right typography pops cleanly
        vig = QLinearGradient(r.topLeft(), r.topRight())
        vig.setColorAt(0.0, QColor(28, 15, 27, 165))
        vig.setColorAt(0.35, QColor(28, 15, 27, 55))
        vig.setColorAt(0.65, QColor(28, 15, 27, 55))
        vig.setColorAt(1.0, QColor(28, 15, 27, 165))
        p.fillRect(r, vig)

        # Live Nour Sound Visualizer across full banner
        p.save()
        p.translate(14.0, 10.0)
        draw_nour_visualizer(
            p,
            self.style_key,
            r.width() - 28.0,
            r.height() - 20.0,
            self.engine.frame,
            list(self.engine.history),
            theme_key=self.theme_key,
            light_key=self.light_key,
        )
        p.restore()

        # Overlay titles (hidden only when analog VU dials fill the center if desired, kept crisp otherwise)
        if tr is not None and self.style_key != "vu":
            # Readability dark pools behind left & right text
            for pool_cx in (r.width() * 0.20, r.width() * 0.80):
                pool = QRadialGradient(QPointF(pool_cx, r.height() * 0.48), 220.0)
                pool.setColorAt(0.0, QColor(20, 10, 20, 115))
                pool.setColorAt(1.0, QColor(20, 10, 20, 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(pool))
                p.drawEllipse(QPointF(pool_cx, r.height() * 0.48), 220.0, 85.0)

            pad_x = 104.0
            half_w = r.width() * 0.44

            # Left: English / Original Title & Artist
            p.setFont(ui_font(33, QFont.Weight.DemiBold))
            p.setPen(QColor(TEXT_PRIMARY))
            p.drawText(
                QRectF(pad_x, r.height() * 0.27, half_w, 44.0),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                p.fontMetrics().elidedText(tr.display_title, Qt.TextElideMode.ElideRight, int(half_w)),
            )
            if tr.artist:
                p.setFont(ui_font(22, QFont.Weight.Light))
                p.setPen(QColor("#d9b9cc"))
                p.drawText(
                    QRectF(pad_x, r.height() * 0.50, half_w, 34.0),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    p.fontMetrics().elidedText(tr.artist, Qt.TextElideMode.ElideRight, int(half_w)),
                )

            # Right: Bilingual Arabic Mirror (Right-Aligned)
            ar_t = tr.arabic_title
            ar_a = tr.arabic_artist
            if ar_t:
                p.setFont(arabic_font(35, QFont.Weight.Bold))
                p.setPen(QColor(TEXT_PRIMARY))
                p.drawText(
                    QRectF(r.width() - pad_x - half_w, r.height() * 0.24, half_w, 50.0),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    ar_t,
                )
            if ar_a:
                p.setFont(arabic_font(23, QFont.Weight.Normal))
                p.setPen(QColor("#d9b9cc"))
                p.drawText(
                    QRectF(r.width() - pad_x - half_w, r.height() * 0.51, half_w, 36.0),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    ar_a,
                )

        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(CARD_BORDER), 1.0))
        p.drawRoundedRect(r, 16, 16)


class _ColourSwatchDot(QAbstractButton):
    def __init__(self, theme_key: str, size: int = 23, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.theme_key = theme_key
        self.active = False
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_active(self, active: bool) -> None:
        if self.active != bool(active):
            self.active = bool(active)
            self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c1, _, c3, _ = theme_qcolors(self.theme_key)
        r = QRectF(2.0, 2.0, self.width() - 4.0, self.height() - 4.0)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0.0, c1)
        g.setColorAt(1.0, c3)
        p.setBrush(QBrush(g))
        p.setPen(QPen(QColor("#ffffff") if self.active else QColor(BTN_BORDER), 2.0 if self.active else 1.2))
        p.drawEllipse(r)


class _SplineEqCanvas(QWidget):
    """Preamp + 24-Band Spline Equalizer matching board_sound.png pixel-for-pixel."""
    def __init__(self, engine: PlaybackEngine, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self._drag_mode: str | None = None  # "preamp" or "band"
        self.setMinimumHeight(184)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        engine.eqChanged.connect(self.update)

    def _layout_metrics(self) -> tuple[float, float, float, float, float]:
        w, h = float(self.width()), float(self.height())
        preamp_cx = 58.0
        bands_left = 148.0
        bands_right = w - 24.0
        col_w = (bands_right - bands_left) / 24.0
        top_y = 40.0
        bot_y = h - 16.0
        return preamp_cx, bands_left, col_w, top_y, bot_y

    def _val_to_y(self, db: float, top_y: float, bot_y: float) -> float:
        mid = (top_y + bot_y) / 2.0
        half = (bot_y - top_y) / 2.0 - 8.0
        clamped = max(-12.0, min(12.0, db))
        return mid - (clamped / 12.0) * half

    def _y_to_val(self, y: float, top_y: float, bot_y: float) -> float:
        mid = (top_y + bot_y) / 2.0
        half = max(12.0, (bot_y - top_y) / 2.0 - 8.0)
        raw = ((mid - y) / half) * 12.0
        return round(max(-12.0, min(12.0, raw)) * 2.0) / 2.0

    def _band_index_at(self, x: float, bands_left: float, col_w: float) -> int:
        idx = int((x - bands_left) / max(1.0, col_w))
        return max(0, min(23, idx))

    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            return
        pre_cx, b_left, col_w, top_y, bot_y = self._layout_metrics()
        if e.position().x() < b_left - 20.0:
            self._drag_mode = "preamp"
            self.engine.set_preamp(self._y_to_val(e.position().y(), top_y, bot_y))
        else:
            self._drag_mode = "band"
            idx = self._band_index_at(e.position().x(), b_left, col_w)
            self.engine.set_band_gain(idx, self._y_to_val(e.position().y(), top_y, bot_y))

    def mouseMoveEvent(self, e) -> None:
        if not (e.buttons() & Qt.MouseButton.LeftButton) or self._drag_mode is None:
            return
        _, b_left, col_w, top_y, bot_y = self._layout_metrics()
        val = self._y_to_val(e.position().y(), top_y, bot_y)
        if self._drag_mode == "preamp":
            self.engine.set_preamp(val)
        else:
            idx = self._band_index_at(e.position().x(), b_left, col_w)
            self.engine.set_band_gain(idx, val)

    def mouseReleaseEvent(self, _e) -> None:
        self._drag_mode = None

    def mouseDoubleClickEvent(self, e) -> None:
        _, b_left, col_w, _, _ = self._layout_metrics()
        if e.position().x() < b_left - 20.0:
            self.engine.set_preamp(0.0)
        else:
            idx = self._band_index_at(e.position().x(), b_left, col_w)
            self.engine.set_band_gain(idx, 0.0)

    def _draw_glowing_node(self, p: QPainter, pt: QPointF) -> None:
        halo = QRadialGradient(pt, 14.0)
        halo.setColorAt(0.0, QColor(255, 82, 132, 175))
        halo.setColorAt(0.5, QColor(255, 82, 132, 65))
        halo.setColorAt(1.0, QColor(255, 82, 132, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(halo))
        p.drawEllipse(pt, 14.0, 14.0)

        p.setBrush(QColor("#fff2f6"))
        p.setPen(QPen(QColor(CRIMSON), 2.0))
        p.drawEllipse(pt, 5.2, 5.2)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        pre_cx, b_left, col_w, top_y, bot_y = self._layout_metrics()
        mid_y = (top_y + bot_y) / 2.0

        # ---- Left Column: Preamp ("Preamp" / "-6.5 dB" + Vertical Slider) ----
        p.setFont(ui_font(13, QFont.Weight.Normal))
        p.setPen(QColor(TEXT_SECONDARY))
        p.drawText(QRectF(8.0, 0.0, 100.0, 18.0), Qt.AlignmentFlag.AlignCenter, "Preamp")

        p.setFont(tabular_font(13, QFont.Weight.Medium))
        p.setPen(QColor(ROSE))
        pre_txt = f"{signed_db(self.engine.preamp_db)} dB"
        p.drawText(QRectF(4.0, 18.0, 108.0, 18.0), Qt.AlignmentFlag.AlignCenter, pre_txt)

        # Preamp track stem
        stem_top = top_y + 12.0
        stem_bot = bot_y - 4.0
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#4a2d44"))
        p.drawRoundedRect(QRectF(pre_cx - 2.2, stem_top, 4.4, stem_bot - stem_top), 2.2, 2.2)

        pre_y = self._val_to_y(self.engine.preamp_db, top_y, bot_y)
        self._draw_glowing_node(p, QPointF(pre_cx, pre_y))

        # Subtle vertical divider between Preamp and 24-band array
        div_x = b_left - 24.0
        p.setPen(QPen(QColor(255, 255, 255, 18), 1.0))
        p.drawLine(QPointF(div_x, top_y), QPointF(div_x, bot_y))

        # ---- Right Area: 24-Band Spline Equalizer ----
        gains = self.engine.eq_gains
        n = len(gains)

        # Horizontal 0 dB center axis
        x_first = b_left + 0.5 * col_w
        x_last = b_left + (n - 0.5) * col_w
        p.setPen(QPen(QColor(255, 255, 255, 34), 1.0))
        p.drawLine(QPointF(x_first - 14.0, mid_y), QPointF(x_last + 14.0, mid_y))

        pts: list[QPointF] = []
        p.setFont(tabular_font(12, QFont.Weight.Normal))
        for i, g in enumerate(gains):
            cx = b_left + (i + 0.5) * col_w
            cy = self._val_to_y(g, top_y, bot_y)
            pts.append(QPointF(cx, cy))

            # Vertical slider stem
            p.setPen(QPen(QColor(255, 255, 255, 36), 1.1))
            p.drawLine(QPointF(cx, top_y + 8.0), QPointF(cx, bot_y - 2.0))

            # Top signed dB label above every band
            p.setPen(QColor(TEXT_SECONDARY if abs(g) > 0.05 else TEXT_MUTED))
            p.drawText(
                QRectF(cx - col_w / 2.0 - 4.0, 6.0, col_w + 8.0, 20.0),
                Qt.AlignmentFlag.AlignCenter,
                signed_db(g),
            )

        # Smooth cosine-interpolated spline path across all 24 band nodes
        if len(pts) >= 2:
            spline = QPainterPath(pts[0])
            sub_steps = 6
            for i in range(len(pts) - 1):
                p0, p1 = pts[i], pts[i + 1]
                for s in range(1, sub_steps + 1):
                    u = s / sub_steps
                    wgt = (1.0 - math.cos(math.pi * u)) * 0.5
                    ix = p0.x() + (p1.x() - p0.x()) * u
                    iy = p0.y() + (p1.y() - p0.y()) * wgt
                    spline.lineTo(QPointF(ix, iy))

            # Soft rose glow under spline + crisp rose spline stroke
            glow_pen = QPen(QColor(244, 90, 143, 68), 6.0)
            glow_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(glow_pen)
            p.drawPath(spline)

            line_pen = QPen(QColor("#ff6e9c"), 2.1)
            line_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(line_pen)
            p.drawPath(spline)

        for pt in pts:
            self._draw_glowing_node(p, pt)


class SoundView(QWidget):
    trackSeekRequested = Signal(int, float)
    filesDroppedAt = Signal(list, int)
    soundPrefsChanged = Signal(str, str, str)  # style, theme, custom_hex

    def __init__(
        self,
        playlist_getter,
        engine: PlaybackEngine,
        art_cache: ArtworkCache,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine
        self._portrait = False
        self._control_rows: list[QScrollArea] = []
        self.custom_colour_hex = "#fff45a8f"
        self.recent_colours: list[str] = []

        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(12)

        # Row 1: Visualizer Banner + Playback Volume Card
        self._top_lay = QHBoxLayout()
        self._top_lay.setContentsMargins(0, 0, 0, 0)
        self._top_lay.setSpacing(15)

        self.banner = SoundBannerCard(playlist_getter, engine, art_cache)
        self._top_lay.addWidget(self.banner, 1)

        self.vol_card = PlaybackVolumeCard(engine, compact_height=True)
        self._top_lay.addWidget(self.vol_card, 0, Qt.AlignmentFlag.AlignTop)
        self._lay.addLayout(self._top_lay)

        # Row 2: 9 Visualizer Style Pills (left) + 6 Colour Swatches & '+' Button (right)
        self._strip_lay = QHBoxLayout()
        self._strip_lay.setContentsMargins(4, 2, 4, 2)
        self._strip_lay.setSpacing(8)

        self.style_btns: dict[str, PillButton] = {}
        for key, label_txt in SOUND_STYLES:
            b = PillButton(label_txt, px=12, pad=(14, 5), radius=13, active=(key == "stars"))
            b.clicked.connect(lambda _=False, k=key: self.set_style(k))
            self.style_btns[key] = b
            self._strip_lay.addWidget(b)

        self._strip_lay.addStretch(1)

        self.swatch_dots: dict[str, _ColourSwatchDot] = {}
        for tkey in QUICK_THEMES:
            dot = _ColourSwatchDot(tkey, size=23)
            dot.set_active(tkey == "gold")
            dot.clicked.connect(lambda _=False, k=tkey: self.set_theme(k))
            self.swatch_dots[tkey] = dot
            self._strip_lay.addWidget(dot)

        self.custom_dot = _ColourSwatchDot("custom", size=23)
        self.custom_dot.hide()
        self.custom_dot.clicked.connect(lambda: self.set_theme("custom"))
        self._strip_lay.addWidget(self.custom_dot)

        self.plus_btn = QPushButton("+")
        self.plus_btn.setFixedSize(25, 25)
        self.plus_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.plus_btn.setToolTip("Open Colour Studio")
        self.plus_btn.setFont(ui_font(15, QFont.Weight.Medium))
        self.plus_btn.setStyleSheet(
            f"QPushButton{{background:{BTN_BG};color:{TEXT_PRIMARY};border:1px solid {BTN_BORDER};border-radius:12px;}}"
            f"QPushButton:hover{{background:{ON_BG};border-color:{ON_BORDER};}}"
        )
        self.plus_btn.clicked.connect(self._open_colour_studio)
        self._strip_lay.addWidget(self.plus_btn)
        self._add_controls_row(self._lay, self._strip_lay)

        # Row 3: 24-Band EQ Card
        self.eq_card = QFrame()
        self.eq_card.setObjectName("eqCard")
        self.eq_card.setFixedHeight(232)
        self.eq_card.setStyleSheet(
            f"QFrame#eqCard{{background:{CARD_BG};border:1px solid {CARD_BORDER};border-radius:16px;}}"
        )
        self._eq_lay = QVBoxLayout(self.eq_card)
        self._eq_lay.setContentsMargins(20, 14, 20, 12)
        self._eq_lay.setSpacing(6)

        eq_head = QHBoxLayout()
        eq_head.setSpacing(8)
        self.eq_lbl = QLabel("24-band EQ" if engine.supports_live_eq else "EQ unavailable with Windows audio output")
        self.eq_lbl.setFont(ui_font(19, QFont.Weight.DemiBold))
        self.eq_lbl.setStyleSheet(f"color:{TEXT_PRIMARY};background:transparent;")
        eq_head.addWidget(self.eq_lbl)
        eq_head.addStretch(1)

        self.preset_btns: dict[str, PillButton] = {}
        for pname in QUICK_PRESETS:
            pb = PillButton(pname, px=13, pad=(18, 5), radius=13, active=(pname == engine.preset_name))
            pb.clicked.connect(lambda _=False, n=pname: self._pick_preset(n))
            pb.setEnabled(engine.supports_live_eq)
            self.preset_btns[pname] = pb
            eq_head.addWidget(pb)
        self._add_controls_row(self._eq_lay, eq_head)

        self.eq_canvas = _SplineEqCanvas(engine)
        self.eq_canvas.setEnabled(engine.supports_live_eq)
        self._eq_lay.addWidget(self.eq_canvas, 1)
        self._lay.addWidget(self.eq_card)

        # Row 4: Compact Playlist Timeline Card
        self.timeline = PlaylistTimelineCard(playlist_getter, art_cache, compact=True)
        self.timeline.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.timeline.trackSeekRequested.connect(self.trackSeekRequested)
        self.timeline.filesDroppedAt.connect(self.filesDroppedAt)
        self._lay.addWidget(self.timeline, 1)

        engine.eqChanged.connect(self._sync_preset_pills)

    def _add_controls_row(self, parent: QVBoxLayout, row: QHBoxLayout) -> None:
        if sys.platform != "android":
            parent.addLayout(row)
            return
        contents = QWidget()
        contents.setLayout(row)
        scroll = QScrollArea()
        scroll.setWidget(contents)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; }")
        scroll.viewport().setStyleSheet("background: transparent;")
        scroll.setFixedHeight(28)
        self._control_rows.append(scroll)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        QScroller.grabGesture(scroll.viewport(), QScroller.ScrollerGestureType.TouchGesture)
        parent.addWidget(scroll)

    def set_portrait(self, portrait: bool) -> None:
        self._portrait = portrait
        for row in self._control_rows:
            row.setFixedHeight(40 if portrait else 28)
        direction = QBoxLayout.Direction.TopToBottom if portrait else QBoxLayout.Direction.LeftToRight
        self._top_lay.setDirection(direction)
        self._top_lay.setAlignment(self.vol_card, Qt.AlignmentFlag.AlignHCenter if portrait else Qt.AlignmentFlag.AlignTop)

    def set_ui_scale(self, scale: float) -> None:
        s = max(0.45, min(2.4, float(scale)))
        self._lay.setSpacing(max(5, round(12 * s)))
        self._top_lay.setSpacing(max(6, round(15 * s)))
        self.banner.setFixedHeight(max(105, round(207 * s)))
        self.vol_card.set_ui_scale(s)
        self._strip_lay.setSpacing(max(3, round(8 * s)))
        style_font = ui_font(max(8, round(12 * s)), QFont.Weight.Medium)
        for b in self.style_btns.values():
            b.setFont(style_font)
        dot_sz = max(14, round(23 * s))
        for d in self.swatch_dots.values():
            d.setFixedSize(dot_sz, dot_sz)
        self.custom_dot.setFixedSize(dot_sz, dot_sz)
        plus_sz = max(16, round(25 * s))
        self.plus_btn.setFixedSize(plus_sz, plus_sz)
        self.plus_btn.setFont(ui_font(max(10, round(15 * s)), QFont.Weight.Medium))
        self.eq_card.setFixedHeight(max(155 if self._portrait else 116, round(232 * s)))
        self._eq_lay.setContentsMargins(
            max(8, round(20 * s)), max(6, round(14 * s)), max(8, round(20 * s)), max(5, round(12 * s))
        )
        self.eq_lbl.setFont(ui_font(max(11, round(19 * s)), QFont.Weight.DemiBold))
        preset_font = ui_font(max(8, round(13 * s)), QFont.Weight.Medium)
        for pb in self.preset_btns.values():
            pb.setFont(preset_font)
        self.eq_canvas.setMinimumHeight(max(82, round(184 * s)))
        self.timeline.set_ui_scale(s)

    def set_style(self, style_key: str) -> None:
        self.banner.style_key = style_key
        for k, b in self.style_btns.items():
            b.set_active(k == style_key)
        self.banner.update()
        self.soundPrefsChanged.emit(self.banner.style_key, self.banner.theme_key, self.custom_colour_hex)

    def set_theme(self, theme_key: str) -> None:
        self.banner.theme_key = theme_key
        for k, d in self.swatch_dots.items():
            d.set_active(k == theme_key)
        self.custom_dot.set_active(theme_key == "custom")
        self.custom_dot.setVisible(theme_key == "custom" or bool(self.recent_colours))
        self.banner.update()
        self.soundPrefsChanged.emit(self.banner.style_key, self.banner.theme_key, self.custom_colour_hex)

    def _open_colour_studio(self) -> None:
        dlg = ColourStudio(self.window(), self.custom_colour_hex, self.recent_colours)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_hex:
            self.custom_colour_hex = dlg.result_hex
            set_custom_theme(self.custom_colour_hex)
            if dlg.result_hex not in self.recent_colours:
                self.recent_colours.insert(0, dlg.result_hex)
                self.recent_colours = self.recent_colours[:8]
            self.custom_dot.update()
            self.set_theme("custom")
        else:
            set_custom_theme(self.custom_colour_hex)

    def _pick_preset(self, name: str) -> None:
        if name == "Custom":
            self.engine.set_eq_preset("Custom", self.engine.custom_preamp, self.engine.custom_gains)
        elif name in PRESET_CURVES:
            pre, gains = PRESET_CURVES[name]
            self.engine.set_eq_preset(name, pre, gains)

    def _sync_preset_pills(self) -> None:
        for name, b in self.preset_btns.items():
            b.set_active(name == self.engine.preset_name)

    def sync_all(self, elapsed: float, duration: float) -> None:
        self.banner.update()
        self._sync_preset_pills()
        self.timeline.sync_time(elapsed, duration)
