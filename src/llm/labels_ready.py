"""Exit with an error until every unit of one source has a label (Step 27).

Run with:  python -m src.llm.labels_ready --source call

Call units are labelled by hand-started runs of notebooks/label_calls_colab.ipynb
(WRDS text may only reach our own Qwen server on Colab), which Airflow cannot
start. The pipeline therefore waits: its `wait_for_call_labels` task runs this
script, and Airflow retries it until the labels are all there. A nonzero exit
code is how a BashOperator task reports "not yet".

It prints counts only.
"""

import argparse
import sys

from src.common.config import load_config
from src.common.paths import data_path, read_parquet
from src.llm.build_units import SOURCE_CALL, SOURCE_SEC
from src.llm.label_units import labels_folder, read_labels


def missing_labels(unit_ids: set[str], labelled_ids: set[str]) -> int:
    """How many units have no label yet."""
    return len(unit_ids - labelled_ids)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", choices=[SOURCE_SEC, SOURCE_CALL], required=True)
    source = parser.parse_args().source
    cfg = load_config()
    units = read_parquet(data_path(cfg, "derived", "units.parquet"), columns=["unit_id", "source"])
    unit_ids = set(units.loc[units["source"] == source, "unit_id"])
    missing = missing_labels(unit_ids, set(read_labels(labels_folder(cfg, source))["unit_id"]))
    print(f"{source}: {len(unit_ids) - missing:,} of {len(unit_ids):,} units labelled")
    sys.exit(1 if missing else 0)


if __name__ == "__main__":
    main()
