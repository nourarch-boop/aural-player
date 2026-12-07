import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PySide6.QtCore import QCoreApplication, QEvent, QMimeData, QPoint, QPointF, Qt, QTimer, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QLineEdit, QPushButton

from aural_player.engine import EqProcessor
from aural_player.main import AuralPlayerWindow
from aural_player.media_meta import (
    Playlist,
    Track,
    _extract_best_video_thumbnail,
    _score_cover_image,
    parse_m3u,
    write_m3u8,
)
from aural_player.nour_reference.colour_studio import ColourStudio


class PlayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setApplicationName("Aural Player Tests")

    def _close_player(self, window):
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_timeline_and_m3u8_round_trip(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp).resolve()
            files = [path / "أغنية.wav", path / "other.wav"]
            for media in files:
                media.touch()
            playlist = Playlist(tracks=[
                Track(str(files[0]), "أغنية", "Artist", duration=268),
                Track(str(files[1]), "Other", duration=197),
            ], current_index=1)
            self.assertEqual(playlist.cumulative_elapsed(10), 278)
            self.assertEqual(playlist.total_duration(), 465)
            m3u = path / "playlist.m3u8"
            write_m3u8(m3u, playlist, relative=True)
            m3u.write_bytes(b"\xef\xbb\xbf" + m3u.read_bytes())
            actual = parse_m3u(m3u)
            self.assertEqual([(t.path, t.title, t.artist, t.duration) for t in actual],
                             [(t.path, t.title, t.artist, t.duration) for t in playlist.tracks])

    def test_current_track_scrubs_with_duration_from_qt(self):
        with TemporaryDirectory() as tmp:
            window = AuralPlayerWindow(data_dir=Path(tmp).resolve())
            try:
                window.resize(1672, 941)
                window.show()
                window.switch_tab("now")
                track = window.playlist.tracks[0]
                track.duration = 0.0  # No external ffprobe metadata.
                window.play_track_at(0, auto_play=False, start_sec=2.0)
                player = window.engine.player
                for _ in range(80):
                    if player.isSeekable() and player.position() >= 1900:
                        break
                    QTest.qWait(50)
                self.assertTrue(player.isSeekable())
                self.assertAlmostEqual(player.position() / 1000.0, 2.0, places=1)
                self.assertGreater(track.duration, 10)
                self.assertFalse(window.engine.is_playing())

                strip = window.now_view.timeline.strip
                card = strip._rects()[0]
                QTest.mouseClick(strip, Qt.MouseButton.LeftButton,
                                 pos=QPoint(round(card.center().x()), round(card.center().y())))
                for _ in range(80):
                    if abs(player.position() - track.duration * 500) < 100:
                        break
                    QTest.qWait(50)
                self.assertLess(abs(player.position() - track.duration * 500), 100)
                self.assertFalse(window.engine.is_playing())
                if sys.platform == "win32":
                    self.assertIs(player.audioOutput(), window.engine.audio)
                    self.assertIsNotNone(player.audioBufferOutput())
            finally:
                self._close_player(window)

    def test_eq_streaming(self):
        rate = 48000
        tone = (0.1 * np.sin(2 * np.pi * 1000 * np.arange(4800) / rate)).astype(np.float32)
        samples = np.column_stack((tone, tone))
        bands = [0.0] * 24
        batches = EqProcessor()
        streamed = np.concatenate([batches.process(block, rate, bands, -6.0)
                                   for block in np.array_split(samples, 4)])
        whole = EqProcessor().process(samples, rate, bands, -6.0)
        np.testing.assert_allclose(streamed, whole, atol=1e-6)
        gain = np.std(whole[1000:]) / np.std(samples[1000:])
        self.assertAlmostEqual(float(gain), 10 ** (-6 / 20), places=2)
        bands[16] = 8.0
        shaped = EqProcessor().process(samples, rate, bands, 0.0)
        self.assertGreater(np.std(shaped[1000:]), np.std(samples[1000:]) * 1.3)

    def test_drop_insert_append_and_reorder(self):
        with TemporaryDirectory() as tmp:
            window = AuralPlayerWindow(data_dir=Path(tmp).resolve())
            try:
                window.resize(1672, 941)
                window.show()
                window.switch_tab("playlists")
                self.app.processEvents()
                playlist = window.playlist
                active = playlist.current_track()
                source = window.engine.player.source()
                tracklist = window.playlists_view.track_list
                file = playlist.tracks[0].path
                mime = QMimeData()
                mime.setUrls([QUrl.fromLocalFile(file)])
                buttons = Qt.MouseButton.LeftButton
                modifiers = Qt.KeyboardModifier.NoModifier
                action = Qt.DropAction.CopyAction
                position = QPoint(18, tracklist.ROW_H)
                enter = QDragEnterEvent(position, action, mime, buttons, modifiers)
                tracklist.dragEnterEvent(enter)
                self.assertTrue(enter.isAccepted())
                tracklist.dropEvent(QDropEvent(QPointF(position), action, mime, buttons, modifiers))
                self.assertEqual(playlist.tracks[1].path, file)
                window.dropEvent(QDropEvent(QPointF(20, 20), action, mime, buttons, modifiers))
                self.assertEqual(len(playlist.tracks), 7)
                self.assertEqual(playlist.tracks[-1].path, file)
                self.assertIs(playlist.current_track(), active)
                start = QPointF(20, tracklist.ROW_H * playlist.current_index + 20)
                end = QPointF(20, 1)
                for kind, point, button, state in (
                    (QMouseEvent.Type.MouseButtonPress, start, buttons, buttons),
                    (QMouseEvent.Type.MouseMove, end, Qt.MouseButton.NoButton, buttons),
                    (QMouseEvent.Type.MouseButtonRelease, end, buttons, Qt.MouseButton.NoButton),
                ):
                    self.app.sendEvent(tracklist, QMouseEvent(kind, point, point, button, state, modifiers))
                self.assertEqual(playlist.current_index, 0)
                self.assertIs(playlist.current_track(), active)
                self.assertEqual(window.engine.player.source(), source)

                # Empty playlists start playing on the first accepted drop.
                playlist.tracks.clear()
                window.dropEvent(QDropEvent(QPointF(20, 20), action, mime, buttons, modifiers))
                self.assertEqual(playlist.current_track().path, file)
                for _ in range(40):
                    if window.engine.is_playing():
                        break
                    QTest.qWait(25)
                self.assertTrue(window.engine.is_playing())
            finally:
                window.prober._pool.shutdown(wait=True)
                self.app.processEvents()
                self._close_player(window)

    def test_add_files_button_imports_and_reveals_local_files(self):
        with TemporaryDirectory() as tmp:
            window = AuralPlayerWindow(data_dir=Path(tmp).resolve())
            try:
                window.resize(1672, 941)
                window.show()
                window.switch_tab("playlists")
                self.app.processEvents()
                playlist = window.playlist
                original = playlist.current_track()
                first_row = len(playlist.tracks)
                files = [track.path for track in playlist.tracks[:2]]
                chooser_used = []

                def choose_files():
                    dialog = window.findChild(QFileDialog)
                    if dialog is None:
                        return
                    editor = dialog.findChild(QLineEdit, "fileNameEdit")
                    chooser_used.append(dialog.testOption(QFileDialog.Option.DontUseNativeDialog))
                    if editor is None:
                        dialog.reject()
                        return
                    editor.setText(" ".join(f'"{path}"' for path in files))
                    QTimer.singleShot(1500, dialog.reject)
                    QTest.keyClick(editor, Qt.Key.Key_Return)

                if sys.platform == "linux":
                    documents = Path(tmp) / "Documents"
                    videos = documents / "MYVIDEOS"
                    album = videos / "Album"
                    album.mkdir(parents=True)
                    selected = []
                    for index, original_path in enumerate(files):
                        source = Path(original_path)
                        copy = album / f"{index}{source.suffix}"
                        copy.write_bytes(source.read_bytes())
                        selected.append(str(copy))
                    with patch("aural_player.main.QStandardPaths.writableLocation", return_value=str(documents)):
                        with patch.object(QFileDialog, "getOpenFileNames", return_value=(selected, "")) as chooser:
                            QTest.mouseClick(window.playlists_view.btn_add, Qt.MouseButton.LeftButton)
                            self.assertEqual(Path(chooser.call_args.args[2]), videos)
                    files = selected
                else:
                    QTimer.singleShot(100, choose_files)
                    QTest.mouseClick(window.playlists_view.btn_add, Qt.MouseButton.LeftButton)
                    self.assertEqual(chooser_used, [True])
                self.app.processEvents()
                self.assertEqual([track.path for track in playlist.tracks[first_row:]], files)
                self.assertIs(playlist.current_track(), original)
                scroll = window.playlists_view.scroll
                row_height = window.playlists_view.track_list.ROW_H
                self.assertGreater(scroll.verticalScrollBar().value(), 0)
                self.assertLess(first_row * row_height, scroll.verticalScrollBar().value() + scroll.viewport().height())
            finally:
                window.prober._pool.shutdown(wait=True)
                self.app.processEvents()
                self._close_player(window)

    def test_visualizer_can_switch_across_tabs_with_video_selected(self):
        with TemporaryDirectory() as tmp:
            window = AuralPlayerWindow(data_dir=Path(tmp).resolve(), demo_visuals=True)
            try:
                window.playlist.current_track().is_video = True
                window.engine.set_snapshot_state(10.0, 30.0)
                window.show()
                window.switch_tab("now")
                self.app.processEvents()
                transport = window.transport
                self.assertTrue(transport.mode_btn.isVisible())
                frames = []
                for tab, key, label in (("now", "stars", "Stars"), ("playlists", "bars", "Bars"),
                                        ("sound", "ring", "Ring"), ("now", "amber_wave", "Amber Wave")):
                    window.switch_tab(tab)
                    self.assertTrue(transport.mode_btn.isVisible())
                    QTest.mouseClick(transport.mode_btn, Qt.MouseButton.LeftButton)
                    self.assertTrue(transport.popup.isVisible())
                    tile = next(button for button in transport.popup.findChildren(QPushButton)
                                if button.key == key)
                    QTest.mouseClick(tile, Qt.MouseButton.LeftButton)
                    self.app.processEvents()
                    self.assertIsNone(transport.popup)
                    self.assertTrue(transport.mode_btn.text().startswith(label))
                    frames.append(transport.grab().toImage().copy(0, 0, 400, 100))
                self.assertTrue(all(a != b for index, a in enumerate(frames) for b in frames[index + 1:]))
            finally:
                self._close_player(window)

    def test_video_and_timeline_expand_with_window_and_fullscreen_controls(self):
        with TemporaryDirectory() as tmp:
            window = AuralPlayerWindow(data_dir=Path(tmp).resolve(), demo_visuals=True)
            try:
                window.playlist.current_track().is_video = True
                window.switch_tab("now")
                window.resize(1672, 941)
                window.show()
                self.app.processEvents()
                view = window.now_view
                initial = (view.hero.height(), view.timeline.strip.height())
                window.resize(3834, 2035)
                self.app.processEvents()
                self.assertGreater(view.hero.height(), initial[0] * 1.6)
                self.assertGreater(view.timeline.strip.height(), initial[1] * 1.6)
                self.assertLess(view.hero.y(), 32)

                overlay = window.fullscreen_view
                window.shell_stack.setCurrentWidget(overlay)
                overlay.set_controls_visible(True)
                self.app.processEvents()
                self.assertTrue(overlay.timeline.isVisible())
                self.assertGreater(overlay.timeline.width(), overlay.width() * 0.90)
                requests = []
                overlay.trackSeekRequested.connect(lambda index, seconds: requests.append((index, seconds)))
                QTest.mouseClick(overlay.timeline.strip, Qt.MouseButton.LeftButton, pos=QPoint(35, 30))
                self.assertTrue(requests)
                overlay.set_controls_visible(False)
                self.assertFalse(overlay.timeline.isVisible())
            finally:
                self._close_player(window)

    def test_colour_studio_uses_nour_picker(self):
        studio = ColourStudio(None, "#80ff3366", [])
        studio.show()
        self.app.processEvents()
        self.assertEqual(studio.hex(), "#80ff3366")
        studio._use()
        self.assertEqual(studio.result_hex, "#80ff3366")

    def test_transport_wing_buttons_step_tracks_in_all_tabs(self):
        with TemporaryDirectory() as tmp:
            window = AuralPlayerWindow(data_dir=Path(tmp).resolve())
            try:
                window.resize(1672, 941)
                window.show()
                count = len(window.playlist.tracks)
                self.assertGreaterEqual(count, 2)
                for tab in ("now", "playlists", "sound"):
                    window.switch_tab(tab)
                    self.app.processEvents()
                    self.assertTrue(window.transport.prev_btn.isVisible())
                    self.assertTrue(window.transport.next_btn.isVisible())
                    self.assertTrue(window.transport.prev_btn.isEnabled())
                    self.assertTrue(window.transport.next_btn.isEnabled())
                    before = window.playlist.current_index
                    QTest.mouseClick(window.transport.next_btn, Qt.MouseButton.LeftButton, pos=QPoint(30, 41))
                    self.app.processEvents()
                    self.assertEqual(window.playlist.current_index, (before + 1) % count)
                    QTest.mouseClick(window.transport.prev_btn, Qt.MouseButton.LeftButton, pos=QPoint(34, 41))
                    self.app.processEvents()
                    self.assertEqual(window.playlist.current_index, before)
            finally:
                self._close_player(window)

    def test_proportional_scaling_in_normal_and_mini_mode(self):
        with TemporaryDirectory() as tmp:
            window = AuralPlayerWindow(data_dir=Path(tmp).resolve())
            try:
                window.resize(1672, 941)
                window.show()
                self.app.processEvents()
                self.assertEqual(len(window._resize_handles.grips), 8)
                base_transport_h = window.transport.height()
                base_play_w = window.transport.play_btn.width()
                base_wing_w = window.transport.next_btn.width()
                base_vol_w = window.now_view.vol_card.width()

                window.resize(900, 520)
                self.app.processEvents()
                self.assertLess(window.transport.height(), base_transport_h * 0.7)
                self.assertLess(window.transport.play_btn.width(), base_play_w * 0.7)
                self.assertLess(window.transport.next_btn.width(), base_wing_w * 0.7)
                self.assertLess(window.now_view.vol_card.width(), base_vol_w * 0.7)

                mini = window._ensure_mini_window()
                mini.show()
                self.app.processEvents()
                self.assertEqual(len(mini._resize_handles.grips), 8)
                base_mini_w = mini.width()
                base_mini_h = mini.height()
                base_cover_w = mini.a_cover.width()
                base_knob_w = mini.a_knob.width()

                mini.resize(round(base_mini_w * 0.7), round(base_mini_h * 0.7))
                self.app.processEvents()
                self.assertLess(mini.a_cover.width(), base_cover_w)
                self.assertLess(mini.a_knob.width(), base_knob_w)

                mini.resize(round(base_mini_w * 1.35), round(base_mini_h * 1.35))
                self.app.processEvents()
                self.assertGreater(mini.a_cover.width(), base_cover_w * 1.2)
                self.assertGreater(mini.a_knob.width(), base_knob_w * 1.2)
            finally:
                if window.mini_win is not None:
                    mini_ref = window.mini_win
                    window.mini_win = None
                    self._close_player(mini_ref)
                self._close_player(window)

    def test_smart_video_thumbnail_skips_black_intro(self):
        import subprocess
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            video = root / "black_intro.mp4"
            res = subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "quiet",
                    "-f", "lavfi", "-i", "color=c=black:s=320x180:d=4",
                    "-f", "lavfi", "-i", "testsrc2=s=320x180:d=6",
                    "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]",
                    "-map", "[v]", "-pix_fmt", "yuv420p", str(video),
                ],
                capture_output=True,
                timeout=15,
            )
            self.assertEqual(res.returncode, 0)
            out_thumb = root / "cover.jpg"
            ok = _extract_best_video_thumbnail(video, 10.0, out_thumb)
            self.assertTrue(ok)
            self.assertTrue(out_thumb.is_file())
            is_dark, score = _score_cover_image(out_thumb)
            self.assertFalse(is_dark)
            self.assertGreater(score, 20.0)
