#!/usr/bin/env python3
"""
Render each slide of a deck HTML to its own PNG (1920x1080).

Usage:
    python3 render_per_slide.py <deck.html> [output_dir]
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

def _find_chrome():
    """Auto-detect Chrome/Chromium across macOS, Windows, Linux."""
    env = os.environ.get("CHROME_PATH")
    if env and Path(env).exists():
        return env
    candidates = [
        # macOS
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        # Windows
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        # Linux
        "/usr/bin/google-chrome",
        "/usr/bin/chromium-browser",
        "/usr/bin/chromium",
    ]
    for c in candidates:
        if c and Path(c).exists():
            return c
    for name in ("google-chrome", "chromium", "chromium-browser", "chrome"):
        p = shutil.which(name)
        if p:
            return p
    raise SystemExit("Chrome/Chromium not found. Install from https://google.com/chrome or set CHROME_PATH env var.")


CHROME = _find_chrome()


def split_slides(html_path: Path):
    """Return (head, slide_html_list) where head is everything <body>'s outer
    chrome (DOCTYPE + html head with CSS) and slide_html_list is each
    <div class="slide-frame">...</div> body."""
    raw = html_path.read_text()
    head_match = re.search(r"^(.*?<body[^>]*>)", raw, re.DOTALL)
    body_start = head_match.end() if head_match else 0
    body_end_match = re.search(r"</body>", raw)
    body_end = body_end_match.start() if body_end_match else len(raw)

    head = raw[:body_start]
    # Per-slide shim — neutralize the deck scaling so each slide renders
    # at native 1920×1080 in a single-slide window.
    per_slide_shim = """
<style>
  .deck { padding: 0 !important; gap: 0 !important; }
  .slide-frame { transform: none !important; margin: 0 !important; box-shadow: none !important; }
</style>
"""
    head = head.replace("</head>", per_slide_shim + "</head>")
    slides = re.findall(r'<div class="slide-frame">[\s\S]*?</div>(?=\s*<div class="slide-frame"|\s*</div>\s*</body>|\s*$)', raw[body_start:body_end])
    if not slides:  # fallback
        slides = re.findall(r'<div class="slide-frame">[\s\S]*?</div>', raw[body_start:body_end])
    tail = "</body></html>"
    return head, slides, tail


def render_slide(head: str, slide_html: str, out_png: Path, tmpdir: Path, idx: int):
    one_page = f"{head}\n<div class='deck'>{slide_html}</div>\n</body></html>"
    tmp_html = tmpdir / f"slide_{idx:02d}.html"
    tmp_html.write_text(one_page)
    subprocess.run(
        [
            CHROME, "--headless", "--disable-gpu", "--no-sandbox",
            "--hide-scrollbars",
            "--window-size=1920,1080",
            "--force-device-scale-factor=2",
            f"--screenshot={out_png}",
            "--virtual-time-budget=8000",
            f"file://{tmp_html}",
        ],
        check=False, capture_output=True,
    )


def main():
    if len(sys.argv) < 2:
        print("Usage: render_per_slide.py <deck.html> [output_dir]")
        sys.exit(1)
    html_path = Path(sys.argv[1]).resolve()
    outdir = Path(sys.argv[2]) if len(sys.argv) > 2 else html_path.parent / (html_path.stem + "_slides")
    outdir.mkdir(parents=True, exist_ok=True)
    head, slides, _ = split_slides(html_path)
    print(f"Rendering {len(slides)} slides from {html_path.name}")
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        for i, s in enumerate(slides, 1):
            out = outdir / f"slide_{i:02d}.png"
            render_slide(head, s, out, td, i)
            print(f"  ✓ {out}")
    print(f"Done. PNGs in {outdir}")


if __name__ == "__main__":
    main()
