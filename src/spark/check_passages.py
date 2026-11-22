"""Check the output of extract_ai_passages.py (the checks of Step 8 in the execution plan).

Run with:  python -m src.spark.check_passages

It prints two things for a person to judge:

1. The share of filings with at least one AI passage, by filing year. It
   should rise sharply from 2023, after ChatGPT's release in November 2022.
   If most 2019 filings already count as mentioning AI, the term list in
   extract_ai_passages.py is too loose.
2. A fixed random sample of passages to read. At least 27 of the 30 should
   really be about AI.
"""

from pyspark.sql import Column, DataFrame, Row
from pyspark.sql import functions as F

from src.common.config import load_config
from src.common.spark import spark_session
from src.spark.extract_ai_passages import filing_counts_path, passages_path

APP_NAME = "check_passages"

# The plan's reading check: 30 passages is few enough to read in ten minutes
# and enough that 3 wrong ones (10%) is a visible problem.
N_SAMPLE_PASSAGES = 30

# The columns that together identify one passage.
PASSAGE_KEY = ["cik", "accession", "para_id"]

PERCENT = 100


def filing_year() -> Column:
    """The year a filing was filed. filed_date is text in the form YYYY-MM-DD."""
    return F.substring("filed_date", 1, 4)


def ai_share_by_year(filing_counts: DataFrame) -> DataFrame:
    """Return, per filing year, how many filings there are and how many mention AI."""
    has_ai = (F.col("n_ai_passages") > 0).cast("int")
    return (
        filing_counts.groupBy(filing_year().alias("year"))
        .agg(F.count("*").alias("n_filings"), F.sum(has_ai).alias("n_with_ai"))
        .withColumn("pct_with_ai", F.round(PERCENT * F.col("n_with_ai") / F.col("n_filings"), 1))
        .orderBy("year")
    )


def random_passages(passages: DataFrame, n: int, seed: int) -> list[Row]:
    """Return the same `n` randomly chosen passages on every run.

    Each passage gets a hash of its key and the seed, and the `n` smallest
    hashes are taken. A hash looks random but depends only on its input, so
    the sample is the same however Spark happens to split the data. Spark's
    own rand(seed) numbers rows by their position inside each piece, so it
    would pick different passages whenever the files or the core count change.
    """
    order = F.xxhash64(*PASSAGE_KEY, F.lit(seed))
    return passages.orderBy(order).limit(n).collect()


def print_passages(sample: list[Row]) -> None:
    for number, row in enumerate(sample, start=1):
        print(
            f"\n[{number}/{len(sample)}] {row['form']}, filed {row['filed_date'][:4]} "
            f"(cik {row['cik']}, accession {row['accession']}, para_id {row['para_id']})"
        )
        print(row["text"])


def main() -> None:
    cfg = load_config()
    spark = spark_session(cfg, APP_NAME)

    print("Share of filings with at least one AI passage, by filing year:")
    # One row per year, so collect() brings only a handful of rows to the driver.
    for row in ai_share_by_year(spark.read.parquet(filing_counts_path(cfg))).collect():
        print(
            f"  {row['year']}: {row['n_with_ai']:>6,} of {row['n_filings']:>6,} filings "
            f"({row['pct_with_ai']:5.1f}%)"
        )

    passages = spark.read.parquet(passages_path(cfg))
    sample = random_passages(passages, N_SAMPLE_PASSAGES, cfg.sample.random_seed)
    print(f"\n{len(sample)} random passages (seed {cfg.sample.random_seed}):")
    print_passages(sample)
    spark.stop()


if __name__ == "__main__":
    main()
