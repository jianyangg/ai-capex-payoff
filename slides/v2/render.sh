#!/bin/zsh
# Build the deck, export it to PDF with Keynote, and render each page to PNG for review.
set -e
cd "$(dirname "$0")/../.."
.venv/bin/python slides/v2/make_charts_v2.py
.venv/bin/python slides/v2/build_deck_v2.py
V2="$PWD/slides/v2"
rm -f "$V2/ai-capex-payoff-slides-v2.pdf"
osascript -e 'tell application "Keynote"' -e "set d to open POSIX file \"$V2/ai-capex-payoff-slides-v2.pptx\"" -e "export d to POSIX file \"$V2/ai-capex-payoff-slides-v2.pdf\" as PDF" -e 'close d saving no' -e 'end tell'
