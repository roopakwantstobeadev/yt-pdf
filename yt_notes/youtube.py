from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from yt_dlp import YoutubeDL
from youtube_transcript_api import YouTubeTranscriptApi


@dataclass
class TranscriptSegment:
    start: float
    duration: float
    text: str

    @property
    def end(self) -> float:
        return self.start + self.duration


@dataclass
class VideoMetadata:
    video_id: str
    title: str
    channel: str
    duration_seconds: float
    url: str


def extract_youtube_id(url: str) -> Optional[str]:
    pattern = (
        r"(?:https?:\/\/)?(?:www\.|m\.)?"
        r"(?:youtu\.be\/|youtube\.com\/(?:embed\/|v\/|watch\?v=|watch\?.+&v=|shorts\/))"
        r"([\w-]{11})"
    )
    match = re.search(pattern, url)
    return match.group(1) if match else None


def fetch_metadata(url: str, video_id: str) -> VideoMetadata:
    clean_url = f"https://www.youtube.com/watch?v={video_id}"
    ydl_opts = {
        "quiet": True,
        "skip_download": True,
        "extractor_args": {"youtube": {"player_client": ["android"]}},
    }
    with YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(clean_url, download=False)

    return VideoMetadata(
        video_id=video_id,
        title=info.get("title") or "Untitled Lecture",
        channel=info.get("channel") or info.get("uploader") or "Unknown",
        duration_seconds=float(info.get("duration") or 0),
        url=clean_url,
    )


def fetch_transcript(video_id: str) -> list[TranscriptSegment]:
    api = YouTubeTranscriptApi()
    raw = api.fetch(video_id)
    return [
        TranscriptSegment(start=entry.start, duration=entry.duration, text=entry.text.strip())
        for entry in raw
        if entry.text.strip()
    ]


def get_stream_url(video_id: str) -> str:
    """Return a short-lived progressive MP4 URL. Never writes video to disk."""
    clean_url = f"https://www.youtube.com/watch?v={video_id}"
    ydl_opts = {
        "format": "18/best[ext=mp4][protocol=https]/best",
        "quiet": True,
        "nocheckcertificate": True,
        "skip_download": True,
        "extractor_args": {"youtube": {"player_client": ["android"]}},
    }
    with YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(clean_url, download=False)

    stream_url = info.get("url")
    if not stream_url:
        raise RuntimeError("Could not retrieve stream URL from yt-dlp.")
    return stream_url


def _get_ffmpeg_cmd() -> str:
    if shutil.which("ffmpeg") is not None:
        return "ffmpeg"
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        raise FileNotFoundError(
            "ffmpeg is required. Either install it on your system (e.g., brew install ffmpeg) "
            "or install it via pip: pip install imageio-ffmpeg"
        )


def _extract_single_frame(ffmpeg_cmd: str, stream_url: str, timestamp: float, output_path: Path) -> bool:
    """
    Grab one JPEG by seeking into the remote stream.

    Uses input-side seek (-ss before -i) so ffmpeg issues HTTP range requests
    instead of reading the video sequentially from the start.
    """
    result = subprocess.run(
        [
            ffmpeg_cmd,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-ss",
            f"{timestamp:.3f}",
            "-i",
            stream_url,
            "-frames:v",
            "1",
            "-q:v",
            "2",
            "-f",
            "image2",
            str(output_path),
        ],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0 and output_path.exists() and output_path.stat().st_size > 0


def extract_frames_at_timestamps(
    video_id: str,
    output_dir: Path,
    timestamps: list[float],
    *,
    refresh_url_every: int = 15,
) -> list[Path]:
    """
    Capture board screenshots at specific timestamps without downloading the video.

    Only small JPEG files are written to disk. Each capture seeks independently
    into YouTube's progressive stream (typically a few MB per frame, not the
    full lecture length).
    """
    ffmpeg_cmd = _get_ffmpeg_cmd()

    if not timestamps:
        return []

    output_dir.mkdir(parents=True, exist_ok=True)
    frames: list[Path] = []
    stream_url = get_stream_url(video_id)

    for index, timestamp in enumerate(timestamps):
        if index > 0 and index % refresh_url_every == 0:
            stream_url = get_stream_url(video_id)

        output_path = output_dir / f"t_{int(timestamp):06d}.jpg"
        if _extract_single_frame(ffmpeg_cmd, stream_url, timestamp, output_path):
            frames.append(output_path)

    return frames


def format_timestamp(seconds: float) -> str:
    total = int(seconds)
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"
