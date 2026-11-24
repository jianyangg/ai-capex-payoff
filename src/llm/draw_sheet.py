"""Draw a sheet of SEC units for people to label by hand (Steps 14, 15 and 18).

Run with:  python -m src.llm.draw_sheet <sheet name>    e.g.  dev_50
(after `python -m src.llm.build_units`)

Each hand-labelled set the plan needs is a "sheet" in SHEETS below:

- guide_check_10  Step 14: 10 units to check the labelling guide reads the
                  same way to everyone who uses it;
- dev_50          Step 15: 50 units with known labels, used to tune the LLM
                  prompt and to pick its worked examples. Never used to
                  report accuracy, since a prompt tuned on them looks good on
                  them;
- dev_testing_10  Step 15 top-up: 10 units that use pilot or prototype words.
                  The random dev_50 had no `testing` unit (measured: only 45 of
                  4,357 SEC units from 2022 to 2026 use such words), so the
                  prompt would have no testing example to learn from. These
                  are chosen by keyword, so they are tuning examples only and
                  never stand for the whole population.

Only SEC units are drawn here, because filings are public and these sheets go
in the repo, while call text is WRDS data and may not. The Step 18 test set
(250 SEC units and 100 call units) is drawn by draw_test_set.py, which
reuses draw_units below and keeps the call sheets under data_root. Each sheet takes the same
number of units from every calendar year it covers, so early talk about AI
and the later years when real use shows up are both in it. A unit already on
an earlier sheet is never drawn again, so no unit is labelled twice and the
tuning set never overlaps a check set.

It writes labeling/<sheet>.csv with blank stage, use_type and evidence
columns, the input that label_form.py turns into a form.
"""

import argparse
import re
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from src.common.config import Config, load_config
from src.common.paths import data_path, read_parquet
from src.llm.build_units import SOURCE_SEC, year_of

LABELING_DIR = Path("labeling")

# Words that describe a pilot, prototype or limited release. They pick the
# top-up sheet; they decide no label.
TESTING_WORDS = re.compile(
    r"\b(?:pilot(?:s|ing|ed)?|prototypes?|beta|proof[- ]of[- ]concept|preview|"
    r"early access|experiment(?:s|ing|al)?|limited release)\b",
    re.IGNORECASE,
)


class Sheet(NamedTuple):
    years: range  # calendar years covered
    per_year: int  # units drawn from each year
    pattern: re.Pattern | None = None  # if set, only units whose text matches
    # Which kind of unit is drawn. Every sheet in SHEETS is SEC text; the one
    # call sheet is the Step 18 test set of draw_test_set.py, which never
    # writes inside the repo.
    source: str = SOURCE_SEC


# The calendar years every sheet covers: 2022 to 2026, the years of the
# plan's Step 15 (ChatGPT came out in November 2022). range() leaves out its
# end, so 2027 is not included.
SHEET_YEARS = range(2022, 2027)

# The order is the order the plan draws them in; each sheet excludes the
# units of the sheets before it.
SHEETS = {
    "guide_check_10": Sheet(SHEET_YEARS, 2),
    "dev_50": Sheet(SHEET_YEARS, 10),
    "dev_testing_10": Sheet(SHEET_YEARS, 2, TESTING_WORDS),
}

# Shown to the labeller so they know which filing a unit comes from.
FILING_COLUMNS = ["accession", "company_name", "form", "filed_date"]
# Left blank for the labeller to fill in, following labeling_guide.md.
LABEL_COLUMNS = ["stage", "use_type", "evidence"]


def sheet_path(name: str) -> Path:
    return LABELING_DIR / f"{name}.csv"


def unit_ids_on_sheets(names: list[str]) -> set[str]:
    """Return the unit ids on the named sheets of SHEETS, read from labeling/."""
    return {uid for name in names for uid in pd.read_csv(sheet_path(name))["unit_id"]}


def earlier_unit_ids(name: str) -> set[str]:
    """Return the unit ids already on the sheets drawn before `name`."""
    return unit_ids_on_sheets(list(SHEETS)[: list(SHEETS).index(name)])


def draw_units(units: pd.DataFrame, sheet: Sheet, exclude: set[str], seed: int) -> pd.DataFrame:
    """Pick sheet.per_year random units of sheet.source from each year of the sheet, skipping `exclude`.

    A year with fewer than per_year units left makes pandas raise, so a sheet
    is never quietly shorter than asked for.
    """
    pool = units[(units.source == sheet.source) & ~units.unit_id.isin(exclude)]
    if sheet.pattern is not None:
        pool = pool[pool.text.str.contains(sheet.pattern)]
    pool = pool.assign(year=year_of(pool.quarter).astype(int))  # "2024Q3" gives 2024
    in_years = pool[pool.year.isin(sheet.years)]
    drawn = in_years.groupby("year").sample(n=sheet.per_year, random_state=seed)
    return drawn.sort_values("unit_id")


def sec_sheet(drawn: pd.DataFrame, filings: pd.DataFrame) -> pd.DataFrame:
    """Lay drawn SEC units out as a sheet: the filing each comes from, its text, blank label columns."""
    with_filing = drawn.merge(filings, on="accession", validate="many_to_one")
    return with_filing[["unit_id", *FILING_COLUMNS[1:], "text"]].assign(**dict.fromkeys(LABEL_COLUMNS, ""))


def read_filing_list(cfg: Config) -> pd.DataFrame:
    """Read the columns of the SEC filing list that a sheet shows the labeller."""
    return read_parquet(data_path(cfg, "raw", "sec_filing_list.parquet"), columns=FILING_COLUMNS)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("sheet", choices=list(SHEETS))
    name = parser.parse_args().sheet

    cfg = load_config()
    units = read_parquet(data_path(cfg, "derived", "units.parquet"))

    drawn = draw_units(units, SHEETS[name], earlier_unit_ids(name), cfg.sample.random_seed)
    sheet = sec_sheet(drawn, read_filing_list(cfg))
    sheet.to_csv(sheet_path(name), index=False)

    print(f"Wrote {len(sheet)} units to {sheet_path(name)}. Units per year:")
    print(drawn.groupby(year_of(drawn.quarter)).size().to_string())


if __name__ == "__main__":
    main()
