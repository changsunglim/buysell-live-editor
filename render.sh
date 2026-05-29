#!/bin/bash
# Render HTML deck → high-quality per-slide PNGs (3840×2160, 2× DPR) → composed PDF.
# This is the ONLY supported export path. Chrome --print-to-pdf is NOT used
# because it loses blur/gradient/shadow CSS effects.
#
# Usage: ./render.sh <deck.html> [output_dir]
# Outputs:
#   <output_dir>/<deck>_slides/slide_NN.png   (3840×2160 each)
#   <output_dir>/deck.pdf                      (1440×810pt page, lossless raster)

set -euo pipefail

HTML_IN="${1:?Usage: render.sh <deck.html> [output_dir]}"
HTML="$(cd "$(dirname "$HTML_IN")" && pwd)/$(basename "$HTML_IN")"
STEM="$(basename "${HTML%.*}")"
OUTDIR_RAW="${2:-$(dirname "$HTML")/${STEM}_pdf}"
mkdir -p "$OUTDIR_RAW"
OUTDIR="$(cd "$OUTDIR_RAW" && pwd)"
SLIDES_DIR="$(dirname "$HTML")/${STEM}_slides"
ROOT="$(cd "$(dirname "$0")" && pwd)"

echo "▸ Rendering per-slide PNGs (3840×2160) → $SLIDES_DIR"
python3 "$ROOT/render_per_slide.py" "$HTML" "$SLIDES_DIR"

PNG_COUNT=$(ls "$SLIDES_DIR"/slide_*.png 2>/dev/null | wc -l | tr -d ' ')
if [ "$PNG_COUNT" -eq 0 ]; then
  echo "✗ No PNGs produced — aborting." >&2
  exit 1
fi
echo "✓ $PNG_COUNT PNGs"

echo "▸ Composing PDF (lossless, 16:9 1440×810pt) → $OUTDIR/deck.pdf"
# 1440×810pt = 20"×11.25" @ 72pt/in = 1920×1080 @ 96dpi (16:9 PPT)
( cd "$SLIDES_DIR" && img2pdf $(ls slide_*.png | sort) --pagesize 1440x810 -o "$OUTDIR/deck.pdf" )

SIZE=$(ls -lh "$OUTDIR/deck.pdf" | awk '{print $5}')
echo "✓ PDF: $OUTDIR/deck.pdf ($SIZE, $PNG_COUNT pages)"
