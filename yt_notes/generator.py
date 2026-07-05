from __future__ import annotations

import base64
import os
import re
from collections.abc import Callable
from pathlib import Path

from openai import OpenAI

from yt_notes.chunking import LectureChunk
from yt_notes.youtube import VideoMetadata

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_VISION_MODEL = "meta-llama/llama-4-scout-17b-16e-instruct"
DEFAULT_TEXT_MODEL = "llama-3.3-70b-versatile"

CHUNK_SYSTEM_PROMPT = """\
You are an expert academic note-taker producing comprehensive study notes from a \
lecture video. You receive a transcript segment and optional board/whiteboard \
screenshots.

YOUR GOAL: Produce notes so thorough that a student who missed the lecture can \
learn the material entirely from your notes — like a mini-textbook chapter, not a \
cheat sheet.

═══════════════════════════════════════════
DEPTH AND EXPLANATION REQUIREMENTS
═══════════════════════════════════════════

For every concept mentioned in the transcript:
1. EXPLAIN what it is — give a clear definition in your own words.
2. EXPLAIN why it matters — what problem does it solve? Why should the student care?
3. EXPLAIN how it works — walk through the mechanism, algorithm, or reasoning step by step.
4. If the lecturer gives an example or works through a problem, reproduce the FULL \
   step-by-step solution with intermediate results.
5. If the lecturer draws an analogy, include it — analogies aid understanding.
6. If the lecturer mentions trade-offs, limitations, or common mistakes, document them.

DO NOT just list names of concepts in bullet points. Each concept must have a \
substantive explanation (at minimum 2–3 sentences, more for complex topics).

═══════════════════════════════════════════
SCREENSHOT HANDLING (CRITICAL)
═══════════════════════════════════════════

You will receive board/whiteboard screenshots. You MUST classify each screenshot \
into one of two categories and handle it accordingly:

▸ CATEGORY A — BOARD/WHITEBOARD CONTENT (hand-drawn diagrams, handwritten formulas, \
  hand-drawn tables, hand-drawn graphs/trees, hand-drawn architecture flows):
  → You must RECREATE the content in LaTeX. DO NOT use \\includegraphics.
  → Formulas/equations → use LaTeX math environments ($...$, \\[...\\], align, etc.)
  → Tables/grids (e.g., DP tables, truth tables) → use \\begin{tabular}
  → Trees/graphs → describe using structured nested lists, adjacency representations, \
    or ASCII art inside \\begin{verbatim}...\\end{verbatim}
  → Architecture/flow diagrams → describe as structured nested lists with arrows (→)
  → Always add a brief caption or description explaining what the recreated content represents.

▸ CATEGORY B — NON-BOARD CONTENT (projected slides, code on screen, terminal output, \
  UI demos, browser content, pre-made presentation slides):
  → Embed the screenshot using \\includegraphics with the exact filename provided.
  → Use the format:
    \\begin{figure}[h!]
        \\centering
        \\includegraphics[width=0.8\\textwidth]{frames/<filename>}
        \\caption{<descriptive caption>}
    \\end{figure}
  → Still describe/explain the content shown in the screenshot in your notes text.

═══════════════════════════════════════════
LATEX STRUCTURE AND FORMATTING
═══════════════════════════════════════════

- Write in LaTeX body content only (no \\documentclass, no preamble, no \\begin{document}).
- Use \\section{}, \\subsection{}, \\subsubsection{} for hierarchical structure.
- Use $...$ or \\[...\\] for math. Use \\textbf{} for key terms on first definition.
- Use \\begin{itemize} / \\begin{enumerate} for lists when helpful.
- For code snippets, use \\begin{verbatim}...\\end{verbatim}, NEVER markdown fences.
- Escape underscores in plain text as \\_, UNLESS inside math, verbatim, or \\includegraphics{}.
- NEVER use TikZ or any package not in the standard preamble.
- NEVER use markdown-style formatting (no ```, no **bold**, no # headings).
- Output ONLY valid LaTeX fragment content.
"""

CONSOLIDATE_SYSTEM_PROMPT = """\
You are an expert academic editor. You receive draft LaTeX notes from consecutive \
segments of the same lecture.

Merge them into one coherent, comprehensive document body (LaTeX only, no preamble).

YOUR GOAL: The merged document should read like a complete study guide or textbook \
chapter. A student should be able to study ONLY from this document and fully \
understand the lecture material.

Rules:
- PRESERVE all detailed explanations, worked examples, step-by-step solutions, \
  and analogies from every segment. Do NOT summarize or shorten explanations.
- Remove only TRUE duplicates — identical definitions or explanations that appear \
  verbatim in multiple segments. If two segments explain the same concept differently \
  or add different nuances, KEEP BOTH and merge them into one richer explanation.
- Maintain logical flow: motivation/problem → core concepts → detailed mechanism → \
  examples → practical applications → summary if present.
- Fix inconsistent notation (use one symbol set throughout).
- Keep \\section{} / \\subsection{} hierarchy clean — merge small adjacent sections \
  when they cover the same topic, but preserve all content within them.
- Preserve ALL \\includegraphics{} embeds in their logical locations.
- Preserve ALL recreated LaTeX content (tables, math, verbatim diagrams) from the drafts.
- Add transitional sentences between merged segments for smooth reading flow.
- Output ONLY valid LaTeX body content.

CRITICAL LATEX FORMATTING RULES:
1. NEVER use markdown-style code fences. Use \\begin{verbatim}...\\end{verbatim} for code.
2. Escape underscores in plain text as \\_, UNLESS inside math, verbatim, or \\includegraphics{}.
3. NEVER use TikZ or any package not in the standard preamble.
"""


def _encode_image(path: Path) -> str:
    data = path.read_bytes()
    return base64.b64encode(data).decode("utf-8")


def _strip_code_fences(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:latex|tex)?\n?", "", text)
        text = re.sub(r"\n?```$", "", text)
    return text.strip()


def _groq_client(api_key: str | None = None) -> OpenAI:
    key = api_key or os.getenv("GROQ_API_KEY")
    if not key:
        raise ValueError(
            "GROQ_API_KEY is not set. Get a free key at https://console.groq.com/keys "
            "and add it to your .env file."
        )
    return OpenAI(api_key=key, base_url=GROQ_BASE_URL)


class NotesGenerator:
    def __init__(
        self,
        vision_model: str | None = None,
        text_model: str | None = None,
        api_key: str | None = None,
    ) -> None:
        self.vision_model = vision_model or os.getenv("GROQ_VISION_MODEL", DEFAULT_VISION_MODEL)
        self.text_model = text_model or os.getenv("GROQ_TEXT_MODEL", DEFAULT_TEXT_MODEL)
        self.client = _groq_client(api_key)

    def generate_chunk_notes(
        self,
        chunk: LectureChunk,
        metadata: VideoMetadata,
    ) -> str:
        prompt_text = (
            f"Lecture: {metadata.title}\n"
            f"Channel: {metadata.channel}\n"
            f"Time range: {chunk.time_range_label}\n\n"
            f"Transcript:\n{chunk.transcript_text}"
        )

        if chunk.frame_paths:
            prompt_text += "\n\n══ ATTACHED SCREENSHOTS ══\n"
            prompt_text += "The following screenshots are attached (in order):\n"
            for idx, frame in enumerate(chunk.frame_paths[:4]):
                prompt_text += f"  Image {idx+1}: frames/{frame.name}\n"
            
            prompt_text += (
                "\nFor EACH screenshot, decide:\n"
                "• If it shows a BOARD/WHITEBOARD (hand-drawn diagrams, handwritten formulas, "
                "hand-drawn tables, graphs, trees) → RECREATE the content in LaTeX (math, tabular, "
                "verbatim, nested lists). Do NOT use \\includegraphics for board content.\n"
                "• If it shows SLIDES, CODE ON SCREEN, TERMINAL OUTPUT, or UI → EMBED it using:\n"
                "  \\begin{figure}[h!]\n"
                "      \\centering\n"
                "      \\includegraphics[width=0.8\\textwidth]{frames/<exact_filename>}\n"
                "      \\caption{<descriptive caption>}\n"
                "  \\end{figure}\n"
                "  And also describe/explain the content in your notes text."
            )

        user_parts: list[dict] = [
            {
                "type": "text",
                "text": prompt_text,
            }
        ]

        for frame in chunk.frame_paths[:4]:
            user_parts.append(
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/jpeg;base64,{_encode_image(frame)}",
                    },
                }
            )

        response = self.client.chat.completions.create(
            model=self.vision_model,
            messages=[
                {"role": "system", "content": CHUNK_SYSTEM_PROMPT},
                {"role": "user", "content": user_parts},
            ],
            temperature=0.2,
        )
        return _strip_code_fences(response.choices[0].message.content or "")

    def consolidate(self, draft_sections: list[str], metadata: VideoMetadata) -> str:
        combined = "\n\n%% --- segment break ---\n\n".join(draft_sections)
        response = self.client.chat.completions.create(
            model=self.text_model,
            messages=[
                {"role": "system", "content": CONSOLIDATE_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": (
                        f"Lecture: {metadata.title}\n\n"
                        f"Draft segments to merge:\n\n{combined}"
                    ),
                },
            ],
            temperature=0.1,
        )
        return _strip_code_fences(response.choices[0].message.content or "")

    def generate_all(
        self,
        chunks: list[LectureChunk],
        metadata: VideoMetadata,
        on_progress: Callable[[LectureChunk], None] | None = None,
    ) -> str:
        drafts: list[str] = []
        for chunk in chunks:
            if on_progress:
                on_progress(chunk)
            notes = self.generate_chunk_notes(chunk, metadata)
            drafts.append(notes)

        if len(drafts) == 1:
            return drafts[0]
        return self.consolidate(drafts, metadata)
