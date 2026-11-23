"""Checks of the Step 26 event cleaning and timing rules on made-up events."""

import pandas as pd
import pytest

from src.analysis.q3_lenders import (
    ALL, DIFFERENCE, HEAVY, LIGHT, MIN_ANALYSTS, busy_firms, clean_events, leverage_at_events, term_counts,
)


def test_one_event_per_firm_quarter_with_enough_analysts() -> None:
    calendar = pd.bdate_range("2024-01-01", periods=60)
    events = pd.DataFrame({
        "gvkey": ["1", "1", "2"],
        "fpedats": ["2024-03-31"] * 3,
        "event_date": [calendar[30].date()] * 3,
        "numest": [MIN_ANALYSTS, MIN_ANALYSTS + 4, MIN_ANALYSTS - 1],
        "surprise": [0.1, 0.2, 0.3],
    })
    kept = clean_events(events, calendar)
    # Firm 1's two tickers become one event (the one more analysts follow); firm 2 has too few analysts.
    assert kept["surprise"].tolist() == [0.2]


def test_leverage_comes_from_the_quarter_before_the_announced_one() -> None:
    fundq = pd.DataFrame({"gvkey": "1", "datadate": ["2024-03-31", "2024-06-30"],
                          "dlttq": [10.0, 50.0], "dlcq": [0.0, 0.0], "atq": [100.0, 100.0]})
    # Announcing the June quarter in late July: June's balance sheet is not public yet, March's is.
    events = pd.DataFrame({"gvkey": ["1"], "event_date": ["2024-07-25"]})
    assert leverage_at_events(events, fundq).iloc[0] == pytest.approx(0.10)


def test_builders_with_news_nearby_are_not_controls() -> None:
    events = pd.DataFrame({"gvkey": ["1", "2", "3"], "position": [10, 12, 20]})
    assert busy_firms(events, 10, reach=2) == {"1", "2"}


def test_light_and_heavy_slopes_count_their_own_firms() -> None:
    # Firm 1 is light at one announcement and heavy at another, so it counts in both groups.
    rows = pd.DataFrame({"gvkey": ["1", "1", "2", "3"], "heavy": [0.0, 1.0, 0.0, 1.0]})
    counts = term_counts(rows)
    assert counts[ALL] == {"n_events": 4, "n_firms": 3}
    assert counts[LIGHT] == {"n_events": 2, "n_firms": 2} == counts[HEAVY]
    # The difference is only as broad as the smaller group.
    assert counts[DIFFERENCE] == {"n_events": 4, "n_firms": 2}
