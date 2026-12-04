"""Play a generated test tone and report the active audio route and decoded signal."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QEventLoop, QTimer

from .engine import PlaybackEngine
from .media_meta import _write_ambient_wav


def run_audio_check(report_path: Path) -> int:
    with TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        tone = Path(folder) / "test-tone.wav"
        _write_ambient_wav(tone, (440.0, 660.0), seconds=3.0)
        engine = PlaybackEngine()
        devices = [label for _, label in engine.available_audio_outputs()]
        selected = engine.audio.device().description()
        route_connected = engine.player.audioOutput() is engine.audio
        if not selected:
            # Headless hosts can decode for the check even without speakers.
            engine.player.setAudioOutput(None)

        loop = QEventLoop()
        peak_rms = 0.0
        furthest_ms = 0

        def measure():
            nonlocal peak_rms, furthest_ms
            peak_rms = max(peak_rms, engine.analyser.last_l_rms, engine.analyser.last_r_rms)
            furthest_ms = max(furthest_ms, engine.player.position())
            if peak_rms > 0.005 and furthest_ms >= 700:
                loop.quit()

        poll = QTimer()
        poll.setInterval(30)
        poll.timeout.connect(measure)
        engine.trackFinished.connect(loop.quit)
        engine.player.errorOccurred.connect(loop.quit)
        engine.set_volume(0.25)
        engine.load_file(str(tone), auto_play=True)
        poll.start()
        deadline = QTimer()
        deadline.setSingleShot(True)
        deadline.timeout.connect(loop.quit)
        deadline.start(8000)
        loop.exec()
        poll.stop()
        deadline.stop()
        report = {
            "outputs": devices,
            "selected_output": selected,
            "system_audio_connected": route_connected,
            "decoded_pcm_rms": round(peak_rms, 5),
            "played_ms": furthest_ms,
            "error": engine.player.errorString(),
        }
        engine.shutdown()
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0 if peak_rms > 0.005 and furthest_ms >= 700 else 1
