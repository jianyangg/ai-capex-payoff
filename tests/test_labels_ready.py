"""Checks that the pipeline's label wait counts the right units."""

from src.llm.labels_ready import missing_labels


def test_missing_labels_counts_units_without_a_label() -> None:
    assert missing_labels({"a", "b", "c"}, {"a", "x"}) == 2
    assert missing_labels({"a"}, {"a"}) == 0
