from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from yt_notes.youtube import VideoMetadata


def _escape_latex(text: str) -> str:
    replacements = {
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_",
        "{": r"\{",
        "}": r"\}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
        "\\": r"\textbackslash{}",
    }
    return "".join(replacements.get(ch, ch) for ch in text)


def render_latex(
    body: str,
    metadata: VideoMetadata,
    template_dir: Path,
) -> str:
    env = Environment(
        loader=FileSystemLoader(str(template_dir)),
        autoescape=select_autoescape(default=False),
    )
    template = env.get_template("notes.tex.j2")
    return template.render(
        title=_escape_latex(metadata.title),
        channel=_escape_latex(metadata.channel),
        video_url=metadata.url,
        body=body,
    )


def compile_pdf(tex_path: Path, output_dir: Path | None = None) -> Path:
    pdflatex_cmd = shutil.which("pdflatex")
    
    # Common macOS TeX installation path fallback (BasicTeX / MacTeX)
    if pdflatex_cmd is None:
        mac_texbin = Path("/Library/TeX/texbin/pdflatex")
        if mac_texbin.exists():
            pdflatex_cmd = str(mac_texbin)

    if pdflatex_cmd is None:
        raise FileNotFoundError(
            "pdflatex is required to build the PDF. Install a TeX distribution "
            "(MacTeX, TeX Live, or MiKTeX) and retry."
        )

    work_dir = output_dir or tex_path.parent
    for _ in range(2):
        subprocess.run(
            [
                pdflatex_cmd,
                "-interaction=nonstopmode",
                "-output-directory",
                str(work_dir),
                str(tex_path),
            ],
            check=False,
            capture_output=True,
        )

    pdf_path = work_dir / tex_path.with_suffix(".pdf").name
    if not pdf_path.exists():
        log_path = work_dir / tex_path.with_suffix(".log").name
        log_tail = log_path.read_text(errors="replace")[-2000:] if log_path.exists() else ""
        raise RuntimeError(f"PDF compilation failed.\n\nLog tail:\n{log_tail}")
    return pdf_path


def sanitize_body(body: str) -> str:
    """Remove accidental document wrappers the model might emit, and sanitize common LLM errors."""
    body = re.sub(r"\\begin\{document\}", "", body)
    body = re.sub(r"\\end\{document\}", "", body)
    body = re.sub(r"\\documentclass\{[^}]+\}", "", body)

    # Replace markdown code blocks (e.g., ```python ... ```) with LaTeX verbatim
    body = re.sub(
        r"```(?:[a-zA-Z0-9+#-]+)?\n(.*?)\n```",
        r"\\begin{verbatim}\n\1\n\\end{verbatim}",
        body,
        flags=re.DOTALL,
    )

    # Replace single backticks with \texttt{...} and escape underscores inside them
    def replace_backticks(match):
        content = match.group(1)
        # Normalize: convert any existing escaped underscores (\_ or \\_) to normal underscores (_) first
        content = re.sub(r"\\+_", "_", content)
        # Now escape all underscores with a single backslash
        content = content.replace("_", r"\_")
        return rf"\texttt{{{content}}}"

    body = re.sub(r"`([^`\n]+)`", replace_backticks, body)
    return body.strip()
