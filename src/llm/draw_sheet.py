"""Draw a sheet of SEC units for people to label by hand (Steps 14, 15 and 18).

Run with:  python -m src.llm.draw_sheet <sheet name>    e.g.  dev_50
(after `python -m src.llm.build_units`)

Each hand-labelled set the plan needs is a "sheet" in SHEETS below:

- guide_check_10  Step 14: 10 units to check the labelling guide reads the
                  same way to everyone who uses it;
- dev_50          Step 15: 50 units with known labels, used to tune the LLM
                  prompt and to pick its worked examples. Never used to
                  report accuracy, since a prompt tuned on them looks good on
                  them.

Only SEC units are drawn, because filings are public and the sheets go in
the repo, while call text is WRDS data and may not. Each sheet takes the same
number of units from every calendar year it covers, so early talk about AI
and the later years when real use shows up are both in it. A unit already on
an earlier sheet is never drawn again, so no unit is labelled twice and the
tuning set never overlaps a check set.

It writes labeling/<sheet>.csv with blank stage, use_type and evidence
columns, the input that label_form.py turns into a form.
"""

import argparse
from pathlib import Path

import pandas as pd

from src.common.config import load_config
from src.common.paths import data_path, read_parquet
from src.llm.build_units import SOURCE_SEC, year_of

LABELING_DIR = Path("labeling")

# Sheet name -> (calendar years covered, units drawn per year). The order is
# the order the plan draws them in; each sheet excludes the ones before it.
SHEETS = {
    "guide_check_10": (range(2022, 2027), 2),
    "dev_50": (range(2022, 2027), 10),
}

# Shown to the labeller so they know which filing a unit comes from.
FILING_COLUMNS = ["accession", "company_name", "form", "filed_date"]
# Left blank for the labeller to fill in, following labeling_guide.md.
LABEL_COLUMNS = ["stage", "use_type", "evidence"]


def sheet_path(name: str) -> Path:
    return LABELING_DIR / f"{name}.csv"


def earlier_unit_ids(name: str) -> set[str]:
    """Return the unit ids already on the sheets drawn before `name`."""
    earlier = list(SHEETS)[: list(SHEETS).index(name)]
    return {uid for sheet in earlier for uid in pd.read_csv(sheet_path(sheet))["unit_id"]}


def draw_units(
    units: pd.DataFrame, years: range, per_year: int, exclude: set[str], seed: int
) -> pd.DataFrame:
    """Pick `per_year` random SEC units from each year in `years`, skipping `exclude`."""
    sec = units[(units.source == SOURCE_SEC) & ~units.unit_id.isin(exclude)]
    sec = sec.assign(year=year_of(sec.quarter).astype(int))  # "2024Q3" gives 2024
    in_years = sec[sec.year.isin(years)]
    drawn = in_years.groupby("year").sample(n=per_year, random_state=seed)
    return drawn.sort_values("unit_id")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("sheet", choices=list(SHEETS))
    name = parser.parse_args().sheet
    years, per_year = SHEETS[name]

    cfg = load_config()
    units = read_parquet(data_path(cfg, "derived", "units.parquet"))
    filings = read_parquet(data_path(cfg, "raw", "sec_filing_list.parquet"), columns=FILING_COLUMNS)

    drawn = draw_units(units, years, per_year, earlier_unit_ids(name), cfg.sample.random_seed)
    drawn = drawn.merge(filings, on="accession", validate="many_to_one")
    sheet = drawn[["unit_id", *FILING_COLUMNS[1:], "text"]].assign(**dict.fromkeys(LABEL_COLUMNS, ""))
    sheet.to_csv(sheet_path(name), index=False)

    print(f"Wrote {len(sheet)} units to {sheet_path(name)}. Units per year:")
    print(drawn.groupby(year_of(drawn.quarter)).size().to_string())


if __name__ == "__main__":
    main()
