# yt-notes

Turn YouTube academic lectures into precise, LaTeX-based PDF study notes using the video transcript and targeted board screenshots — **without downloading the video**.

## What it does

1. **Extracts** the lecture transcript (with timestamps) and video metadata — API only, no video file
2. **Captures** one board screenshot per transcript chunk via ffmpeg **stream seek** (a few MB per frame, not the full lecture)
3. **Aligns** each transcript chunk with its nearest screenshot
4. **Generates** structured LaTeX notes via [Groq](https://groq.com/) (free tier) using Llama 4 Scout for board screenshots
5. **Consolidates** segment drafts to remove repetition and fix notation
6. **Compiles** a PDF with `pdflatex`

## Stream-only design (remote-server friendly)

| Step | What happens | Data transferred |
|------|----------------|------------------|
| Input | YouTube URL only | — |
| Transcript | YouTube Transcript API | ~few KB |
| Metadata | yt-dlp `skip_download=True` | ~few KB |
| Board frames | ffmpeg `-ss` seek into progressive MP4 URL | ~few MB × N frames |
| Output | `.tex` + `.pdf` (+ small JPEGs) | local only |

A 3-hour lecture never gets saved to disk. At most ~40 independent seeks (default) are performed — one per 5-minute chunk — instead of streaming the entire video sequentially.

## Prerequisites

- Python 3.10+
- [ffmpeg](https://ffmpeg.org/) — frame extraction
- A TeX distribution with `pdflatex` — [MacTeX](https://tug.org/mactex/) / [TeX Live](https://tug.org/texlive/)
- Free [Groq API key](https://console.groq.com/keys) (vision model for board reading)

## Setup

```bash
cd yt-notes
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env and set GROQ_API_KEY
```

## Usage

```bash
python main.py "https://www.youtube.com/watch?v=VIDEO_ID"
```

That's the only required input. Everything else uses sensible defaults for server deployment.

Output lands in `output/VIDEO_ID/`:

- `frames/` — board screenshots
- `notes.tex` — generated LaTeX source
- `notes.pdf` — compiled notes

### Options

| Flag | Default | Description |
|------|---------|-------------|
| `-o DIR` | `output/` | Output root directory |
| `--max-frames N` | `40` | Max stream-seek captures (one per chunk, capped) |
| `--chunk-minutes N` | `5` | Transcript chunk size for LLM |
| `--skip-frames` | off | Transcript-only mode |
| `--skip-pdf` | off | Generate `.tex` only |

### Examples

```bash
# More board captures for equation-heavy lectures
python main.py "https://youtu.be/abc123" --max-frames 60

# Preview LaTeX without compiling
python main.py "https://youtu.be/abc123" --skip-pdf
```

## How notes stay precise

- Each chunk is processed with **both transcript text and board images** so formulas on the whiteboard are not missed
- A final **consolidation pass** merges segments, removes duplicates, and unifies notation
- Prompts enforce: complete coverage, no filler, no unsupported claims, concise structure

## Project layout

```
yt-notes/
├── main.py              # CLI entry point
├── yt_notes/
│   ├── youtube.py       # ID parsing, transcript, frames
│   ├── chunking.py      # Align transcript ↔ screenshots
│   ├── generator.py     # LLM note generation
│   └── latex.py         # Template render + PDF compile
├── templates/
│   └── notes.tex.j2     # LaTeX document template
└── p1.py                # Original prototype (superseded by main.py)
```

## Groq models

| Variable | Default | Used for |
|----------|---------|----------|
| `GROQ_VISION_MODEL` | `meta-llama/llama-4-scout-17b-16e-instruct` | Transcript + board screenshots |
| `GROQ_TEXT_MODEL` | `llama-3.3-70b-versatile` | Merging segment drafts |

Get a free API key at [console.groq.com/keys](https://console.groq.com/keys).

## Limitations

- Requires captions/subtitles on the YouTube video
- Auto-generated captions may contain errors that propagate into notes
- Long lectures incur multiple LLM calls (Groq free tier has rate limits)
- Board capture uses one seek per chunk; very fast board changes may be missed — use smaller `--chunk-minutes` for denser coverage

## License

MIT
