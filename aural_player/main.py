"""Main Frameless Desktop Shell (1672 × 941 Reference Grid), Global Drag-and-Drop into
Current Playlist, Mode Switching (Full / Mini / Fullscreen Video), Session Persistence,
and Deterministic --snapshot Mode."""
from __future__ import annotations

import argparse
from concurrent.futures import CancelledError, ThreadPoolExecutor
import json
import os
import sys
from pathlib import Path
from threading import Event

from PySide6.QtCore import QEvent, QPoint, QRectF, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QRegion,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLineEdit,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLayout,
    QMenu,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import APP_NAME, VERSION
from .engine import PlaybackEngine
from .media_meta import (
    ASSETS_DIR,
    ArtworkCache,
    BilingualMirror,
    MEDIA_EXTS,
    MediaProber,
    PLAYLIST_EXTS,
    Playlist,
    Track,
    build_starter_playlist,
    expand_dropped_paths,
    parse_m3u,
    write_m3u8,
)
from .modes import FullscreenVideoOverlay, MiniPlayerWindow, _BrandMark, _WinChromeBtn
from .theme import (
    HEADER_BG,
    ON_BG,
    ON_BORDER,
    SHELL_BORDER,
    SHELL_MID,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    set_custom_theme,
    ui_font,
)
from .views import NowPlayingView, PlaylistsView, SoundView
from .widgets import FramelessResizeHandles, TransportBar, _has_droppable_urls


class _HeaderNavBtn(QPushButton):
    """Top navigation pill ('Now Playing' | 'Playlists' | 'Sound')."""
    def __init__(self, text: str, active: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._active = active
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(ui_font(14, QFont.Weight.Medium))
        self.setFixedHeight(34)
        self._restyle()

    def set_active(self, active: bool) -> None:
        if self._active != bool(active):
            self._active = bool(active)
            self._restyle()

    def _restyle(self) -> None:
        if self._active:
            self.setStyleSheet(
                f"QPushButton{{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #b42d5e,stop:1 #872047);"
                f"color:#ffffff;border:1px solid {ON_BORDER};border-radius:10px;padding:0 20px;}}"
                "QPushButton:hover{background:#c43468;}"
            )
        else:
            self.setStyleSheet(
                f"QPushButton{{background:transparent;color:{TEXT_SECONDARY};border:1px solid transparent;"
                "border-radius:10px;padding:0 20px;}"
                "QPushButton:hover{background:rgba(255,255,255,0.06);color:#ffffff;}"
            )


class _RightClickSquareBtn(_WinChromeBtn):
    """Maximize on left-click; Enter Mini Mode on right-click (plus Ctrl+M)."""
    rightClicked = Signal = None  # handled via mousePressEvent

    def __init__(self, on_left, on_right, parent: QWidget | None = None) -> None:
        super().__init__("square", 30, parent)
        self._on_left = on_left
        self._on_right = on_right
        self.setToolTip("Maximize / Restore (Right-click or Ctrl+M for Mini Mode)")
        self.clicked.connect(self._on_left)

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.RightButton:
            self._on_right()
            return
        super().mousePressEvent(e)


class AuralPlayerWindow(QWidget):
    def __init__(
        self,
        data_dir: Path | None = None,
        cli_files: list[str] | None = None,
        demo_visuals: bool = False,
        online_arabic: bool = False,
    ) -> None:
        super().__init__()
        self.data_dir = Path(
            data_dir
            or Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)) / "aural-player"
        )
        self.cache_dir = Path(
            QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation)
        ) / "aural-player"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.session_path = self.data_dir / "session.json"
        self.song_details_path = self.data_dir / "song-details.json"
        self.song_details = self._read_song_details()

        self.setWindowTitle(APP_NAME)
        icon_svg = ASSETS_DIR / "icon.svg"
        if icon_svg.is_file():
            self.setWindowIcon(QIcon(str(icon_svg)))

        self.setWindowFlags(self.windowFlags() | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAcceptDrops(True)

        screen = QApplication.primaryScreen().availableGeometry() if QApplication.primaryScreen() else None
        init_w = min(1672, screen.width() - 32) if screen else 1672
        init_h = min(941, screen.height() - 32) if screen else 941
        self.resize(init_w, init_h)
        if sys.platform != "android":
            self.setMinimumSize(640, 420)
        self._ui_scale = 0.0
        self._portrait = False
        self._folder_import_cancel: Event | None = None

        # Core Models & Services
        self.art_cache = ArtworkCache(self.cache_dir / "thumbs")
        self.prober = MediaProber(self.cache_dir / "thumbs", self)
        self.prober.trackProbed.connect(self._on_track_probed)
        self.bilingual = BilingualMirror(self.cache_dir / "arabic_cache.json", online=online_arabic, parent=self)
        self.bilingual.resolved.connect(self._on_arabic_resolved)

        self.engine = PlaybackEngine(demo_visuals=demo_visuals, parent=self)
        self.engine.positionChanged.connect(self._on_position_changed)
        self.engine.trackFinished.connect(self._advance_next_track)

        self.playlist = build_starter_playlist(self.data_dir / "starter_media")
        self.mini_win: MiniPlayerWindow | None = None
        self._mini_on_top = True
        self._was_maximized_before_fs = False
        self._in_fullscreen = False
        self._drag_offset: QPoint | None = None
        self._drop_hover_active = False

        # ---- Outer Rounded Shell ----
        outer = QVBoxLayout(self)
        if sys.platform == "android":
            outer.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.shell = QFrame()
        self.shell.setObjectName("auralShell")
        self.shell.setStyleSheet(
            f"QFrame#auralShell{{background:{SHELL_MID};border:1px solid {SHELL_BORDER};border-radius:19px;}}"
        )
        outer.addWidget(self.shell)

        self.shell_stack = QStackedWidget(self.shell)
        if sys.platform == "android":
            self.shell_stack.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        shell_lay = QVBoxLayout(self.shell)
        shell_lay.setContentsMargins(0, 0, 0, 0)
        shell_lay.setSpacing(0)
        shell_lay.addWidget(self.shell_stack)

        # Page 0 of shell_stack: Normal Full Window Chrome
        self.normal_root = QWidget()
        n_lay = QVBoxLayout(self.normal_root)
        n_lay.setContentsMargins(0, 0, 0, 0)
        n_lay.setSpacing(0)

        # ---- Top Header Bar (56px) ----
        self.header = QFrame()
        self.header.setFixedHeight(56)
        self.header.setStyleSheet(
            f"QFrame{{background:{HEADER_BG};border:none;border-top-left-radius:18px;border-top-right-radius:18px;}}"
        )
        self._header_lay = QHBoxLayout(self.header)
        self._header_lay.setContentsMargins(20, 0, 16, 0)
        self._header_lay.setSpacing(10)

        self._brand_mark = _BrandMark(28, 20)
        self._header_lay.addWidget(self._brand_mark)
        self._brand_lbl = QLabel(APP_NAME)
        self._brand_lbl.setFont(ui_font(19, QFont.Weight.DemiBold))
        self._brand_lbl.setStyleSheet(f"color:{TEXT_PRIMARY};background:transparent;")
        self._header_lay.addWidget(self._brand_lbl)
        self._header_lay.addStretch(1)

        self._nav_widgets = []
        self.nav_btns: dict[str, _HeaderNavBtn] = {}
        nav_items = [("now", "Now Playing"), ("playlists", "Playlists"), ("sound", "Sound")]
        for idx, (key, title_txt) in enumerate(nav_items):
            btn = _HeaderNavBtn(title_txt, active=(key == "now"))
            btn.clicked.connect(lambda _=False, k=key: self.switch_tab(k))
            self.nav_btns[key] = btn
            self._header_lay.addWidget(btn)
            self._nav_widgets.append(btn)
            if idx < len(nav_items) - 1:
                div = QFrame()
                div.setFixedSize(1, 16)
                div.setStyleSheet("background:#55354c;")
                self._header_lay.addWidget(div)
                self._nav_widgets.append(div)

        self._header_lay.addStretch(1)
        # Balance right side width so center tabs sit optically centered
        self._header_lay.addSpacing(46)

        self.mini_btn = QPushButton("Mini")
        self.mini_btn.setFont(ui_font(14, QFont.Weight.Medium))
        self.mini_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.mini_btn.setToolTip("Enter Mini Mode (Ctrl+M)")
        self.mini_btn.setStyleSheet(
            f"QPushButton{{color:{TEXT_SECONDARY};background:transparent;border:0;padding:5px 9px;}}"
            "QPushButton:hover{color:white;background:#472940;border-radius:7px;}"
        )
        self.mini_btn.clicked.connect(self.enter_mini_mode)
        self._header_lay.addWidget(self.mini_btn)

        self._btn_min = _WinChromeBtn("minimize", 30)
        self._btn_min.setToolTip("Minimize")
        self._btn_min.clicked.connect(self.showMinimized)
        self._header_lay.addWidget(self._btn_min)

        self._btn_max = _RightClickSquareBtn(self._toggle_maximize, self.enter_mini_mode)
        self._header_lay.addWidget(self._btn_max)

        self._btn_close = _WinChromeBtn("close", 30)
        self._btn_close.setToolTip("Close")
        self._btn_close.clicked.connect(self.close)
        self._header_lay.addWidget(self._btn_close)

        self.header.installEventFilter(self)
        n_lay.addWidget(self.header)
        self._portrait_nav = QWidget()
        self._portrait_nav_lay = QHBoxLayout(self._portrait_nav)
        self._portrait_nav_lay.setContentsMargins(8, 0, 8, 0)
        self._portrait_nav_lay.addStretch()
        self._portrait_nav_lay.addStretch()
        self._portrait_nav.hide()
        n_lay.addWidget(self._portrait_nav)

        # ---- Main Content Area (Views Stack + Persistent Bottom Transport Bar) ----
        content_wrap = QWidget()
        self._content_lay = QVBoxLayout(content_wrap)
        self._content_lay.setContentsMargins(15, 2, 15, 15)
        self._content_lay.setSpacing(15)

        self.views_stack = QStackedWidget()
        if sys.platform == "android":
            self.views_stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        playlist_getter = lambda: self.playlist

        self.now_view = NowPlayingView(playlist_getter, self.engine, self.art_cache)
        self.playlists_view = PlaylistsView(playlist_getter, self.engine, self.art_cache)
        self.sound_view = SoundView(playlist_getter, self.engine, self.art_cache)

        self.views = {
            "now": self.now_view,
            "playlists": self.playlists_view,
            "sound": self.sound_view,
        }
        for vw in self.views.values():
            self.views_stack.addWidget(vw)
        self._content_lay.addWidget(self.views_stack, 1)

        self.transport = TransportBar(self.engine)
        self.transport.trackStepRequested.connect(self._skip_track)
        self._content_lay.addWidget(self.transport)
        n_lay.addWidget(content_wrap, 1)

        self.shell_stack.addWidget(self.normal_root)

        # Page 1 of shell_stack: Fullscreen Video Overlay
        self.fullscreen_view = FullscreenVideoOverlay(playlist_getter, self.engine, self.art_cache)
        self.fullscreen_view.exitFullscreenRequested.connect(self.exit_fullscreen)
        self.shell_stack.addWidget(self.fullscreen_view)

        # ---- Connect View Signals ----
        for vw in (self.now_view, self.playlists_view, self.sound_view, self.fullscreen_view):
            vw.trackSeekRequested.connect(self.seek_track_and_position)
            vw.filesDroppedAt.connect(self.insert_dropped_files)
            self.engine.stateChanged.connect(vw.timeline.strip.set_artwork_playing)

        self.now_view.fullscreenRequested.connect(self.enter_fullscreen)
        self.playlists_view.playPlaylistRequested.connect(self.play_from_start)
        self.playlists_view.addFilesRequested.connect(self.open_add_files_dialog)
        self.playlists_view.trackActivated.connect(lambda idx: self.play_track_at(idx, auto_play=True))
        self.playlists_view.trackMoved.connect(self._on_track_moved)
        self.playlists_view.trackRemoved.connect(self._on_track_removed)
        self.playlists_view.trackDetailsRequested.connect(self._edit_song_details)
        self.playlists_view.playlistActionRequested.connect(self._handle_playlist_action)

        # ---- Keyboard Shortcuts ----
        shortcuts = [
            ("Space", self.engine.toggle_play_pause),
            ("Ctrl+1", lambda: self.switch_tab("now")),
            ("Ctrl+2", lambda: self.switch_tab("playlists")),
            ("Ctrl+3", lambda: self.switch_tab("sound")),
            ("Ctrl+O", self.open_add_files_dialog),
            ("Ctrl+M", self.toggle_mini_mode),
            ("F11", self.toggle_fullscreen),
            ("Escape", self.exit_fullscreen),
            ("M", self.engine.toggle_mute),
            ("Left", lambda: self.engine.seek_seconds(self.engine.position_seconds() - 5.0)),
            ("Right", lambda: self.engine.seek_seconds(self.engine.position_seconds() + 5.0)),
        ]
        for seq, cb in shortcuts:
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(cb)

        self.active_tab = "now"
        self._load_session()
        for track in self.playlist.tracks:
            self._apply_song_details(track)
        if not demo_visuals:
            self.prober.refresh_dark_video_covers(self.playlist.tracks)
        self.transport.waveModeChanged.connect(self._save_session)
        self.engine.outputChanged.connect(self._save_session)

        if cli_files:
            self.insert_dropped_files(cli_files, index=len(self.playlist.tracks), play_first=True)
        else:
            tr = self.playlist.current_track()
            if tr is not None:
                self.bilingual.resolve_for_track(tr)
                self.engine.load_file(tr.path, nominal_duration=tr.duration, auto_play=False)
                if not demo_visuals:
                    # Cue at 0:00 ready for Space/Play; in snapshot mode caller sets exact 2:14
                    self.engine.seek_seconds(0.0)

        self.switch_tab(self.active_tab)
        if sys.platform != "android":
            self._resize_handles = FramelessResizeHandles(self, edge=8, corner=14)
        self._apply_ui_scale()
        self._sync_all_views()

    # ---- Navigation & Mode Switching -----------------------------------------
    def switch_tab(self, tab_key: str) -> None:
        if tab_key not in self.views:
            return
        if tab_key != self.active_tab:
            self.transport.close_mode_popup()
        self.active_tab = tab_key
        for k, btn in self.nav_btns.items():
            btn.set_active(k == tab_key)
        self.views_stack.setCurrentWidget(self.views[tab_key])
        self._sync_all_views()

    def _ensure_mini_window(self) -> MiniPlayerWindow:
        if self.mini_win is None:
            self.mini_win = MiniPlayerWindow(
                lambda: self.playlist,
                self.engine,
                self.art_cache,
                always_on_top=self._mini_on_top,
            )
            self.mini_win.restoreRequested.connect(self.exit_mini_mode)
            self.mini_win.closeRequested.connect(self.close)
            self.mini_win.trackSeekRequested.connect(self.seek_track_and_position)
            self.mini_win.trackStepRequested.connect(self._skip_track)
            self.mini_win.filesDropped.connect(lambda paths: self.insert_dropped_files(paths, None))
            self.mini_win.filesDroppedAt.connect(self.insert_dropped_files)
            self.mini_win.pin_btn.toggled.connect(self._on_mini_pin_changed)
        return self.mini_win

    def _on_mini_pin_changed(self, checked: bool) -> None:
        self._mini_on_top = bool(checked)

    def enter_mini_mode(self) -> None:
        if self._in_fullscreen:
            self.exit_fullscreen()
        mini = self._ensure_mini_window()
        mini.sync_mode_and_meta()
        self.hide()
        mini.show()
        mini.raise_()
        mini.activateWindow()

    def exit_mini_mode(self) -> None:
        if self.mini_win is not None:
            self.mini_win.hide()
        self.show()
        self.raise_()
        self.activateWindow()
        self._sync_all_views()

    def toggle_mini_mode(self) -> None:
        if self.mini_win is not None and self.mini_win.isVisible():
            self.exit_mini_mode()
        else:
            self.enter_mini_mode()

    def enter_fullscreen(self) -> None:
        if self._in_fullscreen:
            return
        self._in_fullscreen = True
        self._was_maximized_before_fs = self.isMaximized()
        self.shell.setStyleSheet("QFrame#auralShell{background:#080408;border:none;border-radius:0px;}")
        self.clearMask()
        self.shell_stack.setCurrentWidget(self.fullscreen_view)
        self.fullscreen_view.set_controls_visible(True)
        self._sync_all_views()
        self.showFullScreen()
        self.fullscreen_view.setFocus()

    def exit_fullscreen(self) -> None:
        if not self._in_fullscreen:
            return
        self._in_fullscreen = False
        self.shell.setStyleSheet(
            f"QFrame#auralShell{{background:{SHELL_MID};border:1px solid {SHELL_BORDER};border-radius:19px;}}"
        )
        self.shell_stack.setCurrentWidget(self.normal_root)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        if self._was_maximized_before_fs or sys.platform == "android":
            self.showMaximized()
        else:
            self.showNormal()
        self._update_window_mask()
        self._sync_all_views()

    def toggle_fullscreen(self) -> None:
        if self._in_fullscreen:
            self.exit_fullscreen()
        else:
            self.enter_fullscreen()

    def _toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    # ---- Playlist, Playback & Drag-and-Drop Operations -----------------------
    def play_track_at(self, index: int, auto_play: bool = True, start_sec: float = 0.0) -> None:
        if not (0 <= index < len(self.playlist.tracks)):
            return
        self.playlist.current_index = index
        tr = self.playlist.tracks[index]
        self.bilingual.resolve_for_track(tr)
        self.engine.load_file(tr.path, nominal_duration=tr.duration, auto_play=auto_play, start_sec=start_sec)
        self._sync_all_views()
        if self.mini_win is not None and self.mini_win.isVisible():
            self.mini_win.sync_mode_and_meta()
        self._save_session()

    def seek_track_and_position(self, index: int, target_sec: float) -> None:
        if index != self.playlist.current_index:
            was_playing = self.engine.is_playing()
            self.play_track_at(index, auto_play=was_playing, start_sec=target_sec)
        else:
            self.engine.seek_seconds(target_sec)

    def play_from_start(self) -> None:
        if not self.playlist.tracks:
            self.open_add_files_dialog()
            return
        idx = self.playlist.current_index if 0 <= self.playlist.current_index < len(self.playlist.tracks) else 0
        self.play_track_at(idx, auto_play=True)

    def _skip_track(self, direction: int) -> None:
        count = len(self.playlist.tracks)
        if count < 2:
            return
        index = (self.playlist.current_index + direction) % count
        self.play_track_at(index, auto_play=self.engine.is_playing())
        self._save_session()

    def _advance_next_track(self) -> None:
        if not self.playlist.tracks:
            return
        nxt = (self.playlist.current_index + 1) % len(self.playlist.tracks)
        self.play_track_at(nxt, auto_play=True)

    def insert_dropped_files(
        self,
        raw_paths: list[str],
        index: int | None = None,
        play_first: bool = False,
    ) -> int:
        """Insert or append dropped local audio/video files, folders, or M3U8 playlists
        directly into the current playlist without interrupting active playback."""
        return self._insert_tracks(expand_dropped_paths(raw_paths), index, play_first)

    def _insert_tracks(self, new_tracks: list[Track], index: int | None = None, play_first: bool = False) -> int:
        if not new_tracks:
            return 0

        was_empty = len(self.playlist.tracks) == 0
        ins_idx = len(self.playlist.tracks) if index is None else max(0, min(len(self.playlist.tracks), int(index)))
        for offset, tr in enumerate(new_tracks):
            self._apply_song_details(tr)
            self.playlist.tracks.insert(ins_idx + offset, tr)

        if was_empty:
            self.playlist.current_index = 0
        elif ins_idx <= self.playlist.current_index:
            self.playlist.current_index += len(new_tracks)

        self.prober.probe_tracks(new_tracks)
        for tr in new_tracks:
            self.bilingual.resolve_for_track(tr)

        if was_empty or play_first:
            self.play_track_at(ins_idx if play_first else 0, auto_play=True)
        else:
            self._sync_all_views()
            if self.mini_win is not None and self.mini_win.isVisible():
                self.mini_win.sync_mode_and_meta()
        self._save_session()
        return len(new_tracks)

    def _on_track_moved(self, src_idx: int, dst_idx: int) -> None:
        if self.playlist.move_track(src_idx, dst_idx):
            self._sync_all_views()
            if self.mini_win is not None and self.mini_win.isVisible():
                self.mini_win.sync_mode_and_meta()
            self._save_session()

    def _on_track_removed(self, idx: int) -> None:
        removing_active = idx == self.playlist.current_index
        if self.playlist.remove_track(idx):
            if not self.playlist.tracks:
                self.engine.stop()
            elif removing_active:
                tr = self.playlist.current_track()
                if tr:
                    self.engine.load_file(tr.path, nominal_duration=tr.duration, auto_play=False)
            self._sync_all_views()
            if self.mini_win is not None and self.mini_win.isVisible():
                self.mini_win.sync_mode_and_meta()
            self._save_session()

    def _read_song_details(self) -> dict:
        try:
            details = json.loads(self.song_details_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return details if isinstance(details, dict) else {}

    def _apply_song_details(self, track: Track) -> None:
        details = self.song_details.get(track.path)
        if not isinstance(details, dict):
            return
        for field in ("title", "artist", "arabic_title", "arabic_artist"):
            if isinstance(details.get(field), str):
                setattr(track, field, details[field])

    def _edit_song_details(self, index: int) -> None:
        if not 0 <= index < len(self.playlist.tracks):
            return
        track = self.playlist.tracks[index]
        dialog = QDialog(self)
        dialog.setWindowTitle("Edit song details")
        form = QFormLayout(dialog)
        fields = {}
        for key, label in (("title", "Song title"), ("artist", "Artist"),
                           ("arabic_title", "Arabic song title"), ("arabic_artist", "Arabic artist")):
            value = getattr(track, key)
            if key == "title" and track.display_title != track.title:
                value = ""
            fields[key] = QLineEdit(value)
            form.addRow(label, fields[key])
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        details = self._read_song_details()
        details[track.path] = {key: field.text().strip() for key, field in fields.items()}
        try:
            temporary = self.song_details_path.with_suffix(".tmp")
            temporary.write_text(json.dumps(details, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(self.song_details_path)
        except OSError as error:
            QMessageBox.warning(self, "Edit song details", str(error))
            return
        self.song_details = details
        for entry in self.playlist.tracks:
            if entry.path == track.path:
                self._apply_song_details(entry)
        self._sync_all_views()
        if self.mini_win is not None:
            self.mini_win.sync_mode_and_meta()
        self._save_session()

    def _on_track_probed(self, path: str) -> None:
        for tr in self.playlist.tracks:
            if tr.path == path:
                self._apply_song_details(tr)
                self.art_cache.invalidate(tr)
                self.bilingual.resolve_for_track(tr)
        cur = self.playlist.current_track()
        if cur and cur.path == path:
            self.engine._nominal_duration = cur.duration
        self._sync_all_views()
        if self.mini_win is not None and self.mini_win.isVisible():
            self.mini_win.sync_mode_and_meta()
        self._save_session()

    def _on_arabic_resolved(self, path: str, ar_title: str, ar_artist: str) -> None:
        changed = False
        for tr in self.playlist.tracks:
            if tr.path == path:
                if ar_title:
                    tr.arabic_title = ar_title
                    changed = True
                if ar_artist:
                    tr.arabic_artist = ar_artist
                    changed = True
        if changed:
            self.playlists_view.cover_w.sync()
            self.sound_view.banner.update()

    def _pick_files(self, title: str, types: str, *, multiple: bool = False) -> list[str]:
        if sys.platform != "android":
            options = QFileDialog.Option.DontUseNativeDialog
            if multiple:
                files, _ = QFileDialog.getOpenFileNames(self, title, str(Path.home()), types, options=options)
                return files
            file, _ = QFileDialog.getOpenFileName(self, title, str(Path.home()), types, options=options)
            return [file] if file else []

        from .android_media import import_document

        if multiple:
            urls, _ = QFileDialog.getOpenFileUrls(self, title, QUrl(), types)
        else:
            url, _ = QFileDialog.getOpenFileUrl(self, title, QUrl(), types)
            urls = [] if url.isEmpty() else [url]
        files = []
        for url in urls:
            try:
                files.append(str(import_document(url, self.data_dir / "imported_media")))
            except OSError as error:
                QMessageBox.warning(self, title, str(error))
        return files

    def _import_android_media_folder(self, collect, completed) -> None:
        from .android_media import import_folder

        if self._folder_import_cancel is not None:
            return
        url = QFileDialog.getExistingDirectoryUrl(self, "Choose a media folder", QUrl())
        if url.isEmpty():
            return

        cancel = Event()
        self._folder_import_cancel = cancel
        library = self.data_dir / "imported_media"
        dialog = QProgressDialog("Importing music folder…", "Cancel", 0, 0, self)
        dialog.setWindowTitle("Aural Player")
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.setMinimumDuration(0)
        dialog.canceled.connect(cancel.set)
        dialog.show()
        worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="aural-folder")

        def read_folder():
            folder = import_folder(url, library, MEDIA_EXTS | PLAYLIST_EXTS, cancel)
            if cancel.is_set():
                raise CancelledError()
            return collect(folder)

        future = worker.submit(read_folder)
        worker.shutdown(wait=False)
        timer = QTimer(dialog)

        def check_finished() -> None:
            if not future.done():
                return
            timer.stop()
            self._folder_import_cancel = None
            dialog.hide()
            dialog.deleteLater()
            if cancel.is_set():
                return
            try:
                tracks = future.result()
            except CancelledError:
                return
            except Exception as error:
                QMessageBox.warning(self, "Add media folder", str(error))
                return
            completed(tracks)

        timer.timeout.connect(check_finished)
        timer.start(100)

    def _add_picked_tracks(self, tracks: list[Track]) -> None:
        first_added = len(self.playlist.tracks)
        if self._insert_tracks(tracks):
            self.switch_tab("playlists")
            self.playlists_view.reveal_track(first_added)
        else:
            QMessageBox.information(self, "Add files", "No supported local media was found in the selection.")

    def open_add_files_dialog(self) -> None:
        exts = " ".join(f"*{e}" for e in sorted(MEDIA_EXTS | PLAYLIST_EXTS))
        if sys.platform == "linux":
            documents_path = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
            documents = Path(documents_path) if documents_path else Path.home() / "Documents"
            start = next(
                (directory for name in ("MYVIDEOS", "My Videos")
                 if (directory := documents / name).is_dir()),
                documents,
            )
            files, _ = QFileDialog.getOpenFileNames(
                self, "Add Music, Video, or Playlist Files", str(start),
                f"Media & Playlists ({exts});;All Files (*)",
                options=QFileDialog.Option.DontUseNativeDialog,
            )
            if files:
                self._add_picked_tracks(expand_dropped_paths(files))
            return
        if sys.platform == "android":
            choice = QMessageBox(self)
            choice.setWindowTitle("Add media")
            choice.setText("Choose files or a folder")
            files_button = choice.addButton("Files", QMessageBox.ButtonRole.ActionRole)
            folder_button = choice.addButton("Folder", QMessageBox.ButtonRole.ActionRole)
            choice.addButton(QMessageBox.StandardButton.Cancel)
            choice.exec()
            if choice.clickedButton() is folder_button:
                self._import_android_media_folder(lambda folder: expand_dropped_paths([folder]), self._add_picked_tracks)
                return
            elif choice.clickedButton() is files_button:
                files = self._pick_files("Add Music, Video, or Playlist Files",
                                         f"Media & Playlists ({exts});;All Files (*)", multiple=True)
            else:
                return
        else:
            files = self._pick_files("Add Music, Video, or Playlist Files",
                                     f"Media & Playlists ({exts});;All Files (*)", multiple=True)
        if files:
            self._add_picked_tracks(expand_dropped_paths(files))

    def _handle_playlist_action(self, action: str) -> None:
        if action == "rename":
            name, ok = QInputDialog.getText(self, "Rename Playlist", "Playlist name:", text=self.playlist.name)
            if ok and name.strip():
                self.playlist.name = name.strip()
                self._sync_all_views()
                self._save_session()
        elif action == "cover":
            files = self._pick_files("Choose Playlist Cover", "Images (*.png *.jpg *.jpeg *.webp)")
            if files:
                self.playlist.cover_path = files[0]
                self._sync_all_views()
                self._save_session()
        elif action == "new":
            name, ok = QInputDialog.getText(self, "New Playlist", "New playlist name:", text="My Playlist")
            if ok:
                self.engine.stop()
                self.playlist = Playlist(name=name.strip() or "My Playlist", tracks=[], current_index=0)
                self._sync_all_views()
                self._save_session()
        elif action == "clear":
            self.engine.stop()
            self.playlist.tracks.clear()
            self.playlist.current_index = 0
            self._sync_all_views()
            self._save_session()
        elif action == "open_m3u":
            files = self._pick_files("Open M3U / M3U8 Playlist", "Playlists (*.m3u *.m3u8)")
            if files:
                p = Path(files[0])
                tracks = parse_m3u(p)
                if not tracks and sys.platform == "android":
                    answer = QMessageBox.question(
                        self, "Find playlist media",
                        "No tracks were found. Choose the folder that contains this playlist and its media?",
                    )
                    if answer != QMessageBox.StandardButton.Yes:
                        return
                    def collect(folder: Path) -> list[Track]:
                        candidates = list(folder.rglob(p.name))
                        return parse_m3u(candidates[0]) if len(candidates) == 1 else []

                    def open_tracks(imported: list[Track]) -> None:
                        if imported:
                            self._replace_playlist(p.stem, imported)
                        else:
                            QMessageBox.information(self, "Open playlist", "No referenced tracks could be opened.")

                    self._import_android_media_folder(collect, open_tracks)
                    return
                self._replace_playlist(p.stem, tracks)
        elif action == "save_m3u":
            if sys.platform == "android":
                from tempfile import TemporaryDirectory
                from .android_media import export_document

                url, _ = QFileDialog.getSaveFileUrl(
                    self, "Save Playlist as M3U8", QUrl(),
                    "UTF-8 Playlist (*.m3u8 *.m3u)",
                )
                if not url.isEmpty():
                    try:
                        with TemporaryDirectory(dir=self.cache_dir) as directory:
                            out = Path(directory) / "playlist.m3u8"
                            write_m3u8(out, self.playlist)
                            export_document(url, out.read_bytes())
                    except OSError as error:
                        QMessageBox.warning(self, "Save Playlist as M3U8", str(error))
                return
            default_path = str(Path.home() / f"{self.playlist.name}.m3u8")
            fp, _ = QFileDialog.getSaveFileName(
                self, "Save Playlist as M3U8", default_path, "UTF-8 Playlist (*.m3u8 *.m3u)",
                options=QFileDialog.Option.DontUseNativeDialog,
            )
            if fp:
                out = Path(fp)
                if out.suffix.lower() not in PLAYLIST_EXTS:
                    out = out.with_suffix(".m3u8")
                write_m3u8(out, self.playlist)

    def _replace_playlist(self, name: str, tracks: list[Track]) -> None:
        for track in tracks:
            self._apply_song_details(track)
        self.engine.stop()
        self.playlist = Playlist(name=name, tracks=tracks, current_index=0)
        self.prober.probe_tracks(tracks)
        if tracks:
            self.play_track_at(0, auto_play=True)
        else:
            self._sync_all_views()
        self._save_session()

    def _on_position_changed(self, el: float, du: float) -> None:
        track = self.playlist.current_track()
        if track and not self.engine.demo_visuals:
            actual = self.engine.player.duration() / 1000.0
            if actual > 0 and abs(track.duration - actual) > 0.01:
                if self.engine.player.source() == QUrl.fromLocalFile(track.path):
                    for entry in self.playlist.tracks:
                        if entry.path == track.path:
                            entry.duration = actual
        self._sync_all_views(el, du)

    def _sync_all_views(self, el: float | None = None, du: float | None = None) -> None:
        elapsed = self.engine.position_seconds() if el is None else el
        duration = self.engine.duration_seconds() if du is None else du
        self.transport.set_track_step_enabled(len(self.playlist.tracks) > 1)
        self.now_view.sync_all(elapsed, duration)
        self.playlists_view.sync_all(elapsed, duration)
        self.sound_view.sync_all(elapsed, duration)
        if self.fullscreen_view.isVisible():
            self.fullscreen_view.timeline.sync_time(elapsed, duration)

    # ---- Global Window Drag-and-Drop (Appends to Current Playlist) -----------
    def dragEnterEvent(self, e) -> None:
        if _has_droppable_urls(e.mimeData()):
            self._drop_hover_active = True
            e.acceptProposedAction()
            self.update()
        else:
            e.ignore()

    def dragLeaveEvent(self, _e) -> None:
        self._drop_hover_active = False
        self.update()

    def dropEvent(self, e) -> None:
        self._drop_hover_active = False
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.insert_dropped_files(paths, index=None)
            e.acceptProposedAction()
        self.update()

    # ---- Frameless Header Dragging, Context Menu & Rounded Mask --------------
    def eventFilter(self, obj, event) -> bool:
        if obj is self.header:
            t = event.type()
            if t == QEvent.Type.MouseButtonDblClick and event.button() == Qt.MouseButton.LeftButton:
                if not isinstance(self.header.childAt(event.position().toPoint()), QPushButton):
                    self._toggle_maximize()
                    return True
            elif t == QEvent.Type.MouseButtonPress:
                if event.button() == Qt.MouseButton.RightButton:
                    self._show_header_menu(event.globalPosition().toPoint())
                    return True
                if event.button() == Qt.MouseButton.LeftButton:
                    if not isinstance(self.header.childAt(event.position().toPoint()), QPushButton):
                        wh = self.windowHandle()
                        if wh is not None and wh.startSystemMove():
                            return True
                        self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                        return True
            elif t == QEvent.Type.MouseMove and self._drag_offset is not None:
                if event.buttons() & Qt.MouseButton.LeftButton:
                    self.move(event.globalPosition().toPoint() - self._drag_offset)
                    return True
            elif t == QEvent.Type.MouseButtonRelease:
                self._drag_offset = None
        return super().eventFilter(obj, event)

    def _show_header_menu(self, global_pos: QPoint) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(
            f"QMenu{{background:#2b1829;color:{TEXT_PRIMARY};border:1px solid {ON_BORDER};border-radius:10px;padding:6px;}}"
            "QMenu::item{padding:6px 18px;border-radius:6px;}"
            f"QMenu::item:selected{{background:{ON_BG};color:white;}}"
        )
        act_mini = menu.addAction("⊟  Enter Mini Mode (Ctrl+M)")
        act_add = menu.addAction("＋  Add Music / Video Files… (Ctrl+O)")
        act_fs = menu.addAction("⛶  Fullscreen Video (F11)")
        chosen = menu.exec(global_pos)
        if chosen is act_mini:
            self.enter_mini_mode()
        elif chosen is act_add:
            self.open_add_files_dialog()
        elif chosen is act_fs:
            self.enter_fullscreen()

    def _apply_ui_scale(self) -> None:
        if self._in_fullscreen:
            return
        portrait = sys.platform == "android" and self.height() > self.width()
        changed = portrait != self._portrait
        if changed:
            self._portrait = portrait
            for offset, widget in enumerate(self._nav_widgets):
                if portrait:
                    self._header_lay.removeWidget(widget)
                    self._portrait_nav_lay.insertWidget(1 + offset, widget)
                else:
                    self._portrait_nav_lay.removeWidget(widget)
                    self._header_lay.insertWidget(3 + offset, widget)
                widget.show()
            self._portrait_nav.setVisible(portrait)
            for view in self.views.values():
                view.set_portrait(portrait)
        width_reference = 960.0 if portrait else 1672.0
        scale = max(0.45, min(2.4, min(self.width() / width_reference, self.height() / 941.0)))
        if not changed and abs(scale - self._ui_scale) < 0.008:
            return
        self._ui_scale = scale
        self.header.setFixedHeight(max(34, round(56 * scale)))
        self._header_lay.setContentsMargins(max(10, round(20 * scale)), 0, max(8, round(16 * scale)), 0)
        self._header_lay.setSpacing(max(4, round(10 * scale)))
        self._brand_mark.setFixedSize(max(16, round(28 * scale)), max(12, round(20 * scale)))
        self._brand_lbl.setFont(ui_font(max(12, round(19 * scale)), QFont.Weight.DemiBold))
        nav_font = ui_font(max(10, round(14 * scale)), QFont.Weight.Medium)
        nav_h = max(24, round(34 * scale))
        for btn in self.nav_btns.values():
            btn.setFont(nav_font)
            btn.setFixedHeight(nav_h)
        self.mini_btn.setFont(ui_font(max(10, round(14 * scale)), QFont.Weight.Medium))
        chrome_sz = max(20, round(30 * scale))
        for cb in (self._btn_min, self._btn_max, self._btn_close):
            cb.setFixedSize(chrome_sz, chrome_sz)
        m_h = max(6, round(15 * scale))
        m_b = max(6, round(15 * scale))
        self._content_lay.setContentsMargins(m_h, max(1, round(2 * scale)), m_h, m_b)
        self._content_lay.setSpacing(max(6, round(15 * scale)))
        self.now_view.set_ui_scale(scale)
        self.playlists_view.set_ui_scale(scale)
        self.sound_view.set_ui_scale(scale)
        self.transport.set_ui_scale(scale)

    def _update_window_mask(self) -> None:
        if sys.platform == "android":
            return
        if self._in_fullscreen or self.isFullScreen() or self.isMaximized():
            self.clearMask()
            return
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 19, 19)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def _update_resize_handles(self) -> None:
        if hasattr(self, "_resize_handles"):
            self._resize_handles.update(self.rect())

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._apply_ui_scale()
        self._update_window_mask()
        self._update_resize_handles()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        QTimer.singleShot(0, self._update_window_mask)
        QTimer.singleShot(0, self._update_resize_handles)

    # ---- Session Persistence -------------------------------------------------
    def _load_session(self) -> None:
        if not self.session_path.is_file():
            return
        try:
            data = json.loads(self.session_path.read_text(encoding="utf-8"))
            if isinstance(data.get("playlist"), dict):
                loaded_pl = Playlist.from_dict(data["playlist"])
                self.playlist = loaded_pl
            self.engine.set_volume(float(data.get("volume", 0.57)), unmute_on_raise=False)
            self.engine.set_muted(bool(data.get("muted", False)))
            if not self.engine.supports_live_eq:
                self.engine.select_audio_output(str(data.get("audio_output", "")))
            if "eq_gains" in data and isinstance(data["eq_gains"], list) and len(data["eq_gains"]) == 24:
                self.engine.set_eq_preset(
                    str(data.get("preset", "Gaming")),
                    float(data.get("preamp_db", -6.5)),
                    [float(x) for x in data["eq_gains"]],
                )
            if data.get("custom_colour"):
                self.sound_view.custom_colour_hex = str(data["custom_colour"])
                set_custom_theme(self.sound_view.custom_colour_hex)
            if data.get("sound_style"):
                self.sound_view.set_style(str(data["sound_style"]))
            if data.get("sound_theme"):
                self.sound_view.set_theme(str(data["sound_theme"]))
            if data.get("wave_style"):
                self.transport.set_wave_style(str(data["wave_style"]))
            if data.get("active_tab") in self.views:
                self.active_tab = str(data["active_tab"])
            self._mini_on_top = bool(data.get("mini_on_top", True))
        except Exception:
            pass

    def _save_session(self) -> None:
        try:
            state = {
                "active_tab": self.active_tab,
                "volume": self.engine.volume,
                "muted": self.engine.muted,
                "audio_output": self.engine.output_id,
                "preset": self.engine.preset_name,
                "preamp_db": self.engine.preamp_db,
                "eq_gains": self.engine.eq_gains,
                "sound_style": self.sound_view.banner.style_key,
                "sound_theme": self.sound_view.banner.theme_key,
                "custom_colour": self.sound_view.custom_colour_hex,
                "wave_style": self.transport._wave_style,
                "mini_on_top": self._mini_on_top,
                "playlist": self.playlist.to_dict(),
            }
            tmp = self.session_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.session_path)
        except OSError:
            pass

    def closeEvent(self, e) -> None:
        if self._folder_import_cancel is not None:
            self._folder_import_cancel.set()
        self._save_session()
        if self.mini_win is not None:
            self.mini_win.close()
        self.prober.shutdown()
        self.engine.shutdown()
        e.accept()


# ===========================================================================
# Deterministic Offscreen Snapshot Generator (Verifies All 6 Mood Boards)
# ===========================================================================
def render_all_snapshots(out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_data = out_dir / "_snap_data"
    win = AuralPlayerWindow(data_dir=tmp_data, demo_visuals=True, online_arabic=False)
    win.playlist = build_starter_playlist(tmp_data / "media", video_mode_for_echoes=False)
    win.engine.set_volume(0.57)
    win.engine.set_muted(False)
    win.engine.set_snapshot_state(134.0, 336.0, seed=2.4)  # Exact 2:14 / 5:36 -> cumulative 9:59 / 23:51
    win.resize(1672, 941)
    win.show()
    QApplication.processEvents()

    saved: list[Path] = []

    def grab_widget(w: QWidget, filename: str) -> None:
        QApplication.processEvents()
        pix = w.grab()
        dest = out_dir / filename
        pix.save(str(dest), "PNG")
        saved.append(dest)

    # 1. Now Playing (with Amber Wave + 4-tile Mode Picker Popup open, matching Plate 2!)
    win.switch_tab("now")
    win._sync_all_views(134.0, 336.0)
    QApplication.processEvents()
    win.transport.toggle_mode_popup(force_open=True)
    grab_widget(win, "snapshot_now_playing.png")
    if win.transport.popup:
        win.transport.popup.close()
        win.transport.popup = None

    # 2. Playlists (matching Plate 3!)
    win.switch_tab("playlists")
    win._sync_all_views(134.0, 336.0)
    grab_widget(win, "snapshot_playlists.png")

    # 3. Sound (Stars in Gold + Bilingual Arabic + Gaming 24-band EQ + Preamp -6.5 dB, matching Plate 4!)
    win.sound_view.set_style("stars")
    win.sound_view.set_theme("gold")
    win.switch_tab("sound")
    win._sync_all_views(134.0, 336.0)
    grab_widget(win, "snapshot_sound.png")

    # 4. Mini Mode · Audio (Keep on top · On glowing Red LED)
    mini = win._ensure_mini_window()
    mini.set_always_on_top(True)
    mini.pin_btn._level = 1.0
    mini.sync_mode_and_meta(force_video=False)
    mini._sync_pos(134.0, 336.0)
    mini.show()
    grab_widget(mini, "snapshot_mini_audio.png")

    # 5. Mini Mode · Video (Keep on top · Off hollow circle + 16:9 sunset video + playhead)
    mini.set_always_on_top(False)
    mini.pin_btn._level = 0.0
    mini.sync_mode_and_meta(force_video=True)
    mini._sync_pos(134.0, 336.0)
    grab_widget(mini, "snapshot_mini_video.png")
    mini.hide()

    # 6. Now Playing · Video Mode (16:9 video inside Hero Card + ⛶ expand icon)
    win.playlist.tracks[2].is_video = True
    win.switch_tab("now")
    win._sync_all_views(134.0, 336.0)
    grab_widget(win, "snapshot_now_playing_video.png")

    # 7 & 8. Fullscreen Video (Controls Visible Floating Pill & Controls Hidden)
    win.shell.setStyleSheet("QFrame#auralShell{background:#080408;border:none;border-radius:0px;}")
    win.clearMask()
    win.shell_stack.setCurrentWidget(win.fullscreen_view)
    win.resize(1672, 941)
    win.fullscreen_view.set_controls_visible(True)
    win._sync_all_views(134.0, 336.0)
    grab_widget(win, "snapshot_fullscreen_visible.png")

    win.fullscreen_view.set_controls_visible(False)
    grab_widget(win, "snapshot_fullscreen_hidden.png")

    win.close()
    return saved


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=f"Aural Player {VERSION}")
    parser.add_argument("files", nargs="*", help="Audio, video, folder, or M3U8 paths to load")
    parser.add_argument("--snapshot", metavar="DIR", help="Render verification snapshots of all views/modes and exit")
    parser.add_argument("--audio-check", metavar="REPORT", help="Play a test tone and save an audio diagnostic report")
    parser.add_argument("--data-dir", metavar="DIR", help="Custom application data directory")
    parser.add_argument("--online-arabic", action="store_true", help="Send missing track titles and artists to Google Input Tools for Arabic transliteration")
    args = parser.parse_args(argv)

    if args.snapshot:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    elif sys.platform == "android":
        os.environ.setdefault("QT_SCALE_FACTOR", "0.82")
        os.environ.setdefault("QT_MEDIA_BACKEND", "ffmpeg")

    app = QApplication(sys.argv[:1])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(VERSION)
    app.setDesktopFileName("aural-player")
    app.setOrganizationName("Nour")

    if args.audio_check:
        from .audio_check import run_audio_check

        return run_audio_check(Path(args.audio_check))

    if args.snapshot:
        paths = render_all_snapshots(Path(args.snapshot))
        for p in paths:
            print("SNAPSHOT:", p)
        return 0

    win = AuralPlayerWindow(
        data_dir=Path(args.data_dir) if args.data_dir else None,
        cli_files=args.files,
        online_arabic=args.online_arabic,
    )
    if sys.platform == "android":
        win.showMaximized()
    else:
        win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
