#!/usr/bin/env python3
"""Generate LaTeX PDF notes from a YouTube academic lecture."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv

from yt_notes.chunking import attach_frames_to_chunks, chunk_transcript, select_frame_timestamps
from yt_notes.generator import NotesGenerator
from yt_notes.latex import compile_pdf, render_latex, sanitize_body
from yt_notes.youtube import (
    extract_frames_at_timestamps,
    extract_youtube_id,
    fetch_metadata,
    fetch_transcript,
)

ROOT = Path(__file__).resolve().parent
TEMPLATES = ROOT / "templates"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Turn a YouTube lecture URL into precise LaTeX PDF study notes. "
            "No video download — transcript API + stream seek for board frames."
        ),
    )
    parser.add_argument("url", help="YouTube lecture URL (only required input)")
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=Path("output"),
        help="Directory for frames, .tex, and .pdf (default: output/)",
    )
    parser.add_argument(
        "--max-frames",
        type=int,
        default=40,
        help="Max board screenshots to capture via stream seek (default: 40)",
    )
    parser.add_argument(
        "--chunk-minutes",
        type=float,
        default=3.0,
        help="Transcript chunk size in minutes for LLM processing (default: 3)",
    )
    parser.add_argument(
        "--skip-pdf",
        action="store_true",
        help="Generate .tex only, do not run pdflatex",
    )
    parser.add_argument(
        "--skip-frames",
        action="store_true",
        help="Use transcript only (no board screenshots)",
    )
    return parser.parse_args()


def main() -> int:
    load_dotenv()
    args = parse_args()

    video_id = extract_youtube_id(args.url)
    if not video_id:
        print("Error: could not parse YouTube video ID from URL.", file=sys.stderr)
        return 1

    out_dir = args.output_dir / video_id
    frames_dir = out_dir / "frames"
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"[1/5] Fetching metadata for {video_id}...")
    metadata = fetch_metadata(args.url, video_id)
    print(f"      {metadata.title} ({metadata.channel})")

    print("[2/5] Fetching transcript (no video download)...")
    segments = fetch_transcript(video_id)
    print(f"      {len(segments)} transcript segments")

    raw_chunks = chunk_transcript(segments, chunk_duration=args.chunk_minutes * 60)
    frame_timestamps = select_frame_timestamps(raw_chunks, args.max_frames)

    frame_paths: list[Path] = []
    if not args.skip_frames and frame_timestamps:
        print(
            f"[3/5] Capturing {len(frame_timestamps)} board frame(s) "
            "via stream seek (no full download)..."
        )
        frame_paths = extract_frames_at_timestamps(video_id, frames_dir, frame_timestamps)
        print(f"      {len(frame_paths)} frame(s) saved to {frames_dir}")
    else:
        reason = "(--skip-frames)" if args.skip_frames else "(no timestamps)"
        print(f"[3/5] Skipping board capture {reason}")

    print("[4/5] Generating notes with LLM...")
    lecture_chunks = attach_frames_to_chunks(raw_chunks, frame_paths)
    print(f"      Processing {len(lecture_chunks)} chunk(s)...")

    generator = NotesGenerator()

    def progress(chunk) -> None:
        print(f"      Chunk {chunk.index + 1}/{len(lecture_chunks)} ({chunk.time_range_label})")

    body = generator.generate_all(lecture_chunks, metadata, on_progress=progress)
    body = sanitize_body(body)

    tex_content = render_latex(body, metadata, TEMPLATES)
    tex_path = out_dir / "notes.tex"
    tex_path.write_text(tex_content, encoding="utf-8")
    print(f"      Wrote {tex_path}")

    if args.skip_pdf:
        print("[5/5] Skipping PDF compilation (--skip-pdf)")
        return 0

    print("[5/5] Compiling PDF...")
    pdf_path = compile_pdf(tex_path, out_dir)
    print(f"Done! PDF: {pdf_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
