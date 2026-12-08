#!/usr/bin/env bash
# Make the icon files from the drawings in src/afterglow_dump/branding:
#
#   dump-icon.png   256 px, the window icon and the AppImage's .DirIcon
#   dump-icon.ico   16 to 256 px, the Windows executable's icon and the window icon
#   dump-icon.icns  32 to 1024 px, the macOS app's icon (Pillow writes no 16 px one;
#                   macOS draws 16 from the 32 px drawing)
#
# 16, 24 and 32 px come from their own drawings (dump-icon-16/24/32.svg), simplified
# and set on the pixel grid; the large one, dump-icon.svg, does every other size. Each
# size is drawn from its SVG, not scaled down from a bigger one. Run it after changing
# a drawing and commit what it writes. Needs rsvg-convert and Pillow.
set -euo pipefail

BRANDING="$(cd "$(dirname "$0")/../src/afterglow_dump/branding" && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

for size in 16 24 32 48 64 128 256 512 1024; do
  drawing="$BRANDING/dump-icon-$size.svg"
  [ -f "$drawing" ] || drawing="$BRANDING/dump-icon.svg"
  rsvg-convert -w "$size" -h "$size" "$drawing" -o "$WORK/$size.png"
done

cp "$WORK/256.png" "$BRANDING/dump-icon.png"
python3 - "$WORK" "$BRANDING" <<'EOF'
import sys
from PIL import Image
work, branding = sys.argv[1:]
drawn = {size: Image.open(f"{work}/{size}.png") for size in (16, 24, 32, 48, 64, 128, 256, 512)}
ico = (16, 24, 32, 48, 64, 128, 256)
drawn[256].save(f"{branding}/dump-icon.ico", format="ICO", sizes=[(s, s) for s in ico],
                append_images=[drawn[s] for s in ico])
Image.open(f"{work}/1024.png").save(f"{branding}/dump-icon.icns", format="ICNS",
                                    append_images=[drawn[s] for s in (16, 32, 64, 128, 256, 512)])
EOF
ls -l "$BRANDING"
