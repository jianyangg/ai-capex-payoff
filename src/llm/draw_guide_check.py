"""Draw the 10 units the three of us label to check the labelling guide (Step 14).

Run with:  python -m src.llm.draw_guide_check
(after `python -m src.llm.build_units`)

Step 14 is done when all three of us, labelling on our own, give the same
stage to at least 8 of the same 10 units. If we can't agree with each other,
no model can agree with us, so this check comes before any LLM labelling.

Which units: only SEC units, because filings are public and the file goes in
the repo, while call text is WRDS data and may not. Two units per calendar
year 2022 to 2026, so the check covers both early talk about AI and the later
years when real use shows up. Only units that contain an AI term are drawn:
a unit made only of a neighbouring paragraph has nothing to judge, and would
make agreement look better than it is.

It writes labeling/guide_check_10.csv with blank stage, use_type and evidence
columns. Each labeller saves a copy named guide_check_10_<initials>.csv.
"""

from pathlib import Path

import pandas as pd

from src.common.config import load_config
from src.common.paths import data_path, read_parquet
from src.llm.build_units import SOURCE_SEC, year_of
from src.spark.extract_ai_passages import AI_ANYCASE, AI_CASED

CHECK_YEARS = range(2022, 2027)
UNITS_PER_YEAR = 2
OUTPUT = Path("labeling") / "guide_check_10.csv"

# Shown to the labeller so they know which filing a unit comes from.
FILING_COLUMNS = ["accession", "company_name", "form", "filed_date"]
# Left blank for the labeller to fill in, following labeling_guide.md.
LABEL_COLUMNS = ["stage", "use_type", "evidence"]


def mentions_ai(text: str) -> bool:
    """True if the text has an AI term, using the same patterns as the Spark extract."""
    return bool(AI_CASED.search(text) or AI_ANYCASE.search(text))


def draw_check_units(units: pd.DataFrame, seed: int) -> pd.DataFrame:
    """Pick UNITS_PER_YEAR random AI-mentioning SEC units from each year in CHECK_YEARS."""
    sec = units[(units.source == SOURCE_SEC) & units.text.map(mentions_ai)]
    sec = sec.assign(year=year_of(sec.quarter).astype(int))  # "2024Q3" gives 2024
    in_years = sec[sec.year.isin(CHECK_YEARS)]
    drawn = in_years.groupby("year").sample(n=UNITS_PER_YEAR, random_state=seed)
    return drawn.sort_values("unit_id")


def main() -> None:
    cfg = load_config()
    units = read_parquet(data_path(cfg, "derived", "units.parquet"))
    filings = read_parquet(data_path(cfg, "raw", "sec_filing_list.parquet"), columns=FILING_COLUMNS)

    drawn = draw_check_units(units, cfg.sample.random_seed).merge(filings, on="accession")
    sheet = drawn[["unit_id", *FILING_COLUMNS[1:], "text"]].assign(**dict.fromkeys(LABEL_COLUMNS, ""))
    sheet.to_csv(OUTPUT, index=False)

    print(f"Wrote {len(sheet)} units to {OUTPUT}:")
    print(sheet[["unit_id", "company_name", "form"]].to_string(index=False))


if __name__ == "__main__":
    main()
