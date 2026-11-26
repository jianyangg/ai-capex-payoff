"""Draw the blind test set and split it between the three labellers (Step 18).

Run with:  python -m src.llm.draw_test_set --source sec
           python -m src.llm.draw_test_set --source call
(after the LLM has labelled that source with label_units.py)

In the full run only the SEC set was used, and the three people never labelled
it: by a team decision on 25 Nov 2026, Claude Fable 5.2 labelled the 250 SEC
units blind, and score_accuracy.py --answers scores against those labels
(labeling/test_250_answers_fable.csv). The sheets below are still written.

The test set answers one question: do the LLM's stages match what a careful
person reading the same text would say? So it is drawn at random from the
units the LLM labelled, 250 SEC units and 100 call units, the same number
from every calendar year, as draw_sheet.py does for the earlier sheets.

Three things keep the check honest:

- No reuse. A unit on an earlier sheet (guide_check_10, dev_50,
  dev_testing_10) is never drawn. The prompt was tuned on those, so the LLM
  would look better on them than it really is.
- Blind. A sheet holds the unit's id and text and blank label columns,
  nothing else. Of the LLM's saved labels this script keeps only the unit
  ids (to know which units were labelled), and it never opens the keyword
  baseline's labels, so neither can leak into a form. Seeing a label pulls
  a person towards agreeing with it.
- Agreement between people is measured again. 50 of the SEC units go to two
  labellers each. They sit in random positions on both people's sheets with
  no marker, so nobody labels them with extra care.

For each labeller it writes a sheet (<set>_sheet_<name>.csv) and the form
built from it (<set>_sheet_<name>_form.html), plus <set>_assignment.csv,
which lists who labels which unit by unit id only. score_accuracy.py reads
the assignment to find the doubly labelled units.

Where the files go (the licence rule): SEC filings are public, so the SEC
files go in labeling/ in the repo. Earnings-call text is WRDS data, so every
call file goes under <data_root>/labeling/ (the private bucket in the cloud
run) and each labeller copies their own form to their own laptop. This
script prints counts only.

If the pass rule fails and the prompt is changed, the plan asks for a new
test set. Give the new one a new name and seed in BLIND_SETS, and add the
old one's units to its exclusions; never relabel or reuse the old one.
"""

import argparse
import random
from itertools import combinations
from typing import NamedTuple

import pandas as pd

from src.common.config import Config, load_config
from src.common.paths import data_path, read_parquet, write_csv
from src.llm.build_units import SOURCE_CALL, SOURCE_SEC, year_of
from src.llm.draw_sheet import (
    LABEL_COLUMNS,
    LABELING_DIR,
    SHEET_YEARS,
    SHEETS,
    Sheet,
    draw_units,
    read_filing_list,
    sec_sheet,
    unit_ids_on_sheets,
)
from src.llm.label_form import write_form
from src.llm.label_units import labels_folder, read_labels

# The three team members, by the initials their answer files already use.
LABELLERS = ["jl", "vd", "wd"]

# One labeller reads a unit, or two do. Two is enough to measure agreement
# (Cohen's kappa compares exactly two raters) and costs the least extra work.
LABELLERS_PER_SHARED_UNIT = 2

# The seed of every random choice below: which units are drawn, who labels
# which, and the order on each sheet. Fixed so that a rerun gives the same
# sheets, and kept apart from the config's sample.random_seed so that
# changing how firms are sampled can never reshuffle a test set people have
# already started labelling. 6893 is the course number, 18 the plan's step.
TEST_SET_SEED = 689318


class BlindSet(NamedTuple):
    """One source's test set: how many units, and how many of them two people label."""

    name: str  # the start of every file name of this set
    n_units: int  # units drawn in total
    n_shared: int  # of those, units labelled by two people


# The plan's numbers (Step 18): 250 SEC units with 50 labelled twice, and 100
# call units. The plan measures human agreement on SEC units only, so no call
# unit is labelled twice.
BLIND_SETS = {
    SOURCE_SEC: BlindSet("test_250", n_units=250, n_shared=50),
    SOURCE_CALL: BlindSet("test_calls_100", n_units=100, n_shared=0),
}

ASSIGNMENT_COLUMNS = ["unit_id", "labeller"]


# ---------------------------------------------------------------- where files go


def blind_set_folder(cfg: Config, source: str) -> str:
    """Return the folder of one source's test-set files.

    SEC text is public, so its files go in the repo's labeling/ folder. Call
    text is WRDS data, so its files go under data_root and never in the repo.
    """
    return str(LABELING_DIR) if source == SOURCE_SEC else data_path(cfg, "labeling")


def assignment_path(cfg: Config, source: str) -> str:
    return f"{blind_set_folder(cfg, source)}/{BLIND_SETS[source].name}_assignment.csv"


def labeller_sheet_path(cfg: Config, source: str, labeller: str) -> str:
    return f"{blind_set_folder(cfg, source)}/{BLIND_SETS[source].name}_sheet_{labeller}.csv"


def answers_path(cfg: Config, source: str, labeller: str) -> str:
    """Where a labeller saves the form's answers: the name the form's Download button gives the file."""
    return labeller_sheet_path(cfg, source, labeller).removesuffix(".csv") + "_answers.csv"


# ----------------------------------------------------------------- the pure parts


def blind_sheet(source: str) -> Sheet:
    """Describe the draw for one source: the same number of units from each year of SHEET_YEARS."""
    n_units, n_years = BLIND_SETS[source].n_units, len(SHEET_YEARS)
    assert n_units % n_years == 0, f"{n_units} units cannot be spread evenly over {n_years} years"
    return Sheet(SHEET_YEARS, n_units // n_years, source=source)


def draw_blind_units(
    units: pd.DataFrame, llm_labelled_ids: set[str], earlier_ids: set[str], source: str, seed: int
) -> pd.DataFrame:
    """Draw one source's test units from the units the LLM labelled, skipping earlier sheets.

    A unit the LLM tried and failed to label (saved with an error) stays in
    the pool. Leaving those out would hide the LLM's failures from the
    accuracy check; score_accuracy.py counts each as a wrong answer.
    """
    labelled = units[units.unit_id.isin(llm_labelled_ids)]
    return draw_units(labelled, blind_sheet(source), earlier_ids, seed)


def split_between_labellers(
    unit_ids: list[str], labellers: list[str], n_shared: int, seed: int
) -> dict[str, list[str]]:
    """Give every unit to one labeller, or to two for `n_shared` of them; return each one's list in reading order.

    How it works, with 250 units, 50 shared and three people:

    1. Shuffle the units. The first 50 become the shared ones, so which
       units are shared is random.
    2. Deal the shared units to the pairs of people in turn: (jl, vd),
       (jl, wd), (vd, wd), (jl, vd), ... Every pair then shares about the
       same number, so the agreement score is not one pair's score.
    3. Give each remaining unit to whoever has the fewest so far, which evens
       out the workload (100 each here).
    4. Shuffle each person's list. Shared units end up scattered among the
       others, and nothing on a sheet says which they are.
    """
    assert len(set(unit_ids)) == len(unit_ids), "a unit appears twice in the draw"
    assert n_shared <= len(unit_ids), "more shared units than units"
    rng = random.Random(seed)
    # Sorted first, so the result depends on which units were drawn and on
    # the seed, never on the order the caller happened to pass them in.
    shuffled = rng.sample(sorted(unit_ids), len(unit_ids))
    shared, single = shuffled[:n_shared], shuffled[n_shared:]

    lists: dict[str, list[str]] = {name: [] for name in labellers}
    pairs = list(combinations(labellers, LABELLERS_PER_SHARED_UNIT))
    for i, unit_id in enumerate(shared):
        for name in pairs[i % len(pairs)]:
            lists[name].append(unit_id)
    for unit_id in single:
        # min() returns the first of several equally short lists, so ties go
        # to whoever comes first in `labellers`, the same way on every run.
        min(lists.values(), key=len).append(unit_id)
    for own_list in lists.values():
        rng.shuffle(own_list)
    return lists


def assignment_table(lists: dict[str, list[str]]) -> pd.DataFrame:
    """Return who labels what as rows of (unit_id, labeller). A shared unit has two rows."""
    rows = [(unit_id, name) for name, own_list in lists.items() for unit_id in own_list]
    return pd.DataFrame(rows, columns=ASSIGNMENT_COLUMNS).sort_values(ASSIGNMENT_COLUMNS, ignore_index=True)


def call_sheet(drawn: pd.DataFrame) -> pd.DataFrame:
    """Lay drawn call units out as a sheet: id, text and blank label columns.

    No company name or date is shown. The guide's rule 7 says to judge only
    the text in the unit, and joining a name on would mean one more WRDS
    table in a file that leaves the bucket.
    """
    return drawn[["unit_id", "text"]].assign(**dict.fromkeys(LABEL_COLUMNS, ""))


def labeller_sheet(sheet: pd.DataFrame, own_list: list[str]) -> pd.DataFrame:
    """Return one labeller's rows of the full sheet, in that labeller's reading order."""
    return sheet.set_index("unit_id").loc[own_list].reset_index()


# ------------------------------------------------------------------------ main


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", choices=list(BLIND_SETS), required=True)
    source = parser.parse_args().source
    test_set = BLIND_SETS[source]

    cfg = load_config()
    units = read_parquet(data_path(cfg, "derived", "units.parquet"))
    llm_labelled_ids = set(read_labels(labels_folder(cfg, source))["unit_id"])
    # Every earlier sheet holds SEC units only, so they exclude nothing from a call draw.
    earlier_ids = unit_ids_on_sheets(list(SHEETS))

    drawn = draw_blind_units(units, llm_labelled_ids, earlier_ids, source, TEST_SET_SEED)
    assert len(drawn) == test_set.n_units
    sheet = sec_sheet(drawn, read_filing_list(cfg)) if source == SOURCE_SEC else call_sheet(drawn)

    lists = split_between_labellers(list(drawn.unit_id), LABELLERS, test_set.n_shared, TEST_SET_SEED)
    write_csv(assignment_table(lists), assignment_path(cfg, source))
    for name, own_list in lists.items():
        path = labeller_sheet_path(cfg, source, name)
        write_csv(labeller_sheet(sheet, own_list), path)
        form = write_form([path], drafts=[], data_root=cfg.data_root)
        print(f"{name}: {len(own_list)} units. Sheet {path}, form {form}")

    print(f"Drew {len(drawn)} {source} units, {test_set.n_shared} of them labelled by two people. Per year:")
    print(drawn.groupby(year_of(drawn.quarter)).size().to_string())
    print(f"Who labels what (unit ids only): {assignment_path(cfg, source)}")


if __name__ == "__main__":
    main()
