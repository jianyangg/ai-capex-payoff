"""Checks of the chart code on small made-up tables (no project data is read).

Three things are tested: every chart form draws, the two safety checks stop
a bad chart (too few firms; a title the data no longer supports), and saving
writes both file types.
"""

import numpy as np
import pandas as pd
import pytest
from matplotlib import pyplot as plt
from matplotlib.figure import Figure
from matplotlib.text import Text

from src.analysis import q1_customer_payoff as payoff
from src.analysis.q3_lenders import ALL, DIFFERENCE, HEAVY, LIGHT
from src.charts import forms, make_charts, theme
from src.charts.helpers import (
    FindingChanged, TooFewFirms, check_min_count, format_millions_usd, require_finding, round_log_ticks,
    save_figure, spread_apart,
)

MIN_FIRMS = 5
TITLE, NOTE = "A made-up message", "A made-up note."


@pytest.fixture(autouse=True)
def themed():
    """Every test draws with the project theme, and leaves no figure open."""
    theme.apply_theme()
    yield
    plt.close("all")


# ------------------------------------------------------------------ forms


def test_line_chart_draws_two_series_with_a_band_on_a_log_axis() -> None:
    years = [2026, 2027, 2028]
    data = pd.DataFrame({"year": years * 2, "series": ["a"] * 3 + ["b"] * 3, "value": [1, 2, 4, 3, 4, 5.0]})
    data = data.assign(low=data["value"] * 0.8, high=data["value"] * 1.2)
    fig = forms.line_chart(data, x="year", y="value", series="series", end_labels={"a": "A\nfast", "b": "B"},
                           band=("low", "high"), log_y=True, y_format="{:g}".format, y_label="Value",
                           events={2027: "event"}, title=TITLE, note=NOTE)
    assert isinstance(fig, Figure)


def test_line_chart_refuses_more_series_than_distinct_colours() -> None:
    names = [str(i) for i in range(len(theme.SERIES_COLOURS) + 1)]
    data = pd.DataFrame({"x": [0] * len(names), "y": [1.0] * len(names), "series": names})
    with pytest.raises(ValueError, match="colours"):
        forms.line_chart(data, x="x", y="y", series="series", end_labels={name: name for name in names},
                         y_format="{:g}".format, y_label="", title=TITLE, note=NOTE)


def test_small_multiples_draws_one_panel_per_group_with_dates() -> None:
    dates = pd.date_range("2024-01-01", periods=4, freq="QS")
    data = pd.concat([pd.DataFrame({"date": dates, "talk": [0.2, 0.3, 0.4, 0.5], "use": [0.1, 0.1, 0.2, 0.3],
                                    "sector": sector}) for sector in ["51", "72"]])
    fig = forms.small_multiples(data, x="date", lines={"talk": "Talk", "use": "Use"}, panel="sector",
                                panel_titles={"51": "Information", "72": "Hotels"}, y_format="{:.0%}".format,
                                shade_between=True, title=TITLE, note=NOTE)
    assert sum(ax.get_visible() for ax in fig.axes) == 2


def test_threshold_bars_draws_one_panel_per_band() -> None:
    bars = pd.DataFrame({"panel": ["low", "low", "high"], "growth": [0.05, 0.10, 0.05],
                         "share": [0.4, 0.1, 0.3], "label": ["40", "10", "30"]})
    bands = {"low": forms.Band(0.4, 0.6, 0.5, "Required"), "high": forms.Band(0.1, 0.3, 0.2, "Required")}
    fig = forms.threshold_bars(bars, x="growth", height="share", bar_label="label", panel="panel",
                               panel_titles={"low": "Low start", "high": "High start"}, bands=bands, bar_width=0.03,
                               x_ticks=[0, 0.2, 0.4, 0.6], x_format="{:.0%}".format, y_format="{:.0%}".format,
                               x_label="Growth", y_label="Share", title=TITLE, note=NOTE)
    assert isinstance(fig, Figure)


def test_range_rows_draws() -> None:
    data = pd.DataFrame({"row": ["A", "B"], "low": [1.0, 2.0], "mid": [2.0, 3.0], "high": [4.0, 5.0]})
    fig = forms.range_rows(data, row="row", low="low", mid="mid", high="high", reference=3.0,
                           reference_label="Record", x_format="{:g}".format, x_label="Value", title=TITLE, note=NOTE)
    assert isinstance(fig, Figure)


def test_event_study_draws_one_panel_per_outcome() -> None:
    periods = [-3, -2, 0, 1]
    data = pd.DataFrame({"k": periods * 2, "outcome": ["a"] * 4 + ["b"] * 4, "beta": np.linspace(-1, 1, 8)})
    data = data.assign(low=data["beta"] - 1, high=data["beta"] + 1)
    panels = {"a": forms.EventPanel("A", "Quarters", detectable=2.0, corner_note="Level before: 3"),
              "b": forms.EventPanel("B", "Years")}
    fig = forms.event_study(data, period="k", estimate="beta", low="low", high="high", panel="outcome",
                            panels=panels, last_period_before=-1, event_label="Event", y_label="Gap",
                            title=TITLE, note=NOTE)
    assert len(fig.axes) == 2


def test_forest_draws_and_leaves_a_missing_row_empty() -> None:
    data = pd.DataFrame({"row": ["main", "other", "main"], "panel": ["a", "a", "b"], "estimate": [0.1, -0.2, 0.3]})
    data = data.assign(low=data["estimate"] - 1, high=data["estimate"] + 1)
    fig = forms.forest(data, row="row", estimate="estimate", low="low", high="high", panel="panel",
                       panel_titles={"a": "A", "b": "B"}, row_order=["main", "other"], highlight={"main"},
                       title=TITLE, note=NOTE)
    assert len(fig.axes) == 2


def test_event_study_keeps_the_corner_note_clear_of_the_event_line() -> None:
    periods = list(range(-8, 8))
    data = pd.DataFrame({"k": periods, "outcome": "a", "beta": 0.0, "low": -1.0, "high": 1.0})
    panels = {"a": forms.EventPanel("A", "Quarters", corner_note="High-AI level before: $345k")}
    fig = forms.event_study(data, period="k", estimate="beta", low="low", high="high", panel="outcome",
                            panels=panels, last_period_before=-1, event_label="Event", y_label="Gap",
                            title=TITLE, note=NOTE)
    fig.canvas.draw()  # positions are only final once the figure has been drawn
    ax = fig.axes[0]
    note = next(text for text in ax.texts if "High-AI" in text.get_text())
    event_line_x, _ = ax.transData.transform((-0.5, 0))  # the event sits half a period after period -1
    box = note.get_window_extent()
    assert box.x1 < event_line_x  # the note ends left of the line, so the line cannot cut through it
    _, highest_mark = ax.transData.transform((0, data["high"].max()))
    assert box.y0 > highest_mark  # and it sits above every interval


def test_forest_cuts_a_very_wide_interval_at_the_limit_and_prints_its_true_end() -> None:
    data = pd.DataFrame({"row": ["main", "wide"], "panel": "a", "estimate": [1.0, 8.0], "low": [-1.0, -7.0],
                         "high": [3.0, 24.0]})
    drawing = dict(row="row", estimate="estimate", low="low", high="high", panel="panel", panel_titles={"a": "A"},
                   row_order=["main", "wide"], highlight={"main"}, title=TITLE, note=NOTE)
    fig = forms.forest(data, x_limits={"a": (None, 10)}, **drawing)
    ax = fig.axes[0]
    lowest, highest = ax.get_xlim()
    assert highest == 10  # the axis stops at the limit rather than at the interval's end of 24
    assert lowest <= -7   # the side left open still fits the data
    assert [text.get_text() for text in ax.texts] == ["to 24"]  # only the cut interval is marked

    # An estimate (the dot itself) beyond the limit would be hidden, so it is refused.
    with pytest.raises(ValueError, match="never cut"):
        forms.forest(data, x_limits={"a": (None, 5)}, **drawing)
    with pytest.raises(KeyError, match="no_such_panel"):
        forms.forest(data, x_limits={"no_such_panel": (None, 5)}, **drawing)


def test_robustness_panel_titles_all_take_the_same_number_of_lines() -> None:
    # Titles line up by their last line, so equal line counts are what makes them start level.
    forest_columns = len(make_charts.OUTCOMES) + 1
    line_counts = {
        len(forms.wrap_panel_title(make_charts.OUTCOME_TEXT[outcome.name].narrow_title, forest_columns).splitlines())
        for outcome in make_charts.OUTCOMES
    }
    assert len(line_counts) == 1, line_counts


def test_paper_typeface_is_a_serif_and_the_default_stays_sans() -> None:
    assert plt.rcParams["font.family"] == ["DejaVu Sans"]  # set by the `themed` fixture
    theme.apply_theme(theme.HALF_WIDTH, theme.PAPER_TYPEFACE)
    assert plt.rcParams["font.family"] == ["STIXGeneral"]
    assert plt.rcParams["mathtext.fontset"] == "stix"
    assert plt.rcParams["pdf.fonttype"] == theme.EMBEDDED_TRUETYPE  # fonts stay embedded as TrueType
    theme.apply_theme()  # back to the screen typeface, so later tests are not affected


def test_speedup_chart_and_paired_bars_draw() -> None:
    runs = pd.DataFrame({"workers": [2, 4, 8], "cpus": [4, 8, 16], "seconds": [100.0, 55.0, 30.0],
                         "tick": ["2 workers", "4 workers", "8 workers"]})
    speed = forms.speedup_chart(runs, order="workers", capacity="cpus", seconds="seconds", tick_label="tick",
                                measured_label="3.3x", ideal_label="4x",
                                x_label="Workers", y_label="Speed", title=TITLE, note=NOTE)
    setups = pd.DataFrame({"config": ["small", "large"], "speed": [900.0, 300.0], "cost": [0.5, 2.0]})
    bars = forms.paired_bars(setups, row="config", title=TITLE, note=NOTE,
                             measures={"speed": forms.Measure("Per hour", "{:,.0f}".format),
                                       "cost": forms.Measure("Cost", "${:.2f}".format)})
    assert isinstance(speed, Figure) and isinstance(bars, Figure)


# ------------------------------------------------------------------ helpers


def test_overlapping_labels_are_moved_just_clear_and_stay_centred() -> None:
    placed = spread_apart([10.0, 11.0], heights=[4.0, 4.0])
    assert placed[1] - placed[0] == pytest.approx(4.0)
    assert np.mean(placed) == pytest.approx(10.5)
    assert spread_apart([0.0, 50.0], heights=[4.0, 4.0]) == [0.0, 50.0]  # already clear: untouched


def test_log_ticks_are_round_numbers_inside_the_range() -> None:
    assert round_log_ticks(62, 6_000) == [100, 250, 500, 1_000, 2_500, 5_000]


def test_money_is_written_in_billions_and_trillions() -> None:
    assert [format_millions_usd(v) for v in (62_000, 3_200_000, 5_000_000)] == ["$62bn", "$3.2tn", "$5tn"]


# ------------------------------------------------------------------ safety checks


def test_a_firm_count_under_the_minimum_stops_the_check_and_the_save(tmp_path) -> None:
    table = pd.DataFrame({"n_firms": [12, MIN_FIRMS - 1]})
    with pytest.raises(TooFewFirms):
        check_min_count(table, ["n_firms"], MIN_FIRMS)
    fig, _ = plt.subplots()
    with pytest.raises(TooFewFirms):
        save_figure(fig, tmp_path, "refused", [(table, ["n_firms"])], MIN_FIRMS)
    assert not list(tmp_path.iterdir())  # nothing was written


def test_save_figure_writes_png_and_pdf(tmp_path) -> None:
    fig, _ = plt.subplots()
    paths = save_figure(fig, tmp_path, "chart", [(pd.DataFrame({"n_firms": [MIN_FIRMS]}), ["n_firms"])], MIN_FIRMS)
    assert [path.name for path in paths] == ["chart.png", "chart.pdf"]
    assert all(path.stat().st_size > 0 for path in paths)


def test_require_finding_raises_only_when_the_claim_fails() -> None:
    require_finding(True, "holds")
    with pytest.raises(FindingChanged, match="no firm"):
        require_finding(False, "no firm ever did it")


# ------------------------------------------------------------------ project charts on made-up results


def write_base_rate_results(folder, n_firms_achieving: int) -> None:
    """Made-up Step 22 and 23 tables: two starting points, two cases each, 100 comparable firms."""
    cases = pd.DataFrame({"group": "big5", "anchor": ["low", "low", "high", "high"],
                          "discount_rate": [0.09, 0.08] * 2, "ai_margin": [0.25, 0.15] * 2})
    cases.assign(anchor_musd=[60_000.0, 60_000.0, 400_000.0, 400_000.0]).to_csv(
        folder / "q1_required_path.csv", index=False)
    cases.assign(required_growth_real=[0.5, 0.6, 0.2, 0.3], size_cutoff_musd=[30_000.0, 30_000.0, 200_000.0, 200_000.0],
                 n_firms=100, n_firms_achieving=n_firms_achieving, firm_share_upper_95=0.03).to_csv(
        folder / "q1_base_rate.csv", index=False)
    pd.DataFrame({"size_cutoff_musd": [30_000.0, 30_000.0, 200_000.0], "real_growth_at_least": [0.05, 0.10, 0.05],
                  "n_firms_reaching": [40, 3, 0], "n_firms": 100}).to_csv(
        folder / "q1_base_rate_exceedance.csv", index=False)


def test_base_rate_title_is_refused_once_a_firm_reaches_the_required_growth(tmp_path, capsys) -> None:
    write_base_rate_results(tmp_path, n_firms_achieving=0)
    drawn = make_charts.chart_base_rate(tmp_path)
    assert isinstance(drawn.figure, Figure)
    assert "1 bar(s) left out" in capsys.readouterr().out  # the bar resting on 3 firms is not drawn

    write_base_rate_results(tmp_path, n_firms_achieving=7)
    with pytest.raises(FindingChanged):
        make_charts.chart_base_rate(tmp_path)


def write_customer_payoff_results(folder, best_stretch: float) -> None:
    """Made-up customer payoff tables: 20 stretches of 2% real profit growth and one of `best_stretch`."""
    windows = pd.DataFrame({"start_year": range(1950, 1971), "end_year": range(1959, 1980),
                            "real_growth": [0.02] * 20 + [best_stretch]})
    economy = payoff.Economy(
        profits_2035=1_000.0, profit_trend_real=0.03, profit_windows=windows, sales_2035=10_000.0,
        gdp_2035=5_000.0, it_boom_extra=0.016, latest_productivity_quarter="2026Q3")
    required = pd.DataFrame({"anchor": ["low", "high"], "discount_rate": 0.09, "ai_margin": 0.25,
                             "required_2035_musd": [400.0, 800.0]})
    payoff.payoff_cases(required, payoff.Range(0.4, 0.5, 0.6), economy).to_csv(
        folder / "q1_customer_payoff.csv", index=False)
    windows.to_csv(folder / "q1_profit_growth_history.csv", index=False)


def test_customer_payoff_title_is_refused_once_the_needed_growth_is_no_longer_rare(tmp_path) -> None:
    # The central case needs about 6.4% a year. One stretch of 21 reached 8%, so "rarely" holds.
    write_customer_payoff_results(tmp_path, best_stretch=0.08)
    drawn = make_charts.chart_customer_payoff(tmp_path)
    assert isinstance(drawn.figure, Figure) and "1 of 21" in drawn.figure.get_suptitle()

    # No stretch ever reached it: the title's "kept up in only ..." would be wrong.
    write_customer_payoff_results(tmp_path, best_stretch=0.04)
    with pytest.raises(FindingChanged):
        make_charts.chart_customer_payoff(tmp_path)


def write_event_study_results(folder, p_wild: float) -> None:
    """Made-up Step 24 tables in the schema q2_event_study.py writes, firm counts and pre-ChatGPT mean included."""
    outcomes = [outcome.name for outcome in make_charts.OUTCOMES]
    periods = [-2, 0, 1]
    coefficients = pd.DataFrame({"k": periods * len(outcomes), "outcome": np.repeat(outcomes, len(periods)),
                                 "beta": 0.01, "se": 0.02, "ci_low": -0.03, "ci_high": 0.05,
                                 "n_firms_high": 30, "n_firms_low": 40})
    coefficients.to_csv(folder / "q2_event_coefficients.csv", index=False)
    pd.DataFrame({"outcome": outcomes, "variant": "main", "effect": -0.01, "se": 0.03, "p_wild": p_wild, "mde": 0.08,
                  "p_pre_slope_wild": 0.5, "p_pre_slope_recent_wild": 0.5, "n_clusters": 45, "pre_mean_high": [0.1, 6.0, 0.05],
                  "n_firms_high": 30, "n_firms_low": 40}).to_csv(folder / "q2_main.csv", index=False)


def test_event_study_chart_reads_the_new_columns_and_guards_its_title(tmp_path) -> None:
    write_event_study_results(tmp_path, p_wild=0.7)
    drawn = make_charts.chart_event_study(tmp_path)
    assert len(drawn.figure.axes) == len(make_charts.OUTCOMES)

    write_event_study_results(tmp_path, p_wild=0.01)  # an effect appears: "did not pull ahead" is now wrong
    with pytest.raises(FindingChanged):
        make_charts.chart_event_study(tmp_path)


def test_a_result_table_without_a_needed_column_is_reported_clearly(tmp_path) -> None:
    write_event_study_results(tmp_path, p_wild=0.7)
    pd.read_csv(tmp_path / "q2_main.csv").drop(columns="pre_mean_high").to_csv(tmp_path / "q2_main.csv", index=False)
    with pytest.raises(KeyError, match="pre_mean_high"):
        make_charts.chart_event_study(tmp_path)


def test_reactions_chart_draws_from_rows_with_their_own_firm_counts(tmp_path) -> None:
    terms = [ALL, LIGHT, HEAVY, DIFFERENCE]
    pd.DataFrame({"reaction": "stock_pct", "variant": "main", "term": terms, "slope": 0.1, "ci_low": -1.0,
                  "ci_high": 1.2, "n_events": [300, 160, 140, 300], "n_firms": [22, 15, 12, 12]}).to_csv(
        tmp_path / "q3_reactions.csv", index=False)
    drawn = make_charts.chart_reactions(tmp_path)
    save_figure(drawn.figure, tmp_path, "q3", drawn.counted, MIN_FIRMS)
    assert (tmp_path / "q3.pdf").exists()


def test_trailing_average_needs_four_quarters_in_a_row() -> None:
    quarters = pd.PeriodIndex(["2024Q1", "2024Q2", "2024Q3", "2024Q4", "2025Q2"], freq="Q")  # 2025Q1 is missing
    table = pd.DataFrame({"group": "g", "quarter": quarters, "share": [0.0, 0.2, 0.4, 0.6, 1.0]})
    average = make_charts.trailing_average(table, "group", ["share"]).set_index("quarter")["share"]
    assert average[pd.Period("2024Q4", freq="Q")] == pytest.approx(0.3)
    assert average.drop(pd.Period("2024Q4", freq="Q")).isna().all()  # every other window has a gap


def write_usage_results(folder, ci_low: float) -> None:
    """Made-up Step 25 association table in the schema q2_usage.py writes."""
    outcomes = [outcome.name for outcome in make_charts.OUTCOMES]
    variants = list(make_charts.ADOPTION_LABELS)
    pd.DataFrame({"outcome": np.repeat(outcomes, len(variants)), "variant": variants * len(outcomes),
                  "b": 0.01, "ci_low": ci_low, "ci_high": 0.05, "n_firms_using": 40,
                  "n_firms_not_using": 30}).to_csv(folder / "q2_usage_association.csv", index=False)


def test_usage_effect_chart_draws_and_guards_its_title(tmp_path) -> None:
    write_usage_results(tmp_path, ci_low=-0.03)
    drawn = make_charts.chart_usage_effect(tmp_path)
    assert len(drawn.figure.axes) >= len(make_charts.OUTCOMES)

    write_usage_results(tmp_path, ci_low=0.001)  # adopters now clearly ahead: "did no better" is wrong
    with pytest.raises(FindingChanged):
        make_charts.chart_usage_effect(tmp_path)


def test_spark_scaling_chart_draws_one_point_per_cluster_size(tmp_path) -> None:
    # Two runs per size, as the speed test writes them. Averages: 1,000, 500 and 250 seconds.
    # The one machine and 2 workers both run tasks on 4 CPUs; 8 workers on 16.
    pd.DataFrame({"workers": [1, 1, 2, 2, 8, 8], "task_vcpus": [4, 4, 4, 4, 16, 16],
                  "wall_seconds": [900.0, 1100.0, 450.0, 550.0, 240.0, 260.0]}
                 ).to_csv(tmp_path / make_charts.SPARK_SCALING_FILE, index=False)
    figure = make_charts.chart_spark_scaling(tmp_path).figure
    # speedup_chart draws the ideal line first and the measured line second.
    ideal_line, measured_line = figure.axes[0].lines[:2]
    assert list(measured_line.get_xdata()) == [0, 1, 2]
    assert list(measured_line.get_ydata()) == pytest.approx([1.0, 2.0, 4.0])
    # The ideal follows the CPUs running tasks, not the number of machines.
    assert list(ideal_line.get_ydata()) == pytest.approx([1.0, 1.0, 4.0])


def write_llm_runs(folder, **changes) -> None:
    """Three made-up setups: the live API fastest, our own GPU cheapest."""
    runs = pd.DataFrame({"config": ["gpt-6-luna, live API", "gpt-6-luna, Batch API", "Qwen3-8B, vLLM on one L4"],
                         "source": ["sec", "sec", "call"],
                         "docs_per_hour": [19000.0, 600.0, 8700.0],
                         "usd_per_1000_docs": [0.40, 0.20, 0.03]}).assign(**changes)
    runs.to_csv(folder / make_charts.LLM_RUNS_FILE, index=False)


def test_llm_runs_chart_draws_one_bar_per_setup_and_names_the_fastest_and_cheapest(tmp_path) -> None:
    write_llm_runs(tmp_path)
    figure = make_charts.chart_llm_runs(tmp_path).figure
    speed_panel, cost_panel = figure.axes[:2]
    assert [bar.get_width() for bar in speed_panel.patches] == [19000.0, 600.0, 8700.0]
    assert [bar.get_width() for bar in cost_panel.patches] == [0.40, 0.20, 0.03]
    title = " ".join(text.get_text() for text in figure.findobj(Text)).replace("\n", " ")
    assert "gpt-6-luna, live API labelled fastest (19,000 units an hour)" in title
    assert "Qwen3-8B, vLLM on one L4 was cheapest ($0.03 per 1,000 units)" in title
    assert "not a ranking" in title


def test_llm_runs_chart_stops_on_a_setup_with_no_measured_speed(tmp_path) -> None:
    write_llm_runs(tmp_path, docs_per_hour=[19000.0, float("nan"), 8700.0])
    with pytest.raises(FindingChanged):
        make_charts.chart_llm_runs(tmp_path)


def test_llm_runs_chart_stops_when_its_note_about_different_text_no_longer_holds(tmp_path) -> None:
    write_llm_runs(tmp_path, source="sec")
    with pytest.raises(FindingChanged):
        make_charts.chart_llm_runs(tmp_path)
