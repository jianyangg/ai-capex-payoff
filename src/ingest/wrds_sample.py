"""Decide which companies the study covers (Step 6 of the execution plan).

Run with:  python -m src.ingest.wrds_sample

It writes three Parquet files under <data_root>/wrds/:

- study_firms.parquet   every firm eligible for the study, one row per gvkey
                        (gvkey is Compustat's permanent company id);
- sp500_2022.parquet    the gvkeys of the S&P 500 members on the same day,
                        for a later robustness check;
- sample_firms.parquet  the firms THIS run covers, with an is_big_tech flag.
                        Trial run: Big Tech plus a random draw. Cloud run:
                        every study firm. Later steps read only this file, so
                        they never need to know which kind of run they are in.

All queries share one WRDS connection, because each sign-in needs a Duo
approval on a phone (see src/common/wrds.py).

Licence rule: this script prints counts only. WRDS rows, company names and
values go to the Parquet files and never to the terminal, because the AI coding
assistant that runs our scripts sees their terminal output, and WRDS data must
never reach it.
"""

from collections.abc import Iterable

import numpy as np
import pandas as pd
from tqdm import tqdm

from src.common.config import Config, load_config
from src.common.paths import data_path, write_parquet
from src.common.wrds import query, wrds_connection

# SIC is the 4-digit US industry code. Two industries are left out because
# their profit margins cannot be compared with other firms': a bank's
# "revenue" is interest, and a utility's prices are set by a regulator.
FINANCIAL_SIC_RANGE = (6000, 6999)
UTILITY_SIC_RANGE = (4900, 4999)

# Compustat's id for the index "S&P 500 Comp-Ltd" (see comp.idx_index).
SP500_INDEX_GVKEYX = "000003"

# Market cap is stored in USD millions, like Compustat's own money columns.
USD_PER_MILLION = 1e6
PRICE_CURRENCY = "USD"

# Group label for firms that have no GICS sector code, so they are drawn in
# proportion like any other group. Only used for grouping; the Parquet files
# keep the real null.
NO_SECTOR = "none"

# Market cap = share price * shares outstanding, added up over a firm's share
# classes (Alphabet has GOOGL and GOOG). comp.secd has one row per share class
# per trading day. Only US-dollar prices are summed, so a firm's foreign
# listing (e.g. a Toronto share class priced in CAD) can't inflate its market
# cap. The `exists` clause keeps only firms that analysts cover:
# ibtic is the firm's ticker in IBES, the analyst-forecast database, and
# later steps need those forecasts.
STUDY_FIRMS_SQL = """
select c.gvkey, c.conm, c.cik, c.naics, c.sic, c.gsector,
       (sum(s.prccd * s.cshoc) / %(usd_per_million)s)::float8 as mktcap_musd
from comp.company c
join comp.secd s on s.gvkey = c.gvkey
where s.datadate = %(market_cap_date)s
  and s.curcdd = %(price_currency)s
  and c.fic = 'USA'
  and c.cik is not null
  and c.sic is not null
  and not (c.sic::int between %(financial_sic_low)s and %(financial_sic_high)s)
  and not (c.sic::int between %(utility_sic_low)s and %(utility_sic_high)s)
  and exists (select 1 from comp.security sec
              where sec.gvkey = c.gvkey and sec.ibtic is not null)
group by c.gvkey, c.conm, c.cik, c.naics, c.sic, c.gsector
having sum(s.prccd * s.cshoc) / %(usd_per_million)s >= %(min_market_cap_usd_millions)s
order by c.gvkey
"""

# comp.idxcst_his lists each membership spell with its first and last day
# (thru is null while the spell is still running). `distinct` because the
# table has one row per share class, and a few firms have two in the index.
SP500_SQL = """
select distinct gvkey
from comp.idxcst_his
where gvkeyx = %(sp500_gvkeyx)s
  and "from" <= %(market_cap_date)s
  and (thru is null or thru >= %(market_cap_date)s)
order by gvkey
"""

# psycopg2 sends a Python list as a PostgreSQL array, so `= any(...)` matches
# every ticker in one query.
BIG_TECH_SQL = """
select distinct tic, gvkey
from comp.security
where tic = any(%(tickers)s)
"""


def fetch_firm_lists(cfg: Config) -> dict[str, pd.DataFrame]:
    """Run the three queries, one after another, on a single WRDS connection."""
    as_of = {"market_cap_date": cfg.sample.market_cap_date}
    queries = {
        "study_firms": (
            STUDY_FIRMS_SQL,
            as_of
            | {
                "usd_per_million": USD_PER_MILLION,
                "price_currency": PRICE_CURRENCY,
                "min_market_cap_usd_millions": cfg.sample.min_market_cap_usd_millions,
                "financial_sic_low": FINANCIAL_SIC_RANGE[0],
                "financial_sic_high": FINANCIAL_SIC_RANGE[1],
                "utility_sic_low": UTILITY_SIC_RANGE[0],
                "utility_sic_high": UTILITY_SIC_RANGE[1],
            },
        ),
        "sp500": (SP500_SQL, as_of | {"sp500_gvkeyx": SP500_INDEX_GVKEYX}),
        "big_tech_tickers": (BIG_TECH_SQL, {"tickers": list(cfg.big_tech_tickers)}),
    }
    with wrds_connection(cfg) as conn:
        return {
            name: query(conn, sql, params)
            for name, (sql, params) in tqdm(queries.items(), desc="WRDS queries")
        }


def big_tech_gvkeys(
    ticker_gvkeys: pd.DataFrame, tickers: Iterable[str], study_gvkeys: set[str]
) -> set[str]:
    """Return the gvkeys of the Big Tech tickers, checking each one on the way.

    `ticker_gvkeys` has the columns tic and gvkey. Two tickers may share a
    gvkey (GOOGL and GOOG are both Alphabet), which is why the result is a
    set. A ticker that matches no firm, several firms, or a firm outside the
    study would silently change who "Big Tech" is, so it stops the run.
    """
    gvkeys: set[str] = set()
    for ticker in tickers:
        matches = set(ticker_gvkeys.loc[ticker_gvkeys["tic"] == ticker, "gvkey"])
        if len(matches) != 1 or not matches <= study_gvkeys:
            raise ValueError(
                f"Ticker {ticker} must map to exactly one study firm; it maps to "
                f"{len(matches)} gvkey(s), {len(matches & study_gvkeys)} of them study firms"
            )
        gvkeys |= matches
    return gvkeys


def sector_labels(firms: pd.DataFrame) -> pd.Series:
    """Return each firm's sector code, with NO_SECTOR where the code is null."""
    return firms["gsector"].fillna(NO_SECTOR)


def proportional_quotas(group_sizes: pd.Series, total: int) -> pd.Series:
    """Split `total` across groups in proportion to their sizes, as whole numbers.

    A group's exact share, total * size / sum(sizes), is rarely whole. The
    largest-remainder method gives every group its share rounded down, then
    hands out the seats still missing, one each, to the groups with the
    largest fractional parts. The result always adds up to `total`.

    Whole-number arithmetic (// and %) is used so that no floating-point
    rounding can tip a tie. Ties go to the group that sorts first.
    """
    scaled = group_sizes.sort_index() * total
    quotas = scaled // group_sizes.sum()
    remainders = scaled % group_sizes.sum()
    seats_missing = total - quotas.sum()
    # A stable sort keeps tied groups in index order, so the draw is repeatable.
    largest_remainders = remainders.sort_values(ascending=False, kind="stable").index
    quotas[largest_remainders[:seats_missing]] += 1
    return quotas


def draw_random_gvkeys(candidates: pd.DataFrame, n_firms: int, random_seed: int) -> set[str]:
    """Draw `n_firms` gvkeys at random, each sector getting its proportional share.

    Drawing sector by sector (a "stratified" sample) makes a small sample
    look like the full set of firms. A plain random draw of 100 firms could
    by chance pick too many from one sector.
    """
    # Sorted first so the draw depends only on the seed, not on the order in
    # which the database happened to return the rows.
    candidates = candidates.sort_values("gvkey")
    by_sector = candidates.groupby(sector_labels(candidates))
    quotas = proportional_quotas(by_sector.size(), n_firms)

    # One generator for all sectors: each sector continues the same random
    # stream, so one seed fixes the whole draw.
    rng = np.random.default_rng(random_seed)
    return {
        gvkey
        for sector, firms in by_sector
        for gvkey in firms["gvkey"].sample(n=quotas[sector], random_state=rng)
    }


def build_sample(
    study_firms: pd.DataFrame,
    big_tech: set[str],
    n_random_firms: int | None,
    random_seed: int,
) -> pd.DataFrame:
    """Return the firms this run covers: columns gvkey and is_big_tech.

    This function needs no database, so the tests call it with made-up firms.
    `n_random_firms=None` means no draw: every study firm is covered.
    """
    is_big_tech = study_firms["gvkey"].isin(big_tech)
    if n_random_firms is None:
        covered = pd.Series(True, index=study_firms.index)
    else:
        drawn = draw_random_gvkeys(study_firms[~is_big_tech], n_random_firms, random_seed)
        covered = is_big_tech | study_firms["gvkey"].isin(drawn)

    sample = pd.DataFrame({"gvkey": study_firms["gvkey"], "is_big_tech": is_big_tech})
    return sample[covered].sort_values("gvkey", ignore_index=True)


def print_counts(study_firms: pd.DataFrame, sp500: pd.DataFrame, sample: pd.DataFrame) -> None:
    """Print row counts only. No firm, name or value may reach the terminal."""
    print(f"Study firms: {len(study_firms)}")
    print(f"Study firms with a null gsector: {study_firms['gsector'].isna().sum()}")
    print(f"S&P 500 members found: {len(sp500)}")

    n_big_tech = sample["is_big_tech"].sum()
    print(
        f"Sample firms: {len(sample)} "
        f"({n_big_tech} Big Tech + {len(sample) - n_big_tech} others)"
    )

    other_gvkeys = sample.loc[~sample["is_big_tech"], "gvkey"]
    others = study_firms[study_firms["gvkey"].isin(other_gvkeys)]
    print("Sample firms other than Big Tech, per GICS sector code:")
    for sector, n_firms in sector_labels(others).value_counts().sort_index().items():
        print(f"  {sector}: {n_firms}")


def main() -> None:
    cfg = load_config()
    frames = fetch_firm_lists(cfg)
    study_firms, sp500 = frames["study_firms"], frames["sp500"]

    # The query groups by company, so a repeated gvkey would mean the query
    # is wrong. Every later step assumes one row per firm.
    assert study_firms["gvkey"].is_unique, "study firms must have one row per gvkey"

    big_tech = big_tech_gvkeys(
        frames["big_tech_tickers"], cfg.big_tech_tickers, set(study_firms["gvkey"])
    )
    sample = build_sample(
        study_firms, big_tech, cfg.sample.n_random_firms, cfg.sample.random_seed
    )

    write_parquet(study_firms, data_path(cfg, "wrds", "study_firms.parquet"))
    write_parquet(sp500, data_path(cfg, "wrds", "sp500_2022.parquet"))
    write_parquet(sample, data_path(cfg, "wrds", "sample_firms.parquet"))
    print_counts(study_firms, sp500, sample)


if __name__ == "__main__":
    main()
