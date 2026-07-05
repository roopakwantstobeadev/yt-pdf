from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from yt_notes.youtube import TranscriptSegment, format_timestamp


@dataclass
class LectureChunk:
    index: int
    start: float
    end: float
    transcript_text: str
    frame_paths: list[Path]

    @property
    def time_range_label(self) -> str:
        return f"{format_timestamp(self.start)} – {format_timestamp(self.end)}"


def chunk_transcript(
    segments: list[TranscriptSegment],
    chunk_duration: float = 300.0,
) -> list[tuple[float, float, str]]:
    """Group transcript into time windows (~5 min by default)."""
    if not segments:
        return []

    end_time = max(seg.end for seg in segments)
    chunks: list[tuple[float, float, str]] = []
    window_start = 0.0

    while window_start < end_time:
        window_end = min(window_start + chunk_duration, end_time)
        lines = [
            seg.text
            for seg in segments
            if seg.start < window_end and seg.end > window_start
        ]
        if lines:
            chunks.append((window_start, window_end, " ".join(lines)))
        window_start = window_end

    return chunks


def select_frame_timestamps(
    chunks: list[tuple[float, float, str]],
    max_frames: int,
) -> list[float]:
    """Pick one capture time per transcript chunk (midpoint), capped at max_frames."""
    midpoints = [(start + end) / 2.0 for start, end, _ in chunks]
    if not midpoints or max_frames <= 0:
        return []

    if len(midpoints) <= max_frames:
        return midpoints

    if max_frames == 1:
        return [midpoints[len(midpoints) // 2]]

    step = (len(midpoints) - 1) / (max_frames - 1)
    return [midpoints[round(i * step)] for i in range(max_frames)]


def attach_frames_to_chunks(
    chunks: list[tuple[float, float, str]],
    frame_paths: list[Path],
) -> list[LectureChunk]:
    """Assign each frame to the chunk whose time window contains its timestamp."""
    lecture_chunks: list[LectureChunk] = []

    for index, (start, end, text) in enumerate(chunks):
        matched_frames: list[Path] = []
        for frame in frame_paths:
            timestamp = _frame_timestamp(frame)
            if start <= timestamp < end or (index == len(chunks) - 1 and timestamp >= start):
                matched_frames.append(frame)
        lecture_chunks.append(
            LectureChunk(
                index=index,
                start=start,
                end=end,
                transcript_text=text,
                frame_paths=matched_frames,
            )
        )
    return lecture_chunks


def _frame_timestamp(path: Path) -> float:
    stem = path.stem
    if stem.startswith("t_"):
        return float(stem[2:])
    return 0.0
