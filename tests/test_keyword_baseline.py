"""Checks that the keyword baseline applies the plan's rules in the plan's order."""

import pandas as pd

from src.llm.keyword_baseline import baseline_stage, dev_score, label_units


def test_deployment_words_give_using() -> None:
    assert baseline_stage("We deployed machine learning models to price loans.") == "using"
    assert baseline_stage("The AI assistant is now Generally Available.") == "using"


def test_trial_words_give_testing() -> None:
    assert baseline_stage("We are running a pilot of generative AI in support.") == "testing"


def test_using_wins_when_both_kinds_of_word_appear() -> None:
    # The rules are checked in order, so a deployment word outranks a trial word.
    assert baseline_stage("After a pilot, we launched our AI tool.") == "using"


def test_no_stage_word_gives_talks() -> None:
    assert baseline_stage("AI may affect our business.") == "talks"


def test_words_only_match_whole_words() -> None:
    # "beta" inside "alphabetical" and "trial" inside "industrial" are not trial words.
    assert baseline_stage("Our industrial AI products are listed in alphabetical order.") == "talks"


def test_words_count_even_when_they_do_not_describe_ai() -> None:
    # The baseline's known weakness, kept on purpose: it cannot tell what a word is about.
    assert baseline_stage("We launched new stores. AI may change retail.") == "using"


def test_label_units_keeps_only_ids_source_and_stage() -> None:
    units = pd.DataFrame({"unit_id": ["a"], "source": ["call"], "text": ["we deployed AI"]})
    assert label_units(units).to_dict(orient="records") == [
        {"unit_id": "a", "source": "call", "baseline_stage": "using"}
    ]


def test_dev_score_uses_only_the_given_units() -> None:
    dev_set = pd.DataFrame(
        {
            "unit_id": ["a", "b", "c"],
            "stage": ["talks", "using", "using"],
            "text": ["AI may matter.", "We deployed AI.", "We use AI for pricing."],
        }
    )
    report = dev_score(dev_set, {"a", "b"})
    assert "the 2 development units" in report
    assert "Stage accuracy:      100.0%" in report
