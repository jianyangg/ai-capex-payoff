"""Score the LLM and the keyword baseline against the blind hand labels (Step 18).

Run with:  python -m src.llm.score_accuracy --sources sec call
(after all three labellers have saved their answers; see the README)

For each source it compares three sets of stages with the human ones:

- the LLM's (label_units.py), which is what the project's results rest on;
- the keyword baseline's (keyword_baseline.py), the simple method the LLM
  has to beat to be worth its cost;
- for the SEC units that two people labelled, the second person's. People
  following the same guide do not agree every time, and no model can be
  expected to agree with them more than they agree with each other.

Each comparison gives accuracy, Cohen's kappa and a confusion table (rows:
the human stage, columns: the other stage). The table has the four stages of
labels.py. The plan says "3x3" because it was written before the guide
added `none`; the LLM's table also has an `error` column for units it
failed to label, which count as wrong.

The pass rule is the plan's: LLM kappa at least 0.7, and above the
baseline's kappa.

Which human label counts when two people labelled a unit: the lower stage
of the two (reference_stages below says why).

It writes results/llm_accuracy.json for the sources named on the command
line, and labeling/test_250.csv (the SEC test units with their human, LLM
and baseline stages; public text). Run it with both sources for the final
file: a run with one source writes a file with that source only.

Licence rule: the answers of call units hold quoted call sentences, so they
are read from <data_root>/labeling/ and nothing of them is written or
printed except counts and statistics. test_250.csv is written for SEC only.
"""

import argparse
import json
import math

import pandas as pd

from src.common.config import PROJECT_ROOT, Config, load_config
from src.common.paths import data_path, read_csv, read_parquet
from src.llm.build_units import SOURCE_SEC
from src.llm.collect_labels import check_answers, read_answers
from src.llm.draw_test_set import (
    BLIND_SETS,
    LABELLERS,
    LABELLERS_PER_SHARED_UNIT,
    answers_path,
    assignment_path,
    labeller_sheet_path,
)
from src.llm.label_units import NO_LABEL, labels_folder, read_labels, stage_confusion, stage_scores
from src.llm.labels import STAGES

# The plan's pass rule: the LLM's kappa must reach this. 0.7 is the same bar
# the plan sets for two people labelling the development set (Step 15).
PASS_MIN_KAPPA = 0.7
PASS_RULE = f"LLM kappa >= {PASS_MIN_KAPPA} and LLM kappa > keyword baseline kappa"

OUTPUT_PATH = PROJECT_ROOT / "results" / "llm_accuracy.json"
# The plan's record of the SEC test set. SEC filing text is public.
SEC_TEST_TABLE_PATH = PROJECT_ROOT / "labeling" / f"{BLIND_SETS[SOURCE_SEC].name}.csv"

JSON_INDENT = 2


# ----------------------------------------------------------------- the pure parts


def reference_stages(answers: pd.DataFrame) -> pd.DataFrame:
    """Return the one human stage per unit that the LLM and the baseline are scored against.

    `answers` has one row per (unit, labeller). A unit one person labelled
    keeps that label. For a unit two people labelled, the lower of the two
    stages counts, in the order of labels.STAGES (none, talks, testing, using).

    Why the lower one: it is the guide's own rule 2, "when unsure between
    two stages, pick the lower one", applied to the team. If two careful
    readers disagree, the text does not show the higher stage clearly. The
    alternatives were worse: settling each case by discussion would give
    these units more care than the rest and add a step where the LLM's
    answer could leak in, and always taking one person's label would
    throw away the other's work for no reason. The rule needs no judgement,
    so the reference stays blind. The number of units it decided is
    reported as n_disagreements under human_vs_human.
    """
    rank = answers["stage"].map(STAGES.index)
    lowest = answers.assign(rank=rank).groupby("unit_id", as_index=False)["rank"].min()
    return lowest.assign(stage_human=lowest["rank"].map(STAGES.__getitem__))[["unit_id", "stage_human"]]


def doubly_labelled(answers: pd.DataFrame) -> pd.DataFrame:
    """Return the units two people labelled, one row each with both stages.

    The columns are named stage_human and stage_model only because the
    shared scoring functions expect those names; here both are people.
    Cohen's kappa is the same whichever of the two comes first.
    """
    per_unit = answers.groupby("unit_id")["stage"].agg(list)
    assert per_unit.map(len).le(LABELLERS_PER_SHARED_UNIT).all(), "a unit has more labels than expected"
    shared = per_unit[per_unit.map(len) == LABELLERS_PER_SHARED_UNIT]
    both = pd.DataFrame(shared.tolist(), index=shared.index, columns=["stage_human", "stage_model"])
    return both.reset_index()


def pair_with_reference(reference: pd.DataFrame, predicted: pd.DataFrame, stage_column: str) -> pd.DataFrame:
    """Put each test unit's human stage next to a predicted one.

    Every test unit must have a prediction row. A unit the LLM failed on has
    a row with an empty stage; it is given NO_LABEL ("error"), which equals
    no human stage, so it counts as a wrong answer instead of dropping out
    and making the score look better than it is.
    """
    model = predicted[["unit_id", stage_column]].rename(columns={stage_column: "stage_model"})
    pairs = reference.merge(model, on="unit_id", how="left", validate="one_to_one", indicator=True)
    missing = pairs.loc[pairs["_merge"] != "both", "unit_id"]
    assert missing.empty, f"{len(missing)} test units have no predicted stage, e.g. {missing.iloc[0]}"
    return pairs.drop(columns="_merge").fillna({"stage_model": NO_LABEL})


def agreement(pairs: pd.DataFrame) -> dict:
    """Score stage_model against stage_human: counts, accuracy, kappa and the confusion table.

    Kappa has no value when both sides give every unit the same single
    stage (the chance agreement is then 100%, and kappa divides by zero).
    That cannot happen with a real test set, so it stops the run instead of
    writing a made-up number.
    """
    scores = stage_scores(pairs)
    assert math.isfinite(scores["stage_kappa"]), "kappa is undefined: every unit has the same stage"
    confusion = stage_confusion(pairs)
    return {
        "n_units": len(pairs),
        "accuracy": float(scores["stage_accuracy"]),
        "kappa": float(scores["stage_kappa"]),
        # {human stage: {other stage: number of units}}, in the guide's order.
        "confusion_human_rows": {
            human: {other: int(count) for other, count in row.items()} for human, row in confusion.iterrows()
        },
    }


def human_agreement(answers: pd.DataFrame) -> dict | None:
    """Score the two people against each other on the units both labelled; None if there are none."""
    both = doubly_labelled(answers)
    if both.empty:
        return None
    scores = agreement(both)
    scores["n_disagreements"] = int((both["stage_human"] != both["stage_model"]).sum())
    return scores


def passes(llm_kappa: float, baseline_kappa: float) -> bool:
    """The plan's pass rule: the LLM agrees well with people, and better than keyword rules do."""
    return llm_kappa >= PASS_MIN_KAPPA and llm_kappa > baseline_kappa


def source_result(answers: pd.DataFrame, llm_labels: pd.DataFrame, baseline_labels: pd.DataFrame) -> dict:
    """Return everything the results file says about one source. Numbers only, never text."""
    reference = reference_stages(answers)
    llm = agreement(pair_with_reference(reference, llm_labels, "stage"))
    baseline = agreement(pair_with_reference(reference, baseline_labels, "baseline_stage"))
    return {
        "n_units": len(reference),
        "n_labelled_by_two_people": len(doubly_labelled(answers)),
        "n_labels_per_labeller": {name: int(n) for name, n in answers["labeller"].value_counts().sort_index().items()},
        "llm_vs_human": llm,
        "baseline_vs_human": baseline,
        "human_vs_human": human_agreement(answers),
        "passes": passes(llm["kappa"], baseline["kappa"]),
    }


def sec_test_table(
    sheets: pd.DataFrame, answers: pd.DataFrame, llm_labels: pd.DataFrame, baseline_labels: pd.DataFrame
) -> pd.DataFrame:
    """Build the plan's test_250.csv: each SEC test unit's text with its human, LLM and baseline stage."""
    text = sheets[["unit_id", "text"]].drop_duplicates("unit_id")  # a shared unit is on two sheets
    labellers = answers.groupby("unit_id")["labeller"].agg("+".join).rename("labellers").reset_index()
    llm = llm_labels[["unit_id", "stage", "use_type"]].rename(columns={"stage": "stage_llm", "use_type": "use_type_llm"})
    baseline = baseline_labels[["unit_id", "baseline_stage"]].rename(columns={"baseline_stage": "stage_baseline"})
    table = reference_stages(answers).merge(labellers, on="unit_id", validate="one_to_one")
    for other in (llm, baseline, text):
        table = table.merge(other, on="unit_id", validate="one_to_one")
    assert len(table) == answers["unit_id"].nunique(), "a test unit lost its text or a label"
    return table.sort_values("unit_id", ignore_index=True)


# -------------------------------------------------------------------- the files


def read_test_answers(cfg: Config, source: str) -> pd.DataFrame:
    """Read every labeller's answers for one source, checked against who was given which unit.

    check_answers stops the run if a labeller's file misses a unit, holds
    one they were not given, or has a label the guide does not allow.
    """
    assignment = read_csv(assignment_path(cfg, source), dtype=str)
    per_labeller = []
    for name in LABELLERS:
        answers = read_answers(answers_path(cfg, source, name))
        check_answers(answers, assignment[assignment["labeller"] == name])
        per_labeller.append(answers[["unit_id", "stage"]].assign(labeller=name))
    return pd.concat(per_labeller, ignore_index=True)


def read_test_sheets(cfg: Config, source: str) -> pd.DataFrame:
    return pd.concat([read_csv(labeller_sheet_path(cfg, source, name), dtype=str) for name in LABELLERS])


# ------------------------------------------------------------------------ main


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sources", choices=list(BLIND_SETS), nargs="+", required=True)
    sources = parser.parse_args().sources

    cfg = load_config()
    baseline_labels = read_parquet(data_path(cfg, "derived", "baseline_labels.parquet"))
    results = {"pass_rule": PASS_RULE, "stages": STAGES}
    for source in sources:
        answers = read_test_answers(cfg, source)
        llm_labels = read_labels(labels_folder(cfg, source))
        results[source] = source_result(answers, llm_labels, baseline_labels)
        if source == SOURCE_SEC:  # public text only: the call units never get such a file
            sheets = read_test_sheets(cfg, source)
            sec_test_table(sheets, answers, llm_labels, baseline_labels).to_csv(SEC_TEST_TABLE_PATH, index=False)

    OUTPUT_PATH.write_text(json.dumps(results, indent=JSON_INDENT) + "\n")
    print(f"Wrote {OUTPUT_PATH}")
    for source in sources:
        r = results[source]
        print(
            f"{source}: {r['n_units']} units. LLM kappa {r['llm_vs_human']['kappa']:.3f}, "
            f"baseline kappa {r['baseline_vs_human']['kappa']:.3f}. Passes: {r['passes']}"
        )


if __name__ == "__main__":
    main()
