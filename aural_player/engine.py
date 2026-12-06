"""Playback engine: QMediaPlayer + QVideoSink + Nour Multimedia 24-band streaming EQ DSP
+ 60-band FFT SpectrumAnalyser + stereo VU meters + Qt 6.11 safe stop."""
from __future__ import annotations

import math
import os
import sys
import time
from collections import deque
from dataclasses import dataclass, field

import numpy as np
from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import (
    QAudioBufferOutput,
    QAudioFormat,
    QAudioOutput,
    QAudioSink,
    QMediaPlayer,
    QMediaDevices,
    QVideoFrame,
    QVideoSink,
)

from .theme import EQ_BANDS

BARS = 60
LOW_HZ, HIGH_HZ = 40.0, 16000.0
EDGES = np.geomspace(LOW_HZ, HIGH_HZ, BARS + 1)
CENTRES = np.sqrt(EDGES[:-1] * EDGES[1:])
FLOOR_DB, CEIL_DB, TILT_DB_PER_OCTAVE = -75.0, -15.0, 2.0
TILT = TILT_DB_PER_OCTAVE * np.log2(CENTRES / 1000.0)


def safe_stop_player(player: QMediaPlayer) -> None:
    """Qt 6.11 FFmpeg backend workaround from Nour Multimedia: clear source instead of stop()."""
    if player.playbackState() != QMediaPlayer.PlaybackState.StoppedState or not player.source().isEmpty():
        player.setSource(QUrl())


@dataclass
class MeterFrame:
    levels: np.ndarray = field(default_factory=lambda: np.zeros(BARS, dtype=float))
    peaks: np.ndarray = field(default_factory=lambda: np.zeros(BARS, dtype=float))
    vu_l: float = 0.0
    vu_r: float = 0.0
    vu_peak_l: bool = False
    vu_peak_r: bool = False
    time: float = field(default_factory=time.monotonic)


class SpectrumAnalyser:
    """60-band logarithmic FFT spectrum analyser + stereo RMS/peak meter."""
    SIZE = 2048

    def __init__(self) -> None:
        self.window = np.hanning(self.SIZE)
        self.scale = 2.0 / self.window.sum()
        self.buffer = np.zeros(self.SIZE, dtype=float)
        self.rate: int | None = None
        self.bounds = np.arange(BARS + 1)
        self.last_l_rms = 0.0
        self.last_r_rms = 0.0
        self.last_peak_l = False
        self.last_peak_r = False

    def configure(self, rate: int) -> None:
        self.rate = rate
        freqs = np.fft.rfftfreq(self.SIZE, 1.0 / max(8000, rate))
        starts = np.clip(np.searchsorted(freqs, EDGES[:-1]), 0, len(freqs) - 1)
        stop = min(len(freqs) - 1, int(np.searchsorted(freqs, EDGES[-1])))
        self.bounds = np.append(starts, max(stop, int(starts[-1]) + 1))

    def feed(self, samples: np.ndarray, rate: int) -> None:
        if samples.size == 0:
            return
        arr = np.asarray(samples, dtype=float)
        if arr.ndim == 2 and arr.shape[1] >= 2:
            self.last_l_rms = float(np.sqrt(np.mean(arr[:, 0] ** 2)))
            self.last_r_rms = float(np.sqrt(np.mean(arr[:, 1] ** 2)))
            self.last_peak_l = float(np.max(np.abs(arr[:, 0]))) > 0.88
            self.last_peak_r = float(np.max(np.abs(arr[:, 1]))) > 0.88
            mono = arr[:, :2].mean(axis=1)
        else:
            mono = arr.reshape(-1)
            rms = float(np.sqrt(np.mean(mono ** 2)))
            self.last_l_rms = self.last_r_rms = rms
            pk = float(np.max(np.abs(mono))) > 0.88
            self.last_peak_l = self.last_peak_r = pk

        if rate != self.rate:
            self.configure(rate)
        if len(mono) >= self.SIZE:
            self.buffer = mono[-self.SIZE :].copy()
        else:
            self.buffer = np.concatenate((self.buffer[len(mono) :], mono))

    def levels(self) -> np.ndarray:
        if self.rate is None:
            return np.zeros(BARS, dtype=float)
        mag = np.abs(np.fft.rfft(self.buffer * self.window)) * self.scale
        band = np.maximum.reduceat(mag, self.bounds)[:-1]
        band_db = 20.0 * np.log10(np.maximum(band, 1e-9))
        return np.clip((band_db + TILT - FLOOR_DB) / (CEIL_DB - FLOOR_DB), 0.0, 1.0)


class EqProcessor:
    """Streaming 513-tap FIR 24-band equalizer + Preamp + linked stereo peak limiter."""
    def __init__(self) -> None:
        self.history: np.ndarray | None = None
        self.signature: tuple | None = None
        self.kernel: np.ndarray | None = None

    def process(self, samples: np.ndarray, rate: int, bands: list[float], preamp_db: float) -> np.ndarray:
        channels = samples.shape[1]
        sig = (rate, tuple(round(b, 2) for b in bands), channels)
        if sig != self.signature or self.history is None or self.kernel is None:
            freqs = np.fft.rfftfreq(513, 1.0 / max(8000, rate))
            resp = 10.0 ** (
                np.interp(np.log2(np.maximum(freqs, 1.0)), np.log2(EQ_BANDS), bands) / 20.0
            )
            self.kernel = np.fft.fftshift(np.fft.irfft(resp, n=513)) * np.hanning(513)
            self.history = np.zeros((512, channels), dtype=np.float64)
            self.signature = sig

        joined = np.concatenate((self.history, samples))
        length = 1 << (len(joined) + 512 - 1).bit_length()
        filtered = np.fft.irfft(
            np.fft.rfft(joined, n=length, axis=0) * np.fft.rfft(self.kernel, n=length)[:, None],
            n=length,
            axis=0,
        )
        self.history = joined[-512:].copy()
        out = filtered[512 : 512 + len(samples)] * (10.0 ** (preamp_db / 20.0))
        peak = float(np.max(np.abs(out))) if out.size else 0.0
        if peak > 1.0:
            out /= peak
        return out.astype("<f4")


class PlaybackEngine(QObject):
    """Unified Audio + Video + 24-Band EQ + Live Visualizer Meter engine."""
    stateChanged = Signal(bool)           # is_playing
    positionChanged = Signal(float, float)  # elapsed_sec, duration_sec
    volumeChanged = Signal(float, bool)   # volume 0..1, muted
    eqChanged = Signal()
    metersUpdated = Signal()
    videoFrameChanged = Signal(QImage)
    trackFinished = Signal()
    outputChanged = Signal()

    def __init__(self, demo_visuals: bool = False, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.demo_visuals = demo_visuals
        self._volume = 0.57  # 57% default matching mood board
        self._muted = False
        self.preset_name = "Gaming"
        self.preamp_db = -6.5
        self.eq_gains: list[float] = [
            4.0, 4.0, 3.5, 3.5, 3.0, 2.0, 1.0, 0.0, -0.5, -1.5, -2.0, -1.5,
            -1.5, -1.0, -0.5, 0.5, 1.0, 3.0, 4.5, 5.0, 3.5, 2.5, 1.5, 1.0,
        ]
        self.custom_preamp = -6.5
        self.custom_gains = list(self.eq_gains)

        self._nominal_duration = 0.0
        self._pending_seek: float | None = None
        self.supports_live_eq = sys.platform != "win32"
        self._display_pos_override: float | None = None
        self._current_source_path = ""

        # Core Qt Multimedia components
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(self._volume)
        self.audio.setMuted(self._muted)
        self._output_id = ""
        self.media_devices = QMediaDevices(self)
        self.media_devices.audioOutputsChanged.connect(self._refresh_audio_output)
        if not self.supports_live_eq:
            self._refresh_audio_output()

        self.video_sink = QVideoSink(self)
        self.player.setVideoSink(self.video_sink)
        self.video_sink.videoFrameChanged.connect(self._on_video_frame)
        self.latest_video_image = QImage()

        # PCM Tap + DSP sink
        self.analyser = SpectrumAnalyser()
        self.processor = EqProcessor()
        self.dsp_sink: QAudioSink | None = None
        self.dsp_device = None
        self.pending = bytearray()
        self._last_pos_ms = 0
        self._last_pcm_time = 0.0

        fmt = QAudioFormat()
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Float)
        fmt.setSampleRate(48000)
        fmt.setChannelCount(2)
        fmt.setChannelConfig(QAudioFormat.ChannelConfig.ChannelConfigStereo)
        self.buf_out = QAudioBufferOutput(fmt, self)
        self.player.setAudioBufferOutput(self.buf_out)
        self.buf_out.audioBufferReceived.connect(self._on_audio_buffer)

        self.player.playbackStateChanged.connect(self._on_playback_state)
        self.player.positionChanged.connect(self._on_position_ms)
        self.player.durationChanged.connect(self._on_duration_ms)
        self.player.seekableChanged.connect(self._apply_pending_seek)
        self.player.mediaStatusChanged.connect(self._on_media_status)

        self._configure_audio_route()

        self._drain_timer = QTimer(self)
        self._drain_timer.setInterval(5)
        self._drain_timer.timeout.connect(self._drain_dsp)
        self._drain_timer.start()

        # Live visualizer frame & history
        self.frame = MeterFrame()
        self.history: deque[np.ndarray] = deque(maxlen=20)
        self._target_levels = np.zeros(BARS, dtype=float)
        self._viz_timer = QTimer(self)
        self._viz_timer.setInterval(33)  # ~30-60 FPS smooth decay & star/neon animation
        self._viz_timer.timeout.connect(self._tick_meters)
        self._viz_timer.start()

    # ---- Properties & Controls -----------------------------------------------
    @property
    def volume(self) -> float:
        return self._volume

    @property
    def muted(self) -> bool:
        return self._muted

    def is_playing(self) -> bool:
        if self._display_pos_override is not None and self.demo_visuals:
            return True
        return self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    @property
    def output_id(self) -> str:
        return self._output_id

    def available_audio_outputs(self) -> list[tuple[str, str]]:
        return [(bytes(device.id()).hex(), device.description()) for device in self.media_devices.audioOutputs()]

    def select_audio_output(self, output_id: str) -> None:
        self._output_id = output_id
        self._refresh_audio_output()

    def _refresh_audio_output(self) -> None:
        if self.supports_live_eq:
            return
        devices = self.media_devices.audioOutputs()
        default = self.media_devices.defaultAudioOutput()
        output = next((device for device in devices if bytes(device.id()).hex() == self._output_id), default)
        if output.isNull() and devices:
            output = devices[0]
        if output != self.audio.device():
            self.audio.setDevice(output)
        self.outputChanged.emit()

    def audio_energy(self, now: float) -> float:
        """Meter energy from recently decoded PCM, independent of visualizer fallback motion."""
        if not self.is_playing() or self.muted or now - self._last_pcm_time > 0.18:
            return 0.0
        rms = max(self.analyser.last_l_rms, self.analyser.last_r_rms)
        return min(1.0, (rms * self.volume * 6.0) ** 0.65)

    def eq_active(self) -> bool:
        return abs(self.preamp_db) > 0.05 or any(abs(g) > 0.05 for g in self.eq_gains)

    def set_volume(self, value: float, unmute_on_raise: bool = True) -> None:
        v = max(0.0, min(1.0, float(value)))
        if unmute_on_raise and v > self._volume + 0.005 and self._muted:
            self._muted = False
            self.audio.setMuted(False)
        self._volume = v
        self.audio.setVolume(v)
        self._sync_sink_volume()
        self.volumeChanged.emit(self._volume, self._muted)

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)
        self.audio.setMuted(self._muted)
        self._sync_sink_volume()
        self.volumeChanged.emit(self._volume, self._muted)

    def toggle_mute(self) -> None:
        self.set_muted(not self._muted)

    def set_eq_preset(self, name: str, preamp: float, gains: list[float]) -> None:
        was_active = self.eq_active()
        self.preset_name = name
        self.preamp_db = max(-12.0, min(12.0, float(preamp)))
        self.eq_gains = [max(-12.0, min(12.0, float(g))) for g in gains[:24]]
        if len(self.eq_gains) < 24:
            self.eq_gains += [0.0] * (24 - len(self.eq_gains))
        if self.eq_active() != was_active:
            self._configure_audio_route()
        self.eqChanged.emit()

    def set_band_gain(self, index: int, gain_db: float) -> None:
        if not (0 <= index < 24):
            return
        was_active = self.eq_active()
        g = round(max(-12.0, min(12.0, float(gain_db))) * 2.0) / 2.0
        self.eq_gains[index] = g
        self.custom_gains = list(self.eq_gains)
        self.custom_preamp = self.preamp_db
        self.preset_name = "Custom"
        if self.eq_active() != was_active:
            self._configure_audio_route()
        self.eqChanged.emit()

    def set_preamp(self, preamp_db: float) -> None:
        was_active = self.eq_active()
        self.preamp_db = round(max(-12.0, min(12.0, float(preamp_db))) * 2.0) / 2.0
        self.custom_preamp = self.preamp_db
        if self.eq_active() != was_active:
            self._configure_audio_route()
        self.eqChanged.emit()

    # ---- Track Loading, Seeking, Play/Pause, Stop ----------------------------
    def load_file(
        self, path: str, nominal_duration: float = 0.0, auto_play: bool = False, start_sec: float = 0.0,
    ) -> None:
        self._display_pos_override = None
        self._pending_seek = None
        safe_stop_player(self.player)
        self._flush_dsp()
        self.latest_video_image = QImage()
        self._last_pcm_time = 0.0
        self._current_source_path = path
        self._nominal_duration = max(0.0, float(nominal_duration))
        if path:
            if start_sec > 0:
                self._pending_seek = start_sec
            self.player.setSource(QUrl.fromLocalFile(path))
            if auto_play:
                self.player.play()
        self.positionChanged.emit(self.position_seconds(), self.duration_seconds())
        self.stateChanged.emit(self.is_playing())

    def play(self) -> None:
        self._display_pos_override = None
        if self.player.source().isEmpty() and self._current_source_path:
            self.player.setSource(QUrl.fromLocalFile(self._current_source_path))
        self.player.play()
        self.stateChanged.emit(True)

    def pause(self) -> None:
        self.player.pause()
        self.stateChanged.emit(False)

    def toggle_play_pause(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.pause()
        else:
            self.play()

    def stop(self) -> None:
        self._display_pos_override = None
        self._pending_seek = None
        safe_stop_player(self.player)
        self._flush_dsp()
        self.positionChanged.emit(0.0, self.duration_seconds())
        self.stateChanged.emit(False)

    def duration_seconds(self) -> float:
        if self.demo_visuals and self._display_pos_override is not None:
            return self._nominal_duration
        real_duration = self.player.duration() / 1000.0
        return real_duration if real_duration > 0 else self._nominal_duration

    def position_seconds(self) -> float:
        if self._display_pos_override is not None:
            return self._display_pos_override
        return self.player.position() / 1000.0

    def seek_seconds(self, seconds: float) -> None:
        if self.player.source().isEmpty():
            return
        self._display_pos_override = None
        self._pending_seek = max(0.0, float(seconds))
        self._apply_pending_seek()

    def _apply_pending_seek(self, _seekable: bool = True) -> None:
        if self._pending_seek is None or not self.player.isSeekable() or self.player.duration() <= 0:
            return
        if self.player.mediaStatus() == QMediaPlayer.MediaStatus.LoadingMedia:
            return
        position = min(self.player.duration(), round(self._pending_seek * 1000))
        self._pending_seek = None
        self._flush_dsp()
        self.player.setPosition(position)

    def set_snapshot_state(self, elapsed_sec: float, nominal_duration: float, seed: float = 2.4) -> None:
        """Populate deterministic rich musical spectrum & exact clock for pixel snapshot verification."""
        self._nominal_duration = nominal_duration
        self._display_pos_override = elapsed_sec
        self.demo_visuals = True
        self._populate_demo_spectrum(seed)
        self.positionChanged.emit(elapsed_sec, nominal_duration)
        self.stateChanged.emit(True)

    # ---- Internal Audio DSP & Spectrum Hooks ---------------------------------
    def _configure_audio_route(self) -> None:
        self._flush_dsp()
        # Keep Qt's direct system audio output attached on Windows.
        if not self.supports_live_eq and not self.demo_visuals:
            self.player.setAudioOutput(self.audio)
        elif os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            self.player.setAudioOutput(None)
        else:
            self.player.setAudioOutput(None if self.eq_active() else self.audio)

    def _sync_sink_volume(self) -> None:
        if self.dsp_sink is not None:
            self.dsp_sink.setVolume(0.0 if self._muted else self._volume)

    def _flush_dsp(self) -> None:
        self.pending.clear()
        self.processor = EqProcessor()
        if self.dsp_sink is not None:
            self.dsp_sink.stop()
            self.dsp_sink.deleteLater()
            self.dsp_sink = None
            self.dsp_device = None

    def _on_playback_state(self, state: QMediaPlayer.PlaybackState) -> None:
        if state == QMediaPlayer.PlaybackState.StoppedState:
            self._flush_dsp()
        elif self.dsp_sink is not None:
            if state == QMediaPlayer.PlaybackState.PausedState:
                self.dsp_sink.suspend()
            else:
                self.dsp_sink.resume()
        self.stateChanged.emit(state == QMediaPlayer.PlaybackState.PlayingState)

    def _on_position_ms(self, pos_ms: int) -> None:
        if abs(pos_ms - self._last_pos_ms) > 1500:
            self._flush_dsp()
        self._last_pos_ms = pos_ms
        if self._display_pos_override is None:
            self.positionChanged.emit(self.position_seconds(), self.duration_seconds())

    def _on_duration_ms(self, _dur_ms: int) -> None:
        self._apply_pending_seek()
        self.positionChanged.emit(self.position_seconds(), self.duration_seconds())

    def _on_media_status(self, status: QMediaPlayer.MediaStatus) -> None:
        if status == QMediaPlayer.MediaStatus.InvalidMedia:
            self._pending_seek = None
        elif status == QMediaPlayer.MediaStatus.LoadedMedia:
            self._apply_pending_seek()
        elif status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.trackFinished.emit()

    def _on_video_frame(self, frame: QVideoFrame) -> None:
        if frame.isValid():
            img = frame.toImage()
            if not img.isNull():
                self.latest_video_image = img
                self.videoFrameChanged.emit(img)

    def _on_audio_buffer(self, buffer) -> None:
        if not buffer.isValid():
            return
        fmt = QAudioFormat(buffer.format())
        if fmt.sampleFormat() != QAudioFormat.SampleFormat.Float or fmt.channelCount() not in (1, 2):
            if self.supports_live_eq and self.eq_active():
                self.player.setAudioOutput(self.audio)
            return

        samples = np.frombuffer(buffer.constData(), dtype="<f4").reshape(-1, fmt.channelCount())
        self.analyser.feed(samples, fmt.sampleRate())
        now = time.monotonic()
        if now - self._last_pcm_time >= 0.025:
            self._last_pcm_time = now
            silent = self._muted or self._volume <= 0.001
            self._target_levels = np.zeros(BARS, dtype=float) if silent else self.analyser.levels()

        if not self.supports_live_eq or not self.eq_active() or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            return

        if fmt.channelConfig() == QAudioFormat.ChannelConfig.ChannelConfigUnknown:
            fmt.setChannelConfig(
                QAudioFormat.ChannelConfig.ChannelConfigStereo
                if fmt.channelCount() == 2
                else QAudioFormat.ChannelConfig.ChannelConfigMono
            )
        dev = self.audio.device()
        output_format = QAudioFormat(fmt)
        if sys.platform == "android" and not dev.isFormatSupported(output_format):
            output_format.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if self.dsp_sink is not None and self.dsp_sink.format() != output_format:
            self._flush_dsp()
        if self.dsp_sink is None:
            if not dev.isFormatSupported(output_format):
                self.player.setAudioOutput(self.audio)
                return
            self.dsp_sink = QAudioSink(dev, output_format, self)
            self.dsp_sink.setBufferSize(output_format.bytesForDuration(200000))
            self.dsp_device = self.dsp_sink.start()
            self._sync_sink_volume()
        if self.dsp_device is None:
            self.player.setAudioOutput(self.audio)
            return

        out = self.processor.process(samples, fmt.sampleRate(), self.eq_gains, self.preamp_db)
        if output_format.sampleFormat() == QAudioFormat.SampleFormat.Int16:
            out = (np.clip(out, -1.0, 1.0) * 32767).astype("<i2")
        self.pending.extend(out.tobytes())
        if len(self.pending) > output_format.bytesForDuration(500000):
            self.pending.clear()
        self._drain_dsp()

    def _drain_dsp(self) -> None:
        if self.dsp_sink is not None and self.pending and self.dsp_device is not None:
            free = self.dsp_sink.bytesFree()
            if free > 0:
                written = self.dsp_device.write(bytes(self.pending[:free]))
                if written > 0:
                    del self.pending[:written]

    def _populate_demo_spectrum(self, phase: float) -> None:
        xs = np.linspace(0.0, 1.0, BARS)
        env = np.exp(-((xs - 0.34) ** 2) / 0.08) * 0.78 + np.exp(-((xs - 0.72) ** 2) / 0.05) * 0.48
        ripple = 0.72 + 0.28 * np.sin(xs * 22.0 + phase * 2.3) * np.cos(xs * 9.0 - phase)
        lv = np.clip(env * ripple, 0.04, 0.94)
        self._target_levels = lv
        self.frame.levels = lv.copy()
        self.frame.peaks = np.clip(lv + 0.06, 0.0, 1.0)
        self.frame.vu_l = 0.68
        self.frame.vu_r = 0.64
        self.frame.vu_peak_l = False
        self.frame.vu_peak_r = False
        self.frame.time = phase
        self.history.clear()
        for r in range(16):
            self.history.append(np.clip(lv * (1.0 - r * 0.03), 0.02, 1.0))

    def _tick_meters(self) -> None:
        now = time.monotonic()
        playing = self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        if playing and (now - self._last_pcm_time > 0.35):
            # Fallback gentle musical motion if backend audio tap isn't delivering float PCM
            xs = np.linspace(0.0, 1.0, BARS)
            t = now * 2.4
            wave_l = (
                0.52 * np.exp(-((xs - 0.28) ** 2) / 0.09) * (0.65 + 0.35 * np.sin(t * 1.9 + xs * 11.0))
                + 0.38 * np.exp(-((xs - 0.68) ** 2) / 0.07) * (0.6 + 0.4 * np.cos(t * 2.7 - xs * 15.0))
            )
            self._target_levels = np.zeros(BARS) if (self._muted or self._volume <= 0.001) else np.clip(wave_l, 0.02, 0.92)
        elif not playing and not self.demo_visuals:
            # Gentle idle resting breath (~8%) so Amber Wave & Stars still look refined when paused
            xs = np.linspace(0.0, 1.0, BARS)
            breath = 0.06 + 0.05 * np.sin(xs * math.pi) * (0.5 + 0.5 * np.sin(now * 1.2 + xs * 6.0))
            self._target_levels = np.zeros(BARS) if self._muted else breath

        if not self.demo_visuals:
            self.frame.levels = np.maximum(self._target_levels, self.frame.levels * 0.82)
            self.frame.peaks = np.maximum(self.frame.levels, self.frame.peaks - 0.016)
            lvl_mean = float(self.frame.levels.mean()) if self.frame.levels.size else 0.0
            self.frame.vu_l = max(0.0, min(1.0, self.analyser.last_l_rms * 2.4 if playing else lvl_mean * 1.1))
            self.frame.vu_r = max(0.0, min(1.0, self.analyser.last_r_rms * 2.4 if playing else lvl_mean * 1.05))
            self.frame.vu_peak_l = self.analyser.last_peak_l and playing
            self.frame.vu_peak_r = self.analyser.last_peak_r and playing
            self.frame.time = now
            self.history.appendleft(self.frame.levels.copy())

        self.metersUpdated.emit()

    def shutdown(self) -> None:
        self._viz_timer.stop()
        self._drain_timer.stop()
        safe_stop_player(self.player)
        self._flush_dsp()
