"""The demo says each fact one way, on every screen.

The demo (docs/demo/) told the same story in two places that drifted apart:
a caption said the GPU was "our own" while the box under it said "a rented
Colab GPU", and a caption said the GPU labelling was run by hand while
claiming Airflow ran that phase. These tests pin down the wording decisions
made in the 10 Dec 2026 review, so a later edit cannot bring the conflicts
back without a test failing.

1. Two system-view captions exist twice: in demo.js (shown under the demo's
   title) and in systems.html (shown when that page is opened on its own).
   Each pair must match word for word.
2. Phrases that were found to contradict another screen must not return.
   Each one is listed with the reason it is wrong.
"""
import re
from pathlib import Path

import pytest

DEMO = Path(__file__).resolve().parents[1] / "docs" / "demo"

# Captions that appear in both files as plain string literals. They are
# identified by their opening words, which are unique in each file.
SHARED_CAPTION_STARTS = [
    "*SEC* snippets went to the OpenAI API.",   # the labelling race
    "One Airflow trigger runs phases 1 to 6.",  # the whole pipeline, phase by phase
]

# Phrase -> why it contradicts the rest of the demo. Matched without regard to case.
RETIRED_PHRASES = {
    "our own gpu": "the GPU is a Colab GPU we rent; what is ours is the open model we run on it",
    "rented colab": "say 'Colab GPU' everywhere, one name for one thing",
    "on our own *vllm* server": "say 'an open model we run ... on a Colab GPU'",
    "400 pieces": "Spark's 400 units of work are 'tasks'; 'pieces' means cut text at the snippet step",
    "a piece of about 130 reports": "Spark's units of work are 'tasks'",
    "runs the first 6, and the gpu labelling": "Airflow runs phase 4 but waits for the call labels made by hand",
    "reran the whole pipeline": "the rerun skipped the downloads and reused the labels",
    "in a product it sells": "clashes with the testing stage's 'AI product not yet on sale'",
    "our paragraph": "by step 5 the followed text is a snippet, not a paragraph",
    "through all ${data.stages.length} stages": "the followed report paragraph never goes through the call labelling",
}


def literal_starting_with(text: str, start: str) -> str:
    """The one double-quoted string literal in `text` that begins with `start`."""
    found = re.findall(r'"(' + re.escape(start) + r'[^"]*)"', text)
    assert len(found) == 1, f"expected one caption starting {start!r}, found {len(found)}"
    return found[0]


@pytest.mark.parametrize("start", SHARED_CAPTION_STARTS)
def test_shared_captions_match(start):
    demo = (DEMO / "demo.js").read_text()
    systems = (DEMO / "systems.html").read_text()
    assert literal_starting_with(demo, start) == literal_starting_with(systems, start)


def without_comments(text: str) -> str:
    """The file with its code comments taken out, so only words that can reach
    the screen are checked. Comments may quote a retired phrase to explain why
    it went. A `//` counts as a comment only after a space or at a line start,
    so the `//` in "https://" is kept."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)   # /* CSS and JS block comments */
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)    # <!-- HTML comments -->
    return re.sub(r"(^|\s)//[^\n]*", r"\1", text)       # // JS line comments


@pytest.mark.parametrize("phrase", sorted(RETIRED_PHRASES))
def test_retired_phrase_is_gone(phrase):
    for name in ["demo.js", "index.html", "systems.html"]:
        text = without_comments((DEMO / name).read_text()).lower()
        assert phrase not in text, f"{name} says {phrase!r}: {RETIRED_PHRASES[phrase]}"
