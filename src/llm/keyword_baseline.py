"""Label every unit with fixed keyword rules, the baseline the LLM must beat (Step 17).

Run with:  python -m src.llm.keyword_baseline

Earlier studies measure AI adoption by counting AI words in filings and
calls. Every unit here already mentions AI (build_units.py drops the rest),
so counting alone would call every unit adoption. The baseline goes one step
further and looks for words that usually signal a stage:

- `using`   if the unit matches a deployment word ("deployed", "launched", ...);
- `testing` else, if it matches a trial word ("pilot", "beta", ...);
- `talks`   otherwise.

The rules are the execution plan's, written before anyone looks at the
Step 18 test set, and they must not change afterwards: a baseline tuned on
the test set would no longer be a fair "simple method". The words are
matched anywhere in the unit, whether or not they describe AI. That is the
weakness the LLM is meant to fix: "we launched a new store" next to an AI
risk sentence makes the baseline say `using`.

It writes <data_root>/derived/baseline_labels.parquet with unit_id, source
and baseline_stage, and prints counts per stage and source, plus the
baseline's score on the hand-labelled development set (SEC text only). It
never prints unit text, so it is safe to run on call units.
"""

import re

import pandas as pd
from sklearn.metrics import cohen_kappa_score

from src.common.config import load_config
from src.common.paths import data_path, read_parquet, write_parquet
from src.llm.prompt import build_prompt, read_dev_set, units_shown_in_prompt

# The plan's rules, checked in this order: the first that matches wins.
# \b...\b keeps a word from matching inside a longer one ("beta" in "alphabetical").
USING_WORDS = re.compile(
    r"\b(?:deployed|launched|in production|rolled out|generally available|now use|have implemented)\b",
    re.IGNORECASE,
)
TESTING_WORDS = re.compile(
    r"\b(?:pilot|trial|testing|proof of concept|beta|preview|developing|experiment)\b",
    re.IGNORECASE,
)
STAGE_RULES = [("using", USING_WORDS), ("testing", TESTING_WORDS)]
DEFAULT_STAGE = "talks"

OUTPUT_COLUMNS = ["unit_id", "source", "baseline_stage"]


def baseline_stage(text: str) -> str:
    """Return the stage of the first rule whose words appear in the text."""
    for stage, words in STAGE_RULES:
        if words.search(text):
            return stage
    return DEFAULT_STAGE


def label_units(units: pd.DataFrame) -> pd.DataFrame:
    return units.assign(baseline_stage=units["text"].map(baseline_stage))[OUTPUT_COLUMNS]


def dev_score(dev_set: pd.DataFrame, scored_ids: set[str]) -> str:
    """Score the baseline on the hand labels of the given development units.

    The LLM's --dev report leaves out the units its prompt answers, so the
    baseline is scored on the same units for a like-for-like comparison.
    """
    scored = dev_set[dev_set["unit_id"].isin(scored_ids)]
    predicted = scored["text"].map(baseline_stage)
    accuracy = (predicted == scored["stage"]).mean()
    kappa = cohen_kappa_score(scored["stage"], predicted)
    confusion = pd.crosstab(scored["stage"].rename("human"), predicted.rename("baseline"))
    return (
        f"Baseline on the {len(scored)} development units the LLM is scored on:\n"
        f"Stage accuracy:      {accuracy:.1%}\n"
        f"Stage Cohen's kappa: {kappa:.3f}\n"
        f"{confusion.to_string()}"
    )


def main() -> None:
    cfg = load_config()
    units = read_parquet(data_path(cfg, "derived", "units.parquet"), columns=["unit_id", "source", "text"])
    labels = label_units(units)
    output = data_path(cfg, "derived", "baseline_labels.parquet")
    write_parquet(labels, output)

    print(f"Wrote {len(labels):,} baseline labels to {output}")
    print(pd.crosstab(labels["baseline_stage"], labels["source"], margins=True).to_string())

    dev_set = read_dev_set()
    shown = units_shown_in_prompt(build_prompt().system, dev_set)
    print(dev_score(dev_set, set(dev_set["unit_id"]) - shown))


if __name__ == "__main__":
    main()
