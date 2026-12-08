#!/bin/zsh
# Rebuild, export with Keynote, and render 70 dpi PNGs into the folder given as $1 for review.
set -e
"$(dirname "$0")/render.sh"
mkdir -p "$1"
pdftoppm -r 70 -png "$(dirname "$0")/ai-capex-payoff-slides-v2.pdf" "$1/s"
