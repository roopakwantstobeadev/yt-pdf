from pathlib import Path
import re
import shutil
import subprocess
from typing import Optional
from yt_dlp import YoutubeDL
from youtube_transcript_api import YouTubeTranscriptApi


def extract_youtube_id(url: str) -> Optional[str]:
    """
    Extracts the 11-character video ID from various YouTube URL formats.
    Returns the ID as a string, or None if no valid ID is found.
    """
    # This pattern covers standard, shortened, embed, shorts, and mobile URLs
    pattern = r'(?:https?:\/\/)?(?:www\.|m\.)?(?:youtu\.be\/|youtube\.com\/(?:embed\/|v\/|watch\?v=|watch\?.+&v=|shorts\/))([\w-]{11})'
    match = re.search(pattern, url)
    if match:
        return match.group(1)
    return None


def get_youtube_stream_url(url: str, vid_id: str) -> str:
    """Return a direct progressive MP4 stream URL for the YouTube video."""
    clean_url = f'https://www.youtube.com/watch?v={vid_id}'
    ydl_opts = {
        'format': '18/best[ext=mp4][protocol=https]/best',
        'quiet': True,
        'nocheckcertificate': True,
        'skip_download': True,
        'extractor_args': {'youtube': {'player_client': ['android']}},
    }
    with YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(clean_url, download=False)

    stream_url = info.get('url')
    if not stream_url:
        raise RuntimeError('Could not retrieve stream URL from yt_dlp.')

    return stream_url


def extract_frames_from_url(stream_url: str, output_dir: Path, interval_seconds: int = 60) -> None:
    """Extract one frame every interval_seconds from a video stream URL using ffmpeg."""
    if shutil.which('ffmpeg') is None:
        raise FileNotFoundError('ffmpeg is required to extract frames. Install it and retry.')

    output_dir.mkdir(parents=True, exist_ok=True)
    output_pattern = output_dir / 'frame_%04d.jpg'
    subprocess.run(
        [
            'ffmpeg',
            '-hide_banner',
            '-loglevel',
            'error',
            '-y',
            '-i',
            stream_url,
            '-vf',
            f'fps=1/{interval_seconds}',
            str(output_pattern),
        ],
        check=True,
    )


def main() -> None:
    video_url = 'https://www.youtube.com/watch?v=7UJ4CFRGd-U&list=PL221E2BBF13BECF6C'

    video_id = extract_youtube_id(video_url)
    if video_id is None:
        raise ValueError('Could not extract YouTube video ID from URL.')

    ytt_api = YouTubeTranscriptApi()
    transcript = ytt_api.fetch(video_id)
    # print('Transcript:', transcript)

    print(video_id)

    stream_url = get_youtube_stream_url(video_url, video_id)
    frames_dir = Path('frames')
    print("check")
    print(f'Extracting one frame every 60 seconds into {frames_dir} from stream...')
    extract_frames_from_url(stream_url, frames_dir, interval_seconds=60)

    print(f'Extracted frames to: {frames_dir.resolve()}')


if __name__ == '__main__':
    main()