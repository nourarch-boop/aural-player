"""Media probing (ffprobe/ffmpeg), cover & video thumbnail extraction, M3U/M3U8 playlists,
drag-and-drop file/folder ingestion, and Arabic bilingual mirror resolution."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import sys
import wave
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import numpy as np
from PySide6.QtCore import QObject, Qt, QUrl, QUrlQuery, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from .theme import generate_scenic_artwork

ASSETS_DIR = Path(__file__).resolve().parent / "assets"

AUDIO_EXTS = {
    ".mp3", ".flac", ".wav", ".ogg", ".opus", ".m4a", ".aac", ".wma", ".aiff", ".alac", ".ape", ".wv",
}
VIDEO_EXTS = {
    ".mp4", ".mkv", ".webm", ".avi", ".mov", ".m4v", ".ts", ".flv", ".mpg", ".mpeg", ".ogv",
}
PLAYLIST_EXTS = {".m3u", ".m3u8"}
MEDIA_EXTS = AUDIO_EXTS | VIDEO_EXTS

CURATED_ARABIC: dict[str, str] = {
    "echoes in amber": "أصداء في العنبر",
    "lumen fields": "لومن فيلدز",
    "amber hours": "ساعات العنبر",
    "highland light": "ضوء المرتفعات",
    "paper windows": "نوافذ ورقية",
    "turning tide": "مدّ متقلب",
    "night journal": "يوميات الليل",
}


def _run_media_tool(args: list[str], **kwargs) -> subprocess.CompletedProcess:
    """Launch the system FFmpeg tools with their own library search path."""
    env = os.environ.copy()
    if sys.platform == "android":
        from .android_media import packaged_media_tool

        args = [str(packaged_media_tool(args[0])), *args[1:]]
    if sys.platform.startswith("linux") and getattr(sys, "frozen", False):
        original = env.pop("LD_LIBRARY_PATH_ORIG", None)
        if original is None:
            env.pop("LD_LIBRARY_PATH", None)
        else:
            env["LD_LIBRARY_PATH"] = original
    if sys.platform == "win32":
        kwargs.setdefault("creationflags", subprocess.CREATE_NO_WINDOW)
    return subprocess.run(args, env=env, **kwargs)


def has_arabic(text: str) -> bool:
    return any(
        "\u0600" <= ch <= "\u06ff"
        or "\u0750" <= ch <= "\u077f"
        or "\u08a0" <= ch <= "\u08ff"
        or "\ufb50" <= ch <= "\ufdff"
        or "\ufe70" <= ch <= "\ufeff"
        for ch in (text or "")
    )


@dataclass
class Track:
    path: str
    title: str
    artist: str = ""
    album: str = ""
    duration: float = 0.0
    is_video: bool = False
    cover_path: str = ""
    scene_key: str = ""
    arabic_title: str = ""
    arabic_artist: str = ""
    probed: bool = False

    @property
    def display_title(self) -> str:
        if re.fullmatch(r"(?:\d+\s+)?my[ _-]+videos?(?:[ _-]+\d+)?", self.title.strip(), re.IGNORECASE):
            return self.arabic_title or "Unknown song"
        return self.title or self.arabic_title or "Unknown song"

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "title": self.title,
            "artist": self.artist,
            "album": self.album,
            "duration": self.duration,
            "is_video": self.is_video,
            "cover_path": self.cover_path,
            "scene_key": self.scene_key,
            "arabic_title": self.arabic_title,
            "arabic_artist": self.arabic_artist,
            "probed": self.probed,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Track":
        return cls(
            path=str(d.get("path", "")),
            title=str(d.get("title", "Untitled")),
            artist=str(d.get("artist", "")),
            album=str(d.get("album", "")),
            duration=float(d.get("duration", 0.0) or 0.0),
            is_video=bool(d.get("is_video", False)),
            cover_path=str(d.get("cover_path", "")),
            scene_key=str(d.get("scene_key", "")),
            arabic_title=str(d.get("arabic_title", "")),
            arabic_artist=str(d.get("arabic_artist", "")),
            probed=bool(d.get("probed", False)),
        )


@dataclass
class Playlist:
    name: str = "Amber Hours"
    cover_path: str = ""
    tracks: list[Track] = field(default_factory=list)
    current_index: int = 0

    def current_track(self) -> Track | None:
        if 0 <= self.current_index < len(self.tracks):
            return self.tracks[self.current_index]
        return None

    def total_duration(self) -> float:
        return sum(max(0.0, t.duration) for t in self.tracks)

    def cumulative_elapsed(self, current_track_pos: float) -> float:
        if not self.tracks or not (0 <= self.current_index < len(self.tracks)):
            return 0.0
        prior = sum(max(0.0, t.duration) for t in self.tracks[: self.current_index])
        cur_dur = max(0.0, self.tracks[self.current_index].duration)
        clamped_pos = max(0.0, min(cur_dur, current_track_pos)) if cur_dur > 0 else max(0.0, current_track_pos)
        return prior + clamped_pos

    def move_track(self, src_idx: int, dst_idx: int) -> bool:
        """Reorder a track inside the current playlist while keeping current_index on the active song."""
        n = len(self.tracks)
        if not (0 <= src_idx < n):
            return False
        dst_idx = max(0, min(n - 1, dst_idx))
        if src_idx == dst_idx:
            return False
        active_track = self.current_track()
        item = self.tracks.pop(src_idx)
        self.tracks.insert(dst_idx, item)
        if active_track is not None:
            self.current_index = next(i for i, track in enumerate(self.tracks) if track is active_track)
        return True

    def remove_track(self, idx: int) -> bool:
        if not (0 <= idx < len(self.tracks)):
            return False
        self.tracks.pop(idx)
        if not self.tracks:
            self.current_index = 0
        elif idx < self.current_index:
            self.current_index -= 1
        elif self.current_index >= len(self.tracks):
            self.current_index = len(self.tracks) - 1
        return True

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "cover_path": self.cover_path,
            "current_index": self.current_index,
            "tracks": [t.to_dict() for t in self.tracks],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Playlist":
        tracks = [Track.from_dict(x) for x in d.get("tracks", []) if isinstance(x, dict)]
        idx = int(d.get("current_index", 0) or 0)
        if tracks:
            idx = max(0, min(len(tracks) - 1, idx))
        else:
            idx = 0
        return cls(
            name=str(d.get("name", "Amber Hours") or "Amber Hours"),
            cover_path=str(d.get("cover_path", "")),
            tracks=tracks,
            current_index=idx,
        )


# ---------------------------------------------------------------------------
# Artwork Cache & Resolution
# ---------------------------------------------------------------------------
class ArtworkCache:
    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._pixmaps: dict[tuple[str, int, str], QPixmap] = {}

    def track_pixmap(self, track: Track | None, square: bool = False) -> QPixmap:
        if track is None:
            return self._asset_or_gen("cover_echoes.png" if square else "scene_sunset_wide.png", "sunset", square)

        key_id = track.cover_path or track.scene_key or track.path or track.title
        cache_key = (key_id, 1 if square else 0, "art")
        if cache_key in self._pixmaps:
            return self._pixmaps[cache_key]

        pix = QPixmap()
        if track.cover_path and Path(track.cover_path).is_file():
            pix = QPixmap(track.cover_path)
        if pix.isNull() and track.scene_key:
            # Check built-in starter assets first
            if square and track.scene_key == "echoes":
                cand = ASSETS_DIR / "cover_echoes.png"
            elif track.scene_key == "echoes":
                cand = ASSETS_DIR / "scene_sunset_wide.png"
            else:
                cand = ASSETS_DIR / f"scene_{track.scene_key}.png"
            if cand.is_file():
                pix = QPixmap(str(cand))

        if pix.isNull():
            w, h = (512, 512) if square else (640, 360)
            pix = generate_scenic_artwork(track.scene_key or track.title, w, h)

        self._pixmaps[cache_key] = pix
        return pix

    def video_poster(self, track: Track | None, layout: str) -> QPixmap:
        if track is not None and track.scene_key == "echoes":
            key = ("echoes", 0, layout)
            if key not in self._pixmaps:
                asset = ASSETS_DIR / f"scene_{layout}_echoes.png"
                self._pixmaps[key] = QPixmap(str(asset))
            return self._pixmaps[key]
        return self.track_pixmap(track, square=False)

    def playlist_pixmap(self, playlist: Playlist) -> QPixmap:
        if playlist.cover_path and Path(playlist.cover_path).is_file():
            pix = QPixmap(playlist.cover_path)
            if not pix.isNull():
                return pix
        cand = ASSETS_DIR / "cover_amber_hours.png"
        if cand.is_file():
            pix = QPixmap(str(cand))
            if not pix.isNull():
                return pix
        return generate_scenic_artwork("lantern", 512, 512)

    def _asset_or_gen(self, asset_name: str, scene: str, square: bool) -> QPixmap:
        cand = ASSETS_DIR / asset_name
        if cand.is_file():
            pix = QPixmap(str(cand))
            if not pix.isNull():
                return pix
        return generate_scenic_artwork(scene, 512 if square else 640, 512 if square else 360)

    def invalidate(self, track: Track) -> None:
        drop = [k for k in self._pixmaps if k[0] in (track.cover_path, track.path, track.scene_key, track.title)]
        for k in drop:
            self._pixmaps.pop(k, None)


# ---------------------------------------------------------------------------
# File / Folder / M3U8 Ingestion (Used by Drag & Drop + Add Files + Open M3U8)
# ---------------------------------------------------------------------------
def _natural_key(p: Path) -> list:
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", p.name)]


def expand_dropped_paths(raw_paths: Iterable[str | Path]) -> list[Track]:
    """Expand any combination of dropped files, folders, and M3U/M3U8 playlists into Tracks."""
    tracks: list[Track] = []
    seen: set[str] = set()

    def add_media_file(fp: Path, hint_title: str = "", hint_dur: float = 0.0) -> None:
        try:
            resolved = str(fp.resolve())
        except OSError:
            resolved = str(fp)
        if resolved in seen or not fp.is_file():
            return
        ext = fp.suffix.lower()
        if ext not in MEDIA_EXTS:
            return
        seen.add(resolved)
        stem = fp.stem.replace("_", " ").strip() or fp.name
        artist = ""
        title = hint_title.strip() or stem
        if not hint_title and " - " in stem:
            parts = stem.split(" - ", 1)
            artist, title = parts[0].strip(), parts[1].strip()
        ar_t = CURATED_ARABIC.get(title.casefold(), title if has_arabic(title) else "")
        ar_a = CURATED_ARABIC.get(artist.casefold(), artist if has_arabic(artist) else "")
        tracks.append(
            Track(
                path=resolved,
                title=title,
                artist=artist,
                album="",
                duration=max(0.0, hint_dur),
                is_video=(ext in VIDEO_EXTS),
                arabic_title=ar_t,
                arabic_artist=ar_a,
                probed=False,
            )
        )

    for item in raw_paths:
        p = Path(item)
        if not p.exists():
            continue
        if p.is_dir():
            files = sorted(
                (sub for sub in p.rglob("*") if sub.is_file() and sub.suffix.lower() in MEDIA_EXTS),
                key=_natural_key,
            )
            for sub in files:
                add_media_file(sub)
        elif p.suffix.lower() in PLAYLIST_EXTS:
            for m3u_track in parse_m3u(p):
                fp = Path(m3u_track.path)
                add_media_file(fp, hint_title=m3u_track.title, hint_dur=m3u_track.duration)
        else:
            add_media_file(p)

    return tracks


def parse_m3u(playlist_path: Path) -> list[Track]:
    """Read UTF-8 M3U / M3U8 playlists, resolving relative paths against the playlist folder."""
    out: list[Track] = []
    base = playlist_path.parent
    try:
        lines = playlist_path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError:
        return out

    ext_dur = 0.0
    ext_title = ""
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#EXTINF:"):
            body = line[len("#EXTINF:") :]
            if "," in body:
                dur_part, title_part = body.split(",", 1)
                ext_title = title_part.strip()
            else:
                dur_part, ext_title = body, ""
            m = re.match(r"^\s*(-?\d+(?:\.\d+)?)", dur_part)
            ext_dur = max(0.0, float(m.group(1))) if m else 0.0
            continue
        if line.startswith("#"):
            continue

        if line.startswith("file://"):
            target = Path(QUrl(line).toLocalFile())
        else:
            cand = Path(line)
            target = cand if cand.is_absolute() else (base / cand)

        if target.is_file() and target.suffix.lower() in MEDIA_EXTS:
            artist = ""
            title = ext_title or target.stem
            if " - " in title:
                artist, title = [s.strip() for s in title.split(" - ", 1)]
            out.append(
                Track(
                    path=str(target.resolve()),
                    title=title,
                    artist=artist,
                    duration=ext_dur,
                    is_video=(target.suffix.lower() in VIDEO_EXTS),
                    arabic_title=CURATED_ARABIC.get(title.casefold(), ""),
                    arabic_artist=CURATED_ARABIC.get(artist.casefold(), ""),
                )
            )
        ext_dur = 0.0
        ext_title = ""
    return out


def write_m3u8(playlist_path: Path, playlist: Playlist, relative: bool = False) -> None:
    lines = ["#EXTM3U", f"#PLAYLIST:{playlist.name}"]
    base = playlist_path.parent.resolve()
    for t in playlist.tracks:
        dur = int(round(max(0.0, t.duration)))
        disp = f"{t.artist} - {t.title}" if t.artist else t.title
        lines.append(f"#EXTINF:{dur},{disp}")
        tp = Path(t.path)
        if relative:
            try:
                lines.append(os.path.relpath(tp.resolve(), base))
                continue
            except ValueError:
                pass
        lines.append(str(tp))
    playlist_path.parent.mkdir(parents=True, exist_ok=True)
    playlist_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Smart Video Cover Quality Scoring & Inside-Video Snapshot Picker
# ---------------------------------------------------------------------------
def _score_cover_image(img_path: Path) -> tuple[bool, float]:
    """Return (is_dark_or_blank, visual_score) for a candidate cover/thumbnail image."""
    if not img_path.is_file() or img_path.stat().st_size <= 200:
        return True, -1.0
    img = QImage(str(img_path))
    if img.isNull():
        return True, -1.0
    small = img.scaled(
        96,
        54,
        Qt.AspectRatioMode.IgnoreAspectRatio,
        Qt.TransformationMode.FastTransformation,
    ).convertToFormat(QImage.Format.Format_RGB888)
    w, h = small.width(), small.height()
    bpl = small.bytesPerLine()
    raw = bytes(small.constBits())
    arr = np.frombuffer(raw, dtype=np.uint8).reshape(h, bpl)[:, : w * 3].reshape(h, w, 3).astype(np.float32)

    luma = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    dark_ratio = float(np.mean(luma < 28.0))
    bright_ratio = float(np.mean(luma > 242.0))
    mean_luma = float(np.mean(luma))
    std_luma = float(np.std(luma))
    saturation = float(np.mean(np.max(arr, axis=2) - np.min(arr, axis=2)))
    edges = float(np.mean(np.abs(np.diff(luma, axis=1))) + np.mean(np.abs(np.diff(luma, axis=0))))

    is_dark = (dark_ratio > 0.72) or (mean_luma < 32.0) or (std_luma < 14.0)
    exposure = max(0.0, 1.0 - abs(mean_luma - 125.0) / 135.0)
    clarity = ((1.0 - dark_ratio) ** 1.5) * (1.0 - 0.6 * bright_ratio)
    score = clarity * (28.0 * exposure + 0.55 * std_luma + 0.45 * saturation + 0.70 * edges)
    return is_dark, float(score)


def _extract_best_video_thumbnail(video_path: Path, duration: float, out_path: Path) -> bool:
    """Sample frames from inside a video and save the nicest non-black frame to out_path."""
    dur = max(0.0, float(duration))
    if dur >= 20.0:
        seeks = [dur * f for f in (0.22, 0.35, 0.48, 0.62, 0.76)]
    elif dur >= 6.0:
        seeks = [dur * f for f in (0.25, 0.50, 0.75)]
    elif dur > 0.5:
        seeks = [dur * 0.5]
    else:
        seeks = [15.0, 35.0, 60.0, 2.0]

    best_path: Path | None = None
    best_score = -2.0
    candidates: list[Path] = []
    try:
        for idx, seek in enumerate(seeks):
            cand = out_path.with_name(f"{out_path.stem}_cand{idx}.jpg")
            candidates.append(cand)
            _run_media_tool(
                [
                    "ffmpeg", "-y", "-v", "quiet", "-ss", f"{seek:.2f}",
                    "-i", str(video_path), "-an", "-vframes", "1",
                    "-vf", "scale=640:-1", "-q:v", "3", str(cand),
                ],
                timeout=8,
            )
            if not cand.is_file() or cand.stat().st_size <= 200:
                continue
            is_dark, score = _score_cover_image(cand)
            # Strongly prefer non-dark frames over dark ones
            ranked = score + (100.0 if not is_dark else 0.0)
            if ranked > best_score:
                best_score = ranked
                best_path = cand
            # Early exit if we already found a vivid, clearly non-dark frame
            if not is_dark and score >= 42.0:
                break

        if best_path is not None and best_path.is_file():
            os.replace(best_path, out_path)
            return True
    finally:
        for cand in candidates:
            if cand != best_path and cand.is_file():
                try:
                    cand.unlink()
                except OSError:
                    pass
    return False


# ---------------------------------------------------------------------------
# Background FFprobe / FFmpeg Metadata & Thumbnail Extractor
# ---------------------------------------------------------------------------
class MediaProber(QObject):
    trackProbed = Signal(str)  # emits track.path when metadata/thumbnail is ready

    def __init__(self, thumb_dir: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.thumb_dir = thumb_dir
        self.thumb_dir.mkdir(parents=True, exist_ok=True)
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="aural-probe")

    def probe_tracks(self, tracks: Iterable[Track]) -> None:
        for tr in tracks:
            if not tr.probed and tr.path and Path(tr.path).is_file():
                self._pool.submit(self._probe_one, tr)

    def refresh_dark_video_covers(self, tracks: Iterable[Track]) -> None:
        """Re-extract covers for video tracks whose current cover is missing or mostly black."""
        for tr in tracks:
            if not tr.path:
                continue
            p = Path(tr.path)
            if not p.is_file():
                continue
            is_vid = tr.is_video or (p.suffix.lower() in VIDEO_EXTS)
            if not is_vid:
                continue
            needs_refresh = (
                not tr.cover_path
                or not Path(tr.cover_path).is_file()
                or _score_cover_image(Path(tr.cover_path))[0]
            )
            if needs_refresh:
                self._pool.submit(self._refresh_video_cover, tr)

    def _refresh_video_cover(self, tr: Track) -> None:
        p = Path(tr.path)
        try:
            dur = tr.duration
            if dur <= 0.1:
                res = _run_media_tool(
                    ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(p)],
                    capture_output=True, text=True, timeout=8,
                )
                if res.returncode == 0 and res.stdout:
                    fmt = (json.loads(res.stdout).get("format") or {})
                    if fmt.get("duration"):
                        dur = max(0.0, float(fmt["duration"]))
                        tr.duration = dur
            digest = hashlib.sha1(f"{tr.path}:{p.stat().st_mtime_ns}".encode("utf-8")).hexdigest()[:16]
            out_jpg = self.thumb_dir / f"{digest}_smart.jpg"
            if _extract_best_video_thumbnail(p, dur, out_jpg):
                tr.cover_path = str(out_jpg)
                tr.is_video = True
                self.trackProbed.emit(tr.path)
        except Exception:
            pass

    def _probe_one(self, tr: Track) -> None:
        p = Path(tr.path)
        try:
            cmd = [
                "ffprobe", "-v", "quiet", "-print_format", "json",
                "-show_format", "-show_streams", str(p),
            ]
            res = _run_media_tool(cmd, capture_output=True, text=True, timeout=8)
            if res.returncode == 0 and res.stdout:
                info = json.loads(res.stdout)
                fmt = info.get("format") or {}
                if fmt.get("duration"):
                    tr.duration = max(0.0, float(fmt["duration"]))
                tags = {k.lower(): str(v).strip() for k, v in (fmt.get("tags") or {}).items() if v}
                title = tags.get("title")
                artist = tags.get("artist") or tags.get("album_artist") or tags.get("performer")
                tr.title = tags.get("title_eng") or tags.get("title-eng") or tags.get("title-en") or tags.get("title_en") or title or tr.title
                tr.artist = tags.get("artist_eng") or tags.get("artist-eng") or tags.get("artist-en") or tags.get("artist_en") or artist or tr.artist
                tr.arabic_title = (tags.get("title_ara") or tags.get("title-ara") or tags.get("title-ar") or tags.get("title_ar")
                                   or (title if title and has_arabic(title) else "") or tr.arabic_title)
                tr.arabic_artist = (tags.get("artist_ara") or tags.get("artist-ara") or tags.get("artist-ar") or tags.get("artist_ar")
                                    or (artist if artist and has_arabic(artist) else "") or tr.arabic_artist)
                if tags.get("album"):
                    tr.album = tags["album"]

                streams = info.get("streams") or []
                has_real_video = False
                has_attached_pic = False
                for st in streams:
                    if st.get("codec_type") == "video":
                        disp = st.get("disposition") or {}
                        if disp.get("attached_pic"):
                            has_attached_pic = True
                        else:
                            has_real_video = True
                tr.is_video = has_real_video or (p.suffix.lower() in VIDEO_EXTS and not has_attached_pic)

                # Extract cover art or smart video thumbnail if none set (or if existing video cover is black/dark)
                existing_ok = bool(tr.cover_path and Path(tr.cover_path).is_file())
                if existing_ok and tr.is_video and _score_cover_image(Path(tr.cover_path))[0]:
                    existing_ok = False
                if not existing_ok:
                    digest = hashlib.sha1(f"{tr.path}:{p.stat().st_mtime_ns}".encode("utf-8")).hexdigest()[:16]
                    out_png = self.thumb_dir / f"{digest}_smart.jpg"
                    if not out_png.is_file() or (tr.is_video and _score_cover_image(out_png)[0]):
                        if has_attached_pic:
                            _run_media_tool(
                                ["ffmpeg", "-y", "-v", "quiet", "-i", str(p), "-an", "-vframes", "1", str(out_png)],
                                timeout=8,
                            )
                            if tr.is_video and _score_cover_image(out_png)[0]:
                                _extract_best_video_thumbnail(p, tr.duration, out_png)
                        elif tr.is_video:
                            _extract_best_video_thumbnail(p, tr.duration, out_png)
                    if out_png.is_file() and out_png.stat().st_size > 200:
                        tr.cover_path = str(out_png)
        except Exception:
            pass

        if not tr.arabic_title:
            tr.arabic_title = CURATED_ARABIC.get(tr.title.casefold(), tr.title if has_arabic(tr.title) else "")
        if not tr.arabic_artist and tr.artist:
            tr.arabic_artist = CURATED_ARABIC.get(tr.artist.casefold(), tr.artist if has_arabic(tr.artist) else "")
        tr.probed = True
        self.trackProbed.emit(tr.path)

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)


# ---------------------------------------------------------------------------
# Bilingual Arabic Mirror Resolver (Sound Tab Right-Aligned Overlay)
# ---------------------------------------------------------------------------
class BilingualMirror(QObject):
    resolved = Signal(str, str, str)  # track_path, arabic_title, arabic_artist

    def __init__(self, cache_path: Path, online: bool = True, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.cache_path = cache_path
        self.online = online
        self.net = QNetworkAccessManager(self)
        try:
            self.cache: dict[str, str] = json.loads(cache_path.read_text(encoding="utf-8"))
        except Exception:
            self.cache = {}
        self.cache.update(CURATED_ARABIC)

    def resolve_for_track(self, track: Track) -> tuple[str, str]:
        t_key = (track.title or "").strip().casefold()
        a_key = (track.artist or "").strip().casefold()
        ar_t = track.arabic_title or self.cache.get(t_key, "")
        ar_a = track.arabic_artist or self.cache.get(a_key, "")
        if has_arabic(track.title) and not ar_t:
            ar_t = track.title
        if has_arabic(track.artist) and not ar_a:
            ar_a = track.artist
        track.arabic_title = ar_t
        track.arabic_artist = ar_a

        if self.online:
            if track.title and not ar_t:
                self._translate_or_translit(track.path, track.title, is_title=True)
            if track.artist and not ar_a:
                self._translate_or_translit(track.path, track.artist, is_title=False)
        return ar_t, ar_a

    def _translate_or_translit(self, track_path: str, text: str, is_title: bool) -> None:
        key = text.strip().casefold()
        if not key:
            return
        url = QUrl("https://inputtools.google.com/request")
        q = QUrlQuery()
        for k, v in [
            ("text", text), ("itc", "ar-t-i0-und"), ("num", "1"),
            ("cp", "0"), ("cs", "1"), ("ie", "utf-8"), ("oe", "utf-8"),
        ]:
            q.addQueryItem(k, v)
        url.setQuery(q)
        req = QNetworkRequest(url)
        req.setTransferTimeout(5000)
        reply = self.net.get(req)

        def on_done() -> None:
            try:
                if reply.error() == QNetworkReply.NetworkError.NoError:
                    data = json.loads(bytes(reply.readAll()).decode("utf-8"))
                    if data and data[0] == "SUCCESS":
                        ar = " ".join(seg[1][0] for seg in data[1] if seg[1]).strip()
                        if ar:
                            self.cache[key] = ar
                            self._save()
                            self.resolved.emit(
                                track_path,
                                ar if is_title else "",
                                "" if is_title else ar,
                            )
            except Exception:
                pass
            finally:
                reply.deleteLater()

        reply.finished.connect(on_done)

    def _save(self) -> None:
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.cache_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.cache, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.cache_path)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Starter "Amber Hours" Playable Showcase Generator
# ---------------------------------------------------------------------------
def _write_ambient_wav(dest: Path, freqs: tuple[float, ...], seconds: float = 12.0, rate: int = 24000) -> None:
    """Create a small, warm, loop-friendly harmonic ambient stereo WAV file quickly."""
    if dest.is_file() and dest.stat().st_size > 1024:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    n = int(seconds * rate)
    t = np.linspace(0.0, seconds, n, endpoint=False, dtype=np.float32)
    env = np.ones_like(t)
    fade = min(int(rate * 0.8), n // 4)
    env[:fade] = np.linspace(0.0, 1.0, fade, dtype=np.float32)
    env[-fade:] = np.linspace(1.0, 0.0, fade, dtype=np.float32)

    left = np.zeros_like(t)
    right = np.zeros_like(t)
    for idx, f in enumerate(freqs):
        lfo = 0.75 + 0.25 * np.sin(2.0 * math.pi * (0.18 + 0.07 * idx) * t + idx)
        left += np.sin(2.0 * math.pi * f * t) * lfo / len(freqs)
        right += np.sin(2.0 * math.pi * (f * 1.0025) * t + 0.4 * idx) * lfo / len(freqs)

    stereo = np.column_stack((left * env * 0.42, right * env * 0.42))
    pcm = np.clip(stereo * 32767.0, -32767, 32767).astype("<i2")
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm.tobytes())


def ensure_demo_video(dest_mp4: Path, audio_wav: Path) -> None:
    """Create a real H.264/AAC sunset video clip from scene_sunset_wide.png for Video / Mini Video / Fullscreen."""
    if dest_mp4.is_file() and dest_mp4.stat().st_size > 4096:
        return
    img_path = ASSETS_DIR / "scene_sunset_wide.png"
    if not img_path.is_file():
        return
    dest_mp4.parent.mkdir(parents=True, exist_ok=True)
    try:
        _run_media_tool(
            [
                "ffmpeg", "-y", "-v", "quiet",
                "-loop", "1", "-framerate", "24", "-i", str(img_path),
                "-i", str(audio_wav),
                "-t", "12",
                "-vf", "scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720",
                "-c:v", *(["mpeg4"] if sys.platform == "android" else ["libx264", "-preset", "ultrafast"]), "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-shortest",
                str(dest_mp4),
            ],
            timeout=20,
            check=False,
        )
    except Exception:
        pass


def build_starter_playlist(media_dir: Path, video_mode_for_echoes: bool = False) -> Playlist:
    """Construct the exact 5-track 'Amber Hours' playlist matching the mood board (total 23:51)."""
    media_dir.mkdir(parents=True, exist_ok=True)
    specs = [
        ("highland", "Highland Light", "Lumen Fields", 268.0, (220.0, 277.18, 329.63, 440.0)),   # 4:28
        ("paper", "Paper Windows", "Lumen Fields", 197.0, (196.0, 246.94, 293.66, 392.0)),       # 3:17
        ("echoes", "Echoes in Amber", "Lumen Fields", 336.0, (174.61, 220.0, 261.63, 349.23)),   # 5:36
        ("tide", "Turning Tide", "Lumen Fields", 249.0, (164.81, 207.65, 246.94, 329.63)),       # 4:09
        ("night", "Night Journal", "Lumen Fields", 381.0, (146.83, 185.0, 220.0, 293.66)),       # 6:21
    ]
    tracks: list[Track] = []
    for key, title, artist, nominal_dur, chord in specs:
        wav_path = media_dir / f"{key}.wav"
        _write_ambient_wav(wav_path, chord, seconds=12.0)
        path_str = str(wav_path)
        is_vid = False
        if key == "echoes" and video_mode_for_echoes:
            mp4_path = media_dir / "echoes_video.mp4"
            ensure_demo_video(mp4_path, wav_path)
            if mp4_path.is_file():
                path_str = str(mp4_path)
                is_vid = True

        tracks.append(
            Track(
                path=path_str,
                title=title,
                artist=artist,
                album="Amber Hours",
                duration=nominal_dur,
                is_video=is_vid,
                scene_key=key,
                arabic_title=CURATED_ARABIC.get(title.casefold(), ""),
                arabic_artist=CURATED_ARABIC.get(artist.casefold(), ""),
                probed=True,  # preserve exact starter showcase durations unless user drops real files
            )
        )

    cover = str(ASSETS_DIR / "cover_amber_hours.png") if (ASSETS_DIR / "cover_amber_hours.png").is_file() else ""
    return Playlist(name="Amber Hours", cover_path=cover, tracks=tracks, current_index=2)
