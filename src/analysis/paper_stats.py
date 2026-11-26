"""Confidence intervals and significance tests reported in the paper (Step 30).

Run with:  CAPEX_CONFIG=config/cloud.yaml python -m src.analysis.paper_stats
(after every analysis step has written its table to results/)

The analysis scripts already save each estimate with its standard error and
its p-values. The paper also needs, in one consistent form:

1. Q2 estimates with 95% confidence intervals and significance stars.
   The interval is estimate +/- t x clustered standard error, where t is the
   97.5% point of Student's t with (industry clusters - 1) degrees of freedom.
   That is the same small-sample rule the scripts use for their own intervals.
   The stars come from the wild cluster bootstrap p-value, which is the
   paper's main test:  * p < 0.10, ** p < 0.05, *** p < 0.01.
   Interval and stars can disagree slightly (an interval that just excludes
   zero next to a bootstrap p of 0.06), because they come from two methods;
   the paper says which is which.
2. Label accuracy on the 250 blind test snippets, with uncertainty.
   - Accuracy: Wilson 95% interval for a proportion. Wilson is used instead
     of "p +/- 1.96 x standard error" because it stays inside [0, 1] and is
     accurate for n = 250.
   - Cohen's kappa: 95% interval from a bootstrap. The 250 snippets are drawn
     again with replacement 10,000 times, kappa is recomputed each time, and
     the 2.5% and 97.5% points of those values are the interval.
   - Does the LLM beat the keyword rule? McNemar's exact test on the snippets
     where exactly one of the two is right. Both label the same snippets, so
     a paired test is the right one.
3. Spark run-to-run spread: the mean, lowest and highest time of the two
   runs per cluster size, so the paper can show how repeatable the timings are.
4. Q1 base rate: an exact (Clopper-Pearson) 95% interval for the share of
   firms that ever kept up 20% real growth, and the upper bound when none did.

It reads only public files: result tables in results/ and the SEC-text test
set labeling/test_250.csv. It writes results/paper_stats.csv in long form,
one row per number: section, item, statistic, value. No WRDS row is read,
and every Q2 and Q3 number is already a total over many firms.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.metrics import cohen_kappa_score

from src.common.config import load_config

STAGES = ["none", "talks", "testing", "using"]
BOOTSTRAP_DRAWS = 10_000
SEED = 6893  # fixed, so the bootstrap interval is the same on every run

# The rows of Table V in the paper: (source table, outcome, variant column, variant).
Q2_ROWS = [
    ("q2_main", "main"),
    ("q2_robustness", "continuous score (standardised)"),
    ("q2_robustness", "groups by score_felten"),
    ("q2_usage_association", "using by 2024 Q4"),
    ("q2_usage_association", "share of quarters using, 2022 Q4 to 2024 Q4"),
    ("q2_usage_checks", "without NAICS 334 (makers of computers, chips and electronics)"),
    ("q2_usage_checks", "top and bottom 1% of each outcome's changes left out"),
]
OUTCOMES = ["operating_margin_bounded", "log_revenue_per_employee", "forecast_revision"]


def stars(p: float) -> str:
    """Significance stars from a p-value, with the cut-offs stated in the paper."""
    if pd.isna(p):
        return ""
    return "***" if p < 0.01 else "**" if p < 0.05 else "*" if p < 0.10 else ""


def wilson_interval(successes: int, n: int, level: float = 0.95) -> tuple[float, float]:
    """Wilson score interval for a proportion (stays inside 0 to 1)."""
    z = stats.norm.ppf(0.5 + level / 2)
    p = successes / n
    centre = (p + z**2 / (2 * n)) / (1 + z**2 / n)
    half = z * np.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / (1 + z**2 / n)
    return centre - half, centre + half


def q2_rows(results: str) -> list[dict]:
    """Q2 estimates with 95% intervals (clustered t) and stars (wild bootstrap p)."""
    rows = []
    for table, variant in Q2_ROWS:
        df = pd.read_csv(f"{results}/{table}.csv")
        # The main and robustness tables call the estimate "effect", the usage tables "b".
        est_col = "effect" if "effect" in df.columns else "b"
        for outcome in OUTCOMES:
            # q2_usage_checks names its version in "check" (its "variant" is the use measure).
            key = "check" if table == "q2_usage_checks" else "variant"
            hit = df[(df["outcome"] == outcome) & (df[key] == variant)]
            if hit.empty:
                continue
            r = hit.iloc[0]
            t = stats.t.ppf(0.975, int(r["n_clusters"]) - 1)
            item = f"{table} | {variant} | {outcome}"
            for name, value in [
                ("estimate", r[est_col]),
                ("se_clustered", r["se"]),
                ("ci95_low", r[est_col] - t * r["se"]),
                ("ci95_high", r[est_col] + t * r["se"]),
                ("p_wild", r["p_wild"]),
                ("p_cluster", r["p_cluster"]),
                ("n_clusters", r["n_clusters"]),
            ]:
                rows.append({"section": "q2", "item": item, "statistic": name, "value": value})
            rows.append({"section": "q2", "item": item, "statistic": "stars_wild", "value": stars(r["p_wild"])})
    return rows


def label_rows(test_file: str) -> list[dict]:
    """Accuracy and kappa with uncertainty, and the paired LLM-against-rule test."""
    df = pd.read_csv(test_file)
    ref = df["stage_human"].to_numpy()  # the blind reference labels (column name kept from the original plan)
    rows = []
    correct = {}
    rng = np.random.default_rng(SEED)
    # The same bootstrap draws are used for both labellers, so their intervals are comparable.
    draws = rng.integers(0, len(df), size=(BOOTSTRAP_DRAWS, len(df)))
    for who, col in [("llm", "stage_llm"), ("keyword_rule", "stage_baseline")]:
        pred = df[col].to_numpy()
        right = pred == ref
        correct[who] = right
        lo, hi = wilson_interval(int(right.sum()), len(df))
        kappa = cohen_kappa_score(ref, pred, labels=STAGES)
        boot = np.array([cohen_kappa_score(ref[i], pred[i], labels=STAGES) for i in draws])
        for name, value in [
            ("n", len(df)),
            ("accuracy", right.mean()),
            ("accuracy_ci95_low_wilson", lo),
            ("accuracy_ci95_high_wilson", hi),
            ("kappa", kappa),
            ("kappa_ci95_low_bootstrap", np.nanpercentile(boot, 2.5)),
            ("kappa_ci95_high_bootstrap", np.nanpercentile(boot, 97.5)),
        ]:
            rows.append({"section": "labels", "item": who, "statistic": name, "value": value})
    # McNemar's exact test: among snippets where exactly one labeller is right,
    # is the split further from 50:50 than chance allows?
    llm_only = int((correct["llm"] & ~correct["keyword_rule"]).sum())
    rule_only = int((~correct["llm"] & correct["keyword_rule"]).sum())
    p = stats.binomtest(llm_only, llm_only + rule_only, 0.5).pvalue
    for name, value in [("llm_right_rule_wrong", llm_only), ("rule_right_llm_wrong", rule_only), ("p_exact", p)]:
        rows.append({"section": "labels", "item": "mcnemar llm vs keyword_rule", "statistic": name, "value": value})
    return rows


def spark_rows(results: str) -> list[dict]:
    """Mean, lowest and highest time of the two runs per cluster size."""
    df = pd.read_csv(f"{results}/spark_scaling.csv")
    rows = []
    for workers, g in df.groupby("workers"):
        item = f"{workers} worker(s), {int(g['task_vcpus'].iloc[0])} task CPUs"
        for name, value in [
            ("runs", len(g)),
            ("seconds_mean", g["wall_seconds"].mean()),
            ("seconds_min", g["wall_seconds"].min()),
            ("seconds_max", g["wall_seconds"].max()),
            ("spread_pct_of_mean", (g["wall_seconds"].max() - g["wall_seconds"].min()) / g["wall_seconds"].mean() * 100),
            ("speedup_min", g["speedup"].min()),
            ("speedup_max", g["speedup"].max()),
        ]:
            rows.append({"section": "spark", "item": item, "statistic": name, "value": value})
    return rows


def base_rate_rows(results: str) -> list[dict]:
    """Exact 95% intervals for the share of large firms that grew fast enough."""
    df = pd.read_csv(f"{results}/q1_base_rate_exceedance.csv")
    rows = []
    for size, growth in [(31000.0, 0.20), (234492.0, 0.10)]:
        r = df[(df["size_cutoff_musd"] == size) & (df["real_growth_at_least"] == growth)].iloc[0]
        k, n = int(r["n_firms_reaching"]), int(r["n_firms"])
        ci = stats.binomtest(k, n).proportion_ci(confidence_level=0.95, method="exact")
        item = f"firms with sales >= ${size / 1000:,.0f}bn reaching {growth:.0%} real growth"
        for name, value in [("firms_reaching", k), ("firms", n), ("share", k / n),
                            ("ci95_low_exact", ci.low), ("ci95_high_exact", ci.high)]:
            rows.append({"section": "q1_base_rate", "item": item, "statistic": name, "value": value})
    return rows


def main() -> None:
    cfg = load_config()
    results = cfg.results_dir
    rows = q2_rows(results) + label_rows("labeling/test_250.csv") + spark_rows(results) + base_rate_rows(results)
    out = pd.DataFrame(rows)
    out.to_csv(f"{results}/paper_stats.csv", index=False)
    print(f"wrote {len(out)} rows to {results}/paper_stats.csv")


if __name__ == "__main__":
    main()
